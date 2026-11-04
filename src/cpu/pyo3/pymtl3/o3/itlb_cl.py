"""ITLBCL — external instruction TLB with its own Sv39 walker.

Spec reference: docs/block_spec_cl/ICache_Block_Spec.md
  - Section 1.5/1.6: per-request translate interface (txn_id-keyed, late and
    out-of-order responses OK; matching is by txn_id only — NO retry protocol).
  - Section 2.2: storage — 16-entry fully-associative ``entries`` with a true
    LRU counter for replacement.
  - Section 3.2: lookup on every request — vpage match + (global OR
    asid == asid[tid]).
  - Section 3.3: on an ITLB miss the ITLB itself runs the Sv39 page-table
    walk; PTE reads go through the injected TB memory callback; a successful
    walk fills an LRU-replaced entry and responds late for that txn_id.

Plan-set 2026-10-31 (Q2/Q9/Q10): ``ITLBCL`` is a real component in
``pymtl3/o3/`` with the walker inside it (spec Section 3.3 as written).  The
old VIVT ``ICacheCL`` still uses ``icache_itlb_ifc.py`` and is untouched.

Mechanism notes (ruled):
  - Execute permission is NOT checked here — the response returns the PTE's
    R/W/X bits faithfully and the I-cache checks X (spec Section 3.1).
  - ``satp`` mode 0 (or satp = 0) and M-mode fetch (MPRV/MPP do not apply to
    fetch, F5) translate to the identity with full R/W/X (bare metal).
  - Two-stage translation (v / force_virt / vsatp / hgatp) is a NON-GOAL: such
    requests identity-translate (see the comments at the bare fast path).  No
    two-stage walks exist here.
  - ASID: spec Section 2.5's per-thread ``asid[tid]`` is carried by the
    request's ``satp`` (Sv39 ``satp.ASID``, bits 59:44); the ITLB keeps no
    separate per-thread ASID state (the translate interface has no asid field),
    and ``itlb_req_tid`` is IGNORED — the ASID comes from ``satp``.
  - The walk is driven by ONE engine; further misses queue in a bounded
    walk queue and are served serially.  Requests are still accepted and hits
    still respond while a walk is in progress (out-of-order responses).
  - ``itlb_invalidate`` (Spec Section 1.7 type 0 as updated by Q16,
    2026-11-01): a type-0 flush invalidates ALL entries (sfence.vma must
    invalidate address-translation caches).  In-flight walks are NOT
    cancelled — the active walk and queued misses complete normally, their
    responses are never dropped, and their fills land as FRESH entries after
    the invalidate (Q16: acceptable).  Rationale: dropping a walk would drop
    its txn_id response and stall the cache's translation waiter forever
    (spec Section 1.5/1.6: matching is by txn_id, no retry protocol).

CL discipline (5-layer pattern, like neighboring components):
  Layer 1  ``itlb_req`` callee buffers into ``_pending_req``; the
           ``itlb_invalidate`` callee pulses ``_pending_invalidate``.
  Layer 2  ``up_process_requests`` — lookup / bare fast path / walk enqueue;
           writes ``_next_*`` ops only.
  Layer 3  ``up_walk`` — advances the walk engine (PTE reads via the injected
           callback), fills entries, produces late responses; writes
           ``_next_*`` ops only.
  Layer 4  ``up_send`` — drains the response queue into ``itlb_resp``.
  Layer 5  ``up_commit`` — the ONLY writer of ``_state_*``; applies the ops.
"""

from dataclasses import dataclass
from typing import Callable, Optional

from pymtl3 import *

from .interfaces.itlb_ifc import (
    ITLB_ACCESS_EXECUTE,
    ITLB_FAULT_GUEST_INSTR_PAGE_FAULT,
    ITLB_FAULT_INSTR_PAGE_FAULT,
    ITLB_FAULT_NONE,
    ITLB_PERM_R,
    ITLB_PERM_W,
    ITLB_PERM_X,
    ITLBReq,
    ITLBResp,
)
from .params import O3Params as P


# Sv39 PTE bit masks — copied from the TB's functional Sv39 fetch walker
# (o3_testbench/o3_core_bare_metal_tb_cl.py::_sv39_walk_fetch) so the two
# walkers parse PTEs identically.
_PTE_V = 0x001
_PTE_R = 0x002
_PTE_W = 0x004
_PTE_X = 0x008
_PTE_U = 0x010
_PTE_G = 0x020
_PTE_A = 0x040
_PTE_D = 0x080
_PTE_N = 0x8000000000000000
_PTE_PBMT = 0x6000000000000000
_PTE_RSVD = 0x07C0000000000000

# Walk-parse outcomes.
_WALK_TABLE = 0
_WALK_LEAF = 1
_WALK_FAULT = 2


def _sv39_parse_pte(pte, level, vaddr, s_mode):
    """Parse one Sv39 PTE for an instruction fetch walk.

    Faithful reuse of the TB fetch walker's per-level logic, with ONE ruled
    difference: the ``PTE_X`` check is removed — the ITLB returns the R/W/X
    bits faithfully and the I-cache performs the execute check (spec Section
    3.1 / 3.3).  Returns one of:
      (_WALK_TABLE, next_ptbase, None)   non-leaf table PTE (level > 0)
      (_WALK_LEAF, paddr, (perm, global_))  successful translation
      (_WALK_FAULT, None, None)          walk failure (mcause 12)
    """
    ptshift = level * 9
    ppn = (pte >> 10) & 0xFFFFFFFFFFF

    if pte & _PTE_RSVD:
        return (_WALK_FAULT, None, None)
    if pte & _PTE_N:  # NAPOT N-bit reserved (rv64gc, no svnapot)
        return (_WALK_FAULT, None, None)
    if pte & _PTE_PBMT:
        return (_WALK_FAULT, None, None)

    if (pte & (_PTE_V | _PTE_R | _PTE_W | _PTE_X)) == _PTE_V:
        # Non-leaf table PTE (V-only).  A/D/U/N on a table is a fault, and a
        # V-only PTE at level 0 has no next level (walk failure).
        if pte & (_PTE_D | _PTE_A | _PTE_U | _PTE_N | _PTE_PBMT):
            return (_WALK_FAULT, None, None)
        if level == 0:
            return (_WALK_FAULT, None, None)
        return (_WALK_TABLE, ppn << 12, None)

    # Leaf (or invalid).
    # U-page from S-mode is never fetchable (F5: SUM does not apply to
    # fetch); a non-U page is not fetchable from U-mode.
    if pte & _PTE_U:
        if s_mode:
            return (_WALK_FAULT, None, None)
    else:
        if not s_mode:
            return (_WALK_FAULT, None, None)
    if not (pte & _PTE_V):
        return (_WALK_FAULT, None, None)
    if (pte & _PTE_W) and not (pte & _PTE_R):
        return (_WALK_FAULT, None, None)
    if (pte & _PTE_N) and (ppn == 0 or level != 0):
        return (_WALK_FAULT, None, None)
    # Superpage alignment: PPN low ptshift bits must be 0.
    if ptshift > 0 and (ppn & ((1 << ptshift) - 1)) != 0:
        return (_WALK_FAULT, None, None)
    # A bit required for fetch (fetch never sets D).  Svadu HADE A/D writeback
    # is not modeled — the injected memory callback is read-only — so a clear
    # A bit faults, matching the TB fetch walker's HADE=0 behavior.
    if not (pte & _PTE_A):
        return (_WALK_FAULT, None, None)

    # PA computation (superpage: VA page bits replace PPN low bits).
    vpn = vaddr >> 12
    page_base_ppn = (ppn & ~((1 << ptshift) - 1)) | (vpn & ((1 << ptshift) - 1))
    paddr = ((page_base_ppn << 12) & ((1 << 64) - 1)) | (vaddr & 0xFFF)
    perm = (pte >> 1) & 0x7  # R/W/X bits, returned faithfully (no X check)
    return (_WALK_LEAF, paddr, (perm, bool(pte & _PTE_G)))


@dataclass
class _ITLBEntry:
    """Internal TLB entry (Spec Section 2.2)."""

    valid: bool = False
    vpage: int = 0
    ppage: int = 0
    asid: int = 0
    perm: int = 0
    global_: bool = False


@dataclass
class _WalkState:
    """Walk-engine state (the single serialized Sv39 walker, Spec Section 3.3).

    ``active``: a walk is stepping through PTE reads (``level``/``ptbase``/
    ``timer``).
    ``done``:  the walk reached a terminal result (leaf or fault) but the
    response queue had no room; the parked ``result`` is emitted as soon as
    there is room (no request is ever lost).
    """

    active: bool = False
    done: bool = False
    result: Optional[ITLBResp] = None
    req: Optional[ITLBReq] = None
    level: int = 2
    ptbase: int = 0
    timer: int = 0


class ITLBCL(Component):
    """External instruction TLB CL model.

    Interface contract (Spec Section 1.5/1.6/1.7):
      - itlb_req:  CalleeIfcCL(Type=ITLBReq)  — per-request translation
      - itlb_resp: CallerIfcCL(Type=ITLBResp) — late / out-of-order responses,
        matched by txn_id only
      - itlb_invalidate: CalleeIfcCL(Type=None) — all-entries invalidate pulse
        (Spec Section 1.7 type 0, Q16).  Applied at the next commit edge;
        always ready (the pulse is idempotent).

    PTE reads during a walk go through the injected ``cfg_mem_read(paddr)``
    callable, which must return the 8-byte little-endian word at ``paddr``
    (compatible with the bare-metal TB's ``mem_read(addr, size=8)`` — called
    with one argument, so ``size`` defaults to 8).  In this CL model the read
    is COMBINATIONAL: the walk consumes the word in the cycle it issues the
    read.  An RTL implementation needs a real memory port (request/response
    handshake) and must stall the walk engine for the access latency.

    Precondition: ``cfg_resp_queue_size >= 2`` (asserted at construct).  Both
    response producers — the request path and the walk engine — may enqueue in
    the same cycle and each reserves one slot, so the usable depth is
    ``cfg_resp_queue_size - 2``; a smaller queue has no usable slot and would
    deadlock (no request could ever be accepted).
    """

    def construct(
        s,
        cfg_mem_read: Optional[Callable[[int], int]] = None,
        cfg_addr_width=P.AddrWidth,
        cfg_page_offset_width=12,
        cfg_asid_width=16,
        cfg_itlb_size=16,
        cfg_fault_width=8,
        cfg_txn_id_width=16,
        cfg_max_threads=P.MaxThreads,
        cfg_thread_id_width=P.ThreadIdWidth,
        cfg_walk_queue_size=4,
        cfg_resp_queue_size=8,
        cfg_walk_latency=2,
    ):
        # Precondition (asserted, not silently tolerated): two response slots
        # are reserved for the same-cycle producers, so the usable depth is
        # cfg_resp_queue_size - 2.  A queue of depth < 2 has no usable slot and
        # every request would be held forever (deadlock).
        assert cfg_resp_queue_size >= 2, (
            f"ITLBCL: cfg_resp_queue_size must be >= 2 (got "
            f"{cfg_resp_queue_size}): the request path and the walk engine "
            f"each reserve one slot, so the usable depth is "
            f"cfg_resp_queue_size - 2"
        )

        # ------------------------------------------------------------------
        # Class-level constants (for checker compliance)
        # ------------------------------------------------------------------
        s._cfg_FAULT_NONE = ITLB_FAULT_NONE
        s._cfg_FAULT_INSTR_PAGE_FAULT = ITLB_FAULT_INSTR_PAGE_FAULT
        s._cfg_FAULT_GUEST_INSTR_PAGE_FAULT = ITLB_FAULT_GUEST_INSTR_PAGE_FAULT
        s._cfg_ACCESS_EXECUTE = ITLB_ACCESS_EXECUTE
        s._cfg_PERM_FULL = ITLB_PERM_R | ITLB_PERM_W | ITLB_PERM_X

        # ------------------------------------------------------------------
        # Derived parameters (Spec Sections 2.2/7)
        # ------------------------------------------------------------------
        s._cfg_addr_width = cfg_addr_width
        s._cfg_page_offset_width = cfg_page_offset_width
        s._cfg_vpn_width = cfg_addr_width - cfg_page_offset_width
        s._cfg_ppn_width = cfg_addr_width - cfg_page_offset_width
        s._cfg_asid_width = cfg_asid_width
        s._cfg_itlb_size = cfg_itlb_size
        s._cfg_fault_width = cfg_fault_width
        s._cfg_txn_id_width = cfg_txn_id_width
        s._cfg_max_threads = cfg_max_threads
        s._cfg_thread_id_width = cfg_thread_id_width
        s._cfg_walk_queue_size = cfg_walk_queue_size
        s._cfg_resp_queue_size = cfg_resp_queue_size
        # Cycles each PTE read takes inside the walk engine (>=1).  Walk depth
        # is discovered during the walk (superpage leaves terminate earlier),
        # so walk latency is naturally variable (Spec Section 4.2).
        s._cfg_walk_latency = max(1, cfg_walk_latency)

        # The PTE-read callback is injected once and never modified, so it is a
        # configuration input, not state (R_VAR/R31: _cfg_ prefix).
        s._cfg_mem_read = cfg_mem_read

        # ------------------------------------------------------------------
        # Constant factories (construct-local, so @update_ff may call them too:
        # `# cl_check: const_func` declares a pure constant constructor, which
        # R_FV12 proves and R_FV08 accepts inside the reset branch).
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_entry(
            valid=False, vpage=0, ppage=0, asid=0, perm=0, global_=False
        ):
            # Construct-local _ITLBEntry factory (R32: no external ctor).
            return _ITLBEntry(
                valid=valid,
                vpage=vpage,
                ppage=ppage,
                asid=asid,
                perm=perm,
                global_=global_,
            )

        # cl_check: const_func
        def _make_walk_state(
            active=False,
            done=False,
            result=None,
            req=None,
            level=2,
            ptbase=0,
            timer=0,
        ):
            # Construct-local _WalkState factory (R32: no external ctor).
            return _WalkState(
                active=active,
                done=done,
                result=result,
                req=req,
                level=level,
                ptbase=ptbase,
                timer=timer,
            )

        # cl_check: const_func
        def _make_itlb_resp(
            itlb_resp_valid=False,
            itlb_resp_txn_id=0,
            itlb_resp_paddr=0,
            itlb_resp_perm=0,
            itlb_resp_fault=ITLB_FAULT_NONE,
            itlb_resp_fault_addr=0,
        ):
            # Construct-local ITLBResp factory (R32: no external ctor).
            return ITLBResp(
                itlb_resp_valid=itlb_resp_valid,
                itlb_resp_txn_id=itlb_resp_txn_id,
                itlb_resp_paddr=itlb_resp_paddr,
                itlb_resp_perm=itlb_resp_perm,
                itlb_resp_fault=itlb_resp_fault,
                itlb_resp_fault_addr=itlb_resp_fault_addr,
            )

        # cl_check: const_func
        def _parse_pte(pte, level, vaddr, user):
            # Construct-local Sv39 PTE parser (R32: no external call).
            return _sv39_parse_pte(pte, level, vaddr, user)

        def _ring_next(idx, size):
            # Comparator wrap: `% size` on a non-power-of-2 queue depth would
            # become a hardware divider.
            if idx + 1 == size:
                return 0
            return idx + 1

        # ------------------------------------------------------------------
        # External interfaces (Spec Section 1.5/1.6)
        # ------------------------------------------------------------------
        s.itlb_resp = CallerIfcCL(Type=ITLBResp)

        # ------------------------------------------------------------------
        # State (written ONLY in @update_ff / Layer 5)
        # ------------------------------------------------------------------
        # Template allocation: an entry object is never mutated in place (the
        # fill, the invalidate and the reset all REPLACE whole entries), so the
        # sharing the `* N` template creates is unobservable.
        s._state_entries = [_make_entry()] * s._cfg_itlb_size
        # True LRU: a per-entry recency counter plus a monotonic touch clock
        # (Spec Section 2.2 "true LRU counter"; NOT tree-PLRU).  The entry with
        # the smallest counter is the LRU victim.  The names say "recency", not
        # "lru": this is a counter/clock pair, not a permutation array, so
        # R_FV10's permutation invariant does not describe it.
        s._state_recency_counter = [0] * s._cfg_itlb_size
        s._state_recency_clock = 0
        s._state_walk = _make_walk_state()

        # Bounded miss queue awaiting the walk engine: a fixed-size ring
        # (R24/R_FV03/R_FV07 — no list growth, no append/pop).  head/tail/count
        # are the whole occupancy state; a retired slot is cleared to None, so a
        # stale request is never readable and no separate valid array can
        # disagree with the count.
        s._state_walkq = [None] * s._cfg_walk_queue_size
        s._state_walkq_head = 0
        s._state_walkq_tail = 0
        s._state_walkq_count = 0

        # Bounded FIFO of ITLBResp awaiting itlb_resp: the same fixed-size ring.
        s._state_respq = [None] * s._cfg_resp_queue_size
        s._state_respq_head = 0
        s._state_respq_tail = 0
        s._state_respq_count = 0

        # ------------------------------------------------------------------
        # Pending buffer (Layer 1 -> Layer 2).  up_process_requests consumes it
        # and clears it in the SAME cycle (R5): a pending value never crosses a
        # clock edge, so @update_ff never clears it.
        # ------------------------------------------------------------------
        s._pending_req = None
        # Invalidate pulse (Layer 1 -> Layer 5 only; idempotent).
        s._pending_invalidate = False

        # ------------------------------------------------------------------
        # Next-state ops (single writer per slot)
        #   up_process_requests: _next_resp_req / _next_touch_from_req /
        #                        _next_walkq_push
        #   up_walk:             _next_walk / _next_fill / _next_resp_walk /
        #                        _next_touch_from_walk / _next_walkq_pop
        #   up_send:             _next_respq_pop
        # ------------------------------------------------------------------
        s._next_resp_req = None
        s._next_touch_from_req = -1
        s._next_walkq_push = None

        s._next_walk = _make_walk_state()
        s._next_fill = None
        s._next_resp_walk = None
        s._next_touch_from_walk = -1
        s._next_walkq_pop = False

        s._next_respq_pop = False

        # ==================================================================
        # Layer 1: callee method (buffers input into pending_*)
        # ==================================================================

        def _itlb_req_method(req: ITLBReq):
            s._pending_req = req

        def _itlb_req_rdy():
            return s._pending_req is None

        s.itlb_req = CalleeIfcCL(
            method=_itlb_req_method,
            rdy=_itlb_req_rdy,
            Type=ITLBReq,
        )

        # Spec Section 1.7 type 0 (Q16): all-entries invalidate pulse.  A
        # single pending flag is enough — repeated pulses are idempotent, so
        # the port is always ready.  Consumed by up_commit at the next commit
        # edge (cross-phase: no M<U constraint needed).
        def _itlb_invalidate_method():
            s._pending_invalidate = True

        def _itlb_invalidate_rdy():
            return True

        # Ruled waiver (R9): the pulse is an idempotent boolean OR — rdy=True
        # can only merge two pulses into the one invalidate they both mean, so
        # no information is lost by accepting while a pulse is already pending.
        s.itlb_invalidate = CalleeIfcCL(  # cl_check: allow=R20
            method=_itlb_invalidate_method,
            rdy=_itlb_invalidate_rdy,
        )

        # ==================================================================
        # Helper methods (combinational, no state mutation)
        # ==================================================================

        def _target_asid(satp: int) -> int:
            # Spec Section 2.5 asid[tid]: carried by the request's satp
            # (Sv39 satp.ASID = bits 59:44, ASIDWidth = 16).
            return (satp >> 44) & ((1 << s._cfg_asid_width) - 1)

        def _resp_room() -> bool:
            # up_process_requests and up_walk each may enqueue one response
            # per cycle; both use the same conservative two-slot reservation
            # so the bounded queue can never overflow.
            return s._state_respq_count + 2 <= s._cfg_resp_queue_size

        def _lru_victim(avoid: int) -> int:
            # Prefer a free (invalid) slot; else the true-LRU entry (smallest
            # recency counter).  ``avoid`` is the entry touched this cycle (a
            # hit) — treated as most-recent so a same-cycle hit is not evicted.
            for i in range(s._cfg_itlb_size):
                if not s._state_entries[i].valid:
                    return i
            best = -1
            for i in range(s._cfg_itlb_size):
                if i == avoid:
                    continue
                if best < 0 or (
                    s._state_recency_counter[i] < s._state_recency_counter[best]
                ):
                    best = i
            return best if best >= 0 else avoid

        def _identity_resp(req: ITLBReq) -> ITLBResp:
            # Bare translation: paddr = vaddr, full R/W/X, no fault.
            return ITLBResp(
                itlb_resp_valid=True,
                itlb_resp_txn_id=req.itlb_req_txn_id,
                itlb_resp_paddr=req.itlb_req_vaddr & ((1 << 64) - 1),
                itlb_resp_perm=s._cfg_PERM_FULL,
                itlb_resp_fault=s._cfg_FAULT_NONE,
                itlb_resp_fault_addr=0,
            )

        def _fault_resp(req: ITLBReq) -> ITLBResp:
            # Instruction page fault (mcause 12); mtval = the faulting VA.
            return ITLBResp(
                itlb_resp_valid=True,
                itlb_resp_txn_id=req.itlb_req_txn_id,
                itlb_resp_paddr=0,
                itlb_resp_perm=0,
                itlb_resp_fault=s._cfg_FAULT_INSTR_PAGE_FAULT,
                itlb_resp_fault_addr=req.itlb_req_vaddr & ((1 << 64) - 1),
            )

        s._target_asid = _target_asid
        s._lru_victim = _lru_victim

        # ==================================================================
        # Layer 2: @update_once — request processing (Spec Section 3.2/3.3)
        # ==================================================================

        @update_once
        def up_process_requests():
            # R5 (ruled): this block is _pending_req's last consumer, so it
            # clears it in the same cycle it consumes it (every
            # `s._pending_req = None` below).  There is no `_next_req_consumed`
            # wire and @update_ff never clears it: a pending value must not
            # carry across a clock edge.
            s._next_resp_req = None
            s._next_touch_from_req = -1
            s._next_walkq_push = None

            req = s._pending_req
            if req is None:
                return

            vaddr = req.itlb_req_vaddr & ((1 << 64) - 1)
            satp = req.itlb_req_satp & ((1 << 64) - 1)
            satp_mode = (satp >> 60) & 0xF
            target_asid = _target_asid(satp)
            vpage = vaddr >> s._cfg_page_offset_width

            # ---- Spec Section 3.2: lookup on EVERY request. ----
            hit_idx = -1
            for i in range(s._cfg_itlb_size):
                e = s._state_entries[i]
                if (
                    e.valid
                    and e.vpage == vpage
                    and (e.global_ or e.asid == target_asid)
                ):
                    hit_idx = i
                    break

            if hit_idx >= 0:
                e = s._state_entries[hit_idx]
                if not _resp_room():
                    # Hold the request in _pending_req (backpressure); it is
                    # retried next cycle — never lost.
                    return
                s._next_resp_req = _make_itlb_resp(
                    itlb_resp_valid=True,
                    itlb_resp_txn_id=req.itlb_req_txn_id,
                    itlb_resp_paddr=(e.ppage << s._cfg_page_offset_width)
                    | (vaddr & ((1 << s._cfg_page_offset_width) - 1)),
                    itlb_resp_perm=e.perm,
                    itlb_resp_fault=s._cfg_FAULT_NONE,
                    itlb_resp_fault_addr=0,
                )
                s._next_touch_from_req = hit_idx  # LRU update (Section 3.2)
                s._pending_req = None
                return

            # ---- Miss: walk semantics (Spec Section 3.3). ----
            # Two-stage (hypervisor) translation is a NON-GOAL (plan-set
            # 2026-10-31 §4.1): v / force_virt requests identity-translate
            # here instead of walking vsatp/hgatp.  (The TB fetch walker
            # raises mcause 12 for these; two-stage behavior is reserved.)
            if req.itlb_req_v or req.itlb_req_force_virt:
                if not _resp_room():
                    return
                s._next_resp_req = _identity_resp(req)
                s._pending_req = None
                return

            # M-mode fetch is bare — MPRV/MPP do not apply to fetch (F5).
            if req.itlb_req_cur_priv == 3:
                if not _resp_room():
                    return
                s._next_resp_req = _identity_resp(req)
                s._pending_req = None
                return

            # satp mode 0 (or satp = 0): bare, identity translation with full
            # R/W/X.  Bare translations are NOT cached in the TLB (a real TLB
            # is not consulted when translation is off; caching identity
            # mappings here would poison entries once satp is enabled — the
            # sfence.vma obligation covers satp changes).
            if satp_mode == 0:
                if not _resp_room():
                    return
                s._next_resp_req = _identity_resp(req)
                s._pending_req = None
                return

            # Unsupported satp mode: safe identity (same convention as the TB
            # fetch walker; a real implementation would fault).
            if satp_mode != 8:
                if not _resp_room():
                    return
                s._next_resp_req = _identity_resp(req)
                s._pending_req = None
                return

            # Sv39: VA canonical check (bits 63:39 must equal bit 38).
            va_bits = 12 + 3 * 9  # 39
            mask = (1 << (64 - (va_bits - 1))) - 1
            masked_msbs = (vaddr >> (va_bits - 1)) & mask
            if masked_msbs != 0 and masked_msbs != mask:
                if not _resp_room():
                    return
                s._next_resp_req = _fault_resp(req)
                s._pending_req = None
                return

            # Canonical Sv39 miss → queue the page-table walk.  The walk runs
            # in this request's service and the response arrives late for this
            # txn_id (Section 3.3).  One walk at a time (serialized engine);
            # further misses queue here.  When the queue is full the request
            # is held in _pending_req (backpressure) — no request is lost.
            if s._state_walkq_count >= s._cfg_walk_queue_size:
                return
            s._next_walkq_push = req
            s._pending_req = None

        # ==================================================================
        # Layer 3: @update_once — walk engine (Spec Section 3.3)
        # ==================================================================

        @update_once
        def up_walk():
            st = s._state_walk
            nxt = _make_walk_state(
                active=st.active,
                done=st.done,
                result=st.result,
                req=st.req,
                level=st.level,
                ptbase=st.ptbase,
                timer=st.timer,
            )
            s._next_fill = None
            s._next_resp_walk = None
            s._next_touch_from_walk = -1
            s._next_walkq_pop = False

            room = _resp_room()

            # Phase 1: emit a parked terminal result once the queue has room.
            if nxt.done and room:
                s._next_resp_walk = nxt.result
                nxt.done = False
                nxt.result = None

            # Phase 2: advance the active walk.
            if nxt.active:
                if nxt.timer > 1:
                    nxt.timer -= 1
                else:
                    # timer == 1: fire this level's PTE read and parse it.
                    req = nxt.req
                    vaddr = req.itlb_req_vaddr & ((1 << 64) - 1)
                    idx = (vaddr >> (12 + nxt.level * 9)) & 0x1FF
                    pte_paddr = nxt.ptbase + idx * 8
                    if s._cfg_mem_read is None:
                        raise RuntimeError(
                            "ITLBCL: page-table walk needs the injected "
                            "cfg_mem_read(paddr) callback"
                        )
                    pte = s._cfg_mem_read(pte_paddr) & ((1 << 64) - 1)
                    kind, a, b = _parse_pte(
                        pte, nxt.level, vaddr, req.itlb_req_cur_priv == 1
                    )
                    if kind == _WALK_TABLE:
                        nxt.ptbase = a
                        nxt.level -= 1
                        nxt.timer = s._cfg_walk_latency
                    else:
                        # Terminal: leaf success or walk failure.
                        nxt.active = False
                        if kind == _WALK_LEAF:
                            paddr, (perm, global_) = a, b
                            vpage = vaddr >> s._cfg_page_offset_width
                            entry = _make_entry(
                                valid=True,
                                vpage=vpage,
                                ppage=paddr >> s._cfg_page_offset_width,
                                asid=_target_asid(req.itlb_req_satp),
                                perm=perm,
                                global_=global_,
                            )
                            # Section 3.3: fill an LRU-replaced entry.
                            victim = _lru_victim(s._next_touch_from_req)
                            s._next_fill = (victim, entry)
                            s._next_touch_from_walk = victim
                            resp = _make_itlb_resp(
                                itlb_resp_valid=True,
                                itlb_resp_txn_id=req.itlb_req_txn_id,
                                itlb_resp_paddr=paddr,
                                itlb_resp_perm=perm,
                                itlb_resp_fault=s._cfg_FAULT_NONE,
                                itlb_resp_fault_addr=0,
                            )
                        else:
                            resp = _fault_resp(req)
                        if room:
                            s._next_resp_walk = resp
                        else:
                            # Park the result; it is emitted as soon as the
                            # response queue has room (no response lost).
                            nxt.done = True
                            nxt.result = resp

            # Phase 3: if the engine is free, start the next queued walk.
            if (
                (not nxt.active) and (not nxt.done)
                and s._state_walkq_count > 0
            ):
                q0 = s._state_walkq[s._state_walkq_head]
                satp = q0.itlb_req_satp & ((1 << 64) - 1)
                nxt.req = q0
                nxt.active = True
                nxt.done = False
                nxt.result = None
                nxt.level = 2
                nxt.ptbase = (satp & 0xFFFFFFFFFFF) << 12
                nxt.timer = s._cfg_walk_latency
                s._next_walkq_pop = True

            s._next_walk = nxt

        # ==================================================================
        # Layer 4: @update_once — response delivery (Section 1.6)
        # ==================================================================

        @update_once
        def up_send():
            s._next_respq_pop = False
            if s._state_respq_count > 0 and s.itlb_resp.rdy():
                s.itlb_resp(s._state_respq[s._state_respq_head])
                s._next_respq_pop = True

        # Expose update blocks so the test harness can add scheduling
        # constraints (same convention as ICacheCL).
        s.up_process_requests = up_process_requests
        s.up_walk = up_walk
        s.up_send = up_send

        # ==================================================================
        # Layer 5: @update_ff — state commit (the only _state_* writer)
        # ==================================================================

        @update_ff
        def up_commit():
            if s.reset:
                s._state_entries = [_make_entry()] * s._cfg_itlb_size
                s._state_recency_counter = [0] * s._cfg_itlb_size
                s._state_recency_clock = 0
                s._state_walk = _make_walk_state()
                s._state_walkq = [None] * s._cfg_walk_queue_size
                s._state_walkq_head = 0
                s._state_walkq_tail = 0
                s._state_walkq_count = 0
                s._state_respq = [None] * s._cfg_resp_queue_size
                s._state_respq_head = 0
                s._state_respq_tail = 0
                s._state_respq_count = 0

                s._pending_req = None
                s._pending_invalidate = False

                s._next_resp_req = None
                s._next_touch_from_req = -1
                s._next_walkq_push = None
                s._next_walk = _make_walk_state()
                s._next_fill = None
                s._next_resp_walk = None
                s._next_touch_from_walk = -1
                s._next_walkq_pop = False
                s._next_respq_pop = False
            else:
                # All-entries invalidate (Spec Section 1.7 type 0, Q16),
                # applied FIRST so a same-cycle walk fill lands afterwards as
                # a fresh entry (ruled in-flight policy: walks complete
                # harmlessly, fills are not retroactively dropped).
                if s._pending_invalidate:
                    s._state_entries = [_make_entry()] * s._cfg_itlb_size
                    s._state_recency_counter = [0] * s._cfg_itlb_size
                    s._state_recency_clock = 0
                    s._pending_invalidate = False

                # Walk engine state.
                s._state_walk = s._next_walk

                # Walk queue (fixed ring): retire the started head, then push
                # this cycle's newly queued miss at the tail.
                if s._next_walkq_pop and s._state_walkq_count > 0:
                    s._state_walkq[s._state_walkq_head] = None
                    s._state_walkq_head = _ring_next(
                        s._state_walkq_head, s._cfg_walk_queue_size
                    )
                    s._state_walkq_count -= 1
                if s._next_walkq_push is not None:
                    s._state_walkq[s._state_walkq_tail] = s._next_walkq_push
                    s._state_walkq_tail = _ring_next(
                        s._state_walkq_tail, s._cfg_walk_queue_size
                    )
                    s._state_walkq_count += 1

                # TLB fill (Section 3.3).
                if s._next_fill is not None:
                    victim, entry = s._next_fill
                    s._state_entries[victim] = entry

                # True-LRU touches (hit + fill): the touch clock advances once
                # per touched entry, request path first.
                if s._next_touch_from_req >= 0:
                    s._state_recency_clock += 1
                    s._state_recency_counter[s._next_touch_from_req] = (
                        s._state_recency_clock
                    )
                if s._next_touch_from_walk >= 0:
                    s._state_recency_clock += 1
                    s._state_recency_counter[s._next_touch_from_walk] = (
                        s._state_recency_clock
                    )

                # Response queue (fixed ring): the walk's result first (its
                # request is the older one), then the request-path response;
                # then retire the entry delivered by up_send this cycle.
                if s._next_resp_walk is not None:
                    s._state_respq[s._state_respq_tail] = s._next_resp_walk
                    s._state_respq_tail = _ring_next(
                        s._state_respq_tail, s._cfg_resp_queue_size
                    )
                    s._state_respq_count += 1
                if s._next_resp_req is not None:
                    s._state_respq[s._state_respq_tail] = s._next_resp_req
                    s._state_respq_tail = _ring_next(
                        s._state_respq_tail, s._cfg_resp_queue_size
                    )
                    s._state_respq_count += 1
                if s._next_respq_pop and s._state_respq_count > 0:
                    s._state_respq[s._state_respq_head] = None
                    s._state_respq_head = _ring_next(
                        s._state_respq_head, s._cfg_resp_queue_size
                    )
                    s._state_respq_count -= 1

                # _pending_req is NOT cleared here: R5 — its consumer
                # up_process_requests clears it in the cycle it consumes it.

        # ==================================================================
        # Scheduling constraints (SAME-CYCLE data dependencies only)
        # ==================================================================
        # The callee method buffers into _pending_req, which
        # up_process_requests reads in the same cycle.  up_process_requests
        # writes _next_touch_from_req / _next_resp_req, which up_walk consults
        # in the same cycle (LRU-victim avoidance, response-queue room).
        # Cross-cycle flow is the @update_ff register boundary, NOT a
        # constraint.
        s.add_constraints(
            M(s.itlb_req) < U(up_process_requests),
            U(up_process_requests) < U(up_walk),
        )

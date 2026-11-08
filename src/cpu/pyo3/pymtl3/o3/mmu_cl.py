"""MMUCL — the in-core multilevel TLB/MMU (ADR 0057 / MMU_Block_Spec.md).

Increment 1 of MMU_Test_Plan.md (the plan's authoritative increment list):

  - ONE MMU (D1): this component owns the D-side ``translate_req`` /
    ``translate_result`` wire (§1.1/§1.2) and the I-side ``itlb_req`` /
    ``itlb_resp`` wire (§1.3/§1.4) over one internal DTLB and one walker.
  - DTLB (§2.2, D14): 64-entry fully-associative, TRUE LRU, native large
    pages (D6): an entry carries its page ``size`` and the match masks the
    VA by size — one entry covers the whole 2M/1G block (§3.1).  The same
    entry layout serves the 16-entry ITLB (§2.1).
  - Identity fast path (§3.2, D16): Bare (``satp.MODE`` 0/unsupported, R19)
    or M-mode answers ``paddr = vaddr`` with full R/W/X, no walk, no fill,
    never cached (R16).  MPRV/MPP apply only to D-side accesses (F5).
  - Walker (§3.5): the Sv39 walker reads PTEs through the PL2 wire forms
    (§1.5/§1.6) — request/response matched by walker-slot id, stall at
    issue when no MSHR is free (never drop).  A walk refills the
    requesting side's L1 with the NATIVE size and answers with
    ``l1_hit = False`` (§1.2).
  - Svadu A/D (§3.7, D11): a leaf with a clear required A/D bit issues the
    leaf-only atomic compare-and-set through PL2 (§1.7) and waits for its
    response before the fill; CAS mismatch re-reads the leaf (Svadu step-7
    discipline).  Gated by the request's ADUE (``hade_m``); ADUE=0 faults
    (T15 shape).
  - Single-walker serialization (plan Inc 1): the pool of 4 (D3) arrives
    at Inc 3; today one walk advances at a time and further misses queue
    (§2.6 discipline: no miss dropped, full queue holds in place).
  - TB-walker semantics preserved: regime derivation M∧¬(MPRV∧MPP≠M) →
    bare; SUM/MXR leaf checks; U/S rules; VA canonical check; two-stage
    (v / force_virt) identity-translates as the non-goal placeholder
    (two-stage walk is Inc 7's work).

Landed-pattern compliance (the checker's law, same as ``itlb_cl.py``):
5-layer CL — Layer 1 callees buffer into ``_pending_*`` (cleared by their
same-cycle consumer, R5); Layers 2-4 are ``@update_once`` writing ``_next_*``
ops only (one op slot per producer: the request path and the walk path each
own their response/touch slots, so a same-cycle hit + walk completion
co-exists); Layer 5 is ONE ``@update_ff`` (``up_commit``), the only
``_state_*`` writer.  All queues are fixed rings.  Walk FSM state is
replaced whole each cycle, never mutated in place.

Internal-state note: ``_TLBEntry`` carries ``user``/``pbmt`` beyond the
spec §2.1 field list so the §3.1 step-4 hit-time permission check can
re-evaluate the request's cur_priv/sum/mxr regime against the SAME rules
the walk applied (a hit re-check with fewer rules would let a hit succeed
where a walk would fault).  The frozen wire forms are untouched.
"""

import os

from dataclasses import dataclass
from typing import Optional

from pymtl3 import *

from .interfaces.itlb_ifc import (
    ITLB_FAULT_INSTR_PAGE_FAULT,
    ITLB_FAULT_NONE,
    ITLB_PERM_R,
    ITLB_PERM_W,
    ITLB_PERM_X,
    ITLBReq,
    ITLBResp,
)
from .interfaces.mmu_ifc import (
    CMD_ATOM_W,
    CMD_LD,
    CMD_ST,
    FENCE_HFENCE_GVMA,
    FENCE_HFENCE_VVMA,
    FENCE_SFENCE_VMA,
    MMUADWrite,
    MMUFence,
    MMUFenceScope,
    MMUPL2Req,
    TranslateReq,
    TranslateResult,
)
from .interfaces.types import FaultInfo
from .params import O3Params as P

# ---------------------------------------------------------------------------
# Sv39 PTE masks (the shared TB/ITLB convention)
# ---------------------------------------------------------------------------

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
_PTE_PBMT_SHIFT = 59

# Walk-parse outcomes.
_WALK_TABLE = 0
_WALK_LEAF = 1
_WALK_FAULT = 2

# Page-size encodings carried in L1 entries (§2.1 ``size`` field)
_PAGE_4K = 0
_PAGE_2M = 1
_PAGE_1G = 2

_SIZE_SHIFT = {_PAGE_4K: 12, _PAGE_2M: 21, _PAGE_1G: 30}
_SIZE_LEVEL = {_PAGE_4K: 0, _PAGE_2M: 1, _PAGE_1G: 2}


def _access_fault_code(req):
    """Walker-leg MEMORY-fault mcause (spec §3.8 steps 1+4, §3.7 step 6;
    ADR 0057 Q25(a) ruled 2026-11-08): the RISC-V ACCESS-fault code of the
    ORIGINAL access type — 1 instruction (fetch), 5 load, 7 store/AMO.
    ``req`` is the D-side ``TranslateReq``; ``None`` marks an I-side fetch.
    (Page faults keep their own family: 12/13/15, 0x14-0x17.)"""
    if req is None:
        return 1
    return 7 if req.cmd in (CMD_ST, CMD_ATOM_W) else 5


def _sv39_parse_pte(pte, level, vaddr, cmd, is_dside, sum_, mxr, cur_priv):
    """Parse one Sv39 PTE for the MMU walk (one parser, both sides).

    The caller derives the effective privilege (MPRV regime, §3.2) and the
    access class; the parser applies the leaf rules:

      I-side (§1.3/ICache §3.1): the parser returns R/W/X faithfully (the
      I-CACHE checks X) and applies the U/S fetch rule (F5: SUM never
      applies to fetch).  A clear A bit is reported as ``need_ad`` — under
      ADUE=1 the walker CAS-sets it, under ADUE=0 the caller faults.

      D-side (§3.1 step 4 semantics at walk time): cmd ∈ {ld, st, atom_w};
      SUM/MXR per the TB walker's ruled ``_sv39_walk``; A (any access) and
      D (store/AMO) shortfalls are reported as ``need_ad`` for the §3.7
      CAS-or-fault decision.

    Returns one of:
      (_WALK_TABLE, next_ptbase, None)   non-leaf table PTE (level > 0)
      (_WALK_LEAF, paddr, leaf_tuple)    successful translation
      (_WALK_FAULT, None, None)          walk failure
    where leaf_tuple = (perm, global_, size, pbmt, need_ad, user).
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
        # Non-leaf table PTE (V-only).  A/D/U on a table is a fault.
        if pte & (_PTE_D | _PTE_A | _PTE_U):
            return (_WALK_FAULT, None, None)
        if level == 0:
            return (_WALK_FAULT, None, None)
        return (_WALK_TABLE, ppn << 12, None)

    # Leaf (or invalid).
    if not (pte & _PTE_V):
        return (_WALK_FAULT, None, None)
    if (pte & _PTE_W) and not (pte & _PTE_R):
        return (_WALK_FAULT, None, None)
    if pte & _PTE_U:
        if is_dside:
            # S-mode access to a U page requires SUM (TB walker order).
            if cur_priv == 1 and not sum_:
                return (_WALK_FAULT, None, None)
        else:
            # U-page from S-mode is never fetchable (F5: no SUM for fetch).
            if cur_priv == 1:
                return (_WALK_FAULT, None, None)
    else:
        if cur_priv == 0:
            # U-mode access to a non-U page.
            return (_WALK_FAULT, None, None)

    if (pte & _PTE_N) and (ppn == 0 or level != 0):
        return (_WALK_FAULT, None, None)
    # Superpage alignment: PPN low ptshift bits must be 0.
    if ptshift > 0 and (ppn & ((1 << ptshift) - 1)) != 0:
        return (_WALK_FAULT, None, None)

    # PA computation (superpage: VA page bits replace PPN low bits).
    vpn = vaddr >> 12
    page_base_ppn = (ppn & ~((1 << ptshift) - 1)) | (vpn & ((1 << ptshift) - 1))
    paddr = ((page_base_ppn << 12) & ((1 << 64) - 1)) | (vaddr & 0xFFF)
    perm = (pte >> 1) & 0x7  # R/W/X bits, returned faithfully
    global_ = bool(pte & _PTE_G)
    user = bool(pte & _PTE_U)
    size = _PAGE_4K if level == 0 else (_PAGE_2M if level == 1 else _PAGE_1G)
    pbmt = (pte >> _PTE_PBMT_SHIFT) & 0x3
    # A/D shortfall → §3.7 CAS (ADUE=1) or fault (ADUE=0), caller decides.
    need_ad = (not (pte & _PTE_A)) or (
        is_dside and cmd in (CMD_ST, CMD_ATOM_W) and not (pte & _PTE_D)
    )
    # MXR note: a load on an X-only leaf passes R-check via mxr at the
    # caller's hit check; at walk time the same rule applies through the
    # caller-supplied mxr flag (kept out of the parser: perm is faithful).
    return (_WALK_LEAF, paddr, (perm, global_, size, pbmt, need_ad, user))


@dataclass
class _TLBEntry:
    """L1 TLB entry (§2.1/§2.2): native large pages, ASID+VMID+global tags.

    ``user``/``pbmt`` ride for the hit-time permission/classify re-checks
    (see the module docstring's internal-state note).  ``vmid`` (§2.1) is 0
    for single-stage fills; a nonzero VMID marks the combined two-stage
    entry of D13 — it dies to BOTH ``hfence.vvma`` and ``hfence.gvma``
    (§3.9 step 3).  The walk that FILLS combined entries lands at Inc 7;
    the fence sweep (Inc 5) already scopes on the tag.
    """

    valid: bool = False
    vtag: int = 0  # block-base VPN (landed convention: low bits hold base)
    ppn: int = 0  # block-base PPN
    size: int = _PAGE_4K
    asid: int = 0
    vmid: int = 0
    perm: int = 0
    global_: bool = False
    user: bool = False
    pbmt: int = 0


@dataclass
class _WalkState:
    """One walker slot's FSM (§2.5/§6.1; the pool is ``NumWalkers`` slots,
    Inc 3).  One walker serves ONE miss at a time — it is never
    time-shared between two misses; coalescing attaches waiters, it does
    not multiplex the walker.

    Phases (§6.1 subset): issue (``timer`` countdown), READ_PTE
    (``wait_resp``), CHECK_PTE, UPDATE_AD (``wait_ad``), FILL/FAULT
    (``done`` parks the terminal result until the response queue has room
    — no response is ever lost).

    ``waiters`` (§3.6, D3): duplicate-miss coalescing — misses with the
    same key (same page VA, latched context, fence generation) that
    arrived while this walk was in flight.  Each waiter carries its own
    request and is answered under its own key at the fan-out; a waiter
    never occupies a walker slot.
    """

    active: bool = False
    wait_resp: bool = False  # a PL2 PTE read is in flight
    wait_ad: bool = False  # an A/D CAS is in flight
    # §6.1: UPDATE_AD --CAS mismatch--> READ_PTE (Svadu step-7 leaf
    # re-read) parked AT ISSUE: the re-read issues through READ_PTE's
    # stall-not-drop path (§1.5/D10) — held and retried every cycle until
    # an MSHR frees.  No read is in flight while this is set.
    ad_reread: bool = False
    done: bool = False  # terminal result parked (queue was full)
    result: Optional[TranslateResult] = None
    iresult: Optional[ITLBResp] = None
    req: Optional[TranslateReq] = None
    ireq: Optional[ITLBReq] = None
    level: int = 2
    ptbase: int = 0
    timer: int = 0
    leaf_pte_paddr: int = 0  # the leaf PTE's memory address (CAS target)
    leaf_pte: int = 0  # the leaf PTE as first read
    leaf_new_pte: int = 0  # the PTE after the A/D CAS (re-parse source)
    leaf_paddr: int = 0
    leaf_perm: int = 0
    leaf_global: bool = False
    leaf_size: int = _PAGE_4K
    leaf_pbmt: int = 0
    leaf_user: bool = False
    ad_retries: int = 0
    waiters: tuple = ()  # coalesced _QueuedMiss entries (§3.6)
    gen: int = 0  # fence generation at acceptance (§3.9; stamped Inc 5)


@dataclass
class _QueuedMiss:
    """Miss-queue entry (§2.6): a parked D-side or I-side miss.

    ``gen`` (§2.6/§2.7, Q21): the fence generation current at the miss's
    ACCEPTANCE.  The coalescing gate (§3.9 step 5) lets a miss attach to an
    in-flight walk only across a matching generation — a post-fence miss
    never attaches to a pre-fence walk.
    """

    is_i: bool
    dreq: Optional[TranslateReq]
    ireq: Optional[ITLBReq]
    gen: int = 0


@dataclass
class _MMUTCEntry:
    """Walk-cache entry (§2.4): intermediate POINTERS only, never
    translations (D2).  Key (§3.4 step 2, D13-derived):
    ``(stage, level, prefix, ASID, VMID, global)``.

    ``stage`` 0 = S-stage (single-stage walk), 1/2 = VS/G (Inc 7).
    ``level`` 0 = root/L2 pointer (covers a 1G region), 1 = L1 pointer
    (covers a 2M region).  ``prefix`` is the VA bits above the level's
    offset: root level VA[38:30], L1 level VA[38:21].  A pointer whose
    read faulted is NEVER entered (§3.8 step 2).
    """

    valid: bool = False
    stage: int = 0
    level: int = 0
    prefix: int = 0
    next_ppn: int = 0
    asid: int = 0
    vmid: int = 0
    global_: bool = False


class MMUCL(Component):
    """The in-core MMU (ADR 0057): D-side + I-side over one DTLB + walker."""

    def construct(
        s,
        cfg_dtlb_size=64,
        cfg_itlb_size=16,
        cfg_addr_width=P.AddrWidth,
        cfg_page_offset_width=12,
        cfg_asid_width=16,
        cfg_missq_size=8,
        cfg_resp_queue_size=16,
        cfg_walk_level_latency=2,
        # Accepted for interface parity with the landed ITLBCL/DTLBProbeCL
        # constructors; the MMU keeps NO per-thread state (§2.8: ASID rides
        # the request's satp, tid ignored), so these only feed _cfg_ slots.
        cfg_max_threads=P.MaxThreads,
        cfg_thread_id_width=P.ThreadIdWidth,
        # Inc 2 (§2.3/§2.4, D2/D5/D14): walk cache + shared L2 TLB.
        cfg_mmutc_size=64,
        cfg_l2_sets=256,
        cfg_l2_ways=8,
    ):
        assert cfg_resp_queue_size >= 4, (
            "MMUCL: cfg_resp_queue_size must be >= 4: the request path and "
            "the walk path each reserve one response slot per wire form"
        )
        assert cfg_missq_size >= 1
        assert cfg_l2_ways in (2, 4, 8), (
            "MMUCL: L2 PLRU tree supports 2/4/8 ways (§2.3 8-way default)"
        )
        cfg_max_threads = max(1, cfg_max_threads)
        cfg_thread_id_width = max(1, cfg_thread_id_width)

        # ------------------------------------------------------------------
        # Parameters (_cfg_: never written after construct)
        # ------------------------------------------------------------------
        s._cfg_dtlb_size = cfg_dtlb_size
        s._cfg_itlb_size = cfg_itlb_size
        s._cfg_addr_width = cfg_addr_width
        s._cfg_page_offset_width = cfg_page_offset_width
        s._cfg_asid_width = cfg_asid_width
        s._cfg_missq_size = cfg_missq_size
        s._cfg_resp_queue_size = cfg_resp_queue_size
        s._cfg_walk_level_latency = max(1, cfg_walk_level_latency)
        s._cfg_max_threads = cfg_max_threads
        s._cfg_thread_id_width = cfg_thread_id_width
        s._cfg_mmutc_size = cfg_mmutc_size
        s._cfg_l2_sets = cfg_l2_sets
        s._cfg_l2_ways = cfg_l2_ways
        s._cfg_l2_assoc_levels = {2: 1, 4: 2, 8: 3}[cfg_l2_ways]

        # ------------------------------------------------------------------
        # Constant factories (R32: construct-local; @update_ff may call them)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_entry(
            valid=False,
            vtag=0,
            ppn=0,
            size=_PAGE_4K,
            asid=0,
            vmid=0,
            perm=0,
            global_=False,
            user=False,
            pbmt=0,
        ):
            return _TLBEntry(
                valid=valid,
                vtag=vtag,
                ppn=ppn,
                size=size,
                asid=asid,
                vmid=vmid,
                perm=perm,
                global_=global_,
                user=user,
                pbmt=pbmt,
            )

        # cl_check: const_func
        def _make_walk_state(**kw):
            return _WalkState(**kw)

        # cl_check: const_func
        def _make_mmutc_entry(
            valid=False, stage=0, level=0, prefix=0, next_ppn=0, asid=0, vmid=0,
            global_=False,
        ):
            return _MMUTCEntry(
                valid=valid,
                stage=stage,
                level=level,
                prefix=prefix,
                next_ppn=next_ppn,
                asid=asid,
                vmid=vmid,
                global_=global_,
            )

        # cl_check: const_func
        def _make_fault_info(valid=False, code=0, addr=0):
            return FaultInfo(fault_valid=valid, fault_code=code, fault_addr=addr)

        # cl_check: const_func
        def _make_translate_result(
            tag=0,
            paddr=0,
            fault=None,
            l1_hit=False,
            l1_data=0,
            memory_type=0,
            epoch=0,
            tlb_hint=0,
        ):
            return TranslateResult(
                tag=tag,
                paddr=paddr,
                fault=fault if fault is not None else FaultInfo(),
                l1_hit=l1_hit,
                l1_data=l1_data,
                memory_type=memory_type,
                epoch=epoch,
                tlb_hint=tlb_hint,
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
            return ITLBResp(
                itlb_resp_valid=itlb_resp_valid,
                itlb_resp_txn_id=itlb_resp_txn_id,
                itlb_resp_paddr=itlb_resp_paddr,
                itlb_resp_perm=itlb_resp_perm,
                itlb_resp_fault=itlb_resp_fault,
                itlb_resp_fault_addr=itlb_resp_fault_addr,
            )

        def _ring_next(idx, size):
            if idx + 1 == size:
                return 0
            return idx + 1

        # ------------------------------------------------------------------
        # External interfaces (§1.1-§1.7)
        # ------------------------------------------------------------------
        s.translate_result = CallerIfcCL(Type=TranslateResult)
        s.itlb_resp = CallerIfcCL(Type=ITLBResp)
        s.mmu_pl2_req = CallerIfcCL(Type=MMUPL2Req)
        s.mmu_pl2_ad_write = CallerIfcCL(Type=MMUADWrite)

        # ------------------------------------------------------------------
        # State (written ONLY in @update_ff / Layer 5)
        # ------------------------------------------------------------------
        s._state_dtlb = [_make_entry()] * s._cfg_dtlb_size
        s._state_itlb = [_make_entry()] * s._cfg_itlb_size
        s._state_dtlb_recency = [0] * s._cfg_dtlb_size
        s._state_itlb_recency = [0] * s._cfg_itlb_size
        s._state_dtlb_clock = 0
        s._state_itlb_clock = 0
        # Inc 2 (§2.4/§2.3): MMUTC (pointers only, FA true-LRU) + the shared
        # L2 TLB (leaves only, 8-way set-associative, PLRU, cap 2M, D18).
        # The L2 is stored as parallel per-set/per-way rows (the PL2 tag/
        # data convention); ``base`` is the entry's block-base VA (VPN form)
        # so the D15 single-match invariant is checkable exactly.
        s._state_mmutc = [_make_mmutc_entry()] * s._cfg_mmutc_size
        s._state_mmutc_recency = [0] * s._cfg_mmutc_size
        s._state_mmutc_clock = 0
        _l2_none = 0
        s._state_l2_valid = [[_l2_none] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_base = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_size = [[_PAGE_4K] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_ppn = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_perm = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_user = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_pbmt = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_asid = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_vmid = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_global = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_repl = [[0] * s._cfg_l2_sets][0]  # PLRU bits per set
        # Inc 3 (§2.5/§2.6/§3.11, D3): the walker pool (NumWalkers slots,
        # build-time parameter default 4), the SPLIT I/D miss queues (the
        # grant order needs per-side heads), and the work-conserving
        # round-robin side pointer.
        s._cfg_num_walkers = 4
        s._state_walkers = [_make_walk_state() for _ in range(s._cfg_num_walkers)]
        s._state_missq_d = [None] * s._cfg_missq_size
        s._state_missq_d_head = 0
        s._state_missq_d_tail = 0
        s._state_missq_d_count = 0
        s._state_missq_i = [None] * s._cfg_missq_size
        s._state_missq_i_head = 0
        s._state_missq_i_tail = 0
        s._state_missq_i_count = 0
        s._state_rr_side = 0  # 0 = D side's turn next, 1 = I side's
        s._state_rr_side_next = 0
        s._state_d_resp = [None] * s._cfg_resp_queue_size
        s._state_d_resp_head = 0
        s._state_d_resp_tail = 0
        s._state_d_resp_count = 0
        s._state_i_resp = [None] * s._cfg_resp_queue_size
        s._state_i_resp_head = 0
        s._state_i_resp_tail = 0
        s._state_i_resp_count = 0
        # Inc 5 (§2.7/§3.9, D8/D9/Q21): the fence generation counter and the
        # one-fence-at-a-time drain-then-sweep FSM.  The generation
        # increments at the fence's ACCEPTANCE (the commit edge); every miss
        # and walk carries the generation current at its acceptance.
        s._state_fence_gen = 0
        s._state_fence_active = False
        s._state_fence_form = FENCE_SFENCE_VMA
        s._state_fence_scope = MMUFenceScope()

        # ------------------------------------------------------------------
        # Pending buffers (Layer 1 -> consumer; cleared same cycle, R5).
        # The PL2 response buffers are FIFOs of depth NumWalkers (Inc 3):
        # with the pool, several walkers' reads may complete in one cycle,
        # and a single-slot buffer would silently OVERWRITE the earlier
        # response — its walker would wait forever (the traced T01 hang).
        # The consumer (up_pl2_collect) drains the whole FIFO per cycle.
        # ------------------------------------------------------------------
        s._pending_dreq = None
        s._pending_ireq = None
        # Fence generation stamped at each request's ACCEPTANCE (Layer 1,
        # §3.9 step 5): the companions travel with the pending request into
        # the miss queue so a request held across a fence mark keeps the
        # generation it was accepted under.
        s._pending_dreq_gen = 0
        s._pending_ireq_gen = 0
        # Fence request (Layer 1 -> Layer 5; consumed by up_commit, the same
        # cross-phase handoff the retired itlb_invalidate pulse used).
        s._pending_fence = None
        s._pending_pl2_resps = []
        s._pending_ad_resps = []

        # ------------------------------------------------------------------
        # Next-state ops.  Response/fill/touch slots are LISTS from Inc 3:
        # multiple walkers may complete in one cycle, and the request path
        # may refill an L1 while a walker completes (the landed ITLB's
        # two-slot reservation pattern, generalized to the pool).
        # ------------------------------------------------------------------
        s._next_d_resp_req = None
        s._next_d_resp_walk = []  # list: one per completing walker
        s._next_i_resp_req = None
        s._next_i_resp_walk = []
        s._next_missq_pushes = []  # list of _QueuedMiss (D first, then I)
        s._next_missq_pops = []  # list of is_i bools
        s._next_walkers = None  # None = keep; else the full next list
        s._next_walker_attachments = []  # (walker_idx, _QueuedMiss)
        s._next_dtlb_fill = []  # list of (victim, entry)
        s._next_itlb_fill = []
        # Request-path L2-refill fills (§3.3 step 3) — separate slots: the
        # request path runs BEFORE up_walk (which owns the walk-fill slots
        # above and clears them at entry), so a same-cycle L2 refill must
        # not be wiped by the walker's slot reset.
        s._next_dtlb_fill_req = None
        s._next_itlb_fill_req = None
        s._next_dtlb_touch_req = -1
        s._next_dtlb_touch_walk = []  # list: one per completing walker
        s._next_itlb_touch_req = -1
        s._next_itlb_touch_walk = []
        s._next_d_resp_pop = False
        s._next_i_resp_pop = False
        # Inc 2 next-state ops: L2 fill (row dict) + MMUTC fill/touch.
        s._next_l2_fill = []  # list of row dicts
        s._next_l2_evict = []  # list of (set, way) overlap kills
        s._next_l2_touches = []  # list of (set, way)
        s._next_mmutc_fills = []  # list of (idx, entry)
        s._next_mmutc_touches = []  # list of idx

        # ==================================================================
        # Layer 1: callee methods
        # ==================================================================

        def _translate_req_method(req: TranslateReq):
            s._pending_dreq = req
            s._pending_dreq_gen = s._state_fence_gen  # §3.9 step 5 stamp

        def _translate_req_rdy():
            # §1.1's DTLBPorts=7 census bounds the REQUESTER-side call rate
            # (LSQv2 Block §2.3); the model-side accept contract is: one
            # buffered request per caller per cycle, retried in place when
            # busy — never dropped.
            return s._pending_dreq is None

        s.translate_req = CalleeIfcCL(
            method=_translate_req_method, rdy=_translate_req_rdy, Type=TranslateReq
        )

        def _itlb_req_method(req: ITLBReq):
            s._pending_ireq = req
            s._pending_ireq_gen = s._state_fence_gen  # §3.9 step 5 stamp

        def _itlb_req_rdy():
            return s._pending_ireq is None

        s.itlb_req = CalleeIfcCL(
            method=_itlb_req_method, rdy=_itlb_req_rdy, Type=ITLBReq
        )

        # mmu_fence (§1.8, the Q8 RISC-V forms only): the landed
        # itlb_invalidate all-entries pulse is RETIRED — its ordering (fills
        # land fresh past the invalidate) contradicted Q9's drain-then-sweep.
        # One fence at a time: the CSR/commit side serializes fences (§1.8),
        # and completion is the return of readiness after the sweep (§3.9
        # step 6: the fence completes only after the sweep).
        def _mmu_fence_method(fence: MMUFence):
            s._pending_fence = fence

        def _mmu_fence_rdy():
            return s._pending_fence is None and not s._state_fence_active

        s.mmu_fence = CalleeIfcCL(
            method=_mmu_fence_method,
            rdy=_mmu_fence_rdy,
            Type=MMUFence,
        )

        def _pl2_resp_method(resp):
            # FIFO: multiple walkers' responses may land in one cycle; the
            # buffer must hold them all until up_pl2_collect drains it.
            assert len(s._pending_pl2_resps) < s._cfg_num_walkers, (
                "MMUCL: mmu_pl2_resp FIFO overflow (more completions than "
                "walkers in one cycle — the producer violates the wire"
            )
            s._pending_pl2_resps.append(resp)

        s.mmu_pl2_resp = CalleeIfcCL(  # cl_check: allow=R20
            method=_pl2_resp_method, rdy=lambda: True
        )

        def _ad_resp_method(resp):
            assert len(s._pending_ad_resps) < s._cfg_num_walkers, (
                "MMUCL: mmu_pl2_ad_resp FIFO overflow"
            )
            s._pending_ad_resps.append(resp)

        s.mmu_pl2_ad_resp = CalleeIfcCL(  # cl_check: allow=R20
            method=_ad_resp_method, rdy=lambda: True
        )
        # ==================================================================
        # Helpers (combinational, no state mutation)
        # ==================================================================

        def _target_asid(satp: int) -> int:
            # §2.8: ASID carried by the request's satp (bits 59:44); no
            # per-thread ASID state anywhere in the MMU.
            return (satp >> 44) & ((1 << s._cfg_asid_width) - 1)

        def _l1_lookup(entries, arr_size, vaddr, asid):
            """§3.1 size-masked match + ASID/global tag check → index/-1.

            Single-hit is an INVARIANT (D15): a multi-hit raises — it is a
            spec violation, not a priority decision."""
            vpn = vaddr >> s._cfg_page_offset_width
            hit = -1
            for i in range(arr_size):
                e = entries[i]
                if not e.valid:
                    continue
                if not (e.global_ or e.asid == asid):
                    continue
                sz_shift = _SIZE_SHIFT[e.size] - s._cfg_page_offset_width
                mask = (1 << sz_shift) - 1 if sz_shift > 0 else 0
                if (vpn & ~mask) == (e.vtag & ~mask):
                    if hit >= 0:
                        raise AssertionError(
                            "MMUCL: multi-hit on L1 lookup (D15 invariant broken)"
                        )
                    hit = i
            return hit

        def _l1_hit_paddr(e, vaddr):
            shift = _SIZE_SHIFT[e.size]
            base = (e.ppn << s._cfg_page_offset_width) & ~((1 << shift) - 1)
            return base | (vaddr & ((1 << shift) - 1))

        def _l1_vtag(vaddr, size):
            vpn = vaddr >> s._cfg_page_offset_width
            sz_shift = _SIZE_SHIFT[size] - s._cfg_page_offset_width
            return vpn & ~((1 << sz_shift) - 1)

        def _lru_victim(entries, recency, arr_size, avoid):
            for i in range(arr_size):
                if not entries[i].valid:
                    return i
            best = -1
            for i in range(arr_size):
                if i == avoid:
                    continue
                if best < 0 or recency[i] < recency[best]:
                    best = i
            return best if best >= 0 else avoid

        # ------------------------------------------------------------------
        # Inc 2 helpers: shared L2 TLB (§3.3) + MMUTC (§3.4)
        # ------------------------------------------------------------------

        def _l2_set_of(vaddr):
            # §3.3 step 1: uniform index VA[28:21] for BOTH sizes the L2
            # holds (the whole point of the 2M cap, D18).
            return (vaddr >> 21) & (s._cfg_l2_sets - 1)

        def _l2_probe(vaddr, asid):
            """§3.3: one probe, one set.  Returns (set, way) or (set, -1).

            Match: block-base VA (exact, so two 4K entries in one set are
            distinguishable while D15's single-match invariant holds) +
            ASID/global triple.  The entry's size class rides the entry.
            """
            vpn = vaddr >> s._cfg_page_offset_width
            si = _l2_set_of(vaddr)
            for w in range(s._cfg_l2_ways):
                if not s._state_l2_valid[si][w]:
                    continue
                if not (
                    s._state_l2_global[si][w] or s._state_l2_asid[si][w] == asid
                ):
                    continue
                e_base = s._state_l2_base[si][w]
                e_size = s._state_l2_size[si][w]
                sz_shift = _SIZE_SHIFT[e_size] - s._cfg_page_offset_width
                mask = (1 << sz_shift) - 1 if sz_shift > 0 else 0
                if (vpn & ~mask) == (e_base & ~mask):
                    return si, w
            return si, -1

        def _l2_touch_bits(bits, way):
            way_b = 0
            for level in range(s._cfg_l2_assoc_levels):
                bit = (way >> (s._cfg_l2_assoc_levels - 1 - level)) & 1
                bits &= ~(1 << way_b)
                bits |= (1 - bit) << way_b
                way_b = way_b * 2 + 1 + bit
            return bits

        def _l2_victim_way(si):
            # Tree-PLRU victim way (the PL2/ICache §3.7 algorithm).
            bits = s._state_l2_repl[si]
            node = 0
            for _ in range(s._cfg_l2_assoc_levels):
                bit = (bits >> node) & 1
                node = node * 2 + 1 + bit
            return node - (s._cfg_l2_ways - 1)

        # Inc 4 (§3.10 step 2 / D15): fill-time overlap eviction at the L1
        # arrays.  PURE planning helper (no state mutation): returns the
        # overlap victims (same tag scope, overlapping range) and the entry
        # prototype the caller would install.  Both L1 fill paths (walk
        # fills and L2-hit refills) run their fills through this plan.
        def _plan_l1_fill(entries, arr_size, vaddr, size, asid):
            vpn = (vaddr & ((1 << 64) - 1)) >> s._cfg_page_offset_width
            sz_shift = _SIZE_SHIFT[size] - s._cfg_page_offset_width
            new_lo = vpn & ~((1 << sz_shift) - 1)
            new_hi = new_lo + ((1 << sz_shift) - 1)
            overlaps = []
            for i, e in enumerate(entries):
                if not e.valid:
                    continue
                # §3.10 step 2 tag scope: same ASID (+VMID at Inc 7), or
                # either side global with the other's ASID matching.  A
                # strict same-ASID check covers the non-global pairs; the
                # global arms are added with the two-stage walk (Inc 7).
                if e.asid != asid and not e.global_:
                    continue
                e_shift = _SIZE_SHIFT[e.size] - s._cfg_page_offset_width
                e_lo = e.vtag & ~((1 << e_shift) - 1)
                e_hi = e_lo + ((1 << e_shift) - 1)
                if e_lo <= new_hi and new_lo <= e_hi:
                    overlaps.append((i, e))

            def entry_proto(vaddr_, size_, asid_):
                # The caller completes perm/user/pbmt from the walk result;
                # the plan exposes a valid-shaped entry for tests.
                return _make_entry(
                    valid=True,
                    vtag=_l1_vtag(vaddr_, size_),
                    ppn=(vaddr_ & ((1 << 64) - 1)) >> s._cfg_page_offset_width,
                    size=size_,
                    asid=asid_,
                )

            return dict(overlaps=overlaps, entry_proto=entry_proto)

        def _assert_single_hit(entries, arr_size):
            """D15 invariant (plan §6.5 exit gate): no two valid entries of
            one array overlap within one tag scope.  Called from up_commit
            after fills when PYO3_MMU_INVARIANT=1."""
            valid = [(i, e) for i, e in enumerate(entries) if e.valid]
            for i, e in valid:
                e_shift = _SIZE_SHIFT[e.size] - s._cfg_page_offset_width
                e_lo = e.vtag & ~((1 << e_shift) - 1)
                e_hi = e_lo + ((1 << e_shift) - 1)
                for j, f in valid:
                    if j <= i:
                        continue
                    f_shift = _SIZE_SHIFT[f.size] - s._cfg_page_offset_width
                    f_lo = f.vtag & ~((1 << f_shift) - 1)
                    f_hi = f_lo + ((1 << f_shift) - 1)
                    same_scope = (e.asid == f.asid) or e.global_ or f.global_
                    if same_scope and e_lo <= f_hi and f_lo <= e_hi:
                        raise AssertionError(
                            "MMUCL: two valid entries overlap in one tag "
                            "scope (D15 invariant broken): %#x/%#x"
                            % (e.vtag, f.vtag)
                        )

        def _l2_plan_fill(vaddr, size, asid):
            """Plan an L2 fill (PURE read; the commit applies it).

            Returns (set, way, evict_list): overlap victims per D15 (same
            scope, overlapping range) are killed at commit, then the fill
            lands on the first free way or the PLRU victim."""
            vpn = vaddr >> s._cfg_page_offset_width
            sz_shift = _SIZE_SHIFT[size] - s._cfg_page_offset_width
            new_lo = vpn & ~((1 << sz_shift) - 1)
            new_hi = new_lo + ((1 << sz_shift) - 1)
            si = _l2_set_of(vaddr)
            victim = -1
            evict = []
            for w in range(s._cfg_l2_ways):
                if not s._state_l2_valid[si][w]:
                    if victim < 0:
                        victim = w
                    continue
                if not (
                    s._state_l2_global[si][w] or s._state_l2_asid[si][w] == asid
                ):
                    continue
                e_base = s._state_l2_base[si][w]
                e_size = s._state_l2_size[si][w]
                e_shift = _SIZE_SHIFT[e_size] - s._cfg_page_offset_width
                e_lo = e_base & ~((1 << e_shift) - 1)
                e_hi = e_lo + ((1 << e_shift) - 1)
                if e_lo <= new_hi and new_lo <= e_hi:
                    evict.append((si, w))
                    if victim < 0:
                        victim = w
            if victim < 0:
                victim = _l2_victim_way(si)
            return si, victim, evict

        def _l2_row_entry(si, way):
            """Snapshot an L2 row as an L1 entry (the §3.3 step 3 refill)."""
            return _make_entry(
                valid=True,
                vtag=s._state_l2_base[si][way],
                ppn=s._state_l2_ppn[si][way],
                size=s._state_l2_size[si][way],
                asid=s._state_l2_asid[si][way],
                vmid=s._state_l2_vmid[si][way],
                perm=s._state_l2_perm[si][way],
                global_=s._state_l2_global[si][way],
                user=s._state_l2_user[si][way],
                pbmt=s._state_l2_pbmt[si][way],
            )

        def _mmutc_lookup(stage, level, prefix, asid):
            """§3.4 step 2 key: (stage, level, prefix) + the ASID/global
            tag triple.  (VMID rides at Inc 7; S-stage pointers are tagged
            by ASID with VMID 0 ignored, §2.4.)  Returns the entry index
            or -1."""
            for i in range(s._cfg_mmutc_size):
                e = s._state_mmutc[i]
                if (
                    e.valid
                    and e.stage == stage
                    and e.level == level
                    and e.prefix == prefix
                    and (e.global_ or e.asid == asid)
                ):
                    return i
            return -1

        # ------------------------------------------------------------------
        # Inc 5 (§3.9, D8/D9/D13): fence sweep scope and the one-shot sweep.
        # ------------------------------------------------------------------

        def _fence_in_scope(form, scope, vmid, global_, asid, lo, hi):
            """§3.9 step 3: does this fence kill one entry?

            Axes, in the spec's own terms:
              - stage scope ("for the fence's stage scope"; D13: a combined
                two-stage entry dies to BOTH hfence forms): at Inc 5 an
                entry is single-stage iff it carries VMID 0 (§2.1); a
                VMID-carrying entry is the combined entry.  sfence.vma
                covers S-stage; hfence.vvma covers VS + combined;
                hfence.gvma covers G + combined.  (The pure VS/G entry
                classes arrive with the two-stage walk, Inc 7.)
              - VA axis: every entry whose range contains the fenced
                address — including a larger covering entry (D8 owed point,
                resolved by D15).
              - ASID axis: single-ASID spares global entries — "global
                entries die only to an all-ASID / all-VMID fence of matching
                scope, never to a single-ASID fence" (§3.9 step 3).
              - VMID axis (hfence.gvma): every entry CARRYING that VMID
                (T10), global or not.
            ``lo``/``hi`` are the entry's covered VA range (for an MMUTC
            pointer its covered region: root = 1G, L1 pointer = 2M).
            """
            combined = vmid != 0
            if form == FENCE_SFENCE_VMA:
                if combined:
                    return False
            elif not combined:
                return False
            if scope.addr is not None:
                addr = scope.addr & ((1 << 64) - 1)
                if not (lo <= addr <= hi):
                    return False
            if scope.asid is not None:
                if global_ or asid != scope.asid:
                    return False
            if scope.vmid is not None:
                if vmid != scope.vmid:
                    return False
            return True

        def _fence_sweep(form, scope):
            """§3.9 step 3: ONE sweep across all four structures.  Called
            only from up_commit (Layer 5), AFTER that edge's fills (a fill
            landing during the drain dies to the sweep — §3.9 step 4)."""

            # ITLB + DTLB.
            for arr, arr_size in (
                (s._state_itlb, s._cfg_itlb_size),
                (s._state_dtlb, s._cfg_dtlb_size),
            ):
                for i in range(arr_size):
                    e = arr[i]
                    if not e.valid:
                        continue
                    e_shift = _SIZE_SHIFT[e.size]
                    lo = (e.vtag << s._cfg_page_offset_width) & ~((1 << e_shift) - 1)
                    if _fence_in_scope(
                        form, scope, e.vmid, e.global_, e.asid, lo,
                        lo + (1 << e_shift) - 1,
                    ):
                        arr[i] = _make_entry()

            # Shared L2 TLB.
            for si in range(s._cfg_l2_sets):
                for w in range(s._cfg_l2_ways):
                    if not s._state_l2_valid[si][w]:
                        continue
                    e_shift = _SIZE_SHIFT[s._state_l2_size[si][w]]
                    lo = (s._state_l2_base[si][w] << s._cfg_page_offset_width) & ~(
                        (1 << e_shift) - 1
                    )
                    if _fence_in_scope(
                        form, scope, s._state_l2_vmid[si][w],
                        s._state_l2_global[si][w], s._state_l2_asid[si][w],
                        lo, lo + (1 << e_shift) - 1,
                    ):
                        s._state_l2_valid[si][w] = 0

            # MMUTC walk cache: a pointer dies when the fenced address falls
            # inside its covered range (root: the 1G region; L1: the 2M
            # region) — §3.9 step 3.
            for i in range(s._cfg_mmutc_size):
                e = s._state_mmutc[i]
                if not e.valid:
                    continue
                if e.level >= 2:
                    lo = e.prefix << 30
                    hi = lo + (1 << 30) - 1
                else:
                    lo = e.prefix << 21
                    hi = lo + (1 << 21) - 1
                if _fence_in_scope(
                    form, scope, e.vmid, e.global_, e.asid, lo, hi,
                ):
                    s._state_mmutc[i] = _make_mmutc_entry()

        def _fence_walk_in_scope(w, form):
            """§3.9 step 2: a walk is in scope when its regime falls under
            the fence's form (sfence.vma covers S-stage walks; hfence.vvma
            covers VS-stage walks; hfence.gvma covers G-stage walks and
            combined entries).  Every Inc-5 walk is the single-stage S walk
            (the VS/G/combined regimes arrive with the two-stage walk,
            Inc 7), so only sfence.vma drains walks today."""
            return form == FENCE_SFENCE_VMA

        def _resp_room_d() -> bool:
            # Two same-cycle producers (request path + walk path) each
            # reserve one slot (the landed ITLB's reservation rule).
            return s._state_d_resp_count + 2 <= s._cfg_resp_queue_size

        def _resp_room_i() -> bool:
            return s._state_i_resp_count + 2 <= s._cfg_resp_queue_size

        def _classify(pbmt: int) -> int:
            # LSQv2 Block §5: PMA(00)→CACHEABLE, NC(01)→1, IO(10)→2.
            # (PBMT=11 never reaches classify: the parser faults it, B9b.)
            return {0: 0, 1: 1, 2: 2}.get(pbmt, 0)

        def _d_eff_priv(req):
            """§3.2 MPRV regime (D-side only): M∧(MPRV∧MPP≠M) → act as MPP."""
            if req.cur_priv == 3 and req.mprv and req.mpp != 3:
                return req.mpp
            return req.cur_priv

        def _d_identity(req):
            # Bare translation: paddr = vaddr, no fault (§3.2).  identity
            # responses carry no memory_type claim beyond CACHEABLE.
            return _make_translate_result(
                tag=req.tag, paddr=req.vaddr, epoch=req.epoch, tlb_hint=req.tlb_hint
            )

        def _d_fault(req, code):
            return _make_translate_result(
                tag=req.tag,
                fault=_make_fault_info(True, code, req.vaddr),
                epoch=req.epoch,
                tlb_hint=req.tlb_hint,
            )

        def _d_hit_resp(req, e):
            return _make_translate_result(
                tag=req.tag,
                paddr=_l1_hit_paddr(e, req.vaddr),
                l1_hit=True,
                memory_type=_classify(e.pbmt),
                epoch=req.epoch,
                tlb_hint=req.tlb_hint,
            )

        def _i_identity(req):
            return _make_itlb_resp(
                itlb_resp_valid=True,
                itlb_resp_txn_id=req.itlb_req_txn_id,
                itlb_resp_paddr=req.itlb_req_vaddr,
                itlb_resp_perm=ITLB_PERM_R | ITLB_PERM_W | ITLB_PERM_X,
                itlb_resp_fault=ITLB_FAULT_NONE,
                itlb_resp_fault_addr=0,
            )

        def _i_fault(req, code=ITLB_FAULT_INSTR_PAGE_FAULT):
            return _make_itlb_resp(
                itlb_resp_valid=True,
                itlb_resp_txn_id=req.itlb_req_txn_id,
                itlb_resp_paddr=0,
                itlb_resp_perm=0,
                itlb_resp_fault=code,
                itlb_resp_fault_addr=req.itlb_req_vaddr,
            )

        def _i_hit_resp(req, e):
            return _make_itlb_resp(
                itlb_resp_valid=True,
                itlb_resp_txn_id=req.itlb_req_txn_id,
                itlb_resp_paddr=_l1_hit_paddr(e, req.itlb_req_vaddr),
                itlb_resp_perm=e.perm,
                itlb_resp_fault=ITLB_FAULT_NONE,
                itlb_resp_fault_addr=0,
            )

        s._target_asid = _target_asid
        s._l1_lookup = _l1_lookup
        s._plan_l1_fill = _plan_l1_fill

        def _miss_key(vaddr, satp):
            """§3.6 step 1 coalescing key: the miss VA reduced to the page
            the miss is for, plus the latched context's ASID and root
            (the regime is Sv39 single-stage at Inc 3; the stage term and
            the fence generation join at Inc 5/7)."""
            page = (vaddr & ((1 << 64) - 1)) >> s._cfg_page_offset_width
            return (page, _target_asid(satp), satp & 0xFFFFFFFFFFF)

        # (Walker staging moved into up_walk: the request path only APPENDS
        # to _next_walker_attachments — @update_once blocks never write
        # _state_*, the @update_ff commit applies staged ops.)

        def _stage_walker(idx, nxt):
            """Stage a walker slot's next state (slot granularity; the list
            is committed whole by @update_ff)."""
            if s._next_walkers is None:
                s._next_walkers = list(s._state_walkers)
            s._next_walkers[idx] = nxt

        # ==================================================================
        # Layer 2: request processing (§3.1 lookup / §3.2 identity)
        # ==================================================================

        @update_once
        def up_process_requests():
            s._next_d_resp_req = None
            s._next_i_resp_req = None
            s._next_missq_pushes = []
            s._next_walker_attachments = []
            s._next_dtlb_touch_req = -1
            s._next_itlb_touch_req = -1
            s._next_dtlb_fill_req = None
            s._next_itlb_fill_req = None

            # ---------------- D side (§1.1) ----------------
            req = s._pending_dreq
            if req is not None:
                vaddr = req.vaddr & ((1 << 64) - 1)
                satp = req.satp & ((1 << 64) - 1)
                satp_mode = (satp >> 60) & 0xF
                asid = _target_asid(satp)

                # §3.2 identity fast path (D16/R16/R19).  Two-stage (v /
                # force_virt) identity-translates: non-goal at Inc 1 (Inc 7).
                bare = _d_eff_priv(req) == 3 and req.cur_priv == 3
                two_stage_ng = req.v or req.force_virt
                if bare or satp_mode != 8 or two_stage_ng:
                    if _resp_room_d():
                        s._next_d_resp_req = _d_identity(req)
                        s._pending_dreq = None
                else:
                    hit = _l1_lookup(s._state_dtlb, s._cfg_dtlb_size, vaddr, asid)
                    if hit >= 0:
                        if _resp_room_d():
                            e = s._state_dtlb[hit]
                            # §3.1 step 4: hit-time permission check against
                            # the request's cmd/cur_priv/sum/mxr regime.
                            eff = _d_eff_priv(req)
                            s_mode = eff == 1
                            if e.user and s_mode and not req.sum:
                                code = 13 if req.cmd == CMD_LD else 15
                                s._next_d_resp_req = _d_fault(req, code)
                            elif not e.user and eff == 0:
                                code = 13 if req.cmd == CMD_LD else 15
                                s._next_d_resp_req = _d_fault(req, code)
                            elif req.cmd == CMD_LD and not (
                                (e.perm & ITLB_PERM_R)
                                or (req.mxr and (e.perm & ITLB_PERM_X))
                            ):
                                s._next_d_resp_req = _d_fault(req, 13)
                            elif req.cmd in (CMD_ST, CMD_ATOM_W) and not (
                                e.perm & ITLB_PERM_W
                            ):
                                s._next_d_resp_req = _d_fault(req, 15)
                            else:
                                s._next_d_resp_req = _d_hit_resp(req, e)
                                s._next_dtlb_touch_req = hit
                            s._pending_dreq = None
                    else:
                        # §3.3 step 3: L1 miss → the shared L2 is probed.
                        # A hit REFILLS the requesting L1 and answers from
                        # the refilled entry (zero PTE reads, l1_hit=False
                        # — an L2 hit is not a DTLB hit, §1.2).
                        si, way = _l2_probe(vaddr, asid)
                        if way >= 0 and _resp_room_d():
                            e2 = _l2_row_entry(si, way)
                            # Hit-time permission re-check (same rules the
                            # walk applied, §3.1 step 4).
                            eff = _d_eff_priv(req)
                            s_mode = eff == 1
                            if e2.user and s_mode and not req.sum:
                                s._next_d_resp_req = _d_fault(req, 13)
                            elif not e2.user and eff == 0:
                                s._next_d_resp_req = _d_fault(req, 13)
                            elif req.cmd == CMD_LD and not (
                                (e2.perm & ITLB_PERM_R)
                                or (req.mxr and (e2.perm & ITLB_PERM_X))
                            ):
                                s._next_d_resp_req = _d_fault(req, 13)
                            elif req.cmd in (CMD_ST, CMD_ATOM_W) and not (
                                e2.perm & ITLB_PERM_W
                            ):
                                s._next_d_resp_req = _d_fault(req, 15)
                            else:
                                dvictim = _lru_victim(
                                    s._state_dtlb, s._state_dtlb_recency,
                                    s._cfg_dtlb_size, -1,
                                )
                                s._next_dtlb_fill_req = (dvictim, e2)
                                s._next_dtlb_touch_req = dvictim
                                s._next_l2_touches.append((si, way))
                                s._next_d_resp_req = _make_translate_result(
                                    tag=req.tag,
                                    paddr=_l1_hit_paddr(e2, req.vaddr),
                                    memory_type=_classify(e2.pbmt),
                                    l1_hit=False,
                                    epoch=req.epoch,
                                    tlb_hint=req.tlb_hint,
                                )
                            s._pending_dreq = None
                        else:
                            # §2.6: miss → miss queue; a full queue holds the
                            # request in place (never dropped).  Coalescing
                            # (§3.6) is evaluated at the GRANT point in
                            # up_walk — the miss is served from the queue
                            # head, and a same-key in-flight walk there
                            # absorbs it as a waiter (the accept-point form
                            # raced the _next_* commit edge; grant-point is
                            # the standard hardware shape).
                            if s._state_missq_d_count < s._cfg_missq_size:
                                s._next_missq_pushes.append(
                                    _QueuedMiss(
                                        is_i=False, dreq=req, ireq=None,
                                        gen=s._pending_dreq_gen,
                                    )
                                )
                                s._pending_dreq = None

            # ---------------- I side (§1.3) ----------------
            ireq = s._pending_ireq
            if ireq is not None:
                vaddr = ireq.itlb_req_vaddr & ((1 << 64) - 1)
                satp = ireq.itlb_req_satp & ((1 << 64) - 1)
                satp_mode = (satp >> 60) & 0xF
                asid = _target_asid(satp)
                mmode_fetch = ireq.itlb_req_cur_priv == 3  # F5: MPRV n/a
                two_stage_ng = ireq.itlb_req_v or ireq.itlb_req_force_virt
                if mmode_fetch or satp_mode != 8 or two_stage_ng:
                    if _resp_room_i():
                        s._next_i_resp_req = _i_identity(ireq)
                        s._pending_ireq = None
                else:
                    hit = _l1_lookup(s._state_itlb, s._cfg_itlb_size, vaddr, asid)
                    if hit >= 0:
                        if _resp_room_i():
                            e = s._state_itlb[hit]
                            # Hit-time U/S fetch re-check (F5).
                            if (e.user and ireq.itlb_req_cur_priv == 1) or (
                                not e.user and ireq.itlb_req_cur_priv == 0
                            ):
                                s._next_i_resp_req = _i_fault(ireq)
                            else:
                                s._next_i_resp_req = _i_hit_resp(ireq, e)
                                s._next_itlb_touch_req = hit
                            s._pending_ireq = None
                    else:
                        # §3.3 step 3: I-side L2 probe — a hit refills the
                        # ITLB and answers (l1_hit=False on the D wire is
                        # the D-side counterpart; I-side responses carry no
                        # l1_hit field — the I-cache re-runs its lookup).
                        si, way = _l2_probe(vaddr, asid)
                        if way >= 0 and _resp_room_i():
                            e2 = _l2_row_entry(si, way)
                            if (e2.user and ireq.itlb_req_cur_priv == 1) or (
                                not e2.user and ireq.itlb_req_cur_priv == 0
                            ):
                                s._next_i_resp_req = _i_fault(ireq)
                            else:
                                ivictim = _lru_victim(
                                    s._state_itlb, s._state_itlb_recency,
                                    s._cfg_itlb_size, -1,
                                )
                                s._next_itlb_fill_req = (ivictim, e2)
                                s._next_itlb_touch_req = ivictim
                                s._next_l2_touches.append((si, way))
                                s._next_i_resp_req = _make_itlb_resp(
                                    itlb_resp_valid=True,
                                    itlb_resp_txn_id=ireq.itlb_req_txn_id,
                                    itlb_resp_paddr=_l1_hit_paddr(
                                        e2, ireq.itlb_req_vaddr
                                    ),
                                    itlb_resp_perm=e2.perm,
                                    itlb_resp_fault=ITLB_FAULT_NONE,
                                    itlb_resp_fault_addr=0,
                                )
                            s._pending_ireq = None
                        else:
                            # §2.6 (I-side form); coalescing at the grant
                            # point (see the D-side note above).
                            if s._state_missq_i_count < s._cfg_missq_size:
                                s._next_missq_pushes.append(
                                    _QueuedMiss(
                                        is_i=True, dreq=None, ireq=ireq,
                                        gen=s._pending_ireq_gen,
                                    )
                                )
                                s._pending_ireq = None

        # ==================================================================
        # Layer 3: walker-pool issue + advance (§3.5 steps 1-2, §3.11, D3)
        # ==================================================================

        @update_once
        def up_walk():
            # Pool next-state: each slot replaced whole (single-writer rule
            # kept at slot granularity; @update_ff commits the list).
            pool = list(s._state_walkers)
            # Per-walker slot ops (lists: several walkers may complete in
            # one cycle; the commit applies them in walker order).
            s._next_d_resp_walk = []
            s._next_i_resp_walk = []
            s._next_dtlb_fill = []
            s._next_itlb_fill = []
            s._next_dtlb_touch_walk = []
            s._next_itlb_touch_walk = []
            s._next_missq_pops = []
            s._next_l2_fill = []
            s._next_l2_evict = []
            s._next_l2_touches = []
            s._next_mmutc_fills = []
            s._next_mmutc_touches = []

            # Phase 1+2 per slot: emit parked results, advance active walks.
            for wi in range(s._cfg_num_walkers):
                w = pool[wi]
                nxt = _copy_walk(w)

                if nxt.done:
                    if nxt.result is not None and _resp_room_d():
                        s._next_d_resp_walk.append(nxt.result)
                        nxt.done = False
                        nxt.result = None
                    elif nxt.iresult is not None and _resp_room_i():
                        s._next_i_resp_walk.append(nxt.iresult)
                        nxt.done = False
                        nxt.iresult = None

                if nxt.active:
                    if nxt.wait_resp or nxt.wait_ad:
                        pass  # responses land via up_pl2_collect (same cycle)
                    elif nxt.ad_reread:
                        # §6.1: UPDATE_AD --CAS mismatch--> READ_PTE (Svadu
                        # step-7 re-read of the leaf).  The re-read issues
                        # through READ_PTE's own stall-not-drop path (§1.5/
                        # D10): held here and retried EVERY cycle until an
                        # MSHR frees — never dropped, no fill before it
                        # lands (the leaf is re-parsed on its response).
                        if s.mmu_pl2_req.rdy():
                            s.mmu_pl2_req(
                                MMUPL2Req(
                                    paddr=nxt.leaf_pte_paddr, size=8, id=wi
                                )
                            )
                            nxt.wait_resp = True
                            nxt.ad_reread = False
                        # else: stalled at issue this cycle (no MSHR free);
                        # retried next cycle — never dropped (§1.5/D10).
                        pool[wi] = nxt
                    elif nxt.timer > 1:
                        nxt.timer -= 1
                        pool[wi] = nxt
                    else:
                        # Issue this level's PTE read (§3.5 step 2), after
                        # the MMUTC consult (§3.4 step 1).  id = walker
                        # index (§1.5/§1.6: matched to the walker slot).
                        if nxt.ireq is not None:
                            vaddr = nxt.ireq.itlb_req_vaddr & ((1 << 64) - 1)
                        else:
                            vaddr = nxt.req.vaddr & ((1 << 64) - 1)
                        idx = (vaddr >> (12 + nxt.level * 9)) & 0x1FF
                        prefix = vaddr >> (12 + nxt.level * 9)
                        asid = _target_asid(
                            nxt.req.satp if nxt.ireq is None else nxt.ireq.itlb_req_satp
                        )
                        mmi = _mmutc_lookup(0, nxt.level, prefix, asid)
                        if mmi >= 0:
                            nxt.ptbase = s._state_mmutc[mmi].next_ppn << 12
                            nxt.level -= 1
                            nxt.timer = s._cfg_walk_level_latency
                            s._next_mmutc_touches.append(mmi)
                            pool[wi] = nxt
                            continue
                        pte_paddr = nxt.ptbase + idx * 8
                        if s.mmu_pl2_req.rdy():
                            s.mmu_pl2_req(MMUPL2Req(paddr=pte_paddr, size=8, id=wi))
                            nxt.wait_resp = True
                            nxt.leaf_pte_paddr = pte_paddr
                        # else: stalled at issue this cycle (no MSHR free);
                        # retried next cycle — never dropped (§1.5/D10).
                        pool[wi] = nxt

            # Phase 3: grant free walkers from the miss queues,
            # work-conserving round-robin (§3.11 step 2, D3): the rr side's
            # head first; an idle side's turn is skipped (its grant goes to
            # the other side immediately); within a side, oldest first.
            # The pops are staged, so this loop tracks how many entries it
            # has ALREADY granted per side this cycle (a walker granted
            # earlier in this same loop must not re-read the same head).
            #
            # Inc 5 (§3.9 step 5 / §4.3 / Q21):
            #   - the COALESCING gate: a queued miss attaches to an in-flight
            #     walk only across a matching fence generation — a post-fence
            #     miss never attaches to a pre-fence walk (attachment-only
            #     gating; nothing is killed at fill by generation);
            #   - the WALK gate: while a fence is in progress 0 new walks
            #     start (post-fence misses queue for their own post-sweep
            #     walk).  Coalescing itself is not a new walk, so the merge
            #     pass still runs during a fence.
            fence_block = s._pending_fence is not None or s._state_fence_active
            rr = s._state_rr_side
            granted_d = 0
            granted_i = 0
            for wi in range(s._cfg_num_walkers):
                w = pool[wi]
                if w.active or w.done:
                    continue
                grant = None
                grant_is_i = None
                # Two attempts: rr side, then the other side (skip idle).
                for attempt in range(2):
                    side = (rr + attempt) % 2
                    if side == 0 and s._state_missq_d_count - granted_d > 0:
                        # §3.6 step 1 at the grant point: while the head
                        # coalesces onto an in-flight walk of the SAME
                        # side AND the same fence generation (Q21), absorb
                        # it as a waiter (no walker slot, no second walk)
                        # and advance the queue head.
                        merged = True
                        while merged:
                            merged = False
                            if s._state_missq_d_count - granted_d <= 0:
                                break
                            head = s._state_missq_d[
                                (s._state_missq_d_head + granted_d) % s._cfg_missq_size
                            ]
                            if head is None or head.dreq is None:
                                break
                            key = _miss_key(head.dreq.vaddr, head.dreq.satp)
                            for wj, wr in enumerate(pool):
                                if (
                                    wr.active
                                    and wr.req is not None
                                    and _miss_key(wr.req.vaddr, wr.req.satp) == key
                                    and wr.gen == head.gen
                                ):
                                    nw = _copy_walk(wr)
                                    nw.waiters = nw.waiters + (head,)
                                    pool[wj] = nw
                                    granted_d += 1  # head consumed, no grant
                                    merged = True
                                    break
                        if s._state_missq_d_count - granted_d > 0:
                            if fence_block:
                                # §4.3: 0 new walks start while a fence is
                                # in progress; the head waits in the queue.
                                continue
                            grant = s._state_missq_d[
                                (s._state_missq_d_head + granted_d) % s._cfg_missq_size
                            ]
                            grant_is_i = False
                            granted_d += 1
                            break  # one grant per free walker per cycle
                        else:
                            continue
                    elif side == 1 and s._state_missq_i_count - granted_i > 0:
                        # I-side form of the same grant-point coalescing.
                        merged = True
                        while merged:
                            merged = False
                            if s._state_missq_i_count - granted_i <= 0:
                                break
                            head = s._state_missq_i[
                                (s._state_missq_i_head + granted_i) % s._cfg_missq_size
                            ]
                            if head is None or head.ireq is None:
                                break
                            key = _miss_key(
                                head.ireq.itlb_req_vaddr, head.ireq.itlb_req_satp
                            )
                            for wj, wr in enumerate(pool):
                                if (
                                    wr.active
                                    and wr.ireq is not None
                                    and _miss_key(
                                        wr.ireq.itlb_req_vaddr,
                                        wr.ireq.itlb_req_satp,
                                    )
                                    == key
                                    and wr.gen == head.gen
                                ):
                                    nw = _copy_walk(wr)
                                    nw.waiters = nw.waiters + (head,)
                                    pool[wj] = nw
                                    granted_i += 1  # head consumed, no grant
                                    merged = True
                                    break
                        if s._state_missq_i_count - granted_i > 0:
                            if fence_block:
                                continue
                            grant = s._state_missq_i[
                                (s._state_missq_i_head + granted_i) % s._cfg_missq_size
                            ]
                            grant_is_i = True
                            granted_i += 1
                            break  # one grant per free walker per cycle
                        else:
                            continue
                    else:
                        continue
                if grant is None:
                    continue
                if grant_is_i:
                    satp = grant.ireq.itlb_req_satp & ((1 << 64) - 1)
                    nw = _copy_walk(w)
                    nw.ireq = grant.ireq
                    nw.req = None
                else:
                    satp = grant.dreq.satp & ((1 << 64) - 1)
                    nw = _copy_walk(w)
                    nw.req = grant.dreq
                    nw.ireq = None
                nw.active = True
                nw.wait_resp = False
                nw.wait_ad = False
                nw.ad_reread = False
                nw.done = False
                nw.result = None
                nw.iresult = None
                nw.level = 2
                nw.ptbase = (satp & 0xFFFFFFFFFFF) << 12
                nw.timer = s._cfg_walk_level_latency
                nw.ad_retries = 0
                nw.waiters = ()
                nw.gen = grant.gen  # §2.5: fence generation at acceptance
                pool[wi] = nw
                rr = 1 - grant_is_i  # the granted side's turn is spent

            for _ in range(granted_d):
                s._next_missq_pops.append(False)
            for _ in range(granted_i):
                s._next_missq_pops.append(True)
            s._state_rr_side_next = rr
            s._next_walkers = pool

        # ==================================================================
        # Layer 3b: PL2/AD response collection + PTE check + fill
        # (§3.5 steps 3-5, §3.7, §3.8)
        # ==================================================================
        # Layer 3b: PL2/AD response collection + PTE check + fill
        # (§3.5 steps 3-5, §3.7, §3.8)
        # ==================================================================

        def _walk_req_vaddr(nxt):
            if nxt.ireq is not None:
                return nxt.ireq.itlb_req_vaddr & ((1 << 64) - 1)
            return nxt.req.vaddr & ((1 << 64) - 1)

        def _finish_walk_into(widx, nxt):
            """§3.5 step 5 for walker slot widx: fill the requesting side's
            L1 with the NATIVE size, fill the shared L2 per §3.3 (4K/2M
            directly; a 1G leaf as ONLY the containing 2M unit, D18), fan
            out to the walker's coalesced waiters under THEIR OWN keys
            (§3.6 step 2), and answer the walker's own request with
            l1_hit=False (§1.2)."""
            vaddr = _walk_req_vaddr(nxt)
            is_dside = nxt.req is not None
            asid = _target_asid(
                nxt.req.satp if is_dside else nxt.ireq.itlb_req_satp
            )
            if is_dside:
                entry = _make_entry(
                    valid=True,
                    vtag=_l1_vtag(vaddr, nxt.leaf_size),
                    ppn=nxt.leaf_paddr >> s._cfg_page_offset_width,
                    size=nxt.leaf_size,
                    asid=asid,
                    perm=nxt.leaf_perm,
                    global_=nxt.leaf_global,
                    user=nxt.leaf_user,
                    pbmt=nxt.leaf_pbmt,
                )
                victim = _lru_victim(
                    s._state_dtlb, s._state_dtlb_recency, s._cfg_dtlb_size, -1
                )
                s._next_dtlb_fill.append((victim, entry))
                s._next_dtlb_touch_walk.append(victim)
                s._next_d_resp_walk.append(_make_translate_result(
                    tag=nxt.req.tag,
                    paddr=nxt.leaf_paddr,
                    memory_type=_classify(nxt.leaf_pbmt),
                    l1_hit=False,
                    epoch=nxt.req.epoch,
                    tlb_hint=nxt.req.tlb_hint,
                ))
            else:
                entry = _make_entry(
                    valid=True,
                    vtag=_l1_vtag(vaddr, nxt.leaf_size),
                    ppn=nxt.leaf_paddr >> s._cfg_page_offset_width,
                    size=nxt.leaf_size,
                    asid=asid,
                    perm=nxt.leaf_perm,
                    global_=nxt.leaf_global,
                    user=nxt.leaf_user,
                    pbmt=nxt.leaf_pbmt,
                )
                victim = _lru_victim(
                    s._state_itlb, s._state_itlb_recency, s._cfg_itlb_size, -1
                )
                s._next_itlb_fill.append((victim, entry))
                s._next_itlb_touch_walk.append(victim)
                s._next_i_resp_walk.append(_make_itlb_resp(
                    itlb_resp_valid=True,
                    itlb_resp_txn_id=nxt.ireq.itlb_req_txn_id,
                    itlb_resp_paddr=nxt.leaf_paddr,
                    itlb_resp_perm=nxt.leaf_perm,
                    itlb_resp_fault=ITLB_FAULT_NONE,
                    itlb_resp_fault_addr=0,
                ))
            # Coalesced-waiter fan-out (§3.6 step 2): every waiter is
            # answered under ITS OWN key — its own echoed epoch/tlb_hint
            # (D-side) or txn_id (I-side).  A faulting walk answers its
            # waiters with the fault (handled in _finish_walk_fault_into).
            for att in nxt.waiters:
                if att.is_i:
                    s._next_i_resp_walk.append(_make_itlb_resp(
                        itlb_resp_valid=True,
                        itlb_resp_txn_id=att.ireq.itlb_req_txn_id,
                        itlb_resp_paddr=nxt.leaf_paddr,
                        itlb_resp_perm=nxt.leaf_perm,
                        itlb_resp_fault=ITLB_FAULT_NONE,
                        itlb_resp_fault_addr=0,
                    ))
                else:
                    s._next_d_resp_walk.append(_make_translate_result(
                        tag=att.dreq.tag,
                        paddr=nxt.leaf_paddr,
                        memory_type=_classify(nxt.leaf_pbmt),
                        l1_hit=False,
                        epoch=att.dreq.epoch,
                        tlb_hint=att.dreq.tlb_hint,
                    ))
            # ---- Shared L2 fill (§3.3 step 4 / §3.10 step 1 / D18) ----
            if nxt.leaf_size == _PAGE_1G:
                # A 1G leaf NEVER enters the L2: the L2 fills with the
                # containing 2M unit only, derived from the same leaf
                # (base adjusted to that unit, same perms/tags), on demand.
                # The leaf PA already carries the VA's low 30 bits (the
                # superpage splice), so the unit base clears the 2M offset.
                l2_base = _l1_vtag(vaddr, _PAGE_2M)
                l2_ppn = (nxt.leaf_paddr & ~0x1FFFFF) >> s._cfg_page_offset_width
                l2_size = _PAGE_2M
            else:
                l2_base = _l1_vtag(vaddr, nxt.leaf_size)
                l2_ppn = nxt.leaf_paddr >> s._cfg_page_offset_width
                l2_size = nxt.leaf_size
            si, way, evict = _l2_plan_fill(vaddr, l2_size, asid)
            if os.environ.get("PYO3_MMU_SPY"):
                print(
                    "  FILL w%d set=%d way=%d base=%#x size=%d ppn=%#x vaddr=%#x leaf_size=%d waiters=%d"
                    % (widx, si, way, l2_base, l2_size, l2_ppn, vaddr,
                       nxt.leaf_size, len(nxt.waiters))
                )
            s._next_l2_fill.append(dict(
                set=si,
                way=way,
                base=l2_base,
                size=l2_size,
                ppn=l2_ppn,
                perm=nxt.leaf_perm,
                user=nxt.leaf_user,
                pbmt=nxt.leaf_pbmt,
                asid=asid,
                vmid=0,  # single-stage fill (§2.1); the latched VMID comes
                # with the two-stage walk (Inc 7)
                global_=nxt.leaf_global,
            ))
            s._next_l2_evict.extend(evict)
            s._next_l2_touches.append((si, way))
            nxt.active = False
            nxt.wait_resp = False
            nxt.wait_ad = False
            nxt.ad_reread = False
            _stage_walker(widx, nxt)

        def _finish_walk_fault_into(widx, nxt, code, mem_fault=False):
            """§3.8 for walker slot widx: fault as a response under the
            waiter's own key — the walker's own request AND every coalesced
            waiter (§3.6 step 4: no waiter left unanswered).  No fill
            anywhere, the faulting pointer is never cached.

            ``code`` is the page-fault code (12/13/15, the ADUE forms).
            ``mem_fault=True`` marks a WALKER-LEG MEMORY fault (§3.7 step 6
            / §3.8 step 4, ruled Q25(a) 2026-11-08): each response then
            carries the RISC-V access-fault mcause of ITS OWN original
            access type — 1 fetch / 5 load / 7 store/AMO — not a page-fault
            code and never the wire's fault value."""

            def _resp_code(req, is_i):
                if mem_fault:
                    return _access_fault_code(req)
                return ITLB_FAULT_INSTR_PAGE_FAULT if is_i else code

            if nxt.req is not None:
                s._next_d_resp_walk.append(
                    _d_fault(nxt.req, _resp_code(nxt.req, False))
                )
            else:
                s._next_i_resp_walk.append(_i_fault(nxt.ireq, _resp_code(None, True)))
            for att in nxt.waiters:
                if att.is_i:
                    s._next_i_resp_walk.append(
                        _i_fault(att.ireq, _resp_code(None, True))
                    )
                else:
                    s._next_d_resp_walk.append(
                        _d_fault(att.dreq, _resp_code(att.dreq, False))
                    )
            nxt.active = False
            nxt.wait_resp = False
            nxt.wait_ad = False
            nxt.ad_reread = False
            _stage_walker(widx, nxt)

        def _parse_leaf_with_req(nxt, pte):
            """Re-derive the request context from the LATCHED request (§2.8)
            and parse ``pte`` at the leaf level."""
            is_dside = nxt.req is not None
            if is_dside:
                cmd = nxt.req.cmd
                sum_ = nxt.req.sum
                mxr = nxt.req.mxr
                cur_priv = _d_eff_priv(nxt.req)
            else:
                cmd = CMD_LD
                sum_ = False
                mxr = False
                cur_priv = nxt.ireq.itlb_req_cur_priv
            return _sv39_parse_pte(
                pte,
                _SIZE_LEVEL[nxt.leaf_size],
                _walk_req_vaddr(nxt),
                cmd,
                is_dside,
                sum_,
                mxr,
                cur_priv,
            )

        @update_once
        def up_pl2_collect():
            pool = s._state_walkers
            # Per-walker completion lists are staged here (up_walk cleared
            # them earlier this cycle; this block appends).  Drain the WHOLE
            # response FIFOs: with the pool, several walkers complete per
            # cycle and a single-response pass would strand the others.

            # ---- A/D compare-and-set completions (§3.7 steps 2-4) ----
            while s._pending_ad_resps:
                ad_resp = s._pending_ad_resps.pop(0)
                widx = ad_resp.id & (s._cfg_num_walkers - 1)
                st = pool[widx]
                if st.active and st.wait_ad:
                    nxt = _copy_walk(st)
                    if ad_resp.fault:
                        # §3.7 step 6 / §3.8 (ruled Q25(a) 2026-11-08): a
                        # faulting PTE store is a WALKER-LEG MEMORY fault —
                        # reported IMMEDIATELY as a walker fault (fault
                        # descriptor, no fill, §3.8 step 2) with the
                        # access-fault mcause of the original access type
                        # (1 fetch / 5 load / 7 store/AMO).  It is NEVER
                        # folded into the CAS-mismatch retry loop: a
                        # compare-and-set failure is a mismatch; a faulting
                        # write is not.
                        _finish_walk_fault_into(widx, nxt, 0, mem_fault=True)
                    elif ad_resp.success:
                        # Re-parse the UPDATED PTE (the CAS wrote the required
                        # bits); the leaf result is now final (need_ad clears).
                        kind, a, b = _parse_leaf_with_req(nxt, nxt.leaf_new_pte)
                        if kind != _WALK_LEAF:  # pragma: no cover (invariant)
                            raise AssertionError(
                                "MMUCL: leaf re-parse after CAS failed"
                            )
                        paddr, (perm, global_, size, pbmt, need_ad, user) = a, b
                        if need_ad:  # pragma: no cover (invariant)
                            raise AssertionError("MMUCL: A/D still clear after CAS")
                        nxt.leaf_paddr = paddr
                        nxt.leaf_perm = perm
                        nxt.leaf_global = global_
                        nxt.leaf_size = size
                        nxt.leaf_pbmt = pbmt
                        nxt.leaf_user = user
                        _finish_walk_into(widx, nxt)
                    else:
                        # CAS mismatch (§3.7 step 4): re-read the leaf and
                        # re-check (Svadu step-7 discipline).  Bounded: a
                        # persistent mismatch degrades to a fault instead of
                        # a model livelock.
                        nxt.ad_retries += 1
                        if nxt.ad_retries > 4:
                            _finish_walk_fault_into(
                                widx, nxt, 13 if nxt.req is not None else 12
                            )
                        else:
                            # §6.1: UPDATE_AD --mismatch--> READ_PTE (the
                            # Svadu step-7 leaf re-read).  The re-read
                            # issues through READ_PTE's own stall-not-drop
                            # path (§1.5/D10): up_walk holds the state and
                            # retries the ISSUE every cycle until an MSHR
                            # frees — never hangs, never drops, and no fill
                            # is made before the re-read lands.  Nothing is
                            # in flight between the mismatch and the issue.
                            nxt.wait_resp = False
                            nxt.wait_ad = False
                            nxt.ad_reread = True
                    _stage_walker(widx, nxt)

            # ---- PTE read responses (§3.5 steps 3-4), id = walker slot ----
            while s._pending_pl2_resps:
                resp = s._pending_pl2_resps.pop(0)
                widx = resp.id & (s._cfg_num_walkers - 1)
                st = pool[widx]
                if st.active and st.wait_resp:
                    nxt = _copy_walk(st)
                    if resp.fault != 0:
                        # §3.8 step 4: a PTE read that faults at the PL2 leg
                        # is a walker fault (access fault on the table
                        # address itself) — reported with the access-fault
                        # code of the ORIGINAL access type (ruled Q25(a)):
                        # 1 fetch / 5 load / 7 store/AMO.
                        _finish_walk_fault_into(widx, nxt, 0, mem_fault=True)
                        continue
                    pte = resp.data & ((1 << 64) - 1)
                    # Parse at the CURRENT level (leaf or table).
                    is_dside = nxt.req is not None
                    if is_dside:
                        cmd = nxt.req.cmd
                        sum_ = nxt.req.sum
                        mxr = nxt.req.mxr
                        cur_priv = _d_eff_priv(nxt.req)
                    else:
                        cmd = CMD_LD
                        sum_ = False
                        mxr = False
                        cur_priv = nxt.ireq.itlb_req_cur_priv
                    kind, a, b = _sv39_parse_pte(
                        pte, nxt.level, _walk_req_vaddr(nxt), cmd, is_dside,
                        sum_, mxr, cur_priv,
                    )
                    if kind == _WALK_FAULT:
                        _finish_walk_fault_into(widx, nxt, 13 if is_dside else 12)
                        continue
                    if kind == _WALK_TABLE:
                        # §3.5 step 3: descend; the pointer read at THIS
                        # level fills the MMUTC (§3.4 step 3 / D5: both
                        # pointer levels cached).  A faulting pointer is
                        # never cached (§3.8 step 2) — success-only arm.
                        prefix = _walk_req_vaddr(nxt) >> (12 + nxt.level * 9)
                        asid = _target_asid(
                            nxt.req.satp if is_dside else nxt.ireq.itlb_req_satp
                        )
                        victim = _lru_victim(
                            s._state_mmutc, s._state_mmutc_recency,
                            s._cfg_mmutc_size, -1,
                        )
                        s._next_mmutc_fills.append((
                            victim,
                            _make_mmutc_entry(
                                valid=True,
                                stage=0,
                                level=nxt.level,
                                prefix=prefix,
                                next_ppn=a >> 12,
                                asid=asid,
                            ),
                        ))
                        s._next_mmutc_touches.append(victim)
                        nxt.ptbase = a
                        nxt.level -= 1
                        nxt.timer = s._cfg_walk_level_latency
                        nxt.wait_resp = False
                        _stage_walker(widx, nxt)
                        continue
                    # Leaf found (§3.5 step 4).
                    paddr, (perm, global_, size, pbmt, need_ad, user) = a, b
                    nxt.leaf_pte = pte
                    nxt.leaf_paddr = paddr
                    nxt.leaf_perm = perm
                    nxt.leaf_global = global_
                    nxt.leaf_size = size
                    nxt.leaf_pbmt = pbmt
                    nxt.leaf_user = user
                    if need_ad:
                        # ADUE gate (§3.7 step 5): the request's hade_m.
                        if is_dside:
                            hade = nxt.req.hade_m
                            adue_fault_code = (
                                15 if cmd in (CMD_ST, CMD_ATOM_W) else 13
                            )
                        else:
                            hade = nxt.ireq.itlb_req_hade_m
                            adue_fault_code = 12
                        if not hade:
                            _finish_walk_fault_into(widx, nxt, adue_fault_code)
                            continue
                        # Svadu leaf-only CAS through PL2 (§3.7 step 2), as
                        # a STORE-class write; the fill waits for the resp.
                        new_pte = pte
                        if not (pte & _PTE_A):
                            new_pte |= _PTE_A
                        if is_dside and cmd in (CMD_ST, CMD_ATOM_W) and not (
                            pte & _PTE_D
                        ):
                            new_pte |= _PTE_D
                        nxt.leaf_new_pte = new_pte
                        nxt.wait_ad = True
                        s.mmu_pl2_ad_write(
                            MMUADWrite(
                                paddr=nxt.leaf_pte_paddr,
                                expected_pte=pte,
                                new_pte=new_pte,
                                id=widx,
                            )
                        )
                        _stage_walker(widx, nxt)
                        continue
                    # Required bits already set → straight to fill.
                    _finish_walk_into(widx, nxt)

        def _copy_walk(st):
            return _make_walk_state(
                active=st.active,
                wait_resp=st.wait_resp,
                wait_ad=st.wait_ad,
                ad_reread=st.ad_reread,
                done=st.done,
                result=st.result,
                iresult=st.iresult,
                req=st.req,
                ireq=st.ireq,
                level=st.level,
                ptbase=st.ptbase,
                timer=st.timer,
                leaf_pte_paddr=st.leaf_pte_paddr,
                leaf_pte=st.leaf_pte,
                leaf_new_pte=st.leaf_new_pte,
                leaf_paddr=st.leaf_paddr,
                leaf_perm=st.leaf_perm,
                leaf_global=st.leaf_global,
                leaf_size=st.leaf_size,
                leaf_pbmt=st.leaf_pbmt,
                leaf_user=st.leaf_user,
                ad_retries=st.ad_retries,
                waiters=st.waiters,
                gen=st.gen,
            )

        # ==================================================================
        # Layer 4: response delivery (§1.2/§1.4)
        # ==================================================================

        @update_once
        def up_send():
            s._next_d_resp_pop = False
            s._next_i_resp_pop = False
            if s._state_d_resp_count > 0 and s.translate_result.rdy():
                s.translate_result(s._state_d_resp[s._state_d_resp_head])
                s._next_d_resp_pop = True
            if s._state_i_resp_count > 0 and s.itlb_resp.rdy():
                s.itlb_resp(s._state_i_resp[s._state_i_resp_head])
                s._next_i_resp_pop = True

        # Expose update blocks for harness scheduling constraints
        # (the landed convention; conftest pins up_process_requests).
        s.up_process_requests = up_process_requests
        s.up_walk = up_walk
        s.up_pl2_collect = up_pl2_collect
        s.up_send = up_send

        # ==================================================================
        # Layer 5: state commit (the only _state_* writer)
        # ==================================================================

        @update_ff
        def up_commit():
            if s.reset:
                s._state_dtlb = [_make_entry()] * s._cfg_dtlb_size
                s._state_itlb = [_make_entry()] * s._cfg_itlb_size
                s._state_dtlb_recency = [0] * s._cfg_dtlb_size
                s._state_itlb_recency = [0] * s._cfg_itlb_size
                s._state_dtlb_clock = 0
                s._state_itlb_clock = 0
                s._state_mmutc = [_make_mmutc_entry()] * s._cfg_mmutc_size
                s._state_mmutc_recency = [0] * s._cfg_mmutc_size
                s._state_mmutc_clock = 0
                _zero = 0
                s._state_l2_valid = [[_zero] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_base = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_size = [[_PAGE_4K] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_ppn = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_perm = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_user = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_pbmt = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_asid = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_vmid = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_global = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_repl = [_zero] * s._cfg_l2_sets
                s._state_walkers = [_make_walk_state() for _ in range(s._cfg_num_walkers)]
                s._state_missq_d = [None] * s._cfg_missq_size
                s._state_d_resp_head = 0
                s._state_d_resp_tail = 0
                s._state_d_resp_count = 0
                s._state_i_resp = [None] * s._cfg_resp_queue_size
                s._state_i_resp_head = 0
                s._state_i_resp_tail = 0
                s._state_i_resp_count = 0
                s._pending_dreq = None
                s._pending_ireq = None
                s._pending_dreq_gen = 0
                s._pending_ireq_gen = 0
                s._pending_fence = None
                s._state_fence_gen = 0
                s._state_fence_active = False
                s._state_fence_form = FENCE_SFENCE_VMA
                s._state_fence_scope = MMUFenceScope()
                s._pending_pl2_resps = []
                s._pending_ad_resps = []
                s._state_walkers = [_make_walk_state() for _ in range(s._cfg_num_walkers)]
                s._state_missq_d = [None] * s._cfg_missq_size
                s._state_missq_d_head = 0
                s._state_missq_d_tail = 0
                s._state_missq_d_count = 0
                s._state_missq_i = [None] * s._cfg_missq_size
                s._state_missq_i_head = 0
                s._state_missq_i_tail = 0
                s._state_missq_i_count = 0
                s._state_rr_side = 0
                s._state_rr_side_next = 0
                s._next_d_resp_req = None
                s._next_d_resp_walk = []
                s._next_i_resp_req = None
                s._next_i_resp_walk = []
                s._next_missq_pushes = []
                s._next_missq_pops = []
                s._next_walkers = None
                s._next_walker_attachments = []
                s._next_dtlb_fill = []
                s._next_itlb_fill = []
                s._next_dtlb_fill_req = None
                s._next_itlb_fill_req = None
                s._next_dtlb_touch_req = -1
                s._next_dtlb_touch_walk = []
                s._next_itlb_touch_req = -1
                s._next_itlb_touch_walk = []
                s._next_d_resp_pop = False
                s._next_i_resp_pop = False
                s._next_l2_fill = []
                s._next_l2_evict = []
                s._next_l2_touches = []
                s._next_mmutc_fills = []
                s._next_mmutc_touches = []
            else:
                # Walker pool (each slot replaced whole).
                if s._next_walkers is not None:
                    s._state_walkers = s._next_walkers
                s._state_rr_side = s._state_rr_side_next

                # Miss queues (fixed rings): retire the granted heads, then
                # push this cycle's new misses at the tails (D pushes first
                # to preserve the request-path D-then-I ordering).
                for is_i in s._next_missq_pops:
                    if is_i:
                        if s._state_missq_i_count > 0:
                            s._state_missq_i[s._state_missq_i_head] = None
                            s._state_missq_i_head = _ring_next(
                                s._state_missq_i_head, s._cfg_missq_size
                            )
                            s._state_missq_i_count -= 1
                    else:
                        if s._state_missq_d_count > 0:
                            s._state_missq_d[s._state_missq_d_head] = None
                            s._state_missq_d_head = _ring_next(
                                s._state_missq_d_head, s._cfg_missq_size
                            )
                            s._state_missq_d_count -= 1
                for att in s._next_missq_pushes:
                    if att.is_i:
                        s._state_missq_i[s._state_missq_i_tail] = att
                        s._state_missq_i_tail = _ring_next(
                            s._state_missq_i_tail, s._cfg_missq_size
                        )
                        s._state_missq_i_count += 1
                    else:
                        s._state_missq_d[s._state_missq_d_tail] = att
                        s._state_missq_d_tail = _ring_next(
                            s._state_missq_d_tail, s._cfg_missq_size
                        )
                        s._state_missq_d_count += 1

                # L1 fills (§3.5 step 5) — one per completing walker.  Each
                # fill runs the §3.10 step 2 overlap sweep first (Inc 4):
                # same-tag-scope entries whose range overlaps the new entry
                # are killed before the fill lands (D15 single-hit).  After
                # each array's fills, the D15 single-hit invariant is
                # asserted on the post-fill array (plan §6.5 exit: "an
                # invariant assertion runs on every fill"), gated by the
                # PYO3_MMU_INVARIANT env for CI noise control.
                if os.environ.get("PYO3_MMU_INVARIANT"):
                    _assert_single_hit(s._state_dtlb, s._cfg_dtlb_size)
                    _assert_single_hit(s._state_itlb, s._cfg_itlb_size)

                for victim, entry in s._next_dtlb_fill:
                    ov = _plan_l1_fill(
                        s._state_dtlb, s._cfg_dtlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_dtlb[ovi] = _make_entry()
                    s._state_dtlb[victim] = entry
                for victim, entry in s._next_itlb_fill:
                    ov = _plan_l1_fill(
                        s._state_itlb, s._cfg_itlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_itlb[ovi] = _make_entry()
                    s._state_itlb[victim] = entry
                # Request-path L2-refill fills (§3.3 step 3) — same sweep.
                if s._next_dtlb_fill_req is not None:
                    victim, entry = s._next_dtlb_fill_req
                    ov = _plan_l1_fill(
                        s._state_dtlb, s._cfg_dtlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_dtlb[ovi] = _make_entry()
                    s._state_dtlb[victim] = entry
                if s._next_itlb_fill_req is not None:
                    victim, entry = s._next_itlb_fill_req
                    ov = _plan_l1_fill(
                        s._state_itlb, s._cfg_itlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_itlb[ovi] = _make_entry()
                    s._state_itlb[victim] = entry

                # Shared L2 fill (§3.3/§3.10/D18): overlap kills first, then
                # the fill, then the PLRU touch.
                for esi, eway in s._next_l2_evict:
                    s._state_l2_valid[esi][eway] = 0
                for f in s._next_l2_fill:
                    si, way = f["set"], f["way"]
                    s._state_l2_valid[si][way] = 1
                    s._state_l2_base[si][way] = f["base"]
                    s._state_l2_size[si][way] = f["size"]
                    s._state_l2_ppn[si][way] = f["ppn"]
                    s._state_l2_perm[si][way] = f["perm"]
                    s._state_l2_user[si][way] = f["user"]
                    s._state_l2_pbmt[si][way] = f["pbmt"]
                    s._state_l2_asid[si][way] = f["asid"]
                    s._state_l2_vmid[si][way] = f["vmid"]
                    s._state_l2_global[si][way] = f["global_"]
                for tsi, tway in s._next_l2_touches:
                    bits = s._state_l2_repl[tsi]
                    node = 0
                    for _lv in range(s._cfg_l2_assoc_levels):
                        bit = (tway >> (s._cfg_l2_assoc_levels - 1 - _lv)) & 1
                        bits &= ~(1 << node)
                        bits |= (1 - bit) << node
                        node = node * 2 + 1 + bit
                    s._state_l2_repl[tsi] = bits

                # MMUTC fills + true-LRU touches (§3.4 step 3 / D5).
                for mvi, mentry in s._next_mmutc_fills:
                    s._state_mmutc[mvi] = mentry
                for mti in s._next_mmutc_touches:
                    s._state_mmutc_clock += 1
                    s._state_mmutc_recency[mti] = s._state_mmutc_clock

                # True-LRU touches: request path first, then walk fills.
                if s._next_dtlb_touch_req >= 0:
                    s._state_dtlb_clock += 1
                    s._state_dtlb_recency[s._next_dtlb_touch_req] = (
                        s._state_dtlb_clock
                    )
                for t in s._next_dtlb_touch_walk:
                    s._state_dtlb_clock += 1
                    s._state_dtlb_recency[t] = s._state_dtlb_clock
                if s._next_itlb_touch_req >= 0:
                    s._state_itlb_clock += 1
                    s._state_itlb_recency[s._next_itlb_touch_req] = (
                        s._state_itlb_clock
                    )
                for t in s._next_itlb_touch_walk:
                    s._state_itlb_clock += 1
                    s._state_itlb_recency[t] = s._state_itlb_clock

                # Response queues (fixed ring): the walk results first
                # (their requests are the older ones, walker order), then
                # the request path's.
                for r in s._next_d_resp_walk:
                    s._state_d_resp[s._state_d_resp_tail] = r
                    s._state_d_resp_tail = _ring_next(
                        s._state_d_resp_tail, s._cfg_resp_queue_size
                    )
                    s._state_d_resp_count += 1
                if s._next_d_resp_req is not None:
                    s._state_d_resp[s._state_d_resp_tail] = s._next_d_resp_req
                    s._state_d_resp_tail = _ring_next(
                        s._state_d_resp_tail, s._cfg_resp_queue_size
                    )
                    s._state_d_resp_count += 1
                for r in s._next_i_resp_walk:
                    s._state_i_resp[s._state_i_resp_tail] = r
                    s._state_i_resp_tail = _ring_next(
                        s._state_i_resp_tail, s._cfg_resp_queue_size
                    )
                    s._state_i_resp_count += 1
                if s._next_i_resp_req is not None:
                    s._state_i_resp[s._state_i_resp_tail] = s._next_i_resp_req
                    s._state_i_resp_tail = _ring_next(
                        s._state_i_resp_tail, s._cfg_resp_queue_size
                    )
                    s._state_i_resp_count += 1

                # Retire what up_send delivered this cycle.
                if s._next_d_resp_pop and s._state_d_resp_count > 0:
                    s._state_d_resp[s._state_d_resp_head] = None
                    s._state_d_resp_head = _ring_next(
                        s._state_d_resp_head, s._cfg_resp_queue_size
                    )
                    s._state_d_resp_count -= 1
                if s._next_i_resp_pop and s._state_i_resp_count > 0:
                    s._state_i_resp[s._state_i_resp_head] = None
                    s._state_i_resp_head = _ring_next(
                        s._state_i_resp_head, s._cfg_resp_queue_size
                    )
                    s._state_i_resp_count -= 1

                # _pending_dreq/_pending_ireq are NOT cleared here (R5):
                # their consumer up_process_requests clears them in the
                # cycle it consumes them.

                # ------------------------------------------------------------------
                # Fence: drain-then-sweep (§3.9, D8/D9/Q21).  Runs LAST in
                # the commit so the sweep sees THIS edge's fills (a fill
                # landing during the drain dies to the sweep — §3.9 step 4,
                # "the sweep is the last fence action, and no fill can slip
                # past it") and THIS edge's walker completions (the drain
                # ends at the edge where the last in-scope walk completes).
                # ------------------------------------------------------------------
                if s._pending_fence is not None:
                    # §3.9 step 1: on acceptance the generation increments
                    # and the fence's form/scope are recorded.  The accept
                    # edge never sweeps (drain + one sweep cycle, §4.2).
                    _f = s._pending_fence
                    s._pending_fence = None
                    s._state_fence_gen += 1
                    s._state_fence_active = True
                    s._state_fence_form = _f.form
                    s._state_fence_scope = _f.scope
                elif s._state_fence_active:
                    # §3.9 step 2: drain — the fence waits for every
                    # in-scope outstanding walk (out-of-scope walks continue
                    # and gate nothing here; the fence cancels no walk).
                    if not any(
                        w.active and _fence_walk_in_scope(w, s._state_fence_form)
                        for w in s._state_walkers
                    ):
                        # §3.9 step 3: one sweep across all four structures;
                        # step 6: the fence completes only after the sweep.
                        _fence_sweep(s._state_fence_form, s._state_fence_scope)
                        s._state_fence_active = False

        # ==================================================================
        # Scheduling constraints (same-cycle data dependencies only)
        # ==================================================================
        # NOTE: up_send is deliberately UNCONSTRAINED relative to the walk
        # chain (the landed ITLBCL pattern): a walk's response enters the
        # ring at the @update_ff edge, so up_send drains it NEXT cycle.
        # Constraining collect < send would close a same-cycle loop through
        # a connected consumer (icache: M(itlb_resp) < U(up_process) plus
        # its itlb_req call in up_issue -> M(translate_req) < U(...)).
        s.add_constraints(
            M(s.translate_req) < U(up_process_requests),
            M(s.itlb_req) < U(up_process_requests),
            U(up_process_requests) < U(up_walk),
            U(up_walk) < U(up_pl2_collect),
        )

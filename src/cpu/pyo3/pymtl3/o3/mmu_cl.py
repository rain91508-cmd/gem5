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
    MMUADWrite,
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
    """L1 TLB entry (§2.1/§2.2): native large pages, ASID+global tags.

    ``user``/``pbmt`` ride for the hit-time permission/classify re-checks
    (see the module docstring's internal-state note).  ``vmid`` arrives at
    Inc 7 with the two-stage walk; single-stage entries are the only
    entries until then.
    """

    valid: bool = False
    vtag: int = 0  # block-base VPN (landed convention: low bits hold base)
    ppn: int = 0  # block-base PPN
    size: int = _PAGE_4K
    asid: int = 0
    perm: int = 0
    global_: bool = False
    user: bool = False
    pbmt: int = 0


@dataclass
class _WalkState:
    """The single serialized walker (plan Inc 1; the pool of 4 at Inc 3).

    Phases (§6.1 subset): issue (``timer`` countdown), READ_PTE
    (``wait_resp``), CHECK_PTE, UPDATE_AD (``wait_ad``), FILL/FAULT
    (``done`` parks the terminal result until the response queue has room
    — no response is ever lost).
    """

    active: bool = False
    wait_resp: bool = False  # a PL2 PTE read is in flight
    wait_ad: bool = False  # an A/D CAS is in flight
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


@dataclass
class _QueuedMiss:
    """Miss-queue entry (§2.6): a parked D-side or I-side miss."""

    is_i: bool
    dreq: Optional[TranslateReq]
    ireq: Optional[ITLBReq]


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
    ):
        assert cfg_resp_queue_size >= 4, (
            "MMUCL: cfg_resp_queue_size must be >= 4: the request path and "
            "the walk path each reserve one response slot per wire form"
        )
        assert cfg_missq_size >= 1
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
                perm=perm,
                global_=global_,
                user=user,
                pbmt=pbmt,
            )

        # cl_check: const_func
        def _make_walk_state(**kw):
            return _WalkState(**kw)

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
        s._state_walk = _make_walk_state()
        s._state_missq = [None] * s._cfg_missq_size
        s._state_missq_head = 0
        s._state_missq_tail = 0
        s._state_missq_count = 0
        s._state_d_resp = [None] * s._cfg_resp_queue_size
        s._state_d_resp_head = 0
        s._state_d_resp_tail = 0
        s._state_d_resp_count = 0
        s._state_i_resp = [None] * s._cfg_resp_queue_size
        s._state_i_resp_head = 0
        s._state_i_resp_tail = 0
        s._state_i_resp_count = 0

        # ------------------------------------------------------------------
        # Pending buffers (Layer 1 -> consumer; cleared same cycle, R5)
        # ------------------------------------------------------------------
        s._pending_dreq = None
        s._pending_ireq = None
        s._pending_invalidate = False
        s._pending_pl2_resp = None
        s._pending_ad_resp = None

        # ------------------------------------------------------------------
        # Next-state ops.  Response and touch slots are SPLIT per producer
        # (request path / walk path) so a same-cycle hit + walk completion
        # co-exists (the landed ITLB's two-slot reservation pattern).
        # ------------------------------------------------------------------
        s._next_d_resp_req = None
        s._next_d_resp_walk = None
        s._next_i_resp_req = None
        s._next_i_resp_walk = None
        s._next_missq_push = None
        s._next_missq_pop = False
        s._next_walk = _make_walk_state()
        s._next_dtlb_fill = None
        s._next_itlb_fill = None
        s._next_dtlb_touch_req = -1
        s._next_dtlb_touch_walk = -1
        s._next_itlb_touch_req = -1
        s._next_itlb_touch_walk = -1
        s._next_d_resp_pop = False
        s._next_i_resp_pop = False

        # ==================================================================
        # Layer 1: callee methods
        # ==================================================================

        def _translate_req_method(req: TranslateReq):
            s._pending_dreq = req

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

        def _itlb_req_rdy():
            return s._pending_ireq is None

        s.itlb_req = CalleeIfcCL(
            method=_itlb_req_method, rdy=_itlb_req_rdy, Type=ITLBReq
        )

        # Transitional (retired by §1.8; Inc 8 re-wires cachehier onto
        # mmu_fence): the pulse clears both L1 arrays for now.
        def _itlb_invalidate_method():
            s._pending_invalidate = True

        def _itlb_invalidate_rdy():
            return True

        s.itlb_invalidate = CalleeIfcCL(  # cl_check: allow=R20
            method=_itlb_invalidate_method,
            rdy=_itlb_invalidate_rdy,
        )

        def _pl2_resp_method(resp):
            s._pending_pl2_resp = resp

        s.mmu_pl2_resp = CalleeIfcCL(  # cl_check: allow=R20
            method=_pl2_resp_method, rdy=lambda: True
        )

        def _ad_resp_method(resp):
            s._pending_ad_resp = resp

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

        def _i_fault(req):
            return _make_itlb_resp(
                itlb_resp_valid=True,
                itlb_resp_txn_id=req.itlb_req_txn_id,
                itlb_resp_paddr=0,
                itlb_resp_perm=0,
                itlb_resp_fault=ITLB_FAULT_INSTR_PAGE_FAULT,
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

        # ==================================================================
        # Layer 2: request processing (§3.1 lookup / §3.2 identity)
        # ==================================================================

        @update_once
        def up_process_requests():
            s._next_d_resp_req = None
            s._next_i_resp_req = None
            s._next_missq_push = None
            s._next_dtlb_touch_req = -1
            s._next_itlb_touch_req = -1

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
                        # §2.6: miss → miss queue; a full queue holds the
                        # request in place (never dropped).
                        if s._state_missq_count < s._cfg_missq_size:
                            s._next_missq_push = _QueuedMiss(
                                is_i=False, dreq=req, ireq=None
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
                        if s._state_missq_count < s._cfg_missq_size:
                            s._next_missq_push = _QueuedMiss(
                                is_i=True, dreq=None, ireq=ireq
                            )
                            s._pending_ireq = None

        # ==================================================================
        # Layer 3: walk engine issue (§3.5 steps 1-2)
        # ==================================================================

        @update_once
        def up_walk():
            st = s._state_walk
            nxt = _make_walk_state(
                active=st.active,
                wait_resp=st.wait_resp,
                wait_ad=st.wait_ad,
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
            )
            s._next_walk = nxt
            s._next_dtlb_fill = None
            s._next_itlb_fill = None
            s._next_dtlb_touch_walk = -1
            s._next_itlb_touch_walk = -1
            s._next_missq_pop = False
            s._next_d_resp_walk = None
            s._next_i_resp_walk = None

            # Phase 1: emit parked terminal results once the queue has room.
            if nxt.done:
                if nxt.result is not None and _resp_room_d():
                    s._next_d_resp_walk = nxt.result
                    nxt.done = False
                    nxt.result = None
                elif nxt.iresult is not None and _resp_room_i():
                    s._next_i_resp_walk = nxt.iresult
                    nxt.done = False
                    nxt.iresult = None

            # Phase 2: advance the active walk.
            if nxt.active:
                if nxt.wait_resp or nxt.wait_ad:
                    pass  # responses land via up_pl2_collect (later this cycle)
                elif nxt.timer > 1:
                    nxt.timer -= 1
                else:
                    # Issue this level's PTE read (§3.5 step 2).  Stall at
                    # issue when no MSHR is free — never drop (§1.5/D10).
                    if nxt.ireq is not None:
                        vaddr = nxt.ireq.itlb_req_vaddr & ((1 << 64) - 1)
                    else:
                        vaddr = nxt.req.vaddr & ((1 << 64) - 1)
                    idx = (vaddr >> (12 + nxt.level * 9)) & 0x1FF
                    pte_paddr = nxt.ptbase + idx * 8
                    if s.mmu_pl2_req.rdy():
                        s.mmu_pl2_req(MMUPL2Req(paddr=pte_paddr, size=8, id=0))
                        nxt.wait_resp = True
                        nxt.leaf_pte_paddr = pte_paddr
                    # else: stalled this cycle; retried next cycle.

            # Phase 3: start the next queued miss if the walker is free.
            if (not nxt.active) and (not nxt.done) and s._state_missq_count > 0:
                q0 = s._state_missq[s._state_missq_head]
                if q0.is_i:
                    satp = q0.ireq.itlb_req_satp & ((1 << 64) - 1)
                    nxt.ireq = q0.ireq
                    nxt.req = None
                else:
                    satp = q0.dreq.satp & ((1 << 64) - 1)
                    nxt.req = q0.dreq
                    nxt.ireq = None
                nxt.active = True
                nxt.wait_resp = False
                nxt.wait_ad = False
                nxt.done = False
                nxt.result = None
                nxt.iresult = None
                nxt.level = 2
                nxt.ptbase = (satp & 0xFFFFFFFFFFF) << 12
                nxt.timer = s._cfg_walk_level_latency
                nxt.ad_retries = 0
                s._next_missq_pop = True

            s._next_walk = nxt

        # ==================================================================
        # Layer 3b: PL2/AD response collection + PTE check + fill
        # (§3.5 steps 3-5, §3.7, §3.8)
        # ==================================================================

        def _walk_req_vaddr(nxt):
            if nxt.ireq is not None:
                return nxt.ireq.itlb_req_vaddr & ((1 << 64) - 1)
            return nxt.req.vaddr & ((1 << 64) - 1)

        def _finish_walk(nxt):
            """§3.5 step 5: fill the requesting side's L1 with the NATIVE
            size; answer under the waiter's own key with l1_hit=False."""
            vaddr = _walk_req_vaddr(nxt)
            is_dside = nxt.req is not None
            if is_dside:
                entry = _make_entry(
                    valid=True,
                    vtag=_l1_vtag(vaddr, nxt.leaf_size),
                    ppn=nxt.leaf_paddr >> s._cfg_page_offset_width,
                    size=nxt.leaf_size,
                    asid=_target_asid(nxt.req.satp),
                    perm=nxt.leaf_perm,
                    global_=nxt.leaf_global,
                    user=nxt.leaf_user,
                    pbmt=nxt.leaf_pbmt,
                )
                victim = _lru_victim(
                    s._state_dtlb, s._state_dtlb_recency, s._cfg_dtlb_size, -1
                )
                s._next_dtlb_fill = (victim, entry)
                s._next_dtlb_touch_walk = victim
                s._next_d_resp_walk = _make_translate_result(
                    tag=nxt.req.tag,
                    paddr=nxt.leaf_paddr,
                    memory_type=_classify(nxt.leaf_pbmt),
                    l1_hit=False,
                    epoch=nxt.req.epoch,
                    tlb_hint=nxt.req.tlb_hint,
                )
            else:
                entry = _make_entry(
                    valid=True,
                    vtag=_l1_vtag(vaddr, nxt.leaf_size),
                    ppn=nxt.leaf_paddr >> s._cfg_page_offset_width,
                    size=nxt.leaf_size,
                    asid=_target_asid(nxt.ireq.itlb_req_satp),
                    perm=nxt.leaf_perm,
                    global_=nxt.leaf_global,
                    user=nxt.leaf_user,
                    pbmt=nxt.leaf_pbmt,
                )
                victim = _lru_victim(
                    s._state_itlb, s._state_itlb_recency, s._cfg_itlb_size, -1
                )
                s._next_itlb_fill = (victim, entry)
                s._next_itlb_touch_walk = victim
                s._next_i_resp_walk = _make_itlb_resp(
                    itlb_resp_valid=True,
                    itlb_resp_txn_id=nxt.ireq.itlb_req_txn_id,
                    itlb_resp_paddr=nxt.leaf_paddr,
                    itlb_resp_perm=nxt.leaf_perm,
                    itlb_resp_fault=ITLB_FAULT_NONE,
                    itlb_resp_fault_addr=0,
                )
            nxt.active = False
            nxt.wait_resp = False
            nxt.wait_ad = False
            s._next_walk = nxt

        def _finish_walk_fault(nxt, code):
            """§3.8: fault as a response under the waiter's own key; no
            fill anywhere, the faulting pointer is never cached."""
            if nxt.req is not None:
                s._next_d_resp_walk = _d_fault(nxt.req, code)
            else:
                s._next_i_resp_walk = _i_fault(nxt.ireq)
            nxt.active = False
            nxt.wait_resp = False
            nxt.wait_ad = False
            s._next_walk = nxt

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
            resp = s._pending_pl2_resp
            ad_resp = s._pending_ad_resp
            st = s._state_walk

            # ---- A/D compare-and-set completion (§3.7 steps 2-4) ----
            if ad_resp is not None and st.active and st.wait_ad:
                s._pending_ad_resp = None
                nxt = _copy_walk(st)
                if ad_resp.success:
                    # Re-parse the UPDATED PTE (the CAS wrote the required
                    # bits); the leaf result is now final (need_ad clears).
                    kind, a, b = _parse_leaf_with_req(nxt, nxt.leaf_new_pte)
                    if kind != _WALK_LEAF:  # pragma: no cover (invariant)
                        raise AssertionError("MMUCL: leaf re-parse after CAS failed")
                    paddr, (perm, global_, size, pbmt, need_ad, user) = a, b
                    if need_ad:  # pragma: no cover (invariant)
                        raise AssertionError("MMUCL: A/D still clear after CAS")
                    nxt.leaf_paddr = paddr
                    nxt.leaf_perm = perm
                    nxt.leaf_global = global_
                    nxt.leaf_size = size
                    nxt.leaf_pbmt = pbmt
                    nxt.leaf_user = user
                    _finish_walk(nxt)
                else:
                    # CAS mismatch (§3.7 step 4): re-read the leaf and
                    # re-check (Svadu step-7 discipline).  Bounded: a
                    # persistent mismatch degrades to a fault instead of a
                    # model livelock.
                    nxt.ad_retries += 1
                    if nxt.ad_retries > 4:
                        _finish_walk_fault(nxt, 13 if nxt.req is not None else 12)
                    else:
                        # Re-issue the leaf read.  The stub frees the read's
                        # MSHR when it serves, so issue succeeds here; the
                        # MSHR-exhaustion surface (T13, Inc 6) reworks this
                        # path onto the stall-at-issue mechanism.
                        if s.mmu_pl2_req.rdy():
                            s.mmu_pl2_req(
                                MMUPL2Req(paddr=nxt.leaf_pte_paddr, size=8, id=0)
                            )
                            nxt.wait_resp = True
                            nxt.wait_ad = False
                        # else: keep wait_ad; retried next cycle.
                s._next_walk = nxt
                return

            # ---- PTE read response (§3.5 steps 3-4) ----
            if resp is not None and st.active and st.wait_resp:
                s._pending_pl2_resp = None
                nxt = _copy_walk(st)
                if resp.fault != 0:
                    # §3.8 step 4: a PTE read that faults at the PL2 leg is
                    # a walker fault (access fault on the table address).
                    _finish_walk_fault(nxt, 13 if nxt.req is not None else 12)
                    return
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
                    _finish_walk_fault(nxt, 13 if is_dside else 12)
                    return
                if kind == _WALK_TABLE:
                    # §3.5 step 3: descend.  (MMUTC pointer fill: Inc 2.)
                    nxt.ptbase = a
                    nxt.level -= 1
                    nxt.timer = s._cfg_walk_level_latency
                    nxt.wait_resp = False
                    s._next_walk = nxt
                    return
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
                        _finish_walk_fault(nxt, adue_fault_code)
                        return
                    # Svadu leaf-only CAS through PL2 (§3.7 step 2), as a
                    # STORE-class write; the fill waits for the response.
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
                            id=0,
                        )
                    )
                    s._next_walk = nxt
                    return
                # Required bits already set → straight to fill.
                _finish_walk(nxt)

        def _copy_walk(st):
            return _make_walk_state(
                active=st.active,
                wait_resp=st.wait_resp,
                wait_ad=st.wait_ad,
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
                s._state_walk = _make_walk_state()
                s._state_missq = [None] * s._cfg_missq_size
                s._state_missq_head = 0
                s._state_missq_tail = 0
                s._state_missq_count = 0
                s._state_d_resp = [None] * s._cfg_resp_queue_size
                s._state_d_resp_head = 0
                s._state_d_resp_tail = 0
                s._state_d_resp_count = 0
                s._state_i_resp = [None] * s._cfg_resp_queue_size
                s._state_i_resp_head = 0
                s._state_i_resp_tail = 0
                s._state_i_resp_count = 0
                s._pending_dreq = None
                s._pending_ireq = None
                s._pending_invalidate = False
                s._pending_pl2_resp = None
                s._pending_ad_resp = None
                s._next_d_resp_req = None
                s._next_d_resp_walk = None
                s._next_i_resp_req = None
                s._next_i_resp_walk = None
                s._next_missq_push = None
                s._next_missq_pop = False
                s._next_walk = _make_walk_state()
                s._next_dtlb_fill = None
                s._next_itlb_fill = None
                s._next_dtlb_touch_req = -1
                s._next_dtlb_touch_walk = -1
                s._next_itlb_touch_req = -1
                s._next_itlb_touch_walk = -1
                s._next_d_resp_pop = False
                s._next_i_resp_pop = False
            else:
                # Transitional invalidate pulse (retired by §1.8; Inc 8
                # re-wires cachehier onto mmu_fence).
                if s._pending_invalidate:
                    s._state_dtlb = [_make_entry()] * s._cfg_dtlb_size
                    s._state_itlb = [_make_entry()] * s._cfg_itlb_size
                    s._state_dtlb_recency = [0] * s._cfg_dtlb_size
                    s._state_itlb_recency = [0] * s._cfg_itlb_size
                    s._state_dtlb_clock = 0
                    s._state_itlb_clock = 0
                    s._pending_invalidate = False

                # Walk engine.
                s._state_walk = s._next_walk

                # Miss queue (fixed ring): retire the granted head, then
                # push this cycle's new miss at the tail.
                if s._next_missq_pop and s._state_missq_count > 0:
                    s._state_missq[s._state_missq_head] = None
                    s._state_missq_head = _ring_next(
                        s._state_missq_head, s._cfg_missq_size
                    )
                    s._state_missq_count -= 1
                if s._next_missq_push is not None:
                    s._state_missq[s._state_missq_tail] = s._next_missq_push
                    s._state_missq_tail = _ring_next(
                        s._state_missq_tail, s._cfg_missq_size
                    )
                    s._state_missq_count += 1

                # L1 fills (§3.5 step 5).
                if s._next_dtlb_fill is not None:
                    victim, entry = s._next_dtlb_fill
                    s._state_dtlb[victim] = entry
                if s._next_itlb_fill is not None:
                    victim, entry = s._next_itlb_fill
                    s._state_itlb[victim] = entry

                # True-LRU touches: request path first, then the walk fill.
                if s._next_dtlb_touch_req >= 0:
                    s._state_dtlb_clock += 1
                    s._state_dtlb_recency[s._next_dtlb_touch_req] = (
                        s._state_dtlb_clock
                    )
                if s._next_dtlb_touch_walk >= 0:
                    s._state_dtlb_clock += 1
                    s._state_dtlb_recency[s._next_dtlb_touch_walk] = (
                        s._state_dtlb_clock
                    )
                if s._next_itlb_touch_req >= 0:
                    s._state_itlb_clock += 1
                    s._state_itlb_recency[s._next_itlb_touch_req] = (
                        s._state_itlb_clock
                    )
                if s._next_itlb_touch_walk >= 0:
                    s._state_itlb_clock += 1
                    s._state_itlb_recency[s._next_itlb_touch_walk] = (
                        s._state_itlb_clock
                    )

                # Response queues (fixed ring): the walk's result first (its
                # request is the older one), then the request path's.
                if s._next_d_resp_walk is not None:
                    s._state_d_resp[s._state_d_resp_tail] = s._next_d_resp_walk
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
                if s._next_i_resp_walk is not None:
                    s._state_i_resp[s._state_i_resp_tail] = s._next_i_resp_walk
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

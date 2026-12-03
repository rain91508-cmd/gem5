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

A/D note (plan-set 2026-11-11 P2, ruling Q3-A): ``_TLBEntry`` also
carries the leaf ``a``/``d`` bits captured at fill, and the §3.1 step-4
hit check applies the A/D rule — a store/AMO requires d=1, ANY access
requires a=1; a failing hit is treated as a MISS and walked (§3.7
decides: Svadu CAS where ADUE=1, page fault where ADUE=0).  The AD
step's access class is the command UNION of the walker's request and
every coalesced waiter.  See _docs_delta/MMU_Block_Spec_delta.md.
"""

import os

from dataclasses import dataclass
from typing import List, Optional, Tuple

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
    MMUADResp,
    MMUADWrite,
    MMUFence,
    MMUFenceScope,
    MMUPL2Req,
    MMUPL2Resp,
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

# §3.8 step 1 fixed pseudoinstructions (ruled Q30(a), 2026-11-10) for the
# two implicit VS-page-table accesses, derived from the implicit-access
# DIRECTION alone (never the request cmd): the implicit PTE fetch is a
# load (0x3000), the Svadu A/D write-back is a store (0x3020).
_TINST_VS_PTE_FETCH = 0x3000
_TINST_AD_WRITEBACK = 0x3020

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


def _page_fault_code(req):
    """Single-stage page-fault mcause by access type (§3.8 step 1): 12
    fetch / 13 load / 15 store-AMO.  ``None`` marks an I-side fetch."""
    if req is None:
        return 12
    return 15 if req.cmd in (CMD_ST, CMD_ATOM_W) else 13


def _guest_fault_code(req):
    """Two-stage guest page-fault mcause by access type (§3.8 step 1,
    "0x14-0x17 two-stage guest faults"): 0x14 fetch / 0x15 load / 0x17
    store/AMO.  ``None`` marks an I-side fetch."""
    if req is None:
        return 0x14
    return 0x17 if req.cmd in (CMD_ST, CMD_ATOM_W) else 0x15


def _ad_hit_ok(a, d, is_store):
    """The §3.1 step-4 A/D rule (plan-set 2026-11-11 P2, ruling Q3-A):
    a store/AMO command requires d=1; ANY access requires a=1.  Failure
    at any answer path (L1 hit, L2-hit refill answer, walker release)
    treats the translation as a MISS — the walk applies §3.7 (Svadu CAS
    where ADUE=1, page fault where ADUE=0).  Hit-time Svadu CAS is NOT
    this round (see the spec delta appendix)."""
    return a and (d or not is_store)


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


def _gstage_parse_pte(pte, level, gpa, is_store):
    """Parse one G-stage (``hgatp``) PTE for the nested two-stage walk
    (§3.5).  The G stage has no U/S distinction of its own — the VS leaf's
    U governs the folded entry — so ``_sv39_parse_pte``'s U/S rules do not
    apply; validity, reservation, N, PBMT and superpage-alignment rules are
    the Sv39 ones.  A/D shortfalls are reported per §3.7 (the G stage's
    ADUE is ``hade_m``).  Returns the same shape as ``_sv39_parse_pte``.
    """
    ptshift = level * 9
    ppn = (pte >> 10) & 0xFFFFFFFFFFF

    if pte & _PTE_RSVD:
        return (_WALK_FAULT, None, None)
    if pte & _PTE_N:
        return (_WALK_FAULT, None, None)
    if pte & _PTE_PBMT:
        return (_WALK_FAULT, None, None)

    if (pte & (_PTE_V | _PTE_R | _PTE_W | _PTE_X)) == _PTE_V:
        if pte & (_PTE_D | _PTE_A | _PTE_U):
            return (_WALK_FAULT, None, None)
        if level == 0:
            return (_WALK_FAULT, None, None)
        return (_WALK_TABLE, ppn << 12, None)

    if not (pte & _PTE_V):
        return (_WALK_FAULT, None, None)
    if (pte & _PTE_W) and not (pte & _PTE_R):
        return (_WALK_FAULT, None, None)
    if ptshift > 0 and (ppn & ((1 << ptshift) - 1)) != 0:
        return (_WALK_FAULT, None, None)

    vpn = gpa >> 12
    page_base_ppn = (ppn & ~((1 << ptshift) - 1)) | (vpn & ((1 << ptshift) - 1))
    paddr = ((page_base_ppn << 12) & ((1 << 64) - 1)) | (gpa & 0xFFF)
    perm = (pte >> 1) & 0x7
    global_ = bool(pte & _PTE_G)
    user = bool(pte & _PTE_U)
    size = _PAGE_4K if level == 0 else (_PAGE_2M if level == 1 else _PAGE_1G)
    pbmt = (pte >> _PTE_PBMT_SHIFT) & 0x3
    need_ad = (not (pte & _PTE_A)) or (is_store and not (pte & _PTE_D))
    return (_WALK_LEAF, paddr, (perm, global_, size, pbmt, need_ad, user))


@dataclass
class _TLBEntry:
    """L1 TLB entry (§2.1/§2.2): native large pages, ASID+VMID+global tags.

    ``user``/``pbmt`` ride for the hit-time permission/classify re-checks
    (see the module docstring's internal-state note).  ``vmid`` (§2.1) is 0
    for single-stage fills; a nonzero VMID marks the combined two-stage
    entry of D13 — it dies to BOTH ``hfence.vvma`` and ``hfence.gvma``
    (§3.9 step 3).  ``combined`` (Inc 7) marks the combined-entry FLAVOR
    explicitly: Q24(a) — "VMID 0 ... does not make a combined entry
    single-stage" — so the tag-scope intersection rule (§2/§3.10 step 2)
    needs the flavor beyond the VMID value.  An entry counts as combined
    iff ``combined or vmid != 0`` (the derived form keeps the Inc-5 test
    seeds, which carry only ``vmid``, in the combined class).
    """

    valid: bool = False
    vtag: int = 0  # block-base VPN (landed convention: low bits hold base)
    ppn: int = 0  # block-base PPN
    size: int = _PAGE_4K
    asid: int = 0
    vmid: int = 0
    perm: int = 0
    # Leaf A/D bits captured at fill (§2.1/§2.2 a/d fields, plan-set
    # 2026-11-11 P2 / ruling Q3-A): the §3.1 step-4 hit check consults
    # them (a store/AMO requires d=1; ANY access requires a=1) — an
    # A/D-deficient hit is treated as a MISS and walked (§3.7).
    a: bool = False
    d: bool = False
    global_: bool = False
    user: bool = False
    pbmt: int = 0
    combined: bool = False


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
    # Leaf A/D bits as currently in hand (Q3-A): captured at every leaf
    # parse/re-parse; the fill writes them into the entry and the release
    # gate re-checks them against the AD-step command union.
    leaf_a: bool = False
    leaf_d: bool = False
    ad_retries: int = 0
    waiters: tuple = ()  # coalesced _QueuedMiss entries (§3.6)
    gen: int = 0  # fence generation at acceptance (§3.9; stamped Inc 5)
    # ---- Inc 7: two-stage (nested) walk state (§3.5, D13) ----
    two_stage: bool = False  # VS + G nested regime (force_virt / v)
    vs_bare: bool = False  # vsatp MODE != 8: VS stage is identity
    hgatp_bare: bool = False  # hgatp MODE != 8: G stage is identity
    vsatp: int = 0  # latched guest-stage root (GPA of the VS root table)
    hgatp: int = 0  # latched G-stage root
    in_g: bool = False  # current work is the nested G walk
    g_level: int = 2  # G walk level (2 root -> 0 leaf)
    g_ptbase: int = 0  # HOST PA base of the current G table
    g_gpa: int = 0  # the GPA being G-translated
    g_for_leaf: bool = False  # G walk purpose: False = a VS PTE read
    # address; True = the guest leaf's GPA (the access translation)
    g_hpa: int = 0  # G-translation result (host PA of g_gpa)
    g_pte_paddr: int = 0  # host PA of the last G PTE read (CAS target)
    g_leaf_pte: int = 0  # G leaf PTE as first read
    g_leaf_new_pte: int = 0  # G leaf PTE after its A/D CAS
    g_leaf_perm: int = 0
    g_leaf_global: bool = False
    g_leaf_size: int = _PAGE_4K
    g_leaf_pbmt: int = 0
    g_leaf_user: bool = False
    g_leaf_a: bool = False  # G leaf A/D bits (Q3-A, fold for combined)
    g_leaf_d: bool = False
    g_leaf_need_ad: bool = False
    g_leaf_level: int = 0  # G level the G leaf was found at (re-parse)
    leaf_need_ad: bool = False  # VS leaf's A/D shortfall (two-stage deferred)
    vs_hpa: int = 0  # G-translated host address of the current VS PTE read
    vs_hpa_ready: bool = False  # issue the VS PTE read at vs_hpa
    # Q30(a): the CURRENT VS PTE read's own G-stage context — its GPA and
    # the G leaf's permissions that translated it (the implicit access's
    # stage-2 view: the AD write-back is a store to this GPA, the PTE
    # fetch a load from it).
    vs_pte_gpa: int = 0  # GPA of the current/last VS PTE read (AD target)
    vs_pte_g_perm: int = 0  # G leaf perm that translated vs_pte_gpa
    resp_kind: str = "s"  # in-flight read: "s"/"vs"/"g"/"ad_vs"/"ad_g"
    ad_targets: tuple = ()  # pending A/D CAS targets ("vs"/"g")
    ad_target: str = ""  # the CAS currently in flight
    ad_reread_g: bool = False  # ad_reread re-reads the G leaf PTE
    # P2R (revision round 1, per-waiter split release): set at the §3.7
    # release gate when the ADUE=0 shortfall is D-only (leaf A set, D
    # clear, store/AMO in the command union) and at least one requester
    # is a load/fetch.  The fill + fan-out then fault every store/AMO
    # requester with ITS page-fault code (15 / guest 0x17) and release
    # the load/fetch requesters normally with the filled (a=1, d=0)
    # entry.  An A shortfall never splits (every access requires A) and
    # a pure-store D-only walk keeps MMU-T15 (fault, no fill).
    split_release: bool = False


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
class _L2FillRow:
    """One staged L2 fill row (§3.3/§3.10): the up_walk producers stage
    rows into ``_next_l2_fill`` and the up_commit fill loop applies them
    to the parallel L2 row arrays.  ``a``/``d``/``kind`` carry defaults
    matching the consumer's historical defensive reads."""

    set: int
    way: int
    base: int
    size: int
    ppn: int
    perm: int
    user: int
    pbmt: int
    asid: int
    vmid: int
    a: bool = False
    d: bool = False
    kind: int = 0
    global_: bool = False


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


def _is_combined(combined, vmid):
    return combined or vmid != 0


def _tag_scope_match(
    e_comb, e_vmid, e_asid, e_global, n_comb, n_vmid, n_asid, n_global
):
    if not (e_global or n_global or e_asid == n_asid):
        return False
    if e_comb and n_comb:
        return e_vmid == n_vmid
    return True

# Inc 4 (§3.10 step 2 / D15): fill-time overlap eviction at the L1
# arrays.  PURE planning helper (no state mutation): returns the
# overlap victims (same tag scope per Q24(a), overlapping range) and
# the entry prototype the caller would install.  Both L1 fill paths
# (walk fills and L2-hit refills) run their fills through this plan;
# combined fills run the SAME sweep under the intersection rule
# (Inc 7, Q24(a) binding).


def _make_entry(
    valid=False,
    vtag=0,
    ppn=0,
    size=_PAGE_4K,
    asid=0,
    vmid=0,
    perm=0,
    a=False,
    d=False,
    global_=False,
    user=False,
    pbmt=0,
    combined=False,
):
    return _TLBEntry(
        valid=valid,
        vtag=vtag,
        ppn=ppn,
        size=size,
        asid=asid,
        vmid=vmid,
        perm=perm,
        a=a,
        d=d,
        global_=global_,
        user=user,
        pbmt=pbmt,
        combined=combined,
    )

# cl_check: const_func
# cl_check: const_func


def _make_fault_info(valid=False, code=0, addr=0, addr2=0, inst=0):
    return FaultInfo(
        fault_valid=valid,
        fault_code=code,
        fault_addr=addr,
        fault_addr2=addr2,
        fault_inst=inst,
    )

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


def _d_fault(req, code, addr2=0, inst=0):
    return _make_translate_result(
        tag=req.tag,
        fault=_make_fault_info(True, code, req.vaddr, addr2, inst),
        epoch=req.epoch,
        tlb_hint=req.tlb_hint,
    )


def _make_itlb_resp(
    itlb_resp_valid=False,
    itlb_resp_txn_id=0,
    itlb_resp_paddr=0,
    itlb_resp_perm=0,
    itlb_resp_fault=ITLB_FAULT_NONE,
    itlb_resp_fault_addr=0,
    itlb_resp_fault_addr2=0,
    itlb_resp_fault_inst=0,
):
    return ITLBResp(
        itlb_resp_valid=itlb_resp_valid,
        itlb_resp_txn_id=itlb_resp_txn_id,
        itlb_resp_paddr=itlb_resp_paddr,
        itlb_resp_perm=itlb_resp_perm,
        itlb_resp_fault=itlb_resp_fault,
        itlb_resp_fault_addr=itlb_resp_fault_addr,
        itlb_resp_fault_addr2=itlb_resp_fault_addr2,
        itlb_resp_fault_inst=itlb_resp_fault_inst,
    )


def _i_fault(req, code=ITLB_FAULT_INSTR_PAGE_FAULT, addr2=0, inst=0):
    return _make_itlb_resp(
        itlb_resp_valid=True,
        itlb_resp_txn_id=req.itlb_req_txn_id,
        itlb_resp_paddr=0,
        itlb_resp_perm=0,
        itlb_resp_fault=code,
        itlb_resp_fault_addr=req.itlb_req_vaddr,
        itlb_resp_fault_addr2=addr2,
        itlb_resp_fault_inst=inst,
    )


class MMUCL(Component):
    """The in-core MMU (ADR 0057): D-side + I-side over one DTLB + walker."""

    def _plan_l1_fill(s,
        entries, arr_size, vaddr, size, asid,
        vmid=0, combined=False, global_=False,
    ):
        vpn = (vaddr & ((1 << 64) - 1)) >> s._cfg_page_offset_width
        sz_shift = _SIZE_SHIFT[size] - s._cfg_page_offset_width
        new_lo = vpn & ~((1 << sz_shift) - 1)
        new_hi = new_lo + ((1 << sz_shift) - 1)
        n_comb = _is_combined(combined, vmid)
        overlaps = []
        for i, e in enumerate(entries):
            if not e.valid:
                continue
            if not _tag_scope_match(
                _is_combined(e.combined, e.vmid), e.vmid, e.asid, e.global_,
                n_comb, vmid, asid, global_,
            ):
                continue
            e_shift = _SIZE_SHIFT[e.size] - s._cfg_page_offset_width
            e_lo = e.vtag & ~((1 << e_shift) - 1)
            e_hi = e_lo + ((1 << e_shift) - 1)
            if e_lo <= new_hi and new_lo <= e_hi:
                overlaps.append((i, e))

        def entry_proto(vaddr, size, asid):
            # The caller completes perm/user/pbmt from the walk result;
            # the plan exposes a valid-shaped entry for tests.  The
            # parameters shadow this method's own vaddr/size/asid.
            return _make_entry(
                valid=True,
                vtag=s._l1_vtag(vaddr, size),
                ppn=(vaddr & ((1 << 64) - 1)) >> s._cfg_page_offset_width,
                size=size,
                asid=asid,
            )

        return dict(overlaps=overlaps, entry_proto=entry_proto)

    def _resp_code(s, req, is_i, mem_fault, two_stage):
        if mem_fault:
            return _access_fault_code(req)
        if two_stage:
            return _guest_fault_code(req)
        return ITLB_FAULT_INSTR_PAGE_FAULT if is_i else _page_fault_code(req)

    def _finish_walk_fault_into(s,
        widx, nxt, mem_fault=False, addr2=0, inst=0
    ):
        """§3.8 for walker slot widx: fault as a response under the
        waiter's own key — the walker's own request AND every coalesced
        waiter (§3.6 step 4: no waiter left unanswered).  No fill
        anywhere, the faulting pointer is never cached.

        The code family (§3.8 step 1, amended by Q25(a)) is derived
        from the walk's regime and the ORIGINAL access type:
          - walker-leg MEMORY fault (``mem_fault``, §3.7 step 6 /
            §3.8 step 4): the RISC-V access-fault mcause 1 fetch /
            5 load / 7 store-AMO — never a page-fault code and never
            the wire's fault value;
          - page faults: 12/13/15 single-stage, 0x14/0x15/0x17 the
            two-stage guest family.
        ``addr2`` (D-side and I-side) is the faulting-PTE GPA >> 2 on a
        G-stage fail, 0 on a VS-stage fail (§3.8 step 1).
        ``inst`` (ruled Q30(a), 2026-11-10) is the §3.8 step 1
        pseudoinstruction of the IMPLICIT access whose G-stage
        translation failed: 0x3000 (implicit VS-PTE fetch), 0x3020
        (Svadu A/D write-back), 0 otherwise (VS-stage fail, final-access
        G fail, single-stage)."""

        if nxt.req is not None:
            s._next_d_resp_walk.append(
                _d_fault(nxt.req, s._resp_code(nxt.req, False, mem_fault, nxt.two_stage), addr2, inst)
            )
        else:
            s._next_i_resp_walk.append(
                _i_fault(nxt.ireq, s._resp_code(None, True, mem_fault, nxt.two_stage), addr2, inst)
            )
        for att in nxt.waiters:
            if att.is_i:
                s._next_i_resp_walk.append(
                    _i_fault(att.ireq, s._resp_code(None, True, mem_fault, nxt.two_stage), addr2, inst)
                )
            else:
                s._next_d_resp_walk.append(
                    _d_fault(att.dreq, s._resp_code(att.dreq, False, mem_fault, nxt.two_stage), addr2, inst)
                )
        nxt.active = False
        nxt.wait_resp = False
        nxt.wait_ad = False
        nxt.ad_reread = False
        nxt.in_g = False
        nxt.vs_hpa_ready = False
        nxt.ad_targets = ()
        s._stage_walker(widx, nxt)

    def _stage_walker(s,idx, nxt):
        """Stage a walker slot's next state (slot granularity; the list
        is committed whole by @update_ff)."""
        if s._next_walkers is None:
            s._next_walkers = list(s._state_walkers)
        s._next_walkers[idx] = nxt

    def _l1_vtag(s,vaddr, size):
        vpn = vaddr >> s._cfg_page_offset_width
        sz_shift = _SIZE_SHIFT[size] - s._cfg_page_offset_width
        return vpn & ~((1 << sz_shift) - 1)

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
        def _ring_next(idx, size):
            if idx + 1 == size:
                return 0
            return idx + 1

        # cl_check: const_func
        def _make_missq() -> List[Optional[_QueuedMiss]]:
            return [None] * s._cfg_missq_size

        # cl_check: const_func
        def _make_pl2_resps() -> List[MMUPL2Resp]:
            return []

        # cl_check: const_func
        def _make_ad_resps() -> List[MMUADResp]:
            return []

        # cl_check: const_func
        def _make_next_walkers() -> Optional[List[_WalkState]]:
            return None

        # cl_check: const_func
        def _make_l2_fill_row(
            set, way, base, size, ppn, perm, user, pbmt, asid, vmid,
            a=False, d=False, kind=0, global_=False,
        ) -> _L2FillRow:
            return _L2FillRow(
                set=set, way=way, base=base, size=size, ppn=ppn, perm=perm,
                user=user, pbmt=pbmt, asid=asid, vmid=vmid,
                a=a, d=d, kind=kind, global_=global_,
            )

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
        # Leaf A/D bits per row (Q3-A, §2.3 as §2.1): captured at fill.
        s._state_l2_a = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_d = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        # Row FLAVOR (Inc 7): 0 = single-stage VA->PA, 1 = combined VA->PA
        # (D13), 2 = G-stage GPA->PA (the nested G walk's own leaf, §3.5).
        # A G row answers only G-walk lookups; request lookups skip it.
        s._state_l2_kind = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
        s._state_l2_repl = [[0] * s._cfg_l2_sets][0]  # PLRU bits per set
        # Inc 3 (§2.5/§2.6/§3.11, D3): the walker pool (NumWalkers slots,
        # build-time parameter default 4), the SPLIT I/D miss queues (the
        # grant order needs per-side heads), and the work-conserving
        # round-robin side pointer.
        s._cfg_num_walkers = 4
        s._state_walkers = [_WalkState() for _ in range(s._cfg_num_walkers)]
        s._state_missq_d = _make_missq()
        s._state_missq_d_head = 0
        s._state_missq_d_tail = 0
        s._state_missq_d_count = 0
        s._state_missq_i = _make_missq()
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
        s._pending_pl2_resps = _make_pl2_resps()
        s._pending_ad_resps = _make_ad_resps()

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
        s._next_walkers = _make_next_walkers()  # None = keep; else next list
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
        s._next_l2_fill = []  # list of _L2FillRow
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

        def _pl2_resp_method(resp: MMUPL2Resp):
            # FIFO: multiple walkers' responses may land in one cycle; the
            # buffer must hold them all until up_pl2_collect drains it.
            assert len(s._pending_pl2_resps) < s._cfg_num_walkers, (
                "MMUCL: mmu_pl2_resp FIFO overflow (more completions than "
                "walkers in one cycle — the producer violates the wire"
            )
            s._pending_pl2_resps.append(resp)

        s.mmu_pl2_resp = CalleeIfcCL(  # cl_check: allow=R20
            method=_pl2_resp_method, rdy=lambda: True, Type=MMUPL2Resp
        )

        def _ad_resp_method(resp: MMUADResp):
            assert len(s._pending_ad_resps) < s._cfg_num_walkers, (
                "MMUCL: mmu_pl2_ad_resp FIFO overflow"
            )
            s._pending_ad_resps.append(resp)

        s.mmu_pl2_ad_resp = CalleeIfcCL(  # cl_check: allow=R20
            method=_ad_resp_method, rdy=lambda: True, Type=MMUADResp
        )
        # ==================================================================
        # Helpers (combinational, no state mutation)
        # ==================================================================

        def _target_asid(satp: int) -> int:
            # §2.8: ASID carried by the request's satp (bits 59:44); no
            # per-thread ASID state anywhere in the MMU.
            return (satp >> 44) & ((1 << s._cfg_asid_width) - 1)

        def _target_vmid(hgatp: int) -> int:
            # §2.8: VMID carried by the request's hgatp (the tree's own
            # Spike ``HGATP64_VMID`` mask, bits 57:44) — the request VMID of
            # the §3.1 step 2 combined-entry match rule (Q26(a)).
            return (hgatp >> 44) & 0x3FFF

        def _l1_lookup(entries, arr_size, vaddr, asid, vmid):
            """§3.1 size-masked match + tag triple check → index/-1.

            The VMID rule (§3.1 step 2, Q26(a)): a combined two-stage entry
            matches only when ``vmid == request VMID``; a single-stage entry
            carries VMID 0 and does not match on VMID at all.  The entry's
            combined/single kind (not its VMID value) selects the rule.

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
                if _is_combined(e.combined, e.vmid) and e.vmid != vmid:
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

        def _l2_probe(vaddr, asid, vmid):
            """§3.3: one probe, one set.  Returns (set, way) or (set, -1).

            Match: block-base VA (exact, so two 4K entries in one set are
            distinguishable while D15's single-match invariant holds) +
            the ASID/VMID/global triple of §2.3 — the §3.1 step 2 VMID rule
            restated for the L2 (Q26(a)): a combined row matches only when
            ``vmid == request VMID``, a single-stage row does not match on
            VMID at all.  The entry's size class rides the entry.
            G-stage rows (kind 2, the nested G walk's GPA->PA leaves) never
            answer a REQUEST lookup — their match class is the G walk only.
            """
            vpn = vaddr >> s._cfg_page_offset_width
            si = _l2_set_of(vaddr)
            for w in range(s._cfg_l2_ways):
                if not s._state_l2_valid[si][w]:
                    continue
                if s._state_l2_kind[si][w] == 2:
                    continue
                if not (
                    s._state_l2_global[si][w] or s._state_l2_asid[si][w] == asid
                ):
                    continue
                if (
                    _is_combined(
                        s._state_l2_kind[si][w] == 1, s._state_l2_vmid[si][w]
                    )
                    and s._state_l2_vmid[si][w] != vmid
                ):
                    continue
                e_base = s._state_l2_base[si][w]
                e_size = s._state_l2_size[si][w]
                sz_shift = _SIZE_SHIFT[e_size] - s._cfg_page_offset_width
                mask = (1 << sz_shift) - 1 if sz_shift > 0 else 0
                if (vpn & ~mask) == (e_base & ~mask):
                    return si, w
            return si, -1

        def _g_l2_lookup(gpa, vmid):
            """§3.5: the G walk consults the L2 for the GPA->PA leaf before
            walking.  Matches G-stage rows (kind 2) only: block-base GPA
            (size-masked) + VMID.  Returns (set, way) or (set, -1)."""
            vpn = gpa >> s._cfg_page_offset_width
            si = _l2_set_of(gpa)
            for w in range(s._cfg_l2_ways):
                if not s._state_l2_valid[si][w]:
                    continue
                if s._state_l2_kind[si][w] != 2:
                    continue
                if s._state_l2_vmid[si][w] != vmid:
                    continue
                e_base = s._state_l2_base[si][w]
                e_size = s._state_l2_size[si][w]
                sz_shift = _SIZE_SHIFT[e_size] - s._cfg_page_offset_width
                mask = (1 << sz_shift) - 1 if sz_shift > 0 else 0
                if (vpn & ~mask) == (e_base & ~mask):
                    return si, w
            return si, -1

        def _g_row_hpa(si, way, gpa):
            """The G row's host PA for ``gpa`` (block base + spliced bits)."""
            shift = _SIZE_SHIFT[s._state_l2_size[si][way]]
            base = (s._state_l2_ppn[si][way] << s._cfg_page_offset_width) & ~(
                (1 << shift) - 1
            )
            return base | (gpa & ((1 << shift) - 1))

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

        # Q24(a) tag scope (spec §2 "Tag scope", ruled 2026-11-08): two
        # entries are the SAME tag scope iff SOME REQUEST's tag triple would
        # match both — ``global`` intersects every ASID; a single-stage
        # entry's VMID 0 intersects every VMID; a combined entry's VMID —
        # including VMID 0 (a legal hgatp value that does NOT make a
        # combined entry single-stage) — intersects only its own.  The
        # combined flavor is derived as ``combined or vmid != 0`` (see
        # _TLBEntry: the Inc-5 test seeds carry only vmid).
        def _assert_single_hit(entries, arr_size):
            """D15 invariant (plan §6.5 exit gate): no two valid entries of
            one array overlap within one tag scope (Q24(a) intersection
            rule).  Called from up_commit after fills when
            PYO3_MMU_INVARIANT=1."""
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
                    same_scope = _tag_scope_match(
                        _is_combined(e.combined, e.vmid), e.vmid, e.asid,
                        e.global_,
                        _is_combined(f.combined, f.vmid), f.vmid, f.asid,
                        f.global_,
                    )
                    if same_scope and e_lo <= f_hi and f_lo <= e_hi:
                        raise AssertionError(
                            "MMUCL: two valid entries overlap in one tag "
                            "scope (D15 invariant broken): %#x/%#x"
                            % (e.vtag, f.vtag)
                        )

        def _l2_plan_fill(
            vaddr, size, asid, vmid=0, combined=False, gstage=False
        ) -> Tuple[int, int, List[Tuple[int, int]]]:
            """Plan an L2 fill (PURE read; the commit applies it).

            Returns (set, way, evict_list): overlap victims per D15 (same
            scope per Q24(a), overlapping range) are killed at commit, then
            the fill lands on the first free way or the PLRU victim.  A
            G-stage row is its own match class (G-walk lookups only), so it
            is same-scope with G rows of an intersecting VMID only."""
            vpn = vaddr >> s._cfg_page_offset_width
            sz_shift = _SIZE_SHIFT[size] - s._cfg_page_offset_width
            new_lo = vpn & ~((1 << sz_shift) - 1)
            new_hi = new_lo + ((1 << sz_shift) - 1)
            si = _l2_set_of(vaddr)
            n_comb = _is_combined(combined, vmid)
            victim = -1
            evict = []
            for w in range(s._cfg_l2_ways):
                if not s._state_l2_valid[si][w]:
                    if victim < 0:
                        victim = w
                    continue
                e_kind = s._state_l2_kind[si][w]
                if (e_kind == 2) != gstage:
                    # different match classes never co-match one lookup
                    continue
                e_comb = _is_combined(e_kind == 1, s._state_l2_vmid[si][w])
                if not _tag_scope_match(
                    e_comb, s._state_l2_vmid[si][w], s._state_l2_asid[si][w],
                    s._state_l2_global[si][w],
                    n_comb, vmid, asid, False,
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
                a=s._state_l2_a[si][way],
                d=s._state_l2_d[si][way],
                global_=s._state_l2_global[si][way],
                user=s._state_l2_user[si][way],
                pbmt=s._state_l2_pbmt[si][way],
                combined=s._state_l2_kind[si][way] == 1,
            )

        def _mmutc_lookup(stage, level, prefix, asid, vmid=0):
            """§3.4 step 2 key: ``(stage, level, prefix, ASID, VMID, global)``
            — an S pointer, a VS pointer and a G pointer for the same
            address are distinct entries and never alias.  Tag rules (§2.4):
            an S-stage pointer is tagged by ASID (VMID 0, ignored), a VS
            pointer by (ASID, VMID), a G pointer by VMID.  Returns the entry
            index or -1."""
            for i in range(s._cfg_mmutc_size):
                e = s._state_mmutc[i]
                if not (
                    e.valid
                    and e.stage == stage
                    and e.level == level
                    and e.prefix == prefix
                ):
                    continue
                if stage == 2:
                    if e.vmid != vmid:
                        continue
                elif stage == 1:
                    if e.vmid != vmid or not (e.global_ or e.asid == asid):
                        continue
                else:
                    if not (e.global_ or e.asid == asid):
                        continue
                return i
            return -1

        # ------------------------------------------------------------------
        # Inc 5 (§3.9, D8/D9/D13): fence sweep scope and the one-shot sweep.
        # ------------------------------------------------------------------

        def _fence_in_scope(form, scope, vmid, global_, asid, lo, hi,
                            combined=False):
            """§3.9 step 3: does this fence kill one entry?

            Axes, in the spec's own terms:
              - stage scope ("for the fence's stage scope"; D13: a combined
                two-stage entry dies to BOTH hfence forms): ``combined`` is
                derived by the CALLER as ``combined or vmid != 0`` (the
                Inc-5 test seeds carry only vmid; Q24(a): VMID 0 does not
                make a combined entry single-stage, so real fills carry the
                flavor bit).  sfence.vma covers S-stage; hfence.vvma covers
                VS + combined; hfence.gvma covers G + combined.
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
                        combined=_is_combined(e.combined, e.vmid),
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
                        combined=_is_combined(
                            s._state_l2_kind[si][w] == 1,
                            s._state_l2_vmid[si][w],
                        ),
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
                    combined=_is_combined(e.stage != 0, e.vmid),
                ):
                    s._state_mmutc[i] = _make_mmutc_entry()

        def _fence_walk_in_scope(w, form):
            """§3.9 step 2: a walk is in scope when its regime falls under
            the fence's form (sfence.vma covers S-stage walks; hfence.vvma
            covers VS-stage walks; hfence.gvma covers G-stage walks and
            combined entries).  A two-stage walk spans VS + G + the combined
            fill, so BOTH hfence forms drain it; the single-stage S walk is
            sfence.vma's only."""
            if w.two_stage:
                return form in (FENCE_HFENCE_VVMA, FENCE_HFENCE_GVMA)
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
        s._mmutc_lookup = _mmutc_lookup

        def _regime(req, is_i):
            """Per-request translation regime (§3.2/§3.5, from the latched
            context, §2.8): returns ``(two_stage, vsatp, hgatp, walk_asid)``.

            A forced request (``force_virt``) or ``v`` with VS-stage active
            takes the two-stage walk (§3.5).  With BOTH stages Bare the
            answer is identity and is never cached (R16) — the caller takes
            the identity path.  ``walk_asid`` is vsatp's ASID for two-stage
            fills/tags, satp's otherwise."""
            if is_i:
                forced = bool(req.itlb_req_v or req.itlb_req_force_virt)
                satp = req.itlb_req_satp & ((1 << 64) - 1)
                vsatp = req.itlb_req_vsatp & ((1 << 64) - 1)
                hgatp = req.itlb_req_hgatp & ((1 << 64) - 1)
            else:
                forced = bool(req.v or req.force_virt)
                satp = req.satp & ((1 << 64) - 1)
                vsatp = req.vsatp & ((1 << 64) - 1)
                hgatp = req.hgatp & ((1 << 64) - 1)
            active = (
                ((vsatp >> 60) & 0xF) == 8 or ((hgatp >> 60) & 0xF) == 8
            )
            two_stage = forced and active
            walk_asid = _target_asid(vsatp if two_stage else satp)
            return two_stage, vsatp, hgatp, walk_asid

        def _walk_ctx(nxt):
            """(asid, vmid, vsatp, hgatp) of one walk's latched context.

            VMID extraction: the tree's own Spike ``HGATP64_VMID`` mask
            (``encoding.h``: ``0x03FFF00000000000``) = bits 57:44, above
            the 44-bit ``HGATP64_PPN`` — 14 bits wide as ruled (ADR 0057
            §4; its "bits 53:40" transcription of the mask is off by one
            digit field, the width ruling is unaffected)."""
            if nxt.ireq is not None:
                two, vsatp, hgatp, asid = _regime(nxt.ireq, True)
            else:
                two, vsatp, hgatp, asid = _regime(nxt.req, False)
            vmid = (hgatp >> 44) & 0x3FFF
            return asid, vmid, vsatp, hgatp

        def _miss_key(req, is_i):
            """§3.6 step 1 coalescing key: the miss VA reduced to the page
            the miss is for, plus the latched context's stage regime and
            roots (§2.5 "stage-regime, latched VM context").  The fence
            generation gates attachment separately (§3.9 step 5)."""
            if is_i:
                vaddr = req.itlb_req_vaddr & ((1 << 64) - 1)
                satp = req.itlb_req_satp & ((1 << 64) - 1)
                vsatp = req.itlb_req_vsatp & ((1 << 64) - 1)
                hgatp = req.itlb_req_hgatp & ((1 << 64) - 1)
            else:
                vaddr = req.vaddr & ((1 << 64) - 1)
                satp = req.satp & ((1 << 64) - 1)
                vsatp = req.vsatp & ((1 << 64) - 1)
                hgatp = req.hgatp & ((1 << 64) - 1)
            two_stage, _, _, walk_asid = _regime(req, is_i)
            page = vaddr >> s._cfg_page_offset_width
            return (
                page,
                walk_asid,
                satp & 0xFFFFFFFFFFF,
                vsatp & 0xFFFFFFFFFFF,
                hgatp & 0xFFFFFFFFFFF,
                two_stage,
            )

        # (Walker staging moved into up_walk — @update_once blocks never
        # write _state_*, the @update_ff commit applies staged ops.
        # Coalescing attachments live on _WalkState.waiters (§3.6).)

        def _claim_walk(widx):
            """Q29(a) claim view of a walker slot: the STAGED slot when one
            exists (up_walk stages the whole pool each tick, and this block
            stages its own updates before later arms consult it), else the
            committed state.  A same-cycle PL2 response is claimable from
            the staged ``wait_resp``/``wait_ad`` the issue set THIS tick —
            those bits commit only at the clock edge, so consulting the
            committed state alone would refuse a legal same-cycle claim."""
            if s._next_walkers is not None:
                return s._next_walkers[widx]
            return s._state_walkers[widx]

        # ==================================================================
        # Layer 2: request processing (§3.1 lookup / §3.2 identity)
        # ==================================================================

        @update_once
        def up_process_requests():
            s._next_d_resp_req = None
            s._next_i_resp_req = None
            s._next_missq_pushes = []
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
                two_stage, _vsatp, _hgatp, asid = _regime(req, False)
                # §3.1 step 2 (Q26(a)): the lookup is UNDER the request's
                # VMID (the latched hgatp value, §2.8) — a combined entry
                # matches only when ``vmid == request VMID``.
                req_vmid = _target_vmid(_hgatp)
                forced = bool(req.v or req.force_virt)
                # Page-fault code family (§3.8 step 1): guest codes for
                # two-stage requests, single-stage codes otherwise.
                pcode = (
                    _guest_fault_code(req) if two_stage else _page_fault_code(req)
                )

                # §3.2 identity fast path (D16/R16/R19).  A forced request
                # with BOTH stages Bare is identity too and is never cached
                # (R16) — only `force_virt`/`v` with a stage active walks
                # (§3.5, Inc 7).
                bare = _d_eff_priv(req) == 3 and req.cur_priv == 3
                if (forced and not two_stage) or (
                    not forced and (bare or satp_mode != 8)
                ):
                    if _resp_room_d():
                        s._next_d_resp_req = _d_identity(req)
                        s._pending_dreq = None
                else:
                    hit = _l1_lookup(
                        s._state_dtlb, s._cfg_dtlb_size, vaddr, asid, req_vmid
                    )
                    is_store = req.cmd in (CMD_ST, CMD_ATOM_W)
                    walk_it = hit < 0
                    if hit >= 0 and _resp_room_d():
                        e = s._state_dtlb[hit]
                        # §3.1 step 4: hit-time permission check against
                        # the request's cmd/cur_priv/sum/mxr regime.
                        eff = _d_eff_priv(req)
                        s_mode = eff == 1
                        if e.user and s_mode and not req.sum:
                            s._next_d_resp_req = _d_fault(req, pcode)
                            s._pending_dreq = None
                        elif not e.user and eff == 0:
                            s._next_d_resp_req = _d_fault(req, pcode)
                            s._pending_dreq = None
                        elif req.cmd == CMD_LD and not (
                            (e.perm & ITLB_PERM_R)
                            or (req.mxr and (e.perm & ITLB_PERM_X))
                        ):
                            s._next_d_resp_req = _d_fault(req, pcode)
                            s._pending_dreq = None
                        elif is_store and not (e.perm & ITLB_PERM_W):
                            s._next_d_resp_req = _d_fault(req, pcode)
                            s._pending_dreq = None
                        elif not _ad_hit_ok(e.a, e.d, is_store):
                            # §3.1 step-4 A/D rule (Q3-A): an A/D-deficient
                            # hit is treated as a MISS — the walk applies
                            # §3.7 (Svadu CAS where ADUE=1, page fault
                            # where ADUE=0).  Not consumed here: the miss
                            # path below takes it.
                            walk_it = True
                        else:
                            s._next_d_resp_req = _d_hit_resp(req, e)
                            s._next_dtlb_touch_req = hit
                            s._pending_dreq = None
                    elif hit >= 0:
                        # Answer slot full: hold the request in place and
                        # retry next cycle (unchanged behavior).
                        walk_it = False
                    if walk_it:
                        # §3.3 step 3: L1 miss (or A/D-deficient hit
                        # degraded to a miss) → the shared L2 is probed.
                        # A hit REFILLS the requesting L1 and answers from
                        # the refilled entry (zero PTE reads, l1_hit=False
                        # — an L2 hit is not a DTLB hit, §1.2).
                        si, way = _l2_probe(vaddr, asid, req_vmid)
                        l2_walk = way < 0
                        if way >= 0 and _resp_room_d():
                            e2 = _l2_row_entry(si, way)
                            # Hit-time permission re-check (same rules the
                            # walk applied, §3.1 step 4).
                            eff = _d_eff_priv(req)
                            s_mode = eff == 1
                            if e2.user and s_mode and not req.sum:
                                s._next_d_resp_req = _d_fault(req, pcode)
                                s._pending_dreq = None
                            elif not e2.user and eff == 0:
                                s._next_d_resp_req = _d_fault(req, pcode)
                                s._pending_dreq = None
                            elif req.cmd == CMD_LD and not (
                                (e2.perm & ITLB_PERM_R)
                                or (req.mxr and (e2.perm & ITLB_PERM_X))
                            ):
                                s._next_d_resp_req = _d_fault(req, pcode)
                                s._pending_dreq = None
                            elif is_store and not (e2.perm & ITLB_PERM_W):
                                s._next_d_resp_req = _d_fault(req, pcode)
                                s._pending_dreq = None
                            elif not _ad_hit_ok(e2.a, e2.d, is_store):
                                # Q3-A: the same A/D rule covers the
                                # L2-hit refill answer → walk.
                                l2_walk = True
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
                        elif way >= 0:
                            l2_walk = True  # answer slot full: walk (as before)
                        if l2_walk:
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
                two_stage, _vsatp, _hgatp, asid = _regime(ireq, True)
                # §3.1 step 2 (Q26(a)): lookup under the request's VMID.
                req_vmid = _target_vmid(_hgatp)
                forced = bool(ireq.itlb_req_v or ireq.itlb_req_force_virt)
                # §3.8 step 1 code family (fetch): 12 single-stage,
                # 0x14 two-stage guest.
                pcode = 0x14 if two_stage else ITLB_FAULT_INSTR_PAGE_FAULT
                mmode_fetch = ireq.itlb_req_cur_priv == 3  # F5: MPRV n/a
                if (forced and not two_stage) or (
                    not forced and (mmode_fetch or satp_mode != 8)
                ):
                    if _resp_room_i():
                        s._next_i_resp_req = _i_identity(ireq)
                        s._pending_ireq = None
                else:
                    hit = _l1_lookup(
                        s._state_itlb, s._cfg_itlb_size, vaddr, asid, req_vmid
                    )
                    walk_it = hit < 0
                    if hit >= 0 and _resp_room_i():
                        e = s._state_itlb[hit]
                        # Hit-time U/S fetch re-check (F5).
                        if (e.user and ireq.itlb_req_cur_priv == 1) or (
                            not e.user and ireq.itlb_req_cur_priv == 0
                        ):
                            s._next_i_resp_req = _i_fault(ireq, pcode)
                            s._pending_ireq = None
                        elif not _ad_hit_ok(e.a, e.d, False):
                            # Q3-A: ANY access requires a=1 — an A=0 hit
                            # is treated as a MISS and walked (§3.7).
                            walk_it = True
                        else:
                            s._next_i_resp_req = _i_hit_resp(ireq, e)
                            s._next_itlb_touch_req = hit
                            s._pending_ireq = None
                    elif hit >= 0:
                        walk_it = False  # answer slot full: hold and retry
                    if walk_it:
                        # §3.3 step 3: I-side L2 probe — a hit refills the
                        # ITLB and answers (l1_hit=False on the D wire is
                        # the D-side counterpart; I-side responses carry no
                        # l1_hit field — the I-cache re-runs its lookup).
                        si, way = _l2_probe(vaddr, asid, req_vmid)
                        l2_walk = way < 0
                        if way >= 0 and _resp_room_i():
                            e2 = _l2_row_entry(si, way)
                            if (e2.user and ireq.itlb_req_cur_priv == 1) or (
                                not e2.user and ireq.itlb_req_cur_priv == 0
                            ):
                                s._next_i_resp_req = _i_fault(ireq, pcode)
                                s._pending_ireq = None
                            elif not _ad_hit_ok(e2.a, e2.d, False):
                                # Q3-A: the same A/D rule covers the
                                # L2-hit refill answer → walk.
                                l2_walk = True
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
                        elif way >= 0:
                            l2_walk = True  # answer slot full: walk (as before)
                        if l2_walk:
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
                            reread_pa = (
                                nxt.g_pte_paddr
                                if nxt.ad_reread_g
                                else nxt.leaf_pte_paddr
                            )
                            s.mmu_pl2_req(
                                MMUPL2Req(paddr=reread_pa, size=8, id=wi)
                            )
                            nxt.wait_resp = True
                            nxt.ad_reread = False
                            nxt.resp_kind = "ad_g" if nxt.ad_reread_g else "ad_vs"
                        # else: stalled at issue this cycle (no MSHR free);
                        # retried next cycle — never dropped (§1.5/D10).
                        pool[wi] = nxt
                    elif nxt.timer > 1:
                        nxt.timer -= 1
                        pool[wi] = nxt
                    elif nxt.two_stage and nxt.in_g:
                        # ---- nested G walk (§3.5): the G level's pointer
                        # consult ((G, level, prefix), §3.4 step 2) then its
                        # PTE read at a HOST PA.  The G walk is a walk in
                        # its own right; one PL2 read per walker per cycle.
                        gpa = nxt.g_gpa
                        gidx = (gpa >> (12 + nxt.g_level * 9)) & 0x1FF
                        gprefix = gpa >> (12 + nxt.g_level * 9)
                        _asid, vmid, _vs, _hg = _walk_ctx(nxt)
                        gmi = _mmutc_lookup(2, nxt.g_level, gprefix, 0, vmid)
                        if gmi >= 0:
                            nxt.g_ptbase = s._state_mmutc[gmi].next_ppn << 12
                            nxt.g_level -= 1
                            nxt.timer = s._cfg_walk_level_latency
                            s._next_mmutc_touches.append(gmi)
                            pool[wi] = nxt
                            continue
                        pte_paddr = nxt.g_ptbase + gidx * 8
                        if s.mmu_pl2_req.rdy():
                            s.mmu_pl2_req(MMUPL2Req(paddr=pte_paddr, size=8, id=wi))
                            nxt.wait_resp = True
                            nxt.g_pte_paddr = pte_paddr
                            nxt.resp_kind = "g"
                        # else: stalled at issue (no MSHR free), never dropped.
                        pool[wi] = nxt
                    elif nxt.two_stage and nxt.vs_hpa_ready:
                        # The current guest-table read's GPA has been
                        # G-translated: issue the VS PTE read at its HOST PA.
                        if s.mmu_pl2_req.rdy():
                            s.mmu_pl2_req(
                                MMUPL2Req(paddr=nxt.vs_hpa, size=8, id=wi)
                            )
                            nxt.wait_resp = True
                            nxt.leaf_pte_paddr = nxt.vs_hpa
                            nxt.vs_hpa_ready = False
                            nxt.resp_kind = "vs"
                        pool[wi] = nxt
                    else:
                        # Issue this level's PTE read (§3.5 step 2), after
                        # the MMUTC consult (§3.4 step 1).  id = walker
                        # index (§1.5/§1.6: matched to the walker slot).
                        vaddr = _walk_req_vaddr(nxt)
                        idx = (vaddr >> (12 + nxt.level * 9)) & 0x1FF
                        prefix = vaddr >> (12 + nxt.level * 9)
                        asid, vmid, _vs, _hg = _walk_ctx(nxt)
                        mmi = _mmutc_lookup(
                            1 if nxt.two_stage else 0,
                            nxt.level, prefix, asid, vmid,
                        )
                        if mmi >= 0:
                            nxt.ptbase = s._state_mmutc[mmi].next_ppn << 12
                            nxt.level -= 1
                            nxt.timer = s._cfg_walk_level_latency
                            s._next_mmutc_touches.append(mmi)
                            pool[wi] = nxt
                            continue
                        pte_paddr = nxt.ptbase + idx * 8
                        if nxt.two_stage:
                            # Every guest table READ is itself translated
                            # (§3.5): G-translate the entry's GPA — via the
                            # L2 G leaf (§3.5: "consults ... the L2 for the
                            # GPA->PA leaf") or the nested G walk — before
                            # the PL2 read issues.
                            if nxt.vs_bare:
                                # VS stage identity (vsatp Bare): GPA = GVA,
                                # and the synthetic VS leaf is reached.
                                _start_leaf_g(wi, nxt)
                                pool[wi] = nxt
                                continue
                            # Q30(a): remember THIS VS PTE read's own GPA —
                            # its fetch is an implicit G-stage load and its
                            # A/D write-back an implicit G-stage store.
                            nxt.vs_pte_gpa = pte_paddr
                            gsi, gway = _g_l2_lookup(pte_paddr, vmid)
                            if gway >= 0:
                                row_perm = s._state_l2_perm[gsi][gway]
                                if not (row_perm & ITLB_PERM_R):
                                    # Q30(a): the implicit PTE fetch is a
                                    # LOAD at the G stage; a G leaf with no
                                    # R denies it -> walk fault with
                                    # fault_inst = 0x3000 (§3.8 step 1).
                                    s._finish_walk_fault_into(
                                        wi, nxt,
                                        addr2=pte_paddr >> 2,
                                        inst=_TINST_VS_PTE_FETCH,
                                    )
                                    pool[wi] = nxt
                                    continue
                                nxt.vs_pte_g_perm = row_perm
                                nxt.vs_hpa = _g_row_hpa(gsi, gway, pte_paddr)
                                nxt.vs_hpa_ready = True
                                nxt.timer = 0
                                s._next_l2_touches.append((gsi, gway))
                                pool[wi] = nxt
                                continue
                            nxt.g_gpa = pte_paddr
                            nxt.g_for_leaf = False
                            nxt.g_level = 2
                            nxt.g_ptbase = (nxt.hgatp & 0xFFFFFFFFFFF) << 12
                            nxt.in_g = True
                            nxt.timer = s._cfg_walk_level_latency
                            pool[wi] = nxt
                            continue
                        if s.mmu_pl2_req.rdy():
                            s.mmu_pl2_req(MMUPL2Req(paddr=pte_paddr, size=8, id=wi))
                            nxt.wait_resp = True
                            nxt.leaf_pte_paddr = pte_paddr
                            nxt.resp_kind = "s"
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
                            key = _miss_key(head.dreq, False)
                            for wj, wr in enumerate(pool):
                                if (
                                    wr.active
                                    and wr.req is not None
                                    and _miss_key(wr.req, False) == key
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
                            key = _miss_key(head.ireq, True)
                            for wj, wr in enumerate(pool):
                                if (
                                    wr.active
                                    and wr.ireq is not None
                                    and _miss_key(wr.ireq, True) == key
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
                    nw = _copy_walk(w)
                    nw.ireq = grant.ireq
                    nw.req = None
                    two_stage, vsatp, hgatp, _asid = _regime(grant.ireq, True)
                else:
                    nw = _copy_walk(w)
                    nw.req = grant.dreq
                    nw.ireq = None
                    two_stage, vsatp, hgatp, _asid = _regime(grant.dreq, False)
                nw.active = True
                nw.wait_resp = False
                nw.wait_ad = False
                nw.ad_reread = False
                nw.done = False
                nw.result = None
                nw.iresult = None
                nw.level = 2
                nw.timer = s._cfg_walk_level_latency
                nw.ad_retries = 0
                nw.waiters = ()
                # P2R: the split-release marker is walk-scoped state — a
                # stale carry-over through _copy_walk would partition the
                # NEXT walk's fan-out (a clean store walk would answer its
                # own request with a fault).
                nw.split_release = False
                nw.gen = grant.gen  # §2.5: fence generation at acceptance
                # Inc 7 (§3.5, D13): the two-stage regime and its roots ride
                # the walk.  The VS walk starts at the vsatp root — a GPA,
                # itself translated through the hgatp G stage per read.
                nw.two_stage = two_stage
                nw.vsatp = vsatp
                nw.hgatp = hgatp
                nw.vs_bare = two_stage and ((vsatp >> 60) & 0xF) != 8
                nw.hgatp_bare = ((hgatp >> 60) & 0xF) != 8
                nw.in_g = False
                nw.g_level = 2
                nw.g_ptbase = 0
                nw.g_gpa = 0
                nw.g_for_leaf = False
                nw.g_hpa = 0
                nw.g_pte_paddr = 0
                nw.g_leaf_pte = 0
                nw.g_leaf_new_pte = 0
                nw.g_leaf_perm = 0
                nw.g_leaf_global = False
                nw.g_leaf_size = _PAGE_4K
                nw.g_leaf_pbmt = 0
                nw.g_leaf_user = False
                nw.g_leaf_need_ad = False
                nw.g_leaf_level = 0
                nw.leaf_need_ad = False
                nw.vs_hpa = 0
                nw.vs_hpa_ready = False
                nw.resp_kind = "s"
                nw.ad_targets = ()
                nw.ad_target = ""
                nw.ad_reread_g = False
                if two_stage:
                    nw.ptbase = (vsatp & 0xFFFFFFFFFFF) << 12  # GPA of root
                else:
                    if grant_is_i:
                        satp = grant.ireq.itlb_req_satp & ((1 << 64) - 1)
                    else:
                        satp = grant.dreq.satp & ((1 << 64) - 1)
                    nw.ptbase = (satp & 0xFFFFFFFFFFF) << 12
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

        def _finish_walk_into(widx, nxt, combined=False, vmid=0):
            """§3.5 step 5 for walker slot widx: fill the requesting side's
            L1 with the NATIVE size, fill the shared L2 per §3.3 (4K/2M
            directly; a 1G leaf as ONLY the containing 2M unit, D18), fan
            out to the walker's coalesced waiters under THEIR OWN keys
            (§3.6 step 2), and answer the walker's own request with
            l1_hit=False (§1.2).  ``combined`` marks the one combined
            VA->PA entry of D13 (tagged (ASID, VMID), permissions folded by
            the caller).

            Release gate (Q3-A + P2R): the fill and the fan-out release
            only when the leaf satisfies the AD step's command UNION —
            the walker's own request plus EVERY coalesced waiter's
            command.  A waiter may coalesce after the AD CAS was issued
            (the walk stays active across the CAS flight), so the union is
            re-evaluated HERE, at the release point; an unsatisfied union
            re-enters the AD step (Svadu CAS where ADUE=1).  Where ADUE=0
            the release is PER-WAITER (P2R, revision round 1): an A
            shortfall faults every requester by ITS access type; a
            D-only shortfall faults only the store/AMO requesters (cause
            15) and releases the load/fetch requesters with the filled
            (a=1, d=0) entry (pure-store keeps MMU-T15 — fault, no fill).
            A load-walk-filled entry must not release a store waiter when
            d=0."""
            store_u = _ad_need_store(nxt)
            # Folded entry A/D (§2.1 a/d fields): both stages' bits for a
            # combined entry (the intersection form used for perm).
            ent_a = nxt.leaf_a and (nxt.g_leaf_a if combined else True)
            ent_d = nxt.leaf_d and (nxt.g_leaf_d if combined else True)
            # P2R: a set split_release re-enters here (two-stage mixed
            # case — one leaf's CAS ran after the split was classified)
            # and skips the gate: the fill + split fan-out below proceed
            # with the leaf's own (a=1, d=0).
            if not nxt.split_release and not _ad_hit_ok(
                ent_a, ent_d, store_u
            ):
                if combined:
                    nxt.leaf_need_ad = (not nxt.leaf_a) or (
                        store_u and not nxt.leaf_d
                    )
                    nxt.g_leaf_need_ad = (not nxt.g_leaf_a) or (
                        store_u and not nxt.g_leaf_d
                    )
                    _two_stage_update_ad(widx, nxt)
                    return
                is_dside = nxt.req is not None
                hade = nxt.req.hade_m if is_dside else nxt.ireq.itlb_req_hade_m
                if not hade:
                    # P2R (revision round 1) split release.  An A
                    # shortfall (ANY access requires A) faults every
                    # requester by ITS access type (12 instr / 13 load /
                    # 15 store-AMO); a D-only shortfall splits the
                    # release — store/AMO requesters fault (cause 15 /
                    # guest 0x17), load/fetch requesters release
                    # normally with the filled (a=1, d=0) entry.  A
                    # pure-store D-only walk keeps MMU-T15: fault, no
                    # fill.
                    if (not nxt.leaf_a) or _all_store_requesters(nxt):
                        s._finish_walk_fault_into(widx, nxt)
                        return
                    nxt.split_release = True
                else:
                    # Svadu leaf-only CAS through PL2 (§3.7 step 2) under the
                    # current union, as a STORE-class write.
                    pte = nxt.leaf_pte
                    new_pte = pte
                    if not (pte & _PTE_A):
                        new_pte |= _PTE_A
                    if store_u and not (pte & _PTE_D):
                        new_pte |= _PTE_D
                    nxt.leaf_new_pte = new_pte
                    nxt.wait_ad = True
                    nxt.ad_target = "vs"
                    s.mmu_pl2_ad_write(
                        MMUADWrite(
                            paddr=nxt.leaf_pte_paddr,
                            expected_pte=pte,
                            new_pte=new_pte,
                            id=widx,
                        )
                    )
                    s._stage_walker(widx, nxt)
                    return
            vaddr = _walk_req_vaddr(nxt)
            is_dside = nxt.req is not None
            asid, _vmid, _vs, _hg = _walk_ctx(nxt)
            if is_dside:
                entry = _make_entry(
                    valid=True,
                    vtag=s._l1_vtag(vaddr, nxt.leaf_size),
                    ppn=nxt.leaf_paddr >> s._cfg_page_offset_width,
                    size=nxt.leaf_size,
                    asid=asid,
                    vmid=vmid,
                    perm=nxt.leaf_perm,
                    a=ent_a,
                    d=ent_d,
                    global_=nxt.leaf_global,
                    user=nxt.leaf_user,
                    pbmt=nxt.leaf_pbmt,
                    combined=combined,
                )
                victim = _lru_victim(
                    s._state_dtlb, s._state_dtlb_recency, s._cfg_dtlb_size, -1
                )
                s._next_dtlb_fill.append((victim, entry))
                s._next_dtlb_touch_walk.append(victim)
                if nxt.split_release and nxt.req.cmd in (
                    CMD_ST, CMD_ATOM_W
                ):
                    # P2R split: the owner's own store/AMO demand takes
                    # its page fault under its own key (cause 15).
                    s._next_d_resp_walk.append(_d_fault(
                        nxt.req, _split_fault_code(nxt, nxt.req)
                    ))
                else:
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
                    vtag=s._l1_vtag(vaddr, nxt.leaf_size),
                    ppn=nxt.leaf_paddr >> s._cfg_page_offset_width,
                    size=nxt.leaf_size,
                    asid=asid,
                    vmid=vmid,
                    perm=nxt.leaf_perm,
                    a=ent_a,
                    d=ent_d,
                    global_=nxt.leaf_global,
                    user=nxt.leaf_user,
                    pbmt=nxt.leaf_pbmt,
                    combined=combined,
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
            # P2R split release: a store/AMO waiter takes its page fault
            # (cause 15 / guest 0x17) while load/fetch waiters release
            # normally with the filled (a=1, d=0) entry.
            # Payload recomposition (Gap 3, revision round 3): each
            # waiter's response paddr is recomposed from THAT waiter's
            # vaddr against the just-filled entry (page base of
            # nxt.leaf_paddr per nxt.leaf_size | the waiter's own page
            # offset within the leaf) — never the primary request's whole
            # leaf_paddr.  _l1_hit_paddr(entry, waiter_vaddr) is exactly
            # (leaf_paddr & ~(leaf_size-1)) | (vaddr_i & (leaf_size-1)).
            for att in nxt.waiters:
                if att.is_i:
                    s._next_i_resp_walk.append(_make_itlb_resp(
                        itlb_resp_valid=True,
                        itlb_resp_txn_id=att.ireq.itlb_req_txn_id,
                        itlb_resp_paddr=_l1_hit_paddr(
                            entry, att.ireq.itlb_req_vaddr
                        ),
                        itlb_resp_perm=nxt.leaf_perm,
                        itlb_resp_fault=ITLB_FAULT_NONE,
                        itlb_resp_fault_addr=0,
                    ))
                elif nxt.split_release and _req_is_store(att):
                    s._next_d_resp_walk.append(_d_fault(
                        att.dreq, _split_fault_code(nxt, att.dreq)
                    ))
                else:
                    s._next_d_resp_walk.append(_make_translate_result(
                        tag=att.dreq.tag,
                        paddr=_l1_hit_paddr(entry, att.dreq.vaddr),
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
                l2_base = s._l1_vtag(vaddr, _PAGE_2M)
                l2_ppn = (nxt.leaf_paddr & ~0x1FFFFF) >> s._cfg_page_offset_width
                l2_size = _PAGE_2M
            else:
                l2_base = s._l1_vtag(vaddr, nxt.leaf_size)
                l2_ppn = nxt.leaf_paddr >> s._cfg_page_offset_width
                l2_size = nxt.leaf_size
            si, way, evict = _l2_plan_fill(
                vaddr, l2_size, asid, vmid=vmid, combined=combined
            )
            s._next_l2_fill.append(_make_l2_fill_row(
                set=si,
                way=way,
                base=l2_base,
                size=l2_size,
                ppn=l2_ppn,
                perm=nxt.leaf_perm,
                user=nxt.leaf_user,
                pbmt=nxt.leaf_pbmt,
                asid=asid,
                vmid=vmid,
                a=ent_a,
                d=ent_d,
                kind=1 if combined else 0,
                global_=nxt.leaf_global,
            ))
            s._next_l2_evict.extend(evict)
            s._next_l2_touches.append((si, way))
            nxt.active = False
            nxt.wait_resp = False
            nxt.wait_ad = False
            nxt.ad_reread = False
            s._stage_walker(widx, nxt)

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

        # ==================================================================
        # Inc 7 two-stage helpers (§3.5, D13): the nested G walk's leaf
        # handling, the permission fold, and the per-leaf A/D queue.
        # ==================================================================

        def _is_store(nxt):
            return nxt.req is not None and nxt.req.cmd in (CMD_ST, CMD_ATOM_W)

        def _ad_need_store(nxt):
            """The AD-step command UNION (§3.7, Q3-A): the A/D requirement
            is evaluated against the union of the walker's own request and
            EVERY coalesced waiter's command — a load-walk-filled entry
            must not release a store waiter when d=0.  (Coalescing is
            side-restricted, so waiters carry the primary's side; I-side
            waiters are fetches and never demand D.)"""
            if _is_store(nxt):
                return True
            for att in nxt.waiters:
                if (
                    not att.is_i
                    and att.dreq is not None
                    and att.dreq.cmd in (CMD_ST, CMD_ATOM_W)
                ):
                    return True
            return False

        def _split_fault_code(nxt, req):
            """P2R split-release fault code: the page-fault family of the
            REQUESTER's own access type (§3.8 step 1 — 15 store/AMO
            single-stage, 0x17 the two-stage guest family; never a
            memory-fault code)."""
            if nxt.two_stage:
                return _guest_fault_code(req)
            return _page_fault_code(req)

        def _req_is_store(att):
            """True for a store/AMO coalesced waiter (P2R partition)."""
            return (
                not att.is_i
                and att.dreq is not None
                and att.dreq.cmd in (CMD_ST, CMD_ATOM_W)
            )

        def _all_store_requesters(nxt):
            """P2R MMU-T15 preservation: every requester (the walker's own
            request + every coalesced waiter) is a store/AMO — there is no
            load/fetch side to release normally, so the D-shortage walk
            faults outright (§6.2 MMU-T15: fault response, no fill)."""
            if nxt.ireq is not None:
                return False
            if nxt.req is None or nxt.req.cmd not in (CMD_ST, CMD_ATOM_W):
                return False
            for att in nxt.waiters:
                if not _req_is_store(att):
                    return False
            return True

        def _start_leaf_g(widx, nxt):
            """The guest leaf is reached: G-translate its GPA (§3.5: "the
            leaf guest entry gives a GPA; the stage-2 leaf gives the host
            PA").  The G stage consults the L2 for the GPA->PA leaf first
            and walks through the hgatp tables otherwise; with vsatp Bare
            the VS stage is identity and the leaf GPA is the GVA."""
            if nxt.vs_bare:
                gva = _walk_req_vaddr(nxt) & ((1 << 64) - 1)
                nxt.leaf_pte = 0
                nxt.leaf_paddr = gva  # GPA == GVA (VS-stage identity)
                nxt.leaf_perm = ITLB_PERM_R | ITLB_PERM_W | ITLB_PERM_X
                nxt.leaf_global = False
                nxt.leaf_size = _PAGE_1G  # covers all; min() keeps G's size
                nxt.leaf_pbmt = 0
                nxt.leaf_user = True
                nxt.leaf_need_ad = False
                # Identity leaves carry no A/D constraint (Q3-A).
                nxt.leaf_a = True
                nxt.leaf_d = True
            gpa = nxt.leaf_paddr & ((1 << 64) - 1)
            _asid, vmid, _vs, _hg = _walk_ctx(nxt)
            if nxt.hgatp_bare:
                # G stage identity (hgatp Bare): PA = GPA, never cached.
                nxt.g_hpa = gpa
                nxt.g_leaf_perm = ITLB_PERM_R | ITLB_PERM_W | ITLB_PERM_X
                nxt.g_leaf_size = _PAGE_1G
                nxt.g_leaf_global = False
                nxt.g_leaf_pbmt = 0
                nxt.g_leaf_user = True
                nxt.g_leaf_need_ad = False
                nxt.g_leaf_a = True  # identity: no A/D constraint (Q3-A)
                nxt.g_leaf_d = True
                nxt.in_g = False
                _two_stage_update_ad(widx, nxt)
                return
            gsi, gway = _g_l2_lookup(gpa, vmid)
            if gway >= 0:
                # Q3-A: the same A/D rule covers this answer path — an
                # A/D-deficient G row is treated as a MISS and walked, so
                # the §3.7 AD step runs at a real PTE read (a row hit is
                # a shortcut; the walk can always walk).
                store_u = _ad_need_store(nxt)
                row_a = s._state_l2_a[gsi][gway]
                row_d = s._state_l2_d[gsi][gway]
                if _ad_hit_ok(row_a, row_d, store_u):
                    # §3.5: the G walk consults the L2 for the GPA->PA leaf.
                    nxt.g_hpa = _g_row_hpa(gsi, gway, gpa)
                    nxt.g_leaf_perm = s._state_l2_perm[gsi][gway]
                    nxt.g_leaf_size = s._state_l2_size[gsi][gway]
                    nxt.g_leaf_global = s._state_l2_global[gsi][gway]
                    nxt.g_leaf_pbmt = s._state_l2_pbmt[gsi][gway]
                    nxt.g_leaf_user = s._state_l2_user[gsi][gway]
                    nxt.g_leaf_a = row_a
                    nxt.g_leaf_d = row_d
                    nxt.g_leaf_need_ad = False  # its A/D already ran
                    nxt.in_g = False
                    s._next_l2_touches.append((gsi, gway))
                    _two_stage_update_ad(widx, nxt)
                    return
                # A/D-deficient row hit → fall through to the G walk.
            nxt.g_gpa = gpa
            nxt.g_for_leaf = True
            nxt.g_level = 2
            nxt.g_ptbase = (nxt.hgatp & 0xFFFFFFFFFFF) << 12
            nxt.in_g = True
            nxt.timer = s._cfg_walk_level_latency

        def _two_stage_fill(widx, nxt):
            """§3.5 step 5 (D13): fold the two stages' permissions as the
            INTERSECTION, take the effective block size as the MIN of the
            two leaves', and fill ONE combined VA->PA entry tagged
            (ASID, VMID)."""
            size = min(nxt.leaf_size, nxt.g_leaf_size)
            nxt.leaf_perm &= nxt.g_leaf_perm
            nxt.leaf_user = nxt.leaf_user and nxt.g_leaf_user
            nxt.leaf_global = nxt.leaf_global and nxt.g_leaf_global
            nxt.leaf_size = size
            nxt.leaf_paddr = nxt.g_hpa
            nxt.leaf_pbmt = nxt.leaf_pbmt if nxt.leaf_pbmt else nxt.g_leaf_pbmt
            _asid, vmid, _vs, _hg = _walk_ctx(nxt)
            _finish_walk_into(widx, nxt, combined=True, vmid=vmid)

        def _two_stage_update_ad(widx, nxt):
            """§3.5 step 4 / §3.7 before the combined fill: each stage's
            leaf runs the A/D step under ITS ADUE (hade_h = henvcfg bit 61
            for the VS leaf, hade_m = menvcfg bit 61 for the G leaf);
            ADUE = 0 with a clear required bit faults (§3.7 step 5).

            P2R (revision round 1) at the ADUE=0 arms: an A shortfall
            still faults every requester (every access requires A); a
            D-only shortfall splits the release instead (store/AMO
            requesters fault, load/fetch requesters release with the
            filled (a=1, d=0) entry) — the shortfall leaf is dropped
            from the CAS queue and the split rides the walk state to the
            fan-out.  A pure-store D-only walk keeps MMU-T15 (fault)."""
            if nxt.req is not None:
                adue_vs, adue_g = nxt.req.hade_h, nxt.req.hade_m
            else:
                adue_vs = nxt.ireq.itlb_req_hade_h
                adue_g = nxt.ireq.itlb_req_hade_m
            vs_fault = nxt.leaf_need_ad and not adue_vs
            g_fault = nxt.g_leaf_need_ad and not adue_g
            a_fault = (vs_fault and not nxt.leaf_a) or (
                g_fault and not nxt.g_leaf_a
            )
            d_fault = (vs_fault and nxt.leaf_a) or (
                g_fault and nxt.g_leaf_a
            )
            if a_fault or (d_fault and _all_store_requesters(nxt)):
                s._finish_walk_fault_into(widx, nxt)
                return
            if d_fault:
                nxt.split_release = True
            targets = []
            if nxt.leaf_need_ad and adue_vs:
                targets.append("vs")
            if nxt.g_leaf_need_ad and adue_g:
                targets.append("g")
            if not targets:
                _two_stage_fill(widx, nxt)
                return
            nxt.ad_targets = tuple(targets)
            _issue_next_ad(widx, nxt)

        def _issue_next_ad(widx, nxt):
            """Issue the next queued A/D compare-and-set (§3.7 step 2): a
            leaf-only atomic CAS through PL2 as a STORE-class write."""
            tgt = nxt.ad_targets[0]
            if tgt == "vs":
                if nxt.two_stage and not (
                    nxt.hgatp_bare or (nxt.vs_pte_g_perm & ITLB_PERM_W)
                ):
                    # §3.7 step 2 (ruled Q30(a), 2026-11-10): on a two-stage
                    # walk the A/D write-back is an implicit STORE to the VS
                    # page table and is permission-checked as one — G-stage
                    # WRITE permission for the VS-page-table GPA the PTE
                    # fetch was translated through.  Denial = walk fault
                    # (no fill, §3.8 step 2) with the guest code of the
                    # original access, fault_addr2 = the AD-target VS-PTE
                    # GPA >> 2, fault_inst = 0x3020.
                    s._finish_walk_fault_into(
                        widx, nxt,
                        addr2=nxt.vs_pte_gpa >> 2,
                        inst=_TINST_AD_WRITEBACK,
                    )
                    return
                pte_paddr, pte = nxt.leaf_pte_paddr, nxt.leaf_pte
            else:
                pte_paddr, pte = nxt.g_pte_paddr, nxt.g_leaf_pte
            new_pte = pte
            if not (pte & _PTE_A):
                new_pte |= _PTE_A
            if _ad_need_store(nxt) and not (pte & _PTE_D):
                new_pte |= _PTE_D
            if tgt == "vs":
                nxt.leaf_new_pte = new_pte
            else:
                nxt.g_leaf_new_pte = new_pte
            nxt.ad_target = tgt
            nxt.wait_ad = True
            s.mmu_pl2_ad_write(
                MMUADWrite(
                    paddr=pte_paddr, expected_pte=pte, new_pte=new_pte, id=widx,
                )
            )

        @update_once
        def up_pl2_collect():
            # Per-walker completion lists are staged here (up_walk cleared
            # them earlier this cycle; this block appends).  Drain the WHOLE
            # response FIFOs: with the pool, several walkers complete per
            # cycle and a single-response pass would strand the others.
            # Q29(a): delivery is stage-aware and pop-only-when-deliverable
            # — an unclaimed response is HELD in its FIFO (never dropped)
            # until the issuing walker can claim it; the claim consults the
            # staged walker state (_claim_walk) because a same-cycle serve
            # lands in the tick the issue staged wait_resp/wait_ad, which
            # commits only at the clock edge.
            held_ad = []
            held = []

            # ---- A/D compare-and-set completions (§3.7 steps 2-4) ----
            while s._pending_ad_resps:
                ad_resp = s._pending_ad_resps.pop(0)
                widx = ad_resp.id & (s._cfg_num_walkers - 1)
                st = _claim_walk(widx)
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
                        s._finish_walk_fault_into(widx, nxt, mem_fault=True)
                    elif ad_resp.success:
                        if nxt.two_stage:
                            # The CAS set the required bits on one leaf of
                            # the queued pair; run the next target or fold
                            # and fill.
                            if nxt.ad_target == "vs":
                                nxt.leaf_pte = nxt.leaf_new_pte
                                nxt.leaf_need_ad = False
                            else:
                                nxt.g_leaf_pte = nxt.g_leaf_new_pte
                                nxt.g_leaf_need_ad = False
                            nxt.ad_targets = nxt.ad_targets[1:]
                            nxt.wait_ad = False
                            if nxt.ad_targets:
                                _issue_next_ad(widx, nxt)
                            else:
                                _two_stage_fill(widx, nxt)
                        else:
                            # Re-parse the UPDATED PTE (the CAS wrote the
                            # required bits); the leaf result is now final
                            # (need_ad clears).  leaf_pte tracks the PTE
                            # as currently in memory (a later gate re-CAS
                            # must compare against THIS value).
                            kind, a, b = _parse_leaf_with_req(
                                nxt, nxt.leaf_new_pte
                            )
                            if kind != _WALK_LEAF:  # pragma: no cover
                                raise AssertionError(
                                    "MMUCL: leaf re-parse after CAS failed"
                                )
                            paddr, (perm, global_, size, pbmt, need_ad, user) = a, b
                            if need_ad:  # pragma: no cover (invariant)
                                raise AssertionError(
                                    "MMUCL: A/D still clear after CAS"
                                )
                            nxt.leaf_paddr = paddr
                            nxt.leaf_perm = perm
                            nxt.leaf_global = global_
                            nxt.leaf_size = size
                            nxt.leaf_pbmt = pbmt
                            nxt.leaf_user = user
                            nxt.leaf_pte = nxt.leaf_new_pte
                            nxt.leaf_a = bool(nxt.leaf_new_pte & _PTE_A)
                            nxt.leaf_d = bool(nxt.leaf_new_pte & _PTE_D)
                            _finish_walk_into(widx, nxt)
                    else:
                        # CAS mismatch (§3.7 step 4): re-read the leaf and
                        # re-check (Svadu step-7 discipline).  Bounded: a
                        # persistent mismatch degrades to a fault instead of
                        # a model livelock.
                        nxt.ad_retries += 1
                        if nxt.ad_retries > 4:
                            s._finish_walk_fault_into(widx, nxt)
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
                            nxt.ad_reread_g = nxt.ad_target == "g"
                    s._stage_walker(widx, nxt)
                else:
                    held_ad.append(ad_resp)  # Q29(a) held until claimable
            s._pending_ad_resps[:] = held_ad

            # ---- PTE read responses (§3.5 steps 3-4), id = walker slot ----
            while s._pending_pl2_resps:
                resp = s._pending_pl2_resps.pop(0)
                widx = resp.id & (s._cfg_num_walkers - 1)
                st = _claim_walk(widx)
                if st.active and st.wait_resp:
                    nxt = _copy_walk(st)
                    if resp.fault != 0:
                        # §3.8 step 4: a PTE read that faults at the PL2 leg
                        # is a walker fault (access fault on the table
                        # address itself) — reported with the access-fault
                        # code of the ORIGINAL access type (ruled Q25(a)):
                        # 1 fetch / 5 load / 7 store/AMO.  The same
                        # attribution applies on two-stage walks (§3.8
                        # step 1 amendment).
                        s._finish_walk_fault_into(widx, nxt, mem_fault=True)
                        continue
                    pte = resp.data & ((1 << 64) - 1)
                    is_dside = nxt.req is not None
                    if nxt.two_stage and nxt.resp_kind == "g":
                        # ---- nested G PTE response (§3.5) ----
                        kind, a, b = _gstage_parse_pte(
                            pte, nxt.g_level, nxt.g_gpa, _is_store(nxt)
                        )
                        if kind == _WALK_FAULT:
                            # G-stage fail (§3.8 step 1): fault_addr2 is the
                            # faulting-PTE GPA >> 2; the faulting G pointer
                            # is never cached (§3.8 step 2).  fault_inst
                            # (Q30(a) taxonomy) keys on the implicit-access
                            # direction: 0x3000 when the G fail was on an
                            # implicit VS-PTE fetch, 0 on the final-access
                            # G translation.
                            s._finish_walk_fault_into(
                                widx, nxt,
                                addr2=nxt.g_gpa >> 2,
                                inst=(
                                    _TINST_VS_PTE_FETCH
                                    if not nxt.g_for_leaf
                                    else 0
                                ),
                            )
                            continue
                        _asid, vmid, _vs, _hg = _walk_ctx(nxt)
                        if kind == _WALK_TABLE:
                            gprefix = nxt.g_gpa >> (12 + nxt.g_level * 9)
                            victim = _lru_victim(
                                s._state_mmutc, s._state_mmutc_recency,
                                s._cfg_mmutc_size, -1,
                            )
                            s._next_mmutc_fills.append((
                                victim,
                                _make_mmutc_entry(
                                    valid=True,
                                    stage=2,
                                    level=nxt.g_level,
                                    prefix=gprefix,
                                    next_ppn=a >> 12,
                                    asid=0,  # a G pointer is tagged by VMID
                                    vmid=vmid,
                                ),
                            ))
                            s._next_mmutc_touches.append(victim)
                            nxt.g_ptbase = a
                            nxt.g_level -= 1
                            nxt.timer = s._cfg_walk_level_latency
                            nxt.wait_resp = False
                            s._stage_walker(widx, nxt)
                            continue
                        # G leaf: "the stage-2 leaf gives the host PA" — and
                        # the G walk caches its own leaf in the L2 as a
                        # GPA->PA row (§3.5: "consults ... the L2 for the
                        # GPA->PA leaf"; the mitigation is "MMUTC and L2
                        # hits on both stages").
                        paddr, (perm, global_, size, pbmt, need_ad, user) = a, b
                        nxt.g_hpa = paddr
                        nxt.g_leaf_pte = pte
                        nxt.g_leaf_perm = perm
                        nxt.g_leaf_global = global_
                        nxt.g_leaf_size = size
                        nxt.g_leaf_pbmt = pbmt
                        nxt.g_leaf_user = user
                        nxt.g_leaf_a = bool(pte & _PTE_A)
                        nxt.g_leaf_d = bool(pte & _PTE_D)
                        # Q3-A: the AD requirement is the command UNION
                        # (the walker's request + every coalesced waiter).
                        nxt.g_leaf_need_ad = (
                            (not nxt.g_leaf_a)
                            or (_ad_need_store(nxt) and not nxt.g_leaf_d)
                        ) if nxt.g_for_leaf else False
                        nxt.g_leaf_level = nxt.g_level
                        gsi, gway, gevict = _l2_plan_fill(
                            nxt.g_gpa, size, 0, vmid=vmid, gstage=True
                        )
                        s._next_l2_fill.append(_make_l2_fill_row(
                            set=gsi,
                            way=gway,
                            base=s._l1_vtag(nxt.g_gpa, size),
                            size=size,
                            ppn=paddr >> s._cfg_page_offset_width,
                            perm=perm,
                            user=user,
                            pbmt=pbmt,
                            asid=0,
                            vmid=vmid,
                            a=nxt.g_leaf_a,
                            d=nxt.g_leaf_d,
                            kind=2,
                            global_=global_,
                        ))
                        s._next_l2_evict.extend(gevict)
                        s._next_l2_touches.append((gsi, gway))
                        nxt.wait_resp = False
                        nxt.in_g = False
                        if nxt.g_for_leaf:
                            _two_stage_update_ad(widx, nxt)
                        else:
                            if not (perm & ITLB_PERM_R):
                                # Q30(a): the implicit PTE fetch is a LOAD
                                # at the G stage; a G leaf with no R denies
                                # it -> walk fault, fault_addr2 = the
                                # fetch's GPA >> 2, fault_inst = 0x3000.
                                # The G sub-walk completed (§3.8 step 2 /
                                # Q27(a): its leaf fill above stands) —
                                # only the faulting translation fills
                                # nothing.
                                s._finish_walk_fault_into(
                                    widx, nxt,
                                    addr2=nxt.g_gpa >> 2,
                                    inst=_TINST_VS_PTE_FETCH,
                                )
                                s._stage_walker(widx, nxt)
                                continue
                            nxt.vs_pte_g_perm = perm
                            # the G translation of a guest-table read's GPA
                            # is done: issue the VS PTE read at the host PA.
                            nxt.vs_hpa = paddr
                            nxt.vs_hpa_ready = True
                            nxt.timer = 0
                        s._stage_walker(widx, nxt)
                        continue
                    if nxt.two_stage and nxt.resp_kind in ("ad_vs", "ad_g"):
                        # Svadu step-7 re-read of ONE two-stage leaf lands:
                        # re-parse that leaf and re-run its A/D step.
                        store_u = _ad_need_store(nxt)
                        if nxt.resp_kind == "ad_vs":
                            kind, a, b = _parse_leaf_with_req(nxt, pte)
                            if kind != _WALK_LEAF:
                                s._finish_walk_fault_into(widx, nxt)
                                continue
                            _paddr, (perm, glb, size, pbmt, need_ad, user) = a, b
                            nxt.leaf_pte = pte
                            nxt.leaf_paddr = _paddr
                            nxt.leaf_perm = perm
                            nxt.leaf_global = glb
                            nxt.leaf_size = size
                            nxt.leaf_pbmt = pbmt
                            nxt.leaf_user = user
                            nxt.leaf_a = bool(pte & _PTE_A)
                            nxt.leaf_d = bool(pte & _PTE_D)
                            nxt.leaf_need_ad = (not nxt.leaf_a) or (
                                store_u and not nxt.leaf_d
                            )
                        else:
                            kind, a, b = _gstage_parse_pte(
                                pte, nxt.g_leaf_level, nxt.g_gpa, _is_store(nxt)
                            )
                            if kind != _WALK_LEAF:
                                s._finish_walk_fault_into(
                                    widx, nxt, addr2=nxt.g_gpa >> 2
                                )
                                continue
                            _paddr, (perm, glb, size, pbmt, need_ad, user) = a, b
                            nxt.g_leaf_pte = pte
                            nxt.g_leaf_perm = perm
                            nxt.g_leaf_global = glb
                            nxt.g_leaf_size = size
                            nxt.g_leaf_pbmt = pbmt
                            nxt.g_leaf_user = user
                            nxt.g_leaf_a = bool(pte & _PTE_A)
                            nxt.g_leaf_d = bool(pte & _PTE_D)
                            nxt.g_leaf_need_ad = (not nxt.g_leaf_a) or (
                                store_u and not nxt.g_leaf_d
                            )
                        nxt.wait_resp = False
                        _two_stage_update_ad(widx, nxt)
                        s._stage_walker(widx, nxt)
                        continue
                    # Parse at the CURRENT level (leaf or table).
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
                        # Single-stage page fault by access type (12/13/15);
                        # two-stage VS-stage fail -> the guest family with
                        # fault_addr2 = 0 (§3.8 step 1).
                        s._finish_walk_fault_into(widx, nxt)
                        continue
                    if kind == _WALK_TABLE:
                        # §3.5 step 3: descend; the pointer read at THIS
                        # level fills the MMUTC (§3.4 step 3 / D5: both
                        # pointer levels cached).  A faulting pointer is
                        # never cached (§3.8 step 2) — success-only arm.
                        prefix = _walk_req_vaddr(nxt) >> (12 + nxt.level * 9)
                        asid, vmid, _vs, _hg = _walk_ctx(nxt)
                        victim = _lru_victim(
                            s._state_mmutc, s._state_mmutc_recency,
                            s._cfg_mmutc_size, -1,
                        )
                        s._next_mmutc_fills.append((
                            victim,
                            _make_mmutc_entry(
                                valid=True,
                                stage=1 if nxt.two_stage else 0,
                                level=nxt.level,
                                prefix=prefix,
                                next_ppn=a >> 12,
                                asid=asid,
                                vmid=vmid if nxt.two_stage else 0,
                            ),
                        ))
                        s._next_mmutc_touches.append(victim)
                        nxt.ptbase = a  # a GPA on the guest leg
                        nxt.level -= 1
                        nxt.timer = s._cfg_walk_level_latency
                        nxt.wait_resp = False
                        s._stage_walker(widx, nxt)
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
                    nxt.leaf_a = bool(pte & _PTE_A)
                    nxt.leaf_d = bool(pte & _PTE_D)
                    # Q3-A: the AD requirement is the command UNION (the
                    # walker's own request + every coalesced waiter) — a
                    # load-walk-filled entry must not release a store
                    # waiter when d=0.
                    nxt.leaf_need_ad = (not nxt.leaf_a) or (
                        _ad_need_store(nxt) and not nxt.leaf_d
                    )
                    if nxt.two_stage:
                        # The guest leaf gives a GPA; the stage-2 leaf gives
                        # the host PA (§3.5) — the A/D step and the combined
                        # fill run once both leaves are known.
                        nxt.wait_resp = False
                        _start_leaf_g(widx, nxt)
                        s._stage_walker(widx, nxt)
                        continue
                    # The release gate inside _finish_walk_into runs the
                    # §3.7 AD step (Svadu CAS where ADUE=1, page fault
                    # where ADUE=0) under the command union, then fills
                    # and fans out.
                    _finish_walk_into(widx, nxt)
                else:
                    held.append(resp)  # Q29(a) held until claimable
            s._pending_pl2_resps[:] = held

        def _copy_walk(st) -> _WalkState:
            return _WalkState(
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
                leaf_a=st.leaf_a,
                leaf_d=st.leaf_d,
                ad_retries=st.ad_retries,
                waiters=st.waiters,
                gen=st.gen,
                two_stage=st.two_stage,
                vs_bare=st.vs_bare,
                hgatp_bare=st.hgatp_bare,
                vsatp=st.vsatp,
                hgatp=st.hgatp,
                in_g=st.in_g,
                g_level=st.g_level,
                g_ptbase=st.g_ptbase,
                g_gpa=st.g_gpa,
                g_for_leaf=st.g_for_leaf,
                g_hpa=st.g_hpa,
                g_pte_paddr=st.g_pte_paddr,
                g_leaf_pte=st.g_leaf_pte,
                g_leaf_new_pte=st.g_leaf_new_pte,
                g_leaf_perm=st.g_leaf_perm,
                g_leaf_global=st.g_leaf_global,
                g_leaf_size=st.g_leaf_size,
                g_leaf_pbmt=st.g_leaf_pbmt,
                g_leaf_user=st.g_leaf_user,
                g_leaf_a=st.g_leaf_a,
                g_leaf_d=st.g_leaf_d,
                g_leaf_need_ad=st.g_leaf_need_ad,
                g_leaf_level=st.g_leaf_level,
                leaf_need_ad=st.leaf_need_ad,
                vs_hpa=st.vs_hpa,
                vs_hpa_ready=st.vs_hpa_ready,
                vs_pte_gpa=st.vs_pte_gpa,
                vs_pte_g_perm=st.vs_pte_g_perm,
                resp_kind=st.resp_kind,
                ad_targets=st.ad_targets,
                ad_target=st.ad_target,
                ad_reread_g=st.ad_reread_g,
                split_release=st.split_release,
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
                s._state_l2_a = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_d = [[False] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_kind = [[0] * s._cfg_l2_ways for _ in range(s._cfg_l2_sets)]
                s._state_l2_repl = [_zero] * s._cfg_l2_sets
                s._state_walkers = [_WalkState() for _ in range(s._cfg_num_walkers)]
                s._state_missq_d = _make_missq()
                s._state_d_resp_head = 0
                s._state_d_resp_tail = 0
                s._state_d_resp_count = 0
                s._state_d_resp = [None] * s._cfg_resp_queue_size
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
                s._pending_pl2_resps = _make_pl2_resps()
                s._pending_ad_resps = _make_ad_resps()
                s._state_walkers = [_WalkState() for _ in range(s._cfg_num_walkers)]
                s._state_missq_d = _make_missq()
                s._state_missq_d_head = 0
                s._state_missq_d_tail = 0
                s._state_missq_d_count = 0
                s._state_missq_i = _make_missq()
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
                s._next_walkers = _make_next_walkers()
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
                    ov = s._plan_l1_fill(
                        s._state_dtlb, s._cfg_dtlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                        vmid=entry.vmid, combined=entry.combined,
                        global_=entry.global_,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_dtlb[ovi] = _make_entry()
                    s._state_dtlb[victim] = entry
                for victim, entry in s._next_itlb_fill:
                    ov = s._plan_l1_fill(
                        s._state_itlb, s._cfg_itlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                        vmid=entry.vmid, combined=entry.combined,
                        global_=entry.global_,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_itlb[ovi] = _make_entry()
                    s._state_itlb[victim] = entry
                # Request-path L2-refill fills (§3.3 step 3) — same sweep.
                if s._next_dtlb_fill_req is not None:
                    victim, entry = s._next_dtlb_fill_req
                    ov = s._plan_l1_fill(
                        s._state_dtlb, s._cfg_dtlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                        vmid=entry.vmid, combined=entry.combined,
                        global_=entry.global_,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_dtlb[ovi] = _make_entry()
                    s._state_dtlb[victim] = entry
                if s._next_itlb_fill_req is not None:
                    victim, entry = s._next_itlb_fill_req
                    ov = s._plan_l1_fill(
                        s._state_itlb, s._cfg_itlb_size,
                        entry.vtag << s._cfg_page_offset_width, entry.size,
                        entry.asid,
                        vmid=entry.vmid, combined=entry.combined,
                        global_=entry.global_,
                    )
                    for ovi, _ove in ov["overlaps"]:
                        s._state_itlb[ovi] = _make_entry()
                    s._state_itlb[victim] = entry

                # Shared L2 fill (§3.3/§3.10/D18): overlap kills first, then
                # the fill, then the PLRU touch.
                for esi, eway in s._next_l2_evict:
                    s._state_l2_valid[esi][eway] = 0
                for f in s._next_l2_fill:
                    si, way = f.set, f.way
                    s._state_l2_valid[si][way] = 1
                    s._state_l2_base[si][way] = f.base
                    s._state_l2_size[si][way] = f.size
                    s._state_l2_ppn[si][way] = f.ppn
                    s._state_l2_perm[si][way] = f.perm
                    s._state_l2_a[si][way] = f.a
                    s._state_l2_d[si][way] = f.d
                    s._state_l2_user[si][way] = f.user
                    s._state_l2_pbmt[si][way] = f.pbmt
                    s._state_l2_asid[si][way] = f.asid
                    s._state_l2_vmid[si][way] = f.vmid
                    s._state_l2_global[si][way] = f.global_
                    s._state_l2_kind[si][way] = f.kind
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
                    _any_walk_in_scope = False
                    for w in s._state_walkers:
                        if w.active and _fence_walk_in_scope(
                            w, s._state_fence_form
                        ):
                            _any_walk_in_scope = True
                            break
                    if not _any_walk_in_scope:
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

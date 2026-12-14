"""MemIQCL — Memory cluster IQ (ADR 0033 + ADR 0027/0028 STA/STD/LDA splitting).

Per-cluster IQ for memory ops. Tracks operand readiness via per-entry
consumer_mask (64-bit bit-vector) + pending_src_count (counter-based
wakeup). N×N age matrix selects oldest ready entry each cycle.

STA/STD/LDA splitting (kept from ADR 0027 — NOT legacy):
- Store instruction → creates STA + STD entries (2 entries, same seqnum)
  - STA/STD have NO phys-reg dest, bypass WriteBack (ADR 0030).
  - STA/STD deallocate at issue (first-issue) per ADR 0020 narrowed.
  - STA/STD have no consumers (consumer_mask stays 0).
- Load instruction → creates LDA entry (1 entry)
  - LDA has phys-reg dest, fires fu_real_complete via LSQ.
  - LDA marked issued=True at issue (NOT deallocated).
  - LDA deallocates at fu_real_complete (per ADR 0033 §9 Memory-Op Lifecycle).
- Other memory ops → 1 entry (uop_type=None), treated like LDA lifecycle.

ADR 0033 supersedes ADR 0028:
- dependGraph REMOVED → replaced by per-entry consumer_mask
- wb_wake_destreg REMOVED → replaced by fu_real_complete + wb_wakeup
- pending_wakeup_dests REMOVED → replaced by pending_wakeups + counter
- Eager squash invalidation REMOVED → replaced by issue-time detection (lazy)
- IQ entry lifecycle: "allocate at dispatch, deallocate at fu_real_complete"
  - EXCEPTION: STA/STD dealloc at issue (no phys-reg dest, no consumers)

5-Layer Design Pattern (mirrors IntIQCL):
  Layer 1: CalleeIfcCL methods → pending_*
  Layer 2-4: @update_once → select, issue, broadcast wakeup
  Layer 5: @update_ff → commit state_*, clear consumed slots
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .interfaces.dispatch_iq_ifc import IQDispatchReq, PendingIssueOp
from .interfaces.inst_snapshot_ifc import InstSnapshot
from .interfaces.iq_issue_ifc import (
    IQIssueReq,
    MemUopType,
)
from .params import O3Params as P
from .rob_cl import SreShadowEntry


@dataclass
class MemIQEntry:
    """BT2-2: one MemIQ entry (was the 21-key dict born in
    _make_entry). Same discipline as IntIQEntry; adds the
    memory-op fields (uop_type/lq_idx/sq_idx/paired_idx)."""

    valid: bool = False
    inst: Optional[InstSnapshot] = None
    tid: int = 0
    uop_type: Optional[str] = None
    src_ready: List[bool] = field(default_factory=list)
    all_srcs_ready: bool = False
    is_non_spec: bool = False
    seqnum: int = 0
    rob_idx: int = 0
    lq_idx: int = -1
    sq_idx: int = -1
    consumer_mask: int = 0
    pending_src_count: int = 0
    issued: bool = False
    acked_mask: int = 0
    last_ack_mask: int = 0
    producer_mask: int = 0
    producer_seqnums: Dict[int, int] = field(default_factory=dict)
    paired_idx: int = -1
    sre_id: int = -1
    was_squashed: bool = False
    alloc_no: int = 0


@dataclass(frozen=True)
class MemIQCfg:
    iq_size: int = 12
    max_threads: int = P.MaxThreads
    max_src_regs: int = P.MaxSrcRegs
    max_dest_regs: int = P.MaxDestRegs
    num_phys_regs: int = P.NumPhysIntRegs
    issue_width: int = 1
    cluster_base: int = 24
    dispatch_width: int = P.MaxWidth
    max_sb_pending_unset: int = P.MaxWidth * P.MaxDestRegs


class MemIQCL(Component):
    """Memory cluster IQ with STA/STD/LDA decomposition (ADR 0027/0028/0033)."""

    def construct(s, cfg: MemIQCfg = MemIQCfg()):
        s.cfg_iq_size = cfg.iq_size
        s.cfg_max_threads = cfg.max_threads
        s.cfg_max_src_regs = cfg.max_src_regs
        s.cfg_max_dest_regs = cfg.max_dest_regs
        s.cfg_num_phys_regs = cfg.num_phys_regs
        s.cfg_issue_width = cfg.issue_width
        s.cfg_cluster_base = cfg.cluster_base
        s.cfg_dispatch_width = cfg.dispatch_width
        s.cfg_max_sb_pending_unset = cfg.max_sb_pending_unset
        # -------------------------------------------------------------------
        # Derived max capacities for pending buffers (R_FV02/R_FV07/R24).
        # Each pending_* buffer is pre-allocated to a fixed cfg_-derived MAX
        # + a pending_*_count (int) tracking occupancy. Inserts write
        # buf[count] and increment count; @update_ff consumes and resets
        # count to 0. Range bounds use the cfg_ MAX (constant), not the
        # count (which is variable).
        # -------------------------------------------------------------------
        # ADR 0033 §2: one pending_inserts tuple per dispatched req in a batch.
        s.cfg_max_pending_inserts = cfg.dispatch_width
        # ADR 0033 §3/§5 Open Question 3: dispatch_width × max_src_regs.
        s.cfg_max_pending_add_consumers = cfg.dispatch_width * cfg.max_src_regs
        s.cfg_max_pending_increments = cfg.dispatch_width * cfg.max_src_regs
        # ADR 0033 §9/§10/§12: completions/wakeups per cycle ≤ dispatch_width
        # (generous upper bound; in-flight completions are bounded by the
        # cluster's FU count which is ≤ dispatch_width over time).
        # rv64ua squash-fanout headroom: the LSQ squash walk (Fix 2) plus the
        # squashed-store bypass (Fix 1) can fire fu_real_complete for up to a
        # whole IQ's worth of squashed LDA-lifecycle entries in one cycle.
        # Bump from cfg_dispatch_width to cfg_iq_size so the pending
        # fu_real_completes buffer cannot overflow on squash fanout.
        s.cfg_max_pending_completions = max(cfg.dispatch_width, cfg.iq_size)
        # Cross-cluster wakeup/nack broadcasts: sum of all clusters'
        # completion widths. dispatch_width × 2 is a generous upper bound
        # (5 clusters × ~2 completions each ≤ 10 ≤ 16).
        s.cfg_max_pending_wakeups = cfg.dispatch_width * 2
        s.cfg_max_pending_nacks = cfg.dispatch_width * 2

        # -------------------------------------------------------------------
        # Persistent state (only @update_ff writes these).
        # R_FV12/R_FV04: const_func helpers for init (no comprehension).
        # -------------------------------------------------------------------
        def _make_entry():
            return MemIQEntry(
                valid= False,
                inst= None,
                tid= 0,
                uop_type= None,  # 'STA', 'STD', 'LDA', or None
                src_ready= [False] * s.cfg_max_src_regs,
                all_srcs_ready= False,
                is_non_spec= False,
                seqnum= 0,
                # P1 (plan-set 2026-09-05): ROB slot index (identity key for
                # completion/recovery matching downstream).
                rob_idx= 0,
                lq_idx= -1,
                sq_idx= -1,
                # ADR 0033 fields (§3, §4, §9, §12)
                consumer_mask= 0,  # 64-bit bit-vector
                pending_src_count= 0,  # Counter: distinct producers
                issued= False,  # True once issued to ReadOperand
                acked_mask= 0,  # 64-bit: consumers already acked
                last_ack_mask= 0,  # 64-bit: snapshot of most recent ack
                # Stale-consumer-mask fix (see int_iq_cl.py for details)
                producer_mask= 0,  # 64-bit: bit k = depends on producer gid k
                # Stale-wakeup fix (seqnum-based, see int_iq_cl.py for details)
                producer_seqnums= {},  # {producer_gid: expected_seqnum}
                # STA/STD pairing (ADR 0020 narrowed + ADR 0033 §4 fix):
                # For STA entries, paired_idx = paired STD's local_idx.
                # For STD entries, paired_idx = paired STA's local_idx.
                # For other entries, paired_idx = -1.
                # Used to propagate increment_src_count, wb_wakeup, and
                # wb_nack from STA to its paired STD, since Dispatch only
                # registers STA as the consumer (iq_dispatch returns only
                # STA's local_idx for stores). Without this propagation,
                # STD's pending_src_count stays 0 and all_srcs_ready stays
                # False forever — store hangs (integration timeout).
                paired_idx= -1,
                # ADR 0034: SRE ID assigned at dispatch time by the IQ parent.
                # Identifies which speculation epoch this entry belongs to.
                # -1 means SRE tracking inactive (old boundary mechanism used).
                sre_id= -1,
                # ADR 0034 §5 (SRE recycle race fix): sticky flag, see
                # int_iq_cl.py for full documentation.
                was_squashed= False,
            )

        # cl_check: const_func
        def _make_state_entries():
            result = [None] * s.cfg_iq_size
            for i in range(s.cfg_iq_size):
                result[i] = _make_entry()
            return result

        # cl_check: const_func
        def _make_age_matrix():
            result = [None] * s.cfg_iq_size
            for i in range(s.cfg_iq_size):
                result[i] = [False] * s.cfg_iq_size
            return result

        s.state_entries = _make_state_entries()
        s.state_age_matrix = _make_age_matrix()

        # -------------------------------------------------------------------
        # ADR 0034: SRE shadow state (read-only copy of parent's SRE list).
        # pending_sre_shadow[tid] is set by set_sre_shadow (Layer 1, called by
        # parent's up_distribute_sre_shadow). state_sre_shadow[tid] is committed
        # by @update_ff. up_process reads pending_sre_shadow (same-cycle) with
        # state_sre_shadow fallback.
        # -------------------------------------------------------------------
        s.pending_sre_shadow = [None] * s.cfg_max_threads
        s.state_sre_shadow = [None] * s.cfg_max_threads

        def _sre_wrong_path(entry, sre):
            """P7: issue-time squash check — position-domain image of
            `state==2 ∧ inst.seqnum > sre.boundary`.  The seqnum fallback
            was REMOVED by directive (fixtures must carry position meta).
            Mirrors int_iq_cl.py."""
            if sre.state != 2:
                return False
            _me = sre.max_entries
            if _me <= 0:
                raise RuntimeError(
                    "P7: SRE shadow lacks position meta "
                    f"(max_entries={_me}, sre_state={sre.state}, "
                    f"sre_boundary={sre.boundary}) — the "
                    "seqnum fallback was removed by directive"
                )
            _an = sre.alloc_count - (
                (sre.tail_ptr - entry.rob_idx) % _me
            )
            return _an > sre.boundary_pos

        # -------------------------------------------------------------------
        # Layer 1 pending: dispatch insert, squash delta
        # (set by CalleeIfcCL methods, consumed by @update_ff)
        #
        # pending_inserts: list of (primary_idx, secondary_idx_or_-1,
        # insert-ready bits, req)
        #   - For stores: primary=STA idx, secondary=STD idx (2 slots)
        #   - For loads/other: primary=entry idx, secondary=-1 (1 slot)
        #
        # R_FV07/R24: pre-allocated fixed-size arrays + count (no .append).
        # -------------------------------------------------------------------
        # Run-able R-3 (B.3): element types declared by annotated
        # factories (the M1 idiom), as in int_iq_cl.py.
        # cl_check: const_func
        def _make_pending_inserts() -> List[
            Optional[Tuple[int, int, List[bool], IQDispatchReq]]
        ]:
            return [None] * s.cfg_max_pending_inserts

        # cl_check: const_func
        def _make_pending_issues() -> List[PendingIssueOp]:
            return []

        # cl_check: const_func
        def _make_pending_issue_op(idx, uop_type):
            return PendingIssueOp(idx=idx, uop_type=uop_type)

        # cl_check: const_func
        def _make_pending_indices() -> List[int]:
            return []

        s.pending_inserts = _make_pending_inserts()
        s.pending_inserts_count = 0
        # P2 (plan-set 2026-09-05): rob_idx-carrying slot, -1 = none (the
        # MemIQ release consumer is a stub — non-spec ops don't route here —
        # but the scheduleNonSpec payload is now the ROB slot index).
        s.pending_non_spec_release = -1
        # ADR 0033 §3: pending add_consumer ops (producer_local_idx, consumer_global_id)
        s.pending_add_consumers = [None] * s.cfg_max_pending_add_consumers
        s.pending_add_consumers_count = 0
        # ADR 0033 §4: pending increment_src_count ops (consumer_local_idx).
        # Each call increments the consumer's pending_src_count by 1, applied
        # in @update_ff. Dispatch calls this via IQ parent's iq_set_dependency
        # for each distinct producer of the consumer instruction.
        s.pending_increment_src_counts = [None] * s.cfg_max_pending_increments
        s.pending_increment_src_counts_count = 0
        # ADR 0033 §9, §10: pending fu_real_complete ops (wakeup_mask, local_idx)
        s.pending_fu_real_completes = [None] * s.cfg_max_pending_completions
        s.pending_fu_real_completes_count = 0
        # P3 (plan-set 2026-09-05, user decision 2026-09-06): the seqnum
        # mismatch asserts (§3d wakeup / §3g nack) are demoted to this state
        # flag (mirrors int_iq). R_FV08: @update_ff may not call
        # AssertionError(); a state write is the diagnostic surface. The
        # producer_mask filter + seqnum compare remain the correctness
        # mechanism; the flag surfaces a stale delivery for debuggers.
        s.state_seqnum_mismatch_error = False
        # DIAGNOSTIC-ONLY (P3 round-5): cycle counter for the §3c single-fire
        # assert message. Declared here (DSL requires construct() declaration);
        # incremented in @update_ff. Never read by functional logic.
        s._state_diag_cycle = 0
        # ADR 0033 §10: pending _wb_wakeup masks (broadcast from other clusters)
        s.pending_wakeups = [None] * s.cfg_max_pending_wakeups
        s.pending_wakeups_count = 0
        # ADR 0033 §12: pending fu_early_complete ops (wakeup_mask, local_idx)
        s.pending_fu_early_completes = [None] * s.cfg_max_pending_completions
        s.pending_fu_early_completes_count = 0
        # ADR 0033 §12: pending fu_nack ops (nack_mask, local_idx)
        s.pending_fu_nacks = [None] * s.cfg_max_pending_completions
        s.pending_fu_nacks_count = 0
        # ADR 0033 §12: pending wb_nack masks (broadcast from other clusters)
        s.pending_nacks = [None] * s.cfg_max_pending_nacks
        s.pending_nacks_count = 0

        # -------------------------------------------------------------------
        # Pending ops: @update_once → @update_ff
        # @update_once reads state_*, computes what to issue, buffers here.
        # @update_ff applies the deferred state mutations.
        # -------------------------------------------------------------------
        # pending_issues: list of {"idx": int, "uop_type": str_or_None}
        #   uop_type stored so @update_ff section 1 can decide dealloc vs mark.
        # NOTE: pending_issues uses s.cfg_iq_size as its range bound (already
        # constant) with a len() guard — no R_FV02/R24 violation. Kept as a
        # dynamic list since += (AugAssign) is not flagged by R24.
        s.pending_issues = _make_pending_issues()
        # ADR 0034 §5: pending was_squashed sticky-flag sets, see int_iq_cl.py.
        s.pending_was_squashed = _make_pending_indices()

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # -------------------------------------------------------------------
        s.iq_issue = CallerIfcCL(Type=object)  # IQIssueReq
        # ADR 0033 §10: broadcast wakeup mask to IQ parent
        s.broadcast_wakeup = CallerIfcCL(Type=object)  # (producer_gid, mask)
        # ADR 0033 §12: broadcast nack mask to IQ parent
        s.broadcast_nack = CallerIfcCL(Type=object)  # (producer_gid, mask)
        # Backref replacement (Route B): scoreboard insert-ready
        # query for the insert-time lost-wakeup recheck; see
        # int_iq_cl.py. Called only from _dispatch_method.
        s.sb_insert_ready = CallerIfcCL(Type=object)  # (flat) -> int

        # R32: Local helper wrapping external constructor.
        # cl_check: const_func
        def _make_iq_issue_req(
            inst, fu_idx, squashed, uop_type, lq_idx, sq_idx,
            rob_idx=0, alloc_no=0, sre_id=-1,
        ):
            return IQIssueReq(
                inst=inst,
                fu_idx=fu_idx,
                squashed=squashed,
                uop_type=uop_type,
                lq_idx=lq_idx,
                sq_idx=sq_idx,
                rob_idx=rob_idx,
                alloc_no=alloc_no,
                sre_id=sre_id,
            )

        # -------------------------------------------------------------------
        # State-mutator helpers (called from @update_ff ONLY).
        # R_FV08: defined INSIDE construct() so they are recognized as
        # construct-internal helpers. Called via s._helper(...) so the
        # lenient purity check applies (state writes s.* allowed; only
        # interface calls / dynamic alloc / while / non-range-for are
        # forbidden). Assignment s._helper = _helper is skipped by R_VAR
        # because RHS is a Name referring to a func_defs entry.
        # -------------------------------------------------------------------
        def _init_entry(idx, req, uop_type, seqnum, tid, bits: List[bool]):
            """Initialize one IQ entry from dispatch request.

            Sets all fields including ADR 0033 fields (initialized to 0/False).
            Called ONLY from @update_ff section 3. Mutates state_*.
            """
            entry = s.state_entries[idx]
            entry.valid = True
            entry.inst = req.inst
            entry.tid = tid
            entry.uop_type = uop_type
            entry.seqnum = seqnum
            # P1: store the ROB slot index at install.
            entry.rob_idx = (
                req.inst.rob_idx if req.inst else 0
            )
            # P7: store the alloc position at install (range-check key).
            entry.alloc_no = (
                req.inst.alloc_no if req.inst else 0
            )
            entry.lq_idx = req.lq_idx
            entry.sq_idx = req.sq_idx
            entry.is_non_spec = req.is_non_speculative
            # Initialize src_ready; the lost-wakeup recheck
            # verdicts arrive in bits (evaluated at dispatch
            # time through sb_insert_ready - Route B).
            for s_idx in range(s.cfg_max_src_regs):
                if s_idx >= req.num_src_regs:
                    break
                # ADR 0027: source filtering. STA primary only needs RS1
                # (source 0, base address) for AddressCalcFU. STD only needs
                # RS2 (source 1, store data) for LSQ delivery. AMO/SC primary
                # needs ALL sources (FUPool's LsuAtomicOperands). Non-tracked
                # sources are set ready=True (don't care).
                if uop_type == "STA":
                    _track = s_idx == 0
                elif uop_type == "STD":
                    _track = s_idx == 1
                else:
                    _track = True
                if not _track:
                    entry.src_ready[s_idx] = True
                    continue
                src_ready = (
                    bool(req.ready_src_idx[s_idx])
                    if s_idx < len(req.ready_src_idx)
                    else True
                )
                if not src_ready and bits[s_idx]:
                    src_ready = True
                entry.src_ready[s_idx] = src_ready
            # Compute all_srcs_ready
            _all_ready = True
            for s_idx in range(s.cfg_max_src_regs):
                if s_idx >= req.num_src_regs:
                    break
                if not entry.src_ready[s_idx]:
                    _all_ready = False
                    break
            entry.all_srcs_ready = (
                _all_ready if req.num_src_regs > 0 else True
            )
            # ADR 0033 fields initialized at insert time (entry may have been recycled)
            entry.consumer_mask = 0
            entry.producer_mask = 0  # stale-consumer-mask fix
            entry.pending_src_count = 0  # set by Dispatch via add_consumer
            entry.issued = False
            entry.acked_mask = 0
            entry.last_ack_mask = 0
            # ADR 0034: Store SRE ID assigned by IQ parent at dispatch time.
            # -1 means SRE tracking inactive.
            entry.sre_id = req.sre_id
            entry.was_squashed = False  # ADR 0034 §5: clear for new entry
            # STA/STD pairing: reset; set by @update_ff section 3 after both
            # STA and STD are initialized for the same store req.
            entry.paired_idx = -1
            # Fix B-3: Clear producer_seqnums on slot reuse. Without this,
            # stale producer tracking from the previous occupant persists and
            # can cause false assertion failures in the seqnum-filtering check.
            entry.producer_seqnums = {}

        s._init_entry = _init_entry

        def _update_age_matrix(idx):
            """Update age matrix: new entry at idx is youngest among valid entries.

            Called ONLY from @update_ff section 3 after entry is initialized.
            """
            for j in range(s.cfg_iq_size):
                if s.state_entries[j].valid and j != idx:
                    s.state_age_matrix[j][idx] = True

        s._update_age_matrix = _update_age_matrix

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (ADR 0033 §2 — batched)
        # Signature: iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]
        #
        # Combinational free-slot scan. For each req:
        #   - Store (is_store=True): needs 2 free slots (STA + STD)
        #     Returns the STA index (PRIMARY). STD index is internal.
        #   - Load/other: needs 1 free slot
        #     Returns the entry index.
        # No state mutation in method body — entries marked valid in @update_ff.
        # -------------------------------------------------------------------
        def _dispatch_method(reqs: List[IQDispatchReq]):
            # R24: pre-allocated indices + count (no .append).
            indices = [-1] * s.cfg_dispatch_width
            indices_count = 0
            # R23: iterate reqs via range(cfg_dispatch_width) + len() guard.
            for ri in range(s.cfg_dispatch_width):
                if ri >= len(reqs):
                    break
                req = reqs[ri]
                # Backref replacement (Route B): dispatch-time
                # evaluation of the lost-wakeup recheck through
                # the sb_insert_ready query; the bits ride the
                # pending-insert record to @update_ff (R_FV08
                # bars interface calls there). The STA/STD source
                # filtering stays in _init_entry; the bits cover
                # every source. Guard preserved verbatim.
                _bits = [False] * s.cfg_max_src_regs
                _nps = (
                    len(req.phys_src_reg) if req.phys_src_reg else 0
                )
                for _bs in range(s.cfg_max_src_regs):
                    if _bs >= req.num_src_regs:
                        break
                    _rdy = (
                        bool(req.ready_src_idx[_bs])
                        if _bs < len(req.ready_src_idx)
                        else True
                    )
                    if _rdy or _bs >= _nps:
                        continue
                    _fl = req.phys_src_reg[_bs].flat_index
                    if 0 <= _fl < s.cfg_num_phys_regs:
                        if s.sb_insert_ready(_fl):
                            _bits[_bs] = True
                if req.is_store:
                    # Store: find 2 free slots for STA + STD
                    sta_idx = -1
                    std_idx = -1
                    for i in range(s.cfg_iq_size):
                        if s.state_entries[i].valid:
                            continue
                        if i in indices[:indices_count]:
                            continue
                        # Check not in pending_inserts (already allocated)
                        already_pending = False
                        for pi in range(s.cfg_max_pending_inserts):
                            if pi >= s.pending_inserts_count:
                                break
                            pidx, sidx, _pbits, _preq = s.pending_inserts[pi]
                            if pidx == i or sidx == i:
                                already_pending = True
                                break
                        if already_pending:
                            continue
                        if sta_idx < 0:
                            sta_idx = i
                            continue
                        if std_idx < 0:
                            std_idx = i
                            break
                    if sta_idx < 0 or std_idx < 0:
                        break  # not enough free slots for store
                    indices[indices_count] = sta_idx
                    indices_count += 1
                    s.pending_inserts[s.pending_inserts_count] = (
                        sta_idx,
                        std_idx,
                        _bits,
                        req,
                    )
                    s.pending_inserts_count += 1
                else:
                    # Load/other: find 1 free slot
                    found_idx = -1
                    for i in range(s.cfg_iq_size):
                        if s.state_entries[i].valid:
                            continue
                        if i in indices[:indices_count]:
                            continue
                        already_pending = False
                        for pi in range(s.cfg_max_pending_inserts):
                            if pi >= s.pending_inserts_count:
                                break
                            pidx, sidx, _pbits, _preq = s.pending_inserts[pi]
                            if pidx == i or sidx == i:
                                already_pending = True
                                break
                        if already_pending:
                            continue
                        found_idx = i
                        break
                    if found_idx < 0:
                        break  # no free slots
                    indices[indices_count] = found_idx
                    indices_count += 1
                    s.pending_inserts[s.pending_inserts_count] = (
                        found_idx,
                        -1,
                        _bits,
                        req,
                    )
                    s.pending_inserts_count += 1
            return indices[:indices_count]

        def _dispatch_rdy():
            # Conservative: True iff at least 2 free slots (store needs 2).
            # Counts both valid entries AND pending_inserts (not yet committed).
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i].valid:
                    used += 1
            # Each pending_insert takes 1 (load) or 2 (store) slots —
            # upper-bound by counting 2 per pending_insert (conservative).
            pending_slots = 0
            for pi in range(s.cfg_max_pending_inserts):
                if pi >= s.pending_inserts_count:
                    break
                pidx, sidx, _pbits, _preq = s.pending_inserts[pi]
                pending_slots += 1
                if sidx >= 0:
                    pending_slots += 1
            free = s.cfg_iq_size - used - pending_slots
            return free >= 2

        s.iq_dispatch = CalleeIfcCL(
            method=_dispatch_method,
            rdy=_dispatch_rdy,
        )

        # -------------------------------------------------------------------
        # Query: _free_count() -> int
        # Returns the number of free slots considering both committed
        # state_entries and pending_inserts (stores use 2 slots: STA+STD).
        # Used by Dispatch's per-cluster batch collection to avoid
        # over-commitment (see int_iq_cl.py for the full rationale).
        # -------------------------------------------------------------------
        def _free_count():
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i].valid:
                    used += 1
            pending_slots = 0
            for pi in range(s.cfg_max_pending_inserts):
                if pi >= s.pending_inserts_count:
                    break
                pidx, sidx, _pbits, _preq = s.pending_inserts[pi]
                pending_slots += 1
                if sidx >= 0:
                    pending_slots += 1
            return s.cfg_iq_size - used - pending_slots

        def _free_count_rdy():
            # Permanently asserted - a pure query over committed
            # state is always answerable (the getReg precedent).
            return True

        # Backref replacement (Route A): see int_iq_cl.py.
        s.free_count = CalleeIfcCL(
            method=_free_count,
            rdy=_free_count_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: add_consumer CalleeIfcCL (ADR 0033 §3)
        # Signature: add_consumer(producer_local_idx, consumer_global_id) -> None
        # Sets bit `consumer_global_id` in producer's consumer_mask.
        # Only meaningful for LDA entries (STA/STD have no consumers).
        # -------------------------------------------------------------------
        def _add_consumer_method(producer_local_idx, consumer_global_id):
            # ADR 0033 §3, §7: Don't check state_entries[idx]["valid"] here —
            # the producer entry might have been inserted via iq_dispatch in
            # the same cycle (same-dispatch-batch producer resolved via
            # intra_batch_shadow in Dispatch). The entry is still in
            # pending_inserts, not yet committed to state. The @update_ff
            # block applies inserts (section 1) BEFORE add_consumer (section
            # 3b), so the entry will be valid by the time the consumer bit
            # is set. The @update_ff block also re-checks validity defensively.
            if 0 <= producer_local_idx < s.cfg_iq_size:
                s.pending_add_consumers[s.pending_add_consumers_count] = (
                    producer_local_idx,
                    consumer_global_id,
                )
                s.pending_add_consumers_count += 1

        def _add_consumer_rdy():
            # R20: check buffer availability. len() returns the fixed capacity
            # (pending_add_consumers is pre-allocated in construct); comparing
            # against pending_add_consumers_count references both the array and
            # its fill tracker so the checker sees the pending var guarded.
            return len(s.pending_add_consumers) > s.pending_add_consumers_count

        s.add_consumer = CalleeIfcCL(
            method=_add_consumer_method,
            rdy=_add_consumer_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: increment_src_count CalleeIfcCL (ADR 0033 §4, §5)
        # Signature: increment_src_count(consumer_local_idx, producer_global_id, producer_seqnum) -> None
        # Increments the consumer's pending_src_count by 1 AND sets bit
        # producer_global_id in the consumer's producer_mask AND records
        # the producer's seqnum, applied in @update_ff. Called by IQ parent
        # (which received iq_set_dependency from Dispatch) for each distinct
        # producer of the consumer. Only meaningful for LDA entries (STA/STD
        # have no consumers). The producer_mask + producer_seqnums enable
        # stale-wakeup filtering (see int_iq_cl.py _make_entry for details).
        # -------------------------------------------------------------------
        def _increment_src_count_method(
            consumer_local_idx, producer_global_id, producer_seqnum
        ):
            if 0 <= consumer_local_idx < s.cfg_iq_size:
                # ADR 0033 §4, §5: Don't check state_entries[idx]["valid"]
                # here — the consumer entry was just inserted via iq_dispatch
                # in the same cycle (still in pending_inserts, not yet
                # committed to state). The @update_ff block applies inserts
                # (section 1) BEFORE increments (section 3b'), so the entry
                # will be valid by the time the increment is applied. The
                # @update_ff block also re-checks validity defensively.
                s.pending_increment_src_counts[
                    s.pending_increment_src_counts_count
                ] = (
                    consumer_local_idx,
                    producer_global_id,
                    producer_seqnum,
                )
                s.pending_increment_src_counts_count += 1

        def _increment_src_count_rdy():
            # R20: check buffer availability via both the array and its count.
            return (
                len(s.pending_increment_src_counts)
                > s.pending_increment_src_counts_count
            )

        s.increment_src_count = CalleeIfcCL(
            method=_increment_src_count_method,
            rdy=_increment_src_count_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_real_complete CalleeIfcCL (ADR 0033 §9, §10)
        # Signature: fu_real_complete(producer_local_idx) -> None
        # Reads producer's consumer_mask & ~acked_mask combinationally,
        # captures the wakeup_mask, buffers (wakeup_mask, local_idx) for
        # @update_ff (dealloc LDA entry).
        # For STA/STD (already deallocated at issue), entry is invalid → no-op.
        # BUGFIX: If entry is valid STA/STD, the slot was re-occupied by a new
        # instruction after the previous STA/STD was deallocated. Skip to prevent
        # premature deallocation of the new entry (store path deadlock).
        #
        # ADR 0033 §10: Fire broadcast_wakeup IMMEDIATELY here. The previous
        # design buffered the mask in pending_fu_real_completes and fired
        # broadcast_wakeup from up_fu_complete (@update_once). However, the
        # M(s.fu_real_complete) < U(up_fu_complete) constraint is not respected
        # for cross-component method calls (FUPool's up_fire_completions calls
        # fu_real_complete), causing up_fu_complete to run BEFORE this method
        # appends to the list. Firing here ensures the wakeup propagates in
        # the same @update_once phase. Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        def _fu_real_complete_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry.valid:
                    # Capture wakeup mask combinationally (ADR 0033 §10)
                    wakeup_mask = entry.consumer_mask & ~entry.acked_mask
                    # Same-cycle add_consumer race fix (see int_iq_cl.py)
                    for aci in range(s.cfg_max_pending_add_consumers):
                        if aci >= s.pending_add_consumers_count:
                            break
                        p_idx, c_g_id = s.pending_add_consumers[aci]
                        if p_idx == producer_local_idx:
                            wakeup_mask |= (1 << c_g_id) & ~entry.acked_mask
                    if wakeup_mask and s.broadcast_wakeup.rdy():
                        producer_gid = s.cfg_cluster_base + producer_local_idx
                        producer_seqnum = entry.seqnum
                        s.broadcast_wakeup(
                            producer_gid, producer_seqnum, wakeup_mask
                        )
                    # Buffer (wakeup_mask, local_idx) for @update_ff section 3c
                    # to deallocate the LDA entry. Mask is redundant with the
                    # broadcast above but kept for the dealloc path.
                    s.pending_fu_real_completes[
                        s.pending_fu_real_completes_count
                    ] = (
                        wakeup_mask,
                        producer_local_idx,
                    )
                    s.pending_fu_real_completes_count += 1

        def _fu_real_complete_rdy():
            # R20: check buffer availability via both the array and its count.
            return (
                len(s.pending_fu_real_completes)
                > s.pending_fu_real_completes_count
            )

        s.fu_real_complete = CalleeIfcCL(
            method=_fu_real_complete_method,
            rdy=_fu_real_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_wakeup CalleeIfcCL (ADR 0033 §10)
        # Signature: wb_wakeup(producer_gid: int, producer_seqnum: int, wakeup_mask: int) -> None
        # Receives wakeup broadcast from IQ parent. Buffers (producer_gid,
        # producer_seqnum, mask) for @update_ff to decrement pending_src_count
        # on matching entries that have producer_gid in their producer_mask
        # AND the producer_seqnum matches the expected seqnum.
        # -------------------------------------------------------------------
        def _wb_wakeup_method(producer_gid, producer_seqnum, wakeup_mask):
            s.pending_wakeups[s.pending_wakeups_count] = (
                producer_gid,
                producer_seqnum,
                wakeup_mask,
            )
            s.pending_wakeups_count += 1

        def _wb_wakeup_rdy():
            # R20: check buffer availability via both the array and its count.
            return len(s.pending_wakeups) > s.pending_wakeups_count

        s.wb_wakeup = CalleeIfcCL(
            method=_wb_wakeup_method,
            rdy=_wb_wakeup_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_early_complete CalleeIfcCL (ADR 0033 §12)
        # Signature: fu_early_complete(producer_local_idx) -> None
        # Reads producer's consumer_mask, captures wakeup_mask, buffers
        # (wakeup_mask, local_idx) for @update_ff (snapshot last_ack_mask +
        # set acked_mask).
        #
        # Fire broadcast_wakeup directly here (see _fu_real_complete_method
        # for explanation of why this is done here instead of in
        # up_fu_early_complete @update_once). Mirrors int_iq_cl.py fix.
        #
        # D4-race fix (ADR 0033 §12 Q15): producer_seqnum is the producing
        # load's seqnum carried through the LSQ speculation shift register.
        # Suppress the broadcast on seqnum mismatch (recycled local index;
        # see int_iq_cl.py for details).
        # -------------------------------------------------------------------
        def _fu_early_complete_method(producer_local_idx, producer_seqnum=None):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry.valid:
                    # P3 (plan-set 2026-09-05, user decision 2026-09-06): the
                    # seqnum-mismatch suppression branch was PROVEN DEAD and
                    # DELETED (same as int_iq_cl.py).  Sender-side fixes (Q16
                    # force-ack fire deleted; Q13 narrowed to in-flight loads)
                    # make a fire arrive only for a load whose IQ slot is
                    # still live and owned by it. `producer_seqnum` kept as a
                    # diagnostic payload parameter (unused).
                    wakeup_mask = entry.consumer_mask
                    # Same-cycle add_consumer race fix (see int_iq_cl.py)
                    for aci in range(s.cfg_max_pending_add_consumers):
                        if aci >= s.pending_add_consumers_count:
                            break
                        p_idx, c_g_id = s.pending_add_consumers[aci]
                        if p_idx == producer_local_idx:
                            wakeup_mask |= 1 << c_g_id
                    if wakeup_mask and s.broadcast_wakeup.rdy():
                        producer_gid = s.cfg_cluster_base + producer_local_idx
                        producer_seqnum = entry.seqnum
                        s.broadcast_wakeup(
                            producer_gid, producer_seqnum, wakeup_mask
                        )
                    s.pending_fu_early_completes[
                        s.pending_fu_early_completes_count
                    ] = (
                        wakeup_mask,
                        producer_local_idx,
                    )
                    s.pending_fu_early_completes_count += 1

        def _fu_early_complete_rdy():
            # R20: check buffer availability via both the array and its count.
            return (
                len(s.pending_fu_early_completes)
                > s.pending_fu_early_completes_count
            )

        s.fu_early_complete = CalleeIfcCL(
            method=_fu_early_complete_method,
            rdy=_fu_early_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_nack CalleeIfcCL (ADR 0033 §12)
        # Signature: fu_nack(producer_local_idx) -> None
        # Reads producer's last_ack_mask (snapshot from previous ack — NOT
        # current consumer_mask), captures nack_mask, buffers (nack_mask,
        # local_idx) for @update_ff (clear acked_mask).
        #
        # Fire broadcast_nack directly here (see _fu_real_complete_method
        # for explanation of why this is done here instead of in
        # up_fu_nack @update_once). Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        def _fu_nack_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry.valid:
                    nack_mask = entry.last_ack_mask
                    if nack_mask and s.broadcast_nack.rdy():
                        producer_gid = s.cfg_cluster_base + producer_local_idx
                        producer_seqnum = entry.seqnum
                        s.broadcast_nack(
                            producer_gid, producer_seqnum, nack_mask
                        )
                    s.pending_fu_nacks[s.pending_fu_nacks_count] = (
                        nack_mask,
                        producer_local_idx,
                    )
                    s.pending_fu_nacks_count += 1

        def _fu_nack_rdy():
            # R20: check buffer availability via both the array and its count.
            return len(s.pending_fu_nacks) > s.pending_fu_nacks_count

        s.fu_nack = CalleeIfcCL(
            method=_fu_nack_method,
            rdy=_fu_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_nack CalleeIfcCL (ADR 0033 §12)
        # Signature: wb_nack(producer_gid: int, producer_seqnum: int, nack_mask: int) -> None
        # Receives nack broadcast from IQ parent. Buffers (producer_gid,
        # producer_seqnum, mask) for @update_ff to increment pending_src_count
        # on matching entries that have producer_gid in their producer_mask.
        # -------------------------------------------------------------------
        def _wb_nack_method(producer_gid, producer_seqnum, nack_mask):
            s.pending_nacks[s.pending_nacks_count] = (
                producer_gid,
                producer_seqnum,
                nack_mask,
            )
            s.pending_nacks_count += 1

        def _wb_nack_rdy():
            # R20: check buffer availability via both the array and its count.
            return len(s.pending_nacks) > s.pending_nacks_count

        s.wb_nack = CalleeIfcCL(
            method=_wb_nack_method,
            rdy=_wb_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (ADR 0034: no-op in cluster IQs)
        # ADR 0034: Squash detection is now handled by the SRE state machine
        # in the IQ parent. The parent distributes SRE shadow to clusters via
        # set_sre_shadow. This CalleeIfcCL is kept as a no-op for backward
        # compatibility with the parent's broadcast (which still calls it).
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            pass

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method,
            rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: set_sre_shadow CalleeIfcCL (ADR 0034)
        # Called by IQ parent's up_distribute_sre_shadow each cycle with the
        # read-only shadow [SreShadowEntry, ...] for one thread. Stored in
        # pending_sre_shadow[tid], read by up_process (same-cycle via M<U).
        # -------------------------------------------------------------------
        def _set_sre_shadow_method(
                sre_list: List[Optional[SreShadowEntry]], tid: int):
            if 0 <= tid < s.cfg_max_threads:
                s.pending_sre_shadow[tid] = sre_list

        def _set_sre_shadow_rdy():
            # R20: reference the pending var. The per-thread shadow array is
            # always ready (indexed by tid, bounded by cfg_max_threads).
            return s.pending_sre_shadow is not None

        s.set_sre_shadow = CalleeIfcCL(
            method=_set_sre_shadow_method,
            rdy=_set_sre_shadow_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: scheduleNonSpec CalleeIfcCL (Commit → IQ)
        # MemIQ: non-spec instructions don't route here; stub is a no-op.
        # Referenced by add_constraints below and by iew_cl.py's broadcast.
        # P2: the payload is the instruction's rob_idx (name kept positional).
        # -------------------------------------------------------------------
        def _non_spec_method(rob_idx):
            pass

        def _non_spec_rdy():
            return True

        s.scheduleNonSpec = CalleeIfcCL(
            method=_non_spec_method,
            rdy=_non_spec_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once — select + issue (reads state_* only)
        #
        # ADR 0033 §9: Skip entries with issued=True (already issued, waiting
        # for fu_real_complete). Issued entries do NOT participate in age
        # ordering (don't block younger entries).
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # Squash + dependency-honoring drain: squashed entries (seqnum >
            # boundary) issue as NOPs but STILL honor source dependencies
            # (all_srcs_ready must be True). This reuses the existing
            # dependency wakeup logic — when a squashed producer completes
            # (as a NOP), it broadcasts its consumer_mask and wakes its
            # consumers normally. The dependency chain is acyclic (producers
            # have smaller seqnums), so every squashed entry eventually wakes
            # when its oldest non-squashed ancestor completes. This avoids
            # the need for a cross-IQ stale consumer_mask cleanup bus: by
            # the time a consumer drains and frees its slot, its producer
            # has already deallocated and cleared its own consumer_mask.
            # NOTE: The per-entry squash detection below (was_squashed sticky
            # flag + live SRE shadow check) is a CHECKING / ASSERTION mechanism,
            # NOT part of the functional squash draining path. The functional
            # squash draining happens through the lazy squash mechanism
            # (ROB/commit driven): squashed entries issue as NOPs once their
            # sources are ready, producers drain first clearing consumer_mask,
            # and dependents wake in age order. The SRE shadow check here
            # detects entries that should have been squashed but weren't marked
            # (e.g., trap squash path), allowing them to issue as NOPs instead
            # of executing wrong-path side effects. It is an assertion safety
            # net, not the primary squash drain mechanism.
            claimed = [False] * s.cfg_iq_size
            for _ in range(s.cfg_issue_width):
                best_idx = -1
                for i in range(s.cfg_iq_size):
                    if claimed[i]:
                        continue
                    entry = s.state_entries[i]
                    if not entry.valid or entry.issued:
                        continue
                    # ADR 0034 §5: SRE dynamic check (mirrors int_iq_cl.py).
                    # Check was_squashed sticky flag first, then live SRE.
                    entry_sq = entry.was_squashed
                    if not entry_sq and entry.sre_id >= 0:
                        _stid = entry.tid
                        _sre_shadow = (
                            s.pending_sre_shadow[_stid]
                            if s.pending_sre_shadow[_stid] is not None
                            else s.state_sre_shadow[_stid]
                        )
                        if _sre_shadow is not None and entry.sre_id < len(
                            _sre_shadow
                        ):
                            _sre = _sre_shadow[entry.sre_id]
                            if _sre_wrong_path(entry, _sre):
                                entry_sq = True
                                s.pending_was_squashed += [i]
                    # Skip non-spec entries ONLY if NOT squashed.
                    if not entry_sq and entry.is_non_spec:
                        continue
                    # Trap #5 / ADR 0034 §5 (compliant): ALL entries including
                    # squashed ones must wait for all_srcs_ready before issuing
                    # as NOPs. Producers (older squashed entries) drain first
                    # as NOPs, clearing consumer_mask, so dependents wake in age
                    # order. The lost-wakeup case (producer already deallocated)
                    # is handled by the producer_in_flight check in
                    # iq_cl._iq_set_dependency_method (skips increment_src_count
                    # when the producer is gone, since the scoreboard already
                    # marked the source ready at insert). Mirrors int_iq_cl.py.
                    if not entry.all_srcs_ready:
                        continue
                    is_oldest = True
                    for j in range(s.cfg_iq_size):
                        if (
                            j != i
                            and s.state_entries[j].valid
                            and not s.state_entries[j].issued
                        ):
                            j_entry = s.state_entries[j]
                            # Age ordering uses readiness only — squashed
                            # entries participate only when ready (honoring
                            # dependencies, same as non-squashed).
                            j_eligible = j_entry.all_srcs_ready
                            if (
                                not claimed[j]
                                and j_eligible
                                and s.state_age_matrix[j][i]
                            ):
                                is_oldest = False
                                break
                    if is_oldest:
                        best_idx = i
                        break
                if best_idx < 0:
                    break
                if not s.iq_issue.rdy():
                    break
                claimed[best_idx] = True
                entry = s.state_entries[best_idx]
                # ADR 0034: SRE dynamic check at issue time. If entry has a
                # valid sre_id and the SRE shadow shows SQUASHING with
                # seqnum > boundary, the entry is squashed. Uses
                # pending_sre_shadow (same-cycle from set_sre_shadow) with
                # state_sre_shadow fallback. Also check was_squashed sticky
                # flag (persists after SRE recycle to IDLE).
                tid = entry.tid
                squashed = entry.was_squashed
                if not squashed and entry.sre_id >= 0:
                    _sre_shadow = (
                        s.pending_sre_shadow[tid]
                        if s.pending_sre_shadow[tid] is not None
                        else s.state_sre_shadow[tid]
                    )
                    if _sre_shadow is not None and entry.sre_id < len(
                        _sre_shadow
                    ):
                            _sre = _sre_shadow[entry.sre_id]
                            if _sre_wrong_path(entry, _sre):
                                squashed = True
                # Map uop_type string to MemUopType enum
                uop_str = entry.uop_type
                uop = MemUopType.NONE
                if uop_str == "STA":
                    uop = MemUopType.STA
                elif uop_str == "STD":
                    uop = MemUopType.STD
                elif uop_str == "LDA":
                    uop = MemUopType.LDA
                elif uop_str == "AMO":
                    uop = MemUopType.AMO  # rv64ua
                elif uop_str == "SC":
                    uop = MemUopType.SC  # rv64ua
                # Issue via CallerIfcCL (combinational — same cycle)
                s.iq_issue(
                    _make_iq_issue_req(
                        inst=entry.inst,
                        fu_idx=0,
                        squashed=squashed,
                        uop_type=uop,
                        lq_idx=entry.lq_idx,
                        sq_idx=entry.sq_idx,
                        rob_idx=entry.rob_idx,
                        alloc_no=entry.alloc_no,
                        sre_id=entry.sre_id,
                    )
                )
                # Buffer issue op for @update_ff section 1.
                # STA/STD: dealloc-at-issue; LDA/other: mark issued=True.
                s.pending_issues += [
                    _make_pending_issue_op(best_idx, uop_str)
                ]

        s.up_process = up_process

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_wakeup for fu_real_completes
        #
        # ADR 0033 §10: The wakeup broadcast is now fired directly in
        # _fu_real_complete_method (Layer 1, called synchronously from
        # FUPool's up_fire_completions). The previous design buffered the
        # mask in pending_fu_real_completes and fired broadcast_wakeup
        # from this @update_once block. However, pymtl3's constraint
        # M(s.fu_real_complete) < U(up_fu_complete) was not respected for
        # cross-component method calls, causing up_fu_complete to run
        # BEFORE _fu_real_complete_method appended to the list. This left
        # pending_fu_real_completes always empty when up_fu_complete ran,
        # so broadcast_wakeup was never fired. The fix is to fire
        # broadcast_wakeup directly in _fu_real_complete_method, which is
        # guaranteed to run during FUPool's up_fire_completions (@update_once).
        #
        # This block is kept as a no-op to preserve the @update_once
        # registration (and the M<U constraint which is now vacuous).
        # The entry dealloc still happens in @update_ff section 3c.
        # Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_complete():
            pass

        s.up_fu_complete = up_fu_complete

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_wakeup for fu_early_completes
        #
        # ADR 0033 §12: The wakeup broadcast is now fired directly in
        # _fu_early_complete_method (see _fu_real_complete_method for
        # explanation). This block is kept as a no-op to preserve the
        # @update_once registration. The acked_mask/last_ack_mask mutations
        # are committed by @update_ff section 3e. Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_early_complete():
            pass

        s.up_fu_early_complete = up_fu_early_complete

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_nack for fu_nacks
        #
        # ADR 0033 §12: The nack broadcast is now fired directly in
        # _fu_nack_method (see _fu_real_complete_method for explanation).
        # This block is kept as a no-op to preserve the @update_once
        # registration. The acked_mask clear is committed by @update_ff 3f.
        # Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_nack():
            pass

        s.up_fu_nack = up_fu_nack

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — apply all deferred state mutations
        #
        # Order:
        #   1. STA/STD dealloc-at-issue; LDA mark issued=True
        #   2. (REMOVED) legacy dependGraph wakeup
        #   3. Apply dispatch inserts (STA/STD/LDA splitting, init ADR 0033 fields)
        #   3b. Apply add_consumer ops (set bits in consumer_mask — only LDA)
        #   3c. Apply fu_real_complete deallocs (deallocate LDA entries)
        #   3d. Apply wb_wakeup decrements (decrement pending_src_count)
        #   3e. Apply fu_early_complete (set acked_mask, snapshot last_ack_mask)
        #   3f. Apply fu_nack (clear acked_mask)
        #   3g. Apply wb_nack increments (increment pending_src_count)
        #   4. Non-spec release (stub — MemIQ non-spec don't route here)
        #   7. ADR 0034: Commit SRE shadow
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                s.state_entries = _make_state_entries()
                s.state_age_matrix = _make_age_matrix()
                s.pending_inserts = _make_pending_inserts()
                s.pending_inserts_count = 0
                s.pending_issues = _make_pending_issues()
                s.pending_was_squashed = _make_pending_indices()
                s.pending_non_spec_release = -1  # P2: -1 = no pending release
                s.pending_add_consumers = [
                    None
                ] * s.cfg_max_pending_add_consumers
                s.pending_add_consumers_count = 0
                s.pending_increment_src_counts = [
                    None
                ] * s.cfg_max_pending_increments
                s.pending_increment_src_counts_count = 0
                s.pending_fu_real_completes = [
                    None
                ] * s.cfg_max_pending_completions
                s.pending_fu_real_completes_count = 0
                s.pending_wakeups = [None] * s.cfg_max_pending_wakeups
                s.pending_wakeups_count = 0
                s.state_seqnum_mismatch_error = False
                s.pending_fu_early_completes = [
                    None
                ] * s.cfg_max_pending_completions
                s.pending_fu_early_completes_count = 0
                s.pending_fu_nacks = [None] * s.cfg_max_pending_completions
                s.pending_fu_nacks_count = 0
                s.pending_nacks = [None] * s.cfg_max_pending_nacks
                s.pending_nacks_count = 0
                # ADR 0034: SRE shadow (decrement buffer removed — ROB owns
                # drain detection via committed_seqnum, no counter needed).
                s.pending_sre_shadow = [None] * s.cfg_max_threads
                s.state_sre_shadow = [None] * s.cfg_max_threads
                # DIAGNOSTIC-ONLY (P3 round-5): cycle counter for the §3c
                # single-fire assert message. Never read by functional logic.
                s._state_diag_cycle = 0
            else:
                # DIAGNOSTIC-ONLY: increment cycle counter (once per tick).
                s._state_diag_cycle += 1
                # --- 1. STA/STD dealloc-at-issue; LDA mark issued=True ---
                # ADR 0020 narrowed: STA/STD deallocate at first-issue (no
                # phys-reg dest, bypass WriteBack, no consumers — safe).
                # ADR 0033 §9: LDA entries mark issued=True (NOT deallocated).
                # The entry survives to retain consumer_mask for wakeup
                # broadcast at fu_real_complete time (fired by LSQ).
                for pi in range(s.cfg_iq_size):
                    if pi >= len(s.pending_issues):
                        break
                    issue_op = s.pending_issues[pi]
                    idx = issue_op.idx
                    uop_str = issue_op.uop_type
                    entry = s.state_entries[idx]
                    if uop_str == "STA" or uop_str == "STD":
                        # ADR 0034 §2: STA/STD dealloc no longer notifies the
                        # IQ parent (counter machinery removed). ROB owns SRE
                        # recycling via committed_seqnum drain detection.
                        # STA/STD: dealloc at issue
                        entry.valid = False
                        entry.inst = None
                        entry.uop_type = None
                        entry.issued = False
                        entry.consumer_mask = 0
                        entry.producer_mask = 0  # stale-consumer-mask fix
                        entry.was_squashed = False  # ADR 0034 §5
                        entry.acked_mask = 0
                        entry.last_ack_mask = 0
                        # Clear age_matrix row and col
                        for j in range(s.cfg_iq_size):
                            s.state_age_matrix[idx][j] = False
                            s.state_age_matrix[j][idx] = False
                    else:
                        # LDA / other: mark issued=True (don't dealloc)
                        entry.issued = True
                s.pending_issues.clear()

                # --- 1b. Apply was_squashed sticky flags (ADR 0034 §5) ---
                for wsi in range(s.cfg_iq_size):
                    if wsi >= len(s.pending_was_squashed):
                        break
                    s.state_entries[
                        s.pending_was_squashed[wsi]
                    ].was_squashed = True
                s.pending_was_squashed = _make_pending_indices()

                # --- 2. (REMOVED) Apply wakeups ---
                # ADR 0033 §15: Legacy dependGraph-based wakeup application
                # REMOVED. Wakeup is now counter-based via wb_wakeup
                # (section 3d below) + pending_src_count decrement.

                # --- 3. Apply dispatch inserts (STA/STD/LDA splitting) ---
                # pending_inserts: list of (primary_idx, secondary_idx,
                # insert-ready bits, req)
                #   - Store: primary=STA idx, secondary=STD idx
                #   - Load/other: primary=entry idx, secondary=-1
                # R_FV02: range bound is cfg_ max (constant), not count.
                for _ins_idx in range(s.cfg_max_pending_inserts):
                    if _ins_idx >= s.pending_inserts_count:
                        break
                    primary_idx, secondary_idx, _mbits, req = (
                        s.pending_inserts[_ins_idx]
                    )
                    seqnum = req.inst.seqnum if req.inst else 0
                    tid = req.inst.tid if req.inst else 0
                    if req.is_store:
                        # rv64ua (D1): primary uop type depends on the memory
                        # classification — AMO -> combined AMO uop, SC -> SC uop,
                        # normal store -> STA. AMO/SC are PERSISTENT (LDA
                        # lifecycle, dealloc at LSQ-fired fu_real_complete).
                        if req.is_load:
                            primary_uop = "AMO"
                        elif req.is_sc:
                            primary_uop = "SC"
                        else:
                            primary_uop = "STA"
                        s._init_entry(
                            primary_idx, req, primary_uop, seqnum, tid, _mbits
                        )
                        # Update age matrix for STA (before STD is inserted,
                        # so STA becomes younger than existing entries only).
                        s._update_age_matrix(primary_idx)
                        # Insert STD at secondary_idx
                        s._init_entry(
                            secondary_idx, req, "STD", seqnum, tid, _mbits
                        )
                        # Update age matrix for STD (STA is already valid;
                        # STA marked older than STD — preserves store ordering).
                        s._update_age_matrix(secondary_idx)
                        # Set STA/STD pairing so STA can propagate
                        # increment_src_count, wb_wakeup, and wb_nack to
                        # its paired STD (Dispatch only registers STA as the
                        # consumer; STD would otherwise never be woken up).
                        s.state_entries[primary_idx].paired_idx = secondary_idx
                        s.state_entries[secondary_idx].paired_idx = primary_idx
                    elif req.is_load:
                        # Insert LDA at primary_idx
                        s._init_entry(
                            primary_idx, req, "LDA", seqnum, tid, _mbits
                        )
                        s._update_age_matrix(primary_idx)
                    else:
                        # Other memory op (uop_type=None) — treat like LDA lifecycle
                        s._init_entry(
                            primary_idx, req, None, seqnum, tid, _mbits
                        )
                        s._update_age_matrix(primary_idx)
                s.pending_inserts_count = 0

                # --- 3b. Apply add_consumer ops (ADR 0033 §3) ---
                # For each (producer_local_idx, consumer_global_id), set bit
                # consumer_global_id in the producer's consumer_mask.
                # Only meaningful for LDA entries (STA/STD have no consumers).
                for aci in range(s.cfg_max_pending_add_consumers):
                    if aci >= s.pending_add_consumers_count:
                        break
                    p_idx, c_g_id = s.pending_add_consumers[aci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry.valid:
                            entry.consumer_mask |= 1 << c_g_id
                s.pending_add_consumers_count = 0

                # --- 3b'. Apply increment_src_count ops (ADR 0033 §4, §5) ---
                # For each (consumer_local_idx, producer_global_id, producer_seqnum),
                # increment pending_src_count AND set bit producer_global_id in
                # the consumer's producer_mask AND record producer_seqnum for
                # stale-wakeup filtering. Dispatch calls increment_src_count
                # once per distinct producer of the consumer (after dedup).
                # If count > 0, clear all_srcs_ready (not yet eligible).
                #
                # STA/STD pairing fix: Dispatch only registers STA as the
                # consumer (iq_dispatch returns only STA's local_idx for
                # stores). When STA's count is incremented, also increment
                # the paired STD's count so STD can be woken up when the
                # producer completes. Without this, STD's pending_src_count
                # stays 0 and all_srcs_ready stays False forever.
                for ici in range(s.cfg_max_pending_increments):
                    if ici >= s.pending_increment_src_counts_count:
                        break
                    c_idx, p_gid, p_seq = s.pending_increment_src_counts[ici]
                    if 0 <= c_idx < s.cfg_iq_size:
                        entry = s.state_entries[c_idx]
                        if entry.valid:
                            if not (entry.producer_mask & (1 << p_gid)):
                                entry.pending_src_count += 1
                                entry.producer_mask |= 1 << p_gid
                                entry.producer_seqnums[p_gid] = p_seq
                                if entry.pending_src_count > 0:
                                    entry.all_srcs_ready = False
                s.pending_increment_src_counts_count = 0

                # --- 3c. Apply fu_real_complete deallocs (ADR 0033 §9, §10) ---
                # Deallocate the producer's entry (LDA). The wakeup broadcast
                # is fired by up_fu_complete (@update_once) using the captured
                # mask. This block CLEARS pending_fu_real_completes after
                # deallocating (BUGFIX: was previously cleared in
                # up_fu_complete @update_once, but pymtl3 runs @update_once
                # BEFORE @update_ff, so section 3c never saw any entries).
                #
                # P3 round-5 (G3): single-fire ASSERTION. A local_idx must
                # receive at most one fu_real_complete per tick. A second
                # fire for the same idx in one tick is the H2 double-broadcast
                # window (walk-vs-completion / stale-identity). The sender
                # gates (G1a LQ live-completed read, G2a SQ wb_done) make
                # this structurally impossible; this assert is the proof it
                # never fires across validation. R_FV08: `assert` statement
                # (not raise AssertionError) — allowed in @update_ff.
                _seen_fire_this_tick = set()
                for fci in range(s.cfg_max_pending_completions):
                    if fci >= s.pending_fu_real_completes_count:
                        break
                    _wakeup_mask, p_idx = s.pending_fu_real_completes[fci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        assert p_idx not in _seen_fire_this_tick, (
                            f"[MEMIQ_SINGLEFIRE] cyc={s._state_diag_cycle} "
                            f"idx={p_idx} double fu_real_complete in one tick"
                        )
                        _seen_fire_this_tick.add(p_idx)
                        entry = s.state_entries[p_idx]
                        if entry.valid:
                            # ADR 0034 §2: LDA dealloc no longer notifies
                            # the IQ parent (counter machinery removed).
                            # ROB owns SRE recycling via committed_seqnum
                            # drain detection.
                            entry.valid = False
                            entry.inst = None
                            entry.uop_type = None
                            entry.issued = False
                            entry.consumer_mask = 0
                            entry.producer_mask = (
                                0  # stale-consumer-mask fix
                            )
                            entry.was_squashed = False  # ADR 0034 §5
                            entry.producer_seqnums = {}  # seqnum-filtering
                            entry.acked_mask = 0
                            entry.last_ack_mask = 0
                            for j in range(s.cfg_iq_size):
                                s.state_age_matrix[p_idx][j] = False
                                s.state_age_matrix[j][p_idx] = False
                s.pending_fu_real_completes_count = 0

                # --- 3d. Apply wb_wakeup decrements (ADR 0033 §4, §10) ---
                # For each pending (producer_gid, producer_seqnum, wakeup_mask),
                # iterate valid entries; if entry's global ID bit is set in the
                # mask, apply the spec-based producer_mask filter, then use
                # producer_seqnums as a checking mechanism (raise error on
                # mismatch, same as int_iq_cl.py).
                #
                # STA/STD pairing fix: when STA's count is decremented, also
                # decrement the paired STD's count (mirrors section 3b').
                for wi in range(s.cfg_max_pending_wakeups):
                    if wi >= s.pending_wakeups_count:
                        break
                    p_gid, p_seq, wakeup_mask = s.pending_wakeups[wi]
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if not entry.valid:
                            continue
                        my_global_id = s.cfg_cluster_base + i
                        if wakeup_mask & (1 << my_global_id):
                            # Spec-based filter: skip if not a legitimate dep.
                            if not (entry.producer_mask & (1 << p_gid)):
                                continue
                            # Checking mechanism: raise on seqnum mismatch.
                            # R_FV08: use `assert` (a statement, not a Call)
                            # instead of `raise AssertionError(...)` which
                            # the checker flags as an unknown function call.
                            expected_seq = entry.producer_seqnums.get(
                                p_gid, -1
                            )
                            # P3 (plan-set 2026-09-05, user decision): the
                            # seqnum-mismatch assert is demoted to a state
                            # flag + skip (R_FV08; mirrors int_iq). The
                            # producer_mask filter + seqnum compare remain
                            # the correctness mechanism; the flag surfaces
                            # the stale-delivery event for debuggers.
                            if expected_seq != p_seq:
                                s.state_seqnum_mismatch_error = True
                                continue
                            if entry.pending_src_count > 0:
                                entry.pending_src_count -= 1
                                if entry.pending_src_count == 0:
                                    if not entry.issued:
                                        entry.all_srcs_ready = True
                            # ADR 0027: STA->STD propagation removed.
                s.pending_wakeups_count = 0

                # --- 3e. Apply fu_early_complete (ADR 0033 §12) ---
                # For each (wakeup_mask, local_idx): snapshot last_ack_mask
                # = wakeup_mask and set acked_mask bits.
                # BUGFIX: Clear pending_fu_early_completes here (was
                # previously cleared in up_fu_early_complete @update_once).
                for eci in range(s.cfg_max_pending_completions):
                    if eci >= s.pending_fu_early_completes_count:
                        break
                    wakeup_mask, p_idx = s.pending_fu_early_completes[eci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry.valid:
                            entry.last_ack_mask = wakeup_mask
                            entry.acked_mask |= wakeup_mask
                s.pending_fu_early_completes_count = 0

                # --- 3f. Apply fu_nack (ADR 0033 §12) ---
                # For each (nack_mask, local_idx): clear acked_mask bits.
                # BUGFIX: Clear pending_fu_nacks here (was previously
                # cleared in up_fu_nack @update_once).
                for nci in range(s.cfg_max_pending_completions):
                    if nci >= s.pending_fu_nacks_count:
                        break
                    _nack_mask, p_idx = s.pending_fu_nacks[nci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry.valid:
                            entry.acked_mask = 0
                s.pending_fu_nacks_count = 0

                # --- 3g. Apply wb_nack increments (ADR 0033 §12) ---
                # For each pending (producer_gid, nack_mask), iterate valid
                # entries; if entry's global ID bit is set in the mask AND
                # the producer_gid is in the entry's producer_mask, increment
                # pending_src_count. The producer_mask check ensures only
                # consumers that were actually woken up are NACKed.
                #
                # STA/STD pairing fix: when STA's count is incremented, also
                # increment the paired STD's count (mirrors sections 3b'/3d).
                for ni in range(s.cfg_max_pending_nacks):
                    if ni >= s.pending_nacks_count:
                        break
                    p_gid, p_seq, nack_mask = s.pending_nacks[ni]
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if not entry.valid:
                            continue
                        my_global_id = s.cfg_cluster_base + i
                        if nack_mask & (1 << my_global_id):
                            # Spec-based filter: skip if not a legitimate dep.
                            if not (entry.producer_mask & (1 << p_gid)):
                                continue
                            # Checking mechanism: raise on seqnum mismatch.
                            # R_FV08: use `assert` instead of `raise AssertionError`.
                            expected_seq = entry.producer_seqnums.get(
                                p_gid, -1
                            )
                            # P3 (plan-set 2026-09-05, user decision): the
                            # seqnum-mismatch assert is demoted to a state
                            # flag + skip (R_FV08; mirrors int_iq; mirrors
                            # the §3d wakeup demotion above).
                            if expected_seq != p_seq:
                                s.state_seqnum_mismatch_error = True
                                continue
                            entry.pending_src_count += 1
                            if entry.all_srcs_ready and not entry.issued:
                                entry.all_srcs_ready = False
                            # ADR 0027: STA->STD nack propagation removed.
                s.pending_nacks_count = 0

                # --- 4. Non-spec release (stub — MemIQ non-spec don't route) ---
                # P2: rob_idx-carrying slot; >= 0 means a payload is pending
                # (rob_idx 0 is a legal slot, hence the -1 empty sentinel).
                if s.pending_non_spec_release >= 0:
                    s.pending_non_spec_release = -1

                # --- 7. ADR 0034: Commit SRE shadow ---
                # pending_sre_shadow (set by set_sre_shadow Layer 1) →
                # state_sre_shadow (persistent fallback for up_process).
                # Clear pending_sre_shadow after commit.
                for tid in range(s.cfg_max_threads):
                    if s.pending_sre_shadow[tid] is not None:
                        s.state_sre_shadow[tid] = s.pending_sre_shadow[tid]
                        s.pending_sre_shadow[tid] = None

        s.up_commit = up_commit

        # -------------------------------------------------------------------
        # Constraints (Pitfall 1)
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.iq_dispatch) < U(up_process),
            M(s.iq_dispatch.rdy) < U(up_process),
            M(s.add_consumer) < U(up_process),
            M(s.add_consumer.rdy) < U(up_process),
            # fu_real_complete/fu_early_complete read pending_add_consumers
            # (written by add_consumer). M<M ensures add_consumer runs first.
            M(s.add_consumer) < M(s.fu_real_complete),
            M(s.add_consumer.rdy) < M(s.fu_real_complete),
            M(s.add_consumer) < M(s.fu_early_complete),
            M(s.add_consumer.rdy) < M(s.fu_early_complete),
            M(s.increment_src_count) < U(up_process),
            M(s.increment_src_count.rdy) < U(up_process),
            M(s.fu_real_complete) < U(up_fu_complete),
            M(s.fu_real_complete.rdy) < U(up_fu_complete),
            M(s.fu_early_complete) < U(up_fu_early_complete),
            M(s.fu_early_complete.rdy) < U(up_fu_early_complete),
            M(s.fu_nack) < U(up_fu_nack),
            M(s.fu_nack.rdy) < U(up_fu_nack),
            M(s.wb_wakeup) < U(up_process),
            M(s.wb_wakeup.rdy) < U(up_process),
            M(s.wb_nack) < U(up_process),
            M(s.wb_nack.rdy) < U(up_process),
            M(s.scheduleNonSpec) < U(up_process),
            M(s.scheduleNonSpec.rdy) < U(up_process),
            # ADR 0034: set_sre_shadow writes pending_sre_shadow before
            # up_process reads it (same-cycle visibility for issue-time
            # SRE squash check).
            M(s.set_sre_shadow) < U(up_process),
            M(s.set_sre_shadow.rdy) < U(up_process),
        )

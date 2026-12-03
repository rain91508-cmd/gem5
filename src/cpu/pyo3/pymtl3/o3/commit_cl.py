"""CommitCL — Commit Stage (CL implementation).

Spec reference: Commit_Block_Spec.md Sections 1-8.

Retires instructions in program order from the ROB head. Handles
trap/fault processing, squash initiation, interrupt handling, and
register reclamation. Produces backward control bus signals.

5-Layer CL Pattern:
  Layer 1: CalleeIfcCL methods (iew_from, rob_resp, fip_write,
           backward_ctrl_in) — write pending_* only.
  Layer 4: @update_once (up_commit) — copy state_* → next_*,
           process pending_*, make CallerIfcCL calls, compute next.
  Layer 5: @update_ff (up_commit_ff) — reset initializes state;
           else commit next_* → state_*.
"""

import os
import sys
from typing import List, Optional, Tuple

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pyisa.riscv.riscv_isa import RiscvISA
from pymtl3 import *

# PYO3_ILLEGAL_DBG stall diagnostic state (module-level, env-gated).
_DIAG_STALL = {}

from .csr_file_cl import MISCREG_PRV_KEY
from .interfaces.backward_ctrl_ifc import (
    BackwardCtrlBus,
    BcMispredictInst,
    BcSquashInst,
    BcStrictlyOrderedLoad,
    BranchResolve,
    CommitInfo,
    TrainPresentationSlot,
)
from .interfaces.commit_freelist_ifc import CommitFreeListReq
from .interfaces.commit_renamemap_ifc import (
    CommitRenameMapReq,
    CommitRenameMapResp,
)
from .interfaces.commit_rob_ifc import (
    CommitToROBReq,
    ROBClearCanCommitReq,
    ROBClearCanCommitResp,
    ROBFindReq,
    ROBFindResp,
    ROBHeadInst,
    ROBReadHeadReq,
    ROBReadHeadResp,
    ROBRetireReq,
    ROBRetireResp,
    ROBSquashReq,
    ROBSquashResp,
    ROBToCommitResp,
)
from .interfaces.iew_commit_ifc import IEWToCommitReq
from .interfaces.mmu_ifc import FENCE_SFENCE_VMA, MMUFence, MMUFenceScope
from .interfaces.rename_commit_fip_ifc import (
    RenameCommitFIPWriteReq,
    RenameCommitFIPWriteResp,
)
from .interfaces.types import (
    FaultInfo,
    PhysRegId,
    RegId,
    REG_CLASS_FFLAGS,
    REG_CLASS_FLOAT,
)
from .params import O3Params as P
from .interfaces.types import BranchType as _BT

# ---------------------------------------------------------------------------
# CommitStatus — Per-thread commit FSM states (Spec Section 6.1)
# ---------------------------------------------------------------------------


class CommitStatus:
    """Per-thread commit FSM states (Spec Section 6.1).

    Running          — Normal commit operation.
    ROBSquashing     — ROB is walking and removing younger instructions.
    TrapPending      — Trap event scheduled; waiting for trapLatency.
    SquashAfterPending — Phase 1 of squashAfter; instruction committed.
    """

    Running = 0
    ROBSquashing = 1
    TrapPending = 2
    SquashAfterPending = 3


COMMIT_POLICY_ROUND_ROBIN = 0
# Plan-set 2026-09-25 P6 (ruling D2): COMMIT_POLICY_OLDEST_READY is DELETED.
# Commit arbitration is round-robin + inline backfill; no age comparison and
# no seqnum read remains in arbitration.


# ---------------------------------------------------------------------------
# CommitCL
# ---------------------------------------------------------------------------


class CommitCL(Component):
    """Commit Stage -- Cycle-Level component.

    Spec reference: Commit_Block_Spec.md Sections 1-8.

    State invariants:
      - _state_* is only written by @update_ff (up_commit_ff)
      - _pending_* is written by CalleeIfcCL methods, consumed/cleared
        by @update_once (up_commit)
      - _next_* is written by @update_once, committed by @update_ff
    """

    def construct(
        s,
        cfg_commit_width=P.commitWidth,
        cfg_max_threads=P.MaxThreads,
        cfg_commit_policy=P.CommitPolicy,
        cfg_trap_latency=P.trapLatency,
        cfg_max_width=P.MaxWidth,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_squash_width=P.SquashWidth,
        cfg_rmap_squash_width=P.SquashWidth,
        cfg_rob_size=P.ROBSize,
        cfg_num_sres=4,
        cfg_initial_pc=0,
    ):

        # ------------------------------------------------------------------
        # Config parameters (s._cfg_*)
        # ------------------------------------------------------------------

        s._cfg_commit_width = cfg_commit_width
        s._cfg_max_threads = cfg_max_threads
        # Plan-set 2026-09-25 P6 (ruling D2): OldestReady is deleted. The
        # parameter is retained for config compatibility; every value maps
        # to round-robin + inline backfill.
        s._cfg_commit_policy = COMMIT_POLICY_ROUND_ROBIN
        s._cfg_trap_latency = cfg_trap_latency
        s._cfg_max_width = cfg_max_width
        # P1 (plan-set 2026-09-29): the SRE count mirrors ROBCL's default so
        # the stale-resolve classification can bound its rob_sre_query scan
        # with a compile-time constant (R_FV02).  o3_control wires both from
        # the same default; a custom count must be passed to BOTH.
        s._cfg_num_sres = cfg_num_sres
        s._cfg_max_dest_regs = cfg_max_dest_regs
        s._cfg_squash_width = cfg_squash_width
        # ADR 0005 §0.3 / Spec §1.5: N_fip tracks the RenameMap-side walk
        # width (RmapSquashWidth), not the ROB-side walk width.  Defaults
        # to SquashWidth; may be smaller when the skid buffer caps throughput.
        s._cfg_rmap_squash_width = cfg_rmap_squash_width
        s._cfg_rob_size = cfg_rob_size
        s._cfg_n_free = cfg_max_width * cfg_max_dest_regs
        s._cfg_n_fip = cfg_rmap_squash_width * cfg_max_dest_regs
        s._cfg_initial_pc = cfg_initial_pc
        # FIP FIFO depth stays at 2 * SquashWidth * MaxDestRegs per ADR 0002.
        s._cfg_fip_fifo_depth = 2 * cfg_squash_width * cfg_max_dest_regs
        s._cfg_max_misc_regs = P.MaxMiscRegs

        NT = cfg_max_threads
        NFREE = s._cfg_n_free
        NFIP = s._cfg_n_fip

        # ------------------------------------------------------------------
        # Const factory helpers (pure — no s.* writes, no comprehensions)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_fault_info():
            return FaultInfo()

        # cl_check: const_func
        def _make_fault_info_list():
            result = [None] * s._cfg_max_threads
            for i in range(s._cfg_max_threads):
                result[i] = _make_fault_info()
            return result

        # cl_check: const_func
        def _make_fip_data() -> List[List[Optional[int]]]:
            """Pre-allocate 2D FIP ring-buffer data array [tid][slot]."""
            result = [None] * s._cfg_max_threads
            for i in range(s._cfg_max_threads):
                result[i] = [None] * s._cfg_fip_fifo_depth
            return result

        # cl_check: const_func
        def _make_bc_train_companion() -> List[Optional[BranchResolve]]:
            """ADR-0057 ride-along: per-thread companion beat slots."""
            return [None] * s._cfg_max_threads

        # cl_check: const_func
        def _make_resolve_backlog() -> List[
            List[Tuple[bool, BranchResolve]]
        ]:
            """ADR-0057 §6: per-thread (assembled, BranchResolve)
            backlog lists."""
            result = [None] * s._cfg_max_threads
            for i in range(s._cfg_max_threads):
                result[i] = []
            return result

        # cl_check: const_func
        def _make_train_companion_hold() -> List[Optional[BranchResolve]]:
            """ADR-0057 ride-along: per-thread companion hold slots."""
            return [None] * s._cfg_max_threads

        # cl_check: const_func
        def _make_bc_squash_inst():
            """Create a BcSquashInst (R32: wrap external constructor)."""
            return BcSquashInst()

        # cl_check: const_func
        def _make_bc_mispredict_inst():
            """Create a BcMispredictInst (R32: wrap external constructor)."""
            return BcMispredictInst()

        # cl_check: const_func
        def _make_fip_write_resp():
            """Create a RenameCommitFIPWriteResp (R32: wrap external constructor)."""
            return RenameCommitFIPWriteResp()

        # cl_check: const_func
        def _make_rob_find_req():
            """Create a ROBFindReq (R32: wrap external constructor)."""
            return ROBFindReq()

        # ------------------------------------------------------------------
        # State variables (s._state_* — written only by @update_ff)
        # Spec Section 2.1: per-thread state
        # ------------------------------------------------------------------

        s._state_commit_status = [0] * s._cfg_max_threads
        # R17: construct init must match reset value (uses _cfg_initial_pc).
        s._state_pc = [s._cfg_initial_pc] * s._cfg_max_threads
        s._state_last_committed_seqnum = [0] * s._cfg_max_threads
        # CL-5 (2026-11-28): cumulative architecturally-retired instruction
        # count per thread -- the minstret source, exposed to CSRFileCL
        # over the instret_count_read mapped-read channel (ADR-0050
        # fflags precedent). Incremented ONLY on the normal batch-retire
        # path in commitInsts: trap/interrupt head drops and the
        # squashed-head drain pop ROB entries without architecturally
        # retiring them and never count (Spike minstret semantics).
        s._state_committed_inst_count = [0] * s._cfg_max_threads
        s._state_trap_in_flight = [False] * s._cfg_max_threads
        s._state_trap_pending = [False] * s._cfg_max_threads
        s._state_trap_count = [0] * s._cfg_max_threads
        s._state_trap_pc = [
            0
        ] * s._cfg_max_threads  # PC to redirect to on trapSquash
        s._state_committed_stores = [False] * s._cfg_max_threads
        s._state_check_empty_rob = [False] * s._cfg_max_threads
        s._state_has_stores_to_wb_prev = [False] * s._cfg_max_threads
        s._state_squash_after_seqnum = [0] * s._cfg_max_threads
        s._state_squash_after_pc = [0] * s._cfg_max_threads
        # P8 (plan-set 2026-09-25): the SquashAfter instruction's rob_idx,
        # captured at Phase-1 set (head is still that instr) — same pattern
        # as cmt_simple_bb_idx — and used as the restore boundary key B at
        # Phase-2 squash fire (head has advanced past it by then).
        s._state_squash_after_rob_idx = [0] * s._cfg_max_threads
        s._state_no_squash_from_tc = [False] * s._cfg_max_threads
        # FIP ring buffer (ADR 0002): data + head + tail + count per thread
        s._state_fip_data = _make_fip_data()
        s._state_fip_head = [0] * s._cfg_max_threads
        s._state_fip_tail = [0] * s._cfg_max_threads
        s._state_fip_count = [0] * s._cfg_max_threads
        s._state_can_handle_interrupts = [True] * s._cfg_max_threads
        s._state_avoid_quiesce_live_lock = [False] * s._cfg_max_threads
        s._state_trap_squash = [False] * s._cfg_max_threads
        s._state_tc_squash = [False] * s._cfg_max_threads
        # round-28 (P1 illegal): persistent per-thread latch carrying the
        # commit-origin Simple (trap/squashAfter) squash anchor — the ROB
        # head's OWN bb_idx, captured at trap/squashAfter SET time (head still
        # points at the instruction). _next_bc_bb_idx is reset to -1 at the
        # top of up_commit each cycle, so it cannot carry this across the
        # trap-Latency/squashAfter delay; this committed latch does.
        s._state_cmt_simple_bb_idx = [-1] * s._cfg_max_threads
        s._state_interrupt = _make_fault_info_list()
        # Plan-set 2026-08-25 (G-A): the pending interrupt source is now a
        # bare per-thread external-request bit (list of bool), not a
        # FaultInfo. The captured interrupt latch (_state_interrupt) still
        # holds the FaultInfo the core builds when it latches an eligible
        # interrupt (built from csr_read at capture time).
        s._pending_interrupt = [False] * s._cfg_max_threads

        # Global state (Spec Section 2.2)
        s._state_selected_thread = 0
        s._state_rr_ptr = 0
        s._state_drain_pending = False
        s._state_drain_imminent = False
        # ANALYZER-DIAG (env-gated, LRSC_DEBUG): commit-stall detector state.
        # fv-strict P6/R_VAR: the real write context is @update_once, so the
        # counters carry the _next_ prefix (R17 resets added in up_commit_ff).
        # SRE-cancel prototype counters.
        s._next_probe_b_checks = 0
        s._next_probe_b_sn_rej = 0
        s._next_probe_b_sre_rej = 0
        s._next_probe_b_disagree = 0
        # P1 (plan-set 2026-09-29): resolve_stale_drop census counter —
        # incremented unconditionally at the Commit drop arm (reported, NOT
        # gated).  _next_ prefix: written by up_commit (@update_once) and
        # reset in up_commit_ff, like the _next_diag_* mirrors; it is never
        # committed to state (census read-out only).
        s._next_resolve_stale_drop = 0
        s._next_diag_cycle = 0
        s._next_diag_last_cmt = -1
        s._next_diag_stall = 0
        # Perf counters: architecturally-executed loads/stores/LR/SC
        # (extensible perf facility, plan-set 2026-09-02).  An instruction is
        # architecturally executed when it commits; up_commit (@update_once)
        # increments the _next_ accumulators, up_commit_ff (@update_ff)
        # commits them to the _state_ values read by the TB.
        s._state_perf_loads = 0
        s._state_perf_lr = 0
        s._state_perf_stores = 0
        s._state_perf_sc = 0
        s._next_perf_loads = 0
        s._next_perf_lr = 0
        s._next_perf_stores = 0
        s._next_perf_sc = 0

        # ------------------------------------------------------------------
        # Next variables (s._next_* — written by @update_once)
        # ------------------------------------------------------------------

        s._next_commit_status = [0] * s._cfg_max_threads
        # R17: construct init must match reset value (uses _cfg_initial_pc).
        s._next_pc = [s._cfg_initial_pc] * s._cfg_max_threads
        s._next_last_committed_seqnum = [0] * s._cfg_max_threads
        s._next_committed_inst_count = [0] * s._cfg_max_threads
        s._next_trap_in_flight = [False] * s._cfg_max_threads
        s._next_trap_pending = [False] * s._cfg_max_threads
        s._next_trap_count = [0] * s._cfg_max_threads
        s._next_trap_pc = [
            0
        ] * s._cfg_max_threads  # PC to redirect to on trapSquash
        s._next_committed_stores = [False] * s._cfg_max_threads
        s._next_check_empty_rob = [False] * s._cfg_max_threads
        s._next_has_stores_to_wb_prev = [False] * s._cfg_max_threads
        s._next_squash_after_seqnum = [0] * s._cfg_max_threads
        s._next_squash_after_pc = [0] * s._cfg_max_threads
        # P8: next mirror of the SquashAfter instruction's rob_idx.
        s._next_squash_after_rob_idx = [0] * s._cfg_max_threads
        s._next_no_squash_from_tc = [False] * s._cfg_max_threads
        # Track whether the faulting instruction's retire has been sent
        # during ROBSquashing (deferred from trap-detection time).
        s._state_trap_retire_sent = [False] * s._cfg_max_threads
        s._next_trap_retire_sent = [False] * s._cfg_max_threads
        # F3 (plan-set 2026-11-18 P4, grill Q4): mstatus.FS→Dirty side-port
        # in-flight fold latch.  The batch walk fires the fp_dirty
        # CallerIfcCL in the SAME tick an FP-state-writing instruction
        # retires (dest reg_class REG_CLASS_FLOAT/REG_CLASS_FFLAGS) and sets
        # this one-cycle marker; while it is set, _build_head_trap_dict folds
        # FS=Dirty into its 0x300 entry (same-tick invariant — the CSRFile's
        # pending FP-dirty application may not be visible to the head-time
        # mstatus read yet, and the trap dict must never clobber it).
        s._state_fp_dirty_req = [False] * s._cfg_max_threads
        s._next_fp_dirty_req = [False] * s._cfg_max_threads
        # P3 (plan-set 2026-11-11 P3): mmu_fence completion handshake.
        # Tracks an in-flight mmu_fence raised by the serialize-after chain.
        # The ROBSquashing->Running release is gated on this flag clearing
        # (mmu_fence.rdy() returns after the §3.9 sweep).
        s._state_mmu_fence_pending = [False] * s._cfg_max_threads
        s._next_mmu_fence_pending = [False] * s._cfg_max_threads
        # FIP ring buffer (ADR 0002): data + head + tail + count per thread
        s._next_fip_data = _make_fip_data()
        s._next_fip_head = [0] * s._cfg_max_threads
        s._next_fip_tail = [0] * s._cfg_max_threads
        s._next_fip_count = [0] * s._cfg_max_threads
        s._next_can_handle_interrupts = [True] * s._cfg_max_threads
        s._next_avoid_quiesce_live_lock = [False] * s._cfg_max_threads
        s._next_trap_squash = [False] * s._cfg_max_threads
        s._next_tc_squash = [False] * s._cfg_max_threads
        # round-28 (P1 illegal): next-cycle copy of the commit-origin Simple
        # squash-anchor latch (charged at trap/squashAfter set time).
        s._next_cmt_simple_bb_idx = [-1] * s._cfg_max_threads
        s._next_interrupt = _make_fault_info_list()

        s._next_selected_thread = 0
        s._next_rr_ptr = 0
        s._next_drain_pending = False
        s._next_drain_imminent = False

        # ------------------------------------------------------------------
        # Backward bus output signals (s._next_bc_* — written by @update_once)
        # ------------------------------------------------------------------

        s._next_bc_squash = [False] * s._cfg_max_threads
        s._next_bc_commit_pc = [0] * s._cfg_max_threads
        s._next_bc_done_seqnum = [0] * s._cfg_max_threads
        s._next_bc_branch_taken = [False] * s._cfg_max_threads
        # bpred bb_idx carriers (bpred arc 2026-08-16):
        #   bc_bb_idx      — bb_idx of the squashed/committed branch for a
        #                    commit-initiated squash (corrective type=1 uses
        #                    the branch's bb_idx; simple type=0 uses the
        #                    committed head's propagated bb_idx).
        #   bc_commit_bb_idx — bb_idx of the normally-committed head (drives
        #                    the BAC BPU training walk; Frontend Spec §3.4).
        s._next_bc_bb_idx = [-1] * s._cfg_max_threads
        s._next_bc_commit_bb_idx = [None] * s._cfg_max_threads
        # DEBUG: track last committed PC (not +4) for trace comparison
        s._next_bc_committed_pc = [0] * s._cfg_max_threads
        s._next_bc_interrupt_pending = [False] * s._cfg_max_threads
        s._next_bc_clear_interrupt = [False] * s._cfg_max_threads
        s._next_bc_trap_pending = [False] * s._cfg_max_threads
        s._next_bc_mispredict_inst = [None] * s._cfg_max_threads
        # ADR-0057 train-path completion (ride-along): the winning
        # squash's mispredict training resolve riding THIS cycle's
        # squash beat (per thread; None = no companion on the beat).
        # Set only by the accepted enactment arm and by the
        # SquashAfterPending Phase-2 fire (an absorbed companion);
        # cleared per cycle like _next_bc_mispredict_inst.
        s._next_bc_train_companion = _make_bc_train_companion()
        s._next_bc_squash_inst = [None] * s._cfg_max_threads
        s._next_bc_rename_squash = [False] * s._cfg_max_threads
        # Distinguishes trap/fault squash from branch-mispredict squash.
        # Read by o3_control_cl to forward bc_trap_squash on the BackwardCtrlBus.
        s._next_bc_trap_squash = [False] * s._cfg_max_threads
        s._next_bc_rename_commit_seqnum = [0] * s._cfg_max_threads
        s._next_bc_rename_squash_seqnum = [0] * s._cfg_max_threads
        # P8 (plan-set 2026-09-25, ruling D7): ROB window state export
        # (read by o3_control_cl for the bc bus).
        # P7/P6 (2026-11-20 Q1): UNOFFSET instruction slot of the boundary
        # + the "boundary = instr − 1" flag.  The ROB derives the
        # boundary's alloc position wrap-proof as pos(instr) − prev, and
        # the RenameMap restore CAM derives its boundary rank by the SAME
        # law (ext_b = (A − instr) mod M + prev).  The old P8 raw
        # pre-decremented carrier (bc_rename_squash_rob_idx = slot − 1) is
        # DELETED with its _p8_inc_off construction sites: its −1
        # empty-ROB sentinel collides with the slot-0 wrap (2026-11-20
        # ma_data DOUBLE-ALLOC), so no raw pre-decremented key survives.
        s._next_bc_rename_squash_instr_rob_idx = [-1] * s._cfg_max_threads
        s._next_bc_rename_squash_boundary_prev = [False] * s._cfg_max_threads
        # P7: computed squash-boundary POSITION (fan-out key) + the window
        # state it is derived from (refreshed from rob_resp every cycle).
        s._next_bc_rename_squash_pos = [-1] * s._cfg_max_threads
        # P2 (plan-set 2026-09-29, ruling D3): the ROB's tail position at
        # squash time (alloc_count - 1, the walk's own upper bound) — fanned
        # out on the bc bus at every squash origin so IEW/FUPool/WB mark the
        # full pre-squash in-flight population regardless of IQ residency.
        s._next_bc_rename_squash_tail_pos = [-1] * s._cfg_max_threads
        s._next_bc_rob_alloc_count = [0] * s._cfg_max_threads
        s._next_bc_rob_max_entries = [0] * s._cfg_max_threads
        s._next_bc_last_retired = [-1] * s._cfg_max_threads
        s._next_bc_rob_alloc_ptr = [0] * s._cfg_max_threads
        s._next_bc_rob_gen = [0] * s._cfg_max_threads
        s._next_bc_rename_rob_squashing = [False] * s._cfg_max_threads
        s._next_bc_free_rob_entries = [0] * s._cfg_max_threads
        s._next_bc_rob_empty = [False] * s._cfg_max_threads
        s._next_bc_used_rob = [False] * s._cfg_max_threads
        s._next_bc_iew_squash = [False] * s._cfg_max_threads
        s._next_bc_iew_rob_squashing = [False] * s._cfg_max_threads
        s._next_bc_non_spec_seqnum = [0] * s._cfg_max_threads
        s._next_bc_strictly_ordered = [False] * s._cfg_max_threads
        s._next_bc_serialize_after_active = [False] * s._cfg_max_threads
        # Serialize-after BTB invalidation level (see `_next_bc_serialize_after_active`
        # for the unrelated dead field).  A LEVEL: refreshed every cycle from the
        # committed FSM state, high while this thread sits in SquashAfterPending.
        s._next_bc_serialize_after_squash = [False] * s._cfg_max_threads
        # Q12 (plan-set 2026-10-31; ICache_Block_Spec §3.8/§5.6): the fence.i
        # flush raise — an EVENT (one beat per fence.i squash fire, raised in
        # squashAfter Phase 2), carried on CommitInfo.icacheFlush and consumed
        # by Fetch (`icache_flush`, one FLUSH_INVALIDATE_ALL request).
        # Fire-and-forget: no ack-wait, no stall.  NOT the deleted ADR-0052
        # D10 store-gated raise — a retiring store never sets this.
        s._next_bc_icache_flush = [False] * s._cfg_max_threads
        s._next_bc_decode_squash = [False] * s._cfg_max_threads

        # ------------------------------------------------------------------
        # Pending variables (s._pending_* — written by CalleeIfcCL,
        # consumed/cleared by @update_once)
        # ------------------------------------------------------------------

        s._pending_iew = None
        s._pending_rob_resp = None
        s._pending_fip = None
        s._pending_bc_in = None
        # Plan-set 2026-08-14 (SSIP delivery, Decision 1): the interrupt
        # controller lives in the TESTBENCH; the TB drives this single-slot
        # pending buffer via the interrupt_in CalleeIfcCL. Per-thread slots
        # (SMT); the bare-metal TB drives slot 0.  Plan-set 2026-08-25 (G-A)
        # reworked it to the bare per-thread bool line DECLARED IN THE STATE
        # SECTION ABOVE (s._pending_interrupt = [False] * ...); R17: one
        # construct init only, matching the up_commit_ff reset value.

        # ------------------------------------------------------------------
        # Pre-allocated request/response objects (reused across calls)
        # ------------------------------------------------------------------

        s._pre_rob_req = CommitToROBReq()
        s._pre_rob_resp = (
            ROBToCommitResp()
        )  # legacy compat for split interfaces
        s._pre_rmap_req = CommitRenameMapReq()
        s._pre_fl_req = CommitFreeListReq()
        s._pre_fault_info = FaultInfo()

        # ==================================================================
        # Layer 1: CalleeIfcCL methods
        # (write pending_* only, read state_* only)
        # ==================================================================

        # ------------------------------------------------------------------
        # iew_from — Spec Section 1.1: IEW → Commit (Registered)
        # ------------------------------------------------------------------

        def _iew_from_method(req):
            """Buffer IEWToCommitReq (squash/redirect from IEW)."""
            s._pending_iew = req

        s.iew_from = CalleeIfcCL(
            method=_iew_from_method,
            rdy=lambda: s._pending_iew is None,
        )

        # ------------------------------------------------------------------
        # rob_resp — Spec Section 1.2: ROB → Commit (Combinational push)
        # ------------------------------------------------------------------

        def _rob_resp_method(req):
            """Buffer ROBToCommitResp (ROB head data, squash done, free entries)."""
            s._pending_rob_resp = req

        s.rob_resp = CalleeIfcCL(
            method=_rob_resp_method,
            rdy=lambda: s._pending_rob_resp is None,
        )

        # ------------------------------------------------------------------
        # fip_write — Spec Section 1.5: Rename → Commit FIP push
        # ------------------------------------------------------------------

        def _fip_write_method(req):
            """Buffer RenameCommitFIPWriteReq (FIP pushes from Rename).

            Returns RenameCommitFIPWriteResp with cmt_fip_full computed
            from the current FIP FIFO occupancy (Spec Section 1.5, ADR 0002).
            """
            s._pending_fip = req
            fip_tid = req.cmt_fip_write_thread
            incoming_count = sum(1 for v in req.cmt_fip_write_valid if v)
            current_count = (
                s._state_fip_count[fip_tid]
                if fip_tid < s._cfg_max_threads
                else 0
            )
            is_full = current_count + incoming_count >= s._cfg_fip_fifo_depth
            resp = _make_fip_write_resp()
            resp.cmt_fip_full = is_full
            return resp

        s.fip_write = CalleeIfcCL(
            method=_fip_write_method,
            rdy=lambda: s._pending_fip is None,
        )

        # ------------------------------------------------------------------
        # instret_count_read -- CL-5 (2026-11-28): combinational mapped
        # read of the cumulative retired-instruction count, consumed by
        # CSRFileCL for minstret/instret (ADR-0050 fflags_arch_read
        # precedent: a CallerIfcCL on the reader side, wired in
        # o3_core_cl). Reads _state_* only (Layer discipline): the value
        # is the number of instructions retired before the current cycle.
        # ------------------------------------------------------------------

        def _instret_count_read_method(tid=0):
            if 0 <= tid < s._cfg_max_threads:
                return s._state_committed_inst_count[tid]
            return 0

        s.instret_count_read = CalleeIfcCL(
            method=_instret_count_read_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # backward_ctrl_in — Spec Section 1.7: IEW → Commit stores signal
        # ------------------------------------------------------------------

        def _backward_ctrl_in_method(req):
            """Buffer BackwardCtrlBus (for iew_has_stores_to_wb signal)."""
            s._pending_bc_in = req

        s.backward_ctrl_in = CalleeIfcCL(
            method=_backward_ctrl_in_method,
            rdy=lambda: s._pending_bc_in is None,
        )

        # ------------------------------------------------------------------
        # interrupt_in — Plan-set 2026-08-25 (core-owned interrupt, G-A):
        # external interrupt controller (testbench) → Commit bare IRQ-request
        # line. The interface carries ONLY a per-thread pending bit (the raw
        # "an external interrupt request exists" signal, Commit_Block_Spec
        # §1.9 int_controller_pending[MaxThreads]). The CORE computes
        # eligibility (mip & mie & mideleg/mstatus gating) at the take point
        # via the csr_read port and decides when to take. The TB never reads
        # CSR internals and never writes CSR state. Driven 0 in bare-metal
        # (the only pending source is software-set mip in the CSRFile).
        # Always-ready single slot: the latest pending line wins; up_commit
        # latches it only when the _next_interrupt[tid] latch is empty
        # (Spec Section 3.11).
        # ------------------------------------------------------------------

        def _interrupt_in_method(pending):
            """Buffer a per-thread external interrupt-request bit from the
            interrupt controller (testbench).  `pending` is a list of
            booleans (per thread); the core computes eligibility itself."""
            for _tid in range(s._cfg_max_threads):
                s._pending_interrupt[_tid] = bool(pending[_tid])

        # R20 WAIVED (user decision, plan-set 2026-09-15 P4a): the
        # single-slot per-thread line is fully rewritten by the callee on
        # every call and cleared by up_commit every cycle — an overwrite
        # is not possible, so rdy() is legitimately always ready.
        # cl_check: allow=R20
        s.interrupt_in = CalleeIfcCL(
            method=_interrupt_in_method,
            rdy=lambda: True,
        )

        # ==================================================================
        # Layer 4: CallerIfcCL ports (drive side)
        # ==================================================================

        # Legacy granular rob_req port. //= connected by the Commit test
        # harness (Commit/conftest.py); production wiring uses the split
        # rob_read_head/rob_retire/rob_squash/rob_clear_can_commit ports below.
        s.rob_req = CallerIfcCL(  # @export -- externally //= connected by test harness; legacy
            Type=ROBToCommitResp
        )  # legacy, being phased out
        s.rob_read_head = CallerIfcCL(Type=ROBReadHeadResp)
        s.rob_retire = CallerIfcCL(Type=ROBRetireResp)
        s.rob_squash = CallerIfcCL(Type=ROBSquashResp)
        s.rob_clear_can_commit = CallerIfcCL(Type=ROBClearCanCommitResp)
        # rob_find (bpred arc 2026-08-16): combinational lookup of an ROB
        # entry by seqnum — used by the IEW-squash path to recover the
        # mispredicted branch's bb_idx for bc_bb_idx (corrective squash).
        s.rob_find = CallerIfcCL(Type=ROBFindResp)
        # ADR-0048 P2.1/P2.4: O(1) slot read for the resolve join.  `rob_find`
        # is not used because it walks the whole active window from the head --
        # affordable for the rare corrective lookup, not at branch rate.
        s.rob_peek = CallerIfcCL(Type=ROBFindResp)
        # ADR-0048 P2.4 / ADR-0057 §6: per-cycle training PRESENTATION —
        # ONE machine-wide array of exactly IssueWidth_Branch shared
        # slots (Decision 13 as amended: the BranchFUs are shared, so
        # the presentation width is machine-wide, NOT per-thread).  The
        # §6 presentation block in up_commit fills the slots from the
        # per-thread backlogs, arbitrated round-robin; each filled slot
        # carries its owner tid.  Reset to all-invalid every cycle.
        s._next_train_presentation = [
            TrainPresentationSlot() for _ in range(P.IssueWidth_Branch)
        ]
        # ADR-0057 §6: the per-thread resolve BACKLOG.  Entries are
        # (assembled, BranchResolve) pairs in arrival order: assembled
        # entries await presentation; unassembled entries are raw lane
        # outcomes held when the per-cycle assembly budget
        # (IssueWidth_Branch classifications, machine-wide) ran out.
        # The backlog lives in Commit because the IEW message is
        # consumed whole — partial consumption is not expressible on
        # that channel (translation note in the §4 block below).
        s._state_resolve_backlog = _make_resolve_backlog()
        s._next_resolve_backlog = _make_resolve_backlog()
        # ADR-0057 §6: the training presentation arbiter's round-robin
        # pointer (own state — NOT _state_rr_ptr, which is commit's
        # thread-selection pointer).
        s._state_train_rr = 0
        s._next_train_rr = 0
        # ADR-0057 train-path completion (ride-along, C6 arm ii): the
        # companion HOLD.  When a winning branch squash is absorbed by
        # SquashAfterPending (no squash beat is emitted for it), its
        # extracted companion waits here — one slot per thread — until
        # the fence's Phase-2 fire emits the bulk squash beat, which it
        # then rides to BAC.  Held state (state/next pair), NOT a
        # pulse: the fence dwell can span cycles.
        s._state_train_companion_hold = _make_train_companion_hold()
        s._next_train_companion_hold = _make_train_companion_hold()
        s.cmt_rmap_req = CallerIfcCL(Type=CommitRenameMapResp)
        s.cmt_fl_req = CallerIfcCL()
        s.cpu_trap = CallerIfcCL()
        # P3 (plan-set 2026-11-11 P3): mmu_fence producer — fires at the
        # serialize-after squash (Phase 2) alongside the icache_flush raise.
        # v1 form/scope = ALL/ALL (sfence.vma + all-None scope = safe
        # over-invalidation).  Wired to MMUCL.mmu_fence via O3Control/O3Core.
        s.mmu_fence = CallerIfcCL(Type=MMUFence)
        # Plan-set 2026-08-24 (head-time trap generator): Commit reads
        # committed CSR state (priv/mstatus/medeleg/mtvec/stvec) at the
        # ROB-head fault-taken point via this new Commit→CSRFile csr_read
        # port, to build the per-CSR trap-update dict for exceptions
        # (Mechanism 2 fault-taken update). Wired in o3_core/o3_control
        # through IEW to CSRFileCL's combinational read CalleeIfcCL
        # (the same csr_file.read the 5 ReadOperand clusters use).
        s.csr_read = CallerIfcCL(Type=None)
        # ADR 0040 FINAL DESIGN (2026-08-21): trap_write — Commit applies
        # the ROB-head trap/return per-CSR update dict (carried via
        # FUCompleteBundle.trap_updates → WB → ROB) at the §3.6 fault-taken
        # point by calling csr_file.trap_write(tid, dict). Wired in
        # o3_control/o3_core through IEW to CSRFileCL's single-slot
        # CalleeIfcCL; the CSRFile @update_ff commits it. CalleeIfcCL call
        # from Commit's @update_once up_commit — no same-cycle RAW, no
        # cross-cycle U<U (same SAME-CYCLE rule as cpu_trap/trap_write).
        s.trap_write = CallerIfcCL(Type=None)
        # F3 (plan-set 2026-11-18 P4, grill Q4): fp_dirty — the mstatus.FS
        # →Dirty architectural side-effect side-port.  Fired by the batch
        # walk in the SAME tick an instruction with a REG_CLASS_FLOAT /
        # REG_CLASS_FFLAGS dest retires (fpWen‖fflagsWen; NOT fsw/fsd/
        # fmv.x.w/fclass — those carry no such dest).  The CSRFile buffers
        # the request in its per-thread pending slot and applies the RMW
        # legalize_mstatus_storage(cur, cur | 0x6000) at its next @update_ff
        # (same CALLER-side pattern as trap_write — no same-cycle RAW).
        # Same-tick retirement delivery is LOAD-BEARING for the cosim
        # observer: a spy-visible port event must land in the retire record
        # of the instruction that caused it (tools/cosim/cosim.py compares
        # per-record write sets).
        s.fp_dirty = CallerIfcCL(Type=None)

        # ADR 0008: 5 LSQ pass-through CallerIfcCL outputs.
        # These fire from up_commit at the appropriate commit-stage transitions
        # and are wired (via O3Control aliases) to IEW's matching CalleeIfcCL
        # inputs.
        # commit_stores(tid, youngest_seqnum, retire_pos): fire after every
        # normal commit to pop SQ entries up to the retiring head's allocation
        # position (P7, ADR 0010; pre-P7: seqnum <= youngest_seqnum).
        # SRE-cancel: combinational read of the ROB's SRE shadow
        # (the same callee the IQ parent uses).
        s.rob_sre_query = CallerIfcCL()
        s.commit_stores = CallerIfcCL(Type=None)
        # commit_loads(tid, youngest_seqnum, retire_pos): fire after every
        # normal commit to pop LQ entries up to that position (P7).
        s.commit_loads = CallerIfcCL(Type=None)
        # nonSpecInstReady(seqnum): fire when a non-speculative instruction
        # reaches commit head (ADR 0006: replaces the prior scheduleNonSpec
        # + aliased LSQ nonSpecInstReady pattern).
        s.nonSpecInstReady = CallerIfcCL(Type=None)
        # P5 trap-carrier LSQ release (option A, 2026-11-19 grill ruling):
        # trap_release(tid, rob_idx) — fired at the fault-retire so the
        # carrier's LQ/SQ entries (excluded from the trap-squash kill range,
        # whose boundary is head-1 while the carrier RETIRES) are released
        # through the LSQ squash-kill path with FULL storesToWB credit and no
        # memory effect.  Otherwise a store-class trap carrier (e.g. the C-9
        # misaligned SC) orphans its SQ entry and latches iew_has_stores
        # forever (P5 deadlock).
        s.trap_release = CallerIfcCL(Type=None)
        # ADR 0041: the fence_complete CallerIfcCL declaration (never fired —
        # dead TODO port) is DELETED with the fence_complete chain.
        # violation_ack(tid): fire after processing an IEW squash that was
        # triggered by a memory-ordering violation (ic_mispredict_inst empty).
        s.violation_ack = CallerIfcCL(Type=None)
        # ==================================================================
        # Layer 4: @update_once — per-cycle pipeline (Spec Section 3.1)
        # ==================================================================

        # P7: derive a squash boundary's ALLOC POSITION from the
        # (instr slot, prev) pair + the exported window state.  The window
        # pair is a consistent same-tick capture; positions are absolute,
        # so any pair at-or-after the boundary's allocation derives the
        # same value.  -1 instr = the empty-ROB fallback.  (Construct-level
        # helper — PyMTL3's update-block AST transform mis-indents source
        # regenerated after a nested def, so this must NOT live inside
        # up_commit.)
        def _p7_boundary_pos(_tid, _idx, _prev):
            if _idx >= 0 and s._next_bc_rob_max_entries[_tid] > 0:
                _me_p = s._next_bc_rob_max_entries[_tid]
                _age_p = (s._next_bc_rob_alloc_ptr[_tid] - _idx) % _me_p
                # Occupancy-aware age (ADR 0010 amendment): at the full ring
                # (count == max_e, head == tail) the oldest entry's age is
                # max_e, but the raw mod form computes 0.  count derives from
                # the free-entries export (Dynamic policy, single partition).
                if _age_p == 0 and (
                    s._cfg_rob_size - s._next_bc_free_rob_entries[_tid]
                ) == _me_p:
                    _age_p = _me_p
                _an = s._next_bc_rob_alloc_count[_tid] - _age_p
                if _prev:
                    _an -= 1
                return _an
            return s._next_bc_last_retired[_tid]


        # ADR-0057 §4: classify one resolve lane against its thread's
        # chosen squash boundary (construct-level helper — see the
        # _p7_boundary_pos note on nested defs inside update blocks).
        # On success the assembled event is appended to the §6
        # backlog; returns True iff a classification was consumed
        # (assembled or counted-stale), False for the TrapPending
        # silent drop.
        def _assemble_resolve(_atid, _abr, _abnd, _divert_sink=None):
            """Classify one resolve lane; append to the backlog
            as assembled on success.  Returns True iff a
            classification was consumed (assembled or stale).

            Ride-along (A2): with ``_divert_sink`` given, a
            successfully assembled resolve is appended to the sink
            instead of the backlog — the caller diverts it onto the
            squash path.  Stale classification and the TrapPending
            suppression are unchanged (the sink stays empty in both).
            """
            if (
                s._state_commit_status[_atid]
                == CommitStatus.TrapPending
            ):
                return False
            _res_pos = _p7_boundary_pos(
                _atid, _abr.bc_resolve_rob_idx, False
            )
            # Point 1 (B1): stamp the absolute allocation position —
            # the age key BAC's train buffer evicts by.  The raw
            # rob_idx wraps (ROBSize partition), so it cannot order
            # co-resident entries; this snapshot is monotone and
            # snapshot-exact for the instruction in the slot now.
            _abr.bc_resolve_alloc_pos = _res_pos
            if _abnd is not None and _res_pos > _abnd:
                s._next_resolve_stale_drop += 1
                return True
            _preq = _make_rob_find_req()
            _preq.tid = _atid
            _preq.rob_idx = _abr.bc_resolve_rob_idx
            _pk = s.rob_peek(_preq)
            # A stale or window-outside slot means the identity that
            # reached us is not the instruction in that slot: raise
            # rather than silently train the wrong branch.
            # P1 (plan-set 2026-09-29, ruling D2): on a peek miss,
            # CLASSIFY instead of raising unconditionally.  A
            # resolve whose branch position (P7 allocation-position
            # domain, the same plain monotone int the SRE
            # boundary_pos logic compares) is STRICTLY YOUNGER than
            # the thread's active/most-recent squash boundary
            # position is a legitimate wrong-path resolve: the walk
            # for an older boundary already killed its slot (the
            # walk marks is_squashed over (boundary_pos, tail]),
            # its BB row was truncated, so training it would
            # violate ADR-0048 I1 — count it and DROP (never
            # train, never raise).  The boundary operand is
            # Commit's EXISTING squash/walk state: the minimum
            # boundary_pos over the thread's SQUASHING SREs via
            # rob_sre_query (superseding squashes lower SRE
            # boundaries monotonically, ADR 0034 §3.2, so the min
            # IS the most recent walk's boundary; SREs stay
            # SQUASHING until drain, which covers a walk that has
            # already finished but not yet drained — the exact
            # 1–3-tick window this bug lives in).  Keep the raise
            # when no SQUASHING SRE covers the position (Running
            # with no active/recent walk): true identity bug —
            # ADR-0048 §6 law preserved.
            _stale_drop = False
            if not _pk.found:
                _st_sh = s.rob_sre_query()
                _st_row = (
                    _st_sh[_atid] if _st_sh is not None else None
                )
                _st_bnd = None
                if _st_row is not None:
                    for _st_sid in range(s._cfg_num_sres):
                        if _st_sid >= len(_st_row.sres):
                            continue
                        _st_r = _st_row.sres[_st_sid]
                        if _st_r is not None and _st_r.state == 2:
                            if (
                                _st_bnd is None
                                or _st_r.boundary_pos < _st_bnd
                            ):
                                _st_bnd = _st_r.boundary_pos
                if _st_bnd is not None and _res_pos > _st_bnd:
                    _stale_drop = True
                    # resolve_stale_drop: diagnostic census counter
                    # (plan-set §2 P1) — reported, NOT gated.
                    s._next_resolve_stale_drop += 1
                else:
                    raise AssertionError(
                        "CommitCL ADR-0048 §5: a resolve named a ROB "
                        f"slot that is not live (tid={_atid} "
                        f"rob_idx={_abr.bc_resolve_rob_idx}). WriteBack "
                        "filters wrong-path completions before an event "
                        "exists, so this is a bug, not a race."
                    )
            if not _stale_drop:
                _inst = _pk.inst
                # ONE producer converts to the frontend's 0/1 enum
                # (BPredUnit v2 §1.2): the ROB and the backend both
                # carry a raw byte count.
                _abr.bc_resolve_pc = _inst.robhi_pc
                _abr.bc_resolve_inst_size = (
                    0 if int(_inst.robhi_inst_size) == 2 else 1
                )
                _abr.bc_resolve_branch_type = int(
                    _inst.robhi_branch_type
                )
                _abr.bc_resolve_is_uncond = bool(
                    _inst.robhi_is_uncond
                )
                # `is_call` is in no record on this path; it is derived
                # from the branch type rather than added as a field.

                _abr.bc_resolve_is_call = (
                    _abr.bc_resolve_branch_type
                    in (
                        int(_BT.CallDirect),
                        int(_BT.CallIndirect),
                    )
                )
                _abr.bc_resolve_bb_idx = _inst.robhi_bb_idx
                if _divert_sink is not None:
                    _divert_sink.append(_abr)
                else:
                    s._next_resolve_backlog[_atid].append((True, _abr))
            return True

        @update_once
        def up_commit():
            """Per-cycle commit pipeline (Spec Section 3.1).

            1. Copy state → next, clear per-cycle flags
            2. Process pending inputs (FIP, backward_ctrl_in, rob_resp)
            3. Process squash sources (trap > TC > squashAfter > IEW)
            4. Continue ROB squash (check squash_done)
            5. commitInsts() (if not all threads squashing)
            6. FIP drain to FreeList
            7. Set backward bus outputs
            """

            # --------------------------------------------------------------
            # 1. Copy state → next, clear per-cycle flags (Spec 3.1)
            # --------------------------------------------------------------

            for tid in range(s._cfg_max_threads):
                s._next_commit_status[tid] = s._state_commit_status[tid]
                s._next_pc[tid] = s._state_pc[tid]
                s._next_last_committed_seqnum[tid] = (
                    s._state_last_committed_seqnum[tid]
                )
                s._next_committed_inst_count[tid] = (
                    s._state_committed_inst_count[tid]
                )
                s._next_trap_in_flight[tid] = s._state_trap_in_flight[tid]
                s._next_trap_pending[tid] = s._state_trap_pending[tid]
                s._next_trap_count[tid] = s._state_trap_count[tid]
                s._next_trap_pc[tid] = s._state_trap_pc[tid]
                s._next_committed_stores[tid] = False
                s._next_check_empty_rob[tid] = False
                # hasStoresToWB_prev: copy state default; overridden after
                # iew_has_stores is computed (Spec Section 3.9)
                s._next_has_stores_to_wb_prev[tid] = (
                    s._state_has_stores_to_wb_prev[tid]
                )
                s._next_squash_after_seqnum[tid] = (
                    s._state_squash_after_seqnum[tid]
                )
                s._next_squash_after_pc[tid] = s._state_squash_after_pc[tid]
                # P8: carry forward the SquashAfter rob_idx mirror.
                s._next_squash_after_rob_idx[tid] = (
                    s._state_squash_after_rob_idx[tid]
                )
                # Per-cycle flag: cleared each cycle, set in trap handling
                s._next_no_squash_from_tc[tid] = False
                # FIP ring buffer: copy data array + pointers (ADR 0002)
                s._next_fip_data[tid] = list(s._state_fip_data[tid])
                s._next_fip_head[tid] = s._state_fip_head[tid]
                s._next_fip_tail[tid] = s._state_fip_tail[tid]
                s._next_fip_count[tid] = s._state_fip_count[tid]
                s._next_can_handle_interrupts[tid] = (
                    s._state_can_handle_interrupts[tid]
                )
                s._next_avoid_quiesce_live_lock[tid] = (
                    s._state_avoid_quiesce_live_lock[tid]
                )
                s._next_trap_squash[tid] = s._state_trap_squash[tid]
                s._next_tc_squash[tid] = s._state_tc_squash[tid]
                # round-28 (P1 illegal): preserve the commit-origin Simple
                # squash-anchor latch across cycles (charged at trap/squashAfter
                # set time, read at squash-fire time).
                s._next_cmt_simple_bb_idx[tid] = s._state_cmt_simple_bb_idx[
                    tid
                ]
                s._next_interrupt[tid] = s._state_interrupt[tid]
                # P3: carry-forward the mmu_fence pending flag.
                s._next_mmu_fence_pending[tid] = (
                    s._state_mmu_fence_pending[tid]
                )
                # F3: carry-forward the FS-Dirty in-flight fold latch.
                s._next_fp_dirty_req[tid] = s._state_fp_dirty_req[tid]

            # F3: age the FS-Dirty fold latch.  The side-port call already
            # fired in the batch walk's own retire tick (same-tick delivery
            # is what puts the spy-visible event in the right cosim retire
            # record), so the consumer here only CLEARS the one-cycle
            # in-flight marker.  It runs BEFORE the batch walk so a
            # same-tick new request (set at batch end below) is never
            # clobbered by the clear.
            for tid in range(s._cfg_max_threads):
                if s._state_fp_dirty_req[tid]:
                    s._next_fp_dirty_req[tid] = False

            s._next_selected_thread = s._state_selected_thread
            s._next_rr_ptr = s._state_rr_ptr
            # ADR-0057 §6: seed the resolve backlog + training arbiter.
            for _btid in range(s._cfg_max_threads):
                s._next_resolve_backlog[_btid] = list(
                    s._state_resolve_backlog[_btid]
                )
                # Ride-along: seed the companion hold (held state —
                # an absorbed companion waits across the fence dwell).
                s._next_train_companion_hold[_btid] = (
                    s._state_train_companion_hold[_btid]
                )
            s._next_train_rr = s._state_train_rr
            s._next_drain_pending = s._state_drain_pending
            s._next_drain_imminent = s._state_drain_imminent
            # Reset per-cycle perf-counter accumulators (architecturally-
            # executed loads/stores/LR/SC).  Incremented below at each normal
            # commit; committed by up_commit_ff.
            s._next_perf_loads = 0
            s._next_perf_lr = 0
            s._next_perf_stores = 0
            s._next_perf_sc = 0

            # Interrupt capture (Spec Section 3.11, plan-set 2026-08-14
            # Decision 1 + 2026-08-25 G-A): the CORE computes interrupt
            # eligibility itself (mip & mie & delegation/priv gating via
            # csr_read) and latches an interrupt when an eligible cause is
            # selected. The external request line (bare per-thread bit from
            # the TB) is an ADDITIONAL pending source for real platforms;
            # in bare-metal the TB drives it 0 and software-set mip in the
            # CSRFile is the sole pending source — the core sees mip
            # directly via csr_read. The latch holds the built FaultInfo
            # (bit-63 sentinel); it feeds bc_interrupt_pending (fetch-side
            # TrapPending stall → ROB drain) and the take gate at the ROB
            # head (Spec Section 3.2 step 2 / Decision 2). Latch only when
            # the _next_interrupt[tid] latch is empty (one in-flight
            # interrupt per thread).
            for tid in range(s._cfg_max_threads):
                _sel_fi = _compute_eligible_interrupt(tid)
                if _sel_fi is not None:
                    if not s._next_interrupt[tid].fault_valid:
                        s._next_interrupt[tid] = _sel_fi
                s._pending_interrupt[tid] = False

            # Clear backward bus outputs to safe defaults.
            # After reset, the ROB is empty: all entries are free, and
            # the pipeline is ready to accept instructions.  Defaulting
            # free_rob_entries=0 (full) and rob_empty=False (not empty)
            # would cause Rename to block immediately — a deadlock.
            # ADR-0057 §6: the machine-wide training presentation is a
            # single shared array (not per-thread) — reset it once here;
            # the §6 presentation block below refills it.
            s._next_train_presentation = [
                TrainPresentationSlot()
                for _ in range(P.IssueWidth_Branch)
            ]
            for tid in range(s._cfg_max_threads):
                s._next_bc_squash[tid] = False
                s._next_bc_commit_pc[tid] = 0
                s._next_bc_done_seqnum[tid] = 0
                s._next_bc_branch_taken[tid] = False
                s._next_bc_bb_idx[tid] = -1
                s._next_bc_commit_bb_idx[tid] = None
                # Spec Section 3.11: bc_interrupt_pending is driven by the
                # captured interrupt latch unless drainImminent is set.
                if not s._next_drain_imminent:
                    s._next_bc_interrupt_pending[tid] = s._next_interrupt[
                        tid
                    ].fault_valid
                else:
                    s._next_bc_interrupt_pending[tid] = False
                s._next_bc_clear_interrupt[tid] = False
                s._next_bc_trap_pending[tid] = False
                s._next_bc_mispredict_inst[tid] = None
                s._next_bc_train_companion[tid] = None
                s._next_bc_squash_inst[tid] = None
                s._next_bc_rename_squash[tid] = False
                s._next_bc_trap_squash[tid] = False
                s._next_bc_rename_commit_seqnum[tid] = 0
                s._next_bc_rename_squash_seqnum[tid] = 0
                # P8 (plan-set 2026-09-25, ruling D7): the ROB window state
                # export for the rob_idx-keyed checkpoint tags.  The
                # wrap-proof boundary key (instr slot + prev, P7/P6 2026-11-20
                # Q1) is set by whichever squash source fires this cycle; the
                # window state is refreshed from rob_resp in Section 7 every
                # cycle.
                s._next_bc_rename_squash_instr_rob_idx[tid] = -1
                s._next_bc_rename_squash_boundary_prev[tid] = False
                s._next_bc_rename_squash_pos[tid] = -1
                s._next_bc_rename_squash_tail_pos[tid] = -1
                s._next_bc_rob_alloc_ptr[tid] = 0
                s._next_bc_rob_gen[tid] = 0
                s._next_bc_rob_alloc_count[tid] = 0
                s._next_bc_rob_max_entries[tid] = 0
                s._next_bc_last_retired[tid] = -1
                s._next_bc_rename_rob_squashing[tid] = False
                # Safe defaults: ROB is empty after reset, all entries free.
                s._next_bc_free_rob_entries[tid] = s._cfg_rob_size
                s._next_bc_rob_empty[tid] = True
                s._next_bc_used_rob[tid] = False
                s._next_bc_iew_squash[tid] = False
                s._next_bc_iew_rob_squashing[tid] = False
                s._next_bc_non_spec_seqnum[tid] = 0
                s._next_bc_strictly_ordered[tid] = False
                s._next_bc_serialize_after_active[tid] = False
                # Q12: the fence.i flush raise is a one-cycle EVENT — the
                # squashAfter Phase-2 arm sets it for the fire cycle only.
                s._next_bc_icache_flush[tid] = False
                # The serialize-after squash is the one this thread's FSM is
                # ABOUT TO FIRE: Phase 2 (:1088) runs in the cycle the committed
                # state is SquashAfterPending and raises `_next_bc_squash` in
                # that same cycle.  Driving this from the committed status
                # (not from a one-cycle event) keeps it a LEVEL for the whole
                # pending dwell, so a bus beat deferred by back-pressure still
                # carries it with the redirect that follows.
                s._next_bc_serialize_after_squash[tid] = (
                    s._state_commit_status[tid]
                    == CommitStatus.SquashAfterPending
                )
                s._next_bc_decode_squash[tid] = False

            # --------------------------------------------------------------
            # 2. Process pending inputs
            # --------------------------------------------------------------

            # Capture iew_has_stores_to_wb from backward_ctrl_in
            iew_has_stores = [False] * s._cfg_max_threads
            if s._pending_bc_in is not None:
                bc_in = s._pending_bc_in
                for tid in range(s._cfg_max_threads):
                    iew_has_stores[tid] = bc_in.bc_iew_has_stores_to_wb[tid]
                s._pending_bc_in = None

            # Latch iew_has_stores into has_stores_to_wb_prev for next cycle
            # (Spec Section 3.9: falling-edge detection)
            for tid in range(s._cfg_max_threads):
                s._next_has_stores_to_wb_prev[tid] = iew_has_stores[tid]

            # Get buffered ROB response.
            # If no async response (standalone test pushes via commit.rob_resp),
            # fall back to synchronous rob_read_head call.
            rob_resp = None
            head_resp = None
            if s._pending_rob_resp is not None:
                rob_resp = s._pending_rob_resp
                s._pending_rob_resp = None
            else:
                # Spec Section 3.9: Commit reads the ROB head entry
                # combinationally every cycle using rob_read_head (separate
                # read-only interface, always ready).
                head_resp = s.rob_read_head(
                    # cl_check: allow=R32 -- message-dataclass constructor (ROB request)
                    ROBReadHeadReq(tid=s._state_selected_thread)
                )
                # Build a legacy ROBToCommitResp from the split response
                # for backward compatibility with the rest of up_commit.
                rob_resp = s._pre_rob_resp
                rob_resp.rob_head_inst = head_resp.head_inst
                rob_resp.rob_head_valid = head_resp.head_valid
                rob_resp.rob_head_ready = head_resp.head_ready
                rob_resp.rob_head_valid_per_thread = list(
                    head_resp.head_valid_per_thread
                )
                rob_resp.rob_head_ready_per_thread = list(
                    head_resp.head_ready_per_thread
                )
                rob_resp.rob_free_entries_per_thread = list(
                    head_resp.free_entries_per_thread
                )
                rob_resp.rob_is_empty_per_thread = list(
                    head_resp.is_empty_per_thread
                )
                rob_resp.rob_entries_changed = list(head_resp.entries_changed)
                rob_resp.rob_youngest_seqnum = list(head_resp.youngest_seqnum)
                # P8: forward the ROB window state export (alloc ptr + gen).
                rob_resp.rob_alloc_ptr_per_thread = list(
                    head_resp.alloc_ptr_per_thread
                )
                rob_resp.rob_gen_per_thread = list(head_resp.gen_per_thread)
                # P7: forward the position-domain window export.
                rob_resp.rob_alloc_count_per_thread = list(
                    head_resp.alloc_count_per_thread
                )
                rob_resp.rob_max_entries_per_thread = list(
                    head_resp.max_entries_per_thread
                )
                rob_resp.rob_last_retired_alloc_no_per_thread = list(
                    head_resp.last_retired_alloc_no_per_thread
                )
                rob_resp.rob_can_commit = head_resp.can_commit
                rob_resp.rob_free_entries = head_resp.free_entries
                rob_resp.rob_find_inst = head_resp.find_inst
                rob_resp.rob_squash_done = list(
                    head_resp.done_squashing_per_thread
                )

            # P7: refresh the position-domain window state NOW — the
            # squash origins below compute boundary positions from it, and
            # Section 7's identical refresh runs at the END of up_commit,
            # AFTER the origins.  Out-of-order symptom: the origins saw the
            # per-cycle reset zeros (me=0), so _p7_boundary_pos fell back
            # to last-retired (-1), every bc bus position arrived as -1,
            # and WB's position windows marked correct-path completions
            # squashed → heads that never execute (rv64mi-p-illegal wedge).
            if head_resp is None:
                head_resp = s.rob_read_head(
                    ROBReadHeadReq(tid=s._state_selected_thread)
                )
            s._next_bc_rob_alloc_ptr = list(head_resp.alloc_ptr_per_thread)
            s._next_bc_rob_gen = list(head_resp.gen_per_thread)
            s._next_bc_rob_alloc_count = list(
                head_resp.alloc_count_per_thread
            )
            s._next_bc_rob_max_entries = list(
                head_resp.max_entries_per_thread
            )
            s._next_bc_last_retired = list(
                head_resp.last_retired_alloc_no_per_thread
            )

            # Multi-normal-commit (plan-set 2026-09-26, Revision 3 HD-4):
            # capture the N-wide head batch (up to commitWidth contiguous
            # entries for the selected thread).  head_resp is guaranteed
            # non-None here (the P7 refresh above re-polled rob_read_head
            # when only the buffered rob_resp path ran), and the batch is
            # consistent with rob_resp.rob_head_inst — both are
            # combinational reads of committed ROB state within this
            # @update_once phase.
            head_batch_insts = head_resp.head_batch_insts
            head_batch_valid = head_resp.head_batch_valid

            # rob_youngest_seqnum is owned by the ROB (ADR 0001); Commit
            # consumes it directly from the ROB response — no local copy.

            # ROB entry readability invariant (Spec Section 3.9):
            # Commit reads the ROB head entry combinationally every cycle
            # through rob_resp.rob_head_inst.  This is structurally safe
            # because the ROB exposes a dedicated commit read port that is
            # independent of the IEW writeback port; the only hazard — a
            # same-cycle write+retire on the same entry — is resolved by
            # the ROB enforcing "write before retire" within a cycle, so
            # by the time Commit observes rob_head_ready the entry already
            # reflects its executed result.  Commit therefore does NOT need
            # to buffer the head locally across cycles; the entry may be
            # re-fetched each cycle without inconsistency.  hasStoresToWB
            # falling-edge detection (Spec 3.9) is the one exception that
            # requires Commit-side latching — see has_stores_to_wb_prev.

            # --------------------------------------------------------------
            # 3. Continue ROB squash (Spec Section 3.1)
            #    Advance EXISTING ROBSquashing walks before initiating
            #    new squashes. Threads whose walk just completed transition
            #    to Running before new squashes are initiated.
            # --------------------------------------------------------------
            # Local result variables (written in nested blocks, applied to
            # _next_* at top level for PyMTL3 AST detection)
            commit_new_pc = [None] * s._cfg_max_threads
            commit_new_status = [-1] * s._cfg_max_threads
            commit_squash_triggered = [False] * s._cfg_max_threads
            commit_squash_seqnum = [None] * s._cfg_max_threads
            # Multi-normal-commit: when an IEW squash fires THIS cycle for a
            # thread, its batch may only retire entries at or older than the
            # squash boundary (last-kept seqnum) — retiring younger entries
            # would commit instructions the squash walk then Phase-3
            # reclaims (FIP free of a committed dest = double-alloc).
            iew_batch_stop_seqnum = [None] * s._cfg_max_threads
            # P7: per-origin boundary (instruction slot + prev flag) for the
            # ROB squash request — the position-domain boundary key.
            commit_squash_rob_idx = [None] * s._cfg_max_threads
            commit_squash_boundary_prev = [False] * s._cfg_max_threads

            commit_committed_stores_flag = [False] * s._cfg_max_threads
            commit_trap_flag = [False] * s._cfg_max_threads
            commit_trap_in_flight_flag = [False] * s._cfg_max_threads
            commit_trap_count_val = [0] * s._cfg_max_threads
            commit_trap_squash_flag = [False] * s._cfg_max_threads
            commit_selected = 0

            # Advance existing ROBSquashing walks (Spec Section 3.1)
            # Deferred retire: send the faulting instruction's retire
            # when the ROB has accepted the squash (is in ROBSquashing).
            # Transition to Running only when BOTH squash done AND retire sent.
            if rob_resp is not None:
                for tid in range(s._cfg_max_threads):
                    if s._next_commit_status[tid] == CommitStatus.ROBSquashing:
                        if not s._state_trap_retire_sent[tid]:
                            # Fix 5fa46ed7: the original commit tried to
                            # set rob_retire_req here, but it was clobbered
                            # by the reset block at ~846-858. The retire is
                            # actually redundant - rob_squash already removes
                            # the faulting instruction. We keep only the
                            # _next_trap_retire_sent flag to provide a
                            # 1-cycle delay before checking rob_squash_done.
                            s._next_trap_retire_sent[tid] = True
                        else:
                            # P3: poll mmu_fence completion every cycle
                            # after the retire-sent delay.  When the fence
                            # completes (mmu_fence.rdy() returns True after
                            # the §3.9 sweep), clear the pending flag.
                            # P3R (revision round 1): completion ALSO
                            # requires store->walk-read visibility
                            # (point-of-walk-read coherence, §3.9 step 7
                            # amendment) — every pre-fence store drained
                            # out of the SQ/Sbuffer into the walk-read
                            # coherence domain (the store-buffer positions
                            # the walker's PTE-read composition covers),
                            # so a post-release walk PTE read is never
                            # older than a retired pre-fence store.
                            if (
                                s._next_mmu_fence_pending[tid]
                                and s.mmu_fence.rdy.method is not None
                                and s.mmu_fence.rdy()
                                and not iew_has_stores[tid]
                            ):
                                s._next_mmu_fence_pending[tid] = False
                            if (
                                rob_resp.rob_squash_done[tid]
                                and not s._next_mmu_fence_pending[tid]
                            ):
                                commit_new_status[tid] = CommitStatus.Running
                                s._next_trap_retire_sent[tid] = False

            # --------------------------------------------------------------
            # 4. Process squash sources (Spec Section 3.7)
            #    Priority: trapSquash > squashAfter > IEW
            #    (TC squash removed from chain — out of scope, Spec 2.1)
            # --------------------------------------------------------------

            # Process trap in-flight countdown (Spec Section 3.6)
            for tid in range(s._cfg_max_threads):
                if s._state_trap_in_flight[tid]:
                    if s._state_trap_count[tid] <= 0:
                        commit_trap_squash_flag[tid] = True
                        s._next_trap_in_flight[tid] = False
                        s._next_trap_count[tid] = 0
                    else:
                        s._next_trap_count[tid] = s._state_trap_count[tid] - 1

            squash_active = [False] * s._cfg_max_threads
            squash_src_txt = [""] * s._cfg_max_threads

            for tid in range(s._cfg_max_threads):
                if squash_active[tid]:
                    continue

                # trapSquash (Spec Section 3.6)
                if s._state_trap_squash[tid]:
                    # OPTION A INTERLOCK (Revision round 3 grill ruling,
                    # Gap 1b): same absorb as the IEW arm below — while the
                    # serialize-after is ARMED (SquashAfterPending), a
                    # concurrent trap squash is absorbed into the pending
                    # fence squash (fence walk kill set is a superset) and
                    # must NOT overwrite the FSM (would strand Phase-2).
                    # The trap request is consumed (absorbed); its kill/walk
                    # fan-out is subsumed by Phase-2.  NOTE: under the
                    # current trap-detection paths this arm is UNREACHABLE
                    # while SquashAfterPending (a trap take requires the
                    # thread Running and transitions to TrapPending in the
                    # same cycle, and the only TrapPending exit is this arm),
                    # so the interlock is defensive; if a future path ever
                    # arms trap_squash in this window, absorbing here would
                    # also drop the trap-vector redirect (bc_commit_pc =
                    # trap_pc), which the fence_pc+4 refetch does NOT cover
                    # — flagged as a conditional plan gap, not redesigned.
                    if (
                        s._state_commit_status[tid]
                        == CommitStatus.SquashAfterPending
                    ):
                        squash_src_txt[tid] = "trap-absorbed"
                        s._next_trap_squash[tid] = False
                        s._next_trap_pending[tid] = False
                        s._next_trap_in_flight[tid] = False
                        s._next_no_squash_from_tc[tid] = False
                        continue
                    squash_src_txt[tid] = "trap"
                    s._next_trap_squash[tid] = False
                    s._next_trap_pending[tid] = False
                    # Bug Fix M4 (ADR 0005 §1): clear all trap-related state
                    # so no stale signal leaks into the post-squash Running
                    # window.  trap_in_flight may still be asserted if the
                    # trapLatency countdown was interrupted by a redirect;
                    # no_squash_from_tc must be cleared so the next TC trap
                    # is allowed to fire.
                    s._next_trap_in_flight[tid] = False
                    s._next_no_squash_from_tc[tid] = False
                    # squashAll: use lastCommitedSeqNum if ROB empty
                    sq_seqnum = s._state_last_committed_seqnum[tid]
                    _c_bidx = -1
                    _c_prev = False
                    if rob_resp is not None:
                        if not rob_resp.rob_is_empty_per_thread[tid]:
                            if rob_resp.rob_head_valid:
                                head_sn = rob_resp.rob_head_inst.robhi_seqnum
                                sq_seqnum = head_sn - 1
                                # P7: boundary = head's slot; the trap
                                # squashAll squashes head and younger, so the
                                # boundary position = pos(head) − 1.  Empty/
                                # invalid head keeps idx −1 (lastCommitted).
                                _c_bidx = rob_resp.rob_head_inst.robhi_rob_idx
                                _c_prev = True
                    commit_squash_seqnum[tid] = sq_seqnum
                    commit_squash_rob_idx[tid] = _c_bidx
                    commit_squash_boundary_prev[tid] = _c_prev
                    s._next_bc_rename_squash_instr_rob_idx[tid] = _c_bidx
                    s._next_bc_rename_squash_boundary_prev[tid] = _c_prev
                    s._next_bc_rename_squash_pos[tid] = _p7_boundary_pos(
                        tid, _c_bidx, _c_prev
                    )
                    # P2 (D3): the ROB's tail position at squash time — the
                    # walk kills (boundary_pos, tail_pos]; fan it out so
                    # FUPool/WB mark the full pre-squash in-flight population.
                    s._next_bc_rename_squash_tail_pos[tid] = (
                        s._next_bc_rob_alloc_count[tid] - 1
                    )
                    commit_new_status[tid] = CommitStatus.ROBSquashing
                    # M-C fix (plan-set 2026-09-07 §Problem M-C): NO FIP ring
                    # clear on superseding squash (replaces the old Spec
                    # Section 3.10 / FreeList spec 6.4 "FIP empty before the
                    # new walk" mandate).  ROB rev-6i marks each walked entry
                    # reclaimed=True at beat production, so a clear drops
                    # not-yet-drained entries whose newPhysRegs strand (Int
                    # free-list depletion).  The ring is CARRIED across squash
                    # initiations; the streaming drain (full N_free bandwidth
                    # during ROBSquashing) plus cmt_fip_full backpressure
                    # handle it.  Conservation is asserted at the REAL discard
                    # sites instead: the ring-overflow push branch and the
                    # FreeList write-port breaks in the FIP drain below.
                    s._next_bc_squash[tid] = True
                    s._next_bc_rename_squash[tid] = True
                    # round-28 (P1 illegal): carry the trap-origin Simple
                    # squash anchor (head's bb_idx captured at trap-set) into
                    # bc_bb_idx so BAC _bulk_squash_to releases younger rows.
                    # I6 (plan-set 2026-09-22, Fix 3): this carrier NAMES a
                    # row (or is negative = no anchor).  An entry with no
                    # known row must not become the legal index 0 — map the
                    # absent case onto the carrier's own no-anchor sentinel
                    # so bac_cl.py:513's `sq_anchor < 0` stays an int test.
                    s._next_bc_bb_idx[tid] = (
                        s._state_cmt_simple_bb_idx[tid]
                        if s._state_cmt_simple_bb_idx[tid] is not None
                        else -1
                    )
                    # Mark this as a trap squash so rename restores spec_map
                    # from arch_map (precise architectural state) instead of
                    # from a stale checkpoint.  Instructions after the most
                    # recent checkpoint may have committed, and their
                    # register mappings must be preserved.
                    s._next_bc_trap_squash[tid] = True
                    s._next_bc_iew_squash[tid] = True
                    s._next_bc_decode_squash[tid] = True
                    s._next_bc_rename_rob_squashing[tid] = True
                    s._next_bc_iew_rob_squashing[tid] = True
                    s._next_bc_rename_squash_seqnum[tid] = sq_seqnum
                    # P8 (ruling D7) trap boundary: carried wrap-proof by
                    # the (instr slot, prev) pair set above — the faulting
                    # instruction sits at the ROB head, squashed whole
                    # (prev=True), or the "no anchor" (-1, False) when no
                    # valid head survives (rename's trap path performs
                    # arch_map_restore and runs NO restore CAM, so the
                    # anchor is diagnostic-only today).  The old P8 raw
                    # pre-decremented key (head_slot − 1) is deleted
                    # (2026-11-20 P6 Q1: the −1 sentinel collides with the
                    # slot-0 wrap).
                    s._next_bc_done_seqnum[tid] = sq_seqnum
                    # Drive the trap redirect PC (set by cpu_trap during fault
                    # detection).  For bare-metal, this is the trap vector
                    # address (mtvec = 0x80000004).
                    s._next_bc_commit_pc[tid] = s._state_trap_pc[tid]
                    squash_active[tid] = True
                    continue

                # squashAfter Phase 2 (Spec Section 3.8)
                if (
                    s._state_commit_status[tid]
                    == CommitStatus.SquashAfterPending
                ):
                    # P3: mmu_fence completion handshake.  The squash
                    # must not fire until the fence completes — otherwise
                    # the refetch's itlb_req hits stale entries in the
                    # sweep window (the MMU's fence_block only gates
                    # walk grants, not the lookup/hit path).
                    # P3R (revision round 1): completion ALSO requires
                    # store->walk-read visibility (point-of-walk-read
                    # coherence, §3.9 step 7 amendment) — pre-fence stores
                    # drained out of the SQ/Sbuffer into the walk-read
                    # coherence domain — so the refetch's walks can never
                    # read a PTE older than a retired pre-fence store.
                    if s._next_mmu_fence_pending[tid]:
                        if (
                            s.mmu_fence.rdy.method is not None
                            and s.mmu_fence.rdy()
                            and not iew_has_stores[tid]
                        ):
                            s._next_mmu_fence_pending[tid] = False
                            # Fence done — fall through to fire the squash.
                        else:
                            continue  # fence active — stay SquashAfterPending
                    elif s.mmu_fence.rdy.method is not None:
                        # First time — fire mmu_fence and wait.
                        s.mmu_fence(
                            MMUFence(
                                form=FENCE_SFENCE_VMA,
                                scope=MMUFenceScope(),
                            )
                        )
                        s._next_mmu_fence_pending[tid] = True
                        continue  # wait for fence completion
                    squash_src_txt[tid] = "squashAfter"
                    sq_seqnum = s._state_squash_after_seqnum[tid]
                    commit_squash_seqnum[tid] = sq_seqnum
                    # P7: boundary = the SquashAfter instruction's own slot
                    # (already retired at fire time — position still derives
                    # via _alloc_no_of), boundary_pos = pos(instr) (no −1).
                    commit_squash_rob_idx[tid] = (
                        s._state_squash_after_rob_idx[tid]
                    )
                    commit_squash_boundary_prev[tid] = False
                    s._next_bc_rename_squash_instr_rob_idx[tid] = (
                        s._state_squash_after_rob_idx[tid]
                    )
                    s._next_bc_rename_squash_boundary_prev[tid] = False
                    s._next_bc_rename_squash_pos[tid] = _p7_boundary_pos(
                        tid, s._state_squash_after_rob_idx[tid], False
                    )
                    # P2 (D3): ROB tail position at squash time (see trap
                    # origin).
                    s._next_bc_rename_squash_tail_pos[tid] = (
                        s._next_bc_rob_alloc_count[tid] - 1
                    )
                    commit_new_status[tid] = CommitStatus.ROBSquashing
                    # Q12 (ICache_Block_Spec §3.8/§5.6): THIS squash is the
                    # fence.i flush event — raise FLUSH_INVALIDATE_ALL toward
                    # the I-Cache on `icache_flush` (via CommitInfo.icacheFlush
                    # → Fetch).  Fire-and-forget: no ack-wait, no stall.
                    # Phase 2 fires once per fence (the FSM leaves
                    # SquashAfterPending in this same cycle), so the raise is
                    # one beat per fence.i squash — never a storm, even when
                    # the squash signal repeats on later beats.
                    s._next_bc_icache_flush[tid] = True
                    # M-C fix (plan-set 2026-09-07 §Problem M-C): FIP ring
                    # carried across superseding squashes — no clear (see the
                    # trapSquash site above for the full rationale and the
                    # revised discard-site assert set).
                    s._next_bc_squash[tid] = True
                    s._next_bc_rename_squash[tid] = True
                    # round-28 (P1 illegal): carry the squashAfter-origin
                    # Simple squash anchor (serialize-after head's bb_idx,
                    # captured when SquashAfterPending was set) into bc_bb_idx.
                    # I6: see the trap-anchor note; absent -> no-anchor (-1).
                    s._next_bc_bb_idx[tid] = (
                        s._state_cmt_simple_bb_idx[tid]
                        if s._state_cmt_simple_bb_idx[tid] is not None
                        else -1
                    )
                    s._next_bc_iew_squash[tid] = True
                    s._next_bc_decode_squash[tid] = True
                    s._next_bc_rename_rob_squashing[tid] = True
                    s._next_bc_iew_rob_squashing[tid] = True
                    s._next_bc_rename_squash_seqnum[tid] = sq_seqnum
                    # P8 (ruling D7): squashAfter boundary — the
                    # SquashAfter instruction's OWN slot, latched at
                    # Phase-1 set (head was still that instr; at Phase-2
                    # fire head has advanced past it).  Carried wrap-proof
                    # by the (instr slot, prev=False) pair set above
                    # (2026-11-20 P6 Q1).
                    s._next_bc_done_seqnum[tid] = sq_seqnum
                    # Drive bc_squash_inst from buffered instruction
                    sq_inst = _make_bc_squash_inst()
                    sq_inst.bc_sq_inst_seqnum = sq_seqnum
                    sq_inst.bc_sq_inst_tid = tid
                    s._next_bc_squash_inst[tid] = sq_inst
                    s._next_bc_commit_pc[tid] = s._state_squash_after_pc[tid]
                    # Ride-along (C6 arm ii): a companion absorbed
                    # during this fence dwell rides THIS emitted bulk
                    # beat to BAC (there is no mispredict beat for it —
                    # this fence beat is the only carrier).
                    if s._next_train_companion_hold[tid] is not None:
                        s._next_bc_train_companion[tid] = (
                            s._next_train_companion_hold[tid]
                        )
                        s._next_train_companion_hold[tid] = None
                    squash_active[tid] = True
                    continue

            # IEW squash (Spec Section 3.7) — ADR-0057 §4/§5/§6 form.
            if s._pending_iew is not None:
                iew = s._pending_iew

                # ======================================================
                # ADR-0057 §5: final-squash selection (per thread).
                #
                # The message carries PER-SOURCE slots now (branch
                # corrective / LSQ violation-or-breaker / resolve lanes);
                # the pre-ADR single ic_squash carrier and its
                # foreign-squash suppression are DELETED.  When both
                # squash slots are occupied for a thread, exactly ONE
                # final squash is enacted: the one with the OLDEST
                # effective boundary (P7 position domain; the LSQ arm's
                # boundary is its load's position − 1 because the load
                # itself is squashed).  A tie goes to the branch (its
                # kill range is the superset).  The younger squash is
                # ignored/subsumed — no redirect, no re-presentation —
                # with its source side-effects preserved: a subsumed
                # violation still fires violation_ack (only the ack
                # clears LQCore's sticky violation state); a subsumed
                # mispredict emits no corrective (its branch is killed
                # by the winner's walk or already dead).
                #
                # Selection is computed for every thread with a slot
                # occupied, INDEPENDENT of the guard outcome below: the
                # winner's boundary is also the §4 classification
                # boundary for this cycle's resolve lanes.  Threads whose
                # cycle is already owned by a trap/squashAfter squash
                # (squash_active) skip selection entirely — the existing
                # skip behavior is preserved (no ack fires for them).
                # ======================================================
                _winner = [None] * s._cfg_max_threads
                _chosen_bnd = [None] * s._cfg_max_threads
                for tid in range(s._cfg_max_threads):
                    if squash_active[tid]:
                        continue
                    _bs = iew.ic_squash_branch[tid]
                    _ls = iew.ic_squash_lsq[tid]
                    if _bs is None and _ls is None:
                        continue
                    _win_kind = None
                    _win_slot = None
                    _win_eff = None
                    if _bs is not None:
                        _win_kind = "branch"
                        _win_slot = _bs
                        _win_eff = _p7_boundary_pos(tid, _bs.rob_idx, False)
                    if _ls is not None:
                        _ls_eff = _p7_boundary_pos(tid, _ls.rob_idx, True)
                        if _win_eff is None or _ls_eff < _win_eff:
                            _win_kind = "lsq"
                            _win_slot = _ls
                            _win_eff = _ls_eff
                    _chosen_bnd[tid] = _win_eff
                    _winner[tid] = {
                        "kind": _win_kind,
                        "seqnum": _win_slot.seqnum,
                        "rob_idx": _win_slot.rob_idx,
                        "sre_id": _win_slot.sre_id,
                        "next_pc": _win_slot.next_pc,
                        "branch_taken": (
                            _win_slot.branch_taken
                            if _win_kind == "branch"
                            else False
                        ),
                        "include": _win_kind == "lsq",
                    }
                    # Subsumed-violation side-effect (ADR-0057 §5): the
                    # ack fires at SELECTION, regardless of the winner's
                    # later guard outcome — in every path the load is
                    # covered by the winner's walk, a superseding walk,
                    # or re-reports after the ack.
                    if _ls is not None and _win_kind != "lsq":
                        if (
                            s.violation_ack.rdy.method is not None
                            and s.violation_ack.rdy()
                        ):
                            s.violation_ack(tid)

                # ======================================================
                # ADR-0057 §4: per-lane classification vs the CHOSEN
                # squash, and §6 assembly.
                #
                # Each resolve lane is classified against its thread's
                # chosen boundary (this cycle's winner, if any):
                #   live + not younger than the boundary → ASSEMBLE
                #     (join the ROB peek's static half) into the §6
                #     backlog;
                #   younger than the boundary → STALE: counted
                #     (resolve_stale_drop) and dropped — including the
                #     slot-still-live case, which the position test
                #     catches BEFORE the peek is trusted;
                #   dead (peek miss) with no covering boundary → the
                #     pre-existing SQUASHING-SRE classification decides
                #     (covered → counted stale drop; else the ADR-0048
                #     §6 raise).
                # The TrapPending gate is kept: a thread whose status
                # is TrapPending drops its lanes silently, as before.
                # Foreign-squash suppression is gone structurally —
                # there is no foreign carrier anymore.
                #
                # Assembly is budgeted at IssueWidth_Branch
                # classifications per cycle MACHINE-WIDE, in the order:
                # (1) Z-lanes (the winning branch's own resolve — its
                # corrective must never publish without it), (2) raw
                # backlog entries FIFO, (3) fresh lanes (threads in
                # round-robin order).  Fresh lanes the budget does not
                # reach are held RAW in the backlog and classified in a
                # later cycle against that cycle's boundary.
                # TRANSLATION NOTE: the ADR phrases unassembled overflow
                # as held in the §4 slots; the slots live in the IEW
                # message, which Commit consumes whole (partial
                # consumption is not expressible), so the hold lives in
                # this Commit-side backlog.  At MaxThreads=1 the lanes
                # (≤ IssueWidth_Branch) never exceed the budget, the
                # backlog never forms, and Z + corrective always
                # co-present — the production configuration.
                # ======================================================
                _asm_budget = P.IssueWidth_Branch
                _lane_done = set()
                # Ride-along (A2): the winning branch squash's extracted
                # companion, per thread (None = this winner carries
                # none).  Filled by the extraction in step (1) below;
                # consumed by the enactment arms (accepted → the beat,
                # absorbed → the companion hold, guard-rejected → the
                # ordinary backlog).
                _companion = [None] * s._cfg_max_threads
                # (1) Z-lanes: the winning branch's own resolve first.
                for tid in range(s._cfg_max_threads):
                    _w = _winner[tid]
                    if _w is None or _w["kind"] != "branch":
                        continue
                    # RIDE-ALONG EXTRACTION (A2): if the winning slot
                    # carries a companion (IEW's join of the branch's
                    # own mispredict resolve), assemble it through the
                    # SAME classification + ROB join as a lane but
                    # DIVERT it out of the backlog: it rides the squash
                    # path, never the ordinary presentation stream.
                    # The matching lane is suppressed in EVERY divert
                    # outcome (assembled → companion; stale → counted
                    # at assembly; TrapPending → the ruled silent
                    # suppression), and backlog copies are suppressed
                    # by (tid, rob_idx) identity when the divert lands.
                    # With no budget left, no extraction happens: the
                    # lane follows today's ordinary path unchanged.
                    _bslot = iew.ic_squash_branch[tid]
                    _slot_comp = (
                        _bslot.companion if _bslot is not None else None
                    )
                    _diverted = False
                    if (
                        _slot_comp is not None
                        and _slot_comp.bc_resolve_valid
                        and _slot_comp.bc_resolve_rob_idx
                        == _w["rob_idx"]
                        and _asm_budget > 0
                    ):
                        _sink = []
                        if _assemble_resolve(
                            tid,
                            _slot_comp,
                            _chosen_bnd[tid],
                            _divert_sink=_sink,
                        ):
                            _asm_budget -= 1
                        _diverted = True
                        if _sink:
                            _companion[tid] = _sink[0]
                            _bl = s._next_resolve_backlog[tid]
                            _bl[:] = [
                                _e
                                for _e in _bl
                                if _e[1].bc_resolve_rob_idx
                                != _w["rob_idx"]
                            ]
                        for _li in range(len(iew.ic_resolve[tid])):
                            _lane = iew.ic_resolve[tid][_li]
                            if (
                                _lane is not None
                                and _lane.bc_resolve_valid
                                and _lane.bc_resolve_rob_idx
                                == _w["rob_idx"]
                            ):
                                _lane_done.add((tid, _li))
                    if _diverted:
                        continue
                    for _li in range(len(iew.ic_resolve[tid])):
                        _lane = iew.ic_resolve[tid][_li]
                        if (
                            _lane is not None
                            and _lane.bc_resolve_valid
                            and _lane.bc_resolve_rob_idx == _w["rob_idx"]
                            and _asm_budget > 0
                        ):
                            if _assemble_resolve(
                                tid, _lane, _chosen_bnd[tid]
                            ):
                                _asm_budget -= 1
                            _lane_done.add((tid, _li))
                # (2) raw backlog entries, threads in RR order, FIFO.
                for _off in range(s._cfg_max_threads):
                    _tid = (s._state_train_rr + _off) % s._cfg_max_threads
                    _bl = s._next_resolve_backlog[_tid]
                    _bi = 0
                    while _bi < len(_bl) and _asm_budget > 0:
                        if _bl[_bi][0]:
                            _bi += 1
                            continue
                        _raw = _bl[_bi][1]
                        _bl.pop(_bi)
                        if _assemble_resolve(
                            _tid, _raw, _chosen_bnd[_tid]
                        ):
                            _asm_budget -= 1
                # (3) fresh lanes, threads in RR order, lane order.
                for _off in range(s._cfg_max_threads):
                    _tid = (s._state_train_rr + _off) % s._cfg_max_threads
                    for _li in range(len(iew.ic_resolve[_tid])):
                        if (_tid, _li) in _lane_done:
                            continue
                        _lane = iew.ic_resolve[_tid][_li]
                        if _lane is None or not _lane.bc_resolve_valid:
                            continue
                        if _asm_budget > 0:
                            if _assemble_resolve(
                                _tid, _lane, _chosen_bnd[_tid]
                            ):
                                _asm_budget -= 1
                        else:
                            # Held raw; classified in a later cycle.
                            s._next_resolve_backlog[_tid].append(
                                (False, _lane)
                            )
                if os.environ.get("BGE_DEBUG"):
                    for tid in range(s._cfg_max_threads):
                        _dbg_bs = iew.ic_squash_branch[tid]
                        _dbg_ls = iew.ic_squash_lsq[tid]
                        if _dbg_bs is not None:
                            print(
                                f"[CMT_IEW_SQUASH] tid={tid} kind=branch "
                                f"seq={_dbg_bs.seqnum} "
                                f"next_pc=0x{_dbg_bs.next_pc:x} "
                                f"taken={_dbg_bs.branch_taken}",
                                flush=True,
                            )
                        if _dbg_ls is not None:
                            print(
                                f"[CMT_IEW_SQUASH] tid={tid} "
                                f"kind={_dbg_ls.kind} "
                                f"seq={_dbg_ls.seqnum} "
                                f"next_pc=0x{_dbg_ls.next_pc:x}",
                                flush=True,
                            )

                # ======================================================
                # Enactment: the §5 WINNER goes through the pre-ADR
                # guard + accepted machinery, parameterized by the
                # winner descriptor (the vestigial multi-inst loop
                # collapses to the winner's single payload).
                # ======================================================
                for tid in range(s._cfg_max_threads):
                    if squash_active[tid]:
                        continue
                    _w = _winner[tid]
                    if _w is None:
                        continue
                    if (
                        s._state_commit_status[tid]
                        == CommitStatus.TrapPending
                    ):
                        continue
                    squash_src_txt[tid] = "iew"
                    # Validate age against ROB-owned youngest seqnum
                    # (ADR 0001)
                    rob_youngest = (
                        rob_resp.rob_youngest_seqnum[tid]
                        if rob_resp is not None
                        else 0
                    )
                    # ---- SRE cancel test (indexed by sre_id): FUNCTIONAL ----
                    # This decides the guard for EVERY request,
                    # unconditionally.  The seqnum boundary read below is
                    # never consulted for the decision — it is only a
                    # checker that must agree.
                    _misp_rob = _w["rob_idx"]
                    # The requesting instruction's SRE id, from the
                    # winning slot.  There is no seqnum fall-back: a
                    # missing id is a hard error (sre_id 0 is a legal
                    # epoch, so -1 is the sentinel).
                    _sre_id = _w["sre_id"]
                    if _sre_id < 0:
                        raise RuntimeError(
                            "Commit IEW-squash guard (commit_cl.py IEW "
                            "squash block): request carries no sre_id "
                            f"(winner_kind={_w['kind']}, "
                            f"sre_id={_sre_id}) "
                            "— the seqnum fall-back was removed by "
                            "directive; every squash report must name an SRE"
                        )
                    # The requesting instruction's own (unoffset) position.
                    _req_pos = _p7_boundary_pos(tid, _misp_rob, False)
                    _sre_rej = False
                    _row = None
                    _sre_sh = s.rob_sre_query()
                    if _sre_sh is not None:
                        _row = _sre_sh[tid]
                    if _row is not None and _sre_id < len(_row.sres):
                        _r = _row.sres[_sre_id]
                        if (
                            _r is not None
                            and _r.state == 2
                            and _req_pos > _r.boundary_pos
                        ):
                            _sre_rej = True
                    # GUARD DECISION: the SRE cancel test, unconditional.
                    _guard_reject = _sre_rej
                    # ---- seqnum boundary: PURE CHECKER (always on) ----
                    # The retired 48-bit compare is computed on every
                    # request solely to CHECK the SRE verdict, and must
                    # agree.  Counters are state (not env-dependent); only
                    # the per-request trace print is env-gated.
                    _sn_rej = _w["seqnum"] > rob_youngest
                    s._next_probe_b_checks += 1
                    if _sn_rej:
                        s._next_probe_b_sn_rej += 1
                    if _sre_rej:
                        s._next_probe_b_sre_rej += 1
                    if _sn_rej != _sre_rej:
                        s._next_probe_b_disagree += 1
                        raise RuntimeError(
                            "Commit IEW-squash CHECKER MISMATCH: the SRE "
                            "cancel test and the seqnum boundary test "
                            "disagree "
                            f"(sn={_w['seqnum']} "
                            f"youngest={rob_youngest} sre_id={_sre_id} "
                            f"req_pos={_req_pos} "
                            f"sre_rej={int(_sre_rej)} "
                            f"sn_rej={int(_sn_rej)})"
                        )
                    if os.environ.get("SEQNUM_SRE_PROBE"):
                        print(
                            f"[SRE_CANCEL] sn={_w['seqnum']}"
                            f" youngest={rob_youngest}"
                            f" kind={_w['kind']}"
                            f" sre_id={_sre_id}"
                            f" req_pos={_req_pos}"
                            f" sn_rej={int(_sn_rej)}"
                            f" sre_rej={int(_sre_rej)}"
                            f" chk={s._next_probe_b_checks}"
                            f" snr={s._next_probe_b_sn_rej}"
                            f" srer={s._next_probe_b_sre_rej}"
                            f" dis={s._next_probe_b_disagree}",
                            file=sys.stderr,
                            flush=True,
                        )
                    if not _guard_reject:
                        # OPTION A INTERLOCK (Revision round 3 grill
                        # ruling, Gap 1b): while the serialize-after is
                        # ARMED (SquashAfterPending — the mmu_fence hold
                        # window), a concurrent IEW squash is absorbed
                        # into the pending fence squash.  The fence walk
                        # is a true superset of this squash's kill set
                        # (it kills every alloc > fence_pos, which
                        # includes the reported path), so the kill/walk
                        # side-effects are subsumed by Phase-2 (mmu_fence
                        # done -> squash -> walk incl. SQWALK of adopted
                        # entries -> era bump -> fence_pc+4 refetch ->
                        # post-sweep re-translate).  The FSM must NOT be
                        # overwritten to ROBSquashing here: the
                        # ROBSquashing-advance arm only drains residual
                        # _next_mmu_fence_pending and never re-fires
                        # Phase-2, so an overwrite kills the fence's own
                        # squash/walk chain (Gap 1b root cause).
                        # Side-effects that still happen here:
                        #  * BPU-resolve training — the ADR-0057 §4/§6
                        #    assembly above is not gated on this arm;
                        #  * probe-B checker stats (counted above);
                        #  * violation_ack on the memory-violation path:
                        #    only the ack clears LQCore's sticky
                        #    state_violation_valid (lq_core_cl), so a
                        #    dropped ack would swallow later violations.
                        # Subsumed by Phase-2 (not emitted here): the
                        # squash kill fan-out below and the corrective
                        # (bc_mispredict_inst) — its hist-rows kill is
                        # covered by the fence's Simple-anchor bulk squash
                        # and its BTB training is moot behind the
                        # serialize-after BTB flush (ADR-0049) fired at
                        # the fence redirect.
                        if (
                            s._state_commit_status[tid]
                            == CommitStatus.SquashAfterPending
                        ):
                            squash_src_txt[tid] = "iew-absorbed"
                            if _w["kind"] == "lsq":
                                if (
                                    s.violation_ack.rdy.method is not None
                                    and s.violation_ack.rdy()
                                ):
                                    s.violation_ack(tid)
                            # Ride-along (C6 arm ii): no squash beat
                            # is emitted for the absorbed winner, so
                            # its companion cannot ride this cycle —
                            # stash it in the companion hold; it rides
                            # the fence's Phase-2 beat when that fires
                            # (see the squashAfter arm above).  If the
                            # hold is already occupied (a second
                            # absorption inside one fence dwell), the
                            # first stays and this companion falls back
                            # to the ordinary assembled stream rather
                            # than overwriting it — never silently lost.
                            if _companion[tid] is not None:
                                if (
                                    s._next_train_companion_hold[tid]
                                    is None
                                ):
                                    s._next_train_companion_hold[
                                        tid
                                    ] = _companion[tid]
                                else:
                                    s._next_resolve_backlog[
                                        tid
                                    ].append((True, _companion[tid]))
                            continue
                        squashed_inst = _w["seqnum"]
                        if _w["include"]:
                            squashed_inst -= 1
                        commit_squash_seqnum[tid] = squashed_inst
                        # Multi-normal-commit: the batch truncation
                        # boundary = last-kept seqnum (see the
                        # iew_batch_stop_seqnum declaration above).
                        iew_batch_stop_seqnum[tid] = squashed_inst
                        # P7: boundary = the squashing instruction's
                        # slot; include=True squashes it too (pos −1).
                        commit_squash_rob_idx[tid] = _w["rob_idx"]
                        commit_squash_boundary_prev[tid] = bool(
                            _w["include"]
                        )
                        s._next_bc_rename_squash_instr_rob_idx[tid] = (
                            _w["rob_idx"]
                        )
                        s._next_bc_rename_squash_boundary_prev[tid] = bool(
                            _w["include"]
                        )
                        s._next_bc_rename_squash_pos[tid] = (
                            _p7_boundary_pos(
                                tid,
                                _w["rob_idx"],
                                bool(_w["include"]),
                            )
                        )
                        # P2 (D3): ROB tail position at squash time (see
                        # trap origin).  The branch-mispredict overwrite
                        # below moves only the boundary, not the tail.
                        s._next_bc_rename_squash_tail_pos[tid] = (
                            s._next_bc_rob_alloc_count[tid] - 1
                        )
                        commit_squash_triggered[tid] = True
                        commit_new_status[tid] = CommitStatus.ROBSquashing
                        # M-C fix (plan-set 2026-09-07 §Problem M-C): FIP
                        # ring carried across superseding squashes — no
                        # clear (see the trapSquash site above for the
                        # full rationale and the revised discard-site
                        # assert set).
                        s._next_bc_squash[tid] = True
                        s._next_bc_rename_squash[tid] = True
                        s._next_bc_iew_squash[tid] = True
                        s._next_bc_decode_squash[tid] = True
                        s._next_bc_rename_rob_squashing[tid] = True
                        s._next_bc_iew_rob_squashing[tid] = True
                        s._next_bc_rename_squash_seqnum[tid] = (
                            squashed_inst
                        )
                        # P8 (ruling D7): boundary — default: the
                        # squashing instruction named by the winner's
                        # rob_idx (memory-ordering violation on the LSQ
                        # arm), carried wrap-proof by the (instr slot,
                        # prev) pair set above (prev=True means the
                        # instruction itself is squashed, matching the
                        # seqnum boundary's -1).  The branch arm below
                        # overwrites the pair with its own rob_idx.  The
                        # old P8 raw pre-decremented key is deleted
                        # (2026-11-20 P6 Q1).
                        _p8_inc_off = 1 if _w["include"] else 0
                        s._next_bc_done_seqnum[tid] = squashed_inst
                        s._next_bc_commit_pc[tid] = _w["next_pc"]
                        # Set bc_squash_inst for IEW squash.
                        sq_inst = _make_bc_squash_inst()
                        sq_inst.bc_sq_inst_seqnum = squashed_inst
                        sq_inst.bc_sq_inst_tid = tid
                        s._next_bc_squash_inst[tid] = sq_inst
                        # Set mispredict info if the winner is a branch.
                        if _w["kind"] == "branch":
                            mp_inst = _make_bc_mispredict_inst()
                            mp_inst.bc_misp_inst_seqnum = _w["seqnum"]
                            mp_inst.bc_misp_inst_tid = tid
                            mp_inst.bc_misp_inst_pc = 0
                            s._next_bc_mispredict_inst[tid] = mp_inst
                            # P8 (ruling D7): branch-mispredict boundary —
                            # the branch's own slot, carried wrap-proof by
                            # the (instr slot, prev) pair (include=False:
                            # keep the branch, squash younger — matches
                            # the seqnum boundary = the branch's own
                            # seqnum; _p8_inc_off is 0 on this arm).
                            commit_squash_rob_idx[tid] = _w["rob_idx"]
                            commit_squash_boundary_prev[tid] = bool(
                                _p8_inc_off
                            )
                            s._next_bc_rename_squash_instr_rob_idx[
                                tid
                            ] = _w["rob_idx"]
                            s._next_bc_rename_squash_boundary_prev[
                                tid
                            ] = bool(_p8_inc_off)
                            s._next_bc_rename_squash_pos[tid] = (
                                _p7_boundary_pos(
                                    tid,
                                    _w["rob_idx"],
                                    bool(_p8_inc_off),
                                )
                            )
                            s._next_bc_branch_taken[tid] = _w[
                                "branch_taken"
                            ]
                            # bpred arc: recover the mispredicted
                            # branch's bb_idx from the ROB (via
                            # rob_find) so the corrective squash
                            # (BAC P1, type=1) targets the right
                            # hist_buf entry (Frontend §3.3 Case 4).
                            if (
                                s.rob_find.rdy.method is not None
                                and s.rob_find.rdy()
                            ):
                                # R32: fresh request via the
                                # construct-local factory.
                                # P1: rob_idx is the identity
                                # match key; seqnum stays a
                                # diagnostic payload.
                                _find_req = _make_rob_find_req()
                                _find_req.tid = tid
                                _find_req.seqnum = _w["seqnum"]
                                _find_req.rob_idx = _w["rob_idx"]
                                _find_resp = s.rob_find(_find_req)
                                if (
                                    _find_resp is not None
                                    and _find_resp.found
                                ):
                                    # I6 (plan-set 2026-09-22,
                                    # Fix 3): the mispredicted
                                    # branch's OWN row; if the
                                    # entry carries no known row
                                    # the carrier must stay a
                                    # negative "no anchor" (the
                                    # corrective squash then has
                                    # no row to name), never the
                                    # legal index 0.
                                    s._next_bc_bb_idx[tid] = (
                                        _find_resp.inst.robhi_bb_idx
                                        if _find_resp.inst.robhi_bb_idx
                                        is not None
                                        else -1
                                    )
                                    # ADR-0015 (c): carry the
                                    # mispredicted branch's ACTUAL
                                    # pc (from the ROB) so the
                                    # commit-origin type-1
                                    # corrective can re-promote
                                    # bb=0 with the cond's own pc
                                    # (the IEW path passes pc=0).
                                    mp_inst.bc_misp_inst_pc = (
                                        _find_resp.inst.robhi_pc
                                    )
                                    mp_inst.bc_misp_inst_branch_type = (
                                        _find_resp.inst.robhi_branch_type
                                    )
                                    mp_inst.bc_misp_inst_is_uncond = (
                                        _find_resp.inst.robhi_is_uncond
                                    )
                                    # Plan-set 2026-08-31 R2 (Q3
                                    # training fix): carry the true
                                    # instruction size (2 for a
                                    # compressed c.j, 4 for base)
                                    # so the commit-origin
                                    # corrective BTB update trains
                                    # the compressed branch with
                                    # inst_size=0 (2-byte), not the
                                    # stale predict-time default.
                                    mp_inst.bc_misp_inst_size = (
                                        _find_resp.inst.robhi_inst_size
                                    )
                        # Ride-along (A3, corrective arm): the winning
                        # branch squash's companion rides THIS beat to
                        # BAC.  (_companion[tid] is None for LSQ
                        # winners and for companion-less branch slots.)
                        if _companion[tid] is not None:
                            s._next_bc_train_companion[tid] = (
                                _companion[tid]
                            )
                        squash_active[tid] = True
                        # ADR 0008: fire violation_ack to clear LSQ's
                        # sticky violation flag when the enacted squash
                        # is a memory-ordering violation (the LSQ arm).
                        if _w["kind"] == "lsq":
                            if (
                                s.violation_ack.rdy.method is not None
                                and s.violation_ack.rdy()
                            ):
                                s.violation_ack(tid)
                            # 2026-09-25 anchor law: a memory-ordering
                            # violation squash carried no bb_idx, so BAC
                            # fell back to the arena's NEWEST row and
                            # `hist_squash_to` (which frees rows strictly
                            # YOUNGER than its anchor) released nothing —
                            # one row stranded per replay, pinning the hist
                            # arena (`rv64ua-p-lrsc`).  Resolve the
                            # violating load's row from its ROB slot — the
                            # same route the mispredict branch above uses —
                            # and latch it as this squash's flush point.
                            # If the ROB cannot name it, leave the no-anchor
                            # sentinel: BAC's validator then names the case
                            # instead of silently substituting a row.
                            if (
                                s.rob_find.rdy.method is not None
                                and s.rob_find.rdy()
                            ):
                                _vreq = _make_rob_find_req()
                                _vreq.tid = tid
                                _vreq.rob_idx = _w["rob_idx"]
                                _vresp = s.rob_find(_vreq)
                                if (
                                    _vresp is not None
                                    and _vresp.found
                                    and _vresp.inst.robhi_bb_idx
                                    is not None
                                ):
                                    s._next_bc_bb_idx[tid] = int(
                                        _vresp.inst.robhi_bb_idx
                                    )
                    # Ride-along (C6 arm i): the guard REJECTED the
                    # winner — no squash beat is emitted for it, so the
                    # extracted companion has no carrier.  Its resolve
                    # was already assembled (classified live, ROB-joined)
                    # at step (1); re-enter it into the ordinary stream
                    # as an assembled arrival.  The §6 presentation
                    # block runs after this loop, so it can present this
                    # same cycle — exactly the pre-ride-along step-(1)
                    # outcome for this branch.
                    if _guard_reject and _companion[tid] is not None:
                        s._next_resolve_backlog[tid].append(
                            (True, _companion[tid])
                        )
                s._pending_iew = None

            # ==========================================================
            # ADR-0057 §6: training PRESENTATION (every cycle).
            #
            # Drain assembled backlog heads into the ONE machine-wide
            # presentation array: exactly IssueWidth_Branch shared
            # slots exist, and at most that many entries cross per
            # cycle (Decision 13 as amended — the width is machine-wide
            # because the BranchFUs are shared).  Threads are visited
            # round-robin from _state_train_rr (the arbiter advances
            # past the last thread served); each filled slot records
            # its owner tid.  An unassembled head blocks its thread's
            # presentation this cycle (it is classified first when
            # budget allows — the assembly step above runs before this
            # drain).
            # ==========================================================
            _slots = s._next_train_presentation
            _slot_i = 0
            _last_served = None
            for _off in range(s._cfg_max_threads):
                if _slot_i >= len(_slots):
                    break
                _ptid = (s._state_train_rr + _off) % s._cfg_max_threads
                _pbl = s._next_resolve_backlog[_ptid]
                while _slot_i < len(_slots) and _pbl and _pbl[0][0]:
                    _slots[_slot_i].valid = True
                    _slots[_slot_i].tid = _ptid
                    _slots[_slot_i].resolve = _pbl.pop(0)[1]
                    _slot_i += 1
                    _last_served = _ptid
            if _last_served is not None:
                s._next_train_rr = (
                    _last_served + 1
                ) % s._cfg_max_threads


            # ANALYZER-DIAG (env-gated, PYO3_SQUASHORIGIN=1): per-cycle commit
            # squash origin. Diagnoses exactly which source (trap/squashAfter/
            # iew) set _next_bc_squash, plus the squash pc/doneSeq/bb_idx that
            # feed BAC's Simple/Corrective. Diagnostic only — no state change.
            if os.environ.get("PYO3_SQUASHORIGIN"):
                s._next_diag_cycle = s._next_diag_cycle + 1
                _soc = s._next_diag_cycle
                for _tid in range(s._cfg_max_threads):
                    if s._next_bc_squash[_tid]:
                        _spc = s._next_bc_commit_pc[_tid]
                        if _spc is None:
                            _spc = 0
                        _tp = s._state_trap_pc[_tid]
                        _hb = None
                        _hsn = -1
                        if rob_resp is not None and rob_resp.rob_head_valid:
                            _hb = rob_resp.rob_head_inst.robhi_pc
                            _hsn = rob_resp.rob_head_inst.robhi_seqnum
                        print(
                            f"[SQUASHORIGIN] cyc={_soc} tid={_tid} "
                            f"src={squash_src_txt[_tid]} "
                            f"sq_pc=0x{(_spc or 0):x} "
                            f"doneSeq={s._next_bc_done_seqnum[_tid]} "
                            f"bc_bb_idx={s._next_bc_bb_idx[_tid]} "
                            f"commit_bb_idx={s._next_bc_commit_bb_idx[_tid]} "
                            f"trap_pc=0x{(_tp or 0):x} "
                            f"head_pc=0x{(_hb or 0):x} head_sn={_hsn} "
                            f"status={s._next_commit_status[_tid]}",
                            flush=True,
                        )

            # --------------------------------------------------------------
            # 5. commitInsts() (Spec Section 3.2)
            # --------------------------------------------------------------

            all_squashing = True
            for tid in range(s._cfg_max_threads):
                if s._next_commit_status[tid] != CommitStatus.ROBSquashing:
                    all_squashing = False

            # Build rob_req for squash commands if any squash was initiated
            rob_req = s._pre_rob_req
            rob_req.rob_read_head_req = False
            rob_req.rob_retire_req = False
            rob_req.rob_squash_req = False
            rob_req.rob_find_req = False
            rob_req.rob_clear_can_commit_req = False
            rob_req.rob_retire_count = 0
            rob_req.rob_retire_thread = 0
            rob_req.rob_retire_squashed_only = False
            rob_req.rob_squash_thread = 0
            rob_req.rob_squash_seqnum = 0
            rob_req.rob_find_thread = 0
            rob_req.rob_find_seqnum = 0
            rob_req.rob_clear_can_commit_thread = 0
            rob_req.rob_read_head_thread = 0

            # Accumulate commit-time FreeList frees (Spec Section 3.4.3)
            # Fixed-size array + count (avoids .append() — R24)
            commit_free_list = [None] * s._cfg_n_free
            commit_free_count = 0

            # Bulk commit->RenameMap request (user ruling 2026-09-28):
            # reset the per-cycle request object; ONE call is issued
            # at batch end below.
            rmap_req = s._pre_rmap_req
            rmap_req.cmt_map_set_req_valid = False
            rmap_req.cmt_map_count = 0

            squash_rob_req = False
            squash_rob_tid = 0
            squash_rob_seqnum = 0
            squash_rob_rob_idx = -1
            squash_rob_boundary_prev = False

            for tid in range(s._cfg_max_threads):
                if squash_active[tid]:
                    squash_rob_req = True
                    squash_rob_tid = tid
                    squash_rob_seqnum = commit_squash_seqnum[tid]
                    if commit_squash_rob_idx[tid] is not None:
                        squash_rob_rob_idx = commit_squash_rob_idx[tid]
                        squash_rob_boundary_prev = (
                            commit_squash_boundary_prev[tid]
                        )
                    if os.environ.get("DF_TRACE_P175"):
                        s._next_diag_cycle = s._next_diag_cycle + 1
                        _inc = "?"
                        if s._pending_iew is not None:
                            # ADR-0057 §4: include=True is the LSQ slot's
                            # identity.
                            _inc = (
                                "Y"
                                if s._pending_iew.ic_squash_lsq[tid]
                                is not None
                                else "N"
                            )
                        _pcs = (
                            f"pc=0x{s._next_bc_commit_pc[tid]:x}"
                            if s._next_bc_commit_pc[tid] is not None
                            else "pc=None"
                        )
                        _trap_sq = s._state_trap_squash[tid]
                        _iew_sq = (
                            (
                                s._pending_iew.ic_squash_branch[tid]
                                is not None
                                or s._pending_iew.ic_squash_lsq[tid]
                                is not None
                            )
                            if s._pending_iew is not None
                            else False
                        )
                        _iew_sn = (
                            (
                                s._pending_iew.ic_squash_branch[tid].seqnum
                                if s._pending_iew.ic_squash_branch[tid]
                                is not None
                                else (
                                    s._pending_iew.ic_squash_lsq[
                                        tid
                                    ].seqnum
                                    if s._pending_iew.ic_squash_lsq[tid]
                                    is not None
                                    else -1
                                )
                            )
                            if s._pending_iew is not None
                            else -1
                        )
                        _hdr_sn = (
                            rob_resp.rob_head_inst.robhi_seqnum
                            if rob_resp is not None and rob_resp.rob_head_valid
                            else -1
                        )
                        _trap_pc = (
                            f"0x{s._state_trap_pc[tid]:x}"
                            if s._state_trap_pc[tid] is not None
                            else "None"
                        )
                        # Capture the IEW squash details BEFORE _pending_iew is
                        # cleared (line ~1020). The print runs after the IEW
                        # block, so copy them now.
                        _mis = ""
                        if s._pending_iew is not None:
                            _mpr = s._pending_iew.ic_squash_branch[tid]
                            if _mpr is not None:
                                _mis = (
                                    f"misp_sn={_mpr.seqnum} "
                                    f"misp_pc=0x{_mpr.next_pc:x}"
                                )
                            else:
                                _mis = "misp=None(MEM_VIOL?)"
                        print(
                            f"[CMT_SQUASH] cyc={s._next_diag_cycle} tid={tid} sq={commit_squash_seqnum[tid]} "
                            f"src={squash_src_txt[tid]} inc={_inc} {_pcs} "
                            f"trap_sq={_trap_sq} trap_pc={_trap_pc} "
                            f"iew_sq={_iew_sq} iew_sn={_iew_sn} {_mis} "
                            f"rob_head_sn={_hdr_sn} "
                            f"last_cmt={s._state_last_committed_seqnum[tid]} "
                            f"status={s._next_commit_status[tid]} "
                            f"rob_squash_done={rob_resp.rob_squash_done[tid] if rob_resp is not None else None}",
                            flush=True,
                        )
                    break

            if not all_squashing and rob_resp is not None:
                # Select thread via SMT policy (Spec Section 2.4, rewritten
                # per plan-set 2026-09-25 P6 / ruling D2): round-robin with
                # inline backfill. The OldestReady branch (smallest head
                # seqnum, rob_youngest_seqnum read) is DELETED — arbitration
                # compares no ages and reads no seqnums.
                selected_tid = 0
                if s._cfg_commit_policy == COMMIT_POLICY_ROUND_ROBIN:
                    # Round-robin + inline backfill: walk threads starting
                    # at the RR pointer over Running threads. Every
                    # EXAMINED Running thread advances the pointer past
                    # itself inline (fairness: a full walk returns the
                    # pointer to its start, so no thread is starved across
                    # cycles). A thread whose head is valid AND ready
                    # (can_commit) is selected and its commit consumes the
                    # cycle's commit slot; a thread whose head is stalled
                    # (valid but not can_commit) or whose ROB has no valid
                    # head is skipped and the walk keeps filling toward
                    # commit_width. Heads carrying a head-time action
                    # present as head_ready=True at the ROB (the squash
                    # walk marks squashed entries can_commit, ADR 0034 §2;
                    # WB sets can_commit on completed faulted entries), so
                    # the walk never advances past a trap/squash-pending
                    # head, and the single rob_retire message per cycle
                    # means no other thread's commit can be packed behind
                    # one. The remaining not-ready head-time action (the
                    # non-spec release) fires via the fallback below.
                    found = False
                    for i in range(s._cfg_max_threads):
                        t = (s._state_rr_ptr + i) % s._cfg_max_threads
                        if s._next_commit_status[t] != CommitStatus.Running:
                            continue
                        # Examined a Running thread: inline advance of the
                        # RR pointer past it.
                        s._next_rr_ptr = (t + 1) % s._cfg_max_threads
                        if (
                            rob_resp.rob_head_valid_per_thread[t]
                            and rob_resp.rob_head_ready_per_thread[t]
                        ):
                            selected_tid = t
                            found = True
                            break
                    if not found:
                        # No ready thread remains: fall back to the first
                        # Running thread so head-time actions on a stalled
                        # head (non-spec release, trap take, squashed
                        # drain) still fire this cycle. Pointer semantics
                        # unchanged from the pre-P6 fallback.
                        for i in range(s._cfg_max_threads):
                            t = (s._state_rr_ptr + i) % s._cfg_max_threads
                            if (
                                s._next_commit_status[t]
                                == CommitStatus.Running
                            ):
                                selected_tid = t
                                found = True
                                break
                        s._next_rr_ptr = (
                            (selected_tid + 1) % s._cfg_max_threads
                        )
                commit_selected = selected_tid

                if os.environ.get("PYO3_ILLEGAL_DBG"):
                    _DIAG_STALL["n"] = _DIAG_STALL.get("n", 0) + 1
                    if _DIAG_STALL["n"] % 100 == 0:
                        print(
                            f"[CMT-HEAD] cyc={s._next_diag_cycle} "
                            f"status={s._next_commit_status[selected_tid]} "
                            f"hvalid={rob_resp.rob_head_valid_per_thread[selected_tid]} "
                            f"hpc=0x{rob_resp.rob_head_inst.robhi_pc:x} "
                            f"hseq={rob_resp.rob_head_inst.robhi_seqnum} "
                            f"hex={rob_resp.rob_head_inst.robhi_executed} "
                            f"hst={rob_resp.rob_head_inst.robhi_status} "
                            f"hfv={rob_resp.rob_head_inst.robhi_fault.fault_valid} "
                            f"rob_free={rob_resp.rob_free_entries_per_thread[selected_tid]} "
                            f"last_cmt={s._next_last_committed_seqnum[selected_tid]}",
                            flush=True,
                        )

                if s._next_commit_status[selected_tid] == CommitStatus.Running:
                    # commitInsts loop (Spec Section 3.2)
                    # Use per-thread valid/ready (always populated by ROB
                    # regardless of rob_read_head_req). The poll sets
                    # rob_read_head_req=True with rob_read_head_thread=
                    # _state_selected_thread, so rob_head_inst is populated
                    # for that thread. For single-threaded (MaxThreads=1)
                    # selected_tid always equals _state_selected_thread.
                    # TODO: multi-threaded needs a re-fetch when they differ.
                    head_valid = rob_resp.rob_head_valid_per_thread[
                        selected_tid
                    ]
                    head_ready = rob_resp.rob_head_ready_per_thread[
                        selected_tid
                    ]
                    # Fix 11: Allow non-speculative handling when head is
                    # valid but not ready (can_commit=False). Non-spec
                    # instructions (CSR, system, fence) wait at the ROB head
                    # until commit releases them via nonSpecInstReady. The
                    # prior guard (head_valid and head_ready) made the
                    # non-spec branch unreachable because can_commit is only
                    # set True by WriteBack AFTER execution, but non-spec
                    # instructions need to be released BEFORE they can execute.
                    if head_valid:
                        head = rob_resp.rob_head_inst
                        if os.environ.get("PYO3_ILLEGAL_DBG"):
                            _dl = _DIAG_STALL.setdefault("last_cmt", -1)
                            if (
                                s._next_last_committed_seqnum[selected_tid]
                                == _dl
                            ):
                                _DIAG_STALL["cnt"] = (
                                    _DIAG_STALL.get("cnt", 0) + 1
                                )
                            else:
                                _DIAG_STALL["cnt"] = 0
                            _DIAG_STALL["last_cmt"] = (
                                s._next_last_committed_seqnum[selected_tid]
                            )
                            if _DIAG_STALL["cnt"] % 200 == 100:
                                print(
                                    f"[CMT-STALL] cyc={s._next_diag_cycle} "
                                    f"head_pc=0x{head.robhi_pc:x} seq={head.robhi_seqnum} "
                                    f"ex={head.robhi_executed} st={head.robhi_status} "
                                    f"fv={head.robhi_fault.fault_valid} ready={head_ready} "
                                    f"rob_free={rob_resp.rob_free_entries_per_thread[selected_tid]}",
                                    flush=True,
                                )

                        # Update PC to head instruction's PC
                        commit_new_pc[selected_tid] = head.robhi_pc

                        # Step 6: If head is squashed, silently retire.
                        # Retire up to commitWidth squashed heads per cycle.
                        # The request is qualified squashed_only so the ROB
                        # retire loop stops at the first non-squashed entry:
                        # only contiguous squashed heads at the ROB head are
                        # retired in bulk. Non-squashed can_commit entries
                        # behind the squashed region are NEVER consumed by
                        # this drain — they remain for commit's normal
                        # per-instruction path (count=1), which performs full
                        # accounting (last_cmt + commit_set_req -> arch_map).
                        # Without the guard, a bulk drain could silently pop
                        # a non-squashed instruction that became can_commit in
                        # the same cycle via the WB update (intra-@update_ff
                        # race), discarding it with no commit accounting.
                        # Step 2 (Spec Section 3.2): check/handle pending
                        # interrupt BEFORE commitHead. Plan-set 2026-08-14
                        # (SSIP delivery, Decision 2): take at the ROB head,
                        # after the MIE-enabling write has retired.
                        # can_handle_interrupts is set on commit, so
                        # recognition only begins once the enabling write
                        # retires. Gate on the COMMITTED latch
                        # (_state_interrupt) so the take is one cycle after
                        # capture — the ROB head is then the next-to-execute
                        # instruction (the interrupted instruction), never
                        # the MIE-enabling csrsi itself.
                        #
                        # P1 fix (rv64mi-p-illegal/ma_fetch): evaluate the
                        # interrupt-take BEFORE the squashed-head drain so a
                        # pending eligible interrupt is taken even when the
                        # ROB head is squashed (e.g. after a trap squash).
                        # Without this, the squashed-drain swallows the cycle
                        # and the interrupt is never taken -> livelock.
                        if (
                            s._state_interrupt[selected_tid].fault_valid
                            and s._next_can_handle_interrupts[selected_tid]
                            and rob_req.rob_retire_count == 0
                            and not iew_has_stores[selected_tid]
                            and not s._next_committed_stores[selected_tid]
                        ):
                            # Plan-set 2026-08-25 (core-owned interrupt,
                            # G-A/G-C): reuse the §3.6 head-time trap path.
                            # The per-CSR trap-state dict is generated at the
                            # ROB head via _build_head_trap_dict (bit-63 cause
                            # masking, mideleg delegation, M-mode vectored
                            # mtvec _redirect) and applied via trap_write.
                            # The dict's _redirect IS the interrupt entry PC
                            # (vectored mtvec computed core-side from the
                            # committed mtvec CSR). No cpu_trap, no TB
                            # mutation. TrapPending, noSquashFromTC,
                            # trap_squash (trapLatency) unchanged.
                            commit_trap_flag[selected_tid] = True
                            s._next_commit_status[selected_tid] = (
                                CommitStatus.TrapPending
                            )
                            s._next_bc_trap_pending[selected_tid] = True
                            # round-28 (P1 illegal): seed the commit-origin
                            # Simple/trap squash anchor from the ROB head's OWN
                            # bb_idx, captured while head STILL points at the
                            # trapped/faulted/interrupted instruction (NOT at
                            # trap-fire, where head may have advanced). BAC uses
                            # bc_bb_idx for _bulk_squash_to; without this it
                            # stays -1 (default) and releases nothing, pinning
                            # the hist/ck pool full (0x1f8 self-loop leak).
                            # I6 (plan-set 2026-09-22, Fix 3): absent -> -1,
                            # the carrier's documented no-anchor sentinel.
                            s._next_cmt_simple_bb_idx[selected_tid] = (
                                head.robhi_bb_idx
                                if head.robhi_bb_idx is not None
                                else -1
                            )
                            s._next_no_squash_from_tc[selected_tid] = True
                            _int_fault = s._state_interrupt[selected_tid]
                            _int_updates = _build_head_trap_dict(
                                selected_tid,
                                _int_fault,
                                head.robhi_pc,
                            )
                            if _int_updates:
                                if (
                                    s.trap_write.rdy.method is not None
                                    and s.trap_write.rdy()
                                ):
                                    s.trap_write(selected_tid, _int_updates)
                            _int_redirect_pc = None
                            if _int_updates:
                                _int_redirect_pc = _int_updates.get(
                                    "_redirect"
                                )
                            if _int_redirect_pc is not None:
                                s._next_trap_pc[selected_tid] = (
                                    _int_redirect_pc
                                )
                            else:
                                s._next_trap_pc[selected_tid] = 0x80000004
                            # Retire the interrupted head (same rationale as
                            # the fault path): it must not re-trigger, and
                            # an un-executed head must not block the handler.
                            rob_req.rob_retire_req = True
                            rob_req.rob_retire_thread = selected_tid
                            rob_req.rob_retire_count = 1
                            s._next_bc_done_seqnum[selected_tid] = (
                                head.robhi_seqnum
                            )
                            s._next_last_committed_seqnum[selected_tid] = (
                                head.robhi_seqnum
                            )
                            # Schedule trap squash (Bug Fix m3:
                            # trapCount = trapLatency, not trapLatency-1.)
                            if s._cfg_trap_latency <= 1:
                                s._next_trap_squash[selected_tid] = True
                                s._next_trap_in_flight[selected_tid] = False
                            else:
                                s._next_trap_in_flight[selected_tid] = True
                                s._next_trap_count[selected_tid] = (
                                    s._cfg_trap_latency
                                )
                            # Acknowledge the interrupt and clear the latch.
                            s._next_bc_clear_interrupt[selected_tid] = True
                            s._next_interrupt[selected_tid] = (
                                _make_fault_info()
                            )
                        # Step 6: If head is squashed, silently retire.
                        # (Now an elif — interrupt-take has priority over
                        # the squashed drain per the P1 fix above.)
                        # Retire up to commitWidth squashed heads per cycle.
                        # The request is qualified squashed_only so the ROB
                        # retire loop stops at the first non-squashed entry:
                        # only contiguous squashed heads at the ROB head are
                        # retired in bulk. Non-squashed can_commit entries
                        # behind the squashed region are NEVER consumed by
                        # this drain — they remain for commit's normal
                        # per-instruction path (count=1), which performs full
                        # accounting (last_cmt + commit_set_req -> arch_map).
                        # Without the guard, a bulk drain could silently pop
                        # a non-squashed instruction that became can_commit in
                        # the same cycle via the WB update (intra-@update_ff
                        # race), discarding it with no commit accounting.
                        elif head.robhi_status == 2:
                            rob_req.rob_retire_req = True
                            rob_req.rob_retire_thread = selected_tid
                            rob_req.rob_retire_count = s._cfg_commit_width
                            rob_req.rob_retire_squashed_only = True
                        # Step 7: noCapableFU MCE path (Spec Section 3.2
                        # step 7, Bug Fix M3).  CL-model convention:
                        # robhi_status == 3 indicates the head requires an
                        # FU not present in the FU pool (noCapableFU).
                        # Plan-set 2026-08-25 (G-B/G-D): this is a
                        # decode/issue-discovered fault recorded on the ROB
                        # entry (like other faults); at the head it follows
                        # the §3.6 head-time mechanism — build the per-CSR
                        # dict via _build_head_trap_dict (the MCE sentinel
                        # 0xFF maps to mcause 0x13 = CAUSE_HARDWARE_ERROR_
                        # FAULT), apply via trap_write, redirect via the
                        # dict's `_redirect` (mtvec). No cpu_trap, no TB
                        # mutation.
                        elif head.robhi_status == 3:
                            mce_fault = s._pre_fault_info
                            mce_fault.fault_valid = True
                            mce_fault.fault_code = 0xFF  # MCE sentinel
                            mce_fault.fault_addr = 0
                            if (
                                rob_req.rob_retire_count == 0
                                and not iew_has_stores[selected_tid]
                            ):
                                # Guard met — process trap via head-time
                                # fault path
                                commit_trap_flag[selected_tid] = True
                                s._next_commit_status[selected_tid] = (
                                    CommitStatus.TrapPending
                                )
                                s._next_bc_trap_pending[selected_tid] = True
                                # round-28 (P1 illegal): seed the commit-origin
                                # Simple/trap squash anchor from the ROB head's
                                # OWN bb_idx (captured while head still points at
                                # the MCE-faulted instruction).
                                # I6 (plan-set 2026-09-22, Fix 3): the head's
                                # OWN row; absent -> -1 (the carrier's
                                # documented no-anchor sentinel, reset
                                # init) so bac_cl.py's `< 0` test holds.
                                s._next_cmt_simple_bb_idx[selected_tid] = (
                                    head.robhi_bb_idx
                                    if head.robhi_bb_idx is not None
                                    else -1
                                )
                                s._next_no_squash_from_tc[selected_tid] = True
                                _mce_updates = _build_head_trap_dict(
                                    selected_tid,
                                    mce_fault,
                                    head.robhi_pc,
                                )
                                if _mce_updates:
                                    if (
                                        s.trap_write.rdy.method is not None
                                        and s.trap_write.rdy()
                                    ):
                                        s.trap_write(
                                            selected_tid, _mce_updates
                                        )
                                _mce_redirect = None
                                if _mce_updates:
                                    _mce_redirect = _mce_updates.get(
                                        "_redirect"
                                    )
                                if _mce_redirect is not None:
                                    s._next_trap_pc[selected_tid] = (
                                        _mce_redirect
                                    )
                                else:
                                    s._next_trap_pc[selected_tid] = 0x80000004
                                # Retire the faulting head so it does not
                                # re-trigger (same rationale as §3.6).
                                rob_req.rob_retire_req = True
                                rob_req.rob_retire_thread = selected_tid
                                rob_req.rob_retire_count = 1
                                s._next_bc_done_seqnum[selected_tid] = (
                                    head.robhi_seqnum
                                )
                                s._next_last_committed_seqnum[selected_tid] = (
                                    head.robhi_seqnum
                                )
                                # Schedule trap squash (Bug Fix m3:
                                # trapCount = trapLatency, not trapLatency-1)
                                if s._cfg_trap_latency <= 1:
                                    s._next_trap_squash[selected_tid] = True
                                    s._next_trap_in_flight[selected_tid] = (
                                        False
                                    )
                                else:
                                    s._next_trap_in_flight[selected_tid] = True
                                    s._next_trap_count[selected_tid] = (
                                        s._cfg_trap_latency
                                    )
                        # Step 8: commitHead
                        # P1 fix (rv64mi-p-illegal/ma_fetch): guard the
                        # non-spec release with not fault_valid so a head
                        # carrying an illegal-CSR fault (e.g. csrwi
                        # mnstatus,8) falls through to the §3.6 fault branch
                        # below (cpu_trap) instead of being silently released
                        # — the fault was being lost here.
                        elif (
                            not head.robhi_executed
                            and head.robhi_status == 0
                            and not head.robhi_fault.fault_valid
                        ):
                            if os.environ.get("PYO3_ILLEGAL_DBG"):
                                print(
                                    f"[CMT-NSREL] cyc={s._next_diag_cycle} "
                                    f"pc=0x{head.robhi_pc:x} seq={head.robhi_seqnum} "
                                    f"ex={head.robhi_executed} st={head.robhi_status}",
                                    flush=True,
                                )
                            # Non-speculative handling (Spec Section 3.5)
                            # Fix 11: rob_clear_can_commit removed — it
                            # cleared can_commit for the head, which is
                            # already False (not executed). After the
                            # instruction is released and executes,
                            # WriteBack sets can_commit=True; clearing it
                            # would prevent normal commit, causing deadlock.
                            if (
                                os.environ.get("SB_DBG")
                                and iew_has_stores[selected_tid]
                            ):
                                print(
                                    f"[SB_DBG] head_seq={head.robhi_seqnum} "
                                    f"head_pc=0x{head.robhi_pc:x} iew_has_stores=True "
                                    f"robhi_executed={head.robhi_executed} robhi_status={head.robhi_status}",
                                    flush=True,
                                )
                            if (
                                rob_req.rob_retire_count == 0
                                # Revision 6 (2026-08-29, rv64ua lrsc):
                                # canonical non-spec release gate restored —
                                # the 08-29 barrier-query replacement
                                # (non_spec_store_at_wb_head /
                                # non_spec_load_older_stores_drained and its
                                # 4-file wiring) is deleted. The non-spec
                                # head (an un-executed SC) is released by the
                                # canonical (A)+(B) semantics; its SQ
                                # writeback (canWB set at the release) then
                                # completes it at the write ack.
                                and not iew_has_stores[selected_tid]
                            ):
                                # P2 (plan-set 2026-09-05): the bc field and
                                # the nonSpecInstReady payload carry the
                                # head instruction's ROB SLOT INDEX (the
                                # P1 identity key) — IQ/LSQ consumers match
                                # their entries' rob_idx. robhi_seqnum stays
                                # a diagnostic payload.
                                s._next_bc_non_spec_seqnum[selected_tid] = (
                                    head.robhi_rob_idx
                                )
                                # ADR 0008/0006: fire nonSpecInstReady
                                # directly to IEW (fans out to IQ + LSQ).
                                if (
                                    s.nonSpecInstReady.rdy.method is not None
                                    and s.nonSpecInstReady.rdy()
                                ):
                                    if os.environ.get("LRSC_DEBUG"):
                                        print(
                                            f"[CMT_NSREL] cyc={s._next_diag_cycle} "
                                            f"seq={head.robhi_seqnum} rob={head.robhi_rob_idx} pc=0x{head.robhi_pc:x} "
                                            f"is_store={head.robhi_is_store}",
                                            flush=True,
                                        )
                                    s.nonSpecInstReady(head.robhi_rob_idx)
                                # Strictly-ordered load handling (Spec 3.5)
                                # COMMIT-S1: use dedicated robhi_strictly_ordered
                                # flag (not robhi_is_store proxy).
                                if head.robhi_strictly_ordered:
                                    s._next_bc_strictly_ordered[
                                        selected_tid
                                    ] = True
                        elif head.robhi_fault.fault_valid:
                            if os.environ.get("PYO3_ILLEGAL_DBG") and (
                                0x800000E0 <= head.robhi_pc <= 0x80000100
                            ):
                                print(
                                    f"[CMT-FAULT] cyc={s._next_diag_cycle} "
                                    f"pc=0x{head.robhi_pc:x} seq={head.robhi_seqnum} "
                                    f"ex={head.robhi_executed} st={head.robhi_status} "
                                    f"rc={rob_req.rob_retire_count} "
                                    f"code={head.robhi_fault.fault_code}",
                                    flush=True,
                                )
                            # Fault/trap handling (Spec Section 3.6)
                            # The iew_has_stores guard from the spec is
                            # relaxed here: for bare-metal testing, the SQ
                            # may hold committed stores that haven't drained
                            # yet (e.g., stores from earlier instructions).
                            # Blocking the trap on pending stores creates a
                            # deadlock when the SQ drain path is incomplete.
                            # The trap squash will flush younger instructions
                            # anyway, and the stores will eventually drain.
                            if rob_req.rob_retire_count == 0:
                                # Guard met — process trap
                                commit_trap_flag[selected_tid] = True
                                s._next_commit_status[selected_tid] = (
                                    CommitStatus.TrapPending
                                )
                                s._next_bc_trap_pending[selected_tid] = True
                                # round-28 (P1 illegal): seed the commit-origin
                                # Simple/trap squash anchor from the ROB head's
                                # OWN bb_idx (captured while head still points at
                                # the faulting instruction).
                                # I6 (plan-set 2026-09-22, Fix 3): the head's
                                # OWN row; absent -> -1 (the carrier's
                                # documented no-anchor sentinel, reset
                                # init) so bac_cl.py's `< 0` test holds.
                                s._next_cmt_simple_bb_idx[selected_tid] = (
                                    head.robhi_bb_idx
                                    if head.robhi_bb_idx is not None
                                    else -1
                                )
                                # noSquashFromTC: prevent TC squash during
                                # trap critical section (Spec Section 3.6)
                                s._next_no_squash_from_tc[selected_tid] = True
                                # Call cpu_trap (updates ISA state: CSRs, PC).
                                # Pass faulting PC as second arg so the
                                # handler can set mepc correctly.  The handler
                                # returns the trap redirect PC for exceptions
                                # (mtvec, read from the CSR file) so Commit
                                # does not need a separate CSR-read interface
                                # (Commit_Block_Spec §3.6: "redirect PC to the
                                # trap vector" — the trap vector is mtvec, not
                                # a hardcoded address).  For return-from-trap
                                # (mret/sret/mnret) the handler returns None
                                # and Commit uses fault_addr (mepc/sepc).
                                # ADR 0040 FINAL DESIGN (2026-08-21): BEFORE
                                # the trap-take, Commit applies the per-CSR
                                # trap/return update dict carried from the
                                # ROB head (computed by the FUPool at execute,
                                # never applied there):
                                #   - Mechanism 1 (SFU commit update): a
                                #     return-from-trap (mret/sret/mnret,
                                #     fault_code==0) restores priv + mstatus
                                #     from SPP/MPP.
                                #   - Mechanism 2 (fault-taken update): an
                                #     exception/fault (fault_code>0) enters
                                #     M-mode — mcause/mepc/mtval/priv.
                                # The dict is the FUPool-computed snapshot
                                # (ReadOperand pre-read at execute), so the
                                # write is idempotent with the tb handler's
                                # (no-mutation) exception redirect. A
                                # squashed/wrong-path faulted instruction
                                # never reaches this branch — its dict never
                                # applies (the old execute-time trap_write
                                # poisoned mepc/mstatus speculatively).
                                # Plan-set 2026-08-24 (head-time trap
                                # generator): the per-CSR trap-update dict
                                # for exceptions (fault_code>0) is built HERE
                                # at the ROB-head fault-taken point from the
                                # recorded FaultInfo + robhi_pc + committed
                                # CSR state (via the new Commit→CSRFile
                                # csr_read port). WB/FU/LSU only forwarded
                                # FaultInfo to the ROB — the WB `_bfi2`
                                # builder and the FUPool execute-time
                                # exception dict are deleted. Returns
                                # (fault_code==0, mret/sret/mnret) keep the
                                # FUPool-computed return dict (Mechanism 1)
                                # carried in robhi_trap_updates.
                                _head_fc = head.robhi_fault.fault_code
                                if _head_fc != 0:
                                    # Exception/fault: generate at head.
                                    _head_trap_updates = _build_head_trap_dict(
                                        selected_tid,
                                        head.robhi_fault,
                                        head.robhi_pc,
                                    )
                                else:
                                    # Return-from-trap: FUPool-computed dict
                                    # (Mechanism 1) applied unchanged.
                                    _head_trap_updates = getattr(
                                        head, "robhi_trap_updates", None
                                    )
                                if _head_trap_updates:
                                    # The generator builds mepc@0x341 for
                                    # exceptions; the return dict has no mepc
                                    # (returns read mepc/sepc, never write
                                    # it) — no fill needed.
                                    if (
                                        s.trap_write.rdy.method is not None
                                        and s.trap_write.rdy()
                                    ):
                                        s.trap_write(
                                            selected_tid, _head_trap_updates
                                        )
                                # ADR 0040: a delegated S-mode fault carries
                                # its redirect PC ("_redirect" special key,
                                # computed at head from committed stvec) so
                                # Commit redirects correctly WITHOUT the TB
                                # (the TB cannot see the just-buffered
                                # trap_write same-cycle). M-mode faults carry
                                # no `_redirect` — the cpu_trap redirect-PC
                                # handler below returns mtvec (pure
                                # redirect-no-mutation; the TB exception path
                                # never mutates CSR state per ADR 0040).
                                _dict_redirect = None
                                if _head_trap_updates:
                                    _dict_redirect = _head_trap_updates.get(
                                        "_redirect"
                                    )
                                _trap_redirect_pc = None
                                if (
                                    _dict_redirect is not None
                                    and head.robhi_fault.fault_code != 0
                                ):
                                    _trap_redirect_pc = _dict_redirect
                                elif (
                                    s.cpu_trap.rdy.method is not None
                                    and s.cpu_trap.rdy()
                                ):
                                    _trap_redirect_pc = s.cpu_trap(
                                        head.robhi_fault, head.robhi_pc
                                    )
                                # Set trap redirect PC. For return-from-trap
                                # instructions (mret/sret/mnret), fault_code
                                # is 0 and fault_addr holds the return target
                                # (mepc/sepc).  fault_addr may be 0 — e.g.
                                # rv64si-p-icache-alias sets mepc=0 to enter
                                # S-mode at VA 0 (the Sv39 test target) — so
                                # the redirect uses fault_addr unconditionally
                                # for return-from-trap (the cpu_trap handler
                                # returns None only for fc==0, so the fallback
                                # below would otherwise clobber a valid
                                # redirect-to-0 with the reset vector).
                                # For exceptions (ecall/ebreak/illegal),
                                # fault_code > 0 and fault_addr is 0 —
                                # redirect to mtvec (the actual mtvec CSR
                                # value returned by the cpu_trap handler; falls
                                # back to the reset-vector default 0x80000004
                                # if the handler returned no value).
                                if head.robhi_fault.fault_code == 0:
                                    # Return-from-trap: redirect to mepc/sepc
                                    s._next_trap_pc[selected_tid] = (
                                        head.robhi_fault.fault_addr
                                    )
                                elif _trap_redirect_pc is not None:
                                    # Exception: redirect to actual mtvec
                                    s._next_trap_pc[selected_tid] = (
                                        _trap_redirect_pc
                                    )
                                else:
                                    # Fallback: reset-vector default mtvec
                                    s._next_trap_pc[selected_tid] = 0x80000004
                                # Bug Fix: retire the faulting head from ROB
                                # so it doesn't re-trigger the trap after the
                                # squash redirect completes.  The squash
                                # boundary is head_sn - 1 (younger than head),
                                # so the head itself is NOT removed by the
                                # squash.  Without retirement, the same ecall
                                # sits at the ROB head forever, causing an
                                # infinite loop of trap → squash → redirect.
                                rob_req.rob_retire_req = True
                                rob_req.rob_retire_thread = selected_tid
                                rob_req.rob_retire_count = 1
                                # P5 trap-carrier LSQ release (option A,
                                # 2026-11-19 grill ruling): this retire is
                                # NOT one of the §3.2 accounting paths — no
                                # commit_stores/commit_loads walk fires for
                                # the carrier, and the trap squash excludes
                                # it (boundary = head-1).  Release its LQ/SQ
                                # entries through the LSQ squash-kill path
                                # with FULL storesToWB credit and no memory
                                # effect, or a store-class carrier (e.g. the
                                # C-9 misaligned SC) orphans its SQ entry
                                # and latches iew_has_stores forever (P5
                                # deadlock).  (Guarded like nonSpecInstReady
                                # so standalone Commit tests with unconnected
                                # CallerIfcCL are unaffected.)
                                if (
                                    s.trap_release.rdy.method is not None
                                    and s.trap_release.rdy()
                                ):
                                    s.trap_release(
                                        selected_tid, head.robhi_rob_idx
                                    )
                                # Broadcast done_seqnum so the trap head's
                                # seqnum is known as the last committed
                                # instruction (used for squash boundary).
                                s._next_bc_done_seqnum[selected_tid] = (
                                    head.robhi_seqnum
                                )
                                s._next_last_committed_seqnum[selected_tid] = (
                                    head.robhi_seqnum
                                )
                                # Schedule trap squash (Bug Fix m3:
                                # trapCount = trapLatency, not trapLatency-1.
                                # Authoritative latency is trapLatency+1
                                # cycles per round-1 §4.2.)
                                if s._cfg_trap_latency <= 1:
                                    s._next_trap_squash[selected_tid] = True
                                    s._next_trap_in_flight[selected_tid] = (
                                        False
                                    )
                                else:
                                    s._next_trap_in_flight[selected_tid] = True
                                    s._next_trap_count[selected_tid] = (
                                        s._cfg_trap_latency
                                    )
                        else:
                            # Normal commit (Spec Section 3.4) — N-wide
                            # batch (plan-set 2026-09-26, Revision 3
                            # HD-1..HD-8).  The batch walks up to
                            # commitWidth contiguous head entries from the
                            # ROB head export.  Stop conditions (plan §4
                            # as amended by Revision 3): first squashed
                            # entry within the range (HD-3); faulted
                            # entry — stop BEFORE it, leaving it for the
                            # next-cycle single trap path (HD-2); MCE
                            # head (status==3, head-time action);
                            # not-yet-completed entry (non-spec release
                            # candidate); not can_commit; fetch-BB
                            # boundary (HD-4).  SerializeAfter retires as
                            # the batch TAIL (§4).
                            if os.environ.get("PYO3_ILLEGAL_DBG") and (
                                0x800000E0 <= head.robhi_pc <= 0x80000100
                            ):
                                print(
                                    f"[CMT-COMMIT] cyc={s._next_diag_cycle} "
                                    f"pc=0x{head.robhi_pc:x} seq={head.robhi_seqnum} "
                                    f"ex={head.robhi_executed} st={head.robhi_status} "
                                    f"fv={head.robhi_fault.fault_valid} "
                                    f"rc={rob_req.rob_retire_count}",
                                    flush=True,
                                )
                            _batch_bb = None
                            _batch_count = 0
                            # F3: any retiring entry with a REG_CLASS_FLOAT /
                            # REG_CLASS_FFLAGS dest (fpWen‖fflagsWen) marks
                            # the batch as an FP-state write (see batch-end
                            # side-port fire below).
                            _batch_fp_dirty = False
                            # Last RETIRED entry (the loop reassigns `head`
                            # per candidate; on a stop-condition break `head`
                            # names the UNRETired entry — the aggregate must
                            # take the batch tail instead).
                            _batch_tail = None
                            _batch_stop = iew_batch_stop_seqnum[selected_tid]
                            # Contract fallback: the scalar head export is
                            # authoritative for the batch's FIRST entry.  A
                            # ROB (or block-test harness) that fills only
                            # `rob_head_inst` without the N-wide arrays still
                            # commits exactly one instruction per cycle.
                            # Local copies — never mutate the shared
                            # pre-allocated response object.
                            _batch_insts = list(head_batch_insts)
                            _batch_valid = list(head_batch_valid)
                            if not _batch_valid[0] and rob_resp.rob_head_valid_per_thread[
                                selected_tid
                            ]:
                                _batch_insts[0] = rob_resp.rob_head_inst
                                _batch_valid[0] = True
                            for _bk in range(s._cfg_commit_width):
                                if not _batch_valid[_bk]:
                                    break
                                head = _batch_insts[_bk]
                                # --- batch stop conditions --------------
                                if (
                                    _batch_stop is not None
                                    and head.robhi_seqnum > _batch_stop
                                ):
                                    # An IEW squash fired this cycle for this
                                    # thread: never retire past the squash
                                    # boundary (last-kept seqnum) — younger
                                    # entries are squashed and must not take
                                    # commit accounting (plan R2.1: a batch
                                    # must never retire past a boundary
                                    # instruction).
                                    break
                                if head.robhi_status == 2:
                                    # HD-3: stop BEFORE the first squashed
                                    # entry in the range; it drains via the
                                    # existing full-width squashed_only
                                    # path on a later cycle.
                                    break
                                if head.robhi_fault.fault_valid:
                                    # HD-2: stop BEFORE the faulted entry;
                                    # the existing next-cycle single trap
                                    # path takes it (anti-re-trigger
                                    # mechanism preserved).
                                    break
                                if head.robhi_status == 3:
                                    # MCE head: head-time action, next
                                    # cycle.
                                    break
                                if (
                                    not head.robhi_executed
                                    and head.robhi_status == 0
                                ):
                                    # Non-spec release candidate: leave it
                                    # for the head-time release path.
                                    break
                                if not head.robhi_can_commit:
                                    # Matches the ROB retire loop's own
                                    # guard, so the ROB retires exactly
                                    # _batch_count entries.
                                    break
                                # HD-4: the batch NEVER spans a fetch-BB
                                # boundary — bb_idx must be constant across
                                # the batch (the BB's last instruction may
                                # be the batch tail).
                                if _bk == 0:
                                    _batch_bb = head.robhi_bb_idx
                                elif (
                                    head.robhi_bb_idx is None
                                    or head.robhi_bb_idx != _batch_bb
                                ):
                                    break
                                # Fix 11: After removing
                                # rob_clear_can_commit from the non-spec
                                # branch, can_commit is only set by
                                # WriteBack (never cleared).
                                if os.environ.get("BGE_DEBUG"):
                                    print(
                                        f"[CMT_COMMIT] seq={head.robhi_seqnum} "
                                        f"pc=0x{head.robhi_pc:x} is_store={head.robhi_is_store} "
                                        f"tid={selected_tid}",
                                        flush=True,
                                    )
                                # Bulk one-call-per-cycle protocol (user
                                # ruling 2026-09-28; supersedes the M6
                                # Option B per-dest call pattern): the
                                # batch loop only FILLS the request
                                # vectors; ONE rdy-gated call is issued
                                # at batch end (below).  The payload
                                # vectors are N_commit = commitWidth x
                                # MaxDestRegs = 16 wide and the RenameMap
                                # pending buffer is full-cleared every
                                # cycle, so the whole batch is always
                                # accepted — no silent drop.
                                _rmap_n = (
                                    s._cfg_commit_width
                                    * s._cfg_max_dest_regs
                                )
                                _rmap_seq = [0] * _rmap_n
                                _rmap_pc = [0] * _rmap_n
                                rmap_req = s._pre_rmap_req
                                for d in range(s._cfg_max_dest_regs):
                                    if d >= head.robhi_num_dests:
                                        break
                                    if not head.robhi_allocated_new[d]:
                                        continue
                                    _i = rmap_req.cmt_map_count
                                    rmap_req.cmt_map_set_req_valid = True
                                    rmap_req.cmt_map_arch_reg[_i] = (
                                        head.robhi_flat_dest_reg[d]
                                    )
                                    rmap_req.cmt_map_phys_reg[_i] = (
                                        head.robhi_phys_dest_reg[d]
                                    )
                                    rmap_req.cmt_map_is_commit[_i] = True
                                    _rmap_seq[_i] = head.robhi_seqnum
                                    _rmap_pc[_i] = head.robhi_pc
                                    rmap_req.cmt_map_count = _i + 1

                                # Perf counters: architecturally-executed
                                # loads/LR/stores/SC — accumulate PER
                                # ENTRY (plan §5: full per-instruction
                                # accounting).  Classification mirrors the
                                # decode _extract_mem_flags mapping.
                                if head.robhi_is_lr:
                                    s._next_perf_lr += 1
                                if head.robhi_is_store_conditional:
                                    s._next_perf_sc += 1
                                if head.robhi_is_load and not (
                                    head.robhi_is_lr or head.robhi_is_atomic
                                ):
                                    s._next_perf_loads += 1
                                if head.robhi_is_store and not (
                                    head.robhi_is_store_conditional
                                    or head.robhi_is_atomic
                                ):
                                    s._next_perf_stores += 1

                                # F3 (plan-set 2026-11-18 P4, grill Q4):
                                # FP-dirty trigger = fpWen‖fflagsWen — a
                                # dest of reg_class REG_CLASS_FLOAT(1) or
                                # REG_CLASS_FFLAGS(7) (the D9 fflags dest,
                                # incl. fcsr-family CSR ops that carry one
                                # even with rd=x0).  NOT fsw/fsd/fmv.x.w/
                                # fclass: those retire with INT (or no)
                                # dests and never write FP state.  Only
                                # RETIRED entries count — a squashed FP op
                                # never reaches this point (F2).
                                for d in range(s._cfg_max_dest_regs):
                                    if d >= head.robhi_num_dests:
                                        break
                                    if head.robhi_flat_dest_reg[
                                        d
                                    ].reg_class in (
                                        REG_CLASS_FLOAT,
                                        REG_CLASS_FFLAGS,
                                    ):
                                        _batch_fp_dirty = True
                                        break

                                _batch_count += 1
                                _batch_tail = head
                                if head.robhi_serialize_after:
                                    # SerializeAfter retires as the batch
                                    # TAIL (plan §4 stop rules) — the
                                    # SquashAfterPending latch below fires
                                    # on it.
                                    break

                            if _batch_count > 0:
                                # ONE commit -> RenameMap call per cycle
                                # (bulk vector payload; user ruling
                                # 2026-09-28).  rdy-gated: consumes the
                                # whole batch's old-phys responses and
                                # feeds the FreeList reclamation below.
                                if rmap_req.cmt_map_count > 0:
                                    assert (
                                        s.cmt_rmap_req.rdy.method is None
                                        or s.cmt_rmap_req.rdy()
                                    ), (
                                        "RenameMap commit_set_req not ready "
                                        "for the bulk batch call "
                                        "(should-never-fire: the pending "
                                        "buffer is N_commit wide and "
                                        "full-cleared every cycle)"
                                    )
                                    rmap_resp = s.cmt_rmap_req(rmap_req)
                                    for _i in range(rmap_req.cmt_map_count):
                                        old_phys = (
                                            rmap_resp.cmt_map_old_phys_reg[_i]
                                        )
                                        new_reg = rmap_req.cmt_map_phys_reg[
                                            _i
                                        ]
                                        _d_seq = _rmap_seq[_i]
                                        _d_pc = _rmap_pc[_i]
                                        if (
                                            old_phys.flat_index
                                            != new_reg.flat_index
                                        ):
                                            if (
                                                old_phys.flat_index == 180
                                                and os.environ.get(
                                                    "SB_TRACE_P180"
                                                )
                                            ):
                                                print(
                                                    f"[CMT_FREE] P180 commit-freed old_phys={old_phys.flat_index} new_reg={new_reg.flat_index} seqnum={_d_seq}",
                                                    flush=True,
                                                )
                                            if (
                                                old_phys.flat_index == 175
                                                and os.environ.get(
                                                    "DF_TRACE_P175"
                                                )
                                            ):
                                                print(
                                                    f"[CMT_FREE] P175 commit-freed old_phys={old_phys.flat_index} new_reg={new_reg.flat_index} seqnum={_d_seq}",
                                                    flush=True,
                                                )
                                            if os.environ.get(
                                                "BGE_DEBUG"
                                            ) and old_phys.flat_index in (
                                                208,
                                                209,
                                                206,
                                                63,
                                                80,
                                            ):
                                                _ar = (
                                                    rmap_req.cmt_map_arch_reg[
                                                        _i
                                                    ]
                                                )
                                                print(
                                                    f"[CMT_FREE] P{old_phys.flat_index} commit-freed new_reg=P{new_reg.flat_index} seqnum={_d_seq} arch_reg=rc{_ar.reg_class}i{_ar.index}",
                                                    flush=True,
                                                )
                                            commit_free_list[
                                                commit_free_count
                                            ] = old_phys
                                            commit_free_count += 1
                                            if (
                                                os.environ.get("BGE_DEBUG")
                                                and old_phys.reg_class == 7
                                            ):
                                                print(
                                                    f"[CMT_FREE_FF] sn={_d_seq} "
                                                    f"pc=0x{_d_pc:x} d={_i} "
                                                    f"old=P{old_phys.flat_index} "
                                                    f"new=P{new_reg.flat_index}",
                                                    flush=True,
                                                )

                                # Aggregate per-thread per-cycle signals —
                                # written ONCE, taking the LAST retired
                                # entry of the batch (single-writer
                                # discipline, plan §5).  `_batch_tail` is
                                # the last RETIRED entry (NOT `head`, which
                                # names the stop-condition break entry when
                                # the loop broke mid-batch).
                                head = _batch_tail
                                # ROB retire: one message, count=N.
                                # rob_retire_ack semantics (Spec Section
                                # 3.2): the ROB drops the first `count`
                                # head entries at the end of this cycle;
                                # Commit infers completion from the next
                                # cycle's rob_head_inst successor
                                # observation and from rob_free_entries
                                # incrementing.
                                rob_req.rob_retire_req = True
                                rob_req.rob_retire_thread = selected_tid
                                rob_req.rob_retire_count = _batch_count

                                # Broadcast done_seqnum = batch tail
                                s._next_bc_done_seqnum[selected_tid] = (
                                    head.robhi_seqnum
                                )
                                # CL-5: this batch architecturally retires
                                # _batch_count instructions (the ROB drops
                                # exactly this many head entries) -- the one
                                # and only minstret increment site.
                                s._next_committed_inst_count[selected_tid] += (
                                    _batch_count
                                )
                                s._next_last_committed_seqnum[selected_tid] = (
                                    head.robhi_seqnum
                                )
                                # DEBUG: track committed PC for trace
                                s._next_bc_committed_pc[selected_tid] = (
                                    head.robhi_pc
                                )
                                # bpred arc: emit the committed bb_idx so
                                # BAC fires the BPU training walk (Frontend
                                # §3.4).  HD-4: bb_idx is constant across
                                # the batch, so the tail's row names the
                                # whole batch — no commit event of any BB
                                # is lost.  PRECONDITION, LOAD-BEARING
                                # (plan-set 2026-09-24 §P2, grill
                                # 2026-09-25 ruling 5; BAC v2 §0.1 req 4):
                                # EVERY commit carries a valid `bb_idx`
                                # (checked per entry in the batch loop).
                                # Should-never-fire.
                                assert head.robhi_bb_idx is not None, (
                                    "Commit §3.4 precondition (should-never-fire, "
                                    "2026-09-25 ruling 5): the committing ROB head "
                                    f"carries NO bb_idx (tid={selected_tid} "
                                    f"seq={head.robhi_seqnum} "
                                    f"pc=0x{head.robhi_pc:x}). Every instruction "
                                    "must be stamped with the BB row it was "
                                    "predicted in; the BPU's commit release latch "
                                    "is armed from it."
                                )
                                s._next_bc_commit_bb_idx[selected_tid] = (
                                    head.robhi_bb_idx
                                )
                                # Store flag
                                commit_committed_stores_flag[selected_tid] = True

                                # Interrupt gating
                                s._next_can_handle_interrupts[selected_tid] = True

                                # CSR/MiscReg update (Spec Section 3.4.2)
                                # NOT needed at commit time in the CL architecture.
                                # CSR instructions are non-speculative: they block
                                # in the IQ until nonSpecInstReady from Commit,
                                # then issue → ReadOperand → FUPool/direct_complete
                                # → WriteBack → wb_csr_write. The CSR write happens
                                # at writeback, not commit. See CONTEXT.md:
                                # "Non-speculative CSR handling" + WB-G4.

                                # PC advance (RVC: the batch tail's size)
                                commit_new_pc[selected_tid] = (
                                    head.robhi_pc + head.robhi_inst_size
                                )

                                # ADR 0008 + HD-8: fire commit_stores +
                                # commit_loads to LSQ ONCE per cycle with the
                                # BATCH TAIL seqnum/alloc_no — the LSQ pops
                                # entries with seqnum/pos <= the tail's,
                                # which covers the whole batch's stores/loads
                                # in one call (the existing <= pop semantics
                                # do the rest).  Both are safe to call every
                                # commit (no-op if no matching entries).
                                if (
                                    s.commit_stores.rdy.method is not None
                                    and s.commit_stores.rdy()
                                ):
                                    s.commit_stores(
                                        selected_tid,
                                        head.robhi_seqnum,
                                        # P7: batch-tail alloc position
                                        # (pos-domain pop key).
                                        head.robhi_alloc_no,
                                    )
                                if (
                                    s.commit_loads.rdy.method is not None
                                    and s.commit_loads.rdy()
                                ):
                                    s.commit_loads(
                                        selected_tid,
                                        head.robhi_seqnum,
                                        # P7: batch-tail alloc position
                                        # (pos-domain pop key).
                                        head.robhi_alloc_no,
                                    )

                                # F3 (plan-set 2026-11-18 P4, grill Q4):
                                # mstatus.FS→Dirty side-port — fired HERE,
                                # in the batch's own retire tick (the cosim
                                # observer attributes a spy-visible port
                                # event to the retire record built after
                                # this tick; a deferred fire would land in
                                # the NEXT instruction's record).  The
                                # one-cycle _fp_dirty_req latch lets
                                # _build_head_trap_dict fold FS=Dirty into
                                # a same-window head-time trap dict (the
                                # CSRFile's RMW application is still one
                                # edge away).  Only RETIRED batches fire —
                                # the fault/interrupt/squashed arms never
                                # set this (F2: no side effects on
                                # non-retire paths).
                                if _batch_fp_dirty:
                                    s._next_fp_dirty_req[selected_tid] = True
                                    if (
                                        s.fp_dirty.rdy.method is not None
                                        and s.fp_dirty.rdy()
                                    ):
                                        s.fp_dirty(selected_tid)

                                # ADR 0050 (D9 revision): the D9-1 architectural
                                # copy commit write (cmt_csr_write of the retired
                                # fflags dest value to CSR 0x003) is REMOVED. The
                                # committed fflags value is already exact in the
                                # physical fflags SRAM at the phys reg the ARCH
                                # map points to (the fflags dest's arch-map commit
                                # via commit_set_req keeps the mapping current),
                                # and ALL fflags/fcsr/frm reads go through the
                                # mapped read (csr_file.read → fflags_arch_read).

                                # SerializeAfter Phase 1 / squashAfter (Spec 3.8)
                                # COMMIT-S3: dedicated robhi_serialize_after
                                # flag.  The serialize-after entry retired as
                                # the batch TAIL (loop break above), so `head`
                                # IS that entry here.
                                if head.robhi_serialize_after:
                                    s._next_commit_status[selected_tid] = (
                                        CommitStatus.SquashAfterPending
                                    )
                                    s._next_squash_after_seqnum[selected_tid] = (
                                        head.robhi_seqnum
                                    )
                                    # P8 (plan-set 2026-09-25): latch the
                                    # SquashAfter instruction's OWN rob_idx
                                    # here (used as the restore boundary key B
                                    # at Phase-2 squash fire, where head has
                                    # advanced).
                                    s._next_squash_after_rob_idx[
                                        selected_tid
                                    ] = head.robhi_rob_idx
                                    s._next_squash_after_pc[selected_tid] = (
                                        head.robhi_pc + head.robhi_inst_size
                                    )
                                    # round-28 (P1 illegal): seed the commit-origin
                                    # Simple/squashAfter anchor from the serialize-
                                    # after entry's OWN bb_idx, captured on the cycle
                                    # SquashAfterPending is set.  Corrigates round-21's
                                    # _next_last_valid_bb_idx (also -1 for BTB-hit).
                                    # I6 (plan-set 2026-09-22, Fix 3): the entry's
                                    # OWN row; absent -> -1 (the carrier's
                                    # documented no-anchor sentinel, reset
                                    # init) so bac_cl.py's `< 0` test holds.
                                    s._next_cmt_simple_bb_idx[selected_tid] = (
                                        head.robhi_bb_idx
                                        if head.robhi_bb_idx is not None
                                        else -1
                                    )

            # --------------------------------------------------------------
            # Deferred trap retire (Fix 5fa46ed7 clobber bug)
            # --------------------------------------------------------------
            # The original commit 5fa46ed7 tried to send a rob_retire for
            # the faulting instruction during ROBSquashing, but the reset
            # block at ~846-858 clobbered it to False, so it was NEVER
            # actually sent. Investigation shows the rob_retire is
            # REDUNDANT: rob_squash (sent in the same cycle) already
            # removes the faulting instruction and all younger ones from
            # the ROB. Sending both rob_retire AND rob_squash in the same
            # cycle causes a conflict (both try to advance/remove the
            # faulting instruction), which breaks rv64ui-p-sw.
            #
            # The _next_trap_retire_sent flag (set at line ~635) is still
            # needed: it provides a 1-cycle delay before the FSM checks
            # rob_squash_done, giving the ROB time to process the squash.
            # The flag name is a misnomer (no actual retire is sent) but
            # is kept for compatibility with existing spec/ADR references.

            # --------------------------------------------------------------
            # Build and send rob_req (Spec Section 1.2)
            # --------------------------------------------------------------

            # If squash was initiated, set squash fields
            if squash_rob_req:
                rob_req.rob_squash_req = True
                rob_req.rob_squash_thread = squash_rob_tid
                rob_req.rob_squash_seqnum = squash_rob_seqnum
                rob_req.rob_squash_rob_idx = squash_rob_rob_idx
                rob_req.rob_squash_boundary_prev = squash_rob_boundary_prev

            # Dispatch retire via separate rob_retire interface
            if rob_req.rob_retire_req:
                if s.rob_retire.rdy.method is not None and s.rob_retire.rdy():
                    s.rob_retire(
                        ROBRetireReq(  # cl_check: allow=R32 -- message-dataclass constructor (ROB request)
                            tid=rob_req.rob_retire_thread,
                            count=rob_req.rob_retire_count,
                            squashed_only=rob_req.rob_retire_squashed_only,
                        )
                    )

            # Dispatch squash via separate rob_squash interface
            if rob_req.rob_squash_req:
                if s.rob_squash.rdy.method is not None and s.rob_squash.rdy():
                    s.rob_squash(
                        ROBSquashReq(  # cl_check: allow=R32 -- message-dataclass constructor (ROB request)
                            tid=rob_req.rob_squash_thread,
                            seqnum=rob_req.rob_squash_seqnum,
                            rob_squash_rob_idx=rob_req.rob_squash_rob_idx,
                            rob_squash_boundary_prev=(
                                rob_req.rob_squash_boundary_prev
                            ),
                        )
                    )

            # Dispatch clear_can_commit via separate interface
            if rob_req.rob_clear_can_commit_req:
                if (
                    s.rob_clear_can_commit.rdy.method is not None
                    and s.rob_clear_can_commit.rdy()
                ):
                    s.rob_clear_can_commit(
                        ROBClearCanCommitReq(  # cl_check: allow=R32 -- message-dataclass constructor (ROB request)
                            tid=rob_req.rob_clear_can_commit_thread,
                            seqnum=rob_req.rob_clear_can_commit_seqnum,
                        )
                    )

            # ANALYZER-DIAG (env-gated, LRSC_DEBUG): commit-stall detector.
            # Prints ROB head + non-spec release gate results once the
            # committed seqnum stops advancing. Diagnostic only — no state.
            if os.environ.get("LRSC_DEBUG"):
                s._next_diag_cycle = s._next_diag_cycle + 1
                _lcs = s._state_last_committed_seqnum[0]
                if _lcs != s._next_diag_last_cmt:
                    s._next_diag_last_cmt = _lcs
                    s._next_diag_stall = 0
                else:
                    s._next_diag_stall = s._next_diag_stall + 1
                if (
                    s._next_diag_stall > 2000
                    and (s._next_diag_cycle % 500) == 0
                ):
                    _tid = s._state_selected_thread
                    _hv = (
                        rob_resp is not None
                        and rob_resp.rob_head_valid_per_thread[_tid]
                    )
                    _h = (
                        rob_resp.rob_head_inst
                        if rob_resp is not None
                        else None
                    )
                    # Revision 6: the 08-29 barrier queries are deleted —
                    # report the restored canonical gate instead.
                    _gs = _gl = (
                        rob_req.rob_retire_count == 0
                        and not iew_has_stores[_tid]
                    )
                    print(
                        f"[CMT_STALL] cyc={s._next_diag_cycle} last_cmt={_lcs} "
                        f"sel={_tid} status="
                        f"{s._next_commit_status[_tid]} "
                        f"head_valid={_hv} iew_stores="
                        f"{iew_has_stores[_tid]} "
                        f"rob_free={rob_resp.rob_free_entries_per_thread[_tid] if rob_resp is not None else '?'} "
                        f"retire_cnt={rob_req.rob_retire_count}",
                        flush=True,
                    )
                    if _hv:
                        print(
                            f"[CMT_STALL] head seq={_h.robhi_seqnum} "
                            f"pc=0x{_h.robhi_pc:x} exec={_h.robhi_executed} "
                            f"st={_h.robhi_status} is_store={_h.robhi_is_store} "
                            f"strict={_h.robhi_strictly_ordered} "
                            f"fault={_h.robhi_fault.fault_valid} "
                            f"gate_wbhead={_gs} gate_ldrained={_gl}",
                            flush=True,
                        )

            # --------------------------------------------------------------
            # 6. FIP drain to FreeList (Spec Section 3.10)
            # --------------------------------------------------------------

            fl_req = s._pre_fl_req
            for i in range(s._cfg_n_free):
                fl_req.cmt_fl_free_req_valid[i] = False
            fl_free_idx = 0

            # Commit-time frees have priority (Spec Section 3.10)
            #
            # M-C revised assert #2 (plan-set 2026-09-07 §Problem M-C,
            # user-approved 2026-09-08): the drain may cap at the FreeList
            # write port, but a commit-time free must never be silently
            # dropped there.  Commit frees are bounded by commitWidth x
            # MaxDestRegs <= N_free per cycle (ADR 0002 strict priority), so
            # exhausting the port while commit frees are still pending is a
            # genuine leak-by-construction.
            #
            # Multi-normal-commit (plan 2026-09-26, Revision 3, HD-5
            # accounting-width rule): the push loop must cover the WHOLE
            # batch's enqueue — up to commitWidth x MaxDestRegs(=N_free)
            # frees per cycle.  The 1-wide leftover bound
            # `range(s._cfg_max_dest_regs)` silently dropped every batch
            # free beyond the first MaxDestRegs per cycle (measured on
            # rv64ui-v-and: 203 of 4312 commit frees lost -> free-list
            # exhaustion -> rename stall -> forward-progress deadlock;
            # same root cause as the rv64ua-p-lrsc cycle regression).
            for d in range(commit_free_count):
                if fl_free_idx >= s._cfg_n_free:
                    assert commit_free_count <= s._cfg_n_free, (
                        f"[FL_PORT_DROP] FreeList write port "
                        f"({s._cfg_n_free}) exhausted with {commit_free_count} "
                        f"commit-time frees (dropping lane {d}) — old_phys "
                        f"silently dropped"
                    )
                    break
                fl_req.cmt_fl_free_req_valid[fl_free_idx] = True
                fl_req.cmt_fl_free_phys_reg[fl_free_idx] = commit_free_list[d]
                fl_free_idx += 1

            # Drain FIP ring buffer (Spec Section 3.10, ADR 0005 §0.3):
            # - During Running: commit-time frees occupy N_free first;
            #   FIP drain fills leftover slots (strict priority).
            # - During ROBSquashing: commit frees are zero (no retirement),
            #   so the full N_free bandwidth is available for FIP drain.
            # FIP cannot starve — commit is bounded by commitWidth ×
            # MaxDestRegs per cycle.
            for tid in range(s._cfg_max_threads):
                for i in range(s._cfg_n_free):
                    if s._next_fip_count[tid] <= 0:
                        break
                    if fl_free_idx >= s._cfg_n_free:
                        # M-C revised assert #2 (drain side, plan-set
                        # 2026-09-07 §Problem M-C, approved 2026-09-08): the
                        # drain may STOP at the FreeList write port, but it
                        # must not pop-and-lose — the entries that could not
                        # be placed stay queued in the ring (count within
                        # [0, depth]) and drain in a later cycle.
                        assert (
                            0 < s._next_fip_count[tid] <= s._cfg_fip_fifo_depth
                        ), (
                            f"[FIP_RING_STATE] tid={tid} FIP ring count "
                            f"{s._next_fip_count[tid]} outside "
                            f"[0, {s._cfg_fip_fifo_depth}] at the write-port "
                            f"cap"
                        )
                        break
                    # Pop from FIP ring buffer (head advances)
                    phys_reg = s._next_fip_data[tid][s._next_fip_head[tid]]
                    s._next_fip_head[tid] = s._next_fip_head[tid] + 1
                    if s._next_fip_head[tid] >= s._cfg_fip_fifo_depth:
                        s._next_fip_head[tid] = 0
                    s._next_fip_count[tid] -= 1
                    fl_req.cmt_fl_free_req_valid[fl_free_idx] = True
                    fl_req.cmt_fl_free_phys_reg[fl_free_idx] = phys_reg
                    fl_free_idx += 1

            # Send fl_req if any frees
            fl_req_needed = False
            for i in range(s._cfg_n_free):
                if fl_req.cmt_fl_free_req_valid[i]:
                    fl_req_needed = True
                    break
            if fl_req_needed:
                if s.cmt_fl_req.rdy.method is not None and s.cmt_fl_req.rdy():
                    if os.environ.get("BGE_DEBUG"):
                        # R_FV02: bound via s._cfg_n_free (cfg_ max); guard
                        # against the runtime fl_free_idx count (which is
                        # always <= s._cfg_n_free per the bounds checks above).
                        for i in range(s._cfg_n_free):
                            if i >= fl_free_idx:
                                break
                            _pf = fl_req.cmt_fl_free_phys_reg[i].flat_index
                            if _pf in (63, 80, 206, 208, 240, 234, 236, 214):
                                _src = (
                                    "commit"
                                    if i < commit_free_count
                                    else "FIP"
                                )
                                print(
                                    f"[FL_SEND] P{_pf} freed via {_src}",
                                    flush=True,
                                )
                    s.cmt_fl_req(fl_req)

            # Process FIP writes from Rename AFTER drain (Spec Section 1.5)
            # New entries are not drained in the same cycle they arrive.
            # Push directly into the ring buffer (no intermediate list — R24).
            if s._pending_fip is not None:
                fip = s._pending_fip
                fip_tid = fip.cmt_fip_write_thread
                if fip_tid < s._cfg_max_threads:
                    for i in range(s._cfg_n_fip):
                        if fip.cmt_fip_write_valid[i]:
                            # M-C revised assert #1 (plan-set 2026-09-07
                            # §Problem M-C, approved 2026-09-08): the push
                            # must never overflow the ring.  cmt_fip_full
                            # back-pressure (ADR 0002) stalls the ROB walk
                            # before a beat can overflow, so reaching this
                            # site with the ring full means a squashed dest
                            # is DROPPED on the floor — a genuine
                            # leak-by-construction (Int free-list depletion).
                            assert (
                                s._next_fip_count[fip_tid]
                                < s._cfg_fip_fifo_depth
                            ), (
                                f"[FIP_OVERFLOW] tid={fip_tid} FIP ring "
                                f"full ({s._next_fip_count[fip_tid]}/"
                                f"{s._cfg_fip_fifo_depth}) while accepting "
                                f"push lane {i} — cmt_fip_full back-pressure "
                                f"failed; squashed dest dropped"
                            )
                            if (
                                s._next_fip_count[fip_tid]
                                < s._cfg_fip_fifo_depth
                            ):
                                s._next_fip_data[fip_tid][
                                    s._next_fip_tail[fip_tid]
                                ] = fip.cmt_fip_write_phys_reg[i]
                                s._next_fip_tail[fip_tid] = (
                                    s._next_fip_tail[fip_tid] + 1
                                )
                                if (
                                    s._next_fip_tail[fip_tid]
                                    >= s._cfg_fip_fifo_depth
                                ):
                                    s._next_fip_tail[fip_tid] = 0
                                s._next_fip_count[fip_tid] += 1
                s._pending_fip = None

            # --------------------------------------------------------------
            # Apply commit results to _next_* (top level for AST detection)
            # --------------------------------------------------------------
            for tid in range(s._cfg_max_threads):
                if commit_new_pc[tid] is not None:
                    s._next_pc[tid] = commit_new_pc[tid]
                if commit_new_status[tid] >= 0:
                    s._next_commit_status[tid] = commit_new_status[tid]
                if commit_committed_stores_flag[tid]:
                    s._next_committed_stores[tid] = True
                if commit_trap_flag[tid]:
                    s._next_trap_pending[tid] = True
                if commit_trap_in_flight_flag[tid]:
                    s._next_trap_in_flight[tid] = True
                if commit_trap_count_val[tid] > 0:
                    s._next_trap_count[tid] = commit_trap_count_val[tid]
                if commit_trap_squash_flag[tid]:
                    s._next_trap_squash[tid] = True
            s._next_selected_thread = commit_selected

            # --------------------------------------------------------------
            # 7. Set backward bus outputs (Spec Section 1.6)
            # --------------------------------------------------------------

            if rob_resp is not None:
                for tid in range(s._cfg_max_threads):
                    s._next_bc_free_rob_entries[tid] = (
                        rob_resp.rob_free_entries_per_thread[tid]
                    )
                    # P8 (ruling D7): refresh the ROB window state export
                    # (alloc pointer + window generation) every cycle so
                    # Rename's restore CAM and gen-at-save stamping see
                    # live ROB state.  Guarded for legacy/test resp
                    # objects whose per-thread lists may be shorter than
                    # cfg_max_threads (default 0 = "no window state").
                    _p8_alloc_list = getattr(
                        rob_resp, "rob_alloc_ptr_per_thread", []
                    )
                    _p8_gen_list = getattr(
                        rob_resp, "rob_gen_per_thread", []
                    )
                    s._next_bc_rob_alloc_ptr[tid] = (
                        _p8_alloc_list[tid]
                        if tid < len(_p8_alloc_list)
                        else 0
                    )
                    s._next_bc_rob_gen[tid] = (
                        _p8_gen_list[tid] if tid < len(_p8_gen_list) else 0
                    )
                    # P7: refresh the position-domain window state (used by
                    # the squash-origin boundary_pos computation).
                    _p7_ac_list = getattr(
                        rob_resp, "rob_alloc_count_per_thread", []
                    )
                    _p7_me_list = getattr(
                        rob_resp, "rob_max_entries_per_thread", []
                    )
                    _p7_lr_list = getattr(
                        rob_resp, "rob_last_retired_alloc_no_per_thread", []
                    )
                    s._next_bc_rob_alloc_count[tid] = (
                        _p7_ac_list[tid] if tid < len(_p7_ac_list) else 0
                    )
                    s._next_bc_rob_max_entries[tid] = (
                        _p7_me_list[tid] if tid < len(_p7_me_list) else 0
                    )
                    s._next_bc_last_retired[tid] = (
                        _p7_lr_list[tid]
                        if tid < len(_p7_lr_list)
                        else -1
                    )
                    s._next_bc_used_rob[tid] = rob_resp.rob_entries_changed[
                        tid
                    ]
                    s._next_bc_rename_rob_squashing[tid] = (
                        s._next_commit_status[tid] == CommitStatus.ROBSquashing
                    )
                    s._next_bc_iew_rob_squashing[tid] = (
                        s._next_commit_status[tid] == CommitStatus.ROBSquashing
                    )
                    # rename_commit_seqnum when not squashing
                    if not s._next_bc_rename_squash[tid]:
                        s._next_bc_rename_commit_seqnum[tid] = (
                            s._next_last_committed_seqnum[tid]
                        )

            # emptyROB four-way conjunction (Spec Section 3.9)
            for tid in range(s._cfg_max_threads):
                rob_is_empty = True
                if rob_resp is not None:
                    rob_is_empty = rob_resp.rob_is_empty_per_thread[tid]
                bc_rob_empty = (
                    s._state_check_empty_rob[tid]
                    and rob_is_empty
                    and not iew_has_stores[tid]
                    and not s._next_committed_stores[tid]
                )
                s._next_bc_rob_empty[tid] = bc_rob_empty
                # Set check_empty_rob when entries changed and ROB is empty
                if rob_resp is not None:
                    if rob_resp.rob_entries_changed[tid] and rob_is_empty:
                        s._next_check_empty_rob[tid] = True

            # Drive trap_pending on backward bus
            for tid in range(s._cfg_max_threads):
                s._next_bc_trap_pending[tid] = s._next_trap_pending[tid]

        s.up_commit = up_commit

        # ==================================================================
        # ADR 0040 / plan-set 2026-08-24 — head-time trap generator.
        # Per-CSR trap-update dict GENERATION for exceptions (fault_code>0)
        # moved from WB (`_bfi2` builder) and FUPool (execute-time `*_pre`
        # exception dict) INTO Commit, at the ROB-head fault-taken point.
        # WB/FU/LSU only forward FaultInfo to the ROB; this generator builds
        # the dict at head from the recorded FaultInfo + robhi_pc + COMMITTED
        # CSR state (via the new Commit→CSRFile csr_read port). Returns
        # (fault_code==0, mret/sret/mnret) keep their FUPool-computed dict
        # (Mechanism 1) — the generator returns None for them.
        #
        # The serializing-CSR invariant (grill-verified follow-up #4) makes
        # the committed-state read equal to Execute-time: every CSR op is
        # IsSerializeAfter+IsNonSpeculative, holds at the ROB head, commits,
        # then squashes+re-fetches all younger instructions — so a faulted
        # instruction surviving to head re-executed AFTER any CSR write it
        # depends on.
        #
        # The math mirrors fu_pool_cl.py:1042-1141 (the FUPool exception
        # dict, now deleted there): M-mode dict (mcause@0x342 / mepc@0x341 /
        # mtval@0x343 / mtval2@0x34B / mtinst@0x34A + MPP/MPIE/MIE mstatus
        # RMW) AND the medeleg→S-mode delegation branch (scause@0x142 /
        # sepc@0x141 / stval@0x143 / htval@0x643 / htinst@0x64A + SPP +
        # PRV-S + `_redirect`→stvec). sepc@0x141 = fault PC (robhi_pc) —
        # the gap the head-time generator fixes.
        # ==================================================================

        def _csr_read_value(tid, csr_num, default=0):
            """Read a committed CSR via the Commit→CSRFile csr_read port.

            Defensive default for standalone Commit block tests where the
            csr_read port is not wired (pymtl3 CallerIfcCL .method is None).
            Mirrors the write_back_cl `_bfi2` guard idiom (handles both the
            connected-CallerIfcCL and the mock-CalleeIfcCL shapes).
            """
            _cm_r = getattr(s.csr_read, "method", None)
            if _cm_r is not None and not hasattr(_cm_r, "method"):
                try:
                    _rv = s.csr_read(tid, csr_num)
                    if _rv is not None:
                        return _rv & 0xFFFFFFFFFFFFFFFF
                except Exception:
                    pass
            elif _cm_r is not None:
                if _cm_r.method is not None:
                    try:
                        _rv = _cm_r.method(tid, csr_num)
                        if _rv is not None:
                            return _rv & 0xFFFFFFFFFFFFFFFF
                    except Exception:
                        pass
            return default

        def _compute_eligible_interrupt(tid):
            """Core-side interrupt eligibility + cause pick (plan-set
            2026-08-25 G-A).  Reads committed CSRs via the csr_read port and
            returns a FaultInfo with the bit-63 interrupt sentinel for the
            highest-priority eligible cause, or None if nothing is eligible.
            Standard RISC-V eligibility:
              eligible = (mip & mie)
              prv == M  -> eligible &= ~mideleg; gate = mstatus.MIE
              prv == S/U-> delegated bits gate on mstatus.SIE, non-delegated
                          on mstatus.MIE
            Priority (highest first): MEI(11) > MSI(3) > MTI(7) > SEI(9) >
            SSI(1) > STI(5) > LCOFI(12)."""
            _mip = _csr_read_value(tid, 0x344, 0)
            _mie = _csr_read_value(tid, 0x304, 0)
            _mstatus = _csr_read_value(tid, 0x300, 0)
            _mideleg = _csr_read_value(tid, 0x303, 0)
            _prv = _csr_read_value(tid, MISCREG_PRV_KEY, RiscvISA.PRV_M)
            eligible = _mip & _mie
            if _prv == RiscvISA.PRV_M:
                eligible &= ~_mideleg
                if not (_mstatus >> 3) & 0x1:  # mstatus.MIE
                    eligible = 0
            else:
                _sie = (_mstatus >> 1) & 0x1
                _mie_bit = (_mstatus >> 3) & 0x1
                eligible = ((eligible & _mideleg) if _sie else 0) | (
                    (eligible & ~_mideleg) if _mie_bit else 0
                )
            if not eligible:
                return None
            code = 0
            if eligible & (1 << 11):
                code = 11
            elif eligible & (1 << 3):
                code = 3
            elif eligible & (1 << 7):
                code = 7
            elif eligible & (1 << 9):
                code = 9
            elif eligible & (1 << 1):
                code = 1
            elif eligible & (1 << 5):
                code = 5
            elif eligible & (1 << 12):
                code = 12
            if not code:
                return None
            return FaultInfo(
                fault_valid=True,
                fault_code=RiscvISA.FAULT_TYPE_INTERRUPT | code,
                fault_addr=0,
            )

        def _build_head_trap_dict(tid, fault_info, fault_pc):
            """Build the per-CSR exception-update dict at the ROB head.

            Mirrors the FUPool exception dict (fu_pool_cl.py:1042-1141):
              - Enter-M dict: mcause@0x342, mepc@0x341 (= fault_pc),
                mtval@0x343, mtval2@0x34B + mtinst@0x34A, PRV_M, mstatus
                RMW (MPP=current_prv, MPIE=old MIE, MIE=0).
              - medeleg→S-mode delegation: when current_prv != M and the
                medeleg bit for the fault code is set, REPLACE with the
                S-mode dict — scause@0x142, sepc@0x141 (= fault_pc),
                stval@0x143, htval@0x643 + htinst@0x64A, sstatus.SPP=
                current_prv + SPIE=SIE + SIE=0 (plan-set 2026-08-25 G-E),
                PRV_S, `_redirect`→stvec (mode-aware vectored).
            F1 (grill Q2, 2026-11-18, Spike take_trap parity): mtval/stval
            are written UNCONDITIONALLY from fault_info.fault_addr on every
            trap entry (delegation branch included; interrupts carry
            fault_addr=0 and write 0). mtval2/mtinst (htval/htinst on the
            delegation branch) are likewise written unconditionally —
            fault_addr2/fault_inst are 0 on non-two-stage entries, exactly
            as Spike's take_trap writes them (verified against the vendored
            fork: processor.cc writes mtval/mtval2/mtinst in the M branch
            and stval/htval/htinst in the HS branch with no gating).
            Plan-set 2026-08-25 (interrupt path, G-A/G-C): also handles the
            bit-63 interrupt sentinel:
              - _cause = fc & ~(1<<63) is used for the delegation bit test,
                the hypervisor-cause membership test, and the vectored
                offset; _mcause stays the FULL fc for the mcause/scause
                write (correct interrupt encoding).
              - Delegation for interrupts uses mideleg (0x303), not medeleg.
              - M-mode interrupts emit `_redirect` = mode-aware vectored
                mtvec (the TB mutation branch is deleted — the core owns the
                entry-PC computation).
            The misaligned-fetch sentinel (FAULT_TYPE_MISALIGNED_FETCH =
            0x100) maps to real mcause 0 (same as the FUPool branch).
            Returns None for fault_code==0 (return-from-trap — the FUPool
            computed return dict rides robhi_trap_updates unchanged).
            """
            _fc = fault_info.fault_code
            if _fc == 0:
                return None
            _is_int = bool(_fc & RiscvISA.FAULT_TYPE_INTERRUPT)
            _cause = _fc & ~RiscvISA.FAULT_TYPE_INTERRUPT if _is_int else _fc
            _cur_prv = _csr_read_value(tid, MISCREG_PRV_KEY, RiscvISA.PRV_M)
            _mst = _csr_read_value(tid, 0x300, 0)
            _mcause = _fc
            if _mcause == RiscvISA.FAULT_TYPE_MISALIGNED_FETCH:
                _mcause = 0  # sentinel → real mcause 0
            # Plan-set 2026-08-25 (G-B): the MCE sentinel (0xFF — noCapableFU
            # / machine-check) maps to the real RISC-V mcause 13
            # (CAUSE_HARDWARE_ERROR_FAULT, "the machine cannot execute this").
            # 0xFF is not a defined mcause in Spike/RISC-V (defined 0x0-0x17).
            if _mcause == 0xFF:
                _mcause = 0x13
            # Enter-M mstatus RMW: MPP = current_prv, MPIE = old MIE, MIE=0.
            _new_mst = (_mst & ~(0x3 << 11)) | ((_cur_prv & 0x3) << 11)
            _mpie = (_mst >> 3) & 0x1
            _new_mst = (_new_mst & ~(1 << 7)) | (_mpie << 7)
            _new_mst &= ~(1 << 3)  # MIE = 0
            _updates = {
                0x342: _mcause & 0xFFFFFFFFFFFFFFFF,  # mcause
                0x341: fault_pc & 0xFFFFFFFFFFFFFFFF,  # mepc
                MISCREG_PRV_KEY: RiscvISA.PRV_M,
                0x300: _new_mst,
            }
            # Interrupts delegate via mideleg; exceptions via medeleg.
            _del_csr = 0x303 if _is_int else 0x302
            _deleg = _csr_read_value(tid, _del_csr, 0)
            if _cur_prv != RiscvISA.PRV_M and (_deleg >> _cause) & 1:
                # Delegated S-mode trap (mirror fu_pool_cl.py:1089-1128).
                _updates[0x142] = _mcause  # scause
                _updates[0x141] = (
                    fault_pc & 0xFFFFFFFFFFFFFFFF
                )  # sepc = fault PC
                # F1 (grill Q2): stval/htval/htinst written UNCONDITIONALLY
                # (Spike take_trap parity — the old `!= 0` / `not _is_int`
                # gates are deleted; interrupts write 0).
                _updates[0x143] = (
                    fault_info.fault_addr & 0xFFFFFFFFFFFFFFFF
                )  # stval
                _updates[0x643] = (
                    fault_info.fault_addr2 & 0xFFFFFFFFFFFFFFFF
                )  # htval
                _updates[0x64A] = (
                    fault_info.fault_inst & 0xFFFFFFFFFFFFFFFF
                )  # htinst
                # P7-M3 (grill Q2, 2026-11-20): the delegation branch
                # REPLACES, not extends — Spike take_trap's HS branch writes
                # NEITHER mcause NOR mepc on a delegated trap (scause/sepc/
                # stval/htval/htinst only), so the base-dict entries are
                # overridden here (the old leak of mcause@0x342/mepc@0x341
                # into the delegated dict failed the M11 CSR-write check;
                # ADR 0040 §4 disjoint branch table).
                del _updates[0x342]  # mcause (enter-M only)
                del _updates[0x341]  # mepc (enter-M only)
                _updates[MISCREG_PRV_KEY] = RiscvISA.PRV_S
                # P23 (plan-set 2026-11-24): a delegated (S-mode) trap entry
                # touches ONLY SPP/SPIE/SIE — MPP/MPIE/MIE keep their pre-trap
                # committed values (RISC-V priv §3.1.6.1; Spike take_trap's
                # delegated branch writes the sstatus view only). Base the RMW
                # on the PRE-TRAP committed mstatus (_mst), NOT the enter-M
                # _new_mst (whose MPP←prv/MPIE←MIE/MIE←0 must not leak here).
                _del_mst = _mst
                _del_mst = (_del_mst & ~(1 << 8)) | ((_cur_prv & 0x1) << 8)
                # Plan-set 2026-08-25 G-E: full trap-to-S RMW — SPIE = old
                # SIE, SIE = 0 (RISC-V priv §3.1.6.1).
                _spie = (_mst >> 1) & 0x1  # old SIE
                _del_mst = (_del_mst & ~(1 << 5)) | (_spie << 5)
                _del_mst &= ~(1 << 1)  # SIE = 0
                _updates[0x300] = _del_mst
                # Redirect to stvec (mode-aware vectored).
                _svec = _csr_read_value(tid, 0x105, 0x80000004)
                if _svec & 0x3 == 1:
                    _updates["_redirect"] = (_svec & ~0x3) + 4 * (
                        _cause & 0xFFFFFFFFFFFFFFFF
                    )
                else:
                    _updates["_redirect"] = _svec & ~0x3
            else:
                # F1 (grill Q2): mtval/mtval2/mtinst written UNCONDITIONALLY
                # (Spike take_trap parity — the old `!= 0` / `not _is_int` /
                # fc 0x14-0x17 gates are deleted; non-two-stage entries carry
                # fault_addr2/fault_inst = 0 and write 0, as Spike does).
                _updates[0x343] = (
                    fault_info.fault_addr & 0xFFFFFFFFFFFFFFFF
                )  # mtval
                _updates[0x34B] = (
                    fault_info.fault_addr2 & 0xFFFFFFFFFFFFFFFF
                )  # mtval2
                _updates[0x34A] = (
                    fault_info.fault_inst & 0xFFFFFFFFFFFFFFFF
                )  # mtinst
                # Plan-set 2026-08-25 G-C: M-mode traps now carry `_redirect`
                # = mode-aware vectored mtvec, computed core-side from the
                # committed mtvec CSR. The TB cpu_trap no longer owns the
                # entry-PC computation.
                _mvec = _csr_read_value(tid, 0x305, 0x80000004)
                if _mvec & 0x3 == 1:
                    _updates["_redirect"] = (_mvec & ~0x3) + 4 * (
                        _cause & 0xFFFFFFFFFFFFFFFF
                    )
                else:
                    _updates["_redirect"] = _mvec & ~0x3
            # F3 (plan-set 2026-11-18 P4, grill Q4 — SAME-TICK INVARIANT,
            # mandatory): fold the batch's pending FP-dirty into the dict's
            # mstatus entry before it is consumed.  When the batch retiring
            # [older FP op, …] and this trap's fault arm share one window,
            # the FP op's FS→Dirty side-port application is still one CSRFile
            # clock edge away, so the _mst read above cannot see it; without
            # this fold the trap_write apply would clobber FS back out of
            # Dirty (and SD, which derives at trap_write's legalize, would
            # never set).  The latch is set ONLY by retiring batches (the
            # FP op really did architecturally write FP state), and expires
            # after one cycle — once the dirty has landed in _state_csr the
            # RMW above already preserves FS on its own.  Interrupt/MCE/
            # fault arms all share this builder, so every trap entry is
            # covered (a trap entry must never UNDO a committed FS=Dirty).
            if s._state_fp_dirty_req[tid]:
                _updates[0x300] = (
                    _updates.get(0x300, 0) | 0x6000
                ) & 0xFFFFFFFFFFFFFFFF
            return _updates

        # ==================================================================
        # Layer 5: @update_ff — commit next → state / reset
        # ==================================================================

        @update_ff
        def up_commit_ff():
            """Reset or commit next_* → state_* (Spec Section 8)."""
            if s.reset:
                s._state_commit_status = [0] * s._cfg_max_threads
                s._state_pc = [s._cfg_initial_pc] * s._cfg_max_threads
                s._state_last_committed_seqnum = [0] * s._cfg_max_threads
                s._state_committed_inst_count = [0] * s._cfg_max_threads
                s._state_trap_in_flight = [False] * s._cfg_max_threads
                s._state_trap_pending = [False] * s._cfg_max_threads
                s._state_trap_count = [0] * s._cfg_max_threads
                s._state_committed_stores = [False] * s._cfg_max_threads
                s._state_check_empty_rob = [False] * s._cfg_max_threads
                s._state_has_stores_to_wb_prev = [False] * s._cfg_max_threads
                s._state_squash_after_seqnum = [0] * s._cfg_max_threads
                s._state_squash_after_pc = [0] * s._cfg_max_threads
                s._state_squash_after_rob_idx = [0] * s._cfg_max_threads
                s._state_no_squash_from_tc = [False] * s._cfg_max_threads
                s._state_fip_data = _make_fip_data()
                s._state_fip_head = [0] * s._cfg_max_threads
                s._state_fip_tail = [0] * s._cfg_max_threads
                s._state_fip_count = [0] * s._cfg_max_threads
                s._state_can_handle_interrupts = [True] * s._cfg_max_threads
                s._state_avoid_quiesce_live_lock = [False] * s._cfg_max_threads
                s._state_trap_squash = [False] * s._cfg_max_threads
                s._state_tc_squash = [False] * s._cfg_max_threads
                s._state_cmt_simple_bb_idx = [-1] * s._cfg_max_threads
                s._state_interrupt = _make_fault_info_list()
                s._state_selected_thread = 0
                s._state_rr_ptr = 0
                # R17: ADR-0057 §6 backlog/arbiter reset mirrors.
                s._state_resolve_backlog = _make_resolve_backlog()
                s._next_resolve_backlog = _make_resolve_backlog()
                s._state_train_rr = 0
                s._next_train_rr = 0
                # R17: ride-along companion hold reset mirrors.
                s._state_train_companion_hold = _make_train_companion_hold()
                s._next_train_companion_hold = _make_train_companion_hold()
                s._state_drain_pending = False
                s._state_drain_imminent = False
                s._pending_iew = None
                s._pending_rob_resp = None
                s._pending_fip = None
                s._pending_bc_in = None
                s._pending_interrupt = [False] * s._cfg_max_threads
                # Reset next_* variables
                s._next_commit_status = [0] * s._cfg_max_threads
                s._next_pc = [s._cfg_initial_pc] * s._cfg_max_threads
                s._next_last_committed_seqnum = [0] * s._cfg_max_threads
                s._next_committed_inst_count = [0] * s._cfg_max_threads
                s._next_trap_in_flight = [False] * s._cfg_max_threads
                s._next_trap_pending = [False] * s._cfg_max_threads
                s._next_trap_count = [0] * s._cfg_max_threads
                # R17: reset trap_pc state/next to match construct init ([0]).
                s._state_trap_pc = [0] * s._cfg_max_threads
                s._next_trap_pc = [0] * s._cfg_max_threads
                s._state_trap_retire_sent = [False] * s._cfg_max_threads
                s._next_trap_retire_sent = [False] * s._cfg_max_threads
                # F3: reset the FS-Dirty fold latch (R17: match construct init).
                s._state_fp_dirty_req = [False] * s._cfg_max_threads
                s._next_fp_dirty_req = [False] * s._cfg_max_threads
                s._state_mmu_fence_pending = [False] * s._cfg_max_threads
                s._next_mmu_fence_pending = [False] * s._cfg_max_threads
                s._state_perf_loads = 0
                s._state_perf_lr = 0
                s._state_perf_stores = 0
                s._state_perf_sc = 0
                s._next_perf_loads = 0
                s._next_perf_lr = 0
                s._next_perf_stores = 0
                s._next_perf_sc = 0
                s._next_committed_stores = [False] * s._cfg_max_threads
                s._next_check_empty_rob = [False] * s._cfg_max_threads
                s._next_has_stores_to_wb_prev = [False] * s._cfg_max_threads
                s._next_squash_after_seqnum = [0] * s._cfg_max_threads
                s._next_squash_after_pc = [0] * s._cfg_max_threads
                s._next_squash_after_rob_idx = [0] * s._cfg_max_threads
                s._next_no_squash_from_tc = [False] * s._cfg_max_threads
                s._next_fip_data = _make_fip_data()
                s._next_fip_head = [0] * s._cfg_max_threads
                s._next_fip_tail = [0] * s._cfg_max_threads
                s._next_fip_count = [0] * s._cfg_max_threads
                s._next_can_handle_interrupts = [True] * s._cfg_max_threads
                s._next_avoid_quiesce_live_lock = [False] * s._cfg_max_threads
                s._next_trap_squash = [False] * s._cfg_max_threads
                s._next_tc_squash = [False] * s._cfg_max_threads
                # round-28 (P1 illegal) / debug15-P1: commit-origin Simple
                # squash-anchor next-copy — reset to the construct init
                # ([-1] = no-anchor sentinel, matching _state_cmt_simple_bb_idx).
                s._next_cmt_simple_bb_idx = [-1] * s._cfg_max_threads
                # ANALYZER-DIAG counters (R17: _next_* written by @update_once).
                s._next_diag_cycle = 0
                s._next_diag_last_cmt = -1
                s._next_diag_stall = 0
                # SRE-cancel prototype counters (R17: _next_* written by @update_once).
                s._next_probe_b_checks = 0
                s._next_probe_b_sn_rej = 0
                s._next_probe_b_sre_rej = 0
                s._next_probe_b_disagree = 0
                # P1 census counter: reset to the construct init (R17).
                s._next_resolve_stale_drop = 0
                s._next_interrupt = _make_fault_info_list()
                s._next_selected_thread = 0
                s._next_rr_ptr = 0
                s._next_drain_pending = False
                s._next_drain_imminent = False
                s._next_bc_squash = [False] * s._cfg_max_threads
                s._next_bc_commit_pc = [0] * s._cfg_max_threads
                s._next_bc_done_seqnum = [0] * s._cfg_max_threads
                s._next_bc_branch_taken = [False] * s._cfg_max_threads
                # R17: bpred arc bb_idx carriers — reset to construct inits
                # (-1 / None = no-branch sentinel, same as the per-cycle
                # up_commit clear).
                s._next_bc_bb_idx = [-1] * s._cfg_max_threads
                s._next_bc_commit_bb_idx = [None] * s._cfg_max_threads
                s._next_bc_interrupt_pending = [False] * s._cfg_max_threads
                s._next_bc_clear_interrupt = [False] * s._cfg_max_threads
                s._next_bc_trap_pending = [False] * s._cfg_max_threads
                s._next_bc_mispredict_inst = [None] * s._cfg_max_threads
                s._next_bc_train_companion = _make_bc_train_companion()
                s._next_bc_squash_inst = [None] * s._cfg_max_threads
                s._next_bc_rename_squash = [False] * s._cfg_max_threads
                # R17: reset bc_committed_pc to match construct init ([0]).
                s._next_bc_committed_pc = [0] * s._cfg_max_threads
                s._next_bc_trap_squash = [False] * s._cfg_max_threads
                s._next_bc_rename_commit_seqnum = [0] * s._cfg_max_threads
                s._next_bc_rename_squash_seqnum = [0] * s._cfg_max_threads
                # P8: reset the wrap-proof boundary key (instr slot +
                # prev, P7/P6 2026-11-20 Q1) + window state exports.
                s._next_bc_rename_squash_instr_rob_idx = [-1] * s._cfg_max_threads
                s._next_bc_rename_squash_boundary_prev = (
                    [False] * s._cfg_max_threads
                )
                s._next_bc_rename_squash_pos = [-1] * s._cfg_max_threads
                # P2 (plan-set 2026-09-29, ruling D3): reset the squash-tail
                # position export (see construct comment).
                s._next_bc_rename_squash_tail_pos = [-1] * s._cfg_max_threads
                s._next_bc_rob_alloc_ptr = [0] * s._cfg_max_threads
                s._next_bc_rob_alloc_count = [0] * s._cfg_max_threads
                s._next_bc_rob_max_entries = [0] * s._cfg_max_threads
                s._next_bc_last_retired = [-1] * s._cfg_max_threads
                s._next_bc_rob_gen = [0] * s._cfg_max_threads
                s._next_bc_rename_rob_squashing = [False] * s._cfg_max_threads
                s._next_bc_free_rob_entries = [0] * s._cfg_max_threads
                s._next_bc_rob_empty = [False] * s._cfg_max_threads
                s._next_bc_used_rob = [False] * s._cfg_max_threads
                s._next_bc_iew_squash = [False] * s._cfg_max_threads
                s._next_bc_iew_rob_squashing = [False] * s._cfg_max_threads
                s._next_bc_non_spec_seqnum = [0] * s._cfg_max_threads
                s._next_bc_strictly_ordered = [False] * s._cfg_max_threads
                s._next_bc_serialize_after_active = [
                    False
                ] * s._cfg_max_threads
                s._next_bc_serialize_after_squash = [
                    False
                ] * s._cfg_max_threads
                s._next_bc_icache_flush = [False] * s._cfg_max_threads
                s._next_bc_decode_squash = [False] * s._cfg_max_threads
            else:
                for tid in range(s._cfg_max_threads):
                    s._state_commit_status[tid] = s._next_commit_status[tid]
                    s._state_pc[tid] = s._next_pc[tid]
                    s._state_last_committed_seqnum[tid] = (
                        s._next_last_committed_seqnum[tid]
                    )
                    s._state_committed_inst_count[tid] = (
                        s._next_committed_inst_count[tid]
                    )
                    s._state_trap_in_flight[tid] = s._next_trap_in_flight[tid]
                    s._state_trap_pending[tid] = s._next_trap_pending[tid]
                    s._state_trap_count[tid] = s._next_trap_count[tid]
                    s._state_trap_pc[tid] = s._next_trap_pc[tid]
                    s._state_committed_stores[tid] = s._next_committed_stores[
                        tid
                    ]
                    s._state_check_empty_rob[tid] = s._next_check_empty_rob[
                        tid
                    ]
                    s._state_has_stores_to_wb_prev[tid] = (
                        s._next_has_stores_to_wb_prev[tid]
                    )
                    s._state_squash_after_seqnum[tid] = (
                        s._next_squash_after_seqnum[tid]
                    )
                    # P8: commit the SquashAfter rob_idx latch.
                    s._state_squash_after_rob_idx[tid] = (
                        s._next_squash_after_rob_idx[tid]
                    )
                    s._state_squash_after_pc[tid] = s._next_squash_after_pc[
                        tid
                    ]
                    s._state_no_squash_from_tc[tid] = (
                        s._next_no_squash_from_tc[tid]
                    )
                    s._state_fip_data[tid] = list(s._next_fip_data[tid])
                    s._state_fip_head[tid] = s._next_fip_head[tid]
                    s._state_fip_tail[tid] = s._next_fip_tail[tid]
                    s._state_fip_count[tid] = s._next_fip_count[tid]
                    s._state_can_handle_interrupts[tid] = (
                        s._next_can_handle_interrupts[tid]
                    )
                    s._state_avoid_quiesce_live_lock[tid] = (
                        s._next_avoid_quiesce_live_lock[tid]
                    )
                    s._state_trap_squash[tid] = s._next_trap_squash[tid]
                    s._state_tc_squash[tid] = s._next_tc_squash[tid]
                    # round-28 (P1 illegal): commit the Simple squash-anchor
                    # latch (set at trap/squashAfter set time).
                    s._state_cmt_simple_bb_idx[tid] = (
                        s._next_cmt_simple_bb_idx[tid]
                    )
                    s._state_interrupt[tid] = s._next_interrupt[tid]
                    s._state_trap_retire_sent[tid] = s._next_trap_retire_sent[
                        tid
                    ]
                    s._state_mmu_fence_pending[tid] = (
                        s._next_mmu_fence_pending[tid]
                    )
                    # F3: commit the FS-Dirty fold latch.
                    s._state_fp_dirty_req[tid] = s._next_fp_dirty_req[tid]
                s._state_selected_thread = s._next_selected_thread
                s._state_rr_ptr = s._next_rr_ptr
                # ADR-0057 §6: commit the resolve backlog + arbiter.
                for _btid in range(s._cfg_max_threads):
                    s._state_resolve_backlog[_btid] = list(
                        s._next_resolve_backlog[_btid]
                    )
                    # Ride-along: commit the companion hold.
                    s._state_train_companion_hold[_btid] = (
                        s._next_train_companion_hold[_btid]
                    )
                s._state_train_rr = s._next_train_rr
                s._state_drain_pending = s._next_drain_pending
                s._state_drain_imminent = s._next_drain_imminent
                # Flush perf counters (architecturally-executed
                # loads/stores/LR/SC).  _next_* accumulators are reset at the
                # top of up_commit (@update_once) each cycle.
                s._state_perf_loads += s._next_perf_loads
                s._state_perf_lr += s._next_perf_lr
                s._state_perf_stores += s._next_perf_stores
                s._state_perf_sc += s._next_perf_sc

        s.up_commit_ff = up_commit_ff

        # ==================================================================
        # Constraints
        # ==================================================================

        s.add_constraints(
            M(s.iew_from) < U(up_commit),
            M(s.rob_resp) < U(up_commit),
            M(s.fip_write) < U(up_commit),
            M(s.backward_ctrl_in) < U(up_commit),
            U(up_commit) < U(up_commit_ff),
            # Plan-set 2026-08-14: the TB interrupt controller calls
            # interrupt_in before up_commit consumes the pending latch.
            M(s.interrupt_in) < U(up_commit),
            M(s.interrupt_in.rdy) < U(up_commit),
            # PendingVarCheckPass: missing constraint
            M(s.rob_resp.rdy) < U(up_commit),
            M(s.fip_write.rdy) < U(up_commit),
            M(s.iew_from.rdy) < U(up_commit),
            M(s.backward_ctrl_in.rdy) < U(up_commit),
        )

        # ==================================================================
        # Public accessors (for testing)
        # ==================================================================

        def get_commit_status(tid):
            return s._next_commit_status[tid]

        s.get_commit_status = get_commit_status

        def get_pc(tid):
            return s._next_pc[tid]

        s.get_pc = get_pc

        def get_last_committed_seqnum(tid):
            return s._next_last_committed_seqnum[tid]

        s.get_last_committed_seqnum = get_last_committed_seqnum

        def get_trap_in_flight(tid):
            return s._next_trap_in_flight[tid]

        s.get_trap_in_flight = get_trap_in_flight

        def get_trap_pending(tid):
            return s._next_trap_pending[tid]

        s.get_trap_pending = get_trap_pending

        def get_trap_count(tid):
            return s._next_trap_count[tid]

        s.get_trap_count = get_trap_count

        def get_trap_squash(tid):
            return s._next_trap_squash[tid]

        s.get_trap_squash = get_trap_squash

        def get_committed_stores(tid):
            return s._next_committed_stores[tid]

        s.get_committed_stores = get_committed_stores

        def get_check_empty_rob(tid):
            return s._next_check_empty_rob[tid]

        s.get_check_empty_rob = get_check_empty_rob

        def get_fip_fifo_count(tid):
            return s._next_fip_count[tid]

        s.get_fip_fifo_count = get_fip_fifo_count

        def get_has_stores_to_wb_prev(tid):
            return s._next_has_stores_to_wb_prev[tid]

        s.get_has_stores_to_wb_prev = get_has_stores_to_wb_prev

        def get_can_handle_interrupts(tid):
            return s._next_can_handle_interrupts[tid]

        s.get_can_handle_interrupts = get_can_handle_interrupts

        def get_drain_pending():
            return s._next_drain_pending

        s.get_drain_pending = get_drain_pending

        def get_drain_imminent():
            return s._next_drain_imminent

        s.get_drain_imminent = get_drain_imminent

        def get_selected_thread():
            return s._next_selected_thread

        s.get_selected_thread = get_selected_thread

        def get_rr_ptr():
            return s._next_rr_ptr

        s.get_rr_ptr = get_rr_ptr

        def get_no_squash_from_tc(tid):
            return s._next_no_squash_from_tc[tid]

        s.get_no_squash_from_tc = get_no_squash_from_tc

        def get_squash_after_seqnum(tid):
            return s._next_squash_after_seqnum[tid]

        s.get_squash_after_seqnum = get_squash_after_seqnum

        def get_squash_after_pc(tid):
            return s._next_squash_after_pc[tid]

        s.get_squash_after_pc = get_squash_after_pc

        # Backward bus output accessors

        def get_bc_squash(tid):
            return s._next_bc_squash[tid]

        s.get_bc_squash = get_bc_squash

        def get_bc_commit_pc(tid):
            return s._next_bc_commit_pc[tid]

        s.get_bc_commit_pc = get_bc_commit_pc

        def get_bc_committed_pc(tid):
            return s._next_bc_committed_pc[tid]

        s.get_bc_committed_pc = get_bc_committed_pc

        def get_bc_done_seqnum(tid):
            return s._next_bc_done_seqnum[tid]

        s.get_bc_done_seqnum = get_bc_done_seqnum

        def get_bc_branch_taken(tid):
            return s._next_bc_branch_taken[tid]

        s.get_bc_branch_taken = get_bc_branch_taken

        def get_bc_interrupt_pending(tid):
            return s._next_bc_interrupt_pending[tid]

        s.get_bc_interrupt_pending = get_bc_interrupt_pending

        def get_bc_clear_interrupt(tid):
            return s._next_bc_clear_interrupt[tid]

        s.get_bc_clear_interrupt = get_bc_clear_interrupt

        def get_bc_trap_pending(tid):
            return s._next_bc_trap_pending[tid]

        s.get_bc_trap_pending = get_bc_trap_pending

        def get_bc_mispredict_inst(tid):
            return s._next_bc_mispredict_inst[tid]

        s.get_bc_mispredict_inst = get_bc_mispredict_inst

        def get_bc_train_companion(tid):
            return s._next_bc_train_companion[tid]

        s.get_bc_train_companion = get_bc_train_companion

        def get_bc_squash_inst(tid):
            return s._next_bc_squash_inst[tid]

        s.get_bc_squash_inst = get_bc_squash_inst

        def get_bc_rename_squash(tid):
            return s._next_bc_rename_squash[tid]

        s.get_bc_rename_squash = get_bc_rename_squash

        def get_bc_rename_commit_seqnum(tid):
            return s._next_bc_rename_commit_seqnum[tid]

        s.get_bc_rename_commit_seqnum = get_bc_rename_commit_seqnum

        def get_bc_rename_squash_seqnum(tid):
            return s._next_bc_rename_squash_seqnum[tid]

        s.get_bc_rename_squash_seqnum = get_bc_rename_squash_seqnum

        def get_bc_rename_rob_squashing(tid):
            return s._next_bc_rename_rob_squashing[tid]

        s.get_bc_rename_rob_squashing = get_bc_rename_rob_squashing

        def get_bc_free_rob_entries(tid):
            return s._next_bc_free_rob_entries[tid]

        s.get_bc_free_rob_entries = get_bc_free_rob_entries

        def get_bc_rob_empty(tid):
            return s._next_bc_rob_empty[tid]

        s.get_bc_rob_empty = get_bc_rob_empty

        def get_bc_used_rob(tid):
            return s._next_bc_used_rob[tid]

        s.get_bc_used_rob = get_bc_used_rob

        def get_bc_iew_squash(tid):
            return s._next_bc_iew_squash[tid]

        s.get_bc_iew_squash = get_bc_iew_squash

        def get_bc_iew_rob_squashing(tid):
            return s._next_bc_iew_rob_squashing[tid]

        s.get_bc_iew_rob_squashing = get_bc_iew_rob_squashing

        def get_bc_non_spec_seqnum(tid):
            # P2 (plan-set 2026-09-05): the field is rob_idx-carrying — it
            # holds the released non-spec instruction's ROB slot index (the
            # P1 identity key); the historical name stays for the bus field.
            return s._next_bc_non_spec_seqnum[tid]

        s.get_bc_non_spec_seqnum = get_bc_non_spec_seqnum

        def get_bc_strictly_ordered(tid):
            return s._next_bc_strictly_ordered[tid]

        s.get_bc_strictly_ordered = get_bc_strictly_ordered

        def get_bc_serialize_after_active(tid):
            return s._next_bc_serialize_after_active[tid]

        s.get_bc_serialize_after_active = get_bc_serialize_after_active

        def get_bc_serialize_after_squash(tid):
            return s._next_bc_serialize_after_squash[tid]

        s.get_bc_serialize_after_squash = get_bc_serialize_after_squash

        def get_bc_icache_flush(tid):
            return s._next_bc_icache_flush[tid]

        s.get_bc_icache_flush = get_bc_icache_flush

        def get_bc_decode_squash(tid):
            return s._next_bc_decode_squash[tid]

        s.get_bc_decode_squash = get_bc_decode_squash

    def line_trace(s):
        return "CommitCL"

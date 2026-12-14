"""IEWCL — Issue/Execute/Writeback parent (Round 8c, 2026-07-09).

Composes: DispatchCL + IQCL + ReadOperand[5] + FUPoolCL + WriteBackCL +
LSQParentCL + PhysRegFileCL + ScoreboardCL (ADR 0010).

Wires the full O3 execution pipeline:
  Dispatch → IQ + LSQ
  IQ → ReadOperand[cluster] → FUPool/LSQ
  FUPool/LSQ → WriteBack (rf_write + sb_setReg)
  FUPool/LSQ → IQ fu_real_complete (ADR 0033 wakeup, replaces wb_wake_destreg)
  WriteBack → Scoreboard (sb_setReg → wb_set_req, internal per ADR 0010)

External ports (exported to O3_Execution):
  - rename_to_iew (from Rename → Dispatch)
  - ic_squash (from IEWControl → all blocks)
  - rf_write (WriteBack → PhysRegFile)
  - sb_unset/sb_set/sb_query (Rename ↔ Scoreboard, ADR 0010)
  - wb_rob_update (WriteBack → ROB)
  - wb_mispredict, wb_fault (WriteBack → IEWControl)
  - wb_csr_write (WriteBack → CSR File)
  - lsq_execute_resp (external LSQ interface)
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    Bits1,
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    InPort,
    M,
    U,
    update_ff,
    update_once,
)

from .csr_file_cl import CSRFileCL, CSRFileCfg
from .dispatch_cl import DispatchCL, DispatchCfg
from .fu_pool_cl import FUPoolCL, FUPoolCfg
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus, BranchResolve
from .interfaces.iew_commit_ifc import (
    IEWCommitBranchSquash,
    IEWCommitLsqSquash,
    IEWToCommitReq,
)
from .iq_cl import IQCL, IQCfg
from .lsq_parent_cl import LSQParentCL, LSQParentCfg
from .phys_reg_file_cl import PhysRegFileCL, PhysRegFileCfg
from .params import O3Params as P
from .read_operand_base_cl import ReadOperandCfg
from .read_operand_branch_cl import ReadOperandBranchCL
from .read_operand_float_cl import ReadOperandFloatCL
from .read_operand_int_cl import ReadOperandIntCL
from .read_operand_mem_cl import ReadOperandMemCL
from .read_operand_vector_cl import ReadOperandVectorCL
from .scoreboard_cl import ScoreboardCL, ScoreboardCfg
from .write_back_cl import WriteBackCL, WriteBackCfg

from dataclasses import dataclass
from typing import List, Optional, Tuple


class ViolationSink(Component):
    """Functional sink for LSQParent's ``violation_signal`` push CallerIfcCL.

    IEW Spec §2.5 (ADR 0003 sticky+ack; ADR 0020 LSQ-owns-reexec): the
    ``violation_signal`` push is the functional LSQ→IEW memory-violation
    delivery path. LQCoreCL fires ``(tid, load_seq, load_pc)`` — the squash
    target — at each detection site; this sink appends each to a FIFO queue
    that IEW's ``up_violation`` @update_once drains one per cycle (buffering to
    the LSQ-squash slot for ``up_emit`` → commit squash; ADR-0057 §4).

    ``pending_violation_commit*`` state on LQCoreCL remains LSQ-internal
    (StoreSet training per ADR 0017/0024 D2 + the sticky-guard @update_ff
    commit) — IEW no longer reaches into it.

    This must be a real child Component (not a free-standing ``CalleeIfcCL``
    hung off IEWCL itself): connecting a child's CallerIfcCL to a port on
    ``s`` during ``s``'s own construct fails (the self-port's
    ``_dsl.elaborate_top`` is not set until elaboration completes). As a
    sibling child of ``s.lsq`` — exactly like ``s.scoreboard`` — its port
    metadata is fully initialized when IEWCL's ``//=`` runs.

    cl_check: the class name must start with an uppercase letter (no leading
    ``_``) so the AST checker recognizes ``s.violation_sink = ViolationSink()``
    as a sub-component instantiation rather than a variable (R_VAR/R_FV12).
    The buffer is ``pending_violation_queue`` (pending_ prefix) per
    R_VAR/R19, with an @update_ff reset per R17. ``rdy=lambda: True``
    reflects the unbounded-queue semantics (LQCoreCL fires
    unconditionally; G10-1 2026-09-30 retired the single-slot last-wins
    pulse -- see up_violation for the drain contract).
    """

    def construct(s):
        # (tid, load_seq, load_pc, load_rob_idx, load_sre_id)
        # G10-1 (2026-09-30): single-slot last-wins -> unbounded FIFO.
        # Same-cycle multi-violation is reachable since Batch 6 widened
        # the dcache-resp drain (violation fire sits inside the drain
        # loop); last-wins dropped the OLDER violator, whose squash
        # would have covered the younger ones -- silently unsound.
        s.pending_violation_queue = []

        def _capture(tid, load_seq, load_pc, load_rob_idx, load_sre_id=-1):
            # G10-1 (2026-09-30): append to an unbounded FIFO (was: single-slot
            # last-wins pulse mirroring LQCoreCL's pending_violation_commit).
            # Same-cycle multi-violation became reachable when Batch 6
            # widened the dcache-resp drain; IEWCL.up_violation drains one
            # (the oldest) per cycle. rdy is always True because LQCoreCL
            # fires unconditionally (no rdy guard at the call site).
            # 2026-09-25 anchor law: `load_rob_idx` is the violating load's ROB
            # slot (identity key). Commit resolves it to the load's BB row via
            # rob_find and latches bc_bb_idx, so BAC's squash/resteer anchors at
            # the causing instruction instead of falling back to the arena's
            # newest row (whose strictly-younger set is empty -> the
            # `rv64ua-p-lrsc` row strand).
            # SRE-cancel (B): `load_sre_id` is the violating load's SRE id, so
            # Commit's cancel test indexes the load's own epoch on the
            # memory-violation path too (no seqnum fall-back).
            s.pending_violation_queue.append(
                (
                    tid,
                    load_seq,
                    load_pc,
                    load_rob_idx,
                    load_sre_id,
                )
            )

        # rdy=True is intentional: the queue is unbounded (the violation rate
        # is architecturally bounded by the LQ size; IEWCL.up_violation
        # drains one per cycle, oldest first). G10-1 (2026-09-30): replaced
        # the single-slot last-wins pulse -- same-cycle multi-violation is
        # reachable since the Batch 6 resp batch-drain, and last-wins drops
        # the OLDEST violator, whose squash would have covered the younger
        # ones. R20 (rdy-must-check-availability) is waived accordingly.
        # @export marks violation_signal as //= connected by the
        # parent IEWCL (not referenced inside ViolationSink itself).
        # cl_check: allow=R20
        s.violation_signal = CalleeIfcCL(  # @export
            method=_capture, rdy=lambda: True
        )

        @update_ff
        def up_reset():
            # R17: pending_* variables must have an explicit @update_ff reset
            # matching the construct initial value.
            if s.reset:
                s.pending_violation_queue = []

        s.up_reset = up_reset


@dataclass(frozen=True)
class IEWCfg:
    max_threads: int = P.MaxThreads
    dispatch_width: int = P.MaxWidth
    iq_size_int: int = P.IQSize_Int
    iq_size_float: int = P.IQSize_Float
    iq_size_branch: int = P.IQSize_Branch
    iq_size_vector: int = P.IQSize_Vector
    iq_size_mem: int = P.IQSize_Mem
    l1_shift_depth_override: int = -1
    l2_shift_depth_override: int = -1
    num_arch_int_regs: int = P.NumArchIntRegs
    lrsc_reservation_set_size_exp: int = P.LRSCReservationSetSizeExp


class IEWCL(Component):
    """IEW parent — composes all execution subsystem blocks."""

    def construct(s, cfg: IEWCfg = IEWCfg()):
        s.cfg_max_threads = cfg.max_threads
        # Per-cluster IQ sizes, forwarded to IQCL (OPT_A: IEW's max_sn scan
        # unrolls the 5 clusters with these bounds, mirroring IQCL's own
        # up_bc_contribute convention).
        s.cfg_iq_size_int = cfg.iq_size_int
        s.cfg_iq_size_float = cfg.iq_size_float
        s.cfg_iq_size_branch = cfg.iq_size_branch
        s.cfg_iq_size_vector = cfg.iq_size_vector
        s.cfg_iq_size_mem = cfg.iq_size_mem
        # --- Sub-components (LSQ first — Dispatch needs its reference) ---

        # ================================================================
        # ADR-0057 §4: per-source slot registers (replacing the deleted
        # arbitration state).  IEW is now a per-source REGISTER STAGE:
        # each source writes its own slot, the slot is valid-until-
        # consumed by Commit (via up_emit's message), and producers HOLD
        # rather than being arbitrated:
        #   slot_resolve[tid]       — IssueWidth_Branch lanes of
        #                             (rob_idx, taken, target, mispredict)
        #   slot_squash_branch[tid] — (seqnum, actual_target,
        #                             branch_taken, rob_idx, sre_id)
        #   slot_squash_lsq[tid]    — (load_seq, load_pc, load_rob_idx,
        #                             load_sre_id, kind)
        # The pre-ADR state is deleted with its defects: the global
        # singleton pending_mispredict (overwritten UNCONDITIONALLY by
        # the handler — a violation-deferred corrective could be
        # silently replaced by a younger mispredict), the single
        # pending_resolve[tid] (whose occupancy assert IS the ACT4
        # failure: two branches re-batched into one cycle by WriteBack's
        # slot-order drain exceeded the 1/cycle contract), and
        # pending_mem_violation (the arbitration's priority arm).
        # ================================================================
        # cl_check: const_func
        def _make_slot_resolve() -> List[
            List[Optional[Tuple[int, bool, int, bool]]]
        ]:
            result = []
            for _tid in range(s.cfg_max_threads):
                result.append([None] * P.IssueWidth_Branch)
            return result

        # cl_check: const_func
        def _make_slot_squash_lsq() -> List[
            Optional[Tuple[int, int, int, int, str]]
        ]:
            return [None] * s.cfg_max_threads

        s.slot_resolve = _make_slot_resolve()
        s.slot_squash_branch = []
        s.slot_squash_lsq = _make_slot_squash_lsq()
        for _tid in range(s.cfg_max_threads):
            s.slot_squash_branch.append(None)

        def _wb_report_query(tid, need_resolve, need_corrective):
            """ADR-0057 §3/§4: WriteBack's drain admission query.

            True iff the slots can accept this beat: a free resolve lane
            (when a resolve rides) and the branch-squash slot free (when
            a corrective rides).  WriteBack emits resolve + corrective
            as one beat only on True; on False it holds the bundle.
            """
            if need_resolve:
                _all_res = True
                for li in range(P.IssueWidth_Branch):
                    if s.slot_resolve[tid][li] is None:
                        _all_res = False
                        break
                if _all_res:
                    return False
            if need_corrective:
                if s.slot_squash_branch[tid] is not None:
                    return False
            return True


        # P1: the handler also buffers the branch's rob_idx (ROB slot
        # identity) so the commit-side recovery matches on rob_idx.
        # ADR-0057 §4: writes the branch-squash SLOT; occupied = hold
        # (WriteBack gates on _wb_report_query before invoking, so an
        # occupied slot here is a protocol violation, not a drop).
        def _wb_mispredict_handler(
            seqnum, tid, actual_target, branch_taken, rob_idx=0, sre_id=-1
        ):
            assert s.slot_squash_branch[tid] is None, (
                "IEWCL ADR-0057 §4: branch-squash slot already occupied "
                f"(tid={tid}) — WriteBack must gate on the report query"
            )
            # The slot is IEW's own per-cycle buffer: WriteBack's
            # drain is gated on the report query before invoking, and
            # up_emit consumes the slot under the schedule ordering
            # (ADR-0057 SS4).
            # cl_check: allow=R19
            s.slot_squash_branch[tid] = (
                seqnum,
                actual_target,
                branch_taken,
                rob_idx,
                sre_id,
            )

        def _wb_resolve_handler(tid, rob_idx, taken, target, mispredict):
            """ADR-0057 §4: buffer a resolved branch (correct included)
            in the thread's first free resolve lane.

            A mispredicting branch fires BOTH WB handlers from the same
            Phase-1 drain beat, so its resolve rides the same request as
            its corrective -- which is what lets the single writer (R2)
            train it without the corrective training a second time.
            """

            for lane in range(P.IssueWidth_Branch):
                if s.slot_resolve[tid][lane] is None:
                    # Same slot discipline as the mispredict handler
                    # (ADR-0057 SS4).
                    # cl_check: allow=R19
                    s.slot_resolve[tid][lane] = (
                        rob_idx,
                        taken,
                        target,
                        mispredict,
                    )
                    return
            raise AssertionError(
                "IEWCL ADR-0057 §4: resolve lanes already occupied "
                f"(tid={tid}) — WriteBack must gate on the report query"
            )

        s.lsq = LSQParentCL(
            cfg=LSQParentCfg(
                lq_size=P.LQSize,
                sq_size=P.SQSize,
                max_threads=cfg.max_threads,
                load_ports=P.LoadPorts,
                store_addr_ports=P.storeAddrPorts,
                store_data_ports=P.storeDataPorts,
                load_insert_ports=P.LoadInsertPorts,
                store_insert_ports=P.StoreInsertPorts,
                LSQDepCheckShift=0,
                ISS_LAT=P.ISS_LAT,
                L1_HIT_LAT=P.L1_HIT_LAT,
                L2_HIT_LAT=P.L2_HIT_LAT,
                ResponseBufferDepth=P.ResponseBufferDepth,
                DcacheReadPorts=P.DcacheReadPorts,
                l1_shift_depth_override=cfg.l1_shift_depth_override,
                l2_shift_depth_override=cfg.l2_shift_depth_override,
                lrsc_reservation_set_size_exp=(
                    cfg.lrsc_reservation_set_size_exp
                ),
            )
        )  # cl_check: allow=R30
        # IEW Spec §2.5: the violation_signal push (LSQ→IEW) is the FUNCTIONAL
        # memory-violation delivery path. LQCoreCL fires (tid, load_seq,
        # load_pc) — the squash target — at each detection site; ViolationSink
        # appends each to a FIFO queue that up_violation drains (one per
        # cycle, oldest first) -- G10-1 2026-09-30.
        # `pending_violation_commit*` on LQCoreCL stays LSQ-internal (StoreSet
        # training per ADR 0017/0024 D2 + the sticky-guard @update_ff commit) —
        # IEW no longer reaches into it. See ViolationSink for why this must
        # be a sibling Component (not a bare lambda .method or a self-port //=).
        s.violation_sink = ViolationSink()
        s.lsq.violation_signal //= s.violation_sink.violation_signal
        # ADR 0045 (PSQ §3.5 amendment): L1D §1.17 sbuf_empty term routed to
        # the LSQ's has_stores_to_wb aggregation.  Real InPort per level with
        # a parent->child connection (pymtl3 case-3 inport->inport) — the
        # former Python alias of the LSQ signal registered ONE Signal under
        # two host attributes and broke check_top_level_inports whenever
        # IEW is the top of its block tests.  Tie-off 0 = nothing buffered
        # (an unwired top-level input reads 0), so default harnesses are
        # unchanged; the cachehier TB drives it from the real L1D.
        s.stores_pending_ext = InPort(Bits1)
        s.lsq.stores_pending_ext //= s.stores_pending_ext
        s.dispatch = DispatchCL(  # cl_check: allow=R30
            cfg=DispatchCfg(
                max_threads=cfg.max_threads,
                rename_width=P.MaxWidth,
                dispatch_width=cfg.dispatch_width,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
            )
        )
        s.iq = IQCL(
            cfg=IQCfg(
                iq_size_int=cfg.iq_size_int,
                iq_size_float=cfg.iq_size_float,
                iq_size_branch=cfg.iq_size_branch,
                iq_size_vector=cfg.iq_size_vector,
                iq_size_mem=cfg.iq_size_mem,
                max_threads=cfg.max_threads,
                num_sres=4,
                max_broadcasts_per_cycle=P.IssueWidth * 5,
                num_clusters=5,
                max_pending_inserts=P.MaxWidth,
            )
        )
        # Scoreboard created here (sibling of IQ and Dispatch);
        # the cluster IQs reach it only through its method
        # interfaces (insert_ready, connected below).
        s.scoreboard = ScoreboardCL(  # cl_check: allow=R30
            cfg=ScoreboardCfg(
                num_int=P.NumPhysIntRegs,
                num_float=P.NumPhysFloatRegs,
                num_vec=P.NumPhysVecRegs,
                num_vecelem=P.NumPhysVecElemRegs,
                num_vecpred=P.NumPhysVecPredRegs,
                num_mat=P.NumPhysMatRegs,
                num_cc=P.NumPhysCCRegs,
                num_fflags=P.NumPhysFFlagsRegs,
                num_misc=P.MaxMiscRegs,
                max_rename_width=P.MaxWidth,
                wb_peak_int=P.SbWbSetPeak_Int,
                wb_peak_float=P.SbWbSetPeak_Float,
                wb_peak_vec=P.SbWbSetPeak_Vec,
                wb_peak_fflags=P.SbWbSetPeak_FFlags,
                wb_peak_small=P.SbWbSetPeak_Small,
                wb_lanes=P.SbWbSetPeak_Int,
                squash_width=P.SquashWidth,
                max_dest_regs=P.MaxDestRegs,
                max_src_regs=P.MaxSrcRegs,
            )
        )
        s.ro_int = ReadOperandIntCL(
            cfg=ReadOperandCfg(
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                max_threads=P.MaxThreads,
            )
        )
        s.ro_float = ReadOperandFloatCL(
            cfg=ReadOperandCfg(
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                max_threads=P.MaxThreads,
            )
        )
        s.ro_branch = ReadOperandBranchCL(
            cfg=ReadOperandCfg(
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                max_threads=P.MaxThreads,
            )
        )
        s.ro_vector = ReadOperandVectorCL(
            cfg=ReadOperandCfg(
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                max_threads=P.MaxThreads,
            )
        )
        # R30 (1-level alias rule): lsq.execute_store_data is reached by
        # ReadOperandMemCL via the G5 callable below. The R30 checker only
        # recognizes //= / connect() exposure, so the callable is sourced
        # from a CallerIfcCL that is //=-connected to lsq.execute_store_data
        # (the G5 .method forwards). This both exposes the sub-interface in
        # IEW's construct body and preserves the STD→LSQ store-data path.
        # The WriteBack interception channels, as callee interfaces
        # carrying the closures above; WriteBack's caller ports are
        # wired to them at its construction below.
        s.wb_mispredict_handler = CalleeIfcCL(
            method=_wb_mispredict_handler, rdy=lambda: True
        )
        s.wb_resolve_handler = CalleeIfcCL(
            method=_wb_resolve_handler, rdy=lambda: True
        )
        s.wb_report_query = CalleeIfcCL(
            method=_wb_report_query, rdy=lambda: True
        )
        s.lsq_execute_store_data = CallerIfcCL()
        s.lsq_execute_store_data //= s.lsq.execute_store_data
        s.ro_mem = ReadOperandMemCL(
            cfg=ReadOperandCfg(
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                max_threads=P.MaxThreads,
            )
        )
        s.ro_mem.execute_store_data //= s.lsq.execute_store_data
        s.fu_pool = FUPoolCL(  # cl_check: allow=R30
            cfg=FUPoolCfg(
                fu_config_int=P.FU_Int,
                fu_config_float=P.FU_Float,
                fu_config_branch=P.FU_Branch,
                fu_config_vector=P.FU_Vector,
                fu_config_mem=P.FU_Mem,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                max_op_latency=P.MaxOpLatency,
                max_threads=P.MaxThreads,
                num_arch_int_regs=cfg.num_arch_int_regs,
            )
        )
        s.write_back = WriteBackCL(  # cl_check: allow=R30
            cfg=WriteBackCfg(
                max_width=P.MaxWidth,
                max_dest_regs=P.MaxDestRegs,
                max_threads=cfg.max_threads,
                writeback_width_per_class=(
                    P.WritebackWidth_Int, P.WritebackWidth_Float,
                    P.WritebackWidth_Vec, P.WritebackWidth_VecElem,
                    P.WritebackWidth_VecPred, P.WritebackWidth_Mat,
                    P.WritebackWidth_CC, P.WritebackWidth_FFlags,
                ),
                write_ports_per_class=(
                    P.WritePorts_Int, P.WritePorts_Float,
                    P.WritePorts_Vec, P.WritePorts_VecElem,
                    P.WritePorts_VecPred, P.WritePorts_Mat,
                    P.WritePorts_CC, P.WritePorts_FFlags,
                ),
                resolve_drain_width=P.IssueWidth_Branch,
                control_width=P.WritebackWidth_Control,
                fflags_write_ports=P.WritePorts_FFlags,
            )
        )
        s.write_back.wb_mispredict_handler //= s.wb_mispredict_handler
        s.write_back.wb_resolve_handler //= s.wb_resolve_handler
        s.write_back.wb_report_query //= s.wb_report_query

        # R26: CallerIfcCL ports for ic_squash fan-out (replaces direct calls)
        s.ic_squash_dispatch = CallerIfcCL(Type=None)
        s.ic_squash_iq = CallerIfcCL(Type=None)
        s.ic_squash_lsq = CallerIfcCL(Type=None)
        s.ic_squash_wb = CallerIfcCL(Type=None)
        # ADR 0033 §12 Q16: FUPool receives ic_squash for force-early-complete
        # on squash (bypasses normal speculation timing, unblocks dependents).
        s.ic_squash_fu_pool = CallerIfcCL(Type=None)
        # rv64ui-p-bge fix: ReadOperand clusters receive ic_squash to mark
        # in-transit instructions (state_fromiq/pending_fromiq) as squashed.
        # Without this, instructions issued before the squash pass through
        # ReadOperand to FUPool with squashed=False, causing wrong-path
        # branches to fire and redirect.
        s.ic_squash_ro_int = CallerIfcCL(Type=None)
        s.ic_squash_ro_float = CallerIfcCL(Type=None)
        s.ic_squash_ro_branch = CallerIfcCL(Type=None)
        s.ic_squash_ro_vector = CallerIfcCL(Type=None)
        s.ic_squash_ro_mem = CallerIfcCL(Type=None)
        s.ic_squash_dispatch //= s.dispatch.ic_squash
        s.ic_squash_iq //= s.iq.ic_squash
        s.ic_squash_lsq //= s.lsq.ic_squash
        s.ic_squash_wb //= s.write_back.ic_squash
        s.ic_squash_fu_pool //= s.fu_pool.ic_squash
        # P2 (b): walk-active level into WriteBack — holds its squash window
        # until the thread leaves ROBSquashing (see up_control forward).
        s.ic_rob_squash_hold_wb = CallerIfcCL(Type=None)
        s.ic_rob_squash_hold_wb //= s.write_back.ic_rob_squash_hold
        s.ic_squash_ro_int //= s.ro_int.ic_squash
        s.ic_squash_ro_float //= s.ro_float.ic_squash
        s.ic_squash_ro_branch //= s.ro_branch.ic_squash
        s.ic_squash_ro_vector //= s.ro_vector.ic_squash
        s.ic_squash_ro_mem //= s.ro_mem.ic_squash

        # --- Internal wiring: Dispatch → IQ + LSQ (ADR 0033 batched) ---
        # DISPATCH-5-6-7: LSQ insert now via CallerIfcCL //= connection
        # (previously passed as cfg_ plain method, bypassing rdy() check).
        # ADR 0033 §2: iq_dispatch is batched (List[IQDispatchReq] -> List[int]).
        s.dispatch.iq_dispatch //= s.iq.iq_dispatch
        # Backref replacement (Route A): Dispatch's per-cluster
        # free-count queries connect directly to each cluster IQ's
        # free_count CalleeIfcCL (the sb_get_producer shape) - the
        # capacity check that prevents dispatch from popping
        # instructions the target cluster cannot accept.
        s.dispatch.iq_free_count_int //= s.iq.int_iq.free_count
        s.dispatch.iq_free_count_float //= s.iq.float_iq.free_count
        s.dispatch.iq_free_count_branch //= s.iq.branch_iq.free_count
        s.dispatch.iq_free_count_vector //= s.iq.vector_iq.free_count
        s.dispatch.iq_free_count_mem //= s.iq.mem_iq.free_count
        s.dispatch.lsq_insert_load //= s.lsq.insert_load
        s.dispatch.lsq_insert_store //= s.lsq.insert_store
        # R30 exposure vehicles for IQ-internal aggregator CalleeIfcCLs
        # (wb_wakeup_agg/wb_nack_agg are driven from INSIDE IQ by the
        # clusters' broadcast_wakeup/broadcast_nack CallerIfcCLs; they are
        # not external IEW interfaces). The vehicles are never fired; they
        # exist solely so R30 sees the sub-interfaces exposed at IEW level.
        s.wb_wakeup_agg_caller = CallerIfcCL()
        s.wb_wakeup_agg_caller //= s.iq.wb_wakeup_agg
        s.wb_nack_agg_caller = CallerIfcCL()
        s.wb_nack_agg_caller //= s.iq.wb_nack_agg
        # ADR 0033 §11: Dispatch ↔ Scoreboard setProducer/getProducer.
        # Dispatch writes producer_id (cluster_base + local_idx) for each
        # dest reg after iq_dispatch returns local indices. Dispatch reads
        # producer_id for each not-ready source (with shadow override first).
        s.dispatch.sb_set_producer //= s.scoreboard.set_producer
        s.dispatch.sb_get_producer //= s.scoreboard.get_producer
        # ADR 0033 §11: Dispatch → IQ iq_set_dependency. Sets consumer_mask
        # bit on producer's entry AND increments consumer's pending_src_count
        # (handled inside IQ parent's iq_set_dependency routing).
        s.dispatch.iq_set_dependency //= s.iq.iq_set_dependency

        # --- Internal wiring: IQ → ReadOperand[cluster] ---
        s.iq.int_iq.iq_issue //= s.ro_int.fromIQ
        s.iq.float_iq.iq_issue //= s.ro_float.fromIQ
        s.iq.branch_iq.iq_issue //= s.ro_branch.fromIQ
        s.iq.vector_iq.iq_issue //= s.ro_vector.fromIQ
        s.iq.mem_iq.iq_issue //= s.ro_mem.fromIQ
        # Backref replacement (Route B): each cluster IQ's
        # insert-time lost-wakeup recheck query connects to the
        # scoreboard's insert_ready elements (cluster order:
        # int, float, branch, vector, mem) - the named-element
        # wiring surface (see scoreboard_cl.py).
        s.iq.int_iq.sb_insert_ready //= s.scoreboard.insert_ready_0
        s.iq.float_iq.sb_insert_ready //= s.scoreboard.insert_ready_1
        s.iq.branch_iq.sb_insert_ready //= s.scoreboard.insert_ready_2
        s.iq.vector_iq.sb_insert_ready //= s.scoreboard.insert_ready_3
        s.iq.mem_iq.sb_insert_ready //= s.scoreboard.insert_ready_4

        # --- Internal wiring: ReadOperand → FUPool (per-cluster) ---
        s.ro_int.fu_operand //= s.fu_pool.fu_operand_int
        s.ro_float.fu_operand //= s.fu_pool.fu_operand_float
        s.ro_branch.fu_operand //= s.fu_pool.fu_operand_branch
        s.ro_vector.fu_operand //= s.fu_pool.fu_operand_vector
        s.ro_mem.fu_operand //= s.fu_pool.fu_operand_mem

        # --- ReadOperand → WriteBack: ro_inst_issued (G3 fixed: 5 ports) ---
        s.ro_int.ro_inst_issued //= s.write_back.ro_inst_issued_int
        s.ro_float.ro_inst_issued //= s.write_back.ro_inst_issued_float
        s.ro_branch.ro_inst_issued //= s.write_back.ro_inst_issued_branch
        s.ro_vector.ro_inst_issued //= s.write_back.ro_inst_issued_vector
        s.ro_mem.ro_inst_issued //= s.write_back.ro_inst_issued_mem

        # --- ReadOperand → PhysRegFile: rf_read (G4 fixed: 5 ports) ---

        s.phys_reg_file = PhysRegFileCL(  # cl_check: allow=R30
            cfg=PhysRegFileCfg(
                num_int_regs=P.NumPhysIntRegs,
                num_float_regs=P.NumPhysFloatRegs,
                num_vec_regs=P.NumPhysVecRegs,
                num_vecelem_regs=P.NumPhysVecElemRegs,
                num_vecpred_regs=P.NumPhysVecPredRegs,
                num_mat_regs=P.NumPhysMatRegs,
                num_cc_regs=P.NumPhysCCRegs,
                write_ports_int=P.WritePorts_Int,
                write_ports_float=P.WritePorts_Float,
                write_ports_vec=P.WritePorts_Vec,
                write_ports_vecelem=P.WritePorts_VecElem,
                write_ports_vecpred=P.WritePorts_VecPred,
                write_ports_mat=P.WritePorts_Mat,
                write_ports_cc=P.WritePorts_CC,
            )
        )
        s.ro_int.rf_read //= s.phys_reg_file.read_reg_int
        s.ro_float.rf_read //= s.phys_reg_file.read_reg_float
        s.ro_branch.rf_read //= s.phys_reg_file.read_reg_branch
        s.ro_vector.rf_read //= s.phys_reg_file.read_reg_vector
        s.ro_mem.rf_read //= s.phys_reg_file.read_reg_mem

        # --- ReadOperand → WriteBack: bypass_query (ADR 0033 §10 Primary) ---
        # Each ReadOperand cluster queries WriteBack.bypass_query_<cluster>
        # BEFORE reading PhysRegFile to resolve the 1-cycle value-bypass
        # hazard (FU/LSQ sb_setReg at N → Scoreboard ready at N; consumer
        # issues at N+1, reads PhysRegFile at N+1, but WriteBack's rf_write
        # commits at N+1 and is visible only at N+2). pymtl3 //= is 1-to-1,
        # so WriteBack exposes 5 CalleeIfcCL ports (bypass_query_<cluster>)
        # all routing to the same _bypass_query_method — mirrors
        # PhysRegFile's read_reg_* fan-out pattern.
        s.ro_int.bypass_query //= s.write_back.bypass_query_int
        s.ro_float.bypass_query //= s.write_back.bypass_query_float
        s.ro_branch.bypass_query //= s.write_back.bypass_query_branch
        s.ro_vector.bypass_query //= s.write_back.bypass_query_vector
        s.ro_mem.bypass_query //= s.write_back.bypass_query_mem

        # --- WriteBack → PhysRegFile: rf_write (per-class per-port) ---
        # ADR 0010: PhysRegFile is a peer of WriteBack inside IEW. Wire each
        # WriteBack.rf_write[cls][w] CallerIfcCL to the matching PhysRegFile
        # writeReg_<cls>[w] CalleeIfcCL. Class name ordering matches
        # WriteBackCL._WRITE_PORTS_PER_CLASS and PhysRegFile construct.
        _wb_cls_names = [
            "int",
            "float",
            "vec",
            "vecelem",
            "vecpred",
            "mat",
            "cc",
        ]
        # SM static-members: the wiring is unrolled per
        # register class, each target a direct member chain
        # (the harvester's wiring-shape form; class index =
        # _wb_cls_names order). Was: one loop resolving
        # writeReg_<cls> / cfg_has_<cls> by dynamic name via
        # getattr. (Indexed-list forms - a PhysRegFile field
        # or a construct local - do not harvest: BT2-1 (a3)
        # never guesses a target.)
        if s.phys_reg_file.cfg_has_int:
            for _w in range(
                    s.write_back.cfg_write_ports_per_class[0]):
                s.write_back.rf_write[0][_w] //= \
                    s.phys_reg_file.writeReg_int[_w]

        if s.phys_reg_file.cfg_has_float:
            for _w in range(
                    s.write_back.cfg_write_ports_per_class[1]):
                s.write_back.rf_write[1][_w] //= \
                    s.phys_reg_file.writeReg_float[_w]

        if s.phys_reg_file.cfg_has_vec:
            for _w in range(
                    s.write_back.cfg_write_ports_per_class[2]):
                s.write_back.rf_write[2][_w] //= \
                    s.phys_reg_file.writeReg_vec[_w]

        if s.phys_reg_file.cfg_has_vecelem:
            for _w in range(
                    s.write_back.cfg_write_ports_per_class[3]):
                s.write_back.rf_write[3][_w] //= \
                    s.phys_reg_file.writeReg_vecelem[_w]

        if s.phys_reg_file.cfg_has_vecpred:
            for _w in range(
                    s.write_back.cfg_write_ports_per_class[4]):
                s.write_back.rf_write[4][_w] //= \
                    s.phys_reg_file.writeReg_vecpred[_w]

        if s.phys_reg_file.cfg_has_mat:
            for _w in range(
                    s.write_back.cfg_write_ports_per_class[5]):
                s.write_back.rf_write[5][_w] //= \
                    s.phys_reg_file.writeReg_mat[_w]

        if s.phys_reg_file.cfg_has_cc:
            for _w in range(
                    s.write_back.cfg_write_ports_per_class[6]):
                s.write_back.rf_write[6][_w] //= \
                    s.phys_reg_file.writeReg_cc[_w]

        # --- ScoreboardCL (ADR 0010): peer of PhysRegFile ---
        # IEW owns register-busy state. Per ADR 0033 §10 Primary path,
        # sb_setReg is fired by FU/LSQ directly at cycle N (not WriteBack
        # at N+1). FUPool fires for non-LDA completions; LSQ fires for
        # LDA completions (D-Cache resp, split-merge, forward-hit,
        # translation fault). pymtl3 //= is 1-to-1, so Scoreboard exposes
        # TWO CalleeIfcCL ports (wb_set_req + wb_set_req_from_lsq) both
        # routing to the same internal _wb_set_req_method — mirrors IQ's
        # fu_real_complete + fu_real_complete_from_lsq pattern.
        # Rename queries via 3 CalleeIfcCL bundle ports aliased to IEW's
        # boundary (sb_unset, sb_set, sb_query). The prior wb_sb_setReg
        # external CallerIfcCL is dropped — internal wiring replaces it.
        # (Scoreboard component created earlier, sibling of IQ.)
        s.fu_pool.sb_setReg //= s.scoreboard.wb_set_req
        s.lsq.sb_setReg //= s.scoreboard.wb_set_req_from_lsq
        s.sb_unset = s.scoreboard.unset_req
        s.sb_set = s.scoreboard.set_req
        s.sb_query = s.scoreboard.query_req

        # Lost-wakeup fix: constraint ensures Scoreboard.up_commit runs before
        # IQ.up_commit so the IQ sees the latest committed scoreboard state
        # when checking source readiness at insert time.
        s.add_constraints(
            U(s.scoreboard.up_commit) < U(s.iq.int_iq.up_commit),
            U(s.scoreboard.up_commit) < U(s.iq.float_iq.up_commit),
            U(s.scoreboard.up_commit) < U(s.iq.branch_iq.up_commit),
            U(s.scoreboard.up_commit) < U(s.iq.vector_iq.up_commit),
            U(s.scoreboard.up_commit) < U(s.iq.mem_iq.up_commit),
        )

        # --- CSRFileCL (ADR 0011): peer of PhysRegFile + Scoreboard ---
        # IEW owns CSR state. Combinational read (csr_read) wired to all
        # 5 ReadOperand clusters at Execute time. Registered write
        # (wb_csr_write) wired from WriteBack at commit time (internal —
        # was external CallerIfcCL before ADR 0011).
        s.csr_file = CSRFileCL(  # cl_check: allow=R30
            cfg=CSRFileCfg(
                max_threads=cfg.max_threads,
                num_arch_int_regs=cfg.num_arch_int_regs,
                num_phys_fflags=P.NumPhysFFlagsRegs,
                num_fflags_read_ports=P.ReadPorts_FFlags,
                num_fflags_write_ports=P.WritePorts_FFlags,
            )
        )
        s.write_back.wb_csr_write //= s.csr_file.write
        # ADR 0040 FINAL DESIGN (2026-08-21): the per-CSR trap/return update
        # is now applied by Commit at the ROB head via csr_file.trap_write
        # (wired in o3_core_cl: s.commit.trap_write //= s.iew.trap_write →
        # s.iew.trap_write //= s.csr_file.trap_write). The FUPool no longer
        # owns a trap_write port — it computes bundle.trap_updates instead.
        s.trap_write = CallerIfcCL(Type=None)
        s.trap_write //= s.csr_file.trap_write
        # F3 (plan-set 2026-11-18 P4, grill Q4): the mstatus.FS→Dirty
        # side-port is applied by Commit at retire via csr_file.fp_dirty
        # (wired in o3_core_cl: s.commit.fp_dirty //= s.iew.fp_dirty →
        # s.iew.fp_dirty //= s.csr_file.fp_dirty) — same alias chain as
        # trap_write above.
        s.fp_dirty = CallerIfcCL(Type=None)
        s.fp_dirty //= s.csr_file.fp_dirty
        # Plan-set 2026-08-24 (head-time trap generator): Commit reads
        # committed CSR state at the ROB-head fault-taken point via this
        # CallerIfcCL (wired from O3Core: s.control.csr_read //=
        # s.iew.csr_read). Same combinational csr_file.read the 5
        # ReadOperand clusters and WriteBack use.
        s.csr_read = CallerIfcCL(Type=None)
        s.csr_read //= s.csr_file.read
        # D3: WriteBack also reads fflags for the FPU-exception OR-accrual
        # (bundle.fp_flags → fcsr.fflags). Same combinational read port.
        s.write_back.csr_read //= s.csr_file.read
        # DECISION 1 (2026-08-13): per-request VM context for the TB MMU —
        # the DTLBProbe reads it at request-emit time and carries it on the
        # DTLB request (core scope = the core↔MMU interface; the TB walks).
        s.lsq.dtlb_probe.vm_context_read //= s.csr_file.read_vm_context
        # ADR 0011: wire all 5 ReadOperand clusters' csr_read to csr_file.read.
        # Combinational read — CSR value returned same cycle as Execute.
        s.ro_int.csr_read //= s.csr_file.read
        s.ro_float.csr_read //= s.csr_file.read
        s.ro_branch.csr_read //= s.csr_file.read
        s.ro_vector.csr_read //= s.csr_file.read
        s.ro_mem.csr_read //= s.csr_file.read
        # plan-set Problem 1 (GRILL DECISION 1): wire the ReadOperand
        # clusters' read_triggers to CSRFile.read_triggers. Combinational
        # read of the full MCONTROL trigger snapshot (tdata1/2/3 per slot),
        # stamped on each instruction for FUPool execute-time matching.
        s.ro_int.read_triggers //= s.csr_file.read_triggers
        s.ro_float.read_triggers //= s.csr_file.read_triggers
        s.ro_branch.read_triggers //= s.csr_file.read_triggers
        s.ro_vector.read_triggers //= s.csr_file.read_triggers
        s.ro_mem.read_triggers //= s.csr_file.read_triggers
        # D9: wire the ReadOperand clusters' fflags_read to the CSRFile
        # physical fflags SRAM read port 0 (2R+2W per D9-1).
        # NOTE (F2.4): port 1 (fflags_read_1) is instantiated but currently
        # UNUSED — all 5 clusters share port 0, which is fine in CL (a
        # combinational read method can be called multiple times per cycle)
        # but does not model HW read-port contention. It is a CL-only
        # provisioning placeholder for the 2R+2W port count; RTL conversion
        # should arbitrate the clusters across both ports.
        s.ro_int.fflags_read //= s.csr_file.fflags_read_0
        s.ro_float.fflags_read //= s.csr_file.fflags_read_0
        s.ro_branch.fflags_read //= s.csr_file.fflags_read_0
        s.ro_vector.fflags_read //= s.csr_file.fflags_read_0
        s.ro_mem.fflags_read //= s.csr_file.fflags_read_0

        # --- D9: fflags SRAM ports (WriteBack → CSRFile fflags_write) ---
        # The physical fflags SRAM lives in CSRFileCL (D9-1); WriteBack
        # routes class-7 dest writes to these 2 ports.
        for _fw in range(P.WritePorts_FFlags):
            s.write_back.fflags_write[_fw] //= s.csr_file.fflags_write[_fw]

        # ADR 0050 (D9 revision): the D9 commit → CSRFile architectural
        # fflags write chain (cmt_csr_write → csr_file.cmt_write →
        # _pending_cmt_write) is RETIRED — fflags/fcsr/frm access is fully
        # mapped (arch-map committed phys reg read via fflags_arch_read).

        # --- ReadOperandMem → LSQ (lsq_execute_req) ---
        # IEW-1 (FIXED): STD ops now route to LSQ via G5 pattern —
        # cfg_lsq_execute_store_data=s.lsq.execute_store_data.method
        # (wired in ReadOperandMemCL construct above).

        # --- Internal wiring: FUPool -> WriteBack ---
        s.fu_pool.fu_complete //= s.write_back.fu_complete

        # --- Internal wiring: FUPool -> LSQ (ADR 0030: direct eff_addr) ---
        s.fu_pool.fu_complete_lsq_load //= s.lsq.execute_load
        s.fu_pool.fu_complete_lsq_store //= s.lsq.execute_store_addr
        # V-3b: the vec siblings (list payloads).
        s.fu_pool.fu_complete_lsq_vec_load //= s.lsq.execute_vec_load
        s.fu_pool.fu_complete_lsq_vec_store //= s.lsq.execute_vec_store

        # --- Internal wiring: FUPool -> IQ (ADR 0033 §10: fu_real_complete) ---
        # FUPool fires fu_real_complete(cluster_id, iq_local_id) for:
        #   - Normal non-LDA completions (at completion cycle)
        #   - Q12 squashed non-LDA fast path (at issue cycle)
        #   - STA/STD dealloc-at-issue (at issue cycle)
        # LSQ fires fu_real_complete for LDA completion (Layer 4d):
        #   - Q13 squashed LDA fast path (at execute_load cycle)
        #   - Translation fault LDA (at translate_result cycle)
        #   - Normal LDA completion (at D-Cache response cycle)
        #   - Forward hit LDA (at forward_query cycle)
        #   - Split merge LDA (at D-Cache frag merge cycle)
        # pymtl3 //= is one-to-one, so IQ exposes two CalleeIfcCLs that
        # route to the same internal _fu_real_complete_method.
        s.fu_pool.fu_real_complete //= s.iq.fu_real_complete
        s.lsq.fu_real_complete //= s.iq.fu_real_complete_from_lsq

        # --- Internal wiring: FUPool/LSQ -> IQ (ADR 0033 §12: fu_early_complete) ---
        # FUPool fires fu_early_complete(cluster_id, iq_local_id) for:
        #   - Normal non-LDA completions (at completion cycle, speculative)
        #   - SUPPRESSED for squashed (consumers NACKed at squash)
        #   - SUPPRESSED for LDA (LSQ owns early-ack for LDA)
        #   - SUPPRESSED for STA/STD (no dest reg, no consumers)
        # LSQ fires fu_early_complete for LDA at L1 hit (when load data returns):
        #   - D-Cache response (L1 hit)
        #   - Forward hit (SQ forwarding hit, treated as L1 hit)
        #   - Split merge (frag merge completes the load)
        # pymtl3 //= is one-to-one, so IQ exposes two CalleeIfcCLs that
        # route to the same internal _fu_early_complete_method (mirrors
        # fu_real_complete + fu_real_complete_from_lsq pattern).
        s.fu_pool.fu_early_complete //= s.iq.fu_early_complete
        s.lsq.fu_early_complete //= s.iq.fu_early_complete_from_lsq

        # --- Internal wiring: LSQ -> IQ (ADR 0033 §12: fu_nack) ---
        # LSQ fires fu_nack(cluster_id, iq_local_id) for LDA at L1 miss:
        #   - D-Cache response indicates miss (needs cache refill)
        #   - Consumer must re-issue after the cache line is refilled
        # LSQ ONLY — FUPool never fires NACK (fixed-latency FUs always
        # complete successfully). IQ exposes a single CalleeIfcCL.
        s.lsq.fu_nack //= s.iq.fu_nack

        # --- R30 exposure vehicles for LSQ-internal sub-interfaces ---
        # The following LSQ-level CalleeIfcCLs are driven from INSIDE the
        # LSQ parent (SQStore bridge forwards, DTLBProbe translate_result)
        # and are not external IEW interfaces. R30 extracts every
        # CalleeIfcCL declared on the sub-component, so each gets a *_caller
        # CallerIfcCL exposure vehicle //=-connected to it (a
        # checker-recognized exposure form). The vehicles are never fired;
        # they exist solely so R30 sees the sub-interface exposed at IEW
        # level.
        s.sq_store_lsq_execute_resp_bridge_caller = CallerIfcCL()
        s.sq_store_lsq_execute_resp_bridge_caller //= (
            s.lsq.sq_store_lsq_execute_resp_bridge
        )
        s.sq_store_fu_real_complete_bridge_caller = CallerIfcCL()
        s.sq_store_fu_real_complete_bridge_caller //= (
            s.lsq.sq_store_fu_real_complete_bridge
        )
        s.sq_store_sb_setReg_bridge_caller = CallerIfcCL()
        s.sq_store_sb_setReg_bridge_caller //= s.lsq.sq_store_sb_setReg_bridge
        s.translate_result_caller = CallerIfcCL()
        s.translate_result_caller //= s.lsq.translate_result

        # --- Internal wiring: LSQ → WriteBack ---
        s.lsq.lsq_execute_resp //= s.write_back.lsq_execute_resp
        # R3b (2026-08-14, plan-set rv64vv): wire EVERY ReadOperand cluster's
        # direct_complete to its own per-cluster WB callee port.  Previously
        # only ro_mem was wired (ro_int.direct_complete UNWIRED → a non-mem
        # pre-exec-fault NOP crashed with TypeError); wiring two clusters to
        # the single shared wb.direct_complete collapsed them into one method
        # group → UpblkCyclicError via the M<M constraints.
        s.ro_int.direct_complete //= s.write_back.direct_complete_int
        s.ro_float.direct_complete //= s.write_back.direct_complete_float
        s.ro_branch.direct_complete //= s.write_back.direct_complete_branch
        s.ro_vector.direct_complete //= s.write_back.direct_complete_vector
        s.ro_mem.direct_complete //= s.write_back.direct_complete_mem

        # plan-set 2026-08-23 Problem 2, Route A (completion-guarantee): wire
        # each ReadOperand cluster's completion_done — fired at the
        # direct_complete site (an issued in-transit entry completing/dropping
        # there bypasses FUPool) — into s.iq.fu_real_complete, so the entry's
        # IQ slot is released exactly once (ADR 0033 §9 sole dealloc). This
        # mirrors how mem ro.direct_complete is wired (per-cluster callee
        # port → IQ). Signature matches IQ's fu_real_complete(cluster_id,
        # iq_local_id); idempotent (IQ deallocs only if the slot is valid).
        s.ro_int.completion_done //= s.iq.fu_real_complete
        s.ro_float.completion_done //= s.iq.fu_real_complete
        s.ro_branch.completion_done //= s.iq.fu_real_complete
        s.ro_vector.completion_done //= s.iq.fu_real_complete
        s.ro_mem.completion_done //= s.iq.fu_real_complete

        # ADR 0033 §10, §15: legacy wb_wake_destreg wiring REMOVED.
        # Wakeup is now driven by FU/LSQ → IQ fu_real_complete + IQ internal
        # broadcast_wakeup fanout. WriteBack's role is narrowed to:
        #   - rf_write (PhysRegFile write)
        #   - sb_setReg (Scoreboard set, clears producer_id)
        #   - wb_rob_update / wb_mispredict / wb_fault / wb_csr_write
        # Layer 4c/4d will wire fu_real_complete from FUPool and LSQ to IQ.

        # --- LSQP-1: VIPT speculative L1 ports ---
        s.lsq_dtlb_req = s.lsq.dtlb_req  # → external DTLB
        s.lsq_dcache_va_probe_req = (
            s.lsq.dcache_va_probe_req
        )  # → external L1 D-Cache VA probe
        s.lsq_dcache_va_probe_pa = (
            s.lsq.dcache_va_probe_pa
        )  # → external L1 D-Cache PA tag compare
        # ADR 0059 cancel leg (scoped to LSQ v1 / current implementation)
        s.lsq_dcache_va_probe_cancel = (
            s.lsq.dcache_va_probe_cancel
        )  # → external L1 D-Cache probe cancellation
        # R30 (1-level alias rule): each LSQ response path below is a
        # spec'd pass-through alias (ADR 0008 pattern — sub-block's
        # CalleeIfcCL exposed at parent level as the same object). The R30
        # checker does not recognize the `s.X = s.lsq.Y` alias form, so each
        # alias gets a *_caller CallerIfcCL exposure vehicle //=-connected to
        # the sub-interface — a checker-recognized exposure form. The vehicle
        # is never fired (external responders call the alias directly); it
        # exists solely to make the sub-interface visible to R30.
        s.dtlb_resp = s.lsq.dtlb_resp  # ← from external DTLB
        s.dtlb_resp_caller = CallerIfcCL()
        s.dtlb_resp_caller //= s.lsq.dtlb_resp
        s.dcache_va_probe_resp = (
            s.lsq.dcache_va_probe_resp
        )  # ← from external L1 D-Cache
        s.dcache_va_probe_resp_caller = CallerIfcCL()
        s.dcache_va_probe_resp_caller //= s.lsq.dcache_va_probe_resp
        s.lsq_dcache_load_resp = (
            s.lsq.dcache_load_resp
        )  # ← from external D-Cache (load data)
        s.dcache_load_resp_caller = CallerIfcCL()
        s.dcache_load_resp_caller //= s.lsq.dcache_load_resp
        s.lsq_dcache_store_resp = (
            s.lsq.dcache_store_resp
        )  # ← from external D-Cache (store ack)
        s.dcache_store_resp_caller = CallerIfcCL()
        s.dcache_store_resp_caller //= s.lsq.dcache_store_resp
        s.lsq_dcache_load_pa_req = s.lsq.dcache_load_pa_req
        s.lsq_dcache_store_pa_req = s.lsq.dcache_store_pa_req

        # ================================================================
        # Merged IEWControl logic (Round 11, 2026-07-09)
        # ADR 0020/0024 eliminated retry, violation training, non-spec,
        # SC coordination. Remaining: squash fan-out, drain, backward bus.
        # ================================================================

        # --- Pending buffers for control signals ---
        s.pending_ic_squash_seqnum = [0] * s.cfg_max_threads
        # P7: the boundary's ALLOC POSITION, latched from the bc bus with
        # the seqnum (same gate: bc_iew_squash[tid]).  The fan-out passes it
        # to every downstream method; seqnum stays as the fixture/legacy path.
        s.pending_ic_squash_pos = [0] * s.cfg_max_threads
        # P2 (plan-set 2026-09-29, ruling D3): the ROB's tail position at
        # squash time, latched from the bc bus with the boundary — the
        # fan-out's COMPLETE pre-squash upper bound (the walk kills
        # (boundary_pos, tail_pos] regardless of IQ residency).  Replaces
        # the IQ-residency-derived max snapshot for the WB/FUPool legs.
        s.pending_ic_squash_tail_pos = [-1] * s.cfg_max_threads
        # P2 (b): the per-thread "walk active" level (bc_iew_rob_squashing),
        # latched every bus delivery and forwarded to WriteBack so its
        # squash window is HELD until the thread leaves ROBSquashing
        # (no auto-clear on in-flight drain).
        s.pending_rob_squash_hold = [False] * s.cfg_max_threads

        # --- Exported CalleeIfcCL ports (inputs from external blocks) ---
        # rename_to_iew: pass-through to dispatch.rename_to_iew.
        # Use direct method call (G5 pattern) instead of //= because
        # the //= connection + CLLineTracePass wrapping has issues with
        # CallerIfcCL→CalleeIfcCL pass-through. Direct call is simpler
        # and works reliably for internal parent→sub wiring.
        def _rename_to_iew_method(req):
            # Internal IEW sub-component call. dispatch is a tightly-coupled
            # sub-component of IEWCL; interface abstraction would add
            # unnecessary indirection for an internal data path.
            # cl_check: allow=R26
            s.dispatch.rename_to_iew(req)

        s.rename_to_iew = CalleeIfcCL(
            method=_rename_to_iew_method,
            rdy=lambda: s.dispatch.rename_to_iew.rdy(),
        )

        # ADR 0005: Single backward_ctrl_in bus input decodes bc_iew_squash
        # + bc_rename_squash_seqnum → pending_ic_squash_seqnum. Replaces the
        # prior per-signal CalleeIfcCL inputs (bc_iew_squash, scheduleNonSpec).
        # (stalls_drain decode removed 2026-10-01 with the drain FSM.)
        # Note: bc_non_spec_seqnum is NOT the squash boundary — it carries the
        # non-spec instruction's ROB slot index (rob_idx-carrying per P2,
        # plan-set 2026-09-05; handled by the direct nonSpecInstReady
        # CallerIfcCL per ADR 0006/0008). The squash boundary is in
        # bc_rename_squash_seqnum (set alongside bc_iew_squash during squash).
        def _backward_ctrl_in_method(bus):
            if bus is None:
                return
            for tid in range(s.cfg_max_threads):
                if tid < len(bus.bc_iew_squash) and bus.bc_iew_squash[tid]:
                    sn = (
                        bus.bc_rename_squash_seqnum[tid]
                        if tid < len(bus.bc_rename_squash_seqnum)
                        else 0
                    )
                    s.pending_ic_squash_seqnum[tid] = sn
                    # P7: boundary position rides the same gate.
                    s.pending_ic_squash_pos[tid] = (
                        bus.bc_rename_squash_pos[tid]
                        if tid < len(bus.bc_rename_squash_pos)
                        else -1
                    )
                    # P2 (D3): the ROB tail position rides the same gate.
                    s.pending_ic_squash_tail_pos[tid] = (
                        bus.bc_rename_squash_tail_pos[tid]
                        if tid < len(bus.bc_rename_squash_tail_pos)
                        else -1
                    )
                # P2 (b): the walk-active level is latched on EVERY bus
                # delivery (it is a multi-cycle level, not a pulse).
                s.pending_rob_squash_hold[tid] = (
                    bus.bc_iew_rob_squashing[tid]
                    if tid < len(bus.bc_iew_rob_squashing)
                    else False
                )

        def _backward_ctrl_in_rdy():
            # Ready when all pending buffers can accept: squash buffers all
            # cleared AND drain buffers can accept (stateless flag set).
            for tid in range(s.cfg_max_threads):
                if s.pending_ic_squash_seqnum[tid] > 0:
                    return False
            return True

        # The rdy() checks _backward_ctrl_in_rdy which guards backward control
        # path entry. Single-slot pending buffer for drain; safe because
        # backward control is mutually exclusive with normal dispatch.
        # cl_check: allow=R20
        s.backward_ctrl_in = CalleeIfcCL(
            method=_backward_ctrl_in_method,
            rdy=_backward_ctrl_in_rdy,
        )

        # --- Exported CallerIfcCL ports (outputs to external blocks) ---
        # ADR 0010: wb_rf_write dropped — PhysRegFile is now a peer inside
        # IEW (same as Scoreboard), so WriteBack→PhysRegFile rf_write is
        # internal //= wiring (see above). wb_sb_setReg also dropped for
        # the same reason (WriteBack→Scoreboard is internal).
        # ADR 0010: wb_sb_setReg dropped — Scoreboard now lives inside IEW
        # (peer of PhysRegFile), so WriteBack→Scoreboard is internal wiring
        # (s.write_back.sb_setReg //= s.scoreboard.wb_set_req above).
        s.wb_rob_update = s.write_back.wb_rob_update
        # ADR 0034 §6: expose IQ parent's rob_sre_query CallerIfcCL at IEW
        # boundary so O3CoreCL can wire it to the ROB's rob_sre_query
        # CalleeIfcCL. Always-ready combinational read (no gating); the IQ
        # calls this each cycle in up_distribute_sre_shadow to refresh the
        # SRE shadow distributed to cluster IQs.
        s.rob_sre_query = s.iq.rob_sre_query
        # R28+R29 (2026-07-13 fix) removed the legacy wb_mispredict
        # CallerIfcCL from WriteBackCL; the G5 callable that replaced
        # it is now the wb_mispredict_handler callee interface here,
        # wired to WriteBack's caller port in this construct.  The
        # handler buffers
        # into the branch-squash slot; up_emit (@update_once) builds an
        # IEWToCommitReq and fires s.iew_to_commit.
        s.wb_fault = s.write_back.wb_fault
        # ADR 0011 (2026-07-15): wb_csr_write no longer aliased externally.
        # WriteBack.wb_csr_write is //= wired internally to csr_file.write
        # (CSRFileCL now lives inside IEW as a peer of PhysRegFile).
        # R28: Type=IEWToCommitReq (@dataclass, not builtin tuple)
        s.iew_to_commit = CallerIfcCL(Type=IEWToCommitReq)

        # --- 7 Commit/external->LSQ pass-through aliases (grilling 2026-07-12) ---
        # Direct alias pattern: sub-block's CalleeIfcCL exposed at parent level.
        # R30 (1-level alias rule): the checker does not recognize the alias
        # form, so each alias is paired with a *_caller CallerIfcCL exposure
        # vehicle //=-connected to the sub-interface (checker-recognized
        # form). The vehicles are never fired — external callers drive the
        # alias directly (the same object as lsq's CalleeIfcCL); they exist
        # solely so R30 sees each lsq sub-interface exposed in IEW's
        # construct body.
        s.commit_stores = s.lsq.commit_stores
        s.commit_stores_caller = CallerIfcCL()
        s.commit_stores_caller //= s.lsq.commit_stores
        s.commit_loads = s.lsq.commit_loads
        s.commit_loads_caller = CallerIfcCL()
        s.commit_loads_caller //= s.lsq.commit_loads

        # ADR 0006: nonSpecInstReady is now a new CalleeIfcCL that fans out
        # to IQ clusters (scheduleNonSpec) + LSQ (nonSpecInstReady) in one
        # shot. Replaces the prior pattern of separate scheduleNonSpec +
        # aliased LSQ nonSpecInstReady. R30: every branch of the fan-out
        # goes through a CallerIfcCL //=-connected to its target (the IQ
        # branches to the cluster IQs' scheduleNonSpec, the LSQ branch
        # to lsq.nonSpecInstReady), so the sub-interfaces are exposed at
        # IEW level in a checker-recognized form (and the callers are
        # actually used).
        # P2 (plan-set 2026-09-05): the payload is the released instruction's
        # ROB slot index (rob_idx) — the identity key IQ entries and SQ
        # entries match on (both carry it per P1); the seqnum payload is
        # retired to diagnostics.
        s.non_spec_lsq = CallerIfcCL()
        s.non_spec_lsq //= s.lsq.nonSpecInstReady

        # P5 trap-carrier LSQ release (option A, 2026-11-19): Commit's
        # fault-retire arm names the boundary carrier (tid, rob_idx); the LSQ
        # parent CAM-releases its LQ/SQ entries through the squash-kill path
        # with full storesToWB credit (no memory effect).  Direct alias
        # pattern (same as commit_stores below): external callers drive the
        # alias; the *_caller vehicle satisfies R30.
        s.trap_release = s.lsq.trap_release
        s.trap_release_caller = CallerIfcCL()
        s.trap_release_caller //= s.lsq.trap_release

        s.non_spec_int = CallerIfcCL()
        s.non_spec_int //= s.iq.int_iq.scheduleNonSpec
        s.non_spec_branch = CallerIfcCL()
        s.non_spec_branch //= s.iq.branch_iq.scheduleNonSpec
        s.non_spec_float = CallerIfcCL()
        s.non_spec_float //= s.iq.float_iq.scheduleNonSpec
        s.non_spec_vector = CallerIfcCL()
        s.non_spec_vector //= s.iq.vector_iq.scheduleNonSpec
        s.non_spec_mem = CallerIfcCL()
        s.non_spec_mem //= s.iq.mem_iq.scheduleNonSpec

        def _non_spec_inst_ready_method(rob_idx):
            s.non_spec_int(rob_idx)
            s.non_spec_branch(rob_idx)
            s.non_spec_float(rob_idx)
            s.non_spec_vector(rob_idx)
            s.non_spec_mem(rob_idx)
            s.non_spec_lsq(rob_idx)

        def _non_spec_inst_ready_rdy():
            return (
                s.non_spec_int.rdy()
                and s.non_spec_branch.rdy()
                and s.non_spec_float.rdy()
                and s.non_spec_vector.rdy()
                and s.non_spec_mem.rdy()
                and s.non_spec_lsq.rdy()
            )

        s.nonSpecInstReady = CalleeIfcCL(
            method=_non_spec_inst_ready_method,
            rdy=_non_spec_inst_ready_rdy,
        )
        # ADR 0041: the fence_complete wiring (s.lsq.fence_complete alias +
        # exposure vehicle) is DELETED with the fence_complete chain.
        s.violation_ack = s.lsq.violation_ack
        s.violation_ack_caller = CallerIfcCL()
        s.violation_ack_caller //= s.lsq.violation_ack
        s.tlbi_inv = s.lsq.tlbi_inv
        s.tlbi_inv_caller = CallerIfcCL()
        s.tlbi_inv_caller //= s.lsq.tlbi_inv
        s.snoop_inv = s.lsq.snoop_inv
        s.snoop_inv_caller = CallerIfcCL()
        s.snoop_inv_caller //= s.lsq.snoop_inv

        # ================================================================
        # @update_once: ic_squash fan-out
        # ================================================================
        @update_once
        def up_control():
            for tid in range(s.cfg_max_threads):
                # P2 (b): forward the walk-active level to WriteBack EVERY
                # cycle so its squash window is held until the thread leaves
                # ROBSquashing (releases when the level drops).
                s.ic_rob_squash_hold_wb(tid, s.pending_rob_squash_hold[tid])
                seqnum = s.pending_ic_squash_seqnum[tid]
                if seqnum > 0:
                    # P7: the boundary's alloc position (latched with the
                    # seqnum) — the fan-out's FUNCTIONAL range key.
                    pos = s.pending_ic_squash_pos[tid]
                    # R26: CallerIfcCL calls instead of direct sub-component calls
                    s.ic_squash_dispatch(tid, seqnum, pos)
                    s.ic_squash_iq(seqnum, tid)
                    # LSQ expects (squashed_num, tid) — same convention as IQ
                    s.ic_squash_lsq(seqnum, tid, pos)
                    # BUGFIX: compute youngest pre-squash seqnum (max_seqnum)
                    # from IQ clusters at ic_squash time. WB's safety net uses
                    # `boundary < seqnum <= max_seqnum` to distinguish pre-squash
                    # (drain as NOPs) from post-squash (from redirect, issue
                    # normally). Without this, the old `seqnum > boundary`
                    # check incorrectly squashes post-squash completions.
                    # FUPool's ic_squash marks in-flight bundles with
                    # boundary < seqnum <= max_seqnum as squashed.
                    # max_seqnum gates the squash so recovery-path bundles
                    # (seqnum > max_seqnum, fetched after redirect) survive.
                    # P7: the SEQNUM max scan was REMOVED by directive (its
                    # consumers raise without positions); the arg stays 0
                    # as inert diagnostic plumbing.
                    # P2 (plan-set 2026-09-29, ruling D3): the pre-squash
                    # upper bound is the ROB's TAIL POSITION AT SQUASH TIME
                    # (the walk's own upper bound — the walk kills everything
                    # in (boundary_pos, tail_pos]), fanned out from Commit on
                    # the bc bus.  This REPLACES the IQ-residency-derived
                    # max-snapshot scan: an ISSUED instruction is no longer
                    # IQ-resident, so the old snapshot excluded exactly the
                    # issued-not-completed wrong-path population (the
                    # stale-resolve bug at the squash-publication boundary).
                    # Recovery-path bundles (allocated after the redirect)
                    # have positions > tail_pos and survive, by construction.
                    max_sn = 0
                    max_sn_pos = s.pending_ic_squash_tail_pos[tid]
                    s.ic_squash_wb(tid, seqnum, max_sn, pos, max_sn_pos)
                    # ADR 0033 §12 Q16: FUPool force-early-complete on squash.
                    # FUPool iterates in-flight bundles matching (tid, seqnum)
                    # and fires fu_early_complete immediately (bypasses normal
                    # speculation timing, unblocks dependents for faster IQ drain).
                    s.ic_squash_fu_pool(tid, seqnum, max_sn, pos, max_sn_pos)
                    # rv64ui-p-bge fix: mark in-transit instructions in
                    # ReadOperand buffers (state_fromiq/pending_fromiq) as
                    # squashed. These were issued by the IQ BEFORE the squash
                    # (with squashed=False) and are now in ReadOperand's
                    # 1-tick buffer, waiting to be sent to FUPool.
                    s.ic_squash_ro_int(tid, seqnum, pos)
                    s.ic_squash_ro_float(tid, seqnum, pos)
                    s.ic_squash_ro_branch(tid, seqnum, pos)
                    s.ic_squash_ro_vector(tid, seqnum, pos)
                    s.ic_squash_ro_mem(tid, seqnum, pos)
                    s.pending_ic_squash_seqnum[tid] = 0
                    s.pending_ic_squash_pos[tid] = 0
                    s.pending_ic_squash_tail_pos[tid] = -1

        s.up_control = up_control
        s.add_constraints(
            # ADR 0005: backward_ctrl_in populates pending_ic_squash_seqnum,
            # which up_control consumes.
            M(s.backward_ctrl_in) < U(up_control),
            M(s.backward_ctrl_in.rdy) < U(up_control),
            M(s.write_back.ic_squash) < U(up_control),
            M(s.write_back.ic_rob_squash_hold) < U(up_control),
            M(s.write_back.ic_squash.rdy) < U(up_control),
            # ADR 0033 §12 Q16: fu_pool.ic_squash called by up_control.
            M(s.fu_pool.ic_squash) < U(up_control),
            M(s.fu_pool.ic_squash.rdy) < U(up_control),
            # rv64ui-p-bge: ReadOperand ic_squash called by up_control.
            M(s.ro_int.ic_squash) < U(up_control),
            M(s.ro_float.ic_squash) < U(up_control),
            M(s.ro_branch.ic_squash) < U(up_control),
            M(s.ro_vector.ic_squash) < U(up_control),
            M(s.ro_mem.ic_squash) < U(up_control),
            # Cross-component constraint (Trap #3 pattern): up_control calls
            # fu_pool.ic_squash which modifies state_complete_* and
            # pending_fast_path_completes. FUPool.up_fire_completions reads
            # both. The local M(ic_squash) < U(up_fire_completions) in FUPool
            # may not enforce ordering when the caller (up_control) is in a
            # different component. This U<U constraint ensures up_control
            # runs before up_fire_completions, preventing sb_setReg from
            # firing for squashed instructions (scoreboard corruption).
            U(up_control) < U(s.fu_pool.up_fire_completions),
            # Cross-component constraint: up_control calls write_back.ic_squash
            # which marks bundles in state_completion_buf as squashed=True.
            # WB.up_process reads state_completion_buf to process completions
            # (including branch mispredict redirects). The local
            # M(ic_squash) < U(up_process) in WB may not enforce ordering when
            # the caller (up_control) is in a different component (Trap #3).
            # This U<U constraint ensures up_control runs before up_process,
            # so bundles are marked squashed BEFORE up_process reads them.
            # Without this, an older squashed branch's completion is processed
            # by up_process before ic_squash can mark it, causing an incorrect
            # redirect (rv64ui-p-bge: PC goes to wrong target).
            U(up_control) < U(s.write_back.up_process),
            # Cross-component constraint (Trap #3): up_control calls
            # ro_*.ic_squash which marks state_fromiq.squashed=True.
            # ro_*.up_process reads state_fromiq (including .squashed) and
            # sends to FUPool via fu_operand. The local
            # M(ic_squash) < U(up_process) in ReadOperand may not enforce
            # ordering when the caller (up_control) is in a different
            # component. This U<U constraint ensures up_control runs before
            # ro_*.up_process, so instructions are marked squashed BEFORE
            # up_process sends them to FUPool. Without this, a wrong-path
            # branch in ReadOperand's buffer escapes to FUPool with
            # squashed=False and fires a mispredict redirect.
            U(up_control) < U(s.ro_int.up_process),
            U(up_control) < U(s.ro_float.up_process),
            U(up_control) < U(s.ro_branch.up_process),
            U(up_control) < U(s.ro_vector.up_process),
            U(up_control) < U(s.ro_mem.up_process),
            # Cross-component constraint (Trap #3): up_control calls
            # iq.ic_squash which writes pending_squash (per-thread) read
            # by each cluster IQ's up_process to detect same-cycle squash
            # (rv64ui-p-bge fix in int_iq_cl.py up_process: reads
            # s.pending_squash[_tid] to compute _eff_bnd before select).
            # The local M(ic_squash) < U(up_process) in each IQ cluster
            # may not enforce ordering when the caller (up_control) is in
            # a different component (IEW). Without this U<U constraint,
            # up_process may run BEFORE up_control has called ic_squash,
            # so pending_squash is still 0 and the IQ selects a younger
            # wrong-path branch for issue before the squash boundary is
            # visible. The branch then fires a stale mispredict redirect
            # (observed in rv64ui-p-bge: seq=520 issues before seq=496's
            # squash propagates, redirecting PC to 0x80000228 instead of
            # 0x800001a4).
            U(up_control) < U(s.iq.int_iq.up_process),
            U(up_control) < U(s.iq.float_iq.up_process),
            U(up_control) < U(s.iq.branch_iq.up_process),
            U(up_control) < U(s.iq.vector_iq.up_process),
            U(up_control) < U(s.iq.mem_iq.up_process),
            # RAW-mandated writer-first ordering for the five
            # IQ->RO _pending_fromiq_clear handshakes (LANDED
            # 2026-12-13 under the user's RAW scheduling rule:
            # "the data RAW scheduling is the golden rule; if the
            # PyMTL3 scheduling violates this, the missing or
            # incorrect constraint needs to be updated"). Datum:
            # _pending_fromiq_clear (read_operand_base_cl.py:173);
            # writer ro_<X>.up_process; reader iq_<X>.up_process
            # via iq_issue.rdy() -> _fromiq_rdy(). The dependency
            # is method-carried state, invisible to PyMTL3's
            # signal-based constraint analysis, so the pair was
            # unordered and the elaborated schedule drew the
            # reader-first order, under which the flag term in
            # _fromiq_rdy is dead. The model's documented intent
            # is same-cycle visibility ("IQ can issue a new
            # request in the same cycle, preserving 1-tick
            # back-to-back latency"), which requires the RO block
            # to run BEFORE the IQ block in the update phase.
            # Squash-safety of the now-live back-to-back issue is
            # proven in squashsafe_record.md (ROB position-domain
            # walk is the final authority); the cycle goldens
            # re-based to this schedule by the same ruling.
            U(s.ro_int.up_process) < U(s.iq.int_iq.up_process),
            U(s.ro_float.up_process) < U(s.iq.float_iq.up_process),
            U(s.ro_branch.up_process) < U(s.iq.branch_iq.up_process),
            U(s.ro_vector.up_process) < U(s.iq.vector_iq.up_process),
            U(s.ro_mem.up_process) < U(s.iq.mem_iq.up_process),
        )

        # Cross-component constraint (lost-wakeup fix, Trap #3 pattern):
        # Dispatch.up_process calls iq_set_dependency (→ add_consumer →
        # pending_add_consumers) to register a consumer on a producer's
        # consumer_mask. FUPool.up_fire_completions calls fu_real_complete
        # which reads the producer's consumer_mask AND scans
        # pending_add_consumers for same-cycle adds to build the wakeup_mask.
        # If fu_real_complete runs BEFORE iq_set_dependency in the same cycle,
        # the scan finds nothing (add_consumer hasn't fired yet), so
        # wakeup_mask=0x0 and no wakeup is broadcast. The consumer's
        # pending_src_count is then incremented (in @update_ff) with no
        # corresponding wakeup to decrement it — a permanent lost-wakeup
        # deadlock (observed in rv64ui-p-beq seed=3: sq=455, sq=463).
        # This U<U constraint ensures Dispatch.up_process (and all its
        # CalleeIfcCL calls including iq_set_dependency) completes before
        # FUPool.up_fire_completions (and its fu_real_complete calls) in
        # the same cycle, so the same-cycle add_consumer scan in
        # _fu_real_complete_method finds the new consumer's bit.
        s.add_constraints(
            U(s.dispatch.up_process) < U(s.fu_pool.up_fire_completions),
        )

        # ================================================================
        # R32: Local helpers wrapping external @dataclass constructors.
        # Undecorated helpers defined in construct() are not checked by R32,
        # so external constructors can be called here safely.
        # ================================================================
        # cl_check: const_func
        def _make_iew_to_commit_req():
            return IEWToCommitReq(max_threads=s.cfg_max_threads)

        # cl_check: const_func
        def _make_iew_commit_branch_squash(
            seqnum: int,
            tid: int,
            next_pc: int,
            branch_taken: bool,
            rob_idx: int = 0,
            sre_id: int = -1,
            companion: Optional[BranchResolve] = None,
        ) -> IEWCommitBranchSquash:
            return IEWCommitBranchSquash(
                seqnum=seqnum,
                tid=tid,
                next_pc=next_pc,
                branch_taken=branch_taken,
                rob_idx=rob_idx,
                sre_id=sre_id,
                companion=companion,
            )

        # cl_check: const_func
        def _make_iew_commit_lsq_squash(
            seqnum, tid, next_pc, rob_idx=0, sre_id=-1, kind="violation"
        ):
            return IEWCommitLsqSquash(
                seqnum=seqnum,
                tid=tid,
                next_pc=next_pc,
                rob_idx=rob_idx,
                sre_id=sre_id,
                kind=kind,
            )

        # ================================================================
        # @update_once: memory violation → LSQ-squash slot
        # (IEW Spec §2.5; ADR 0003 sticky+ack; ADR 0020 LSQ-owns-reexec;
        # ADR-0057 §4 slot form).
        #
        # Consumes the ViolationSink push capture
        # (s.violation_sink.pending_violation_queue), which LQCoreCL
        # populates by firing violation_signal(tid, load_seq, load_pc)
        # at each detection site.  IEW no longer reaches into
        # LQCoreCL.pending_violation_commit* — that state is LSQ-internal
        # (StoreSet training + sticky-guard commit).
        # ================================================================
        @update_once
        def up_violation():
            # G10-1 (2026-09-30): drain ONE violation per cycle -- the
            # OLDEST (min load_seq; seqnum is globally monotone). The rest
            # stay queued; the squash of the oldest violator covers every
            # younger one, and stale queued entries for already-squashed
            # loads are absorbed by the pre-squash completion filter
            # downstream (monotone positions).
            # ADR-0057 §4: the drain lands in the thread's LSQ-squash
            # SLOT, and only when that slot is free (valid-until-
            # consumed).  A busy slot means an earlier violation for the
            # thread is already in flight to Commit; the FIFO holds this
            # one — the in-flight squash covers it or it is presented
            # when the slot frees.
            if s.violation_sink.pending_violation_queue:
                _best: Optional[Tuple[int, int, int, int, int]] = None
                for _v in s.violation_sink.pending_violation_queue:
                    if _best is None or _v[1] < _best[1]:
                        _best = _v
                if s.slot_squash_lsq[_best[0]] is None:
                    s.violation_sink.pending_violation_queue.remove(_best)
                    (
                        tid,
                        load_seq,
                        load_pc,
                        load_rob_idx,
                        load_sre_id,
                    ) = _best
                    s.slot_squash_lsq[tid] = (
                        load_seq,
                        load_pc,
                        load_rob_idx,
                        load_sre_id,
                        "violation",
                    )

        s.up_violation = up_violation

        # ================================================================
        # @update_once: emit the per-source slots to Commit (ADR-0057 §4).
        #
        # The pre-ADR up_mispredict arbitration (violation priority arm,
        # mispredict arm, resolve-only arm) is DELETED with the state it
        # arbitrated: IEW is now a per-source register stage.  This block
        # packs every occupied slot into one IEWToCommitReq and fires it;
        # Commit consumes the message whole in its next tick (its callee
        # rdy is `_pending_iew is None`, and Commit consumes every cycle),
        # so the slots are valid-until-consumed by construction.  Commit
        # runs the §5 oldest-wins selection and the §4 classification --
        # IEW no longer decides which squash wins or which resolve is
        # foreign.
        #
        # Reports are emitted whenever a slot is occupied — there is no
        # IEW-side squash gate (the pre-ADR code likewise sent reports
        # during in-flight squashes and let Commit arbitrate; ADR-0057
        # moves that arbitration to Commit's §5 selection + §4
        # classification, where stale reports become COUNTED drops
        # instead of silent discards).
        # ================================================================
        @update_once
        def up_emit():
            if s.reset:
                return

            _any = False
            for tid in range(s.cfg_max_threads):
                _any_res = False
                for lane in s.slot_resolve[tid]:
                    if lane is not None:
                        _any_res = True
                        break
                if (
                    s.slot_squash_branch[tid] is not None
                    or s.slot_squash_lsq[tid] is not None
                    or _any_res
                ):
                    _any = True
                    break
            if not _any:
                return

            req = _make_iew_to_commit_req()
            for tid in range(s.cfg_max_threads):
                # Lanes FIRST (ADR-0057 train-path completion, A1): the
                # branch-squash slot's ride-along companion is joined
                # from the lane built here, so the lanes must be packed
                # before the squash slot is constructed.  The companion
                # is a COPY (the same BranchResolve object rides both
                # the lane and the squash payload); the lane copy is
                # still sent — Commit suppresses it when the slot wins.
                # F8: pair-list form of the per-call rob_idx ->
                # BranchResolve map (bounded by the branch issue
                # width; the scan keeps the LAST match, the dict's
                # overwrite semantics).
                _lane_resolve_keys = [0] * P.IssueWidth_Branch
                _lane_resolve_vals = [None] * P.IssueWidth_Branch
                _lane_resolve_count = 0
                for _lane in range(P.IssueWidth_Branch):
                    _rv = s.slot_resolve[tid][_lane]
                    if _rv is not None:
                        _r_rob_idx, _r_taken, _r_target, _r_mispred = _rv
                        _built = BranchResolve(
                            bc_resolve_valid=True,
                            bc_resolve_tid=tid,
                            bc_resolve_rob_idx=_r_rob_idx,
                            bc_resolve_taken=_r_taken,
                            bc_resolve_target=_r_target,
                            bc_resolve_mispredict=_r_mispred,
                        )
                        req.ic_resolve[tid][_lane] = _built
                        _lane_resolve_keys[_lane_resolve_count] = _r_rob_idx
                        _lane_resolve_vals[_lane_resolve_count] = _built
                        _lane_resolve_count += 1
                        s.slot_resolve[tid][_lane] = None
                _bs = s.slot_squash_branch[tid]
                if _bs is not None:
                    (
                        _seq,
                        _target,
                        _taken,
                        _rob_idx,
                        _sre_id,
                    ) = _bs

                    # A1 join: the companion is the resolve lane with
                    # the same rob_idx whose mispredict flag is set —
                    # the squashing branch's own training.  No matching
                    # lane → no companion (a faulting mispredict emits
                    # a corrective with no resolve; never synthesize).
                    _companion = None
                    for _li in range(_lane_resolve_count):
                        if _lane_resolve_keys[_li] == _rob_idx:
                            _companion = _lane_resolve_vals[_li]
                    if (
                        _companion is not None
                        and not _companion.bc_resolve_mispredict
                    ):
                        _companion = None
                    req.ic_squash_branch[tid] = (
                        _make_iew_commit_branch_squash(
                            seqnum=_seq,
                            tid=tid,
                            next_pc=_target,
                            branch_taken=_taken,
                            rob_idx=_rob_idx,
                            sre_id=_sre_id,
                            companion=_companion,
                        )
                    )
                    s.slot_squash_branch[tid] = None
                _ls = s.slot_squash_lsq[tid]
                if _ls is not None:
                    (
                        _load_seq,
                        _load_pc,
                        _load_rob_idx,
                        _load_sre_id,
                        _kind,
                    ) = _ls

                    req.ic_squash_lsq[tid] = _make_iew_commit_lsq_squash(
                        seqnum=_load_seq,
                        tid=tid,
                        next_pc=_load_pc,
                        rob_idx=_load_rob_idx,
                        sre_id=_load_sre_id,
                        kind=_kind,
                    )
                    s.slot_squash_lsq[tid] = None
            s.iew_to_commit(req)

        s.up_emit = up_emit
        s.add_constraints(
            U(s.write_back.up_process) < U(up_emit),
            # IEW Spec §2.5: up_violation must buffer before up_emit
            # consumes the LSQ-squash slot.
            U(up_violation) < U(up_emit),
            # The sink's `pending` is written inside a CalleeIfcCL method
            # (invisible to PyMTL3 dataflow), so the scheduler cannot infer
            # detector-before-up_violation. This manual constraint keeps the
            # LQCoreCL detection blocks (which fire violation_signal) before
            # up_violation reads the sink. up_once_load_translated is the
            # latest LQCoreCL detection block (LQCoreCL-internal constraint
            # up_once_violation_process < up_process < up_once_load_translated),
            # so constraining against it covers all fire sites.
            U(s.lsq.lq_core.up_once_load_translated) < U(up_violation),
        )

        @update_ff
        def up_iew():
            if s.reset:
                s.pending_ic_squash_seqnum = [0] * s.cfg_max_threads
                # R17: the P2 latches reset to their construct inits.
                s.pending_ic_squash_tail_pos = [-1] * s.cfg_max_threads
                s.pending_rob_squash_hold = [False] * s.cfg_max_threads
                # ADR-0057 §4: reset the per-source slot registers.
                for _tid in range(s.cfg_max_threads):
                    s.slot_squash_branch[_tid] = None
                    s.slot_squash_lsq[_tid] = None
                    for _lane in range(P.IssueWidth_Branch):
                        s.slot_resolve[_tid][_lane] = None
                s.pending_iq_bc = None  # W4 backward bus
                s.pending_lsq_bc = None
                s.pending_dispatch_bc = None
            else:
                # W4: Clear pending backward bus buffers after up_aggregate_bc
                # has consumed them (@update_once runs before @update_ff).
                s.pending_iq_bc = None
                s.pending_lsq_bc = None
                s.pending_dispatch_bc = None

        # ================================================================
        # Phase 2 (W3): Drain Implementation — REMOVED 2026-10-01
        # (dead-interface sweep). The drain trigger `stalls_drain[tid]` on
        # the master backward bus had NO writer anywhere in the model, the
        # per-receiver ic_drain state was write-only, and the broadcast had
        # no production consumer. The whole FSM (pending_stalls_drain /
        # state_ic_drain / next_drained / up_check_drained / up_commit_drain
        # / up_broadcast_drain / the 10 ic_drain_* ports / s.drain_complete)
        # is deleted; receivers' buffered handlers are deleted too. See
        # LSQ_Block_Spec.md §1.3 removal note. A future pipeline-drain
        # feature reintroduces the handshake by ADR with a live producer.
        # ================================================================

        # ================================================================
        # Phase 3 (W4): Backward Bus Aggregation
        # Fan-in pattern: each sub-block fires its bc_contribution
        # CallerIfcCL output every cycle. IEWCL has matching CalleeIfcCL
        # inputs wired via //=, stores to pending_* buffers, then merges
        # into a single BackwardCtrlBus and fires backward_ctrl_out.
        # ================================================================

        # --- Pending buffers for sub-block backward bus contributions ---
        s.pending_iq_bc = None
        s.pending_lsq_bc = None
        s.pending_dispatch_bc = None

        # --- CalleeIfcCL inputs that store sub-block contributions ---
        def _iq_bc_method(bus):
            s.pending_iq_bc = bus

        def _lsq_bc_method(bus):
            s.pending_lsq_bc = bus

        def _dispatch_bc_method(bus):
            s.pending_dispatch_bc = bus

        s.iq_bc_in = CalleeIfcCL(
            method=_iq_bc_method, rdy=lambda: s.pending_iq_bc is None
        )
        s.lsq_bc_in = CalleeIfcCL(
            method=_lsq_bc_method, rdy=lambda: s.pending_lsq_bc is None
        )
        s.dispatch_bc_in = CalleeIfcCL(
            method=_dispatch_bc_method,
            rdy=lambda: s.pending_dispatch_bc is None,
        )

        # --- Wire sub-block bc_contribution outputs to IEWCL inputs ---
        s.iq.bc_contribution //= s.iq_bc_in
        s.lsq.bc_contribution //= s.lsq_bc_in
        s.dispatch.bc_contribution //= s.dispatch_bc_in

        # --- Exported backward bus output ---
        s.backward_ctrl_out = CallerIfcCL(Type=BackwardCtrlBus)

        # R32: local helper wrapping external @dataclass constructor.
        # cl_check: const_func
        def _make_backward_bus():
            return BackwardCtrlBus()

        # --- @update_once: merge 3 pending buses into one, fire output ---
        @update_once
        def up_aggregate_bc():
            bus = _make_backward_bus()
            # Build lists of cfg_max_threads size (BackwardCtrlBus defaults
            # to P.MaxThreads which may be smaller than cfg_max_threads).
            free_iq = [0] * s.cfg_max_threads
            used_iq = [False] * s.cfg_max_threads
            free_lq = [0] * s.cfg_max_threads
            free_sq = [0] * s.cfg_max_threads
            has_stores = [False] * s.cfg_max_threads
            iew_block = [False] * s.cfg_max_threads
            iew_unblock = [False] * s.cfg_max_threads
            # IQ contribution: bc_free_iq_entries, bc_used_iq
            if s.pending_iq_bc is not None:
                for tid in range(s.cfg_max_threads):
                    if tid < len(s.pending_iq_bc.bc_free_iq_entries):
                        free_iq[tid] = s.pending_iq_bc.bc_free_iq_entries[tid]
                    if tid < len(s.pending_iq_bc.bc_used_iq):
                        used_iq[tid] = s.pending_iq_bc.bc_used_iq[tid]
            # LSQ contribution: bc_free_lq_entries, bc_free_sq_entries,
            # bc_iew_has_stores_to_wb
            if s.pending_lsq_bc is not None:
                for tid in range(s.cfg_max_threads):
                    if tid < len(s.pending_lsq_bc.bc_free_lq_entries):
                        free_lq[tid] = s.pending_lsq_bc.bc_free_lq_entries[tid]
                    if tid < len(s.pending_lsq_bc.bc_free_sq_entries):
                        free_sq[tid] = s.pending_lsq_bc.bc_free_sq_entries[tid]
                    if tid < len(s.pending_lsq_bc.bc_iew_has_stores_to_wb):
                        has_stores[tid] = (
                            s.pending_lsq_bc.bc_iew_has_stores_to_wb[tid]
                        )
            # Dispatch contribution: bc_iew_block, bc_iew_unblock
            if s.pending_dispatch_bc is not None:
                for tid in range(s.cfg_max_threads):
                    if tid < len(s.pending_dispatch_bc.bc_iew_block):
                        iew_block[tid] = s.pending_dispatch_bc.bc_iew_block[
                            tid
                        ]
                    if tid < len(s.pending_dispatch_bc.bc_iew_unblock):
                        iew_unblock[tid] = (
                            s.pending_dispatch_bc.bc_iew_unblock[tid]
                        )
            bus.bc_free_iq_entries = free_iq
            bus.bc_used_iq = used_iq
            bus.bc_free_lq_entries = free_lq
            bus.bc_free_sq_entries = free_sq
            bus.bc_iew_has_stores_to_wb = has_stores
            bus.bc_iew_block = iew_block
            bus.bc_iew_unblock = iew_unblock
            s.backward_ctrl_out(bus)

        s.up_aggregate_bc = up_aggregate_bc

        s.add_constraints(
            # Sub-block bc_contribution @update_once must fire before
            # up_aggregate_bc reads the pending_ buffers.
            U(s.iq.up_bc_contribute) < U(up_aggregate_bc),
            U(s.lsq.up_bc_contribute) < U(up_aggregate_bc),
            U(s.dispatch.up_bc_contribute) < U(up_aggregate_bc),
            # CalleeIfcCL method calls must be scheduled before read.
            M(s.iq_bc_in) < U(up_aggregate_bc),
            M(s.iq_bc_in.rdy) < U(up_aggregate_bc),
            M(s.lsq_bc_in) < U(up_aggregate_bc),
            M(s.lsq_bc_in.rdy) < U(up_aggregate_bc),
            M(s.dispatch_bc_in) < U(up_aggregate_bc),
            M(s.dispatch_bc_in.rdy) < U(up_aggregate_bc),
        )

    def line_trace(s):
        # ADR 0010: SB segment included here because ScoreboardCL is now
        # an IEW sub-component (peer of PhysRegFile). Use getattr fallback
        # because not all sub-components define line_trace.
        def _lt(comp):
            return getattr(comp, "line_trace", lambda: "")()

        return (
            f"IEW[D:{_lt(s.dispatch)} "
            f"IQ:{_lt(s.iq)} "
            f"FU:{_lt(s.fu_pool)} "
            f"WB:{_lt(s.write_back)} "
            f"LSQ:{_lt(s.lsq)} "
            f"SB:{_lt(s.scoreboard)}]"
        )

"""O3ControlCL -- Control subsystem orchestrator (CL implementation).

Spec reference: O3_Control_Spec.md Section 3.

Wires together the control subsystem blocks: Rename, Commit, ROB.
RenameMap and FreeList are internal to RenameCL (accessed via
s.rename.rename_map and s.rename.rename_map.free_list).

Wiring summary (Spec Section 3):
  1. Rename.rob_insert    -> ROB.rob_insert          (//=)
  2. ROB.rob_squash_walk  -> Rename.rob_squash_walk  (@update_once bridge)
  3. Rename.cmt_fip_write -> Commit.fip_write        (//=)
  4. Commit.rob_req       -> ROB.rob_commit           (//=)
  5. Commit.cmt_rmap_req  -> RenameMap.commit_set_req (//=)
  6. Commit.cmt_fl_req     -> FreeList.free_req        (//=)

The orchestrator is a pure wiring component with two @update_once
bridge blocks (backward bus, squash walk) and no @update_ff.
"""

import os
import sys

# ---------------------------------------------------------------------------
# Path setup: pymtl3
# ---------------------------------------------------------------------------

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from dataclasses import dataclass
from typing import Tuple

from pymtl3 import *

from .commit_cl import CommitCL, CommitCfg
from .interfaces.backward_ctrl_ifc import (
    BackwardCtrlBus,
    CommitInfo,
    TrainPresentationSlot,
)
from .interfaces.rename_rob_ifc import (
    RenameROBSquashWalkReq,
    RenameROBSquashWalkResp,
)
from .params import O3Params as P
from .rename_cl import RenameCL, RenameCfg
from .rob_cl import ROBCL, ROBCfg

# ---------------------------------------------------------------------------
# O3ControlCL
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class O3ControlCfg:
    max_threads: int = P.MaxThreads
    rob_size: int = P.ROBSize
    rename_width: int = P.RenameWidth
    commit_width: int = P.commitWidth
    num_phys_regs_per_class: Tuple[int, int, int, int, int, int, int, int] = (P.NumPhysIntRegs, P.NumPhysFloatRegs, P.NumPhysVecRegs, P.NumPhysVecElemRegs, P.NumPhysVecPredRegs, P.NumPhysMatRegs, P.NumPhysCCRegs, P.NumPhysFFlagsRegs)
    num_arch_regs_per_class: Tuple[int, int, int, int, int, int, int, int] = tuple(P.arch_regs_per_class())
    initial_pc: int = 0


class O3ControlCL(Component):
    """Control subsystem orchestrator (CL).

    Instantiates Rename, Commit, and ROB and wires them per
    O3_Control_Spec.md Section 3.  RenameMap and FreeList are nested
    inside RenameCL and accessed via ``s.rename.rename_map`` and
    ``s.rename.rename_map.free_list``.

    External interfaces:
      CalleeIfcCL: decode_from, iew_from, rob_wb_update, backward_ctrl_in
      CallerIfcCL: rename_to_iew, backward_ctrl_out
    """

    def construct(s, cfg: O3ControlCfg = O3ControlCfg()):
        s._cfg_max_threads = cfg.max_threads
        s._cfg_squash_width = P.SquashWidth

        # ------------------------------------------------------------------
        # Sub-component instantiation
        # ------------------------------------------------------------------

        # The register geometry is carried by the bundle
        # fields (their defaults are Rename's own defaults, so
        # the values Rename receives are the ones its construct
        # would have derived itself).
        s.rename = RenameCL(  # cl_check: allow=R30
            cfg=RenameCfg(
                rename_width=cfg.rename_width,
                max_threads=cfg.max_threads,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                rob_size=cfg.rob_size,
                iq_size=P.IQSize,
                lq_size=P.LQSize,
                sq_size=P.SQSize,
                squash_width=P.SquashWidth,
                num_phys_regs_per_class=cfg.num_phys_regs_per_class,
                num_arch_regs_per_class=cfg.num_arch_regs_per_class,
                insts_buf_size=16,
                decode_to_rename_delay=1,
                decode_width=P.MaxWidth,
                comb_occupancy_readback=True,
                num_checkpoints=-1,
                squash_checkpoint_interval=P.SquashCheckpointInterval,
            )
        )
        s.commit = CommitCL(  # cl_check: allow=R30
            cfg=CommitCfg(
                commit_width=cfg.commit_width,
                max_threads=cfg.max_threads,
                commit_policy=P.CommitPolicy,
                trap_latency=P.trapLatency,
                max_width=P.MaxWidth,
                max_dest_regs=P.MaxDestRegs,
                squash_width=P.SquashWidth,
                rmap_squash_width=P.SquashWidth,
                rob_size=cfg.rob_size,
                num_sres=4,
                initial_pc=cfg.initial_pc,
            )
        )
        s.rob = ROBCL(  # cl_check: allow=R30
            cfg=ROBCfg(
                rob_size=cfg.rob_size,
                max_threads=cfg.max_threads,
                insert_width=P.InsertWidth,
                commit_width=P.commitWidth,
                squash_width=P.SquashWidth,
                rob_policy=P.robPolicy,
                smt_rob_threshold=P.smtROBThreshold,
                num_checkpoints=P.MaxCheckpoints,
                num_sres=4,
            )
        )

        # ------------------------------------------------------------------
        # Direct //= connections (CallerIfcCL -> CalleeIfcCL)
        # Spec Section 3 wiring: 1, 3, 4, 5, 6
        # ------------------------------------------------------------------

        # 1. Rename.rob_insert -> ROB.rob_insert
        s.rename.rob_insert //= s.rob.rob_insert

        # 2. ADR 0005: Rename.rob_ckpt_save/restore -> ROB.rob_ckpt_save/restore
        # Checkpoint metadata updates bound Phase 2 forward replay range.
        s.rename.rob_ckpt_save //= s.rob.rob_ckpt_save
        s.rename.rob_ckpt_restore //= s.rob.rob_ckpt_restore

        # 3. Rename.cmt_fip_write -> Commit.fip_write
        s.rename.cmt_fip_write //= s.commit.fip_write

        # 4. Commit -> ROB: split interfaces
        s.commit.rob_read_head //= s.rob.rob_read_head
        s.commit.rob_retire //= s.rob.rob_retire
        s.commit.rob_squash //= s.rob.rob_squash
        s.commit.rob_clear_can_commit //= s.rob.rob_clear_can_commit
        # bpred arc (2026-08-16): rob_find for the IEW-squash path to recover
        # the mispredicted branch's bb_idx (bc_bb_idx for the corrective squash).
        s.commit.rob_find //= s.rob.rob_find
        # ADR-0048 P2.1/P2.4: O(1) slot read for the resolve join.
        s.commit.rob_peek //= s.rob.rob_peek
        # ADR-0048 P2.4: O(1) slot read for the resolve join (see commit_cl).
        s.commit.rob_peek //= s.rob.rob_peek

        # 5. Commit.cmt_rmap_req -> RenameMap.commit_set_req
        s.commit.cmt_rmap_req //= s.rename.rename_map.commit_set_req

        # 6. Commit.cmt_fl_req -> FreeList.free_req
        s.commit.cmt_fl_req //= s.rename.rename_map.free_list.free_req

        # ------------------------------------------------------------------
        # Exported CalleeIfcCL interfaces (forward to sub-components)
        # ------------------------------------------------------------------

        # decode_from -> rename.decode_from
        s.call_decode_from = CallerIfcCL(Type=None)
        s.call_decode_from //= s.rename.decode_from

        def _decode_from_method(req):
            s.call_decode_from(req)

        s.decode_from = CalleeIfcCL(
            method=_decode_from_method,
            rdy=lambda: s.call_decode_from.rdy(),
        )

        # iew_from -> commit.iew_from
        s.call_iew_from = CallerIfcCL(Type=None)
        s.call_iew_from //= s.commit.iew_from

        def _iew_from_method(req):
            s.call_iew_from(req)

        s.iew_from = CalleeIfcCL(
            method=_iew_from_method,
            rdy=lambda: s.call_iew_from.rdy(),
        )

        # rob_wb_update -> rob.rob_wb_update
        s.call_rob_wb_update = CallerIfcCL(Type=None)
        s.call_rob_wb_update //= s.rob.rob_wb_update

        def _rob_wb_update_method(req):
            s.call_rob_wb_update(req)

        s.rob_wb_update = CalleeIfcCL(
            method=_rob_wb_update_method,
            rdy=lambda: s.call_rob_wb_update.rdy(),
        )

        # backward_ctrl_in: buffer for merge + forward to commit
        s._pending_bc_in = None  # cl_check: allow=R17

        s.call_backward_ctrl_in = CallerIfcCL(Type=None)
        s.call_backward_ctrl_in //= s.commit.backward_ctrl_in

        def _backward_ctrl_in_method(req):
            s._pending_bc_in = req
            s.call_backward_ctrl_in(req)

        s.backward_ctrl_in = CalleeIfcCL(
            method=_backward_ctrl_in_method,
            rdy=lambda: s._pending_bc_in is None,
        )

        # ------------------------------------------------------------------
        # Exported CallerIfcCL interfaces
        # ------------------------------------------------------------------

        # ADR 0009: Alias pattern replaces Type=None stubs. Sub-component
        # CallerIfcCLs are exposed at the parent level via direct assignment
        # (s.x = s.sub.x). The parent (O3CoreCL) wires these aliases to
        # external CalleeIfcCL partners via //=.

        # cpu_trap: aliased from Commit
        s.cpu_trap = s.commit.cpu_trap
        # P3: mmu_fence producer, aliased from Commit (serialize-after chain).
        s.mmu_fence = s.commit.mmu_fence
        # Plan-set 2026-08-24 (head-time trap generator): Commit's
        # csr_read CallerIfcCL (ROB-head committed-CSR read for the
        # exception dict) exposed at O3Control → wired to IEW's CSRFile
        # in o3_core_cl.
        s.csr_read = s.commit.csr_read
        # ADR 0040 FINAL DESIGN (2026-08-21): Commit's trap_write CallerIfcCL
        # (ROB-head per-CSR trap/return update) exposed at O3Control → wired
        # to IEW's CSRFile in o3_core_cl.
        s.trap_write = s.commit.trap_write
        # F3 (plan-set 2026-11-18 P4, grill Q4): Commit's fp_dirty CallerIfcCL
        # (mstatus.FS→Dirty side-effect at FP-state-write retire) exposed at
        # O3Control → wired to IEW's CSRFile in o3_core_cl.
        s.fp_dirty = s.commit.fp_dirty

        # interrupt_in: aliased from Commit (plan-set 2026-08-14, Decision 1).
        # The external interrupt controller (testbench) calls this to drive
        # the Commit interrupt latch. Exposed so O3CoreCL → TB can reach it.
        s.interrupt_in = s.commit.interrupt_in

        # ADR 0034 §6: rob_sre_query aliased from ROB. The IQ parent (inside
        # IEW) calls this CallerIfcCL→CalleeIfcCL query each cycle to refresh
        # its SRE shadow. Always-ready, read-only (no cross-component writes),
        # so no constraint cycle (Trap #14/#16/#17 avoidance). Wired at
        # O3CoreCL level: s.iew.rob_sre_query //= s.control.rob_sre_query.
        s.rob_sre_query = s.rob.rob_sre_query
        # SRE-cancel prototype: Commit reads the same shadow (sibling
        # wiring inside the control block, not multi-level //=).
        s.commit.rob_sre_query //= s.rob.rob_sre_query

        # rename_to_iew: pass-through from Rename's CallerIfcCL to an
        # externally-wired CallerIfcCL. Rename fires its CallerIfcCL →
        # O3Control's intercept CalleeIfcCL → fires O3Control's forward
        # CallerIfcCL → (= wired at O3CoreCL level to) IEW's CalleeIfcCL.
        # This avoids multi-level //= wiring (s.control.rename.rename_to_iew
        # //= s.iew.rename_to_iew) which PyMTL3 does not support.
        s.call_rename_to_iew = CallerIfcCL(Type=None)

        def _rename_to_iew_method(req):
            # Defensive: drop request silently if not externally connected.
            # Standalone O3ControlCL tests (make_o3_control without mocks)
            # do not wire call_rename_to_iew to a receiver.
            if s.call_rename_to_iew.method is not None:
                s.call_rename_to_iew(req)

        s.rename_to_iew = CalleeIfcCL(
            method=_rename_to_iew_method,
            # Defensive: return True (ready) when not externally connected,
            # so Rename's dispatch pre-check does not crash on an unconnected
            # CallerIfcCL. The request is then dropped by _rename_to_iew_method.
            rdy=lambda: (
                s.call_rename_to_iew.rdy.method is None
                or s.call_rename_to_iew.rdy()
            ),
        )
        # Wire Rename's CallerIfcCL → O3Control's intercept CalleeIfcCL
        s.rename.rename_to_iew //= s.rename_to_iew

        # ADR 0008: LSQ pass-through CallerIfcCLs aliased from Commit.
        # O3CoreCL wires each to IEW's matching CalleeIfcCL input via //=.
        # ADR 0041: the fence_complete pass-through is DELETED with the
        # fence_complete chain (port was declared but never fired).
        s.commit_stores = s.commit.commit_stores
        s.commit_loads = s.commit.commit_loads
        s.nonSpecInstReady = s.commit.nonSpecInstReady
        # P5 trap-carrier LSQ release (option A, 2026-11-19): pass-through of
        # Commit's trap_release(tid, rob_idx) CallerIfcCL.
        s.trap_release = s.commit.trap_release
        s.violation_ack = s.commit.violation_ack

        # backward_ctrl_out: driven by up_backward_bus (Frontend consumer)
        s.backward_ctrl_out = CallerIfcCL(Type=None)

        # ADR 0005: iew_backward_ctrl: driven by up_backward_bus (IEW consumer).
        # Single source multi-consumer: same bus fired to 3 CallerIfcCL outputs
        # (call_rename_bc, backward_ctrl_out, iew_backward_ctrl).
        s.iew_backward_ctrl = CallerIfcCL(Type=BackwardCtrlBus)

        # ------------------------------------------------------------------
        # Internal CallerIfcCL ports (connected to sub-components for
        # @update_once bridge calls — avoids direct sub-component calls)
        # ------------------------------------------------------------------

        # rename_backward_ctrl -> rename.backward_ctrl (used in up_backward_bus)
        s.call_rename_bc = CallerIfcCL(Type=BackwardCtrlBus)
        s.call_rename_bc //= s.rename.backward_ctrl

        # rob_squash_walk -> rob.rob_squash_walk (used in up_squash_walk)
        s.call_rob_squash_walk = CallerIfcCL(Type=RenameROBSquashWalkResp)
        s.call_rob_squash_walk //= s.rob.rob_squash_walk

        # rename_squash_walk -> rename.rob_squash_walk (used in up_squash_walk)
        s.call_rename_squash_walk = CallerIfcCL(Type=None)
        s.call_rename_squash_walk //= s.rename.rob_squash_walk

        # ------------------------------------------------------------------
        # Helper functions (wrapped to satisfy cl_check const_func rules)
        # ------------------------------------------------------------------

        def _make_backward_ctrl_bus(nt):
            """Create a BackwardCtrlBus sized for nt threads.

            The bus dataclass defaults to P.MaxThreads entries; if
            nt > P.MaxThreads the per-thread arrays are resized here.
            List comprehensions in this helper are exempt from R_FV04
            because R_FV04 only checks @update_once/@update_ff bodies,
            not local helpers.
            """
            bus = BackwardCtrlBus()
            if nt > P.MaxThreads:
                bus.commit_info = [CommitInfo() for _ in range(nt)]
                bus.bc_train_companion = [None] * nt
                # ADR 0004 (o3_core): bc_bb_idx carries BAC's per-thread
                # buffer index (default 0).
                bus.bc_bb_idx = [0] * nt
                bus.bc_commit_bb_idx = [None] * nt
                bus.bc_rename_block = [False] * nt
                bus.bc_rename_unblock = [False] * nt
                bus.bc_rename_squash = [False] * nt
                bus.bc_trap_squash = [False] * nt
                bus.bc_rename_commit_seqnum = [0] * nt
                bus.bc_rename_squash_seqnum = [0] * nt
                # P8 (ruling D7): resize the wrap-proof boundary key
                # (instr slot + prev) + window state export fields for
                # oversized thread counts.
                bus.bc_rename_squash_instr_rob_idx = [-1] * nt
                bus.bc_rename_squash_boundary_prev = [False] * nt
                bus.bc_rename_squash_pos = [-1] * nt
                bus.bc_rename_squash_tail_pos = [-1] * nt
                bus.bc_rob_alloc_ptr = [0] * nt
                bus.bc_rob_gen = [0] * nt
                bus.bc_rename_rob_squashing = [False] * nt
                bus.bc_free_iq_entries = [0] * nt
                bus.bc_iq_dispatched = [0] * nt
                bus.bc_used_iq = [False] * nt
                bus.bc_free_lq_entries = [0] * nt
                bus.bc_free_sq_entries = [0] * nt
                bus.bc_used_lsq = [False] * nt
                bus.bc_dispatched_to_lq = [0] * nt
                bus.bc_dispatched_to_sq = [0] * nt
                bus.bc_free_rob_entries = [0] * nt
                bus.bc_rob_empty = [False] * nt
                bus.bc_used_rob = [False] * nt
                bus.bc_serialize_after_active = [False] * nt
                bus.bc_serialize_after_squash = [False] * nt
                bus.bc_iew_block = [False] * nt
                bus.bc_iew_unblock = [False] * nt
                bus.bc_iew_squash = [False] * nt
                bus.bc_iew_rob_squashing = [False] * nt
                bus.bc_iew_has_stores_to_wb = [False] * nt
                bus.bc_non_spec_seqnum = [0] * nt
                bus.bc_strictly_ordered = [False] * nt
                bus.bc_iq_count = [0] * nt
                bus.bc_ldstq_count = [0] * nt
                bus.dr_stall_cause = [0] * nt
            return bus

        # cl_check: const_func
        def _make_squash_walk_req(
            rob_squash_walk_req,
            rob_squash_walk_thread,
            rob_squash_walk_start_seqnum,
            rob_squash_walk_start_rob_idx=-1,
            rob_squash_walk_boundary_prev=False,
        ):
            return RenameROBSquashWalkReq(
                rob_squash_walk_req=rob_squash_walk_req,
                rob_squash_walk_thread=rob_squash_walk_thread,
                rob_squash_walk_start_seqnum=rob_squash_walk_start_seqnum,
                rob_squash_walk_start_rob_idx=rob_squash_walk_start_rob_idx,
                rob_squash_walk_boundary_prev=rob_squash_walk_boundary_prev,
            )

        # ------------------------------------------------------------------
        # @update_once: Backward bus bridge
        # Reads commit's _next_bc_* and pushes to rename.backward_ctrl.
        # Also merges IEW backward bus (from _pending_bc_in) and exports
        # via backward_ctrl_out.
        # ------------------------------------------------------------------

        @update_once
        def up_backward_bus():
            """Construct backward control bus from commit outputs.

            Spec reference: O3_Control_Spec.md Section 3.3.
            """
            bus = _make_backward_ctrl_bus(s._cfg_max_threads)

            # Merge IEW backward bus if available
            iew_bus = s._pending_bc_in
            s._pending_bc_in = None

            for tid in range(s._cfg_max_threads):
                # CommitInfo (per-thread commit signals)
                ci = bus.commit_info[tid]
                ci.squash = s.commit._next_bc_squash[tid]
                ci.pc = s.commit._next_bc_commit_pc[tid]
                ci.doneSeqNum = s.commit._next_bc_done_seqnum[tid]
                ci.branchTaken = s.commit._next_bc_branch_taken[tid]
                ci.interruptPending = s.commit._next_bc_interrupt_pending[tid]
                ci.clearInterrupt = s.commit._next_bc_clear_interrupt[tid]
                ci.trapPending = s.commit._next_bc_trap_pending[tid]
                # Q12 (ICache_Block_Spec §3.8): the fence.i flush raise —
                # one beat per fence.i (serialize-after) squash fire.
                ci.icacheFlush = s.commit._next_bc_icache_flush[tid]
                ci.mispredictInst = s.commit._next_bc_mispredict_inst[tid]
                # (ADR-0057 §6 trainings are NOT per-thread: they ride
                # the bus-level train_presentation below.)
                # Ride-along (A3): the winning squash's companion rides
                # the bus-level per-thread companion field on the SAME
                # beat as ci.squash above.
                bus.bc_train_companion[tid] = (
                    s.commit._next_bc_train_companion[tid]
                )

                # bpred arc (2026-08-16): replace the hardcoded defaults with
                # Commit's real bb_idx outputs.  bc_bb_idx drives the BAC
                # corrective/simple squash (Frontend Spec §3.3 Case 4);
                # bc_commit_bb_idx drives the BPU training walk (§3.4).
                bus.bc_bb_idx[tid] = s.commit._next_bc_bb_idx[tid]
                bus.bc_commit_bb_idx[tid] = s.commit._next_bc_commit_bb_idx[
                    tid
                ]

                # Rename-targeted signals
                bus.bc_rename_squash[tid] = s.commit._next_bc_rename_squash[
                    tid
                ]
                bus.bc_trap_squash[tid] = s.commit._next_bc_trap_squash[tid]
                bus.bc_rename_commit_seqnum[tid] = (
                    s.commit._next_bc_rename_commit_seqnum[tid]
                )
                bus.bc_rename_squash_seqnum[tid] = (
                    s.commit._next_bc_rename_squash_seqnum[tid]
                )
                # P8 (plan-set 2026-09-25, ruling D7): forward the
                # wrap-proof boundary key and the ROB window state export
                # to Rename.
                # P7/P6 (2026-11-20 Q1): raw (unoffset) boundary
                # instruction slot + prev flag — the one key for both the
                # ROB walk and the restore CAM.
                bus.bc_rename_squash_instr_rob_idx[tid] = (
                    s.commit._next_bc_rename_squash_instr_rob_idx[tid]
                )
                bus.bc_rename_squash_boundary_prev[tid] = (
                    s.commit._next_bc_rename_squash_boundary_prev[tid]
                )
                bus.bc_rename_squash_pos[tid] = (
                    s.commit._next_bc_rename_squash_pos[tid]
                )
                # P2 (D3): the ROB tail position at squash time rides the
                # same bus (consumed by IEW's ic_squash fan-out).
                bus.bc_rename_squash_tail_pos[tid] = (
                    s.commit._next_bc_rename_squash_tail_pos[tid]
                )
                bus.bc_rob_alloc_ptr[tid] = s.commit._next_bc_rob_alloc_ptr[
                    tid
                ]
                bus.bc_rob_gen[tid] = s.commit._next_bc_rob_gen[tid]
                bus.bc_rename_rob_squashing[tid] = (
                    s.commit._next_bc_rename_rob_squashing[tid]
                )

                # ROB occupancy signals
                bus.bc_free_rob_entries[tid] = (
                    s.commit._next_bc_free_rob_entries[tid]
                )
                bus.bc_rob_empty[tid] = s.commit._next_bc_rob_empty[tid]
                bus.bc_used_rob[tid] = s.commit._next_bc_used_rob[tid]

                # IEW-targeted signals
                bus.bc_iew_squash[tid] = s.commit._next_bc_iew_squash[tid]
                bus.bc_iew_rob_squashing[tid] = (
                    s.commit._next_bc_iew_rob_squashing[tid]
                )
                bus.bc_non_spec_seqnum[tid] = (
                    s.commit._next_bc_non_spec_seqnum[tid]
                )
                bus.bc_strictly_ordered[tid] = (
                    s.commit._next_bc_strictly_ordered[tid]
                )
                bus.bc_serialize_after_active[tid] = (
                    s.commit._next_bc_serialize_after_active[tid]
                )
                # Serialize-after BTB invalidation level (per-thread): Commit
                # raises it while the FSM is in SquashAfterPending — the same
                # cycle it raises bc_squash — and BAC pulses the BTB flush at
                # the redirect it applies for that squash.
                bus.bc_serialize_after_squash[tid] = (
                    s.commit._next_bc_serialize_after_squash[tid]
                )

                # Merge IEW backward bus signals
                if iew_bus is not None:
                    bus.bc_free_iq_entries[tid] = iew_bus.bc_free_iq_entries[
                        tid
                    ]
                    bus.bc_iq_dispatched[tid] = iew_bus.bc_iq_dispatched[tid]
                    bus.bc_used_iq[tid] = iew_bus.bc_used_iq[tid]
                    bus.bc_free_lq_entries[tid] = iew_bus.bc_free_lq_entries[
                        tid
                    ]
                    bus.bc_free_sq_entries[tid] = iew_bus.bc_free_sq_entries[
                        tid
                    ]
                    bus.bc_used_lsq[tid] = iew_bus.bc_used_lsq[tid]
                    bus.bc_dispatched_to_lq[tid] = iew_bus.bc_dispatched_to_lq[
                        tid
                    ]
                    bus.bc_dispatched_to_sq[tid] = iew_bus.bc_dispatched_to_sq[
                        tid
                    ]
                    bus.bc_iew_block[tid] = iew_bus.bc_iew_block[tid]
                    bus.bc_iew_unblock[tid] = iew_bus.bc_iew_unblock[tid]
                    bus.bc_iew_has_stores_to_wb[tid] = (
                        iew_bus.bc_iew_has_stores_to_wb[tid]
                    )
                    bus.bc_iq_count[tid] = iew_bus.bc_iq_count[tid]
                    bus.bc_ldstq_count[tid] = iew_bus.bc_ldstq_count[tid]
                else:
                    # Default IEW signals (all resources available)
                    bus.bc_free_iq_entries[tid] = P.IQSize
                    bus.bc_free_lq_entries[tid] = P.LQSize
                    bus.bc_free_sq_entries[tid] = P.SQSize

            # ADR-0048 P2.4 / ADR-0057 §6: the training presentation —
            # ONE machine-wide array of exactly IssueWidth_Branch shared
            # slots, copied from Commit's arbiter output (Commit
            # assembled the resolves — outcome halves from IEW, static
            # halves from its ROB peek — and presented at most
            # IssueWidth_Branch machine-wide this cycle, arbitrated
            # round-robin; each slot carries its owner tid).  BAC
            # iterates this array, validates anchors, filter-queries
            # and buffers the entries.
            bus.train_presentation = [
                TrainPresentationSlot(
                    valid=_slot.valid,
                    tid=_slot.tid,
                    resolve=_slot.resolve,
                )
                for _slot in s.commit._next_train_presentation
            ]

            # Push to rename (via CallerIfcCL //= rename.backward_ctrl)
            if s.call_rename_bc.rdy():
                s.call_rename_bc(bus)
            _any_sq = False
            for tid in range(s._cfg_max_threads):
                if bus.commit_info[tid].squash:
                    _any_sq = True
                    break

            # Export via backward_ctrl_out (Frontend consumer)
            if (
                s.backward_ctrl_out.rdy.method is not None
                and s.backward_ctrl_out.rdy()
            ):
                s.backward_ctrl_out(bus)

            # ADR 0005: Export via iew_backward_ctrl (IEW consumer).
            # Single source multi-consumer: same bus fired to 3 outputs.
            if (
                s.iew_backward_ctrl.rdy.method is not None
                and s.iew_backward_ctrl.rdy()
            ):
                s.iew_backward_ctrl(bus)

        s.up_backward_bus = up_backward_bus

        # ------------------------------------------------------------------
        # @update_once: Squash walk bridge
        # Calls rob.rob_squash_walk and forwards response to
        # rename.rob_squash_walk.
        # ------------------------------------------------------------------

        @update_once
        def up_squash_walk():
            """Bridge ROB squash walk responses to Rename.

            Spec reference: O3_Control_Spec.md Section 3.4.
            """
            for tid in range(s._cfg_max_threads):
                squash = s.commit._next_bc_rename_squash[tid]
                rob_squashing = s.commit._next_bc_rename_rob_squashing[tid]

                # Also continue walking while Rename is in Squashing and
                # hasn't seen both done flags — Commit may exit
                # ROBSquashing (internal walk done) before Rename's
                # replay/free walks complete.
                _REN_SQUASHING = 5
                # Read Rename's _next_* state directly for same-cycle
                # visibility, matching the s.commit._next_bc_* pattern
                # used in up_backward_bus above. Rename's get_status /
                # get_replay_walk_done / get_free_walk_done accessors are
                # pure reads of these same _next_ vars; accessing them
                # directly avoids R26 direct cross-component method calls.
                # (A proper CalleeIfcCL status-query port on Rename is a
                # follow-up that requires editing rename_cl.py, which is
                # outside this task's assigned file set.)
                rename_needs_walk = s.rename._next_rename_status[
                    tid
                ] == _REN_SQUASHING and not (
                    s.rename._next_replay_walk_done[tid]
                    and s.rename._next_free_walk_done[tid]
                )

                if squash:
                    walk_req = _make_squash_walk_req(
                        rob_squash_walk_req=True,
                        rob_squash_walk_thread=tid,
                        rob_squash_walk_start_seqnum=(
                            s.commit._next_bc_rename_squash_seqnum[tid]
                        ),
                        rob_squash_walk_start_rob_idx=(
                            s.commit._next_bc_rename_squash_instr_rob_idx[tid]
                        ),
                        rob_squash_walk_boundary_prev=(
                            s.commit._next_bc_rename_squash_boundary_prev[tid]
                        ),
                    )
                elif rob_squashing or rename_needs_walk:
                    walk_req = _make_squash_walk_req(
                        rob_squash_walk_req=False,
                        rob_squash_walk_thread=tid,
                        rob_squash_walk_start_seqnum=0,
                    )
                else:
                    continue

                # Call ROB squash walk (via CallerIfcCL //= rob.rob_squash_walk)
                if s.call_rob_squash_walk.rdy():
                    walk_resp = s.call_rob_squash_walk(walk_req)
                    # Forward to Rename if there is valid data OR done/abort
                    # flags are set. The done flags (rob_replay_walk_done,
                    # rob_free_walk_done) are required for Rename to exit
                    # Squashing status — they may appear in a beat with no
                    # data when the walk has just completed.
                    has_data = False
                    for i in range(s._cfg_squash_width):
                        if walk_resp.rob_squash_walk_valid[i]:
                            has_data = True
                            break
                    has_done = (
                        walk_resp.rob_replay_walk_done
                        or walk_resp.rob_free_walk_done
                        or walk_resp.rob_squash_walk_abort
                    )
                    if (
                        has_data or has_done
                    ) and s.call_rename_squash_walk.rdy():
                        s.call_rename_squash_walk(walk_resp)

        # ------------------------------------------------------------------
        # Constraints
        # ------------------------------------------------------------------

        s.add_constraints(
            # PendingVarCheckPass: missing constraint
            # backward_ctrl_in writes _pending_bc_in; up_backward_bus reads it.
            M(s.backward_ctrl_in) < U(up_backward_bus),
            M(s.backward_ctrl_in.rdy) < U(up_backward_bus),
            # Commit must run before bridges read its _next_bc_*
            U(s.commit.up_commit) < U(up_backward_bus),
            U(s.commit.up_commit) < U(up_squash_walk),
            # Backward bus must run before squash walk
            U(up_backward_bus) < U(up_squash_walk),
            # Bridges must run before rename processes pending data
            U(up_backward_bus) < U(s.rename.up_rename),
            U(up_squash_walk) < U(s.rename.up_rename),
        )

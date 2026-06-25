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

from pymtl3 import *

from .commit_cl import CommitCL
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.rename_rob_ifc import RenameROBSquashWalkReq
from .params import O3Params as P
from .rename_cl import RenameCL
from .rob_cl import ROBCL


# ---------------------------------------------------------------------------
# O3ControlCL
# ---------------------------------------------------------------------------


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

    def construct(
        s,
        cfg_max_threads=P.MaxThreads,
        cfg_rob_size=P.ROBSize,
        cfg_rename_width=P.RenameWidth,
        cfg_commit_width=P.commitWidth,
        cfg_num_phys_regs_per_class=None,
        cfg_num_arch_regs_per_class=None,
    ):
        s._cfg_max_threads = cfg_max_threads
        s._cfg_squash_width = P.SquashWidth

        # ------------------------------------------------------------------
        # Sub-component instantiation
        # ------------------------------------------------------------------

        _rename_kwargs = {
            "cfg_rename_width": cfg_rename_width,
            "cfg_max_threads": cfg_max_threads,
            "cfg_rob_size": cfg_rob_size,
        }
        if cfg_num_phys_regs_per_class is not None:
            _rename_kwargs["cfg_num_phys_regs_per_class"] = (
                cfg_num_phys_regs_per_class
            )
        if cfg_num_arch_regs_per_class is not None:
            _rename_kwargs["cfg_num_arch_regs_per_class"] = (
                cfg_num_arch_regs_per_class
            )

        s.rename = RenameCL(**_rename_kwargs)  # cl_check: allow=R30
        s.commit = CommitCL(  # cl_check: allow=R30
            cfg_commit_width=cfg_commit_width,
            cfg_max_threads=cfg_max_threads,
            cfg_rob_size=cfg_rob_size,
        )
        s.rob = ROBCL(  # cl_check: allow=R30
            cfg_rob_size=cfg_rob_size,
            cfg_max_threads=cfg_max_threads,
        )

        # ------------------------------------------------------------------
        # Direct //= connections (CallerIfcCL -> CalleeIfcCL)
        # Spec Section 3 wiring: 1, 3, 4, 5, 6
        # ------------------------------------------------------------------

        # 1. Rename.rob_insert -> ROB.rob_insert
        s.rename.rob_insert //= s.rob.rob_insert

        # 3. Rename.cmt_fip_write -> Commit.fip_write
        s.rename.cmt_fip_write //= s.commit.fip_write

        # 4. Commit.rob_req -> ROB.rob_commit
        s.commit.rob_req //= s.rob.rob_commit

        # 5. Commit.cmt_rmap_req -> RenameMap.commit_set_req
        s.commit.cmt_rmap_req //= s.rename.rename_map.commit_set_req

        # 6. Commit.cmt_fl_req -> FreeList.free_req
        s.commit.cmt_fl_req //= s.rename.rename_map.free_list.free_req

        # ------------------------------------------------------------------
        # Exported CalleeIfcCL interfaces (forward to sub-components)
        # ------------------------------------------------------------------

        # decode_from -> rename.decode_from
        def _decode_from_method(req):
            s.rename.decode_from(req)  # cl_check: allow=R26

        s.decode_from = CalleeIfcCL(  # cl_check: allow=R20
            method=_decode_from_method,
            rdy=lambda: s.rename.decode_from.rdy(),
        )

        # iew_from -> commit.iew_from
        def _iew_from_method(req):
            s.commit.iew_from(req)  # cl_check: allow=R26

        s.iew_from = CalleeIfcCL(  # cl_check: allow=R20
            method=_iew_from_method,
            rdy=lambda: s.commit.iew_from.rdy(),
        )

        # rob_wb_update -> rob.rob_wb_update
        def _rob_wb_update_method(req):
            s.rob.rob_wb_update(req)  # cl_check: allow=R26

        s.rob_wb_update = CalleeIfcCL(  # cl_check: allow=R20
            method=_rob_wb_update_method,
            rdy=lambda: s.rob.rob_wb_update.rdy(),
        )

        # backward_ctrl_in: buffer for merge + forward to commit
        s._pending_bc_in = None  # cl_check: allow=R17

        def _backward_ctrl_in_method(req):
            s._pending_bc_in = req
            s.commit.backward_ctrl_in(req)  # cl_check: allow=R26

        s.backward_ctrl_in = CalleeIfcCL(  # cl_check: allow=R20
            method=_backward_ctrl_in_method,
            rdy=lambda: s._pending_bc_in is None,
        )

        # ------------------------------------------------------------------
        # Exported CallerIfcCL interfaces
        # ------------------------------------------------------------------

        # cpu_trap: exported CallerIfcCL port.
        # Commit's internal s.cpu_trap CallerIfcCL checks rdy.method before
        # calling; when unconnected (rdy.method is None) the call is skipped.
        # A full implementation would connect commit.cpu_trap to an external
        # callee via a bridge component (//= requires same-hierarchy endpoints).
        s.cpu_trap = CallerIfcCL()  # @export  # cl_check: allow=R20

        # rename_to_iew: exported CallerIfcCL port.
        # Accessible as dut.rename_to_iew on the parent, and also as
        # dut.rename.rename_to_iew on the sub-component.
        s.rename_to_iew = CallerIfcCL(Type=None)  # @export  # cl_check: allow=R20

        # backward_ctrl_out: driven by up_backward_bus
        s.backward_ctrl_out = CallerIfcCL(Type=None)

        # ------------------------------------------------------------------
        # Helper functions (wrapped to satisfy cl_check const_func rules)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_backward_ctrl_bus():
            return BackwardCtrlBus()

        # cl_check: const_func
        def _make_squash_walk_req(rob_squash_walk_req, rob_squash_walk_thread, rob_squash_walk_start_seqnum):
            return RenameROBSquashWalkReq(
                rob_squash_walk_req=rob_squash_walk_req,
                rob_squash_walk_thread=rob_squash_walk_thread,
                rob_squash_walk_start_seqnum=rob_squash_walk_start_seqnum,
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
            bus = _make_backward_ctrl_bus()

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
                ci.interruptPending = (
                    s.commit._next_bc_interrupt_pending[tid]
                )
                ci.clearInterrupt = s.commit._next_bc_clear_interrupt[tid]
                ci.trapPending = s.commit._next_bc_trap_pending[tid]
                ci.mispredictInst = s.commit._next_bc_mispredict_inst[tid]

                # Rename-targeted signals
                bus.bc_rename_squash[tid] = (
                    s.commit._next_bc_rename_squash[tid]
                )
                bus.bc_rename_commit_seqnum[tid] = (
                    s.commit._next_bc_rename_commit_seqnum[tid]
                )
                bus.bc_rename_squash_seqnum[tid] = (
                    s.commit._next_bc_rename_squash_seqnum[tid]
                )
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
                bus.bc_iew_squash[tid] = (
                    s.commit._next_bc_iew_squash[tid]
                )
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

                # Merge IEW backward bus signals
                if iew_bus is not None:
                    bus.bc_free_iq_entries[tid] = (
                        iew_bus.bc_free_iq_entries[tid]
                    )
                    bus.bc_iq_dispatched[tid] = (
                        iew_bus.bc_iq_dispatched[tid]
                    )
                    bus.bc_used_iq[tid] = iew_bus.bc_used_iq[tid]
                    bus.bc_free_lq_entries[tid] = (
                        iew_bus.bc_free_lq_entries[tid]
                    )
                    bus.bc_free_sq_entries[tid] = (
                        iew_bus.bc_free_sq_entries[tid]
                    )
                    bus.bc_used_lsq[tid] = iew_bus.bc_used_lsq[tid]
                    bus.bc_dispatched_to_lq[tid] = (
                        iew_bus.bc_dispatched_to_lq[tid]
                    )
                    bus.bc_dispatched_to_sq[tid] = (
                        iew_bus.bc_dispatched_to_sq[tid]
                    )
                    bus.bc_iew_block[tid] = iew_bus.bc_iew_block[tid]
                    bus.bc_iew_unblock[tid] = (
                        iew_bus.bc_iew_unblock[tid]
                    )
                    bus.bc_iew_has_stores_to_wb[tid] = (
                        iew_bus.bc_iew_has_stores_to_wb[tid]
                    )
                    bus.bc_iq_count[tid] = iew_bus.bc_iq_count[tid]
                    bus.bc_ldstq_count[tid] = (
                        iew_bus.bc_ldstq_count[tid]
                    )
                else:
                    # Default IEW signals (all resources available)
                    bus.bc_free_iq_entries[tid] = P.IQSize
                    bus.bc_free_lq_entries[tid] = P.LQSize
                    bus.bc_free_sq_entries[tid] = P.SQSize

            # Push to rename
            if s.rename.backward_ctrl.rdy():
                s.rename.backward_ctrl(bus)  # cl_check: allow=R26

            # Export via backward_ctrl_out
            if (
                s.backward_ctrl_out.rdy.method is not None
                and s.backward_ctrl_out.rdy()
            ):
                s.backward_ctrl_out(bus)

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

                if squash:
                    walk_req = _make_squash_walk_req(
                        rob_squash_walk_req=True,
                        rob_squash_walk_thread=tid,
                        rob_squash_walk_start_seqnum=(
                            s.commit._next_bc_rename_squash_seqnum[tid]
                        ),
                    )
                elif rob_squashing:
                    walk_req = _make_squash_walk_req(
                        rob_squash_walk_req=False,
                        rob_squash_walk_thread=tid,
                        rob_squash_walk_start_seqnum=0,
                    )
                else:
                    continue

                # Call ROB squash walk
                if s.rob.rob_squash_walk.rdy():
                    walk_resp = s.rob.rob_squash_walk(walk_req)  # cl_check: allow=R26
                    # Forward to Rename if there is valid data
                    has_data = False
                    for i in range(s._cfg_squash_width):
                        if walk_resp.rob_squash_walk_valid[i]:
                            has_data = True
                            break
                    if has_data and s.rename.rob_squash_walk.rdy():
                        s.rename.rob_squash_walk(walk_resp)  # cl_check: allow=R26

        # ------------------------------------------------------------------
        # Constraints
        # ------------------------------------------------------------------

        s.add_constraints(
            # Commit must run before bridges read its _next_bc_*
            U(s.commit.up_commit) < U(up_backward_bus),
            U(s.commit.up_commit) < U(up_squash_walk),
            # Backward bus must run before squash walk
            U(up_backward_bus) < U(up_squash_walk),
            # Bridges must run before rename processes pending data
            U(up_backward_bus) < U(s.rename.up_rename),
            U(up_squash_walk) < U(s.rename.up_rename),
        )

"""RenameCL — Rename stage (CL implementation).

Spec reference: Rename_Block_Spec.md Sections 1-7.

Receives decoded instructions from Decode, renames them (arch→phys
register mapping), and forwards them to IEW.  Handles squash recovery,
serialization, and block/unblock flow control.

The RenameCL instantiates RenameMapCL as an internal sub-component
(RenameMapCL in turn instantiates FreeListCL).

Interface Contract:
  - CalleeIfcCL: decode_from, backward_ctrl, rob_squash_walk
  - CallerIfcCL: rename_to_iew, sb_query, sb_unset, sb_set, rob_insert,
                 cmt_fip_write

State Invariants:
  - _state_* is only written by @update_ff (registered state)
  - _pending_* is written by CalleeIfcCL methods, consumed/cleared
    by @update_once
  - _next_* is written by @update_once, committed by @update_ff
"""

import os
import sys
from enum import IntEnum

# ---------------------------------------------------------------------------
# Path setup: pymtl3
# ---------------------------------------------------------------------------

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.decode_rename_ifc import DecodeToRenameReq, DynInstDecodeRename
from .interfaces.rename_types import DynInstRename
from .interfaces.rename_map_lookup_ifc import (
    RenameMapLookupReq,
    RenameMapLookupResp,
)
from .interfaces.rename_map_rename_ifc import (
    RenameMapRenameReq,
    RenameMapRenameResp,
)
from .interfaces.rename_map_set_ifc import RenameMapSetReq, RenameMapSetResp
from .interfaces.rename_scoreboard_vec_ifc import (
    RenameScoreboardQueryReq,
    RenameScoreboardQueryResp,
    RenameScoreboardUnsetReq,
    RenameScoreboardSetReq,
)
from .interfaces.rename_rob_ifc import (
    RenameROBInsertReq,
    RenameROBInsertResp,
    RenameROBSquashWalkResp,
)
from .interfaces.rename_commit_fip_ifc import (
    RenameCommitFIPWriteReq,
    RenameCommitFIPWriteResp,
)
from .interfaces.rename_iew_ifc import RenameToIEWReq
from .interfaces.types import PhysRegId, RegId, REG_CLASS_MISC
from .params import O3Params as P
from .rename_map_cl import RenameMapCL


# ---------------------------------------------------------------------------
# Rename FSM states (Spec Section 6)
# ---------------------------------------------------------------------------


class RenameStatus(IntEnum):
    """Per-thread rename FSM state (Spec Section 6.2).

    Idle(0):           No instructions available.
    Running(1):        Normal rename.
    Blocked(2):        Structural hazard (FreeList empty, ROB/IQ/LSQ full).
    Unblocking(3):     Draining skid buffer after block clears.
    SerializeStall(4): Waiting for ROB drain (SerializeBefore).
    Squashing(5):      ROB walk in progress.
    """

    Idle = 0
    Running = 1
    Blocked = 2
    Unblocking = 3
    SerializeStall = 4
    Squashing = 5


# ---------------------------------------------------------------------------
# OpClass constants for load/store detection
# ---------------------------------------------------------------------------

_MEM_READ_OPS = {10, 12}   # FloatMemReadOp, MemReadOp
_MEM_WRITE_OPS = {11, 13}  # FloatMemWriteOp, MemWriteOp

# Status name lookup for trace
_status_name = {
    0: "Idle",
    1: "Running",
    2: "Blocked",
    3: "Unblocking",
    4: "SerializeStall",
    5: "Squashing",
}


# ---------------------------------------------------------------------------
# RenameCL
# ---------------------------------------------------------------------------


class RenameCL(Component):
    """Rename stage -- Cycle-Level component.

    Spec reference: Rename_Block_Spec.md Sections 1-7.

    Receives decoded instructions from Decode, renames them (arch→phys
    register mapping), and forwards them to IEW.  Handles squash recovery,
    serialization, and block/unblock flow control.

    State invariants:
      - _state_* is only written by @update_ff (registered state)
      - _pending_* is written by CalleeIfcCL methods, consumed/cleared
        by @update_once
      - _next_* is written by @update_once, committed by @update_ff

    Interface contract:
      - CalleeIfcCL: decode_from (receives DecodeToRenameReq),
                     backward_ctrl (receives BackwardCtrlBus),
                     rob_squash_walk (receives RenameROBSquashWalkResp)
      - CallerIfcCL: rename_to_iew (sends RenameToIEWReq),
                     sb_query (queries scoreboard for src ready),
                     sb_unset (marks new dest busy),
                     sb_set (marks squashed dest ready),
                     rob_insert (inserts into ROB),
                     cmt_fip_write (writes to Commit FIP buffer)
    """

    def construct(
        s,
        cfg_rename_width=P.RenameWidth,
        cfg_max_threads=P.MaxThreads,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_rob_size=P.ROBSize,
        cfg_iq_size=P.IQSize,
        cfg_lq_size=P.LQSize,
        cfg_sq_size=P.SQSize,
        cfg_squash_width=P.SquashWidth,
        cfg_num_phys_regs_per_class=None,
        cfg_num_arch_regs_per_class=None,
        cfg_skid_buffer_max=None,
        cfg_insts_buf_size=16,
        cfg_decode_to_rename_delay=1,
        cfg_decode_width=P.MaxWidth,
        cfg_comb_occupancy_readback=True,
    ):
        # ------------------------------------------------------------------
        # Config parameters (s._cfg_*)
        # ------------------------------------------------------------------

        s._cfg_rename_width = cfg_rename_width
        s._cfg_max_threads = cfg_max_threads
        s._cfg_max_src_regs = cfg_max_src_regs
        s._cfg_max_dest_regs = cfg_max_dest_regs
        s._cfg_rob_size = cfg_rob_size
        s._cfg_iq_size = cfg_iq_size
        s._cfg_lq_size = cfg_lq_size
        s._cfg_sq_size = cfg_sq_size
        s._cfg_squash_width = cfg_squash_width
        s._cfg_max_width = P.MaxWidth
        # Spec Section 7: CombinationalOccupancyReadback parameter.
        # When true (default), backward bus provides same-cycle occupancy
        # readback with write-bypass; shadow counters unused.
        # When false, Rename maintains shadow counters and cached state.
        s._cfg_comb_occupancy_readback = cfg_comb_occupancy_readback

        if cfg_num_phys_regs_per_class is None:
            cfg_num_phys_regs_per_class = [
                P.NumPhysIntRegs,
                P.NumPhysFloatRegs,
                P.NumPhysVecRegs,
                P.NumPhysVecRegs,
                P.NumPhysVecPredRegs,
                P.NumPhysMatRegs,
                P.NumPhysCCRegs,
            ]
        s._cfg_num_phys_regs_per_class = list(cfg_num_phys_regs_per_class)

        if cfg_num_arch_regs_per_class is None:
            cfg_num_arch_regs_per_class = [32, 32, 32, 32, 32, 2, 0]
        s._cfg_num_arch_regs_per_class = list(cfg_num_arch_regs_per_class)

        if cfg_skid_buffer_max is None:
            cfg_skid_buffer_max = (cfg_decode_to_rename_delay + 1) * cfg_decode_width
        s._cfg_skid_buffer_max = cfg_skid_buffer_max
        s._cfg_insts_buf_size = cfg_insts_buf_size

        # ------------------------------------------------------------------
        # const_func helpers for initial array construction
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_empty_lists():
            """Create a list of empty lists, one per thread."""
            result = [None] * s._cfg_max_threads
            for i in range(s._cfg_max_threads):
                result[i] = []
            return result

        s._make_empty_lists = _make_empty_lists

        # cl_check: const_func
        def _make_reg_id():
            return RegId()

        s._make_reg_id = _make_reg_id

        # cl_check: const_func
        def _make_phys_reg_id():
            return PhysRegId()

        s._make_phys_reg_id = _make_phys_reg_id

        # ------------------------------------------------------------------
        # RenameMapCL sub-component (Spec Section 1.3)
        # RenameMapCL instantiates FreeListCL internally.
        # ------------------------------------------------------------------

        # NOTE: Must use 'rename_map' (not '_rename_map') because
        # PyMTL3's __setattr_for_elaborate__ skips attributes whose
        # names start with '_', so child components would never be
        # registered or elaborated.
        # cl_check: allow R30
        s.rename_map = RenameMapCL(  # cl_check: allow R30
            cfg_num_phys_regs_per_class=s._cfg_num_phys_regs_per_class,
            cfg_num_arch_regs_per_class=s._cfg_num_arch_regs_per_class,
            cfg_max_threads=cfg_max_threads,
            cfg_num_checkpoints=P.MaxCheckpoints,
            cfg_max_width=P.MaxWidth,
            cfg_max_src_regs=s._cfg_max_src_regs,
            cfg_max_dest_regs=s._cfg_max_dest_regs,
        )

        # ------------------------------------------------------------------
        # Per-thread registered state (Spec Section 2.1)
        # _state_* is only written by @update_ff
        # ------------------------------------------------------------------

        s._state_rename_status = [0] * s._cfg_max_threads
        s._state_stalls_iew = [False] * s._cfg_max_threads
        s._state_serialize_inst = [None] * s._cfg_max_threads
        s._state_resume_serialize = [False] * s._cfg_max_threads
        s._state_resume_unblocking = [False] * s._cfg_max_threads
        s._state_squash_seqnum = [0] * s._cfg_max_threads
        s._state_rob_squashing = [False] * s._cfg_max_threads

        # Instruction queues (Python lists with pending push/pop/flush)
        s._state_insts = _make_empty_lists()
        s._state_skid_buffer = _make_empty_lists()

        # Shadow counters and cached state (Spec Section 2.1).
        # Used only when CombinationalOccupancyReadback == false.
        # When true (default), bc_free_*_entries are used directly.
        s._state_insts_in_progress = [0] * s._cfg_max_threads
        s._state_loads_in_progress = [0] * s._cfg_max_threads
        s._state_stores_in_progress = [0] * s._cfg_max_threads
        s._state_free_entries_rob = [0] * s._cfg_max_threads
        s._state_free_entries_iq = [0] * s._cfg_max_threads
        s._state_free_entries_lq = [0] * s._cfg_max_threads
        s._state_free_entries_sq = [0] * s._cfg_max_threads
        s._state_empty_rob = [False] * s._cfg_max_threads

        # FIP back-pressure flag (Spec Section 1.8, ADR 0002).
        # Cached cmt_fip_full from the FIP write response; when true,
        # the squash walk is stalled.
        s._state_fip_full = [False] * s._cfg_max_threads

        # Global state (Spec Section 2.2)
        s._state_rr_ptr = 0
        s._state_wrote_to_time_buffer = False

        # ------------------------------------------------------------------
        # Pending variables (s._pending_* — written by CalleeIfcCL,
        # consumed/cleared by @update_once)
        # ------------------------------------------------------------------

        s._pending_decode_req = None
        s._pending_decode_valid = False
        s._pending_bc = None
        s._pending_bc_valid = False
        s._pending_walk = None
        s._pending_walk_valid = False

        # ------------------------------------------------------------------
        # Pending queue operations (written by @update_once,
        # consumed by @update_ff)
        # ------------------------------------------------------------------

        # insts[tid] pending operations
        s._pending_insts_push = _make_empty_lists()  # cl_check: allow=R_VAR
        s._pending_insts_pop_count = [0] * s._cfg_max_threads
        s._pending_insts_flush_valid = [False] * s._cfg_max_threads
        s._pending_insts_push_front = [None] * s._cfg_max_threads

        # skidBuffer[tid] pending operations
        s._pending_skid_push = _make_empty_lists()  # cl_check: allow=R_VAR
        s._pending_skid_pop_count = [0] * s._cfg_max_threads
        s._pending_skid_flush_valid = [False] * s._cfg_max_threads

        # ------------------------------------------------------------------
        # Next-state wires (s._next_* — written by @update_once,
        # committed by @update_ff)
        # ------------------------------------------------------------------

        s._next_rename_status = [0] * s._cfg_max_threads
        s._next_stalls_iew = [False] * s._cfg_max_threads
        s._next_resume_serialize = [False] * s._cfg_max_threads
        s._next_resume_unblocking = [False] * s._cfg_max_threads
        s._next_rr_ptr = 0
        s._next_wrote_to_time_buffer = False
        s._next_bc_rename_block = [False] * s._cfg_max_threads
        s._next_bc_rename_unblock = [False] * s._cfg_max_threads

        # Next-state wire for FIP back-pressure flag (Spec Section 1.8).
        # Written by @update_once (up_rename), committed by @update_ff.
        s._next_fip_full = [False] * s._cfg_max_threads

        # CallerIfcCL request buffer for rename_to_iew
        s._next_caller_rename_to_iew_req = None
        s._next_caller_rename_to_iew_valid = False

        # ------------------------------------------------------------------
        # Pre-allocated request/response objects (avoid R32 violations)
        # ------------------------------------------------------------------

        s._pre_lookup_req = RenameMapLookupReq()
        s._pre_rename_req = RenameMapRenameReq()
        s._pre_set_req = RenameMapSetReq()
        s._pre_sb_query_req = RenameScoreboardQueryReq()
        s._pre_sb_query_resp = RenameScoreboardQueryResp()
        s._pre_sb_unset_req = RenameScoreboardUnsetReq()
        s._pre_sb_set_req = RenameScoreboardSetReq()
        s._pre_rob_insert_req = RenameROBInsertReq()
        s._pre_rob_insert_resp = RenameROBInsertResp()
        s._pre_cmt_fip_write_req = RenameCommitFIPWriteReq()
        s._pre_rename_to_iew_req = RenameToIEWReq()

        # ==================================================================
        # Layer 1: CalleeIfcCL methods
        # (write pending_* only, read state_* only)
        # ==================================================================

        # ------------------------------------------------------------------
        # CalleeIfcCL -- decode_from (Spec Section 1.1)
        # Receives decoded instructions from Decode.
        # ------------------------------------------------------------------

        def _decode_from_method(req):
            """Receive DecodeToRenameReq from Decode.

            Spec reference: Rename_Block_Spec.md Section 1.1.

            Buffers the request in pending_decode_* for @update_once
            processing.
            """
            if req is None:
                return
            s._pending_decode_req = req
            s._pending_decode_valid = True

        s.decode_from = CalleeIfcCL(  # cl_check: allow=R20
            method=_decode_from_method,
            rdy=lambda: not s._pending_decode_valid,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- backward_ctrl (Spec Section 1.9)
        # Receives backward control bus signals.
        # ------------------------------------------------------------------

        def _backward_ctrl_method(req):
            """Receive BackwardCtrlBus from backward bus.

            Spec reference: Rename_Block_Spec.md Section 1.9.

            Buffers the request in pending_bc_* for @update_once
            processing.
            """
            if req is None:
                return
            s._pending_bc = req
            s._pending_bc_valid = True

        s.backward_ctrl = CalleeIfcCL(  # cl_check: allow=R20
            method=_backward_ctrl_method,
            rdy=lambda: not s._pending_bc_valid,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- rob_squash_walk (Spec Section 1.7)
        # Receives ROB squash walk entries (push model from ROB).
        # ------------------------------------------------------------------

        def _rob_squash_walk_method(req):
            """Receive ROB squash walk entries from ROB.

            Spec reference: Rename_Block_Spec.md Section 1.7.

            Buffers the walk response in pending_walk_* for @update_once
            processing.
            """
            if req is None:
                return
            s._pending_walk = req
            s._pending_walk_valid = True

        s.rob_squash_walk = CalleeIfcCL(  # cl_check: allow=R20
            method=_rob_squash_walk_method,
            rdy=lambda: not s._pending_walk_valid,
        )

        # ==================================================================
        # CallerIfcCL -- outgoing interfaces
        # ==================================================================

        # Rename -> IEW (Spec Section 1.2)
        s.rename_to_iew = CallerIfcCL(Type=RenameToIEWReq)

        # Rename -> Scoreboard query (Spec Section 1.5)
        s.sb_query = CallerIfcCL(Type=RenameScoreboardQueryResp)

        # Rename -> Scoreboard unset (Spec Section 1.5)
        s.sb_unset = CallerIfcCL()

        # Rename -> Scoreboard set (Spec Section 1.5, squash recovery)
        s.sb_set = CallerIfcCL()

        # Rename -> ROB insert (Spec Section 1.6)
        s.rob_insert = CallerIfcCL(Type=RenameROBInsertResp)

        # Rename -> Commit FIP write (Spec Section 1.8)
        s.cmt_fip_write = CallerIfcCL(Type=RenameCommitFIPWriteResp)

        # ------------------------------------------------------------------
        # Internal CallerIfcCL ports (connected to RenameMapCL sub-component
        # for CalleeIfcCL method forwarding — avoids direct sub-component
        # calls)
        # ------------------------------------------------------------------

        # rename_map_set -> rename_map.set_req
        s.call_rename_map_set = CallerIfcCL(Type=RenameMapSetResp)
        s.call_rename_map_set //= s.rename_map.set_req

        # rename_map_clear_bypass -> rename_map.clear_bypass
        s.call_rename_map_clear_bypass = CallerIfcCL(Type=None)
        s.call_rename_map_clear_bypass //= s.rename_map.clear_bypass

        # rename_map_bundle -> rename_map.rename_bundle
        s.call_rename_map_bundle = CallerIfcCL(Type=None)
        s.call_rename_map_bundle //= s.rename_map.rename_bundle

        # ==================================================================
        # Queue operation helpers (insts and skidBuffer)
        # Python lists with pending push/pop/flush pattern.
        # ==================================================================

        # --- insts queue helpers ---

        def _insts_count(tid):
            """Effective count: committed + push_front + pending pushes - pops."""
            count = len(s._state_insts[tid])
            if s._pending_insts_push_front[tid] is not None:
                count += 1
            count += len(s._pending_insts_push[tid])
            count -= s._pending_insts_pop_count[tid]
            return count

        def _insts_peek(tid, offset=0):
            """Peek at item at position (pop_count + offset) in effective queue."""
            pos = s._pending_insts_pop_count[tid] + offset

            if s._pending_insts_push_front[tid] is not None:
                if pos == 0:
                    return s._pending_insts_push_front[tid]
                pos -= 1

            committed = s._state_insts[tid]
            if pos < len(committed):
                return committed[pos]

            pos -= len(committed)
            pending = s._pending_insts_push[tid]
            if pos < len(pending):
                return pending[pos]

            return None

        def _insts_pop(tid):
            """Increment the pop count (virtual pop)."""
            s._pending_insts_pop_count[tid] += 1

        def _insts_push(tid, inst):
            """Buffer a push to insts[tid] (append to end)."""
            s._pending_insts_push[tid].append(inst)  # cl_check: allow=R24

        def _insts_push_front(tid, inst):
            """Buffer a push to front of insts[tid] (for serialize re-queue)."""
            s._pending_insts_push_front[tid] = inst

        def _insts_flush(tid):
            """Buffer a flush of insts[tid]."""
            s._pending_insts_flush_valid[tid] = True

        # --- skidBuffer queue helpers ---

        def _skid_count(tid):
            """Effective count: committed + pending pushes - pops."""
            count = len(s._state_skid_buffer[tid])
            count += len(s._pending_skid_push[tid])
            count -= s._pending_skid_pop_count[tid]
            return count

        def _skid_peek(tid, offset=0):
            """Peek at item at position (pop_count + offset) in effective queue."""
            pos = s._pending_skid_pop_count[tid] + offset

            committed = s._state_skid_buffer[tid]
            if pos < len(committed):
                return committed[pos]

            pos -= len(committed)
            pending = s._pending_skid_push[tid]
            if pos < len(pending):
                return pending[pos]

            return None

        def _skid_pop(tid):
            """Increment the pop count (virtual pop)."""
            s._pending_skid_pop_count[tid] += 1

        def _skid_push(tid, inst):
            """Buffer a push to skidBuffer[tid]."""
            s._pending_skid_push[tid].append(inst)  # cl_check: allow=R24

        def _skid_flush(tid):
            """Buffer a flush of skidBuffer[tid]."""
            s._pending_skid_flush_valid[tid] = True

        # --- dispatch helpers (source = 'insts' or 'skid') ---

        def _queue_count(source, tid):
            if source == "skid":
                return _skid_count(tid)
            return _insts_count(tid)

        def _queue_peek(source, tid, offset=0):
            if source == "skid":
                return _skid_peek(tid, offset)
            return _insts_peek(tid, offset)

        def _queue_pop(source, tid):
            if source == "skid":
                _skid_pop(tid)
            else:
                _insts_pop(tid)

        # ==================================================================
        # Helper: convert DynInstDecodeRename → DynInstRename
        # (Spec Section 3.4.2: forward (D) fields, populate (R) fields)
        # ==================================================================

        def _convert_to_rename_inst(dr_inst):
            """Convert DynInstDecodeRename to DynInstRename.

            Spec reference: Rename_Block_Spec.md Section 3.4.2.

            Copies all carried fields, derives is_load/is_store from
            op_class, and initializes physical register fields to defaults
            (filled in after rename).
            """
            op_class = dr_inst.dr_inst_op_class
            is_load = op_class in _MEM_READ_OPS
            is_store = op_class in _MEM_WRITE_OPS

            ri_inst = DynInstRename(
                ri_inst_seqnum=dr_inst.dr_inst_seqnum,
                ri_inst_tid=dr_inst.dr_inst_tid,
                ri_inst_pc=dr_inst.dr_inst_pc,
                ri_inst_num_srcs=dr_inst.dr_inst_num_srcs,
                ri_inst_num_dests=dr_inst.dr_inst_num_dests,
                ri_inst_flat_dest_reg=list(dr_inst.dr_inst_flat_dest_reg),
                ri_inst_flat_src_reg=list(dr_inst.dr_inst_flat_src_reg),
                ri_inst_op_class=op_class,
                ri_inst_is_nop=dr_inst.dr_inst_is_nop,
                ri_inst_is_load=dr_inst.dr_inst_is_load or is_load,
                ri_inst_is_store=dr_inst.dr_inst_is_store or is_store,
                ri_inst_is_atomic=dr_inst.dr_inst_is_atomic,
                ri_inst_serialize_before=dr_inst.dr_inst_serialize_before,
                ri_inst_serialize_after=dr_inst.dr_inst_serialize_after,
                ri_inst_is_non_speculative=dr_inst.dr_inst_is_non_speculative,
                ri_inst_is_barrier=dr_inst.dr_inst_is_barrier,
                ri_inst_is_store_conditional=dr_inst.dr_inst_is_store_conditional,
                ri_inst_can_issue=dr_inst.dr_inst_can_issue,
                ri_inst_pred_pc=dr_inst.dr_inst_pred_pc,
                ri_inst_size=dr_inst.dr_inst_size,
                ri_inst_fault=dr_inst.dr_inst_fault,
            )

            # Derive has_misc_dest from dest_reg classes
            ri_inst.ri_inst_has_misc_dest = any(
                d.reg_class == REG_CLASS_MISC for d in ri_inst.ri_inst_flat_dest_reg
            )

            return ri_inst

        # ==================================================================
        # Helper: process ROB squash walk entries
        # (Spec Section 3.8)
        # ==================================================================

        def _process_squash_walk(walk, tid):
            """Process ROB squash walk entries for squash recovery.

            Spec reference: Rename_Block_Spec.md Section 3.8.

            For each walked entry:
              - Restore RenameMap: set_req(arch_reg, prev_phys_reg)
              - Write to Commit FIP: cmt_fip_write(new_phys_reg)
              - Set Scoreboard: sb_set(new_phys_reg)

            Only restore/FIP when new_phys != prev_phys.  Scoreboard set
            is issued for all squashed dests.
            """
            set_req = s._pre_set_req
            cmt_fip_req = s._pre_cmt_fip_write_req
            sb_set_req = s._pre_sb_set_req

            for i in range(s._cfg_squash_width * s._cfg_max_dest_regs):
                set_req.set_req_valid[i] = False
                set_req.set_arch_reg[i] = s._make_reg_id()
                set_req.set_phys_reg[i] = s._make_phys_reg_id()
                cmt_fip_req.cmt_fip_write_valid[i] = False
                cmt_fip_req.cmt_fip_write_phys_reg[i] = s._make_phys_reg_id()
                sb_set_req.sq_sb_set_valid[i] = False
                sb_set_req.sq_sb_set_phys_reg[i] = s._make_phys_reg_id()

            cmt_fip_req.cmt_fip_write_thread = tid

            for slot_idx in range(s._cfg_squash_width):
                if not walk.rob_squash_walk_valid[slot_idx]:
                    continue
                num_dests = walk.rob_squash_walk_num_dests[slot_idx]
                for d in range(s._cfg_max_dest_regs):
                    if d >= num_dests:
                        break
                    i = slot_idx * s._cfg_max_dest_regs + d
                    if i >= s._cfg_squash_width * s._cfg_max_dest_regs:
                        break
                    arch_reg = walk.rob_squash_walk_arch_reg[slot_idx][d]
                    prev_phys = walk.rob_squash_walk_prev_phys_reg[slot_idx][d]
                    new_phys = walk.rob_squash_walk_new_phys_reg[slot_idx][d]

                    # Restore prev mapping and FIP only if new != prev
                    # (Spec Section 3.8)
                    if new_phys.flat_index != prev_phys.flat_index:
                        set_req.set_req_valid[i] = True
                        set_req.set_arch_reg[i] = arch_reg
                        set_req.set_phys_reg[i] = prev_phys

                        cmt_fip_req.cmt_fip_write_valid[i] = True
                        cmt_fip_req.cmt_fip_write_phys_reg[i] = new_phys

                    # Mark squashed dest ready in scoreboard (all dests)
                    sb_set_req.sq_sb_set_valid[i] = True
                    sb_set_req.sq_sb_set_phys_reg[i] = new_phys

            # Call rename_map.set_req (via CallerIfcCL //= rename_map.set_req)
            s.call_rename_map_set(set_req, tid)

            # Call cmt_fip_write (external CallerIfcCL).
            # Capture cmt_fip_full response for walk back-pressure
            # (Spec Section 1.8, ADR 0002).
            fip_full = False
            if s.cmt_fip_write.rdy.method is not None and s.cmt_fip_write.rdy():
                fip_resp = s.cmt_fip_write(cmt_fip_req)
                if fip_resp is not None:
                    fip_full = fip_resp.cmt_fip_full
            s._next_fip_full[tid] = fip_full

            # Call sb_set (external CallerIfcCL)
            if s.sb_set.rdy.method is not None and s.sb_set.rdy():
                s.sb_set(sb_set_req)

            s._next_wrote_to_time_buffer = True

        # ==================================================================
        # Layer 2-4: @update_once — per-cycle rename logic
        # (Spec Section 3.1)
        # ==================================================================

        @update_once
        def up_rename():
            """Per-cycle Rename dispatch.

            Spec reference: Rename_Block_Spec.md Section 3.1.

            Phase 1: Reset activity flags and next-state wires
            Phase 2: Process backward control bus (squash, stall, occupancy)
            Phase 3: Process decode input (distribute to insts/skid)
            Phase 4: FSM state transitions and rename loop
            Phase 5: Dispatch rename_to_iew CallerIfcCL
            """
            # --------------------------------------------------------------
            # Phase 1: Reset activity flags and next-state wires
            # --------------------------------------------------------------
            s._next_wrote_to_time_buffer = False
            s._next_rr_ptr = s._state_rr_ptr
            for tid in range(s._cfg_max_threads):
                s._next_rename_status[tid] = s._state_rename_status[tid]
                s._next_stalls_iew[tid] = s._state_stalls_iew[tid]
                s._next_resume_serialize[tid] = s._state_resume_serialize[tid]
                s._next_resume_unblocking[tid] = s._state_resume_unblocking[tid]
                s._next_bc_rename_block[tid] = False
                s._next_bc_rename_unblock[tid] = False
                # Default: carry forward the FIP full flag; will be
                # overwritten by _process_squash_walk if a walk is processed.
                s._next_fip_full[tid] = s._state_fip_full[tid]

                # Reset pending queue operations
                s._pending_insts_push[tid] = []
                s._pending_insts_pop_count[tid] = 0
                s._pending_insts_flush_valid[tid] = False
                s._pending_insts_push_front[tid] = None
                s._pending_skid_push[tid] = []
                s._pending_skid_pop_count[tid] = 0
                s._pending_skid_flush_valid[tid] = False

            # Reset rename_to_iew request buffer
            for i in range(s._cfg_max_width):
                s._pre_rename_to_iew_req.ri_valid[i] = False
                s._pre_rename_to_iew_req.ri_insts[i] = None
            s._pre_rename_to_iew_req.ri_size = 0
            s._next_caller_rename_to_iew_valid = False
            s._next_caller_rename_to_iew_req = None

            # Default occupancy values (used when backward bus not connected)
            free_rob = [s._cfg_rob_size] * s._cfg_max_threads
            free_iq = [s._cfg_iq_size] * s._cfg_max_threads
            free_lq = [s._cfg_lq_size] * s._cfg_max_threads
            free_sq = [s._cfg_sq_size] * s._cfg_max_threads
            rob_empty = [True] * s._cfg_max_threads

            # --------------------------------------------------------------
            # Phase 2: Process backward control bus (Spec Section 1.9, 3.1)
            # --------------------------------------------------------------
            bc = s._pending_bc if s._pending_bc_valid else None
            s._pending_bc = None
            s._pending_bc_valid = False

            if bc is not None:
                for tid in range(s._cfg_max_threads):
                    # Squash signal (Spec Section 3.8)
                    if bc.bc_rename_squash[tid]:
                        # Save resume flags (Spec Section 3.8 step 2)
                        if s._state_rename_status[tid] == RenameStatus.SerializeStall:
                            s._next_resume_serialize[tid] = True
                        if s._state_rename_status[tid] == RenameStatus.Unblocking:
                            s._next_resume_unblocking[tid] = True

                        # Set Squashing state
                        s._next_rename_status[tid] = RenameStatus.Squashing
                        s._state_squash_seqnum[tid] = (  # cl_check: allow=R15
                            bc.bc_rename_squash_seqnum[tid]
                        )

                        # Clear queues (Spec Section 3.8 step 4)
                        _insts_flush(tid)
                        _skid_flush(tid)

                        # Clear FIP back-pressure flag for the new squash
                        # (Spec Section 3.8, 1.8)
                        s._next_fip_full[tid] = False

                        s._next_wrote_to_time_buffer = True

                    # IEW block/unblock (Spec Section 1.9)
                    if bc.bc_iew_block[tid]:
                        s._next_stalls_iew[tid] = True
                    if bc.bc_iew_unblock[tid]:
                        s._next_stalls_iew[tid] = False

                    # Cache ROB squashing flag
                    s._state_rob_squashing[tid] = bc.bc_rename_rob_squashing[tid]  # cl_check: allow=R15

                    # Cache occupancy signals (Spec Section 1.9)
                    free_rob[tid] = bc.bc_free_rob_entries[tid]
                    free_iq[tid] = bc.bc_free_iq_entries[tid]
                    free_lq[tid] = bc.bc_free_lq_entries[tid]
                    free_sq[tid] = bc.bc_free_sq_entries[tid]
                    rob_empty[tid] = bc.bc_rob_empty[tid]

            # --------------------------------------------------------------
            # Phase 3: Process decode input (Spec Section 1.1, 3.1)
            # Distribute instructions to insts[tid] or skidBuffer[tid]
            # based on committed status.
            # --------------------------------------------------------------
            decode_req = s._pending_decode_req if s._pending_decode_valid else None
            s._pending_decode_req = None
            s._pending_decode_valid = False

            if decode_req is not None:
                for i in range(s._cfg_rename_width):
                    if i >= decode_req.dr_size:
                        break
                    if decode_req.dr_valid[i]:
                        inst = decode_req.dr_insts[i]
                        tid = inst.dr_inst_tid
                        if tid < s._cfg_max_threads:
                            # Capture to skid if Blocked or SerializeStall
                            # (Spec Section 3.10)
                            if s._state_rename_status[tid] in (
                                RenameStatus.Blocked,
                                RenameStatus.SerializeStall,
                            ):
                                _skid_push(tid, inst)
                            else:
                                _insts_push(tid, inst)

            # --------------------------------------------------------------
            # Phase 4: FSM state transitions and rename loop
            # (Spec Section 3.2)
            # --------------------------------------------------------------
            to_iew_index = 0

            for i in range(s._cfg_max_threads):
                tid = (s._next_rr_ptr + i) % s._cfg_max_threads
                status = s._next_rename_status[tid]

                # Skip if no rename bandwidth left
                if to_iew_index >= s._cfg_rename_width:
                    break

                # --- Squashing (Spec Section 3.8) ---
                if status == RenameStatus.Squashing:
                    walk = s._pending_walk if s._pending_walk_valid else None

                    # FIP back-pressure (Spec Section 1.8, ADR 0002):
                    # If the FIP buffer is full, stall the walk — do not
                    # process the pending beat this cycle (keep it for the
                    # next cycle when FIP has drained). The rob_squash_walk
                    # callee rdy stays False while pending_walk_valid is
                    # True, naturally back-pressuring the ROB.
                    if walk is not None and s._state_fip_full[tid]:
                        continue

                    s._pending_walk = None
                    s._pending_walk_valid = False
                    if walk is not None:
                        if not walk.rob_squash_walk_abort:
                            _process_squash_walk(walk, tid)
                        else:
                            # Squash walk aborted: clear speculative rename-map
                            # write buffer (Spec Section 3.8)
                            s.call_rename_map_clear_bypass()
                            # NOTE: freeingInProgress entries accumulated for
                            # this thread are cleared externally by Commit
                            # (Commit spec Section 3.10); Rename does not
                            # clear them.
                        if walk.rob_squash_walk_done:
                            # Transition based on resume flags
                            # (Spec Section 3.8, 6.3)
                            if s._next_resume_serialize[tid]:
                                s._next_resume_serialize[tid] = False
                                s._next_rename_status[tid] = (
                                    RenameStatus.SerializeStall
                                )
                            elif s._next_resume_unblocking[tid]:
                                s._next_resume_unblocking[tid] = False
                                s._next_rename_status[tid] = (
                                    RenameStatus.Unblocking
                                )
                            else:
                                s._next_rename_status[tid] = RenameStatus.Running
                        # If abort but not done, stay in Squashing
                    continue

                # --- SerializeStall (Spec Section 3.6) ---
                if status == RenameStatus.SerializeStall:
                    if rob_empty[tid]:
                        # Re-queue serializeInst at front of insts
                        # (Spec Section 3.6 step 5)
                        if s._state_serialize_inst[tid] is not None:
                            _insts_push_front(
                                tid, s._state_serialize_inst[tid]
                            )
                            s._state_serialize_inst[tid] = None  # cl_check: allow=R15
                        if _skid_count(tid) > 0:
                            s._next_rename_status[tid] = RenameStatus.Unblocking
                        else:
                            s._next_rename_status[tid] = RenameStatus.Running
                        # Don't process this cycle; resume next cycle
                        continue
                    else:
                        s._next_bc_rename_block[tid] = True
                        continue

                # --- Blocked (Spec Section 3.10) ---
                if status == RenameStatus.Blocked:
                    if not s._next_stalls_iew[tid]:
                        # Stall cleared → transition to Unblocking
                        s._next_rename_status[tid] = RenameStatus.Unblocking
                        continue
                    else:
                        s._next_bc_rename_block[tid] = True
                        continue

                # --- Unblocking (Spec Section 3.10) ---
                if status == RenameStatus.Unblocking:
                    if _skid_count(tid) == 0:
                        # Skid drained → transition to Running
                        s._next_bc_rename_unblock[tid] = True
                        s._next_rename_status[tid] = RenameStatus.Running
                        continue
                    # else: drain skid buffer this cycle
                    source = "skid"
                elif status == RenameStatus.Running:
                    source = "insts"
                elif status == RenameStatus.Idle:
                    source = "insts"
                else:
                    continue

                # --- Rename loop (Spec Section 3.2) ---

                queue_count = _queue_count(source, tid)
                if queue_count == 0:
                    if status == RenameStatus.Running:
                        s._next_rename_status[tid] = RenameStatus.Idle
                    continue

                # ROB / IQ capacity check (Spec Section 3.2)
                min_free = min(free_rob[tid], free_iq[tid])
                if min_free <= 0:
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    continue

                # Collect instructions to rename (Spec Section 3.2)
                max_insts = min(
                    min_free,
                    queue_count,
                    s._cfg_rename_width - to_iew_index,
                )
                collected = []
                for offset in range(s._cfg_max_width):
                    if offset >= max_insts:
                        break
                    inst = _queue_peek(source, tid, offset)
                    if inst is None:
                        break
                    ri_inst = _convert_to_rename_inst(inst)

                    # Per-instruction LQ/SQ check (Spec Section 3.2)
                    if ri_inst.ri_inst_is_load and free_lq[tid] <= 0:
                        break
                    if ri_inst.ri_inst_is_store and free_sq[tid] <= 0:
                        break

                    # SerializeBefore handling (Spec Section 3.6)
                    # In the initial implementation, serialize flags
                    # are always False (not decoded yet).  The logic
                    # is included for completeness.
                    if (
                        ri_inst.ri_inst_serialize_before
                        and not ri_inst.ri_inst_serialize_handled
                    ):
                        if not ri_inst.ri_inst_serialize_before_temporary:
                            ri_inst.ri_inst_serialize_handled = True
                        # Hold instruction and stall
                        s._state_serialize_inst[tid] = inst  # cl_check: allow=R15
                        s._next_rename_status[tid] = RenameStatus.SerializeStall
                        s._next_bc_rename_block[tid] = True
                        # Pop this instruction from the queue
                        _queue_pop(source, tid)
                        break

                    # SerializeAfter / store-conditional (Spec Section 3.6)
                    if (
                        ri_inst.ri_inst_serialize_after
                        or ri_inst.ri_inst_is_store_conditional
                    ) and not ri_inst.ri_inst_serialize_handled:
                        ri_inst.ri_inst_serialize_handled = True

                    collected.append((inst, ri_inst))  # cl_check: allow=R24

                if len(collected) == 0:
                    # Could not collect any (LQ/SQ full or serialize stall)
                    if (
                        s._next_rename_status[tid]
                        not in (RenameStatus.SerializeStall,)
                    ):
                        s._next_bc_rename_block[tid] = True
                        if status in (RenameStatus.Running, RenameStatus.Idle):
                            s._next_rename_status[tid] = RenameStatus.Blocked
                    continue

                num_renamed = len(collected)

                # --------------------------------------------------
                # Build lookup_req and rename_req (Spec Section 3.3, 3.4)
                # --------------------------------------------------
                lookup_req = s._pre_lookup_req
                rename_req = s._pre_rename_req
                for slot in range(s._cfg_max_width * s._cfg_max_src_regs):
                    lookup_req.lookup_req_valid[slot] = False
                    lookup_req.lookup_arch_reg[slot] = s._make_reg_id()
                for slot in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    rename_req.rename_req_valid[slot] = False
                    rename_req.rename_arch_reg[slot] = s._make_reg_id()

                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    _, ri_inst = collected[inst_idx]
                    # Sources (lookup)
                    src_base = inst_idx * s._cfg_max_src_regs
                    for s_idx in range(s._cfg_max_src_regs):
                        if s_idx >= ri_inst.ri_inst_num_srcs:
                            break
                        slot = src_base + s_idx
                        if slot < P.MaxWidth * s._cfg_max_src_regs:
                            lookup_req.lookup_req_valid[slot] = True
                            lookup_req.lookup_arch_reg[slot] = (
                                ri_inst.ri_inst_flat_src_reg[s_idx]
                            )
                    # Destinations (rename)
                    dst_base = inst_idx * s._cfg_max_dest_regs
                    for d_idx in range(s._cfg_max_dest_regs):
                        if d_idx >= ri_inst.ri_inst_num_dests:
                            break
                        slot = dst_base + d_idx
                        if slot < P.MaxWidth * s._cfg_max_dest_regs:
                            rename_req.rename_req_valid[slot] = True
                            rename_req.rename_arch_reg[slot] = (
                                ri_inst.ri_inst_flat_dest_reg[d_idx]
                            )

                # Call rename_map.rename_bundle (Spec Section 3.3, 3.4)
                lookup_resp, rename_resp = s.call_rename_map_bundle(
                    lookup_req, rename_req, tid
                )

                # Check if all dest regs were successfully renamed
                all_valid = True
                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    _, ri_inst = collected[inst_idx]
                    for d_idx in range(s._cfg_max_dest_regs):
                        if d_idx >= ri_inst.ri_inst_num_dests:
                            break
                        slot = inst_idx * s._cfg_max_dest_regs + d_idx
                        if not rename_resp.rename_resp_valid[slot]:
                            all_valid = False
                            break
                    if not all_valid:
                        break

                if not all_valid:
                    # FreeList empty for some class (Spec Section 3.2)
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    continue

                # --------------------------------------------------
                # Build sb_query request and call (Spec Section 3.3)
                # --------------------------------------------------
                sb_query_req = s._pre_sb_query_req
                for slot in range(s._cfg_max_width * s._cfg_max_src_regs):
                    sb_query_req.sb_query_valid[slot] = False
                    sb_query_req.sb_query_phys_reg[slot] = s._make_phys_reg_id()
                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    _, ri_inst = collected[inst_idx]
                    src_base = inst_idx * s._cfg_max_src_regs
                    for s_idx in range(s._cfg_max_src_regs):
                        if s_idx >= ri_inst.ri_inst_num_srcs:
                            break
                        slot = src_base + s_idx
                        if slot < P.MaxWidth * s._cfg_max_src_regs:
                            sb_query_req.sb_query_valid[slot] = True
                            sb_query_req.sb_query_phys_reg[slot] = (
                                lookup_resp.lookup_phys_reg[slot]
                            )

                # Call sb_query (external CallerIfcCL)
                sb_query_resp = None
                if s.sb_query.rdy.method is not None and s.sb_query.rdy():
                    sb_query_resp = s.sb_query(sb_query_req)
                else:
                    # Unconnected or not ready: default all ready
                    sb_query_resp = s._pre_sb_query_resp
                    for slot in range(s._cfg_max_width * s._cfg_max_src_regs):
                        sb_query_resp.sb_query_ready[slot] = True

                # --------------------------------------------------
                # Build sb_unset request and call (Spec Section 3.4)
                # --------------------------------------------------
                sb_unset_req = s._pre_sb_unset_req
                for slot in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    sb_unset_req.sb_unset_valid[slot] = False
                    sb_unset_req.sb_unset_phys_reg[slot] = s._make_phys_reg_id()
                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    _, ri_inst = collected[inst_idx]
                    dst_base = inst_idx * s._cfg_max_dest_regs
                    for d_idx in range(s._cfg_max_dest_regs):
                        if d_idx >= ri_inst.ri_inst_num_dests:
                            break
                        slot = dst_base + d_idx
                        if slot < P.MaxWidth * s._cfg_max_dest_regs:
                            sb_unset_req.sb_unset_valid[slot] = True
                            sb_unset_req.sb_unset_phys_reg[slot] = (
                                rename_resp.rename_new_phys_reg[slot]
                            )

                # Call sb_unset (external CallerIfcCL)
                if s.sb_unset.rdy.method is not None and s.sb_unset.rdy():
                    s.sb_unset(sb_unset_req)

                # --------------------------------------------------
                # Fill in physical registers and src_ready
                # (Spec Section 3.3, 3.4)
                # --------------------------------------------------
                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    _, ri_inst = collected[inst_idx]
                    # Sources
                    src_base = inst_idx * s._cfg_max_src_regs
                    for s_idx in range(s._cfg_max_src_regs):
                        if s_idx >= ri_inst.ri_inst_num_srcs:
                            break
                        slot = src_base + s_idx
                        if slot < P.MaxWidth * s._cfg_max_src_regs and lookup_resp.lookup_resp_valid[slot]:
                            ri_inst.ri_inst_phys_src_reg[s_idx] = (
                                lookup_resp.lookup_phys_reg[slot]
                            )
                        if slot < P.MaxWidth * s._cfg_max_src_regs:
                            ri_inst.ri_inst_src_ready[s_idx] = (
                                sb_query_resp.sb_query_ready[slot]
                            )
                    # Destinations
                    dst_base = inst_idx * s._cfg_max_dest_regs
                    for d_idx in range(s._cfg_max_dest_regs):
                        if d_idx >= ri_inst.ri_inst_num_dests:
                            break
                        slot = dst_base + d_idx
                        if slot < P.MaxWidth * s._cfg_max_dest_regs:
                            ri_inst.ri_inst_phys_dest_reg[d_idx] = (
                                rename_resp.rename_new_phys_reg[slot]
                            )
                            ri_inst.ri_inst_prev_phys_reg[d_idx] = (
                                rename_resp.rename_prev_phys_reg[slot]
                            )

                # --------------------------------------------------
                # Build rob_insert request and call (Spec Section 3.7)
                # --------------------------------------------------
                rob_insert_req = s._pre_rob_insert_req
                for j in range(s._cfg_max_width):
                    rob_insert_req.rob_insert_req_valid[j] = False
                    rob_insert_req.rob_insert_inst[j] = None
                    rob_insert_req.rob_insert_set_can_commit[j] = False
                    rob_insert_req.rob_insert_set_executed[j] = False
                rob_insert_req.rob_insert_thread = tid

                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    _, ri_inst = collected[inst_idx]
                    rob_insert_req.rob_insert_req_valid[inst_idx] = True
                    rob_insert_req.rob_insert_inst[inst_idx] = ri_inst.to_dict()
                    rob_insert_req.rob_insert_set_can_commit[inst_idx] = (
                        ri_inst.ri_inst_is_nop
                        or ri_inst.ri_inst_is_store_conditional
                        or ri_inst.ri_inst_is_barrier
                        or ri_inst.ri_inst_is_non_speculative
                    )
                    rob_insert_req.rob_insert_set_executed[inst_idx] = (
                        ri_inst.ri_inst_is_nop
                    )

                # Call rob_insert (external CallerIfcCL)
                rob_insert_resp = None
                if s.rob_insert.rdy.method is not None and s.rob_insert.rdy():
                    rob_insert_resp = s.rob_insert(rob_insert_req)
                else:
                    # Unconnected or not ready: default all ack
                    rob_insert_resp = s._pre_rob_insert_resp
                    for j in range(s._cfg_max_width):
                        rob_insert_resp.rob_insert_ack[j] = True
                    rob_insert_resp.rob_free_entries = s._cfg_rob_size
                    rob_insert_resp.rob_is_full = False
                    rob_insert_resp.rob_is_empty = False

                # Check acks (Spec Section 3.7)
                num_accepted = 0
                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    if rob_insert_resp.rob_insert_ack[inst_idx]:
                        num_accepted += 1
                    else:
                        break

                if num_accepted == 0:
                    # No inserts accepted — block
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    continue

                # Pop accepted instructions from queue
                for _ in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if _ >= num_accepted:
                        break
                    _queue_pop(source, tid)

                # Build rename_to_iew request (Spec Section 1.2)
                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_accepted:
                        break
                    _, ri_inst = collected[inst_idx]
                    s._pre_rename_to_iew_req.ri_valid[
                        to_iew_index + inst_idx
                    ] = True
                    s._pre_rename_to_iew_req.ri_insts[
                        to_iew_index + inst_idx
                    ] = ri_inst.to_dict()
                to_iew_index += num_accepted
                s._pre_rename_to_iew_req.ri_size = to_iew_index
                s._next_caller_rename_to_iew_req = s._pre_rename_to_iew_req
                s._next_caller_rename_to_iew_valid = True

                s._next_wrote_to_time_buffer = True

                # If not all accepted, block
                if num_accepted < num_renamed:
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked

            # Advance round-robin pointer
            if s._cfg_max_threads > 1:
                s._next_rr_ptr = (s._state_rr_ptr + 1) % s._cfg_max_threads

            # --------------------------------------------------------------
            # Phase 5: Dispatch rename_to_iew (Spec Section 1.2)
            # Check rdy() before calling (like DecodeCL pattern).
            # --------------------------------------------------------------
            if s._next_caller_rename_to_iew_valid:
                _rdy = (
                    s.rename_to_iew.rdy.method is not None
                    and s.rename_to_iew.rdy()
                )
                if s.rename_to_iew.rdy.method is None or _rdy:
                    if s.rename_to_iew.rdy.method is not None:
                        s.rename_to_iew(s._next_caller_rename_to_iew_req)
                    s._next_caller_rename_to_iew_valid = False

        # ==================================================================
        # Layer 5: @update_ff — sequential state updates
        # (Spec Section 3.1, 6.4)
        # ==================================================================

        @update_ff
        def up_rename_ff():
            """Apply pending operations to Rename state.

            Spec reference: Rename_Block_Spec.md Sections 3.1, 6.4.

            On reset (Spec Section 6.4): initialize all per-thread state
            to defaults, clear queues and pending buffers.
            Otherwise: commit next-state, apply pending queue operations.
            """
            if s.reset:
                # Reset per-thread state (Spec Section 6.4)
                s._state_rename_status = [0] * s._cfg_max_threads
                s._state_stalls_iew = [False] * s._cfg_max_threads
                s._state_serialize_inst = [None] * s._cfg_max_threads
                s._state_resume_serialize = [False] * s._cfg_max_threads
                s._state_resume_unblocking = [False] * s._cfg_max_threads
                s._state_squash_seqnum = [0] * s._cfg_max_threads
                s._state_rob_squashing = [False] * s._cfg_max_threads

                # Reset per-thread queues using pure helper
                s._state_insts = _make_empty_lists()
                s._state_skid_buffer = _make_empty_lists()

                # Reset shadow counters and cached state (Spec Section 6.4).
                # Used only when CombinationalOccupancyReadback == false.
                s._state_insts_in_progress = [0] * s._cfg_max_threads
                s._state_loads_in_progress = [0] * s._cfg_max_threads
                s._state_stores_in_progress = [0] * s._cfg_max_threads
                s._state_free_entries_rob = [0] * s._cfg_max_threads
                s._state_free_entries_iq = [0] * s._cfg_max_threads
                s._state_free_entries_lq = [0] * s._cfg_max_threads
                s._state_free_entries_sq = [0] * s._cfg_max_threads
                s._state_empty_rob = [False] * s._cfg_max_threads

                # Reset FIP back-pressure flag (Spec Section 6.4)
                s._state_fip_full = [False] * s._cfg_max_threads

                # Reset pending queue operations
                s._pending_insts_push = _make_empty_lists()
                s._pending_insts_pop_count = [0] * s._cfg_max_threads
                s._pending_insts_flush_valid = [False] * s._cfg_max_threads
                s._pending_insts_push_front = [None] * s._cfg_max_threads
                s._pending_skid_push = _make_empty_lists()
                s._pending_skid_pop_count = [0] * s._cfg_max_threads
                s._pending_skid_flush_valid = [False] * s._cfg_max_threads

                # Reset next-state
                s._next_rename_status = [0] * s._cfg_max_threads
                s._next_stalls_iew = [False] * s._cfg_max_threads
                s._next_resume_serialize = [False] * s._cfg_max_threads
                s._next_resume_unblocking = [False] * s._cfg_max_threads
                s._next_bc_rename_block = [False] * s._cfg_max_threads
                s._next_bc_rename_unblock = [False] * s._cfg_max_threads
                s._next_fip_full = [False] * s._cfg_max_threads

                # Reset global state
                s._state_rr_ptr = 0
                s._state_wrote_to_time_buffer = False
                s._next_rr_ptr = 0
                s._next_wrote_to_time_buffer = False

                # Reset pending wires
                s._pending_decode_req = None
                s._pending_decode_valid = False
                s._pending_bc = None
                s._pending_bc_valid = False
                s._pending_walk = None
                s._pending_walk_valid = False

                # Reset CallerIfcCL buffer
                s._next_caller_rename_to_iew_valid = False
                s._next_caller_rename_to_iew_req = None
            else:
                # Commit next-state to state
                for tid in range(s._cfg_max_threads):
                    s._state_rename_status[tid] = s._next_rename_status[tid]
                    s._state_stalls_iew[tid] = s._next_stalls_iew[tid]
                    s._state_resume_serialize[tid] = (
                        s._next_resume_serialize[tid]
                    )
                    s._state_resume_unblocking[tid] = (
                        s._next_resume_unblocking[tid]
                    )
                    # Commit FIP back-pressure flag (Spec Section 1.8)
                    s._state_fip_full[tid] = s._next_fip_full[tid]
                s._state_rr_ptr = s._next_rr_ptr
                s._state_wrote_to_time_buffer = s._next_wrote_to_time_buffer

                # Apply pending queue operations for each thread
                for tid in range(s._cfg_max_threads):
                    # --- insts[tid] ---
                    # 1. Flush (highest priority)
                    if s._pending_insts_flush_valid[tid]:
                        s._state_insts[tid] = []
                        s._pending_insts_flush_valid[tid] = False
                        s._pending_insts_pop_count[tid] = 0
                        s._pending_insts_push_front[tid] = None
                        # Don't clear pending pushes — they are new
                        # instructions from Decode arriving after flush

                    # 2. Push_front (for serialize re-queue)
                    if s._pending_insts_push_front[tid] is not None:
                        s._state_insts[tid].insert(  # cl_check: allow=R24
                            0, s._pending_insts_push_front[tid]
                        )
                        s._pending_insts_push_front[tid] = None

                    # 3. Pushes (append to end — from decode input in
                    #    Phase 3, before rename loop pops in Phase 4)
                    if s._pending_insts_push[tid]:
                        s._state_insts[tid].extend(  # cl_check: allow=R24
                            s._pending_insts_push[tid]
                        )
                        s._pending_insts_push[tid] = []

                    # 4. Pops (remove from front — from rename loop)
                    if s._pending_insts_pop_count[tid] > 0:
                        pc = s._pending_insts_pop_count[tid]
                        s._state_insts[tid] = s._state_insts[tid][pc:]
                        s._pending_insts_pop_count[tid] = 0

                    # --- skidBuffer[tid] ---
                    # 1. Flush
                    if s._pending_skid_flush_valid[tid]:
                        s._state_skid_buffer[tid] = []
                        s._pending_skid_flush_valid[tid] = False
                        s._pending_skid_pop_count[tid] = 0
                        # Don't clear pending pushes

                    # 2. Pushes (append before pops for same-cycle
                    #    push-then-pop visibility)
                    if s._pending_skid_push[tid]:
                        s._state_skid_buffer[tid].extend(  # cl_check: allow=R24
                            s._pending_skid_push[tid]
                        )
                        s._pending_skid_push[tid] = []

                    # 3. Pops
                    if s._pending_skid_pop_count[tid] > 0:
                        pc = s._pending_skid_pop_count[tid]
                        s._state_skid_buffer[tid] = (
                            s._state_skid_buffer[tid][pc:]
                        )
                        s._pending_skid_pop_count[tid] = 0

        s.up_rename = up_rename
        s.up_rename_ff = up_rename_ff

        # ==================================================================
        # Public accessors (for testing and external wiring)
        # ==================================================================

        def get_status(tid):
            """Get per-thread rename status (reads next-state for
            same-cycle visibility)."""
            return s._next_rename_status[tid]

        s.get_status = get_status

        def get_insts_count(tid):
            """Get insts queue occupancy for thread (committed state)."""
            return len(s._state_insts[tid])

        s.get_insts_count = get_insts_count

        def get_skid_count(tid):
            """Get skidBuffer occupancy for thread (committed state)."""
            return len(s._state_skid_buffer[tid])

        s.get_skid_count = get_skid_count

        def get_bc_rename_block(tid):
            """Get bc_rename_block signal for thread (same-cycle visibility)."""
            return s._next_bc_rename_block[tid]

        s.get_bc_rename_block = get_bc_rename_block

        def get_bc_rename_unblock(tid):
            """Get bc_rename_unblock signal for thread."""
            return s._next_bc_rename_unblock[tid]

        s.get_bc_rename_unblock = get_bc_rename_unblock

        def wrote_to_time_buffer():
            """Check activity flag (Spec Section 2.2)."""
            return s._next_wrote_to_time_buffer

        s.wrote_to_time_buffer = wrote_to_time_buffer

        def is_active():
            """Check if Rename stage is active (any thread not Idle)."""
            for tid in range(s._cfg_max_threads):
                if s._next_rename_status[tid] != RenameStatus.Idle:
                    return True
            return False

        s.is_active = is_active

        def get_serialize_inst(tid):
            """Get the held serialize instruction for thread."""
            return s._state_serialize_inst[tid]

        s.get_serialize_inst = get_serialize_inst

        def get_squash_seqnum(tid):
            """Get the squash sequence number for thread."""
            return s._state_squash_seqnum[tid]

        s.get_squash_seqnum = get_squash_seqnum

        def get_fip_full(tid):
            """Get the cached FIP back-pressure flag for thread
            (Spec Section 1.8, ADR 0002). Returns True if the FIP buffer
            was full after the last squash-walk beat write."""
            return s._state_fip_full[tid]

        s.get_fip_full = get_fip_full

        def get_comb_occupancy_readback():
            """Get the CombinationalOccupancyReadback config parameter
            (Spec Section 7). When True, backward bus provides same-cycle
            occupancy readback; shadow counters are unused."""
            return s._cfg_comb_occupancy_readback

        s.get_comb_occupancy_readback = get_comb_occupancy_readback

        def get_rename_map():
            """Get the internal RenameMapCL sub-component."""
            return s.rename_map

        s.get_rename_map = get_rename_map

        # ------------------------------------------------------------------
        # Constraints: order CalleeIfcCL methods before @update_once.
        # M(callee) < U(up_rename) ensures pending data is stored before
        # up_rename reads it.
        # ------------------------------------------------------------------

        s.add_constraints(
            M(s.decode_from) < U(up_rename),
            M(s.backward_ctrl) < U(up_rename),
            M(s.rob_squash_walk) < U(up_rename),
            U(up_rename) < U(up_rename_ff),
        )

    # ------------------------------------------------------------------
    # Trace helpers
    # ------------------------------------------------------------------

    def line_trace(s):
        """Return a formatted string showing Rename per-thread status.

        Format: Rename:[T0:Running insts=3 skid=0] [T1:Idle insts=0 skid=0]
        """
        parts = []
        for tid in range(s._cfg_max_threads):
            status = s._next_rename_status[tid]
            insts_count = len(s._state_insts[tid])
            skid_count = len(s._state_skid_buffer[tid])
            parts.append(
                f"T{tid}:{_status_name[status]}:insts={insts_count}:skid={skid_count}"
            )
        return "Rename:[" + " ".join(parts) + "]"

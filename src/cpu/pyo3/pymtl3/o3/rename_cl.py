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
from .interfaces.commit_rob_ifc import (
    ROBCkptRestoreReq,
    ROBCkptRestoreResp,
    ROBCkptSaveReq,
    ROBCkptSaveResp,
)
from .interfaces.decode_rename_ifc import (
    DecodeToRenameReq,
    DynInstDecodeRename,
)
from .interfaces.rename_commit_fip_ifc import (
    RenameCommitFIPWriteReq,
    RenameCommitFIPWriteResp,
)
from .interfaces.rename_iew_ifc import RenameToIEWReq
from .interfaces.rename_map_lookup_ifc import (
    RenameMapLookupReq,
    RenameMapLookupResp,
)
from .interfaces.rename_map_rename_ifc import (
    RenameMapRenameReq,
    RenameMapRenameResp,
)
from .interfaces.rename_map_set_ifc import (
    RenameMapSetReq,
    RenameMapSetResp,
)
from .interfaces.rename_rob_ifc import (
    RenameROBInsertReq,
    RenameROBInsertResp,
    RenameROBSquashWalkResp,
)
from .interfaces.rename_scoreboard_vec_ifc import (
    RenameScoreboardQueryReq,
    RenameScoreboardQueryResp,
    RenameScoreboardSetReq,
    RenameScoreboardUnsetReq,
)
from .interfaces.rename_types import DynInstRename
from .interfaces.renamemap_checkpoint_ifc import (
    RenameMapArchRestoreReq,
    RenameMapCheckpointRestoreReq,
    RenameMapCheckpointRestoreResp,
    RenameMapCheckpointSaveReq,
    RenameMapCheckpointSaveResp,
)
from .interfaces.types import (
    REG_CLASS_MISC,
    PhysRegId,
    RegId,
)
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

_MEM_READ_OPS = {10, 12}  # FloatMemReadOp, MemReadOp
_MEM_WRITE_OPS = {11, 13}  # FloatMemWriteOp, MemWriteOp
# ADR 0005 Spec §3.9: checkpoint save trigger op classes.
# Conditional branch: SKIP checkpoint if ri_inst_branch_confidence_high.
# Indirect branch: ALWAYS checkpoint.
_COND_BRANCH_OPS = {14}  # ConditionalBranchOp
_INDIRECT_BRANCH_OPS = {15}  # IndirectBranchOp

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
# Debug-only helpers (BGE_DEBUG).
#
# Pure functions of their arguments only — no component (`s`) access.  The
# guarded call sites in @update_once / CalleeIfcCL methods are waived with
# `# cl_check: allow=R32`.  Keeping the debug bodies at module scope keeps
# the update blocks and methods FV-pure (R_FV02/R_FV04).
# ---------------------------------------------------------------------------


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
        cfg_squash_checkpoint_interval=P.SquashCheckpointInterval,
        cfg_num_checkpoints=None,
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
        # ADR 0005: checkpoint mandate parameters (Spec §3.9, §7).
        s._cfg_squash_checkpoint_interval = cfg_squash_checkpoint_interval
        # P8 (plan-set 2026-09-25, ruling D7): per-thread ROB partition
        # size, computed with the SAME formula as the ROB's
        # _make_max_entries (rob_cl.py) from the shared P params.  Used as
        # the modulus M of the checkpoint-tag age function
        # age(e) = (A - e) mod M and of the extended distance
        # genDelta * M + age.  Static config — no runtime plumbing needed.
        if P.robPolicy == "Partitioned":
            _p8_threads = cfg_max_threads if cfg_max_threads > 0 else 1
            _p8_max_e = cfg_rob_size // _p8_threads
        elif P.robPolicy == "Threshold" and P.smtROBThreshold > 0:
            _p8_max_e = P.smtROBThreshold
        else:  # "Dynamic" and any other policy: full ROB per thread
            _p8_max_e = cfg_rob_size
        s._cfg_rob_max_entries = _p8_max_e if _p8_max_e > 0 else cfg_rob_size
        # The checkpoint count is a function of THIS instance's ROB, not a
        # global: the pool must fit inside the (rob_idx, 2-bit gen) tag
        # window.  A caller that passes an explicit count is asserting a
        # design choice; the production core passes none and gets the max.
        if cfg_num_checkpoints is None:
            cfg_num_checkpoints = (
                P.CheckpointWindowCount * s._cfg_rob_max_entries - 1
            ) // cfg_squash_checkpoint_interval
        s._cfg_num_checkpoints = cfg_num_checkpoints
        # P8 (ruling D7): construction-time capacity check.  The checkpoint
        # tag is (rob_idx, 2-bit window generation), so the tag space spans
        # CheckpointWindowCount (= 4) ROB partitions; if the mandatory save
        # stream can place more than that many instructions between
        # checkpoint saves, two live tags alias and the CAM is unsound.
        # Same expression as params.MaxCheckpoints (no literal):
        #   MaxCheckpoints * SquashCheckpointInterval < 4 * partition
        # At ROBSize 192 / Interval 16 this is 47 * 16 = 752 < 768;
        # 64 checkpoints (64 * 16 = 1024) must fail here.
        assert (
            cfg_num_checkpoints * cfg_squash_checkpoint_interval
            < P.CheckpointWindowCount * s._cfg_rob_max_entries
        ), (
            "P8 D7: checkpoint count x interval must stay inside the "
            "(rob_idx, 2-bit gen) tag window: "
            f"{cfg_num_checkpoints} * {cfg_squash_checkpoint_interval} = "
            f"{cfg_num_checkpoints * cfg_squash_checkpoint_interval} "
            f">= {P.CheckpointWindowCount} * {s._cfg_rob_max_entries} = "
            f"{P.CheckpointWindowCount * s._cfg_rob_max_entries}"
        )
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
                P.NumPhysVecElemRegs,
                P.NumPhysVecPredRegs,
                P.NumPhysMatRegs,
                P.NumPhysCCRegs,
                P.NumPhysFFlagsRegs,
            ]
        s._cfg_num_phys_regs_per_class = list(cfg_num_phys_regs_per_class)

        if cfg_num_arch_regs_per_class is None:
            # RV64E WS-1: derive from the single top-level source
            # (params.arch_regs_per_class -> NumArchIntRegs), not literals.
            cfg_num_arch_regs_per_class = P.arch_regs_per_class()
        s._cfg_num_arch_regs_per_class = list(cfg_num_arch_regs_per_class)

        if cfg_skid_buffer_max is None:
            cfg_skid_buffer_max = (
                cfg_decode_to_rename_delay + 1
            ) * cfg_decode_width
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
        # cl_check: allow=R30
        s.rename_map = RenameMapCL(  # cl_check: allow=R30
            cfg_num_phys_regs_per_class=s._cfg_num_phys_regs_per_class,
            cfg_num_arch_regs_per_class=s._cfg_num_arch_regs_per_class,
            cfg_max_threads=cfg_max_threads,
            cfg_num_checkpoints=s._cfg_num_checkpoints,
            cfg_max_width=P.MaxWidth,
            cfg_max_src_regs=s._cfg_max_src_regs,
            cfg_max_dest_regs=s._cfg_max_dest_regs,
            # P8 (ruling D7): the partition size M used by the rob_idx
            # extended-distance checkpoint tag ranking.
            cfg_rob_max_entries=s._cfg_rob_max_entries,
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

        # ADR 0005 checkpoint state (Spec §3.8, §3.9):
        # _state_ckpt_seqnum[tid]: seqnum of restored checkpoint (bounds
        #   Phase 2 forward replay range). 0 if no checkpoint found.
        # _state_restore_pending[tid]: True while checkpoint restore is
        #   in progress (Phase 1). Walk processing stalls until done.
        # _state_ckpt_save_pending[tid]: True while a checkpoint save is
        #   in progress. Rename stalls until save completes.
        # _state_interval_counter[tid]: instructions renamed since last
        #   checkpoint save. Triggers mandatory save at threshold.
        # _state_replay_walk_done[tid]: Phase 2 (forward replay) done.
        # _state_free_walk_done[tid]: Phase 3 (free collection) done.
        s._state_ckpt_seqnum = [0] * s._cfg_max_threads
        s._state_restore_pending = [False] * s._cfg_max_threads
        s._state_ckpt_save_pending = [False] * s._cfg_max_threads
        # ADR 0005 fix: latched from _pending_ckpt_forced; when True the next
        # renamed instruction forces a checkpoint save (trap-squash recovery).
        s._state_ckpt_forced = [False] * s._cfg_max_threads
        s._state_interval_counter = [0] * s._cfg_max_threads
        s._state_replay_walk_done = [False] * s._cfg_max_threads
        s._state_free_walk_done = [False] * s._cfg_max_threads

        # P8 (ruling D7) / #80: there is exactly ONE checkpoint-tag store —
        # RenameMap's per-slot (rob_idx, gen) arrays.  Rename keeps no tag
        # mirror: the restore CAM runs inside RenameMap's checkpoint_restore
        # and returns the selected slot to Rename.  The seqnum is diagnostic
        # payload only (never a ranking/coverage key).  Rename keeps just the
        # circular save-slot pointer, a plain counter whose reset rule
        # matches RenameMap's (trap arch-restore re-seed -> 0).
        s._state_ckpt_next_free_local = 0
        s._next_ckpt_next_free_local = 0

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
        s._pending_insts_push = _make_empty_lists()
        s._pending_insts_pop_count = [0] * s._cfg_max_threads
        s._pending_insts_flush_valid = [False] * s._cfg_max_threads
        s._pending_insts_push_front = [None] * s._cfg_max_threads

        # skidBuffer[tid] pending operations
        s._pending_skid_push = _make_empty_lists()
        s._pending_skid_pop_count = [0] * s._cfg_max_threads
        s._pending_skid_flush_valid = [False] * s._cfg_max_threads
        # m11: skid_push_front for SerializeStall re-queue when skid
        # is non-empty (Spec §3.6 step 5, §6.3).
        s._pending_skid_push_front = [None] * s._cfg_max_threads

        # ADR 0005 fix: set on every squash restore (trap or mispredict);
        # forces a checkpoint save on the first instruction renamed on the
        # new path so the re-execution window regains coverage (see
        # _state_ckpt_forced consumer in up_rename).
        s._pending_ckpt_forced = [False] * s._cfg_max_threads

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

        # Next-state wires to remove R15 waivers (move direct state writes
        # to next-state pattern):
        # - _next_squash_seqnum: replaces direct _state_squash_seqnum write
        # - _next_rob_squashing: replaces direct _state_rob_squashing write
        # - _next_serialize_inst_set_valid/_set_val/_clear: replaces direct
        #   _state_serialize_inst writes (set on SerializeBefore, clear on
        #   SerializeStall exit)
        s._next_squash_seqnum = [0] * s._cfg_max_threads
        s._next_rob_squashing = [False] * s._cfg_max_threads
        s._pending_serialize_inst_set_valid = [False] * s._cfg_max_threads
        s._pending_serialize_inst_set_val = [None] * s._cfg_max_threads
        s._pending_serialize_inst_clear = [False] * s._cfg_max_threads

        # ADR 0005 checkpoint next-state wires (Spec §3.8, §3.9):
        s._next_ckpt_seqnum = [0] * s._cfg_max_threads
        s._next_restore_pending = [False] * s._cfg_max_threads
        s._next_ckpt_save_pending = [False] * s._cfg_max_threads
        s._next_interval_counter = [0] * s._cfg_max_threads
        # ADR 0005 fix: one-shot clear for _state_ckpt_forced once the forced
        # checkpoint save trigger has been selected (trap-squash recovery).
        s._next_ckpt_forced_clear = [False] * s._cfg_max_threads
        s._next_replay_walk_done = [False] * s._cfg_max_threads
        s._next_free_walk_done = [False] * s._cfg_max_threads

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
        # ADR 0005: pre-allocated checkpoint request/response objects.
        s._pre_ckpt_save_req = RenameMapCheckpointSaveReq()
        s._pre_ckpt_save_resp = RenameMapCheckpointSaveResp()
        s._pre_ckpt_restore_req = RenameMapCheckpointRestoreReq()
        s._pre_ckpt_restore_resp = RenameMapCheckpointRestoreResp()
        # Pre-allocated arch_map_restore request object (trap squash recovery).
        s._pre_arch_restore_req = RenameMapArchRestoreReq()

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

        # ADR 0005: Rename -> ROB checkpoint metadata (spec §1.5).
        # ckpt_save/ckpt_restore update ROB's ckpt_seqnum/ckpt_slot_index
        # to bound Phase 2 forward replay range.  External //= wired at
        # O3ControlCL (s.rename.rob_ckpt_save //= s.rob.rob_ckpt_save).
        # Guarded call sites allow standalone Rename tests (unconnected).
        s.rob_ckpt_save = CallerIfcCL(Type=ROBCkptSaveResp)
        s.rob_ckpt_restore = CallerIfcCL(Type=ROBCkptRestoreResp)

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

        # ADR 0005: rename_map checkpoint save/restore ports.
        # rename_map_ckpt_save -> rename_map.checkpoint_save
        s.call_rename_map_ckpt_save = CallerIfcCL(
            Type=RenameMapCheckpointSaveResp
        )
        s.call_rename_map_ckpt_save //= s.rename_map.checkpoint_save

        # rename_map_ckpt_restore -> rename_map.checkpoint_restore
        s.call_rename_map_ckpt_restore = CallerIfcCL(
            Type=RenameMapCheckpointRestoreResp
        )
        s.call_rename_map_ckpt_restore //= s.rename_map.checkpoint_restore

        # rename_map_arch_restore -> rename_map.arch_map_restore
        # Used by trap squash recovery (Spec Commit_Block_Spec.md §3.6):
        # restores spec_map from arch_map (precise architectural state)
        # instead of from a stale checkpoint.
        s.call_rename_map_arch_restore = CallerIfcCL(
            Type=RenameMapCheckpointRestoreResp
        )
        s.call_rename_map_arch_restore //= s.rename_map.arch_map_restore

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
            """Effective count: committed + push_front + pending pushes - pops."""
            count = len(s._state_skid_buffer[tid])
            if s._pending_skid_push_front[tid] is not None:
                count += 1
            count += len(s._pending_skid_push[tid])
            count -= s._pending_skid_pop_count[tid]
            return count

        def _skid_peek(tid, offset=0):
            """Peek at item at position (pop_count + offset) in effective queue."""
            pos = s._pending_skid_pop_count[tid] + offset

            if s._pending_skid_push_front[tid] is not None:
                if pos == 0:
                    return s._pending_skid_push_front[tid]
                pos -= 1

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

        def _skid_push_front(tid, inst):
            """Buffer a push to front of skidBuffer[tid] (m11: SerializeStall
            re-queue when skid is non-empty, Spec §3.6 step 5)."""
            s._pending_skid_push_front[tid] = inst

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
                # I6 (plan-set 2026-09-22, Fix 3): `None`-preserving.
                ri_inst_bb_idx=dr_inst.dr_inst_bb_idx,
                ri_inst_num_srcs=dr_inst.dr_inst_num_srcs,
                ri_inst_num_dests=dr_inst.dr_inst_num_dests,
                ri_inst_static_opcode=dr_inst.dr_inst_static_opcode,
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
                # Carried on DynInstDecodeRename (default
                # False). TODO: the producer should be BAC;
                # nothing drives it today.
                ri_inst_branch_confidence_high=(
                    dr_inst.ri_inst_branch_confidence_high
                ),
                ri_inst_can_issue=dr_inst.dr_inst_can_issue,
                ri_inst_pred_pc=dr_inst.dr_inst_pred_pc,
                ri_inst_size=dr_inst.dr_inst_size,
                ri_inst_fault=dr_inst.dr_inst_fault,
                ri_inst_fault_addr=dr_inst.dr_inst_fault_addr,
                ri_inst_fault_addr2=dr_inst.dr_inst_fault_addr2,
                ri_inst_fault_inst=dr_inst.dr_inst_fault_inst,
                # Hypervisor (plan-set 2026-08-13): FORCE_VIRT for hlv/hsv.
                ri_inst_force_virt=dr_inst.dr_inst_force_virt,
                ri_inst_branch_type=dr_inst.dr_inst_branch_type,
                ri_inst_is_uncond=dr_inst.dr_inst_is_uncond,
            )

            # Derive has_misc_dest from dest_reg classes
            ri_inst.ri_inst_has_misc_dest = False
            for d in ri_inst.ri_inst_flat_dest_reg:
                if d.reg_class == REG_CLASS_MISC:
                    ri_inst.ri_inst_has_misc_dest = True
                    break

            return ri_inst

        # ==================================================================
        # Helper: process ROB squash walk entries
        # (Spec Section 3.8)
        # ==================================================================

        def _process_squash_walk(walk, tid):
            """Process ROB squash walk entries for 3-phase forward replay.

            Spec reference: Rename_Block_Spec.md Section 3.8 (ADR 0005).

            ADR 0005 3-phase forward replay:
              - Phase 2 (survivors): ckpt_seqnum < seqnum <= SQ
                Apply setEntry(arch, newPhysReg) via set_req.
                No FIP push, no scoreboard interaction.
              - Phase 3 (squashed): seqnum > SQ
                Push newPhysReg to FIP via cmt_fip_write.
                Mark scoreboard via sb_set.
              Entries with seqnum == 0 (sentinel) or seqnum <= ckpt_seqnum
              are neither (already restored from checkpoint).

            The allocated_new flag gates both Phase 2 setEntry and Phase 3
            FIP/scoreboard operations (skip pinned-register-reuse entries).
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

            # Use _next_* (not _state_*): the squash broadcast handler
            # (Phase 2 of up_rename, runs BEFORE this Phase-3 walk
            # processing) sets _next_squash_seqnum / _next_ckpt_seqnum
            # when a new squash arrives this cycle. The ROB push model
            # (rob_squash_walk CalleeIfcCL) can deliver the first walk
            # beat in the SAME cycle as the squash broadcast, so reading
            # the registered _state_* values would yield the PREVIOUS
            # squash's seqnum and misclassify survivors (seqnum <= SQ) as
            # Phase-3 squashed — freeing their still-live new phys regs
            # via FIP. The re-executed instruction then captures that
            # reg as the "old" mapping and commit frees it again:
            # double-free (root cause of the flat_index=80 assertion).
            # _next_* is the carry-forward default on non-squash cycles
            # (Phase 1 sets _next = _state), so this is safe on every
            # cycle of a multi-cycle walk and schedule-independent.
            ckpt_seqnum = s._next_ckpt_seqnum[tid]
            squash_seqnum = s._next_squash_seqnum[tid]

            has_fip_write = False  # ADR 0005: track valid Phase 3 entries
            for slot_idx in range(s._cfg_squash_width):
                if not walk.rob_squash_walk_valid[slot_idx]:
                    continue
                entry_seqnum = walk.rob_squash_walk_seqnum[slot_idx]
                num_dests = walk.rob_squash_walk_num_dests[slot_idx]

                # Classify entry into Phase 2 or Phase 3 (ADR 0005 §3.8).
                # P7: the walk ITSELF tags every beat's phase
                # (rob_squash_walk_phase) — consume the bit and keep the
                # seqnum classification only as the fixture fallback for
                # responses that predate the field.
                _wph = (
                    walk.rob_squash_walk_phase[slot_idx]
                    if slot_idx < len(walk.rob_squash_walk_phase)
                    else -1
                )
                # P7: the walk ITSELF tags every beat's phase.  The seqnum
                # re-classification was REMOVED by directive: a beat without
                # its phase bit is a hard error.
                if _wph < 0:
                    raise RuntimeError(
                        "P7: rename received walk beat "
                        f"(slot={slot_idx}, seq={entry_seqnum}) without a "
                        "phase bit (rob_squash_walk_phase=-1) — the seqnum "
                        "fallback was removed by directive"
                    )
                is_phase2 = _wph == 0
                is_phase3 = _wph == 1

                if not is_phase2 and not is_phase3:
                    continue

                for d in range(s._cfg_max_dest_regs):
                    if d >= num_dests:
                        break
                    i = slot_idx * s._cfg_max_dest_regs + d
                    if i >= s._cfg_squash_width * s._cfg_max_dest_regs:
                        break
                    allocated_new = walk.rob_squash_walk_allocated_new[
                        slot_idx
                    ][d]
                    if not allocated_new:
                        continue

                    arch_reg = walk.rob_squash_walk_arch_reg[slot_idx][d]
                    new_phys = walk.rob_squash_walk_new_phys_reg[slot_idx][d]

                    if is_phase2:
                        # Phase 2: setEntry(arch, newPhysReg) — replay
                        # survivor's dest mapping (ADR 0005 §3.8 Phase 2).
                        set_req.set_req_valid[i] = True
                        set_req.set_arch_reg[i] = arch_reg
                        set_req.set_phys_reg[i] = new_phys
                    elif is_phase3:
                        # Phase 3: FIP push + scoreboard set (ADR 0005
                        # §3.8 Phase 3, §1.8, §1.5).
                        # FIP push happens for ALL Phase 3 dests (renameable
                        # + misc) — the FreeList reclaims the squashed
                        # instruction's newPhysReg.
                        cmt_fip_req.cmt_fip_write_valid[i] = True
                        cmt_fip_req.cmt_fip_write_phys_reg[i] = new_phys
                        has_fip_write = True
                        if new_phys.flat_index == 180 and os.environ.get(
                            "SB_TRACE_P180"
                        ):
                            print(
                                f"[FIP_PUSH] P180 pushed to FIP entry_seqnum={entry_seqnum} arch_reg={arch_reg} squash_sq={squash_seqnum} ckpt_sq={ckpt_seqnum}",
                                flush=True,
                            )
                        if new_phys.flat_index == 175 and os.environ.get(
                            "DF_TRACE_P175"
                        ):
                            print(
                                f"[FIP_PUSH] P175 pushed to FIP entry_seqnum={entry_seqnum} arch_reg={arch_reg} squash_sq={squash_seqnum} ckpt_sq={ckpt_seqnum}",
                                flush=True,
                            )
                        if os.environ.get(
                            "BGE_DEBUG"
                        ) and new_phys.flat_index in (
                            208,
                            209,
                            206,
                            63,
                            80,
                            240,
                            234,
                            236,
                            214,
                        ):
                            print(
                                f"[FIP_PUSH] P{new_phys.flat_index} pushed to FIP entry_seqnum={entry_seqnum} arch_reg={arch_reg} squash_sq={squash_seqnum} ckpt_sq={ckpt_seqnum}",
                                flush=True,
                            )
                        # Spec §1.1: setRegSquash ONLY for misc (non-renameable)
                        # regs. For renameable regs, sb_unset at reallocation
                        # handles readiness (spec: "setRegSquash is redundant
                        # for them — FreeList handles readiness").
                        #
                        # WORKAROUND REMOVED 2026-07-29: previously called
                        # sb_set for ALL Phase 3 dests as a workaround that
                        # masked a deeper bug. Spec-compliant misc-only filter
                        # causes rv64ui-p-and deadlock — root cause under
                        # investigation (see status.md D2). The spec is
                        # correct in principle; the deadlock indicates a bug
                        # elsewhere (rename map restore, FreeList recycling
                        # timing, or scoreboard same-cycle bypass).
                        if arch_reg.reg_class == REG_CLASS_MISC:
                            sb_set_req.sq_sb_set_valid[i] = True
                            sb_set_req.sq_sb_set_phys_reg[i] = new_phys

            # Call rename_map.set_req (Phase 2: setEntry for survivors)
            s.call_rename_map_set(set_req, tid)

            # Call cmt_fip_write (Phase 3: FIP push for squashed).
            # Capture cmt_fip_full response for walk back-pressure
            # (Spec Section 1.8, ADR 0002). Phase 3 is FIP-limited;
            # Phase 2 is NOT FIP-limited (ADR 0005). Only call when
            # there are valid Phase 3 entries (allocated_new=True).
            if os.environ.get("TRACE_D2R") and has_fip_write:
                _fip_sns = [
                    walk.rob_squash_walk_seqnum[si]
                    for si in range(s._cfg_squash_width)
                    if walk.rob_squash_walk_valid[si]
                ]
                print(
                    f"[REN_FIP] squash_sq={squash_seqnum} "
                    f"phase3_sns={_fip_sns} has_fip={has_fip_write}",
                    flush=True,
                )
            fip_full = False
            if (
                has_fip_write
                and s.cmt_fip_write.rdy.method is not None
                and s.cmt_fip_write.rdy()
            ):
                fip_resp = s.cmt_fip_write(cmt_fip_req)
                if fip_resp is not None:
                    fip_full = fip_resp.cmt_fip_full
            s._next_fip_full[tid] = fip_full

            # Call sb_set (Phase 3: mark squashed dest ready)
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
                s._next_resume_unblocking[tid] = s._state_resume_unblocking[
                    tid
                ]
                s._next_bc_rename_block[tid] = False
                s._next_bc_rename_unblock[tid] = False
                # Default: carry forward the FIP full flag; will be
                # overwritten by _process_squash_walk if a walk is processed.
                s._next_fip_full[tid] = s._state_fip_full[tid]

                # Carry forward state to next-state defaults (R15 fix:
                # all state_ writes go through next_ → @update_ff commit).
                s._next_squash_seqnum[tid] = s._state_squash_seqnum[tid]
                s._next_rob_squashing[tid] = s._state_rob_squashing[tid]
                s._pending_serialize_inst_set_valid[tid] = False
                s._pending_serialize_inst_set_val[tid] = None
                s._pending_serialize_inst_clear[tid] = False

                # ADR 0005 checkpoint next-state defaults (carry forward).
                s._next_ckpt_seqnum[tid] = s._state_ckpt_seqnum[tid]
                s._next_ckpt_next_free_local = s._state_ckpt_next_free_local
                s._next_restore_pending[tid] = s._state_restore_pending[tid]
                s._next_ckpt_save_pending[tid] = s._state_ckpt_save_pending[
                    tid
                ]
                s._next_interval_counter[tid] = s._state_interval_counter[tid]
                # BUGFIX (double-alloc): _next_ckpt_forced_clear is a
                # same-cycle one-shot pulse consumed by @update_ff (it is set
                # True in @update_once when a forced trigger fires, read in the
                # SAME cycle's @update_ff to clear _state_ckpt_forced).  It must
                # be reset every cycle.  Previously it persisted forever after
                # the first trap's forced save; on a SECOND trap the @update_ff
                # would latch _state_ckpt_forced=True and then immediately clear
                # it (the stale flag made the second independent `if` fire),
                # so no forced checkpoint save was ever taken after the 2nd+
                # trap -> checkpoint coverage gap -> CAM miss -> DOUBLE-ALLOC.
                s._next_ckpt_forced_clear[tid] = False
                s._next_replay_walk_done[tid] = s._state_replay_walk_done[tid]
                s._next_free_walk_done[tid] = s._state_free_walk_done[tid]

                # Reset pending queue operations
                s._pending_insts_push[tid] = []
                s._pending_insts_pop_count[tid] = 0
                s._pending_insts_flush_valid[tid] = False
                s._pending_insts_push_front[tid] = None
                s._pending_skid_push[tid] = []
                s._pending_skid_pop_count[tid] = 0
                s._pending_skid_flush_valid[tid] = False
                s._pending_skid_push_front[tid] = None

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
                    # Squash signal (Spec Section 3.8, ADR 0005)
                    if bc.bc_rename_squash[tid]:
                        squash_sq = bc.bc_rename_squash_seqnum[tid]

                        if (
                            s._state_rename_status[tid]
                            == RenameStatus.SerializeStall
                        ):
                            # m3: Save resumeSerialize only if serializeInst
                            # survives the squash — P7: the seqnum test
                            # (`dr_inst_seqnum <= squash_sq`) was REMOVED by
                            # directive; the held instruction's alloc
                            # position is compared against the boundary
                            # position, and a hold without a position is a
                            # hard error.
                            held_inst = s._state_serialize_inst[tid]
                            _survives = False
                            if held_inst is not None:
                                _hp = getattr(
                                    held_inst, "ri_inst_alloc_no", None
                                )
                                if _hp is None:
                                    raise RuntimeError(
                                        "P7: serialize-held instruction has "
                                        "no alloc position (held before ROB "
                                        "insert?) — the seqnum survival "
                                        "test was removed by directive"
                                    )
                                _survives = (
                                    _hp <= bc.bc_rename_squash_pos[tid]
                                )
                            if _survives:
                                s._next_resume_serialize[tid] = True
                            else:
                                # SerializeInst squashed: clear via
                                # next-state
                                s._pending_serialize_inst_clear[tid] = True
                                s._next_bc_rename_unblock[tid] = True
                        if (
                            s._state_rename_status[tid]
                            == RenameStatus.Unblocking
                        ):
                            s._next_resume_unblocking[tid] = True

                        # Set Squashing state
                        s._next_rename_status[tid] = RenameStatus.Squashing
                        # R15 fix: write through next-state pattern.
                        s._next_squash_seqnum[tid] = squash_sq

                        # Clear queues (Spec Section 3.8 step 4)
                        _insts_flush(tid)
                        _skid_flush(tid)

                        # Clear FIP back-pressure flag for the new squash
                        # (Spec Section 3.8, 1.8)
                        s._next_fip_full[tid] = False

                        # ADR 0005 Phase 1: Initiate checkpoint restore.
                        # The restore CAM runs in RenameMap (the single
                        # per-slot (rob_idx, gen) tag store; Rename keeps no
                        # mirror).  The interval-counter safety net and the
                        # per-restore coverage re-arm below guarantee a
                        # match; a miss is a hard protocol error.
                        #
                        # Trap squash (Spec Commit_Block_Spec.md §3.6):
                        # when bc_trap_squash[tid] is True, restore spec_map
                        # from arch_map (precise architectural state) instead
                        # of from a checkpoint.  Trap squashes occur after
                        # instructions have committed; their register mappings
                        # are architectural state and must be preserved.
                        # A checkpoint restore would revert these committed
                        # mappings, causing the trap handler to see stale
                        # register values (e.g., gp/x3 reverted to its
                        # pre-commit value).
                        if bc.bc_trap_squash[tid]:
                            # Use squash_sq as the "ckpt_seqnum" for Phase 2/3
                            # classification.  All instructions with seqnum >
                            # squash_sq are squashed; survivors (seqnum <=
                            # squash_sq) are the committed instructions whose
                            # mappings are now in arch_map.
                            if os.environ.get("BGE_DEBUG"):
                                print(
                                    f"[TRAP_SQUASH] squash_sq={squash_sq} tid={tid}",
                                    flush=True,
                                )
                            s._next_ckpt_seqnum[tid] = squash_sq
                            s._next_restore_pending[tid] = True
                            # Rename holds no checkpoint-tag mirror: the
                            # arch_map_restore below invalidates ALL of this
                            # tid's checkpoints inside RenameMap, the single
                            # tag source.
                            # ADR 0005 / spec Rename_Block_Spec.md §3.9: the
                            # interval-counter safety net guarantees a checkpoint
                            # match within SquashCheckpointInterval (<= ROBSize)
                            # instructions of any squash point.  The trap squash
                            # above invalidates ALL checkpoint metadata, so the
                            # re-execution window (trap handler + resume) has NO
                            # covering checkpoint until the next interval save,
                            # which would otherwise fire SquashCheckpointInterval
                            # instructions later.  A squash inside that window
                            # (observed: trap at seq 327, first post-trap save at
                            # seq 412, squash at seq 410) CAM-misses -> no
                            # rename-map restore -> stale mapping -> wrong-path
                            # livelock (TIMEOUT).  Fix in two parts: (1) arm the
                            # interval counter to its threshold so the NEXT renamed
                            # instruction triggers an immediate checkpoint save,
                            # re-establishing coverage right after the trap instead
                            # of 16 instructions late; (2) force a checkpoint save
                            # on the first post-trap instruction (see below).
                            s._next_interval_counter[tid] = (
                                s._cfg_squash_checkpoint_interval
                            )
                            # BUGFIX (double-alloc): discard any stale
                            # checkpoint-save-pending from a WRONG-PATH save
                            # (e.g. seq=410 saved just before a trap at 369).
                            # The stale _state_ckpt_save_pending would survive
                            # the Squashing cycles (line 1498 is skipped while
                            # status==Squashing) and on the first post-trap
                            # Running cycle reset the armed interval counter
                            # (16) back to 0, defeating the arming above.  The
                            # wrong-path checkpoint is invalidated by
                            # arch_map_restore anyway.
                            s._next_ckpt_save_pending[tid] = False
                            # Match RenameMap's arch-restore re-seed: the
                            # boot slot is 0 and the first post-reseed save
                            # overwrites it (tid 0 re-seed only, same rule as
                            # rename_map_cl's arch_map_restore).
                            if tid == 0:
                                s._next_ckpt_next_free_local = 0
                            # Call arch_map_restore on RenameMap.
                            # Guarded so standalone Rename tests
                            # (unconnected CallerIfcCL) do not crash.
                            if (
                                s.call_rename_map_arch_restore.rdy.method
                                is None
                                or s.call_rename_map_arch_restore.rdy()
                            ):
                                arch_req = s._pre_arch_restore_req
                                arch_req.rmap_arch_restore_tid = tid
                                s.call_rename_map_arch_restore(arch_req)
                            # ADR 0005 fix (part 2): force a checkpoint save on the
                            # FIRST instruction renamed after the trap so coverage
                            # is re-established immediately rather than ~16
                            # instructions late.  Deferred to the next up_rename
                            # cycle (not this one) because the Squashing status
                            # blocks renaming for the rest of this cycle and the
                            # arch_map_restore/invalidation completes at the @update_ff
                            # boundary; the forced save's tag comes from the ROB
                            # insert position/gen (never from a seqnum).
                            s._pending_ckpt_forced[tid] = True
                            # ADR 0005: Notify ROB to update its
                            # ckpt_seqnum/ckpt_slot_index metadata
                            # (spec §1.5).  Use squash_sq as the restored
                            # seqnum (no checkpoint slot for trap squash).
                            if (
                                s.rob_ckpt_restore.rdy.method is not None
                                and s.rob_ckpt_restore.rdy()
                            ):
                                s.rob_ckpt_restore(
                                    # cl_check: allow=R32
                                    ROBCkptRestoreReq(
                                        tid=tid,
                                        seqnum=squash_sq,
                                        # P7: trap restore replays from the
                                        # squash boundary (raw instruction
                                        # slot + prev flag → wrap-proof
                                        # restore_pos in the ROB).
                                        rob_idx=(
                                            bc.bc_rename_squash_instr_rob_idx[
                                                tid
                                            ]
                                        ),
                                        rob_idx_prev=(
                                            bc.bc_rename_squash_boundary_prev[
                                                tid
                                            ]
                                        ),
                                    )
                                )
                        else:
                            # Branch mispredict squash: checkpoint restore.
                            #
                            # P8 (ruling D7) — SHARED LAW, the same one that
                            # governs RenameMap and the ROB:
                            #   * the FUNCTIONAL restore key is the checkpoint
                            #     tag (rob_idx, 2-bit window generation) plus
                            #     counters (alloc pointer, interval counter);
                            #   * `ckpt_seqnum` / `squash_sq` are DIAGNOSTIC
                            #     payload only — no restore, ranking,
                            #     invalidation or coverage decision reads them.
                            #
                            # There is exactly ONE tag store: RenameMap's
                            # per-slot arrays.  The CAM runs in RenameMap's
                            # checkpoint_restore (extended distance
                            #   ext(m) = genDelta(m) * M + (A - tag.rob_idx),
                            #   genDelta(m) = (cur_gen - tag.gen) mod 4,
                            # A = thread alloc pointer, M = per-thread ROB
                            # partition from the ROB bus).  Its result is
                            # authoritative here — Rename keeps no mirror,
                            # so the two structures can never disagree.
                            #
                            # A CAM miss is a construction/protocol error
                            # after the pool cap and the per-restore re-arm:
                            # assert it.  Never fall back to
                            # `ckpt_seqnum=0` + no restore + free (that was
                            # the #80 DOUBLE-ALLOC path: the FIP free walk
                            # released wrong-path regs while spec_map still
                            # mapped them).
                            _p8_A = bc.bc_rob_alloc_ptr[tid]
                            _p8_gen = bc.bc_rob_gen[tid] & 0x3
                            # P6 (2026-11-20 Q1): the restore CAM's boundary
                            # key is the SAME wrap-proof (unoffset instr
                            # slot, prev) pair the ROB walk consumes —
                            # bc_rename_squash_rob_idx (the raw
                            # pre-decremented P8 key) is deleted: its −1
                            # empty-ROB sentinel aliased the slot-0 wrap
                            # (trigger at slot 0 + include_squash_inst),
                            # and the #80 −1→0 clamp then aliased the
                            # boundary onto the killed trigger's own slot
                            # (ma_data DOUBLE-ALLOC).
                            _p8_instr = bc.bc_rename_squash_instr_rob_idx[tid]
                            _p8_prev = bool(
                                bc.bc_rename_squash_boundary_prev[tid]
                            )
                            # The DISTINCT empty-ROB/boot request case: no
                            # live anchor (instr < 0) — "squash everything",
                            # whose only valid restore is the boot snapshot.
                            _p8_boot_squash = _p8_instr < 0
                            ckpt_req = s._pre_ckpt_restore_req
                            ckpt_req.rmap_ckpt_restore_valid = True
                            # The id is a hint only; RenameMap selects.
                            ckpt_req.rmap_ckpt_restore_id = 0
                            ckpt_req.rmap_ckpt_restore_tid = tid
                            ckpt_req.rmap_ckpt_restore_seqnum = squash_sq
                            # Restore CAM key (instr slot + prev) + ROB
                            # window state (A, gen).
                            ckpt_req.rmap_ckpt_restore_rob_idx = _p8_instr
                            ckpt_req.rmap_ckpt_restore_boundary_prev = _p8_prev
                            ckpt_req.rmap_ckpt_restore_boot_squash = (
                                _p8_boot_squash
                            )
                            ckpt_req.rmap_ckpt_restore_alloc_ptr = _p8_A
                            ckpt_req.rmap_ckpt_restore_gen = _p8_gen
                            # ADR 0010 occupancy-aware age law: thread the
                            # live-entry count (rob_size - free, the same
                            # expression CommitCL._p7_boundary_pos gates its
                            # conditional 0->max_e remap on) so RenameMap's
                            # boundary rank applies the remap only when the
                            # ring is full (boundary live).
                            ckpt_req.rmap_ckpt_restore_live_entries = (
                                s._cfg_rob_size - bc.bc_free_rob_entries[tid]
                            )
                            assert (
                                s.call_rename_map_ckpt_restore.rdy.method
                                is not None
                            ), (
                                "P8/#80: RenameMap checkpoint_restore is "
                                "not wired — a squash would free without "
                                "restoring"
                            )
                            # Dropping the request (busy) would leave
                            # _next_restore_pending False while the walk
                            # still frees; make it a hard protocol error.
                            assert s.call_rename_map_ckpt_restore.rdy(), (
                                "P8/#80: checkpoint_restore busy at a "
                                "squash — restore would be dropped and the "
                                "free walk would run without a restore"
                            )
                            ckpt_resp = s.call_rename_map_ckpt_restore(
                                ckpt_req
                            )
                            assert (
                                ckpt_resp is not None
                                and ckpt_resp.rmap_ckpt_restore_found
                            ), (
                                "P8/#80: checkpoint CAM miss at squash is a "
                                "construction/protocol error (tag space must "
                                "cover NumCheckpoints x Interval; every "
                                "restore re-arms coverage): "
                                f"tid={tid} A={_p8_A} gen={_p8_gen} "
                                f"instr={_p8_instr} prev={int(_p8_prev)} "
                                f"boot={int(_p8_boot_squash)} "
                                f"sq={squash_sq} (diagnostic)"
                            )
                            found_slot = ckpt_resp.rmap_ckpt_restore_slot
                            # Diagnostic only: the selected slot's seqnum.
                            s._next_ckpt_seqnum[tid] = (
                                ckpt_resp.rmap_ckpt_restore_seqnum
                            )
                            s._next_restore_pending[tid] = True
                            # Coverage re-arm on EVERY restore (the trap path
                            # above does the same): (1) arm the interval
                            # counter to its threshold and (2) force a save
                            # on the first instruction renamed on the new
                            # path, so a checkpoint at the new target exists
                            # before the interval window closes.  Without
                            # this, a squash inside the post-restore window
                            # CAM-misses (the #80 coverage hole: the restore
                            # invalidated the younger checkpoints, and the
                            # next interval save was still ~16 instructions
                            # away).  Deferred to the next up_rename cycle by
                            # the Squashing status; the tag of the forced
                            # save comes from the ROB insert position/gen,
                            # never from a seqnum.
                            s._next_interval_counter[tid] = (
                                s._cfg_squash_checkpoint_interval
                            )
                            # Discard a stale WRONG-PATH save-pending so it
                            # cannot reset the armed counter on the first
                            # post-restore Running cycle (same reason as the
                            # trap path).
                            s._next_ckpt_save_pending[tid] = False
                            s._pending_ckpt_forced[tid] = True
                            if os.environ.get("BGE_DEBUG"):
                                print(
                                    f"[P8_RESTORE] sq={squash_sq} "
                                    f"A={_p8_A} gen={_p8_gen} "
                                    f"instr={_p8_instr} prev={int(_p8_prev)} "
                                    f"slot={found_slot} "
                                    f"(single-source CAM, tag only)",
                                    flush=True,
                                )
                            # ADR 0005: Notify ROB to update its
                            # ckpt_seqnum/ckpt_slot_index metadata
                            # (spec §1.5).  Guarded so standalone Rename
                            # tests (unconnected CallerIfcCL) do not crash.
                            if (
                                s.rob_ckpt_restore.rdy.method is not None
                                and s.rob_ckpt_restore.rdy()
                            ):
                                s.rob_ckpt_restore(
                                    # cl_check: allow=R32
                                    ROBCkptRestoreReq(
                                        tid=tid,
                                        # Diagnostic payload; the ROB's
                                        # functional restore bound is the
                                        # selected checkpoint's alloc
                                        # position (P7).
                                        seqnum=(
                                            ckpt_resp.rmap_ckpt_restore_seqnum
                                        ),
                                        # P7: restore point = the SELECTED
                                        # checkpoint's trigger — the ROB
                                        # reads the alloc position it
                                        # stored at save time.
                                        restore_ckpt_id=found_slot,
                                    )
                                )

                        # Reset walk-done flags for new squash (ADR 0005).
                        s._next_replay_walk_done[tid] = False
                        s._next_free_walk_done[tid] = False

                        s._next_wrote_to_time_buffer = True

                    # IEW block/unblock (Spec Section 1.9)
                    if bc.bc_iew_block[tid]:
                        s._next_stalls_iew[tid] = True
                    if bc.bc_iew_unblock[tid]:
                        s._next_stalls_iew[tid] = False

                    # R15 fix: Cache ROB squashing flag via next-state.
                    s._next_rob_squashing[tid] = bc.bc_rename_rob_squashing[
                        tid
                    ]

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
            decode_req = (
                s._pending_decode_req if s._pending_decode_valid else None
            )
            s._pending_decode_req = None
            s._pending_decode_valid = False

            if decode_req is not None:
                if os.environ.get("TRACE_D2R"):
                    # R_FV04: list comprehensions replaced by fixed-size
                    # pre-allocation + element writes (P3 advice). Loop bound
                    # is the constant dispatch width; _si >= dr_size makes
                    # trailing iterations no-ops (dr_size <= decode width).
                    _dr_sns = [0] * s._cfg_rename_width
                    _dr_n = 0
                    for _si in range(s._cfg_rename_width):
                        if _si >= decode_req.dr_size:
                            break
                        if _si >= len(decode_req.dr_insts):
                            break
                        _di = decode_req.dr_insts[_si]
                        if _di is not None:
                            _dr_sns[_dr_n] = getattr(
                                _di, "dr_inst_seqnum", -1
                            )
                            _dr_n += 1
                    if bc is not None:
                        _bc_sq = [False] * s._cfg_max_threads
                        for _t in range(s._cfg_max_threads):
                            _bc_sq[_t] = bool(bc.bc_rename_squash[_t])
                    else:
                        _bc_sq = "nobc"
                    _st = [0] * s._cfg_max_threads
                    for _t in range(s._cfg_max_threads):
                        _st[_t] = int(s._state_rename_status[_t])
                    print(
                        f"[REN_DECREQ] sns={_dr_sns[:_dr_n]} "
                        f"bc_squash={_bc_sq} "
                        f"status={_st}",
                        flush=True,
                    )
                for i in range(s._cfg_rename_width):
                    if i >= decode_req.dr_size:
                        break
                    if decode_req.dr_valid[i]:
                        inst = decode_req.dr_insts[i]
                        tid = inst.dr_inst_tid
                        if tid < s._cfg_max_threads:
                            # RACE-FIX: If a squash is happening THIS cycle
                            # (bc_rename_squash[tid] is True), the decode_req
                            # contains wrong-path instructions that were in
                            # decode's DR/pipeline when the squash hit. They
                            # have seqnum > SQ and must be DISCARDED, not
                            # pushed to skid/insts. Otherwise they survive the
                            # flush (buffered flush + immediate push in same
                            # cycle) and get renamed post-squash, causing
                            # non-monotonic seqnums in the ROB.
                            if bc is not None and bc.bc_rename_squash[tid]:
                                continue
                            # Capture to skid if Blocked, Unblocking, or
                            # SerializeStall (Spec Section 3.10, Q11 fix)
                            if s._state_rename_status[tid] in (
                                RenameStatus.Blocked,
                                RenameStatus.Unblocking,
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

                # --- Squashing (Spec Section 3.8, ADR 0005) ---
                if status == RenameStatus.Squashing:
                    # ADR 0005 Phase 1: Wait for checkpoint restore to
                    # complete before processing walk beats.
                    # _state_restore_pending was committed by @update_ff
                    # this cycle, which means RenameMap's @update_ff also
                    # processed the restore (same @update_ff phase).  So
                    # _state_restore_pending being True means restore is
                    # done.  This replaces the is_restore_done() 1-cycle
                    # pulse from RenameMap (avoids R26 direct call).
                    if s._state_restore_pending[tid]:
                        s._next_restore_pending[tid] = False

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
                            # ADR 0005: Track Phase 2 and Phase 3 done flags
                            # separately. Both must be True to exit Squashing.
                            if walk.rob_replay_walk_done:
                                s._next_replay_walk_done[tid] = True
                            if walk.rob_free_walk_done:
                                s._next_free_walk_done[tid] = True
                        else:
                            # Squash walk aborted: clear speculative rename-map
                            # write buffer (Spec Section 3.8)
                            s.call_rename_map_clear_bypass()
                            # P5 latent fix (2026-11-19): an abort response
                            # forces the walk-done latches False — closes the
                            # stale-latch window where an old-walk response
                            # lands the same cycle as a superseding squash and
                            # its done flags would survive the Phase-2 reset
                            # (Rename would exit Squashing while the NEW walk
                            # has not produced a single beat).  The empty-ROB
                            # abort (done=True rides the abort) self-heals on
                            # the bridge's next continue request.
                            s._next_replay_walk_done[tid] = False
                            s._next_free_walk_done[tid] = False
                            # NOTE: freeingInProgress entries accumulated for
                            # this thread are cleared externally by Commit
                            # (Commit spec Section 3.10); Rename does not
                            # clear them.

                        if (
                            s._next_replay_walk_done[tid]
                            and s._next_free_walk_done[tid]
                        ):
                            # Both walks complete — transition based on
                            # resume flags (Spec Section 3.8, 6.3).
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
                                s._next_rename_status[tid] = (
                                    RenameStatus.Running
                                )
                        # If not both done, stay in Squashing
                    continue

                # --- SerializeStall (Spec Section 3.6) ---
                if status == RenameStatus.SerializeStall:
                    if rob_empty[tid]:
                        # m4: Always transition to Unblocking (Spec §6.3).
                        # m11: Re-queue serializeInst at front of skid if
                        # skid is non-empty, else insts.push_front
                        # (Spec §3.6 step 5, §6.3).
                        if s._state_serialize_inst[tid] is not None:
                            if _skid_count(tid) > 0:
                                _skid_push_front(
                                    tid, s._state_serialize_inst[tid]
                                )
                            else:
                                _insts_push_front(
                                    tid, s._state_serialize_inst[tid]
                                )
                            # R15 fix: clear via next-state pattern.
                            s._pending_serialize_inst_clear[tid] = True
                        s._next_rename_status[tid] = RenameStatus.Unblocking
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
                    # SEQNUM-FIX: Drain insts FIRST (older seqnums) to
                    # preserve monotonic seqnum order in the ROB.
                    # Skid contains newer instructions (arrived while
                    # Blocked/Unblocking); insts contains older instructions
                    # that were waiting when the block happened. Processing
                    # skid first would insert newer seqnums into earlier ROB
                    # physical slots, breaking the squash walk's monotonicity
                    # assumption (walk stops at seqnum <= SQ).
                    if _insts_count(tid) > 0:
                        source = "insts"
                    elif _skid_count(tid) == 0:
                        # Both drained → transition to Running
                        s._next_bc_rename_unblock[tid] = True
                        s._next_rename_status[tid] = RenameStatus.Running
                        continue
                    else:
                        # Skid has newer instructions, drain after insts
                        source = "skid"
                elif status == RenameStatus.Running:
                    source = "insts"
                elif status == RenameStatus.Idle:
                    source = "insts"
                else:
                    continue

                # --- Rename loop (Spec Section 3.2) ---

                if (
                    os.environ.get("TRACE_D2R")
                    and tid == 0
                    and status
                    in (
                        RenameStatus.Unblocking,
                        RenameStatus.Running,
                        RenameStatus.Idle,
                    )
                ):
                    # R24/R_FV02: fixed-size pre-allocation + indexed writes
                    # + count flag (P3 advice). Bound is the constant 12 (the
                    # original min() cap); _live guards trailing iterations.
                    _inst_sns = [0] * 12
                    _inst_n = 0
                    _live = _insts_count(tid)
                    if _live > 12:
                        _live = 12
                    for _qi in range(12):
                        if _qi >= _live:
                            break
                        _ii = _queue_peek("insts", tid, _qi)
                        if _ii is not None:
                            _inst_sns[_inst_n] = getattr(
                                _ii, "dr_inst_seqnum", -1
                            )
                            _inst_n += 1
                    print(
                        f"[REN_LOOP] status={int(status)} source={source} "
                        f"insts={_insts_count(tid)} skid={_skid_count(tid)} "
                        f"insts_sns={_inst_sns[:_inst_n]} "
                        f"free_rob={free_rob[tid]} free_iq={free_iq[tid]}",
                        flush=True,
                    )

                # M0: dispatch rdy pre-check. If dispatch (rename_to_iew)
                # cannot accept the batch, skip the entire rename logic —
                # do NOT call rob_insert, do NOT pop from queue. Otherwise
                # rob_insert succeeds, instructions are popped (irreversible),
                # but the rename_to_iew request is discarded at Phase 5 when
                # rdy() is False, leaving ROB entries with no matching IQ
                # entries (ROB/IQ divergence). This mirrors the M1 pattern.
                if (
                    s.rename_to_iew.rdy.method is not None
                    and not s.rename_to_iew.rdy()
                ):
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    if (
                        os.environ.get("BGE_DEBUG")
                        and status == RenameStatus.Unblocking
                        and tid == 0
                    ):
                        print(
                            f"[REN_UB_STALL] M0 rename_to_iew not rdy",
                            flush=True,
                        )
                    continue

                # M1: rmap_bypass_stall pre-loop check (Spec §3.2, §1.3).
                # When the RenameMap bypass write buffer cannot accept new
                # writes (rdy() returns False), hold the current bundle for
                # one cycle. Detected via rename_bundle.rdy() returning
                # False (rdy checks _pending_bypass_apply is None).
                if (
                    s.call_rename_map_bundle.rdy.method is not None
                    and not s.call_rename_map_bundle.rdy()
                ):
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    if (
                        os.environ.get("BGE_DEBUG")
                        and status == RenameStatus.Unblocking
                        and tid == 0
                    ):
                        print(
                            f"[REN_UB_STALL] M1 rename_map_bundle not rdy",
                            flush=True,
                        )
                    continue

                # ADR 0005: Checkpoint save pending stall (Spec §3.9).
                # _state_ckpt_save_pending was committed by @update_ff
                # this cycle, which means RenameMap's @update_ff also
                # processed the save (same @update_ff phase).  So the
                # pending flag being True means save is done.  This
                # replaces the is_save_done() 1-cycle pulse (avoids R26).
                if s._state_ckpt_save_pending[tid]:
                    s._next_ckpt_save_pending[tid] = False
                    # Reset interval counter after successful save.
                    s._next_interval_counter[tid] = 0

                queue_count = _queue_count(source, tid)
                if queue_count == 0:
                    if status == RenameStatus.Running:
                        s._next_rename_status[tid] = RenameStatus.Idle
                    if (
                        os.environ.get("BGE_DEBUG")
                        and status == RenameStatus.Unblocking
                        and tid == 0
                    ):
                        print(
                            f"[REN_UB_STALL] queue_count=0 source={source} insts={_insts_count(tid)} skid={_skid_count(tid)}",
                            flush=True,
                        )
                    continue

                # ROB / IQ capacity check (Spec Section 3.2)
                min_free = min(free_rob[tid], free_iq[tid])

                if min_free <= 0:
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    if (
                        os.environ.get("BGE_DEBUG")
                        and status == RenameStatus.Unblocking
                        and tid == 0
                    ):
                        print(
                            f"[REN_UB_STALL] min_free<=0 free_rob={free_rob[tid]} free_iq={free_iq[tid]} source={source}",
                            flush=True,
                        )
                    continue

                # Collect instructions to rename (Spec Section 3.2)
                max_insts = min(
                    min_free,
                    queue_count,
                    s._cfg_rename_width - to_iew_index,
                )
                collected = []
                ckpt_trigger_offset = -1  # ADR 0005: checkpoint trigger
                ckpt_trigger_seqnum = 0
                ckpt_save_pending_stall = False  # ADR 0005 §3.9
                for offset in range(s._cfg_max_width):
                    if offset >= max_insts:
                        break
                    inst = _queue_peek(source, tid, offset)
                    if inst is None:
                        break
                    ri_inst = _convert_to_rename_inst(inst)

                    # Per-instruction LQ/SQ check (Spec Section 3.2)
                    if (
                        os.environ.get("TRACE_D2R")
                        and tid == 0
                        and (
                            (ri_inst.ri_inst_is_load and free_lq[tid] <= 0)
                            or (ri_inst.ri_inst_is_store and free_sq[tid] <= 0)
                        )
                    ):
                        print(
                            f"[REN_LSQ_BREAK] sn={ri_inst.ri_inst_seqnum} "
                            f"load={ri_inst.ri_inst_is_load} store={ri_inst.ri_inst_is_store} "
                            f"free_lq={free_lq[tid]} free_sq={free_sq[tid]} "
                            f"status={int(status)} source={source}",
                            flush=True,
                        )
                    if ri_inst.ri_inst_is_load and free_lq[tid] <= 0:
                        break
                    if ri_inst.ri_inst_is_store and free_sq[tid] <= 0:
                        break

                    # ADR 0005: Checkpoint save trigger detection (Spec §3.9).
                    # Check BEFORE collecting this instruction (pre-rename
                    # capture: state saved BEFORE trigger's dest regs renamed).
                    # 4 triggers: conditional branch (skip if high confidence),
                    # indirect branch (always), interval counter (always),
                    # serialization point (always).
                    op_class = ri_inst.ri_inst_op_class
                    is_cond_branch = op_class in _COND_BRANCH_OPS
                    is_indirect_branch = op_class in _INDIRECT_BRANCH_OPS
                    is_serialization = (
                        ri_inst.ri_inst_serialize_before
                        or ri_inst.ri_inst_serialize_after
                    )
                    interval_reached = (
                        s._state_interval_counter[tid] + offset
                        >= s._cfg_squash_checkpoint_interval
                    )
                    skip_cond_branch = (
                        is_cond_branch
                        and ri_inst.ri_inst_branch_confidence_high
                    )
                    needs_ckpt = (
                        (is_cond_branch and not skip_cond_branch)
                        or is_indirect_branch
                        or interval_reached
                        or is_serialization
                        or s._state_ckpt_forced[tid]
                    )
                    if needs_ckpt and ckpt_trigger_offset < 0:
                        if s._state_ckpt_save_pending[tid]:
                            # ADR 0005 §3.9: A checkpoint save is still in
                            # progress from a previous cycle. We cannot
                            # trigger a new checkpoint this cycle. Per spec,
                            # this is a within-Running stall (status stays
                            # Running, blockThisCycle asserted). Hold the
                            # trigger instruction — it will be renamed next
                            # cycle when ckpt_save_pending clears, getting its
                            # own checkpoint. Without this stall, the trigger
                            # would be renamed WITHOUT a checkpoint; on
                            # mispredict, the CAM lookup would find a stale
                            # checkpoint with wrong reg mappings.
                            ckpt_save_pending_stall = True
                            if os.environ.get("TRACE_D2R") and tid == 0:
                                print(
                                    f"[REN_CKPT_STALL] sn={ri_inst.ri_inst_seqnum} "
                                    f"ckpt_save_pending={s._state_ckpt_save_pending[tid]} "
                                    f"needs_ckpt={needs_ckpt} op={op_class}",
                                    flush=True,
                                )
                            break
                        # Only trigger once per cycle. Collect the trigger
                        # instruction in the SAME cycle as the checkpoint_save
                        # so the checkpoint captures the spec_map AFTER the
                        # trigger's dest regs are renamed. @update_ff applies
                        # bypass (step 3) BEFORE checkpoint_save (step 6), so
                        # the checkpoint will have the updated mapping.
                        ckpt_trigger_offset = offset
                        ckpt_trigger_seqnum = inst.dr_inst_seqnum
                        # ADR 0005 fix: consume the forced-checkpoint flag now
                        # that a save trigger has been selected (this fires
                        # exactly once after a trap squash).
                        if s._state_ckpt_forced[tid]:
                            s._next_ckpt_forced_clear[tid] = True
                        # Fall through: collect the trigger instruction
                        # for rename in the same cycle as checkpoint_save.

                    # SerializeBefore handling (Spec Section 3.6)
                    if (
                        ri_inst.ri_inst_serialize_before
                        and not ri_inst.ri_inst_serialize_handled
                    ):
                        if not ri_inst.ri_inst_serialize_before_temporary:
                            ri_inst.ri_inst_serialize_handled = True
                        # Hold instruction and stall.
                        # R15 fix: set via next-state pattern.
                        s._pending_serialize_inst_set_valid[tid] = True
                        s._pending_serialize_inst_set_val[tid] = inst
                        s._next_rename_status[tid] = (
                            RenameStatus.SerializeStall
                        )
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

                    # C5 (Spec §4.8 Pre-rename capture): once a checkpoint
                    # trigger is detected and collected, STOP collecting
                    # younger instructions.  The checkpoint must capture
                    # spec_map state up to (and including) the trigger -- NOT
                    # younger instructions that would be renamed in the same
                    # bundle and pollute the saved snapshot.  Without this
                    # break, a younger instruction (e.g. li tp,0 from the next
                    # test case, speculatively fetched past a branch) can
                    # rename tp in the same @update_ff beat, and the checkpoint
                    # saves the WRONG mapping.
                    if ckpt_trigger_offset == offset:
                        break

                if len(collected) == 0:
                    # Could not collect any (LQ/SQ full or serialize stall)
                    if s._next_rename_status[tid] not in (
                        RenameStatus.SerializeStall,
                    ):
                        s._next_bc_rename_block[tid] = True
                        # ADR 0005: Don't transition to Blocked if a
                        # checkpoint save was just initiated — the
                        # ckpt_save_pending check in the rename loop
                        # will handle the stall (Spec §3.9). Going to
                        # Blocked would bypass that check (Blocked →
                        # Unblocking → Running) and miss the is_save_done
                        # 1-cycle pulse.
                        # Also don't transition to Blocked for a
                        # ckpt_save_pending stall (Spec §3.9: within-Running
                        # stall). The stall clears next cycle when
                        # ckpt_save_pending is committed False, and the
                        # trigger instruction gets its own checkpoint.
                        if (
                            status in (RenameStatus.Running, RenameStatus.Idle)
                            and ckpt_trigger_offset < 0
                            and not ckpt_save_pending_stall
                        ):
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
                    if os.environ.get("TRACE_D2R") and tid == 0:
                        # R24/R_FV02: pre-allocated fixed-size array + index
                        # writes + count (P3 advice). The collected batch is
                        # bounded by the constant rename width; _bv_i guard
                        # keeps trailing iterations no-ops.
                        _bad_sns = [0] * s._cfg_rename_width
                        _bad_n = 0
                        for _bv_i in range(s._cfg_rename_width):
                            if _bv_i >= num_renamed:
                                break
                            _bv_ri = collected[_bv_i][1]
                            _bad_sns[_bad_n] = _bv_ri.ri_inst_seqnum
                            _bad_n += 1
                        print(
                            f"[REN_FREELIST_EMPTY] sns={_bad_sns[:_bad_n]} "
                            f"free_rob={free_rob[tid]} free_iq={free_iq[tid]}",
                            flush=True,
                        )
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    continue

                # --------------------------------------------------
                # Build sb_unset request and call (Spec Section 3.4)
                # MUST be called BEFORE sb_query so the query sees the
                # pending_unset bypass for dests allocated in this same
                # Rename beat (intra-beat WAW → RAW dependency: LUI writes
                # x5, SD reads x5 in the same beat). Without this ordering,
                # the query returns ready=True for the freshly-allocated
                # phys reg (initial state=1) and SD issues prematurely,
                # reading stale PRF data.
                # --------------------------------------------------
                sb_unset_req = s._pre_sb_unset_req
                for slot in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    sb_unset_req.sb_unset_valid[slot] = False
                    sb_unset_req.sb_unset_phys_reg[slot] = (
                        s._make_phys_reg_id()
                    )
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
                # Build sb_query request and call (Spec Section 3.3)
                # --------------------------------------------------
                sb_query_req = s._pre_sb_query_req
                for slot in range(s._cfg_max_width * s._cfg_max_src_regs):
                    sb_query_req.sb_query_valid[slot] = False
                    sb_query_req.sb_query_phys_reg[slot] = (
                        s._make_phys_reg_id()
                    )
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
                        if (
                            slot < P.MaxWidth * s._cfg_max_src_regs
                            and lookup_resp.lookup_resp_valid[slot]
                        ):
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
                # --------------------------------------------------
                # Pre-check: rename_to_iew rdy (must succeed before
                # we commit to ROB insert).  If dispatch is not ready,
                # block and retry next cycle.  This prevents ROB/IQ
                # divergence where ROB has the entry but IQ doesn't.
                # --------------------------------------------------
                _iew_rdy = (
                    s.rename_to_iew.rdy.method is None or s.rename_to_iew.rdy()
                )
                if not _iew_rdy:
                    # Dispatch failed after rename succeeded: undo the
                    # rename map changes (clear bypass so spec_map is
                    # NOT updated) and undo the FreeList allocation
                    # (clear_alloc so head/count are NOT advanced).
                    # This prevents both spec_map corruption (stale
                    # mappings from a failed dispatch) and phys reg
                    # leak (regs allocated but never mapped or tracked
                    # by ROB).  The instruction stays in the queue and
                    # will be re-renamed next cycle.
                    if (
                        s.call_rename_map_clear_bypass.rdy.method is None
                        or s.call_rename_map_clear_bypass.rdy()
                    ):
                        s.call_rename_map_clear_bypass()
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    continue

                # --------------------------------------------------
                # Build rob_insert request and call (Spec Section 3.7)
                # ADR 0005: populate rob_insert_allocated_new (Spec §1.6).
                # --------------------------------------------------
                rob_insert_req = s._pre_rob_insert_req
                for j in range(s._cfg_max_width):
                    rob_insert_req.rob_insert_req_valid[j] = False
                    rob_insert_req.rob_insert_inst[j] = None
                    rob_insert_req.rob_insert_set_can_commit[j] = False
                    rob_insert_req.rob_insert_set_executed[j] = False
                    for d_idx in range(s._cfg_max_dest_regs):
                        rob_insert_req.rob_insert_allocated_new[j][
                            d_idx
                        ] = False
                rob_insert_req.rob_insert_thread = tid

                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_renamed:
                        break
                    _, ri_inst = collected[inst_idx]
                    rob_insert_req.rob_insert_req_valid[inst_idx] = True
                    rob_insert_req.rob_insert_inst[inst_idx] = (
                        ri_inst.to_dict()
                    )
                    rob_insert_req.rob_insert_set_can_commit[inst_idx] = (
                        ri_inst.ri_inst_is_nop
                        # Revision 6c (2026-08-29, IN-SPEC, USER-approved):
                        # an SC's ROB completion (can_commit) is set ONLY by
                        # its SQ writeback ack (the round-6 invariant) — NOT
                        # at dispatch.  Removing is_store_conditional here lets
                        # the SC reach the ROB head as an un-executed
                        # status==0 head and enter the canonical non-spec
                        # release path (release → SQ write → ack → can_commit).
                        # The SC's FU-result path (6a-2: is_sc and
                        # dest_count==0) skips can_commit; the ack path (6a-1)
                        # sets it.  (is_store_conditional still drives
                        # serialize_after at line ~1773 — untouched.)
                        or ri_inst.ri_inst_is_barrier
                        or ri_inst.ri_inst_is_non_speculative
                    )
                    rob_insert_req.rob_insert_set_executed[inst_idx] = (
                        ri_inst.ri_inst_is_nop
                    )
                    # ADR 0005: allocated_new[d] = (new_phys != prev_phys).
                    # Gates Phase 2 setEntry and Phase 3 FIP/scoreboard.
                    dst_base = inst_idx * s._cfg_max_dest_regs
                    for d_idx in range(s._cfg_max_dest_regs):
                        if d_idx >= ri_inst.ri_inst_num_dests:
                            break
                        slot = dst_base + d_idx
                        if slot < P.MaxWidth * s._cfg_max_dest_regs:
                            new_phys = rename_resp.rename_new_phys_reg[slot]
                            prev_phys = rename_resp.rename_prev_phys_reg[slot]
                            rob_insert_req.rob_insert_allocated_new[inst_idx][
                                d_idx
                            ] = (new_phys.flat_index != prev_phys.flat_index)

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
                    # No inserts accepted - block. Undo rename map changes
                    # and FreeList allocation (same as dispatch check failure
                    # above) to prevent phys reg leak.
                    if (
                        s.call_rename_map_clear_bypass.rdy.method is None
                        or s.call_rename_map_clear_bypass.rdy()
                    ):
                        s.call_rename_map_clear_bypass()
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked
                    continue

                # Build rename_to_iew request (Spec Section 1.2)
                for inst_idx in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if inst_idx >= num_accepted:
                        break
                    _dr_inst, ri_inst = collected[inst_idx]
                    # ADR 0034 §4: thread the ROB-assigned SRE ID through
                    # the per-instruction rename bundle so Dispatch can tag
                    # the IQDispatchReq. The ROB populates resp.sre_id[i]
                    # at insert time (DISPATCHING SRE allocation).
                    ri_inst.ri_inst_sre_id = rob_insert_resp.sre_id[inst_idx]
                    # P1 (plan-set 2026-09-05): thread the ROB-assigned slot
                    # index through the rename bundle so Dispatch stamps it on
                    # the inst and every downstream completion/recovery message
                    # can carry rob_idx as the ROB identity key.
                    ri_inst.ri_inst_rob_idx = rob_insert_resp.rob_idx[inst_idx]
                    # P7: alloc position alongside the slot index.
                    ri_inst.ri_inst_alloc_no = (
                        rob_insert_resp.rob_alloc_no[inst_idx]
                    )
                    # P7: stamp the DR twin as well — the serialize-hold
                    # path stores the QUEUE object (not the RI copy), and
                    # its squash-survival test reads the position later.
                    _dr_inst.ri_inst_alloc_no = (
                        rob_insert_resp.rob_alloc_no[inst_idx]
                    )
                    s._pre_rename_to_iew_req.ri_valid[
                        to_iew_index + inst_idx
                    ] = True
                    s._pre_rename_to_iew_req.ri_insts[
                        to_iew_index + inst_idx
                    ] = ri_inst.to_dict()
                to_iew_index += num_accepted
                s._pre_rename_to_iew_req.ri_size = to_iew_index

                # Dispatch rename_to_iew immediately.  The pre-check above
                # guarantees rdy() is True, so this always succeeds.
                if s.rename_to_iew.rdy.method is not None:
                    s.rename_to_iew(s._pre_rename_to_iew_req)

                # --------------------------------------------------
                # ADR 0005 / Fix C: Initiate checkpoint save ONLY after
                # BOTH ROB insert AND rename_to_iew dispatch succeed.
                # Previously this call was placed right after rename_bundle
                # succeeded but BEFORE the ROB insert and dispatch checks.
                # When ROB insert failed (num_accepted == 0) or dispatch
                # was not ready, clear_bypass() was called but the pending
                # checkpoint_save was NOT cancelled, creating an orphaned
                # checkpoint.  Moving it here guarantees the save fires
                # only for a successfully dispatched + ROB-inserted trigger.
                # Guard ckpt_trigger_offset < num_accepted ensures the
                # trigger was actually accepted by the ROB.
                # --------------------------------------------------
                if (
                    ckpt_trigger_offset >= 0
                    and ckpt_trigger_offset < num_accepted
                    and not s._state_ckpt_save_pending[tid]
                ):
                    save_slot = s._state_ckpt_next_free_local
                    # P8 (plan-set 2026-09-25, ruling D7): the checkpoint
                    # tag is (rob_idx, gen-at-save).  rob_idx comes from
                    # the ROB insert response consumed above (same
                    # @update_once); gen-at-save is the ROB's current
                    # window generation (exported on the bc bus, read
                    # combinationally this cycle) plus one if the trigger
                    # slot LIES BEHIND the pre-insert alloc pointer, i.e.
                    # this bundle's inserts wrapped the pointer before
                    # reaching the trigger slot (occurrence pass = the
                    # post-wrap generation).  With an unconnected ROB
                    # (standalone tests, rob_idx fallback 0) no wrap can
                    # be named, so the carry is skipped.
                    _p8_trig_rob = rob_insert_resp.rob_idx[
                        ckpt_trigger_offset
                    ]
                    # P7: the trigger's alloc position (insert resp) — the
                    # ROB stores it as the checkpoint's Phase-2 walk bound.
                    _p8_trig_alloc_no = rob_insert_resp.rob_alloc_no[
                        ckpt_trigger_offset
                    ]
                    _p8_rob_connected = s.rob_insert.rdy.method is not None
                    if bc is not None:
                        _p8_cur_gen = bc.bc_rob_gen[tid] & 0x3
                        _p8_cur_alloc = bc.bc_rob_alloc_ptr[tid]
                    else:
                        _p8_cur_gen = 0
                        _p8_cur_alloc = 0
                    _p8_gen_save = _p8_cur_gen
                    if _p8_rob_connected and _p8_trig_rob < _p8_cur_alloc:
                        _p8_gen_save = (_p8_cur_gen + 1) & 0x3
                    if (
                        s.call_rename_map_ckpt_save.rdy.method is None
                        or s.call_rename_map_ckpt_save.rdy()
                    ):
                        ckpt_save_req = s._pre_ckpt_save_req
                        ckpt_save_req.rmap_ckpt_save_valid = True
                        ckpt_save_req.rmap_ckpt_id = save_slot
                        ckpt_save_req.rmap_ckpt_tid = tid
                        ckpt_save_req.rmap_ckpt_seqnum = ckpt_trigger_seqnum
                        ckpt_save_req.rmap_ckpt_rob_idx = _p8_trig_rob
                        ckpt_save_req.rmap_ckpt_gen = _p8_gen_save
                        s.call_rename_map_ckpt_save(ckpt_save_req)
                        s._next_ckpt_save_pending[tid] = True
                        # Advance the circular save-slot pointer in step with
                        # the save RenameMap accepted (its own next_free
                        # advances on application; both start at 0 and reset
                        # together on the trap re-seed).
                        s._next_ckpt_next_free_local = (
                            save_slot + 1
                        ) % s._cfg_num_checkpoints
                        if os.environ.get("BGE_DEBUG"):
                            print(
                                f"[CKPT_SAVE] slot={save_slot} seqnum={ckpt_trigger_seqnum} "
                                f"rob_idx={_p8_trig_rob} gen={_p8_gen_save} "
                                f"trigger_offset={ckpt_trigger_offset} "
                                f"ic={s._state_interval_counter[tid]} "
                                f"forced={s._state_ckpt_forced[tid]}",
                                flush=True,
                            )
                        # The tag is stored only by RenameMap (single
                        # source); Rename keeps no mirror.
                        # ADR 0005: Notify ROB to update its
                        # ckpt_seqnum/ckpt_slot_index metadata
                        # (spec §1.5).  Guarded so standalone Rename
                        # tests (unconnected CallerIfcCL) do not crash.
                        if (
                            s.rob_ckpt_save.rdy.method is not None
                            and s.rob_ckpt_save.rdy()
                        ):
                            s.rob_ckpt_save(
                                # cl_check: allow=R32
                                ROBCkptSaveReq(
                                    tid=tid,
                                    seqnum=ckpt_trigger_seqnum,
                                    # P8 (ruling D7): the trigger's ROB slot
                                    # becomes ckpt_slot_index.
                                    rob_idx=_p8_trig_rob,
                                    # P7: the trigger's alloc position +
                                    # the slot it was saved into (restore
                                    # reads the stored position back).
                                    alloc_no=_p8_trig_alloc_no,
                                    ckpt_id=save_slot,
                                )
                            )

                # Pop accepted instructions from queue (safe now: both
                # ROB insert and rename_to_iew dispatch succeeded).
                for _ in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if _ >= num_accepted:
                        break
                    _queue_pop(source, tid)

                s._next_wrote_to_time_buffer = True

                # ADR 0005: Increment interval counter by num_accepted
                # (Spec §3.9 trigger 3). Reset to 0 when a checkpoint
                # save completes (handled in save-pending check above).
                s._next_interval_counter[tid] = (
                    s._state_interval_counter[tid] + num_accepted
                )

                # If not all accepted, block
                if num_accepted < num_renamed:
                    s._next_bc_rename_block[tid] = True
                    if status in (RenameStatus.Running, RenameStatus.Idle):
                        s._next_rename_status[tid] = RenameStatus.Blocked

            # Advance round-robin pointer
            if s._cfg_max_threads > 1:
                s._next_rr_ptr = (s._state_rr_ptr + 1) % s._cfg_max_threads

            # --------------------------------------------------------------
            # Phase 5: (REMOVED — rename_to_iew dispatch moved inline
            # into Phase 4, immediately after building the request and
            # BEFORE popping from the queue.  This prevents ROB/IQ
            # divergence when dispatch fails.)
            # --------------------------------------------------------------

            # Phys reg invariant (FIP-gated) — evaluated HERE in the
            # comb phase, where spec_map and FreeList are the same
            # committed vintage by construction (both change only at
            # the ff boundary).  Renamed from up_rename_map's flip-time
            # check: see rename_map.check_phys_reg_invariant.
            s.rename_map.check_phys_reg_invariant()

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

                # ADR 0005: Reset checkpoint state (Spec §6.4, §3.9)
                s._state_ckpt_seqnum = [0] * s._cfg_max_threads
                s._state_restore_pending = [False] * s._cfg_max_threads
                s._state_ckpt_save_pending = [False] * s._cfg_max_threads
                # ADR 0005 fix: latched from _pending_ckpt_forced; when True the
                # next renamed instruction forces a checkpoint save
                # (trap-squash recovery).
                s._state_ckpt_forced = [False] * s._cfg_max_threads
                # ADR 0005 fix (R17): reset the pending/next forced-checkpoint
                # flags alongside _state_ckpt_forced. _pending_ckpt_forced is
                # set in up_backward_ctrl, latched to _state here, then cleared;
                # _next_ckpt_forced_clear is consumed as the one-shot clear.
                s._pending_ckpt_forced = [False] * s._cfg_max_threads
                s._next_ckpt_forced_clear = [False] * s._cfg_max_threads
                s._state_interval_counter = [0] * s._cfg_max_threads
                s._state_replay_walk_done = [False] * s._cfg_max_threads
                s._state_free_walk_done = [False] * s._cfg_max_threads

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
                s._pending_skid_push_front = [None] * s._cfg_max_threads

                # Reset next-state
                s._next_rename_status = [0] * s._cfg_max_threads
                s._next_stalls_iew = [False] * s._cfg_max_threads
                s._next_resume_serialize = [False] * s._cfg_max_threads
                s._next_resume_unblocking = [False] * s._cfg_max_threads
                s._next_bc_rename_block = [False] * s._cfg_max_threads
                s._next_bc_rename_unblock = [False] * s._cfg_max_threads
                s._next_fip_full = [False] * s._cfg_max_threads
                # R15 fix: reset next-state vars for formerly-waivered writes
                s._next_squash_seqnum = [0] * s._cfg_max_threads
                s._next_rob_squashing = [False] * s._cfg_max_threads
                s._pending_serialize_inst_set_valid = [
                    False
                ] * s._cfg_max_threads
                s._pending_serialize_inst_set_val = [None] * s._cfg_max_threads
                s._pending_serialize_inst_clear = [False] * s._cfg_max_threads
                # ADR 0005: reset checkpoint next-state
                s._next_ckpt_seqnum = [0] * s._cfg_max_threads
                s._next_restore_pending = [False] * s._cfg_max_threads
                s._next_ckpt_save_pending = [False] * s._cfg_max_threads
                s._next_interval_counter = [0] * s._cfg_max_threads
                s._next_replay_walk_done = [False] * s._cfg_max_threads
                s._next_free_walk_done = [False] * s._cfg_max_threads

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
                # P8: the checkpoint tag store lives only in RenameMap (it
                # seeds its own boot slot 0, tag (rob_idx 0, gen 0)).  Rename
                # resets only its circular save-slot counter, with the same
                # reset value as RenameMap's next_free.
                s._state_ckpt_next_free_local = 0

                # Reset CallerIfcCL buffer
                s._next_caller_rename_to_iew_valid = False
                s._next_caller_rename_to_iew_req = None
            else:
                # Commit next-state to state
                for tid in range(s._cfg_max_threads):
                    s._state_rename_status[tid] = s._next_rename_status[tid]
                    s._state_stalls_iew[tid] = s._next_stalls_iew[tid]
                    s._state_resume_serialize[tid] = s._next_resume_serialize[
                        tid
                    ]
                    s._state_resume_unblocking[tid] = (
                        s._next_resume_unblocking[tid]
                    )
                    # Commit FIP back-pressure flag (Spec Section 1.8)
                    s._state_fip_full[tid] = s._next_fip_full[tid]

                    # R15 fix: commit formerly-waivered state writes via
                    # next-state pattern (Spec §3.8, §3.6).
                    s._state_squash_seqnum[tid] = s._next_squash_seqnum[tid]
                    s._state_rob_squashing[tid] = s._next_rob_squashing[tid]

                    # Apply serialize_inst set/clear via next-state pattern
                    # (m3, R15 fix). Clear takes precedence over set only
                    # when both are requested the same cycle, but the
                    # @update_once logic never asserts both together.
                    if s._pending_serialize_inst_clear[tid]:
                        s._state_serialize_inst[tid] = None
                        s._pending_serialize_inst_clear[tid] = False
                    if s._pending_serialize_inst_set_valid[tid]:
                        s._state_serialize_inst[tid] = (
                            s._pending_serialize_inst_set_val[tid]
                        )
                        s._pending_serialize_inst_set_valid[tid] = False
                        s._pending_serialize_inst_set_val[tid] = None

                    # ADR 0005: commit checkpoint next-state (Spec §3.8, §3.9)
                    s._state_ckpt_seqnum[tid] = s._next_ckpt_seqnum[tid]
                    s._state_restore_pending[tid] = s._next_restore_pending[
                        tid
                    ]
                    s._state_ckpt_save_pending[tid] = (
                        s._next_ckpt_save_pending[tid]
                    )
                    s._state_interval_counter[tid] = s._next_interval_counter[
                        tid
                    ]
                    # ADR 0005 fix: latch the trap-squash forced-checkpoint flag
                    # (set in up_backward_ctrl) into _state so up_rename can
                    # trigger a save on the first post-trap instruction; then
                    # clear it once up_rename has selected the trigger.
                    if s._pending_ckpt_forced[tid]:
                        s._state_ckpt_forced[tid] = True
                        s._pending_ckpt_forced[tid] = False
                    if (
                        s._next_ckpt_forced_clear[tid]
                        and not s._pending_ckpt_forced[tid]
                    ):
                        s._state_ckpt_forced[tid] = False
                    s._state_replay_walk_done[tid] = s._next_replay_walk_done[
                        tid
                    ]
                    s._state_free_walk_done[tid] = s._next_free_walk_done[tid]

                s._state_rr_ptr = s._next_rr_ptr
                s._state_wrote_to_time_buffer = s._next_wrote_to_time_buffer
                s._state_ckpt_next_free_local = s._next_ckpt_next_free_local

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

                    # 2. Push_front (m11: SerializeStall re-queue when
                    #    skid is non-empty, Spec §3.6 step 5, §6.3).
                    if s._pending_skid_push_front[tid] is not None:
                        s._state_skid_buffer[
                            tid
                        ].insert(  # cl_check: allow=R24
                            0, s._pending_skid_push_front[tid]
                        )
                        s._pending_skid_push_front[tid] = None

                    # 3. Pushes (append before pops for same-cycle
                    #    push-then-pop visibility)
                    if s._pending_skid_push[tid]:
                        s._state_skid_buffer[
                            tid
                        ].extend(  # cl_check: allow=R24
                            s._pending_skid_push[tid]
                        )
                        s._pending_skid_push[tid] = []

                    # 4. Pops
                    if s._pending_skid_pop_count[tid] > 0:
                        pc = s._pending_skid_pop_count[tid]
                        s._state_skid_buffer[tid] = s._state_skid_buffer[tid][
                            pc:
                        ]
                        s._pending_skid_pop_count[tid] = 0

                # P8: checkpoint tags are stored only by RenameMap; no
                # metadata mirror is applied here.  Commit the circular
                # save-slot counter (see the global commit site below).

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
            """Get the squash sequence number for thread (same-cycle
            visibility via next-state, preserving former R15-waiver
            behavior)."""
            return s._next_squash_seqnum[tid]

        s.get_squash_seqnum = get_squash_seqnum

        def get_fip_full(tid):
            """Get the cached FIP back-pressure flag for thread
            (Spec Section 1.8, ADR 0002). Returns True if the FIP buffer
            was full after the last squash-walk beat write."""
            return s._state_fip_full[tid]

        s.get_fip_full = get_fip_full

        # ADR 0005: Checkpoint-related accessors (Spec §3.8, §3.9).
        # All read next-state for same-cycle visibility (matching the
        # get_status pattern), since these are set in @update_once and
        # committed by @update_ff the following cycle.

        def get_ckpt_seqnum(tid):
            """Get the restored checkpoint seqnum for thread (ADR 0005
            §3.8 Phase 1). Bounds the Phase 2 forward-replay range:
            survivors satisfy ckpt_seqnum < seqnum <= squash_seqnum."""
            return s._next_ckpt_seqnum[tid]

        s.get_ckpt_seqnum = get_ckpt_seqnum

        def get_restore_pending(tid):
            """Get the checkpoint-restore-in-progress flag for thread
            (ADR 0005 §3.8 Phase 1). While True, walk processing stalls
            until RenameMap signals is_restore_done()."""
            return s._next_restore_pending[tid]

        s.get_restore_pending = get_restore_pending

        def get_ckpt_save_pending(tid):
            """Get the checkpoint-save-in-progress flag for thread
            (ADR 0005 §3.9). While True, rename stalls until RenameMap
            signals is_save_done()."""
            return s._next_ckpt_save_pending[tid]

        s.get_ckpt_save_pending = get_ckpt_save_pending

        def get_interval_counter(tid):
            """Get the per-thread interval counter for thread (ADR 0005
            §3.9 trigger 3). Counts instructions renamed since the last
            checkpoint save; triggers a mandatory save at threshold."""
            return s._next_interval_counter[tid]

        s.get_interval_counter = get_interval_counter

        def get_replay_walk_done(tid):
            """Get the Phase 2 (forward replay) walk-done flag for
            thread (ADR 0005 §3.8). Set when the ROB reports
            rob_replay_walk_done for this thread."""
            return s._next_replay_walk_done[tid]

        s.get_replay_walk_done = get_replay_walk_done

        def get_free_walk_done(tid):
            """Get the Phase 3 (free collection) walk-done flag for
            thread (ADR 0005 §3.8). Set when the ROB reports
            rob_free_walk_done for this thread."""
            return s._next_free_walk_done[tid]

        s.get_free_walk_done = get_free_walk_done

        def get_rob_squashing(tid):
            """Get the cached bc_rename_rob_squashing flag for thread
            (Spec Section 1.9). Captured each cycle from the backward
            control bus via the next-state pattern. Reads next-state
            for same-cycle visibility (former R15-waiver behavior)."""
            return s._next_rob_squashing[tid]

        s.get_rob_squashing = get_rob_squashing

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
            # PendingVarCheckPass: missing constraint
            M(s.decode_from.rdy) < U(up_rename),
            M(s.backward_ctrl.rdy) < U(up_rename),
            M(s.rob_squash_walk.rdy) < U(up_rename),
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

"""ROBCL — Reorder Buffer (CL implementation).

Spec reference: ROB_Block_Spec.md Sections 1-7.

Tracks in-flight instructions in program order. Accepts inserts from
Rename, completion updates from Writeback, and commit/squash commands
from Commit. Supports SMT sharing policies (Dynamic, Partitioned,
Threshold) and squash recovery walk.

5-Layer CL Pattern:
  Layer 1: CalleeIfcCL methods (rob_insert, rob_commit, rob_wb_update,
           rob_squash_walk) — read state_*, write pending_*, return
           combinational responses.
  Layer 4: @update_once (up_rob) — copy state_* → next_*, process
           pending_* in priority order, clear pending_*.
  Layer 5: @update_ff (up_rob_ff) — reset initializes state; else
           commit next_* → state_*.

Constraint U(up_rob) < U(up_rob_ff) ensures 1-cycle latency: pending
operations are processed in up_rob and committed to state in the same
sim_tick by up_rob_ff.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.rename_rob_ifc import (
    RenameROBInsertReq,
    RenameROBInsertResp,
    RenameROBSquashWalkReq,
    RenameROBSquashWalkResp,
)
from .interfaces.commit_rob_ifc import (
    CommitToROBReq,
    ROBToCommitResp,
    ROBHeadInst,
)
from .interfaces.wb_rob_ifc import WBToROBUpdate
from .interfaces.types import PhysRegId, RegId, FaultInfo
from .params import O3Params as P


# ---------------------------------------------------------------------------
# ROBEntry — internal entry format (spec Section 2.2)
# ---------------------------------------------------------------------------

class ROBEntry:
    """A single ROB entry (spec Section 2.2).

    Fields written by Rename are stable from allocation; fields written
    by WB update when execution completes.
    """

    __slots__ = (
        "seqnum", "tid", "pc", "is_squashed", "is_executed",
        "can_commit", "fault", "num_dests", "flat_dest_reg",
        "phys_dest_reg", "prev_phys_reg", "is_store",
        "serialize_after", "num_misc_dests", "dest_misc_reg_idx",
        "dest_misc_reg_val",
    )

    def __init__(self):
        self.seqnum = 0
        self.tid = 0
        self.pc = 0
        self.is_squashed = False
        self.is_executed = False
        self.can_commit = False
        self.fault = FaultInfo()
        self.num_dests = 0
        self.flat_dest_reg = [RegId() for _ in range(P.MaxDestRegs)]
        self.phys_dest_reg = [PhysRegId() for _ in range(P.MaxDestRegs)]
        self.prev_phys_reg = [PhysRegId() for _ in range(P.MaxDestRegs)]
        self.is_store = False
        self.serialize_after = False
        self.num_misc_dests = 0
        self.dest_misc_reg_idx = [0] * P.MaxMiscRegs
        self.dest_misc_reg_val = [0] * P.MaxMiscRegs


def _make_entry():
    """Factory for an empty ROB entry."""
    return ROBEntry()


# ---------------------------------------------------------------------------
# ROBCL
# ---------------------------------------------------------------------------

class ROBCL(Component):
    """Reorder Buffer — Cycle-Level component.

    Spec reference: ROB_Block_Spec.md Sections 1-7.

    State invariants:
      - _state_* is only written by @update_ff (up_rob_ff)
      - _pending_* is written by CalleeIfcCL methods, consumed/cleared
        by @update_once (up_rob)
      - _next_* is written by @update_once, committed by @update_ff
    """

    def construct(s, cfg_rob_size=P.ROBSize, cfg_max_threads=P.MaxThreads,
                  cfg_insert_width=P.InsertWidth, cfg_commit_width=P.commitWidth,
                  cfg_squash_width=P.SquashWidth, cfg_rob_policy=P.robPolicy,
                  cfg_smt_rob_threshold=P.smtROBThreshold):

        # ------------------------------------------------------------------
        # Config parameters (s._cfg_*)
        # ------------------------------------------------------------------

        s._cfg_rob_size = cfg_rob_size
        s._cfg_max_threads = cfg_max_threads
        s._cfg_insert_width = cfg_insert_width
        s._cfg_commit_width = cfg_commit_width
        s._cfg_squash_width = cfg_squash_width
        s._cfg_rob_policy = cfg_rob_policy
        s._cfg_smt_rob_threshold = cfg_smt_rob_threshold
        # cfg_ aliases for P.* constants (fv-strict range bound recognition)
        s._cfg_max_dest_regs = P.MaxDestRegs
        s._cfg_max_misc_regs = P.MaxMiscRegs
        s._cfg_max_width = P.MaxWidth
        s._cfg_max_threads_param = P.MaxThreads
        # partitionSize = ceil(ROBSize / MaxThreads) (spec Section 2.3)
        if cfg_max_threads > 0:
            s._cfg_partition_size = (
                cfg_rob_size + cfg_max_threads - 1
            ) // cfg_max_threads
        else:
            s._cfg_partition_size = cfg_rob_size

        RSIZE = cfg_rob_size
        NT = cfg_max_threads
        IW = cfg_insert_width
        CW = cfg_commit_width
        SW = cfg_squash_width

        # cl_check: const_func
        def _make_entry_list():
            result = [None] * s._cfg_rob_size
            for i in range(s._cfg_rob_size):
                result[i] = _make_entry()
            return result

        # cl_check: const_func
        def _make_max_entries():
            result = [0] * s._cfg_max_threads
            for tid in range(s._cfg_max_threads):
                if s._cfg_rob_policy == "Dynamic":
                    result[tid] = s._cfg_rob_size
                elif s._cfg_rob_policy == "Partitioned":
                    if s._cfg_max_threads > 0:
                        result[tid] = s._cfg_rob_size // s._cfg_max_threads
                    else:
                        result[tid] = s._cfg_rob_size
                elif s._cfg_rob_policy == "Threshold":
                    result[tid] = s._cfg_smt_rob_threshold
                else:
                    result[tid] = s._cfg_rob_size
            return result

        # cl_check: const_func
        def _make_empty_head():
            return ROBHeadInst()

        # ------------------------------------------------------------------
        # State variables (s._state_* — written only by @update_ff)
        # Spec Section 2.1: per-thread circular ring buffer
        # ------------------------------------------------------------------

        s._state_head_ptr = [0] * s._cfg_max_threads
        s._state_tail_ptr = [0] * s._cfg_max_threads
        s._state_count = [0] * s._cfg_max_threads
        s._state_max_entries = _make_max_entries()
        s._state_youngest_seqnum = [0] * s._cfg_max_threads
        s._state_rob_status = [0] * s._cfg_max_threads      # 0=Idle, 1=Running, 2=ROBSquashing
        s._state_done_squashing = [True] * s._cfg_max_threads
        s._state_squashed_seqnum = [0] * s._cfg_max_threads
        s._state_squash_it = [0] * s._cfg_max_threads
        s._state_walk_ptr = [0] * s._cfg_max_threads
        s._state_walk_active = [False] * s._cfg_max_threads
        s._state_rob_entries = _make_entry_list()
        s._state_entries_changed = [False] * s._cfg_max_threads

        # ------------------------------------------------------------------
        # Next variables (s._next_* — written by @update_once)
        # ------------------------------------------------------------------

        s._next_head_ptr = [0] * s._cfg_max_threads
        s._next_tail_ptr = [0] * s._cfg_max_threads
        s._next_count = [0] * s._cfg_max_threads
        s._next_max_entries = _make_max_entries()
        s._next_youngest_seqnum = [0] * s._cfg_max_threads
        s._next_rob_status = [0] * s._cfg_max_threads
        s._next_done_squashing = [True] * s._cfg_max_threads
        s._next_squashed_seqnum = [0] * s._cfg_max_threads
        s._next_squash_it = [0] * s._cfg_max_threads
        s._next_walk_ptr = [0] * s._cfg_max_threads
        s._next_walk_active = [False] * s._cfg_max_threads
        s._next_rob_entries = _make_entry_list()
        s._next_entries_changed = [False] * s._cfg_max_threads

        # ------------------------------------------------------------------
        # Pending variables (s._pending_* — written by CalleeIfcCL,
        # consumed/cleared by @update_once)
        # ------------------------------------------------------------------

        s._pending_insert_req = None     # RenameROBInsertReq
        s._pending_commit_req = None     # CommitToROBReq
        s._pending_wb_update = None       # WBToROBUpdate
        # Combined walk pending state: None or [req, walk_ptr, active, done, abort]
        s._pending_walk = None

        # ------------------------------------------------------------------
        # Pre-allocated response objects (reused across calls)
        # ------------------------------------------------------------------

        s._pre_insert_resp = RenameROBInsertResp()
        s._pre_commit_resp = ROBToCommitResp()
        s._pre_walk_resp = RenameROBSquashWalkResp()

        # ==================================================================
        # Layer 1: CalleeIfcCL methods
        # (write pending_* only, read state_* only)
        # ==================================================================

        # ------------------------------------------------------------------
        # rob_insert — Spec Section 3.1: Insert (Rename)
        # ------------------------------------------------------------------

        def _rob_insert_method(req):
            """Process insert request from Rename (spec Section 3.1).

            Combinational ack based on pre-update count. State update
            buffered in pending_insert_req for @update_once.
            """
            resp = s._pre_insert_resp
            tid = req.rob_insert_thread

            # Reset response fields (resize per-thread arrays to NT)
            for i in range(s._cfg_insert_width):
                resp.rob_insert_ack[i] = False
            resp.rob_is_full_per_thread = [False] * s._cfg_max_threads
            resp.rob_is_empty_per_thread = [False] * s._cfg_max_threads
            resp.rob_free_entries = 0
            resp.rob_is_full = False
            resp.rob_is_empty = False

            if tid >= s._cfg_max_threads:
                resp.rob_is_full = True
                return resp

            # Track virtual counts for ack computation (spec Section 3.1)
            virtual_counts = list(s._state_count)

            # Process each valid slot (spec Section 3.1)
            for i in range(s._cfg_insert_width):
                if req.rob_insert_req_valid[i]:
                    inst = req.rob_insert_inst[i]
                    if inst is None:
                        resp.rob_insert_ack[i] = False
                        continue
                    # Check full condition (spec Section 2.1)
                    full = s._is_full(virtual_counts, tid)
                    if full:
                        resp.rob_insert_ack[i] = False
                    else:
                        resp.rob_insert_ack[i] = True
                        virtual_counts[tid] += 1

            # Compute free entries and full/empty for insert thread
            free = s._free_entries(virtual_counts, tid)
            resp.rob_free_entries = free
            resp.rob_is_full = s._is_full(virtual_counts, tid)
            resp.rob_is_empty = (virtual_counts[tid] == 0)

            # Per-thread full/empty
            for t in range(s._cfg_max_threads):
                resp.rob_is_full_per_thread[t] = s._is_full(virtual_counts, t)
                resp.rob_is_empty_per_thread[t] = (virtual_counts[t] == 0)

            # Buffer request for @update_once
            s._pending_insert_req = req
            return resp

        s.rob_insert = CalleeIfcCL(
            method=_rob_insert_method,
            rdy=lambda: s._pending_insert_req is None,
            Type=RenameROBInsertResp,
        )

        # ------------------------------------------------------------------
        # rob_commit — Spec Section 3.2/3.4/3.5/3.7/3.8: Commit operations
        # ------------------------------------------------------------------

        def _rob_commit_method(req):
            """Process commit request (spec Sections 3.2, 3.4, 3.5, 3.7, 3.8).

            Combinational responses for head read, find, free-entry
            query. Retire/squash/clear buffered in pending_commit_req.
            """
            resp = s._pre_commit_resp

            # Reset response fields (resize per-thread arrays to NT)
            resp.rob_head_ready = False
            resp.rob_head_valid = False
            resp.rob_retire_ack = False
            resp.rob_retire_count_actual = 0
            resp.rob_squash_ack = False
            resp.rob_can_commit = False
            resp.rob_clear_can_commit_ack = False
            resp.rob_head_valid_per_thread = [False] * s._cfg_max_threads
            resp.rob_head_ready_per_thread = [False] * s._cfg_max_threads
            resp.rob_squash_done = [False] * s._cfg_max_threads
            resp.rob_free_entries_per_thread = [0] * s._cfg_max_threads
            resp.rob_is_empty_per_thread = [False] * s._cfg_max_threads
            resp.rob_entries_changed = [False] * s._cfg_max_threads
            resp.rob_youngest_seqnum = [0] * s._cfg_max_threads

            # Per-thread signals (spec Section 1.6)
            for t in range(s._cfg_max_threads):
                cnt = s._state_count[t]
                resp.rob_head_valid_per_thread[t] = (cnt > 0)
                if cnt > 0:
                    max_e = s._state_max_entries[t]
                    logical_ptr = s._state_head_ptr[t]
                    if max_e > 0:
                        logical_ptr = logical_ptr % max_e
                    phys_idx = s._phys_index(t, logical_ptr)
                    entry = s._state_rob_entries[phys_idx]
                    resp.rob_head_ready_per_thread[t] = entry.can_commit
                resp.rob_squash_done[t] = s._state_done_squashing[t]
                resp.rob_free_entries_per_thread[t] = s._free_entries(
                    s._state_count, t
                )
                resp.rob_is_empty_per_thread[t] = (cnt == 0)
                resp.rob_entries_changed[t] = s._state_entries_changed[t]
                resp.rob_youngest_seqnum[t] = s._state_youngest_seqnum[t]

            # OR-reduction of head_ready (spec Section 1.6)
            can_commit_any = False
            for t in range(s._cfg_max_threads):
                if resp.rob_head_ready_per_thread[t]:
                    can_commit_any = True
            resp.rob_can_commit = can_commit_any

            # Head read (spec Section 3.2)
            if req.rob_read_head_req:
                tid = req.rob_read_head_thread
                if tid < s._cfg_max_threads and s._state_count[tid] > 0:
                    max_e = s._state_max_entries[tid]
                    logical_ptr = s._state_head_ptr[tid]
                    if max_e > 0:
                        logical_ptr = logical_ptr % max_e
                    phys_idx = s._phys_index(tid, logical_ptr)
                    entry = s._state_rob_entries[phys_idx]
                    s._fill_head_inst(resp.rob_head_inst, entry)
                    resp.rob_head_valid = True
                    resp.rob_head_ready = entry.can_commit

            # Retire (spec Section 3.2) — combinational count
            if req.rob_retire_req:
                tid = req.rob_retire_thread
                limit = min(req.rob_retire_count, s._cfg_commit_width)
                retired = 0
                vhead = s._state_head_ptr[tid] if tid < s._cfg_max_threads else 0
                vcount = s._state_count[tid] if tid < s._cfg_max_threads else 0
                for i in range(s._cfg_commit_width):
                    if retired >= limit:
                        break
                    if vcount == 0:
                        break
                    max_e = s._state_max_entries[tid] if tid < s._cfg_max_threads else 1
                    logical_ptr = vhead
                    if max_e > 0:
                        logical_ptr = vhead % max_e
                    phys_idx = s._phys_index(tid, logical_ptr)
                    entry = s._state_rob_entries[phys_idx]
                    if not entry.can_commit:
                        break
                    if max_e > 0:
                        vhead = (vhead + 1) % max_e
                    vcount -= 1
                    retired += 1
                resp.rob_retire_ack = True
                resp.rob_retire_count_actual = retired

            # Squash (spec Section 3.5)
            if req.rob_squash_req:
                tid = req.rob_squash_thread
                resp.rob_squash_ack = True
                if tid < s._cfg_max_threads and s._state_count[tid] == 0:
                    resp.rob_squash_done[tid] = True

            # Find by seqnum (spec Section 3.7)
            if req.rob_find_req:
                tid = req.rob_find_thread
                target = req.rob_find_seqnum
                found = False
                if tid < s._cfg_max_threads:
                    cnt = s._state_count[tid]
                    for i in range(s._cfg_rob_size):
                        if i >= cnt:
                            break
                        max_e = s._state_max_entries[tid]
                        logical_ptr = (s._state_head_ptr[tid] + i)
                        if max_e > 0:
                            logical_ptr = logical_ptr % max_e
                        phys_idx = s._phys_index(tid, logical_ptr)
                        entry = s._state_rob_entries[phys_idx]
                        if entry.seqnum == target:
                            s._fill_head_inst(resp.rob_find_inst, entry)
                            found = True
                            break
                if not found:
                    resp.rob_find_inst = _make_empty_head()

            # Clear can_commit ack (spec Section 3.4)
            if req.rob_clear_can_commit_req:
                resp.rob_clear_can_commit_ack = True

            # Buffer request for @update_once
            s._pending_commit_req = req
            return resp

        s.rob_commit = CalleeIfcCL(
            method=_rob_commit_method,
            rdy=lambda: s._pending_commit_req is None,
            Type=ROBToCommitResp,
        )

        # ------------------------------------------------------------------
        # rob_wb_update — Spec Section 3.3: WB Update
        # ------------------------------------------------------------------

        def _rob_wb_update_method(req):
            """Buffer WB update for @update_once (spec Section 3.3)."""
            s._pending_wb_update = req

        s.rob_wb_update = CalleeIfcCL(
            method=_rob_wb_update_method,
            rdy=lambda: s._pending_wb_update is None,
            Type=None,
        )

        # ------------------------------------------------------------------
        # rob_squash_walk — Spec Section 3.6: Squash Recovery Walk
        # ------------------------------------------------------------------

        def _rob_squash_walk_method(req):
            """Process squash recovery walk (spec Section 3.6).

            Streaming response from youngest to oldest. Produces up to
            SquashWidth beats per cycle. done asserted with last beat.
            abort pulses when new walk supersedes active walk.
            """
            resp = s._pre_walk_resp
            tid = req.rob_squash_walk_thread

            # cmt_fip_full stall (ADR 0002, Spec Section 1.4/3.6):
            # Hold walk_ptr and walk_valid[] stable — do not advance.
            if (req.cmt_fip_full and not req.rob_squash_walk_req
                    and tid < s._cfg_max_threads
                    and s._state_walk_active[tid]):
                # Return previous beat unchanged (resp retains last values)
                s._pending_walk = [req, s._state_walk_ptr[tid],
                                   True, False, False]
                return resp

            # Reset response fields
            for i in range(s._cfg_squash_width):
                resp.rob_squash_walk_valid[i] = False
                resp.rob_squash_walk_seqnum[i] = 0
                resp.rob_squash_walk_num_dests[i] = 0
            resp.rob_squash_walk_done = False
            resp.rob_squash_walk_abort = False

            if tid >= s._cfg_max_threads:
                s._pending_walk = [req, 0, False, True, False]
                resp.rob_squash_walk_done = True
                return resp

            start_seqnum = req.rob_squash_walk_start_seqnum
            abort = False

            # Determine walk start position
            if req.rob_squash_walk_req:
                # New walk request
                if s._state_walk_active[tid]:
                    abort = True
                    resp.rob_squash_walk_abort = True

                if s._state_count[tid] == 0:
                    # Empty ROB fast path
                    resp.rob_squash_walk_done = True
                    s._pending_walk = [req, 0, False, True, abort]
                    return resp

                # Initialize walk_ptr at youngest entry (tail - 1)
                max_e = s._state_max_entries[tid]
                tail = s._state_tail_ptr[tid]
                if max_e > 0:
                    walk_ptr = (tail - 1) % max_e
                else:
                    walk_ptr = 0
            elif s._state_walk_active[tid]:
                # Continue active walk
                walk_ptr = s._state_walk_ptr[tid]
            else:
                # No active walk and no new request
                s._pending_walk = [req, 0, False, True, False]
                return resp

            # Produce beats (spec Section 3.6)
            beat_count = 0
            done = False
            for i in range(s._cfg_squash_width):
                phys_idx = s._phys_index(tid, walk_ptr)
                entry = s._state_rob_entries[phys_idx]
                if entry.seqnum <= start_seqnum:
                    done = True
                    break
                resp.rob_squash_walk_valid[i] = True
                resp.rob_squash_walk_seqnum[i] = entry.seqnum
                resp.rob_squash_walk_num_dests[i] = entry.num_dests
                for d in range(s._cfg_max_dest_regs):
                    resp.rob_squash_walk_arch_reg[i][d] = entry.flat_dest_reg[d]
                    resp.rob_squash_walk_prev_phys_reg[i][d] = entry.prev_phys_reg[d]
                    resp.rob_squash_walk_new_phys_reg[i][d] = entry.phys_dest_reg[d]
                beat_count += 1
                max_e = s._state_max_entries[tid]
                if max_e > 0:
                    walk_ptr = (walk_ptr - 1) % max_e
                else:
                    walk_ptr = 0

            # Check if we've walked past the head
            if not done:
                head = s._state_head_ptr[tid]
                max_e = s._state_max_entries[tid]
                # Check if walk_ptr has gone past head
                cnt = s._state_count[tid]
                if beat_count >= cnt:
                    done = True

            resp.rob_squash_walk_done = done

            # Buffer walk state for @update_ff
            s._pending_walk = [req, walk_ptr, not done, done, abort]
            return resp

        s.rob_squash_walk = CalleeIfcCL(
            method=_rob_squash_walk_method,
            rdy=lambda: s._pending_walk is None,
            Type=RenameROBSquashWalkResp,
        )

        # ==================================================================
        # Layer 4: @update_once — dispatch pending operations
        # ==================================================================

        @update_once
        def up_rob():
            """Copy state_* → next_* (Layer 4, spec Section 4.2).

            In this CL model, pending operations are processed directly
            in @update_ff (up_rob_ff) for 1-cycle latency, matching the
            FreeListCL pattern. The @update_once block mirrors
            state → next for the 5-layer pattern structure.
            """
            for tid in range(s._cfg_max_threads):
                s._next_head_ptr[tid] = s._state_head_ptr[tid]
                s._next_tail_ptr[tid] = s._state_tail_ptr[tid]
                s._next_count[tid] = s._state_count[tid]
                s._next_max_entries[tid] = s._state_max_entries[tid]
                s._next_youngest_seqnum[tid] = s._state_youngest_seqnum[tid]
                s._next_rob_status[tid] = s._state_rob_status[tid]
                s._next_done_squashing[tid] = s._state_done_squashing[tid]
                s._next_squashed_seqnum[tid] = s._state_squashed_seqnum[tid]
                s._next_squash_it[tid] = s._state_squash_it[tid]
                s._next_walk_ptr[tid] = s._state_walk_ptr[tid]
                s._next_walk_active[tid] = s._state_walk_active[tid]
                s._next_entries_changed[tid] = False
            s._next_rob_entries = list(s._state_rob_entries)

        s.up_rob = up_rob

        # ==================================================================
        # Layer 5: @update_ff — process pending → state / reset
        # ==================================================================

        @update_ff
        def up_rob_ff():
            """Process pending operations → state or reset (spec 4.2/6.3).

            Processes pending in priority order:
              1. Squash recovery walk (advance walk_ptr)
              2. Initiate squash (from pending_commit_req)
              3. Squash invalidation walk (mark entries)
              4. WB updates (discard if squashed)
              5. Insert (allocate at tail)
              6. Retire (advance head)
              7. Clear can_commit (clear head)
            All writes go to state_*. Pending cleared after processing.
            """
            if s.reset:
                # Initialize all state (spec Section 6.3)
                s._state_head_ptr = [0] * s._cfg_max_threads
                s._state_tail_ptr = [0] * s._cfg_max_threads
                s._state_count = [0] * s._cfg_max_threads
                s._state_max_entries = _make_max_entries()
                s._state_youngest_seqnum = [0] * s._cfg_max_threads
                s._state_rob_status = [0] * s._cfg_max_threads
                s._state_done_squashing = [True] * s._cfg_max_threads
                s._state_squashed_seqnum = [0] * s._cfg_max_threads
                s._state_squash_it = [0] * s._cfg_max_threads
                s._state_walk_ptr = [0] * s._cfg_max_threads
                s._state_walk_active = [False] * s._cfg_max_threads
                s._state_rob_entries = _make_entry_list()
                s._state_entries_changed = [False] * s._cfg_max_threads

                # Initialize next_* (safe for first cycle)
                s._next_head_ptr = [0] * s._cfg_max_threads
                s._next_tail_ptr = [0] * s._cfg_max_threads
                s._next_count = [0] * s._cfg_max_threads
                s._next_max_entries = _make_max_entries()
                s._next_youngest_seqnum = [0] * s._cfg_max_threads
                s._next_rob_status = [0] * s._cfg_max_threads
                s._next_done_squashing = [True] * s._cfg_max_threads
                s._next_squashed_seqnum = [0] * s._cfg_max_threads
                s._next_squash_it = [0] * s._cfg_max_threads
                s._next_walk_ptr = [0] * s._cfg_max_threads
                s._next_walk_active = [False] * s._cfg_max_threads
                s._next_rob_entries = _make_entry_list()
                s._next_entries_changed = [False] * s._cfg_max_threads

                # Clear pending buffers
                s._pending_insert_req = None
                s._pending_commit_req = None
                s._pending_wb_update = None
                s._pending_walk = None
                return

            # Clear entries_changed pulse (spec Section 1.6)
            for tid in range(s._cfg_max_threads):
                s._state_entries_changed[tid] = False

            # 1. Process squash recovery walk (spec Section 3.6)
            if s._pending_walk is not None:
                wreq = s._pending_walk[0]
                wtid = wreq.rob_squash_walk_thread
                if wtid < s._cfg_max_threads:
                    s._state_walk_ptr[wtid] = s._pending_walk[1]
                    s._state_walk_active[wtid] = s._pending_walk[2]
                s._pending_walk = None

            # 2. Initiate squash (spec Section 3.5)
            commit_req = s._pending_commit_req
            if commit_req is not None and commit_req.rob_squash_req:
                stid = commit_req.rob_squash_thread
                if stid < s._cfg_max_threads:
                    # ADR 0001, Spec Section 3.5.1: Commit-driven
                    # youngest_seqnum update takes priority over insert.
                    s._state_youngest_seqnum[stid] = (
                        commit_req.rob_squash_seqnum
                    )
                    if s._state_count[stid] == 0:
                        # Empty ROB fast path (spec Section 3.5)
                        s._state_done_squashing[stid] = True
                        if s._state_rob_status[stid] == 0:
                            s._state_rob_status[stid] = 1
                    else:
                        s._state_rob_status[stid] = 2  # ROBSquashing
                        s._state_done_squashing[stid] = False
                        s._state_squashed_seqnum[stid] = (
                            commit_req.rob_squash_seqnum
                        )
                        tail = s._state_tail_ptr[stid]
                        max_e = s._state_max_entries[stid]
                        if max_e > 0:
                            s._state_squash_it[stid] = (tail - 1) % max_e
                        else:
                            s._state_squash_it[stid] = 0

            # 3. Process squash invalidation walk (spec Section 3.5)
            for tid in range(s._cfg_max_threads):
                if (s._state_rob_status[tid] == 2 and
                        not s._state_done_squashing[tid]):
                    # Thread-exiting override (spec Section 3.5):
                    # squash all remaining in one cycle.
                    if (commit_req is not None and
                            tid < s._cfg_max_threads and
                            commit_req.bc_thread_exiting[tid]):
                        walk_count = s._state_count[tid]
                    else:
                        walk_count = s._cfg_squash_width
                    for i in range(s._cfg_rob_size):
                        if i >= walk_count:
                            break
                        sq_it = s._state_squash_it[tid]
                        max_e = s._state_max_entries[tid]
                        logical_ptr = sq_it
                        if max_e > 0:
                            logical_ptr = sq_it % max_e
                        phys_idx = s._phys_index(tid, logical_ptr)
                        entry = s._state_rob_entries[phys_idx]
                        if entry.seqnum <= s._state_squashed_seqnum[tid]:
                            s._state_done_squashing[tid] = True
                            break
                        entry.is_squashed = True
                        entry.can_commit = True
                        if sq_it == s._state_head_ptr[tid]:
                            s._state_done_squashing[tid] = True
                            break
                        if max_e > 0:
                            s._state_squash_it[tid] = (
                                (sq_it - 1) % max_e
                            )
                    if s._state_done_squashing[tid]:
                        s._state_rob_status[tid] = 1  # Running

            # 4. Process WB updates (spec Section 3.3)
            if s._pending_wb_update is not None:
                wb = s._pending_wb_update
                update_size = wb.wb_rob_update_size
                if update_size == 0:
                    update_size = s._cfg_max_width
                for i in range(s._cfg_max_width):
                    if wb.wb_rob_update_valid[i]:
                        target_seq = wb.wb_rob_update_seqnum[i]
                        found = False
                        for tid in range(s._cfg_max_threads):
                            if found:
                                break
                            cnt = s._state_count[tid]
                            for j in range(s._cfg_rob_size):
                                if j >= cnt:
                                    break
                                max_e = s._state_max_entries[tid]
                                lp = (s._state_head_ptr[tid] + j)
                                if max_e > 0:
                                    lp = lp % max_e
                                phys_idx = s._phys_index(tid, lp)
                                entry = s._state_rob_entries[phys_idx]
                                if entry.seqnum == target_seq:
                                    if not entry.is_squashed:
                                        if wb.wb_rob_update_set_completed[i]:
                                            entry.is_executed = True
                                            entry.can_commit = True
                                        if wb.wb_rob_update_set_can_commit[i]:
                                            entry.can_commit = True
                                        entry.fault = wb.wb_rob_update_fault[i]
                                        for misc_i in range(s._cfg_max_misc_regs):
                                            entry.dest_misc_reg_val[misc_i] = (
                                                wb.wb_rob_update_misc_reg_val[i][misc_i]
                                            )
                                    found = True
                                    break
                s._pending_wb_update = None

            # 5. Process insert (spec Section 3.1)
            if s._pending_insert_req is not None:
                ireq = s._pending_insert_req
                itid = ireq.rob_insert_thread
                if itid < s._cfg_max_threads:
                    vcounts = list(s._state_count)
                    vtail = s._state_tail_ptr[itid]
                    inserted_any = False
                    for i in range(s._cfg_insert_width):
                        if ireq.rob_insert_req_valid[i]:
                            inst = ireq.rob_insert_inst[i]
                            if inst is None:
                                continue
                            full = s._is_full(vcounts, itid)
                            if full:
                                break
                            max_e = s._state_max_entries[itid]
                            logical_ptr = vtail
                            if max_e > 0:
                                logical_ptr = vtail % max_e
                            phys_idx = s._phys_index(itid, logical_ptr)
                            entry = s._state_rob_entries[phys_idx]
                            s._fill_entry_from_inst(
                                entry, inst,
                                ireq.rob_insert_set_can_commit[i],
                                ireq.rob_insert_set_executed[i],
                            )
                            vcounts[itid] += 1
                            if max_e > 0:
                                vtail = (vtail + 1) % max_e
                            # Insert-time update (Scenario 1, §3.5.1).
                            # Squash-time update (step 2) takes priority
                            # when both fire in the same cycle.
                            if not (commit_req is not None
                                    and commit_req.rob_squash_req
                                    and commit_req.rob_squash_thread == itid):
                                s._state_youngest_seqnum[itid] = inst.get(
                                    "seqnum", 0
                                )
                            inserted_any = True
                    s._state_count[itid] = vcounts[itid]
                    s._state_tail_ptr[itid] = vtail
                    if inserted_any:
                        s._state_entries_changed[itid] = True
                        if s._state_rob_status[itid] == 0:
                            s._state_rob_status[itid] = 1  # Idle→Running
                s._pending_insert_req = None

            # 6. Process retire (spec Section 3.2)
            if commit_req is not None and commit_req.rob_retire_req:
                rtid = commit_req.rob_retire_thread
                if rtid < s._cfg_max_threads:
                    limit = min(commit_req.rob_retire_count, s._cfg_commit_width)
                    retired = 0
                    rhead = s._state_head_ptr[rtid]
                    rcount = s._state_count[rtid]
                    for i in range(s._cfg_commit_width):
                        if retired >= limit:
                            break
                        if rcount == 0:
                            break
                        max_e = s._state_max_entries[rtid]
                        lp = rhead
                        if max_e > 0:
                            lp = rhead % max_e
                        phys_idx = s._phys_index(rtid, lp)
                        entry = s._state_rob_entries[phys_idx]
                        if not entry.can_commit:
                            break
                        if max_e > 0:
                            rhead = (rhead + 1) % max_e
                        rcount -= 1
                        retired += 1
                    s._state_head_ptr[rtid] = rhead
                    s._state_count[rtid] = rcount
                    if retired > 0:
                        s._state_entries_changed[rtid] = True
                        if rcount == 0:
                            s._state_rob_status[rtid] = 0  # Running→Idle

            # 7. Process clear can_commit (spec Section 3.4)
            if commit_req is not None and commit_req.rob_clear_can_commit_req:
                ctid = commit_req.rob_clear_can_commit_thread
                if ctid < s._cfg_max_threads and s._state_count[ctid] > 0:
                    max_e = s._state_max_entries[ctid]
                    lp = s._state_head_ptr[ctid]
                    if max_e > 0:
                        lp = lp % max_e
                    phys_idx = s._phys_index(ctid, lp)
                    entry = s._state_rob_entries[phys_idx]
                    entry.can_commit = False

            # 8. Clear pending commit request
            if commit_req is not None:
                s._pending_commit_req = None

        s.up_rob_ff = up_rob_ff

        # ==================================================================
        # Constraints
        # ==================================================================

        # CalleeIfcCL methods must run before @update_once/@update_ff
        s.add_constraints(
            M(s.rob_insert) < U(up_rob),
            M(s.rob_commit) < U(up_rob),
            M(s.rob_wb_update) < U(up_rob),
            M(s.rob_squash_walk) < U(up_rob),
        )

        # ==================================================================
        # Public accessors (for testing)
        # ==================================================================

        def get_count(tid):
            return s._state_count[tid]
        s.get_count = get_count

        def get_head_ptr(tid):
            return s._state_head_ptr[tid]
        s.get_head_ptr = get_head_ptr

        def get_tail_ptr(tid):
            return s._state_tail_ptr[tid]
        s.get_tail_ptr = get_tail_ptr

        def get_rob_status(tid):
            return s._state_rob_status[tid]
        s.get_rob_status = get_rob_status

        def get_entry(slot):
            return s._state_rob_entries[slot]
        s.get_entry = get_entry

        def is_done_squashing(tid):
            return s._state_done_squashing[tid]
        s.is_done_squashing = is_done_squashing

        def get_youngest_seqnum(tid):
            return s._state_youngest_seqnum[tid]
        s.get_youngest_seqnum = get_youngest_seqnum

        def get_head_ready(tid):
            """Return whether the head instruction is ready to commit."""
            if s._state_count[tid] == 0:
                return False
            max_e = s._state_max_entries[tid]
            logical_ptr = s._state_head_ptr[tid]
            if max_e > 0:
                logical_ptr = logical_ptr % max_e
            phys_idx = s._phys_index(tid, logical_ptr)
            return s._state_rob_entries[phys_idx].can_commit
        s.get_head_ready = get_head_ready

        def get_free_entries(tid):
            return s._free_entries(s._state_count, tid)
        s.get_free_entries = get_free_entries

        def get_max_entries(tid):
            return s._state_max_entries[tid]
        s.get_max_entries = get_max_entries

        def get_walk_active(tid):
            return s._state_walk_active[tid]
        s.get_walk_active = get_walk_active

    # ------------------------------------------------------------------
    # Helper methods (class-level, read-only on s._cfg_*)
    # ------------------------------------------------------------------

    def _phys_index(s, tid, ptr):
        """Compute physical SRAM index from thread ID and logical pointer.

        Spec Section 2.1: SMT addressing.
        Partitioned/Threshold: base[tid] = tid * partitionSize
        Dynamic: base[tid] = 0
        """
        if s._cfg_rob_policy == "Dynamic":
            return ptr % s._cfg_rob_size
        else:
            return (
                tid * s._cfg_partition_size + ptr
            ) % s._cfg_rob_size

    def _is_full(s, counts, tid):
        """Check if ROB is full for thread tid (spec Section 2.1)."""
        if s._cfg_rob_policy == "Dynamic":
            total = 0
            for t in range(s._cfg_max_threads):
                total += counts[t]
            return total >= s._cfg_rob_size
        else:
            return counts[tid] >= s._state_max_entries[tid]

    def _is_full_next(s, counts, tid):
        """Check if ROB is full using next_max_entries (for @update_once)."""
        if s._cfg_rob_policy == "Dynamic":
            total = 0
            for t in range(s._cfg_max_threads):
                total += counts[t]
            return total >= s._cfg_rob_size
        else:
            return counts[tid] >= s._next_max_entries[tid]

    def _free_entries(s, counts, tid):
        """Compute free entries for thread tid (spec Section 2.3)."""
        if s._cfg_rob_policy == "Dynamic":
            total = 0
            for t in range(s._cfg_max_threads):
                total += counts[t]
            return s._cfg_rob_size - total
        else:
            return s._state_max_entries[tid] - counts[tid]

    def _fill_head_inst(s, head_inst, entry):
        """Fill ROBHeadInst from ROBEntry (spec Section 2.2)."""
        head_inst.robhi_seqnum = entry.seqnum
        head_inst.robhi_tid = entry.tid
        head_inst.robhi_pc = entry.pc
        head_inst.robhi_can_commit = entry.can_commit
        if entry.is_squashed:
            head_inst.robhi_status = 2  # Squashed
        elif entry.can_commit:
            head_inst.robhi_status = 1  # CanCommit
        else:
            head_inst.robhi_status = 0  # InROB
        head_inst.robhi_executed = entry.is_executed
        head_inst.robhi_num_dests = entry.num_dests
        for d in range(s._cfg_max_dest_regs):
            head_inst.robhi_flat_dest_reg[d] = entry.flat_dest_reg[d]
            head_inst.robhi_phys_dest_reg[d] = entry.phys_dest_reg[d]
            head_inst.robhi_prev_phys_reg[d] = entry.prev_phys_reg[d]
        head_inst.robhi_fault = entry.fault
        head_inst.robhi_is_store = entry.is_store
        head_inst.robhi_num_misc_dests = entry.num_misc_dests
        for m in range(s._cfg_max_misc_regs):
            head_inst.robhi_dest_misc_reg_idx[m] = entry.dest_misc_reg_idx[m]
            head_inst.robhi_dest_misc_reg_val[m] = entry.dest_misc_reg_val[m]

    def _fill_entry_from_inst(s, entry, inst, set_can_commit, set_executed):
        """Fill ROBEntry from instruction dict (spec Section 2.2)."""
        entry.seqnum = inst.get("seqnum", 0)
        entry.tid = inst.get("tid", 0)
        entry.pc = inst.get("pc", 0)
        entry.num_dests = inst.get("num_dests", 0)
        regs = inst.get("flat_dest_reg")
        if regs is not None:
            for d in range(s._cfg_max_dest_regs):
                entry.flat_dest_reg[d] = regs[d]
        regs = inst.get("phys_dest_reg")
        if regs is not None:
            for d in range(s._cfg_max_dest_regs):
                entry.phys_dest_reg[d] = regs[d]
        regs = inst.get("prev_phys_reg")
        if regs is not None:
            for d in range(s._cfg_max_dest_regs):
                entry.prev_phys_reg[d] = regs[d]
        entry.is_store = inst.get("is_store", False)
        entry.serialize_after = inst.get("serialize_after", False)
        entry.num_misc_dests = inst.get("num_misc_dests", 0)
        idx = inst.get("dest_misc_reg_idx")
        if idx is not None:
            for m in range(s._cfg_max_misc_regs):
                entry.dest_misc_reg_idx[m] = idx[m]
        entry.is_squashed = False
        entry.is_executed = set_executed
        entry.can_commit = set_can_commit
        entry.fault = FaultInfo()

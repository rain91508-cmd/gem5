"""ROBCL -- Reorder Buffer (CL implementation).

Spec reference: ROB_Block_Spec.md Sections 1-7.

Tracks in-flight instructions in program order. Accepts inserts from
Rename, completion updates from Writeback, and commit/squash commands
from Commit. Supports SMT sharing policies (Dynamic, Partitioned,
Threshold) and squash recovery walk (ADR 0005: 3-phase forward replay).

5-Layer CL Pattern:
  Layer 1: CalleeIfcCL methods (rob_insert, rob_commit, rob_wb_update,
           rob_squash_walk) -- read state_*, write pending_*, return
           combinational responses.
  Layer 4: @update_once (up_rob) -- copy state_* -> next_*, process
           pending_* in priority order, clear pending_*.
  Layer 5: @update_ff (up_rob_ff) -- reset initializes state; else
           commit next_* -> state_*.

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

from .interfaces.commit_rob_ifc import (
    CommitToROBReq,
    ROBCkptRestoreReq,
    ROBCkptRestoreResp,
    ROBCkptSaveReq,
    ROBCkptSaveResp,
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
from .interfaces.rename_rob_ifc import (
    RenameROBInsertReq,
    RenameROBInsertResp,
    RenameROBSquashWalkReq,
    RenameROBSquashWalkResp,
)
from .interfaces.types import (
    FaultInfo,
    PhysRegId,
    RegId,
)
from .interfaces.wb_rob_ifc import WBToROBUpdate
from .params import O3Params as P

# ---------------------------------------------------------------------------
# ROBEntry -- internal entry format (spec Section 2.2)
# ---------------------------------------------------------------------------


class ROBEntry:
    """A single ROB entry (spec Section 2.2).

    Fields written by Rename are stable from allocation; fields written
    by WB update when execution completes. ADR 0005: ``prev_phys_reg``
    removed; ``allocated_new`` flag added per destination.
    """

    __slots__ = (
        "seqnum",
        # P1 (plan-set 2026-09-05): the per-thread ROB slot index this entry
        # occupies (tail_ptr % max_entries at allocation). Identity key for
        # all completion/recovery matching; seqnum stays as trace payload.
        "rob_idx",
        "tid",
        "pc",
        "bb_idx",
        "end_of_bb",
        "inst_size",
        "is_squashed",
        "squash_seq",
        "is_executed",
        "can_commit",
        "fault",
        "num_dests",
        "flat_dest_reg",
        "phys_dest_reg",
        "allocated_new",
        "is_store",
        # Perf-counter classification (extensible perf facility, plan-set
        # 2026-09-02): carried from Rename so Commit can count architecturally
        # executed loads/LR/stores/SC without re-decoding.  Raw machInst
        # (ri_inst_static_opcode) is the source; is_load/is_atomic/
        # is_store_conditional come straight from Rename's dict, and is_lr is
        # derived at fill time from the raw word (LR == AMO-opcode funct5=2).
        "is_load",
        "is_atomic",
        "is_lr",
        "is_store_conditional",
        "inst_word",
        "strictly_ordered",
        "serialize_after",
        "num_misc_dests",
        "dest_misc_reg_idx",
        "dest_misc_reg_val",
        # D9: the renamed fflags dest value (8-bit fcsr composite). Populated
        # by WB's wb_rob_update (mirrors dest_misc_reg_val); Commit writes it
        # to the architectural CSRFile via cmt_csr_write at retirement.
        "dest_fflags_val",
        # ADR 0040 §4 (FINAL DESIGN 2026-08-21): the per-CSR trap/return
        # update dict {csr_num: value} computed by the FUPool and carried via
        # WB's wb_rob_update. Mechanism 1 (SFU commit update) stores it here
        # for the head; Mechanism 2 (fault-taken update) copies it into the
        # shared per-thread fault slot (oldest non-squashed faulted entry).
        "trap_updates",
        "branch_type",
        "is_uncond",
        # Revision 6i (2026-08-30, USER-AUTHORIZED FINAL): per-entry reclaim
        # bit.  Set when the continuous free-on-complete walk frees the
        # entry's dest phys regs (via FIP); cleared at insert.  Guarantees
        # free-once — a squashed entry whose walk fires only after WB
        # (can_commit) is reclaimed exactly once even if it falls in
        # multiple squash ranges.
        "reclaimed",
    )

    def __init__(self):
        self.seqnum = 0
        self.rob_idx = 0
        self.tid = 0
        self.pc = 0
        self.bb_idx = 0
        self.end_of_bb = False
        self.inst_size = 4
        self.is_squashed = False
        # squash_seq: seqnum of the squash that marked this entry is_squashed.
        # Used by the Phase 3 free-collection walk to distinguish entries
        # squashed by the CURRENT squash (squash_seq == SQ, MUST be processed
        # to free their phys regs via FIP) from entries squashed by a DIFFERENT
        # squash (squash_seq != SQ, already freed, must be skipped to avoid
        # double-free). 0 = never squashed.
        self.squash_seq = 0
        self.is_executed = False
        self.can_commit = False
        # Revision 6i: reclaim bit (see __slots__ comment).
        self.reclaimed = False
        self.fault = FaultInfo()
        self.num_dests = 0
        self.flat_dest_reg = [RegId() for _ in range(P.MaxDestRegs)]
        self.phys_dest_reg = [PhysRegId() for _ in range(P.MaxDestRegs)]
        self.allocated_new = [False] * P.MaxDestRegs
        self.is_store = False
        # Perf-counter classification fields (see __slots__ comment).
        self.is_load = False
        self.is_atomic = False
        self.is_lr = False
        self.is_store_conditional = False
        self.inst_word = 0
        # COMMIT-S1/S3: dedicated flags (not is_store proxy)
        self.strictly_ordered = False
        self.serialize_after = False
        self.num_misc_dests = 0
        self.dest_misc_reg_idx = [0] * P.MaxMiscRegs
        self.dest_misc_reg_val = [0] * P.MaxMiscRegs
        self.dest_fflags_val = 0
        self.trap_updates = None
        self.branch_type = 0
        self.is_uncond = False


def _make_entry():
    """Factory for an empty ROB entry."""
    return ROBEntry()


# ---------------------------------------------------------------------------
# ROBCL
# ---------------------------------------------------------------------------


class ROBCL(Component):
    """Reorder Buffer -- Cycle-Level component.

    Spec reference: ROB_Block_Spec.md Sections 1-7.

    State invariants:
      - _state_* is only written by @update_ff (up_rob_ff)
      - _pending_* is written by CalleeIfcCL methods, consumed/cleared
        by @update_once (up_rob)
    """

    def construct(
        s,
        cfg_rob_size=P.ROBSize,
        cfg_max_threads=P.MaxThreads,
        cfg_insert_width=P.InsertWidth,
        cfg_commit_width=P.commitWidth,
        cfg_squash_width=P.SquashWidth,
        cfg_rob_policy=P.robPolicy,
        cfg_smt_rob_threshold=P.smtROBThreshold,
        cfg_num_checkpoints=P.MaxCheckpoints,
        cfg_num_sres=4,
        cfg_squash_ranges_max=8,
    ):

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
        s._cfg_num_checkpoints = cfg_num_checkpoints
        # ADR 0034 §2: number of SREs per thread maintained in the ROB.
        s._cfg_num_sres = cfg_num_sres
        # ADR 0045 §2 / ROB spec §3.6.3: per-thread squash-range ledger pool
        # size.  8 ≥ InsertWidth so a quiet pipeline never stalls on the pool
        # (measured live peak ≤ 2 under R4); the pool's backpressure is the
        # rob_insert ack=False path (R6), reusing ADR 0034's SRE-exhaustion
        # channel.
        s._cfg_squash_ranges_max = cfg_squash_ranges_max
        # cfg_ alias for the ledger's empty-slot sentinel (fv-strict range
        # bound / constant-init recognition): seqnum 0 is never a real
        # in-flight seqnum, so slot bound==0 marks the slot empty.
        s._cfg_squash_range_invalid = 0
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

        # ------------------------------------------------------------------
        # const_func helpers (used for construct init and @update_ff reset)
        # ------------------------------------------------------------------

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
        def _make_entry_list():
            result = [None] * s._cfg_rob_size
            for i in range(s._cfg_rob_size):
                result[i] = ROBEntry()
            return result

        # cl_check: const_func
        def _make_empty_head_inst():
            return ROBHeadInst()

        # ------------------------------------------------------------------
        # State variables (s._state_* -- written only by @update_ff)
        # Spec Section 2.1: per-thread circular ring buffer
        # ADR 0005: walk state split into replay (Phase 2) + free (Phase 3)
        # ------------------------------------------------------------------

        s._state_head_ptr = [0] * s._cfg_max_threads
        s._state_tail_ptr = [0] * s._cfg_max_threads
        s._state_count = [0] * s._cfg_max_threads
        s._state_max_entries = _make_max_entries()
        s._state_youngest_seqnum = [0] * s._cfg_max_threads
        s._state_rob_status = [0] * s._cfg_max_threads
        # ANALYZER-DIAG (env-gated, DF_TRACE_P175): free-walk beat cycle
        # counters.  Diagnostic-only scaffolding kept per P6; written in both
        # the walk callee method and up_rob_ff, so P6 cannot pick a single
        # prefix — waived as diag (P4b).  Both are reset in the @update_ff
        # reset branch (R17).
        # diag-only counters (env-gated DF_TRACE_P175); no single write context
        s._df_cycle = 0  # cl_check: allow=R_VAR
        s._df_simcycle = 0  # cl_check: allow=R_VAR
        # ANALYZER-DIAG (env-gated, TRACE_D2R): latched range-insert trace
        # payload, written in up_rob_ff and printed by up_once_diag_range_trace
        # (P6: the print moved to a legal @update_once context; state_ prefix
        # matches the @update_ff write context).  The `valid` pulse is an
        # update_ff -> update_once wire, so it uses the next_ prefix (its
        # single writer is the @update_once consumer that clears it).
        s._state_diag_range_bound = 0
        s._state_diag_range_cnt = 0
        s._state_diag_range_tailptr = 0
        s._state_diag_range_squash_tail = 0
        s._state_diag_range_tail_seq = 0
        s._state_diag_range_occ = 0
        # cl_check: allow=R_VAR diag-only pulse (env-gated TRACE_D2R); set by @update_ff, cleared by its @update_once consumer
        s._next_diag_range_valid = False
        # ANALYZER-DIAG (env-gated, DF_TRACE_P175): latched P175 stamp trace
        # payload, written in up_rob_ff and printed by up_once_diag_stamp_trace.
        s._state_diag_stamp_cyc = 0
        s._state_diag_stamp_seq = 0
        s._state_diag_stamp_was_sq = False
        s._state_diag_stamp_sq_seq = 0
        s._state_diag_stamp_cur_sq = 0
        s._state_diag_stamp_done_sq = False
        # cl_check: allow=R_VAR diag-only pulse (env-gated DF_TRACE_P175); set by @update_ff, cleared by its @update_once consumer
        s._next_diag_stamp_valid = False
        s._state_done_squashing = [True] * s._cfg_max_threads
        s._state_squashed_seqnum = [0] * s._cfg_max_threads
        s._state_squash_it = [0] * s._cfg_max_threads
        # Revision 6i, repaired by ADR 0045 / ROB spec §3.6.3: per-thread
        # SQUASH-RANGE LEDGER — a BOUNDED pool of (bound, tail] seqnum windows,
        # one record per outstanding wrong-path epoch still owed dest-register
        # reclaims.  Fixed array of `cfg_squash_ranges_max` slots per thread,
        # ascending by bound, plus an occupancy count.  Replaces 6i's unbounded
        # Python list (whose `bounds-only` insertion scan appended nested
        # overlapping ranges — the ADR 0045 defect).
        #
        # Slot semantics (spec §3.6.3 "State"):
        #   bound[k] == 0  => slot EMPTY (seqnum 0 is never an in-flight
        #                     seqnum, so it is the pool's empty sentinel)
        #   0 <= k < count => live range (bound[k], tail[k]]
        #   k >= count     => free
        # Invariants I1-I4 hold after every insert (R1): bounds strictly
        # ascending, pairwise non-overlapping, tails strictly ascending, and
        # every squashed live entry a member of exactly one range.
        # Element-wise row construction (NOT `[[x]*c]*r`, which aliases the
        # inner rows across threads).
        # cl_check: const_func
        def _make_range_bound():
            result = [None] * s._cfg_max_threads
            for t in range(s._cfg_max_threads):
                result[t] = [s._cfg_squash_range_invalid] * (
                    s._cfg_squash_ranges_max
                )
            return result

        # cl_check: const_func
        def _make_range_tail():
            result = [None] * s._cfg_max_threads
            for t in range(s._cfg_max_threads):
                result[t] = [0] * s._cfg_squash_ranges_max
            return result

        s._state_squash_range_bound = _make_range_bound()
        s._state_squash_range_tail = _make_range_tail()
        # Repurposed dead field (ADR 0045 §4): occupancy count == number of
        # live slots [0, count).  Also the R6 dispatch-stall condition
        # (count == cfg_squash_ranges_max).
        s._state_squash_ranges_tail = [0] * s._cfg_max_threads
        s._state_replay_walk_in_progress = [False] * s._cfg_max_threads
        s._state_free_walk_in_progress = [False] * s._cfg_max_threads
        s._state_replay_walk_ptr = [0] * s._cfg_max_threads
        s._state_free_walk_ptr = [0] * s._cfg_max_threads
        # Save original SQ and ckpt_seqnum from the first walk request
        # so continue walks use the correct bounds (the bridge sends
        # start_seqnum=0 on continue requests).
        s._state_walk_sq = [0] * s._cfg_max_threads
        s._state_walk_ckpt_seqnum = [0] * s._cfg_max_threads
        # Save tail_ptr at new-walk time so continue walks can detect
        # end-of-ROB (after squash, count/tail may change, but the walk
        # must still process all entries that existed at squash time).
        s._state_walk_tail = [0] * s._cfg_max_threads
        s._state_ckpt_seqnum = [0] * s._cfg_max_threads
        s._state_ckpt_slot_index = [0] * s._cfg_max_threads
        s._state_ckpt_save_seqnum = [0] * s._cfg_max_threads
        s._state_ckpt_restore_seqnum = [0] * s._cfg_max_threads
        s._state_rob_entries = _make_entry_list()
        s._state_entries_changed = [False] * s._cfg_max_threads
        # ADR 0040 §4 (FINAL DESIGN 2026-08-21) — Mechanism 2: one shared
        # per-thread fault slot holding the OLDEST NON-SQUASHED faulted
        # entry's info (seqnum + fault + trap_updates). A younger fault
        # never overwrites the oldest; a squashed faulted entry is skipped
        # (the next-oldest non-squashed fault survives and re-populates the
        # slot when its WB update lands). dict per thread:
        #   {"seqnum": int, "rob_idx": int, "fault": FaultInfo,
        #    "trap_updates": dict|None}
        # seqnum == 0 with fault_valid False = empty slot.
        # R_FV12: the initializer must be a constant expression — element-wise
        # factory (no ListComp), shared by construct init and the @update_ff
        # reset so R17's exact-match check compares the same call.
        # cl_check: const_func
        def _make_fault_slot():
            return {
                "seqnum": 0,
                "rob_idx": 0,
                "fault": FaultInfo(),
                "trap_updates": None,
            }

        # cl_check: const_func
        def _make_fault_info():
            return FaultInfo()

        # cl_check: const_func
        def _make_fault_info_valid(fault_code, fault_addr, fault_addr2, fault_inst):
            """R_FV08/R32: fresh populated FaultInfo for the Mechanism-2 slot.

            The descriptor is stored by REFERENCE into the slot (and forwarded
            to Commit via robhi_fault), so a fresh object is required — hence a
            const factory rather than a pre-allocated struct (fv-sq idiom).
            """
            return FaultInfo(
                fault_valid=True,
                fault_code=fault_code,
                fault_addr=fault_addr,
                fault_addr2=fault_addr2,
                fault_inst=fault_inst,
            )

        # cl_check: const_func
        def _make_fault_slot_list():
            result = [None] * s._cfg_max_threads
            for t in range(s._cfg_max_threads):
                result[t] = _make_fault_slot()
            return result

        s._state_fault_info = _make_fault_slot_list()

        # ------------------------------------------------------------------
        # ADR 0034 §2: SRE (Squash Range Entry) state — lives in the ROB.
        # Per-thread list of SRE dicts {state, oldest, youngest, boundary}.
        # NO counter — drain detection uses committed_seqnum vs youngest.
        # state: 0=IDLE, 1=DISPATCHING, 2=SQUASHING
        # ------------------------------------------------------------------
        # ------------------------------------------------------------------
        # ADR 0045 / spec §3.6.3: squash-range ledger read/apply helpers.
        # Pure reads (no writes, no interface calls, constant-bound loops), so
        # they are R_FV08-pure and callable from @update_ff, @update_once and
        # CalleeIfcCL methods alike.  Factoring them out keeps the O(8)
        # membership scan in ONE place (spec §3.6.2/§3.6.3 apply it at every
        # in-range test).
        # ------------------------------------------------------------------

        def _in_squash_range(tid, seqnum):
            """R5/§3.6.2 membership: seqnum in any live (bound, tail] range.

            Env-gated same-cycle NEW-walk window (R5) is applied by the
            CALLERS (they own `req.rob_squash_walk_req` / SQ), not here.
            Slot semantics: live slots are [0, occupancy); bound == 0 is the
            empty sentinel, so an empty slot can never match a real seqnum
            (seqnum 0 is never in flight).
            """
            bound_arr = s._state_squash_range_bound[tid]
            tail_arr = s._state_squash_range_tail[tid]
            count = s._state_squash_ranges_tail[tid]
            for k in range(s._cfg_squash_ranges_max):
                if k >= count:
                    break
                if seqnum > bound_arr[k] and seqnum <= tail_arr[k]:
                    return True
            return False

        # R4 eviction scratch: the ledger is released at the retire site, so
        # the survivor set is rebuilt in place.  Scratch is a construct-local
        # fixed buffer (not component state), re-entered from scratch on every
        # retire — the bimodal/sa-fv-sq diag-buffer idiom.
        _range_rel_b = [0] * s._cfg_squash_ranges_max
        _range_rel_t = [0] * s._cfg_squash_ranges_max

        def _mark_reclaimed(tid, rob_idx):
            """R19/R15: buffer a Phase-3 reclaim stamp for up_rob_ff.

            The walk (CalleeIfcCL) may not write persistent state, so the
            `reclaimed` bit is applied to _state_rob_entries by @update_ff.
            Same-cycle visibility is preserved because the walk's next-cycle
            iteration and the retire gate both read the committed bit AFTER
            the @update_ff that applies it (CL order: @update_ff -> flip ->
            @update_once/callee).
            """
            if s._pending_reclaim_count < len(s._pending_reclaim_entries):
                s._pending_reclaim_entries[s._pending_reclaim_count] = (
                    tid,
                    rob_idx,
                )
                s._pending_reclaim_count += 1

        def _is_reclaimed(tid, rob_idx):
            """Read an entry's reclaim bit, including this cycle's buffered
            stamps (the walk's own free_done scan runs before up_rob_ff
            applies them, so it must consult the pending buffer to stay
            same-cycle-exact)."""
            if s._state_rob_entries[s._phys_index(tid, rob_idx)].reclaimed:
                return True
            for k in range(2 * s._cfg_squash_width):
                if k >= s._pending_reclaim_count:
                    break
                slot = s._pending_reclaim_entries[k]
                if slot is not None and slot[0] == tid and slot[1] == rob_idx:
                    return True
            return False

        def _make_sre():
            return {
                "state": 0,
                "oldest": 0,
                "youngest": 0,
                "boundary": 0,  # 0 = INVALID (not squashing)
            }

        s._make_sre = _make_sre

        # cl_check: const_func
        def _make_sre_list():
            result = [None] * s._cfg_max_threads
            for t in range(s._cfg_max_threads):
                row = [None] * s._cfg_num_sres
                for sid in range(s._cfg_num_sres):
                    row[sid] = _make_sre()
                result[t] = row
            return result

        s._make_sre_list = _make_sre_list

        s._state_sre_list = _make_sre_list()
        s._state_dispatching_sre_id = [-1] * s._cfg_max_threads
        # committed_seqnum[tid]: seqnum of the last retired instruction.
        # Used for SRE drain detection (ADR 0034 §2: when
        # committed_seqnum >= sre.youngest, the SRE is fully drained).
        s._state_committed_seqnum = [0] * s._cfg_max_threads
        # Pending SRE allocations + youngest updates, buffered by
        # _rob_insert_method, applied in up_rob_ff.
        # Each entry: (tid, sre_id, seqnum, is_allocation)
        # Pre-allocated fixed buffer + count (bimodal_cl pattern, R20/R24).
        # Sized 2*insert_width: a single rob_insert call can buffer up to
        # insert_width+1 updates (the slot that allocates a new SRE appends
        # an alloc entry AND a youngest update; every other slot appends one
        # youngest update). insert_width alone is one short of the worst case.
        s._pending_sre_updates = [None] * (2 * s._cfg_insert_width)
        s._pending_sre_count = 0

        # ------------------------------------------------------------------
        # Next variables (s._next_* -- written by @update_once)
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
        s._next_replay_walk_in_progress = [False] * s._cfg_max_threads
        s._next_free_walk_in_progress = [False] * s._cfg_max_threads
        s._next_replay_walk_ptr = [0] * s._cfg_max_threads
        s._next_free_walk_ptr = [0] * s._cfg_max_threads
        s._next_walk_sq = [0] * s._cfg_max_threads
        s._next_walk_ckpt_seqnum = [0] * s._cfg_max_threads
        s._next_ckpt_seqnum = [0] * s._cfg_max_threads
        s._next_ckpt_slot_index = [0] * s._cfg_max_threads
        s._next_ckpt_save_seqnum = [0] * s._cfg_max_threads
        s._next_ckpt_restore_seqnum = [0] * s._cfg_max_threads
        s._next_rob_entries = _make_entry_list()
        s._next_entries_changed = [False] * s._cfg_max_threads
        # ADR 0034 §2: SRE next mirrors.
        s._next_sre_list = _make_sre_list()
        s._next_dispatching_sre_id = [-1] * s._cfg_max_threads
        s._next_committed_seqnum = [0] * s._cfg_max_threads

        # ------------------------------------------------------------------
        # Pending variables (s._pending_* -- written by CalleeIfcCL,
        # consumed/cleared by @update_once)
        # ADR 0005: two independent pending vars for Phase 2 (replay) and
        # Phase 3 (free) walks. Each has exactly one writer (rob_squash_walk).
        # ------------------------------------------------------------------

        s._pending_insert_req = None
        s._pending_retire_req = None
        s._pending_squash_req = None
        s._pending_clear_can_commit_req = None
        s._pending_wb_update = None
        s._pending_set_end_of_bb = None
        # R19/R15 (fv-strict): the Phase-3 free walk runs inside a CalleeIfcCL
        # method (_rob_squash_walk_method), which may only write pending_*.
        # Its one persistent-state effect — stamping an entry's `reclaimed`
        # bit — is therefore buffered here by rob-index and applied to
        # _state_rob_entries by up_rob_ff.  Fixed array + count (R24), sized
        # 2*SquashWidth: the NEW-walk and CONTINUE-walk Phase-3 loops are
        # mutually exclusive (one method call runs one branch), and neither
        # can stamp more than SquashWidth entries, so SquashWidth slots would
        # suffice; 2*SquashWidth leaves headroom and matches the
        # _pending_sre_updates sizing idiom.  Each slot: (tid, rob_idx).
        s._pending_reclaim_entries = [None] * (2 * s._cfg_squash_width)
        s._pending_reclaim_count = 0
        # Perf counter: total squash events the ROB handles (extensible perf
        # facility, plan-set 2026-09-02).  Every rob_squash command that the
        # ROB buffers (in _rob_squash_method) counts as ONE squash event;
        # committed to _state_ by @update_ff.  "ALL squashes" in the perf
        # table is the sum of every squash the ROB processes.
        s._state_perf_squashes = 0
        # Each entry: [req, walk_ptr, in_progress, done, abort]
        s._pending_replay_walk = None
        s._pending_free_walk = None
        # ADR 0005: checkpoint metadata pending buffers (spec §1.5).
        # One slot each — save/restore are 1-cycle pulses from Rename.
        s._pending_ckpt_save_req = None
        s._pending_ckpt_restore_req = None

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
        # rob_insert -- Spec Section 3.1: Insert (Rename)
        # ------------------------------------------------------------------

        def _rob_insert_method(req):
            """Process insert request from Rename (spec Section 3.1).

            Combinational ack based on pre-update count. State update
            buffered in pending_insert_req for @update_once.
            ADR 0034 §2: assigns SRE ID per ack'd slot and returns it in
            resp.sre_id for Rename → Dispatch → IQ threading.
            """
            resp = s._pre_insert_resp
            tid = req.rob_insert_thread

            for i in range(s._cfg_insert_width):
                resp.rob_insert_ack[i] = False
                resp.sre_id[i] = 0
                resp.rob_idx[i] = 0
            resp.rob_is_full_per_thread = [False] * s._cfg_max_threads
            resp.rob_is_empty_per_thread = [False] * s._cfg_max_threads
            resp.rob_free_entries = 0
            resp.rob_is_full = False
            resp.rob_is_empty = False

            if tid >= s._cfg_max_threads:
                resp.rob_is_full = True
                return resp

            virtual_counts = list(s._state_count)
            # ADR 0034 §2: working copy of dispatching_sre_id so multiple
            # inserts in the same cycle share the same DISPATCHING SRE
            # (or allocate a new one for the first inst).
            work_disp_sre = list(s._state_dispatching_sre_id)
            # P1 (plan-set 2026-09-05): working copy of the tail pointer so
            # each ack'd slot's rob_idx (tail_ptr % max_entries at allocation)
            # is returned combinationally. up_rob_ff inserts at the same
            # state tail (no other pending op moves it), so the computed
            # rob_idx equals the slot the entry actually occupies.
            work_tail = s._state_tail_ptr[tid] if tid < s._cfg_max_threads else 0
            work_max_e = (
                s._state_max_entries[tid] if tid < s._cfg_max_threads else 0
            )

            for i in range(s._cfg_insert_width):
                if req.rob_insert_req_valid[i]:
                    inst = req.rob_insert_inst[i]
                    if inst is None:
                        resp.rob_insert_ack[i] = False
                        continue
                    full = s._is_full(virtual_counts, tid)
                    if full:
                        resp.rob_insert_ack[i] = False
                        continue
                    # ADR 0034 §2: SRE ID assignment — check BEFORE ack/count
                    # so that SRE exhaustion blocks dispatch (ack=False) without
                    # inflating the ROB count.
                    seqnum = inst.get("ri_inst_seqnum", inst.get("seqnum", 0))
                    sre_id = work_disp_sre[tid]
                    if sre_id < 0:
                        # No DISPATCHING SRE — allocate an IDLE one.
                        for sid in range(s._cfg_num_sres):
                            if s._state_sre_list[tid][sid]["state"] == 0:
                                sre_id = sid
                                work_disp_sre[tid] = sid
                                s._pending_sre_updates[
                                    s._pending_sre_count
                                ] = (tid, sid, seqnum, True)
                                s._pending_sre_count += 1
                                break
                    if sre_id < 0:
                        # ADR 0034 §2: No IDLE SRE available (all in
                        # SQUASHING). rob_insert returns ack=False → dispatch
                        # blocks. This provides natural backpressure: no new
                        # IQ entries until an SRE drains.  Previously the code
                        # defaulted to sre_id=0 and let the insert succeed,
                        # which assigned correct-path re-fetched instructions
                        # to a SQUASHING SRE with a stale boundary, causing
                        # them to be incorrectly treated as wrong-path at
                        # issue time and deadlocking the ROB.
                        resp.rob_insert_ack[i] = False
                        continue
                    # ADR 0045 R6 (the squash-range pool's backpressure):
                    # while the per-thread ledger is FULL, stop accepting new
                    # instructions into the ROB.  Rename sees ack=False →
                    # Blocked → Dispatch stalls, so no new wrong-path work is
                    # created while the saturated pool drains via R4.  The
                    # SQUASH path itself is never gated (R3: a squash with a
                    # full pool merges into the topmost range).  Reuses ADR
                    # 0034's SRE-exhaustion channel (same ack=False form).
                    if s._state_squash_ranges_tail[tid] >= (
                        s._cfg_squash_ranges_max
                    ):
                        resp.rob_insert_ack[i] = False
                        continue
                    resp.rob_insert_ack[i] = True
                    virtual_counts[tid] += 1
                    resp.sre_id[i] = sre_id
                    # P1: assign the slot index this insert will occupy.
                    if work_max_e > 0:
                        resp.rob_idx[i] = work_tail % work_max_e
                    work_tail += 1
                    s._pending_sre_updates[s._pending_sre_count] = (
                        tid,
                        sre_id,
                        seqnum,
                        False,
                    )
                    s._pending_sre_count += 1

            free = s._free_entries(virtual_counts, tid)
            resp.rob_free_entries = free
            resp.rob_is_full = s._is_full(virtual_counts, tid)
            resp.rob_is_empty = virtual_counts[tid] == 0

            for t in range(s._cfg_max_threads):
                resp.rob_is_full_per_thread[t] = s._is_full(virtual_counts, t)
                resp.rob_is_empty_per_thread[t] = virtual_counts[t] == 0

            s._pending_insert_req = req
            return resp

        s.rob_insert = CalleeIfcCL(
            method=_rob_insert_method,
            rdy=lambda: s._pending_insert_req is None
            and s._pending_sre_count + s._cfg_insert_width
            <= len(s._pending_sre_updates),
            Type=RenameROBInsertResp,
        )

        # ------------------------------------------------------------------
        # rob_read_head — combinational read, always ready, no buffering
        # ------------------------------------------------------------------

        def _rob_read_head_method(req):
            # cl_check: allow=R32
            resp = ROBReadHeadResp()
            # Size per-thread lists to match ROB's actual thread count
            n = s._cfg_max_threads
            resp.head_valid_per_thread = [False] * n
            resp.head_ready_per_thread = [False] * n
            resp.free_entries_per_thread = [0] * n
            resp.is_empty_per_thread = [False] * n
            resp.entries_changed = [False] * n
            resp.youngest_seqnum = [0] * n
            resp.done_squashing_per_thread = [True] * n
            tid = req.tid
            # Per-thread signals
            for t in range(s._cfg_max_threads):
                cnt = s._state_count[t]
                resp.head_valid_per_thread[t] = cnt > 0
                if cnt > 0:
                    max_e = s._state_max_entries[t]
                    lp = s._state_head_ptr[t]
                    if max_e > 0:
                        lp = lp % max_e
                    phys_idx = s._phys_index(t, lp)
                    entry = s._state_rob_entries[phys_idx]
                    resp.head_ready_per_thread[t] = entry.can_commit
                resp.free_entries_per_thread[t] = s._free_entries(
                    s._state_count, t
                )
                resp.is_empty_per_thread[t] = cnt == 0
                resp.entries_changed[t] = s._state_entries_changed[t]
                resp.youngest_seqnum[t] = s._state_youngest_seqnum[t]
                resp.done_squashing_per_thread[t] = s._state_done_squashing[t]

            can_commit_any = False
            for t in range(s._cfg_max_threads):
                if resp.head_ready_per_thread[t]:
                    can_commit_any = True
            resp.can_commit = can_commit_any

            # Read head for requested thread
            if tid < s._cfg_max_threads and s._state_count[tid] > 0:
                max_e = s._state_max_entries[tid]
                lp = s._state_head_ptr[tid]
                if max_e > 0:
                    lp = lp % max_e
                phys_idx = s._phys_index(tid, lp)
                entry = s._state_rob_entries[phys_idx]
                s._fill_head_inst(resp.head_inst, entry)
                resp.head_valid = True
                resp.head_ready = entry.can_commit

            return resp

        s.rob_read_head = CalleeIfcCL(
            method=_rob_read_head_method,
            rdy=lambda: True,
            Type=ROBReadHeadResp,
        )

        # ------------------------------------------------------------------
        # rob_find — combinational read, always ready
        # ------------------------------------------------------------------

        def _rob_find_method(req):
            # cl_check: allow=R32
            resp = ROBFindResp()
            tid = req.tid
            # P1 (plan-set 2026-09-05): identity match on the ROB slot index
            # (req.rob_idx); req.seqnum stays a diagnostic payload.
            target = req.rob_idx
            if tid < s._cfg_max_threads:
                cnt = s._state_count[tid]
                for i in range(s._cfg_rob_size):
                    if i >= cnt:
                        break
                    max_e = s._state_max_entries[tid]
                    lp = s._state_head_ptr[tid] + i
                    if max_e > 0:
                        lp = lp % max_e
                    phys_idx = s._phys_index(tid, lp)
                    entry = s._state_rob_entries[phys_idx]
                    if entry.rob_idx == target:
                        s._fill_head_inst(resp.inst, entry)
                        resp.found = True
                        break
            return resp

        s.rob_find = CalleeIfcCL(
            method=_rob_find_method,
            rdy=lambda: True,
            Type=ROBFindResp,
        )

        # ------------------------------------------------------------------
        # rob_retire — state mutation, buffered
        # ------------------------------------------------------------------

        def _rob_retire_method(req):
            # cl_check: allow=R32
            resp = ROBRetireResp()
            tid = req.tid
            limit = min(req.count, s._cfg_commit_width)
            retired = 0
            vhead = s._state_head_ptr[tid] if tid < s._cfg_max_threads else 0
            vcount = s._state_count[tid] if tid < s._cfg_max_threads else 0
            for i in range(s._cfg_commit_width):
                if retired >= limit:
                    break
                if vcount == 0:
                    break
                max_e = (
                    s._state_max_entries[tid]
                    if tid < s._cfg_max_threads
                    else 1
                )
                lp = vhead
                if max_e > 0:
                    lp = vhead % max_e
                phys_idx = s._phys_index(tid, lp)
                entry = s._state_rob_entries[phys_idx]
                if not entry.can_commit:
                    break
                # squashed_only drain: never consume a non-squashed entry.
                # Non-squashed can_commit entries are retired only by commit's
                # normal per-instruction path (count=1), which performs full
                # accounting (last_cmt + commit_set_req -> arch_map).
                if req.squashed_only and not entry.is_squashed:
                    break
                # Revision 6j (USER-AUTHORIZED): gate the squashed_only drain on
                # `reclaimed` — a squashed entry whose dests have NOT yet been
                # reclaimed by the free-on-complete walk must stay in the ROB
                # (else it retires before the walk's free_ptr reaches it, the
                # dests leak, and the FreeList exhausts → pipeline stall).
                # Squashed entries drain only after the walk reclaims them.
                if (
                    req.squashed_only
                    and entry.is_squashed
                    and not entry.reclaimed
                ):
                    break
                if max_e > 0:
                    vhead = (vhead + 1) % max_e
                vcount -= 1
                retired += 1
            resp.ack = True
            resp.count_actual = retired
            s._pending_retire_req = req
            return resp

        s.rob_retire = CalleeIfcCL(
            method=_rob_retire_method,
            rdy=lambda: s._pending_retire_req is None,
            Type=ROBRetireResp,
        )

        # ------------------------------------------------------------------
        # rob_squash — state mutation, buffered
        # ------------------------------------------------------------------

        def _rob_squash_method(req):
            # cl_check: allow=R32
            resp = ROBSquashResp()
            tid = req.tid
            resp.ack = True
            if tid < s._cfg_max_threads and s._state_count[tid] == 0:
                resp.done[tid] = True
            # Capture tail at squash time for Phase 3 walk boundary.
            # The walk may start cycles later, by which point new
            # instructions (seqnum > SQ) have been inserted at the tail.
            # Without this snapshot, the walk would process those new
            # entries as if they were squashed, incorrectly freeing
            # their phys regs (root cause of P208 premature free).
            # Merged into the squash request buffer as (req, tail):
            # R20 — rob_squash must not write a second pending var
            # without a matching rdy() availability guard.
            tail = 0
            if tid < s._cfg_max_threads:
                tail = s._state_tail_ptr[tid]
            s._pending_squash_req = (req, tail)
            return resp

        s.rob_squash = CalleeIfcCL(
            method=_rob_squash_method,
            rdy=lambda: s._pending_squash_req is None,
            Type=ROBSquashResp,
        )

        # ------------------------------------------------------------------
        # rob_clear_can_commit — state mutation, buffered
        # ------------------------------------------------------------------

        def _rob_clear_can_commit_method(req):
            # cl_check: allow=R32
            resp = ROBClearCanCommitResp()
            resp.ack = True
            s._pending_clear_can_commit_req = req
            return resp

        s.rob_clear_can_commit = CalleeIfcCL(
            method=_rob_clear_can_commit_method,
            rdy=lambda: s._pending_clear_can_commit_req is None,
            Type=ROBClearCanCommitResp,
        )

        # ------------------------------------------------------------------
        # rob_ckpt_save -- Spec §1.5, ADR 0005: Checkpoint save metadata
        # ------------------------------------------------------------------

        def _rob_ckpt_save_method(req):
            """Buffer checkpoint save metadata for @update_ff (spec §1.5).

            On save, ``ckpt_seqnum[tid] = seqnum`` and
            ``ckpt_slot_index[tid] = tail_ptr[tid]`` (slot where the
            trigger will be inserted; pre-rename capture per ADR 0005 §8).
            """
            # cl_check: allow=R32
            resp = ROBCkptSaveResp()
            resp.ack = True
            s._pending_ckpt_save_req = req
            return resp

        s.rob_ckpt_save = CalleeIfcCL(
            method=_rob_ckpt_save_method,
            rdy=lambda: s._pending_ckpt_save_req is None,
            Type=ROBCkptSaveResp,
        )

        # ------------------------------------------------------------------
        # rob_ckpt_restore -- Spec §1.5, ADR 0005: Checkpoint restore metadata
        # ------------------------------------------------------------------

        def _rob_ckpt_restore_method(req):
            """Buffer checkpoint restore metadata for @update_ff (spec §1.5).

            On restore, ``ckpt_seqnum[tid] = seqnum`` and
            ``ckpt_slot_index[tid]`` is recomputed by scanning from head
            for the first entry with ``seqnum > seqnum`` (oldest surviving
            entry, matching Phase 2 walk start per spec §3.6.1).
            """
            # cl_check: allow=R32
            resp = ROBCkptRestoreResp()
            resp.ack = True
            s._pending_ckpt_restore_req = req
            return resp

        s.rob_ckpt_restore = CalleeIfcCL(
            method=_rob_ckpt_restore_method,
            rdy=lambda: s._pending_ckpt_restore_req is None,
            Type=ROBCkptRestoreResp,
        )

        # ------------------------------------------------------------------
        # rob_wb_update -- Spec Section 3.3: WB Update
        # ------------------------------------------------------------------

        def _rob_wb_update_method(req):
            """Buffer WB update for @update_once (spec Section 3.3)."""
            s._pending_wb_update = req

        s.rob_wb_update = CalleeIfcCL(
            method=_rob_wb_update_method,
            rdy=lambda: s._pending_wb_update is None,
            Type=None,
        )

        # rob_set_end_of_bb — ADR 0016 site (c): buffered write of a ROB
        # entry's end_of_bb bit. Uses the same buffered-request +
        # @update_ff mutation pattern as rob_wb_update, but is scoped to
        # only the end_of_bb flag (no can_commit/result side effects).
        # A taken BTB-missed cond marks itself block-end here.
        # P1 (plan-set 2026-09-05): keyed by (tid, rob_idx) — the ROB slot
        # index assigned at insert — instead of by seqnum.
        def _rob_set_end_of_bb_method(tid, rob_idx):
            s._pending_set_end_of_bb = (tid, rob_idx, True)

        def _rob_set_end_of_bb_rdy():
            return s._pending_set_end_of_bb is None

        s.rob_set_end_of_bb = CalleeIfcCL(
            method=_rob_set_end_of_bb_method,
            rdy=_rob_set_end_of_bb_rdy,
            Type=None,
        )

        # ------------------------------------------------------------------
        # rob_squash_walk -- Spec Section 3.6: 3-Phase Forward Replay (ADR 0005)
        #
        # Phase 2 (forward replay): ckpt_seqnum < seqnum <= SQ, oldest->youngest
        # Phase 3 (free collection): seqnum > SQ, youngest->oldest (default)
        # Both proceed simultaneously at CL (Pure Pending-Process Pattern).
        # cmt_fip_full stalls Phase 3 only; Phase 2 is NOT FIP-limited.
        # ------------------------------------------------------------------

        def _rob_squash_walk_method(req):
            """Process squash recovery walk (spec Section 3.6, ADR 0005).

            Two simultaneous walks over disjoint entry regions:
              Phase 2 (replay): ckpt_seqnum < seqnum <= SQ, oldest->youngest
              Phase 3 (free):   seqnum > SQ, youngest->oldest
            Beats [0..N2-1] from Phase 2, [N2..N2+N3-1] from Phase 3.
            """
            resp = s._pre_walk_resp
            tid = req.rob_squash_walk_thread

            # Reset response fields
            for i in range(s._cfg_squash_width):
                resp.rob_squash_walk_valid[i] = False
                resp.rob_squash_walk_seqnum[i] = 0
                resp.rob_squash_walk_num_dests[i] = 0
            resp.rob_replay_walk_done = False
            resp.rob_free_walk_done = False
            resp.rob_squash_walk_abort = False

            if tid >= s._cfg_max_threads:
                s._pending_replay_walk = [req, 0, False, True, False]
                s._pending_free_walk = [req, 0, False, True, False]
                resp.rob_replay_walk_done = True
                resp.rob_free_walk_done = True
                return resp

            SQ = req.rob_squash_walk_start_seqnum
            ckpt_seqnum = req.rob_squash_walk_ckpt_seqnum
            abort = False

            if req.rob_squash_walk_req:
                # New walk request — SQ and ckpt_seqnum are saved in the
                # pending entry (not _next_*) because up_rob's state→next
                # copy would clobber _next_walk_sq before up_rob_ff commits.
                # The bridge sends start_seqnum=0 on continue reqs, so
                # continue walks read from _state_walk_sq (committed from
                # the pending entry by up_rob_ff).

                if os.environ.get("BGE_DEBUG"):
                    print(
                        f"[WALK_NEW] tid={tid} SQ={SQ} ckpt={ckpt_seqnum} "
                        f"head={s._state_head_ptr[tid]} tail={s._state_tail_ptr[tid]} "
                        f"count={s._state_count[tid]} walk_tail={s._state_walk_tail[tid]}",
                        flush=True,
                    )

                # New walk request
                if (
                    s._state_replay_walk_in_progress[tid]
                    or s._state_free_walk_in_progress[tid]
                ):
                    abort = True
                    resp.rob_squash_walk_abort = True

                # Empty-ROB fast path (spec Section 3.6, M3)
                if s._state_count[tid] == 0:
                    resp.rob_replay_walk_done = True
                    resp.rob_free_walk_done = True
                    s._pending_replay_walk = [
                        req,
                        0,
                        False,
                        True,
                        abort,
                        SQ,
                        ckpt_seqnum,
                        s._state_tail_ptr[tid],
                    ]
                    s._pending_free_walk = [
                        req,
                        0,
                        False,
                        True,
                        abort,
                        SQ,
                        ckpt_seqnum,
                        s._state_tail_ptr[tid],
                    ]
                    return resp

                max_e = s._state_max_entries[tid]

                # Phase 2 start: scan from head for first entry with
                # seqnum > ckpt_seqnum (oldest surviving entry)
                replay_ptr = s._state_head_ptr[tid]
                replay_start_found = False
                for i in range(s._cfg_rob_size):
                    if i >= s._state_count[tid]:
                        break
                    lp = s._state_head_ptr[tid] + i
                    if max_e > 0:
                        lp = lp % max_e
                    phys_idx = s._phys_index(tid, lp)
                    entry = s._state_rob_entries[phys_idx]
                    if entry.seqnum > ckpt_seqnum:
                        replay_ptr = lp
                        replay_start_found = True
                        break

                # Phase 3 start: youngest entry (tail - 1)
                tail = s._state_tail_ptr[tid]
                if max_e > 0:
                    free_ptr = (tail - 1) % max_e
                else:
                    free_ptr = 0

                if abort:
                    # Abort cycle: re-initialize pointers, no beats
                    s._pending_replay_walk = [
                        req,
                        replay_ptr,
                        True,
                        False,
                        abort,
                        SQ,
                        ckpt_seqnum,
                        s._state_tail_ptr[tid],
                    ]
                    s._pending_free_walk = [
                        req,
                        free_ptr,
                        True,
                        False,
                        abort,
                        SQ,
                        ckpt_seqnum,
                        s._state_tail_ptr[tid],
                    ]
                    return resp

                # Produce beats for both phases
                replay_done = not replay_start_found
                # Revision 6j: free_done is determined by the free-on-complete
                # scan below (any in-range && !reclaimed entry), NOT the
                # canonical `free_ptr entry.seqnum <= SQ` check — that check
                # can spuriously report done when the physical free_ptr slot
                # happens to hold an old entry (ring wrap), which strands the
                # squashed entries and stalls the pipeline.
                free_done = False
                if s._state_count[tid] == 0:
                    free_done = True

                beat_idx = 0

                # Phase 2 beats (oldest->youngest, NOT FIP-limited)
                _walk_tail = s._state_tail_ptr[tid]
                for i in range(s._cfg_squash_width):
                    if replay_done:
                        break
                    # Stop if we've reached tail (all valid entries processed)
                    if replay_ptr == _walk_tail:
                        replay_done = True
                        break
                    phys_idx = s._phys_index(tid, replay_ptr)
                    entry = s._state_rob_entries[phys_idx]
                    if entry.seqnum > SQ:
                        replay_done = True
                        break
                    # Skip entries already squashed by a previous squash —
                    # their mappings are already reverted and dest regs
                    # already freed. Re-processing causes double-free.
                    if entry.is_squashed:
                        if max_e > 0:
                            replay_ptr = (replay_ptr + 1) % max_e
                        else:
                            replay_ptr = 0
                        continue
                    resp.rob_squash_walk_valid[beat_idx] = True
                    resp.rob_squash_walk_seqnum[beat_idx] = entry.seqnum
                    resp.rob_squash_walk_num_dests[beat_idx] = entry.num_dests
                    for d in range(s._cfg_max_dest_regs):
                        resp.rob_squash_walk_arch_reg[beat_idx][d] = (
                            entry.flat_dest_reg[d]
                        )
                        resp.rob_squash_walk_allocated_new[beat_idx][d] = (
                            entry.allocated_new[d]
                        )
                        resp.rob_squash_walk_new_phys_reg[beat_idx][d] = (
                            entry.phys_dest_reg[d]
                        )
                    beat_idx += 1
                    if max_e > 0:
                        replay_ptr = (replay_ptr + 1) % max_e
                    else:
                        replay_ptr = 0

                # Phase 3 beats (youngest->oldest, FIP-limited).  Revision 6j
                # (USER-AUTHORIZED): apply the 6i free-on-complete logic to the
                # NEW-walk path too — same range-membership + can_commit gate,
                # and set `reclaimed` on every processed entry (the CONTINUE
                # path already does; without it free_done's full-ROB scan hangs
                # ~30 cycles per squash).
                fip_stall = req.cmt_fip_full  # ADR 0002 (stalls Phase 3 only)
                if not fip_stall:
                    for i in range(s._cfg_squash_width):
                        if free_done:
                            break
                        if beat_idx >= s._cfg_squash_width:
                            break
                        phys_idx = s._phys_index(tid, free_ptr)
                        entry = s._state_rob_entries[phys_idx]
                        # Ledger membership: entry in some live (bound, tail].
                        # R5: on the NEW-walk path (req=True) the ledger may
                        # not yet include this squash (up_rob_ff commits the
                        # range the cycle after the request, while O3Control
                        # fires the NEW walk same-cycle).  Treat the current
                        # squash's coverage (seqnum > SQ) as in-range directly;
                        # the ledger handles prior + later squashes.
                        _in_range = False
                        if req.rob_squash_walk_req and entry.seqnum > SQ:
                            _in_range = True
                        else:
                            _in_range = _in_squash_range(tid, entry.seqnum)
                        # Stop if we've reached the ROB head (oldest entry).
                        is_at_head = free_ptr == s._state_head_ptr[tid]
                        # Free-on-complete: only a WB'd (can_commit) and
                        # not-yet-reclaimed in-range entry is processed now.
                        # R19/R15: the reclaim bit is read through
                        # _is_reclaimed so this cycle's own buffered stamps are
                        # visible to this very scan.
                        if (
                            _in_range
                            and entry.can_commit
                            and not _is_reclaimed(tid, entry.rob_idx)
                        ):
                            resp.rob_squash_walk_valid[beat_idx] = True
                            resp.rob_squash_walk_seqnum[beat_idx] = (
                                entry.seqnum
                            )
                            resp.rob_squash_walk_num_dests[beat_idx] = (
                                entry.num_dests
                            )
                            for d in range(s._cfg_max_dest_regs):
                                resp.rob_squash_walk_arch_reg[beat_idx][d] = (
                                    entry.flat_dest_reg[d]
                                )
                                resp.rob_squash_walk_allocated_new[beat_idx][
                                    d
                                ] = entry.allocated_new[d]
                                resp.rob_squash_walk_new_phys_reg[beat_idx][
                                    d
                                ] = entry.phys_dest_reg[d]
                            # ANALYZER-DIAG (env-gated): log Phase-3 free beats
                            # for the double-free victim phys reg.
                            if os.environ.get("DF_TRACE_P175"):
                                s._df_cycle = s._df_cycle + 1  # cl_check: allow=R19 diag-only (DF_TRACE_P175), also written in up_rob_ff
                                s._df_simcycle = s._df_simcycle + 1  # cl_check: allow=R19 diag-only (DF_TRACE_P175), also written in up_rob_ff
                                for _d in range(s._cfg_max_dest_regs):
                                    if _d >= entry.num_dests:
                                        break
                                    if (
                                        entry.phys_dest_reg[_d].flat_index
                                        == 175
                                    ):
                                        print(
                                            f"[ROB_FWALK] cyc={s._df_simcycle} P175 beat sn={entry.seqnum} "
                                            f"is_sq={entry.is_squashed} "
                                            f"sq_seq={entry.squash_seq} "
                                            f"SQ={SQ} free_ptr={free_ptr} "
                                            f"head={s._state_head_ptr[tid]} "
                                            f"rob_status={s._state_rob_status[tid]} "
                                            f"done_sq={s._state_done_squashing[tid]} "
                                            f"fw_inprog={s._state_free_walk_in_progress[tid]} "
                                            f"abort={resp.rob_squash_walk_abort} "
                                            f"new_req={req.rob_squash_walk_req}",
                                            flush=True,
                                        )
                            # Mark reclaimed (free-once across ranges) via the
                            # pending buffer — up_rob_ff applies it to the
                            # entry (R19: callee methods write pending_* only).
                            _mark_reclaimed(tid, entry.rob_idx)
                            beat_idx += 1
                        if is_at_head:
                            break
                        if max_e > 0:
                            free_ptr = (free_ptr - 1) % max_e
                        else:
                            free_ptr = 0
                    # free_done: True iff no in-range && !reclaimed entry
                    # remains anywhere in the ROB (retirement-proof: with the
                    # squashed_only-reclaimed gate, squashed entries can't
                    # retire before reclaim, so the scan is correct).
                    if not free_done:
                        _any_pending = False
                        _cnt = s._state_count[tid]
                        _max_e = s._state_max_entries[tid]
                        for _j in range(s._cfg_rob_size):
                            if _j >= _cnt:
                                break
                            _lp = s._state_head_ptr[tid] + _j
                            if _max_e > 0:
                                _lp = _lp % _max_e
                            _pe = s._state_rob_entries[s._phys_index(tid, _lp)]
                            # 6j: an in-range && !reclaimed entry counts as
                            # pending regardless of is_squashed (Phase 2 stamp
                            # timing-independent).  NEW-walk path also counts
                            # entries covered by the current squash (seqnum >
                            # SQ) before the ledger commits it.  Reclaim read
                            # via _is_reclaimed (this cycle's stamps included).
                            if _is_reclaimed(tid, _pe.rob_idx):
                                continue
                            if req.rob_squash_walk_req and _pe.seqnum > SQ:
                                _any_pending = True
                                break
                            if _in_squash_range(tid, _pe.seqnum):
                                _any_pending = True
                                break
                        free_done = not _any_pending

                resp.rob_replay_walk_done = replay_done
                resp.rob_free_walk_done = free_done

                if os.environ.get("BGE_DEBUG"):
                    print(
                        f"[WALK_NEW_END] tid={tid} replay_done={replay_done} "
                        f"free_done={free_done} beat_idx={beat_idx} "
                        f"replay_ptr={replay_ptr} free_ptr={free_ptr}",
                        flush=True,
                    )

                s._pending_replay_walk = [
                    req,
                    replay_ptr,
                    not replay_done,
                    replay_done,
                    abort,
                    SQ,
                    ckpt_seqnum,
                    s._state_tail_ptr[tid],
                ]
                s._pending_free_walk = [
                    req,
                    free_ptr,
                    not free_done,
                    free_done,
                    abort,
                    SQ,
                    ckpt_seqnum,
                    s._state_tail_ptr[tid],
                ]
                return resp

            elif (
                s._state_replay_walk_in_progress[tid]
                or s._state_free_walk_in_progress[tid]
            ):
                # Continue active walk(s) — use saved SQ and ckpt_seqnum
                # from the original new-walk request (the bridge sends
                # start_seqnum=0 on continue requests).
                SQ = s._state_walk_sq[tid]
                ckpt_seqnum = s._state_walk_ckpt_seqnum[tid]
                max_e = s._state_max_entries[tid]
                replay_ptr = s._state_replay_walk_ptr[tid]
                free_ptr = s._state_free_walk_ptr[tid]
                replay_done = not s._state_replay_walk_in_progress[tid]
                free_done = not s._state_free_walk_in_progress[tid]

                if os.environ.get("BGE_DEBUG"):
                    print(
                        f"[WALK_CONT] tid={tid} SQ={SQ} ckpt={ckpt_seqnum} "
                        f"head={s._state_head_ptr[tid]} tail={s._state_tail_ptr[tid]} "
                        f"replay_ptr={replay_ptr} free_ptr={free_ptr} "
                        f"replay_done={replay_done} free_done={free_done} "
                        f"fip_stall={req.cmt_fip_full}",
                        flush=True,
                    )

                # cmt_fip_full stalls Phase 3 only (ADR 0002)
                fip_stall = req.cmt_fip_full

                beat_idx = 0

                # Phase 2 beats (NOT FIP-limited)
                _walk_tail = s._state_walk_tail[tid]
                for i in range(s._cfg_squash_width):
                    if replay_done:
                        break
                    # Stop if we've reached the saved tail (all entries that
                    # existed at squash time have been processed)
                    if replay_ptr == _walk_tail:
                        replay_done = True
                        break
                    phys_idx = s._phys_index(tid, replay_ptr)
                    entry = s._state_rob_entries[phys_idx]
                    if entry.seqnum > SQ:
                        replay_done = True
                        break
                    # Skip entries already squashed by a previous squash.
                    if entry.is_squashed:
                        if max_e > 0:
                            replay_ptr = (replay_ptr + 1) % max_e
                        else:
                            replay_ptr = 0
                        continue
                    resp.rob_squash_walk_valid[beat_idx] = True
                    resp.rob_squash_walk_seqnum[beat_idx] = entry.seqnum
                    resp.rob_squash_walk_num_dests[beat_idx] = entry.num_dests
                    for d in range(s._cfg_max_dest_regs):
                        resp.rob_squash_walk_arch_reg[beat_idx][d] = (
                            entry.flat_dest_reg[d]
                        )
                        resp.rob_squash_walk_allocated_new[beat_idx][d] = (
                            entry.allocated_new[d]
                        )
                        resp.rob_squash_walk_new_phys_reg[beat_idx][d] = (
                            entry.phys_dest_reg[d]
                        )
                    beat_idx += 1
                    if max_e > 0:
                        replay_ptr = (replay_ptr + 1) % max_e
                    else:
                        replay_ptr = 0

                # Phase 3 beats (FIP-limited).  Revision 6i (USER-AUTHORIZED
                # FINAL): continuous free-on-complete — a squashed entry is
                # reclaimed exactly once, when it is (1) in a squash range
                # (range-list), (2) WB'd (can_commit), and (3) not yet
                # reclaimed.  The per-entry reclaimed bit guarantees free-once
                # across overlapping/subsumed ranges (no re-free → no
                # double-free); out-of-order WB is handled because the walk
                # retries each cycle and only frees can_commit entries.
                # free_done is True only when NO in-range, not-yet-reclaimed
                # entry remains (whether or not it is can_commit yet) — the
                # walk stays alive (O3Control keeps calling) until every
                # squashed entry has been reclaimed exactly once.
                if not fip_stall:
                    for i in range(s._cfg_squash_width):
                        if free_done:
                            break
                        if beat_idx >= s._cfg_squash_width:
                            break
                        phys_idx = s._phys_index(tid, free_ptr)
                        entry = s._state_rob_entries[phys_idx]
                        # Ledger membership: entry in some live (bound, tail].
                        _in_range = _in_squash_range(tid, entry.seqnum)
                        # Stop if we've reached the ROB head (oldest entry).
                        is_at_head = free_ptr == s._state_head_ptr[tid]
                        # Free-on-complete: only a WB'd (can_commit) and
                        # not-yet-reclaimed in-range entry is processed now.
                        # R19/R15: the reclaim bit is read through
                        # _is_reclaimed so this cycle's own buffered stamps are
                        # visible to this very scan.
                        if (
                            _in_range
                            and entry.can_commit
                            and not _is_reclaimed(tid, entry.rob_idx)
                        ):
                            resp.rob_squash_walk_valid[beat_idx] = True
                            resp.rob_squash_walk_seqnum[beat_idx] = (
                                entry.seqnum
                            )
                            resp.rob_squash_walk_num_dests[beat_idx] = (
                                entry.num_dests
                            )
                            for d in range(s._cfg_max_dest_regs):
                                resp.rob_squash_walk_arch_reg[beat_idx][d] = (
                                    entry.flat_dest_reg[d]
                                )
                                resp.rob_squash_walk_allocated_new[beat_idx][
                                    d
                                ] = entry.allocated_new[d]
                                resp.rob_squash_walk_new_phys_reg[beat_idx][
                                    d
                                ] = entry.phys_dest_reg[d]
                            # Mark reclaimed (a later cycle / another range
                            # must never re-free this entry) via the pending
                            # buffer — up_rob_ff applies it (R19/R15).
                            _mark_reclaimed(tid, entry.rob_idx)
                            beat_idx += 1
                        if is_at_head:
                            break
                        if max_e > 0:
                            free_ptr = (free_ptr - 1) % max_e
                        else:
                            free_ptr = 0
                    # free_done: True iff no in-range && !reclaimed entry
                    # remains anywhere in the ROB.
                    if not free_done:
                        _any_pending = False
                        _cnt = s._state_count[tid]
                        _max_e = s._state_max_entries[tid]
                        for _j in range(s._cfg_rob_size):
                            if _j >= _cnt:
                                break
                            _lp = s._state_head_ptr[tid] + _j
                            if _max_e > 0:
                                _lp = _lp % _max_e
                            _pe = s._state_rob_entries[s._phys_index(tid, _lp)]
                            # 6j: an in-range && !reclaimed entry counts as
                            # pending regardless of is_squashed (Phase 2 stamp
                            # timing-independent).  Reclaim read via
                            # _is_reclaimed (this cycle's stamps included).
                            if _is_reclaimed(tid, _pe.rob_idx):
                                continue
                            if _in_squash_range(tid, _pe.seqnum):
                                _any_pending = True
                                break
                        free_done = not _any_pending

                resp.rob_replay_walk_done = replay_done
                resp.rob_free_walk_done = free_done

                s._pending_replay_walk = [
                    req,
                    replay_ptr,
                    not replay_done,
                    replay_done,
                    False,
                    s._state_walk_sq[tid],
                    s._state_walk_ckpt_seqnum[tid],
                    s._state_walk_tail[tid],
                ]
                s._pending_free_walk = [
                    req,
                    free_ptr,
                    not free_done,
                    free_done,
                    False,
                    s._state_walk_sq[tid],
                    s._state_walk_ckpt_seqnum[tid],
                    s._state_walk_tail[tid],
                ]
                return resp

            else:
                # No active walk and no new request
                resp.rob_replay_walk_done = True
                resp.rob_free_walk_done = True
                s._pending_replay_walk = [
                    req,
                    0,
                    False,
                    True,
                    False,
                    s._state_walk_sq[tid],
                    s._state_walk_ckpt_seqnum[tid],
                    s._state_walk_tail[tid],
                ]
                s._pending_free_walk = [
                    req,
                    0,
                    False,
                    True,
                    False,
                    s._state_walk_sq[tid],
                    s._state_walk_ckpt_seqnum[tid],
                    s._state_walk_tail[tid],
                ]
                return resp

        s.rob_squash_walk = CalleeIfcCL(
            method=_rob_squash_walk_method,
            rdy=lambda: (
                s._pending_replay_walk is None
                and s._pending_free_walk is None
                # R20: the walk buffers Phase-3 reclaim stamps into
                # _pending_reclaim_entries (count tracked by
                # _pending_reclaim_count); the rdy guard covers both that
                # buffer's slots and its occupancy, so a full buffer
                # back-pressures the walk instead of silently dropping a
                # stamp.  up_rob_ff drains it every cycle, so this is a
                # structural guard, not a steady-state stall source.
                and s._pending_reclaim_count < s._cfg_squash_width
                and s._pending_reclaim_entries is not None
            ),
            Type=RenameROBSquashWalkResp,
        )

        # ------------------------------------------------------------------
        # ADR 0034 §2/§6: rob_sre_query — combinational read of the SRE
        # list. Always ready (no gating). The IQ parent calls this each
        # cycle to refresh its shadow for the issue-time squash check.
        # Returns a list-of-list (per-thread, per-SRE) of
        # {state, boundary} dicts (deep copy, read-only).
        # ------------------------------------------------------------------
        def _rob_sre_query_method():
            shadow = [None] * s._cfg_max_threads
            for t in range(s._cfg_max_threads):
                row = [None] * s._cfg_num_sres
                for sid in range(s._cfg_num_sres):
                    sre = s._state_sre_list[t][sid]
                    row[sid] = {
                        "state": sre["state"],
                        "boundary": sre["boundary"],
                    }
                shadow[t] = row
            return shadow

        s.rob_sre_query = CalleeIfcCL(
            method=_rob_sre_query_method,
            rdy=lambda: True,
        )

        # ==================================================================
        # Layer 4: @update_once -- dispatch pending operations
        # ==================================================================

        @update_once
        def up_rob():
            """Copy state_* -> next_* (Layer 4, spec Section 4.2).

            In this CL model, pending operations are processed directly
            in @update_ff (up_rob_ff) for 1-cycle latency, matching the
            FreeListCL pattern. The @update_once block mirrors
            state -> next for the 5-layer pattern structure.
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
                s._next_replay_walk_in_progress[tid] = (
                    s._state_replay_walk_in_progress[tid]
                )
                s._next_free_walk_in_progress[tid] = (
                    s._state_free_walk_in_progress[tid]
                )
                s._next_replay_walk_ptr[tid] = s._state_replay_walk_ptr[tid]
                s._next_free_walk_ptr[tid] = s._state_free_walk_ptr[tid]
                # Note: _next_walk_sq/_next_walk_ckpt_seqnum are NOT copied
                # from _state_* here — they are saved in the pending entry
                # by the walk method and committed by up_rob_ff directly.
                s._next_ckpt_seqnum[tid] = s._state_ckpt_seqnum[tid]
                s._next_ckpt_slot_index[tid] = s._state_ckpt_slot_index[tid]
                s._next_ckpt_save_seqnum[tid] = s._state_ckpt_save_seqnum[tid]
                s._next_ckpt_restore_seqnum[tid] = (
                    s._state_ckpt_restore_seqnum[tid]
                )
                s._next_entries_changed[tid] = False
            # ROB-2: shallow list copy — outer lists must be independent so that
            # `_next_rob_entries[i] = new_entry` does not write through to
            # `_state_rob_entries[i]`. Inner ROBEntry objects are shared, which
            # is safe because @update_ff mutates _state_rob_entries entries
            # directly (not via _next_rob_entries).
            s._next_rob_entries = list(s._state_rob_entries)

            # ADR 0034 §2: mirror SRE state -> next.
            for tid in range(s._cfg_max_threads):
                for sid in range(s._cfg_num_sres):
                    src = s._state_sre_list[tid][sid]
                    dst = s._next_sre_list[tid][sid]
                    dst["state"] = src["state"]
                    dst["oldest"] = src["oldest"]
                    dst["youngest"] = src["youngest"]
                    dst["boundary"] = src["boundary"]
                s._next_dispatching_sre_id[tid] = s._state_dispatching_sre_id[
                    tid
                ]
                s._next_committed_seqnum[tid] = s._state_committed_seqnum[tid]

        s.up_rob = up_rob

        # ------------------------------------------------------------------
        # ANALYZER-DIAG (env-gated, TRACE_D2R): range-insert trace dump.
        # MOVED out of up_rob_ff (@update_ff may not call print — R_FV08) to a
        # legal @update_once context, the fv-sq up_once_diag_sq_dump precedent.
        # up_rob_ff runs before @update_once in the CL schedule, so this
        # observes the payload it latched this cycle; the emitted text is
        # unchanged.
        # ------------------------------------------------------------------

        @update_once
        def up_once_diag_range_trace():
            if os.environ.get("TRACE_D2R"):
                if s._next_diag_range_valid:
                    print(
                        f"[ROB_RANGE] cyc_sq bound={s._state_diag_range_bound} "
                        f"count={s._state_diag_range_cnt} "
                        f"tail_ptr={s._state_diag_range_tailptr} "
                        f"squash_tail={s._state_diag_range_squash_tail} "
                        f"tail_seq={s._state_diag_range_tail_seq} "
                        f"occ={s._state_diag_range_occ}",
                        flush=True,
                    )
                    s._next_diag_range_valid = False

        s.up_once_diag_range_trace = up_once_diag_range_trace

        @update_once
        def up_once_diag_stamp_trace():
            if os.environ.get("DF_TRACE_P175"):
                if s._next_diag_stamp_valid:
                    print(
                        f"[ROB_STAMP] cyc={s._state_diag_stamp_cyc} "
                        f"P175 stamp sn={s._state_diag_stamp_seq} "
                        f"was_sq={s._state_diag_stamp_was_sq} "
                        f"sq_seq={s._state_diag_stamp_sq_seq} "
                        f"cur_sq={s._state_diag_stamp_cur_sq} "
                        f"done_sq={s._state_diag_stamp_done_sq}",
                        flush=True,
                    )
                    s._next_diag_stamp_valid = False

        s.up_once_diag_stamp_trace = up_once_diag_stamp_trace

        # ==================================================================
        # Layer 5: @update_ff -- process pending -> state / reset
        # ==================================================================

        @update_ff
        def up_rob_ff():
            """Process pending operations -> state or reset (spec 4.2/6.3).

            Processes pending in priority order:
              1. Squash recovery walks (commit replay + free walk state)
              2. Checkpoint metadata (save/restore updates ckpt_seqnum)
              3. Initiate squash (from pending_commit_req)
              4. Squash invalidation walk (mark entries)
              5. WB updates (discard if squashed)
              6. Insert (allocate at tail, store allocated_new)
              7. Retire (advance head)
              8. Clear can_commit (clear head)
            All writes go to state_*. Pending cleared after processing.
            """
            if s.reset:
                s._state_head_ptr = [0] * s._cfg_max_threads
                s._state_tail_ptr = [0] * s._cfg_max_threads
                s._state_count = [0] * s._cfg_max_threads
                s._state_max_entries = _make_max_entries()
                s._state_youngest_seqnum = [0] * s._cfg_max_threads
                s._state_rob_status = [0] * s._cfg_max_threads
                s._state_done_squashing = [True] * s._cfg_max_threads
                s._state_squashed_seqnum = [0] * s._cfg_max_threads
                s._state_squash_it = [0] * s._cfg_max_threads
                # ADR 0045 / spec §3.6.3: reset the bounded squash-range
                # ledger (R_FV04: element writes, no ListComp).
                s._state_squash_range_bound = _make_range_bound()
                s._state_squash_range_tail = _make_range_tail()
                s._state_squash_ranges_tail = [0] * s._cfg_max_threads
                s._state_replay_walk_in_progress = [False] * s._cfg_max_threads
                s._state_free_walk_in_progress = [False] * s._cfg_max_threads
                s._state_replay_walk_ptr = [0] * s._cfg_max_threads
                s._state_free_walk_ptr = [0] * s._cfg_max_threads
                s._state_walk_sq = [0] * s._cfg_max_threads
                s._state_walk_ckpt_seqnum = [0] * s._cfg_max_threads
                s._state_walk_tail = [0] * s._cfg_max_threads
                s._state_ckpt_seqnum = [0] * s._cfg_max_threads
                s._state_ckpt_slot_index = [0] * s._cfg_max_threads
                s._state_ckpt_save_seqnum = [0] * s._cfg_max_threads
                s._state_ckpt_restore_seqnum = [0] * s._cfg_max_threads
                s._state_rob_entries = _make_entry_list()
                s._state_entries_changed = [False] * s._cfg_max_threads
                # ADR 0040 §4: reset the shared per-thread fault slot (R_FV04:
                # element-wise factory call, shared with the construct init so
                # R17's exact-match check holds).
                s._state_fault_info = _make_fault_slot_list()
                # ADR 0034 §2: reset SRE state.
                s._state_sre_list = _make_sre_list()
                s._state_dispatching_sre_id = [-1] * s._cfg_max_threads
                s._state_committed_seqnum = [0] * s._cfg_max_threads
                s._pending_sre_updates = [None] * (2 * s._cfg_insert_width)
                s._pending_sre_count = 0
                # Reset next_* variables (R17: every variable must be reset)
                s._next_head_ptr = [0] * s._cfg_max_threads
                s._next_tail_ptr = [0] * s._cfg_max_threads
                s._next_count = [0] * s._cfg_max_threads
                s._next_max_entries = _make_max_entries()
                s._next_youngest_seqnum = [0] * s._cfg_max_threads
                s._next_rob_status = [0] * s._cfg_max_threads
                s._next_done_squashing = [True] * s._cfg_max_threads
                s._next_squashed_seqnum = [0] * s._cfg_max_threads
                s._next_squash_it = [0] * s._cfg_max_threads
                s._next_replay_walk_in_progress = [False] * s._cfg_max_threads
                s._next_free_walk_in_progress = [False] * s._cfg_max_threads
                s._next_replay_walk_ptr = [0] * s._cfg_max_threads
                s._next_free_walk_ptr = [0] * s._cfg_max_threads
                s._next_walk_sq = [0] * s._cfg_max_threads
                s._next_walk_ckpt_seqnum = [0] * s._cfg_max_threads
                s._next_ckpt_seqnum = [0] * s._cfg_max_threads
                s._next_ckpt_slot_index = [0] * s._cfg_max_threads
                s._next_ckpt_save_seqnum = [0] * s._cfg_max_threads
                s._next_ckpt_restore_seqnum = [0] * s._cfg_max_threads
                s._next_rob_entries = _make_entry_list()
                s._next_entries_changed = [False] * s._cfg_max_threads
                # ADR 0034 §2: reset SRE next mirrors.
                s._next_sre_list = _make_sre_list()
                s._next_dispatching_sre_id = [-1] * s._cfg_max_threads
                s._next_committed_seqnum = [0] * s._cfg_max_threads
                # Clear pending buffers
                s._pending_insert_req = None
                s._pending_retire_req = None
                s._pending_squash_req = None
                s._pending_clear_can_commit_req = None
                s._pending_wb_update = None
                s._pending_replay_walk = None
                s._pending_free_walk = None
                s._pending_ckpt_save_req = None
                s._pending_ckpt_restore_req = None
                # R17: pending_set_end_of_bb and the reclaim buffer must be
                # reset to their construct initial values too.
                s._pending_set_end_of_bb = None
                s._pending_reclaim_entries = [None] * (
                    2 * s._cfg_squash_width
                )
                s._pending_reclaim_count = 0
                # ANALYZER-DIAG (env-gated, DF_TRACE_P175) cycle counters (R17).
                s._df_cycle = 0
                s._df_simcycle = 0
                # ANALYZER-DIAG (TRACE_D2R / DF_TRACE_P175) latched trace slots
                # (R17).
                s._state_diag_range_bound = 0
                s._state_diag_range_cnt = 0
                s._state_diag_range_tailptr = 0
                s._state_diag_range_squash_tail = 0
                s._state_diag_range_tail_seq = 0
                s._state_diag_range_occ = 0
                s._next_diag_range_valid = False
                s._state_diag_stamp_cyc = 0
                s._state_diag_stamp_seq = 0
                s._state_diag_stamp_was_sq = False
                s._state_diag_stamp_sq_seq = 0
                s._state_diag_stamp_cur_sq = 0
                s._state_diag_stamp_done_sq = False
                s._next_diag_stamp_valid = False
                s._state_perf_squashes = 0
                return

            # Clear entries_changed pulse (spec Section 1.6)
            for tid in range(s._cfg_max_threads):
                s._state_entries_changed[tid] = False

            # 1. Process squash recovery walks (spec Section 3.6, ADR 0005)
            if s._pending_replay_walk is not None:
                rreq = s._pending_replay_walk[0]
                rtid = rreq.rob_squash_walk_thread
                if rtid < s._cfg_max_threads:
                    s._state_replay_walk_ptr[rtid] = s._pending_replay_walk[1]
                    s._state_replay_walk_in_progress[rtid] = (
                        s._pending_replay_walk[2]
                    )
                    # Commit saved SQ/ckpt_seqnum/tail from pending entry (index 5/6/7).
                    s._state_walk_sq[rtid] = s._pending_replay_walk[5]
                    s._state_walk_ckpt_seqnum[rtid] = s._pending_replay_walk[6]
                    s._state_walk_tail[rtid] = s._pending_replay_walk[7]
                s._pending_replay_walk = None

            if s._pending_free_walk is not None:
                freq = s._pending_free_walk[0]
                ftid = freq.rob_squash_walk_thread
                if ftid < s._cfg_max_threads:
                    s._state_free_walk_ptr[ftid] = s._pending_free_walk[1]
                    s._state_free_walk_in_progress[ftid] = (
                        s._pending_free_walk[2]
                    )
                s._pending_free_walk = None

            # 1.5 R19/R15: apply the Phase-3 reclaim stamps the walk buffered
            # last cycle.  Placed here (before the retire block, item 7) so
            # this same @update_ff's retire gate sees the fresh bits — exactly
            # the visibility the original in-walk state write provided a cycle
            # earlier.  rob_idx is the P1 slot identity; the entry is located
            # by scanning the live window [head, head+count).
            for _rc in range(2 * s._cfg_squash_width):
                if _rc >= s._pending_reclaim_count:
                    break
                _rc_slot = s._pending_reclaim_entries[_rc]
                if _rc_slot is None:
                    continue
                _rc_tid = _rc_slot[0]
                _rc_idx = _rc_slot[1]
                if _rc_tid < s._cfg_max_threads:
                    _rc_cnt = s._state_count[_rc_tid]
                    _rc_max_e = s._state_max_entries[_rc_tid]
                    for _rj in range(s._cfg_rob_size):
                        if _rj >= _rc_cnt:
                            break
                        _rlp = s._state_head_ptr[_rc_tid] + _rj
                        if _rc_max_e > 0:
                            _rlp = _rlp % _rc_max_e
                        _rent = s._state_rob_entries[
                            s._phys_index(_rc_tid, _rlp)
                        ]
                        if _rent.rob_idx == _rc_idx:
                            _rent.reclaimed = True
                            break
            s._pending_reclaim_entries = [None] * (2 * s._cfg_squash_width)
            s._pending_reclaim_count = 0

            retire_req = s._pending_retire_req
            # squash request buffer holds (req, tail_at_squash_time) — the
            # tail snapshot is merged in so rob_squash writes only one
            # pending var (R20). Guard the unpack: the buffer is None when
            # idle.
            if s._pending_squash_req is not None:
                squash_req, squash_tail = s._pending_squash_req
            else:
                squash_req, squash_tail = None, 0
            clear_cc_req = s._pending_clear_can_commit_req

            # 2. Process checkpoint metadata (ADR 0005, Spec §1.5, §2.1, §3.6)
            # Save: ckpt_seqnum = trigger seqnum, ckpt_slot_index = tail_ptr
            # (slot where trigger will be inserted; pre-rename capture).
            if s._pending_ckpt_save_req is not None:
                sreq = s._pending_ckpt_save_req
                stid = sreq.tid
                if stid < s._cfg_max_threads:
                    s._state_ckpt_seqnum[stid] = sreq.seqnum
                    s._state_ckpt_save_seqnum[stid] = sreq.seqnum
                    max_e = s._state_max_entries[stid]
                    if max_e > 0:
                        s._state_ckpt_slot_index[stid] = (
                            s._state_tail_ptr[stid] % max_e
                        )
                    else:
                        s._state_ckpt_slot_index[stid] = 0
                s._pending_ckpt_save_req = None

            # Restore: ckpt_seqnum = restored seqnum; recompute
            # ckpt_slot_index by scanning from head for first entry with
            # seqnum > restore_seqnum (oldest surviving entry, matching
            # Phase 2 walk start per spec §3.6.1).  Fall back to head_ptr
            # if no such entry exists (empty ROB or all entries older).
            if s._pending_ckpt_restore_req is not None:
                rreq = s._pending_ckpt_restore_req
                rtid = rreq.tid
                if rtid < s._cfg_max_threads:
                    s._state_ckpt_seqnum[rtid] = rreq.seqnum
                    s._state_ckpt_restore_seqnum[rtid] = rreq.seqnum
                    new_slot = s._state_head_ptr[rtid]
                    cnt = s._state_count[rtid]
                    max_e = s._state_max_entries[rtid]
                    for i in range(s._cfg_rob_size):
                        if i >= cnt:
                            break
                        lp = s._state_head_ptr[rtid] + i
                        if max_e > 0:
                            lp = lp % max_e
                        phys_idx = s._phys_index(rtid, lp)
                        entry = s._state_rob_entries[phys_idx]
                        if entry.seqnum > rreq.seqnum:
                            new_slot = lp
                            break
                    s._state_ckpt_slot_index[rtid] = new_slot
                s._pending_ckpt_restore_req = None

            # 3. Initiate squash (spec Section 3.5)
            if squash_req is not None:
                # Perf counter: every rob_squash command the ROB processes is
                # one squash event ("ALL squashes" in the perf table).
                s._state_perf_squashes += 1
                stid = squash_req.tid
                if stid < s._cfg_max_threads:
                    s._state_youngest_seqnum[stid] = squash_req.seqnum
                    if s._state_count[stid] == 0:
                        s._state_done_squashing[stid] = True
                        if s._state_rob_status[stid] == 0:
                            s._state_rob_status[stid] = 1
                    else:
                        s._state_rob_status[stid] = 2
                        s._state_done_squashing[stid] = False
                        s._state_squashed_seqnum[stid] = squash_req.seqnum
                        tail = s._state_tail_ptr[stid]
                        max_e = s._state_max_entries[stid]
                        if max_e > 0:
                            s._state_squash_it[stid] = (tail - 1) % max_e
                        else:
                            s._state_squash_it[stid] = 0
                        # Save tail at squash time for Phase 3 walk boundary.
                        # Captured in _rob_squash_method (CalleeIfcCL) when
                        # the squash request arrived. This prevents the walk
                        # from processing new entries inserted after the
                        # squash (which also have seqnum > SQ).
                        s._state_walk_tail[stid] = squash_tail
                        # Revision 6i (USER-AUTHORIZED FINAL): update the
                        # per-thread squash range-list.  A squash is a
                        # boundary (squash-up-to): its range is
                        # (bound, tail] = (seqnum, tail-at-squash].  NEW-ABOVE
                        # if bound > every existing range's bound → append a
                        # disjoint range.  SUBSUMES if bound <= a range's
                        # bound → collapse that range + all above into
                        # (bound, tail] (older ranges below kept).  This makes
                        # two same-SQ squashes collapse into one range, so the
                        # free-on-complete walk reclaims each entry once
                        # (no re-free → no double-free).
                        _bound = squash_req.seqnum
                        # ANALYZER-DIAG (env-gated, TRACE_D2R): the range-insert
                        # trace MOVED out of up_rob_ff (R_FV08: @update_ff may
                        # not call print) to the legal @update_once block
                        # up_once_diag_range_trace below — the fv-sq
                        # up_once_diag_sq_dump precedent.  The values are
                        # latched into _state_diag_range_* here so the emitted
                        # text is unchanged (@update_ff runs before
                        # @update_once, so the dump observes the same state).
                        if os.environ.get("TRACE_D2R"):
                            _tm_dbg = s._state_max_entries[stid]
                            _ty_dbg = squash_tail
                            if _tm_dbg > 0:
                                _ty_dbg = (squash_tail - 1) % _tm_dbg
                            s._next_diag_range_valid = True
                            s._state_diag_range_bound = _bound
                            s._state_diag_range_cnt = s._state_count[stid]
                            s._state_diag_range_tailptr = s._state_tail_ptr[
                                stid
                            ]
                            s._state_diag_range_squash_tail = squash_tail
                            s._state_diag_range_tail_seq = s._state_rob_entries[
                                s._phys_index(stid, _ty_dbg)
                            ].seqnum
                            s._state_diag_range_occ = (
                                s._state_squash_ranges_tail[stid]
                            )
                        # Revision 6j (USER-AUTHORIZED): compute the range tail
                        # from the COMMITTED ROB state at squash-commit time
                        # (the youngest in-range seqnum = tail-1's seqnum),
                        # NOT the stale request-time physical squash_tail.
                        # (squash handling runs before insert in up_rob_ff, so
                        # _state_tail_ptr is the prior cycle's committed tail.)
                        _tail_seq = 0
                        _tm = s._state_max_entries[stid]
                        if s._state_count[stid] > 0:
                            _ty = s._state_tail_ptr[stid]
                            if _tm > 0:
                                _ty = (s._state_tail_ptr[stid] - 1) % _tm
                            _ty_phys = s._phys_index(stid, _ty)
                            _tail_seq = s._state_rob_entries[_ty_phys].seqnum
                        # Guard the empty-ROB-at-count-1 case: if the youngest
                        # in-range seqnum equals the bound, the range
                        # (bound, bound] is empty (no seqnum > bound in flight)
                        # — still record it (R2 empty anchor) so a later
                        # SUBSUMES/NEW-ABOVE has a stable anchor, but the walk's
                        # membership check (strict > bound) yields nothing.
                        _tail = _tail_seq
                        # ---- ADR 0045 / spec §3.6.3 R1: ABSORB-SUBSUME insert.
                        # Select on TAIL-ABSORBABILITY: k := first slot with
                        # tail >= b (NOT 6i's bounds-only scan, which let a
                        # bound strictly inside the topmost range fall through
                        # to NEW-ABOVE and append a nested range — the defect).
                        _rb_arr = s._state_squash_range_bound[stid]
                        _rt_arr = s._state_squash_range_tail[stid]
                        _cnt = s._state_squash_ranges_tail[stid]
                        _sub_k = -1
                        for _k in range(s._cfg_squash_ranges_max):
                            if _k >= _cnt:
                                break
                            if _rt_arr[_k] >= _bound or _rb_arr[_k] >= _bound:
                                _sub_k = _k
                                break
                        if _sub_k < 0 and _cnt < s._cfg_squash_ranges_max:
                            # NEW-ABOVE: b exceeds every live tail and a slot is
                            # free.  Appending a slot with bound > all tails
                            # preserves I1/I2/I3 by construction.
                            _rb_arr[_cnt] = _bound
                            _rt_arr[_cnt] = _tail
                            s._state_squash_ranges_tail[stid] = _cnt + 1
                        elif _sub_k < 0:
                            # R3: pool FULL and no absorbing slot — MERGE into
                            # the TOPMOST range (squash is NEVER rejected; the
                            # pool's backpressure is dispatch-side, R6).
                            _top_k = s._cfg_squash_ranges_max - 1
                            if _tail > _rt_arr[_top_k]:
                                _rt_arr[_top_k] = _tail
                        else:
                            # ABSORB-SUBSUME: collapse [sub_k, cnt) into one
                            # range (min bound, max tail).  The tail max-kills
                            # the 6i SUBSUMES-shrink latent defect (ADR 0045).
                            _nb = _bound
                            if _rb_arr[_sub_k] < _nb:
                                _nb = _rb_arr[_sub_k]
                            _nt = _tail
                            for _j in range(s._cfg_squash_ranges_max):
                                if _j < _sub_k:
                                    continue
                                if _j >= _cnt:
                                    break
                                if _rt_arr[_j] > _nt:
                                    _nt = _rt_arr[_j]
                            _rb_arr[_sub_k] = _nb
                            _rt_arr[_sub_k] = _nt
                            s._state_squash_ranges_tail[stid] = _sub_k + 1
                        # Env-gated I1-I4 post-condition check (assert-style;
                        # bare assert is R_FV08-legal — no print here).
                        if os.environ.get("FV_RANGE_CHECK"):
                            _cc = s._state_squash_ranges_tail[stid]
                            for _i in range(s._cfg_squash_ranges_max):
                                if _i >= _cc:
                                    break
                                assert _rb_arr[_i] != s._cfg_squash_range_invalid
                                assert _rt_arr[_i] >= _rb_arr[_i]
                                if _i > 0:
                                    assert _rb_arr[_i] > _rt_arr[_i - 1]
                                    assert _rt_arr[_i] > _rt_arr[_i - 1]
                    # ADR 0034 §2: apply squash to SREs for this thread.
                    # Inlined from the module-level _apply_squash_to_sres
                    # (R_FV08: @update_ff may only call builtins or pure
                    # construct-local helpers; R32: external call). For each
                    # DISPATCHING SRE whose youngest >= seqnum, transition to
                    # SQUASHING and set boundary = seqnum; SREs already
                    # SQUASHING lower their boundary monotonically
                    # (ADR 0034 §3.2). IDLE SREs are unaffected.
                    sre_list = s._state_sre_list[stid]
                    for sid in range(s._cfg_num_sres):
                        sre = sre_list[sid]
                        if sre["state"] == 1:  # DISPATCHING
                            if sre["youngest"] >= squash_req.seqnum:
                                sre["state"] = 2  # SQUASHING
                                sre["boundary"] = squash_req.seqnum
                        elif sre["state"] == 2:  # SQUASHING
                            if squash_req.seqnum < sre["boundary"]:
                                sre["boundary"] = squash_req.seqnum
                    # Clear dispatching_sre_id if the DISPATCHING SRE
                    # transitioned to SQUASHING.
                    disp = s._state_dispatching_sre_id[stid]
                    if (
                        disp >= 0
                        and s._state_sre_list[stid][disp]["state"] == 2
                    ):
                        s._state_dispatching_sre_id[stid] = -1

            # 4. Process squash invalidation walk (spec Section 3.5)
            for tid in range(s._cfg_max_threads):
                if (
                    s._state_rob_status[tid] == 2
                    and not s._state_done_squashing[tid]
                ):
                    # bc_thread_exiting: squash all entries in one cycle
                    if squash_req is not None and squash_req.bc_thread_exiting:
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
                        # DOUBLE-FREE FIX: If this entry was already squashed
                        # by an EARLIER squash (is_squashed=True), do NOT
                        # re-stamp squash_seq. The Phase 3 free-collection
                        # walk uses squash_seq to decide whether to free the
                        # entry's phys reg: it processes entries where
                        # `not is_squashed OR squash_seq == SQ`. Re-stamping
                        # an already-squashed entry with the current SQ makes
                        # the guard pass, causing the entry's phys reg to be
                        # freed AGAIN via FIP — a double-free that pollutes
                        # the FreeList with stale copies of the phys reg.
                        # Already-squashed entries were already freed by the
                        # earlier squash's Phase 3 walk; keep their original
                        # squash_seq so the current squash's Phase 3 skips
                        # them (squash_seq != SQ).
                        _was_already_squashed = entry.is_squashed
                        # ANALYZER-DIAG (env-gated, DF_TRACE_P175): the P175
                        # stamp trace MOVED out of up_rob_ff (R_FV08) to the
                        # legal @update_once block up_once_diag_stamp_trace —
                        # the fv-sq up_once_diag_sq_dump precedent.  The values
                        # are latched here so the emitted text is unchanged.
                        if os.environ.get("DF_TRACE_P175"):
                            s._df_simcycle = s._df_simcycle + 1
                            for _d in range(s._cfg_max_dest_regs):
                                if _d >= entry.num_dests:
                                    break
                                if entry.phys_dest_reg[_d].flat_index == 175:
                                    s._next_diag_stamp_valid = True
                                    s._state_diag_stamp_cyc = s._df_simcycle
                                    s._state_diag_stamp_seq = entry.seqnum
                                    s._state_diag_stamp_was_sq = (
                                        _was_already_squashed
                                    )
                                    s._state_diag_stamp_sq_seq = entry.squash_seq
                                    s._state_diag_stamp_cur_sq = (
                                        s._state_squashed_seqnum[tid]
                                    )
                                    s._state_diag_stamp_done_sq = (
                                        s._state_done_squashing[tid]
                                    )
                        entry.is_squashed = True
                        if not _was_already_squashed:
                            # Stamp with the current squash's seqnum so the
                            # Phase 3 free-collection walk can tell entries
                            # squashed by THIS squash (squash_seq == SQ, free
                            # them now) from entries squashed by an earlier
                            # squash (squash_seq != SQ, already freed, skip).
                            entry.squash_seq = s._state_squashed_seqnum[tid]
                        # ADR 0040 §4 (FINAL DESIGN 2026-08-21) — Mechanism 2:
                        # a squashed faulted entry releases the shared
                        # per-thread fault slot (if it holds it). The
                        # next-oldest non-squashed faulted entry re-populates
                        # the slot when its WB update lands, or the head read
                        # sees no fault (its dict never applies — wrong path).
                        _slot = s._state_fault_info[tid]
                        # P1: release match keyed on rob_idx (slot identity).
                        if _slot["rob_idx"] == entry.rob_idx:
                            _slot["seqnum"] = 0
                            _slot["rob_idx"] = 0
                            _slot["fault"] = _make_fault_info()
                            _slot["trap_updates"] = None
                        # ADR 0034 §2: mark squashed entries can_commit=True
                        # so they retire normally (advancing head). The SRE
                        # recycles to IDLE when committed_seqnum passes
                        # sre.youngest. IQ entries that are still in flight
                        # when the SRE recycles are handled by the sticky
                        # was_squashed flag on IQ entries (set when the live
                        # SRE check first detects them as squashed, persists
                        # after SRE recycle). This handles both:
                        #  - Entries NOT in IQ (dispatch FIFO flushed): retire
                        #    immediately via can_commit=True, no IQ drain needed.
                        #  - Entries IN IQ: was_squashed flag ensures they issue
                        #    as NOPs even after SRE recycles to IDLE.
                        entry.can_commit = True
                        if sq_it == s._state_head_ptr[tid]:
                            s._state_done_squashing[tid] = True
                            break
                        if max_e > 0:
                            s._state_squash_it[tid] = (sq_it - 1) % max_e
                    if s._state_done_squashing[tid]:
                        s._state_rob_status[tid] = 1

            # 5. Process WB updates (spec Section 3.3)
            if s._pending_wb_update is not None:
                wb = s._pending_wb_update
                for i in range(s._cfg_max_width):
                    if wb.wb_rob_update_valid[i]:
                        # P1 (plan-set 2026-09-05): identity match on the
                        # message's (tid, rob_idx) — the ROB slot index
                        # assigned at insert. wb_rob_update_seqnum stays a
                        # diagnostic payload.
                        target_idx = (
                            wb.wb_rob_update_rob_idx[i]
                            if i < len(wb.wb_rob_update_rob_idx)
                            else 0
                        )
                        target_tid = (
                            wb.wb_rob_update_tid[i]
                            if i < len(wb.wb_rob_update_tid)
                            else 0
                        )
                        found = False
                        for tid in range(s._cfg_max_threads):
                            if found:
                                break
                            if tid != target_tid:
                                continue
                            cnt = s._state_count[tid]
                            for j in range(s._cfg_rob_size):
                                if j >= cnt:
                                    break
                                max_e = s._state_max_entries[tid]
                                lp = s._state_head_ptr[tid] + j
                                if max_e > 0:
                                    lp = lp % max_e
                                phys_idx = s._phys_index(tid, lp)
                                entry = s._state_rob_entries[phys_idx]
                                if entry.rob_idx == target_idx:
                                    # ADR 0034 §2: Squashed entries have
                                    # can_commit=True from the squash walk,
                                    # so WB updates only apply to non-squashed
                                    # entries. Squashed completions that
                                    # arrive after the entry retired are
                                    # silently dropped (seqnum not found).
                                    if not entry.is_squashed:
                                        if wb.wb_rob_update_set_completed[i]:
                                            entry.is_executed = True
                                            entry.can_commit = True
                                        if wb.wb_rob_update_set_can_commit[i]:
                                            entry.can_commit = True
                                        entry.fault = wb.wb_rob_update_fault[i]
                                        # ADR 0040 §4 (FINAL DESIGN
                                        # 2026-08-21): carry the per-CSR
                                        # trap/return update dict. Stored on
                                        # the entry (Mechanism 1 — SFU commit
                                        # update for mret/sret/ecall/wfi) and
                                        # merged into the shared per-thread
                                        # fault slot when this entry is the
                                        # OLDEST non-squashed faulted entry
                                        # (Mechanism 2 — the TAKE decision
                                        # uses the slot, so a wrong-path
                                        # younger fault can never overwrite
                                        # the oldest; a squashed faulted
                                        # entry is skipped and its dict never
                                        # applies).
                                        _tupd = (
                                            wb.wb_rob_update_trap_updates[i]
                                            if i
                                            < len(
                                                wb.wb_rob_update_trap_updates
                                            )
                                            else None
                                        )
                                        entry.trap_updates = (
                                            dict(_tupd) if _tupd else None
                                        )
                                        _fi = wb.wb_rob_update_fault[i]
                                        if _fi.fault_valid:
                                            _slot = s._state_fault_info[
                                                entry.tid
                                            ]
                                            _slot_seq = _slot["seqnum"]
                                            _slot_fault = _slot["fault"]
                                            # Update iff slot empty OR this
                                            # entry is strictly older. The
                                            # entry is NOT squashed here (the
                                            # outer guard) — squashed entries
                                            # never reach this point.
                                            # (The age comparison stays
                                            # seqnum-keyed — out of P1 scope;
                                            # the slot also records rob_idx so
                                            # the release/head matches below
                                            # are rob_idx-keyed.)
                                            if (
                                                not _slot_fault.fault_valid
                                                or wb.wb_rob_update_seqnum[i]
                                                < _slot_seq
                                            ):
                                                _slot["seqnum"] = (
                                                    wb.wb_rob_update_seqnum[i]
                                                )
                                                _slot["rob_idx"] = target_idx
                                                _slot["fault"] = (
                                                    _make_fault_info_valid(
                                                        _fi.fault_code,
                                                        _fi.fault_addr,
                                                        _fi.fault_addr2,
                                                        _fi.fault_inst,
                                                    )
                                                )
                                                _slot["trap_updates"] = (
                                                    dict(_tupd)
                                                    if _tupd
                                                    else None
                                                )
                                        for misc_i in range(
                                            s._cfg_max_misc_regs
                                        ):
                                            entry.dest_misc_reg_val[misc_i] = (
                                                wb.wb_rob_update_misc_reg_val[
                                                    i
                                                ][misc_i]
                                            )
                                        # D9: capture the renamed fflags dest
                                        # value for Commit's cmt_csr_write.
                                        entry.dest_fflags_val = (
                                            wb.wb_rob_update_fflags_val[i]
                                        )
                                    found = True
                                    break
                s._pending_wb_update = None

            # ADR 0016 site (c): apply a buffered end_of_bb write.
            # Marks a taken BTB-missed cond as its block's terminal so the
            # commit-walk free can gate off it (monotonic OR-accumulated).
            # P1: keyed by (tid, rob_idx) instead of by seqnum.
            if s._pending_set_end_of_bb is not None:
                seg = s._pending_set_end_of_bb
                s._pending_set_end_of_bb = None
                set_tid = seg[0]
                set_idx = seg[1]
                set_val = seg[2]
                if set_tid < s._cfg_max_threads:
                    cnt = s._state_count[set_tid]
                    for j in range(s._cfg_rob_size):
                        if j >= cnt:
                            break
                        max_e = s._state_max_entries[set_tid]
                        lp = s._state_head_ptr[set_tid] + j
                        if max_e > 0:
                            lp = lp % max_e
                        phys_idx = s._phys_index(set_tid, lp)
                        entry = s._state_rob_entries[phys_idx]
                        if entry.rob_idx == set_idx:
                            entry.end_of_bb = set_val
                            break

            # 6. Process insert (spec Section 3.1, ADR 0005: allocated_new)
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
                            # ADR 0034 §2: Respect combinational ack —
                            # slots blocked by SRE exhaustion (ack=False)
                            # must not be inserted into the ROB.
                            if not s._pre_insert_resp.rob_insert_ack[i]:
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
                                entry,
                                inst,
                                ireq.rob_insert_set_can_commit[i],
                                ireq.rob_insert_set_executed[i],
                                ireq.rob_insert_allocated_new[i],
                            )
                            # P1: the entry's identity is the slot index it
                            # occupies (matches resp.rob_idx[i] computed by
                            # _rob_insert_method for this ack'd slot).
                            entry.rob_idx = logical_ptr
                            vcounts[itid] += 1
                            if max_e > 0:
                                vtail = (vtail + 1) % max_e
                            if not (
                                squash_req is not None
                                and squash_req.tid == itid
                            ):
                                s._state_youngest_seqnum[itid] = inst.get(
                                    "ri_inst_seqnum", inst.get("seqnum", 0)
                                )
                            inserted_any = True
                    s._state_count[itid] = vcounts[itid]
                    s._state_tail_ptr[itid] = vtail
                    if inserted_any:
                        s._state_entries_changed[itid] = True
                        if s._state_rob_status[itid] == 0:
                            s._state_rob_status[itid] = 1
                s._pending_insert_req = None

            # 6.5 ADR 0034 §2: Process pending SRE updates (allocations +
            # youngest updates) buffered by _rob_insert_method.
            for i in range(2 * s._cfg_insert_width):
                if i >= s._pending_sre_count:
                    break
                (u_tid, u_sid, u_seq, is_alloc) = s._pending_sre_updates[i]
                if u_tid < s._cfg_max_threads and u_sid < s._cfg_num_sres:
                    sre = s._state_sre_list[u_tid][u_sid]
                    if is_alloc:
                        sre["state"] = 1  # DISPATCHING
                        sre["oldest"] = u_seq
                        sre["youngest"] = u_seq
                        s._state_dispatching_sre_id[u_tid] = u_sid
                    else:
                        if sre["state"] == 1:
                            sre["youngest"] = u_seq
            s._pending_sre_count = 0

            # 7. Process retire (spec Section 3.2)
            if retire_req is not None:
                rtid = retire_req.tid
                if rtid < s._cfg_max_threads:
                    limit = min(retire_req.count, s._cfg_commit_width)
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
                        # squashed_only drain (commit Step 6): never consume a
                        # non-squashed entry. Without this guard, a bulk
                        # squashed-head drain would also pop non-squashed
                        # can_commit entries that became can_commit in the same
                        # cycle via the WB update (intra-@update_ff race),
                        # silently discarding them with no commit accounting.
                        if retire_req.squashed_only and not entry.is_squashed:
                            break
                        # Revision 6j (USER-AUTHORIZED): gate the squashed_only
                        # drain on `reclaimed` (mirror of _rob_retire_method) —
                        # a squashed entry stays until the free-on-complete
                        # walk reclaims its dests.
                        if (
                            retire_req.squashed_only
                            and entry.is_squashed
                            and not entry.reclaimed
                        ):
                            break
                        # ADR 0040 §4 (FINAL DESIGN 2026-08-21) — Mechanism 2:
                        # a retired (committed) faulted entry releases the
                        # shared per-thread fault slot (if it holds it), so
                        # the next-oldest non-squashed faulted entry's WB
                        # update can re-populate the slot (its fault becomes
                        # the one Commit should take when it reaches the
                        # head). Without this, the slot would point at an
                        # already-retired seqnum forever, re-trapping the
                        # retired head.
                        _slot = s._state_fault_info[rtid]
                        # P1: release match keyed on rob_idx (slot identity).
                        if _slot["rob_idx"] == entry.rob_idx:
                            _slot["seqnum"] = 0
                            _slot["rob_idx"] = 0
                            _slot["fault"] = _make_fault_info()
                            _slot["trap_updates"] = None
                        if max_e > 0:
                            rhead = (rhead + 1) % max_e
                        rcount -= 1
                        retired += 1
                    s._state_head_ptr[rtid] = rhead
                    s._state_count[rtid] = rcount
                    if retired > 0:
                        s._state_entries_changed[rtid] = True
                        if rcount == 0:
                            s._state_rob_status[rtid] = 0
                        # ADR 0034 §2: update committed_seqnum to the last
                        # retired entry's seqnum (for drain detection).
                        max_e = s._state_max_entries[rtid]
                        # The last retired entry was at (rhead - 1) before
                        # the advance; now rhead points past it. We need
                        # the seqnum of the last retired entry.
                        if max_e > 0:
                            last_lp = (rhead - 1) % max_e
                        else:
                            last_lp = 0
                        phys_idx = s._phys_index(rtid, last_lp)
                        last_entry = s._state_rob_entries[phys_idx]
                        s._state_committed_seqnum[rtid] = last_entry.seqnum
                        # ---- ADR 0045 R4 (release aligned with retirement):
                        # immediately AFTER the committed_seqnum update, drop
                        # every range whose tail <= committed.  A retired tail
                        # certifies each covered entry was already reclaimed:
                        # in-order retirement cannot pass an in-range entry that
                        # still awaits reclaim (the `reclaimed` gate above).
                        # Ranges created this cycle have tail >= the youngest
                        # in-flight seqnum > committed (the insert reads its
                        # tail from an unretired ROB entry), so the skip rule is
                        # automatic — no separate guard needed.
                        # Compaction keeps I1/I2/I3 (order-preserving).
                        _rel_b = s._state_squash_range_bound[rtid]
                        _rel_t = s._state_squash_range_tail[rtid]
                        _rel_cnt = s._state_squash_ranges_tail[rtid]
                        _rel_cs = s._state_committed_seqnum[rtid]
                        _keep = 0
                        for _k in range(s._cfg_squash_ranges_max):
                            if _k >= _rel_cnt:
                                break
                            if _rel_t[_k] <= _rel_cs:
                                continue
                            _range_rel_b[_keep] = _rel_b[_k]
                            _range_rel_t[_keep] = _rel_t[_k]
                            _keep += 1
                        if _keep != _rel_cnt:
                            for _k in range(s._cfg_squash_ranges_max):
                                if _k < _keep:
                                    _rel_b[_k] = _range_rel_b[_k]
                                    _rel_t[_k] = _range_rel_t[_k]
                                else:
                                    _rel_b[_k] = s._cfg_squash_range_invalid
                                    _rel_t[_k] = 0
                            s._state_squash_ranges_tail[rtid] = _keep

            # 7.5 ADR 0034 §2: SRE drain detection — when
            # committed_seqnum >= sre.youngest for a SQUASHING SRE,
            # all instructions in that SRE's range have left the ROB.
            for tid in range(s._cfg_max_threads):
                cs = s._state_committed_seqnum[tid]
                for sid in range(s._cfg_num_sres):
                    sre = s._state_sre_list[tid][sid]
                    if sre["state"] == 2 and sre["youngest"] > 0:
                        if cs >= sre["youngest"]:
                            sre["state"] = 0  # IDLE
                            sre["oldest"] = 0
                            sre["youngest"] = 0
                            sre["boundary"] = 0

            # 8. Process clear can_commit (spec Section 3.4)
            if clear_cc_req is not None:
                ctid = clear_cc_req.tid
                if ctid < s._cfg_max_threads and s._state_count[ctid] > 0:
                    max_e = s._state_max_entries[ctid]
                    lp = s._state_head_ptr[ctid]
                    if max_e > 0:
                        lp = lp % max_e
                    phys_idx = s._phys_index(ctid, lp)
                    entry = s._state_rob_entries[phys_idx]
                    entry.can_commit = False

            # 9. Clear pending requests
            s._pending_retire_req = None
            s._pending_squash_req = None
            s._pending_clear_can_commit_req = None

        s.up_rob_ff = up_rob_ff

        # ==================================================================
        # Constraints
        # ==================================================================

        s.add_constraints(
            M(s.rob_insert) < U(up_rob),
            M(s.rob_retire) < U(up_rob),
            M(s.rob_squash) < U(up_rob),
            M(s.rob_clear_can_commit) < U(up_rob),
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
            """Return True if either replay or free walk is in progress."""
            return (
                s._state_replay_walk_in_progress[tid]
                or s._state_free_walk_in_progress[tid]
            )

        s.get_walk_active = get_walk_active

        def get_replay_walk_in_progress(tid):
            return s._state_replay_walk_in_progress[tid]

        s.get_replay_walk_in_progress = get_replay_walk_in_progress

        def get_free_walk_in_progress(tid):
            return s._state_free_walk_in_progress[tid]

        s.get_free_walk_in_progress = get_free_walk_in_progress

        def get_ckpt_seqnum(tid):
            return s._state_ckpt_seqnum[tid]

        s.get_ckpt_seqnum = get_ckpt_seqnum

        def get_ckpt_slot_index(tid):
            return s._state_ckpt_slot_index[tid]

        s.get_ckpt_slot_index = get_ckpt_slot_index

        def get_sre_list(tid):
            """ADR 0034 §2: return the SRE list for a thread (for testing)."""
            return s._state_sre_list[tid]

        s.get_sre_list = get_sre_list

        def get_dispatching_sre_id(tid):
            return s._state_dispatching_sre_id[tid]

        s.get_dispatching_sre_id = get_dispatching_sre_id

        def get_committed_seqnum(tid):
            return s._state_committed_seqnum[tid]

        s.get_committed_seqnum = get_committed_seqnum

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
            return (tid * s._cfg_partition_size + ptr) % s._cfg_rob_size

    def _is_full(s, counts, tid):
        """Check if ROB is full for thread tid (spec Section 2.1)."""
        if s._cfg_rob_policy == "Dynamic":
            total = 0
            for t in range(s._cfg_max_threads):
                total += counts[t]
            return total >= s._cfg_rob_size
        else:
            return counts[tid] >= s._state_max_entries[tid]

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
        """Fill ROBHeadInst from ROBEntry (spec Section 2.2, ADR 0005)."""
        head_inst.robhi_seqnum = entry.seqnum
        head_inst.robhi_tid = entry.tid
        head_inst.robhi_pc = entry.pc
        head_inst.robhi_bb_idx = entry.bb_idx
        head_inst.robhi_end_of_bb = entry.end_of_bb
        head_inst.robhi_inst_size = entry.inst_size
        head_inst.robhi_can_commit = entry.can_commit
        if entry.is_squashed:
            head_inst.robhi_status = 2
        elif entry.can_commit:
            head_inst.robhi_status = 1
        else:
            head_inst.robhi_status = 0
        head_inst.robhi_executed = entry.is_executed
        head_inst.robhi_num_dests = entry.num_dests
        for d in range(s._cfg_max_dest_regs):
            head_inst.robhi_flat_dest_reg[d] = entry.flat_dest_reg[d]
            head_inst.robhi_phys_dest_reg[d] = entry.phys_dest_reg[d]
            head_inst.robhi_allocated_new[d] = entry.allocated_new[d]
        head_inst.robhi_fault = entry.fault
        # ADR 0040 §4 (FINAL DESIGN 2026-08-21) — Mechanism 2: the TAKE
        # decision uses the shared per-thread fault slot (the OLDEST
        # NON-SQUASHED faulted entry). When the head IS the slot's entry,
        # forward the slot's fault + trap_updates so Commit takes it with
        # the correct per-CSR update dict. When the head is a different
        # (older, benign) instruction, use its own entry fault/trap_updates
        # (Mechanism 1 SFU commit update for a normal-committing
        # mret/sret/ecall/wfi) — the slot's fault belongs to a younger
        # instruction and must not be taken yet.
        _slot = s._state_fault_info[entry.tid]
        # P1: head-vs-slot match keyed on rob_idx (slot identity).
        if _slot["fault"].fault_valid and _slot["rob_idx"] == entry.rob_idx:
            head_inst.robhi_fault = _slot["fault"]
            head_inst.robhi_trap_updates = _slot["trap_updates"]
        else:
            head_inst.robhi_trap_updates = entry.trap_updates
        head_inst.robhi_is_store = entry.is_store
        # Perf-counter classification fields (plan-set 2026-09-02).
        head_inst.robhi_is_load = entry.is_load
        head_inst.robhi_is_atomic = entry.is_atomic
        head_inst.robhi_is_lr = entry.is_lr
        head_inst.robhi_is_store_conditional = entry.is_store_conditional
        # COMMIT-S1/S3: copy dedicated flags to ROBHeadInst
        head_inst.robhi_strictly_ordered = entry.strictly_ordered
        head_inst.robhi_serialize_after = entry.serialize_after
        head_inst.robhi_num_misc_dests = entry.num_misc_dests
        for m in range(s._cfg_max_misc_regs):
            head_inst.robhi_dest_misc_reg_idx[m] = entry.dest_misc_reg_idx[m]
            head_inst.robhi_dest_misc_reg_val[m] = entry.dest_misc_reg_val[m]
        # D9: forward the renamed fflags dest value to Commit.
        head_inst.robhi_dest_fflags_val = entry.dest_fflags_val
        head_inst.robhi_branch_type = entry.branch_type
        head_inst.robhi_is_uncond = entry.is_uncond

    def _fill_entry_from_inst(
        s, entry, inst, set_can_commit, set_executed, allocated_new
    ):
        """Fill ROBEntry from instruction dict (spec Section 2.2, ADR 0005).

        Rename sends ri_inst_* prefixed keys (from RenameInst.to_dict()).
        Test harnesses may use bare keys (seqnum, tid, pc, ...). Try
        ri_inst_* first, fall back to bare keys.
        """
        entry.seqnum = inst.get("ri_inst_seqnum", inst.get("seqnum", 0))
        entry.tid = inst.get("ri_inst_tid", inst.get("tid", 0))
        entry.pc = inst.get("ri_inst_pc", inst.get("pc", 0))
        entry.bb_idx = inst.get("ri_inst_bb_idx", inst.get("bb_idx", 0))
        entry.end_of_bb = inst.get(
            "ri_inst_end_of_bb", inst.get("end_of_bb", False)
        )
        entry.inst_size = inst.get("ri_inst_size", inst.get("inst_size", 4))
        entry.num_dests = inst.get(
            "ri_inst_num_dests", inst.get("num_dests", 0)
        )
        regs = inst.get("ri_inst_flat_dest_reg", inst.get("flat_dest_reg"))
        if regs is not None:
            for d in range(s._cfg_max_dest_regs):
                r = regs[d] if d < len(regs) else None
                if r is None:
                    entry.flat_dest_reg[d] = RegId()
                elif isinstance(r, dict):
                    entry.flat_dest_reg[d] = RegId.from_dict(r)
                else:
                    entry.flat_dest_reg[d] = r
        regs = inst.get("ri_inst_phys_dest_reg", inst.get("phys_dest_reg"))
        if regs is not None:
            for d in range(s._cfg_max_dest_regs):
                r = regs[d] if d < len(regs) else None
                if r is None:
                    entry.phys_dest_reg[d] = PhysRegId()
                elif isinstance(r, dict):
                    entry.phys_dest_reg[d] = PhysRegId.from_dict(r)
                else:
                    entry.phys_dest_reg[d] = r
        # ADR 0005: allocated_new passed from Rename (not from inst dict)
        for d in range(s._cfg_max_dest_regs):
            entry.allocated_new[d] = allocated_new[d]
        entry.is_store = inst.get(
            "ri_inst_is_store", inst.get("is_store", False)
        )
        # Perf-counter classification fields (plan-set 2026-09-02).  Carried
        # from Rename's inst dict; is_lr is derived from the raw machInst when
        # not already present (LR == opcode 0x2f funct5=2).
        entry.is_load = inst.get("ri_inst_is_load", inst.get("is_load", False))
        entry.is_atomic = inst.get(
            "ri_inst_is_atomic", inst.get("is_atomic", False)
        )
        entry.is_store_conditional = inst.get(
            "ri_inst_is_store_conditional",
            inst.get("is_store_conditional", False),
        )
        entry.inst_word = inst.get(
            "ri_inst_static_opcode", inst.get("static_opcode", 0)
        )
        _is_lr = inst.get("ri_inst_is_lr", inst.get("is_lr", None))
        if _is_lr is None:
            # Derive LR from the raw word: opcode 0x2f (AMO/LR/SC) funct5=0x2.
            _word = entry.inst_word
            if (
                _word is not None
                and (_word & 0x7F) == 0x2F
                and ((_word >> 27) & 0x1F) == 0x2
            ):
                _is_lr = True
            else:
                _is_lr = False
        entry.is_lr = bool(_is_lr)
        entry.strictly_ordered = inst.get("strictly_ordered", False)
        entry.serialize_after = inst.get(
            "ri_inst_serialize_after", inst.get("serialize_after", False)
        )
        entry.num_misc_dests = inst.get("num_misc_dests", 0)
        idx = inst.get("dest_misc_reg_idx")
        if idx is not None:
            for m in range(s._cfg_max_misc_regs):
                entry.dest_misc_reg_idx[m] = idx[m]
        entry.is_squashed = False
        entry.squash_seq = 0
        entry.is_executed = set_executed
        entry.can_commit = set_can_commit
        # Revision 6i: reclaimed cleared at insert (entry reuse safety — a
        # recycled ROB slot must not inherit the previous occupant's reclaim
        # bit).
        entry.reclaimed = False
        entry.fault = FaultInfo()
        # ADR 0040 §4: a freshly-inserted entry has no per-CSR trap/return
        # update dict yet (WB provides it at completion). Cleared so a
        # recycled ROB slot never inherits a stale dict from the previous
        # occupant.
        entry.trap_updates = None
        # DECISION 1 (2026-08-13): a fetch translation fault (fd_inst_fault
        # routed through decode → rename as ri_inst_fault) is known at ROB
        # insert — there is nothing to execute (the instruction never
        # fetched).  Set the fault here so Commit traps on the faulting head
        # (mcause = ri_inst_fault, mtval = ri_inst_fault_addr).  Normal
        # instructions have ri_inst_fault == 0 and WriteBack overwrites
        # entry.fault on execution faults — this path is inert for them.
        _ri_fault = inst.get("ri_inst_fault", inst.get("fault", 0))
        if _ri_fault:
            entry.fault = FaultInfo(
                fault_valid=True,
                fault_code=_ri_fault,
                fault_addr=inst.get(
                    "ri_inst_fault_addr", inst.get("fault_addr", 0)
                )
                or entry.pc,
            )
        entry.branch_type = inst.get(
            "ri_inst_branch_type", inst.get("branch_type", 0)
        )
        entry.is_uncond = inst.get(
            "ri_inst_is_uncond", inst.get("is_uncond", False)
        )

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
        "inst_size",
        "is_squashed",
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
        # by WB's wb_rob_update (mirrors dest_misc_reg_val); ADR 0050: the
        # committed value is read via the arch-map mapped read (no CSRFile
        # commit write).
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
        # I6: `None` = this entry carries no known BB row (was `0`).
        self.bb_idx = None
        self.inst_size = 4
        self.is_squashed = False
        # P7 (D6): the `squash_seq` stamp is DELETED — it had zero functional
        # readers (the free-on-complete gate is `reclaimed` + the SRE union)
        # and a bare index stamp is unsound across slot reuse anyway.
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
        # ADR 0046 §3 (config-coupling guard): the SRE pool is the sole owner
        # of the insert-side dispatch stall.  That subsumption of the deleted
        # squash-range ledger's R6 gate assumed the pool is the TIGHTER
        # constraint, i.e. `cfg_num_sres` < the deleted pool size (8).  The
        # invariant was verified only for the shipped default `cfg_num_sres=4`
        # and has NOT been re-derived for any larger value — a larger pool can
        # hold MORE concurrent SQUASHING epochs than the ledger could, so
        # raising it invalidates the subsumption and requires re-running the
        # ADR-0046 validation.  Documented note (not an assert): the coupling is
        # a review obligation on a config knob, not a structural impossibility,
        # and a hard assert would reject configurations that merely need
        # re-validation.
        s._cfg_num_sres = cfg_num_sres
        # ADR 0046 §2 (R5 load-bearing comment): the SRE transition commits in
        # up_rob_ff ONE cycle after O3Control fires the NEW walk request, so on
        # the NEW-walk cycle the SRE union covers none of the current squash's
        # entries.  R5 (`rob_squash_walk_req and seqnum > SQ`) is therefore the
        # walk's ONLY same-cycle coverage, at all four of its sites.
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
        # P7 (plan-set 2026-09-05): per-thread running allocation counter —
        # how many entries this thread has ever inserted.  This is the
        # HW-translatable position key replacing functional seqnum range
        # reads: a live slot's alloc position is
        # `alloc_count - age(slot)` with `age(slot) = (tail_ptr - slot)
        # mod max_entries` (HW encoding: 2-bit window generation + slot
        # index — the same shape as the P8 checkpoint tag).  Diagnostic
        # seqnums are unaffected.
        s._state_alloc_count = [0] * s._cfg_max_threads
        # P7: alloc position of the most recent retire (-1 = none yet) —
        # the position-domain image of committed_seqnum, used by the SRE
        # drain (step 7.5).
        s._state_last_retired_alloc_no = [-1] * s._cfg_max_threads
        # P7: position of the current squash boundary, computed at the
        # squash transition (functional walk-stop memory replacing
        # _state_squashed_seqnum, which remains as diagnostic payload).
        s._state_squashed_pos = [0] * s._cfg_max_threads
        # P7: walk SQ position (continue-path memory mirroring
        # _state_walk_sq).
        s._state_walk_sq_pos = [0] * s._cfg_max_threads
        # P7: alloc position of the checkpoint trigger — the Phase-2 walk
        # START bound (set at ckpt save from the save req, recomputed at
        # restore).  Replaces the functional read of ckpt_seqnum.
        s._state_ckpt_alloc_no = [-1] * s._cfg_max_threads  # P7: -1 = before-all (seqnum ckpt=0 sentinel)
        # P7: per-SLOT stored alloc positions (global rename-map slot ids) —
        # the mispredict restore reads the selected slot's position back.
        s._state_ckpt_alloc_no_slots = [0] * P.MaxCheckpoints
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
        s._state_diag_stamp_cur_sq = 0
        s._state_diag_stamp_done_sq = False
        # cl_check: allow=R_VAR diag-only pulse (env-gated DF_TRACE_P175); set by @update_ff, cleared by its @update_once consumer
        s._next_diag_stamp_valid = False
        s._state_done_squashing = [True] * s._cfg_max_threads
        s._state_squashed_seqnum = [0] * s._cfg_max_threads
        s._state_squash_it = [0] * s._cfg_max_threads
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
        # P8 (plan-set 2026-09-25, ruling D7): 2-bit per-thread window
        # generation.  Incremented when the thread's alloc pointer (tail)
        # wraps to 0 in the insert block; pure index state — no seqnum read.
        # Exported via rob_read_head for the rob_idx-keyed checkpoint tags.
        s._state_ckpt_gen = [0] * s._cfg_max_threads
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
        def _make_fault_info_valid(
            fault_code, fault_addr, fault_addr2, fault_inst
        ):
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
        # ADR 0046 §1 / spec §3.6.2: SRE-union membership read helper — the
        # free-on-complete walk's range source (replaces the deleted ADR-0045
        # squash-range ledger predicate).
        # Pure reads (no writes, no interface calls, constant-bound loop over
        # range(cfg_num_sres)), so it is R_FV08-pure and callable from
        # @update_ff, @update_once and CalleeIfcCL methods alike.
        # ------------------------------------------------------------------

        def _alloc_no_of(tid, rob_idx):
            """P7: alloc position of a LIVE entry (see _state_alloc_count).

            Valid only while the entry is live (age < count); positions are
            only ever compared against other live/captured positions, which
            is exactly the comparison domain the seqnum versions used.

            Occupancy-aware age (ADR 0010 amendment): the raw mod form
            aliases at the full ring (count == max_e and head == tail), where
            the head entry's age must be max_e but ``(tail - rob_idx) % max_e``
            computes 0.  Disambiguate with occupancy; equivalently
            ``((tail - rob_idx - 1) % max_e) + 1`` (domain [1..max_e]).
            ADR 0010: that domain is for LIVE entries only — the call
            sites pass live slots (guarded by count > 0).
            """
            max_e = s._state_max_entries[tid]
            if max_e <= 0:
                return 0
            age = (s._state_tail_ptr[tid] - rob_idx) % max_e
            if age == 0 and s._state_count[tid] == max_e:
                age = max_e
            return s._state_alloc_count[tid] - age

        s._alloc_no_of = _alloc_no_of

        def _in_sre_union(tid, alloc_no):
            """§3.6.2 membership (P7 re-key): alloc_no wrong-path of some
            SQUASHING SRE.

            True iff `∃ sid : SRE[sid].state == SQUASHING (2) ∧
            SRE[sid].boundary_pos < alloc_no <= SRE[sid].youngest_pos`.

            Positions are captured allocation-order ranks (narrow gen+idx
            counters in HW) — the position-domain image of the retired
            `boundary < seqnum <= youngest` test; strictness at the boundary
            is preserved (the boundary instruction itself is correct-path).
            Callers pass the alloc position of a LIVE entry (`_alloc_no_of`).
            The env-gated same-cycle NEW-walk window (R5) is applied by the
            CALLERS (they own `req.rob_squash_walk_req` / SQ_pos), not here —
            R5 is the walk's ONLY same-cycle coverage because this predicate
            reads committed SRE state, which lags the walk request by one
            cycle.
            """
            for sid in range(s._cfg_num_sres):
                sre = s._state_sre_list[tid][sid]
                if (
                    sre["state"] == 2
                    and alloc_no > sre["boundary_pos"]
                    and alloc_no <= sre["youngest_pos"]
                ):
                    return True
            return False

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
            # P7: SRE positions are captured allocation-order ranks
            # (youngest_pos = the epoch's last insert, boundary_pos = the
            # squash boundary).  The dead `oldest` field is deleted.
            return {
                "state": 0,
                "youngest_pos": 0,
                "boundary_pos": 0,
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
        # P7 next mirrors (see the _state_* declarations).
        s._next_alloc_count = [0] * s._cfg_max_threads
        s._next_last_retired_alloc_no = [-1] * s._cfg_max_threads
        s._next_squashed_pos = [0] * s._cfg_max_threads
        s._next_walk_sq_pos = [0] * s._cfg_max_threads
        s._next_ckpt_alloc_no = [-1] * s._cfg_max_threads  # P7 sentinel
        s._next_ckpt_alloc_no_slots = [0] * P.MaxCheckpoints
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
        # P8: next mirror of the 2-bit window-generation counter.
        s._next_ckpt_gen = [0] * s._cfg_max_threads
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
                resp.rob_alloc_no[i] = 0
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
            work_tail = (
                s._state_tail_ptr[tid] if tid < s._cfg_max_threads else 0
            )
            work_max_e = (
                s._state_max_entries[tid] if tid < s._cfg_max_threads else 0
            )
            # P7: working copy of the allocation counter so each ack'd slot's
            # alloc position (and the SRE position updates) is computed
            # combinationally, exactly like work_tail above.  up_rob_ff
            # applies the same increments in step 6, so the positions match
            # the committed state.
            work_alloc = (
                s._state_alloc_count[tid] if tid < s._cfg_max_threads else 0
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
                    sre_id = work_disp_sre[tid]
                    if sre_id < 0:
                        # No DISPATCHING SRE — allocate an IDLE one.
                        for sid in range(s._cfg_num_sres):
                            if s._state_sre_list[tid][sid]["state"] == 0:
                                sre_id = sid
                                work_disp_sre[tid] = sid
                                s._pending_sre_updates[
                                    s._pending_sre_count
                                ] = (tid, sid, work_alloc, True)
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
                    resp.rob_insert_ack[i] = True
                    virtual_counts[tid] += 1
                    resp.sre_id[i] = sre_id
                    # P1: assign the slot index this insert will occupy.
                    if work_max_e > 0:
                        resp.rob_idx[i] = work_tail % work_max_e
                    # P7: the entry's alloc position (renames capture it for
                    # the checkpoint save req — the Phase-2 walk START bound).
                    resp.rob_alloc_no[i] = work_alloc
                    s._pending_sre_updates[s._pending_sre_count] = (
                        tid,
                        sre_id,
                        work_alloc,
                        False,
                    )
                    s._pending_sre_count += 1
                    work_tail += 1
                    work_alloc += 1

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
            # P8 (ruling D7): export per-thread alloc pointer (tail = next
            # slot to allocate) and 2-bit window generation for the
            # rob_idx-keyed checkpoint tags (consumed by Commit -> bc bus
            # -> Rename restore CAM / gen-at-save stamping).
            resp.alloc_ptr_per_thread = [0] * n
            resp.gen_per_thread = [0] * n
            # P7: position-domain window export (see the field docs).
            resp.alloc_count_per_thread = [0] * n
            resp.max_entries_per_thread = [0] * n
            resp.last_retired_alloc_no_per_thread = [-1] * n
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
                resp.alloc_ptr_per_thread[t] = s._state_tail_ptr[t]
                resp.gen_per_thread[t] = s._state_ckpt_gen[t]
                resp.alloc_count_per_thread[t] = s._state_alloc_count[t]
                resp.max_entries_per_thread[t] = s._state_max_entries[t]
                resp.last_retired_alloc_no_per_thread[t] = (
                    s._state_last_retired_alloc_no[t]
                )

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
                # Multi-normal-commit (plan-set 2026-09-26, Revision 3
                # HD-4): export up to commitWidth CONTIGUOUS head entries,
                # each with the full ROBHeadInst payload (incl. the
                # per-entry robhi_bb_idx the HD-4 no-BB-span stop needs).
                # Combinational read of committed state only — the batch
                # stop conditions (fault/squash/MCE/can_commit/BB) live
                # in Commit; the ROB export stays raw.
                for _bk in range(s._cfg_commit_width):
                    if _bk >= s._state_count[tid]:
                        break
                    _lp = s._state_head_ptr[tid] + _bk
                    if max_e > 0:
                        _lp = _lp % max_e
                    _bentry = s._state_rob_entries[s._phys_index(tid, _lp)]
                    s._fill_head_inst(resp.head_batch_insts[_bk], _bentry)
                    resp.head_batch_valid[_bk] = True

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
        # rob_peek — ADR-0048 P2.1: O(1) resolve-join read, combinational
        # ------------------------------------------------------------------

        def _rob_peek_method(req):
            # cl_check: allow=R32
            """Address a slot directly by its `rob_idx` for the resolve join.

            `rob_find` matches on `rob_idx` too (P8 re-keyed it), but it walks
            the whole active window from the head.  That is affordable for the
            rare corrective lookup and not for an event that arrives at branch
            rate.  A branch's `rob_idx` IS its logical pointer (insert sets
            `entry.rob_idx = logical_ptr`), so the slot needs no search: the
            identity check `entry.rob_idx == req.rob_idx` is free because the
            value is a stored field, and it is what makes a slot recycled
            across a wrap read as NOT-FOUND instead of as the wrong instruction
            — the failure ADR-0048 §5 risk 3 exists to prevent.

            No state is read that the insert path has not already committed,
            and none is written.
            """
            resp = ROBFindResp()
            tid = req.tid
            if tid >= s._cfg_max_threads:
                return resp
            count = s._state_count[tid]
            max_e = s._state_max_entries[tid]
            if max_e <= 0 or count <= 0:
                return resp
            lp = req.rob_idx % max_e
            entry = s._state_rob_entries[s._phys_index(tid, lp)]
            in_window = ((lp - s._state_head_ptr[tid]) % max_e) < count
            if (
                entry.rob_idx == req.rob_idx
                and in_window
                and not entry.is_squashed
            ):
                s._fill_head_inst(resp.inst, entry)
                resp.found = True
            return resp

        s.rob_peek = CalleeIfcCL(
            method=_rob_peek_method,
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

            On save, ``ckpt_seqnum[tid] = seqnum`` (diagnostic since P8) and
            ``ckpt_alloc_no[tid] = alloc_no`` — the trigger's allocation
            position, the Phase-2 walk START bound (P7).  ``ckpt_slot_index``
            is the trigger's SRAM slot (``rob_idx % max_entries``), supplied
            by Rename from the insert response (ADR 0005 C5).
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

            On restore, ``ckpt_seqnum[tid] = seqnum`` (diagnostic since P8)
            and the functional bound ``ckpt_alloc_no[tid]`` is derived per
            ROBCkptRestoreReq (checkpoint slot position / boundary position /
            last-retired).  ``ckpt_slot_index`` is the diagnostic mirror: the
            first surviving entry strictly younger than that bound.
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

        # ------------------------------------------------------------------
        # rob_squash_walk -- Spec Section 3.6: 3-Phase Forward Replay (ADR 0005)
        #
        # Phase 2 (forward replay): ckpt_pos < pos <= SQ_pos, oldest->youngest
        # Phase 3 (free collection): pos > SQ_pos, youngest->oldest (default)
        # (P7: bounded by allocation positions, ADR 0010; the pre-P7 spelling
        # was `ckpt_seqnum < seqnum <= SQ` / `seqnum > SQ`.)
        # Both proceed simultaneously at CL (Pure Pending-Process Pattern).
        # cmt_fip_full stalls Phase 3 only; Phase 2 is NOT FIP-limited.
        # ------------------------------------------------------------------

        def _rob_squash_walk_method(req):
            """Process squash recovery walk (spec Section 3.6, ADR 0005).

            Two simultaneous walks over disjoint entry regions (P7: bounds
            are allocation positions, ADR 0010):
              Phase 2 (replay): ckpt_pos < pos <= SQ_pos, oldest->youngest
              Phase 3 (free):   pos > SQ_pos, youngest->oldest
            Beats [0..N2-1] from Phase 2, [N2..N2+N3-1] from Phase 3.
            """
            resp = s._pre_walk_resp
            tid = req.rob_squash_walk_thread

            # Reset response fields
            for i in range(s._cfg_squash_width):
                resp.rob_squash_walk_valid[i] = False
                resp.rob_squash_walk_seqnum[i] = 0
                resp.rob_squash_walk_num_dests[i] = 0
                # P7: -1 = no beat produced at this index.
                resp.rob_squash_walk_phase[i] = -1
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
            # P7: the walk's FUNCTIONAL bound is the boundary's alloc
            # position, derived from the boundary slot (live at walk time)
            # or — empty-ROB fallback (`rob_squash_walk_start_rob_idx < 0`) —
            # the last-retired position.  SQ (seqnum) stays as diagnostic
            # payload.
            if (
                req.rob_squash_walk_start_rob_idx >= 0
                and s._state_count[tid] > 0
            ):
                SQ_pos = _alloc_no_of(tid, req.rob_squash_walk_start_rob_idx)
                if req.rob_squash_walk_boundary_prev:
                    SQ_pos -= 1
            else:
                SQ_pos = s._state_last_retired_alloc_no[tid]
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
                        SQ_pos,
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
                        SQ_pos,
                    ]
                    return resp

                max_e = s._state_max_entries[tid]

                # Phase 2 start (B2 fix): canonical semantics — replay
                # starts at the oldest live entry (the ROB head) and
                # continues until the existing Phase-2 stop
                # (`alloc_no > SQ_pos`).  Canonical keyed this start on the
                # REQUEST-carried `rob_squash_walk_ckpt_seqnum`, which the
                # caller leaves at 0 => replay-all-from-oldest-live.
                #
                # The P7 revision that instead bounded the start by
                # `_state_ckpt_alloc_no` was the defect: that register is
                # written by every checkpoint SAVE, and on a mispredict the
                # ckpt-restore and this walk issue in the SAME cycle, so the
                # walk read the tail-side SAVE position (e.g. 415 > SQ_pos
                # 375), found no start, and emitted ZERO Phase-2 beats —
                # survivors' post-checkpoint mappings were never re-SET,
                # producing PHYS_REG_INVARIANT DOUBLE-ALLOC.
                #
                # NOTE: `_state_ckpt_alloc_no` / `_state_ckpt_alloc_no_slots`
                # remain maintained by the ckpt save/restore paths as a
                # DIAGNOSTIC/VERIFICATION MIRROR ONLY.  The WALK must NOT
                # read `_state_ckpt_alloc_no` for the Phase-2 start.
                replay_ptr = s._state_head_ptr[tid]
                replay_start_found = s._state_count[tid] > 0
                # Guard: a non-empty ROB must always have a replay start
                # (the empty-ROB fast path returned above).  A future
                # regression of the start selection fails loudly here.
                assert replay_start_found == (s._state_count[tid] > 0)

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
                        SQ_pos,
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
                        SQ_pos,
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
                    if _alloc_no_of(tid, entry.rob_idx) > SQ_pos:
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
                    # P7: the walk KNOWS its beat's phase — rename consumes
                    # this bit instead of classifying by seqnum range.
                    resp.rob_squash_walk_phase[beat_idx] = 0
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
                        # squash's coverage (alloc_no > SQ_pos) as in-range
                        # directly; the ledger handles prior + later squashes.
                        _in_range = False
                        if (
                            req.rob_squash_walk_req
                            and _alloc_no_of(tid, entry.rob_idx) > SQ_pos
                        ):
                            _in_range = True
                        else:
                            _in_range = _in_sre_union(
                                tid, _alloc_no_of(tid, entry.rob_idx)
                            )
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
                            # P7: Phase-3 (free) beat — rename consumes the
                            # phase bit instead of classifying by seqnum.
                            resp.rob_squash_walk_phase[beat_idx] = 1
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
                                s._df_cycle = (
                                    s._df_cycle + 1
                                )  # cl_check: allow=R19 diag-only (DF_TRACE_P175), also written in up_rob_ff
                                s._df_simcycle = (
                                    s._df_simcycle + 1
                                )  # cl_check: allow=R19 diag-only (DF_TRACE_P175), also written in up_rob_ff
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
                            if (
                                req.rob_squash_walk_req
                                and _alloc_no_of(tid, _pe.rob_idx) > SQ_pos
                            ):
                                _any_pending = True
                                break
                            if _in_sre_union(
                                tid, _alloc_no_of(tid, _pe.rob_idx)
                            ):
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
                    SQ_pos,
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
                    SQ_pos,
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
                # P7: the continue path's functional bound (position memory).
                SQ_pos = s._state_walk_sq_pos[tid]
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
                    if _alloc_no_of(tid, entry.rob_idx) > SQ_pos:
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
                    # P7: the walk KNOWS its beat's phase — rename consumes
                    # this bit instead of classifying by seqnum range.
                    resp.rob_squash_walk_phase[beat_idx] = 0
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
                        # SRE-union membership (ADR 0046 §1, spec §3.6.2).
                        _in_range = _in_sre_union(
                            tid, _alloc_no_of(tid, entry.rob_idx)
                        )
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
                            # P7: Phase-3 (free) beat — rename consumes the
                            # phase bit instead of classifying by seqnum.
                            resp.rob_squash_walk_phase[beat_idx] = 1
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
                            if _in_sre_union(
                                tid, _alloc_no_of(tid, _pe.rob_idx)
                            ):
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
                    s._state_walk_sq_pos[tid],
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
                    s._state_walk_sq_pos[tid],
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
                    s._state_walk_sq_pos[tid],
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
            """P7: the shadow now carries the position-domain state the
            issue-time squash checks need — per-thread alloc counters plus
            per-SRE {state, boundary_pos} (the `boundary` key mirrors
            boundary_pos).  Since ADR 0042 this query has TWO consumers: the
            IQ parent's issue-time shadow AND Commit's IEW-squash SRE cancel
            test, which indexes the requesting instruction's own SRE.

            HW contract (F2): in hardware a position is the packed pair
            `gen * max_e + idx` — a counter of modulus 4*max_e (2-bit
            generation, 4 windows) that WRAPS at 11 -> 00.  Ordering on a
            wrapping counter must use the wrap-aware difference
            `0 < ((x - y) mod 4*max_e) < 2*max_e`, which is exact only
            while the true distance between the operands is < 2*max_e
            (HALF the modulus; at >= half the difference picks the other
            way around and the order inverts).  Every captured-vs-live
            comparison here is within one window by construction (an epoch
            drains when its youngest retires; live-entry comparisons use
            the current window), so the assert below enforces the
            half-range limit with a full window to spare: a SQUASHING
            epoch whose youngest lags the alloc counter by >= 2 windows
            could alias once the generation wraps and is a hard error.
            """
            shadow = [None] * s._cfg_max_threads
            for t in range(s._cfg_max_threads):
                row = [None] * s._cfg_num_sres
                _me_t = s._state_max_entries[t]
                for sid in range(s._cfg_num_sres):
                    sre = s._state_sre_list[t][sid]
                    if sre["state"] == 2 and _me_t > 0:
                        assert (
                            s._state_alloc_count[t] - sre["youngest_pos"]
                            < 2 * _me_t
                        ), (
                            "P7 (F2): SQUASHING SRE youngest_pos lags the "
                            "alloc counter by >= 2 windows (half the "
                            "4-window modulus) — the wrap-aware order would "
                            "invert once the generation wraps: "
                            f"t={t} sid={sid} y={sre['youngest_pos']} "
                            f"ac={s._state_alloc_count[t]} me={_me_t}"
                        )
                    row[sid] = {
                        "state": sre["state"],
                        "boundary": sre["boundary_pos"],
                        "boundary_pos": sre["boundary_pos"],
                    }
                shadow[t] = {
                    "sres": row,
                    "alloc_count": s._state_alloc_count[t],
                    "tail_ptr": s._state_tail_ptr[t],
                    "max_entries": _me_t,
                }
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
                # P7 mirrors (see the state declarations).
                s._next_alloc_count[tid] = s._state_alloc_count[tid]
                s._next_last_retired_alloc_no[tid] = (
                    s._state_last_retired_alloc_no[tid]
                )
                s._next_squashed_pos[tid] = s._state_squashed_pos[tid]
                s._next_walk_sq_pos[tid] = s._state_walk_sq_pos[tid]
                s._next_ckpt_alloc_no[tid] = s._state_ckpt_alloc_no[tid]
                s._next_rob_status[tid] = s._state_rob_status[tid]
            # P7: mirror the per-slot checkpoint alloc positions (global).
            for _cs in range(P.MaxCheckpoints):
                s._next_ckpt_alloc_no_slots[_cs] = (
                    s._state_ckpt_alloc_no_slots[_cs]
                )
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
                # P8: carry forward the window-generation mirror.
                s._next_ckpt_gen[tid] = s._state_ckpt_gen[tid]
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
                    dst["youngest_pos"] = src["youngest_pos"]
                    dst["boundary_pos"] = src["boundary_pos"]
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
                s._state_replay_walk_in_progress = [False] * s._cfg_max_threads
                s._state_free_walk_in_progress = [False] * s._cfg_max_threads
                s._state_replay_walk_ptr = [0] * s._cfg_max_threads
                s._state_free_walk_ptr = [0] * s._cfg_max_threads
                s._state_walk_sq = [0] * s._cfg_max_threads
                s._state_walk_ckpt_seqnum = [0] * s._cfg_max_threads
                s._state_walk_tail = [0] * s._cfg_max_threads
                # P7: reset the position-domain state.
                s._state_alloc_count = [0] * s._cfg_max_threads
                s._state_last_retired_alloc_no = [-1] * s._cfg_max_threads
                s._state_squashed_pos = [0] * s._cfg_max_threads
                s._state_walk_sq_pos = [0] * s._cfg_max_threads
                s._state_ckpt_alloc_no = [-1] * s._cfg_max_threads
                s._state_ckpt_alloc_no_slots = [0] * P.MaxCheckpoints
                s._state_ckpt_seqnum = [0] * s._cfg_max_threads
                s._state_ckpt_slot_index = [0] * s._cfg_max_threads
                s._state_ckpt_save_seqnum = [0] * s._cfg_max_threads
                s._state_ckpt_restore_seqnum = [0] * s._cfg_max_threads
                # P8: window-generation counter resets to 0.
                s._state_ckpt_gen = [0] * s._cfg_max_threads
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
                # P7: reset the next mirrors of the position-domain state.
                s._next_alloc_count = [0] * s._cfg_max_threads
                s._next_last_retired_alloc_no = [-1] * s._cfg_max_threads
                s._next_squashed_pos = [0] * s._cfg_max_threads
                s._next_walk_sq_pos = [0] * s._cfg_max_threads
                s._next_ckpt_alloc_no = [-1] * s._cfg_max_threads
                s._next_ckpt_alloc_no_slots = [0] * P.MaxCheckpoints
                s._next_ckpt_seqnum = [0] * s._cfg_max_threads
                s._next_ckpt_slot_index = [0] * s._cfg_max_threads
                s._next_ckpt_save_seqnum = [0] * s._cfg_max_threads
                s._next_ckpt_restore_seqnum = [0] * s._cfg_max_threads
                s._next_ckpt_gen = [0] * s._cfg_max_threads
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
                # R17: the reclaim buffer must be reset to its construct
                # initial value too.
                s._pending_reclaim_entries = [None] * (2 * s._cfg_squash_width)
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
                    # P7: the walk's functional SQ position (index 8).
                    s._state_walk_sq_pos[rtid] = s._pending_replay_walk[8]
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
            # Save: ckpt_seqnum = trigger seqnum (diagnostic since P8),
            # ckpt_slot_index = the trigger's rob_idx supplied by Rename
            # from the insert response (P8: equals tail_ptr % max_entries
            # only when the trigger is the first insert of its bundle —
            # ADR 0005 C5 lets older non-trigger instructions precede it).
            if s._pending_ckpt_save_req is not None:
                sreq = s._pending_ckpt_save_req
                stid = sreq.tid
                if stid < s._cfg_max_threads:
                    s._state_ckpt_seqnum[stid] = sreq.seqnum
                    s._state_ckpt_save_seqnum[stid] = sreq.seqnum
                    max_e = s._state_max_entries[stid]
                    if max_e > 0:
                        s._state_ckpt_slot_index[stid] = (
                            sreq.rob_idx % max_e
                        )
                    else:
                        s._state_ckpt_slot_index[stid] = 0
                    # P7: the trigger's alloc position — the Phase-2 walk
                    # START bound (Rename captures it from the insert resp).
                    s._state_ckpt_alloc_no[stid] = sreq.alloc_no
                    # P7: per-slot store for the mispredict restore readback.
                    if 0 <= sreq.ckpt_id < P.MaxCheckpoints:
                        s._state_ckpt_alloc_no_slots[sreq.ckpt_id] = (
                            sreq.alloc_no
                        )
                s._pending_ckpt_save_req = None

            # Restore: ckpt_seqnum = restored seqnum (diagnostic); the
            # FUNCTIONAL bound is the trigger's allocation position
            # (ckpt_alloc_no, derived below per restore_ckpt_id / the
            # (rob_idx, rob_idx_prev) boundary / last-retired fallback).
            # ckpt_slot_index is then the diagnostic mirror: the first
            # surviving entry at a position strictly younger than that
            # bound (the P8 image of "first entry with seqnum > restore").
            if s._pending_ckpt_restore_req is not None:
                rreq = s._pending_ckpt_restore_req
                rtid = rreq.tid
                if rtid < s._cfg_max_threads:
                    s._state_ckpt_seqnum[rtid] = rreq.seqnum
                    s._state_ckpt_restore_seqnum[rtid] = rreq.seqnum
                    new_slot = s._state_head_ptr[rtid]
                    cnt = s._state_count[rtid]
                    max_e = s._state_max_entries[rtid]
                    # P7: the functional restore bound is the boundary's
                    # alloc position (same derivation as the squash step /
                    # walk method); the seqnum scan below is its diagnostic
                    # mirror.
                    # P7: the functional restore bound.  Mispredict path:
                    # the SELECTED checkpoint slot's stored trigger position.
                    # Trap path: the (instruction slot, prev) boundary.
                    # Fallback: the last-retired position (empty ROB).
                    if rreq.restore_ckpt_id >= 0 and (
                        rreq.restore_ckpt_id < P.MaxCheckpoints
                    ):
                        restore_pos = s._state_ckpt_alloc_no_slots[
                            rreq.restore_ckpt_id
                        ]
                    elif rreq.rob_idx >= 0 and cnt > 0:
                        restore_pos = _alloc_no_of(rtid, rreq.rob_idx)
                        if rreq.rob_idx_prev:
                            restore_pos -= 1
                    else:
                        restore_pos = s._state_last_retired_alloc_no[rtid]
                    for i in range(s._cfg_rob_size):
                        if i >= cnt:
                            break
                        lp = s._state_head_ptr[rtid] + i
                        if max_e > 0:
                            lp = lp % max_e
                        phys_idx = s._phys_index(rtid, lp)
                        entry = s._state_rob_entries[phys_idx]
                        # P7: position-domain mirror of `seqnum > restore`
                        # (first entry younger than the boundary).
                        if _alloc_no_of(rtid, entry.rob_idx) > restore_pos:
                            new_slot = lp
                            break
                    s._state_ckpt_slot_index[rtid] = new_slot
                    s._state_ckpt_alloc_no[rtid] = restore_pos
                s._pending_ckpt_restore_req = None

            # 3. Initiate squash (spec Section 3.5)
            if squash_req is not None:
                # Perf counter: every rob_squash command the ROB processes is
                # one squash event ("ALL squashes" in the perf table).
                s._state_perf_squashes += 1
                stid = squash_req.tid
                if stid < s._cfg_max_threads:
                    s._state_youngest_seqnum[stid] = squash_req.seqnum
                    # P7: the boundary's alloc position — the FUNCTIONAL
                    # squash-boundary key.  A live boundary slot derives it
                    # from the running alloc counter; the empty-ROB fallback
                    # (boundary = lastCommitted, req rob_idx < 0) uses the
                    # last-retired position.
                    if (
                        squash_req.rob_squash_rob_idx >= 0
                        and s._state_count[stid] > 0
                    ):
                        boundary_pos = _alloc_no_of(
                            stid, squash_req.rob_squash_rob_idx
                        )
                        if squash_req.rob_squash_boundary_prev:
                            boundary_pos -= 1
                    else:
                        boundary_pos = s._state_last_retired_alloc_no[stid]
                    # P7 (F1) — boundary-slot-freshness invariant: the
                    # boundary position is derived in the SAME cycle the
                    # squash fires, so the named slot cannot have been
                    # recycled: reuse requires a full M-turnover of
                    # post-redirect allocations (M = per-thread partition),
                    # and the live-slot derivation's age is valid for any
                    # live entry (age < count <= M).  The retired-boundary
                    # origin (squashAfter / empty-ROB) reads last-retired
                    # within the same episode-start cycle.  The assert pins
                    # the derived value against the window exports and will
                    # fire if a future caller ever passes a stale slot.
                    assert (
                        s._state_last_retired_alloc_no[stid]
                        <= boundary_pos
                        <= s._state_alloc_count[stid]
                    ), (
                        "P7: derived boundary position outside "
                        f"[last_retired, alloc_count]: b={boundary_pos} "
                        f"lr={s._state_last_retired_alloc_no[stid]} "
                        f"ac={s._state_alloc_count[stid]}"
                    )
                    if s._state_count[stid] == 0:
                        s._state_done_squashing[stid] = True
                        if s._state_rob_status[stid] == 0:
                            s._state_rob_status[stid] = 1
                    else:
                        s._state_rob_status[stid] = 2
                        s._state_done_squashing[stid] = False
                        s._state_squashed_seqnum[stid] = squash_req.seqnum
                        # P7: position-domain walk-stop memory.
                        s._state_squashed_pos[stid] = boundary_pos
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
                        # ADR 0046 §1: the per-thread squash-range LEDGER that
                        # used to be built here (revision 6i, repaired by
                        # ADR 0045 rules R1-R4) is DELETED.  The free-on-
                        # complete walk's membership is now the SRE union
                        # (_in_sre_union, spec §3.6.2) over the SRE state
                        # frozen by the transition below.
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
                            s._state_diag_range_bound = squash_req.seqnum
                            s._state_diag_range_cnt = s._state_count[stid]
                            s._state_diag_range_tailptr = s._state_tail_ptr[
                                stid
                            ]
                            s._state_diag_range_squash_tail = squash_tail
                            s._state_diag_range_tail_seq = (
                                s._state_rob_entries[
                                    s._phys_index(stid, _ty_dbg)
                                ].seqnum
                            )
                            # ADR 0046: the ledger occupancy counter is gone;
                            # report the pre-transition SRE occupancy instead
                            # (same quantity the deleted gate would have
                            # specialised on).
                            _occ_dbg = 0
                            for _sd in range(s._cfg_num_sres):
                                if s._state_sre_list[stid][_sd]["state"] == 2:
                                    _occ_dbg += 1
                            s._state_diag_range_occ = _occ_dbg
                    # ADR 0034 §2: apply squash to SREs for this thread.
                    # Inlined from the module-level _apply_squash_to_sres
                    # (R_FV08: @update_ff may only call builtins or pure
                    # construct-local helpers; R32: external call). For each
                    # DISPATCHING SRE whose youngest_pos >= boundary_pos,
                    # transition to SQUASHING and set boundary_pos; SREs
                    # already SQUASHING lower their boundary monotonically
                    # (ADR 0034 §3.2). IDLE SREs are unaffected.  (P7: the
                    # comparisons run on captured allocation-order positions
                    # — the image of the retired seqnum comparisons.)
                    sre_list = s._state_sre_list[stid]
                    for sid in range(s._cfg_num_sres):
                        sre = sre_list[sid]
                        if sre["state"] == 1:  # DISPATCHING
                            if sre["youngest_pos"] >= boundary_pos:
                                sre["state"] = 2  # SQUASHING
                                sre["boundary_pos"] = boundary_pos
                        elif sre["state"] == 2:  # SQUASHING
                            if boundary_pos < sre["boundary_pos"]:
                                sre["boundary_pos"] = boundary_pos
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
                        # P7: position-domain walk stop — the entry is no
                        # longer wrong-path of the current squash once its
                        # alloc position is at-or-older than the boundary.
                        # (Shape note — also true of the retired seqnum
                        # test this replaces: for a squashAll the stop
                        # fires on the slot just BELOW head, a
                        # retired/stale slot whose derived age equals
                        # last_retired; in a near-full ring that slot
                        # instead holds a live entry, the stop does not
                        # fire, and the walk's own head/loop bounds
                        # terminate it.  P7 preserves the shape; it did not
                        # introduce it.)
                        if (
                            _alloc_no_of(tid, entry.rob_idx)
                            <= s._state_squashed_pos[tid]
                        ):
                            s._state_done_squashing[tid] = True
                            break
                        # P7 (D6): the `squash_seq` stamp is DELETED — the
                        # free-on-complete gate (`reclaimed` bit + SRE union)
                        # owns free-once; a bare index stamp would be unsound
                        # across slot reuse.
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
                                    s._state_diag_stamp_cur_sq = (
                                        s._state_squashed_seqnum[tid]
                                    )
                                    s._state_diag_stamp_done_sq = (
                                        s._state_done_squashing[tid]
                                    )
                        entry.is_squashed = True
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
                                        # value (ADR 0050: retire-time record;
                                        # no CSRFile commit write).
                                        entry.dest_fflags_val = (
                                            wb.wb_rob_update_fflags_val[i]
                                        )
                                    found = True
                                    break
                s._pending_wb_update = None

            # 6. Process insert (spec Section 3.1, ADR 0005: allocated_new)
            if s._pending_insert_req is not None:
                ireq = s._pending_insert_req
                itid = ireq.rob_insert_thread
                if itid < s._cfg_max_threads:
                    vcounts = list(s._state_count)
                    vtail = s._state_tail_ptr[itid]
                    # P7: running alloc position for this bundle (mirrors the
                    # insert method's work_alloc; committed back below).
                    vac = s._state_alloc_count[itid]
                    # P8 (ruling D7): local window-generation counter for
                    # this bundle; every time the alloc pointer wraps
                    # (max_e-1 -> 0) the generation advances.  At most one
                    # wrap per bundle (insert_width < max_e).
                    vgen = s._state_ckpt_gen[itid]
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
                                if vtail + 1 == max_e:
                                    # P8: alloc pointer wraps max_e-1 -> 0;
                                    # advance the window generation (2-bit).
                                    vgen = (vgen + 1) & 0x3
                                vtail = (vtail + 1) % max_e
                            if not (
                                squash_req is not None
                                and squash_req.tid == itid
                            ):
                                s._state_youngest_seqnum[itid] = inst.get(
                                    "ri_inst_seqnum", inst.get("seqnum", 0)
                                )
                            vac += 1
                            inserted_any = True
                    s._state_count[itid] = vcounts[itid]
                    s._state_tail_ptr[itid] = vtail
                    s._state_ckpt_gen[itid] = vgen
                    # P7: commit the bundle's allocation positions.
                    s._state_alloc_count[itid] = vac
                    if inserted_any:
                        s._state_entries_changed[itid] = True
                        if s._state_rob_status[itid] == 0:
                            s._state_rob_status[itid] = 1
                s._pending_insert_req = None

            # 6.5 ADR 0034 §2: Process pending SRE updates (allocations +
            # youngest updates) buffered by _rob_insert_method.  P7: the
            # updates carry the entry's alloc position.
            for i in range(2 * s._cfg_insert_width):
                if i >= s._pending_sre_count:
                    break
                (u_tid, u_sid, u_pos, is_alloc) = s._pending_sre_updates[i]
                if u_tid < s._cfg_max_threads and u_sid < s._cfg_num_sres:
                    sre = s._state_sre_list[u_tid][u_sid]
                    if is_alloc:
                        sre["state"] = 1  # DISPATCHING
                        sre["youngest_pos"] = u_pos
                        s._state_dispatching_sre_id[u_tid] = u_sid
                    else:
                        if sre["state"] == 1:
                            sre["youngest_pos"] = u_pos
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
                        # P7: record the retired entry's alloc position —
                        # the SRE drain's position-domain committed marker.
                        s._state_last_retired_alloc_no[rtid] = (
                            _alloc_no_of(rtid, lp)
                        )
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
                        # ADR 0046 §1: the ADR-0045 R4 ledger release block that
                        # used to sit here is DELETED with the ledger.  Its job
                        # is done by the SRE drain (step 7.5 below), which reads
                        # the SAME post-advance `committed_seqnum` in the SAME
                        # up_rob_ff pass: for every epoch the ledger's release
                        # and the SRE's drain coincide same-cycle (measured
                        # gap_n = 0, ADR-0046 §1).

            # 7.5 ADR 0034 §2: SRE drain detection — P7: an epoch is fully
            # drained when its youngest position has left the ROB, i.e. the
            # last retire's alloc position is at-or-past it (the position
            # image of `committed_seqnum >= youngest`).
            for tid in range(s._cfg_max_threads):
                for sid in range(s._cfg_num_sres):
                    sre = s._state_sre_list[tid][sid]
                    if sre["state"] == 2:
                        if (
                            s._state_last_retired_alloc_no[tid]
                            >= sre["youngest_pos"]
                        ):
                            sre["state"] = 0  # IDLE
                            sre["youngest_pos"] = 0
                            sre["boundary_pos"] = 0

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
        # P2 (plan-set 2026-09-05): carry the ROB slot index on the head
        # response (P1 identity plumbing — Commit fires nonSpecInstReady
        # with it; IQ/LSQ consumers re-key their release match on rob_idx).
        head_inst.robhi_rob_idx = entry.rob_idx
        # P7: the head's alloc position (commit-boundary LQ/SQ pop key).
        # Module-level helper — reach the construct-level position helper
        # through the exposed bound method.
        head_inst.robhi_alloc_no = s._alloc_no_of(entry.tid, entry.rob_idx)
        head_inst.robhi_tid = entry.tid
        head_inst.robhi_pc = entry.pc
        head_inst.robhi_bb_idx = entry.bb_idx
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
        # I6 (plan-set 2026-09-22, Fix 3): `None`-preserving.  The old `0`
        # fallback stamped an unstamped instruction with the identity of
        # whatever BB row 0 happened to be (the req-4 defect).
        entry.bb_idx = inst.get("ri_inst_bb_idx", inst.get("bb_idx", None))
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
                # Q31(b): the full descriptor tails (mtval2/mtinst) of an
                # I-side two-stage fault ride the fetch fault path here
                # (0/0 on single-stage / synthesized faults).
                fault_addr2=inst.get("ri_inst_fault_addr2", 0),
                fault_inst=inst.get("ri_inst_fault_inst", 0),
            )
        entry.branch_type = inst.get(
            "ri_inst_branch_type", inst.get("branch_type", 0)
        )
        entry.is_uncond = inst.get(
            "ri_inst_is_uncond", inst.get("is_uncond", False)
        )

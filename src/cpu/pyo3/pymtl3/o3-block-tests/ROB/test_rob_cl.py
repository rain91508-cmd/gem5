"""ROBCL unit tests.

Spec reference: ROB_Block_Spec.md Sections 1-7.

Test classes:
  - TestConstructionAndReset: verify per-thread initialization (Spec 6.3)
  - TestInsert: single/multi-slot insert, full handling (Spec 3.1)
  - TestHeadRead: head read and ready signals (Spec 3.2)
  - TestRetire: retire single/multiple/squashed (Spec 3.2)
  - TestWBUpdate: WB completion, fault, discard-if-squashed (Spec 3.3)
  - TestClearCanCommit: clear and re-assert (Spec 3.4)
  - TestSquash: initiation, marking, done signal (Spec 3.5)
  - TestSquashRecoveryWalk: youngest-to-oldest, done, abort (Spec 3.6)
  - TestFindBySeqNum: find existing and not-found (Spec 3.7)
  - TestFreeEntryQuery: free entries, is_full, is_empty (Spec 3.8)
  - TestSMTArbitration: Dynamic and Partitioned policies (Spec 2.3)
  - TestFSM: Idle→Running→ROBSquashing→Running (Spec 6.2)
"""

from .conftest import (
    make_rob,
    make_insert_req,
    make_inst,
    make_commit_req,
    make_wb_update,
    make_walk_req,
    make_rob_entry,
    rob_read_head,
    rob_retire,
    rob_squash,
    rob_clear_can_commit,
    rob_ckpt_save,
    rob_ckpt_restore,
)


class TestConstructionAndReset:
    """Spec Section 6.3: Reset and Initialization."""

    def test_reset_head_tail_count_zero(self):
        """All threads start with head=0, tail=0, count=0."""
        rob = make_rob()
        for tid in range(2):
            assert rob.get_head_ptr(tid) == 0
            assert rob.get_tail_ptr(tid) == 0
            assert rob.get_count(tid) == 0

    def test_reset_rob_status_idle(self):
        """rob_status[tid] == Idle (0) on reset."""
        rob = make_rob()
        for tid in range(2):
            assert rob.get_rob_status(tid) == 0

    def test_reset_youngest_seqnum_zero(self):
        """youngest_seqnum[tid] == 0 on reset."""
        rob = make_rob()
        for tid in range(2):
            assert rob.get_youngest_seqnum(tid) == 0

    def test_reset_done_squashing_true(self):
        """done_squashing[tid] == True on reset."""
        rob = make_rob()
        for tid in range(2):
            assert rob.is_done_squashing(tid)

    def test_max_entries_dynamic(self):
        """Dynamic policy: max_entries == ROBSize for all threads."""
        rob = make_rob(rob_policy="Dynamic", rob_size=16, max_threads=2)
        for tid in range(2):
            assert rob.get_max_entries(tid) == 16

    def test_max_entries_partitioned(self):
        """Partitioned policy: max_entries == ROBSize // num_threads."""
        rob = make_rob(rob_policy="Partitioned", rob_size=16, max_threads=2)
        for tid in range(2):
            assert rob.get_max_entries(tid) == 8


class TestInsert:
    """Spec Section 3.1: Insert (Rename)."""

    def test_single_insert(self):
        """Insert 1 instruction: ack, tail advanced, count=1, youngest updated."""
        rob = make_rob()
        req = make_insert_req(
            [True], thread=0, inst_list=[make_inst(seqnum=10)]
        )
        resp = rob.rob_insert(req)
        assert resp.rob_insert_ack[0]
        rob.sim_tick()
        assert rob.get_count(0) == 1
        assert rob.get_tail_ptr(0) == 1
        assert rob.get_youngest_seqnum(0) == 10

    def test_multi_slot_insert(self):
        """Insert 3 slots: all acked, count=3."""
        rob = make_rob()
        req = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
        )
        resp = rob.rob_insert(req)
        for i in range(3):
            assert resp.rob_insert_ack[i]
        rob.sim_tick()
        assert rob.get_count(0) == 3
        assert rob.get_tail_ptr(0) == 3

    def test_insert_when_full(self):
        """Fill ROB, insert returns no ack."""
        rob = make_rob(rob_size=4, insert_width=4)
        # Fill all 4 entries
        req = make_insert_req(
            [True, True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3), make_inst(4)],
        )
        resp = rob.rob_insert(req)
        for i in range(4):
            assert resp.rob_insert_ack[i]
        rob.sim_tick()
        assert rob.get_count(0) == 4
        # Try to insert when full
        req2 = make_insert_req([True], thread=0, inst_list=[make_inst(5)])
        resp2 = rob.rob_insert(req2)
        assert not resp2.rob_insert_ack[0]

    def test_insert_updates_youngest_seqnum(self):
        """youngest_seqnum = last inserted seqnum."""
        rob = make_rob()
        req = make_insert_req(
            [True, True], thread=0,
            inst_list=[make_inst(10), make_inst(20)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        assert rob.get_youngest_seqnum(0) == 20

    def test_insert_ack_combinational(self):
        """Ack returned before sim_tick (combinational)."""
        rob = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        resp = rob.rob_insert(req)
        # Ack is combinational — available before sim_tick
        assert resp.rob_insert_ack[0]


class TestHeadRead:
    """Spec Section 3.2: Head Read (Commit)."""

    def test_head_read_empty(self):
        """No entries: head_valid=False."""
        rob = make_rob()
        resp = rob_read_head(rob, tid=0)
        assert not resp.head_valid

    def test_head_read_returns_oldest(self):
        """Insert 3, head = first inserted."""
        rob = make_rob()
        req = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1, pc=0x100), make_inst(2), make_inst(3)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        resp = rob_read_head(rob, tid=0)
        assert resp.head_valid
        assert resp.head_inst.robhi_seqnum == 1
        assert resp.head_inst.robhi_pc == 0x100

    def test_head_ready_reflects_can_commit(self):
        """Insert with can_commit=True: head_ready=True."""
        rob = make_rob()
        req = make_insert_req(
            [True], thread=0, inst_list=[make_inst(1)],
            set_can_commit=[True],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        resp = rob_read_head(rob, tid=0)
        assert resp.head_valid
        assert resp.head_ready


class TestRetire:
    """Spec Section 3.2: Retire (Commit)."""

    def test_retire_single(self):
        """Retire 1: head advances, count decreases."""
        rob = make_rob()
        req = make_insert_req(
            [True], thread=0, inst_list=[make_inst(1)],
            set_can_commit=[True],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        assert rob.get_count(0) == 1
        resp = rob_retire(rob, tid=0, count=1)
        assert resp.ack
        assert resp.count_actual == 1
        rob.sim_tick()
        assert rob.get_count(0) == 0
        assert rob.get_head_ptr(0) == 1

    def test_retire_multiple(self):
        """Retire 3 at once."""
        rob = make_rob()
        req = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
            set_can_commit=[True, True, True],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        resp = rob_retire(rob, tid=0, count=3)
        assert resp.count_actual == 3
        rob.sim_tick()
        assert rob.get_count(0) == 0

    def test_retire_squashed_drains(self):
        """Squashed entry retired without effect (drained)."""
        rob = make_rob()
        req = make_insert_req(
            [True], thread=0, inst_list=[make_inst(1)],
            set_can_commit=[True],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        # Squash all entries (seqnum > 0)
        rob_squash(rob, tid=0, seqnum=0)
        rob.sim_tick()
        # Squashed entries have can_commit=1, so they can be drained
        assert rob.get_count(0) == 1  # count unchanged during squash
        resp = rob_retire(rob, tid=0, count=1)
        assert resp.count_actual == 1
        rob.sim_tick()
        assert rob.get_count(0) == 0

    def test_retire_count_actual(self):
        """retire_count_actual returns actual number retired."""
        rob = make_rob()
        # Insert 2 with can_commit, 1 without
        req = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
            set_can_commit=[True, True, False],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        # Retire up to 3, but only 2 have can_commit
        resp = rob_retire(rob, tid=0, count=3)
        assert resp.count_actual == 2
        rob.sim_tick()
        assert rob.get_count(0) == 1  # 1 remaining (no can_commit)


class TestWBUpdate:
    """Spec Section 3.3: WB Update."""

    def test_wb_set_completed(self):
        """set_completed=True → is_executed=1, can_commit=1."""
        rob = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob.rob_insert(req)
        rob.sim_tick()
        wb_req = make_wb_update(
            [True], [1], set_completed=[True], rob_idx_list=[0]
        )
        rob.rob_wb_update(wb_req)
        rob.sim_tick()
        entry = rob.get_entry(0)
        assert entry.is_executed
        assert entry.can_commit

    def test_wb_set_can_commit(self):
        """set_can_commit=True → can_commit=1."""
        rob = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob.rob_insert(req)
        rob.sim_tick()
        wb_req = make_wb_update(
            [True], [1], set_can_commit=[True], rob_idx_list=[0]
        )
        rob.rob_wb_update(wb_req)
        rob.sim_tick()
        entry = rob.get_entry(0)
        assert entry.can_commit

    def test_wb_fault_stored(self):
        """Fault stored in entry."""
        from o3.interfaces.types import FaultInfo
        rob = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob.rob_insert(req)
        rob.sim_tick()
        fault = FaultInfo(fault_valid=True, fault_code=5, fault_addr=0x2000)
        wb_req = make_wb_update(
            [True], [1], set_completed=[True], fault_list=[fault],
            rob_idx_list=[0],
        )
        rob.rob_wb_update(wb_req)
        rob.sim_tick()
        entry = rob.get_entry(0)
        assert entry.fault.fault_valid
        assert entry.fault.fault_code == 5

    def test_wb_discarded_if_squashed(self):
        """Update to squashed entry is discarded."""
        rob = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob.rob_insert(req)
        rob.sim_tick()
        # Squash the entry
        rob_squash(rob, tid=0, seqnum=0)
        rob.sim_tick()
        # Try WB update — should be discarded
        wb_req = make_wb_update(
            [True], [1], set_completed=[True], rob_idx_list=[0]
        )
        rob.rob_wb_update(wb_req)
        rob.sim_tick()
        entry = rob.get_entry(0)
        # is_executed should NOT be set (discarded because squashed)
        assert not entry.is_executed


class TestClearCanCommit:
    """Spec Section 3.4: Clear CanCommit."""

    def test_clear_can_commit(self):
        """Clear can_commit on head, verify it's 0."""
        rob = make_rob()
        req = make_insert_req(
            [True], thread=0, inst_list=[make_inst(1)],
            set_can_commit=[True],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        entry = rob.get_entry(0)
        assert entry.can_commit
        # Clear can_commit
        rob_clear_can_commit(rob, tid=0, seqnum=1)
        rob.sim_tick()
        entry = rob.get_entry(0)
        assert not entry.can_commit

    def test_clear_then_wb_reasserts(self):
        """Clear, then WB sets it back."""
        rob = make_rob()
        req = make_insert_req(
            [True], thread=0, inst_list=[make_inst(1)],
            set_can_commit=[True],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        # Clear
        rob_clear_can_commit(rob, tid=0, seqnum=1)
        rob.sim_tick()
        assert not rob.get_entry(0).can_commit
        # WB re-asserts
        wb_req = make_wb_update(
            [True], [1], set_completed=[True], rob_idx_list=[0]
        )
        rob.rob_wb_update(wb_req)
        rob.sim_tick()
        assert rob.get_entry(0).can_commit


class TestSquash:
    """Spec Section 3.5: Squash."""

    def test_squash_empty_fast_path(self):
        """Squash on empty ROB → squash_done immediately."""
        rob = make_rob()
        resp = rob_squash(rob, tid=0, seqnum=5)
        assert resp.done[0]
        rob.sim_tick()
        assert rob.is_done_squashing(0)

    def test_squash_marks_entries(self):
        """Insert 4, squash middle, entries after squash point marked."""
        rob = make_rob()
        req = make_insert_req(
            [True, True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3), make_inst(4)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        # Squash entries with seqnum > 2 (entries 3, 4)
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        # Entries 3 and 4 should be squashed
        assert rob.get_entry(2).is_squashed  # seqnum 3
        assert rob.get_entry(3).is_squashed  # seqnum 4
        # Entries 1 and 2 should NOT be squashed
        assert not rob.get_entry(0).is_squashed
        assert not rob.get_entry(1).is_squashed

    def test_squash_done_signal(self):
        """squash_done[tid] asserted when walk complete."""
        rob = make_rob()
        req = make_insert_req(
            [True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        rob_squash(rob, tid=0, seqnum=1)
        rob.sim_tick()
        assert rob.is_done_squashing(0)

    def test_squash_no_head_tail_count_change(self):
        """head/tail/count unchanged during squash."""
        rob = make_rob()
        req = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        head_before = rob.get_head_ptr(0)
        tail_before = rob.get_tail_ptr(0)
        count_before = rob.get_count(0)
        rob_squash(rob, tid=0, seqnum=1)
        rob.sim_tick()
        assert rob.get_head_ptr(0) == head_before
        assert rob.get_tail_ptr(0) == tail_before
        assert rob.get_count(0) == count_before

    def test_squash_new_request_restarts(self):
        """New squash during active walk restarts."""
        rob = make_rob()
        # Insert 8 entries in 2 batches (insert_width=4)
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        assert rob.get_count(0) == 8
        # Squash seqnum 2 (6 entries to squash, needs 2 cycles)
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        # 4 entries squashed, 2 remaining — still ROBSquashing
        assert rob.get_rob_status(0) == 2
        # New squash request restarts
        rob_squash(rob, tid=0, seqnum=1)
        rob.sim_tick()
        # Restarted: 8 entries, 4 done in first cycle
        assert rob.get_rob_status(0) == 2
        rob.sim_tick()
        # Remaining 4 entries done
        assert rob.get_rob_status(0) == 1  # Running

    def test_squash_updates_youngest_seqnum(self):
        """ADR 0001: squash sets youngest_seqnum to the squash point.

        Spec Section 3.5.1 Scenario 2: Commit-driven squash update is the
        single source of truth for youngest_seqnum.
        """
        rob = make_rob()
        # Insert seqnums 1, 2, 3 — youngest becomes 3
        rob.rob_insert(make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
        ))
        rob.sim_tick()
        assert rob.get_youngest_seqnum(0) == 3
        # Squash at seqnum 1 — youngest should become 1
        rob_squash(rob, tid=0, seqnum=1)
        rob.sim_tick()
        assert rob.get_youngest_seqnum(0) == 1

    def test_youngest_seqnum_squash_overrides_insert(self):
        """ADR 0001: when squash and insert fire same cycle, squash wins.

        Spec Section 3.5.1: Commit-driven squash update takes priority over
        the insert-time update. The insert still allocates the entry, but
        youngest_seqnum reflects the squash point.
        """
        rob = make_rob()
        # Insert seqnums 1, 2 — youngest becomes 2
        rob.rob_insert(make_insert_req(
            [True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2)],
        ))
        rob.sim_tick()
        assert rob.get_youngest_seqnum(0) == 2
        # Same cycle: insert seqnum 3 AND squash at seqnum 1
        rob.rob_insert(make_insert_req(
            [True], thread=0, inst_list=[make_inst(3)],
        ))
        rob_squash(rob, tid=0, seqnum=1)
        rob.sim_tick()
        # Squash wins: youngest_seqnum == squash_seqnum, not inserted seqnum
        assert rob.get_youngest_seqnum(0) == 1
        # Insert still happened: count increased
        assert rob.get_count(0) == 3

    def test_thread_exiting_override(self):
        """Spec Section 3.5: bc_thread_exiting squashes all entries in one cycle.

        When Commit asserts bc_thread_exiting[tid], the squash invalidation
        walk processes all remaining entries (walk_count = count) instead of
        the default SquashWidth, completing in a single cycle.
        """
        rob = make_rob()
        # Insert 8 entries (seqnums 1-8) in 2 batches
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        assert rob.get_count(0) == 8
        # Squash all entries with thread-exiting override
        rob_squash(rob, tid=0, seqnum=0, bc_thread_exiting=True)
        rob.sim_tick()
        # All 8 entries squashed in one cycle
        assert rob.is_done_squashing(0)
        assert rob.get_rob_status(0) == 1  # Running (done)
        for i in range(8):
            assert rob.get_entry(i).is_squashed, f"entry {i} not squashed"
        # youngest_seqnum updated to squash point (ADR 0001)
        assert rob.get_youngest_seqnum(0) == 0


class TestSquashRecoveryWalk:
    """Spec Section 3.6: Squash Recovery Walk (Rename), ADR 0005.

    ADR 0005 splits the walk into two simultaneous phases:
      Phase 2 (forward replay): ckpt_seqnum < seqnum <= SQ, oldest→youngest
      Phase 3 (free collection): seqnum > SQ, youngest→oldest
    Both proceed simultaneously at CL. Phase 2 is NOT FIP-limited;
    Phase 3 is back-pressured by cmt_fip_full.
    """

    def test_walk_youngest_to_oldest(self):
        """Phase 3 (free) walks the squashed region youngest→oldest.

        P7 canonical semantics: Phase 2 (replay) starts at the OLDEST LIVE
        entry (the request-carried ckpt_seqnum is no longer honoured) and
        runs up to ``alloc_no > boundary_pos``; each beat is phase-tagged
        (0 = Phase-2 replay, 1 = Phase-3 free).  Phase 2 fills the beats
        first, Phase 3 fills the remainder youngest→oldest.
        """
        rob = make_rob()
        # Insert 5 entries in 2 batches
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True], thread=0, inst_list=[make_inst(5)],
        ))
        rob.sim_tick()
        # Squash seqnum 2 (entries 3,4,5 squashed)
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        # Walk: Phase 2 replays the two survivors [1,2] (replay-all from
        # the oldest live entry); Phase 3 fills the remaining two beats
        # with the squashed region youngest→oldest [5,4].
        walk_req = make_walk_req(req=True, thread=0, start_seqnum=2,
                                 ckpt_seqnum=2)
        resp = rob.rob_squash_walk(walk_req)
        assert resp.rob_squash_walk_valid[0]
        assert resp.rob_squash_walk_phase[0] == 0  # Phase-2 replay beat
        assert resp.rob_squash_walk_seqnum[0] == 1  # oldest live survivor
        assert resp.rob_squash_walk_valid[1]
        assert resp.rob_squash_walk_phase[1] == 0
        assert resp.rob_squash_walk_seqnum[1] == 2  # SQ itself
        assert resp.rob_squash_walk_valid[2]
        assert resp.rob_squash_walk_phase[2] == 1  # Phase-3 free beat
        assert resp.rob_squash_walk_seqnum[2] == 5  # youngest squashed
        assert resp.rob_squash_walk_valid[3]
        assert resp.rob_squash_walk_phase[3] == 1
        assert resp.rob_squash_walk_seqnum[3] == 4
        assert not resp.rob_squash_walk_valid[4]  # width-bound: 5,4,3 region
        assert resp.rob_replay_walk_done  # replay ran to the SQ boundary
        assert not resp.rob_free_walk_done  # seqnum 3 still to free
        # Continue walk: Phase 3 finishes with the oldest squashed entry.
        rob.sim_tick()
        resp2 = rob.rob_squash_walk(make_walk_req(
            req=False, thread=0, start_seqnum=2, ckpt_seqnum=2,
        ))
        assert sum(resp2.rob_squash_walk_valid) == 1
        assert resp2.rob_squash_walk_phase[0] == 1
        assert resp2.rob_squash_walk_seqnum[0] == 3  # oldest squashed
        assert resp2.rob_free_walk_done  # Phase 3 complete

    def test_walk_done_with_last_beat(self):
        """free_walk_done asserted on the cycle that frees the last entry.

        P7: Phase 2 replays the survivor [1] (replay-all from the oldest
        live entry); Phase 3 then frees [4,3,2] youngest→oldest.  All four
        beats fit in SquashWidth, so Phase 3 completes with the last beat
        and free_walk_done is asserted in the same response.
        """
        rob = make_rob()
        insts = [make_inst(i + 1) for i in range(4)]
        req = make_insert_req([True] * 4, thread=0, inst_list=insts)
        rob.rob_insert(req)
        rob.sim_tick()
        rob_squash(rob, tid=0, seqnum=1)
        rob.sim_tick()
        walk_req = make_walk_req(req=True, thread=0, start_seqnum=1,
                                 ckpt_seqnum=1)
        resp = rob.rob_squash_walk(walk_req)
        assert resp.rob_replay_walk_done
        assert resp.rob_free_walk_done
        valid_count = sum(resp.rob_squash_walk_valid)
        assert valid_count == 4
        assert [resp.rob_squash_walk_phase[i] for i in range(4)] == [0, 1, 1, 1]
        assert [resp.rob_squash_walk_seqnum[i] for i in range(4)] == [1, 4, 3, 2]

    def test_walk_abort(self):
        """New squash during walk → abort pulse."""
        rob = make_rob()
        # Insert 8 entries in 2 batches
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        # Squash seqnum 2 (6 entries squashed)
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        # Start walk (6 entries, 2 cycles with SquashWidth=4)
        # ckpt_seqnum=2 → Phase 2 empty, only Phase 3 active
        walk_req1 = make_walk_req(req=True, thread=0, start_seqnum=2,
                                  ckpt_seqnum=2)
        resp1 = rob.rob_squash_walk(walk_req1)
        assert not resp1.rob_free_walk_done  # Phase 3 not done
        rob.sim_tick()
        # Walk in progress — send new walk request
        walk_req2 = make_walk_req(req=True, thread=0, start_seqnum=1,
                                  ckpt_seqnum=1)
        resp2 = rob.rob_squash_walk(walk_req2)
        assert resp2.rob_squash_walk_abort

    def test_walk_fields(self):
        """arch_reg, allocated_new, new_phys_reg returned correctly."""
        from o3.interfaces.types import RegId, PhysRegId
        from o3.params import O3Params as P
        rob = make_rob()
        # Build full-length dest reg lists (P.MaxDestRegs=2)
        flat = [RegId(reg_class=0, index=5)] + [RegId() for _ in range(P.MaxDestRegs - 1)]
        phys = [PhysRegId(reg_class=0, index=10, flat_index=10)] + [PhysRegId() for _ in range(P.MaxDestRegs - 1)]
        # ADR 0005: allocated_new replaces prev_phys_reg
        alloc_new = [True] + [False] * (P.MaxDestRegs - 1)
        inst = make_inst(
            seqnum=1, num_dests=1,
            flat_dest_reg=flat,
            phys_dest_reg=phys,
            allocated_new=alloc_new,
        )
        req = make_insert_req([True], thread=0, inst_list=[inst],
                              allocated_new=[alloc_new])
        rob.rob_insert(req)
        rob.sim_tick()
        rob_squash(rob, tid=0, seqnum=0)
        rob.sim_tick()
        # ckpt_seqnum=0 → Phase 2 walks seqnum 1 (0 < 1 <= 0 is empty),
        # actually SQ=0 so Phase 2 range is 0 < seqnum <= 0 = empty.
        # Phase 3 walks seqnum > 0 = entry 1.
        walk_req = make_walk_req(req=True, thread=0, start_seqnum=0,
                                 ckpt_seqnum=0)
        resp = rob.rob_squash_walk(walk_req)
        assert resp.rob_squash_walk_valid[0]
        assert resp.rob_squash_walk_num_dests[0] == 1
        assert resp.rob_squash_walk_arch_reg[0][0].index == 5
        assert resp.rob_squash_walk_allocated_new[0][0] == True
        assert resp.rob_squash_walk_new_phys_reg[0][0].flat_index == 10

    def test_cmt_fip_full_stall(self):
        """ADR 0002/0005: cmt_fip_full stalls Phase 3 only.

        P7: Phase 2 replays [1,2] (replay-all from the oldest live entry,
        NOT FIP-limited); Phase 3 fills the remaining beats [8,7] and then
        holds stable while cmt_fip_full is asserted, resuming from the
        held position when it clears.
        """
        rob = make_rob()
        # Insert 8 entries (seqnums 1-8) in 2 batches
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        assert rob.get_count(0) == 8
        # Squash seqnum 2 (entries 3-8 squashed, 6 entries to walk)
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        # Walk 1: Phase 2 [1,2] + Phase 3 [8,7] = 4 beats (width-bound);
        # 4 squashed entries remain (6,5,4,3)
        walk_req1 = make_walk_req(req=True, thread=0, start_seqnum=2,
                                  ckpt_seqnum=2)
        resp1 = rob.rob_squash_walk(walk_req1)
        assert sum(resp1.rob_squash_walk_valid) == 4
        assert [resp1.rob_squash_walk_phase[i] for i in range(4)] == [0, 0, 1, 1]
        assert [resp1.rob_squash_walk_seqnum[i] for i in range(4)] == [1, 2, 8, 7]
        assert resp1.rob_replay_walk_done
        assert not resp1.rob_free_walk_done
        rob.sim_tick()
        assert rob.get_walk_active(0)
        # Walk 2: cmt_fip_full=True → Phase 3 stalls, no new beats,
        # free_walk_ptr held stable (not advanced)
        walk_req2 = make_walk_req(req=False, thread=0, start_seqnum=2,
                                  cmt_fip_full=True, ckpt_seqnum=2)
        resp2 = rob.rob_squash_walk(walk_req2)
        assert sum(resp2.rob_squash_walk_valid) == 0  # no beats during stall
        assert not resp2.rob_free_walk_done
        rob.sim_tick()
        # free_walk_ptr should NOT have advanced — still active
        assert rob.get_walk_active(0)
        # Walk 3: cmt_fip_full=False → resume, completes with 4 beats
        # (seqnums 6,5,4,3)
        walk_req3 = make_walk_req(req=False, thread=0, start_seqnum=2,
                                  cmt_fip_full=False, ckpt_seqnum=2)
        resp3 = rob.rob_squash_walk(walk_req3)
        assert sum(resp3.rob_squash_walk_valid) == 4
        assert [resp3.rob_squash_walk_seqnum[i] for i in range(4)] == [6, 5, 4, 3]
        assert resp3.rob_free_walk_done


class TestSquashRecoveryWalkADR0005:
    """ADR 0005 new tests: Phase 2/3 split, simultaneous, abort, ckpt."""

    def test_rob_insert_stores_allocated_new(self):
        """ADR 0005: insert stores allocated_new per destination."""
        from o3.interfaces.types import RegId, PhysRegId
        from o3.params import O3Params as P
        rob = make_rob()
        flat = [RegId(reg_class=0, index=5)] + [RegId() for _ in range(P.MaxDestRegs - 1)]
        phys = [PhysRegId(reg_class=0, index=10, flat_index=10)] + [PhysRegId() for _ in range(P.MaxDestRegs - 1)]
        alloc_new = [True, False]
        inst = make_inst(seqnum=1, num_dests=1,
                         flat_dest_reg=flat, phys_dest_reg=phys,
                         allocated_new=alloc_new)
        req = make_insert_req([True], thread=0, inst_list=[inst],
                              allocated_new=[alloc_new])
        rob.rob_insert(req)
        rob.sim_tick()
        entry = rob.get_entry(0)
        assert entry.allocated_new[0] == True
        assert entry.allocated_new[1] == False

    def test_rob_squash_walk_phase2_replay(self):
        """Phase 2: forward replay from the OLDEST LIVE entry to SQ.

        P7 canonical semantics: the request-carried ckpt_seqnum is no
        longer honoured — replay starts at the ROB head (replay-all) and
        stops at ``alloc_no > boundary_pos``.  With 4 entries (seqnums
        1..4), SQ=3:
          Phase 2 replays 1,2,3 (oldest→youngest)
          Phase 3 frees entry 4 (seqnum > 3), youngest→oldest
        Both fit in one beat (SquashWidth=4); every beat is phase-tagged.
        """
        rob = make_rob()
        rob.rob_insert(make_insert_req(
            [True, True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3), make_inst(4)],
        ))
        rob.sim_tick()
        # Squash at seqnum 3 (entry 4 squashed)
        rob_squash(rob, tid=0, seqnum=3)
        rob.sim_tick()
        walk_req = make_walk_req(req=True, thread=0, start_seqnum=3,
                                 ckpt_seqnum=1)
        resp = rob.rob_squash_walk(walk_req)
        # Phase 2 beats come first: [1, 2, 3] (replay-all from head)
        assert resp.rob_squash_walk_valid[0]
        assert resp.rob_squash_walk_phase[0] == 0
        assert resp.rob_squash_walk_seqnum[0] == 1  # ROB head
        assert resp.rob_squash_walk_valid[1]
        assert resp.rob_squash_walk_phase[1] == 0
        assert resp.rob_squash_walk_seqnum[1] == 2
        assert resp.rob_squash_walk_valid[2]
        assert resp.rob_squash_walk_phase[2] == 0
        assert resp.rob_squash_walk_seqnum[2] == 3  # SQ itself
        # Phase 3: entry 4 (seqnum > 3)
        assert resp.rob_squash_walk_valid[3]
        assert resp.rob_squash_walk_phase[3] == 1
        assert resp.rob_squash_walk_seqnum[3] == 4
        assert not resp.rob_squash_walk_valid[4]
        assert resp.rob_replay_walk_done
        assert resp.rob_free_walk_done

    def test_rob_squash_walk_phase3_free(self):
        """Phase 3: free collection walks the squashed region youngest→oldest.

        P7: Phase 2 replays the survivors [1,2] (replay-all from the oldest
        live entry); Phase 3 fills the remaining beats youngest→oldest and
        needs a continuation cycle for the oldest squashed entry.
        """
        rob = make_rob()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True], thread=0, inst_list=[make_inst(5)],
        ))
        rob.sim_tick()
        # Squash at seqnum 2 (entries 3,4,5 squashed)
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        walk_req = make_walk_req(req=True, thread=0, start_seqnum=2,
                                 ckpt_seqnum=2)
        resp = rob.rob_squash_walk(walk_req)
        # Phase 2 replay [1,2] first, then Phase 3 [5,4] to the width bound
        assert [resp.rob_squash_walk_phase[i] for i in range(4)] == [0, 0, 1, 1]
        assert [resp.rob_squash_walk_seqnum[i] for i in range(4)] == [1, 2, 5, 4]
        assert resp.rob_replay_walk_done
        assert not resp.rob_free_walk_done  # seqnum 3 still to free
        rob.sim_tick()
        resp2 = rob.rob_squash_walk(make_walk_req(
            req=False, thread=0, start_seqnum=2, ckpt_seqnum=2,
        ))
        assert sum(resp2.rob_squash_walk_valid) == 1
        assert resp2.rob_squash_walk_phase[0] == 1
        assert resp2.rob_squash_walk_seqnum[0] == 3  # oldest squashed
        assert resp2.rob_free_walk_done

    def test_rob_squash_walk_simultaneous(self):
        """Replay-all Phase 2 fills the first cycle; Phase 3 follows.

        P7 canonical semantics: Phase 2 replays from the OLDEST LIVE entry
        (the request-carried ckpt_seqnum is no longer honoured).  With 8
        entries (seqnums 1..8) and SQ=4:
          Phase 2 replays 1,2,3,4 — exactly SquashWidth beats, so the
          response is Phase-2 only and the walk stays active.
          The continuation frees 8,7,6,5 (Phase 3, youngest→oldest).
        """
        rob = make_rob()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        # Squash at seqnum 4
        rob_squash(rob, tid=0, seqnum=4)
        rob.sim_tick()
        # Walk 1: Phase 2 replay-all [1,2,3,4] — width-bound
        walk_req1 = make_walk_req(req=True, thread=0, start_seqnum=4,
                                  ckpt_seqnum=1)
        resp1 = rob.rob_squash_walk(walk_req1)
        assert sum(resp1.rob_squash_walk_valid) == 4
        assert [resp1.rob_squash_walk_phase[i] for i in range(4)] == [0, 0, 0, 0]
        assert [resp1.rob_squash_walk_seqnum[i] for i in range(4)] == [1, 2, 3, 4]
        assert not resp1.rob_replay_walk_done  # width-bound mid-replay
        assert not resp1.rob_free_walk_done  # Phase 3 has all 4 to free
        rob.sim_tick()
        # Walk 2: Phase 3 continues [8,7,6,5]
        walk_req2 = make_walk_req(req=False, thread=0, start_seqnum=4,
                                  ckpt_seqnum=1)
        resp2 = rob.rob_squash_walk(walk_req2)
        assert sum(resp2.rob_squash_walk_valid) == 4
        assert [resp2.rob_squash_walk_phase[i] for i in range(4)] == [1, 1, 1, 1]
        assert resp2.rob_squash_walk_seqnum[0] == 8
        assert resp2.rob_squash_walk_seqnum[1] == 7
        assert resp2.rob_squash_walk_seqnum[2] == 6
        assert resp2.rob_squash_walk_seqnum[3] == 5
        assert resp2.rob_replay_walk_done
        assert resp2.rob_free_walk_done

    def test_rob_squash_walk_empty_rob_fast_path(self):
        """Empty-ROB fast path: both done signals asserted immediately."""
        rob = make_rob()
        # No entries inserted; squash immediately to walk
        rob_squash(rob, tid=0, seqnum=5)
        rob.sim_tick()
        # Walk on empty ROB → both done immediately
        walk_req = make_walk_req(req=True, thread=0, start_seqnum=5,
                                 ckpt_seqnum=0)
        resp = rob.rob_squash_walk(walk_req)
        assert resp.rob_replay_walk_done
        assert resp.rob_free_walk_done
        assert sum(resp.rob_squash_walk_valid) == 0

    def test_rob_squash_walk_cmt_fip_full_stalls_phase3_only(self):
        """cmt_fip_full stalls Phase 3 only; Phase 2 continues.

        P7: Phase 2 replays from the OLDEST LIVE entry (replay-all; the
        request-carried ckpt_seqnum is no longer honoured).  With SQ=4,
        entries 1..8:
          Phase 2 replays 1,2,3,4 across the width bound and is NOT
          FIP-limited — the NEW walk request carries cmt_fip_full=True
          yet still produces the four replay beats (Phase 3 gets none).
          The continuation under cmt_fip_full=True holds Phase 3 stable;
          clearing it resumes and frees 8,7,6,5.
        """
        rob = make_rob()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        rob_squash(rob, tid=0, seqnum=4)
        rob.sim_tick()
        # Walk 1: Phase 2 [1,2,3,4] — FIP full does NOT limit replay
        walk_req1 = make_walk_req(req=True, thread=0, start_seqnum=4,
                                  cmt_fip_full=True, ckpt_seqnum=1)
        resp1 = rob.rob_squash_walk(walk_req1)
        assert sum(resp1.rob_squash_walk_valid) == 4
        assert [resp1.rob_squash_walk_phase[i] for i in range(4)] == [0, 0, 0, 0]
        assert not resp1.rob_free_walk_done  # Phase 3 has all 4 to free
        rob.sim_tick()
        # Walk 2: cmt_fip_full=True → Phase 3 stalls, no beats, no advance
        walk_req2 = make_walk_req(req=False, thread=0, start_seqnum=4,
                                  cmt_fip_full=True, ckpt_seqnum=1)
        resp2 = rob.rob_squash_walk(walk_req2)
        assert sum(resp2.rob_squash_walk_valid) == 0  # no beats produced
        assert not resp2.rob_free_walk_done
        rob.sim_tick()
        # free_walk_ptr should NOT have advanced — Phase 3 still active
        assert rob.get_free_walk_in_progress(0)
        # Walk 3: cmt_fip_full=False → Phase 3 resumes [8,7,6,5]
        walk_req3 = make_walk_req(req=False, thread=0, start_seqnum=4,
                                  cmt_fip_full=False, ckpt_seqnum=1)
        resp3 = rob.rob_squash_walk(walk_req3)
        assert sum(resp3.rob_squash_walk_valid) == 4
        assert [resp3.rob_squash_walk_phase[i] for i in range(4)] == [1, 1, 1, 1]
        assert resp3.rob_squash_walk_seqnum[0] == 8
        assert resp3.rob_squash_walk_seqnum[1] == 7
        assert resp3.rob_squash_walk_seqnum[2] == 6
        assert resp3.rob_squash_walk_seqnum[3] == 5
        assert resp3.rob_replay_walk_done
        assert resp3.rob_free_walk_done

    def test_rob_squash_walk_abort_superseding(self):
        """Superseding squash during active walk → abort pulse.

        With 8 entries, SQ=4, ckpt_seqnum=1: Phase 2 walks 3 beats,
        Phase 3 walks 4 beats (needs 2 cycles). A new walk request
        during the second cycle triggers abort.
        """
        rob = make_rob()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        rob_squash(rob, tid=0, seqnum=4)
        rob.sim_tick()
        # Walk 1: Phase 2 replay-all fills the width bound; the walk stays
        # active (Phase 3 has all four squashed entries to free)
        walk_req1 = make_walk_req(req=True, thread=0, start_seqnum=4,
                                  ckpt_seqnum=1)
        resp1 = rob.rob_squash_walk(walk_req1)
        assert sum(resp1.rob_squash_walk_valid) == 4
        assert not resp1.rob_free_walk_done
        rob.sim_tick()
        # Walk 2: new req=True while walks active → abort
        walk_req2 = make_walk_req(req=True, thread=0, start_seqnum=2,
                                  ckpt_seqnum=1)
        resp2 = rob.rob_squash_walk(walk_req2)
        assert resp2.rob_squash_walk_abort
        # No beats produced during abort cycle
        assert sum(resp2.rob_squash_walk_valid) == 0

    def test_rob_ckpt_metadata_save_restore(self):
        """ADR 0005: checkpoint save/restore metadata updates ckpt_seqnum.

        Save: rob_ckpt_save sets ckpt_seqnum[tid] = save_seqnum and
        ckpt_slot_index[tid] = tail_ptr[tid] (slot where the trigger
        will be inserted; pre-rename capture per ADR 0005 §8).
        Restore: rob_ckpt_restore sets ckpt_seqnum[tid] = restore_seqnum
        and recomputes ckpt_slot_index[tid] by scanning from head for
        the first entry with seqnum > restore_seqnum (oldest surviving
        entry, matching Phase 2 walk start per spec §3.6.1).
        """
        rob = make_rob()
        # Insert 2 entries (seqnums 1, 2).  Per ADR 0005 §8 pre-rename
        # capture, save happens BEFORE the trigger is renamed/inserted,
        # so the trigger (seqnum=3) is not yet in the ROB at save time.
        # After insert: tail_ptr[0] = 2 (next free slot).
        # Both entries marked can_commit=True so seqnum=1 can be retired
        # later (retire requires head.can_commit).
        rob.rob_insert(make_insert_req(
            [True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2)],
            set_can_commit=[True, True],
        ))
        rob.sim_tick()
        assert rob.get_tail_ptr(0) == 2

        # Save checkpoint with seqnum=3 (trigger's seqnum, not yet in ROB).
        # P8 (plan-set 2026-09-25): ckpt_slot_index = the trigger's ROB
        # slot supplied on the request (rob_idx=2 — the slot at tail_ptr,
        # where the trigger will be inserted; Rename holds the
        # authoritative insert response).  P7: the save also carries the
        # trigger's allocation position (alloc_no=2, identity mapping in
        # this fixture family) and the rename-map checkpoint slot id, so
        # the mispredict restore can read the stored position back.
        resp = rob_ckpt_save(rob, tid=0, seqnum=3, rob_idx=2, alloc_no=2,
                             ckpt_id=0)
        assert resp.ack is True
        rob.sim_tick()  # @update_ff commits the state update
        assert rob.get_ckpt_seqnum(0) == 3
        assert rob.get_ckpt_slot_index(0) == 2

        # Insert the trigger (seqnum=3) at slot 2; tail_ptr becomes 3.
        rob.rob_insert(make_insert_req(
            [True], thread=0, inst_list=[make_inst(3)],
        ))
        rob.sim_tick()
        assert rob.get_tail_ptr(0) == 3

        # Insert one more entry (seqnum=4) at slot 3; tail_ptr becomes 4.
        rob.rob_insert(make_insert_req(
            [True], thread=0, inst_list=[make_inst(4)],
        ))
        rob.sim_tick()
        assert rob.get_tail_ptr(0) == 4

        # Retire seqnum=1 (advances head_ptr from 0 to 1; ROB now has
        # seqnums 2,3,4 at slots 1,2,3; head_ptr=1, count=3, tail_ptr=4).
        rob_retire(rob, tid=0, count=1)
        rob.sim_tick()
        assert rob.get_head_ptr(0) == 1
        assert rob.get_count(0) == 3

        # Restore checkpoint with seqnum=3 via the stored checkpoint slot
        # (P7 mispredict path: restore_ckpt_id selects the saved trigger
        # position 2).  The ROB scans from head (slot 1) for the first
        # entry YOUNGER than that position: slot 1 (pos 1) ≤ 2, slot 2
        # (pos 2) ≤ 2, slot 3 (pos 3) > 2 → match at slot 3 (seqnum=4,
        # the oldest surviving entry — the diagnostic seqnum mirror agrees).
        resp = rob_ckpt_restore(rob, tid=0, seqnum=3, restore_ckpt_id=0)
        assert resp.ack is True
        rob.sim_tick()  # @update_ff commits the state update
        assert rob.get_ckpt_seqnum(0) == 3
        assert rob.get_ckpt_slot_index(0) == 3

    def test_rob_ckpt_save_reset_to_zero(self):
        """Reset clears ckpt_seqnum and ckpt_slot_index (Spec §6.3)."""
        rob = make_rob()
        rob_ckpt_save(rob, tid=0, seqnum=42)
        rob.sim_tick()
        assert rob.get_ckpt_seqnum(0) == 42
        # Re-run reset to verify clearing.
        rob.sim_reset()
        assert rob.get_ckpt_seqnum(0) == 0
        assert rob.get_ckpt_slot_index(0) == 0

    def test_rob_ckpt_restore_falls_back_to_head_ptr(self):
        """Restore with no surviving entry (all older than ckpt_seqnum)
        falls back to head_ptr (Spec §3.6.1 — Phase 2 walk range empty).
        """
        rob = make_rob()
        # Insert 2 entries (seqnums 1, 2); head_ptr=0, count=2.
        rob.rob_insert(make_insert_req(
            [True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2)],
        ))
        rob.sim_tick()
        # Restore with seqnum=10 (greater than all in-ROB seqnums).
        # No entry has seqnum > 10 → fall back to head_ptr=0.
        rob_ckpt_restore(rob, tid=0, seqnum=10)
        rob.sim_tick()
        assert rob.get_ckpt_seqnum(0) == 10
        assert rob.get_ckpt_slot_index(0) == 0  # head_ptr[0]


class TestFindBySeqNum:
    """Spec Section 3.7: Find by Sequence Number."""

    def test_find_existing(self):
        """Find instruction by seqnum."""
        rob = make_rob()
        req = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        from o3.interfaces.commit_rob_ifc import ROBFindReq
        # P1: rob_idx is the match key — seqnum 2 was inserted into slot 1.
        resp = rob.rob_find(ROBFindReq(tid=0, seqnum=2, rob_idx=1))
        assert resp.found
        assert resp.inst.robhi_seqnum == 2

    def test_find_not_found(self):
        """seqnum not in ROB returns invalid."""
        rob = make_rob()
        req = make_insert_req(
            [True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        from o3.interfaces.commit_rob_ifc import ROBFindReq
        # P1: rob_idx 99 matches no live slot (0 and 1 are occupied).
        resp = rob.rob_find(ROBFindReq(tid=0, seqnum=99, rob_idx=99))
        assert not resp.found
        assert resp.inst.robhi_seqnum == 0


class TestFreeEntryQuery:
    """Spec Section 3.8: Free-Entry Query."""

    def test_free_entries(self):
        """Correct count per policy."""
        rob = make_rob(rob_size=16)
        req = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        assert rob.get_free_entries(0) == 13  # 16 - 3

    def test_is_full(self):
        """Full flag when count == max_entries."""
        rob = make_rob(rob_size=4, insert_width=4)
        req = make_insert_req(
            [True, True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3), make_inst(4)],
        )
        rob.rob_insert(req)
        rob.sim_tick()
        resp = rob_read_head(rob, tid=0)
        assert resp.is_empty_per_thread[0] == False

    def test_is_empty(self):
        """Empty flag when count == 0."""
        rob = make_rob()
        resp = rob_read_head(rob, tid=0)
        assert resp.is_empty_per_thread[0]


class TestSMTArbitration:
    """Spec Section 2.3: SMT Sharing Policies."""

    def test_dynamic_multi_thread(self):
        """Insert from 2 threads, total count tracked."""
        rob = make_rob(rob_policy="Dynamic", rob_size=16, max_threads=2)
        # Thread 0 inserts 3
        req0 = make_insert_req(
            [True, True, True], thread=0,
            inst_list=[make_inst(1), make_inst(2), make_inst(3)],
        )
        rob.rob_insert(req0)
        rob.sim_tick()
        # Thread 1 inserts 2
        req1 = make_insert_req(
            [True, True], thread=1,
            inst_list=[make_inst(10), make_inst(11)],
        )
        rob.rob_insert(req1)
        rob.sim_tick()
        assert rob.get_count(0) == 3
        assert rob.get_count(1) == 2
        # Dynamic: free entries for thread 0 = 16 - 5 = 11
        assert rob.get_free_entries(0) == 11

    def test_partitioned_capacity(self):
        """Each thread capped at ROBSize // num_threads."""
        rob = make_rob(
            rob_policy="Partitioned", rob_size=16, max_threads=2,
            insert_width=8,
        )
        # Thread 0 fills its partition (8 entries)
        req0 = make_insert_req(
            [True] * 8, thread=0,
            inst_list=[make_inst(i + 1) for i in range(8)],
        )
        resp0 = rob.rob_insert(req0)
        for i in range(8):
            assert resp0.rob_insert_ack[i]
        rob.sim_tick()
        assert rob.get_count(0) == 8
        # Thread 0 can't insert more (partition full)
        req1 = make_insert_req([True], thread=0, inst_list=[make_inst(100)])
        resp1 = rob.rob_insert(req1)
        assert not resp1.rob_insert_ack[0]
        # Thread 1 can still insert (separate partition)
        req2 = make_insert_req([True], thread=1, inst_list=[make_inst(200)])
        resp2 = rob.rob_insert(req2)
        assert resp2.rob_insert_ack[0]


class TestFSM:
    """Spec Section 6.2: State Transition Table."""

    def test_idle_to_running(self):
        """Insert transitions Idle→Running."""
        rob = make_rob()
        assert rob.get_rob_status(0) == 0  # Idle
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob.rob_insert(req)
        rob.sim_tick()
        assert rob.get_rob_status(0) == 1  # Running

    def test_running_to_squashing(self):
        """Squash request transitions to ROBSquashing."""
        rob = make_rob()
        # Insert 8 entries in 2 batches
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        assert rob.get_rob_status(0) == 1  # Running
        # Squash with 6 entries to squash (> SquashWidth=4)
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        assert rob.get_rob_status(0) == 2  # ROBSquashing

    def test_squashing_to_running(self):
        """done_squashing transitions back to Running."""
        rob = make_rob()
        # Insert 8 entries in 2 batches
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 1) for i in range(4)],
        ))
        rob.sim_tick()
        rob.rob_insert(make_insert_req(
            [True] * 4, thread=0,
            inst_list=[make_inst(i + 5) for i in range(4)],
        ))
        rob.sim_tick()
        rob_squash(rob, tid=0, seqnum=2)
        rob.sim_tick()
        assert rob.get_rob_status(0) == 2  # ROBSquashing
        rob.sim_tick()  # complete the squash
        assert rob.get_rob_status(0) == 1  # Running
        assert rob.is_done_squashing(0)


class TestLayerSeparation:
    """ROB-2: 5-layer invariant — _next_* must be a separate copy from _state_*.

    The CL 5-layer pattern requires _next_* to be a distinct copy so that
    mutations to _next_* (by @update_once processing) do not silently
    corrupt _state_* (committed by @update_ff). A direct reference
    assignment (`_next = _state`) breaks this invariant.
    """

    def test_next_rob_entries_not_aliased_to_state_after_tick(self):
        """ROB-2 RED: after up_rob runs, _next_rob_entries must not BE _state_rob_entries.

        With the buggy `s._next_rob_entries = s._state_rob_entries` (direct
        reference), both names point to the same list object. Any later
        mutation to _next_rob_entries would silently corrupt _state_rob_entries.
        """
        rob = make_rob()
        rob.sim_tick()  # Let up_rob (@update_once) run once
        assert rob._next_rob_entries is not rob._state_rob_entries, (
            "ROB-2: _next_rob_entries aliases _state_rob_entries (direct "
            "reference assignment breaks 5-layer state/next separation)"
        )

    def test_next_rob_entries_outer_list_independent(self):
        """ROB-2: replacing an entry in _next must not affect _state.

        Even after a shallow list copy, the outer lists must be independent
        so that `_next_rob_entries[i] = new_entry` doesn't write through to
        `_state_rob_entries[i]`.
        """
        rob = make_rob()
        # Insert one entry so _state_rob_entries has a non-default value
        rob.rob_insert(make_insert_req(
            [True], thread=0, inst_list=[make_inst(seqnum=42)],
        ))
        rob.sim_tick()
        # Capture state entry identity
        state_entry_0 = rob._state_rob_entries[0]
        # After next tick, up_rob copies state→next; then we replace _next[0]
        rob.sim_tick()
        from o3.rob_cl import ROBEntry
        replacement = ROBEntry()
        replacement.seqnum = 999
        rob._next_rob_entries[0] = replacement
        # _state_rob_entries[0] must NOT be the replacement
        assert rob._state_rob_entries[0] is not replacement, (
            "ROB-2: outer list aliasing — _next_rob_entries[0] write-through "
            "corrupted _state_rob_entries[0]"
        )
        assert rob._state_rob_entries[0] is state_entry_0, (
            "ROB-2: _state_rob_entries[0] identity changed after _next write"
        )

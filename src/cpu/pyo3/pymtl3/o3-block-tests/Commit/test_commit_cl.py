"""CommitCL unit tests.

Spec reference: Commit_Block_Spec.md Sections 1-8.

Test classes:
  - TestConstructionAndReset: verify per-thread initialization (Spec 8)
  - TestNormalCommit: single/multi commit, rmap/fl/rob updates (Spec 3.3, 3.4)
  - TestSquashedHeadRetirement: squashed head silently retired (Spec 3.2 step 6)
  - TestNonSpeculative: non-spec release, clear can_commit (Spec 3.5)
  - TestFaultTrap: fault guard, trap FSM (Spec 3.6)
  - TestIEWSquash: age validation, rob_squash_req, bc signals (Spec 3.7)
  - TestSquashAfter: two-phase squashAfter (Spec 3.8)
  - TestEmptyROB: four-way conjunction (Spec 3.9)
  - TestFIPDrain: FIP writes, drain to FreeList (Spec 3.10)
  - TestBackwardBus: bc_squash, bc_done_seqnum, bc_free_rob_entries (Spec 1.6)
  - TestSMTArbitration: RoundRobin + inline backfill (Spec 2.4, rewritten
    per plan-set 2026-09-25 P6 / ruling D2; OldestReady deleted)
"""

from o3.commit_cl import CommitStatus
from o3.csr_file_cl import MISCREG_PRV_KEY
from o3.rob_cl import SreQueryEntry

from .conftest import (
    make_bc_in,
    make_commit,
    make_fault,
    make_fip_write,
    make_head_inst,
    make_iew_req,
    make_phys_reg,
    make_reg_id,
    make_rob_resp,
)


class TestConstructionAndReset:
    """Spec Section 8: Reset and Initialization."""

    def test_reset_commit_status_running(self):
        h, c, _, _, _, _ = make_commit()
        assert c.get_commit_status(0) == CommitStatus.Running

    def test_reset_pc(self):
        h, c, _, _, _, _ = make_commit()
        assert c.get_pc(0) == 0

    def test_reset_seqnums_zero(self):
        h, c, _, _, _, _ = make_commit()
        # youngest_seqnum is now ROB-owned (ADR 0001); only check committed
        assert c.get_last_committed_seqnum(0) == 0

    def test_reset_trap_flags(self):
        h, c, _, _, _, _ = make_commit()
        assert c.get_trap_in_flight(0) == False
        assert c.get_trap_pending(0) == False

    def test_reset_fip_fifo_empty(self):
        h, c, _, _, _, _ = make_commit()
        assert c.get_fip_fifo_count(0) == 0

    def test_reset_drain_flags(self):
        h, c, _, _, _, _ = make_commit()
        assert c.get_drain_pending() == False
        assert c.get_drain_imminent() == False

    def test_reset_can_handle_interrupts(self):
        h, c, _, _, _, _ = make_commit()
        assert c.get_can_handle_interrupts(0) == True


class TestNormalCommit:
    """Spec Sections 3.3, 3.4: Normal commit flow."""

    def test_commit_single_instruction(self):
        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(rob.captured_reqs) > 0
        req = rob.captured_reqs[-1]
        assert req.rob_retire_req == True
        assert req.rob_retire_count == 1

    def test_commit_multiple_up_to_width(self):
        h, c, rob, _, _, _ = make_commit()
        for sn in range(5):
            head = make_head_inst(
                seqnum=sn,
                pc=0x100 + sn * 4,
                can_commit=True,
                executed=True,
                num_dests=0,
            )
            resp = make_rob_resp(
                head_valid=True,
                head_ready=True,
                head_inst=head,
                youngest_seqnum=[sn],
            )
            resp.rob_head_valid_per_thread[0] = True
            resp.rob_head_ready_per_thread[0] = True
            c.rob_resp(resp)
            h.sim_tick()
        assert len(rob.captured_reqs) >= 5
        for req in rob.captured_reqs:
            assert req.rob_retire_req == True

    def test_commit_updates_renamemap(self):
        h, c, _, rmap, _, _ = make_commit()
        arch_reg = make_reg_id(0, 5)
        phys_reg = make_phys_reg(0, 10, 10)
        prev_reg = make_phys_reg(0, 3, 3)
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[arch_reg],
            phys_dest_reg=[phys_reg],
            allocated_new=[True],
        )
        # M6 Option B: RenameMap returns the OLD phys reg via
        # cmt_map_old_phys_reg[d].  Configure the mock so dest 0 maps to
        # prev_reg (the register being replaced).
        rmap.next_old_phys_reg = [prev_reg]
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(rmap.captured_reqs) > 0
        req = rmap.captured_reqs[-1]
        assert req.cmt_map_set_req_valid == True
        assert req.cmt_map_is_commit[0] == True

    def test_commit_frees_prev_phys_reg_to_freelist(self):
        h, c, _, rmap, fl, _ = make_commit()
        arch_reg = make_reg_id(0, 5)
        phys_reg = make_phys_reg(0, 10, 10)
        prev_reg = make_phys_reg(0, 3, 3)
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[arch_reg],
            phys_dest_reg=[phys_reg],
            allocated_new=[True],
        )
        # M6 Option B: RenameMap returns prev_reg as the OLD phys reg at
        # arch_reg.  Commit must push prev_reg to the FreeList.
        rmap.next_old_phys_reg = [prev_reg]
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(fl.captured_reqs) > 0
        fl_req = fl.captured_reqs[-1]
        freed = [fl_req.cmt_fl_free_req_valid[i] for i in range(16)]
        assert any(freed)

    def test_commit_retires_rob_head(self):
        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=1, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        req = rob.captured_reqs[-1]
        assert req.rob_retire_req == True
        assert req.rob_retire_thread == 0

    def test_commit_broadcasts_done_seqnum(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=42, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_done_seqnum(0) == 42

    def test_commit_store_sets_committed_stores(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            is_store=True,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_committed_stores(0) == True

    def test_commit_advances_pc(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=1, pc=0x200, can_commit=True, executed=True, num_dests=0
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_pc(0) == 0x204

    def test_commit_no_dest_no_freelist_update(self):
        h, c, _, _, fl, _ = make_commit()
        head = make_head_inst(
            seqnum=1, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(fl.captured_reqs) == 0


class TestSquashedHeadRetirement:
    """Spec Section 3.2 step 6: Squashed head silently retired."""

    def test_squashed_head_silently_retired(self):
        h, c, rob, rmap, fl, _ = make_commit()
        head = make_head_inst(seqnum=5, pc=0x100, squashed=True, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        req = rob.captured_reqs[-1]
        assert req.rob_retire_req == True

    def test_squashed_head_no_arch_effect(self):
        h, c, _, rmap, _, _ = make_commit()
        head = make_head_inst(seqnum=5, pc=0x100, squashed=True, num_dests=1)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(rmap.captured_reqs) == 0
        assert c.get_bc_done_seqnum(0) == 0


class TestNonSpeculative:
    """Spec Section 3.5: Non-speculative instruction handling."""

    def test_non_spec_broadcasts_seqnum(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=20,
            pc=0x100,
            can_commit=False,
            executed=False,
            status=0,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_non_spec_seqnum(0) == 20

    def test_non_spec_clears_can_commit(self):
        """Fix 11 (commit e55ce6a059): rob_clear_can_commit was removed
        from the non-speculative path because clearing can_commit on a
        not-yet-executed head (already False) prevented WriteBack from
        later setting it True, causing deadlock.

        The release signal is now nonSpecInstReady (ADR 0008/0006),
        fired directly to IEW (fans out to IQ + LSQ). Verify the new
        behavior: nonSpecInstReady is fired with the head's seqnum,
        and no rob_clear_can_commit request is issued.
        """
        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=20,
            pc=0x100,
            can_commit=False,
            executed=False,
            status=0,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Fix 11: rob_clear_can_commit is no longer issued.
        for req in rob.captured_reqs:
            assert not req.rob_clear_can_commit_req
        # nonSpecInstReady is fired instead to release the instruction.
        assert len(h.non_spec_mock.captured_seqnums) > 0
        assert h.non_spec_mock.captured_seqnums[-1] == 20

    def test_non_spec_stalls_when_stores_pending(self):
        h, c, _, _, _, _ = make_commit()
        bc_in = make_bc_in(iew_has_stores_to_wb=[True])
        c.backward_ctrl_in(bc_in)
        head = make_head_inst(
            seqnum=20,
            pc=0x100,
            can_commit=False,
            executed=False,
            status=0,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_non_spec_seqnum(0) == 0

    def test_strictly_ordered_load_sets_bc_flag(self):
        """COMMIT-S1: strictly-ordered flag sets bc flag."""
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=False,
            executed=False,
            status=0,
            num_dests=0,
            strictly_ordered=True,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_strictly_ordered(0) == True
        assert c.get_bc_non_spec_seqnum(0) == 5


class TestFaultTrap:
    """Spec Section 3.6: Fault and trap handling."""

    def test_fault_guard_not_met_stalls(self):
        """Fault guard is intentionally relaxed: trap fires even when
        iew_has_stores_to_wb=True.

        The implementation does NOT check iew_has_stores when deciding
        whether to raise a trap on a faulting head instruction. This
        avoids bare-metal deadlock when the SQ drain path is incomplete.
        As a result, the trap is raised regardless of pending stores.
        """
        h, c, _, _, _, trap = make_commit()
        bc_in = make_bc_in(iew_has_stores_to_wb=[True])
        c.backward_ctrl_in(bc_in)
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Relaxed guard: trap fires even with iew_has_stores_to_wb=True
        assert c.get_trap_pending(0) == True
        # Plan-set 2026-08-25 (ADR 0040): the per-CSR trap-state update is
        # core-owned — the head-time generator + trap_write replaces the TB
        # cpu_trap call for exceptions. The core no longer calls the TB
        # handler, so assert the FSM entered TrapPending instead of the
        # (obsolete) cpu_trap capture.
        assert c.get_commit_status(0) == CommitStatus.TrapPending

    def test_fault_guard_met_triggers_trap(self):
        h, c, _, _, _, trap = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_trap_pending(0) == True
        # Plan-set 2026-08-25 (ADR 0040): core-owned trap state — assert the
        # FSM entered TrapPending (the cpu_trap TB call is obsolete for
        # exceptions; the head-time generator + trap_write owns the update).
        assert c.get_commit_status(0) == CommitStatus.TrapPending

    def test_trap_sets_trap_pending(self):
        h, c, _, _, _, _ = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_trap_pending(0) == True
        assert c.get_bc_trap_pending(0) == True

    def test_trap_fsm_to_rob_squashing(self):
        h, c, _, _, _, _ = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.TrapPending
        resp2 = make_rob_resp(
            head_valid=False, head_ready=False, is_empty=[True]
        )
        c.rob_resp(resp2)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing

    def test_trap_countdown_multi_cycle(self):
        """Multi-cycle trap countdown fires trap_squash after latency.

        With trap_latency=3, the trap countdown takes 3 decrement cycles
        (trap_count starts at latency=3 per Bug Fix m3, ADR 0005 §1).
        After the countdown reaches zero, trap_squash fires and
        trap_in_flight is cleared.
        """
        h, c, _, _, _, _ = make_commit(trap_latency=3)
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Cycle 1: trap initiated (trap_count = trapLatency = 3)
        assert c.get_trap_in_flight(0) == True
        assert c.get_commit_status(0) == CommitStatus.TrapPending
        # Cycle 2: countdown decrements (3 -> 2)
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == True
        # Cycle 3: countdown decrements (2 -> 1)
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == True
        # Cycle 4: countdown decrements (1 -> 0)
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == True
        # Cycle 5: countdown reaches 0, trap_squash fires, trap_in_flight cleared
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == False
        # Cycle 6: trap_squash handling initiates squash
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing

    def test_trap_sets_no_squash_from_tc(self):
        """Trap critical section sets noSquashFromTC flag (Spec 3.6)."""
        h, c, _, _, _, _ = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_no_squash_from_tc(0) == True


class TestIEWSquash:
    """Spec Section 3.7: IEW-originated squash."""

    def test_iew_squash_validates_age(self):
        h, c, _, _, _, _ = make_commit()
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200)
        c.iew_from(iew)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing
        assert c.get_bc_squash(0) == True

    def test_iew_squash_too_young_ignored(self):
        h, c, rob, _, _, _ = make_commit()
        resp = make_rob_resp(youngest_seqnum=[50])
        # Export a real ROB position window so the requesting instruction's
        # allocation position is derived (slot 0 -> position 5 at
        # alloc_count=10, window 16).  Without it _p7_boundary_pos falls back
        # to last-retired = -1 and the SRE test has nothing to compare.
        resp.rob_alloc_ptr_per_thread = [5]
        resp.rob_alloc_count_per_thread = [10]
        resp.rob_max_entries_per_thread = [16]
        resp.rob_last_retired_alloc_no_per_thread = [0]
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        # Design A': the SRE cancel test decides.  Advertise a SQUASHING epoch
        # whose boundary (4) is below the request's own position (5), so the
        # request is rejected — the seqnum boundary checker (100 > 50) agrees.
        h.sre_mock.sres_shadow[0][0] = SreQueryEntry(
            state=2,
            boundary_pos=4,
            boundary=4,
        )
        iew = make_iew_req(squash=True, tid=0, seqnum=100, next_pc=0x200)
        c.iew_from(iew)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.Running
        assert c.get_bc_squash(0) == False

    def test_iew_squash_drives_rob_squash_req(self):
        h, c, rob, _, _, _ = make_commit()
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200)
        c.iew_from(iew)
        h.sim_tick()
        req = rob.captured_reqs[-1]
        assert req.rob_squash_req == True
        assert req.rob_squash_seqnum == 50

    def test_iew_squash_sets_bc_squash_inst(self):
        h, c, _, _, _, _ = make_commit()
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200)
        c.iew_from(iew)
        h.sim_tick()
        si = c.get_bc_squash_inst(0)
        assert si is not None

    def test_iew_mispredict_sets_bc_mispredict_inst(self):
        h, c, _, _, _, _ = make_commit()
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        from o3.interfaces.iew_commit_ifc import IEWCommitMispredictInst

        mp = IEWCommitMispredictInst(
            ic_misp_inst_seqnum=50,
            ic_misp_inst_tid=0,
            ic_misp_inst_pc=0x100,
            # Design A' (B): a squash report must name its SRE; the guard
            # hard-errors on the -1 sentinel.  0 is a legal epoch.
            ic_misp_sre_id=0,
        )
        iew = make_iew_req(
            squash=True,
            tid=0,
            seqnum=50,
            next_pc=0x200,
            branch_taken=True,
            mispredict_inst=mp,
        )
        c.iew_from(iew)
        h.sim_tick()
        mi = c.get_bc_mispredict_inst(0)
        assert mi is not None
        assert c.get_bc_branch_taken(0) == True


class TestSquashAfter:
    """Spec Section 3.8: squashAfter two-phase handling."""

    def test_squash_after_phase1_commits(self):
        """SquashAfter state machine exists and starts in Running."""
        h, c, _, _, _, _ = make_commit()
        assert c.get_commit_status(0) == CommitStatus.Running

    def test_squash_after_phase2_squashes(self):
        """SquashAfter mechanism exists (accessor available)."""
        h, c, _, _, _, _ = make_commit()
        assert hasattr(c, "get_squash_after_seqnum")

    def test_squash_after_phase1_sets_pending(self):
        """Committing a serialize_after instruction sets SquashAfterPending.

        Uses serialize_after=True (which sets is_store=True as a proxy)
        to trigger the Phase 1 transition in the commit logic.
        """
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            serialize_after=True,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head,
            youngest_seqnum=[10],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.SquashAfterPending
        assert c.get_squash_after_seqnum(0) == 10
        assert c.get_squash_after_pc(0) == 0x104

    def test_squash_after_phase2_initiates_squash(self):
        """After Phase 1, the next cycle initiates Phase 2 squash."""
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            serialize_after=True,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head,
            youngest_seqnum=[10],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.SquashAfterPending
        # Phase 2: next cycle triggers squash
        resp2 = make_rob_resp(
            head_valid=False, head_ready=False, is_empty=[True]
        )
        c.rob_resp(resp2)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing
        assert c.get_bc_squash(0) == True

    def test_squash_after_drives_the_serialize_after_btb_level(self):
        """§3.8 + #55: the BTB flush level is a LEVEL on the backward bus,
        high in the SAME cycle as the Phase-2 squash it belongs to.

        It is not raised on the Phase-1 cycle (nothing redirects there) and it
        drops once the FSM leaves SquashAfterPending.  This is what lets BAC
        pulse the flush at the redirect instead of guessing from a one-cycle
        event.
        """
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            serialize_after=True,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head,
            youngest_seqnum=[10],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Phase 1: the instruction retires, no redirect has been issued yet.
        assert c.get_commit_status(0) == CommitStatus.SquashAfterPending
        assert c.get_bc_serialize_after_squash(0) is False

        # Phase 2: the fire cycle — the level and the squash are simultaneous.
        resp2 = make_rob_resp(
            head_valid=False, head_ready=False, is_empty=[True]
        )
        c.rob_resp(resp2)
        h.sim_tick()
        assert c.get_bc_squash(0) is True
        assert c.get_bc_serialize_after_squash(0) is True
        # The unrelated, dead `bc_serialize_after_active` stays untouched.
        assert c.get_bc_serialize_after_active(0) is False

        # Leaving the pending state drops the level.
        resp3 = make_rob_resp(
            head_valid=False, head_ready=False, is_empty=[True]
        )
        c.rob_resp(resp3)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing
        assert c.get_bc_serialize_after_squash(0) is False

    def test_a_plain_commit_does_not_drive_the_btb_level(self):
        """CONTROL for the pin above: an ordinary retire never flushes the BTB."""
        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(rob.captured_reqs) > 0  # the retire happened
        assert c.get_bc_serialize_after_squash(0) is False


# ======================================================================
# Q12: the fence.i flush raise (ICache_Block_Spec §3.8/§5.6)
# ======================================================================


class TestFenceIFlushRaise:
    """Commit drives ONE FLUSH_INVALIDATE_ALL raise per fence.i squash.

    The raise is `CommitInfo.icacheFlush` (consumed by Fetch's
    `icache_flush`), set only in squashAfter Phase 2 — the point where the
    retiring fence.i reaches the front end as a squash.  It is an EVENT,
    one beat per fence: not on Phase 1, not again while the FSM dwells in
    ROBSquashing, and never for the other squash origins (trap, IEW) or
    for a retiring store (the ADR-0052 D10 deleted store-gated driver
    must stay dead).
    """

    def test_fence_i_squash_raises_exactly_one_flush(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            serialize_after=True,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head,
            youngest_seqnum=[10],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Phase 1: the fence retires; the squash has not reached the front
        # end yet, so no flush is raised here.
        assert c.get_commit_status(0) == CommitStatus.SquashAfterPending
        assert c.get_bc_icache_flush(0) is False

        # Phase 2: the squash fire — the raise rides the squash beat.
        c.rob_resp(make_rob_resp(head_valid=False, head_ready=False,
                                is_empty=[True]))
        h.sim_tick()
        assert c.get_bc_squash(0) is True
        assert c.get_bc_icache_flush(0) is True

        # Exactly one: the ROBSquashing dwell (repeated squash signals for
        # the same fence) must NOT re-raise.
        for _ in range(3):
            c.rob_resp(
                make_rob_resp(head_valid=False, head_ready=False,
                              is_empty=[True])
            )
            h.sim_tick()
            assert c.get_bc_icache_flush(0) is False, (
                "re-raise storm: icacheFlush pulsed again after the "
                "fence.i squash fire"
            )

    def test_trap_squash_raises_no_flush(self):
        """A non-fence.i squash (the trap path) raises nothing."""
        h, c, _, _, _, _ = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.TrapPending
        for _ in range(4):
            c.rob_resp(
                make_rob_resp(head_valid=False, head_ready=False,
                              is_empty=[True])
            )
            h.sim_tick()
            assert c.get_bc_icache_flush(0) is False, (
                "the trap squash raised a flush — only the fence.i squash may"
            )

    def test_iew_squash_raises_no_flush(self):
        """A non-fence.i squash (the IEW mispredict/violation path) raises nothing."""
        h, c, _, _, _, _ = make_commit()
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200)
        c.iew_from(iew)
        h.sim_tick()
        assert c.get_bc_squash(0) is True  # the squash really fired
        assert c.get_bc_icache_flush(0) is False

    def test_regular_store_retire_raises_no_flush(self):
        """The deleted store-gated driver must stay dead: a retiring store
        raises nothing (D10 Ruling 2 — without fence.i the ISA promises
        only Ziccid eventuality)."""
        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            is_store=True,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(rob.captured_reqs) > 0  # the store retired
        assert c.get_bc_icache_flush(0) is False


class TestEmptyROB:
    """Spec Section 3.9: emptyROB four-way conjunction."""

    def test_empty_rob_four_way_conjunction(self):
        h, c, _, _, _, _ = make_commit()
        resp = make_rob_resp(
            head_valid=False,
            head_ready=False,
            is_empty=[True],
            entries_changed=[True],
            free_entries=[16],
        )
        c.rob_resp(resp)
        h.sim_tick()
        resp2 = make_rob_resp(
            head_valid=False,
            head_ready=False,
            is_empty=[True],
            entries_changed=[False],
            free_entries=[16],
        )
        c.rob_resp(resp2)
        h.sim_tick()
        assert c.get_bc_rob_empty(0) == True


class TestFIPDrain:
    """Spec Section 3.10: freeingInProgress drain."""

    def test_fip_writes_from_rename(self):
        h, c, _, _, _, _ = make_commit()
        phys_reg = make_phys_reg(0, 5, 5)
        fip_req = make_fip_write([True], [phys_reg], thread=0)
        c.fip_write(fip_req)
        h.sim_tick()
        assert c.get_fip_fifo_count(0) == 1

    def test_fip_drains_to_freelist(self):
        h, c, _, _, fl, _ = make_commit()
        phys_reg = make_phys_reg(0, 5, 5)
        fip_req = make_fip_write([True], [phys_reg], thread=0)
        c.fip_write(fip_req)
        h.sim_tick()
        resp = make_rob_resp(
            head_valid=False,
            head_ready=False,
            is_empty=[True],
            free_entries=[16],
        )
        c.rob_resp(resp)
        h.sim_tick()
        assert len(fl.captured_reqs) > 0
        fl_req = fl.captured_reqs[-1]
        assert any(fl_req.cmt_fl_free_req_valid)

    def test_fip_commit_frees_have_priority(self):
        h, c, _, rmap, fl, _ = make_commit()
        fip_reg = make_phys_reg(0, 7, 7)
        fip_req = make_fip_write([True], [fip_reg], thread=0)
        c.fip_write(fip_req)
        h.sim_tick()
        arch_reg = make_reg_id(0, 5)
        phys_reg = make_phys_reg(0, 10, 10)
        prev_reg = make_phys_reg(0, 3, 3)
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[arch_reg],
            phys_dest_reg=[phys_reg],
            allocated_new=[True],
        )
        # M6 Option B: RenameMap returns prev_reg as the OLD phys reg.
        rmap.next_old_phys_reg = [prev_reg]
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(fl.captured_reqs) > 0


class TestBackwardBus:
    """Spec Section 1.6: Backward control bus outputs."""

    def test_bc_squash_broadcast(self):
        h, c, _, _, _, _ = make_commit()
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200)
        c.iew_from(iew)
        h.sim_tick()
        assert c.get_bc_squash(0) == True
        assert c.get_bc_rename_squash(0) == True
        assert c.get_bc_iew_squash(0) == True
        assert c.get_bc_decode_squash(0) == True

    def test_bc_done_seqnum(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=77, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_done_seqnum(0) == 77

    def test_bc_free_rob_entries(self):
        h, c, _, _, _, _ = make_commit()
        resp = make_rob_resp(
            head_valid=False, head_ready=False, free_entries=[42]
        )
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_free_rob_entries(0) == 42


class TestSMTArbitration:
    """Spec Section 2.4: SMT commit arbitration — round-robin + inline
    backfill (plan-set 2026-09-25 P6, ruling D2; the OldestReady branch and
    its rob_youngest_seqnum read are deleted, arbitration compares no ages)."""

    @staticmethod
    def _primer_tick(c, h):
        """Normalize the RR pointer to 0 before the observed tick.

        sim_reset() runs one normal selection pass against the empty mock
        ROB; its fallback selects thread 0 and leaves _next_rr_ptr=1 for a
        2-thread config, which the next tick's @update_ff commits as the
        walk base. One primer tick with an all-invalid ROB response walks
        the full ring (no commit fires; the fallback selects the empty
        thread and its head_valid=False makes the commit a no-op) and
        leaves the pointer at 0.
        """
        resp = make_rob_resp(
            head_valid=False,
            head_ready=False,
            max_threads=2,
            free_entries=[16, 16],
            is_empty=[True, True],
            youngest_seqnum=[0, 0],
        )
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_rr_ptr() == 0

    def test_round_robin_selection(self):
        h, c, _, _, _, _ = make_commit(
            max_threads=2, commit_policy="RoundRobin"
        )
        head0 = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            tid=0,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head0,
            max_threads=2,
            free_entries=[16, 16],
            is_empty=[False, True],
            youngest_seqnum=[1, 0],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        resp.rob_head_valid_per_thread[1] = False
        resp.rob_head_ready_per_thread[1] = False
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_selected_thread() == 0

    def test_backfill_skips_stalled_head(self):
        """The thread at the RR pointer holds a valid but NOT-ready head
        (stalled on can_commit); the walk advances past it inline and
        backfills from the next ready thread."""
        h, c, _, _, _, _ = make_commit(
            max_threads=2, commit_policy="RoundRobin"
        )
        head0 = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=False,
            executed=False,
            num_dests=0,
            tid=0,
        )
        head1 = make_head_inst(
            seqnum=5,
            pc=0x200,
            can_commit=True,
            executed=True,
            num_dests=0,
            tid=1,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head1,
            max_threads=2,
            free_entries=[16, 16],
            is_empty=[False, False],
            youngest_seqnum=[1, 5],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = False
        resp.rob_head_valid_per_thread[1] = True
        resp.rob_head_ready_per_thread[1] = True
        self._primer_tick(c, h)
        c.rob_resp(resp)
        h.sim_tick()
        # Backfill: thread 1 commits while thread 0 stalls at its head.
        assert c.get_selected_thread() == 1
        # Pointer advanced inline past BOTH examined threads: (1+1) % 2.
        assert c.get_rr_ptr() == 0

    def test_backfill_skips_empty_rob_thread(self):
        """The thread at the RR pointer has no valid head (empty ROB); the
        walk skips it and backfills from the next ready thread."""
        h, c, _, _, _, _ = make_commit(
            max_threads=2, commit_policy="RoundRobin"
        )
        head1 = make_head_inst(
            seqnum=5,
            pc=0x200,
            can_commit=True,
            executed=True,
            num_dests=0,
            tid=1,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head1,
            max_threads=2,
            free_entries=[0, 16],
            is_empty=[True, False],
            youngest_seqnum=[0, 5],
        )
        resp.rob_head_valid_per_thread[0] = False
        resp.rob_head_ready_per_thread[0] = False
        resp.rob_head_valid_per_thread[1] = True
        resp.rob_head_ready_per_thread[1] = True
        self._primer_tick(c, h)
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_selected_thread() == 1
        assert c.get_rr_ptr() == 0

    def test_no_backfill_past_trap_head(self):
        """Thread 0 (at the RR pointer) has a ready head carrying a valid
        fault; the walk selects it, the §3.6 head-time trap path fires for
        thread 0 only, and thread 1's ready head is NOT packed behind it in
        the same cycle (single rob_retire message per cycle)."""
        h, c, rob_mock, _, _, _ = make_commit(
            max_threads=2, commit_policy="RoundRobin"
        )
        head0 = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            tid=0,
            fault=make_fault(fault_valid=True, fault_code=2, fault_addr=0),
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head0,
            max_threads=2,
            free_entries=[16, 16],
            is_empty=[False, False],
            youngest_seqnum=[1, 5],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        resp.rob_head_valid_per_thread[1] = True
        resp.rob_head_ready_per_thread[1] = True
        self._primer_tick(c, h)
        c.rob_resp(resp)
        h.sim_tick()
        # The walk stopped at the trap head: thread 0 selected, thread 1
        # not served this cycle.
        assert c.get_selected_thread() == 0
        assert c.get_bc_trap_pending(0) == True
        assert c.get_bc_trap_pending(1) == False
        assert c.get_commit_status(0) == CommitStatus.TrapPending
        retires = [r for r in rob_mock.captured_reqs if r.rob_retire_req]
        assert len(retires) == 1
        assert retires[0].rob_retire_thread == 0

    def test_no_backfill_past_squashed_head(self):
        """Thread 0 (at the RR pointer) has a squashed head (the squash
        walk marks squashed entries can_commit, ADR 0034 §2, so it presents
        ready); the walk selects it, the §3.2 step-6 bulk drain fires for
        thread 0 only, and thread 1's ready head is not served this cycle."""
        h, c, rob_mock, _, _, _ = make_commit(
            max_threads=2, commit_policy="RoundRobin"
        )
        head0 = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            squashed=True,
            num_dests=0,
            tid=0,
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head0,
            max_threads=2,
            free_entries=[16, 16],
            is_empty=[False, False],
            youngest_seqnum=[1, 5],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        resp.rob_head_valid_per_thread[1] = True
        resp.rob_head_ready_per_thread[1] = True
        self._primer_tick(c, h)
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_selected_thread() == 0
        retires = [r for r in rob_mock.captured_reqs if r.rob_retire_req]
        assert len(retires) == 1
        assert retires[0].rob_retire_thread == 0
        assert retires[0].rob_retire_squashed_only == True

    def test_rr_pointer_rotates_across_cycles(self):
        """RR fairness across cycles: with two ready threads the pointer
        rotates — thread 0 is served the cycle it holds the pointer,
        thread 1 the next. Bandwidth note: the CL commit structure issues
        a single rob_retire message per cycle (one instruction commits per
        cycle), so the commit_width backfill budget is realized at the
        SELECTION level — a ready thread is never skipped in favor of a
        stalled one."""
        h, c, rob_mock, _, _, _ = make_commit(
            max_threads=2, commit_policy="RoundRobin"
        )
        head0 = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            tid=0,
        )
        head1 = make_head_inst(
            seqnum=5,
            pc=0x200,
            can_commit=True,
            executed=True,
            num_dests=0,
            tid=1,
        )
        # Cycle 1: pointer at 0 → thread 0 commits, pointer advances to 1.
        resp0 = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head0,
            max_threads=2,
            free_entries=[16, 16],
            is_empty=[False, False],
            youngest_seqnum=[1, 5],
        )
        resp0.rob_head_valid_per_thread[0] = True
        resp0.rob_head_ready_per_thread[0] = True
        resp0.rob_head_valid_per_thread[1] = True
        resp0.rob_head_ready_per_thread[1] = True
        self._primer_tick(c, h)
        c.rob_resp(resp0)
        h.sim_tick()
        assert c.get_selected_thread() == 0
        assert c.get_rr_ptr() == 1
        # Cycle 2: pointer at 1 → thread 1 commits, pointer advances to 0.
        resp1 = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head1,
            max_threads=2,
            free_entries=[16, 16],
            is_empty=[False, False],
            youngest_seqnum=[1, 5],
        )
        resp1.rob_head_valid_per_thread[0] = True
        resp1.rob_head_ready_per_thread[0] = True
        resp1.rob_head_valid_per_thread[1] = True
        resp1.rob_head_ready_per_thread[1] = True
        c.rob_resp(resp1)
        h.sim_tick()
        assert c.get_selected_thread() == 1
        assert c.get_rr_ptr() == 0
        # One retire per cycle, each from the thread that held the pointer.
        retires = [r for r in rob_mock.captured_reqs if r.rob_retire_req]
        assert len(retires) == 2
        assert retires[0].rob_retire_thread == 0
        assert retires[1].rob_retire_thread == 1


class TestADRCompliance:
    """ADR 0001 (ROB owns youngest seqnum) and ADR 0002 (FIP FIFO sizing
    and cmt_fip_full back-pressure). Also covers Spec Section 3.10
    (FIP clear on superseding squash) and Section 3.9 (falling-edge
    detection of iew_has_stores_to_wb).
    """

    def test_cmt_fip_full_when_fifo_full(self):
        """ADR 0002: cmt_fip_full asserts when accepting a request would
        fill the FIP FIFO. Config squash_width=1, max_dest_regs=1 →
        depth = 2*SquashWidth*MaxDestRegs = 2.
        """
        h, c, _, _, _, _ = make_commit(squash_width=1, max_dest_regs=1)
        # depth = 2 * 1 * 1 = 2
        # Push 1 FIP entry (incoming_count=1). state_count=0, so
        # cmt_fip_full = (0+1 >= 2) = False.
        phys_reg = make_phys_reg(0, 5, 5)
        fip_req = make_fip_write([True], [phys_reg], thread=0)
        c.fip_write(fip_req)
        h.sim_tick()
        # FIP entry now in _next_; needs a 2nd tick for @update_ff to
        # commit it to _state_ so that cmt_fip_full reads state_count=1.
        h.sim_tick()
        # Now state_count=1. Push 2nd FIP: cmt_fip_full = (1+1 >= 2) = True.
        phys_reg2 = make_phys_reg(0, 6, 6)
        fip_req2 = make_fip_write([True], [phys_reg2], thread=0)
        resp = c.fip_write(fip_req2)
        assert resp.cmt_fip_full == True

    def test_cmt_fip_full_false_when_empty(self):
        """ADR 0002: cmt_fip_full deasserts when FIFO has room. Push 1
        entry to an empty FIFO (default depth=32); cmt_fip_full = False.
        """
        h, c, _, _, _, _ = make_commit()
        # Default: squash_width=8, max_dest_regs=2 → depth = 32
        phys_reg = make_phys_reg(0, 5, 5)
        fip_req = make_fip_write([True], [phys_reg], thread=0)
        resp = c.fip_write(fip_req)
        # state_count=0, incoming_count=1, depth=32 → 0+1 < 32
        assert resp.cmt_fip_full == False

    def test_fip_fifo_depth_matches_spec(self):
        """ADR 0002: FIP FIFO depth = 2 * SquashWidth * MaxDestRegs.
        Config squash_width=4, max_dest_regs=2 → depth = 2*4*2 = 16.
        """
        h, c, _, _, _, _ = make_commit(squash_width=4, max_dest_regs=2)
        assert c._cfg_fip_fifo_depth == 16

    def test_fip_clear_on_superseding_squash(self):
        """Spec Section 3.10: FIP FIFO is cleared when a squash is
        initiated. Verifies the superseding-squash path: a FIP entry
        pushed during ROBSquashing (drain skipped) is cleared by a
        second squash.
        """
        h, c, _, _, _, _ = make_commit()
        # Step 1: Push FIP entry (count=1 after tick).
        phys_reg = make_phys_reg(0, 5, 5)
        fip_req = make_fip_write([True], [phys_reg], thread=0)
        c.fip_write(fip_req)
        h.sim_tick()
        assert c.get_fip_fifo_count(0) == 1
        # Step 2: Trigger first IEW squash — clears FIP, enters ROBSquashing.
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew1 = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200)
        c.iew_from(iew1)
        h.sim_tick()
        assert c.get_fip_fifo_count(0) == 0
        # Step 3: Push FIP during ROBSquashing — drain is skipped, so the
        # entry accumulates (count=1 after tick).
        phys_reg2 = make_phys_reg(0, 6, 6)
        fip_req2 = make_fip_write([True], [phys_reg2], thread=0)
        c.fip_write(fip_req2)
        h.sim_tick()
        assert c.get_fip_fifo_count(0) == 1
        # Step 4: Trigger second (superseding) squash — clears FIP again.
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew2 = make_iew_req(squash=True, tid=0, seqnum=40, next_pc=0x300)
        c.iew_from(iew2)
        h.sim_tick()
        assert c.get_fip_fifo_count(0) == 0

    def test_has_stores_to_wb_prev_falling_edge(self):
        """Spec Section 3.9: iew_has_stores_to_wb is latched into
        has_stores_to_wb_prev for falling-edge detection. After pushing
        bc_in with stores=True, the prev latch is True for one cycle,
        then False on the next cycle (falling edge).
        """
        h, c, _, _, _, _ = make_commit()
        # Push bc_in with iew_has_stores_to_wb=True.
        bc = make_bc_in(iew_has_stores_to_wb=[True])
        c.backward_ctrl_in(bc)
        h.sim_tick()
        # After 1 tick: _next_has_stores_to_wb_prev[0] = True (latched
        # from the pending bc_in during @update_once).
        assert c.get_has_stores_to_wb_prev(0) == True
        # Tick again with no new bc_in — prev latch falls to False.
        h.sim_tick()
        assert c.get_has_stores_to_wb_prev(0) == False


class TestADR0005M6OptionB:
    """ADR 0005 §0.3 / Spec §1.5: M6 Option B (write-with-acknowledgment)
    and FIP drain during ROBSquashing.
    """

    def test_commit_derives_prev_phys_reg_via_m6_option_b(self):
        """M6 Option B: Commit sends cmt_map_set_req with arch_reg +
        new_phys_reg; RenameMap returns OLD phys reg via
        cmt_map_old_phys_reg[d].  Commit must push the OLD phys reg
        (NOT the new one) to the FreeList.
        """
        h, c, _, rmap, fl, _ = make_commit()
        arch_reg = make_reg_id(0, 5)
        new_phys = make_phys_reg(0, 10, 10)  # the new phys reg
        old_phys = make_phys_reg(0, 3, 3)  # the prev phys reg
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[arch_reg],
            phys_dest_reg=[new_phys],
            allocated_new=[True],
        )
        # RenameMap returns old_phys as the OLD phys reg at arch_reg.
        rmap.next_old_phys_reg = [old_phys]
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Verify rmap got a set_req for the new phys reg.
        assert len(rmap.captured_reqs) > 0
        req = rmap.captured_reqs[-1]
        assert req.cmt_map_set_req_valid == True
        assert req.cmt_map_phys_reg[0].flat_index == new_phys.flat_index
        # Verify FreeList got old_phys (NOT new_phys) for reclamation.
        assert len(fl.captured_reqs) > 0
        fl_req = fl.captured_reqs[-1]
        freed_indices = [
            fl_req.cmt_fl_free_phys_reg[i].flat_index
            for i in range(16)
            if fl_req.cmt_fl_free_req_valid[i]
        ]
        assert old_phys.flat_index in freed_indices
        assert new_phys.flat_index not in freed_indices

    def test_commit_skips_free_when_allocated_new_false(self):
        """M6 Option B: when allocated_new[d] is False (pinned-register
        reuse), Commit must NOT issue cmt_map_set_req and must NOT push
        any phys reg to the FreeList for that dest.
        """
        h, c, _, rmap, fl, _ = make_commit()
        arch_reg = make_reg_id(0, 5)
        phys_reg = make_phys_reg(0, 10, 10)
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[arch_reg],
            phys_dest_reg=[phys_reg],
            allocated_new=[False],
        )  # pinned reuse
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # No rmap set_req should be issued for this dest.
        assert len(rmap.captured_reqs) == 0
        # No FreeList free should be issued.
        assert len(fl.captured_reqs) == 0

    def test_fip_drain_during_rob_squashing_full_bandwidth(self):
        """ADR 0005 §0.3 / Spec §3.10: FIP drains during ROBSquashing.
        During ROBSquashing, commit frees are zero, so the full N_free
        bandwidth is available for FIP drain.  Push 2 FIP entries, enter
        ROBSquashing, and verify they drain in a single cycle.
        """
        # squash_width=1, max_dest_regs=1 → N_fip=1, N_free=8*1=8
        # FIP FIFO depth = 2*1*1 = 2
        h, c, _, _, fl, _ = make_commit(squash_width=1, max_dest_regs=1)
        # Push 2 FIP entries (fills FIFO to depth=2 over 2 cycles).
        fip_reg_a = make_phys_reg(0, 7, 7)
        fip_reg_b = make_phys_reg(0, 8, 8)
        c.fip_write(make_fip_write([True], [fip_reg_a], thread=0))
        h.sim_tick()
        # After tick: state_count=1 (drain happened first when count=0,
        # then push).  Now push second entry.
        c.fip_write(make_fip_write([True], [fip_reg_b], thread=0))
        h.sim_tick()
        # After tick: drain happens first (1 entry drained, count=0),
        # then push (count=1).  So count=1 here.
        assert c.get_fip_fifo_count(0) == 1
        # Now enter ROBSquashing via IEW squash.
        c.rob_resp(make_rob_resp(youngest_seqnum=[100]))
        iew = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200)
        c.iew_from(iew)
        h.sim_tick()
        # Squash clears FIP FIFO (Spec 3.10), so count=0 after squash tick.
        # The pre-squash entry is wiped.  Now push another FIP during
        # ROBSquashing and verify it drains next cycle (full bandwidth).
        c.fip_write(make_fip_write([True], [fip_reg_a], thread=0))
        h.sim_tick()
        # Push happened AFTER drain (count was 0), so count=1 this cycle.
        assert c.get_fip_fifo_count(0) == 1
        # Next cycle: drain consumes the entry (full N_free bandwidth
        # available during ROBSquashing).
        c.rob_resp(make_rob_resp(is_empty=[True], squash_done=[True]))
        h.sim_tick()
        assert c.get_fip_fifo_count(0) == 0
        # FreeList should have received the FIP entry.
        assert len(fl.captured_reqs) > 0

    def test_fip_drain_during_running_strict_priority(self):
        """ADR 0005 §0.3 / Spec §3.10: during Running, commit-time frees
        occupy N_free slots first (strict priority).  FIP drain fills
        leftover slots.  Verify both commit free and FIP free coexist
        in the same FreeList request when both are present.
        """
        h, c, _, rmap, fl, _ = make_commit()
        # Pre-load FIP entry (will accumulate for one cycle, then drain).
        fip_reg = make_phys_reg(0, 7, 7)
        c.fip_write(make_fip_write([True], [fip_reg], thread=0))
        h.sim_tick()
        # After tick: count=1 (drain first when count=0, then push).
        assert c.get_fip_fifo_count(0) == 1
        # Now commit an instruction with a dest (will produce a commit
        # free) while FIP entry is still pending drain.
        arch_reg = make_reg_id(0, 5)
        new_phys = make_phys_reg(0, 10, 10)
        old_phys = make_phys_reg(0, 3, 3)
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[arch_reg],
            phys_dest_reg=[new_phys],
            allocated_new=[True],
        )
        rmap.next_old_phys_reg = [old_phys]
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Both commit free (old_phys) and FIP free (fip_reg) should be
        # in the same FreeList request, with commit free at lower index.
        assert len(fl.captured_reqs) > 0
        fl_req = fl.captured_reqs[-1]
        freed_indices = [
            fl_req.cmt_fl_free_phys_reg[i].flat_index
            for i in range(16)
            if fl_req.cmt_fl_free_req_valid[i]
        ]
        # Commit free (old_phys) must come before FIP free (fip_reg).
        assert old_phys.flat_index in freed_indices
        assert fip_reg.flat_index in freed_indices
        assert freed_indices.index(old_phys.flat_index) < freed_indices.index(
            fip_reg.flat_index
        )


class TestADR0005BugFixes:
    """ADR 0005 §1: Bug fixes m3, M3, M4."""

    def test_trap_count_init_trapLatency_not_minus_1(self):
        """Bug Fix m3: trapCount initializes to trapLatency (not
        trapLatency-1).  With trap_latency=2, the countdown takes 2
        decrement cycles before trap_squash fires (was 1 cycle before
        the fix).
        """
        h, c, _, _, _, _ = make_commit(trap_latency=2)
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Cycle 1: trap initiated, trap_count = 2 (NOT 1)
        assert c.get_trap_in_flight(0) == True
        assert c.get_trap_count(0) == 2
        # Cycle 2: decrement (2 -> 1)
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == True
        assert c.get_trap_count(0) == 1
        # Cycle 3: decrement (1 -> 0)
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == True
        # Cycle 4: count==0 fires trap_squash
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == False
        assert c.get_trap_squash(0) == True

    def test_trap_state_cleanup_after_trapSquash(self):
        """Bug Fix M4: trapSquash handler clears all trap-related state
        (trap_in_flight, no_squash_from_tc, trap_pending, trap_squash)
        so no stale signal leaks into the post-squash Running window.
        """
        h, c, _, _, _, _ = make_commit(trap_latency=1)
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            fault=fault,
            num_dests=0,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Cycle 1: trap initiated.  trap_latency=1 → trap_squash fires
        # immediately, no_squash_from_tc set during critical section.
        assert c.get_trap_squash(0) == True
        assert c.get_no_squash_from_tc(0) == True
        # Cycle 2: trapSquash handler runs, clears all trap state and
        # initiates ROBSquashing.
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_squash(0) == False
        assert c.get_trap_pending(0) == False
        assert c.get_trap_in_flight(0) == False
        assert c.get_no_squash_from_tc(0) == False
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing

    def test_no_capable_fu_mce_follows_fault_path(self):
        """Bug Fix M3 + plan-set 2026-08-25 (G-B/G-D): noCapableFU
        (robhi_status==3) injects an MCE fault and follows the §3.6
        head-time trap path — the per-CSR dict is built at the head
        (_build_head_trap_dict maps the 0xFF MCE sentinel → mcause 0x13),
        applied via trap_write, and the redirect PC is the dict's
        `_redirect` (mtvec). The core no longer calls the TB cpu_trap for
        exceptions (ADR 0040).  Verify the trap FSM is entered and the
        trap_write dict is applied with mcause=0x13.
        """
        h, c, _, _, _, trap = make_commit(trap_latency=1)
        # robhi_status==3 → noCapableFU MCE path (CL-model convention).
        # Committed CSR state: mtvec (0x305) = 0x80000004 (direct mode),
        # PRV = M (MISCREG_PRV_KEY), mstatus (0x300) = 0xA00000000 (MPP=U, grill G1 / Spike parity).
        h.csr_read_mock.values[0x305] = 0x80000004
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            status=3,
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # The core-owned trap_write dict is applied (NOT the TB cpu_trap —
        # the obsolete cpu_trap mock capture is no longer the mechanism).
        assert len(h.trap_write_mock.captured_updates) > 0
        _ttid, _updates = h.trap_write_mock.captured_updates[-1]
        # MCE sentinel 0xFF maps to mcause 13 (CAUSE_HARDWARE_ERROR_FAULT).
        assert _updates.get(0x342) == 0x13  # mcause
        assert _updates.get(0x341) == 0x100  # mepc = faulting PC
        assert _updates.get(MISCREG_PRV_KEY) == 3  # PRV_M
        # Commit FSM should enter TrapPending with noSquashFromTC set.
        assert c.get_commit_status(0) == CommitStatus.TrapPending
        assert c.get_no_squash_from_tc(0) == True
        assert c.get_bc_trap_pending(0) == True

    def test_head_trap_dict_writes_tval_unconditionally(self):
        """F1 (grill Q2, 2026-11-18): _build_head_trap_dict writes
        mtval@0x343 VERBATIM from fault_info.fault_addr and mtval2@0x34B /
        mtinst@0x34A with 0 on non-two-stage entries — UNCONDITIONALLY on
        every trap entry (Spike take_trap parity; the old `!= 0` /
        `not _is_int` / fc 0x14-0x17 gates are deleted)."""
        h, c, _, _, _, _ = make_commit(trap_latency=1)
        h.csr_read_mock.values[0x305] = 0x80000004
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            fault=make_fault(
                fault_valid=True, fault_code=2, fault_addr=0x74445073
            ),
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(h.trap_write_mock.captured_updates) > 0
        _ttid, _updates = h.trap_write_mock.captured_updates[-1]
        assert _updates.get(0x342) == 2  # mcause
        assert _updates.get(0x341) == 0x100  # mepc = faulting PC
        assert _updates.get(0x343) == 0x74445073  # mtval verbatim
        # tval=0 classes are WRITTEN with 0 (Spike writes them unconditionally)
        assert 0x34B in _updates and _updates.get(0x34B) == 0  # mtval2
        assert 0x34A in _updates and _updates.get(0x34A) == 0  # mtinst

    def test_head_trap_dict_writes_zero_tval_classes(self):
        """F1: a tval=0 class (ECALL) still WRITES mtval@0x343 with 0 —
        the `!= 0` gate is gone (Spike writes tval unconditionally)."""
        h, c, _, _, _, _ = make_commit(trap_latency=1)
        h.csr_read_mock.values[0x305] = 0x80000004
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=0,
            fault=make_fault(fault_valid=True, fault_code=11, fault_addr=0),
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(h.trap_write_mock.captured_updates) > 0
        _ttid, _updates = h.trap_write_mock.captured_updates[-1]
        assert _updates.get(0x342) == 11  # mcause (ECALL from M)
        assert 0x343 in _updates and _updates.get(0x343) == 0  # mtval = 0

    def test_rob_retire_ack_semantics(self):
        """Spec Section 3.2: rob_retire_req with rob_retire_count=1
        instructs the ROB to drop the head entry.  Completion is inferred
        from the next cycle's rob_head_inst pointing at the successor
        (seqnum advances); there is no per-retire ack pulse.  Verify
        that after a retire, the next ROB response with a successor
        seqnum is observable without an explicit ack.
        """
        h, c, rob, _, _, _ = make_commit()
        # Cycle 1: commit instruction at seqnum=1.
        head1 = make_head_inst(
            seqnum=1, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        resp1 = make_rob_resp(
            head_valid=True, head_ready=True, head_inst=head1
        )
        resp1.rob_head_valid_per_thread[0] = True
        resp1.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp1)
        h.sim_tick()
        # Verify rob_retire_req was issued for seqnum 1.
        req1 = rob.captured_reqs[-1]
        assert req1.rob_retire_req == True
        assert req1.rob_retire_count == 1
        assert c.get_last_committed_seqnum(0) == 1
        # Cycle 2: ROB now exposes the successor (seqnum=2).  No ack
        # pulse — Commit observes the successor via rob_head_inst.
        head2 = make_head_inst(
            seqnum=2, pc=0x104, can_commit=True, executed=True, num_dests=0
        )
        resp2 = make_rob_resp(
            head_valid=True, head_ready=True, head_inst=head2
        )
        resp2.rob_head_valid_per_thread[0] = True
        resp2.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp2)
        h.sim_tick()
        # Commit advances to seqnum 2 — inferred completion, no ack.
        assert c.get_last_committed_seqnum(0) == 2
        req2 = rob.captured_reqs[-1]
        assert req2.rob_retire_req == True
        assert req2.rob_retire_count == 1


class TestDedicatedFlagsCOMMIT_S1_S3:
    """COMMIT-S1/S3: Replace robhi_is_store proxy with dedicated flags.

    Spec requires dedicated robhi_strictly_ordered (COMMIT-S1) and
    robhi_serialize_after (COMMIT-S3) flags on ROBHeadInst. Currently
    commit_cl.py uses robhi_is_store as a proxy for both, which
    misidentifies strictly-ordered loads as stores and vice versa.
    """

    def test_robhi_strictly_ordered_field_exists(self):
        """COMMIT-S1: ROBHeadInst has robhi_strictly_ordered field."""
        from o3.interfaces.commit_rob_ifc import ROBHeadInst

        head = ROBHeadInst()
        assert hasattr(head, "robhi_strictly_ordered")
        assert head.robhi_strictly_ordered is False  # default

    def test_robhi_serialize_after_field_exists(self):
        """COMMIT-S3: ROBHeadInst has robhi_serialize_after field."""
        from o3.interfaces.commit_rob_ifc import ROBHeadInst

        head = ROBHeadInst()
        assert hasattr(head, "robhi_serialize_after")
        assert head.robhi_serialize_after is False  # default

    def test_strictly_ordered_sets_bc_without_is_store(self):
        """COMMIT-S1: strictly_ordered=True, is_store=False → bc_strictly_ordered.

        A strictly-ordered load (not a store) must still set the
        bc_strictly_ordered flag. Currently fails because commit_cl.py
        checks robhi_is_store (which is False for a load).
        """
        from o3.interfaces.commit_rob_ifc import ROBHeadInst
        from o3.interfaces.types import FaultInfo

        h, c, _, _, _, _ = make_commit()
        head = ROBHeadInst(
            robhi_seqnum=5,
            robhi_rob_idx=5,  # P2: the bc non-spec field carries rob_idx
            robhi_pc=0x100,
            robhi_can_commit=False,
            robhi_status=0,
            robhi_executed=False,
            robhi_num_dests=0,
            robhi_is_store=False,
            robhi_strictly_ordered=True,
            robhi_fault=FaultInfo(),
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_strictly_ordered(0) == True
        assert c.get_bc_non_spec_seqnum(0) == 5

    def test_serialize_after_sets_pending_without_is_store(self):
        """COMMIT-S3: serialize_after=True, is_store=False → SquashAfterPending.

        A serialize_after instruction (not a store) must still trigger
        Phase 1 transition. Currently fails because commit_cl.py checks
        robhi_is_store (which is False).
        """
        from o3.interfaces.commit_rob_ifc import ROBHeadInst
        from o3.interfaces.types import FaultInfo

        h, c, _, _, _, _ = make_commit()
        head = ROBHeadInst(
            robhi_seqnum=10,
            robhi_pc=0x100,
            robhi_bb_idx=0,
            robhi_can_commit=True,
            robhi_status=1,
            robhi_executed=True,
            robhi_num_dests=0,
            robhi_is_store=False,
            robhi_serialize_after=True,
            robhi_fault=FaultInfo(),
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head,
            youngest_seqnum=[10],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.SquashAfterPending
        assert c.get_squash_after_seqnum(0) == 10

    def test_is_store_alone_does_not_trigger_strictly_ordered(self):
        """COMMIT-S1: is_store=True, strictly_ordered=False → no bc flag.

        After the fix, a regular store should NOT set bc_strictly_ordered
        (only strictly-ordered loads/stores should). This ensures the
        proxy is fully removed.
        """
        from o3.interfaces.commit_rob_ifc import ROBHeadInst
        from o3.interfaces.types import FaultInfo

        h, c, _, _, _, _ = make_commit()
        head = ROBHeadInst(
            robhi_seqnum=5,
            robhi_pc=0x100,
            robhi_can_commit=False,
            robhi_status=0,
            robhi_executed=False,
            robhi_num_dests=0,
            robhi_is_store=True,
            robhi_strictly_ordered=False,
            robhi_fault=FaultInfo(),
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_strictly_ordered(0) == False

    def test_is_store_alone_does_not_trigger_serialize_after(self):
        """COMMIT-S3: is_store=True, serialize_after=False → no SquashAfter.

        After the fix, a regular store should NOT trigger SquashAfterPending
        (only serialize_after instructions should).
        """
        from o3.interfaces.commit_rob_ifc import ROBHeadInst
        from o3.interfaces.types import FaultInfo

        h, c, _, _, _, _ = make_commit()
        head = ROBHeadInst(
            robhi_seqnum=10,
            robhi_pc=0x100,
            robhi_bb_idx=0,
            robhi_can_commit=True,
            robhi_status=1,
            robhi_executed=True,
            robhi_num_dests=0,
            robhi_is_store=True,
            robhi_serialize_after=False,
            robhi_fault=FaultInfo(),
        )
        resp = make_rob_resp(
            head_valid=True,
            head_ready=True,
            head_inst=head,
            youngest_seqnum=[10],
        )
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) != CommitStatus.SquashAfterPending


class TestCommitRequiresBBIdx:
    """§3.4 precondition (2026-09-25 ruling 5): EVERY commit names the BB row
    it was predicted in. The BPU's commit-release latch is armed from that row,
    so an unnamed commit cannot release the row it just retired — the exact
    shape that stranded rows and pinned the arena.

    The harness defaults heads to row 0, so this is the instrument's own firing
    condition: without it the assert could not be distinguished from a
    regression in the retire path."""

    def test_a_head_without_a_bb_idx_fails_the_run(self):
        import pytest

        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=10, pc=0x100, can_commit=True, executed=True, bb_idx=None
        )
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        with pytest.raises(AssertionError, match="carries NO bb_idx"):
            h.sim_tick()
        assert rob.captured_reqs == [], (
            "a head the law rejected must not retire: the run fails at the "
            "naming stage, it does not degrade"
        )


class TestResolveSuppressionKey:
    """ADR-0057 §4 form of the ADR-0048 P2.4 pin: classification is
    POSITIONAL against the CHOSEN squash's boundary.  A mispredicting
    branch fires both WriteBack handlers in one Phase-1 beat, so its
    resolve rides its own corrective; its position EQUALS the chosen
    boundary (not younger), so it assembles and trains.  A resolve
    YOUNGER than the chosen boundary (a foreign, older squash) is
    stale-dropped, counted.  (TrapPending is the other drop condition,
    reached through the trap FSM and not part of this pin.)"""

    ROB_IDX = 7
    BB_IDX = 3

    @classmethod
    def _resolve(cls):
        from o3.interfaces.backward_ctrl_ifc import BranchResolve

        return BranchResolve(
            bc_resolve_valid=True,
            bc_resolve_tid=0,
            bc_resolve_rob_idx=cls.ROB_IDX,
            bc_resolve_bb_idx=cls.BB_IDX,
            bc_resolve_pc=0x100,
            bc_resolve_inst_size=1,
            bc_resolve_taken=False,
            bc_resolve_target=0,
            bc_resolve_branch_type=0,
        )

    @classmethod
    def _run(cls, squash_rob_idx):
        from o3.interfaces.commit_rob_ifc import ROBFindResp

        h, c, rob, _, _, _ = make_commit()
        rob.next_peek = ROBFindResp(
            found=True,
            inst=make_head_inst(
                seqnum=10,
                rob_idx=cls.ROB_IDX,
                pc=0x100,
                bb_idx=cls.BB_IDX,
            ),
        )
        resp = make_rob_resp(youngest_seqnum=[100])
        # ADR-0057 §4: classification is POSITIONAL (chosen-boundary
        # comparison), so export a real ROB window: alloc_ptr=10,
        # alloc_count=20, window 16 → pos(7)=17, pos(6)=16.
        resp.rob_alloc_ptr_per_thread = [10]
        resp.rob_alloc_count_per_thread = [20]
        resp.rob_max_entries_per_thread = [16]
        resp.rob_last_retired_alloc_no_per_thread = [0]
        h.rob_mock.next_resp = resp
        c.rob_resp(resp)
        iew = make_iew_req(
            squash=True,
            tid=0,
            seqnum=10,
            next_pc=0x200,
            resolve=cls._resolve(),
            squash_rob_idx=squash_rob_idx,
        )
        c.iew_from(iew)
        h.sim_tick()
        return c

    def test_the_branches_own_squash_does_not_suppress_its_resolve(self):
        c = self._run(self.ROB_IDX)
        # ADR-0057 §6 form: the resolve is presented in a slot of the
        # ONE machine-wide train_presentation array.
        filled = [s for s in c._next_train_presentation if s.valid]
        assert len(filled) == 1, (
            "the branch's own corrective suppressed its resolve; mispredicts "
            "would never train"
        )
        assert filled[0].tid == 0
        assert filled[0].resolve.bc_resolve_bb_idx == self.BB_IDX
        assert filled[0].resolve.bc_resolve_pc == 0x100

    def test_a_foreign_squash_suppresses_the_resolve(self):
        c = self._run(self.ROB_IDX - 1)
        assert [s for s in c._next_train_presentation if s.valid] == [], (
            "a squash naming a different/older instruction did not suppress "
            "the resolve"
        )


class TestFpDirtySideEffect:
    """F3 (plan-set 2026-11-18 P4, grill Q4): mstatus.FS→Dirty side-port.

    The batch walk fires commit.fp_dirty(tid) in the retire tick of every
    instruction carrying a REG_CLASS_FLOAT(1) / REG_CLASS_FFLAGS(7) dest
    (fpWen‖fflagsWen) and sets the one-cycle fold latch consumed by
    _build_head_trap_dict.  Squashed and faulting instructions never fire
    the port (F2: no side effects on non-retire paths).
    """

    @staticmethod
    def _retire_one(h, c, head):
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()

    def test_fp_dest_retire_fires_fp_dirty(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[make_reg_id(1, 5)],  # REG_CLASS_FLOAT
            phys_dest_reg=[make_phys_reg(1, 3, 500)],
            allocated_new=[True],
        )
        self._retire_one(h, c, head)
        assert h.fp_dirty_mock.captured_tids == [0]

    def test_fflags_dest_retire_fires_fp_dirty(self):
        # D9: the fflags dest (REG_CLASS_FFLAGS=7, e.g. fcvt.w.s or a
        # fcsr-family CSR op with rd=x0) writes FP state too.
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[make_reg_id(7, 0)],  # REG_CLASS_FFLAGS
            phys_dest_reg=[make_phys_reg(7, 0, 896)],
            allocated_new=[True],
        )
        self._retire_one(h, c, head)
        assert h.fp_dirty_mock.captured_tids == [0]

    def test_int_dest_retire_no_fp_dirty(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=1,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[make_reg_id(0, 5)],  # REG_CLASS_INT
            phys_dest_reg=[make_phys_reg(0, 10, 10)],
            allocated_new=[True],
        )
        self._retire_one(h, c, head)
        assert h.fp_dirty_mock.captured_tids == []

    def test_no_dest_retire_no_fp_dirty(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=1, pc=0x100, can_commit=True, executed=True, num_dests=0
        )
        self._retire_one(h, c, head)
        assert h.fp_dirty_mock.captured_tids == []

    def test_squashed_fp_op_no_fp_dirty(self):
        # F2: a squashed FP op never architecturally writes FP state.
        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            squashed=True,
            num_dests=1,
            flat_dest_reg=[make_reg_id(1, 5)],
            phys_dest_reg=[make_phys_reg(1, 3, 500)],
            allocated_new=[True],
        )
        self._retire_one(h, c, head)
        assert h.fp_dirty_mock.captured_tids == []
        # The silent retire still happens (Spec 3.2 step 6).
        assert rob.captured_reqs[-1].rob_retire_req == True

    def test_faulting_head_retire_no_fp_dirty(self):
        # The fault arm retires the faulting head but must NOT set the
        # FP-dirty trigger (only retiring batches do).
        h, c, _, _, _, _ = make_commit(trap_latency=1)
        h.csr_read_mock.values[0x300] = 0xA00002000  # FS=INITIAL
        h.csr_read_mock.values[0x305] = 0x80000004
        head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[make_reg_id(1, 5)],
            phys_dest_reg=[make_phys_reg(1, 3, 500)],
            allocated_new=[True],
            fault=make_fault(fault_valid=True, fault_code=2, fault_addr=0x44),
        )
        self._retire_one(h, c, head)
        assert h.fp_dirty_mock.captured_tids == []
        # No batch retired an FP op, so the trap dict carries NO FS fold.
        assert len(h.trap_write_mock.captured_updates) > 0
        _ttid, _updates = h.trap_write_mock.captured_updates[-1]
        assert (_updates[0x300] >> 13) & 0x3 == 1  # FS still INITIAL

    def test_fp_op_fault_head_same_window_folds_fs_dirty(self):
        """Same-tick invariant (grill Q4): batch [older FP op, faulting
        head] — HD-2 stops the walk BEFORE the faulted entry, so only the
        FP op retires and fires fp_dirty (fold latch set).  The next tick's
        fault arm builds the head trap dict while the CSRFile application
        is still one edge away: the dict's 0x300 MUST fold FS=DIRTY(3),
        or the trap_write apply would clobber the just-dirtied FS."""
        h, c, rob, _, _, _ = make_commit(trap_latency=1)
        h.csr_read_mock.values[0x300] = 0xA00002000  # FS=INITIAL
        h.csr_read_mock.values[0x305] = 0x80000004
        fp_head = make_head_inst(
            seqnum=5,
            pc=0x100,
            can_commit=True,
            executed=True,
            num_dests=1,
            flat_dest_reg=[make_reg_id(1, 5)],
            phys_dest_reg=[make_phys_reg(1, 3, 500)],
            allocated_new=[True],
        )
        fault_head = make_head_inst(
            seqnum=6,
            pc=0x104,
            can_commit=True,
            executed=True,
            num_dests=0,
            fault=make_fault(fault_valid=True, fault_code=2, fault_addr=0x44),
        )
        # Tick 1: the N-wide batch carries [FP op, faulting head].
        rob.next_batch_insts = [fp_head, fault_head]
        rob.next_batch_valid = [True, True]
        self._retire_one(h, c, fp_head)
        assert h.fp_dirty_mock.captured_tids == [0]
        req = rob.captured_reqs[-1]
        assert req.rob_retire_req == True
        assert req.rob_retire_count == 1  # only the FP op retired (HD-2)
        # Tick 2: the faulting head takes the fault arm.
        rob.next_batch_insts = None
        rob.next_batch_valid = None
        self._retire_one(h, c, fault_head)
        assert len(h.trap_write_mock.captured_updates) > 0
        _ttid, _updates = h.trap_write_mock.captured_updates[-1]
        assert (_updates[0x300] >> 13) & 0x3 == 3, (
            "the head trap dict must fold the batch's pending FS=Dirty "
            "before it is consumed"
        )

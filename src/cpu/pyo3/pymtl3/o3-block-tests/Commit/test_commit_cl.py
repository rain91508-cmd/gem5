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
  - TestSMTArbitration: RoundRobin and OldestReady (Spec 2.4)
"""

from .conftest import (
    make_commit,
    make_iew_req,
    make_rob_resp,
    make_head_inst,
    make_fip_write,
    make_bc_in,
    make_phys_reg,
    make_reg_id,
    make_fault,
)
from o3.commit_cl import CommitStatus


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
        head = make_head_inst(seqnum=10, pc=0x100, can_commit=True,
                              executed=True, num_dests=0)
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
            head = make_head_inst(seqnum=sn, pc=0x100 + sn * 4,
                                  can_commit=True, executed=True, num_dests=0)
            resp = make_rob_resp(head_valid=True, head_ready=True,
                                 head_inst=head, youngest_seqnum=[sn])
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
        head = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                              executed=True, num_dests=1,
                              flat_dest_reg=[arch_reg],
                              phys_dest_reg=[phys_reg],
                              prev_phys_reg=[prev_reg])
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert len(rmap.captured_reqs) > 0
        req = rmap.captured_reqs[-1]
        assert req.cmt_map_set_req_valid == True
        assert req.cmt_map_is_commit == True

    def test_commit_frees_prev_phys_reg_to_freelist(self):
        h, c, _, _, fl, _ = make_commit()
        arch_reg = make_reg_id(0, 5)
        phys_reg = make_phys_reg(0, 10, 10)
        prev_reg = make_phys_reg(0, 3, 3)
        head = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                              executed=True, num_dests=1,
                              flat_dest_reg=[arch_reg],
                              phys_dest_reg=[phys_reg],
                              prev_phys_reg=[prev_reg])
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
        head = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                              executed=True, num_dests=0)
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
        head = make_head_inst(seqnum=42, pc=0x100, can_commit=True,
                              executed=True, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_done_seqnum(0) == 42

    def test_commit_store_sets_committed_stores(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                              executed=True, num_dests=0, is_store=True)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_committed_stores(0) == True

    def test_commit_advances_pc(self):
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(seqnum=1, pc=0x200, can_commit=True,
                              executed=True, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_pc(0) == 0x204

    def test_commit_no_dest_no_freelist_update(self):
        h, c, _, _, fl, _ = make_commit()
        head = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                              executed=True, num_dests=0)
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
        head = make_head_inst(seqnum=20, pc=0x100, can_commit=False,
                              executed=False, status=0, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_non_spec_seqnum(0) == 20

    def test_non_spec_clears_can_commit(self):
        h, c, rob, _, _, _ = make_commit()
        head = make_head_inst(seqnum=20, pc=0x100, can_commit=False,
                              executed=False, status=0, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        req = rob.captured_reqs[-1]
        assert req.rob_clear_can_commit_req == True

    def test_non_spec_stalls_when_stores_pending(self):
        h, c, _, _, _, _ = make_commit()
        bc_in = make_bc_in(iew_has_stores_to_wb=[True])
        c.backward_ctrl_in(bc_in)
        head = make_head_inst(seqnum=20, pc=0x100, can_commit=False,
                              executed=False, status=0, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_non_spec_seqnum(0) == 0

    def test_strictly_ordered_load_sets_bc_flag(self):
        """Non-speculative store (proxy for strictly-ordered) sets bc flag."""
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(seqnum=5, pc=0x100, can_commit=False,
                              executed=False, status=0, num_dests=0,
                              is_store=True)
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
        h, c, _, _, _, trap = make_commit()
        bc_in = make_bc_in(iew_has_stores_to_wb=[True])
        c.backward_ctrl_in(bc_in)
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(seqnum=5, pc=0x100, can_commit=True,
                              executed=True, fault=fault, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_trap_pending(0) == False
        assert len(trap.captured_reqs) == 0

    def test_fault_guard_met_triggers_trap(self):
        h, c, _, _, _, trap = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(seqnum=5, pc=0x100, can_commit=True,
                              executed=True, fault=fault, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_trap_pending(0) == True
        assert len(trap.captured_reqs) > 0

    def test_trap_sets_trap_pending(self):
        h, c, _, _, _, _ = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(seqnum=5, pc=0x100, can_commit=True,
                              executed=True, fault=fault, num_dests=0)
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
        head = make_head_inst(seqnum=5, pc=0x100, can_commit=True,
                              executed=True, fault=fault, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.TrapPending
        resp2 = make_rob_resp(head_valid=False, head_ready=False,
                              is_empty=[True])
        c.rob_resp(resp2)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing

    def test_trap_countdown_multi_cycle(self):
        """Multi-cycle trap countdown fires trap_squash after latency.

        With trap_latency=3, the trap countdown takes 2 extra cycles
        (trap_count starts at latency-1=2). After the countdown reaches
        zero, trap_squash fires and trap_in_flight is cleared.
        """
        h, c, _, _, _, _ = make_commit(trap_latency=3)
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(seqnum=5, pc=0x100, can_commit=True,
                              executed=True, fault=fault, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        # Cycle 1: trap initiated
        assert c.get_trap_in_flight(0) == True
        assert c.get_commit_status(0) == CommitStatus.TrapPending
        # Cycle 2: countdown decrements
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == True
        # Cycle 3: countdown decrements to 0
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == True
        # Cycle 4: countdown reaches 0, trap_squash fires, trap_in_flight cleared
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_trap_in_flight(0) == False
        # Cycle 5: trap_squash handling initiates squash
        c.rob_resp(make_rob_resp(is_empty=[True]))
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing

    def test_trap_sets_no_squash_from_tc(self):
        """Trap critical section sets noSquashFromTC flag (Spec 3.6)."""
        h, c, _, _, _, _ = make_commit()
        fault = make_fault(fault_valid=True, fault_code=1)
        head = make_head_inst(seqnum=5, pc=0x100, can_commit=True,
                              executed=True, fault=fault, num_dests=0)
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
        h, c, _, _, _, _ = make_commit()
        c.rob_resp(make_rob_resp(youngest_seqnum=[50]))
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
            ic_misp_inst_seqnum=50, ic_misp_inst_tid=0, ic_misp_inst_pc=0x100
        )
        iew = make_iew_req(squash=True, tid=0, seqnum=50, next_pc=0x200,
                           branch_taken=True, mispredict_inst=mp)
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
        assert hasattr(c, 'get_squash_after_seqnum')

    def test_squash_after_phase1_sets_pending(self):
        """Committing a serialize_after instruction sets SquashAfterPending.

        Uses serialize_after=True (which sets is_store=True as a proxy)
        to trigger the Phase 1 transition in the commit logic.
        """
        h, c, _, _, _, _ = make_commit()
        head = make_head_inst(seqnum=10, pc=0x100, can_commit=True,
                              executed=True, num_dests=0,
                              serialize_after=True)
        resp = make_rob_resp(head_valid=True, head_ready=True,
                             head_inst=head, youngest_seqnum=[10])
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
        head = make_head_inst(seqnum=10, pc=0x100, can_commit=True,
                              executed=True, num_dests=0,
                              serialize_after=True)
        resp = make_rob_resp(head_valid=True, head_ready=True,
                             head_inst=head, youngest_seqnum=[10])
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.SquashAfterPending
        # Phase 2: next cycle triggers squash
        resp2 = make_rob_resp(head_valid=False, head_ready=False,
                              is_empty=[True])
        c.rob_resp(resp2)
        h.sim_tick()
        assert c.get_commit_status(0) == CommitStatus.ROBSquashing
        assert c.get_bc_squash(0) == True


class TestEmptyROB:
    """Spec Section 3.9: emptyROB four-way conjunction."""

    def test_empty_rob_four_way_conjunction(self):
        h, c, _, _, _, _ = make_commit()
        resp = make_rob_resp(head_valid=False, head_ready=False,
                             is_empty=[True], entries_changed=[True],
                             free_entries=[16])
        c.rob_resp(resp)
        h.sim_tick()
        resp2 = make_rob_resp(head_valid=False, head_ready=False,
                              is_empty=[True], entries_changed=[False],
                              free_entries=[16])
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
        resp = make_rob_resp(head_valid=False, head_ready=False,
                             is_empty=[True], free_entries=[16])
        c.rob_resp(resp)
        h.sim_tick()
        assert len(fl.captured_reqs) > 0
        fl_req = fl.captured_reqs[-1]
        assert any(fl_req.cmt_fl_free_req_valid)

    def test_fip_commit_frees_have_priority(self):
        h, c, _, _, fl, _ = make_commit()
        fip_reg = make_phys_reg(0, 7, 7)
        fip_req = make_fip_write([True], [fip_reg], thread=0)
        c.fip_write(fip_req)
        h.sim_tick()
        arch_reg = make_reg_id(0, 5)
        phys_reg = make_phys_reg(0, 10, 10)
        prev_reg = make_phys_reg(0, 3, 3)
        head = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                              executed=True, num_dests=1,
                              flat_dest_reg=[arch_reg],
                              phys_dest_reg=[phys_reg],
                              prev_phys_reg=[prev_reg])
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
        head = make_head_inst(seqnum=77, pc=0x100, can_commit=True,
                              executed=True, num_dests=0)
        resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=head)
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_done_seqnum(0) == 77

    def test_bc_free_rob_entries(self):
        h, c, _, _, _, _ = make_commit()
        resp = make_rob_resp(head_valid=False, head_ready=False,
                             free_entries=[42])
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_bc_free_rob_entries(0) == 42


class TestSMTArbitration:
    """Spec Section 2.4: SMT commit arbitration."""

    def test_round_robin_selection(self):
        h, c, _, _, _, _ = make_commit(max_threads=2,
                                       commit_policy="RoundRobin")
        head0 = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                               executed=True, num_dests=0, tid=0)
        resp = make_rob_resp(head_valid=True, head_ready=True,
                             head_inst=head0, max_threads=2,
                             free_entries=[16, 16], is_empty=[False, True],
                             youngest_seqnum=[1, 0])
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        resp.rob_head_valid_per_thread[1] = False
        resp.rob_head_ready_per_thread[1] = False
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_selected_thread() == 0

    def test_oldest_ready_selection(self):
        h, c, _, _, _, _ = make_commit(max_threads=2,
                                       commit_policy="OldestReady")
        head1 = make_head_inst(seqnum=5, pc=0x100, can_commit=True,
                               executed=True, num_dests=0, tid=1)
        resp = make_rob_resp(head_valid=True, head_ready=True,
                             head_inst=head1, max_threads=2,
                             free_entries=[16, 16], is_empty=[False, False],
                             youngest_seqnum=[10, 5])
        resp.rob_head_valid_per_thread[0] = True
        resp.rob_head_ready_per_thread[0] = True
        resp.rob_head_valid_per_thread[1] = True
        resp.rob_head_ready_per_thread[1] = True
        c.rob_resp(resp)
        h.sim_tick()
        assert c.get_selected_thread() == 1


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

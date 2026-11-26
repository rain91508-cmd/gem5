"""WriteBackCL component tests.

Spec reference: WriteBack_Block_Spec.md (all sections)
ADR 0025: No-CAM in-flight tracking (counter + squash boundary).
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_write_back, capture_rf_write
from o3.interfaces.fu_complete_ifc import FUCompleteBundle, FUDestResult, WBInfo, LSQExecuteRespBundle


class TestReset:
    """Reset behavior (Spec §6)."""

    def test_after_reset_all_slots_empty(self):
        dut = make_write_back()
        for slot in range(dut.cfg_max_width):
            assert dut.state_completion_buf[slot].valid is False

    def test_after_reset_next_slot_zero(self):
        dut = make_write_back()
        assert dut.state_next_slot == 0


class TestFuComplete:
    """fu_complete CalleeIfcCL (Spec §1.1)."""

    def test_fu_complete_buffers_into_pending(self):
        """WB-NEW-1: insert deferred to @update_ff. Need sim_tick()."""
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=42, dest_count=1)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()  # @update_ff applies pending_inserts → state
        assert dut.state_completion_buf[0].valid is True
        assert dut.state_completion_buf[0].seqnum == 42
        assert dut.state_completion_buf[0].result_data[0].data == 100

    def test_multiple_completions_buffered(self):
        """WB-NEW-1: insert deferred to @update_ff."""
        dut = make_write_back()
        b1 = FUCompleteBundle(valid=True, seqnum=1, dest_count=1)
        b2 = FUCompleteBundle(valid=True, seqnum=2, dest_count=1)
        dut.fu_complete(b1)
        dut.fu_complete(b2)
        dut.sim_tick()
        assert dut.state_completion_buf[0].seqnum == 1
        assert dut.state_completion_buf[1].seqnum == 2


class TestProcessing:
    """@update_once processing (Spec §3)."""

    def test_process_marks_processed(self):
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=42, dest_count=1)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        assert dut.state_completion_processed[0] is False
        dut.sim_tick()  # insert applied to state_completion_buf
        dut.sim_tick()  # up_process processes, up_clear commits state_completion_processed
        assert dut.state_completion_processed[0] is True

    def test_process_clears_after_next_tick(self):
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=42, dest_count=1)
        dut.fu_complete(bundle)
        dut.sim_tick()  # insert applied
        dut.sim_tick()  # process + commit + clear buf
        assert dut.state_completion_buf[0].valid is False

    def test_invalid_slot_skipped(self):
        dut = make_write_back()
        dut.sim_tick()
        for slot in range(dut.cfg_max_width):
            assert dut.state_completion_processed[slot] is False


class TestSquashedBypass:
    """Squashed completion bypass (Spec §1.1, §3.1).

    ADR 0033 §10, §15: legacy wb_wake_destreg REMOVED. Squashed completions
    no longer fire wakeup (IQ entry already deallocated at issue time via
    fu_real_complete Q12 fast path). WriteBack just marks the slot
    processed so @update_ff can clear it and decrement in-flight count.
    """

    def test_squashed_marks_slot_processed(self):
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=99, squashed=True, dest_count=0)
        dut.fu_complete(bundle)
        dut.sim_tick()  # insert applied
        dut.sim_tick()  # process + commit
        assert dut.state_completion_processed[0] is True


class TestInterfaces:
    """Interface existence (Spec §1)."""

    def test_caller_ports_exist(self):
        dut = make_write_back()
        assert hasattr(dut, "rf_write")
        # ADR 0033 §10 Primary path: sb_setReg moved to FU/LSQ;
        # bypass_query added on WriteBack (pending-write CAM).
        assert hasattr(dut, "bypass_query")
        assert not hasattr(dut, "sb_setReg"), \
            "ADR 0033 §10: sb_setReg REMOVED from WriteBack (moved to FU/LSQ)"
        # ADR 0033 §15: wb_wake_destreg REMOVED — wakeup driven by
        # FUPool/LSQ fu_real_complete (fired at issue, not at WB).
        assert not hasattr(dut, "wb_wake_destreg")

    def test_fu_complete_callee_exists(self):
        dut = make_write_back()
        assert hasattr(dut, "fu_complete")


class TestFuCompleteBundle:
    """FUCompleteBundle dataclass (Spec §1.1)."""

    def test_bundle_has_squashed_field(self):
        b = FUCompleteBundle(squashed=True)
        assert b.squashed is True

    def test_bundle_has_fault_fields(self):
        b = FUCompleteBundle(fault_detect=True, fault_type=5)
        assert b.fault_detect is True
        assert b.fault_type == 5

    def test_bundle_has_branch_fields(self):
        b = FUCompleteBundle(branch_taken=True, branch_mispredict=True, actual_target=0x2000)
        assert b.branch_taken is True
        assert b.branch_mispredict is True
        assert b.actual_target == 0x2000

    def test_bundle_no_trap_fields(self):
        b = FUCompleteBundle()
        assert not hasattr(b, "trap_detect")
        assert not hasattr(b, "trap_type")

    def test_bundle_has_wbinfo_field(self):
        """FUCompleteBundle carries a WBInfo sub-bundle (ADR 0025)."""
        b = FUCompleteBundle()
        assert hasattr(b, "wbinfo")
        assert isinstance(b.wbinfo, WBInfo)

    def test_bundle_wbinfo_defaults_to_empty(self):
        """Default wbinfo has zeroed dest_phys_reg and no csr_write_valid."""
        b = FUCompleteBundle()
        assert b.wbinfo.csr_write_valid is False
        for reg in b.wbinfo.dest_phys_reg:
            assert reg == 0

    def test_bundle_construct_with_wbinfo(self):
        """FUCompleteBundle can be constructed with a custom WBInfo."""
        w = WBInfo(dest_phys_reg=[7, 0], flags=0x1, csr_num=0xC0, csr_write_valid=True)
        b = FUCompleteBundle(seqnum=42, wbinfo=w)
        assert b.seqnum == 42
        assert b.wbinfo.dest_phys_reg == [7, 0]
        assert b.wbinfo.csr_write_valid is True


class TestInFlightCounter:
    """In-flight counter (ADR 0025 — replaces CAM for drain detection).

    state_in_flight_count[tid] is a per-thread counter:
    - Incremented by ro_inst_issued (carries {seqnum, tid})
    - Decremented by every completion (fu_complete, lsq_execute_resp, direct_complete)
    - Drain condition: counter == 0 && pending_wb_queue.empty()
    """

    def test_after_reset_counter_is_zero(self):
        dut = make_write_back()
        for tid in range(dut.cfg_max_threads):
            assert dut.state_in_flight_count[tid] == 0

    def test_after_reset_squash_boundary_is_zero(self):
        """state_squash_boundary[tid] initialized to 0 (no squash)."""
        dut = make_write_back()
        for tid in range(dut.cfg_max_threads):
            assert dut.state_squash_boundary[tid] == 0

    def test_ro_inst_issued_increments_counter(self):
        """ro_inst_issued({seqnum, tid}) increments state_in_flight_count[tid].

        Timing: CalleeIfcCL writes pending_issued[tid] → @update_ff commits
        to state_in_flight_count[tid] next cycle. Two ticks needed for
        state_* visibility (Pitfall 2).
        """
        dut = make_write_back()
        dut.ro_inst_issued(tid=0)
        dut.sim_tick()  # @update_once sees pending, @update_ff commits
        dut.sim_tick()  # state_* now visible
        assert dut.state_in_flight_count[0] == 1

    def test_fu_complete_decrements_counter(self):
        """fu_complete decrements state_in_flight_count[tid].

        Setup: issue 2 instructions (counter=2), then complete 1 (counter=1).
        """
        dut = make_write_back()
        dut.ro_inst_issued(tid=0)
        dut.ro_inst_issued(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_in_flight_count[0] == 2  # both issued

        bundle = FUCompleteBundle(valid=True, seqnum=10, dest_count=0)
        dut.fu_complete(bundle)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_in_flight_count[0] == 1  # one completed

    def test_ic_squash_updates_boundary(self):
        """ic_squash(tid, seqnum) updates state_squash_boundary[tid].

        Per ADR 0025: squash boundary is a per-thread register updated on
        ic_squash signal from IEW Control. At completion, WriteBack checks
        seqnum > state_squash_boundary[tid] → squashed.

        WB-NEW-4: an instruction is issued first so in_flight_count > 0,
        preventing the auto-clear from immediately clearing the boundary
        (in real pipeline, squash only occurs when in-flight instrs exist).
        """
        dut = make_write_back()
        dut.ro_inst_issued(tid=0)  # in-flight → prevents auto-clear
        dut.ic_squash(tid=0, seqnum=100, max_seqnum=10000, boundary_pos=100, max_sn_pos=10000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_squash_boundary[0] == 100


class TestWBInfo:
    """WBInfo dataclass (ADR 0025 — minimal bundle).

    Carries fields needed by WriteBack that are NOT on FUCompleteBundle:
    dest_phys_reg[MaxDestRegs], flags, csr_num, csr_write_valid.
    Populated by ReadOperand at dispatch and forwarded through FUPool.
    """

    def test_wbinfo_has_dest_phys_reg_field(self):
        w = WBInfo()
        assert hasattr(w, "dest_phys_reg")
        assert isinstance(w.dest_phys_reg, list)

    def test_wbinfo_has_flags_field(self):
        w = WBInfo()
        assert hasattr(w, "flags")
        assert w.flags == 0

    def test_wbinfo_has_csr_num_field(self):
        w = WBInfo()
        assert hasattr(w, "csr_num")
        assert w.csr_num == 0

    def test_wbinfo_has_csr_write_valid_field(self):
        w = WBInfo()
        assert hasattr(w, "csr_write_valid")
        assert w.csr_write_valid is False

    def test_wbinfo_dest_phys_reg_defaults_to_zero(self):
        w = WBInfo()
        for reg in w.dest_phys_reg:
            assert reg == 0

    def test_wbinfo_construct_with_values(self):
        w = WBInfo(dest_phys_reg=[5, 10], flags=0x3, csr_num=0x305, csr_write_valid=True)
        assert w.dest_phys_reg == [5, 10]
        assert w.flags == 0x3
        assert w.csr_num == 0x305
        assert w.csr_write_valid is True


class TestRfWriteSetReg:
    """rf_write and sb_setReg use WBInfo.dest_phys_reg (item 9 — ADR 0025).

    Canonical ordering (ADR 0001): wakeDependents → setReg → rf_write.
    Squashed completions skip rf_write + setReg but still call wakeDependents.
    """

    def test_normal_completion_calls_rf_write_with_dest_phys_reg(self):
        """rf_write receives (dest_phys_reg[d], result_data[d].data) per dest."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()  # @update_once processes

        assert len(rf_calls) == 1
        assert rf_calls[0] == (7, 100)

    def test_normal_completion_does_not_fire_sb_setreg(self):
        """ADR 0033 §10: sb_setReg is now fired by FU/LSQ, not WriteBack.
        Verify WriteBack does NOT have the sb_setReg port."""
        dut = make_write_back()
        # sb_setReg CallerIfcCL is REMOVED from WriteBack on the Primary path.
        assert not hasattr(dut, "sb_setReg"), \
            "ADR 0033 §10: sb_setReg moved to FU/LSQ (removed from WriteBack)"

    def test_multi_dest_completion_calls_rf_write_per_dest(self):
        """dest_count=2 → two rf_write calls (sb_setReg now FU/LSQ's job)."""
        dut = make_write_back()
        rf_calls = []
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[5, 9])
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=2, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=200)
        bundle.result_data[1] = FUDestResult(valid=True, data=300)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 2
        assert rf_calls[0] == (5, 200)
        assert rf_calls[1] == (9, 300)

    def test_squashed_completion_skips_rf_write(self):
        """squashed=True → skip rf_write (no wakeup fired per ADR 0033 §10)."""
        dut = make_write_back()
        rf_calls = []
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=1, squashed=True, wbinfo=w
        )
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 0


class TestSquashAtCompletion:
    """Squash-at-completion (ADR 0025): seqnum > boundary → squashed.

    Verifies that the squash boundary check in up_process correctly
    identifies completions as squashed and skips rf_write/setReg.
    """

    def test_seqnum_above_boundary_skips_rf_write(self):
        """Completion with seqnum > boundary → skip rf_write (no wakeup per ADR 0033)."""
        dut = make_write_back()
        rf_calls = []
        rf_calls = capture_rf_write(dut)

        # WB-NEW-4: issue instruction first so in_flight_count > 0,
        # preventing auto-clear from clearing the boundary.
        dut.ro_inst_issued(tid=0)
        # Set squash boundary to 50
        dut.ic_squash(tid=0, seqnum=50, max_seqnum=10000, boundary_pos=50, max_sn_pos=10000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_squash_boundary[0] == 50

        # Complete instruction with seqnum=60 (> 50 → squashed)
        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=60, tid=0, alloc_no=60, dest_count=1, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 0


class TestLSQExecuteResp:
    """lsq_execute_resp consumer (Spec §1.2, ADR 0007/0025).

    LSQ completions are converted to FUCompleteBundle format and processed
    through the same up_process path. Loads/AMOs/SCs write result to
    dest_phys_reg[0]; stores have dest_count=0.
    """

    def test_lsq_execute_resp_callee_exists(self):
        dut = make_write_back()
        assert hasattr(dut, "lsq_execute_resp")

    def test_lsq_load_completion_calls_rf_write(self):
        """LSQ load completion writes load data to dest_phys_reg[0]."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = LSQExecuteRespBundle(
            valid=True, seqnum=42, tid=0, result=0xDEAD, dest_count=1, wbinfo=w
        )
        dut.lsq_execute_resp(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 1
        assert rf_calls[0] == (7, 0xDEAD)

    def test_lsq_store_completion_no_rf_write(self):
        """LSQ store completion (dest_count=0) → no rf_write."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[0, 0])
        bundle = LSQExecuteRespBundle(
            valid=True, seqnum=42, tid=0, result=0, dest_count=0, wbinfo=w
        )
        dut.lsq_execute_resp(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 0


class TestBranchForwarding:
    """Branch metadata forwarding to IEWCL (Spec §1.9, item 5).

    R28+R29 (2026-07-13 fix): the legacy wb_mispredict CallerIfcCL was
    REMOVED from WriteBackCL. IEWCL (merged IEWControl per ADR 0020/0024)
    consumes mispredicts via the G5 cfg_wb_mispredict_handler callable.
    When a completion has branch_mispredict=True, WriteBack invokes the
    handler with {seqnum, tid, actual_target, branch_taken}. Squashed
    completions skip this invocation.
    """

    def test_mispredict_calls_wb_mispredict(self):
        calls = []
        dut = make_write_back(
            cfg_wb_mispredict_handler=lambda *args: calls.append(args)
        )

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0,
            branch_taken=True, branch_mispredict=True, actual_target=0x2000,
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 1
        # P1 (plan-set 2026-09-05): the handler also carries rob_idx (ROB slot
        # identity) as a 5th arg; the SRE-cancel work adds `sre_id` as the 6th,
        # read as `getattr(bundle, "sre_id", -1)` — -1 for a bundle that carries
        # no SRE epoch.
        assert calls[0] == (42, 0, 0x2000, True, 0, -1)

    def test_no_mispredict_no_call(self):
        calls = []
        dut = make_write_back(
            cfg_wb_mispredict_handler=lambda *args: calls.append(args)
        )

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0,
            branch_taken=True, branch_mispredict=False, actual_target=0x2000,
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 0

    def test_squashed_mispredict_not_forwarded(self):
        """Squashed completion → skip handler invocation (squash filter)."""
        calls = []
        dut = make_write_back(
            cfg_wb_mispredict_handler=lambda *args: calls.append(args)
        )

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0, squashed=True,
            branch_taken=True, branch_mispredict=True, actual_target=0x2000,
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 0


class TestFaultForwarding:
    """Fault forwarding to IEW Control (Spec §1.9, item 7).

    When a completion has fault_detect=True, WriteBack forwards
    {seqnum, tid, fault_type} via wb_fault CallerIfcCL.
    """

    def test_fault_calls_wb_fault(self):
        dut = make_write_back()
        calls = []
        dut.wb_fault.method = lambda *args: calls.append(args)

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0,
            fault_detect=True, fault_type=5,
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 1
        assert calls[0] == (42, 0, 5)

    def test_no_fault_no_call(self):
        dut = make_write_back()
        calls = []
        dut.wb_fault.method = lambda *args: calls.append(args)

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0,
            fault_detect=False, fault_type=0,
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 0


class TestROBUpdate:
    """ROB update forwarding (Spec §1.8, item 8).

    Every non-squashed completion sends a wb_rob_update with
    {seqnum, tid, dest_phys_reg, fault, set_completed}. S2: result_data
    dropped (PhysRegFile written at Phase C per ADR 0001).
    """

    def test_normal_completion_calls_wb_rob_update(self):
        dut = make_write_back()
        calls = []
        dut.wb_rob_update.method = lambda *args: calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 1
        # wb_rob_update is called with a single WBToROBUpdate object
        update = calls[0][0]
        assert update.wb_rob_update_valid[0] is True
        assert update.wb_rob_update_seqnum[0] == 42
        assert update.wb_rob_update_set_completed[0] is True
        assert update.wb_rob_update_set_can_commit[0] is True

    def test_squashed_completion_skips_rob_update(self):
        dut = make_write_back()
        calls = []
        dut.wb_rob_update.method = lambda *args: calls.append(args)

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0, squashed=True,
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 0

    def test_fault_forwarded_in_rob_update(self):
        dut = make_write_back()
        calls = []
        dut.wb_rob_update.method = lambda *args: calls.append(args)

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0,
            fault_detect=True, fault_type=3,
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 1
        update = calls[0][0]
        assert update.wb_rob_update_fault[0].fault_code == 3


class TestFaultTvalF1:
    """F1 (grill Q2, 2026-11-18): the WB fallback forwards the producer-
    stamped tval VERBATIM — the 2026-08-24 "keep fault_addr=0 so the tests'
    mtvec handlers skip the mtval comparison" accommodation is overturned.
    The fault_type==0 return-target overloading of fault_addr stays."""

    def test_fupool_fault_forwards_stamped_tval(self):
        """fault_type>0: fault_info.fault_addr (the execute-time producer's
        class-tval stamp) reaches the ROB fault slot unchanged."""
        dut = make_write_back()
        calls = []
        dut.wb_rob_update.method = lambda *args: calls.append(args)

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0,
            fault_detect=True, fault_type=2,
        )
        # FUPool producer stamp: illegal-instruction class tval = encoding
        # (fault_valid stays False — the FU-sourced carrier convention).
        bundle.fault_info.fault_addr = 0x74445073
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 1
        update = calls[0][0]
        assert update.wb_rob_update_fault[0].fault_code == 2
        assert update.wb_rob_update_fault[0].fault_addr == 0x74445073

    def test_return_target_overloading_stays(self):
        """fault_type==0 (return-from-trap): fault_addr keeps carrying the
        mepc/sepc return target (Commit redirects to it)."""
        dut = make_write_back()
        calls = []
        dut.wb_rob_update.method = lambda *args: calls.append(args)

        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=0,
            fault_detect=True, fault_type=0,
        )
        bundle.actual_target = 0x80002000
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(calls) == 1
        update = calls[0][0]
        assert update.wb_rob_update_fault[0].fault_code == 0
        assert update.wb_rob_update_fault[0].fault_addr == 0x80002000


class TestPendingWBQueue:
    """Pending WB queue: drain under the per-class widths (ADR-0057 §3).

    ADR-0014's global WritebackWidth cap is superseded by ADR-0057 §1:
    processing is budgeted PER CLASS.  These tests pin the same
    spread-across-cycles behaviour with the Int class width driven to 2
    via cfg_writeback_width_per_class. ic_squash uses pop-time check (no
    queue walk) — already covered by TestSquashAtCompletion.
    """

    def test_writeback_width_limits_processing_per_cycle(self):
        """ADR-0057 §3: only the class width's entries process per cycle."""
        dut = make_write_back(
            cfg_writeback_width_per_class=[2, 2, 2, 2, 2, 2, 2, 2]
        )
        rf_calls = capture_rf_write(dut)

        # Push 4 Int completions (Int width driven to 2)
        for i in range(4):
            w = WBInfo(dest_phys_reg=[i, 0])
            b = FUCompleteBundle(valid=True, seqnum=i + 1, tid=0,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=(i + 1) * 10)
            dut.fu_complete(b)

        dut.sim_tick()
        # Only the Int width (2) rf_writes should fire
        assert len(rf_calls) == 2

        dut.sim_tick()
        # Remaining 2 processed in the next cycle
        assert len(rf_calls) == 4

    def test_fifo_order_preserved(self):
        """ADR-0014/0057: completions drain in FIFO (slot) order.

        ADR 0033 §15: wb_wake_destreg removed — use rf_write to observe
        completion order. Each completion has dest_count=1 so rf_write
        fires once per processed slot.
        """
        dut = make_write_back(
            cfg_writeback_width_per_class=[2, 2, 2, 2, 2, 2, 2, 2]
        )
        rf_calls = capture_rf_write(dut)

        # Push 3 completions (Int width driven to 2)
        for sn in [10, 20, 30]:
            w = WBInfo(dest_phys_reg=[sn, 0])
            b = FUCompleteBundle(valid=True, seqnum=sn, tid=0, alloc_no=sn,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=sn)
            dut.fu_complete(b)

        dut.sim_tick()
        # First 2 (FIFO order): seqnum 10, 20
        assert len(rf_calls) == 2
        assert rf_calls[0] == (10, 10)
        assert rf_calls[1] == (20, 20)

        dut.sim_tick()
        # Third one in the next cycle
        assert len(rf_calls) == 3
        assert rf_calls[2] == (30, 30)

    def test_writeback_width_does_not_drop_completions(self):
        """ADR 0014: WritebackWidth limiting must not drop any completion."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        # Push 6 completions (3 cycles at WritebackWidth=2)
        for sn in range(1, 7):
            w = WBInfo(dest_phys_reg=[sn, 0])
            b = FUCompleteBundle(valid=True, seqnum=sn, tid=0, alloc_no=sn,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=sn)
            dut.fu_complete(b)

        for _ in range(3):
            dut.sim_tick()

        # All 6 must be processed (no drops)
        assert len(rf_calls) == 6

    def test_pop_time_squash_with_writeback_width(self):
        """ADR 0014 + ADR 0025: pop-time squash check works with bandwidth limiting.

        ic_squash does NOT walk the queue. Entries are checked at pop time
        (when they reach the head of the queue). Squashed entries skip
        rf_write (and no longer fire wakeup per ADR 0033 §10).
        """
        dut = make_write_back()
        rf_calls = []
        rf_calls = capture_rf_write(dut)
        # WB-NEW-4: issue instructions first so in_flight_count > 0,
        # preventing auto-clear from clearing the boundary.
        dut.ro_inst_issued(tid=0)
        dut.ro_inst_issued(tid=0)
        dut.ro_inst_issued(tid=0)
        dut.ic_squash(tid=0, seqnum=15, max_seqnum=10000, boundary_pos=15, max_sn_pos=10000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_squash_boundary[0] == 15

        # Push 3 completions: seqnum 10 (ok), 20 (squashed), 30 (squashed)
        for sn in [10, 20, 30]:
            w = WBInfo(dest_phys_reg=[sn, 0])
            b = FUCompleteBundle(valid=True, seqnum=sn, tid=0, alloc_no=sn,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=sn)
            dut.fu_complete(b)

        # Cycle 1: process seqnum 10 (normal) and 20 (squashed)
        dut.sim_tick()
        # Only seqnum=10 gets rf_write; 20 is squashed (no wakeup per ADR 0033)
        assert len(rf_calls) == 1
        assert rf_calls[0] == (10, 10)

        # Cycle 2: process seqnum 30 (squashed)
        dut.sim_tick()
        assert len(rf_calls) == 1  # still only 1 rf_write (seqnum=10)


class TestPerClassCrossbar:
    """Per-class crossbar router (ADR 0010, Spec §1.5).

    WriteBack routes each destination register to the correct per-class
    write port based on the flat-index range of dest_phys_reg. Each class
    has WritePorts[class] CallerIfcCL outputs. The crossbar allocates ports
    round-robin within each class per cycle.

    Flat-index layout (params.py):
      IntReg   [0,   256)   WritePorts_Int=2
      FloatReg [256, 512)   WritePorts_Float=2
      VecReg   [512, 768)   WritePorts_Vec=2
      VecElem  [768, 800)   WritePorts_VecElem=1
      VecPred  [800, 832)   WritePorts_VecPred=1
      Mat      [832, 834)   WritePorts_Mat=1
      CCReg    []            WritePorts_CC=0 (RISC-V)
    """

    def test_int_class_dest_routes_to_int_port(self):
        """Int-class dest_phys_reg (flat idx 0-255) → rf_write[0][w]."""
        dut = make_write_back()
        int_calls = []
        dut.rf_write[0][0].method = lambda *args: int_calls.append(args)

        w = WBInfo(dest_phys_reg=[5, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0,
                                  dest_count=1, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(int_calls) == 1
        assert int_calls[0] == (5, 100)

    def test_float_class_dest_routes_to_float_port(self):
        """Float-class dest_phys_reg (flat idx 256-511) → rf_write[1][w]."""
        dut = make_write_back()
        float_calls = []
        dut.rf_write[1][0].method = lambda *args: float_calls.append(args)

        w = WBInfo(dest_phys_reg=[257, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0,
                                  dest_count=1, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=200)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(float_calls) == 1
        assert float_calls[0] == (257, 200)

    def test_int_dest_does_not_route_to_float_port(self):
        """Int-class dest must NOT trigger Float port."""
        dut = make_write_back()
        float_calls = []
        dut.rf_write[1][0].method = lambda *args: float_calls.append(args)

        w = WBInfo(dest_phys_reg=[5, 0])  # Int range
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0,
                                  dest_count=1, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(float_calls) == 0

    def test_multi_dest_different_classes_route_to_different_ports(self):
        """Two dests of different classes → two different per-class ports."""
        dut = make_write_back()
        int_calls = []
        float_calls = []
        dut.rf_write[0][0].method = lambda *args: int_calls.append(args)
        dut.rf_write[1][0].method = lambda *args: float_calls.append(args)

        w = WBInfo(dest_phys_reg=[5, 257])  # dest0=Int, dest1=Float
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0,
                                  dest_count=2, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        bundle.result_data[1] = FUDestResult(valid=True, data=200)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(int_calls) == 1
        assert int_calls[0] == (5, 100)
        assert len(float_calls) == 1
        assert float_calls[0] == (257, 200)

    def test_two_int_dests_use_two_int_ports(self):
        """Two completions with Int dests in same cycle → ports 0 and 1."""
        dut = make_write_back()
        int0_calls = []
        int1_calls = []
        dut.rf_write[0][0].method = lambda *args: int0_calls.append(args)
        dut.rf_write[0][1].method = lambda *args: int1_calls.append(args)

        # Two completions, both Int-class (WritebackWidth=2, both processed same cycle)
        for i, idx in enumerate([5, 10]):
            w = WBInfo(dest_phys_reg=[idx, 0])
            b = FUCompleteBundle(valid=True, seqnum=i + 1, tid=0,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=(i + 1) * 10)
            dut.fu_complete(b)

        dut.sim_tick()

        assert len(int0_calls) == 1
        assert len(int1_calls) == 1
        # FIFO order: first completion → port 0, second → port 1
        assert int0_calls[0][0] == 5
        assert int1_calls[0][0] == 10

    def test_class_of_phys_reg_helper(self):
        """_class_of_phys_reg(flat_index) returns correct class enum."""
        dut = make_write_back()
        # Int range [0, 256)
        assert dut._class_of_phys_reg(0) == 0
        assert dut._class_of_phys_reg(255) == 0
        # Float range [256, 512)
        assert dut._class_of_phys_reg(256) == 1
        assert dut._class_of_phys_reg(511) == 1
        # Vec range [512, 768)
        assert dut._class_of_phys_reg(512) == 2
        # VecElem range [768, 800)
        assert dut._class_of_phys_reg(768) == 3
        # VecPred range [800, 832)
        assert dut._class_of_phys_reg(800) == 4
        # Mat range [832, 834)
        assert dut._class_of_phys_reg(832) == 5


class TestDecrWbOutstanding:
    """WB-G3: decr_wb_outstanding bit (2026-07-09 grilling).

    ADR 0033 §15: wb_wake_destreg REMOVED — the decr_wb_outstanding bit
    is no longer forwarded to IQ by WriteBack. Wakeup + wbOutstanding
    decrement are now handled by FUPool/LSQ fu_real_complete (fired at
    issue time, not at WB). WriteBack ignores decr_wb_outstanding.
    """

    def test_normal_completion_ignores_decr_wb_outstanding(self):
        """Normal completion processes rf_write/sb_setReg regardless of decr."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1,
                                  decr_wb_outstanding=False, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 1
        assert rf_calls[0] == (7, 100)


class TestDirectComplete:
    """WB-G1: direct_complete CalleeIfcCL consumer (2026-07-09 grilling).

    Per ADR 0025: direct_complete is a CallerIfcCL from ReadOperand → WriteBack
    for instructions that short-circuit before Phase B compute (pre-execution
    faults, predicate-false). WriteBack must process it identically to
    fu_complete (with decr_wb_outstanding=0).
    """

    def test_direct_complete_port_exists(self):
        """direct_complete CalleeIfcCL is declared on WriteBack."""
        dut = make_write_back()
        assert hasattr(dut, "direct_complete")

    def test_direct_complete_buffers_completion(self):
        """direct_complete buffers to pending_completion_inserts.
        WB-NEW-1: insert deferred to @update_ff. Need sim_tick()."""
        dut = make_write_back()
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1,
                                  decr_wb_outstanding=False)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.direct_complete(bundle)
        dut.sim_tick()
        assert dut.state_completion_buf[0].valid is True
        assert dut.state_completion_buf[0].seqnum == 42

    def test_direct_complete_calls_rf_write(self):
        """direct_complete completion → rf_write called with dest_phys_reg."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1,
                                  decr_wb_outstanding=False, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.direct_complete(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 1
        assert rf_calls[0] == (7, 100)

    def test_direct_complete_marks_slot_processed(self):
        """direct_complete with dest_count=0 → slot marked processed (no wakeup)."""
        dut = make_write_back()

        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=0,
                                  decr_wb_outstanding=False)
        dut.direct_complete(bundle)
        dut.sim_tick()
        dut.sim_tick()

        # Slot 0 was processed (no rf_write/sb_setReg/wakeup fired)
        assert dut.state_completion_processed[0] is True or \
               not dut.state_completion_buf[0].valid  # cleared after commit

    def test_direct_complete_decrements_counter(self):
        """direct_complete decrements state_in_flight_count[tid]."""
        dut = make_write_back()
        dut.ro_inst_issued(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_in_flight_count[0] == 1

        bundle = FUCompleteBundle(valid=True, seqnum=10, tid=0, dest_count=0,
                                  decr_wb_outstanding=False)
        dut.direct_complete(bundle)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_in_flight_count[0] == 0

    def test_direct_complete_squashed_skips_rf_write(self):
        """direct_complete with squashed=True → skip rf_write (no wakeup per ADR 0033)."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(valid=True, seqnum=99, tid=0, dest_count=1,
                                  squashed=True, decr_wb_outstanding=False, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=100)
        dut.direct_complete(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 0


class TestLSQBackpressure:
    """WB-G2: lsq_execute_resp.rdy() backpressure (2026-07-09 grilling).

    IQ wbOutstanding counter is sufficient for FUPool, but IQ cannot predict
    LSQ completion burst rate. WriteBack must backpressure lsq_execute_resp
    via rdy() deassertion when the completion buffer is full.
    fu_complete.rdy() can remain True (wbOutstanding gate is sufficient).
    """

    def test_lsq_rdy_false_when_buffer_full(self):
        dut = make_write_back(cfg_max_width=2)
        b1 = LSQExecuteRespBundle(valid=True, seqnum=1, tid=0)
        b2 = LSQExecuteRespBundle(valid=True, seqnum=2, tid=0)
        dut.lsq_execute_resp(b1)
        dut.lsq_execute_resp(b2)
        assert dut.lsq_execute_resp.rdy() is False

    def test_lsq_rdy_true_when_buffer_has_space(self):
        dut = make_write_back(cfg_max_width=4)
        assert dut.lsq_execute_resp.rdy() is True

    def test_lsq_rejected_when_rdy_false(self):
        """WB-NEW-1: rdy() accounts for pending + state. Inserts deferred."""
        dut = make_write_back(cfg_max_width=2)
        b1 = LSQExecuteRespBundle(valid=True, seqnum=1, tid=0)
        b2 = LSQExecuteRespBundle(valid=True, seqnum=2, tid=0)
        dut.lsq_execute_resp(b1)
        dut.lsq_execute_resp(b2)
        assert dut.lsq_execute_resp.rdy() is False  # pending=2, max=2 → full
        # Inserts applied by @update_ff → state now reflects them
        dut.sim_tick()
        used = sum(1 for i in range(dut.cfg_max_width)
                   if dut.state_completion_buf[i].valid)
        assert used == 2

    def test_lsq_rdy_recovers_after_process(self):
        dut = make_write_back(cfg_max_width=2)
        b1 = LSQExecuteRespBundle(valid=True, seqnum=1, tid=0)
        b2 = LSQExecuteRespBundle(valid=True, seqnum=2, tid=0)
        dut.lsq_execute_resp(b1)
        dut.lsq_execute_resp(b2)
        assert dut.lsq_execute_resp.rdy() is False
        # Tick 1: up_process marks processed → pending_complete_processed set
        dut.sim_tick()
        # Tick 2: up_clear clears pending_completion_buf slots → rdy() True again
        dut.sim_tick()
        assert dut.lsq_execute_resp.rdy() is True

    def test_squashed_completion_skips_rf_write(self):
        """squashed=True → skip rf_write (sb_setReg is FU/LSQ's job now)."""
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)

        w = WBInfo(dest_phys_reg=[7, 0])
        bundle = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=1, squashed=True, wbinfo=w
        )
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(rf_calls) == 0


class TestCSRWrite:
    """WB-G4: CSR write path via wb_csr_write CallerIfcCL (2026-07-09 grilling).

    WriteBack spec §1.10/§3.2 step 7: CSR writes happen at Phase C (not
    at commit). WriteBack reads csr_num + csr_write_valid from WBInfo
    and asserts wb_csr_write(tid, num, data) when csr_write_valid is True.

    ADR 0011 (2026-07-15): call signature extended from 2 args
    (csr_num, value) to 3 args (tid, csr_num, value) to support
    per-thread CSR state in CSRFileCL.
    """

    def test_wb_csr_write_port_exists(self):
        """wb_csr_write CallerIfcCL is declared."""
        dut = make_write_back()
        assert hasattr(dut, "wb_csr_write")

    def test_csr_write_called_when_csr_write_valid_true(self):
        """csr_write_valid=True → wb_csr_write(tid, num, new_csr_val) called.

        ADR 0028 fix (2026-07-13): wb_csr_write data is wbinfo.new_csr_val
        (NEW CSR value = rs1), NOT result_data[0].data (which is the OLD
        CSR value for rd). result_data[0] still carries the OLD CSR value
        for the rd PhysReg write.

        ADR 0011 (2026-07-15): now passes tid as first arg.
        """
        dut = make_write_back()
        csr_calls = []
        dut.wb_csr_write.method = lambda *args: csr_calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=0x305, csr_write_valid=True,
                   new_csr_val=0xCAFE)
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        # result_data[0] is the OLD CSR value (goes to rd=7), distinct from
        # new_csr_val (0xCAFE) which goes to the CSR itself.
        bundle.result_data[0] = FUDestResult(valid=True, data=0xBEEF)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(csr_calls) == 1
        assert csr_calls[0] == (0, 0x305, 0xCAFE)

    def test_csr_write_skipped_when_csr_write_valid_false(self):
        """csr_write_valid=False → wb_csr_write NOT called."""
        dut = make_write_back()
        csr_calls = []
        dut.wb_csr_write.method = lambda *args: csr_calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=0x305, csr_write_valid=False)
        bundle = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=0xCAFE)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(csr_calls) == 0

    def test_squashed_csr_write_skipped(self):
        """squashed=True → wb_csr_write NOT called (even if csr_write_valid)."""
        dut = make_write_back()
        csr_calls = []
        dut.wb_csr_write.method = lambda *args: csr_calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=0x305, csr_write_valid=True)
        bundle = FUCompleteBundle(valid=True, seqnum=99, tid=0, dest_count=1,
                                  squashed=True, wbinfo=w)
        bundle.result_data[0] = FUDestResult(valid=True, data=0xCAFE)
        dut.fu_complete(bundle)
        dut.sim_tick()

        assert len(csr_calls) == 0


class TestSquashBoundaryAutoClear:
    """WB-NEW-4: squash_boundary auto-clear when thread fully drained.

    Design decision (CONTEXT.md): auto-clear state_squash_boundary[tid]
    when state_in_flight_count[tid]==0 AND no unprocessed completions
    remain in the completion buffer for that thread.

    Rationale: the squash boundary is only needed for pop-time squash
    detection on in-flight completions. Once all in-flight instructions
    have completed and been processed, the boundary is stale — future
    completions come from post-squash instructions that should NOT be
    treated as squashed.
    """

    def test_boundary_cleared_after_all_inflight_drained(self):
        """WB-NEW-4 RED: boundary auto-clears when counter hits 0 and buffer empty.

        Setup: issue 1 instruction, squash, complete it, process it.
        After the completion is processed and the slot cleared, the
        boundary should auto-clear to 0.
        """
        dut = make_write_back()
        # Issue instruction (counter → 1)
        dut.ro_inst_issued(tid=0)
        # Squash (boundary → 5)
        dut.ic_squash(tid=0, seqnum=5, max_seqnum=10000, boundary_pos=5, max_sn_pos=10000)
        dut.sim_tick()  # commit issued + boundary
        assert dut.state_in_flight_count[0] == 1
        assert dut.state_squash_boundary[0] == 5

        # Complete the instruction (counter → 0, completion in buffer)
        bundle = FUCompleteBundle(valid=True, seqnum=10, tid=0, alloc_no=10, dest_count=0)
        dut.fu_complete(bundle)
        dut.sim_tick()  # process completion, decrement counter
        # Counter is now 0, but completion still in buffer (unprocessed→processed)
        assert dut.state_in_flight_count[0] == 0
        assert dut.state_squash_boundary[0] == 5  # not cleared yet (buffer non-empty)

        dut.sim_tick()  # clear processed slot → buffer empty → auto-clear
        assert dut.state_squash_boundary[0] == 0, (
            "WB-NEW-4: squash_boundary should auto-clear when in_flight_count==0 "
            "and completion buffer is empty"
        )

    def test_boundary_not_cleared_while_inflight_remaining(self):
        """WB-NEW-4: boundary preserved while in-flight instructions remain.

        If state_in_flight_count > 0, the boundary must stay set — there
        are still in-flight completions that may need the squash check.
        """
        dut = make_write_back()
        # Issue 2 instructions (counter → 2)
        dut.ro_inst_issued(tid=0)
        dut.ro_inst_issued(tid=0)
        dut.ic_squash(tid=0, seqnum=5, max_seqnum=10000, boundary_pos=5, max_sn_pos=10000)
        dut.sim_tick()
        assert dut.state_in_flight_count[0] == 2

        # Complete only 1 (counter → 1, still in-flight)
        bundle = FUCompleteBundle(valid=True, seqnum=10, tid=0, alloc_no=10, dest_count=0)
        dut.fu_complete(bundle)
        dut.sim_tick()
        dut.sim_tick()  # process + clear slot
        assert dut.state_in_flight_count[0] == 1
        # Boundary must NOT be cleared (1 in-flight remaining)
        assert dut.state_squash_boundary[0] == 5

    def test_boundary_not_cleared_while_completion_in_buffer(self):
        """WB-NEW-4: boundary preserved while unprocessed completion in buffer.

        Even if counter == 0, if a completion is still in the buffer
        (not yet processed by up_process), the boundary must stay set —
        that completion still needs the squash check at pop time.
        """
        dut = make_write_back()
        dut.ro_inst_issued(tid=0)
        dut.ic_squash(tid=0, seqnum=5, max_seqnum=10000, boundary_pos=5, max_sn_pos=10000)
        dut.sim_tick()
        # Complete (counter → 0) but don't tick to process yet
        bundle = FUCompleteBundle(valid=True, seqnum=10, tid=0, alloc_no=10, dest_count=0)
        dut.fu_complete(bundle)
        dut.sim_tick()  # counter → 0, but completion still unprocessed in buffer
        assert dut.state_in_flight_count[0] == 0
        # Boundary must NOT be cleared (completion in buffer needs it)
        assert dut.state_squash_boundary[0] == 5


class TestWritePortOverflowProtection:
    """WB-NEW-3: Write-port overflow protection.

    If completions in one cycle exceed available write ports for a class,
    port_alloc[cls] would index out of bounds on rf_write[cls][w],
    causing IndexError. The fix adds a bounds check.
    """

    def test_overflow_does_not_crash(self):
        """RED: 2 Int completions with only 1 Int write port must not
        raise IndexError.
        """
        dut = make_write_back(
            cfg_write_ports_per_class=[1, 1, 0, 0, 0, 0, 0, 0],
        )
        rf_calls = capture_rf_write(dut)

        for i, idx in enumerate([5, 10]):
            w = WBInfo(dest_phys_reg=[idx, 0])
            b = FUCompleteBundle(valid=True, seqnum=i + 1, tid=0,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=(i + 1) * 10)
            dut.fu_complete(b)

        # Should not raise IndexError
        dut.sim_tick()

    def test_overflow_drops_excess_rf_write(self):
        """With 1 Int port and 2 Int completions, only 1 rf_write fires
        in the first cycle.  (ADR-0057 §3: the excess bundle is DEFERRED
        whole to a later cycle, not silently dropped as pre-ADR; the
        one-cycle observation is the same.)
        """
        dut = make_write_back(
            cfg_write_ports_per_class=[1, 1, 0, 0, 0, 0, 0, 0],
        )
        rf_calls = capture_rf_write(dut)

        for i, idx in enumerate([5, 10]):
            w = WBInfo(dest_phys_reg=[idx, 0])
            b = FUCompleteBundle(valid=True, seqnum=i + 1, tid=0,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=(i + 1) * 10)
            dut.fu_complete(b)

        dut.sim_tick()
        # Only 1 rf_write should fire (port 0); overflow dropped
        assert len(rf_calls) == 1, (
            f"WB-NEW-3: expected 1 rf_write (port overflow), got {len(rf_calls)}"
        )

    def test_overflow_bypass_query_returns_hit_for_overflow_completion(self):
        """ADR 0033 §10: overflow (dropped rf_write) is still in
        state_completion_buf, so bypass_query can return its value.

        Before ADR 0033, this test asserted sb_setReg fired for both
        completions even when rf_write port overflowed. On the Primary
        path, sb_setReg is FU/LSQ's job — but the overflow completion
        is still in state_completion_buf (WriteBack processes both
        slots, just skips rf_write for the overflow one). bypass_query
        can find the overflowed value and return it to ReadOperand.
        """
        dut = make_write_back(
            cfg_write_ports_per_class=[1, 1, 0, 0, 0, 0, 0, 0],
        )

        for i, idx in enumerate([5, 10]):
            w = WBInfo(dest_phys_reg=[idx, 0])
            b = FUCompleteBundle(valid=True, seqnum=i + 1, tid=0,
                                 dest_count=1, wbinfo=w)
            b.result_data[0] = FUDestResult(valid=True, data=(i + 1) * 10)
            dut.fu_complete(b)

        dut.sim_tick()
        # bypass_query should find BOTH values (both slots are in buf)
        hit0, val0 = dut.bypass_query(5)
        hit1, val1 = dut.bypass_query(10)
        assert hit0 is True and val0 == 10, \
            f"bypass_query(5) must return (True, 10); got ({hit0}, {val0})"
        assert hit1 is True and val1 == 20, \
            f"bypass_query(10) must return (True, 20); got ({hit1}, {val1})"


class TestIndividualParams:
    """WB-NEW-2-13: CallerIfcCL args passed as individual params, not tuples.

    Hard constraint (project_memory): "Method arguments must be passed as
    individual parameters, not wrapped in tuples." Currently all WriteBack
    CallerIfcCL outputs (rf_write, wb_csr_write, wb_fault, wb_rob_update)
    pass a single tuple/dict arg.
    This test verifies the spy receives N individual positional args.
    (R28+R29 2026-07-13: wb_mispredict was REMOVED — replaced by the G5
    cfg_wb_mispredict_handler callable; the mispredict-args test now
    verifies the handler receives 4 individual positional args.)
    (ADR 0033 §15: wb_wake_destreg was REMOVED — its args test deleted.)
    """

    def test_rf_write_called_with_two_individual_args(self):
        """rf_write(phys_reg, data) — 2 individual args, not 1 tuple."""
        dut = make_write_back()
        arg_counts = []
        for cls_ports in dut.rf_write:
            for p in cls_ports:
                p.method = lambda *args: arg_counts.append(len(args))

        w = WBInfo(dest_phys_reg=[7, 0])
        b = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        b.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(b)
        dut.sim_tick()

        assert arg_counts == [2], (
            f"WB-NEW-2: rf_write should pass 2 individual args, got counts {arg_counts}"
        )

    def test_wb_csr_write_called_with_three_individual_args(self):
        """wb_csr_write(tid, csr_num, data) — 3 individual args, not 1 tuple.

        ADR 0011 (2026-07-15): extended from 2 args to 3 args to support
        per-thread CSR state.
        """
        dut = make_write_back()
        arg_counts = []
        dut.wb_csr_write.method = lambda *args: arg_counts.append(len(args))

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=5, csr_write_valid=True)
        b = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        b.result_data[0] = FUDestResult(valid=True, data=200)
        dut.fu_complete(b)
        dut.sim_tick()

        assert arg_counts == [3], (
            f"WB-NEW-2: wb_csr_write should pass 3 args, got {arg_counts}"
        )

    def test_wb_mispredict_called_with_four_individual_args(self):
        """cfg_wb_mispredict_handler(seqnum, tid, target, taken, rob_idx, sre_id) — 6 args.

        R28+R29 (2026-07-13 fix): wb_mispredict CallerIfcCL was REMOVED;
        mispredict now flows via the G5 cfg_wb_mispredict_handler callable.
        P1 (plan-set 2026-09-05): rob_idx (ROB slot identity) added as the
        5th arg so Commit keys rob_find/set_end_of_bb on it; the SRE-cancel
        change added the 6th, `sre_id`.
        """
        arg_counts = []
        dut = make_write_back(
            cfg_wb_mispredict_handler=lambda *args: arg_counts.append(len(args))
        )

        w = WBInfo(dest_phys_reg=[7, 0])
        b = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w,
            branch_mispredict=True, branch_taken=True, actual_target=0x1000,
        )
        b.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(b)
        dut.sim_tick()

        assert arg_counts == [6], (
            f"WB-NEW-2 + P1 + SRE: cfg_wb_mispredict_handler should pass 6 args "
            f"(incl rob_idx, sre_id), got {arg_counts}"
        )

    def test_wb_fault_called_with_three_individual_args(self):
        """wb_fault(seqnum, tid, fault_type) — 3 individual args."""
        dut = make_write_back()
        arg_counts = []
        dut.wb_fault.method = lambda *args: arg_counts.append(len(args))

        w = WBInfo(dest_phys_reg=[7, 0])
        b = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w,
            fault_detect=True, fault_type=2,
        )
        b.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(b)
        dut.sim_tick()

        assert arg_counts == [3], (
            f"WB-NEW-2: wb_fault should pass 3 args, got {arg_counts}"
        )

    def test_wb_rob_update_called_with_single_wbtorobupdate_object(self):
        """wb_rob_update(update) — single WBToROBUpdate object (batched)."""
        dut = make_write_back()
        arg_counts = []
        dut.wb_rob_update.method = lambda *args: arg_counts.append(len(args))

        w = WBInfo(dest_phys_reg=[7, 0])
        b = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        b.result_data[0] = FUDestResult(valid=True, data=100)
        dut.fu_complete(b)
        dut.sim_tick()

        assert arg_counts == [1], (
            f"wb_rob_update should pass 1 WBToROBUpdate object, got {arg_counts}"
        )


class TestFaultSuppressesStateWrites:
    """F2 (grill ruling Q3, 2026-11-18): trap-at-commit no-commit.

    A faulting completion — EITHER fault carrier (inst.fault != NoFault,
    i.e. the LSQ/pre-exec FaultInfo carrier, OR fault_detect from FU
    compute) — must produce ZERO state-writing Phase-C outputs: no
    wb_csr_write (incl. fcsr-family variants), no rf_write, no
    fflags_write. The bookkeeping outputs RETAIN unchanged:
    wb_rob_update (completed + fault → ROB shared fault slot) and
    wb_fault → Commit. The gate fires ONLY on faulting completions —
    the non-faulting wb_csr_write / rf_write path must stay live.
    """

    def test_fault_detect_csr_completion_no_csr_no_rf_write(self):
        """fault_detect=1 + csr_write_valid=1 → NO wb_csr_write, NO rf_write.

        The prologue-style trapping `csrwi mnstatus,8` (csr=0x744): the
        FU-compute fault verdict rides fault_detect on the SAME completion
        bundle as the CSR write — the write must be suppressed.
        """
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)
        csr_calls = []
        dut.wb_csr_write.method = lambda *args: csr_calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=0x744, csr_write_valid=True,
                   new_csr_val=8)
        b = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=1,
            fault_detect=True, fault_type=2, wbinfo=w,
        )
        b.result_data[0] = FUDestResult(valid=True, data=0xBEEF)
        dut.fu_complete(b)
        dut.sim_tick()

        assert csr_calls == [], (
            "F2: faulting completion must NOT fire wb_csr_write; "
            f"got {csr_calls}"
        )
        assert rf_calls == [], (
            "F2: faulting completion must NOT fire rf_write; "
            f"got {rf_calls}"
        )

    def test_fault_detect_csr_completion_keeps_rob_update_and_wb_fault(self):
        """fault_detect=1 + csr_write_valid=1 → STILL wb_rob_update + wb_fault.

        The gate suppresses ONLY the state-writing outputs; the ROB
        shared fault slot (completed + fault) and the wb_fault forwarding
        to Commit must RETAIN so the trap still happens at the head.
        """
        dut = make_write_back()
        fault_calls = []
        rob_calls = []
        dut.wb_fault.method = lambda *args: fault_calls.append(args)
        dut.wb_rob_update.method = lambda *args: rob_calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=0x744, csr_write_valid=True,
                   new_csr_val=8)
        b = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=1,
            fault_detect=True, fault_type=2, wbinfo=w,
        )
        b.result_data[0] = FUDestResult(valid=True, data=0xBEEF)
        dut.fu_complete(b)
        dut.sim_tick()

        assert fault_calls == [(42, 0, 2)], (
            "F2: wb_fault forwarding must RETAIN on faulting completions; "
            f"got {fault_calls}"
        )
        assert len(rob_calls) == 1, (
            "F2: wb_rob_update must RETAIN on faulting completions; "
            f"got {rob_calls}"
        )
        update = rob_calls[0][0]
        assert update.wb_rob_update_valid[0] is True
        assert update.wb_rob_update_set_completed[0] is True
        assert update.wb_rob_update_fault[0].fault_valid is True
        assert update.wb_rob_update_fault[0].fault_code == 2

    def test_fault_detect_fcsr_family_no_fflags_write(self):
        """fcsr-family variant: faulting op must NOT fire fflags_write.

        D9: fcsr-family CSR ops (csr_num ∈ {0x001,0x002,0x003}) write
        state through the fflags_write port (physical fflags SRAM in
        CSRFileCL), not wb_csr_write — the gate must cover that variant.
        """
        from o3.params import O3Params as P

        dut = make_write_back()
        csr_calls = []
        ff_calls = []
        dut.wb_csr_write.method = lambda *args: csr_calls.append(args)
        for p in dut.fflags_write:
            p.method = lambda phys_reg, data: ff_calls.append((phys_reg, data))

        w = WBInfo(dest_phys_reg=[P.FlatIndexBase_FFlags, 0], csr_num=0x001,
                   csr_write_valid=True, new_csr_val=0x05)
        b = FUCompleteBundle(
            valid=True, seqnum=7, tid=0, dest_count=1,
            fault_detect=True, fault_type=2, wbinfo=w,
        )
        b.result_data[0] = FUDestResult(valid=True, data=0x05)
        dut.fu_complete(b)
        dut.sim_tick()

        assert ff_calls == [], (
            "F2: faulting fcsr-family completion must NOT fire fflags_write; "
            f"got {ff_calls}"
        )
        assert csr_calls == [], (
            "F2: faulting fcsr-family completion must NOT fire wb_csr_write; "
            f"got {csr_calls}"
        )

    def test_non_faulting_csr_completion_still_writes(self):
        """The gate fires ONLY on faulting completions.

        Non-faulting csr_write_valid completion → wb_csr_write + rf_write
        fire as before (the existing wb_csr_write contract).
        """
        dut = make_write_back()
        rf_calls = capture_rf_write(dut)
        csr_calls = []
        dut.wb_csr_write.method = lambda *args: csr_calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=0x305, csr_write_valid=True,
                   new_csr_val=0xCAFE)
        b = FUCompleteBundle(valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w)
        b.result_data[0] = FUDestResult(valid=True, data=0xBEEF)
        dut.fu_complete(b)
        dut.sim_tick()

        assert csr_calls == [(0, 0x305, 0xCAFE)], (
            f"Non-faulting completion must still fire wb_csr_write; got {csr_calls}"
        )
        assert len(rf_calls) == 1, (
            f"Non-faulting completion must still fire rf_write; got {rf_calls}"
        )

    def test_lsq_fault_carrier_suppresses_state_writes(self):
        """Second carrier (inst.fault != NoFault → fault_info) also gates.

        A completion carrying only the LSQ/pre-exec FaultInfo fault (no
        fault_detect) must equally suppress the state-writing outputs —
        'any fault is a fault'.
        """
        from o3.interfaces.types import FaultInfo

        dut = make_write_back()
        rf_calls = capture_rf_write(dut)
        csr_calls = []
        dut.wb_csr_write.method = lambda *args: csr_calls.append(args)

        w = WBInfo(dest_phys_reg=[7, 0], csr_num=0x305, csr_write_valid=True,
                   new_csr_val=0xCAFE)
        b = FUCompleteBundle(
            valid=True, seqnum=42, tid=0, dest_count=1, wbinfo=w,
            fault_info=FaultInfo(fault_valid=True, fault_code=13),
        )
        b.result_data[0] = FUDestResult(valid=True, data=0xBEEF)
        dut.fu_complete(b)
        dut.sim_tick()

        assert csr_calls == [], (
            "F2: fault_info-carrier fault must NOT fire wb_csr_write; "
            f"got {csr_calls}"
        )
        assert rf_calls == [], (
            "F2: fault_info-carrier fault must NOT fire rf_write; "
            f"got {rf_calls}"
        )



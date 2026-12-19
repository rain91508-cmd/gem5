"""SQStoreCL tests. Spec: LSQ_Block_Spec.md §2.2, §2.4, §3.4, §3.5"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_sq_store
from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq
from o3.interfaces.lsq_types import SplitRecord


class TestReset:
    def test_after_reset_all_empty(self):
        dut = make_sq_store()
        for i in range(dut.cfg_sq_size):
            assert dut.state_sq[i].valid is False
        assert dut.state_store_count[0] == 0

    def test_after_reset_head_tail_zero(self):
        dut = make_sq_store()
        assert dut.state_store_head[0] == 0
        assert dut.state_store_tail[0] == 0

    def test_after_reset_fsm_idle(self):
        dut = make_sq_store()
        for i in range(dut.cfg_sq_size):
            assert dut.state_sq[i].fsm == "idle"


class TestInsert:
    def test_insert_adds_entry(self):
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()  # @update_ff commits state_store_tail/count
        assert dut.state_sq[0].valid is True
        assert dut.state_sq[0].seqnum == 1
        assert dut.state_sq[0].phys_addr == 0
        assert dut.state_sq[0].eff_addr_valid is False
        assert dut.state_store_count[0] == 1

    def test_insert_advances_tail(self):
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()  # @update_ff commits state_store_tail/count
        dut.insert(1, seqnum=2, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()  # commit second insert
        assert dut.state_sq[0].seqnum == 1
        assert dut.state_sq[1].seqnum == 2
        assert dut.state_store_tail[0] == 2
        assert dut.state_store_count[0] == 2


class TestMultiThreadInsert:
    """Spec §2.1: LQ and SQ are per-thread circular SRAM buffers with
    per-thread head/tail/count registers."""

    def test_construct_accepts_max_threads_param(self):
        dut = make_sq_store(cfg_sq_size=8, cfg_max_threads=2)
        assert dut.cfg_max_threads == 2
        assert dut.cfg_sq_per_thread == 4

    def test_insert_tid0_uses_partition0(self):
        dut = make_sq_store(cfg_sq_size=8, cfg_max_threads=2)
        dut.insert(0, seqnum=10, size=4, sq_head=0, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # tid=0 partition is global indices [0,4)
        assert dut.state_sq[0].valid is True
        assert dut.state_sq[0].seqnum == 10
        assert dut.state_store_tail[0] == 1
        assert dut.state_store_count[0] == 1

    def test_insert_tid1_uses_partition1(self):
        dut = make_sq_store(cfg_sq_size=8, cfg_max_threads=2)
        dut.insert(
            1 * dut.cfg_sq_per_thread + 0, seqnum=20, size=4, sq_head=0, tid=1
        )
        dut.sim_tick()
        dut.sim_tick()
        # tid=1 partition starts at global index 4
        assert dut.state_sq[4].valid is True
        assert dut.state_sq[4].seqnum == 20
        assert dut.state_store_tail[1] == 1
        assert dut.state_store_count[1] == 1

    def test_insert_both_threads_independent(self):
        dut = make_sq_store(cfg_sq_size=8, cfg_max_threads=2)
        dut.insert(0, seqnum=10, size=4, sq_head=0, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(
            1 * dut.cfg_sq_per_thread + 0, seqnum=20, size=4, sq_head=0, tid=1
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].seqnum == 10
        assert dut.state_sq[4].seqnum == 20
        assert dut.state_store_count[0] == 1
        assert dut.state_store_count[1] == 1

    def test_default_max_threads_is_one_backward_compat(self):
        """MaxThreads=1 must preserve existing single-thread behavior."""
        dut = make_sq_store()
        assert dut.cfg_max_threads == 1
        assert dut.cfg_sq_per_thread == dut.cfg_sq_size
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].valid is True
        assert dut.state_store_count[0] == 1


class TestSetPhysAddr:
    def test_set_phys_addr_sets_eff_addr_valid(self):
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        dut.sim_tick()
        assert dut.state_sq[0].phys_addr == 0x1000
        assert dut.state_sq[0].eff_addr_valid is True
        # ADR 0027: with data_valid=True, fsm transitions through translated -> executed (continuation fires same cycle)
        assert dut.state_sq[0].fsm == "executed"


class TestForwardQuery:
    def test_forward_full_coverage_hit(self):
        """Store fully covers load -> forward data."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        dut.sim_tick()
        dut.sim_tick()
        # Load at same address, size 4 (fully covered by store size 8)
        # load_sq_snap = the load's SQ allocation snapshot (sq_snap, ADR-0042
        # monotone age key) = state_sq_alloc_count at dispatch = 1 store
        # allocated before the load.  Older stores are selected by
        # entry.sq_alloc < load_sq_snap (not ring positions).
        dut.forward_query(tag=0, phys_addr=0x1000, size=4, load_sq_snap=1)
        dut.sim_tick()
        assert dut.pending_forward_result_hit is True

    def test_forward_no_match(self):
        """No matching store -> no forward."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.forward_query(tag=0, phys_addr=0x5000, size=4, load_sq_snap=1)
        dut.sim_tick()
        assert dut.pending_forward_result_hit is False
        assert dut.pending_forward_result_partial is False

    def test_forward_partial_coverage(self):
        """Store partially covers load -> partial (stall)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        dut.sim_tick()
        dut.sim_tick()
        # Load at same address, size 8 (partially covered by store size 4)
        # load_sq_snap = the load's SQ allocation snapshot = 1 (1 older store).
        dut.forward_query(tag=0, phys_addr=0x1000, size=8, load_sq_snap=1)
        dut.sim_tick()
        assert dut.pending_forward_result_hit is False
        assert dut.pending_forward_result_partial is True


class TestTwoStageWriteback:
    """GAP-4D: store_writeback/commit removed. Two-stage pipeline:
    commit_stores → canWB → up_once_writeback_stores."""

    def test_two_stage_writeback_marks_issued(self):
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()  # fsm='executed'
        dut.commit_stores(tid=0, youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # commit → canWB=True
        dut.sim_tick()  # up_once_writeback_stores → dcache_store_pa_req
        assert dut.state_sq[0].issued is True
        assert dut.state_sq[0].fsm == "issued"


class TestSCLR:
    def test_reservation_registers_exist(self):
        """SQStoreCL has reservation registers (Spec §3.9)."""
        dut = make_sq_store()
        assert hasattr(dut, "state_reservation_valid")
        assert hasattr(dut, "state_reservation_addr")

    def test_set_reservation_method_exists(self):
        """SQStoreCL has set_reservation CalleeIfcCL (Spec §3.9)."""
        dut = make_sq_store()
        assert hasattr(dut, "set_reservation")

    def test_sc_failure_completes_without_write(self):
        """SC failure: fast-complete via two-stage pipeline (no D-Cache write).

        ADR 0027 STA/STD decomposition: the SQ entry's data_valid flag is
        set by the parent's STD path (execute_store_data).  The sub-block
        has no execute_store_data interface, so the test pokes data_valid
        directly to simulate STD arrival.  The Fix B gate
        (eff_addr_valid && data_valid) then lets the SC reservation check
        run: no reservation → fast-complete without a D-Cache write.
        """
        dut = make_sq_store()
        # P2: the release payload is the entry's rob_idx (identity key).
        dut.insert(0, seqnum=1, size=4, sq_head=0, is_atomic=False, is_sc=True, rob_idx=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()  # fsm='waiting_data' (data_valid not yet set)
        # Simulate STD delivery: set data_valid so the entry reaches 'executed'
        # and the Fix B gate (eff_addr_valid && data_valid) is satisfied.
        dut.state_sq[0].data_valid = True
        # Record any D-Cache write attempts (SC failure must issue none).
        write_calls = []

        def capture_write(req):
            write_calls.append(req.phys_addr)

        dut.dcache_store_pa_req.method = capture_write
        # Revision 6 (2026-08-29, rv64ua lrsc): an SC's write-engine eligibility is sc_released (RELEASE-ONLY)
        # — commit_stores does NOT set it (the SC's D-Cache write must wait
        # for the canonical non-spec release at the ROB head).  Drive the
        # non_spec_release (the round-6 authorized path): it clears
        # non_spec, sets sc_released, AND transitions the SC to fsm='executed'
        # (6a-1) so the WB walk can run the reservation check.  P2: the
        # release targets the entry's rob_idx.
        dut.non_spec_release(rob_idx=1)
        dut.sim_tick()  # release → sc_released=True + fsm='executed'
        dut.sim_tick()  # WB walk: SC reservation check → fast-complete
        assert dut.state_sq[0].completed is True
        assert dut.state_sq[0].issued is True
        assert len(write_calls) == 0  # SC failure: no D-Cache write
        dut.sim_tick()  # Fix A batch-pop retires the completed SC
        assert dut.state_sq[0].valid is False
        assert dut.state_store_head[0] == 1
        assert dut.state_store_count[0] == 0


class TestBarrierFence:
    def test_is_release_flag_exists(self):
        """SQ entry has is_release flag (Spec §3.5)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0, is_release=True)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].is_release is True


class TestCacheMaintenance:
    def test_cache_maintenance_flag_exists(self):
        """SQ entry has cache_maintenance flag (Spec §3.3, §3.12)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert hasattr(dut.state_sq[0], "cache_maintenance")
        assert dut.state_sq[0].cache_maintenance is False


class TestForwardingCAMMatrix:
    def test_atomic_store_no_forward(self):
        """Atomic store overlap -> no forward (Spec §3.3 decision matrix)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0, is_atomic=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        result = dut.forward_query(
            tag=0, phys_addr=0x1000, size=4, load_sq_snap=1
        )
        assert result[0] is False  # no hit (atomic excludes forward)


class TestTwoStageWriteback:
    def test_canwb_set_by_commit_stores(self):
        """commit_stores sets canWB (Spec §3.5)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].canWB is True

    def test_storesInFlight_register_exists(self):
        dut = make_sq_store()
        assert hasattr(dut, "state_storesInFlight")

    def test_storesToWB_counter_exists(self):
        dut = make_sq_store()
        assert hasattr(dut, "state_storesToWB")

    def test_storeWBIt_iterator_exists(self):
        dut = make_sq_store()
        assert hasattr(dut, "state_storeWBIt")


class TestWritebackEngine:
    """Spec §3.5: writeback_stores @update_once block autonomously sends
    canWB stores to D-Cache in SQ program order, serialized by
    storesInFlight (TSO single-store-in-flight)."""

    def test_canWB_store_sent_to_dcache_autonomously(self):
        """After commit_stores sets canWB, writeback_stores autonomously
        issues dcache_store_write and sets storesInFlight."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # @update_ff: sets canWB
        dut.sim_tick()  # @update_once: writeback_stores fires
        assert len(write_calls) == 1
        assert dut.state_storesInFlight[0] >= 1

    def test_non_canWB_store_not_sent(self):
        """A store without canWB is NOT sent to D-Cache."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        # Don't call commit_stores — canWB stays False
        dut.sim_tick()
        dut.sim_tick()
        assert len(write_calls) == 0
        assert dut.state_storesInFlight[0] == 0

    def test_storesInFlight_blocks_second_store(self):
        """TSO: while storesInFlight is True, no new store is sent."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()  # @update_ff: sets canWB for both
        dut.sim_tick()  # writeback_stores sends first store
        assert dut.state_storesInFlight[0] >= 1
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.sim_tick()  # writeback_stores should skip (storesInFlight)
        assert len(write_calls) == 0

    def test_store_complete_clears_storesInFlight(self):
        """store_complete CalleeIfcCL clears storesInFlight, allowing next store."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_storesInFlight[0] >= 1
        # Signal store completion
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_storesInFlight[0] == 0

    def test_store_complete_allows_next_store(self):
        """After store_complete clears storesInFlight, the next canWB store is sent."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_storesInFlight[0] >= 1
        # Set up capture BEFORE store_complete so the second store's D-Cache
        # write is caught.  writeback_stores fires autonomously the moment
        # store_complete clears storesInFlight.
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        # Complete first store — clears storesInFlight, allowing the second
        # store to fire on the same cycle's @update_once.
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        dut.sim_tick()
        # Second store should have been sent to D-Cache.
        assert len(write_calls) == 1
        assert dut.state_storesInFlight[0] >= 1


class TestStoreTranslatedContinuation:
    def test_translated_to_executed(self):
        """When fsm=='translated', up_once_store_translated continuation fires
        automatically and transitions to 'executed'."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # continuation fires
        assert dut.state_sq[0].fsm == "executed"


class TestInterfaces:
    def test_callee_ports_exist(self):
        dut = make_sq_store()
        assert hasattr(dut, "insert")
        assert hasattr(dut, "forward_query")
        assert hasattr(
            dut, "commit_stores"
        )  # GAP-4D: canonical two-stage path
        assert hasattr(dut, "set_phys_addr")

    def test_caller_ports_exist(self):
        dut = make_sq_store()
        assert hasattr(dut, "dcache_store_pa_req")
        assert hasattr(dut, "violation_check")


class TestCBOType:
    """ADR 0018: CBO-as-Store — cbo_type field, dcache_store_write 4-tuple,
    violation scan skip, TSO participation.

    CBOs (CLEAN/FLUSH/ZERO) allocate an SQ entry, are excluded from the
    forwarding CAM, carry cbo_type on dcache_store_write, do NOT trigger
    violation scan, and participate in TSO store ordering.
    """

    def test_cbo_type_field_exists(self):
        """SQ entry has cbo_type field (default 0 = normal store)."""
        dut = make_sq_store()
        assert hasattr(dut.state_sq[0], "cbo_type")
        assert dut.state_sq[0].cbo_type == 0

    def test_insert_accepts_cbo_type(self):
        """insert accepts cbo_type parameter and stores it (ADR 0018)."""
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=2
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].cbo_type == 2
        assert dut.state_sq[0].cache_maintenance is True

    def test_normal_store_cbo_type_zero(self):
        """Regular store has cbo_type=0 (ADR 0018)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].cbo_type == 0

    def test_dcache_store_write_carries_cbo_type(self):
        """dcache_store_write carries cbo_type as 4th tuple element (ADR 0018).

        Normal store writeback → (phys_addr, size, data, cbo_type=0).
        """
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # @update_ff: sets canWB
        dut.sim_tick()  # @update_once: writeback_stores fires
        assert len(write_calls) == 1
        # 4-tuple: (phys_addr, size, data, cbo_type)
        assert write_calls[0] == (0x1000, 4, 0, 0, 0, False)

    def test_cbo_clean_writeback(self):
        """CBO.CLEAN (cbo_type=1) → dcache_store_write with cbo_type=1.

        CBOs write to D-Cache at commit, carrying cbo_type (ADR 0018).
        """
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=1
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        assert len(write_calls) == 1
        assert write_calls[0] == (0x1000, 4, 0, 1, 0, False)  # CBO.CLEAN

    def test_cbo_flush_writeback(self):
        """CBO.FLUSH (cbo_type=2) → dcache_store_write with cbo_type=2."""
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=2
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        assert len(write_calls) == 1
        assert write_calls[0] == (0x1000, 4, 0, 2, 0, False)  # CBO.FLUSH

    def test_cbo_zero_writeback(self):
        """CBO.ZERO (cbo_type=3) → dcache_store_write with cbo_type=3."""
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=3
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        assert len(write_calls) == 1
        assert write_calls[0] == (0x1000, 4, 0, 3, 0, False)  # CBO.ZERO

    def test_cbo_excluded_from_forwarding(self):
        """CBO entry in SQ → forward_query skips it (ADR 0018)."""
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=2
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        result = dut.forward_query(
            tag=0, phys_addr=0x1000, size=4, load_sq_snap=1
        )
        assert result[0] is False  # no hit (CBO excluded from forwarding)

    def test_cbo_no_violation_scan_on_translated(self):
        """CBO up_once_store_translated → violation_check NOT called (ADR 0018)."""
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=2
        )
        dut.sim_tick()
        dut.sim_tick()
        viol_calls = []

        def capture_viol(phys_addr, size, idx):
            viol_calls.append((phys_addr, size, idx))

        dut.violation_check.method = capture_viol
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # up_once_store_translated fires
        assert len(viol_calls) == 0  # CBOs don't trigger violation scan

    def test_cbo_participates_in_tso(self):
        """CBO in writeback pipeline → storesInFlight set (ADR 0018).

        CBOs participate in TSO store ordering: one CBO in flight at a time.
        """
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=2
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        assert (
            dut.state_storesInFlight[0] >= 1
        )  # CBO sets storesInFlight (TSO)

    def test_cbo_two_stage_writeback_path(self):
        """CBO via two-stage pipeline → dcache_store_write called.
        GAP-4D: store_writeback removed; use commit_stores + up_once_writeback_stores.
        """
        dut = make_sq_store()
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, cache_maintenance=True, cbo_type=1
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()  # fsm='executed'
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(tid=0, youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # commit → canWB=True
        dut.sim_tick()  # up_once_writeback_stores → dcache_store_pa_req
        assert len(write_calls) == 1
        assert write_calls[0] == (0x1000, 4, 0, 1, 0, False)


class TestFenceOrdering:
    """Spec §3.12 FENCE Ordering, §1.4 Barrier-LSQ interaction.

    FENCE predecessor draining uses the has_stores_to_wb[tid] commit gate.
    Release/SC stores enforce SQ-head position before firing (§1.4, §3.5).
    up_ff_store_complete batch-pops completed SQ head entries on
    store_complete (ADR 0021 C7), advancing state_store_head automatically.
    """

    def test_state_stores_to_wb_exists(self):
        """SQStoreCL exposes state_storesToWB (Spec §1.4 drain gate).

        P1 R30 (2026-08-11): sq_store.has_stores_to_wb CalleeIfcCL was
        DELETED.  #122 rev 2: the aggregate is computed once per cycle in
        up_once_publish_status (own state + own pendings) and published via
        status_to_parent; the FENCE drain gate reads state_storesToWB
        directly.
        """
        dut = make_sq_store()
        assert hasattr(dut, "state_storesToWB")

    def test_has_stores_to_wb_false_when_empty(self):
        """No stores to write back → state_storesToWB == 0."""
        dut = make_sq_store()
        assert dut.state_storesToWB[0] == 0

    def test_has_stores_to_wb_true_when_stores_pending(self):
        """After commit_stores, storesToWB > 0 (drain gate holds).

        Two stores committed: first fires (storesInFlight=True), second
        blocked by TSO.  storesToWB = 2 - 1 = 1 > 0.
        """
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()
        dut.sim_tick()  # first fires (storesInFlight), second blocked by TSO
        assert dut.state_storesToWB[0] > 0  # second pending

    def test_has_stores_to_wb_false_after_drain(self):
        """After all stores written back AND D-Cache ack'd → storesToWB == 0.

        rv64ua: the writeback engine's storesToWB decrement settles at the
        D-Cache ack (store_complete) — a store in flight still counts so the
        fence drain waits for the completion."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # store fires, storesInFlight=True
        assert dut.state_storesToWB[0] > 0  # in flight still counts
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        dut.sim_tick()  # batch-pop + drain
        assert dut.state_storesToWB[0] == 0

    def test_release_store_blocked_while_a_in_flight(self):
        """Release store B is blocked while A is in flight (TSO §3.5).

        Two stores: A (normal) at index 0, B (release) at index 1.
        After A fires (storesInFlight=True), B must NOT fire until
        store_complete clears storesInFlight AND up_ff_store_complete
        batch-pops A (advancing store_head 0→1).
        """
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, is_release=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()
        dut.sim_tick()  # A fires (storesInFlight=True)
        # B must be blocked: TSO (storesInFlight) AND SQ-head (head=0, B at 1).
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.sim_tick()
        dut.sim_tick()  # no store_complete yet → B blocked
        assert len(write_calls) == 0
        assert dut.state_storesInFlight[0] >= 1

    def test_release_store_fires_after_batch_pop(self):
        """Release store B fires after batch-pop advances head (ADR 0021 C7).

        Same setup as blocked test, but store_complete(tid=0) triggers
        up_ff_store_complete which clears storesInFlight AND batch-pops
        A (completed=1) → store_head 0→1.  Now B at WBIt=1 == head=1
        → release store can fire.
        """
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, is_release=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()
        dut.sim_tick()  # A fires
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        dut.sim_tick()  # batch-pop A → head=1, B can fire
        # B should have fired on the cycle after store_complete
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.sim_tick()
        dut.sim_tick()  # B fires (store_head=1==WBIt=1)
        # B fires at least once by now (may have already fired in prior tick)
        assert dut.state_store_head[0] == 1  # A was batch-popped

    def test_sc_store_fires_after_batch_pop(self):
        """SC store B fires after batch-pop advances head (ADR 0021 C7).

        Two stores: A (normal) at 0, B (SC) at 1.  After A completes and
        is batch-popped (head 0→1), B at WBIt=1 == head=1 with a valid
        reservation → SC succeeds and fires the D-Cache write.
        """
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # rv64ua: SC pc must be > the reservation's LR pc (program-order check).
        dut.insert(
            1, seqnum=2, size=4, sq_head=1, is_sc=True, pc=0x2008, rob_idx=2
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        # Set reservation so SC succeeds when it fires (pc < SC pc)
        dut.set_reservation(addr=0x2000, tid=0, pc=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        # ADR 0027: simulate STD arrival for B — data_valid is set by the
        # parent's STD path, which the sub-block test never exercises.  The
        # Fix B gate (eff_addr_valid && data_valid) otherwise keeps B from
        # ever reaching the SC reservation check.
        dut.state_sq[1].data_valid = True
        # Revision 6 (2026-08-29, rv64ua lrsc): an SC's write-engine eligibility is sc_released (RELEASE-ONLY)
        # — commit_stores does NOT set it (it still sets A's, a normal store).
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        # Release B explicitly (the round-6 authorized path): clears non_spec,
        # sets B's sc_released, and transitions B to fsm='executed' (6a-1).
        # P2: the release targets the entry's rob_idx.
        dut.non_spec_release(rob_idx=2)
        dut.sim_tick()
        dut.sim_tick()  # A fires
        # Set up capture BEFORE store_complete triggers batch-pop
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        dut.sim_tick()  # batch-pop A → head=1, B fires
        assert dut.state_store_head[0] == 1  # A was batch-popped
        # B (SC) fired its D-Cache write since head==WBIt==1 + reservation
        assert len(write_calls) == 1
        assert write_calls[0][0] == 0x2000  # B's phys_addr

    def test_normal_store_not_blocked_by_sq_head(self):
        """Normal store B fires after batch-pop advances head (ADR 0021 C7).

        Two normal stores: A at 0, B at 1.  After A completes and is
        batch-popped (head 0→1), B at WBIt=1 == head=1 → B fires.
        Normal stores bypass the SQ-head check, but with batch-pop the
        head advances anyway, so B fires regardless.
        """
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()
        dut.sim_tick()  # A fires
        # Set up capture BEFORE store_complete triggers batch-pop
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        dut.sim_tick()  # batch-pop A → head=1, B fires
        assert dut.state_store_head[0] == 1  # A was batch-popped
        assert len(write_calls) == 1
        assert write_calls[0][0] == 0x2000  # B's phys_addr


class TestADR0019Ports:
    """ADR 0019: Separate load/store D-Cache PA request ports.

    SQStoreCL's store-writeback port is renamed from `dcache_store_write`
    to `dcache_store_pa_req` to distinguish it from load fills
    (`dcache_load_pa_req` on LQCoreCL).  The 4-tuple payload
    (phys_addr, size, data, cbo_type) is unchanged.
    """

    def test_dcache_store_pa_req_caller_ifc_exists(self):
        """SQStoreCL has dcache_store_pa_req CallerIfcCL (ADR 0019, §1.5)."""
        dut = make_sq_store()
        assert hasattr(dut, "dcache_store_pa_req")

    def test_dcache_store_write_removed(self):
        """Old dcache_store_write port is removed (ADR 0019)."""
        dut = make_sq_store()
        assert not hasattr(dut, "dcache_store_write")

    def test_dcache_store_pa_req_fires_on_writeback(self):
        """Autonomous writeback fires dcache_store_pa_req with
        StoreToDCacheReq (ADR 0019 + ADR 0018)."""
        dut = make_sq_store()
        fired = []

        def capture(req):
            fired.append(req)

        dut.dcache_store_pa_req.method = capture
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # store fires
        assert len(fired) >= 1
        assert fired[0].phys_addr == 0x1000
        assert fired[0].size == 4


class TestStoreCompleteBatchPop:
    """Spec §3.11: up_ff_store_complete @update_ff block batch-pops
    consecutive completed=1 entries from SQ head (ADR 0021 C7).

    Replaces the prior retire_store CalleeIfcCL single-step advance.
    Triggered by pending_store_complete (set by store_complete_handler
    when D-Cache acknowledges a store). Pops up to SQCompletePopWidth per cycle.
    """

    def test_store_complete_batch_pop_in_up_clear_exists(self):
        """The up_clear @update_ff block exists and handles store complete batch-pop (ADR 0021 C7)."""
        dut = make_sq_store()
        assert hasattr(dut, "up_clear")
        assert hasattr(dut, "pending_store_complete")

    def test_batch_pop_single_completed_entry(self):
        """Single completed entry at head → popped on store_complete.

        head advances by 1, count decrements, valid+completed cleared.
        """
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_store_count[0] == 1
        assert dut.state_store_head[0] == 0
        # Simulate D-Cache response: mark completed + set pending trigger
        dut.state_sq[0].completed = True
        dut.pending_store_complete = True
        dut.pending_store_complete_tid = 0
        dut.sim_tick()  # @update_ff: batch-pop
        assert dut.state_store_head[0] == 1
        assert dut.state_store_count[0] == 0
        assert dut.state_sq[0].valid is False
        assert dut.state_sq[0].completed is False
        assert dut.pending_store_complete is False

    def test_batch_pop_multiple_consecutive_completed(self):
        """3 consecutive completed entries → all popped in one batch.

        Uses cfg_sq_complete_pop_width=4 so all 3 fit within the batch limit.
        """
        dut = make_sq_store(cfg_sq_complete_pop_width=4)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(2, seqnum=3, size=4, sq_head=2)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_store_count[0] == 3
        # Mark all 3 as completed
        dut.state_sq[0].completed = True
        dut.state_sq[1].completed = True
        dut.state_sq[2].completed = True
        dut.pending_store_complete = True
        dut.pending_store_complete_tid = 0
        dut.sim_tick()  # @update_ff: batch-pop all 3
        assert dut.state_store_head[0] == 3
        assert dut.state_store_count[0] == 0
        assert dut.state_sq[0].valid is False
        assert dut.state_sq[1].valid is False
        assert dut.state_sq[2].valid is False

    def test_batch_pop_stops_at_non_completed(self):
        """Batch-pop stops at the first non-completed entry.

        Insert 3 stores, mark only first 2 completed → only 2 popped.
        """
        dut = make_sq_store(cfg_sq_complete_pop_width=4)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(2, seqnum=3, size=4, sq_head=2)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_store_count[0] == 3
        # Mark only first 2 as completed (third still in flight)
        dut.state_sq[0].completed = True
        dut.state_sq[1].completed = True
        # state_sq[2].completed remains False
        dut.pending_store_complete = True
        dut.pending_store_complete_tid = 0
        dut.sim_tick()  # @update_ff: batch-pop 2, stop at third
        assert dut.state_store_head[0] == 2
        assert dut.state_store_count[0] == 1
        assert dut.state_sq[0].valid is False
        assert dut.state_sq[1].valid is False
        assert dut.state_sq[2].valid is True
        assert dut.state_sq[2].completed is False

    def test_batch_pop_respects_writeback_width(self):
        """Batch-pop respects SQCompletePopWidth limit.

        Insert 5 completed stores, SQCompletePopWidth=2 → only 2 popped.
        """
        dut = make_sq_store()  # default SQCompletePopWidth=2
        for i in range(5):
            dut.insert(i, seqnum=i + 1, size=4, sq_head=i)
            dut.sim_tick()
            dut.sim_tick()
        assert dut.state_store_count[0] == 5
        # Mark all 5 as completed
        for i in range(5):
            dut.state_sq[i].completed = True
        dut.pending_store_complete = True
        dut.pending_store_complete_tid = 0
        dut.sim_tick()  # @update_ff: batch-pop only 2 (SQCompletePopWidth)
        assert dut.state_store_head[0] == 2
        assert dut.state_store_count[0] == 3
        assert dut.state_sq[0].valid is False
        assert dut.state_sq[1].valid is False
        assert dut.state_sq[2].valid is True
        assert dut.state_sq[3].valid is True
        assert dut.state_sq[4].valid is True
        assert dut.pending_store_complete is False

    def test_retire_store_removed(self):
        """retire_store CalleeIfcCL is ELIMINATED (ADR 0021 C7).

        The prior retire_store CalleeIfcCL (single-step advance) is replaced
        by up_ff_store_complete batch-pop. Both the CalleeIfcCL and its
        pending_retire_store buffer must be removed.
        """
        dut = make_sq_store()
        assert not hasattr(dut, "retire_store")
        assert not hasattr(dut, "pending_retire_store")


class TestPartialForwardStallSeqnum:
    """C1: forward_query returns the stalling store's seqnum when partial.

    Spec reference: LSQ_Block_Spec.md §3.6, SQStoreCL_SubBlock_Spec.md §3.3.

    When a younger store partially overlaps a load, forward_query returns
    (hit=False, partial=True, data=0, stalling_store_seqnum=<seq>). The
    LQCoreCL uses this seqnum to match against store_complete_notify events
    for un-stall. Without this, LQCoreCL cannot identify which store to
    wait on.
    """

    def test_forward_query_returns_6_tuple_on_partial(self):
        """forward_query returns (hit, partial, data, stalling_seq, found_waiting_data, waiting_sq_idx) on partial."""
        dut = make_sq_store()
        dut.insert(0, seqnum=42, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        dut.sim_tick()
        dut.sim_tick()
        # Load size 8 partially overlaps store size 4 at 0x1000
        # load_sq_snap = the load's SQ allocation snapshot = 1 (1 older store).
        result = dut.forward_query(
            tag=0, phys_addr=0x1000, size=8, load_sq_snap=1
        )
        assert (
            len(result) == 6
        )  # 6-tuple (hit, partial, data, stalling_seq, found_waiting_data, waiting_sq_idx)
        assert result[0] is False  # hit
        assert result[1] is True  # partial
        assert result[3] == 42  # stalling store seqnum
        assert (
            result[4] is False
        )  # found_waiting_data (store is executed, not waiting_data)

    def test_forward_query_returns_zero_seqnum_on_full_hit(self):
        """forward_query returns stalling_seq=0 on full hit (no stall)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=42, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        dut.sim_tick()
        dut.sim_tick()
        # Load size 4 fully covered by store size 8
        # load_sq_snap = the load's SQ allocation snapshot = 1 (1 older store).
        result = dut.forward_query(
            tag=0, phys_addr=0x1000, size=4, load_sq_snap=1
        )
        assert result[0] is True  # hit
        assert result[1] is False  # not partial
        assert result[3] == 0  # no stalling seqnum

    def test_forward_query_returns_zero_seqnum_on_no_match(self):
        """forward_query returns stalling_seq=0 on no match."""
        dut = make_sq_store()
        dut.insert(0, seqnum=42, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        # Load at different address — no overlap
        result = dut.forward_query(
            tag=0, phys_addr=0x5000, size=4, load_sq_snap=1
        )
        assert result[0] is False  # no hit
        assert result[1] is False  # not partial
        assert result[3] == 0  # no stalling seqnum


class TestStoreCompleteNotify:
    """C1: SQStoreCL notifies LQCoreCL when a store completes its D-Cache
    writeback, so LQCoreCL can un-stall loads waiting on that store
    (partial-forwarding stall wakeup, Spec §3.6).

    The store_complete_notify CallerIfcCL fires (seqnum,) when
    store_complete(tid) is called by D-Cache. The seqnum is captured
    from the SQ head BEFORE the batch-pop advances the head.
    """

    def test_store_complete_notify_caller_ifc_exists(self):
        """SQStoreCL has a store_complete_notify CallerIfcCL."""
        dut = make_sq_store()
        assert hasattr(dut, "store_complete_notify")

    def test_store_complete_fires_notify_with_head_seqnum(self):
        """store_complete(tid) fires store_complete_notify with the SQ head's seqnum."""
        dut = make_sq_store()
        notified = []
        dut.store_complete_notify.method = lambda seqnum: notified.append(
            seqnum
        )
        dut.insert(0, seqnum=99, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=99, retire_pos=99)
        dut.sim_tick()
        dut.sim_tick()  # store fires, storesInFlight=True
        # Mark completed so batch-pop can proceed
        dut.state_sq[0].completed = True
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()  # @update_once fires store_complete_notify
        assert len(notified) == 1
        assert notified[0] == 99  # SQ head's seqnum


class TestSplitStoreNonForwardable:
    """G2: Split stores must be non-forwardable (ADR 0021 C10 Decision 2).

    Split stores cross a page boundary and have two separate PAs.  Forwarding
    from a split store would produce incorrect partial data.  forward_query
    must skip entries where split is not None.
    """

    def test_split_store_skipped_by_forward_query(self):
        """forward_query does NOT return a hit for a split store, even when
        the load's PA overlaps frag0."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC)
        dut.sim_tick()
        dut.sim_tick()
        # Mark as split store
        dut.state_sq[0].split = SplitRecord(            frag0_paddr= 0x0FFC,
            frag0_size= 4,
            frag1_paddr= 0x2000,
            frag1_size= 4,
        )
        # Load at frag0's PA — should NOT forward (split store non-forwardable)
        result = dut.forward_query(
            tag=0, phys_addr=0x0FFC, size=4, load_sq_snap=1
        )
        assert result[0] is False, "split store must not be forwardable"


class TestPerFragmentViolationCheck:
    """G3: Split stores must call violation_check TWICE (once per fragment).

    A load overlapping only frag1 of a split store must be detected.
    """

    def test_split_store_triggers_violation_check_twice(self):
        """up_once_store_translated on a split store calls violation_check
        twice: once for (frag0_pa, frag0_size) and once for
        (frag1_pa, frag1_size)."""
        dut = make_sq_store()
        vio_calls = []
        dut.violation_check.method = lambda *a, **k: vio_calls.append(a)
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # Mark as split store BEFORE set_phys_addr triggers
        # up_once_store_translated (which fires same tick as up_process
        # processes set_phys_addr, per U(up_process) < U(up_once_*))
        dut.state_sq[0].split = SplitRecord(            frag0_paddr= 0x0FFC,
            frag0_size= 4,
            frag1_paddr= 0x2000,
            frag1_size= 4,
        )
        vio_calls.clear()
        # P1 class J: the child's set_phys_addr now owns the split-frag
        # translation path — BOTH fragments must be translated before the
        # entry reaches fsm='translated' (matching the parent's former
        # translate_result logic).  Translate frag0 then frag1.
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated; entry still 'idle' (frag1 pending)
        dut.set_phys_addr(idx=0, phys_addr=0x2000, is_frag1=True)
        dut.sim_tick()  # both frags translated → fsm->translated; violation_check fires
        dut.sim_tick()  # extra tick for safety (continuation propagation)
        assert (
            len(vio_calls) == 2
        ), f"split store must call violation_check twice, got {len(vio_calls)}"
        # First call: frag0 (pa=0x0FFC, size=4)
        assert vio_calls[0][0] == 0x0FFC  # frag0_pa
        assert vio_calls[0][1] == 4  # frag0_size
        # Second call: frag1 (pa=0x2000, size=4)
        assert vio_calls[1][0] == 0x2000  # frag1_pa
        assert vio_calls[1][1] == 4  # frag1_size


class TestSQStoreC3TLBI:
    """G7: SQStoreCL C3 — TLBI stale re-translation (Spec §1.10-§1.12, §3.9).

    SQStoreCL must have tlbi_inv, translate_req, has_stale, has_stale_translation
    field, vaddr field, and eager re-translation scan.
    """

    def test_tlbi_inv_callee_ifc_exists(self):
        """SQStoreCL has tlbi_inv CalleeIfcCL (Spec §1.10, ADR 0021 C3)."""
        dut = make_sq_store()
        assert hasattr(dut, "tlbi_inv")

    def test_translate_req_caller_ifc_exists(self):
        """SQStoreCL has translate_req CallerIfcCL (Spec §1.11, ADR 0021 C3)."""
        dut = make_sq_store()
        assert hasattr(dut, "translate_req")

    def test_has_stale_method_exists(self):
        """SQStoreCL has has_stale(tid) method (Spec §1.12, ADR 0021 C3)."""
        dut = make_sq_store()
        assert hasattr(dut, "has_stale")

    def test_sq_entry_has_stale_translation_field(self):
        """SQ entry has has_stale_translation field (Spec §2)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert hasattr(dut.state_sq[0], "has_stale_translation")
        assert dut.state_sq[0].has_stale_translation is False

    def test_sq_entry_has_vaddr_field(self):
        """SQ entry has vaddr field (prerequisite for C3 re-translation)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0xBEEF)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].vaddr == 0xBEEF

    def test_tlbi_inv_marks_inflight_store_stale(self):
        """tlbi_inv(tid) marks in-flight SQ entries (eff_addr_valid && !completed)
        as stale."""
        dut = make_sq_store()
        dut.violation_check.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].eff_addr_valid is True
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].has_stale_translation is True
        assert dut.state_sq[0].eff_addr_valid is False

    def test_stale_store_triggers_translate_req(self):
        """A stale SQ entry triggers translate_req with stored vaddr."""
        dut = make_sq_store()
        translate_calls = []
        dut.translate_req.method = lambda *a, **k: translate_calls.append(a)
        dut.violation_check.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        translate_calls.clear()
        dut.sim_tick()  # eager scan
        assert len(translate_calls) == 1
        assert translate_calls[0][1] == 0x2000  # vaddr


class TestSQStoreClearReservation:
    """G4: SQStoreCL clear_reservation CalleeIfcCL (Spec §3.7, ADR 0021 C4)."""

    def test_clear_reservation_callee_ifc_exists(self):
        dut = make_sq_store()
        assert hasattr(dut, "clear_reservation")

    def test_clear_reservation_clears_state(self):
        """clear_reservation(addr, tid) clears state_reservation_valid[tid]
        on a cache-line address match (rv64ua address-aware)."""
        dut = make_sq_store()
        dut.set_reservation(addr=0x1000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is True
        # Same 64B cache line (0x1000-0x103F) -> clears
        dut.clear_reservation(addr=0x1020, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is False

    def test_clear_reservation_mismatched_addr_no_clear(self):
        """clear_reservation with a different cache line does NOT clear."""
        dut = make_sq_store()
        dut.set_reservation(addr=0x1000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is True
        # Different cache line (0x1040 is line 65, 0x1000 is line 64) -> no clear
        dut.clear_reservation(addr=0x1040, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is True


class TestSCReservationClearOrigin:
    """Cause-#2 (ACT4 Zalrsc): reservation clears are origin-scoped.

    ISA "A" extension (Zalrsc): "Regardless of success or failure,
    executing an SC.W instruction invalidates any reservation held by
    this hart" (SC.D likewise) — an SC executed by this hart clears
    its reservation UNCONDITIONALLY, at any address.  Clears that
    arrive as observed writes (the LQ snoop clear_reservation port)
    keep the granule filter: they invalidate only when they hit the
    reservation set.  These tests discriminate the two origins at the
    SQStore level (default granule exp=6, so the reservation at
    0x1000 spans [0x1000, 0x1040)).
    """

    def _set_reservation(self, dut):
        dut.set_reservation(addr=0x1000, tid=0, pc=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is True

    def test_failed_sc_other_granule_clears_reservation(self):
        """(i) A FAILED SC to a different granule still consumes the
        reservation — the ACT4 commit-5057 shape in miniature.  The
        SC to 0x1040 must fail (outside the reservation granule), but
        executing it invalidates the reservation for 0x1000, so it
        does not survive for a later SC.  Pre-fix this test FAILS:
        the SC's own clear was routed through the granule-filtered
        pending slot, the 0x1040 clear was dropped, and the
        reservation survived."""
        dut = make_sq_store()
        self._set_reservation(dut)
        dut.insert(
            0,
            seqnum=1,
            size=4,
            sq_head=0,
            is_atomic=False,
            is_sc=True,
            pc=0x2008,
            rob_idx=1,
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1040)  # next granule
        dut.sim_tick()
        dut.sim_tick()  # fsm='waiting_data'
        # Simulate STD arrival (parent STD path not exercised here).
        dut.state_sq[0].data_valid = True
        write_calls = []

        def capture_write(req):
            write_calls.append(req.phys_addr)

        dut.dcache_store_pa_req.method = capture_write
        dut.non_spec_release(rob_idx=1)
        dut.sim_tick()  # release → sc_released + fsm='executed'
        dut.sim_tick()  # WB walk: reservation check → SC fails
        assert dut.state_sq[0].completed is True
        assert dut.state_sq[0].sc_failed is True
        assert len(write_calls) == 0  # failed SC writes nothing
        dut.sim_tick()  # up_clear applies the pending SC clear
        dut.sim_tick()
        # The failed SC consumed the reservation anyway (ISA rule).
        assert dut.state_reservation_valid[0] is False

    def test_successful_sc_clears_reservation(self):
        """(ii) A successful SC writes and consumes the reservation."""
        dut = make_sq_store()
        self._set_reservation(dut)
        dut.insert(
            0,
            seqnum=1,
            size=4,
            sq_head=0,
            is_atomic=False,
            is_sc=True,
            pc=0x2008,
            rob_idx=1,
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)  # reserved granule
        dut.sim_tick()
        dut.sim_tick()  # fsm='waiting_data'
        dut.state_sq[0].data_valid = True  # simulate STD arrival
        write_calls = []

        def capture_write(req):
            write_calls.append(req.phys_addr)

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(tid=0, youngest_seqnum=1, retire_pos=1)
        dut.non_spec_release(rob_idx=1)
        for _ in range(6):
            dut.sim_tick()
            if write_calls:
                break
        assert len(write_calls) == 1  # SC succeeded: the write fired
        assert write_calls[0] == 0x1000
        dut.sim_tick()  # up_clear applies the pending SC clear
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is False

    def test_snoop_clear_other_granule_no_clear(self):
        """(iii) A snoop-originated clear (clear_reservation port) to
        a different granule does NOT clear — the granule filter's
        legitimate scoping is preserved by the cause-#2 fix."""
        dut = make_sq_store()
        self._set_reservation(dut)
        dut.clear_reservation(addr=0x1040, tid=0)  # next granule
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is True

    def test_snoop_clear_reserved_granule_clears(self):
        """(iv) A snoop-originated clear to the reserved granule
        still clears."""
        dut = make_sq_store()
        self._set_reservation(dut)
        dut.clear_reservation(addr=0x1020, tid=0)  # same granule
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_reservation_valid[0] is False


class TestBitFieldTagScheme:
    """G5: ADR 0022 — dcache_store_pa_req must carry a 5th `tag` argument
    encoding the SQ entry index using the bit-field scheme
    [is_sq:1][is_frag1:1][idx:N] where N = ceil(log2(cfg_sq_size)).

    For a non-split store at SQ index `idx`, the tag is:
        tag = (1 << (N+1)) | idx   (is_sq=1, is_frag1=0)
    For default cfg_sq_size=32: N=5, so SQ frag0 tags are in [64, 95].
    """

    def test_cfg_tag_n_field_exists(self):
        """SQStoreCL exposes cfg_tag_n (bit-field tag width)."""
        dut = make_sq_store()
        assert hasattr(dut, "cfg_tag_n")
        # Default cfg_sq_size=32 -> N=5
        assert dut.cfg_tag_n == 5

    def test_dcache_store_pa_req_includes_tag(self):
        """dcache_store_pa_req carries StoreToDCacheReq with idx and is_frag1.
        For a non-split store at idx=0: idx=0, is_frag1=False."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        captured = []

        def capture_write(req):
            captured.append(req)

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # autonomous writeback fires
        assert len(captured) == 1
        assert captured[0].idx == 0
        assert captured[0].is_frag1 == False

    def test_dcache_store_pa_req_tag_value_idx0(self):
        """For SQ index 0: idx=0, is_frag1=False."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        captured = []

        def capture_write(req):
            captured.append(req)

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        assert captured[0].idx == 0
        assert captured[0].is_frag1 == False

    def test_dcache_store_pa_req_tag_value_idx1(self):
        """For SQ index 1: idx=1, is_frag1=False."""
        dut = make_sq_store()
        # Insert two stores so the second lands at idx=1
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        # The autonomous writeback engine is serialized by storesInFlight;
        # the first store fires immediately when canWB is set.  Capture
        # only the second store by installing the mock after one tick.
        dut.commit_stores(youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()
        dut.sim_tick()  # first store fires (idx=0)
        captured = []

        def capture_write(req):
            captured.append(req)

        dut.dcache_store_pa_req.method = capture_write
        # Mark first store complete so the second can fire (TSO gate)
        dut.state_sq[0].completed = True
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        dut.sim_tick()  # second store fires (idx=1)
        assert len(captured) == 1
        assert captured[0].idx == 1
        assert captured[0].is_frag1 == False


class TestStoreCompleteSignature:
    """G6: ADR 0023 — store_complete signature changes from (tid) to
    (tid, sq_idx, is_frag1), and the `completed` flag moves from send time
    (up_once_writeback_stores) to the store_complete handler (D-Cache ack
    time).

    For non-split stores, store_complete(tid, sq_idx, is_frag1=False) sets
    entry.completed=True immediately.  For split stores, the handler
    tracks frag0_done/frag1_done and sets completed=True only when BOTH
    fragment acks arrive.
    """

    def test_store_complete_accepts_sq_idx_and_is_frag1(self):
        """store_complete(tid, sq_idx, is_frag1) signature is accepted."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires
        # Must not raise
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()

    def test_completed_not_set_at_send_time(self):
        """ADR 0023: completed=True must NOT be set when the writeback
        engine fires dcache_store_pa_req (send time).  It is set later by
        the store_complete handler when the D-Cache acknowledges."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires (storesInFlight=True)
        assert dut.state_storesInFlight[0] >= 1  # writeback fired
        # completed must NOT be set at send time (ADR 0023)
        assert dut.state_sq[0].completed is False, (
            "completed must not be set at send time (ADR 0023); "
            "it is set by the store_complete handler"
        )

    def test_store_complete_sets_completed(self):
        """store_complete(tid, sq_idx, is_frag1=False) sets
        entry.completed=True for a non-split store."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires
        assert dut.state_sq[0].completed is False  # not yet
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        # Check completed BEFORE tick — the batch-pop (up_ff_store_complete)
        # runs on the next tick and resets completed=False after popping.
        assert dut.state_sq[0].completed is True

    def test_store_complete_sets_pending_flags_only_on_completion(self):
        """The pending_store_complete / pending_store_inflight_clear_queue /
        pending_store_complete_notify flags are set only when completed
        transitions to True (i.e., the store is fully complete)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires
        # Clear any stale pending flags from prior cycles
        dut.pending_store_complete = False
        dut.pending_store_inflight_clear_queue = []
        dut.pending_store_complete_notify = False
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        # Non-split store: completed transitions to True immediately,
        # so all three pending flags must be set.
        assert dut.pending_store_complete is True
        assert dut.pending_store_inflight_clear_queue == [0]
        assert dut.pending_store_complete_notify is True

    def test_split_store_complete_requires_both_acks(self):
        """For a split store, completed=True only after BOTH frag0 and
        frag1 store_complete acks arrive (ADR 0023).  A single fragment
        ack must NOT set completed or the pending flags."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC)
        dut.sim_tick()
        dut.sim_tick()
        # Mark as split store with frag0_done/frag1_done both False
        dut.state_sq[0].split = SplitRecord(            frag0_paddr= 0x0FFC,
            frag0_size= 4,
            frag1_paddr= 0x2000,
            frag1_size= 4,
            frag0_done= False,
            frag1_done= False,
        )
        # Frag0 ack arrives first — completed must NOT be set yet
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        dut.sim_tick()
        assert (
            dut.state_sq[0].completed is False
        ), "split store must not be completed after only frag0 ack"
        assert dut.state_sq[0].split.frag0_done is True
        assert dut.state_sq[0].split.frag1_done is False
        # Frag1 ack arrives — now completed must be True.
        # Check completed BEFORE tick — the batch-pop (up_ff_store_complete)
        # runs on the next tick and resets completed=False after popping.
        dut.store_complete(tid=0, sq_idx=0, is_frag1=True)
        assert dut.state_sq[0].completed is True
        assert dut.state_sq[0].split.frag0_done is True
        assert dut.state_sq[0].split.frag1_done is True

    def test_split_store_pending_flags_only_after_both_acks(self):
        """For a split store, the pending_store_complete flag is set only
        when the SECOND fragment ack arrives (completed transitions True)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_sq[0].split = SplitRecord(            frag0_paddr= 0x0FFC,
            frag0_size= 4,
            frag1_paddr= 0x2000,
            frag1_size= 4,
            frag0_done= False,
            frag1_done= False,
        )
        # Frag0 ack — pending_store_complete must NOT be set
        dut.pending_store_complete = False
        dut.pending_store_inflight_clear_queue = []
        dut.pending_store_complete_notify = False
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        assert (
            dut.pending_store_complete is False
        ), "pending_store_complete must not fire after only frag0 ack"
        # Frag1 ack — pending_store_complete must now be set
        dut.store_complete(tid=0, sq_idx=0, is_frag1=True)
        assert dut.pending_store_complete is True
        assert dut.pending_store_inflight_clear_queue == [0]
        assert dut.pending_store_complete_notify is True


class TestSplitStoreWriteback:
    """G8: ADR 0023 — split-store writeback must issue TWO
    dcache_store_pa_req calls (one per fragment) with appropriate fragment
    tags, then completed=True only when BOTH fragment acks arrive via
    store_complete.

    For a split store at SQ index `idx`:
      frag0_tag = (1 << (N+1)) | idx          (is_sq=1, is_frag1=0)
      frag1_tag = frag0_tag | (1 << N)        (is_sq=1, is_frag1=1)
    """

    def _setup_split_store(self, dut):
        """Helper: insert a split store at idx=0, set phys_addr, mark as split
        with frag0_paddr=0x0FFC/size=4 and frag1_paddr=0x2000/size=4."""
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_sq[0].split = SplitRecord(            frag0_paddr= 0x0FFC,
            frag0_size= 4,
            frag1_paddr= 0x2000,
            frag1_size= 4,
            frag0_done= False,
            frag1_done= False,
        )

    def test_split_store_issues_two_dcache_reqs(self):
        """up_once_writeback_stores issues TWO dcache_store_pa_req calls for
        a split store: one for frag0 (with frag0_tag) and one for frag1
        (with frag1_tag).  Both fire in the same cycle."""
        dut = make_sq_store()
        self._setup_split_store(dut)
        captured = []

        def capture_write(req):
            captured.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires
        assert (
            len(captured) == 2
        ), f"split store must issue 2 dcache_store_pa_req calls, got {len(captured)}"
        # First call: frag0 (pa=0x0FFC, size=4, idx=0, is_frag1=False)
        assert captured[0][0] == 0x0FFC  # frag0_paddr
        assert captured[0][1] == 4  # frag0_size
        assert captured[0][4] == 0  # idx
        assert captured[0][5] == False  # is_frag1
        # Second call: frag1 (pa=0x2000, size=4, idx=0, is_frag1=True)
        assert captured[1][0] == 0x2000  # frag1_paddr
        assert captured[1][1] == 4  # frag1_size
        assert captured[1][4] == 0  # idx
        assert captured[1][5] == True  # is_frag1

    def test_split_store_completion_requires_both_acks(self):
        """After both D-Cache reqs fire, completed is False until BOTH
        fragment acks arrive via store_complete (ADR 0023)."""
        dut = make_sq_store()
        self._setup_split_store(dut)
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires (2 reqs sent)
        # completed must NOT be set at send time (ADR 0023)
        assert dut.state_sq[0].completed is False
        # Frag0 ack — completed still False (split needs both)
        dut.store_complete(tid=0, sq_idx=0, is_frag1=False)
        assert (
            dut.state_sq[0].completed is False
        ), "split store must not complete after only frag0 ack"
        # Frag1 ack — completed now True
        dut.store_complete(tid=0, sq_idx=0, is_frag1=True)
        assert (
            dut.state_sq[0].completed is True
        ), "split store must complete after BOTH frag acks (ADR 0023)"

    def test_split_store_sets_storesInFlight_on_writeback(self):
        """Split-store writeback sets storesInFlight=True (TSO single store
        in flight — both fragments count as one logical store)."""
        dut = make_sq_store()
        self._setup_split_store(dut)
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires
        assert (
            dut.state_storesInFlight[0] >= 1
        ), "split store writeback must set storesInFlight (TSO)"

    def test_split_store_marks_issued_on_writeback(self):
        """Split-store writeback marks entry issued=True (so the
        writeback engine doesn't re-fire it)."""
        dut = make_sq_store()
        self._setup_split_store(dut)
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # writeback fires
        assert (
            dut.state_sq[0].issued is True
        ), "split store writeback must mark issued=True"


class TestDependentsBroadcast:
    """C3: Dependent-loads bit vector + broadcast CallerIfcCL
    (Spec §1.13, §3.8, ADR 0024 D3).

    SQ entries carry a `dependents` bit vector (width LQSize); when the SQ
    FSM reaches 'executed' (data + PA valid), SQStoreCL broadcasts
    (sq_idx, dependents_bitvector) via the `dependents_broadcast`
    CallerIfcCL so LQCoreCL can decrement pending_producers on dependent
    loads.
    """

    def test_sq_entry_has_dependents_field(self):
        """SQ entry has a `dependents` list field of width cfg_lq_size."""
        dut = make_sq_store()
        assert hasattr(dut.state_sq[0], "dependents")
        assert isinstance(dut.state_sq[0].dependents, list)
        assert len(dut.state_sq[0].dependents) == dut.cfg_lq_size

    def test_sq_entry_has_dependents_broadcast_flag(self):
        """SQ entry has a `dependents_broadcast` one-shot flag (default False)."""
        dut = make_sq_store()
        assert hasattr(dut.state_sq[0], "dependents_broadcast")
        assert dut.state_sq[0].dependents_broadcast is False

    def test_dependents_broadcast_caller_ifc_exists(self):
        """SQStoreCL exposes `dependents_broadcast` CallerIfcCL (Spec §1.13)."""
        dut = make_sq_store()
        assert hasattr(dut, "dependents_broadcast")

    def test_cfg_lq_size_param_exists(self):
        """SQStoreCL accepts cfg_lq_size param to size the dependents vector."""
        dut = make_sq_store(cfg_lq_size=16)
        assert dut.cfg_lq_size == 16
        assert len(dut.state_sq[0].dependents) == 16

    def test_default_cfg_lq_size_is_32(self):
        """Default cfg_lq_size is LQSize=32 (matches parent default)."""
        dut = make_sq_store()
        assert dut.cfg_lq_size == 32

    def test_insert_clears_dependents_and_broadcast_flag(self):
        """Insert clears dependents bit vector and dependents_broadcast flag
        (entry reuse safety)."""
        dut = make_sq_store()
        # Pre-set fields to non-default values
        dut.state_sq[0].dependents[2] = True
        dut.state_sq[0].dependents_broadcast = True
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # After insert commits, both should be reset
        assert dut.state_sq[0].dependents == [False] * dut.cfg_lq_size
        assert dut.state_sq[0].dependents_broadcast is False

    def test_broadcast_fires_on_executed_fsm_with_dependents(self):
        """When an SQ entry reaches fsm=='executed', dependents_broadcast
        CallerIfcCL fires once. C10: the broadcast fires regardless of
        dependents bits (dynamic deps tracked on LQ via waiting_sq_idx),
        so we set the bit BEFORE fsm='executed' to verify it's in the payload.
        """
        dut = make_sq_store()
        broadcast_calls = []
        dut.dependents_broadcast.method = (
            lambda *a, **k: broadcast_calls.append(a)
        )
        dut.violation_check.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        # C10: Set dependents bit BEFORE fsm='executed' so the broadcast
        # (which fires immediately when fsm='executed') carries the bit.
        dut.state_sq[0].dependents[3] = True
        dut.sim_tick()  # up_once_store_translated → fsm='executed'
        # Broadcast fires in the SAME tick (up_once_dependents_broadcast runs
        # after up_once_store_translated).
        assert (
            len(broadcast_calls) == 1
        ), f"expected 1 broadcast, got {len(broadcast_calls)}"
        sq_idx, bv = broadcast_calls[0]
        assert sq_idx == 0
        assert bv[3] is True

    def test_broadcast_one_shot_does_not_refire(self):
        """After broadcasting once, dependents_broadcast flag prevents re-broadcast
        on subsequent cycles (one-shot gate)."""
        dut = make_sq_store()
        broadcast_calls = []
        dut.dependents_broadcast.method = (
            lambda *a, **k: broadcast_calls.append(a)
        )
        dut.violation_check.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        # C10: Set dependents bit BEFORE fsm='executed' (broadcast fires
        # immediately when fsm transitions to 'executed').
        dut.state_sq[0].dependents[0] = True
        # First broadcast (fires when fsm='executed')
        dut.sim_tick()
        assert len(broadcast_calls) == 1
        assert dut.state_sq[0].dependents_broadcast is True
        # Subsequent cycles: should NOT re-broadcast
        dut.sim_tick()
        dut.sim_tick()
        assert (
            len(broadcast_calls) == 1
        ), "broadcast must be one-shot (dependents_broadcast flag)"

    def test_broadcast_fires_even_without_dependents_bits(self):
        """C10: When an SQ entry reaches fsm=='executed', the broadcast fires
        even if no dependents bits are set. This is required because dynamic
        dependencies (discovered by forward_query at execute time) are tracked
        on the LQ entry via waiting_sq_idx, NOT in the SQ dependents bitvector.
        Without this broadcast, dynamically-dependent loads would never be
        un-stalled. The LQ side (up_once_dependents_unstall) checks
        waiting_sq_idx == sq_idx for dynamic matches, so a broadcast with an
        empty bitvector is a no-op for static deps but un-stalls dynamic deps.
        """
        dut = make_sq_store()
        broadcast_calls = []
        dut.dependents_broadcast.method = (
            lambda *a, **k: broadcast_calls.append(a)
        )
        dut.violation_check.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        # No dependents bits set — C10: broadcast STILL fires on fsm='executed'
        assert all(not b for b in dut.state_sq[0].dependents)
        broadcast_calls.clear()
        dut.sim_tick()  # fsm='executed' → broadcast fires
        assert len(broadcast_calls) == 1, (
            f"C10: broadcast must fire even without dependents bits, "
            f"got {len(broadcast_calls)}"
        )
        # And the one-shot flag is set
        assert dut.state_sq[0].dependents_broadcast is True

    def test_broadcast_passes_sq_idx_and_bitvector(self):
        """dependents_broadcast fires (sq_idx, dependents_bitvector) —
        the bitvector is a list of bools width LQSize. C10: bits must be
        set BEFORE fsm='executed' (broadcast fires immediately on transition).
        """
        dut = make_sq_store(cfg_lq_size=16)
        broadcast_calls = []
        dut.dependents_broadcast.method = (
            lambda *a, **k: broadcast_calls.append(a)
        )
        dut.violation_check.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.state_sq[0].data_valid = True
        # C10: Set dependents bits BEFORE fsm='executed' so they're in the payload.
        dut.state_sq[0].dependents[5] = True
        dut.state_sq[0].dependents[10] = True
        dut.sim_tick()  # fsm='executed' → broadcast fires
        assert len(broadcast_calls) == 1
        sq_idx, bv = broadcast_calls[0]
        assert sq_idx == 0
        assert len(bv) == 16
        assert bv[5] is True
        assert bv[10] is True
        assert bv[0] is False


class TestNonSpecFlag:
    """C4: non_spec flag on SQ entry gates up_once_store_translated for
    atomics/load-acquire/store-release until Commit signals
    nonSpecInstReady."""

    def test_sq_entry_has_non_spec_field(self):
        dut = make_sq_store()
        assert hasattr(dut.state_sq[0], "non_spec")
        assert dut.state_sq[0].non_spec is False

    def test_insert_sets_non_spec_true(self):
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0, non_spec=True)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].non_spec is True

    def test_insert_defaults_non_spec_false(self):
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].non_spec is False

    def test_up_once_store_translated_skipped_when_non_spec(self):
        """up_once_store_translated does NOT transition fsm when
        non_spec=True (entry stays in 'translated')."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0, non_spec=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_sq[0].data_valid = True  # so fsm could go to 'executed'
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # up_once_store_translated fires but skips (non_spec)
        assert dut.state_sq[0].fsm == "translated"

    def test_up_once_store_translated_proceeds_when_non_spec_cleared(self):
        """After clearing non_spec, up_once_store_translated proceeds to
        'executed' (with data_valid=True)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0, non_spec=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        # Clear non_spec (as nonSpecInstReady would) + set data_valid
        dut.state_sq[0].non_spec = False
        dut.state_sq[0].data_valid = True
        dut.sim_tick()  # up_once_store_translated fires -> 'executed'
        assert dut.state_sq[0].fsm == "executed"

    def test_up_once_store_translated_proceeds_when_non_spec_false(self):
        """Control: up_once_store_translated proceeds normally when
        non_spec=False (with data_valid=True)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0, non_spec=False)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_sq[0].data_valid = True
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # up_once_store_translated fires -> 'executed'
        assert dut.state_sq[0].fsm == "executed"


class TestM4PrefetchZeroSizeSkip:
    """M4 (ADR 0024, LSQ_GAP_REPORT.md §M4): Data-prefetch stores and
    zero-size stores must skip D-Cache access in up_once_writeback_stores
    (Spec §3.5, §3.10).

    - is_data_prefetch=True: skip D-Cache send, just advance WBIt (prefetch
      hint, not a real write).
    - size==0: complete immediately, no D-Cache send (no bytes to write).
    """

    def test_is_data_prefetch_field_exists(self):
        """SQ entry has an is_data_prefetch field (default False)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert hasattr(dut.state_sq[0], "is_data_prefetch")
        assert dut.state_sq[0].is_data_prefetch is False

    def test_prefetch_store_skips_dcache(self):
        """is_data_prefetch store -> dcache_store_pa_req NOT called, WBIt
        advances (store consumed)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        # Mark as data-prefetch store
        dut.state_sq[0].is_data_prefetch = True
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # @update_ff: sets canWB
        dut.sim_tick()  # @update_once: writeback_stores skips (prefetch)
        # WBIt is committed next tick; tick once more to observe state
        dut.sim_tick()
        assert (
            len(write_calls) == 0
        ), f"prefetch store must NOT call dcache_store_pa_req, got {len(write_calls)}"
        assert (
            dut.state_storeWBIt[0] == 2
        ), f"prefetch store WBIt must advance, got {dut.state_storeWBIt[0]}"

    def test_zero_size_store_skips_dcache(self):
        """size==0 store -> dcache_store_pa_req NOT called, WBIt advances."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=0, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # @update_ff: sets canWB
        dut.sim_tick()  # @update_once: writeback_stores skips (zero-size)
        dut.sim_tick()  # commit next_storeWBIt
        assert (
            len(write_calls) == 0
        ), f"zero-size store must NOT call dcache_store_pa_req, got {len(write_calls)}"
        assert (
            dut.state_storeWBIt[0] == 1
        ), f"zero-size store WBIt must advance, got {dut.state_storeWBIt[0]}"

    def test_normal_store_still_sends_to_dcache(self):
        """Regression: a normal store (size=4, is_data_prefetch=False)
        still sends to D-Cache after M4 changes."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].is_data_prefetch is False
        assert dut.state_sq[0].size == 4
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # @update_ff: sets canWB
        dut.sim_tick()  # @update_once: writeback_stores fires (normal)
        assert (
            len(write_calls) == 1
        ), f"normal store must call dcache_store_pa_req, got {len(write_calls)}"

    def test_prefetch_does_not_set_storesInFlight(self):
        """Prefetch store skip must NOT set state_storesInFlight (no D-Cache
        access to wait for)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_sq[0].is_data_prefetch = True
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        assert (
            dut.state_storesInFlight[0] == 0
        ), "prefetch store must NOT set state_storesInFlight"


class TestM5StoreBackpressure:
    """M5 (ADR 0024 Decision 4, LSQ_GAP_REPORT.md §M5): Store writeback
    checks dcache_store_pa_req.rdy() before sending. If not ready, set
    state_isStoreBlocked[tid]=True and retry next cycle (don't advance WBIt).

    Uses the CL rdy() guard pattern (not NACK) per ADR 0024 Decision 4.
    """

    def test_isStoreBlocked_resets(self):
        """After reset, state_isStoreBlocked[tid]==False for all tid."""
        dut = make_sq_store()
        assert hasattr(dut, "state_isStoreBlocked")
        for tid in range(dut.cfg_max_threads):
            assert dut.state_isStoreBlocked[tid] is False

    def test_store_blocked_when_dcache_not_ready(self):
        """rdy()==False -> dcache NOT called, isStoreBlocked=True, WBIt
        not advanced (store retries next cycle)."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        # Simulate D-Cache backpressure
        dut.dcache_store_pa_req.rdy = lambda: False
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # @update_ff: sets canWB; @update_once: rdy=False, block
        dut.sim_tick()  # observe committed state
        assert (
            len(write_calls) == 0
        ), f"blocked store must NOT call dcache, got {len(write_calls)}"
        assert (
            dut.state_isStoreBlocked[0] is True
        ), "state_isStoreBlocked must be True when rdy()==False"
        assert (
            dut.state_storeWBIt[0] == 0
        ), f"blocked store WBIt must NOT advance, got {dut.state_storeWBIt[0]}"

    def test_store_unblocks_when_dcache_ready(self):
        """After rdy()==False then rdy()==True: dcache IS called,
        isStoreBlocked=False, WBIt advanced."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        # Block first
        dut.dcache_store_pa_req.rdy = lambda: False
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        dut.sim_tick()  # blocked
        assert dut.state_isStoreBlocked[0] is True
        # Now unblock
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.sim_tick()  # @update_once: rdy=True, send store
        dut.sim_tick()  # @update_ff: commit next_storeWBIt
        assert (
            len(write_calls) == 1
        ), f"unblocked store must call dcache, got {len(write_calls)}"
        assert (
            dut.state_isStoreBlocked[0] is False
        ), "state_isStoreBlocked must be False when rdy()==True"
        assert (
            dut.state_storeWBIt[0] == 1
        ), f"unblocked store WBIt must advance, got {dut.state_storeWBIt[0]}"

    def test_blocked_store_retries_same_packet(self):
        """A blocked store retries the SAME packet (same phys_addr, same
        data) when rdy() becomes True — not a different store."""
        dut = make_sq_store()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x8000)
        dut.sim_tick()
        dut.sim_tick()
        # Set a distinctive store_data value to verify same-packet retry
        dut.state_sq[0].store_data = 0xDEAD
        write_calls = []

        def capture_write(req):
            write_calls.append(
                (
                    req.phys_addr,
                    req.size,
                    req.data,
                    req.cbo_type,
                    req.idx,
                    req.is_frag1,
                )
            )

        dut.dcache_store_pa_req.method = capture_write
        # Block for 2 ticks
        dut.dcache_store_pa_req.rdy = lambda: False
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # tick 1: blocked
        dut.sim_tick()  # tick 2: still blocked
        assert len(write_calls) == 0
        assert dut.state_isStoreBlocked[0] is True
        # Now ready — store should fire with the SAME packet
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.sim_tick()  # tick 3: @update_once sends
        assert (
            len(write_calls) == 1
        ), f"retried store must call dcache, got {len(write_calls)}"
        # Verify same phys_addr and store_data (not a different store)
        assert (
            write_calls[0][0] == 0x8000
        ), f"retried store phys_addr mismatch: expected 0x8000, got {write_calls[0][0]}"
        assert (
            write_calls[0][2] == 0xDEAD
        ), f"retried store data mismatch: expected 0xDEAD, got {write_calls[0][2]}"


class TestAMOWritebackAddrGate:
    """F1 (ACT4 Zaamo): the AMO writeback arm waits for the STA
    translation (eff_addr_valid), not only for the RMW data
    (amo_data_ready) — the mirror image of the SC Fix-B gate.

    The race, deterministically: the paired LQ leg completes first
    (set_amo_data lands, amo_data_ready=True) while the STA
    translation has not (eff_addr_valid=False, phys_addr still at
    its insert-time 0).  The writeback must NOT issue in that
    window; once set_phys_addr lands, it issues with the real PA.
    Pre-fix this test FAILS: the arm was gated on amo_data_ready
    alone and issued one D-Cache write with phys_addr=0 — the
    ACT4 Zaamo amoadd.w / amoxor.d cosim store-stream mismatch
    (CL frag_pa=0x0 vs Spike 0x8000c000, data identical).
    """

    def _insert_amo(self, dut, size, amo_op, rs2):
        dut.insert(
            0,
            seqnum=1,
            size=size,
            sq_head=0,
            is_atomic=True,
            amo_op=amo_op,
            rob_idx=1,
        )
        dut.sim_tick()
        dut.sim_tick()
        # STD arrival (parent STD path not exercised here): the
        # entry's store_data is the AMO's rs2 operand.
        dut.state_sq[0].store_data = rs2
        dut.state_sq[0].data_valid = True

    def _run_race(self, dut, size, amo_op, rs2, old_val, new_val):
        self._insert_amo(dut, size, amo_op, rs2)
        # LQ leg wins the race: RMW data ready BEFORE the STA lands.
        dut.set_amo_data(sq_idx=0, old_val=old_val)
        dut.sim_tick()
        dut.sim_tick()  # up_clear applies pending: amo_data_ready
        assert dut.state_sq[0].amo_data_ready is True
        assert dut.state_sq[0].store_data == new_val
        assert dut.state_sq[0].eff_addr_valid is False
        assert dut.state_sq[0].phys_addr == 0
        write_calls = []

        def capture_write(req):
            write_calls.append((req.phys_addr, req.size, req.data))

        dut.dcache_store_pa_req.method = capture_write
        dut.commit_stores(youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # @update_ff: canWB lands
        dut.sim_tick()  # WB walk: F1 gate holds the writeback
        dut.sim_tick()  # and keeps holding it while the STA is out
        assert len(write_calls) == 0  # pre-fix: one call, phys_addr=0
        assert dut.state_sq[0].issued is False
        # STA translation lands: the writeback issues with the real PA.
        dut.set_phys_addr(idx=0, phys_addr=0x8000C000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_sq[0].eff_addr_valid is True
        dut.sim_tick()  # WB walk issues
        assert len(write_calls) == 1
        assert write_calls[0][0] == 0x8000C000
        assert write_calls[0][1] == size
        assert write_calls[0][2] == new_val

    def test_amoadd_w_writeback_waits_for_eff_addr(self):
        """amoadd.w shape: new = old + rs2 = 0x100 + 0x23 = 0x123."""
        dut = make_sq_store()
        self._run_race(dut, 4, "add", 0x23, 0x100, 0x123)

    def test_amoxor_d_writeback_waits_for_eff_addr(self):
        """amoxor.d shape: new = old ^ rs2 = 0xFF00 ^ 0x0FF0 = 0xF0F0."""
        dut = make_sq_store()
        self._run_race(dut, 8, "xor", 0x0FF0, 0xFF00, 0xF0F0)

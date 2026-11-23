"""LQCoreCL tests. Spec: LSQ_Block_Spec.md §2.1, §2.5, §3.3, §3.7"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lq_core
from o3.interfaces.lsq_dcache_ifc import (
    LoadDCacheResp,
    LoadToDCacheReq,
)


def _fabricate_unscanned_older_store(dut, idx=None):
    """White-box fixture precondition for a SYNTHETIC store->load violation.

    These tests call ``violation_check`` directly with a fabricated older store
    that has no real SQ entry.  With no real store the SQ watermark
    ``state_sq_oldest_unscanned`` stays -1, so up_process materialises each
    valid load's load-side ``older_stores_scanned`` bit as True, and the scan
    would (correctly) skip the candidate.  Clearing the bit expresses the
    fabricated store's un-scanned presence exactly as the real SQ state would,
    so the age-key path under test is actually exercised.
    """
    if idx is None:
        for _e in dut.state_lq:
            if _e.get("valid"):
                _e["older_stores_scanned"] = False
    else:
        dut.state_lq[idx]["older_stores_scanned"] = False


class TestReset:
    def test_after_reset_all_empty(self):
        dut = make_lq_core()
        for i in range(dut.cfg_lq_size):
            assert dut.state_lq[i]["valid"] is False
        assert dut.state_lq_count[0] == 0

    def test_after_reset_fsm_idle(self):
        dut = make_lq_core()
        for i in range(dut.cfg_lq_size):
            assert dut.state_lq[i]["fsm"] == "idle"


class TestInsert:
    def test_insert_adds_entry(self):
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["valid"] is True
        assert dut.state_lq[0]["seqnum"] == 1
        assert dut.state_lq[0]["phys_addr"] == 0
        assert dut.state_lq[0]["eff_addr_valid"] is False
        assert dut.state_lq_count[0] == 1


class TestSetPhysAddr:
    def test_set_phys_addr_sets_eff_addr_valid(self):
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        assert dut.state_lq[0]["phys_addr"] == 0x1000
        assert dut.state_lq[0]["eff_addr_valid"] is True
        # fsm transitions through translated -> waiting_resp (continuation fires same cycle)
        assert dut.state_lq[0]["fsm"] == "waiting_resp"


class TestViolationCheck:
    def test_violation_detected_on_overlap(self):
        """Store and load at same PA -> violation.

        Design B (2026-09-26): a violation fires only for a load that is
        YOUNGER than the store — the age key is now the SQ allocation
        snapshot (load.sq_snap > store.sq_alloc; here 5 > 2), replacing the
        retired `load.seqnum > store.seqnum` compare (which the same fixture
        used to encode as the same 5 > 2).
        """
        dut = make_lq_core()
        dut.insert(0, seqnum=5, size=4, sq_head=0, sq_snap=5)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()  # load reaches fsm="complete", completed=True
        _fabricate_unscanned_older_store(dut, 0)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=2,
            store_sq_alloc=2,
        )
        dut.sim_tick()
        assert dut.pending_violation_detected is True
        assert dut.pending_violation_seqnum == 5

    def test_no_violation_on_different_addr(self):
        """Store and load at different PA -> no violation."""
        dut = make_lq_core()
        # Design B: keep the diagnostic seqnum consistent with the functional
        # sq_snap key (the checker is unconditional, so the two must agree on
        # the age verdict: both say "load younger").
        dut.insert(0, seqnum=1, size=4, sq_head=0, sq_snap=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()
        # Same fixture precondition: the synthetic older store must present as
        # un-scanned so the age verdict is computed (and agrees) before the
        # address-overlap check rejects it.
        _fabricate_unscanned_older_store(dut, 0)
        dut.violation_check(
            store_pa=0x5000,
            store_size=4,
            lq_head=0,
            store_seqnum=0,
            store_sq_alloc=0,
        )
        dut.sim_tick()
        assert dut.pending_violation_detected is False


class TestDCacheResp:
    def test_dcache_resp_completes_load(self):
        # A load only accepts a dcache response once it is fsm="waiting_resp"
        # (i.e. after its phys addr is set); an earlier response is stale-dropped.
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # -> fsm="waiting_resp"
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["completed"] is True
        assert dut.state_lq[0]["data"] == 0xDEAD
        assert dut.state_lq[0]["fsm"] == "complete"


class TestViolationPayload:
    def test_violation_ack_callee_ifc_exists(self):
        """LQCoreCL has violation_ack CalleeIfcCL (Spec §1.1, §3.7)."""
        dut = make_lq_core()
        assert hasattr(dut, "violation_ack")

    def test_violation_sticky_until_ack(self):
        """Violation state stays asserted until violation_ack (Spec §3.7 ADR 0003)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=5, size=4, sq_head=0, pc=0x2000, sq_snap=5)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()  # younger load completed
        _fabricate_unscanned_older_store(dut, 0)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=2,
            store_pc=0x3000,
            store_sq_alloc=2,
        )
        dut.sim_tick()  # @update_once processes, stages commit
        dut.sim_tick()  # @update_ff commits sticky state
        # Sticky violation state
        assert dut.state_violation_valid[0] is True
        assert dut.state_violator_store_seq[0] == 2
        assert dut.state_violator_store_pc[0] == 0x3000
        assert dut.state_violator_load_seq[0] == 5
        assert dut.state_violator_load_pc[0] == 0x2000
        # Ack clears it
        dut.violation_ack(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is False

    def test_violation_dropped_if_already_valid(self):
        """Second violation before ack is dropped (oldest-store-wins, Spec §3.7)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=5, size=4, sq_head=0, pc=0x2000, sq_snap=5)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()  # younger load completed
        _fabricate_unscanned_older_store(dut, 0)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=2,
            store_pc=0x3000,
            store_sq_alloc=2,
        )
        dut.sim_tick()
        dut.sim_tick()
        # First violation captured
        assert dut.state_violation_valid[0] is True
        assert dut.state_violator_store_seq[0] == 2
        # Second violation dropped (already valid).  Its age key still says
        # "younger" (5 > 2), so the drop is genuinely the sticky guard.
        _fabricate_unscanned_older_store(dut, 0)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=5,
            store_pc=0x4000,
            store_sq_alloc=2,
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is True
        assert dut.state_violator_store_seq[0] == 2  # unchanged


class TestMultiThreadInsert:
    """Spec §2.1: per-thread LQ circular SRAM buffers with per-thread
    head/tail/count and per-thread sticky violation state."""

    def test_construct_accepts_max_threads_param(self):
        dut = make_lq_core(cfg_lq_size=8, cfg_max_threads=2)
        assert dut.cfg_max_threads == 2
        assert dut.cfg_lq_per_thread == 4

    def test_insert_tid0_uses_partition0(self):
        dut = make_lq_core(cfg_lq_size=8, cfg_max_threads=2)
        dut.insert(0, seqnum=10, size=4, sq_head=0, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["valid"] is True
        assert dut.state_lq[0]["seqnum"] == 10
        assert dut.state_lq_tail[0] == 1
        assert dut.state_lq_count[0] == 1

    def test_insert_tid1_uses_partition1(self):
        dut = make_lq_core(cfg_lq_size=8, cfg_max_threads=2)
        dut.insert(
            1 * dut.cfg_lq_per_thread + 0, seqnum=20, size=4, sq_head=4, tid=1
        )
        dut.sim_tick()
        dut.sim_tick()
        # tid=1 partition starts at global index 4
        assert dut.state_lq[4]["valid"] is True
        assert dut.state_lq[4]["seqnum"] == 20
        assert dut.state_lq_tail[1] == 1
        assert dut.state_lq_count[1] == 1

    def test_default_max_threads_is_one_backward_compat(self):
        dut = make_lq_core()
        assert dut.cfg_max_threads == 1
        assert dut.cfg_lq_per_thread == dut.cfg_lq_size

    def test_violation_state_per_thread(self):
        """Sticky violation state is per-thread (Spec §3.7, ADR 0003)."""
        dut = make_lq_core(cfg_lq_size=8, cfg_max_threads=2)
        # tid=0: insert + translate + complete younger load + violate
        dut.insert(0, seqnum=5, size=4, sq_head=0, pc=0x2000, tid=0, sq_snap=5)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()  # younger load completed
        _fabricate_unscanned_older_store(dut, 0)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=2,
            store_pc=0x3000,
            tid=0,
            store_sq_alloc=2,
        )
        dut.sim_tick()
        dut.sim_tick()
        # tid=0 has violation, tid=1 does not
        assert dut.state_violation_valid[0] is True
        assert dut.state_violation_valid[1] is False
        # Ack tid=0 only
        dut.violation_ack(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is False


class TestStrictlyOrdered:
    def test_strictly_ordered_flag_exists(self):
        """LQ entry has strictly_ordered flag (Spec §3.3, §3.10)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert "strictly_ordered" in dut.state_lq[0]
        assert dut.state_lq[0]["strictly_ordered"] is False

    def test_strictly_ordered_insert(self):
        """strictly_ordered flag can be set at insert (Spec §3.10)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, strictly_ordered=True)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["strictly_ordered"] is True


class TestLoadOnLoadViolation:
    def test_possible_load_violation_flag_exists(self):
        """LQ entry has possible_load_violation flag (Spec §3.7, §2.5)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert "possible_load_violation" in dut.state_lq[0]
        assert dut.state_lq[0]["possible_load_violation"] is False

    # ----- snoop_inv CalleeIfcCL (ADR 0016) -----

    def test_snoop_inv_callee_ifc_exists(self):
        """LQCoreCL has snoop_inv CalleeIfcCL (Spec §1.7, ADR 0016)."""
        dut = make_lq_core()
        assert hasattr(dut, "snoop_inv")

    def test_snoop_inv_sets_possible_load_violation(self):
        """snoop_inv on in-flight load (eff_addr_valid + !completed) sets the
        possible_load_violation flag (ADR 0016)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated -> waiting_resp (in-flight)
        assert dut.state_lq[0]["eff_addr_valid"] is True
        assert dut.state_lq[0]["completed"] is False
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()
        assert dut.state_lq[0]["possible_load_violation"] is True

    def test_snoop_inv_skips_completed_loads(self):
        """snoop_inv does NOT mark already-completed loads (ADR 0016)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()  # completed
        assert dut.state_lq[0]["completed"] is True
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()
        assert dut.state_lq[0]["possible_load_violation"] is False

    def test_snoop_inv_skips_untranslated_loads(self):
        """snoop_inv does NOT mark loads without eff_addr_valid (no PA yet)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["eff_addr_valid"] is False
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()
        assert dut.state_lq[0]["possible_load_violation"] is False

    def test_snoop_inv_no_match_no_flag(self):
        """snoop_inv on non-overlapping PA does not set the flag."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.snoop_inv(addr=0x9000)  # different cache block, no overlap
        dut.sim_tick()
        assert dut.state_lq[0]["possible_load_violation"] is False

    def test_snoop_inv_cache_block_aligned_overlap(self):
        """snoop_inv matches any PA within the same cache block (64-byte block).
        Load at 0x1004, snoop at 0x1000 -> same block -> flag set."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1004)
        dut.sim_tick()
        dut.snoop_inv(addr=0x1000)  # same 64-byte block
        dut.sim_tick()
        assert dut.state_lq[0]["possible_load_violation"] is True

    # ----- Load-on-load violation scan at dcache_resp (ADR 0016) -----

    def test_load_completion_scans_older_entries(self):
        """When a younger load completes, scan OLDER LQ entries for overlap +
        possible_load_violation flag; signal violation (ADR 0016).

        Scenario: older load A (seq=1, PA=0x1000) gets snoop-marked; younger
        load B (seq=2, PA=0x1000) completes -> scan finds A with flag+overlap
        -> violation raised, squash from older load A."""
        dut = make_lq_core()
        # Insert older load A at idx=0
        dut.insert(0, seqnum=1, size=4, sq_head=0, pc=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # A in-flight
        # Snoop marks A
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()
        assert dut.state_lq[0]["possible_load_violation"] is True
        # Insert younger load B at idx=1
        dut.insert(1, seqnum=2, size=4, sq_head=1, pc=0x4000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x1000)
        dut.sim_tick()  # B in-flight
        # B completes via dcache_resp -> scan older entries
        dut.dcache_resp(
            LoadDCacheResp(idx=1, is_frag1=False, data=0xBEEF, fault=0)
        )
        dut.sim_tick()  # @update_once processes dcache_resp + scans older
        dut.sim_tick()  # @update_ff commits sticky state
        # Violation raised, squash from older load A (seq=1)
        assert dut.state_violation_valid[0] is True
        assert (
            dut.state_violator_load_seq[0] == 1
        )  # older load A (squash from)
        assert dut.state_violator_load_pc[0] == 0x2000
        assert dut.state_violator_store_seq[0] == 2  # younger load B (trigger)
        assert dut.state_violator_store_pc[0] == 0x4000

    def test_load_completion_no_violation_without_flag(self):
        """Overlap with older load but no possible_load_violation flag -> no
        violation (ADR 0016)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, pc=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # A in-flight, NO snoop
        assert dut.state_lq[0]["possible_load_violation"] is False
        dut.insert(1, seqnum=2, size=4, sq_head=1, pc=0x4000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x1000)
        dut.sim_tick()  # B in-flight
        dut.dcache_resp(
            LoadDCacheResp(idx=1, is_frag1=False, data=0xBEEF, fault=0)
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is False

    def test_load_completion_no_violation_without_overlap(self):
        """Older load has possible_load_violation flag but no PA overlap with
        completing younger load -> no violation (ADR 0016)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, pc=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.snoop_inv(addr=0x1000)  # mark A
        dut.sim_tick()
        assert dut.state_lq[0]["possible_load_violation"] is True
        dut.insert(1, seqnum=2, size=4, sq_head=1, pc=0x4000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x9000)  # different addr
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=1, is_frag1=False, data=0xBEEF, fault=0)
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is False

    def test_load_on_load_violation_sticky_until_ack(self):
        """Load-on-load violation is sticky until violation_ack (ADR 0003,
        ADR 0016 — same sticky+ack path as store-on-load)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, pc=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, pc=0x4000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x1000)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=1, is_frag1=False, data=0xBEEF, fault=0)
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is True
        # Ack clears it
        dut.violation_ack(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is False

    def test_load_on_load_violation_dropped_if_already_valid(self):
        """Second load-on-load violation before ack is dropped (oldest-wins,
        Spec §3.7, ADR 0003)."""
        dut = make_lq_core()
        # First violation: A (seq=1) marked, B (seq=2) completes -> violation
        dut.insert(0, seqnum=1, size=4, sq_head=0, pc=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, pc=0x4000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x1000)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=1, is_frag1=False, data=0xBEEF, fault=0)
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_violation_valid[0] is True
        assert dut.state_violator_load_seq[0] == 1  # squash from older A
        # Second violation attempt: A2 (seq=3) marked, B2 (seq=4) completes
        dut.insert(2, seqnum=3, size=4, sq_head=2, pc=0x5000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=2, phys_addr=0x2000)
        dut.sim_tick()
        dut.snoop_inv(addr=0x2000)
        dut.sim_tick()
        dut.insert(3, seqnum=4, size=4, sq_head=3, pc=0x6000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=3, phys_addr=0x2000)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=3, is_frag1=False, data=0xCAFE, fault=0)
        )
        dut.sim_tick()
        dut.sim_tick()
        # Second violation dropped (already valid)
        assert dut.state_violation_valid[0] is True
        assert dut.state_violator_load_seq[0] == 1  # unchanged


class TestFSMTranslated:
    def test_dcache_req_caller_ifc_exists(self):
        """LQCoreCL has dcache_load_pa_req CallerIfcCL (Spec §1.5, §3.3, ADR 0019)."""
        dut = make_lq_core()
        assert hasattr(dut, "dcache_load_pa_req")

    def test_translated_to_waiting_resp(self):
        """When fsm=='translated', up_once_load_translated continuation fires
        and transitions to 'waiting_resp' after issuing dcache_load_pa_req."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # continuation fires
        assert dut.state_lq[0]["fsm"] == "waiting_resp"

    def test_waiting_resp_to_complete_on_dcache_resp(self):
        """fsm='waiting_resp' -> 'complete' on dcache_resp."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # fsm -> waiting_resp
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xBEEF, fault=0)
        )
        dut.sim_tick()  # fsm -> complete
        assert dut.state_lq[0]["fsm"] == "complete"
        assert dut.state_lq[0]["data"] == 0xBEEF


class TestInterfaces:
    def test_callee_ports_exist(self):
        dut = make_lq_core()
        assert hasattr(dut, "insert")
        assert hasattr(dut, "violation_check")
        assert hasattr(dut, "dcache_resp")
        assert hasattr(dut, "set_phys_addr")

    def test_caller_ports_exist(self):
        dut = make_lq_core()
        assert hasattr(dut, "forward_query")
        assert hasattr(dut, "lsq_execute_resp")
        assert hasattr(dut, "violation_signal")
        assert hasattr(dut, "dcache_load_pa_req")


class TestStrictlyOrderedLoad:
    """ADR 0020 / GAP-4B: Strictly-ordered load polls internally.

    When a strictly-ordered load's translation completes (fsm=='translated'),
    if it's not at the LQ commit head (local_idx != state_lq_head[tid]):
    - stays in fsm='translated' with eff_addr_valid=True
    - re-checks each cycle until commit_loads advances head past this entry
    - reschedule_to_iq is REMOVED (LSQ-owns-re-execution, no IQ involvement)
    """

    def test_strictly_ordered_not_at_head_polls_internally(self):
        """GAP-4B/ADR 0020: Strictly-ordered load not at commit head
        → stays in translated with eff_addr_valid, polls each cycle."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, strictly_ordered=True)
        dut.sim_tick()
        dut.sim_tick()
        # Translate B (not at head — head=0, B at local_idx=1)
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()  # up_once_load_translated: strictly_ordered not-at-head → continue
        # LSQ owns re-execution: load stays in translated, PA valid, polls each cycle
        assert dut.state_lq[1]["eff_addr_valid"] is True
        assert dut.state_lq[1]["fsm"] == "translated"

    def test_strictly_ordered_at_head_proceeds(self):
        """Strictly-ordered load at commit head → proceeds normally."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, strictly_ordered=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # up_process sets translated, up_once_load_translated proceeds
        # At commit head (head=0, local_idx=0) → proceeds to waiting_resp
        assert dut.state_lq[0]["eff_addr_valid"] is True
        assert dut.state_lq[0]["fsm"] == "waiting_resp"

    def test_normal_load_not_at_head_proceeds(self):
        """Normal load (not strictly-ordered) not at commit head → proceeds."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)  # not strictly-ordered
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()  # proceeds normally
        assert dut.state_lq[1]["eff_addr_valid"] is True
        assert dut.state_lq[1]["fsm"] == "waiting_resp"

    def test_strictly_ordered_polls_internally(self):
        """GAP-4B/ADR 0020: Strictly-ordered load polls internally.
        reschedule_to_iq is removed; load stays in translated state."""
        dut = make_lq_core()
        # reschedule_to_iq should NOT exist (ADR 0020)
        assert not hasattr(
            dut, "reschedule_to_iq"
        ), "reschedule_to_iq should be removed per ADR 0020"
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, strictly_ordered=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()  # Load stays in translated, polls each cycle
        assert dut.state_lq[1]["fsm"] == "translated"

    def test_strictly_ordered_not_at_head_visible_to_snoop(self):
        """GAP-4B/ADR 0020: Strictly-ordered load stays visible in LQ
        (eff_addr_valid=True, polling). Snoop can mark it."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, strictly_ordered=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()  # polling (translated, eff_addr_valid=True)
        dut.snoop_inv(addr=0x2000)
        dut.sim_tick()
        # Load stays visible with PA valid → snoop can match
        assert dut.state_lq[1]["eff_addr_valid"] is True

    def test_strictly_ordered_not_at_head_visible_to_violation(self):
        """GAP-4B/ADR 0020: Strictly-ordered load stays visible in LQ.
        Violation check can find it (PA still valid, polling)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1, strictly_ordered=True)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x2000)
        dut.sim_tick()
        dut.sim_tick()  # polling (translated, eff_addr_valid=True)
        dut.violation_check(store_pa=0x2000, store_size=4, lq_head=0)
        dut.sim_tick()
        # Load stays visible → violation detection can find it
        assert dut.state_lq[1]["eff_addr_valid"] is True


class TestADR0019Ports:
    """ADR 0019: Separate load/store D-Cache PA request ports.

    LQCoreCL's load-fill port is renamed from `dcache_req` to
    `dcache_load_pa_req` to distinguish it from store writebacks
    (`dcache_store_pa_req` on SQStoreCL).  Dedicated ports prevent
    head-of-line blocking: a burst of store writebacks cannot block a
    critical load fill.
    """

    def test_dcache_load_pa_req_caller_ifc_exists(self):
        """LQCoreCL has dcache_load_pa_req CallerIfcCL (ADR 0019, §1.5)."""
        dut = make_lq_core()
        assert hasattr(dut, "dcache_load_pa_req")

    def test_dcache_req_removed(self):
        """Old unified dcache_req port is removed (ADR 0019)."""
        dut = make_lq_core()
        assert not hasattr(dut, "dcache_req")

    def test_dcache_load_pa_req_fires_on_translated(self):
        """When fsm=='translated', up_once_load_translated fires
        dcache_load_pa_req with (phys_addr, size, seqnum, tag)."""
        dut = make_lq_core()
        fired = []

        def capture(req):
            fired.append(req)

        dut.dcache_load_pa_req.method = capture
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # continuation fires dcache_load_pa_req
        assert len(fired) == 1
        assert fired[0].paddr == 0x1000
        assert fired[0].size == 4
        # seqnum no longer carried in LoadToDCacheReq


class TestCommitLoads:
    """C2: commit_loads CalleeIfcCL — pop LQ head entries at commit.

    Spec §1.3: commit_loads(tid, youngest_seqnum) buffers to
    pending_commit_load[tid]; @update_ff pops LQ head entries with
    seqnum <= youngest_seqnum (frees LQ entries, advances head,
    decrements count).
    """

    def test_commit_loads_callee_ifc_exists(self):
        """LQCoreCL has commit_loads CalleeIfcCL (Spec §1.3, C2)."""
        dut = make_lq_core()
        assert hasattr(dut, "commit_loads")

    def test_commit_loads_pops_head_entries_with_seqnum_le_threshold(self):
        """commit_loads(tid=0, youngest_seqnum=2, retire_pos=2) must free LQ head entries
        with seqnum <= 2. Insert 3 loads (seq=1,2,3), commit up to seq=2,
        verify count=1 and head entries 0,1 are invalid."""
        dut = make_lq_core()
        # Insert 3 loads: seqnum=1, 2, 3
        dut.insert(0, seqnum=1, size=4, sq_head=0, tid=0, alloc_no=1)
        dut.sim_tick()
        dut.sim_tick()  # insert processed
        dut.insert(1, seqnum=2, size=4, sq_head=0, tid=0, alloc_no=2)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(2, seqnum=3, size=4, sq_head=0, tid=0, alloc_no=3)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq_count[0] == 3
        # Commit loads up to seqnum=2
        dut.commit_loads(tid=0, youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()
        # Entries 0 (seq=1) and 1 (seq=2) should be freed
        assert dut.state_lq[0]["valid"] is False
        assert dut.state_lq[1]["valid"] is False
        assert dut.state_lq[2]["valid"] is True
        assert dut.state_lq[2]["seqnum"] == 3
        assert dut.state_lq_count[0] == 1

    def test_commit_loads_advances_head(self):
        """commit_loads must advance state_lq_head past committed entries."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, tid=0, alloc_no=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=0, tid=0, alloc_no=2)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq_head[0] == 0
        dut.commit_loads(tid=0, youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()
        # Head should advance past seqnum=1 (index 0)
        assert dut.state_lq_head[0] == 1

    def test_commit_loads_no_entries_above_threshold(self):
        """commit_loads with youngest_seqnum=0 when head has seqnum=1
        should not pop anything (1 > 0)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, tid=0, alloc_no=1)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq_count[0] == 1
        dut.commit_loads(tid=0, youngest_seqnum=0, retire_pos=0)
        dut.sim_tick()
        assert dut.state_lq_count[0] == 1
        assert dut.state_lq[0]["valid"] is True

    def test_commit_loads_all_entries(self):
        """commit_loads with youngest_seqnum >= all seqnums empties LQ."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, tid=0, alloc_no=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=0, tid=0, alloc_no=2)
        dut.sim_tick()
        dut.sim_tick()
        dut.commit_loads(tid=0, youngest_seqnum=5, retire_pos=5)
        dut.sim_tick()
        assert dut.state_lq_count[0] == 0

    def test_commit_loads_per_thread(self):
        """commit_loads(tid=0, ...) must not affect tid=1's entries."""
        dut = make_lq_core(cfg_max_threads=2)
        dut.insert(0, seqnum=1, size=4, sq_head=0, tid=0, alloc_no=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(
            1 * dut.cfg_lq_per_thread + 0, seqnum=10, size=4, sq_head=0, tid=1, alloc_no=10
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq_count[0] == 1
        assert dut.state_lq_count[1] == 1
        # Commit only tid=0
        dut.commit_loads(tid=0, youngest_seqnum=5, retire_pos=5)
        dut.sim_tick()
        assert dut.state_lq_count[0] == 0
        # tid=1 untouched
        assert dut.state_lq_count[1] == 1
        assert dut.state_lq[dut.cfg_lq_per_thread]["seqnum"] == 10


class TestSnoopReExec:
    """ADR 0021 (C4): Snoop ReExec — on snoop_inv, re-execute in-flight loads
    whose PA overlaps the snooped cache block.

    Spec reference: LQCoreCL_SubBlock_Spec.md §3.7 (Snoop ReExec),
    LSQ_Block_Spec.md §1.7 and §5.4.

    Key behaviors:
    - Re-issue dcache_load_pa_req with EXISTING PA (NO DTLB re-trigger).
    - Committed/completed loads NOT scanned (already popped / final data).
    - TSO force-squash: once one hit found in a thread, all younger
      same-tid loads get ReExec'd (preserve TSO memory ordering).
    - LL/SC: clear reservation on is_lr match via ll_sc_clear_reservation.
    """

    def test_snoop_reexec_reissues_dcache_load_pa_req(self):
        """snoop_inv on in-flight load (PA overlaps) re-issues
        dcache_load_pa_req with the EXISTING (phys_addr, size, seqnum)."""
        dut = make_lq_core()
        fired = []

        def capture(req):
            fired.append(req)

        dut.dcache_load_pa_req.method = capture
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated -> waiting_resp (in-flight)
        assert dut.state_lq[0]["eff_addr_valid"] is True
        assert dut.state_lq[0]["completed"] is False
        fired.clear()  # discard the initial D-Cache issue from translated path
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()  # snoop ReExec fires
        assert len(fired) == 1
        assert fired[0].paddr == 0x1000  # existing phys_addr
        assert fired[0].size == 4
        # seqnum no longer carried in LoadToDCacheReq
        assert dut.state_lq[0]["possible_load_violation"] is True
        assert dut.state_lq[0]["completed"] is False
        assert dut.state_lq[0]["fsm"] == "waiting_resp"

    def test_snoop_reexec_no_dtlb_retrigger(self):
        """snoop_inv re-issues D-Cache with existing PA; DTLB is NOT
        re-triggered (phys_addr unchanged, eff_addr_valid stays True).

        Snoop invalidates the cache line, not the translation. The LQ entry
        already holds phys_addr from the prior DTLB translation."""
        dut = make_lq_core()
        fired = []

        def capture(req):
            fired.append(req)

        dut.dcache_load_pa_req.method = capture
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        fired.clear()
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()  # snoop ReExec
        # ReExec fired dcache_load_pa_req with the EXISTING PA
        assert len(fired) == 1
        assert fired[0].paddr == 0x1000  # unchanged phys_addr
        # NO DTLB re-trigger: phys_addr unchanged, eff_addr_valid still True
        assert dut.state_lq[0]["phys_addr"] == 0x1000
        assert dut.state_lq[0]["eff_addr_valid"] is True

    def test_snoop_reexec_skips_completed_loads(self):
        """snoop_inv does NOT re-issue dcache_load_pa_req for completed loads
        (Spec §3.7: committed/in-flight completed loads NOT scanned)."""
        dut = make_lq_core()
        fired = []

        def capture(req):
            fired.append(req)

        dut.dcache_load_pa_req.method = capture
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()  # completed
        assert dut.state_lq[0]["completed"] is True
        fired.clear()
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()  # snoop ReExec should skip completed
        assert len(fired) == 0  # NO re-issue

    def test_snoop_reexec_skips_non_overlapping(self):
        """snoop_inv on non-overlapping PA does NOT re-issue
        dcache_load_pa_req."""
        dut = make_lq_core()
        fired = []

        def capture(req):
            fired.append(req)

        dut.dcache_load_pa_req.method = capture
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        fired.clear()
        dut.snoop_inv(addr=0x2000)  # different cache block, no overlap
        dut.sim_tick()  # snoop ReExec should skip
        assert len(fired) == 0  # NO re-issue

    def test_snoop_reexec_tso_force_squash_younger_loads(self):
        """TSO force-squash: snoop hits older load → ALL younger same-tid
        loads get ReExec'd even if their PA doesn't overlap (Spec §3.7).

        Scenario: older load A (seq=1, PA=0x1000), younger load B (seq=2,
        PA=0x9000). Snoop at addr=0x1000 hits A. Under TSO, B is also
        ReExec'd (force_squash_per_tid latch)."""
        dut = make_lq_core()
        fired = []

        def capture(req):
            fired.append(req)

        dut.dcache_load_pa_req.method = capture
        # Insert older load A at idx=0
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # A in-flight
        # Insert younger load B at idx=1
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=1, phys_addr=0x9000)  # different cache block
        dut.sim_tick()  # B in-flight
        fired.clear()
        # Snoop hits A (PA=0x1000); TSO force-squash should also ReExec B
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()  # snoop ReExec
        # BOTH loads re-issued: A (idx=0) and B (idx=1)
        assert len(fired) == 2
        reissued_idxs = {f.idx for f in fired}
        assert reissued_idxs == {0, 1}
        # Both entries marked
        assert dut.state_lq[0]["possible_load_violation"] is True
        assert dut.state_lq[1]["possible_load_violation"] is True

    def test_snoop_reexec_clears_ll_sc_reservation_on_is_lr(self):
        """LL/SC: if matching load has is_lr flag, clear reservation via
        ll_sc_clear_reservation CallerIfcCL (Spec §3.7).

        Reservation lives on SQStoreCL; LQCoreCL signals via the
        ll_sc_clear_reservation CallerIfcCL (wiring to SQStoreCL later)."""
        dut = make_lq_core()
        ll_clears = []

        def capture_ll(addr, tid):
            ll_clears.append((addr, tid))

        dut.ll_sc_clear_reservation.method = capture_ll
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        # Mark this load as an LR (load-reserved)
        dut.state_lq[0]["is_lr"] = True
        dut.snoop_inv(addr=0x1000)
        dut.sim_tick()  # snoop ReExec
        assert len(ll_clears) == 1
        assert ll_clears[0] == (0x1000, 0)  # (snooped addr, tid=0)


class TestPartialForwardingStall:
    """C1: Partial-forwarding stall (Spec §3.6, LQCoreCL_SubBlock_Spec.md §3.2).

    When forward_query returns partial=True (a younger store partially
    overlaps the load), the load stalls internally in the LSQ (ADR 0020:
    LSQ-owns-re-execution — no IQ re-issue). The LQ entry sets stalled=True,
    stalling_store_seq=<seqnum>, clears eff_addr_valid (downstream consumers
    skip stalled entries), and sets fsm='stalled'. No dcache_load_pa_req is
    issued. The load is un-stalled when store_complete_notify(seqnum) fires
    with a matching seqnum (the stalling store has completed its D-Cache
    writeback), at which point eff_addr_valid is restored and fsm returns to
    'translated' to re-run Stage B (forward CAM) / Stage C (D-Cache req).
    """

    def test_partial_forward_sets_stalled_flag(self):
        """forward_query returns partial=True → LQ entry stalls."""
        dut = make_lq_core()
        # Mock forward_query to return (hit=False, partial=True, data=0, stalling_seq=5)
        dut.forward_query.method = lambda *a, **k: (False, True, 0, 5)
        dcache_fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm=translated → forward_query → partial stall
        assert dut.state_lq[0]["stalled"] is True
        assert dut.state_lq[0]["stalling_store_seq"] == 5
        assert dut.state_lq[0]["eff_addr_valid"] is False
        assert dut.state_lq[0]["fsm"] == "stalled"
        assert len(dcache_fired) == 0  # NO D-Cache request issued

    def test_full_forward_does_not_stall(self):
        """forward_query returns hit=True → load completes via forward, no stall."""
        dut = make_lq_core()
        dut.forward_query.method = lambda *a, **k: (True, False, 0xBEEF, 0)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        assert dut.state_lq[0]["stalled"] is False
        assert dut.state_lq[0]["completed"] is True
        assert dut.state_lq[0]["data"] == 0xBEEF
        assert dut.state_lq[0]["fsm"] == "complete"

    def test_no_forward_does_not_stall(self):
        """forward_query returns (False, False, ...) → load proceeds to D-Cache."""
        dut = make_lq_core()
        dut.forward_query.method = lambda *a, **k: (False, False, 0, 0)
        dcache_fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        assert dut.state_lq[0]["stalled"] is False
        assert dut.state_lq[0]["fsm"] == "waiting_resp"
        assert len(dcache_fired) == 1  # D-Cache request issued

    def test_store_complete_notify_unstalls_matching_load(self):
        """store_complete_notify(seqnum) un-stalls a load waiting on that seqnum.

        After un-stall, Stage B re-runs in the same cycle.  The stalling store
        has completed its writeback, so forward_query no longer returns partial
        for it — it returns no match, and the load proceeds to D-Cache."""
        dut = make_lq_core()
        call_count = [0]

        def fwd_mock(*a, **k):
            call_count[0] += 1
            if call_count[0] == 1:
                return (False, True, 0, 5)  # partial: stall
            return (False, False, 0, 0)  # no match after store completed

        dut.forward_query.method = fwd_mock
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # stall
        assert dut.state_lq[0]["stalled"] is True
        # Notify: stalling store (seqnum=5) has completed
        dut.store_complete_notify(seqnum=5)
        dut.sim_tick()  # un-stall → translated → re-run Stage B → D-Cache
        assert dut.state_lq[0]["stalled"] is False
        assert dut.state_lq[0]["eff_addr_valid"] is True
        assert dut.state_lq[0]["fsm"] == "waiting_resp"  # proceeded to D-Cache

    def test_store_complete_notify_does_not_unstall_non_matching(self):
        """store_complete_notify with non-matching seqnum does NOT un-stall."""
        dut = make_lq_core()
        dut.forward_query.method = lambda *a, **k: (False, True, 0, 5)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # stall
        # Notify with WRONG seqnum
        dut.store_complete_notify(seqnum=99)
        dut.sim_tick()
        assert dut.state_lq[0]["stalled"] is True  # still stalled
        assert dut.state_lq[0]["eff_addr_valid"] is False

    def test_unstalled_load_reruns_stage_b_forward(self):
        """After un-stall, the load re-runs Stage B (forward CAM).
        If the stalling store now fully covers the load, forward succeeds."""
        dut = make_lq_core()
        # First call (partial), second call (full hit) — simulating store
        # completion making the data available for full forward.
        call_count = [0]

        def fwd_mock(*a, **k):
            call_count[0] += 1
            if call_count[0] == 1:
                return (False, True, 0, 5)  # partial: stall
            return (True, False, 0xCAFE, 0)  # full hit after un-stall

        dut.forward_query.method = fwd_mock
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # stall (partial)
        assert dut.state_lq[0]["stalled"] is True
        # Notify: stalling store completed → un-stall → re-run Stage B → full hit
        dut.store_complete_notify(seqnum=5)
        dut.sim_tick()
        assert dut.state_lq[0]["stalled"] is False
        assert dut.state_lq[0]["completed"] is True
        assert dut.state_lq[0]["data"] == 0xCAFE
        assert dut.state_lq[0]["fsm"] == "complete"

    def test_store_complete_notify_callee_ifc_exists(self):
        """LQCoreCL has a store_complete_notify CalleeIfcCL (Spec §3.6)."""
        dut = make_lq_core()
        assert hasattr(dut, "store_complete_notify")


class TestTLBIStaleRetranslation:
    """C3: TLBI stale re-translation (Spec §3.8, §3.9,
    LQCoreCL_SubBlock_Spec.md §1.10-§1.12, §3.8, §3.9, §3.11).

    When a TLBI invalidates a translation for a tid, all in-flight LQ entries
    for that tid (eff_addr_valid=1 && !completed=1) are marked stale:
    has_stale_translation=1, eff_addr_valid=0, completed=0.  An eager
    @update_once scan re-issues DTLB translate_req with the entry's stored
    vaddr.  When the D-Cache response finally arrives (full re-execution:
    DTLB -> D-Cache -> clear), has_stale_translation is cleared.

    Key difference from C4 (snoop ReExec): C3 re-triggers DTLB (translation
    invalidated); C4 does NOT (only cache line invalidated, reuses PA).
    """

    # ----- Port/field existence -----

    def test_tlbi_inv_callee_ifc_exists(self):
        """LQCoreCL has a tlbi_inv CalleeIfcCL (Spec §1.10, ADR 0021 C3)."""
        dut = make_lq_core()
        assert hasattr(dut, "tlbi_inv")

    def test_translate_req_caller_ifc_exists(self):
        """LQCoreCL has a translate_req CallerIfcCL for re-translation
        (Spec §1.11, ADR 0021 C3)."""
        dut = make_lq_core()
        assert hasattr(dut, "translate_req")

    def test_has_stale_method_exists(self):
        """LQCoreCL has a has_stale(tid) method for sync barrier polling
        (Spec §1.12, ADR 0021 C3)."""
        dut = make_lq_core()
        assert hasattr(dut, "has_stale")

    def test_lq_entry_has_stale_translation_field(self):
        """LQ entry has has_stale_translation field (Spec §2)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert "has_stale_translation" in dut.state_lq[0]
        assert dut.state_lq[0]["has_stale_translation"] is False

    def test_lq_entry_has_vaddr_field(self):
        """LQ entry has vaddr field (prerequisite for C3 re-translation,
        Spec §2, ADR 0021 C3)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0xDEAD)
        dut.sim_tick()
        dut.sim_tick()
        assert "vaddr" in dut.state_lq[0]
        assert dut.state_lq[0]["vaddr"] == 0xDEAD

    # ----- tlbi_inv marks in-flight entries stale -----

    def test_tlbi_inv_marks_inflight_entry_stale(self):
        """tlbi_inv(tid) marks in-flight LQ entries (eff_addr_valid=1 &&
        !completed=1) for that tid as stale: has_stale_translation=1,
        eff_addr_valid=0, completed=0."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight (eff_addr_valid=True, completed=False)
        assert dut.state_lq[0]["eff_addr_valid"] is True
        assert dut.state_lq[0]["completed"] is False
        dut.tlbi_inv(tid=0)
        dut.sim_tick()  # @update_ff marks stale
        dut.sim_tick()  # state visible after flip
        assert dut.state_lq[0]["has_stale_translation"] is True
        assert dut.state_lq[0]["eff_addr_valid"] is False
        assert dut.state_lq[0]["completed"] is False

    def test_tlbi_inv_skips_completed_loads(self):
        """tlbi_inv does NOT mark already-completed loads (stale filter:
        eff_addr_valid=1 && !completed=1)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xBEEF, fault=0)
        )
        dut.sim_tick()  # completed
        assert dut.state_lq[0]["completed"] is True
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["has_stale_translation"] is False

    def test_tlbi_inv_skips_untranslated_loads(self):
        """tlbi_inv does NOT mark loads without eff_addr_valid (no PA yet,
        so no stale translation to invalidate)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["eff_addr_valid"] is False
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["has_stale_translation"] is False

    def test_tlbi_inv_is_per_thread(self):
        """tlbi_inv(tid=0) does NOT mark tid=1 entries stale."""
        dut = make_lq_core(cfg_lq_size=8, cfg_max_threads=2)
        # tid=0 in-flight
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        # tid=1 in-flight
        dut.insert(
            1 * dut.cfg_lq_per_thread + 0,
            seqnum=10,
            size=4,
            sq_head=0,
            vaddr=0x4000,
            tid=1,
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=4, phys_addr=0x5000)
        dut.sim_tick()
        # TLBI tid=0 only
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["has_stale_translation"] is True  # tid=0
        assert dut.state_lq[4]["has_stale_translation"] is False  # tid=1

    # ----- Eager re-translation scan -----

    def test_stale_entry_triggers_translate_req(self):
        """An entry with has_stale_translation=1 triggers translate_req with
        the entry's stored vaddr (eager re-translation, Spec §3.9)."""
        dut = make_lq_core()
        translate_calls = []

        def capture(tag, vaddr, tid, is_load, force_virt=False, ident=0, era=None):
            translate_calls.append((tag, vaddr, tid, is_load, ident))

        dut.translate_req.method = capture
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000, rob_idx=42)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()  # mark stale
        translate_calls.clear()
        dut.sim_tick()  # eager scan should fire translate_req
        assert len(translate_calls) == 1
        assert translate_calls[0][0] == 0  # tag = idx
        assert translate_calls[0][1] == 0x2000  # vaddr
        assert translate_calls[0][2] == 0  # tid
        assert (
            translate_calls[0][3] is True
        )  # is_load (re-translation of a load)
        assert translate_calls[0][4] == 42  # ident = entry rob_idx (identity-binding)

    def test_non_stale_entry_does_not_trigger_translate_req(self):
        """An entry without has_stale_translation does NOT trigger
        translate_req."""
        dut = make_lq_core()
        translate_calls = []
        dut.translate_req.method = lambda *a, **k: translate_calls.append(a)
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight, NOT stale
        translate_calls.clear()
        dut.sim_tick()
        assert len(translate_calls) == 0

    def test_stale_amo_lq_half_retranslates_store_typed(self):
        """C3 translate-typing (2026-11-20 cluster ruling): a stale AMO LQ
        half (is_atomic, not is_lr) re-issues its translation as the
        STORE/AMO access class (is_load=False → 15/7, W enforced), never
        as the LOAD class."""
        dut = make_lq_core()
        translate_calls = []

        def capture(tag, vaddr, tid, is_load, force_virt=False, ident=0, era=None):
            translate_calls.append((tag, vaddr, tid, is_load, ident))

        dut.translate_req.method = capture
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, vaddr=0x2000, rob_idx=42,
            is_atomic=True,
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()  # mark stale
        translate_calls.clear()
        dut.sim_tick()  # eager scan should fire translate_req
        assert len(translate_calls) == 1
        assert (
            translate_calls[0][3] is False
        ), "C3: the AMO LQ half must re-translate as STORE/AMO (is_load=False)"

    def test_stale_lr_retranslates_load_typed(self):
        """C3: a stale LR entry (is_lr) keeps the LOAD access class
        (is_load=True → 13/5) on re-translation."""
        dut = make_lq_core()
        translate_calls = []

        def capture(tag, vaddr, tid, is_load, force_virt=False, ident=0, era=None):
            translate_calls.append((tag, vaddr, tid, is_load, ident))

        dut.translate_req.method = capture
        dut.insert(
            0, seqnum=1, size=4, sq_head=0, vaddr=0x2000, rob_idx=42,
            is_lr=True,
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()  # mark stale
        translate_calls.clear()
        dut.sim_tick()  # eager scan should fire translate_req
        assert len(translate_calls) == 1
        assert (
            translate_calls[0][3] is True
        ), "C3: LR must stay load-typed (is_load=True) on re-translation"

    # ----- has_stale sync barrier -----

    def test_has_stale_returns_false_when_no_stale_entries(self):
        """has_stale(tid) returns False when no entries for tid are stale."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        assert dut.has_stale(tid=0) is False

    def test_has_stale_returns_true_when_stale_entries_exist(self):
        """has_stale(tid) returns True when at least one entry for tid is
        stale."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.has_stale(tid=0) is True

    def test_has_stale_per_thread(self):
        """has_stale(tid=0) and has_stale(tid=1) are independent."""
        dut = make_lq_core(cfg_lq_size=8, cfg_max_threads=2)
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.insert(
            1 * dut.cfg_lq_per_thread + 0,
            seqnum=10,
            size=4,
            sq_head=0,
            vaddr=0x4000,
            tid=1,
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=4, phys_addr=0x5000)
        dut.sim_tick()
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.has_stale(tid=0) is True
        assert dut.has_stale(tid=1) is False

    # ----- Stale flag cleared on D-Cache response -----

    def test_stale_flag_cleared_on_dcache_resp(self):
        """has_stale_translation is cleared when the D-Cache response arrives
        (full re-execution: DTLB -> D-Cache -> clear, Spec §3.11)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0, vaddr=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # in-flight
        dut.tlbi_inv(tid=0)
        dut.sim_tick()
        dut.sim_tick()  # marked stale
        assert dut.state_lq[0]["has_stale_translation"] is True
        # Simulate re-translation completing (set_phys_addr again) then
        # D-Cache response arriving.
        dut.set_phys_addr(idx=0, phys_addr=0x1500)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xCAFE, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["has_stale_translation"] is False
        assert dut.state_lq[0]["completed"] is True
        assert dut.state_lq[0]["data"] == 0xCAFE


class TestSplitUnalignedDCacheAccess:
    """C10: Split/unaligned D-Cache access (Spec §3.10, §3.11,
    LQCoreCL_SubBlock_Spec.md §3.10, §3.11, ADR 0021 C10).

    When a load crosses a 4KB page boundary, the parent splits it into two
    fragments (frag0 + frag1), each with its own DTLB translation.  When
    both fragments are translated (eff_addr_valid=1, fsm='translated'),
    up_once_load_translated must:
    - Skip Stage B (forward CAM) — split loads never forward (ADR 0021 C10)
    - Issue TWO dcache_load_pa_req calls: frag0 with tag=idx, frag1 with
      tag=(1<<N)|idx (ADR 0022)
    - Set fsm='waiting_split_resp'

    The dcache_resp handler routes frag1 (is_frag1 and not is_sq (ADR 0022)) to the merge
    path.  When BOTH frag0 and frag1 responses arrive, merge:
        data = frag0_data | (frag1_data << (frag0_size * 8))
    Partial fault: frag0_fault has priority (lower address).
    """

    # ----- Field existence -----

    def test_lq_entry_has_frag0_fields(self):
        """LQ entry has frag0_data, frag0_fault, frag0_received fields
        (Spec §2, ADR 0021 C10)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        for f in ("frag0_data", "frag0_fault", "frag0_received"):
            assert f in dut.state_lq[0]
        assert dut.state_lq[0]["frag0_received"] is False

    def test_lq_entry_has_frag1_fields(self):
        """LQ entry has frag1_data, frag1_fault, frag1_received fields
        (Spec §2, ADR 0021 C10)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        for f in ("frag1_data", "frag1_fault", "frag1_received"):
            assert f in dut.state_lq[0]
        assert dut.state_lq[0]["frag1_received"] is False

    # ----- Split load issues two D-Cache requests -----

    def test_split_load_issues_two_dcache_requests(self):
        """A split load (split is not None) issues TWO dcache_load_pa_req
        calls: frag0 with tag=idx, frag1 with tag=idx+(LQSize+SQSize).
        Skips forward_query (no forwarding for split, ADR 0021 C10)."""
        dut = make_lq_core()
        fwd_calls = []
        dut.forward_query.method = lambda *a, **k: fwd_calls.append(a)
        dcache_calls = []

        def capture(req):
            dcache_calls.append(req)

        dut.dcache_load_pa_req.method = capture
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # Manually set up a split entry (parent normally does this)
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        assert len(fwd_calls) == 0  # NO forward for split
        assert len(dcache_calls) == 2  # TWO D-Cache requests
        # frag0: tag=0, frag1: tag=(1<<N) (ADR 0022)
        # frag0: is_frag1=False, frag1: is_frag1=True; both have same idx
        idxs = {c.idx for c in dcache_calls}
        assert 0 in idxs
        frag1s = {c.is_frag1 for c in dcache_calls}
        assert True in frag1s
        assert False in frag1s

    def test_split_load_sets_waiting_split_resp_fsm(self):
        """A split load transitions to fsm='waiting_split_resp' after
        issuing both D-Cache requests."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        assert dut.state_lq[0]["fsm"] == "waiting_split_resp"

    def test_non_split_load_issues_single_dcache_request(self):
        """A non-split load (split is None) issues ONE dcache_load_pa_req
        (existing behavior, regression check)."""
        dut = make_lq_core()
        dut.forward_query.method = lambda *a, **k: (False, False, 0, 0)
        dcache_calls = []
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_calls.append(a)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        assert len(dcache_calls) == 1  # single D-Cache request

    # ----- Response routing and merge -----

    def test_frag0_response_stored_separately(self):
        """Frag0 D-Cache response (tag < LQSize) stores frag0_data/fault and
        sets frag0_received; does NOT complete the load (waiting for frag1)."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        # Frag0 response arrives (tag=0)
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["frag0_received"] is True
        assert dut.state_lq[0]["frag0_data"] == 0xAABB
        assert dut.state_lq[0]["completed"] is False  # still waiting frag1

    def test_frag1_response_stored_separately(self):
        """Frag1 D-Cache response (is_frag1 and not is_sq (ADR 0022)) stores frag1_data/
        fault and sets frag1_received; does NOT complete the load."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["frag1_received"] is True
        assert dut.state_lq[0]["frag1_data"] == 0xCCDD
        assert dut.state_lq[0]["completed"] is False  # still waiting frag0

    def test_both_responses_merge_and_complete(self):
        """When BOTH frag0 and frag1 responses arrive, merge:
        data = frag0_data | (frag1_data << (frag0_size * 8)).
        Load completes, execute_resp sent."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        resp_calls = []
        dut.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        # Frag0 arrives first
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["completed"] is False
        # Frag1 arrives -> merge
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["completed"] is True
        expected = 0xAABB | (0xCCDD << (4 * 8))  # 0xCCDDAABB
        assert dut.state_lq[0]["data"] == expected
        assert dut.state_lq[0]["fsm"] == "complete"
        assert len(resp_calls) == 1

    def test_merge_order_independent(self):
        """Merge works regardless of which fragment arrives first."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        # Frag1 arrives FIRST this time
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["completed"] is False
        # Frag0 arrives -> merge
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["completed"] is True
        expected = 0xAABB | (0xCCDD << (4 * 8))
        assert dut.state_lq[0]["data"] == expected

    def test_partial_fault_frag0_priority(self):
        """Partial fault: if frag0 faults, merged fault = frag0_fault
        (lower address priority, Spec §3.11)."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        resp_calls = []
        dut.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        # Frag0 faults, frag1 succeeds
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0, fault=0x10)
        )
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["completed"] is True
        # execute_resp(bundle) — frag0 fault has priority
        assert resp_calls[0][0].fault_info.fault_code == 0x10

    def test_partial_fault_frag1_when_frag0_ok(self):
        """Partial fault: if frag0 OK but frag1 faults, merged fault =
        frag1_fault."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        resp_calls = []
        dut.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=0)
        )
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0, fault=0x20)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["completed"] is True
        assert resp_calls[0][0].fault_info.fault_code == 0x20

    def test_fragment_flags_reset_after_merge(self):
        """After merge, frag0_received and frag1_received are reset to False
        so a subsequent snoop ReExec can re-issue and re-merge cleanly."""
        dut = make_lq_core()
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=8, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": 0x0FFC,
            "frag0_size": 4,
            "frag1_paddr": 0x1000,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH split fragments (the child's
        # set_phys_addr now owns the split-frag path; the entry stays
        # idle until both fragments are translated).
        dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        dut.sim_tick()  # both frags translated -> split path fires
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=0)
        )
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[0]["frag0_received"] is False
        assert dut.state_lq[0]["frag1_received"] is False


class TestSplitSnoopScan:
    """G9: Snoop scan for split loads must check BOTH frag0 and frag1 PAs.

    A snoop hitting only frag1's cache block must trigger ReExec.  The current
    implementation only checks phys_addr+size, missing frag1 overlap.
    """

    def _setup_split_load_inflight(
        self, dut, frag0_paddr=0x0FC0, frag1_paddr=0x2000
    ):
        """Helper: insert a split load and get it to waiting_split_resp."""
        dut.insert(0, seqnum=1, size=8, sq_head=0, vaddr=0x0FFC)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["split"] = {
            "frag0_paddr": frag0_paddr,
            "frag0_size": 4,
            "frag1_paddr": frag1_paddr,
            "frag1_size": 4,
        }
        # P1 class K: translate BOTH fragments (the child's set_phys_addr
        # now owns the split-frag path; entry stays idle until both done).
        dut.set_phys_addr(idx=0, phys_addr=frag0_paddr, is_frag1=False)
        dut.sim_tick()  # frag0 translated
        dut.set_phys_addr(idx=0, phys_addr=frag1_paddr, is_frag1=True)
        dut.sim_tick()  # both frags translated -> waiting_split_resp

    def test_snoop_hit_frag1_only_triggers_reexec(self):
        """Snoop at frag1's PA (not frag0's) triggers ReExec for a split load."""
        dut = make_lq_core()
        fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: fired.append(a)
        self._setup_split_load_inflight(
            dut, frag0_paddr=0x0FC0, frag1_paddr=0x2000
        )
        fired.clear()
        # Snoop at frag1's cache block (0x2000) — frag0 is at 0x0FC0 (no overlap)
        dut.snoop_inv(addr=0x2000)
        dut.sim_tick()
        assert len(fired) >= 1, "snoop hit on frag1 must trigger ReExec"

    def test_snoop_hit_frag0_only_triggers_reexec(self):
        """Snoop at frag0's PA (not frag1's) triggers ReExec for a split load."""
        dut = make_lq_core()
        fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: fired.append(a)
        self._setup_split_load_inflight(
            dut, frag0_paddr=0x0FC0, frag1_paddr=0x2000
        )
        fired.clear()
        dut.snoop_inv(addr=0x0FC0)
        dut.sim_tick()
        assert len(fired) >= 1, "snoop hit on frag0 must trigger ReExec"

    def test_snoop_no_hit_no_reexec(self):
        """Snoop at a non-overlapping address does NOT trigger ReExec."""
        dut = make_lq_core()
        fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: fired.append(a)
        self._setup_split_load_inflight(
            dut, frag0_paddr=0x0FC0, frag1_paddr=0x2000
        )
        fired.clear()
        dut.snoop_inv(addr=0x9000)  # no overlap with either fragment
        dut.sim_tick()
        assert len(fired) == 0, "snoop with no overlap must not trigger ReExec"

    def test_split_snoop_reexec_reissues_both_fragments(self):
        """Snoop ReExec for a split load re-issues BOTH frag0 and frag1
        D-Cache requests and resets frag_received flags."""
        dut = make_lq_core()
        fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: fired.append(a)
        self._setup_split_load_inflight(
            dut, frag0_paddr=0x0FC0, frag1_paddr=0x2000
        )
        fired.clear()
        dut.snoop_inv(addr=0x0FC0)
        dut.sim_tick()
        # Should re-issue both fragments
        assert (
            len(fired) == 2
        ), f"split snoop ReExec must re-issue both fragments, got {len(fired)}"
        # frag_received flags should be reset
        assert dut.state_lq[0]["frag0_received"] is False
        assert dut.state_lq[0]["frag1_received"] is False
        assert dut.state_lq[0]["fsm"] == "waiting_split_resp"


class TestDependentsUpdate:
    """C3: Dependent-loads un-stall via dependents_update CalleeIfcCL
    (Spec §1.13, §3.6, ADR 0024 D3).

    LQ entries carry a `pending_producers` counter (incremented by the parent
    at insert_load for each predicted producer store). When an SQ entry
    reaches fsm='executed', SQStoreCL broadcasts (sq_idx, dependents_bv) via
    dependents_broadcast; LQCoreCL receives it via the dependents_update
    CalleeIfcCL, AND-matches each LQ index against the bitvector, and
    decrements pending_producers on matching entries. When the counter
    reaches 0, the load un-stalls (stalled=False, fsm='translated') and
    re-runs Stage B (forward CAM) / Stage C (D-Cache req).

    Load execution is GATED in up_once_load_translated when
    pending_producers > 0: the load enters the 'stalled' FSM state and does
    NOT issue forward_query or dcache_load_pa_req until un-stalled.
    """

    def test_lq_entry_has_pending_producers_field(self):
        """LQ entry has a `pending_producers` integer field (default 0)."""
        dut = make_lq_core()
        assert "pending_producers" in dut.state_lq[0]
        assert dut.state_lq[0]["pending_producers"] == 0

    def test_dependents_update_callee_ifc_exists(self):
        """LQCoreCL exposes `dependents_update` CalleeIfcCL (Spec §1.13)."""
        dut = make_lq_core()
        assert hasattr(dut, "dependents_update")

    def test_insert_clears_pending_producers(self):
        """Insert resets pending_producers to 0 (entry reuse safety).

        A freed LQ slot may have stale pending_producers from a prior load;
        insert must clear it so the new load doesn't inherit a stale count."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # Pre-set pending_producers to non-default to test clearing on reuse
        dut.state_lq[0]["pending_producers"] = 3
        # Re-insert at the same slot (simulating reuse after commit_loads)
        dut.insert(0, seqnum=99, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_lq[0]["pending_producers"] == 0

    def test_load_gated_when_pending_producers_positive(self):
        """When pending_producers > 0, load execution is gated: no
        forward_query, no dcache_load_pa_req, fsm set to 'stalled'."""
        dut = make_lq_core()
        fwd_calls = []
        dut.forward_query.method = lambda *a, **k: fwd_calls.append(a)
        dcache_fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # Simulate parent setting pending_producers at dispatch (predicted
        # producer store in-flight). The gating will set stalled=True.
        dut.state_lq[0]["pending_producers"] = 1
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # up_once_load_translated: gating -> stalled
        assert dut.state_lq[0]["fsm"] == "stalled"
        assert dut.state_lq[0]["stalled"] is True
        assert len(fwd_calls) == 0  # NO forward_query issued
        assert len(dcache_fired) == 0  # NO D-Cache request issued

    def test_load_not_gated_when_pending_producers_zero(self):
        """When pending_producers == 0, load execution proceeds normally
        (forward_query / dcache_load_pa_req issued)."""
        dut = make_lq_core()
        fwd_calls = []
        dut.forward_query.method = lambda *a, **k: (
            fwd_calls.append(a),
            (False, False, 0, 0),
        )[1]
        dcache_fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # pending_producers stays 0 (no predicted producer)
        assert dut.state_lq[0]["pending_producers"] == 0
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # up_once_load_translated: proceeds to D-Cache
        assert dut.state_lq[0]["fsm"] == "waiting_resp"
        assert len(fwd_calls) == 1
        assert len(dcache_fired) == 1

    def test_dependents_update_decrements_pending_producers(self):
        """dependents_update(sq_idx, bv) with bit lq_idx set decrements
        pending_producers on that LQ entry."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["pending_producers"] = 2
        # Build a bitvector with bit 0 set (lq_idx=0 is dependent)
        bv = [False] * dut.cfg_lq_size
        bv[0] = True
        dut.dependents_update(sq_idx=5, dependents=bv)
        dut.sim_tick()
        assert dut.state_lq[0]["pending_producers"] == 1

    def test_dependents_update_skips_non_matching_lq_idx(self):
        """dependents_update with bit NOT set for an LQ entry does NOT
        decrement its pending_producers."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.insert(1, seqnum=2, size=4, sq_head=1)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["pending_producers"] = 1
        dut.state_lq[1]["pending_producers"] = 1
        # Bitvector with only bit 1 set — entry 0 should NOT be decremented
        bv = [False] * dut.cfg_lq_size
        bv[1] = True
        dut.dependents_update(sq_idx=5, dependents=bv)
        dut.sim_tick()
        assert dut.state_lq[0]["pending_producers"] == 1  # unchanged
        assert dut.state_lq[1]["pending_producers"] == 0  # decremented

    def test_dependents_update_does_not_decrement_below_zero(self):
        """pending_producers is guarded against going negative (defensive:
        parent should never set bit on an entry with no pending producers)."""
        dut = make_lq_core()
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        # pending_producers is 0 (default); a spurious broadcast must not
        # drive it negative.
        bv = [False] * dut.cfg_lq_size
        bv[0] = True
        dut.dependents_update(sq_idx=5, dependents=bv)
        dut.sim_tick()
        assert dut.state_lq[0]["pending_producers"] == 0  # not negative

    def test_dependents_update_unstalls_when_counter_reaches_zero(self):
        """When pending_producers reaches 0 via dependents_update, the load
        un-stalls (stalled=False, eff_addr_valid=True, fsm='translated') and
        re-runs Stage B/C in the same cycle."""
        dut = make_lq_core()
        fwd_calls = []
        dut.forward_query.method = lambda *a, **k: (
            fwd_calls.append(a),
            (False, False, 0, 0),
        )[1]
        dcache_fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["pending_producers"] = 1
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # gating -> stalled
        assert dut.state_lq[0]["fsm"] == "stalled"
        assert dut.state_lq[0]["stalled"] is True
        # Broadcast: producer store executed → un-stall
        bv = [False] * dut.cfg_lq_size
        bv[0] = True
        fwd_calls.clear()
        dut.dependents_update(sq_idx=5, dependents=bv)
        dut.sim_tick()  # un-stall → translated → re-run Stage B/C
        assert dut.state_lq[0]["pending_producers"] == 0
        assert dut.state_lq[0]["stalled"] is False
        assert dut.state_lq[0]["eff_addr_valid"] is True
        # Load re-ran Stage B (forward) then Stage C (D-Cache) in same cycle
        assert len(fwd_calls) == 1
        assert len(dcache_fired) == 1
        assert dut.state_lq[0]["fsm"] == "waiting_resp"

    def test_multiple_producers_require_multiple_broadcasts(self):
        """pending_producers=2 requires two dependents_update broadcasts to
        un-stall (multi-producer tracking)."""
        dut = make_lq_core()
        dut.forward_query.method = lambda *a, **k: (False, False, 0, 0)
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["pending_producers"] = 2
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()
        dut.sim_tick()  # gating -> stalled
        assert dut.state_lq[0]["fsm"] == "stalled"
        # First broadcast: decrements to 1, still stalled
        bv = [False] * dut.cfg_lq_size
        bv[0] = True
        dut.dependents_update(sq_idx=1, dependents=bv)
        dut.sim_tick()
        assert dut.state_lq[0]["pending_producers"] == 1
        assert dut.state_lq[0]["stalled"] is True  # still stalled
        assert dut.state_lq[0]["fsm"] == "stalled"
        # Second broadcast: decrements to 0, un-stalls
        dut.dependents_update(sq_idx=2, dependents=bv)
        dut.sim_tick()
        assert dut.state_lq[0]["pending_producers"] == 0
        assert dut.state_lq[0]["stalled"] is False
        assert dut.state_lq[0]["fsm"] == "waiting_resp"  # proceeded to D-Cache

    def test_dependents_update_passes_sq_idx_and_bitvector(self):
        """dependents_update accepts (sq_idx, dependents_bitvector) — the
        bitvector is a list of bools width cfg_lq_size (matches SQStoreCL
        dependents_broadcast payload)."""
        dut = make_lq_core(cfg_lq_size=16)
        dut.insert(0, seqnum=1, size=4, sq_head=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.state_lq[0]["pending_producers"] = 1
        bv = [False] * 16
        bv[0] = True
        # Should not raise — accepts (sq_idx:int, dependents:list[bool])
        dut.dependents_update(sq_idx=7, dependents=bv)
        dut.sim_tick()
        assert dut.state_lq[0]["pending_producers"] == 0


class TestDesignBComputeAgeKey:
    """Design B (2026-09-26, plan-set seqnum-age-key-removal §13.1/§14)
    directed tests for the RE-KEYED store->load violation scan.

    The functional age key is now the LQ entry's SQ allocation snapshot
    (`sq_snap`) compared against the scanning store's own monotone SQ
    allocation index (`store_sq_alloc`):
        load is YOUNGER than the store  <=>  sq_snap > store_sq_alloc
    replacing the retired `load.seqnum > store.seqnum` compare.

    These tests exercise the new key NON-VACUOUSLY — the ELF gate cannot
    (§12 measured the address-overlap branch as cold in the local tests), so
    this is the acceptance artifact for the key swap.
    """

    def _complete_load(self, dut, idx, seqnum, snap, pa=0x1000, pc=0x3000):
        """Insert + translate + complete one LQ entry (the same 5-tick
        sequence the other violation tests use)."""
        dut.insert(
            idx, seqnum=seqnum, size=4, sq_head=0, sq_snap=snap, pc=pc
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=idx, phys_addr=pa)
        dut.sim_tick()
        dut.dcache_resp(
            LoadDCacheResp(idx=idx, is_frag1=False, data=0xDEAD, fault=0)
        )
        dut.sim_tick()
        assert dut.state_lq[idx]["completed"] is True

    def test_oldest_younger_wins_and_older_load_excluded(self):
        """Two loads at different snapshots vs one older store:
        oldest-wins is now `min(sq_snap)`, and a load whose snapshot is BELOW
        the store's allocation index is not a candidate at all.

        Ring order is deliberately adversarial: idx0 snap=5, idx1 snap=3,
        idx2 snap=1.  With a store at allocation index 2, idx0 and idx1 are
        younger (5>2, 3>2) and idx2 is older (1<2, excluded).  Oldest-wins
        must pick idx1 (snap=3, seqnum=30) — NOT the ring-order first match
        (idx0, snap=5).

        The diagnostic seqnums are ordered consistently with the snapshots
        (50,30,10 vs store 20) so the unconditional seqnum shadow checker
        agrees (the new key, not the seqnum, selects the winner)."""
        dut = make_lq_core()
        self._complete_load(dut, 0, seqnum=50, snap=5, pc=0x3000)
        self._complete_load(dut, 1, seqnum=30, snap=3, pc=0x3100)
        self._complete_load(dut, 2, seqnum=10, snap=1, pc=0x3200)

        _fabricate_unscanned_older_store(dut)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=20,
            store_pc=0x4000,
            tid=0,
            store_sq_alloc=2,
        )
        dut.sim_tick()
        assert dut.pending_violation_detected is True
        assert dut.pending_violation_seqnum == 30, (
            "oldest-wins over sq_snap must select the snap=3 load "
            f"(got seqnum {dut.pending_violation_seqnum})"
        )

    def test_all_loads_older_than_store_no_violation(self):
        """Negative control for the age key: every overlapping load's
        snapshot is at or below the store's allocation index -> no violator
        (the retired seqnum test used `>` as well: an AMO's own paired LQ
        entry has an EQUAL snapshot and must be excluded).

        Diagnostic seqnums (21, 1 vs store 21) mirror the snapshots so the
        unconditional seqnum checker agrees."""
        dut = make_lq_core()
        self._complete_load(dut, 0, seqnum=21, snap=2, pc=0x3000)
        self._complete_load(dut, 1, seqnum=1, snap=0, pc=0x3100)
        _fabricate_unscanned_older_store(dut)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=21,
            store_pc=0x4000,
            tid=0,
            store_sq_alloc=2,
        )
        dut.sim_tick()
        assert dut.pending_violation_detected is False

    def test_committed_store_rescan_distance_beyond_sqsize(self):
        """§12 open corner — the TLBI re-scan of a COMMITTED store.

        A stale re-translation re-runs the scan with store_canwb=True at an
        allocation distance beyond SQSize (here d = 100-40 = 60 > SQSize=32),
        where the packed 6-bit HW key's half-range rule would no longer be
        exact.  The model keeps a plain monotone key, so the scan stays exact
        and must still find the younger overlapping load AND still exclude the
        older-snapshot one.  (The distance bound assert is deliberately not
        applied on this path — see the gate in lq_core_cl.py.)

        Diagnostic seqnums (100, 1 vs store 40) mirror the snapshots so the
        unconditional seqnum checker agrees."""
        dut = make_lq_core()
        self._complete_load(dut, 0, seqnum=100, snap=100, pc=0x3000)
        self._complete_load(dut, 1, seqnum=1, snap=1, pc=0x3100)
        _fabricate_unscanned_older_store(dut)
        dut.violation_check(
            store_pa=0x1000,
            store_size=4,
            lq_head=0,
            store_seqnum=40,
            store_pc=0x4000,
            tid=0,
            store_sq_alloc=40,
            store_canwb=True,
        )
        dut.sim_tick()
        assert dut.pending_violation_detected is True
        assert dut.pending_violation_seqnum == 100, (
            "the far-younger load must still win the re-scan"
        )


# ---------------------------------------------------------------------------
# Plan-set P10 (Zfh) — flh 16-bit NaN-boxing at the load-result boundary
# ---------------------------------------------------------------------------


class TestFlhNaNBox16:
    """Plan-set P10 (ADR 0036 extension to flh): 16-bit half load boxing.

    A float-dest size==2 load (flh) NaN-boxes with the 48-bit mask in
    _finalize_load_data; an int dest (lh/lhu) is never boxed.
    """

    @staticmethod
    def _run_size2_load(dest_phys_reg):
        dut = make_lq_core()
        resp_calls = []
        dut.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        dut.insert(
            0,
            seqnum=1,
            size=2,
            is_signed=False,
            dest_phys_reg=dest_phys_reg,
            sq_head=0,
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick()  # fsm -> translated
        dut.sim_tick()  # fsm -> waiting_resp
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xBC66, fault=0)
        )
        dut.sim_tick()  # fsm -> complete, lsq_execute_resp fires
        assert len(resp_calls) == 1
        return resp_calls[0][0]

    def test_flh_float_dest_nan_boxed(self):
        """flh into a float reg: resp result carries the 48-bit box.

        Spike gold (rv64uzfh-v-fcvt_w @4510): flh f10 writes
        0xffffffffffffbc66, not the raw 0xbc66.
        """
        from o3.params import O3Params as P

        bundle = self._run_size2_load(P.FlatIndexBase_Float + 8)
        assert bundle.result == 0xFFFFFFFFFFFFBC66

    def test_lh_int_dest_not_boxed(self):
        """size==2 to an INT dest (lh/lhu) is sign/zero-extended but never
        NaN-boxed (the float-dest flat-index gate)."""
        bundle = self._run_size2_load(8)
        assert bundle.result == 0xBC66

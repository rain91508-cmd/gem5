"""DTLBProbeCL tests. Spec: DTLBProbeCL_SubBlock_Spec.md"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_dtlb_probe
from o3.interfaces.types import FaultInfo
from o3.interfaces.lsq_dcache_ifc import (
    VAProbePA,
    VAProbeReq,
    VAProbeResp,
)


class TestReset:
    def test_after_reset_all_inactive(self):
        dut = make_dtlb_probe()
        for i in range(dut.cfg_max_tags):
            assert dut.state_in_flight[i]["active"] is False

    def test_after_reset_no_pending(self):
        dut = make_dtlb_probe()
        assert dut.pending_translate_reqs == []
        assert dut.pending_dtlb_resps == []
        assert dut.pending_l1_resps == []


class TestTranslateReq:
    def test_translate_req_sets_pending(self):
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        assert len(dut.pending_translate_reqs) == 1
        assert dut.pending_translate_reqs[0]["tag"] == 0
        assert dut.pending_translate_reqs[0]["vaddr"] == 0x1000

    def test_translate_req_processed_after_tick(self):
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["active"] is True
        assert dut.state_in_flight[0]["vaddr"] == 0x1000
        assert dut.state_in_flight[0]["l1_probed"] is True


class TestDTLBResp:
    def test_dtlb_hit_sets_paddr(self):
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0x2000, fault=FaultInfo(), miss=False)
        dut.sim_tick()
        assert dut.state_in_flight[0]["paddr"] == 0x2000
        assert dut.state_in_flight[0]["dtlb_done"] is True

    def test_dtlb_miss_keeps_waiting(self):
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(), miss=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["dtlb_done"] is False
        assert dut.state_in_flight[0]["active"] is True

    def test_dtlb_fault_sends_result(self):
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(fault_valid=True, fault_code=5), miss=False)
        dut.sim_tick()
        assert dut.state_in_flight[0]["fault"] == 5
        assert dut.state_in_flight[0]["result_sent"] is True


class TestL1Probe:
    def test_l1_hit_sends_result(self):
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0x2000, fault=FaultInfo(), miss=False)
        dut.sim_tick()
        dut.dcache_va_probe_resp(VAProbeResp(tag=0, hit=True, data=0xDEAD))
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_hit"] is True
        assert dut.state_in_flight[0]["l1_data"] == 0xDEAD
        assert dut.state_in_flight[0]["result_sent"] is True

    def test_l1_miss_sends_result_no_data(self):
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0x2000, fault=FaultInfo(), miss=False)
        dut.sim_tick()
        dut.dcache_va_probe_resp(VAProbeResp(tag=0, hit=False, data=0))
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_hit"] is False
        assert dut.state_in_flight[0]["result_sent"] is True


class TestVIPTCancellation:
    def test_l1_cancelled_on_dtlb_miss(self):
        """On DTLB miss, L1 probe is cancelled (ADR 0015)."""
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(), miss=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_cancelled"] is True

    def test_l1_cancelled_on_dtlb_fault(self):
        """On DTLB fault, L1 probe is cancelled (ADR 0015)."""
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(fault_valid=True, fault_code=5), miss=False)
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_cancelled"] is True

    def test_dtlb_miss_recovery_sends_translate_result_l1_hit_false(self):
        """After DTLB miss + page-walk re-response, translate_result is sent
        immediately with l1_hit=False (spec §3.4).  The speculative L1 probe
        was cancelled and must NOT be used.
        """
        dut = make_dtlb_probe()
        results = []

        def capture(tag, paddr, fault, l1_hit, l1_data):
            results.append((tag, paddr, fault, l1_hit, l1_data))

        dut.translate_result.method = capture
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        # DTLB miss — page walk starts
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(), miss=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_cancelled"] is True
        assert len(results) == 0  # no result yet
        # DTLB re-response with PA (page walk complete)
        dut.dtlb_resp(tag=0, paddr=0x4000, fault=FaultInfo(), miss=False)
        dut.sim_tick()
        # translate_result is a REGISTERED output queue (dtlb_probe_cl.py,
        # batch 5): up_process appends to pending_result_queue, @update_ff
        # (up_clear) commits to state_result_queue, and up_fire_result fires
        # translate_result from state_result_queue on the NEXT cycle.  One
        # extra sim_tick lets up_fire_result emit the registered result.
        dut.sim_tick()
        assert len(results) == 1
        # translate_result must have l1_hit=False, l1_data=0
        assert results[0][0] == 0  # tag
        assert results[0][1] == 0x4000  # paddr
        # DECISION 1 (2026-08-13): fault is a FaultInfo descriptor (was a bare
        # int).  Normalize for the legacy assertion.
        assert results[0][2].fault_code == 0  # fault
        assert (
            results[0][3] is False
        )  # l1_hit — must be False (probe cancelled)
        assert results[0][4] == 0  # l1_data

    def test_dtlb_miss_recovery_does_not_send_va_probe_pa(self):
        """After DTLB miss recovery, dcache_va_probe_pa is NOT sent — the
        speculative L1 probe was cancelled and is no longer valid (§3.4)."""
        dut = make_dtlb_probe()
        pa_calls = []

        def capture_pa(req):
            pa_calls.append((req.tag, req.paddr))

        dut.dcache_va_probe_pa.method = capture_pa
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(), miss=True)
        dut.sim_tick()
        # DTLB re-response — should NOT send dcache_va_probe_pa
        dut.dtlb_resp(tag=0, paddr=0x4000, fault=FaultInfo(), miss=False)
        dut.sim_tick()
        assert len(pa_calls) == 0  # no va_probe_pa after miss recovery

    def test_l1_response_ignored_after_cancellation(self):
        """After l1_cancelled=True, an L1 probe response with hit=True is
        ignored — l1_hit stays False, no translate_result from L1 path."""
        dut = make_dtlb_probe()
        results = []

        def capture(tag, paddr, fault, l1_hit, l1_data):
            results.append((tag, paddr, fault, l1_hit, l1_data))

        dut.translate_result.method = capture
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        # DTLB miss cancels L1 probe
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(), miss=True)
        dut.sim_tick()
        # Late L1 probe response with hit=True — must be ignored
        dut.dcache_va_probe_resp(VAProbeResp(tag=0, hit=True, data=0xDEAD))
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_hit"] is False  # not updated
        assert len(results) == 0  # no translate_result from L1 path

    def test_translate_req_resets_l1_cancelled(self):
        """A new translate_req resets l1_cancelled to False so tag reuse
        doesn't inherit stale cancellation state."""
        dut = make_dtlb_probe()
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(), miss=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_cancelled"] is True
        # Re-use tag 0 for a new translation
        dut.translate_req(tag=0, vaddr=0x2000, tid=0, is_load=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["l1_cancelled"] is False

    def test_cancel_leg_fires_on_miss_recovery(self):
        """ADR 0059 cancel leg: miss recovery completes the parked probe
        pair with dcache_va_probe_cancel(tag) — NO VAProbePA (the target
        invariant: 0 PA calls after miss recovery) and the §3.4 step-4
        translate_result(l1_hit=False) recovery path unchanged."""
        dut = make_dtlb_probe()
        pa_calls = []
        cancel_calls = []

        def capture_pa(req):
            pa_calls.append((req.tag, req.paddr))

        def capture_cancel(msg):
            cancel_calls.append(msg.tag)

        dut.dcache_va_probe_pa.method = capture_pa
        dut.dcache_va_probe_cancel.method = capture_cancel
        results = []
        dut.translate_result.method = lambda tag, paddr, fault, l1_hit, l1_data: results.append(
            (tag, paddr, fault, l1_hit, l1_data)
        )
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        # DTLB miss — page walk starts; no completion leg fires yet.
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(), miss=True)
        dut.sim_tick()
        assert cancel_calls == []  # nothing at miss time
        # Walk completes (miss-recovery arm).
        dut.dtlb_resp(tag=0, paddr=0x4000, fault=FaultInfo(), miss=False)
        dut.sim_tick()
        assert pa_calls == []  # no va_probe_pa after miss recovery
        assert cancel_calls == [0]  # exactly one cancel, keyed by tag
        dut.sim_tick()  # registered result queue drains
        assert len(results) == 1
        assert results[0][3] is False  # §3.4 step 4: l1_hit=False recovery

    def test_cancel_leg_fires_on_dtlb_fault(self):
        """ADR 0059 cancel leg: the fault arm completes the parked probe
        pair with dcache_va_probe_cancel(tag) — NO VAProbePA."""
        dut = make_dtlb_probe()
        pa_calls = []
        cancel_calls = []

        def capture_pa(req):
            pa_calls.append((req.tag, req.paddr))

        def capture_cancel(msg):
            cancel_calls.append(msg.tag)

        dut.dcache_va_probe_pa.method = capture_pa
        dut.dcache_va_probe_cancel.method = capture_cancel
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(fault_valid=True, fault_code=5), miss=False)
        dut.sim_tick()
        assert pa_calls == []  # a cancelled probe never gets a PA
        assert cancel_calls == [0]  # exactly one cancel, keyed by tag

    def test_late_real_l1_response_after_cancel_is_dropped(self):
        """A late real L1 probe response (hit=True) arriving after the
        fault-arm cancellation is still dropped: l1_hit stays False and no
        L1-path translate_result is emitted (the l1_cancelled drop path)."""
        dut = make_dtlb_probe()
        results = []

        def capture(tag, paddr, fault, l1_hit, l1_data):
            results.append((tag, paddr, fault, l1_hit, l1_data))

        dut.translate_result.method = capture
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        # DTLB fault — probe cancelled (cancel leg fires).
        dut.dtlb_resp(tag=0, paddr=0, fault=FaultInfo(fault_valid=True, fault_code=5), miss=False)
        dut.sim_tick()
        # Late real L1 probe response with hit=True — must be ignored.
        dut.dcache_va_probe_resp(VAProbeResp(tag=0, hit=True, data=0xDEAD))
        dut.sim_tick()
        dut.sim_tick()  # registered result queue drains
        assert dut.state_in_flight[0]["l1_hit"] is False  # not updated
        # Exactly one result: the fault result.  Nothing from the L1 path.
        assert len(results) == 1
        assert results[0][2].fault_code == 5
        assert results[0][3] is False


class TestInterfaces:
    def test_caller_ports_exist(self):
        dut = make_dtlb_probe()
        assert hasattr(dut, "dtlb_req")
        assert hasattr(dut, "dcache_va_probe_req")
        assert hasattr(dut, "dcache_va_probe_pa")
        assert hasattr(dut, "translate_result")

    def test_callee_ports_exist(self):
        dut = make_dtlb_probe()
        assert hasattr(dut, "translate_req")
        assert hasattr(dut, "dtlb_resp")
        assert hasattr(dut, "dcache_va_probe_resp")


class TestMultiThread:
    """Spec §2.1: DTLBProbeCL tag space accommodates MaxThreads.
    Tags remain global indices; tid stored per in-flight entry."""

    def test_construct_accepts_max_threads_param(self):
        dut = make_dtlb_probe(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        assert dut.cfg_max_threads == 2

    def test_default_max_threads_is_one_backward_compat(self):
        dut = make_dtlb_probe()
        assert dut.cfg_max_threads == 1

    def test_tag_space_accommodates_total_entries(self):
        """cfg_max_tags = 4 * max(cfg_lq_size, cfg_sq_size) — ADR 0022 bit-field
        tag scheme with 4 quadrants (LQ frag0, LQ frag1, SQ frag0, SQ frag1),
        each with max(LQSize, SQSize) indices (N = ceil(log2(max)))."""
        dut = make_dtlb_probe(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        # Tag space is 32 = 4 * max(8, 8): 4 quadrants x 8 indices each
        assert dut.cfg_max_tags == 32

    def test_tag_space_asymmetric_sizes_uses_max(self):
        """ADR 0022: cfg_max_tags = 4 * max(cfg_lq_size, cfg_sq_size) for
        asymmetric LQ/SQ sizes.  N = ceil(log2(max(LQ, SQ))) means each
        quadrant has max(LQ, SQ) possible indices, even if one queue is
        smaller.  Total = 4 * max(LQ, SQ)."""
        dut = make_dtlb_probe(cfg_lq_size=32, cfg_sq_size=16)
        # 4 * max(32, 16) = 4 * 32 = 128 (NOT 2*(32+16)=96)
        assert dut.cfg_max_tags == 128, (
            "cfg_max_tags must be 4 * max(lq, sq) for asymmetric sizes "
            "(ADR 0022 bit-field tag scheme)"
        )

    def test_translate_req_tid0_uses_tag_in_lq_partition(self):
        """tid=0 LQ entries use tags [0, lq_per_thread)."""
        dut = make_dtlb_probe(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        # tid=0 LQ entry at local_idx=0 -> global tag 0
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["active"] is True
        assert dut.state_in_flight[0]["tid"] == 0

    def test_translate_req_tid1_uses_tag_in_lq_partition(self):
        """tid=1 LQ entries use tags [lq_per_thread, 2*lq_per_thread)."""
        dut = make_dtlb_probe(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        # tid=1 LQ entry at local_idx=0 -> global tag 4 (lq_per_thread=4)
        dut.translate_req(tag=4, vaddr=0x2000, tid=1, is_load=True)
        dut.sim_tick()
        assert dut.state_in_flight[4]["active"] is True
        assert dut.state_in_flight[4]["tid"] == 1
        assert dut.state_in_flight[4]["vaddr"] == 0x2000

    def test_both_threads_independent(self):
        """Both threads can have in-flight translations without interference.
        Single-port: one translate_req per cycle (multi-port is Task 8 / ADR 0019).
        """
        dut = make_dtlb_probe(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        # Cycle 1: tid=0 translate_req
        dut.translate_req(tag=0, vaddr=0x1000, tid=0, is_load=True)
        dut.sim_tick()
        assert dut.state_in_flight[0]["active"] is True
        assert dut.state_in_flight[0]["tid"] == 0
        assert dut.state_in_flight[0]["vaddr"] == 0x1000
        # Cycle 2: tid=1 translate_req (tid=0 still in flight)
        dut.translate_req(tag=4, vaddr=0x2000, tid=1, is_load=True)
        dut.sim_tick()
        # Both in flight, no interference
        assert dut.state_in_flight[0]["active"] is True
        assert dut.state_in_flight[0]["tid"] == 0
        assert dut.state_in_flight[4]["active"] is True
        assert dut.state_in_flight[4]["tid"] == 1
        assert dut.state_in_flight[4]["vaddr"] == 0x2000


class TestADR0019Ports:
    """ADR 0019: Separate va_probe / load_pa_req / store_pa_req port groups.

    DTLBProbeCL owns the `dcache_va_probe` port group (va_probe_req,
    va_probe_pa, va_probe_resp).  The va_probe port count matches
    `DTLBPorts` (spec §7 default 5) since va_probe and DTLB are issued
    in parallel — every DTLB translation has a matching va_probe.

    Load fills (`dcache_load_pa_req`) and store writebacks
    (`dcache_store_pa_req`) live on LQCoreCL/SQStoreCL respectively,
    NOT on DTLBProbeCL.
    """

    def test_dtlb_ports_param_exists(self):
        """O3Params has DTLBPorts parameter (LSQ refactor: default 5)."""
        from o3.params import O3Params as P

        assert hasattr(P, "DTLBPorts")
        assert P.DTLBPorts == 5  # LSQ refactor: ub = LoadPorts+storeAddrPorts

    def test_dcache_va_probe_req_caller_ifc_exists(self):
        """DTLBProbeCL has dcache_va_probe_req CallerIfcCL (ADR 0019)."""
        dut = make_dtlb_probe()
        assert hasattr(dut, "dcache_va_probe_req")

    def test_dcache_va_probe_pa_caller_ifc_exists(self):
        """DTLBProbeCL has dcache_va_probe_pa CallerIfcCL (ADR 0019)."""
        dut = make_dtlb_probe()
        assert hasattr(dut, "dcache_va_probe_pa")

    def test_dcache_va_probe_resp_callee_ifc_exists(self):
        """DTLBProbeCL has dcache_va_probe_resp CalleeIfcCL (ADR 0019)."""
        dut = make_dtlb_probe()
        assert hasattr(dut, "dcache_va_probe_resp")

    def test_no_pa_req_ports_on_dtlb_probe(self):
        """DTLBProbeCL does NOT own load/store pa_req ports (ADR 0019).

        Load fills use dcache_load_pa_req (on LQCoreCL); store writebacks
        use dcache_store_pa_req (on SQStoreCL).  DTLBProbeCL only owns
        the va_probe group.
        """
        dut = make_dtlb_probe()
        assert not hasattr(dut, "dcache_load_pa_req")
        assert not hasattr(dut, "dcache_store_pa_req")
        assert not hasattr(dut, "dcache_req")
        assert not hasattr(dut, "dcache_store_write")

"""TlbiControllerCL tests. Spec: ADR 0013 — Full TLBI Controller.

TDD RED phase: all tests written before implementation. The block under
test (o3.tlbi_controller_cl.TlbiControllerCL) does not exist yet, so every
test fails at import time.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_tlbi_controller
from o3.interfaces.types import FaultInfo
from o3.interfaces.lsq_dcache_ifc import (
    LoadDCacheResp,
    VAProbeResp,
)
from pymtl3 import (
    Component,
    DefaultPassGroup,
)

# ---------------------------------------------------------------------------
# Unit tests — TlbiControllerCL in isolation (CallerIfcCLs mocked)
# ---------------------------------------------------------------------------


class TestTlbiReq:
    """Step 1-2: tlbi_req callee buffers to pending; @update_ff commits."""

    def test_tlbi_req_sets_pending(self):
        """tlbi_req(0) sets pending_tlbi_req[0]=True before any tick."""
        dut = make_tlbi_controller()
        dut.tlbi_req(0)
        assert dut.pending_tlbi_req[0] is True

    def test_tlbi_req_does_not_fire_immediately(self):
        """After tlbi_req(0), lsq_tlbi_inv is NOT called yet (still pending)."""
        dut = make_tlbi_controller()
        inv_calls = []
        dut.lsq_tlbi_inv.method = lambda *a, **k: inv_calls.append(a)
        dut.tlbi_req(0)
        assert len(inv_calls) == 0

    def test_tlbi_req_committed_in_update_ff(self):
        """tlbi_req(0) -> sim_tick -> state_tlbi_in_flight[0]=True,
        pending_tlbi_req[0]=False."""
        dut = make_tlbi_controller()
        dut.tlbi_req(0)
        dut.sim_tick()
        assert dut.state_tlbi_in_flight[0] is True
        assert dut.pending_tlbi_req[0] is False


class TestInvSent:
    """Step 3: @update_once sends lsq_tlbi_inv when in_flight and not inv_sent."""

    def test_inv_sent_after_in_flight(self):
        """tlbi_req(0) + tick -> lsq_tlbi_inv(0) called, state_inv_sent[0]=True.
        Note: state_inv_sent is committed one tick after lsq_tlbi_inv fires
        (pending_inv_sent -> @update_ff -> state_inv_sent)."""
        dut = make_tlbi_controller()
        inv_calls = []
        dut.lsq_tlbi_inv.method = lambda *a, **k: inv_calls.append(a)
        dut.tlbi_req(0)
        dut.sim_tick()  # commit in_flight, @update_once sends inv + sets pending_inv_sent
        dut.sim_tick()  # @update_ff commits pending_inv_sent -> state_inv_sent
        assert len(inv_calls) >= 1
        assert inv_calls[0][0] == 0  # tid=0
        assert dut.state_inv_sent[0] is True
        assert dut.state_tlbi_in_flight[0] is True


class TestTlbiComplete:
    """Step 4: sync_comp received -> tlbi_complete fired, state cleared."""

    def test_tlbi_complete_after_sync_comp(self):
        """Full flow: tlbi_req + inv_sent + sync_comp -> tlbi_complete(0)."""
        dut = make_tlbi_controller()
        complete_calls = []
        dut.tlbi_complete.method = lambda *a, **k: complete_calls.append(a)
        dut.tlbi_req(0)
        dut.sim_tick()  # commit in_flight + send inv
        dut.lsq_tlbi_sync_comp(0)  # LSQ reports sync complete
        dut.sim_tick()  # fire tlbi_complete
        assert len(complete_calls) >= 1
        assert complete_calls[0][0] == 0  # tid=0

    def test_state_cleared_after_complete(self):
        """After full flow, state_tlbi_in_flight[0]=False, state_inv_sent[0]=False.
        Note: state clear is committed one tick after tlbi_complete fires
        (pending_complete -> @update_ff -> state clear)."""
        dut = make_tlbi_controller()
        dut.tlbi_req(0)
        dut.sim_tick()  # commit in_flight + send inv + pending_inv_sent
        dut.lsq_tlbi_sync_comp(0)
        dut.sim_tick()  # commit inv_sent + sync_comp, fire tlbi_complete + pending_complete
        dut.sim_tick()  # @update_ff commits pending_complete -> state cleared
        assert dut.state_tlbi_in_flight[0] is False
        assert dut.state_inv_sent[0] is False

    def test_no_spurious_complete_without_sync_comp(self):
        """tlbi_req + inv_sent but NO sync_comp -> tlbi_complete NOT called,
        state remains in flight."""
        dut = make_tlbi_controller()
        complete_calls = []
        dut.tlbi_complete.method = lambda *a, **k: complete_calls.append(a)
        dut.tlbi_req(0)
        dut.sim_tick()  # in_flight + inv_sent
        dut.sim_tick()  # no sync_comp -> no complete
        dut.sim_tick()
        assert len(complete_calls) == 0
        assert dut.state_tlbi_in_flight[0] is True
        assert dut.state_inv_sent[0] is True


class TestEdgeCases:
    """Edge case coverage per ADR 0013."""

    def test_sync_comp_before_inv_sent_ignored_or_buffered(self):
        """lsq_tlbi_sync_comp(0) before tlbi_req(0) -> no tlbi_complete
        (no in-flight request)."""
        dut = make_tlbi_controller()
        complete_calls = []
        dut.tlbi_complete.method = lambda *a, **k: complete_calls.append(a)
        dut.lsq_tlbi_sync_comp(0)  # sync comp before any request
        dut.sim_tick()
        dut.sim_tick()
        assert len(complete_calls) == 0

    def test_second_tlbi_req_after_first_completes(self):
        """First TLBI completes, then a second tlbi_req(0) works end-to-end.
        Note: state transitions go through pending_* -> @update_ff -> state_*,
        so extra ticks are needed for state to be observable."""
        dut = make_tlbi_controller()
        inv_calls = []
        dut.lsq_tlbi_inv.method = lambda *a, **k: inv_calls.append(a)
        complete_calls = []
        dut.tlbi_complete.method = lambda *a, **k: complete_calls.append(a)
        # First TLBI
        dut.tlbi_req(0)
        dut.sim_tick()  # commit in_flight + send inv + pending_inv_sent
        dut.lsq_tlbi_sync_comp(0)
        dut.sim_tick()  # commit inv_sent + sync_comp, fire tlbi_complete + pending_complete
        dut.sim_tick()  # @update_ff commits pending_complete -> state cleared
        assert len(complete_calls) == 1
        assert dut.state_tlbi_in_flight[0] is False
        assert dut.state_inv_sent[0] is False
        # Second TLBI
        inv_calls.clear()
        complete_calls.clear()
        dut.tlbi_req(0)
        dut.sim_tick()  # commit in_flight + send inv + pending_inv_sent
        dut.sim_tick()  # @update_ff commits pending_inv_sent -> state_inv_sent
        assert dut.state_tlbi_in_flight[0] is True
        assert dut.state_inv_sent[0] is True
        assert len(inv_calls) >= 1
        dut.lsq_tlbi_sync_comp(0)
        dut.sim_tick()  # commit sync_comp, fire tlbi_complete + pending_complete
        dut.sim_tick()  # @update_ff commits pending_complete -> state cleared
        assert len(complete_calls) == 1


class TestMultipleTids:
    """Per-tid independence (ADR 0013: per-tid state arrays)."""

    def test_multiple_tids_independent(self):
        """tlbi_req(0) + tlbi_req(1) -> both flow independently.
        Note: state_inv_sent is committed one tick after lsq_tlbi_inv fires
        (pending_inv_sent -> @update_ff -> state_inv_sent)."""
        dut = make_tlbi_controller(cfg_max_threads=2)
        inv_calls = []
        dut.lsq_tlbi_inv.method = lambda *a, **k: inv_calls.append(a)
        dut.tlbi_req(0)
        dut.tlbi_req(1)
        dut.sim_tick()  # commit in_flight + send inv + pending_inv_sent
        dut.sim_tick()  # @update_ff commits pending_inv_sent -> state_inv_sent
        assert dut.state_tlbi_in_flight[0] is True
        assert dut.state_tlbi_in_flight[1] is True
        assert dut.state_inv_sent[0] is True
        assert dut.state_inv_sent[1] is True
        tids_called = sorted([c[0] for c in inv_calls])
        assert tids_called == [0, 1]
        # Complete tid=0 only; tid=1 stays in flight
        complete_calls = []
        dut.tlbi_complete.method = lambda *a, **k: complete_calls.append(a)
        dut.lsq_tlbi_sync_comp(0)
        dut.sim_tick()  # commit sync_comp, fire tlbi_complete + pending_complete
        dut.sim_tick()  # @update_ff commits pending_complete -> state cleared for tid=0
        assert len(complete_calls) == 1
        assert complete_calls[0][0] == 0
        assert dut.state_tlbi_in_flight[0] is False
        assert dut.state_tlbi_in_flight[1] is True  # still in flight
        assert dut.state_inv_sent[1] is True


# ---------------------------------------------------------------------------
# Integration test — real LSQ wired to the controller
# ---------------------------------------------------------------------------


def _mock_lsq_externals(lsq):
    """Mock LSQ external CallerIfcCLs that are not under test.

    forward_query is NOT mocked — it is internal //= wiring (lq_core //= sq_store).
    An empty SQ naturally returns a miss.  See LSQParent/conftest.py.
    """
    lsq.dcache_load_pa_req.method = lambda *a, **k: None
    lsq.dcache_store_pa_req.method = lambda *a, **k: None
    lsq.dcache_store_pa_req.rdy = lambda: True
    lsq.dtlb_probe.dtlb_req.method = lambda *a, **k: None
    lsq.dtlb_probe.dcache_va_probe_req.method = lambda req: None
    lsq.dtlb_probe.dcache_va_probe_pa.method = lambda req: None
    lsq.dtlb_probe.dcache_va_probe_cancel.method = lambda req: None
    lsq.lq_core.violation_signal.method = lambda *a, **k: None
    if hasattr(lsq.lq_core, "translate_req"):
        lsq.lq_core.translate_req.method = lambda *a, **k: None
    if hasattr(lsq.sq_store, "translate_req"):
        lsq.sq_store.translate_req.method = lambda *a, **k: None
    lsq.violation_signal.method = lambda *a, **k: None
    # squash_complete stub removed 2026-10-01 (port deleted, dead-interface sweep).
    # ADR 0028/0025: fu_or_lsq_done_idx and ro_inst_executed removed from LSQ.
    # W4: bc_contribution fires every cycle — mock to avoid NoneType call.
    lsq.bc_contribution.method = lambda *a, **k: None
    if hasattr(lsq.sq_store, "store_complete_notify"):
        lsq.sq_store.store_complete_notify.method = lambda *a, **k: None
    lsq.lq_core.lsq_execute_resp.method = lambda *a, **k: None
    # ADR 0033 §9 Q13 + §10: LSQ-owned fu_real_complete for LDA completion
    # and sb_setReg for LDA dest reg writes. Default no-op mocks.
    lsq.fu_real_complete.method = lambda *a, **k: None
    lsq.sb_setReg.method = lambda phys_reg: None
    # ADR 0033 §12 Speculative Wakeup: LSQ-owned fu_early_complete (L1 hit)
    # and fu_nack (L1 miss) for LDA. Default no-op mocks; tests that verify
    # these signals explicitly override them.
    lsq.fu_early_complete.method = lambda *a, **k: None
    lsq.fu_nack.method = lambda *a, **k: None


class TestIntegrationWithLSQ:
    """Integration: TlbiControllerCL wired to a real LSQParentCL (ADR 0013)."""

    def test_integration_controller_with_lsq(self):
        """Wire controller.lsq_tlbi_inv //= lsq.tlbi_inv and
        lsq.tlbi_sync_comp //= controller.lsq_tlbi_sync_comp. Insert a load,
        give it a valid PA (bypassing mocked DTLB), call controller.tlbi_req(0),
        tick until controller fires tlbi_complete(0)."""
        from o3.lsq_parent_cl import LSQParentCL
        from o3.tlbi_controller_cl import TlbiControllerCL

        # Build a parent harness that wires the two blocks together.
        class _Harness(Component):
            def construct(s):
                s.controller = TlbiControllerCL()
                s.lsq = LSQParentCL()
                # Controller -> LSQ: tlbi_inv (Caller -> Callee)
                s.lsq.tlbi_inv //= s.controller.lsq_tlbi_inv
                # LSQ -> Controller: tlbi_sync_comp (Caller -> Callee)
                s.controller.lsq_tlbi_sync_comp //= s.lsq.tlbi_sync_comp

        harness = _Harness()
        harness.apply(DefaultPassGroup())
        # Mock LSQ external interfaces BEFORE sim_reset — bc_contribution fires
        # every cycle (level signal), and sim_reset ticks the model.
        _mock_lsq_externals(harness.lsq)
        harness.sim_reset()
        lsq = harness.lsq
        ctrl = harness.controller

        # Capture controller -> Commit completion signal.
        complete_calls = []
        ctrl.tlbi_complete.method = lambda *a, **k: complete_calls.append(a)

        # 1. Insert a load and give it a valid PA.  DTLB is mocked to no-op,
        #    so bypass it by calling set_phys_addr directly (same pattern as
        #    LSQParent/test_lsq_parent_cl.py TestLLSCWiring).
        lq_idx = lsq.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        lsq.execute_load(lq_idx, vaddr=0x2000, tid=0)
        harness.sim_tick()
        harness.sim_tick()  # insert processed
        lsq.lq_core.set_phys_addr(idx=0, phys_addr=0x1000)
        harness.sim_tick()
        harness.sim_tick()  # set_phys_addr -> translated
        assert (
            lsq.lq_core.state_lq[0]["eff_addr_valid"] is True
        ), "load entry should have a valid PA before TLBI"

        # 2. Commit an SFENCE.VMA -> controller.tlbi_req(0).
        ctrl.tlbi_req(0)
        harness.sim_tick()  # controller commits in_flight + sends lsq_tlbi_inv

        # 3. The LSQ marks the load entry stale. Re-translate to clear stale.
        harness.sim_tick()  # LSQ forwards tlbi_inv, marks stale, re-translates

        # Simulate re-translation completing (DTLB hit).
        lsq.translate_result(
            tag=0, paddr=0x1500, fault=FaultInfo(), l1_hit=False, l1_data=0
        )
        harness.sim_tick()
        harness.sim_tick()  # set_phys_addr -> translated

        # D-Cache response clears the stale flag.
        lsq.lq_core.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xBEEF, fault=0)
        )
        harness.sim_tick()
        harness.sim_tick()

        # 4. Tick until the controller fires tlbi_complete(0).
        for _ in range(10):
            harness.sim_tick()
            if len(complete_calls) >= 1:
                break

        assert (
            len(complete_calls) >= 1
        ), "controller never fired tlbi_complete(0)"
        assert complete_calls[0][0] == 0  # tid=0
        # Controller state cleared after completion.
        # up_once_barrier sets pending_complete when tlbi_complete fires;
        # up_ff_commit_req clears state_* in the NEXT tick.  Add one more
        # tick to let the @update_ff commit the state clearing.
        harness.sim_tick()
        assert ctrl.state_tlbi_in_flight[0] is False
        assert ctrl.state_inv_sent[0] is False

import os, sys, types
import pymtl3
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path: sys.path.insert(0, _o3_dir)
_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module
_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces
import pytest
from pymtl3 import DefaultPassGroup
@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    from pymtl3.dsl.Component import Component
    Component.reset_test_state()
def make_lsq_parent(**kwargs):
    from o3.lsq_parent_cl import LSQParentCL
    defaults = {}
    defaults.update(kwargs)
    dut = LSQParentCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # C8: Default no-op mocks for external CallerIfcCLs that are not yet
    # wired to the parent's external ports. These are sub-block outputs
    # going to external DTLB/D-Cache/IEWControl. Tests that verify specific
    # outputs override these mocks.
    dut.dcache_load_pa_req.method = lambda *a, **k: None
    dut.dcache_store_pa_req.method = lambda *a, **k: None
    # M5 (ADR 0024 Decision 4): SQStore's up_once_writeback_stores now calls
    # dcache_store_pa_req.rdy() before sending.  Default rdy=True so existing
    # tests that don't test backpressure still fire normally.
    dut.dcache_store_pa_req.rdy = lambda: True
    dut.dtlb_probe.dtlb_req.method = lambda *a, **k: None
    dut.dtlb_probe.dcache_va_probe_req.method = lambda *a, **k: None
    dut.dtlb_probe.dcache_va_probe_pa.method = lambda *a, **k: None
    dut.lq_core.violation_signal.method = lambda *a, **k: None
    # forward_query is internal cross-component wiring (lq_core //= sq_store).
    # Do NOT mock — let the real CAM run. Empty SQ naturally returns miss;
    # tests with real stores in SQ get forwarding hits. E2E tests must use
    # real HW behavior without sub-block mock overrides.
    if hasattr(dut.lq_core, "translate_req"):
        dut.lq_core.translate_req.method = lambda *a, **k: None
    if hasattr(dut.sq_store, "translate_req"):
        dut.sq_store.translate_req.method = lambda *a, **k: None
    # violation_check is internal cross-component wiring (sq_store //= lq_core).
    # Do NOT mock — E2E tests need real violation detection flow.
    # Parent-driven external CallerIfcCLs (fired by parent's up_process)
    dut.violation_signal.method = lambda *a, **k: None
    dut.mdu_violation.method = lambda *a, **k: None
    dut.squash_complete.method = lambda *a, **k: None
    # C5: fu_or_lsq_done_idx fired by parent's up_once_fu_or_lsq_done scan.
    # Default no-op so existing tests that drive loads/stores to completion
    # don't error on the unwired CallerIfcCL.  Tests that verify the call
    # override this mock with a capture list.
    dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
    # H5: ro_inst_executed(seqnum, tid) fired alongside fu_or_lsq_done_idx
    # at every load/store completion (C5 scan + C6 squashed bypass).  Default
    # no-op so existing tests don't error on the unwired CallerIfcCL.  Tests
    # that verify the call override this mock with a capture list.
    dut.ro_inst_executed.method = lambda *a, **k: None
    if hasattr(dut.lq_core, "reschedule_to_iq"):
        dut.lq_core.reschedule_to_iq.method = lambda *a, **k: None
    # G6: dcache_resp is now a parent-level CalleeIfcCL (ADR 0023).  Its
    # method dispatches to lq_core.dcache_resp or sq_store.store_complete,
    # both of which are real sub-block methods (no mock needed here).
    # Mock the sub-block CallerIfcCLs that dcache_resp routing may trigger:
    # store_complete_notify (fired by sq_store on completion) and
    # lsq_execute_resp (fired by lq_core on load completion).
    if hasattr(dut.sq_store, "store_complete_notify"):
        dut.sq_store.store_complete_notify.method = lambda *a, **k: None
    return dut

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
    # W4: bc_contribution fires every cycle - mock before sim_reset.
    dut.bc_contribution.method = lambda *a, **kw: None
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
    # Use parent-level aliases for sub-block external outputs (lines 178-196
    # of lsq_parent_cl.py).  This keeps the gray-box criterion: tests interact
    # only with parent-level CallerIfcCL ports.
    dut.dtlb_req.method = lambda *a, **k: None
    dut.dcache_va_probe_req.method = lambda *a, **k: None
    dut.dcache_va_probe_pa.method = lambda *a, **k: None
    # forward_query is internal cross-component wiring (lq_core //= sq_store).
    # Do NOT mock — let the real CAM run. Empty SQ naturally returns miss;
    # tests with real stores in SQ get forwarding hits. E2E tests must use
    # real HW behavior without sub-block mock overrides.
    # translate_req is internal cross-component wiring (lq_core/sq_store //=
    # dtlb_probe.translate_req, lines 126/129 of lsq_parent_cl.py).  Do NOT
    # mock — let re-translation flow to DTLBProbe → dtlb_req (parent alias).
    # TLBI E2E tests depend on this internal wire being intact.
    # violation_check is internal cross-component wiring (sq_store //= lq_core).
    # Do NOT mock — E2E tests need real violation detection flow.
    # Parent-driven external CallerIfcCLs (fired by parent's up_process)
    dut.violation_signal.method = lambda *a, **k: None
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
    # G6: dcache_resp is now a parent-level CalleeIfcCL (ADR 0023).  Its
    # method dispatches to lq_core.dcache_resp or sq_store.store_complete,
    # both of which are real sub-block methods (no mock needed here).
    # store_complete_notify is internal cross-component wiring (sq_store //=
    # lq_core.store_complete_notify, line 102 of lsq_parent_cl.py).  Do NOT
    # mock — let the real CalleeIfcCL on lq_core handle it (buffers to
    # pending state, consumed by up_once_unstall_partial_forward).
    return dut

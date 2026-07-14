"""Shared test infrastructure for IEWCL parent-block tests.

Constructs the full IEWCL parent (Dispatch + IQ + 5xReadOperand +
FUPool + WriteBack + LSQ + PhysRegFile) and mocks exported CallerIfcCL
outputs so stimulus can be driven through CalleeIfcCL inputs.
"""

import os, sys, types
import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# pyisa paths for real Instruction object construction (FUPool compute)
_pyisa_dir = os.path.join(_o3_dir, "pyisa")
_pyisa_out_dir = os.path.join(_pyisa_dir, "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)
if _pyisa_out_dir not in sys.path:
    sys.path.insert(0, _pyisa_out_dir)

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


def make_iew(**kwargs):
    """Construct an IEWCL instance with mocked exported CallerIfcCL outputs.

    Returns the IEWCL instance with all sub-components wired internally.
    External CallerIfcCL outputs have no-op .method callables attached.
    """
    from o3.iew_cl import IEWCL

    dut = IEWCL(**kwargs)
    dut.apply(DefaultPassGroup())

    # W4: backward_ctrl_out is an exported CallerIfcCL that fires every
    # cycle (no guard) with the merged backward bus. Must mock BEFORE
    # sim_reset() because up_aggregate_bc fires during reset.
    dut.backward_ctrl_out.method = lambda *a, **kw: None

    dut.sim_reset()

    # Mock exported CallerIfcCL outputs (no-op) so sub-component
    # @update_once blocks that fire these ports don't error.
    # rf_write is a list-of-lists: rf_write[cls][w] is a CallerIfcCL.
    for cls_ports in dut.wb_rf_write:
        for port in cls_ports:
            port.method = lambda *a, **kw: None
    dut.wb_sb_setReg.method = lambda *a, **kw: None
    dut.wb_rob_update.method = lambda *a, **kw: None
    # R28+R29 (2026-07-13 fix): wb_mispredict CallerIfcCL was REMOVED from
    # WriteBackCL - IEWCL intercepts mispredicts via the G5
    # cfg_wb_mispredict_handler callable (set in IEWCL.construct). No stub
    # needed (port no longer exists on WriteBack).
    dut.wb_fault.method = lambda *a, **kw: None
    dut.wb_csr_write.method = lambda *a, **kw: None
    dut.iew_to_commit.method = lambda *a, **kw: None

    # FUPool CallerIfcCL output (fu_complete is wired to WriteBack internally;
    # fu_or_lsq_done_idx is not wired by IEWCL - mock to avoid NoneType call)
    dut.fu_pool.fu_or_lsq_done_idx.method = lambda *a, **kw: None

    # LSQ CallerIfcCL outputs (not exported by IEWCL but exist on LSQ)
    dut.lsq.fu_or_lsq_done_idx.method = lambda *a, **kw: None
    dut.lsq.ro_inst_executed.method = lambda *a, **kw: None
    dut.lsq.squash_complete.method = lambda *a, **kw: None
    dut.lsq.tlbi_sync_comp.method = lambda *a, **kw: None
    # ADR 0028: violation_signal is exposed on LSQ parent but not wired by
    # IEWCL (IEW intercepts via pending_violation_commit instead). Mock to
    # avoid NoneType call when LQCoreCL.up_process fires it on violation
    # detection.
    dut.lsq.violation_signal.method = lambda *a, **kw: None

    # LSQ D-Cache/DTLB CallerIfcCL outputs (exported by IEWCL as aliases)
    dut.lsq_dcache_load_pa_req.method = lambda *a, **kw: None
    dut.lsq_dcache_store_pa_req.method = lambda *a, **kw: None
    dut.lsq_dcache_store_pa_req.rdy = lambda: True
    dut.lsq_dtlb_req.method = lambda *a, **kw: None
    dut.lsq_dcache_va_probe_req.method = lambda *a, **kw: None
    dut.lsq_dcache_va_probe_pa.method = lambda *a, **kw: None
    # lsq_execute_resp is internal (LSQ //= WriteBack) - do NOT mock.

    return dut

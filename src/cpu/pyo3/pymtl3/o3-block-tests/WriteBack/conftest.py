"""Shared test infrastructure for WriteBackCL component tests."""

import os
import sys
import types

import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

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
    """Reset PyMTL3 global state between tests.

    Uses PYMTL3_SEED env var for random seed control:
    - PYMTL3_SEED=N: random.seed(N) for deterministic schedule
    - PYMTL3_SEED not set: random.seed() for truly random schedule (default)
    """
    import os
    import random

    from pymtl3.dsl.Component import Component

    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()  # linecache + GC + random.seed(42)

    seed = os.environ.get("PYMTL3_SEED")
    if seed is not None and seed != "":
        random.seed(int(seed))
    else:
        random.seed()  # reseed from system entropy (truly random)


def make_write_back(**kwargs):
    from o3.write_back_cl import WriteBackCL, WriteBackCfg

    # The IEW interception channels are caller ports on the DUT; the
    # fixture keeps accepting them as handler callables and wires
    # them onto the ports below (the Pitfall 4 .method idiom).
    handlers = {
        name: kwargs.pop(name, None)
        for name in (
            "cfg_wb_mispredict_handler",
            "cfg_wb_resolve_handler",
            "cfg_wb_report_query",
        )
    }
    defaults = {}
    defaults.update(kwargs)
    dut = WriteBackCL(cfg=WriteBackCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    # Per Pitfall 4: CallerIfcCL uses .method = mock (replaces CallerPort).
    # WB-NEW-2-13: mocks accept individual params (hard constraint).
    # ADR 0033 §15: wb_wake_destreg CallerIfcCL REMOVED — wakeup is now
    # driven by FUPool/LSQ fu_real_complete (fired at issue, not at WB).
    # ADR 0010: rf_write is per-class per-port 2D list.
    for cls_ports in dut.rf_write:
        for port in cls_ports:
            port.method = lambda phys_reg, data: None
    # ADR 0033 §10 Primary path: sb_setReg CallerIfcCL REMOVED from
    # WriteBack — FU/LSQ now fires sb_setReg directly. No mock needed.
    # The IEW interception channels (mispredict / resolve / report
    # query) are caller ports, wired in the composed core by IEWCL to
    # its own callee interfaces.  Unit tests that need to verify
    # mispredict behavior pass their own handler via
    # make_write_back(cfg_wb_mispredict_handler=...), which lands on
    # the port below.  Default (unwired) silently drops the event --
    # fine for tests that don't exercise mispredict.
    if handlers["cfg_wb_mispredict_handler"] is not None:
        dut.wb_mispredict_handler.method = handlers[
            "cfg_wb_mispredict_handler"
        ]
        dut.wb_mispredict_handler.rdy.method = lambda: True
    if handlers["cfg_wb_resolve_handler"] is not None:
        dut.wb_resolve_handler.method = handlers["cfg_wb_resolve_handler"]
        dut.wb_resolve_handler.rdy.method = lambda: True
    if handlers["cfg_wb_report_query"] is not None:
        dut.wb_report_query.method = handlers["cfg_wb_report_query"]
        dut.wb_report_query.rdy.method = lambda: True

    dut.wb_fault.method = lambda seqnum, tid, fault_type: None
    dut.wb_rob_update.method = lambda *a: None  # 9 individual params
    dut.wb_csr_write.method = lambda *a, **kw: None  # WB-G4 (ADR 0011: 3 args)
    # G3: alias ro_inst_issued → ro_inst_issued_int for backward compat
    dut.ro_inst_issued = dut.ro_inst_issued_int
    return dut


def capture_rf_write(dut):
    """Capture all rf_write calls (all classes, all ports) into a list.

    ADR 0010: rf_write is a 2D list rf_write[cls][w]. This helper mocks
    every port to append its (phys_reg, data) pair to a single list,
    preserving FIFO order within each cycle (crossbar processes slots
    in order).

    WB-NEW-2: captures individual params and repackages as a tuple for
    assertion compatibility with existing tests.
    """
    calls = []
    for cls_ports in dut.rf_write:
        for p in cls_ports:
            p.method = lambda phys_reg, data: calls.append((phys_reg, data))
    return calls

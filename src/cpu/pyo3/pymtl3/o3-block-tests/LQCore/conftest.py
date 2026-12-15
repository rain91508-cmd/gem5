"""Shared test infrastructure for LQCoreCL tests."""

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


def make_lq_core(**kwargs):
    from o3.lq_core_cl import LQCoreCL, LQCoreCfg

    defaults = {}
    defaults.update(kwargs)
    dut = LQCoreCL(cfg=LQCoreCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # C9: unconnected CallerIfcCLs raise TypeError when called.
    # Install default no-op mocks so standalone sub-block tests run without
    # wiring up the full o3 pipeline.  Tests that need to inspect calls
    # override these .method attributes after make_lq_core() returns.
    dut.lsq_execute_resp.method = lambda *a, **k: None
    dut.dcache_load_pa_req.method = lambda *a, **k: None
    dut.violation_signal.method = lambda *a, **k: None
    dut.forward_query.method = lambda *a, **k: None
    # ADR 0021 (C4): LL/SC reservation clear CallerIfcCL mock (Spec §3.7).
    if hasattr(dut, "ll_sc_clear_reservation"):
        dut.ll_sc_clear_reservation.method = lambda *a, **k: None
    # C3: translate_req CallerIfcCL mock (Spec §1.11, ADR 0021 C3).
    if hasattr(dut, "translate_req"):
        dut.translate_req.method = lambda *a, **k: None
    # ADR 0033 §9 Q13 + §10: fu_real_complete CallerIfcCL mock — fired at
    # D-Cache response, split-merge, and forward-hit LDA completion sites.
    if hasattr(dut, "fu_real_complete"):
        dut.fu_real_complete.method = lambda *a, **k: None
    # ADR 0033 §10 Primary path: sb_setReg CallerIfcCL mock — fired at
    # every LDA completion site (lockstep with fu_real_complete at cycle N).
    if hasattr(dut, "sb_setReg"):
        dut.sb_setReg.method = lambda *a, **k: None
    # ADR 0033 §12 Q15: fu_early_complete CallerIfcCL mock — fired by L1
    # speculation shift register pop (T_issue + L1_HIT_LAT - ISS_LAT).
    if hasattr(dut, "fu_early_complete"):
        dut.fu_early_complete.method = lambda *a, **k: None
    # ADR 0033 §12: fu_nack CallerIfcCL mock — fired at L1 miss.
    if hasattr(dut, "fu_nack"):
        dut.fu_nack.method = lambda *a, **k: None
    return dut

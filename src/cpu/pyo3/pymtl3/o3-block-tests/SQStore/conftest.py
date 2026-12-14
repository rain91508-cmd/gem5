"""Shared test infrastructure for SQStoreCL tests."""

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


def make_sq_store(**kwargs):
    from o3.sq_store_cl import SQStoreCL, SQStoreCfg

    defaults = {}
    defaults.update(kwargs)
    dut = SQStoreCL(cfg=SQStoreCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # C9 fix: unconnected CallerIfcCLs raise TypeError when called.
    # Install default no-op mocks so tests that don't care about these
    # outputs still run; tests that DO care override `.method` themselves.
    dut.violation_check.method = lambda *a, **k: None
    dut.dcache_store_pa_req.method = lambda *a, **k: None
    # P1 class M: store execute_resp scan moved into SQStoreCL
    # (up_once_waiting_data_to_executed fires lsq_execute_resp for every
    # executed store).  Mock the output so standalone tests run; tests that
    # assert on the fires override .method themselves.
    dut.lsq_execute_resp.method = lambda *a, **k: None
    # CL-3 fix (2026-11-28): the SC-failure fast-complete now fires
    # fu_real_complete regardless of dest_valid (it is the failed SC's
    # ROB-completion carrier); mock it (and sb_setReg) like the other
    # outputs above so standalone tests run.
    if hasattr(dut, "fu_real_complete"):
        dut.fu_real_complete.method = lambda *a, **k: None
    if hasattr(dut, "sb_setReg"):
        dut.sb_setReg.method = lambda *a, **k: None
    # M5 (ADR 0024 Decision 4): up_once_writeback_stores now calls
    # dcache_store_pa_req.rdy() before sending.  Default rdy=True so
    # existing tests that don't test backpressure still fire normally.
    # Tests that DO test backpressure override .rdy themselves.
    dut.dcache_store_pa_req.rdy = lambda: True
    # C1: store_complete_notify CallerIfcCL mock (Spec §3.6).
    if hasattr(dut, "store_complete_notify"):
        dut.store_complete_notify.method = lambda *a, **k: None
    # C3: translate_req CallerIfcCL mock (Spec §1.11, ADR 0021 C3).
    if hasattr(dut, "translate_req"):
        dut.translate_req.method = lambda *a, **k: None
    # C3: dependents_broadcast CallerIfcCL mock (Spec §1.13, ADR 0024 D3).
    if hasattr(dut, "dependents_broadcast"):
        dut.dependents_broadcast.method = lambda *a, **k: None
    # ADR 0024 D5 REVERSAL: clear_lfst CallerIfcCL mock (Spec §3.3).
    # Fires (ssid, sq_idx) to StoreSetCL.clear_lfst when fsm='translated'.
    # Replaces the removed store_executed → issue_store wiring (populate now
    # happens at dispatch, not at fsm='executed').
    if hasattr(dut, "clear_lfst"):
        dut.clear_lfst.method = lambda *a, **k: None
    # Design B (2026-09-26, plan §14): oldest_unscanned_update CallerIfcCL
    # mock — fires (tid, alloc_idx) to LQCoreCL whenever the per-thread
    # sq_oldest_unscanned changes.  Replaces the retired Revision-6b
    # clear_youngest_pointer mock.
    if hasattr(dut, "oldest_unscanned_update"):
        dut.oldest_unscanned_update.method = lambda *a, **k: None
    return dut

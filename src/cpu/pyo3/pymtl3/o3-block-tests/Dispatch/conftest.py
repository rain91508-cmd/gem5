"""Shared test infrastructure for DispatchCL tests (2026-07-09)."""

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


def make_dispatch(**kwargs):
    from o3.dispatch_cl import DispatchCL, DispatchCfg

    defaults = {}
    defaults.update(kwargs)
    dut = DispatchCL(cfg=DispatchCfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    # W4: bc_contribution fires every cycle - mock before sim_reset.
    dut.bc_contribution.method = lambda *a, **kw: None
    dut.sim_reset()
    # Mock CallerIfcCL outputs.
    # ADR 0033 §2: iq_dispatch is batched (List[IQDispatchReq] -> List[int]).
    # Default returns local_idx=0 for each req in the batch.
    dut.iq_dispatch.method = lambda reqs: [0] * len(reqs)
    dut.iq_dispatch.rdy = lambda: True
    dut.lsq_insert_load.method = lambda *a, **k: 0  # returns lq_idx
    dut.lsq_insert_load.rdy = lambda: True
    dut.lsq_insert_store.method = lambda *a, **k: 0  # returns sq_idx
    dut.lsq_insert_store.rdy = lambda: True
    # ADR 0033 §2 (2026-07-19 grill resolution): sb_get_producer returns
    # (ready, producer_id) tuple. ready=True means 'no producer to wait
    # for' (Dispatch skips this src reg); ready=False means producer_id
    # is meaningful (0..63, all valid — no sentinel collision with
    # global_id=0 which is IntIQ slot 0).
    # Default mock: ready=True (no producer recorded) preserves the
    # original 'no producer' semantics.
    dut.sb_set_producer.method = lambda flat_index, producer_global_id: None
    dut.sb_set_producer.rdy = lambda: True
    dut.sb_get_producer.method = lambda flat_index: (True, 0)
    dut.sb_get_producer.rdy = lambda: True
    dut.iq_set_dependency.method = (
        lambda producer_global_id, consumer_global_id: None
    )
    dut.iq_set_dependency.rdy = lambda: True
    # Backref replacement (Route A): the per-cluster free-count
    # capacity check now runs through the iq_free_count_*
    # CallerIfcCL ports in standalone tests too (it was skipped
    # while _iq_parent_ref was None). Mock an effectively
    # unbounded count so standalone batch decisions are
    # unchanged (capacity never blocks).
    for _fc in (
        dut.iq_free_count_int,
        dut.iq_free_count_float,
        dut.iq_free_count_branch,
        dut.iq_free_count_vector,
        dut.iq_free_count_mem,
    ):
        _fc.method = lambda: 1 << 30
        _fc.rdy = lambda: True
    return dut

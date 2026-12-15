"""Shared test infrastructure for ReadOperandMemCL tests.

Tests the STA/STD/LDA routing override (ADR 0027):
  - STD → LSQ execute_store_data (G5 plain callable)
  - STA/LDA → FUPool fu_operand
"""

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


def make_read_operand_mem(**kwargs):
    """Construct a ReadOperandMemCL instance with mocked outputs.

    Captures lsq_execute_store_data and fu_operand calls for testing.
    """
    from o3.read_operand_mem_cl import ReadOperandMemCL, ReadOperandCfg

    # Default LSQ capture: the execute_store_data port's method
    lsq_calls = []

    def _default_lsq_execute_store_data(sq_idx, data, tid):
        lsq_calls.append(
            {
                "sq_idx": sq_idx,
                "data": data,
                "tid": tid,
            }
        )

    defaults = {}
    defaults.update(kwargs)
    lsq_handler = defaults.pop(
        "cfg_lsq_execute_store_data", _default_lsq_execute_store_data
    )
    dut = ReadOperandMemCL(cfg=ReadOperandCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs
    dut.execute_store_data.method = lsq_handler
    dut.execute_store_data.rdy.method = lambda: True
    dut.fu_operand.method = lambda req: None
    dut.ro_inst_issued.method = lambda tid: None
    dut.direct_complete.method = lambda bundle: None
    dut.csr_read.method = lambda *args: 0
    dut.read_triggers.method = lambda *args: None
    dut.completion_done.method = lambda *args: None
    # ADR 0033 §10 Primary path: bypass_query default miss → fall through
    # to rf_read. Tests that verify bypass behavior override this mock.
    dut.bypass_query.method = lambda phys_reg: (False, 0)
    # Expose capture list for tests
    dut._test_lsq_calls = lsq_calls
    return dut

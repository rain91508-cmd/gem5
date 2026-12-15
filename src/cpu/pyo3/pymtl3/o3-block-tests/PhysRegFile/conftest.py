"""Shared test infrastructure for PhysRegFileCL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Spec reference: PhysRegFile_Block_Spec.md
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------
import pymtl3

# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
# ---------------------------------------------------------------------------
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules so that
#         o3/__init__.py (which imports the full pipeline) is bypassed,
#         while still allowing `from o3.phys_reg_file_cl import PhysRegFileCL`
#         and `from o3.interfaces.types import ...`.
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Inter-test state cleanup
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_phys_reg_file(**kwargs):
    """Construct a PhysRegFileCL instance with default parameters using real pymtl3.

    Applies DefaultPassGroup(), then calls sim_reset().
    Returns the PhysRegFileCL object ready for testing.

    Spec reference: PhysRegFile_Block_Spec.md §1, §7.
    """
    from o3.phys_reg_file_cl import PhysRegFileCL, PhysRegFileCfg

    defaults = {}
    defaults.update(kwargs)
    dut = PhysRegFileCL(cfg=PhysRegFileCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut

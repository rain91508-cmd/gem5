"""Shared test infrastructure for Decode CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy:
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' package module to prevent o3/__init__.py
     from importing the full pipeline (O3CoreCL)
"""

import os
import sys
import types

import pymtl3

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST — must be in sys.modules before any
#         local path manipulation so that `from pymtl3 import *` inside
#         o3 CL files resolves to the real package.
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports.
#         Since pymtl3 is already in sys.modules, `from pymtl3 import *`
#         inside o3 CL files will use the real package, not the local
#         directory.
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules to
#         prevent o3/__init__.py from importing O3CoreCL (which triggers
#         the full pipeline import chain). The __path__ attribute allows
#         Python to find sub-modules like o3.decode_cl.
# ---------------------------------------------------------------------------

_o3_path = os.path.join(_o3_dir, "o3")
if "o3" in sys.modules:
    _existing = sys.modules["o3"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_path]:
        _existing.__path__ = [_o3_path]
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3":
        _existing.__package__ = "o3"
else:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [_o3_path]
    _o3_module.__package__ = "o3"
    sys.modules["o3"] = _o3_module

_o3_interfaces_path = os.path.join(_o3_dir, "o3", "interfaces")
if "o3.interfaces" in sys.modules:
    _existing = sys.modules["o3.interfaces"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_interfaces_path]:
        _existing.__path__ = [_o3_interfaces_path]
    if (
        not hasattr(_existing, "__package__")
        or _existing.__package__ != "o3.interfaces"
    ):
        _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
    _o3_interfaces.__package__ = "o3.interfaces"
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup

# ---------------------------------------------------------------------------
# Prevent global state leakage between tests (Pitfall 5)
# Clears linecache, reseeds random, and collects stale greenlet references.
# Without this, tests that pass in isolation may fail when run in the suite.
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


def make_decode(**kwargs):
    """Create a DecodeCL DUT with real pymtl3 simulation setup."""
    from o3.decode_cl import DecodeCL

    # Translate short parameter names (used in tests) to cfg_ prefixed names
    param_map = {
        "decode_width": "cfg_decode_width",
        "max_threads": "cfg_max_threads",
        "preload_buf_size": "cfg_preload_buf_size",
        "decode_rename_buf_size": "cfg_decode_rename_buf_size",
        "rename_width": "cfg_rename_width",
    }
    translated = {}
    for k, v in kwargs.items():
        translated[param_map.get(k, k)] = v

    defaults = {
        "cfg_decode_width": 8,
        "cfg_max_threads": 1,
        "cfg_preload_buf_size": 16,
        "cfg_decode_rename_buf_size": 16,
        "cfg_rename_width": 8,
    }
    defaults.update(translated)
    from o3.decode_cl import DecodeCfg
    decode = DecodeCL(cfg=DecodeCfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in defaults.items()}))
    decode.apply(DefaultPassGroup())
    decode.sim_reset()
    return decode

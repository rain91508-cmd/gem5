"""Shared test infrastructure for StorageManager component tests.

Provides make_storage_manager() factory that returns a fully-elaborated
StorageManagerCL with sim_reset()/sim_tick() available.

Spec reference: Frontend_Block_Spec.md Section 2.2
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Ensure real pymtl3 is available
# ---------------------------------------------------------------------------

import pymtl3
from pymtl3 import DefaultPassGroup

# ---------------------------------------------------------------------------
# Step 2: Setup import path for o3.* imports
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

if "o3" not in sys.modules:
    _mock_o3 = types.ModuleType("o3")
    _mock_o3.__path__ = [os.path.join(_o3_dir, "o3")]
    _mock_o3.__package__ = "o3"
    sys.modules["o3"] = _mock_o3

# ---------------------------------------------------------------------------
# Step 3: Factory function — creates an elaborated StorageManagerCL
# ---------------------------------------------------------------------------

from o3.storage_manager_cl import StorageManagerCL

def make_storage_manager(**kwargs):
    """Create a fully-elaborated StorageManagerCL with sim_reset/sim_tick."""
    sm = StorageManagerCL(**kwargs)
    sm.apply(DefaultPassGroup())
    sm.sim_reset()
    return sm

import pytest
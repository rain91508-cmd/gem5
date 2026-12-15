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

from o3.storage_manager_cl import (
    StorageManagerCfg,
    StorageManagerCL,
)

def make_storage_manager(**kwargs):
    """Create a fully-elaborated StorageManagerCL with sim_reset/sim_tick.

    Translates short parameter names (used in tests) to
    StorageManagerCfg field names (bundle program); entry_factory
    stays the flat cfg_entry_factory construct parameter.
    """
    field_map = {
        "depth": "depth",
        "num_threads": "num_threads",
        "max_allocs_per_cycle": "max_allocs_per_cycle",
        "max_inserts_per_cycle": "max_inserts_per_cycle",
        "max_squashes_per_cycle": "max_squashes_per_cycle",
        "max_releases_per_cycle": "max_releases_per_cycle",
        "max_pops_per_cycle": "max_pops_per_cycle",
        "max_clears_per_cycle": "max_clears_per_cycle",
        "max_resets_per_cycle": "max_resets_per_cycle",
        "support_squash_at_idx": "support_squash_at_idx",
        "enable_peek_port": "enable_peek_port",
        "max_peek_advances": "max_peek_advances",
        "max_write_entries_per_cycle": "max_write_entries_per_cycle",
        "pair_tag": "pair_tag",
    }
    fields = {}
    factory = None
    have_factory = False
    for k, v in kwargs.items():
        if k == "entry_factory":
            factory = v
            have_factory = True
        else:
            fields[field_map.get(k, k)] = v
    if have_factory:
        sm = StorageManagerCL(StorageManagerCfg(**fields),
                              cfg_entry_factory=factory)
    else:
        sm = StorageManagerCL(StorageManagerCfg(**fields))
    sm.apply(DefaultPassGroup())
    sm.sim_reset()
    return sm

import pytest

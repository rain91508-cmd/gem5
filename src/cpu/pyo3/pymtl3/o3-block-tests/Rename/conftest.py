"""Shared test infrastructure for Rename CL component tests.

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
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules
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
# Factory functions
# ---------------------------------------------------------------------------


def make_free_list(**kwargs):
    """Create a FreeListCL DUT with real pymtl3 simulation setup.

    Accepts short parameter names and translates to cfg_ prefixed names.
    Default config uses small phys reg counts for faster testing.
    """
    from o3.free_list_cl import FreeListCL, FreeListCfg

    param_map = {
        "num_phys_regs_per_class": "cfg_num_phys_regs_per_class",
        "max_threads": "cfg_max_threads",
        "alloc_width": "cfg_alloc_width",
    }
    translated = {}
    for k, v in kwargs.items():
        translated[param_map.get(k, k)] = v

    defaults = {
        "cfg_num_phys_regs_per_class": [16, 16, 8, 8, 4, 2, 0, 8],
        "cfg_max_threads": 1,
        "cfg_alloc_width": 16,
    }
    defaults.update(translated)
    fl = FreeListCL(cfg=FreeListCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    fl.apply(DefaultPassGroup())
    fl.sim_reset()
    return fl


def make_rename_map(**kwargs):
    """Create a RenameMapCL DUT with real pymtl3 simulation setup."""
    from o3.rename_map_cl import RenameMapCL, RenameMapCfg

    param_map = {
        "num_phys_regs_per_class": "cfg_num_phys_regs_per_class",
        "num_arch_regs_per_class": "cfg_num_arch_regs_per_class",
        "max_threads": "cfg_max_threads",
        "num_checkpoints": "cfg_num_checkpoints",
    }
    translated = {}
    for k, v in kwargs.items():
        translated[param_map.get(k, k)] = v

    defaults = {
        "cfg_num_phys_regs_per_class": [16, 16, 8, 8, 4, 2, 0, 8],
        "cfg_num_arch_regs_per_class": [8, 8, 4, 4, 2, 1, 0, 1],
        "cfg_max_threads": 1,
        "cfg_num_checkpoints": 8,
    }
    defaults.update(translated)
    rmap = RenameMapCL(cfg=RenameMapCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    rmap.apply(DefaultPassGroup())
    rmap.sim_reset()
    return rmap


def make_rename(**kwargs):
    """Create a RenameCL DUT with real pymtl3 simulation setup."""
    from o3.rename_cl import RenameCL, RenameCfg

    param_map = {
        "rename_width": "cfg_rename_width",
        "max_threads": "cfg_max_threads",
        "num_phys_regs_per_class": "cfg_num_phys_regs_per_class",
        "num_arch_regs_per_class": "cfg_num_arch_regs_per_class",
    }
    translated = {}
    for k, v in kwargs.items():
        translated[param_map.get(k, k)] = v

    defaults = {
        "cfg_rename_width": 8,
        "cfg_max_threads": 1,
        "cfg_num_phys_regs_per_class": [16, 16, 8, 8, 4, 2, 0, 8],
        "cfg_num_arch_regs_per_class": [8, 8, 4, 4, 2, 1, 0, 1],
    }
    defaults.update(translated)
    rename = RenameCL(cfg=RenameCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    rename.apply(DefaultPassGroup())
    rename.sim_reset()
    return rename


# ---------------------------------------------------------------------------
# Helper: create allocation request
# ---------------------------------------------------------------------------


def make_alloc_req(valid_list, class_list):
    """Create a RenameFreeListReq for allocation.

    Args:
        valid_list: list of bools for each slot's valid flag
        class_list: list of ints for each slot's register class
    """
    from o3.interfaces.rename_freelist_ifc import RenameFreeListReq

    N = 16  # MaxWidth * MaxDestRegs
    req = RenameFreeListReq()
    for i in range(min(len(valid_list), N)):
        req.fl_alloc_req_valid[i] = valid_list[i]
        req.fl_alloc_req_reg_class[i] = class_list[i]
    return req


def make_free_req(valid_list, phys_reg_list):
    """Create a CommitFreeListReq for reclamation.

    Args:
        valid_list: list of bools for each slot's valid flag
        phys_reg_list: list of PhysRegId for each slot
    """
    from o3.interfaces.commit_freelist_ifc import CommitFreeListReq
    from o3.interfaces.types import PhysRegId

    N = 16
    req = CommitFreeListReq()
    for i in range(min(len(valid_list), N)):
        req.cmt_fl_free_req_valid[i] = valid_list[i]
        req.cmt_fl_free_phys_reg[i] = phys_reg_list[i]
    return req


def make_phys_reg(reg_class, index):
    """Create a PhysRegId with flat_index computed."""
    from o3.interfaces.types import PhysRegId

    # Compute flat_index based on default phys reg counts
    offsets = [0, 16, 32, 40, 48, 52, 54]
    flat = offsets[reg_class] + index if reg_class < 7 else index
    return PhysRegId(reg_class=reg_class, index=index, flat_index=flat)

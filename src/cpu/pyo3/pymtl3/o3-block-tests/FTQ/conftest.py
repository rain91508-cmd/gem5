"""Shared test infrastructure for FTQ CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().
"""

import os
import sys
import types

# Step 1: Import real pymtl3 FIRST
import pymtl3

# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules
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

from o3.ftq_cl import FTQCL
# Import interface types needed by factory helpers
from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq
from o3.interfaces.ftq_pop_head_ifc import PopHeadReq
from o3.interfaces.ftq_read_head_ifc import ReadHeadReq

# ---------------------------------------------------------------------------
# FTQ-specific factory helpers
# ---------------------------------------------------------------------------


def make_ftq(**kwargs):
    """Create an FTQCL DUT with real pymtl3 simulation setup."""
    defaults = dict(ftq_entries=8, max_threads=1)
    defaults.update(kwargs)
    ftq = FTQCL(**defaults)
    ftq.apply(DefaultPassGroup())
    ftq.sim_reset()
    return ftq


def make_ftq_insert_req(**kwargs):
    """Create a FTQInsertReq with default values.

    Note: bpu_history_valid is implicit True at insertion (Section 2.1).
    Note: branch_type is omitted per spec Section 9.3.
    """
    return FTQInsertReq(**kwargs)


def make_pop_head_req(**kwargs):
    """Create a PopHeadReq with default values."""
    return PopHeadReq(**kwargs)


def make_read_head_req(**kwargs):
    """Create a ReadHeadReq with default values."""
    return ReadHeadReq(**kwargs)

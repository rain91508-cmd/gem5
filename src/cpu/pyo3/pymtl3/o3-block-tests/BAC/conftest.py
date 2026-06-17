"""Shared test infrastructure for BAC CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Spec reference: BAC Block Spec (BAC_Block_Spec.md)
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import pymtl3 (the local __init__.py replaces itself with the
#         installed library, so this gives us the real pymtl3).
# ---------------------------------------------------------------------------
import pymtl3
from pymtl3 import CalleeIfcCL, DefaultPassGroup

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
#         while still allowing `from o3.bac_cl import BACCL` etc.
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

from o3.bac_cl import BACCL, BACStatus, BranchType, SquashType
from o3.ftq_cl import FTQCL
from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus
from o3.interfaces.bpu_predict_ifc import BPUPredictReq
from o3.interfaces.bpu_squash_ifc import BPUSquashReq
from o3.interfaces.bpu_update_ifc import BPUUpdateReq
from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq
from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq
from o3.interfaces.ftq_pop_head_ifc import PopHeadReq
from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus
from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickReq

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_bac(**kwargs):
    """Construct a BACCL instance with default parameters using real pymtl3.

    Applies DefaultPassGroup(), then calls sim_reset().
    Returns the BACCL object ready for testing.
    """
    defaults = {
        "num_threads": 1,
        "ftq_entries": 8,
        "fetch_target_width": 32,
        "max_ft_per_cycle": 4,
        "max_taken_pred_per_cycle": 1,
    }
    defaults.update(kwargs)
    bac = BACCL(**defaults)
    bac.apply(DefaultPassGroup())
    bac.sim_reset()
    return bac


def make_ftq(**kwargs):
    """Construct a FTQCL instance with default parameters using real pymtl3.

    Applies DefaultPassGroup(), then calls sim_reset().
    """
    defaults = {"ftq_entries": 8, "max_threads": 1}
    defaults.update(kwargs)
    ftq = FTQCL(**defaults)
    ftq.apply(DefaultPassGroup())
    ftq.sim_reset()
    return ftq


def make_tick_req(**kwargs):
    """Create a BACBackwardCtrlBus with default values (all signals quiesced)."""
    return BACBackwardCtrlBus(**kwargs)


def make_ftq_insert_req(**kwargs):
    """Create a FTQInsertReq with default values."""
    return FTQInsertReq(**kwargs)


def tick_ftq(ftq):
    """Advance FTQ by one cycle (processes pending operations).

    Calls ftq.sm._commit_pending_allocs() before and after
    _process_update_ff() to commit deferred allocations from
    push_back/alloc (which update _head/_tail/_next_ptr).
    First commit handles pending allocs from previous cycle;
    second commit handles allocs from push_back in this cycle.
    """
    ftq.sm._commit_pending_allocs()
    ftq._process_update_ff()
    ftq.sm._commit_pending_allocs()


def make_resteer_req(**kwargs):
    """Create a FetchToBACResteerReq with default values."""
    return FetchToBACResteerReq(**kwargs)


def make_predict_req(**kwargs):
    """Create a BPUPredictReq with default values."""
    return BPUPredictReq(**kwargs)


def make_squash_req(**kwargs):
    """Create a BPUSquashReq with default values."""
    defaults = {"bpu_squash_pc": 0}
    defaults.update(kwargs)
    return BPUSquashReq(**defaults)


def make_update_req(**kwargs):
    """Create a BPUUpdateReq with default values."""
    return BPUUpdateReq(**kwargs)


def make_pop_head_req(**kwargs):
    """Create a PopHeadReq with default values."""
    return PopHeadReq(**kwargs)


def make_fetch(**kwargs):
    """Construct a FetchCL instance with default parameters."""
    from o3.fetch_cl import FetchCL

    defaults = {
        "fetch_width": 8,
        "max_threads": 1,
        "fetch_queue_size": 32,
        "fetch_buffer_size": 16,
        "cache_blk_size": 64,
        "inst_size": 4,
        "decode_width": 8,
    }
    defaults.update(kwargs)
    fetch = FetchCL(**defaults)
    fetch.apply(DefaultPassGroup())
    fetch.sim_reset()
    return fetch


def make_bpu(**kwargs):
    """Construct a BPredUnitCL instance with default parameters using real pymtl3.

    Applies DefaultPassGroup(), then calls sim_reset().
    """
    from o3.bpred_unit_cl import BPredUnitCL

    defaults = {"num_threads": 1, "max_hist_depth": 64}
    defaults.update(kwargs)
    bpu = BPredUnitCL(**defaults)
    bpu.apply(DefaultPassGroup())
    bpu.sim_reset()
    return bpu


def make_backward_ctrl_bus(**kwargs):
    """Create a BackwardCtrlBus with default values (all signals quiesced)."""
    return BackwardCtrlBus(**kwargs)


def make_per_thread_tick_req(**kwargs):
    """Create a PerThreadFetchTickReq with default values."""
    return PerThreadFetchTickReq(**kwargs)


def make_per_thread_fetch(**kwargs):
    """Construct a PerThreadFetchCL instance with default parameters."""
    from o3.per_thread_fetch_cl import PerThreadFetchCL

    defaults = {
        "tid": 0,
        "fetch_width": 8,
        "fetch_queue_size": 32,
        "fetch_buffer_size": 16,
        "cache_blk_size": 64,
        "inst_size": 4,
    }
    defaults.update(kwargs)
    pt = PerThreadFetchCL(**defaults)
    pt.apply(DefaultPassGroup())
    pt.sim_reset()
    return pt

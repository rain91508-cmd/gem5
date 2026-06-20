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
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3.interfaces":
        _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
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
        "_cfg_num_threads": 1,
        "_cfg_ftq_entries": 8,
        "_cfg_fetch_target_width": 32,
        "_cfg_max_ft_per_cycle": 4,
        "_cfg_max_taken_pred_per_cycle": 1,
    }
    # Map legacy keyword names to new _cfg_ prefixed names
    if "num_threads" in kwargs:
        kwargs["_cfg_num_threads"] = kwargs.pop("num_threads")
    if "ftq_entries" in kwargs:
        kwargs["_cfg_ftq_entries"] = kwargs.pop("ftq_entries")
    if "fetch_target_width" in kwargs:
        kwargs["_cfg_fetch_target_width"] = kwargs.pop("fetch_target_width")
    if "max_ft_per_cycle" in kwargs:
        kwargs["_cfg_max_ft_per_cycle"] = kwargs.pop("max_ft_per_cycle")
    if "max_taken_pred_per_cycle" in kwargs:
        kwargs["_cfg_max_taken_pred_per_cycle"] = kwargs.pop("max_taken_pred_per_cycle")
    if "min_inst_size" in kwargs:
        kwargs["_cfg_min_inst_size"] = kwargs.pop("min_inst_size")
    if "cfg_ftq_entries" in kwargs:
        kwargs["_cfg_ftq_entries"] = kwargs.pop("cfg_ftq_entries")
    if "cfg_max_threads" in kwargs:
        kwargs["_cfg_num_threads"] = kwargs.pop("cfg_max_threads")
    defaults.update(kwargs)
    bac = BACCL(**defaults)
    bac.apply(DefaultPassGroup())
    bac.sim_reset()
    return bac


def make_ftq(**kwargs):
    """Construct a FTQCL instance with default parameters using real pymtl3.

    Applies DefaultPassGroup(), then calls sim_reset().
    """
    defaults = {"cfg_ftq_entries": 8, "cfg_max_threads": 1}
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

    FTQ is a sub-component of BAC (no sim_tick). Replicates the
    scheduler order: SM commit → FTQ reg writes → SM ops → SM commit
    → FTQ reg writes, so reads see committed state.
    """
    # Step 1: Commit previous cycle's SM ops
    ftq.sm._process_pending()
    # Step 2: FTQ register writes (normally in up_ftq @update_ff)
    ftq._process_update_ff()
    # Step 3: SM operations (normally in up_ftq_sm @update_once)
    # Save which tids had clear_head_history for pop_head check
    _cleared_tids = set()
    for tid in range(ftq._cfg_max_threads):
        if ftq._pending_reset_state[tid] or ftq._pending_squash[tid]:
            ftq.sm.clear(tid)
            ftq._state_ftq_count[tid] = 0
    for tid in range(ftq._cfg_max_threads):
        if ftq._pending_clear_head_history[tid]:
            _cleared_tids.add(tid)
            if ftq._state_ftq_count[tid] > 0:
                idx = ftq.sm.head(tid)
                entry = ftq.sm.peek_front(tid)
                if entry is not None:
                    entry.bpu_history_valid = False
                    entry.bb_idx = 0
                    ftq.sm.write_entry(idx, entry)
                if ftq._state_head_valid[tid] and ftq._state_head_reg[tid] is not None:
                    ftq._state_head_reg[tid].bpu_history_valid = False
                    ftq._state_head_reg[tid].ft_bb_idx = 0
            ftq._pending_clear_head_history[tid] = False
    if ftq._pending_pop_tid is not None:
        tid = ftq._pending_pop_tid
        ftq._pending_pop_tid = None
        head_entry = ftq.sm.peek_front(tid)
        bpu_valid = head_entry.bpu_history_valid if head_entry is not None else False
        if bpu_valid and tid in _cleared_tids:
            bpu_valid = False
        if head_entry is not None and not bpu_valid:
            ftq.sm.pop_front(tid)
            ftq._state_ftq_count[tid] -= 1
            ftq._state_head_valid[tid] = False
            ftq._state_sram_read_pending[tid] = True
            ftq._pending_push_to_fetch[tid] = True
        elif head_entry is not None and bpu_valid:
            ftq._state_ftq_status[tid] = 0  # INVALID
            ftq._state_head_valid[tid] = False
            ftq._state_sram_read_pending[tid] = False
            ftq._pending_push_to_fetch[tid] = True
    if ftq._pending_insert is not None:
        req = ftq._pending_insert
        ftq._pending_insert = None
        tid = req.ftq_tid
        if (
            ftq._state_ftq_status[tid] != 0  # not INVALID
            and not ftq._pending_reset_state[tid]
            and not ftq._pending_squash[tid]
        ):
            head_was_empty = not ftq._state_head_valid[tid]
            idx = ftq.sm.push_back(tid)
            if idx != ftq.sm.INVALID:
                ftq._state_ftq_count[tid] += 1
                entry = ftq.sm.data[idx].__class__(
                    tid=req.ftq_tid,
                    start_pc=req.ftq_start_pc,
                    end_pc=req.ftq_end_pc,
                    pred_target=req.ftq_pred_target,
                    is_branch=req.ftq_is_branch,
                    branch_taken=req.ftq_branch_taken,
                    bb_idx=req.ftq_bb_idx,
                    bpu_history_valid=True,
                    valid=True,
                )
                ftq.sm.write_entry(idx, entry)
                if head_was_empty:
                    ftq._state_head_reg[tid] = ftq._entry_to_head_entry(entry)
                    ftq._state_head_valid[tid] = True
                    ftq._pending_push_to_fetch[tid] = True
    # Process bac_to_ftq insert (after regular insert)
    if ftq._pending_bac_insert is not None:
        req = ftq._pending_bac_insert
        ftq._pending_bac_insert = None
        tid = req.ftq_tid
        if ftq._state_ftq_status[tid] != 0:  # not INVALID
            head_was_empty = not ftq._state_head_valid[tid]
            idx = ftq.sm.push_back(tid)
            if idx != ftq.sm.INVALID:
                ftq._state_ftq_count[tid] += 1
                entry = ftq.sm.data[idx].__class__(
                    tid=req.ftq_tid,
                    start_pc=req.ftq_start_pc,
                    end_pc=req.ftq_end_pc,
                    pred_target=req.ftq_pred_target,
                    is_branch=req.ftq_is_branch,
                    branch_taken=req.ftq_branch_taken,
                    bb_idx=req.ftq_bb_idx,
                    bpu_history_valid=True,
                    valid=True,
                )
                ftq.sm.write_entry(idx, entry)
                if head_was_empty:
                    ftq._state_head_reg[tid] = ftq._entry_to_head_entry(entry)
                    ftq._state_head_valid[tid] = True
                    ftq._pending_push_to_fetch[tid] = True
    # Step 4: Commit new SM ops so subsequent reads see committed state
    ftq.sm._process_pending()
    # Step 5: FTQ register writes again to pick up newly committed state
    ftq._process_update_ff()
    # Step 6: Sync _next_* shadow registers to match _state_* so that
    # the real @update_ff (run by bac.sim_tick()) doesn't overwrite
    # _state_* with stale _next_* values.
    for tid in range(ftq._cfg_max_threads):
        ftq._next_ftq_count[tid] = ftq._state_ftq_count[tid]
        ftq._next_ftq_status[tid] = ftq._state_ftq_status[tid]
        ftq._next_head_reg[tid] = ftq._state_head_reg[tid]
        ftq._next_head_valid[tid] = ftq._state_head_valid[tid]
        ftq._next_sram_read_pending[tid] = ftq._state_sram_read_pending[tid]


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
        "cfg_max_threads": 1,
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

    defaults = {"cfg_num_threads": 1, "cfg_max_hist_depth": 64}
    # Map legacy keyword names
    if "num_threads" in kwargs:
        kwargs["cfg_num_threads"] = kwargs.pop("num_threads")
    if "max_hist_depth" in kwargs:
        kwargs["cfg_max_hist_depth"] = kwargs.pop("max_hist_depth")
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

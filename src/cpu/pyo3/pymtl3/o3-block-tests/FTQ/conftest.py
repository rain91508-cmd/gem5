"""Shared test infrastructure for FTQ CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Module caching strategy:
  Multiple conftest files in o3-block-tests/*/ all need to create
  dummy 'o3' and 'o3.interfaces' package modules to bypass
  o3/__init__.py (which imports O3CoreCL).  When tests from different
  modules run in the same pytest session, the LAST conftest to load
  would overwrite sys.modules['o3'], causing stale references in
  already-imported sub-modules.

  Fix: check if 'o3' is already in sys.modules with the correct
  __path__.  If so, reuse it instead of overwriting.
"""

import os
import sys
import types
from dataclasses import dataclass

# Step 1: Import real pymtl3 FIRST
import pymtl3

# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# Step 3: Create dummy 'o3' package module — with guard against overwriting
#         an existing module that already has the correct __path__.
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

# Step 4: Create dummy 'o3.interfaces' package module — same guard.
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
from pymtl3 import DefaultPassGroup

from o3.ftq_cl import FTQCL, FTQCfg
# Import interface types needed by factory helpers
from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq
from o3.interfaces.ftq_pop_head_ifc import PopHeadReq

# ---------------------------------------------------------------------------
# FTQ-specific factory helpers
# ---------------------------------------------------------------------------


def make_ftq(**kwargs):
    """Create an FTQCL DUT with real pymtl3 simulation setup."""
    defaults = dict(cfg_ftq_entries=8, cfg_max_threads=1)
    # Convert legacy parameter names
    if "max_threads" in kwargs:
        kwargs["cfg_max_threads"] = kwargs.pop("max_threads")
    if "ftq_entries" in kwargs:
        kwargs["cfg_ftq_entries"] = kwargs.pop("ftq_entries")
    defaults.update(kwargs)
    ftq = FTQCL(cfg=FTQCfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in defaults.items()}))
    ftq.apply(DefaultPassGroup())
    ftq.sim_reset()
    return ftq


def make_ftq_insert_req(**kwargs):
    """Create a FTQInsertReq with default values.

    Note: branch_type is omitted per spec Section 9.3.
    """
    return FTQInsertReq(**kwargs)


def make_pop_head_req(**kwargs):
    """Create a PopHeadReq with default values."""
    return PopHeadReq(**kwargs)


@dataclass
class ReadHeadView:
    """The four fields the tests read off the deleted `read_head` port."""

    head_valid: bool = False
    head_entry: object = None
    head_ready: bool = False
    entry_count: int = 0


def read_head_view(ftq, tid):
    """TEST-ONLY head view, computed from ONE source.

    Task #109 deleted `FTQCL.read_head`: it had no model-side caller (BAC's
    `ftq_read_head` was wired and never called, the FrontEnd's `get_ftq_head`
    was a test/diagnostic wrapper), and it mixed the SM chain's 0-cycle view
    (`sm_peek_front`) with `_state_ftq_count`, a committed count one cycle
    behind.  This helper preserves what the block tests actually used while
    keeping every field on the SM's live chain plus the per-thread status:

      - head_entry: `ftq._entry_to_head_entry(ftq.sm_peek_front(tid))`
      - head_valid: a chain head exists and the thread is not INVALID
      - head_ready: the same condition (it was `status != INVALID and
        count > 0`; the chain's live count is > 0 exactly when the head exists)
      - entry_count: `ftq.sm_count(tid)` -- the SM's live chain count, NOT the
        one-cycle-behind `_state_ftq_count`

    Tests must use this instead of reaching for either `_state_ftq_count` or a
    second head notion; there is one head view (ADR-0052 D13 ruling 1).
    """
    entry = ftq.sm_peek_front(tid)
    status_ok = ftq._state_ftq_status[tid] != FTQCL.INVALID
    return ReadHeadView(
        head_valid=entry is not None and status_ok,
        head_entry=(
            None if entry is None else ftq._entry_to_head_entry(entry)
        ),
        head_ready=status_ok and entry is not None,
        entry_count=ftq.sm_count(tid),
    )


def tick_commit(ftq, n=1):
    """Perform 2*n ticks to commit state changes via shadow register pattern.

    CL shadow register pattern:
      - Cycle N: @update_once writes _next_* (processing pending requests)
      - Cycle N+1: @update_ff commits _next_* to _state_* (state visible)

    After a state-modifying operation (insert, pop_head, squash, reset_state),
    call tick_commit() to wait for the state to be committed and visible.

    Args:
        ftq: The FTQCL component
        n: Number of commit cycles (default 1 = 2 ticks)
    """
    for _ in range(2 * n):
        ftq.sim_tick()

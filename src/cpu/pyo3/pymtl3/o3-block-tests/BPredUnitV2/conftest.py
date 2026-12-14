"""Shared test infrastructure for BPredUnitV2 (v2 frontend) CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy: COPIED VERBATIM from ../BPredUnit/conftest.py (the
shadow-package dance is load-bearing — see that file's header).  Do not
invent a new strategy here.

Spec reference: BPredUnit_CL_v2_Block_Spec.md / BAC_CL_v2_Block_Spec.md
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md (Layer 0)
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST — must be in sys.modules before any
#         local path manipulation so that `from pymtl3 import *` inside
#         o3 CL files resolves to the real package.
#
#         The local pymtl3/ directory shadows the real package, so we
#         must ensure the real pymtl3_submodule path is searched first.
# ---------------------------------------------------------------------------

# Ensure real pymtl3 is found before the local shadow package
# Path: BPredUnitV2 -> o3-block-tests -> pymtl3 -> pyo3 -> cpu -> src -> gem5
_pymtl3_submodule = os.path.join(
    os.path.dirname(__file__),
    "..",
    "..",
    "..",
    "..",
    "..",
    "..",
    "pymtl3_submodule",
)
_pymtl3_submodule = os.path.abspath(_pymtl3_submodule)
if _pymtl3_submodule not in sys.path:
    sys.path.insert(0, _pymtl3_submodule)

import pymtl3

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
#         Python to find sub-modules like o3.bimodal_cl.
#
#         Guard: if 'o3' is already in sys.modules with the correct
#         __path__, reuse it instead of overwriting.  This avoids
#         destroying sub-module attributes set by earlier conftest
#         files when tests from different directories run in the same
#         pytest session.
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
# v2 DUT factories (Layer 0 — L0.2)
#
# Each factory is proven by a test that asserts the DUT's ELABORATION /
# behavior, never the factory's own return value.
# ---------------------------------------------------------------------------


def make_btb_v2(**kwargs):
    """Construct a BTB_v2 DUT with real pymtl3 simulation setup.

    Applies DefaultPassGroup() then sim_reset(); returns a DUT ready for
    interface calls.
    """
    from o3.btb_v2_cl import BTBv2CL, BTBv2Cfg

    from pymtl3 import DefaultPassGroup

    defaults = {"cfg_num_sets": 16, "cfg_ways": 4, "cfg_num_threads": 1}
    defaults.update(kwargs)
    dut = BTBv2CL(cfg=BTBv2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (defaults).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def tick(dut, n=1):
    """Advance any CL DUT by exactly `n` simulation cycles."""
    for _ in range(n):
        dut.sim_tick()


def install_window(btb, wbase, records):
    """Install a full window's record list into a BTB_v2 DUT.

    `wbase` is the window base address (32B-aligned); `records` is the list
    built by `mk_records()`.  The effect lands IN the DUT (asserted by
    test_install_window_makes_the_window_readable_from_the_dut).

    Uses the REAL interface (L1 replaced L0's dict-keyed `_state_windows`
    hook): one `update_req` per record, then a tick to commit.  `update_req`
    coalesces same-window updates into one window write.

    ADR-0050 D1 / #52: a window lives in ONE bank (§3.6 keys by the window
    number, and the bank field comes out of that same index), so the whole list
    goes to the port of the bank that owns `wbase`.  That is the same single
    merged window write the array-wide port used to describe — the difference is
    only that the port now belongs to the bank that can honor it.
    """
    from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2

    bank = btb_bank(btb, wbase)
    for r in records:
        off = int(r["offset"])
        bank.update_req(
            BTBUpdateReqV2(
                valid=True,
                # ADR-0051: `wbase + 2*off` IS the key — the fixture places the
                # record at its slot, and a slot address is the last-2-byte address.
                # No `last2byte_key` here: that would double-round (the one mistake
                # the contract's docstring names).
                key=wbase + 2 * off,
                target=r.get("target", 0),
                tid=0,
                br_type=r.get("br_type", 0),
                is_call=r.get("is_call", False),
                is_return=r.get("is_return", False),
                is_indirect=r.get("is_indirect", False),
                is_uncond=r.get("is_uncond", False),
            )
        )
    tick(btb, 2)  # install visibility is 1 cycle after accept (spec §3.6)


def btb_bank(btb, pc):
    """The `BTBBankV2CL` that owns `pc` — #52's routing, spelled once.

    Every test that reaches an array's `window_req`/`update_req`/`fill_req`, or
    its `_state_*` arrays, goes through here: at the default one bank this is
    `btb.banks[0]` and the numbers are the array's own, and at more banks it is
    the only component that can answer for that address at all.
    """
    return btb.banks[btb.bank_of(pc)]


def btb_read(btb, pc, tid=0):
    """One `window_req` on the port that owns `pc` (§1.2)."""
    from o3.interfaces.bpu_btb_ifc_v2 import BTBWindowReq

    return btb_bank(btb, pc).window_req(BTBWindowReq(start_pc=pc, tid=tid))


def mk_records(*offsets):
    """Build a record list at the given absolute window offsets (2B slots).

    Returns plain dicts; `install_window` maps them onto BTBWindowRecord.
    """
    return [{"offset": int(o)} for o in offsets]

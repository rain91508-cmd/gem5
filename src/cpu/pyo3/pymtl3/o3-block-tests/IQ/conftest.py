"""Shared test infrastructure for IQCL component tests (2026-07-09 grilling)."""

import os
import sys
import types

import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import (
    CalleeIfcCL,
    Component,
    DefaultPassGroup,
)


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


def make_int_iq(**kwargs):
    """Create a standalone IntIQCL with mocked outputs for unit testing."""
    from o3.int_iq_cl import IntIQCL, IntIQCfg

    defaults = {}
    defaults.update(kwargs)
    dut = IntIQCL(cfg=IntIQCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    dut.iq_issue.method = lambda req: None
    dut.iq_issue.rdy.method = lambda: True
    # ADR 0033: mock broadcast_wakeup CallerIfcCL (fires to IQ parent).
    # Capture calls for verification; use a list to collect wakeup masks.
    if hasattr(dut, "broadcast_wakeup"):
        dut.broadcast_wakeup.method = lambda *args: None
        dut.broadcast_wakeup.rdy.method = lambda: True
    # ADR 0033 §12: mock broadcast_nack CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "broadcast_nack"):
        dut.broadcast_nack.method = lambda *args: None
        dut.broadcast_nack.rdy.method = lambda: True
    # ADR 0034: mock sre_decrement CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "sre_decrement"):
        dut.sre_decrement.method = lambda *args: None
        dut.sre_decrement.rdy.method = lambda: True
    # Backref replacement (Route B): mock the sb_insert_ready
    # query caller (connected to ScoreboardCL only inside IEW).
    # Not-ready (0): standalone behavior is "no recheck" -
    # rename's ready bits stand, as before the replacement.
    dut.sb_insert_ready.method = lambda flat: 0
    dut.sb_insert_ready.rdy.method = lambda: True
    return dut


def make_mem_iq(**kwargs):
    """Create a standalone MemIQCL with mocked outputs for unit testing.

    Mocks iq_issue, broadcast_wakeup, broadcast_nack CallerIfcCLs.
    Used by ADR 0033 tests (test_mem_iq_cl_adr0033.py).
    """
    from o3.mem_iq_cl import MemIQCL, MemIQCfg

    defaults = {}
    defaults.update(kwargs)
    dut = MemIQCL(cfg=MemIQCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # Mock CallerIfcCL outputs (no downstream connected in unit tests).
    dut.iq_issue.method = lambda req: None
    dut.iq_issue.rdy.method = lambda: True
    # ADR 0033: mock broadcast_wakeup CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "broadcast_wakeup"):
        dut.broadcast_wakeup.method = lambda *args: None
        dut.broadcast_wakeup.rdy.method = lambda: True
    # ADR 0033 §12: mock broadcast_nack CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "broadcast_nack"):
        dut.broadcast_nack.method = lambda *args: None
        dut.broadcast_nack.rdy.method = lambda: True
    # ADR 0034: mock sre_decrement CallerIfcCL (fires to IQ parent).
    if hasattr(dut, "sre_decrement"):
        dut.sre_decrement.method = lambda *args: None
        dut.sre_decrement.rdy.method = lambda: True
    # Backref replacement (Route B): mock the sb_insert_ready
    # query caller (connected to ScoreboardCL only inside IEW).
    # Not-ready (0): standalone behavior is "no recheck" -
    # rename's ready bits stand, as before the replacement.
    dut.sb_insert_ready.method = lambda flat: 0
    dut.sb_insert_ready.rdy.method = lambda: True
    return dut


def make_iq(**kwargs):
    """Create a standalone IQCL parent with mocked cluster outputs.

    Returns an ``_IQCLHarness`` wrapping IQCL. The harness connects
    ``rob_sre_query`` to a stub CalleeIfcCL (returning an empty SRE
    shadow) and delegates IQCL-specific attribute access to the inner
    IQCL via ``__getattr__``, so callers can use the result exactly like
    a bare IQCL (``dut.int_iq``, ``dut.iq_dispatch(...)``,
    ``dut.sim_tick()``, ...).

    ADR 0034 §6: IQCL's ``rob_sre_query`` CallerIfcCL must be connected
    to a CalleeIfcCL *before* the schedule pass, otherwise the constraint
    ``M(rob_sre_query) < U(up_distribute_sre_shadow)`` cannot resolve and
    ``apply()`` raises ``UpblkCyclicError`` (``up_distribute_sre_shadow``
    cycles with each cluster's ``up_process``). In the real model the
    parent (O3CoreCL) wires ``s.iew.rob_sre_query //= s.control.rob_sre_query``.
    In standalone block tests there is no ROB, so the harness instantiates
    IQCL as a child and connects ``rob_sre_query`` to a stub returning an
    empty SRE shadow. An empty shadow is safe at runtime: the cluster SRE
    dynamic check is skipped (entries default to ``sre_id=-1`` and the
    check additionally guards on a ``None`` shadow).

    PyMTL3 ``construct`` runs lazily during ``apply()``/elaboration, so
    the ``rob_sre_query`` port does not exist on a bare ``IQCL()`` until
    ``apply()`` — too late to bind from outside. The harness's own
    construct creates the IQCL child (triggering its construct) and
    immediately connects the port, all before the schedule pass runs.
    """
    from o3.iq_cl import IQCL, IQCfg

    class _IQCLHarness(Component):
        """Thin wrapper that wires rob_sre_query for standalone IQCL tests."""

        def construct(s, **kw):
            s.dut = IQCL(cfg=IQCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in kw.items()}))
            s.sre_stub = CalleeIfcCL(method=lambda: [], rdy=lambda: True)
            s.dut.rob_sre_query //= s.sre_stub

        def __getattr__(s, name):
            # Delegate IQCL-specific attribute access (int_iq, iq_dispatch,
            # iq_issue_int, state_entries, ...) to the inner dut. Only called
            # when normal lookup fails — sim_tick/sim_reset/apply are real
            # methods on the harness (top component owning the schedule), so
            # they run here, not on the inner dut.
            try:
                return getattr(s.dut, name)
            except AttributeError:
                raise AttributeError(
                    "'{}' object has no attribute '{}'".format(
                        type(s).__name__, name
                    )
                )

    dut = _IQCLHarness(**kwargs)
    dut.apply(DefaultPassGroup())
    # W4: bc_contribution fires every cycle - mock before sim_reset.
    dut.bc_contribution.method = lambda *a, **kw: None
    dut.sim_reset()
    # Mock all 5 cluster iq_issue CallerIfcCL outputs.
    for name in (
        "iq_issue_int",
        "iq_issue_float",
        "iq_issue_branch",
        "iq_issue_vector",
        "iq_issue_mem",
    ):
        port = getattr(dut, name)
        port.method = lambda req: None
        port.rdy.method = lambda: True
    # Backref replacement (Route B): the cluster IQs'
    # sb_insert_ready callers are unwired standalone (IEW
    # connects them to the scoreboard); mock not-ready (0) so
    # the insert-time recheck never fires - see make_int_iq.
    for _ciq in (
        dut.int_iq,
        dut.float_iq,
        dut.branch_iq,
        dut.vector_iq,
        dut.mem_iq,
    ):
        _ciq.sb_insert_ready.method = lambda flat: 0
        _ciq.sb_insert_ready.rdy.method = lambda: True
    return dut

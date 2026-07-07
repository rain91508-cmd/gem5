"""Shared test infrastructure for MemDepUnitCL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick(). Provides a test harness that connects
the MDU's iq_wakeup CallerIfcCL ports to mock callees that capture
the wakeup seqnums for verification.

Spec reference: MemDepUnit_Block_Spec.md
"""

import os
import sys
import types

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------
import pymtl3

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
#         while still allowing `from o3.mem_dep_unit_cl import MemDepUnitCL`
#         and `from o3.interfaces.iq_memdep_ifc import ...`.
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
from pymtl3 import DefaultPassGroup, Component, CalleeIfcCL


# ---------------------------------------------------------------------------
# Inter-test state cleanup
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests.

    Prevents global state leakage (linecache, random seed, greenlet refs)
    from causing non-deterministic failures when tests run in a suite.
    See Pitfall 5 in CL_TEST_DEBUG_PITFALLS.md.
    """
    from pymtl3.dsl.Component import Component

    Component.reset_test_state()


# ---------------------------------------------------------------------------
# Mock callee for iq_wakeup ports — captures seqnums
# ---------------------------------------------------------------------------

class MockWakeupSink(Component):
    """Mock IQ callee that captures iq_wakeup calls.

    Each call appends the seqnum to s.captured_seqnums.
    Tests inspect captured_seqnums after sim_tick() to verify wakeups.
    """

    def construct(s):
        s.captured_seqnums = []

        def _wakeup_method(seqnum):
            s.captured_seqnums.append(seqnum)

        def _wakeup_rdy():
            return True

        s.wakeup = CalleeIfcCL(method=_wakeup_method, rdy=_wakeup_rdy)

    def line_trace(s):
        return "MockWakeupSink"


# ---------------------------------------------------------------------------
# Test Harness: parent component containing MDU + wakeup sinks
# ---------------------------------------------------------------------------

class MemDepUnitTestHarness(Component):
    """Test harness that connects MemDepUnitCL to mock wakeup sinks.

    Provides access to the MDU via s.mdu and to the captured wakeups
    via s.wakeup_sinks[i].captured_seqnums.
    """

    def construct(s, **kwargs):
        from o3.mem_dep_unit_cl import MemDepUnitCL

        s.mdu = MemDepUnitCL(**kwargs)
        s.wakeup_sink_0 = MockWakeupSink()
        s.wakeup_sink_1 = MockWakeupSink()
        s.wakeup_sink_2 = MockWakeupSink()
        s.wakeup_sink_3 = MockWakeupSink()

        # Connect MDU iq_wakeup outputs to mock sinks
        s.mdu.iq_wakeup_0 //= s.wakeup_sink_0.wakeup
        s.mdu.iq_wakeup_1 //= s.wakeup_sink_1.wakeup
        s.mdu.iq_wakeup_2 //= s.wakeup_sink_2.wakeup
        s.mdu.iq_wakeup_3 //= s.wakeup_sink_3.wakeup

    def line_trace(s):
        return "MemDepUnitTestHarness"


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def make_mem_dep_unit(**kwargs):
    """Construct a MemDepUnitTestHarness with default parameters.

    Applies DefaultPassGroup(), then calls sim_reset().
    Returns the harness. Access the MDU via harness.mdu and
    captured wakeups via harness.wakeup_sink_N.captured_seqnums.

    Spec reference: MemDepUnit_Block_Spec.md §1, §7.
    """
    defaults = {}
    defaults.update(kwargs)
    harness = MemDepUnitTestHarness(**defaults)
    harness.apply(DefaultPassGroup())
    harness.sim_reset()
    return harness


def make_insert_req(seqnum=0, tid=0, is_load=True, pc=0, ready_to_issue=True):
    """Create a DynInstMemDepInsert for testing.

    Spec reference: MemDepUnit_Block_Spec.md §1.1, §3.1.
    """
    from o3.interfaces.iq_memdep_ifc import DynInstMemDepInsert

    return DynInstMemDepInsert(
        mduii_seqnum=seqnum,
        mduii_tid=tid,
        mduii_is_load=is_load,
        mduii_pc=pc,
        mduii_ready_to_issue=ready_to_issue,
    )


def get_all_captured_wakeups(harness):
    """Get all captured wakeup seqnums from all sinks, in order."""
    result = []
    for sink in [harness.wakeup_sink_0, harness.wakeup_sink_1,
                 harness.wakeup_sink_2, harness.wakeup_sink_3]:
        result.extend(sink.captured_seqnums)
    return result


def clear_captured_wakeups(harness):
    """Clear captured wakeups from all sinks."""
    for sink in [harness.wakeup_sink_0, harness.wakeup_sink_1,
                 harness.wakeup_sink_2, harness.wakeup_sink_3]:
        sink.captured_seqnums = []

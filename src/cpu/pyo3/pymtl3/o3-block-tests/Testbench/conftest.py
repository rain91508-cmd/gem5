"""Shared test infrastructure for O3CoreBareMetalTbCL testbench tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Spec reference: ADR 0012 (O3CoreCL Bare-Metal Testbench)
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

# pyisa paths for real Instruction object construction
_pyisa_dir = os.path.join(_o3_dir, "pyisa")
_pyisa_out_dir = os.path.join(_pyisa_dir, "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)
if _pyisa_out_dir not in sys.path:
    sys.path.insert(0, _pyisa_out_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules so that
#         o3/__init__.py (which imports the full pipeline) is bypassed,
#         while still allowing `from o3.o3_core_cl import O3CoreCL`
#         and `from o3.interfaces.types import ...`.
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
from pymtl3 import DefaultPassGroup

# ---------------------------------------------------------------------------
# Inter-test state cleanup
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests."""
    from pymtl3.dsl.Component import Component

    Component.reset_test_state()


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_testbench(**kwargs):
    """Construct an O3CoreBareMetalTbCL instance with default parameters.

    Applies DefaultPassGroup(), then calls sim_reset().
    Returns the testbench instance ready for testing.

    Spec reference: ADR 0012
    """
    from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL

    defaults = {
        "exit_addr": 0x80001000,
    }
    defaults.update(kwargs)
    dut = O3CoreBareMetalTbCL(**defaults)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()

    # Mock trap/fault CallerIfcCL outputs (no-op - bare-metal, no trap
    # handling). Must be set after apply() because CallerIfcCL.method is
    # only available after elaboration.
    dut.core.cpu_trap.method = lambda *a, **kw: None
    dut.core.wb_fault.method = lambda *a, **kw: None

    # Mock invalidation CalleeIfcCL inputs (no-op - single hart, no coherence).
    dut.core.tlbi_inv.method = lambda *a, **kw: None
    dut.core.snoop_inv.method = lambda *a, **kw: None

    # Wire identity TLB: replace lsq_dtlb_req CallerIfcCL method with the
    # testbench's _dtlb_req_method (buffers requests for up_tlb_resp to
    # process). This must be set after apply() because CallerIfcCL.method
    # is only available after elaboration.
    dut.core.lsq_dtlb_req.method = dut._dtlb_req_method
    dut.core.lsq_dtlb_req.rdy.method = lambda: True

    # Wire I-Cache fetch responder: replace icache_req CallerIfcCL method
    # with the testbench's _icache_req_method (buffers requests for
    # up_icache_resp to process).
    dut.core.icache_req.method = dut._icache_req_method
    dut.core.icache_req.rdy.method = lambda: True

    # Wire D-Cache load/store responders: replace the CallerIfcCL methods
    # with the testbench's handler methods (buffer requests for the
    # @update_once response blocks to process).
    dut.core.lsq_dcache_load_pa_req.method = dut._dcache_load_pa_req_method
    dut.core.lsq_dcache_load_pa_req.rdy.method = lambda: True
    dut.core.lsq_dcache_store_pa_req.method = dut._dcache_store_pa_req_method
    dut.core.lsq_dcache_store_pa_req.rdy.method = lambda: True

    # Wire VA probe coordinator: replace the 2 CallerIfcCL methods with
    # the testbench's handler methods (buffer for the fixed 2-cycle pipeline).
    dut.core.lsq_dcache_va_probe_req.method = dut._va_probe_req_method
    dut.core.lsq_dcache_va_probe_req.rdy.method = lambda: True
    dut.core.lsq_dcache_va_probe_pa.method = dut._va_probe_pa_method
    dut.core.lsq_dcache_va_probe_pa.rdy.method = lambda: True

    # Clear stale pending backward bus from sim_reset().
    # sim_reset() fires @update_once blocks which deliver a backward bus
    # to Fetch.  Fetch's @update_ff clears _pending_bc_valid during reset
    # but @update_once runs after, setting it again.  This stale bus
    # blocks subsequent backward bus deliveries and causes spurious
    # I-Cache requests in later tests.
    dut.core.frontend.fetch._pending_bc = None
    dut.core.frontend.fetch._pending_bc_valid = False

    return dut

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

# ADR 0038 relocated MISCREG_PRV from key 1 (fflags collision) to
# MISCREG_PRV_KEY = 0x80000001. The trap handler below reads/writes priv_mode
# via this key; stale key 1 read fflags (0x001) instead.
from o3.csr_file_cl import (
    MISCREG_PRV_KEY,
    csr_state_lookup,
    csr_state_read,
    csr_state_write,
)

# ---------------------------------------------------------------------------
# Inter-test state cleanup
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests.

    Uses PYMTL3_SEED env var for random seed control:
    - PYMTL3_SEED=N: random.seed(N) for deterministic schedule
    - PYMTL3_SEED not set: random.seed() for truly random schedule (default)

    The default (no PYMTL3_SEED) is random to expose missing M<U constraints.
    Use PYMTL3_SEED=42 for deterministic runs (legacy behavior).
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

    # Trap/fault CallerIfcCL outputs. cpu_trap is called from Commit when a
    # trap/fault is processed (ecall, ebreak, mret, illegal instruction, etc.).
    # The handler updates CSRFileCL state (mcause, mepc, PRV, mstatus) so the
    # ISA state is consistent for subsequent instruction execution.
    # wb_fault is still a no-op (not used in bare-metal testing).
    def _cpu_trap_handler(fault_info, fault_pc=0):
        """Handle trap at commit time: update CSRFileCL ISA state.

        - fault_info: FaultInfo (fault_valid, fault_code, fault_addr)
        - fault_pc: PC of the faulting instruction (for mepc)

        For exceptions (fault_code > 0, e.g. ecall):
          - Write mcause = fault_code to CSR 0x342
          - Write mepc = fault_pc to CSR 0x341
          - Set PRV = M-mode (trap enters M-mode)
          - Update mstatus: MPP=current PRV, MPIE=MIE, MIE=0
          - Return the trap vector (mtvec, CSR 0x305) so Commit can
            redirect the frontend to the actual mtvec instead of a
            hardcoded address (Commit_Block_Spec §3.6: "redirect PC to
            the trap vector").

        For return-from-trap (fault_code == 0, e.g. mret):
          - Restore PRV from mstatus.MPP
          - Update mstatus: MIE=MPIE, MPIE=1, MPP=0
          - Return None (Commit redirects to fault_addr = mepc/sepc).
        """
        csr = dut.core.iew.csr_file
        tid = 0
        fc = fault_info.fault_code
        mstatus_csr = 0x300  # standard RISC-V mstatus
        mepc_csr = 0x341  # standard RISC-V mepc
        mcause_csr = 0x342  # standard RISC-V mcause
        mtvec_csr = 0x305  # standard RISC-V mtvec
        prv_key = MISCREG_PRV_KEY  # ADR 0038

        if fc > 0:
            # Exception (ecall, ebreak, illegal instruction, etc.)
            _prv_p, _prv_v = csr_state_lookup(csr._state_csr[tid], prv_key)
            current_prv = _prv_v if _prv_p else 3
            csr_state_write(csr._state_csr[tid], mcause_csr, fc)
            csr_state_write(csr._state_csr[tid], mepc_csr, fault_pc)
            csr_state_write(csr._state_csr[tid], prv_key, 3)  # Enter M-mode
            mstatus = csr_state_read(csr._state_csr[tid], mstatus_csr)
            mstatus = (mstatus & ~(0x3 << 11)) | (current_prv << 11)
            mpie = (mstatus >> 3) & 0x1
            mstatus = (mstatus & ~(1 << 7)) | (mpie << 7)
            mstatus &= ~(1 << 3)  # MIE = 0
            # Direct storage write bypasses CSRFileCL._write_method, so
            # apply the same UXL/SXL WARL preservation here
            # (RISC-V §3.1.6.1), matching o3_core_bare_metal_tb_cl.py's
            # _cpu_trap_handler.
            mstatus = (mstatus & ~0xA00000000) | (
                csr_state_read(csr._state_csr[tid], mstatus_csr) & 0xA00000000
            )
            csr_state_write(csr._state_csr[tid], mstatus_csr, mstatus)
            # Return mtvec so Commit redirects to the actual trap vector.
            _vec_p, _vec_v = csr_state_lookup(csr._state_csr[tid], mtvec_csr)
            return _vec_v if _vec_p else 0x80000004
        elif fc == 0:
            # Return-from-trap (mret, sret, mnret)
            mstatus = csr_state_read(csr._state_csr[tid], mstatus_csr)
            mpp = (mstatus >> 11) & 0x3
            mpie = (mstatus >> 7) & 0x1
            csr_state_write(csr._state_csr[tid], prv_key, mpp)
            mstatus = (mstatus & ~(1 << 3)) | (mpie << 3)  # MIE = MPIE
            mstatus |= 1 << 7  # MPIE = 1
            mstatus &= ~(0x3 << 11)  # MPP = 0
            # Same UXL/SXL WARL preservation as the exception path above
            # (direct storage write bypasses CSRFileCL._write_method).
            mstatus = (mstatus & ~0xA00000000) | (
                csr_state_read(csr._state_csr[tid], mstatus_csr) & 0xA00000000
            )
            csr_state_write(csr._state_csr[tid], mstatus_csr, mstatus)
            return None

    dut.core.cpu_trap.method = _cpu_trap_handler
    dut.core.cpu_trap.rdy.method = lambda: True
    dut.core.wb_fault.method = lambda *a, **kw: None
    dut.core.wb_fault.rdy.method = lambda: True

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
    # ADR 0059 cancel leg (no-op in the bare-TB probe model).
    dut.core.lsq_dcache_va_probe_cancel.method = dut._va_probe_cancel_method
    dut.core.lsq_dcache_va_probe_cancel.rdy.method = lambda: True

    return dut

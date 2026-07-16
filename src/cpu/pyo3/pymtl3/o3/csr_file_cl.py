"""CSRFileCL — CSR (Control and Status Register) File (CL implementation).

Spec reference: ADR 0011 (CSRFileCL inside IEW).

Holds per-thread CSR state. Provides combinational read (called by
ReadOperandCL.csr_read at Execute time) and registered write (called by
WriteBackCL.wb_csr_write at commit time).

Mirrors gem5 C++ O3's RiscvISA::miscRegFile design:
  - State: per-thread dict of CSR number -> value
  - Read: combinational, returns current value
  - Write: registered (1-cycle latency), updates on next cycle
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    Component,
    update_ff,
)

from .params import O3Params as P


# ---------------------------------------------------------------------------
# CSR number constants (subset of RISC-V CSR address space)
# ---------------------------------------------------------------------------

# misa: Machine ISA Register (read-only)
# Bit layout: MXL[63:62] | 0 | extensions[25:0]
# RV64G: MXL=2 (XLEN=64), extensions = I(8) | M(4) | A(1) | F(2) | D(1) | C(1) | U(0) | S(0)
#   = 0x141129
MISA_DEFAULT = 0x8000000000141129


# ---------------------------------------------------------------------------
# CSRFileCL
# ---------------------------------------------------------------------------


class CSRFileCL(Component):
    """CSR File -- Cycle-Level component.

    Spec reference: ADR 0011.

    State invariants:
      - _state_csr[tid] is a dict of {csr_num: value}, written only by
        @update_ff (up_csr_write)
      - _pending_write is written by CalleeIfcCL write method, consumed/
        cleared by @update_ff
    """

    def construct(s, cfg_max_threads=P.MaxThreads):
        s._cfg_max_threads = cfg_max_threads

        # Per-thread CSR storage (sparse dict)
        # R_FV12: use const_func to create list of empty dicts (dict() is a
        # function call, not a constant expression). The const_func is pure
        # (no s.* writes, no ifc calls, no comprehensions, has return).
        # R_FV08: explicit loop (not list comp) to avoid "dynamic alloc" flag.
        # R_FV02: range bound is s._cfg_max_threads (cfg_ variable, accepted).
        # cl_check: const_func
        def _make_csr_storage():
            result = [None] * s._cfg_max_threads
            for i in range(s._cfg_max_threads):
                result[i] = {}
            return result

        s._state_csr = _make_csr_storage()

        # Pending write (buffered by write() CalleeIfcCL, committed by @update_ff)
        s._pending_write = None  # cl_check: allow=R17

        # ------------------------------------------------------------------
        # CalleeIfcCL: read(tid, csr_num) -> int
        # Combinational — returns current CSR value immediately.
        # ------------------------------------------------------------------

        def _read_method(tid=0, csr_num=0):
            return s._state_csr[tid].get(csr_num, 0)

        s.read = CalleeIfcCL(
            method=_read_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL: write(tid, csr_num, value)
        # Registered — buffers to _pending_write, commits on next cycle.
        # ------------------------------------------------------------------

        def _write_method(tid=0, csr_num=0, value=0):
            s._pending_write = (tid, csr_num, value)

        s.write = CalleeIfcCL(
            method=_write_method,
            rdy=lambda: s._pending_write is None,
        )

        # ------------------------------------------------------------------
        # @update_ff: commit pending write, handle reset
        # ------------------------------------------------------------------

        @update_ff
        def up_csr_write():
            if s.reset:
                # R17: whole-array reset matches construct init.
                s._state_csr = _make_csr_storage()
                for tid in range(s._cfg_max_threads):
                    s._state_csr[tid] = {0x301: MISA_DEFAULT}  # misa
            else:
                if s._pending_write is not None:
                    tid, csr_num, value = s._pending_write
                    s._state_csr[tid][csr_num] = value
                    s._pending_write = None

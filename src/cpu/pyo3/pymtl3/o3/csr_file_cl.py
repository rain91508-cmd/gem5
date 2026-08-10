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
    M,
    U,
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

# MISCREG_PRV storage key in the CSRFile dict.
#
# The CSRFile read/write interface passes a single integer key that is
# overloaded between two namespaces:
#   - standard RISC-V CSR numbers (12-bit, 0x000-0xFFF) — used by CSR
#     instructions (csrr/csrrw/...) and read via machInst bits[31:20];
#   - gem5-internal MISCREG indices (1, 2, 3, ...) — used for priv_mode
#     (MISCREG_PRV), mstatus, mepc, etc. read via csr_read(tid, <index>).
# The low indices 1/2/3 COLLIDE with the FP CSRs fflags(0x001)/frm(0x002)/
# fcsr(0x003). Since the interface cannot distinguish the two namespaces,
# MISCREG_PRV is relocated here to a key that can never be a standard CSR
# number (CSR space is 12-bit; 0x80000001 is out of range). read_operand_base_cl
# and the testbench trap handler read/write this key for priv_mode.
MISCREG_PRV_KEY = 0x80000001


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
        cleared by @update_ff (single slot, per ADR 0011)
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

        # Pending write slot -- single-slot design per ADR 0011.
        # ADR 0011 specifies a single _pending_write slot: write() buffers
        # one CSR write, @update_ff commits it next cycle. CSR instructions
        # are non-speculative (IsNonSpeculative=True) and serialize at ROB
        # head, so at most one CSR write is ever in-flight -- the single slot
        # cannot overflow. The previous FIFO-16 (_pending_writes = []) was
        # an undocumented divergence from ADR 0011; reverted to the spec's
        # single-slot design, which resolves R24 (.append) and R_FV03 (.pop)
        # without waivers and without changing in-practice semantics.
        # R_FV07/R_FV12: scalar None init -- not a state array, constant init.
        s._pending_write = None

        # ------------------------------------------------------------------
        # CalleeIfcCL: read(tid, csr_num) -> int
        # Combinational — returns current CSR value immediately.
        # ------------------------------------------------------------------

        # FP CSR field semantics (RISC-V unpriv spec §11.5): fflags(0x001),
        # frm(0x002), fcsr(0x003) are three views of ONE logical FP status
        # register (fcsr = frm[7:5] | fflags[4:0]). Canonical storage is the
        # composite at dict key 0x003; reads/writes of 0x001/0x002 derive/
        # merge into it. Without this, `fscsr a1,a0` (a0=0x1234) stored the
        # raw rs1 into fcsr and `frcsr`/`frflags`/`fsrmi` read back unmasked
        # garbage — rv64uf-p-move test_3 (frcsr expects 0x34) exits 7.
        #
        # Keyspace note: the CSRFile interface overloads its key argument
        # between standard CSR numbers and gem5 MISCREG indices. Key 1 was
        # MISCREG_PRV, but key 0x001 is ALSO the CSR number for fflags —
        # ReadOperandBaseCL reads priv_mode via csr_read(tid, 1), which would
        # collide with frflags. MISCREG_PRV is therefore stored at
        # MISCREG_PRV_KEY (0x80000001), so the read/write methods own keys
        # 0x001/0x002/0x003 for FP CSRs without clobbering priv_mode.
        s._FP_FFLAGS = 0x001
        s._FP_FRM = 0x002
        s._FP_FCSR = 0x003

        def _read_method(tid=0, csr_num=0):
            # Return committed CSR value only (no write-forwarding).
            # CSR instructions are non-speculative (IsNonSpeculative=True,
            # released by Commit at ROB head), so two CSR instructions can
            # never be in-flight simultaneously. The fu_operand -> FUPool.compute
            # path also has a 1-cycle delay (pending_compute -> @update_ff ->
            # state_complete), so the same instruction's CSR write (via WB)
            # happens at cycle N+2, not cycle N. Write-forwarding from
            # _pending_write is therefore unnecessary and creates a same-cycle
            # M(write)<M(read) dependency that cycles with M(ro_inst_issued)<U(WB).
            _composite = s._state_csr[tid].get(s._FP_FCSR, 0)
            if csr_num == s._FP_FFLAGS:
                return _composite & 0x1F
            if csr_num == s._FP_FRM:
                return (_composite >> 5) & 0x7
            if csr_num == s._FP_FCSR:
                return _composite & 0xFF
            return s._state_csr[tid].get(csr_num, 0)

        s.read = CalleeIfcCL(
            method=_read_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL: write(tid, csr_num, value)
        # Registered — buffers into _pending_write slot, committed by
        # @update_ff next cycle. rdy() references _pending_write so R20
        # sees the buffer is guarded against silent overwrite.
        # ------------------------------------------------------------------

        def _write_method(tid=0, csr_num=0, value=0):
            # FP CSRs: fold the written field into the composite fcsr before
            # buffering (preserving the untouched fields), so fscsr/frflags/
            # frm/fcsr all share one aliased 8-bit status. Non-FP CSRs pass
            # through unchanged.
            if csr_num == s._FP_FFLAGS:
                cur = s._state_csr[tid].get(s._FP_FCSR, 0)
                value = (cur & ~0x1F) | (value & 0x1F)
                csr_num = s._FP_FCSR
            elif csr_num == s._FP_FRM:
                cur = s._state_csr[tid].get(s._FP_FCSR, 0)
                value = (cur & ~0xE0) | ((value & 0x7) << 5)
                csr_num = s._FP_FCSR
            elif csr_num == s._FP_FCSR:
                value = value & 0xFF
            s._pending_write = (tid, csr_num, value)

        s.write = CalleeIfcCL(
            method=_write_method,
            rdy=lambda: s._pending_write is None,
        )

        # ------------------------------------------------------------------
        # @update_ff: commit the pending write, handle reset
        # ------------------------------------------------------------------

        @update_ff
        def up_csr_write():
            if s.reset:
                # R17: whole-array reset matches construct init.
                s._state_csr = _make_csr_storage()
                s._pending_write = None
                for tid in range(s._cfg_max_threads):
                    s._state_csr[tid] = {
                        0x301: MISA_DEFAULT,  # misa
                        # MISCREG indices (used by ReadOperandBaseCL):
                        # MISCREG_PRV is stored at MISCREG_PRV_KEY, NOT key 1
                        # (key 1 = fflags 0x001, owned by the FP CSRs below).
                        MISCREG_PRV_KEY: 3,  # MISCREG_PRV = M-mode
                        2: 0x1800,  # MISCREG_STATUS: MPP=M
                        # Note: key 3 (MISCREG_MEPC) is intentionally absent —
                        # key 0x003 is now owned by the FP CSR composite
                        # (fcsr/fflags/frm, initialized to 0). mepc is read
                        # and written via its standard CSR number 0x341.
                        4: 0,  # MISCREG_SEPC
                        5: 0,  # MISCREG_MCAUSE
                        16: 0,  # MISCREG_MTVEC
                        # Standard RISC-V CSR numbers (used by CSR
                        # instructions via wb_csr_write):
                        0x300: 0x1800,  # mstatus: MPP=M
                        0x341: 0,  # mepc
                        0x342: 0,  # mcause
                        0x305: 0,  # mtvec
                    }
            else:
                if s._pending_write is not None:
                    tid, csr_num, value = s._pending_write
                    s._state_csr[tid][csr_num] = value
                    s._pending_write = None

        # read() returns only committed _state_csr (no write-forwarding from
        # _pending_write). CSR instructions are non-speculative and execute
        # one at a time in program order, so two CSR instructions can never
        # be in-flight simultaneously. M(write)<M(read) is unnecessary -
        # there is no same-cycle data dependency between write() and read().

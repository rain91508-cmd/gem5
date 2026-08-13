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

# FP CSR numbers (RISC-V unpriv spec §11.5): fflags(0x001), frm(0x002),
# fcsr(0x003) are three views of ONE logical FP status register
# (fcsr = frm[7:5] | fflags[4:0]). These are CSR-number constants, not
# component state — the actual storage lives in _state_csr[tid][0x003]
# (the composite) and the D9 physical _state_fflags SRAM. Defined at
# module level so the checker does not treat them as component variables.
FP_FFLAGS = 0x001
FP_FRM = 0x002
FP_FCSR = 0x003


# ---------------------------------------------------------------------------
# CSRFileCL
# ---------------------------------------------------------------------------


class CSRFileCL(Component):
    """CSR File -- Cycle-Level component.

    Spec reference: ADR 0011; D9 (2026-08-10) fflags-renamable-register.

    State invariants:
      - _state_csr[tid] is a dict of {csr_num: value}, written only by
        @update_ff (up_csr_write)
      - _pending_write is written by CalleeIfcCL write method, consumed/
        cleared by @update_ff (single slot, per ADR 0011)
      - _pending_cmt_write is written by CalleeIfcCL cmt_write method,
        consumed/cleared by the SAME @update_ff (ADR 0011 extension
        2026-08-12: two-writer slot discipline for ADR 0007/D9's
        commit-time fflags write — Commit's cmt_csr_write gets its own
        slot instead of racing WriteBack's wb_csr_write for _pending_write)
      - D9: _state_fflags[phys_idx] — the physical fflags SRAM (the 8-bit
        fcsr composite). Lives HERE (not PhysRegFileCL) per D9 GRILL
        CONSENSUS D9-1. 2 read ports (combinational flat-index reads) + 2
        write ports (registered, via pending_* → @update_ff). The arch
        store (committed value) remains at _state_csr[tid][0x003], written
        by Commit's cmt_csr_write.
    """

    def construct(
        s,
        cfg_max_threads=P.MaxThreads,
        cfg_num_phys_fflags=P.NumPhysFFlagsRegs,
        cfg_num_fflags_read_ports=P.ReadPorts_FFlags,
        cfg_num_fflags_write_ports=P.WritePorts_FFlags,
    ):
        s._cfg_max_threads = cfg_max_threads
        # D9: physical fflags SRAM depth + port counts (pymtl3 params).
        s._cfg_num_phys_fflags = cfg_num_phys_fflags
        s._cfg_num_fflags_read_ports = cfg_num_fflags_read_ports
        s._cfg_num_fflags_write_ports = cfg_num_fflags_write_ports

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

        # D9: physical fflags SRAM — _state_fflags[phys_idx] holds the
        # speculative 8-bit fcsr composite. Index 0 is the initial mapping
        # of the single architectural fflags register (NumArchFFlagsRegs=1);
        # reset value 0 (fcsr = frm[7:5]|fflags[4:0] = 0).
        # cl_check: const_func
        def _make_fflags_state():
            result = [0] * s._cfg_num_phys_fflags
            return result

        s._make_fflags_state = _make_fflags_state
        s._state_fflags = _make_fflags_state()

        # D9: pending fflags SRAM write slots (2 write ports, registered).
        # Each slot is (phys_idx, value) or None. Written by CalleeIfcCL
        # fflags_write_<w>, consumed/cleared by @update_ff (up_fflags_write).
        # cl_check: const_func
        def _make_fflags_pending():
            result = [None] * s._cfg_num_fflags_write_ports
            return result

        s._make_fflags_pending = _make_fflags_pending
        s._pending_fflags_write = _make_fflags_pending()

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

        # ADR 0011 EXTENSION (2026-08-12, grill-approved F2.1): a SECOND
        # pending slot for Commit's retire-time fflags write. ADR 0007/D9
        # added the Commit writer (cmt_csr_write → CSRFile.write) but the
        # ADR 0011 single-slot rationale ("CSR ops serialize, one in flight")
        # covers only the WriteBack writer. With ONE shared _pending_write,
        # a cross-tid MT cycle (tid0 non-fcsr CSR completion × tid1
        # fflags-dest retire) would silently lose one write. _pending_cmt_write
        # is written by the cmt_write CalleeIfcCL and consumed by the SAME
        # @update_ff (up_csr_write) as _pending_write — no new @update_ff,
        # no new constraint; the implicit WR<RD orders each callee method.
        # R_FV07/R_FV12: scalar None init -- not a state array, constant init.
        s._pending_cmt_write = None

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
        # The CSR numbers themselves are the module-level FP_FFLAGS/FP_FRM/
        # FP_FCSR constants (see top of file) — not component state.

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
            _composite = s._state_csr[tid].get(FP_FCSR, 0)
            if csr_num == FP_FFLAGS:
                return _composite & 0x1F
            if csr_num == FP_FRM:
                return (_composite >> 5) & 0x7
            if csr_num == FP_FCSR:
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
            if csr_num == FP_FFLAGS:
                cur = s._state_csr[tid].get(FP_FCSR, 0)
                value = (cur & ~0x1F) | (value & 0x1F)
                csr_num = FP_FCSR
            elif csr_num == FP_FRM:
                cur = s._state_csr[tid].get(FP_FCSR, 0)
                value = (cur & ~0xE0) | ((value & 0x7) << 5)
                csr_num = FP_FCSR
            elif csr_num == FP_FCSR:
                value = value & 0xFF
            elif csr_num == 0x300:
                # mstatus: preserve the WARL UXL[33:32] and SXL[35:34]
                # fields (RV64 -> both read 0b10). RISC-V unpriv §3.1.6.1
                # makes them WARL; a `csrwi mstatus, 0` (boot preamble in
                # env/p/riscv_test.h) would otherwise wipe them raw to 0,
                # destroying UXL/SXL (rv64mi-p-csr test_18 reads UXL back).
                # Grill-approved (2026-08-12): write-side masking — OR the
                # current WARL bits back into the incoming value so no
                # csrwi/csrs/csrrc/csrrw can destroy them.
                cur = s._state_csr[tid].get(0x300, 0)
                value = (value & ~0xA00000000) | (cur & 0xA00000000)
            s._pending_write = (tid, csr_num, value)

        s.write = CalleeIfcCL(
            method=_write_method,
            rdy=lambda: s._pending_write is None,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL: cmt_write(tid, csr_num, value)
        # Registered — buffers Commit's retire-time fflags write into the
        # dedicated _pending_cmt_write slot, committed by the SAME @update_ff
        # (up_csr_write) that consumes _pending_write. ADR 0011 extension
        # (2026-08-12, F2.1): two-writer slot discipline for ADR 0007/D9's
        # commit-time fflags write — Commit's cmt_csr_write no longer routes
        # to WriteBack's _pending_write slot, so a same-cycle WB CSR
        # completion + fflags-dest retire (cross-tid in MT) can no longer
        # silently lose one write.
        # ------------------------------------------------------------------

        def _cmt_write_method(tid=0, csr_num=0, value=0):
            # Same FP-CSR field-merge as _write_method: fold the written
            # field into the composite fcsr (preserving the untouched
            # fields). Commit passes csr_num=0x003 with the full 8-bit
            # dest_fflags_val; mask to 8 bits like the composite.
            if csr_num == FP_FFLAGS:
                cur = s._state_csr[tid].get(FP_FCSR, 0)
                value = (cur & ~0x1F) | (value & 0x1F)
                csr_num = FP_FCSR
            elif csr_num == FP_FRM:
                cur = s._state_csr[tid].get(FP_FCSR, 0)
                value = (cur & ~0xE0) | ((value & 0x7) << 5)
                csr_num = FP_FCSR
            elif csr_num == FP_FCSR:
                value = value & 0xFF
            s._pending_cmt_write = (tid, csr_num, value)

        s.cmt_write = CalleeIfcCL(
            method=_cmt_write_method,
            rdy=lambda: s._pending_cmt_write is None,
        )

        # ------------------------------------------------------------------
        # D9: physical fflags SRAM read/write ports (2R + 2W).
        # The renamable fflags register's physical storage lives here (D9-1).
        # Reads are combinational flat-index reads (phys_idx = flat - base);
        # writes are registered (pending → @update_ff), matching the
        # PhysRegFileCL write pattern so the scoreboard's same-cycle
        # semantics are preserved (a completion at cycle N commits to the
        # SRAM at cycle N+1's @update_ff, visible to cycle N+1 readers).
        # ------------------------------------------------------------------

        # --- fflags_read_<r>: combinational, returns the 8-bit composite ---
        def _make_fflags_read_method():
            def method(flat_index):
                phys_idx = flat_index - P.FlatIndexBase_FFlags
                if 0 <= phys_idx < s._cfg_num_phys_fflags:
                    return s._state_fflags[phys_idx] & 0xFF
                return 0

            return method

        def _fflags_read_rdy():
            return True

        for _r in range(s._cfg_num_fflags_read_ports):
            setattr(
                s,
                f"fflags_read_{_r}",
                CalleeIfcCL(
                    method=_make_fflags_read_method(),
                    rdy=_fflags_read_rdy,
                ),
            )

        # --- fflags_write_<w>: registered (pending → @update_ff) ---
        # Each port maps to a fixed pending slot (w ↔ slot w), mirroring
        # PhysRegFileCL's writeReg_<cls>_<w> fixed mapping.
        def _make_fflags_write_method(port_idx):
            def method(flat_index, value):
                phys_idx = flat_index - P.FlatIndexBase_FFlags
                if 0 <= phys_idx < s._cfg_num_phys_fflags:
                    if s._pending_fflags_write[port_idx] is None:
                        s._pending_fflags_write[port_idx] = (
                            phys_idx,
                            value & 0xFF,
                        )

            return method

        def _make_fflags_write_rdy(port_idx):
            def rdy():
                return s._pending_fflags_write[port_idx] is None

            return rdy

        for _w in range(s._cfg_num_fflags_write_ports):
            setattr(
                s,
                f"fflags_write_{_w}",
                CalleeIfcCL(
                    method=_make_fflags_write_method(_w),
                    rdy=_make_fflags_write_rdy(_w),
                ),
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
                s._pending_cmt_write = None
                # D9: reset the physical fflags SRAM (arch index 0 → 0) and
                # clear pending fflags writes (R17: match construct init).
                s._state_fflags = _make_fflags_state()
                s._pending_fflags_write = _make_fflags_pending()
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
                        0x300: 0xA00001800,  # mstatus: UXL=2,SXL=2,MPP=M
                        0x341: 0,  # mepc
                        0x342: 0,  # mcause
                        0x305: 0,  # mtvec
                    }
            else:
                # D9: commit the physical fflags SRAM writes (registered —
                # visible to readers next cycle's @update_once).
                for _w in range(s._cfg_num_fflags_write_ports):
                    _pending = s._pending_fflags_write[_w]
                    if _pending is not None:
                        _phys_idx, _val = _pending
                        s._state_fflags[_phys_idx] = _val & 0xFF
                        s._pending_fflags_write[_w] = None
                # ADR 0011 extension (F2.1): consume BOTH pending slots.
                # WB's write (non-fcsr CSR completion) and Commit's write
                # (retired fflags dest → 0x003 composite) can be buffered in
                # the same cycle (cross-tid in MT); both land here at the
                # same clock edge. Order is irrelevant — WB never writes the
                # fcsr family (call site skips it) and Commit only writes
                # 0x003, so the keys never collide.
                if s._pending_cmt_write is not None:
                    tid, csr_num, value = s._pending_cmt_write
                    s._state_csr[tid][csr_num] = value
                    s._pending_cmt_write = None
                if s._pending_write is not None:
                    tid, csr_num, value = s._pending_write
                    s._state_csr[tid][csr_num] = value
                    s._pending_write = None

        # read() returns only committed _state_csr (no write-forwarding from
        # _pending_write). CSR instructions are non-speculative and execute
        # one at a time in program order, so two CSR instructions can never
        # be in-flight simultaneously. M(write)<M(read) is unnecessary -
        # there is no same-cycle data dependency between write() and read().

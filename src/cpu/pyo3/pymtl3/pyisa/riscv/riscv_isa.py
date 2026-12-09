"""
RISC-V ISA constants and state management.

Contains the RiscvISA class with register definitions, CSR addresses,
privilege levels, and processor state management.
"""

from .fp import (
    FFLAG_DZ,
    FFLAG_NV,
    FFLAG_NX,
    FFLAG_OF,
    FFLAG_UF,
)

from .isa_config import VLENB


class RiscvISA:
    """RISC-V ISA constants and helpers."""

    # Architecture type
    RV32 = 0
    RV64 = 1

    # Privilege levels
    PRV_U = 0
    PRV_S = 1
    PRV_M = 3

    # mcause code for illegal instruction (Commit writes fault_type as
    # mcause via the cpu_trap handler).
    FAULT_TYPE_ILLEGAL_INSTRUCTION = 2

    # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: instruction-fetch
    # misalignment (mcause=0, CAUSE_MISALIGNED_FETCH). This is a SENTINEL
    # fault_code — NOT the mcause value. mcause must be 0 (CAUSE_
    # MISALIGNED_FETCH), but fault_code==0 already encodes "return-from-trap"
    # in the ROB FaultInfo → Commit routing (commit_cl.py: fault_code==0 &&
    # fault_addr!=0 → redirect to mepc/sepc). A non-zero sentinel lets the
    # fault route as an exception (fault_code > 0 → cpu_trap handler → mtvec),
    # and the handler maps the sentinel back to mcause=0. Chosen outside the
    # mcause range (0..0x1F for RV64) to never collide with a real mcause.
    FAULT_TYPE_MISALIGNED_FETCH = 0x100

    # mcause code for breakpoint (RISC-V privileged §3.1.15, mcause
    # exception code 3). Raised by a matched MCONTROL trigger
    # (plan-set Problem 1, GRILL DECISION 1: full MCONTROL hardware
    # breakpoints). The cpu_trap handler writes fault_type into mcause,
    # so this constant IS the mcause value.
    FAULT_TYPE_BREAKPOINT = 3

    # F4 C-9 (plan-set 2026-11-18 grill Q1=B): access-fault mcause codes
    # (5 = load access fault, 7 = store/AMO access fault).  Raised by the
    # misaligned AMO/SC/LR check in the pyisa atomic compute() (ADR 0002:
    # operand-dependent fault detection is compute()'s job).  Cause per the
    # cosim gold Spike --isa=rv64gc_zicclsm, probe-verified 2026-11-18
    # against the vendored fork (riscv-isa-sim/riscv/mmu.cc): with Zicclsm
    # enabled a misaligned LR throws trap_load_access_fault (5) and a
    # misaligned SC/AMO throws trap_store_access_fault (7) — the
    # misaligned-exception route is disabled by Zicclsm (mmu.h
    # is_misaligned_enabled()) but LR/SC/AMO still require alignment
    # (load_slow_path `flags.lr` / store_slow_path `require_alignment`).
    # Without Zicclsm the same accesses raise 4/6 instead (the ma_addr
    # handler accepts either).  The cpu_trap handler writes fault_type
    # into mcause, so these constants ARE the mcause values.
    FAULT_TYPE_LOAD_ACCESS = 5
    FAULT_TYPE_STORE_ACCESS = 7

    # Plan-set 2026-08-14 (SSIP delivery, Decision 3): bit-63 interrupt
    # sentinel. fault_code = (1<<63) | cause_code distinguishes interrupts
    # from exceptions in the ROB FaultInfo → Commit → TB cpu_trap routing
    # (fc==0 ⇔ return-from-trap, fc>0 ⇔ exception). Matches the real mcause
    # encoding (bit 63 = interrupt); no collision with positive exception
    # codes.
    FAULT_TYPE_INTERRUPT = 1 << 63

    # Two-stage (hypervisor) guest-page-fault mcause codes (RISC-V H
    # extension; riscv-tests env/encoding.h):
    #   0x14 (20) = fetch guest-page fault
    #   0x15 (21) = load guest-page fault
    #   0x16 (22) = virtual instruction (not a page fault; reserved)
    #   0x17 (23) = store/AMO guest-page fault
    # Raised by the TB two-stage walker for hlv/hsv accesses (plan-set
    # 2026-08-13 Problem HYPERVISOR, DECISION 1 fault encoding).
    FAULT_TYPE_FETCH_GUEST_PAGE_FAULT = 0x14
    FAULT_TYPE_LOAD_GUEST_PAGE_FAULT = 0x15
    FAULT_TYPE_VIRTUAL_INSTRUCTION = 0x16
    FAULT_TYPE_STORE_GUEST_PAGE_FAULT = 0x17

    # Misc register indices
    MISCREG_ISA = 0
    MISCREG_PRV = 1
    MISCREG_STATUS = 2
    MISCREG_VL = 0xC20
    MISCREG_VTYPE = 0xC21
    MISCREG_VLENB = 0xC22
    MISCREG_JVT = 0x017  # JVT CSR (Zcmt); CSR-numbered key, like VL/VTYPE
    MISCREG_MEPC = 3
    MISCREG_SEPC = 4
    MISCREG_MCAUSE = 5
    MISCREG_SCAUSE = 6
    MISCREG_MTVAL = 7
    MISCREG_STVAL = 8
    MISCREG_MISA = 9
    MISCREG_MEDELEG = 10
    MISCREG_MIDELEG = 11
    MISCREG_MIE = 12
    MISCREG_SIE = 13
    MISCREG_MIP = 14
    MISCREG_SIP = 15
    MISCREG_MTVEC = 16
    MISCREG_STVEC = 17
    MISCREG_MCOUNTEREN = 18
    MISCREG_SCOUNTEREN = 19

    # CSR numbers
    CSR_FFLAGS = 0x001
    CSR_FRM = 0x002
    CSR_FCSR = 0x003
    CSR_MSTATUS = 0x300
    CSR_MISA = 0x301
    CSR_MEDELEG = 0x302
    CSR_MIDELEG = 0x303
    CSR_MIE = 0x304
    CSR_MTVEC = 0x305
    CSR_MCOUNTEREN = 0x306
    CSR_MSTATUSH = 0x310
    CSR_MSCRATCH = 0x340
    CSR_MEPC = 0x341
    CSR_MCAUSE = 0x342
    CSR_MTVAL = 0x343
    CSR_MIP = 0x344
    CSR_SSTATUS = 0x100
    CSR_SIE = 0x104
    CSR_STVEC = 0x105
    CSR_SCOUNTEREN = 0x106
    CSR_SSCRATCH = 0x140
    CSR_SEPC = 0x141
    CSR_SCAUSE = 0x142
    CSR_STVAL = 0x143
    CSR_SIP = 0x144
    CSR_SATP = 0x180
    # Machine read-only ID registers
    CSR_MVENDORID = 0xF11
    CSR_MARCHID = 0xF12
    CSR_MIMPID = 0xF13
    CSR_MHARTID = 0xF14
    CSR_MCONFIGPTR = 0xF15
    # Machine counter inhibit
    CSR_MCOUNTINHIBIT = 0x320
    # Performance counters
    CSR_MCYCLE = 0xC00
    CSR_MTIME = 0xC01
    CSR_MINSTRET = 0xC02
    # Trigger module CSRs (RISC-V debug spec §5.2 MCONTROL; Spike
    # trigger_count=4). tselect 0x7a0 selects the active trigger slot;
    # tdata1/2/3 access the selected slot's data. tinfo (0x7a4) is
    # read-only (supported-type bitmask). tcontrol (0x7a5) is
    # intentionally ABSENT — Spike traps on it under --isa=rv64gc.
    CSR_TSELECT = 0x7A0
    CSR_TDATA1 = 0x7A1
    CSR_TDATA2 = 0x7A2
    CSR_TDATA3 = 0x7A3
    CSR_TINFO = 0x7A4

    def __init__(self, rv_type=1):  # Default to RV64 (1)
        self.rv_type = rv_type
        self.int_regs = [0] * 32
        self.float_regs = [0.0] * 32
        self.vec_regs = [bytes(16) for _ in range(32)]
        self.pc = 0
        self.memory = {}
        # LR/SC reservation tracking
        self.lr_reservation = None
        self._csrs = {}
        # Initialize privilege mode (start in Machine mode)
        self._csrs[self.MISCREG_PRV] = self.PRV_M
        # Initialize vector CSRs
        self._csrs[self.MISCREG_VL] = 0
        self._csrs[self.MISCREG_VTYPE] = 0
        self._csrs[self.MISCREG_VLENB] = VLENB
        # Initialize FP CSR
        self._csrs[self.CSR_FFLAGS] = 0
        self._csrs[self.CSR_FRM] = 0  # Round to nearest, ties to even
        # Initialize MISA (Machine ISA register)
        # RV64I + M + A + F + D + C + V (if supported)
        misa_val = 2 << 62  # MXL=2 (RV64)
        misa_val |= 1 << 0  # A extension
        misa_val |= 1 << 2  # C extension
        misa_val |= 1 << 3  # D extension
        misa_val |= 1 << 5  # F extension
        misa_val |= 1 << 8  # I extension
        misa_val |= 1 << 12  # M extension
        misa_val |= 1 << 21  # V extension
        self._csrs[self.MISCREG_MISA] = misa_val
        # Initialize trap CSRs
        self._csrs[self.MISCREG_MEPC] = 0
        self._csrs[self.MISCREG_SEPC] = 0
        self._csrs[self.MISCREG_MCAUSE] = 0
        self._csrs[self.MISCREG_SCAUSE] = 0
        self._csrs[self.MISCREG_MTVAL] = 0
        self._csrs[self.MISCREG_STVAL] = 0
        self._csrs[self.MISCREG_MTVEC] = 0
        self._csrs[self.MISCREG_STVEC] = 0
        # Initialize MSTATUS (Machine Status)
        mstatus = 0
        mstatus |= 1 << 3  # MIE (Machine Interrupt Enable)
        mstatus |= self.PRV_M << 11  # MPP (Machine Previous Privilege)
        self._csrs[self.MISCREG_STATUS] = mstatus

    def read_misc_reg(self, idx):
        """Read misc register."""
        if idx in self._csrs:
            return self._csrs[idx]
        return 0

    def write_misc_reg(self, idx, value):
        """Write misc register."""
        self._csrs[idx] = value

    def get_vl(self):
        """Get vector length."""
        return self._csrs.get(self.MISCREG_VL, 0)

    def set_vl(self, value):
        """Set vector length."""
        self._csrs[self.MISCREG_VL] = value

    def get_vtype(self):
        """Get vector type."""
        return self._csrs.get(self.MISCREG_VTYPE, 0)

    def set_vtype(self, value):
        """Set vector type."""
        self._csrs[self.MISCREG_VTYPE] = value

    def get_fflags(self):
        """Get floating-point exception flags (fflags CSR)."""
        return self._csrs.get(self.CSR_FFLAGS, 0)

    def set_fflags(self, flags):
        """Set floating-point exception flags (fflags CSR).

        Args:
            flags: Bitmask of flags to set (NV, DZ, OF, UF, NX)
        """
        self._csrs[self.CSR_FFLAGS] = self.get_fflags() | flags

    def clear_fflags(self):
        """Clear all floating-point exception flags."""
        self._csrs[self.CSR_FFLAGS] = 0

    def get_frm(self):
        """Get floating-point rounding mode (frm CSR)."""
        return self._csrs.get(self.CSR_FRM, 0)

    def set_frm(self, mode):
        """Set floating-point rounding mode (frm CSR)."""
        self._csrs[self.CSR_FRM] = mode & 0x7

    # =========================================================================
    # CSR VALIDATION
    # =========================================================================
    # CSR metadata: (min_priv, read_only, rv32_only, rv64_only, virtual)
    # min_priv: minimum privilege level (RiscvISA.PRV_U, PRV_S, PRV_M)
    # read_only: True if CSR is read-only
    # rv32_only: True if CSR only exists in RV32
    # rv64_only: True if CSR only exists in RV64
    # virtual: True if CSR is virtualized (V-mode)
    _CSR_INFO = {
        # User-level CSRs
        CSR_FFLAGS: (0, False, False, False, False),  # PRV_U
        CSR_FRM: (0, False, False, False, False),  # PRV_U
        CSR_FCSR: (0, False, False, False, False),  # PRV_U
        # Machine-level CSRs
        CSR_MSTATUS: (3, False, False, False, False),  # PRV_M
        CSR_MISA: (
            3,
            False,
            False,
            False,
            False,
        ),  # PRV_M, WARL-writable (Spike)
        CSR_MEDELEG: (3, False, False, False, False),  # PRV_M
        CSR_MIDELEG: (3, False, False, False, False),  # PRV_M
        CSR_MIE: (3, False, False, False, False),  # PRV_M
        CSR_MTVEC: (3, False, False, False, False),  # PRV_M
        CSR_MCOUNTEREN: (3, False, False, False, False),  # PRV_M
        CSR_MSTATUSH: (3, False, True, False, False),  # PRV_M, RV32 only
        CSR_MSCRATCH: (3, False, False, False, False),  # PRV_M
        CSR_MEPC: (3, False, False, False, False),  # PRV_M
        CSR_MCAUSE: (3, False, False, False, False),  # PRV_M
        CSR_MTVAL: (3, False, False, False, False),  # PRV_M
        CSR_MIP: (3, False, False, False, False),  # PRV_M
        # Hypervisor machine-level CSRs (plan-set 2026-08-13 Problem
        # HYPERVISOR): mtval2/mtinst carry the two-stage fault descriptor;
        # menvcfg carries Svadu HADE (bit 61 in this encoding.h).
        0x34A: (3, False, False, False, False),  # mtinst
        0x34B: (3, False, False, False, False),  # mtval2
        0x30A: (3, False, False, False, False),  # menvcfg
        # Smrnimi extension (machine next-mode CSRs: mnstatus 0x744 /
        # mnepc 0x745 / mncause 0x746) is NOT enabled under Spike's
        # --isa=rv64gc.  Spike raises illegal_instruction on any access
        # to these CSRs; the riscv-tests startup writes mnstatus precisely
        # to exercise that trap (mtvec is set up one instruction earlier).
        # These CSRs are intentionally ABSENT from _CSR_INFO so that
        # validate_csr_access_for_prv() rejects them, matching Spike.
        # (Do NOT re-add them — see plan-set 2026-08-05 / commit 3c14edda96
        # for the wrong-comment history.)
        # Machine counter setup (0xb00-0xb02) — standard M-mode counters
        # that were missing (only the U-mode mirror range 0xc00-0xc1f was
        # listed).  Spike allows M-mode read/write of these.
        0xB00: (3, False, False, False, False),  # mcycle
        0xB02: (3, False, False, False, False),  # minstret
        # Supervisor-level CSRs
        CSR_SSTATUS: (1, False, False, False, False),  # PRV_S
        CSR_SIE: (1, False, False, False, False),  # PRV_S
        CSR_STVEC: (1, False, False, False, False),  # PRV_S
        CSR_SCOUNTEREN: (1, False, False, False, False),  # PRV_S
        CSR_SSCRATCH: (1, False, False, False, False),  # PRV_S
        CSR_SEPC: (1, False, False, False, False),  # PRV_S
        CSR_SCAUSE: (1, False, False, False, False),  # PRV_S
        CSR_STVAL: (1, False, False, False, False),  # PRV_S
        CSR_SIP: (1, False, False, False, False),  # PRV_S
        CSR_SATP: (1, False, False, False, False),  # PRV_S
        # Hypervisor CSRs (plan-set 2026-08-13 Problem HYPERVISOR; GRILL
        # DECISION 1: register them so the FUPool CSR-legality check passes;
        # the walker emulation lives in the TB).  HS ≡ S in this model, so
        # the h* CSRs are PRV_S; the m* hypervisor CSRs are PRV_M.  The vs*
        # virtualized S-views are registered for completeness (no V-mode
        # aliasing implemented — VS ≡ S storage).
        0x200: (1, False, False, False, False),  # vsstatus (V-mode SSTATUS)
        0x205: (1, False, False, False, False),  # vstvec
        0x241: (1, False, False, False, False),  # vsepc
        0x242: (1, False, False, False, False),  # vscause
        0x243: (1, False, False, False, False),  # vstval
        0x280: (1, False, False, False, False),  # vsatp
        0x600: (1, False, False, False, False),  # hstatus
        0x60A: (1, False, False, False, False),  # henvcfg
        0x643: (1, False, False, False, False),  # htval
        0x64A: (1, False, False, False, False),  # htinst
        0x680: (1, False, False, False, False),  # hgatp
        # Machine read-only ID registers (PRV_M, read-only)
        CSR_MVENDORID: (3, True, False, False, False),  # 0xf11
        CSR_MARCHID: (3, True, False, False, False),  # 0xf12
        CSR_MIMPID: (3, True, False, False, False),  # 0xf13
        CSR_MHARTID: (3, True, False, False, False),  # 0xf14
        CSR_MCONFIGPTR: (3, True, False, False, False),  # 0xf15
        # Machine counter inhibit
        CSR_MCOUNTINHIBIT: (3, False, False, False, False),  # 0x320
        # Trigger module CSRs (plan-set Problem 1, GRILL DECISION 1: full
        # MCONTROL impl). tselect/tdata1/tdata2/tdata3 are M-mode writable;
        # tinfo is read-only (Spike const_csr — a write traps illegal).
        # tcontrol (0x7a5) intentionally absent (Spike traps on it under
        # --isa=rv64gc; the riscv-tests breakpoint.S exercises that trap).
        CSR_TSELECT: (3, False, False, False, False),  # 0x7a0
        CSR_TDATA1: (3, False, False, False, False),  # 0x7a1
        CSR_TDATA2: (3, False, False, False, False),  # 0x7a2
        CSR_TDATA3: (3, False, False, False, False),  # 0x7a3
        CSR_TINFO: (3, True, False, False, False),  # 0x7a4 read-only
        # PMP config registers (0x3a0-0x3a3)
        **{
            addr: (3, False, False, False, False)
            for addr in range(0x3A0, 0x3A4)
        },
        # PMP address registers (0x3b0-0x3bf)
        **{
            addr: (3, False, False, False, False)
            for addr in range(0x3B0, 0x3C0)
        },
        # Performance counters: mcycle/mtime/minstret/mhpmcounter3-31 (0xc00-0xc1f)
        # Read-only in M-mode (RISC-V unpriv §9/§10, Spike csr_read_only(addr):
        # the whole 0xC00-0xFFF range is read-only to CSR instructions).
        **{
            addr: (3, True, False, False, False)
            for addr in range(0xC00, 0xC20)
        },
        # Perf counter high halves (0xc20-0xc3f; RV32-only in spec, allow in RV64 for compat)
        **{
            addr: (3, True, False, False, False)
            for addr in range(0xC20, 0xC40)
        },
        # mhpmevent3-31 (0x323-0x33f)
        **{
            addr: (3, False, False, False, False)
            for addr in range(0x323, 0x340)
        },
    }

    # ------------------------------------------------------------------
    # CSR validation
    # ------------------------------------------------------------------

    @classmethod
    def validate_csr_access_for_prv(
        cls, csr: int, is_write: bool, current_prv: int, rv_type: int = 1
    ) -> tuple:
        """Validate CSR access for a given privilege level (no ISA instance needed).

        Used by the FUPool dispatch (fu_pool_cl.py) to check CSR legality
        dynamically at execute time using inst.priv_mode (set by
        ReadOperandBaseCL from CSRFileCL).  Replaces the earlier parallel
        _LEGAL_CSR_NUMBERS whitelist in phase_executor.py (Trap #5: don't
        add a parallel mechanism when an existing one already works).

        Args:
            csr: CSR address (12-bit)
            is_write: True if this is a write access
            current_prv: current privilege level (PRV_U/PRV_S/PRV_M)
            rv_type: RV32=0, RV64=1 (default RV64)

        Returns:
            (success, error_message, min_priv):
                success       — True if access is valid
                error_message — str reason on failure, None on success
                min_priv      — required privilege for this CSR (None if unknown)
        """
        # Unknown CSRs are REJECTED (matches Spike --isa=rv64gc: an access
        # to a CSR not implemented by the model is an operand/CSR-dependent
        # illegal-instruction fault).  Smrnimi (mnstatus 0x744 / mnepc 0x745
        # / mncause 0x746) is NOT implemented by Spike under --isa=rv64gc,
        # so those CSRs are intentionally absent from _CSR_INFO; accesses
        # correctly raise illegal-instruction (the riscv-tests startup
        # exercises this trap).
        if csr not in cls._CSR_INFO:
            return (False, f"CSR 0x{csr:03x} not implemented", None)

        info = cls._CSR_INFO[csr]
        min_priv, read_only, rv32_only, rv64_only, virtual = info

        # Check privilege level
        if current_prv < min_priv:
            return (
                False,
                f"CSR 0x{csr:03x} requires privilege {min_priv}, current is {current_prv}",
                min_priv,
            )

        # Check read-only
        if is_write and read_only:
            return (False, f"CSR 0x{csr:03x} is read-only", min_priv)

        # Check RV type compatibility
        if rv32_only and rv_type != cls.RV32:
            return (False, f"CSR 0x{csr:03x} is RV32-only", min_priv)
        if rv64_only and rv_type != cls.RV64:
            return (False, f"CSR 0x{csr:03x} is RV64-only", min_priv)

        return (True, None, min_priv)

    def validate_csr_access(self, csr: int, is_write: bool) -> tuple:
        """Instance-method wrapper: reads current_prv + rv_type from self.

        Returns the 3-tuple (success, error_message, min_priv).
        """
        current_prv = self._csrs.get(self.MISCREG_PRV, self.PRV_M)
        return self.validate_csr_access_for_prv(
            csr, is_write, current_prv, self.rv_type
        )

    def read_csr_validated(self, csr: int) -> int:
        """Read CSR with validation.

        Args:
            csr: CSR address

        Returns:
            CSR value

        Raises:
            Exception: If access is illegal
        """
        success, error, _min_priv = self.validate_csr_access(
            csr, is_write=False
        )
        if not success:
            raise Exception(f"Illegal CSR read: {error}")
        return self.read_misc_reg(csr)

    def write_csr_validated(self, csr: int, value: int) -> None:
        """Write CSR with validation.

        Args:
            csr: CSR address
            value: Value to write

        Raises:
            Exception: If access is illegal
        """
        success, error, _min_priv = self.validate_csr_access(
            csr, is_write=True
        )
        if not success:
            raise Exception(f"Illegal CSR write: {error}")
        self.write_misc_reg(csr, value)

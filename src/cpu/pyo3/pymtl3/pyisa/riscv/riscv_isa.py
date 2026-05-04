"""
RISC-V ISA constants and state management.

Contains the RiscvISA class with register definitions, CSR addresses,
privilege levels, and processor state management.
"""

from .fp import (
    FFLAG_NV,
    FFLAG_DZ,
    FFLAG_OF,
    FFLAG_UF,
    FFLAG_NX,
)

class RiscvISA:
    """RISC-V ISA constants and helpers."""

    # Architecture type
    RV32 = 0
    RV64 = 1

    # Privilege levels
    PRV_U = 0
    PRV_S = 1
    PRV_M = 3

    # Misc register indices
    MISCREG_ISA = 0
    MISCREG_PRV = 1
    MISCREG_STATUS = 2
    MISCREG_VL = 0xC20
    MISCREG_VTYPE = 0xC21
    MISCREG_VLENB = 0xC22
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

    # FP exception flags (fflags CSR bits)
    FFLAG_NV = 0x10  # Invalid operation
    FFLAG_DZ = 0x08  # Divide by zero
    FFLAG_OF = 0x04  # Overflow
    FFLAG_UF = 0x02  # Underflow
    FFLAG_NX = 0x01  # Inexact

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
        self._csrs[self.MISCREG_VLENB] = 16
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
        CSR_MISA: (3, True, False, False, False),  # PRV_M, Read-only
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
    }

    def validate_csr_access(self, csr: int, is_write: bool) -> tuple:
        """Validate CSR access.

        Args:
            csr: CSR address
            is_write: True if this is a write access

        Returns:
            (success, error_message): success is True if access is valid
        """
        current_prv = self._csrs.get(self.MISCREG_PRV, self.PRV_M)

        # Check if CSR exists
        if csr not in self._CSR_INFO:
            # Unknown CSR - allow access (for future extensions)
            return (True, None)

        info = self._CSR_INFO[csr]
        min_priv, read_only, rv32_only, rv64_only, virtual = info

        # Check privilege level
        if current_prv < min_priv:
            return (
                False,
                f"CSR 0x{csr:03x} requires privilege {min_priv}, current is {current_prv}",
            )

        # Check read-only
        if is_write and read_only:
            return (False, f"CSR 0x{csr:03x} is read-only")

        # Check RV type compatibility
        if rv32_only and self.rv_type != self.RV32:
            return (False, f"CSR 0x{csr:03x} is RV32-only")
        if rv64_only and self.rv_type != self.RV64:
            return (False, f"CSR 0x{csr:03x} is RV64-only")

        return (True, None)

    def read_csr_validated(self, csr: int) -> int:
        """Read CSR with validation.

        Args:
            csr: CSR address

        Returns:
            CSR value

        Raises:
            Exception: If access is illegal
        """
        success, error = self.validate_csr_access(csr, is_write=False)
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
        success, error = self.validate_csr_access(csr, is_write=True)
        if not success:
            raise Exception(f"Illegal CSR write: {error}")
        self.write_misc_reg(csr, value)


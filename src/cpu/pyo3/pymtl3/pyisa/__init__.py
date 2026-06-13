"""PyISA - Python ISA generator and runtime for gem5."""

from .riscv.runtime import (
    BreakpointFault,
    ExecContext,
    Fault,
    IllegalInstFault,
    Instruction,
    SyscallFault,
    VirtualInstFault,
    bits,
    insertBits,
    replaceBits,
    rvSext,
    sext,
    zext,
)
from .riscv.phase_executor import (
    InstructionCategory,
    execute_phased,
    get_instruction_category,
    read_operands,
    write_results,
)

__all__ = [
    "Instruction",
    "Fault",
    "IllegalInstFault",
    "BreakpointFault",
    "SyscallFault",
    "VirtualInstFault",
    "ExecContext",
    "bits",
    "sext",
    "zext",
    "insertBits",
    "replaceBits",
    "rvSext",
    # Three-phase execution
    "InstructionCategory",
    "execute_phased",
    "get_instruction_category",
    "read_operands",
    "write_results",
]

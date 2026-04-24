"""
Trace Packet Definition for PyO3CPU Simple Pipeline

This module defines the trace packet structure used for checking
committed instructions against a reference CPU model.
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
    List,
    Optional,
)

from pymtl3 import *


@dataclass
class GPRAccess:
    """General Purpose Register access record"""

    reg_idx: int  # Register index (0-31)
    value: int  # Register value (64-bit)
    is_write: bool  # True if write, False if read


@dataclass
class FPRAccess:
    """Floating Point Register access record"""

    reg_idx: int  # Register index (0-31)
    value: int  # Register value (64-bit)
    is_write: bool  # True if write, False if read


@dataclass
class CSRAccess:
    """Control and Status Register access record"""

    csr_addr: int  # CSR address (12-bit)
    value: int  # CSR value (64-bit)
    is_write: bool  # True if write, False if read


@dataclass
class MemAccess:
    """Memory access record"""

    addr: int  # Memory address (64-bit)
    size: int  # Access size in bytes (1, 2, 4, 8)
    data: int  # Data value (for writes) or read value
    is_write: bool  # True if store, False if load


@dataclass
class TracePacket:
    """
    Trace packet for one committed instruction.

    This packet contains all information needed to verify a committed
    instruction against a reference model (checker CPU).
    """

    # Instruction identification
    pc: int  # Program counter (64-bit)
    inst: int  # Raw instruction (32-bit)

    # Instruction type info
    opcode: int  # Opcode (7-bit)
    rd: int  # Destination register (5-bit, 0 if none)
    rs1: int  # Source register 1 (5-bit, 0 if none)
    rs2: int  # Source register 2 (5-bit, 0 if none)
    funct3: int  # Funct3 field (3-bit)
    funct7: int  # Funct7 field (7-bit)

    # Register accesses
    gpr_accesses: List[GPRAccess]  # List of GPR accesses
    fpr_accesses: List[FPRAccess]  # List of FPR accesses
    csr_accesses: List[CSRAccess]  # List of CSR accesses

    # Memory accesses
    mem_accesses: List[MemAccess]  # List of memory accesses

    # Fault information
    fault: bool  # True if instruction caused a fault
    fault_type: str  # Type of fault (e.g., "page_fault", "illegal_inst")

    # System call info
    is_syscall: bool  # True if this is a system call
    syscall_num: int  # System call number (if is_syscall)
    syscall_args: List[int]  # System call arguments
    syscall_result: int  # System call result

    # Timing info (for reference)
    cycle: int  # Cycle number when committed

    def __init__(
        self,
        pc: int = 0,
        inst: int = 0,
        opcode: int = 0,
        rd: int = 0,
        rs1: int = 0,
        rs2: int = 0,
        funct3: int = 0,
        funct7: int = 0,
        gpr_accesses: Optional[List[GPRAccess]] = None,
        fpr_accesses: Optional[List[FPRAccess]] = None,
        csr_accesses: Optional[List[CSRAccess]] = None,
        mem_accesses: Optional[List[MemAccess]] = None,
        fault: bool = False,
        fault_type: str = "",
        is_syscall: bool = False,
        syscall_num: int = 0,
        syscall_args: Optional[List[int]] = None,
        syscall_result: int = 0,
        cycle: int = 0,
    ):
        self.pc = pc
        self.inst = inst
        self.opcode = opcode
        self.rd = rd
        self.rs1 = rs1
        self.rs2 = rs2
        self.funct3 = funct3
        self.funct7 = funct7
        self.gpr_accesses = gpr_accesses or []
        self.fpr_accesses = fpr_accesses or []
        self.csr_accesses = csr_accesses or []
        self.mem_accesses = mem_accesses or []
        self.fault = fault
        self.fault_type = fault_type
        self.is_syscall = is_syscall
        self.syscall_num = syscall_num
        self.syscall_args = syscall_args or []
        self.syscall_result = syscall_result
        self.cycle = cycle

    def to_dict(self) -> Dict[str, Any]:
        """Convert trace packet to dictionary for serialization"""
        return {
            "pc": self.pc,
            "inst": self.inst,
            "opcode": self.opcode,
            "rd": self.rd,
            "rs1": self.rs1,
            "rs2": self.rs2,
            "funct3": self.funct3,
            "funct7": self.funct7,
            "gpr_accesses": [
                {
                    "reg_idx": a.reg_idx,
                    "value": a.value,
                    "is_write": a.is_write,
                }
                for a in self.gpr_accesses
            ],
            "fpr_accesses": [
                {
                    "reg_idx": a.reg_idx,
                    "value": a.value,
                    "is_write": a.is_write,
                }
                for a in self.fpr_accesses
            ],
            "csr_accesses": [
                {
                    "csr_addr": a.csr_addr,
                    "value": a.value,
                    "is_write": a.is_write,
                }
                for a in self.csr_accesses
            ],
            "mem_accesses": [
                {
                    "addr": a.addr,
                    "size": a.size,
                    "data": a.data,
                    "is_write": a.is_write,
                }
                for a in self.mem_accesses
            ],
            "fault": self.fault,
            "fault_type": self.fault_type,
            "is_syscall": self.is_syscall,
            "syscall_num": self.syscall_num,
            "syscall_args": self.syscall_args,
            "syscall_result": self.syscall_result,
            "cycle": self.cycle,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TracePacket":
        """Create trace packet from dictionary"""
        packet = cls(
            pc=d.get("pc", 0),
            inst=d.get("inst", 0),
            opcode=d.get("opcode", 0),
            rd=d.get("rd", 0),
            rs1=d.get("rs1", 0),
            rs2=d.get("rs2", 0),
            funct3=d.get("funct3", 0),
            funct7=d.get("funct7", 0),
            fault=d.get("fault", False),
            fault_type=d.get("fault_type", ""),
            is_syscall=d.get("is_syscall", False),
            syscall_num=d.get("syscall_num", 0),
            syscall_args=d.get("syscall_args", []),
            syscall_result=d.get("syscall_result", 0),
            cycle=d.get("cycle", 0),
        )

        # Restore GPR accesses
        for a in d.get("gpr_accesses", []):
            packet.gpr_accesses.append(
                GPRAccess(
                    reg_idx=a["reg_idx"],
                    value=a["value"],
                    is_write=a["is_write"],
                )
            )

        # Restore FPR accesses
        for a in d.get("fpr_accesses", []):
            packet.fpr_accesses.append(
                FPRAccess(
                    reg_idx=a["reg_idx"],
                    value=a["value"],
                    is_write=a["is_write"],
                )
            )

        # Restore CSR accesses
        for a in d.get("csr_accesses", []):
            packet.csr_accesses.append(
                CSRAccess(
                    csr_addr=a["csr_addr"],
                    value=a["value"],
                    is_write=a["is_write"],
                )
            )

        # Restore memory accesses
        for a in d.get("mem_accesses", []):
            packet.mem_accesses.append(
                MemAccess(
                    addr=a["addr"],
                    size=a["size"],
                    data=a["data"],
                    is_write=a["is_write"],
                )
            )

        return packet

    def __repr__(self) -> str:
        """String representation for debugging"""
        return (
            f"TracePacket(pc=0x{self.pc:08x}, inst=0x{self.inst:08x}, "
            f"op=0x{self.opcode:02x}, rd={self.rd}, "
            f"gpr={len(self.gpr_accesses)}, mem={len(self.mem_accesses)}, "
            f"fault={self.fault}, syscall={self.is_syscall})"
        )


class TracePacketCL(Component):
    """
    PyMTL3 CL component for trace packet communication.

    This component provides a CL interface for sending trace packets
    from the simple pipeline to the checker CPU.
    """

    def construct(s):
        """Initialize trace packet interface"""
        # Caller interface - pipeline calls this to send trace packets
        s.trace_caller = CallerIfcCL(Type=None)

        # Trace packet buffer
        s.packet_buffer = None
        s.packet_ready = False

        @update_ff
        def up_trace():
            """Update trace packet buffer"""
            if s.reset:
                s.packet_buffer = None
                s.packet_ready = False

    def send_trace_packet(s, packet: TracePacket):
        """
        Send a trace packet through the interface.

        Args:
            packet: TracePacket to send
        """
        if s.trace_caller.rdy():
            s.trace_caller(packet.to_dict())
            return True
        return False

    def has_packet(s) -> bool:
        """Check if there's a packet ready to be sent"""
        return s.packet_ready

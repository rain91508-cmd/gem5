"""
RISC-V Instruction Executor using PyISA generated code

This module provides instruction decoding and execution using
the generated PyISA RISC-V decoder and execution context.
"""

import sys
import os

# Add pyisa paths - need parent of pyisa directory
_pyisa_parent = os.path.dirname(__file__)
if _pyisa_parent not in sys.path:
    sys.path.insert(0, _pyisa_parent)

# Also add out directory for generated riscv module
_pyisa_out_path = os.path.join(_pyisa_parent, 'pyisa', 'out')
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

from pyisa.riscv.runtime import (
    RiscvISA,
    RV64,
    MachInstWrapper,
)
from riscv.decoder import Decoder as PyISADecoder
from riscv.isa_header import *

from .trace_packet import MemAccess
from .pyisa_exec_context import PipelineExecContext

# Import unified_print from gem5_bridge for debug output
try:
    from .gem5_bridge import unified_print
except ImportError:
    def unified_print(*args):
        print("[RISCVExecutorPyISA]", *args)


class RISCVExecutorPyISA:
    """
    RISC-V Instruction Executor using PyISA generated code

    Handles instruction decoding and execution using the generated
    PyISA decoder and execution context.
    """

    def __init__(self, pipeline, bridge=None):
        """
        Args:
            pipeline: Reference to SimplePipelineCL for register access
            bridge: Reference to Gem5PyO3CPUBridge for memory access (optional)
        """
        self.pipeline = pipeline
        self.bridge = bridge  # Reference to gem5 bridge for memory access
        self.decoder = PyISADecoder()
        self.isa = RiscvISA(RV64)
        
        # Create execution context (will be refreshed per instruction)
        self.xc = None

    def decode_instruction(self, inst):
        """
        Decode a RISC-V instruction using the PyISA generated decoder.

        Args:
            inst: 32-bit instruction word

        Returns:
            tuple: (decoded_inst, decoded_fields) where decoded_inst is the
                   instruction object from the generated decoder, and
                   decoded_fields is a dict with instruction fields
        """
        # Use rv_type=1 for RV64 (PyISA encoding)
        rv_type = 1
        
        # Decode using the PyISA generated decoder
        decoded_inst = self.decoder.decode_inst(inst, rv_type)
        
        # Extract fields from instruction for compatibility
        opcode = inst & 0x7F
        rd = (inst >> 7) & 0x1F
        rs1 = (inst >> 15) & 0x1F
        rs2 = (inst >> 20) & 0x1F
        funct3 = (inst >> 12) & 0x7
        funct7 = (inst >> 25) & 0x7F

        # Sign-extended immediate values
        imm_i = self.sext((inst >> 20) & 0xFFF, 12)
        imm_s = self.sext(((inst >> 25) << 5) | ((inst >> 7) & 0x1F), 12)
        imm_b = self.sext(
            (((inst >> 31) & 0x1) << 12)
            | (((inst >> 7) & 0x1) << 11)
            | (((inst >> 25) & 0x3F) << 5)
            | (((inst >> 8) & 0xF) << 1),
            13,
        )
        imm_u = (inst >> 12) << 12
        imm_j = self.sext(
            (((inst >> 31) & 0x1) << 20)
            | (((inst >> 12) & 0xFF) << 12)
            | (((inst >> 20) & 0x1) << 11)
            | (((inst >> 21) & 0x3FF) << 1),
            21,
        )

        decoded_fields = {
            "opcode": opcode,
            "rd": rd,
            "rs1": rs1,
            "rs2": rs2,
            "funct3": funct3,
            "funct7": funct7,
            "imm_i": imm_i,
            "imm_s": imm_s,
            "imm_b": imm_b,
            "imm_u": imm_u,
            "imm_j": imm_j,
        }

        return decoded_inst, decoded_fields

    def execute(self, inst, pc, reg_file):
        """
        Execute a RISC-V instruction using PyISA generated code.

        Args:
            inst: 32-bit instruction word
            pc: Current program counter
            reg_file: Register file array

        Returns:
            dict with execution results:
                - result: ALU result
                - next_pc: Next PC value
                - branch_taken: Whether branch was taken
                - mem_access: Memory access info (for loads/stores)
                - is_syscall: Whether this is a system call
                - syscall_num: System call number
                - halted: Whether CPU should halt
        """
        decoded_inst, decoded = self.decode_instruction(inst)
        
        # Create execution context for this instruction (with bridge for gem5 memory access)
        self.xc = PipelineExecContext(self.pipeline, self.isa, self.bridge)
        self.xc.set_pc(pc)
        
        # Copy register file to execution context
        for i in range(32):
            self.xc.set_int_reg(i, reg_file[i])
        
        # Get mnemonic
        mnemonic = getattr(decoded_inst, 'mnemonic', 'unknown')
        unified_print(f"PYISA EXEC: pc={pc:x} inst={inst:08x} {mnemonic}")
        
        result = 0
        next_pc = (pc + 4) & 0xFFFFFFFFFFFFFFFF
        branch_taken = False
        mem_access = None
        is_syscall = False
        syscall_num = 0
        halted = False
        
        # Check if this is a system instruction
        opcode = decoded["opcode"]
        funct3 = decoded["funct3"]
        funct7 = decoded["funct7"]
        
        # Handle ECALL/EBREAK specially
        if opcode == 0x73:  # System
            if funct3 == 0 and funct7 == 0:
                # ECALL
                is_syscall = True
                syscall_num = reg_file[17]  # a7
                result, halted = self.execute_ecall(reg_file)
            elif funct3 == 0 and funct7 == 1:
                # EBREAK
                unified_print(f"EBREAK at pc={pc:x}")
                halted = True
        else:
            # Try to execute using the generated instruction's execute method
            try:
                # Set NPC before execution
                self.xc.set_npc(next_pc)
                
                # Execute the instruction
                decoded_inst.execute(self.xc)
                
                # Get result from execution context
                # For instructions that write to rd, the value should be
                # captured from the execution context
                result = self.xc.get_int_reg(decoded["rd"])
                
                # Check if branch was taken by comparing NPC
                actual_npc = self.xc.get_npc()
                if actual_npc != next_pc:
                    next_pc = actual_npc
                    branch_taken = True
                
                # Update register file from execution context
                for i in range(32):
                    reg_file[i] = self.xc.get_int_reg(i)
                
                unified_print(f"  Executed: {mnemonic} -> x{decoded['rd']}={result:x}")
                
            except Exception as e:
                unified_print(f"  Execution error: {e}")
                # Fall back to manual execution for unsupported instructions
                result, next_pc, branch_taken, mem_access = self.fallback_execute(
                    inst, decoded, pc, reg_file
                )
        
        return {
            "result": result,
            "next_pc": next_pc,
            "branch_taken": branch_taken,
            "mem_access": mem_access,
            "is_syscall": is_syscall,
            "syscall_num": syscall_num,
            "halted": halted,
        }
    
    def fallback_execute(self, inst, decoded, pc, reg_file):
        """
        Fallback execution for instructions not yet supported by PyISA.
        """
        opcode = decoded["opcode"]
        rd = decoded["rd"]
        rs1 = decoded["rs1"]
        rs2 = decoded["rs2"]
        funct3 = decoded["funct3"]
        funct7 = decoded["funct7"]
        
        rs1_val = reg_file[rs1]
        rs2_val = reg_file[rs2]
        
        result = 0
        next_pc = pc + 4
        branch_taken = False
        mem_access = None
        
        # Simple ALU operations
        if opcode == 0x33:  # R-type
            if funct7 == 0x00:
                if funct3 == 0x0:  # ADD
                    result = (rs1_val + rs2_val) & 0xFFFFFFFFFFFFFFFF
                elif funct3 == 0x1:  # SLL
                    result = (rs1_val << (rs2_val & 0x3F)) & 0xFFFFFFFFFFFFFFFF
                elif funct3 == 0x4:  # XOR
                    result = rs1_val ^ rs2_val
                elif funct3 == 0x5:  # SRL
                    result = (rs1_val >> (rs2_val & 0x3F)) & 0xFFFFFFFFFFFFFFFF
                elif funct3 == 0x6:  # OR
                    result = rs1_val | rs2_val
                elif funct3 == 0x7:  # AND
                    result = rs1_val & rs2_val
            elif funct7 == 0x20:
                if funct3 == 0x0:  # SUB
                    result = (rs1_val - rs2_val) & 0xFFFFFFFFFFFFFFFF
        
        elif opcode == 0x13:  # I-type ALU
            if funct3 == 0x0:  # ADDI
                result = (rs1_val + decoded["imm_i"]) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x4:  # XORI
                result = rs1_val ^ decoded["imm_i"]
            elif funct3 == 0x6:  # ORI
                result = rs1_val | decoded["imm_i"]
            elif funct3 == 0x7:  # ANDI
                result = rs1_val & decoded["imm_i"]
        
        elif opcode == 0x03:  # Loads
            mem_access = self.execute_load(funct3, rs1_val, decoded["imm_i"], rd)
        
        elif opcode == 0x23:  # Stores
            mem_access = self.execute_store(funct3, rs1_val, rs2_val, decoded["imm_s"])
        
        elif opcode == 0x63:  # Branches
            next_pc, branch_taken = self.execute_branch(
                funct3, rs1_val, rs2_val, pc, decoded["imm_b"]
            )
        
        elif opcode == 0x6F:  # JAL
            result = (pc + 4) & 0xFFFFFFFFFFFFFFFF
            next_pc = (pc + decoded["imm_j"]) & 0xFFFFFFFFFFFFFFFF
            branch_taken = True
        
        elif opcode == 0x67:  # JALR
            result = (pc + 4) & 0xFFFFFFFFFFFFFFFF
            next_pc = (rs1_val + decoded["imm_i"]) & ~1
            next_pc = next_pc & 0xFFFFFFFFFFFFFFFF
            branch_taken = True
        
        elif opcode == 0x37:  # LUI
            result = decoded["imm_u"]
        
        elif opcode == 0x17:  # AUIPC
            result = pc + decoded["imm_u"]
        
        return result, next_pc, branch_taken, mem_access

    def execute_load(self, funct3, rs1_val, imm, rd):
        """Execute load instruction - returns memory access info"""
        addr = (rs1_val + imm) & 0xFFFFFFFFFFFFFFFF

        size_map = {0: 1, 1: 2, 2: 4, 3: 8, 4: 1, 5: 2}
        size = size_map.get(funct3, 8)

        unified_print(
            f"LOAD: rs1_val={rs1_val:x} imm={imm:x} addr={addr:x} size={size} rd={rd}"
        )

        return MemAccess(
            addr=addr,
            size=size,
            data=0,
            is_write=False,
        )

    def execute_store(self, funct3, rs1_val, rs2_val, imm):
        """Execute store instruction - returns memory access info"""
        addr = (rs1_val + imm) & 0xFFFFFFFFFFFFFFFF

        size_map = {0: 1, 1: 2, 2: 4, 3: 8}
        size = size_map.get(funct3, 8)

        data = rs2_val & ((1 << (size * 8)) - 1)

        unified_print(f"STORE: addr={addr:x} size={size} data={data:x}")

        return MemAccess(addr=addr, size=size, data=data, is_write=True)

    def execute_branch(self, funct3, rs1_val, rs2_val, pc, imm):
        """Execute branch instruction"""
        rs1_signed = self.signed(rs1_val, 64)
        rs2_signed = self.signed(rs2_val, 64)

        take_branch = False
        if funct3 == 0x0:  # BEQ
            take_branch = rs1_val == rs2_val
        elif funct3 == 0x1:  # BNE
            take_branch = rs1_val != rs2_val
        elif funct3 == 0x4:  # BLT
            take_branch = rs1_signed < rs2_signed
        elif funct3 == 0x5:  # BGE
            take_branch = rs1_signed >= rs2_signed
        elif funct3 == 0x6:  # BLTU
            take_branch = rs1_val < rs2_val
        elif funct3 == 0x7:  # BGEU
            take_branch = rs1_val >= rs2_val

        if take_branch:
            return pc + imm, True
        else:
            return pc + 4, False

    def execute_ecall(self, reg_file):
        """Execute ECALL instruction - system call"""
        syscall_num = reg_file[17]  # a7
        a0 = reg_file[10]  # arg0
        a1 = reg_file[11]  # arg1
        a2 = reg_file[12]  # arg2

        unified_print(
            f"ECALL: syscall={syscall_num} a0={a0:x} a1={a1:x} a2={a2:x}"
        )

        result = 0
        halted = False

        if syscall_num == 64:  # sys_write
            if a0 == 1 or a0 == 2:  # stdout/stderr
                result = a2
        elif syscall_num == 93:  # sys_exit
            unified_print(f"EXIT: code={a0}")
            halted = True
        elif syscall_num == 214:  # sys_brk
            result = a0 if a0 != 0 else 0x10000000
        elif syscall_num == 96 or syscall_num == 290:  # sys_exit_group
            unified_print(f"EXIT_GROUP: code={a0}")
            halted = True
        elif syscall_num == 172:  # sys_getpid
            result = 1
        elif syscall_num == 178:  # sys_gettid
            result = 1
        else:
            unified_print(f"UNHANDLED SYSCALL: {syscall_num}")
            result = 0

        return result, halted

    def sext(self, val, bits):
        """Sign-extend a value to 64 bits"""
        if val & (1 << (bits - 1)):
            return val | (~((1 << bits) - 1) & 0xFFFFFFFFFFFFFFFF)
        return val

    def signed(self, val, bits):
        """Convert unsigned to signed"""
        if val & (1 << (bits - 1)):
            return val - (1 << bits)
        return val

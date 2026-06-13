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
    MachInstWrapper,
)
from riscv.decoder import Decoder as PyISADecoder
from riscv.isa_header import *

from .pyisa_exec_context import PipelineExecContext
from .trace_packet import MemAccess

# Import unified_print from utils for debug output
from .utils import unified_print


class RISCVExecutorPyISA:
    """
    RISC-V Instruction Executor using PyISA generated code

    Handles instruction decoding and execution using the generated
    PyISA decoder and execution context.
    """

    def __init__(self, pipeline, bridge=None, use_phased=False):
        """
        Args:
            pipeline: Reference to SimplePipelineCL for register access
            bridge: Reference to Gem5PyO3CPUBridge for memory access (optional)
            use_phased: If True, use three-phase execute_phased() instead of
                        monolithic execute() for instruction execution
        """
        self.pipeline = pipeline
        self.bridge = bridge  # Reference to gem5 bridge for memory access
        self.decoder = PyISADecoder()
        self.isa = RiscvISA(RiscvISA.RV64)
        self.use_phased = use_phased
        
        # Create execution context (will be refreshed per instruction)
        self.xc = None
        
        # Persist LR reservation across instructions (for LR/SC atomic operations)
        self.lr_reservation = None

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
        rv_type = 1

        decoded_inst = self.decoder.decode_inst(inst, rv_type)

        machInst = decoded_inst.machInst
        is_compressed = (inst & 0x3) != 0x3

        mnemonic = decoded_inst.mnemonic

        funct3_map = {
            'lb': 0, 'lh': 1, 'lw': 2, 'ld': 3,
            'lbu': 4, 'lhu': 5, 'lwu': 6,
            'sb': 0, 'sh': 1, 'sw': 2, 'sd': 3,
            'flw': 2, 'fld': 3, 'fsw': 2, 'fsd': 3,
            'c_lw': 2, 'c_ld': 3, 'c_lbu': 4, 'c_lhu': 5,
            'c_sw': 2, 'c_sd': 3, 'c_sb': 0, 'c_sh': 1,
            'c_lwsp': 2, 'c_ldsp': 3,
            'c_swsp': 2, 'c_sdsp': 3,
            'c_flwsp': 2, 'c_fldsp': 3,
            'c_fswsp': 2, 'c_fsdsp': 3,
        }

        opcode_map = {
            'lb': 0x03, 'lh': 0x03, 'lw': 0x03, 'ld': 0x03,
            'lbu': 0x03, 'lhu': 0x03, 'lwu': 0x03,
            'sb': 0x23, 'sh': 0x23, 'sw': 0x23, 'sd': 0x23,
            'flw': 0x07, 'fld': 0x07, 'fsw': 0x27, 'fsd': 0x27,
            'c_lw': 0x03, 'c_ld': 0x03, 'c_lbu': 0x03, 'c_lhu': 0x03,
            'c_sw': 0x23, 'c_sd': 0x23, 'c_sb': 0x23, 'c_sh': 0x23,
            'c_lwsp': 0x03, 'c_ldsp': 0x03,
            'c_swsp': 0x23, 'c_sdsp': 0x23,
            'c_flwsp': 0x07, 'c_fldsp': 0x07,
            'c_fswsp': 0x27, 'c_fsdsp': 0x27,
        }

        if is_compressed:
            quadrant = QUADRANT(machInst)
            if quadrant == 0:
                rd = RP2(machInst) + 8
                rs1 = RP1(machInst) + 8
                rs2 = RP2(machInst) + 8
            elif quadrant == 2:
                copcode = COPCODE(machInst)
                if copcode in (2, 3):
                    rd = RC1(machInst)
                    rs1 = 2
                    rs2 = 0
                elif copcode == 4:
                    cfunct2high = CFUNCT2HIGH(machInst)
                    if cfunct2high in (0, 1, 2):
                        # c_srli, c_srai, c_andi (quadrant 2)
                        # These use RP1+8 (x8-x15), not RC1
                        rd = RP1(machInst) + 8
                        rs1 = RP1(machInst) + 8
                        rs2 = 0
                    else:
                        # cfunct2high == 3: c_subw/c_addw (RV64 only)
                        if CFUNCT1(machInst):
                            # c_addw
                            rd = RC1(machInst)
                            rs1 = RC1(machInst)
                            rs2 = RC2(machInst)
                        else:
                            # c_subw
                            rd = RC1(machInst)
                            rs1 = RC1(machInst)
                            rs2 = RC2(machInst)
                elif copcode in (6, 7):
                    rd = 0
                    rs1 = 2
                    rs2 = RC2(machInst)
                else:
                    rd = RC1(machInst)
                    rs1 = RC1(machInst)
                    rs2 = 0
            else:
                copcode = COPCODE(machInst)
                if copcode == 4:
                    cfunct2high = CFUNCT2HIGH(machInst)
                    if cfunct2high in (0, 1, 2):
                        # c_srli, c_srai, c_andi
                        # These use RP1+8 (x8-x15), not RC1
                        rd = RP1(machInst) + 8
                        rs1 = RP1(machInst) + 8
                        rs2 = 0
                    else:
                        # cfunct2high == 3: c_sub/c_xor/c_or/c_and vs c_subw/c_addw
                        if CFUNCT1(machInst):
                            # c_subw, c_addw (RV64)
                            rd = RC1(machInst)
                            rs1 = RC1(machInst)
                            rs2 = RC2(machInst)
                        else:
                            # c_sub, c_xor, c_or, c_and
                            rd = RP1(machInst) + 8
                            rs1 = RP1(machInst) + 8
                            rs2 = RP2(machInst) + 8
                elif copcode in (6, 7):
                    rs1 = RP1(machInst) + 8
                    rd = 0
                    rs2 = 0
                else:
                    rd = RC1(machInst)
                    rs1 = RC1(machInst)
                    rs2 = 0

            funct3 = funct3_map.get(mnemonic, 0)
            funct7 = 0
            opcode = opcode_map.get(mnemonic, 0x02 | (quadrant >> 1))
        else:
            rd = RD(machInst)
            rs1 = RS1(machInst)
            rs2 = RS2(machInst)
            funct3 = FUNCT3(machInst)
            funct7 = FUNCT7(machInst)
            opcode = inst & 0x7F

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
        
        # Persist LR reservation from previous instructions
        self.xc.lr_reservation = self.lr_reservation
        
        # Copy register file to execution context
        for i in range(32):
            self.xc.set_int_reg(i, reg_file[i])
        
        # Get mnemonic
        mnemonic = getattr(decoded_inst, 'mnemonic', 'unknown')
        unified_print(f"PYISA EXEC: pc={pc:x} inst={inst:08x} {mnemonic}")
        
        result = 0
        # Determine next PC based on instruction type (compressed = +2, standard = +4)
        is_compressed = (inst & 0x3) != 0x3
        pc_increment = 2 if is_compressed else 4
        next_pc = (pc + pc_increment) & 0xFFFFFFFFFFFFFFFF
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
                result, halted = self.execute_ecall(reg_file, self.bridge)
            elif funct3 == 0 and funct7 == 1:
                # EBREAK
                unified_print(f"EBREAK at pc={pc:x}")
                halted = True
        else:
            # Try to execute using the generated instruction's execute method
            try:
                # Set NPC before execution
                self.xc.set_npc(next_pc)
                
                # Clear any previous memory access record
                self.xc.clear_last_mem_access()
                
                # Check if this is a load/store instruction that needs split-phase execution
                # This includes standard loads/stores and compressed loads/stores
                is_load = (opcode == 0x03) or getattr(decoded_inst, 'IsLoad', False)
                is_store = (opcode == 0x23) or getattr(decoded_inst, 'IsStore', False)
                
                if is_load or is_store:
                    # Enable deferred mode for split-phase execution
                    # The instruction will calculate address but not access memory
                    self.xc.set_deferred_mode(True)
                    unified_print(f"  Deferred mode enabled for {mnemonic}")
                
                # Execute the instruction
                if self.use_phased:
                    decoded_inst.execute_phased(self.xc)
                else:
                    decoded_inst.execute(self.xc)
                
                # Check if a deferred request was generated
                deferred_request = self.xc.get_deferred_request()
                if deferred_request:
                    addr, size, is_write, data = deferred_request
                    mem_access = MemAccess(addr=addr, size=size, data=data, is_write=is_write)
                    unified_print(f"  Deferred {('STORE' if is_write else 'LOAD')}: addr={addr:x} size={size}")
                    
                    # For deferred loads, don't update register file yet
                    # The pipeline will handle the async request and complete later
                    if is_write:
                        # For stores, we can update the register file (no dest register)
                        for i in range(32):
                            reg_file[i] = self.xc.get_int_reg(i)
                    else:
                        # For loads, only copy non-destination registers
                        # Destination register will be written when response arrives
                        for i in range(32):
                            if i != decoded["rd"]:
                                reg_file[i] = self.xc.get_int_reg(i)
                        # Result is temporary (0) - will be updated when response arrives
                        result = 0
                else:
                    # Normal execution (no deferred request)
                    # Get result from execution context
                    result = self.xc.get_int_reg(decoded["rd"])
                    
                    # Check if branch was taken by comparing NPC
                    actual_npc = self.xc.get_npc()
                    if actual_npc != next_pc:
                        next_pc = actual_npc
                        branch_taken = True
                    
                    # Update register file from execution context
                    for i in range(32):
                        reg_file[i] = self.xc.get_int_reg(i)
                    
                    # Get memory access info from execution context
                    mem_access = self.xc.get_last_mem_access()
                    if mem_access:
                        op_type = "STORE" if mem_access.is_write else "LOAD"
                        unified_print(f"  Executed: {mnemonic} -> {op_type} addr={mem_access.addr:x}")
                    else:
                        unified_print(f"  Executed: {mnemonic} -> x{decoded['rd']}={result:x}")
                
            except Exception as e:
                unified_print(f"  Execution error: {e}")
                import traceback
                unified_print(traceback.format_exc())
                # Fall back to manual execution for unsupported instructions
                result, next_pc, branch_taken, mem_access = self.fallback_execute(
                    inst, decoded, pc, reg_file
                )
        
        # Save LR reservation back to executor for persistence across instructions
        self.lr_reservation = self.xc.lr_reservation
        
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
            mem_access = self.execute_load(funct3, rs1_val, decoded["imm_i"], rd, pc)
        
        elif opcode == 0x23:  # Stores
            mem_access = self.execute_store(funct3, rs1_val, rs2_val, decoded["imm_s"], pc)
        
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

    def execute_ecall(self, reg_file, gem5_bridge=None):
        """Execute ECALL instruction - system call
        
        Tries to delegate to C++ workload implementation first.
        Falls back to Python-only implementation if C++ is not available.
        """
        # Try to delegate to C++ if bridge is available
        if gem5_bridge and hasattr(gem5_bridge, 'execute_syscall'):
            try:
                # Convert reg_file list to dict format expected by C++
                reg_dict = {str(i): val for i, val in enumerate(reg_file)}
                
                # Call C++ implementation
                result_dict = gem5_bridge.execute_syscall(
                    reg_file[17],  # syscall number in a7
                    reg_dict
                )
                
                # Update Python registers with C++ results
                updated_regs = result_dict["updated_regs"]
                for i in range(32):
                    reg_file[i] = updated_regs[str(i)]
                
                halted = result_dict["halted"]
                result = result_dict["result"]
                
                # Log the syscall for debugging
                syscall_num = reg_file[17]
                a0 = reg_file[10]
                a1 = reg_file[11]
                a2 = reg_file[12]
                unified_print(
                    f"ECALL (C++): syscall={syscall_num} a0={a0:x} a1={a1:x} a2={a2:x} result={result:x} halted={halted}"
                )
                
                return result, halted
            except Exception as e:
                unified_print(f"C++ syscall delegation failed: {e}, falling back to Python")
                # Fall through to Python-only implementation below
        
        # Fallback: Python-only syscall handling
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

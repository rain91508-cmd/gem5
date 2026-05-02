"""
PyMTL3 Cycle-Level (CL) Simple Pipeline CPU with System Call Support

This module implements a simple 3-stage pipeline CPU with:
- Fetch: Fetch instruction from memory
- Execute: Execute instruction (ALU operation, system calls)
- Writeback: Write result back to register file
- Trace: Generate trace packets for committed instructions

Uses CL interfaces for instruction fetch and data access.
Supports RISC-V Linux system calls for running real programs.
"""

import os
import sys
# Add pyisa paths before any imports
_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)
_pyisa_out_path = os.path.join(_pymtl3_dir, 'pyisa', 'out')
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

from pymtl3 import *

from .riscv_executor_pyisa import RISCVExecutorPyISA
from .trace_packet import (
    GPRAccess,
    MemAccess,
    TracePacket,
)

# Import unified_print from utils for debug output
from .utils import unified_print


class SimplePipelineCL(Component):
    """
    Simple 3-stage pipeline CPU with CL interfaces and system call support.

    Stages:
    1. Fetch: Fetch instruction from memory via ifetch interface
    2. Execute: Decode and execute instruction (including system calls)
    3. Writeback: Write result to register file

    Interfaces:
    - ifetch_request: CallerIfcCL - Request instruction fetch
    - ifetch_response: CalleeIfcCL - Receive instruction
    - dmem_request: CallerIfcCL - Request data memory access
    - dmem_response: CalleeIfcCL - Receive data response
    """

    def construct(s, bridge=None):
        """Initialize pipeline with CL interfaces
        
        Args:
            bridge: Gem5PyO3CPUBridge instance for gem5 memory access (optional)
        """
        
        # Store bridge reference for memory access
        s.bridge = bridge

        # Instruction fetch interfaces
        s.ifetch_request = CallerIfcCL(Type=None)

        def ifetch_resp_method(resp_dict):
            s.handle_ifetch_response(resp_dict)

        def ifetch_resp_rdy():
            return s.ifetch_resp_ready

        s.ifetch_response = CalleeIfcCL(
            method=ifetch_resp_method, rdy=ifetch_resp_rdy
        )

        # Data memory interfaces
        s.dmem_request = CallerIfcCL(Type=None)

        def dmem_resp_method(resp_dict):
            s.handle_dmem_response(resp_dict)

        def dmem_resp_rdy():
            return s.dmem_resp_ready

        s.dmem_response = CalleeIfcCL(
            method=dmem_resp_method, rdy=dmem_resp_rdy
        )

        # Trace interface for checker CPU
        s.trace_request = CallerIfcCL(Type=None)

        # Pipeline state
        s.pc = 0
        s.reg_file = [0] * 32

        # Pipeline registers
        s.fetch_pc = 0
        s.fetch_valid = False

        s.decode_pc = 0
        s.decode_inst = 0
        s.decode_valid = False
        s.is_compressed_inst = False

        s.wb_rd = 0
        s.wb_result = 0
        s.wb_valid = False

        # Interface ready signals
        s.ifetch_resp_ready = True
        s.dmem_resp_ready = True

        # Pending requests
        s.ifetch_pending = False
        s.dmem_pending = False

        # Split fetch state for unaligned 32-bit instructions
        s.split_fetch_upper = 0  # Upper 16 bits of unaligned instruction
        s.split_fetch_pc = 0     # PC of unaligned instruction
        s.split_fetch_pending = False

        # Load/Store state
        s.load_pending = False
        s.load_rd = 0
        s.store_pending = False

        # Saved trace state for deferred stores
        s.store_trace_pc = 0
        s.store_trace_inst = 0
        s.store_trace_opcode = 0
        s.store_trace_rs1 = 0
        s.store_trace_rs2 = 0
        s.store_trace_funct3 = 0
        s.store_trace_funct7 = 0
        s.store_trace_rs1_val = 0
        s.store_trace_rs2_val = 0
        s.store_trace_is_compressed = False

        # System call state
        s.syscall_pending = False
        s.syscall_result = 0
        s.syscall_rd = 0

        # Program state
        s.halted = False

        # Trace packet state - track current instruction for tracing
        s.trace_pc = 0
        s.trace_inst = 0
        s.trace_opcode = 0
        s.trace_rd = 0
        s.trace_rs1 = 0
        s.trace_rs2 = 0
        s.trace_funct3 = 0
        s.trace_funct7 = 0
        s.trace_rs1_val = 0
        s.trace_rs2_val = 0
        s.trace_mem_access = None  # For loads/stores
        s.trace_is_syscall = False
        s.trace_syscall_num = 0
        s.trace_is_branch = False
        s.trace_branch_taken = False
        s.trace_branch_target = 0
        s.trace_pending = False
        s.trace_is_store = False  # Track if current instruction is a store

        # Instruction executor - use PyISA generated decoder
        unified_print("Using PyISA generated decoder and executor")
        s.executor = RISCVExecutorPyISA(s, s.bridge)

        @update_ff
        def up_pipeline():
            """Main pipeline state machine"""
            if s.reset:
                s.reset_pipeline()
            else:
                s.tick_pipeline()

    def reset_pipeline(s):
        """Reset pipeline state - but NOT register file (registers are initialized by gem5)"""
        s.pc = 0
        # Don't reset reg_file - it's initialized by gem5 from ThreadContext
        # s.reg_file = [0] * 32
        # s.reg_file[0] = 0  # x0 is always 0

        s.fetch_pc = 0
        s.fetch_valid = False

        s.decode_pc = 0
        s.decode_inst = 0
        s.decode_valid = False
        s.is_compressed_inst = False

        s.wb_rd = 0
        s.wb_result = 0
        s.wb_valid = False

        s.ifetch_pending = False
        s.dmem_pending = False
        s.load_pending = False
        s.store_pending = False
        s.syscall_pending = False
        s.halted = False

    def tick_pipeline(s):
        """Execute one pipeline cycle"""
        if s.halted:
            return

        # Stage 3: Writeback
        s.stage_writeback()

        # Stage 2: Execute
        s.stage_execute()

        # Stage 1: Fetch
        s.stage_fetch()

    def stage_writeback(s):
        """Writeback stage - write results to register file and generate trace"""
        if s.wb_valid:
            if s.wb_rd != 0:  # x0 is always 0
                s.reg_file[s.wb_rd] = s.wb_result & 0xFFFFFFFFFFFFFFFF
                unified_print(f"WB: x{s.wb_rd} = {s.wb_result:x}")

            # Generate trace packet for committed instruction
            # Skip load/store instructions - they generate trace in handle_dmem_response
            # when memory operation completes (to include correct data/fault status)
            # Also skip stores which generate trace when deferred
            if not s.trace_mem_access and not s.trace_is_store:
                s.generate_trace_packet()

            s.wb_valid = False

    def generate_trace_packet(s):
        """Generate and send trace packet for committed instruction"""
        # Create GPR accesses list
        gpr_accesses = []

        # Add source register reads
        if s.trace_rs1 != 0:
            gpr_accesses.append(
                GPRAccess(
                    reg_idx=s.trace_rs1, value=s.trace_rs1_val, is_write=False
                )
            )
        if s.trace_rs2 != 0:
            gpr_accesses.append(
                GPRAccess(
                    reg_idx=s.trace_rs2, value=s.trace_rs2_val, is_write=False
                )
            )

        # Add destination register write
        if s.wb_rd != 0:
            gpr_accesses.append(
                GPRAccess(reg_idx=s.wb_rd, value=s.wb_result, is_write=True)
            )

        # Create memory accesses list
        mem_accesses = []
        if s.trace_mem_access is not None:
            mem_accesses.append(s.trace_mem_access)

        # Create trace packet
        packet = TracePacket(
            pc=s.trace_pc,
            inst=s.trace_inst,
            opcode=s.trace_opcode,
            rd=s.wb_rd,
            rs1=s.trace_rs1,
            rs2=s.trace_rs2,
            funct3=s.trace_funct3,
            funct7=s.trace_funct7,
            gpr_accesses=gpr_accesses,
            fpr_accesses=[],  # No FPR support yet
            csr_accesses=[],  # No CSR tracing yet
            mem_accesses=mem_accesses,
            fault=False,
            fault_type="",
            is_syscall=s.trace_is_syscall,
            syscall_num=s.trace_syscall_num if s.trace_is_syscall else 0,
            syscall_args=(
                [s.trace_rs1_val, s.trace_rs2_val]
                if s.trace_is_syscall
                else []
            ),
            syscall_result=s.wb_result if s.trace_is_syscall else 0,
            is_branch=s.trace_is_branch,
            branch_taken=s.trace_branch_taken,
            branch_target=s.trace_branch_target,
            is_compressed=s.is_compressed_inst,
            cycle=0,  # Will be filled by bridge
        )

        # Send trace packet through interface
        if s.trace_request.rdy():
            s.trace_request(packet.to_dict())
            unified_print(
                f"TRACE: pc={s.trace_pc:x} op={s.trace_opcode:02x} rd={s.wb_rd}"
            )

        # Clear trace state
        s.trace_mem_access = None
        s.trace_is_syscall = False

    def stage_execute(s):
        """Execute stage - decode and execute instruction using RISCVExecutor"""
        if s.load_pending:
            # Waiting for load response
            return

        if s.store_pending:
            # Store is in progress - generate trace and complete
            s.wb_rd = 0  # Stores don't write to registers
            s.wb_result = 0
            s.wb_valid = True
            s.store_pending = False
            return

        if s.syscall_pending:
            # System call is being handled
            s.wb_rd = s.syscall_rd
            s.wb_result = s.syscall_result
            s.wb_valid = True
            s.syscall_pending = False
            return

        if s.decode_valid:
            inst = s.decode_inst
            pc = s.decode_pc

            # Use RISCVExecutor to decode the instruction
            decoded_inst, decoded = s.executor.decode_instruction(inst)

            # Capture trace information for this instruction
            s.trace_pc = pc
            s.trace_inst = inst
            s.trace_opcode = decoded["opcode"]
            s.trace_rd = decoded["rd"]
            s.trace_rs1 = decoded["rs1"]
            s.trace_rs2 = decoded["rs2"]
            s.trace_funct3 = decoded["funct3"]
            s.trace_funct7 = decoded["funct7"]
            s.trace_rs1_val = s.reg_file[decoded["rs1"]]
            s.trace_rs2_val = s.reg_file[decoded["rs2"]]
            s.trace_mem_access = None
            s.trace_is_syscall = False
            s.trace_syscall_num = 0
            s.trace_is_branch = False
            s.trace_branch_taken = False
            s.trace_branch_target = 0
            s.trace_is_store = False

            # Get opcode for instruction type detection
            opcode = decoded["opcode"]

            # Determine PC increment based on instruction type
            pc_increment = 2 if s.is_compressed_inst else 4

            # Execute the instruction using PyISA executor
            # PyISA supports both standard (32-bit) and compressed (16-bit) instructions
            # including loads, stores, branches, etc.
            if s.is_compressed_inst:
                unified_print(
                    f"COMPRESSED: pc={pc:x} inst={inst:04x} - executing via PyISA"
                )

            exec_result = s.executor.execute(inst, pc, s.reg_file)

            # Capture memory access information from execution context
            # This works for all instructions including compressed (c_ldsp, c_sdsp)
            # and standard loads/stores
            if exec_result.get("mem_access"):
                s.trace_mem_access = exec_result["mem_access"]

            # Unified memory access handling for ALL loads and stores
            # Both standard (0x03/0x23) and compressed (c_ldsp, c_sdsp, etc.) use this path
            is_load = (opcode == 0x03) or (s.trace_mem_access and not s.trace_mem_access.is_write)
            is_store = (opcode == 0x23) or (s.trace_mem_access and s.trace_mem_access.is_write)
            s.trace_is_store = is_store

            if is_load and s.trace_mem_access:
                # Save load state for completion when response arrives
                s.load_pending = True
                s.load_rd = decoded["rd"]
                # Determine funct3 based on size for compressed instructions
                # Standard loads use decoded funct3, compressed use size-based mapping
                size_to_funct3 = {1: 0, 2: 1, 4: 2, 8: 3}  # LB, LH, LW, LD
                s.load_funct3 = size_to_funct3.get(s.trace_mem_access.size, 3)
                s.load_addr = s.trace_mem_access.addr
                s.load_pc = pc  # For potential rollback on fault

                # Send request through gem5 memory port
                s._send_load_request(s.trace_mem_access, pc)

                # Advance PC - load will complete when response arrives
                s.pc = pc + pc_increment
                s.decode_valid = False
                unified_print(f"DEFERRED LOAD: pc={pc:x} rd={decoded['rd']} addr={s.trace_mem_access.addr:x}")
                return

            elif is_store and s.trace_mem_access:
                # Save store info before generating trace (which clears trace_mem_access)
                store_addr = s.trace_mem_access.addr
                store_data = s.trace_mem_access.data
                store_size = s.trace_mem_access.size

                # Save store state for completion when response arrives
                s.store_pending = True
                s.store_addr = store_addr
                s.store_data = store_data
                s.store_size = store_size

                # Save trace state for later trace generation
                s.store_trace_pc = s.trace_pc
                s.store_trace_inst = s.trace_inst
                s.store_trace_opcode = s.trace_opcode
                s.store_trace_rs1 = s.trace_rs1
                s.store_trace_rs2 = s.trace_rs2
                s.store_trace_funct3 = s.trace_funct3
                s.store_trace_funct7 = s.trace_funct7
                s.store_trace_rs1_val = s.trace_rs1_val
                s.store_trace_rs2_val = s.trace_rs2_val
                s.store_trace_is_compressed = s.is_compressed_inst

                # Send request through gem5 memory port
                s._send_store_request(s.trace_mem_access)

                # Generate and send trace immediately for store
                # (unlike loads, we know all info at issue time)
                s._generate_and_send_trace_for_store()

                # Advance PC - store will complete when response arrives
                s.pc = pc + pc_increment
                s.decode_valid = False
                unified_print(f"DEFERRED STORE: pc={pc:x} addr={store_addr:x} data={store_data:x}")
                return

            # Capture branch information
            # Standard branches: BEQ, BNE, etc (0x63), JAL (0x6F), JALR (0x67)
            # Compressed branches: c_jr, c_jalr, c_j, c_jal, c_beqz, c_bnez
            is_standard_branch = opcode in [0x63, 0x6F, 0x67]
            # For compressed instructions, check if PC changed non-sequentially
            is_compressed_branch = s.is_compressed_inst and exec_result["branch_taken"]
            
            if is_standard_branch or is_compressed_branch:
                s.trace_is_branch = True
                s.trace_branch_taken = exec_result["branch_taken"]
                s.trace_branch_target = exec_result["next_pc"]

            # Handle syscall
            if exec_result["is_syscall"]:
                s.trace_is_syscall = True
                s.trace_syscall_num = exec_result["syscall_num"]
                s.syscall_result = exec_result["result"]
                s.syscall_rd = decoded["rd"]
                s.syscall_pending = True
                s.halted = exec_result["halted"]
                s.decode_valid = False
                return

            # Handle EBREAK
            if exec_result["halted"] and not exec_result["is_syscall"]:
                s.halted = True
                s.decode_valid = False
                return

            # Writeback
            s.wb_rd = decoded["rd"]
            s.wb_result = exec_result["result"]
            s.wb_valid = True

            # Update PC
            # For compressed instructions, adjust next_pc if it's pc+4
            next_pc = exec_result["next_pc"]
            if s.is_compressed_inst and next_pc == pc + 4:
                next_pc = pc + 2
            s.pc = next_pc

            s.decode_valid = False

    def _send_load_request(s, mem_access, load_pc):
        """Send load request to memory port"""
        if s.dmem_request.rdy():
            req = {
                "addr": mem_access.addr,
                "size": mem_access.size,
                "is_write": False,
                "data": 0,
            }
            s.dmem_request(req)
            # Note: load state (load_rd, load_funct3, etc.) is set by caller

    def _send_store_request(s, mem_access):
        """Send store request to memory port"""
        if s.dmem_request.rdy():
            req = {
                "addr": mem_access.addr,
                "size": mem_access.size,
                "is_write": True,
                "data": mem_access.data,
            }
            s.dmem_request(req)
            # Note: store state is set by caller

    def execute_r_type(s, funct3, funct7, rs1_val, rs2_val):
        """Execute R-type ALU instruction"""
        if funct7 == 0x00:
            if funct3 == 0x0:  # ADD
                return (rs1_val + rs2_val) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x1:  # SLL
                return (rs1_val << (rs2_val & 0x3F)) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x2:  # SLT
                return (
                    1 if s.signed(rs1_val, 64) < s.signed(rs2_val, 64) else 0
                )
            elif funct3 == 0x3:  # SLTU
                return 1 if rs1_val < rs2_val else 0
            elif funct3 == 0x4:  # XOR
                return rs1_val ^ rs2_val
            elif funct3 == 0x5:  # SRL
                return (rs1_val >> (rs2_val & 0x3F)) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x6:  # OR
                return rs1_val | rs2_val
            elif funct3 == 0x7:  # AND
                return rs1_val & rs2_val
        elif funct7 == 0x20:
            if funct3 == 0x0:  # SUB
                return (rs1_val - rs2_val) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x5:  # SRA
                shift = rs2_val & 0x3F
                val = s.signed(rs1_val, 64)
                return (
                    s.sext(
                        (val >> shift) & ((1 << (64 - shift)) - 1), 64 - shift
                    )
                    & 0xFFFFFFFFFFFFFFFF
                )
        elif funct7 == 0x01:  # M-extension
            if funct3 == 0x0:  # MUL
                return (rs1_val * rs2_val) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x1:  # MULH
                result = s.signed(rs1_val, 64) * s.signed(rs2_val, 64)
                return (result >> 64) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x2:  # MULHSU
                result = s.signed(rs1_val, 64) * rs2_val
                return (result >> 64) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x3:  # MULHU
                result = rs1_val * rs2_val
                return (result >> 64) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x4:  # DIV
                if rs2_val == 0:
                    return 0xFFFFFFFFFFFFFFFF
                result = s.signed(rs1_val, 64) // s.signed(rs2_val, 64)
                return result & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x5:  # DIVU
                if rs2_val == 0:
                    return 0xFFFFFFFFFFFFFFFF
                return (rs1_val // rs2_val) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x6:  # REM
                if rs2_val == 0:
                    return rs1_val
                result = s.signed(rs1_val, 64) % s.signed(rs2_val, 64)
                return result & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x7:  # REMU
                if rs2_val == 0:
                    return rs1_val
                return (rs1_val % rs2_val) & 0xFFFFFFFFFFFFFFFF
        return 0

    def execute_i_type(s, funct3, rs1_val, imm):
        """Execute I-type ALU instruction"""
        if funct3 == 0x0:  # ADDI
            return (rs1_val + imm) & 0xFFFFFFFFFFFFFFFF
        elif funct3 == 0x1:  # SLLI
            shamt = imm & 0x3F
            return (rs1_val << shamt) & 0xFFFFFFFFFFFFFFFF
        elif funct3 == 0x2:  # SLTI
            return 1 if s.signed(rs1_val, 64) < s.signed(imm, 12) else 0
        elif funct3 == 0x3:  # SLTIU
            return 1 if rs1_val < (imm & 0xFFF) else 0
        elif funct3 == 0x4:  # XORI
            return rs1_val ^ imm
        elif funct3 == 0x5:  # SRLI/SRAI
            shamt = imm & 0x3F
            if (imm >> 10) & 0x1:  # SRAI
                val = s.signed(rs1_val, 64)
                return (
                    s.sext(
                        (val >> shamt) & ((1 << (64 - shamt)) - 1), 64 - shamt
                    )
                    & 0xFFFFFFFFFFFFFFFF
                )
            else:  # SRLI
                return (rs1_val >> shamt) & 0xFFFFFFFFFFFFFFFF
        elif funct3 == 0x6:  # ORI
            return rs1_val | imm
        elif funct3 == 0x7:  # ANDI
            return rs1_val & imm
        return 0

    def execute_load(s, funct3, rs1_val, imm, rd):
        """Execute load instruction - sends memory request"""
        addr = (rs1_val + imm) & 0xFFFFFFFFFFFFFFFF

        size_map = {0: 1, 1: 2, 2: 4, 3: 8, 4: 1, 5: 2}
        size = size_map.get(funct3, 8)

        unified_print(
            f"LOAD: pc={s.trace_pc:x} rs1_val={rs1_val:x} imm={imm:x} addr={addr:x} size={size} rd={rd}"
        )

        # Record memory access for trace (will be updated with data when response arrives)
        s.trace_mem_access = MemAccess(
            addr=addr,
            size=size,
            data=0,  # Will be updated when load response arrives
            is_write=False,
        )

        # Send memory request
        if s.dmem_request.rdy():
            req = {"addr": addr, "size": size, "is_write": False, "data": 0}
            s.dmem_request(req)
            s.load_pending = True
            s.load_rd = rd
            s.load_funct3 = funct3
            s.load_addr = addr

    def execute_store(s, funct3, rs1_val, rs2_val, imm):
        """Execute store instruction - sends memory request"""
        addr = (rs1_val + imm) & 0xFFFFFFFFFFFFFFFF

        size_map = {0: 1, 1: 2, 2: 4, 3: 8}
        size = size_map.get(funct3, 8)

        # Mask and align data
        data = rs2_val & ((1 << (size * 8)) - 1)

        unified_print(f"STORE: pc={s.trace_pc:x} addr={addr:x} size={size} data={data:x}")

        # Record memory access for trace
        s.trace_mem_access = MemAccess(
            addr=addr, size=size, data=data, is_write=True
        )

        # Send memory request
        if s.dmem_request.rdy():
            req = {"addr": addr, "size": size, "is_write": True, "data": data}
            s.dmem_request(req)
            s.store_pending = True

    def execute_branch(s, funct3, rs1_val, rs2_val, pc, imm):
        """Execute branch instruction"""
        rs1_signed = s.signed(rs1_val, 64)
        rs2_signed = s.signed(rs2_val, 64)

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

    def execute_ecall(s, rd):
        """Execute ECALL instruction - system call"""
        # RISC-V Linux syscall ABI:
        # a7 (x17) = syscall number
        # a0-a5 (x10-x15) = arguments
        syscall_num = s.reg_file[17]  # a7
        a0 = s.reg_file[10]  # arg0
        a1 = s.reg_file[11]  # arg1
        a2 = s.reg_file[12]  # arg2

        unified_print(
            f"ECALL: syscall={syscall_num} a0={a0:x} a1={a1:x} a2={a2:x}"
        )

        # Record syscall info for trace
        s.trace_is_syscall = True
        s.trace_syscall_num = syscall_num

        result = 0

        if syscall_num == 64:  # sys_write
            # a0 = fd, a1 = buf, a2 = count
            result = s.handle_sys_write(a0, a1, a2)
        elif syscall_num == 93:  # sys_exit
            unified_print(f"EXIT: code={a0}")
            s.halted = True
            result = 0
        elif syscall_num == 214:  # sys_brk
            # Return current brk (simplified - just return input)
            result = a0 if a0 != 0 else 0x10000000
        elif syscall_num == 222:  # sys_mmap
            # Simplified mmap - just return a fixed address
            result = 0x20000000
        elif syscall_num == 96:  # sys_exit_group
            unified_print(f"EXIT_GROUP: code={a0}")
            s.halted = True
            result = 0
        elif syscall_num == 63:  # sys_read
            result = s.handle_sys_read(a0, a1, a2)
        elif syscall_num == 80:  # sys_fstat
            result = s.handle_sys_fstat(a0, a1)
        elif syscall_num == 57:  # sys_close
            result = 0  # Success
        elif syscall_num == 25:  # sys_fcntl
            result = 0
        elif syscall_num == 29:  # sys_ioctl
            result = 0
        elif syscall_num == 48:  # sys_faccessat
            result = 0
        elif syscall_num == 49:  # sys_chdir
            result = 0
        elif syscall_num == 50:  # sys_chroot
            result = 0
        elif syscall_num == 56:  # sys_openat
            result = s.handle_sys_openat(a0, a1, a2)
        elif syscall_num == 61:  # sys_getdents64
            result = 0
        elif syscall_num == 62:  # sys_lseek
            result = a2 if a0 == 0 else 0
        elif syscall_num == 66:  # sys_writev
            result = s.handle_sys_writev(a0, a1, a2)
        elif syscall_num == 78:  # sys_readlinkat
            result = -1  # Error
        elif syscall_num == 79:  # sys_fstatat
            result = s.handle_sys_fstatat(a0, a1, a2)
        elif syscall_num == 94:  # sys_sigaction
            result = 0
        elif syscall_num == 96:  # sys_sigreturn
            result = 0
        elif syscall_num == 99:  # sys_setitimer
            result = 0
        elif syscall_num == 102:  # sys_getuid
            result = 0
        elif syscall_num == 104:  # sys_getgid
            result = 0
        elif syscall_num == 105:  # sys_geteuid
            result = 0
        elif syscall_num == 106:  # sys_getegid
            result = 0
        elif syscall_num == 113:  # sys_clock_gettime
            result = s.handle_sys_clock_gettime(a0, a1)
        elif syscall_num == 122:  # sys_sched_setaffinity
            result = 0
        elif syscall_num == 123:  # sys_sched_getaffinity
            result = 0
        elif syscall_num == 124:  # sys_sched_yield
            result = 0
        elif syscall_num == 131:  # sys_tgkill
            result = 0
        elif syscall_num == 134:  # sys_rt_sigaction
            result = 0
        elif syscall_num == 135:  # sys_rt_sigprocmask
            result = 0
        elif syscall_num == 138:  # sys_rt_sigtimedwait
            result = 0
        elif syscall_num == 139:  # sys_rt_sigqueueinfo
            result = 0
        elif syscall_num == 160:  # sys_uname
            result = s.handle_sys_uname(a0)
        elif syscall_num == 165:  # sys_getrlimit
            result = s.handle_sys_getrlimit(a0, a1)
        elif syscall_num == 169:  # sys_gettimeofday
            result = s.handle_sys_gettimeofday(a0, a1)
        elif syscall_num == 172:  # sys_getpid
            result = 1
        elif syscall_num == 173:  # sys_getppid
            result = 0
        elif syscall_num == 174:  # sys_getuid
            result = 0
        elif syscall_num == 175:  # sys_geteuid
            result = 0
        elif syscall_num == 176:  # sys_getgid
            result = 0
        elif syscall_num == 177:  # sys_getegid
            result = 0
        elif syscall_num == 178:  # sys_gettid
            result = 1
        elif syscall_num == 179:  # sys_sysinfo
            result = s.handle_sys_sysinfo(a0)
        elif syscall_num == 198:  # sys_socket
            result = -1  # Error
        elif syscall_num == 200:  # sys_bind
            result = -1
        elif syscall_num == 201:  # sys_listen
            result = -1
        elif syscall_num == 202:  # sys_accept
            result = -1
        elif syscall_num == 203:  # sys_connect
            result = -1
        elif syscall_num == 204:  # sys_getsockname
            result = -1
        elif syscall_num == 206:  # sys_sendto
            result = -1
        elif syscall_num == 207:  # sys_recvfrom
            result = -1
        elif syscall_num == 208:  # sys_setsockopt
            result = -1
        elif syscall_num == 209:  # sys_getsockopt
            result = -1
        elif syscall_num == 210:  # sys_shutdown
            result = -1
        elif syscall_num == 211:  # sys_sendmsg
            result = -1
        elif syscall_num == 212:  # sys_recvmsg
            result = -1
        elif syscall_num == 215:  # sys_munmap
            result = 0
        elif syscall_num == 216:  # sys_mremap
            result = a0
        elif syscall_num == 220:  # sys_clone
            result = 1
        elif syscall_num == 221:  # sys_execve
            result = -1
        elif syscall_num == 226:  # sys_mprotect
            result = 0
        elif syscall_num == 233:  # sys_madvise
            result = 0
        elif syscall_num == 260:  # sys_wait4
            result = 0
        elif syscall_num == 261:  # sys_prlimit64
            result = 0
        elif syscall_num == 262:  # sys_name_to_handle_at
            result = -1
        elif syscall_num == 267:  # sys_syncfs
            result = 0
        elif syscall_num == 272:  # sys_vhangup
            result = 0
        elif syscall_num == 273:  # sys_lsetxattr
            result = -1
        elif syscall_num == 274:  # sys_lgetxattr
            result = -1
        elif syscall_num == 275:  # sys_flistxattr
            result = 0
        elif syscall_num == 276:  # sys_llistxattr
            result = 0
        elif syscall_num == 277:  # sys_removexattr
            result = -1
        elif syscall_num == 278:  # sys_lremovexattr
            result = -1
        elif syscall_num == 279:  # sys_fremovexattr
            result = -1
        elif syscall_num == 280:  # sys_futex
            result = 0
        elif syscall_num == 281:  # sys_sched_setaffinity
            result = 0
        elif syscall_num == 282:  # sys_sched_getaffinity
            result = 0
        elif syscall_num == 283:  # sys_set_thread_area
            result = 0
        elif syscall_num == 285:  # sys_io_setup
            result = -1
        elif syscall_num == 286:  # sys_io_destroy
            result = 0
        elif syscall_num == 287:  # sys_io_getevents
            result = 0
        elif syscall_num == 288:  # sys_io_submit
            result = 0
        elif syscall_num == 289:  # sys_io_cancel
            result = 0
        elif syscall_num == 290:  # sys_exit_group
            unified_print(f"EXIT_GROUP: code={a0}")
            s.halted = True
            result = 0
        elif syscall_num == 291:  # sys_lookup_dcookie
            result = -1
        elif syscall_num == 292:  # sys_epoll_create
            result = 3
        elif syscall_num == 293:  # sys_epoll_ctl
            result = 0
        elif syscall_num == 294:  # sys_epoll_wait
            result = 0
        elif syscall_num == 295:  # sys_remap_file_pages
            result = 0
        elif syscall_num == 296:  # sys_set_tid_address
            result = 1
        elif syscall_num == 297:  # sys_timer_create
            result = 0
        elif syscall_num == 298:  # sys_timer_settime
            result = 0
        elif syscall_num == 299:  # sys_timer_gettime
            result = 0
        elif syscall_num == 300:  # sys_timer_getoverrun
            result = 0
        elif syscall_num == 301:  # sys_timer_delete
            result = 0
        elif syscall_num == 302:  # sys_clock_settime
            result = 0
        elif syscall_num == 303:  # sys_clock_gettime
            result = s.handle_sys_clock_gettime(a0, a1)
        elif syscall_num == 304:  # sys_clock_getres
            result = 0
        elif syscall_num == 305:  # sys_clock_nanosleep
            result = 0
        elif syscall_num == 306:  # sys_tgkill
            result = 0
        elif syscall_num == 307:  # sys_utimes
            result = 0
        elif syscall_num == 308:  # sys_mbind
            result = 0
        elif syscall_num == 309:  # sys_set_mempolicy
            result = 0
        elif syscall_num == 310:  # sys_get_mempolicy
            result = 0
        elif syscall_num == 311:  # sys_mq_open
            result = -1
        elif syscall_num == 312:  # sys_mq_unlink
            result = 0
        elif syscall_num == 313:  # sys_mq_timedsend
            result = 0
        elif syscall_num == 314:  # sys_mq_timedreceive
            result = 0
        elif syscall_num == 315:  # sys_mq_notify
            result = 0
        elif syscall_num == 316:  # sys_mq_getsetattr
            result = 0
        elif syscall_num == 317:  # sys_kexec_load
            result = -1
        elif syscall_num == 318:  # sys_waitid
            result = 0
        elif syscall_num == 319:  # sys_add_key
            result = -1
        elif syscall_num == 320:  # sys_request_key
            result = -1
        elif syscall_num == 321:  # sys_keyctl
            result = -1
        elif syscall_num == 322:  # sys_ioprio_set
            result = 0
        elif syscall_num == 323:  # sys_ioprio_get
            result = 0
        elif syscall_num == 324:  # sys_inotify_init
            result = 3
        elif syscall_num == 325:  # sys_inotify_add_watch
            result = 1
        elif syscall_num == 326:  # sys_inotify_rm_watch
            result = 0
        elif syscall_num == 327:  # sys_migrate_pages
            result = 0
        elif syscall_num == 328:  # sys_openat
            result = s.handle_sys_openat(a0, a1, a2)
        elif syscall_num == 329:  # sys_mkdirat
            result = 0
        elif syscall_num == 330:  # sys_mknodat
            result = 0
        elif syscall_num == 331:  # sys_fchownat
            result = 0
        elif syscall_num == 332:  # sys_futimesat
            result = 0
        elif syscall_num == 333:  # sys_newfstatat
            result = s.handle_sys_fstatat(a0, a1, a2)
        elif syscall_num == 334:  # sys_unlinkat
            result = 0
        elif syscall_num == 335:  # sys_renameat
            result = 0
        elif syscall_num == 336:  # sys_linkat
            result = -1
        elif syscall_num == 337:  # sys_symlinkat
            result = -1
        elif syscall_num == 338:  # sys_readlinkat
            result = -1
        elif syscall_num == 339:  # sys_fchmodat
            result = 0
        elif syscall_num == 340:  # sys_faccessat
            result = 0
        elif syscall_num == 341:  # sys_pselect6
            result = 0
        elif syscall_num == 342:  # sys_ppoll
            result = 0
        elif syscall_num == 343:  # sys_unshare
            result = 0
        elif syscall_num == 344:  # sys_set_robust_list
            result = 0
        elif syscall_num == 345:  # sys_get_robust_list
            result = 0
        elif syscall_num == 346:  # sys_splice
            result = 0
        elif syscall_num == 347:  # sys_tee
            result = 0
        elif syscall_num == 348:  # sys_sync_file_range
            result = 0
        elif syscall_num == 349:  # sys_vmsplice
            result = 0
        elif syscall_num == 350:  # sys_move_pages
            result = 0
        elif syscall_num == 351:  # sys_utimensat
            result = 0
        elif syscall_num == 352:  # sys_epoll_pwait
            result = 0
        elif syscall_num == 353:  # sys_signalfd
            result = 3
        elif syscall_num == 354:  # sys_timerfd_create
            result = 3
        elif syscall_num == 355:  # sys_eventfd
            result = 3
        elif syscall_num == 356:  # sys_fallocate
            result = 0
        elif syscall_num == 357:  # sys_timerfd_settime
            result = 0
        elif syscall_num == 358:  # sys_timerfd_gettime
            result = 0
        elif syscall_num == 359:  # sys_accept4
            result = -1
        elif syscall_num == 360:  # sys_signalfd4
            result = 3
        elif syscall_num == 361:  # sys_eventfd2
            result = 3
        elif syscall_num == 362:  # sys_epoll_create1
            result = 3
        elif syscall_num == 363:  # sys_dup3
            result = 4
        elif syscall_num == 364:  # sys_pipe2
            result = 0
        elif syscall_num == 365:  # sys_inotify_init1
            result = 3
        elif syscall_num == 366:  # sys_preadv
            result = 0
        elif syscall_num == 367:  # sys_pwritev
            result = 0
        elif syscall_num == 368:  # sys_rt_tgsigqueueinfo
            result = 0
        elif syscall_num == 369:  # sys_perf_event_open
            result = -1
        elif syscall_num == 370:  # sys_recvmmsg
            result = 0
        elif syscall_num == 371:  # sys_fanotify_init
            result = 3
        elif syscall_num == 372:  # sys_fanotify_mark
            result = 0
        elif syscall_num == 373:  # sys_prlimit64
            result = 0
        elif syscall_num == 374:  # sys_name_to_handle_at
            result = -1
        elif syscall_num == 375:  # sys_open_by_handle_at
            result = -1
        elif syscall_num == 376:  # sys_clock_adjtime
            result = 0
        elif syscall_num == 377:  # sys_syncfs
            result = 0
        elif syscall_num == 378:  # sys_sendmmsg
            result = 0
        elif syscall_num == 379:  # sys_setns
            result = 0
        elif syscall_num == 380:  # sys_getcpu
            result = 0
        elif syscall_num == 381:  # sys_process_vm_readv
            result = 0
        elif syscall_num == 382:  # sys_process_vm_writev
            result = 0
        elif syscall_num == 383:  # sys_kcmp
            result = 0
        elif syscall_num == 384:  # sys_finit_module
            result = -1
        elif syscall_num == 385:  # sys_sched_setattr
            result = 0
        elif syscall_num == 386:  # sys_sched_getattr
            result = 0
        elif syscall_num == 387:  # sys_renameat2
            result = 0
        elif syscall_num == 388:  # sys_seccomp
            result = 0
        elif syscall_num == 389:  # sys_getrandom
            result = s.handle_sys_getrandom(a0, a1, a2)
        elif syscall_num == 390:  # sys_memfd_create
            result = 3
        elif syscall_num == 391:  # sys_kexec_file_load
            result = -1
        elif syscall_num == 392:  # sys_bpf
            result = -1
        elif syscall_num == 393:  # sys_stub_execveat
            result = -1
        elif syscall_num == 394:  # sys_userfaultfd
            result = 3
        elif syscall_num == 395:  # sys_membarrier
            result = 0
        elif syscall_num == 396:  # sys_mlock2
            result = 0
        elif syscall_num == 397:  # sys_copy_file_range
            result = 0
        elif syscall_num == 398:  # sys_preadv2
            result = 0
        elif syscall_num == 399:  # sys_pwritev2
            result = 0
        elif syscall_num == 400:  # sys_pkey_mprotect
            result = 0
        elif syscall_num == 401:  # sys_pkey_alloc
            result = 1
        elif syscall_num == 402:  # sys_pkey_free
            result = 0
        elif syscall_num == 403:  # sys_statx
            result = -1
        elif syscall_num == 404:  # sys_io_pgetevents
            result = 0
        elif syscall_num == 405:  # sys_rseq
            result = 0
        elif syscall_num == 406:  # sys_kexec_file_load
            result = -1
        else:
            unified_print(f"UNHANDLED SYSCALL: {syscall_num}")
            result = -1

        s.syscall_result = result
        s.syscall_rd = rd if rd != 0 else 0
        s.syscall_pending = True

    def handle_sys_write(s, fd, buf, count):
        """Handle sys_write syscall - write to stdout/stderr"""
        if fd == 1 or fd == 2:  # stdout or stderr
            # For now, just print that we received a write syscall
            # In a full implementation, we'd read from memory at buf
            unified_print(f"WRITE: fd={fd} buf={buf:x} count={count}")
            # Return number of bytes written
            return count
        return -1

    def handle_sys_read(s, fd, buf, count):
        """Handle sys_read syscall"""
        unified_print(f"READ: fd={fd} buf={buf:x} count={count}")
        return 0  # EOF

    def handle_sys_openat(s, dirfd, pathname, flags):
        """Handle sys_openat syscall"""
        unified_print(
            f"OPENAT: dirfd={dirfd} pathname={pathname:x} flags={flags}"
        )
        return 3  # Return a file descriptor

    def handle_sys_fstat(s, fd, buf):
        """Handle sys_fstat syscall"""
        unified_print(f"FSTAT: fd={fd} buf={buf:x}")
        return 0

    def handle_sys_fstatat(s, dirfd, pathname, buf):
        """Handle sys_fstatat syscall"""
        unified_print(
            f"FSTATAT: dirfd={dirfd} pathname={pathname:x} buf={buf:x}"
        )
        return 0

    def handle_sys_writev(s, fd, iov, iovcnt):
        """Handle sys_writev syscall"""
        unified_print(f"WRITEV: fd={fd} iov={iov:x} iovcnt={iovcnt}")
        return 0

    def handle_sys_clock_gettime(s, clk_id, tp):
        """Handle sys_clock_gettime syscall"""
        unified_print(f"CLOCK_GETTIME: clk_id={clk_id} tp={tp:x}")
        return 0

    def handle_sys_uname(s, buf):
        """Handle sys_uname syscall"""
        unified_print(f"UNAME: buf={buf:x}")
        return 0

    def handle_sys_getrlimit(s, resource, rlim):
        """Handle sys_getrlimit syscall"""
        unified_print(f"GETRLIMIT: resource={resource} rlim={rlim:x}")
        return 0

    def handle_sys_gettimeofday(s, tv, tz):
        """Handle sys_gettimeofday syscall"""
        unified_print(f"GETTIMEOFDAY: tv={tv:x} tz={tz:x}")
        return 0

    def handle_sys_sysinfo(s, info):
        """Handle sys_sysinfo syscall"""
        unified_print(f"SYSINFO: info={info:x}")
        return 0

    def handle_sys_getrandom(s, buf, buflen, flags):
        """Handle sys_getrandom syscall"""
        unified_print(f"GETRANDOM: buf={buf:x} buflen={buflen} flags={flags}")
        return buflen

    def stage_fetch(s):
        """Fetch stage - request instruction from memory"""
        # Handle split fetch for unaligned 32-bit instructions
        if s.split_fetch_pending and not s.ifetch_pending and not s.decode_valid:
            # Request the second half of the unaligned instruction
            if s.ifetch_request.rdy():
                fetch_addr = (s.split_fetch_pc + 4) & ~0x3
                req = {"addr": fetch_addr}
                s.ifetch_request(req)
                s.ifetch_pending = True
                s.fetch_pc = s.split_fetch_pc
                s.fetch_valid = True
            return

        if not s.ifetch_pending and not s.decode_valid:
            # Request next instruction
            if s.ifetch_request.rdy():
                # Align fetch address to 4 bytes (for compressed instruction support)
                fetch_addr = s.pc & ~0x3
                req = {"addr": fetch_addr}
                s.ifetch_request(req)
                s.ifetch_pending = True
                s.fetch_pc = s.pc
                s.fetch_valid = True

    def handle_ifetch_response(s, resp_dict):
        """Handle instruction fetch response from memory"""
        data = resp_dict.get("data", 0)
        pc = s.fetch_pc

        # Check if this fetch was invalidated (e.g., due to a fault)
        if not s.fetch_valid:
            unified_print(
                f"FETCH DISCARDED: response for pc={pc:x} discarded (fetch was invalidated)"
            )
            s.ifetch_pending = False
            return

        # Check if this is completing a split fetch for unaligned 32-bit instruction
        if s.split_fetch_pending and pc == s.split_fetch_pc:
            # We have the lower 16 bits (bytes 0-1) from the next word
            # Combine with upper 16 bits (bytes 2-3) saved earlier
            # Note: In little-endian, bytes 0-1 are the lower half, bytes 2-3 are the upper half
            # So the instruction is: [bytes 2-3][bytes 0-1] = (inst_lower << 16) | inst_upper
            inst_lower = data & 0xFFFF  # Bytes 0-1 of next word = bytes 4-5 of instruction
            inst = (inst_lower << 16) | s.split_fetch_upper
            is_compressed = False
            s.split_fetch_pending = False
            s.split_fetch_upper = 0
        elif pc & 0x2:
            # PC is 2-byte aligned but not 4-byte aligned
            # Extract the upper 2 bytes (bits 16-31)
            inst_upper = (data >> 16) & 0xFFFF

            # Check if this is a compressed instruction
            is_compressed = (inst_upper & 0x3) != 0x3

            if is_compressed:
                # Compressed instruction - only 16 bits needed
                inst = inst_upper
            else:
                # Standard 32-bit instruction at offset 2
                # Save upper 16 bits and request lower 16 bits from next word
                s.split_fetch_upper = inst_upper
                s.split_fetch_pc = pc
                s.split_fetch_pending = True
                s.ifetch_pending = False
                unified_print(f"SPLIT FETCH: PC={pc:x} upper=0x{inst_upper:04x}")
                return
        else:
            # PC is 4-byte aligned
            inst = data & 0xFFFFFFFF
            is_compressed = (inst & 0x3) != 0x3

        s.is_compressed_inst = is_compressed
        s.decode_inst = inst & 0xFFFF if is_compressed else inst

        s.decode_pc = pc
        s.decode_valid = True
        s.ifetch_pending = False
        unified_print(
            f"FETCH: pc={pc:x} inst={s.decode_inst:08x} compressed={is_compressed}"
        )

    def handle_dmem_response(s, resp_dict):
        """Handle data memory response - writeback and trace immediately"""
        data = resp_dict.get("data", 0)
        addr = resp_dict.get("addr", 0)
        error = resp_dict.get("error", False)
        fault = resp_dict.get("fault", "")

        if s.load_pending:
            # Check if this is an error response (MMU fault)
            if error:
                # Record fault in trace
                fault_type = fault if fault else "memory_fault"
                unified_print(
                    f"LOAD FAULT: addr={addr:x} fault={fault_type}"
                )
                # Generate trace with fault information
                s._generate_and_send_trace_for_load(
                    s.load_rd, 0, fault=True, fault_type=fault_type
                )
                # Roll back PC to the faulting instruction
                # The instruction did not complete, so PC should not advance
                s.pc = s.load_pc
                unified_print(
                    f"PC ROLLBACK: fault at addr={addr:x}, PC rolled back to {s.load_pc:x}"
                )
                # Invalidate any fetched instruction - the fault makes it stale
                # The fetch may complete but should not be decoded
                if s.ifetch_pending or s.fetch_valid:
                    s.fetch_valid = False
                    unified_print(
                        f"FETCH INVALIDATED: pending fetch marked stale due to fault"
                    )
                s.load_pending = False
                return

            # Sign-extend based on funct3
            funct3 = s.load_funct3
            result = 0

            if funct3 == 0:  # LB
                byte_offset = addr & 0x7
                byte_val = (data >> (byte_offset * 8)) & 0xFF
                result = s.sext(byte_val, 8)
            elif funct3 == 1:  # LH
                half_offset = (addr & 0x6) >> 1
                half_val = (data >> (half_offset * 16)) & 0xFFFF
                result = s.sext(half_val, 16)
            elif funct3 == 2:  # LW
                word_offset = (addr & 0x4) >> 2
                word_val = (data >> (word_offset * 32)) & 0xFFFFFFFF
                result = s.sext(word_val, 32)
            elif funct3 == 3:  # LD
                result = data
            elif funct3 == 4:  # LBU
                byte_offset = addr & 0x7
                result = (data >> (byte_offset * 8)) & 0xFF
            elif funct3 == 5:  # LHU
                half_offset = (addr & 0x6) >> 1
                result = (data >> (half_offset * 16)) & 0xFFFF

            result = result & 0xFFFFFFFFFFFFFFFF
            rd = s.load_rd

            # Write to register file immediately
            if rd != 0:
                s.reg_file[rd] = result
                unified_print(f"WB: x{rd} = {result:x}")

            # Update trace memory access with loaded data
            if (
                s.trace_mem_access is not None
                and not s.trace_mem_access.is_write
            ):
                s.trace_mem_access.data = result

            # Generate and send trace packet immediately with load data
            s._generate_and_send_trace_for_load(rd, result)

            s.load_pending = False

            unified_print(
                f"LOAD RESP: addr={addr:x} data={data:x} result={result:x}"
            )

        elif s.store_pending:
            # Check if this is an error response (MMU fault)
            if error:
                # Record fault in trace
                fault_type = fault if fault else "store_fault"
                unified_print(
                    f"STORE FAULT: addr={addr:x} fault={fault_type}"
                )
                # Generate trace with fault information
                s._generate_and_send_trace_for_store(
                    fault=True, fault_type=fault_type
                )
                # Roll back PC to the faulting instruction
                s.pc = s.load_pc  # Note: stores also save pc in load_pc for now
                unified_print(
                    f"PC ROLLBACK: store fault at addr={addr:x}"
                )
                s.store_pending = False
                return

            # Store completed successfully
            unified_print(
                f"STORE RESP: addr={addr:x} completed"
            )

            s.store_pending = False

    def _generate_and_send_trace_for_load(
        s, rd, result, fault=False, fault_type=""
    ):
        """Generate and send trace packet for load instruction immediately"""
        # Create GPR accesses list
        gpr_accesses = []

        # Add source register reads
        if s.trace_rs1 != 0:
            gpr_accesses.append(
                GPRAccess(
                    reg_idx=s.trace_rs1, value=s.trace_rs1_val, is_write=False
                )
            )
        if s.trace_rs2 != 0:
            gpr_accesses.append(
                GPRAccess(
                    reg_idx=s.trace_rs2, value=s.trace_rs2_val, is_write=False
                )
            )

        # Add destination register write (only if no fault)
        if not fault and rd != 0:
            gpr_accesses.append(
                GPRAccess(reg_idx=rd, value=result, is_write=True)
            )

        # Create memory accesses list with loaded data
        mem_accesses = []
        if s.trace_mem_access is not None:
            mem_accesses.append(s.trace_mem_access)

        # Create trace packet with fault information
        packet = TracePacket(
            pc=s.trace_pc,
            inst=s.trace_inst,
            opcode=s.trace_opcode,
            rd=rd,
            rs1=s.trace_rs1,
            rs2=s.trace_rs2,
            funct3=s.trace_funct3,
            funct7=s.trace_funct7,
            gpr_accesses=gpr_accesses,
            fpr_accesses=[],  # No FPR support yet
            csr_accesses=[],  # No CSR tracing yet
            mem_accesses=mem_accesses,
            fault=fault,
            fault_type=fault_type,
            is_syscall=False,
            syscall_num=0,
            syscall_args=[],
            syscall_result=0,
            is_branch=False,
            branch_taken=False,
            branch_target=0,
            is_compressed=s.is_compressed_inst,
            cycle=0,  # Will be filled by bridge
        )

        # Send trace packet through interface
        if s.trace_request.rdy():
            s.trace_request(packet.to_dict())
            if fault:
                unified_print(
                    f"TRACE FAULT: pc={s.trace_pc:x} op={s.trace_opcode:02x} "
                    f"fault={fault_type}"
                )
            else:
                unified_print(
                    f"TRACE: pc={s.trace_pc:x} op={s.trace_opcode:02x} rd={rd} "
                    f"load_data={result:x}"
                )

        # Clear trace state for load instruction
        s.trace_mem_access = None
        s.trace_is_syscall = False

    def _generate_and_send_trace_for_store(s, fault=False, fault_type=""):
        """Generate and send trace packet for store instruction"""
        # Use saved trace state for deferred stores
        trace_pc = s.store_trace_pc
        trace_inst = s.store_trace_inst
        trace_opcode = s.store_trace_opcode
        trace_rs1 = s.store_trace_rs1
        trace_rs2 = s.store_trace_rs2
        trace_funct3 = s.store_trace_funct3
        trace_funct7 = s.store_trace_funct7
        trace_rs1_val = s.store_trace_rs1_val
        trace_rs2_val = s.store_trace_rs2_val
        trace_is_compressed = s.store_trace_is_compressed

        # Create GPR accesses list
        gpr_accesses = []

        # Add source register reads (rs1 = base address, rs2 = data to store)
        if trace_rs1 != 0:
            gpr_accesses.append(
                GPRAccess(
                    reg_idx=trace_rs1, value=trace_rs1_val, is_write=False
                )
            )
        if trace_rs2 != 0:
            gpr_accesses.append(
                GPRAccess(
                    reg_idx=trace_rs2, value=trace_rs2_val, is_write=False
                )
            )

        # Create memory accesses list
        mem_accesses = []
        if s.trace_mem_access is not None:
            mem_accesses.append(s.trace_mem_access)

        # Create trace packet with fault information
        packet = TracePacket(
            pc=trace_pc,
            inst=trace_inst,
            opcode=trace_opcode,
            rd=0,  # Stores don't write to GPR
            rs1=trace_rs1,
            rs2=trace_rs2,
            funct3=trace_funct3,
            funct7=trace_funct7,
            gpr_accesses=gpr_accesses,
            fpr_accesses=[],
            csr_accesses=[],
            mem_accesses=mem_accesses,
            fault=fault,
            fault_type=fault_type,
            is_syscall=False,
            syscall_num=0,
            syscall_args=[],
            syscall_result=0,
            is_branch=False,
            branch_taken=False,
            branch_target=0,
            is_compressed=trace_is_compressed,
            cycle=0,
        )

        # Send trace packet through interface
        if s.trace_request.rdy():
            s.trace_request(packet.to_dict())
            if fault:
                unified_print(
                    f"TRACE STORE FAULT: pc={trace_pc:x} fault={fault_type}"
                )
            else:
                unified_print(
                    f"TRACE STORE: pc={trace_pc:x} addr={s.store_addr:x}"
                )

        # Clear trace state
        s.trace_mem_access = None

    def sext(s, val, bits):
        """Sign-extend a value to 64 bits"""
        if val & (1 << (bits - 1)):
            return val | ((0xFFFFFFFFFFFFFFFF >> bits) << bits)
        return val

    def signed(s, val, bits):
        """Convert unsigned to signed"""
        if val & (1 << (bits - 1)):
            return val - (1 << bits)
        return val

    def get_pc(s):
        """Get current PC"""
        return s.pc

    def set_pc(s, pc):
        """Set PC"""
        pc_u64 = int(pc) & 0xFFFFFFFFFFFFFFFF
        s.pc = pc_u64
        s.fetch_pc = pc_u64
        s.fetch_valid = False
        s.decode_valid = False

    def get_reg(s, idx):
        """Get register value"""
        if idx == 0:
            return 0
        return s.reg_file[idx]

    def set_reg(s, idx, val):
        """Set register value"""
        if idx != 0:
            old_val = s.reg_file[idx]
            s.reg_file[idx] = val & 0xFFFFFFFFFFFFFFFF
            new_val = s.reg_file[idx]
            unified_print(
                f"SET_REG: x{idx} = {val:x} (was {old_val:x}), now {new_val:x}"
            )

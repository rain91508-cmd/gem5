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
_pyisa_out_path = os.path.join(_pymtl3_dir, "pyisa", "out")
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

from pymtl3 import *

from .riscv_executor_pyisa import RISCVExecutorPyISA
from .simple_pipeline_types import (
    MemRequest,
    MemResponse,
    TranslateRequest,
    TranslateResponse,
)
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

    def construct(s, bridge=None, use_phased_execution=False):
        """Initialize pipeline with CL interfaces

        Args:
            bridge: Gem5PyO3CPUBridge instance for gem5 memory access (optional)
            use_phased_execution: If True, use three-phase execute_phased()
                                  instead of monolithic execute() for instruction
                                  execution (default: False)
        """

        # Store bridge reference for memory access
        s.bridge = bridge
        s.use_phased_execution = use_phased_execution

        # Instruction fetch interfaces (to PL2, with physical address)
        s.ifetch_request = CallerIfcCL(Type=None)

        def ifetch_resp_method(resp):
            s.handle_ifetch_response(resp)

        def ifetch_resp_rdy():
            return s.ifetch_resp_ready

        s.ifetch_response = CalleeIfcCL(
            method=ifetch_resp_method, rdy=ifetch_resp_rdy
        )

        # Data memory interfaces (to PL2, with physical address)
        s.dmem_request = CallerIfcCL(Type=None)

        def dmem_resp_method(resp):
            s.handle_dmem_response(resp)

        def dmem_resp_rdy():
            return s.dmem_resp_ready

        s.dmem_response = CalleeIfcCL(
            method=dmem_resp_method, rdy=dmem_resp_rdy
        )

        # MMU translation interfaces (to PyO3MMUCL, with virtual address)
        s.mmu_ifetch_request = CallerIfcCL(Type=None)

        def mmu_ifetch_resp_method(resp):
            s.handle_mmu_ifetch_response(resp)

        def mmu_ifetch_resp_rdy():
            return s.mmu_ifetch_resp_ready

        s.mmu_ifetch_response = CalleeIfcCL(
            method=mmu_ifetch_resp_method, rdy=mmu_ifetch_resp_rdy
        )

        s.mmu_dmem_request = CallerIfcCL(Type=None)

        def mmu_dmem_resp_method(resp):
            s.handle_mmu_dmem_response(resp)

        def mmu_dmem_resp_rdy():
            return s.mmu_dmem_resp_ready

        s.mmu_dmem_response = CalleeIfcCL(
            method=mmu_dmem_resp_method, rdy=mmu_dmem_resp_rdy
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
        s.mmu_ifetch_resp_ready = True
        s.mmu_dmem_resp_ready = True

        # Pending requests
        s.ifetch_pending = False
        s.dmem_pending = False

        # Split fetch state for unaligned 32-bit instructions
        s.split_fetch_upper = 0  # Upper 16 bits of unaligned instruction
        s.split_fetch_pc = 0  # PC of unaligned instruction
        s.split_fetch_pending = False

        # Load/Store state
        s.load_pending = False
        s.load_rd = 0
        s.store_pending = False

        # Saved trace state for deferred stores
        s.store_trace_pc = 0
        s.store_trace_inst = 0
        s.store_trace_opcode = 0
        s.store_trace_rd = 0
        s.store_trace_rs1 = 0
        s.store_trace_rs2 = 0
        s.store_trace_funct3 = 0
        s.store_trace_funct7 = 0
        s.store_trace_rs1_val = 0
        s.store_trace_rs2_val = 0
        s.store_trace_is_compressed = False

        # MMU translation state
        s.translation_seqnum = 0

        s.ifetch_translating = False
        s.ifetch_translating_pc = 0
        s.ifetch_translating_seqnum = 0

        s.dmem_translating = False
        s.dmem_translating_seqnum = 0
        s.dmem_translating_type = ""
        s.dmem_translating_mem_access = None
        s.dmem_translating_load_pc = 0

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
        s.executor = RISCVExecutorPyISA(s, s.bridge, use_phased=s.use_phased_execution)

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
            is_load = (opcode == 0x03) or (
                s.trace_mem_access and not s.trace_mem_access.is_write
            )
            is_store = (opcode == 0x23) or (
                s.trace_mem_access and s.trace_mem_access.is_write
            )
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
                unified_print(
                    f"DEFERRED LOAD: pc={pc:x} rd={decoded['rd']} addr={s.trace_mem_access.addr:x}"
                )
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
                s.store_trace_rd = decoded["rd"]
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
                unified_print(
                    f"DEFERRED STORE: pc={pc:x} addr={store_addr:x} data={store_data:x}"
                )
                return

            # Capture branch information
            # Standard branches: BEQ, BNE, etc (0x63), JAL (0x6F), JALR (0x67)
            # Compressed branches: c_jr, c_jalr, c_j, c_jal, c_beqz, c_bnez
            is_standard_branch = opcode in [0x63, 0x6F, 0x67]
            # For compressed instructions, check if PC changed non-sequentially
            is_compressed_branch = (
                s.is_compressed_inst and exec_result["branch_taken"]
            )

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

                # Advance PC past ecall instruction (matching C++ SyscallFault::invokeSE)
                # ecall is always 4 bytes
                s.pc = (pc + 4) & 0xFFFFFFFFFFFFFFFF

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
            # For compressed instructions, if branch was NOT taken and next_pc
            # is incorrectly pc+4, adjust it to pc+2. Only do this for non-branch
            # or not-taken branches to avoid corrupting actual branch targets.
            next_pc = exec_result["next_pc"]
            is_branch_instr = (
                opcode == 0x63
                or opcode == 0x6F
                or opcode == 0x67
                or (s.is_compressed_inst and exec_result["branch_taken"])
            )
            if (
                s.is_compressed_inst
                and not is_branch_instr
                and next_pc == pc + 4
            ):
                next_pc = pc + 2
            s.pc = next_pc

            s.decode_valid = False

    def _send_load_request(s, mem_access, load_pc):
        """Request MMU translation for load address, MMU response handler sends to PL2"""
        if s.mmu_dmem_request.rdy():
            s.translation_seqnum += 1
            s.dmem_translating = True
            s.dmem_translating_seqnum = s.translation_seqnum
            s.dmem_translating_type = "load"
            s.dmem_translating_mem_access = mem_access
            s.dmem_translating_load_pc = load_pc
            s.mmu_dmem_request(
                TranslateRequest(
                    addr=mem_access.addr,
                    size=mem_access.size,
                    is_write=False,
                    is_fetch=False,
                    seqnum=s.dmem_translating_seqnum,
                )
            )

    def _send_store_request(s, mem_access):
        """Request MMU translation for store address, MMU response handler sends to PL2"""
        if s.mmu_dmem_request.rdy():
            s.translation_seqnum += 1
            s.dmem_translating = True
            s.dmem_translating_seqnum = s.translation_seqnum
            s.dmem_translating_type = "store"
            s.dmem_translating_mem_access = mem_access
            s.dmem_translating_load_pc = 0
            s.mmu_dmem_request(
                TranslateRequest(
                    addr=mem_access.addr,
                    size=mem_access.size,
                    is_write=True,
                    is_fetch=False,
                    seqnum=s.dmem_translating_seqnum,
                )
            )

    def stage_fetch(s):
        """Fetch stage - request MMU translation, response handler sends to PL2"""
        if (
            s.split_fetch_pending
            and not s.ifetch_pending
            and not s.decode_valid
        ):
            if s.ifetch_request.rdy() and s.mmu_ifetch_request.rdy():
                fetch_addr = (s.split_fetch_pc + 4) & ~0x3
                s.translation_seqnum += 1
                s.ifetch_translating = True
                s.ifetch_translating_pc = s.split_fetch_pc
                s.ifetch_translating_seqnum = s.translation_seqnum
                s.mmu_ifetch_request(
                    TranslateRequest(
                        addr=fetch_addr,
                        size=4,
                        is_fetch=True,
                        seqnum=s.ifetch_translating_seqnum,
                    )
                )
            return

        if not s.ifetch_pending and not s.decode_valid:
            if s.ifetch_request.rdy() and s.mmu_ifetch_request.rdy():
                fetch_addr = s.pc & ~0x3
                s.translation_seqnum += 1
                s.ifetch_translating = True
                s.ifetch_translating_pc = s.pc
                s.ifetch_translating_seqnum = s.translation_seqnum
                s.mmu_ifetch_request(
                    TranslateRequest(
                        addr=fetch_addr,
                        size=4,
                        is_fetch=True,
                        seqnum=s.ifetch_translating_seqnum,
                    )
                )

    def handle_mmu_ifetch_response(s, resp):
        seqnum = resp.seqnum
        if not s.ifetch_translating or seqnum != s.ifetch_translating_seqnum:
            return

        s.ifetch_translating = False

        if resp.fault:
            unified_print(
                f"IFETCH MMU FAULT: fault={resp.fault_name} " f"seq={seqnum}"
            )
            return

        paddr = resp.paddr
        if s.ifetch_request.rdy():
            req = MemRequest(
                addr=paddr,
                is_fetch=True,
                is_write=False,
                size=4,
                data=0,
            )
            s.ifetch_request(req)
            s.ifetch_pending = True
            s.fetch_pc = s.ifetch_translating_pc
            s.fetch_valid = True

    def handle_mmu_dmem_response(s, resp):
        seqnum = resp.seqnum
        if not s.dmem_translating or seqnum != s.dmem_translating_seqnum:
            return

        s.dmem_translating = False

        req_type = s.dmem_translating_type
        mem_access = s.dmem_translating_mem_access
        load_pc = s.dmem_translating_load_pc
        s.dmem_translating_mem_access = None

        if resp.fault:
            fault_name = resp.fault_name
            if req_type == "load":
                unified_print(
                    f"LOAD MMU FAULT: fault={fault_name} seq={seqnum}"
                )
                s._generate_and_send_trace_for_load(
                    s.load_rd, 0, fault=True, fault_type=fault_name
                )
                s.pc = load_pc
                if s.ifetch_pending or s.fetch_valid:
                    s.fetch_valid = False
                s.load_pending = False
            else:
                unified_print(
                    f"STORE MMU FAULT: fault={fault_name} seq={seqnum}"
                )
                s._generate_and_send_trace_for_store(
                    fault=True, fault_type=fault_name
                )
                s.store_pending = False
            return

        paddr = resp.paddr
        if s.dmem_request.rdy():
            req = MemRequest(
                addr=paddr,
                size=mem_access.size,
                is_write=(req_type == "store"),
                is_fetch=False,
                data=mem_access.data if req_type == "store" else 0,
            )
            s.dmem_request(req)

    def handle_ifetch_response(s, resp):
        """Handle instruction fetch response from memory"""
        data = resp.data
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
            inst_lower = (
                data & 0xFFFF
            )  # Bytes 0-1 of next word = bytes 4-5 of instruction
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
                unified_print(
                    f"SPLIT FETCH: PC={pc:x} upper=0x{inst_upper:04x}"
                )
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

    def handle_dmem_response(s, resp):
        """Handle data memory response - writeback and trace immediately"""
        data = resp.data
        addr = resp.addr
        error = resp.error
        fault = resp.fault

        if s.load_pending:
            # Check if this is an error response (MMU fault)
            if error:
                # Record fault in trace
                fault_type = fault if fault else "memory_fault"
                unified_print(f"LOAD FAULT: addr={addr:x} fault={fault_type}")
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
                # gem5 memory system returns data in lower bytes of response
                byte_val = data & 0xFF
                result = s.sext(byte_val, 8)
            elif funct3 == 1:  # LH
                # gem5 memory system returns data in lower bytes of response
                half_val = data & 0xFFFF
                result = s.sext(half_val, 16)
            elif funct3 == 2:  # LW
                # gem5 memory system returns data in lower bytes of response
                # No need to shift based on address alignment
                word_val = data & 0xFFFFFFFF
                result = s.sext(word_val, 32)
            elif funct3 == 3:  # LD
                result = data
            elif funct3 == 4:  # LBU
                # gem5 memory system returns data in lower bytes of response
                result = data & 0xFF
            elif funct3 == 5:  # LHU
                # gem5 memory system returns data in lower bytes of response
                result = data & 0xFFFF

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
                unified_print(f"STORE FAULT: addr={addr:x} fault={fault_type}")
                # Generate trace with fault information
                s._generate_and_send_trace_for_store(
                    fault=True, fault_type=fault_type
                )
                # Roll back PC to the faulting instruction
                s.pc = (
                    s.load_pc
                )  # Note: stores also save pc in load_pc for now
                unified_print(f"PC ROLLBACK: store fault at addr={addr:x}")
                s.store_pending = False
                return

            # Store completed successfully
            unified_print(f"STORE RESP: addr={addr:x} completed")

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
        # For SC instructions, rd contains the success/failure indicator
        trace_rd = s.store_trace_rd
        packet = TracePacket(
            pc=trace_pc,
            inst=trace_inst,
            opcode=trace_opcode,
            rd=trace_rd,  # SC instructions write to rd (success/failure)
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

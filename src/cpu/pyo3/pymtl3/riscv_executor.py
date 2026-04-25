"""
RISC-V Instruction Executor

This module handles RISC-V instruction decoding and execution.
It provides a clean separation between the pipeline control and instruction execution.
"""

from .trace_packet import MemAccess
from .decoder.generated.decoder import Decoder
from .decoder.generated.bitfields import bits

# Import unified_print from gem5_bridge for debug output
try:
    from .gem5_bridge import unified_print
except ImportError:
    # Fallback if import fails
    def unified_print(*args):
        print("[RISCVExecutor]", *args)


class RawMachInst:
    """Simple wrapper for raw instruction word to use with the generated decoder"""
    def __init__(self, inst_val, rv_type=1, enable_zcd=1):
        self.value = inst_val
        self.rv_type = rv_type
        self.enable_zcd = enable_zcd

    def __getitem__(self, key):
        if isinstance(key, slice):
            start = key.start or 0
            stop = key.stop or 63
            return bits(self.value, stop, start)
        else:
            return bits(self.value, key, key)


class RISCVExecutor:
    """
    RISC-V Instruction Executor

    Handles instruction decoding and execution for the simple pipeline.
    """

    def __init__(self, pipeline):
        """
        Args:
            pipeline: Reference to SimplePipelineCL for register access
        """
        self.pipeline = pipeline
        self.decoder = Decoder()

    def decode_instruction(self, inst):
        """
        Decode a RISC-V instruction using the generated decoder.

        Args:
            inst: 32-bit instruction word

        Returns:
            tuple: (decoded_inst, decoded_fields) where decoded_inst is the
                   instruction object from the generated decoder, and
                   decoded_fields is the same dict as before for compatibility
        """
        # Wrap raw instruction in our RawMachInst class
        mach_inst = RawMachInst(inst)

        # Decode using the generated decoder
        decoded_inst = self.decoder.decode(mach_inst)

        # Keep the original dict for compatibility with existing code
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
        Execute a RISC-V instruction.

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
        opcode = decoded["opcode"]
        rd = decoded["rd"]
        rs1 = decoded["rs1"]
        rs2 = decoded["rs2"]
        funct3 = decoded["funct3"]
        funct7 = decoded["funct7"]

        # Print the decoded instruction class name for debug
        unified_print(f"DECODED: {type(decoded_inst).__name__}")

        # Get register values
        rs1_val = reg_file[rs1]
        rs2_val = reg_file[rs2]

        result = 0
        next_pc = (pc + 4) & 0xFFFFFFFFFFFFFFFF
        branch_taken = False
        mem_access = None
        is_syscall = False
        syscall_num = 0
        halted = False

        # Mask PC to 64 bits for display
        pc_u64 = pc & 0xFFFFFFFFFFFFFFFF
        unified_print(
            f"EXEC: pc={pc_u64:x} opcode={opcode:02x} rd={rd} rs1={rs1} rs2={rs2}"
        )

        # Execute based on opcode
        if opcode == 0x33:  # R-type (ALU)
            result = self.execute_r_type(funct3, funct7, rs1_val, rs2_val)

        elif opcode == 0x13:  # I-type ALU
            result = self.execute_i_type(funct3, rs1_val, decoded["imm_i"])

        elif opcode == 0x03:  # Loads
            mem_access = self.execute_load(
                funct3, rs1_val, decoded["imm_i"], rd
            )

        elif opcode == 0x23:  # Stores
            mem_access = self.execute_store(
                funct3, rs1_val, rs2_val, decoded["imm_s"]
            )

        elif opcode == 0x63:  # Branches
            next_pc, branch_taken = self.execute_branch(
                funct3, rs1_val, rs2_val, pc, decoded["imm_b"]
            )
            next_pc = next_pc & 0xFFFFFFFFFFFFFFFF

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

        elif opcode == 0x73:  # System (ECALL, EBREAK)
            if funct3 == 0 and funct7 == 0:
                # ECALL
                is_syscall = True
                syscall_num = reg_file[17]  # a7
                result, halted = self.execute_ecall(reg_file)
            elif funct3 == 0 and funct7 == 1:
                # EBREAK
                unified_print(f"EBREAK at pc={pc:x}")
                halted = True

        return {
            "result": result,
            "next_pc": next_pc,
            "branch_taken": branch_taken,
            "mem_access": mem_access,
            "is_syscall": is_syscall,
            "syscall_num": syscall_num,
            "halted": halted,
        }

    def execute_r_type(self, funct3, funct7, rs1_val, rs2_val):
        """Execute R-type ALU instruction"""
        if funct7 == 0x00:
            if funct3 == 0x0:  # ADD
                return (rs1_val + rs2_val) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x1:  # SLL
                return (rs1_val << (rs2_val & 0x3F)) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x2:  # SLT
                return (
                    1
                    if self.signed(rs1_val, 64) < self.signed(rs2_val, 64)
                    else 0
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
                val = self.signed(rs1_val, 64)
                return (
                    self.sext(
                        (val >> shift) & ((1 << (64 - shift)) - 1), 64 - shift
                    )
                    & 0xFFFFFFFFFFFFFFFF
                )
        elif funct7 == 0x01:  # M-extension
            if funct3 == 0x0:  # MUL
                return (rs1_val * rs2_val) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x1:  # MULH
                result = self.signed(rs1_val, 64) * self.signed(rs2_val, 64)
                return (result >> 64) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x2:  # MULHSU
                result = self.signed(rs1_val, 64) * rs2_val
                return (result >> 64) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x3:  # MULHU
                result = rs1_val * rs2_val
                return (result >> 64) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x4:  # DIV
                if rs2_val == 0:
                    return 0xFFFFFFFFFFFFFFFF
                result = self.signed(rs1_val, 64) // self.signed(rs2_val, 64)
                return result & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x5:  # DIVU
                if rs2_val == 0:
                    return 0xFFFFFFFFFFFFFFFF
                return (rs1_val // rs2_val) & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x6:  # REM
                if rs2_val == 0:
                    return rs1_val
                result = self.signed(rs1_val, 64) % self.signed(rs2_val, 64)
                return result & 0xFFFFFFFFFFFFFFFF
            elif funct3 == 0x7:  # REMU
                if rs2_val == 0:
                    return rs1_val
                return (rs1_val % rs2_val) & 0xFFFFFFFFFFFFFFFF
        return 0

    def execute_i_type(self, funct3, rs1_val, imm):
        """Execute I-type ALU instruction"""
        if funct3 == 0x0:  # ADDI
            return (rs1_val + imm) & 0xFFFFFFFFFFFFFFFF
        elif funct3 == 0x1:  # SLLI
            shamt = imm & 0x3F
            return (rs1_val << shamt) & 0xFFFFFFFFFFFFFFFF
        elif funct3 == 0x2:  # SLTI
            return 1 if self.signed(rs1_val, 64) < self.signed(imm, 12) else 0
        elif funct3 == 0x3:  # SLTIU
            return 1 if rs1_val < (imm & 0xFFF) else 0
        elif funct3 == 0x4:  # XORI
            return rs1_val ^ imm
        elif funct3 == 0x5:  # SRLI/SRAI
            shamt = imm & 0x3F
            if (imm >> 10) & 0x1:  # SRAI
                val = self.signed(rs1_val, 64)
                return (
                    self.sext(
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
            data=0,  # Will be filled when response arrives
            is_write=False,
        )

    def execute_store(self, funct3, rs1_val, rs2_val, imm):
        """Execute store instruction - returns memory access info"""
        addr = (rs1_val + imm) & 0xFFFFFFFFFFFFFFFF

        size_map = {0: 1, 1: 2, 2: 4, 3: 8}
        size = size_map.get(funct3, 8)

        # Mask and align data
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
        # RISC-V Linux syscall ABI:
        # a7 (x17) = syscall number
        # a0-a5 (x10-x15) = arguments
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
            result = self.handle_sys_write(a0, a1, a2)
        elif syscall_num == 93:  # sys_exit
            unified_print(f"EXIT: code={a0}")
            halted = True
        elif syscall_num == 214:  # sys_brk
            result = a0 if a0 != 0 else 0x10000000
        elif syscall_num == 222:  # sys_mmap
            result = 0x20000000
        elif syscall_num == 96:  # sys_exit_group
            unified_print(f"EXIT_GROUP: code={a0}")
            halted = True
        elif syscall_num == 63:  # sys_read
            result = self.handle_sys_read(a0, a1, a2)
        elif syscall_num == 80:  # sys_fstat
            result = 0
        elif syscall_num == 57:  # sys_close
            result = 0
        elif syscall_num == 56:  # sys_openat
            result = 3  # Return a file descriptor
        elif syscall_num == 160:  # sys_uname
            result = 0
        elif syscall_num == 172:  # sys_getpid
            result = 1
        elif syscall_num == 178:  # sys_gettid
            result = 1
        elif syscall_num == 113:  # sys_clock_gettime
            result = 0
        elif syscall_num == 169:  # sys_gettimeofday
            result = 0
        elif syscall_num == 290:  # sys_exit_group
            unified_print(f"EXIT_GROUP: code={a0}")
            halted = True
        else:
            unified_print(f"UNHANDLED SYSCALL: {syscall_num}")
            result = -1

        return result, halted

    def handle_sys_write(self, fd, buf, count):
        """Handle sys_write syscall"""
        if fd == 1 or fd == 2:  # stdout or stderr
            unified_print(f"WRITE: fd={fd} buf={buf:x} count={count}")
            return count
        return -1

    def handle_sys_read(self, fd, buf, count):
        """Handle sys_read syscall"""
        unified_print(f"READ: fd={fd} buf={buf:x} count={count}")
        return 0  # EOF

    def sext(self, val, bits):
        """Sign-extend a value to 64 bits"""
        if val & (1 << (bits - 1)):
            # Sign bit is set, extend with 1s
            return val | (~((1 << bits) - 1) & 0xFFFFFFFFFFFFFFFF)
        return val

    def signed(self, val, bits):
        """Convert unsigned to signed"""
        if val & (1 << (bits - 1)):
            return val - (1 << bits)
        return val

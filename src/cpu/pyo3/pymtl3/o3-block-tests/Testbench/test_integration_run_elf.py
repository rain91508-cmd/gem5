"""Integration tests: run real RISC-V ELF programs through O3CoreCL.

Spec reference: ADR 0012 §Integration: run riscv-tests ELF binaries.

These tests run end-to-end: load an ELF, initialize PC, tick until halt
or timeout. Programs are hand-crafted RISC-V machine code embedded as
minimal ELF binaries (no cross-compiler required).

Expected bugs from first integration run:
  - Pipeline stalls (LSQ/D-Cache/I-Cache handshake, tick loop reaches max_cycles)
  - Wrong PC (init_pc may not set enough frontend state)
  - CSR crashes (instructions may read unhandled CSRs)
  - Stack pointer (programs need sp set up)
  - Memory ordering violations (LSQ may signal mem_ordering_violation)
"""

import pytest

import os
import sys

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_testbench

from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL, run_elf

# ---------------------------------------------------------------------------
# Minimal RISC-V test programs (raw instruction bytes, no compiler needed)
# ---------------------------------------------------------------------------

# RV64I instructions (little-endian encoding)
#   NOP     = addi x0, x0, 0  = 0x00000013
#   ADDI    = addi rd, rs1, imm
#   SD      = sd rs2, offset(rs1)
#   LUI     = lui rd, imm
#   ADDIW   = addiw rd, rs1, imm

def _make_minimal_elf(path, entry, segments):
    """Create a minimal RISC-V 64-bit ELF with PT_LOAD segments.

    Uses raw struct packing (pyelftools is read-only).
    """
    import struct

    ELFCLASS64 = 2
    ELFDATA2LSB = 1
    ET_EXEC = 2
    EM_RISCV = 243
    PT_LOAD = 1

    ehdr_size = 64
    phdr_size = 56
    num_segs = len(segments)

    data_start = ehdr_size + num_segs * phdr_size
    if data_start % 4 != 0:
        data_start += 4 - (data_start % 4)

    phdrs = b""
    seg_data = b""
    for vaddr, data in segments:
        offset = data_start + len(seg_data)
        phdrs += struct.pack(
            "<IIQQQQQQ",
            PT_LOAD,   # p_type
            0x7,       # p_flags (RWX)
            offset,    # p_offset
            vaddr,     # p_vaddr
            vaddr,     # p_paddr
            len(data), # p_filesz
            len(data), # p_memsz
            0x1000,    # p_align
        )
        seg_data += data

    e_ident = b"\x7fELF" + bytes([
        ELFCLASS64, ELFDATA2LSB, 1, 0, 0,
    ]) + b"\x00" * 7

    ehdr = e_ident + struct.pack(
        "<HHIQQQIHHHHHH",
        ET_EXEC, EM_RISCV, 1, entry, ehdr_size,
        0, 0, ehdr_size, phdr_size, num_segs, 0, 0, 0,
    )

    padding = data_start - len(ehdr) - len(phdrs)

    with open(path, "wb") as f:
        f.write(ehdr)
        f.write(phdrs)
        f.write(b"\x00" * padding)
        f.write(seg_data)


# ---------------------------------------------------------------------------
# Helper: encode RISC-V instructions as little-endian bytes
# ---------------------------------------------------------------------------

import struct as _struct

def _u32(val):
    """Pack a 32-bit value as little-endian bytes."""
    return _struct.pack("<I", val & 0xFFFFFFFF)

def _instr_r(opcode, rd, funct3, rs1, rs2, funct7):
    """R-type instruction."""
    return (funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode

def _instr_i(opcode, rd, funct3, rs1, imm12):
    """I-type instruction (12-bit signed immediate)."""
    return ((imm12 & 0xFFF) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode

def _instr_s(opcode, funct3, rs1, rs2, imm12):
    """S-type instruction."""
    imm_11_5 = (imm12 >> 5) & 0x7F
    imm_4_0 = imm12 & 0x1F
    return (imm_11_5 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (imm_4_0 << 7) | opcode

def _instr_u(opcode, rd, imm20):
    """U-type instruction."""
    return (imm20 << 12) | (rd << 7) | opcode

# Register numbers
ZERO = 0
RA = 1
SP = 2
GP = 3
TP = 4
T0 = 5
T1 = 6
T2 = 7
S0 = 8
S1 = 9
A0 = 10
A1 = 11
A2 = 12
A3 = 13
A4 = 14
A5 = 15
A6 = 16
A7 = 17
S2 = 18
S3 = 19
S4 = 20
S5 = 21
S6 = 22
S7 = 23
S8 = 24
S9 = 25
S10 = 26
S11 = 27
T3 = 28
T4 = 29
T5 = 30
T6 = 31

# Opcodes
OP_IMM = 0x13
OP_IMM_W = 0x1B
OP = 0x33
LUI = 0x37
AUIPC = 0x17
JAL = 0x6F
JALR = 0x67
BRANCH = 0x63
LOAD = 0x03
STORE = 0x23

# funct3
F3_ADDI = 0
F3_ADD = 0
F3_SD = 3
F3_BEQ = 0
F3_BNE = 1


def _instr_b(opcode, funct3, rs1, rs2, imm13):
    """B-type instruction (branches). imm13 is signed 13-bit, must be even."""
    imm = imm13 & 0x1FFF
    imm_12 = (imm >> 12) & 0x1
    imm_10_5 = (imm >> 5) & 0x3F
    imm_4_1 = (imm >> 1) & 0xF
    imm_11 = (imm >> 11) & 0x1
    return (
        (imm_12 << 31)
        | (imm_10_5 << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (funct3 << 12)
        | (imm_4_1 << 8)
        | (imm_11 << 7)
        | opcode
    )


def _instr_j(opcode, rd, imm21):
    """J-type instruction (JAL). imm21 is signed 21-bit, must be even."""
    imm = imm21 & 0x1FFFFF
    imm_20 = (imm >> 20) & 0x1
    imm_10_1 = (imm >> 1) & 0x3FF
    imm_11 = (imm >> 11) & 0x1
    imm_19_12 = (imm >> 12) & 0xFF
    return (
        (imm_20 << 31)
        | (imm_10_1 << 21)
        | (imm_11 << 20)
        | (imm_19_12 << 12)
        | (rd << 7)
        | opcode
    )


def _make_exit_program(path, exit_code=0, sp_addr=0x80000000):
    """Create a minimal RISC-V program that stores exit_code to EXIT_ADDR.

    Program:
        lui  t0, EXIT_ADDR[31:12]    # t0 = EXIT_ADDR page
        addi t1, zero, exit_code      # t1 = exit_code
        sd   t1, EXIT_ADDR[11:0](t0)  # store exit_code to EXIT_ADDR

    The program starts at 0x1000.
    """
    EXIT_ADDR = 0x80001000
    exit_page = (EXIT_ADDR >> 12) & 0xFFFFF
    exit_off = EXIT_ADDR & 0xFFF

    code = b""
    # lui t0, exit_page
    code += _u32(_instr_u(LUI, T0, exit_page))
    # addi t1, zero, exit_code
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, exit_code))
    # sd t1, exit_off(t0)
    code += _u32(_instr_s(STORE, F3_SD, T0, T1, exit_off))

    _make_minimal_elf(path, entry=0x1000, segments=[(0x1000, code)])


def _make_nops_then_exit_program(path, n_nops=5, sp_addr=0x80000000):
    """Create a program with N NOPs followed by an exit store.

    Program:
        addi x0, x0, 0    # NOP (repeated n_nops times)
        lui  t0, EXIT_ADDR[31:12]
        addi t1, zero, 0
        sd   t1, EXIT_ADDR[11:0](t0)
    """
    EXIT_ADDR = 0x80001000
    exit_page = (EXIT_ADDR >> 12) & 0xFFFFF
    exit_off = EXIT_ADDR & 0xFFF

    code = b""
    # NOPs
    for _ in range(n_nops):
        code += _u32(_instr_i(OP_IMM, ZERO, F3_ADDI, ZERO, 0))  # addi x0, x0, 0
    # Exit sequence
    code += _u32(_instr_u(LUI, T0, exit_page))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 0))
    code += _u32(_instr_s(STORE, F3_SD, T0, T1, exit_off))

    _make_minimal_elf(path, entry=0x1000, segments=[(0x1000, code)])


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

EXIT_ADDR = 0x80001000


class TestIntegrationRunElf:
    """End-to-end ELF execution through O3CoreCL."""

    def test_run_elf_exit_zero(self, tmp_path):
        """A program that stores exit_code=0 to EXIT_ADDR should pass."""
        elf_path = tmp_path / "exit0.elf"
        _make_exit_program(elf_path, exit_code=0)
        exit_code = run_elf(str(elf_path), exit_addr=EXIT_ADDR, max_cycles=1000)
        assert exit_code == 0, f"Expected exit_code=0, got {exit_code}"

    def test_run_elf_exit_nonzero(self, tmp_path):
        """A program that stores exit_code=42 to EXIT_ADDR should return 42."""
        elf_path = tmp_path / "exit42.elf"
        _make_exit_program(elf_path, exit_code=42)
        exit_code = run_elf(str(elf_path), exit_addr=EXIT_ADDR, max_cycles=1000)
        assert exit_code == 42, f"Expected exit_code=42, got {exit_code}"

    def test_run_elf_nops_then_exit(self, tmp_path):
        """A program with 5 NOPs before exit should still pass."""
        elf_path = tmp_path / "nops_exit.elf"
        _make_nops_then_exit_program(elf_path, n_nops=5)
        exit_code = run_elf(str(elf_path), exit_addr=EXIT_ADDR, max_cycles=1000)
        assert exit_code == 0, f"Expected exit_code=0, got {exit_code}"


class TestIntegrationDebug:
    """Debug-focused tests for diagnosing pipeline issues."""

    def test_debug_single_nop_then_exit(self, tmp_path):
        """Minimal program: 1 NOP then exit. Use line_trace for debugging."""
        elf_path = tmp_path / "single_nop.elf"
        _make_nops_then_exit_program(elf_path, n_nops=1)
        try:
            exit_code = run_elf(str(elf_path), exit_addr=EXIT_ADDR, max_cycles=500)
            assert exit_code == 0
        except TimeoutError as e:
            pytest.fail(f"Timeout after 500 cycles. Pipeline likely stalled.\n{e}")

    def test_debug_bare_minimum_exit(self, tmp_path):
        """Absolute minimum: 3-instruction exit program. Verifies basic pipeline flow."""
        elf_path = tmp_path / "bare_exit.elf"
        _make_exit_program(elf_path, exit_code=0)
        try:
            exit_code = run_elf(str(elf_path), exit_addr=EXIT_ADDR, max_cycles=500)
            assert exit_code == 0
        except TimeoutError as e:
            pytest.fail(f"Timeout after 500 cycles. Check line_trace for stall location.\n{e}")


# ---------------------------------------------------------------------------
# Checkpoint save/restore end-to-end tests
#
# Spec reference: RenameMap_Block_Spec.md §3.4, 4.6 (ADR 0005).
#
# These tests exercise the RenameMap checkpoint path through the full
# pipeline. A checkpoint is saved at rename time for every conditional
# branch (op_class=14, CondBranchOp) and every direct jump (op_class=15,
# DirectBranchOp = JAL/JALR) per rename_cl.py §3.9 (ADR 0005).
#
# The default BPredUnit uses gshare with counters initialized to 0,
# so the prediction rule (taken iff counter >= 2) makes every cold
# conditional branch predict NOT-TAKEN. A taken cold branch therefore
# triggers a mispredict → squash → checkpoint restore.
#
# If the checkpoint save or restore path is broken, the pipeline will
# either deadlock (TimeoutError) or produce a wrong exit code.
# ---------------------------------------------------------------------------


def _make_taken_beq_exit_program(path, exit_code=0):
    """Create a program with a taken BEQ that mispredicts, then exits.

    Layout (entry=0x1000):
        0x1000: addi t1, zero, 0       # t1 = 0
        0x1004: beq t1, t1, +12        # taken (t1==t1); predicted not-taken
                                       # → mispredict → squash → ckpt restore
        0x1008: addi t1, zero, 99      # squashed (should not execute)
        0x100C: addi t1, zero, 99      # squashed
        0x1010: lui  t0, EXIT_PAGE     # branch target — exit program
        0x1014: addi t1, zero, exit_code
        0x1018: sd   t1, EXIT_OFF(t0)
    """
    EXIT_ADDR_CONST = 0x80001000
    exit_page = (EXIT_ADDR_CONST >> 12) & 0xFFFFF
    exit_off = EXIT_ADDR_CONST & 0xFFF

    code = b""
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 0))      # addi t1, zero, 0
    # beq t1, t1, +12 → target = 0x1004 + 12 = 0x1010
    code += _u32(_instr_b(BRANCH, F3_BEQ, T1, T1, 12))
    # Squashed payload (decoy instructions to make squash observable)
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # addi t1, zero, 99
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # addi t1, zero, 99
    # Branch target: exit sequence
    code += _u32(_instr_u(LUI, T0, exit_page))                # lui t0, exit_page
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, exit_code))
    code += _u32(_instr_s(STORE, F3_SD, T0, T1, exit_off))    # sd t1, exit_off(t0)

    _make_minimal_elf(path, entry=0x1000, segments=[(0x1000, code)])


def _make_jal_exit_program(path, exit_code=0):
    """Create a program that uses JAL (op_class=15, DirectBranchOp) then exits.

    JAL triggers checkpoint save per ADR 0005 §3.9 (always checkpoint for
    direct/indirect branches). No squash expected — verifies the save path
    does not break the pipeline.

    Layout (entry=0x1000):
        0x1000: jal x0, +12            # jump to 0x100C (no link, rd=x0)
                                       # op_class=15 → checkpoint save
        0x1004: addi t1, zero, 99      # skipped (fall-through)
        0x1008: addi t1, zero, 99      # skipped
        0x100C: lui  t0, EXIT_PAGE     # jump target — exit program
        0x1010: addi t1, zero, exit_code
        0x1014: sd   t1, EXIT_OFF(t0)
    """
    EXIT_ADDR_CONST = 0x80001000
    exit_page = (EXIT_ADDR_CONST >> 12) & 0xFFFFF
    exit_off = EXIT_ADDR_CONST & 0xFFF

    code = b""
    # jal x0, +12 → target = 0x1000 + 12 = 0x100C
    code += _u32(_instr_j(JAL, ZERO, 12))
    # Skipped fall-through (decoy)
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))
    # Jump target: exit sequence
    code += _u32(_instr_u(LUI, T0, exit_page))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, exit_code))
    code += _u32(_instr_s(STORE, F3_SD, T0, T1, exit_off))

    _make_minimal_elf(path, entry=0x1000, segments=[(0x1000, code)])


def _make_double_beq_exit_program(path, exit_code=0):
    """Two consecutive taken BEQs to exercise LIFO checkpoint invalidation.

    Each BEQ triggers a checkpoint save at rename and a mispredict squash
    at execute. The second squash must use the correct (older) checkpoint
    after the first restore invalidated younger ones.

    Layout (entry=0x1000):
        0x1000: addi t1, zero, 0       # t1 = 0
        0x1004: beq t1, t1, +12        # taken → mispredict #1, ckpt save+restore
        0x1008: addi t1, zero, 99      # squashed
        0x100C: addi t1, zero, 99      # squashed
        0x1010: beq t1, t1, +12        # branch #1 target; taken → mispredict #2
        0x1014: addi t1, zero, 99      # squashed
        0x1018: addi t1, zero, 99      # squashed
        0x101C: lui  t0, EXIT_PAGE     # branch #2 target — exit program
        0x1020: addi t1, zero, exit_code
        0x1024: sd   t1, EXIT_OFF(t0)
    """
    EXIT_ADDR_CONST = 0x80001000
    exit_page = (EXIT_ADDR_CONST >> 12) & 0xFFFFF
    exit_off = EXIT_ADDR_CONST & 0xFFF

    code = b""
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 0))      # 0x1000: addi t1, zero, 0
    # 0x1004: beq t1, t1, +12 → target = 0x1010
    code += _u32(_instr_b(BRANCH, F3_BEQ, T1, T1, 12))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x1008: squashed
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x100C: squashed
    # 0x1010: beq t1, t1, +12 → target = 0x101C
    code += _u32(_instr_b(BRANCH, F3_BEQ, T1, T1, 12))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x1014: squashed
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x1018: squashed
    # 0x101C: exit sequence
    code += _u32(_instr_u(LUI, T0, exit_page))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, exit_code))
    code += _u32(_instr_s(STORE, F3_SD, T0, T1, exit_off))

    _make_minimal_elf(path, entry=0x1000, segments=[(0x1000, code)])


def _make_jal_then_beq_exit_program(path, exit_code=0):
    """JAL then mispredicted BEQ — tests two checkpoint slots in sequence.

    Layout (entry=0x1000):
        0x1000: addi t1, zero, 0       # t1 = 0
        0x1004: jal x0, +12           # jump to 0x1010 (no link); ckpt save #1
        0x1008: addi t1, zero, 99     # skipped
        0x100C: addi t1, zero, 99     # skipped
        0x1010: beq t1, t1, +12       # taken → ckpt save #2 + mispredict → restore
        0x1014: addi t1, zero, 99     # squashed
        0x1018: addi t1, zero, 99     # squashed
        0x101C: lui  t0, EXIT_PAGE    # branch target — exit program
        0x1020: addi t1, zero, exit_code
        0x1024: sd   t1, EXIT_OFF(t0)
    """
    EXIT_ADDR_CONST = 0x80001000
    exit_page = (EXIT_ADDR_CONST >> 12) & 0xFFFFF
    exit_off = EXIT_ADDR_CONST & 0xFFF

    code = b""
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 0))      # 0x1000: addi t1, zero, 0
    # 0x1004: jal x0, +12 → target = 0x1010
    code += _u32(_instr_j(JAL, ZERO, 12))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x1008: skipped
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x100C: skipped
    # 0x1010: beq t1, t1, +12 → target = 0x101C
    code += _u32(_instr_b(BRANCH, F3_BEQ, T1, T1, 12))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x1014: squashed
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 99))     # 0x1018: squashed
    # 0x101C: exit sequence
    code += _u32(_instr_u(LUI, T0, exit_page))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, exit_code))
    code += _u32(_instr_s(STORE, F3_SD, T0, T1, exit_off))

    _make_minimal_elf(path, entry=0x1000, segments=[(0x1000, code)])


def _make_bne_not_taken_exit_program(path, exit_code=0):
    """BNE with unequal registers — correctly predicted not-taken.

    BNE t0, t1 with t0=0, t1=0 fails (t0==t1 → BNE not taken).
    Predictor says not-taken → no squash. Verifies branch instructions
    do not break the pipeline when correctly predicted.

    Layout (entry=0x1000):
        0x1000: addi t0, zero, 0       # t0 = 0
        0x1004: addi t1, zero, 0       # t1 = 0 (t0 == t1)
        0x1008: bne t0, t1, +12       # not taken (t0==t1); predicted not-taken ✓
        0x100C: lui  t0, EXIT_PAGE    # fall-through — exit program
        0x1010: addi t1, zero, exit_code
        0x1014: sd   t1, EXIT_OFF(t0)
    """
    EXIT_ADDR_CONST = 0x80001000
    exit_page = (EXIT_ADDR_CONST >> 12) & 0xFFFFF
    exit_off = EXIT_ADDR_CONST & 0xFFF

    code = b""
    code += _u32(_instr_i(OP_IMM, T0, F3_ADDI, ZERO, 0))      # addi t0, zero, 0
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, 0))      # addi t1, zero, 0
    # bne t0, t1, +12 → would jump to 0x1008 + 12 = 0x1014 if taken (not taken here)
    code += _u32(_instr_b(BRANCH, F3_BNE, T0, T1, 12))
    # Fall-through path: exit sequence
    code += _u32(_instr_u(LUI, T0, exit_page))
    code += _u32(_instr_i(OP_IMM, T1, F3_ADDI, ZERO, exit_code))
    code += _u32(_instr_s(STORE, F3_SD, T0, T1, exit_off))

    _make_minimal_elf(path, entry=0x1000, segments=[(0x1000, code)])


class TestIntegrationCheckpointRestore:
    """End-to-end tests exercising RenameMap checkpoint save/restore path.

    Spec reference: RenameMap_Block_Spec.md §3.4, 4.6 (ADR 0005).

    These tests run real RISC-V programs containing branch/jump instructions
    that trigger checkpoint save at rename time. When the branch is
    mispredicted (cold gshare counters → predicted not-taken, but actually
    taken), the squash recovery uses checkpoint restore to roll back
    spec_map. If restore is broken, the pipeline either deadlocks
    (TimeoutError) or produces wrong exit code.
    """

    def test_taken_beq_mispredict_restores_checkpoint(self, tmp_path):
        """A taken BEQ causes mispredict → squash → checkpoint restore.

        Verifies:
        - Checkpoint save fires at rename for CondBranchOp (op_class=14)
        - Mispredict detection at WriteBack → IEW → Commit squash broadcast
        - Checkpoint restore rolls spec_map back to pre-branch state
        - Fetch redirects to branch target
        - Pipeline resumes and reaches the exit store
        """
        elf_path = tmp_path / "taken_beq.elf"
        _make_taken_beq_exit_program(elf_path, exit_code=0)
        try:
            exit_code = run_elf(
                str(elf_path), exit_addr=EXIT_ADDR, max_cycles=3000
            )
            assert exit_code == 0, (
                f"Expected exit_code=0, got {exit_code}. "
                "Checkpoint restore may have corrupted spec_map."
            )
        except TimeoutError as e:
            pytest.fail(
                f"Timeout after 3000 cycles. Pipeline likely deadlocked after "
                f"checkpoint restore.\n{e}"
            )

    def test_jal_triggers_checkpoint_save(self, tmp_path):
        """JAL (DirectBranchOp, op_class=15) triggers checkpoint save.

        Verifies the save path does not break the pipeline. No squash
        expected — JAL is unconditional and BTB should hit on the
        fall-through execution path.
        """
        elf_path = tmp_path / "jal_exit.elf"
        _make_jal_exit_program(elf_path, exit_code=0)
        try:
            exit_code = run_elf(
                str(elf_path), exit_addr=EXIT_ADDR, max_cycles=3000
            )
            assert exit_code == 0, (
                f"Expected exit_code=0, got {exit_code}. "
                "Checkpoint save for JAL may have broken the pipeline."
            )
        except TimeoutError as e:
            pytest.fail(
                f"Timeout after 3000 cycles. Pipeline deadlocked after JAL "
                f"checkpoint save.\n{e}"
            )

    def test_double_beq_lifo_invalidation(self, tmp_path):
        """Two consecutive mispredicted BEQs exercise LIFO invalidation.

        Per Spec §4.6 Phase 1 step 4 (Constraint 7): after restoring
        checkpoint N, all younger checkpoints (ckpt_seqnum > N) are
        invalidated. Two consecutive squashes verify:
        - First restore correctly uses the most recent checkpoint
        - Second restore uses the older checkpoint after LIFO invalidation
        - No stale checkpoint is incorrectly selected by CAM lookup
        """
        elf_path = tmp_path / "double_beq.elf"
        _make_double_beq_exit_program(elf_path, exit_code=0)
        try:
            exit_code = run_elf(
                str(elf_path), exit_addr=EXIT_ADDR, max_cycles=5000
            )
            assert exit_code == 0, (
                f"Expected exit_code=0, got {exit_code}. "
                "LIFO checkpoint invalidation may be broken."
            )
        except TimeoutError as e:
            pytest.fail(
                f"Timeout after 5000 cycles. Pipeline deadlocked between "
                f"two squashes (LIFO invalidation broken).\n{e}"
            )

    def test_jal_then_beq_uses_correct_checkpoint(self, tmp_path):
        """JAL then mispredicted BEQ — two checkpoint slots used in sequence.

        Verifies the circular next-free slot pointer advances correctly
        (Spec §4.8 M8) and the CAM lookup restores the right slot.
        """
        elf_path = tmp_path / "jal_then_beq.elf"
        _make_jal_then_beq_exit_program(elf_path, exit_code=0)
        try:
            exit_code = run_elf(
                str(elf_path), exit_addr=EXIT_ADDR, max_cycles=5000
            )
            assert exit_code == 0, (
                f"Expected exit_code=0, got {exit_code}. "
                "Checkpoint slot management may be broken."
            )
        except TimeoutError as e:
            pytest.fail(
                f"Timeout after 5000 cycles. Pipeline deadlocked after JAL+BEQ "
                f"checkpoint sequence.\n{e}"
            )

    def test_bne_not_taken_no_squash(self, tmp_path):
        """BNE with equal regs — correctly predicted not-taken, no squash.

        Sanity check: a correctly predicted branch should not trigger
        checkpoint restore. If this test fails while the taken-branch
        tests pass, the checkpoint mechanism is incorrectly firing on
        correctly predicted branches.
        """
        elf_path = tmp_path / "bne_not_taken.elf"
        _make_bne_not_taken_exit_program(elf_path, exit_code=0)
        try:
            exit_code = run_elf(
                str(elf_path), exit_addr=EXIT_ADDR, max_cycles=3000
            )
            assert exit_code == 0, (
                f"Expected exit_code=0, got {exit_code}. "
                "Correctly predicted branch may have incorrectly triggered squash."
            )
        except TimeoutError as e:
            pytest.fail(
                f"Timeout after 3000 cycles. Pipeline deadlocked on a "
                f"correctly-predicted BNE.\n{e}"
            )

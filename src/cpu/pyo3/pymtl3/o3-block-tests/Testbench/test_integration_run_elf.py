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

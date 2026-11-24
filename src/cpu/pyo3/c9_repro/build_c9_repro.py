#!/usr/bin/env python3
"""Build the F4 C-9 targeted repro ELF (misaligned LR/SC/AMO trap probe).

Bare-metal RV64 ELF (entry 0x80000000, tohost symbol) that executes six
misaligned atomic accesses (lr.w / sc.w / amoadd.w / lr.d / sc.d / amoadd.d at
odd bases), traps them via a recording mtvec handler, and finally validates
that each trap delivered the EXPECTED mcause + mtval pair (pinned to the
verified Spike gold profile rv64gc_zicclsm) before writing tohost=1 (PASS) or
tohost=3 (FAIL).

Usage: python3 build_c9_repro.py [out.elf]
"""
import struct
import sys

BASE = 0x80000000
OFF_HANDLER = 0x140
OFF_DATA = 0x200
OFF_CNT = 0x280
OFF_REC = 0x288  # 6 x (cause, tval) 16-byte records
OFF_EXP_C = 0x2E8  # 6 x expected cause
OFF_EXP_T = 0x318  # 6 x expected tval
OFF_TOHOST = 0x400
OFF_FROMHOST = 0x408

X = {
    "x0": 0, "ra": 1, "sp": 2, "gp": 3, "tp": 4,
    "t0": 5, "t1": 6, "t2": 7, "s0": 8, "s1": 9,
    "a0": 10, "a1": 11, "a2": 12, "a3": 13, "a4": 14, "a5": 15,
    "s2": 18, "s3": 19,
    "t3": 28, "t4": 29, "t5": 30, "t6": 31,
}

DATA = BASE + OFF_DATA
TOHOST = BASE + OFF_TOHOST

# (expected mcause, expected mtval) per case, pinned to the Spike gold profile
# rv64gc_zicclsm (vendored fork mmu.cc + probe run):
#   misaligned LR        -> load access fault  (5), tval = EA
#   misaligned SC / AMO  -> store access fault (7), tval = EA
# (Without Zicclsm the same accesses raise 4 / 6; the ma_addr handler accepts
# either, but the zicclsm gold pins this repro.)
EXPECTED = [
    (5, DATA + 1),  # lr.w     @ data+1
    (7, DATA + 2),  # sc.w     @ data+2
    (7, DATA + 3),  # amoadd.w @ data+3
    (5, DATA + 1),  # lr.d     @ data+1
    (7, DATA + 2),  # sc.d     @ data+2
    (7, DATA + 3),  # amoadd.d @ data+3
]


def enc_i(imm, rs1, funct3, rd, opcode):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def enc_r(funct7, rs2, rs1, funct3, rd, opcode):
    return (
        ((funct7 & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15)
        | (funct3 << 12) | (rd << 7) | opcode
    )


def enc_s(imm, rs2, rs1, funct3, opcode):
    imm &= 0xFFF
    return (
        ((imm >> 5) << 25) | (rs2 << 20) | (rs1 << 15)
        | (funct3 << 12) | ((imm & 0x1F) << 7) | opcode
    )


def enc_b(imm, rs2, rs1, funct3, opcode):
    imm &= 0x1FFF
    return (
        (((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25)
        | (rs2 << 20) | (rs1 << 15) | (funct3 << 12)
        | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) | opcode
    )


def enc_j(imm, rd, opcode):
    imm &= 0x1FFFFF
    return (
        (((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21)
        | (((imm >> 11) & 1) << 20) | (((imm >> 12) & 0xFF) << 12)
        | (rd << 7) | opcode
    )


def enc_slli(rd, rs1, shamt):
    return ((shamt & 0x3F) << 20) | (rs1 << 15) | (1 << 12) | (rd << 7) | 0x13


def assemble(prog, base):
    labels = {}
    addr = base
    for ins in prog:
        if ins[0] == "label":
            labels[ins[1]] = addr
        elif ins[0] == "la":
            addr += 8
        else:
            addr += 4
    out = []
    addr = base
    for ins in prog:
        op = ins[0]
        if op == "label":
            continue
        if op == "lui":
            out.append(((ins[2] & 0xFFFFF) << 12) | (X[ins[1]] << 7) | 0x37)
        elif op == "la":  # auipc rd,0 ; addi rd, rd, target-PC(auipc)
            rd = X[ins[1]]
            target = ins[2]
            auipc_addr = addr
            out.append((rd << 7) | 0x17)  # auipc rd, 0
            addr += 4
            out.append(enc_i(target - auipc_addr, rd, 0, rd, 0x13))
        elif op == "addi":
            out.append(enc_i(ins[3], X[ins[2]], 0, X[ins[1]], 0x13))
        elif op == "slli":
            out.append(enc_slli(X[ins[1]], X[ins[2]], ins[3]))
        elif op == "csrw":
            out.append((ins[1] << 20) | (X[ins[2]] << 15) | (1 << 12) | 0x73)
        elif op == "csrr":
            out.append((ins[2] << 20) | (2 << 12) | (X[ins[1]] << 7) | 0x73)
        elif op == "mret":
            out.append(0x30200073)
        elif op == "ebreak":
            out.append(0x00100073)
        elif op == "lr":  # lr.w/d rd, (rs1) — funct5=00010 (encoding.h MATCH_LR_*)
            funct3 = 2 if ins[1] == "w" else 3
            out.append(enc_r(0x08, 0, X[ins[3]], funct3, X[ins[2]], 0x2F))
        elif op == "sc":  # sc.w/d rd, rs2, (rs1) — funct5=00011 (MATCH_SC_*)
            funct3 = 2 if ins[1] == "w" else 3
            out.append(enc_r(0x0C, X[ins[3]], X[ins[4]], funct3, X[ins[2]], 0x2F))
        elif op == "amoadd":  # amoadd.w/d rd, rs2, (rs1)
            funct3 = 2 if ins[1] == "w" else 3
            out.append(enc_r(0x00, X[ins[3]], X[ins[4]], funct3, X[ins[2]], 0x2F))
        elif op == "ld":
            out.append(enc_i(ins[3], X[ins[2]], 3, X[ins[1]], 0x03))
        elif op == "sd":
            out.append(enc_s(ins[3], X[ins[1]], X[ins[2]], 3, 0x23))
        elif op == "add":
            out.append(enc_r(0, X[ins[3]], X[ins[2]], 0, X[ins[1]], 0x33))
        elif op == "bne":
            out.append(enc_b(labels[ins[3]] - addr, X[ins[2]], X[ins[1]], 1, 0x63))
        elif op == "j":
            out.append(enc_j(labels[ins[1]] - addr, 0, 0x6F))
        else:
            raise ValueError(f"unknown op {op}")
        addr += 4
    return out


FULL_PROG = [
    # -- mtvec = handler --
    ("la", "t0", BASE + OFF_HANDLER),
    ("csrw", 0x305, "t0"),
    # -- s0 = data base --
    ("la", "s0", DATA),
    # -- the six misaligned atomic accesses (EA = rs1 value) --
    ("addi", "a0", "s0", 1),
    ("lr", "w", "a1", "a0"),
    ("addi", "a0", "s0", 2),
    ("sc", "w", "a1", "x0", "a0"),
    ("addi", "a0", "s0", 3),
    ("amoadd", "w", "a1", "x0", "a0"),
    ("addi", "a0", "s0", 1),
    ("lr", "d", "a1", "a0"),
    ("addi", "a0", "s0", 2),
    ("sc", "d", "a1", "x0", "a0"),
    ("addi", "a0", "s0", 3),
    ("amoadd", "d", "a1", "x0", "a0"),
    # -- validate: trap_count == 6 --
    ("la", "t3", BASE + OFF_CNT),
    ("ld", "t4", "t3", 0),
    ("addi", "t0", "x0", 6),
    ("bne", "t4", "t0", "fail"),
    # -- validate: per-case (cause, tval) --
    ("la", "s1", BASE + OFF_REC),
    ("la", "s2", BASE + OFF_EXP_C),
    ("la", "s3", BASE + OFF_EXP_T),
    ("addi", "t5", "x0", 0),  # i = 0
    ("label", "loop"),
    ("slli", "t6", "t5", 4),  # i*16
    ("add", "t0", "s1", "t6"),  # &rec[i]
    ("ld", "t1", "t0", 0),  # got cause
    ("slli", "t6", "t5", 3),  # i*8
    ("add", "t2", "s2", "t6"),
    ("ld", "t3", "t2", 0),  # exp cause
    ("bne", "t1", "t3", "fail"),
    ("ld", "t1", "t0", 8),  # got tval
    ("add", "t2", "s3", "t6"),
    ("ld", "t3", "t2", 0),  # exp tval
    ("bne", "t1", "t3", "fail"),
    ("addi", "t5", "t5", 1),
    ("addi", "t0", "x0", 6),
    ("bne", "t5", "t0", "loop"),
    # -- pass --
    ("addi", "t0", "x0", 1),
    ("la", "t2", TOHOST),
    ("sd", "t0", "t2", 0),
    ("label", "phalt"),
    ("j", "phalt"),
    ("label", "fail"),
    ("addi", "t0", "x0", 3),
    ("la", "t2", TOHOST),
    ("sd", "t0", "t2", 0),
    ("label", "fhalt"),
    ("j", "fhalt"),
]

HANDLER = [
    ("csrr", "t0", 0x342),  # mcause
    ("csrr", "t1", 0x343),  # mtval
    ("la", "t3", BASE + OFF_CNT),
    ("ld", "t4", "t3", 0),  # n
    ("slli", "t5", "t4", 4),  # n*16
    ("la", "t6", BASE + OFF_REC),
    ("add", "t6", "t6", "t5"),  # &rec[n]
    ("sd", "t0", "t6", 0),  # rec[n].cause
    ("sd", "t1", "t6", 8),  # rec[n].tval
    ("addi", "t4", "t4", 1),
    ("sd", "t4", "t3", 0),  # cnt++
    ("csrr", "t2", 0x341),  # mepc
    ("addi", "t2", "t2", 4),
    ("csrw", 0x341, "t2"),  # mepc += 4
    ("mret",),
]


def build_elf(path, prog_override=None):
    main = assemble(prog_override if prog_override is not None else FULL_PROG, BASE)
    main_bytes = b"".join(struct.pack("<I", w) for w in main)
    assert len(main_bytes) <= OFF_HANDLER, f"main too large: {len(main_bytes):#x}"
    handler = assemble(HANDLER, BASE + OFF_HANDLER)
    handler_bytes = b"".join(struct.pack("<I", w) for w in handler)
    assert len(handler_bytes) <= OFF_DATA - OFF_HANDLER

    img = bytearray(OFF_FROMHOST + 16)
    img[0:len(main_bytes)] = main_bytes
    img[OFF_HANDLER:OFF_HANDLER + len(handler_bytes)] = handler_bytes
    for i in range(32):
        img[OFF_DATA + i] = (0xA0 + i) & 0xFF
    exp_c = b"".join(struct.pack("<Q", c) for c, _ in EXPECTED)
    exp_t = b"".join(struct.pack("<Q", t) for _, t in EXPECTED)
    img[OFF_EXP_C:OFF_EXP_C + len(exp_c)] = exp_c
    img[OFF_EXP_T:OFF_EXP_T + len(exp_t)] = exp_t

    # ---- ELF64 header/program header ----
    ehdr_size, phdr_size, phnum = 64, 56, 1

    syms = [
        ("", 0, 0, 0),
        ("_start", BASE, 0x12, 1),
        ("handler", BASE + OFF_HANDLER, 0x12, 1),
        ("tohost", BASE + OFF_TOHOST, 0x11, 2),
        ("fromhost", BASE + OFF_FROMHOST, 0x11, 2),
        ("data", BASE + OFF_DATA, 0x11, 2),
        ("cnt", BASE + OFF_CNT, 0x11, 2),
        ("rec", BASE + OFF_REC, 0x11, 2),
    ]
    strtab = b"\0"
    sym_entries = []
    for name, val, info, shndx in syms:
        name_off = len(strtab)
        strtab += name.encode() + b"\0"
        sym_entries.append(struct.pack("<IBBHQQ", name_off, info, 0, shndx, val, 0))
    symtab = b"".join(sym_entries)

    shstrtab = b"\0.symtab\0.strtab\0.shstrtab\0.text\0.data\0"
    sh_names = {}
    idx = 0
    while idx < len(shstrtab):
        end = shstrtab.index(b"\0", idx)
        name = shstrtab[idx:end].decode()
        if name:
            sh_names[name] = idx
        idx = end + 1

    off_symtab = ehdr_size + phdr_size
    off_strtab = off_symtab + len(symtab)
    off_shstrtab = off_strtab + len(strtab)
    off_image = off_shstrtab + len(shstrtab)
    pad = (16 - (off_image % 16)) % 16
    off_image += pad

    phdr = struct.pack(
        "<IIQQQQQQ",
        1, 7,  # PT_LOAD, R+W+X
        off_image, BASE, BASE,
        len(img), len(img), 0x1000,
    )

    off_shdr = off_image + len(img)
    shdrs = b""
    shdrs += struct.pack("<IIQQQQIIQQ", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    shdrs += struct.pack("<IIQQQQIIQQ", sh_names[".text"], 1, 6, BASE,
                         off_image, len(main_bytes), 0, 0, 4, 0)
    shdrs += struct.pack("<IIQQQQIIQQ", sh_names[".data"], 1, 3, BASE + OFF_DATA,
                         off_image + OFF_DATA, len(img) - OFF_DATA, 0, 0, 8, 0)
    shdrs += struct.pack("<IIQQQQIIQQ", sh_names[".symtab"], 2, 0, 0,
                         off_symtab, len(symtab), 4, 1, 8, 24)
    shdrs += struct.pack("<IIQQQQIIQQ", sh_names[".strtab"], 3, 0, 0,
                         off_strtab, len(strtab), 0, 0, 1, 0)
    shdrs += struct.pack("<IIQQQQIIQQ", sh_names[".shstrtab"], 3, 0, 0,
                         off_shstrtab, len(shstrtab), 0, 0, 1, 0)

    ehdr = struct.pack(
        "<16sHHIQQQIHHHHHH",
        b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\0" * 8,
        2, 0xF3, 1,  # ET_EXEC, EM_RISCV
        BASE, 64, off_shdr, 0,
        64, 56, phnum,
        64, 6, 5,  # shstrndx = 5
    )

    with open(path, "wb") as f:
        f.write(ehdr)
        f.write(phdr)
        f.write(symtab)
        f.write(strtab)
        f.write(shstrtab)
        f.write(b"\0" * pad)
        f.write(bytes(img))
        f.write(shdrs)
    print(f"wrote {path} ({off_shdr + len(shdrs)} bytes), entry={BASE:#x}")


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "c9_ma_amo.elf"
    if len(sys.argv) > 2 and sys.argv[2] == "ebreak":
        # Variant: same stream shape but a plain EBREAK trap (cause 3) in the
        # case-1 slot and ALL-ALIGNED atomics afterwards — isolates whether
        # the post-trap squashed-SC drain wedge is pre-existing (independent
        # of the F4 C-9 raise).  No validation: straight to the pass store.
        new_prog = []
        for ins in FULL_PROG:
            if ins[0] == "label" and ins[1] == "loop":
                break
            if ins[:3] == ("lr", "w", "a1"):
                new_prog.append(("ebreak",))
            elif ins[0] == "addi" and ins[1] == "a0":
                new_prog.append(("addi", "a0", "s0", 0))
            elif ins[:2] == ("la", "t3"):  # validation prologue onwards
                break
            else:
                new_prog.append(ins)
        new_prog += [
            ("addi", "t0", "x0", 1),
            ("la", "t2", TOHOST),
            ("sd", "t0", "t2", 0),
            ("label", "phalt"),
            ("j", "phalt"),
        ]
        build_elf(out, prog_override=new_prog)
    else:
        build_elf(out)

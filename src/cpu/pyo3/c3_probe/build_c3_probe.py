#!/usr/bin/env python3
"""Build the C3 targeted repro ELF (AMO/LR/SC translate-typing cause probe).

Bare-metal RV64 ELF (entry 0x80000000, tohost symbol) that boots in M-mode,
enables Sv39 (satp) with a hand-built page table, and enters S-mode where
three atomic accesses run against mapped / unmapped / read-only pages:

  (a) LR  on an UNMAPPED page   -> load page fault  (13), tval = EA
  (b) AMO on a READ-ONLY page   -> store/AMO page fault (15), tval = EA,
                                   rd (t0) UNCHANGED  (no partial rd/result)
  (c) SC  on an UNMAPPED page   -> store/AMO page fault (15), tval = EA

Each trap is recorded by a recording mtvec handler (cause, tval) and skipped
(mepc += 4).  The tail validates the record stream and the (b) rd sentinel
before writing tohost=1 (PASS) or tohost=3 (FAIL).

Pinned to the C3 ruling (2026-11-20): AMO translations are STORE/AMO-typed
(page fault 15 / access fault 7, W-permission enforced — Spike mmu_t::amo ->
store_slow_path parity), LR stays load-typed (13/5), SC stays store-typed
(15/7).

Run (from src/cpu/pyo3):
  env -u LD_LIBRARY_PATH PYO3_PYMTL3_COPY=<copy> PYMTL3_DETERMINISTIC_SCHED=1 \
    PATH=/home/chenpeng/gem5/venv/bin:$PATH \
    python3 _run_one_test_worker.py <copy>/c3_probe/c3_amo_cause.elf \
    --max-cycles 60000
Exit=1 (tohost=1) is PASS; exit=3 (tohost=3) is FAIL.

Usage: python3 build_c3_probe.py [out.elf]
"""
import struct
import sys

BASE = 0x80000000
OFF_HANDLER = 0x300
OFF_TOHOST = 0x400
OFF_FROMHOST = 0x408
OFF_CNT = 0x410
OFF_REC = 0x418  # 4 x (cause, tval) 16-byte records
OFF_EXP_C = 0x460  # 4 x expected cause
OFF_EXP_T = 0x480  # 4 x expected tval
OFF_SENTINEL = 0x4A0
OFF_SATP = 0x4A8
OFF_ROOT = 0x2000  # Sv39 root table (4 KiB)
OFF_L1 = 0x3000  # L1 table
OFF_L0 = 0x4000  # L0 table
OFF_RO_PAGE = 0x5000  # read-only leaf's PA page (0xAA fill)
IMG_SIZE = 0x6000

TOHOST = BASE + OFF_TOHOST

# Case virtual addresses (Sv39, all in VPN2=4 region)
VA_RO = 0x100000000  # L0[0]: read-only leaf (R|A, NO W) -> PA 0x80005000
VA_LR_UNMAPPED = 0x100001000  # L0[1] = 0 -> unmapped
VA_SC_UNMAPPED = 0x100002000  # L0[2] = 0 -> unmapped
VA_AMO_UNMAPPED = 0x100003000  # L0[3] = 0 -> unmapped

# (expected mcause, expected mtval) per case, per the C3 ruling:
#   LR keeps the LOAD class -> 13; AMO/SC are STORE/AMO class -> 15.
EXPECTED = [
    (13, VA_LR_UNMAPPED),  # (a) lr.w  @ unmapped
    (15, VA_RO),  # (b) amoadd.w @ read-only (no partial rd)
    (15, VA_SC_UNMAPPED),  # (c) sc.w  @ unmapped
    (15, VA_AMO_UNMAPPED),  # (d) amoadd.w @ unmapped — the C3 cause pin
    # (d) is the defect's cosim signature (rv64ua-v-lrsc @2783):
    # load-typed LQ half -> 13 wins the shared fault slot (CL 0xd | Spike 0xf).
]
SENTINEL = 0xA5A5A5A5A5A5A5A5

# Baked Sv39 page-table words:
#   root[2] = 1 GiB identity leaf for PA/VA 0x80000000 (code+data+tables):
#             PPN 0x80000 << 10 | V|R|W|X|A|D (0xCF) = 0x200000CF
#   root[4] = pointer to L1 at 0x80003000: PPN 0x80003 << 10 | V = 0x20000C01
#   L1[0]   = pointer to L0 at 0x80004000: PPN 0x80004 << 10 | V = 0x20001001
#   L0[0]   = read-only leaf VA 0x100000000 -> PA 0x80005000:
#             PPN 0x80005 << 10 | V|R|A (0x43) = 0x20001443
#   L0[1], L0[2] = 0 (unmapped)
PTE_ROOT_1G_LEAF = (0x80000 << 10) | 0xCF
PTE_ROOT_L1_PTR = (0x80003 << 10) | 0x1
PTE_L1_L0_PTR = (0x80004 << 10) | 0x1
PTE_L0_RO_LEAF = (0x80005 << 10) | 0x43
SATP_SV39_ROOT = (8 << 60) | (BASE + OFF_ROOT >> 12)

X = {
    "x0": 0, "ra": 1, "sp": 2, "gp": 3, "tp": 4,
    "t0": 5, "t1": 6, "t2": 7, "s0": 8, "s1": 9,
    "a0": 10, "a1": 11, "a2": 12, "a3": 13, "a4": 14, "a5": 15,
    "s2": 18, "s3": 19,
    "t3": 28, "t4": 29, "t5": 30, "t6": 31,
}

# CSR numbers
CSR_MSTATUS = 0x300
CSR_MTVEC = 0x305
CSR_MEPC = 0x341
CSR_MCAUSE = 0x342
CSR_MTVAL = 0x343
CSR_SATP = 0x180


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


def enc_csr(funct3, csr, rs1, rd):
    return ((csr & 0xFFF) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | 0x73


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
        if op == "la":  # auipc rd,0 ; addi rd, rd, target-PC(auipc)
            rd = X[ins[1]]
            target = ins[2]
            if isinstance(target, str):
                target = labels[target]
            auipc_addr = addr
            out.append((rd << 7) | 0x17)  # auipc rd, 0
            addr += 4
            out.append(enc_i(target - auipc_addr, rd, 0, rd, 0x13))
        elif op == "addi":
            out.append(enc_i(ins[3], X[ins[2]], 0, X[ins[1]], 0x13))
        elif op == "slli":
            out.append(enc_slli(X[ins[1]], X[ins[2]], ins[3]))
        elif op == "add":
            out.append(enc_r(0, X[ins[3]], X[ins[2]], 0, X[ins[1]], 0x33))
        elif op == "ld":
            out.append(enc_i(ins[3], X[ins[2]], 3, X[ins[1]], 0x03))
        elif op == "sd":
            out.append(enc_s(ins[3], X[ins[1]], X[ins[2]], 3, 0x23))
        elif op == "csrw":
            out.append(enc_csr(1, ins[1], X[ins[2]], 0))
        elif op == "csrr":
            out.append(enc_csr(2, ins[1], 0, X[ins[2]]))
        elif op == "csrrs":  # csrrs x0, csr, rs1  (set bits)
            out.append(enc_csr(2, ins[1], X[ins[2]], 0))
        elif op == "csrrc":  # csrrc x0, csr, rs1  (clear bits)
            out.append(enc_csr(3, ins[1], X[ins[2]], 0))
        elif op == "sfence":
            out.append(0x12000073)  # sfence.vma x0, x0
        elif op == "mret":
            out.append(0x30200073)
        elif op == "lr":  # lr.w rd, (rs1)
            funct3 = 2 if ins[1] == "w" else 3
            out.append(enc_r(0x08, 0, X[ins[3]], funct3, X[ins[2]], 0x2F))
        elif op == "sc":  # sc.w rd, rs2, (rs1)
            funct3 = 2 if ins[1] == "w" else 3
            out.append(enc_r(0x0C, X[ins[3]], X[ins[4]], funct3, X[ins[2]], 0x2F))
        elif op == "amoadd":  # amoadd.w rd, rs2, (rs1)
            funct3 = 2 if ins[1] == "w" else 3
            out.append(enc_r(0x00, X[ins[3]], X[ins[4]], funct3, X[ins[2]], 0x2F))
        elif op == "bne":
            out.append(enc_b(labels[ins[3]] - addr, X[ins[2]], X[ins[1]], 1, 0x63))
        elif op == "j":
            out.append(enc_j(labels[ins[1]] - addr, 0, 0x6F))
        else:
            raise ValueError(f"unknown op {op}")
        addr += 4
    return out


# ---- register-use contract -----------------------------------------------
# MAIN uses t0/t1/t2/t5/t6 + s1-s3 + a0/a1 freely; the HANDLER clobbers only
# t3/t4/t5/t6, so t0 (the (b) rd sentinel) survives a trap boundary.
# --------------------------------------------------------------------------

FULL_PROG = [
    # ---- M-mode boot ----
    ("la", "t0", BASE + OFF_HANDLER),
    ("csrw", CSR_MTVEC, "t0"),
    ("la", "t0", BASE + OFF_CNT),
    ("sd", "x0", "t0", 0),  # cnt = 0
    ("la", "t0", BASE + OFF_SATP),
    ("ld", "t0", "t0", 0),  # t0 = satp (Sv39, root = BASE+OFF_ROOT)
    ("sfence",),
    ("csrw", CSR_SATP, "t0"),
    ("sfence",),
    # mstatus.MPP = S  (MPP mask 0x1800 clear, then 0x800 set)
    ("addi", "t3", "x0", 3),
    ("slli", "t3", "t3", 11),
    ("csrrc", CSR_MSTATUS, "t3"),
    ("addi", "t3", "x0", 1),
    ("slli", "t3", "t3", 11),
    ("csrrs", CSR_MSTATUS, "t3"),
    ("la", "t0", "s_entry"),
    ("csrw", CSR_MEPC, "t0"),
    ("mret",),

    # ---- S-mode cases (fetch + data translated) ----
    ("label", "s_entry"),
    # (a) LR on an UNMAPPED page -> 13
    ("addi", "a0", "x0", 1),
    ("slli", "a0", "a0", 32),  # 0x100000000
    ("addi", "t6", "x0", 1),
    ("slli", "t6", "t6", 12),  # 0x1000
    ("add", "a0", "a0", "t6"),  # VA_LR_UNMAPPED
    ("lr", "w", "t0", "a0"),  # TRAP (a): expect (13, VA_LR_UNMAPPED)
    # (b) AMO on a READ-ONLY page -> 15, rd (t0) unchanged
    ("addi", "a0", "x0", 1),
    ("slli", "a0", "a0", 32),  # VA_RO
    ("addi", "a1", "x0", 0x77),
    ("la", "t2", BASE + OFF_SENTINEL),
    ("ld", "t0", "t2", 0),  # t0 = sentinel
    ("amoadd", "w", "t0", "a1", "a0"),  # TRAP (b): expect (15, VA_RO)
    ("la", "t2", BASE + OFF_SENTINEL),
    ("ld", "t1", "t2", 0),
    ("bne", "t0", "t1", "fail"),  # no partial rd/result
    # (c) SC on an UNMAPPED page -> 15
    ("addi", "a0", "x0", 1),
    ("slli", "a0", "a0", 32),
    ("addi", "t6", "x0", 2),
    ("slli", "t6", "t6", 12),
    ("add", "a0", "a0", "t6"),  # VA_SC_UNMAPPED
    ("sc", "w", "t0", "a1", "a0"),  # TRAP (c): expect (15, VA_SC_UNMAPPED)
    # (d) AMO on an UNMAPPED page -> 15 (the C3 cause pin: the defect's
    # cosim signature was cause 13 from the load-typed LQ half)
    ("addi", "a0", "x0", 1),
    ("slli", "a0", "a0", 32),
    ("addi", "t6", "x0", 3),
    ("slli", "t6", "t6", 12),
    ("add", "a0", "a0", "t6"),  # VA_AMO_UNMAPPED
    ("amoadd", "w", "t0", "a1", "a0"),  # TRAP (d): expect (15, VA_AMO_UNMAPPED)

    # ---- validate: trap_count == 4 ----
    ("la", "t3", BASE + OFF_CNT),
    ("ld", "t4", "t3", 0),
    ("addi", "t0", "x0", 4),
    ("bne", "t4", "t0", "fail"),
    # ---- validate: per-case (cause, tval) ----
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
    ("addi", "t0", "x0", 4),
    ("bne", "t5", "t0", "loop"),
    # ---- pass ----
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
    ("csrr", CSR_MCAUSE, "t3"),
    ("csrr", CSR_MTVAL, "t4"),
    ("la", "t5", BASE + OFF_CNT),
    ("ld", "t6", "t5", 0),  # n
    ("slli", "t5", "t6", 4),  # n*16
    ("la", "t6", BASE + OFF_REC),
    ("add", "t6", "t6", "t5"),  # &rec[n]
    ("sd", "t3", "t6", 0),  # rec[n].cause
    ("sd", "t4", "t6", 8),  # rec[n].tval
    ("la", "t3", BASE + OFF_CNT),
    ("ld", "t4", "t3", 0),
    ("addi", "t4", "t4", 1),
    ("sd", "t4", "t3", 0),  # cnt++
    ("csrr", CSR_MEPC, "t3"),
    ("addi", "t3", "t3", 4),
    ("csrw", CSR_MEPC, "t3"),  # mepc += 4
    # mstatus.MPP = S again (mret sets MPP to the least-privileged mode)
    ("addi", "t3", "x0", 3),
    ("slli", "t3", "t3", 11),
    ("csrrc", CSR_MSTATUS, "t3"),
    ("addi", "t3", "x0", 1),
    ("slli", "t3", "t3", 11),
    ("csrrs", CSR_MSTATUS, "t3"),
    ("mret",),
]


def build_elf(path):
    main = assemble(FULL_PROG, BASE)
    main_bytes = b"".join(struct.pack("<I", w) for w in main)
    assert len(main_bytes) <= OFF_HANDLER, f"main too large: {len(main_bytes):#x}"
    handler = assemble(HANDLER, BASE + OFF_HANDLER)
    handler_bytes = b"".join(struct.pack("<I", w) for w in handler)
    assert len(handler_bytes) <= OFF_TOHOST - OFF_HANDLER

    img = bytearray(IMG_SIZE)
    img[0:len(main_bytes)] = main_bytes
    img[OFF_HANDLER:OFF_HANDLER + len(handler_bytes)] = handler_bytes
    # baked Sv39 tables
    struct.pack_into("<Q", img, OFF_ROOT + 2 * 8, PTE_ROOT_1G_LEAF)
    struct.pack_into("<Q", img, OFF_ROOT + 4 * 8, PTE_ROOT_L1_PTR)
    struct.pack_into("<Q", img, OFF_L1 + 0 * 8, PTE_L1_L0_PTR)
    struct.pack_into("<Q", img, OFF_L0 + 0 * 8, PTE_L0_RO_LEAF)
    # read-only leaf's PA page content (0xAA: a partial rd would publish
    # 0xAAAAAAAA != sentinel)
    for i in range(OFF_RO_PAGE, OFF_RO_PAGE + 0x100):
        img[i] = 0xAA
    # small data
    exp_c = b"".join(struct.pack("<Q", c) for c, _ in EXPECTED)
    exp_t = b"".join(struct.pack("<Q", t) for _, t in EXPECTED)
    img[OFF_EXP_C:OFF_EXP_C + len(exp_c)] = exp_c
    img[OFF_EXP_T:OFF_EXP_T + len(exp_t)] = exp_t
    struct.pack_into("<Q", img, OFF_SENTINEL, SENTINEL)
    struct.pack_into("<Q", img, OFF_SATP, SATP_SV39_ROOT)

    # ---- ELF64 header/program header ----
    ehdr_size, phdr_size, phnum = 64, 56, 1

    syms = [
        ("", 0, 0, 0),
        ("_start", BASE, 0x12, 1),
        ("handler", BASE + OFF_HANDLER, 0x12, 1),
        ("tohost", TOHOST, 0x11, 2),
        ("fromhost", BASE + OFF_FROMHOST, 0x11, 2),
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
    shdrs += struct.pack("<IIQQQQIIQQ", sh_names[".data"], 1, 3, BASE + OFF_CNT,
                         off_image + OFF_CNT, IMG_SIZE - OFF_CNT, 0, 0, 8, 0)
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
    out = sys.argv[1] if len(sys.argv) > 1 else "c3_amo_cause.elf"
    build_elf(out)

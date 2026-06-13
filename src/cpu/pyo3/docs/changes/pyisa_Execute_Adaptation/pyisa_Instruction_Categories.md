# PyISA Instruction Categories Report

> Generated from analysis of `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/util/pyisa/out/riscv/isa_header.py`
> Total instructions analyzed: **919**

---

## 1. Summary Table of Instruction Categories

| # | Category Name | Source Operands | Dest Operands | Special Ops | Count | Example Instructions | Suggested FU |
|---|---|---|---|---|---|---|---|
| 1 | **Int ALU (RR)** | 2 int regs | 1 int reg | — | 75 | ADD, SUB, SLL, SLT, XOR, SRL, OR, AND, MUL, DIV, REM, ADDW, SUBW, MULW, DIVW, C.sub, C.xor, C.or, C.and, C.addw, C.mul, C.add | IntALU |
| 2 | **Int ALU (RI)** | 1 int reg | 1 int reg | — | 66 | ADDI, SLTI, XORI, ORI, ANDI, SLLI, SRLI, ADDIW, C.addi, C.srli, C.andi, C.zext_b, C.sext_b, C.not | IntALU |
| 3 | **Int Load** | 1 int reg | 1 int reg | mem_read | 24 | Lb, Lh, Lw, Ld, Lbu, Lhu, Lwu, C.lw, C.ld, C.lbu, C.lhu, C.lh, C.lwsp, C.ldsp, Cm_pop | LSU |
| 4 | **Int Store** | 2 int regs | — | mem_write | 14 | Sb, Sh, Sw, Sd, C.sb, C.sh, C.sw, C.sd, C.swsp, C.sdsp | LSU |
| 5 | **Float ALU (RR)** | 2 float regs | 1 float reg | — | 27 | Fadd.s/d/h, Fsub.s/d/h, Fmul.s/d/h, Fdiv.s/d/h, Fmin.s/d/h, Fmax.s/d/h, Fsgnj.s/d/h, Fsgnjn.s/d/h, Fsgnjx.s/d/h | FPU |
| 6 | **Float ALU (RI)** | 1 float reg | 1 float reg | — | 15 | Fcvt.s.d, Fcvt.d.s, Fcvt.h.s, Fround.s, Froundnx.s, Fsqrt.s/d/h | FPU |
| 7 | **Float FMA** | 3 float regs | 1 float reg | — | 12 | Fmadd.s/d/h, Fmsub.s/d/h, Fnmsub.s/d/h, Fnmadd.s/d/h | FPU |
| 8 | **Float Compare** | 2 float regs | 1 int reg | — | 15 | Fle.s/d/h, Flt.s/d/h, Feq.s/d/h, Fleq.s/d/h, Fltq.s/d/h | FPU |
| 9 | **Float→Int Convert** | 1 float reg | 1 int reg | — | 19 | Fcvt.w.s, Fcvt.wu.s, Fcvt.l.s, Fcvt.lu.s, Fcvt.w.d, Fcvt.wu.d, Fcvt.l.d, Fcvt.lu.d, Fmv.x.w, Fclass.s/d/h | FPU |
| 10 | **Int→Float Convert** | 1 int reg | 1 float reg | — | 15 | Fcvt.s.w, Fcvt.s.wu, Fcvt.s.l, Fcvt.s.lu, Fcvt.d.w, Fcvt.d.wu, Fcvt.d.l, Fcvt.d.lu, Fmv.w.x | FPU |
| 11 | **Float Load** | 1 int reg | 1 float reg | mem_read | 7 | Flh, Flw, Fld, C.fld, C.flw, C.fldsp, C.flwsp | LSU |
| 12 | **Float Store** | 1 float reg, 1 int reg | — | mem_write | 7 | Fsh, Fsw, Fsd, C.fsd, C.fsw, C.fsdsp, C.fswsp | LSU |
| 13 | **Atomic RMW** | 2 int regs | 1 int reg | atomic_rmw | 11 | Amoadd.w, Amoswap.w, Amoor.w, Amoand.w, Amoxor.w, Amomax.w, Amomaxu.w, Amomin.w, Amominu.w, Amoadd.d, Amoswap.d | LSU |
| 14 | **LR/SC** | 1–2 int regs | 1 int reg | load_reserved / store_conditional | 4 | Lr.w, Lr.d, Sc.w, Sc.d | LSU |
| 15 | **Branch** | 2 int regs, PC, NPC | — | set_npc | 8 | Beq, Bne, Blt, Bge, Bltu, Bgeu, C.beqz, C.bnez | Branch |
| 16 | **Jump (JAL)** | PC, NPC | 1 int reg | set_npc | 2 | Jal, C.jal | Branch |
| 17 | **Jump (JALR)** | 1 int reg, NPC | 1 int reg | set_npc | 2 | Jalr, C.jalr | Branch |
| 18 | **Jump (C.J)** | PC | — | set_npc | 1 | C.j | Branch |
| 19 | **Jump (C.JR)** | 1 int reg | — | set_npc | 1 | C.jr | Branch |
| 20 | **LUI / AUIPC** | PC or imm | 1 int reg | — | 4 | Lui, Auipc, C.lui, C.li | IntALU |
| 21 | **CSR Access** | 0–1 int regs | 1 int reg | read_csr, write_csr | 6 | Csrrw, Csrrs, Csrrc, Csrrwi, Csrrsi, Csrrci | CSR |
| 22 | **System / Privileged** | varies | — | set_npc, do_ecall, do_mret, readMiscReg, setMiscReg | 6 | Ecall, Ebreak, Mret, Sret, Cm_jt, Mnret | System |
| 23 | **Fence** | — | — | do_fence | 3 | Fence, Sfence_vma, Hfence_vvma | System |
| 24 | **Fence.i** | — | — | do_fence_i | 1 | Fence_i | System |
| 25 | **CBO (Cache Block Ops)** | 1 int reg | — | mem_write, readMiscReg | 4 | Cbo.inval, Cbo.clean, Cbo.flush, Cbo.zero | LSU |
| 26 | **Prefetch** | 1 int reg | — | mem_read | 3 | Prefetch.i, Prefetch.r, Prefetch.w | LSU |
| 27 | **Vector ALU (VV/VF)** | vec elements | vec elements | read_vec_element, write_vec_element, get_vl, get_vtype | 293 | Vadd.vv, Vsub.vv, Vmul.vv, Vfadd.vv, Vfmul.vv, Vand.vv, Vor.vv, Vxor.vv, Vrgather.vv, Vslideup, Vslidedown, etc. | VecALU |
| 28 | **Vector ALU (VX/VI)** | 1 int reg, vec elements | vec elements | read_vec_element, write_vec_element, get_vl, get_vtype | 10 | Vadd.vx, Vsub.vx, Vand.vx, Vor.vx, Vxor.vx, Vminu.vx, Vmaxu.vx, etc. | VecALU |
| 29 | **Vector Mask Ops** | vec elements | vec elements or int reg | read_vec_element, get_vl | 13 | Vcpop.m, Vfirst.m, Vmsbf.m, Vmsof.m, Vmsif.m, Vmandn.mm, Vmand.mm, Vmor.mm, Vmxor.mm, Vmorn.mm, etc. | VecALU |
| 30 | **Vector Unit-Stride Load** | 1 int reg | vec elements | get_vl, read_memory, write_vec_element | 8 | Vle8.v, Vle8ff.v, Vle16.v, Vle16ff.v, Vle32.v, Vle32ff.v, Vle64.v, Vle64ff.v | VecLSU |
| 31 | **Vector Unit-Stride Store** | 1 int reg, vec elements | — | get_vl, read_vec_element, write_memory | 4 | Vse8.v, Vse16.v, Vse32.v, Vse64.v | VecLSU |
| 32 | **Vector Indexed/Strided/Segment Load** | — | 1 vec reg | — (stubs) | 52 | Vluxei8.v, Vlse8.v, Vlsseg2e8.v, Vloxei8.v, etc. | VecLSU |
| 33 | **Vector Segment Store** | — | — | — (stubs) | 89 | Vsseg2e8.v, Vsuxei8.v, Vsse8.v, Vssseg2e8.v, Vsoxei8.v, etc. | VecLSU |
| 34 | **Vector Whole-Register Move** | vec elements | vec elements | read_vec_element, write_vec_element | 4 | Vmv1r.v, Vmv2r.v, Vmv4r.v, Vmv8r.v | VecALU |
| 35 | **Vector Scalar Move / Immediate** | imm or int reg | vec elements | get_vl, get_vtype, write_vec_element | 6 | Vid.v, Vmv.v.i, Vmv.v.x, Vfmv.s.f, Vfmv.v.f, Vmv.s.x | VecALU |
| 36 | **Vector Extract to Scalar** | vec elements | int or float reg | read_vec_element, get_vtype | 2 | Vfmv.f.s, Vmv.x.s | VecALU |
| 37 | **Vector Config (vsetvl)** | 1–2 int regs | 1 int reg | readMiscReg, setMiscReg | 3 | Vsetvli, Vsetvl, Vsetivli | System |
| 38 | **Compressed Push/Pop/Ret** | 1 int reg (SP) | 1 int reg | mem_read / mem_write, set_npc | 4 | Cm.push, Cm.pop, Cm.popretz, Cm.popret | LSU |
| 39 | **Compressed MVSA** | 2 int regs (implicit) | 2 int regs (implicit) | — | 2 | Cm.mvsa01, Cm.mva01s | IntALU |
| 40 | **Cm.jalt** | NPC | 1 int reg | set_npc, readMiscReg | 1 | Cm.jalt | Branch |
| 41 | **Misc System Stubs** | — | — | do_wfi, readMiscReg | 8 | Wfi, Sinval.vvma, Sfence.w.inval, Sfence.inval.ir, Hinval.vvma, Hinval.gvma, Hfence.gvma, M5Op | System |
| 42 | **Fmvp.d.x** | 2 int regs | 1 float reg | — | 1 | Fmvp.d.x | FPU |
| 43 | **Fcvt.l.d** | 1 float reg, 1 int reg | 1 int reg | — | 1 | Fcvt.l.d | FPU |
| 44 | **Fli (FP Load Imm)** | — | 1 float reg | — | 3 | Fli.s, Fli.d, Fli.h | FPU |

---

## 2. Detailed Category Listings

### Category 1: Int ALU (RR) — 75 instructions
**Source:** 2 int regs | **Dest:** 1 int reg | **Special:** none

**RV32I/RV64I Base:**
ADD, SUB, SLL, SLT, SLTU, XOR, SRL, SRA, OR, AND

**RV64M Multiply/Divide:**
MUL, MULH, MULHSU, MULHU, DIV, DIVU, REM, REMU, MULW, DIVW, DIVUW, REMW, REMUW

**RV64I (W-suffix):**
ADDW, SUBW, SLLW, SRLW, SRAW

**Zbkb (Bitmanip):**
PACK, PACKH, PACKW, ROL, ROR, RORW, ROLW

**Zbb (Basic Bitmanip):**
ANDN, ORN, XNOR, MAX, MAXU, MIN, MINU, SEXT.B, SEXT.H, ZEXT.H

**Zbs (Single-Bit):**
BCLR, BEXT, BINV, BSET

**Zbc (Carryless Multiply):**
CLMUL, CLMULH, CLMULR

**Zba (Address Generation):**
SH1ADD, SH2ADD, SH3ADD, SH1ADD.UW, SH2ADD.UW, SH3ADD.UW, ADD.UW, SLLI.UW

**Zicond (Conditional Ops):**
CZERO.EQZ, CZERO.NEZ

**Compressed:**
C.sub, C.xor, C.or, C.and, C.subw, C.addw, C.mul, C.add

---

### Category 2: Int ALU (RI) — 66 instructions
**Source:** 1 int reg | **Dest:** 1 int reg | **Special:** none

**RV32I/RV64I Base:**
ADDI, SLTI, SLTIU, XORI, ORI, ANDI, SLLI, SRLI, SRAI

**RV64I (W-suffix):**
ADDIW, SLLIW, SRLIW, SRAIW

**Zbb (Basic Bitmanip):**
CLZ, CTZ, CPOP, ORC.B, REV8

**Zbs (Single-Bit Imm):**
BCLRI, BEXTI, BINVI, BSETI

**Zbkb:**
PACKH (imm), PACKW (imm)

**Compressed:**
C.addi, C.addiw, C.srli, C.srai, C.andi, C.zext_b, C.sext_b, C.zext_h, C.sext_h, C.zext_w, C.not, C.slli, C.mv, C.addi4spn, C.addi16sp

---

### Category 3: Int Load — 24 instructions
**Source:** 1 int reg | **Dest:** 1 int reg | **Special:** mem_read

**RV32I/RV64I Base:**
Lb, Lh, Lw, Ld, Lbu, Lhu, Lwu

**Compressed:**
C.lw, C.ld, C.lbu, C.lhu, C.lh, C.lwsp, C.ldsp

**Zcmp (Push/Pop):**
Cm.pop

---

### Category 4: Int Store — 14 instructions
**Source:** 2 int regs | **Dest:** none | **Special:** mem_write

**RV32I/RV64I Base:**
Sb, Sh, Sw, Sd

**Compressed:**
C.sb, C.sh, C.sw, C.sd, C.swsp, C.sdsp

---

### Category 5: Float ALU (RR) — 27 instructions
**Source:** 2 float regs | **Dest:** 1 float reg | **Special:** none

**RV32F/RV64D/Zfh (all s/d/h variants):**
Fadd, Fsub, Fmul, Fdiv, Fmin, Fmax, Fsgnj, Fsgnjn, Fsgnjx

---

### Category 6: Float ALU (RI) — 15 instructions
**Source:** 1 float reg | **Dest:** 1 float reg | **Special:** none

**Float-to-Float Convert (s/d/h):**
Fcvt.s.d, Fcvt.s.h, Fcvt.d.s, Fcvt.d.h, Fcvt.h.s, Fcvt.h.d

**Float Rounding (s/d):**
Fround.s, Froundnx.s, Fround.d, Froundnx.d

**Float Rounding (h):**
Fround.h, Froundnx.h

**Float Sqrt (s/d/h):**
Fsqrt.s, Fsqrt.d, Fsqrt.h

---

### Category 7: Float FMA — 12 instructions
**Source:** 3 float regs | **Dest:** 1 float reg | **Special:** none

**RV32F/RV64D/Zfh (all s/d/h variants):**
Fmadd, Fmsub, Fnmsub, Fnmadd

---

### Category 8: Float Compare — 15 instructions
**Source:** 2 float regs | **Dest:** 1 int reg | **Special:** none

**RV32F/RV64D/Zfh (all s/d/h variants):**
Fle, Flt, Feq, Fleq, Fltq

---

### Category 9: Float→Int Convert — 19 instructions
**Source:** 1 float reg | **Dest:** 1 int reg | **Special:** none

**RV32F/RV64D/Zfh:**
Fcvt.w.s, Fcvt.wu.s, Fcvt.l.s, Fcvt.lu.s
Fcvt.w.d, Fcvt.wu.d, Fcvt.l.d, Fcvt.lu.d
Fcvtmod.w.d
Fcvt.w.h, Fcvt.wu.h, Fcvt.l.h, Fcvt.lu.h

**Float Move to Int:**
Fmv.x.w

**Float Classify:**
Fclass.s, Fclass.d, Fclass.h

---

### Category 10: Int→Float Convert — 15 instructions
**Source:** 1 int reg | **Dest:** 1 float reg | **Special:** none

**RV32F/RV64D/Zfh:**
Fcvt.s.w, Fcvt.s.wu, Fcvt.s.l, Fcvt.s.lu
Fcvt.d.w, Fcvt.d.wu, Fcvt.d.l, Fcvt.d.lu
Fcvt.h.w, Fcvt.h.wu, Fcvt.h.l, Fcvt.h.lu

**Int Move to Float:**
Fmv.w.x

---

### Category 11: Float Load — 7 instructions
**Source:** 1 int reg | **Dest:** 1 float reg | **Special:** mem_read

**RV32F/RV64D/Zfh:**
Flh, Flw, Fld

**Compressed:**
C.fld, C.flw, C.fldsp, C.flwsp

---

### Category 12: Float Store — 7 instructions
**Source:** 1 float reg, 1 int reg | **Dest:** none | **Special:** mem_write

**RV32F/RV64D/Zfh:**
Fsh, Fsw, Fsd

**Compressed:**
C.fsd, C.fsw, C.fsdsp, C.fswsp

---

### Category 13: Atomic RMW — 11 instructions
**Source:** 2 int regs | **Dest:** 1 int reg | **Special:** atomic_rmw

**RV64A:**
Amoadd.w, Amoadd.d, Amoswap.w, Amoswap.d, Amoor.w, Amoand.w, Amoxor.w, Amomax.w, Amomaxu.w, Amomin.w, Amominu.w

---

### Category 14: LR/SC — 4 instructions
**Source:** 1–2 int regs | **Dest:** 1 int reg | **Special:** load_reserved / store_conditional

**RV64A:**
Lr.w, Lr.d, Sc.w, Sc.d

---

### Category 15: Branch — 8 instructions
**Source:** 1–2 int regs, PC, NPC | **Dest:** none | **Special:** set_npc

**RV32I/RV64I:**
Beq, Bne, Blt, Bge, Bltu, Bgeu

**Compressed:**
C.beqz, C.bnez

---

### Category 16: Jump (JAL) — 2 instructions
**Source:** PC, NPC | **Dest:** 1 int reg | **Special:** set_npc

**RV32I/RV64I:**
Jal

**Compressed:**
C.jal

---

### Category 17: Jump (JALR) — 2 instructions
**Source:** 1 int reg, NPC | **Dest:** 1 int reg | **Special:** set_npc

**RV32I/RV64I:**
Jalr

**Compressed:**
C.jalr

---

### Category 18: Jump (C.J) — 1 instruction
**Source:** PC | **Dest:** none | **Special:** set_npc

**Compressed:**
C.j

---

### Category 19: Jump (C.JR) — 1 instruction
**Source:** 1 int reg | **Dest:** none | **Special:** set_npc

**Compressed:**
C.jr

---

### Category 20: LUI / AUIPC — 4 instructions
**Source:** PC or imm | **Dest:** 1 int reg | **Special:** none

**RV32I/RV64I:**
Lui, Auipc

**Compressed:**
C.lui, C.li

---

### Category 21: CSR Access — 6 instructions
**Source:** 0–1 int regs | **Dest:** 1 int reg | **Special:** read_csr, write_csr

**Zicsr:**
Csrrw, Csrrs, Csrrc, Csrrwi, Csrrsi, Csrrci

---

### Category 22: System / Privileged — 6 instructions
**Source:** varies | **Dest:** none | **Special:** set_npc, do_ecall, do_mret, readMiscReg, setMiscReg

**Privileged:**
Ecall, Ebreak, Mret, Sret, Mnret

**Zcmt:**
Cm.jt

---

### Category 23: Fence — 3 instructions
**Source:** none | **Dest:** none | **Special:** do_fence

**RV32I/RV64I:**
Fence

**Privileged:**
Sfence.vma, Hfence.vvma

---

### Category 24: Fence.i — 1 instruction
**Source:** none | **Dest:** none | **Special:** do_fence_i

**Zifencei:**
Fence.i

---

### Category 25: CBO (Cache Block Ops) — 4 instructions
**Source:** 1 int reg | **Dest:** none | **Special:** mem_write, readMiscReg

**Zicbom/Zicboz:**
Cbo.inval, Cbo.clean, Cbo.flush, Cbo.zero

---

### Category 26: Prefetch — 3 instructions
**Source:** 1 int reg | **Dest:** none | **Special:** mem_read

**Zicbop:**
Prefetch.i, Prefetch.r, Prefetch.w

---

### Category 27: Vector ALU (VV/VF) — 293 instructions
**Source:** vec elements (VS1, VS2, VD) | **Dest:** vec elements | **Special:** read_vec_element, write_vec_element, get_vl, get_vtype

**Integer Vector-Vector (195 instructions):**
Vadd.vv, Vsub.vv, Vrsub.vv, Vminu.vv, Vmin.vv, Vmaxu.vv, Vmax.vv, Vand.vv, Vor.vv, Vxor.vv, Vrgather.vv, Vrgatherei16.vv, Vslideup.vx, Vslidedown.vx, Vslide1up.vx, Vslide1down.vx, Vmul.vv, Vmulh.vv, Vmulhu.vv, Vmulhsu.vv, Vdivu.vv, Vdiv.vv, Vremu.vv, Vrem.vv, Vwmul.vv, Vwmulu.vv, Vwmulsu.vv, Vwaddu.vv, Vwadd.vv, Vwsubu.vv, Vwsub.vv, Vwsll.vv, Vsll.vv, Vsrl.vv, Vsra.vv, Vssrl.vv, Vssra.vv, Vnsrl.wv, Vnsra.wv, Vncvt.x.x.w, Vsext.vf2, Vsext.vf4, Vsext.vf8, Vzext.vf2, Vzext.vf4, Vzext.vf8, Vadc.vvm, Vsbc.vvm, Vmadc.vvm, Vmsbc.vvm, Vmadc.vi, Vmadc.vx, Vmerge.vvm, Vmerge.vxm, Vmerge.vim, Vmseq.vv, Vmsne.vv, Vmsltu.vv, Vmslt.vv, Vmsleu.vv, Vmsle.vv, Vmsgtu.vv, Vmsgt.vv, Vsaddu.vv, Vsadd.vv, Vssubu.vv, Vssub.vv, Vaaddu.vv, Vaadd.vv, Vasubu.vv, Vasub.vv, Vsmul.vv, Vssrl.vv, Vssra.vv, Vnclipu.wv, Vnclip.wv, Vredsum.vs, Vredand.vs, Vredor.vs, Vredxor.vs, Vredminu.vs, Vredmin.vs, Vredmaxu.vs, Vredmax.vs, Vwredsumu.vs, Vwredsum.vs, Vcompress.vm, Viota.m, Vandn.vv, Vbrev8.v, Vrev8.v, Vbrev.v, Vclz.v, Vctz.v, Vcpop.v, Vrol.vv, Vror.vv, Vwsll.vv, Vcompress.vm, etc.

**Float Vector-Vector (98 instructions):**
Vfadd.vv, Vfsub.vv, Vfrsub.vv, Vfdiv.vv, Vfmul.vv, Vfmadd.vv, Vfnmadd.vv, Vfmsub.vv, Vfnmsub.vv, Vfwmul.vv, Vfwnmacc.vv, Vfwmsac.vv, Vfwnmsac.vv, Vfmacc.vv, Vfnmacc.vv, Vfmsac.vv, Vfnmsac.vv, Vfmin.vv, Vfmax.vv, Vfsgnj.vv, Vfsgnjn.vv, Vfsgnjx.vv, Vmfeq.vv, Vmfne.vv, Vmflt.vv, Vmfle.vv, Vmfgt.vv, Vmfge.vv, Vfclass.v, Vfcvt.xu.f.v, Vfcvt.x.f.v, Vfcvt.rtz.xu.f.v, Vfcvt.rtz.x.f.v, Vfcvt.f.xu.v, Vfcvt.f.x.v, Vfwcvt.xu.f.v, Vfwcvt.x.f.v, Vfwcvt.rtz.xu.f.v, Vfwcvt.rtz.x.f.v, Vfwcvt.f.xu.v, Vfwcvt.f.x.v, Vfwcvt.f.f.v, Vfncvt.xu.f.w, Vfncvt.x.f.w, Vfncvt.rtz.xu.f.w, Vfncvt.rtz.x.f.w, Vfncvt.f.xu.w, Vfncvt.f.x.w, Vfncvt.f.f.w, Vfredusum.vs, Vfredosum.vs, Vfredmin.vs, Vfredmax.vs, Vfwredusum.vs, Vfwredosum.vs, Vfsqrt.v, Vfrsqrt7.v, Vfrec7.v

---

### Category 28: Vector ALU (VX/VI) — 10 instructions
**Source:** 1 int reg, vec elements | **Dest:** vec elements | **Special:** read_vec_element, write_vec_element, get_vl, get_vtype

**Integer Vector-Scalar:**
Vadd.vx, Vsub.vx, Vrsub.vx, Vminu.vx, Vmin.vx, Vmaxu.vx, Vmax.vx, Vand.vx, Vor.vx, Vxor.vx, Vsaddu.vx, Vsadd.vx, Vssubu.vx, Vssub.vx, etc.

---

### Category 29: Vector Mask Ops — 13 instructions
**Source:** vec elements | **Dest:** vec elements or int reg | **Special:** read_vec_element, get_vl

**Vector Mask:**
Vcpop.m, Vfirst.m, Vmsbf.m, Vmsof.m, Vmsif.m, Vmandn.mm, Vmand.mm, Vmor.mm, Vmxor.mm, Vmorn.mm, Vmnand.mm, Vmnor.mm, Vmxnor.mm

---

### Category 30: Vector Unit-Stride Load — 8 instructions
**Source:** 1 int reg | **Dest:** vec elements | **Special:** get_vl, read_memory, write_vec_element

**Vector Loads:**
Vle8.v, Vle8ff.v, Vle16.v, Vle16ff.v, Vle32.v, Vle32ff.v, Vle64.v, Vle64ff.v

---

### Category 31: Vector Unit-Stride Store — 4 instructions
**Source:** 1 int reg, vec elements | **Dest:** none | **Special:** get_vl, read_vec_element, write_memory

**Vector Stores:**
Vse8.v, Vse16.v, Vse32.v, Vse64.v

---

### Category 32: Vector Indexed/Strided/Segment Load — 52 instructions
**Source:** none (stubs) | **Dest:** 1 vec reg | **Special:** none

These are stub implementations (execute() contains only `pass`). They include:
- Vluxei8.v, Vluxei16.v, Vluxei32.v, Vluxei64.v (indexed unordered load)
- Vlse8.v, Vlse16.v, Vlse32.v, Vlse64.v (strided load)
- Vloxei8.v, Vloxei16.v, Vloxei32.v, Vloxei64.v (indexed ordered load)
- Vlsseg2e8.v through Vlsseg8e64.v (segment strided load)
- Vlsseg2e8ff.v through Vlsseg8e64ff.v (segment strided fault-only-first load)

---

### Category 33: Vector Segment Store — 89 instructions
**Source:** none (stubs) | **Dest:** none | **Special:** none

These are stub implementations (execute() contains only `pass`). They include:
- Vsseg2e8.v through Vsseg8e64.v (segment store)
- Vsuxei8.v through Vsuxei64.v (indexed unordered store)
- Vsse8.v through Vsse64.v (strided store)
- Vssseg2e8.v through Vssseg8e64.v (segment strided store)
- Vsoxei8.v through Vsoxei64.v (indexed ordered store)
- Vs1r.v, Vs2r.v, Vs4r.v, Vs8r.v (whole register store)
- Vsm.v (mask store)

---

### Category 34: Vector Whole-Register Move — 4 instructions
**Source:** vec elements | **Dest:** vec elements | **Special:** read_vec_element, write_vec_element

**Vector Register Move:**
Vmv1r.v, Vmv2r.v, Vmv4r.v, Vmv8r.v

---

### Category 35: Vector Scalar Move / Immediate — 6 instructions
**Source:** imm or int reg | **Dest:** vec elements | **Special:** get_vl, get_vtype, write_vec_element

**Vector Move:**
Vid.v, Vmv.v.i, Vmv.v.x, Vfmv.s.f, Vfmv.v.f, Vmv.s.x

---

### Category 36: Vector Extract to Scalar — 2 instructions
**Source:** vec elements | **Dest:** int or float reg | **Special:** read_vec_element, get_vtype

**Vector Extract:**
Vfmv.f.s, Vmv.x.s

---

### Category 37: Vector Config (vsetvl) — 3 instructions
**Source:** 1–2 int regs | **Dest:** 1 int reg | **Special:** readMiscReg, setMiscReg

**V (Vector Extension):**
Vsetvli, Vsetvl, Vsetivli

---

### Category 38: Compressed Push/Pop/Ret — 4 instructions
**Source:** 1 int reg (SP) | **Dest:** 1 int reg | **Special:** mem_read / mem_write, set_npc

**Zcmp:**
Cm.push, Cm.pop, Cm.popretz, Cm.popret

---

### Category 39: Compressed MVSA — 2 instructions
**Source:** 2 int regs (implicit) | **Dest:** 2 int regs (implicit) | **Special:** none

**Zcmp:**
Cm.mvsa01, Cm.mva01s

---

### Category 40: Cm.jalt — 1 instruction
**Source:** NPC | **Dest:** 1 int reg | **Special:** set_npc, readMiscReg

**Zcmt:**
Cm.jalt

---

### Category 41: Misc System Stubs — 8 instructions
**Source:** none | **Dest:** none | **Special:** do_wfi, readMiscReg, or none

**Privileged / Hypervisor:**
Wfi, Sinval.vvma, Sfence.w.inval, Sfence.inval.ir, Hinval.vvma, Hinval.gvma, Hfence.gvma, M5Op

---

### Category 42: Fmvp.d.x — 1 instruction
**Source:** 2 int regs | **Dest:** 1 float reg | **Special:** none

**Zfa:**
Fmvp.d.x

---

### Category 43: Fcvt.l.d — 1 instruction
**Source:** 1 float reg, 1 int reg | **Dest:** 1 int reg | **Special:** none

**RV64D:**
Fcvt.l.d

---

### Category 44: Fli (FP Load Imm) — 3 instructions
**Source:** none | **Dest:** 1 float reg | **Special:** none

**Zfa:**
Fli.s, Fli.d, Fli.h

---

## 3. Instructions That Don't Fit Cleanly

The following instructions are unique or have unusual operand signatures that don't group well:

1. **Fmvp.d.x** (Category 42): The only instruction with `2 int regs → 1 float reg` — a packed float move from two integer registers.

2. **Fcvt.l.d** (Category 43): The only instruction with `1 float reg + 1 int reg → 1 int reg` — a 64-bit float-to-int conversion that reads an extra integer register for rounding mode.

3. **Fli.s/d/h** (Category 44): The only instructions with `none → 1 float reg` — load float immediate constants.

4. **Cm.mvsa01 / Cm.mva01s** (Category 39): Compressed instructions that move values between `s0–s1` and `a0–a1` using implicit register pairs. They have no `srcRegSpecs` or `destRegSpecs` but use `get_int_reg`/`set_int_reg` internally.

5. **Cm.jalt** (Category 40): A table jump that reads NPC and a misc register (JVT) and writes both an int reg and NPC — a unique combination.

6. **Mnret** (Category 22 subset): The only instruction using `readMiscReg` + `setMiscReg` + `set_npc` together (MNRET from hypervisor extension).

7. **Hfence.gvma** (Category 41 subset): The only instruction with `2 int regs → none + readMiscReg` (hypervisor fence).

8. **Vector Segment Load/Store Stubs** (Categories 32–33, 141 instructions): These have `pass`-only execute() methods. They are placeholder stubs that will need proper implementations with memory access and vector element read/write operations.

---

## 4. Summary Statistics

| Functional Unit | Instruction Count | % of Total |
|---|---|---|
| **IntALU** | 147 | 16.0% |
| **LSU** (scalar loads/stores/atomics/CBO/prefetch) | 72 | 7.8% |
| **FPU** | 107 | 11.6% |
| **Branch** (branches + jumps) | 16 | 1.7% |
| **CSR** | 6 | 0.7% |
| **System** (ecall/ebreak/mret/fence/vsetvl/misc) | 21 | 2.3% |
| **VecALU** (vector compute + mask + move) | 328 | 35.7% |
| **VecLSU** (vector load/store, including stubs) | 153 | 16.6% |
| **VecLSU Stubs** (segment/indexed/strided, pass-only) | 141 | 15.3% |
| **Compressed Stack** (push/pop/popret/mvsa) | 6 | 0.7% |
| **Misc Stubs** (Wfi, Sinval, Hinval, M5Op) | 8 | 0.9% |
| **Unique / Edge Cases** | 6 | 0.7% |

---

## 5. Notes on the Analysis

1. **Register spec naming conventions**: The pyisa-generated code uses:
   - `RS1`, `RS2`, `RD` — standard integer registers
   - `RC1`, `RC2` — compressed integer registers
   - `FS1`, `FS2`, `FS3`, `FD`, `FC1`, `FC2` — float registers
   - `VD`, `VS1`, `VS2`, `VS3` — vector registers
   - `StackPointerReg`, `ReturnAddrReg` — special integer registers
   - `RP1+8`, `RP2+8` — compressed integer pointer registers
   - `FP2+8` — compressed float pointer registers

2. **Vector instructions**: The vast majority of vector instructions (293 out of 328 VecALU) use `read_vec_element`/`write_vec_element` to access individual vector elements in a loop controlled by `get_vl()` and `get_vtype()`. They do not use `srcRegSpecs`/`destRegSpecs` — instead, the vector register indices are decoded from the machine instruction within the execute() method.

3. **Stub instructions**: 141 vector segment/indexed/strided load/store instructions have `pass`-only execute() bodies. These are placeholders that will need full implementations.

4. **Atomic instructions**: AMO instructions use `xc.atomic_rmw()`, while LR/SC use `xc.load_reserved()`/`xc.store_conditional()`. These are categorized under LSU since they involve memory access.

5. **CSR instructions**: CSR access uses `xc.read_csr()`/`xc.write_csr()` rather than `xc.readMiscReg()`/`xc.setMiscReg()`. The `readMiscReg`/`setMiscReg` interface is used by privileged instructions (mret, sret, vsetvl, CBO, hypervisor ops).

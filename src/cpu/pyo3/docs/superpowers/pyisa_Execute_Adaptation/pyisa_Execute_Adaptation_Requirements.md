# pyisa `execute(xc)` — Hardware-Friendly Adaptation Requirements

> **Related specs:** [pyisa_Decode_Info_Gap_Analysis.md](pyisa_Decode_Info_Gap_Analysis.md), [pyisa_Instruction_Categories.md](pyisa_Instruction_Categories.md)
> **Source:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/`

---

## 1. Problem Statement

The pyisa-generated `execute(xc)` method uses an `ExecContext` (`xc`) abstraction that provides direct register and memory access by **architectural register index**. For example, a typical ALU instruction:

```python
def execute(self, xc=None, trace_data=None):
    Rs1 = xc.get_int_reg(RS1(self.machInst))   # read arch reg → phys reg lookup
    Rs2 = xc.get_int_reg(RS2(self.machInst))
    Rd = rvSext(Rs1 + Rs2)
    xc.set_int_reg(RD(self.machInst), Rd)       # write arch reg → phys reg lookup
    return None
```

In a hardware-friendly O3 pipeline, register reads and writes must be **decoupled** from computation:

```
Hardware pipeline:
  Issue:    Read PhysRegFile[phys_src[0]], PhysRegFile[phys_src[1]]
  Execute:  result = ALU(op1, op2)              ← pure computation, no register access
  Writeback: PhysRegFile[phys_dest[0]] = result; Scoreboard.setReg(phys_dest[0])
```

The `xc` abstraction conflates three operations that must be separated in hardware.

---

## 2. `ExecContext` Methods Inventory

The generated `execute()` methods call these `xc` methods, which fall into distinct hardware categories:

| xc Method | Example Usage | Hardware Replacement |
|-----------|--------------|---------------------|
| `get_int_reg(idx)` | `Rs1 = xc.get_int_reg(RS1(machInst))` | Pre-read from PhysRegFile using `renamedSrcIdx[i]` at issue time |
| `set_int_reg(idx, val)` | `xc.set_int_reg(RD(machInst), Rd)` | Write to PhysRegFile using `renamedDestIdx[i]` at writeback time |
| `get_float_reg(idx)` | `Fp1 = xc.get_float_reg(FS1(machInst))` | Same as int — PhysRegFile read at issue |
| `set_float_reg(idx, val)` | `xc.set_float_reg(FD(machInst), Fp2)` | Same as int — PhysRegFile write at writeback |
| `get_vec_reg(idx)` | Vector register read | PhysRegFile read at issue |
| `set_vec_reg(idx, val)` | Vector register write | PhysRegFile write at writeback |
| `read_vec_element(vd, i, sew)` | `vs2_bit = xc.read_vec_element(vs2, i, 1)` | PhysRegFile read at issue (element access) |
| `write_vec_element(vd, i, sew, val)` | `xc.write_vec_element(vd, i, sew, cnt)` | PhysRegFile write at writeback (element access) |
| `get_pc()` | `PC = xc.get_pc()` | PC from instruction packet (set at Fetch) |
| `get_npc()` | `NPC = xc.get_npc()` | NPC from instruction packet |
| `set_npc(npc)` | `xc.set_npc(NPC)` | Write to NPC register; sent to Commit for PC redirect |
| `mem_read(addr, size)` | `Mem = xc.mem_read(EA, 8)` | **LSQ handles this** — not part of execute |
| `mem_write(addr, size, val)` | `xc.mem_write(EA, 2, Mem)` | **LSQ handles this** — not part of execute |
| `readMiscReg(csr)` | `pm = xc.readMiscReg(MISCREG_PRV)` | CSR read from ThreadContext / CSR file |
| `setMiscReg(csr, val)` | `xc.setMiscReg(MISCREG_STATUS, status)` | CSR write — handled by Commit or CSR unit |
| `do_fence(succ, pred, fm)` | `xc.do_fence(0xF, 0xF, 0)` | Fence — handled by Commit |
| `do_fence_i()` | `xc.do_fence_i()` | Instruction fence — handled by Commit |
| `get_vl()` | `vl = xc.get_vl()` | Read from vconfig CSR |
| `get_vtype()` | `vtype = xc.get_vtype()` | Read from vconfig CSR |
| `get_vlenb()` | `vlenb = xc.get_vlenb()` | Read from vconfig CSR |

---

## 3. Proposed Approach: Three-Phase Execution

Instead of a monolithic `execute(xc)`, the hardware pipeline splits execution into three phases, grouped by instruction category (see [pyisa_Instruction_Categories.md](pyisa_Instruction_Categories.md)).

### 3.1 Phase A — Operand Read (at Issue time)

```
For each source operand i in 0..numSrcRegs-1:
    src_val[i] = PhysRegFile.read(renamedSrcIdx[i], classValue)
```

Also read CSR/special values needed by the instruction (PC, NPC, vl, vtype, etc.) from the instruction packet or CSR file.

This replaces all `xc.get_int_reg()`, `xc.get_float_reg()`, `xc.get_vec_reg()`, `xc.read_vec_element()`, `xc.get_pc()`, `xc.get_npc()`, `xc.get_vl()`, `xc.get_vtype()`, `xc.get_vlenb()`, and `xc.readMiscReg()` calls.

### 3.2 Phase B — Pure Computation (Execute stage)

The computation logic from `execute()` runs on the pre-read operand values. No register or memory access. Inputs are the pre-read `src_val[]` array plus special values (PC, NPC, imm, CSR values). Outputs are `result[]` array plus optional `new_npc`.

For memory instructions: the `execute()` method only handles address computation and data formatting — the actual `mem_read`/`mem_write` is the LSQ's responsibility.

### 3.3 Phase C — Result Writeback (Writeback stage)

```
For each destination operand i in 0..numDestRegs-1:
    PhysRegFile.write(renamedDestIdx[i], classValue, result[i])
    Scoreboard.setReg(renamedDestIdx[i])
```

For `set_npc()`: the new NPC value is sent to Commit as part of the writeback packet. Commit handles PC redirection and mispredict detection.

For `setMiscReg()`: CSR writes are sent to Commit for architectural state update.

For `do_fence()` / `do_fence_i()`: fence operations are signaled to Commit.

---

## 4. Instruction Categories and Their Phase Signatures

Instructions are grouped into categories by their **operand signature** — the combination of source/destination operand types. Each category has a fixed Phase A/B/C function signature, enabling shared hardware.

> Full category listing: [pyisa_Instruction_Categories.md](pyisa_Instruction_Categories.md). 919 instructions across 44 categories.

### 4.1 IntALU-RR (75 instructions)
**Signature:** 2 int src → 1 int dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_int_rr()` | `renamedSrcIdx[0..1]` | `src_val[0..1]` |
| B | `compute_int_rr()` | `src_val[0..1]` | `result[0]` |
| C | `write_int_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: ADD, SUB, SLL, SLT, XOR, SRL, OR, AND, MUL, DIV, REM, ADDW, SUBW, MULW, DIVW, C.sub, C.xor, C.or, C.and, C.addw, C.mul, C.add, etc.

### 4.2 IntALU-RI (66 instructions)
**Signature:** 1 int src + imm → 1 int dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_int_ri()` | `renamedSrcIdx[0]` | `src_val[0]` |
| B | `compute_int_ri()` | `src_val[0]`, `imm` | `result[0]` |
| C | `write_int_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: ADDI, SLTI, XORI, ORI, ANDI, SLLI, SRLI, ADDIW, C.addi, C.srli, C.andi, C.zext_b, C.sext_b, C.not, etc.

### 4.3 IntALU-LUI/AUIPC (4 instructions)
**Signature:** PC or imm → 1 int dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_lui_auipc()` | `inst_packet.pc` (AUIPC only) | `pc_val` |
| B | `compute_lui_auipc()` | `pc_val`, `imm` | `result[0]` |
| C | `write_int_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Lui, Auipc, C.lui, C.li

### 4.4 IntALU-CmMVSA (2 instructions)
**Signature:** 2 implicit int regs → 2 implicit int regs. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_cm_mvsa()` | `renamedSrcIdx[0..1]` (a0, a1) | `src_val[0..1]` |
| B | `compute_cm_mvsa()` | `src_val[0..1]`, `machInst` | `result[0..1]` |
| C | `write_int_2d()` | `renamedDestIdx[0..1]`, `result[0..1]` | — |

Instructions: Cm.mvsa01, Cm.mva01s

### 4.5 LSU-IntLoad (24 instructions)
**Signature:** 1 int src (base) → 1 int dest. LSQ handles `mem_read`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_int_load()` | `renamedSrcIdx[0]` | `base_addr` |
| B | `compute_ea()` | `base_addr`, `offset` | `eff_addr` |
| — | LSQ | `eff_addr`, `size` | `mem_data` |
| C | `write_int_1d()` | `renamedDestIdx[0]`, `mem_data` | — |

Instructions: Lb, Lh, Lw, Ld, Lbu, Lhu, Lwu, C.lw, C.ld, C.lbu, C.lhu, C.lh, C.lwsp, C.ldsp, Cm_pop

### 4.6 LSU-IntStore (14 instructions)
**Signature:** 2 int src (base, data) → none. LSQ handles `mem_write`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_int_store()` | `renamedSrcIdx[0..1]` | `base_addr`, `store_data` |
| B | `compute_ea()` | `base_addr`, `offset` | `eff_addr` |
| — | LSQ | `eff_addr`, `store_data`, `size` | — |
| C | — | — | — |

Instructions: Sb, Sh, Sw, Sd, C.sb, C.sh, C.sw, C.sd, C.swsp, C.sdsp, Cm_push

### 4.7 LSU-FloatLoad (7 instructions)
**Signature:** 1 int src (base) → 1 float dest. LSQ handles `mem_read`.

Same as IntLoad but Phase C writes to float PhysRegFile.

Instructions: Flh, Flw, Fld, C.fld, C.flw, C.fldsp, C.flwsp

### 4.8 LSU-FloatStore (7 instructions)
**Signature:** 1 float src (data) + 1 int src (base) → none. LSQ handles `mem_write`.

Same as IntStore but Phase A reads one float reg.

Instructions: Fsh, Fsw, Fsd, C.fsd, C.fsw, C.fsdsp, C.fswsp

### 4.9 LSU-Atomic (11 instructions)
**Signature:** 2 int src → 1 int dest. LSQ handles atomic RMW.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_int_rr()` | `renamedSrcIdx[0..1]` | `src_val[0..1]` |
| B | `compute_ea()` | `src_val[0]`, `offset` | `eff_addr` |
| — | LSQ | `eff_addr`, `src_val[1]`, `rmw_op` | `result` |
| C | `write_int_1d()` | `renamedDestIdx[0]`, `result` | — |

Instructions: Amoadd.w, Amoswap.w, Amoor.w, Amoand.w, Amoxor.w, Amomax.w, Amomaxu.w, Amomin.w, Amominu.w, Amoadd.d, Amoswap.d

### 4.10 LSU-LR/SC (4 instructions)
**Signature:** 1–2 int src → 1 int dest. LSQ handles load_reserved / store_conditional.

Instructions: Lr.w, Lr.d, Sc.w, Sc.d

### 4.11 LSU-CBO (4 instructions)
**Signature:** 1 int src → none. LSQ handles cache block ops + `readMiscReg`.

Instructions: Cbo.inval, Cbo.clean, Cbo.flush, Cbo.zero

### 4.12 LSU-Prefetch (3 instructions)
**Signature:** 1 int src → none. LSQ handles prefetch.

Instructions: Prefetch.i, Prefetch.r, Prefetch.w

### 4.13 LSU-CmPushPopRet (4 instructions)
**Signature:** 1 int src (SP) → 1 int dest. LSQ handles `mem_read`/`mem_write` + `set_npc`.

Instructions: Cm.push, Cm.pop, Cm.popretz, Cm.popret

### 4.14 FPU-RR (27 instructions)
**Signature:** 2 float src → 1 float dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_float_rr()` | `renamedSrcIdx[0..1]` | `src_val[0..1]` |
| B | `compute_float_rr()` | `src_val[0..1]` | `result[0]` |
| C | `write_float_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Fadd.s/d/h, Fsub.s/d/h, Fmul.s/d/h, Fdiv.s/d/h, Fmin.s/d/h, Fmax.s/d/h, Fsgnj.s/d/h, Fsgnjn.s/d/h, Fsgnjx.s/d/h

### 4.15 FPU-RI (15 instructions)
**Signature:** 1 float src → 1 float dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_float_ri()` | `renamedSrcIdx[0]` | `src_val[0]` |
| B | `compute_float_ri()` | `src_val[0]` | `result[0]` |
| C | `write_float_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Fcvt.s.d, Fcvt.d.s, Fcvt.h.s, Fround.s, Froundnx.s, Fsqrt.s/d/h

### 4.16 FPU-FMA (12 instructions)
**Signature:** 3 float src → 1 float dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_float_fma()` | `renamedSrcIdx[0..2]` | `src_val[0..2]` |
| B | `compute_float_fma()` | `src_val[0..2]` | `result[0]` |
| C | `write_float_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Fmadd.s/d/h, Fmsub.s/d/h, Fnmsub.s/d/h, Fnmadd.s/d/h

### 4.17 FPU-Compare (15 instructions)
**Signature:** 2 float src → 1 int dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_float_rr()` | `renamedSrcIdx[0..1]` | `src_val[0..1]` |
| B | `compute_float_cmp()` | `src_val[0..1]` | `result[0]` (int) |
| C | `write_int_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Fle.s/d/h, Flt.s/d/h, Feq.s/d/h, Fleq.s/d/h, Fltq.s/d/h

### 4.18 FPU-FloatToInt (19 instructions)
**Signature:** 1 float src → 1 int dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_float_ri()` | `renamedSrcIdx[0]` | `src_val[0]` |
| B | `compute_float_to_int()` | `src_val[0]` | `result[0]` (int) |
| C | `write_int_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Fcvt.w.s, Fcvt.wu.s, Fcvt.l.s, Fcvt.lu.s, Fcvt.w.d, Fcvt.wu.d, Fcvt.l.d, Fcvt.lu.d, Fmv.x.w, Fclass.s/d/h

### 4.19 FPU-IntToFloat (15 instructions)
**Signature:** 1 int src → 1 float dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_int_ri()` | `renamedSrcIdx[0]` | `src_val[0]` |
| B | `compute_int_to_float()` | `src_val[0]` | `result[0]` (float) |
| C | `write_float_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Fcvt.s.w, Fcvt.s.wu, Fcvt.s.l, Fcvt.s.lu, Fcvt.d.w, Fcvt.d.wu, Fcvt.d.l, Fcvt.d.lu, Fmv.w.x

### 4.20 FPU-Fmvp.d.x (1 instruction)
**Signature:** 2 int src → 1 float dest. No special ops.

Instructions: Fmvp.d.x

### 4.21 FPU-Fcvt.l.d (1 instruction)
**Signature:** 1 float src + 1 int src → 1 int dest. No special ops.

Instructions: Fcvt.l.d

### 4.22 FPU-Fli (3 instructions)
**Signature:** none → 1 float dest. No special ops.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | — | — | — |
| B | `compute_fli()` | `imm` | `result[0]` |
| C | `write_float_1d()` | `renamedDestIdx[0]`, `result[0]` | — |

Instructions: Fli.s, Fli.d, Fli.h

### 4.23 Branch (8 instructions)
**Signature:** 2 int src + PC + NPC → none. `set_npc`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_branch()` | `renamedSrcIdx[0..1]`, `inst_packet.pc`, `inst_packet.npc` | `src_val[0..1]`, `pc_val`, `npc_val` |
| B | `compute_branch()` | `src_val[0..1]`, `pc_val`, `npc_val`, `imm` | `new_npc` |
| C | `write_npc()` | `new_npc` | → Commit (PC redirect + mispredict check) |

Instructions: Beq, Bne, Blt, Bge, Bltu, Bgeu, C.beqz, C.bnez

### 4.24 Jump-JAL (2 instructions)
**Signature:** PC + NPC → 1 int dest. `set_npc`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_jal()` | `inst_packet.pc`, `inst_packet.npc` | `pc_val`, `npc_val` |
| B | `compute_jal()` | `pc_val`, `npc_val`, `imm` | `result[0]` (link), `new_npc` |
| C | `write_jal()` | `renamedDestIdx[0]`, `result[0]`, `new_npc` | → PhysRegFile + Commit |

Instructions: Jal, C.jal

### 4.25 Jump-JALR (2 instructions)
**Signature:** 1 int src + NPC → 1 int dest. `set_npc`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_jalr()` | `renamedSrcIdx[0]`, `inst_packet.npc` | `src_val[0]`, `npc_val` |
| B | `compute_jalr()` | `src_val[0]`, `npc_val`, `imm` | `result[0]` (link), `new_npc` |
| C | `write_jal()` | `renamedDestIdx[0]`, `result[0]`, `new_npc` | → PhysRegFile + Commit |

Instructions: Jalr, C.jalr

### 4.26 Jump-C.J (1 instruction)
**Signature:** PC → none. `set_npc`.

Instructions: C.j

### 4.27 Jump-C.JR (1 instruction)
**Signature:** 1 int src → none. `set_npc`.

Instructions: C.jr

### 4.28 Jump-Cm.jalt (1 instruction)
**Signature:** NPC → 1 int dest. `set_npc` + `readMiscReg`.

Instructions: Cm.jalt

### 4.29 CSR (6 instructions)
**Signature:** 0–1 int src → 1 int dest. `read_csr` + `write_csr`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_csr()` | `renamedSrcIdx[0]` (if present), CSR file | `src_val`, `csr_val` |
| B | `compute_csr()` | `src_val`, `csr_val`, `csr_op` | `result[0]`, `new_csr_val` |
| C | `write_csr()` | `renamedDestIdx[0]`, `result[0]`, `new_csr_val` | → PhysRegFile + CSR file |

Instructions: Csrrw, Csrrs, Csrrc, Csrrwi, Csrrsi, Csrrci

### 4.30 System-Privileged (6 instructions)
**Signature:** varies → none. `set_npc`, `do_ecall`, `do_mret`, `readMiscReg`, `setMiscReg`.

Handled entirely by Commit — these instructions trap or change privilege level.

Instructions: Ecall, Ebreak, Mret, Sret, Cm_jt, Mnret

### 4.31 System-Fence (3 instructions)
**Signature:** none → none. `do_fence`.

Handled by Commit — fence operations flush the pipeline.

Instructions: Fence, Sfence_vma, Hfence_vvma

### 4.32 System-Fence.i (1 instruction)
**Signature:** none → none. `do_fence_i`.

Handled by Commit — instruction fence flushes I-cache and pipeline.

Instructions: Fence_i

### 4.33 System-vsetvl (3 instructions)
**Signature:** 1–2 int src → 1 int dest. `readMiscReg` + `setMiscReg`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_vsetvl()` | `renamedSrcIdx[0..1]`, CSR file | `src_val[0..1]`, `vtype_val` |
| B | `compute_vsetvl()` | `src_val[0..1]`, `vtype_val` | `result[0]`, `new_vtype` |
| C | `write_vsetvl()` | `renamedDestIdx[0]`, `result[0]`, `new_vtype` | → PhysRegFile + CSR file |

Instructions: Vsetvli, Vsetvl, Vsetivli

### 4.34 System-MiscStubs (8 instructions)
**Signature:** varies → none. `do_wfi`, `readMiscReg`.

Stubs — need full implementation.

Instructions: Wfi, Sinval.vvma, Sfence.w.inval, Sfence.inval.ir, Hinval.vvma, Hinval.gvma, Hfence.gvma, M5Op

### 4.35 VecALU-VV/VF (293 instructions)
**Signature:** vec elements → vec elements. `read_vec_element`, `write_vec_element`, `get_vl`, `get_vtype`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_vec_vv()` | `renamedSrcIdx[0..2]`, CSR (`vl`, `vtype`) | `vec_src[0..2]`, `vl`, `vtype` |
| B | `compute_vec_vv()` | `vec_src[0..2]`, `vl`, `vtype`, `vm` | `vec_result` |
| C | `write_vec_vv()` | `renamedDestIdx[0]`, `vec_result`, `vl` | → PhysRegFile |

Instructions: Vadd.vv, Vsub.vv, Vmul.vv, Vfadd.vv, Vfmul.vv, Vand.vv, Vor.vv, Vxor.vv, Vrgather.vv, Vslideup, Vslidedown, etc.

### 4.36 VecALU-VX/VI (10 instructions)
**Signature:** 1 int reg + vec elements → vec elements. `read_vec_element`, `write_vec_element`, `get_vl`, `get_vtype`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_vec_vx()` | `renamedSrcIdx[0]` (int), `renamedSrcIdx[1]` (vec), CSR | `scalar_val`, `vec_src`, `vl`, `vtype` |
| B | `compute_vec_vx()` | `scalar_val`, `vec_src`, `vl`, `vtype`, `vm` | `vec_result` |
| C | `write_vec_vv()` | `renamedDestIdx[0]`, `vec_result`, `vl` | → PhysRegFile |

Instructions: Vadd.vx, Vsub.vx, Vand.vx, Vor.vx, Vxor.vx, Vminu.vx, Vmaxu.vx, etc.

### 4.37 VecALU-Mask (13 instructions)
**Signature:** vec elements → vec elements or int reg. `read_vec_element`, `get_vl`.

Instructions: Vcpop.m, Vfirst.m, Vmsbf.m, Vmsof.m, Vmsif.m, Vmandn.mm, Vmand.mm, Vmor.mm, Vmxor.mm, Vmorn.mm, etc.

### 4.38 VecALU-WholeRegMove (4 instructions)
**Signature:** vec elements → vec elements. `read_vec_element`, `write_vec_element`.

Instructions: Vmv1r.v, Vmv2r.v, Vmv4r.v, Vmv8r.v

### 4.39 VecALU-ScalarMove/Imm (6 instructions)
**Signature:** imm or int reg → vec elements. `get_vl`, `get_vtype`, `write_vec_element`.

Instructions: Vid.v, Vmv.v.i, Vmv.v.x, Vfmv.s.f, Vfmv.v.f, Vmv.s.x

### 4.40 VecALU-ExtractToScalar (2 instructions)
**Signature:** vec elements → int or float reg. `read_vec_element`, `get_vtype`.

Instructions: Vfmv.f.s, Vmv.x.s

### 4.41 VecLSU-UnitStrideLoad (8 instructions)
**Signature:** 1 int reg → vec elements. `get_vl`, `read_memory`, `write_vec_element`.

| Phase | Function | Input | Output |
|-------|----------|-------|--------|
| A | `read_vec_load()` | `renamedSrcIdx[0]`, CSR (`vl`) | `base_addr`, `vl` |
| B | `compute_ea()` | `base_addr` | `eff_addr` |
| — | LSQ | `eff_addr`, `vl`, `sew` | `vec_data` |
| C | `write_vec_load()` | `renamedDestIdx[0]`, `vec_data`, `vl` | → PhysRegFile |

Instructions: Vle8.v, Vle8ff.v, Vle16.v, Vle16ff.v, Vle32.v, Vle32ff.v, Vle64.v, Vle64ff.v

### 4.42 VecLSU-UnitStrideStore (4 instructions)
**Signature:** 1 int reg + vec elements → none. `get_vl`, `read_vec_element`, `write_memory`.

Instructions: Vse8.v, Vse16.v, Vse32.v, Vse64.v

### 4.43 VecLSU-Indexed/Strided/Segment (141 instructions)
**Signature:** varies → varies. **Stubs** — need full implementation.

52 indexed/strided/segment loads, 89 segment stores. All have `pass`-only execute bodies.

---

## 5. Changes Required

### 5.1 To the pyisa-Generated Code

1. **Group instructions by category** — use the categories defined above (and detailed in [pyisa_Instruction_Categories.md](pyisa_Instruction_Categories.md)).

2. **For each category, generate three phase functions** instead of one `execute(xc)`:
   - `{category}_read_operands(renamedSrcIdx[], inst_packet, csr_state)` → `src_vals[]`
   - `{category}_compute(src_vals[], imm, pc, npc, ...)` → `result[], new_npc`
   - `{category}_write_results(renamedDestIdx[], result[], new_npc)` → (side effects)

3. **Reuse existing `xc` methods within phase functions** — the original `xc.get_int_reg()` etc. can be used in the operand read phase (Phase A), and `xc.set_int_reg()` etc. in the writeback phase (Phase C). The key change is that these are called at the right pipeline stage, not interleaved with computation.

4. **Remove memory access from execute** — `mem_read`/`mem_write` calls are replaced by LSQ operations. The execute phase only computes the effective address.

5. **Separate NPC writes** — `set_npc()` becomes part of the writeback packet sent to Commit.

6. **Separate CSR writes** — `setMiscReg()` becomes part of the writeback packet sent to Commit.

### 5.2 To the O3 Pipeline

7. **Fetch:** Store the `staticInst` (or a category ID + opcode) in the `DynInst` so the phase functions are available at the Execute stage.

8. **Issue:** Before sending to Execute, call the category's `read_operands()` function to read source operands from PhysRegFile and CSR file.

9. **Execute:** Call the category's `compute()` function on the pre-read operands. Pure computation — no register or memory access.

10. **Writeback:** Call the category's `write_results()` function to write results to PhysRegFile, update Scoreboard, and send NPC/CSR updates to Commit.

### 5.3 Per-Category Phase Function Summary

| # | Category | Phase A Function | Phase B Function | Phase C Function | Count |
|---|----------|-----------------|-----------------|-----------------|-------|
| 1 | IntALU-RR | `read_int_rr` | `compute_int_rr` | `write_int_1d` | 75 |
| 2 | IntALU-RI | `read_int_ri` | `compute_int_ri` | `write_int_1d` | 66 |
| 3 | IntALU-LUI/AUIPC | `read_lui_auipc` | `compute_lui_auipc` | `write_int_1d` | 4 |
| 4 | IntALU-CmMVSA | `read_cm_mvsa` | `compute_cm_mvsa` | `write_int_2d` | 2 |
| 5 | LSU-IntLoad | `read_int_load` | `compute_ea` | `write_int_1d` | 24 |
| 6 | LSU-IntStore | `read_int_store` | `compute_ea` | — | 14 |
| 7 | LSU-FloatLoad | `read_int_load` | `compute_ea` | `write_float_1d` | 7 |
| 8 | LSU-FloatStore | `read_float_store` | `compute_ea` | — | 7 |
| 9 | LSU-Atomic | `read_int_rr` | `compute_ea` | `write_int_1d` | 11 |
| 10 | LSU-LR/SC | `read_int_ri/rr` | `compute_ea` | `write_int_1d` | 4 |
| 11 | LSU-CBO | `read_int_ri` | `compute_ea` | — | 4 |
| 12 | LSU-Prefetch | `read_int_ri` | `compute_ea` | — | 3 |
| 13 | LSU-CmPushPopRet | `read_int_ri` | `compute_ea` | `write_int_1d` | 4 |
| 14 | FPU-RR | `read_float_rr` | `compute_float_rr` | `write_float_1d` | 27 |
| 15 | FPU-RI | `read_float_ri` | `compute_float_ri` | `write_float_1d` | 15 |
| 16 | FPU-FMA | `read_float_fma` | `compute_float_fma` | `write_float_1d` | 12 |
| 17 | FPU-Compare | `read_float_rr` | `compute_float_cmp` | `write_int_1d` | 15 |
| 18 | FPU-FloatToInt | `read_float_ri` | `compute_float_to_int` | `write_int_1d` | 19 |
| 19 | FPU-IntToFloat | `read_int_ri` | `compute_int_to_float` | `write_float_1d` | 15 |
| 20 | FPU-Fmvp.d.x | `read_int_rr` | `compute_fmvp` | `write_float_1d` | 1 |
| 21 | FPU-Fcvt.l.d | `read_fcvt_ld` | `compute_fcvt_ld` | `write_int_1d` | 1 |
| 22 | FPU-Fli | — | `compute_fli` | `write_float_1d` | 3 |
| 23 | Branch | `read_branch` | `compute_branch` | `write_npc` | 8 |
| 24 | Jump-JAL | `read_jal` | `compute_jal` | `write_jal` | 2 |
| 25 | Jump-JALR | `read_jalr` | `compute_jalr` | `write_jal` | 2 |
| 26 | Jump-C.J | `read_cj` | `compute_cj` | `write_npc` | 1 |
| 27 | Jump-C.JR | `read_cjr` | `compute_cjr` | `write_npc` | 1 |
| 28 | Jump-Cm.jalt | `read_cm_jalt` | `compute_cm_jalt` | `write_jal` | 1 |
| 29 | CSR | `read_csr` | `compute_csr` | `write_csr` | 6 |
| 30 | System-Privileged | — | — | → Commit | 6 |
| 31 | System-Fence | — | — | → Commit | 3 |
| 32 | System-Fence.i | — | — | → Commit | 1 |
| 33 | System-vsetvl | `read_vsetvl` | `compute_vsetvl` | `write_vsetvl` | 3 |
| 34 | System-MiscStubs | — | — | → Commit | 8 |
| 35 | VecALU-VV/VF | `read_vec_vv` | `compute_vec_vv` | `write_vec_vv` | 293 |
| 36 | VecALU-VX/VI | `read_vec_vx` | `compute_vec_vx` | `write_vec_vv` | 10 |
| 37 | VecALU-Mask | `read_vec_mask` | `compute_vec_mask` | `write_vec_mask` | 13 |
| 38 | VecALU-WholeRegMove | `read_vec_vv` | `compute_vec_mv` | `write_vec_vv` | 4 |
| 39 | VecALU-ScalarMove/Imm | `read_vec_smov` | `compute_vec_smov` | `write_vec_vv` | 6 |
| 40 | VecALU-ExtractToScalar | `read_vec_extract` | `compute_vec_extract` | `write_int_1d` / `write_float_1d` | 2 |
| 41 | VecLSU-UnitStrideLoad | `read_vec_load` | `compute_ea` | `write_vec_load` | 8 |
| 42 | VecLSU-UnitStrideStore | `read_vec_store` | `compute_ea` | — | 4 |
| 43 | VecLSU-Indexed/Strided/Segment | (stubs) | (stubs) | (stubs) | 141 |

---

## 6. Shared Phase Functions

Many categories share the same operand read and result write functions. The total number of **unique** phase functions is much smaller than the number of categories:

| Phase | Unique Functions | Shared By |
|-------|-----------------|-----------|
| **Phase A (Read)** | `read_int_rr`, `read_int_ri`, `read_float_rr`, `read_float_ri`, `read_float_fma`, `read_int_load`, `read_int_store`, `read_float_store`, `read_branch`, `read_jal`, `read_jalr`, `read_cj`, `read_cjr`, `read_csr`, `read_vsetvl`, `read_vec_vv`, `read_vec_vx`, `read_vec_mask`, `read_vec_smov`, `read_vec_extract`, `read_vec_load`, `read_vec_store`, `read_lui_auipc`, `read_cm_mvsa`, `read_cm_jalt`, `read_fcvt_ld` | 26 functions for 44 categories |
| **Phase B (Compute)** | Per-instruction unique computation logic | 919 compute bodies |
| **Phase C (Write)** | `write_int_1d`, `write_int_2d`, `write_float_1d`, `write_npc`, `write_jal`, `write_csr`, `write_vsetvl`, `write_vec_vv`, `write_vec_mask`, `write_vec_load` | 10 functions for 44 categories |

The compute phase (Phase B) is where per-instruction uniqueness lives — each instruction has its own ALU operation. But the operand read and result write phases are highly shared across categories.

---

## 7. Verification

### 7.1 Correctness

- For each instruction, verify that the three-phase decomposition produces the same result as the original `execute(xc)`:
  - Phase A reads the same register values that `xc.get_*_reg()` would return
  - Phase B produces the same computation result
  - Phase C writes the same values that `xc.set_*_reg()` would write

### 7.2 Pipeline Integration

- Verify that the O3 pipeline correctly calls Phase A at issue time, Phase B at execute time, and Phase C at writeback time
- Verify that NPC redirects from Phase C correctly trigger squash in Commit
- Verify that CSR writes from Phase C correctly update architectural state at commit time

### 7.3 Stub Instructions

- 141 vector indexed/strided/segment load/store instructions have `pass`-only execute bodies — these need full implementations before they can be decomposed into three phases
- 8 misc system stubs (Wfi, Sinval, Hinval, M5Op) also need full implementations

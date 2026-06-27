# pyisa Pure `compute()` for Monolithic-Fallback Categories — Implementation Requirements

> **Related ADR:** [ADR 0012 — Pure compute, trap at Commit](../o3_execute/adr/0012-pure-compute-trap-at-commit.md)
> **Related specs:** [pyisa_Execute_Adaptation_Requirements.md](pyisa_Execute_Adaptation_Requirements.md), [pyisa_Instruction_Categories.md](pyisa_Instruction_Categories.md)
> **Source:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/`
> **Status:** Requirements — to be implemented

---

## 1. Background

ADR 0012 mandates that **all FU operations use pure `compute(operands)`** — no `ExecContext` (`xc`), no `DynInst` on the `fu_operand` interface. The O3 execute path (FUPool) must never call `execute(xc, trace_data)`.

pyisa already provides dual methods:
- `compute(operands)` — pure function, takes source operand dataclasses, returns a Result dataclass.
- `execute(xc, trace_data)` — monolithic, takes `ExecContext`, performs side effects directly.

The phased execution framework (`phase_executor.py` line 512-520) excludes 10 categories from phased execution, falling back to `execute(xc)` (line 536-541, 566). This document specifies how to implement `compute()` for each of those 10 categories so the fallback can be eliminated.

**Goal:** Remove `_PHASED_COMPATIBLE_CATEGORIES` exclusion list entirely — all categories use `compute()`.

---

## 2. The 10 Monolithic-Fallback Categories

From `phase_executor.py` line 512-520 (`_PHASED_COMPATIBLE_CATEGORIES` excludes these):

| # | Category | pyisa Source | Current `execute(xc)` Usage | Pure-able? |
|---|----------|-------------|----------------------------|------------|
| 1 | CSR | `decoder.isa:9054-9103` | `xc.readMiscReg()`, `xc.setMiscReg()` | YES — CSR read is pure; CSR write in Result |
| 2 | SYSTEM_PRIV | `decoder.isa:8935-9018` | `xc.do_ecall()`, `xc.do_mret()`, `xc.do_sret()`, `xc.do_wfi()` | NO — trap at Commit |
| 3 | SYSTEM_FENCE | `decoder.isa:1106-1116` | `xc.do_fence()`, `xc.do_fence_i()` | YES — no-op in functional model |
| 4 | LSU_ATOMIC | `mem.isa:392-429` (AmoPhasedDeclare) | `xc.mem_read()`, `xc.mem_write()` | YES — LSQ handles Phase B2 |
| 5 | LSU_LR_SC | `decoder.isa:1815-1894` | `xc.load_reserved()`, `xc.store_conditional()` | YES — LSQ handles reservation |
| 6 | ZCMP_STACK | `runtime.py:1114` (atomic_rmw) | `xc.mem_read()`, `xc.mem_write()`, multi-reg WB | YES — LSQ + WriteBack |
| 7 | ZCMP_MV | `phase_dataclasses.py:258` (IntAluCmMVSA) | `xc.get_int_reg()`, `xc.set_int_reg()` | YES — pure register move |
| 8 | PSEUDO_OP | `standard.isa` | Various — often no-op | YES — pure arithmetic or no-op |
| 9 | SYSTEM_VSETVL | `decoder.isa:8827-8872` | `xc.setMiscReg()` for vl/vtype | YES — pure computation |
| 10 | VEC_* | Various vector ISA files | `xc.get_vec_reg()`, `xc.set_vec_reg()`, `xc.read_vec_element()` | YES — pure vector arithmetic |

**9 of 10 are pure-able.** Only SYSTEM_PRIV (category 2) requires `ExecContext` — handled via trap-at-Commit.

---

## 3. Result Dataclass Extensions

The existing `Result` dataclass (`phase_dataclasses.py`) must be extended to carry side-effect information that was previously performed directly via `xc`:

### 3.1 New Result Fields

```python
@dataclass
class Result:
    # Existing fields
    dest_vals: List[Bits]           # destination register values
    fault: Fault                     # fault type (None for success)

    # New fields for ADR 0012
    csr_write_valid: bool            # CSR write requested
    csr_write_addr: Bits             # CSR address (MiscReg index)
    csr_write_val: Bits              # CSR write value

    trap_detect: bool                # SYSTEM_PRIV trap detected (ECALL/MRET/SRET/WFI/exception)
    trap_type: TrapType              # Type of trap (for Commit to execute)
    trap_cause: Bits                 # Trap cause value

    new_npc: Optional[Bits]          # PC redirect (for MRET/SRET — new NPC after trap)
    branch_taken: bool               # Branch direction (for branch instructions)
    branch_mispredict: bool          # Mispredict flag
    actual_target: Optional[Bits]    # Actual branch target
```

### 3.2 Default Values

For categories that don't use a field, the default is:
- `csr_write_valid = False`
- `trap_detect = False`
- `new_npc = None`
- `branch_taken = False`, `branch_mispredict = False`, `actual_target = None`

---

## 4. Category-by-Category Implementation

### 4.1 CSR (Category 1)

**Current `execute(xc)`:** Reads CSR via `xc.readMiscReg(csr)`, computes new value, writes via `xc.setMiscReg(csr, val)`.

**Pure `compute(operands)`:**
- **Input:** `operands` includes the current CSR value (read from CSR file at Phase A by ReadOperand — add CSR read port to ReadOperand's PhysRegFile-equivalent for the CSR file).
- **Computation:** Pure arithmetic on old CSR value + source operands. Example: CSRRW swaps `rs1` and CSR value.
- **Output:** `Result.dest_vals[0] = old_csr_value` (for `rd`), `Result.csr_write_valid = True`, `Result.csr_write_addr = csr_index`, `Result.csr_write_val = new_csr_value`.
- **Commit:** WriteBack writes `csr_write_val` to the CSR file at Phase C (same as register writeback, but to the CSR file instead of PhysRegFile).

**CSR read port requirement:** ReadOperand must add a CSR read port to read the current CSR value at Phase A. The CSR index comes from the instruction's `csr` immediate field (decoded at Fetch, carried in the instruction metadata).

**Implementation:**
```python
def compute(self, operands):
    old_csr_val = operands.csr_val    # pre-read at Phase A
    rs1_val = operands.src_vals[0]
    new_csr_val = rs1_val             # CSRRW: write rs1 to CSR
    return Result(
        dest_vals=[old_csr_val],      # rd = old CSR value
        csr_write_valid=True,
        csr_write_addr=self.csr_index,
        csr_write_val=new_csr_val,
    )
```

### 4.2 SYSTEM_PRIV (Category 2) — Trap at Commit

**Current `execute(xc)`:** Calls `xc.do_ecall()`, `xc.do_mret()`, `xc.do_sret()`, `xc.do_wfi()` — these perform CSR writes (mepc, mcause, mstatus, etc.), PC redirects, and privilege mode changes.

**Pure `compute(operands)`:** Cannot be fully pure — the trap requires architectural state transitions (CSR writes + PC redirect + privilege change). Instead:
- `compute()` **detects** the trap and returns `trap_detect = True` with `trap_type` and `trap_cause`.
- `compute()` **does not** perform the trap — it only signals it.
- **Commit** executes the actual trap via `ExecContext` (the only place `xc` is used in the pipeline).

**Implementation:**
```python
def compute(self, operands):
    # Detect trap type based on instruction
    if self.is_ecall:
        return Result(trap_detect=True, trap_type=TrapType.ECALL,
                      trap_cause=self._ecall_cause(operands.priv_mode))
    elif self.is_mret:
        return Result(trap_detect=True, trap_type=TrapType.MRET,
                      new_npc=operands.mepc)   # return to mepc
    elif self.is_sret:
        return Result(trap_detect=True, trap_type=TrapType.SRET,
                      new_npc=operands.sepc)   # return to sepc
    elif self.is_wfi:
        return Result(trap_detect=True, trap_type=TrapType.WFI)
    # Exceptions (illegal instruction, misaligned, etc.)
    return Result(trap_detect=True, trap_type=TrapType.EXCEPTION,
                  trap_cause=self._exception_cause(operands))
```

**Commit trap execution:** When `trap_detect` is set, Commit calls the existing `runtime.py` functions (`do_ecall`, `do_mret`, `do_sret`, `do_wfi`) via `ExecContext`. This is safe because:
- Traps are precise at Commit (all older instructions have committed).
- The architectural state transitions (CSR writes, PC redirect) happen in-order.
- No speculation — the trap is committed only when the instruction reaches Commit's head.

**Operand requirements:** `compute()` needs `priv_mode`, `mepc`, `sepc` — these are CSR values read at Phase A via the CSR read port (same as category 4.1).

### 4.3 SYSTEM_FENCE (Category 3)

**Current `execute(xc)`:** Calls `xc.do_fence(succ, pred, fm)` or `xc.do_fence_i()`.

**Pure `compute(operands)`:** FENCE and FENCE.I are **no-ops in the functional model** — ordering is enforced by the LSQ and MemDepUnit in hardware. The `compute()` returns an empty Result (no dest_vals, no side effects).

**Implementation:**
```python
def compute(self, operands):
    return Result()  # no-op — ordering enforced by LSQ/MemDepUnit
```

### 4.4 LSU_ATOMIC (Category 4)

**Current `execute(xc)`:** AMO instructions call `xc.mem_read(addr, size)` to read memory, compute the modify step, then `xc.mem_write(addr, size, val)` to write back.

**Pure `compute(operands)`:**
- FUPool's `compute()` handles only the **address computation** and **modify step** — pure arithmetic.
- The LSQ handles the actual memory read/write in Phase B2.
- The `compute()` returns the modified value in `dest_vals[0]` (for the destination register) and the store data in `dest_vals[1]` (for the LSQ to write to memory).

**Implementation:**
```python
def compute(self, operands):
    addr = operands.src_vals[0] + self.imm
    rs2_val = operands.src_vals[1]
    # AMO operation (e.g., AMOADD: return old+rs2 for store, old for dest)
    # The LSQ will read memory, apply this function, and write back.
    # compute() returns the operation type and operands for the LSQ.
    return Result(
        dest_vals=[None],              # dest filled by LSQ after memory read
        amo_op=self.amo_op,            # operation type (ADD, AND, OR, XOR, SWAP, etc.)
        amo_addr=addr,
        amo_data=rs2_val,
    )
```

**Note:** The actual AMO semantics (read-modify-write) are in the LSQ. FUPool's `compute()` only does the address calculation and identifies the operation. The LSQ performs the memory access and fills in the destination value. This requires extending the LSQ's execute interface to accept AMO operation info.

### 4.5 LSU_LR_SC (Category 5)

**Current `execute(xc)`:** LR calls `xc.load_reserved(addr)`; SC calls `xc.store_conditional(addr, val)`.

**Pure `compute(operands)`:**
- LR: FUPool computes the address; LSQ performs the load and sets the reservation.
- SC: FUPool computes the address and store data; LSQ checks the reservation and performs the store. SC's destination register (success/failure) is filled by the LSQ.

**Implementation:**
```python
# LR
def compute(self, operands):
    addr = operands.src_vals[0] + self.imm
    return Result(
        dest_vals=[None],              # dest filled by LSQ after load
        lr_addr=addr,                  # LSQ sets reservation
    )

# SC
def compute(self, operands):
    addr = operands.src_vals[0] + self.imm
    rs2_val = operands.src_vals[1]
    return Result(
        dest_vals=[None],              # dest (0=success, 1=failure) filled by LSQ
        sc_addr=addr,
        sc_data=rs2_val,               # LSQ checks reservation, writes if reserved
    )
```

### 4.6 ZCMP_STACK (Category 6)

**Current `execute(xc)`:** Stack push/pop (CM.Push/CM.Pop) — reads/writes multiple registers + memory.

**Pure `compute(operands)`:**
- FUPool computes the stack pointer adjustment (pure arithmetic).
- LSQ handles the memory accesses (multi-word push/pop).
- WriteBack handles the multi-register writeback (arrayed result interface per ADR 0009).

**Implementation:**
```python
# CM.Push: sp -= N*4; push regs ra, s0-sN to [sp]
def compute(self, operands):
    sp = operands.src_vals[0]
    new_sp = sp - self.num_regs * 4
    return Result(
        dest_vals=[new_sp],            # sp update
        stack_op=StackOp.PUSH,
        stack_base=new_sp,
        stack_regs=self.reg_list,      # list of registers to push
    )

# CM.Pop: pop regs from [sp]; sp += N*4
def compute(self, operands):
    sp = operands.src_vals[0]
    new_sp = sp + self.num_regs * 4
    return Result(
        dest_vals=[new_sp] + [None]*self.num_regs,  # sp + popped regs (filled by LSQ)
        stack_op=StackOp.POP,
        stack_base=sp,
        stack_regs=self.reg_list,
    )
```

### 4.7 ZCMP_MV (Category 7)

**Current `execute(xc)`:** CM.MVSA01 / CM.SA01 — register move to/from s0/s1.

**Pure `compute(operands)`:** Pure register move — no side effects.

**Implementation:**
```python
def compute(self, operands):
    return Result(dest_vals=[operands.src_vals[0]])
```

### 4.8 PSEUDO_OP (Category 8)

**Current `execute(xc)`:** Various — often no-op (NOP) or simple arithmetic.

**Pure `compute(operands)`:** Pure arithmetic or no-op.

**Implementation:**
```python
def compute(self, operands):
    if self.is_nop:
        return Result()
    return Result(dest_vals=[self._compute(operands.src_vals)])
```

### 4.9 SYSTEM_VSETVL (Category 9)

**Current `execute(xc)`:** Writes `vl` and `vtype` CSRs via `xc.setMiscReg()`.

**Pure `compute(operands)`:**
- Compute `vl` and `vtype` from `rs1` (avl), `rs2` (vtype), and `vl` CSR.
- Return CSR writes in Result.

**Implementation:**
```python
def compute(self, operands):
    avl = operands.src_vals[0]         # rs1 (avl)
    vtype_req = operands.src_vals[1]   # rs2 (new vtype)
    vl_old = operands.csr_vl           # current vl CSR

    # Compute new vl and vtype (pure computation)
    new_vl, new_vtype = self._compute_vl_vtype(avl, vtype_req, vl_old)

    return Result(
        dest_vals=[new_vl],            # rd = new vl
        csr_write_valid=True,
        csr_write_addr=MISCREG_VL,
        csr_write_val=new_vl,
        # vtype is a second CSR write — may need multi-CSR write support
        csr_write_valid_2=True,
        csr_write_addr_2=MISCREG_VTYPE,
        csr_write_val_2=new_vtype,
    )
```

**Multi-CSR write note:** VSETVL writes two CSRs (vl + vtype). The Result dataclass may need a second CSR write slot, or WriteBack can handle it as a special case.

### 4.10 VEC_* (Category 10)

**Current `execute(xc)`:** Vector instructions use `xc.get_vec_reg()`, `xc.set_vec_reg()`, `xc.read_vec_element()`, `xc.write_vec_element()`.

**Pure `compute(operands)`:**
- All vector operands are pre-read at Phase A (vector register reads from PhysRegFile).
- `compute()` performs pure vector arithmetic on the pre-read operand values.
- Results are returned in `dest_vals` (vector results written to PhysRegFile at Phase C).

**Implementation:**
```python
def compute(self, operands):
    vs1 = operands.src_vals[0]         # vector register (MaxDataWidth-wide)
    vs2 = operands.src_vals[1]         # vector register
    mask = operands.src_vals[2]        # v0 mask (if used)
    vl = operands.csr_vl               # vector length
    # Pure vector computation
    result = self._vector_compute(vs1, vs2, mask, vl)
    return Result(dest_vals=[result])
```

---

## 5. Phase A CSR Read Port

Several categories (CSR, SYSTEM_PRIV, SYSTEM_VSETVL, VEC_*) need CSR values at Phase A. ReadOperand must add a **CSR read port** alongside the PhysRegFile read port:

- **CSR read request:** `{csr_index, valid}` — driven from `fromIQ[]` (instruction metadata carries the CSR index from decode).
- **CSR read data:** `csr_val` — combinational read from the CSR file (same model as PhysRegFile reads).
- **CSR values needed:**
  - CSR instructions: the target CSR's current value.
  - SYSTEM_PRIV: `mepc`, `sepc`, `mstatus`, `priv_mode` (for trap detection).
  - VSETVL: `vl` (current vector length).
  - VEC_*: `vl`, `vtype` (vector configuration).

The CSR file is a separate block (not PhysRegFile). Its read interface is combinational (same as PhysRegFile). WriteBack writes CSR values at Phase C when `csr_write_valid` is set in the Result.

---

## 6. WriteBack CSR Write Path

WriteBack must add a **CSR write path** alongside the PhysRegFile write path:

- When a completing instruction's Result has `csr_write_valid = True`, WriteBack writes `csr_write_val` to `csr_write_addr` in the CSR file at Phase C.
- The CSR file write is registered (same as PhysRegFile writes) — visible next cycle.
- Multiple CSR writes in the same cycle: arbitrate by age (oldest first). In practice, CSR-writing instructions are rare, so 1 CSR write port is sufficient.

---

## 7. Trap-at-Commit Mechanism

### 7.1 Signal Path

```
FUPool.compute() → Result.trap_detect → WriteBack → IEWControl → Commit
```

1. **FUPool** `compute()` sets `trap_detect = True` with `trap_type` and `trap_cause`.
2. **WriteBack** forwards `trap_detect` on `fu_complete` → `wb_trap_detect` to IEWControl.
3. **IEWControl** forwards `wb_trap_detect` to Commit via `iew_to_commit` backward bus.
4. **Commit** executes the trap via `ExecContext` when the instruction reaches Commit's head:
   - ECALL: calls `do_ecall(xc)` — writes mepc/mcause/mstatus, redirects PC to trap vector.
   - MRET: calls `do_mret(xc)` — restores mepc/mstatus, redirects PC to mepc.
   - SRET: calls `do_sret(xc)` — restores sepc/sstatus, redirects PC to sepc.
   - WFI: calls `do_wfi(xc)` — halts until interrupt.
   - EXCEPTION: writes mepc/mcause/mstatus, redirects PC to trap vector.

### 7.2 Why Commit?

- **Precise traps:** Traps must be precise (all older instructions committed, all younger instructions squashed). Commit is the only in-order stage that guarantees this.
- **Architectural state:** Trap handlers modify CSR state (mepc, mcause, mstatus, priv mode). These are architectural state transitions that must happen in-order.
- **No speculation:** The trap is not executed until the instruction reaches Commit's head — no speculative trap handling.

### 7.3 Flush on Trap

When Commit executes a trap:
1. Commit redirects PC to the trap vector (or mepc/sepc for MRET/SRET).
2. Commit signals squash to IEWControl (via `commit_squash` backward bus).
3. IEWControl broadcasts `ic_squash` to IQ, LSQ, FUPool, ReadOperand, WriteBack.
4. All younger instructions are squashed.
5. Fetch restarts from the trap vector.

---

## 8. Implementation Checklist

### 8.1 pyisa Framework Changes

- [ ] Extend `Result` dataclass with `csr_write_valid/addr/val`, `trap_detect/type/cause`, `new_npc`, `branch_taken/mispredict/actual_target` fields.
- [ ] Implement `compute()` for CSR instructions (category 1).
- [ ] Implement `compute()` for SYSTEM_PRIV with trap detection (category 2).
- [ ] Implement `compute()` for FENCE/FENCE.I as no-op (category 3).
- [ ] Implement `compute()` for AMO — address calc + modify step (category 4).
- [ ] Implement `compute()` for LR/SC — address calc + reservation info (category 5).
- [ ] Implement `compute()` for ZCMP_STACK — SP adjustment + stack op info (category 6).
- [ ] Implement `compute()` for ZCMP_MV — register move (category 7).
- [ ] Implement `compute()` for PSEUDO_OP — arithmetic or no-op (category 8).
- [ ] Implement `compute()` for VSETVL — vl/vtype computation + CSR writes (category 9).
- [ ] Implement `compute()` for VEC_* — vector arithmetic (category 10).
- [ ] Remove `_PHASED_COMPATIBLE_CATEGORIES` exclusion list from `phase_executor.py`.
- [ ] Remove monolithic fallback path (`execute(xc)` call) from `phase_executor.py`.

### 8.2 ReadOperand Changes

- [ ] Add CSR read port to ReadOperand (reads CSR file at Phase A).
- [ ] Add CSR value to `fu_operand` bundle (carried to FUPool alongside source operands).
- [ ] Remove `DynInst` and `monolithic` flag from `fu_operand` interface (per ADR 0012).

### 8.3 FUPool Changes

- [ ] Dispatch all categories to `compute(operands)` — no `execute(xc)` fallback.
- [ ] Pass CSR values (from `fu_operand`) to `compute()` as part of the operands dataclass.
- [ ] Extract `trap_detect`, `branch_*` from Result and emit on `fu_complete` interface.

### 8.4 WriteBack Changes

- [ ] Add CSR write path (writes CSR file at Phase C when `csr_write_valid`).
- [ ] Forward `trap_detect` to IEWControl.
- [ ] Forward `branch_taken/mispredict/actual_target` to IEWControl.

### 8.5 IEWControl Changes

- [ ] Forward `trap_detect` to Commit via `iew_to_commit` backward bus.

### 8.6 Commit Changes

- [ ] Execute trap via `ExecContext` when `trap_detect` is set and instruction reaches Commit head.
- [ ] Call `do_ecall`, `do_mret`, `do_sret`, `do_wfi` from `runtime.py` via `xc`.
- [ ] Redirect PC and signal squash after trap execution.

### 8.7 CSR File Block

- [ ] Define CSR file read interface (combinational, same as PhysRegFile).
- [ ] Define CSR file write interface (registered, same as PhysRegFile).
- [ ] Instantiate CSR file as a separate block (not inside PhysRegFile).

---

## 9. Testing Strategy

1. **Unit tests:** Each `compute()` implementation tested independently with known operand values.
2. **Integration tests:** Run hello world and verify 100% phased execution (0 monolithic fallbacks). Compare against pre-change baseline (99.6% phased, 26 fallbacks).
3. **Trap tests:** ECALL/MRET/SRET/WFI — verify trap detection at FUPool, forwarding through WriteBack/IEWControl, and execution at Commit.
4. **CSR tests:** CSRRW/CSRRS/CSRRC — verify CSR read at Phase A, write at Phase C.
5. **AMO tests:** LR/SC/AMO — verify address calc at FUPool, memory access at LSQ.
6. **Vector tests:** VADD/VMUL — verify vector operand read, computation, and writeback.

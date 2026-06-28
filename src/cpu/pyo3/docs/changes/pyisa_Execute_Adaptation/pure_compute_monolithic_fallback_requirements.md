# pyisa Pure `compute()` for FU CL Integration — Implementation Requirements

> **Related ADRs:** [ADR 0002 — pyisa Scope Boundary](adr/0002-pyisa-scope-boundary.md), [ADR 0012 — Pure compute, trap at Commit](../o3_execute/adr/0012-pure-compute-trap-at-commit.md)
> **Gap analysis:** [fu_cl_integration_gap_analysis.md](fu_cl_integration_gap_analysis.md)
> **Related specs:** [pyisa_Execute_Adaptation_Requirements.md](pyisa_Execute_Adaptation_Requirements.md), [pyisa_Instruction_Categories.md](pyisa_Instruction_Categories.md)
> **Source:** `/home/cp/gem5/src/cpu/pyo3/pymtl3/pyisa/riscv/`
> **Status:** Requirements — to be implemented (revised post-grilling)

---

## 1. Scope Boundary Principle

**pyisa `compute()` produces ONLY info that depends on source operand values.**

| Category | Owner | Examples |
|----------|-------|----------|
| Source-operand-dependent values | pyisa `compute()` | EA, branch_taken, new_csr_val, fault_detect, vector results |
| Encoding-derivable metadata | decode (on Instruction object) | amo_op, csr_num, size, trap_type, is_lr/is_sc, fence_pred/succ, csr_write_valid |
| Side effects | CL block specs (pyisa as reference) | Memory access (LSQ), CSR writes (WriteBack), trap execution (Commit) |

**Test:** "Does this info depend on source operand values?" → Yes: pyisa produces it. "Is it derivable from instruction encoding alone?" → Yes: decode produces it. "Does it perform a side effect?" → CL spec implements it.

See [ADR 0002](adr/0002-pyisa-scope-boundary.md) for full rationale.

---

## 2. Integration Mechanism

### 2.1 Instruction Object Reference on `fu_operand`

The `fu_operand` bundle carries a reference to the pyisa Instruction object (NOT DynInst). The Instruction object is a lightweight decoded-state container with:
- `opClass` — for FU selection and latency tracking
- `compute(operands)` method — the pure compute function
- Decoded metadata: `imm`, `csr_num`, `amo_op`, `size`, `fence_pred/succ`, etc.
- `numSrcRegs`, `numDestRegs`, `srcRegSpecs`, `destRegSpecs`
- `seqNum`, `tid` — for squash check (IQ) and ROB tracking (Commit reads from ROB, not instList)

### 2.2 Dispatch

FUPool calls `inst.compute(operands)` directly. No `opClass → compute_func` registry needed — the method is on the object. `op_class` is read from the Instruction object by FUPool for FU cluster selection and latency tracking.

### 2.3 Result Extraction

Each category registers a per-category `extract_results(result)` function alongside compute. FUPool calls the extractor after `compute()` to populate the arrayed `fu_complete` Bits fields:

```python
def extract_results_int_alu_rr(result: IntAluRRResult) -> ExtractedResult:
    return ExtractedResult(
        dest_vals=[result.result_0],
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )

def extract_results_lsu_int_load(result: LsuEaResult) -> ExtractedResult:
    return ExtractedResult(
        dest_vals=[],  # dest filled by LSQ after memory access
        eff_addr=result.eff_addr,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )

def extract_results_branch(result: BranchResult) -> ExtractedResult:
    return ExtractedResult(
        dest_vals=[],
        branch_taken=result.branch_taken,
        actual_target=result.new_npc,
        fault_detect=result.fault_detect,
        fault_type=result.fault_type,
    )
```

The `ExtractedResult` dataclass has all possible `fu_complete` fields; unused fields default to 0/False.

### 2.4 VecBits Type

Vector operands use a new `VecBits` type backed by `int`:

```python
class VecBits:
    """VLEN-wide bit-bundle with element-wise access."""
    def __init__(self, value: int, vlen: int, sew: int = 0):
        self._value = value
        self._vlen = vlen
        self._sew = sew

    def get_element(self, i: int, sew: int = None) -> int:
        sew = sew or self._sew
        mask = (1 << sew) - 1
        return (self._value >> (i * sew)) & mask

    def set_element(self, i: int, val: int, sew: int = None) -> None:
        sew = sew or self._sew
        mask = (1 << sew) - 1
        self._value = (self._value & ~(mask << (i * sew))) | ((val & mask) << (i * sew))

    @property
    def value(self) -> int:
        return self._value
```

Replaces the current `list` representation. The CL adapter packs/unpacks between `MaxDataWidth` Bits and `VecBits`.

---

## 3. Per-Category Implementation

For each category, the table shows: what `compute()` produces (source-operand-dependent), what's from decode (on Instruction object), and what CL specs implement.

### 3.1 INT_ALU (RR/RI/CM_MV)

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `result_0` (dest reg value), `fault_detect` (overflow) |
| From decode | Instruction object | `imm` (for RI), `op_class` |
| CL spec implements | WriteBack | Write `result_0` to PhysRegFile |

**Status:** [IMPLEMENTED] compute() is pure. `fault_detect` field [GAP — needs adding to IntAluRRResult].

### 3.2 Branch

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `branch_taken` (condition result), `new_npc` (actual target = PC + imm or rs1), `fault_detect` (misaligned target) |
| From decode | Instruction object | `imm`, branch type (from op_class) |
| CL spec implements | FUPool | Compare `branch_taken`/`new_npc` vs prediction → `branch_mispredict`; WriteBack → IEWControl → Commit |

**Status:** `branch_taken` + `new_npc` [GAP — BranchResult currently only has `new_npc`]. `fault_detect` [GAP].

### 3.3 LSU Load

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `eff_addr` (EA = rs1 + imm), `fault_detect` (misaligned EA) |
| From decode | Instruction object | `size` (from funct3), `sign_extend` (from funct3) |
| CL spec implements | LSQ | Memory access using `eff_addr` + `inst.size` + `inst.sign_extend`; WriteBack writes loaded value |

**Status:** `eff_addr` [IMPLEMENTED in LsuEaResult]. `fault_detect` [GAP].

### 3.4 LSU Store

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `eff_addr`, `store_data` (= rs2 passthrough), `fault_detect` (misaligned EA) |
| From decode | Instruction object | `size` (from funct3) |
| CL spec implements | LSQ | Memory write using `eff_addr` + `store_data` + `inst.size` |

**Status:** `eff_addr` + `store_data` [IMPLEMENTED in LsuStoreComputeResult]. `fault_detect` [GAP].

### 3.5 LSU_ATOMIC (AMO)

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `eff_addr`, `fault_detect` (misaligned EA) |
| From decode | Instruction object | `amo_op` (ADD/SWAP/XOR from funct5), `size` (from funct3) |
| CL spec implements | LSQ | Memory RMW using `eff_addr` + `inst.amo_op` + `inst.size` + `rs2` (source operand) |

**Status:** `eff_addr` [IMPLEMENTED]. `fault_detect` [GAP]. `amo_op` on Instruction object [GAP — currently parsed from `inst.mnemonic` string in Phase B2 handler; needs proper decode field].

**Note:** `amo_data` (rs2) is a source operand already on `fu_operand`. LSQ reads it from there, not from Result. No `amo_data` field in Result.

### 3.6 LSU_LR_SC

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `eff_addr`, `fault_detect` (misaligned EA) |
| From decode | Instruction object | `is_lr`/`is_sc` (from op_class — LrOp vs ScOp), `size` (from funct3) |
| CL spec implements | LSQ | LR: set reservation at `eff_addr`; SC: check reservation, write `rs2` if reserved |

**Status:** `eff_addr` [IMPLEMENTED]. `fault_detect` [GAP]. `is_lr`/`is_sc` derivable from op_class [NO GAP — just use `inst.opClass`].

### 3.7 CSR

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `result_0` (rd = old CSR value), `new_csr_val` (computed new value) |
| From decode | Instruction object | `csr_num` (bits 31-20), `csr_write_valid` (opcode + rs1 field check) |
| CL spec implements | WriteBack | Write `new_csr_val` to CSR file at `inst.csr_num` if `inst.csr_write_valid` |

**Status:** `result_0` + `new_csr_val` [IMPLEMENTED in CsrResult]. `csr_num` on Instruction object [GAP — currently in `inst.machInst` bits, needs explicit decode field]. `csr_write_valid` [GAP — currently inferred by Phase C writer heuristic `if new_csr_val != 0`].

**CSR read port:** ReadOperand inspects `inst.csr_num` to read the CSR value at Phase A. The CSR value is passed to `compute()` via `CsrOperands.csr_val`.

### 3.8 SYSTEM_PRIV (ECALL/MRET/SRET/WFI)

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | (nothing — trap is unconditional, from decode) |
| From decode | Instruction object | `trap_type` (ECALL/MRET/SRET/WFI from op_class) |
| CL spec implements | Commit | Execute trap via `ExecContext` using `inst.opClass` (trap_type). ECALL: do_ecall(). MRET: do_mret(). SRET: do_sret(). WFI: do_wfi(). |

**Status:** `trap_detect` in SystemPrivResult [REMOVE — trap is unconditional, detected at decode]. Trap execution at Commit [CL spec, not pyisa].

**Fault detection for illegal SRET:** If SRET from U-mode is illegal (depends on `priv_mode` CSR value), `compute()` returns `fault_detect = True` + `fault_type = IllegalInstruction`. This is the only SYSTEM_PRIV case where compute() produces output.

### 3.9 SYSTEM_FENCE

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | (nothing — no-op) |
| From decode | Instruction object | `fence_pred`, `fence_succ`, `fm` (from immediate fields) |
| CL spec implements | LSQ/MemDepUnit | Enforce ordering using `inst.fence_pred`/`inst.fence_succ` |

**Status:** compute() returns empty Result [IMPLEMENTED]. `fence_*` on Instruction object [GAP — currently `xc.do_fence()` in code block; needs decode field extraction]. Phase C writer calls `inst.execute(xc)` [GAP — replace with no-op].

### 3.10 SYSTEM_VSETVL

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `result_0` (rd = new_vl), `new_vl` (for VL CSR write), `new_vtype` (for VTYPE CSR write) |
| From decode | Instruction object | (csr_write_valid always true for VSETVL) |
| CL spec implements | WriteBack | Write `new_vl` to VL CSR, `new_vtype` to VTYPE CSR |

**Status:** `new_vl` + `new_vtype` [GAP — compute() body still calls `xc.read_misc_reg`/`xc.write_misc_reg`]. Needs refactoring: read old vl/vtype from Operands (CSR read port), compute new values, return in Result.

### 3.11 ZCMP_STACK

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `result_0` (new SP = old SP - N*4) |
| From decode | Instruction object | `reg_list` (which regs to push/pop), `N` (count) |
| CL spec implements | LSQ | Multi-word memory push/pop using `eff_addr` + `inst.reg_list`. WriteBack: multi-reg writeback. |

**Status:** `new_sp` [PARTIALLY IMPLEMENTED]. `reg_list`/`N` on Instruction object [GAP].

### 3.12 ZCMP_MV

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `result_0` (source reg value passthrough) |
| From decode | Instruction object | (none) |
| CL spec implements | WriteBack | Write `result_0` to dest regs |

**Status:** [IMPLEMENTED] — pure register move.

### 3.13 PSEUDO_OP

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | (nothing — no-op) |
| From decode | Instruction object | (none) |
| CL spec implements | (none) | No-op |

**Status:** [IMPLEMENTED] — empty Result.

### 3.14 VEC_*

| Aspect | Owner | Fields |
|--------|-------|--------|
| compute() produces | pyisa | `vec_result` (VecBits) |
| From decode | Instruction object | `vl`, `vtype` (from CSR read, not decode — these are CSR values read at Phase A) |
| CL spec implements | WriteBack | Write `vec_result` to PhysRegFile vector array |

**Status:** `vec_result` [GAP — uses `list`, needs VecBits]. VEC_* not in `_PHASED_COMPATIBLE_CATEGORIES` [GAP]. compute() body may have `xc.*` calls [GAP — needs audit].

---

## 4. Fault Detection

### 4.1 Fault Types Detectable at compute() Time

| Fault | Condition | Detection |
|-------|-----------|-----------|
| Misaligned EA | EA % size != 0 | `eff_addr % inst.size != 0` |
| Divide by zero | Divisor == 0 | `src_val_1 == 0` |
| Integer overflow | Signed overflow | Check carry/sign bits |
| Illegal SRET | SRET from U-mode | `priv_mode == U_MODE` (from CSR read) |

### 4.2 Fault Propagation Path

```
compute() → Result.fault_detect → FUPool → fu_complete_fault_detect → WriteBack → IEWControl → Commit
```

Commit handles the fault: squash younger instructions, write fault CSR state, redirect PC to trap vector.

### 4.3 Result Field

Add to Result dataclasses that can fault (INT_ALU, LSU, CSR, SYSTEM_PRIV):

```python
fault_detect: bool = False
fault_type: int = 0   # FaultType enum value
```

---

## 5. pyisa Framework Changes Checklist

### 5.1 Result Dataclass Extensions

- [ ] Add `fault_detect: bool` + `fault_type: int` to all Result dataclasses that can fault (INT_ALU, LSU, CSR, SYSTEM_PRIV).
- [ ] Add `branch_taken: bool` to `BranchResult` (currently only has `new_npc`).
- [ ] Remove `trap_detect` from `SystemPrivResult` (trap is unconditional, from decode).
- [ ] Add `new_vl` + `new_vtype` to `SystemVsetvlResult` (if not already present).
- [ ] Replace `vec_result: list` with `vec_result: VecBits` in all Vec*Result dataclasses.

### 5.2 Operands Dataclass Extensions

- [ ] Replace `vec_src_*: list` with `vec_src_*: VecBits` in all Vec*Operands dataclasses.
- [ ] Add CSR value fields to Operands for CSR/VSETVL/SYSTEM_PRIV (csr_val, old_vl, old_vtype, priv_mode, mepc, sepc).

### 5.3 compute() Body Refactoring

- [ ] **VSETVL**: Remove `xc.*` calls from compute() body. Read old vl/vtype from Operands. Return new_vl/new_vtype in Result.
- [ ] **FENCE**: compute() returns empty Result (no-op). Remove `xc.do_fence()` from code block.
- [ ] **sfence_vma/hfence_***: Remove `xc.*` calls. FENCE info on Instruction object. LSQ consumes it.
- [ ] **VEC_***: Audit compute() bodies for `xc.*` calls. Remove them. Use VecBits from Operands.

### 5.4 Phase C Writer Fixes

- [ ] **SYSTEM_FENCE**: Replace `inst.execute(xc)` with no-op (fence is no-op in functional model; ordering by LSQ).
- [ ] **SYSTEM_FENCE_I**: Same as above.
- [ ] **SYSTEM_MISC_STUB**: Replace `inst.execute(xc)` with no-op.
- [ ] **SYSTEM_PRIV**: Remove in-place trap execution from Phase C writer (`xc.do_ecall()` etc.). Trap execution is Commit's job.

### 5.5 Whitelist Updates

- [ ] Add VEC_* categories to `_PHASED_COMPATIBLE_CATEGORIES` after compute() is made pure.
- [ ] Add SYSTEM_VSETVL to whitelist after compute() refactoring.
- [ ] Add SYSTEM_MISC_STUB to whitelist (no-op).

### 5.6 Decode Field Extraction

- [ ] Add `csr_num` as explicit decode field on Instruction object (from bits 31-20).
- [ ] Add `amo_op` as explicit decode field (from funct5).
- [ ] Add `fence_pred`, `fence_succ`, `fm` as explicit decode fields.
- [ ] Add `csr_write_valid` as explicit decode field (encoding check: CSRRS/CSRRC with rs1=x0 → False; else True).

### 5.7 Result Extractor Functions

- [ ] Write per-category `extract_results(result)` functions for all categories.
- [ ] Register extractors alongside compute in a dispatch table or on the Instruction class.

### 5.8 VecBits Type

- [ ] Implement `VecBits` class with `get_element`/`set_element`/`value` methods.
- [ ] Update all vector Operands/Result dataclasses to use `VecBits`.
- [ ] Update vector compute() bodies to use VecBits element-wise access.

### 5.9 Purity Test Infrastructure

- [ ] Add `tests/test_compute_purity.py` that iterates all Instruction subclasses, calls `compute()` with minimal operands, and asserts no `xc.*` access (using a sentinel ExecContext that raises on any method call).
- [ ] Add golden-vector test: capture `(operands, result)` pairs from functional `execute_phased()` and replay against `compute()`.



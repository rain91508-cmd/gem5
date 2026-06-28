# FU CL Integration Gap Analysis — pyisa `compute()` vs. FUPool CL Spec

> **Reviewer:** Generated from a source-code-grounded review of `phase_executor.py`, `phase_dataclasses.py`, `standard.isa`, `mem.isa`, and `decoder.isa` (CSR / SYSTEM_PRIV / FENCE / AMO-LR-SC / VSETVL ranges).
> **Reference specs:** [FUPool_Block_Spec.md](../../../block_spec_cl/FUPool_Block_Spec.md) §1–§3, [WriteBack_Block_Spec.md](../../../block_spec_cl/WriteBack_Block_Spec.md), [ReadOperand_Block_Spec.md](../../../block_spec_cl/ReadOperand_Block_Spec.md), [ADR 0012 — Pure compute, trap at Commit](../o3_execute/adr/0012-pure-compute-trap-at-commit.md), [ADR 0001 — Per-category dataclass extension](adr/0001-per-category-dataclass-extension.md).
> **Scope:** Evaluate whether the generated `compute(operands)` method can be plugged directly into the FUPool CL model's `dispatch_table[opClass]` (FUPool §2.4) and produce the arrayed `fu_complete_result_data[MaxDestRegs]`, `fu_complete_trap_detect`, and `fu_complete_branch_taken/mispredict/actual_target` outputs required by FUPool §1.2.

---

## 1. Summary

The pyisa three-phase decomposition is **architecturally close** but **not yet pluggable** into the FUPool CL model. The `compute(operands)` method exists and is exercised for 27 of 44 categories (99.6% of dynamic instructions per `phased_execution_implementation.md`), and the per-category Operands/Result dataclass skeleton (ADR 0001 Option A) is in place. However, **the dispatch is keyed by `inst.category` string, not by `opClass`** (FUPool §2.4 requires `dispatch_table[opClass] → compute_func`); **`BranchResult` is missing the branch resolution fields** the Branch cluster must produce; **`LsuAtomicResult` / `LsuLrScResult` lack the LSQ-coordination fields** the Mem cluster needs; **CSR/VSETVL/SYSTEM_PRIV Phase A readers still call `xc.read_csr` / `xc.read_misc_reg` directly** (no isolated CSR read port on `fu_operand`); and **VEC_* + SYSTEM_VSETVL are not in `_PHASED_COMPATIBLE_CATEGORIES`**, so they silently fall back to monolithic `inst.execute(xc)`. The trap-detection *signal* (`SystemPrivResult.trap_detect/trap_type/trap_cause`) is correctly produced by `compute()` for ECALL/EBREAK/MRET/SRET/WFI/MNRET, but the **Phase C writer `_write_system_priv` executes the trap in place** via `xc.do_ecall()` etc. — fine as a functional reference, but the FUPool CL must instead forward `trap_detect` to WriteBack → IEWControl → Commit per ADR 0012. Net verdict: **the pure-compute contract is ~70% implemented for the INT/FPU/Branch-Jump/LSU-int-load-store clusters, but the Branch/Mem(System)/Vector/CSR-write/multi-dest interfaces need explicit Result-dataclass extensions and an opClass-keyed dispatch adapter before FUPool CL can consume `compute()` directly.**

---

## 2. What's Already Supported

The following are confirmed by reading the source (not just the docs):

| Capability | Evidence (file:line) | Notes |
|---|---|---|
| **Three-phase decomposition skeleton** | `phase_executor.py:822-872` (`execute_phased`) | Phase A → `inst.compute(operands)` → optional Phase B2 → Phase C. Falls back to `inst.execute(xc)` for non-whitelisted categories. |
| **`compute(operands)` template emission** | `standard.isa:104-115` (`ImmPhasedDeclare`), `mem.isa:95-103` (`LoadPhasedDeclare`), `mem.isa:165-173` (`StorePhasedDeclare`) | Each phased template emits a `compute(self, operands)` method that reads from the Operands dataclass, runs `phased_code`, and returns `_result = ResultClass(...)`. |
| **Per-category Operands/Result dataclasses** | `phase_dataclasses.py:29-470` | 30+ dataclass pairs covering INT_ALU_*, LSU_*, FPU_*, BRANCH, JUMP_*, CSR, SYSTEM_*, VEC_*, ZCMP_*. ADR 0001 Option A (fixed positional `result_0/result_1`) is consistently applied. |
| **`TrapType` IntEnum + `SystemPrivResult` trap fields** | `phase_dataclasses.py:12-21, 409-414` | `trap_detect: bool`, `trap_type: int`, `trap_cause: int` are present. `decoder.isa:8935-9011` shows ECALL/EBREAK/SRET/WFI/MRET/MNRET all set these fields correctly inside the `code` block. |
| **Load/store EA-only compute** | `mem.isa:95-103, 165-173`; `phase_dataclasses.py:284-291` | `LsuEaResult(eff_addr)` and `LsuStoreComputeResult(eff_addr, store_data)` — Phase B computes only EA (+ store data); Phase B2 does the mem access. Matches ADR 0012's "LSQ handles Phase B2". |
| **ZCMP multi-register writeback** | `phase_dataclasses.py:325-333` (`LsuCmPushPopRetResult`) | Uses `reg_list: list` + `reg_values: list` for variable-length dest writeback — proves the pattern is feasible. |
| **27 categories in `_PHASED_COMPATIBLE_CATEGORIES`** | `phase_executor.py:805-819` | INT_ALU_RR/RI/CM_MV, LUI_AUIPC, BRANCH, JUMP_*, FPU_RR/RI/FMA/COMPARE/F2I/I2F, LSU_INT/FLOAT_LOAD/STORE, LSU_ATOMIC, LSU_LR_SC, CSR, SYSTEM_PRIV, SYSTEM_FENCE, SYSTEM_FENCE_I, PSEUDO_OP, ZCMP_STACK, ZCMP_MV. |
| **Phase B2 memory dispatch** | `phase_executor.py:746-753` | LSU_INT/FLOAT_LOAD/STORE + LSU_ATOMIC + LSU_LR_SC all have B2 handlers. |
| **CSR compute() body** | `decoder.isa:9054-9090` (csrrw/csrrs/csrrc/csrrwi/csrrsi/csrrci) | Reads `csr_val` from Operands, computes new value, sets `Rd` + `csr_val`. Pure w.r.t. the `code` block (the `csr_val` input comes from `CsrOperands.csr_val`). |

---

## 3. Gaps Identified

Each gap is annotated with **What's missing**, **Why it matters**, **Severity** (Blocker / High / Medium / Low), and **Proposed fix**. Severity is judged against the FUPool CL spec's hard requirements (§1.2, §2.4) and ADR 0012.

### Gap 1 — No `opClass`-keyed dispatch table (criteria a, e)  **[Blocker]**

- **What's missing:** `phase_executor.py` dispatches exclusively by `inst.category` *string* (see `_PHASE_A_DISPATCH` at line 704, `_PHASE_C_DISPATCH` at line 755, `_PHASED_COMPATIBLE_CATEGORIES` at line 805). A grep for `op_class|opClass|OpClass` in `phase_executor.py` returns **zero matches**. FUPool §2.4 (line 238-240) requires `dispatch_table[opClass] → compute_func`, and FUPool §1.1 (line 57) says `fu_op_class[MaxWidth]` "indexes the cluster's pyisa dispatch table."
- **Why it matters:** The CL FUPool receives `fu_op_class` (an `OpClass` enum) from ReadOperand, not a category string. Without an `opClass → compute_func` registry (or at minimum an `opClass → category` mapping), FUPool cannot dispatch to pyisa's `compute()` at construction time. This is the single most fundamental integration barrier.
- **Proposed fix:** Add a top-level pyisa export `OPCLASS_TO_COMPUTE_FUNC: dict[OpClass, Callable[[Operands], Result]]` populated at module import (or a `get_compute_func(op_class)` helper). Since multiple opClasses map to the same category (e.g. `IntAluOp` and `IntMultOp` may both map to `INT_ALU_RR`), the registry can be built from the existing `category` attribute on each generated instruction class: iterate `Instruction.__subclasses__()`, read `inst.op_class` and `inst.category`, and register `inst.compute` under `op_class`. This keeps ADR 0001's category-based dataclasses intact while exposing the opClass-keyed table FUPool needs.

### Gap 2 — `BranchResult` missing branch resolution fields (criteria c, g)  **[Blocker]**

- **What's missing:** `phase_dataclasses.py:373-375`:
  ```python
  @dataclass
  class BranchResult:
      new_npc: int = 0
  ```
  No `branch_taken`, `branch_mispredict`, `actual_target`. FUPool §1.2 (lines 75-77) requires `fu_complete_branch_taken`, `fu_complete_branch_mispredict`, `fu_complete_actual_target` on every completion, and FUPool §2.4 (line 239) says the Branch cluster's Result must carry `branch_taken`/`branch_mispredict`/`actual_target`. WriteBack §1.1 (line 34) also consumes a `fu_complete_branch_info` bundle.
- **Why it matters:** The Branch cluster's `compute()` cannot produce the mispredict detection that WriteBack forwards to IEWControl for squash origination. Without these fields, the FUPool CL cannot implement branch resolution — a core O3 mechanism.
- **Proposed fix:** Extend `BranchResult`:
  ```python
  @dataclass
  class BranchResult:
      new_npc: int = 0           # actual target PC
      branch_taken: bool = False # actual direction
      # mispredict + actual_target can be computed in FUPool @update_once
      # by comparing branch_taken/new_npc against the prediction carried on
      # fu_operand; OR carry them in the Result if pyisa owns the compare.
  ```
  Decision needed: does pyisa's `compute()` see the prediction (so it can emit `branch_mispredict`), or does FUPool compare? Per ADR 0012 ("Branch cluster's `compute()` by comparing the actual outcome against the prediction"), FUPool owns the compare — so `branch_taken` + `new_npc` (= `actual_target`) suffice in the Result. Document this boundary explicitly.

### Gap 3 — SYSTEM_PRIV Phase C writer executes traps in-place (criterion g)  **[High]**

- **What's missing:** `phase_executor.py:540-560` (`_write_system_priv`):
  ```python
  if result.trap_detect:
      if result.trap_type == 1:  # ECALL
          xc.do_ecall()
      elif result.trap_type == 3:  # MRET
          new_pc = xc.do_mret()
          xc.set_npc(new_pc)
      ...
  ```
  This **executes** the trap via `ExecContext` in Phase C. ADR 0012 (line 39) mandates: "FUPool's `compute()` returns a `trap_detect` bit … WriteBack forwards `trap_detect` to IEWControl. **Commit executes the actual trap** via `ExecContext` (the only place `ExecContext` is used in the pipeline)."
- **Why it matters:** The functional `execute_phased()` model is fine as a reference (it must produce correct architectural state). But the FUPool CL **must not** call `xc.do_ecall()` — it has no `ExecContext`. The CL path requires: FUPool emits `fu_complete_trap_detect` → WriteBack stores `trap_detect` in CAM entry → WriteBack forwards `wb_trap_detect` to IEWControl → Commit executes the trap. The current writer cannot be reused by the CL.
- **Proposed fix:** This is a **scope-boundary issue**, not a pyisa bug. The pyisa `compute()` side is correct (it produces `trap_detect/trap_type/trap_cause`). The fix is to ensure the FUPool CL **does not call** `_write_system_priv` — instead, the CL WriteBack consumes `trap_detect` from the completion interface and the CL Commit executes the trap. Recommend documenting in `pure_compute_monolithic_fallback_requirements.md` that the Phase C writer for SYSTEM_PRIV is **functional-model-only** and the CL uses the trap-at-Commit path. Optionally add a `_write_system_priv_cl` stub that only sets `new_npc` (for non-trap SYSTEM_PRIV like `sfence_vma`) and leaves trap execution to Commit.

### Gap 4 — CSR read port not isolated on `fu_operand` (criterion f)  **[High]**

- **What's missing:** `phase_executor.py:254-263` (`_read_csr`):
  ```python
  csr_num = bits(inst.machInst, 31, 20)
  csr_val = xc.read_csr(csr_num)
  return CsrOperands(src_val=src_val, csr_val=csr_val, csr_num=csr_num)
  ```
  Similarly `_read_system_priv` (line 265-276) reads `MISCREG_PRV/MEPC/SEPC/STATUS` via `xc.read_misc_reg(...)`, and `_read_system_vsetvl` (line 288-297) reads `MISCREG_VL/VTYPE`. ReadOperand §1.2 only defines `rf_read` for Int/Float/Vec register classes — **the CSR read port is not defined on `fu_operand`**.
- **Why it matters:** The CL ReadOperand has no `xc.read_csr` equivalent. Per ADR 0012, the `fu_operand` interface carries only `{seqnum, tid, op_class, source_operands[MaxSrcRegs], dest_reg_ids[MaxDestRegs]}` — no `ExecContext`. CSR reads must come from a CSR file read port (or be pre-fetched by ReadOperand and carried as an extra operand slot on `fu_operand`).
- **Proposed fix:** Two options:
  1. **Extend `fu_operand` with a `csr_read_data[MaxCSROps]` bundle** — ReadOperand reads the CSR file (a sibling block, like PhysRegFile) and passes the value on `fu_operand`. pyisa's `CsrOperands` already has a `csr_val` field — just route it through.
  2. **Treat CSR as a register class** in PhysRegFile (alias MISCREG space to a PhysRegFile sub-file). Then `rf_read` handles it. This is more invasive.
  Recommend option 1: add a `csr_read` CalleeIfcCL on ReadOperand → CSRFile block, and a `fu_operand_csr_data[MaxWidth]` wire on `fu_operand`. Update ReadOperand §1.2 and FUPool §1.1 specs.

### Gap 5 — Multi-dest via fixed positional fields, not arrayed `result_data[MaxDestRegs]` (criterion d)  **[High]**

- **What's missing:** Per ADR 0001 Option A, each Result dataclass uses fixed positional fields (`result_0`, `result_1`, `new_npc`, `new_csr_val`, etc.). FUPool §1.2 (line 72-73) and §2.4 (line 239) require an **arrayed** `fu_complete_result_data[MaxDestRegs]` (with per-slot valid bits, `fu_complete_dest_count`). WriteBack §2.4 (line 239) stores `result_data[MaxDestRegs]` in its CAM.
- **Why it matters:** The FUPool CL must produce a fixed-width arrayed output regardless of which op class completed. pyisa's per-category Result dataclasses have heterogeneous shapes (`IntAluRRResult` has 1 field; `IntAluCmMVSAResult` has 2; `LsuCmPushPopRetResult` has 7 including lists). There is no adapter that maps positional Result fields → arrayed `result_data[MaxDestRegs]` slots.
- **Proposed fix:** Add a per-category **"result extractor"** function `extract_results(result) → list[tuple[phys_reg_id, value]]` registered alongside the compute func in the `dispatch_table[opClass]` entry (Gap 1). The FUPool `@update_once` calls `compute()` then `extract_results()` to populate `completionResult[fu][0..dest_count-1]`. This preserves ADR 0001's per-category dataclasses (no unified Result) while giving FUPool the arrayed interface it needs. The extractor can be auto-generated from the dataclass field annotations + `inst.dest_reg_specs`.

### Gap 6 — `LsuAtomicResult` missing AMO op/addr/data for LSQ coordination (criterion j)  **[High]**

- **What's missing:** `phase_dataclasses.py:309-311`:
  ```python
  @dataclass
  class LsuAtomicResult:
      result_0: int = 0
  ```
  No `amo_op`, `amo_addr`, `amo_data`, `amo_size`. Worse, `phase_executor.py:463-491` (`_mem_access_atomic`) **re-reads** `rs2 = xc.get_int_reg(inst.get_src_reg_idx(1))` *after* compute() has run, and **parses `inst.mnemonic`** (string!) to derive the AMO operation (`'add'`, `'swap'`, `'xor'`, etc.).
- **Why it matters:** The CL FUPool has no `xc.get_int_reg` and no `inst.mnemonic` (the `fu_operand` interface is pure data). The LSQ cannot perform the RMW without the op type, address, and data — all of which `compute()` already has but discards. This is a hard blocker for the Mem cluster.
- **Proposed fix:** Extend `LsuAtomicResult`:
  ```python
  @dataclass
  class LsuAtomicResult:
      result_0: int = 0        # old value (written to Rd)
      amo_op: int = 0          # enum: ADD/SWAP/XOR/OR/AND/MIN/MAX/MINU/MAXU
      amo_addr: int = 0        # EA
      amo_data: int = 0        # Rs2 (the write data)
      amo_size: int = 4        # 4 or 8
  ```
  Update `compute()` for AMO to populate these fields (the `memacc_code` in `decoder.isa:1819-1855` already has `EA`, `Rs2`, and the op encoded in the mnemonic — the template should emit the op enum). The LSQ then consumes `amo_*` fields via the `lsq_request` interface (no `xc`).

### Gap 7 — `LsuLrScResult` missing LR/SC coordination fields (criterion j)  **[High]**

- **What's missing:** `phase_dataclasses.py:313-315`:
  ```python
  @dataclass
  class LsuLrScResult:
      result_0: int = 0
  ```
  No `lr_addr`, `lr_size`, `sc_addr`, `sc_data`, `sc_size`, `is_lr`, `is_sc`. `_mem_access_lr_sc` (line 493-505) re-reads `xc.get_int_reg` and parses `inst.mnemonic` to distinguish LR from SC.
- **Why it matters:** Same as Gap 6 — the LSQ needs the reservation address (LR) and the store-conditional data/address (SC) to coordinate. The CL FUPool cannot produce these from `inst.mnemonic`.
- **Proposed fix:** Extend `LsuLrScResult`:
  ```python
  @dataclass
  class LsuLrScResult:
      result_0: int = 0        # loaded value (LR) or success flag (SC)
      is_lr: bool = False
      is_sc: bool = False
      addr: int = 0
      size: int = 4
      sc_data: int = 0         # Rs2 for SC
  ```

### Gap 8 — `CsrResult` missing `csr_write_valid` flag (criterion c)  **[Medium]**

- **What's missing:** `phase_dataclasses.py:401-406`:
  ```python
  @dataclass
  class CsrResult:
      result_0: int = 0
      new_csr_val: int = 0
      csr_num: int = 0
  ```
  No `csr_write_valid`. The Phase C writer `_write_csr` (line 534-538) uses a heuristic:
  ```python
  if result.new_csr_val != 0 or result.csr_num != 0:
      xc.write_csr(result.csr_num, result.new_csr_val)
  ```
- **Why it matters:** A CSR write of value `0` to CSR `0x000` (cycle counter on some impls) would be incorrectly skipped. More importantly, the CL WriteBack needs an explicit valid bit to drive the CSR file write port — it cannot infer intent from data values. `pure_compute_monolithic_fallback_requirements.md` already proposes `csr_write_valid/addr/val` — this gap confirms that proposal is unimplemented.
- **Proposed fix:** Add `csr_write_valid: bool = False` to `CsrResult`. Update the CSR `compute()` template to set it true whenever the instruction writes the CSR (csrrw/csrrs/csrrc with RS1!=0, csrrwi/csrrsi/csrrci with uimm!=0 — the decoder already has these guards at `decoder.isa:9054-9090`).

### Gap 9 — Vector operands as Python `list`, not `MaxDataWidth`-wide Bits (criterion i)  **[High]**

- **What's missing:** `phase_dataclasses.py:207-213`:
  ```python
  @dataclass
  class VecAluVVOperands:
      vec_src_0: list = field(default_factory=list)
      vec_src_1: list = field(default_factory=list)
      vl: int = 0
      vtype: int = 0
      vm: int = 0
  ```
  All `Vec*Operands` use `list`. The `fu_operand_data[MaxWidth][MaxSrcRegs]` interface (ReadOperand §1.2, line 52) is `MaxDataWidth`-wide bits per slot.
- **Why it matters:** RVV vector registers can be VLEN bits wide (e.g. 128, 256, 512, 4096). The CL `fu_operand` carries each operand as a fixed-width `MaxDataWidth` bit vector. Python `list` of ints has no HW equivalent and no fixed width. The Vector cluster cannot consume `compute()` until the operand representation matches the interface.
- **Proposed fix:** Define `VecDataWidth = VLEN` (max supported VLEN, e.g. 4096) and either (a) change `vec_src_0: list` → `vec_src_0: int` (treat as a big bit-bundle, like `MaxDataWidth`), or (b) introduce a `VecBits` type backed by `int` with width metadata. The CL adapter packs/unpacks between `MaxDataWidth` wires and the dataclass `int` field. Also: VEC_* categories are **not** in `_PHASED_COMPATIBLE_CATEGORIES` (Gap 10), so this is currently latent.

### Gap 10 — VEC_* and SYSTEM_VSETVL not in `_PHASED_COMPATIBLE_CATEGORIES` (criterion i)  **[High]**

- **What's missing:** `phase_executor.py:805-819` whitelist does **not** include `VEC_ALU_VV`, `VEC_ALU_VX`, `VEC_MASK`, `VEC_WHOLE_REG_MOVE`, `VEC_SCALAR_MOVE`, `VEC_EXTRACT_TO_SCALAR`, `VEC_LSU_UNIT_STRIDE_LOAD`, `VEC_LSU_UNIT_STRIDE_STORE`, `VEC_LSU_STUB`, `SYSTEM_VSETVL`, or `SYSTEM_MISC_STUB`. All fall through to `inst.execute(xc, trace_data)` at line 839.
- **Why it matters:** `phased_execution_implementation.md` claims 99.6% phased coverage, but the 0.4% fallback includes all 141 vector stubs + vsetvl + misc system stubs. The FUPool CL Vector cluster (FUPool §3, cluster 4) cannot dispatch to `compute()` for these — it would need to fall back to `execute(xc)`, violating ADR 0012.
- **Why it's worse than it looks:** The `vsetvl` `code` block in `decoder.isa:8827-8872` still calls `xc.read_misc_reg`, `xc.set_int_reg`, `xc.write_misc_reg` directly. If `compute()` were invoked, those `xc.*` references would be **undefined** (compute takes `operands`, not `xc`). So vsetvl's `compute()` body is not yet pure — the template substitution (`phased_code` with "xc refs replaced" per `standard.isa:108`) did not handle vsetvl.
- **Proposed fix:**
  1. For `vsetvl`: extend `SystemVsetvlOperands` to carry `old_vl`/`old_vtype` (already has `csr_vl`/`vtype_val` — verify naming), and `SystemVsetvlResult` to carry `new_vl`/`new_vtype` (already present) + a `csr_write_valid` pair for VL and VTYPE. Rewrite the `vsetvl` `code` block to read from operands and write to result fields only — no `xc.*`.
  2. For VEC_*: decide whether to stub them as no-ops (the 141 stubs may already be no-ops) or implement real vector compute. If stubbed, add them to the whitelist with a trivial `compute()` that returns an empty Result.
  3. For SYSTEM_MISC_STUB: confirm it's a no-op and add to whitelist.

### Gap 11 — `sfence_vma` / `hfence_vvma` / `hfence_gvma` compute() bodies call `xc.*` (criterion g, k)  **[Medium]**

- **What's missing:** `decoder.isa:8967-8970` (sfence_vma), `8989-8992` (hfence_vvma), `9013+` (hfence_gvma) all call `xc.do_fence(0xF, 0xF, 0)` or `xc.readMiscReg(...)` inside the `code` block. These are SYSTEM_PRIV sub-instructions. Since `compute()` is a method on the instruction class with signature `compute(self, operands)`, the `xc` identifier is **not in scope** — the call would raise `NameError` at runtime, unless the template substitution silently drops it.
- **Why it matters:** Either (a) these instructions crash `compute()` and fall through to the `except` handler at `phase_executor.py:859-865` (which calls `inst.execute(xc)` — monolithic fallback, ADR 0012 violation), or (b) the substitution drops the `xc.*` calls and the fence effect is **silently lost**. Neither is acceptable for the CL.
- **Proposed fix:** Add a `fence_valid: bool` + `fence_pred: int` + `fence_succ: int` field to `SystemPrivResult` (or a dedicated `SystemFenceResult` merged into SystemPriv). The `compute()` body sets these fields; the LSQ/MemDepUnit consumes them at Phase B2. Remove `xc.*` calls from the `code` block. Confirm with a purity test (Gap 14).

### Gap 12 — Three Phase C writers fall back to `inst.execute(xc)` (criterion k)  **[Medium]**

- **What's missing:** `phase_executor.py:562-580`:
  ```python
  def _write_system_fence(inst, xc, result):
      inst.execute(xc)            # monolithic
  def _write_system_fence_i(inst, xc, result):
      inst.execute(xc)            # monolithic
  def _write_system_misc_stub(inst, xc, result):
      inst.execute(xc)            # monolithic
  ```
- **Why it matters:** These categories ARE in `_PHASED_COMPATIBLE_CATEGORIES` (line 816), so `compute()` runs — but Phase C still calls `inst.execute(xc)`, double-executing the instruction (once via compute, once via execute). For the CL, there is no `inst.execute(xc)`.
- **Proposed fix:** Since `fence`/`fence_i` `code` blocks are `pass` (`decoder.isa:1106-1114`), the Phase C writer should just `pass` too (fence is a no-op in the functional model per ADR 0012; ordering is enforced by LSQ/MemDepUnit). For SYSTEM_MISC_STUB, confirm it's a no-op and `pass`. Replace the three `inst.execute(xc)` calls with `pass` (or appropriate Result-driven writes).

### Gap 13 — No fault field in Result dataclasses (criterion h)  **[Medium]**

- **What's missing:** No Result dataclass has a `fault` / `fault_type` field. `pure_compute_monolithic_fallback_requirements.md` mentions fault handling but the dataclasses don't reflect it. ADR 0012 says "trap_detect" covers SYSTEM_PRIV + exceptions detectable at `compute()` time, but doesn't distinguish *faults* (e.g. illegal instruction, misaligned access) from *traps* (ECALL/MRET).
- **Why it matters:** gem5's `Fault` mechanism is how the pipeline handles illegal instructions, page faults, etc. The CL WriteBack needs to propagate faults to IEWControl/Commit. Conflating faults with `trap_detect` loses the distinction (a fault squashes the instruction; a trap like ECALL is a deliberate control transfer).
- **Proposed fix:** Add `fault_detect: bool = False` + `fault_type: int = 0` to a base `ResultBase` (or to each Result that can fault: INT_ALU, LSU, CSR, SYSTEM_PRIV). Document the semantics: `fault_detect` → squash + ROB marks faulted; `trap_detect` → Commit executes trap. This may fold into ADR 0001's per-category extension or be a cross-cutting base class.

### Gap 14 — No purity-verification test infrastructure (criterion k, l)  **[Medium]**

- **What's missing:** No test that asserts `compute(operands)` (a) does not reference `xc`, `inst.machInst`, `inst.execute`, or any `ExecContext` method; (b) is deterministic (same operands → same result); (c) has no side effects (no global mutation, no I/O). The `atexit` stats printer at `phase_executor.py:881-894` only tracks phased-vs-fallback counts, not purity.
- **Why it matters:** Gaps 11 and 12 (silent `xc.*` calls in compute bodies, double-execution in Phase C) exist precisely because there's no automated purity check. New instructions can regress purity without anyone noticing.
- **Proposed fix:** Add a `tests/test_compute_purity.py` that:
  1. Iterates all `Instruction.__subclasses__()` with a `category` attribute.
  2. For each, constructs a minimal `Operands` dataclass (all zeros, or fuzzed).
  3. Calls `inst.compute(operands)` under `inspect` / a sandbox that flags any attribute access on a sentinel `xc` object.
  4. Asserts the return type is the expected Result dataclass.
  5. Asserts no exception (catches Gap 11's `NameError`).
  Add this to CI. Also add a golden-vector test: for each category, capture `(operands, result)` pairs from the functional `execute_phased()` run and replay them against `compute()` directly.

---

## 4. Cross-Block Interface Dependencies

The FUPool CL integration is not a pyisa-only task. Each gap above has downstream consumers:

| Gap | ReadOperand CL | FUPool CL | WriteBack CL | LSQ CL | IEWControl / Commit | CSRFile (new?) |
|---|---|---|---|---|---|---|
| 1 (opClass dispatch) | — | **owns `dispatch_table[opClass]`** | — | — | — | — |
| 2 (BranchResult) | — | produces `fu_complete_branch_*` | consumes `wb_mispredict_*` | — | forwards `ic_mispredict_inst` | — |
| 3 (trap-at-Commit) | — | produces `fu_complete_trap_detect` | stores `trap_detect` in CAM, forwards `wb_trap_detect` | — | **Commit executes trap via `ExecContext`** | — |
| 4 (CSR read port) | **adds `csr_read` CallerIfc + `fu_operand_csr_data`** | consumes `fu_operand_csr_data` | — | — | — | **new block (or PhysRegFile alias)** |
| 5 (arrayed results) | — | **adapter: Result → `result_data[MaxDestRegs]`** | consumes `result_data[MaxDestRegs]` | — | — | — |
| 6 (AMO coord) | — | produces `amo_op/addr/data` on `lsq_request` | — | **consumes AMO RMW request** | — | — |
| 7 (LR/SC coord) | — | produces `lr_addr`/`sc_data` on `lsq_request` | — | **consumes LR reservation / SC check** | — | — |
| 8 (csr_write_valid) | — | — | **drives CSR write port** | — | — | **CSRFile write port** |
| 9 (vector Bits) | **packs VecReg into `MaxDataWidth`** | unpacks for `compute()` | — | — | — | — |
| 10 (VEC/VSETVL whitelist) | — | dispatches VEC_* to `compute()` | — | — | — | — |
| 11 (sfence in compute) | — | produces `fence_pred/succ` | — | **LSQ/MemDepUnit consumes fence** | — | — |
| 13 (fault field) | — | produces `fault_detect` | forwards `wb_fault` | — | **Commit handles fault** | — |

**Key takeaway:** Gaps 4, 8 require a **CSRFile block** (or PhysRegFile CSR alias) that does not yet exist in the CL spec set. Gaps 6, 7, 11 require the **LSQ CL spec** to define AMO/LR/SC/fence request interfaces from FUPool. Gap 3 requires **Commit** to own the `ExecContext` for trap execution. These are cross-block changes, not pyisa-internal.

---

## 5. Recommendation

### 5.1 Pyisa is **not yet ready** for direct FUPool CL consumption.

The INT, FPU, Jump, and LSU-int-load/store clusters can use `compute()` today for EA computation and simple dest writeback (gaps 5, 8, 13 are tolerable for these). The Branch, Mem(AMO/LR/SC), CSR-write, Vector, and SYSTEM_PRIV clusters cannot — they either lack required Result fields (gaps 2, 6, 7, 8, 11), lack the opClass dispatch registry (gap 1), or still have `xc.*` calls in the compute body (gaps 10, 11).

### 5.2 Sequencing of fixes (priority order)

1. **Gap 1 (opClass dispatch)** — unblocks FUPool §2.4. Without this, nothing else matters.
2. **Gap 2 (BranchResult)** — unblocks the Branch cluster, which is on the critical path for any O3 correctness.
3. **Gaps 6, 7 (AMO/LR/SC Result fields)** — unblock the Mem cluster for atomics.
4. **Gap 4 (CSR read port) + Gap 8 (csr_write_valid)** — unblock CSR + VSETVL. Requires ReadOperand §1.2 + a CSRFile block spec.
5. **Gap 5 (arrayed result adapter)** — unblocks WriteBack's `result_data[MaxDestRegs]` CAM.
6. **Gap 3 (trap-at-Commit path) + Gap 11 (sfence purity)** — unblock SYSTEM_PRIV cluster. Functional model is OK; CL path needs WriteBack/Commit wiring.
7. **Gap 10 (VEC/VSETVL whitelist) + Gap 9 (vector Bits)** — unblock Vector cluster. Lower priority if vector is not on the critical path.
8. **Gap 14 (purity tests)** — should be added *in parallel* with 1-7 as a regression gate.
9. **Gap 12 (Phase C monolithic fallbacks)** — trivial fix (`pass`); do alongside 6.
10. **Gap 13 (fault field)** — design decision; defer until trap vs fault semantics are settled.

### 5.3 Where to document the requirements

**Do NOT create a separate requirement spec.** Fold the gap-specific requirements into the existing [`pure_compute_monolithic_fallback_requirements.md`](pure_compute_monolithic_fallback_requirements.md) — it already proposes `csr_write_valid/addr/val`, `trap_detect/type/cause`, `new_npc`, `branch_taken/mispredict/actual_target`, and this review confirms those proposals are **unimplemented** for several fields. Add the following sections to that doc:

- **§N: opClass-keyed dispatch** — Gap 1 requirement + the `OPCLASS_TO_COMPUTE_FUNC` registry design.
- **§N+1: AMO/LR/SC Result extensions** — Gaps 6, 7 field lists.
- **§N+2: Arrayed result adapter** — Gap 5 `extract_results()` design.
- **§N+3: Vector operand representation** — Gap 9 `VecDataWidth` decision.
- **§N+4: Purity test plan** — Gap 14 test scaffold.
- **§N+5: Fault vs trap distinction** — Gap 13 semantics.

Update the per-category tables in `pure_compute_monolithic_fallback_requirements.md` to mark each field as **[IMPLEMENTED]** / **[GAP]** based on this review's findings (e.g. `trap_detect` → IMPLEMENTED in `SystemPrivResult`; `branch_taken` → GAP in `BranchResult`; `csr_write_valid` → GAP in `CsrResult`).

### 5.4 Scope boundary reaffirmation (per ADR 0001)

Consistent with ADR 0001's scope rule: **pyisa owns the `compute(operands)` contract and Result dataclass shapes**; the **O3 pipeline owns the trap signal path** (FUPool → WriteBack → IEWControl → Commit). Gaps 1, 2, 5, 6, 7, 8, 9, 10, 11, 13, 14 are pyisa-scope. Gap 3 is pipeline-scope (the functional writer is fine; the CL path is a WriteBack/Commit concern). Gap 4 spans both (pyisa defines `CsrOperands.csr_val`; ReadOperand CL + CSRFile block define the read port). Keep this boundary crisp to avoid pyisa growing pipeline dependencies.

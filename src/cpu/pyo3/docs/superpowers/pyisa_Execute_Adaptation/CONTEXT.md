# PyO3 CPU — Domain Context

## Glossary

### Execution Phases

- **Phase A (Read Operands)**: Reads source register values from the execution context. Produces a category-typed operand dataclass (e.g., `IntAluRROperands`). No side effects.
- **Phase B (Compute)**: Pure computation on pre-read operand values. No execution context access. Returns a category-typed result dataclass (e.g., `IntAluRRResult`). Helpers (rvSext, rvSelect, etc.) available via module-level imports.
- **Phase B2 (Memory Access)**: LSU-specific sub-phase. Performs actual memory read/write using the effective address computed in Phase B. Takes execution context for memory access only.
- **Phase C (Write Results)**: Writes computation results back to the execution context (registers, NPC). For LSU, also writes loaded values to destination registers.
- **Monolithic Execute**: The original `execute(xc)` method that performs all phases in one call.

### Instruction Categories

- **Category**: A classification of instructions by operand signature and behavior (e.g., INT_ALU_RR, LSU_INT_LOAD, FPU_RR). Assigned by the pyisa generator's format function. Determines the Phase A/B/C function signatures.
- **Format Function**: A generator construct (BasicOp, IOp, Load, Store, BOp, etc.) that encodes the operand structure and naturally maps to a category.
- **Phased-Compatible Category**: A category whose `compute()` method is pure (no `ExecContext` dependency), allowing it to pass through the 3-phase dispatch without monolithic fallback. Listed in `_PHASED_COMPATIBLE_CATEGORIES`.

### Key Types

- **ExecContext (xc)**: The execution context providing register read/write, memory access, and system state.
- **SandboxExecContext**: A wrapper ExecContext used in the old sandbox-based phased execution (deprecated in favor of true decomposition).
- **InstObjParams**: Generator-internal object capturing instruction metadata during ISA parsing.
- **Per-category Result Dataclass**: Each instruction category has its own result dataclass (e.g., `CsrResult`, `SystemPrivResult`, `LsuEaResult`), extended individually with category-specific fields. Not collapsed into a single `Result` type.

### Execution Mechanisms

- **CSR Read Port**: Phase A mechanism to pre-read CSR values (via `xc.read_csr()`) alongside integer/float register values. The pre-read CSR value is placed in the operand dataclass (e.g., `CsrOperands.csr_val`), enabling pure CSR `compute()` that doesn't need `xc` access for CSR reads.
- **Trap-at-Commit**: Mechanism for SYSTEM_PRIV instructions (ECALL, MRET, SRET, WFI, exceptions). Phase B `compute()` detects the trap type and returns `trap_detect=True` with `trap_type`/`trap_cause` in the result dataclass. The actual trap execution (CSR writes, PC redirect, privilege mode change) is deferred to the in-order Commit stage via `ExecContext`. This is the only path where `ExecContext` is used after Phase A in the O3 pipeline.

### Decomposition Rules

- **ALU (RR/RI)**: Phase A reads source regs, Phase B computes result, Phase C writes dest reg.
- **Branch**: Phase A reads source regs + PC, Phase B evaluates condition + computes target, Phase C sets NPC.
- **Jump**: Phase A reads source reg + PC, Phase B computes target, Phase C sets NPC + writes link reg.
- **LSU (Load)**: Phase A reads base reg, Phase B computes EA, Phase B2 does mem_read(EA), Phase C writes loaded value to dest reg.
- **LSU (Store)**: Phase A reads base reg + source reg, Phase B computes EA + store data, Phase B2 does mem_write(EA, data), Phase C (no-op for stores).
- **CSR RMW**: Phase A reads old CSR value (via CSR Read Port) + source reg, Phase B computes new CSR value + result value, Phase C writes CSR + writes dest reg. CSR write deferred via `CsrResult.new_csr_val`.
- **System (ECALL/MRET/SRET/WFI)**: Trap-at-Commit. Phase A reads privilege level + trap CSRs (mepc/sepc), Phase B detects trap type and returns `trap_detect=True`, Commit executes the actual trap (CSR writes, PC redirect, privilege change).
- **SYSTEM_FENCE**: Phase A (no operands), Phase B returns empty `SystemFenceResult()` (no-op — ordering enforced by LSQ/MemDepUnit), Phase C (no-op).
- **Atomic RMW**: Phase A reads base reg + source reg, Phase B computes EA, Phase B2 does mem_read(EA) + modify + mem_write(EA, new_val), Phase C writes dest reg. B2 remains monolithic in pyisa scope.
- **LR/SC**: Phase A reads base reg, Phase B computes EA, Phase B2 does load_reserved/store_conditional + mem access, Phase C writes dest reg. B2 remains monolithic in pyisa scope.
- **ZCMP_STACK (Cm.push/pop/popret/popretz)**: Phase A reads SP + source regs, Phase B computes SP adjustment, Phase B2 performs multi-word push/pop memory access, Phase C writes SP + multi-reg writeback + NPC (for popret).
- **ZCMP_MV (Cm.mvsa01/Cm.mva01s)**: Phase A reads source regs (s0/s1 or a0/a1), Phase B pure register move, Phase C writes dest regs.
- **VSETVL**: Phase A reads source regs + vl/vtype CSRs (via CSR Read Port), Phase B computes new vl + vtype, Phase C writes dest reg + vl/vtype CSRs.
- **PSEUDO_OP (m5ops)**: Phase A (no operands), Phase B returns empty result (no-op in Python backend), Phase C (no-op).
- **Vector (VEC_*)**: Phase A reads whole vector registers + vl/vtype CSRs, Phase B performs pure vector element-by-element computation on pre-read vectors, Phase C writes result vector registers.

### pyisa Scope Boundary (Round 3)

- **pyisa `compute()` scope**: Produces ONLY info that **depends on source operand values** — i.e., results of actual computation using operand data (EA = rs1 + imm, branch_taken = compare(rs1, rs2), new_csr_val = f(old_csr, rs1), fault_detect = alignment_check(EA), etc.). This is the FU's job.
- **Decode-scope metadata**: Anything **derivable from the instruction's encoding** (opcode, funct3, funct5, immediate fields) — e.g., amo_op (ADD/SWAP/XOR from funct5), csr_num (bits 31-20), size (funct3), trap_type (opcode — ECALL/MRET/SRET/WFI), is_lr/is_sc (opcode), fence_pred/succ (immediate), sign_extend (funct3), csr_write_valid (opcode + rs1 field). This is the **decoder's** job, not pyisa's. The decoder extracts these at Fetch/Decode time; they are carried as instruction metadata on the pyisa Instruction object (not produced by `compute()`).
- **LSQ/Commit functions**: Memory access (AMO RMW, LR/SC reservation, load/store), trap execution (ECALL/MRET/SRET), CSR writes, privilege changes — these are **specified in CL block specs** (LSQ, Commit, WriteBack), with pyisa-generated code as a functional reference. pyisa does NOT generate these directly.
- **Test**: "Does this info depend on source operand values?" → Yes: pyisa `compute()` produces it. "Is it derivable from instruction encoding alone?" → Yes: decode produces it (on the Instruction object). "Does it perform a side effect (memory/CSR/trap)?" → CL block spec implements it.

### pyisa-FU Integration Mechanism (Round 3)

- **Instruction object reference**: The `fu_operand` bundle carries a reference to the pyisa Instruction object (NOT DynInst — the pyisa Instruction is a lightweight decoded-state container with the `compute()` method). This object carries all decode-scope metadata (imm, csr_num, amo_op, etc.) and the compute method. Each block inspects it for the fields it needs.
- **Dispatch**: FUPool calls `inst.compute(operands)` directly. No `opClass → compute_func` registry needed (the method is on the object). `op_class` is still on the bundle for FU selection and latency tracking.
- **Result extraction**: Each category registers a per-category `extract_results(result)` function alongside compute. FUPool calls the extractor after `compute()` to populate the arrayed `fu_complete_result_data[MaxDestRegs]` and side-effect signal fields (`fu_complete_eff_addr`, `fu_complete_branch_taken`, `fu_complete_fault_detect`, etc.).
- **VecBits**: Vector operands use a new `VecBits` type backed by `int` (VLEN-wide bit-bundle with element-wise access methods). Replaces the current `list` representation. The CL adapter packs/unpacks between `MaxDataWidth` Bits and `VecBits`.
- **Fault vs Trap distinction**:
  - **Fault**: Conditional on source operand values (misaligned EA, divide by zero, illegal SRET from U-mode). `compute()` returns `fault_detect` + `fault_type` in Result. Propagates FUPool → WriteBack → IEWControl → Commit.
  - **Trap**: Unconditional instruction type (ECALL/EBREAK/MRET/SRET/WFI). `compute()` detects the trap type and returns `trap_detect=True` with `trap_type` in `SystemPrivResult`. Commit executes the trap using the trap info. `trap_detect` is kept in SystemPrivResult (NOT replaced by fault_detect — faults and traps are separate signals).
- **extract_results functions**: Per-category functions registered in `phase_executor.py` (in a `_RESULT_EXTRACTOR_DISPATCH` dict). Each function takes a category-typed Result dataclass and returns `ExtractedResult` — a struct with arrayed `dest_vals[MaxDestRegs]` and side-effect signal fields (`eff_addr`, `branch_taken`, `fault_detect`, `fault_type`, `trap_detect`). FUPool calls the extractor after `compute()` to populate the `fu_complete` bundle.
- **Decode-scope metadata on Instruction object**: Decode-only fields (`csr_num`, `amo_op`, `fence_pred/succ/fm`, `csr_write_valid`) are set as explicit attributes on the generated Instruction class during code generation (in `__init__` or as class-level defaults). The CL adapter reads these directly from the Instruction object. No need to re-parse from `machInst` bits.
- **fault_detect/fault_type fields**: Added to all Result dataclasses that can fault: IntAluRRResult, IntAluRIResult, LsuEaResult, LsuStoreComputeResult, CsrResult, SystemPrivResult, BranchResult, and all Jump/Jal/Jalr results.
- **branch_taken on BranchResult**: Added as `branch_taken: bool` field. Used by FUPool to compare against branch prediction for mispredict detection.
- **Phase C writers**: Left as functional-model bridges. SYSTEM_FENCE and SYSTEM_PRIV Phase C writers still call `inst.execute(xc)` in the functional model. The O3 pipeline's WriteBack block has its own Phase C logic that does not use these functions.

### Bits Wires vs Instruction Object (Round 3)

- **Bits wires** carry ONLY: (1) actual data values (source operands read from regfile, result data computed by FU, computed signals like eff_addr/branch_taken/fault_detect), and (2) inter-block control signals (squash_boundary, scheduleNonSpec_seqnum, wakeup signals — these are control-plane, not instruction data).
- **Instruction object** carries ALL instruction metadata: seqnum, tid, op_class, srcRegSpecs, destRegSpecs, imm, csr_num, amo_op, size, fence_pred/succ, csr_write_valid, compute() method, etc. Each block reads what it needs from the object.
- **No seqnum as Bits wire on instruction-data bundles** (fu_operand, fu_complete, iq_to_exec). seqnum is in the Instruction object. The only seqnum Bits wires are control signals: `squash_boundary[tid]` (per-thread, IQ uses for issue-time check), `scheduleNonSpec_seqnum` (Commit→IQ to schedule a non-spec inst). No `commit_seqnum[tid]` — commit operates on ROB, not instList.

### IQ Internal Architecture (Round 3)

- **No CAM**: The IQ uses `dependGraph[phys_reg_flatIndex]` (forwarding network) + `regScoreboard[phys_reg_flatIndex]` (per-reg ready bit) instead of a traditional CAM. Writeback directly looks up `dependGraph[dest_reg.flatIndex()]` to wake dependents — O(1) lookup, no associative search.
- **Age matrix**: N×N age matrix (per-cluster, updated at allocation) replaces seqnum-based age comparison for arbitration. Each cluster's matrix is small (per-cluster IQ size).
- **Distributed per-cluster** (ADR 0008): Each cluster's IQ has own dependGraph, regScoreboard, readyInsts, nonSpecInsts, instList, age matrix.
- **Unified instList (shared across threads)**: The instList is a single shared list per cluster IQ (not per-thread). It exists ONLY to support FU/LSQ execution — keeping instruction objects alive while they flow through the execute path. Commit operates on the ROB (separate structure), not on instList. Object lifetime: Dispatch → FU/LSQ completion (signaled back to IQ, then released).
- **Lazy squash (issue-time detection + FU bypass)**:
  - IQ stores `squash_boundary[tid]` (control signal from IEWControl/Commit). Does NOT walk all entries.
  - At issue time: reads `inst.tid` + `inst.seqNum` from Instruction object, compares against `squash_boundary[inst.tid]`. If squashed: marks instruction, issues with `bypass` flag.
  - FU bypass: squashed instructions skip `compute()`, but still send completion to WriteBack (with `squashed=true` flag) for wakeDependents.
  - WriteBack: squashed completions skip PhysRegFile write + Scoreboard + IEWControl signaling, but still call wakeDependents (propagate wakeup to dependents, who may also be squashed and bypassed).
  - Dependents of squashed instructions are woken up, execute (or bypass), and their results are discarded. Chain of wasted work, but functionally correct.
- **seqnum usage in IQ**: Only for (1) issue-time squash check, (2) nonSpecInsts key. All read from Instruction object. No commit walk through instList (commit operates on ROB). No separate seqnum field in IQ entry.
- **nonSpecInsts**: Keyed by seqnum (read from Instruction object at insert). Only nonSpec entries have seqnum in this map. Regular entries don't need seqnum for any other IQ operation.

### Known Issues

- **Fence.I Category Bug**: `fence_i` is incorrectly categorized as `SYSTEM_PRIV` by `_determine_category()` due to the `IsNonSpeculative + IsSerializeAfter` check, instead of `SYSTEM_FENCE_I`. The `SYSTEM_FENCE_I` category exists in `InstructionCategory` and `_get_result_class()` but no instruction is ever assigned to it.

### Vector compute() Transformation (Round 4)

- **Vector Phase B compute()**: Vector instructions currently fall back to monolithic `execute()` because their `compute()` methods contain `xc.*` calls (`xc.get_vl()`, `xc.read_vec_element()`, `xc.write_vec_element()`, etc.). The ISA parser's `phased_code` generation only replaces `xc.isa.rv_type` — it doesn't handle vector-specific `xc.*` calls.

- **Parser-level mechanical transformation**: The `isa_parser.py`'s `phased_code` generation is extended with `_transform_vector_code()` that mechanically replaces vector `xc.*` calls with VecBits get/set and operand references:
  - `xc.get_vl()` → `operands.vl`
  - `xc.get_vtype()` → `operands.vtype`
  - `xc.get_int_reg(rs1)` → `operands.scalar_val`
  - `xc.read_vec_element(vs1, i, sew)` → `operands.vec_src_0.get_element(i, sew)`
  - `xc.read_vec_element(vs2, i, sew)` → `operands.vec_src_1.get_element(i, sew)`
  - `xc.read_vec_element(vs3, i, sew)` → `operands.vec_src_2.get_element(i, sew)`
  - `xc.read_vec_element(vd, i, sew)` (read-modify-write) → `operands.vec_src_0.get_element(i, sew)`
  - `xc.read_vec_element(0, i, 1)` (v0 mask) → `operands.v0.get_element(i, 1)`
  - `xc.write_vec_element(vd, i, sew, val)` → `result_vec.set_element(i, sew, val)`
  - `xc.set_int_reg(vd, val)` → `result_0 = val`
  - `xc.get_vreg(0)` → `operands.v0.value`

- **Vector memory ops (VleOp/VseOp)**: These compute effective addresses for each element in Phase B, while the actual memory access (read/write) happens in Phase C. The transformed compute() collects `eff_addrs`, `elem_sizes`, and `store_data` lists. Phase C writers iterate these lists to perform the actual memory operations.

- **Scalar-result vector ops (vmv.x.s, vcpop.m)**: These write to integer registers. The transformed compute() sets `result_0` instead of calling `xc.set_int_reg()`. Phase C writes `result_0` to the integer register file.

- **v0 mask register**: Added as `v0: VecBits` field to all vector operand dataclasses (VecAluVVOperands, VecAluVXOperands, VecMaskOperands, VecLsuUnitStrideLoadOperands, VecLsuUnitStrideStoreOperands). Phase A reads v0 alongside other vector registers.

- **VecBits in dataclasses**: All vector operand/result dataclasses changed from `list` to `VecBits` type: `vec_src_0`, `vec_src_1`, `vec_src` in Operands; `vec_result` in Results. The `VecBits.from_bytes()` method converts from the raw bytes returned by `xc.get_vec_reg()`. The `VecBits.value.to_bytes()` method converts back for `xc.set_vec_reg()`.

- **Template update**: All 7 vector instruction templates (VectorLoadDeclare, VectorStoreDeclare, VectorIntDeclare, VectorFloatDeclare, VectorReduceIntDeclare, VectorFloatMaskDeclare, VectorConfDeclare) updated to use `_result` + `phased_post_code` pattern with try/except fallback to original result construction.

- **Remaining fallback categories**: ~30 vector memory ops + ~10 scalar-result ops may still have issues if the transformation doesn't cover all edge cases. These fall back gracefully to monolithic `execute()` via the existing exception handler in `execute_phased()`.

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

### Known Issues

- **Fence.I Category Bug**: `fence_i` is incorrectly categorized as `SYSTEM_PRIV` by `_determine_category()` due to the `IsNonSpeculative + IsSerializeAfter` check, instead of `SYSTEM_FENCE_I`. The `SYSTEM_FENCE_I` category exists in `InstructionCategory` and `_get_result_class()` but no instruction is ever assigned to it.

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

### Key Types

- **ExecContext (xc)**: The execution context providing register read/write, memory access, and system state.
- **SandboxExecContext**: A wrapper ExecContext used in the old sandbox-based phased execution (deprecated in favor of true decomposition).
- **InstObjParams**: Generator-internal object capturing instruction metadata during ISA parsing.

### Decomposition Rules

- **ALU (RR/RI)**: Phase A reads source regs, Phase B computes result, Phase C writes dest reg.
- **Branch**: Phase A reads source regs + PC, Phase B evaluates condition + computes target, Phase C sets NPC.
- **Jump**: Phase A reads source reg + PC, Phase B computes target, Phase C sets NPC + writes link reg.
- **LSU (Load)**: Phase A reads base reg, Phase B computes EA, Phase B2 does mem_read(EA), Phase C writes loaded value to dest reg.
- **LSU (Store)**: Phase A reads base reg + source reg, Phase B computes EA + store data, Phase B2 does mem_write(EA, data), Phase C (no-op for stores).
- **CSR RMW**: Phase A reads old CSR value, Phase B computes new CSR value + result value, Phase C writes CSR + writes dest reg.
- **Atomic RMW**: Phase A reads base reg + source reg, Phase B computes EA, Phase B2 does mem_read(EA) + compute new value + mem_write(EA, new_val), Phase C writes dest reg.
- **System (ECALL etc.)**: Fully decomposed into read/compute/writeback phases.
- **Vector**: Fully decomposed into read/compute/writeback phases.

# ADR 0012: Pure compute() for All FU Ops, Trap at Commit

> **Status:** Accepted
> **Date:** 2026-06-26
> **Round:** 3
> **Resolves:** DynInst/ExecContext pass-through on fu_operand interface (ReadOperand H3, FUPool interface)

## Context

pyisa provides dual execution methods:
- `compute(operands)` — pure function, takes only source operand dataclasses, returns a Result dataclass. No `ExecContext`, no side effects.
- `execute(xc, trace_data)` — monolithic, takes `ExecContext` (which wraps CSR file, PC, memory, etc.), performs side effects directly.

Round 2 left 10 instruction categories in "monolithic fallback" mode (calling `execute(xc)`), requiring `DynInst` and `ExecContext` to be passed on the `fu_operand` interface from ReadOperand → FUPool. This is not HW-friendly: `DynInst` is a software abstraction (pointer to a heap-allocated C++ object), and `ExecContext` is a function-call interface with no RTL equivalent.

Investigation of all 10 categories found that 9 are pure-able:
- **CSR** — reads/writes CSR file: CSR read is pure (returns value); CSR write result can be returned in the Result dataclass (WriteBack writes it to the CSR file at Phase C).
- **FENCE** — no-op in the functional model (ordering enforced by LSQ/MemDepUnit).
- **ZCMP_MV** — register move (pure arithmetic).
- **PSEUDO_OP** — no-op or pure arithmetic.
- **VSETVL** — writes vl/vtype CSR: pure computation (configurable-register-file setup), result returned in Result dataclass.
- **AMO** — memory read-modify-write: LSQ handles Phase B2 memory access; FUPool computes the modify step purely.
- **LR/SC** — load-reserved/store-conditional: LSQ handles reservation; FUPool's compute() is pure.
- **ZCMP_STACK** — stack push/pop: LSQ handles memory; multi-register writeback handled by WriteBack.
- **VEC_*** — vector arithmetic: pure computation on vector operands.

Only **SYSTEM_PRIV** (ECALL/MRET/SRET/WFI/trap) truly requires `ExecContext` — it performs CSR writes, PC redirects, and privilege mode changes that are architectural state transitions, not data computations.

## Decision

**All FU operations use pure `compute(operands)`. No `DynInst` or `ExecContext` on the `fu_operand` interface.**

- The `fu_operand` interface carries: `{seqnum, tid, op_class, source_operands[MaxSrcRegs], dest_reg_ids[MaxDestRegs]}` — no `DynInst`, no `monolithic` flag.
- FUPool dispatches to pyisa's `compute(operands)` for all categories.
- For the 9 pure-able categories, side effects are handled by existing blocks:
  - CSR writes → Result dataclass carries CSR write info → WriteBack writes to CSR file at Phase C.
  - Memory side effects → LSQ handles Phase B2.
  - Multi-register writeback → WriteBack handles arrayed results.
- For **SYSTEM_PRIV** (trap): FUPool's `compute()` returns a `trap_detect` bit (set when the instruction is ECALL/MRET/SRET/WFI or causes an exception). WriteBack forwards `trap_detect` to IEWControl. Commit executes the actual trap via `ExecContext` (the only place `ExecContext` is used in the pipeline). This defers the architectural state transition to the in-order Commit stage, which is safe — traps are precise at Commit by definition.

## Alternatives Considered

1. **Keep monolithic fallback for all 10 categories:** Pass `DynInst`/`ExecContext` on `fu_operand`. Rejected — not HW-friendly, and 9/10 don't need it.

2. **Pure compute for 9 categories, monolithic for SYSTEM_PRIV only:** Pass `ExecContext` to FUPool only for SYSTEM_PRIV. Rejected — still requires `DynInst`/`xc` on the interface (just gated by a flag), and the FUPool would need an `ExecContext` reference for 1 category. The trap-at-Commit approach is cleaner.

3. **Pure compute for 9 categories, trap detected at IQ issue:** IQ checks op_class and refuses to issue SYSTEM_PRIV. Rejected — IQ doesn't have the instruction semantics to detect traps (e.g., illegal instruction, misaligned access). The FU must execute to detect the trap.

## Consequences

- **ReadOperand §1.3** (fu_operand interface): remove `DynInst` and `monolithic` fields.
- **FUPool §1.5** (compute interface): accept only source operands + op_class; dispatch to `compute()` for all categories.
- **FUPool §1.6** (fu_complete interface): add `trap_detect` bit to the completion payload.
- **WriteBack §1.7** (fu_complete consumer): forward `trap_detect` to IEWControl.
- **IEWControl**: forward `trap_detect` to Commit (via `iew_to_commit` backward bus).
- **Commit**: execute trap via `ExecContext` when `trap_detect` is set.
- **pyisa requirement spec** (separate task): document the `compute()` implementation for each of the 10 categories, including Result dataclass extensions for CSR writes and trap detection.
- The `ExecContext` is used only at Commit (for traps) and at Fetch (for instruction decode) — never in the out-of-order execute path.

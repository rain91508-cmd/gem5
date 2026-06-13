# ADR 0001: Three-Phase Execution Decomposition via Generator

## Status: Accepted

## Context

The pyisa-generated instruction classes have monolithic `execute(xc)` methods that interleave operand reads, computation, and result writes. This makes it impossible to map execution to hardware pipeline stages (read → compute → writeback) or to reason about computation in isolation.

The initial implementation used a `SandboxExecContext` wrapper that intercepted reads/writes during `execute()`, but this was a workaround — it still called the monolithic `execute()` and couldn't produce truly pure Phase B computation.

## Decision

Modify the pyisa generator to emit phased methods alongside `execute()`:

1. **Generator emits per-instruction `compute()` method** containing only the `%(code)s` template section (pure computation on pre-read values)
2. **Generator assigns `category` attribute** via the format function (BasicOp → INT_ALU_RR, IOp → INT_ALU_RI, Load → LSU_INT_LOAD, etc.)
3. **Central dispatcher** in `phase_executor.py` maps category → Phase A / Phase C functions (shared across instructions in same category)
4. **Per-category typed dataclasses** for operand and result passing between phases
5. **LSU instructions use 3 sub-phases**: B=compute(EA), B2=mem_access, C=writeback
6. **CSR and atomic RMW** are fully decomposed (not fallen back to execute())
7. **System and vector instructions** are fully decomposed
8. **Existing `execute()` is preserved** for backward compatibility

## Key Design Choices

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Phase B generation | Modify pyisa generator | Generator has full knowledge of instruction structure; `%(code)s` template section is already the compute body |
| Phase B I/O | Per-category dataclass | Type-safe, minimal, clear contract per category |
| Phase A I/O | Per-category dataclass | Same rationale as Phase B |
| Template strategy | New parallel templates | Additive, doesn't break existing code |
| Category assignment | From format function | Format already encodes operand structure naturally |
| Helpers in Phase B | Module-level imports | Already in scope in isa_header.py, no change needed |
| Phase B location | `inst.compute()` on each class | Each instruction has unique compute logic; method is natural OOP |
| Dispatch mechanism | Central dispatcher by category | Phase A/C shared per category; only Phase B is per-instruction |
| Method naming | Generic (read_operands, compute, write_results) | Category-typed operands/results make signature clear |
| Backward compat | Keep execute() | Non-phased execution still works |

## Consequences

- Generator must be modified to emit `compute()` and `category` for each instruction class
- ~44 operand dataclasses and ~44 result dataclasses needed
- Phase A and Phase C functions are shared per category (~26 Phase A + ~10 Phase C functions)
- The `SandboxExecContext` approach is deprecated but can remain as a fallback
- Both `execute()` and phased execution produce identical results for all instructions

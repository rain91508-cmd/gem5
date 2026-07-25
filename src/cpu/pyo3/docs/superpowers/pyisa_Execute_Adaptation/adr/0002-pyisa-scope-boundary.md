# ADR 0002: pyisa Scope Boundary — compute() Produces Only Source-Operand-Dependent Values

> **Status:** Accepted
> **Date:** 2026-06-26
> **Round:** 3 (pyisa FU integration grilling)
> **Related:** ADR 0012 (Pure compute, trap at Commit) — refines the trap_detect vs fault_detect distinction

## Context

The pyisa framework generates dual execution methods per instruction:
- `compute(operands)` — pure function, takes source operand dataclasses, returns a Result dataclass.
- `execute(xc, trace_data)` — monolithic, takes `ExecContext`, performs side effects directly.

ADR 0012 mandates that all FU operations use pure `compute()` — no `ExecContext` in the O3 execute path. But the scope of what `compute()` should produce was unclear. The gap analysis (`fu_cl_integration_gap_analysis.md`) identified 14 gaps between pyisa's current `compute()` implementation and what the FUPool CL model needs.

Key ambiguities:
1. Should `compute()` produce instruction-derived metadata (amo_op, csr_num, size) for downstream blocks, or should CL specs derive it?
2. Should `compute()` detect traps (ECALL/MRET) or just faults (misaligned, divide by zero)?
3. How should decoded metadata (immediates, operation type) be transported to downstream blocks?
4. How should FUPool dispatch to `compute()` — by op_class registry or by instruction object reference?

## Decision

**pyisa `compute()` produces ONLY info that depends on source operand values.** This is the bright-line scope boundary.

### Three-way classification

Every piece of instruction information falls into exactly one of three categories:

1. **Source-operand-dependent (pyisa `compute()` produces):**
   - Primary arithmetic results (EA, branch_taken, new_csr_val, vector results)
   - Operand-dependent fault detection (misaligned EA, divide by zero)
   - Computed side-effect values (new_npc for MRET, trap_cause for exceptions)

2. **Encoding-derivable (decode produces, on Instruction object):**
   - Operation type (amo_op from funct5, trap_type from opcode, is_lr/is_sc from opcode)
   - Immediate fields (csr_num from bits 31-20, fence_pred/succ from immediate)
   - Encoding-derived flags (csr_write_valid from opcode + rs1 field, size from funct3, sign_extend from funct3)

3. **Side effects (CL block specs implement, pyisa as reference):**
   - Memory access (AMO RMW, LR/SC reservation, load/store) → LSQ CL spec
   - CSR writes (writing new_csr_val to CSR file) → WriteBack CL spec
   - Trap execution (ECALL/MRET/SRET, privilege changes) → Commit CL spec
   - FENCE ordering enforcement → LSQ/MemDepUnit CL spec

### Integration mechanism

- **Instruction object reference on `fu_operand`:** The pyisa Instruction object (NOT DynInst) carries all decode-scope metadata + the `compute()` method. Each block inspects it for the fields it needs.
- **Dispatch:** FUPool calls `inst.compute(operands)` directly. No opClass→compute_func registry needed.
- **Result extraction:** Per-category `extract_results(result)` function maps Result dataclass fields → arrayed `fu_complete` Bits fields.
- **VecBits:** Vector operands use a new `VecBits` type backed by `int` (VLEN-wide bit-bundle with element-wise access).

### Bits wires vs Instruction object

**Bits wires carry ONLY:**
1. Actual data values (source operands read from regfile, result data computed by FU, computed signals like eff_addr/branch_taken/fault_detect)
2. Inter-block control signals (squash_boundary, scheduleNonSpec_seqnum, fu_or_lsq_done_idx, wakeup_dest_reg_flatIndex — control-plane, not instruction data)

**Instruction object carries ALL instruction metadata:** seqnum, tid, op_class, srcRegSpecs, destRegSpecs, imm, csr_num, amo_op, size, fence_pred/succ, csr_write_valid, compute() method, etc.

**No seqnum as Bits wire on instruction-data bundles** (fu_operand, fu_complete, iq_to_exec). The only seqnum Bits wires are control signals: `squash_boundary[tid]` (per-thread, IQ uses for issue-time check), `scheduleNonSpec_seqnum` (Commit→IQ to schedule a non-spec inst), `fu_or_lsq_done_idx` (FU/LSQ→IQ for instList release). **No `commit_seqnum[tid]` to IQ** — Commit operates on the ROB, not instList.

### IQ internal architecture (no CAM, lazy squash, unified instList)

- **No CAM**: `dependGraph[phys_reg_flatIndex]` (forwarding network) + `regScoreboard[phys_reg_flatIndex]` (per-reg ready bit) replace traditional CAM. Writeback directly looks up `dependGraph[dest_reg.flatIndex()]` — O(1) lookup, no associative search.
- **Age matrix**: N×N age matrix (per-cluster, updated at allocation) replaces seqnum-based age comparison for arbitration.
- **Distributed per-cluster** (ADR 0008): Each cluster's IQ has own dependGraph, regScoreboard, readyInsts, nonSpecInsts, instList, age matrix.
- **Unified instList (shared across threads)**: The instList is a single shared list per cluster IQ (NOT `instList[MaxThreads]`). It exists ONLY to support FU/LSQ execution — keeping instruction objects alive while they flow through the execute path. **Commit operates on the ROB (separate structure), not on instList.** No commit walk through instList.
- **Lazy squash (issue-time detection + FU bypass)**:
  - IQ stores `squash_boundary[tid]` (control signal). Does NOT walk all entries.
  - At issue time: reads `inst.tid` + `inst.seqNum` from Instruction object, compares against `squash_boundary[inst.tid]`. If squashed: issues with `bypass` flag.
  - FU bypass: squashed instructions skip `compute()`, but still send completion to WriteBack (with `squashed=true` flag).
  - WriteBack: squashed completions skip PhysRegFile write + Scoreboard + IEWControl signaling, but still call wakeDependents (propagate wakeup to dependents, who may also be squashed and bypassed).
- **seqnum usage in IQ**: Only for (1) issue-time squash check, (2) nonSpecInsts key. All read from Instruction object. No commit walk through instList (commit operates on ROB). No separate seqnum field in IQ entry.
- **nonSpecInsts**: Keyed by seqnum (read from Instruction object at insert). Only nonSpec entries have seqnum in this map.

### Instruction object storage and transport

The Instruction object is a Python reference that flows through pipeline registers in PyMTL3 CL simulation. In RTL, the decoded fields would be explicit bit bundles (micro-op fields).

**Lifecycle:**
```
Decode → instList (unified) + IQ entry → iq_to_exec reg → fu_operand → FUPool → fu_complete → WriteBack → FU/LSQ "done" signal → instList release → Python GC frees
```

**Object lifetime: Dispatch → FU/LSQ completion.** The instList exists ONLY to support FU/LSQ execution. Once FU/LSQ signals completion (or squashed bypass completion), the instList entry is released and the object is GC'd. **Commit operates on the ROB (separate structure)** — Commit-related info (seqnum, etc.) lives in the ROB, not in instList.

| Stage | Storage | Details |
|-------|---------|---------|
| Decode | Created from `machInst` | Instruction object with all decoded fields |
| Dispatch→IQ | `state_iq_entry[c][idx].inst` + `instList[entry]` (unified, shared across threads) | Object kept alive in unified instList while waiting for issue + execution |
| Issue | `iq_to_exec` pipeline register (IQ-owned, ADR 0011) | Carries Instruction object reference only (no Bits wires for metadata) |
| ReadOperand→FUPool | `fu_operand` combinational bundle | Same object reference + source operand data values (Bits wires) |
| FUPool compute | FU internal shift-register/latch | Reference used during `@update_once`. **Squashed bypass: skips compute, reads destRegSpecs only** |
| FUPool→WriteBack | `fu_complete` combinational bundle | Same object reference + result data (Bits wires) |
| WriteBack | `wb_inflight[seqnum].inst` | In-flight completion buffer. **Squashed: skips PhysRegFile write, still calls wakeDependents** |
| FU/LSQ done | `instList[entry]` release | FU or LSQ signals completion → IQ clears instList entry → reference dropped → Python GC frees |
| Commit | (ROB — separate structure, not instList) | Commit walks ROB, not instList. ROB carries commit-related info per-thread |

**Key invariants:**
1. **Read-only after creation** — decoded fields never mutated. Pipeline flags (`squashed`, `executed`) may be set.
2. **NOT DynInst** — no rename maps, no speculative state, no `ExecContext`, no `execute()`.
3. **Python identity preserved** through registered pipeline registers.
4. **Alive in instList only from Dispatch to FU/LSQ completion** — the IQ's unified instList keeps the object alive while it flows through the execute path. Released when FU/LSQ signals done (or squashed bypass done). **NOT held until Commit** — Commit operates on ROB separately.
5. **Unified across threads** — instList is a single shared list per cluster IQ (no `[tid]` indexing). Threads' instructions interleave in insertion order; per-thread separation is the ROB's job, not instList's.

### Fault vs Trap distinction

- **Fault:** Conditional on source operand values. `compute()` returns `fault_detect` + `fault_type`. Propagates FUPool → WriteBack → IEWControl → Commit.
- **Trap:** Unconditional, from decode. `compute()` does NOT detect traps. Commit executes the trap using `op_class` (trap_type from decode).
- This refines ADR 0012: `trap_detect` is replaced by `fault_detect` for operand-dependent faults; trap type comes from `op_class`.

**Amendment (2026-07-16):** The original plan for Commit to detect unconditional traps from `op_class` on the Instruction object cannot be implemented yet because:
1. The ROB head struct (`robhi` in `commit_rob_ifc.py`) does not carry `op_class` or an Instruction object reference.
2. CommitCL (`commit_cl.py`) only checks `robhi_fault.fault_valid` — there is no code path for op_class-based trap detection.
3. Adding `op_class` to `robhi` and plumbing it through Rename→Dispatch→IQ→ROB would be a multi-file change touching the entire rename-to-commit pipeline.

Until CommitCL gains `op_class` awareness, unconditional traps (ECALL, EBREAK, MRET, SRET, WFI, MNRET) propagate via the `fault_detect` wire path: the `SystemOp` ISA format sets both `trap_detect` (legacy) and `fault_detect=True, fault_type=trap_cause` on the Result. `_extract_system_priv()` forwards either `fault_detect` or `trap_detect` (fallback) to the FUPool completion bundle. This follows the existing FUPool → WriteBack → ROB → CommitCL fault path without architectural changes.

## Alternatives Considered

1. **pyisa produces all instruction-derived metadata (everything in Result):** Rejected — duplicates decode work and couples pyisa to downstream block needs. The Instruction object already carries decoded state.

2. **pyisa produces ONLY pure arithmetic results (no fault detection, no metadata):** Rejected — fault detection (misaligned EA, divide by zero) depends on source operand values, so it's legitimately pyisa's job per the principle. Pushing it to CL specs would duplicate instruction semantics.

3. **Standalone compute functions (no Instruction object):** Rejected — would require extracting all `self.*` accesses to explicit metadata parameters, a large refactoring with no clear benefit. The Instruction object is a natural closure over decoded state.

4. **opClass→compute_func registry:** Rejected — unnecessary when the Instruction object carries the `compute()` method. FUPool calls `inst.compute(operands)` directly.

## Consequences

### pyisa changes needed
- Refactor vsetvl `compute()` to remove `xc.*` calls (read from Operands, write to Result).
- Add VEC_* categories to `_PHASED_COMPATIBLE_CATEGORIES` after making their `compute()` pure.
- Replace vector `list` representation with `VecBits` type.
- Add `fault_detect` + `fault_type` fields to Result dataclasses for operand-dependent faults.
- Remove `trap_detect` from `SystemPrivResult` (trap is unconditional, from decode).
- Add per-category `extract_results(result)` functions.
- Add purity test infrastructure (verify no `xc.*` in `compute()`).
- Replace Phase C monolithic fallbacks for fence/fence_i/misc_stub with no-ops.

### CL spec changes needed
- **IQ:** Uses unified instList (not per-thread), no commit walk (ROB handles commit). FU/LSQ signals done via `fu_or_lsq_done_idx` to release instList entry.
- **ReadOperand:** `fu_operand` bundle carries pyisa Instruction object reference + source_operands + dest_reg_ids + op_class. Add CSR read port (reads CSR file using `inst.csr_num`).
- **FUPool:** Call `inst.compute(operands)` directly. Call per-category `extract_results()` to populate `fu_complete` fields. Add `fu_complete_fault_detect` + `fu_complete_fault_type` to the completion interface.
- **WriteBack:** Add `fu_complete_fault_detect` to the consumer interface. Forward to IEWControl. CSR write path uses `new_csr_val` from Result + `csr_num`/`csr_write_valid` from Instruction object.
- **LSQ:** AMO/LR/SC consume `eff_addr` from Result + `amo_op`/`is_lr`/`is_sc` from Instruction object. FENCE consumes `fence_pred/succ` from Instruction object.
- **Commit:** Trap execution uses `op_class` (trap_type from decode). Fault handling uses `fault_detect`/`fault_type` from compute().

### ADR 0012 refinement
ADR 0012 said "FUPool's `compute()` returns a `trap_detect` bit." This ADR refines: `trap_detect` is replaced by `fault_detect` (for operand-dependent faults). Traps (ECALL/MRET/SRET/WFI) are unconditional and detected at decode (op_class), not at compute().

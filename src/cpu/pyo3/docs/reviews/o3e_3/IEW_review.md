# IEW CL Block Spec Review

**Review date:** 2026-06-26
**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md`
**Reference specs:** gem5 IEW spec (`block_spec_gem5/IEW_Block_Spec.md`), O3_Execution_Spec, CONTEXT.md, ADR 0007 (IEW control/datapath split)
**Sibling specs checked:** Dispatch, IEWControl, ReadOperand, WriteBack (FUPool, LSQ referenced indirectly)
**Reference C++:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc`

---

## Overall Assessment

The IEW CL block spec is **well-structured as a control-plane overview** and correctly implements the ADR 0007 split: IEW is the parent control-plane block (Dispatch + IQ + IEWControl children), with datapath blocks (ReadOperand, FUPool, LSQ, WriteBack) as siblings rather than children. The spec correctly avoids owning datapath SRAMs, dependency graphs, or FU pipelines, and references child/sibling specs for leaf-level detail rather than duplicating it. The phased execution model (Phase A/B/B2/C) is accurately described at the overview level, and the critical wakeup-select critical path and squash latency are correctly captured.

However, there are **several medium and low-severity issues** related to: (1) legacy gem5 terminology leaking into the split architecture (references to `executeInsts()`, ambiguous `inst.execute(xc)` monolithic fallback wording), (2) a cross-spec signal inconsistency regarding `ic_squash` vs `bc_iew_squash` for Dispatch skid clear, (3) an incorrect formula for Execute stage latency in the pipeline decomposition table, (4) a missing/undocumented signal (`lsq_has_stores_to_wb` / `iew_has_stores_to_wb`), and (5) some redundancy with the parent O3_Execution_Spec.

**Verdict: Minor revision needed** — the architectural direction is correct and consistent with ADR 0007, but several terminology and cross-referencing issues should be fixed before the spec is considered final.

---

## Issues by Criterion

### Criterion 1: Coverage

Overall, the spec provides good overview-level coverage of the IEW control plane. Major gem5 functionality is either covered directly or referenced to child/sibling specs. The following gaps were identified:

#### 1.1 [LOW] `iew_has_stores_to_wb` to Commit not properly grounded in IEWControl's interface

**Location:** §3.4 line 198

Line 198 states: "It also drives the dedicated `iew_block`/`iew_unblock` wires to Rename and `iew_has_stores_to_wb` to Commit." This signal exists in the Commit spec (Commit_Block_Spec.md §1.7, line 143-147: `iew_has_stores_to_wb[MaxThreads]` — "IEW/LSQ has stores pending D-cache writeback. Dedicated point-to-point wire"), and LSQ produces `has_stores_to_wb[tid]` (LSQ_Block_Spec.md line 78). IEWControl uses `lsq_has_stores_to_wb[tid]` in its Active/Idle computation (IEWControl line 407).

However, IEWControl does **not** document `lsq_has_stores_to_wb` as a consumed status input in its §1.5 status-queries table (lines 70-85), and does not document `iew_has_stores_to_wb` as an output to Commit in its §1.1 `iew_to_commit` bundle. The signal exists in the cross-block wiring but is missing from IEWControl's interface documentation.

**Fix:** The IEWControl spec should add `lsq_has_stores_to_wb` to its §1.5 consumed-status table and clarify whether `iew_has_stores_to_wb` is a dedicated point-to-point wire (per Commit spec) or part of `iew_to_commit`. The IEW overview's reference at line 198 is correct as an overview statement; the gap is in IEWControl's interface tables.

#### 1.2 [LOW] Activity/wakeCPU and idle-transition logic coverage is minimal

**Location:** §5.2 Phase 6 line 291, referenced to IEWControl §3.10

The gem5 IEW maintains `activityThisCycle` and drives CPU wakeup/descheduling (iew.hh:213-216, iew.cc:wakeCPU). The CL spec references IEWControl §3.10 for Active/Idle transition, which covers the high-level logic. This is acceptable for an overview spec but is noted here as a coverage observation — no fix needed at the IEW level.

#### 1.3 [INFO] Deliberate deviations from gem5 are well-documented

The spec correctly notes several deliberate CL deviations:
- Phase C ordering `rf_write` before `wb_rob_update` (vs gem5's `wb_rob_update` before `rf_write`), per ADR 0001 — line 124-128
- Readiness-bypass only (no PhysRegFile value-bypass), per CONTEXT.md — line 131
- Unified retry mechanism (5 gem5 paths collapsed into 1 with `failure_type`), per ADR 0004 — §2.6
- Sticky+ack violation handshake, per ADR 0003 — line 142
- FUPool completion routing FUPool→WriteBack→IQ, per ADR 0009 — line 131
- Registered FU completion at N+opLatency (vs gem5 N+opLatency-1), per ADR 0002 — (in sibling specs)

These are all correctly referenced and no additional deviation documentation is needed at the IEW overview level.

---

### Criterion 2: Correctness

#### 2.1 [MEDIUM] Execute stage latency formula is incorrect in pipeline decomposition table

**Location:** §5.1 line 274

The pipeline stage decomposition table lists:

| Stage | Cycles | Function | Owner |
|-------|--------|----------|-------|
| **Execute** | `issueToExecuteDelay + RF_READ_LATENCY` | Phase B (FUPool compute) / Phase B2 (LSQ D-Cache) | FUPool + LSQ |

This formula is incorrect. `issueToExecuteDelay` is the **pipeline register depth** between Issue and Execute (the depth of `iq_to_exec`), not a latency of the Execute stage itself. `RF_READ_LATENCY` is the PhysRegFile read latency that occurs during Phase A (Issue stage), overlapping with `issueToExecuteDelay`. The Execute stage is where Phase B (compute) and Phase B2 (memory) occur, which take **variable** latency: `opLatency` cycles for ALU ops (per FUPool ADR 0002), `DCACHE_HIT_CYCLES` (or more for misses) for loads, etc.

The `issueToExecuteDelay + RF_READ_LATENCY` formula double-counts latency and misrepresents what the Execute stage does. With default values (`RF_READ_LATENCY=0`, `issueToExecuteDelay=1`), it gives 1 cycle, which happens to match single-cycle ALU ops, but it fails for multi-cycle ops and conceptually misidentifies what the column represents.

For comparison: ReadOperand §4.1 correctly decomposes timing as:
- Issue (Phase A entry): 1 cycle
- Phase A read: RF_READ_LATENCY (overlapped with issueToExecuteDelay pipeline)
- Execute (Phase A complete + handoff): issueToExecuteDelay after Issue
- Then Phase B takes opLatency cycles (in FUPool) before completion reaches WriteBack

**Fix:** Change the "Cycles" column for Execute to `variable (opLatency for FUPool; D-Cache latency for LSQ)` or similar. The pipeline register delay `issueToExecuteDelay` is the latency from Issue to Execute **entry**, not the Execute stage duration itself. Alternatively, restructure the table columns to distinguish "entry delay" (from previous stage) from "stage latency" (time spent in the stage).

#### 2.2 [LOW] Retry `defer` re-entry point uses legacy gem5 function name

**Location:** §2.6 line 164

The retry table lists for `defer`: "Re-entry point: `executeInsts()` direct re-entry". The function `executeInsts()` is the gem5 C++ method name (`iew.cc:1137`). In the CL split architecture per ADR 0007, there is no IEW-owned `executeInsts()`. IEWControl §3.5 correctly states the re-entry point as: "Direct re-entry into the execute datapath (next Execute cycle). Bypasses `scheduleReadyInsts` — re-enters the execute path (now FUPool/LSQ datapath) directly."

**Fix:** Change line 164 from "`executeInsts()` direct re-entry" to "FUPool/LSQ datapath direct re-entry (bypasses IQ scheduleReadyInsts)" to match IEWControl's correct description and avoid referencing a monolithic function that no longer exists in the split architecture.

#### 2.3 [LOW] Branch mispredict detection attribution is imprecise

**Location:** §2.5 line 141

Line 141 states: "Branch mispredict (WriteBack detects) → IEWControl.squashDueToBranch". While this is directionally correct (WriteBack aggregates mispredict signals and produces `wb_mispredict_valid` to IEWControl, per IEWControl §1.5), it omits that the actual branch computation occurs in FUPool Phase B and routes FUPool→WriteBack (ADR 0009). IEWControl §3.1 is more precise: "`wb_mispredict_valid[tid]` from WriteBack (which aggregates FUPool Phase B branch completions per ADR 0009)".

**Fix:** For clarity, change "Branch mispredict (WriteBack detects)" to "Branch mispredict (FUPool computes → WriteBack aggregates) → IEWControl.squashDueToBranch". This better reflects ADR 0009's routing.

---

### Criterion 3: Consistency

#### 3.1 [MEDIUM] Monolithic fallback wording is ambiguous about who calls `inst.execute(xc)`, conflicting with CONTEXT.md guidance

**Location:** §4.4 line 258, §6 line 342

CONTEXT.md explicitly states: "_Avoid_: 'IEW calls inst->execute()'". The CL phased architecture has FUPool call both `inst.compute()` (phased path, ADR 0006) and `inst.execute(xc)` (monolithic fallback path), with ReadOperand handing off with a `monolithic` flag indicating which path FUPool should take.

Line 258 states: "Instructions whose `compute()` is impure fall back to the monolithic `inst.execute(xc)` path". This is ambiguous — it does not specify that the fallback path is handled **inside FUPool** (with ReadOperand setting a monolithic handoff flag). A reader could interpret this as IEW itself calling `inst.execute(xc)`, which violates the CONTEXT.md guidance and the ADR 0007 split.

Line 342 similarly states: "`UsePhasedExecution` | `true` | Enable phased execution; incompatible categories fall back to monolithic `inst.execute(xc)`" — same ambiguity.

The phased path diagram in §4.1 (line 217) correctly shows `inst.compute()` in FUPool, and §4.2 correctly assigns Phase B ownership to FUPool. But §4.4's monolithic fallback description does not clarify FUPool's ownership of the fallback.

**Fix:** 
1. In §4.4 line 258, change "fall back to the monolithic `inst.execute(xc)` path" to "fall back to the monolithic `inst.execute(xc)` path inside FUPool (ReadOperand hands off with a `monolithic` flag; FUPool calls `inst.execute(xc)` instead of the pyisa `inst.compute()` dispatch)".
2. In §6 line 342, change the description to "Enable phased execution; incompatible categories use monolithic `inst.execute(xc)` inside FUPool (ReadOperand sets monolithic handoff flag)".

#### 3.2 [MEDIUM] Cross-spec inconsistency: `ic_squash` vs `bc_iew_squash` for Dispatch skid clear

**Location:** §2.5 line 147

Line 147 states: "bc_iew_squash → IEWControl → ic_squash broadcast → IQ.squash + LSQ.squash + FUPool.squash + **Dispatch.skidClear**".

This follows IEWControl's §1.3 and §3.3, which state that `ic_squash` broadcast drives "Dispatch clears skid + enters Squashing". However, Dispatch's own spec (§1.4 line 61) explicitly states:

> "Dispatch uses this [`ic_squash`] for sub-block synchronization; the time-critical skid-buffer clear and FSM `Squashing` transition are driven by `bc_iew_squash` (§1.5) to preserve original IEW dispatch timing."

And Dispatch §1.5 states that `bc_iew_squash` is consumed directly: "Squash request for IEW. Dispatch processes this directly: clears the skid buffer (one-cycle invalidate) and transitions `dispatchStatus[tid] → Squashing`."

So there is an inconsistency between IEWControl (which claims `ic_squash` drives Dispatch skid clear) and Dispatch (which claims `bc_iew_squash` drives skid clear, with `ic_squash` used only for "sub-block synchronization").

Functionally, since `ic_squash` is combinationally derived from `bc_iew_squash` in IEWControl's `on_commit_squash()`, the signals arrive in the same cycle and there is no functional bug. However, the specs contradict each other on which signal is the actual trigger, which could lead to incorrect wiring in an RTL implementation (e.g., if someone connects only `ic_squash` to Dispatch's skid-clear logic and doesn't connect `bc_iew_squash` directly).

**Fix:** This inconsistency needs resolution across specs. Two options:
- **Option A (IEWControl/IEW change):** Update IEW §2.5 and IEWControl §1.3/§3.3 to state that Dispatch skid clear is driven by `bc_iew_squash` directly (per Dispatch spec), not by `ic_squash`. IEW line 147 would become: "bc_iew_squash → IEWControl → ic_squash broadcast → IQ.squash + LSQ.squash + FUPool.squash + ReadOperand.squash + WriteBack.squash; Dispatch.skidClear driven directly by bc_iew_squash".
- **Option B (Dispatch change):** Update Dispatch §1.4 to say that `ic_squash` drives skid clear, removing the claim that `bc_iew_squash` does it directly. This would require verifying that `ic_squash` arrives at Dispatch with the same timing as `bc_iew_squash` (which it does, since it's combinationally derived in the same cycle).

Option A is preferred since Dispatch's current design preserves "original IEW dispatch timing" by having a direct wire from the backward bus, which avoids any combinational path through IEWControl for the time-critical skid-clear signal.

#### 3.3 [LOW] `ic_squash` signal name collision between `iew_to_commit` and sub-block broadcast

**Location:** §2.5 lines 140-147; IEWControl §1.1 line 27, §1.3 line 50

IEWControl uses the name `ic_squash` for two physically distinct signals:
1. `ic_squash[MaxThreads]` as part of the `iew_to_commit` registered output bundle (§1.1) — sent to Commit with 1-cycle delay
2. `ic_squash[MaxThreads]` as part of the `ic_*` combinational broadcast to sub-blocks (§1.3) — asserted when `bc_iew_squash` is received from Commit

While this works (they carry the same boolean value, just at different points in the pipeline), using the same name for a registered output and a combinational broadcast is confusing for readers and RTL implementers. The IEW overview propagates this ambiguity at lines 143 (`iew_to_commit: ic_squash=1`) and 147 (`ic_squash broadcast`).

This is primarily an IEWControl spec issue; the IEW overview accurately reflects IEWControl's naming. Flagging here for awareness.

**Fix:** (In IEWControl spec, not IEW) Consider renaming one of the signals for clarity, e.g., `ic_squash_to_commit` for the registered output and `ic_squash_broadcast` for the sub-block fanout.

#### 3.4 [LOW] Per-cycle phase ordering references monolithic `processFreeUnits`, `checkSignalsAndUpdate`, `dispatchInsts`, `writebackStores`, `scheduleNonSpec` as cross-block phases

**Location:** §5.2 lines 282-291

The per-cycle ordering lists:
- "FUPool.processFreeUnits" (Phase 2)
- "Dispatch.sortInsts" (Phase 2)
- "checkSignalsAndUpdate; dispatchInsts" (Phase 3)
- "LSQ.writebackStores; IQ/LSQ.commit; scheduleNonSpec" (Phase 5)

These function names (e.g., `processFreeUnits`, `checkSignalsAndUpdate`, `dispatchInsts`, `writebackStores`, `scheduleNonSpec`) are gem5 C++ method names. In the split architecture, each sibling block has its own phase ordering and `@update_once`/`@update_ff` structure. Using the monolithic function names at the IEW overview level is acceptable for conveying cross-block ordering, but the spec should note that these represent the cross-block ordering across sibling blocks, not functions called by IEW itself.

The spec does say "carried over from the monolithic spec; details in child specs" at line 279, which partially addresses this, but the phrasing could be clearer that these are logical cross-block phases, not IEW-owned method calls.

**Fix:** Add a brief note after line 279 clarifying that the phase names reference gem5's monolithic function names for traceability, but in the CL split each phase represents coordinated action across the relevant child/sibling blocks rather than a function call from IEW.

---

### Criterion 4: HW-Friendliness

The spec is generally HW-friendly. Specific observations:

#### 4.1 [GOOD] Readiness-bypass only (no value-bypass) correctly specified

Line 131 explicitly states: "Same-cycle wakeup (when `IQ_WAKE_SELECT_CYCLES = 1`) is via the Scoreboard's combinational `setReg` (readiness-bypass) — NOT via PhysRegFile value-bypass." This is consistent with CONTEXT.md and is the HW-friendly choice.

#### 4.2 [GOOD] Timing parameters are explicit

§5.3 wakeup-select critical path correctly describes 1-cycle vs 2-cycle (pipelined) options. §5.4 squash latency correctly identifies the 2-cycle redirect latency. Pipeline delay parameters (`issueToExecuteDelay`, `renameToIEWDelay`, `commitToIEWDelay`, `iewToCommitDelay`) are listed in §6 with correct defaults and descriptions.

#### 4.3 [GOOD] Unified retry mechanism is HW-friendly

The unified retry table (§2.6) with a `failure_type` field is more HW-friendly than gem5's 5 separate replay/retry paths. The sticky+ack violation handshake (ADR 0003, referenced at line 142) is correctly noted.

#### 4.4 [LOW] Phase ordering constraints are correct but could reference clock-edge semantics more explicitly

**Location:** §5.2 lines 294-301

The phase ordering constraints table correctly captures the essential ordering (Dispatch before Execute, Execute before Writeback, wakeDependents before scheduleReadyInsts). The pseudo-code uses `@update_ff` / `@update_once` CL conventions which are clear to CL modelers. No issues found.

---

### Criterion 5: Conciseness

#### 5.1 [LOW] §4.4 monolithic fallback category list duplicates O3_Execution_Spec

**Location:** §4.4 lines 256-260

§4.4 lists all categories that fall back to monolithic execution: "`CSR`, `SYSTEM_PRIV`, `SYSTEM_FENCE`, `SYSTEM_FENCE_I`, `LSU_ATOMIC`, `LSU_LR_SC`, `ZCMP_STACK`, `ZCMP_MV`, `PSEUDO_OP`, `SYSTEM_VSETVL`, `VEC_*`". This same categorization exists in O3_Execution_Spec.md §4.1-4.2 and is referenced by line 260. As an overview spec, IEW should avoid duplicating detailed category lists that belong in the parent spec or in FUPool/ReadOperand specs.

**Fix:** Replace the inline category list with a reference: "Instructions whose `compute()` is impure fall back to the monolithic `inst.execute(xc)` path inside FUPool (see [O3_Execution_Spec.md §4.2](O3_Execution_Spec.md) for the full category list)." Keep only the architectural notes about atomics and SC (lines 258b-260) since those have specific LSQ/WriteBack interactions worth mentioning at the IEW level.

#### 5.2 [GOOD] No legacy change history or review discussion embedded

The spec is clean with no inline review comments, change history, or "TODO" markers, which is appropriate for a specification document.

#### 5.3 [GOOD] Appropriate level of detail for an overview spec

The spec is 381 lines, which is appropriate for a parent/overview block spec. It references child and sibling specs for interface tables, state definitions, and pseudo-code rather than duplicating them. The data flow diagrams (§2.1-2.6) and phased execution architecture (§4.1) are useful overview content that belongs at this level.

#### 5.4 [LOW] §4.1 phased execution architecture diagram duplicates O3_Execution_Spec §3.3.1

**Location:** §4.1 lines 210-227

The ASCII art diagram in §4.1 is nearly identical to the diagram in O3_Execution_Spec.md §3.3.1 (lines 265-283). This is acceptable for readability (each spec should be self-contained), but noted as minor redundancy. No fix required.

---

## Summary of Issues by Severity

| # | Severity | Criterion | Location | Description |
|---|----------|-----------|----------|-------------|
| 2.1 | **MEDIUM** | Correctness | §5.1 line 274 | Execute stage latency formula `issueToExecuteDelay + RF_READ_LATENCY` is wrong; should be variable (opLatency/D-Cache latency) |
| 3.1 | **MEDIUM** | Consistency | §4.4 line 258, §6 line 342 | Monolithic fallback wording ambiguous about FUPool ownership of `inst.execute(xc)`; conflicts with CONTEXT.md "avoid IEW calls inst.execute()" |
| 3.2 | **MEDIUM** | Consistency | §2.5 line 147 | `ic_squash` vs `bc_iew_squash` for Dispatch.skidClear contradicts Dispatch spec |
| 1.1 | LOW | Coverage | §3.4 line 198 | `iew_has_stores_to_wb` referenced but IEWControl missing it from interface tables |
| 2.2 | LOW | Correctness | §2.6 line 164 | `defer` re-entry uses legacy `executeInsts()` name |
| 2.3 | LOW | Correctness | §2.5 line 141 | "WriteBack detects" mispredict is imprecise; should note FUPool computes → WriteBack aggregates |
| 3.3 | LOW | Consistency | §2.5 lines 140-147 | `ic_squash` name collision between registered Commit output and combinational sub-block broadcast (IEWControl issue) |
| 3.4 | LOW | Consistency | §5.2 lines 282-291 | Per-cycle phases use monolithic function names without clarifying they're cross-block phases |
| 5.1 | LOW | Conciseness | §4.4 lines 256-260 | Monolithic category list duplicates O3_Execution_Spec |

---

## Positive Observations

1. **ADR 0007 compliance is excellent**: The hierarchy in §1.2 correctly shows datapath blocks as siblings, §1.1 explicitly states IEW does NOT own datapath, and the spec consistently references child/sibling specs for leaf detail.
2. **Phased execution model correctly assigned**: Phase A→ReadOperand, Phase B→FUPool, Phase B2→LSQ, Phase C→WriteBack. No IEW-level `inst->execute()` call in the phased path.
3. **Canonical Phase C ordering is correct**: `wakeDependents → setReg → rf_write → wb_rob_update` matches ADR 0001 and WriteBack §3.2.
4. **Squash priority correctly specified**: Memory violation > branch mispredict > older-seqNum-wins (line 150), matching gem5 and IEWControl §3.2.
5. **FUPool→WriteBack→IQ routing correctly noted** (line 131, ADR 0009).
6. **Wakeup-select critical path** (§5.3) and **squash latency** (§5.4) are accurately described with appropriate HW timing.
7. **Cross-references are comprehensive**: Every data/control flow section references the relevant child/sibling spec section numbers.

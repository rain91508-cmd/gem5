# IEW CL Block Spec — Detailed Review

**File under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md` (875 lines)
**References:**
- gem5 spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_gem5/IEW_Block_Spec.md`
- Upper-level spec: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
- C++ source: `/home/cp/gem5/src/cpu/o3/iew.hh`, `/home/cp/gem5/src/cpu/o3/iew.cc`

---

## Summary Table of Issues

| ID | Severity | Category | Location (CL Spec) | Description |
|----|----------|----------|---------------------|-------------|
| C1 | **Critical** | Correctness | §3.5, line 461 | `rf_write` only writes `destRegs[0]`; multi-dest instructions lose results |
| C2 | **Critical** | Correctness | §3.4, lines 412-425 | Successful non-SC stores/atomics not marked `setExecuted()` before `instToCommit()` |
| C3 | **Critical** | Correctness | §3.4, lines 388-425 | `setExecuted()` missing for successful non-memory instructions (phased and fallback paths) |
| C4 | **Critical** | Correctness | §3.5, line 467 | `wb_rob_update_set_can_commit` not asserted for completed instructions |
| C5 | **Major** | Correctness | §3.4, line 382 | Pre-execution fault condition incorrectly includes atomics/SCs (`not IsLoad and not IsStore` matches atomics) |
| C6 | **Major** | Correctness | §3.4, lines 404-405 | `forwardOldRegs()` called unconditionally for all instructions; should be non-memory only (LSQ handles memory) |
| C7 | **Major** | Correctness | §3.5 filter + §3.4 line 374 | Squashed instructions: missing `setCanCommit()` at execute and missing `wb_rob_update_set_completed` at writeback |
| C8 | **Major** | Consistency | §3.8, line 527 | Strictly-ordered load trigger (iew.cc:1505) labeled as `reschedule` but C++ calls `replayMemInst` |
| V1 | **Major** | Coverage | §1 (Interfaces) | Missing `mdu_violation_valid` signal to MemDepUnit (referenced at §5.3 line 727) |
| V2 | **Major** | Coverage | §1.7-1.9 | Missing explicit `iq_to_exec` pipeline register interface (`ie_valid`, `ie_insts`, `ie_size`) |
| V3 | **Major** | Coverage | §4.2 Phase 4 | Missing post-`executeInsts()` `wbNumInst` reset for async writeback slot allocation (C++ line 1375) |
| V4 | **Minor** | Coverage | §1.7 → IQ | Missing `bc_serialize_after_active` routing to IQ (signal defined in §1.6 line 96 but not in IQ interface) |
| V5 | **Minor** | Coverage | §2 | `wbStatus` from C++ not mentioned (vestigial, but should note deliberate omission) |
| N1 | **Minor** | Consistency | §3.1, line 276 | NOP `wb_rob_update_set_completed = 1` contradicts Rename-driven flags approach (Approach A) |
| N2 | **Minor** | Consistency | §4.2 Phase 1 line 574 | `LSQ.tick()` marked `@update_ff` but tick housekeeping is `@update_once` activity |
| N3 | **Minor** | Consistency | §4.2 Phase 5 | Missing guard conditions for commit-driven updates (`doneSeqNum != 0 && !squash && !robSquashing`) |
| N4 | **Minor** | Consistency | §2.4 line 234 vs §3.5 | `pinnedWritesToComplete` is per-instruction in CL spec but per-physical-register in gem5 |
| H1 | **Minor** | Hardware | §1.3 line 39 vs line 55 | `wb_rf_write` labeled "Combinational" but note says writes are registered; clarify interface semantics |
| H2 | **Minor** | Hardware | §2.3 | Async writeback arbitration not specified (synchronous vs async port conflict on pending WB queue) |
| X1 | **Minor** | Conciseness | §1.10 line 165 | Change-history comment ("The IEW summary previously omitted...") should be removed |
| X2 | **Minor** | Conciseness | §4.8 line 677 | Change-history comment about `lsq_store_violation` being previously one-shot should be removed |
| X3 | **Minor** | Conciseness | §1.7 line 123 | Design-note comment ("Resolves the scalar/per-thread inconsistency...") is change history |
| X4 | **Minor** | Conciseness | §1.8 line 137 | `iq_wake_count` is debug/observability only; consider removing from CL spec |

---

## 1. Coverage

### 1.1 Interfaces Covered

The CL spec provides comprehensive interface definitions for all major IEW ports:

| Interface | Section | Status |
|-----------|---------|--------|
| `rename_to_iew` | §1.1 | Covered |
| `iew_to_commit` (squash only) | §1.2 | Covered (instruction bundle removed per deviation) |
| `wb_rf_write` | §1.3 | Covered |
| `wb_sb_req` | §1.4 | Covered |
| `lsq_dcache_req` | §1.5 | Cross-referenced |
| Backward control bus | §1.6 | Covered |
| IEW→IQ | §1.7 | Covered |
| IQ→IEW | §1.8 | Covered |
| IQ→FUPool | §1.9 | Cross-referenced |
| IEW→LSQ | §1.10 | Covered |
| `wb_rob_update` | §1.11 | Covered |

### 1.2 Missing Items

**V1 — Missing `mdu_violation_valid` interface signal (Major):**
Line 727 in §5.3 states: "mdu_violation_valid (parallel side-channel to MemDepUnit for StoreSet training)" but this signal is not defined anywhere in §1 (Interfaces). When a memory ordering violation is detected, the MemDepUnit must be notified to train its StoreSet predictor (SSIT/LFST update). This is a functional signal required for correct memory dependence prediction behavior. It should be added to §1.7 (IEW→IQ) or as a dedicated IEW→MemDepUnit interface since MemDepUnit is a child sub-block of IQ.

**V2 — Missing `iq_to_exec` pipeline register interface (Major):**
§3.3 states "Forward `iq_issue_*` to the `iq_to_exec` pipeline register (registered, `issueToExecuteDelay` cycles)" and §4.1 mentions this register, but the explicit signals (`ie_valid[MaxWidth]`, `ie_insts[MaxWidth]`, `ie_size`) are not defined in §1.7-1.9. The gem5 spec defines these in §3.1.8. The CL spec should add this interface definition.

**V3 — Missing post-`executeInsts()` `wbNumInst` reset (Major):**
C++ iew.cc line 1375 resets `wbNumInst = 0` at the END of `executeInsts()` (after processing all synchronous instructions) so that asynchronous `LdWritebackEvent`s can allocate slots starting from 0. The CL spec §4.2 Phase 1 resets `wbCycle/wbNumInst` at tick start but doesn't show the post-execute reset. While the CL spec replaces the TimeBuffer-indexed model with a FIFO pending WB queue (§2.3), the boundary between synchronous and asynchronous writeback slot allocation still requires a reset point. If the FIFO uses a simple `push()` interface rather than indexed slot allocation, this may be implicit, but the spec should clarify how async events interact with the FIFO write pointer.

**V4 — Missing `bc_serialize_after_active` routing to IQ (Minor):**
§1.6 line 96 defines `bc_serialize_after_active[MaxThreads]` as a Commit→IEW signal indicating a SerializeAfter is in flight. The IQ must receive this to stall younger instructions from issuing (as noted in O3_Execution_Spec.md §3.2 Select conditions), but §1.7 (IEW→IQ) doesn't include a corresponding signal. The spec should either add this signal to §1.7 or note that IEW directly gates `iq_issue_valid` based on this condition.

**V5 — `wbStatus` not mentioned (Minor):**
C++ declares `wbStatus` (iew.hh:103) as a `StageStatus` but it is never modified or checked in iew.cc (only initialized to Idle). The CL spec correctly omits it but should note this vestigial state is intentionally excluded.

### 1.3 Functionality Covered

All major functional areas are covered:
- Dispatch routing (§3.1) with correct instruction-type routing table
- Skid buffer push/pop (§3.2)
- Issue orchestration (§3.3, delegated to IQ)
- Execute/phased execution (§3.4)
- Writeback coordination (§3.5)
- Squash handling (§3.6)
- Drain (§3.7)
- Memory replay/retry (§3.8, unified per ADR 0004)
- Store conditional flow (§3.9)

### 1.4 State Elements

The CL spec clearly lists all state elements in §2:
- Per-thread dispatch state (§2.1)
- Skid buffer (§2.2)
- Writeback pending queue (§2.3)
- Per-instruction in-flight tracking (§2.4)
- Cross-phase tick state (§2.5)

---

## 2. Correctness

### 2.1 Critical Errors

**C1 — `rf_write` only writes `destRegs[0]` (Critical, line 461):**

§3.5 line 461 shows:
```python
rf_write_phys_reg  = inst.destRegs[0]
rf_write_data      = inst.result
```

This hardcodes only the first destination register. Instructions with multiple destination registers (e.g., AMOs returning both the old memory value to a dest reg, branch-with-link writing both PC+imm to a link register and new NPC, vector instructions, ZCMP multi-register ops) will not have all their results written to the PhysRegFile. The Scoreboard update correctly iterates over all dest registers (lines 454-457), but the PhysRegFile write only handles `destRegs[0]`. The fix must iterate all dest registers in the `rf_write_*` generation, matching the Scoreboard loop.

Note: The `wb_rob_update_result` at line 179 is defined as `[MaxWidth][MaxDestRegs]` (arrayed per dest), which is correct for ROB updates, but the RF write path is missing the per-dest iteration.

**C2 — Successful non-SC stores/atomics not marked `setExecuted()` (Critical, lines 412-425):**

The CL spec §3.4 lines 412-416 shows:
```python
if (inst.IsStore or inst.IsAtomic) and not inst.IsStoreConditional:
    if inst.fault != NoFault or not inst.readPredicate():
        inst.setExecuted()
        instToCommit(inst)
        continue
```

This only calls `setExecuted()` for faulting/false-predicate non-SC stores/atomics. In C++ (iew.cc:1242-1251), the condition is:
```cpp
if (fault != NoFault || !inst->readPredicate() || !inst->isStoreConditional()) {
    inst->setExecuted();
    instToCommit(inst);
}
```

The third term `!inst->isStoreConditional()` means ALL non-SC stores (including successful regular stores and successful atomics) are marked `setExecuted()` and sent to `instToCommit` immediately after `executeStore()`. Regular stores complete their address computation at execute time and are sent to commit to wait for the D-cache writeback trigger. Without this, successful regular stores fall through to line 425 `instToCommit(inst)` WITHOUT `setExecuted()` being called, meaning they reach writeback not marked executed and are filtered out by the writeback filter (§3.5, `!inst.isExecuted()` → Skip), causing them to never complete and deadlocking the pipeline.

The fix: change the condition to match C++ semantics — all non-SC stores/atomics (not just faulting ones) must call `setExecuted()` and `instToCommit()`.

**C3 — `setExecuted()` missing for successful non-memory instructions (Critical, lines 388-425):**

In the phased execution path (lines 388-398) and the fallback path (line 399), `setExecuted()` is never called for successfully completing non-memory instructions. In C++ (iew.cc:1270-1273), for non-memory instructions:
```cpp
if (inst->getFault() == NoFault) {
    inst->execute();
    if (!inst->readPredicate())
        inst->forwardOldRegs();
}
inst->setExecuted();   // <-- always called
instToCommit(inst);    // <-- always called
```

The CL spec calls `setExecuted()` only for:
- Squashed instructions (line 374, via `mark_issued_executed`)
- Pre-execution fault non-memory (line 383)
- Faulting/false-predicate stores (line 414)

It is missing for:
- Successful non-memory phased instructions
- Successful non-memory fallback instructions
- Successful non-SC stores/atomics (see C2)

Without `setExecuted()`, instructions are filtered out by the writeback filter and never update the ROB, causing deadlock. The fix: add `setExecuted()` calls after successful completion for all instruction types that are synchronously completed (non-memory, non-SC stores/atomics).

**C4 — `wb_rob_update_set_can_commit` not asserted for completed instructions (Critical, line 467):**

§1.11 line 182 defines `wb_rob_update_set_can_commit[MaxWidth]` as a ROB update signal, and §3.5 line 467 asserts `wb_rob_update_set_completed = 1` but does NOT assert `wb_rob_update_set_can_commit = 1`. In gem5, Commit calls `setCanCommit()` on instructions delivered via the `IEWStruct` instruction bundle (which the CL spec omits per its deviation). In the CL model, completed instructions need `wb_rob_update_set_can_commit = 1` to signal the ROB that the instruction has completed execution and is commit-eligible. Without this, Commit will not know instructions are ready and will deadlock.

Note: Non-speculative instructions (atomics, SCs, barriers, non-spec non-mem) have `setCanCommit` set at dispatch via Rename→ROB `rob_insert_set_can_commit` (per gem5 spec §2.1 Approach A), and NOPs via `rob_insert_set_executed`. But regular (speculative) instructions require writeback-time `set_can_commit` to mark them commit-eligible after execution completes.

The fix: add `wb_rob_update_set_can_commit = 1` alongside `wb_rob_update_set_completed = 1` for successfully completing instructions.

### 2.2 Major Errors

**C5 — Pre-execution fault condition incorrectly includes atomics/SCs (Major, line 382):**

Line 382:
```python
if inst.fault != NoFault and not inst.IsLoad and not inst.IsStore:
```

This condition is meant to match the C++ non-memory branch (iew.cc:1261-1273), which skips `execute()` for non-memory instructions with pre-existing faults to preserve the fault. However, `not inst.IsLoad and not inst.IsStore` evaluates to TRUE for atomics and store-conditionals (since `IsAtomic` and `IsStoreConditional` are separate flags from `IsLoad`/`IsStore`). Atomics/SCs are memory references that go through `executeStore()` and should not take this early skip path. In C++, the pre-execution fault skip is inside the `else { // non-memory }` branch, so it never applies to `IsMemRef()` instructions (which includes IsAtomic, IsStoreConditional).

The fix: change the condition to check for non-memory-reference instructions: `not inst.isMemRef()` or equivalently `not (inst.IsLoad or inst.IsStore or inst.IsAtomic or inst.IsStoreConditional)`.

**C6 — `forwardOldRegs()` called unconditionally for all instructions (Major, lines 404-405):**

Lines 404-405 show:
```python
if not inst.readPredicate():
    inst.forwardOldRegs()
```

This is placed AFTER the phased/fallback if-else, applying to ALL instructions including loads, stores, and atomics. In C++:
- Non-memory instructions: `forwardOldRegs()` called after `execute()` in the non-memory branch (iew.cc:1267-1268)
- Memory instructions: `forwardOldRegs()` called INSIDE `executeLoad()`/`executeStore()` (lsq_unit.cc:648-654, 700-703), which also suppresses the memory access

Calling `forwardOldRegs()` at the IEW level for memory instructions in addition to the LSQ-internal call would double-restore old registers and, more importantly, the LSQ needs to know about predicate-false BEFORE attempting the memory access (to avoid sending a D-cache request). In the CL phased model, if `forwardOldRegs()` is called after `lsq_execute()` (Phase B2) has already been called, the memory access was already attempted, which is incorrect.

The fix: move the `forwardOldRegs()` call into the non-memory path (for both phased and fallback non-memory instructions), and ensure the LSQ handles it internally for memory instructions (as in gem5). This also means predicate-false loads/stores should NOT call `lsq_execute()` — they should skip memory access and complete early, similar to the fault case.

**C7 — Squashed instructions missing `setCanCommit()` and ROB completion update (Major, line 374 + §3.5):**

In C++, squashed instructions at execute (iew.cc:1165-1176) call BOTH `setExecuted()` AND `setCanCommit()`. The CL spec line 374 only marks executed via `mark_issued_executed(inst)`, missing `setCanCommit()`. Additionally, the writeback filter (§3.5) skips squashed instructions entirely (`continue`), meaning they don't generate `wb_rob_update_set_completed`. In gem5, squashed instructions are delivered to Commit via the instruction bundle so Commit can retire them. In the CL model without the bundle, squashed instructions need a ROB update to mark them completed so the ROB doesn't wait forever.

This may be mitigated by the ROB squash walk (which force-completes younger entries during squash), but the spec should clarify how squashed instructions reaching writeback are handled. The safest fix: for squashed instructions in writeback, assert `wb_rob_update_set_completed = 1` (they are squashed, so register file/scoreboard updates are correctly skipped, but the ROB must be informed).

### 2.3 Correctness Observations (Non-Blocking)

- **Squash overwrite priority (line 487):** The spec correctly states memory violation > branch mispredict, with violation using non-strict comparison (`<=`) and branch using strict (`<`). The CL code calls `squashDueToBranch` before `squashDueToMemOrder` (lines 419-423), which is correct because the violation's `<=` overwrites the branch's entry when seqNums tie.
- **NOP handling (line 263):** NOPs correctly bypass IQ/LSQ insertion. The note about `recordProducer` being a no-op is accurate (loop body over zero dest registers).
- **Store conditional exception (line 428):** Correctly notes SCs defer `setExecuted()` to store writeback.
- **Software prefetch fault suppression (lines 394-395):** Correctly clears faults for prefetch instructions after load execute.
- **Memory violation sticky+ack handshake (§1.10):** The ADR 0003 adaptation (sticky+ack instead of atomic read+clear) is a good HW-friendly change that prevents signal races.

---

## 3. Consistency

### 3.1 Internal Consistency

**N1 — NOP `wb_rob_update_set_completed` vs Rename-driven flags (Minor, line 276):**

Line 263 says NOPs bypass IQ/LSQ, and line 276 says `wb_rob_update_set_completed = 1  # via rob_insert_set_executed at Rename`. The comment says it's done via Rename (Approach A from gem5 spec §2.1), but line 276 explicitly asserts `wb_rob_update_set_completed = 1`, which would be the writeback path. If Rename handles NOP flags at insert time (Approach A), then `wb_rob_update` should NOT be asserted. This is an internal contradiction — either remove the wb_rob_update assertion (Approach A) or remove the Rename comment (Approach B).

**N2 — `LSQ.tick()` marked `@update_ff` (Minor, line 574):**

§4.2 Phase 1 lists `LSQ.tick() housekeeping` under `@update_ff`, but `@update_ff` cannot contain interface calls per the convention stated at line 568 ("No interface calls inside `@update_ff`"). `LSQ.tick()` in C++ processes free units, completion events, etc. — this is `@update_once` (combinational) activity. Marking it `@update_ff` is inconsistent with the stated convention and could lead to incorrect scheduling of LSQ-side effects.

**N3 — Missing guard conditions in Phase 5 (Minor, §4.2):**

Phase 5 shows commit-driven updates unconditionally, but C++ (iew.cc:1492-1494) guards commit operations with:
```cpp
if (fromCommit->commitInfo[tid].doneSeqNum != 0 &&
    !fromCommit->commitInfo[tid].squash &&
    !fromCommit->commitInfo[tid].robSquashing) {
    commitStores, commitLoads, instQueue.commit...
}
```
And non-spec scheduling is guarded by `if (fromCommit->commitInfo[tid].nonSpecSeqNum != 0)` (iew.cc:1503). The CL spec doesn't show these guards, which could lead to committing with `doneSeqNum = 0` (committing nothing) or scheduling during squash.

**N4 — `pinnedWritesToComplete` per-instruction vs per-register (Minor, line 234 vs §3.5):**

The CL spec defines `pinnedWritesToComplete[seqNum]` as a per-instruction counter (line 234), decrementing once per writeback call (line 451). In gem5, `getNumPinnedWritesToComplete()` is a per-`PhysRegId` counter (on the physical register), and the check is done independently per destination register (iew.cc:1414). For RISC-V, where most instructions have at most 1-2 dest registers that complete simultaneously, the per-instruction model works if all dest registers of an instruction write back in the same cycle. However, microcoded instructions or partial-write micro-ops could write dests across multiple cycles, breaking the per-instance model. The spec should either note this limitation (sufficient for in-order RISC-V pipeline) or change to per-dest-register tracking.

### 3.2 Consistency with O3_Execution_Spec.md

The CL spec is largely consistent with the upper-level spec:

- **Phased execution model (§3.4)**: Aligns with O3_Execution_Spec §3.3.1-3.3.3 and §4.1-4.2 (compatible/incompatible categories correctly listed at lines 430).
- **Phase ordering (wakeDependents → setReg → rf_write → wb_rob_update)**: Matches O3_Execution_Spec §3.4 canonical ordering.
- **Block hierarchy (§1.2 diagram)**: Matches O3_Execution_Spec §1.2.
- **Scoreboard lifecycle (§1.4)**: Matches O3_Execution_Spec §3.5.
- **Writeback filter conditions (§3.5)**: Consistent with the fault/squash/executed checks described in the upper-level spec.

**N8 — Strictly-ordered load replay path labeling (Major, line 527):**

§3.8 line 527 labels the strictly-ordered load trigger (citing `iew.cc:1505`) as failure_type `reschedule`, which re-enters via `scheduleReadyInsts()`. In C++ iew.cc:1505-1508:
```cpp
if (fromCommit->commitInfo[tid].strictlyOrdered) {
    instQueue.replayMemInst(
        fromCommit->commitInfo[tid].strictlyOrderedLoad);
```
This calls `replayMemInst`, not `rescheduleMemInst`. The distinction in gem5 is:
- `rescheduleMemInst`: resets translation state, calls `memDepUnit.reschedule()` (for loads that weren't at head or had forwarding mismatches)
- `replayMemInst`: calls `memDepUnit.replay()` (for loads waiting for ordering constraint release or forwarding stall wakeup)

In the CL unified model, both re-enter at `scheduleReadyInsts()`, so functionally the distinction is collapsed. However, the C++ citation and failure_type label are inaccurate. The Commit-triggered strictly-ordered replay uses `replayMemInst` (not `rescheduleMemInst`).

---

## 4. Hardware-Friendliness

### 4.1 Positive Design Choices

- **Registered pipeline registers (§4.7):** Forward pipeline registers (`ri_*`, `ie_*`, `ic_*`) are registered; combinational control signals are clearly identified.
- **Bounded structures:** Skid buffer depth is bounded at `(renameToIEWDelay+1) × renameWidth`; pending WB queue depth is bounded at `PendingWBQueueDepth`.
- **Sticky violation+ack handshake (§1.10):** Explicit handshake prevents signal-race bugs that exist in gem5's atomic read+clear model.
- **Wakeup-select critical path parameterized (§4.4):** `IQ_WAKE_SELECT_CYCLES` allows timing-vs-IPC tradeoff.
- **No combinational value bypass (§1.3 note):** PhysRegFile does not provide same-cycle write→read value bypass, relying instead on readiness-bypass via Scoreboard. This is a realistic SRAM design choice.
- **FSM is cleanly defined (§6):** 5-state dispatch FSM with explicit transitions; no combinational loops through the FSM.
- **CL modeling conventions (§7.2):** Clear mapping of each state element to `@update_ff` or `@update_once`.

### 4.2 Issues

**H1 — `wb_rf_write` timing label contradiction (Minor, line 39 vs line 55):**

§1.3 labels `wb_rf_write` as "Combinational, writeback cycle" (line 39), but line 55 states "PhysRegFile writes are registered, visible only next cycle." These are not strictly contradictory (IEW drives request combinatorially; PhysRegFile registers the write internally), but the interface timing should be clarified: from IEW's perspective, write_req/write_data/write_phys_reg are combinationally derived from writeback-stage inputs and are captured by the PhysRegFile at the clock edge. The "Registered" vs "Combinational" label in the interface title (§1.3) should clearly state the driving direction (combinational output from IEW, registered input to PhysRegFile).

**H2 — Async writeback arbitration underspecified (Minor, §2.3):**

The pending WB queue (§2.3) accepts entries from both synchronous `instToCommit()` (called from `executeInsts()`, Phase 4) and async `LdWritebackEvent`s (from D-cache response, any cycle). The spec says "Full → Execute stalls; No new instToCommit accepted until writebackInsts drains entries" but doesn't specify arbitration between synchronous and asynchronous write sources when the queue has partial free entries. A hardware implementation needs an arbiter (or fixed priority: async first to prevent D-cache response backup) when both synchronous and async writebacks arrive in the same cycle. The spec should note this arbitration requirement.

### 4.3 Combinational Loop Analysis

No combinational loops are evident in the design:
- Dispatch checks IQ/LSQ full BEFORE inserting (check-before-insert), avoiding the ack-after-insert loop.
- Wakeup→select is within IQ (child block), parameterized to 1 or 2 cycles.
- Backward pressure signals (`iew_block`, `iew_unblock`, `bc_*_free_entries`) are status broadcasts, not back-pressure combinational loops that would oscillate.
- The `updatedQueues` flag (§2.5) gates free-entry broadcast in Phase 5 after all queue modifications are done in Phase 3-4, preventing same-cycle feedback.

---

## 5. Conciseness

### 5.1 Strengths

- The spec is well-structured with clear sections (Interfaces → Data Structures → Functionalities → Timing → Data Flows → FSM → Parameters).
- The unified memory replay model (§3.8, ADR 0004) cleanly collapses 5 gem5 C++ event-schedule paths into one mechanism with a failure-type field, with a clear table explaining each type.
- The SC flow (§3.9) is clearly presented as a 5-step table with C++ evidence.
- Design parameters (§7) are comprehensive with recommended defaults.
- The phased execution model (§3.4) is well-explained with pipeline diagrams.

### 5.2 Issues

**X1 — Change-history comment in interface spec (Minor, line 165):**

Line 165: "The IEW summary previously omitted the `DTLB_HIT_CYCLES` component." This is a change-history comment that should be in commit messages or PR descriptions, not in the CL specification itself.

**X2 — Change-history comment in timing section (Minor, line 677):**

Line 677: "This section used to list `lsq_store_violation` as one-shot; that was the gem5 C++ model (`getMemDepViolator` atomic read+clear) and has been replaced by the HW-friendly sticky+ack handshake." This is also a change-history note that can be removed. The table in §4.8 already correctly classifies sticky signals; readers don't need to know what the spec used to say.

**X3 — Design note about scalar/per-thread inconsistency (Minor, line 123):**

Line 123: "Resolves the scalar/per-thread inconsistency: `bc_non_spec_seqnum[MaxThreads]` is per-thread in §1.6, so the IQ must know which thread..." This is a design resolution note that reads like a review comment. It should be rephrased as a declarative specification statement or removed.

**X4 — Observability-only signal (Minor, line 137):**

`iq_wake_count` is explicitly marked "statistics/observability only — not a functional signal; does not appear in comm.hh/iew.cc, added for debug parity." For a CL implementation, pure observability signals that have no functional purpose and don't exist in gem5 C++ add unnecessary interface width. Consider removing it or marking it as an optional debug port that a CL implementation may omit.

### 5.3 Missing Cross-References

- The LSQ `lsq_execute_resp_valid` timing for AMO old-value return is mentioned as "async" in §1.10 line 165 but not elaborated. AMOs produce a load-like result (old memory value) that must be routed back through writeback to the PhysRegFile. The CL spec says "AMO old-value: async" but doesn't specify the path (LSQ async writeback → instToCommit → writeback → rf_write). This should be added for completeness, likely in §3.9 or §5.
- The `mdu_violation_valid` signal (V1 above) is mentioned in data flow (§5.3) but missing from interfaces, which is a coverage gap not a conciseness issue.

---

## 6. Conclusion

The IEW CL block spec is **substantially complete** and well-structured, with good HW-friendly design choices (bounded structures, explicit FSM, sticky+ack handshakes, parameterized critical paths, no combinational loops, clear state element classification). The phased execution model, unified replay mechanism, and store conditional flow are clearly explained.

However, there are **four Critical correctness errors** that must be fixed before the spec can be used for CL/RTL implementation:

1. **rf_write must iterate over all destination registers**, not just `destRegs[0]` (C1)
2. **`setExecuted()` must be called for successful non-SC stores/atomics** (matching C++ condition including `!isStoreConditional()`) (C2)
3. **`setExecuted()` must be called for successful non-memory instructions** in both phased and fallback paths (C3)
4. **`wb_rob_update_set_can_commit` must be asserted** for completed instructions in writeback (C4)

Additionally, several Major issues (C5-C8, V1-V3) should be addressed to ensure correct implementation and complete interface coverage. The Minor issues are polish items that improve clarity, consistency, and spec hygiene.

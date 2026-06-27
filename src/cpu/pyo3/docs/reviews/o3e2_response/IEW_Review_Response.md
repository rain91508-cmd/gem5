# IEW CL Block Spec — Round-2 Review Response

**Responder:** IEW spec author (sub-agent)
**Date:** 2026-06-26
**Review responded to:** `src/cpu/pyo3/docs/reviews/o3e_2/IEW_Review.md`
**Spec under review:** `src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md`
**Verification basis:** `src/cpu/o3/iew.cc`, `src/cpu/o3/iew.hh`, `src/cpu/o3/lsq_unit.cc`, `src/cpu/o3/rob.cc`, `src/cpu/o3/commit.cc`, `src/cpu/o3/comm.hh`, `src/cpu/pyo3/docs/block_spec_cl/ROB_Block_Spec.md`, `src/cpu/pyo3/docs/block_spec_cl/Rename_Block_Spec.md`, `src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md`

---

## Verdict

The round-2 review is technically rigorous and largely valid. Of the 23 distinct issues raised (the review body labels the strictly-ordered load replay issue as both "C8" in the summary table and "N8" in §3.2 — these are the same issue and are treated as C8 here), verification against gem5 C++ source confirms:

- **3 real Critical correctness bugs (C1, C2, C3):** multi-dest `rf_write` truncation, missing `setExecuted()` for successful regular stores, missing `setExecuted()` for successful non-memory instructions. All confirmed against `iew.cc:1242-1273`.
- **2 INVALID Critical/Major claims (C4, C7):** the reviewer did not consult the ROB spec's WB-update semantics (§3.3 lines 285-289: `set_completed` auto-asserts `can_commit`) or the ROB squash-walk logic (§3.5 lines 333-334: squash walk sets `can_commit=1`). These make the requested `wb_rob_update_set_can_commit` assertions redundant.
- **1 C2 correction:** the reviewer's proposed fix (assert `setExecuted` for all non-SC stores AND atomics) is partially incorrect — C++ handles atomics via async LSQ writeback like loads (`iew.cc:1197-1209`, `lsq_unit.cc:167-189`), NOT via the synchronous store completion path. Atomics must be removed from the §3.4 store-early-completion condition.
- **4 Major correctness issues (C5, C6, C8, V1-V3):** all VALID, addressable within the IEW spec.
- **13 Minor issues (V4-V5, N1-N4, H1-H2, X1-X4):** all VALID polish/consistency items.

**No new cross-block conflicts are created.** The pre-existing batch-1 cross-block conflicts (FUPool C1: FU-free ownership; IQ C6: regScoreboard init; IQ C4: fu_complete iq_idx vs seqnum) are not affected by any IEW issue.

---

## Issue-by-Issue Analysis

### C1 (Critical): `rf_write` only writes `destRegs[0]` — REAL BUG

**Reviewer claim:** §3.5 line 461 hardcodes `rf_write_phys_reg = inst.destRegs[0]`, losing results for multi-dest instructions (AMOs, branch-with-link, vector, ZCMP).

**Verdict:** VALID.

**Evidence:**
- CL spec §3.5 line 461: `rf_write_phys_reg = inst.destRegs[0]` — only first dest.
- CL spec §3.5 lines 454-457: Scoreboard update correctly iterates `for dest in inst.destRegs:` — proving the per-dest iteration pattern is already used one line above.
- CL spec §1.3 line 179: `wb_rob_update_result[MaxWidth][MaxDestRegs]` is correctly arrayed per dest — the ROB path handles multiple dests, only the RF write path is broken.
- gem5 C++ `iew.cc:1414-1420`: `writebackInsts()` iterates over `inst->destRegs` and calls `inst->forwardOldRegs()` / scoreboard set per dest register. The PhysRegFile write is done inside the per-dest loop in the DynInst's `writeback()` method.

**HW-friendly analysis:** Iterating over all dests at writeback is the standard HW pattern (one write port per dest, or time-multiplexed if fewer ports). The current `destRegs[0]`-only code is simply a bug, not a deliberate adaptation.

**Fix:** Replace lines 460-462 with a per-dest loop mirroring the Scoreboard loop:
```python
# 3. PhysRegFile write (not on critical wakeup-select path)
for dest in inst.destRegs:
    rf_write_req_valid = 1
    rf_write_phys_reg  = dest
    rf_write_data      = inst.result_for(dest)   # or inst.destResults[dest_idx]
```
Note: if the CL DynInst model stores only a single `inst.result`, the DynInst data structure must be extended to carry per-dest results (matching gem5's `inst->destRegs` + per-dest result semantics). This is an internal IEW data-model change, not a cross-block interface change.

**Cross-block impact:** None. The `wb_rf_write` interface already supports per-dest writes (it's a single-write-port signal driven once per dest in sequence). The PhysRegFile accepts sequential writes within the same cycle if `wbWidth` allows.

---

### C2 (Critical): Successful non-SC stores/atomics not marked `setExecuted()` — REAL BUG (with correction)

**Reviewer claim:** §3.4 lines 412-416 only calls `setExecuted()` for faulting/false-predicate non-SC stores/atomics. Successful ones fall through to line 425 `instToCommit(inst)` without `setExecuted()`, causing them to be filtered out by the writeback filter (§3.5: `!inst.isExecuted()` → Skip) and deadlock.

**Verdict:** VALID for regular stores. The reviewer's proposed fix is PARTIALLY INCORRECT for atomics — see correction below.

**Evidence:**
- CL spec §3.4 lines 412-416:
  ```python
  if (inst.IsStore or inst.IsAtomic) and not inst.IsStoreConditional:
      if inst.fault != NoFault or not inst.readPredicate():
          inst.setExecuted()
          instToCommit(inst)
          continue
  ```
  Only faulting/false-predicate stores/atomics get `setExecuted()`.
- C++ `iew.cc:1228-1251`: stores go through `else if (inst->isStore())` branch. The condition at line 1242-1243 is:
  ```cpp
  if (fault != NoFault || !inst->readPredicate() || !inst->isStoreConditional()) {
      inst->setExecuted();
      instToCommit(inst);
  }
  ```
  The third term `!inst->isStoreConditional()` is TRUE for all non-SC stores, so ALL regular stores (successful or not) call `setExecuted()` + `instToCommit()`. The CL spec is missing this.
- CL spec §3.5 line 439: writeback filter `!inst.isExecuted()` → Skip. Without `setExecuted()`, regular stores are skipped at writeback and never generate `wb_rob_update_set_completed`, deadlocking the ROB.

**Correction — atomics must NOT be in the store path:**
- C++ `iew.cc:1197-1209`: atomics go through `if (inst->isAtomic())` branch (NOT the `else if (inst->isStore())` branch). They call `executeStore()` but do NOT reach the `setExecuted()` / `instToCommit()` at line 1248.
- C++ `lsq_unit.cc:167-170`: `assert(inst->isLoad() || inst->isStoreConditional() || inst->isAtomic())` — atomics complete via async LSQ writeback (`LdWritebackEvent`), like loads. The old memory value is written back to the dest register when the D-cache responds.
- LSQ spec §1.10 line 58 / line 663: AMO dual response (combinational store + async old-value) confirms atomics have an async writeback path.
- Therefore, the CL spec's inclusion of `inst.IsAtomic` in the line 412 condition is incorrect. Atomics should NOT call `setExecuted()` or `instToCommit()` at execute time — they complete via async writeback like loads.

**HW-friendly analysis:** The C++ structure (separate branches for atomic vs. store) maps cleanly to HW: atomics are memory ops with async results (like loads), regular stores are memory ops with synchronous completion (address/data computed at execute, D-cache write deferred to commit). Conflating them in one condition is a spec bug, not an adaptation.

**Fix:**
1. Remove `inst.IsAtomic` from the §3.4 line 412 condition:
   ```python
   if inst.IsStore and not inst.IsStoreConditional:
       inst.setExecuted()
       instToCommit(inst)
       continue
   ```
   (Drop the inner `if inst.fault != NoFault or not inst.readPredicate()` — regular stores ALWAYS complete synchronously per C++ `!isStoreConditional()`.)
2. Atomics (and loads) should NOT reach line 425 `instToCommit(inst)`. They complete via async LSQ writeback. The §3.4 pseudo-code needs a guard before line 425:
   ```python
   if inst.IsLoad or inst.IsAtomic:
       continue   # async writeback via LdWritebackEvent; instToCommit called by LSQ
   instToCommit(inst)   # only non-memory + regular stores reach here
   ```
3. The CL spec should document that atomics follow the load async-writeback path (Phase B2 → LSQ → D-cache response → `LdWritebackEvent` → `instToCommit` → writeback), not the store synchronous path.

**Cross-block impact:** LSQ spec already documents the AMO dual-response path (§1.10 line 58, §line 663). No LSQ change needed — only the IEW §3.4 routing logic.

---

### C3 (Critical): `setExecuted()` missing for successful non-memory instructions — REAL BUG

**Reviewer claim:** §3.4 phased path (lines 388-398) and fallback path (line 399) never call `setExecuted()` for successfully completing non-memory instructions. They are filtered out at writeback and deadlock.

**Verdict:** VALID.

**Evidence:**
- CL spec §3.4 lines 388-399: phased and fallback paths compute `final_result` but do not call `setExecuted()`.
- CL spec §3.4 line 425: `instToCommit(inst)` is called (allocating a WB queue slot), but without `setExecuted()` the WB filter at §3.5 line 439 skips the instruction.
- C++ `iew.cc:1260-1273`: non-memory branch always calls `inst->setExecuted()` (line 1271) and `instToCommit(inst)` (line 1273) after `execute()` / `forwardOldRegs()`. There is no condition gating `setExecuted()` for non-memory instructions.

**HW-friendly analysis:** `setExecuted()` is a status flag indicating the instruction has completed execution. For non-memory instructions, execution completes synchronously at execute time, so `setExecuted()` must be asserted unconditionally (matching C++). No HW adaptation justifies omitting it.

**Fix:** Add `inst.setExecuted()` before the `instToCommit(inst)` at line 425, but ONLY for instructions that complete synchronously (non-memory + regular stores). After the C2 fix (loads/atomics `continue` before line 425), line 425 is reached only by non-memory instructions and regular stores. The fix:
```python
# After C2 fix: only non-memory + regular stores reach here
inst.setExecuted()
instToCommit(inst)
```
Note: the pre-execution fault path (line 383) and squashed path (line 374) already call `setExecuted()` / `mark_issued_executed()`, so they are unaffected.

**Cross-block impact:** None.

---

### C4 (Critical): `wb_rob_update_set_can_commit` not asserted for completed instructions — INVALID

**Reviewer claim:** §3.5 line 467 asserts `wb_rob_update_set_completed = 1` but NOT `wb_rob_update_set_can_commit = 1`. Without this, Commit won't know instructions are ready and will deadlock.

**Verdict:** INVALID (false alarm). The reviewer did not consult the ROB spec's WB-update semantics.

**Evidence:**
- ROB spec §3.3 lines 285-289 (the WB-update handler):
  ```
  if wb_rob_update_set_completed[i]:
      entry.is_executed = 1
      entry.can_commit  = 1    # <-- AUTOMATIC
  if wb_rob_update_set_can_commit[i]:
      entry.can_commit = 1
  ```
  Asserting `wb_rob_update_set_completed = 1` AUTOMATICALLY sets `entry.can_commit = 1` in the ROB. A separate `wb_rob_update_set_can_commit = 1` is REDUNDANT for any instruction that also sets `set_completed`.
- CL spec §3.5 line 467: `wb_rob_update_set_completed = 1` — correctly asserted. This is sufficient to mark the ROB entry as both executed AND commit-eligible.
- Rename spec §3.7 lines 429-434: `rob_insert_set_can_commit` is asserted at dispatch for non-speculative instructions (NOPs, SCs, barriers, non-spec, atomics). For regular speculative instructions, `can_commit` is set at writeback time via the `set_completed` → `can_commit` auto-assertion in ROB §3.3.
- CL spec §7 line 831: `INSERT_FLAG_LATENCY = 0` confirms Approach A (Rename-driven flags). The `wb_rob_update_set_can_commit` signal exists in the interface (§1.11 line 182) for the ROB §3.4 "Clear CanCommit" re-assertion path (non-spec scheduling), not for normal completion.

**HW-friendly analysis:** The CL model's design (set_completed implies can_commit) is MORE HW-friendly than the reviewer's proposal (assert both signals). It saves one signal wire per WB slot and eliminates a redundant assertion. The `wb_rob_update_set_can_commit` signal is retained in the interface for the ROB §3.4 clear-then-re-assert path (non-speculative scheduling), where Commit clears `can_commit` and the WB update re-asserts it without re-asserting `is_executed`.

**Fix:** No spec change needed. The CL spec is correct as-is. Optionally, add a clarifying note in §3.5: "`wb_rob_update_set_completed = 1` automatically sets `can_commit = 1` in the ROB (see ROB §3.3); `wb_rob_update_set_can_commit` is NOT asserted here — it is reserved for the ROB §3.4 clear-then-re-assert path (non-speculative scheduling)."

**Cross-block impact:** None. The ROB spec's §3.3 WB-update semantics are the authoritative definition; the IEW spec correctly relies on them.

---

### C5 (Major): Pre-execution fault condition incorrectly includes atomics/SCs

**Reviewer claim:** §3.4 line 382 `if inst.fault != NoFault and not inst.IsLoad and not inst.IsStore` matches atomics and SCs (since `IsAtomic`/`IsStoreConditional` are separate flags from `IsLoad`/`IsStore`). Atomics/SCs are memory refs that should go through `executeStore()`, not the non-memory early-skip path.

**Verdict:** VALID.

**Evidence:**
- CL spec §3.4 line 382: `if inst.fault != NoFault and not inst.IsLoad and not inst.IsStore`
- C++ `iew.cc:1192`: `if (inst->isMemRef())` — the non-memory branch is only reached by `!isMemRef()` instructions. `isMemRef()` returns true for loads, stores, atomics, AND store-conditionals.
- C++ `iew.cc:1260-1265`: the non-memory early-fault skip (`if (inst->getFault() == NoFault) { inst->execute(); ...}`) is inside the `else` branch of `isMemRef()`, so it never applies to atomics/SCs.
- The CL condition `not inst.IsLoad and not inst.IsStore` is TRUE for atomics (IsAtomic but not IsLoad/IsStore) and SCs (IsStoreConditional but not IsLoad/IsStore), causing them to incorrectly take the non-memory early-skip path when they have a pre-existing fault.

**HW-friendly analysis:** No HW adaptation justifies this. The condition should match C++'s `!isMemRef()` semantics.

**Fix:** Change line 382 to:
```python
if inst.fault != NoFault and not inst.isMemRef:
```
where `inst.isMemRef = inst.IsLoad or inst.IsStore or inst.IsAtomic or inst.IsStoreConditional`. Alternatively, spell it out:
```python
if inst.fault != NoFault and not (inst.IsLoad or inst.IsStore or inst.IsAtomic or inst.IsStoreConditional):
```

**Cross-block impact:** None.

---

### C6 (Major): `forwardOldRegs()` called unconditionally for all instructions

**Reviewer claim:** §3.4 lines 404-405 call `forwardOldRegs()` for ALL instructions (including loads/stores/atomics) after the phased/fallback if-else. In C++, memory instructions call `forwardOldRegs()` INSIDE `executeLoad()`/`executeStore()` (lsq_unit.cc:648-654, 700-703), not at the IEW level.

**Verdict:** VALID.

**Evidence:**
- CL spec §3.4 lines 404-405:
  ```python
  if not inst.readPredicate():
      inst.forwardOldRegs()
  ```
  Placed after the phased/fallback if-else, applying to all instruction types.
- C++ `iew.cc:1267-1268`: `forwardOldRegs()` is called ONLY in the non-memory branch (`else` of `isMemRef()`).
- C++ `lsq_unit.cc:648-654`: `executeLoad()` calls `inst->forwardOldRegs()` internally when `!readPredicate()`, and also suppresses the memory access (returns early).
- C++ `lsq_unit.cc:700-703`: `executeStore()` calls `inst->forwardOldRegs()` internally when `!readPredicate()`, and also suppresses the memory access.
- Calling `forwardOldRegs()` at the IEW level for memory instructions in addition to the LSQ-internal call would double-restore old registers. More critically, in the CL phased model, `lsq_execute()` (Phase B2, line 391) has already been called before line 404, meaning the memory access was already attempted — which is incorrect for predicate-false memory instructions (they should skip the D-cache request entirely).

**HW-friendly analysis:** The C++ structure (LSQ handles predicate-false internally, suppressing the memory access) is the HW-friendly approach: the D-cache request is gated by the predicate check inside the LSQ, avoiding wasted requests. The CL spec's post-Phase-B2 `forwardOldRegs()` is both redundant (LSQ already called it) and too late (memory access already sent).

**Fix:**
1. Move the `forwardOldRegs()` call into the non-memory path only (after `inst.execute()` / `inst.compute()`):
   ```python
   # Non-memory path (phased or fallback):
   final_result = inst.compute(operands)   # or inst.execute(xc)
   if not inst.readPredicate():
       inst.forwardOldRegs()
   ```
2. For memory instructions, `forwardOldRegs()` is handled inside `lsq_execute()` (Phase B2) by the LSQ, which also suppresses the memory access. Document this in §3.4: "Memory instructions with `!readPredicate()` are handled inside `lsq_execute()` — the LSQ calls `forwardOldRegs()` and suppresses the D-cache request. IEW does NOT call `forwardOldRegs()` for memory instructions."
3. Predicate-false memory instructions should NOT call `lsq_execute()` at all (or the LSQ must check the predicate before sending the D-cache request). The CL spec should clarify that `lsq_execute()` checks `readPredicate()` internally and short-circuits.

**Cross-block impact:** LSQ spec must document that `lsq_execute()` handles predicate-false internally (calls `forwardOldRegs()`, suppresses D-cache request). This is consistent with C++ `lsq_unit.cc:648-654, 700-703` but should be made explicit in the LSQ spec if not already.

---

### C7 (Major): Squashed instructions missing `setCanCommit()` and ROB completion update — INVALID

**Reviewer claim:** §3.4 line 374 only marks squashed instructions executed (`mark_issued_executed`), missing `setCanCommit()`. The writeback filter (§3.5) skips squashed instructions, so they don't generate `wb_rob_update_set_completed`, and the ROB waits forever.

**Verdict:** INVALID (false alarm). The reviewer did not consult the ROB spec's squash-walk logic.

**Evidence:**
- CL spec §3.4 line 373-374: `if inst.isSquashed: mark_issued_executed(inst); continue` — squashed instructions are marked executed and skipped (no `instToCommit`, no WB queue entry).
- CL spec §3.5 line 438: writeback filter `inst.isSquashed()` → Skip. This is correct — squashed instructions don't produce valid results, so no register/scoreboard/ROB update is needed at writeback.
- ROB spec §3.5 lines 333-334 (squash walk):
  ```
  rob_entry[squash_it[tid]].is_squashed = 1
  rob_entry[squash_it[tid]].can_commit  = 1
  ```
  The ROB squash walk AUTOMATICALLY sets `can_commit = 1` for ALL squashed entries younger than the squash seqnum. This is how squashed instructions become commit-eligible in the CL model — NOT via `wb_rob_update_set_can_commit`.
- C++ `rob.cc:345`: `(*squashIt[tid])->setCanCommit()` — confirms the squash walk sets `canCommit` in gem5 too.
- C++ `iew.cc:1176-1180`: squashed instructions at execute call `setExecuted()` AND `setCanCommit()` on the DynInst. In the CL model, the DynInst state is tracked in IEW's per-instruction tracking (§2.4), and the ROB has its own `can_commit` field updated via the squash walk. The IEW-level `setCanCommit()` call in C++ is redundant with the ROB squash walk — the CL model correctly relies on the squash walk alone.
- ROB spec §3.5 line 339: "Squashed entries remain in the ROB and drain through normal retirement." The ROB retires squashed entries because `can_commit = 1` is set by the squash walk. No `wb_rob_update` is needed.

**HW-friendly analysis:** The CL model's design (squash walk sets `can_commit`, IEW skips squashed instructions at writeback) is MORE HW-friendly than the reviewer's proposal (IEW sends WB updates for squashed instructions). It avoids unnecessary WB queue slots for squashed instructions and eliminates redundant ROB updates. The squash walk is a single-pass operation that handles all squashed entries in bulk.

**Fix:** No spec change needed. The CL spec is correct as-is. Optionally, add a clarifying note in §3.4 after line 374: "Squashed instructions are marked executed (for DynInst state consistency) and skipped. The ROB's `can_commit` flag is set by the ROB squash walk (ROB §3.5), not by IEW — no `wb_rob_update` is generated for squashed instructions."

**Cross-block impact:** None. The ROB spec's §3.5 squash-walk logic is the authoritative mechanism for marking squashed entries commit-eligible.

---

### C8 (Major): Strictly-ordered load replay labeled `reschedule` but C++ calls `replayMemInst`

**Reviewer claim:** §3.8 line 527 labels the strictly-ordered load trigger as `failure_type = reschedule`, but C++ `iew.cc:1505-1508` calls `instQueue.replayMemInst()`, not `rescheduleMemInst()`.

**Verdict:** VALID. (The review body also labels this as "N8" in §3.2 — same issue.)

**Evidence:**
- CL spec §3.8 line 527: `| reschedule | Strictly-ordered load (gated by bc_strictly_ordered[tid], iew.cc:1505) | instQueue.scheduleReadyInsts() |`
- C++ `iew.cc:1505-1508`:
  ```cpp
  if (fromCommit->commitInfo[tid].strictlyOrdered) {
      instQueue.replayMemInst(
          fromCommit->commitInfo[tid].strictlyOrderedLoad);
  ```
  This calls `replayMemInst`, NOT `rescheduleMemInst`.
- C++ `inst_queue.hh`: `replayMemInst` calls `memDepUnit.replay()` (for loads waiting for ordering constraint release). `rescheduleMemInst` calls `memDepUnit.reschedule()` (for loads that weren't at head or had forwarding mismatches) and resets translation state. These are distinct operations in gem5.
- In the CL unified model, both re-enter at `scheduleReadyInsts()`, so the functional distinction is collapsed. However, the C++ citation and `failure_type` label are inaccurate.

**HW-friendly analysis:** The CL unified retry mechanism (ADR 0004) correctly collapses the 5 gem5 paths into one. The label inaccuracy is a documentation bug, not a design flaw.

**Fix:** Change the `failure_type` label in §3.8 line 527 from `reschedule` to `replay`:
```
| replay | Strictly-ordered load (gated by bc_strictly_ordered[tid], iew.cc:1505) | instQueue.scheduleReadyInsts() (Phase 4) → re-issue next cycle | Load replayed after commit releases ordering constraint; C++ calls replayMemInst |
```
If the CL unified model retains a `reschedule` failure_type for other uses (e.g., IQ-internal reschedule), ensure the strictly-ordered load path uses `replay` to match the C++ call.

**Cross-block impact:** None. This is a label/documentation fix within the IEW spec.

---

### V1 (Major): Missing `mdu_violation_valid` interface signal

**Reviewer claim:** §5.3 line 727 references `mdu_violation_valid` (side-channel to MemDepUnit for StoreSet training) but it's not defined in §1 (Interfaces).

**Verdict:** VALID.

**Evidence:**
- CL spec §5.3 line 727: references `mdu_violation_valid` in the data-flow description.
- CL spec §1.7 (IEW→IQ): no `mdu_violation_valid` signal defined.
- C++ `iew.cc:1334`: `instQueue.violation(inst, violator)` — called when a memory ordering violation is detected. This trains the StoreSet predictor inside the IQ's MemDepUnit.
- IQ spec line 96: `violation` is a `CalleeIfcCL` method on the IQ — confirming the IQ exposes this interface.
- The CL spec must define a signal in §1.7 (IEW→IQ) to carry this call.

**HW-friendly analysis:** The StoreSet training side-channel is a functional requirement (correct memory dependence prediction). It must be an explicit signal, not an implicit side effect.

**Fix:** Add to §1.7 (IEW→IQ interface):
```
| mdu_violation_valid | 1 | Memory ordering violation detected — train StoreSet |
| mdu_violation_inst  | DynInstWidth | The violating (younger) load instruction |
| mdu_violation_older | DynInstWidth | The older store that was violated |
```
Map this to `iq.violation(inst, violator)` in the IQ's `CalleeIfcCL` interface.

**Cross-block impact:** IQ spec already exposes the `violation` CalleeIfcCL method (line 96). The IEW spec just needs to define the driving signal. No IQ change needed.

---

### V2 (Major): Missing `iq_to_exec` pipeline register interface

**Reviewer claim:** §3.3 and §4.1 reference the `iq_to_exec` pipeline register, but the explicit signals (`ie_valid[]`, `ie_insts[]`, `ie_size`) are not defined in §1.7-1.9.

**Verdict:** VALID.

**Evidence:**
- CL spec §3.3: "Forward `iq_issue_*` to the `iq_to_exec` pipeline register (registered, `issueToExecuteDelay` cycles)."
- CL spec §4.1: mentions the `iq_to_exec` register.
- C++ `comm.hh:105-110`: `IssueStruct { int size; DynInstPtr insts[MaxWidth]; }` — the issue-to-execute pipeline register contents.
- C++ `iew.cc:111`: `fromIssue = issueToExecQueue.getWire(-issueToExecuteDelay)` — the wire reading from this register.
- The CL spec §1.7 defines `iq_issue_*` (IEW→IQ issue grant) but doesn't define the registered `iq_to_exec` output that feeds `executeInsts()`.

**HW-friendly analysis:** Explicit pipeline register interfaces are standard HW practice. The CL spec should define all registered pipeline stages, not just the combinational control signals.

**Fix:** Add a new subsection §1.7a (or extend §1.7) defining the `iq_to_exec` pipeline register:
```
### 1.7a IQ → Execute pipeline register (Registered, issueToExecuteDelay cycles)

| Signal | Width | Description |
|--------|-------|-------------|
| ie_valid[MaxWidth] | MaxWidth | Per-slot valid (registered from iq_issue_valid) |
| ie_insts[MaxWidth] | DynInstWidth × MaxWidth | Issued instruction data (registered from iq_issue_inst) |
| ie_size | log2(MaxWidth+1) | Number of valid instructions (registered from iq_issue_size) |
```
Note: these are the registered outputs of the `iq_to_exec` pipeline register, consumed by `executeInsts()` in Phase 4.

**Cross-block impact:** None. This is internal to IEW (IQ→Execute is within the IEW block).

---

### V3 (Major): Missing post-`executeInsts()` `wbNumInst` reset

**Reviewer claim:** C++ `iew.cc:1375` resets `wbNumInst = 0` at the END of `executeInsts()` (after synchronous instructions), so async `LdWritebackEvent`s allocate slots from 0. The CL spec §4.2 Phase 1 resets at tick start but doesn't show the post-execute reset.

**Verdict:** VALID.

**Evidence:**
- C++ `iew.cc:1372-1375`:
  ```cpp
  // Need to reset this in case a writeback event needs to write into the
  // iew queue.  That way the writeback event will write into the correct
  // spot in the queue.
  wbNumInst = 0;
  ```
  This is at the END of `executeInsts()`, AFTER the synchronous instruction loop (which uses `wbNumInst` to index into the `toCommit->insts[]` bundle).
- C++ `iew.cc:1140`: `wbNumInst = 0;` at the START of `executeInsts()` — this is the initial reset.
- CL spec §4.2 Phase 1 (line 573): "Reset wbCycle/wbNumInst" — this is the tick-start reset (matching C++ line 1140), but the post-execute reset (C++ line 1375) is missing.
- The post-execute reset ensures that async `LdWritebackEvent`s (which fire after `executeInsts()` completes) start allocating WB queue slots from index 0, not from where synchronous instructions left off.

**HW-friendly analysis:** In the CL model with a FIFO pending WB queue (§2.3), the `wbNumInst` index is replaced by a FIFO `push()` interface. However, the boundary between synchronous and asynchronous WB slot allocation still matters: synchronous instructions push during Phase 4, and async events push at any time. If the FIFO is a simple push-only queue, the reset is implicit (async pushes just append). But if the CL model retains indexed slot allocation (for ordering guarantees), the post-execute reset is needed. The spec should clarify which model is used.

**Fix:** Add to §4.2 Phase 4 (after `executeInsts()`, before `writebackInsts()`):
```
Phase 4: Execute + Writeback (@update_once)
    - executeInsts()
    - [POST-EXECUTE] Reset wbNumInst = 0   # allow async LdWritebackEvents to allocate from slot 0
    - writebackInsts()
    - instQueue.scheduleReadyInsts()
```
Alternatively, if the FIFO model makes this implicit, add a note: "The pending WB queue uses a FIFO push interface; async `LdWritebackEvent`s push entries at any cycle. The synchronous/asynchronous boundary is implicit — no explicit `wbNumInst` reset is needed because the FIFO append order preserves program order within each source (sync vs. async)."

**Cross-block impact:** None.

---

### V4 (Minor): Missing `bc_serialize_after_active` routing to IQ

**Reviewer claim:** §1.6 line 96 defines `bc_serialize_after_active[MaxThreads]` (Commit→IEW), but §1.7 (IEW→IQ) doesn't route it to IQ. The IQ needs this to stall younger instructions from issuing.

**Verdict:** VALID.

**Evidence:**
- CL spec §1.6 line 96: `bc_serialize_after_active[MaxThreads]` — defined as a Commit→IEW backward signal.
- CL spec §1.7 (IEW→IQ): no corresponding signal to forward `bc_serialize_after_active` to IQ.
- O3_Execution_Spec §3.2: IQ select conditions include serialize-after gating.
- C++ `iew.cc`: the IQ reads `fromCommit->commitInfo[tid].serializeAfter` directly via the time buffer.

**HW-friendly analysis:** The IEW must forward this signal to the IQ (either as a direct pass-through or by gating `iq_issue_valid`). The CL spec should make this explicit.

**Fix:** Add to §1.7 (IEW→IQ):
```
| iq_serialize_after_active[MaxThreads] | MaxThreads | Forward of bc_serialize_after_active — IQ gates issue of younger instructions |
```
Or add a note: "IEW directly gates `iq_issue_valid` based on `bc_serialize_after_active[tid]` — no separate IQ-bound signal is needed; the IQ select logic receives the serialized state via the backward bus through IEW."

**Cross-block impact:** None. This is a routing/documentation fix within IEW.

---

### V5 (Minor): `wbStatus` not mentioned

**Reviewer claim:** C++ declares `wbStatus` (iew.hh:103) but it's never modified or checked in iew.cc. The CL spec correctly omits it but should note the deliberate exclusion.

**Verdict:** VALID (minor documentation).

**Evidence:**
- C++ `iew.hh:103`: `StageStatus wbStatus;` — declared.
- C++ `iew.cc:108`: `wbStatus = Idle;` — initialized only.
- C++ `iew.cc`: `wbStatus` is never read or written after initialization. It is vestigial.
- CL spec §2: does not list `wbStatus` as a state element — correct omission.

**HW-friendly analysis:** Vestigial state should be excluded from the CL model. A brief note prevents future confusion.

**Fix:** Add to §2 (state elements) a note: "C++ `iew.hh` declares `wbStatus` (a `StageStatus`), but it is never modified or checked after initialization. It is vestigial and intentionally excluded from the CL model."

**Cross-block impact:** None.

---

### N1 (Minor): NOP `wb_rob_update_set_completed` contradicts Approach A

**Reviewer claim:** §3.1 line 276 asserts `wb_rob_update_set_completed = 1` with comment "via rob_insert_set_executed at Rename", but if Rename handles NOP flags at insert (Approach A), the IEW should NOT assert `wb_rob_update_set_completed`.

**Verdict:** VALID.

**Evidence:**
- CL spec §3.1 line 276: `wb_rob_update_set_completed = 1    # via rob_insert_set_executed at Rename`
- Rename spec §3.7 line 435: `rob_insert_set_executed[slot] = inst.isNop` — NOPs get `is_executed = 1` at ROB insert time (Approach A).
- ROB spec §3.3 lines 285-289: `wb_rob_update_set_completed` sets `is_executed = 1` AND `can_commit = 1`. If NOPs already have `is_executed = 1` from insert, asserting `wb_rob_update_set_completed` at dispatch is redundant (and occurs at the wrong stage — dispatch, not writeback).
- CL spec §7 line 831: `INSERT_FLAG_LATENCY = 0` confirms Approach A.
- The comment "via rob_insert_set_executed at Rename" contradicts the code `wb_rob_update_set_completed = 1` — the comment describes Approach A, but the code implements Approach B (writeback-time assertion).

**HW-friendly analysis:** Approach A (Rename-driven flags) is the chosen model. NOPs should be fully handled at Rename→ROB insert, with no IEW involvement. The IEW dispatch path should bypass NOPs entirely (line 274-278 already does `return` after `mark_issued_executed`).

**Fix:** Remove line 276 (`wb_rob_update_set_completed = 1`). The NOP is already marked `is_executed = 1` and `can_commit = 1` at ROB insert time via Rename (Approach A). The IEW dispatch path only needs `mark_issued_executed(inst)` (for DynInst state) and `recordProducer(inst)` (no-op for NOPs).

**Cross-block impact:** None. This is an internal IEW consistency fix aligning with Approach A.

---

### N2 (Minor): `LSQ.tick()` marked `@update_ff`

**Reviewer claim:** §4.2 Phase 1 (line 574) lists `LSQ.tick() housekeeping` under `@update_ff`, but `@update_ff` cannot contain interface calls (per the convention at line 568). LSQ tick is `@update_once` (combinational) activity.

**Verdict:** VALID.

**Evidence:**
- CL spec §4.2 line 568: "No interface calls inside `@update_ff`."
- CL spec §4.2 line 574: `LSQ.tick() housekeeping` listed under Phase 1 `@update_ff`.
- C++ `iew.cc`: LSQ tick housekeeping (free units, completion events) involves method calls on the LSQ, which are interface calls in the CL model.

**HW-friendly analysis:** `@update_ff` is for register updates only (clocked state transitions). Interface calls (method invocations on child blocks) belong in `@update_once` (combinational). Misclassifying LSQ tick as `@update_ff` could lead to incorrect scheduling.

**Fix:** Move `LSQ.tick() housekeeping` from Phase 1 (`@update_ff`) to Phase 2 (`@update_once, combinational`), or to the start of Phase 3/4 before dispatch/execute. The Phase 1 `@update_ff` should only contain register resets (`wbCycle`, `wbNumInst`, `updatedQueues`).

**Cross-block impact:** None. This is an internal IEW timing-model fix.

---

### N3 (Minor): Missing guard conditions in Phase 5

**Reviewer claim:** §4.2 Phase 5 shows commit-driven updates unconditionally, but C++ `iew.cc:1490-1492` guards them with `doneSeqNum != 0 && !squash && !robSquashing`, and non-spec scheduling with `nonSpecSeqNum != 0` (iew.cc:1502).

**Verdict:** VALID.

**Evidence:**
- CL spec §4.2 Phase 5 (lines 593-598): lists `commitStores`, `commitLoads`, `instQueue.commit`, `scheduleNonSpec` without guards.
- C++ `iew.cc:1490-1492`:
  ```cpp
  if (fromCommit->commitInfo[tid].doneSeqNum != 0 &&
      !fromCommit->commitInfo[tid].squash &&
      !fromCommit->commitInfo[tid].robSquashing) {
  ```
- C++ `iew.cc:1502`: `if (fromCommit->commitInfo[tid].nonSpecSeqNum != 0)`

**HW-friendly analysis:** Guard conditions prevent committing with `doneSeqNum = 0` (no-op) or scheduling during squash (incorrect). These are standard HW control guards.

**Fix:** Add guards to §4.2 Phase 5:
```
Phase 5: Commit-driven updates (per thread, @update_once)
    if bc_done_seqnum[tid] != 0 and not bc_iew_squash[tid] and not bc_iew_rob_squashing[tid]:
        ldstQueue.writebackStores()
        ldstQueue.commitStores/Loads(bc_done_seqnum[tid])
        instQueue.commit(bc_done_seqnum[tid])
    if bc_non_spec_seqnum[tid] != 0:
        if bc_strictly_ordered[tid]:
            instQueue.replayMemInst(bc_strictly_ordered_load[tid])
        else:
            instQueue.scheduleNonSpec(bc_non_spec_seqnum[tid])
    if broadcast_free_entries:
        ...
```

**Cross-block impact:** None.

---

### N4 (Minor): `pinnedWritesToComplete` per-instruction vs per-register

**Reviewer claim:** §2.4 line 234 defines `pinnedWritesToComplete[seqNum]` as per-instruction, but gem5 uses per-`PhysRegId` (`getNumPinnedWritesToComplete()` on the physical register). Multi-dest instructions writing across multiple cycles would break the per-instruction model.

**Verdict:** VALID (with scope note).

**Evidence:**
- CL spec §2.4 line 234: `pinnedWritesToComplete[seqNum]` — per-instruction (keyed by seqnum).
- CL spec §3.5 line 451: `pinnedWritesToComplete[inst.seqNum]--` — decremented once per writeback call.
- C++ `iew.cc:1414`: `inst->getNumPinnedWritesToComplete()` — per-PhysRegId (on the physical register object).
- C++ `dyn_inst.hh`: `getNumPinnedWritesToComplete()` is a method on `PhysRegId`, returning the per-register count.

**HW-friendly analysis:** For in-order RISC-V pipelines where all dest registers of an instruction write back in the same cycle, the per-instruction model is sufficient (the counter reaches 0 when the last dest writes back). For microcoded instructions or partial-write micro-ops that write dests across multiple cycles, the per-register model is needed. Since the CL spec targets RISC-V (no microcoded multi-cycle dest writes in the standard ISA), the per-instruction model is a reasonable simplification.

**Fix:** Add a note to §2.4: "`pinnedWritesToComplete` is tracked per-instruction (keyed by seqnum), not per-PhysRegId as in gem5. This is sufficient for the RISC-V ISA where all dest registers of an instruction write back in the same cycle. If microcoded instructions with multi-cycle dest writes are added in the future, this must be changed to per-register tracking."

**Cross-block impact:** None. This is an internal IEW data-model simplification.

---

### H1 (Minor): `wb_rf_write` timing label contradiction

**Reviewer claim:** §1.3 line 39 labels `wb_rf_write` as "Combinational, writeback cycle", but line 55 says "PhysRegFile writes are registered, visible only next cycle." The label should clarify the driving direction.

**Verdict:** VALID (minor clarification).

**Evidence:**
- CL spec §1.3 line 39: `wb_rf_write` labeled "Combinational, writeback cycle."
- CL spec §1.3 line 55: "PhysRegFile writes are registered, visible only next cycle."
- These are not contradictory (IEW drives combinationally; PhysRegFile registers internally), but the label is ambiguous about which side is combinational vs. registered.

**HW-friendly analysis:** Standard HW practice: the producer (IEW) drives the write request combinationally from writeback-stage inputs; the consumer (PhysRegFile) captures it at the clock edge. The interface label should state this clearly.

**Fix:** Change the §1.3 label to: "`wb_rf_write` — Combinational output from IEW (writeback cycle), registered input to PhysRegFile (visible next cycle). IEW drives `rf_write_req_valid` / `rf_write_phys_reg` / `rf_write_data` combinationally from the writeback-stage instruction; PhysRegFile captures the write at the clock edge."

**Cross-block impact:** None.

---

### H2 (Minor): Async writeback arbitration underspecified

**Reviewer claim:** §2.3 (pending WB queue) accepts entries from both synchronous `instToCommit()` (Phase 4) and async `LdWritebackEvent`s (D-cache response, any cycle). The spec doesn't specify arbitration when both arrive in the same cycle and the queue has partial free entries.

**Verdict:** VALID.

**Evidence:**
- CL spec §2.3: pending WB queue accepts from both sync and async sources.
- CL spec §2.3: "Full → Execute stalls" — but no arbitration rule for partial-free contention.
- C++ `iew.cc`: synchronous `instToCommit()` writes to `toCommit->insts[wbNumInst++]`, and async `LdWritebackEvent` calls `instToCommit()` via `writeback()` → same path. The C++ model uses the same indexed buffer, so contention is resolved by timing (events fire at different points in the cycle).
- In the CL model with a FIFO queue, simultaneous sync and async pushes need an arbiter.

**HW-friendly analysis:** A fixed-priority arbiter (async first, to prevent D-cache response backup) is the standard HW solution. The spec should document this.

**Fix:** Add to §2.3: "When both synchronous (Phase 4 `instToCommit`) and asynchronous (`LdWritebackEvent`) writebacks arrive in the same cycle and the pending WB queue has fewer free entries than total requests, async writebacks are prioritized (to prevent D-cache response backup). Synchronous `instToCommit` calls that don't fit are deferred to the next cycle (Execute stalls)."

**Cross-block impact:** None.

---

### X1 (Minor): Change-history comment in interface spec

**Reviewer claim:** §1.10 line 165 contains a change-history comment ("The IEW summary previously omitted...") that should be in commit messages, not the spec.

**Verdict:** VALID.

**Evidence:** CL spec §1.10 line 165: change-history comment present.

**HW-friendly analysis:** N/A (spec hygiene).

**Fix:** Remove the change-history comment at line 165. Keep only the declarative specification statement.

**Cross-block impact:** None.

---

### X2 (Minor): Change-history comment in timing section

**Reviewer claim:** §4.8 line 677 contains a change-history comment about `lsq_store_violation` being previously one-shot.

**Verdict:** VALID.

**Evidence:** CL spec §4.8 line 677: change-history comment present.

**HW-friendly analysis:** N/A (spec hygiene).

**Fix:** Remove the change-history comment at line 677. The §4.8 table already correctly classifies sticky signals.

**Cross-block impact:** None.

---

### X3 (Minor): Design note about scalar/per-thread inconsistency

**Reviewer claim:** §1.7 line 123 contains a design-resolution note ("Resolves the scalar/per-thread inconsistency...") that reads like a review comment.

**Verdict:** VALID.

**Evidence:** CL spec §1.7 line 123: design-resolution note present.

**HW-friendly analysis:** N/A (spec hygiene).

**Fix:** Rephrase line 123 as a declarative specification statement: "`bc_non_spec_seqnum[MaxThreads]` is per-thread (§1.6); the IQ receives the thread ID via `iq_insert_thread` and indexes the correct per-thread seqnum." Remove the "Resolves the...inconsistency" framing.

**Cross-block impact:** None.

---

### X4 (Minor): `iq_wake_count` observability-only signal

**Reviewer claim:** §1.8 line 137 defines `iq_wake_count` as "statistics/observability only — not a functional signal." Pure observability signals add unnecessary interface width.

**Verdict:** VALID.

**Evidence:** CL spec §1.8 line 137: `iq_wake_count` explicitly marked "statistics/observability only — not a functional signal; does not appear in comm.hh/iew.cc."

**HW-friendly analysis:** Observability-only signals are useful for debug but add interface width. In a CL model targeting RTL conversion, they should be optional or removed.

**Fix:** Mark `iq_wake_count` as an optional debug port: "`iq_wake_count` — OPTIONAL debug/observability port. A CL implementation may omit this signal with no functional impact. Not present in gem5 C++ (`comm.hh`/`iew.cc`); added for debug parity only." Alternatively, remove it entirely from §1.8 and document it in a separate debug-ports appendix.

**Cross-block impact:** None.

---

## Summary of Cross-Block Impacts

| Issue | Cross-block impact | Action |
|-------|-------------------|--------|
| C1 | None | Internal IEW fix |
| C2 | LSQ spec already documents AMO dual-response (§1.10 line 58, line 663) — no LSQ change needed | Internal IEW fix |
| C3 | None | Internal IEW fix |
| C4 | None (INVALID) | No change needed |
| C5 | None | Internal IEW fix |
| C6 | LSQ spec should document that `lsq_execute()` handles predicate-false internally | Minor LSQ doc update (flagged, not blocking) |
| C7 | None (INVALID) | No change needed |
| C8 | None | Internal IEW fix |
| V1 | IQ spec already exposes `violation` CalleeIfcCL (line 96) — no IQ change needed | Internal IEW fix |
| V2 | None (internal to IEW) | Internal IEW fix |
| V3 | None | Internal IEW fix |
| V4 | None | Internal IEW fix |
| V5 | None | Internal IEW fix |
| N1 | None | Internal IEW fix |
| N2 | None | Internal IEW fix |
| N3 | None | Internal IEW fix |
| N4 | None | Internal IEW fix |
| H1 | None | Internal IEW fix |
| H2 | None | Internal IEW fix |
| X1-X4 | None | Internal IEW fix |

**No new cross-block conflicts are created.** The only cross-block dependency is C6 → LSQ spec (minor documentation update to clarify `lsq_execute()` predicate-false handling). This is a non-blocking doc update, not an arbitration item.

**Pre-existing batch-1 cross-block conflicts (FUPool C1, IQ C6, IQ C4) are not affected** by any IEW issue.

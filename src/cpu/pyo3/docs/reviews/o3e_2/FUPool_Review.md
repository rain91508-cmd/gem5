# FUPool CL Block Spec — Review

**File under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/FUPool_Block_Spec.md` (539 lines)
**Reference files:**
- gem5 spec: `docs/block_spec_gem5/FUPool_Block_Spec.md`
- Parent spec: `docs/block_spec_cl/O3_Execution_Spec.md`
- C++ source: `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`, `src/cpu/func_unit.hh`
- IQ C++: `src/cpu/o3/inst_queue.cc` (lines 820–973)

---

## Summary Table

| ID | Severity | Category | Description | Line(s) |
|----|----------|----------|-------------|---------|
| C1 | **Critical** | Correctness | Single per-FU `completionCounter`/`SeqNum`/`Active`/`Pipelined` cannot support back-to-back allocation of pipelined FUs with `opLatency > 1`. New allocation overwrites in-flight countdown state, causing missed completions and incorrect seqnum on `fu_complete_valid`. | §3.4 (147–156), §4.1 (216–220), §4.3 (260–279) |
| C2 | **Critical** | Correctness | `squash_match[fu]` is used in the counter-decrement pseudocode (line 261) but is never declared or defined as a combinational signal/equation. Without it, under non-blocking `@update_ff` semantics, step 2 cannot correctly identify FUs being squashed by step 1. | §4.3 (261), §4.4 (299–315) |
| M1 | **Major** | Correctness | `getFU_peek_next()` (line 192) and `next_idx_after(fu, oc)` (line 222) are used in pseudocode but never defined. Their semantics (combinational pointer walk for the busy-skip loop; registered RR pointer advance past the allocated FU) are essential for implementing round-robin correctly but are left unspecified. | §4.1 (189–205, 222) |
| M2 | **Major** | Correctness/HW | `pick_free_pending_slot()` (line 198) is undefined. The spec says the IQ calls `getUnit` in issue-slot order and that `pending_alloc` is indexed `[IssueWidth]`, but does not clarify whether slots are dedicated (slot `i` ↔ issue slot `i`) or dynamically picked. Dynamic picking conflicts with the in-order `@update_ff` serialization and the `claimed[]` mask contract. | §3.6 (170), §4.1 (198), §4.2 (235) |
| M3 | **Major** | Consistency | `fu_complete_valid` is not gated by squash in the CL spec, allowing spurious completion assertions for squashed FUs. The gem5 spec (§3.4, line 486) explicitly requires `fu_complete_valid` to be suppressed (gated by `!squash_match[fu]`); the CL spec instead relies on the IQ's `isSquashedInIQ` check. This is a correctness/performance gap and is inconsistent with the gem5 spec. | §2.5 (96–107), §4.3 (275), §4.4 (317), §5.4 (382) |
| M4 | **Major** | Coverage | Multi-completion overflow handling is mentioned in a single sentence (line 107) but not specified: no completion buffer data structure, no drain arbitration, no priority between fresh vs. buffered completions, no specification of when FUs are freed when completion is serialized. The gem5 spec covers this in depth (§3.5, lines 501–515). | §2.5 (107) |
| M5 | **Major** | Hardware | The `@update_ff` semantics are stated as "reads current (old) registered values; writes produce next-cycle values" (line 258), implying non-blocking (`@=`) semantics. However, the spec does not resolve the ambiguity with Python `=` (blocking) semantics that would make step 0 writes visible to steps 1–3 within the same edge. The ordering rules (lines 395–401) must explicitly require non-blocking semantics for the stated arbitration to be correct. | §1.1 (27–31), §4.3 (258–259), §5.5 (395–401) |
| M6 | **Major** | Correctness | The `LatencyWidth` formula in line 509 gives `ceil(log2(max(maxOpLatencies[c]) + 1))`, which is correct for the *outputs* `fu_op_latency`/`fu_actual_latency` (values 1..maxLat), but the justification text ("gem5's 5 bits represent only 0–31") incorrectly claims gem5 undercounts. The gem5 spec's `LatencyWidth = ceil(log2(maxLat))` is sized for the *counter* (values 0..maxLat−1) only, which is correct. The CL spec should clarify that the +1 accommodates storing unencoded latency values (1..maxLat) in the same width as the counter. | §8 (509) |
| m1 | Minor | Coverage | Construction of `capabilityMatrix`, `fuPerCapList[c].funcUnitsIdx`, `fuPerCapList[c].size`, and pool-level summary arrays from `FUDesc`/`OpDesc` parameters is not specified. The CL spec only briefly mentions ROM initialization (line 119, 132); the gem5 spec provides detailed construction pseudocode (§2.11). A CL implementer needs this to correctly instantiate the ROMs/queues. | §3.1 (113–119), §3.2 (121–135), §3.5 (158–164) |
| m2 | Minor | Consistency | Naming inconsistency: the parameter is called `NumFUs` in §8 (line 505) and in many places, but the C++ and gem5 spec use `numFU`. Internal state arrays use `[NumFUs]` (lines 141, 151, etc.) while the text sometimes uses `numFU`. Pick one convention. | §3.3 (141), §3.4 (151), §8 (505, 508) |
| m3 | Minor | Correctness | The combinational busy-skip `while` loop (lines 191–194) can iterate up to `size` times for a fully-busy op-class. This is a variable-latency combinational loop that is not directly synthesizable without an unrolled/priority-encoder implementation. The spec mentions a free-list bitmap alternative (line 227) but does not bound iterations or specify that the loop must be unrolled/bounded in hardware. | §4.1 (191–194, 227) |
| m4 | Minor | Correctness | For non-pipelined FUs that complete in the same cycle as a squash, the spec acknowledges a race (lines 317–319) but relies on idempotent clearing. Without `squash_match` (C2), step 2 may process a completion and clear `unitBusy` for a FU that step 1 also clears — double-clear is idempotent but step 2's completion processing also clears `completionPipelined` and would normally trigger the FU-free path. With non-blocking semantics and no `squash_match` gating, spurious `fu_complete_valid` will fire (ties into M3). | §4.4 (302–321) |
| m5 | Minor | Hardware | Single-cycle squash iterates all `NumFUs` FUs combinationally (lines 300–310), comparing full-width `SeqNum` for each. The gem5 spec discusses multi-cycle squash and CAM-based alternatives for `numFU > 16` (lines 488–490); the CL spec does not mention this scalability consideration. | §4.4 (299–315) |
| m6 | Minor | Correctness | `completionCounter[]` is listed in reset values (line 533: all 0) but the reset value for `completionActive[]` is all 0 (line 534), which is correct. However, `completionCounter` for FUs that were not activated (1-cycle, pipelined-freed-before-completion) can hold stale values; the spec notes this for `completionSeqNum` (line 153) but not for `completionCounter`. Clarify that `completionActive=0` gates counter reads. | §3.4 (151–153), §8.1 (533–534) |
| m7 | Minor | Conciseness | The spec contains significant explanatory/historical material that would be better placed in a separate deviations/design-notes document, including ADR 0002 reference (line 283), gem5 C++ line citations (lines 47, 145), area optimization notes (line 156), multi-issue optimization paragraphs (lines 47, 227), and detailed SMT extension discussion (lines 92, 292–293). These are useful design rationale but impede readability of the CL implementation spec. | §1.1 (47), §2.2 (47), §3.3 (145, 156), §3.4 (156), §4.3 (283), §2.4 (92) |
| m8 | Minor | Consistency | The state diagram (§7, lines 464–497) lists `ALLOCATED` as `(1, 0)` and `DEFERRED_FREE` as `(1, 0) + in unitsToBeFreed`, but `ALLOCATED` is described as "transient" (line 492). In fact after `@update_ff` commit, a 1-cycle or pipelined FU goes directly to `DEFERRED_FREE` (in `unitsToBeFreed`) within the same edge, while a non-pipelined multi-cycle FU goes to `EXECUTING (1,1)`. The distinction between the "transient" ALLOCATED state visible combinationaly in `@update_once` (via `claimed[]`) and the post-commit DEFERRED_FREE/EXECUTING states should be clarified; otherwise the diagram conflates two concepts. | §7 (464–497) |
| m9 | Minor | Hardware | The `claimed[]` combinational mask (§3.3, lines 141–145) creates a serial dependency between issue slots: slot 1's `getUnit` must see slot 0's `claimed` update combinationally. The spec notes this (line 47) but for `IssueWidth > 2` this creates a slow combinational chain. The free-list bitmap alternative mentioned on line 227 should be recommended as default for `IssueWidth > 2`, not just for `NumFUs > 8`. | §2.1 (47), §3.3 (141–145), §4.1 (227) |
| m10 | Minor | Consistency | The `pipelined[Num_OpClasses]` pool-level summary array (line 164) is labeled "Retained for information; hardware uses per-FU completionPipelined". However, this array is a construction-time constant that is never read by any FUPool output or logic — it is write-only from a hardware perspective. Either remove it or label it explicitly as an unused/debug constant. | §3.5 (164) |
| m11 | Minor | Correctness | Lines 133–134 state "getFU() returns funcUnitsIdx[idx] and advances idx ← (idx + 1) mod size. It does NOT check unitBusy". This describes the gem5 C++ `FUIdxQueue::getFU()` which mutates `idx`. In the CL spec, there are TWO distinct operations: the combinational `getFU_peek_next()` (which must NOT mutate the registered `idx`) and the registered advance via `next_idx_after` in `@update_ff`. Using the name `getFU()` for the combinational peek is misleading given it shares a name with the mutating C++ method. | §3.2 (133–134) |

---

## 1. Coverage Analysis

### 1.1 Covered Functionality

The CL spec covers the core FUPool functions:
- **Allocation (`getUnit`)** with round-robin selection, busy-skip, and multi-issue support via `claimed[]`.
- **Free (`freeFU`)** via deferred end-of-cycle drain through `unitsToBeFreed`.
- **Completion signaling** via per-FU down-counters and combinational zero-detect.
- **Squash (full pipeline flush)** with eager-free and `unitsToBeFreed` filtering.
- **Interface signals**: allocation request/response, free request, squash request, completion output.
- **Design parameters** and reset values.
- **State machine lifecycle** per FU.

The spec also adds a number of deliberate hardware improvements over gem5 C++:
- Per-FU `completionPipelined` (instead of pool-level conservative flag), per gem5 spec §2.4.
- `fu_actual_latency` output for tighter IQ wakeup scheduling.
- Registered completion counters instead of event-driven model.
- `fu_alloc_fu_pipelined` per-FU flag returned at allocation.

### 1.2 Missing Items

| Missing Item | Severity | Details |
|--------------|----------|---------|
| **Pipelined-FU multiple in-flight support** | Critical (C1) | The single per-FU completion state cannot track two ops simultaneously in a pipelined FU. For `opLatency > 1` pipelined FUs (e.g., a pipelined FP multiplier with latency=3), back-to-back allocation overwrites the countdown of the previous op. No mechanism (shift register, per-pipeline-stage tag FIFO, or IQ-managed event queue) is specified. |
| **`squash_match[]` definition** | Critical (C2) | The combinational squash-match wire used in counter logic (line 261) is not declared or defined. |
| **Multi-completion buffer & arbitration** | Major (M4) | Overflow completions (when more than `CompletionWidth` counters hit zero in a cycle) are mentioned but not specified. |
| **`getFU_peek_next()` / `next_idx_after()` semantics** | Major (M1) | Essential helper functions for round-robin are undefined. |
| **`pick_free_pending_slot()` semantics** | Major (M2) | Pending-buffer slot management is undefined. |
| **Construction algorithm** | Minor (m1) | Populating `capabilityMatrix`, `fuPerCapList.funcUnitsIdx`/`size`, and pool-level arrays from `FUDesc`/`OpDesc` is not specified. |
| **`takeOverFrom()`** | Omitted (justified) | Empty method in C++ (fu_pool.hh:206), simulation-only for CPU handover; correct to omit. |
| **`isDrained()`** | Omitted (justified) | Simulation drain method (fu_pool.cc:247); correct to omit per gem5 spec §3.6 line 557–561. |
| **`size()`** | Omitted (justified) | Returns `numFU`; compile-time constant in hardware (gem5 spec §3.6 line 563–567). |
| **`dump()`** | Omitted (justified) | Debug-only printing (fu_pool.cc:212–244). |
| **`funcUnits[]` vector** | Omitted (justified) | C++ stores `FuncUnit*` objects for debug names; hardware uses ROM (gem5 spec §3.6 line 575–579). |
| **`isCapable()` standalone query** | Omitted (acceptable) | Covered by `fu_alloc_no_capable` response; a separate pre-check is not needed because `NoNeedFU` is handled by the IQ before calling `getUnit`. |
| **`getOpLatency()` / `isPipelined()` standalone queries** | Omitted (acceptable) | These values are returned in the `getUnit` response as `fu_op_latency` and `fu_alloc_fu_pipelined`. This is a deliberate interface consolidation that improves upon gem5 C++ (where IQ makes separate method calls). |
| **Thread ID (`completionTid`) for per-thread SMT squash** | Omitted (documented) | Noted as optional extension (line 92); correctly flagged as SMT-only. |

---

## 2. Correctness Analysis

### 2.1 Critical: Pipelined FU Back-to-Back Allocation Corrupts Completion State (C1)

**Lines:** §3.4 (147–156), §4.1 (216–220), §4.3 (260–279)

The CL spec allocates a single `completionCounter`, `completionActive`, `completionSeqNum`, and `completionPipelined` per FU. For non-pipelined FUs this is correct — only one op can be in flight at a time, and `unitBusy=1` prevents re-allocation until completion.

For pipelined FUs:
- `unitBusy` is set to 1 at `@update_ff` commit (step 0, line 213).
- For pipelined/1-cycle, `freeFU` is called same-cycle and `unitBusy` is cleared at step 3 (line 248). So in cycle N+1 the FU is visible as free.
- But for pipelined FUs with `opLatency > 1`, lines 216–218 set `completionActive=1` and load `completionCounter = opLatency − 1`.
- In cycle N+1 the FU is free (`unitBusy=0`) but `completionActive=1` and the counter is still counting.
- If a new op is allocated to this FU in cycle N+1 (back-to-back), step 0 overwrites `completionSeqNum`, `completionPipelined`, `completionCounter`, and `completionActive` with the new op's state.
- The previous op's countdown is lost. Its completion will never fire, and when the counter reaches 0 it will report the new op's `seqNum`.

**Concrete trace (pipelined FU, latency=3, back-to-back issue):**

| Cycle | Event | unitBusy | cActive | cCounter | cSeqNum |
|-------|-------|----------|---------|----------|---------|
| N     | Issue op A (seq=100); `freeFU(0)` same cycle | 0 (pre-edge) | 0 | X | X |
| N→N+1 step 0 | alloc commit | **1** | **1** | **2** | **100** |
| N→N+1 step 3 | free-drain | **0** | 1 | 2 | 100 |
| N+1   | `fu_complete_valid`=0 (c=2); Issue op B (seq=101); `freeFU(0)` | 0 | 1 | 2 | 100 |
| N+1→N+2 step 0 | alloc commit (overwrites!) | **1** | **1** | **2** | **101** |
| N+1→N+2 step 2 | counter (reads *old* cActive=1, cCounter=2 under non-blocking; or reads cCounter=2 if step 0 uses blocking `=`) | 1 | 1 | 1 or decremented | 101 |
| N+1→N+2 step 3 | free-drain | **0** | 1 | 1 | 101 |
| N+2   | counter reads 1, valid=0 | 0 | 1 | 1 | 101 |
| N+2→N+3 step 2 | counter → 0 | 0 | 0 | 0 | 101 |
| N+3   | **`fu_complete_valid` fires with seq=101 (op B)** at N+3, which is 2 cycles after B's issue (should be N+4). Op A's completion at N+3 (correct for A) is **lost**. |

This results in:
1. Op A's dependents never woken up (or woken up one cycle early with wrong tag).
2. Op B's dependents woken up one cycle too early.
3. Writeback ordering and scoreboard updates may be corrupted.

**Gem5 C++ behavior:** In gem5 this is not a problem because `FUCompletion` events are independent heap-allocated events carrying their own `DynInstPtr`; the FUPool has no per-FU completion state at all (`inst_queue.cc:960–963` schedules separate events per op). The FUPool only tracks `unitBusy` for non-pipelined FUs (via the IQ calling `freeUnitNextCycle` only at completion for non-pipelined, and at issue for pipelined).

**Resolution options:**
1. **(Recommended — matches gem5 IQ architecture)** Move multi-cycle completion timing out of the FUPool. FUPool only manages `unitBusy` for non-pipelined FUs (allocated at issue, freed by FUPool at completion). For pipelined FUs, `unitBusy` is cleared at end of issue cycle (already specified) and the FUPool does NOT track their completion — the IQ/IEW schedules completion via a separate mechanism (e.g., a completion event FIFO indexed by issue slot, or a shift register per pipelined FU). The CL spec's `fu_complete_valid` should only fire for non-pipelined FUs; pipelined-FU completion is signaled by the IQ/Execute pipeline.
2. Add a per-FU completion FIFO/shift-register of depth equal to `maxOpLatency` for pipelined FUs. This increases state but keeps completion in FUPool.
3. Acknowledge that this CL implementation only supports non-pipelined multi-cycle FUs and single-cycle pipelined FUs (which is the common case for integer ALUs), and document the limitation.

Given that the common `IntAluOp` has `opLatency=1` (line 105, no counter activated), the bug only affects pipelined FPU/divider-like units with latency > 1. However, it is still a critical correctness bug for those configurations.

---

### 2.2 Critical: Undefined `squash_match[fu]` Signal (C2)

**Lines:** §4.3 (261), §4.4 (299–315)

Line 261 uses `!squash_match[fu]` as a gate in the counter-decrement loop:
```
if completionActive[fu] && !squash_match[fu]:
```

`squash_match` is never declared in §3 (Internal Data Structures) or §4.4. It must be a combinational signal computed as:
```
squash_match[fu] = pending_squash.valid &&
                   (completionSeqNum[fu] > pending_squash.seqnum) &&
                   unitBusy[fu]
```
(i.e., the FU is busy and belongs to a squashed instruction). The purpose is to prevent step 2 from decrementing/completing a FU that step 1 is about to squash-eager-free.

Under the spec's stated non-blocking semantics (line 258), step 2 reads the *old* register values — it cannot see step 1's writes to `completionActive`/`unitBusy`. Therefore, without the combinational `squash_match` gate, step 2 would:
- Decrement counters for FUs that step 1 is zeroing (harmless idempotency aside from wasting power).
- Worse: detect `completionCounter[fu] == 0` for a FU that is being squashed but was already at zero, causing spurious `completionActive` clear and non-pipelined `unitBusy` clear concurrent with step 1's squash clear. This is idempotent for the registers but drives `fu_complete_valid=1` (combinationally) for a squashed instruction (see M3).

**Fix:** Add `squash_match[NumFUs]` to §3 (e.g., as a combinational wire in §3.3 or §3.4) with the equation above. Gate `fu_complete_valid[fu]` with `!squash_match[fu]` as per gem5 spec line 486.

---

### 2.3 Major: Undefined Helper Functions `getFU_peek_next()` and `next_idx_after()` (M1)

**Lines:** §4.1 (189–205, 222)

The combinational busy-skip loop (lines 191–194) calls `getFU_peek_next()` to advance a temporary pointer without mutating the registered `idx`. Line 222 advances the registered RR pointer via `fuPerCapList[oc].idx ← next_idx_after(fu, oc)`. Neither function is defined.

For correct round-robin (matching gem5 C++ `FUIdxQueue::getFU()` at `fu_pool.cc:66–74`, which advances the real `idx` on every call including busy-skips), these must be:

```
# Combinational helper (does not modify registered idx):
# Given a combinational temporary pointer tmp_idx pointing to a FU that was just
# examined (busy), advance tmp_idx to (tmp_idx + 1) mod size and return funcUnitsIdx[tmp_idx].
def getFU_peek_next(opClass, tmp_idx):
    next_tmp = (tmp_idx + 1) % fuPerCapList[opClass].size
    return (next_tmp, fuPerCapList[opClass].funcUnitsIdx[next_tmp])

# @update_ff RR pointer update:
# Set the registered idx to the position immediately after the allocated fu
# in the circular queue (i.e., one past fu's position in funcUnitsIdx[]).
def next_idx_after(fu, opClass):
    pos = position of fu in fuPerCapList[opClass].funcUnitsIdx[0..size-1]
    return (pos + 1) % fuPerCapList[opClass].size
```

Without this definition, implementers may:
- Forget to advance past skipped busy FUs, causing the RR pointer to reset to the same position (breaking fairness, causing the same busy FU to be checked first every cycle).
- Use the registered `idx` in `getFU_peek_next()` (as a mutating call), corrupting the RR pointer combinationaly.
- Miscalculate `next_idx_after` as simply `(idx + 1) mod size` instead of advancing past the allocated FU.

---

### 2.4 Major: Undefined `pick_free_pending_slot()` (M2)

**Lines:** §3.6 (170), §4.1 (198), §4.2 (235)

`pending_alloc[IssueWidth]` and `pending_free[IssueWidth]` are arrays of depth `IssueWidth`. The spec states "The interface is logically replicated per issue slot" (line 47) and "The IQ MUST call getUnit in issue-slot order" (same line), but `pick_free_pending_slot()` suggests dynamic allocation.

The @update_ff processing loop iterates `for slot in 0..IssueWidth-1 in order` (line 209). If slots are dedicated (issue slot `i` always uses `pending_alloc[i]`), then:
- `pick_free_pending_slot()` should simply return the calling slot index.
- Failed allocations (`NoCapableFU`/`NoFreeFU`) do not write to any `pending_alloc[slot]` (which is already invalid/valid=0 from the previous cycle's clearing).
- The `claimed[]` mask correctly prevents double allocation when later slots see earlier slots' claims.

If slots are dynamically picked, the ordering in `@update_ff` (0..IssueWidth-1) may not correspond to the order of getUnit calls, breaking the RR pointer serialization.

**Fix:** Either (a) remove `pick_free_pending_slot()` and use a dedicated slot per issue port (recommended, simplest), clearly stating the 1:1 mapping; or (b) specify how slots are allocated and how order is preserved for same-op-class serialization.

---

### 2.5 Major: `fu_complete_valid` Not Gated by Squash (M3)

**Lines:** §2.5 (96–107), §4.3 (275), §4.4 (317), §5.4 (382)

The CL spec equation for completion output is:
```
fu_complete_valid[fu] = completionActive[fu] && (completionCounter[fu] == 0)
```
(line 275). There is no `&& !squash_match[fu]` term.

Lines 317 and 382 explicitly state that a completion firing in the same cycle as a squash "MAY still assert fu_complete_valid" and "the IQ ignores it via isSquashedInIQ".

The gem5 spec (line 486) takes the opposite approach:
> "When both a squash (`fu_squash_valid = 1`) and a completion event (counter reaches 0) occur in the same cycle for the same FU, **squash takes priority**. The completion counter is cleared, `completionActive` is set to `false`, `unitBusy` is cleared (eager free), and **`fu_complete_valid` is NOT asserted for the squashed FU**."

This is a correctness issue for two reasons:
1. If `fu_complete_valid` fires for a squashed instruction, the IQ must filter it. But writeback/scoreboard wakeup logic that runs combinationally off `fu_complete_valid` may wake dependents before the IQ's squash filter runs, creating unnecessary (and potentially incorrect) wakeup activity. More seriously, if the completion triggers a cache/register access before squash filtering, there could be power/performance issues.
2. More importantly, if C1 (pipelined FU back-to-back) is fixed by the recommended approach of moving pipelined completion out of FUPool, spurious completion assertions for non-pipelined FUs could trigger a writeback for a squashed instruction's result, corrupting the scoreboard if the IQ filter has any bypass path.

**Fix:** Gate `fu_complete_valid` with `!squash_match[fu]`:
```
fu_complete_valid[fu] = completionActive[fu] && (completionCounter[fu] == 0) && !squash_match[fu]
```
This matches the gem5 spec and is trivial to implement combinationally.

---

### 2.6 Major: Multi-Completion Overflow Not Specified (M4)

**Line:** §2.5 (107)

Line 107 states:
> "When multiple counters reach zero in the same cycle, the completion bus is `CompletionWidth = Min(IssueWidth, NumFUs)` slots wide; overflow completions are buffered internally and serialized across subsequent cycles."

There is no specification of:
- The completion buffer structure (FIFO depth, data fields: `fu_idx`, `seqnum`, `free_fu`).
- How to select which `CompletionWidth` completions to output this cycle vs. buffer (priority: e.g., lowest fu_idx, oldest issue, RR).
- How buffered completions are drained across cycles (how many per cycle, priority between fresh completions and buffered ones).
- When non-pipelined FUs are freed: at counter-zero (when `fu_complete_valid` first asserts) or when the completion is actually output (serialized). If the former, the FU is free before its completion is signaled, allowing reallocation but losing the completion event if not buffered. If the latter, the FU remains busy until serialization completes, wasting FU cycles.
- Buffered completion interaction with squash: buffered entries for squashed instructions must be dropped.

The gem5 spec covers this at length (lines 501–515), including worst-case drain analysis. The CL spec should at minimum specify a buffer depth, arbitration policy, and FU-free timing.

**Minimal fix:** Specify a small completion FIFO (depth ≥ `IssueWidth`) and:
- Non-pipelined FU `unitBusy` is cleared when `fu_complete_valid` is *output* (not when counter hits 0), to avoid FU leak if the completion is buffered.
- Fresh completions and buffered completions are merged in a priority encoder each cycle.
- Squash flushes buffered entries matching `completionSeqNum > squash_seqnum`.

Or, for simplicity (as suggested in gem5 spec line 507), adopt Option 2 (single completion slot, serialized) for `IssueWidth=1` configurations, and document this constraint.

---

### 2.7 Major: @update_ff Semantics Ambiguity (M5)

**Lines:** §1.1 (27–31), §4.3 (258–259), §5.5 (395–401)

Line 258 says:
> "@update_ff reads CURRENT (old) registered values; writes produce next-cycle values. So a counter freshly loaded this edge (by §4.1) is NOT decremented again this edge."

This implies non-blocking (`@=` in PyMTL3) semantics. However, the pseudocode throughout §4 uses `←` which, if rendered as Python `=` in an `@update_ff` block, would use blocking semantics where later statements see earlier writes.

The ordering rules in §5.5 (lines 395–401) rely on non-blocking semantics for arbitration correctness:
- Line 401: "Squash reads OLD completionSeqNum: A freshly-allocated FU is NOT matched by squash in the same edge" — this is only true under non-blocking semantics.
- Step 2 (counter) needs to skip FUs squashed by step 1; this is achieved via `squash_match` (C2) rather than by reading step 1's writes.
- Step 0 and step 3 writes to `unitBusy` (set then clear for pipelined issue) resolve to 0 because step 3 writes last (last-write-wins under non-blocking semantics, which is independent of statement order and depends only on which write is "final").

Wait — actually under non-blocking semantics, multiple writes to the same register have undefined precedence in standard Verilog (multiple drivers), but in PyMTL3 the last @= assignment in execution order wins. So statement order DOES matter even under non-blocking semantics. The spec is aware of this (lines 395–401). But the key issue is: under non-blocking semantics, all READS get the old values; under blocking semantics, reads get the most recently written value.

**Fix:** State explicitly that all `←` assignments in `@update_ff` use PyMTL3 non-blocking assignment (`@=`); all reads within `@update_ff` return the value at the start of the cycle (before any `@update_ff` writes); when multiple steps write the same register, the later (higher-numbered) step's write takes effect for the next state.

---

### 2.8 Major: LatencyWidth Formula Justification Is Incorrect (M6)

**Line:** §8 (509)

Line 509 says:
> "LatencyWidth: `ceil(log2(max(maxOpLatencies[c]) + 1))` (typically 4–6 bits). **Positive CL improvement over gem5** (§5.5/§6 uses `ceil(log2(maxLat))`, which undercounts when `maxLat` is a power of 2 — e.g., `maxLat=32` needs 6 bits, gem5's 5 bits represent only 0–31)."

This criticism is misleading. The gem5 spec's `LatencyWidth = ceil(log2(maxLat))` sizes the *counter*, whose maximum value is `maxLat − 1` (0..maxLat−1). For `maxLat=32`, counter max = 31 = `0b11111`, which fits in 5 bits. The gem5 spec is correct for counter-only width.

The CL spec uses `LatencyWidth` for three things:
1. `completionCounter` (values 0..maxLat−1) → needs ceil(log2(maxLat)).
2. `fu_op_latency` output (values 1..maxLat) → needs ceil(log2(maxLat+1)).
3. `fu_actual_latency` output (values 1..maxLat) → needs ceil(log2(maxLat+1)).
4. `capabilityMatrix[i][j].opLatency` ROM entries (values 1..maxLat) → needs ceil(log2(maxLat+1)).

So the CL +1 is correct for a *shared* width parameter covering both counter (0..maxLat−1) and latency values (1..maxLat). But the text incorrectly attributes this to a gem5 bug; it is a CL-specific sizing choice due to the shared parameter.

**Fix:** Reword: "LatencyWidth is sized to accommodate both the completion counter (range 0..maxLat−1) and latency outputs/ROM entries (range 1..maxLat), requiring `ceil(log2(maxLat+1))` bits. This is a CL-specific choice for a shared width parameter; a design that uses separate widths for counters and latency outputs may use `ceil(log2(maxLat))` for the counter."

---

### 2.9 Minor Issues

**m1 — Construction algorithm not specified (line 119, 132):** CL spec says "All instances of the same FUDesc type share identical capability rows" (line 119) and "Entries [size .. FUQueueDepth−1] are don't-care" (line 135) but doesn't show how `funcUnitsIdx`, `size`, `capabilityMatrix`, `capabilityList`, `maxOpLatencies`, and `pipelined[]` are populated from `FUDesc`/`OpDesc`. The gem5 spec has detailed pseudocode (§2.11). CL implementers need this.

**m2 — Naming inconsistency `NumFUs` vs `numFU`:** The C++ code, gem5 spec, and parts of the CL spec use `numFU`; §8 uses `NumFUs`. Pick one. `NumFUs` (capitalized) is more consistent with other parameters like `Num_OpClasses` and `IssueWidth`.

**m3 — While loop not bounded (lines 191–194):** The while loop iterates until it finds a free FU or wraps. In hardware this is a combinational loop of length up to `size`. For synthesis, this must be implemented as a fixed-iteration priority search. The spec mentions the bitmap alternative (line 227) but should explicitly state that the while loop is an algorithmic description and must be unrolled/priority-encoded in hardware, with a bounded iteration count.

**m4 — Spurious completions at squash boundary (line 317–319):** The spec notes that completions may fire in the same cycle as squash and that IQ filters them. Combined with M3 (no `squash_match` gate), this means spurious completions always fire for FUs whose counter reaches 0 in the squash cycle. Adding the `squash_match` gate eliminates this.

**m6 — `completionCounter` stale value note (line 153 vs 533):** The spec notes that `completionSeqNum` retains stale values until next allocation (line 153), and that `completionActive=0` gates reads. The same property applies to `completionCounter` — it may hold stale values from previous allocations. A brief note similar to line 153 would prevent reader confusion.

**m8 — State diagram conflates ALLOCATED and DEFERRED_FREE (lines 489–495):** Both `ALLOCATED` and `DEFERRED_FREE` encode `(unitBusy=1, completionActive=0)`. ALLOCATED is "transient" (combinational `claimed[]` before @update_ff commit), while DEFERRED_FREE is post-commit for pipelined/1-cycle. The diagram should show ALLOCATED as a combinational-only state in `@update_once` (claimed but not yet committed), with a commit edge to DEFERRED_FREE/EXECUTING at @update_ff.

**m10 — Unused `pipelined[Num_OpClasses]` (line 164):** The pool-level `pipelined[]` array is a read-only constant but no FUPool logic or output reads it (per-FU `completionPipelined` is used for `fu_complete_free_fu`). Either document that it may be removed (eliminating a constant array) or label it as a debug/informational constant that is not used by hardware.

**m11 — Confusing naming of getFU (lines 133–134):** The spec says "getFU() returns funcUnitsIdx[idx] and advances idx" — but in the CL model, the real (mutating) getFU is split into combinational peek + registered advance. Calling the peek "getFU" is confusing given the C++ method mutates state.

---

## 3. Consistency Analysis

### 3.1 Consistency with O3_Execution_Spec.md

**Consistent items:**
- Line 254 of the parent spec states "FUPool fires `fu_complete` at cycle N+opLatency" and documents this as a 1-cycle deliberate shift from gem5 per ADR 0002. The CL spec (lines 283, 357, table 361–366) is consistent with this.
- Parent spec §3.2 (Issue Flow) says FU allocation happens via `FUPool.getUnit` and pipelined FUs are freed immediately. CL spec matches.
- Parent spec §5.6 (FU Completion) matches CL §2.5: FUPool asserts `fu_complete_valid`, IQ processes completion, FUPool frees non-pipelined FUs.
- Parent spec §5.8 (Squash) says FUPool frees all in-flight FUs on full pipeline flush; CL §4.4 matches.

**Inconsistencies:**
- Parent spec does not specify how pipelined multi-cycle FU completion is timed relative to IQ/Execute, creating ambiguity that feeds into C1 (who tracks pipelined multi-cycle completions?). The parent spec says "For non-pipelined FUs, a registered completion counter is loaded with opLatency" (line 254) but does not discuss pipelined multi-cycle FUs at all.
- Parent spec §2.4 (FUPool Internal Data Structures) lists "Completion counters: Per-FU down-counter tracking remaining cycles for multi-cycle non-pipelined ops" (emphasis added), but the CL spec (lines 216–218) loads the counter for ALL `opLatency > 1` including pipelined. This contradicts the parent spec's implication that counters are only for non-pipelined ops. This is the root of C1 — the parent spec correctly scopes counters to non-pipelined, but the CL spec extends them to pipelined without adding multiple-slot support.

### 3.2 Internal Consistency

- **Completion timing table (lines 361–366):** Internally consistent with the trace analysis. `opLatency=2` fires at N+2, `opLatency=3` at N+3, etc.
- **@update_ff ordering (§5.5, lines 388–401):** The ordering rationale correctly identifies the last-write-wins behavior for pipelined alloc+free (line 390), squash vs completion (line 392), and free-enqueue + squash filter (line 393). This is internally consistent if non-blocking semantics are clarified (M5) and `squash_match` is defined (C2).
- **Response encoding table (lines 63–68):** Mutually exclusive encoding for allocation response is correct and clear.
- **State encoding table (lines 489–495):** The `(unitBusy, completionActive)` encoding is consistent with the lifecycle described in §6, except for the ALLOCATED/DEFERRED_FREE conflation (m8).

### 3.3 Consistency with gem5 spec

- The 1-cycle completion timing shift (CL: N+opLatency vs gem5 spec: N+opLatency−1) is explicitly documented (line 283) and acknowledged as a deliberate CL adaptation per ADR 0002.
- Per-FU pipelined tracking (vs pool-level) is consistent with gem5 spec §2.4.
- `fu_actual_latency` output is consistent with gem5 spec §3.2.
- **Inconsistency:** Spurious-completion-during-squash policy (CL allows it, gem5 spec suppresses it — M3).
- **Inconsistency:** `LatencyWidth` formula criticism (M6) — CL incorrectly claims gem5 is wrong.
- **Missing:** Multi-completion buffer (M4) — gem5 spec covers this thoroughly.

---

## 4. Hardware-Friendliness Analysis

### 4.1 Positive Hardware Design Choices

1. **Registered outputs and explicit state elements:** All state that persists across cycles is clearly identified as registers (`unitBusy`, `completionCounter`, `completionActive`, `completionSeqNum`, `completionPipelined`, `fuPerCapList[c].idx`, `unitsToBeFreed`, `pending_*`). The ROMs (`capabilityMatrix`, `capabilityList`, `maxOpLatencies`, `pipelined`, `funcUnitsIdx`, `size`) are clearly marked read-only after construction.
2. **Combinational `@update_once` / registered `@update_ff` separation:** The split between same-cycle combinational responses and next-cycle registered commits is a clean CL/RTL pattern.
3. **Round-robin fairness:** Per-op-class circular queue provides fairness without a priority encoder.
4. **Per-FU flat (non-bit-packed) `unitBusy`:** Line 141 correctly notes that flat 1-bit-per-FU storage enables independent write enables per FU (important for parallel allocation).
5. **No combinational loops in main data path:** Provided the busy-skip loop is implemented as a priority encoder/unrolled mux, there are no combinational loops.

### 4.2 Hardware Issues

| Issue | Severity | Details |
|-------|----------|---------|
| Pipelined-FU multi-in-flight (C1) | Critical | Single counter per FU is insufficient for pipelined FUs > 1 cycle latency; needs shift register / FIFO or architectural change. |
| Combinational while loop (m3) | Minor | The busy-skip loop must be unrolled/priority-encoded; variable-latency loops are not synthesizable as written. |
| `claimed[]` serial dependency (m9) | Minor | For `IssueWidth > 2`, the chain of `claimed[]` updates across issue slots is a slow path; the free-list bitmap should be default. |
| Multi-cycle squash not addressed (m5) | Minor | For `NumFUs > 16`, single-cycle squash over all FUs may not close timing; gem5 spec discusses multi-cycle squash as an extension. |
| Multi-completion buffer (M4) | Major | Overflow completions need a hardware buffer and arbitration; absent as specified. |
| `pending_alloc`/`pending_free` write ports | Observation | For `IssueWidth = N`, the `pending_alloc/pending_free` commit requires up to N write ports on `unitBusy` and completion state files. The gem5 spec (line 855) recommends time-multiplexing to 1 write port; the CL spec doesn't address port budgeting. |
| `squash_match[]` as NumFUs-wide comparison | Observation | Full-width SeqNum comparison for all NumFUs FUs every squash cycle is expensive; the gem5 spec discusses truncated SeqNum (lines 830–833) and CAM-based squash (line 488). The CL spec mentions the truncation option (line 156) briefly but doesn't develop it. |

### 4.3 Combinational Loop Analysis

- **No inherent combinational loops** provided `squash_match` is combinationally derived from `pending_squash` (register) and `completionSeqNum`/`unitBusy` (registers). All combinational outputs (`fu_alloc_*`, `fu_complete_*`) depend only on register state and combinational inputs.
- The busy-skip `while` loop is algorithmic, not a feedback loop — it can be implemented as a parallel priority encoder.
- The `claimed[]` mask creates a same-cycle dependency between issue ports but is a feed-forward path (not a loop), since later slots only read earlier slots' `claimed` bits.

---

## 5. Conciseness Analysis

### 5.1 Strengths
- Core data structures (§3) and functionalities (§4) are clearly organized.
- Timing diagrams (§5) provide concrete cycle-by-cycle traces.
- The state diagram (§7) is a good quick reference.

### 5.2 Extraneous / Misplaced Content

| Content | Location | Issue |
|---------|----------|-------|
| C++ line-level citations (e.g., "matches gem5 C++ behavior (fu_pool.cc:187)") | Line 47, 145, etc. | Useful for cross-referencing during spec development but adds clutter to the implementation spec. Consider moving to a separate design-notes appendix. |
| ADR 0002 embedded paragraph | Line 283 | The ADR explains the 1-cycle shift rationale; it is a historical design decision that could be referenced rather than quoted at length. |
| `fuPerCapList` width note about `ceil(log2)` for non-power-of-2 | Line 130 | Pedagogical but verbose; a single sentence in §8 would suffice. |
| Area optimization note on SeqNum truncation | Line 156 | Implementation-specific optimization; better placed in a design-notes section than inline in data structure definitions. |
| Multi-issue free-list bitmap optimization essay | Lines 47, 227 | Repeated twice (§2.1 and §4.1); consolidate once in a "Hardware Alternatives" subsection. |
| Long SMT extension discussion | Lines 92, 292–293 | A paragraph describing the SMT limitation is appropriate; the current spec has multiple overlapping discussions (line 92, 292, 460) that should be consolidated. |
| gem5 deviance discussions | Spread throughout | The C1 aside about "freeUnitOnCompletion" removal (line 285), repeated pipelined-vs-non-pipelined essays (lines 145 in gem5 spec vs inline in CL), and pool-level-pipelined descriptions add length. Once an interface change is decided (e.g., FUPool owns busy bit), it does not need to be re-explained in multiple places. |

### 5.3 Missing Content That Should Be Added
- Pseudocode for populating ROM/queue structures from `FUDesc`/`OpDesc` (m1).
- Formal definitions of `getFU_peek_next()`, `next_idx_after()`, `pick_free_pending_slot()` (M1, M2).
- Definition of `squash_match[]` (C2).
- Multi-completion buffer specification (M4).
- Clear @update_ff semantics statement (M5).
- Completion bus interface: multi-completion output encoding (a table of per-slot signals similar to allocation request/response).

---

## 6. Recommendations Prioritized by Fix Order

**Before CL implementation begins (blocking issues):**
1. Resolve C1 (pipelined multi-cycle FU tracking). Decide whether to:
   - (a) Restrict `completionCounter`/`Active`/`SeqNum`/`Pipelined` to non-pipelined FUs only, and move pipelined multi-cycle completion timing to the IQ/IEW (recommended; matches parent spec §2.4 which scopes counters to non-pipelined).
   - (b) Add per-FU completion FIFOs for pipelined FUs.
2. Add `squash_match[fu]` definition and gate `fu_complete_valid` with `!squash_match[fu]` (C2, M3).
3. Define `getFU_peek_next()`, `next_idx_after()`, and `pick_free_pending_slot()` (M1, M2).
4. Clarify `@update_ff` uses non-blocking `@=` semantics (M5).

**Should fix before finalizing spec:**
5. Specify multi-completion buffering (M4) or restrict to single-slot serialization for `IssueWidth=1` only.
6. Fix LatencyWidth justification text (M6).
7. Add construction pseudocode for ROM/queue initialization (m1).
8. Standardize naming (`NumFUs` vs `numFU`) (m2).

**Nice to have:**
9. Add note about while-loop unrolling for hardware (m3).
10. Consolidate repeated design notes/ADR/cross-references into a Design Notes section to improve readability (m7).
11. Clarify state diagram ALLOCATED vs DEFERRED_FREE distinction (m8).
12. Remove or clearly label unused `pipelined[Num_OpClasses]` constant (m10).
13. Add completion-port write-port budgeting note.

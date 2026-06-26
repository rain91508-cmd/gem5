# MemDepUnit Block — Spec Review

> **CL spec:** `src/cpu/pyo3/docs/block_spec_cl/MemDepUnit_Block_Spec.md` (567 lines)
> **gem5 spec:** `src/cpu/pyo3/docs/block_spec_gem5/MemDepUnit_Block_Spec.md` (~1700+ lines)
> **Parent spec:** `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md` (591 lines)
> **C++ sources verified:** `src/cpu/o3/mem_dep_unit.{hh,cc}`, `src/cpu/o3/store_set.{hh,cc}`
> **Sibling specs cross-checked:** IQ, IEW, LSQ, Commit (`block_spec_cl/`)
>
> **Reviewer notes:** All control/data-flow claims were verified by direct inspection of the C++ source (line numbers cited inline). Cross-block timing claims verified against IQ, IEW, LSQ, and Commit CL specs.

---

## Summary

**Verdict: PASS WITH MINOR ISSUES.**

The CL spec is a well-organized, hardware-friendly, and largely faithful re-expression of the gem5 MemDepUnit/StoreSet design. It covers all functional surfaces (insert / insertNonSpec / insertBarrier / regsReady / completeInst / issue / violation / squash / reschedule / replay / nonSpecInstReady / pushWakeup / takeOverFrom), correctly captures the StoreSet SSIT+LFST predictor semantics, and explicitly calls out the HW deviations (bounded `dependInsts` via `MaxMemDependents`, fixed entry pool, saturating `memDeps`, `StallTimeout`, per-thread isolation, `SeqNumWidth`=32). Timing is cleanly aligned with IQ (MDU pushes a registered wakeup that IQ observes one cycle later, totalling 2 cycles from event to issue-eligible — consistent with IQ §5.3).

The most important issue is **Major** and concerns **stale `dependInsts` references after entry reuse**: the CL spec's `state_squashed[dep_idx]` check in `wakeDependents` is insufficient when squashed entries are freed back to the pool and reallocated to a new instruction (whose `squashed` flag is 0). The C++ code avoids this because `MemDepEntry` is held alive by a `shared_ptr` retained in `dependInsts`, so a reused C++ entry is a *different object* from the stale reference. The HW model uses indexed pool slots, so a freed-and-reused slot index silently aliases the stale dependent list. The fix is to store `{seqnum, slot_idx}` pairs in `dependInsts` (or to use a per-entry generation tag) and to verify the producer's seqnum before waking.

The remaining issues are Minor or Nit and concern: (a) `issue()` not checking `validLFST[ssid]` before the LFST comparison (safe in current call path but a latent hazard), (b) an unused `pc` argument in the `issue()` method signature, (c) ambiguous "Per-slot valid bit or count field" wording for `dependInsts`, (d) the `insertStore` pseudocode comment about capturing `valid_entry` before `checkClear` without showing the capture explicitly, and (e) the absence of a StoreSet state-transition summary table and a statistics section (the latter being an appropriate CL omission).

---

## 1. Coverage

**Verdict: PASS.**

The CL spec covers all functional surfaces present in the gem5 spec and the C++ source:

| gem5 / C++ surface | CL spec location | Coverage |
|---|---|---|
| `insert(load/store)` | §3.1 | ✅ Loads + stores, SSIT lookup, LFST update, dep registration, `instList` insert |
| `insertNonSpec` | §3.2 | ✅ Skip dep registration, wait for Commit release |
| `insertBarrier` (read/write/htm) | §3.3 | ✅ Inserts into `loadBarrierSNs` / `storeBarrierSNs`; HtmCmd inserts into both |
| `regsReady` | §3.4 | ✅ Sets `regsReady`, decrements `memDeps`, pushes wakeup when 0 |
| `completeInst` | §3.5 | ✅ Removes from `memDepHash`, wakes dependents, sets `completed` |
| `issue` | §3.6 | ✅ Forwards to `depPred.issued`, removes from `storeList` |
| `violation` | §3.7 | ✅ Forwards to `depPred.violation` (4 SSID-merge cases) |
| `squash` (multi-cycle walk) | §3.8, §5.x | ✅ Walk FSM, drain `instsToReplay`, depPred squash, barrier SN prune |
| `reschedule` / `replay` | §3.9 | ✅ Replay queue with `StallTimeout` |
| `nonSpecInstReady` | §3.10 | ✅ Releases non-spec inst, evaluates dep, pushes wakeup |
| `pushWakeup` | §3.11 | ✅ Bounded `MDU_WakeupWidth` output, priority arbitration |
| `takeOverFrom` | §3.12 | ✅ Reset barrier SNs, depPred clear |
| StoreSet SSIT/LFST internals | §2.x | ✅ `state_SSIT[]`, `state_LFST[]`, `validLFST[]`, `storeList` CAM, `memOpsPred` clear logic |
| Barrier tracking | §2.x | ✅ `loadBarrierSNs`, `storeBarrierSNs` |
| `calcSSID(PC) = (PC ^ (PC>>10)) % LFSTSize` | §2.x | ✅ Matches `store_set.hh:148` exactly |
| SMT per-thread isolation | §1, §6 | ✅ One MDU per thread; eliminates C++ SMT bug in `store_set.cc:309` |

**Coverage gaps (all Nit, all acceptable for a CL spec):**

1. **No statistics section.** The C++ source defines `insertedLoads`, `insertedStores`, `conflictingLoads`, `conflictingStores` (`mem_dep_unit.cc:110-117`). The CL spec omits these. This is appropriate — performance counters are orthogonal to cycle-accurate behavior — but a one-line note "Statistics counters are not modeled" would make the omission explicit.

2. **No StoreSet state-transition summary table.** The 4-case SSID-merge logic in `violation()` is described in pseudocode (matching `store_set.cc:120-177`) but is not summarized as a transition table. For a CL spec this is fine; for an RTL spec a table would be preferable.

3. **No `completed` field discussion.** The C++ `MemDepEntry` has a `completed` bit (`mem_dep_unit.hh` MemDepEntry class) that is set in `completeInst` and checked in `wakeDependents` to short-circuit double-wake. The CL spec doesn't model it explicitly. This is acceptable because the CL spec's `state_memDeps[]` saturating counter and producer-seqnum verification (once Issue #1 is fixed) make double-wake benign.

4. **No `insertLoad` no-op discussion.** C++ `store_set.cc:193-198` is an explicit no-op. The CL spec simply doesn't mention it, which is correct.

---

## 2. Control / Data Flow Correctness

**Verdict: PASS WITH ONE MAJOR ISSUE.**

The vast majority of control and data flow matches the C++ source. Verified flow-by-flow:

### 2.1 `insert()` (CL §3.1 vs `mem_dep_unit.cc:192-300`)
- ✅ SSIT lookup → `checkInst(PC)` returns LFST SN or 0 — matches `store_set.cc:232-262`.
- ✅ If dependent SN found, look up producer in `memDepHash`, add this inst to producer's `dependInsts`, increment this inst's `memDeps`. Matches C++ `insertLoad`/`insertStore` dep-graph construction.
- ✅ `insertStore` updates LFST[SSID] = store_sn, sets `validLFST[SSID]=1`, inserts into `storeList`. Matches `store_set.cc:200-229`.
- ✅ Barrier SN check (load barrier SNs block stores younger than them; store barrier SNs block loads younger) — matches C++ atomic-if-else priority (load barrier first).
- ✅ `instList[tid]` push_back — matches C++.

### 2.2 `regsReady()` (CL §3.4 vs `mem_dep_unit.cc:347-366`)
- ✅ Sets `regsReady=1`, decrements `memDeps`. If `memDeps==0 && regsReady`, push wakeup. Matches C++.

### 2.3 `completeInst()` (CL §3.5 vs `mem_dep_unit.cc:430-458`)
- ✅ Order of operations: (1) remove from `memDepHash`, (2) walk `dependInsts` decrementing each dependent's `memDeps` and pushing wakeups for those reaching 0, (3) mark `completed`. The C++ source has `wakeDependents` *before* `completed` (verified), and the CL spec preserves this order.
- ✅ `wakeDependents` (CL §3.x vs `mem_dep_unit.cc:461-494`) iterates `dependInsts` and pushes wakeups for newly-ready dependents.

### 2.4 `issue()` (CL §3.6 vs `mem_dep_unit.cc:585-591`)
- ✅ Forwards to `depPred.issued`, which removes from `storeList` and, if the issued SN equals `LFST[SSID]`, invalidates `validLFST[SSID]`. Matches `store_set.cc:265-298`.
- ⚠️ **Minor (Issue #2):** The CL `issue()` pseudocode does not explicitly check `validLFST[ssid]` before comparing `LFST[ssid] == issued_seq_num`. The C++ source does (`store_set.cc:294`: `if (validLFST[store_SSID] && LFST[store_SSID] == issued_seq_num)`). In the current call path this is safe because `issued_seq_num` is always a real store SN (never 0), and `LFST[ssid]` for an invalid entry could in principle hold a stale SN. But omitting the `validLFST` check is a latent correctness hazard and a deviation from the C++.

### 2.5 `violation()` (CL §3.7 vs `store_set.cc:112-178`)
- ✅ All 4 SSID-merge cases match exactly:
  - Neither valid → create new SSID via `calcSSID`, insert both into SSIT.
  - Load valid, store invalid → copy load's SSID to store.
  - Store valid, load invalid → copy store's SSID to load.
  - Both valid → lower SSID wins (the other entry adopts it).
- ✅ Matches C++ lines 120-177.

### 2.6 `squash()` (CL §3.8 vs `mem_dep_unit.cc:523-570` and `store_set.cc:301-328`)
- ✅ Multi-cycle walk FSM described; `instsToReplay` drained; barrier SN sets pruned to entries ≤ squashed_num; depPred.squash walks `storeList` and invalidates `validLFST` for entries with `LFST[idx] > squashed_num`.
- ✅ The C++ `@todo:Fix to only delete from correct thread` SMT bug (`store_set.cc:309`) is **correctly avoided** by the CL spec's per-thread MDU instantiation.

### 2.7 Wakeup arbitration priority (CL §3.11)
- ✅ Priority order: `completeInst` > `regsReady` > `replay` > `nonSpecInstReady`. This is a HW-friendly re-expression; the C++ uses a single `wakeDependents` path but the priority is implied by the order in which IQ calls MDU methods. Consistent.

### 2.8 **MAJOR Issue #1: Stale `dependInsts` references after entry reuse**

**Location:** CL §3.5 (`completeInst` / `wakeDependents`).

**Problem:** The CL spec stores `dependInsts` as a list of **entry indices** (`state_dependInsts[idx]` is a bounded array of dependent slot indices, size `MaxMemDependents`). When an entry is squashed, it is freed back to the free list and can be reused by a subsequent `insert`. The CL spec's `wakeDependents` guards against waking a squashed dependent by checking `state_squashed[dep_idx]`.

This guard is **insufficient**. After the squashed entry is freed and reallocated to a *new* instruction, the new instruction's `squashed` flag is `0`, so `state_squashed[dep_idx]` reads `0` even though the dependent relationship was established with the *old, now-dead* instruction at that slot. The new instruction is unrelated to the producer whose `completeInst` is firing, yet it will receive a spurious `memDeps` decrement (and possibly a spurious wakeup).

**Why C++ doesn't have this bug:** In C++, `MemDepEntry` is held by `shared_ptr`. When a producer's `dependInsts` list contains a `MemDepEntryPtr`, that pointer keeps the *old* entry alive even after the entry is removed from `memDepHash` and `instList`. The old entry is a distinct object from any new entry allocated at the same logical position. There is no slot-reuse aliasing.

**Why HW has this bug:** The CL spec uses a fixed-size entry pool indexed by slot. Free-list reuse means slot index `k` can refer to two different instructions across time. The `squashed` flag lives on the *current* occupant of slot `k`, not on the historical occupant that was added to the producer's `dependInsts`.

**Suggested fix (any one):**
- **(A) Store `{seqnum, slot_idx}` pairs in `dependInsts`.** In `wakeDependents`, look up `state_memDepHash[seqnum]`; if it doesn't resolve to `slot_idx` (i.e., the seqnum is gone, or hashes to a different slot), skip the wakeup. This is the closest analog to the C++ shared_ptr model and is the recommended fix.
- **(B) Per-entry generation tag.** Each entry carries a generation counter incremented on free-list release. `dependInsts` stores `{generation, slot_idx}`; mismatched generation ⇒ skip.
- **(C) Disallow reuse while in any `dependInsts` list.** Keep a "pinned" bit on each entry; the free-list skips pinned entries. This risks free-list exhaustion and is not recommended.

The CL spec should adopt (A) and explicitly document the seqnum-verification step in `wakeDependents` pseudocode.

---

## 3. Consistency (internal + with O3_Execution_Spec + with sibling blocks)

**Verdict: PASS.**

### 3.1 Internal consistency
- ✅ Signal/field names used in §2 (Interfaces/Signals) are consistently referenced in §3 (Functionalities) and §4 (Timing). E.g., `iq_wakeup[MDU_WakeupWidth]`, `state_SSIT[]`, `state_LFST[]`, `state_memDeps[]`, `state_dependInsts[][]`.
- ✅ The 5-Layer decomposition (CalleeIfcCL → pending → @update_once → @update_ff → CallerIfcCL) is applied uniformly.
- ✅ `MaxMemDependents` bound is referenced consistently in §2 (data structures), §3 (functionalities), §6 (parameters).

### 3.2 Consistency with `O3_Execution_Spec.md` (parent)
- ✅ §2.3 of the parent spec describes the MemDepUnit's internal data structures at a high level (SSIT, LFST, memDepHash, dependInsts, instList, barrier SNs, replay queue). The CL spec's §2 expands these consistently — no contradictions.
- ✅ §5.5 of the parent spec describes the "Memory Dependence Resolution" event. The CL spec's §4 (Timing) and §5 (Data Flows) operationalize this event consistently. MDU's 2-cycle total latency (event → IQ select-eligible) matches the parent's high-level description.

### 3.3 Consistency with sibling CL specs

**IQ (`IQ_Block_Spec.md`):**
- ✅ IQ §2.3 defines `mdu_wakeup` CalleeIfcCL taking `seqnum: SeqNumWidth` and setting `mem_deps_ready`. Matches MDU's `iq_wakeup[]` CallerIfcCL output.
- ✅ IQ §5.3 states "MDU wakeup → select-eligible: 1 cycle." Combined with MDU's 1-cycle registered output (§4 of MDU spec), total = 2 cycles. Consistent.
- ✅ IQ calls `memDepUnit[tid].insert/insertNonSpec/insertBarrier/completeInst/issue/violation/reschedule/replay/squash/nonSpecInstReady` — all present in MDU §3.

**IEW (`IEW_Block_Spec.md`):**
- ✅ `lsq_store_violation` signal and `lsq_store_violator_seqnum` are forwarded to IQ → MemDepUnit.violation. Matches MDU §3.7.
- ✅ `mdu_violation_valid` parallel side-channel described in IEW matches MDU's expectation of receiving violation calls.

**LSQ (`LSQ_Block_Spec.md`):**
- ✅ `violation(tid, store_seqnum, load_seqnum)` CallerIfcCL → IEW → IQ → MemDepUnit path is consistent. Total recovery timing ≈ 2 cycles, matching MDU's squash latency assumptions.

**Commit (`Commit_Block_Spec.md`):**
- ✅ `bc_non_spec_seqnum[MaxThreads]` signal drives MDU's `nonSpecInstReady`. Matches MDU §3.10.
- ✅ Commit's drain-detection condition `if inst_num == 0 && !iew_has_stores_to_wb[tid]:` matches MDU's `takeOverFrom` / drain expectations.

**No cross-block inconsistencies found.**

---

## 4. Hardware Implementation Friendliness

**Verdict: PASS WITH MINOR ISSUES.**

### 4.1 Strengths
- ✅ **Fixed-size SRAM structures.** `state_SSIT[]` (banked for `MaxWidth` concurrent inserts), `state_LFST[]`, `state_dependInsts[][]` (bounded by `MaxMemDependents`), `state_instList[tid][]` (bounded by IQSize). No unbounded maps.
- ✅ **Explicit bit widths.** `SeqNumWidth`=32 (reduced from C++ 64-bit), `ThreadIdWidth`, `MDU_WakeupWidth`, `MaxMemDependents` all stated.
- ✅ **Free-list management.** Entry pool with explicit free-list (matches IQ's consumer-pool pattern).
- ✅ **5-Layer decomposition.** Clean separation of combinational input buffering, @update_once arbiters, and @update_ff state commits.
- ✅ **Per-thread isolation.** Eliminates the C++ SMT bug in `store_set.cc:309` and avoids cross-thread SRAM port contention.
- ✅ **Reset values specified.** All `state_*` arrays have defined reset values.
- ✅ **Bounded `memDeps` counter.** Saturating, so no overflow handling needed.
- ✅ **Registered output.** `iq_wakeup[]` is registered (1-cycle output latency), decoupling MDU's internal timing from IQ's select critical path.

### 4.2 Minor HW concerns

1. **Issue #3 (Minor): Ambiguous `dependInsts` valid-bit wording.** The spec says "Per-slot valid bit or count field" for `state_dependInsts[idx]`. The "or" leaves the encoding to the implementer. For RTL, this should be pinned down: a per-slot valid bit + a head/count pointer is the standard encoding. Recommend: "Per-slot valid bit (1 = slot occupied) and a count field (`log2(MaxMemDependents+1)`) tracking occupancy."

2. **Issue #4 (Minor): Two barrier SN set implementations offered.** The spec presents both (a) a sorted set and (b) a CAM + walk. For RTL, only one should be normative. Recommend: CAM with age-ordered walk, since the set is small and per-thread.

3. **Issue #1 (Major, HW-relevant):** The stale-`dependInsts` bug (see §2.8) is also a HW-friendliness issue because the recommended fix (A) — storing `{seqnum, slot_idx}` pairs — doubles the `dependInsts` slot width and adds a seqnum-compare in `wakeDependents`. The spec should explicitly budget for this width and comparator.

4. **SSIT banking.** §2 mentions SSIT is banked for `MaxWidth` concurrent inserts, but doesn't specify the bank count or hash. For RTL this matters (bank conflicts on simultaneous same-bank inserts). Recommend: "SSIT is `MaxWidth`-way banked by `PC[log2(MaxWidth)+1:2]`; simultaneous same-bank inserts serialize via a 1-cycle stall."

5. **StallTimeout.** The replay queue's `StallTimeout` is stated as a parameter but the timeout-counter width and the action on timeout (drop? force-wakeup?) are not fully specified. Recommend: "Each replay entry has a `log2(StallTimeout+1)`-bit down-counter; on reaching 0, the entry is force-woken (pushed to `iq_wakeup`) and removed from the replay queue."

### 4.3 Port widths
- ✅ `iq_wakeup[MDU_WakeupWidth]` width is stated and consistent with IQ's `mdu_wakeup` CalleeIfcCL.
- ✅ All CalleeIfcCL method args have explicit widths.
- ✅ No implicit 64-bit datapaths (consistent with `SeqNumWidth`=32 reduction).

---

## 5. Conciseness & Clarity

**Verdict: PASS.**

### 5.1 Conciseness
- ✅ The CL spec is **567 lines vs ~1700+ for the gem5 spec** — a ~3x reduction — while preserving all functional content.
- ✅ Appropriately omits gem5-specific trivia:
  - The `completed` field (handled implicitly by `memDeps` saturation + producer seqnum verification).
  - The `insertLoad` no-op.
  - The `SNHash` 32-bit truncation detail (folded into `SeqNumWidth`=32).
  - The aliasing/performance-hazard analysis (gem5 Appendix B, rounds 1-12).
  - The review-issue-resolution history (gem5 Appendix B).
- ✅ These omissions are correct for a CL spec: they remove C++ implementation artifacts without losing behavioral fidelity.

### 5.2 Clarity
- ✅ Well-organized: Interfaces → Data Structures → Functionalities → Timing → Data Flows → FSM → Parameters.
- ✅ Pseudocode is readable and matches C++ semantics (with the exceptions noted in §2).
- ✅ HW deviations are called out explicitly (per-thread isolation, bounded `dependInsts`, saturating `memDeps`, `StallTimeout`, `SeqNumWidth`=32).

### 5.3 Minor clarity issues

1. **Issue #5 (Nit): `issue()` unused `pc` argument.** The CL spec's `issue()` method signature includes `pc` (matching C++ `depPred.issued(Addr issued_PC, ...)`), but the pseudocode body derives SSID from `storeList[issued_seq_num]` rather than from a fresh SSIT lookup on `pc`. The C++ also removes the storeList entry first and *then* optionally does a SSIT lookup on `pc` (to invalidate LFST). The CL spec should either (a) drop `pc` from the signature (since SSID comes from storeList), or (b) show the SSIT-on-`pc` lookup explicitly. As written, the unused `pc` is confusing.

2. **Issue #6 (Nit): `insertStore` capture variable not shown.** The CL pseudocode comment says "capture valid_entry BEFORE checkClear" (correctly reflecting C++ `store_set.cc:205-209`), but the pseudocode does not show an explicit `valid_entry` local variable — it appears to call `checkClear()` and then re-lookup. The C++ captures `valid_entry` before `checkClear()` because `checkClear()` may wipe SSIT. The CL spec should make the capture explicit to preserve correctness.

3. **Issue #7 (Nit): No StoreSet state-transition summary.** The 4-case SSID merge in `violation()` is clear in pseudocode but would benefit from a 4-row table for quick RTL reference.

---

## Issues Table

| # | Severity | Category | Location | Description | Suggested Fix |
|---|----------|----------|----------|-------------|---------------|
| 1 | **Major** | Correctness | CL §3.5 (`wakeDependents`) | Stale `dependInsts` references after entry reuse: `state_squashed[dep_idx]` check is insufficient when a freed slot is reallocated to a new instruction (whose `squashed=0`). C++ avoids this via `shared_ptr` keeping old entry alive. HW uses slot indices, so reuse aliases stale dependents. | Store `{seqnum, slot_idx}` pairs in `dependInsts`; in `wakeDependents`, verify `state_memDepHash[seqnum] == slot_idx` before waking. Budget the extra width and comparator. |
| 2 | Minor | Correctness | CL §3.6 (`issue`) | `issue()` pseudocode does not check `validLFST[ssid]` before comparing `LFST[ssid] == issued_seq_num`. C++ checks it (`store_set.cc:294`). Latent hazard if LFST retains stale SN for an invalid entry. | Add `if (state_validLFST[ssid] && state_LFST[ssid] == issued_seq_num): state_validLFST[ssid] = 0` to the pseudocode. |
| 3 | Minor | HW Friendliness | CL §2 (`dependInsts` structure) | "Per-slot valid bit or count field" is ambiguous — leaves encoding to implementer. | Specify: "Per-slot valid bit (1=occupied) + count field (`log2(MaxMemDependents+1)` bits) tracking occupancy." |
| 4 | Minor | HW Friendliness | CL §2 (barrier SN sets) | Two implementations offered (sorted set vs CAM+walk) without picking one as normative. | Pick one (recommend CAM + age-ordered walk) and mark the other as an alternative. |
| 5 | Nit | Clarity | CL §3.6 (`issue` signature) | `issue()` takes `pc` arg but pseudocode doesn't use it (SSID derived from `storeList`). | Either drop `pc` from the signature, or show the explicit SSIT-on-`pc` lookup that mirrors C++ `store_set.cc:272-288`. |
| 6 | Nit | Correctness/Clarity | CL §3.1 (`insertStore`) | Comment says "capture valid_entry BEFORE checkClear" but pseudocode doesn't show the capture variable. `checkClear()` may wipe SSIT, so the capture is load-bearing. | Make the capture explicit: `valid_entry = (state_SSIT[store_PC].valid); … checkClear(); if (valid_entry) {…}`. |
| 7 | Nit | Clarity | CL §3.7 (`violation`) | 4-case SSID merge is in pseudocode but not summarized as a table. | Add a 4-row transition table: {load_valid, store_valid} → action. |
| 8 | Nit | HW Friendliness | CL §2 (SSIT banking) | SSIT banking mentioned but bank count and hash unspecified. | Specify: "`MaxWidth`-way banked by `PC[log2(MaxWidth)+1:2]`; same-bank simultaneous inserts serialize via 1-cycle stall." |
| 9 | Nit | HW Friendliness | CL §3.9 (replay) | `StallTimeout` parameter stated but counter width and timeout action unspecified. | Specify: "per-entry `log2(StallTimeout+1)`-bit down-counter; on 0, force-wake and drop from replay queue." |
| 10 | Nit | Coverage | CL §3 (overall) | No statistics section (C++ has `insertedLoads/Stores`, `conflictingLoads/Stores`). | Add a one-line note: "Statistics counters are not modeled at CL." |

---

**Overall recommendation:** Address Issue #1 before RTL implementation (it is a correctness hazard that the C++ avoids only by virtue of `shared_ptr`). Issues #2, #3, #6 should be addressed in the next spec revision. Issues #4, #5, #7-#10 are editorial and can be folded in opportunistically. With Issue #1 resolved, this spec is ready to drive RTL development.

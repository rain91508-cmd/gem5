# MemDepUnit CL Spec — Round 3 Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e_3/MemDepUnit_review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/MemDepUnit_Block_Spec.md` (628 lines, post-round-2)
> Parent spec: `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
> Prior response: `src/cpu/pyo3/docs/reviews/o3e2_response/MemDepUnit_Review_Response.md`
> Evidence base: gem5 C++ (`src/cpu/o3/mem_dep_unit.hh`, `mem_dep_unit.cc`, `store_set.hh`, `store_set.cc`, `iew.cc`, `inst_queue.hh`, `inst_queue.cc`); CL sibling spec `IQ_Block_Spec.md`; ADRs 0001–0009 at `src/cpu/pyo3/docs/changes/o3_execute/adr/`. All C++ line numbers cite the file named inline.

---

## Verdict

**REJECT — the round-3 review is reviewing an outdated snapshot of the spec.** Of the 13 issues raised, **11 are already resolved** by round-2 fixes that are present in the current spec text (verified by direct grep + line-range read), **2 cite C++ evidence that does not exist** (fabricated `completedStores` and `nonSpecInsts` references in `mem_dep_unit.cc`), and **2 more cite structures/fields that do not exist in the current spec** (`HTM_CMD_CANCEL/COMMIT`, `wbPortExcResult`, "post-barrer" typo). The only issue with any residual validity is **2.10** (`instsToReplay` lifecycle could be one line more explicit), which is a minor editorial enhancement, not a correctness gap.

**Mandatory pre-RTL fix:** None. The round-2 mandatory fix (Critical #1 — `instsToReplay` cleanup) is already in the spec at §3.7 step 1 (lines 360–368).
**Recommended fixes:** Issue 2.10 (one-line lifecycle clarification in §2.7).
**Cross-block conflicts:** None.

### How this was verified

For each issue, the response checks (a) whether the cited C++ line range actually contains what the review claims, and (b) whether the current spec text (post-round-2) already addresses the issue. The grep `wbPortExcResult|completedStores|post-barrer|HTM_CMD_CANCEL|HTM_CMD_COMMIT|htmStarts|htmStops|htmReturns|nonSpecInsts` against the current spec returns **no matches** — confirming the review is not analyzing the current spec text. The grep `mdu_wakeup|violation` against `IQ_Block_Spec.md` confirms the current IQ interface matches the MDU interface (both seqnum-only on wakeup, both seqnum+PC on violation).

---

## Issue-by-Issue Analysis

### 2.1 CRITICAL: Missing `instsToReplay` Cleanup During Squash

- **Review claim** (§3.7): The CL `squash()` omits cleanup of `instsToReplay`; cites `mem_dep_unit.cc:525-535`.
- **Validity**: **INVALID for the current spec.** This is round-2 Critical #1, already applied. Current spec §3.7 lines 360–368:
  ```
  squash(squashed_num, tid):
      # Step 1: Filter replay queue (C++ mem_dep_unit.cc:525-535)
      # instsToReplay is per-thread (§2.7), so the tid check is implicit; only the
      # seqnum comparison is needed. ...
      for each sn in state_instsToReplay[tid]:
          if sn > squashed_num:
              state_instsToReplay[tid].drop(sn)       # buffered
  ```
  The C++ evidence is correctly cited (`mem_dep_unit.cc:525–535` does iterate `instsToReplay` and erase entries with `seqNum > squashed_num` for the matching tid), and the spec's per-thread scoping (`state_instsToReplay[tid]`, §2.7 line 139) makes the tid check implicit — exactly as recommended in the round-2 response.
- **C++ evidence**: `mem_dep_unit.cc:525–535` confirmed (the `if (!instsToReplay.empty())` block at the top of `squash()`).
- **Decision**: **No action — already fixed.** Round-2 Critical #1, applied.
- **Proposed spec change**: None.

---

### 2.2 HIGH: Missing `completedStores` Barrier Reset Logic

- **Review claim** (§3.7): The spec omits "after clearing `completedStores`, if barriers are present, rebuild `completedStores` from `memDepHash`"; cites `mem_dep_unit.cc:539-547`.
- **Validity**: **INVALID — fabricated C++ reference.** There is **no `completedStores` data structure** in gem5's `MemDepUnit`:
  - `mem_dep_unit.hh` (full read, 283 lines): the only state members are `memDepHash`, `instList[MaxThreads]`, `instsToReplay`, `depPred`, `loadBarrierSNs`, `storeBarrierSNs` (lines 231–250). No `completedStores`.
  - `mem_dep_unit.cc:539–547` (the cited range) is the **instList squash walk**:
    ```cpp
    540:    MemDepHashIt hash_it;
    542:    while (!instList[tid].empty() &&
    543:           (*squash_it)->seqNum > squashed_num) {
    545:        DPRINTF(MemDepUnit, "Squashing inst [sn:%lli]\n", (*squash_it)->seqNum);
    547:
    ```
    It erases `loadBarrierSNs`/`storeBarrierSNs` entries and walks `instList` — there is no `completedStores` rebuild.
  - Grep of the entire `src/cpu/o3/` tree confirms `completedStores` does not appear in `mem_dep_unit.{hh,cc}`. (It does not appear in the CL spec either.)
- **HW-friendliness**: N/A — the proposed logic rebuilds a structure that does not exist.
- **Decision**: **No action — issue is based on a non-existent C++ structure.**
- **Proposed spec change**: None.

---

### 2.3 HIGH: Incomplete Spec for `depPred.squash()` StoreSet Cleanup

- **Review claim** (§3.7 step 6): `depPred.squash()` is a black box; cites `store_set.cc:212-227`.
- **Validity**: **INVALID for the current spec, AND the C++ line citation is wrong.**
  - **Already specified**: Current spec §3.7 lines 382–393 contains the full `depPred.squash(squashed_num, tid)` algorithm inline (round-2 Major #3, applied):
    ```
    depPred.squash(squashed_num, tid):
        # Walk storeList in descending seqnum order (youngest first).
        # storeList is a CAM keyed by seqnum, sorted youngest-first.
        for each (sn, ssid) in state_storeList where sn > squashed_num:
            state_storeList.erase(sn)                    # buffered
            if state_validLFST[ssid] and state_LFST[ssid] > squashed_num:
                pending_lfst_invalidate(ssid)            # state_validLFST[ssid] ← 0 next edge
        # Stop at first entry with sn <= squashed_num (entries are sorted).
    ```
    The LFST invalidation condition `state_LFST[ssid] > squashed_num` matches C++ `store_set.cc:317`. The CL algorithm is intentionally cleaner than C++ (always erases entries with `sn > squashed_num`, avoiding the C++ latent infinite-loop bug analyzed in the round-2 response).
  - **Wrong C++ citation**: `store_set.cc:212-227` is the body of `insertStore` (LFST/storeList update on store dispatch), **not** `squash`. The actual `StoreSet::squash` is at `store_set.cc:300–328`. The round-2 response already cited the correct range.
- **C++ evidence**: `store_set.cc:300–328` (confirmed by full read). The C++ walks `storeList` (a `std::map<InstSeqNum, int, ltseqnum>` sorted descending by `ltseqnum` at `store_set.hh:56–63`), erases entries with `first > squashed_num`, and invalidates `validLFST[idx]` when `validLFST[idx] && younger` (where `younger = LFST[idx] > squashed_num`).
- **Decision**: **No action — already fixed (round-2 Major #3).**
- **Proposed spec change**: None.

---

### 2.4 MEDIUM: Atomic Routing Deviation from gem5

- **Review claim** (§3.1, §3.2): The spec says atomics bypass `insert()`; claims "In gem5 C++ (`mem_dep_unit.cc:71-100`), atomic instructions do go through `insert()` and get StoreSet IDs, memDeps set."
- **Validity**: **INVALID for the current spec, AND the C++ citation is misleading.** This is round-2 Major #4, already resolved.
  - **Already documented**: Current spec §1.1 line 22 explicitly states: *"Atomics are routed through `insertNonSpec` per `O3_Execution_Spec.md` §3.1 (matches C++ `iew.cc:991–1003`); `insert()` handles loads and stores only."* §3.2 `insertNonSpec` pseudo-code (lines 241–246) handles atomics via `if inst.is_store or inst.is_atomic: insertStore(...)`.
  - **Misleading C++ citation**: `mem_dep_unit.cc:71-100` is the destructor + `init()` (lines 67–106), **not** `insert()`. The actual `insert()` is at `mem_dep_unit.cc:192–300`. It does contain defensive `isAtomic()` checks at lines 212, 218, 287 — but **no dispatch path reaches `insert()` with an atomic**. The dispatch routing at `iew.cc:991–1003` (verified by direct read) sends all atomics to `instQueue.insertNonSpec(inst)`:
    ```cpp
    991:        if (inst->isAtomic()) {
    ...
    1003:            instQueue.insertNonSpec(inst);
    ```
    And `inst_queue.cc:741` (verified by grep) forwards `insertNonSpec` to `memDepUnit[tid].insertNonSpec(new_inst)`. So the C++ `insert()` atomic checks are dead code, as the round-2 response established.
  - **Deviation is an adaptation**: Removing `is_atomic` from `insert()`'s interface eliminates dead logic inherited from C++'s defensive checks. The `insertNonSpec` path correctly handles atomics (StoreSet registration via `insertStore`, barrier SN insertion). This is sound.
- **HW-friendliness**: Removing the dead `is_atomic` field from `insert()` simplifies the insert path (one fewer bit to route from IQ dispatch). `insertNonSpec` retains `is_atomic` (correctly).
- **Decision**: **No action — already fixed (round-2 Major #4).** Not a cross-block conflict (both O3 spec §3.1 line 229 and C++ `iew.cc:991–1003` route atomics through `insertNonSpec`).
- **Proposed spec change**: None.

---

### 2.5 MEDIUM: Violation Interface Missing Explicit PC Fields

- **Review claim** (§1.1, §3.4): The violation interface is `(squash_sn, store_sn, load_sn)`; PCs are needed per CONTEXT.md §10.2 and `mem_dep_unit.cc:278-315`.
- **Validity**: **INVALID for the current spec.** This is round-1 D2 + round-2 Minor #8, already applied.
  - **Already specified**: Current spec §1.1 line 34:
    ```
    | `violation` | `store_seqnum`, `store_pc`, `load_seqnum`, `load_pc` | (SeqNumWidth + AddrWidth) × 2 | `violation(store, load)` | Train StoreSet ... |
    ```
    The row's description (line 34) explicitly explains the D2 design: *"the cross-block violation payload (LSQ→IEW→IQ→MDU) carries both seqnum + PC for each side: violator seqnum (squash boundary) + violator PC (SSIT training), load seqnum (alternative squash target) + load PC (SSIT training). gem5 C++ passes `DynInst` pointers end-to-end (`iew.cc:1334`) which implicitly carry both; CL/RTL must pass explicit fields."*
  - §3.6 `violation(...)` pseudo-code (lines 327–342) consumes both PCs for SSIT lookup/allocate/update and explicitly notes "training uses PCs (squash handled by separate squash() path)".
  - **C++ citation check**: `mem_dep_unit.cc:278-315` is part of the `insert()` body (producing-store search), not `violation()`. The actual `MemDepUnit::violation` is at `mem_dep_unit.cc:572–582`:
    ```cpp
    573:    void MemDepUnit::violation(const DynInstPtr &store_inst, const DynInstPtr &violating_load) {
    577:        ... violating_load->pcState().instAddr(), store_inst->pcState().instAddr()
    580:        depPred.violation(store_inst->pcState().instAddr(), violating_load->pcState().instAddr());
    ```
    Both PCs are passed to `depPred.violation(store_PC, load_PC)`. The CL spec's explicit PC fields are the correct HW translation of C++'s implicit DynInstPtr-carried PCs.
  - **IQ spec consistency**: `IQ_Block_Spec.md` line 161 forwards `violation | store: DynInst, load: DynInst` to `memDepUnit[tid].violation()`. At the CL/RTL boundary the DynInst is decomposed into the four explicit fields. No mismatch.
- **Decision**: **No action — already fixed (round-1 D2).**
- **Proposed spec change**: None.

---

### 2.6 MEDIUM: SSIT/LFST Organization Details Underspecified

- **Review claim** (§2.2.1, §2.2.2): Six hardware parameters are "unspecified": (1) SSIT index hash, (2) tag width, (3) associativity, (4) sizes, (5) replacement policy, (6) LFST index mapping. Claims "gem5 uses `(PC >> 2) ^ tid`".
- **Validity**: **INVALID for the current spec.** All six parameters are already specified:
  | # | Requested | Current spec location | Value |
  |---|-----------|----------------------|-------|
  | 1 | SSIT index hash | §2.1 line 74 | `set_index = (PC >> 2) % num_sets` |
  | 2 | SSIT tag width | §2.1 line 70, §7 line 624 | `SSITTagWidth = AddrWidth − log2(num_sets) − 2` |
  | 3 | SSIT associativity | §7 line 612 | `SSITAssoc | 1` (default direct-mapped) |
  | 4 | SSIT/LFST size | §7 lines 611, 613 | `SSITSize | 1024`, `LFSTSize | 1024` (power-of-2 required) |
  | 5 | Replacement policy | §2.1 line 75 | "pseudo-LRU per set when `SSITAssoc > 1`; none for direct-mapped (`SSITAssoc = 1`, default)" |
  | 6 | LFST index mapping | §2.2 line 88 | "direct by SSID (0 … LFSTSize−1). No replacement policy; writes overwrite" |
  - **Reviewer's hash claim is inaccurate**: gem5 does **not** hardcode `(PC >> 2) ^ tid`. `store_set.hh:44,98,107` shows `StoreSet` accepts a `BaseIndexingPolicy *indexingPolicy` parameter, and `SSIT` is an `AssociativeCache<SSITEntry>` (`store_set.hh:152`) — the actual hash is whatever indexing policy is configured (e.g., `SetIndexingPolicy` uses lower PC bits, `HashingIndexingPolicy` could XOR bits). The tid XOR the reviewer mentions is not in the default SSIT indexing. The CL spec's `(PC >> 2) % num_sets` is a reasonable per-thread adaptation: since the CL MDU is **per-thread** (§1, one instance per hardware thread), the tid is implicit in the instance — no tid XOR is needed in the hash. This is a sound HW adaptation, not an underspecification.
- **Decision**: **No action — already specified.**
- **Proposed spec change**: None.

---

### 2.7 MEDIUM: Missing `dependInsts` Clear After Store Completion

- **Review claim** (§3.5): The spec doesn't mention clearing the `dependInsts` entry after waking dependents; cites `mem_dep_unit.cc:221`.
- **Validity**: **INVALID for the current spec.** Already specified.
  - Current spec §3.4 `wakeDependents` pseudo-code, line 298: `state_dependInsts[idx] ← empty` (executed after the dependent loop). This is the CL equivalent of C++ `inst_entry->dependInsts.clear()` at `mem_dep_unit.cc:493` (the reviewer's `:221` citation is inside `insert()`'s producer-search loop, not `wakeDependents` — the actual clear is at line 493).
  - Additionally, the round-2 response (Minor #5, applied) added the explicit `state_dependInsts_valid[]` and `state_dependInsts_count[]` fields to §2.3 (lines 102–103), and §3.4 line 298 clears the whole structure on completion.
- **C++ evidence**: `mem_dep_unit.cc:493` — `inst_entry->dependInsts.clear();` at the end of `wakeDependents`.
- **Decision**: **No action — already fixed.**
- **Proposed spec change**: None.

---

### 2.8 LOW: Missing `nonSpecInsts` Cleanup on Complete

- **Review claim** (§3.6, §3.7): The spec doesn't specify when `nonSpecInsts` entries are removed; cites `mem_dep_unit.cc:185-186`.
- **Validity**: **INVALID — fabricated C++ reference.** `nonSpecInsts` is **not an MDU structure**.
  - `mem_dep_unit.hh` (full read) has no `nonSpecInsts` member. The MDU's only per-instruction tracking is `memDepHash` (which maps seqnum → `MemDepEntry`).
  - `nonSpecInsts` is an **IQ** structure: `inst_queue.hh:462` — `std::map<InstSeqNum, DynInstPtr> nonSpecInsts;`. Its lifecycle (insert at `inst_queue.cc:722`, erase at `inst_queue.cc:1055` and `:1404`) is entirely within the IQ, not the MDU. It is the IQ spec's responsibility, not the MDU spec's.
  - The cited `mem_dep_unit.cc:185-186` is inside `insertBarrierSN`'s debug-print block (`DPRINTF`), not `nonSpecInsts` cleanup. There is no `nonSpecInsts` erase anywhere in `mem_dep_unit.cc`.
  - The MDU's analog is `completed()` (`mem_dep_unit.cc:407–427`), which erases the entry from `memDepHash` and `instList` — and the CL spec §3.4 `completed(inst)` (lines 300–304) does exactly this: `state_memDepHash.erase(inst.seqnum)`, `state_instList[inst.tid].erase(...)`, `free-list.push(entry_idx)`.
- **Decision**: **No action — issue misattributes an IQ structure to the MDU.**
- **Proposed spec change**: None. (If anything, the IQ spec should be checked — but that is out of scope for this review.)

---

### 2.9 LOW: HTM Command Spec Contradictory and Over-specified

- **Review claim** (§2.2.4, §3.3): The spec tracks `HTM_CMD_CANCEL`/`HTM_CMD_COMMIT` which "don't have special MDU handling"; the comment "Barrier tracking is NOT implemented for these" contradicts §3.3.
- **Validity**: **INVALID for the current spec.** The current spec has **no** `HTM_CMD_CANCEL`/`HTM_CMD_COMMIT` enum, no `htmStarts`/`htmStops`/`htmReturns` sets, and no contradictory comment. Grep of the current spec for `HTM_CMD_CANCEL|HTM_CMD_COMMIT|htmStarts|htmStops|htmReturns` returns **no matches**.
  - The current spec treats HTM purely via the `is_htm_cmd` flag (§1.1 line 26, §2.6 lines 129–130, §3.2 line 255), which routes HTM commands through the **barrier** path: an HTM cmd inserts into **both** `loadBarrierSNs` and `storeBarrierSNs` (§2.6 line 130, §3.2 line 255). This matches C++ exactly — `mem_dep_unit.cc:164–167`:
    ```cpp
    if (barr_inst->isReadBarrier() || barr_inst->isHtmCmd()) loadBarrierSNs.insert(barr_sn);
    if (barr_inst->isWriteBarrier() || barr_inst->isHtmCmd()) storeBarrierSNs.insert(barr_sn);
    ```
    There is no per-htmcmd-subtype handling in C++ either; `isHtmCmd()` is a single boolean. The CL spec's single `is_htm_cmd` flag is the faithful translation.
  - The `htmStarts`/`htmStops` counters the reviewer mentions live in the **LSQ** (`block_spec_gem5/LSQ_Block_Spec.md:1221`) and **Commit** (`block_spec_gem5/Commit_Block_Spec.md:1420`), not the MDU. The reviewer is conflating LSQ/Commit HTM state with MDU state.
- **Decision**: **No action — the contradiction does not exist in the current spec.**
- **Proposed spec change**: None.

---

### 2.10 LOW: `instsToReplay` Lifecycle Underspecified

- **Review claim** (§2.2.7): The spec lists `instsToReplay` but doesn't describe populator (LSQ), consumer (IEW), or cleanup conditions.
- **Validity**: **PARTIALLY VALID (minor editorial enhancement).** Current spec §2.7 (lines 137–140) describes the lifecycle briefly:
  > "Per-thread FIFO of seqnums pending replay ... Bounded by `IQSize`. `reschedule` enqueues; `replay` dequeues all and pushes wakeups. Per-thread scoping makes the tid check in `squash()` (§3.7) implicit — only the seqnum comparison is needed."
  
  This covers: (a) populator = `reschedule` (which is invoked by the LSQ/IEW retry path per ADR 0004), (b) consumer = `replay` (which pushes wakeups), (c) cleanup = squash filter (§3.7 step 1). What is **not** explicitly stated is that the *upstream trigger* of `reschedule` is the LSQ (cache/TLB miss) and that the *downstream consumer* of `replay`'s wakeups is the IQ select. These are implicit from §3.8 and the parent spec's retry model (ADR 0004) but could be one line clearer.
- **C++ evidence**: `mem_dep_unit.cc:381–384` (`reschedule` pushes to `instsToReplay`), `mem_dep_unit.cc:387–404` (`replay` pops and calls `moveToReady`). The populator in C++ is `LSQUnit::rescheduleEvent`/IEW retry; the consumer is the IQ via `moveToReady → addReadyMemInst`.
- **HW-friendliness**: Trivial — one sentence of clarification.
- **Decision**: **Purely internal → propose minor clarification.**
- **Proposed spec change** (§2.7): Append to the `state_instsToReplay[tid]` description:
  ```
  Populated by the LSQ/IEW retry path (cache/TLB miss → `reschedule`, ADR 0004);
  consumed by `replay()` which pushes wakeups to the IQ select pipeline.
  ```

---

### 2.11 LOW: Typos ("post-barrer" → "post-barrier")

- **Review claim** (§2.2.4, §3.3): "post-barrer" appears in multiple places.
- **Validity**: **INVALID for the current spec.** Grep of the current spec for `post-barrer` returns **no matches**. Grep for `barrier` shows correct spelling throughout (e.g., §2.6 "Barrier SN Sets", §3.2 "insertBarrier", §3.3 barrier handling). The typo either never existed in this revision or was fixed between the snapshot the reviewer used and the current text.
- **Decision**: **No action — typo does not exist.**
- **Proposed spec change**: None.

---

### 2.12 INFO: `wbPortExcResult` Interface Appears Unused

- **Review claim** (§1.1): `wbPortExcResult: (seqnum: InstSeqNum)` from WriteBack is listed but no §3 functionality describes it.
- **Validity**: **INVALID for the current spec.** Grep of the current spec for `wbPortExcResult` returns **no matches**. The current §1.1 interface table (lines 20–37) lists only the IQ→MDU callee methods (`insert`, `insertNonSpec`, `insertBarrier`, `regsReady`, `nonSpecInstReady`, `issue`, `completeInst`, `violation`, `squash`, `reschedule`, `replay`) — there is no WriteBack→MDU port at all. WriteBack does not directly call MDU; per ADR 0009, WriteBack signals the IQ via `wb_wake_seqnum`, and the IQ forwards memory-inst completions to MDU via `completeInst` (§1.1 line 33). The reviewer is looking at an older spec revision that had a direct WriteBack→MDU port.
- **Decision**: **No action — interface does not exist in the current spec.**
- **Proposed spec change**: None.

---

### 2.13 INFO: IQ→MDU `mdu_wakeup` Interface Mismatch

- **Review claim** (§1.1 vs IQ Spec §1.1): IQ sends `(squash_sn, mem_dep_ready, producer, fu_type)` on `mdu_wakeup_resp`, but MDU's `mdu_wakeup` receives only `(squash_sn)`.
- **Validity**: **INVALID for the current spec.** Both the MDU and IQ specs now carry only `seqnum` on the wakeup path:
  - **MDU side** (current spec §1.2, lines 43–47): `iq_wakeup[MDU_WakeupWidth] | CallerIfcCL(SeqNumWidth) | One CallerIfcCL port per wakeup slot. Each call carries the seqnum of a woken instruction.` The signal-mapping note (line 47) confirms this is the CL method-call equivalent of `mdu_wakeup_valid[i]` + `mdu_wakeup_seqnum[i]`.
  - **IQ side** (`IQ_Block_Spec.md` §3.3 line 127, verified by grep): `mdu_wakeup | seqnum: SeqNumWidth | Memory deps for this instruction are resolved. CAM seqnum → (cluster, iq_idx); set mem_deps_ready bit; if src_ready[] all set, enqueue into the cluster's ready queue.`
  - The two interfaces match exactly: both carry `SeqNumWidth` (a single seqnum). The "extra fields" (`mem_dep_ready`, `producer`, `fu_type`) the reviewer claims the IQ sends do not appear in the current IQ spec. The `mem_deps_ready` bit is set **inside the IQ** as a consequence of receiving the wakeup (it is not a field transmitted on the wire). `producer` and `fu_type` are not part of the MDU→IQ wakeup contract.
- **Decision**: **No action — interfaces match in the current specs.**
- **Proposed spec change**: None.

---

## Cross-Block Conflicts

**None.** Every issue in the round-3 review is either:
1. **Already resolved within the MDU spec** by the round-2 fixes (issues 2.1, 2.3, 2.4, 2.5, 2.6, 2.7, 2.10) — no sibling-spec coordination needed.
2. **Based on fabricated or misattributed C++ references** (issues 2.2, 2.8) — not real issues.
3. **Based on structures/fields that do not exist in the current spec** (issues 2.9, 2.11, 2.12, 2.13) — the reviewer is analyzing an outdated snapshot.

No coordination with `IQ_Block_Spec.md`, `LSQ_Block_Spec.md`, `IEW_Block_Spec.md`, `WriteBack_Block_Spec.md`, or `O3_Execution_Spec.md` is required. The MDU↔IQ interfaces (§1.1 callee methods, §1.2 `iq_wakeup`, §3.3 `mdu_wakeup` in the IQ spec) are consistent in the current revisions of both specs.

---

## Summary Table

| # | Severity | Validity | Evidence | Action | Owner |
|---|----------|----------|----------|--------|-------|
| 2.1 | Critical | INVALID (already fixed) | Current spec §3.7 lines 360–368; C++ `mem_dep_unit.cc:525–535` | None — round-2 Critical #1 applied | — |
| 2.2 | High | INVALID (fabricated C++) | No `completedStores` in `mem_dep_unit.{hh,cc}`; cited `cc:539–547` is the instList squash walk | None — non-existent structure | — |
| 2.3 | High | INVALID (already fixed; wrong C++ cite) | Current spec §3.7 lines 382–393; C++ `store_set.cc:300–328` (not `:212–227`, which is `insertStore`) | None — round-2 Major #3 applied | — |
| 2.4 | Medium | INVALID (already fixed; misleading C++ cite) | Current spec §1.1 line 22, §3.2; C++ `iew.cc:991–1003` routes atomics to `insertNonSpec`; `cc:71–100` is destructor/init, not `insert()` | None — round-2 Major #4 applied | — |
| 2.5 | Medium | INVALID (already fixed) | Current spec §1.1 line 34 (4 fields: sn+PC ×2); C++ `mem_dep_unit.cc:572–582` (not `:278–315`, which is `insert()`) | None — round-1 D2 applied | — |
| 2.6 | Medium | INVALID (already specified) | Current spec §2.1, §2.2, §7 — all 6 params present; gem5 uses configurable `BaseIndexingPolicy` (`store_set.hh:44,98`), not hardcoded `(PC>>2)^tid` | None | — |
| 2.7 | Medium | INVALID (already fixed) | Current spec §3.4 line 298 (`state_dependInsts[idx] ← empty`); C++ `mem_dep_unit.cc:493` (not `:221`) | None | — |
| 2.8 | Low | INVALID (fabricated C++) | `nonSpecInsts` is in IQ (`inst_queue.hh:462`), not MDU; cited `cc:185–186` is debug print in `insertBarrierSN` | None — misattributed structure | — |
| 2.9 | Low | INVALID (not in current spec) | Grep: no `HTM_CMD_CANCEL/COMMIT`, no `htmStarts/Stops/Returns` in current spec; MDU uses `is_htm_cmd` flag matching C++ `cc:164–167` | None | — |
| 2.10 | Low | PARTIALLY VALID (minor editorial) | Current spec §2.7 covers lifecycle briefly; could name LSQ populator + IQ consumer explicitly | **Propose 1-line clarification in §2.7** | MDU spec |
| 2.11 | Low | INVALID (not in current spec) | Grep: no `post-barrer` in current spec | None | — |
| 2.12 | Info | INVALID (not in current spec) | Grep: no `wbPortExcResult` in current spec §1.1; WriteBack→MDU path is via IQ per ADR 0009 | None | — |
| 2.13 | Info | INVALID (interfaces match) | MDU §1.2: `iq_wakeup[CallerIfcCL(SeqNumWidth)]`; IQ §3.3 line 127: `mdu_wakeup | seqnum: SeqNumWidth` — both seqnum-only | None | — |

---

## Notes for the Main Agent

1. **The round-3 review is stale.** It appears to analyze a pre-round-2 snapshot of the spec (different section numbering — `§2.2.4`, `§2.2.7` — that does not match the current `§2.6`, `§2.7` numbering; references to `completedStores`, `wbPortExcResult`, `HTM_CMD_CANCEL`, `htmStarts/Stops/Returns`, "post-barrer" that grep confirms are absent). The round-2 response already addressed the substantive issues (Critical #1, Majors #3/#4, Minors #5/#7/#8/#11/#13/#15/#16/#17). Recommend confirming with the reviewer that they were given the current spec revision before re-running the review.

2. **Two fabricated C++ citations (issues 2.2 and 2.8) should be flagged back to the reviewer.** `completedStores` does not exist in `mem_dep_unit.{hh,cc}`, and `nonSpecInsts` is an IQ structure (`inst_queue.hh:462`), not an MDU structure. The cited line ranges (`cc:539–547`, `cc:185–186`) do not contain the logic the review claims. These are not spec gaps — they are review errors.

3. **Three more C++ citations have the wrong line range but the right concept (issues 2.3, 2.4, 2.5, 2.7).** The actual line ranges are: `store_set.cc:300–328` (squash, not `:212–227`); `iew.cc:991–1003` (atomic routing, not `mem_dep_unit.cc:71–100` which is destructor/init); `mem_dep_unit.cc:572–582` (violation, not `:278–315` which is `insert()`); `mem_dep_unit.cc:493` (dependInsts clear, not `:221`). The current spec already handles all of these correctly.

4. **The only actionable item is issue 2.10** — a one-line clarification in §2.7 to name the LSQ as the populator of `instsToReplay` and the IQ select as the consumer of `replay()`'s wakeups. This is editorial, not a correctness or completeness gap. The proposed text is in the issue-2.10 analysis above.

5. **No cross-block conflicts.** The MDU↔IQ interface (callee methods in §1.1, `iq_wakeup` CallerIfcCL in §1.2) matches the IQ spec's `mdu_wakeup` CalleeIfcCL (§3.3, seqnum-only) and `violation` forward (§, seqnum+PC). No arbitration needed.

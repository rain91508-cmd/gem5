# MemDepUnit Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e/MemDepUnit_Block_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/MemDepUnit_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/mem_dep_unit.hh`, `mem_dep_unit.cc`, `store_set.hh`, `store_set.cc`, `iew.cc`, `lsq.cc`), sibling CL specs (IQ, IEW, LSQ), parent `O3_Execution_Spec.md`. All C++ line numbers cite the file named inline.

## Verdict

**ACCEPT WITH FIXES.** The review is thorough, well-evidenced, and architecturally sound. The single Major issue (#1, stale `dependInsts` after entry reuse) is a real correctness hazard confirmed against the gem5 C++ source and must be addressed before RTL. The nine Minor/Nit issues are all valid (with two partial corrections noted below) and cleanly resolvable within the MemDepUnit spec. One review claim — Coverage gap #3 ("`completed` bit") — is based on a misreading of the C++ source and is corrected below.

One **cross-block conflict** is flagged for main-agent arbitration: the violation-path data payload is inconsistent across the LSQ, IEW, IQ, and MemDepUnit specs (seqnums vs PCs vs DynInsts). This is not unilaterally resolvable within the MemDepUnit spec.

**Mandatory pre-RTL fix:** Issue #1. **Recommended next-revision fixes:** Issues #2, #3, #6. **Editorial (fold in opportunistically):** #4, #5, #7, #8, #9, #10. **Arbitration:** Cross-Block Conflict 1 (violation payload).

---

## Issue-by-Issue Analysis

### Issue #1 (Major) — Stale `dependInsts` references after entry reuse

- **Review claim**: §3.5 `wakeDependents` guards stale dependents with `state_squashed[dep_idx]`, but a freed-and-reused slot's `squashed` flag is overwritten to `0` by the new occupant. C++ avoids this via `shared_ptr` keeping the old entry alive as a distinct object.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `mem_dep_unit.hh:201` — `std::vector<MemDepEntryPtr> dependInsts;` stores `shared_ptr<MemDepEntry>`, not slot indices. Object identity, not slot identity.
  - `mem_dep_unit.cc:273` — `store_entry->dependInsts.push_back(inst_entry);` pushes the dependent's `shared_ptr`, so the dependent `MemDepEntry` object stays alive even after the hash entry is nulled.
  - `mem_dep_unit.cc:556-560` — squash sets `squashed = true` **before** nulling the hash entry (`(*hash_it).second = NULL`) and erasing from `memDepHash`. The shared_ptr in any producer's `dependInsts` keeps the object alive with `squashed == true`.
  - `mem_dep_unit.cc:474-477` — `wakeDependents` checks `if (!woken_inst->inst) { continue; }` (defensive null-guard for removed entries).
  - `mem_dep_unit.cc:486-489` — `wakeDependents` checks `!woken_inst->squashed` before `moveToReady`. Because the squashed entry is a *distinct object* from any newly-allocated entry, its `squashed` bit remains `true` until the object is destroyed (when the producer's `dependInsts.clear()` runs at `mem_dep_unit.cc:493`).
  - Net C++ behavior: a squashed dependent is a distinct heap object whose `squashed` flag is immutable from the new occupant's perspective. There is no slot-reuse aliasing.
- **HW-friendliness of the deviation**: The CL spec's indexed pool with free-list reuse is a sensible HW adaptation (fixed SRAM, no heap allocation). The aliasing bug is an *emergent* consequence of replacing object identity with slot identity — it is not a deliberate design choice. The review's proposed fix (A) restores object-identity semantics using `{seqnum, slot_idx}` pairs, which is the correct HW analog of `shared_ptr`.
- **Is the bug reachable in the CL model?** Yes. Scenario: producer P's `dependInsts` holds slot `k` (dependent D, seqnum `D.sn`). D is squashed during a multi-cycle walk (§3.7): `state_squashed[k] ← 1`, `state_memDepHash.erase(D.sn)`, `free-list.push(k)` — all buffered, committed at the next `@update_ff`. After `mdu_squash_done`, new inserts for `tid` resume (§3.7 invariants). A new instruction E allocates slot `k`: `state_squashed[k] ← 0`, `state_memDepHash[E.sn] ← k`. When P eventually completes, `wakeDependents` reads `state_dependInsts[P_idx]`, finds slot `k`, checks `state_squashed[k]` (= `0`, E's flag), and spuriously decrements `state_memDeps[k]` (E's counter) — potentially waking E too early. The CL spec's §3.7 invariant "completeInst for `tid` during the walk are processed normally; the `!squashed` guard ... handle entries already walked" does NOT cover the post-walk reuse case.
- **Decision**: **Purely internal to MemDepUnit AND clearly resolvable → propose fix.** No cross-block interaction.
- **Proposed spec change** (§2.3 and §3.4):
  - §2.3 — change the `state_dependInsts` element width from `EntryIdxWidth` to a `{seqnum, slot_idx}` pair:
    ```
    | `state_dependInsts[idx][MaxMemDependents]` | (SeqNumWidth + EntryIdxWidth) × MaxMemDependents | Fixed-size array of {dependent_seqnum, dependent_slot_idx} pairs. Per-slot valid bit (1=occupied) + count field (log2(MaxMemDependents+1) bits). Bounded: on overflow, the dependent's `memDeps` is not incremented → speculates; LSQ catches violations |
    ```
    Width budget: with `SeqNumWidth=32` and `EntryIdxWidth=7` (IQSize=128), each dependent slot is 39 bits; `MaxMemDependents=8` ⇒ 312 bits per producer entry. Acceptable for an SRAM entry (cf. IQ consumer pool at `SeqNumWidth + log2(IQSize) + log2(MaxSrcRegs)` per consumer).
  - §3.4 `wakeDependents` — add a seqnum-verification step before the decrement:
    ```
    wakeDependents(inst):
        if not (inst.is_store or inst.is_atomic
                or inst.is_read_barrier or inst.is_write_barrier or inst.is_htm_cmd):
            return
        idx ← state_memDepHash[inst.seqnum]
        for each (dep_sn, dep_idx) in state_dependInsts[idx]:
            # Verify the dependent is still alive at the same slot (HW analog of C++ shared_ptr identity).
            # If dep_sn is gone from memDepHash, or resolves to a different slot, the entry was reused → skip.
            if state_memDepHash[dep_sn] != dep_idx: continue
            if state_squashed[dep_idx]: continue       # defense-in-depth (now redundant, kept for clarity)
            state_memDeps[dep_idx] ← max(state_memDeps[dep_idx] − 1, 0)   # buffered
            if state_memDeps[dep_idx] == 0 and state_regsReady[dep_idx]:
                pushWakeup(dep_sn)
        state_dependInsts[idx] ← empty
    ```
  - §2.4 `memDepHash` — clarify that the CAM lookup returns `{valid, slot_idx}` and that `state_memDepHash[sn] != dep_idx` is the explicit "stale reference" guard (the HW equivalent of C++'s `!woken_inst->inst` null-check at `mem_dep_unit.cc:474`).
  - Note on the `seqnum`-only alternative: storing just `seqnum` (without `slot_idx`) and looking up `state_memDepHash[dep_sn]` would also fix the bug (the lookup fails for squashed-and-erased seqnums). This costs `SeqNumWidth` per dependent (32 bits) vs. `SeqNumWidth + EntryIdxWidth` (39 bits) and trades the comparator for a CAM read. The `{seqnum, slot_idx}` pair is preferred because it avoids a CAM read on the wakeup critical path (a compare is cheaper than a hash lookup).

### Issue #2 (Minor) — `issue()` missing `validLFST` check

- **Review claim**: §3.5 `issue()` pseudocode compares `state_LFST[ssid] == inst.seqnum` without first checking `state_validLFST[ssid]`, deviating from C++ `store_set.cc:294`.
- **Validity**: **VALID (confirmed).** C++ evidence — `store_set.cc:294`:
  ```cpp
  if (validLFST[store_SSID] && LFST[store_SSID] == issued_seq_num) {
      DPRINTF(StoreSet, "StoreSet: store invalidated itself in LFST.\n");
      validLFST[store_SSID] = false;
  }
  ```
  The C++ short-circuits on `validLFST[store_SSID]` first. The CL spec §3.5 omits this guard.
- **HW-friendliness**: Not a HW adaptation — this is a faithful gem5 invariant. Omitting the check is a latent hazard: after a prior `issue()` invalidated `validLFST[ssid]`, the `LFST[ssid]` SRAM retains the stale seqnum until the next `insertStore` overwrites it. If a spurious re-issue of the same store (or a seqnum-wrap collision) occurred, the bare `LFST[ssid] == seqnum` check would re-match and re-invalidate (idempotent but wasteful). With `SeqNumWidth=32` the wrap risk is negligible, but the check is cheap and matches C++.
- **Decision**: **Purely internal → propose fix.**
- **Proposed spec change** (§3.5):
  ```
  issue(inst):
      if not inst.is_store: return
      pending_storeList_remove(inst.seqnum)            # buffered
      ssid ← state_storeList[inst.seqnum]
      if state_validLFST[ssid] and state_LFST[ssid] == inst.seqnum:   # C++ store_set.cc:294
          pending_lfst_invalidate(ssid)                # state_validLFST[ssid] ← 0 next edge
  ```

### Issue #3 (Minor) — Ambiguous `dependInsts` valid-bit wording

- **Review claim**: §2.3 says "Per-slot valid bit or count field" — the "or" leaves the encoding to the implementer.
- **Validity**: **VALID.** The CL spec §2.3 line for `state_dependInsts[idx][MaxMemDependents]` literally reads "Per-slot valid bit or count field." For RTL, both are needed: a per-slot valid bit (to detect "is this slot occupied") AND a count (to detect "is the list full" without scanning all valid bits). C++ uses `std::vector::size()` for the count and `vector::push_back` for occupancy — the HW analog is valid-bit + count.
- **HW-friendliness**: The recommended encoding (per-slot valid + count) is the standard SRAM-list encoding. No C++ deviation.
- **Decision**: **Purely internal → propose fix.**
- **Proposed spec change** (§2.3): replace "Per-slot valid bit or count field." with:
  ```
  Per-slot valid bit (1 = slot occupied) AND a count field (log2(MaxMemDependents+1) bits) tracking occupancy. The count gates overflow: on `append`, if count == MaxMemDependents, drop (speculate). The valid bits support O(1) iteration filtering; the count supports O(1) fullness check.
  ```
  (This fix composes with Issue #1's width change — the valid+count fields are metadata for the `{seqnum, slot_idx}` pair array.)

### Issue #4 (Minor) — Two barrier SN set implementations offered

- **Review claim**: §2.6 presents both a CAM and an OR-reduce "oldest outstanding barrier SN" simplification without picking one as normative.
- **Validity**: **VALID.** §2.6 says "Small CAMs / register files of outstanding barrier seqnums" (primary) and then a "HW simplification (recommended): OR-reduce each set to a single 'oldest outstanding barrier SN' per type" (alternative). C++ uses `std::unordered_set<InstSeqNum>` (`mem_dep_unit.hh:247, 250`) — a hash set with no ordering; `hasLoadBarrier()`/`hasStoreBarrier()` (`hh:253, 256`) just test non-empty. So the C++ semantics only require a set-membership test, which a CAM satisfies directly. The OR-reduce alternative over-serializes (a new memory inst depends on the oldest outstanding barrier even if a younger barrier is the true dependency) — conservative but not gem5-faithful.
- **HW-friendliness**: The OR-reduce is a legitimate area optimization (one comparator + one register per barrier type vs. a small CAM). But it changes the dep-graph shape (more false dependencies), so it is a behavioral deviation, not just an encoding choice. For a CL spec that aims at gem5 fidelity, the CAM should be normative.
- **Decision**: **Purely internal → propose fix.**
- **Proposed spec change** (§2.6): mark the CAM as normative and demote the OR-reduce to an explicitly-labeled area optimization:
  ```
  **Normative encoding:** small CAM (or register file with valid bits) of outstanding barrier seqnums, matching C++ `std::unordered_set` semantics. `hasLoadBarrier()`/`hasStoreBarrier()` are CAM any-match queries.
  **Optional area optimization (behavioral deviation):** OR-reduce each set to a single "oldest outstanding barrier SN" per type. Conservative (over-serializes when multiple same-type barriers are outstanding). Selectable via a parameter for area-constrained RTL; default off (matches C++).
  ```

### Issue #5 (Nit) — `issue()` unused `pc` argument

- **Review claim**: §1.1 lists `pc` in the `issue` method signature, but §3.5 pseudocode derives SSID from `state_storeList[inst.seqnum]` and never uses `pc`.
- **Validity**: **VALID (confirmed).** C++ evidence — `mem_dep_unit.cc:590` calls `depPred.issued(inst->pcState().instAddr(), inst->seqNum, inst->isStore())`, and `StoreSet::issued` (`store_set.cc:265-298`) does BOTH a `storeList` erase by `issued_seq_num` (line 277-281) AND an SSIT lookup on `issued_PC` (line 272) to get the SSID for the LFST invalidation check. The CL spec §3.5 replaces the SSIT-on-PC lookup with a `storeList[seqnum]` lookup — a HW optimization that avoids a second SSIT read port on the issue path. This is sound because `storeList[sn]` was populated at `insertStore` only when the SSIT entry was valid (§3.1 `insertStore`: `if not e.valid: return` before `pending_storeList_insert`), so the SSID is already cached. But the `pc` arg in the signature is then dead.
- **HW-friendliness**: Deriving SSID from `storeList` (a small seqnum→SSID CAM) instead of re-reading SSIT is a sensible HW adaptation — it avoids burning an SSIT read port on the issue critical path. The CL spec should commit to this adaptation and drop the unused `pc`.
- **Decision**: **Purely internal → propose fix.**
- **Proposed spec change** (§1.1 and §3.5): drop `pc` from the `issue` method signature:
  - §1.1 table row: `| issue | seqnum, is_store | — | issue(inst) | Notify: memory inst selected for issue (updates storeList/LFST) |`
  - §3.5 pseudocode: unchanged (already doesn't use `pc`).
  - Add a one-line note in §3.5: "SSID is derived from `state_storeList[seqnum]` (cached at `insertStore`) rather than re-reading SSIT, avoiding an SSIT read port on the issue path. This is a HW-friendly deviation from C++ `store_set.cc:272`."

### Issue #6 (Nit) — `insertStore` capture variable not shown

- **Review claim**: §3.1 `insertStore` comment says "capture valid_entry BEFORE checkClear" but the pseudocode "does not show an explicit `valid_entry` local variable — it appears to call `checkClear()` and then re-lookup."
- **Validity**: **PARTIALLY VALID — the review's "re-lookup" claim is incorrect, but the clarity concern stands.** Reading the CL spec §3.1 `insertStore` pseudocode carefully:
  ```
  insertStore(store_PC, store_SN):
      e ← state_SSIT.lookup(store_PC)    # combinational; capture valid_entry BEFORE clear
      pending_checkClear()                # ticks counter; may schedule global clear
      if not e.valid: return
      pending_lfst_write(e.ssid, store_SN)
      pending_storeList_insert(store_SN, e.ssid)
  ```
  There is **no re-lookup** — the same `e` from the initial lookup is used for both `e.valid` and `e.ssid` after `pending_checkClear()`. The capture is implicit in the local variable `e`. The review misread the pseudocode.
  However, the comment "capture valid_entry BEFORE clear" is misleading: it suggests a separate `valid_entry` bool (mirroring C++ `store_set.cc:205`'s `bool valid_entry = st_entry && st_entry->isValid();`), when in fact the whole entry `e` is captured. The C++ captures `valid_entry` separately because `checkClear()` may call `clear()` which immediately invalidates `st_entry` in-place — so `st_entry->isValid()` after `checkClear()` would return false even for a previously-valid entry. The CL spec does not have this problem because `pending_checkClear()` is buffered (the clear is applied at `@update_ff`, not combinationally), so `state_SSIT` is unchanged during the current `@update_once`. The CL spec is actually *more correct* than C++ here (no stale-pointer read after clear).
- **HW-friendliness**: The CL's buffered-clear model eliminates the C++ latent bug where `st_entry->getSSID()` is read after `clear()` may have invalidated the entry (`store_set.cc:215` after `209`). The comment should reflect this.
- **Decision**: **Purely internal → propose fix (clarity only).**
- **Proposed spec change** (§3.1 `insertStore` comment): replace the comment with:
  ```
  insertStore(store_PC, store_SN):
      e ← state_SSIT.lookup(store_PC)    # combinational; captured before pending_checkClear
      pending_checkClear()                # ticks counter; global clear (if any) is buffered → applied at @update_ff, does NOT affect this cycle's `e`
      if not e.valid: return
      pending_lfst_write(e.ssid, store_SN)       # state_LFST[ssid] ← store_SN next edge
      pending_storeList_insert(store_SN, e.ssid)
  ```
  And in §4.2 `checkClear` row, replace "SSIT lookup result is captured **before** the clear (the `valid_entry` snapshot) — the stale read is safe" with: "SSIT lookup result `e` is captured before `pending_checkClear`; because the clear is buffered (`@update_ff`-committed), `state_SSIT` is unchanged during the current `@update_once`, so `e` remains valid throughout. (C++ `store_set.cc:205-215` captures `valid_entry` separately because its `checkClear()` clears SSIT in-place.)"

### Issue #7 (Nit) — No StoreSet state-transition summary table

- **Review claim**: §3.6 `violation()` 4-case SSID merge is in pseudocode but not summarized as a table.
- **Validity**: **VALID.** The 4 cases match C++ `store_set.cc:120-177` exactly (verified case-by-case). A table would aid RTL reference.
- **HW-friendliness**: None — pure documentation.
- **Decision**: **Purely internal → propose fix.**
- **Proposed spec change** (§3.6): add the table after the pseudocode:
  ```
  | load SSIT valid | store SSIT valid | Action |
  |:---:|:---:|---|
  | 0 | 0 | Allocate new SSID via `calcSSID(load_pc)`; insert both PCs into SSIT with the new SSID. |
  | 1 | 0 | Copy load's SSID to store: `SSIT.insert(store_pc, load_ssid)`. |
  | 0 | 1 | Copy store's SSID to load: `SSIT.insert(load_pc, store_ssid)`. |
  | 1 | 1 | Lower SSID wins; the higher-SSID PC is updated to the lower SSID. (Merge is partial: only one PC's SSIT entry is rewritten; orphaned LFST entries persist until periodic clear.) |
  ```

### Issue #8 (Nit) — SSIT banking unspecified

- **Review claim**: §2 mentions SSIT banking but bank count and hash are unspecified.
- **Validity**: **PARTIALLY INVALID.** The review missed §4.4, which explicitly specifies the banking: "Bank the SSIT into `MaxWidth` banks via `bank_index = PC[log2(MaxWidth)+1 : 2]` so each insert lane hits its own bank." Both the bank count (`MaxWidth`) and the hash (`PC[log2(MaxWidth)+1:2]`) ARE specified. §4.4 also specifies training-vs-insert bank-conflict behavior ("Violation Training ... takes priority over insert lookups on bank conflict").
  What is genuinely missing: the behavior for **same-bank simultaneous inserts** (two inserts with PCs hashing to the same bank in the same cycle). The hash `PC[log2(MaxWidth)+1:2]` means two PCs differing only in bits above `log2(MaxWidth)+1` collide.
- **HW-friendliness**: Same-bank serialization is a standard SRAM-banking consequence.
- **Decision**: **Purely internal → propose fix (one-line addition).**
- **Proposed spec change** (§4.4): append to the banking paragraph:
  ```
  Same-bank simultaneous inserts (two dispatch-lane PCs with identical `bank_index`) serialize: the lower-lane insert proceeds, the higher-lane insert stalls one cycle (its wakeup is delayed by 1 cycle — no correctness impact, since the LSQ catches any resulting ordering violation).
  ```

### Issue #9 (Nit) — `StallTimeout` counter width and action unspecified

- **Review claim**: §7 states `StallTimeout` as a parameter but the counter width and timeout action are unspecified.
- **Validity**: **VALID.** §7 says only "Cycles an entry may stall (`memDeps>0` and `regsReady`) before force-wake. 0 = disable (rely on LSQ). Forward-progress safety net for `MaxMemDependents` overflow." There is no `StallTimeout` equivalent in C++ — this is a CL/HW addition for forward progress (when `MaxMemDependents` overflow drops a dependency, the dependent speculates but may never be woken by the producer; the timeout force-wakes it so the LSQ can catch the violation).
- **HW-friendliness**: The force-wake-on-timeout is a sensible HW forward-progress mechanism. The spec should pin down the counter and action.
- **Decision**: **Purely internal → propose fix.**
- **Proposed spec change** (§7 and a new §3.x entry): add to §7 `StallTimeout` row: "Each MemDepEntry has a `log2(StallTimeout+1)`-bit down-counter, loaded with `StallTimeout` when `regsReady==1 && memDeps>0` is first observed, decremented each cycle the condition persists. On reaching 0: `pushWakeup(seqnum)` (force-wake, bypassing the `memDeps==0` check), and clear the counter. Disabled when `StallTimeout==0` (counter width 0; rely on LSQ violation detection)."
  Add a §3.x `pushWakeup` note: "The `StallTimeout` force-wake path enqueues directly into `state_pendingWakeups` with the same priority as `replay` (level 3)."

### Issue #10 (Nit) — No statistics section

- **Review claim**: C++ defines `insertedLoads`, `insertedStores`, `conflictingLoads`, `conflictingStores` (`mem_dep_unit.cc:110-117`); the CL spec omits these.
- **Validity**: **VALID.** C++ evidence — `mem_dep_unit.cc:108-119` defines `MemDepUnitStats` with exactly these four counters. The CL spec has no statistics section. Omission is appropriate for a CL spec (performance counters are orthogonal to cycle-accurate behavior), but a one-line note makes the omission explicit.
- **HW-friendliness**: None — statistics are not modeled in CL.
- **Decision**: **Purely internal → propose fix (one-line note).**
- **Proposed spec change** (§2 or §7): add a one-line note: "Statistics counters (`insertedLoads`, `insertedStores`, `conflictingLoads`, `conflictingStores` — `mem_dep_unit.cc:110-117`) are not modeled at CL; they are orthogonal to cycle-accurate behavior."

### Review Accuracy Issue — Coverage gap #3 ("`completed` bit")

- **Review claim**: "The C++ `MemDepEntry` has a `completed` bit (`mem_dep_unit.hh` MemDepEntry class) that is set in `completeInst` and checked in `wakeDependents` to short-circuit double-wake. The CL spec doesn't model it explicitly."
- **Validity**: **INVALID — the review conflated the `completed` FIELD with the `completed()` FUNCTION.** C++ evidence:
  - `mem_dep_unit.hh:207-208` — declares `bool completed = false;` (a field).
  - `mem_dep_unit.hh:167` — declares `void completed(const DynInstPtr &inst);` (a method).
  - `mem_dep_unit.cc:407-427` — defines `MemDepUnit::completed(inst)`: removes the entry from `instList` and `memDepHash`, nulls the hash entry. This is a **function**, not a field write.
  - `mem_dep_unit.cc:433` — `completeInst` calls `completed(inst);` (the function).
  - Grepping `mem_dep_unit.cc` for `completed`: only line 407 (function def), line 433 (function call), line 454 (debug print string). The `completed` **field** is **never set to `true` and never checked** anywhere in `mem_dep_unit.cc`. It is dead code.
  - `wakeDependents` (`mem_dep_unit.cc:461-494`) checks `!woken_inst->inst` (null-guard, line 474) and `!woken_inst->squashed` (line 488) — it does NOT check `woken_inst->completed`.
- **Conclusion**: The `completed` field is dead code in C++. The CL spec's omission is correct — there is nothing to model. The `completed()` **function** (entry removal) IS modeled by the CL spec §3.4 `completed(inst)`. The review's Coverage gap #3 should be retracted or corrected.
- **Decision**: No spec change needed. Recommend the review author correct Coverage gap #3.

---

## Cross-Block Interactions Verified

### CBI-1: LSQ violation → IEW → IQ → MemDepUnit StoreSet training path — **CROSS-BLOCK CONFLICT (flag for arbitration)**

- **What the review checked**: routing consistency of the violation→training path across LSQ, IEW, MemDepUnit specs.
- **C++ ground truth** (`iew.cc:1318-1340`):
  - LSQ sets a sticky `violation(tid)` flag; IEW polls `ldstQueue.violation(tid)`.
  - IEW calls `ldstQueue.getMemDepViolator(tid)` → returns the violator `DynInstPtr` (line 1324).
  - IEW calls `instQueue.violation(inst, violator)` (line 1334) — passes **both DynInsts** (the store `inst` and the violator load).
  - IQ forwards to `memDepUnit->violation(store_inst, violating_load)` — passes DynInsts.
  - `MemDepUnit::violation` (`mem_dep_unit.cc:573-582`) extracts PCs internally: `depPred.violation(store_inst->pcState().instAddr(), violating_load->pcState().instAddr())`.
  - The squash path is separate: `squashDueToMemOrder(violator, tid)` (line 1337) carries only the violator seqnum.
- **CL spec consistency check**:
  | Spec | Violation payload | Match? |
  |------|-------------------|--------|
  | LSQ §1.4 `violation` CallerIfcCL | `(tid, store_seqnum, load_seqnum)` — **seqnums** | ❌ (C++ passes DynInsts) |
  | LSQ §3.7 narrative | `{store_pc, load_pc, store_seq, load_seq}` — **both PCs and seqnums** | Internally inconsistent with §1.4 |
  | IEW §1.10 `lsq_store_violation` / `lsq_store_violator_seqnum` | **seqnum only** (violator seqnum for squash path) | ❌ (no PC carried for training) |
  | IEW §5.3 narrative | "mdu_violation_valid (parallel side-channel to MemDepUnit for StoreSet training)" — **payload unspecified** | Ambiguous |
  | IQ §2.7 `violation` CalleeIfcCL | `store: DynInst, load: DynInst` — **DynInsts** | ✅ matches C++ |
  | MemDepUnit §1.1 `violation` CalleeIfcCL | `store_pc, load_pc: AddrWidth × 2` — **PCs only** | ❌ (C++ receives DynInsts, extracts PCs internally) |
- **Conflict**: The violation payload is inconsistent across the four specs. LSQ says seqnums; IEW says seqnum (squash path) + unspecified (training path); IQ says DynInsts; MemDepUnit says PCs. The C++ passes DynInsts end-to-end and lets MemDepUnit extract PCs.
- **Why this is a cross-block conflict**: Resolving it requires touching LSQ §1.4, IEW §1.10/§5.3, IQ §2.7, and MemDepUnit §1.1 simultaneously. The MemDepUnit spec cannot unilaterally change its `violation` signature without breaking the IQ→MDU call site, and the IQ spec cannot unilaterally change its `violation` signature without breaking the IEW→IQ call site.
- **Recommendation for main-agent arbitration**: Pick one of:
  - **(A) End-to-end DynInsts (matches C++ exactly):** LSQ §1.4 carries `(tid, store_inst, load_inst)`; IEW forwards DynInsts; IQ §2.7 receives DynInsts; MemDepUnit §1.1 receives DynInsts and extracts PCs internally (matching `mem_dep_unit.cc:580-581`). This is the lowest-deviation option but requires the CL model to pass DynInst pointers across block boundaries (acceptable in PyMTL3 CL).
  - **(B) End-to-end PCs (HW-friendly):** LSQ extracts PCs from the violating insts and carries `(tid, store_pc, load_pc)` on the training path, separate from the `(tid, violator_seqnum)` squash path. IEW forwards PCs; IQ forwards PCs; MemDepUnit §1.1 receives PCs (no change). This matches the MemDepUnit spec as written and is more HW-friendly (no DynInst pointer passing), but deviates from C++ (PC extraction moves from MemDepUnit to LSQ).
  - **(C) Seqnums + PC lookup at IQ:** LSQ carries `(tid, store_seqnum, load_seqnum)`; IQ looks up PCs from its `state_iq_entry[]` (seqnum→PC) before calling MemDepUnit.violation(store_pc, load_pc). This requires the IQ to retain PC for squashed insts (the violator load may already be squashed when training fires — verify PC is still available).
  - **Reviewer's recommendation**: Option (B) is most HW-friendly and keeps the MemDepUnit spec unchanged. But it requires LSQ and IEW spec edits. Flag for arbitration.

### CBI-2: MemDepUnit → IQ wakeup push 2-cycle latency — **CONSISTENT**

- **What the review checked**: MDU §4.3 claims 2-cycle total latency (event → IQ select-eligible); IQ §5.3 claims "MDU wakeup → select-eligible: 1 cycle." Are these consistent?
- **Verification**:
  - MDU §4.3: event in cycle N (`@update_once`) → `pending_wakeup_enqueue` buffered → cycle N+1 `@update_ff` commits to `state_pendingWakeups` → cycle N+1 `@update_once` `up_push_wakeup` calls `s.iq_wakeup[i](sn)` → IQ callee buffers to `pending_mdu_wake[]` → cycle N+2 `@update_ff` commits `mem_deps_ready=1` + `addReadyMemInst` → cycle N+2 `@update_once` IQ selects. **Total: N → N+2 = 2 cycles.**
  - IQ §5.3: "MDU wakeup → select-eligible: 1 cycle" — this is the IQ-internal latency from `mdu_wakeup` callee call (cycle N+1) to select-eligible (cycle N+2) = 1 cycle.
  - MDU's 1-cycle registered output (§1.2: "registered push: events detected in cycle N appear on these ports in cycle N+1") + IQ's 1-cycle registered input = 2 cycles total. **Consistent.**
- **Note (not an MDU issue)**: IEW §4.4 says `IQ_WAKE_SELECT_CYCLES` default = 1 ("combined"), while IQ §8 says default = 2 ("registered-select, recommended"). This is an IEW↔IQ inconsistency, not an MDU issue. MDU's 2-cycle assumption matches IQ's recommended default (IQ_WAKE_SELECT_CYCLES = 2). If IQ_WAKE_SELECT_CYCLES = 1 were used (combinational `mdu_wakeup` callee), MDU's total would drop to 1 cycle — but MDU's spec doesn't preclude this; it just states the registered-path assumption.

### CBI-3: SSIT/LFST same-cycle lookup, next-cycle update — **CONSISTENT (verified correct)**

- **What the review checked**: §4.2 timing — combinational SSIT/LFST read in `@update_once`, writes buffered and committed at `@update_ff`.
- **Verification**:
  - C++ `store_set.cc:232-262` `checkInst`: combinational read of SSIT + LFST (returns 0 or LFST[ssid]).
  - C++ `store_set.cc:200-229` `insertStore`: SSIT read is combinational; LFST/storeList writes happen in the same function call (immediate in C++).
  - CL spec §4.2: `checkInst(PC)` is combinational; `insertStore` LFST write is buffered (`pending_lfst_write`), committed at `@update_ff` ⇒ visible next cycle.
  - The CL spec's "same-cycle lookup, next-cycle update" is a HW-friendly decomposition of C++'s immediate-write model. A store dispatched in cycle N updates `state_LFST[ssid]` at the N+1 edge; a load dispatched in the same cycle N reads the pre-update LFST and won't see that store as a producer. §3.1 explicitly calls this out: "safe HW deviation — the LSQ detects any resulting violation and trains the predictor."
- **Consistent.** No action needed.

### CBI-4: Per-thread structure (SMT isolation) — **CONSISTENT (verified correct)**

- **What the review checked**: §1 "one MDU instance per hardware thread" eliminates the C++ SMT bug at `store_set.cc:309`.
- **Verification**:
  - C++ `store_set.cc:309`: `//@todo:Fix to only delete from correct thread` — the C++ `StoreSet::squash` walks the *entire* `storeList` (all threads' entries), not just the squashed thread's. This is a known C++ bug.
  - CL spec §1: "One MDU instance per hardware thread (`MaxThreads` instances)." Each MDU has its own `depPred` (StoreSet), so `depPred.squash` only walks that thread's `storeList`. The bug is structurally avoided.
- **Consistent.** The per-thread instantiation is a legitimate HW adaptation that fixes a C++ bug. No action needed.

### CBI-5: IQ → MDU method call coverage — **CONSISTENT**

- **What the review checked**: IQ calls `memDepUnit[tid].insert/insertNonSpec/insertBarrier/completeInst/issue/violation/reschedule/replay/squash/nonSpecInstReady` — all present in MDU §3.
- **Verification**:
  - IQ §4.1 `up_commit_inserts`: calls `memDepUnit[tid].insert(e.inst)`, `.insertNonSpec(e.inst)`, `.insertBarrier(e.inst)`.
  - IQ §4.3 `up_apply_wakeups`: calls `memDepUnit[inst.tid].completeInst(inst)`.
  - IQ §4.4 `up_select_issue`: calls `memDepUnit[inst.tid].issue(inst)`.
  - IQ §4.6 `up_apply_nonSpec`: calls `memDepUnit[inst.tid].nonSpecInstReady(inst)`.
  - IQ §4.7 Memory Replay: calls `memDepUnit[tid].reschedule(inst)`, `.replay()`.
  - IQ §4.9 `up_do_squash`: calls `memDepUnit[tid].squash(squashedSeqNum, tid)`.
  - IQ §2.7: `violation | store: DynInst, load: DynInst | Forward to memDepUnit[tid].violation()`.
  - All 10 methods present in MDU §3.1–§3.10. **Consistent.**

---

## Summary Table

| Issue | Severity | Validity | Action | Owner |
|-------|----------|----------|--------|-------|
| #1 Stale `dependInsts` after entry reuse | Major | VALID (C++ `hh:201`, `cc:273,556-560,474-488`) | Propose fix: store `{seqnum, slot_idx}` pairs; verify `memDepHash[dep_sn]==dep_idx` in `wakeDependents` | MDU spec |
| #2 `issue()` missing `validLFST` check | Minor | VALID (C++ `store_set.cc:294`) | Propose fix: add `state_validLFST[ssid] and` guard | MDU spec |
| #3 Ambiguous `dependInsts` valid-bit wording | Minor | VALID | Propose fix: "per-slot valid bit AND count field" | MDU spec |
| #4 Two barrier SN implementations | Minor | VALID (C++ `hh:247,250,253,256`) | Propose fix: CAM normative, OR-reduce optional | MDU spec |
| #5 `issue()` unused `pc` argument | Nit | VALID (C++ `cc:590`, `store_set.cc:272`) | Propose fix: drop `pc` from signature; document storeList-derived SSID as HW optimization | MDU spec |
| #6 `insertStore` capture variable | Nit | PARTIALLY VALID (review's "re-lookup" claim incorrect; comment is misleading) | Propose fix: update comment to reflect buffered-clear model | MDU spec |
| #7 No state-transition table | Nit | VALID (C++ `store_set.cc:120-177`) | Propose fix: add 4-row table | MDU spec |
| #8 SSIT banking unspecified | Nit | PARTIALLY INVALID (§4.4 specifies bank count + hash; only same-bank insert conflict missing) | Propose fix: add one-line same-bank serialization note | MDU spec |
| #9 `StallTimeout` counter/action | Nit | VALID (no C++ equivalent; CL/HW addition) | Propose fix: specify counter width + force-wake action | MDU spec |
| #10 No statistics section | Nit | VALID (C++ `cc:108-119`) | Propose fix: one-line omission note | MDU spec |
| Review Coverage gap #3 ("`completed` bit") | Nit | **INVALID** — `completed` field (`hh:208`) is dead code; review conflated with `completed()` function (`cc:407`) | No spec change; recommend review correction | Review author |
| CBI-1 Violation path payload | Cross-block | CONFLICT — LSQ/IEW/IQ/MDU specs disagree (seqnums vs PCs vs DynInsts); C++ passes DynInsts (`iew.cc:1334`) | **Flag for main-agent arbitration** — recommend option (B) end-to-end PCs (HW-friendly, MDU spec unchanged) but requires LSQ+IEW edits | Main agent |
| CBI-2 MDU→IQ 2-cycle latency | Cross-block | CONSISTENT — MDU §4.3 (2 cycles) = MDU 1-cycle register + IQ §5.3 (1 cycle) | No action | — |
| CBI-3 SSIT/LFST next-cycle update | Cross-block | CONSISTENT — HW-friendly decomposition of C++ immediate-write | No action | — |
| CBI-4 Per-thread SMT isolation | Cross-block | CONSISTENT — eliminates C++ `store_set.cc:309` bug | No action | — |
| CBI-5 IQ→MDU method coverage | Cross-block | CONSISTENT — all 10 methods present and called | No action | — |

---

## Notes for the Main Agent

1. **Issue #1 is the only blocker.** It is a real correctness hazard that the C++ avoids solely by virtue of `shared_ptr` object identity (`mem_dep_unit.hh:201`, `cc:273`). The CL spec's indexed-pool model breaks that identity, and the `state_squashed[dep_idx]` guard is provably insufficient after free-list reuse. The proposed fix (`{seqnum, slot_idx}` pairs + `memDepHash` verification) is localized to MDU §2.3 and §3.4 and does not touch any sibling spec.

2. **CBI-1 (violation payload) is the only cross-block conflict.** The MemDepUnit spec as written expects PCs, which is HW-friendly and matches what `depPred.violation` ultimately consumes. But the LSQ and IEW specs currently carry seqnums, and the IQ spec carries DynInsts. Resolution requires coordinated edits across LSQ/IEW/IQ/MDU. Recommend arbitration rather than a unilateral MDU-side change.

3. **The review's Coverage gap #3 is incorrect** and should not drive a spec change. The `completed` *field* (`mem_dep_unit.hh:208`) is dead code in C++; the `completed()` *function* (`mem_dep_unit.cc:407-427`) is correctly modeled by MDU §3.4 `completed(inst)`.

4. **Issues #2, #3, #6 should be addressed in the next spec revision** (correctness/hazards). Issues #4, #5, #7–#10 are editorial and can be folded in opportunistically.

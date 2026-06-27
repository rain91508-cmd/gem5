# LSQ CL Block Spec Review

**Review date:** 2026-06-26
**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md`
**Reference specs:** gem5 LSQ spec, O3_Execution_Spec, CONTEXT.md, ADRs 0003/0004/0005/0007
**Reference C++:** `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/lsq_unit.cc`, `src/cpu/o3/lsq.hh`

---

## Overall Assessment

The CL LSQ spec is **well-structured** with a clear 5-layer CL methodology, detailed per-entry field tables, FSM definitions, and pseudocode for major paths. It correctly implements the sticky+ack violation handshake (ADR 0003), covers split/unaligned accesses (ADR 0005), uses per-load stall tracking (HW-friendly deviation from gem5's global stall), and correctly delegates EA computation to FUPool (Phase B) with LSQ as Phase B2 memory access.

However, there is **one critical correctness gap** — the execute path does not save request state (vaddr, size, flags, store data) before issuing an asynchronous DTLB translation, and there is no mechanism to resume the load/store pipeline after DTLB response. This means loads/stores stall forever after a DTLB miss, and store data is lost when translation is needed. Additionally, there are several medium-severity issues with FSM transitions, missing fields, violation scan logic, and hierarchy consistency.

**Verdict: Major revision required** — the critical DTLB continuation bug and store data loss must be fixed before the spec is implementable.

---

## Issues by Criterion

### Criterion 1: Coverage

#### 1.1 [MEDIUM] DTLB translation continuation path missing

**Location:** §3.3 lines 300-306, §3.4 lines 456-460, §6.1, §6.2

When `execute_load`/`execute_store` is called and `eff_addr_valid == 0`, the spec issues a DTLB request, sets FSM to `Translating`, and clears `pending_exec_load`/`pending_exec_store`. After the DTLB response arrives (asynchronously, committed at `@update_ff`), there is no mechanism to resume the access:

- `pending_exec_load/store` is already consumed/cleared.
- The entry FSM transitions back to `Idle` (for loads, §6.1) or `Executed` (for stores, §6.2), but no `@update_once` block scans for entries that have just completed translation.
- The execute arguments (`vaddr`, `size`, `flags`, `store_data`) are not saved to state before the translation wait, so they are lost when `pending_exec_*` is cleared.

In gem5, `LSQRequest::finish()` callback directly continues the access (calling `read()`/`write()` or `sendPacketToCache()`) within the translation response path. The CL 5-layer model needs an equivalent continuation.

**Fix:** Before issuing DTLB req in Stage A, save all execute arguments (`vaddr`, `size`, `flags`, and `data` for stores) into the LQ/SQ entry state. Add a `@update_once` block (or extend `up_once_load`/`up_once_store`) that scans for entries in state `Translating` where `eff_addr_valid` has just become 1, and continues them through the forward/CAM/DCache path (for loads) or data-capture/violation-scan path (for stores). A per-entry `translation_complete` sticky bit or a small "translation done" queue can drive this.

#### 1.2 [MEDIUM] SQ entry missing `flags` field

**Location:** §2.2 lines 164-183

The LQ entry has a `flags` field (§2.1 line 140: `flags | FlagsWidth | LLSC/strictly-ordered/release/masked/...`). The SQ entry field list does **not** include a `flags` field, yet §2.2 line 184 states: "CAM flag decode: `is_masked`, `strictly_ordered`, `cache_maintenance`, `is_release`, `is_data_prefetch`, `is_llsc` are combinational decodes of the entry's `flags` field." The writeback path (§3.5) checks `se.is_release`, `se.is_data_prefetch`, `se.is_sc` — some of these are explicit 1-bit fields (`is_atomic`, `is_sc`, `is_all_zeros`) but others (`is_release`, `is_masked`, `strictly_ordered`, `cache_maintenance`, `is_data_prefetch`) have no backing field.

**Fix:** Add a `flags | FlagsWidth` field to the SQ entry, consistent with the LQ entry. Alternatively, decode from `inst.flags` via DynInstPtr, but then line 184 should say so and `se.is_data_prefetch` etc. should read from the inst field, not entry flags.

#### 1.3 [MEDIUM] Data-prefetch stores never mark `completed`, so SQ head never pops

**Location:** §3.5 lines 569-572

The data-prefetch store path advances `storeWBIt` and decrements `storesToWB` but does **not** set `next_sq_completed[state_storeWBIt] = 1`:

```python
if se.is_data_prefetch:
    next_storeWBIt[tid]  = (state_storeWBIt + 1) & (SQSize-1)
    next_storesToWB[tid] = state_storesToWB[tid] - 1
    continue
```

The SQ head batch-pop (`up_ff_store_complete` lines 607-608) only pops entries where `state_sq[head].completed == 1`. Since prefetch stores never set `completed`, they will sit at the SQ head forever, blocking all subsequent store completion pops.

In gem5, data-prefetch stores do `storeWBIt++` without calling `completeStore()`, but gem5 also does not have the batch-pop-on-completed model; prefetch stores are effectively skipped/ignored in the circular queue. The CL model's explicit `completed` flag requires that all `storeWBIt` advancement paths set `completed = 1` (or use a different mechanism).

**Fix:** Add `next_sq_completed[state_storeWBIt] = 1` in the data-prefetch path, matching zero-size stores (line 564). Note: this also fixes gem5's apparent inconsistency where prefetch stores don't decrement `storesToWB` — CL already decrements correctly.

#### 1.4 [LOW] LQ entry missing `pc` field for violation victim reporting

**Location:** §2.1 lines 129-150

The violation payload (§1.4 line 59, §3.4 lines 496-499) carries `load_pc` for LFST training. The LQ entry has `inst` (DynInstPtr, line 135) which can provide the PC via `inst.pc`. This works in CL but should be noted explicitly. For RTL, a dedicated `pc` field on the LQ entry (matching the SQ's PC needs) would avoid a DynInst dependency. Not a bug in CL, but a note for RTL conversion.

#### 1.5 [LOW] Snoop-driven ordering violation (possible_load_violation + snoop hit) path under-specified

**Location:** §1.7 line 106, §3.7 lines 631-632

The spec says: "Matching loads are marked `ReExec`; under TSO all younger loads are force-squashed." In gem5 (`lsq_unit.cc:488-496`), when a snoop hits a load that has `possibleLoadViolation == true`, it sets `memDepViolator` (triggers a violation/squash), not just `ReExec`. The CL spec describes snoop handling but does not explicitly state that a snoop hit on a `possible_load_violation` load triggers the sticky `violation` output with StoreSet training. This is a subtle but important path for TSO correctness.

**Fix:** Add a sentence to §1.7 and §3.7 clarifying that snoop hits on loads with `possible_load_violation=1` trigger the violation output (same path as store-on-load violation, oldest-load-wins arbitration).

---

### Criterion 2: Correctness

#### 2.1 [CRITICAL] Store data and load request state lost during DTLB translation wait

**Location:** §3.3 lines 300-306, §3.4 lines 456-460

This is the most serious issue. When `execute_load` or `execute_store` is called and translation is needed (`eff_addr_valid == 0`), the code:
1. Issues `dtlb_req(vaddr, ...)`
2. Sets FSM to `Translating`
3. Clears `pending_exec_load/store = None`
4. Returns

But it does **not** save `vaddr`, `size`, `flags` to the LQ/SQ entry. For stores, `data` is also lost (it only lives in the `pending_exec_store` tuple). After DTLB responds:
- `phys_addr` and `eff_addr_valid` are set in `@update_ff`.
- But `pending_exec_*` is already None, so Stage B (forward/CAM for loads, data-capture/violation-scan for stores) never runs.
- For stores, `execute_resp(is_load=0)` is never sent; data is never captured; violation scan never runs; the store is stuck in `Translating`→`Executed` (per §6.2) without its data written.
- For loads, the load is stuck in `Idle` (per §6.1) with `eff_addr_valid=1` but no D-Cache request ever issued and no forwarding attempted.

The LQ entry has `eff_vaddr` and `size` and `flags` fields (§2.1 lines 136, 139, 140) but they are never written in the execute path. The SQ entry also has `eff_vaddr` and `size` (§2.2 lines 169, 172) but they are never written.

**Fix:**
1. In `up_once_load` Stage A and `up_once_store` Stage A, before returning, save all execute arguments to entry state: `next_lq_eff_vaddr[lq_idx] = vaddr`, `next_lq_size[lq_idx] = size`, `next_lq_flags[lq_idx] = flags`, and for stores: `next_sq_eff_vaddr[sq_idx] = vaddr`, `next_sq_size[sq_idx] = size`, `next_sq_flags[sq_idx] = flags`, `next_sq_data_pending[sq_idx] = data` (or a dedicated staging buffer).
2. Add a continuation mechanism: after `@update_ff` commits a DTLB response (setting `eff_addr_valid=1`), the next `@update_once` must resume the entry through its pipeline. Options:
   - (a) A small "translation-complete" FIFO that pushes the entry index when `dtlb_resp` is processed; `@update_once` drains this FIFO and re-runs the load/store through Stages B/C.
   - (b) `@update_once` scans all entries in `Translating` state with `eff_addr_valid=1` and processes them (simple but less HW-friendly due to full CAM scan every cycle).
   - (c) Transition to a new FSM state `Translated` instead of back to `Idle`/`Executed`, and have `up_once_load`/`up_once_store` process entries in that state.
3. Ensure the store `data` is saved before clearing `pending_exec_store` — this is critical.

#### 2.2 [HIGH] Violation scan incorrectly skips loads with `possible_load_violation=1`

**Location:** §3.4 line 481

The violation CAM for stores has:
```python
if le.valid and le.eff_addr_valid and not le.possible_load_violation:
```

The `not le.possible_load_violation` guard is incorrect. The `possible_load_violation` flag marks younger loads that overlap an older *load* (for snoop-driven load-on-load checking). It must not prevent store-on-load violation detection. If a store executes and finds a younger overlapping load, that is an ordering violation regardless of whether that load also has `possible_load_violation` set.

In gem5 `checkViolations()` (`lsq_unit.cc:537-542`), the skip conditions are `!effAddrValid() || strictlyOrdered()` — there is no check for `possibleLoadViolation`.

**Fix:** Remove `not le.possible_load_violation` from the guard. Add `not le.strictly_ordered` (gem5 skips strictly-ordered loads in violation scans, `lsq_unit.cc:539`). The guard should be:
```python
if le.valid and le.eff_addr_valid and not le.strictly_ordered:
```

#### 2.3 [MEDIUM] Violation scan uses wrong iterator direction/termination vs gem5 for oldest-violator selection

**Location:** §3.4 lines 477-489

The CL spec iterates `lqi` from `store.lqIt` forward to `state_lq_tail[tid]` and selects the violator with the smallest `seqnum`:
```python
if violator is None or le.seqnum < violator.seqnum:
    violator = le.inst
```

Gem5 iterates forward from `lqIt` to `loadQueue.end()` and breaks when it encounters a load younger than an already-found violator (`lsq_unit.cc:580-581`):
```cpp
if (memDepViolator && ld_inst->seqNum > memDepViolator->seqNum)
    break;
```
Gem5 selects the **first** (oldest) overlapping load and breaks when it sees a younger one — but this relies on forward iteration (oldest to youngest). Since the CL code scans forward (oldest to youngest) and picks min seqnum, it achieves the same result (first match has smallest seqnum, subsequent matches have larger seqnum so the min stays the first). However, the `break` in gem5 is an optimization (once you find a younger violator after an older one, you can stop because the oldest is already found). The CL code scans all the way to tail which is slightly less efficient but functionally correct.

**Note:** The comment in §3.7 line 630 says "Oldest-store-wins arbitration when multiple stores detect violations the same cycle." This refers to arbitration *across stores* when multiple stores execute in the same cycle (multi-issue), not to which load is selected within a single store's scan. The terminology is slightly confusing but the arbitration logic is not shown in the pseudocode; it should be specified more explicitly.

**Fix:** The iteration logic is functionally correct (picks oldest violator). Optionally add the early-termination optimization (`break` when a younger violator is found after an older one). Clarify that "oldest-store-wins" in line 59 refers to multi-store arbitration (when `StorePorts > 1`), not load selection.

#### 2.4 [MEDIUM] Store execute captures data at `@update_once` via `next_*` but DTLB path loses it

**Location:** §3.4 lines 463-465

For the non-translation case, the store data is written via `next_sq_data[sq_idx] = data`, which gets committed at the next `@update_ff`. This is correct per the CL 5-layer convention. However:

1. As noted in issue 2.1, when translation is needed, `data` is never saved.
2. The FSM transition `Translating→Executed` (§6.2 line 812) says "DTLB resp applied, data captured at edge." But data capture happens in `@update_once` (Stage B), not at the edge (`@update_ff`). The `@update_ff` only copies `next_sq_data` to `state_sq_data`, but `next_sq_data` is only set when Stage B runs, which doesn't happen after translation.

**Fix:** Separate the FSM transition semantics. After translation completes, the entry should transition to a state where Stage B runs (data capture + violation scan), not directly to `Executed`.

#### 2.5 [MEDIUM] LQ insert path does not save `eff_vaddr`, `size`, `flags`, `inst` fields completely

**Location:** §3.1 lines 257-269

`up_ff_lq_insert` sets `valid`, `seqnum`, `eff_addr_valid=0`, `fsm=Idle`, `stalled=0`, and advances tail/count. But it does **not** initialize:
- `eff_vaddr`
- `phys_addr`
- `size`
- `flags`
- `inst` (DynInstPtr)
- `sqIt`
- `stalling_store_seq`
- `pending_resp`
- `resp_data`
- `possible_load_violation`
- `has_stale_translation`
- `split`

Some of these are set at execute time (eff_vaddr, size, flags come from execute_load), but `inst` and `sqIt` are available at insert time (sqIt is documented as "= state_sq_tail[tid] at insert", §2.1 line 148). Also, for the DTLB continuation fix (issue 2.1), these fields must be properly initialized.

The store insert path (§3.2) has a similar issue — it is described as "Identical pattern" but should at minimum initialize `is_atomic`, `is_sc`, `is_all_zeros`, `lqIt`.

**Fix:** Initialize all fields in the insert pseudocode. At minimum, set `inst`, `sqIt`/`lqIt`, `size=0`, `eff_addr_valid=0`, `fsm=Idle`, `stalled=0`, `pending_resp=0`, `possible_load_violation=0`, `has_stale_translation=0`, `is_atomic`/`is_sc`/`is_all_zeros` from insert flags, `split` to zero.

#### 2.6 [MEDIUM] SQ `fsm` field listed as 2 bits, but 4 states require 2 bits minimum; reset value and encoding not specified

**Location:** §2.2 line 182, §6.2

The SQ FSM has 4 states (`Idle`, `Translating`, `Executed`, `Committed`) which fit in 2 bits. But §6.2 lists `Committed` as a state and says "Committed→freed (D-Cache completion → batch head pop)". However, the writeback path §3.5 does not set `next_sq_fsm` to `Committed` when a store is sent; it sets `next_sq_committed = 1` (line 592). The FSM state and the `committed` bit are redundant. Also, when `commit_stores` sets `canWB=1`, the FSM doesn't transition (it stays in whatever state it was — `Executed` per §6.2). The state name `Committed` is confusing because `canWB=1` means "eligible for writeback", not "committed to cache".

The LQ FSM is 3 bits for 5 states (which fits). But the transition `Translating→Idle` (§6.1 line 801) is wrong — after translation, the entry should not return to `Idle` (which means "awaiting issue"). It should continue to forward/DCache.

**Fix:**
- Redefine SQ FSM states to be distinct from the `committed` flag bit, or remove the FSM and track with explicit bits (`canWB`, `committed`, `completed` already exist).
- Fix LQ FSM transition from `Translating`: after translation completes, go to a state like `Translated` or `ReadyForAccess` that triggers the forward/CAM scan, not back to `Idle`.

#### 2.7 [LOW] TSO `break` in writeback loop may leave non-TSO stores unsent on the same cycle

**Location:** §3.5 line 596

```python
if needsTSO: break  # TSO: one store per cycle
```

This `break` is after the store is sent (lines 591-595). Under TSO only one store is sent per cycle, which is correct. But the `break` is at the end of the loop body after sending, so it exits after sending one store. For non-TSO, the loop continues to potentially send multiple stores per cycle. This is correct. However, the blocked-store retry path (lines 544-555) does `continue` (not `break`), which means after retrying a blocked store, it falls through to the normal path. That's also correct because `next_isStoreBlocked=0` and `continue` skips the rest of the loop body for that iteration. But since `continue` goes to the next `for tid` iteration (not the next store), it works for one thread. Fine.

---

### Criterion 3: Consistency (with upper-level specs and ADRs)

#### 3.1 [HIGH] LSQ described as "back-end of the IEW stage" — contradicts ADR 0007 (datapath sibling)

**Location:** Line 9

Line 9 says: "The LSQ is the memory-access back-end of the IEW stage." ADR 0007 and CONTEXT.md (line 57) state: "IEW is the control plane... Datapath blocks are siblings: ReadOperand, FUPool, LSQ, WriteBack." LSQ is a datapath **sibling** of IEW, not a child/backend of IEW.

The sibling list in line 5 lists `IQ_Block_Spec` and `MemDepUnit_Block_Spec` as siblings, but per CONTEXT.md (final post-review glossary), IQ and MemDepUnit are inside IEW (control plane), not LSQ's siblings.

**Fix:** Change line 9 to: "The LSQ is the Phase B2 memory-access datapath block, a sibling of IEW, FUPool, ReadOperand, and WriteBack within the O3 Execution subsystem." Update the sibling list in line 5 to: ReadOperand, FUPool, WriteBack (datapath siblings) and Scoreboard, PhysRegFile (shared siblings). Remove IQ and MemDepUnit from siblings (they are IEW children per ADR 0007 / CONTEXT).

Note: O3_Execution_Spec.md §1.2 diagram still shows LSQ inside IEW (lines 38-44), which is itself inconsistent with CONTEXT.md; that is an issue in the parent spec, not in LSQ.

#### 3.2 [MEDIUM] Violation handshake: missing `violation_ack` rdy and clear semantics do not match ADR 0003 in one detail

**Location:** §1.1 line 27, §3.7 lines 637-645

ADR 0003 says: "the LSQ holds `lsq_store_violation` asserted until IEW asserts `violation_ack`." The CL spec implements this correctly with `state_violation_valid` (§2.3 line 199) cleared by `violation_ack` in `@update_ff`. The payload fields (violator_store_seq/pc, violator_load_seq/pc) are held stable while `violation_valid=1`, which is correct.

However, §3.7 line 646 says: "A second violation detected on the same thread before violation_ack is dropped (oldest-store-wins, not queued)." This is correct behavior. But §1.4 line 59 says: "a second violation on the same thread before violation_ack is dropped (not queued)." This is fine.

One issue: §1.1 line 27 says `violation_ack.rdy()` is "always" ready. But if a second violation arrives between ack and the next detect, the ack clears the state — but there's a race: if violation is asserted cycle N, ack is received cycle M, but in cycle M (before @update_ff runs) a new violation is detected, the new violation would see `state_violation_valid=1` (still set from the previous violation, because clear happens in @update_ff which runs AFTER @update_once in the cycle ordering — wait, let's check the cycle order in §4.4:

```
Cycle N sim_tick():
  1. @update_ff (commit pending_* to state_*)
  2. flip (state_* visible)
  3. @update_once (read committed state_*, call CallerIfcCL)
  4. CalleeIfcCL methods (buffer new external requests)
```

So `violation_ack` is received in step 4 (CalleeIfcCL, buffered to `pending_violation_ack`). The next cycle's step 1 (`@update_ff`) clears `state_violation_valid`. Step 3 (`@update_once`) of that next cycle then sees `state_violation_valid=0` and can raise a new violation. This is correct — no race. The ack is buffered for one cycle and cleared in the next @update_ff, before the next @update_once runs. Good.

No fix needed on this specific point.

#### 3.3 [MEDIUM] Unified retry mechanism (ADR 0004): LSQ separates retry/block but ADR says "unified mechanism with failure-type field"

**Location:** §1.4 lines 60-62, §3.3 lines 382-413

ADR 0004 states: "collapse gem5's 5 distinct memory replay/retry paths... into a single unified retry mechanism: one retry path with a failure-type field... IEW §3.4/§4.8 must add the unified retry state machine with failure-type field." The LSQ spec has separate `load_retry` and `load_block` CallerIfcCL outputs, and separate `pending_load_retry`/`pending_load_block` queues. This is acceptable because:
- ADR 0004 says the unified retry state machine is in IEW Control, not LSQ.
- LSQ classifies D-Cache NAKs into retry (not blocked) vs block (cache blocked), which is the LSQ's responsibility.

However, §3.3 lines 382-387 classify retry vs block using `state_cacheBlocked`:
```python
if state_cacheBlocked:
    pending_load_block.push((seqnum, tid))
else:
    pending_load_retry.push((seqnum, tid))
```

But this classification happens in `@update_ff`, and `state_cacheBlocked` is set by `@update_ff` from the `cache_blocked` input. If the cache becomes blocked between the response arrival and @update_ff, the classification could be wrong. In gem5, the classification is done at response receive time based on whether the NAK was because the cache was blocked vs port contention. The CL model should classify based on the NAK response itself, not on `state_cacheBlocked` (which is a registered state that might lag).

**Fix:** The `dcache_resp` method should carry a `blocked` indication (whether the NAK was due to global cache block vs port contention), and the classification should use that field rather than `state_cacheBlocked`. This is more faithful to ADR 0004's failure-type concept.

#### 3.4 [MEDIUM] Phase B2 placement: LSQ does not compute EA — correctly delegated to FUPool

**Location:** Line 35, line 42

Line 35: "the effective address is computed in Phase B by the FU and is passed in; the LSQ performs DTLB translation (Phase B2) and the D-Cache/forwarding access."
Line 42: "The LSQ does **not** compute the EA."

This is consistent with CONTEXT.md (FUPool owns Phase B compute, LSQ is Phase B2) and ADR 0006. **Correct, no fix needed.**

#### 3.5 [LOW] Violation payload: internal scan uses `le.inst` (DynInstPtr), but interface uses seqnum+PC — acceptable for CL

**Location:** §3.4 line 488, lines 496-499

CONTEXT.md says "Violation payload carries seqnum + PC (not DynInst pointer)" — this refers to the **interface** signals, not internal state. The CL model uses DynInstPtr internally (which is fine for a CL model) and extracts seqnum+PC for the CallerIfcCL. This is acceptable. However, the LQ entry should probably have a dedicated `pc` field for clarity and to make the eventual RTL path more obvious (like the SQ has `inst` but doesn't have a separate PC field either).

**Fix (optional):** For consistency with the violation payload and to ease RTL conversion, add a `pc | PCWidth` field to both LQ and SQ entries, populated at insert from `inst.pc`.

#### 3.6 [LOW] `has_stale_translation`/TLBI handling mentioned but not fully specified

**Location:** §2.1 line 147, §2.2 line 179, §3.3 lines 441

The spec includes `has_stale_translation` fields and mentions TLBI shootdown, re-translation, and `TLBI_EXT_SYNC_COMP`. But it does not specify:
1. When/how `has_stale_translation` is set (which entries on a TLBI).
2. How `startStaleTranslationFlush()` maps to the CL interface (it's not listed in §1 interfaces).
3. How `checkStaleTranslations()` is queried (Commit drain check).
4. The `TLBI_EXT_SYNC_COMP` output signal is not in §1.4 outputs.

These features are marked "in scope" (§1.8 line 117) but the interface and behavior are incomplete.

**Fix:** Either add `tlbi_inv` CalleeIfcCL input, `tlbi_sync_comp` CallerIfcCL output, and a brief pseudocode section for stale-translation handling, or mark TLBI as out of scope for the baseline CL model and defer it.

---

### Criterion 4: HW-Friendliness

#### 4.1 [MEDIUM] SQ Forwarding CAM: per-store comparators and priority encoder not fully specified

**Location:** §2.4 lines 204-215

The forwarding CAM is described as a combinational search from `sqIt` backward to `storeWBIt` with 4 comparators per entry and a byte-select mux. This is generally HW-friendly. However:

1. The search range "from `load.sqIt` backward to `state_storeWBIt`" requires a circular backward scan with wrap-around. The spec says "Iterate sqi from load.sqIt backward (& (SQSize-1) wrap) until reaching state_storeWBIt" (lines 315-317). In hardware, this is a CAM with a valid-range mask (entries between storeWBIt and sqIt are searched). This is implementable but the mask logic should be noted.
2. Priority is "youngest matching store with full coverage wins; scan terminates on first full match." Since the scan goes from youngest to oldest, the first full match is the youngest — but the spec says "scan terminates on first full match" which means the FIRST full match (youngest) wins. However, a partial match from a younger store must also cause stall even if an older store has full coverage (per gem5 semantics, §2.2 point 7 of gem5 spec: "If the first overlapping store has only partial coverage, the load is stalled regardless of whether an older store has full coverage"). The CL pseudocode at lines 324-333 handles this correctly (partial overlap → stall immediately). Good.
3. The pseudocode shows a for-loop; in hardware this is a parallel CAM. The spec notes "combinational" which is correct.

**No major fix needed**, but the range-mask logic for the circular SQ scan should be made explicit (it's a CAM, not a sequential iteration).

#### 4.2 [MEDIUM] Multi-port execute buffering (per-port arrays) is good, but port arbitration not specified

**Location:** §1.2 lines 44, §1.4

The spec correctly uses per-port arrays `pending_exec_load[LoadPorts]`/`pending_exec_store[StorePorts]` for multi-issue (Issue 14). However:
- The IQ routes each issue to "the first free port slot" (line 44), implying the IQ does port allocation. But if the LSQ's `rdy()` deasserts per-slot after one accept, this creates a back-pressure mechanism that needs coordination. In hardware, the IQ needs to know which LSQ port slots are free. The `rdy()` method for `execute_load` says "entry FSM == Idle && !stalled[lq_idx] && any pending_exec_load[p] is None" — the "any is None" condition means the whole LSQ is not ready only when ALL port slots are occupied. But the port slot assignment is IQ-side; this creates an implicit contract that should be made explicit.
- DTLB port count is mentioned as "a separate parameter" (line 44) but not listed in §7 Design Parameters. If multiple execute requests arrive in the same cycle and need DTLB, the DTLB port contention needs handling.

**Fix:** Add `DTLBPorts` to §7 Design Parameters. Clarify that the IQ allocates port slots (LSQ provides per-port ready signals), and that DTLB port arbitration happens within `@update_once` (e.g., if 2 load executes arrive but only 1 DTLB port, one stays in `pending_exec_load` for the next cycle, gated by a per-port "consumed" bit).

#### 4.3 [LOW] Batch-pop of SQ head on completion is good; SquashWidth walk is good

**Location:** §3.5 lines 603-614, §3.8 lines 652-656

The multi-cycle squash walk (SquashWidth entries/cycle) and batch SQ head pop (WritebackWidth entries/cycle) are HW-friendly. The spec correctly notes parallel LQ+SQ walks halve latency. Good.

#### 4.4 [LOW] Per-load stall tracking is a good HW-friendly deviation

**Location:** §2.1 line 142-143, §3.3 lines 328-331, §3.6 lines 626-627

The spec correctly uses per-load `stalled[i]` + `stalling_store_seq[i]` instead of gem5's global `stalled` flag, noting this as a HW-preferred design with clear area trade-off analysis (gem5 spec §2.2 explicitly recommends this). Good.

However, the wakeup logic is not fully specified. §3.6 says: "Wakeup on storePostSend/completeStore matching stalling_store_seq → replay to IQ." But where does this happen? In `up_once_writeback_stores`, after a store is sent (line 591-596) or blocked-retry succeeds (line 548-555), there should be a CAM scan over LQ entries for `stalled[i] && stalling_store_seq[i] == se.seqnum` to clear `stalled[i]` and issue `replay`. Similarly for store completion in `up_ff_store_complete`. The spec does not show this CAM scan in the pseudocode.

**Fix:** Add the stall-wakeup CAM scan to `up_once_writeback_stores` (after `storePostSend`-equivalent actions) and to `up_ff_store_complete` (after batch-pop).

#### 4.5 [LOW] LQ CAM lookup by seqnum for dcache_resp needs a real CAM structure

**Location:** §3.3 lines 400-405

`cam_lookup_lq_by_seq(tid, seqnum)` is a combinational CAM over `state_lq[*].seqnum` to find the LQ index for an incoming D-Cache response. This is correct and HW-friendly (a seqnum-addressed content-addressable lookup). Not an issue, just noting it's properly specified.

---

### Criterion 5: Conciseness

#### 5.1 [LOW] "TESTMARKER" stray text on line 7

**Location:** Line 7

Line 7 ends with "WriteBack (Phase C result routing + in-flight tracking) TESTMARKER". This appears to be an editing artifact that should be removed.

#### 5.2 [MEDIUM] Excessive "Issue N" and "[C6]/[D2]" review-resolution annotations throughout

**Location:** Lines 7, 27, 29, 44, 127, 151, 194, 232, 233, 234, 362, 416, 505, etc.

The spec contains numerous references to resolved review issues (e.g., "Issue 14", "Issue 15", "Issue 2 fix", "resolution [D2]", "[C6]", "Blocker fix, Issue 1"). These are change-history annotations that were useful during spec development but make the spec harder to read as a standalone document. Per the conciseness criterion: "Is it concise and clear, without legacy functions/interfaces, change history?"

**Fix:** Remove all "Issue N" parentheticals and review-resolution tags from the final spec. The ADRs and review documents preserve the history; the spec itself should be clean.

#### 5.3 [LOW] Spec is generally well-structured but some sections are overly verbose

The spec includes detailed area-cost analysis for per-load stall (which is in the gem5 spec, not needed in CL), and the Layer assignment table (lines 417-421) is somewhat redundant with the CL 5-layer description in §1 paragraph 2. These are minor.

---

## Summary of Issues by Severity

| # | Severity | Location | Description |
|---|----------|----------|-------------|
| 2.1 | **CRITICAL** | §3.3, §3.4, §6.1, §6.2 | DTLB translation continuation path missing; store data lost; loads/stores hang after DTLB miss |
| 2.2 | **HIGH** | §3.4 line 481 | Violation scan incorrectly skips loads with `possible_load_violation=1` |
| 3.1 | **HIGH** | Line 9, line 5 | LSQ described as child of IEW; sibling list wrong (IQ/MemDepUnit not siblings per ADR 0007) |
| 1.1 | MEDIUM | §3.3, §3.4, §6.1, §6.2 | (Same root cause as 2.1) Execute arguments not saved before async DTLB wait |
| 1.2 | MEDIUM | §2.2 | SQ entry missing `flags` field |
| 1.3 | MEDIUM | §3.5 lines 569-572 | Data-prefetch stores never set `completed=1`, blocking SQ head pop |
| 2.3 | MEDIUM | §3.4 lines 477-489 | Violation arbitration terminology unclear; missing `strictly_ordered` skip |
| 2.4 | MEDIUM | §3.4, §6.2 | FSM transition `Translating→Executed` claims "data captured at edge" but data capture is combinational in @update_once |
| 2.5 | MEDIUM | §3.1, §3.2 | LQ/SQ insert pseudocode doesn't initialize all fields |
| 2.6 | MEDIUM | §6.1, §6.2 | FSM transitions incorrect: `Translating→Idle` for loads doesn't resume access; SQ FSM redundant with `committed` bit |
| 3.3 | MEDIUM | §3.3 lines 382-387 | Retry/block classification uses `state_cacheBlocked` registered state instead of response-embedded NAK type |
| 4.2 | MEDIUM | §1.2, §7 | DTLB port contention not specified; `DTLBPorts` parameter missing; port arbitration contract unclear |
| 4.4 | MEDIUM | §3.5, §3.6 | Per-load stall wakeup CAM scan not shown in writeback/completion pseudocode |
| 3.6 | LOW | §1, §3.3 | TLBI/stale-translation interface incomplete (missing `tlbi_inv` input, `tlbi_sync_comp` output) |
| 1.4 | LOW | §2.1 | LQ entry missing explicit `pc` field (uses `inst.pc` — works in CL) |
| 1.5 | LOW | §1.7, §3.7 | Snoop + possible_load_violation → violation path under-specified |
| 2.7 | LOW | §3.5 | TSO break placement correct but worth verifying |
| 3.2 | LOW | §3.7 | Sticky+ack handshake correct (no fix needed) |
| 3.5 | LOW | §3.4 | Internal DynInstPtr use acceptable for CL |
| 4.1 | LOW | §2.4 | Forwarding CAM range-mask logic could be more explicit |
| 4.3 | LOW | §3.5, §3.8 | Batch-pop and multi-cycle squash are good HW-friendly designs |
| 4.5 | LOW | §3.3 | CAM-based response lookup is good |
| 5.1 | LOW | Line 7 | Stray "TESTMARKER" text |
| 5.2 | MEDIUM | Throughout | "Issue N" / "[C6]"/"[D2]" review-resolution annotations should be cleaned up |
| 5.3 | LOW | Throughout | Minor verbosity in area analysis / layer table |

---

## Recommended Fix Priority

1. **Must fix before implementation:** Issues 2.1/1.1 (DTLB continuation + data save), 2.2 (violation scan guard), 1.3 (prefetch completion), 2.5 (field initialization), 2.6 (FSM transitions).
2. **Should fix for spec consistency:** Issues 3.1 (hierarchy wording), 1.2 (SQ flags field), 2.3 (violation scan strictly_ordered skip), 2.4 (FSM/transition semantics), 3.3 (retry classification), 4.4 (wakeup CAM), 5.2 (clean up issue annotations).
3. **Can fix incrementally:** Issues 3.6 (TLBI), 1.4/3.5 (pc fields), 1.5 (snoop violation), 4.2 (DTLB ports), 5.1 (TESTMARKER), 5.3 (verbosity).

---

## Positive Observations

- The 5-layer CL methodology is consistently applied: CalleeIfcCL buffers only, `@update_ff` mutates state only, `@update_once` does combinational work + CallerIfcCL calls.
- Physical-address forwarding and violation comparison is correctly mandated (deviation from gem5's virtual-address comparison, which is unsafe under aliasing).
- Per-load stall tracking (instead of gem5's global stall) is a well-justified HW-friendly deviation with area analysis.
- Sticky+ack violation handshake (ADR 0003) is correctly implemented with payload holding.
- Split/unaligned support (ADR 0005) is scoped with two-fragment tracking and partial-fault handling.
- LSQ correctly positions itself as Phase B2 (memory access), delegating EA computation to FUPool.
- TSO single-store-in-flight serialization via `storeInFlight` is correctly modeled.
- Multi-port per-load/store per-port execute buffers (Issue 14) are a well-designed extension beyond gem5's single-port model.
- The zombie-discard response buffer (`pending_dcache_resp` FIFO with `dcache_resp_stall`) correctly handles squashed-load responses.

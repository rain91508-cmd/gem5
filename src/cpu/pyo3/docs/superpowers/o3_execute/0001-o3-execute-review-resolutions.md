# O3 Execute CL Spec — Review Resolutions

> **Scope**: 7 execution-subsystem CL block specs (Scoreboard, FUPool, IQ, PhysRegFile, MemDepUnit, IEW, LSQ) + parent O3_Execution_Spec.
> **Inputs**: 7 review files (`docs/reviews/o3e/`), 7 sub-agent response files (`docs/reviews/o3e_respose/`), 4 user-arbitrated decisions.
> **ADRs**: 0001–0005 in `docs/changes/o3_execute/adr/`.

## Resolved Decisions Summary

### Cross-block conflicts (sub-agent consensus, evidence-based)

| # | Conflict | Resolution | ADR | C++ evidence |
|---|----------|------------|-----|--------------|
| C1 | IQ↔Scoreboard `getReg` caller | IQ view correct — Rename propagates readiness into IQ's internal `regScoreboard` shadow; IQ never queries main Scoreboard | — | `inst_queue.hh:533`, `inst_queue.cc:1475`, `rename.cc:1099` |
| C2 | FUPool↔IQ completion timing | Adopt FUPool `N+opLatency` (registered down-counter) | 0002 | `inst_queue.cc:962-963` |
| C3 | FU-free ownership | FUPool self-clears `unitBusy`; drop `freeUnitOnCompletion` from IQ | — | `fu_pool.cc:187` |
| C4 | PhysRegFile↔IEW write→read bypass | Remove IEW §1.3 bypass claim — decompose value-bypass (not needed) vs readiness-bypass (Scoreboard's concern) | — | `iew.cc:1407,1416` |
| C5 | Writeback Phase C ordering | Canonical: `wakeDependents → setReg → rf_write → wb_rob_update` | 0001 | `iew.cc:1407,1416` |
| C6 | LSQ↔IEW `lsq_store_violation` | Adopt sticky+ack; add `violation_ack` as IEW→LSQ input | 0003 | `lsq_unit.cc:415-423` |
| C7 | LSQ↔IEW `execute_resp` timing | IEW defers to LSQ §4.1 formula (includes DTLB component) | — | — |

### User-arbitrated decisions (grilling)

| # | Decision | Resolution | ADR |
|---|----------|------------|-----|
| D1 | PhysRegFile write timing | Phase C (writeback) — HW adaptation from gem5's execute-time write | 0001 |
| D2 | Violation payload type | Both seqnum + PC (seqnum for squash, PC for StoreSet training) | — |
| D3 | IEW replay/retry + SC | Simplified unified retry (one path, failure-type field) + SC essentials | 0004 |
| D4 | LSQ scope | Include: core correctness, memory ordering+SMT, translation (full split+TLBI). Exclude: HTM, local access/IPR | 0005 |

---

## Per-Block Spec Updates

### 1. Scoreboard (`Scoreboard_Block_Spec.md`)

**Conflict resolutions:**
- **[C1]** §1.2: Remove IQ as `getReg` caller. Only Rename calls `getReg`. The IQ uses its own internal `regScoreboard` shadow, populated by Rename via `readySrcIdx[]`.
- §1 intro, §7: Update to reflect IQ does not query the main Scoreboard.

**Internal fixes (from review response):**
- §4.6: Fix timing diagram — contradicts §4.3 registered-write semantics. Add N+5 column showing registered writeback visibility.
- §6: Fix FSM arrow — `setRegSquash` arrow drawn backwards (should point from squash state to cleared state).
- Add SMT note — C++ Scoreboard is thread-agnostic (`scoreboard.hh:75`, no `tid` parameter).
- Add drain handshake cross-reference (C++ has no reset method; drain is handled by the parent).
- Add slot allocation clarification — positional indexing, no slot concept in C++.
- Add WAW note — `rename.cc:1195-1201` confirms `setSerializeBefore` on busy non-serializing misc dest.

### 2. FUPool (`FUPool_Block_Spec.md`)

**Conflict resolutions:**
- **[C2]** §4.3: Keep `N+opLatency` completion timing (already correct). Document the 1-cycle shift from gem5's `N+opLatency-1` as a deliberate CL adaptation (ADR 0002).
- **[C3]** Confirm FUPool self-clears `unitBusy` on completion (already in §4.3).

**Internal fixes (from review response):**
- Add combinational `claimed[NumFUs]` mask for multi-issue double-alloc fix: accumulate across `getUnit` calls within one `@update_once` evaluation so the second call sees the first's claim. IQ-side contract: call `getUnit` in slot order.
- §5.5: Reword completion timing description for clarity.
- §3.2: Rewrite `getUnit` pseudo-code for clarity (combinational return + registered busy-bit update + combinational `claimed[]` mask).
- §2.4: Strengthen busy-bit semantics (registered, cleared by FUPool on completion).
- Add `pick_free_pending_slot()` policy note.
- Add do-not-care/reset/buffer notes for unused FU slots.
- Add `[IssueWidth]` replication notes for multi-issue.
- Add `ceil(log2(...))` width notes for FU index fields.
- `LatencyWidth`: keep as positive CL improvement over gem5 (parameterized latency field).

### 3. IQ (`IQ_Block_Spec.md`)

**Conflict resolutions:**
- **[C1]** §2.10: Confirm IQ uses Rename-initiated propagation (already correct). No change needed.
- **[C2]** §6.1: Update completion timing from `issue + op_latency - 1` to `N + opLatency` (ADR 0002).
- **[C3]** §2.5: Drop `freeUnitOnCompletion` method — FUPool self-clears `unitBusy` on completion.

**Blocker fix:**
- §4.2 (`addToDependents`/`addToProducers`): Add `isAlwaysReady` skip — instructions whose source is `isAlwaysReady` (e.g., unified InstReg like R0) must NOT be added to the dependency graph. Matches gem5 C++ `inst_queue.cc:1473-1474` (addToDependents) and `:1517-1518` (addToProducers).

**Major fixes:**
- §4.3 (`wakeDependents`): Fix if/elif bug — the spec uses two `if`s causing double `completeInst`. Change to `if/else if` matching gem5 C++ `:1097-1109`.
- Add deferred-wakeup resume mechanism — when the IQ is full / select can't issue, deferred wakeups must have a resume prologue in `up_apply_wakeups` to prevent deadlock. (CL-only addition; gem5 has no fanout cap.)
- Fix `clearInIQ`/`memOpDone` — fold into the if/elif fix. Matches C++ `:1103-1104`.
- Declare SVE pinned registers out-of-scope (RISC-V target). Matches C++ `:1126-1135`.
- Add `recordProducer` for NOPs — called at `iew.cc:1058` for instructions that don't execute but still produce a destination register.

**Minor/Nit fixes:** 13 items from the review response (naming, width, edge-notation, etc.).

### 4. PhysRegFile (`PhysRegFile_Block_Spec.md`)

**Conflict resolutions:**
- **[C4]** §5.3: Keep no-bypass (already correct). The IEW §1.3 bypass claim is removed (IEW's responsibility).
- **[C5]** §6.2: Update writeback ordering to canonical `wakeDependents → setReg → rf_write → wb_rob_update`.
- **[D1]** Document Phase C write as HW adaptation from gem5's execute-time write (ADR 0001).

**Internal fixes (from review response):**
- Add CC register class handling note (separate array, `getWritableReg` at `regfile.hh:244-260`).
- Add thread-agnostic note (C++ regfile construction at `regfile.cc:52-83`).
- Add reset/port-limits/`RF_WRITE_LATENCY` notes — these are HW additions not in C++, confirming deliberate CL enrichment.
- 10 Minor/Nit fixes from the review response.

### 5. MemDepUnit (`MemDepUnit_Block_Spec.md`)

**Conflict resolutions:**
- **[D2]** Update violation payload to both seqnum + PC. The violation signal from LSQ→IEW→IQ→MemDepUnit carries: violator seqnum (squash boundary), violator PC (SSIT training), load seqnum (alternative squash target), load PC (LFST training).

**Internal fixes (from review response):**
- Store `{seqnum, slot_idx}` pairs in `dependInsts` instead of bare seqnums — prevents stale references after SQ/LQ entry reuse. Verify `state_memDepHash[dep_sn] == dep_idx` before waking. Matches C++ evidence at `mem_dep_unit.hh:201`, `cc:273,556-560,474-488`.
- §4.4: Add same-bank insert conflict note (SSIT banking already specified; just note the conflict case).
- Fix §4.6 re-lookup claim — the pseudocode captures `e` once; CL buffered-clear model is correct (review's "re-lookup" claim was incorrect).
- Coverage gap #3 (`completed` bit): review was INVALID — `completed` field at `mem_dep_unit.hh:208` is dead code; review conflated it with `completed()` function at `cc:407-427`. No spec change needed.
- 10 Minor/Nit fixes from the review response.

### 6. IEW (`IEW_Block_Spec.md`)

**Conflict resolutions:**
- **[C4]** §1.3: Remove "PhysRegFile must forward same-cycle writeback data" bypass claim. Clarify: same-cycle wakeup is via Scoreboard's combinational `setReg` (readiness-bypass), NOT via PhysRegFile value-bypass. The consumer reads the value next cycle (registered write committed at clock edge).
- **[C6]** §1.10/§4.8: Update `lsq_store_violation` from "one-shot" to "sticky until `violation_ack`". Add `violation_ack` as an IEW→LSQ output (ADR 0003).
- **[C7]** Update `execute_resp` timing summary to reference LSQ §4.1 authoritative formula: forwarded-load = `DTLB_HIT_CYCLES + FORWARDING_LATENCY`, D-cache-load = `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES`.

**Scope additions (D3, ADR 0004):**
- Add unified memory retry mechanism: one retry path with a failure-type field (`reschedule | replay | retry | block | defer`) that selects the re-entry point. `reschedule`/`replay` re-enter via `scheduleReadyInsts`; `defer` re-enters via `executeInsts` directly; `retry`/`block` re-send to D-cache when port available.
- Add SC (store-conditional) essentials: at execute, set `canWB=true` but do NOT call `setExecuted()` (deferred to store writeback); at store writeback, check LL/SC reservation via `handleLockedWrite()`; on SC failure, schedule 1-cycle `WritebackEvent` completion; on success, normal store writeback.
- Add pre-execution fault handling: if a non-memory instruction carries a fault before execution, skip `inst.compute()` to preserve the fault (`iew.cc:1265-1273`).
- Add predicated-instruction writeback: when `!inst->readPredicate()`, call `forwardOldRegs()` to restore pre-rename dest values (`iew.cc:1267-1268`).
- Add store early completion on fault/false-predicate: non-conditional stores that fault or have false predicate are marked `setExecuted()` and sent to commit at execute time (`iew.cc:1242-1251`).
- Add software prefetch fault suppression: prefetch instructions have fault cleared after load execute (`iew.cc:1225-1227`).

**Missing signal additions:**
- Add `bc_strictly_ordered[MaxThreads]` signal (gates `replayMemInst` at `iew.cc:1505`).
- Add `bc_used_iq[MaxThreads]` / `bc_used_lsq[MaxThreads]` signals (Rename re-reads free entries).
- Add `iq_non_spec_thread` signal (per-thread, alongside `iq_non_spec_seqnum`).
- Add `iq_wake_count` signal (log2(IQSize+1), total dependents woken).

**Internal fixes:**
- Fix `fetchRedirect` clear inconsistency (investigate and align with gem5 C++).

### 7. LSQ (`LSQ_Block_Spec.md`)

**Blocker fix:**
- §3.5 (`commit_stores`): Fix to NOT advance `state_storeWBIt`. Use a separate commit-walk iterator (or iterate head→tail like gem5 `lsq_unit.cc:776-799`). `state_storeWBIt` is advanced ONLY by writeback-side operations (`storePostSend` `:1096`, SC failure `:908`, zero-size `:838`, data-prefetch `:843`, local-access `:925`). The current pseudo-code would cause committed stores to be skipped for writeback if implemented literally.

**Major CL-layering fix:**
- §3.3 (`dcache_resp` handling): Split into 3 layers per CL 5-layer discipline:
  - Layer 1 (`dcache_resp` CalleeIfcCL): buffer response into `pending_dcache_resp` only — NO CallerIfcCL calls.
  - Layer 5 (`@update_ff`): commit `pending_dcache_resp` → `state_*` (LQ entry update, fault, data) — NO CallerIfcCL calls, NO CAM lookup.
  - Layer 2-4 (`@update_once`): issue `execute_resp`/`load_retry`/`load_block` CallerIfcCL calls based on committed state.

**Conflict resolutions:**
- **[C6]** §1.4: Update violation to sticky+ack. Add `violation_ack` as an IEW→LSQ input in the §1.1 interface table (ADR 0003).
- **[D2]** Update violation payload to carry both seqnum + PC (violator seqnum+PC, load seqnum+PC).

**Scope additions (D4, ADR 0005):**
- Add full two-fragment split/unaligned support: split state machine (track two fragments per access), dual-translation (each fragment translated separately), partial-fault handling (fault reported with faulting fragment's info), load completes only when both fragments return.
- Add TLBI/stale-translation handling: `hasStaleTranslation` field on LQ/SQ entries, `startStaleTranslationFlush`, `TLBI_EXT_SYNC_COMP` handling.
- Add blocked-store retry path: `writebackBlockedStore()` re-sends the blocked store packet when D-cache unblocks (`lsq_unit.cc:802-809`).
- Add Result Queue/zombie discard: multi-entry `pending_dcache_resp` buffer (parameterized by `ResponseBufferDepth`), response discard mechanism for squashed loads (`++stats.ignoredResponses` at `:1107`).
- Add `effAddrValid` transition table: clear on partial-forwarding stall (`:1576`) and strictly-ordered reschedule (`:1361`).
- Add zero-size store and store-prefetch writeback skip (`:838, :843`).
- Add cache-maintenance writeback behavior: consumes a store port under TSO, `storeInFlight` hold-off.
- Add barrier-LSQ interactions: `iew_has_stores_to_wb` commit gate, release-store SQ-head enforcement consolidation.
- Add `bc_ldstq_count` backward-bus signal (LSQ occupancy for Fetch SMT `LSQCount` policy).
- Add `pending_exec_load`/`pending_exec_store` multi-issue buffering: per-port indexing for `LoadPorts`/`StorePorts ≥ 2`, with `rdy()` deassertion after first accept.

**Internal fixes:**
- Fix pseudo-code notation: use explicit `next_*` names in `@update_once` (not `state_*` with "# staged" hint). All `@update_once` state mutations must use `next_*` committed by `@update_ff`.
- Define `state_storeWBIt dereferenceable` as concrete iterator-validity condition (e.g., `storeWBIt != storeQueue.end()`).

**Out-of-scope declarations:**
- HTM (Hardware Transactional Memory): `htmStarts`/`htmStops`/`lastRetiredHtmUid`, transactional packet marking, HTM abort — out-of-scope for RISC-V baseline.
- Local access / IPR: `isLocalAccess()` bypass of D-cache, `localAccessor` callback — out-of-scope (gem5-specific).

### 8. O3_Execution_Spec (`O3_Execution_Spec.md`)

- §2.7: Remove IQ as `getReg` caller (only Rename queries the main Scoreboard).
- §3.4: Update writeback Phase C ordering to canonical `wakeDependents → setReg → rf_write → wb_rob_update` (ADR 0001).
- Line 254: Update completion timing reference to clarify the `N+opLatency` registered model (ADR 0002).

---

## Cross-Block Interface Changes

### New signals

| Signal | Direction | Width | Description |
|--------|-----------|-------|-------------|
| `violation_ack` | IEW → LSQ | 1 | Acknowledges receipt of `lsq_store_violation`; LSQ clears the sticky violation. |
| `bc_strictly_ordered[MaxThreads]` | IEW → Commit | 1 | Strictly-ordered flag gating `replayMemInst`. |
| `bc_used_iq[MaxThreads]` | IEW → Rename | 1 | IQ was used this cycle — Rename re-reads free entries. |
| `bc_used_lsq[MaxThreads]` | IEW → Rename | 1 | LSQ was used this cycle — Rename re-reads free entries. |
| `iq_non_spec_thread` | IQ → IEW | ThreadIdWidth | Per-thread non-speculative instruction thread ID. |
| `iq_wake_count` | IQ → IEW | log2(IQSize+1) | Total dependents woken this cycle. |
| `bc_ldstq_count` | LSQ → Fetch | log2(LQSize+SQSize) | LSQ occupancy for SMT `LSQCount` policy. |

### Modified signals

| Signal | Change |
|--------|--------|
| `lsq_store_violation` | Changed from one-shot to sticky (held until `violation_ack`). |
| `lsq_store_violator_seqnum` | Now accompanied by `lsq_store_violator_pc`, `lsq_load_seqnum`, `lsq_load_pc` (both seqnum + PC payload). |

### Removed interfaces

| Interface | Block | Reason |
|-----------|-------|--------|
| `freeUnitOnCompletion` | IQ → FUPool | FUPool self-clears `unitBusy` on completion (C3). |

---

## Verification Evidence

All validity claims were verified against gem5 C++ source by sub-agents. Key evidence:

| Claim | C++ evidence |
|-------|--------------|
| IQ uses internal `regScoreboard`, not main Scoreboard | `inst_queue.hh:533`, `inst_queue.cc:1475`, `rename.cc:1099` |
| gem5 FU completion at `issue + op_latency - 1` | `inst_queue.cc:962-963` |
| gem5 regfile write at execute, not writeback | `iew.cc:1266` (execute), `iew.cc:1407,1416` (writeback = wakeDependents + setReg only) |
| gem5 has NO value bypass in regfile | `regfile.hh:172-203` (getReg), `regfile.hh:263-294` (setReg) — plain vector::operator[] |
| gem5 violation is atomic read+clear | `lsq_unit.cc:415-423`, `iew.cc:1322` comment |
| gem5 `commitStores` does NOT touch `storeWBIt` | `lsq_unit.cc:776-799` |
| gem5 `isAlwaysReady` skip in addToDependents | `inst_queue.cc:1473-1474` |
| gem5 `wakeDependents` uses if/else if | `inst_queue.cc:1097-1109` |
| gem5 IQ frees FU (C++), but CL FUPool self-clears | `inst_queue.cc:833-836` (C++), `fu_pool.cc:187` (getUnit sets busy) |

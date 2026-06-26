# IEW Block — Spec Review

> CL spec: `src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md`
> gem5 spec: `src/cpu/pyo3/docs/block_spec_gem5/IEW_Block_Spec.md`
> Parent spec: `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
> C++ source verified: `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (lines cited inline)
> Reviewer notes: Verified squash priority, writeback ordering, phase ordering, and dispatch FSM against `iew.cc`. Cross-checked interface signals against the gem5 spec §3 interface tables.

## Summary

**PASS WITH MINOR ISSUES.** The CL spec is a well-structured, appropriately concise distillation of the ~3000-line gem5 spec into a 791-line CL implementation guide. It correctly captures the critical control flows: squash priority (memory violation `<=` beats branch mispredict `<`), writeback ordering (wakeDependents → setReg → rf_write → wb_rob_update), phase ordering within `tick()`, dispatch atomicity, skid-buffer priority, and the phased execution model consistent with `O3_Execution_Spec.md`. The most significant gaps are (1) missing coverage of the five memory replay/retry paths and the store-conditional execution flow, both of which are non-trivial behaviors an implementer would need; (2) several missing backward-bus and IQ/FUPool/LSQ interface signals; and (3) an internal inconsistency on when `fetchRedirect` is cleared. None of these are blockers for a first CL pass, but the replay-path and store-conditional omissions should be addressed before RTL derivation. The spec is otherwise hardware-friendly with bounded structures, explicit port widths, and clear CL modeling conventions.

## 1. Coverage

**Verdict: PASS WITH MINOR ISSUES** — core dispatch/issue/execute/writeback/squash flows are covered; several gem5 behaviors and interface signals are missing.

Findings (each cites CL spec section + gem5 evidence):

- **Missing: Memory replay/retry paths (Major).** The gem5 spec §2.8 documents five distinct memory-instruction failure paths (Reschedule, Replay, Retry, Block, Defer-translation) with a full state diagram (§2.8.3) and signal mapping (§2.8.2). The CL spec only lists `iq_deferred_mem_valid` / `iq_blocked_mem_valid` as 1-bit status signals in §1.8 ("Deferred/blocked memory instruction ready") and references `iq_deferred_mem_valid` nowhere else. The reschedule→replay two-phase protocol, the D-cache NAK retry/block paths, and the translation-defer re-entry distinction (defer re-enters `executeInsts()` directly, bypassing `scheduleReadyInsts()`) are entirely absent. These behaviors are driven from IEW (`rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst` are all `IEW::` methods at `iew.hh:178-190`) and must be specified at the IEW level, not just delegated to the IQ. The CL spec §4.8 lists `bc_strictly_ordered_load` as a one-shot signal whose missed consumption causes "Load not replayed; pipeline stalls," but never describes the replay mechanism that consumes it.

- **Missing: Store conditional (LL/SC) execution flow (Major).** The gem5 spec §2.3.8 documents a 5-step flow spanning dispatch → non-spec scheduling → execute (address compute, `canWB=true` but NOT `setExecuted`) → store writeback (condition check via `handleLockedWrite()`, success vs. failure paths) → writeback. The CL spec §3.1 mentions `IsStoreConditional` in dispatch routing (qualifier `01`, LSQ insert with `is_store_cond`) but never describes the deferred `setExecuted()`, the condition-check at store writeback, or the `WritebackEvent`-on-failure path. The CL spec §3.4 execute pseudo-code treats all LSU ops uniformly and does not capture the "store conditional is NOT marked executed at execute time" behavior (`iew.cc:1242-1251`).

- **Missing: Pre-execution fault handling (Minor).** gem5 §2.3.4: if a non-memory instruction carries a fault before execution (e.g., ITLB fault), `inst->execute()` is skipped to preserve the fault (`iew.cc:1265-1273`). The CL spec §3.4 execute pseudo-code has no fault-preserving skip — it unconditionally calls `inst.compute(operands)` or `inst.execute(xc)`.

- **Missing: Predicated-instruction writeback (`forwardOldRegs`) (Minor).** gem5 §2.3.5: when `!inst->readPredicate()`, `forwardOldRegs()` restores pre-rename dest values, making the instruction a register-state no-op (`iew.cc:1267-1268`). The CL spec §3.5 writeback filter has no predicate check and would write the computed result regardless.

- **Missing: Store early completion on fault/false-predicate (Minor).** gem5 §2.3.6: non-conditional stores that fault or have a false predicate are marked `setExecuted()` and sent to commit immediately at execute time (`iew.cc:1242-1251`). The CL spec §3.4 does not distinguish faulting/non-faulting stores at execute.

- **Missing: Software prefetch fault suppression (Minor).** gem5 §2.3.3: prefetch instructions have their fault cleared (`inst->fault = NoFault`) after load execute (`iew.cc:1225-1227`). Not mentioned in CL spec.

- **Missing: `bc_strictly_ordered[MaxThreads]` signal (Minor).** The gem5 spec §3.4 lists both `bc_strictly_ordered_load[MaxThreads]` (the load to replay) AND `bc_strictly_ordered[MaxThreads]` (the strictly-ordered flag that gates `replayMemInst` at `iew.cc:1505`). The CL spec §1.6 lists only `bc_strictly_ordered_load`. Without `bc_strictly_ordered`, the CL implementation cannot gate the replay call.

- **Missing: `bc_used_iq[MaxThreads]` / `bc_used_lsq[MaxThreads]` signals (Minor).** The gem5 spec §3.4 lists these ("IQ/LSQ was used this cycle — Rename should re-read free entries"). The CL spec §1.6 omits them. Rename relies on these to know when to re-read free entry counts.

- **Missing: `iq_non_spec_thread` signal (Minor).** The gem5 spec §3.5 lists `iq_non_spec_thread` (ThreadIdWidth) alongside `iq_non_spec_seqnum`. The CL spec §1.7 lists only `iq_non_spec_seqnum` as a single (non-per-thread) signal. Since `bc_non_spec_seqnum` is per-thread (`[MaxThreads]`) in §1.6 but `iq_non_spec_seqnum` is scalar in §1.7, either the IQ signal should be per-thread or a thread field is needed.

- **Missing: `iq_wake_count` signal (Nit).** The gem5 spec §3.6 lists `iq_wake_count` (log2(IQSize+1)) — "Total number of dependents woken." The CL spec §1.8 omits it. This is a statistics/debug signal; omission is acceptable for CL but noted for completeness.

- **Missing: `iq_deferred_mem_inst` / `iq_blocked_mem_inst` instruction bundles (Minor).** The gem5 spec §3.6 lists these `DynInstWidth` bundles alongside the 1-bit valid signals. The CL spec §1.8 lists only the 1-bit `iq_deferred_mem_valid` / `iq_blocked_mem_valid` without the instruction payload needed to re-execute.

- **Missing: `lsq_execute_resp_is_load` signal (Minor).** The gem5 spec §3.8.2 lists `lsq_execute_resp_is_load` (1 bit) to distinguish load vs. store responses. The CL spec §1.10 has `lsq_execute_resp_valid`, `lsq_execute_result`, `lsq_execute_fault` but no `lsq_execute_resp_is_load`. Without it, IEW cannot tell whether a response carries load data or is a store ack.

- **Missing: `lsq_forwarding_data` / `lsq_forwarding_valid` signals (Minor).** The gem5 spec §3.8.2 lists store-to-load forwarding data/valid signals. The CL spec §1.10 omits them. This may be intentional (forwarding is LSQ-internal), but the gem5 spec exposes them on the LSQ→IEW interface.

- **Missing: `fu_alloc_no_capable` / `fu_alloc_busy` signals (Minor).** The gem5 spec §3.7 lists `fu_alloc_no_capable` (no FU provides this capability) and `fu_alloc_busy` (all capable FUs busy) as FUPool→IQ response signals. The CL spec §1.9 lists only `fu_alloc_resp_valid`, `fu_alloc_fu_idx`, `fu_op_latency`, `fu_alloc_fu_pipelined`. The IQ needs to distinguish "no capable FU" (permanent) from "all busy" (retry next cycle).

- **Missing: `mdu_violation_*` signals in interface tables (Minor).** The CL spec §5.3 data-flow diagram references `mdu_violation_valid` ("parallel side-channel to MemDepUnit for StoreSet training") but it is NOT listed in any §1.x interface table. The gem5 spec §3.8.3 lists `mdu_violation_valid`, `mdu_violation_store_inst`, `mdu_violation_load_inst`. The CL spec should add these to the IQ→MemDepUnit interface (or a cross-reference).

- **Missing: HTM metadata tagging note (Nit).** The gem5 spec §2.1 notes `htmDepth`/`htmUid` dispatch-time tagging is out of scope. The CL spec doesn't mention HTM at all. Acceptable since it's explicitly out of scope, but a one-line note would prevent an implementer from wondering whether HTM was forgotten.

- **Missing: `instToCommit()` overflow / `wbCycle`-increment mechanism (Minor).** The gem5 spec §2.4.3 documents that when all `wbWidth` slots in the current cycle are full, `wbCycle` is incremented and the instruction is deferred to a future TimeBuffer slot. The CL spec §2.3 replaces this with a bounded pending-WB queue that stalls execute when full ("Full → Execute stalls"). This is a valid HW simplification but the CL spec does not explicitly state it deviates from gem5's defer-to-future-slot behavior. An implementer comparing the two specs would be confused.

- **Missing: Three `wbNumInst` reset points (Minor).** The gem5 spec §4.6.1 documents that `wbNumInst` is reset at three points: start of `tick()` (`iew.cc:1432`), start of `executeInsts()` (`iew.cc:1140`), and end of `executeInsts()` (`iew.cc:1375`). The end-of-`executeInsts()` reset is critical — it "prepares for async" so async load writebacks can claim slot 0. The CL spec §4.2 Phase 1 mentions only "Reset wbCycle/wbNumInst" and does not mention the end-of-`executeInsts()` reset. Verified: `grep "wbNumInst = 0"` in `iew.cc` returns lines 609, 1140, 1375, 1432.

## 2. Control / Data Flow Correctness

**Verdict: PASS** — the core issue→execute→writeback ordering, squash handling, and replay-relevant phase ordering are correct. A few timing details are slightly off or ambiguous.

- **Squash priority — CORRECT.** CL spec §3.6 table: branch mispredict uses `seqNum < squashedSeqNum` (strict); memory violation uses `seqNum ≤ squashedSeqNum` (non-strict, wins ties). This matches `iew.cc:480` (`inst->seqNum < toCommit->squashedSeqNum[tid]`) and `iew.cc:508` (`inst->seqNum <= toCommit->squashedSeqNum[tid]`). Priority "memory violation > branch mispredict > older-seqNum-wins" matches gem5 §2.5 canonical ordering. ✓

- **Writeback ordering — CORRECT.** CL spec §3.5: wakeDependents (step 1) → scoreboard setReg gated by pinnedWrites==0 (step 2) → rf_write (step 3) → wb_rob_update (step 4). This matches `iew.cc:1407-1418` (wakeDependents, then per-dest `getNumPinnedWritesToComplete()==0` → `scoreboard->setReg()`). The CL spec's addition of rf_write and wb_rob_update as steps 3-4 is the HW deviation, correctly placed off the wakeup-select critical path. ✓

- **Phase ordering — CORRECT.** CL spec §4.2 Phase 4: `executeInsts()` → `writebackInsts()` → `instQueue.scheduleReadyInsts()` → `issueToExecQueue.advance()`. Matches `iew.cc:1455-1467`. The constraint table (§4.2) correctly captures why each ordering matters. ✓

- **Dispatch atomicity — CORRECT.** CL spec §3.1 "check-before-insert via `!iq_insert_full && !lsq_insert_full`" matches gem5 §2.1 and `iew.cc:942-974`. ✓

- **Skid buffer strict priority — CORRECT.** CL spec §2.2 "During Unblocking, skid buffer has strict priority over new Rename inputs." Matches `iew.cc:885-887` and gem5 §2.2. ✓

- **`fetchRedirect` clearing timing — INCONSISTENT (Minor).** CL spec §4.2 Phase 1 (`@update_ff`) lists "Reset wbCycle/wbNumInst, updatedQueues, fetchRedirect." But §2.4 and §3.4 pseudo-code say `fetchRedirect` is "cleared at start of `executeInsts()` each cycle." In gem5 (`iew.cc:1144`), `fetchRedirect[tid] = false` is at the start of `executeInsts()` (Phase 4), NOT at the start of `tick()`. The gem5 spec §4.6.3 confirms this. The CL spec's Phase 1 listing is inaccurate relative to gem5; clearing it earlier is behaviorally harmless (no squash is generated between Phase 1 and Phase 4), but the inconsistency between §4.2 and §3.4 would force an implementer to guess which is authoritative. §7.2 says "cleared at start of Execute each cycle" — consistent with §3.4, not §4.2.

- **Squash `iew_unblock` signal missing from CL squash handler (Minor).** CL spec §3.6 "Consuming squashes" pseudo-code (`onSquash`) does not assert `iew_unblock[tid]` when dispatch was Blocked/Unblocking at squash time. The gem5 code `iew.cc:730-734` explicitly does `toRename->iewUnblock[tid] = true` on squash if dispatch was Blocked/Unblocking, and gem5 §2.10 step 5 documents this. Without this, Rename would remain blocked after a squash that interrupted a Blocked/Unblocking state.

- **Non-speculative scheduling 1-cycle delay not stated (Minor).** CL spec §4.2 Phase 5 lists `instQueue.scheduleNonSpec()`. The gem5 spec §2.9 notes the scheduled instruction becomes eligible for `scheduleReadyInsts()` in the NEXT cycle (because `scheduleReadyInsts()` runs in Phase 4, before Phase 5's `scheduleNonSpec()`). The CL spec does not state this 1-cycle delay. An implementer might expect same-cycle scheduling.

- **`instToCommit` for async loads — timing partially specified.** CL spec §5.4 shows the async load writeback flow ("LdWritebackEvent fires → instToCommit → checkMisprediction → writebackInsts next Phase 4"). This is correct. However, the CL spec does not mention that `instToCommit()` for async events relies on the end-of-`executeInsts()` `wbNumInst` reset (see Coverage finding) to claim slot 0, nor does it specify how async and synchronous `instToCommit` calls are serialized within a cycle.

- **`exeStatus != Squashing` gate (Phase 4) — correctly noted as no-op.** CL spec §6.2 states `exeStatus` is "only ever Running or Idle — never Squashing," consistent with gem5 §5.2 and `iew.hh:117`. The CL spec does not replicate gem5's no-op `if (exeStatus != Squashing)` gate (`iew.cc:1455`), which is correct for a clean CL implementation. ✓

## 3. Consistency (internal + with O3_Execution_Spec)

**Verdict: PASS WITH MINOR ISSUES** — internally consistent on most points; consistent with `O3_Execution_Spec.md`. A few interface-signal mismatches with the gem5 spec and sibling blocks.

- **Phased execution category mapping — CONSISTENT with parent spec.** CL spec §3.4 fallback categories (`CSR`, `SYSTEM_PRIV`, `SYSTEM_FENCE`, `SYSTEM_FENCE_I`, `LSU_ATOMIC`, `LSU_LR_SC`, `ZCMP_STACK`, `ZCMP_MV`, `PSEUDO_OP`, `SYSTEM_VSETVL`, `VEC_*`) exactly match `O3_Execution_Spec.md` §4.2. Phase A/B/B2/C mapping (CL §4.3) matches `O3_Execution_Spec.md` §3.3.3. ✓

- **`PhasedCompatibleCategories` cross-reference — CONSISTENT.** CL spec §7 defers to `O3_Execution_Spec.md §4.1`, which lists the full compatible set. ✓

- **`WritebackArbitrationPolicy` default — CONSISTENT.** CL spec §7 default `oldest_first`; gem5 spec §6 default `oldest_first`. Both note `fifo` matches gem5 but is not recommended. ✓

- **`PendingWBQueueDepth` sizing — CONSISTENT.** CL spec §7: `wbWidth × 2` recommended, ≥ `MaxWidth + MaxAsyncWritebacksPerCycle`. Gem5 spec §6: same. ✓

- **`ic_mispredict_inst` width — CONSISTENT.** CL §1.2 and gem5 §3.3 both use `BranchInfoWidth`. ✓

- **`wb_rob_update_misc_reg_*` — CONSISTENT.** CL §1.11 and gem5 §3.11 both include `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` and `wb_rob_update_misc_reg_idx[MaxWidth][MaxMiscRegs]`. ✓

- **`bc_strictly_ordered` missing — INCONSISTENT with gem5 interface (Minor).** See Coverage finding. The CL spec §1.6 omits `bc_strictly_ordered[MaxThreads]` which the gem5 spec §3.4 includes and `iew.cc:1505` consumes.

- **`bc_used_iq` / `bc_used_lsq` missing — INCONSISTENT with gem5 interface (Minor).** See Coverage finding.

- **`iq_non_spec_seqnum` scalar vs. per-thread — INTERNAL INCONSISTENCY (Minor).** §1.6 defines `bc_non_spec_seqnum[MaxThreads]` (per-thread array), but §1.7 defines `iq_non_spec_seqnum` as a single scalar (no `[MaxThreads]`). Either the IQ signal should be per-thread, or a separate `iq_non_spec_thread` field is needed (the gem5 spec §3.5 includes `iq_non_spec_thread`).

- **`MaxSrcRegs` parameter — CONSISTENT (improvement over gem5 spec).** CL spec §7 lists `MaxSrcRegs` as compile-time; the gem5 spec §6 parameter table omits it (though it's used in `rf_read_req_valid[MaxWidth × MaxSrcRegs]`). The CL spec is more complete here. ✓

- **`fetched_invalid_executed_count` naming — POSSIBLE INCONSISTENCY (Nit).** CL spec §2.1 lists `fetched_invalid_executed_count[tid]` as "Squashed-on-arrival instruction count." This variable name does not appear in `iew.hh` or `iew.cc`. The gem5 code increments `iewStats.dispSquashedInsts` (`iew.cc:920-938`) but has no per-thread counter by this name. The CL spec appears to introduce a new CL-internal state variable, which is acceptable, but the name implies it tracks "executed" instructions when it actually tracks squashed-on-arrival (never-dispatched) instructions — slightly misleading.

## 4. Hardware Implementation Friendliness

**Verdict: PASS WITH MINOR ISSUES** — bounded structures, explicit widths, and clear CL conventions. A few ambiguities would force designer guesses.

- **Bounded structures — GOOD.** Skid buffer (`skidBufferMax`, §2.2), pending WB queue (`PendingWBQueueDepth`, §2.3), and all FIFOs have explicit depth bounds. No unbounded structures. ✓

- **Port widths — GOOD.** §1 interface tables specify widths (MaxWidth, MaxThreads, log2(...) forms) consistently. ✓

- **CL modeling conventions — GOOD.** §7.2 explicitly maps each state element to `@update_ff` vs. `@update_once`, states that `@update_ff` runs before `@update_once` with no interface calls inside `@update_ff`, and specifies `CalleeIfcCL` for `rename_to_iew`. This is directly implementable in PyMTL3. ✓

- **`fetchRedirect` clearing ambiguity (Minor).** As noted in §2, the spec is unclear whether `fetchRedirect` is cleared in Phase 1 (`@update_ff`) or at the start of `executeInsts()` (Phase 4). An RTL designer would need to pick one. Recommendation: pick one location and make §4.2, §2.4, §3.4, and §7.2 all agree.

- **Missing reset behavior (Minor).** The spec does not state initial/reset values for `dispatchStatus[tid]` (implied `Running` or `Idle` from §6.1 but not explicit), skid buffer (implied empty), pending WB queue (implied empty), or `fetchRedirect` (implied false). An RTL implementer needs explicit reset values.

- **SMT dispatch arbitration not shown in pseudo-code (Minor).** §7 lists `SMTDispatchBandwidthModel` (`shared` recommended) and `SMTDispatchArbiterPolicy` (`oldest_first`), but §3.1/§3.2 dispatch pseudo-code is purely per-thread with no inter-thread arbiter visible. A designer implementing the `shared` model would need to design the arbiter from the parameter description alone.

- **`instToCommit` slot allocator underspecified (Minor).** §2.4 lists `wbCycle`/`wbNumInst` as "Slot allocator for `instToCommit()`" but the allocation algorithm (how slots are claimed, what happens on overflow) is only described in §2.3 as "Full → Execute stalls." The gem5 spec §2.4.3 describes the `wbCycle`-increment overflow mechanism in detail. The CL spec should either (a) explicitly state it uses a stall-on-full queue (deviating from gem5's defer-to-future-slot) and drop `wbCycle`/`wbNumInst`, or (b) fully specify the slot allocator. As written, `wbCycle`/`wbNumInst` are listed as state but their update rules are unclear.

- **Writeback filter predicate check missing (Minor).** §3.5 writeback filter has three conditions (isSquashed, !isExecuted, fault != NoFault) but no `!readPredicate()` check. A designer would omit the `forwardOldRegs()` path, producing wrong results for predicated-false instructions.

- **`lsq_execute_resp_is_load` missing (Minor).** Without this signal, the Execute stage cannot distinguish a load data response from a store acknowledgement on `lsq_execute_resp_valid`. A designer would have to infer it from the instruction type, which adds state.

## 5. Conciseness & Clarity

**Verdict: PASS** — the CL spec is appropriately concise (791 lines vs. ~3000 in gem5 spec) and generally clear. A few omissions cross the line from "concise" into "missing."

- **Appropriate conciseness — GOOD.** The CL spec strips gem5 C++ trivia (probe points, `wroteToTimeBuffer` redundancy, dead-code enum sentinels, `toFetch` wire) that the gem5 spec §7 documents as deviations. This is correct for a CL spec. ✓

- **Pseudo-code clarity — GOOD.** §3.1 (dispatch routing), §3.2 (skid push/pop), §3.4 (execute orchestration), §3.5 (writeback), and §3.6 (squash) use clear, implementable pseudo-code. ✓

- **Cross-references — GOOD.** Sibling specs (IQ, LSQ, FUPool, MemDepUnit, PhysRegFile, Scoreboard) are cross-referenced at the right granularity. The spec does not re-specify child-block internals (§2.5 note). ✓

- **Coverage omissions exceed conciseness (Minor).** The memory replay/retry paths (gem5 §2.8) and store-conditional flow (gem5 §2.3.8) are not "gem5 trivia" — they are functional behaviors needed for correctness. Their omission makes the spec too concise for direct CL implementation. An implementer would have to consult the gem5 spec or C++ source to fill the gap.

- **§4.3 / §4.6 / §5.2 timing diagrams — CLEAR and useful.** The end-to-end timing diagrams (Issue→Execute→Writeback, async load path, squash latency) are well-constructed and directly usable for CL timing validation. ✓

- **`INSERT_FLAG_LATENCY` parameter (Nit).** §7 lists `INSERT_FLAG_LATENCY` (0 = Rename-driven, 1 = pipelined fallback) with a reference to the ROB spec. This is a ROB-side parameter; its presence in the IEW spec is for cross-reference but adds slight noise. Acceptable.

- **Redundancy between §4.2 and §4.7 (Nit).** §4.2 phase ordering and §4.7 signal-classification table overlap slightly (both classify combinational vs. registered). Minor redundancy, acceptable for readability.

## Issues Table

| # | Severity | Category | Location | Description | Suggested Fix |
|---|----------|----------|----------|-------------|---------------|
| 1 | Major | Coverage | CL §1.8, §3 (absent) | Five memory replay/retry paths (Reschedule, Replay, Retry, Block, Defer-translation) and their state machine are entirely missing. Only 1-bit `iq_deferred_mem_valid`/`iq_blocked_mem_valid` are listed. IEW owns `rescheduleMemInst`/`replayMemInst`/`retryMemInst`/`blockMemInst`/`deferMemInst` (`iew.hh:178-190`). | Add a §3.x subsection summarizing the five paths, their triggers, the reschedule→replay two-phase protocol, and the defer-re-enters-`executeInsts`-directly distinction. Cross-reference IQ spec §2.5 for IQ-internal state. |
| 2 | Major | Coverage | CL §3.1, §3.4 (absent) | Store conditional (LL/SC) execution flow missing. Dispatch mentions `IsStoreConditional` but the deferred-`setExecuted`, condition-check at store writeback, and `WritebackEvent`-on-failure path are not described (`iew.cc:1242-1251`, gem5 §2.3.8). | Add a §3.x subsection documenting the 5-step SC flow: dispatch (non-spec) → commit-triggered schedule → execute (EA compute, `canWB=true`, NOT executed) → store writeback condition check → writeback. |
| 3 | Minor | Coverage | CL §1.6 | `bc_strictly_ordered[MaxThreads]` signal missing. gem5 §3.4 lists it; `iew.cc:1505` consumes it to gate `replayMemInst`. | Add `bc_strictly_ordered[MaxThreads]` (1 bit, Registered, "Strictly ordered flag — gates replayMemInst") to §1.6. |
| 4 | Minor | Coverage | CL §1.6 | `bc_used_iq[MaxThreads]` / `bc_used_lsq[MaxThreads]` missing. gem5 §3.4 lists them; Rename uses them to re-read free entries. | Add both signals to §1.6, or document that the CL design derives re-read triggers from `bc_free_iq/lq/sq_entries` changes instead. |
| 5 | Minor | Consistency | CL §1.7 vs §1.6 | `iq_non_spec_seqnum` is scalar in §1.7 but `bc_non_spec_seqnum` is per-thread (`[MaxThreads]`) in §1.6. Either make the IQ signal per-thread or add `iq_non_spec_thread` (gem5 §3.5 includes it). | Make `iq_non_spec_seqnum` per-thread (`[MaxThreads]`) to match `bc_non_spec_seqnum`, or add `iq_non_spec_thread` field. |
| 6 | Minor | Coverage | CL §1.9 | `fu_alloc_no_capable` / `fu_alloc_busy` missing. gem5 §3.7 lists both; IQ needs them to distinguish permanent vs. retryable allocation failure. | Add `fu_alloc_no_capable` (1 bit) and `fu_alloc_busy` (1 bit) to §1.9 FUPool→IQ response. |
| 7 | Minor | Coverage | CL §1.10 | `lsq_execute_resp_is_load` missing. gem5 §3.8.2 lists it; needed to distinguish load-data vs. store-ack responses. | Add `lsq_execute_resp_is_load` (1 bit) to §1.10 LSQ→IEW response. |
| 8 | Minor | Coverage | CL §1.8 | `iq_deferred_mem_inst` / `iq_blocked_mem_inst` instruction bundles missing. Only 1-bit valid signals listed; the instruction payload needed to re-execute is absent. | Add `iq_deferred_mem_inst` / `iq_blocked_mem_inst` (DynInstWidth each) to §1.8. |
| 9 | Minor | Coverage | CL §1 (no table) | `mdu_violation_valid` / `mdu_violation_store_inst` / `mdu_violation_load_inst` referenced in §5.3 data flow but not in any §1.x interface table. gem5 §3.8.3 lists them. | Add an IQ→MemDepUnit interface entry (or cross-reference) in §1 for the violation-training side-channel. |
| 10 | Minor | Correctness | CL §3.6 (`onSquash`) | Squash handler does not assert `iew_unblock[tid]` when dispatch was Blocked/Unblocking. `iew.cc:730-734` and gem5 §2.10 step 5 require this to release Rename. | Add to `onSquash`: "if dispatchStatus was Blocked/Unblocking, assert `iew_unblock[tid]`." |
| 11 | Minor | Correctness | CL §3.5 (writeback filter) | No predicate check (`!readPredicate()` → `forwardOldRegs()`). gem5 §2.3.5 (`iew.cc:1267-1268`). A predicated-false instruction would wrongly write its result. | Add a 4th filter row: "`!inst.readPredicate()` → skip writeback of computed result; restore prev dest regs." |
| 12 | Minor | Correctness | CL §3.4 (execute) | No pre-execution fault preservation (skip `execute()` if fault already set). gem5 §2.3.4 (`iew.cc:1265-1273`). | Add: "if `inst.fault != NoFault` before execute, skip `compute()`/`execute()`, preserve fault, proceed to `instToCommit()`." |
| 13 | Minor | Consistency | CL §4.2 vs §2.4 vs §3.4 vs §7.2 | `fetchRedirect` clearing location is inconsistent: §4.2 Phase 1 lists it; §2.4/§3.4/§7.2 say "start of `executeInsts()`" (Phase 4). gem5 clears at `iew.cc:1144` (start of `executeInsts()`). | Remove `fetchRedirect` from §4.2 Phase 1; keep only the start-of-`executeInsts()` clear. Make all four references agree. |
| 14 | Minor | Coverage | CL §4.2 / §2.3 | End-of-`executeInsts()` `wbNumInst` reset missing. gem5 §4.6.1 documents 3 reset points (`iew.cc:1432, 1140, 1375`); the 3rd is critical for async load writebacks to claim slot 0. | Add a note in §2.3 or §4.2: "`wbNumInst` is reset at start of tick, start of `executeInsts()`, and end of `executeInsts()` (the last prepares for async load writebacks)." |
| 15 | Minor | Coverage | CL §3.4 (execute) | Store early-completion on fault/false-predicate missing. gem5 §2.3.6 (`iew.cc:1242-1251`): faulting/false-predicate non-conditional stores are marked executed and sent to commit at execute time. | Add a note in §3.4: "faulting or false-predicate non-conditional stores: mark executed, `instToCommit()` immediately (skip store writeback path)." |
| 16 | Minor | HW Friendliness | CL §2.3 / §2.4 | `instToCommit` slot allocator (`wbCycle`/`wbNumInst`) listed as state but update rules unclear. §2.3 says "Full → Execute stalls" (stall-on-full), but `wbCycle`/`wbNumInst` imply gem5's defer-to-future-slot mechanism. | Either (a) drop `wbCycle`/`wbNumInst` and specify a stall-on-full pending-WB queue, or (b) fully specify the slot allocator. State explicitly which approach is used. |
| 17 | Minor | HW Friendliness | CL §6 / §2 (absent) | No explicit reset/initial values for `dispatchStatus`, skid buffer, pending WB queue, `fetchRedirect`. | Add a reset-values note: "On reset: `dispatchStatus[tid]=Idle`, skidBuffer empty, pendingWBQueue empty, `fetchRedirect=false`." |
| 18 | Minor | Coverage | CL §3.4 (execute) | Software prefetch fault suppression missing. gem5 §2.3.3 (`iew.cc:1225-1227`): prefetch loads clear fault to NoFault. | Add: "if `inst.isDataPrefetch()` or `inst.isInstPrefetch()`, clear `inst.fault = NoFault` after load execute." |
| 19 | Minor | Correctness | CL §4.2 Phase 5 | Non-speculative scheduling 1-cycle delay not stated. gem5 §2.9: `scheduleNonSpec()` (Phase 5) makes instruction eligible for `scheduleReadyInsts()` in the NEXT cycle (Phase 4 runs before Phase 5). | Add to §4.2 or §3: "Instructions scheduled via `scheduleNonSpec()` become eligible for issue in the cycle after `bc_non_spec_seqnum` arrives." |
| 20 | Nit | Coverage | CL §1.8 | `iq_wake_count` (statistics) missing. gem5 §3.6 lists it. | Optional: add for debug/statistics parity, or note omitted as non-functional. |
| 21 | Nit | Clarity | CL §2.1 | `fetched_invalid_executed_count` name is misleading (tracks squashed-on-arrival, never-executed instructions, not "executed"). No corresponding gem5 variable name. | Rename to `squashed_on_arrival_count[tid]` or similar; clarify it is CL-internal. |
| 22 | Nit | Coverage | CL §1 (absent) | HTM metadata tagging not mentioned. gem5 §2.1 notes it as out-of-scope. | Optional: add a one-line "HTM transactional state (`htmDepth`/`htmUid`) is out of scope" note for completeness. |

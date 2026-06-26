# IEW Block — Review Response

> **Review:** `src/cpu/pyo3/docs/reviews/o3e/IEW_Block_Review.md`
> **CL spec under review:** `src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md`
> **C++ source verified:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc`, `src/cpu/o3/lsq.cc`, `src/cpu/o3/lsq_unit.cc`, `src/cpu/o3/lsq_unit.hh`, `src/cpu/o3/comm.hh`
> **gem5 spec cross-checked:** `src/cpu/pyo3/docs/block_spec_gem5/IEW_Block_Spec.md`, `src/cpu/pyo3/docs/block_spec_gem5/LSQ_Block_Spec.md`

## Verdict

**ACCEPT WITH FIXES.** The CL spec is a well-structured, appropriately concise distillation of gem5 IEW behavior. The core control flows verified correct against `iew.cc` include: squash priority (memory violation `≤` beats branch mispredict `<`, `iew.cc:480,508`), writeback ordering (`wakeDependents → scoreboard->setReg` gated by `pinnedWrites==0`, `iew.cc:1407-1416`), phase ordering (`executeInsts → writebackInsts → scheduleReadyInsts → issueToExecQueue.advance`, `iew.cc:1455-1467`), dispatch atomicity (`iew.cc:942-974`), and skid-buffer strict priority (`iew.cc:885-887`).

However, two Major gaps (memory replay/retry paths, store-conditional flow) and one correctness issue (missing `iew_unblock` on squash) should be addressed before RTL derivation. Three cross-block conflicts (violation sticky vs one-shot, execute_resp timing, PhysRegFile bypass) require main-agent arbitration — they are NOT resolved unilaterally here.

---

## Issue-by-Issue Analysis

### Issue 1 (Major): Missing memory replay/retry paths

- **Validity: VALID.** `iew.hh:178-190` confirms IEW owns `rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`, and `cacheUnblocked`. `iew.cc:563-589` confirms these are thin pass-throughs to `instQueue.*`. `iew.cc:1207,1221,1237` confirm `deferMemInst` is called from within `executeInsts()` (not from a separate path). `iew.cc:1506` confirms `replayMemInst` is called from the commit-driven update path, gated by `fromCommit->commitInfo[tid].strictlyOrdered` (`iew.cc:1505`).
- **HW-friendliness:** The gem5 spec (gem5/IEW_Block_Spec.md §2.8) documents all five paths with a state diagram (§2.8.3) and signal mapping (§2.8.2). These are functional behaviors needed for correctness, not gem5 trivia. Omitting them forces an implementer to consult the gem5 spec or C++ source.
- **CL relevance assessment:** All five paths are essential for a CL model that runs workloads with TLB misses, D-cache NAKs, or strictly-ordered loads. The Defer path (translation delay) is especially common (every TLB miss triggers it). Reschedule/Replay is needed for partial store-to-load forwarding and strictly-ordered loads. Retry/Block are needed for D-cache backpressure. None can be declared out-of-scope for a functional CL model.
- **Recommendation:** Add a §3.x subsection (e.g., §3.8 "Memory Replay/Retry Paths") summarizing the five paths, their triggers, and the reschedule→replay two-phase protocol. Cross-reference `IQ_Block_Spec.md §4.7` (which already specifies the IQ-internal replay lists) and `LSQ_Block_Spec.md §3.3` (partial-forwarding stall). The IEW spec's role is to document the IEW-level orchestration: which paths re-enter `executeInsts()` directly (Defer) vs. via `scheduleReadyInsts()` (Retry/Block/Replay).
- **Proposed spec change:** Add to §1.8 the `iq_deferred_mem_inst` / `iq_blocked_mem_inst` instruction bundles (DynInstWidth each) alongside the existing 1-bit valid signals — gem5 spec (gem5/IEW_Block_Spec.md:2112-2115) lists them; the instruction payload is needed to re-execute. Add a one-paragraph §3.8 summarizing the five paths with a cross-reference to IQ §4.7.

### Issue 2 (Major): Missing store-conditional (LL/SC) execution flow

- **Validity: VALID.** `iew.cc:1242-1251` confirms the critical behavior:
  ```cpp
  if (fault != NoFault || !inst->readPredicate() ||
          !inst->isStoreConditional()) {
      inst->setExecuted();
      instToCommit(inst);
      activityThisCycle();
  }
  ```
  A successful store conditional is **NOT** marked `setExecuted()` at execute time — only faulting, false-predicate, or non-SC stores are. `lsq_unit.cc:727-733` confirms SC/AMO set `canWB = true` at execute. `lsq_unit.cc:886-912` confirms the condition check via `handleLockedWrite()` happens at store writeback time, with a 1-cycle `WritebackEvent` on failure (`curTick() + 1`, `lsq_unit.cc:905`).
- **HW-friendliness:** The gem5 spec (gem5/IEW_Block_Spec.md §2.3.8) documents the 5-step flow in detail. The CL spec §3.1 mentions `IsStoreConditional` in dispatch routing (qualifier `01`, LSQ insert with `is_store_cond`) but never describes the deferred `setExecuted()`, the condition-check at store writeback, or the `WritebackEvent`-on-failure path. The CL spec §3.4 execute pseudo-code treats all LSU ops uniformly.
- **CL relevance:** Essential for correctness. Any workload using LR/SC (e.g., Linux kernel atomics, RISC-V `lr.w`/`sc.w`) will produce wrong results without this flow.
- **Recommendation:** Add a §3.x subsection (e.g., §3.9 "Store Conditional (LL/SC) Flow") documenting the 5-step flow: dispatch (non-spec) → commit-triggered schedule → execute (EA compute, `canWB=true`, NOT executed) → store writeback condition check via `handleLockedWrite` → writeback (success: normal D-Cache path; failure: 1-cycle `WritebackEvent`). Cross-reference `LSQ_Block_Spec.md §3.9` (SC/AMO details).
- **Proposed spec change:** Add §3.9 with the 5-step flow and a note in §3.4 execute pseudo-code: "Exception: store conditionals are NOT marked `setExecuted()` at execute time (see §3.9)."

### Issue 3 (Minor): Pre-execution fault handling

- **Validity: VALID.** `iew.cc:1265-1273`:
  ```cpp
  if (inst->getFault() == NoFault) {
      inst->execute();
      if (!inst->readPredicate())
          inst->forwardOldRegs();
  }
  inst->setExecuted();
  instToCommit(inst);
  ```
  If a non-memory instruction carries a pre-existing fault (e.g., ITLB fault from decode), `execute()` is skipped to preserve the fault.
- **HW-friendliness:** Sensible HW adaptation — the CL spec's phased execution model should also skip `compute()` if a fault is already present.
- **CL relevance:** Needed for correctness. Without this, a pre-execution fault would be overwritten by `compute()` and lost.
- **Proposed spec change:** Add to §3.4 execute pseudo-code, before the Phase B/B2/fallback dispatch: "if `inst.fault != NoFault` before execute: skip `compute()`/`execute()`, preserve fault, proceed to `instToCommit()`."

### Issue 4 (Minor): Predicated-instruction writeback (`forwardOldRegs`)

- **Validity: VALID.** `iew.cc:1267-1268`: `if (!inst->readPredicate()) inst->forwardOldRegs();`. Also `lsq_unit.cc:700-705` confirms stores call `forwardOldRegs()` when `!readPredicate()`.
- **HW-friendliness:** `forwardOldRegs()` restores pre-rename destination values, making the instruction a register-state no-op. This is a gem5-specific mechanism for predicated-false instructions.
- **CL relevance:** Needed for correctness on ISAs with predication (e.g., ARM conditional execution). For RISC-V (no predication), this is dead code but should still be specified for ISA-portability.
- **Proposed spec change:** Add a 4th row to the §3.5 writeback filter table: "`!inst.readPredicate()` → skip writeback of computed result; the execute stage already called `forwardOldRegs()` to restore pre-rename dest values." Also add the predicate check to §3.4 execute (already covered by Issue 3's proposed change).

### Issue 5 (Minor): Store early completion on fault/false-predicate

- **Validity: VALID.** `iew.cc:1242-1251` (cited in Issue 2): non-conditional stores that fault or have a false predicate are marked `setExecuted()` and sent to commit immediately at execute time, bypassing the store writeback path.
- **HW-friendliness:** Sensible — a faulting or predicated-false store produces no useful D-cache write, so it completes immediately.
- **CL relevance:** Needed for correctness. Without this, a faulting store would wait for commit-triggered writeback that never produces useful data.
- **Proposed spec change:** Add a note in §3.4: "faulting or false-predicate non-conditional stores: mark `setExecuted()`, `instToCommit()` immediately (skip store writeback path). See `iew.cc:1242-1251`."

### Issue 6 (Minor): Software prefetch fault suppression

- **Validity: VALID.** `iew.cc:1225-1227`:
  ```cpp
  if (inst->isDataPrefetch() || inst->isInstPrefetch()) {
      inst->fault = NoFault;
  }
  ```
- **HW-friendliness:** Prefetches are hints; faults on them should not trap. This is a standard HW behavior.
- **CL relevance:** Needed for correctness on workloads using software prefetches (e.g., SPEC with `__builtin_prefetch`).
- **Proposed spec change:** Add to §3.4 execute pseudo-code, after load execute: "if `inst.isDataPrefetch()` or `inst.isInstPrefetch()`: clear `inst.fault = NoFault` (prefetches never trap)."

### Issue 7 (Minor): Missing `bc_strictly_ordered[MaxThreads]` signal

- **Validity: VALID.** `comm.hh:227` declares `bool strictlyOrdered = false;` in `CommitComm`. `iew.cc:1505` consumes it: `if (fromCommit->commitInfo[tid].strictlyOrdered) { instQueue.replayMemInst(...); }`. The CL spec §1.6 lists `bc_strictly_ordered_load[MaxThreads]` (the load to replay) but omits `bc_strictly_ordered[MaxThreads]` (the flag that gates `replayMemInst`).
- **HW-friendliness:** Without `bc_strictly_ordered`, the CL implementation cannot gate the replay call. This is a functional signal, not a statistic.
- **Proposed spec change:** Add to §1.6: `bc_strictly_ordered[MaxThreads] | MaxThreads | Registered (1-cycle pulse) | Commit | Strictly-ordered flag — gates replayMemInst at iew.cc:1505`.

### Issue 8 (Minor): Missing `bc_used_iq` / `bc_used_lsq` signals

- **Validity: VALID.** `comm.hh:159-160` declares `bool usedIQ = false; bool usedLSQ = false;` in `IewComm`. `iew.cc:1521` writes `toRename->iewInfo[tid].usedIQ = true;` and `iew.cc:1524` writes `toRename->iewInfo[tid].usedLSQ = true;` during the free-entry broadcast.
- **HW-friendliness:** Rename uses these to know when to re-read free entry counts (avoids stale reads). The CL spec §1.6 omits them.
- **Proposed spec change:** Add to §1.6: `bc_used_iq[MaxThreads]` and `bc_used_lsq[MaxThreads]` (1 bit each, Combinational, IEW, "IQ/LSQ was used this cycle — Rename should re-read free entries"). Alternatively, document that the CL design derives re-read triggers from `bc_free_iq/lq/sq_entries` changes instead.

### Issue 9 (Minor): `iq_non_spec_seqnum` scalar vs per-thread

- **Validity: VALID (internal inconsistency).** `comm.hh:197` declares `InstSeqNum nonSpecSeqNum = 0;` as a scalar field in `CommitComm`, but it is accessed per-thread via `fromCommit->commitInfo[tid].nonSpecSeqNum` (`iew.cc:1502`). The thread ID is implicit from the backward-bus array index. The CL spec §1.6 defines `bc_non_spec_seqnum[MaxThreads]` (per-thread array, consistent with gem5), but §1.7 defines `iq_non_spec_seqnum` as a scalar without a thread field.
- **HW-friendliness:** In the CL model, the IQ needs to know which thread the non-spec release targets. Either make `iq_non_spec_seqnum` per-thread (`[MaxThreads]`) to match `bc_non_spec_seqnum`, or add an explicit `iq_non_spec_thread` field (gem5 spec §3.5 includes `iq_non_spec_thread`).
- **Proposed spec change:** Make `iq_non_spec_seqnum` per-thread (`[MaxThreads]`) to match `bc_non_spec_seqnum` in §1.6, OR add `iq_non_spec_thread` (ThreadIdWidth) to §1.7.

### Issue 10 (Nit): Missing `iq_wake_count` signal

- **Validity: VALID.** This is a statistics/debug signal ("Total number of dependents woken"). It does not appear in `comm.hh` or `iew.cc` as a hardware signal — it's a gem5 spec invention for debug observability.
- **HW-friendliness:** Non-functional; omission is acceptable for CL.
- **Proposed spec change:** Optional. Add a note in §1.8: "`iq_wake_count` (log2(IQSize+1), statistics-only) is omitted as non-functional." Or add it for debug parity.

### Issue 11 (Minor): Missing `iq_deferred_mem_inst` / `iq_blocked_mem_inst` bundles

- **Validity: VALID.** gem5 spec (gem5/IEW_Block_Spec.md:2112-2115) lists these `DynInstWidth` bundles alongside the 1-bit valid signals. The CL spec §1.8 lists only the 1-bit `iq_deferred_mem_valid` / `iq_blocked_mem_valid` without the instruction payload needed to re-execute.
- **HW-friendliness:** Without the instruction payload, IEW cannot re-execute the deferred/blocked instruction. The payload is essential.
- **Proposed spec change:** Add to §1.8: `iq_deferred_mem_inst` and `iq_blocked_mem_inst` (DynInstWidth each), valid when the corresponding `_valid` bit is asserted. (Also addressed by Issue 1's proposed §3.8.)

### Issue 12 (Minor): Missing `lsq_execute_resp_is_load` signal

- **Validity: VALID.** The CL spec §1.10 has `lsq_execute_resp_valid`, `lsq_execute_result`, `lsq_execute_fault` but no `lsq_execute_resp_is_load`. Without it, IEW cannot distinguish a load-data response from a store-acknowledgement response.
- **HW-friendliness:** The LSQ CL spec §1.4 `execute_resp` method includes `is_load` as an argument. The IEW interface table should reflect this.
- **Proposed spec change:** Add to §1.10: `lsq_execute_resp_is_load` (1 bit, "1 = load data response; 0 = store ack / AMO ack").

### Issue 13 (Minor): Missing `lsq_forwarding_data` / `lsq_forwarding_valid`

- **Validity: VALID.** gem5 spec (gem5/IEW_Block_Spec.md:2201-2202) lists these. The CL spec §1.10 omits them.
- **HW-friendliness:** This may be intentional — forwarding is LSQ-internal (the LSQ CL spec §3.3 handles forwarding within `execute_load`, returning the forwarded data via `execute_resp`). If forwarding is fully encapsulated in the LSQ, these signals are redundant on the LSQ→IEW interface.
- **Proposed spec change:** Add a note in §1.10: "Store-to-load forwarding is LSQ-internal (see LSQ_Block_Spec §3.3); forwarded data is returned via `lsq_execute_resp_*` with `lsq_execute_resp_is_load=1`. No separate `lsq_forwarding_*` signals on this interface." This documents the intentional omission.

### Issue 14 (Minor): Missing `fu_alloc_no_capable` / `fu_alloc_busy`

- **Validity: VALID.** The IQ CL spec §2.5 confirms `getUnit` returns `{fu_idx, busy, no_capable, op_latency, pipelined}`. The CL spec §1.9 lists only `fu_alloc_resp_valid`, `fu_alloc_fu_idx`, `fu_op_latency`, `fu_alloc_fu_pipelined` — missing `no_capable` (no FU provides this capability, permanent) and `busy` (all capable FUs busy, retry next cycle).
- **HW-friendliness:** The IQ needs to distinguish permanent failure (`no_capable` → spec issue, fatal if commits) from retryable failure (`busy` → try next cycle). This distinction is functionally important.
- **Proposed spec change:** Add to §1.9: `fu_alloc_no_capable` (1 bit, "no FU provides this capability — spec issue") and `fu_alloc_busy` (1 bit, "all capable FUs busy — retry next cycle").

### Issue 15 (Minor): Missing `mdu_violation_*` signals in interface tables

- **Validity: VALID.** The CL spec §5.3 data-flow diagram references `mdu_violation_valid` ("parallel side-channel to MemDepUnit for StoreSet training") but it is NOT listed in any §1.x interface table. gem5 spec (gem5/IEW_Block_Spec.md:2243-2245) lists `mdu_violation_valid`, `mdu_violation_store_inst`, `mdu_violation_load_inst`.
- **HW-friendliness:** The violation-training side-channel is functionally important for StoreSet predictor accuracy (reduces future violations). It should be specified.
- **Proposed spec change:** Add an IQ→MemDepUnit interface entry in §1 (or a cross-reference to `MemDepUnit_Block_Spec.md`): `mdu_violation_valid` (1 bit, one-shot), `mdu_violation_store_inst` (DynInstWidth), `mdu_violation_load_inst` (DynInstWidth). Note: these are asserted same-cycle as `lsq_store_violation` (gem5/IEW_Block_Spec.md:2243).

### Issue 16 (Nit): Missing HTM metadata tagging note

- **Validity: VALID (minor).** gem5 spec §2.1 notes `htmDepth`/`htmUid` dispatch-time tagging is out of scope. The CL spec doesn't mention HTM at all.
- **HW-friendliness:** Acceptable since HTM is explicitly out of scope. A one-line note prevents an implementer from wondering whether HTM was forgotten.
- **Proposed spec change:** Add a one-line note in §1.1 or §7: "HTM transactional state (`htmDepth`/`htmUid`) is out of scope (see gem5 spec §2.1)."

### Issue 17 (Minor): `instToCommit` overflow / `wbCycle`-increment mechanism

- **Validity: VALID.** `iew.cc:605-611` implements the defer-to-future-slot mechanism:
  ```cpp
  while ((*iewQueue)[wbCycle].insts[wbNumInst]) {
      ++wbNumInst;
      if (wbNumInst == wbWidth) {
          ++wbCycle;
          wbNumInst = 0;
      }
  }
  ```
  The CL spec §2.3 replaces this with a bounded pending-WB queue that stalls execute when full ("Full → Execute stalls"). This is a valid HW simplification (stall-on-full is simpler than defer-to-future-slot) but is an undocumented deviation.
- **HW-friendliness:** Stall-on-full is more HW-friendly than gem5's TimeBuffer-indexed defer (which requires a multi-slot future buffer with random access). The CL spec's approach is correct for HW.
- **Proposed spec change:** Add a note in §2.3: "This stall-on-full queue replaces gem5's `wbCycle`-increment defer-to-future-slot mechanism (`iew.cc:605-611`). Deviation: gem5 defers overflow instructions to a future TimeBuffer slot; the CL model stalls execute until a slot frees. This is a HW-friendly simplification." Also, either (a) drop `wbCycle`/`wbNumInst` from §2.4 state (since the stall-on-full queue doesn't use them) or (b) explicitly state they index into the pending-WB queue.

### Issue 18 (Minor): Missing three `wbNumInst` reset points

- **Validity: VALID.** `iew.cc` resets `wbNumInst = 0` at three points: start of `tick()` (`iew.cc:1432`), start of `executeInsts()` (`iew.cc:1140`), and end of `executeInsts()` (`iew.cc:1375`). The third reset is critical — the comment at `iew.cc:1372-1374` explains: "Need to reset this in case a writeback event needs to write into the iew queue. That way the writeback event will write into the correct spot in the queue." This prepares for async load writebacks to claim slot 0.
- **HW-friendliness:** If the CL spec adopts the stall-on-full queue (Issue 17), the `wbCycle`/`wbNumInst` reset points become moot. If it keeps the slot allocator, all three resets must be specified.
- **Proposed spec change:** If keeping the slot allocator: add a note in §2.3 or §4.2: "`wbNumInst` is reset at (1) start of `tick()`, (2) start of `executeInsts()`, and (3) end of `executeInsts()` — the last prepares for async load writebacks to claim slot 0 (`iew.cc:1372-1375`)." If adopting stall-on-full (Issue 17): drop this issue entirely.

### Issue 19 (Minor): `fetchRedirect` clear inconsistency

- **Validity: VALID.** gem5 C++ clears `fetchRedirect[tid] = false` at the start of `executeInsts()` (`iew.cc:1144`), which is Phase 4 in the CL spec's phase ordering. The CL spec is inconsistent:
  - §4.2 Phase 1 (`@update_ff`): lists "Reset wbCycle/wbNumInst, updatedQueues, fetchRedirect" — **INCORRECT** (implies Phase 1 clear).
  - §2.4: "Cleared at start of `executeInsts()` each cycle" — **CORRECT** (Phase 4).
  - §3.4 pseudo-code: `fetchRedirect[tid] = False  # clear at start of Execute each cycle` — **CORRECT** (Phase 4).
  - §7.2: "cleared at start of Execute each cycle" — **CORRECT** (Phase 4).
  - §4.8: "cleared at start of `executeInsts()` each cycle" — **CORRECT** (Phase 4).
- **HW-friendliness:** Clearing in Phase 1 (`@update_ff`) vs. Phase 4 (start of `executeInsts()`) is behaviorally harmless (no squash is generated between Phase 1 and Phase 4), but the inconsistency would force an implementer to guess. Since `fetchRedirect` is set during `executeInsts()` (Phase 4, `iew.cc:1297,1331`), it must be cleared at the start of the same phase.
- **Proposed spec change:** Remove `fetchRedirect` from §4.2 Phase 1. Make §4.2, §2.4, §3.4, §7.2, and §4.8 all agree: "cleared at start of `executeInsts()` (Phase 4) each cycle."

### Issue 20 (Minor): Missing `iew_unblock` on squash

- **Validity: VALID.** `iew.cc:730-734`:
  ```cpp
  if (dispatchStatus[tid] == Blocked ||
      dispatchStatus[tid] == Unblocking) {
      toRename->iewUnblock[tid] = true;
      wroteToTimeBuffer = true;
  }
  ```
  The CL spec §3.6 `onSquash` pseudo-code does not assert `iew_unblock[tid]` when dispatch was Blocked/Unblocking at squash time.
- **HW-friendliness:** Without this, Rename would remain blocked after a squash that interrupted a Blocked/Unblocking state — a deadlock.
- **CL relevance:** Needed for correctness.
- **Proposed spec change:** Add to §3.6 `onSquash` pseudo-code: "if `dispatchStatus[tid]` was `Blocked` or `Unblocking`: assert `iew_unblock[tid]` (release Rename). See `iew.cc:730-734`."

### Issue 21 (Minor): Non-speculative scheduling 1-cycle delay

- **Validity: VALID.** The CL spec §4.2 Phase 5 lists `instQueue.scheduleNonSpec()`. The IQ CL spec §5.3 confirms: "Non-spec release → select-eligible (non-mem): 1 cycle" and "(mem): 2 cycles." The 1-cycle delay arises because `scheduleReadyInsts()` runs in Phase 4, before Phase 5's `scheduleNonSpec()`.
- **HW-friendliness:** An implementer might expect same-cycle scheduling. The delay should be stated.
- **Proposed spec change:** Add to §4.2 or §3: "Instructions scheduled via `scheduleNonSpec()` (Phase 5) become eligible for issue in the NEXT cycle (non-mem: 1-cycle delay; mem: 2-cycle delay via MDU wakeup). See IQ_Block_Spec §5.3."

### Issue 22 (Minor): Writeback filter predicate check missing

- **Validity: VALID.** Covered by Issue 4. The §3.5 writeback filter has three conditions (isSquashed, !isExecuted, fault != NoFault) but no `!readPredicate()` check. However, in gem5, `forwardOldRegs()` is called at EXECUTE time (`iew.cc:1267-1268`), not at writeback. The writeback filter doesn't need a predicate check per se — the execute stage's `forwardOldRegs()` already restored the pre-rename values, so the computed result is the old value and writing it is a no-op.
- **HW-friendliness:** The review's suggested fix ("skip writeback of computed result; restore prev dest regs") is slightly misleading — the restoration happens at execute, not writeback. The writeback filter's job is just to not write a faulting/squashed instruction's result.
- **Proposed spec change:** Clarify in §3.4 (execute) that `forwardOldRegs()` is called when `!readPredicate()` (Issue 4), and in §3.5 note that predicated-false instructions have already had their dest values restored at execute, so writeback proceeds normally (writing the restored old value, which is a no-op).

### Issue 23 (Nit): `fetched_invalid_executed_count` naming

- **Validity: VALID.** The variable name does not appear in `iew.hh` or `iew.cc`. gem5 uses `iewStats.dispSquashedInsts` (`iew.cc:920-938`). The name implies it tracks "executed" instructions when it actually tracks squashed-on-arrival (never-dispatched) instructions.
- **HW-friendliness:** Minor naming clarity issue.
- **Proposed spec change:** Rename to `squashed_on_arrival_count[tid]` or `disp_squashed_insts[tid]` to match gem5's semantics.

### Issue 24 (Minor): `instToCommit` slot allocator underspecified

- **Validity: VALID.** Covered by Issue 17. §2.4 lists `wbCycle`/`wbNumInst` as state but the allocation algorithm is unclear (§2.3 says "Full → Execute stalls" but `wbCycle`/`wbNumInst` imply gem5's defer-to-future-slot).
- **Proposed spec change:** Resolved by Issue 17's proposed change — either drop `wbCycle`/`wbNumInst` (stall-on-full) or fully specify the slot allocator.

### Issue 25 (Minor): Missing reset/initial values

- **Validity: VALID.** The spec does not state initial/reset values for `dispatchStatus[tid]`, skid buffer, pending WB queue, or `fetchRedirect`. gem5 C++ (`iew.cc:119-122, 426-427`) initializes `dispatchStatus[tid] = Running` and `fetchRedirect[tid] = false`.
- **HW-friendliness:** An RTL implementer needs explicit reset values.
- **Proposed spec change:** Add a reset-values note in §6 or §2: "On reset: `dispatchStatus[tid] = Running` (or `Idle` if no instructions pending), skidBuffer empty, pendingWBQueue empty, `fetchRedirect = false`, `updatedQueues = false`, `updateLSQNextCycle = false`."

### Issue 26 (Minor): SMT dispatch arbitration not shown in pseudo-code

- **Validity: VALID (minor).** §7 lists `SMTDispatchBandwidthModel` (`shared` recommended) and `SMTDispatchArbiterPolicy` (`oldest_first`), but §3.1/§3.2 dispatch pseudo-code is purely per-thread.
- **HW-friendliness:** A designer implementing the `shared` model would need to design the arbiter from the parameter description alone.
- **Proposed spec change:** Add a note in §3.1 or §3.2: "For `SMTDispatchBandwidthModel = shared`: a global arbiter (`SMTDispatchArbiterPolicy`) selects which thread(s) receive dispatch bandwidth each cycle. The per-thread pseudo-code below is executed for the selected thread(s) only."

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: lsq_store_violation sticky (LSQ) vs one-shot (IEW)

- **LSQ view:** `LSQ_Block_Spec.md §1.4` specifies `violation` is "sticky until `violation_ack`" — a HW-friendly handshake where the LSQ holds the violation flag until IEW explicitly acknowledges consumption.
- **IEW view:** `IEW_Block_Spec.md §1.10` lists `lsq_store_violation` as "one-shot" — implying it auto-clears after one cycle.
- **gem5 C++ behavior:** Neither spec precisely matches gem5 C++. The actual mechanism is "sticky until atomic read+clear via `getMemDepViolator()`":
  - `LSQUnit::violation()` (`lsq_unit.hh:291-293`): `return static_cast<bool>(memDepViolator);` — read-only check, does NOT clear.
  - `LSQUnit::getMemDepViolator()` (`lsq_unit.cc:415-423`): `DynInstPtr temp = memDepViolator; memDepViolator = NULL; return temp;` — atomic read+clear.
  - `memDepViolator` is set in `checkViolations()` / `checkSnoop()` (`lsq_unit.cc:554-586`) and persists across cycles until `getMemDepViolator()` is called.
  - In `iew.cc:1318-1324`, IEW checks `ldstQueue.violation(tid)` (read-only), then calls `ldstQueue.getMemDepViolator(tid)` (read+clear) to obtain the violator. A second call at `iew.cc:1347` handles the "already squashing" case (also clears).
  - **Conclusion:** The violation flag IS sticky (held in `memDepViolator` pointer), cleared atomically by the consumer's `getMemDepViolator()` call. The "one-shot" label in the gem5 spec refers to the CONSUMPTION pattern (one read per violation), NOT the signal's persistence.
- **gem5 spec recommendation:** The gem5 spec (gem5/IEW_Block_Spec.md:1345-1347, 2199-2200, 2600) DESCRIBES the C++ behavior as "one-shot" / "valid for exactly one consumption per violation event" / "cleared when `getMemDepViolator()` is called." It does NOT recommend sticky+ack as a HW adaptation — it labels the C++ behavior. The gem5 spec's "one-shot" is a description of the atomic read+clear semantics, not a recommendation for a pulse signal.
- **HW-friendliness analysis:**
  - **Sticky+ack (LSQ spec):** More HW-friendly for RTL. Explicit handshake eliminates the race between LSQ raising and IEW consuming. LSQ can re-raise if not yet acked. No risk of lost violations if IEW's `@update_once` misses a cycle. Cost: one extra signal (`violation_ack`) and a small state register in the LSQ.
  - **One-shot (IEW spec, matching gem5 C++ labeling):** Fragile in CL/RTL. If IEW's `@update_once` does not consume the signal in the exact cycle it's raised, the violator identity is lost. In gem5 C++ this works because `violation()` is a read-only check and `getMemDepViolator()` is the atomic clear — IEW can check for multiple cycles before clearing. But a true "one-shot" pulse (auto-clear after one cycle) would be broken.
  - **Key insight:** The gem5 C++ behavior is actually closer to "sticky+ack" than "one-shot" — the `memDepViolator` pointer persists until explicitly cleared. The gem5 spec's "one-shot" label is misleading. The LSQ CL spec's sticky+ack model is the correct HW-friendly adaptation of the gem5 C++ behavior.
- **Recommendation:** **Adopt the LSQ spec's sticky+ack model.** It is both more HW-friendly AND a more accurate representation of gem5 C++ semantics (sticky until cleared). The IEW spec's "one-shot" label should be corrected to "sticky until `violation_ack`." Required interface changes:
  1. Add `violation_ack` (1 bit, IEW→LSQ, Combinational) to the LSQ→IEW interface in both specs. IEW asserts `violation_ack` in the same `@update_once` cycle it consumes `lsq_store_violation` / `lsq_store_violator_seqnum`.
  2. Update IEW §1.10: change "one-shot" to "sticky until `violation_ack`" for `lsq_store_violation` / `lsq_store_violator_seqnum`.
  3. Update IEW §4.8 (One-Shot Signals table): move `lsq_store_violation` out of this table; it is NOT one-shot under the sticky+ack model.
  4. Update IEW §3.4 execute pseudo-code: after `squashDueToMemOrder(violator, tid)`, assert `violation_ack = 1`.
- **⚠ FLAGGED FOR MAIN-AGENT ARBITRATION:** This changes the LSQ↔IEW interface in both specs. The LSQ spec author and IEW spec author must agree on the `violation_ack` signal name, timing, and semantics. The IQ spec §2.7 (`violation` method forwarding to MemDepUnit) is also affected — the IQ's `violation` callee should be called in the same cycle IEW asserts `violation_ack`.

### Conflict 2: execute_resp timing (LSQ vs IEW)

- **IEW view:** `IEW_Block_Spec.md §1.10` says `lsq_execute_resp` for loads arrives "`DCACHE_HIT_CYCLES` after req; stores/forwarding: same cycle."
- **LSQ view:** `LSQ_Block_Spec.md §4.1` gives the authoritative formula:
  - Forwarded load (SQ CAM full hit): `DTLB_HIT_CYCLES + FORWARDING_LATENCY`
  - D-Cache load (no forward): `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` (hit) or variable (miss)
  - Store execute (EA + data capture): 0 cycles (combinational)
  - AMO execute: 0 cycles + async old-value response
  - Predicated-false load: 0 cycles
  - SC failure → writeback event: 1 cycle
- **gem5 C++ behavior:** The LSQ spec is correct. Loads require DTLB translation first (physical address needed for SQ CAM forward and D-cache access), then D-Cache access. The IEW spec's summary omits the DTLB component, which is a functional latency — every load pays it.
- **HW-friendliness:** The IEW spec's simplified formula is misleading. An implementer reading only the IEW spec would undercount load latency by `DTLB_HIT_CYCLES` (default 1).
- **Recommendation:** **IEW spec should reference LSQ's authoritative formula.** The IEW spec is the orchestrator; the LSQ spec owns the memory-access timing details. The IEW spec should not re-specify or contradict the LSQ's timing.
- **Proposed spec change:** Update IEW §1.10 `lsq_execute_resp` description: "Execute response (loads: `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` for D-Cache hits, or `DTLB_HIT_CYCLES + FORWARDING_LATENCY` for SQ-forwarded loads — see LSQ_Block_Spec §4.1 for authoritative timing; stores/AMO execute: same cycle; AMO old-value: async; SC failure: 1-cycle WritebackEvent)."
- **⚠ FLAGGED FOR MAIN-AGENT ARBITRATION:** This is a documentation consistency fix. The LSQ spec is authoritative; the IEW spec must defer. No interface change needed — only a spec-text update in IEW §1.10.

### Conflict 3: PhysRegFile writeback bypass (IEW §1.3 vs PhysRegFile)

- **IEW view:** `IEW_Block_Spec.md §1.3` states: "PhysRegFile must forward same-cycle writeback data to a same-cycle read of the same physical register (combinational forwarding mux per read port). Required when `RF_READ_LATENCY = 0` and back-to-back dependent issues occur."
- **PhysRegFile view:** `PhysRegFile_Block_Spec.md §5.3` explicitly states: "No same-cycle bypass (default, HW-friendly). A `writeReg(...)` in cycle N and a `readReg(...)` in the same cycle N returns the **old** value. The new value is visible only starting cycle N+1." §5.3 rationale: "The Scoreboard's `setReg` (driven by Writeback in cycle N) marks the destination ready in cycle N+1 — so the IQ will not issue a dependent instruction until cycle N+1 at the earliest, by which time the write is visible. Same-cycle bypass is therefore unnecessary for correctness in the normal issue path."
- **gem5 C++ behavior:** The PhysRegFile sub-agent finding is confirmed by direct C++ inspection. `IEW::writebackInsts()` (`iew.cc:1380-1427`) does NOT call any PhysRegFile write. It only calls:
  - `instQueue.wakeDependents(inst)` (`iew.cc:1407`)
  - `scoreboard->setReg(inst->renamedDestIdx(i))` (`iew.cc:1416`), gated by `getNumPinnedWritesToComplete() == 0` (`iew.cc:1412`).
  - A grep of `iew.cc` for `setReg|writeReg|regFile|physRegFile|xc->setReg` returns ONLY `scoreboard->setReg` at line 1416. There is NO PhysRegFile value write in `iew.cc` at all.
  - In gem5, the register **value** write happens at EXECUTE time via `inst->execute()` → `xc->setReg()` (the ExecContext writes the regfile during execute, not during writeback). The writeback stage only updates the Scoreboard (readiness bit) and wakes dependents.
  - **Conclusion:** gem5 has NO value bypass in the regfile at writeback time, because there is no value write at writeback time. The same-cycle wakeup is via Scoreboard's combinational `setReg` (readiness flip), which is the Scoreboard's concern, not PhysRegFile's.
- **gem5 spec recommendation:** The gem5 spec does not recommend a PhysRegFile bypass. The PhysRegFile CL spec §5.3 explicitly recommends the no-bypass model.
- **HW-friendliness analysis:**
  - The IEW §1.3 claim is incorrect relative to gem5 C++ AND contradicts the PhysRegFile spec. The bypass is NOT needed for correctness because:
    1. With registered-select (`IQ_WAKE_SELECT_CYCLES = 2`, the IQ spec default): producer writeback in cycle N → consumer ready bit committed at N→N+1 edge → consumer selected in N+1 → issued via `iq_to_exec` register → Execute reads PhysRegFile in N+2, by which time the value is visible (written at writeback cycle N, committed at N→N+1 edge).
    2. With same-cycle wakeup-select (`IQ_WAKE_SELECT_CYCLES = 1`): producer writeback in cycle N → consumer selected in N → issued via `iq_to_exec` register (1-cycle registered bundle per IQ spec §2.4) → Execute reads PhysRegFile in N+1, by which time the value is visible.
    3. In both cases, the dependent's PhysRegFile read happens in a cycle AFTER the producer's write commits. No bypass needed.
  - The IEW §1.3 claim conflates two concerns: (a) **value bypass** (PhysRegFile forwarding written data to a same-cycle read) — NOT needed, because the consumer reads next cycle; and (b) **readiness bypass** (Scoreboard combinational `setReg` flip making the dependent selectable same-cycle) — this IS the Scoreboard's concern, NOT PhysRegFile's, and is already handled by the Scoreboard's combinational semantics.
- **Recommendation:** **Reword IEW §1.3 to remove the "PhysRegFile must forward same-cycle writeback data" claim.** The same-cycle wakeup (when `IQ_WAKE_SELECT_CYCLES = 1`) is via the Scoreboard's combinational `setReg`, NOT via PhysRegFile bypass. PhysRegFile §5.3's no-bypass model is correct and should be authoritative.
- **Proposed spec change:** Replace the IEW §1.3 "Write-before-read bypass" note with: "Same-cycle wakeup (when `IQ_WAKE_SELECT_CYCLES = 1`) is via the Scoreboard's combinational `setReg` (readiness flip), NOT via PhysRegFile value bypass. PhysRegFile writes are registered (visible next cycle, see PhysRegFile_Block_Spec §5.3). A dependent instruction selected in cycle N reads PhysRegFile in cycle N+1 (via the 1-cycle `iq_to_exec` register), by which time the write is visible. No PhysRegFile bypass is required."
- **⚠ FLAGGED FOR MAIN-AGENT ARBITRATION:** This changes the IEW spec's PhysRegFile interface description. The PhysRegFile spec author and IEW spec author must agree that the no-bypass model is authoritative. The Scoreboard spec must also confirm that `setReg` is combinational (visible same-cycle) when `IQ_WAKE_SELECT_CYCLES = 1`, or registered (visible next cycle) when `IQ_WAKE_SELECT_CYCLES = 2`. The IQ spec §5.1 already describes this timing, but the Scoreboard spec should be cross-checked for consistency.

---

## Summary Table

| # | Issue | Validity | Action | Owner |
|-------|----------|--------|-------|-------|
| 1 | Missing memory replay/retry paths (Major) | VALID (`iew.hh:178-190`, `iew.cc:1207,1221,1237,1506`) | Add §3.8 summarizing 5 paths + `iq_deferred_mem_inst`/`iq_blocked_mem_inst` bundles to §1.8 | IEW spec author |
| 2 | Missing store-conditional flow (Major) | VALID (`iew.cc:1242-1251`, `lsq_unit.cc:727-733,886-912`) | Add §3.9 documenting 5-step SC flow; note in §3.4 | IEW spec author |
| 3 | Pre-execution fault handling | VALID (`iew.cc:1265-1273`) | Add fault-preservation skip to §3.4 | IEW spec author |
| 4 | Predicated-instruction writeback | VALID (`iew.cc:1267-1268`, `lsq_unit.cc:700-705`) | Add `forwardOldRegs` to §3.4; clarify §3.5 | IEW spec author |
| 5 | Store early completion on fault | VALID (`iew.cc:1242-1251`) | Add note to §3.4 | IEW spec author |
| 6 | Software prefetch fault suppression | VALID (`iew.cc:1225-1227`) | Add prefetch fault-clear to §3.4 | IEW spec author |
| 7 | Missing `bc_strictly_ordered` | VALID (`comm.hh:227`, `iew.cc:1505`) | Add to §1.6 | IEW spec author |
| 8 | Missing `bc_used_iq`/`bc_used_lsq` | VALID (`comm.hh:159-160`, `iew.cc:1521,1524`) | Add to §1.6 | IEW spec author |
| 9 | `iq_non_spec_seqnum` scalar vs per-thread | VALID (internal inconsistency) | Make per-thread or add `iq_non_spec_thread` | IEW spec author |
| 10 | Missing `iq_wake_count` (Nit) | VALID (statistics only) | Optional: note omitted as non-functional | IEW spec author |
| 11 | Missing `iq_deferred_mem_inst`/`iq_blocked_mem_inst` bundles | VALID (gem5 spec:2112-2115) | Add to §1.8 (covered by Issue 1) | IEW spec author |
| 12 | Missing `lsq_execute_resp_is_load` | VALID | Add to §1.10 | IEW spec author |
| 13 | Missing `lsq_forwarding_data`/`valid` | VALID (may be LSQ-internal) | Add note: forwarding is LSQ-internal, returned via `execute_resp` | IEW spec author |
| 14 | Missing `fu_alloc_no_capable`/`fu_alloc_busy` | VALID (IQ §2.5 confirms) | Add to §1.9 | IEW spec author |
| 15 | Missing `mdu_violation_*` in interface tables | VALID (gem5 spec:2243-2245) | Add IQ→MemDepUnit interface entry or cross-reference | IEW spec author |
| 16 | Missing HTM note (Nit) | VALID (out of scope) | Add one-line out-of-scope note | IEW spec author |
| 17 | `instToCommit` overflow mechanism | VALID (`iew.cc:605-611`) | Document stall-on-full as deviation from gem5's defer-to-future-slot | IEW spec author |
| 18 | Missing `wbNumInst` reset points | VALID (`iew.cc:1140,1375,1432`) | Add 3 reset points (or drop if adopting stall-on-full) | IEW spec author |
| 19 | `fetchRedirect` clear inconsistency | VALID (`iew.cc:1144`) | Remove from §4.2 Phase 1; align all references to Phase 4 | IEW spec author |
| 20 | Missing `iew_unblock` on squash | VALID (`iew.cc:730-734`) | Add to §3.6 `onSquash` | IEW spec author |
| 21 | Non-spec scheduling 1-cycle delay | VALID (IQ §5.3 confirms) | Add delay note to §4.2 or §3 | IEW spec author |
| 22 | Writeback filter predicate check | VALID (`iew.cc:1267-1268`) | Clarify: `forwardOldRegs` at execute, not writeback filter | IEW spec author |
| 23 | `fetched_invalid_executed_count` naming (Nit) | VALID (not in gem5 C++) | Rename to `squashed_on_arrival_count` | IEW spec author |
| 24 | `instToCommit` slot allocator underspecified | VALID (covered by Issue 17) | Resolved by Issue 17 | IEW spec author |
| 25 | Missing reset/initial values | VALID (`iew.cc:119-122`) | Add reset-values note to §6 or §2 | IEW spec author |
| 26 | SMT dispatch arbitration not in pseudo-code | VALID (minor) | Add arbiter note to §3.1/§3.2 | IEW spec author |
| C1 | **Conflict: violation sticky (LSQ) vs one-shot (IEW)** | VALID — gem5 C++ is sticky+atomic-clear (`lsq_unit.cc:415-423`) | **Adopt LSQ's sticky+ack; add `violation_ack` signal** | ⚠ MAIN-AGENT ARBITRATION |
| C2 | **Conflict: execute_resp timing (LSQ vs IEW)** | VALID — LSQ spec is authoritative (includes DTLB) | **IEW §1.10 should reference LSQ §4.1 formula** | ⚠ MAIN-AGENT ARBITRATION (doc consistency) |
| C3 | **Conflict: PhysRegFile bypass (IEW §1.3 vs PhysRegFile)** | VALID — gem5 C++ has NO regfile write at writeback (`iew.cc:1380-1427` only does `scoreboard->setReg`) | **Reword IEW §1.3: no PhysRegFile bypass; wakeup via Scoreboard `setReg`** | ⚠ MAIN-AGENT ARBITRATION |

---

## Notes for Main Agent

1. **Issues 1–26 are internal to IEW** and can be resolved by the IEW spec author directly. The proposed spec changes above are concrete and ready to implement.

2. **Conflicts C1, C2, C3 are cross-block** and require coordination:
   - **C1 (violation sticky+ack):** Affects LSQ §1.4, IEW §1.10/§3.4/§4.8, and IQ §2.7 (violation forwarding to MemDepUnit). All three specs must agree on the `violation_ack` signal. Recommended: adopt sticky+ack (more HW-friendly AND more accurate to gem5 C++ semantics).
   - **C2 (execute_resp timing):** Documentation-only fix. IEW §1.10 should defer to LSQ §4.1. No interface change.
   - **C3 (PhysRegFile bypass):** Affects IEW §1.3 and PhysRegFile §5.3 (already correct). The Scoreboard spec should be cross-checked to confirm `setReg` timing (combinational for `IQ_WAKE_SELECT_CYCLES = 1`). Recommended: remove the bypass claim from IEW §1.3.

3. **Priority for RTL derivation:** Issues 1, 2, 20, and C1 should be resolved before RTL derivation — they affect functional correctness. Issues 3–6, 12, 14, 19, 22 affect correctness for specific instruction classes (faults, predication, prefetches, SC) and should also be resolved early. The remaining issues (7–11, 13, 15–18, 21, 23–26) are interface-completeness and clarity fixes that can be batched.

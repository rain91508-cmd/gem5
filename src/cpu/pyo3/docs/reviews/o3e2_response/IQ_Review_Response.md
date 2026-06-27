# IQ CL Block Spec — Round-2 Review Response

**Responder:** IQ spec author (sub-agent)
**Date:** 2026-06-26
**Review responded to:** `src/cpu/pyo3/docs/reviews/o3e_2/IQ_Review.md`
**Spec under review:** `src/cpu/pyo3/docs/block_spec_cl/IQ_Block_Spec.md`
**Verification basis:** `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`, `src/cpu/pyo3/docs/changes/o3_execute/adr/0002-fupool-registered-completion.md`, `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`

---

## Verdict

The round-2 review is technically rigorous and largely valid. Of the 17 issues raised, verification against gem5 C++ confirms:

- **1 real correctness bug (C3):** duplicate push to `state_instsToExecute` for multi-cycle ops — confirmed against `inst_queue.cc:937-942` (single-cycle push) and `inst_queue.cc:842` (completion push). Fix is internal.
- **1 real omission (C8):** missing `setNoCapableFU()`-equivalent flag — confirmed against `inst_queue.cc:952-953`. Fix is internal.
- **1 ADR-adjacent documentation issue (C2):** the reviewer is NOT challenging ADR 0002's `N+opLatency` decision; they ask only whether configuration `op_latency` values are gem5-native or CL-shifted. Documentation-only fix; ADR 0002 stands.
- **1 cross-block conflict (C6):** regScoreboard init — CL spec (all 0) is CORRECT per `inst_queue.cc:503-509`; parent spec `O3_Execution_Spec.md` §2.1/§2.7 description is misleading. **Flagged for main-agent arbitration** (parent spec needs update, not the IQ spec).
- **1 cross-block interface change (C4):** widening `fu_complete` to carry `iq_idx` touches the IQ↔FUPool interface. **Flagged for main-agent arbitration** (spec already documents the alternative; adopting it is a cross-block decision).
- **12 internal fixes** (C1, C5, C7, C9, C10, C11, C12, C13, C14, C15, C16, C17): valid minor/major issues addressable within the IQ spec.

**No issue requires reversing ADR 0002.** The reviewer explicitly acknowledges the 1-cycle shift as a "deliberate adaptation" and asks only for configuration-semantics clarification.

---

## Issue-by-Issue Analysis

### C1 (Minor/Doc): C3 FU-free deviation shifts responsibility to FUPool

**Reviewer claim:** The C3 FU-free deviation is internally consistent but should document FUPool's new responsibility to track pipelined-ness and latency.

**Verification:**
- CL spec §2.5 line 79 documents the deviation: "The FUPool self-clears `unitBusy` for non-pipelined FUs on completion; the IQ does not call any FU-free method on the completion path."
- C++ `inst_queue.cc:833-836` confirms gem5 IQ calls `freeUnitNextCycle` at completion; the CL deviation moves this into the FUPool.
- The reviewer's case-analysis table (5 cases) confirms the CL logic is internally consistent.

**Validity:** Valid documentation concern. The deviation is deliberate and correct, but the cross-block dependency on FUPool (must track pipelined-ness + latency to self-free) is not called out as a FUPool spec requirement.

**HW-friendliness:** Neutral. Keeping the busy-bit lifecycle inside the FUPool is arguably more HW-friendly (single owner per bit) but shifts complexity to the FUPool spec.

**Decision:** Internal fix. Add a note in §2.5 that the FUPool spec must document: (1) which FUs are non-pipelined, (2) the latency down-counter per FU, (3) self-clear of `unitBusy` on completion. This is a cross-reference, not a spec change to IQ logic.

---

### C2 (Critical → Doc): FU completion latency N+opLatency vs N+opLatency-1

**Reviewer claim:** The deviation is acknowledged but "configuration semantics unclear." The reviewer asks whether `op_latency` config values should be gem5-native or CL-shifted.

**Verification:**
- ADR 0002 (`0002-fupool-registered-completion.md`) explicitly decided `N+opLatency` (registered down-counter) over `N+opLatency-1` (gem5-faithful), citing HW-friendliness.
- C++ `inst_queue.cc:962-963`: `cpu->schedule(execution, cpu->clockEdge(Cycles(op_latency - 1)));` — confirms gem5 uses `N+opLatency-1`.
- CL spec §5.3 line 707 documents the 1-cycle shift as "a deliberate CL adaptation."
- O3_Execution_Spec §3.2 line 254 also documents this: "FUPool fires `fu_complete` at cycle `N+opLatency`... per ADR 0002."

**Is the reviewer challenging ADR 0002?** No. The reviewer's "Verdict" states: "Acknowledged deviation but insufficiently documented — it should state whether configuration `op_latency` values are gem5-native or CL-shifted." This is a documentation request, not a challenge to the decision. The reviewer does not raise a correctness concern — they note the +1 cycle/producer shift is "acceptable for a CL model (stated trade-off)."

**Correctness assessment of the +1 shift:**
- The shift adds +1 cycle per producer in a dependent chain. For a chain A→B→C, gem5 sees A complete at `N+opLatency_A-1`, while CL sees completion at `N+opLatency_A`. This is a uniform 1-cycle-per-producer stretch, not a correctness bug — it's a timing-model difference, which is the entire point of a CL model.
- No functional correctness issue arises: consumers still wake after producers complete; the relative ordering is preserved.
- The `op_latency` values from gem5's FUPool capability matrix are the natural source. Using them directly in the CL model produces the +1 shift. Alternatively, subtracting 1 from each config value would match gem5's visible timing but would be confusing (config no longer matches the capability matrix).

**Validity:** Valid documentation concern. NOT a correctness issue. NOT an ADR challenge.

**HW-friendliness:** The registered down-counter (`N+opLatency`) is more HW-friendly than gem5's event-fires-at-end-of-cycle semantics, as ADR 0002 documents.

**Decision:** Internal documentation fix. Add a note to §5.3 stating: "`op_latency` configuration values are gem5-native (taken directly from the FUPool capability matrix). The CL model applies them via a registered down-counter that fires at `N+opLatency`, producing a uniform +1-cycle-per-producer shift from gem5's `N+opLatency-1` event-schedule semantics. This shift is intentional (ADR 0002) and does not affect functional correctness — only the absolute cycle count of dependent chains. Do NOT subtract 1 from config values; the shift is a property of the registered model, not a configuration error."

**ADR 0002 stands.** No arbitration needed.

---

### C3 (Critical): Duplicate push to `state_instsToExecute` — REAL BUG

**Reviewer claim:** Line 504 pushes ALL issued instructions (including multi-cycle) at issue commit, while gem5 pushes multi-cycle only at completion. Line 525 also pushes at completion. This causes double-push for multi-cycle instructions.

**Verification against gem5 C++:**

1. **Single-cycle push (issue time):** `inst_queue.cc:937-939`:
   ```cpp
   if (op_latency == Cycles(1)) {
       i2e_info->size++;
       instsToExecute.push_back(issuing_inst);   // <-- push ONLY for single-cycle
   ```
   The push is INSIDE the `op_latency == 1` branch.

2. **Multi-cycle branch (issue time):** `inst_queue.cc:954-972`:
   ```cpp
   } else {
       // multi-cycle
       ++wbOutstanding;
       auto execution = new FUCompletion(...);   // schedule completion event
       cpu->schedule(execution, ...);
       // NO instsToExecute.push_back here
   ```
   No push to `instsToExecute` in the multi-cycle branch.

3. **Completion push:** `inst_queue.cc:841-842` (in `processFUCompletion`):
   ```cpp
   issueToExecuteQueue->access(-1)->size++;
   instsToExecute.push_back(inst);               // <-- push at completion
   ```
   Multi-cycle ops are pushed here, at completion time.

**CL spec analysis:**
- Line 504 (`up_commit_issue`): `state_instsToExecute.push(inst)` — pushes ALL issued instructions unconditionally, including multi-cycle.
- Line 525 (`up_apply_completions`): `state_instsToExecute.push(inst)` — pushes multi-cycle at completion.

For a multi-cycle op:
- Cycle N+1: `up_commit_issue` pushes to `state_instsToExecute` (line 504). Also `state_wbOutstanding += 1` (line 506).
- Cycle N+opLatency+1: `up_apply_completions` pushes again (line 525). Also `state_wbOutstanding -= 1` (line 526).

Result: the queue has 2 entries for 1 instruction, but `wbOutstanding` is back to 0. Drain detection (§7.3: "`state_instsToExecute` empty AND `state_wbOutstanding == 0`") would block forever if nothing pops the duplicate. Even if something does pop, the semantic mismatch (the queue is described as "issued, pending Execute" at line 215, but line 525's comment says "forward to Writeback") indicates a real confusion in the spec.

**Validity:** REAL correctness bug. Confirmed against C++.

**HW-friendliness:** N/A (correctness).

**Decision:** Internal fix. Line 504 should push ONLY for single-cycle ops. Proposed fix:
```python
# Line 504, replace:
state_instsToExecute.push(inst)            # tracked for drain detection
# With:
if d.op_latency == 1:
    state_instsToExecute.push(inst)        # single-cycle: forward to Writeback now
# Multi-cycle ops are pushed at completion (§4.5 line 525)
```
Also fix the comment at line 215: change "issued, pending Execute" to "completed, pending Writeback" to match the queue's actual role (it feeds the writeback path, matching gem5's `instsToExecute` which is consumed by Execute/Writeback after FU work is done).

Also reconcile the comments: line 504 says "tracked for drain detection" but the queue's primary role (per C++ and per line 525) is forwarding to Writeback. Drain detection is a secondary use. The comment should say "forward to Writeback (single-cycle)".

---

### C4 (Major): fu_complete uses seqnum CAM instead of iq_idx

**Reviewer claim:** `fu_complete` uses `lookup_inst_by_seqnum(c.seqnum)` (line 520). The FUPool knows which `fu_idx` completed; if the IQ latches `completionIqIdx` at FU allocation, the FUPool can return `iq_idx`, avoiding the CAM.

**Verification:**
- CL spec §3.7 line 226 already acknowledges this: "Lower-area alternative: widen `fu_complete` to carry `iq_idx` (latched at FU allocation as `completionIqIdx`), eliminating the completion-path CAM."
- C++ avoids the CAM by carrying `DynInstPtr` directly in the `FUCompletion` event (`inst_queue.hh:189`).
- The seqnum CAM is safe (seqnum is globally unique; stale lookups after squash correctly fail because the CAM entry is cleared), but wastes area.

**Validity:** Valid HW-friendliness concern. The spec already documents the alternative; the question is whether to adopt it.

**HW-friendliness:** A seqnum CAM of `IQSize` entries with full-associative match is significant area. Carrying `iq_idx` (log2(IQSize) bits, e.g. 7 bits for IQSize=128) in the `fu_complete` interface eliminates the completion-path CAM entirely. The MDU-wakeup path can still use the seqnum CAM (or the consumer-pool `consumer_iq_idx` back-pointer).

**Decision:** This is a **cross-block interface change** (IQ↔FUPool `fu_complete` interface). The IQ spec cannot unilaterally change the interface signature without coordinating with the FUPool spec. **Flagged for main-agent arbitration.** Recommendation: adopt the `iq_idx` alternative — it's strictly better (less area, no stale-match risk) and the spec already documents it as the preferred realization. If adopted, §2.6 `fu_complete` signature changes from `(fu_idx, seqnum, free_fu)` to `(fu_idx, iq_idx, free_fu)`, and §3.7 notes the completion-path CAM is eliminated.

---

### C5 (Major): Missing CalleeIfcCL definitions for memory replay methods

**Reviewer claim:** §4.7 describes 5 replay entry points + 2 completion triggers, but none are defined in §2 (Interfaces). Implementors won't know signatures, buffering, or `rdy()` semantics.

**Verification:**
- C++ `inst_queue.hh:341-359` defines all 7 methods as public: `rescheduleMemInst`, `replayMemInst`, `blockMemInst`, `unblockMemInsts` (C++; CL uses `cacheUnblocked`), `retryMemInst`, `deferMemInst`, `translationCompleted` (note: C++ `translationCompleted` is a predicate on DynInst, not an IQ method — the CL spec's `translationCompleted()` as an IQ CalleeIfcCL is a CL modeling choice).
- CL spec §2 defines interfaces for Dispatch (§2.1), Writeback (§2.2), MDU (§2.3), Execute (§2.4), FUPool (§2.5/§2.6), Commit (§2.7), Backward Bus (§2.8/§2.9). No section for Execute/LSU → IQ replay methods.
- Task context notes "we added unified retry in IEW" — but the IQ still needs these CalleeIfcCL entry points because Execute/LSQ calls into the IQ (not just IEW).

**Validity:** Valid coverage gap. The methods are described in §4.7 but their interface contracts (signatures, `pending_*` buffering, `rdy()` semantics) are missing from §2.

**HW-friendliness:** These are CalleeIfcCL methods that buffer into `pending_*` (Layer 1) and are applied in `@update_ff` (Layer 5). The `rdy()` semantics matter for backpressure.

**Decision:** Internal fix. Add §2.11 "Execute/LSQ → IQ Replay (CalleeIfcCL)" with a table defining each method's signature, buffering strategy (`pending_*` deque), and `rdy()` (always `True` — the IQ always accepts replay requests, buffering them). Note: `translationCompleted` in the CL model is an IQ CalleeIfcCL (LSQ notifies IQ that a deferred inst's translation is done), distinct from the C++ DynInst predicate — document this distinction.

---

### C6 (Major): regScoreboard initialized to 0 contradicts O3_Execution_Spec §2.7 — CROSS-BLOCK CONFLICT

**Reviewer claim:** CL spec §3.2 line 156 and §7.4 line 857 say regScoreboard init to 0 (all busy). O3_Execution_Spec §2.7 line 201 says "all bits are 1 (ready)" and §2.1 line 133 says "Initialized from the main Scoreboard."

**Verification against gem5 C++:**
- `inst_queue.cc:503-510` (in `resetState()`):
  ```cpp
  // Note that in actuality, the registers corresponding to the logical
  // registers start off as ready.  However this doesn't matter for the
  // IQ as the instruction should have been correctly told if those
  // registers are ready in rename.  Thus it can all be initialized as
  // unready.
  for (int i = 0; i < numPhysRegs; ++i) {
      regScoreboard[i] = false;
  }
  ```
  **The IQ's regScoreboard is initialized to `false` (0 = busy).** The C++ comment explicitly justifies this: the `iqii_src_ready[]` bits from Rename are authoritative during warm-up; `regScoreboard` converges as producers complete.

- The MAIN Scoreboard (separate block, `scoreboard.cc`) initializes to all 1 (ready) — that is a different data structure.

**Parent spec analysis:**
- O3_Execution_Spec §2.7 line 201: "Initial state: all bits are `1` (ready). Free registers are always ready." — This describes the MAIN Scoreboard. This is correct for the main Scoreboard.
- O3_Execution_Spec §2.1 line 133: "IQ-internal regScoreboard | A local shadow copy of the main Scoreboard... **Initialized from the main Scoreboard at dispatch time**; updated by writeback events." — This is MISLEADING. The IQ regScoreboard is NOT initialized from the main Scoreboard; it's initialized to all 0 and converges. The phrase "shadow copy" implies it mirrors the main Scoreboard's init state, which it does not.

**Conclusion:** The CL spec is CORRECT per C++. The parent spec's §2.1 description of the IQ regScoreboard as a "shadow copy initialized from the main Scoreboard" is the source of the contradiction. The IQ regScoreboard is a shadow in the sense that it tracks readiness, but it starts conservative (all 0) and relies on `iqii_src_ready[]` from Rename for initial readiness — it does NOT copy the main Scoreboard's all-1 init.

**Validity:** Valid cross-block inconsistency. The CL spec is right; the parent spec is misleading.

**HW-friendliness:** The all-0 init is actually more HW-friendly (no reset-time read of the main Scoreboard needed; just clear all bits). The `iqii_src_ready[]` from Rename handles warm-up correctness.

**Decision:** **FLAGGED FOR MAIN-AGENT ARBITRATION.** This is a cross-block conflict between the IQ spec and the parent spec. Recommended resolution: update `O3_Execution_Spec.md` §2.1 to clarify that the IQ-internal regScoreboard is initialized to all 0 (busy) at reset and converges as producers complete, with `iqii_src_ready[]` from Rename authoritative at dispatch time. The IQ spec should NOT be changed — it is correct. The parent spec's "Initialized from the main Scoreboard at dispatch time" phrasing should be replaced with "Initialized to all-busy at reset; `iqii_src_ready[]` from Rename provides initial readiness at dispatch; converges to the main Scoreboard's state as producers complete."

---

### C7 (Major): Deferred-wakeup resume iterates ALL NumPhysRegs

**Reviewer claim:** Lines 349-366 iterate `for preg in 0..NumPhysRegs-1` every cycle to check `wakeup_pending`. This is O(NumPhysRegs) per cycle. Should use a small deferred-preg queue/CAM.

**Verification:**
- CL spec §4.3 lines 349-366: confirmed, full scan.
- C++ has no `wakeup_pending` concept — gem5's `dependGraph.pop()` drains the entire chain in one call (no fanout cap). The fanout cap and `wakeup_pending` are CL-only additions (§4.3, `IQ_MAX_WAKEUP_FANOUT`).
- The scan is gated by `if not state_dependGraph[preg].wakeup_pending: continue` — but checking the bit still requires reading all `NumPhysRegs` entries.

**Validity:** Valid HW concern. With `NumPhysRegs` = 128-512, a full scan every cycle is expensive for the common case where no deferred wakeup exists.

**HW-friendliness:** A small "deferred-preg pending" bitmask (NumPhysRegs bits, OR-reduced to gate the scan) is cheap. Better: a small FIFO/CAM of preg indices with `wakeup_pending` set (depth ~IssueWidth, since deferred wakeup requires fanout > IQ_MAX_WAKEUP_FANOUT which is rare). The resume loop then iterates only the FIFO.

**Decision:** Internal fix. Add a `state_deferredWakePregs : small_queue<PhysRegIdWidth>` (depth `IQSize / IQ_MAX_WAKEUP_FANOUT + 1`, typically ≤ 8). When `wakeup_pending` is set (line 397), push `preg` to this queue. The resume loop (lines 349-366) iterates the queue instead of all NumPhysRegs. When `wakeup_pending` is cleared (line 364), pop from the queue. Document in §3.8.

---

### C8 (Major): NoCapableFU missing setNoCapableFU() flag

**Reviewer claim:** Line 461-462 sets `op_latency = 1` for NoCapableFU but does not set a flag on the instruction for Commit-time fault detection. C++ calls `issuing_inst->setNoCapableFU()` at line 952-953.

**Verification:**
- C++ `inst_queue.cc:952-953`:
  ```cpp
  if (idx == FUPool::NoCapableFU)
    issuing_inst->setNoCapableFU();
  ```
  This is inside the `op_latency == 1` branch.
- The C++ comment (lines 946-951) explains: "CPU has no capable FU for the instruction but this may be OK if the instruction gets squashed. Remember this and give IEW the opportunity to trigger a fault if the instruction is unsupported. Otherwise, commit will panic."
- CL spec §4.4 lines 461-462: sets `fu_idx = -1; op_latency = 1; pipelined = False` but no flag.

**Validity:** Real omission. Without the flag, a NoCapableFU instruction on the correct path would flow through writeback and commit silently as a NOP (no FU allocated, no result written), which is architecturally incorrect. The flag is the mechanism for Commit to detect and panic/fault.

**HW-friendliness:** Adding a 1-bit flag `no_capable_fu` to the per-entry state (or to the DynInst) is trivial.

**Decision:** Internal fix. In §4.4, add `inst.no_capable_fu = 1` in the `resp.no_capable` branch (after line 462). Add the `no_capable_fu` field to §3.5 per-entry state (1 bit). Document that Execute/Commit must check this flag and fault if the instruction reaches commit without being squashed. Note: this matches the C++ `setNoCapableFU()` → Commit panic path.

---

### C9 (Minor): SVE pinned registers out-of-scope without interface impact analysis

**Reviewer claim:** Line 18 declares SVE out of scope but doesn't analyze interface impact for future extension.

**Verification:**
- CL spec line 18 DOES note: "If SVE support is added later, a `pinned_writes_remaining` field per dest reg and the decrement/skip-wake logic must be added to `wakeDependents` (§4.3) and `addToProducers` (§4.2)."
- C++ `inst_queue.cc:1126-1135`: confirms `decrNumPinnedWritesToComplete()` and `setPinnedRegsWritten()` are internal to `wakeDependents` — they do NOT change the `wakeDependents(completed_inst)` interface signature.
- The reviewer's specific questions: (1) does `wakeDependents` interface change? No — the decrement is internal. (2) where does the counter live? Per dest reg, in the dep graph entry (the CL spec already says this).

**Validity:** Partially valid. The spec already addresses the extension points but doesn't explicitly state that the `wakeDependents` interface signature is unchanged (the pinned logic is internal).

**HW-friendliness:** N/A (future extension).

**Decision:** Internal documentation fix. Add a sentence to line 18: "The `wakeDependents(completed_inst)` CalleeIfcCL signature is unchanged — pinned-register decrement/skip-wake is internal to the IQ. The `pinned_writes_remaining` counter lives in `state_dependGraph[preg]` (extends §3.1 with a `log2(MaxPinnedWrites+1)`-bit field)."

---

### C10 (Minor): Replay drain ordering — blocked→retry splicing

**Reviewer claim:** Line 567 says "drains `deferredMemInsts` then `blockedMemInsts`/`retryMemInsts`" but blocked insts move to retry via `cacheUnblocked()` first; should clarify.

**Verification:**
- C++ `inst_queue.cc:857-864`: `getDeferredMemInstToExecute()` then `getBlockedMemInstToExecute()`.
- C++ `inst_queue.cc:1264-1273`: `getBlockedMemInstToExecute()` actually pops from `retryMemInsts` (NOT `blockedMemInsts`).
- C++ `inst_queue.cc:1244`: `cacheUnblocked()` does `retryMemInsts.splice(retryMemInsts.end(), blockedMemInsts)` — blocked insts move to retry.
- So C++ drains: deferred (via `translationCompleted` predicate) → retry (which includes unblocked). `blockedMemInsts` is NOT directly drained — it's only emptied via `cacheUnblocked()` splicing to retry.

**Validity:** Valid. The CL spec line 567's mention of "blockedMemInsts" in the drain is misleading — blocked insts are drained THROUGH retry after `cacheUnblocked()` splices them.

**HW-friendliness:** N/A (documentation).

**Decision:** Internal fix. Rewrite line 567: "`@update_ff` always drains `deferredMemInsts` (checking `translationCompleted`) then `retryMemInsts` (checking `isSquashed`) before the next cycle's select. `blockedMemInsts` is NOT drained directly — `cacheUnblocked()` splices it into `retryMemInsts` first (§4.7 Block path)."

---

### C11 (Minor): Squash consumer-pool node leak

**Reviewer claim:** Lines 617-621 clear producer head without freeing consumer chain nodes; fixed-size pool leaks entries.

**Verification:**
- CL spec line 619: `assert state_dependGraph[d].consumer_head == INVALID` — asserts chain is empty before clearing.
- C++ `inst_queue.cc:1438`: `assert(dependGraph.empty(dest_reg->flatIndex()));` — SAME assert. C++ also asserts the chain is empty.
- C++ `inst_queue.cc:1441`: `dependGraph.clearInst(dest_reg->flatIndex());` — clears the head.
- The tail→head squash walk (lines 597-623) processes consumers BEFORE producers (consumers are younger, closer to tail). Path A/B (lines 604-609) calls `state_dependGraph[src].remove(inst)` which walks the chain, splices out the matching node, sets `valid=0`, and pushes to `state_consumerFreeList` (per §3.1 line 148). So by the time the producer is processed, its consumer chain IS empty — the assert holds.
- C++ uses dynamic allocation (`std::list`), so "leak" is moot. The CL spec uses a fixed-size pool, but the `remove()` call (line 605) explicitly frees nodes back to `state_consumerFreeList`.

**Validity:** The node-leak concern is NOT a real bug — the tail→head walk + `remove()` frees all consumer nodes before the producer head is cleared. The assert (matching C++) catches any violation. However, the reviewer raises a valid edge case: if `wakeup_pending` is set (deferred wakeup in progress) and the chain is partially drained, the remaining nodes belong to younger consumers that will be removed by the tail→head walk. The assert holds because those consumers are processed first.

The one subtle gap: the spec doesn't explicitly explain WHY the assert holds (tail→head ordering guarantees consumers are removed before producers). A reader might think the assert is fragile.

**HW-friendliness:** N/A (the assert is a debug check; in RTL it would be a fatal-error detector).

**Decision:** Internal documentation fix. Add a comment near line 619 explaining: "This assert holds because the squash walk is tail→head (youngest first): consumers are younger than their producers, so by the time a producer is reached, all its consumers have already been processed by Path A/B `remove()` (line 605), which frees their consumer-pool nodes back to `state_consumerFreeList`. The C++ has the same assert (`inst_queue.cc:1438`)." No logic change needed.

---

### C12 (Minor): broadcast_wakeup_pending gates enqueue instead of issue

**Reviewer claim:** Line 431 gates enqueue on `!any(broadcast_wakeup_pending)`. gem5 spec gates ISSUE, not enqueue. This affects `iq_has_ready` visibility.

**Verification:**
- CL spec line 431: `if all(e.src_ready[0..num_srcs-1]) and not any(e.broadcast_wakeup_pending):` then push to ready queue.
- C++ has NO `broadcast_wakeup_pending` concept — gem5 drains the entire consumer chain in one `wakeDependents` call (no fanout cap). The `broadcast_wakeup_pending` overflow fallback is a CL-only addition (§3.5, §4.3).
- The reviewer cites the "gem5 spec" (the gem5 documentation, not C++) which says instructions are "held in the ready queue but gated from issue." But the gem5 spec describes gem5's behavior (no overflow fallback); the CL model's overflow fallback is a new mechanism.

**Validity:** Partially valid. The CL approach (gate enqueue) means the instruction isn't in the ready queue, so `iq_has_ready` (line 113: "`listOrder` non-empty") won't assert. The gem5 approach (gate issue) would keep the instruction in the queue but skip it during select.

The difference is functional for `iq_has_ready`: if an instruction has all src_ready but a `broadcast_wakeup_pending` bit set, the CL model says `iq_has_ready = 0` (no ready insts), while the gem5 approach would say `iq_has_ready = 1` (inst in queue, just not issue-eligible). This could affect IEW's dispatch throttling or other consumers of `iq_has_ready`.

**HW-friendliness:** The CL approach (not enqueueing) saves a ready-queue entry, which is good. But the `iq_has_ready` semantic difference is a real concern.

**Decision:** Internal fix. Two options:
1. (Preferred) Keep the enqueue gate (line 431) but change `iq_has_ready` (line 113) to also OR-in "any IQ entry with all `src_ready` set and `can_issue` set, regardless of `broadcast_wakeup_pending`." This preserves the ready-queue savings while making `iq_has_ready` reflect "almost ready" insts.
2. (Alternative) Move the `broadcast_wakeup_pending` check from enqueue (line 431) to the select loop (§4.4, after line 450). This matches the gem5 approach but wastes ready-queue entries.

Recommend option 1 (less area, preserves `iq_has_ready` semantics). Document the choice in §2.9 and §4.3.

---

### C13 (Minor): Dependency graph operations duplicated between §3.1 and §4.2

**Reviewer claim:** §3.1 prose and §4.2 pseudocode both describe dep graph operations. Redundant.

**Verification:** Confirmed — §3.1 (lines 130-148) describes operations in prose; §4.2 (lines 303-333) provides pseudocode.

**Validity:** Valid but minor. The reviewer themselves note: "the redundancy actually aids readability and is not worth restructuring."

**HW-friendliness:** N/A.

**Decision:** No fix. Reviewer's own assessment is that the redundancy aids readability.

---

### C14 (Minor): Multi-cycle squash blocks select for ALL threads

**Reviewer claim:** Line 443 `if any state_squashInProg: return` stalls select globally. Should be per-thread for SMT.

**Verification:**
- CL spec line 443: `if any state_squashInProg: return` — global stall.
- C++ `scheduleReadyInsts()` does NOT check `squashInProg` at all — gem5 processes squash within a single `tick()` and doesn't have a multi-cycle squash stall. The `state_squashInProg` concept is CL-only (for large IQs that need multi-cycle squash walk).
- The CL spec §4.9 line 625 and §5.2 say "select stalls for that thread" — but line 443 stalls ALL threads. This is an internal inconsistency.

**Validity:** Valid. The spec says "per-thread" in prose but implements "global" in code. For SMT, only the squashed thread should stall.

**HW-friendliness:** Per-thread gating is straightforward: check `state_squashInProg[inst.tid]` inside the select loop instead of a global early-exit.

**Decision:** Internal fix. Replace line 443's global early-exit with a per-instruction check inside the select loop:
```python
# Remove line 443: if any state_squashInProg: return
# Inside the loop, after peeking inst (line 450):
if state_squashInProg[inst.tid]: continue   # per-thread squash stall
```
This allows non-squashed threads to continue issuing. Update §5.2 to reflect per-thread stalling.

---

### C15 (Minor): SMT dynamic policy enforcement unspecified

**Reviewer claim:** §8 lists `smtIQPolicy`/`smtIQThreshold`, §3.8 defines `state_maxEntries[tid]`, but no spec for when/how it updates.

**Verification:**
- CL spec §8 line 898: `smtIQPolicy` (Dynamic/Partitioned/Threshold). §3.8 line 234: `state_maxEntries[tid]`.
- §7.4 line 868: reset values for each policy.
- C++ `IQUnit::resetEntries()` and `updateThreads()` handle policy updates. The Dynamic policy adjusts `maxEntries[tid]` based on per-thread demand.

**Validity:** Valid coverage gap. The spec doesn't specify the update trigger for Dynamic policy.

**HW-friendliness:** N/A (policy is a CL-level configuration concern).

**Decision:** Internal fix. Add a §3.8 note: "For the Dynamic policy, `state_maxEntries[tid]` is recomputed at the start of each `@update_ff` edge based on per-thread demand: threads with higher `state_count[tid]` and pending dispatch requests receive a larger share, subject to the constraint `sum(state_maxEntries[tid]) ≤ IQSize`. For Partitioned, `state_maxEntries[tid]` is fixed at reset (IQSize/numThreads). For Threshold, `state_maxEntries[tid] = IQSize × smtIQThreshold / 100` (fixed at reset). The Dynamic recomputation matches C++ `IQUnit` policy enforcement."

---

### C16 (Minor): update_listOrder() under-specified

**Reviewer claim:** `update_listOrder(op_class, seqnum)` is called at lines 433, 495, 503 but its behavior is not precisely specified.

**Verification:**
- CL spec §3.3 line 162: `state_listOrder : sorted list of {op_class, oldest_seqnum}`.
- C++ uses `addToOrderList()` (`inst_queue.hh:493`) and `moveToYoungerInst()` (`inst_queue.hh:499`, `inst_queue.cc:899,983`).
- The CL spec references `moveToYoungerInst` and `readyIt[]`/`queueOnList[]` in §3.3 but doesn't specify the `update_listOrder` function.

**Validity:** Valid. The function is called but not defined.

**HW-friendliness:** The listOrder maintenance is a standard age-ordered list operation.

**Decision:** Internal fix. Add a §3.3 sub-section defining `update_listOrder(op_class, seqnum?)`:
- On `push_oldest` (new inst to ready queue): if the queue was empty, insert `{op_class, seqnum}` into `listOrder` at the position maintaining oldest-first ordering (by `oldest_seqnum`); set `queueOnList[op_class] = 1`. If the queue was non-empty, no change (new inst is younger than existing head).
- On `pop_oldest` (issue/squash): if the queue is now empty, remove the entry from `listOrder`; set `queueOnList[op_class] = 0`. If non-empty, update `oldest_seqnum` to the new head's seqnum and re-sort (move to correct position, matching C++ `moveToYoungerInst`).

---

### C17 (Minor): Combinational FU allocation on critical path

**Reviewer claim:** Line 71 — same-cycle combinational FU allocation creates a long path: ready-queue-peek → FU-arbiter → issue-decide. Timing closure note needed.

**Verification:**
- CL spec §2.5 line 71: "FU allocation is combinational and same-cycle."
- §1.6 acknowledges the registered-select model splits wakeup from select, but select→FU→issue is still one combinational cone.
- C++ does FU allocation in `scheduleReadyInsts()` (same tick), but C++ isn't synthesizable.

**Validity:** Valid HW concern. The combinational path is real.

**HW-friendliness:** For high-frequency designs, FU allocation may need pipelining (request in N, response in N+1), adding 1 cycle to select→issue latency.

**Decision:** Internal documentation fix. Add a note to §2.5: "Timing closure: the combinational path `readyInsts.peek → listOrder.arbitrate → fu_pool.getUnit → issue.decide → execute.issue_req` may be too long for high-frequency targets. If timing closure fails, FU allocation can be pipelined (request in cycle N, response in N+1) by setting a future design parameter `IQ_FU_ALLOC_PIPELINED = true` (not yet defined); this adds 1 cycle to the Select→Execute latency (§5.3). The default model assumes combinational allocation."

---

## Cross-Block Conflicts (Flagged for Arbitration)

### Conflict 1: regScoreboard initialization (C6)

- **IQ spec** (§3.2 line 156, §7.4 line 857): init to 0 (all busy). **CORRECT per C++** (`inst_queue.cc:503-509`).
- **Parent spec** (`O3_Execution_Spec.md` §2.1 line 133): "Initialized from the main Scoreboard at dispatch time." **MISLEADING** — the IQ regScoreboard is NOT initialized from the main Scoreboard; it starts all-0 and converges.
- **Parent spec** (§2.7 line 201): "all bits are 1 (ready)." This is correct for the MAIN Scoreboard but creates apparent contradiction with the IQ shadow.

**Recommendation:** Update `O3_Execution_Spec.md` §2.1 to clarify the IQ regScoreboard init. Do NOT change the IQ spec (it is correct). The parent spec should say: "IQ-internal regScoreboard | A local shadow that tracks register readiness for scheduling. Initialized to all-busy (0) at reset; `iqii_src_ready[]` from Rename provides initial readiness at dispatch; converges to mirror the main Scoreboard as producers complete. The IQ does NOT read the main Scoreboard on the scheduling critical path."

**Arbitration needed because:** Changing the parent spec affects all child specs that reference §2.1/§2.7. The main agent should confirm this resolution is consistent across all blocks (Scoreboard, Rename, IQ).

### Conflict 2: fu_complete interface widening (C4)

- **Current IQ spec** (§2.6): `fu_complete(fu_idx, seqnum, free_fu)` — requires seqnum CAM lookup.
- **Proposed:** `fu_complete(fu_idx, iq_idx, free_fu)` — eliminates CAM, requires FUPool to latch `completionIqIdx` at allocation.
- **Cross-block impact:** The FUPool spec must document: (1) latching `iq_idx` at `getUnit` time, (2) returning it in `fu_complete`. This changes the IQ↔FUPool interface contract.

**Recommendation:** Adopt the `iq_idx` alternative. The IQ spec already documents it as the preferred realization (§3.7 line 226). The FUPool spec needs a corresponding update to document the `completionIqIdx` latch.

**Arbitration needed because:** This changes the interface contract between two blocks (IQ and FUPool). The main agent should confirm the FUPool spec can accommodate the `iq_idx` latch without conflicting with its own design.

---

## Summary Table

| ID | Severity | Validity | Type | Decision | Action |
|----|----------|----------|------|----------|--------|
| C1 | Minor | Valid | Doc | Internal | Add note on FUPool self-free responsibility in §2.5 |
| C2 | Critical→Doc | Valid | Doc | Internal | Add config-semantics note to §5.3 (ADR 0002 stands) |
| **C3** | **Critical** | **Real bug** | Correctness | **Internal fix** | **Gate line 504 push on `op_latency == 1`; fix line 215 comment** |
| C4 | Major | Valid | HW + Cross-block | **Arbitration** | Flag: widen `fu_complete` to carry `iq_idx` (IQ↔FUPool interface) |
| C5 | Major | Valid | Coverage | Internal | Add §2.11 replay CalleeIfcCL definitions |
| **C6** | Major | Valid | **Cross-block conflict** | **Arbitration** | **Flag: update parent spec §2.1 (IQ spec is correct per C++)** |
| C7 | Major | Valid | HW | Internal | Replace O(NumPhysRegs) scan with deferred-preg queue |
| **C8** | Major | **Real omission** | Correctness | **Internal fix** | **Add `no_capable_fu` flag in §4.4 and §3.5** |
| C9 | Minor | Partially valid | Coverage | Internal | Add interface-impact note to line 18 |
| C10 | Minor | Valid | Doc | Internal | Rewrite line 567 (blocked→retry splicing) |
| C11 | Minor | Not a real bug | Doc | Internal | Add comment explaining why assert holds |
| C12 | Minor | Partially valid | Correctness | Internal | Option 1: keep enqueue gate, fix `iq_has_ready` to OR-in almost-ready insts |
| C13 | Minor | Valid (no fix) | Conciseness | No action | Reviewer says redundancy aids readability |
| C14 | Minor | Valid | Correctness (SMT) | Internal | Per-thread squash stall in select loop |
| C15 | Minor | Valid | Coverage | Internal | Add SMT policy update spec to §3.8 |
| C16 | Minor | Valid | Doc | Internal | Define `update_listOrder()` semantics in §3.3 |
| C17 | Minor | Valid | HW | Internal | Add timing-closure note to §2.5 |

**Totals:** 17 issues — 1 real bug (C3), 1 real omission (C8), 2 cross-block arbitrations (C4, C6), 1 ADR-adjacent doc (C2, ADR stands), 12 internal fixes, 1 no-action (C13).

**No issue reverses ADR 0002.** No issue requires reversing the round-1 updates (isAlwaysReady skip, N+opLatency, freeUnitOnCompletion drop, if/elif fix, deferred-wakeup resume).

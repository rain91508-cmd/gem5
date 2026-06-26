# IQ CL Block Spec — Review

**Reviewer:** AI Code Reviewer
**Date:** 2025-04-25
**Files reviewed:**
- CL spec: `src/cpu/pyo3/docs/block_spec_cl/IQ_Block_Spec.md`
- gem5 spec: `src/cpu/pyo3/docs/block_spec_gem5/IQ_Block_Spec.md`
- Upper-level spec: `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
- C++ source: `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`

---

## Executive Summary

The IQ CL block spec is a thorough and well-structured specification that correctly captures the majority of gem5's IQ functionality with a hardware-friendly registered-select timing model. It provides clear data structure definitions, phase ordering, and timing tables. However, several correctness issues exist in FU lifecycle management and latency modeling, one significant consistency mismatch with the upper-level spec on regScoreboard initialization, and a few missing interface methods that exist in gem5.

---

## Issue Summary Table

| ID | Severity | Category | Section | Line(s) | Description |
|----|----------|----------|---------|---------|-------------|
| C1 | ~~Critical~~ **Minor (doc)** | Correctness | §2.5 | 79, 507–508 | C3 FU-free deviation (FUPool self-frees non-pipelined) is internally consistent but should document FUPool's new responsibility to track pipelined-ness for self-free |
| C2 | **Critical** | Correctness | §5.3 | 707 | FU completion latency off by 1 cycle (`N + opLatency` vs gem5's `N + opLatency - 1`); deviation acknowledged but configuration semantics unclear |
| C3 | **Critical** | Correctness | §4.4, §4.5 | 504, 525 | Duplicate push to `state_instsToExecute`: line 504 pushes ALL issued instructions (including multi-cycle) at issue commit, while gem5 pushes multi-cycle only at completion; line 525 also pushes at completion |
| C4 | **Major** | Correctness | §2.6, §3.7 | 87, 220–226 | `fu_complete` uses seqnum CAM lookup instead of carrying `iq_idx`; CAM is unnecessary and wastes area; seqnum stale after squash/entry-recycle is safe but suboptimal |
| C5 | **Major** | Coverage | §2, §4.7 | — | Missing CalleeIfcCL definitions for memory replay methods: `rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`, `cacheUnblocked`, `translationCompleted` |
| C6 | **Major** | Consistency | §3.2, §7.4 | 156, 857 | regScoreboard initialized to `0` (all busy) contradicts O3_Execution_Spec §2.7 which says "Initial state: all bits are `1` (ready)" and §2.1 which says "Initialized from the main Scoreboard" |
| C7 | **Major** | Hardware | §4.3 | 349–366 | Deferred-wakeup resume iterates ALL `NumPhysRegs` every cycle (O(NumPhysRegs) scan); should use a deferred-preg queue/CAM since deferred wakeup is rare |
| C8 | **Major** | Correctness | §4.4 | 461–462, 504 | `NoCapableFU` instructions set `op_latency=1` but missing `setNoCapableFU()` flag on the instruction for Commit-time fault detection; single-cycle path correct but fault detection missing |
| C9 | **Minor** | Coverage | §1 | 18 | SVE pinned registers declared "out of scope" but interface/state impact not analyzed for future extension |
| C10 | **Minor** | Correctness | §4.7 | 567 | Replay drain description says "blockedMemInsts/retryMemInsts" but blocked insts move to retry via `cacheUnblocked()` first; should clarify blocked→retry splicing |
| C11 | **Minor** | Correctness | §4.9 | 617–621 | Squash clears producer head without freeing consumer chain nodes; fixed-size consumer pool leaks entries when producer squashed with pending/waiting consumers (gem5 uses dynamic allocation so no leak) |
| C12 | **Minor** | Consistency | §4.3 | 431 | `addIfReady` gates enqueue on `!any(broadcast_wakeup_pending)`; gem5 spec gates **issue** not enqueue, which affects `iq_has_ready` visibility |
| C13 | **Minor** | Conciseness | §3.1, §4.2 | 148, 303–333 | Dependency graph operations partially duplicated between §3.1 prose and §4.2 pseudocode |
| C14 | **Minor** | Hardware | §4.4 | 443 | Multi-cycle squash stall gates select globally (`any state_squashInProg`); should be per-thread for correct SMT behavior |
| C15 | **Minor** | Coverage | §3.8, §8 | 234, 898 | SMT dynamic policy enforcement (when/how `state_maxEntries[tid]` updates) not specified |
| C16 | **Minor** | Correctness | §3.3, §4.4 | 162, 433 | `update_listOrder()` function called but behavior not precisely specified (add/remove/reposition semantics) |
| C17 | **Minor** | Hardware | §2.5 | 71 | Same-cycle combinational FU allocation creates long path: ready-queue-peek → FU-arbiter → issue-decide; timing closure note needed |

---

## 1. Coverage Analysis

### 1.1 Well-Covered Items

The CL spec correctly covers the following gem5 functionality:
- Basic instruction insertion (normal / non-spec / barrier) — §4.1
- Dependency graph producer/consumer operations (`addToDependents`, `addToProducers`) — §4.2
- Register wakeup with fanout limiting and deferred wakeup — §4.3
- Age-based select with global `listOrder` arbitration — §4.4
- Non-speculative release via `scheduleNonSpec` — §4.6
- Four memory replay paths (reschedule, replay, retry, block, defer) described at a high level — §4.7
- Commit notification freeing `instList` entries — §4.8
- Squash handling with multi-cycle walk, dependency edge removal — §4.9
- `recordProducer` for NOPs that bypass IQ — §2.1, §4.1
- Consumer pool overflow with broadcast-wakeup fallback — §3.1, §4.3
- Double-produce fatal error detection — §3.1
- Registered-select timing model with explicit `@update_ff` / `@update_once` split — §1.6, §5
- Drain detection logic — §7.3
- MemDepUnit sub-component instantiation — §3.9

### 1.2 Missing Items

**C5 (Major): Memory replay CalleeIfcCL method signatures missing.**
Section 4.7 (lines 555–567) describes five replay entry points (`rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`) and two completion triggers (`cacheUnblocked`, `translationCompleted`), but **none** of these are defined in the Interfaces section (§2). Section 2 defines interfaces for Dispatch, Writeback, MDU wakeup, Execute, FUPool, Commit, and Backward Bus, but omits the Execute/LSU → IQ replay methods. Compare to gem5 C++:

```cpp
// inst_queue.hh public methods:
void rescheduleMemInst(const DynInstPtr &inst);
void replayMemInst(const DynInstPtr &inst);
void blockMemInst(const DynInstPtr &inst);
void unblockMemInsts();
void retryMemInst(const DynInstPtr &inst);
void deferMemInst(const DynInstPtr &inst);
void translationCompleted(const DynInstPtr &inst);
void cacheUnblocked();
```

These are all public CalleeIfcCL methods that Execute/LSU call into the IQ. Their absence from §2 means implementors won't know the method signatures, buffering strategy (`pending_*` vs combinational), or rdy() semantics.

**C9 (Minor): SVE pinned register handling declared out-of-scope without interface impact analysis.**
Line 18 states ARM SVE pinned registers are out of scope. This is reasonable for a RISC-V target, but the spec should note:
1. Whether `wakeDependents` CalleeIfcCL interface must change when adding SVE (additional args? or is `decrNumPinnedWritesToComplete` handled inside IQ?)
2. Whether the `numPinnedWritesToComplete` counter adds state to `state_dependGraph[]` or to `state_iq_entry[]`

The gem5 spec §2.4 (b) explicitly documents pinned-register decrement in `wakeDependents` as part of the standard wakeup flow (`inst_queue.cc:1127-1135`).

**C15 (Minor): SMT dynamic policy enforcement unspecified.**
Section 8 (line 898) lists `smtIQPolicy` and `smtIQThreshold` as design parameters, and §3.8 (line 234) defines `state_maxEntries[tid]`, but there is **no specification** of:
1. When/how `state_maxEntries[tid]` is updated for the Dynamic policy
2. Whether Threshold policy is evaluated every cycle or on insert/squash events
3. How Partitioned policy initial caps are enforced (static vs dynamic)

Compare to gem5 C++ which updates per-thread resource counts in `schedIcountEvent()` / `updateThreads()`. For a CL model targeting SMT, the policy update trigger must be specified.

**Missing statistics interface (informational, not a bug):** gem5 maintains extensive IQ statistics (`instsAdded`, `nonSpecInstsAdded`, `instsIssued`, `squashedInstsIssued`, `statFuBusy`, etc.). The CL spec doesn't mention statistics — this is acceptable for a CL model focused on functional correctness, but a note should indicate that statistics are out of scope.

**Missing `isDrained()` method signature (informational):** §7.3 defines drain detection conditions but doesn't define the interface method that the CPU would call to query drain state. This is a minor omission.

---

## 2. Correctness Analysis

### 2.1 Critical Issues

**C1 (Minor/Documentation): C3 FU-free deviation shifts responsibility to FUPool.**

The CL spec §2.5 line 79 explicitly states a deliberate HW adaptation: "The FUPool self-clears `unitBusy` for non-pipelined FUs on completion; the IQ does not call any FU-free method on the completion path." This deviates from gem5 C++ where the IQ calls `freeUnitNextCycle` in both free paths:
- Issue time (line 943–944): for single-cycle ops (op_latency=1) and pipelined multi-cycle ops
- Completion time (line 833–836): for non-pipelined multi-cycle ops

After case analysis of lines 457–477, the CL spec's logic is **internally consistent** with its stated C3 model:

| Case | op_latency | pipelined | freeUnitNextCycle called? | wbOutstanding++? | FUPool self-free? |
|------|-----------|-----------|--------------------------|-------------------|-------------------|
| Single-cycle non-pipelined | 1 | false | YES (line 476: `op_latency==1`) | NO | N/A (already freed) |
| Multi-cycle pipelined | >1 | true | YES (line 476: `pipelined`) | YES | NO (IQ freed it) |
| Multi-cycle non-pipelined | >1 | false | NO (C3 model) | YES | YES (§2.6 line 87: `free_fu=1`) |
| NoNeedFU | 1 | false | NO (`fu_idx=-1`) | NO | N/A |
| NoCapableFU | 1 | false | NO (`fu_idx=-1`) | NO | N/A |

The logic correctly handles all five cases. The documentation concern is that the spec should note the FUPool now needs to track:
1. Which FUs are non-pipelined (to know to self-free on completion)
2. The latency counter (to know when completion occurs)
3. This creates a cross-block dependency where the FUPool must duplicate latency/pipelined knowledge that was previously owned by the IQ

**C2 (Critical): FU completion latency off by one cycle.**

Line 707 states:
> FU completion (multi-cycle) | `op_latency` cycles | FUPool fires `fu_complete` at `N + opLatency` (registered down-counter; ADR 0002). 1-cycle shift from gem5's `N + opLatency - 1` is a deliberate CL adaptation.

This is actually **acknowledged** as a deliberate adaptation in the spec itself! The spec states it deviates 1 cycle from gem5. However, this has downstream consequences that are NOT addressed:

1. The latency table in §5.3 line 707 creates a 1-cycle mismatch with gem5 for all back-to-back dependent chains. While this is acceptable for a CL model (stated trade-off), the spec should note whether `op_latency` values in the configuration should be adjusted (e.g., use gem5's `op_latency - 1` in the CL model to match gem5-visible timing).
2. The wakeup→issue latency claim on line 648 ("Back-to-back dependent issue therefore takes 2 cycles per hop") doesn't account for FU latency. With the +1 shift, a dependent instruction's operands are available at `N + opLatency` (CL) instead of `N + opLatency - 1` (gem5), meaning all dependent chains see +1 cycle per producer.

**Verdict:** Acknowledged deviation but insufficiently documented — it should state whether configuration `op_latency` values are gem5-native or CL-shifted.

### 2.2 Major Issues

**C3 (Major): Duplicate push to `instsToExecute` at completion.**

Lines 524–526 in `up_apply_completions`:
```python
inst.executed = 1; inst.can_commit = 1
state_instsToExecute.push(inst)             # <-- pushes to instsToExecute
state_wbOutstanding -= 1
```

But `instsToExecute` is the queue of instructions waiting to go to Execute (line 215: "issued, pending Execute"). At FU completion, the instruction has ALREADY executed — it should be going to Writeback, not back to Execute.

Looking at gem5 C++ `inst_queue.cc:838–842`:
```cpp
issueToExecuteQueue->access(-1)->size++;
instsToExecute.push_back(inst);
```

Wait — in gem5, `instsToExecute` is the queue that feeds the **Execute stage's issue-to-execute handshake**. But FU completion happens AFTER execution. Let me re-read...

In gem5's model: `scheduleReadyInsts()` pushes to `instsToExecute` (line 939), which Execute reads from. For multi-cycle ops, `FUCompletion::process()` calls `processFUCompletion()` which pushes to `instsToExecute` (line 842). But this push is for the **writeback/forwarding path**, not re-execution. The `instsToExecute` queue feeds the writeback path in gem5 — it's the queue of instructions that have finished execution and are ready for writeback processing.

Wait, let me look at the CL spec's definition. Line 215:
> `state_instsToExecute : deque<DynInstPtr> # issued, pending Execute`

This defines `instsToExecute` as "issued, pending Execute" — i.e., waiting to be executed. But in `up_commit_issue` (line 504):
> `state_instsToExecute.push(inst) # tracked for drain detection`

And in `up_apply_completions` (line 525):
> `state_instsToExecute.push(inst) # forward to Writeback`

There are **two pushes** to the same queue:
1. At issue commit (line 504): after instruction is selected and issued
2. At FU completion (line 525): after multi-cycle FU completes

But the queue is defined as "issued, pending Execute" (line 215). If it serves as both the issue-tracking queue AND the writeback-forward queue, then instructions are pushed twice. Line 525 comment says "forward to Writeback" but line 215 says "pending Execute". This is a **semantic conflict** in the spec.

Compare to gem5 C++:
- At issue (line 939): `instsToExecute.push_back(inst)` — for single-cycle ops, goes directly to writeback processing this cycle
- At FU completion (line 842): `instsToExecute.push_back(inst)` — for multi-cycle ops, added to queue after completion

Wait — in gem5, single-cycle ops are pushed to `instsToExecute` in `scheduleReadyInsts()`, and multi-cycle ops are pushed in `processFUCompletion()`. This is correct because multi-cycle ops bypass the immediate writeback and come back later. But **in the CL spec's `up_commit_issue` (line 489–512)**, ALL issued instructions (both single-cycle AND multi-cycle) are pushed to `state_instsToExecute` at line 504:

```python
# in up_commit_issue:
state_instsToExecute.push(inst)            # tracked for drain detection
if d.op_latency > 1:
    state_wbOutstanding += 1
```

So single-cycle ops: pushed at issue commit (correct, goes to Writeback next step).
Multi-cycle ops: pushed at issue commit AND at completion (lines 504 AND 525) — **DUPLICATE**.

The C++ code pushes multi-cycle ops ONLY at completion (via `FUCompletion::process()` → `processFUCompletion()`), NOT at issue time (line 954–972 schedules the event but does NOT push to `instsToExecute` at that point). The push at line 939 for single-cycle ops is in the `op_latency == 1` branch only.

**Fix:** Line 504 should only push to `state_instsToExecute` when `d.op_latency == 1`. For multi-cycle ops, the push should only occur at completion (line 525). The comment "tracked for drain detection" is wrong — drain detection uses `state_wbOutstanding` for multi-cycle ops.

Actually wait, let me re-read the C++ code more carefully:

Lines 937–972:
```cpp
if (op_latency == Cycles(1)) {
    i2e_info->size++;
    instsToExecute.push_back(issuing_inst);       // <-- push for single-cycle
    if (idx >= 0)
        fu_pool->freeUnitNextCycle(idx);
    if (idx == FUPool::NoCapableFU)
        issuing_inst->setNoCapableFU();
} else {
    // multi-cycle
    ++wbOutstanding;
    auto execution = new FUCompletion(...);       // schedule completion event
    cpu->schedule(execution, ...);
    if (!pipelined) {
        execution->setFreeFU();
    } else {
        fu_pool->freeUnitNextCycle(idx);
    }
}
```

So C++ pushes to `instsToExecute` ONLY for `op_latency == 1`. Multi-cycle ops are pushed at completion time (line 842). The CL spec incorrectly pushes ALL issued instructions at line 504, including multi-cycle ones, causing duplicates.

**C4 (Major): fu_complete uses seqnum lookup — should carry iq_idx to avoid CAM.**

Line 520: `inst = lookup_inst_by_seqnum(c.seqnum)` — uses the seqnum CAM (§3.7) to find the instruction. But §3.7 line 226 already notes this is a CL-introduced CAM: "gem5 C++ avoids this CAM by carrying `DynInstPtr` directly... The CL spec's seqnum-keyed interfaces introduced the lookup."

The issue is that `fu_complete` arrives from FUPool, and the FUPool knows which `fu_idx` completed. If the IQ latches `completionIqIdx` at FU allocation time (as suggested in line 226 as an alternative), the FUPool can return `iq_idx` in its completion message, avoiding the CAM entirely. This is more than an optimization — for multi-cycle FUs, an instruction can be squashed after issue but before completion, and its IQ entry may be reallocated to a new instruction with a different seqnum. In that case, seqnum lookup would fail (since the CAM entry was cleared at squash), which is handled by the `if inst.squashed: drop` check. But if the entry was reallocated, the seqnum could match a **different** instruction (new instruction at same iq_idx with different seqnum — wait no, seqnum is globally unique, so the CAM wouldn't match). Actually seqnum is globally unique and monotonically increasing, so stale seqnum lookups after squash correctly fail. This is safe but uses a CAM needlessly.

The bigger correctness concern is not the CAM itself (§3.7 acknowledges it) but the fact that the `fu_complete` interface (§2.6) defines `free_fu` as an informational bit, but doesn't carry `iq_idx`. If the CAM is to be avoided (as §3.7 suggests is possible), the interface should include `iq_idx`.

**C8 (Major): NoCapableFU missing `setNoCapableFU()` flag for Commit fault detection.**

Line 461–462:
```python
if resp.no_capable:
    fu_idx = -1; op_latency = 1; pipelined = False
```

Setting `op_latency = 1` routes the instruction through the single-cycle path (no wbOutstanding++, no fu_complete expected). With `fu_idx = -1`, line 476 correctly skips `freeUnitNextCycle` (since `fu_idx >= 0` is false). This matches C++ behavior for the FU lifecycle.

However, the C++ code at line 952–953 calls `issuing_inst->setNoCapableFU()` to mark the instruction as having no capable FU. The CL spec does NOT set any equivalent flag on the instruction. This flag is needed because:
1. A `NoCapableFU` instruction on the correct path (not squashed) is a fatal error (unsupported instruction reaching commit)
2. Commit needs to detect this condition and panic/fault appropriately
3. Without this flag, a `NoCapableFU` instruction would flow through writeback and commit normally, silently executing as a NOP (since no FU was allocated, no result is written to the register file) — which is architecturally incorrect

Additionally, for `NoCapableFU` with `op_latency = 1`, the instruction is pushed to `state_instsToExecute` at line 504 (since the single-cycle path pushes it), which means it flows to Execute. But with no FU allocated and no execution performed, what value is written back? The C++ model handles this by having Execute detect `NoCapableFU` and treat it as a fault-pending instruction. The CL spec should specify how Execute handles `fu_idx = -1` instructions.

### 2.3 Minor Issues

**C10 (Minor): Replay list drain ordering is incomplete.**

Line 567 states:
> `@update_ff` always drains `deferredMemInsts` then `blockedMemInsts`/`retryMemInsts` (checking `isSquashed`) before the next cycle's select.

But in gem5 C++ `scheduleReadyInsts()` (lines 857–864):
```cpp
while ((mem_inst = getDeferredMemInstToExecute())) {
    addReadyMemInst(mem_inst);
}
while ((mem_inst = getBlockedMemInstToExecute())) {
    addReadyMemInst(mem_inst);
}
```

The C++ code drains `deferredMemInsts` (via `translationCompleted()`) and `blockedMemInsts` (via `cacheUnblocked()` which moves them to `retryMemInsts`). The `retryMemInsts` queue is populated by `retryMemInst()` and `cacheUnblocked()` (which splices blocked → retry), but the main `scheduleReadyInsts()` loop does NOT explicitly drain `retryMemInsts` at the top — let me check:

Actually, let me check the C++ code for `getDeferredMemInstToExecute` and `getBlockedMemInstToExecute`:
- `getDeferredMemInstToExecute()` checks `translationCompleted()` and returns the deferred inst if translation done
- `getBlockedMemInstToExecute()` returns from `retryMemInsts` (line 1215–1222), which is populated by `cacheUnblocked()` moving blocked→retry

So C++ drains deferred (via translationCompleted predicate) then retry (which includes unblocked). The CL spec mentions draining "deferred then blocked/retry" but `blockedMemInsts` is only drained via `cacheUnblocked()` moving them to retry first — blocked entries are NOT directly added to ready. The CL spec line 564 says "On `cacheUnblocked()`, splice all to `state_retryMemInsts`", which is correct, but line 567 should clarify that blocked insts are drained through the retry queue, not directly.

**C11 (Minor): Squash asserts consumer_head == INVALID for dest regs — too strict.**

Line 619:
```python
assert state_dependGraph[d].consumer_head == INVALID
```

This asserts that when a squashed instruction's dest reg producer entry is cleared, there are no consumers linked. But consider: if a younger instruction (seqnum > squash point) depends on this squashed instruction's dest reg, that younger instruction is ALSO being squashed (since we walk tail→head and squash all younger insts). However, the removal of consumer edges happens in Path A/B (line 604–609) BEFORE the producer head is cleared (line 617–621). Wait, looking at the loop structure:

Lines 597–623: For each inst from tail→head:
1. If Path A/B: remove consumer edges (lines 604–609)
2. If Path C: remove from nonSpecInsts (lines 613–615)
3. All paths: clear producer heads for dest regs (lines 617–621)

So when processing a squashed instruction, Path A/B removes its consumer edges from OTHER producers' chains (its source dependencies). But the consumer edges linked TO this instruction's dest regs are from OTHER (younger) instructions. Since we walk tail→head (youngest first), when we process the squashed producer, we haven't yet processed its younger consumers. Wait no — if the producer is younger, it's closer to the tail. If producer is at seqnum X and consumer at seqnum Y > X (younger), then consumer is closer to tail and processed first. When we process the consumer (Y > X > squash point), Path A/B removes its consumer edge (linking TO producer X's dest reg). Then when we process producer X, its consumer_head SHOULD be INVALID (consumer Y was already removed).

But wait, what about NON-speculative instructions? Non-spec instructions (Path C) do NOT have consumer edges (line 288: "skip addToDependents"), so they're never in any producer's consumer chain. For normal instructions (Path A/B), the consumer is always younger than the producer (since seqnum is program order), so tail→head walk processes consumers before producers, meaning edges are removed before clearing producer heads.

The assert MIGHT be correct, but it's dangerous because:
1. Consumer pool overflow (broadcast_wakeup_pending path) force-sets src_ready WITHOUT adding a consumer edge, so a consumer might not be in the chain
2. `addToDependents` can skip edge insertion if `src_ready[i]` was already set (line 307) or `regScoreboard` showed ready (line 308)

Actually, the assert checks that `consumer_head == INVALID` when clearing the producer. If a consumer was never linked (because it was ready at dispatch or overflow fallback), then consumer_head IS INVALID (or was already drained by wakeups). So the assert should hold. However, the issue is that wakeDependents could have partially drained the chain (wakeup_pending set), leaving consumer_head != INVALID but producer_valid still set. In that case, when squash clears producer_valid (line 620), the consumer chain is NOT empty. The CL spec does clear `wakeup_pending` at line 621, but doesn't clear the consumer chain nodes. This leaks consumer pool entries. The gem5 C++ `doSquash` calls `dependGraph.clearInst(dest_reg)` which clears the head but doesn't walk/free the consumer chain — gem5 also "leaks" these in the sense that DynInstPtr references are cleared but pool entries aren't freed, because in gem5 the pool is dynamically allocated. In the CL model with a fixed-size consumer pool, these leaked entries would eventually exhaust the pool.

**The real bug:** When a producer is squashed with a non-empty consumer chain (either because wakeup was deferred, or because some consumers were never woken), the consumer pool nodes are NOT freed. Lines 617–621 clear `producer_valid` and `wakeup_pending` but don't walk the consumer chain to free nodes back to the free list. Gem5 doesn't need to do this because it uses dynamic allocation (the DynInstPtr reference is cleared and the node is garbage collected when the instruction is deleted). But with a fixed-size pool (§3.1), the CL model must explicitly free these nodes.

**C12 (Minor): broadcast_wakeup_pending check gates enqueue but should gate issue.**

Line 431:
```python
if all(e.src_ready[0..num_srcs-1]) and not any(e.broadcast_wakeup_pending):
    state_readyInsts[e.op_class].push_oldest(e)
```

This prevents instructions with `broadcast_wakeup_pending` bits from entering the ready queue. The gem5 spec §2.2 (line 153–154) states: "the instruction is held in the ready queue but gated from issue." And §2.5 (line 322 of gem5 spec) lists `!any(broadcast_wakeup_pending)` as an **issue eligibility gate**, not an enqueue gate. The difference is:
- CL model: instruction NOT in ready queue until all pending bits clear
- gem5: instruction IS in ready queue but skipped during select

The functional outcome is the same (instruction doesn't issue early), but the CL model's approach means the instruction isn't visible in `listOrder` for age tracking, and `iq_has_ready` (line 113) won't be asserted even though the instruction is "almost ready." This is a minor correctness issue that affects the `iq_has_ready` backward bus signal but doesn't cause functional deadlock.

---

## 3. Consistency Analysis

### 3.1 Internal Consistency

The spec is largely internally consistent. Data structure definitions in §3 match their usage in §4 pseudocode. The phase ordering in §5.2 matches the `@update_ff`/`@update_once` split described in §1.6.

**Inconsistency found:**

**C16 (Minor): listOrder maintenance is under-specified.**

Line 162 defines `state_listOrder` as "sorted list of {op_class, oldest_seqnum}". Lines 433, 495, 503 call `update_listOrder(op_class, seqnum)`. But the spec doesn't specify WHEN `listOrder` is updated relative to queue operations. For example:
- When `addIfReady` pushes to a ready queue (line 432), if the queue was empty, `listOrder` needs a new entry; if non-empty, the oldest_seqnum doesn't change (since new instructions are younger than queue head).
- When `pop_oldest()` occurs (lines 494, 502), if the queue becomes empty, the entry must be removed from `listOrder`; if not, the oldest_seqnum updates to the new head.
- When deferred wakeup adds consumers in bulk (§4.3), multiple op_classes may receive new ready instructions, potentially all younger than existing heads — `listOrder` structure may not change, but if the queue was empty, a new entry is needed.

The pseudocode calls `update_listOrder` at these points but doesn't define the function's behavior precisely. The gem5 C++ uses `moveToYoungerInst()` (line 899, 983) and iterator management (`readyIt[]`, `queueOnList[]`) which the CL spec §3.3 mentions but doesn't fully specify.

### 3.2 Consistency with O3_Execution_Spec.md

**C6 (Major): regScoreboard initialization contradicts upper-level spec.**

CL spec §3.2 line 156:
> Initialized to `0` (all busy) at reset.

CL spec §7.4 line 857:
> `state_regScoreboard[*]` | 0 (all busy)

But O3_Execution_Spec §2.7 line 201:
> Initial state: all bits are `1` (ready). Free registers are always ready.

And O3_Execution_Spec §2.1 line 133:
> **IQ-internal regScoreboard** | A local shadow copy of the main Scoreboard... Initialized from the main Scoreboard at dispatch time; updated by writeback events.

These are contradictory. The main Scoreboard initializes to all 1s (ready) because free registers are ready. The IQ-internal regScoreboard initializing to all 0s (busy) is "conservative" as explained in CL spec line 156, but this contradicts the upper-level spec which says it's a "shadow copy" initialized from the main Scoreboard.

The CL spec's approach (all 0s, relying on `iqii_src_ready[]` from Rename) is actually functionally correct and is well-explained in gem5 spec §2.3 (lines 227–229): "The `iqii_src_ready[i]` bits from Rename are authoritative during warm-up; `regScoreboard` converges as producers complete." But calling it a "shadow copy... Initialized from the main Scoreboard" in the upper-level spec is misleading. The CL spec should either:
1. Align with O3 spec by initializing regScoreboard from the main Scoreboard state (all 1s for free regs), or
2. Add a note to the upper-level spec that the IQ regScoreboard starts conservative (all 0s) and converges, rather than being an initialized shadow copy.

The functional correctness of the all-0s approach is confirmed by gem5 C++ (`inst_queue.cc:503–509` comment: "the instruction should have been correctly told if those registers are ready in rename"), but the documentation contradicts the parent spec's description.

**Other consistency checks:**

- IQ's position in the block hierarchy (§1) matches O3 spec §1.2 ✓
- Phased execution model (§5.1) matches O3 spec §3.3.1 ✓
- IQ-MemDepUnit interaction (§2.3, §4.7) matches O3 spec §2.7 ✓
- Issue eligibility gates in §4.4 line 455 (`bc_serialize_after_active`) match O3 spec §3.3 line 251 ✓
- `bc_serialize_after_active` defined in §2.8 line 104 and used in §4.4 line 455 ✓

---

## 4. Hardware-Friendliness Analysis

### 4.1 Strengths

1. **Registered-select model (§1.6, §5.1):** Clear separation between `@update_ff` (state commit) and `@update_once` (combinational select/issue). All interface calls go from `@update_once`; no interface calls in `@update_ff`. This is synthesizable and matches standard RTL pipeline design.

2. **Explicit state elements (§3):** All `state_*` variables are clearly marked. `pending_*` buffers for CalleeIfcCL inputs avoid combinational loops through cross-block method calls.

3. **No combinational loops:** The phase ordering constraints (§5.2 lines 682–694) ensure `M(callee) < U(select)` and `U(select) < M(caller)`, breaking all potential loops through CL interfaces.

4. **Dependency graph maps to hardware (§3.1):** Producer SRAM + consumer pool linked list is explicitly called out as the HW realization (as opposed to a CAM-based approach). SRAM port analysis is provided.

5. **Per-op-class ready queues with age arbiter (§3.3):** The deque+listOrder structure maps to age-ordered priority encoders with a global comparator tree — standard and feasible.

6. **Wakeup fanout limiting (§4.3 lines 379–397):** `IQ_MAX_WAKEUP_FANOUT` caps per-cycle wakeup work, preventing combinational explosion from a producer with many consumers.

7. **Broadcast-wakeup power gating (§4.3 line 401):** The `any(...)` OR-reduction gates the O(IQSize) scan, ensuring zero power when no overflow exists.

8. **Multi-cycle squash (§4.9, §5.3):** Explicit `SquashWidth` parameter and `state_squashInProg` stall mechanism handle large IQs.

9. **Design parameters for area/performance tradeoffs (§8):** Good parameterization (`IQ_SELECT_ARCHITECTURE`, `IQ_CAM_PARTITION`, `IQ_BROADCAST_WAKEUP_SCAN_CYCLES`, `IQ_UPDATE_FF_STAGES`).

### 4.2 Issues

**C7 (Major): Deferred-wakeup resume iterates ALL NumPhysRegs.**

Lines 349–366:
```python
for preg in 0..NumPhysRegs-1:
    if not state_dependGraph[preg].wakeup_pending: continue
    # resume draining...
```

This loop iterates over ALL physical registers every cycle to check for deferred wakeups. With `NumPhysRegs` typically 128–512, this is an O(NumPhysRegs) combinational scan (or state machine in the multi-cycle case) every single cycle. This is **not** hardware-friendly for the common case where no deferred wakeup exists.

The fix is to maintain a small "deferred wakeup pending" bitmask or a small CAM/queue of preg indices that have `wakeup_pending` set. Since deferred wakeup is rare (requires consumer chain longer than `IQ_MAX_WAKEUP_FANOUT`), a queue of deferred pregs (depth ~IssueWidth) would be sufficient and would avoid the full NumPhysRegs scan.

**C14 (Minor): Multi-cycle squash blocks select for ALL threads.**

Line 443:
```python
if any state_squashInProg: return
```

This stalls select globally for any thread's squash. In SMT, only the squashed thread should be stalled — other threads' instructions should continue issuing. The `state_squashInProg[tid]` is per-thread, but the gate checks all threads. This should be a per-instruction gate in the select loop (check `state_squashInProg[inst.tid]`) rather than a global early-exit.

**C17 (Minor): Combinational FU allocation on critical path.**

Line 71 states FU allocation is "combinational and same-cycle" through `CallerIfcCL`. This creates a path:
`readyInsts peek → listOrder arbitrate → fu_pool.getUnit() (FUPool arbiter) → issue decision → freeUnitNextCycle → execute.issue_req`

This is a long combinational path. The spec acknowledges this (§1.6) and the registered-select model already splits wakeup from select, but the select→FU→issue path is still one combinational cone. For high-frequency designs, FU allocation may need to be pipelined (request in cycle N, response in cycle N+1), which would add 1 cycle to the select→issue latency. The spec should note this as a potential timing closure consideration.

---

## 5. Conciseness Analysis

### 5.1 Strengths

- No change history or legacy function descriptions.
- No dead code paths; each described function is part of the active CL model.
- Clear separation of concerns (interfaces → data structures → functionalities → timing → data flows → FSM → parameters).
- Issues/ADRs are referenced inline (e.g., "[Issue 20]", "[C3, ADR-adjacent]") rather than cluttering with full discussion.

### 5.2 Issues

**C13 (Minor): Dependency graph operations partially duplicated.**

Section 3.1 (lines 130–148) describes all operations (`setInst`, `clearInst`, `insert`, `pop`, `remove`) in prose with the double-produce invariant. Section 4.2 (lines 303–333) then provides full pseudocode for `addToDependents` and `addToProducers` which re-explains the same operations. While §3.1 gives the data structure view and §4.2 gives the algorithmic view, there is some redundancy in the operation descriptions. This is a minor conciseness issue — the redundancy actually aids readability and is not worth restructuring.

**Informational: Issue references are good but sometimes too dense.**

Some sections have multiple inline issue references (e.g., §2.5 has [C3, ADR-adjacent], [Issue 26]; §3.5 has [Issue 25], [Issue 22]; §4.3 has [Issue 24], [Issue 16]; §5.2 has [Issue 21]). While these document design decisions, they occasionally disrupt flow. This is acceptable for a working specification.

---

## 6. Positive Highlights

1. **Exceptional timing clarity:** §5 provides pipeline stage diagrams, latency tables, and phase ordering constraints — this is above-average for hardware specs.
2. **Explicit deviation documentation:** The C3 FU-free deviation (line 79) and the 1-cycle latency shift (line 707) are explicitly called out as deliberate CL adaptations, not accidental mismatches.
3. **Hardware realization notes:** §3.1 (SRAM port analysis), §3.3 (comparator tree depth), §3.6 (doubly-linked list O(1) erase), and §3.7 (CAM vs widen-interface tradeoff) demonstrate hardware thinking throughout.
4. **Registered-select model well-motivated:** The rationale for splitting wakeup and select across cycles (§1.6, §650) clearly explains both the recommended model and the same-cycle alternative.
5. **Consumer pool overflow handling (§3.1, §4.3):** The broadcast-wakeup fallback with power gating, parameterized scan cycles, and sizing guidance is thorough and practical.

---

## 7. Recommended Fixes (Priority Order)

1. **C3 (Critical):** Fix `up_commit_issue` to only push to `state_instsToExecute` for single-cycle ops (`op_latency == 1`), not for multi-cycle ops (which are pushed at completion in `up_apply_completions`). This eliminates the duplicate push bug.

2. **C2 (Critical):** Clarify whether `op_latency` configuration values should be gem5-native (using `op_latency - 1` cycles to match gem5's `N + opLatency - 1`) or CL-shifted (using `op_latency` cycles per the current spec). Document the configuration convention explicitly in §5.3.

3. **C5 (Major):** Add CalleeIfcCL definitions for memory replay methods (`rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`, `cacheUnblocked`, `translationCompleted`) to §2, including method signatures, buffering strategy (`pending_*` vs combinational), and rdy() semantics.

4. **C7 (Major):** Replace the O(NumPhysRegs) deferred-wakeup resume loop (lines 349–366) with a small deferred-preg queue/CAM (depth ~IssueWidth) that tracks which physical registers have `wakeup_pending` set, avoiding the full register file scan every cycle.

5. **C6 (Major):** Resolve regScoreboard initialization inconsistency with O3_Execution_Spec. Either:
   - Update O3_Execution_Spec to reflect the conservative (all-0s) initialization with `iqii_src_ready[]` authoritative at dispatch, or
   - Initialize the IQ regScoreboard to all-1s to match the main Scoreboard (requires initial state transfer at reset)

6. **C8 (Major):** Add `no_capable_fu` flag setting on the instruction (equivalent to C++ `setNoCapableFU()`) in the `resp.no_capable` branch, for Commit-time fault detection. Document how Execute handles `fu_idx = -1` instructions.

7. **C11 (Minor):** Fix squash-time consumer pool node leak: when clearing producer heads for squashed instructions (lines 617–621), walk the consumer chain and free all nodes back to `state_consumerFreeList` to prevent fixed-pool exhaustion.

8. **C1/C4/C10/C12/C14/C16/C17 (Minor):** Document FUPool's self-free responsibility (C1); add `iq_idx` to `fu_complete` interface (C4); clarify blocked→retry splicing (C10); move `broadcast_wakeup_pending` check from enqueue to issue gate (C12); make squash stall per-thread (C14); specify `update_listOrder()` semantics (C16); add timing closure note for FU allocation path (C17).

---

## Appendix: Line Number Reference Index

Key CL spec line references used in this review:
- §1.6 (line 16): Registered-select timing model
- §1 (line 18): SVE pinned registers out-of-scope
- §2.5 (lines 69–81): FUPool interfaces, C3 deviation
- §2.6 (lines 83–88): fu_complete interface
- §2.8 (line 104): bc_serialize_after_active
- §3.1 (lines 130–148): Dependency graph data structure
- §3.2 (lines 150–156): regScoreboard initialization
- §3.3 (lines 158–166): Ready queues and listOrder
- §3.5 (lines 176–200): Per-entry state
- §3.7 (lines 220–226): Seqnum CAM
- §4.1 (lines 247–299): Dispatch insert
- §4.2 (lines 301–333): Dependency registration pseudocode
- §4.3 (lines 335–434): Wakeup logic (deferred resume 349–366, broadcast scan 401–408, addIfReady 421–434)
- §4.4 (lines 436–512): Select and issue commit
- §4.5 (lines 514–534): Completion handling
- §4.7 (lines 555–567): Memory replay paths
- §4.9 (lines 585–632): Squash handling
- §5.1 (lines 638–650): Wakeup→Select→Issue pipeline
- §5.2 (lines 652–696): Phase ordering
- §5.3 (line 707): Latency table
- §7.4 (lines 852–871): Reset values
- §8 (lines 875–905): Design parameters

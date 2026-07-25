# LSQ→IQ Reschedule Conditions — Detailed Analysis Report

> **Status:** Research report for review
> **Date:** 2026-07-06
> **Source:** gem5 C++ `src/cpu/o3/lsq_unit.cc`, `inst_queue.cc`, `iew.cc`, `mem_dep_unit.cc`

## 1. Overview

The gem5 O3CPU has **5 distinct LSQ→IQ feedback paths** for memory instruction
re-scheduling. Each serves a different purpose and has different timing semantics.
This report documents each condition with its C++ source location, trigger, and
meaning.

## 2. The 5 Feedback Paths

### 2.1 `rescheduleMemInst` — "Hold this load, I'll tell you when to replay"

**Meaning:** The load cannot complete now. The IQ should hold it (mark as
non-issuable) and wait for an explicit `replayMemInst` call to re-issue.

**IQ behavior (`inst_queue.cc:1198`):**
```cpp
rescheduleMemInst(inst):
    inst->clearCanIssue()           // can't be issued yet
    memDepUnit.reschedule(inst)     // push to instsToReplay list
```

**MemDepUnit behavior (`mem_dep_unit.cc:381`):**
```cpp
reschedule(inst):
    instsToReplay.push_back(inst)   // held until replay() is called
```

**Trigger conditions (2):**

| # | Condition | File:line | Explanation |
|---|-----------|-----------|-------------|
| R1 | **Strictly-ordered load NOT at LQ head/commit** | `lsq_unit.cc:1359` | A strictly-ordered load (e.g., `fence+rdb`) must execute at the LQ commit head. If it's not there yet, the load is rescheduled. The IQ re-issues it when it reaches the head (signaled by `replayMemInst` from Commit at `iew.cc:1506`). |
| R2 | **Partial-forwarding overlap** | `lsq_unit.cc:1574` | A store partially overlaps with the load (e.g., store writes low byte, load reads word). The load cannot be forwarded and cannot read stale D-Cache data. The load is rescheduled. The IQ re-issues it when the stalling store completes (signaled by `replayMemInst` at `storePostSend`/`completeStore`). |

**Key invariant:** The load's LQ entry stays allocated with `eff_addr_valid=false`.
The load is invisible to CAMs/snoops while rescheduled.

---

### 2.2 `replayMemInst` — "Now re-issue this load"

**Meaning:** A previously rescheduled load is now ready to re-execute. The IQ
should move it back to the ready queue for re-issuing.

**IQ behavior (`inst_queue.cc:1211`):**
```cpp
replayMemInst(inst):
    memDepUnit.replay()   // move ALL instsToReplay to ready
```

**MemDepUnit behavior (`mem_dep_unit.cc:387`):**
```cpp
replay():
    while (!instsToReplay.empty()):
        moveToReady(inst)         // re-add to ready queue
        instsToReplay.pop_front()
```

**Note:** `replay()` replays ALL waiting memory instructions, not just the
specified one. This is a simplification in gem5 — it replays the entire
`instsToReplay` list.

**Trigger conditions (3):**

| # | Condition | File:line | Explanation |
|---|-----------|-----------|-------------|
| P1 | **storePostSend** — store sent to D-Cache | `lsq_unit.cc:1078` | After a store's data is sent to the D-Cache (but before completion), check if any stalled load is waiting for this store. If so, clear `stalled` and replay the load. The store's data is now committed to the D-Cache, so the load can re-execute and read it. |
| P2 | **completeStore** — store fully completed | `lsq_unit.cc:1201` | After a store completes (D-Cache ack received), same check as P1. This is a second opportunity to wake stalled loads — if P1 missed (e.g., the store was in flight), P2 catches it. |
| P3 | **Squash recovery** — strictly-ordered load at commit | `iew.cc:1506` | When Commit signals that a strictly-ordered load has reached the commit head (`strictlyOrdered` flag in commit info), the IQ replays the load. This is the wakeup for condition R1. |

**Key invariant:** `replayMemInst` is always paired with a prior
`rescheduleMemInst`. The load was held; now it's released.

---

### 2.3 `retryMemInst` — "Re-issue immediately, cache not blocked"

**Meaning:** The D-Cache couldn't accept the request this cycle (port contention),
but the cache is NOT blocked. The IQ should retry issuing the load next cycle.

**IQ behavior (`inst_queue.cc:1234`):**
```cpp
retryMemInst(inst):
    retryMemInsts.push_back(inst)   // will be re-issued next cycle
```

**Trigger condition (1):**

| # | Condition | File:line | Explanation |
|---|-----------|-----------|-------------|
| T1 | **D-Cache port not available, cache NOT blocked** | `lsq_unit.cc:1625` | The load's D-Cache request was built but not sent (`!request->isSent()`), and the cache is not blocked (`!lsq->cacheBlocked()`). This means port contention — retry next cycle. The load stays in its current LQ state (no `eff_addr_valid` change). |

**Key difference from reschedule:** `retry` is immediate (next cycle), no
explicit wakeup needed. `reschedule` waits for an explicit `replay` signal.

---

### 2.4 `blockMemInst` — "Wait for cache to unblock"

**Meaning:** The D-Cache is blocked (e.g., miss under miss). The load cannot
proceed until the cache unblocks. The IQ should hold it and wait for a
`recvRetry` signal from the cache.

**IQ behavior (`inst_queue.cc:1223`):**
```cpp
blockMemInst(inst):
    inst->clearIssued()
    inst->clearCanIssue()
    blockedMemInsts.push_back(inst)   // held until cache unblocks
```

**Trigger condition (1):**

| # | Condition | File:line | Explanation |
|---|-----------|-----------|-------------|
| B1 | **D-Cache IS blocked** | `lsq_unit.cc:1627` | The load's D-Cache request was not sent, and the cache IS blocked. The load is held in `blockedMemInsts` until the cache sends `recvRetry` (which moves `blockedMemInsts` → `retryMemInsts` at `inst_queue.cc:1244`). |

**Unblock path:** When the D-Cache unblocks, it calls `IEW::cacheUnblocked()`,
which calls `instQueue.cacheUnblocked()`:
```cpp
cacheUnblocked():
    retryMemInsts.splice(retryMemInsts.end(), blockedMemInsts)  // move all to retry
```

**Key difference from retry:** `block` waits for an external signal (cache
unblock). `retry` is immediate (next cycle).

---

### 2.5 `deferMemInst` — "Defer to next cycle, translation in progress"

**Meaning:** A hardware page table walk is in progress. The instruction's
translation is delayed. The IQ should defer it to the next cycle.

**IQ behavior (`inst_queue.cc:1217`):**
```cpp
deferMemInst(inst):
    deferredMemInsts.push_back(inst)   // re-issued next cycle
```

**Trigger condition (1):**

| # | Condition | File:line | Explanation |
|---|-----------|-----------|-------------|
| D1 | **Translation delayed (HW page table walk)** | `iew.cc:1207/1221/1237` | After `executeLoad`/`executeStore` returns `NoFault` but `inst->isTranslationDelayed()` is true. This happens when a hardware page table walk is in progress. The instruction is deferred to the next cycle. Applies to loads, stores, and AMOs. |

**Key difference from retry/block:** `defer` is for translation delay (HW PTW),
not D-Cache contention. The instruction hasn't reached the D-Cache yet.

---

## 3. Summary Table

| Path | IQ Action | Trigger | Timing | LQ Entry State |
|------|-----------|---------|--------|----------------|
| **rescheduleMemInst** | Hold in `instsToReplay` | R1: Strictly-ordered not at head; R2: Partial overlap | Wait for explicit `replayMemInst` | `eff_addr_valid=0`, `stalled=1` |
| **replayMemInst** | Move to ready queue | P1: storePostSend; P2: completeStore; P3: commit strictly-ordered | Re-issue from IQ | `stalled=0`, LQ entry reused |
| **retryMemInst** | Re-issue next cycle | T1: D-Cache port busy, cache not blocked | Next cycle | Unchanged (still `eff_addr_valid=1`) |
| **blockMemInst** | Hold in `blockedMemInsts` | B1: D-Cache blocked | Wait for cache `recvRetry` | Unchanged (still `eff_addr_valid=1`) |
| **deferMemInst** | Defer to next cycle | D1: HW page table walk in progress | Next cycle | Translation not complete |

## 4. HW-Friendly Interpretation

In a real HW O3 CPU:

1. **IQ entries are freed on issue** — not held until commit. The gem5 C++
   `instList[tid]` is a squash-recovery shadow, NOT the IQ scheduling structure.

2. **rescheduleMemInst** corresponds to "the load failed, NAK the IQ entry."
   The IQ entry is freed (or reused), and the load will get a new IQ entry
   when `replayMemInst` fires. In HW, the LSQ's LQ entry holds the stall
   state (`stalled`, `stalling_store_seq`) — the IQ doesn't need to track it.

3. **retryMemInst** corresponds to "D-Cache port NAK, retry next cycle."
   The IQ entry stays allocated (the load is still in-flight), just retry
   the D-Cache request next cycle.

4. **blockMemInst** corresponds to "D-Cache blocked, hold until unblock."
   The IQ entry stays allocated, waiting for the cache to unblock.

5. **deferMemInst** corresponds to "DTLB miss, HW PTW in progress."
   The IQ entry stays allocated, waiting for translation to complete.

## 5. What Our PyMTL3 CL Model Already Implements

| Condition | Implemented? | Where |
|-----------|-------------|-------|
| R1 (strictly-ordered reschedule) | ✅ YES | `lq_core_cl.py` Task 7 — `reschedule_to_iq` CallerIfcCL |
| R2 (partial-forwarding stall) | ❌ NO | **CRITICAL GAP** — `lq_core_cl.py` ignores `found_partial` |
| P1/P2 (store-complete replay) | ❌ NO | No stalled-load wakeup scan on store complete |
| P3 (commit strictly-ordered replay) | ❌ NO | No commit→IQ replay path (IEW/Commit responsibility) |
| T1 (D-Cache port retry) | ❌ NO | No port contention modeling in CL |
| B1 (D-Cache blocked) | ❌ NO | No `cacheBlocked` state in CL |
| D1 (translation deferred) | ❌ NO | HW PTW not modeled in CL (DTLB miss is instant) |

## 6. Recommendation

**For the CL model**, the priority order is:

1. **R2 + P1/P2 (CRITICAL):** Partial-forwarding stall + replay. Without this,
   any sub-word store-then-load produces wrong results. The LQ needs:
   - `stalled` and `stalling_store_seq` fields per entry
   - On partial overlap: set `stalled=1`, `stalling_store_seq`, clear
     `eff_addr_valid`, call `reschedule_to_iq`
   - On `store_complete`: scan LQ for stalled loads matching the store's seqnum,
     clear `stalled`, call `reschedule_to_iq` (replay)

2. **T1/B1 (MAJOR):** D-Cache port retry/block. The CL model currently has
   instant D-Cache access. For correctness, this isn't needed, but for
   realistic modeling it should be added.

3. **D1 (MINOR):** Translation deferred. The CL model's DTLB is instant (or
   multi-cycle with page walk). This is already partially handled by the
   DTLBProbeCL sub-block's miss handling.

4. **P3 (MINOR):** Commit strictly-ordered replay. This is the IEW/Commit
   responsibility, not LSQ. Already partially handled by the strictly-ordered
   reschedule (Task 7).

## 7. Glossary

- **reschedule**: The load cannot execute now. The IQ holds it and waits for
  an explicit replay signal. The LQ entry stays allocated with
  `eff_addr_valid=0`.

- **replay**: A previously rescheduled load is now ready. The IQ moves it to
  the ready queue for re-issuing.

- **retry**: The D-Cache couldn't accept the request this cycle (port
  contention). The IQ retries next cycle. No LQ state change.

- **block**: The D-Cache is blocked. The load waits for the cache to unblock.

- **defer**: A hardware page table walk is in progress. The instruction is
  deferred to the next cycle.

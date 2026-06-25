# FUPool Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs:** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [MemDepUnit_Block_Spec.md](MemDepUnit_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **gem5 reference:** `src/cpu/o3/fu_pool.hh`, `src/cpu/o3/fu_pool.cc`

---

## 1. Overview

The FUPool (Functional Unit Pool) manages a single global pool of heterogeneous functional units shared across all hardware threads. It provides four operations to the IQ (Instruction Queue):

- **`getUnit(opClass, seqNum)`** — Allocate a free FU that supports the requested op class. Returns the FU index plus per-FU latency/pipelined metadata, or a `NoCapableFU`/`NoFreeFU` status.
- **`freeFU(fu_idx)`** — Schedule an FU for release at the end of the current cycle (used for pipelined FUs and 1-cycle ops at issue time).
- **Completion signaling** — For multi-cycle non-pipelined FUs, assert `fu_complete_valid` with the owning instruction's `seqNum` when the per-FU down-counter reaches zero; the FU is freed internally.
- **`squash(seqNum)`** — Eager-free all in-flight FUs whose owning instruction is younger than `seqNum` (full-pipeline-flush only; see §4.4 and §6.2).

The FUPool is **thread-agnostic** — thread arbitration is implicit in the IQ's age-based scheduling. It has **no interface to the PhysRegFile**; operand read and result write are handled by the IQ/IEW pipeline. The `opClass` used to index the capability matrix comes from pyisa decode (top-level spec §2.1, §3.2).

### 1.1 CL Modeling Conventions

| Convention | Application to FUPool |
|-----------|----------------------|
| `CalleeIfcCL` (method-based, called by IQ) | `getUnit`, `freeFU`, `squash` — IQ is the caller |
| `CallerIfcCL` (method-based, FUPool calls IQ) | `notify_completion` — FUPool is the caller |
| `@update_once` (combinational interface body) | `getUnit` reads `unitBusy`/`capabilityList`/`fuPerCapList` directly and returns fu_idx + metadata; `freeFU`/`squash` capture requests into `pending_*` buffers |
| `@update_ff` (clock-edge state commit; runs BEFORE `@update_once`; no interface calls) | Commits pending allocations/frees/squashes; decrements completion counters; clears `completionActive` |
| Same-cycle vs next-cycle | `getUnit` returns a result **same cycle** (combinational read of registered state); the allocation **commits at the next clock edge** (`unitBusy` set, counter/seqnum loaded, round-robin pointer advanced), visible to subsequent `getUnit` calls in the **next** cycle |
| Combinational outputs | `fu_complete_*` are derived combinationally from the registered `completionCounter`/`completionActive`/`completionSeqNum` (zero-detect) |

> **Critical ordering rule:** `@update_ff` runs BEFORE `@update_once` in a cycle. Therefore a counter that reaches zero via `@update_ff` decrement produces `fu_complete_valid` in the SAME cycle the registered value is read as zero by `@update_once`/combinational logic.

---

## 2. Interfaces and Signals

### 2.1 IQ → FUPool: Allocation Request — `fu_alloc_req` (CalleeIfcCL: `getUnit`)

The IQ calls `getUnit(opClass, seqNum)` at instruction select time. The method is combinational (`@update_once`): it reads registered state and returns the result same cycle. The persistent effects (busy-bit set, counter load, seqnum/pipelined store, round-robin pointer advance) are captured into `pending_alloc_*` and committed by `@update_ff` at the next edge.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_alloc_req_valid` | 1 | IQ → FUPool | Allocation request valid |
| `fu_alloc_op_class` | `OpClassWidth` | IQ → FUPool | Operation class (ISA `OpClass` enum, indexes `capabilityList`/`fuPerCapList`) |
| `fu_alloc_inst_seqnum` | `SeqNumWidth` | IQ → FUPool | SeqNum of the requesting instruction; stored in `completionSeqNum[fu]` at commit for completion signaling and squash matching |

> **Multi-issue (`IssueWidth > 1`):** The interface is logically replicated per issue slot. Same-op-class allocations in the same cycle are serialized through `pending_alloc_*` in `@update_ff` (each slot sees the prior slot's committed `unitBusy` update), or a per-op-class free-list bitmap with priority encoder is used to allow parallel allocation in O(log `NumFUs`). See §4.1.

### 2.2 FUPool → IQ: Allocation Response (return value of `getUnit`)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_alloc_resp_valid` | 1 | FUPool → IQ | Response valid (same cycle as request) |
| `fu_alloc_fu_idx` | `FUIdxWidth` | FUPool → IQ | Allocated FU index (valid when `!fu_alloc_no_capable && !fu_alloc_busy`) |
| `fu_alloc_no_capable` | 1 | FUPool → IQ | `NoCapableFU`: no FU in pool supports this op class |
| `fu_alloc_busy` | 1 | FUPool → IQ | `NoFreeFU`: capable FU(s) exist but all are busy |
| `fu_op_latency` | `LatencyWidth` | FUPool → IQ | Pool-level `maxOpLatencies[opClass]` (conservative upper bound for IQ scheduling) |
| `fu_actual_latency` | `LatencyWidth` | FUPool → IQ | Per-FU `capabilityMatrix[fu_idx][opClass].opLatency` (actual latency used by the internal completion counter; ≤ `fu_op_latency`) |
| `fu_alloc_fu_pipelined` | 1 | FUPool → IQ | Per-FU pipelined flag (`capabilityMatrix[fu_idx][opClass].pipelined`); IQ uses it to decide whether to call `freeFU` at issue (pipelined) or wait for completion (non-pipelined) |

**Response encoding (mutually exclusive):**

| `fu_alloc_resp_valid` | `fu_alloc_no_capable` | `fu_alloc_busy` | Meaning |
|:---:|:---:|:---:|--------|
| 1 | 1 | 0 | No capable FU in pool |
| 1 | 0 | 1 | All capable FUs busy |
| 1 | 0 | 0 | Allocation successful (`fu_alloc_fu_idx` and latency/pipelined fields valid) |
| 0 | — | — | No request this cycle |

> `fu_op_latency`, `fu_actual_latency`, `fu_alloc_fu_pipelined` are don't-care when `fu_alloc_no_capable` or `fu_alloc_busy` is asserted. `fu_op_latency` is an upper bound only; the authoritative completion signal is `fu_complete_valid` (§2.5, §5.2).

> **`NoNeedFU`:** Not generated by the FUPool. The IQ detects `opClass == No_OpClass` (NOPs, fences, non-speculative system instructions) BEFORE calling `getUnit` and skips allocation entirely.

### 2.3 IQ → FUPool: Free Request — `fu_free_req` (CalleeIfcCL: `freeFU`)

Used by the IQ for pipelined FUs and 1-cycle ops (freed at issue time, same cycle as allocation). Non-pipelined FU frees are handled internally by the FUPool on completion (indicated by `fu_complete_free_fu=1`, §2.5) — the IQ must NOT call `freeFU` for those.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_free_req_valid` | 1 | IQ → FUPool | Request FU release; deferred to end-of-cycle |
| `fu_free_fu_idx` | `FUIdxWidth` | IQ → FUPool | FU index to free (must have `unitBusy[fu_idx]==1`) |

> **Same-cycle visibility:** An FU freed via `freeFU` in cycle N remains visible as **busy** to `getUnit` for the rest of cycle N. The `unitBusy` clear commits in `@update_ff` at the edge N→N+1, so the FU is available for re-allocation in cycle N+1.

### 2.4 IQ → FUPool: Squash Request — `fu_squash` (CalleeIfcCL: `squash`)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_squash_valid` | 1 | IQ → FUPool | Full-pipeline-flush squash; eager-free all in-flight FUs younger than `fu_squash_seqnum` |
| `fu_squash_seqnum` | `SeqNumWidth` | IQ → FUPool | Squash all FUs with `completionSeqNum[fu] > fu_squash_seqnum` |

> **SMT limitation (top-level spec §5.8):** Because sequence numbers are globally unique across threads, `fu_squash_valid` is safe ONLY for full pipeline flushes. For per-thread squashes in SMT, the IQ must NOT assert `fu_squash_valid`; instead it lets completion counters fire and ignores completions for squashed instructions. An optional `fu_squash_tid` + per-FU `completionTid[fu]` extension enables per-thread eager-free (cost: `ThreadIdWidth` bits per FU).

### 2.5 FUPool → IQ: FU Completion — `fu_complete` (CallerIfcCL: `notify_completion`)

Asserted combinationally when a per-FU completion counter reaches zero. The IQ uses `fu_complete_inst_seqnum` to identify the completing instruction and `fu_complete_free_fu` to know whether the FUPool is freeing the FU now (non-pipelined) or whether it was already freed at issue (pipelined).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_complete_valid` | 1 | FUPool → IQ | FU operation completed (counter reached 0 this cycle) |
| `fu_complete_fu_idx` | `FUIdxWidth` | FUPool → IQ | Index of completed FU |
| `fu_complete_inst_seqnum` | `SeqNumWidth` | FUPool → IQ | SeqNum of completing instruction (sourced from `completionSeqNum[fu]`) |
| `fu_complete_free_fu` | 1 | FUPool → IQ | **Indicative** (not a command): `1` = non-pipelined FU, FUPool is freeing it now (IQ must NOT call `freeFU`); `0` = pipelined FU, already freed at issue. Derived from `completionPipelined[fu]` |

> **1-cycle ops (`opLatency == 1`):** No completion counter is activated and `fu_complete_valid` is NOT asserted — the IQ handles the instruction directly in the issue cycle (it knows the op is 1-cycle from `fu_actual_latency`). The FU is freed via `freeFU` at end-of-cycle.

> **Multi-completion:** When multiple counters reach zero in the same cycle, the completion bus is `CompletionWidth = Min(IssueWidth, NumFUs)` slots wide; overflow completions are buffered internally and serialized across subsequent cycles. A single-completion-serialization fallback (1 slot, drain over `NumFUs` cycles worst-case) is acceptable for `IssueWidth == 1`.

---

## 3. Internal Data Structures

### 3.1 Capability Matrix (ROM, read-only after construction)

```
capabilityMatrix[NumFUs][Num_OpClasses] : { supported: 1, opLatency: LatencyWidth, pipelined: 1 }
```

Indexed by `(fu_idx, opClass)`. Combinational ROM read during `getUnit` to return `fu_actual_latency` and `fu_alloc_fu_pipelined`, and to load the completion counter at commit. All instances of the same `FUDesc` type share identical capability rows.

### 3.2 Per-Op-Class Round-Robin Queues

```
fuPerCapList[Num_OpClasses]:
    funcUnitsIdx[FUQueueDepth] : unsigned<FUIdxWidth>   // FU indices supporting this op class
    idx    : unsigned<log2(FUQueueDepth)>               // Head pointer; advances on each getFU()
    size   : unsigned<log2(NumFUs+1)>                   // Valid entries (≤ FUQueueDepth)
```

- `FUQueueDepth = NumFUs` (uniform allocation; simpler than per-op-class sizing).
- `getFU()` returns `funcUnitsIdx[idx]` and advances `idx ← (idx + 1) mod size`. It does NOT check `unitBusy` — the caller (`getUnit`) iterates until a free FU is found or the queue wraps.
- `idx` is a registered pointer advanced in `@update_ff` (visible next cycle).
- Entries `[size .. FUQueueDepth-1]` are don't-care (never accessed; `getFU` wraps modulo `size`).

### 3.3 Per-FU Busy Vector and Free-Pending List

| Variable | Type | Description |
|----------|------|-------------|
| `unitBusy[NumFUs]` | 1-bit register file | 1 = allocated. Set at allocation commit; cleared at end-of-cycle free or squash. Implemented as flat 1-bit-per-FU (not bit-packed) to allow independent write enables per FU for parallel allocation. |
| `unitsToBeFreed` | FIFO of `FUIdxWidth`, depth `NumFUs` | Pending end-of-cycle frees from `freeFU`. Drained by `@update_ff`. Filtered on squash (§4.4). Depth `NumFUs` suffices because each FU appears at most once (asserted `unitBusy`). |

### 3.4 Per-FU Completion State (hardware addition over gem5's event model)

| Variable | Type | Description |
|----------|------|-------------|
| `completionCounter[NumFUs]` | `unsigned<LatencyWidth>` | Remaining cycles until completion. Loaded with `opLatency - 1` at allocation commit (for `opLatency ≥ 2`). Decremented each cycle in `@update_ff` while active. |
| `completionActive[NumFUs]` | 1-bit register file | 1 = counter is counting down (FU executing a multi-cycle op). Cleared on completion (counter reaches 0) or squash. |
| `completionSeqNum[NumFUs]` | `unsigned<SeqNumWidth>` | SeqNum of the owning instruction. Loaded at allocation commit. Output on `fu_complete_inst_seqnum`. Used for squash matching. Retains value after completion until next allocation (stale values are harmless — `completionActive` gates all reads). |
| `completionPipelined[NumFUs]` | 1-bit register file | Per-FU pipelined flag for the executing op. Loaded at allocation commit from `capabilityMatrix[fu][opClass].pipelined`. Drives `fu_complete_free_fu` at completion. Cleared on completion (non-pipelined) or squash. |

> **Area note:** Per-FU completion state is `NumFUs × (LatencyWidth + 1 + SeqNumWidth + 1)` bits. `SeqNumWidth` dominates; for squash comparison a truncated 16–20 bit `completionSeqNumTrunc[fu]` (with wrap-around) may be used, with a full-width register only for the completion output.

### 3.5 Pool-Level Summary Arrays (read-only after construction)

| Variable | Type | Description |
|----------|------|-------------|
| `capabilityList[Num_OpClasses]` | 1-bit | 1 iff ≥1 FU supports this op class |
| `maxOpLatencies[Num_OpClasses]` | `LatencyWidth` | `max(capabilityMatrix[fu][opClass].opLatency)` across all FUs; returned as `fu_op_latency` |
| `pipelined[Num_OpClasses]` | 1-bit | Conservative summary: 0 if ANY FU for this op class is non-pipelined. Retained for information; hardware uses per-FU `completionPipelined` for `fu_complete_free_fu` (avoids the C++ pool-level conservatism penalty). |

### 3.6 Pending Request Buffers (CL Layer-1 capture, committed by `@update_ff`)

| Variable | Type | Description |
|----------|------|-------------|
| `pending_alloc[IssueWidth]` | `{valid, fu_idx, op_class, seqnum, op_latency, pipelined}` | Captured by `getUnit` (`@update_once`); committed by `@update_ff` |
| `pending_free[IssueWidth]` | `{valid, fu_idx}` | Captured by `freeFU`; drained by `@update_ff` |
| `pending_squash` | `{valid, seqnum}` | Captured by `squash`; applied by `@update_ff` |

---

## 4. Functionalities

### 4.1 FU Allocation — `getUnit` (CalleeIfcCL, `@update_once`)

Combinational read of registered state; returns result same cycle. Persistent effects captured into `pending_alloc[slot]` and committed at next edge.

```
# @update_once body (combinational, same-cycle return)
def getUnit(opClass, seqNum) -> resp:
    if !capabilityList[opClass]:
        return { no_capable: 1 }                          # NoCapableFU

    fu_idx  ← fuPerCapList[opClass].funcUnitsIdx[fuPerCapList[opClass].idx]
    start   ← fu_idx
    while unitBusy[fu_idx]:                               # skip busy FUs
        fu_idx ← fuPerCapList[opClass].getFU_peek_next()  # advance pointer (combinational)
        if fu_idx == start:
            return { busy: 1 }                            # NoFreeFU (wrapped)

    # Success — capture pending allocation (committed by @update_ff)
    slot = pick_free_pending_slot()                       # one per issue slot
    pending_alloc[slot] ← { valid:1, fu_idx, opClass, seqNum,
                            op_latency: capabilityMatrix[fu_idx][opClass].opLatency,
                            pipelined:    capabilityMatrix[fu_idx][opClass].pipelined }
    return { fu_idx, fu_op_latency: maxOpLatencies[opClass],
             fu_actual_latency: capabilityMatrix[fu_idx][opClass].opLatency,
             fu_alloc_fu_pipelined: capabilityMatrix[fu_idx][opClass].pipelined }
```

```
# @update_ff body (commits at edge N -> N+1; runs BEFORE @update_once)
for slot in 0..IssueWidth-1 in order:                    # serialize same-op-class
    if pending_alloc[slot].valid:
        fu   ← pending_alloc[slot].fu_idx
        oc   ← pending_alloc[slot].op_class
        unitBusy[fu]              ← 1
        completionSeqNum[fu]      ← pending_alloc[slot].seqnum
        completionPipelined[fu]   ← pending_alloc[slot].pipelined
        if pending_alloc[slot].op_latency > 1:
            completionActive[fu]   ← 1
            completionCounter[fu]  ← pending_alloc[slot].op_latency - 1
        else:
            completionActive[fu]   ← 0                   # 1-cycle op: no counter
        # Advance round-robin pointer past this FU (next getFU starts after fu)
        fuPerCapList[oc].idx       ← next_idx_after(fu, oc)
        pending_alloc[slot].valid  ← 0
```

> **Round-robin fairness:** `getFU()` advances the pointer on every peek, even for busy FUs, so over time all FUs of a capability are used evenly.
> **HW optimization for `IssueWidth > 1` or `NumFUs > 8`:** Replace the circular-queue busy-skip loop with a per-op-class `freeMask[opClass][NumFUs]` (= `~unitBusy` ANDed with the capability mask) and a priority encoder; allocation becomes O(log `NumFUs`) and supports parallel same-op-class allocation without serialization.

### 4.2 FU Free — `freeFU` (CalleeIfcCL, `@update_once`) and end-of-cycle drain (`@update_ff`)

```
# @update_once body (combinational capture)
def freeFU(fu_idx):
    # assert(unitBusy[fu_idx])  — caller invariant
    slot = pick_free_pending_slot()
    pending_free[slot] ← { valid:1, fu_idx }
```

```
# @update_ff body (end-of-cycle free, runs AFTER squash commit in same edge)
# 1. Enqueue pending_free into unitsToBeFreed
for slot in 0..IssueWidth-1:
    if pending_free[slot].valid:
        unitsToBeFreed.enqueue(pending_free[slot].fu_idx)
        pending_free[slot].valid ← 0
# 2. Drain unitsToBeFreed — clear unitBusy for each entry
for fu in unitsToBeFreed.drain_all():
    unitBusy[fu] ← 0
```

### 4.3 Completion Countdown and Signaling

The completion counter is a down-counter decremented in `@update_ff`. `fu_complete_valid` is a combinational zero-detect on the registered counter (asserted in the same cycle the registered value reads zero).

```
# @update_ff body (counter decrement + completion commit)
# Note: @update_ff reads CURRENT (old) registered values; writes produce next-cycle values.
# So a counter freshly loaded this edge (by §4.1) is NOT decremented again this edge
# (its active bit reads as the old value 0). Decrement begins the following edge.
for fu in 0..NumFUs-1:
    if completionActive[fu] && !squash_match[fu]:        # squash takes priority (§4.4)
        if completionCounter[fu] == 0:
            # Registered counter is 0 this cycle -> fu_complete_valid fired (combinational,
            # see below). Commit completion side-effects: clear active, free non-pipelined FU.
            completionActive[fu]     ← 0
            if !completionPipelined[fu]:
                unitBusy[fu]          ← 0                # non-pipelined: free now
            completionPipelined[fu]   ← 0
        else:
            completionCounter[fu]     ← completionCounter[fu] - 1
```

```
# Combinational output (zero-detect on registered counter)
fu_complete_valid[fu]      = completionActive[fu] && (completionCounter[fu] == 0)
fu_complete_fu_idx         = fu
fu_complete_inst_seqnum    = completionSeqNum[fu]
fu_complete_free_fu        = !completionPipelined[fu]    # 1 = non-pipelined, FUPool frees
```

> **Completion timing contract:** `fu_complete_valid` fires at cycle `N + opLatency`, where `N` is the issue cycle (the cycle `getUnit` is called). The counter is loaded with `opLatency - 1` at the allocation edge (edge `N→N+1`, visible at `N+1`) and decrements each subsequent cycle in `@update_ff`, reaching 0 at cycle `N + opLatency`. For `opLatency == 1`, no counter is used and no `fu_complete_valid` is asserted (IQ handles directly, FU freed via `freeFU`).
>
> **Relationship to gem5:** gem5 schedules `FUCompletion` at `clockEdge(opLatency - 1)`, firing at `N + opLatency - 1`. The CL model fires one cycle later (`N + opLatency`) because the allocation commits at the **next** clock edge (per the CL convention in §1.1), so the counter does not begin decrementing until cycle `N+1`. This 1-cycle shift is transparent to the IQ as long as the IQ treats `fu_complete_valid` as the authoritative completion signal (top-level spec §5.6; it must NOT count cycles using `fu_op_latency`). An implementation that requires bit-exact gem5 timing may load the counter with `opLatency - 2` (for `opLatency ≥ 2`) instead, which yields fire at `N + opLatency - 1` at the cost of a less intuitive load value.

### 4.4 Squash — Eager Free (CalleeIfcCL `squash`, `@update_once` + `@update_ff`)

On full-pipeline-flush squash, all in-flight FUs younger than `fu_squash_seqnum` are eagerly freed: their `completionActive`/`completionCounter`/`completionPipelined` are cleared and `unitBusy` is cleared. The squash request is captured same-cycle (`pending_squash`); the state clears commit at the next clock edge (visible next cycle), consistent with the CL "state commits visible next cycle" rule (§1.1).

```
# @update_once body (combinational capture)
def squash(seqNum):
    pending_squash ← { valid:1, seqnum: seqNum }
```

```
# @update_ff body (step 1 of the §5.5 ordering; runs before counter logic and free-drain)
if pending_squash.valid:
    for fu in 0..NumFUs-1:
        match = (completionSeqNum[fu] > pending_squash.seqnum)
        if match && completionActive[fu]:
            completionActive[fu]     ← 0
            completionCounter[fu]    ← 0
            completionPipelined[fu]  ← 0
            unitBusy[fu]             ← 0          # eager free
        elif match && unitBusy[fu] && !completionActive[fu]:
            # pipelined/1-cycle FU of squashed inst, pending free
            completionPipelined[fu]  ← 0
            unitBusy[fu]             ← 0          # eager free
    # Filter unitsToBeFreed AFTER the squash loop: drop entries whose unitBusy
    # is now 0 (eagerly freed); keep entries for non-squashed FUs still pending.
    unitsToBeFreed ← filter(fu => unitBusy[fu])
    pending_squash.valid ← 0
```

> **Same-cycle completion vs squash:** Because the squash state clear commits at the next edge, a completion whose counter reaches 0 in the same cycle the squash is captured MAY still assert `fu_complete_valid` in that cycle. The IQ — having initiated the squash — ignores completions for squashed instructions (matching gem5's C++ `isSquashedInIQ()` check). Starting the next cycle, `completionActive` is cleared for squashed FUs, so no further `fu_complete_valid` is generated for them.
>
> **Within-`@update_ff` priority:** For FUs whose counter is at 0 and that also match the squash, the squash commit (step 1) and the completion commit (step 2) both clear `completionActive` and free the FU (idempotent). The squash commit runs first so the completion-commit path sees the cleared state; either way the FU ends up free with `completionActive=0` next cycle.
>
> **Why `filter` not `flush`:** A naive flush of `unitsToBeFreed` would discard pending frees for non-squashed pipelined/1-cycle FUs whose `unitBusy` is still 1, leaking them permanently. The filter preserves non-squashed entries.
> **Full flush:** Set `fu_squash_seqnum = 0` to free all active FUs (all in-flight seqnums are > 0).
> **Circular-queue pointers:** Not reset on squash (not required for correctness — freed FUs have `unitBusy=0` and will be found by the next `getUnit`). Head pointers are reset to 0 only on runtime reset (§8.1).

### 4.5 NoNeedFU / NoCapableFU / NoFreeFU

| Condition | Constant | Detected by | IQ behavior |
|-----------|----------|-------------|-------------|
| `opClass == No_OpClass` | `NoNeedFU` | IQ (pre-check, never calls `getUnit`) | Skip FU allocation; instruction goes directly to execution |
| `!capabilityList[opClass]` | `NoCapableFU` | FUPool (in `getUnit`) | IQ sets `NoCapableFU` fault flag; panic at commit if not squashed (configuration error) |
| All capable FUs busy | `NoFreeFU` | FUPool (in `getUnit`) | IQ stalls issue for this op class this cycle; retry next cycle |

---

## 5. Timing

### 5.1 Allocation Path

| Event | Cycle | Layer |
|-------|-------|-------|
| IQ calls `getUnit(opClass, seqNum)` | N | `@update_once` |
| FUPool returns `fu_alloc_fu_idx` + latency/pipelined | N | combinational |
| FUPool captures `pending_alloc[slot]` | N | `@update_once` |
| `unitBusy[fu]←1`, `completionSeqNum[fu]←seq`, counter loaded, RR pointer advanced | edge N→N+1 | `@update_ff` |
| IQ calls `freeFU(fu)` for pipelined/1-cycle FU | N | `@update_once` |
| `unitBusy[fu]←0` (end-of-cycle free) | edge N→N+1 | `@update_ff` |
| FU available for re-allocation | N+1 | — |

**Allocation is a same-cycle combinational operation; allocation state commits at the next clock edge.** A freed FU (via `freeFU` in cycle N) is NOT available for re-allocation until cycle N+1.

### 5.2 Operation Latency and Completion

| Event | Cycle | Notes |
|-------|-------|-------|
| FU allocated, counter loaded with `opLatency - 1` | edge N→N+1 | `@update_ff` (visible at N+1) |
| Counter decrements | N+2, N+3, … | `@update_ff` each cycle (first decrement at edge N+1→N+2) |
| `fu_complete_valid` asserted | `N + opLatency` | combinational zero-detect on registered counter |
| Non-pipelined FU freed | edge (N+opLatency)→(N+opLatency+1) | `@update_ff` clears `unitBusy` |
| Pipelined FU freed | N (issue cycle) | via `freeFU` at issue |

| `opLatency` | Counter load (at edge N→N+1) | Registered counter trace (per cycle) | `fu_complete_valid` |
|:---:|:---:|--------|:---:|
| 1 | none (no counter) | — | not asserted (IQ handles directly) |
| 2 | 1 | N+1: 1, N+2: 0 | N+2 |
| 3 | 2 | N+1: 2, N+2: 1, N+3: 0 | N+3 |
| 12 | 11 | N+1: 11, …, N+12: 0 | N+12 |

> See §4.3 "Relationship to gem5" for the 1-cycle shift relative to gem5's `clockEdge(opLatency - 1)`.

### 5.3 End-of-Cycle Free (`processFreeUnits` equivalent)

In CL, the gem5 `processFreeUnits()` call is implicit in `@update_ff` at every clock edge: all `unitsToBeFreed` entries have `unitBusy` cleared as synchronous register writes. No external `fu_tick_valid` signal is needed — end-of-cycle free is a design invariant.

### 5.4 Squash Timing (Full Pipeline Flush)

| Event | Cycle | Notes |
|-------|-------|-------|
| Backward bus asserts `bc_iew_squash[tid]` | N | IQ detects squash |
| IQ calls `squash(seqNum)` | N | `@update_once` capture |
| FUPool clears `completionActive`/`unitBusy` for squashed FUs | edge N→N+1 | `@update_ff` (eager free) |
| Squashed FUs available for re-allocation | N+1 | — |
| `fu_complete_valid` for squashed FUs | N (may fire) → N+1 (suppressed) | Cycle N: a counter already at 0 may still assert `fu_complete_valid` (combinational read of OLD registered state); IQ ignores it via `isSquashedInIQ`. Cycle N+1 onward: `completionActive` cleared by squash commit, so `fu_complete_valid` is genuinely suppressed |

### 5.5 Same-Cycle Event Arbitration

No FSM is needed — arbitration falls out of dataflow ordering in `@update_ff`. `@update_ff` reads CURRENT (old) registered values and produces next-cycle values, so within a single edge the writes must be ordered so the intended winner is written last.

| Simultaneous events | Order in `@update_ff` | Result |
|---------------------|----------------------|--------|
| Allocate + `freeFU` same FU (pipelined issue) | alloc commit (unitBusy←1), then free-drain (unitBusy←0) | FU busy in N, free in N+1 (pipelined free wins) |
| Allocate + squash matches the NEW FU | squash sees OLD seqnum (reads-old-values), so no same-edge match; new FU matched next edge if still younger | No same-edge conflict; squash applies next edge if applicable |
| Completion (counter→0) + squash matches | squash commit before counter commit in `@update_ff` (idempotent clears); combinational `fu_complete_valid` NOT gated by `squash_match` | `fu_complete_valid` fires in N (IQ ignores via `isSquashedInIQ`); FU freed by squash commit at edge N→N+1; `completionActive=0` from N+1 |
| `freeFU` enqueued + squash matches | squash eager-frees `unitBusy`; filter drops the pending entry | No double-free, no leak |

`@update_ff` evaluation order within one edge: **(0) allocation commit (`pending_alloc` → `unitBusy`/`completionSeqNum`/`completionPipelined`/`completionCounter`/RR pointer) → (1) squash commit (`pending_squash` → eager-free + `unitsToBeFreed` filter) → (2) counter decrement / completion commit (`completionActive`/`completionCounter`/non-pipelined `unitBusy` clear) → (3) free enqueue/drain (`pending_free` → `unitsToBeFreed` → `unitBusy` clear)**.

Key ordering rationale:
- **(0) before (3):** For a pipelined FU allocated and freed in the same cycle, the alloc commit sets `unitBusy←1` then the free-drain clears `unitBusy←0` (last write wins) → FU correctly free in N+1.
- **(1) before (2):** Squash clears `completionActive` so the counter logic in (2) skips squashed FUs (no spurious completion commit).
- **(1) before (3):** The `unitsToBeFreed` filter in (1) drops eagerly-freed entries before the free-drain in (3) processes them (no double-free).
- **Squash reads OLD `completionSeqNum`:** A freshly-allocated FU (whose `completionSeqNum` is written in step 0) is NOT matched by squash in the same edge (squash reads the old seqnum). It becomes matchable the following edge if still younger than the squash point.

---

## 6. Major Data Flows

### 6.1 Issue → Allocate → Execute → Complete → Free

```
IQ.select() -> getUnit(opClass, seqNum)         [cycle N, @update_once]
    -> FUPool returns fu_idx, fu_actual_latency, fu_alloc_fu_pipelined
    -> pending_alloc captured
    |
    |  if pipelined or opLatency==1:
    |     IQ calls freeFU(fu_idx)               [cycle N, @update_once]
    |     -> pending_free captured
    |
    v
@update_ff at edge N->N+1:
    unitBusy[fu]=1, completionSeqNum[fu]=seq,
    completionPipelined[fu]=pipelined,
    (if opLatency>1: completionActive[fu]=1, completionCounter[fu]=opLatency-1)
    (if pipelined/1-cycle: unitBusy[fu] cleared by free-drain same edge)
    |
    v
cycles N+2 .. N+opLatency-1:  counter--  [@update_ff each cycle]
    |
    v
cycle N+opLatency:  completionCounter[fu]==0 (registered)
    -> fu_complete_valid=1, fu_complete_inst_seqnum=completionSeqNum[fu]
    -> IQ wakes dependents, writes back (Phase C of phased execution)
    |
    v
@update_ff at edge (N+opLatency)->(N+opLatency+1):
    if non-pipelined: unitBusy[fu]=0 (FUPool frees via fu_complete_free_fu=1)
    completionActive[fu]=0
```

### 6.2 Squash Flow (Full Pipeline Flush)

```
Commit broadcasts bc_iew_squash[tid]            [cycle N]
    -> IQ calls squash(squashSeqNum)            [cycle N, @update_once]
    -> pending_squash captured
    |
    v
@update_ff at edge N->N+1:
    for each fu with completionSeqNum[fu] > squashSeqNum:
        completionActive[fu]=0, completionCounter[fu]=0
        completionPipelined[fu]=0, unitBusy[fu]=0   (eager free)
    unitsToBeFreed <- filter(unitBusy)               (drop eagerly-freed)
    |
    v
cycle N+1: squashed FUs visible as free to getUnit()
           (any fu_complete_valid that fired in cycle N for squashed FUs
            was ignored by IQ via isSquashedInIQ; completionActive now 0
            so no further fu_complete_valid is generated for them)
```

> **Per-thread squash (SMT):** IQ does NOT call `squash()`. Completion counters fire normally; IQ discards completions for squashed instructions (matches gem5 C++ `isSquashedInIQ()` behavior). This preserves thread isolation at the cost of delayed FU freeing.

---

## 7. Control FSM States (Per-FU)

Each FU has an implicit 4-state lifecycle derived from `unitBusy` and `completionActive` (no explicit FSM register is required — the two bits encode the state):

```
                  getUnit() commit
   FREE ─────────────────────────────> ALLOCATED
    ^                                     |
    |              ┌──────────────────────┴──────────────────────┐
    |   pipelined / opLatency==1              non-pipelined, opLatency>1
    |   freeFU() captured same cycle          counter loaded with opLatency-1
    |              │                                        │
    |              ▼                                        ▼
    |       DEFERRED_FREE                           EXECUTING
    |   (unitBusy=1, in                              (unitBusy=1,
    |    unitsToBeFreed)                              completionActive=1,
    |              │                                   counter decrementing)
    |   @update_ff drain                              │
    |   unitBusy<-0                                   │ counter==0
    |              │                                   │ fu_complete_valid
    |              ▼                                   ▼
    └──────── < INTERNAL_FREE  (non-pipelined: FUPool clears unitBusy at completion)
              (next cycle FREE)
```

| State | Encoding (`unitBusy`,`completionActive`) | Description |
|-------|------------------------------------------|-------------|
| `FREE` | (0, 0) | Available for allocation |
| `ALLOCATED` | (1, 0) | Assigned to an instruction this cycle; pending commit captured (transient — transitions to `DEFERRED_FREE` or `EXECUTING` at next edge) |
| `DEFERRED_FREE` | (1, 0) + in `unitsToBeFreed` | Pipelined/1-cycle FU awaiting end-of-cycle free. Visible as busy to `getUnit` for the rest of the current cycle |
| `EXECUTING` | (1, 1) | Non-pipelined FU with active completion counter |
| `INTERNAL_FREE` | transient | Non-pipelined FU completion fires; `@update_ff` clears `unitBusy` and `completionActive` (transitions to `FREE` next cycle) |

> **Squash override:** Any non-`FREE` state transitions to `FREE` immediately on a matching squash (eager free in `@update_ff`).

---

## 8. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `NumFUs` | 8–32 | Total FU instances = Σ `FUDesc.count` over `FUList` |
| `Num_OpClasses` | ISA-dependent (~80 for ARM) | Size of `OpClass` enum; indexes `capabilityList`/`fuPerCapList`/`maxOpLatencies`/`pipelined` |
| `OpClassWidth` | `ceil(log2(Num_OpClasses))` | Width of `fu_alloc_op_class` |
| `FUIdxWidth` | `ceil(log2(NumFUs))` | Width of FU index |
| `LatencyWidth` | `ceil(log2(max(maxOpLatencies[c]) + 1))` | Width of `completionCounter`, `fu_op_latency`, `fu_actual_latency` (typically 4–6 bits) |
| `FUQueueDepth` | `NumFUs` | Depth of each per-op-class circular queue (uniform) |
| `IssueWidth` | 2–4 | Max instructions issued/cycle; drives parallel allocation ports and `CompletionWidth` |
| `CompletionWidth` | `Min(IssueWidth, NumFUs)` | Completion output slots per cycle |
| `SeqNumWidth` | 48–64 | Width of `fu_alloc_inst_seqnum`, `fu_complete_inst_seqnum`, `completionSeqNum[fu]` |
| `maxOpLatencies[c]` | 1–32 | Per-op-class max latency (derived from `FUList`) |
| `pipelined[c]` | per op class | Pool-level conservative summary (informational; HW uses per-FU `completionPipelined`) |
| `NumThreads` | 1 | Hardware threads sharing the single global pool |

**Per-FU configuration entries (from `FUDesc`/`OpDesc` at construction):**

| Parameter | Description | Example |
|-----------|-------------|---------|
| `FUDesc.count` | Number of identical FU instances | 2 (e.g., 2 integer ALUs) |
| `OpDesc.opClass` | Operation class supported | `IntAluOp`, `FloatMultOp`, `MemReadOp` |
| `OpDesc.opLat` | Operation latency in cycles | 1 (ALU), 3 (mult), 12 (div) |
| `OpDesc.pipelined` | Whether the FU is pipelined for this op class | `true` (ALU), `false` (divider) |

### 8.1 Reset Values

| State | Reset value |
|-------|-------------|
| `unitBusy[0..NumFUs-1]` | all 0 |
| `unitsToBeFreed` | empty |
| `completionCounter[0..NumFUs-1]` | all 0 |
| `completionActive[0..NumFUs-1]` | all 0 |
| `completionSeqNum[0..NumFUs-1]` | all 0 |
| `completionPipelined[0..NumFUs-1]` | all 0 |
| `fuPerCapList[c].idx` | all 0 (head pointers) |
| `pending_alloc/pending_free/pending_squash` | all invalid |
| `capabilityMatrix`, `capabilityList`, `maxOpLatencies`, `pipelined`, `fuPerCapList[c].funcUnitsIdx/size` | construction-time constants (not reset) |

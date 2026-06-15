# FTQ (Fetch Target Queue) — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **gem5 reference:** `src/cpu/o3/ftq.hh`, `src/cpu/o3/ftq.cc`

---

## 1. Interfaces and Signals

### 1.1 BAC → FTQ: `bac_to_ftq` (Registered)

Carries finalized fetch target entries from BAC to FTQ for enqueue. One entry per cycle, registered (1-cycle latency).

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entry_valid` | 1 | Fetch target entry is valid this cycle |
| `ftq_tid` | ThreadIdWidth | Thread ID |
| `ftq_start_pc` | AddrWidth | Start PC of the fetch target |
| `ftq_end_pc` | AddrWidth | End PC of the fetch target |
| `ftq_pred_target` | AddrWidth | Predicted target PC. Always populated by BAC's `finalize()`. Consumed by Fetch only when `ftq_is_branch == 1` |
| `ftq_is_branch` | 1 | Fetch target ends with a branch |
| `ftq_branch_taken` | 1 | Exit branch predicted taken |
| `ftq_bb_idx` | BasicBlockIdxWidth | Universal checkpoint index into StorageManager SRAM arrays |

Notes:
- `bpu_history_valid` is **not carried** on this interface — it is implicitly `1` at insertion.
- `end_pc` is always valid at insertion (BAC finalizes before inserting); `nullptr` encoded as `MaxAddr`.
- `bb_idx` semantics:
  - For branch entries (`is_branch=1`): `bb_idx` = BPU-allocated checkpoint index
  - For non-branch entries (`is_branch=0`): `bb_idx` = most recent branch entry's `bb_idx` (propagated forward), or -1 if no prior branch exists
  - This ensures `get_oldest_bpu_anchor()` = head entry's `bb_idx` (O(1) lookup)
- All signals are registered (1-cycle pipeline latency between BAC and FTQ).

### 1.2 FTQ → Fetch: `ftq_to_fetch` (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_head_entry` | FetchTarget struct | Head fetch target. Fields: `start_pc`, `end_pc`, `pred_target`, `is_branch`, `branch_taken`, `bb_idx`, `bpu_history_valid`. Only valid when `ftq_head_valid == 1` |
| `ftq_head_valid` | 1 | Head entry is valid and ready for consumption this cycle |
| `ftq_entry_count` | log2(FTQSize+1) | Number of valid entries for the active thread |
| `ftq_empty[MaxThreads]` | MaxThreads | Per-thread FTQ is empty |
| `ftq_head_ready[MaxThreads]` | MaxThreads | Per-thread head entry is ready for consumption. Primary gating signal for Fetch |

### 1.3 Fetch → FTQ: Control Signals (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_invalidate[MaxThreads]` | MaxThreads | Invalidate FTQ for this thread. Sets FTQ to `Invalid` if non-empty. Asserted by Fetch's `bacResteer()` |
| `pop_head_req_valid` | 1 | Request to pop the head entry |
| `pop_head_req_tid` | ThreadIdWidth | Thread ID of the FTQ partition to pop from |

### 1.4 FTQ → Fetch: Pop Response (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `pop_head_resp_valid` | 1 | Pop operation completed this cycle |
| `pop_head_resp_success` | 1 | Pop succeeded (`1`) or failed (`0`) |
| `pop_head_resp_fail_reason` | 1 | Failure reason: `0` = bpu_history_valid still set (Case 1) |

### 1.5 BAC → FTQ: Control Signals (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_squash[MaxThreads]` | MaxThreads | Squash all entries for this thread. Clears all entries and restores `Valid` state |
| `ftq_anchor_req[MaxThreads]` | MaxThreads | Request the oldest BPU anchor index |

### 1.5a Fetch → FTQ: Control Signals (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_clear_head_history[MaxThreads]` | MaxThreads | Clear `bb_idx` and `bpu_history_valid` on the head entry before `popHead()` |

### 1.6 FTQ → BAC: Status Signals (Combinational)

Queue status feedback to BAC for flow control (full/ready) and BPU checkpoint queries (anchor index).

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_full[MaxThreads]` | MaxThreads | Per-thread queue full (`count[tid] >= FTQSize`) |
| `ftq_ready[MaxThreads]` | MaxThreads | Per-thread FTQ is ready (`ftqStatus != Invalid`) |
| `ftq_anchor_idx` | BasicBlockIdxWidth | The `bb_idx` of the oldest entry with `bpu_history_valid == True`. `INVALID` if none exists |

### 1.7 Concurrent Control Signal Arbitration

Priority: `ftq_squash` > `ftq_invalidate`.

```
if (ftq_squash[tid]):
    head[tid]=INVALID; tail[tid]=INVALID; count[tid]=0; ftqStatus[tid]=Valid
elif (ftq_invalidate[tid] && count[tid] > 0):
    ftqStatus[tid]=Invalid
```

---

## 2. Major Data Flows

### 2.1 Normal Enqueue-Dequeue Flow

The primary data path: BAC produces fetch targets → FTQ buffers them → Fetch consumes them.

```
BAC                    FTQ                         Fetch
 │                      │                            │
 │  bac_to_ftq          │                            │
 │  (registered)        │                            │
 │─────────────────────▶│                            │
 │  ftq_entry_valid=1   │  ftq_to_fetch              │
 │  start_pc,end_pc,    │  (combinational)           │
 │  pred_target,        │───────────────────────────▶│
 │  is_branch,taken,    │  ftq_head_entry            │
 │  bb_idx              │  ftq_head_valid=1          │
 │                      │                            │
 │                      │  ◀─────────────────────────│
 │                      │  pop_head_req_valid=1      │
 │                      │                            │
 │                      │  pop_head_resp_success=1   │
 │                      │───────────────────────────▶│
 │                      │                            │
 │                      │  [1-cycle SRAM read bubble] │
 │                      │  ftq_head_valid=1 (next)   │───────────────────▶│
```

**Cycle-by-cycle (normal case):**

| Cycle | BAC | FTQ | Fetch |
|-------|-----|-----|-------|
| N | Produce FT, write `bac_to_ftq` | — | — |
| N+1 | — | Read `bac_to_ftq`, insert entry | Read `ftq_head_entry`, begin I-cache access |
| N+2 | — | — | Consume instructions within FT range |
| N+3 | — | Process `popHead()`, advance head | Request next FT (1-cycle bubble) |
| N+4 | — | New head available in `ftq_head_reg` | Read next FT |

### 2.2 BPU History Lifecycle Flow

The `bb_idx` checkpoint flows through the FTQ from creation to consumption or squash.

```
predict() → alloc() → bb_idx
    │
    ├── FTQ.insert(): bb_idx stored in entry, bpu_history_valid = 1
    │
    ├── Normal consumption path:
    │     BAC.updatePreDecode() → clear_head_history()
    │       → bpu_history_valid = 0, bb_idx = 0
    │       → popHead() succeeds → entry removed
    │
    └── Squash path:
          squashBpuHistories() → get_oldest_bpu_anchor()
            → returns bb_idx of oldest anchor
            → squash_to(bb_idx) on all BPU structures (O(1))
          ftq.squash() → all entries cleared, ftqStatus = Valid
```

### 2.3 Squash Recovery Flow

Three distinct recovery paths, all ending with BAC calling `ftq.squash()`.

**Path 1: BAC-initiated squash** (Commit/Decode mispredict, Drain)

```
Commit/Decode ──▶ BAC ──▶ squashBpuHistories(tid) ──▶ ftq.squash(tid)
                              │                          │
                              │ get_oldest_bpu_anchor()  │ count=0, status=Valid
                              │ squash_to() on BPU       │
                              │                          │
                              ▼                          ▼
                         BPU restored               FTQ empty, ready
                         (O(1) common case)         BAC resumes next cycle
```

**Path 2: Fetch-initiated invalidate→squash** (popHead failure, PC out-of-range)

```
Fetch ──▶ popHead() fails ──▶ bacResteer() ──▶ ftq.invalidate(tid)
                                    │               │
                                    │               │ ftqStatus = Invalid
                                    │               │ entries remain
                                    ▼               ▼
                               BAC (next cycle) ──▶ squashBpuHistories(tid)
                                                       │
                                                       ▼
                                                  ftq.squash(tid)
                                                       │
                                                       ▼
                                                  ftqStatus = Valid (empty)
```

### 2.3 Back-Pressure Flow

```
FTQ full (count[tid] >= FTQSize)
    │
    ▼
ftq_full[tid] = 1 (combinational from counter)
    │
    ▼
BAC reads ftq_full → enters FTQFull state → stops producing FTs
    │
    ▼
Fetch continues consuming → count decreases
    │
    ▼
ftq_full[tid] = 0 → BAC exits FTQFull → resumes prediction
```

Key: FTQ fullness does NOT directly stall Fetch. Fetch stalls only when FTQ is empty or Invalid.

---

## 3. Internal Data Structures

### 3.1 FTQ Entry (FetchTarget)

| Field | HW Width | Description |
|-------|----------|-------------|
| `start_pc` | AddrWidth | Start address of the fetch target |
| `end_pc` | AddrWidth | End address. `MaxAddr` encodes null/invalid (BAC always finalizes before inserting, so this never appears in normal operation) |
| `pred_target` | AddrWidth | Predicted target. Always populated by BAC's `finalize()`. Consumed by Fetch only when `is_branch == 1` |
| `is_branch` | 1 | Whether the exit instruction is a branch |
| `branch_taken` | 1 | Whether the exit branch is predicted taken |
| `bb_idx` | BasicBlockIdxWidth | Universal checkpoint index. Indexes into all five StorageManager structures |
| `bpu_history_valid` | 1 | Whether the `bb_idx` checkpoint is still attached. Implicitly `1` at insertion; cleared by `clear_head_history()` or `squashBpuHistories()` |

Note: `tid` field is **omitted** in HW — thread identity is implicit from per-thread StorageManager head/tail pointers.

**Computed properties** (combinational logic derived from entry fields, used by Fetch):

| Property | Logic |
|----------|-------|
| `startAddress()` | `start_pc` |
| `endAddress()` | `end_pc` (or `MaxAddr` if null) |
| `size()` | `endAddress() - startAddress()` (byte span, not inclusive count) |
| `inRange(addr)` | `startAddr ≤ addr ≤ endAddr` (both bounds inclusive) |
| `isExitInst(addr)` | `addr == endAddress()` |
| `isExitBranch(addr)` | `addr == endAddress() && is_branch` |
| `hasExceeded(addr)` | `addr > endAddress()` (exclusive upper bound) |

### 3.2 StorageManager (Shared with BPU Structures)

The FTQ uses the same StorageManager linked-list design as the other four frontend structures (hist_buf, cPred checkpoint, RAS checkpoint, iPred checkpoint). See Frontend_Block_Spec Section 2.2 for full details.

```
data[N]      : payload SRAM (width = FTQ entry width)
next[N]      : log2(N)-bit link SRAM
valid[N]     : 1-bit valid flag per entry

Per thread:
  head[tid]  : log2(N) bits — index of oldest valid entry (INVALID if empty)
  tail[tid]  : log2(N) bits — index of newest valid entry (INVALID if empty)
  count[tid] : log2(N)+1 bits — number of valid entries
```

SRAM port requirements: 1 write port (BAC enqueue) + 1 read port (Fetch head read). `get_oldest_bpu_anchor()` is O(1) — reads head entry's `bb_idx` which is already available in the head register (no extra SRAM port needed).

### 3.3 Per-Thread State

| State Variable | Type | Description |
|----------------|------|-------------|
| `ftqStatus[tid]` | 1-bit enum | FTQ status: `Invalid=0`, `Valid=1`. (`Full` and `Locked` states from gem5 are dead code — omitted; use counter comparison for full, squash for mismatch recovery) |
| `ftq_head_reg[tid]` | FetchTarget struct | Registered copy of the head entry for combinational access by Fetch. Updated on: (a) `popHead()` advances head (1-cycle SRAM read bubble), (b) `insert()` into empty queue (data forwarded from `bac_to_ftq`), (c) `squash()` / `resetState()` (invalidated) |
| `ftq_head_valid[tid]` | 1 bit | Whether `ftq_head_reg` contains valid data. Deasserted during 1-cycle SRAM read bubble after `popHead()`, and when FTQ is Invalid or empty |

### 3.4 FTQ Status State Machine (Summary)

Full transition table and actions: see [Section 5](#5-control-fsm--states-transitions-and-actions).

```
    ┌───────────┐                     ┌──────────────┐
    │  Invalid  │◀── popHead fail ────│    Valid     │
    │ (cannot   │    or invalidate    │  (normal     │
    │  consume) │                     │  operation)  │
    └─────┬─────┘                     └──────────────┘
          │
          │ ftq_squash (BAC)
          ▼
    ┌──────────────┐
    │    Valid     │
    │  (empty)     │
    └──────────────┘
```

- `ftq_squash` / `resetState` transitions from **any** state to `Valid` (empty).
- No `Locked` state — mismatch recovery uses squash directly.

---

## 4. Functionalities

### 4.1 Insert (Enqueue from BAC)

**Description:** Append a finalized fetch target at the tail of the per-thread FTQ.

**Trigger:** `bac_to_ftq.ftq_entry_valid == 1` (registered, arrives 1 cycle after BAC produces).

**Pre-condition:** `count[tid] < FTQSize` (BAC gates prediction on `ftq_full`); `ftqStatus[tid] != Invalid` (BAC gates on `ftq_ready`).

**Input data:** All fields from `bac_to_ftq` bundle. `bpu_history_valid` is hardcoded to `1`.

**Output data:** Updated `ftq_full[tid]`, `ftq_head_valid[tid]`, `ftq_head_reg[tid]` (if queue was empty).

**Pseudo code:**
```
insert(tid, fetchTarget):
    free_idx = priority_encoder(~valid)
    valid[free_idx] = 1
    data[free_idx] = fetchTarget
    data[free_idx].bpu_history_valid = 1      // implicit at insertion
    if count[tid] > 0:
        next[tail[tid]] = free_idx
    else:
        head[tid] = free_idx
    next[free_idx] = INVALID
    tail[tid] = free_idx
    count[tid]++
    if count[tid] == 1:                        // queue was empty
        ftq_head_reg[tid] = fetchTarget        // forward from bac_to_ftq, no SRAM read
        ftq_head_valid[tid] = 1
```

**Timing:** 1 entry/cycle. Entry visible to Fetch on the same cycle it is inserted (data forwarding for empty-queue case) or after 1-cycle SRAM read bubble (non-empty queue case — new entry is at tail, not head).

### 4.2 ReadHead (Dequeue Read)

**Description:** Return the head fetch target without removing it.

**Trigger:** Fetch reads `ftq_head_entry` combinationally when `ftq_head_valid == 1`.

**Pre-condition:** `ftqStatus[tid] != Invalid && count[tid] > 0`.

**Input data:** `tid` (implicit from SMT thread selection).

**Output data:** `ftq_head_entry` struct (combinational from `ftq_head_reg`).

**Pseudo code:**
```
readHead(tid):
    if ftqStatus[tid] == Invalid: return null
    if count[tid] == 0:           return null
    return ftq_head_reg[tid]
```

**Timing:** Combinational (0-cycle latency from `ftq_head_reg`). After `popHead()`, 1-cycle SRAM read bubble before new head is available.

### 4.3 PopHead (Dequeue Remove)

**Description:** Remove the head fetch target after Fetch has consumed it. Can fail in two cases.

**Trigger:** `pop_head_req_valid == 1` from Fetch.

**Pre-condition:** `count[tid] > 0` (Fetch must not request pop when FTQ is empty).

**Input data:** `pop_head_req_tid`.

**Output data:** `pop_head_resp_valid`, `pop_head_resp_success`, `pop_head_resp_fail_reason`.

**Pseudo code:**
```
popHead(tid) -> (success, fail_reason):
    entry = data[head[tid]]

    // FAILURE CASE 1: bpu_history_valid still set
    if entry.bpu_history_valid:
        ftqStatus[tid] = Invalid
        return (false, 0)                      // entry NOT removed

    // Remove entry
    old = head[tid]
    head[tid] = next[old]
    valid[old] = 0
    count[tid]--
    if count[tid] == 0:
        tail[tid] = INVALID

    // Update head register
    if count[tid] > 0:
        // 1-cycle SRAM read bubble: ftq_head_valid deasserted this cycle
        // New head data available next cycle
    else:
        ftq_head_valid[tid] = 0

    return (true, 0)
```

**Failure semantics:**

| Case | Cause | Entry Removed? | FTQ State | Fetch Action |
|------|-------|:---:|-----------|-------------|
| 1 | `bpu_history_valid == 1` | No | → Invalid | `bacResteer()` → BAC squash |

**Timing:** Combinational response in same cycle as request. After successful pop, 1-cycle bubble where `ftq_head_valid` is deasserted while new head is read from SRAM.

### 4.4 Squash

**Description:** Full invalidation of all fetch targets for a thread. Called by BAC after `squashBpuHistories()`.

**Trigger:** `ftq_squash[tid] == 1` from BAC.

**Pre-condition:** `squashBpuHistories()` has already been called (all `bpu_history_valid` flags cleared).

**Input data:** `tid` (from signal index).

**Output data:** `ftqStatus[tid] = Valid`, `ftq_head_valid[tid] = 0`.

**Pseudo code:**
```
squash(tid):
    head[tid] = INVALID
    tail[tid] = INVALID
    count[tid] = 0
    ftqStatus[tid] = Valid
    ftq_head_valid[tid] = 0
    // Background FSM: walk from old head, clear valid[] bits
```

**Timing:** 1 cycle (pointer reset). Background FSM frees entries over multiple cycles. Highest priority control signal — overrides invalidate.

**Recovery latency (BAC-initiated squash):**

| Cycle | Event | FTQ State |
|-------|-------|-----------|
| N | BAC asserts `ftq_squash` | Valid (empty) |
| N+1 | BAC transitions to Running | Valid (empty) |
| N+2 | First new FTQ enqueued via `bac_to_ftq` | Valid (1 entry) |

### 4.5 Invalidate

**Description:** Mark FTQ as `Invalid` without clearing entries. Called by Fetch to immediately block consumption.

**Trigger:** `ftq_invalidate[tid] == 1` from Fetch's `bacResteer()`.

**Pre-condition:** None (idempotent — no-op if FTQ already Invalid or empty).

**Input data:** `tid` (from signal index).

**Output data:** `ftqStatus[tid] = Invalid` (if non-empty), `ftq_head_valid[tid] = 0`.

**Pseudo code:**
```
invalidate(tid):
    if count[tid] > 0:
        ftqStatus[tid] = Invalid
    // No-op if queue is empty
```

**Timing:** Immediate (same cycle). BAC must later call `squash()` to clear entries and restore `Valid`.

**Recovery latency (Fetch-initiated invalidate→squash):**

| Cycle | Event | FTQ State |
|-------|-------|-----------|
| N | Fetch: popHead failure → `ftq_invalidate` | Invalid |
| N+1 | BAC: `squashBpuHistories()` + `ftq_squash` | Valid (empty) |
| N+2 | BAC transitions to Running | Valid (empty) |
| N+3 | First new FTQ enqueued | Valid (1 entry) |

### 4.6 Clear Head History

**Description:** Clear `bb_idx` and `bpu_history_valid` on the head entry. Called by Fetch before `popHead()` on a correctly-predicted fetch target.

**Trigger:** `ftq_clear_head_history[tid] == 1` from Fetch.

**Pre-condition:** `count[tid] > 0`.

**Input data:** `tid` (from signal index).

**Output data:** Head entry's `bpu_history_valid = 0`, `bb_idx = 0`.

**Pseudo code:**
```
clear_head_history(tid):
    data[head[tid]].bpu_history_valid = 0
    data[head[tid]].bb_idx = 0
```

**Timing:** Same cycle. After this, `popHead()` can succeed (Failure Case 1 no longer applies).

### 4.8 Get Oldest BPU Anchor

**Description:** Find the oldest entry with `bpu_history_valid == True`. Used by `squashBpuHistories()` for O(1) bulk squash via `squash_to()`.

**Trigger:** `ftq_anchor_req[tid] == 1` from BAC.

**Pre-condition:** None.

**Input data:** `tid` (from signal index).

**Output data:** `ftq_anchor_idx` (BasicBlockIdxWidth) — the `bb_idx` of the head entry (O(1) read). Non‑branch entries inherit the most recent branch entry's `bb_idx`, so head's `bb_idx` is always the oldest anchor. Returns `INVALID` if the FTQ is empty.

**Pseudo code:**
```
get_oldest_bpu_anchor(tid) -> bb_idx:
    if head[tid] == INVALID:
        return INVALID
    return data[head[tid]].bb_idx  // O(1) — bb_idx propagation ensures correctness
```

**Timing:** O(1) common case (head entry typically has `bpu_history_valid == True`). O(count[tid]) worst case if head entries have been cleared by `clear_head_history()`.

### 4.9 Query Operations

| Operation | Output | Logic |
|-----------|--------|-------|
| `isFull(tid)` | `ftq_full[tid]` | `count[tid] >= FTQSize` |
| `isEmpty(tid)` | `ftq_empty[tid]` | `count[tid] == 0` |
| `isReady(tid)` | `ftq_ready[tid]` | `ftqStatus[tid] != Invalid` |
| `isHeadReady(tid)` | `ftq_head_ready[tid]` | `ftqStatus[tid] != Invalid && count[tid] > 0` |
| `numFreeEntries(tid)` | — | `FTQSize - count[tid]` |
| `size(tid)` | `ftq_entry_count` | `count[tid]` |

All combinational (0-cycle latency).

### 4.10 Reset

**Description:** Full reset of FTQ state for a thread. Called during initialization and thread removal.

**Trigger:** BAC's `clearStates()` / `resetStage()`.

**Pseudo code:**
```
resetState(tid):
    head[tid] = INVALID
    tail[tid] = INVALID
    count[tid] = 0
    ftqStatus[tid] = Valid
    ftq_head_valid[tid] = 0
```

**Timing:** 1 cycle. After reset, FTQ is Valid and empty, ready to accept new entries.

---

## 5. Control FSM — States, Transitions, and Actions

The FTQ control FSM is per-thread (`ftqStatus[tid]`). It has 2 states with well-defined transition rules.

### 5.1 State Definitions

| State | Encoding | count | ftq_head_valid | ftq_ready | Description |
|-------|:---:|:---:|:---:|:---:|-------------|
| **Valid** | `1` | ≥ 0 | 1 (if count>0) | 1 | Normal operation. BAC can insert; Fetch can read/pop head |
| **Invalid** | `0` | ≥ 0 | 0 | 0 | Frozen. No consumption allowed. Entries may still exist in SRAM (awaiting BAC squash) |

### 5.2 Complete Transition Table

| # | Current State | Event / Condition | Next State | Actions | Source |
|---|:---:|---|:---:|---|---|
| T1 | Valid | `ftq_squash[tid]` | Valid | head=INVALID, tail=INVALID, count=0, ftq_head_valid=0; background FSM frees valid[] bits | BAC |
| T2 | Invalid | `ftq_squash[tid]` | Valid | head=INVALID, tail=INVALID, count=0, ftq_head_valid=0; background FSM frees valid[] bits | BAC |
| T3 | Valid | `ftq_invalidate[tid]` && count>0 | Invalid | ftq_head_valid=0 | Fetch |
| T4 | Valid | `ftq_invalidate[tid]` && count==0 | Valid | (no-op) | Fetch |
| T5 | Invalid | `ftq_invalidate[tid]` | Invalid | (no-op, idempotent) | Fetch |
| T6 | Valid | popHead() && bpu_history_valid==1 | Invalid | ftq_head_valid=0; entry NOT removed | Fetch |
| T7 | Valid | popHead() && bpu_history_valid==0 | Valid | Remove head entry; if count>0: 1-cycle SRAM bubble; if count==0: ftq_head_valid=0 | Fetch |
| T8 | Invalid | popHead() | Invalid | (blocked — ftq_head_valid already 0) | Fetch |
| T9 | Valid | `resetState()` | Valid | head=INVALID, tail=INVALID, count=0, ftq_head_valid=0 | BAC init |
| T10 | Valid | insert() && count==0 | Valid | head=new_idx, ftq_head_reg=data (forwarded), ftq_head_valid=1 | BAC |
| T11 | Valid | insert() && count>0 | Valid | tail link updated; ftq_head_reg unchanged | BAC |

### 5.3 Transition Priority (Same-Cycle Arbitration)

When multiple control signals arrive in the same cycle:

```
Priority: ftq_squash > ftq_invalidate > popHead > insert
```

| Concurrent Signals | Winner | Result |
|---|---|---|
| ftq_squash + ftq_invalidate | ftq_squash | → Valid (empty) |
| ftq_squash + popHead | ftq_squash | → Valid (empty), popHead ignored |
| ftq_squash + insert | ftq_squash | → Valid (empty), insert ignored |
| ftq_invalidate + insert | ftq_invalidate | → Invalid; insert blocked (BAC gates on ftq_ready) |
| popHead + insert | Both | popHead removes head; insert adds at tail (independent) |

### 5.4 State-Dependent Behavior Summary

| Operation | Valid | Invalid |
|-----------|:---:|:---:|
| insert() | OK | Blocked (BAC gates on ftq_ready) |
| readHead() | OK (if count>0) | Blocked (ftq_head_valid=0) |
| popHead() | OK if bpu_history_valid==0; else → Invalid | Blocked |
| clear_head_history() | OK | No-op (ftq_head_valid=0) |
| get_oldest_bpu_anchor() | OK | OK (walks stale entries) |
| ftq_full output | count >= FTQSize | count >= FTQSize |
| ftq_ready output | 1 | 0 |
| ftq_head_ready output | count > 0 | 0 |

### 5.5 Recovery Sequences

Each non-Valid state requires a specific sequence to return to normal operation:

**Invalid → Valid** (must go through BAC squash):
```
Invalid ──[BAC: squashBpuHistories()]──▶ Invalid ──[BAC: ftq_squash]──▶ Valid (empty)
```
Latency: 2 cycles (squashBpuHistories + squash). BAC resumes prediction on cycle N+2 after entering Invalid.

**Any → Valid** (direct via squash or reset):
```
Any ──[BAC: ftq_squash]──▶ Valid (empty)
Any ──[resetState()]──▶ Valid (empty)
```
Latency: 1 cycle.

---

## 6. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `FTQSize` | 8 | Total FTQ entries (shared across threads via StorageManager). Practical range: 4–16. Sizing formula: `FTQSize >= BPU_latency * maxFTPerCycle` |
| `MaxThreads` | 1 | Maximum hardware threads |
| `PCStateWidth` | 64 | Fixed-width PC encoding (RV64) |
| `BasicBlockIdxWidth` | 8 | Universal checkpoint index width (`log2(StorageManagerDepth+1)`) |
| `fetchTargetWidth` | 32 | Maximum fetch target size in bytes |
| `maxFTPerCycle` | 4 | Maximum fetch targets produced per cycle by BAC |
| `maxTakenPredPerCycle` | 1 | Maximum taken predictions per cycle |

---

## 7. FTQ Entry Lifecycle

```
BAC creates FetchTarget(start_pc, bb_idx)
    │
    │ BAC finalize() + insert()
    ▼
┌─────────────────────────────────────────────┐
│  Enqueued (in FTQ)                          │
│  bpu_history_valid = 1                      │
│                                             │
│  ┌──────────────┐   ┌───────────────────┐   │
│  │ clear_head_  │   │ popHead failure   │   │
│  │ history()    │   │ (Case 1 or 2)     │   │
│  │ (normal      │   │ → Invalid         │   │
│  │  match)      │   │ → bacResteer()    │   │
│  └──────┬───────┘   └─────────┬─────────┘   │
│         │                     │             │
│         ▼                     ▼             │
│  bpu_history_valid = 0    FTQ → Invalid    │
│  popHead() succeeds       BAC → squash()   │
│         │                     │             │
└─────────┼─────────────────────┼─────────────┘
          ▼                     ▼
     Entry removed         All entries cleared
     (release_head)        (squash)
```

---

## 8. Head Register Update Truth Table

Priority: squash > popHead failure > popHead success > insert > invalidate.

| squash | popHead success | popHead fail | insert | invalidate | count_next | ftq_head_valid_next | ftq_head_reg_next |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| 1 | X | X | X | X | 0 | 0 | don't-care |
| 0 | 1 | 0 | 0 | 0 | count-1 | count>0 ? pending SRAM read : 0 | count>0 ? SRAM read pending : don't-care |
| 0 | 1 | 0 | 1 | 0 | count | count>0 ? pending or forward : 0 | count>0 ? pending or forward : don't-care |
| 0 | 0 | 1 | X | 0 | count/count-1 | 0 | don't-care |
| 0 | 0 | 0 | 1 | 0 | count+1 | count==1 ? 1 (forward) : ftq_head_valid | count==1 ? bac_to_ftq data : ftq_head_reg |
| 0 | 0 | 0 | 0 | 1 | count | count>0 ? 0 : ftq_head_valid | count>0 ? don't-care : ftq_head_reg |
| 0 | 0 | 0 | 0 | 0 | count | ftq_head_valid | ftq_head_reg |

Key rules:
- After successful `popHead()` with entries remaining: 1-cycle SRAM read bubble, then `ftq_head_valid` re-asserted.
- After successful `popHead()` emptying the queue: `ftq_head_valid` stays deasserted until new insert.
- Insert into empty queue: data forwarded from `bac_to_ftq`, no SRAM read needed.

---

## 9. Critical Paths

1. **FTQ head read → Fetch I-cache access** — `start_pc` from `ftq_head_reg` must be available early for I-cache lookup. The registered head buffer avoids SRAM read latency on the critical path.
2. **popHead failure → bacResteer → FTQ invalidate** — Must complete within one cycle (combinational path within Fetch).
3. **ftq_full → BAC FTQFull transition** — Full signal must be available before BAC begins next prediction (combinational from counter).

---

## 10. Clock Gating

| State | Clock Gate? | Rationale |
|-------|:---:|-----------|
| Valid + count == 0 | Yes | No active entries |
| Valid + count > 0 | No | Fetch may read at any time |
| Invalid + count > 0 | No | SRAM entries needed by `squashBpuHistories()` |
| Invalid + count == 0 | Yes | No active entries |

Control: `gate_clock[tid] = (ftqStatus == Valid && count == 0) || (ftqStatus == Invalid && count == 0)`

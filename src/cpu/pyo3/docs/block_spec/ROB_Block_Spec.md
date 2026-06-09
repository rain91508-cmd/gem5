# ROB — Block-Level Specification

**Block:** ROB (Reorder Buffer)
**Scope:** Per-thread circular buffer holding all in-flight instructions in program order for the O3 CPU pipeline
**Parent Spec:** [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md) (Sections 2.8, 3.3.4, 3.3.12, 3.3.14, 3.3.22, 3.4.15, 3.4.16, 5.1)

---

## 1. Block Overview

The Reorder Buffer (ROB) is the central ordering structure of the O3 pipeline. It holds every in-flight instruction from rename to commit in strict program order, enabling precise exceptions, in-order retirement, and squash-based recovery. Each ROB entry tracks the instruction's status (issued, executed, commit-ready), destination register mappings (for commit-time state update and squash-time rename-map restoration), and fault information.

The ROB is organized as **per-thread circular SRAM ring buffers** with head and tail pointers. This is a deliberate hardware deviation from gem5, which uses `std::list<DynInstPtr>` per thread ([rob.hh:289](file:///home/cp/gem5/src/cpu/o3/rob.hh#L289)). The circular SRAM design provides deterministic area, O(1) head/tail access, and natural wrapping behavior required by hardware. This aligns with the top-level spec's recommendation at Section 2.8 ([HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md)): "A hardware implementation should use a circular SRAM-based ring buffer with head/tail pointers."

**Primary operations:**

| Operation | Caller | Purpose |
|-----------|--------|---------|
| **Insert** | Rename | Allocate entry at tail on instruction rename |
| **Read head** | Commit | Inspect head instruction for commit eligibility |
| **Retire** | Commit | Dequeue head instruction after successful commit |
| **WB update** | Writeback | Mark instruction complete, write results/faults |
| **Clear canCommit** | Commit | Clear canCommit on non-speculative instruction at head pending execution |
| **Squash** | Commit | Invalidate all instructions younger than squash point |
| **ROB walk** | Rename | Sequential read of entries for squash recovery |
| **Free-entry query** | Rename | Combinational read of available capacity |
| **Back-pressure** | Rename | Stall when ROB full; propagate stall to Decode |

---

## 2. Detailed Functionality

### ROB at a Glance

**Physical structure:** Per-thread circular SRAM ring buffer with `head_ptr[tid]`, `tail_ptr[tid]`, and `count[tid]`. Total capacity `ROBSize` entries, shared among threads per SMT policy. Entry width ~639 bits (baseline) or ~383 bits (with sparse misc-val SRAM).

**Primary operations and callers:**

| Operation | Caller | SRAM Access | Latency |
|-----------|--------|-------------|---------|
| Insert | Rename | Write at tail | Combinational (same-cycle) |
| Read head | Commit | Read at head | Combinational (same-cycle) |
| Retire | Commit | Advance head ptr | Combinational (same-cycle) |
| WB update | Writeback | Write (associative by seqnum) | 0–1 cycles (lookup-dependent) |
| Clear canCommit | Commit | Write at head ptr | Combinational (same-cycle) |
| Squash invalidation | Commit | Write walk tail→head | Multi-cycle: `ceil(N/SquashWidth)` |
| Recovery walk | Rename | Read walk squash-pt→tail | Multi-cycle: `ceil(N/SquashWidth)` |
| Free-entry query | Rename | Read count register | Combinational (same-cycle) |
| Find by seqnum | Commit | Read (associative) | 0–1 cycles (lookup-dependent) |

**Interface connections:**

```
Rename ──insert──→ ROB ──head_inst──→ Commit
Rename ←─free/empty─ ROB ←─retire/squash── Commit
  IEW ──WB update──→ ROB
Rename ←─recovery walk─ ROB ←─squash walk req── Rename
```

**Minimum SRAM ports:** 2R/3W (or 2R/2W with half-cycle time-multiplexing). Half-cycle schedule: writes in first half-cycle, reads in second half-cycle.

**ROB entry lifecycle:** An instruction's ROB entry progresses through the following stages:

| Stage | Event | Entry state | Pointer movement |
|-------|-------|-------------|------------------|
| 1. Insert | Rename writes at `tail_ptr` | `status=InROB`, `can_commit=0/1`, `executed=0/1` | `tail_ptr` advances, `count` increments |
| 2. WB update | Writeback marks entry complete | `status=CanCommit`, `can_commit=1`, `executed=1` | No pointer movement |
| 3. Commit | Commit reads head, retires | Entry deallocated | `head_ptr` advances, `count` decrements |

Alternative paths: (a) NOPs skip stage 2 (flags set at insert); (b) non-speculative instructions may have `can_commit` cleared and re-asserted between stages 2 and 3; (c) squashed entries have `status=Squashed`, `can_commit=1` set during squash walk and are drained at stage 3 without architectural effect.

### 2.1 Circular Buffer Organization

Each thread owns a logically independent circular buffer with the following pointers:

| Pointer | Width | Description |
|---------|-------|-------------|
| `head_ptr[tid]` | log2(ROBSize) | Index of the oldest (next-to-commit) entry |
| `tail_ptr[tid]` | log2(ROBSize) | Index of the next free slot for insertion |
| `count[tid]` | log2(ROBSize+1) | Number of occupied entries for this thread |

**Full condition:** `count[tid] == maxEntries[tid]`
**Empty condition:** `count[tid] == 0`

The buffer wraps naturally: after writing to slot `ROBSize-1`, `tail_ptr` returns to `0`. The SRAM array is indexed by `[head_ptr .. tail_ptr-1]` (modular). The last valid entry is at `(tail_ptr[tid] - 1) mod ROBSize`.

> **Degenerate case:** When `head_ptr[tid] == tail_ptr[tid]`, the buffer could be either empty or full. The `count[tid]` register disambiguates: `count == 0` means empty, `count == maxEntries[tid]` means full. This is the standard circular buffer resolution — the `count` register is required precisely because the pointer equality alone is ambiguous.

> **Reset behavior:** On reset (e.g., power-on, thread takeover, or drain), only the per-thread pointers and counts are reset — `head_ptr[tid]`, `tail_ptr[tid]`, `count[tid]`, `rob_status[tid]`, `done_squashing[tid]`, and `squash_it[tid]` are cleared (set to 0). In particular, `count[tid] ← 0` on power-on reset and thread takeover ensures the empty-buffer state is correctly established — the `count` register must be explicitly initialized to 0 by the reset logic, not left undefined. Both `head_ptr[tid]` and `tail_ptr[tid]` are initialized to 0 on reset — the specific value is arbitrary since `count[tid] = 0` ensures the buffer is empty regardless of pointer values, but 0 is the natural choice for hardware simplicity. The SRAM entry contents are **not** zeroed — the head/tail/count bounds are sufficient to prevent stale data from being read, since entries outside `[head_ptr .. tail_ptr-1]` are implicitly free. This matches gem5's `resetState()` ([rob.cc:104-119](file:///home/cp/gem5/src/cpu/o3/rob.cc#L104-L119)) which resets `threadEntries[tid] = 0`, `squashIt`, `squashedSeqNum`, `doneSquashing`, and `numInstsInROB = 0` but does not modify `instList[]` contents. A hardware implementation may optionally add a per-entry valid bit for debug, but it is not required for functional correctness.

> **SMT partitioning:** In multi-threaded mode, the total ROB capacity (`ROBSize`) is divided among threads according to `robPolicy`. Each thread's `maxEntries[tid]` caps its occupancy. The pointers and counts are per-thread, but the underlying SRAM is shared. See Section 2.9 for policy details and SRAM addressing.

### 2.2 Entry Allocation (Insert)

When Rename has valid instructions to insert:

```
assert(!rob_is_full[tid])
for i in 0 .. InsertWidth-1:
    slot ← tail_ptr[tid]
    rob_entry[slot] ← rob_insert_inst[i]
    rob_entry[slot].status ← InROB
    rob_entry[slot].executed ← rob_insert_set_executed[i]
    rob_entry[slot].can_commit ← rob_insert_set_can_commit[i]
    youngest_seqnum[tid] ← rob_insert_inst[i].seqnum
    tail_ptr[tid] ← (tail_ptr[tid] + 1) mod ROBSize
    count[tid] ← count[tid] + 1
```

- **Bandwidth:** Up to `InsertWidth` instructions per cycle per thread, where `InsertWidth = min(MaxWidth, RenameWidth)`. The insert interface carries up to `InsertWidth` `rob_insert_inst` bundles per cycle. In gem5, Rename processes up to `renameWidth` instructions per cycle; the ROB insert bandwidth must match.
- **Ack:** The ROB asserts `rob_insert_ack[i]` in the same cycle for each successfully inserted instruction slot.
- **`youngest_seqnum` update:** On each insert, `youngest_seqnum[tid]` is updated to the inserted instruction's sequence number. This replaces the gem5 mechanism where Commit updates `youngestSeqNum[tid]` during `getInsts()` ([commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)). Since this spec deviates by having Rename insert directly (Section 7.2), the ROB is the natural owner of this state. Commit reads `rob_youngest_seqnum[tid]` (Section 3.6) for squash validation: a squash from IEW is only accepted if `squashedSeqNum <= youngestSeqNum[tid]` ([commit.cc:788](file:///home/cp/gem5/src/cpu/o3/commit.cc#L788)).

> **`youngest_seqnum` dual-writer arbitration:** The ROB updates `youngest_seqnum[tid]` on each insert (this section). Commit may also need to update it during squash processing (e.g., setting it to the squash point sequence number or `lastCommittedSeqNum` on `squashAll`). The arbitration rule is: **Commit's squash-time update takes priority over the ROB's insert-time update in the same cycle.** This is implemented by a write-enable mux: when `rob_squash_req` is asserted, Commit's value is written; otherwise, the insert value is written. Since squash stalls Rename (via `bc_rob_squashing`), no insert occurs during active squash processing, so the dual-writer conflict window is limited to the single cycle when squash is initiated while an insert is also in flight. In that cycle, the squash update takes priority because the inserted instruction will be squashed anyway.
>
> **C++ validation of `youngest_seqnum` ownership and update scenarios:** In gem5, `youngestSeqNum[tid]` is owned by Commit ([commit.hh:428](file:///home/cp/gem5/src/cpu/o3/commit.hh#L428)), not the ROB. It is updated in three scenarios: (1) on ROB insertion via `getInsts()` at [commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318), (2) on IEW squash at [commit.cc:818](file:///home/cp/gem5/src/cpu/o3/commit.cc#L818) where it is set to `squashed_inst` (the squash-causing instruction's seqnum), and (3) on `squashAll()` at [commit.cc:515](file:///home/cp/gem5/src/cpu/o3/commit.cc#L515) where it is reset to `lastCommitedSeqNum[tid]`. This spec deviates by moving ownership to the ROB (since Rename inserts directly, per Section 7.2), but the three update scenarios remain: (1) insert-time update maps to the ROB's insert logic, (2) IEW squash update maps to Commit writing via `rob_squash_req`, and (3) `squashAll` update maps to Commit writing `lastCommittedSeqNum` via the same squash interface. The dual-writer arbitration rule ensures that Commit's squash-time writes (scenarios 2 and 3) take priority over the ROB's insert-time write (scenario 1) in the conflict cycle.
>
> **Hardware implementation note:** The write-enable mux for `youngest_seqnum` must resolve in the same cycle as the squash request. Since `rob_squash_req` is a combinational signal from Commit, the mux select is available early in the cycle. The `youngest_seqnum` register is written at the rising edge with the selected value. No additional pipeline stages are needed — the arbitration is a single mux before the register write port.

> **`youngest_seqnum` update scenarios (consolidated):**

| # | Scenario | Trigger | Value written | Priority |
|---|----------|---------|---------------|----------|
| 1 | ROB insert | `rob_insert_req_valid` asserted | `rob_insert_inst[i].seqnum` | Lowest (overridden by scenarios 2/3 in same cycle) |
| 2 | IEW squash | `rob_squash_req` asserted (IEW-initiated) | `rob_squash_seqnum` (squash-causing instruction's seqnum) | Highest (Commit squash priority) |
| 3 | `squashAll` | `rob_squash_req` asserted (thread exit/reset) | `lastCommittedSeqNum[tid]` | Highest (Commit squash priority) |

Scenarios 2 and 3 both use the `rob_squash_req` interface — the ROB cannot distinguish them. Commit drives the appropriate seqnum value on `rob_squash_seqnum` depending on the squash type. The dual-writer arbitration rule ensures Commit's value wins over the insert value in the conflict cycle.

- **`rob_insert_set_can_commit[i]` — early commit-ready flag:** Asserted at rename time (same cycle as insert, no separate pipeline stage required) for instructions that must be marked commit-ready early. The IEW determines the instruction type during dispatch and asserts this flag on the insert interface; the ROB writes it to the entry in the same cycle as insertion. Used for two categories:
  1. **Instructions that bypass IQ entirely (NOPs):** NOPs call `setIssued()`, `setExecuted()`, and `setCanCommit()` at dispatch time ([iew.cc:1050-1056](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1050-L1056)) and are **never inserted into the IQ** (`add_to_iq = false`). Since they never issue, execute, or go through writeback, they never receive WB→ROB updates. The `rob_insert_set_can_commit` flag combined with `rob_insert_set_executed` (see below) are the **only** mechanism by which NOPs become commit-eligible — without both flags, a NOP would remain stuck at the ROB head forever.
  2. **Non-speculative instructions that DO go through writeback (store conditionals, barriers, general non-speculative ops):** These call `setCanCommit()` at dispatch time ([iew.cc:1035-1076](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1035-L1076)) but are inserted into the IQ's non-speculative queue and eventually execute and go through writeback (which sets `setExecuted()`). The insert-time `rob_insert_set_can_commit` flag provides early commit-readiness; the WB→ROB update (Section 2.5) writes `executed = 1` and may re-assert `can_commit = 1`. The insert-time flag is an early enable, not a full bypass — these instructions still receive the WB→ROB `set_completed` update.

- **`rob_insert_set_executed[i]` — immediate execution flag:** Asserted at insert time for instructions that are considered "already executed" and bypass the IQ entirely. **Only NOPs** use this path in gem5 ([iew.cc:1054-1055](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1054-L1055)). When `rob_insert_set_executed[i] = 1`, the ROB entry's `executed` flag is set to 1 at insert time and **no subsequent WB→ROB update will ever arrive** for this instruction. When `rob_insert_set_can_commit[i]` is also asserted (as it must be for NOPs), the instruction is immediately commit-eligible from the moment of insertion.

> **`rob_insert_set_executed` assertion responsibility:** The IEW determines at dispatch time which instructions bypass the IQ and asserts `rob_insert_set_executed` accordingly. The ROB does not validate that only NOPs have this flag set — it trusts the IEW/Rename assertion. If `rob_insert_set_executed = 1` is incorrectly asserted for a non-NOP instruction, that instruction will never receive a WB→ROB update and will remain at the ROB head with `executed = 1` but potentially incorrect result data. This is a design-time correctness constraint, not a runtime check.

> **IEW→Rename feedback path for `rob_insert_set_can_commit` / `rob_insert_set_executed`:** In gem5, `setCanCommit()` and `setExecuted()` are called during IEW dispatch (`IEW::dispatchInsts()`, [iew.cc:991+](file:///home/cp/gem5/src/cpu/o3/iew.cc#L991)), which reads instructions from the `fromRename` queue that Rename writes to. The dispatch decisions (NOP bypass, non-speculative marking) happen in IEW, after Rename has processed the instruction. In the HW spec, Rename inserts directly into the ROB (Section 7.2), so the IEW-determined flags must be communicated from IEW back to Rename within the same cycle for the flags to be available at insert time. This requires a **combinational feedback path from IEW→Rename**: IEW evaluates instruction type during dispatch and drives `rob_insert_set_can_commit[i]` / `rob_insert_set_executed[i]` on the insert interface, which Rename uses combinationally when asserting `rob_insert_req_valid[i]`. The pipeline flow is:
>
> 1. Rename processes the instruction and determines the insert slot.
> 2. IEW dispatch evaluates the instruction type (NOP, non-speculative, barrier, etc.) combinationally.
> 3. IEW drives the `rob_insert_set_can_commit[i]` / `rob_insert_set_executed[i]` flags back to Rename.
> 4. Rename asserts `rob_insert_req_valid[i]` with the IEW-provided flags on the insert interface.
> 5. The ROB writes the entry with the flags in the same cycle.
>
> This feedback path is combinational (same-cycle) and must close within the write phase of the half-cycle access schedule (Section 2.11.2). The critical path is: IEW instruction type decode → flag assertion → Rename insert valid assertion → ROB entry write. An alternative implementation that avoids the same-cycle feedback is to have IEW write these flags via a dispatch-time ROB update (using the WB port) in the cycle after insert, but this adds 1 cycle of latency for NOP commit eligibility and requires an additional SRAM write port access. The same-cycle combinational feedback approach is preferred for minimum latency.
>
> **`INSERT_FLAG_LATENCY` design parameter:** The critical path length of the IEW→Rename combinational feedback is captured by the `INSERT_FLAG_LATENCY` design parameter (Section 6). When `INSERT_FLAG_LATENCY = 0` (default), the combinational feedback path is used. When `INSERT_FLAG_LATENCY = 1`, the flags are pipelined: IEW writes them via the WB→ROB update port in the cycle after insert, adding 1 cycle of latency for NOP commit eligibility. For high-frequency designs (>1.5 GHz) where the combinational path cannot close timing, `INSERT_FLAG_LATENCY = 1` should be used. The estimated IPC impact is ~1% (engineering estimate, not validated against workload data) due to the 1-cycle delay for NOP commit eligibility.
>
> **`INSERT_FLAG_LATENCY = 1` pipelined fallback protocol:** When `INSERT_FLAG_LATENCY = 1`, the IEW→Rename combinational feedback path is replaced with a 1-cycle pipelined update. The cycle-by-cycle protocol is:
>
> | Cycle | IEW | Rename | ROB |
> |-------|-----|--------|-----|
> | N | Decode instruction type; determine `set_can_commit` / `set_executed` flags | Insert instruction with `can_commit = 0`, `executed = 0` (flags not yet available) | Entry written at `tail_ptr`; `status ← InROB`; `can_commit ← 0`; `executed ← 0` |
> | N+1 | — | — | IEW drives `wb_rob_update_set_can_commit = 1` and/or `wb_rob_update_set_completed = 1` via WB→ROB update port (Section 2.5); ROB performs associative lookup by seqnum; entry updated: `can_commit ← 1`, `executed ← 1` (for NOPs), `status ← CanCommit` |
>
> Key implications of `INSERT_FLAG_LATENCY = 1`:
> - **NOPs cannot commit in the same cycle as insertion.** A NOP inserted in cycle N is not commit-eligible until cycle N+1 when the WB port update arrives. This adds 1 cycle of latency to NOP commit eligibility. Since NOPs are infrequent (typically <5% of dynamic instructions), the IPC impact is estimated at ~1%.
> - **Non-speculative instructions are unaffected.** These already go through writeback, so the 1-cycle delay for the insert-time flag is transparent — the WB update that sets `executed = 1` and re-asserts `can_commit = 1` arrives at the normal WB latency anyway.
> - **The WB→ROB update port is used for the pipelined flag write.** This consumes one WB update slot per NOP/non-speculative instruction in cycle N+1. The WB port bandwidth must account for this additional traffic. In the worst case, if all `InsertWidth` instructions in a cycle are NOPs, `InsertWidth` WB update slots are consumed in the next cycle, reducing available WB bandwidth for completing instructions.
> - **Rename does not stall.** The insert proceeds normally in cycle N with `can_commit = 0` and `executed = 0`. The flags are corrected in cycle N+1 without Rename involvement.

> **gem5 deviation:** In gem5, `rob->insertInst(inst)` is called by **Commit** inside `Commit::getInsts()` ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)), not by Rename. This spec consolidates both the free-entry query and insertion into a single Rename→ROB interface, eliminating one cycle of pipeline latency and the indirection through Commit. **Commit is never a producer of insert signals** — the `rob_insert_req_valid`, `rob_insert_set_can_commit`, and `rob_insert_set_executed` signals are driven exclusively by Rename (with IEW determining the instruction type at dispatch time). This is a deliberate architectural boundary: Commit consumes ROB state (head read, retire) and issues control operations (squash, clear canCommit), but never writes ROB entries.

### 2.3 Head/Tail Management

#### 2.3.1 Head Pointer

The head pointer advances when Commit issues `rob_retire_req`:

```
assert(count[tid] > 0)
assert(rob_entry[head_ptr[tid]].can_commit)
head_ptr[tid] ← (head_ptr[tid] + 1) mod ROBSize
count[tid] ← count[tid] - 1
```

In SMT mode, the "global" head for Commit scheduling purposes is the oldest instruction across all active threads (lowest sequence number). The ROB exposes `rob_head_valid` and `rob_head_ready` per thread, and Commit selects the thread with the oldest committable instruction.

> **gem5 `updateHead()` / `updateTail()` global pointer maintenance:** In gem5, the ROB maintains global `head` and `tail` iterators that point to the oldest head and youngest tail across all threads. `updateHead()` ([rob.cc:386-419](file:///home/cp/gem5/src/cpu/o3/rob.cc#L386-L419)) scans all active threads after each `retireHead()` call, selecting the thread whose head instruction has the lowest sequence number. `updateTail()` ([rob.cc:422-450](file:///home/cp/gem5/src/cpu/o3/rob.cc#L422-L450)) scans all active threads during squash when the tail entry is affected, selecting the thread whose tail instruction has the highest sequence number. These global pointers are used by gem5's `canCommit()` to quickly check if any thread has a committable head.
>
> **Hardware deviation:** This spec eliminates the global head/tail pointers. Instead, the ROB exposes per-thread `rob_head_valid_per_thread[tid]`, `rob_head_ready_per_thread[tid]`, and `rob_can_commit` (OR-reduction of all threads' `rob_head_ready_per_thread`). Commit performs thread selection using per-thread head sequence numbers, replacing gem5's ROB-internal scan. This avoids a multi-thread associative comparison inside the ROB and moves the arbitration to Commit where it naturally belongs. The `rob_can_commit` signal (Section 3.6) replaces gem5's `ROB::canCommit()` ([rob.hh:163](file:///home/cp/gem5/src/cpu/o3/rob.hh#L163), [rob.cc:275-285](file:///home/cp/gem5/src/cpu/o3/rob.cc#L275-L285)) which iterates over all active threads checking `isHeadReady(tid)`.

#### 2.3.2 Tail Pointer

The tail pointer advances on insert (Section 2.2) and retreats on squash when the squashed range includes the tail entry. On squash:

```
if squash reaches tail:
    tail_ptr[tid] ← (index of first surviving entry past the squash point) mod ROBSize
    count[tid] ← count[tid] - num_squashed
```

Note: "first surviving entry past the squash point" is equivalent to "(index of last surviving entry + 1) mod ROBSize" — both formulations yield the same value. The former is used in Section 2.7.2 for consistency with the squash walk direction.

### 2.4 Status Tracking

Each ROB entry maintains a `status` field (2 bits), an `executed` flag (1 bit), and a `can_commit` flag (1 bit). The three fields track instruction progress independently:

```
Status values: InROB(0), CanCommit(1), Squashed(2)
executed: 0 = not yet executed, 1 = execution complete
can_commit: 0 = not yet commit-eligible, 1 = can be committed
```

> **Unused `status` encoding:** The 2-bit `status` field has 4 possible values (0–3), but only 3 are used. Value 3 is unused and should never occur during normal operation. For hardware implementations, it is recommended to treat value 3 as an error condition — either via a parity check on the `status` field or by gating the `status` decoder to prevent corruption from producing a value of 3. Alternatively, value 3 may be used for a debug state (e.g., "entry allocated but not yet written") if the implementation requires it.

The `can_commit` flag is an **independent boolean**, NOT derived from `status`. This matches gem5's `InstStatus` bitfield where `CanCommit`, `Executed`, and `Squashed` are independent bits that can be set simultaneously (e.g., a squashed entry has both `Squashed` and `CanCommit` set via `setSquashed()` and `setCanCommit()` at [rob.cc:343-345](file:///home/cp/gem5/src/cpu/o3/rob.cc#L343-L345)).

The head instruction is commit-eligible when `can_commit == true`. The `status` field tracks the instruction's lifecycle phase; the `can_commit` flag gates commit eligibility; the `executed` flag records whether execution completed (informational for the ROB, consumed by Commit for non-speculative dispatch decisions).

**Truth table — all valid `(status, executed, can_commit)` combinations:**

| status | executed | can_commit | Meaning | Set by |
|--------|----------|------------|---------|--------|
| InROB (0) | 0 | 0 | Freshly inserted, awaiting execution; OR non-speculative at head with canCommit cleared pending execution | Rename insert OR Commit clear canCommit (Section 2.6.3) |
| InROB (0) | 0 | 1 | Non-speculative instruction inserted with early commit-readiness (e.g., store conditional, barrier); awaiting execution | Rename insert with `rob_insert_set_can_commit = 1` |
| InROB (0) | 1 | 1 | Execution complete, ready to commit | WB→ROB update |
| CanCommit (1) | 1 | 1 | Explicitly marked commit-ready (non-speculative path) | WB→ROB update or Rename insert |
| Squashed (2) | X | 1 | Squashed entry draining through commit | Squash walk |
| Squashed (2) | X | 0 | Squashed but not yet drainable (transient) | Squash walk initial state |

> **Why `can_commit` is independent:** The gem5 `InstStatus` bitfield ([dyn_inst.hh:770-790](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L770-L790)) defines `Executed`, `CanCommit`, and `Squashed` as independent bits. A squashed instruction has both `Squashed` and `CanCommit` set — `setSquashed()` marks the entry invalid and `setCanCommit()` allows it to drain. `readyToCommit()` checks only the `CanCommit` bit ([dyn_inst.hh:779](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L779)). This spec's `can_commit` flag is equivalent to gem5's `status[CanCommit]`. The `status` field tracks lifecycle phase for debug/statistics; `can_commit` is the gate for commit eligibility. An entry with `can_commit == true` but `status == Squashed` is drained (retired without architectural effect) by Commit per Section 2.6.2.

> ⚠️ **Name collision note:** The per-entry `can_commit` field (1-bit boolean in each ROB entry, equivalent to gem5's `status[CanCommit]`) is distinct from the global `rob_can_commit` signal (1-bit OR-reduction of per-thread `rob_head_ready_per_thread[tid]`, equivalent to gem5's `ROB::canCommit()` method at [rob.cc:275-285](file:///home/cp/gem5/src/cpu/o3/rob.cc#L275-L285)). The per-entry field gates individual instruction commit eligibility; the global signal indicates whether any thread has a committable head. Do not conflate these two concepts.

| Field | Value | Set by | Meaning |
|-------|-------|--------|---------|
| `status = InROB` | 0 | Insert (Rename) | Instruction allocated, awaiting execution |
| `executed = 1` | — | WB→ROB update or Rename insert (NOPs) | Instruction has completed execution (gem5: `setExecuted()`) |
| `status = CanCommit` | 1 | WB→ROB update or Rename insert (non-speculative) | Explicitly marked commit-ready (gem5: `setCanCommit()`) |
| `can_commit = 1` | — | WB→ROB update or Rename insert | Instruction is eligible for commit (gem5: `status[CanCommit]`) |
| `can_commit = 0` | — | Commit clear canCommit (Section 2.6.3) | Non-speculative instruction at head, execution pending; canCommit cleared to prevent re-attempt until WB re-asserts it |
| `status = Squashed` | 2 | Squash logic | Marked for removal during squash |

> **gem5 alignment:** In gem5, `readyToCommit()` returns `status[CanCommit]` ([dyn_inst.hh:779](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L779)) — it checks only the `CanCommit` bit, not `Executed`. The `CanCommit` and `Executed` bits are independent status bits in gem5's `InstStatus` bitfield. This spec's `status` field encodes lifecycle phase as a discrete enum, while `can_commit` and `executed` are independent flags — matching gem5's multi-bit semantics. The `can_commit` flag in this spec is equivalent to gem5's `status[CanCommit]` checked by `readyToCommit()`, not to the ROB's `canCommit()` method which checks whether any thread has a commit-ready head.

### 2.5 WB→ROB Update

The writeback stage updates up to `MaxWidth` ROB entries per cycle. For each completing instruction, the ROB locates the entry by sequence number and writes:

- `status ← CanCommit` (via `wb_rob_update_set_can_commit`)
- `executed ← 1` (via `wb_rob_update_set_completed`)
- `can_commit ← 1` (via `wb_rob_update_set_can_commit`; independent flag — see Section 2.4 truth table)
- `fault ← wb_rob_update_fault` (if any)
- `dest_misc_reg_val ← wb_rob_update_misc_reg_val` (for misc register destinations)

> **Idempotent `can_commit` write:** For non-speculative instructions that had `can_commit` set at insert time (Section 2.2, category 2), the WB→ROB update re-asserts `can_commit = 1`. This is an idempotent (no-op) write — the flag was already set. The WB→ROB update also sets `executed = 1` and `status = CanCommit`, which are the meaningful state transitions for these instructions. The redundant `can_commit` write is harmless and avoids the need for the ROB to track whether an instruction was marked commit-ready at insert time.

> **Signal routing notes:** The WB→ROB interface bus (Section 3.7) carries several signals that are consumed by other pipeline stages but **not stored in the ROB entry**:
> - `wb_rob_update_dest_reg` and `wb_rob_update_result`: Pass through to IQ wakeup, Scoreboard, and PhysRegFile. The ROB already stores `phys_dest_reg` from rename-time insertion.
> - `wb_rob_update_branch_taken`, `wb_rob_update_branch_mispredict`: Consumed by IEW squash logic.
> - `wb_rob_update_effective_addr`: Consumed by LSQ for store forwarding.
>
> The **ROB entry fields** written by WB→ROB are: `status`, `executed`, `can_commit`, `fault`, and `dest_misc_reg_val`. All other signals on the bus are pass-through to their respective consumers and are detailed in Section 3.7.

The ROB performs an **associative lookup by sequence number** to find the target entry. In a circular SRAM design, this can be implemented as:

1. **Direct index computation:** If sequence numbers are assigned monotonically and the ROB is the sole allocator, the slot index is `(seqNum - base_seqNum) mod ROBSize`, where `base_seqNum` is the sequence number at the current head. This is O(1).
2. **CAM lookup:** A content-addressable memory tag array stores `seqNum` per slot. The WB update provides `wb_rob_update_seqnum` and the CAM returns the matching slot index. This is area-expensive but fully parallel.
3. **SRAM index array:** A secondary SRAM indexed by `(seqNum mod SeqNumRange)` maps sequence numbers to ROB slot indices. This trades area for O(1) lookup.

**Timing per approach:**

| Approach | Lookup Latency | Area Cost | Constraint |
|----------|---------------|-----------|------------|
| Direct index computation | 0 cycles (combinational subtraction + modular reduction) | Minimal (1 subtractor + 1 modulo) | Requires monotonic seqNums with known base; always correct after squash because squash removes a suffix (youngest entries), preserving contiguity of surviving entries from head to new tail |
| CAM lookup | 0 cycles (parallel match) | High (`ROBSize × SeqNumWidth` tag CAM) | No constraints on seqNum assignment; always works |
| SRAM index array | 0–1 cycles (0 if register-file index, 1 if SRAM read) | Medium (`SeqNumRange × log2(ROBSize)` SRAM) | Requires seqNum-to-index map maintenance on insert/squash; index must be updated on every insert and cleared on squash |

The recommended approach for hardware is (1) when the sequence number space and ROB size have a known relationship, or (3) otherwise. Approach (1) is preferred for single-thread or Partitioned SMT configurations where seqNums are contiguous within each thread's ROB region. For Dynamic SMT where entries from different threads interleave, approach (3) with per-thread index arrays is recommended. Approach (2) is not recommended for large ROBs due to area cost but **may be the best choice for small ROBs (≤64 entries)** where: (a) the `ROBSize × SeqNumWidth` tag CAM area is acceptable (e.g., 64 × 48 bits ≈ 384 bytes), (b) the O(1) parallel lookup provides the best timing with no dependency on seqNum contiguity, and (c) the CAM eliminates the need for index maintenance on insert/squash. For ROBs in the 65–128 entry range, approach (3) with a per-thread SRAM index array is preferred as a compromise between area and lookup latency.

> **Lookup hardware sharing:** The same associative lookup hardware (CAM tag array, direct-index subtractor, or SRAM index array) should be shared between all three operations that require seqnum-to-slot resolution: (1) WB→ROB update (Section 2.5), (2) `rob_find_req` (Section 2.12), and (3) `rob_clear_can_commit` (Section 2.6.3, when the head_ptr short-circuit does not apply). These operations never occur simultaneously in the same half-cycle — WB updates and clear canCommit share write port 2 (time-multiplexed), and `rob_find_req` is infrequent and can be arbitrated on the same port. Sharing the lookup hardware reduces area by eliminating redundant tag storage or index arrays. The `rob_clear_can_commit` head_ptr short-circuit (Section 2.6.3) bypasses the shared lookup entirely, so it does not consume lookup bandwidth.

> **Lookup approach and WB→Commit same-cycle timing:** The WB→Commit same-cycle commit path (Section 2.11.2) requires the WB→ROB associative lookup to complete within the first half-cycle. Approach (1) direct-index computation and approach (2) CAM both achieve 0-cycle (combinational) lookup latency and are compatible with same-cycle commit. Approach (3) SRAM index array may require 1-cycle lookup latency (if the index array is a synchronous SRAM rather than a register file), which adds 1 cycle to the WB→Commit path — Commit sees WB updates in cycle N+1 instead of cycle N. When approach (3) is used with 1-cycle lookup latency, same-cycle commit of newly-completing instructions is not supported. The design parameter `WB_ROB_LOOKUP_LATENCY` (Section 6) captures this constraint: 0 for approaches (1)/(2), 1 for approach (3) with synchronous SRAM.
>
> **Frequency and ROB-size guidance for `WB_ROB_LOOKUP_LATENCY`:** Approach (1) direct-index computation requires a subtraction and modular reduction within the first half-cycle (~250 ps at 2 GHz). For small ROBs (≤64 entries), this is a 6-bit subtraction + 6-bit modulo — easily achievable. For large ROBs (>256 entries), this becomes a 9-bit subtraction + 9-bit modulo, which may not close timing at frequencies >1.5 GHz. **Recommendations:** (a) For ROBSize ≤ 64, use approach (2) CAM — area is acceptable, timing is best, no index maintenance. (b) For ROBSize 65–256 with frequency ≤1.5 GHz, use approach (1) direct index with `WB_ROB_LOOKUP_LATENCY = 0`. (c) For ROBSize > 256 or frequency >1.5 GHz, use approach (1) with `WB_ROB_LOOKUP_LATENCY = 1` (1-cycle pipelined lookup), or approach (3) SRAM index array. When `WB_ROB_LOOKUP_LATENCY = 1`, same-cycle commit of completing instructions is not supported — the estimated IPC impact is 1–3% for typical workloads.

**Decision flowchart for lookup approach selection:**

```
Is ROBSize ≤ 64?
  └─ Yes → Approach (2) CAM: area acceptable, best timing, no index maintenance
  └─ No → Is SMT policy Partitioned or single-thread?
       └─ Yes → Are seqNums guaranteed contiguous within each partition?
            └─ Yes → Approach (1) Direct index: O(1), minimal area
            └─ No  → Approach (3) SRAM index array
       └─ No (Dynamic/Threshold SMT) → Approach (3) SRAM index array with per-thread arrays
```

### 2.6 Commit Read and Retire

#### 2.6.1 Head Read

Commit queries the head instruction via `rob_read_head_req`:

```
entry ← rob_entry[head_ptr[tid]]
rob_head_inst ← entry
rob_head_valid ← (count[tid] > 0)
rob_head_ready ← entry.can_commit
```

The response is combinational — Commit can evaluate commit eligibility in the same cycle as the request. In gem5, `readyToCommit()` checks `status[CanCommit]`; this spec's `can_commit` flag is equivalent.

> **Disambiguating `can_commit = 0` at the head:** When Commit reads the head and observes `can_commit = 0`, the `executed` flag disambiguates the reason: (a) `executed = 0` means the instruction has not yet completed execution — Commit waits for the WB→ROB update to set `can_commit = 1`; (b) `executed = 1` with `can_commit = 0` should not occur in normal operation — if Commit previously cleared `can_commit` on a non-speculative instruction (Section 2.6.3), the instruction had `executed = 0` at that point, and the subsequent WB update will set both `executed = 1` and `can_commit = 1` simultaneously. No additional flag is needed beyond `executed` for this disambiguation.

#### 2.6.2 Retirement

When Commit asserts `rob_retire_req`, up to `commitWidth` instructions are retired per cycle:

```
retired ← 0
retire_limit ← min(rob_retire_count, commitWidth)
for i in 0 .. retire_limit-1:
    if count[tid] == 0 || !rob_entry[head_ptr[tid]].can_commit:
        break
    if rob_entry[head_ptr[tid]].status == Squashed:
        // Squashed entries are drained without architectural effect.
        // They consume commitWidth bandwidth (matching gem5's commit loop
        // where squashed entries are retired via retireHead() within the
        // while (num_committed < commitWidth) loop at commit.cc:961).
        head_ptr[tid] ← (head_ptr[tid] + 1) mod ROBSize
        count[tid] ← count[tid] - 1
        retired ← retired + 1
        continue
    head_ptr[tid] ← (head_ptr[tid] + 1) mod ROBSize
    count[tid] ← count[tid] - 1
    retired ← retired + 1
rob_retire_ack ← 1
rob_retire_count_actual ← retired
```

The ROB does not itself update the rename map, free list, or misc register file at retirement — those operations are driven by Commit using the `rob_head_inst` fields. The ROB's responsibility at retire is strictly pointer advancement and count decrement.

> **Cross-structure coordination after ROB retirement:** In gem5, `retireHead()` calls `cpu->removeFrontInst(head_inst)` ([rob.cc:260](file:///home/cp/gem5/src/cpu/o3/rob.cc#L260)) which performs additional cleanup: freeing functional units, updating the LDSTQ, and decrementing `instsInProgress[tid]`. These operations are outside the ROB's scope but are part of the complete retirement sequence. In the hardware spec, Commit coordinates these cross-structure operations after the ROB retire is complete — the ROB does not initiate them.

> **Retire bandwidth:** Up to `commitWidth` instructions per cycle per thread, matching gem5's `commitWidth` parameter ([commit.cc:112](file:///home/cp/gem5/src/cpu/o3/commit.cc#L112)). In SMT mode, Commit selects one thread per cycle and retires up to `commitWidth` instructions from that thread's ROB head.

> **Commit bandwidth limitation and pipeline impact:** When the number of committable instructions at the ROB head exceeds `commitWidth`, the excess instructions wait for the next cycle. This creates a commit bottleneck when WB completion rate persistently exceeds `commitWidth` (e.g., after a long-latency operation completes and many instructions become ready simultaneously). The ROB accumulates committed-but-not-yet-retired entries, reducing available capacity for new inserts and potentially causing back-pressure on Rename (Section 2.13). In gem5, the commit loop at [commit.cc:918](file:///home/cp/gem5/src/cpu/o3/commit.cc#L918) breaks when `num_committed == commitWidth` ([commit.cc:1105](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1105)). The hardware retire loop (Section 2.6.2 pseudocode) has the same behavior — it retires up to `commitWidth` entries and stops, leaving remaining committable entries for the next cycle. Squashed entries at the head also consume commit bandwidth — they are drained (retired without architectural effect) but still count against the `commitWidth` limit. A large number of squashed entries can delay the retirement of non-squashed committable instructions behind them. The worst-case delay is `ceil(num_squashed_at_head / commitWidth)` cycles, where `num_squashed_at_head` is the number of consecutive squashed entries starting from the head. For example, with `commitWidth = 8` and 24 squashed entries at the head, the delay is 3 cycles before any non-squashed committable instruction can be retired.

> **Squash-status check at commit:** Squashed entries have `can_commit = true` (set during the squash walk per Section 2.7.2 to allow drain). Commit must verify that the head entry's status is not `Squashed` before performing a normal commit — squashed entries are drained (retired without architectural effect) rather than committed. In gem5, `Commit::commit()` checks `inst->isSquashed()` before committing.

> **Squashed entry data validity on `rob_head_inst`:** When a squashed entry is at the ROB head, `rob_head_inst` returns valid data for that entry — all fields (including `robhi_status = Squashed`) are readable. This matches gem5's `retireHead()` which copies the head instruction before erasing it ([rob.cc:239](file:///home/cp/gem5/src/cpu/o3/rob.cc#L239)). Commit uses `robhi_status` to distinguish a squashed drain from a normal commit. The squashed entry's register mapping fields (`prev_phys_reg[]`, `phys_dest_reg[]`) are still present but are **not used** for commit-time state update — squashed entries are drained without architectural effect.

#### 2.6.3 Clear CanCommit (Non-Speculative Scheduling)

When a non-speculative instruction (barrier, store conditional, atomic, strictly ordered load) reaches the ROB head before it has been executed, Commit must schedule it for execution by IEW and then clear `can_commit` so the instruction does not attempt to commit again until execution completes. In gem5, this is done via `head_inst->clearCanCommit()` at [commit.cc:1145](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1145). The HW spec provides an explicit write interface:

```
rob_clear_can_commit_req    ← 1
rob_clear_can_commit_seqnum ← head_inst.seqnum
rob_clear_can_commit_thread ← tid
```

The ROB locates the entry by sequence number (same associative lookup as WB→ROB update, Section 2.5) and clears `can_commit`:

```
entry ← rob_entry[lookup(rob_clear_can_commit_seqnum)]
entry.can_commit ← 0
// No ack signal — rob_clear_can_commit_ack is not implemented (Section 3.6).
// Commit can verify by re-reading rob_head_ready in the next cycle.
```

> **`rob_clear_can_commit_seqnum` source:** This signal is always the sequence number of the current head instruction for the specified thread — Commit only clears `can_commit` on non-speculative instructions at the ROB head. The seqnum is obtained from the `rob_head_inst` read in the same cycle (Section 2.6.1). Since the head instruction is known to Commit, the associative lookup is technically unnecessary (the entry is at `head_ptr[tid]`), but using the seqnum-based lookup interface maintains a uniform write mechanism consistent with WB→ROB updates. **Hardware implementations MUST use `head_ptr[tid]` directly when `rob_clear_can_commit_seqnum` matches the head entry's seqnum, bypassing the associative lookup.** Since clear canCommit always targets the head instruction, this short-circuit always applies — the full associative lookup hardware is never exercised for this operation. This saves area and improves timing on the clear-canCommit path.

The instruction will have `can_commit` re-asserted by the subsequent WB→ROB update (Section 2.5) when execution completes. This matches gem5's flow: `clearCanCommit()` at commit scheduling → `setCanCommit()` at writeback ([commit.cc:1145](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1145), [commit.cc:1342](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1342)).

### 2.7 Squash

> **Note on walk direction:** The recovery walk direction (squash-point→tail, older→newer) was corrected from an earlier version of this spec that had the walk going in the opposite direction. The correction ensures consistency with gem5's `Rename::doSquash()` which processes entries from newest to oldest — the ROB walk goes older→newer but produces the same final rename map state since no agent reads the map during the walk (Section 2.8.3).

**Squash operation summary:** The two parallel operations that constitute squash recovery:

| Aspect | Squash Invalidation Walk | ROB Walk for RenameMap Recovery |
|--------|--------------------------|--------------------------------|
| **Purpose** | Mark entries as `Squashed` + `can_commit = true` so they drain through commit | Read `prev_phys_reg[]`/`phys_dest_reg[]`/`flat_dest_reg[]` to restore rename map |
| **Operation type** | Write (SRAM write port 3) | Read (SRAM read port 2) |
| **Walk direction** | Tail → Head (younger → older) | Squash point → Tail (older → newer) |
| **Bandwidth** | `SquashWidth` entries/cycle | `SquashWidth` entries/cycle |
| **Initiation** | `rob_squash_req` from Commit (Section 2.7.1) | `rob_squash_walk_req` from Rename (Section 2.8.1) |
| **Completion signal** | `rob_squash_ack` (Section 2.7.3) | `rob_squash_walk_done` (Section 2.8.1) |
| **Data preserved** | Register mapping fields (`prev_phys_reg`, `phys_dest_reg`, `flat_dest_reg`) are NOT overwritten | Reads register mapping fields before invalidation overwrites them |
| **Correctness guarantee** | Invalidation only modifies `status` and `can_commit`; register mapping fields preserved regardless of walk bandwidth | Reads register mapping fields that are never overwritten by invalidation |

Squash recovery consists of **two distinct operations** that proceed in parallel:

1. **Squash invalidation walk** (Section 2.7.2): Marks ROB entries as `Squashed` and sets `can_commit = true` so they can drain through commit. This is a **write operation** on the ROB SRAM (write port 3). It walks from the youngest valid entry toward the head, processing up to `SquashWidth` entries per cycle.

2. **ROB walk for RenameMap recovery** (Section 2.8): Reads `prev_phys_reg[]`, `phys_dest_reg[]`, and `flat_dest_reg[]` from ROB entries to restore the rename map and populate `freeingInProgress`. This is a **read operation** on the ROB SRAM (read port 2). It walks from the first entry after the squash point toward the tail, reading up to `SquashWidth` entries per cycle.

> **Cross-reference:** The invalidation walk is detailed in Section 2.7.2 (per-cycle walk pseudocode) and Section 2.7.4 (handshake protocol). The recovery walk is detailed in Section 2.8.1 (walk protocol), Section 2.8.2 (walk iterator), and Section 2.8.3 (rename map restoration and physical register freeing). The ordering protocol that ensures both walks proceed correctly in parallel is in Section 2.7.5.

These two operations are **not the same thing** and must not be conflated:
- The invalidation walk **modifies** only the `status` and `can_commit` fields of each ROB entry (`status ← Squashed`, `can_commit ← true`). All other fields — including `tid`, `seqnum`, `pc`, `executed`, `fault`, `num_dests`, `flat_dest_reg[]`, `phys_dest_reg[]`, `prev_phys_reg[]`, `is_store`, `num_misc_dests`, `dest_misc_reg_idx[]`, and `dest_misc_reg_val[]` — are **preserved** (not overwritten). This matches gem5's `doSquash()` which calls only `setSquashed()` and `setCanCommit()` ([rob.cc:343-345](file:///home/cp/gem5/src/cpu/o3/rob.cc#L343-L345)) and does not modify any other `DynInst` fields.
- The recovery walk **reads** the register mapping fields (which survive invalidation) to restore architectural state.
- The invalidation walk proceeds from tail→head (younger→older). The recovery walk proceeds from squash point→tail (older→younger). They walk in opposite directions, which guarantees the recovery walk reads entries before the invalidation walk overwrites them (Section 2.7.5).
- The pipeline stall (`bc_rename_rob_squashing`) is held until **both** operations complete: the invalidation walk must finish so the ROB is consistent, and the recovery walk must finish so the rename map is restored before Rename can resume.

#### 2.7.1 Squash Initiation

When Commit detects a squash condition (mispredicted branch, exception, interrupt), it asserts:

```
rob_squash_req     ← 1
rob_squash_seqnum  ← squash_point_seqNum
rob_squash_thread  ← tid
```

The ROB enters `ROBSquashing` state for the affected thread:

```
rob_status[tid] ← ROBSquashing
done_squashing[tid] ← false
squashed_seqnum[tid] ← squash_point_seqNum
squash_it[tid] ← (tail_ptr[tid] - 1) mod ROBSize
```

The squash iterator starts at the last valid entry (youngest instruction), not at `tail_ptr` which points to the next free slot.

> **Squash on empty ROB:** If the ROB is empty for the requested thread (`count[tid] == 0`), the squash request is a no-op — the ROB asserts `rob_squash_ack` immediately in the same cycle without entering `ROBSquashing` state. This matches gem5's `ROB::squash()` which returns early when `isEmpty(tid)` is true ([rob.cc:456-462](file:///home/cp/gem5/src/cpu/o3/rob.cc#L456-L462)).

> **Squash source aggregation:** Squashes can originate from multiple pipeline sources — Decode (branch mispredict detected at decode time), IEW (branch mispredict or memory violation detected at execute time), and Commit (exception, interrupt, or trap). Regardless of the source, all squashes reach the ROB through the same Commit→ROB interface (`rob_squash_req`). The pipeline routes squash-causing events to Commit, which then initiates the ROB squash. The ROB does not distinguish between squash sources — it only processes the `rob_squash_seqnum` and `rob_squash_thread` provided by Commit.

#### 2.7.2 Per-Cycle Squash Walk

Each cycle while squashing, the ROB processes up to `SquashWidth` entries starting from the youngest valid entry, moving toward the head:

```
for i in 0 .. SquashWidth-1:
    if rob_entry[squash_it[tid]].seqnum <= squashed_seqnum[tid]:
        done_squashing[tid] ← true
        break
    entry ← rob_entry[squash_it[tid]]
    entry.status ← Squashed
    entry.can_commit ← true
    num_squashed++
    if squash_it[tid] == head_ptr[tid]:
        done_squashing[tid] ← true
        break
    squash_it[tid] ← (squash_it[tid] - 1) mod ROBSize
```

The walk terminates when either: (a) an entry with `seqnum <= squashed_seqnum` is reached (the squash point instruction itself is kept), or (b) the head entry has been processed. This matches gem5's `doSquash()` behavior ([rob.cc:300-382](file:///home/cp/gem5/src/cpu/o3/rob.cc#L300-L382)) which processes entries with `seqNum > squashedSeqNum` and stops at `instList.begin()`.

After all entries in the squash range are invalidated, `tail_ptr[tid]` is updated to the first surviving entry past the squash point, and `count[tid]` is decremented by the number of squashed entries.

> **Squash walk timing:** Squashing N entries requires `ceil(N / SquashWidth)` cycles. The tail pointer and count are updated only after the walk completes (when `done_squashing[tid]` is asserted). This is not a single-cycle operation — each cycle processes at most `SquashWidth` entries.

> **Tail pointer and count update timing:** `tail_ptr[tid]` and `count[tid]` are updated in the **same cycle** as `done_squashing[tid]` assertion. The `rob_squash_ack` and `rob_entries_changed[tid]` signals reflect the updated state — Commit and Rename observe the new tail and count immediately upon squash completion.

> **`head_ptr` is not modified during squash:** The squash walk only updates `tail_ptr[tid]` and `count[tid]` — `head_ptr[tid]` remains unchanged. Squashed entries at the head are not removed by the squash walk; they remain at the head and are drained through the normal commit path (Section 2.6.2), where they are retired without architectural effect. This matches gem5's `doSquash()` which marks entries as squashed but does not remove them from `instList[tid]` — removal happens via `retireHead()` during commit.

> **Thread-exiting squash override:** When a thread is exiting (exit syscall executed), the `SquashWidth` bandwidth limit is overridden — all remaining entries are squashed in a single cycle. This matches gem5's behavior where `cpu->isThreadExiting(tid)` causes `numInstsToSquash = numEntries` regardless of `squashWidth` ([rob.cc:325-328](file:///home/cp/gem5/src/cpu/o3/rob.cc#L325-L328)). Additionally, Commit prioritizes retiring squashed entries from exiting threads before considering other threads for commit ([commit.cc:1437-1447](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1437-L1447)).

#### 2.7.3 Squash Completion

When `done_squashing[tid]` is asserted, the ROB asserts `rob_squash_ack` and transitions back to `Running`:

```
rob_status[tid] ← Running
rob_squash_ack ← 1
```

The `bc_rob_squashing[tid]` signal on the backward control bus remains asserted from squash initiation until `rob_squash_ack`, stalling upstream stages (Rename, Fetch).

#### 2.7.4 Squash Request/Response Handshake Protocol

The squash interface uses a **single-pulse request / delayed acknowledge** handshake:

| Phase | Direction | Signal | Description |
|-------|-----------|--------|-------------|
| Request | Commit → ROB | `rob_squash_req` | Pulsed for one cycle to initiate squash. Carries `rob_squash_seqnum` and `rob_squash_thread`. |
| Processing | ROB internal | `rob_status[tid] = ROBSquashing` | ROB processes up to `SquashWidth` entries per cycle (Section 2.7.2). `bc_rob_squashing[tid]` asserted on backward bus, stalling Rename and Fetch. |
| Completion | ROB → Commit | `rob_squash_ack` | Pulsed for one cycle when `done_squashing[tid]` is asserted. ROB transitions to `Running`. `bc_rob_squashing[tid]` de-asserted. |

- **Commit must not re-issue `rob_squash_req` while the ROB is in `ROBSquashing` state.** The ROB does not accept a new squash request until the current one completes (`rob_squash_ack` is asserted). This matches gem5's behavior where `ROB::squash()` unconditionally resets `squashIt[tid]` and `squashedSeqNum[tid]` ([rob.cc:454-479](file:///home/cp/gem5/src/cpu/o3/rob.cc#L454-L479)), effectively replacing the in-progress squash — but in hardware, the replacement is handled by the squash-during-walk protocol (Section 2.7.5) rather than by allowing concurrent squash requests.
- **Empty ROB fast path:** If the ROB is empty for the requested thread, `rob_squash_ack` is asserted in the **same cycle** as `rob_squash_req` (no `ROBSquashing` state entered). This is the only case where request and acknowledge coincide.
- **Timing:** For non-empty ROB, `rob_squash_ack` is asserted `ceil(num_squashed / SquashWidth)` cycles after `rob_squash_req`. During this window, `bc_rob_squashing[tid]` is asserted and Rename is stalled.

### 2.7.5 Squash and Recovery Walk Ordering Protocol

The squash invalidation walk (Section 2.7.2) and the ROB walk for rename map recovery (Section 2.8) operate on overlapping entries. The following protocol ensures correctness:

1. **Same cycle:** Both the squash initiation and the recovery walk request are issued in the same cycle that Commit detects the squash condition. Both walks must start processing in the cycle following the squash request — the invalidation walk begins at `(tail_ptr[tid] - 1) mod ROBSize` and the recovery walk begins at `(slot_of(squash_seqnum) + 1) mod ROBSize`. If the recovery walk's read port (read port 2) is occupied in the startup cycle (e.g., by a Commit head read), the recovery walk start is delayed by one cycle. This is acceptable because the invalidation walk also starts in the cycle after the request, and the opposite-direction guarantee (point 2) still holds — the recovery walk reads from the older end while the invalidation processes from the newer end.
2. **Recovery walk reads first:** The recovery walk (Section 2.8) reads entries from the first entry after the squash point toward the tail (older→newer). The squash invalidation walk (Section 2.7.2) processes entries from the tail toward the head (newer→older). Since both walks proceed from opposite ends, the recovery walk reads entries before the squash invalidation overwrites them.
3. **Stall guarantee:** The `bc_rename_rob_squashing` signal stalls Rename until the recovery walk completes. The squash invalidation does **not** destroy recovery-critical data (`prev_phys_reg`, `flat_dest_reg`, `phys_dest_reg`) — it only modifies `status` and `can_commit` fields (Section 2.7, "Squash operation summary" table). Therefore, even if the invalidation walk processes an entry before the recovery walk reads it, the register mapping fields are preserved and the recovery walk can read them correctly. This is the fundamental correctness guarantee, independent of walk bandwidth.
4. **Recommended single `SquashWidth`:** It is **recommended** (but not mandatory) that the invalidation walk and the recovery walk use the same `SquashWidth` parameter. Equal bandwidth simplifies the design and makes the walk progress easier to reason about. However, the correctness guarantee does **not** depend on equal bandwidth — it comes from two independent properties: (a) the opposite walk directions ensure the recovery walk reads entries from the squash-point end before the invalidation walk reaches them from the tail end, and (b) the invalidation walk only modifies `status` and `can_commit` fields — it does **not** overwrite the recovery-critical data (`prev_phys_reg`, `flat_dest_reg`, `phys_dest_reg`) that the recovery walk reads (Section 2.7, "Squash operation summary" table). Therefore, even if the invalidation walk overtakes the recovery walk and processes an entry first, the recovery walk can still read the register mapping fields correctly because they are preserved. **If independent bandwidths are used**, the invalidation walk may complete before the recovery walk, which is harmless — the recovery walk continues reading preserved fields from squashed entries. The `SquashWidth` parameter in Section 6 is defined as a single shared value by default; implementations that require independent bandwidths may split it into `SquashInvalidationWidth` and `SquashRecoveryWidth`, but must ensure the recovery walk's read port bandwidth is sufficient to complete within the squash stall window.

> **Independent bandwidth for invalidation and recovery walks:** The squash invalidation walk and the recovery walk use **independent SRAM read/write ports** (Section 2.11). The invalidation walk uses write port 3; the recovery walk uses read port 2. They do not share a bandwidth limit — each operates at up to `SquashWidth` entries per cycle simultaneously using separate ports. The total SRAM throughput during squash is therefore up to `SquashWidth` reads + `SquashWidth` writes per cycle (one read stream + one write stream), not `2 × SquashWidth` of the same type.

> **Squash during active recovery walk:** If a new squash is initiated while a recovery walk is already in progress (e.g., a second mispredict detected before the first recovery completes), the new squash takes priority. The in-progress recovery walk is aborted, `walk_ptr[tid]` is re-initialized to the new squash point, and both the invalidation walk and recovery walk restart from the new squash point. The `rob_squash_walk_done` signal is de-asserted and the walk restarts. This matches gem5's behavior where `squash()` resets `squashIt[tid]` and `squashedSeqNum[tid]` unconditionally ([rob.cc:454-479](file:///home/cp/gem5/src/cpu/o3/rob.cc#L454-L479)).
>
> **Squash during active invalidation walk:** If a new `rob_squash_req` is asserted while the invalidation walk is already in progress (but no recovery walk is active), the current invalidation walk is abandoned — `squash_it[tid]` is re-initialized to `(tail_ptr[tid] - 1) mod ROBSize`, `squashed_seqnum[tid]` is overwritten with the new squash point, and the invalidation walk restarts from the new position in the next cycle. This is the symmetric counterpart to the squash-during-recovery-walk abort behavior documented above. In gem5, `squash()` unconditionally resets `squashIt[tid]` and `squashedSeqNum[tid]` ([rob.cc:454-479](file:///home/cp/gem5/src/cpu/o3/rob.cc#L454-L479)), which handles both cases identically — the hardware spec separates them for clarity but the effect is the same.

> **`rob_squash_walk_abort` generation logic:** The ROB asserts `rob_squash_walk_abort` for one cycle when: `rob_squash_req` is asserted AND a recovery walk is already in progress (`walk_in_progress[tid] == true`). The condition is: `rob_squash_req && walk_in_progress[tid]`. In the abort cycle, `rob_squash_walk_done` is de-asserted (driven to 0) and `rob_squash_walk_valid[]` is de-asserted — no walk data is valid in the abort cycle. The new walk begins in the cycle following the abort. Rename must discard any partially-processed walk data upon observing `rob_squash_walk_abort`.

> **Walk disambiguation:** If a new squash supersedes an active walk, Rename must distinguish data from the aborted walk from data of the new walk. Since `rob_squash_walk_abort` is asserted for one cycle and `rob_squash_walk_valid[]` is de-asserted in that same cycle, there is no ambiguity — Rename discards all prior walk state on `rob_squash_walk_abort` and begins consuming data from the next cycle onward. No explicit walk ID tag is needed because the abort signal provides a clean demarcation point.

### 2.8 ROB Walk for Squash Recovery

This spec replaces the Rename history buffer with ROB-based recovery (Section 3.3.14). The ROB provides a sequential read interface that Rename uses to restore the rename map after a squash.

#### 2.8.1 Walk Protocol

1. **Trigger:** Rename asserts `rob_squash_walk_req` with `rob_squash_walk_start_seqnum` (the squash point).
2. **Walk direction:** From the first entry after the squash point toward the tail (younger/newer entries), at `SquashWidth` entries per cycle. The squash point instruction's rename mapping is kept — only entries with `seqNum > squash_seqnum` are restored. This matches gem5's `Rename::doSquash()` which processes entries with `instSeqNum > squashed_seq_num`.
3. **Per-cycle response:** The ROB returns up to `SquashWidth` entries via the `rob_squash_walk_*` response bus (Section 3.4).
4. **Completion:** The ROB asserts `rob_squash_walk_done` when all entries from the first entry after the squash point to the tail have been read. The `rob_squash_walk_done` signal is asserted **in the same cycle** as the last walk data — Rename can consume the final entries and observe `done = 1` simultaneously, enabling minimum-latency recovery.

**Handshake protocol detail:**

The walk uses a **one-shot request / multi-cycle streaming response** handshake:

| Phase | Direction | Signal | Description |
|-------|-----------|--------|-------------|
| Request | Rename → ROB | `rob_squash_walk_req` | Pulsed for one cycle to initiate walk. Carries `rob_squash_walk_thread` and `rob_squash_walk_start_seqnum`. |
| Response (each cycle) | ROB → Rename | `rob_squash_walk_valid[SquashWidth]` | Per-entry valid flags. One or more entries are valid each cycle until walk completes. |
| Response (each cycle) | ROB → Rename | `rob_squash_walk_seqnum[SquashWidth]` | Per-entry sequence numbers. |
| Response (each cycle) | ROB → Rename | `rob_squash_walk_num_dests[SquashWidth]` | Per-entry destination register counts. |
| Response (each cycle) | ROB → Rename | `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | Per-entry architectural register IDs. |
| Response (each cycle) | ROB → Rename | `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | Per-entry previous physical registers. |
| Response (each cycle) | ROB → Rename | `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | Per-entry new physical registers. |
| Completion | ROB → Rename | `rob_squash_walk_done` | Asserted in the same cycle as the last valid data. Rename consumes data and observes `done = 1` simultaneously. |

- **Rename does NOT request each entry individually.** A single `rob_squash_walk_req` pulse initiates a multi-cycle streaming response. The ROB autonomously advances `walk_ptr` each cycle and drives the response bus until `walk_ptr == tail_ptr`.
- **Back-pressure is not supported.** Rename must consume walk data every cycle it is presented. Since Rename is stalled during squash recovery (`bc_rename_rob_squashing` asserted), it has no other work and can always accept walk data.
- **Squash during active walk:** If a new squash is initiated while a walk is in progress, the walk is aborted and restarted from the new squash point (Section 2.7.5). The ROB asserts `rob_squash_walk_abort` for one cycle to notify Rename that the current walk data should be discarded. The `rob_squash_walk_done` signal is de-asserted, `walk_ptr` is re-initialized, and the response stream restarts from the new position. Rename must discard any partially-processed walk data from the aborted walk upon observing `rob_squash_walk_abort`.

#### 2.8.2 Walk Iterator

```
walk_ptr[tid] ← (slot_of(squash_walk_start_seqnum) + 1) mod ROBSize
for each cycle:
    for i in 0 .. SquashWidth-1:
        if walk_ptr[tid] == tail_ptr[tid]:
            rob_squash_walk_done ← 1
            break
        entry ← rob_entry[walk_ptr[tid]]
        rob_squash_walk_valid[i] ← 1
        rob_squash_walk_seqnum[i] ← entry.seqnum
        rob_squash_walk_num_dests[i] ← entry.num_dests
        rob_squash_walk_arch_reg[i] ← entry.flat_dest_reg
        rob_squash_walk_prev_phys_reg[i] ← entry.prev_phys_reg
        rob_squash_walk_new_phys_reg[i] ← entry.phys_dest_reg
        walk_ptr[tid] ← (walk_ptr[tid] + 1) mod ROBSize
```

The walk terminates when `walk_ptr` reaches `tail_ptr`, which points to the next free slot past the last valid entry. All valid entries in the range have been read at that point.

#### 2.8.3 Rename Map Restoration and Physical Register Freeing

For each received walk entry, Rename issues `rmap_set_req(archReg, prevPhysReg)` for each destination register where `phys_dest_reg != prev_phys_reg` (the guard skips misc/zero registers). Simultaneously, the squashed `newPhysReg` values are added to the `freeingInProgress` buffer for delayed reclamation.

> **Intermediate rename map state during walk:** No agent reads the speculative rename map during the walk because: (a) Rename is stalled (`bc_rename_rob_squashing` asserted), (b) Commit only reads the commit rename map (not the speculative map), and (c) IEW does not query the rename map. Therefore, intermediate rename map state during the walk is not observable. The final rename map state is identical regardless of walk direction (older→newer vs. newer→older), as confirmed by the gem5 `Rename::doSquash()` implementation which walks newest→oldest but produces the same result as this spec's older→newer walk.

> **ROB-Scoreboard interaction during squash recovery:** When the ROB walk restores rename map entries via `rmap_set_req`, the Scoreboard must be updated to mark the restored physical registers as ready. The `sq_sb_set_req_valid` / `sq_sb_set_phys_reg` signals in the per-entry recovery flow (below) handle this — the pseudocode uses `sb_set_req()` as a shorthand for the Scoreboard's squash recovery setReg interface (`sq_sb_set_req_valid[SquashWidth × MaxDestRegs]` / `sq_sb_set_phys_reg`, see Scoreboard block spec Section 3.4). The ordering between IQ wakeup (from WB→ROB updates) and Scoreboard updates during squash recovery is important: WB→ROB updates that set Scoreboard ready bits must not conflict with squash recovery's Scoreboard updates. Since Rename is stalled during squash recovery, no new instructions are dispatched to the IQ, so there is no IQ wakeup from newly-dispatched instructions during the walk. However, in-flight writeback completions for non-squashed instructions can still occur and may trigger IQ wakeup via the IQ's internal `regScoreboard` (independent of the main Scoreboard — see IQ block spec Section 2.16). The main Scoreboard is updated by the recovery walk (via `sq_sb_set_req_valid`, highest priority) and by in-flight WB completions (via `wb_sb_set_req_valid`, lowest priority); the Scoreboard's priority arbitration (see Scoreboard block spec Section 2.5) ensures squash recovery writes take precedence. See the Rename block spec for the detailed Scoreboard update protocol during squash.

**Complete physical register lifecycle during squash recovery:**

The ROB walk provides two categories of register mapping information per entry, serving distinct purposes:

| Field | Source | Squash recovery purpose |
|-------|--------|------------------------|
| `flat_dest_reg[d]` | ROB entry (Rename insert) | Architectical register ID for `rmap_set_req(archReg, prevPhysReg)` — restores the rename map to the pre-speculation state |
| `prev_phys_reg[d]` | ROB entry (Rename insert) | Previous physical register — the restore target for the rename map. Also freed at commit time via `cmt_fl_free_req` for non-squashed commits. |
| `phys_dest_reg[d]` | ROB entry (Rename insert) | Speculative physical register allocated by the squashed instruction — added to `freeingInProgress` for delayed reclamation after squash completes |

**Per-entry recovery flow (for each walk entry with `seqnum > squash_seqnum`):**

```
for d in 0 .. entry.num_dests-1:
    if entry.phys_dest_reg[d] != entry.prev_phys_reg[d]:
        // Step 1: Restore rename map
        rmap_set_req(archReg=entry.flat_dest_reg[d],
                     physReg=entry.prev_phys_reg[d])
        // Step 2: Mark squashed phys reg for delayed freeing
        cmt_fip_write_valid[d] ← 1
        cmt_fip_write_phys_reg[d] ← entry.phys_dest_reg[d]
        // Step 3: Set scoreboard for squashed phys reg
        // (technically redundant for renameable regs, but required
        //  for non-serializing fixed-mapping misc regs)
        // Maps to: sq_sb_set_req_valid[d] ← 1, sq_sb_set_phys_reg[d] ← phys_dest_reg[d]
        // (see Scoreboard block spec Section 3.4)
        sb_set_req(entry.phys_dest_reg[d])
```

**Why `freeingInProgress` instead of immediate free:** Squashed physical registers cannot be freed immediately because other in-flight instructions may still read them. The `freeingInProgress` buffer holds them until Commit confirms the squash is complete and all references are drained. Commit drains the buffer when `squash_in_progress[tid]` transitions from true to false (see FreeList block spec Section 2.5 for the three-phase protocol).

> **Cross-reference to Commit block spec drain protocol:** The `freeingInProgress` buffer populated by the ROB walk is drained by Commit using a three-phase protocol documented in the FreeList block spec (Section 2.5): (1) squash in progress — registers added to `freeingInProgress`, (2) squash complete — Commit moves registers from `freeingInProgress` to the `canFree` list, (3) all references drained — registers moved from `canFree` to the free list. The ROB's responsibility ends at populating the buffer; Commit and the FreeList manage the drain lifecycle.

**Commit-time register reclamation (non-squash path):** For instructions that commit normally (not squashed), the ROB entry's `prev_phys_reg[d]` identifies the old physical register that can be freed via `cmt_fl_free_req(prevPhysReg)`. This is separate from the squash recovery path — at commit, `phys_dest_reg[d]` becomes the committed architectural mapping, and `prev_phys_reg[d]` is the register being replaced. The commit path does not use the ROB walk interface; it reads `prev_phys_reg[d]` directly from the head instruction via `rob_head_inst`.

> **Critical latency concern:** Without rename map checkpointing, a full ROB walk takes `ceil(num_squashed / SquashWidth)` cycles. For a 256-entry ROB with `SquashWidth=8`, this is 32 cycles. Per the top-level spec (Section 5.1), **rename map checkpointing is mandatory for `ROBSize > 64`** (Option 3 hybrid approach: per-branch checkpoint + ROB walk for entries between checkpoint and squash point). With per-branch checkpointing, only the entries between the checkpoint and the squash point need walking, bounded by `SquashCheckpointInterval` entries. The `SquashCheckpointInterval` parameter in Section 6 defines this bound.
>
> **ROB's role in checkpointing:** The ROB **enforces** the `SquashCheckpointInterval` bound by providing the walk interface that reads entries between the checkpoint and the squash point. The ROB does **not** implement checkpointing logic — checkpoint creation, storage, and restoration are the responsibility of the Rename block. The ROB's `SquashCheckpointInterval` parameter constrains the maximum walk distance; the actual checkpoint placement is determined by Rename at branch prediction time. This separation of concerns means the ROB spec does not describe how checkpoints are created or stored — only how the ROB supports the walk-based recovery that complements checkpointing. The checkpoint save/restore interface is defined in the top-level spec Section 3.3.22b (RenameMap Checkpoint Save/Restore Interface), which specifies the `rmap_checkpoint_save_*` and `rmap_checkpoint_restore_*` signals used by Rename to manage per-branch checkpoints.

### 2.9 SMT Partitioning

The ROB supports three sharing policies for SMT, configured by `robPolicy`:

| Policy | `maxEntries[tid]` | Description |
|--------|-------------------|-------------|
| **Dynamic** | `ROBSize` | All threads share the full capacity; first-come-first-served |
| **Partitioned** | `ROBSize / numThreads` | Fixed equal partition per thread |
| **Threshold** | `smtROBThreshold` | Each thread capped at a fixed threshold |

**SMT partitioning summary:**

| Aspect | Dynamic | Partitioned | Threshold |
|--------|---------|-------------|-----------|
| `maxEntries[tid]` | `ROBSize` | `ROBSize / numThreads` | `smtROBThreshold` |
| Free entries formula | `ROBSize - sum(count[tid'])` | `maxEntries[tid] - count[tid]` | `maxEntries[tid] - count[tid]` |
| SRAM addressing | Global pointers | Offset within partition | Global pointers |
| Inter-thread SRAM conflict | Possible | No (partition-aligned banks) | Possible |
| Capacity sharing | First-come-first-served | Fixed equal partition | Per-thread cap, shared otherwise |
| `resetEntries()` on thread change | No change (already `ROBSize`) | Recompute `maxEntries[tid]` | Single thread → `ROBSize`; multi-thread → `smtROBThreshold` |
| Thread exit handling | Normal | Normal | Normal |

**Free entries calculation:**

```
// Partitioned / Threshold policies:
rob_free_entries[tid] ← maxEntries[tid] - count[tid]

// Dynamic policy (all threads share full capacity):
rob_free_entries[tid] ← ROBSize - sum(count[tid'] for all active tid')
```

For `Dynamic` policy, the per-thread free count equals the global free count because all threads compete for the entire ROB capacity. Note that `maxEntries[tid] = ROBSize` for Dynamic, so the formula `maxEntries[tid] - count[tid]` would over-report free entries by ignoring other threads' occupancy — the global sum formula must be used instead.

> **gem5 `isFull(tid)` bug — intentional deviation:** In gem5, `isFull(ThreadID tid)` at [rob.hh:191](file:///home/cp/gem5/src/cpu/o3/rob.hh#L191) checks `threadEntries[tid] == numEntries` (total ROB capacity) instead of `threadEntries[tid] == maxEntries[tid]` (per-thread cap). For Partitioned/Threshold policies where `maxEntries[tid] < numEntries`, this is incorrect — a thread that has filled its partition (`threadEntries[tid] == maxEntries[tid]`) would not be reported as full. This spec correctly uses `count[tid] == maxEntries[tid]` for the full condition, which is the intended behavior. This is an intentional deviation from the C++ implementation.

**Reset on thread change:** When threads are activated/deactivated, `resetEntries()` recomputes `maxEntries[tid]` based on the active thread count and policy. This is a combinational operation — `maxEntries[tid]` is updated in the same cycle as the thread change event. No ROB entries are moved or invalidated during `resetEntries()`; only the per-thread allocation caps change. If the new `maxEntries[tid]` is smaller than the current `count[tid]`, the thread is over-occupied and no new inserts are permitted until `count[tid]` drops below the new cap. This matches gem5's `resetEntries()` ([rob.cc:149-163](file:///home/cp/gem5/src/cpu/o3/rob.cc#L149-L163)) which recomputes `maxEntries[]` without modifying `instList[]`.

#### 2.9.1 SMT Shared SRAM Addressing

Although each thread has logically independent head/tail pointers and counts, the underlying SRAM is shared. The addressing scheme depends on the sharing policy:

- **Partitioned:** Each thread is assigned a contiguous SRAM region. Thread `tid` occupies entries `[tid × partition_size .. (tid+1) × partition_size - 1]`, where `partition_size = ROBSize / numThreads`. Head and tail pointers are offsets within this region. This eliminates inter-thread SRAM conflicts since each thread accesses its own partition. The partition base address is `tid × partition_size`; all per-thread pointer arithmetic operates on offsets, and the full SRAM address is `partition_base + offset`.

- **Dynamic:** All threads share the full SRAM address range `[0 .. ROBSize-1]`. Each thread's head/tail pointers are global indices. SRAM bank conflicts are possible when multiple threads access the same bank simultaneously; see Section 2.11 for arbitration. The `count[tid]` value bounds each thread's reach within the shared space, and `sum(count[tid'] for all active tid') ≤ ROBSize` guarantees correctness. Threads are not guaranteed contiguous regions — their entries are interleaved based on insertion order.

**Dynamic policy arbitration detail:** Under the Dynamic policy, all threads compete for the full `ROBSize` capacity on a first-come-first-served basis. The arbitration rules are:

| Scenario | Arbitration rule |
|----------|-----------------|
| **Insert contention** (multiple threads inserting in same cycle) | Round-robin priority rotates each cycle. Thread `tid` gets priority in cycle `N` if `(N mod numThreads) == tid`. Lower-priority threads' inserts are buffered and retried next cycle. |
| **Capacity allocation** | No per-thread reservation. A thread can fill the entire ROB if it is the only active thread. When multiple threads are active, `rob_free_entries[tid] = ROBSize - sum(count[tid'])` is the same for all threads — they see the same available capacity. |
| **Starvation prevention** | A thread that has 0 entries in the ROB gets insert priority over threads that already have entries. This prevents a single thread from monopolizing the ROB by continuously inserting at high bandwidth. The starvation-prevention override applies only when `count[tid] == 0`. |
| **Squash interaction** | When a thread squashes, its freed entries become immediately available to all threads. The `count[tid]` decrement happens on squash completion (Section 2.7.3), and the global free count updates in the same cycle. |
| **Thread activation/deactivation** | When a new thread activates, `maxEntries[tid]` remains `ROBSize` (Dynamic policy). The new thread immediately competes for insert bandwidth. No rebalancing is needed. When a thread deactivates, its remaining entries drain through commit, freeing capacity for other threads. |

**Dynamic policy insert arbitration pseudocode:**

```
// Priority encoder for Dynamic SMT insert arbitration
// Inputs: rob_insert_req_valid[] per thread, count[] per thread
// Output: winning_tid for this cycle's insert

// Step 1: Starvation check — empty thread gets priority
for tid in 0 .. numThreads-1:
    if rob_insert_req_valid[tid] && count[tid] == 0:
        winning_tid ← tid
        return

// Step 2: Round-robin among requesting threads
rr_ptr ← (rr_ptr + 1) mod numThreads  // rotates each cycle
for offset in 0 .. numThreads-1:
    tid ← (rr_ptr + offset) mod numThreads
    if rob_insert_req_valid[tid] && count[tid] < maxEntries[tid]:
        winning_tid ← tid
        return

// No thread can insert (all full or no requests)
winning_tid ← INVALID
```

> **Round-robin pointer rotation requirement:** The `rr_ptr` must rotate every cycle regardless of whether any insert occurs. This prevents priority starvation: if `rr_ptr` only advanced on insert cycles, a thread that is consistently blocked (e.g., waiting for a squash to complete) could be starved by another thread that always inserts when `rr_ptr` happens to favor it. By rotating unconditionally, each thread gets a fair turn at the highest round-robin priority over a `numThreads`-cycle window, even during cycles when no inserts are possible.

**Dynamic policy worst-case write-port stall:** With `B` banks and `T` active threads, up to `T - 1` inserts may be deferred per cycle due to bank conflicts. Under the round-robin arbitration, each deferred insert is retried in the next cycle with rotated priority, guaranteeing that no thread is starved for more than `T - 1` consecutive cycles. The worst-case per-thread minimum bandwidth guarantee is `InsertWidth / T` instructions per cycle averaged over `T` cycles. For `T = 2` and `B = 4`, the expected stall is ≤1 cycle per conflict (25% conflict rate), yielding ≥75% of peak insert throughput per thread.

> **`rob_is_full` vs. arbitration-induced stall under Dynamic policy:** The `rob_is_full[tid]` signal (Section 3.2) reflects **capacity** — it is de-asserted when `sum(count[tid']) < ROBSize`, meaning there is physical space in the ROB. However, a thread may still be unable to insert in a given cycle even when `rob_is_full[tid] = 0`, because the round-robin arbitration (above) may favor another thread. This is an **arbitration-induced stall**, not a capacity stall. The `rob_is_full` signal does not account for arbitration — it only indicates whether the ROB has free entries. Rename must treat arbitration-induced stalls as transient: the deferred thread will win arbitration in a subsequent cycle. No separate `rob_insert_stall[tid]` signal is needed; Rename simply retries the insert in the next cycle when it has `rob_insert_req_valid[tid] = 1` and `rob_is_full[tid] = 0` but did not receive `rob_insert_ack[i] = 1`.

> **No per-thread boundary check needed under Dynamic policy:** Under the Dynamic policy, different threads' entries are interleaved in the shared SRAM — a thread's `head_ptr` and `tail_ptr` are independent global indices that do not bound a contiguous region. The only correctness constraint is the global capacity invariant `sum(count[tid']) ≤ ROBSize`, which guarantees that no thread's tail pointer can overtake another thread's head pointer. No per-thread head/tail boundary check is needed — the global capacity check is sufficient. This is because the SRAM slots are allocated on a first-come-first-served basis, and the `count[tid]` values bound each thread's reach within the shared space.

- **Threshold:** Similar to Dynamic — all threads share the full SRAM address range, but each thread's `count[tid]` is capped at `smtROBThreshold`. Addressing is identical to the Dynamic scheme.

**Pointer-to-SRAM conversion:**

| Policy | Thread-local pointer | Full SRAM index |
|--------|---------------------|-----------------|
| Partitioned | `ptr` (offset 0..partition_size-1) | `tid × partition_size + ptr` |
| Dynamic | `ptr` (already global) | `ptr` (no conversion needed) |
| Threshold | `ptr` (already global) | `ptr` (no conversion needed) |

**SMT SRAM bank conflict scenarios:**

| Scenario | Policy | Conflict? | Resolution |
|----------|--------|-----------|------------|
| Thread A inserts, Thread B reads head | Partitioned | No | Different partitions → different banks (if banks align with partitions) |
| Thread A inserts, Thread B reads head | Dynamic | Possible | Priority arbitration (Section 2.11); reads have priority |
| Thread A WB update, Thread B squash walk | Dynamic | Possible | Squash has highest priority; WB update stalls |
| Thread A retires, Thread B inserts | Partitioned | No | Different partitions |
| Both threads WB update same bank | Dynamic | Possible | Round-robin or age-priority; one update deferred |

For Partitioned mode with `B` banks, each partition can be aligned to a bank boundary (`partition_size` is a multiple of `ROBSize / B`) to guarantee conflict-free concurrent access. For Dynamic mode, banking helps but cannot eliminate all conflicts — the priority table in Section 2.11 applies.

#### 2.9.2 SMT SRAM Bank Organization

The choice between per-thread banks and unified banks depends on the sharing policy:

| Organization | Description | Best for | Trade-offs |
|-------------|-------------|----------|------------|
| **Per-thread banks** | Each thread is assigned dedicated SRAM banks. Bank count per thread = `B / numThreads`. | Partitioned policy | Zero inter-thread conflicts. Wastes capacity when threads have unequal occupancy. Requires bank reassignment on thread activation/deactivation. |
| **Unified banks** | All threads share all banks. Access interleaved by `slot_index mod B`. | Dynamic / Threshold policies | Full capacity utilization. Inter-thread bank conflicts possible, resolved by priority arbitration (Section 2.11). No reassignment needed on thread changes. |
| **Hybrid** | Partitioned base with overflow into shared banks. | Threshold policy | Balances conflict avoidance with capacity flexibility. Complex bank management. |

For **Partitioned** policy, per-thread banks aligned to partition boundaries are **recommended**: thread `tid` uses banks `[tid × (B/numThreads) .. (tid+1) × (B/numThreads) - 1]`. This guarantees that concurrent access from different threads targets different banks, eliminating inter-thread arbitration for the common case.

For **Dynamic** and **Threshold** policies, unified banks with priority arbitration (Section 2.11) are **recommended** since threads share the full SRAM address range and partition-aligned banking is not possible.

**Bank conflict probability under Dynamic policy:** With `B` banks and `T` active threads, the probability of a bank conflict when two threads access the same bank simultaneously is `1/B`. For `B = 4` and `T = 2`, the expected conflict rate is 25% per concurrent access pair. The impact is mitigated by the priority arbitration (Section 2.11): the lower-priority access is deferred by one cycle. In the worst case (all `T` threads inserting simultaneously), up to `T - 1` inserts may be deferred per cycle. The round-robin priority rotation (Section 2.9.1) ensures fairness over multi-cycle windows. For `T = 2` and `B ≥ 4`, the expected throughput loss from bank conflicts is ≤6% (1 conflict every 4 cycles on average, with 1-cycle deferral). Increasing `B` to 8 reduces the conflict rate to 12.5% for `T = 2`.

### 2.10 Empty Detection

The ROB exposes two distinct empty signals for different purposes:

| Signal | Definition | Used by |
|--------|------------|---------|
| `rob_is_empty[tid]` | `count[tid] == 0` | Rename — structural hazard check for ROB capacity |
| `bc_rob_empty` | `rob_is_empty && checkEmptyROB && !hasStoresToWB && !committedStores` | Commit — `SerializeStall` exit detection |
| `rob_entries_changed[tid]` | Asserted when `count[tid]` changes | Commit — gates `checkEmptyROB` flag and free-entry broadcast to IEW |

> **Do not confuse:** `rob_is_empty` is a simple structural check. `bc_rob_empty` is a four-way conjunction that also accounts for in-flight store writebacks. The `emptyROB` signal is asserted only on the cycle when a ROB entry change actually happens (commit or squash) and the ROB is empty at that point — it is not held high indefinitely.

> **`rob_entries_changed` signal:** In gem5, Commit maintains `changedROBNumEntries[tid]` internally, setting it on insert, retire, and squash events ([commit.cc:1309](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1309), [commit.cc:968](file:///home/cp/gem5/src/cpu/o3/commit.cc#L968), [commit.cc:1010](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1010), [commit.cc:821](file:///home/cp/gem5/src/cpu/o3/commit.cc#L821)). In this spec, the ROB asserts `rob_entries_changed[tid]` whenever `count[tid]` changes (insert, retire, squash completion). Commit uses this signal to gate the `checkEmptyROB` flag: when `rob_entries_changed[tid]` is asserted and the ROB is empty, `checkEmptyROB[tid]` is set to true ([commit.cc:874-875](file:///home/cp/gem5/src/cpu/o3/commit.cc#L874-L875)). Commit also uses this signal to broadcast updated free-entry counts to IEW ([commit.cc:868-870](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L870)). The signal is pulsed (asserted for one cycle) **in the same cycle** as the count change — it is combinational with the count update, not delayed to the next cycle.

> **`rob_entries_changed` capture requirement:** Since `rob_entries_changed[tid]` is a one-cycle pulse (not a level signal), Commit must capture it with a flop to generate the `checkEmptyROB` gating flag. The capture logic is: `checkEmptyROB[tid] ← rob_entries_changed[tid] && rob_is_empty[tid]` (evaluated combinationally, registered at the rising edge). This prevents the pulse from being missed and ensures `SerializeStall` exit is not affected by glitches. `rob_entries_changed[tid]` is a registered output — it is asserted for exactly one full clock cycle per count-change event and is glitch-free. The capture flop must be **edge-triggered** (not level-sensitive) on the rising edge of the clock, ensuring that the one-cycle pulse is reliably captured regardless of the pulse's position within the clock period.

### 2.11 SRAM Port Arbitration and Access Timing

The ROB SRAM supports simultaneous access from multiple agents (Rename insert, Commit read/retire, WB update, squash walk, recovery walk). The following arbitration scheme ensures correctness:

| Priority | Agent | Access Type | Access Pattern |
|----------|-------|-------------|----------------|
| 1 (highest) | Squash walk | Write (invalidate entries) | Sequential decrement from tail toward head, `SquashWidth` entries/cycle |
| 2 | Recovery walk | Read (for rename map restore) | Sequential increment from squash point toward tail, `SquashWidth` entries/cycle |
| 3 | WB update | Write (mark complete, write fault/misc vals) | Associative lookup by seqnum, up to `MaxWidth` writes/cycle, random access |
| 4 | Commit clear canCommit | Write (clear can_commit on non-speculative inst) | Associative lookup by seqnum, 1 write/cycle |
| 5 | Commit read/retire | Read head + advance pointer | Sequential read at head pointer + retirement-wide loop |
| 6 (lowest) | Rename insert | Write (allocate entry) | Sequential write at tail pointer, up to `InsertWidth` writes/cycle |

**Port specification:** The minimum SRAM port configuration required to support all concurrent accessors:

| Port | Consumer | Direction | Bandwidth |
|------|----------|-----------|-----------|
| Read port 1 | Commit head read | Read | 1 entry/cycle (head pointer) |
| Read port 2 | Recovery walk | Read | Up to `SquashWidth` entries/cycle |
| Write port 1 | Rename insert | Write | Up to `InsertWidth` entries/cycle |
| Write port 2 | WB update + Commit clear canCommit | Write | Up to `MaxWidth + 1` entries/cycle (time-multiplexed: WB updates in first half-cycle, clear canCommit in second half-cycle if needed) |
| Write port 3 | Squash invalidation | Write | Up to `SquashWidth` entries/cycle |

A minimum 2R/3W configuration supports all agents without time-multiplexing. With half-cycle time-multiplexing (Section 2.11.2), a 2R/2W configuration is sufficient by sharing write ports between WB update and squash invalidation in different phases. A 1R/1W configuration requires full time-multiplexing across all agents and is only feasible at low bandwidth.

#### 2.11.0 Worst-Case Simultaneous Write Port Contention

The three write ports specified in Section 2.11 are required because the following worst-case scenario can occur simultaneously in a single cycle:

| Write port | Agent | Scenario | Entries/cycle |
|------------|-------|----------|---------------|
| Write port 1 (tail) | Rename insert | Normal pipeline operation: Rename inserts up to `InsertWidth` instructions at `tail_ptr` | Up to `InsertWidth` |
| Write port 2 (associative) | WB update + Commit clear canCommit | Writeback completes up to `MaxWidth` instructions; Commit may clear 1 canCommit. Time-multiplexed within the same half-cycle (Section 2.11.2) | Up to `MaxWidth + 1` |
| Write port 3 (sequential) | Squash invalidation | Active squash walk invalidates up to `SquashWidth` entries from tail toward head | Up to `SquashWidth` |

**Worst-case total write bandwidth:** `InsertWidth + MaxWidth + SquashWidth` entries per cycle. For typical parameters (InsertWidth=6, MaxWidth=8, SquashWidth=8), this is 22 writes/cycle across 3 ports.

> **Note on worst-case conservatism:** The three-stream worst case (Insert + WB + Squash) is conservative because during active squash, Rename is stalled (via `bc_rob_squashing`), so `InsertWidth = 0`. The true worst case for simultaneous writes during active squash is `MaxWidth + SquashWidth + 1` (WB + squash + clear canCommit). The full three-stream worst case only occurs in the single cycle when squash is initiated while an insert is also in flight — after that cycle, inserts stop.

**Why 3 ports are the minimum:** The three write streams target non-overlapping address patterns in the common case — insert at tail (sequential), WB at arbitrary positions (associative), and squash from tail toward head (sequential decrement). During active squash, the squash walk and insert target different regions (squash walks backward from tail, insert writes at tail). The WB update targets arbitrary entries that cannot be predicted, requiring an independent port. The Commit clear canCommit shares the WB port because it targets at most 1 entry/cycle and can be time-multiplexed within the same half-cycle.

**Banking strategy for multi-port SRAM:** A multi-banked SRAM (Section 2.11.3) with `B ≥ 3` banks allows the three write streams to target different banks in the common case. Bank conflicts occur when two write streams target the same bank; the priority table in Section 2.11 resolves these. A losing writer must retry in the next cycle or buffer the write in a per-bank write queue.

**Alternative: Multi-port register file.** For small ROBs (≤64 entries), a true multi-port register file (2R/3W) avoids banking entirely. Area scales as `O(ports² × entries)`, so this is only feasible for small ROBs. For larger ROBs, banked SRAM with conflict resolution is preferred.

#### 2.11.1 Read-After-Write Hazards

The following same-cycle read-after-write (RAW) hazards exist and must be resolved by the SRAM access schedule:

| Hazard | Reader | Writer | Resolution |
|--------|--------|--------|------------|
| **WB→Commit RAW** | Commit reads ROB head for commit eligibility check | WB writes `can_commit`, `executed`, `fault` to same entry | **Two-phase access:** WB writes in first half-cycle, Commit reads in second half-cycle. The commit decision sees the updated state in the same cycle N. This is the critical timing path for same-cycle commit of completing instructions. |
| **Squash→Recovery RAW** | Recovery walk reads `prev_phys_reg`, `phys_dest_reg` from entries | Squash invalidation writes `status=Squashed` to same entries | **No hazard:** Squash invalidation only modifies `status` and `can_commit` fields — it does not overwrite the register mapping fields that the recovery walk reads. The opposite-direction walks (recovery: squash-point→tail, invalidation: tail→head) provide additional ordering, but correctness does not depend on equal `SquashWidth` (Section 2.7.5). |
| **Rename→Commit RAW** | Commit reads newly-inserted head entry | Rename writes entry at tail | **Harmless by construction:** Rename inserts at tail; Commit reads at head. These only alias when ROB has exactly 1 entry, in which case head == tail. On the insert cycle, the entry is not yet commit-eligible (`can_commit = 0` unless NOP with both flags set). For NOPs inserted with `can_commit = executed = 1`, the two-phase access resolves the hazard: the NOP's `can_commit` flag is written in the write phase (Rename insert) and read in the read phase (Commit head read) of the same cycle, so Commit observes the updated `can_commit = 1`. |
| **Commit retire→Commit read RAW** | Commit reads next head after retiring | Commit retires current head, advancing head pointer | **Within-Commit sequencing:** Retire first, then re-read head for the next iteration of the commit loop. The retire operation writes the updated head pointer; the subsequent head read uses the new pointer. This is internal Commit sequencing, not an SRAM hazard. |
| **Commit clear canCommit→WB update RAW** | WB update writes `can_commit = 1` to entry | Commit clears `can_commit = 0` on same entry | **Priority ordering:** WB update (priority 3) has higher priority than Commit clear canCommit (priority 4). If both occur in the same cycle, the WB update takes effect. However, this scenario is unlikely by construction: Commit only clears canCommit on non-speculative instructions that have not yet executed, and WB update only writes to instructions that have completed execution. A non-speculative instruction cannot have both a pending clear and a WB update in the same cycle. |

#### 2.11.2 Half-Cycle Access Schedule

The recommended two-phase access schedule for a 1R/1W SRAM:

```
First half-cycle (write phase):
  - Squash invalidation writes (up to SquashWidth entries)
  - WB completion writes (up to MaxWidth entries, associative lookup)
  - Commit clear canCommit writes (1 entry, associative lookup)
  - Rename insert writes (up to InsertWidth entries at tail)

Second half-cycle (read phase):
  - Recovery walk reads (up to SquashWidth entries)
  - Commit head read (1 entry at head)
```

**Conflict resolution:** If Commit read and WB update target the same entry in the same cycle, the WB update takes priority (it writes the latest state) and Commit reads the updated value in the second half-cycle. This is consistent with the combinational (same-cycle) WB→ROB timing specified in the top-level spec (Section 3.4.17).

If multiple writes target the same ROB entry in the same cycle (e.g., WB update + squash invalidation), the squash invalidation takes priority — a squashed instruction's WB update is discarded. This is enforced by the priority ordering (squash > WB).

**Half-cycle waveform (2R/2W configuration):**

```
          ┌──────────────────────┐──────────────────────┐──────────────────────┐
clk       │                      │                      │                      │
          └──────────────────────┘──────────────────────┘──────────────────────┘

          ║ WRITE PHASE          ║ READ PHASE           ║ WRITE PHASE          ║
          ║ (rising → mid)       ║ (mid → rising)       ║ (rising → mid)       ║
          ║                      ║                      ║                      ║
Cycle N:  ║ Squash invalidation  ║ Recovery walk read   ║                      ║
          ║ WB update writes     ║ Commit head read     ║                      ║
          ║ Commit clear canCmt  ║                      ║                      ║
          ║ Rename insert writes ║                      ║                      ║
          ║                      ║                      ║                      ║
Cycle N+1:║ ...                  ║ ...                  ║                      ║
          ╟──────────────────────╫──────────────────────╫──────────────────────╢

          ↑                      ↑                      ↑
        rising                 mid                    rising
         edge                  edge                    edge

Write phase order (within first half-cycle):
  1. Squash invalidation (priority 1) → write port 3
  2. WB update (priority 3)            → write port 2
  3. Commit clear canCommit (priority 4)→ write port 2 (after WB)
  4. Rename insert (priority 6)        → write port 1

Read phase order (within second half-cycle):
  1. Recovery walk read                → read port 2
  2. Commit head read                  → read port 1
```

The write phase occurs first so that the read phase in the same cycle observes the updated state. This is critical for the WB→Commit RAW hazard: WB writes `can_commit = 1` in the write phase, and Commit reads the updated `can_commit` in the read phase of the same cycle, enabling same-cycle commit of completing instructions.

> **High-frequency fallback:** At high frequencies (e.g., >2 GHz), the half-cycle window may be too short for SRAM write + read propagation. If half-cycle timing cannot close, the fallback is **1-cycle WB→Commit latency**: Commit sees WB updates in cycle N+1 instead of cycle N. In this mode, the two-phase schedule is replaced with a single-phase registered-read design: WB writes are registered at the rising edge of cycle N, and Commit reads the updated state in cycle N+1. The performance impact is estimated at 1–3% IPC loss for typical workloads due to the 1-cycle delay for same-cycle commit of completing instructions. The `WB_ROB_LOOKUP_LATENCY` parameter (Section 6) should be set to 1 when this fallback is used.

#### 2.11.3 Multi-Banked Configuration

For higher throughput, the ROB SRAM can be partitioned into `B` banks of `ROBSize/B` entries each. Banking eliminates conflicts between unrelated access streams:

- **Bank assignment:** Bank = `slot_index mod B`.
- **Sequential accesses (insert, retire, walks):** These stride across banks, providing automatic interleaving with no bank conflicts.
- **WB associative lookup:** Sequentially searches all banks (CAM-like) or uses direct index computation (Section 2.5). With direct index computation, only the target bank is accessed.
- **Minimum banking for conflict-free sequential + random:** 2 banks allow retire reads and WB writes to target different banks when stride ≥ 2. With `SquashWidth ≥ 2`, squash walks also avoid conflicts.

### 2.12 Find Instruction by Sequence Number

Commit may need to locate a specific instruction in the ROB by sequence number (e.g., for store-conditional or interrupt handling). The `rob_find_req` interface supports this:

```
for slot in head_ptr[tid] .. tail_ptr[tid]-1 (modular):
    if rob_entry[slot].seqnum == rob_find_seqnum:
        rob_find_inst ← rob_entry[slot]
        return
rob_find_inst ← invalid
```

In a circular SRAM with monotonic sequence numbers, this can be optimized to a direct index computation (O(1)) as described in Section 2.5.

> **Usage and latency:** In gem5, `findInst()` ([rob.cc:514-523](file:///home/cp/gem5/src/cpu/o3/rob.cc#L514-L523)) is used for store-conditional handling and interrupt injection — it is an infrequent operation (not on the critical commit path). With direct index computation (Section 2.5, approach 1), the lookup is combinational (0-cycle latency). With CAM (approach 2), the lookup is also combinational (0-cycle, parallel match). With SRAM index array (approach 3), the latency is 0 cycles if the index array is a register file, or 1 cycle if it is a synchronous SRAM read. The recommended implementation uses the same lookup approach as WB→ROB (Section 2.5), sharing the seqnum-to-index mapping hardware. The `rob_find_inst` response latency is therefore: 0 cycles for approaches (1) and (2), 0–1 cycles for approach (3) — matching the WB→ROB lookup timing per the `WB_ROB_LOOKUP_LATENCY` parameter (Section 6).

### 2.13 ROB Fullness Back-Pressure on Rename

When the ROB is full, Rename must not attempt to insert new instructions. The back-pressure mechanism operates through the `rob_free_entries` and `rob_is_full` signals:

**Back-pressure protocol:**

1. **Query:** Rename asserts `rob_free_entries_req` (combinational) each cycle before attempting inserts.
2. **Response:** The ROB returns `rob_free_entries[tid]` (combinational, same cycle) and `rob_is_full[tid]` (combinational, same cycle).
3. **Stall decision:** Rename stalls when `rob_free_entries[tid] < num_instructions_to_insert`. If `rob_is_full[tid] = 1`, no inserts are possible for that thread.
4. **Insert guard:** The ROB's insert logic asserts `rob_insert_ack[i] = 0` for any slot where `count[tid] == maxEntries[tid]` (i.e., the ROB would overflow). In gem5, `ROB::insertInst()` contains `assert(numInstsInROB != numEntries)` ([rob.cc:201](file:///home/cp/gem5/src/cpu/o3/rob.cc#L201)) — the caller is responsible for ensuring the ROB is not full. In hardware, this assert becomes a gate: Rename must not assert `rob_insert_req_valid[i]` when `rob_is_full[tid] = 1`.

**Back-pressure propagation path:**

```
ROB full → rob_is_full[tid]=1 → Rename stalls → bc_rename_block=1 → Decode stalls
```

The `rob_free_entries` signal is also broadcast to IEW via the backward bus (`bc_free_rob_entries`, gated by `bc_used_rob`) after Commit processes ROB entry count changes ([commit.cc:868-870](file:///home/cp/gem5/src/cpu/o3/commit.cc#L868-L870)). This allows IEW to track ROB availability for dispatch decisions.

**Timing:** The `rob_free_entries` query is combinational — Rename sees the updated free count in the same cycle that entries are freed (by retire or squash completion). However, the free count update from retire occurs in the second half-cycle (Section 2.11.2), so Rename's insert in the first half-cycle of cycle N sees the free count from the end of cycle N-1. If Commit retires entries in cycle N, the freed capacity is visible to Rename starting in cycle N+1. This one-cycle lag applies only to `rob_free_entries` (because retire updates `count` in the second half-cycle, and `rob_free_entries` requires a subtraction `maxEntries - count` whose result depends on the post-retire `count` value). The `rob_is_empty[tid]` signal is combinational and reflects the current `count[tid]` in the same cycle with no lag — it is a simple structural comparison (`count[tid] == 0`) that is not affected by the half-cycle access schedule because the comparison is against the registered `count` value (which is always up-to-date at the start of the cycle), whereas `rob_free_entries` requires the post-retire `count` value that is only available after the second half-cycle.

**Interaction with SMT policies:** Under Partitioned and Threshold policies, each thread has its own `rob_free_entries[tid]` based on `maxEntries[tid] - count[tid]`. Under Dynamic policy, all threads share the global free count `ROBSize - sum(count[tid'])`, and a thread can be stalled even if its own `count[tid] < maxEntries[tid]` because another thread has consumed the shared capacity.

> **IQ wakeup vs. Scoreboard update ordering note:** When WB→ROB updates arrive (Section 2.5), the `wb_rob_update_dest_reg` and `wb_rob_update_set_completed` signals are also routed to the IQ for wakeup and to the Scoreboard for ready-bit updates. The ROB does not control the ordering of these side-channel updates — it merely stores the WB data. The IQ uses its own internal `regScoreboard` for wakeup decisions (independent of the main Scoreboard — see IQ block spec Section 2.16, cross-block note X-15), so IQ wakeup and main Scoreboard updates are independent same-cycle events. The main Scoreboard update is consumed by Rename (for source readiness queries) and by the ROB (for commit eligibility), not by the IQ wakeup path. This ordering is managed by the IEW/Scoreboard blocks, not by the ROB. The ROB's role is limited to storing the WB data and exposing `can_commit` for commit eligibility.

---

## 3. Interfaces

**Top-level spec signal consistency note:** All signals defined in
this block spec that were previously missing or had discrepancies in the
top-level spec's interface signal tables have now been resolved.

| Signal | Block Spec Section | Top-Level Spec Section | Gap | Status |
|--------|-------------------|----------------------|-----|--------|
| `rob_clear_can_commit_req` | 3.5 | 3.3.12 | Missing from Commit → ROB table | **[Resolved]** — Present at L1901 |
| `rob_clear_can_commit_seqnum` | 3.5 | 3.3.12 | Missing from Commit → ROB table | **[Resolved]** — Added at L1904 |
| `rob_clear_can_commit_thread` | 3.5 | 3.3.12 | Missing from Commit → ROB table | **[Resolved]** — Present at L1902 |
| `rob_youngest_seqnum` | 3.6 | 3.3.12 | Missing from ROB → Commit table | **[Resolved]** — Added to ROB→Commit response table |
| `rob_entries_changed` | 3.6 | 3.3.12 | Missing from ROB → Commit table | **[Resolved]** — Added to ROB→Commit response table |
| `rob_squash_walk_abort` | 3.4 | 3.3.4 | Missing from ROB → Rename squash recovery walk response table | **[Resolved]** — Added at L1150 |
| `rob_is_full` width | 3.2 | 3.3.4 | Width mismatch: block spec defines `MaxThreads` (per-thread vector); top-level spec defines `1` | **[Resolved]** — Width updated to `MaxThreads` at L1131 |
| `rob_head_ready_per_thread[MaxThreads]` | 3.6 | 3.3.12 | Missing from ROB → Commit table | **[Resolved]** — Added to ROB→Commit response table |
| `rob_head_valid_per_thread[MaxThreads]` | 3.6 | 3.3.12 | Missing from ROB → Commit table | **[Resolved]** — Added to ROB→Commit response table |

### 3.1 Rename → ROB (Insert Request — up to InsertWidth per cycle)

> **Cross-reference:** The signal definitions in this section correspond to the top-level spec's Rename↔ROB interface (Section 3.3.4 of [HW_Friendly_O3_Architecture_Spec.md](HW_Friendly_O3_Architecture_Spec.md)). The top-level spec provides the interface overview and rationale for the Rename→ROB direct insertion deviation; this block spec provides the definitive signal-level detail including per-field widths and semantics.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_req_valid[InsertWidth]` | InsertWidth | Per-instruction request to insert. **Timing:** Combinational (same-cycle as insert). |
| `rob_insert_thread` | ThreadIdWidth | Thread ID. **Timing:** Combinational with request. |
| `rob_insert_inst[InsertWidth]` | DynInstWidth × InsertWidth | Instructions to insert (see Section 4.2 for sub-field breakdown). **Timing:** Combinational with request. |
| `rob_insert_set_can_commit[InsertWidth]` | InsertWidth | Mark instruction as commit-ready at insert time. Required for non-speculative instructions (store conditionals, barriers, general non-speculative ops) and **mandatory for NOPs** (which bypass IQ entirely and never receive WB→ROB updates — see Section 2.2). **Timing:** Combinational with request. |
| `rob_insert_set_executed[InsertWidth]` | InsertWidth | Mark instruction as already executed at insert time. **Only NOPs** — these bypass IQ entirely and call `setExecuted()` at dispatch time ([iew.cc:1054](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1054)). When set, no WB→ROB update will ever arrive for this entry. Must be accompanied by `rob_insert_set_can_commit = 1`. **Timing:** Combinational with request. |
| `rob_free_entries_req` | 1 | Query free ROB entries (combinational read). **Timing:** Combinational. **Thread context:** The thread being queried is implicit — Rename processes one thread per cycle, and the thread ID is carried by the concurrent `rob_insert_thread` signal. For SMT designs where Rename may process multiple threads per cycle, an explicit `rob_free_entries_thread` signal (ThreadIdWidth) should be added to disambiguate. |

### 3.2 ROB → Rename (Insert Response)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_insert_ack[InsertWidth]` | InsertWidth | Per-instruction insertion acknowledged. **Timing:** Asserted in the same cycle as `rob_insert_req_valid`. De-asserted (0) for slot `i` if ROB is full or `rob_insert_req_valid[i] = 0`. |
| `rob_free_entries` | log2(ROBSize+1) | Number of free ROB entries for the queried thread |
| `rob_is_full` | MaxThreads | Per-thread ROB fullness indicator. `rob_is_full[tid] = 1` when thread `tid` cannot insert more instructions. For Partitioned/Threshold policies: `count[tid] == maxEntries[tid]`. For Dynamic policy: `sum(count[tid'] for all active tid') == ROBSize` — all threads see the same value since they share a single pool. Equivalent pointer-based condition: `(tail_ptr[tid] + 1) mod ROBSize == head_ptr[tid]` — **this only applies to Partitioned and Threshold policies** where each thread's head/tail are offsets within a dedicated partition. For Dynamic policy, different threads' entries are interleaved in the shared SRAM — a thread's `head_ptr` and `tail_ptr` are independent global indices that do not bound a contiguous region, so the pointer-based condition is meaningless; use the count-based condition instead. The count-based condition is preferred for hardware because `count[tid]` is already maintained for free-entry queries and avoids the modular comparison. |
| `rob_is_empty` | 1 | ROB is empty for the queried thread. Simple structural check — do not confuse with `bc_rob_empty`. |

> **`rob_free_entries` routing and thread scope:** The `rob_free_entries` signal is generated by the ROB and routed to both Rename (Section 3.2) and Commit (Section 3.6). Both consumers see the same value. Rename uses it for structural hazard checking before insert; Commit uses it for backward-bus broadcast to IEW (`bc_free_rob_entries`, gated by `bc_used_rob`). **Thread scope:** `rob_free_entries` carries the free count for the thread specified by the concurrent request signal — `rob_free_entries_req` for Rename queries and `rob_read_head_thread` for Commit queries. The signal is implicitly per-thread: when Rename queries free entries for thread `tid`, the response reflects `rob_free_entries[tid]` per the formula in Section 2.9. For multi-thread configurations, the signal width of `log2(ROBSize+1)` represents a single thread's free count at a time, qualified by the thread ID on the concurrent request.

### 3.3 Rename → ROB (Squash Recovery Walk Request)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_req` | 1 | Request ROB walk for squash recovery. **Timing:** One-cycle pulse. |
| `rob_squash_walk_thread` | ThreadIdWidth | Thread to walk. **Timing:** Combinational with request. |
| `rob_squash_walk_start_seqnum` | SeqNumWidth | Starting sequence number (squash point). **Timing:** Combinational with request. |

### 3.4 ROB → Rename (Squash Recovery Walk Response — `SquashWidth` entries per cycle)

> **Cross-reference:** The `rob_squash_walk_*` signals defined in this section are consumed by the Rename block's squash recovery logic. The Rename block spec ([Rename_Block_Spec.md](Rename_Block_Spec.md)) documents how these signals are used for `rmap_set_req` (rename map restoration) and `freeingInProgress` population (physical register reclamation). The top-level spec Section 3.3.14 lists these signals in the Rename↔ROB interface table. This block spec owns the signal definitions and timing; the Rename block spec owns the consumption semantics.

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_squash_walk_valid[SquashWidth]` | SquashWidth | Walk entry is valid (array: one per walk slot). **Timing:** Multi-cycle streaming, valid each cycle during walk. |
| `rob_squash_walk_seqnum[SquashWidth]` | SeqNumWidth × SquashWidth | Sequence number of current entry. **Timing:** Valid when corresponding `rob_squash_walk_valid` is asserted. |
| `rob_squash_walk_num_dests[SquashWidth]` | log2(MaxDestRegs+1) × SquashWidth | Number of destination registers. **Timing:** Valid when corresponding `rob_squash_walk_valid` is asserted. |
| `rob_squash_walk_arch_reg[SquashWidth][MaxDestRegs]` | RegIdWidth × SquashWidth × MaxDestRegs | Architectural register for rename map restore. **Naming note:** This signal corresponds to the `flat_dest_reg[]` field in the ROB entry (Section 4.0) — both carry the full `RegId` (register class + index). The different naming reflects the consumer perspective: `arch_reg` in the walk response emphasizes its use for `rmap_set_req(archReg, prevPhysReg)`, while `flat_dest_reg` in the entry format emphasizes the storage layout. **Timing:** Valid when corresponding `rob_squash_walk_valid` is asserted. |
| `rob_squash_walk_prev_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Previous physical register (for `rmap_set_req`). **Timing:** Valid when corresponding `rob_squash_walk_valid` is asserted. |
| `rob_squash_walk_new_phys_reg[SquashWidth][MaxDestRegs]` | PhysRegIdWidth × SquashWidth × MaxDestRegs | Allocated physical register (for `freeingInProgress`). **Timing:** Valid when corresponding `rob_squash_walk_valid` is asserted. |
| `rob_squash_walk_done` | 1 | Walk complete — all entries from start to tail processed. **Timing:** Asserted in the same cycle as the last valid data. |
| `rob_squash_walk_abort` | 1 | Walk aborted due to a new squash request (Section 2.7.5). Rename must discard any partially-processed walk data. **Timing:** Asserted for one cycle when a new squash supersedes the active walk. De-asserted when the new walk begins. |

> **Recovery walk response bus bandwidth:** The walk response bus carries 6 signal groups × `SquashWidth × MaxDestRegs` entries per cycle. For typical parameters (`SquashWidth=8, MaxDestRegs=4, RegIdWidth=16, PhysRegIdWidth=10`): `rob_squash_walk_arch_reg` = 8 × 4 × 16 = 512 bits, `rob_squash_walk_prev_phys_reg` = 8 × 4 × 10 = 320 bits, `rob_squash_walk_new_phys_reg` = 8 × 4 × 10 = 320 bits, `rob_squash_walk_seqnum` = 8 × 48 = 384 bits, `rob_squash_walk_num_dests` = 8 × 2 = 16 bits, `rob_squash_walk_valid` = 8 bits. Total ≈ 1.6 Kbits/cycle sustained for the walk duration. For a 256-entry ROB at `SquashWidth=8`, this is 32 cycles × 1.6 Kbits ≈ 51 Kbits total. This is a significant wiring burden — the `arch_reg` and `phys_reg` arrays dominate. Implementations may choose to serialize the `MaxDestRegs` dimension (1 dest reg per cycle per entry) to reduce bus width at the cost of longer walk latency. The `WALK_DEST_SERIALIZATION` design parameter (Section 6) captures this trade-off: when set to 1, each walk entry takes `MaxDestRegs` cycles to transmit all destination registers, increasing walk latency by `MaxDestRegs×` but reducing bus width by ~75%.
>
> **`flat_dest_reg` compression for recovery walk bus:** The `rob_squash_walk_arch_reg` signal group accounts for ~32% of the total walk bus bandwidth (512 of ~1600 bits). The `RegIdWidth = 16` bits per register carries a register class (3–4 bits) and an index (5–7 bits). For ISAs with ≤32 registers per class, a compressed encoding of 9–10 bits per register (3 bits class + 6–7 bits index) would reduce `rob_squash_walk_arch_reg` from 512 to ~288–320 bits, saving ~192–224 bits/cycle (~12–14% total bus reduction). **This compression is recommended for area-constrained designs** where the ~1.6 Kbits/cycle bus width is prohibitive — it reduces wiring area with no latency penalty. The Rename consumer must decompress the encoding back to the full `RegId` format for `rmap_set_req` dispatch. The compression is compatible with both `WALK_DEST_SERIALIZATION = 0` and `WALK_DEST_SERIALIZATION = 1` modes.

### 3.5 Commit → ROB (Read / Retire / Squash / Find / Clear CanCommit)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_read_head_req` | 1 | Read head instruction |
| `rob_read_head_thread` | ThreadIdWidth | Thread ID |
| `rob_retire_req` | 1 | Retire head instruction(s) |
| `rob_retire_thread` | ThreadIdWidth | Thread ID |
| `rob_retire_count` | log2(commitWidth+1) | Number of instructions to retire (up to `commitWidth`). **Semantics:** This is a hint from Commit indicating the maximum number of instructions it intends to retire this cycle. The ROB retire loop (Section 2.6.2) retires up to `min(rob_retire_count, commitWidth)` instructions, stopping early if a non-committable entry is encountered. In gem5, `retireHead()` retires one instruction at a time and Commit loops externally — the hardware retire loop consolidates this into a single multi-retire operation bounded by `rob_retire_count`. |
| `rob_squash_req` | 1 | Squash request |
| `rob_squash_seqnum` | SeqNumWidth | Squash all younger than this |
| `rob_squash_thread` | ThreadIdWidth | Thread ID |
| `rob_find_req` | 1 | Find instruction by seqNum. **Timing:** Combinational |
| `rob_find_thread` | ThreadIdWidth | Thread ID for find operation. **Timing:** Combinational with req |
| `rob_find_seqnum` | SeqNumWidth | Sequence number to find. **Timing:** Combinational with req |
| `rob_clear_can_commit_req` | 1 | Clear canCommit flag on specified entry (Section 2.6.3) |
| `rob_clear_can_commit_seqnum` | SeqNumWidth | Sequence number of entry to clear |
| `rob_clear_can_commit_thread` | ThreadIdWidth | Thread ID |

### 3.6 ROB → Commit (Response)

| Signal | Width | Description |
|--------|-------|-------------|
| `rob_head_inst` | DynInstWidth | Head instruction data (see Section 4.1 for field breakdown). **Timing:** Combinational read — valid in the same cycle as `rob_read_head_req`. |
| `rob_head_ready` | 1 | Head instruction ready to commit (`can_commit == true`). **Timing:** Combinational — derived from `rob_entry[head_ptr].can_commit` in the same cycle as the head read. Valid whenever `rob_head_valid = 1`. |
| `rob_head_valid` | 1 | Head instruction exists (ROB not empty). **Timing:** Combinational — derived from `count[tid] > 0`. Always valid. |
| `rob_head_ready_per_thread[MaxThreads]` | MaxThreads | Per-thread head ready signals. `rob_head_ready_per_thread[tid] = 1` when thread `tid` has a committable head instruction. **Timing:** Combinational — per-thread OR of `count[tid] > 0 && rob_entry[head_ptr[tid]].can_commit`. Used by Commit for thread selection arbitration (Section 3.6 note). |
| `rob_head_valid_per_thread[MaxThreads]` | MaxThreads | Per-thread head valid signals. `rob_head_valid_per_thread[tid] = 1` when thread `tid` has at least one entry in the ROB (`count[tid] > 0`). **Timing:** Combinational. Used by Commit for thread selection arbitration. |
| `rob_retire_ack` | 1 | Retire acknowledged. **Timing:** Asserted in the same cycle as `rob_retire_req`. |
| `rob_retire_count_actual` | log2(commitWidth+1) | Number of instructions actually retired this cycle. **Timing:** Same cycle as `rob_retire_req`. |
| `rob_squash_ack` | 1 | Squash completed. **Timing:** Asserted `ceil(num_squashed / SquashWidth)` cycles after `rob_squash_req` (Section 2.7.4). Same-cycle only for empty ROB. |
| `rob_find_inst` | DynInstWidth | Found instruction. **Timing:** Combinational for direct-index lookup (approach 1) or CAM (approach 2); 1-cycle latency for synchronous SRAM index array (approach 3, Section 2.5). |
| `rob_can_commit` | 1 | Some head is committable across all threads (gem5: `ROB::canCommit()`). **Timing:** Combinational — OR-reduction of per-thread `rob_head_ready_per_thread[tid]`. Always valid. |
| `rob_free_entries` | log2(ROBSize+1) | Free ROB entries (per thread) |
| `rob_youngest_seqnum` | SeqNumWidth | Sequence number of the youngest (most recently inserted) instruction per thread. Updated on each insert (Section 2.2). Used by Commit for squash validation: a squash from IEW is only accepted if `squashedSeqNum <= rob_youngest_seqnum` ([commit.cc:788](file:///home/cp/gem5/src/cpu/o3/commit.cc#L788)). Replaces gem5's Commit-internal `youngestSeqNum[tid]` ([commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)). |

> **`rob_youngest_seqnum` vs. `doneSeqNum`:** Do not conflate `rob_youngest_seqnum` with `doneSeqNum`. In gem5, `doneSeqNum` is set to `head_inst->seqNum` at commit time ([commit.cc:1013](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1013)) and broadcast to IEW for store writeback initiation (`commitStores()`, `commitLoads()` at [iew.cc:1494-1496](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494-L1496)) and to Rename for history buffer cleanup ([rename.cc:458-462](file:///home/cp/gem5/src/cpu/o3/rename.cc#L458-L462)). `rob_youngest_seqnum` is a different value — it tracks the most recently *inserted* instruction, while `doneSeqNum` tracks the most recently *committed* instruction. `doneSeqNum` is a Commit-internal signal broadcast via the `commitInfo` inter-stage bus; it is not an ROB signal. The ROB does not generate or consume `doneSeqNum`.
| `rob_entries_changed` | MaxThreads | Per-thread pulsed signal asserted for one cycle when `count[tid]` changes (insert, retire, squash completion). Used by Commit to gate `checkEmptyROB` and broadcast free-entry counts to IEW (Section 2.10). Replaces gem5's Commit-internal `changedROBNumEntries[tid]`. |
| `rob_clear_can_commit_ack` | 0 (not implemented) | Acknowledgment that canCommit was cleared on the requested entry. **This signal is not implemented.** Since `rob_clear_can_commit` always targets the current head entry (Section 2.6.3), Commit already knows the operation's target via `head_ptr[tid]`. Commit can verify the clear by re-reading `rob_head_ready` in the next cycle (which will show `can_commit = 0`). Omitting this signal saves 1 signal in the ROB→Commit bus and eliminates unnecessary interface complexity. This row is retained for documentation purposes only — implementations must not wire this signal. |

> **`rob_can_commit` interaction with Commit's thread selection policy:** The `rob_can_commit` signal is an OR-reduction of per-thread `rob_head_ready_per_thread[tid]` signals. It serves as a **quick check** for Commit: if `rob_can_commit = 0`, no thread has a committable head and Commit can skip its thread selection logic entirely (power optimization). When `rob_can_commit = 1`, Commit must perform thread arbitration to select which thread to commit from. The thread selection policy (round-robin, oldest-first, etc.) is a Commit-internal decision — the ROB does not influence thread priority. The ROB exposes per-thread `rob_head_valid_per_thread[tid]` and `rob_head_ready_per_thread[tid]` signals (listed above in this table) that Commit uses for arbitration. In gem5, `ROB::canCommit()` ([rob.cc:275-285](file:///home/cp/gem5/src/cpu/o3/rob.cc#L275-L285)) iterates over all active threads checking `isHeadReady(tid)`, which is equivalent to computing this OR-reduction.

### 3.7 WB → ROB (Completion Status Update — up to MaxWidth per cycle)

| Signal | Width | Description |
|--------|-------|-------------|
| `wb_rob_update_valid[MaxWidth]` | MaxWidth | Per-instruction valid signals. **Timing:** Combinational. |
| `wb_rob_update_seqnum[MaxWidth]` | SeqNumWidth | ROB entry to update (sequence number). **Timing:** Combinational. |
| `wb_rob_update_dest_reg[MaxWidth][MaxDestRegs]` | PhysRegIdWidth | Destination physical register indices. **Not stored in ROB entry** — carried on the bus for IQ wakeup and scoreboard update consumers. The ROB already stores `phys_dest_reg` from rename-time insertion. **Timing:** Combinational. |
| `wb_rob_update_result[MaxWidth][MaxDestRegs]` | RegDataWidth | Execution result data. **Not stored in ROB entry** — written to the physical register file by IEW/writeback. Carried on the bus for pass-through to PhysRegFile. **Timing:** Combinational. |
| `wb_rob_update_fault[MaxWidth]` | FaultWidth | Fault encountered during execution (0 = no fault). Written to ROB entry `fault` field. **Timing:** Combinational; written to SRAM in first half-cycle (Section 2.11.2). |
| `wb_rob_update_set_completed[MaxWidth]` | 1 | Mark instruction as execution-complete. Sets ROB entry `executed ← 1` and `status ← CanCommit` (if `set_can_commit` is also asserted). Gem5: `setExecuted()`. **Timing:** Combinational; written to SRAM in first half-cycle. |
| `wb_rob_update_set_can_commit[MaxWidth]` | 1 | Mark instruction as commit-ready. Sets ROB entry `status ← CanCommit` and `can_commit ← 1`. Gem5: `setCanCommit()`. **Timing:** Combinational; written to SRAM in first half-cycle. |
| `wb_rob_update_misc_reg_val[MaxWidth][MaxMiscRegs]` | DataWidth × MaxMiscRegs | Misc register destination values. Written to ROB entry `dest_misc_reg_val[]` for commit-time `updateMiscRegs()`. **Timing:** Combinational; written to SRAM in first half-cycle. |
| `wb_rob_update_branch_taken[MaxWidth]` | 1 | Actual branch direction (resolved at execute). Not stored in ROB. **Timing:** Combinational. |
| `wb_rob_update_branch_mispredict[MaxWidth]` | 1 | Branch mispredict detected. Not stored in ROB. **Timing:** Combinational. |
| `wb_rob_update_effective_addr[MaxWidth]` | AddrWidth | Effective address for load/store. Not stored in ROB. **Timing:** Combinational. |
| `wb_rob_update_size` | log2(MaxWidth+1) | Number of valid updates this cycle. **Timing:** Combinational. |

---

## 4. ROB Entry Format

> **Authoritative reference:** Section 4.0 (Unified SRAM Entry Storage Format) is the single authoritative reference for ROB entry field widths, write agents, and timing. Sections 4.1 and 4.2 are interface projections of the same physical entry from the Commit (read) and Rename (write) perspectives respectively — they use different signal names (e.g., `robhi_seqnum` vs. `robii_seqnum`) but refer to the same SRAM fields defined in Section 4.0. In case of any discrepancy, Section 4.0 takes precedence.

The ROB entry is a single physical structure. Fields are written at two distinct times: **Rename insert** (allocation) and **WB→ROB update** (execution completion). Both sections 4.1 and 4.2 describe the same entry from different access perspectives (read vs write).

### 4.0 Unified SRAM Entry Storage Format

The following table defines the definitive ROB entry layout as stored in the SRAM array. Each field lists its bit width, the agent that writes it, and the timing of the write. This is the single authoritative reference for SRAM width calculation and implementation.

| Field | Width | Written by | Write timing | Purpose |
|-------|-------|------------|--------------|---------|
| `seqnum` | SeqNumWidth (48–64) | Rename insert | Cycle N (insert) | Instruction identification; associative lookup key for WB→ROB and squash |
| `tid` | ThreadIdWidth (log2(MaxThreads)) | Rename insert | Cycle N (insert) | Thread ownership |
| `pc` | AddrWidth (64) | Rename insert | Cycle N (insert) | Instruction PC for commit-time fault reporting |
| `status` | 2 | Rename insert / WB→ROB / Squash | Cycle N (insert) / Cycle N+K (WB) / Cycle N+K (squash) | Lifecycle phase: InROB(0), CanCommit(1), Squashed(2) |
| `executed` | 1 | Rename insert / WB→ROB | Cycle N (insert, NOPs only) / Cycle N+K (WB) | Execution complete flag |
| `can_commit` | 1 | Rename insert / WB→ROB / Commit clear | Cycle N (insert) / Cycle N+K (WB) / Cycle N+K (clear) | Commit eligibility gate (independent of status) |
| `fault` | FaultWidth (8) | WB→ROB | Cycle N+K (WB) | Fault status; 0 = no fault |
| `num_dests` | log2(MaxDestRegs+1) (2) | Rename insert | Cycle N (insert) | Number of destination registers |
| `flat_dest_reg[MaxDestRegs]` | RegIdWidth × MaxDestRegs (16 × 4 = 64) | Rename insert | Cycle N (insert) | Architectical dest register IDs (class + index); for squash recovery `rmap_set_req(archReg, prevPhysReg)` and commit-time register class dispatch |
| `phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth × MaxDestRegs (10 × 4 = 40) | Rename insert | Cycle N (insert) | Speculative physical destination regs; committed on retire, freed on squash via `freeingInProgress` |
| `prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth × MaxDestRegs (10 × 4 = 40) | Rename insert | Cycle N (insert) | Previous physical regs; for commit-time reclamation (add to free list) and squash-time rename map restoration (`rmap_set_req`) |
| `is_store` | 1 | Rename insert | Cycle N (insert) | Store flag for commit store writeback |
| `num_misc_dests` | log2(MaxMiscRegs+1) (2) | Rename insert | Cycle N (insert) | Number of dest misc registers |
| `dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth × MaxMiscRegs (12 × 4 = 48) | Rename insert | Cycle N (insert) | Dest misc register indices for commit `updateMiscRegs()` |
| `dest_misc_reg_val[MaxMiscRegs]` | DataWidth × MaxMiscRegs (64 × 4 = 256) | WB→ROB | Cycle N+K (WB) | Dest misc register values for commit `updateMiscRegs()` |

**Total entry width (typical):** ~639 bits (see Section 8 for detailed breakdown).

> **Note on entry width estimate:** The ~639-bit total above is the **baseline** estimate that includes `dest_misc_reg_val[4] × DataWidth = 256` bits in the main entry. With the recommended separate sparse SRAM for `dest_misc_reg_val` (Section 8), the main entry width drops to ~383 bits (639 − 256 = 383), and the sparse misc-val SRAM holds the 256-bit field separately. The baseline estimate is provided for completeness; the sparse SRAM approach is recommended for area efficiency.

> **Write-time partitioning:** Fields written by Rename insert are stable from cycle N onward. Fields written by WB→ROB (`status`, `executed`, `can_commit`, `fault`, `dest_misc_reg_val`) are updated later when execution completes. The `can_commit` field has three possible writers: Rename insert (initial value), WB→ROB (re-assert on completion), and Commit clear (for non-speculative scheduling, Section 2.6.3). The `status` field has three possible writers: Rename insert (InROB), WB→ROB (CanCommit), and Squash (Squashed). Write priority on conflict: Squash > WB→ROB > Commit clear > Rename insert (matches Section 2.11 priority ordering).

> **Critical fields for commit-time register reclamation:** `prev_phys_reg[]` and `phys_dest_reg[]` are essential for both commit and squash paths. At commit, `phys_dest_reg[]` identifies which physical registers are now committed (architectural state), and `prev_phys_reg[]` identifies the old physical registers that can be freed (added to the free list via `cmt_fl_free_req`). At squash, `prev_phys_reg[]` provides the restore target for `rmap_set_req(archReg, prevPhysReg)`, and `phys_dest_reg[]` identifies the speculative physical registers to add to `freeingInProgress`. These fields are written once at Rename insert and never modified — they must be preserved through squash invalidation (the squash walk writes `status = Squashed` but does not overwrite `prev_phys_reg[]` or `phys_dest_reg[]`). This is why the recovery walk (Section 2.8) can read these fields from squashed entries.

> **Fields not stored in the ROB entry:** The `dependInsts` vector used by gem5's `MemDepUnit` ([mem_dep_unit.hh:201](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L201)) is **not** stored in the ROB entry — it is internal to the MemDepUnit. Similarly, IQ-related fields (issued status, source readiness), LSQ pointers, and scoreboard state are managed by their respective blocks and do not appear in the ROB entry. The ROB entry stores only the fields needed for commit-time state update and squash-time recovery.
>
> **Omitted gem5 `DynInst` flags:** In gem5, `insertInst()` sets `inst->setInROB()` ([rob.cc:218](file:///home/cp/gem5/src/cpu/o3/rob.cc#L218)) and `retireHead()` calls `head_inst->clearInROB()` and `head_inst->setCommitted()` ([rob.cc:251-252](file:///home/cp/gem5/src/cpu/o3/rob.cc#L251-L252)). The `inROB` and `committed` flags are used by gem5 for assertion checks and pipeline state tracking but are not needed in hardware where the ROB's `count` and pointer management implicitly track entry validity. An entry between `head_ptr` and `tail_ptr` is implicitly "in ROB," and retirement (advancing `head_ptr`) implicitly marks it as "committed." These flags are therefore omitted from the hardware entry format.

### 4.1 `rob_head_inst` — Read View (ROB → Commit)

Carried in `rob_to_commit` (Section 3.6). Used by Commit to determine if the head instruction can commit and to update pipeline state. This is the Commit-facing projection of the unified SRAM entry format (Section 4.0) — field widths and semantics are authoritative in Section 4.0; this section provides the interface signal names used by Commit.

| Field | Width | Description | Written by |
|-------|-------|-------------|------------|
| `robhi_seqnum` | SeqNumWidth | Sequence number | Rename insert |
| `robhi_tid` | ThreadIdWidth | Thread ID | Rename insert |
| `robhi_pc` | AddrWidth | Instruction PC | Rename insert |
| `robhi_status` | 2 | Instruction status: InROB(0), CanCommit(1), Squashed(2) | WB→ROB update or Squash |
| `robhi_executed` | 1 | Execution complete flag | WB→ROB update |
| `robhi_fault` | FaultWidth | Fault status (NoFault if none) | WB→ROB update |
| `robhi_can_commit` | 1 | Commit-ready flag (independent boolean; see Section 2.4 truth table) | WB→ROB update, Rename insert, or Commit clear (Section 2.6.3) |
| `robhi_num_dests` | log2(MaxDestRegs+1) | Number of destination registers | Rename insert |
| `robhi_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectical dest register IDs (full `RegId` carrying register class + index) | Rename insert |
| `robhi_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Speculative physical destination regs (committed on retire) | Rename insert |
| `robhi_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical regs (to reclaim on commit, to restore on squash) | Rename insert |
| `robhi_is_store` | 1 | Instruction is a store | Rename insert |
| `robhi_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers | Rename insert |
| `robhi_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices | Rename insert |
| `robhi_dest_misc_reg_val[MaxMiscRegs]` | DataWidth | Dest misc register values | WB→ROB update |

### 4.2 `rob_insert_inst` — Write View (Rename → ROB)

Carried in `rename_to_rob` for ROB entry allocation (Section 3.1). This is the Rename→ROB insert interface — an intentional HW deviation from gem5 where Commit inserts. This is the Rename-facing projection of the unified SRAM entry format (Section 4.0) — field widths and semantics are authoritative in Section 4.0; this section provides the interface signal names used by Rename.

| Field | Width | Description |
|-------|-------|-------------|
| `robii_seqnum` | SeqNumWidth | Sequence number |
| `robii_tid` | ThreadIdWidth | Thread ID |
| `robii_pc` | AddrWidth | Instruction PC |
| `robii_num_dests` | log2(MaxDestRegs+1) | Number of destination registers |
| `robii_flat_dest_reg[MaxDestRegs]` | RegIdWidth | Architectural dest register IDs (full `RegId` with register class + index; for squash recovery: used with `rmap_set_req` to restore arch→phys mappings) |
| `robii_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth | Physical destination registers (for commit: identify which phys regs are now committed) |
| `robii_prev_phys_reg[MaxDestRegs]` | PhysRegIdWidth | Previous physical register for each dest (critical for squash recovery: `rmap_set_req(archReg, prevPhysReg)`) |
| `robii_is_store` | 1 | Instruction is a store (for commit store writeback) |
| `robii_num_misc_dests` | log2(MaxMiscRegs+1) | Number of dest misc registers |
| `robii_dest_misc_reg_idx[MaxMiscRegs]` | MiscRegIdxWidth | Dest misc register indices (for commit `updateMiscRegs()`) |

### 4.3 Field Mapping from gem5 `RenameHistory`

This spec removes the Rename history buffer ([rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) and stores squash-recovery state directly in the ROB entry. The mapping is:

| `RenameHistory` field | ROB entry field | Purpose |
|-----------------------|-----------------|---------|
| `instSeqNum` | `robii_seqnum` | Instruction identification |
| `archReg` | `robii_flat_dest_reg[MaxDestRegs]` | Architectural register for squash recovery: `rmap_set_req(archReg, prevPhysReg)` |
| `newPhysReg` | `robii_phys_dest_reg[MaxDestRegs]` | Physical register allocated by this instruction; used at commit and squash for `freeingInProgress` |
| `prevPhysReg` | `robii_prev_phys_reg[MaxDestRegs]` | Previous physical register; critical for squash recovery and commit-time reclamation |

> **Structural difference:** `RenameHistory` has one entry per **destination register**, while the ROB has one entry per **instruction**. The ROB entry carries arrays (`robii_flat_dest_reg[]`, `robii_phys_dest_reg[]`, `robii_prev_phys_reg[]`) indexed by destination register number within the instruction. The ROB walk processes one instruction per step (with potentially multiple dest regs per step), while the history buffer walk processed one dest reg per step.

> **`RegId` note:** In gem5, `archReg` is of type `RegId` ([rename.hh:314](file:///home/cp/gem5/src/cpu/o3/rename.hh#L314)) which carries both the register class (IntRegClass, FloatRegClass, MiscRegClass, etc.) and the index within that class. A hardware implementation must carry the full register class + index in `robii_flat_dest_reg[]` to correctly dispatch `rmap_set_req` to the per-class rename map.

---

## 5. Timing

### 5.1 Per-Cycle Operations

| Cycle | Operation | Notes |
|-------|-----------|-------|
| N | **Insert** (Rename→ROB) | Up to `InsertWidth` instructions per thread. Tail pointer advances. `youngest_seqnum[tid]` updated. `rob_entries_changed[tid]` pulsed. |
| N | **Head read** (Commit←ROB) | Combinational read of head entry. `rob_head_inst` valid same cycle. |
| N | **WB update** (WB→ROB) | Up to `MaxWidth` entries updated. Associative lookup by `seqNum`. Same-cycle per top-level spec, requires two-phase access (Section 2.11.2) for RAW hazard resolution. |
| N | **Clear canCommit** (Commit→ROB) | 1 entry per cycle. Associative lookup by `seqNum`. `can_commit` cleared; re-asserted by subsequent WB update. |
| N | **Free-entry query** (Rename←ROB) | Combinational: `rob_free_entries` per policy (Section 2.9). |
| N | **Retire** (Commit→ROB) | Up to `commitWidth` instructions per thread. Head pointer advances, count decrements. `rob_entries_changed[tid]` pulsed. |
| N..N+K | **Squash** | `SquashWidth` entries invalidated per cycle. Multi-cycle for large squash ranges. `rob_entries_changed[tid]` pulsed on completion. Thread-exiting override: single-cycle full squash. |
| N..N+M | **ROB walk** | `SquashWidth` entries read per cycle. Rename stage stalled until complete. |

### 5.2 Squash Walk Bandwidth

The squash invalidation walk and the ROB recovery walk both operate at `SquashWidth` entries per cycle, using independent SRAM ports (write port 3 for invalidation, read port 2 for recovery — see Section 2.11). They proceed in parallel without sharing a bandwidth limit.

**Sizing guideline:** `SquashWidth` should be sized relative to ROB depth to bound worst-case squash latency. The recommended minimum is `SquashWidth ≥ ROBSize / 32`, which bounds the worst-case squash walk to ≤32 cycles. For performance-sensitive designs, `SquashWidth ≥ ROBSize / 16` (≤16 cycles) is preferred. With per-branch checkpointing (mandatory for `ROBSize > 64`), the effective walk length is bounded by `SquashCheckpointInterval`, not `ROBSize`, so the sizing guideline becomes `SquashWidth ≥ SquashCheckpointInterval / 8`.

| ROBSize | Without checkpointing (SquashWidth=8) | With checkpointing (SquashCheckpointInterval=32, SquashWidth=8) | `SquashWidth` for ≤4-cycle recovery (checkpointed) |
|---------|---------------------------------------|------------------------------------------------------------------|-----------------------------------------------------|
| 64 | 8 cycles | N/A (checkpointing not required) | N/A |
| 128 | 16 cycles | 4 cycles | `SquashWidth ≥ 8` |
| 256 | 32 cycles | 4 cycles | `SquashWidth ≥ 8` |
| 512 | 64 cycles (exceeds 32-cycle bound; use SquashWidth=16) | 4 cycles | `SquashWidth ≥ 8` |

**ROB walk latency (without checkpointing):**

```
walk_cycles = ceil(num_squashed / SquashWidth)
```

For a full 256-entry ROB with `SquashWidth = 8`: `walk_cycles = 32`.

**ROB walk latency (with per-branch checkpointing):**

```
walk_cycles = ceil(SquashCheckpointInterval / SquashWidth)
```

With `SquashCheckpointInterval = 32` and `SquashWidth = 8`: `walk_cycles = 4`.

### 5.3 Critical Paths

| Path | Latency | Notes |
|------|---------|-------|
| Rename → ROB insert → free-entry response | 0 cycles (combinational) | Free-entry query is a subtraction; insert writes are registered |
| Commit → ROB head read → commit decision | 0 cycles (combinational) | Head read is an SRAM read + field decode |
| WB → ROB update → commit eligibility | 0 cycles (same-cycle with two-phase access) | WB writes in cycle N first half-phase; Commit reads updated state in cycle N second half-phase. Per top-level spec, WB→ROB is same-cycle. This is **not** unconditional combinational timing — it requires two-phase clocking (Section 2.11.2) or equivalent scheduling to resolve the RAW hazard. |
| Commit clear canCommit → ROB entry update | 0 cycles (combinational) | Commit clears canCommit in cycle N via associative lookup. The entry is updated in the same cycle. Subsequent WB update re-asserts canCommit when execution completes. |
| Squash → ROB invalidation → walk complete | ceil(range / SquashWidth) cycles | Pipeline stalled for entire duration. Thread-exiting override: 1 cycle. |

---

## 6. Design Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `ROBSize` | int | 128–512 | Total number of ROB entries |
| `MaxWidth` | int | 4–8 | Maximum instructions processed per pipeline stage per cycle |
| `InsertWidth` | int | = min(MaxWidth, RenameWidth) | Maximum instructions inserted into ROB per cycle per thread. `RenameWidth` is the Rename stage bandwidth (defined in the Rename block spec and the top-level spec Section 2.3). |
| `commitWidth` | int | 4–8 | Maximum instructions committed/retired per cycle per thread |
| `MaxThreads` | int | 1–4 | Maximum number of hardware threads |
| `MaxDestRegs` | int | 2–4 | Maximum destination registers per instruction |
| `SquashWidth` | int | 4–8 | Number of entries invalidated or walked per cycle during squash. **It is recommended (but not mandatory) that this parameter is shared by both the squash invalidation walk and the recovery walk** (Section 2.7.5, point 4) — equal bandwidth simplifies the design. Implementations that require independent bandwidths may split this into `SquashInvalidationWidth` and `SquashRecoveryWidth`, but must ensure the recovery walk completes within the squash stall window. **Hardware mapping of gem5's `std::optional<unsigned> squashWidth`** ([rob.hh:295](file:///home/cp/gem5/src/cpu/o3/rob.hh#L295)): in gem5, an unspecified `squashWidth` means all instructions are squashed instantly in one cycle (unlimited bandwidth). In hardware, this is mapped to a **fixed parameter** — there is no "unlimited" mode. The thread-exiting override (Section 2.7.2) provides the equivalent of unlimited bandwidth for the special case of thread exit, where all remaining entries are squashed in one cycle regardless of `SquashWidth`. For normal squash operations, `SquashWidth` must be explicitly set. Sizing guideline: `SquashWidth ≥ ROBSize / 32` to bound worst-case squash latency to ≤32 cycles (see Section 5.2). |
| `SquashCheckpointInterval` | int | per-branch | Number of instructions between rename map checkpoints. Default: per-branch (every predicted branch instruction). **Mandatory for `ROBSize > 64`** per top-level spec Section 5.1. Must satisfy: `SquashCheckpointInterval × MaxDestRegs ≤ freeingInProgress_buffer_depth`. **Sizing formula:** `SquashCheckpointInterval = min(SquashWidth × target_recovery_cycles, ROBSize / numThreads)`, where `target_recovery_cycles` is the desired maximum squash recovery latency (e.g., 4–8 cycles). For example, with `SquashWidth = 8` and `target_recovery_cycles = 4`, `SquashCheckpointInterval = 32`. |
| `robPolicy` | enum | Dynamic | SMT ROB sharing policy: `Dynamic`, `Partitioned`, or `Threshold` |
| `smtROBThreshold` | int | — | Per-thread entry cap when `robPolicy = Threshold` |
| `SeqNumWidth` | int | 48–64 | Sequence number bit width |
| `ThreadIdWidth` | int | log2(MaxThreads) | Thread ID bit width |
| `RegIdWidth` | int | varies | Architectural register ID width (class + index) |
| `PhysRegIdWidth` | int | varies | Physical register ID width |
| `FaultWidth` | int | varies | Fault status encoding width |
| `WB_ROB_LOOKUP_LATENCY` | int | 0 | Latency of WB→ROB associative lookup in cycles. 0 = combinational (requires direct-index computation, approach 1, or CAM, approach 2). 1 = 1-cycle latency (allows SRAM index array, approach 3, with synchronous SRAM). When set to 1, WB→Commit same-cycle commit is not supported — Commit sees WB updates in the next cycle. When set to 0, the half-cycle access schedule (Section 2.11.2) enables same-cycle commit of completing instructions. |
| `INSERT_FLAG_LATENCY` | int | 0 | Latency of the IEW→Rename combinational feedback path for `rob_insert_set_can_commit` / `rob_insert_set_executed` (Section 2.2). 0 = combinational feedback (same-cycle): IEW evaluates instruction type during dispatch and drives flags back to Rename within the same cycle. The critical path is: IEW instruction type decode → flag assertion → Rename insert valid assertion → ROB entry write. This path traverses three pipeline stages (IEW decode, Rename insert, ROB SRAM write) combinationally and must close within the write phase of the half-cycle access schedule (Section 2.11.2). 1 = pipelined dispatch-time update: IEW writes the flags via the WB→ROB update port in the cycle after insert, adding 1 cycle of latency for NOP commit eligibility. When set to 1, NOPs are inserted with `can_commit = 0` and `executed = 0`, and the flags are updated in the next cycle via a dispatch-time WB port access (see Section 2.2 for the cycle-by-cycle protocol). **NOP commit latency impact:** When `INSERT_FLAG_LATENCY = 1`, a NOP inserted in cycle N is not commit-eligible until cycle N+1 — the 1-cycle delay is unavoidable because the flags arrive via the WB port rather than at insert time. Estimated IPC impact of `INSERT_FLAG_LATENCY = 1`: ~1% (engineering estimate, not validated against workload data; NOPs delayed by 1 cycle for commit eligibility). For high-frequency designs (>1.5 GHz), `INSERT_FLAG_LATENCY = 1` should be the default — the combinational feedback path traverses three pipeline stages (IEW decode → Rename insert → ROB SRAM write) and is unlikely to close timing within the write phase of the half-cycle access schedule at frequencies above 1.5 GHz. |
| `WALK_DEST_SERIALIZATION` | int | 0 | Controls serialization of destination register arrays on the recovery walk response bus (Section 3.4). 0 = all `MaxDestRegs` destination registers are driven in parallel per walk entry (full bus width, ~1.6 Kbits/cycle sustained for `SquashWidth=8, MaxDestRegs=4`). 1 = one destination register per cycle per walk entry (serialized). When set to 1, each walk entry takes `MaxDestRegs` cycles to transmit all destination registers instead of 1 cycle, increasing walk latency by `MaxDestRegs×` but reducing bus width by ~75% (the `rob_squash_walk_arch_reg`, `rob_squash_walk_prev_phys_reg`, and `rob_squash_walk_new_phys_reg` arrays are reduced from `[SquashWidth][MaxDestRegs]` to `[SquashWidth]`). Walk latency with serialization: `MaxDestRegs × ceil(num_squashed / SquashWidth)` cycles instead of `ceil(num_squashed / SquashWidth)`. For `MaxDestRegs=4`, this is a 4× increase in walk latency. Recommended for area-constrained designs where the ~1.6 Kbits/cycle bus width is prohibitive. |

---

## 7. gem5 Deviations

This spec intentionally deviates from the gem5 C++ implementation in several ways to produce a hardware-implementation-friendly design. The deviations are all internally consistent and cross-referenced with the top-level spec.

### 7.1 Data Structure: Circular SRAM vs. `std::list`

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Structure | `std::list<DynInstPtr>` per thread ([rob.hh:289](file:///home/cp/gem5/src/cpu/o3/rob.hh#L289)) | Circular SRAM ring buffer per thread |
| Head/Tail | STL iterators (`InstIt`) | Integer indices (`head_ptr`, `tail_ptr`) |
| Insertion | `push_back` ([rob.cc:205](file:///home/cp/gem5/src/cpu/o3/rob.cc#L205)) | SRAM write at `tail_ptr`, advance pointer |
| Retire | `erase(begin)` ([rob.cc:240](file:///home/cp/gem5/src/cpu/o3/rob.cc#L240)) | Advance `head_ptr` (no erase needed; slot is implicitly freed) |
| Squash walk | Linear scan from tail toward head ([rob.cc:330-366](file:///home/cp/gem5/src/cpu/o3/rob.cc#L330-L366)) | Modular decrement of `squash_it` with `SquashWidth`-bounded iterations |
| Area | Unbounded (dynamic allocation) | Fixed (`ROBSize × entry_width` SRAM) |

### 7.2 Direct Rename Insertion vs. Commit Insertion

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Insert caller | Commit stage ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)) | Rename stage |
| Rationale | Historical: Commit reads from `fromRename` queue | Eliminates one cycle of pipeline latency and the indirection through Commit |
| Squash recovery | Uses separate `historyBuffer` in Rename ([rename.hh:325](file:///home/cp/gem5/src/cpu/o3/rename.hh#L325)) | ROB entry carries `prevPhysReg` for squash recovery; history buffer eliminated |
| `youngestSeqNum` ownership | Commit-internal variable, updated during `getInsts()` ([commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)) | ROB-internal `youngest_seqnum[tid]`, updated on each insert (Section 2.2), exposed to Commit via `rob_youngest_seqnum` (Section 3.6) |
| `changedROBNumEntries` ownership | Commit-internal flag, set on insert/retire/squash events | ROB-generated `rob_entries_changed[tid]` pulse signal (Section 2.10, Section 3.6) |

### 7.3 ROB-Based Recovery vs. History Buffer Recovery

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Recovery data source | `historyBuffer[tid]` (separate `std::list<RenameHistory>` in Rename) | ROB entries (`robii_prev_phys_reg` arrays) |
| Walk granularity | One entry per **destination register** | One entry per **instruction** (arrays of dest regs) |
| Walk direction | Newest→oldest (history buffer uses `push_front`) | First entry after squash point→tail (older→newer, natural program order) |
| Area overhead | Separate history buffer SRAM | Additional fields in each ROB entry |

### 7.4 Squash Walk Bandwidth

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Squash rate | Unbounded software loop | `SquashWidth` entries per cycle (configurable) |
| `squashWidth` parameter | Optional (`std::optional<unsigned>` at [rob.hh:295](file:///home/cp/gem5/src/cpu/o3/rob.hh#L295)); negative = unbounded | Mandatory design parameter; 4–8 typical |
| Multi-cycle squash | N/A (single function call) | Explicit per-cycle iteration with `done_squashing` signal |
| Recovery latency | Instantaneous (software) | `ceil(range / SquashWidth)` cycles; checkpointing recommended for `ROBSize > 64` |
| Thread-exiting override | `cpu->isThreadExiting(tid)` bypasses `squashWidth` limit ([rob.cc:325-328](file:///home/cp/gem5/src/cpu/o3/rob.cc#L325-L328)) | Same behavior: `SquashWidth` limit overridden for exiting threads, all entries squashed in one cycle (Section 2.7.2) |

### 7.5 Shared `DynInstPtr` vs. Explicit Write Interface

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| WB→ROB communication | Shared `DynInstPtr` pointer; `setExecuted()`/`setCanCommit()` are immediately visible to ROB | Explicit `wb_rob_update_*` signal bus with associative lookup by sequence number |
| Commit→ROB canCommit clear | Shared `DynInstPtr` pointer; `clearCanCommit()` is immediately visible ([commit.cc:1145](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1145)) | Explicit `rob_clear_can_commit_*` signal interface with associative lookup (Section 2.6.3, Section 3.5) |
| Commit reads | Direct pointer dereference of head instruction | `rob_head_inst` bus carrying entry fields |

### 7.6 SMT Policy Implementation

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Policy storage | `maxEntries[tid]` array, `robPolicy` enum ([rob.cc:59-95](file:///home/cp/gem5/src/cpu/o3/rob.cc#L59-L95)) | Same three policies; `maxEntries[tid]` gates per-thread allocation |
| Head selection | `updateHead()` scans all threads for lowest seqNum ([rob.cc:386-419](file:///home/cp/gem5/src/cpu/o3/rob.cc#L386-L419)) | Commit selects thread with oldest committable head; ROB exposes `rob_head_valid_per_thread`/`rob_head_ready_per_thread` per thread |
| Tail update | `updateTail()` scans all threads for highest seqNum tail ([rob.cc:422-450](file:///home/cp/gem5/src/cpu/o3/rob.cc#L422-L450)) | Not needed — per-thread tail pointers are independent; no global tail pointer |
| `canCommit()` | `ROB::canCommit()` iterates all active threads checking `isHeadReady(tid)` ([rob.cc:275-285](file:///home/cp/gem5/src/cpu/o3/rob.cc#L275-L285)) | `rob_can_commit` signal: OR-reduction of per-thread `rob_head_ready_per_thread[tid]` (Section 3.6) |
| `squashIt` initialization | `squashIt[tid] = tail_thread` (decremented `instList.end()` iterator, pointing to last valid entry) ([rob.cc:473-476](file:///home/cp/gem5/src/cpu/o3/rob.cc#L473-L476)) | `squash_it[tid] = (tail_ptr[tid] - 1) mod ROBSize` — equivalent: both point to the last valid (youngest) entry |
| Reset | `resetEntries()` on thread change ([rob.cc:149-163](file:///home/cp/gem5/src/cpu/o3/rob.cc#L149-L163)) | Same; recompute `maxEntries[tid]` on thread activation/deactivation |

### 7.7 Commit Bandwidth

| Aspect | gem5 | This Spec |
|--------|------|-----------|
| Retire bandwidth | Up to `commitWidth` per cycle ([commit.cc:112](file:///home/cp/gem5/src/cpu/o3/commit.cc#L112)) | Up to `commitWidth` per cycle per thread |
| Insert bandwidth | One per `insertInst()` call | Up to `InsertWidth` per cycle per thread |
| Head read | Single head pointer read | Single head entry read (combinational); `commitWidth`-wide retire loop |

---

## 8. Internal State Summary

| State Element | Width | Depth | Port | Description |
|---------------|-------|-------|------|-------------|
| `rob_entry[]` (SRAM) | `ROBEntryWidth` bits | `ROBSize` | 2R/3W (or 2R/2W with half-cycle multiplexing) | ROB entry storage (fields from Section 4) |
| `seqnum_tag[]` (optional CAM) | SeqNumWidth | `ROBSize` | 1R (associative) | Sequence number tag array for WB→ROB lookup |
| `head_ptr[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread head pointer |
| `tail_ptr[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread tail pointer |
| `count[tid]` | log2(ROBSize+1) | MaxThreads | — | Per-thread occupied entry count |
| `youngest_seqnum[tid]` | SeqNumWidth | MaxThreads | — | Per-thread sequence number of the most recently inserted instruction. Updated on each insert. Exposed to Commit via `rob_youngest_seqnum` (Section 3.6) for squash validation. Replaces gem5's Commit-internal `youngestSeqNum[tid]` ([commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)). **Implementation note:** A natural hardware implementation is a tag SRAM indexed by `tail_ptr[tid]` — each ROB slot stores its seqnum, and `youngest_seqnum` is simply the seqnum at `(tail_ptr[tid] - 1) mod ROBSize`. This eliminates the need for a separate per-thread register, at the cost of reading the tag SRAM on every `rob_youngest_seqnum` query. Alternatively, a dedicated per-thread register is simpler if the query is infrequent (only on squash). **Query frequency:** `rob_youngest_seqnum` is queried infrequently — only when Commit validates an IEW squash request (`squashedSeqNum <= rob_youngest_seqnum`, [commit.cc:788](file:///home/cp/gem5/src/cpu/o3/commit.cc#L788)). This occurs at most once per squash event, which is a low-frequency operation relative to the pipeline clock. Therefore, a tag SRAM read with 1-cycle pipelined latency is acceptable — the squash validation path is not on the critical commit path. If the implementation requires `rob_youngest_seqnum` to be available combinationally (0-cycle), a dedicated per-thread register updated on every insert is necessary. The register approach is recommended for simplicity and timing, since the update cost (1 write per insert cycle) is negligible. |
| `maxEntries[tid]` | log2(ROBSize+1) | MaxThreads | — | Per-thread max allocation (SMT policy) |
| `rob_status[tid]` | 2 bits | MaxThreads | — | Per-thread status: Running / Idle / ROBSquashing. **State transitions:** `Idle → Running` on first insert for an active thread; `Running → ROBSquashing` on squash initiation (Section 2.7.1); `ROBSquashing → Running` on squash completion (Section 2.7.3); `Running → Idle` when the thread is deactivated (exit syscall or context switch) or when `resetState()` is called. **C++ validation:** In gem5, `robStatus[tid]` is only ever explicitly set to `ROBSquashing` ([rob.cc:466](file:///home/cp/gem5/src/cpu/o3/rob.cc#L466)). It is never set to `Idle` or `Running` — the initial state after `resetState()` ([rob.cc:104-119](file:///home/cp/gem5/src/cpu/o3/rob.cc#L104-L119)) is implicitly `Running` (enum value 0). The `Idle` state is a hardware addition that represents a thread with no active ROB entries and no pending operations. In gem5, this condition is equivalent to `threadEntries[tid] == 0 && doneSquashing[tid] == true`, which is the post-reset state. The hardware spec makes this explicit with the `Idle` status to support clean thread deactivation without requiring the ROB to remain in `Running` state for inactive threads. |
| `done_squashing[tid]` | 1 | MaxThreads | — | Per-thread squash completion flag |
| `squashed_seqnum[tid]` | SeqNumWidth | MaxThreads | — | Per-thread squash target sequence number |
| `squash_it[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread squash walk iterator; initialized to `(tail_ptr[tid] - 1) mod ROBSize` |
| `walk_ptr[tid]` | log2(ROBSize) | MaxThreads | — | Per-thread ROB walk iterator (for squash recovery); initialized to slot after squash point |

**Estimated entry width** (typical configuration):

| Component | Bits |
|-----------|------|
| seqnum | 48 |
| tid | 2 |
| pc | 64 |
| status | 2 |
| executed | 1 |
| fault | 8 |
| can_commit | 1 |
| num_dests | 2 |
| flat_dest_reg[4] × RegIdWidth | 4 × 16 = 64 |
| phys_dest_reg[4] × PhysRegIdWidth | 4 × 10 = 40 |
| prev_phys_reg[4] × PhysRegIdWidth | 4 × 10 = 40 |
| is_store | 1 |
| num_misc_dests | 2 |
| dest_misc_reg_idx[4] × MiscRegIdxWidth | 4 × 12 = 48 |
| dest_misc_reg_val[4] × DataWidth | 4 × 64 = 256 |
| **Total per entry** | **~639** |

> **Baseline vs. sparse SRAM configuration:** The ~639-bit total is the **baseline** estimate with `dest_misc_reg_val` stored in the main entry. With the recommended separate sparse SRAM for `dest_misc_reg_val` (see below), the main entry width drops to ~383 bits (639 − 256).

For a 256-entry ROB: ~256 × 639 bits = **~20 KiB** SRAM (baseline), or ~256 × 383 bits = **~12 KiB** main SRAM + separate misc-val SRAM (sparse configuration).

> **Hardware area concern:** The `dest_misc_reg_val[MaxMiscRegs]` field (4 × 64 = 256 bits) accounts for ~40% of the per-entry width. Most instructions have 0 or 1 misc dest regs, making this field largely unused. The recommended storage approach is a **separate sparse SRAM** indexed by `(ROB_slot, misc_reg_index)` that only allocates entries for the actual number of misc dests (`num_misc_dests`). This reduces the main ROB entry width by ~256 bits and the misc val SRAM to a much smaller structure (e.g., `ROBSize × MaxMiscRegs × DataWidth` but with only `num_misc_dests` entries populated per slot). An alternative is a variable-length encoding in the main entry, but this complicates SRAM addressing. The separate sparse SRAM approach is preferred for its regular addressing and area efficiency — it could save ~6 KiB for a 256-entry ROB while keeping the main entry width at ~383 bits.
>
> **Sparse SRAM trade-off quantification:** Integrating `dest_misc_reg_val` into the main entry costs `ROBSize × 256 bits = 256 × 256 = 64 Kbits = 8 KiB` for a 256-entry ROB. The sparse SRAM approach costs `ROBSize × MaxMiscRegs × DataWidth = 256 × 4 × 64 = 64 Kbits = 8 KiB` of sparse SRAM (same total bits, but only `num_misc_dests` entries per slot are populated, so effective usage is much lower). However, the sparse SRAM adds 1 additional read port (for Commit) and 1 additional write port (for WB), and requires a separate address decoder. The net trade-off: main entry width is reduced from ~639 to ~383 bits (40% reduction), which improves SRAM access time and reduces power per access, at the cost of a second SRAM structure. For implementations where most instructions have 0 misc dests, the sparse SRAM can be further optimized by adding a per-entry `has_misc_dests` flag (1 bit) that gates the sparse SRAM access, saving dynamic power on the majority of entries.
>
> **Sparse SRAM interface for `dest_misc_reg_val`:** If the separate sparse SRAM approach is used, the interface is:
>
> | Signal | Width | Direction | Description |
> |--------|-------|-----------|-------------|
> | `misc_val_write_valid` | 1 | WB → MiscVal SRAM | Write enable |
> | `misc_val_write_slot` | log2(ROBSize) | WB → MiscVal SRAM | ROB slot index (from WB→ROB associative lookup) |
> | `misc_val_write_idx[MaxMiscRegs]` | log2(MaxMiscRegs+1) × MaxMiscRegs | WB → MiscVal SRAM | Misc reg indices within the slot (from `wb_rob_update_misc_reg_val`) |
> | `misc_val_write_data[MaxMiscRegs]` | DataWidth × MaxMiscRegs | WB → MiscVal SRAM | Misc reg values |
> | `misc_val_write_count` | log2(MaxMiscRegs+1) | WB → MiscVal SRAM | Number of valid misc reg writes (from `num_misc_dests`) |
> | `misc_val_read_slot` | log2(ROBSize) | Commit → MiscVal SRAM | ROB slot index (from `head_ptr[tid]`) |
> | `misc_val_read_data[MaxMiscRegs]` | DataWidth × MaxMiscRegs | MiscVal SRAM → Commit | Misc reg values for the head entry |
>
> The sparse SRAM is addressed by `(slot, misc_reg_index)` pairs. On WB write, only the `num_misc_dests` entries are written. On Commit read, all `MaxMiscRegs` entries are read (unwritten entries return undefined values, which are gated by `robhi_num_misc_dests`). The SRAM depth is `ROBSize × MaxMiscRegs` with each entry being `DataWidth` bits wide.
>
> **Sparse SRAM port independence:** The misc-val sparse SRAM has **dedicated read and write ports** — it does not share ports with the main ROB entry SRAM. The write port (WB → MiscVal SRAM) is driven by the WB→ROB update logic, and the read port (Commit → MiscVal SRAM) is driven by the Commit head-read logic. Sharing ports with the main entry SRAM would require complex address muxing (the main SRAM is indexed by `head_ptr[tid]` or `tail_ptr[tid]`, while the misc-val SRAM is indexed by `(slot, misc_reg_index)` pairs) and would defeat the timing isolation that motivates the split. The dedicated ports also mean the misc-val SRAM accesses do not contend with main entry reads/writes, preserving the main SRAM's port schedule (Section 2.11).

> **Additional entry width minimization strategies:**
>
> These strategies are **implementation-specific optimizations**, not requirements. An implementation may choose any subset; the baseline ~639-bit entry is functionally correct. The estimated savings assume typical parameter values (MaxDestRegs=4, MaxMiscRegs=4, PhysRegIdWidth=10, RegIdWidth=16).
>
> 1. **`pc` field compression (save ~56 bits/entry):** Most instructions are 4-byte aligned. Store `pc[63:2]` (62 bits) instead of the full 64-bit PC, reconstructing `pc[1:0] = 0` on read. For ISAs with variable-length instructions (e.g., x86), store a compressed PC offset from a per-thread base register, reducing width to `log2(MaxPCRange)` bits. **ISA-specific recommendations:** RISC-V: store `pc[63:2]` (62 bits), saving 2 bits/entry — all instructions are 16- or 32-bit aligned, so `pc[1:0]` can be reconstructed from the instruction length. ARM AArch64: store `pc[63:2]` (62 bits) — all A64 instructions are 4-byte aligned. x86-64: use a per-thread PC base register + 16-bit offset (total 16 + 64 = 80 bits for the base, shared across all entries, plus 16 bits/entry), saving ~48 bits/entry for typical code spans <64 KiB within a base window.
>
> 2. **`seqnum` field width reduction (save ~16–32 bits/entry):** The full 48–64 bit sequence number is only needed for associative lookup and squash point identification. Within the ROB, a `log2(ROBSize)`-bit local index suffices for SRAM addressing. If the seqnum-to-index mapping is maintained externally (Section 2.5, approach 3), the ROB entry can store a truncated `seqnum` (e.g., 16 bits for wrap-around detection) instead of the full width. The full `seqnum` is still carried on the `rob_head_inst` and `rob_squash_walk_*` interfaces for Commit and Rename consumption. **ISA-specific recommendations:** For RISC-V and ARM with typical `ROBSize ≤ 256`, a 16-bit truncated seqnum with a per-thread wrap counter (8 bits, shared) provides sufficient range — the full 48-bit seqnum is reconstructed on the output interface by concatenating the wrap counter with the truncated value. This saves ~32 bits/entry.
>
> 3. **`flat_dest_reg[]` field compression (save ~32–48 bits/entry):** Architectural register IDs carry a register class (3–4 bits) and an index (5–7 bits). For ISAs with ≤32 registers per class, `RegIdWidth` can be reduced to 8–10 bits per register instead of 16 bits. A packed encoding `(class, index)` where `class` uses 3 bits and `index` uses 6 bits yields 9 bits per register, or 36 bits for `MaxDestRegs=4` (vs. 64 bits). **ISA-specific recommendations:** RISC-V: 3-bit class (Int=0, Float=1, Misc=2, Vec=3) + 5-bit index (x0–x31) = 8 bits/reg → 32 bits for 4 dests (save 32 bits/entry). ARM AArch64: 3-bit class + 5-bit index = 8 bits/reg → same savings. x86-64: 3-bit class + 6-bit index (up to 32 vector registers with AVX-512, plus headroom) = 9 bits/reg → 36 bits for 4 dests (save 28 bits/entry).
>
> 4. **`prev_phys_reg[]` / `phys_dest_reg[]` sharing (save ~40 bits/entry):** If `MaxDestRegs = 1` for the common case (most instructions have 1 destination), the arrays can be allocated dynamically: store 1 entry inline and use a pointer to a side SRAM for additional destinations. This reduces the common-case entry width by `3 × PhysRegIdWidth` (30 bits) at the cost of a 1-bit "has_extra_dests" flag and a side SRAM access for rare multi-dest instructions.
>
> **Estimated minimum entry width with all optimizations:** ~250–300 bits (vs. ~639 bits unoptimized), yielding a 256-entry ROB of ~8–10 KiB (vs. ~20 KiB).

---

## 9. Review Issue Resolutions

This section documents each review issue, whether it was validated against the C++ source, and what change was made to the spec.

### DS Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| ROB-C1: ROB entry format not defined | CRITICAL | **Partially validated.** The spec had entry format information in Sections 4.1 and 4.2 (read/write views) and Section 8 (estimated width), but lacked a single unified SRAM storage format table with explicit field widths, write agents, and timing. C++ source confirms the fields are needed: `DynInstPtr` carries `seqNum`, `threadNumber`, `pcState()`, `destRegs` (via `RegId`), `prevPhysReg`/`newPhysReg` (via `RenameHistory`), `isStore()`, and misc reg indices/values. | Added Section 4.0 "Unified SRAM Entry Storage Format" with a definitive table listing all fields, widths, write agents, write timing, and purpose. Added notes on write-time partitioning, write priority on conflict, and critical fields for commit-time register reclamation (`prev_phys_reg[]`, `phys_dest_reg[]`). |
| ROB-S1: Writeback→ROB update port contention | SIGNIFICANT | **Validated.** The spec had port specification in Section 2.11 (2R/3W minimum) but lacked explicit worst-case simultaneous contention analysis. C++ source confirms WB update uses `setExecuted()`/`setCanCommit()` on arbitrary `DynInstPtr` entries (random access by seqnum), while insert is at tail and squash is sequential from tail. These three write streams can indeed be simultaneous. | Added Section 2.11.0 "Worst-Case Simultaneous Write Port Contention" with a table showing the three simultaneous write streams, worst-case total bandwidth calculation, justification for why 3 ports are minimum, banking strategy for multi-port SRAM, and multi-port register file alternative for small ROBs. |
| ROB-M1: `rob_is_full` assertion condition not explicitly stated | MINOR | **Partially validated.** The spec stated the count-based condition (`count[tid] == maxEntries[tid]`) in Section 3.2 but did not provide the equivalent pointer-based condition. C++ source uses `numInstsInROB == numEntries` ([rob.hh:187](file:///home/cp/gem5/src/cpu/o3/rob.hh#L187)) and `threadEntries[tid] == numEntries` ([rob.hh:191](file:///home/cp/gem5/src/cpu/o3/rob.hh#L191)), which are count-based. | Added the pointer-based equivalent condition `(tail_ptr[tid] + 1) mod ROBSize == head_ptr[tid]` to the `rob_is_full` signal description in Section 3.2, with a note that the count-based condition is preferred for hardware. |
| ROB-M2: Top-level spec cross-reference for SRAM-based circular buffer | MINOR | **Validated.** The top-level spec Section 2.8 recommends "a circular SRAM-based ring buffer with head/tail pointers." The ROB spec mentioned the deviation from gem5's `std::list` but did not cross-reference the top-level spec. | Added explicit cross-reference to top-level spec Section 2.8 in Section 2.1, quoting the recommendation. |
| ROB-M3: `squashWidth` parameter hardware equivalent | MINOR | **Validated.** C++ source uses `std::optional<unsigned> squashWidth` ([rob.hh:295](file:///home/cp/gem5/src/cpu/o3/rob.hh#L295)); when unspecified, `numInstsToSquash = numEntries` (unlimited, [rob.cc:320](file:///home/cp/gem5/src/cpu/o3/rob.cc#L320)). The spec's `SquashWidth` parameter (int, 4–8) did not explain this mapping. | Expanded the `SquashWidth` parameter description in Section 6 to explicitly map from gem5's `std::optional<unsigned>` to a fixed hardware parameter, noting that the thread-exiting override provides the "unlimited" equivalent and adding a sizing guideline. |

### GLM Review Issues

| Issue | Severity | Validated | Change |
|-------|----------|-----------|--------|
| ROB-C1: Internal contradiction on squash walk bandwidth | CRITICAL | **Partially validated.** The spec already distinguished the squash invalidation walk (Section 2.7.2, multi-cycle at `SquashWidth`) from the recovery walk (Section 2.8, also multi-cycle at `SquashWidth`). However, the distinction was implicit — a reader could conflate the two operations. C++ source confirms they are separate: `ROB::doSquash()` ([rob.cc:300-382](file:///home/cp/gem5/src/cpu/o3/rob.cc#L300-L382)) marks entries squashed, while `Rename::doSquash()` ([rename.cc:934-988](file:///home/cp/gem5/src/cpu/o3/rename.cc#L934-L988)) walks the history buffer for rename map restoration. | Added an explicit two-phase clarification at the top of Section 2.7, clearly stating that squash invalidation (write operation, tail→head) and ROB walk for RenameMap recovery (read operation, squash point→tail) are distinct operations that proceed in parallel, with bullet points highlighting the key differences. |
| ROB-S1: ROB entry format undefined | SIGNIFICANT | **Same as DS-C1.** Validated and addressed with the unified entry format table in Section 4.0. | See DS-C1 resolution above. |
| ROB-S2: `rob_walk_req` interface underspecified | SIGNIFICANT | **Validated.** The spec described the walk protocol in Section 2.8.1 but did not specify: (a) whether Rename requests each entry individually or initiates a streaming response, (b) how the ROB signals completion, (c) what happens on squash during walk. C++ source shows `Rename::doSquash()` iterates the history buffer in a software loop — there is no handshake protocol. The hardware spec needed explicit handshake definition. | Added a detailed handshake protocol table to Section 2.8.1 specifying: one-shot request / multi-cycle streaming response model, per-cycle response signals, completion signaling (`rob_squash_walk_done` asserted with last data), no back-pressure (Rename is stalled), and squash-during-walk abort/restart behavior. |
| ROB-M1: `rob_can_commit` interaction with Commit thread selection | MINOR | **Validated.** The spec defined `rob_can_commit` as an OR-reduction of per-thread `rob_head_ready` in Section 3.6 but did not explain how Commit uses it for thread arbitration. C++ source shows `ROB::canCommit()` ([rob.cc:275-285](file:///home/cp/gem5/src/cpu/o3/rob.cc#L275-L285)) iterates all active threads — this is the quick check, after which Commit performs thread-specific arbitration. | Added a note to Section 3.6 explaining that `rob_can_commit` is a quick-check signal for Commit power optimization, and that thread selection policy is Commit-internal with per-thread `rob_head_valid`/`rob_head_ready` signals used for arbitration. |
| ROB-M2: Rename→ROB insertion interface signal definitions not in top-level spec | MINOR | **Partially validated.** The top-level spec Section 3.3.4 does define the Rename↔ROB interface signals, but the block spec has more detailed signal-level definitions. The block spec did not cross-reference the top-level spec. | Added a cross-reference note to Section 3.1 pointing to the top-level spec Section 3.3.4 for the interface overview and rationale, with this block spec providing definitive signal-level detail. |

### Kimi Review Issues

| Issue | Validated | Change |
|-------|-----------|--------|
| Squash walk bandwidth should be sized based on ROB depth | **Validated.** The spec had `SquashWidth` as 4–8 without explicit sizing guidance relative to ROB depth. The top-level spec Section 5.1 discusses the concern but does not provide a formula. | Added a sizing guideline to Section 5.2: `SquashWidth ≥ ROBSize / 32` for ≤32-cycle worst-case, with a table showing latency for various ROB sizes with and without checkpointing. Also added the sizing guideline to the `SquashWidth` parameter description in Section 6. |
| ROB entry structure width should be minimized | **Partially validated.** The spec already had the `dest_misc_reg_val` sparse SRAM recommendation in Section 8 but lacked other optimization strategies. | Added four additional entry width minimization strategies to Section 8: PC field compression, seqnum field width reduction, flat_dest_reg field compression, and prev_phys_reg/phys_dest_reg dynamic allocation. Estimated minimum entry width of ~250–300 bits with all optimizations. |
| SMT dynamic partitioning arbitration needs detail | **Validated.** The spec described the Dynamic policy as "first-come-first-served" in Section 2.9 but did not specify arbitration rules for concurrent inserts, capacity allocation, starvation prevention, or thread activation/deactivation. C++ source uses `maxEntries[tid] = numEntries` for Dynamic ([rob.cc:69-73](file:///home/cp/gem5/src/cpu/o3/rob.cc#L69-L73)) with no per-thread arbitration — it relies on the software scheduler. | Added a "Dynamic policy arbitration detail" table to Section 2.9.1 specifying: round-robin insert contention resolution, no per-thread capacity reservation, starvation prevention for empty-thread priority, squash interaction, and thread activation/deactivation behavior. |

### Current Review Issues

#### ROB-S3 (SIGNIFICANT): ROB signals missing from top-level spec interface tables

**Issue:** Several signals defined in this block spec's interface sections (3.5
and 3.6) are missing from the top-level spec's Commit ↔ ROB interface table
(Section 3.3.12).

**C++ Validation:** Cross-referenced the top-level spec against this block
spec. The gaps are documentation inconsistencies between the two specs, not
C++ validation issues.

**Validated:** Yes. 5 signals are missing from the top-level spec: 3 in the
Commit → ROB direction (`rob_clear_can_commit_req`, `rob_clear_can_commit_seqnum`,
`rob_clear_can_commit_thread`) and 2 in the ROB → Commit direction
(`rob_youngest_seqnum`, `rob_entries_changed`). (`rob_clear_can_commit_ack` was
originally listed but has been removed since it is not implemented — see XSC-2.)

**Change:** Added "Top-level spec signal consistency note" table at the start
of Section 3, listing all signals with their block spec section, top-level
spec section, and the nature of the gap. The table was subsequently updated
to remove `rob_clear_can_commit_ack` (XSC-2).

#### ROB-M4 (MINOR): `youngest_seqnum` dual-writer arbitration lacks C++ validation references

**Issue:** Section 2.2 documents the `youngest_seqnum` dual-writer arbitration
rule (Commit squash priority over ROB insert) but does not reference the C++
source code that validates this behavior, nor does it enumerate the specific
update scenarios.

**C++ Validation:** In gem5, `youngestSeqNum[tid]` is owned by Commit
([commit.hh:428](file:///home/cp/gem5/src/cpu/o3/commit.hh#L428)), not the
ROB. It is updated in three scenarios: (1) on ROB insertion via `getInsts()`
at [commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318), (2) on
IEW squash at [commit.cc:818](file:///home/cp/gem5/src/cpu/o3/commit.cc#L818),
and (3) on `squashAll()` at [commit.cc:515](file:///home/cp/gem5/src/cpu/o3/commit.cc#L515).
The spec's deviation (moving ownership to the ROB) preserves all three update
scenarios, with the dual-writer arbitration rule ensuring correctness.

**Validated:** Yes. The arbitration rule is correct. The three C++ update
scenarios map cleanly to the hardware model.

**Change:** Added two new paragraphs to Section 2.2's `youngest_seqnum`
arbitration note: (1) "C++ validation of `youngest_seqnum` ownership and
update scenarios" paragraph with specific source line references for all three
update scenarios and their mapping to the hardware model, and (2) "Hardware
implementation note" paragraph specifying that the write-enable mux resolves
in the same cycle with no additional pipeline stages needed.

#### GLM-S1 (SIGNIFICANT): Missing squash valid/ready handshake documentation

**Issue:** The block spec doesn't document the squash valid/ready handshake from Commit. While `rob_squash_req` and `rob_squash_ack` are defined in Sections 3.5 and 3.6, the handshake protocol between them is not explicitly specified.

**C++ Validation:** In gem5, `ROB::squash()` is a direct function call with no handshake — it unconditionally enters `ROBSquashing` state and processes entries. The `doneSquashing[tid]` flag signals completion. There is no valid/ready handshake in the C++ code. However, the hardware spec needs an explicit protocol description because the multi-cycle latency between request and acknowledge creates a protocol window that Commit must respect (no re-issue during active squash).

**Validated:** Yes (partially). A `rob_squash_valid` signal is not needed — the C++ code has no such concept and the ROB always accepts squash requests. However, the handshake protocol between `rob_squash_req` and `rob_squash_ack` was underspecified.

**Change:** Added Section 2.7.3.1 "Squash Request/Response Handshake Protocol" with a three-phase table (Request → Processing → Completion), constraints on re-issuing squash requests during active squash, empty-ROB fast path, and timing specification.

#### GLM-S2 (SIGNIFICANT): `rob_commit_ready` timing not specified

**Issue:** The ROB→Commit interface doesn't specify the timing of `rob_commit_ready` (i.e., `rob_head_ready` and `rob_can_commit`).

**C++ Validation:** In gem5, `ROB::isHeadReady(tid)` reads `instList[tid].front()->readyToCommit()` and `ROB::canCommit()` iterates all active threads — both are combinational checks with no latency. The spec's Section 2.6.1 already states "The response is combinational" but this timing information was not present in the interface table (Section 3.6).

**Validated:** Yes. The timing is combinational per the C++ code, but it was not documented in the interface signal table.

**Change:** Added **Timing** annotations to all signals in the Section 3.6 (ROB → Commit response) table: `rob_head_inst`, `rob_head_ready`, `rob_head_valid`, `rob_retire_ack`, `rob_retire_count_actual`, `rob_squash_ack`, `rob_find_inst`, and `rob_can_commit` now have explicit timing specifications.

#### GLM-S3 (SIGNIFICANT): ROB walk mechanism for freeing physical registers not clearly documented

**Issue:** The spec doesn't clearly document the ROB walk mechanism for freeing physical registers during squash recovery.

**C++ Validation:** In gem5, `Rename::doSquash()` walks the history buffer and for each entry: (1) restores the rename map via `renameMap[tid]->setEntry()`, and (2) adds the squashed `newPhysReg` to the free list via `freeList->addReg()`. The spec's Section 2.8.3 mentioned `freeingInProgress` but did not consolidate the complete physical register lifecycle during squash recovery — the information was spread across Sections 2.7, 2.8, and 4.0.

**Validated:** Yes. The physical register freeing flow during squash recovery needed consolidation.

**Change:** Expanded Section 2.8.3 (renamed from "Rename Map Restoration" to "Rename Map Restoration and Physical Register Freeing") with: (1) a table mapping each ROB entry field to its squash recovery purpose, (2) pseudocode for the per-entry recovery flow including rename map restore, `freeingInProgress` write, and scoreboard update, (3) explanation of why `freeingInProgress` is used instead of immediate free, and (4) clarification of the commit-time register reclamation path as separate from the squash path.

#### GLM-L1 (MINOR): ROB entry size calculation could benefit from a concrete numerical example

**Issue:** The ROB entry size calculation could benefit from a concrete numerical example.

**C++ Validation:** N/A — this is a documentation clarity issue, not a C++ validation issue.

**Validated:** No — already addressed. Section 8 already provides a detailed numerical breakdown with per-field bit counts totaling ~639 bits, plus a concrete SRAM size estimate (256 entries × 639 bits ≈ 20 KiB).

**Change:** None needed.

### Second-Pass Review Issue Resolutions

The following issues were identified during the second-pass review (GLM, Kimi, MM reviews) and validated against the C++ source code.

| Issue ID | Source | Severity | Description | Validated | Change |
|----------|--------|----------|-------------|-----------|--------|
| GLM-1 | GLM review | High | WB→ROB associative lookup under-constrained for timing | Yes | Added lookup approach timing constraint note to Section 2.5 and `WB_ROB_LOOKUP_LATENCY` parameter to Section 6 |
| GLM-2 | GLM review | High | Half-cycle access schedule feasibility at high frequencies | Yes | Added high-frequency fallback note to Section 2.11.2 with 1-cycle WB→Commit latency alternative and performance impact estimate |
| GLM-3 | GLM review | Medium | Squash walk bandwidth independence claim contradictory with Section 5.2 | Yes | Clarified "independent bandwidth" means independent SRAM ports in Section 2.7.5; fixed Section 5.2 wording to say "independent SRAM ports" instead of "share the SquashWidth bandwidth parameter" |
| GLM-4 | GLM review | Medium | `rob_clear_can_commit` always targets head — associative lookup wasteful | Yes | Changed Section 2.6.3 from "can short-circuit" to "MUST use head_ptr directly" — mandated the optimization |
| GLM-5 | GLM review | Medium | Squash walk completion tail_ptr update timing ambiguous | Yes | Added explicit timing note to Section 2.7.2: tail_ptr and count updated in same cycle as done_squashing |
| GLM-6 | GLM review | Medium | Recovery walk direction vs. gem5 — intermediate state correctness | Yes | Added note to Section 2.8.3 stating no agent reads the speculative rename map during the walk |
| GLM-7 | GLM review | Medium | `rob_is_full` pointer-based condition incorrect for Dynamic policy | Yes | Fixed Section 3.2 to scope pointer-based condition to Partitioned/Threshold only; Dynamic must use count-based |
| GLM-8 | GLM review | Low | Section 2.4 truth table has duplicate row | Yes | Merged two (InROB, executed=0, can_commit=0) rows into one with both "Set by" mechanisms |
| GLM-9 | GLM review | Low | `rob_find_inst` latency not specified for all lookup approaches | Yes | Updated Section 2.12 with explicit latency for all three approaches |
| GLM-10 | GLM review | Low | `rob_retire_count` input signal defined but unused in pseudocode | Yes | Added semantics note to Section 3.5: it's a hint from Commit, ROB retires up to min(count, commitWidth) |
| GLM-11 | GLM review | Info | Section 2.11.0 worst-case write bandwidth overly conservative | Yes | Added note that three-stream worst case doesn't occur during active squash |
| GLM-12 | GLM review | Info | `rob_squash_walk_abort` generation logic not specified | Yes | Added explicit generation logic to Section 2.7.5 |
| GLM-13 | GLM review | Info | Entry width optimization strategies are recommendations, not requirements | Yes | Added "implementation-specific optimizations" qualifier to Section 8 |
| K5 | Kimi review | Low | `rob_entries_changed` pulse must be captured by a flop in Commit | Yes | Added capture requirement note to Section 2.10 with explicit logic |
| K6 | Kimi review | Low | SMT Dynamic policy starvation-prevention not formalized | Yes | Added priority encoder pseudocode to Section 2.9.1 |
| K7 | Kimi review | Low | `rob_find_req` timing dependency on lookup approach | Yes | Updated Section 2.12 with explicit per-approach latency |
| MM-1 | MM review | Medium | `rob_clear_can_commit_ack` optional but no clear recommendation | Yes | Changed from "optional" to "Recommendation: OMIT" in Section 3.6 |
| MM-2 | MM review | Medium | Recovery walk response bus bandwidth not quantified | Yes | Added bandwidth quantification to Section 3.4 with worked example |
| MM-3 | MM review | Medium | `dest_misc_reg_val` sparse SRAM trade-off not explicit | Yes | Added trade-off quantification to Section 8 with area/port/power analysis |
| MM-4 | MM review | Low | Squash-during-walk disambiguation | Yes | Added walk disambiguation note to Section 2.7.5 explaining that abort signal provides clean demarcation, no walk ID needed |
| MM-5 | MM review | Low | `youngest_seqnum` three-scenario table | Yes | Added consolidated update scenarios table to Section 2.2 |
| MM-6 | MM review | Low | `rob_squash_walk_done` and `abort` interaction in abort cycle | Yes | Added explicit note to Section 2.7.5: done de-asserted, valid de-asserted in abort cycle |
| MM-7 | MM review | Low | Dynamic SMT worst-case write-port stall not quantified | Yes | Added worst-case stall quantification to Section 2.9.1 |
| MM-8 | MM review | Info | Walk direction correction cross-reference | Yes | Added cross-reference note at top of Section 2.7 explaining the walk direction correction and consistency with gem5 |
| MM-10 | MM review | Info | `youngest_seqnum` tag SRAM implementation note | Yes | Added implementation note to Section 8 state table |
| DS-1 | DS review | Minor | `rob_free_entries` routing ambiguity | Yes | Added routing note to Section 3.2 |
| DS-2 | DS review | Minor | `rob_squash_walk_arch_reg` naming vs. `flat_dest_reg` | Yes | Added naming note to Section 3.4 signal table |
| X-14 | Cross-block | Medium | ROB-Scoreboard interaction during squash recovery | Yes | Added cross-reference note to Section 2.8.3 |
| X-15 | Cross-block | Medium | IQ wakeup vs. Scoreboard update ordering | Yes | Added note to Section 2.13 |

**Issues found invalid or already addressed:**

| Issue ID | Source | Description | Resolution |
|----------|--------|-------------|------------|
| DS-3 | DS review | WB→ROB timing conditional on two-phase clocking | Already addressed in Section 2.11.2 and Section 5.3 — spec already states "not unconditional combinational timing" |
| DS-4 | DS review | `rob_free_entries` one-cycle lag | Already documented in Section 2.13 |
| DS-5 | DS review | Recovery walk bandwidth throttle when SquashWidth differs | Already addressed in Section 2.7.5 point 4 |
| DS-6 | DS review | `rob_clear_can_commit` unnecessary seqnum lookup | Now mandated as head_ptr short-circuit (GLM-4) |
| K3 | Kimi review | `rob_insert_set_executed` assertion responsibility | Already documented in Section 2.2 design-time constraint note |
| K4 | Kimi review | Top-level spec missing 6 signals | Already documented in Section 3 gap table — this is a top-level spec issue |
| MM-9 | MM review | MemDepUnit `dependInsts` cross-reference | Already addressed in Section 4.0 "Fields not stored" note |
| DS-A3 | DS review | `rob_entries_changed` metastability across clock domains | Invalid — ROB and Commit are synchronous, same clock domain |
| X-8 | Cross-block | History buffer elimination | Already addressed — ROB entries carry `prev_phys_reg` per Section 4.0 |
| X-13 | Cross-block | Top-level spec missing 9+ signals | Already documented in Section 3 gap table — top-level spec needs update |

#### GLM-L2 (MINOR): Redundancy between entry format description and interface signal description

**Issue:** There is redundancy between the entry format description (Section 4.0) and the interface signal descriptions (Sections 4.1 and 4.2).

**C++ Validation:** N/A — this is a documentation structure issue.

**Validated:** Partially. The redundancy is intentional — Sections 4.1 and 4.2 describe the same entry from the perspective of the interface buses with different signal names (e.g., `robhi_seqnum` vs `seqnum`). However, the relationship between the three sections was not clearly stated.

**Change:** Added cross-reference notes to Sections 4.1 and 4.2 clarifying that they are interface projections of the unified SRAM entry format (Section 4.0), with Section 4.0 being the authoritative reference for field widths and semantics.

#### GLM-L3 (MINOR): Missing parameter `ROBCommitWidth`

**Issue:** The spec is missing the `ROBCommitWidth` parameter.

**C++ Validation:** In gem5, the commit bandwidth is `commitWidth` (from `params.commitWidth`, [commit.cc:112](file:///home/cp/gem5/src/cpu/o3/commit.cc#L112)). There is no separate `ROBCommitWidth` — the ROB's retire bandwidth matches `commitWidth`. The spec already defines `commitWidth` in Section 6 (Design Parameters) with default 4–8 and description "Maximum instructions committed/retired per cycle per thread."

**Validated:** No. The parameter already exists as `commitWidth`. Adding `ROBCommitWidth` would be redundant and confusing.

**Change:** None needed.

#### Kimi-S1 (SIGNIFICANT): ROB walk mechanism for squash could be more explicit

**Issue:** Same as GLM-S3. The ROB walk mechanism for squash recovery is not explicit enough.

**Validated:** Yes (same as GLM-S3).

**Change:** See GLM-S3 resolution above.

#### Kimi-S2 (SIGNIFICANT): Commit bandwidth limitation not fully discussed

**Issue:** The spec doesn't fully discuss commit bandwidth limitations and their impact on pipeline throughput.

**C++ Validation:** In gem5, the commit loop at [commit.cc:918](file:///home/cp/gem5/src/cpu/o3/commit.cc#L918) processes up to `commitWidth` instructions per cycle with `while (num_committed < commitWidth)`, breaking when the head is not committable or `commitWidth` is reached ([commit.cc:1105](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1105)). Squashed entries at the head also consume commit bandwidth — they are retired via `retireHead()` ([commit.cc:961](file:///home/cp/gem5/src/cpu/o3/commit.cc#L961)) within the same loop, counting against `commitWidth`.

**Validated:** Yes. The spec mentioned `commitWidth` but did not discuss the implications of bandwidth limitation on pipeline throughput or the interaction with squashed entry draining.

**Change:** Added "Commit bandwidth limitation and pipeline impact" note to Section 2.6.2 discussing: commit bottleneck when WB rate exceeds `commitWidth`, ROB capacity accumulation and back-pressure on Rename, squashed entries consuming commit bandwidth, and C++ source references for the commit loop behavior.

#### Kimi-S3 (SIGNIFICANT): Missing discussion of ROB fullness back-pressure on Rename

**Issue:** The spec doesn't discuss the back-pressure mechanism when the ROB is full and Rename tries to insert.

**C++ Validation:** In gem5, `ROB::insertInst()` contains `assert(numInstsInROB != numEntries)` ([rob.cc:201](file:///home/cp/gem5/src/cpu/o3/rob.cc#L201)) — the caller must ensure the ROB is not full before inserting. The free-entry query is via `rob->numFreeEntries(tid)` ([rob.hh:172-176](file:///home/cp/gem5/src/cpu/o3/rob.hh#L172-L176)). The spec defined `rob_is_full` and `rob_free_entries` signals but did not document the back-pressure protocol or propagation path.

**Validated:** Yes. The signals exist but the back-pressure protocol was not documented.

**Change:** Added Section 2.13 "ROB Fullness Back-Pressure on Rename" documenting: (1) the four-step back-pressure protocol (query → response → stall decision → insert guard), (2) the back-pressure propagation path (ROB full → Rename stalls → Decode stalls), (3) timing of free-entry visibility (one-cycle lag due to half-cycle access), and (4) interaction with SMT policies. Also added timing annotation to `rob_insert_ack` in Section 3.2.

#### MM-O1 (OBSERVATION): Section 2.11.0 partially duplicates Section 2.11 port requirement analysis

**Issue:** Section 2.11.0 ("Worst-Case Simultaneous Write Port Contention") repeats the port requirement analysis already given in Section 2.11's table. The two analyses are consistent but redundant.

**C++ Validation:** N/A — documentation structure issue.

**Validated:** Yes. The redundancy is confirmed.

**Change:** Consolidated Section 2.11.0 by: (1) removing the numbered list justifying each port (redundant with Section 2.11's port specification table), (2) merging the Commit clear canCommit port-sharing explanation into the "Why 3 ports are the minimum" paragraph, (3) removing the detailed B=4 banking example (already covered in Section 2.11.3), and (4) updating the write port 2 description to include Commit clear canCommit with time-multiplexing reference.

#### MM-O2 (OBSERVATION): ROB's role in per-branch checkpointing is implicit

**Issue:** The spec references `SquashCheckpointInterval` and per-branch checkpointing but does not explicitly state that the ROB only enforces the bound — it does not implement checkpointing.

**C++ Validation:** In gem5, checkpointing is not implemented (the history buffer serves a different purpose). The top-level spec Section 5.1 mandates per-branch checkpointing for `ROBSize > 64`, but the checkpointing logic is a Rename concern.

**Validated:** Yes. The ROB provides the walk interface; checkpointing is implemented by Rename.

**Change:** Added "ROB's role in checkpointing" note to Section 2.8.3 explicitly stating that the ROB enforces the `SquashCheckpointInterval` bound but does not implement checkpointing logic, and that checkpoint creation/storage/restoration is the Rename block's responsibility.

#### MM-O3 (OBSERVATION): `rob_clear_can_commit_ack` is questionable

**Issue:** Since `rob_clear_can_commit` always targets the head entry, Commit already has the head pointer and doesn't need an acknowledge. The additional ack signal adds wiring.

**C++ Validation:** In gem5, `clearCanCommit()` ([dyn_inst.hh:776](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L776)) is a direct method call with no return value — there is no acknowledgment. The hardware spec added the ack for interface uniformity.

**Validated:** Yes. The ack is not needed for functional correctness but provides interface uniformity.

**Change:** Added an implementation note to the `rob_clear_can_commit_ack` signal in Section 3.6 marking it as **optional**, explaining that Commit can track the operation internally by re-reading `rob_head_ready`, and noting that its removal saves 1 signal in the ROB→Commit bus.

#### MM-O4 (OBSERVATION): CAM-based lookup dismissed too quickly for small ROBs

**Issue:** Approach (2) in Section 2.5 is dismissed as "not recommended" but for small ROBs (≤64) the area overhead is acceptable and the O(1) parallel lookup has the best timing.

**C++ Validation:** In gem5, `ROB::findInst()` ([rob.cc:514-523](file:///home/cp/gem5/src/cpu/o3/rob.cc#L514-L523)) does a linear scan — there is no associative lookup. The hardware spec's three approaches are all hardware elaborations.

**Validated:** Yes. For small ROBs, CAM is a viable approach.

**Change:** Expanded the recommendation in Section 2.5 to state that approach (2) **may be the best choice for small ROBs (≤64 entries)** with specific justification: acceptable area, best timing, and no index maintenance. Added a recommendation for the 65–128 entry range (approach 3).

#### MM-O5 (OBSERVATION): Half-cycle time-multiplexing should be illustrated with a waveform

**Issue:** The half-cycle access schedule in Section 2.11.2 is described in prose and pseudocode only. A waveform diagram would clarify the write-phase-first / read-phase-second ordering.

**C++ Validation:** N/A — hardware timing documentation.

**Validated:** Yes. A waveform would improve clarity.

**Change:** Added an ASCII waveform diagram to Section 2.11.2 showing: clock edges, write/read phase boundaries, agent-to-port mapping within each phase, and the write-phase-first ordering rationale for WB→Commit RAW hazard resolution.

#### MM-X1 (CROSS-BLOCK): `rob_squash_walk_*` cross-reference to Rename spec is implied but not explicit

**Issue:** The `rob_squash_walk_*` interface (Section 3.4) is fully owned by the ROB spec but the cross-reference to the Rename block spec is implied, not explicit.

**C++ Validation:** In gem5, `Rename::doSquash()` walks the history buffer — there is no ROB walk interface. The hardware spec's walk interface is a new HW-only interface.

**Validated:** Yes. An explicit cross-reference would prevent implementer confusion.

**Change:** Added a cross-reference note to Section 3.4 pointing to the Rename block spec for consumption semantics, and to the top-level spec Section 3.3.14 for the interface signal listing.

#### MM-X2 (CROSS-BLOCK): "Commit is never a producer" note for insert signals

**Issue:** The ROB spec describes the insert interface (Section 2.2, 3.1) but does not explicitly state that Commit is never a producer of insert signals. This could confuse implementers who know gem5's Commit-driven insertion model.

**C++ Validation:** In gem5, `ROB::insertInst()` is called by Commit ([commit.cc:1314](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1314)). The hardware spec deviates by having Rename insert directly. The Commit spec (Section 7.5) makes this explicit, but the ROB spec does not.

**Validated:** Yes. An explicit note in the ROB spec would prevent confusion.

**Change:** Added "Commit is never a producer of insert signals" note to Section 2.2's gem5 deviation paragraph, listing the specific signals that are exclusively driven by Rename and explaining the architectural boundary.

#### DS-A1 (AREA FOR IMPROVEMENT): Bank conflict quantification for Dynamic SMT

**Issue:** The spec mentions bank conflicts under Dynamic SMT policy but does not quantify the expected conflict rate or throughput impact.

**C++ Validation:** N/A — hardware performance analysis. The C++ code has no concept of SRAM banking.

**Validated:** Yes. Quantification would help implementers size the banking.

**Change:** Added "Bank conflict probability under Dynamic policy" paragraph to Section 2.9.2 with: conflict probability formula (1/B for 2 threads), expected throughput loss for B=4 and B=8, and worst-case deferral analysis.

#### DS-A2 (AREA FOR IMPROVEMENT): `dependInsts` cross-reference

**Issue:** The `MaxMemDependents = 8` parameter is mentioned in the MemDepUnit spec but the ROB's per-entry `dependInsts` storage requirement is not here — the ROB doesn't store `dependInsts`, but a reader might expect it.

**C++ Validation:** The `dependInsts` vector is in `MemDepEntry` ([mem_dep_unit.hh:201](file:///home/cp/gem5/src/cpu/o3/mem_dep_unit.hh#L201)), not in the ROB entry. The ROB entry format (Section 4.0) does not include `dependInsts`.

**Validated:** Yes. A cross-reference would prevent reader confusion.

**Change:** Added "Fields not stored in the ROB entry" note to Section 4.0 explicitly listing `dependInsts` (MemDepUnit), IQ fields, LSQ pointers, and scoreboard state as fields managed by their respective blocks.

#### DS-A3 (AREA FOR IMPROVEMENT): `rob_entries_changed` pulse metastability across clock domains

**Issue:** The `rob_entries_changed` signal is pulsed for 1 cycle when `count[tid]` changes, raising a metastability concern across clock domains.

**C++ Validation:** In gem5, `changedROBNumEntries[tid]` is a boolean flag set within the same tick — there is no cross-clock-domain concern. The ROB and Commit operate in the same clock domain (same CPU tick).

**Validated:** No. This is **not a valid concern**. The ROB and Commit are synchronous (same clock domain, same pipeline). The `rob_entries_changed` pulse is a combinational signal within the same clock domain — no metastability risk exists. Cross-clock-domain synchronization would only be needed if the ROB and Commit were in different frequency domains, which is not the case in this architecture.

**Change:** None needed.

### Third-Pass Review Issue Resolutions (MM Section 10)

The following issues were identified in the MM review's Section 10 "Issues Flagged for Spec Author Attention" and validated against the C++ source code.

#### MM-10.2 (MEDIUM): `rob_clear_can_commit_ack` recommendation contradicts interface listing

**Issue:** Section 3.6 recommends omitting `rob_clear_can_commit_ack` ("OMIT this signal") but the signal is still listed in the interface table with a width of 1, creating a contradiction between the recommendation and the table entry.

**C++ Validation:** In gem5, `clearCanCommit()` ([dyn_inst.hh:776](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L776)) is a direct method call with no return value — there is no acknowledgment. The hardware spec added the ack for interface uniformity but then recommended omitting it.

**Validated:** Yes. The contradiction is real — recommending omission while listing the signal with a width is confusing for implementers.

**Change:** Changed the width column from "1" to "1 (optional)" and added a note that the row is informational only and implementations should not wire this signal unless interface uniformity is required.

#### MM-10.3 (MEDIUM): `rob_retire_count` usage ambiguity

**Issue:** Section 3.5 defines `rob_retire_count` as a "hint from Commit indicating the maximum number of instructions it intends to retire this cycle," and the semantics note says "The ROB retire loop (Section 2.6.2) retires up to `min(rob_retire_count, commitWidth)` instructions." However, the actual pseudocode in Section 2.6.2 uses `commitWidth` as the loop bound and does not reference `rob_retire_count` at all.

**C++ Validation:** In gem5, `retireHead()` retires one instruction at a time and the Commit loop iterates externally with `while (num_committed < commitWidth)` ([commit.cc:918](file:///home/cp/gem5/src/cpu/o3/commit.cc#L918)). The hardware spec consolidates this into a single multi-retire operation. The `rob_retire_count` signal allows Commit to limit the retire count below `commitWidth` (e.g., when it knows it only has 2 instructions to process this cycle). The pseudocode should reflect this.

**Validated:** Yes. The pseudocode should use `min(rob_retire_count, commitWidth)` as the loop bound to match the semantics note.

**Change:** Updated Section 2.6.2 pseudocode to use `retire_limit ← min(rob_retire_count, commitWidth)` as the loop bound instead of `commitWidth`.

#### MM-10.6 (LOW): `rob_find_inst` latency wording inconsistency

**Issue:** Section 3.6 timing column for `rob_find_inst` says "1-cycle latency for linear scan." The "linear scan" wording is inconsistent with the spec's three lookup approaches (Section 2.5), all of which are O(1) in hardware — there is no "linear scan" approach. The correct reference is to approach 3 (synchronous SRAM index array).

**C++ Validation:** In gem5, `ROB::findInst()` ([rob.cc:514-523](file:///home/cp/gem5/src/cpu/o3/rob.cc#L514-L523)) does a linear scan of the `std::list`, which is O(n). The hardware spec's three approaches are all hardware elaborations that achieve O(1). The "linear scan" wording incorrectly implies the hardware implementation inherits gem5's O(n) behavior.

**Validated:** Yes. The wording is misleading and inconsistent with the rest of the spec.

**Change:** Replaced "1-cycle latency for linear scan" with "1-cycle latency for synchronous SRAM index array (approach 3, Section 2.5)" in Section 3.6.

#### MM-10.7 (LOW): Sparse misc-val SRAM port sharing unclear

**Issue:** The sparse `dest_misc_reg_val` SRAM (Section 8) needs 1 read port (Commit) and 1 write port (WB). The spec does not specify whether these ports are shared with the main ROB entry SRAM or are dedicated.

**C++ Validation:** N/A — hardware implementation decision. The C++ code uses shared `DynInstPtr` pointers with no port concept.

**Validated:** Yes. The port sharing question is important for implementers — sharing would require complex address muxing and defeat the timing isolation that motivates the SRAM split.

**Change:** Added "Sparse SRAM port independence" note to Section 8 clarifying that the misc-val SRAM has dedicated ports, with justification for why sharing with the main entry SRAM is not recommended.

#### MM-10.8 (LOW): `youngest_seqnum` tag SRAM read timing unspecified

**Issue:** Section 8's implementation note says `youngest_seqnum` can be implemented as "a tag SRAM indexed by `tail_ptr[tid]`," which requires a tag SRAM read on every query. The spec does not specify whether Commit queries this infrequently (squash validation only — could use 1-cycle pipelined read) or every cycle (would need a register-file implementation).

**C++ Validation:** In gem5, `youngestSeqNum[tid]` is compared against `squashedSeqNum` only during squash validation ([commit.cc:788](file:///home/cp/gem5/src/cpu/o3/commit.cc#L788)) and updated on insert ([commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)). It is not read every cycle.

**Validated:** Yes. The query is infrequent (squash validation only), so a 1-cycle pipelined tag SRAM read is acceptable. However, a dedicated per-thread register is simpler and recommended.

**Change:** Added "Query frequency" note to Section 8's `youngest_seqnum` state element, specifying that the query is infrequent (squash validation only), a 1-cycle pipelined tag SRAM read is acceptable, and a dedicated per-thread register is recommended for simplicity.

#### MM-10.9 (MEDIUM): Recovery walk bandwidth under bandwidth mismatch

**Issue:** Section 2.7.5 point 4 says "If the invalidation walk bandwidth exceeds the recovery walk bandwidth, the invalidation must be throttled to not overtake the recovery walk" and recommends a single `SquashWidth` parameter. The spec does not mandate this, leaving open the possibility of independent parameters that would require a throttle mechanism.

**C++ Validation:** In gem5, `doSquash()` uses a single `squashWidth` parameter ([rob.cc:320](file:///home/cp/gem5/src/cpu/o3/rob.cc#L320)) for the invalidation walk. The recovery walk is in `Rename::doSquash()` and has no bandwidth parameter — it processes all entries in one function call. The hardware spec introduces a bandwidth-limited recovery walk, and using a single shared `SquashWidth` is the simplest correct approach.

**Validated:** Yes. Independent walk bandwidths would require a throttle mechanism and add complexity with no benefit. A single `SquashWidth` is both simpler and correct.

**Change:** Changed Section 2.7.5 point 4 from a conditional recommendation ("If `SquashWidth` differs") to a mandatory constraint ("Mandatory single `SquashWidth`"). Also updated Section 6 `SquashWidth` parameter description to explicitly state that the parameter is shared by both walks.

#### MM-10.10 (MEDIUM): `rob_is_full` signal width ambiguity

**Issue:** Section 3.2 defines `rob_is_full` as a 1-bit signal, but the description discusses per-thread and global definitions. For Dynamic policy, it's a global signal; for Partitioned/Threshold, it's per-thread. The 1-bit width is ambiguous — which thread does it refer to?

**C++ Validation:** In gem5, `ROB::isFull()` ([rob.hh:187](file:///home/cp/gem5/src/cpu/o3/rob.hh#L187)) checks `numInstsInROB == numEntries` (global), while `ROB::isFull(tid)` ([rob.hh:191](file:///home/cp/gem5/src/cpu/o3/rob.hh#L191)) checks `threadEntries[tid] == numEntries` (per-thread). Both variants exist. The hardware spec needs a per-thread signal because Rename stalls per-thread.

**Validated:** Yes. The 1-bit signal is ambiguous. A per-thread vector `rob_is_full[MaxThreads]` is needed so each thread's Rename can independently determine whether it can insert.

**Change:** Changed `rob_is_full` width from "1" to "MaxThreads" in Section 3.2, with explicit per-thread semantics. Updated Section 2.13 back-pressure protocol references from `rob_is_full` to `rob_is_full[tid]`.

#### Issues from MM Section 10 not requiring block spec changes

| Issue | Description | Resolution |
|-------|-------------|------------|
| MM-10.1 | Top-level spec gap table signals still missing | Already documented in Section 3 gap table — this is a top-level spec issue, not a block spec issue |
| MM-10.4 | `rob_can_commit` thread arbitration not in top-level spec | Already documented in Section 3.6 note — this is a top-level spec issue |
| MM-10.5 | Squash re-issue constraint not in top-level spec | Already documented in Section 2.7.4 — this is a top-level spec issue |

### Fourth-Pass Review Issue Resolutions (DS, GLM Reviews)

The following issues were identified in the fourth-pass DS and GLM comprehensive reviews and validated against the C++ source code.

#### ROB-R2/GLM-R2 (SIGNIFICANT): IEW→Rename feedback path for `rob_insert_set_can_commit` / `rob_insert_set_executed`

**Issue:** The spec states that IEW determines instruction type at dispatch time and asserts `rob_insert_set_can_commit` / `rob_insert_set_executed` on the insert interface. Since Rename processes instructions before IEW dispatch, there is a timing dependency: IEW must communicate its dispatch-time decisions back to Rename within the same cycle for the flags to be available at insert time.

**C++ Validation:** In gem5, `setCanCommit()` and `setExecuted()` are called during IEW dispatch in `IEW::dispatchInsts()` ([iew.cc:991+](file:///home/cp/gem5/src/cpu/o3/iew.cc#L991)). The dispatch reads from the `fromRename` queue. In the HW spec, Rename inserts directly — the IEW-determined flags need a combinational feedback path from IEW→Rename.

**Validated:** Yes. The functional intent is correct but the implementation path needed explicit documentation.

**Change:** Added "IEW→Rename feedback path for `rob_insert_set_can_commit` / `rob_insert_set_executed`" note to Section 2.2 documenting: (1) the combinational feedback path from IEW→Rename, (2) the five-step pipeline flow for flag communication, (3) the critical path analysis (IEW instruction type decode → flag assertion → Rename insert valid assertion → ROB entry write), and (4) the alternative dispatch-time ROB update approach with its latency trade-off.

#### ROB-R5/GLM-R5 (MINOR): `rob_free_entries` thread scope ambiguity

**Issue:** Section 3.2 notes that `rob_free_entries` is routed to both Rename and Commit, but the thread scope is ambiguous for multi-thread configurations. The signal is defined as `log2(ROBSize+1)` bits, implying a single scalar.

**C++ Validation:** In gem5, `numFreeEntries(tid)` ([rob.cc:294-297](file:///home/cp/gem5/src/cpu/o3/rob.cc#L294-L297)) returns per-thread values. The signal is implicitly per-thread.

**Validated:** Yes. The intended behavior is clear from context but the thread scope should be explicit.

**Change:** Expanded the `rob_free_entries` routing note in Section 3.2 to include explicit thread scope documentation: "`rob_free_entries` carries the free count for the thread specified by the concurrent request signal — `rob_free_entries_req` for Rename queries and `rob_read_head_thread` for Commit queries."

#### ROB-R6/GLM-R3 (MINOR): Per-thread `rob_head_ready` / `rob_head_valid` not explicit in §3.6 table

**Issue:** Section 3.6 defines `rob_can_commit` as an OR-reduction of per-thread `rob_head_ready[tid]` and the note references per-thread signals, but `rob_head_ready[tid]` and `rob_head_valid[tid]` are not listed as separate signals in the Section 3.6 response table. Commit needs per-thread signals for its thread selection logic.

**C++ Validation:** gem5's `ROB::canCommit()` ([rob.cc:275-285](file:///home/cp/gem5/src/cpu/o3/rob.cc#L275-L285)) iterates all active threads. Commit then performs per-thread checks. The per-thread signals are needed.

**Validated:** Yes. The per-thread signals are referenced in the note but missing from the interface table.

**Change:** Added `rob_head_ready_per_thread[MaxThreads]` and `rob_head_valid_per_thread[MaxThreads]` as per-thread bus signals in the Section 3.6 response table, with timing annotations and descriptions. Updated the `rob_can_commit` interaction note to reference the new signal names.

#### ROB-R7/GLM-R6 (MINOR): Entry width "~639 bits" includes `dest_misc_reg_val` in main entry

**Issue:** The Section 8 per-entry width breakdown includes `dest_misc_reg_val[4] × DataWidth = 256` in the main entry total. However, Section 8 also recommends a separate sparse SRAM for `dest_misc_reg_val`. If the sparse SRAM approach is used, the main entry width drops to ~383 bits.

**C++ Validation:** N/A — hardware implementation area estimate.

**Validated:** Yes. The width table should clarify which configuration is being estimated.

**Change:** Added "Note on entry width estimate" to Section 4.0 and "Baseline vs. sparse SRAM configuration" note to Section 8, clarifying that ~639 bits is the baseline with `dest_misc_reg_val` in the main entry, and ~383 bits is the main entry width with the recommended sparse SRAM. Updated the SRAM size estimate to show both configurations.

#### Issues from fourth-pass reviews not requiring block spec changes

| Issue | Source | Description | Resolution |
|-------|--------|-------------|------------|
| ROB-R1/GLM-R1 | DS, GLM | Top-level spec signal consistency gaps (7 signals) | Already documented in Section 3 gap table — this is a top-level spec issue, not a block spec issue |
| ROB-R3 | DS | `rob_is_full` pointer-based condition needs policy scoping | Already resolved in prior review round (GLM-7) |
| ROB-R4/GLM-R4 | DS, GLM | `rob_retire_count` semantics not in retire pseudocode | Already addressed — pseudocode uses `retire_limit ← min(rob_retire_count, commitWidth)` per MM-10.3 resolution |

### Fifth-Pass Review Issue Resolutions (DS, GLM, Kimi Reviews)

The following issues were identified in the fifth-pass comprehensive reviews and validated against the C++ source code.

#### ROB-DS-1/F5 (MINOR): Squash-during-invalidation-walk behavior not documented

**Issue:** Section 2.7.5 covers "Squash during active recovery walk" but does not explicitly document what happens to the invalidation walk when a new squash arrives while the invalidation walk is already in progress.

**C++ Validation:** In gem5, `squash()` unconditionally resets `squashIt[tid]` and `squashedSeqNum[tid]` ([rob.cc:454-479](file:///home/cp/gem5/src/cpu/o3/rob.cc#L454-L479)). This handles both the recovery walk and invalidation walk cases identically — the current walk state is replaced.

**Validated:** Yes. The invalidation walk restart behavior is the symmetric counterpart to the already-documented recovery walk abort.

**Change:** Added "Squash during active invalidation walk" note to Section 2.7.5, explicitly stating that `squash_it[tid]` is re-initialized, `squashed_seqnum[tid]` is overwritten, and the invalidation walk restarts from the new position.

#### ROB-DS-2/F3 (MINOR): `cpu->removeFrontInst()` not mentioned in retire description

**Issue:** Section 2.6.2 states the ROB does not update rename map, free list, or misc register file at retirement, but does not mention the cross-structure coordination performed by `cpu->removeFrontInst()` after ROB retirement.

**C++ Validation:** `retireHead()` calls `cpu->removeFrontInst(head_inst)` at [rob.cc:260](file:///home/cp/gem5/src/cpu/o3/rob.cc#L260), which frees FUs, updates LDSTQ, and decrements `instsInProgress`. This is a CPU-level function, not a ROB-internal operation.

**Validated:** Yes. The note improves completeness of the retirement sequence description.

**Change:** Added "Cross-structure coordination after ROB retirement" note to Section 2.6.2, documenting that Commit coordinates FU freeing, LDSTQ updates, and `instsInProgress` decrement after the ROB retire is complete.

#### ROB-DS-12/F4 (SIGNIFICANT): IEW→Rename combinational feedback path not parameterized

**Issue:** The IEW→Rename combinational feedback path for `rob_insert_set_can_commit` / `rob_insert_set_executed` traverses three pipeline stages combinationally and may not close timing at high frequencies. The spec mentions an alternative but does not parameterize the trade-off.

**C++ Validation:** In gem5, `setCanCommit()` and `setExecuted()` are called during IEW dispatch ([iew.cc:991+](file:///home/cp/gem5/src/cpu/o3/iew.cc#L991)) — a separate pipeline stage. The combinational feedback path is a hardware-specific concern not present in the software model.

**Validated:** Yes. The critical path should be captured as a design parameter for high-frequency implementations.

**Change:** Added `INSERT_FLAG_LATENCY` design parameter (0/1) to Section 6 with documentation of critical path impact, default value, and IPC impact estimate. Added `INSERT_FLAG_LATENCY` reference to the IEW→Rename feedback path note in Section 2.2.

#### ROB-DS-13/F5 (MINOR): Recovery walk bus bandwidth not parameterized for serialization

**Issue:** Section 3.4 notes the walk response bus carries ~1.6 Kbits/cycle sustained. The spec mentions serialization as an alternative but does not provide a design parameter.

**C++ Validation:** N/A — hardware bus width optimization. The C++ code has no bus width concept.

**Validated:** Yes. A design parameter would help implementers evaluate the area/latency trade-off.

**Change:** Added `WALK_DEST_SERIALIZATION` design parameter (0/1) to Section 6 with latency impact calculation and bus width reduction estimate. Added `WALK_DEST_SERIALIZATION` reference to the recovery walk response bus bandwidth note in Section 3.4.

#### ROB-DS-3 (MINOR): `rob_is_full` width discrepancy with top-level spec

**Issue:** The block spec Section 3.2 defines `rob_is_full` as `MaxThreads` bits, but the top-level spec Section 3.3.4 defines it as width `1`.

**C++ Validation:** In gem5, both `isFull()` (global, [rob.hh:187](file:///home/cp/gem5/src/cpu/o3/rob.hh#L187)) and `isFull(tid)` (per-thread, [rob.hh:191](file:///home/cp/gem5/src/cpu/o3/rob.hh#L191)) exist. The block spec's per-thread vector is correct for hardware — each thread's Rename needs independent stall control.

**Validated:** Yes. The block spec is correct; the top-level spec needs updating.

**Change:** Added `rob_is_full` width mismatch to the Section 3 consistency table. This is a top-level spec issue — the block spec width (`MaxThreads`) is authoritative.

#### ROB-DS-8 (MINOR): `rob_find_*` request signals lack timing annotations

**Issue:** Section 3.5 lists `rob_find_req`, `rob_find_thread`, and `rob_find_seqnum` without timing annotations, unlike other request signals in the same table.

**C++ Validation:** `ROB::findInst()` ([rob.cc:514-523](file:///home/cp/gem5/src/cpu/o3/rob.cc#L514-L523)) is a synchronous function call — the request signals are combinational.

**Validated:** Yes. The timing annotations should be consistent with other request signals.

**Change:** Added "Timing: Combinational" annotations to the three `rob_find_*` request signals in Section 3.5.

#### ROB-DS-10 (MINOR): `rob_is_empty` timing ambiguity with half-cycle schedule

**Issue:** Section 2.13 notes a one-cycle lag for free-entry visibility due to the half-cycle access schedule, but this could be misread as applying to `rob_is_empty` as well.

**C++ Validation:** `ROB::isEmpty(tid)` ([rob.hh:198-199](file:///home/cp/gem5/src/cpu/o3/rob.hh#L198-L199)) is an immediate check — no lag. The one-cycle lag applies only to `rob_free_entries` because retire updates `count` in the second half-cycle.

**Validated:** Yes. The distinction between `rob_is_empty` (no lag) and `rob_free_entries` (one-cycle lag for retire-freed entries) should be explicit.

**Change:** Updated Section 2.13 timing paragraph to explicitly state that the one-cycle lag applies only to `rob_free_entries`, while `rob_is_empty[tid]` is combinational with no lag.

#### ROB-DS-11 (MINOR): `rob_entries_changed` pulse width not explicitly constrained

**Issue:** The spec defines `rob_entries_changed[tid]` as a one-cycle pulse but does not explicitly state that it is glitch-free.

**C++ Validation:** In gem5, `changedROBNumEntries[tid]` is a boolean flag set within the same tick — no glitch concern. In hardware, the signal must be a registered output.

**Validated:** Yes. A glitch-free guarantee is needed for hardware implementers.

**Change:** Added "registered output — glitch-free" guarantee to the `rob_entries_changed` capture requirement note in Section 2.10.

#### ROB-DS-9 (SUGGESTION): `rob_clear_can_commit_ack` table/text contradiction

**Issue:** The signal is listed with width "1 (optional)" but the text says "OMIT." This is self-contradictory.

**C++ Validation:** In gem5, `clearCanCommit()` ([dyn_inst.hh:776](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L776)) is a direct method call with no return value — there is no acknowledgment.

**Validated:** Yes. The contradiction should be resolved.

**Change:** Changed the width from "1 (optional)" to "0 (not implemented)" and updated the description to state that the signal is not implemented, with the row retained for documentation purposes only.

#### ROB-F1 (MINOR): Degenerate case `head_ptr == tail_ptr` not explicitly noted

**Issue:** Section 2.1 does not explicitly address the case where `head_ptr == tail_ptr`, which could mean either empty or full.

**C++ Validation:** The `count` register disambiguates — this is the standard circular buffer resolution. The C++ code uses `threadEntries[tid]` and `numInstsInROB` for this purpose.

**Validated:** Yes. An explicit note would improve clarity for implementers.

**Change:** Added "Degenerate case" note to Section 2.1 explaining that `count[tid]` disambiguates the `head_ptr == tail_ptr` case.

#### ROB-F2 (MINOR): Missing `in_rob`/`committed` flags from entry format

**Issue:** In gem5, `setInROB()` and `setCommitted()` are called on DynInst but the spec does not mention these flags or explain their omission.

**C++ Validation:** `setInROB()` at [rob.cc:218](file:///home/cp/gem5/src/cpu/o3/rob.cc#L218), `clearInROB()` and `setCommitted()` at [rob.cc:251-252](file:///home/cp/gem5/src/cpu/o3/rob.cc#L251-L252). These are used for assertion checks and are not needed in hardware where pointer/count management implicitly tracks validity.

**Validated:** Yes. The omission should be explicitly documented.

**Change:** Added "Omitted gem5 `DynInst` flags" note to Section 4.0 explaining that `inROB` and `committed` are not needed in hardware because the ROB's pointer and count management implicitly tracks entry validity.

#### ROB-F9 (MINOR): Inconsistent phrasing for squash tail update

**Issue:** Section 2.3.2 says "index of last surviving entry + 1" while Section 2.7.2 says "first surviving entry past the squash point" — different phrasing for the same value.

**C++ Validation:** Both formulations yield the same value. In gem5, `updateTail()` ([rob.cc:422-450](file:///home/cp/gem5/src/cpu/o3/rob.cc#L422-L450)) finds the thread with the highest seqNum tail.

**Validated:** Yes. Consistent phrasing would reduce reader confusion.

**Change:** Updated Section 2.3.2 to use "first surviving entry past the squash point" (matching Section 2.7.2) and added a note that this is equivalent to "(last surviving entry + 1) mod ROBSize."

#### ROB-DS-4 (SUGGESTION): `rob_can_commit` name collision with per-entry `can_commit` field

**Issue:** The per-entry `can_commit` field and the global `rob_can_commit` signal have similar names but different semantics, which could confuse implementers.

**C++ Validation:** `readyToCommit()` checks `status[CanCommit]` ([dyn_inst.hh:779](file:///home/cp/gem5/src/cpu/o3/dyn_inst.hh#L779)), while `ROB::canCommit()` ([rob.cc:275-285](file:///home/cp/gem5/src/cpu/o3/rob.cc#L275-L285)) checks whether any thread has a commit-ready head. These are distinct operations.

**Validated:** Yes. The disambiguation should be more prominent.

**Change:** Added a ⚠️ warning callout in Section 2.4 explicitly distinguishing the per-entry `can_commit` field from the global `rob_can_commit` signal, with C++ source references for both.

#### ROB-DS-5 (SUGGESTION): Spec is very long, add summary

**Issue:** The spec has grown through multiple review rounds. A summary section would improve first-reader comprehension.

**C++ Validation:** N/A — documentation structure.

**Validated:** Yes. A summary would help.

**Change:** Added "ROB at a Glance" summary at the beginning of Section 2, showing: physical structure, primary operations table with caller/access type/latency, interface connection diagram, and minimum SRAM port specification.

#### ROB-DS-14 (SUGGESTION): `SquashWidth` sizing guideline for checkpointed designs could be tighter

**Issue:** For designs targeting ≤4 cycles of squash recovery with checkpointing, the sizing guideline does not provide the required `SquashWidth`.

**C++ Validation:** N/A — design parameter sizing.

**Validated:** Yes. A tighter guideline would help performance-sensitive designs.

**Change:** Added a "`SquashWidth` for ≤4-cycle recovery (checkpointed)" column to the Section 5.2 table, showing `SquashWidth ≥ 8` for the common checkpoint interval of 32.

#### ROB-F8 (MINOR): `rob_is_full` pointer-based condition explanation could be clearer for Dynamic mode

**Issue:** Section 3.2 notes the pointer-based condition is meaningless for Dynamic policy but the explanation of why is brief.

**C++ Validation:** In Dynamic mode, entries from different threads interleave in the shared SRAM — a thread's `head_ptr` and `tail_ptr` do not bound a contiguous region. This is why `count[tid]` does not correspond to the distance between `head_ptr[tid]` and `tail_ptr[tid]`.

**Validated:** Yes. A clearer explanation would help implementers understand the fundamental difference.

**Change:** Updated the `rob_is_full` signal description in Section 3.2 to explain that in Dynamic mode, different threads' entries are interleaved in the shared SRAM, so `head_ptr` and `tail_ptr` are independent global indices that do not bound a contiguous region.

#### Issues from fifth-pass reviews not requiring block spec changes

| Issue | Source | Description | Resolution |
|-------|--------|-------------|------------|
| ROB-DS-6 | DS | 9 signals missing from top-level spec interface tables | Already documented in Section 3 gap table (now 9 signals after removing `rob_clear_can_commit_ack` which is not implemented; includes `rob_is_full` width mismatch and 2 per-thread head signals) — this is a top-level spec issue |
| ROB-DS-7 | DS | `rob_retire_count` semantics note conflicts with pseudocode | Already resolved (MM-10.3) ✅ |
| ROB-F6 | GLM | `rob_clear_can_commit_seqnum` is unnecessary (always head) | Already addressed — spec mandates head_ptr short-circuit (GLM-4) |
| ROB-F7 | GLM | Entry width minimization strategies are informal | Already documented as "implementation-specific optimizations" — appropriate level of specification |
| ROB-F10 | GLM | 6 signals missing from top-level spec | Same as ROB-DS-6 — top-level spec issue |
| ROB-F11 | GLM | Per-thread head signals missing from top-level spec | Added to Section 3 gap table — top-level spec issue |
| ROB-F12 | GLM | Add squash operation summary flowchart | Addressed by "ROB at a Glance" summary (ROB-DS-5) |
| ROB-F13 | GLM | Consolidate `youngest_seqnum` documentation | The consolidated update scenarios table (MM-5) already addresses this |
| ROB-F14 | GLM | Add quick-reference signal summary table | Addressed by "ROB at a Glance" summary (ROB-DS-5) |

### Sixth-Pass Review Issue Resolutions (DS, GLM, Kimi Reviews)

The following issues were identified in the sixth-pass comprehensive reviews and validated against the C++ source code.

#### ROB-R-F5-1 (MEDIUM): `rob_status[tid] = Idle` transition not documented

**Issue:** The spec defines three ROB statuses (`Running`, `Idle`, `ROBSquashing`) but does not document the transition into `Idle`. Section 2.7.1 documents `Running → ROBSquashing`, Section 2.7.3 documents `ROBSquashing → Running`, but no section documents when `Idle` is entered or exited.

**C++ Validation:** In gem5, `robStatus[tid]` is only ever explicitly set to `ROBSquashing` ([rob.cc:466](file:///home/cp/gem5/src/cpu/o3/rob.cc#L466)). It is never set to `Idle` or `Running` — the initial state after `resetState()` ([rob.cc:104-119](file:///home/cp/gem5/src/cpu/o3/rob.cc#L104-L119)) is implicitly `Running` (enum value 0). The `Idle` state is a hardware addition not present in gem5's runtime behavior — gem5's ROB is always in `Running` or `ROBSquashing` for active threads.

**Validated:** Yes. The `Idle` state is a hardware-specific addition for thread deactivation. The transition should be documented.

**Change:** Added explicit state transition documentation to the `rob_status[tid]` entry in Section 8's state table, including all four transitions (`Idle → Running`, `Running → ROBSquashing`, `ROBSquashing → Running`, `Running → Idle`) with triggers and C++ validation notes.

#### ROB-R-F5-2 (LOW): Squash operation summary table missing from Section 2.7

**Issue:** The squash walk description is spread across Sections 2.7, 2.7.2, 2.7.5, 2.8, and 5.2. A consolidated summary table at the beginning of Section 2.7 would improve navigability.

**C++ Validation:** N/A — documentation structure issue.

**Validated:** Yes. A side-by-side comparison table of the two parallel squash operations would help readers quickly understand the distinction.

**Change:** Added "Squash operation summary" table at the beginning of Section 2.7 (after the walk direction note), comparing the invalidation walk and recovery walk across 8 aspects: purpose, operation type, walk direction, bandwidth, initiation, completion signal, data preservation, and correctness guarantee.

#### ROB-R-F5-3 (LOW): SMT bank organization lacks definitive "recommended" tags

**Issue:** Section 2.9.2 discusses bank organization options but the recommendations for each policy are stated in plain text without prominent markers.

**C++ Validation:** N/A — hardware implementation recommendation.

**Validated:** Yes. Prominent "recommended" markers help implementers quickly identify the preferred approach.

**Change:** Changed "are recommended" to "are **recommended**" (bold) for both the Partitioned per-thread banks and Dynamic/Threshold unified banks recommendations in Section 2.9.2.

#### ROB-R-F5-4 (LOW): Round-robin pointer rotation not explicitly required to be unconditional

**Issue:** Section 2.9.1's Dynamic policy arbitration pseudocode shows `rr_ptr ← (rr_ptr + 1) mod numThreads` with the comment "rotates each cycle," but does not explicitly state that the rotation must occur unconditionally — even when no insert occurs. If `rr_ptr` only advanced on insert cycles, a thread could be starved.

**C++ Validation:** In gem5, there is no round-robin arbitration for Dynamic SMT — the software scheduler handles fairness. The hardware spec introduces round-robin arbitration as a new mechanism.

**Validated:** Yes. The unconditional rotation requirement should be explicit to prevent a subtle starvation bug.

**Change:** Added "Round-robin pointer rotation requirement" note after the Dynamic policy insert arbitration pseudocode in Section 2.9.1, explicitly stating that `rr_ptr` must rotate every cycle regardless of whether any insert occurs, with a starvation-prevention rationale.

#### Issues from sixth-pass reviews not requiring block spec changes

| Issue | Source | Description | Resolution |
|-------|--------|-------------|------------|
| GLM-R1 | GLM | 6 signals missing from top-level Commit↔ROB table | Already documented in Section 3 gap table — top-level spec issue |
| GLM-R2 | GLM | `rob_squash_walk_abort` missing from top-level Rename↔ROB table | Already documented in Section 3 gap table — top-level spec issue |
| GLM-R3 | GLM | `rob_is_full` width mismatch (1 vs. MaxThreads) | Already resolved (MM-10.10) — block spec is authoritative |
| GLM-R4 | GLM | `robhi_can_commit` source incomplete in top-level Section 3.4.15 | Top-level spec issue — block spec Section 4.1 already documents all three writers |
| GLM-R6 | GLM | `rob_can_commit` name collision with per-entry `can_commit` | Already addressed with ⚠️ warning callout in Section 2.4 — renaming deferred to future revision |
| GLM-R7 | GLM | `rob_squash_walk_arch_reg` naming vs. `flat_dest_reg` field | Already addressed with naming note in Section 3.4 — renaming deferred to future revision |
| GLM-R8 | GLM | `rob_clear_can_commit_ack` with width 0 in interface table | Already addressed (ROB-DS-9) — row retained for documentation only |
| Kimi-1 | Kimi | Top-level spec missing signals | Already documented in Section 3 gap table — top-level spec issue |
| Kimi-4 | Kimi | Checkpointing for large ROBs | Already documented in Section 2.8.3 and Section 5.2 |
| Kimi-5 | Kimi | Sparse SRAM for `dest_misc_reg_val` | Already documented in Section 8 with trade-off quantification |

### Seventh-Pass Review Issue Resolutions (DS, GLM, Kimi Reviews)

The following issues were identified in the seventh-pass comprehensive reviews and validated against the C++ source code.

#### ROB-7P-1 (MEDIUM): WB→ROB lookup hardware sharing not explicitly recommended

**Issue:** The spec describes three lookup approaches (direct-index, CAM, SRAM index array) in Section 2.5 but does not explicitly state that the same lookup hardware should be shared between WB→ROB updates, `rob_find_req`, and `rob_clear_can_commit` (when the head_ptr short-circuit doesn't apply).

**C++ Validation:** In gem5, `ROB::findInst()` ([rob.cc:514-523](file:///home/cp/gem5/src/cpu/o3/rob.cc#L514-L523)) does a linear scan, and WB→ROB uses shared `DynInstPtr` pointers — there is no separate lookup hardware. The hardware spec introduces associative lookup as a new mechanism; sharing it reduces area.

**Validated:** Yes. Sharing the lookup hardware is a valid area optimization.

**Change:** Added "Lookup hardware sharing" note to Section 2.5 recommending that the same associative lookup hardware be shared between all three seqnum-to-slot resolution operations, with justification that they never occur simultaneously in the same half-cycle.

#### ROB-7P-2 (MEDIUM): Dynamic policy `rob_is_full` does not account for arbitration-induced stalls

**Issue:** Under the Dynamic policy, a thread may be unable to insert even when `rob_is_full[tid] = 0` because the round-robin arbitration favors another thread. The spec does not clarify this distinction.

**C++ Validation:** In gem5, `ROB::isFull(tid)` ([rob.hh:191](file:///home/cp/gem5/src/cpu/o3/rob.hh#L191)) checks `threadEntries[tid] == numEntries` — a pure capacity check. There is no arbitration concept in the software model. The hardware spec's round-robin arbitration (Section 2.9.1) introduces a new stall mechanism not reflected in `rob_is_full`.

**Validated:** Yes. The distinction between capacity stall and arbitration-induced stall should be explicit.

**Change:** Added "`rob_is_full` vs. arbitration-induced stall under Dynamic policy" note to Section 2.9.1 clarifying that `rob_is_full` reflects capacity only, and that arbitration-induced stalls are transient.

#### ROB-7P-3 (MEDIUM): `INSERT_FLAG_LATENCY = 1` protocol not fully specified

**Issue:** The spec mentions the `INSERT_FLAG_LATENCY = 1` fallback but does not provide a concrete cycle-by-cycle protocol showing how IEW, Rename, and ROB interact when the combinational feedback path is pipelined.

**C++ Validation:** In gem5, `setCanCommit()` and `setExecuted()` are called during IEW dispatch ([iew.cc:991+](file:///home/cp/gem5/src/cpu/o3/iew.cc#L991)) on the shared `DynInstPtr` — there is no pipelining concept. The hardware spec needs an explicit protocol for the pipelined fallback.

**Validated:** Yes. A concrete protocol is needed for implementers.

**Change:** Added "`INSERT_FLAG_LATENCY = 1` pipelined fallback protocol" note to Section 2.2 with a cycle-by-cycle table (Cycle N: insert with flags=0; Cycle N+1: IEW drives flags via WB port) and key implications including NOP commit delay, WB port bandwidth consumption, and non-stall of Rename.

#### ROB-7P-4 (MEDIUM): NOP commit delay under `INSERT_FLAG_LATENCY = 1` not explicitly quantified

**Issue:** The spec mentions that `INSERT_FLAG_LATENCY = 1` adds "1 cycle of latency for NOP commit eligibility" but does not explicitly state that a NOP inserted in cycle N cannot be committed until cycle N+1.

**C++ Validation:** In gem5, NOPs call `setExecuted()` and `setCanCommit()` at dispatch time ([iew.cc:1050-1056](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1050-L1056)) and are immediately commit-eligible. The hardware pipelined fallback introduces a 1-cycle delay.

**Validated:** Yes. The explicit NOP delay should be stated.

**Change:** Added "NOP commit latency impact" bold note to the `INSERT_FLAG_LATENCY` parameter description in Section 6, and included the NOP delay as a key implication in the Section 2.2 pipelined fallback protocol.

#### ROB-7P-5 (MEDIUM): `youngest_seqnum` vs. `doneSeqNum` distinction not documented

**Issue:** The spec defines `rob_youngest_seqnum` for squash validation but does not clarify its relationship to `doneSeqNum`, which is used for store writeback initiation. A reader might conflate the two.

**C++ Validation:** In gem5, `youngestSeqNum[tid]` is updated on insert ([commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)) and used for squash validation ([commit.cc:788](file:///home/cp/gem5/src/cpu/o3/commit.cc#L788)). `doneSeqNum` is set to `head_inst->seqNum` at commit time ([commit.cc:1013](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1013)) and broadcast to IEW for `commitStores()`/`commitLoads()` ([iew.cc:1494-1496](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1494-L1496)). These are different values with different purposes.

**Validated:** Yes. The distinction should be documented to prevent confusion.

**Change:** Added "`rob_youngest_seqnum` vs. `doneSeqNum`" note to Section 3.6 clarifying that they track different values (most recently inserted vs. most recently committed) and that `doneSeqNum` is a Commit-internal signal not generated by the ROB.

#### ROB-7P-6 (MEDIUM): Dynamic policy does not explicitly state that no per-thread boundary check is needed

**Issue:** The spec states that Dynamic policy entries are interleaved in the shared SRAM but does not explicitly confirm that only the global capacity check (`sum(count[tid']) ≤ ROBSize`) is needed — no per-thread head/tail boundary check is required.

**C++ Validation:** In gem5, `numFreeEntries()` returns `numEntries - numInstsInROB` (global, [rob.cc:288-291](file:///home/cp/gem5/src/cpu/o3/rob.cc#L288-L291)). The global capacity invariant ensures correctness — no per-thread boundary check exists or is needed.

**Validated:** Yes. An explicit statement would help implementers.

**Change:** Added "No per-thread boundary check needed under Dynamic policy" note to Section 2.9.1 explicitly stating that the global capacity invariant is sufficient and no per-thread head/tail boundary check is needed.

#### ROB-7P-7 (LOW): Entry format triple description lacks prominent authoritative reference note

**Issue:** Sections 4.0, 4.1, and 4.2 describe the same entry from different perspectives. While cross-reference notes exist in Sections 4.1 and 4.2, Section 4 lacks a prominent note at the top stating that Section 4.0 is the single authoritative reference.

**C++ Validation:** N/A — documentation structure issue.

**Validated:** Yes. A prominent note would prevent confusion.

**Change:** Added "Authoritative reference" note at the top of Section 4 stating that Section 4.0 is the single authoritative reference, with Sections 4.1 and 4.2 being interface projections.

#### ROB-7P-8 (LOW): Recovery walk bus `flat_dest_reg` compression not discussed

**Issue:** The recovery walk response bus carries ~1.6 Kbits/cycle. The `rob_squash_walk_arch_reg` signal group (512 bits) accounts for ~32% of the total. A compressed encoding for `flat_dest_reg` could reduce bus width without increasing latency.

**C++ Validation:** N/A — hardware bus width optimization. The C++ code has no bus width concept.

**Validated:** Yes. A compression note would help area-constrained implementations.

**Change:** Added "`flat_dest_reg` compression for recovery walk bus" note to Section 3.4 describing the compressed encoding approach (9–10 bits per register instead of 16 bits) with estimated savings (~12–14% total bus reduction).

#### ROB-7P-9 (LOW): Squash walk cross-reference between Sections 2.7 and 2.8

**Issue:** The squash invalidation walk (Section 2.7) and recovery walk (Section 2.8) are described in separate sections. A cross-reference linking the two would help readers navigate the parallel operations.

**C++ Validation:** N/A — documentation structure issue.

**Validated:** Yes. Cross-references would improve navigability.

**Change:** Added "Cross-reference" note after the two-operation description in Section 2.7, linking to the detailed subsections for both walks and the ordering protocol.

#### ROB-7P-10 (LOW): `freeingInProgress` drain protocol not cross-referenced

**Issue:** Section 2.8.3 mentions `freeingInProgress` and references the FreeList block spec for the three-phase protocol, but does not cross-reference the Commit block spec's drain logic.

**C++ Validation:** In gem5, `freeList->addReg()` is called during `Rename::doSquash()` and the drain is managed by Commit. The hardware spec's three-phase protocol is documented in the FreeList block spec.

**Validated:** Yes. A brief cross-reference would help.

**Change:** Added "Cross-reference to Commit block spec drain protocol" note to Section 2.8.3 summarizing the three-phase protocol and clarifying that the ROB's responsibility ends at populating the buffer.

#### ROB-7P-11 (LOW): ROB entry lifecycle not explicitly documented

**Issue:** The spec describes individual operations (insert, WB update, commit) but does not provide a consolidated view of an instruction's progression through the ROB from insert to retire.

**C++ Validation:** In gem5, `insertInst()` → `setExecuted()`/`setCanCommit()` → `retireHead()` traces the lifecycle. The hardware spec has the same progression but it is spread across multiple sections.

**Validated:** Yes. A lifecycle summary would complement the existing timing tables.

**Change:** Added "ROB entry lifecycle" table to the "ROB at a Glance" section (beginning of Section 2) showing the three stages (Insert → WB update → Commit) with entry state and pointer movements, plus alternative paths for NOPs, non-speculative instructions, and squashed entries.

#### Issues from seventh-pass reviews not requiring block spec changes

| Issue | Source | Description | Resolution |
|-------|--------|-------------|------------|
| DS-R-C1 | DS | 9 signals missing from top-level spec interface tables | Already documented in Section 3 gap table — top-level spec issue |
| DS-R-C2 | DS | `rob_is_full` width mismatch with top-level spec | Already resolved (MM-10.10) — block spec is authoritative |
| DS-R-M1 | DS | `can_commit` naming collision | Already addressed with ⚠️ warning callout in Section 2.4 |
| DS-R-M2 | DS | `rob_clear_can_commit_ack` in signal table | Already addressed (ROB-DS-9) — width "0 (not implemented)" |
| GLM-R-M4 | GLM | Squash walk description duplication | The duplication is intentional — Section 2.7 covers invalidation, Section 2.8 covers recovery; cross-reference added (ROB-7P-9) |
| GLM-R-I1 | GLM | `seqnum`/`pc` compression not prescriptive | Already documented as implementation-specific optimizations in Section 8 — appropriate level of specification |
| Kimi-C1 | Kimi | Update top-level spec interface tables | Top-level spec issue — not a block spec change |
| Kimi-C2 | Kimi | Resolve `rob_is_full` width mismatch | Already resolved — block spec is authoritative |
| Kimi-M6 | Kimi | Consolidate `rob_clear_can_commit_ack` | Already addressed (ROB-DS-9) |

### Eighth-Pass Review Issue Resolutions (DS, GLM, Kimi Reviews)

The following issues were identified in the eighth-pass comprehensive reviews and validated against the C++ source code.

#### ROB-8P-1 (MINOR): `count` register power-on initialization not explicit

**Issue:** Section 2.1 documents reset behavior but does not explicitly state that `count[tid]` must be initialized to 0 on power-on reset and thread takeover. The phrase "are cleared" is ambiguous — a hardware implementer might assume the count register is undefined on power-on.

**C++ Validation:** In gem5, `resetState()` explicitly sets `threadEntries[tid] = 0` ([rob.cc:108](file:///home/cp/gem5/src/cpu/o3/rob.cc#L108)) and `numInstsInROB = 0` ([rob.cc:113](file:///home/cp/gem5/src/cpu/o3/rob.cc#L113)). The hardware `count[tid]` register must be similarly initialized to 0 by the reset logic.

**Validated:** Yes. The `count` register must be explicitly initialized to 0 on power-on reset.

**Change:** Updated Section 2.1 reset behavior note to explicitly state "cleared (set to 0)" and added a sentence emphasizing that `count[tid] ← 0` on power-on reset ensures the empty-buffer state is correctly established.

#### ROB-8P-2 (MINOR): Invalidation walk field modifications not explicitly enumerated

**Issue:** Section 2.7 states that the invalidation walk "modifies ROB entry status fields (`status ← Squashed`, `can_commit ← true`)" and "preserves the register mapping fields." However, it does not explicitly enumerate ALL fields that are preserved, leaving open the question of whether other fields (e.g., `executed`, `fault`, `pc`) might also be modified.

**C++ Validation:** In gem5, `doSquash()` calls only `setSquashed()` and `setCanCommit()` on each entry ([rob.cc:343-345](file:///home/cp/gem5/src/cpu/o3/rob.cc#L343-L345)). No other `DynInst` fields are modified during the squash walk. The hardware invalidation walk must similarly modify only `status` and `can_commit`.

**Validated:** Yes. An explicit enumeration of preserved fields prevents implementer confusion.

**Change:** Updated Section 2.7 invalidation walk description to explicitly state that ONLY `status` and `can_commit` are modified, with a complete list of all preserved fields and a C++ source reference confirming this.

#### ROB-8P-3 (MINOR): Rename→Commit RAW hazard resolution for NOPs not explicit about write/read phase

**Issue:** Section 2.11.1 states that for NOPs inserted with `can_commit = executed = 1`, "the two-phase access (insert in first half-cycle, read in second) resolves the hazard." However, it does not explicitly state that the NOP's `can_commit` flag is written in the write phase and read in the read phase of the same cycle.

**C++ Validation:** In gem5, NOPs call `setCanCommit()` at dispatch time ([iew.cc:1050-1056](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1050-L1056)) on the shared `DynInstPtr`, which is immediately visible. In hardware, the two-phase access schedule ensures the same-cycle visibility: the write occurs in the first half-cycle (Rename insert) and the read occurs in the second half-cycle (Commit head read).

**Validated:** Yes. The explicit write-phase/read-phase timing should be stated for clarity.

**Change:** Updated Section 2.11.1 Rename→Commit RAW hazard resolution to explicitly state that the NOP's `can_commit` flag is written in the write phase (Rename insert) and read in the read phase (Commit head read) of the same cycle.

#### ROB-8P-4 (MINOR): Recovery walk bus `flat_dest_reg` compression not recommended strongly enough

**Issue:** Section 3.4 describes `flat_dest_reg` compression as "an implementation-specific optimization" but does not recommend it for area-constrained designs. Given the ~1.6 Kbits/cycle bus width, the compression should be recommended as a default for area-constrained implementations.

**C++ Validation:** N/A — hardware bus width optimization. The C++ code has no bus width concept.

**Validated:** Yes. The compression saves ~12–14% of total bus width with no latency penalty and should be recommended for area-constrained designs.

**Change:** Updated Section 3.4 `flat_dest_reg` compression note to state "This compression is recommended for area-constrained designs" with explicit rationale (reduces wiring area with no latency penalty).

#### ROB-8P-5 (MINOR): Entry width optimization strategies lack ISA-specific recommendations

**Issue:** Section 8 lists four entry width minimization strategies but does not provide concrete ISA-specific encoding recommendations. Implementers targeting RISC-V, ARM, or x86 would benefit from specific guidance.

**C++ Validation:** N/A — hardware implementation optimization. The C++ code uses full-width fields.

**Validated:** Yes. ISA-specific recommendations would help implementers make concrete design decisions.

**Change:** Added ISA-specific recommendations to strategies 1 (pc compression), 2 (seqnum reduction), and 3 (flat_dest_reg compression) in Section 8, covering RISC-V, ARM AArch64, and x86-64 with concrete bit-width savings per ISA.

#### Issues from eighth-pass reviews not requiring block spec changes

| Issue | Source | Description | Resolution |
|-------|--------|-------------|------------|
| DS-R-C1 | DS | 9 signals missing from top-level spec interface tables | Already documented in Section 3 gap table — top-level spec issue |
| DS-R-C2 | DS | `rob_is_full` width mismatch with top-level spec | Already resolved (MM-10.10) — block spec is authoritative |
| DS-R-M1 | DS | `can_commit` naming collision between per-entry field and global signal | Already addressed with ⚠️ warning callout in Section 2.4 — renaming deferred |
| DS-R-M2 | DS | `rob_clear_can_commit_ack` in signal table | Already addressed (ROB-DS-9) — width "0 (not implemented)" |
| DS-R-M3 | DS | Entry format triple description could be more hierarchical | Already addressed (ROB-7P-7) — authoritative reference note at Section 4 top |
| DS-R-M5 | DS | WB→ROB lookup hardware sharing is implicit | Already addressed (ROB-7P-1) — sharing note in Section 2.5 |
| DS-R-M6 | DS | Dynamic policy arbitration's interaction with `rob_is_full` | Already addressed (ROB-7P-2) — arbitration-induced stall note |
| DS-R-M7 | DS | `INSERT_FLAG_LATENCY` impact on NOP commit latency | Already addressed (ROB-7P-4) — NOP delay note |
| DS-R-S3 | DS | Squash walk priority inversion concern | Already addressed in Section 2.11.0 note |
| DS-R-S5 | DS | `rob_entries_changed` as pulse signal | Already addressed with capture requirement in Section 2.10 |
| GLM-R-C1 | GLM | 9 signals missing from top-level spec interface tables | Same as DS-R-C1 — top-level spec issue |
| GLM-R-S1 | GLM | `rob_is_full` width mismatch | Same as DS-R-C2 — already resolved |
| GLM-R-M1 | GLM | `can_commit` naming collision | Same as DS-R-M1 — already addressed |
| GLM-R-M2 | GLM | `rob_clear_can_commit_ack` in signal table | Same as DS-R-M2 — already addressed |
| GLM-R-M3 | GLM | Entry format triple description | Same as DS-R-M3 — already addressed |
| GLM-R-M4 | GLM | Squash walk description duplication | Intentional — cross-reference added (ROB-7P-9) |
| Kimi-C1 | Kimi | Update top-level spec interface tables | Top-level spec issue |
| Kimi-C2 | Kimi | Resolve `rob_is_full` width mismatch | Already resolved — block spec is authoritative |
| Kimi-S3 | Kimi | `INSERT_FLAG_LATENCY=1` protocol diagram | Already addressed (ROB-7P-3) — cycle-by-cycle table |
| Kimi-S4 | Kimi | `youngest_seqnum` vs. `doneSeqNum` | Already addressed (ROB-7P-5) — distinction note |
| Kimi-S5 | Kimi | Dynamic policy no per-thread boundary check | Already addressed (ROB-7P-6) — explicit note |
| Kimi-M6 | Kimi | Consolidate `rob_clear_can_commit_ack` | Already addressed (ROB-DS-9) |
| Kimi-M7 | Kimi | ROB entry lifetime diagram | Already addressed (ROB-7P-11) — lifecycle table |
| Kimi-M8 | Kimi | `freeingInProgress` drain protocol cross-reference | Already addressed (ROB-7P-10) |

### Ninth-Pass Review Issue Resolutions (DS, GLM, Kimi Reviews)

The following issues were identified in the ninth-pass comprehensive reviews and validated against the C++ source code. This pass focused on issues from the DS (C1–C3, H1–H4, M1–M4, L1–L3), GLM (ROB-R1–R23), and Kimi (KIMI-R1–R14) reviews that had not been addressed in prior passes.

#### ROB-9P-1 (HIGH): `INSERT_FLAG_LATENCY` frequency threshold overly optimistic

**Issue:** All three reviews (DS-H2, GLM-R6, KIMI-R8) flagged the spec's >2 GHz threshold for recommending `INSERT_FLAG_LATENCY = 1` as overly optimistic. The combinational path (IEW instruction type decode → flag assertion → Rename insert valid → ROB SRAM write) traverses three pipeline stages and must close within the write phase of the half-cycle access schedule.

**C++ Validation:** In gem5, the equivalent path spans IEW dispatch ([iew.cc:1050-1056](file:///home/cp/gem5/src/cpu/o3/iew.cc#L1050-L1056)) and Commit insertion ([commit.cc:1318](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1318)), which are separate pipeline stages. The hardware path adds the ROB SRAM write, making three stages total. At >1.5 GHz, the write phase is ~250 ps — insufficient for three stages of combinational logic.

**Validated:** Yes. The threshold was changed from >2 GHz to >1.5 GHz.

**Change:** Updated Section 2.2 and Section 6 (`INSERT_FLAG_LATENCY` parameter) to change the threshold from >2 GHz to >1.5 GHz, and marked the IPC estimate as "engineering estimate, not validated against workload data."

#### ROB-9P-2 (HIGH): Mandatory single `SquashWidth` constraint overly restrictive

**Issue:** All three reviews (DS-C3, GLM-R11, KIMI-R12) flagged the spec's mandatory requirement that the invalidation walk and recovery walk use the same `SquashWidth` as overly restrictive. The key argument: if the invalidation walk never overwrites the register mapping fields that the recovery walk reads, then equal bandwidth is not required for correctness.

**C++ Validation:** In gem5, `doSquash()` at [rob.cc:343-345](file:///home/cp/gem5/src/cpu/o3/rob.cc#L343-L345) calls only `setSquashed()` and `setCanCommit()` on each entry. No other `DynInst` fields are modified during the squash walk. This confirms that the invalidation walk only modifies `status` and `can_commit` — register mapping fields (`prev_phys_reg`, `flat_dest_reg`, `phys_dest_reg`) are preserved. Therefore, the recovery walk can safely read register mapping fields from already-invalidated entries, making equal bandwidth unnecessary for correctness.

**Validated:** Yes. The single `SquashWidth` requirement was relaxed to a recommendation.

**Change:** Updated Section 2.7.5 point 4 and Section 6 (`SquashWidth` parameter) to make equal bandwidth a recommendation rather than a mandate, allow `SquashInvalidationWidth`/`SquashRecoveryWidth` split, and explain that correctness comes from field preservation, not bandwidth equality.

#### ROB-9P-3 (MEDIUM): `WB_ROB_LOOKUP_LATENCY` lacks frequency and ROB-size guidance

**Issue:** DS-H1 and GLM-R15 noted that the spec does not provide concrete guidance on when `WB_ROB_LOOKUP_LATENCY` should be 0 vs. 1, based on ROB size and target frequency.

**C++ Validation:** N/A — hardware timing parameter. The C++ code has no concept of lookup latency.

**Validated:** Yes. Concrete frequency/size guidance helps implementers make design decisions.

**Change:** Added "Frequency and ROB-size guidance for `WB_ROB_LOOKUP_LATENCY`" paragraph to Section 2.5 with specific recommendations by ROB size and frequency, including approach selection guidance (CAM vs. direct index vs. SRAM index array).

#### ROB-9P-4 (MEDIUM): Direct index approach incorrectly described as failing after partial squash

**Issue:** DS-M4 and GLM-R12 noted that Section 2.5's timing table stated that the direct index approach "fails after partial squash if seqNums are not contiguous." This is incorrect — squash removes a suffix (youngest entries), preserving contiguity of surviving entries from head to the new tail.

**C++ Validation:** In gem5, `doSquash()` walks from the tail toward the head, removing entries younger than the squash point ([rob.cc:300-382](file:///home/cp/gem5/src/cpu/o3/rob.cc#L300-L382)). Since all removed entries are younger than the squash point, the surviving entries (head to squash point) remain a contiguous sequence with monotonic seqNums. The direct index computation (`seqNum - baseSeqNum`) remains valid for all surviving entries.

**Validated:** Yes. The direct index approach is always correct after squash.

**Change:** Updated Section 2.5 timing table to change the direct index constraint from "fails after partial squash if seqNums are not contiguous" to "always correct after squash because squash removes a suffix, preserving contiguity of surviving entries from head to new tail."

#### ROB-9P-5 (MEDIUM): `head_ptr`/`tail_ptr` initialization not explicit

**Issue:** DS-L1 and GLM-R3 noted that Section 2.1 does not explicitly state the initial values of `head_ptr` and `tail_ptr` on reset.

**C++ Validation:** In gem5, `resetState()` does not explicitly initialize head/tail iterators because `std::list` manages them internally. In hardware, the pointers must be explicitly initialized. Since `count[tid] = 0` ensures the buffer is empty regardless of pointer values, the specific initial value is arbitrary, but 0 is the natural choice for hardware simplicity.

**Validated:** Yes. Explicit initialization prevents implementer ambiguity.

**Change:** Added explicit `head_ptr[tid]` and `tail_ptr[tid]` initialization to 0 on reset in Section 2.1, with a note explaining that the specific value is arbitrary since `count[tid] = 0` ensures the empty state.

#### ROB-9P-6 (MEDIUM): `head_ptr` behavior during squash not documented

**Issue:** GLM-R13 and KIMI-R13 noted that Section 2.7.2 does not explicitly state that `head_ptr` is not modified during squash, which could lead to implementer confusion about whether the squash walk also moves the head pointer.

**C++ Validation:** In gem5, `doSquash()` only modifies the tail-side entries and `doneSquashing` flag ([rob.cc:300-382](file:///home/cp/gem5/src/cpu/o3/rob.cc#L300-L382)). It never removes entries from the head of `instList[tid]` — that is done by `retireHead()` during commit. The hardware squash walk similarly only updates `tail_ptr[tid]` and `count[tid]`, leaving `head_ptr[tid]` unchanged.

**Validated:** Yes. Explicit documentation prevents incorrect implementations.

**Change:** Added "`head_ptr` is not modified during squash" note to Section 2.7.2, explaining that squashed entries at the head are drained through the normal commit path.

#### ROB-9P-7 (LOW): Unused `status` encoding not documented

**Issue:** DS-L2 and GLM-R2 noted that the 2-bit `status` field has 4 possible values but only 3 are used, and the unused value (3) is not documented.

**C++ Validation:** In gem5, the `InstStatus` enum does not define a 4th state. The hardware 2-bit encoding naturally has an unused value.

**Validated:** Yes. Documenting the unused encoding prevents implementer confusion.

**Change:** Added "Unused `status` encoding" note to Section 2.4, recommending that value 3 be treated as an error condition or used for a debug state.

#### ROB-9P-8 (MEDIUM): `rob_is_empty` vs `rob_free_entries` timing asymmetry not documented

**Issue:** DS-H3 and GLM-R9 noted that the spec does not explain the timing difference between `rob_is_empty` (combinational, no lag) and `rob_free_entries` (one-cycle lag for retire-freed entries due to half-cycle access schedule).

**C++ Validation:** In gem5, `isEmpty()` checks `threadEntries[tid] == 0` ([rob.hh:186](file:///home/cp/gem5/src/cpu/o3/rob.hh#L186)) and `numFreeEntries()` computes `maxEntries[tid] - threadEntries[tid]` ([rob.hh:199](file:///home/cp/gem5/src/cpu/o3/rob.hh#L199)). Both are combinational in software. In hardware, the half-cycle access schedule creates an asymmetry: `rob_is_empty` compares against the registered `count` value (always up-to-date at cycle start), while `rob_free_entries` requires the post-retire `count` value (only available after the second half-cycle).

**Validated:** Yes. The timing asymmetry must be documented for correct pipeline integration.

**Change:** Updated Section 2.13 to clarify that `rob_is_empty` compares against the registered count with no lag, while `rob_free_entries` needs the post-retire count and has a one-cycle lag for retire-freed entries.

#### ROB-9P-9 (MEDIUM): `rob_free_entries_req` thread context not explicit for multi-thread Rename

**Issue:** GLM-R10 and KIMI-R2 noted that Section 3.1 does not specify how Rename identifies which thread's free count to query when multiple threads are inserting concurrently.

**C++ Validation:** In gem5, Rename processes one thread per cycle, so the thread context is implicit. In hardware with concurrent multi-thread Rename, the thread ID must be explicitly associated with the query.

**Validated:** Yes. Explicit thread context prevents ambiguity in SMT designs.

**Change:** Added thread context clarification to Section 3.1 for `rob_free_entries_req` — noting that the thread ID is implicit via the concurrent `rob_insert_thread` signal, and suggesting an explicit signal for multi-thread Rename implementations.

#### ROB-9P-10 (LOW): `InsertWidth` cross-reference to `RenameWidth` missing

**Issue:** GLM-R4 noted that Section 6's `InsertWidth` parameter does not cross-reference `RenameWidth`, which determines the upper bound.

**C++ Validation:** In gem5, the ROB insert bandwidth is limited by `renameWidth` ([cpu_params.py](file:///home/cp/gem5/src/cpu/o3/cpu_params.py)). The hardware `InsertWidth = min(MaxWidth, RenameWidth)`.

**Validated:** Yes. The cross-reference helps implementers understand the sizing constraint.

**Change:** Added `RenameWidth` cross-reference to Section 6 `InsertWidth` parameter description.

#### ROB-9P-11 (MEDIUM): Worst-case commit delay from squashed entries at head not quantified

**Issue:** DS-H4 and KIMI-R11 noted that Section 2.6.2 does not quantify the worst-case commit delay caused by a block of squashed entries at the ROB head consuming commit bandwidth.

**C++ Validation:** In gem5, the commit loop at [commit.cc:918](file:///home/cp/gem5/src/cpu/o3/commit.cc#L918) breaks when `num_committed == commitWidth` ([commit.cc:1105](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1105)). Squashed entries are counted in the commit bandwidth — they are drained but still consume a commit slot. The delay formula is `ceil(num_squashed_at_head / commitWidth)`.

**Validated:** Yes. The formula helps implementers size `commitWidth` appropriately.

**Change:** Added worst-case commit delay formula `ceil(num_squashed_at_head / commitWidth)` to Section 2.6.2, with a concrete example.

#### ROB-9P-12 (MEDIUM): Recovery walk startup synchronization not documented

**Issue:** DS-M3 and GLM-R8 noted that Section 2.7.5 does not explain the synchronization between the invalidation walk starting from the tail and the recovery walk starting from the squash point — specifically, how the recovery walk knows when to begin.

**C++ Validation:** In gem5, the squash and recovery are sequential — `doSquash()` completes before the rename map is restored. In hardware, the walks are concurrent, so the recovery walk must know the squash point before it can start. The squash point is available from `rob_squash_seqnum` in the same cycle as the squash request.

**Validated:** Yes. The startup synchronization must be documented for correct concurrent walk implementation.

**Change:** Added recovery walk startup synchronization detail to Section 2.7.5 point 1, explaining that the recovery walk begins in the cycle after the squash request, using `rob_squash_seqnum` to locate the starting entry.

#### ROB-9P-13 (LOW): `SquashCheckpointInterval` sizing formula missing

**Issue:** GLM-R7 noted that Section 6's `SquashCheckpointInterval` parameter does not provide a sizing formula.

**C++ Validation:** N/A — hardware design parameter. The C++ code does not have checkpoint intervals (it restores the full rename map from the ROB walk).

**Validated:** Yes. A sizing formula helps implementers choose an appropriate interval.

**Change:** Added sizing formula to Section 6 `SquashCheckpointInterval` parameter: the interval should be sized to bound the recovery walk length, with the guideline `SquashWidth ≥ SquashCheckpointInterval / 8`.

#### ROB-9P-14 (MEDIUM): `rob_entries_changed` edge-triggered capture requirement not explicit

**Issue:** DS-L3 and GLM-R14 noted that Section 2.10 does not explicitly state that `rob_entries_changed` must be captured with an edge-triggered flop, which is critical for reliable pulse detection.

**C++ Validation:** N/A — hardware signal timing. The C++ code uses a level signal (`numInstsInROB` changes are immediately visible).

**Validated:** Yes. The edge-triggered capture requirement must be explicit for correct hardware implementation.

**Change:** Added edge-triggered capture flop requirement for `rob_entries_changed` to Section 2.10, specifying that the capture logic must be edge-triggered (not level-sensitive) on the rising edge.

#### ROB-9P-15 (HIGH): gem5 `isFull(tid)` bug not documented as intentional deviation

**Issue:** DS-C1 and GLM-R3 noted that the spec's full condition (`count[tid] == maxEntries[tid]`) differs from gem5's `isFull()` which checks `threadEntries[tid] == numEntries` ([rob.hh:191](file:///home/cp/gem5/src/cpu/o3/rob.hh#L191)). This is a bug in gem5 for Partitioned/Threshold policies where `maxEntries[tid] < numEntries`.

**C++ Validation:** Confirmed at [rob.hh:191](file:///home/cp/gem5/src/cpu/o3/rob.hh#L191): `bool isFull(ThreadID tid) { return threadEntries[tid] == numEntries; }` — this compares against total ROB capacity instead of per-thread cap `maxEntries[tid]`. For Partitioned/Threshold policies, this is incorrect. The spec's `count[tid] == maxEntries[tid]` is the intended behavior.

**Validated:** Yes. The deviation must be documented to prevent implementers from copying the bug.

**Change:** Added "gem5 `isFull(tid)` bug — intentional deviation" note to Section 2.9, documenting the bug and confirming the spec's correct behavior.

#### ROB-9P-16 (MEDIUM): Squash stall guarantee wording implies recovery data destruction

**Issue:** DS-M4 and GLM-R16 noted that Section 2.7's summary table and Section 2.7.5's stall guarantee wording implied that the invalidation walk destroys the data needed by the recovery walk, which is incorrect — invalidation only modifies `status` and `can_commit`, preserving register mapping fields.

**C++ Validation:** Same as ROB-9P-2 — `doSquash()` only calls `setSquashed()` and `setCanCommit()` ([rob.cc:343-345](file:///home/cp/gem5/src/cpu/o3/rob.cc#L343-L345)).

**Validated:** Yes. The stall guarantee wording must reflect that invalidation preserves recovery data.

**Change:** Updated Section 2.7 summary table "Correctness guarantee" row and Section 2.7.5 point 3 stall guarantee to reflect that invalidation does not destroy recovery data.

#### ROB-9P-17 (HIGH): Squash→Recovery RAW hazard resolution inconsistent with relaxed SquashWidth

**Issue:** DS-C3 and GLM-R11 noted that Section 2.11.1's Squash→Recovery RAW hazard resolution stated "opposite-direction walks + equal SquashWidth" as the hazard avoidance mechanism, which is inconsistent with the relaxed SquashWidth constraint (ROB-9P-2). The correct resolution is that there is no hazard because invalidation only modifies `status` and `can_commit`.

**C++ Validation:** Same as ROB-9P-2 — the invalidation walk never overwrites register mapping fields, so the recovery walk can safely read from already-invalidated entries regardless of relative walk speeds.

**Validated:** Yes. The hazard resolution must be consistent with the relaxed SquashWidth constraint.

**Change:** Updated Section 2.11.1 Squash→Recovery RAW hazard resolution from "opposite-direction walks + equal SquashWidth" to "No hazard: invalidation only modifies status and can_commit — register mapping fields are preserved."

#### Issues from ninth-pass reviews not requiring block spec changes

| Issue | Source | Description | Resolution |
|-------|--------|-------------|------------|
| DS-R-C1 | DS | 9 signals missing from top-level spec interface tables | Already documented in Section 3 gap table — top-level spec issue |
| DS-R-C2 | DS | `rob_is_full` width mismatch with top-level spec | Already resolved (MM-10.10) — block spec is authoritative |
| DS-R-M1 | DS | `can_commit` naming collision between per-entry field and global signal | Already addressed with ⚠️ warning callout in Section 2.4 — renaming deferred |
| DS-R-M2 | DS | `rob_clear_can_commit_ack` in signal table | Already addressed (ROB-DS-9) — width "0 (not implemented)" |
| DS-R-M5 | DS | WB→ROB lookup hardware sharing is implicit | Already addressed (ROB-7P-1) — sharing note in Section 2.5 |
| DS-R-M6 | DS | Dynamic policy arbitration's interaction with `rob_is_full` | Already addressed (ROB-7P-2) — arbitration-induced stall note |
| DS-R-M7 | DS | `INSERT_FLAG_LATENCY` impact on NOP commit latency | Already addressed (ROB-7P-4) — NOP delay note |
| DS-R-S3 | DS | Squash walk priority inversion concern | Already addressed in Section 2.11.0 note |
| DS-R-S5 | DS | `rob_entries_changed` as pulse signal | Already addressed with capture requirement in Section 2.10 |
| GLM-R-C1 | GLM | 9 signals missing from top-level spec interface tables | Same as DS-R-C1 — top-level spec issue |
| GLM-R-S1 | GLM | `rob_is_full` width mismatch | Same as DS-R-C2 — already resolved |
| GLM-R-M1 | GLM | `can_commit` naming collision | Same as DS-R-M1 — already addressed |
| GLM-R-M2 | GLM | `rob_clear_can_commit_ack` in signal table | Same as DS-R-M2 — already addressed |
| GLM-R-M4 | GLM | Squash walk description duplication | Intentional — cross-reference added (ROB-7P-9) |
| GLM-R17 | GLM | `WALK_DEST_SERIALIZATION` parameter not in Section 6 | Already addressed (ROB-8P) — parameter documented |
| GLM-R19 | GLM | Recovery walk bus width calculation | Already addressed in Section 3.4 — bus width table |
| GLM-R20 | GLM | `flat_dest_reg` compression recommendation | Already addressed (ROB-8P-4) — recommended for area-constrained designs |
| GLM-R21 | GLM | Entry width optimization ISA-specific recommendations | Already addressed (ROB-8P-5) — ISA-specific guidance added |
| GLM-R23 | GLM | SMT Dynamic policy starvation prevention | Already addressed (ROB-7P-6) — explicit note |
| Kimi-C1 | Kimi | Update top-level spec interface tables | Top-level spec issue |
| Kimi-C2 | Kimi | Resolve `rob_is_full` width mismatch | Already resolved — block spec is authoritative |
| Kimi-S3 | Kimi | `INSERT_FLAG_LATENCY=1` protocol diagram | Already addressed (ROB-7P-3) — cycle-by-cycle table |
| Kimi-S4 | Kimi | `youngest_seqnum` vs. `doneSeqNum` | Already addressed (ROB-7P-5) — distinction note |
| Kimi-S5 | Kimi | Dynamic policy no per-thread boundary check | Already addressed (ROB-7P-6) — explicit note |
| Kimi-M6 | Kimi | Consolidate `rob_clear_can_commit_ack` | Already addressed (ROB-DS-9) |
| Kimi-M7 | Kimi | ROB entry lifetime diagram | Already addressed (ROB-7P-11) — lifecycle table |
| Kimi-M8 | Kimi | `freeingInProgress` drain protocol cross-reference | Already addressed (ROB-7P-10) |
| Kimi-R14 | Kimi | `rob_squash_walk_abort` signal missing from top-level spec | Already documented in Section 3 gap table — top-level spec issue |

### Cross-Spec Consistency Review Issue Resolutions

The following issues were identified during a cross-spec consistency review that checked the ROB block spec against the top-level spec and other block specs.

#### XSC-1 (MEDIUM): Gap table section reference error for `rob_squash_walk_abort`

**Issue:** The Section 3 gap table listed `rob_squash_walk_abort` as missing from top-level spec Section 3.3.14, but Section 3.3.14 is "Commit ↔ FreeList Interface" — the correct section is 3.3.4 (Rename ↔ ROB Interface), which contains the ROB → Rename squash recovery walk response table.

**Validated:** Yes. The top-level spec confirms Section 3.3.4 contains the walk response table at lines 1138–1147, and `rob_squash_walk_abort` is absent from it.

**Change:** Corrected the gap table entry from "3.3.14" to "3.3.4" and updated the description from "Missing from ROB → Rename table" to "Missing from ROB → Rename squash recovery walk response table."

#### XSC-2 (LOW): `rob_clear_can_commit_ack` in gap table despite being "not implemented"

**Issue:** The Section 3 gap table lists `rob_clear_can_commit_ack` as missing from the top-level spec, but the signal is explicitly marked as "not implemented" (width 0) in Section 3.6. Including a not-implemented signal in the gap table is misleading — it implies the top-level spec should add a signal that the block spec itself says should not be wired.

**Validated:** Yes. The signal is documented as "not implemented" at line 1010 and "implementations must not wire this signal."

**Change:** Removed `rob_clear_can_commit_ack` from the Section 3 gap table. The signal remains in the Section 3.6 interface table with width "0 (not implemented)" for documentation purposes.

#### XSC-3 (MEDIUM): `rob_clear_can_commit_ack ← 1` in pseudocode contradicts "not implemented" status

**Issue:** Section 2.6.3 pseudocode includes `rob_clear_can_commit_ack ← 1`, but Section 3.6 states the signal is "not implemented." This is an internal contradiction — the pseudocode asserts a signal that should not exist.

**Validated:** Yes. The pseudocode was written before the signal was marked as not implemented (MM-10.2, ROB-DS-9).

**Change:** Replaced `rob_clear_can_commit_ack ← 1` in Section 2.6.3 pseudocode with a comment explaining that no ack signal is generated, and that Commit can verify the clear by re-reading `rob_head_ready` in the next cycle.

#### XSC-4 (MEDIUM): IQ wakeup vs. Scoreboard ordering note misaligned with IQ spec

**Issue:** Section 2.13 states "the Scoreboard must mark a physical register as ready before (or in the same cycle as) the IQ uses that readiness to wake a dependent instruction." This implies a causal dependency between the main Scoreboard update and IQ wakeup. However, the IQ spec (Section 2.16, cross-block note X-15) explicitly states that the IQ uses its own internal `regScoreboard` for wakeup decisions, independent of the main Scoreboard. IQ wakeup and main Scoreboard update are independent same-cycle events.

**Validated:** Yes. The IQ spec's X-15 note is authoritative for IQ wakeup behavior. The ROB spec's claim was misleading.

**Change:** Rewrote Section 2.13's "IQ wakeup vs. Scoreboard update ordering" note to: (1) state that the IQ uses its own internal `regScoreboard` for wakeup (independent of the main Scoreboard), (2) clarify that IQ wakeup and main Scoreboard updates are independent same-cycle events, (3) specify that the main Scoreboard update is consumed by Rename and the ROB (for commit eligibility), not by the IQ wakeup path, and (4) add a cross-reference to IQ block spec Section 2.16 (X-15).

#### XSC-5 (LOW): "No IQ wakeup during the walk" claim is imprecise

**Issue:** Section 2.8.3 states "no IQ wakeup during the walk" because Rename is stalled. This is correct for wakeup from newly-dispatched instructions, but in-flight writeback completions for non-squashed instructions can still trigger IQ wakeup during the walk (via the IQ's internal `regScoreboard`). The claim could be misinterpreted as meaning no writeback completions occur during the walk.

**Validated:** Yes. The Scoreboard spec's priority arbitration (squash recovery > writeback) handles the potential conflict, but the ROB spec's phrasing was imprecise.

**Change:** Updated Section 2.8.3's ROB-Scoreboard interaction note to specify "no IQ wakeup from newly-dispatched instructions during the walk" and added that in-flight writeback completions for non-squashed instructions can still occur and may trigger IQ wakeup via the IQ's internal `regScoreboard`. Added reference to the Scoreboard's priority arbitration (Section 2.5).

#### XSC-6 (LOW): `sb_set_req` pseudocode notation does not match Scoreboard spec signal names

**Issue:** Section 2.8.3's per-entry recovery flow pseudocode uses `sb_set_req(entry.phys_dest_reg[d])` as a generic function call, but the Scoreboard spec defines the actual hardware signals as `sq_sb_set_req_valid[SquashWidth × MaxDestRegs]` / `sq_sb_set_phys_reg` (Section 3.4). The notation mismatch could confuse hardware implementers mapping the pseudocode to the actual interface.

**Validated:** Yes. The semantics are consistent but the notation differs.

**Change:** Added inline comments to the pseudocode mapping `sb_set_req()` to the actual Scoreboard signals (`sq_sb_set_req_valid[d] ← 1`, `sq_sb_set_phys_reg[d] ← phys_dest_reg[d]`) with a cross-reference to Scoreboard block spec Section 3.4. Also updated the ROB-Scoreboard interaction note to use the actual signal names with a notation mapping explanation.

#### XSC-7 (LOW): Missing cross-reference to top-level spec Section 3.3.22b (checkpoint interface)

**Issue:** Section 2.8.3 documents the ROB's role in checkpointing but does not reference the top-level spec's Section 3.3.22b (RenameMap Checkpoint Save/Restore Interface), which defines the actual checkpoint signal interface (`rmap_checkpoint_save_*` / `rmap_checkpoint_restore_*`). Since the ROB's walk interface is the complementary mechanism to checkpointing, a cross-reference would strengthen the connection.

**Validated:** Yes. The checkpoint save/restore interface is defined in the top-level spec and is the mechanism by which Rename manages per-branch checkpoints that complement the ROB walk.

**Change:** Added a cross-reference to top-level spec Section 3.3.22b in the "ROB's role in checkpointing" note, mentioning the `rmap_checkpoint_save_*` and `rmap_checkpoint_restore_*` signals.

#### XSC-8 (LOW): Missing note on squash source aggregation

**Issue:** Section 2.7.1 documents squash initiation from Commit but does not explain that squashes can originate from multiple pipeline sources (Decode mispredict, IEW mispredict, exceptions, interrupts) and are all routed through Commit to the ROB. An implementer familiar with gem5's multi-source squash paths might wonder how they map to the single `rob_squash_req` interface.

**Validated:** Yes. In gem5, squashes originate from multiple sources but all reach the ROB through `ROB::squash()`. The hardware spec's single Commit→ROB interface is the correct aggregation point.

**Change:** Added "Squash source aggregation" note to Section 2.7.1 explaining that all squash sources are routed through Commit, which then initiates the ROB squash via `rob_squash_req`.

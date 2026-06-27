# Dispatch Block Spec — Review Report

**File under review:** `src/cpu/pyo3/docs/block_spec_cl/Dispatch_Block_Spec.md`
**Reference specs:**
- `block_spec_gem5/IEW_Block_Spec.md` (gem5 IEW parent)
- `block_spec_cl/O3_Execution_Spec.md` (top-level)
- `changes/o3_execute/CONTEXT.md` (glossary)
- `changes/o3_execute/adr/0007-iew-control-datapath-split.md` (control/datapath split)
- `changes/o3_execute/adr/0008-separated-iq-fu-clusters.md` (IQ/FU clusters)
- `block_spec_cl/IQ_Block_Spec.md` (interface consistency)
- `block_spec_cl/LSQ_Block_Spec.md` (interface consistency)
- `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (gem5 C++ reference)

---

## Overall Assessment

The Dispatch block spec successfully captures the high-level architecture of extracting dispatch from the monolithic IEW per ADR 0007. It correctly identifies Dispatch as a control-plane block owning skid buffer management, instruction routing to IQ/LSQ, the dispatch FSM, and backward-bus signaling to Rename. The document is well-structured with clear sections on interfaces, data structures, functionality, timing, data flows, FSM, parameters, and CL modeling conventions.

However, the spec contains **2 critical correctness bugs** in the skid-buffer drain pseudo-code and SQ accounting, **4 high-severity issues** in coverage and FSM transitions, and several medium/low issues related to interface consistency, squash handling, and hardware-friendliness details. These issues must be resolved before the spec can serve as a reliable implementation reference.

**Summary of findings:**

| Severity | Count | Summary |
|----------|-------|---------|
| Critical | 2 | Pop-before-dispatch race; atomics missing from SQ accounting |
| High | 4 | Missing src_ready[] port; missing Unblocking→Blocked transition; missing bandwidth-exceeded stall in Running path; signal/method interface mismatch |
| Medium | 4 | Single-load/store LSQ bandwidth; squash counting contradiction; emptyRenameInsts not shown; block signal guard |
| Low | 3 | recordProducer ambiguity; skid buffer port comment; Idle state entry condition |

---

## Issues Found

### Critical Issues

#### C1: Skid buffer pop-before-dispatch causes instruction loss (Correctness)
**Location:** §3.2, lines 211–213
**Severity:** Critical

The Unblocking-state pseudo-code pops from the skid buffer **before** calling `dispatchOne()`:

```python
while dis_num_inst < dispatchWidth and !skidBuffer[tid].empty:
    inst = skidBuffer[tid].pop()         # pop BEFORE dispatch
    dispatchOne(inst, tid)
```

If `dispatchOne()` detects a stall (IQ/LSQ became full mid-drain) and calls `block(tid)`, the popped-but-not-yet-dispatched instruction is **lost** — it has been removed from skidBuffer but not inserted into IQ/LSQ.

**gem5 reference (`iew.cc:885–974`):** The C++ code peeks `front()` and only calls `pop()` after successful insertion (line 1089) or after processing a squashed instruction (line 926). On stall, `break` leaves the instruction at the front of the queue.

**Fix:** Change the loop to peek-first, then pop only after confirmed successful dispatch or squashed skip:

```python
while dis_num_inst < dispatchWidth and !skidBuffer[tid].empty:
    inst = skidBuffer[tid].front()       # peek, don't pop
    if dispatchOne(inst, tid) == STALLED:
        break                            # leave inst at front
    skidBuffer[tid].pop()                # pop only after success/squash
    dis_num_inst += 1
```

Alternatively, make `dispatchOne` return a status (dispatched / squashed / stalled) to control pop.

---

#### C2: Atomic instructions not counted in `bc_dispatched_to_sq` (Correctness)
**Location:** §3.1, lines 154–155 (squashed path), line 191 (normal path)
**Severity:** Critical

The pseudo-code increments `bc_dispatched_to_sq[tid]` only for `IsStore`:

```python
if inst.IsStore: bc_dispatched_to_sq[tid]++
```

But gem5 counts **both** stores AND atomics for SQ accounting (`iew.cc:932–933`, `459–461`, `803–805`):

```cpp
if (inst->isStore() || inst->isAtomic()) {
    toRename->iewInfo[tid].dispatchedToSQ++;
}
```

Atomics are inserted into the SQ (`lsq_insert_store`) and must be counted. Failure to count them causes Rename's `storesInProgress` counter to underflow, leading to Rename throttling bugs or deadlock.

**Fix:** Change both counter increment sites to:

```python
if inst.IsStore or inst.IsAtomic or inst.IsStoreConditional:
    bc_dispatched_to_sq[tid]++
```

(Note: `IsStoreConditional` should be verified as a subset of `IsStore`; if flags are independent, include it explicitly.)

---

### High-Severity Issues

#### H1: Missing `src_ready[]`/`readySrcIdx[]` port on Dispatch→IQ interface (Coverage / Consistency)
**Location:** §1.2 (Dispatch→IQ signals), §3.1 (`iq_insert_inst` only, no src_ready)
**Severity:** High

The IQ spec §3.1 defines the `insert` CalleeIfcCL as:

```
insert | inst: DynInst, src_ready[]: bool[MaxSrcRegs]
```

The `src_ready[]` array is **required** by the IQ for initializing per-source ready bits and for the shadow scoreboard (IQ §3.10 `iqii_src_ready`). The DynInst carries `readySrcIdx[]` (O3_Execution_Spec §2.1, line 116), but the IQ interface expects it as an **explicit separate argument**, not just embedded in DynInst.

The Dispatch spec's `iq_insert_*` bundle (§1.2) includes `iq_insert_valid[]`, `iq_insert_inst[]`, `iq_insert_qualifier[]`, `iq_insert_size` — but no `iq_insert_src_ready[MaxWidth][MaxSrcRegs]`.

**Fix:** Add to §1.2:

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `iq_insert_src_ready[MaxWidth][MaxSrcRegs]` | MaxWidth × MaxSrcRegs | Dispatch → IQ | Per-slot per-source initial readiness from Rename's Scoreboard query. Drives IQ shadow scoreboard init. |

And include it in the `@update_once` pseudo-code.

---

#### H2: Missing Unblocking→Blocked transition when stall recurs during skid drain (Correctness)
**Location:** §3.2 (lines 209–219), §6.1 FSM table (line 399)
**Severity:** High

During the `Unblocking` state, if `dispatchOne()` hits a full IQ/LSQ mid-drain, gem5 calls `block(tid)` which:
1. Sets `dispatchStatus = Blocked`
2. Clears `toRename->iewUnblock[tid] = false` (critical — prevents prematurely releasing Rename)
3. Calls `skidInsert(tid)` to move remaining rename inputs to skid

The Dispatch spec's Unblocking pseudo-code unconditionally falls through to check `if skidBuffer.empty:` after the while loop, and asserts `iew_unblock` if skid is empty. It does not handle the case where `dispatchOne` detected a stall, which should abort the drain and transition back to `Blocked` WITHOUT asserting `iew_unblock`.

The FSM table (§6.1, line 399) also shows Unblocking exiting only to Running ("Skid empty → Running"), missing the transition back to Blocked when a structural hazard recurs.

**gem5 reference (`iew.cc:942–974`):** On IQ full or LQ/SQ full during dispatchInsts, `block(tid)` is called and `iewUnblock[tid] = false` is set, overriding the drain.

**Fix:**
1. Make `dispatchOne` return a status (`OK` / `STALLED` / `SQUASHED`).
2. In the Unblocking loop, break on `STALLED` and transition `dispatchStatus = Blocked` without asserting `iew_unblock`.
3. Update the FSM to add an edge: Unblocking → Blocked on stall detection.
4. Explicitly clear `iew_unblock` (deassert) when re-blocking during Unblocking.

---

#### H3: Running-state bandwidth-exceeded stall not shown (Coverage / Correctness)
**Location:** §3.2, lines 220–222
**Severity:** High

The Running-state pseudo-code is:

```python
for inst in insts[tid][:dispatchWidth]:
    dispatchOne(inst, tid)
```

This is incomplete. In gem5 (`iew.cc:1100–1104`), after the dispatch loop:

```cpp
if (!insts_to_dispatch.empty()) {
    DPRINTF(IEW, "Bandwidth Full. Blocking.\n");
    block(tid);
    toRename->iewUnblock[tid] = false;
}
```

When the number of incoming rename instructions exceeds `dispatchWidth`, the remaining undispatched instructions must be moved to the skid buffer and the thread blocked. The current pseudo-code silently drops instructions beyond `dispatchWidth`.

Additionally, if `dispatchOne` stalls mid-loop (IQ/LSQ full), the remaining instructions (including any already-dequeued) must be pushed to skid, not dropped.

**Fix:** Rewrite the Running path to:
1. Process up to `dispatchWidth` instructions with peek-before-pop semantics (same fix as C1).
2. On stall mid-loop: push remaining `insts[tid]` to skid, set `dispatchStatus = Blocked`, assert `iew_block`.
3. After loop, if `insts[tid]` not empty (bandwidth exceeded): push remaining to skid, set `dispatchStatus = Blocked`, assert `iew_block`.

---

#### H4: Interface protocol mismatch: flat signals vs CalleeIfcCL methods (Consistency)
**Location:** §1.2, §1.3 vs IQ §3.1 / LSQ §1.1
**Severity:** High

Dispatch §1.2/§1.3 describe IQ/LSQ interfaces as flat signal bundles with single-bit full flags (`iq_insert_full`, `lsq_insert_full`) and per-slot acks (`iq_insert_ack[MaxWidth]`). However:

- **IQ §3.1** uses CalleeIfcCL methods (`insert`, `insertNonSpec`, `insertBarrier`) with `rdy()` guards that implement **per-slot partial accept** (some slots may be accepted while others rejected).
- **LSQ §1.1** uses CalleeIfcCL methods (`insert_load`, `insert_store`) with `rdy()` = `count < Size and pending slot is None` (single-slot pending buffer per thread).

The Dispatch spec's `iq_insert_full` (single bit) and `lsq_insert_full` (single bit) suggest a global stall, while the actual CL method interfaces allow per-slot rdy(). This creates ambiguity about whether partial accept is supported.

Section §8 CL Modeling Conventions (line 447) acknowledges these are "CallerIfcCL calls to IQ/LSQ", but the signal tables in §1.2/§1.3 are misleading.

**Fix:**
1. In §1.2/§1.3, add a note that the signal tables are a signal-level view of the CalleeIfcCL methods described in IQ §3.1 / LSQ §1.1.
2. Clarify that the atomicity check-before-insert (§3.1) ensures all inserts pass `rdy()` before any call is made, so per-slot NACKs will not occur in normal operation (matching gem5's check-before-insert).
3. Align the ack protocol: remove `iq_insert_full` (single bit) and replace with per-slot `iq_insert_ack[MaxWidth]` consistent with IQ §3.1 "insert_ack[slot] = insert.rdy()".
4. Address the LSQ insert bandwidth mismatch explicitly (see M1 below).

---

### Medium-Severity Issues

#### M1: LSQ insert interface limited to one load and one store per cycle (Coverage / Consistency)
**Location:** §1.3 (lines 48–55), LSQ §1.1
**Severity:** Medium

Dispatch §1.3 defines single-bit `lsq_insert_load_valid` and `lsq_insert_store_valid` (one load, one store per cycle), matching the LSQ spec's single `pending_ins_load[tid]`/`pending_ins_store[tid]` slot. However, gem5 allows dispatching up to `dispatchWidth` loads and/or stores per cycle — `ldstQueue.insertLoad()/insertStore()` are called in a loop with no per-cycle limit beyond `dispatchWidth`.

This means the CL LSQ model can only accept one load and one store per cycle per thread, creating an artificial bandwidth bottleneck. For `dispatchWidth=4` with 2+ loads in a cycle, Dispatch will stall on the second load even though LQ has free entries.

This is partly an LSQ spec issue, but Dispatch must acknowledge the constraint:
- Either the LSQ pending buffer must be widened to `MaxWidth` slots (consistent with IQ's `pending_insert[MaxWidth]`), or
- Dispatch must be specified to serialize memory inserts across cycles (limiting effective dispatch bandwidth).

**Fix:** Add a note in §1.3 acknowledging this is a CL-baseline limitation (recommend widening LSQ pending buffers to `MaxWidth` for full bandwidth), or explicitly state that multi-load/multi-store dispatch is serialized across cycles with skid buffering.

---

#### M2: Skid buffer squash counting contradicts one-cycle invalidate (Correctness)
**Location:** §2.2 line 116, §3.3 line 231
**Severity:** Medium

§2.2 states: *"On squash: Invalidate all entries in one cycle (clear valid bits). Popped entries still counted in bc_dispatched..."*

§3.3 states: *"skidBuffer[tid].clear() — invalidate all entries in one cycle"*

These statements are contradictory. One-cycle valid-bit clear does not allow per-entry inspection of `IsLoad`/`IsStore`/`IsAtomic` flags needed to increment `bc_dispatched_to_lq`/`bc_dispatched_to_sq` correctly. gem5 pops entries one by one and counts them (`iew.cc:455–467`).

**Fix:** Choose one approach:
1. **Multi-cycle squash walk** (like LSQ's multi-cycle squash, LSQ §3.8): Walk skid entries over `SquashWidth` entries per cycle, counting as they're invalidated. This matches gem5 exactly.
2. **Parallel combinational counting** during one-cycle clear: Add parallel comparators on all skid entries to count loads/stores/atomics combinationally while clearing valid bits. Note this requires `skidBufferMax` adders for each counter.
3. **Simplified accounting**: Note that squashed skid entries are always squashed-in-flight and Rename's counters will be corrected by the squash mechanism. This requires validation against Rename's squash protocol.

The spec should pick one and specify it precisely.

---

#### M3: `emptyRenameInsts()` during Squashing not shown in pseudo-code (Coverage)
**Location:** §3.3
**Severity:** Medium

The spec mentions in comments (line 233: "drain Rename inputs via emptyRenameInsts() while robSquashing held", line 352: same) but provides no pseudo-code for this behavior. In gem5 (`iew.cc:744–745`, `794–811`), while `robSquashing` is held, incoming rename instructions are counted (for bandwidth accounting) and discarded via `emptyRenameInsts()` — they are NOT pushed to skid, NOT dispatched.

The §5.3 squash flow diagram mentions it but the functional specification (§3.3) doesn't include it.

**Fix:** Add pseudo-code for Squashing-state behavior in §3.3:

```python
elif dispatchStatus[tid] == Squashing:
    # Drain incoming rename insts: count and discard
    for inst in insts[tid]:
        bc_dispatched[tid]++
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++
    clear insts[tid]
    # Transition to Running/Blocked handled in checkSignalsAndUpdate
```

---

#### M4: `iew_block` guard condition missing (Consistency)
**Location:** §1.5 line 76
**Severity:** Medium

The spec says `iew_block[tid]` is "Asserted when dispatchStatus[tid] == Blocked or a stall is detected mid-dispatch." gem5 (`iew.cc:527–531`) guards `iewBlock`:

```cpp
if (dispatchStatus[tid] != Blocked &&
    dispatchStatus[tid] != Unblocking) {
    toRename->iewBlock[tid] = true;
}
```

`iew_block` should not be redundantly asserted when already in Blocked or Unblocking state (Rename already knows it's blocked). Redundant assertions could cause glitches or unnecessary TimeBuffer writes.

**Fix:** Add the guard condition: *"Asserted only when transitioning to Blocked from Running/Idle (not when already Blocked or Unblocking, to prevent redundant signaling)."*

---

### Low-Severity Issues

#### L1: NOP `recordProducer` call not explicitly addressed (Consistency)
**Location:** §3.1 line 147
**Severity:** Low

The spec says NOPs bypass IQ/LSQ and "recordProducer is a no-op since numDestRegs == 0". However, the IQ spec §3.1 states that `recordProducer` is "invoked by IEW on the NOP/bypass path, not by Dispatch" — implying it is called by some block in IEW. The Dispatch spec doesn't explicitly state whether Dispatch calls it or not. For canonical RISC-V NOPs (no dest regs) it's a no-op, but the spec should explicitly state responsibility.

**Fix:** Add a sentence in §3.1: *"Dispatch does NOT call `iq.recordProducer()` for NOPs. NOPs with `numDestRegs == 0` require no producer registration. If an ISA has NOP-like instructions with destination registers, the `recordProducer` call is owned by IEW Control or handled at Rename (approach A flags)."*

---

#### L2: Skid buffer port claim slightly inaccurate (HW-friendliness)
**Location:** §2.2 line 112
**Severity:** Low

Spec says: *"1 write (from Rename input via skidInsert), 1 read (to dispatch) — time-multiplexed since dispatch reads either skid or Rename, never both in the same slot"*

During `Unblocking`, dispatch reads (pops) from skid buffer while also writing new rename inputs to skid (§3.2 lines 215–216), requiring simultaneous read (head, pop) and write (tail, push). Since pop is at head and push is at tail (different addresses), a single-port SRAM can time-multiplex (head read first, then tail write), but a true-dual-port SRAM is safer. The comment "time-multiplexed" is correct but could be clearer that 1R+1W is needed simultaneously on head/tail.

**Fix:** Change to: *"1 write port (push tail) and 1 read port (pop head). Because pop is from head and push is to tail (different addresses), a single-port SRAM can time-multiplex the two operations within a cycle; a 1R1W SRAM is the straightforward implementation."*

---

#### L3: Idle state entry condition underspecified (Correctness)
**Location:** §6.1 FSM (lines 391–393, 401)
**Severity:** Low

The FSM shows Idle → Running when "insts arrive" and Running/Blocked/etc never returning to Idle. In gem5, `dispatchStatus[tid]` is initialized to `Running` at reset/takeOverFrom (`iew.cc:120`, `426`), and never transitions to Idle during normal operation (Idle is used for `exeStatus`/`wbStatus` but not dispatch). The dispatchIdle check at line 1106 (`if (dispatchStatus[tid] == Idle && dis_num_inst)`) appears to be for SMT thread activation, but Idle is never assigned.

The spec's FSM includes Idle but doesn't specify when a thread enters Idle. This appears to be dead state in the current spec.

**Fix:** Either:
1. Remove Idle from the dispatch FSM (dispatch starts in Running), or
2. Specify that Idle is the initial state for inactive SMT threads and a thread enters Idle when it has no in-flight instructions and no incoming rename inputs (e.g., after a thread drain/deactivate).

---

### Notes / Suggestions (no action required, but worth considering)

- **N1:** The spec doesn't explicitly state that Dispatch does not own cluster routing (ADR 0008). IQ §5.1 handles opClass→cluster routing internally, which is correct, but a brief cross-reference in §1.2 or §3.1 would improve traceability: *"Dispatch calls a unified `iq.insert()`; the IQ parent routes to the correct cluster (Int/Float/Branch/Vector/Mem) per opClass, as specified in ADR 0008 and IQ §5.1."*

- **N2:** The HTM note in the gem5 IEW spec (IEW §2.1, lines 167–180) says HTM is out of scope. The Dispatch spec doesn't mention HTM at all, which is correct (out of scope), but a brief note citing the same decision would be consistent.

- **N3:** The spec uses both `iew_block`/`iew_unblock` (Dispatch naming, §1.5) and refers to `bc_iew_block`/`bc_iew_unblock` in the gem5 IEW context. The gem5 IEW spec uses `bc_iew_block[tid]`/`bc_iew_unblock[tid]` as the backward-bus signal names. The naming inconsistency (`iew_block` vs `bc_iew_block`) may cause confusion. Consider aligning with the established backward-bus naming convention (`bc_iew_block`/`bc_iew_unblock`) or explicitly noting the rename.

---

## Coverage Checklist (per review criteria)

| Criterion | Status | Notes |
|-----------|--------|-------|
| rename_to_iew interface | ✅ Covered | §1.1 matches gem5 IEW §1.1 |
| Skid buffer management | ⚠️ Partial | Structure correct; pop logic buggy (C1); squash counting contradictory (M2) |
| Instruction routing by type | ⚠️ Almost | Routing table correct; missing IsAtomic in SQ counter (C2) |
| IQ/LSQ free entry checking | ✅ Covered | §3.1 atomicity check-before-insert matches gem5 |
| Dispatch stall conditions | ⚠️ Partial | IQ/LSQ full covered; bandwidth-exceeded stall missing in Running path (H3) |
| 2-bit insertion qualifier | ✅ Covered | §1.2, §3.1 correct encoding (00/01/10) |
| readySrcIdx[] to IQ | ❌ Missing | No `src_ready[]` port in §1.2 (H1) |
| Nop bypass | ✅ Covered | Correctly delegated to Rename (approach A flags) |
| Per-ADR consistency | ⚠️ Mostly | Control-plane split (ADR 0007) correct; cluster routing (ADR 0008) delegated to IQ correctly |
| Back-pressure / skid buffer | ⚠️ Issues | Unblocking→Blocked transition missing (H2); Running stall path incomplete (H3) |

---

## Recommended Resolution Priority

1. **Fix C1, C2 immediately** — these are data-corruption/counter-integrity bugs that would cause instruction loss or deadlock in any implementation.
2. **Fix H1, H2, H3** — these are essential for correct FSM behavior and interface completeness.
3. **Resolve H4** — align interface descriptions between Dispatch and IQ/LSQ specs.
4. **Address M1–M4** — these affect bandwidth accuracy, squash behavior, and signal protocol correctness.
5. **Triage L1–L3** — minor issues that can be fixed in a follow-up pass.

# Dispatch CL Spec — Round 3 Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e_3/Dispatch_review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/Dispatch_Block_Spec.md`
> Evidence base: `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (dispatch path: `sortInsts` L780, `dispatchInsts` L880, `checkSignalsAndUpdate` L717, `block` L522, `unblock` L540, `squash` L437, `emptyRenameInsts` L793, `skidInsert`); `IQ_Block_Spec.md` §3.1; `LSQ_Block_Spec.md` §1.1; `IEWControl_Block_Spec.md` §1.1–§1.3; `O3_Execution_Spec.md` §2.1; ADR 0007.

---

## Verdict

The round-3 review is rigorous and well-grounded in gem5 C++ evidence. **All 13 issues (2 Critical, 4 High, 4 Medium, 3 Low) are VALID or PARTIALLY VALID.** The two critical issues (C1 pop-before-dispatch, C2 atomics missing from SQ accounting) are genuine correctness bugs that would cause instruction loss and Rename counter underflow in any implementation. The four high-severity issues (H1–H4) identify real coverage gaps and interface inconsistencies against the IQ/LSQ sibling specs. The medium and low issues are accurate but lower-impact.

**On the cross-block conflict (ic_squash vs bc_iew_squash, flagged as review-aware context):** I independently verified the conflict and **concur with the IEW review response** — the Dispatch spec is gem5-faithful and the IEWControl spec deviates. Concrete C++ evidence: `iew.cc:727-738` shows `fromCommit->commitInfo[tid].squash` (= `bc_iew_squash`) directly triggers `squash(tid)`, which clears the skid buffer (`iew.cc:437-470`) and sets `dispatchStatus = Squashing` (`iew.cc:736`). There is no intermediate control-block hop in gem5. This is a cross-block conflict requiring main-agent arbitration (the fix touches the IEWControl spec, not Dispatch).

**Decision summary:** 12 issues are purely internal to the Dispatch spec (propose concrete fixes below). 1 issue (the ic_squash/bc_iew_squash conflict) is a cross-block conflict flagged for main-agent arbitration. No issue requires re-litigating round-2 architectural decisions (ADR 0007 split, Dispatch ownership).

---

## Issue-by-Issue Analysis

### C1: Skid buffer pop-before-dispatch causes instruction loss — VALID (Critical, internal)

**Evidence.** gem5 `dispatchInsts` (`iew.cc:897-1098`) peeks `insts_to_dispatch.front()` at line 901 and only pops **after** confirmed success: `insts_to_dispatch.pop()` at line 1089 (normal insert) or line 926 (squashed-on-arrival skip). On stall (IQ full L942-955, LSQ full L957-974), the code calls `block(tid)` and `break`s — the stalled instruction remains at `front()`, never popped. The same peek-then-pop discipline applies whether the source queue is `skidBuffer[tid]` (Unblocking) or `insts[tid]` (Running) — the queue reference is selected at L885-887.

The Dispatch spec §3.2 (lines 211-213) pops **before** calling `dispatchOne()`. If `dispatchOne` stalls, the instruction is removed from `skidBuffer` but never inserted into IQ/LSQ — lost. This is a true correctness bug.

**HW-friendliness.** Peek-then-pop-on-ack is the natural SRAM discipline (read head, commit/dequeue only on success). The review's proposed fix is HW-friendly.

**Decision.** Internal fix. Adopt the review's peek-first pattern.

**Proposed spec change** (§3.2, replace the Unblocking while-loop and the Running loop):
```
elif dispatchStatus[tid] == Unblocking:
    # Strict priority to skid buffer; peek-first, pop only on success
    while dis_num_inst < dispatchWidth and !skidBuffer[tid].empty:
        inst = skidBuffer[tid].front()        # peek, do NOT pop yet
        status = dispatchOne(inst, tid)        # returns OK | STALLED | SQUASHED
        if status == STALLED:
            break                              # leave inst at front; see H2
        skidBuffer[tid].pop()                  # pop only after success/squash
        dis_num_inst += 1
    for inst in insts[tid]:
        skidInsert(tid, inst)
    if skidBuffer[tid].empty and not stalled_this_cycle:
        dispatchStatus[tid] = Running
        iew_unblock[tid] = 1
else:  # Running
    for inst in insts[tid][:dispatchWidth]:
        status = dispatchOne(inst, tid)
        if status == STALLED: break            # see H3 for remaining-inst handling
```
`dispatchOne` must return a status enum (`OK`/`STALLED`/`SQUASHED`) so the caller controls pop and FSM transitions.

---

### C2: Atomic instructions not counted in `bc_dispatched_to_sq` — VALID (Critical, internal)

**Evidence.** gem5 counts **both** stores and atomics toward SQ accounting at every site:
- Skid-buffer squash walk: `iew.cc:459-461` — `if (isStore() || isAtomic()) dispatchedToSQ++`
- Squashed-on-arrival skip in `dispatchInsts`: `iew.cc:932-933` — same predicate
- `emptyRenameInsts` (drain during robSquashing): `iew.cc:803-805` — same predicate
- Normal atomic dispatch: `iew.cc:1008` — `dispatchedToSQ++` (atomic branch)
- Normal store dispatch: `iew.cc:1044` — `dispatchedToSQ++` (store branch)

Atomics are inserted into the SQ via `ldstQueue.insertStore(inst)` (`iew.cc:995`) and must be counted so Rename's `storesInProgress` does not underflow. The Dispatch spec §3.1 (lines 154-155, 191) only checks `inst.IsStore`, omitting `IsAtomic`.

**Note on IsStoreConditional.** In gem5, store-conditionals are a subset of stores (`isStore()` is true for SC), so the `isStore() || isAtomic()` predicate covers SC via `isStore()`. The review's suggestion to add `IsStoreConditional` explicitly is only needed if the CL flags make `IsStore` and `IsStoreConditional` independent. The spec's routing table (§3.1 line 144) treats SC under the store/atomic row, implying `IsStore` is true for SC. To be safe and match gem5 exactly, the counter predicate should mirror gem5: `IsStore || IsAtomic`.

**Decision.** Internal fix.

**Proposed spec change** (§3.1 pseudo-code, both the squashed path L154-155 and the normal path L191):
```
# squashed path
if inst.IsLoad:  bc_dispatched_to_lq[tid]++
if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++

# normal path (after successful insert)
if inst.IsLoad:  bc_dispatched_to_lq[tid]++
if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++
```
Apply the same predicate at the `emptyRenameInsts` pseudo-code added in M3 and the skid-squash counting added in M2, so all four sites are consistent with `iew.cc:459-461, 803-805, 932-933, 1008, 1044`.

---

### H1: Missing `src_ready[]` port on Dispatch→IQ interface — VALID (High, internal)

**Evidence.** IQ §3.1 defines `insert | inst: DynInst, src_ready[]: bool[MaxSrcRegs]` — `src_ready[]` is an **explicit separate argument**, required to initialize the IQ's per-source ready bits and the shadow scoreboard (IQ §3.10 `iqii_src_ready`). The data is available on the DynInst as `readySrcIdx[]` (O3_Execution_Spec §2.1 line 116), but the IQ method signature requires it as a separate arg.

The Dispatch spec §1.2 signal table lists `iq_insert_valid[]`, `iq_insert_inst[]`, `iq_insert_qualifier[]`, `iq_insert_size` — but no `iq_insert_src_ready`. The §3.1 pseudo-code sets `iq_insert_inst = inst` but never extracts/passes `src_ready`.

**Decision.** Internal fix. Add the port and wire it in the pseudo-code.

**Proposed spec change** (§1.2 table — add row):
```
| `iq_insert_src_ready[MaxWidth][MaxSrcRegs]` | MaxWidth × MaxSrcRegs | Dispatch → IQ | Per-slot per-source initial readiness (from DynInst.readySrcIdx[]). Drives IQ shadow scoreboard init at insert. |
```
(§3.1 pseudo-code — in the IQ insert block, after `iq_insert_inst = inst`):
```
iq_insert_src_ready[slot] = inst.readySrcIdx[]   # explicit per-source readiness
```

---

### H2: Missing Unblocking→Blocked transition when stall recurs during skid drain — VALID (High, internal)

**Evidence.** During `Unblocking`, gem5's `dispatchInsts` can hit a stall mid-drain and call `block(tid)` (`iew.cc:946` IQ full, `iew.cc:965` LSQ full). `block(tid)` (`iew.cc:522-538`):
1. Sets `dispatchStatus[tid] = Blocked` (L537).
2. Calls `skidInsert(tid)` (L535) — but during Unblocking the source queue IS the skid buffer, so the stalled instruction stays at `front()` (peek discipline), and remaining skid entries are preserved.
3. Critically, the stall site **explicitly deasserts** `toRename->iewUnblock[tid] = false` (`iew.cc:951, 970`) to prevent prematurely releasing Rename.

After `dispatchInsts` returns, `dispatch()` (`iew.cc:860-877`) still calls `unblock(tid)`, but `unblock` (`iew.cc:540-554`) only asserts `iewUnblock=true` and transitions to `Running` if `skidBuffer[tid].empty()` — and since the stalled instruction remains at `front()`, skid is non-empty, so `unblock` is a no-op. The net effect: Unblocking → Blocked on stall recurrence, with `iewUnblock` held false.

The Dispatch spec §3.2 Unblocking path falls through unconditionally to `if skidBuffer[tid].empty: → Running + iew_unblock`. With the C1 peek-fix, a mid-drain stall leaves the inst at front (skid non-empty), so the empty check naturally prevents the false `iew_unblock` — but the spec does not (a) transition to `Blocked`, nor (b) explicitly deassert `iew_unblock`. The FSM table (§6.1 line 399) also omits the Unblocking→Blocked edge.

**HW-friendliness.** gem5's explicit `iewUnblock = false` override is a belt-and-suspenders guard against combinational glitches where `iew_unblock` was speculatively asserted earlier in the cycle. This is HW-friendly (explicit deassertion is safer than relying on the empty check).

**Decision.** Internal fix. Add the transition, the explicit deassert, and the FSM edge.

**Proposed spec change:**
1. §3.2 Unblocking loop (with C1 peek-fix): on `STALLED`, set `dispatchStatus[tid] = Blocked`, deassert `iew_unblock[tid] = 0`, and skip the empty-check fallthrough.
2. §6.1 FSM table — add row: `Unblocking | stall recurs mid-drain | dispatchStatus = Blocked; iew_unblock deasserted | Stall clears → Unblocking`.
3. §6.1 FSM diagram — add edge Unblocking → Blocked labeled "stall recurs".

---

### H3: Running-state bandwidth-exceeded stall not shown — VALID (High, internal)

**Evidence.** gem5 `dispatchInsts` (`iew.cc:1100-1104`):
```cpp
if (!insts_to_dispatch.empty()) {
    DPRINTF(IEW,"Bandwidth Full. Blocking.\n");
    block(tid);
    toRename->iewUnblock[tid] = false;
}
```
After the dispatch loop, if instructions remain (incoming rename count > `dispatchWidth`), `block(tid)` is called — remaining insts are pushed to skid via `skidInsert` inside `block()`, and `iewUnblock` is deasserted. The same `block(tid)` path handles a mid-loop stall: the stalled inst stays at `front()` of `insts[tid]`, and `block()`→`skidInsert()` moves all of `insts[tid]` (including the stalled front) to skid.

The Dispatch spec §3.2 Running path (`for inst in insts[tid][:dispatchWidth]: dispatchOne(...)`) silently drops instructions beyond `dispatchWidth` and does not handle mid-loop stall (remaining insts lost).

**Decision.** Internal fix.

**Proposed spec change** (§3.2 Running path):
```
else:  # Running
    for inst in insts[tid][:dispatchWidth]:
        status = dispatchOne(inst, tid)
        if status == STALLED:
            break
    # Any remaining insts (bandwidth-exceeded OR stall mid-loop) → skid + block
    if not insts[tid].all_consumed():   # insts remain after the loop
        for inst in remaining_insts[tid]:
            skidInsert(tid, inst)
        dispatchStatus[tid] = Blocked
        iew_block[tid] = 1
        iew_unblock[tid] = 0
```
Note: in the Running path, `block(tid)`'s `skidInsert` moves the *entire* `insts[tid]` (per gem5 `iew.cc:535`); the spec must clarify that on stall the not-yet-dispatched prefix of `insts[tid]` (including the stalled front) is pushed to skid, not just the tail beyond `dispatchWidth`.

---

### H4: Interface protocol mismatch — flat signals vs CalleeIfcCL methods — VALID (High, internal, documentation)

**Evidence.** IQ §3.1 specifies `CalleeIfcCL` methods (`insert`, `insertNonSpec`, `insertBarrier`, `recordProducer`) with per-slot `insert.rdy()` enabling partial accept ("insert_ack[slot] = insert.rdy() per-slot", IQ §3.1 note). LSQ §1.1 specifies `insert_load`/`insert_store` `CalleeIfcCL` methods with `rdy()` = `state_lq_count[tid] < LQSize` (single pending slot per thread).

The Dispatch spec §1.2/§1.3 present these as flat signal bundles with single-bit `iq_insert_full` and `lsq_insert_full`, which imply a global stall and obscure the per-slot ack semantics. §8 (line 447) acknowledges these are "CallerIfcCL calls to IQ/LSQ", so this is a documentation/consistency gap, not a behavioral bug — the atomicity check-before-insert (§3.1) ensures all inserts pass `rdy()` before any call, so per-slot NACKs do not occur in normal operation (matching gem5's check-before-insert at `iew.cc:942-974`).

**Decision.** Internal fix (documentation alignment). Do NOT remove `iq_insert_full` — it is a useful aggregate signal for the atomicity pre-check. Instead clarify the relationship.

**Proposed spec change** (§1.2 and §1.3 — add a note after each table):
> *"The signal tables above are a signal-level view of the `CalleeIfcCL` methods defined in IQ §3.1 / LSQ §1.1. `iq_insert_full` / `lsq_insert_full` are aggregate full flags derived from the per-slot `rdy()` guards, used for the atomicity check-before-insert (§3.1). Per-slot acceptance is reflected on `iq_insert_ack[MaxWidth]` (= `insert.rdy()` per slot, IQ §3.1). The check-before-insert guarantees all inserts pass `rdy()` before any call is made, so per-slot NACKs do not occur in normal operation (matching gem5 `iew.cc:942-974` check-before-insert)."*

---

### M1: LSQ insert interface limited to one load and one store per cycle — VALID (Medium, cross-block with LSQ, acknowledged in Dispatch)

**Evidence.** LSQ §1.1 defines `insert_load`/`insert_store` with single `pending_ins_load[tid]`/`pending_ins_store[tid]` slots — one load and one store accepted per cycle per thread. gem5 imposes no such per-cycle limit beyond `dispatchWidth`: `ldstQueue.insertLoad()`/`insertStore()` are called in the `dispatchInsts` loop (`iew.cc:1015, 995, 1026`) for every matching instruction up to `dispatchWidth`.

For `dispatchWidth=4` with 2+ loads in one cycle, the CL LSQ model would NACK the second load, forcing Dispatch to block/skid — an artificial bandwidth bottleneck not present in gem5.

**Decision.** This is primarily an LSQ spec limitation, but Dispatch must acknowledge it. Internal fix (Dispatch-side note); the LSQ-side widening is a separate LSQ spec change.

**Proposed spec change** (§1.3 — add note):
> *"**CL-baseline bandwidth limitation:** The LSQ accepts one load and one store per cycle per thread (single `pending_ins_load`/`pending_ins_store` slot, LSQ §1.1). gem5 allows up to `dispatchWidth` loads/stores per cycle (`iew.cc:1015, 995, 1026`). For workloads with multiple same-type memory ops in one rename group, Dispatch will serialize them across cycles via skid buffering. To recover full gem5 bandwidth, the LSQ pending-insert slots should be widened to `MaxWidth` (recommended future change to the LSQ spec); Dispatch's interface and FSM already support this via the check-before-insert + skid mechanism."*

---

### M2: Skid buffer squash counting contradicts one-cycle invalidate — VALID (Medium, internal)

**Evidence.** §2.2 (line 116) says *"Invalidate all entries in one cycle (clear valid bits). Popped entries still counted in bc_dispatched."* §3.3 (line 231) says *"skidBuffer[tid].clear() — invalidate all entries in one cycle."* But per-entry counting of `IsLoad`/`IsStore`/`IsAtomic` requires inspecting each entry — incompatible with a single-cycle bulk valid-bit clear.

gem5 pops entries one by one and counts each (`iew.cc:455-467`):
```cpp
while (!skidBuffer[tid].empty()) {
    if (skidBuffer[tid].front()->isLoad()) dispatchedToLQ++;
    if (skidBuffer[tid].front()->isStore() || isAtomic()) dispatchedToSQ++;
    dispatched++;
    skidBuffer[tid].pop();
}
```

**Decision.** Internal fix. The multi-cycle squash walk (option 1 in the review) is the gem5-faithful choice and matches the LSQ's multi-cycle squash (LSQ §1.3 `SquashWidth` entries/cycle).

**Proposed spec change** (§2.2 and §3.3 — replace "one-cycle invalidate" with multi-cycle walk):
> *"**Squash:** Walk skid entries over `SquashWidth` entries per cycle (matching LSQ §1.3 squash pacing). For each invalidated entry, increment `bc_dispatched[_to_lq/_to_sq]` based on `IsLoad`/(`IsStore`||`IsAtomic`) — matching gem5 `iew.cc:455-467`. This preserves Rename counter consistency."*

§3.3 pseudo-code:
```
onSquash(tid):
    # Multi-cycle walk: invalidate SquashWidth entries per cycle, count each
    walked = 0
    while walked < SquashWidth and not skidBuffer[tid].empty:
        inst = skidBuffer[tid].front()
        bc_dispatched[tid]++
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++
        skidBuffer[tid].pop()       # invalidate
        walked += 1
    if skidBuffer[tid].empty:
        dispatchStatus[tid] = Squashing   # @update_ff; full transition when walk done
```

---

### M3: `emptyRenameInsts()` during Squashing not shown in pseudo-code — VALID (Medium, internal)

**Evidence.** gem5 `emptyRenameInsts(tid)` (`iew.cc:793-812`) is called when `robSquashing` is held (`iew.cc:745`). It drains `insts[tid]` (incoming rename instructions) by counting each toward `dispatched`/`dispatchedToLQ`/`dispatchedToSQ` and discarding (pop, no IQ/LSQ insert, no skid push). This is Rename bandwidth accounting — squashed-on-arrival instructions still count toward the rename→commit bandwidth.

The Dispatch spec §3.3 mentions `emptyRenameInsts()` only in comments (lines 233, 352); §5.3 mentions it in the flow diagram; but the §3.3 functional pseudo-code omits it entirely.

**Decision.** Internal fix.

**Proposed spec change** (§3.3 — add Squashing-state pseudo-code):
```
# While bc_iew_rob_squashing[tid] held (Squashing state maintained):
elif dispatchStatus[tid] == Squashing and bc_iew_rob_squashing[tid]:
    # Drain incoming rename insts: count for bandwidth, discard (no IQ/LSQ/skid)
    for inst in insts[tid]:
        bc_dispatched[tid]++
        if inst.IsLoad:  bc_dispatched_to_lq[tid]++
        if inst.IsStore or inst.IsAtomic: bc_dispatched_to_sq[tid]++
    clear insts[tid]   # discarded, matching iew.cc:798-811
```

---

### M4: `iew_block` guard condition missing — VALID (Medium, internal)

**Evidence.** gem5 `block(tid)` (`iew.cc:527-531`) guards `iewBlock`:
```cpp
if (dispatchStatus[tid] != Blocked &&
    dispatchStatus[tid] != Unblocking) {
    toRename->iewBlock[tid] = true;
    wroteToTimeBuffer = true;
}
```
`iewBlock` is asserted only on a transition *into* Blocked from Running/Idle — not when already Blocked or Unblocking. Redundant assertions when already Blocked would cause unnecessary TimeBuffer writes and could glitch Rename's view.

The Dispatch spec §1.5 (line 76) says `iew_block` is "Asserted when `dispatchStatus[tid] == Blocked` or a stall is detected mid-dispatch" — no guard against already-Blocked/Unblocking.

**Decision.** Internal fix.

**Proposed spec change** (§1.5 `iew_block` description — add guard):
> *"Asserted only when transitioning into `Blocked` from `Running` or `Idle` (i.e., `dispatchStatus` was neither `Blocked` nor `Unblocking` this cycle), matching gem5 `iew.cc:527-531`. Not re-asserted when already `Blocked` or `Unblocking`, to prevent redundant TimeBuffer writes."*

---

### L1: NOP `recordProducer` call ownership ambiguous — PARTIALLY VALID (Low, internal)

**Evidence.** gem5 calls `instQueue.recordProducer(inst)` in the NOP branch of `dispatchInsts` (`iew.cc:1058`), unconditionally. For canonical RISC-V NOPs (`numDestRegs == 0`) it is a no-op inside `recordProducer`, but the call site is the dispatch function. The IQ spec §3.1 says `recordProducer` is "invoked by IEW on the NOP/bypass path, not by Dispatch" — a direct contradiction with the gem5 call site (which IS the dispatch path). The Dispatch spec §3.1 (line 147) says "recordProducer is a no-op since numDestRegs == 0" — implicitly not called, but does not state ownership clearly.

**Decision.** Internal fix (clarify ownership). In the CL split, `dispatchInsts` is owned by Dispatch, so Dispatch should own the `recordProducer` call for the NOP/bypass path (matching gem5's call site), even though it is a no-op for zero-dest NOPs. The IQ spec's claim ("not by Dispatch") is the deviation; that is an IQ-spec fix, but Dispatch should at minimum state its own responsibility.

**Proposed spec change** (§3.1 — replace the NOP note at line 147 and the §3.1 trailing note at line 194):
> *"NOP (`IsNop`): bypass IQ/LSQ. Dispatch calls `iq.recordProducer(inst)` (matching gem5 `iew.cc:1058`); for canonical RISC-V NOPs with `numDestRegs == 0` this is a no-op inside the IQ. Marking the NOP `issued`+`executed`+`canCommit` is driven at Rename (via `rob_insert_set_executed` / `rob_insert_set_can_commit`), not by Dispatch. Dispatch only bypasses the IQ/LSQ insert and accounts for bandwidth (`bc_dispatched++`)."*
*(Cross-reference: IQ §3.1 should be updated to say "invoked by Dispatch on the NOP/bypass path" — flagged as a consistency note for the IQ spec, not a Dispatch-blocking change.)*

---

### L2: Skid buffer port comment slightly inaccurate — VALID (Low, internal, wording)

**Evidence.** §2.2 (line 112) says *"1 write, 1 read — time-multiplexed since dispatch reads either skid or Rename, never both in the same slot."* But during `Unblocking` (§3.2 lines 211-216), dispatch pops (reads head) from skid AND `skidInsert` pushes (writes tail) new rename inputs to skid in the **same cycle**. Pop is at head, push is at tail (different addresses), so a 1R1W SRAM satisfies this without time-multiplexing; a single-port SRAM must time-multiplex head-read then tail-write.

**Decision.** Internal fix (wording).

**Proposed spec change** (§2.2 Ports row — replace):
> *"1 write port (push tail) + 1 read port (pop head). During `Unblocking`, both are exercised in the same cycle (pop head for dispatch, push tail for new Rename inputs). Since pop and push address different locations (head vs tail), a 1R1W (simple-dual-port) SRAM implements this directly; a single-port SRAM must time-multiplex (head read first, then tail write) within the cycle."*

---

### L3: Idle state entry condition underspecified — VALID (Low, internal)

**Evidence.** gem5 initializes `dispatchStatus[tid] = Running` at construction (`iew.cc:120`) and `takeOverFrom` (`iew.cc:426`-area). `Idle` is checked in `dispatch()` (`iew.cc:854-855`: `if (dispatchStatus[tid] == Running || dispatchStatus[tid] == Idle)`) and in `dispatchInsts` (`iew.cc:1106`: `if (dispatchStatus[tid] == Idle && dis_num_inst) dispatchStatus[tid] = Running`), but `Idle` is never *assigned* in normal operation — it appears to be reserved for SMT thread activation/deactivation. The spec's FSM (§6.1) includes `Idle` with entry "No instructions to dispatch and no internal activity" but no code path assigns it.

**Decision.** Internal fix. Keep `Idle` in the FSM (gem5 has the enum value and checks it) but clarify it is the initial/ inactive-thread state, not a normal-operating transition target.

**Proposed spec change** (§6.1 Idle row — clarify entry):
> *"**Idle** | Initial state for inactive SMT threads (set at thread deactivate/drain-to-empty; gem5 initializes to `Running` at reset `iew.cc:120` but retains `Idle` for SMT thread management). Not entered during normal operation from `Running`/`Blocked`/`Unblocking`/`Squashing`. | No dispatch; wait for thread activation | Thread activated AND insts arrive → `Running` (`iew.cc:1106`)"*

---

## Cross-Block Conflicts

### Conflict 1: `ic_squash` (IEWControl §1.3) vs `bc_iew_squash` (Dispatch §1.4/§1.5) — which signal drives Dispatch's skid clear + `Squashing` entry?

**Status:** Independent verification complete. **FLAGGED FOR MAIN-AGENT ARBITRATION** (the resolution edits the IEWControl spec, not Dispatch).

**The disagreement.**
- **IEWControl spec §1.3** lists `ic_squash[MaxThreads]` as the combinational broadcast to all sub-blocks and states: *"Dispatch clears skid + enters `Squashing`"* is driven by `ic_squash`.
- **Dispatch spec §1.4** states `ic_squash` is consumed "for sub-block synchronization" but explicitly defers the time-critical skid clear + `Squashing` transition to `bc_iew_squash` (§1.5, §3.3, §6.1): *"the time-critical skid-buffer clear and FSM `Squashing` transition are driven by `bc_iew_squash` (§1.5) to preserve original IEW dispatch timing."*

**gem5 C++ evidence (decisive).**
- `iew.cc:727-738` — `checkSignalsAndUpdate`:
  ```cpp
  if (fromCommit->commitInfo[tid].squash) {
      squash(tid);
      ...
      dispatchStatus[tid] = Squashing;
      return;
  }
  ```
  `fromCommit->commitInfo[tid].squash` is the Commit backward-bus squash signal, registered through `commitToIEWDelay`. In the CL naming, this is `bc_iew_squash`.
- `iew.cc:437-470` — `squash(tid)` clears the skid buffer (pop-and-count loop L455-467) and calls `emptyRenameInsts(tid)` (L469). This is the skid clear + counting.
- There is **no** intermediate control-block hop in gem5: `IEW::squash` reads `fromCommit` directly. gem5's monolithic IEW has no `ic_squash` equivalent — `ic_squash` is a NEW signal introduced by ADR 0007's control/datapath split.

**My independent conclusion: the Dispatch spec is gem5-faithful; the IEWControl spec deviates.**

The Dispatch spec's choice to drive skid clear from `bc_iew_squash` directly matches `iew.cc:727-738` exactly — same signal source (Commit backward bus), same effect (skid clear + `Squashing`). The IEWControl spec's claim that `ic_squash` drives Dispatch's skid clear has no gem5 precedent: `ic_squash` did not exist in gem5, and routing the skid clear through a new intermediate signal would either (a) add a combinational hop (`bc_iew_squash` → IEW Control → `ic_squash` → Dispatch) on the time-critical skid-clear path, or (b) add a cycle of latency if `ic_squash` is registered.

**HW-implementation friendliness.**
- **Dispatch approach (direct `bc_iew_squash`):** Shorter critical path — registered `bc_iew_squash` → Dispatch skid-clear combinational decode. The skid clear is time-critical (must invalidate before any new dispatch). One fewer level of combinational logic. This is more HW-friendly.
- **IEWControl approach (`ic_squash`):** Centralizes squash fanout in IEW Control (architecturally cleaner for the control-plane separation goal of ADR 0007), but adds IEW Control to the skid-clear critical path. If `ic_squash` is combinational off `bc_iew_squash`, the path lengthens; if registered, the skid clear is delayed a cycle relative to gem5.

**On the deviation question (is the IEWControl deviation a sensible HW adaptation?).** Centralizing squash broadcast in a control block is a reasonable HW pattern *for non-time-critical consumers* (IQ, LSQ, FUPool, ReadOperand, WriteBack — their squash responses are multi-cycle invalidate walks or filter checks, not single-cycle skid clears). But Dispatch's skid clear is a single-cycle, time-critical operation tied 1:1 to the Commit backward-bus pulse. Forcing it through IEW Control gains no HW benefit and costs critical-path depth. Therefore the IEWControl deviation is **not** a sensible HW adaptation for the Dispatch skid-clear specifically.

**Related observation (IEWControl-internal, not blocking Dispatch).** The IEWControl spec uses `ic_squash[MaxThreads]` for **two different signals**: §1.1 lists `ic_squash` as part of the `iew_to_commit` bundle (IEW Control → Commit, registered), and §1.3 lists `ic_squash` as the combinational broadcast to sub-blocks. This naming collision should be resolved in the IEWControl spec (e.g., rename the §1.1 output to `tc_squash` or `iew_to_commit_squash`), but it is not a Dispatch-spec concern.

**Recommended resolution (for main-agent arbitration).**
1. **Dispatch spec stays as-is** (gem5-faithful): `bc_iew_squash` drives skid clear + `Squashing` entry; `ic_squash` is consumed only for non-time-critical sub-block synchronization.
2. **IEWControl spec §1.3 must be updated**: change the `ic_squash` row's consumer description to remove "Dispatch clears skid + enters `Squashing`" and instead state that `ic_squash` coordinates the *non-time-critical* squash responses of IQ/LSQ/FUPool/ReadOperand/WriteBack; Dispatch's time-critical skid clear is driven directly by `bc_iew_squash` (cross-reference Dispatch §1.5).
3. Resolve the `ic_squash` naming collision in IEWControl §1.1 vs §1.3.

This mirrors the IEW review response's conclusion. I concur with it after independent verification.

---

## Summary Table

| Issue | Severity | Validity | gem5 Evidence | Decision | Action |
|-------|----------|----------|---------------|----------|--------|
| C1 | Critical | VALID | `iew.cc:901` peek, `1089`/`926` pop-after, `break` on stall | Internal | Fix §3.2: peek-first, pop-on-success, return status enum |
| C2 | Critical | VALID | `iew.cc:459-461, 803-805, 932-933, 1008, 1044` (`isStore\|\|isAtomic`) | Internal | Fix §3.1: add `or inst.IsAtomic` at all 4 counter sites |
| H1 | High | VALID | IQ §3.1 `insert(inst, src_ready[])`; O3_Exec §2.1 `readySrcIdx[]` | Internal | Add `iq_insert_src_ready[MaxWidth][MaxSrcRegs]` to §1.2 + wire in §3.1 |
| H2 | High | VALID | `iew.cc:946,965` block mid-drain; `951,970` iewUnblock=false; FSM lacks edge | Internal | Add Unblocking→Blocked transition + explicit `iew_unblock=0` + FSM edge |
| H3 | High | VALID | `iew.cc:1100-1104` bandwidth-exceeded block | Internal | Rewrite Running path: skid+block on remaining/stall |
| H4 | High | VALID | IQ §3.1 CalleeIfcCL + per-slot rdy; LSQ §1.1 CalleeIfcCL | Internal (docs) | Add note: signal tables = signal-level view of CalleeIfcCL methods |
| M1 | Medium | VALID | LSQ §1.1 single pending slot; gem5 loops to `dispatchWidth` | Internal (ack) | Add CL-bandwidth-limitation note in §1.3 |
| M2 | Medium | VALID | `iew.cc:455-467` pop-and-count loop (not bulk clear) | Internal | Replace one-cycle clear with `SquashWidth`-paced walk + per-entry count |
| M3 | Medium | VALID | `iew.cc:793-812` emptyRenameInsts counts+discards | Internal | Add Squashing-state pseudo-code in §3.3 |
| M4 | Medium | VALID | `iew.cc:527-531` guard `!Blocked && !Unblocking` | Internal | Add guard to §1.5 `iew_block` description |
| L1 | Low | PARTIALLY VALID | `iew.cc:1058` recordProducer in NOP path (dispatch site) | Internal (clarify) | State Dispatch owns `recordProducer` call; flag IQ §3.1 inconsistency |
| L2 | Low | VALID | Unblocking pops head + pushes tail same cycle | Internal (wording) | Rewrite §2.2 Ports row: 1R1W SRAM, head/tail simultaneous |
| L3 | Low | VALID | `iew.cc:120` init to Running; Idle never assigned in normal op | Internal | Clarify §6.1 Idle = inactive-SMT-thread state |
| Cross-block (ic_squash vs bc_iew_squash) | — | Dispatch VALID / IEWControl deviates | `iew.cc:727-738` `fromCommit->commitInfo[tid].squash` drives `squash(tid)`+skid clear | **FLAG for main-agent arbitration** | Keep Dispatch as-is; update IEWControl §1.3 + resolve `ic_squash` naming collision in §1.1/§1.3 |

**Net:** 12 internal fixes to the Dispatch spec (C1, C2, H1–H4, M1–M4, L1–L3). 1 cross-block conflict flagged for main-agent arbitration (IEWControl §1.3 must be updated to match Dispatch's gem5-faithful `bc_iew_squash`-direct skid-clear). No round-2 architectural decision (ADR 0007, Dispatch ownership, signal set) is re-litigated.

# IQ CL Spec — Round 3 Review Response

> **Response to:** `docs/reviews/o3e_3/IQ_review.md` (round-3 review of the IQ CL block spec)
> **CL spec under review:** `docs/block_spec_cl/IQ_Block_Spec.md` (1127 lines, round-2 major update)
> **Evidence base:** gem5 C++ `src/cpu/o3/inst_queue.{hh,cc}`, `src/cpu/o3/fu_pool.{hh,cc}`, `src/cpu/o3/iew.cc`, `src/cpu/o3/mem_dep_unit.cc`; ADRs 0007/0008/0009; sibling CL specs `MemDepUnit_Block_Spec.md`, `WriteBack_Block_Spec.md`, `FUPool_Block_Spec.md`, `O3_Execution_Spec.md`

---

## Verdict

The round-3 review is **technically rigorous and well-evidenced**. Of the 19 distinct issues raised:

- **4 Critical** (C1–C4): all **VALID** — these are real correctness bugs that will break functional simulation if implemented as-written.
- **5 High** (H1–H5): all **VALID** (H3 partially — the defense-in-depth check is sound but the current logic is provably safe given the §6.2 phase ordering; still recommended).
- **6 Medium** (M1–M6): all **VALID** — spec-internal inconsistencies or missing clarifications.
- **9 Low/Consistency** (L1–L9): L1–L7 confirm the ADR 0008/0009/CONTEXT.md alignments are correct; L8 (takeOverFrom) and L9 (violation field extraction) are **VALID** minor gaps.
- **Conciseness**: VALID — the spec carries excessive review-annotation noise.

**Two cross-block conflicts** require main-agent arbitration:

1. **H1** — IQ↔MemDepUnit interface: IQ passes `DynInst`, MDU spec requires explicit field bundles. **MDU spec is more HW-friendly**; IQ spec must conform.
2. **C3** — `wbOutstanding` leak fix requires extending the WriteBack→IQ `wb_wake_seqnum` interface with a `decr_wb_outstanding` (or `is_multi_cycle`) bit. This is a cross-block interface change (WriteBack + IQ).

**M1** (parent spec `O3_Execution_Spec.md` §2.2 regScoreboard init contradiction) is a parent-spec bug to be fixed outside the IQ spec.

The round-2 architectural decisions (5 separated clusters, cross-queue age arbiter, removed `claimed[]`, seqnum-keyed `wb_wake_seqnum`, regScoreboard init to 0, Critical C3 op_latency==1 gating) are **all correct and preserved** — no re-litigation. The bugs are in the *implementation details* of those decisions, not the architecture.

---

## Issue-by-Issue Analysis

### C1 — Cross-queue arbiter `cluster_skip` over-skips entire clusters

**Validity: VALID**

**C++ evidence:** `inst_queue.cc:875` initializes `ListOrderIt order_it = listOrder.begin();` and iterates `listOrder`, which is a list of `{queueType (op_class), oldestInst}` entries — i.e., **per-op-class**, not per-cluster. At `inst_queue.cc:1010-1013`, when `idx == FUPool::NoFreeFU` (FU busy), the code does **only** `++order_it;` — it advances to the next listOrder entry (which may be a different op-class in the same conceptual cluster), and does **not** skip any other op-classes. The outer `while` loop at line 878 continues with the updated iterator.

**Deviation analysis:** The CL spec's `cluster_skip[c] = True` on `resp.busy` (§4.4 line 295) skips **all** op-classes in cluster `c` for the rest of the cycle. This is a functional regression vs gem5: in a cluster with multiple op-classes (e.g., IntIQ with IntAlu/IntMult/IntDiv), if IntAlu FUs are busy but IntDiv is free, the CL arbiter would miss the IntDiv opportunity. This is NOT a HW-implementation adaptation — it is a bug introduced when translating gem5's per-op-class `listOrder` into a per-cluster arbiter.

**HW-friendliness:** The fix (per-(cluster, op-class) skip mask) is more HW-friendly than the current per-cluster mask because it preserves issue bandwidth. The 5-way age compare becomes a `sum_c(Num_OpClasses_In_Cluster[c])`-way age compare (e.g., 5+6+5+N+2 ≈ 18-20 candidates), still manageable with a comparator tree of depth `log2(20)` ≈ 5.

**Decision:** Purely internal → propose fix.

**Proposed spec change (§4.4 algorithm):**

Replace the `cluster_skip` mask and the `cluster_fupool[c_win].pop_oldest(...)` calls. Restructure to iterate per-(cluster, op-class) candidates:

```python
def cross_queue_arbitrate():
    selected = []
    # Per-(cluster, op_class) skip mask: True = no free FU this cycle, do not revisit
    oc_skip = [[False]*Num_OpClasses_In_Cluster[c] for c in 0..4]
    # Per-(cluster, op_class) local peek pointer (combinational; advances within the loop)
    peek_idx = [[0]*Num_OpClasses_In_Cluster[c] for c in 0..4]   # index into readyInsts[c][oc]
    while len(selected) < IssueWidth:
        candidates = []
        for c in 0..4:
            for oc in op_classes_of(c):
                if oc_skip[c][oc]: continue
                if state_squashInProg[c][head_tid(c, oc)]: continue   # per-thread (see M4)
                head = peek_cluster_oc_oldest(c, oc, peek_idx[c][oc])  # {seqnum, inst} or None
                if head is None: oc_skip[c][oc] = True; continue
                candidates.append((c, oc, head))
        if not candidates: break
        # Global age compare across ALL non-skipped (cluster, op_class) candidates
        c_win, oc_win, head_win = min(candidates, key=lambda x: x[2].seqnum)
        resp = cluster_fupool[c_win].getUnit(head_win.inst.op_class)
        if resp.no_capable:
            selected.append((c_win, oc_win, head_win, fu_idx=-1, op_latency=1,
                             pipelined=False, no_capable=True))
            peek_idx[c_win][oc_win] += 1     # advance local peek; state pop deferred to @update_ff
        elif resp.busy:
            oc_skip[c_win][oc_win] = True    # skip ONLY this (cluster, op_class)
            continue
        else:
            selected.append((c_win, oc_win, head_win, resp.fu_idx, resp.op_latency,
                             resp.pipelined, no_capable=False))
            peek_idx[c_win][oc_win] += 1
    return selected
```

Note: `head_tid(c, oc)` returns the tid of the peeked head; needed for the M4 fix. `peek_cluster_oc_oldest` reads `state_readyInsts[c][oc]` at the local peek index without mutating state.

---

### C2 — `cluster_fupool[c_win].pop_oldest(head_win.op_class)` calls FUPool for a ready-queue operation

**Validity: VALID**

**C++ evidence:** `fu_pool.hh` declares only `getUnit` (line 178) and `freeUnitNextCycle` (line 181) as the IQ-facing methods — there is **no `pop_oldest`** on FUPool. The C++ `scheduleReadyInsts()` pops the **ready queue** `readyInsts[op_class].pop()` at `inst_queue.cc:980`, not the FUPool. The FUPool's `FUPool_Block_Spec.md` §1.4-1.5 confirms: only `getUnit`, `freeFU`/`freeUnitNextCycle`, `squash` are exposed — no `pop_oldest`.

**Deviation analysis:** This is a pseudocode type error and a layering violation. The `@update_once` `cross_queue_arbitrate()` must not mutate `state_*`; the actual ready-queue pop is correctly deferred to `up_commit_issue()` (§5.5 lines 681, 673) via `pending_issue[]`. The `pop_oldest` call on the FUPool in the combinational arbiter is both a wrong-object call and an illegal state mutation.

**Decision:** Purely internal → propose fix (folded into the C1 restructure above).

**Proposed spec change:** Remove the `cluster_fupool[c_win].pop_oldest(head_win.op_class)` calls at §4.4 lines 293 and 299. Replace with a local combinational `peek_idx[c][oc]` advance (see C1 fix). The state pop remains in `up_commit_issue()` at §5.5 line 681 (`state_readyInsts[c][d.op_class].pop_oldest()`), which is correct.

---

### C3 — `wbOutstanding` leaks for squashed multi-cycle instructions completing after squash

**Validity: VALID**

**C++ evidence:** `processFUCompletion()` at `inst_queue.cc:822-843`:
- Line 830: `--wbOutstanding;` is **unconditional** — no squash check.
- Line 842: `instsToExecute.push_back(inst);` is also unconditional.
- This function is only called for multi-cycle ops (the `FUCompletion` event is scheduled at `inst_queue.cc:959-963` only inside the `op_latency != 1` branch at line 954). So in C++, `--wbOutstanding` is reached for every multi-cycle completion, squashed or not.

**Spec contradiction:** The IQ spec §5.4 lines 543-544 do `if not entry.valid: pending_wake_valid[w] = False; continue` — which skips the `state_wbOutstanding -= 1` at line 591. The §5.6 prose at line 707 explicitly says "still decrement wbOutstanding (the FU was real and completed)", but the pseudocode does NOT implement this. The prose is correct vs C++; the pseudocode is buggy.

**Impact:** `wbOutstanding` will never return to 0 after a multi-cycle instruction is squashed while in flight, permanently breaking drain detection (§8.3). This is a critical functional bug.

**Why the simple fix doesn't work:** The IQ cannot unconditionally decrement `state_wbOutstanding` for every `wb_wake_seqnum`, because:
- `state_wbOutstanding += 1` happens ONLY for multi-cycle ops (§5.5 line 691, in the `else` branch of `if d.op_latency == 1`).
- Per ADR 0009, WriteBack sends `wb_wake_seqnum` for **all** completing ops (single-cycle and multi-cycle). Verified at `WriteBack_Block_Spec.md` §1.7 lines 102-111 and §3 line 280-281: the Phase C processing emits `wb_wake_seqnum` for every completing instruction.
- If the IQ decremented unconditionally, single-cycle ops would cause underflow.

The IQ's seqnum CAM (§4.8) stores only `{cluster_id, cluster_iq_idx}` — not `op_latency`. And once squash clears the CAM entry (§5.10 line 815), `cluster_iq_idx` is unrecoverable from the wakeup, so the IQ cannot look up the entry's `op_latency` post-squash.

**Decision:** Cross-block conflict → flag for main-agent arbitration. The fix requires extending the WriteBack→IQ interface.

**Proposed spec change:**

1. **WriteBack_Block_Spec.md §1.7** — extend the `wb_wake_seqnum` CallerIfcCL payload to include a `decr_wb_outstanding` bit:
   ```
   wb_wake_seqnum_valid[WritebackWidth]        : WritebackWidth
   wb_wake_seqnum[WritebackWidth]              : SeqNumWidth
   wb_wake_decr_wb_outstanding[WritebackWidth] : WritebackWidth   # NEW: 1 if this completion is for a multi-cycle op (op_latency > 1)
   ```
   WriteBack already knows `op_latency` from its in-flight table (populated at `ro_inst_issued`); setting the bit is a 1-bit compare `op_latency > 1`.

2. **IQ_Block_Spec.md §3.2** — extend the `wakeDependents` CalleeIfcCL to accept the bit:
   ```
   wakeDependents(completed_seqnum: SeqNumWidth, decr_wb_outstanding: 1)
   ```
   Buffer into `pending_wake[]` with the bit carried alongside `pending_wake_seqnum[w]`.

3. **IQ_Block_Spec.md §5.4** — restructure the wakeup apply:
   ```python
   for w in 0..WritebackWidth-1:
       if not pending_wake_valid[w]: continue
       sn = pending_wake_seqnum[w]
       decr = pending_wake_decr_wb_outstanding[w]    # NEW
       entry = state_seqnum_cam[sn]
       if not entry.valid:
           # stale wakeup (squashed/committed). STILL decrement wbOutstanding if multi-cycle
           # (C3 fix: matches C++ inst_queue.cc:830 unconditional --wbOutstanding)
           if decr: state_wbOutstanding -= 1
           pending_wake_valid[w] = False; continue
       c = entry.cluster; iq_idx = entry.cluster_iq_idx
       inst = state_iq_entry[c][iq_idx].inst
       if inst.squashed:                          # H3 defense-in-depth
           if decr: state_wbOutstanding -= 1
           pending_wake_valid[w] = False; continue
       # ... (rest of consumer-chain walk, mem/barrier side-effects) ...
       if decr:
           state_instsToExecute.push(inst)        # multi-cycle drain-track
           state_wbOutstanding -= 1
       pending_wake_valid[w] = False
   ```
   This makes the decrement unconditional on `decr` (matching C++ line 830), regardless of CAM validity or squash state. Single-cycle ops (`decr == 0`) skip the decrement and the `instsToExecute` push (they were already pushed at issue per Critical C3 fix §5.5 line 689).

---

### C4 — IQ entries are never freed (resource leak in CL model)

**Validity: VALID**

**C++ evidence:** `inst_queue.cc:1058-1071` (`commit`): pops `instList[tid].pop_front()` — in C++, `DynInstPtr` is reference-counted; popping decrements the ref and the DynInst is freed when the last ref drops. gem5 C++ has **no explicit IQ entry free-list** because it doesn't use a fixed-slot SRAM model. The CL spec, however, explicitly uses a fixed-slot SRAM with a free-list (§5.2 line 434: `iq_idx = alloc_cluster_iq_entry(c)` from a free list; §4.9 line 382: `state_clusterFreeEntries[cluster]`).

**Spec gap verification:**
- §5.9 commit (lines 754-763): pops `state_instList[c][tid]` and `state_instsToExecute`, but does NOT: set `state_iq_entry[c][iq_idx].valid = 0`, push `iq_idx` to the cluster free list, increment `state_clusterFreeEntries[c]` / `state_freeEntries`, or clear `state_seqnum_cam[sn]`.
- §5.10 squash (lines 815-817): clears `state_seqnum_cam[inst.seqNum].valid = 0` and marks `inst.squashed = 1; inst.inIQ = 0`, but does NOT free the IQ entry slot or update free-entry counters.
- §5.5 issue commit (lines 677-680): sets `issued = 1`, `fu_idx`, and `inIQ = 0` for non-mem, but does NOT free the entry.

**Impact:** The IQ will fill up and never accept new instructions after `IQSize` inserts. This is a critical functional bug.

**Deviation analysis:** This is an adaptation to hardware implementation (fixed-slot SRAM vs refcounted pointers). The adaptation is necessary and correct in principle, but the spec forgot to add the recycling path. The fix is internal.

**Decision:** Purely internal → propose fix.

**Proposed spec change:**

**§5.9 commit (lines 754-763)** — add entry recycling. The recycling condition is `inst.inIQ == 0` (non-mem already issued; mem already completed via `wakeDependents`):

```python
def up_apply_commit():
    if pending_commit_valid:
        for c in 0..4:
            while state_instList[c][pending_commit.tid] and front.seqNum <= pending_commit.seqnum:
                inst = state_instList[c][pending_commit.tid].popleft()
                # Recycle IQ entry slot if it's no longer needed by the scheduler.
                # Non-mem: inIQ cleared at issue (§5.5). Mem: inIQ cleared at wb_wake_seqnum (§5.4).
                # By commit time, inIQ == 0 for all correct-path insts → safe to recycle.
                if not inst.inIQ:
                    iq_idx = state_seqnum_cam[inst.seqNum].cluster_iq_idx   # recover before clear
                    state_iq_entry[c][iq_idx].valid = 0
                    state_cluster_free_list[c].push(iq_idx)
                    state_clusterFreeEntries[c] += 1
                    state_freeEntries += 1
                    state_count[c][pending_commit.tid] -= 1
                state_seqnum_cam[inst.seqNum].valid = 0
        state_instsToExecute = [i for i in state_instsToExecute if i.seqNum > pending_commit.seqnum]
        pending_commit_valid = False
```

**§5.10 squash (lines 815-817)** — add entry recycling for squashed instructions (after dep graph cleanup, before `state_instList.erase`):

```python
                # All paths: free IQ entry slot, clear seqnum CAM, recycle
                iq_idx = state_seqnum_cam[inst.seqNum].cluster_iq_idx
                state_iq_entry[c][iq_idx].valid = 0
                state_cluster_free_list[c].push(iq_idx)
                state_clusterFreeEntries[c] += 1
                state_freeEntries += 1
                state_count[c][pending_squash.tid] -= 1
                state_seqnum_cam[inst.seqNum].valid = 0
                inst.squashed = 1; inst.issued = 1; inst.can_commit = 1; inst.inIQ = 0
```

Note: squash must free entries for **all** squashed instructions (issued or not), because the squash walk removes them from the IQ entirely. This differs from the commit path, which only recycles entries that have left the scheduler (`inIQ == 0`).

---

### H1 — IQ ↔ MemDepUnit interface mismatch: DynInst vs explicit field bundles

**Validity: VALID**

**Evidence:** `MemDepUnit_Block_Spec.md` §1.1 (lines 16-37) defines every `CalleeIfcCL` method with explicit decomposed field arguments:
- `insert`: `seqnum, tid, is_load, pc, is_read_barrier, is_write_barrier, is_htm_cmd, ready_to_issue`
- `insertNonSpec`: same as `insert`
- `insertBarrier`: `seqnum, tid, is_read_barrier, is_write_barrier, is_htm_cmd`
- `regsReady`: `seqnum`
- `nonSpecInstReady`: `seqnum`
- `issue`: `seqnum, is_store`
- `completeInst`: `seqnum, tid, is_store, is_atomic, is_read_barrier, is_write_barrier, is_htm_cmd`
- `violation`: `store_seqnum, store_pc, load_seqnum, load_pc`
- `reschedule`: `seqnum`
- `replay`: (none)

The IQ spec instead passes `DynInst` / `inst` objects at every callsite: §5.2 lines 450, 459, 461; §5.4 lines 549, 614; §5.5 line 658; §5.7 line 727; §5.8 line 739; §3.6 line 161.

**HW-friendliness comparison:** The MDU spec's explicit-field style is **more HW-friendly** — it matches CL/RTL interface discipline (width-typed fields, no opaque object passing). The IQ spec's `DynInst` passing is a C++-ism (gem5 passes `DynInstPtr` end-to-end). The MDU spec explicitly states (§1 line 14): "All interfaces below are per-instance (per-thread)" with explicit fields. The MDU spec is the authoritative CL/HW-faithful style.

**Decision:** Cross-block conflict → flag for main-agent arbitration. The MDU spec's approach wins on HW-friendliness; the IQ spec must conform.

**Proposed spec change:** Update all IQ→MDU callsites to extract fields from `inst` and pass explicit bundles. Specific changes:

| Location | Current | Fixed |
|----------|---------|-------|
| §5.2 L450 | `memDepUnit[e.inst.tid].insert(e.inst)` | `memDepUnit[e.inst.tid].insert(e.inst.seqNum, e.inst.tid, e.inst.isLoad, e.inst.pc, e.inst.isReadBarrier, e.inst.isWriteBarrier, e.inst.isHtmCmd, all(e.src_ready[]))` |
| §5.2 L459 | `memDepUnit[e.inst.tid].insertNonSpec(e.inst)` | `memDepUnit[e.inst.tid].insertNonSpec(e.inst.seqNum, e.inst.tid, e.inst.isLoad, e.inst.pc, e.inst.isReadBarrier, e.inst.isWriteBarrier, e.inst.isHtmCmd, all(e.src_ready[]))` |
| §5.2 L461 | `memDepUnit[e.inst.tid].insertBarrier(e.inst)` | `memDepUnit[e.inst.tid].insertBarrier(e.inst.seqNum, e.inst.tid, e.inst.isReadBarrier, e.inst.isWriteBarrier, e.inst.isHtmCmd)` |
| §5.4 L549 | `memDepUnit[inst.tid].completeInst(inst)` | `memDepUnit[inst.tid].completeInst(inst.seqNum, inst.tid, inst.isStore, inst.isAtomic, inst.isReadBarrier, inst.isWriteBarrier, inst.isHtmCmd)` |
| §5.4 L614 | `memDepUnit[e.tid].regsReady(e.inst)` | `memDepUnit[e.tid].regsReady(e.inst.seqNum)` |
| §5.5 L658 | `memDepUnit[inst.tid].issue(inst)` | `memDepUnit[inst.tid].issue(inst.seqNum, inst.isStore)` |
| §5.7 L727 | `memDepUnit[inst.tid].nonSpecInstReady(inst)` | `memDepUnit[inst.tid].nonSpecInstReady(inst.seqNum)` |
| §5.8 L739 | `memDepUnit[inst.tid].reschedule(inst)` | `memDepUnit[inst.tid].reschedule(inst.seqNum)` |
| §3.6 L161 | `violation(store: DynInst, load: DynInst)` → forward | `violation(store.seqNum, store.pc, load.seqNum, load.pc)` → forward to `memDepUnit[tid].violation(store.seqNum, store.pc, load.seqNum, load.pc)` (also resolves L9) |

---

### H2 — `addReadyMemInst()` is referenced but never defined

**Validity: VALID**

**C++ evidence:** `inst_queue.cc:1174-1195` defines `addReadyMemInst`:
```cpp
void InstructionQueue::addReadyMemInst(const DynInstPtr &ready_inst) {
    OpClass op_class = ready_inst->opClass();
    assert(op_class < Num_OpClasses);
    readyInsts[op_class].push(ready_inst);
    if (!queueOnList[op_class]) {
        addToOrderList(op_class);
    } else if (readyInsts[op_class].top()->seqNum < (*readyIt[op_class]).oldestInst) {
        listOrder.erase(readyIt[op_class]);
        addToOrderList(op_class);
    }
}
```
This is the memory-instruction analog of the enqueue portion of `addIfReady` (lines 1562-1572). The IQ spec references `addReadyMemInst` 12 times (lines 171, 175, 602, 741, 743, 860, 867, 952, 955, 958, 961, 975) but never provides the body.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** Add a new subsection after §5.4 (or as a helper near `addIfReady`):

```markdown
### 5.4.1 `addReadyMemInst(c, iq_idx)` — Enqueue ready memory instruction

Analogous to the enqueue portion of `addIfReady` (§5.4), but for memory instructions whose
dependencies have been resolved by the MemDepUnit (via `mdu_wakeup`) or by a replay-path
drain (§5.8). Pushes the instruction into the cluster's per-op-class ready queue and updates
`state_listOrder[c]`.

```
def addReadyMemInst(c, iq_idx):
    e = state_iq_entry[c][iq_idx]
    op_class = e.op_class
    state_readyInsts[c][op_class].push_oldest(e)
    update_listOrder(c, op_class, e.seqNum)
```

This is the MemIQ-cluster analog of the non-mem enqueue in `addIfReady` (§5.4 lines 616-618).
Unlike `addIfReady`, it does NOT re-check `src_ready[]` or `can_issue` — the caller (MDU
wakeup or replay drain) has already verified readiness.
```

---

### H3 — No `inst.squashed` check in `wb_wake_seqnum` processing path

**Validity: PARTIALLY VALID**

**Analysis:** The reviewer's own analysis (after working through the §6.2 phase ordering) concludes the current logic is **provably safe**: `pending_squash` is applied before `pending_wake` in `@update_ff` (§6.2 lines 855-857), so squash clears the CAM entry before the wakeup sees it, and `entry.valid == False` correctly catches the squashed case. The reviewer still recommends the `inst.squashed` check as defense-in-depth.

**C++ evidence:** `inst_queue.cc:1091` asserts `!completed_inst->isSquashed()` at the top of `wakeDependents` — gem5 C++ does check squash (via assert). The §5.6 line 707 prose says the CL deviation checks `inst.squashed` and skips the consumer walk. The pseudocode only checks `entry.valid` (line 543), not `inst.squashed` after CAM lookup.

**Decision:** Purely internal → propose fix (defense-in-depth, low cost).

**Proposed spec change:** After §5.4 line 545 (`inst = state_iq_entry[c][iq_idx].inst`), add:
```python
        if inst.squashed:                          # H3 defense-in-depth (C++ inst_queue.cc:1091 asserts !squashed)
            # CAM entry is still valid but inst is marked squashed (e.g., squash walk in progress
            # in another part of the cluster, or a race between squash commit and wakeup buffering).
            # Skip consumer-chain walk (dest regs already cleared at squash §5.10); still handle
            # wbOutstanding per C3 fix.
            if pending_wake_decr_wb_outstanding[w]: state_wbOutstanding -= 1
            pending_wake_valid[w] = False; continue
```
This check is functionally redundant given the §6.2 phase ordering, but matches the C++ assert intent and guards against future phase-ordering changes.

---

### H4 — Cross-queue arbiter does not handle same-cluster multi-issue correctly

**Validity: VALID**

**C++ evidence:** `inst_queue.cc:980-1007` — after popping `readyInsts[op_class].pop()` at line 980, the code calls `moveToYoungerInst(order_it)` at line 983 (if the queue is non-empty), which re-inserts the op-class into `listOrder` at its new sorted position (lines 805-819). The outer `while` loop at line 878 then continues with the updated `listOrder`, naturally revisiting the same cluster's other op-classes or the same op-class's new head. Multiple issues from the same cluster in one cycle are supported.

**Deviation analysis:** The CL spec's arbiter (§4.4) uses `cluster_skip[c]` (per-cluster) and `cluster_fupool.pop_oldest` (wrong object), so after selecting from (c, op_class), the cluster is either skipped entirely (on busy) or the pop is a no-op type error. The next-oldest instruction in the same cluster is not visible to the next iteration. This is a corollary of C1+C2.

**Decision:** Purely internal → propose fix (folded into the C1 restructure).

**Proposed spec change:** The C1 restructure (per-(cluster, op-class) skip mask + local `peek_idx` advance) inherently fixes H4. After a successful selection from (c, oc), `peek_idx[c][oc] += 1` makes the next-oldest instruction in that op-class visible to the next iteration. The cluster's other op-classes are still candidates (not skipped). The global age compare across all non-skipped (c, oc) pairs naturally supports multiple issues from the same cluster in one cycle, matching gem5's `listOrder` iteration semantics.

---

### H5 — MemDepUnit internal call protocol / argument passing unclear

**Validity: VALID (minor — documentation)**

**Evidence:** IQ spec §3 line 88 states "The IQ parent has one `MemDepUnit` sub-component per thread, instantiated and connected internally (ADR 0007)." MDU spec §1 line 12 states "The MemDepUnit (MDU) is a **per-thread** block contained inside the IQ." So MDU IS an internal sub-component. The CL `CalleeIfcCL`/`CallerIfcCL` protocol is for **inter-block** communication; internal sub-components may use direct method calls.

**Decision:** Purely internal → propose fix (documentation + H1 argument fix).

**Proposed spec change:** Add a clarifying note to §3 (after line 88) and to §4.10:

```markdown
> **Internal sub-component call protocol (H5):** MemDepUnit is an internal sub-component of
> the IQ (ADR 0007), instantiated per-thread. IQ→MDU calls are **direct method invocations**
> (not inter-block `CalleeIfcCL`/`CallerIfcCL`). The MDU's methods still follow the CL
> buffering discipline (callee method buffers into `pending_*`, committed by MDU's
> `@update_ff`), but the IQ does not go through a `CallerIfcCL` port to reach the MDU.
> The MDU's `iq_wakeup` output to the IQ IS a `CallerIfcCL` port (MDU → IQ parent), buffered
> into the IQ's `pending_mdu_wake[]` (§3.3). All IQ→MDU callsites must pass explicit field
> bundles per H1.
```

---

### M1 — O3_Execution_Spec §2.2 regScoreboard init contradiction

**Validity: VALID (parent-spec issue)**

**C++ evidence:** `inst_queue.cc:503-510`:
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
This confirms: regScoreboard is initialized to **0 (all busy)**, NOT "from the main Scoreboard". The IQ spec (§4.2 line 241, §8.4 line 1072) is correct. The parent spec `O3_Execution_Spec.md` §2.2 line 133 ("Initialized from the main Scoreboard at dispatch time; updated by writeback events") is **wrong** — it contradicts C++ and the IQ spec.

**Decision:** Cross-block conflict (parent spec) → flag for main-agent arbitration. The IQ spec is correct; the parent spec must be fixed. Once the parent is fixed, the IQ spec's defensive note at lines 203 and 243 should be removed (per the reviewer's conciseness recommendation).

**Proposed spec change (parent):** `O3_Execution_Spec.md` §2.2 line 133 should read:
> "IQ-internal regScoreboard: a local shadow initialized to **0 (all busy)** at reset — NOT a mirror of the main Scoreboard. It catches the Rename→IQ-insert race window. Updated to 1 by `wakeDependents` after the consumer chain drains; reset to 0 by `addToProducers`. The `iqii_src_ready[]` bits from Rename are authoritative during warm-up."

---

### M2 — `state_wbOutstanding` multi-inc/dec atomicity within `@update_ff` not stated

**Validity: VALID (minor — clarification)**

**Analysis:** The spec uses `state_wbOutstanding += 1` (§5.5 line 691, per issued multi-cycle op) and `state_wbOutstanding -= 1` (§5.4 line 591, per completed multi-cycle op). Up to `IssueWidth` increments and up to `WritebackWidth` decrements can happen in one `@update_ff`. PyMTL3 `@update_ff` blocks execute sequentially within a single edge, so the accumulations are correct as long as processing is sequential. The spec doesn't state this explicitly.

**Decision:** Purely internal → propose fix (clarifying note).

**Proposed spec change:** Add to §4.9 (after the `state_wbOutstanding` row):
```markdown
> **Multi-inc/dec atomicity (M2):** `state_wbOutstanding` may be incremented up to `IssueWidth`
> times (in `up_commit_issue`) and decremented up to `WritebackWidth` times (in `up_apply_wakeups`)
> within a single `@update_ff` edge. PyMTL3 `@update_ff` blocks execute sequentially within one
> edge, so the `+= 1` / `-= 1` per-entry operations accumulate correctly. No special atomicity
> primitive is needed. The counter never underflows: decrements only happen for multi-cycle ops
> that were previously incremented at issue (gated by `decr_wb_outstanding` per C3 fix).
```

---

### M3 — Broadcast-wakeup scan runs per-wakeup instead of per-cycle

**Validity: VALID**

**Spec evidence:** §5.4 lines 579-586 — the broadcast-wakeup scan (`if any state_iq_entry[c][*].broadcast_wakeup_pending set: ...`) is inside the `for w in 0..WritebackWidth-1` loop (line 539). It runs up to `WritebackWidth` times per cycle, once per pending wakeup. The scan reads `state_iq_entry[c][*]` and `state_regScoreboard[c][*]`, which do not change between iterations of the `for w` loop (the only mutations within the loop are to `state_dependGraph`, `state_consumerPool`, `state_iq_entry[c][cq_idx].src_ready`, and `state_regScoreboard[c][preg]` — none of which affect `broadcast_wakeup_pending` flags of OTHER entries). So the repeated scans are redundant; only the final scan's `addIfReady` calls matter.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** Move the broadcast-wakeup scan (§5.4 lines 579-586) OUTSIDE the `for w` loop, to run ONCE per cycle per cluster after all `pending_wake[]` and `pending_mdu_wake[]` have been processed:

```python
    # --- Memory-dependency wakeups (from MemDepUnit) ---  [existing, lines 594-603]
    for m in 0..MDU_WakeupWidth-1:
        ...

    # --- Broadcast-wakeup scan (M3 fix: run ONCE per cycle per cluster, not per-wakeup) ---
    # Gated by OR-reduction of broadcast_wakeup_pending across all cluster entries.
    for c in 0..4:
        if any state_iq_entry[c][*].broadcast_wakeup_pending set:
            for ciq in 0..ClusterIQSize-1:
                if any state_iq_entry[c][ciq].broadcast_wakeup_pending:
                    for i in 0..MaxSrcRegs-1:
                        if state_iq_entry[c][ciq].broadcast_wakeup_pending[i] \
                           and state_regScoreboard[c][state_iq_entry[c][ciq].phys_src_reg[i]]:
                            state_iq_entry[c][ciq].broadcast_wakeup_pending[i] = 0
                    addIfReady(c, ciq)
```

---

### M4 — `state_squashInProg` indexed incorrectly in arbiter (missing tid)

**Validity: VALID**

**Spec evidence:** §4.9 line 385 declares `state_squashInProg[cluster][tid]` (per-cluster, per-thread). §4.4 line 281 uses `if state_squashInProg[c]: continue` — indexing with only `[c]`, not `[c][tid]`. This is a spec typo/bug. In an SMT system, if thread 0 is being squashed in cluster c, the arbiter would incorrectly skip thread 1's instructions in cluster c.

**C++ evidence:** gem5 C++ uses per-IQ (per-thread IQUnit) squash state — each thread's IQUnit has its own squash tracking. The CL model's per-cluster + per-thread declaration is correct; the arbiter's indexing is wrong.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** §4.4 line 281 (and the C1 restructure above) — index by the candidate head's tid:
```python
            if state_squashInProg[c][head.tid]: continue   # per-thread squash stall (M4 fix)
```
In the C1 restructure, this becomes `if state_squashInProg[c][head_tid(c, oc)]: continue` inside the per-(c, oc) candidate collection.

---

### M5 — Commit depGraph cleanup invariants not documented

**Validity: VALID (low-medium — documentation)**

**Analysis:** For correct-path operation, depGraph entries are cleaned up by:
- `wakeDependents` (§5.4): drains consumer chain, sets `producer_valid = 0`, `regScoreboard = 1`.
- Squash (§5.10): clears `producer_valid` for squashed dest regs, removes consumer edges via `state_dependGraph[c][src].remove(inst)`.

So by the time commit arrives, the depGraph is already clean for committed instructions. The reviewer correctly notes this is defense-in-depth, not a functional bug. The spec should document the invariant.

**Decision:** Purely internal → propose fix (documentation).

**Proposed spec change:** Add a note to §5.9 (commit):
```markdown
> **DepGraph cleanup invariant (M5):** commit assumes the per-cluster dependency graph is
> already clean for committed instructions. For correct-path operation:
> - Non-mem instructions: depGraph producer heads cleared at `wakeDependents` (§5.4) after
>   the consumer chain drained; consumer nodes freed during the chain walk.
> - Mem instructions: same, plus `inIQ = 0` set at `wakeDependents` (§5.4 line 550).
> - Squashed-then-recovered instructions: depGraph cleaned at squash (§5.10); re-dispatched
>   instructions get fresh depGraph entries.
> Commit does NOT walk the depGraph. If a faulting instruction reaches commit without going
> through `wakeDependents` (e.g., `NoCapableFU` fault), its depGraph entries are cleaned up
> at the subsequent squash. This is defense-in-depth — no functional bug for correct paths.
```

---

### M6 — `pending_nonSpec` single-slot width not justified

**Validity: VALID (minor)**

**Spec evidence:** §5.7 lines 715-716: `pending_nonSpec = {seqnum, tid}; pending_nonSpec_valid = True` — a single slot. Other pending paths use fixed-width arrays (`pending_insert[MaxWidth]`, `pending_wake[WritebackWidth]`).

**Analysis:** `scheduleNonSpec` is called by Commit when a non-speculative instruction reaches the ROB head. Commit typically releases one non-speculative instruction per cycle (the ROB head). So a single slot is likely sufficient. But the spec should justify this explicitly or widen to `CommitWidth` for safety.

**C++ evidence:** `inst_queue.cc:1032-1056` (`scheduleNonSpec`): processes one instruction per call. Commit calls it once per cycle per thread for the head non-spec instruction.

**Decision:** Purely internal → propose fix (justification + minor widening for safety).

**Proposed spec change:** §5.7 lines 715-716 — widen to `MaxThreads` slots (one per thread, since Commit can release one non-spec per thread per cycle in SMT) and add a justification:
```python
# Layer 1: CalleeIfcCL, buffers into pending_nonSpec[MaxThreads] (one per thread)
# Commit releases at most one non-speculative instruction per thread per cycle (the ROB head
# for that thread). MaxThreads slots suffice; no need for CommitWidth-width array.
pending_nonSpec[tid] = {seqnum, tid}; pending_nonSpec_valid[tid] = True

# Layer 5: @update_ff — process all valid slots
def up_apply_nonSpec():
    for tid in 0..MaxThreads-1:
        if not pending_nonSpec_valid[tid]: continue
        ...  # existing logic, parameterized by tid
        pending_nonSpec_valid[tid] = False
```

---

### L1–L7 — ADR/CONTEXT.md alignment checks

**All VALID (confirmed correct).** No spec changes needed.

- **L1** (no capability matrix): correct per ADR 0008 — per-cluster dedicated FUs obviate the matrix.
- **L2** (no `claimed[]` mask): correct per ADR 0008 — §2.4 lines 80-83, line 141, line 305 explicitly state removal.
- **L3** (MDU is IQ child): correct per ADR 0007 — §3 line 88, §4.10.
- **L4** (`wb_wake_seqnum` from WriteBack, not `fu_complete` from FUPool): correct per ADR 0009 — §3.2, §2.3, §5.6.
- **L5** (regScoreboard init to 0): correct per C++ `inst_queue.cc:503-510` and CONTEXT.md — §4.2 line 241, §8.4 line 1072. (See M1 for the parent-spec contradiction.)
- **L6** (5 clusters listed correctly): correct per ADR 0008 — §2.1 lines 36-44.
- **L7** (cross-queue age arbiter replaces `listOrder`): correct per ADR 0008 — §2.2, §4.4 (algorithm has bugs per C1/C2/H4, but architecture is correct).

---

### L8 — Missing `takeOverFrom()` / context switch method

**Validity: VALID (low severity)**

**C++ evidence:** `inst_queue.cc:574-577`:
```cpp
void InstructionQueue::takeOverFrom() {
    resetState();
}
```
`inst_queue.hh:244` declares it. The MDU spec §6.2 documents `takeOverFrom()` as a sideband reset. The IQ spec does not mention it.

**Decision:** Purely internal → propose fix (low priority — single-thread initial CL model).

**Proposed spec change:** Add to §8.4 (Reset) or a new §8.5:
```markdown
### 8.5 `takeOverFrom()` — SMT Context Switch Sideband Reset

**Sideband signal** (not a per-cycle `CalleeIfcCL` method), invoked on SMT context switch / takeover.
Equivalent to `resetState()` in C++ (`inst_queue.cc:574-577`): clears all per-cluster `state_iq_entry`,
`state_dependGraph`, `state_regScoreboard` (to 0), `state_seqnum_cam`, `state_instList`, replay lists,
`state_instsToExecute`, free-list counters, and `state_squashInProg`. Per-thread `state_count[c][tid]`
for the swapped-out thread is cleared; `state_maxEntries[c][tid]` is recomputed by the SMT policy.

The MDU's `takeOverFrom()` (MDU spec §6.2) is called separately by the IQ parent for the affected
thread. Low severity for the initial single-thread CL model; required for SMT correctness.
```

---

### L9 — `violation()` field extraction not specified

**Validity: VALID (low — folded into H1)**

**C++ evidence:** `inst_queue.hh:362` declares `void violation(const DynInstPtr &store, const DynInstPtr &faulting_load)`. `iew.cc:1334` calls `instQueue.violation(inst, violator)`. The MDU spec §1.1 `violation` expects `(store_seqnum, store_pc, load_seqnum, load_pc)`.

**Decision:** Purely internal → propose fix (folded into H1).

**Proposed spec change:** §3.6 line 161 — change the `violation` method signature and add field extraction:
```markdown
| `violation` | `store: DynInst, load: DynInst` | Extract `(store.seqNum, store.pc, load.seqNum, load.pc)` and forward to `memDepUnit[tid].violation(store.seqNum, store.pc, load.seqNum, load.pc)` to train StoreSet predictor. (H1/L9: explicit field bundle per MDU spec §1.1.) |
```

---

### Conciseness — Review annotation noise

**Validity: VALID**

**Analysis:** The spec carries extensive review-history annotations that obscure the normative text: "round-2 Cx" (lines 117, 203, 243, 272, 548, 621, 683, 699, 707, 827, etc.), "[Issue x]" tags (lines 305, 338, 340, 342, 360, 362, etc.), "R2-C2"/"R2-C3" tags (lines 117, 243), defensive parent-spec commentary (line 203), and inline historical deviation explanations.

**Decision:** Purely internal → propose cleanup (deferred to a separate editorial pass to avoid mixing substantive changes with noise removal).

**Proposed spec change:** In a separate editorial pass (NOT mixed with the C1-C4/H1-H5 fixes):
1. Move all "round-2 Cx", "[Issue x]", "R2-Cx" tags to a changelog appendix or remove.
2. Move defensive parent-spec commentary (line 203) to a review-resolution doc.
3. Consolidate "Deliberate deviations from gem5 C++" into a single §10 section (FU-free ownership line 149, fuSquash line 151, squash-check line 707, op_latency shift line 918).
4. Target ~30-40% line reduction. Keep the FSM diagrams, parameter table, and data-flow diagrams intact.

---

## Cross-Block Conflicts

### Conflict 1: IQ ↔ MemDepUnit interface (H1)

- **IQ spec:** passes `DynInst` / `inst` objects to MDU methods.
- **MDU spec §1.1:** defines explicit decomposed field bundles for all `CalleeIfcCL` methods.
- **HW-friendliness verdict:** MDU spec's explicit-field style is **more HW-friendly** (matches CL/RTL interface discipline; no opaque object passing). The MDU spec explicitly states its interfaces are "per-instance (per-thread) with explicit width-typed fields" (§1 line 14).
- **Resolution:** IQ spec must conform to MDU spec. Update all IQ→MDU callsites per the H1 fix table.
- **Arbitration needed:** None — the MDU spec is authoritative; IQ spec is the one out of compliance. But the change touches 9 callsites across §3.6, §5.2, §5.4, §5.5, §5.7, §5.8, so the main agent should confirm the field names match the MDU spec exactly before applying.

### Conflict 2: WriteBack → IQ `wb_wake_seqnum` interface extension for C3

- **Current WriteBack spec §1.7:** `wb_wake_seqnum` carries only a seqnum (lines 108-109).
- **C3 fix requirement:** WriteBack must also send a `decr_wb_outstanding` (or `is_multi_cycle`) bit so the IQ can decrement `state_wbOutstanding` for squashed multi-cycle ops whose CAM entry was cleared.
- **HW-friendliness:** Adding 1 bit per `wb_wake_seqnum` slot is trivially cheap (`WritebackWidth` bits). WriteBack already knows `op_latency` from its in-flight table.
- **Resolution:** Extend the WriteBack→IQ interface. Both specs must be updated together.
- **Arbitration needed:** Yes — this is a cross-block interface change. The main agent should confirm the WriteBack spec is updated in lockstep with the IQ spec. Proposed field: `wb_wake_decr_wb_outstanding[WritebackWidth]` (1 = this completion is for a multi-cycle op, `op_latency > 1`).

### Conflict 3 (parent spec): O3_Execution_Spec §2.2 regScoreboard init (M1)

- **Parent spec line 133:** "Initialized from the main Scoreboard at dispatch time; updated by writeback events."
- **IQ spec (correct):** init to 0 (all busy) — §4.2 line 241, §8.4 line 1072.
- **C++ evidence:** `inst_queue.cc:503-510` inits to `false` with explicit comment.
- **Resolution:** Parent spec must be fixed. IQ spec is correct.
- **Arbitration needed:** Yes — the parent spec change is outside the IQ spec's scope. The main agent should schedule a parent-spec fix. Once fixed, the IQ spec's defensive notes at lines 203 and 243 should be removed.

---

## Summary Table

| # | Sev | Issue | Validity | Decision | Cross-Block? | Proposed Fix |
|---|-----|-------|----------|----------|--------------|--------------|
| C1 | Crit | Arbiter `cluster_skip` over-skips clusters | VALID | Internal | No | Replace per-cluster skip with per-(cluster,op-class) skip + local `peek_idx` advance |
| C2 | Crit | `cluster_fupool.pop_oldest()` wrong object | VALID | Internal | No | Remove; use local `peek_idx` advance; state pop stays in `@update_ff` |
| C3 | Crit | `wbOutstanding` leak for squashed multi-cycle | VALID | **Cross-block** | **Yes (WriteBack)** | Extend `wb_wake_seqnum` with `decr_wb_outstanding` bit; decrement regardless of CAM validity |
| C4 | Crit | IQ entries never freed | VALID | Internal | No | Add recycling in commit (gated on `inIQ==0`) and squash (all squashed) paths |
| H1 | High | IQ↔MDU DynInst vs explicit fields | VALID | **Cross-block** | **Yes (MDU)** | IQ conforms to MDU spec; update 9 callsites with explicit field bundles |
| H2 | High | `addReadyMemInst()` never defined | VALID | Internal | No | Add §5.4.1 definition: push to `readyInsts[c][oc]` + `update_listOrder` |
| H3 | High | Missing `inst.squashed` check after CAM lookup | PARTIALLY VALID | Internal | No | Add defense-in-depth check (provably safe given §6.2 ordering, but matches C++ assert) |
| H4 | High | Same-cluster multi-issue revisit underspecified | VALID | Internal | No | Fixed by C1 restructure (per-(c,oc) skip + `peek_idx` advance) |
| H5 | High | MDU internal call protocol unclear | VALID | Internal | No | Document that MDU is internal sub-comp; direct method calls, not CL ports |
| M1 | Med | Parent spec regScoreboard init contradiction | VALID | **Cross-block** | **Yes (Parent)** | Fix `O3_Execution_Spec.md` §2.2 line 133 to "init to 0"; remove IQ defensive notes |
| M2 | Med | `wbOutstanding` multi-inc/dec atomicity | VALID | Internal | No | Add clarifying note to §4.9 |
| M3 | Med | Broadcast-wakeup scan per-wakeup not per-cycle | VALID | Internal | No | Move scan outside `for w` loop; run once per cycle per cluster |
| M4 | Med | `state_squashInProg` missing tid index | VALID | Internal | No | Index by `[c][head.tid]` in arbiter |
| M5 | Med | Commit depGraph cleanup invariants | VALID | Internal | No | Add documentation note to §5.9 |
| M6 | Med | `pending_nonSpec` single-slot width | VALID | Internal | No | Widen to `MaxThreads` slots + justification |
| L1 | Low | No capability matrix | VALID (correct) | — | No | No change (ADR 0008) |
| L2 | Low | No `claimed[]` mask | VALID (correct) | — | No | No change (ADR 0008) |
| L3 | Low | MDU is IQ child | VALID (correct) | — | No | No change (ADR 0007) |
| L4 | Low | `wb_wake_seqnum` from WriteBack | VALID (correct) | — | No | No change (ADR 0009) |
| L5 | Low | regScoreboard init to 0 | VALID (correct) | — | No | No change (C++ confirmed) |
| L6 | Low | 5 clusters correct | VALID (correct) | — | No | No change (ADR 0008) |
| L7 | Low | Cross-queue arbiter replaces listOrder | VALID (correct) | — | No | No change (arch correct; alg bugs per C1/C2/H4) |
| L8 | Low | Missing `takeOverFrom()` | VALID | Internal | No | Add §8.5 sideband reset doc (low priority) |
| L9 | Low | `violation()` field extraction | VALID | Internal | No | Folded into H1 fix |
| Conc. | — | Review annotation noise | VALID | Internal | No | Separate editorial pass; consolidate deviations into §10 |

**Totals:** 4 Critical (all VALID), 5 High (all VALID, H3 partial), 6 Medium (all VALID), 9 Low (7 confirmed-correct, 2 VALID minor gaps), 1 conciseness (VALID). **3 cross-block conflicts** (C3/WriteBack, H1/MDU, M1/Parent) require main-agent arbitration; the rest are purely internal to the IQ spec.

**Architectural decisions preserved (no re-litigation):** 5 separated clusters (ADR 0008), cross-queue age arbiter, removed `claimed[]`, seqnum-keyed `wb_wake_seqnum` (ADR 0009), regScoreboard init to 0 (R2-C2), Critical C3 op_latency==1 gating, shared seqnum CAM, per-cluster dependency graphs, MemIQ owns MemDepUnit. All confirmed correct at the architectural level; the bugs are in implementation details.

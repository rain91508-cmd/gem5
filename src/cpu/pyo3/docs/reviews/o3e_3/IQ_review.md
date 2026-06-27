# IQ CL Block Spec — Review Report

**Review date:** 2026-06-26
**Spec under review:** `docs/block_spec_cl/IQ_Block_Spec.md`
**Reference specs:** gem5 IQ spec, O3_Execution_Spec.md, CONTEXT.md, ADR 0008, ADR 0009, MemDepUnit CL spec, C++ `inst_queue.hh/cc`

---

## Overall Assessment

The IQ CL block spec is **substantially complete and architecturally sound** on the major ADR 0008/0009 changes: 5 separated clusters, cross-queue age arbiter, removal of `claimed[]` mask, seqnum-keyed `wb_wake_seqnum` from WriteBack, per-cluster dependency graphs, and shadow regScoreboard initialized to 0. These core design decisions are correct, consistent with CONTEXT.md and the ADRs, and represent a significant HW-friendly improvement over the unified gem5 model.

However, the spec has **several correctness bugs** (critical and high severity), **cross-block interface mismatches** with the MemDepUnit CL spec, a **missing resource-recycling path** (IQ entry freeing), and **one functional bug in the cross-queue arbiter algorithm** (`cluster_skip` over-skips; `pop_oldest` called on wrong object). It also carries a **large amount of review-resolution annotation noise** ("round-2 Cx", "Issue x", "Critical C3 fix") that obscures the normative specification.

**Verdict: Needs revision** before implementation. The structural decisions are correct; the bugs and inconsistencies must be fixed.

---

## Issues Found

### Critical Severity (functional correctness bugs)

#### C1. Cross-queue arbiter skips entire clusters when one op-class has no free FU
- **Location:** §4.4, lines 294–296 (`cross_queue_arbitrate()` algorithm)
- **Problem:** When the winning cluster's FUPool returns `busy` for the selected op-class, the algorithm sets `cluster_skip[c_win] = True` and continues. This skips the **entire cluster** for the remainder of the cycle. A cluster (e.g., IntIQ) contains multiple op-classes (IntAlu, IntMult, IntDiv) with dedicated FUs per class. If IntAlu FUs are busy but IntDiv FU is free, the algorithm will incorrectly skip the whole cluster, missing the opportunity to issue an IntDiv from the same cluster.
- **C++ reference:** gem5 iterates `listOrder` per-op-class, not per-cluster. When one op-class has no free FU, only that op-class is skipped (`continue` at `inst_queue.cc` equivalent); other op-classes (including those in the same "cluster" in the CL model) remain eligible.
- **Fix:** Replace the per-cluster `cluster_skip` mask with a per-(cluster, op-class) skip mask, or restructure the algorithm to peek each cluster's non-skipped op-classes independently. The simplest fix: don't skip the cluster on `busy`; instead, temporarily advance past that op-class head within the cluster and re-run the 5-way compare on the updated heads.

#### C2. `cluster_fupool[c_win].pop_oldest(head_win.op_class)` calls FUPool for a ready-queue operation
- **Location:** §4.4, lines 293 and 299
- **Problem:** In the combinational `@update_once` select loop, the pseudocode calls `cluster_fupool[c_win].pop_oldest(head_win.op_class)`. The FUPool does not have a `pop_oldest` method and does not own ready queues. This is a pseudocode error — the intent is to advance the cluster's peek of that op-class's ready queue (i.e., conceptually pop the head so the next-oldest is visible for subsequent iterations). However, because this code runs in `@update_once` (which must not mutate `state_*`), the state pop must be deferred to `@update_ff` via `pending_issue[]`, which is already done in `up_commit_issue()` (lines 673, 681).
- **Impact:** The `cross_queue_arbitrate()` algorithm must not mutate state. The `pop_oldest` call on the FUPool is both a type error (wrong object) and a layering violation (state mutation in combinational logic).
- **Fix:** Remove the `cluster_fupool[c_win].pop_oldest()` calls. Instead, the algorithm should maintain a local "peek pointer" array (`peek_head[cluster][op_class]`) that tracks which entry is being considered within the combinational loop. After selecting and issuing an instruction from (c, op_class), advance the local peek for that (c, op_class) to the next entry. The actual state pop happens in `up_commit_issue()` as already specified.

#### C3. `wbOutstanding` leaks for squashed multi-cycle instructions completing after squash
- **Location:** §5.4, lines 543–544; §5.6 prose at line 707
- **Problem:** When a `wb_wake_seqnum` arrives for a squashed instruction, `state_seqnum_cam[sn].valid` is 0 (because squash clears the CAM at line 815, and `pending_squash` is applied before `pending_wake` per §6.2 line 855–857). The code at line 544 does `continue` without decrementing `state_wbOutstanding`. However, for multi-cycle ops, `wbOutstanding` was incremented at issue commit (line 691). When the FU completes (even for a squashed instruction), `wbOutstanding` must be decremented. The prose at line 707 says "still decrement wbOutstanding (the FU was real and completed)" but the pseudocode does not implement this.
- **C++ reference:** `processFUCompletion()` at `inst_queue.cc:830` unconditionally does `--wbOutstanding`.
- **Impact:** `wbOutstanding` will never return to 0 after a multi-cycle instruction is squashed while in flight, permanently breaking drain detection (§8.3).
- **Fix:** When `entry.valid` is false (stale wakeup), the code must still track whether the wakeup corresponds to a multi-cycle op and decrement `wbOutstanding`. One approach: the WriteBack->IQ wakeup interface should carry a boolean "is_multi_cycle" (or equivalently, the decrement decision can be made by WriteBack, which knows the op latency from its in-flight table). Alternative: the CAM entry invalidation in squash must record that a wbOutstanding decrement is still pending, and the stale-wakeup path consults that record. Simplest CL fix: WriteBack already knows which seqnums are multi-cycle from its in-flight table; add a `decr_wb_outstanding` bit to the `wb_wake_seqnum` call, and unconditionally decrement when that bit is set, regardless of CAM validity.

#### C4. IQ entries are never freed (resource leak in CL model)
- **Location:** §5.9 (commit), §5.10 (squash), §5.5 (issue)
- **Problem:** `state_iq_entry[c][iq_idx]` slots are allocated at insert (line 434: `iq_idx = alloc_cluster_iq_entry(c)`) and `state_clusterFreeEntries[c]` / `state_freeEntries` are decremented (lines 442–443). There is **no corresponding free path** in the spec:
  - Commit (§5.9, lines 754–763) only pops `instList` and filters `instsToExecute`; it does not set `state_iq_entry[c][iq_idx].valid = 0`, does not push `iq_idx` back to the cluster free list, does not increment `state_clusterFreeEntries`, does not clear `state_seqnum_cam[sn]`.
  - Squash (§5.10) clears `state_seqnum_cam[inst.seqNum].valid = 0` (line 815) and marks `inst.squashed = 1` / `inst.inIQ = 0` (line 816), but does not free the IQ entry slot or update free-entry counters.
  - Issue commit (§5.5 lines 677–696) sets `issued=1` and `inIQ=0` for non-mem, but does not free the entry.
- **C++ reference:** gem5 uses reference-counted `DynInstPtr` and STL containers that automatically free memory. The CL model uses a fixed-slot SRAM model that requires explicit free-list management.
- **Impact:** The IQ will fill up and never accept new instructions after `IQSize` inserts.
- **Fix:** Add IQ entry recycling in the commit path (§5.9). When popping an entry from `instList[c][tid]` where `inst.inIQ == 0` (non-mem already issued, or mem already completed via wakeDependents): (1) push `iq_idx` to the cluster free list, (2) set `state_iq_entry[c][iq_idx].valid = 0`, (3) increment `state_clusterFreeEntries[c]` and `state_freeEntries`. The squash path (§5.10) must similarly free entries for squashed instructions (after clearing dep graph and CAM). The commit path is the primary recycling point for non-squashed instructions.

---

### High Severity

#### H1. IQ ↔ MemDepUnit interface mismatch: IQ passes DynInst, MDU expects explicit field bundles
- **Location:** IQ §3.3, §3.6, §5.2, §5.4, §5.5, §5.7, §5.8 vs. MemDepUnit CL spec §1.1
- **Problem:** The IQ spec calls MDU methods passing a full `DynInst`/`inst` object, but the MemDepUnit CL spec defines all `CalleeIfcCL` methods with explicit decomposed field arguments (seqnum, tid, is_load, pc, flags, etc.). Specific mismatches:
  - §5.2 line 450: `memDepUnit[e.inst.tid].insert(e.inst)` → MDU expects `(seqnum, tid, is_load, pc, is_read_barrier, is_write_barrier, is_htm_cmd, ready_to_issue)`
  - §5.2 line 459: `memDepUnit[e.inst.tid].insertNonSpec(e.inst)` → MDU expects same field bundle as insert
  - §5.2 line 461: `memDepUnit[e.inst.tid].insertBarrier(e.inst)` → MDU expects `(seqnum, tid, is_read_barrier, is_write_barrier, is_htm_cmd)`
  - §5.4 line 549: `memDepUnit[inst.tid].completeInst(inst)` → MDU expects `(seqnum, tid, is_store, is_atomic, is_read_barrier, is_write_barrier, is_htm_cmd)`
  - §5.4 line 614: `memDepUnit[e.tid].regsReady(e.inst)` → MDU expects `(seqnum)` only
  - §5.5 line 658: `memDepUnit[inst.tid].issue(inst)` → MDU expects `(seqnum, is_store)`
  - §5.7 line 727: `memDepUnit[inst.tid].nonSpecInstReady(inst)` → MDU expects `(seqnum)`
  - §5.8 line 739: `memDepUnit[tid].reschedule(inst)` → MDU expects `(seqnum)`
- **Impact:** The two specs are mutually inconsistent; a CL implementation cannot satisfy both. The MemDepUnit spec (§1.1) explicitly states "All interfaces below are per-instance (per-thread)" with explicit width-typed fields, which is the CL/HW-faithful style.
- **Fix:** Change all IQ→MDU callsites to pass the explicit field bundles as defined in MemDepUnit_Block_Spec.md §1.1. This requires extracting the relevant fields from the `DynInst` object at each callsite.

#### H2. `addReadyMemInst()` is referenced but never defined
- **Location:** Referenced at lines 171, 175, 602, 741, 743, 860, 867, 952, 955, 958, 961, 975
- **Problem:** `addReadyMemInst(c, iq_idx)` is called from `up_apply_wakeups` (line 602) and described as draining replay lists, but its function body is never specified. The gem5 spec (gem5 IQ spec §2.5 lines 1174–1195) defines it as: push to `readyInsts[op_class]`, call `addToOrderList` or re-sort `listOrder` if the new head is older. It is the memory-instruction analog of the enqueue logic in `addIfReady` (which handles non-mem instructions via `state_readyInsts[c][e.op_class].push_oldest(e)` + `update_listOrder`).
- **Impact:** Implementors must infer the semantics. Missing spec for a core function.
- **Fix:** Add a `addReadyMemInst(c, iq_idx)` function definition analogous to the enqueue portion of `addIfReady`: push `state_iq_entry[c][iq_idx].inst` to `state_readyInsts[c][op_class].push_oldest()`, then call `update_listOrder(c, op_class, seqnum)`.

#### H3. No `inst.squashed` check in wb_wake_seqnum processing path (stale between squash-commit and CAM clear)
- **Location:** §5.4 lines 539–592
- **Problem:** The prose at §5.6 line 707 says `wakeDependents` should check `inst.squashed` and skip the consumer-chain walk for squashed instructions. The pseudocode only checks `entry.valid` (line 543) before continuing. Per §6.2 (lines 855–857), `pending_squash` is applied before `pending_wake` in `@update_ff`, so in the *same cycle* as squash, CAM entries for squashed instructions are cleared before wakeups process them. However, `pending_wake` is written by the `wakeDependents` CalleeIfcCL method (Layer 1) in the *previous* cycle's `@update_once`. If a wakeup for a not-yet-squashed instruction was buffered in `pending_wake[]` before the squash signal arrived, the squash commits first and clears the CAM entry, so `entry.valid == False` correctly catches it. But there's an edge case: what if a wakeup arrives at the CalleeIfcCL in the same cycle as the squash signal? The squash is a backward-bus signal (combinational, §3.8), while `wakeDependents` is a CalleeIfcCL method. The `@update_once` phase runs after `@update_ff`, so in cycle N: `@update_ff` applies previous cycle's pending_squash, then `@update_once` runs select and accepts new CalleeIfcCL calls. Wakeups that arrive after the squash has committed will see `entry.valid == 0`. This seems correct actually... But wait — what if the wakeup and squash arrive in the *same* cycle's CalleeIfc/backward-bus? The backward bus signals are described as "combinational / delayed" (§3.8). If squash arrives in the same cycle as a wakeup, the wakeup's CalleeIfcCL buffers into `pending_wake[]` in Layer 1 of cycle N, and squash buffers into `pending_squash[]` in the same cycle. Then in the *next* cycle's `@update_ff`, pending_squash runs first (clearing CAM), then pending_wake runs (seeing cleared CAM). So this seems safe. However, there is no explicit per-entry `squashed` flag check after CAM lookup as the prose describes. If for any reason the CAM entry is still valid but the instruction is squashed (e.g., a bug in squash ordering), the wakeup code will incorrectly walk consumer chains. For defense-in-depth, add the check.
- **Fix:** After line 545 (recovering `inst`), add `if inst.squashed: pending_wake_valid[w] = False; continue` (and still handle `wbOutstanding` per C3).

#### H4. Cross-queue arbiter does not handle same-cluster multi-issue correctly (revisit of same cluster after pop)
- **Location:** §4.4 algorithm lines 272–301
- **Problem:** After selecting and "popping" an instruction from cluster c_win, the algorithm re-peeks from all non-skipped clusters. However, because it uses the buggy `cluster_skip` mask (C1) and the buggy `cluster_fupool.pop_oldest` (C2), the re-peek behavior is underspecified. After issuing from (c, op_class), the next-oldest instruction in that same cluster (either from the same op_class or a different op_class) must be visible to the next 5-way compare. In gem5, this is handled by `moveToYoungerInst()` re-inserting the op-class into `listOrder` at its new sorted position, after which the outer loop naturally revisits. The CL arbiter needs equivalent semantics: after a selection from (c, op_class), the local peek for that (c, op_class) must advance, and the cluster's oldest must be recomputed across all its non-skipped op-classes.
- **C++ reference:** `inst_queue.cc:980–1007` — after popping from `readyInsts[op_class]`, `moveToYoungerInst(order_it)` is called, and the outer `while` loop continues with the updated `listOrder`.
- **Fix:** Combined with C2 fix, restructure the arbiter:
  1. Maintain a per-cluster "current oldest op-class" pointer (combinational, derived from `state_listOrder[cluster]` per iteration).
  2. In each iteration, collect (cluster, oldest_op_class, oldest_seqnum, inst) for all non-skipped (cluster, op_class) pairs (not per-cluster).
  3. Select the globally-oldest across ALL (cluster, op_class) candidates.
  4. Try FU allocation; if busy, mark only that (cluster, op_class) as skipped for this cycle; if success, mark that (cluster, op_class) as "peeked past one" for the next iteration.
  5. Repeat up to IssueWidth.
  This is more faithful to gem5's per-op-class iteration and naturally supports multiple issues from the same cluster in one cycle.

#### H5. MemDepUnit method call in `up_select_issue` violates layering (CallerIfcCL from @update_once is fine, but MDU.issue callsite passes wrong args)
- **Location:** §5.5 line 658: `memDepUnit[inst.tid].issue(inst)`
- **Problem:** Beyond the argument mismatch (H1), the `MDU.issue()` method in MemDepUnit spec §1.1 expects to be called from Layer 2/4 (`@update_once`), which is where `up_select_issue` runs. This is fine. But the issue is that `MDU.issue()` is a `CalleeIfcCL` method on MDU, and calling it from `up_select_issue` (which is itself in `@update_once`) must respect the constraint that CalleeIfcCL callee methods only buffer into `pending_*`. If MDU's `issue()` method is called as a direct method (not via CallerIfcCL), the CL call protocol must be clarified.
- **Note:** Since MDU is a sub-component of the IQ (instantiated internally per §3 line 88, §4.10), internal calls may bypass the CL interface protocol, but this should be stated explicitly.
- **Fix:** Document that MemDepUnit is an internal sub-component and IQ calls its methods directly (not via inter-block CL interfaces), and fix the argument passing per H1.

---

### Medium Severity

#### M1. O3_Execution_Spec §2.2 says regScoreboard is "Initialized from the main Scoreboard at dispatch time" — contradicts CL spec and CONTEXT.md
- **Location:** O3_Execution_Spec.md §2.2 line 133: *"Initialized from the main Scoreboard at dispatch time; updated by writeback events."*
- **Note:** The IQ CL spec correctly states initialization to 0 (lines 241, 1072) and explicitly notes at lines 203 and 243: *"The parent spec's contradictory description is being fixed in a separate task; no change to the IQ spec."* This is a parent-spec issue, not an IQ-spec bug, but the IQ spec should either: (a) remove the parent-spec contradiction note once the parent is fixed, or (b) not carry unresolved cross-references. Tracked as a known issue.

#### M2. `state_wbOutstanding` is a parent-level global but incremented/decremented in per-cluster paths; atomicity not specified
- **Location:** §4.9 line 384: `state_wbOutstanding` is parent-scope; §5.5 line 691: `state_wbOutstanding += 1` (in issue commit, per selected inst); §5.4 line 591: `state_wbOutstanding -= 1` (in wakeup apply, per completed inst)
- **Problem:** Multiple instructions can be issued per cycle (up to IssueWidth) and multiple wakeups can arrive per cycle (up to WritebackWidth), all in the same `@update_ff`. The increment/decrement must accumulate correctly across all processed entries in a single cycle. The pseudocode uses simple `+= 1`/`-= 1` per entry, which is correct if processing is sequential within the `@update_ff` block, but this should be stated explicitly.
- **Fix:** No bug if implemented as sequential accumulation in `@update_ff`; add a clarifying note that multiple increments/decrements in one cycle accumulate.

#### M3. Broadcast-wakeup scan for `broadcast_wakeup_pending` runs per-cluster but is not gated per-cluster
- **Location:** §5.4 lines 579–586
- **Problem:** The broadcast-wakeup scan iterates over all `ClusterIQSize` entries for cluster `c`, but the scan is inside the `for w in pending_wake` loop (line 539) rather than outside. This means it runs once per completed producer per cycle (up to WritebackWidth times), which is redundant and wasteful. It should run once per cycle after all wakeups are applied, not once per producer.
- **Fix:** Move the broadcast-wakeup scan outside the `for w` loop, to run once per cycle after all pending wakeups (and deferred wakeups and MDU wakeups) have been processed.

#### M4. `state_squashInProg` is per-cluster per-thread but select stall only checks `state_squashInProg[c]` not `state_squashInProg[c][tid]`
- **Location:** §4.4 line 281: `if state_squashInProg[c]: continue`
- **Problem:** The state is declared as `state_squashInProg[cluster][tid]` (§4.9 line 385) but the arbiter uses `state_squashInProg[c]` (a single bit per cluster, not per-thread). A multi-threaded system with SMT would incorrectly stall non-squashed threads if any thread in that cluster is being squashed.
- **Fix:** The gating condition should check `state_squashInProg[c][head.inst.tid]` for the candidate head's thread, not a cluster-wide stall. The stall must be per-thread.

#### M5. Commit frees `instList` entries across all clusters but doesn't free per-entry resources in depGraph/consumerPool for the committed instructions' dest regs
- **Location:** §5.9 lines 754–763
- **Problem:** Commit pops `instList[c][tid]` from the front, but by the time commit arrives, non-mem instructions have already been cleared from the IQ at issue (inIQ=0), and mem instructions have been cleared at writeback (wakeDependents sets inIQ=0, memOpDone=1). The depGraph producer heads are cleared in `wakeDependents` after draining consumers (line 570-572: `producer_valid=0, regScoreboard=1`), and consumer nodes are freed during the chain walk. However, for instructions that reached commit without going through the normal wakeup path (e.g., faulting instructions, squashed-then-committed instructions that somehow survived), depGraph entries could leak. In practice, for correct-path instructions the depGraph is already cleaned up by wakeDependents and squash, so this is a defense-in-depth concern rather than a functional bug.
- **Severity:** Low–Medium. For correct-path operation, entries are already cleaned up. Add a comment explaining that commit assumes depGraph is already clean for committed instructions.

#### M6. `pending_nonSpec` is a single slot but multiple non-spec releases could arrive in the same cycle
- **Location:** §5.7 lines 715–716: `pending_nonSpec = {seqnum, tid}; pending_nonSpec_valid = True`
- **Problem:** Similar to how multiple inserts and wakeups use fixed-width arrays (`pending_insert[MaxWidth]`, `pending_wake[WritebackWidth]`), the non-spec release path uses a single slot. Commit releases one non-spec instruction at a time (one per cycle), so a single slot is probably sufficient, but this should be explicitly justified or width-matched to the commit width.
- **Fix:** Either widen to `pending_nonSpec[CommitWidth]` or document that commit releases at most one non-spec instruction per cycle.

---

### Low Severity / Consistency

#### L1. No `capability matrix` reference found — consistent with ADR 0008
- Checked via grep: no reference to "capability matrix" in IQ CL spec. **Correct** (per ADR 0008, per-cluster dedicated FUs make the capability matrix obsolete).

#### L2. No `claimed[]` mask at IQ parent — consistent with ADR 0008
- Lines 82–83, 141, 305 explicitly state `claimed[]` is removed. **Correct.**

#### L3. MemDepUnit is child of IQ — consistent with ADR 0007
- Lines 8, 88, 391–393, 410: MDU is instantiated per-thread as IQ sub-component. **Correct.**

#### L4. `wb_wake_seqnum` from WriteBack (not `fu_complete_*` from FUPool) — consistent with ADR 0009
- Lines 20, 74–78, 106–119, 701–709: consistently uses WriteBack→IQ path. **Correct.**

#### L5. regScoreboard initialized to 0 (all busy) — consistent with CONTEXT.md
- Lines 238–243, 1072: initialized to 0, not a mirror. **Correct** (C++ verified at `inst_queue.cc:503–510`).

#### L6. 5 clusters listed correctly — consistent with ADR 0008
- Lines 36–44, 38–42: IntIQ, FloatIQ, BranchIQ, VectorIQ, MemIQ with correct op-classes and FUs. **Correct.**

#### L7. Cross-queue age arbiter described as 5-way compare replacing `listOrder` — consistent with ADR 0008
- Lines 48–57, 262–303: described correctly (though algorithm has bugs per C1/C2/H4). **Correct at architectural level.**

#### L8. Missing `takeOverFrom()` / context switch method
- **Location:** Not specified
- **gem5 reference:** `inst_queue.hh:244` — `takeOverFrom()` clears barrier SNs and depPred. The MemDepUnit CL spec §6.2 documents `takeOverFrom()` as a sideband reset. The IQ does not mention it.
- **Impact:** SMT context switch support incomplete. Low severity for initial CL model (single-thread focus), but should be noted.

#### L9. `violation()` interface (§3.6 line 161) says "Forward to memDepUnit[tid].violation()" but MDU violation expects `(store_seqnum, store_pc, load_seqnum, load_pc)` payload
- **Location:** §3.6 line 161
- **Problem:** The IQ receives `violation(store: DynInst, load: DynInst)` (line 161) and must extract the four fields (both seqnums and both PCs) to pass to MDU. The spec doesn't describe the field extraction. Part of H1 (interface mismatch family).

---

### HW-Friendliness Assessment

**Positive aspects:**
1. **Per-cluster dependency graphs and wakeup CAMs** (lines 213–231) — each cluster's consumer pool is sized to `ClusterIQSize × MaxSrcRegs` (line 1107), significantly smaller than a unified-IQ CAM. This directly addresses ADR 0008's HW motivation.
2. **Registered-select model** (lines 24, 835–843) — wakeup commits at edge, select runs combinationally next cycle. This matches synthesizable RTL structure with a clean pipeline boundary.
3. **Per-cluster ready queues with age-ordered min-comparator trees** (lines 245–260) — realistic HW mapping.
4. **Deferred-wakeup queue** (`state_deferredWakePregs`, lines 387, 519–537) replaces O(NumPhysRegs) scan with a small queue — HW-friendly.
5. **Consumer pool free-list as LIFO stack** (line 230) — simple HW implementation.
6. **Shared seqnum CAM** (lines 364–374) avoids 5-way parallel CAM per cluster for wakeup routing.

**Issues:**
1. **W1 (Medium):** The cross-queue arbiter's buggy `cluster_skip` mask (C1) and `pop_oldest` on FUPool (C2) make the select logic unsynthesizable as-specified. After fixing C1/C2/H4, the arbiter becomes a straightforward 5×(op-classes-per-cluster)-way age compare, which is manageable.
2. **W2 (Low):** The `state_listOrder[cluster]` structure per cluster is described as "a sorted list" (line 251) with `update_listOrder` semantics (lines 257–259). In HW, this maps to a comparator tree per cluster (depth `log2(Num_OpClasses_In_Cluster)`), which is feasible but should be explicitly called out — currently the HW mapping note (line 255) mentions it but the description is Python-list-centric.
3. **W3 (Low):** The `state_instList` doubly-linked list (lines 347–362) is noted as HW-realizable with per-entry prev/next pointers and O(1) arbitrary erase, which is correct. The alternative circular buffer with deferred-erase (note at line 362) is a good mention.
4. **W4 (Low):** The broadcast-wakeup scan (lines 579–586, M3) is per-cluster and gated by an OR-reduction of pending flags (line 340), which is HW-appropriate. Running it once per cycle (M3 fix) makes it practical.

**Overall HW-friendliness: Good** once the arbiter bugs are fixed. The per-cluster decomposition is well-motivated and the 5-layer CL decomposition (pending_* in @update_once → state_* in @update_ff) cleanly maps to registered RTL.

---

### Conciseness Assessment

**Issues:** The spec carries a significant amount of review-resolution annotation that should be cleaned up for a final normative specification:

1. **"round-2 Cx" and "Critical Cx fix" annotations** appear throughout (lines 203, 243, 272, 548, 621, 683, 699, 707, 827, etc.). These are internal review references, not normative text.
2. **"[Issue x]" tags** appear extensively (lines 305, 338, 340, 342, 360, 362, etc. — Issues 5, 8, 9, 10, 11, 12, 14, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26). These are bug-track references.
3. **"R2-C2", "R2-C3" tags** (lines 117, 243) refer to round-2 review resolutions.
4. **Defensive commentary** about the parent spec being wrong (line 203: *"The parent spec's description of the IQ regScoreboard as 'initialized from the main Scoreboard' is misleading and is being fixed separately"*) is meta-commentary that belongs in review docs, not the normative spec.
5. **Historical deviation explanations** (e.g., line 149: FU-free ownership deviation; line 151: fuSquash positive description; line 707: squash-check deviation) are useful for context but could be condensed into a single "Deliberate deviations from gem5 C++" section and removed inline.

**Positive:** The spec has clear section organization (Overview → Architectural Context → Interfaces → Data Structures → Functionalities → Timing → Data Flows → FSM → Parameters), which is logical and easy to navigate. The FSM diagrams (§8.1, §8.2) are helpful.

**Recommendation:** Move all review-history annotations to a separate changelog/review-resolution document, and keep the normative spec concise. Target: ~30–40% reduction in line count by removing non-normative commentary.

---

## Summary of Required Fixes

| # | Severity | Issue | Location |
|---|----------|-------|----------|
| C1 | Critical | Arbiter `cluster_skip` over-skips entire clusters | §4.4 L294–296 |
| C2 | Critical | `cluster_fupool.pop_oldest()` calls FUPool for ready-queue op | §4.4 L293, L299 |
| C3 | Critical | `wbOutstanding` leak for squashed multi-cycle ops | §5.4 L543–544; §5.6 L707 |
| C4 | Critical | IQ entries never freed (no free-list recycle path) | §5.9, §5.10 |
| H1 | High | IQ↔MDU interface argument mismatch (DynInst vs explicit fields) | Multiple callsites |
| H2 | High | `addReadyMemInst()` never defined | Referenced 12×, no definition |
| H3 | High | Missing `inst.squashed` check after CAM lookup in wakeup path | §5.4 L545 |
| H4 | High | Same-cluster multi-issue revisit underspecified | §4.4 algorithm |
| H5 | High | MDU internal call protocol / argument passing unclear | §5.5 L658 |
| M1 | Medium | Parent spec contradiction (regScoreboard init) — track for parent fix | O3_Execution_Spec §2.2 |
| M2 | Medium | `wbOutstanding` multi-inc/dec atomicity within @update_ff not stated | §5.4, §5.5 |
| M3 | Medium | Broadcast-wakeup scan runs per-wakeup instead of per-cycle | §5.4 L579–586 |
| M4 | Medium | `state_squashInProg` indexed incorrectly in arbiter (missing tid) | §4.4 L281 |
| M5 | Medium | Commit depGraph cleanup invariants not documented | §5.9 |
| M6 | Medium | `pending_nonSpec` single-slot width not justified | §5.7 L715–716 |
| L8 | Low | Missing `takeOverFrom()` sideband reset | Not specified |
| L9 | Low | `violation()` field extraction not specified | §3.6 L161 |
| Conc. | Cleanup | Remove review annotations (Issue x, round-2 Cx, etc.) | Throughout |

---

## What's Good (Should Be Preserved)

1. The 5-cluster decomposition with cross-queue age arbiter is well-motivated and clearly explained (§2.1–2.4).
2. The 5-layer CL timing model (Layer 1 callee buffer → Layer 5 @update_ff → Layer 4 @update_once select) is cleanly specified (§6.2) and maps directly to synthesizable RTL.
3. The ADR 0009 completion routing (FUPool→WriteBack→IQ via `wb_wake_seqnum`) is correctly specified with seqnum as the identifier.
4. The shadow regScoreboard semantics (init to 0, catch Rename→IQ race, no mirror) are correct and well-documented against C++ evidence.
5. The deferred-wakeup mechanism (`wakeup_pending` + `state_deferredWakePregs` queue) is a clean HW-friendly solution to the fanout cap problem.
6. The per-thread multi-cycle squash stall (non-squashed threads continue issuing) is correctly modeled (§5.10, §4.9).
7. The non-speculative / barrier / mem-dep lifecycle is correctly described (§5.7, §7.3).
8. The Critical C3 fix (single-cycle ops push to instsToExecute at issue, multi-cycle at wb_wake_seqnum) is correctly implemented in `up_commit_issue` (lines 683–691) and matches C++ `inst_queue.cc:937–942`.

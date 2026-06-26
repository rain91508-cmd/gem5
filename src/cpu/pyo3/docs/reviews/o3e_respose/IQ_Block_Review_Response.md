# IQ Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e/IQ_Block_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/IQ_Block_Spec.md`
> Evidence base: gem5 C++ (`src/cpu/o3/inst_queue.hh`, `inst_queue.cc`, `dyn_inst.hh`, `iew.cc`, `rename.cc`, `fu_pool.cc`), sibling CL specs (Scoreboard, FUPool, MemDepUnit), parent `O3_Execution_Spec.md`. All C++ line numbers cite `src/cpu/o3/inst_queue.cc` unless a different file is named.

## Verdict

**NEEDS REVISION.** The CL IQ spec is architecturally sound — the registered-select timing model (§5), the 5-layer CL decomposition, and the dep-graph→producer-SRAM + consumer-pool HW mapping (§3.1) are well-motivated and faithful to gem5 semantics. However, the review's claims were verified against the gem5 C++ source and **the Blocker (Issue 1) plus four Major correctness bugs (Issues 2, 3, 5, 6) are all confirmed valid**. These will produce incorrect functional behavior or deadlocks if the spec is implemented as written, so they must be fixed before the spec can serve as an executable CL model.

The fixes are **localized and concrete** — none require architectural rework. Two findings are **cross-block conflicts** (IQ↔Scoreboard `getReg` caller; IQ↔FUPool completion timing + FU-free ownership) and are **flagged for main-agent arbitration** rather than unilaterally resolved. All Minor/Nit findings are valid and cleanly resolvable within the IQ spec.

**Mandatory pre-implementation fixes:** Issues 1, 2, 3, 5, 6 (Blocker + correctness). **Strongly recommended:** 4, 7, 8, 9, 10, 11. **Arbitration:** Cross-Block Conflicts 1 & 2.

---

## Issue-by-Issue Analysis

### Issue 1 — (BLOCKER) Missing `isAlwaysReady` skip in `addToDependents`/`addToProducers`

- **Review claim**: §4.2 `addToDependents` (lines 273–289) and `addToProducers` (lines 291–300) never check `isAlwaysReady` for src/dest regs; gem5 C++ skips these. Without it, the double-produce assertion fires and consumers of fixed-mapping regs deadlock.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `inst_queue.cc:1473-1474` — `addToDependents`: `if (src_reg->isAlwaysReady()) { continue; }`
  - `inst_queue.cc:1517-1518` — `addToProducers`: `if (dest_reg->isAlwaysReady()) { continue; }`
  - `inst_queue.cc:1515-1516` — comment: *"Some registers have fixed mapping, and there is no need to track dependencies as these instructions must be executed at commit."*
- **Internal inconsistency confirmed**: the CL spec §4.3 line 318 *does* have `if inst.destIsAlwaysReady[d]: continue` in `wakeDependents`, matching `inst_queue.cc:1120-1123`. So the spec skips `isAlwaysReady` on the produce side of wakeup but not on the produce side of insert — exactly as the review states.
- **HW adaptation**: Not a HW adaptation — this is a faithful gem5 invariant. The skip is required because fixed-mapping regs (misc/control regs, some SVE predicate regs) have no producer lifecycle; registering them pollutes the dep graph and breaks the double-produce invariant (`addToProducers` asserts `producer_valid == 0`).
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§4.2):
  - In `addToDependents`, before the `if src_ready[i]: continue` check, add:
    ```
    if inst.phys_src_reg[i].isAlwaysReady: continue    # fixed-mapping reg, no producer lifecycle (C++ 1473)
    ```
  - In `addToProducers`, at the top of the dest loop, add:
    ```
    if inst.phys_dest_reg[d].isAlwaysReady: continue    # fixed-mapping reg (C++ 1517)
    ```
  - Note: the `src_ready[i]` snapshot from Rename already returns `1` for `isAlwaysReady` regs (Scoreboard spec §3.4 forces `getReg→1`), so the `src_ready[i]` short-circuit would usually fire first; the explicit `isAlwaysReady` check is defense-in-depth matching C++ (C++ checks `isAlwaysReady` before `readySrcIdx`, `inst_queue.cc:1466,1473`).

### Issue 2 — (MAJOR) `wakeDependents` double-`completeInst` (two `if`s vs `if/elif`)

- **Review claim**: §4.3 lines 313–315 use two independent `if`s for `isMemRef` / `isReadBarrier||isWriteBarrier`; C++ uses `if/else if` (mutually exclusive). Double `completeInst` for mem barriers.
- **Validity**: **VALID (confirmed).** C++ evidence: `inst_queue.cc:1097-1109`:
  ```cpp
  if (completed_inst->isMemRef()) {
      memDepUnit[tid].completeInst(completed_inst);
      ...
      completed_inst->clearInIQ();
      completed_inst->memOpDone(true);
  } else if (completed_inst->isReadBarrier() ||
             completed_inst->isWriteBarrier()) {
      memDepUnit[tid].completeInst(completed_inst);
  }
  ```
  The C++ structure is unambiguously `if / else if` — exactly one branch fires. The CL spec's two `if`s allow both to fire.
- **HW adaptation**: None — this is a faithful gem5 invariant. `completeInst` must be called exactly once per completed instruction.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§4.3 lines 313–315): replace the second `if` with `elif` and drop the `and not inst.isMemRef` guard (it becomes implicit):
  ```
  if inst.isMemRef:
      memDepUnit[inst.tid].completeInst(inst)
      inst.inIQ = 0; inst.memOpDone = 1     # see Issue 6
  elif inst.isReadBarrier or inst.isWriteBarrier:
      memDepUnit[inst.tid].completeInst(inst)
  ```
  This single change resolves both Issue 2 and Issue 3.

### Issue 3 — (MAJOR) Operator-precedence bug in `wakeDependents` barrier condition

- **Review claim**: `a or b and c` parses as `a or (b and c)`; a read-barrier memref wrongly triggers the second branch.
- **Validity**: **VALID.** Python precedence: `and` binds tighter than `or`. The CL pseudocode line 314 `if inst.isReadBarrier or inst.isWriteBarrier and not inst.isMemRef` parses as `isReadBarrier or (isWriteBarrier and not isMemRef)`, so a read-barrier that IS a memref still fires.
- **HW adaptation**: None — a clarity/correctness bug.
- **Decision**: **Purely internal to IQ → propose fix.** Resolved by the `elif` restructure in Issue 2 (the `and not inst.isMemRef` guard is dropped entirely).

### Issue 4 — (MAJOR) `freeUnitOnCompletion` contradiction (§2.5 vs §4.5) — CROSS-BLOCK with FUPool

- **Review claim**: §2.5 declares `freeUnitOnCompletion` but §4.5 line 460 says `if c.free_fu: pass` ("FUPool already freed"). C++ shows the **IQ itself** calls `fu_pool->freeUnitNextCycle(fu_idx)` in `processFUCompletion`.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `inst_queue.cc:822-843` — `processFUCompletion`:
  ```cpp
  --wbOutstanding;
  iewStage->wakeCPU();
  if (fu_pool) {
      assert(fu_idx > -1);
      fu_pool->freeUnitNextCycle(fu_idx);    // lines 833-836: IQ frees the FU
  }
  instsToExecute.push_back(inst);
  ```
  - `inst_queue.cc:960-968` — the `FUCompletion` event is created with the `fu_pool` pointer; `execution->setFreeFU()` (line 968) is set for non-pipelined FUs; `FUCompletion::process()` (`inst_queue.cc:206-214`) passes `fu_pool` to `processFUCompletion` iff `freeFU` is set.
  - So in gem5 the **IQ** owns the non-pipelined FU free (via `freeUnitNextCycle`); the FUPool does **not** pre-free on completion.
- **Cross-block dimension**: The CL **FUPool spec** deliberately chose a different model: §4.3 lines 259–260 have the FUPool self-clear `unitBusy` for non-pipelined FUs on completion (`if !completionPipelined[fu]: unitBusy[fu] ← 0`), and §2.5 declares `fu_complete_free_fu` as *"Indicative (not a command): 1 = non-pipelined FU, FUPool is freeing it now (IQ must NOT call `freeFU`)"*. So:
  - gem5 C++: IQ frees (`freeUnitNextCycle`).
  - CL FUPool spec: FUPool self-frees; `free_fu` is informational.
  - CL IQ spec §4.5: "FUPool already freed" (aligns with CL FUPool spec, contradicts gem5 C++).
  - CL IQ spec §2.5: declares `freeUnitOnCompletion` (aligns with gem5 C++, never called in §4.5).
  - The CL IQ spec is **internally inconsistent** (§2.5 declares a method §4.5 never calls), AND its resolution depends on a **cross-block ownership decision** the FUPool spec has already made.
- **HW adaptation**: The CL FUPool spec's self-clear model is a **sensible HW adaptation** — the FUPool owns `unitBusy` and the completion counter/`completionPipelined` flag, so it has all the information needed to self-clear without an IQ→FUPool callback on the completion path. This removes a cross-block method call from the completion critical path. The gem5 C++ model (IQ frees) is an artifact of gem5's event-callback structure (the `FUCompletion` event lives in the IQ and carries the `fu_pool` pointer).
- **Decision**: **CROSS-BLOCK CONFLICT → flag for main-agent arbitration.** Not unilaterally resolvable because the §2.5 interface table is a contract with the FUPool spec. See Cross-Block Conflicts §2 below.
- **Interim recommendation**: If the arbitration upholds the FUPool self-clear model (recommended), then the internal inconsistency is resolved by **Option A**: remove `freeUnitOnCompletion` from §2.5, and the §4.5 `if c.free_fu: pass` comment becomes correct. If arbitration instead requires matching gem5 C++ (IQ frees), then **Option B**: keep `freeUnitOnCompletion`, call it from §4.5 when `c.free_fu == 1`, and the FUPool spec §4.3/§2.5 must be revised to stop self-clearing and treat `free_fu` as a command — this is a larger change to the FUPool spec.

### Issue 5 — (MAJOR) Deferred-wakeup resume mechanism missing

- **Review claim**: §4.3 lines 320–337 set `wakeup_pending = 1` when fanout exceeds `IQ_MAX_WAKEUP_FANOUT`, but no path ever resumes draining; `wakeup_pending` is only cleared in the same block that sets it → permanent deadlock for the unconsumed tail.
- **Validity**: **VALID.** C++ evidence: `inst_queue.cc:1143-1160` — `wakeDependents` uses `DynInstPtr dep_inst = dependGraph.pop(...)` in a `while (dep_inst)` loop with **no fanout cap**; it drains the entire chain in one call. So the CL spec's `IQ_MAX_WAKEUP_FANOUT` / `wakeup_pending` mechanism is a **CL-only HW-friendliness addition** (correctly motivated — bounding per-cycle wakeup fanout is essential for RTL timing closure), but its resume semantics are genuinely unspecified. As written, `wakeup_pending` is set at line 337 and only cleared at line 334 (inside the same drain block, which only re-enters if `consumer_head != INVALID` on a *new* wakeup for the *same* `preg` — not guaranteed). This is a real deadlock.
- **HW adaptation**: The fanout cap itself is a **sensible HW adaptation** (no real RTL can wake unbounded consumers in one cycle). The bug is the missing resume, not the cap.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§4.3 `up_apply_wakeups`): add a resume prologue at the top of the function, before the `pending_wake[]` loop, that continues draining any deferred heads:
  ```
  def up_apply_wakeups():
      # --- Resume deferred wakeups from prior cycles ---
      for preg in 0..NumPhysRegs-1:
          if not state_dependGraph[preg].wakeup_pending: continue
          # producer_valid must still be 1 (chain not fully drained)
          drained = 0
          while state_dependGraph[preg].consumer_head != INVALID and drained < IQ_MAX_WAKEUP_FANOUT:
              <same drain body as the pending_wake path: pop node, set src_ready, addIfReady, push to freeList>
              drained += 1
          if state_dependGraph[preg].consumer_head == INVALID:
              state_dependGraph[preg].producer_valid = 0
              state_dependGraph[preg].wakeup_pending = 0
              state_regScoreboard[preg] = 1
          # else: still deferred; resume continues next cycle
      # --- then the existing pending_wake[] / pending_mdu_wake[] loops ---
  ```
  Note: `wakeup_pending` must only be set when `producer_valid == 1` (the producer is genuinely complete and its chain is being drained). The resume path must NOT re-wake a `preg` whose producer was squashed (squash clears `producer_valid` and `wakeup_pending` together — ensure §4.9 does this).

### Issue 6 — (MAJOR) Missing `clearInIQ()` / `memOpDone(true)` for mem insts in `wakeDependents`

- **Review claim**: §4.3 lines 313–315 omit `clearInIQ()` and `memOpDone(true)` that C++ calls for mem refs; without them the §4.9 squash FSM mis-routes completed mem insts.
- **Validity**: **VALID (confirmed).** C++ evidence: `inst_queue.cc:1103-1104`:
  ```cpp
  completed_inst->clearInIQ();
  completed_inst->memOpDone(true);
  ```
  These are inside the `if (completed_inst->isMemRef())` branch of `wakeDependents`. `clearInIQ()` is defined at `dyn_inst.hh:810`; `memOpDone(bool)` at `dyn_inst.hh:380-381`. The §4.9 squash condition at line 531 (`inst.isMemRef and not inst.memOpDone`) routes on `memOpDone`; a completed mem inst lacking `memOpDone=1` would take Path A/B and walk already-drained consumer edges.
- **HW adaptation**: None — faithful gem5 invariant required for correct squash routing.
- **Decision**: **Purely internal to IQ → propose fix.** Already folded into the Issue 2 fix: add `inst.inIQ = 0; inst.memOpDone = 1` to the `if inst.isMemRef:` branch. (Also requires the `inIQ` field to be declared — see Issue 17.)

### Issue 7 — (MAJOR) Missing pinned-register handling in `wakeDependents`

- **Review claim**: ARM SVE pinned registers require multiple writes before "produced"; C++ handles `decrNumPinnedWritesToComplete` + skip-wake; CL spec has no pinned-register support.
- **Validity**: **VALID (confirmed).** C++ evidence: `inst_queue.cc:1126-1135`:
  ```cpp
  dest_reg->decrNumPinnedWritesToComplete();
  if (dest_reg->isPinned())
      completed_inst->setPinnedRegsWritten();
  if (dest_reg->getNumPinnedWritesToComplete() != 0) {
      ... continue;   // skip waking dependents
  }
  ```
  The CL spec has no `pinned_writes_remaining` field (§3.5) and no skip logic.
- **HW adaptation**: Pinned registers are an ARM SVE-specific mechanism. For a RISC-V-focused CL model (the parent spec §4 references RISC-V phase categories; SVE is not in the compatible-category list), this may be explicitly out of scope.
- **Decision**: **Purely internal to IQ → propose fix (scope declaration preferred).**
- **Proposed spec change**: Add to §1 (Overview) a scoping note:
  > **SVE pinned registers**: This CL model targets RISC-V (see `O3_Execution_Spec.md` §4). ARM SVE pinned-register multi-write semantics (`decrNumPinnedWritesToComplete`, C++ `inst_queue.cc:1126-1135`) are **out of scope**. If SVE support is added later, a `pinned_writes_remaining` field per dest reg and the skip-wake logic must be added to `wakeDependents` §4.3 and `addToProducers` §4.2.
  If SVE *is* in scope, add `pinned_writes_remaining: log2(MaxPinnedWrites+1)` to §3.5 and the decrement/skip logic mirroring C++ lines 1126–1135.

### Issue 8 — (MAJOR) Missing `recordProducer` callee for NOPs / skipped instructions

- **Review claim**: C++ exposes `recordProducer(inst)` (calls only `addToProducers`); used by IEW for NOPs. CL spec §2.1–§2.10 has no equivalent.
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `inst_queue.hh:306-310`: `void recordProducer(const DynInstPtr &inst) { addToProducers(inst); }`
  - `iew.cc:1058`: `instQueue.recordProducer(inst);` — called on the NOP path (`iew.cc:1050-1062`): NOPs are marked issued/executed/can-commit and `recordProducer` is called, but the inst is NOT inserted into the IQ (`add_to_iq = false`).
- **Cross-block dimension**: This touches the IEW→IQ interface (§2.1). The CL parent spec §3.1 says *"if decoded.IsNop → bypass IQ/LSQ, mark complete immediately"* — i.e., the CL model bypasses the IQ for NOPs. If a NOP has dest regs (e.g., a canonicalizing NOP-with-dest, or an ISA where NOPs carry dests), consumers of that dest reg would deadlock waiting for a producer that was never registered.
- **HW adaptation**: For RISC-V, canonical NOPs (`nop`, `c.nop`) have no dest regs, so the deadlock doesn't arise in practice. But the spec should not rely on an implicit ISA assumption.
- **Decision**: **Propose fix (interface addition is internal to IQ spec; behavior depends on IEW routing which is parent-spec-defined).** Recommend adding the method to be safe and faithful to gem5.
- **Proposed spec change**: Add to §2.1 a fourth callee method:
  ```
  | `recordProducer` | `inst: DynInst` | Register dest-reg producer entries for an instruction that bypasses IQ scheduling (e.g. NOP). Calls only `addToProducers`; skips `addToDependents`/`addIfReady`. Matches C++ `recordProducer` (inst_queue.hh:306). |
  ```
  And add a note to §4.1 that IEW calls `recordProducer(inst)` for bypassed instructions with dest regs (per parent spec §3.1 NOP path; C++ `iew.cc:1058`).

### Issue 9 — (MAJOR) Missing `isAlwaysReady` skip in `doSquash` dest-reg clearing

- **Review claim**: §4.9 lines 539–541 clear `producer_valid` for every dest reg without skipping `isAlwaysReady`; C++ skips at line 1435. Downstream of Issue 1.
- **Validity**: **VALID (confirmed).** C++ evidence: `inst_queue.cc:1435-1437`:
  ```cpp
  if (dest_reg->isAlwaysReady()) {
      continue;
  }
  assert(dependGraph.empty(dest_reg->flatIndex()));
  dependGraph.clearInst(dest_reg->flatIndex());
  ```
  The CL §4.9 line 540 asserts `consumer_head == INVALID` then clears `producer_valid` — for an `isAlwaysReady` reg, `producer_valid` was never set (once Issue 1 is fixed), so the assert/clear is a no-op at best and an assertion violation at worst (if `consumer_head` is stale).
- **HW adaptation**: None — faithful gem5 invariant, downstream of Issue 1.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§4.9 lines 539–541): add the skip:
  ```
  for d in inst.phys_dest_reg[]:
      if inst.phys_dest_reg[d].isAlwaysReady: continue    # C++ 1435
      assert state_dependGraph[d].consumer_head == INVALID
      state_dependGraph[d].producer_valid = 0
  ```

### Issue 10 — (MAJOR) `lookup_iq_idx_by_seqnum` / `lookup_inst_by_seqnum` are unspecified CAMs

- **Review claim**: §4.3 line 352 and §4.5 line 453 invoke seqnum→iq_idx / seqnum→DynInst lookups with no HW structure defined in §3.
- **Validity**: **VALID.** The CL spec uses these lookups in `up_apply_wakeups` (MDU wakeup path) and `up_apply_completions` (FU completion path) but defines no `state_seqnum_cam`. In gem5 C++, the MDU wakeup carries the `DynInstPtr` directly (the MDU holds `DynInstPtr`s in its `memDepHash`), and `processFUCompletion` receives the `DynInstPtr` from the `FUCompletion` event — so gem5 never does a seqnum→inst lookup in the IQ. The CL spec's seqnum-keyed interfaces (`mdu_wakeup(seqnum)`, `fu_complete(seqnum)`) introduced this lookup.
- **HW adaptation**: A seqnum CAM is a real HW cost (O(IQSize) entries × SeqNumWidth). The consumer-pool `consumer_iq_idx` back-pointer already provides the iq_idx for the wakeup path (the dep graph node stores `consumer_iq_idx`), so the MDU-wakeup seqnum lookup is the only true CAM needed. The FU-completion path can carry the iq_idx in the `fu_complete` payload instead of a seqnum (the FUPool's `completionSeqNum` could be paired with a `completionIqIdx` latched at allocation).
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change**: Add to §3 a `state_seqnum_cam[SeqNumWidth → log2(IQSize)]` structure (CAM, valid bit per entry, allocated at insert, cleared at commit/squash). Note in §4.3/§4.5 that this is the HW realization of `lookup_iq_idx_by_seqnum`. Alternatively (lower-area), widen the `fu_complete` interface to carry `iq_idx` (eliminating the completion-path lookup) and have the MDU-wakeup path use the consumer-pool back-pointer where possible. State the chosen realization explicitly.

### Issue 11 — (MAJOR) `state_instList` HW structure unspecified

- **Review claim**: §3.6 declares `deque<DynInstPtr>`; §4.8 walks head→tail, §4.9 walks tail→head with arbitrary `erase`; deque supports neither O(1) arbitrary erase nor efficient tail→head walk in HW. C++ uses `std::list` (doubly-linked).
- **Validity**: **VALID.** C++ evidence: `inst_queue.hh` declares `std::list<DynInstPtr> instList[MaxThreads]` (the IQ's per-thread list); `doSquash` (`inst_queue.cc:1321`) walks it with bidirectional iterators and erases arbitrarily. A deque is not synthesizable as described.
- **HW adaptation**: A doubly-linked list per thread with per-entry `prev`/`next` pointers in the IQ SRAM is the natural RTL realization (O(1) arbitrary erase, bidirectional walk). A circular buffer with deferred-erase (squash marks entries invalid; commit reclaims) is a lower-area alternative.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§3.6): replace `deque<DynInstPtr>` with an explicit HW structure description:
  ```
  state_instList[tid]: doubly-linked list per thread, stored as per-IQ-entry pointers:
    state_iq_entry[iq_idx].prev : log2(IQSize)   # INVALID if head
    state_iq_entry[iq_idx].next : log2(IQSize)   # INVALID if tail
    state_instListHead[tid] : log2(IQSize)
    state_instListTail[tid] : log2(IQSize)
  ```
  Note: commit walks head→tail (popleft = advance head); squash walks tail→head (erase = splice prev/next). O(1) arbitrary erase. Alternatively state a circular-buffer-with-deferred-erase design.

### Issue 12 — (MINOR) `processFUCompletion` squash-check diverges from C++

- **Review claim**: §4.5 lines 454–456 check `inst.squashed` and drop; C++ `processFUCompletion` (lines 822–843) does NOT check squash — it unconditionally decrements `wbOutstanding` and pushes to `instsToExecute`.
- **Validity**: **VALID (confirmed).** C++ evidence: `inst_queue.cc:822-843` — no `isSquashed()` check; `--wbOutstanding` (line 830) and `instsToExecute.push_back(inst)` (line 842) run unconditionally. (The squash handling is done at the IQ-entry level in `doSquash`, and the FUPool-spec completion path relies on the IQ ignoring completions for squashed insts via an `isSquashedInIQ` check — see FUPool spec §4.4 "Same-cycle completion vs squash".)
- **HW adaptation**: The CL spec's squash check is **arguably better** (avoids forwarding a squashed inst to Writeback and avoids a spurious `wbOutstanding` decrement mismatch). But it is a **deliberate deviation** from gem5 and will cause `wbOutstanding` trace mismatches when porting gem5 test traces.
- **Decision**: **Note as deliberate deviation; align or document.**
- **Proposed spec change** (§4.5): add a note: *"The squash check at line 454 is a deliberate CL deviation from gem5 C++ (`inst_queue.cc:822-843` does not check squash and unconditionally decrements `wbOutstanding`/pushes to `instsToExecute`). The CL form prevents forwarding squashed insts to Writeback but will produce `wbOutstanding` trace mismatches vs gem5; this is intentional."* Alternatively, drop the check to match C++ exactly (let Writeback discard squashed insts).

### Issue 13 — (MINOR) Squash Path C does not special-case store-conditionals

- **Review claim**: §4.9 lines 533–537 Path C may double-pop a completed store-conditional from `nonSpecInsts`. C++ excludes SC from Path B (line 1356) and handles it in Path C with `!isStoreConditional() || !isCompleted()` (lines 1386–1387).
- **Validity**: **VALID (confirmed).** C++ evidence:
  - `inst_queue.cc:1355-1359` — Path B condition includes `!squashed_inst->isStoreConditional()` (SC excluded from Path B).
  - `inst_queue.cc:1386-1387` — Path C: `else if (!squashed_inst->isStoreConditional() || !squashed_inst->isCompleted())` — a completed SC is NOT removed from `nonSpecInsts` (it was already removed when it became ready); the C++ comment at lines 1392–1393 explains *"we remove non-speculative instructions from nonSpecInsts already when they are ready, and so we cannot always expect to find them."*
  - The C++ even handles the absent-key case gracefully (`inst_queue.cc:1394-1399`: if `ns_inst_it == nonSpecInsts.end()`, assert fault-or-memref rather than crashing).
- **HW adaptation**: None — faithful gem5 invariant.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§4.9): (a) add `and not inst.isStoreConditional` to the Path B condition (line 533); (b) guard the Path C `pop` as a no-op-if-absent, and skip the pop for a completed SC:
  ```
  if inst.isNonSpec or inst.isAtomic or inst.isBarrier or
     (inst.isStoreConditional and not inst.isCompleted):
      state_nonSpecInsts.pop(inst.seqNum, if_absent=no_op)   # C++ 1386-1387, 1394
  ```

### Issue 14 — (MINOR) `isAcqRelBarrier` undefined

- **Review claim**: §4.9 line 533 uses `inst.isAcqRelBarrier` without definition; C++ defines it precisely.
- **Validity**: **VALID (confirmed).** C++ evidence: `inst_queue.cc:1348-1351`:
  ```cpp
  bool is_acq_rel = squashed_inst->isFullMemBarrier() &&
                     (squashed_inst->isLoad() ||
                      (squashed_inst->isStore() &&
                       !squashed_inst->isStoreConditional()));
  ```
- **HW adaptation**: None — faithful gem5 definition.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change**: define in §3.5 (per-entry flags) or as a derived predicate in §4.9:
  ```
  inst.isAcqRelBarrier := inst.isFullMemBarrier and
                          (inst.isLoad or (inst.isStore and not inst.isStoreConditional))   # C++ 1348-1351
  ```

### Issue 15 — (MINOR) IQ ↔ Scoreboard `getReg` caller relationship — CROSS-BLOCK

- **Review claim**: §2.10 says IQ does not query the main Scoreboard on the scheduling critical path; Scoreboard spec §1.2 lists IQ as a `getReg` caller. Apparent contradiction.
- **Validity**: **VALID (confirmed).** See Cross-Block Conflict 1 below for full evidence. The IQ spec's view matches gem5 C++; the Scoreboard spec's §1.2 attribution is incorrect.
- **Decision**: **CROSS-BLOCK CONFLICT → flag for main-agent arbitration.** See Cross-Block Conflicts §1.

### Issue 16 — (MINOR) `addIfReady` for mem insts self-enqueues vs C++ `regsReady`-and-return

- **Review claim**: §4.3 `addIfReady` (lines 358–368) for a mem ref pushes directly to `readyInsts`; C++ calls `memDepUnit.regsReady(inst)` and returns (does not push).
- **Validity**: **VALID (confirmed).** C++ evidence: `inst_queue.cc:1543-1552`:
  ```cpp
  if (inst->isMemRef()) {
      memDepUnit[inst->threadNumber].regsReady(inst);
      return;
  }
  ```
  The C++ routes mem-inst readiness through the MDU so the MDU controls the final enqueue (via `addReadyMemInst` when `memDeps==0`). The CL §4.3 `addIfReady` short-circuits this: if a mem inst's regs become ready via `wakeDependents` *before* the MDU has resolved mem deps, the CL pseudocode would push to `readyInsts` (gated by `mem_deps_ready`), but the MDU is bypassed for the `regsReady` notification — so the MDU's `memDeps==0` check for that inst may never fire correctly.
- **HW adaptation**: The MDU is **internal to the IQ** (§3.8: "One MemDepUnitCL instance per thread, instantiated and connected internally by the IQ"). So this is purely internal to the IQ block (IQ↔its own sub-component), not a cross-block conflict.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§4.3 `addIfReady`): match C++ — for mem refs, call `memDepUnit[tid].regsReady(inst)` and return; do NOT self-enqueue:
  ```
  def addIfReady(iq_idx):
      e = state_iq_entry[iq_idx]
      if not e.can_issue or e.squashed: return
      if e.is_mem_ref:
          memDepUnit[e.tid].regsReady(e.inst)    # C++ 1549; MDU controls final enqueue
          return
      if all(e.src_ready[0..num_srcs-1]) and not any(e.broadcast_wakeup_pending):
          state_readyInsts[e.op_class].push_oldest(e)
          update_listOrder(e.op_class, e.seqNum)
  ```
  The MDU then pushes `mdu_wakeup` when `memDeps==0 && regsReady`, which routes through `addReadyMemInst` (§4.3 line 354). This matches C++ and the MemDepUnit spec §3.3 (`regsReady` → `pushWakeup` if `memDeps==0`).

### Issue 17 — (NIT/MINOR) `inIQ` field referenced but not declared

- **Review claim**: §4.4 line 435 and §4.9 line 542 set `inIQ = 0`, but §3.5 per-entry table doesn't list `inIQ`.
- **Validity**: **VALID (confirmed).** C++ evidence: `dyn_inst.hh:810` defines `clearInIQ()` (clears an `iq`/`inIQ` flag bit); the CL spec sets `inIQ` but never declares it. §3.5 lists `valid`/`issued`/`executed`/`can_commit`/`squashed` but not `inIQ`.
- **HW adaptation**: `inIQ` is distinct from `issued` — a mem inst remains `inIQ` after issue (until `wakeDependents`/`completeInst` clears it), whereas a non-mem inst clears `inIQ` at issue. This distinction is exactly what the §4.4 line 435 conditional (`if not inst.is_mem_ref: inIQ = 0`) captures, matching C++ `inst_queue.cc:999-1002`.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§3.5): add `inIQ` to the per-entry table:
  ```
  | `inIQ` | 1 | Entry is in the IQ (cleared at issue for non-mem; at completion for mem). Drives squash Path A/B vs issued-path routing (C++ clearInIQ, dyn_inst.hh:810). |
  ```

### Issue 18 — (MINOR) Missing HW design parameters

- **Review claim**: §8 missing `IQ_BANK_SIZE`, `IQ_WAKEUP_BYPASS_ENABLE`, `IQ_MEMDEPS_ZERO_FAST_PATH`, `IQ_INSERT_ACK_PIPELINED`, `IQ_PRODUCER_TABLE_*_PORTS`.
- **Validity**: **VALID.** These affect observable cycle-accurate behavior (especially `IQ_MEMDEPS_ZERO_FAST_PATH` and `IQ_INSERT_ACK_PIPELINED`).
- **HW adaptation**: These are HW-relevant trade-offs; adding them improves RTL expressiveness.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§8): add at minimum:
  ```
  | `IQ_MEMDEPS_ZERO_FAST_PATH` | true | Skip MDU insert when inst has no mem deps (saves 1 cycle on the mem-inst dispatch path) |
  | `IQ_INSERT_ACK_PIPELINED` | false | If true, `insert_ack` is registered (1-cycle) rather than combinational |
  ```
  Defer `IQ_BANK_SIZE`/`IQ_WAKEUP_BYPASS_ENABLE`/`IQ_PRODUCER_TABLE_*_PORTS` to a follow-up (they require deeper SRAM-banking structure spec).

### Issue 19 — (MINOR) `iq_fatal_error` not declared as output

- **Review claim**: §3.1 line 139 and §4.2 line 294 reference `iq_fatal_error` but §2.9 doesn't declare it.
- **Validity**: **VALID.** Internal consistency gap.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§2.9): add `iq_fatal_error | 1 | Asserted on double-produce / consumer-pool exhaustion / qualifier 11. Latched; cleared only on reset.`

### Issue 20 — (MINOR) Partial-accept / per-slot `insert_ack` semantics undefined

- **Review claim**: §2.1/§4.1 don't define per-slot accept when some `MaxWidth` slots are ready and others aren't.
- **Validity**: **VALID.** The `insert_ack[slot]` (§4.1 line 229) is per-slot but the partial-accept behavior is unstated.
- **HW adaptation**: Per-slot ack is the HW-natural model (each dispatch lane independently acknowledged).
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§2.1): add *"Each dispatch slot is acknowledged independently: `insert_ack[slot] = insert.rdy() per-slot`. A cycle may accept a subset of `MaxWidth` slots (partial accept); unacknowledged slots are replayed by Dispatch next cycle. The IQ processes acknowledged slots in program order (slot 0 → MaxWidth-1) in `@update_ff`."*

### Issue 21 — (MINOR) Single-cycle `@update_ff` workload

- **Review claim**: §5.2 places too much work in one `@update_ff` edge for `IQSize ≥ 64`.
- **Validity**: **VALID concern.** The §5.2 edge does squash + wakeups + MDU wakeups + FU completions + issue commit + inserts + nonSpec + commit + replay drain in one edge.
- **HW adaptation**: Real RTL would pipeline the `@update_ff` work across 2–3 edges for large IQs. The spec acknowledges multi-cycle squash (§5.3) but not multi-cycle wakeup/insert.
- **Decision**: **Purely internal to IQ → propose fix (note + ceiling).**
- **Proposed spec change** (§5.2): add a note: *"For `IQSize ≤ 64` with `MaxWidth ≤ 4` and `IQ_MAX_WAKEUP_FANOUT ≤ IssueWidth`, the `@update_ff` edge is assumed to fit one clock period. For larger configs, `up_apply_wakeups` and `up_commit_inserts` may be split across 2 edges (wakeups commit in edge N→N+1, inserts in N+1→N+2), adding 1 cycle to the insert→select-eligible latency (§5.3). The single-edge model is the default; the multi-edge split is selected via `IQ_UPDATE_FF_STAGES` (§8, default 1)."*

### Issue 22 — (MINOR) `broadcast_wakeup_pending` scan cost

- **Review claim**: §4.3 lines 339–345 scan O(IQSize × MaxSrcRegs) when set; default `IQ_BROADCAST_WAKEUP_SCAN_CYCLES=1` only feasible for `IQSize ≤ 128`.
- **Validity**: **VALID.** The scan is a rare path (consumer-pool overflow) but area-expensive in HW.
- **Decision**: **Purely internal to IQ → propose fix (note).**
- **Proposed spec change** (§3.5 or §8): add a note: *"The `broadcast_wakeup_pending` scan is a parallel compare over `IQSize × MaxSrcRegs` bits. Area cost ≈ `IQSize × MaxSrcRegs` comparators; feasible for `IQSize ≤ 128`. For larger IQs, set `IQ_BROADCAST_WAKEUP_SCAN_CYCLES > 1` (multi-cycle sequential scan) or increase `IQ_DEP_GRAPH_CONSUMER_POOL_SIZE` to make overflow rare."*

### Issue 23 — (MINOR) Consumer-pool back-pointers not invalidated at squash

- **Review claim**: §4.9 removes squashed consumers from the dep-graph head list (line 534) but doesn't invalidate consumer-pool entries; dangling back-pointers possible.
- **Validity**: **VALID.** The §4.9 `state_dependGraph[src].remove(inst)` should free the consumer-pool node (matching C++ `dependGraph.remove`, which splices the node out and returns it to the free list). The spec should make this explicit. In gem5 C++, `dependGraph.remove` (`dep_graph.hh`) unlinks the node; the consumer pool node is freed as part of `remove`. The CL spec's `remove` op (§3.1) is listed but its back-pointer invalidation is not spelled out.
- **HW adaptation**: None — the C++ already frees the node on `remove`; the CL spec just needs to state it.
- **Decision**: **Purely internal to IQ → propose fix (clarification).**
- **Proposed spec change** (§3.1 `remove` op and §4.9): clarify that `state_dependGraph[src].remove(inst)` walks the consumer chain, splices out the node(s) matching `inst.seqNum`, sets `state_consumerPool[node].valid = 0`, and pushes `node` to `state_consumerFreeList`. This invalidates the `consumer_iq_idx` back-pointer. Add to §4.9 line 534 a note: *"consumer-pool nodes for squashed consumers are freed by `remove` (back-pointers invalidated)."*

### Issue 24 — (MINOR) Pseudocode variable scope ambiguity

- **Review claim**: §4.3 line 343 `broadcast_wakeup_pending[i]` and line 365 `any(...)` are ambiguous; `i` is the inner loop var while `iq_idx` is implicit.
- **Validity**: **VALID.** Clarity issue.
- **Decision**: **Purely internal to IQ → propose fix (wording).**
- **Proposed spec change** (§4.3): qualify as `state_iq_entry[iq_idx].broadcast_wakeup_pending[i]` and note *"in HW, `any(broadcast_wakeup_pending)` is an OR-reduction over the `MaxSrcRegs` bit-vector."*

### Issue 25 — (NIT) Per-entry `wb_outstanding` unused

- **Review claim**: §3.5 line 186 declares per-entry `wb_outstanding` (width 1); §3.7 has global `state_wbOutstanding`; only the global is used in §4.
- **Validity**: **VALID.** The C++ has only the global `wbOutstanding` (`inst_queue.hh:517`); there is no per-entry `wb_outstanding` in C++. The per-entry field is a leftover.
- **Decision**: **Purely internal to IQ → propose fix.**
- **Proposed spec change** (§3.5): remove the `wb_outstanding` per-entry field (it's unused; the global `state_wbOutstanding` suffices).

### Issue 26 — (NIT) `fuSquash` invariant stated only negatively

- **Review claim**: §2.5 line 73 states `fuSquash` is "Full-pipeline-flush only" and "Per-thread SMT squash must NOT call this" — a negative statement.
- **Validity**: **VALID.** Clarity issue.
- **Decision**: **Purely internal to IQ → propose fix (wording).**
- **Proposed spec change** (§2.5): add a positive description: *"Called by IEW only on a full-CPU flush (all threads). Per-thread SMT squash does NOT call `fuSquash`; instead, in-flight FU completions fire normally and the IQ discards completions for squashed instructions via the `inst.squashed` check in `up_apply_completions` (§4.5) — matching gem5 C++ `isSquashedInIQ()` behavior."*

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: IQ `getReg` caller relationship

- **IQ view** (CL IQ spec §2.10, line 113): *"The IQ does **not** query the main Scoreboard on the scheduling critical path. Initial readiness comes from Rename via `iqii_src_ready[]`; subsequent readiness changes are tracked by the IQ-internal `regScoreboard` (Section 3.2)."*
- **Scoreboard view** (CL Scoreboard spec §1.2): lists `getReg` callers as *"Rename (source readiness + WAW hazard), IQ (dispatch-time init)"* with bandwidth `MaxDispatchWidth × MaxSrcRegs` for the IQ. Parent `O3_Execution_Spec.md` §2.7 Operations table also lists "IQ" as a `getReg` caller, and §1.4 says *"The IQ queries the Scoreboard (via its internal shadow copy)"* (ambiguous — "internal shadow copy" is the IQ's own `regScoreboard`, not the main Scoreboard).
- **gem5 C++ behavior**:
  - `rename.cc:1099`: `if (scoreboard->getReg(renamed_reg))` — **Rename** queries the main Scoreboard for source readiness.
  - `rename.cc:1106` (per the Scoreboard response's evidence): Rename calls `inst->markSrcRegReady(src_idx)` to populate the `readySrcIdx[]` snapshot carried in the DynInst.
  - `inst_queue.cc:1466`: `addToDependents` reads `new_inst->readySrcIdx(src_reg_idx)` — the **Rename-propagated snapshot**, NOT a main-Scoreboard query.
  - `inst_queue.cc:1475`: `addToDependents` checks `regScoreboard[src_reg->flatIndex()]` — the **IQ-internal shadow** (`regScoreboard`, `inst_queue.hh:533`), NOT the main Scoreboard.
  - Grep of `inst_queue.cc` for `scoreboard`/`getReg`: **only 4 hits, all referring to the IQ-internal `regScoreboard`** (lines 249, 1167, 1469, 1530). The IQ holds **no** `Scoreboard*` and never calls `Scoreboard::getReg()`.
  - Conclusion: **Rename is the sole `getReg` caller for source-readiness.** The IQ consumes Rename's `readySrcIdx[]` snapshot + its own internal `regScoreboard` shadow. The IQ→Scoreboard `getReg` interface does **not** exist in gem5.
- **HW-friendliness analysis**:
  - **IQ-not-querying-Scoreboard (IQ spec's view)**: more HW-friendly. (a) Avoids a wide `MaxDispatchWidth × MaxSrcRegs` combinational read-port fanout into the central Scoreboard bit-array on the dispatch critical path; (b) the IQ shadow (`regScoreboard`) is a small local structure updated only by `addToProducers` (clear) / `wakeDependents` (set) — one bit per producer event, no per-dispatch query traffic to a shared structure; (c) matches the established O3 scheduler convention of a "wake CAM + ready-bit shadow" inside the scheduler. This is exactly the design gem5 chose.
  - **IQ-querying-Scoreboard (Scoreboard spec's §1.2 view)**: less HW-friendly. Requires the central Scoreboard to expose `MaxDispatchWidth × MaxSrcRegs` combinational read ports dedicated to the IQ dispatch path, on top of Rename's `MaxRenameWidth × MaxSrcRegs` ports. This doubles the read-port count on a shared structure and places the IQ dispatch on the Scoreboard read critical path.
- **Recommendation**: **Adopt the IQ spec's view** (Rename is the sole `getReg` caller; IQ uses `iqii_src_ready[]` from Rename + its internal `regScoreboard`). This matches gem5 C++ and is more HW-friendly. The Scoreboard spec §1.2 should drop "IQ (dispatch-time init)" from the `getReg` caller list, `NumIQReadPorts` (SB §7) should be documented as 0 (or removed), and the parent `O3_Execution_Spec.md` §2.7 Operations table / §1.4 should be reworded to clarify that the IQ uses an internal shadow (not the main Scoreboard) on the scheduling path. **Flagged for main-agent arbitration** because it requires coordinated edits to the IQ spec, Scoreboard spec, and parent spec.

### Conflict 2: FU completion timing & FU-free ownership

This conflict has two facets: (a) completion *timing* (`N+opLatency-1` vs `N+opLatency`), and (b) FU-free *ownership* (IQ frees vs FUPool self-frees).

#### Facet 2a: Completion timing

- **IQ view** (CL IQ spec §6.1, line 621): *"FU completion (multi-cycle) | `op_latency` cycles | FUPool schedules `fu_complete` at issue + `op_latency - 1`"* — i.e., completion at `N + opLatency - 1` (matches gem5).
- **FUPool view** (CL FUPool spec §4.3 "Relationship to gem5", §5.2): *"The CL model fires one cycle later (`N + opLatency`) because the allocation commits at the next clock edge."* The counter is loaded with `opLatency - 1` at the allocation edge (visible at `N+1`) and decrements from `N+1`, reaching 0 at `N + opLatency`.
- **gem5 C++ behavior**: `inst_queue.cc:962-963`: `cpu->schedule(execution, cpu->clockEdge(Cycles(op_latency - 1)))` — the `FUCompletion` event fires at `clockEdge(opLatency - 1)`, i.e., `N + opLatency - 1` where N is the issue tick. So **gem5 fires at `N + opLatency - 1`** (matches the IQ spec's note, not the FUPool CL spec's `N + opLatency`).
- **HW-friendliness analysis**:
  - **FUPool CL model (`N + opLatency`)**: more HW-friendly. A registered down-counter loaded at the allocation edge (visible next cycle) with a clean combinational zero-detect is the natural RTL structure. The 1-cycle shift is a direct consequence of the CL "state commits at next edge" convention (§1.1) — the allocation cannot begin decrementing in the issue cycle because `unitBusy`/`completionCounter` are registered.
  - **gem5 model (`N + opLatency - 1`)**: less HW-friendly. Achieving `N + opLatency - 1` requires either (a) a combinational load-and-decrement in the issue cycle (defeats the registered-select model), or (b) loading the counter with `opLatency - 2` (for `opLatency ≥ 2`), which is a less intuitive load value. The FUPool spec §4.3 explicitly notes this option: *"An implementation that requires bit-exact gem5 timing may load the counter with `opLatency - 2` instead."*
- **Recommendation**: **Adopt the FUPool CL model (`N + opLatency`)** as the default (more HW-friendly, clean registered counter). The IQ spec §6.1 note should be updated from `issue + op_latency - 1` to `issue + op_latency` to match the FUPool CL spec. The 1-cycle shift relative to gem5 is transparent **as long as the IQ treats `fu_complete_valid` as the authoritative completion signal** (FUPool spec §4.3 already states this; the IQ must NOT count cycles using `fu_op_latency`). For bit-exact gem5-trace matching, the `opLatency - 2` counter-load option may be selected. **Flagged for main-agent arbitration** because it requires coordinated edits to IQ §6.1/§5.3 and confirmation that the 1-cycle shift is acceptable across the O3 timing budget.

#### Facet 2b: FU-free ownership (non-pipelined FU on completion)

- **IQ view** (CL IQ spec §4.5, line 460): `if c.free_fu: pass` — *"FUPool already freed non-pipelined FU"*. (But §2.5 declares `freeUnitOnCompletion` — see Issue 4.)
- **FUPool view** (CL FUPool spec §4.3, lines 259–260; §2.5): the FUPool **self-clears** `unitBusy` for non-pipelined FUs on completion (`if !completionPipelined[fu]: unitBusy[fu] ← 0`); `fu_complete_free_fu` is *"Indicative (not a command)"* — the IQ must NOT call `freeFU`.
- **gem5 C++ behavior**: `inst_queue.cc:833-836` — `processFUCompletion` calls `fu_pool->freeUnitNextCycle(fu_idx)` when `fu_pool` is non-null. The `FUCompletion` event (created at `inst_queue.cc:960`) carries the `fu_pool` pointer and the `freeFU` flag (`setFreeFU()` at line 968 for non-pipelined); `FUCompletion::process()` (`inst_queue.cc:206-214`) passes `fu_pool` to `processFUCompletion` iff `freeFU`. So **gem5 has the IQ free the FU** (via `freeUnitNextCycle`); the FUPool does NOT self-clear on completion (it only drains `unitsToBeFreed` via `processFreeUnits` at `iew.cc:1444`).
- **HW-friendliness analysis**:
  - **FUPool self-clear (CL FUPool spec's model)**: more HW-friendly. The FUPool owns `unitBusy` and the completion counter / `completionPipelined` flag, so it has all the information to self-clear without an IQ→FUPool callback on the completion path. This removes a cross-block method call from the completion critical path and keeps the busy-bit lifecycle entirely within the FUPool.
  - **IQ frees (gem5 C++ model)**: less HW-friendly. Requires the IQ to call back into the FUPool on every non-pipelined completion, adding a cross-block dependency on the completion path. The gem5 structure is an artifact of its event-callback design (the `FUCompletion` event lives in the IQ and carries the `fu_pool` pointer).
- **Recommendation**: **Adopt the FUPool CL spec's self-clear model** (FUPool owns `unitBusy` and self-clears on completion; `free_fu` is informational only). This is more HW-friendly and the FUPool spec is already self-consistent. The IQ spec should align by: (a) **removing** `freeUnitOnCompletion` from §2.5 (Option A in Issue 4), (b) keeping the §4.5 `if c.free_fu: pass` behavior (IQ does nothing; FUPool already freed). This resolves the internal inconsistency (Issue 4) and aligns IQ with FUPool. The deviation from gem5 C++ (IQ frees) is a deliberate, documented CL/HW adaptation. **Flagged for main-agent arbitration** because it touches the IQ↔FUPool interface contract (§2.5/§2.6) and requires confirmation that the FUPool spec's self-clear model is the agreed cross-block design.

---

## Summary Table

| # | Issue | Validity | Action | Owner |
|---|-------|----------|--------|-------|
| 1 | (Blocker) `isAlwaysReady` skip in `addToDependents`/`addToProducers` | VALID (C++ 1473, 1517) | **Fix** — add skip to §4.2 | IQ (internal) |
| 2 | `wakeDependents` if/elif double-`completeInst` | VALID (C++ 1097-1109) | **Fix** — change 2nd `if` to `elif` | IQ (internal) |
| 3 | Operator precedence in barrier condition | VALID (Python `and`>`or`) | **Fix** — resolved by `elif` (Issue 2) | IQ (internal) |
| 4 | `freeUnitOnCompletion` contradiction §2.5 vs §4.5 | VALID (C++ 833-836 IQ frees) | **Arbitrate** — Conflict 2b (FUPool self-clear vs IQ frees) | **Main agent (IQ↔FUPool)** |
| 5 | Deferred-wakeup resume missing | VALID (C++ has no cap; CL-only addition) | **Fix** — add resume prologue in `up_apply_wakeups` | IQ (internal) |
| 6 | Missing `clearInIQ`/`memOpDone` for mem insts | VALID (C++ 1103-1104) | **Fix** — add to mem-inst branch (folded into Issue 2) | IQ (internal) |
| 7 | Missing pinned-register handling | VALID (C++ 1126-1135) | **Fix** — declare SVE out of scope in §1 (RISC-V target) | IQ (internal) |
| 8 | Missing `recordProducer` for NOPs | VALID (C++ iq.hh:306; iew.cc:1058) | **Fix** — add `recordProducer` to §2.1 | IQ (internal, IEW-facing) |
| 9 | `doSquash` missing `isAlwaysReady` skip | VALID (C++ 1435) | **Fix** — add skip to §4.9 | IQ (internal) |
| 10 | `lookup_*_by_seqnum` unspecified CAM | VALID (gem5 carries DynInstPtr, no lookup) | **Fix** — define `state_seqnum_cam` in §3 | IQ (internal) |
| 11 | `state_instList` deque not synthesizable | VALID (C++ uses `std::list`) | **Fix** — specify doubly-linked list in §3.6 | IQ (internal) |
| 12 | `processFUCompletion` squash-check diverges from C++ | VALID (C++ 822-843 no check) | **Document** as deliberate deviation (or align) | IQ (internal) |
| 13 | Store-conditional not special-cased in squash | VALID (C++ 1356, 1386-1387) | **Fix** — add SC clause + no-op pop in §4.9 | IQ (internal) |
| 14 | `isAcqRelBarrier` undefined | VALID (C++ 1348-1351) | **Fix** — define in §3.5/§4.9 | IQ (internal) |
| 15 | IQ↔Scoreboard `getReg` caller relationship | VALID (C++ rename.cc:1099; IQ uses shadow) | **Arbitrate** — Conflict 1 | **Main agent (IQ↔Scoreboard)** |
| 16 | `addIfReady` mem insts self-enqueue vs `regsReady` | VALID (C++ 1543-1552) | **Fix** — call `memDepUnit.regsReady`, return | IQ (internal, MDU sub-comp) |
| 17 | `inIQ` field not declared in §3.5 | VALID (C++ dyn_inst.hh:810) | **Fix** — add `inIQ` to §3.5 | IQ (internal) |
| 18 | Missing HW params (§8) | VALID | **Fix** — add `IQ_MEMDEPS_ZERO_FAST_PATH`, `IQ_INSERT_ACK_PIPELINED` | IQ (internal) |
| 19 | `iq_fatal_error` not declared as output | VALID | **Fix** — declare in §2.9 | IQ (internal) |
| 20 | Partial-accept / per-slot `insert_ack` undefined | VALID | **Fix** — add per-slot ack semantics to §2.1 | IQ (internal) |
| 21 | Single-cycle `@update_ff` workload | VALID concern | **Fix** — note multi-cycle option + IQSize ceiling in §5.2 | IQ (internal) |
| 22 | `broadcast_wakeup_pending` scan cost | VALID | **Fix** — note area cost in §3.5/§8 | IQ (internal) |
| 23 | Consumer-pool back-pointers not invalidated at squash | VALID | **Fix** — clarify `remove` frees node in §3.1/§4.9 | IQ (internal) |
| 24 | Pseudocode variable scope ambiguity | VALID | **Fix** — wording cleanup in §4.3 | IQ (internal) |
| 25 | Per-entry `wb_outstanding` unused | VALID (C++ only global) | **Fix** — remove per-entry field from §3.5 | IQ (internal) |
| 26 | `fuSquash` invariant stated negatively | VALID | **Fix** — add positive description in §2.5 | IQ (internal) |

---

## Recommended Fix Priority

1. **Issue 1 (Blocker)** — `isAlwaysReady` skips in `addToDependents`/`addToProducers`. Without this, the model false-asserts or deadlocks on any instruction touching a fixed-mapping register.
2. **Issues 2, 3, 6** — `wakeDependents` `if`→`elif` + `clearInIQ`/`memOpDone`. One-line-each correctness fixes with large blast radius (squash mis-routing, double `completeInst`).
3. **Issue 5** — deferred-wakeup resume. Without it, `IQ_MAX_WAKEUP_FANOUT < full chain` deadlocks.
4. **Issues 9, 13, 14** — squash-path correctness (`isAlwaysReady` skip, store-conditional, `isAcqRelBarrier`).
5. **Issues 10, 11** — HW-structure specs (`seqnum_cam`, `instList` doubly-linked list) for RTL realizability.
6. **Issue 8** — `recordProducer` for bypassed insts (prevents producer-deadlock for NOP-with-dest).
7. **Issue 7** — SVE scope declaration.
8. **Issues 4, 15 (Cross-Block Conflicts 2b, 1)** — main-agent arbitration; do not unilaterally resolve.
9. Remaining Minor/Nit (16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 12) — follow-up pass.

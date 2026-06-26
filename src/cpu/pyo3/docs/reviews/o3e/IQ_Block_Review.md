# IQ Block — Spec Review

> **CL spec:** `src/cpu/pyo3/docs/block_spec_cl/IQ_Block_Spec.md` (813 lines)
> **gem5 spec:** `src/cpu/pyo3/docs/block_spec_gem5/IQ_Block_Spec.md` (1657 lines)
> **Parent spec:** `src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md`
> **C++ source:** `src/cpu/o3/inst_queue.hh`, `src/cpu/o3/inst_queue.cc`, `src/cpu/o3/dep_graph.hh`
> **Sibling specs consulted:** `Scoreboard_Block_Spec.md`, `MemDepUnit_Block_Spec.md`, `IEW_Block_Spec.md`
> **Reviewer notes:** All claims about gem5 behavior were cross-checked against `inst_queue.cc`. Line numbers cite the CL spec unless prefixed with "gem5 spec" or "C++".

---

## Summary

The CL IQ spec is well-structured, hardware-implementation friendly, and captures the bulk of the gem5 InstructionQueue semantics in a register-select timing model that is appropriate for RTL. The layering (`@update_ff` commits state, `@update_once` does combinational select/issue with no `state_*` mutation) is clearly documented, the data-structure-to-HW mapping is spelled out, and the timing/phase ordering in §5 is the clearest part of the document.

However, the spec has **one blocker-level omission** that will produce incorrect functional behavior relative to gem5: the `isAlwaysReady()` skip in `addToDependents`/`addToProducers` is missing. Without it, the IQ will attempt to insert dependency edges and producer entries for serializing / fixed-mapping registers (e.g. control regs, SVE predicate-false regs) that gem5 intentionally bypasses, which breaks the double-produce invariant and pollutes the dep graph. There are also several **major** correctness issues in the `wakeDependents` pseudocode (a double-`completeInst` bug from using two `if` statements instead of `if/else if`, plus an operator-precedence bug), a missing deferred-wakeup resume mechanism, and missing `clearInIQ()`/`memOpDone()`/pinned-register handling.

**Overall verdict: NEEDS REVISION.** The blocker and the `wakeDependents` correctness bugs must be fixed before this spec can serve as a faithful CL executable model.

---

## 1. Coverage

The spec covers the core scheduling loop (insert → dep-track → wakeup → select → issue → completion), the memory-replay state machine, the non-speculative/barrier flow, squash, SMT partitioning, and the registered-select timing model. Against the gem5 reference and C++ source, the following gaps were found.

### 1.1 (BLOCKER) Missing `isAlwaysReady` skip in `addToDependents` and `addToProducers`

The CL spec `addToDependents` (§4.2, lines 273–289) iterates `inst.numSrcRegs` and gates on `src_ready[i]` then `state_regScoreboard[...]`, but **never checks `isAlwaysReady`** for the source register. Likewise `addToProducers` (§4.2, lines 291–300) iterates dest regs and asserts the double-produce invariant, but **never checks `isAlwaysReady`** for the dest register.

The C++ source explicitly skips these registers in both functions:
- `addToDependents`, `inst_queue.cc` lines 1473–1474: `if (src_reg->isAlwaysReady()) { continue; }`
- `addToProducers`, `inst_queue.cc` lines 1517–1518: `if (dest_reg->isAlwaysReady()) { continue; }`

The C++ comment at line 1515–1516 explains why: *"Some registers have fixed mapping, and there is no need to track dependencies as these instructions must be executed at commit."* These are the serializing / fixed-mapping registers (misc/control regs, and some SVE predicate registers). Without this skip:

1. `addToProducers` will execute `state_dependGraph[preg].producer_valid = 1` and `state_regScoreboard[preg] = 0` for a register that has no real producer lifecycle. Because such registers are never "written back" by a normal instruction, `producer_valid` stays 1 forever and the double-produce assertion at CL line 294 will fire on the next dispatch targeting the same arch reg — i.e. a false `iq_fatal_error`.
2. `addToDependents` will attempt to insert a consumer edge for a register that has no producer, so the consumer never gets woken (the producer edge is never drained), and the instruction deadlocks in the IQ.

The CL spec's `wakeDependents` (§4.3, line 318) *does* have `if inst.destIsAlwaysReady[d]: continue` for the dest-reg loop, so the spec is internally inconsistent: it skips `isAlwaysReady` on the produce side of the wakeup but not on the produce side of the insert. The gem5 spec (§2.1.4 / §2.4) documents this skip in both places. **This must be added to the CL spec's `addToDependents` and `addToProducers`.**

### 1.2 (MAJOR) Missing deferred-wakeup resume mechanism

CL §4.3 lines 320–337 implement the `IQ_MAX_WAKEUP_FANOUT` cap: when a producer's consumer chain exceeds the per-cycle fanout, the loop sets `state_dependGraph[preg].wakeup_pending = 1` (line 337) and stops. The spec **never describes how `wakeup_pending` is resumed** in a subsequent cycle. There is no pseudocode path that re-enters the drain loop when `wakeup_pending == 1`, and `wakeup_pending` is only cleared (line 334) inside the same block that sets it. As written, a deferred wakeup is a permanent deadlock for the unconsumed tail of the chain.

The C++ `wakeDependents` (lines 1143–1160) has no fanout cap at all — it drains the entire chain in one call via `dependGraph.pop(...)` in a `while` loop. So the CL spec's `IQ_MAX_WAKEUP_FANOUT` / `wakeup_pending` mechanism is a CL-only addition for HW friendliness, but its resume semantics are unspecified. The gem5 spec (§2.3, deferred-wakeup discussion) describes a multi-cycle resume. **The CL spec must add a resume path** (e.g. an `@update_ff` step at the top of `up_apply_wakeups` that scans for `wakeup_pending` heads and continues draining them).

### 1.3 (MAJOR) Missing `clearInIQ()` and `memOpDone(true)` in `wakeDependents` for mem insts

CL §4.3 lines 313–315 handle the memory-instruction / barrier side-effects of `wakeDependents` by calling `memDepUnit[inst.tid].completeInst(inst)`. But it omits two calls that the C++ makes for memory instructions (`inst_queue.cc` lines 1103–1104):

```
completed_inst->clearInIQ();
completed_inst->memOpDone(true);
```

`clearInIQ()` clears the `inIQ` bit so that a subsequent squash of this instruction takes Path B (issued, not in IQ) rather than mis-handling it; `memOpDone(true)` marks the memory op as completed so that `doSquash`'s `!memOpDone()` check (C++ line 1343) routes it correctly. Without these, the squash FSM in CL §4.9 will mis-classify completed memory instructions (the CL §4.9 line 531 condition `inst.isMemRef and not inst.memOpDone` will be true for a completed mem inst that lacks `memOpDone`), causing it to walk consumer edges that were already drained. **Add `clearInIQ`/`memOpDone` to the CL `wakeDependents` mem-inst branch.**

### 1.4 (MAJOR) Missing pinned-register handling in `wakeDependents`

ARM SVE pinned registers require multiple writes before the register is "produced". The C++ `wakeDependents` (lines 1126–1135) handles this:

```cpp
dest_reg->decrNumPinnedWritesToComplete();
if (dest_reg->isPinned()) completed_inst->setPinnedRegsWritten();
if (dest_reg->getNumPinnedWritesToComplete() != 0) { ...continue; }  // skip waking dependents
```

The CL spec has **no mention of pinned registers** anywhere (no field in `state_iq_entry` §3.5, no logic in `wakeDependents` §4.3, no parameter in §8). The gem5 spec §2.4 step 3b documents this. For correctness on ARM SVE workloads, the CL spec must add a `pinned_writes_remaining` field per dest reg and the skip-wake logic. (If SVE is explicitly out of scope for the CL model, this should be stated in §1 with a noted limitation.)

### 1.5 (MAJOR) Missing `isAlwaysReady` skip in `doSquash` dest-reg clearing

CL §4.9 lines 539–541 clear `state_dependGraph[d].producer_valid = 0` for every dest reg of a squashed instruction, with an assertion that `consumer_head == INVALID`. The C++ `doSquash` (lines 1429–1440) skips `isAlwaysReady` dest regs (`if (dest_reg->isAlwaysReady()) continue;` at line 1435) — those regs were never registered as producers, so clearing them is a no-op at best and an assertion violation at worst (the CL `addToProducers` would never have set `producer_valid` for them... *if* the §1.1 blocker is fixed). This is downstream of the §1.1 fix but should be made consistent.

### 1.6 (MAJOR) Missing `recordProducer` for NOPs / skipped instructions

The C++ exposes `recordProducer(const DynInstPtr &inst)` (`inst_queue.hh` lines 306–310) which calls only `addToProducers(inst)` without `addToDependents` or `addIfReady`. This is used by the IEW stage for instructions (e.g. NOPs, or instructions that bypass the IQ scheduling path) that still need to establish their dest-reg producer entry so consumers can be woken. The gem5 spec §2.1.5 documents this. The CL spec §2.1–§2.10 has no equivalent method on the IEW→IQ interface. If such instructions exist in the CL pipeline, consumers will deadlock waiting for a producer that was never registered. **Either add a `recordProducer` callee method or document that all instructions go through `insert`/`insertNonSpec`/`insertBarrier`.**

### 1.7 (MINOR) Missing HW design parameters present in gem5 spec §6

The CL spec §8 (lines 786–813) parameters are a subset of the gem5 spec §6. Missing parameters that affect HW structure / timing:

| Parameter | gem5 default | Purpose |
|-----------|--------------|---------|
| `IQ_BANK_SIZE` | configurable | IQ SRAM bank size; affects port count and `IQ_CAM_PARTITION=PartitionedByIQBank` |
| `IQ_WAKEUP_BYPASS_ENABLE` | true | Same-cycle wakeup bypass (relevant if `IQ_WAKE_SELECT_CYCLES=1`) |
| `IQ_MEMDEPS_ZERO_FAST_PATH` | true | Skip MDU insert when inst has no mem deps |
| `IQ_INSERT_ACK_PIPELINED` | false | Whether `insert_ack` is combinational or registered |
| `IQ_PRODUCER_TABLE_READ_PORTS` / `WRITE_PORTS` | configurable | Producer-table SRAM port count |

These are not fatal for a first CL model, but their absence means the CL spec cannot express several HW-relevant trade-offs the gem5 spec covers. **Add at least `IQ_MEMDEPS_ZERO_FAST_PATH` and `IQ_INSERT_ACK_PIPELINED`** since they affect observable cycle-accurate behavior.

### 1.8 (MINOR) Missing output signals

CL §2.9 (lines 99–105) lists `bc_free_iq_entries`, `bc_iq_count`, `iq_free_entries`, `iq_has_ready`. The gem5 spec additionally exposes:
- `bc_used_iq` (per-thread used count, distinct from `bc_iq_count` semantics in some configs)
- `iq_fatal_error` (asserted on double-produce / consumer-pool exhaustion / qualifier `11`)
- `iq_wake_count` (wakeups issued this cycle, for stats/throttling)

The CL spec references `iq_fatal_error` in §3.1 line 139 and §4.2 line 294 (`... → iq_fatal_error`) but never declares it as an output signal in §2.9. **Declare `iq_fatal_error` as an output.**

### 1.9 (MINOR) Missing partial-failure / backpressure semantics for inserts

CL §2.1 `insert.rdy()` (line 33) is `count[tid] < maxEntries[tid] AND IQ has free entries`, and §4.1 line 225 early-returns if `not insert.rdy()`. But the spec does not define what happens when some of the `MaxWidth` dispatch slots are ready and others are not in the same cycle (partial accept), nor how `insert_ack[]` (line 229) correlates to a per-slot accept vs. a per-call accept. The gem5 spec §2.1 spells out per-slot ack semantics. **Add a sentence on partial-accept behavior.**

---

## 2. Control / Data Flow Correctness

### 2.1 (MAJOR) `wakeDependents` double-`completeInst` bug — two `if`s instead of `if/else if`

CL §4.3 lines 313–315:

```
if inst.isMemRef: memDepUnit[inst.tid].completeInst(inst)   # notify MDU
if inst.isReadBarrier or inst.isWriteBarrier and not inst.isMemRef:
    memDepUnit[inst.tid].completeInst(inst)                 # barrier releases mem insts
```

These are two independent `if` statements. The C++ source (`inst_queue.cc` lines 1097–1109) uses `if (isMemRef) { ... } else if (isReadBarrier || isWriteBarrier) { ... }` — i.e. mutually exclusive. The CL form has two consequences:

1. **Double `completeInst` for a memory barrier.** A full memory barrier that `isMemRef` (acquire/release fence) would hit the first `if`, and — because `isWriteBarrier` may also be true — may also hit the second `if` depending on the precedence resolution (see §2.2). Either way the structure is wrong: gem5 guarantees `completeInst` is called exactly once per completed instruction.
2. **Semantic divergence:** in gem5, a non-mem barrier (pure read/write barrier that is not a memref) takes the `else if` branch only; a memref takes the `if` branch only. The CL spec must use `elif` (or restructure) to match.

**Fix:** change the second `if` to `elif`, and drop the `and not inst.isMemRef` guard (it becomes implicit).

### 2.2 (MAJOR) Operator-precedence bug in `wakeDependents` barrier condition

The expression on CL line 314:

```
if inst.isReadBarrier or inst.isWriteBarrier and not inst.isMemRef:
```

In Python (and in the pseudocode's evident intent), `and` binds tighter than `or`, so this parses as:

```
if inst.isReadBarrier or (inst.isWriteBarrier and not inst.isMemRef):
```

This means a **read barrier that IS a memref** still triggers the second `completeInst` call (because `isReadBarrier` alone is sufficient). That contradicts the apparent intent (only non-memref barriers) and contradicts gem5. Combined with §2.1, a read-barrier memref would get `completeInst` called twice. **Add parentheses or restructure with `elif`.**

### 2.3 (MAJOR) `freeUnitOnCompletion` inconsistency between §2.5 and §4.5

CL §2.5 line 72 declares a `CallerIfcCL` method:

```
| `freeUnitOnCompletion` | `fu_idx: FUIdxWidth` | Free a non-pipelined FU when its completion event fires. |
```

But CL §4.5 line 460 says:

```
if c.free_fu: pass   # FUPool already freed non-pipelined FU
```

i.e. on `fu_complete`, the IQ does **nothing** for `free_fu=1` because it claims the FUPool already freed the non-pipelined FU. So `freeUnitOnCompletion` is declared in §2.5 but never called in §4.5. The C++ source (`processFUCompletion`, lines 822–843) shows the **IQ itself** calls `fu_pool->freeUnitNextCycle(fu_idx)` when `fu_pool` is non-null (lines 833–836) — the FUPool does *not* pre-free the unit. So the CL §4.5 comment is wrong relative to gem5.

There are two consistent resolutions:
- **(A)** Drop `freeUnitOnCompletion` from §2.5 and have the IQ call `freeUnitNextCycle(fu_idx)` inside `up_apply_completions` when `c.free_fu == 1` (matches C++).
- **(B)** Keep `freeUnitOnCompletion` and call it from §4.5 when `c.free_fu == 1`, and delete the "FUPool already freed" comment.

Either way, the current spec is self-contradictory and diverges from gem5. **Pick one and make §2.5, §4.5, and §4.4 line 442 consistent.**

### 2.4 (MINOR) `processFUCompletion` squash-check diverges from C++

CL §4.5 lines 454–456:

```
if inst.squashed:
    # drop; FU already freed by FUPool if free_fu=1
    state_wbOutstanding -= 1; continue
```

The C++ `processFUCompletion` (lines 822–843) does **not** check squash status — it unconditionally decrements `wbOutstanding` (line 830) and pushes to `instsToExecute` (line 842). The CL spec's squash check is arguably *better* (it avoids forwarding a squashed inst to Writeback), but it is a deliberate deviation from gem5 and should be called out as such, with a note that the gem5 spec §X flags this as a known gem5 deviation. Otherwise a reviewer porting gem5 test traces will see mismatched `wbOutstanding` behavior.

### 2.5 (MINOR) Squash handling does not explicitly treat store-conditionals

CL §4.9 line 536 routes Path C via `if inst.isNonSpec or inst.isAtomic or inst.isBarrier`. The C++ `doSquash` (lines 1354–1408) excludes `isStoreConditional()` from Path B (line 1356) and handles it in Path C with a special condition `!squashed_inst->isStoreConditional() || !squashed_inst->isCompleted()` (line 1386–1387). A store-conditional that has already completed is *not* removed from `nonSpecInsts` on squash (because it was already removed when it became ready). The CL spec's Path C condition does not capture this subtlety, so a completed store-conditional may be double-removed from `state_nonSpecInsts` (the CL §4.9 line 537 `pop` would fire on an absent key). **Add an explicit `isStoreConditional` clause or note that `nonSpecInsts.pop` is a no-op if absent.**

### 2.6 (MINOR) `is_acq_rel` definition in squash is imprecise

CL §4.9 line 533 uses `inst.isAcqRelBarrier` without defining it. The C++ (lines 1348–1351) defines it precisely as `isFullMemBarrier() && (isLoad() || (isStore() && !isStoreConditional()))`. The gem5 spec §2.5 spells this out. **Define `isAcqRelBarrier` in §3.5 or §4.9.**

---

## 3. Consistency (internal + with O3_Execution_Spec)

### 3.1 (MAJOR) Internal inconsistency: `freeUnitOnCompletion` (see §2.3)

Already covered in §2.3. The §2.5 interface table declares the method; §4.5 never calls it and claims the FUPool pre-frees. This is both a correctness issue (relative to gem5) and an internal consistency issue.

### 3.2 (MINOR) IQ ↔ Scoreboard: `getReg` caller relationship

- CL `Scoreboard_Block_Spec.md` §1.2 lists the IQ as a caller of `getReg`.
- CL IQ spec §2.10 line 113 states: *"The IQ does **not** query the main Scoreboard on the scheduling critical path."*

These can be reconciled if the Scoreboard spec's `getReg` refers to the **dispatch-time** initial-readiness query (which feeds `iqii_src_ready[]`), while the IQ spec's statement refers to the **scheduling-critical-path** (post-dispatch) query. But neither spec makes this distinction explicit, so a reader will see a contradiction. The parent `O3_Execution_Spec.md` §1.4 says "IQ queries the Scoreboard (via its internal shadow copy)", which is closer to the IQ spec's view. **Add a clarifying sentence to IQ §2.10 noting that `iqii_src_ready[]` is the dispatch-time snapshot sourced from the Scoreboard, and that no per-cycle `getReg` query occurs.**

### 3.3 (MINOR) `addIfReady` for mem insts: §4.3 vs gem5 routing

CL §4.3 `addIfReady` (lines 358–368) checks `e.is_mem_ref` and, if `mem_deps_ready`, proceeds to push to `state_readyInsts[op_class]`. The C++ `addIfReady` (lines 1535–1573) for a mem ref instead calls `memDepUnit[tid].regsReady(inst)` and **returns** — it does *not* push to the ready queue; the MDU later pushes via `addReadyMemInst`. The CL spec's `addIfReady` for mem insts short-circuits the MDU `regsReady` notification. This is consistent with the CL §4.1 line 251–253 flow (where `insert` of a mem inst calls `memDepUnit.insert` and then `addIfReady` is *not* called for mem insts), but the §4.3 `addIfReady` pseudocode would be reached for a mem inst whose regs become ready via `wakeDependents` *before* the MDU wakeup. In that ordering, the CL spec pushes directly to the ready queue, bypassing the MDU. The C++ routes through `regsReady` so the MDU controls the final enqueue. **Clarify whether CL `addIfReady` for mem insts should call `memDepUnit.regsReady` (matching C++) or self-enqueue.**

### 3.4 (NIT) `inIQ` field referenced but not declared

CL §4.4 line 435 sets `state_iq_entry[iq_idx(inst)].inIQ = 0`, and §4.9 line 542 sets `inst.inIQ = 0`. But the per-entry state table in §3.5 (lines 169–187) does **not** list an `inIQ` field. It lists `issued`/`executed`/`can_commit`/`squashed` but not `inIQ`. Either `inIQ` is a synonym for one of these (likely `valid`?) or it is a missing field. **Add `inIQ` to §3.5 or clarify it is `valid`/`issued`.**

---

## 4. Hardware Implementation Friendliness

The spec is generally strong here — §3.1 explicitly maps the dep graph to a producer SRAM + consumer pool SRAM, §3.3 maps ready queues to age-ordered CAMs, and §5.1 explains the registered-select rationale. The following items need more HW detail.

### 4.1 (MAJOR) `lookup_iq_idx_by_seqnum` / `lookup_inst_by_seqnum` are unspecified CAMs

CL §4.3 line 352 (`iq_idx = lookup_iq_idx_by_seqnum(sn)`) and §4.5 line 453 (`inst = lookup_inst_by_seqnum(c.seqnum)`) invoke lookups by sequence number, but no HW structure for a seqnum→iq_idx (or seqnum→DynInst) CAM is defined in §3. These are O(IQSize) searches in a naive implementation. The MDU wakeup path and the FU-completion path both depend on them. **Add a `state_seqnum_cam[SeqNumWidth → log2(IQSize)]` structure to §3 (or specify that the consumer-pool `consumer_iq_idx` back-pointer is the only index needed and `lookup_*` is a model-level convenience that maps to a CAM in HW).**

### 4.2 (MAJOR) `state_instList` HW structure unspecified

CL §3.6 line 192 declares `state_instList[tid]: deque<DynInstPtr>` and §4.8 (commit) walks it head→tail while §4.9 (squash) walks it tail→head with `erase` of arbitrary elements. A deque supports neither O(1) arbitrary erase nor efficient tail→head walk in HW. The C++ uses `std::list<DynInstPtr>` (doubly-linked, O(1) erase). **Specify the HW structure**: a doubly-linked list per thread with per-entry `prev`/`next` pointers in the IQ SRAM, or a circular buffer with a squash-walk that defers erases. The current "deque" description is not synthesizable as written.

### 4.3 (MINOR) `@update_ff` single-cycle workload

CL §5.2 lines 571–595 places a large amount of work in a single `@update_ff` edge: apply squash, apply wakeups (dep-graph chain walks), apply MDU wakeups, apply FU completions, commit prior issue decisions, apply inserts (with `addToDependents`/`addToProducers`), apply non-spec release, apply commit, drain replay lists. For `IQSize ≥ 64` with `MaxWidth ≥ 4` and fanout-limited wakeups, this is unlikely to fit a single clock period in RTL. The spec acknowledges multi-cycle squash (§5.3 line 625) but not multi-cycle wakeup-commit or multi-cycle insert. **Add a note on whether `up_apply_wakeups` / `up_commit_inserts` may be multi-cycle, or state an explicit `IQSize` ceiling for the single-cycle model.**

### 4.4 (MINOR) `broadcast_wakeup_pending` scan is O(IQSize × MaxSrcRegs)

CL §4.3 lines 339–345: when any `broadcast_wakeup_pending` is set, the spec scans all `IQSize` entries and all `MaxSrcRegs` sources. This is a rare path (consumer-pool overflow), but in HW it is a parallel compare over the whole IQ. The parameter `IQ_BROADCAST_WAKEUP_SCAN_CYCLES` (§8 line 803) partially addresses this, but the default of `1` (combinational) is only feasible for `IQSize ≤ 128`. **Note the area/timing cost in §3.5 or §8.**

### 4.5 (NIT) `consumer_iq_idx` back-pointer width

CL §3.1 line 133 declares `consumer_iq_idx: log2(IQSize)`, but §4.3 line 323 uses it to index `state_iq_entry[cq_idx]`. This is fine, but the spec should note that the consumer pool entry must be invalidated (`.valid = 0`) on squash of the consumer (else dangling back-pointers). The squash path in §4.9 does not walk the consumer pool to invalidate back-pointers for squashed consumers; it only removes the consumer from the dep-graph head list (line 534). A dangling back-pointer could later be followed by a `wakeDependents` for a recycled phys reg. **Add a note on consumer-pool invalidation at squash.**

---

## 5. Conciseness & Clarity

### 5.1 Strengths

- The CL spec is appropriately concise (813 lines vs. the gem5 spec's 1657). It avoids re-deriving gem5 internals and focuses on the CL model's structure.
- §5 (Timing) is the clearest section: the per-cycle phase ordering (§5.2) with the explicit `M(...) < U(...)` constraint list is exactly what an RTL implementer needs.
- §3.1's mapping of the dep graph to a producer SRAM + consumer pool SRAM with explicit field widths is well done.
- The registered-select rationale (§5.1) and the design-alternative callout (§5.1 line 566) give good context without over-explaining.

### 5.2 (MINOR) Operator-precedence issue in `wakeDependents` (see §2.2)

Already covered. The `or`/`and` mix on line 314 is a clarity bug that becomes a correctness bug. Using `elif` resolves both.

### 5.3 (MINOR) Pseudocode mixes Python and HDL idioms

Several pseudocode blocks mix Python syntax (`for ... in ...`, `dict<>`, `deque<>`) with HDL-ish field access (`state_iq_entry[iq_idx].broadcast_wakeup_pending[i]`). This is mostly fine for a CL spec, but a few spots are ambiguous:
- §4.3 line 343 `if broadcast_wakeup_pending[i] and ...` — is `broadcast_wakeup_pending[i]` the entry's field or a free variable? It reads as the entry's field but the index `i` is the inner loop variable while `iq_idx` is implicit.
- §4.3 line 365 `if all(e.src_ready[0..num_srcs-1]) and not any(e.broadcast_wakeup_pending):` — the `any(...)` of a bit-vector is fine in Python but should be noted as an OR-reduction in HW.

**Minor wording cleanup in the §4.3 pseudocode.**

### 5.4 (NIT) §3.5 field `wb_outstanding` per-entry vs. §3.7 global `state_wbOutstanding`

§3.5 line 186 declares a per-entry `wb_outstanding` field (width 1), and §3.7 line 206 declares a global `state_wbOutstanding` (width `log2(IQSize+1)`). The per-entry field is never read or written in §4; only the global counter is used (§4.4 line 440, §4.5 line 459). The per-entry field appears to be a leftover. **Either remove the per-entry `wb_outstanding` from §3.5 or document its use.**

### 5.5 (NIT) §2.5 `fuSquash` semantics could be clearer

CL §2.5 line 73 says `fuSquash` is "Full-pipeline-flush only" and "Per-thread SMT squash must NOT call this (let completions fire and ignore)." This is a useful invariant but it is stated as a negative. A one-line positive statement ("Called by IEW only on a full-CPU flush; per-thread squash drains in-flight completions via the normal `fu_complete` path with `inst.squashed` set") would improve clarity.

---

## Issues Table

Severity guide: **Blocker** = incorrect functional behavior vs. gem5, must fix before use. **Major** = correctness gap or internal contradiction that will cause model/R mismatch or deadlock. **Minor** = missing detail / small divergence, does not block first model. **Nit** = clarity / wording.

| # | Severity | Category | Location | Description | Suggested Fix |
|---|----------|----------|----------|-------------|---------------|
| 1 | Blocker | Coverage | CL §4.2 lines 273–300 | `addToDependents`/`addToProducers` missing `isAlwaysReady` skip; breaks double-produce invariant and deadlocks consumers of fixed-mapping regs. C++ lines 1473–1474, 1517–1518. | Add `if inst.phys_src_reg[i].isAlwaysReady: continue` and `if inst.phys_dest_reg[d].isAlwaysReady: continue` to both functions. |
| 2 | Major | Correctness | CL §4.3 lines 313–315 | `wakeDependents` uses two `if`s for isMemRef / isReadBarrier-isWriteBarrier; double `completeInst` for mem barriers. C++ uses `if/else if` (lines 1097–1109). | Change second `if` to `elif`; drop `and not inst.isMemRef`. |
| 3 | Major | Correctness | CL §4.3 line 314 | Operator precedence: `a or b and c` parses as `a or (b and c)`; read-barrier memref wrongly triggers second branch. | Add parentheses or restructure with `elif`. |
| 4 | Major | Consistency / Correctness | CL §2.5 line 72 vs §4.5 line 460 | `freeUnitOnCompletion` declared in §2.5 but never called in §4.5; §4.5 comment "FUPool already freed" contradicts C++ (IQ frees via `freeUnitNextCycle`, lines 833–836). | Either drop method and call `freeUnitNextCycle` in §4.5 when `free_fu=1`, or call `freeUnitOnCompletion` in §4.5; delete wrong comment. |
| 5 | Major | Coverage | CL §4.3 lines 320–337 | Deferred-wakeup resume mechanism missing; `wakeup_pending` set but never resumed → permanent deadlock for fanout-exceeding chains. | Add resume step in `up_apply_wakeups` that re-drains heads with `wakeup_pending==1`. |
| 6 | Major | Coverage | CL §4.3 line 313 | Missing `clearInIQ()` and `memOpDone(true)` for mem insts in `wakeDependents`; causes squash mis-routing. C++ lines 1103–1104. | Add `inst.inIQ = 0; inst.memOpDone = 1` to mem-inst branch. |
| 7 | Major | Coverage | CL §4.3 (entire) | Missing pinned-register handling (`decrNumPinnedWritesToComplete`, skip wake if remaining). C++ lines 1126–1135. | Add `pinned_writes_remaining` field + skip logic, or declare SVE out of scope in §1. |
| 8 | Major | Coverage | CL §2.1–§2.10 | Missing `recordProducer` callee for NOPs/skipped instructions. C++ `inst_queue.hh` lines 306–310. | Add `recordProducer` method or document all insts use insert/insertNonSpec/insertBarrier. |
| 9 | Major | Coverage | CL §4.9 lines 539–541 | `doSquash` dest-reg clearing missing `isAlwaysReady` skip (downstream of #1). C++ line 1435. | Add `if inst.phys_dest_reg[d].isAlwaysReady: continue` before clearing. |
| 10 | Major | HW Friendliness | CL §4.3 line 352, §4.5 line 453 | `lookup_iq_idx_by_seqnum` / `lookup_inst_by_seqnum` are unspecified O(IQSize) CAMs. | Define `state_seqnum_cam` in §3 or note consumer-pool back-pointer suffices. |
| 11 | Major | HW Friendliness | CL §3.6 line 192, §4.8/§4.9 | `state_instList` deque used for head→tail commit and tail→head squash with arbitrary erase; not synthesizable. | Specify doubly-linked-list HW structure with per-entry prev/next. |
| 12 | Minor | Correctness | CL §4.5 lines 454–456 | `processFUCompletion` squash-check diverges from C++ (which does not check squash). | Note as deliberate deviation or align with C++. |
| 13 | Minor | Correctness | CL §4.9 lines 533–537 | Squash Path C does not special-case store-conditionals; completed SC may be double-popped from `nonSpecInsts`. C++ lines 1356, 1386. | Add `isStoreConditional` clause or make `pop` a no-op if absent. |
| 14 | Minor | Correctness | CL §4.9 line 533 | `isAcqRelBarrier` undefined; C++ defines precisely (lines 1348–1351). | Define in §3.5 or §4.9. |
| 15 | Minor | Consistency | CL §2.10 vs Scoreboard §1.2 | Apparent contradiction on IQ querying Scoreboard; dispatch-time vs critical-path not distinguished. | Clarify `iqii_src_ready[]` is dispatch-time snapshot; no per-cycle `getReg`. |
| 16 | Minor | Consistency | CL §4.3 lines 358–368 | `addIfReady` for mem insts self-enqueues; C++ calls `memDepUnit.regsReady` and returns. | Decide and document whether CL routes through MDU `regsReady`. |
| 17 | Minor | Consistency | CL §3.5 vs §4.4/§4.9 | `inIQ` field set in §4.4/§4.9 but not declared in §3.5 per-entry table. | Add `inIQ` to §3.5 or alias to `valid`/`issued`. |
| 18 | Minor | Coverage | CL §8 vs gem5 §6 | Missing HW params: `IQ_BANK_SIZE`, `IQ_WAKEUP_BYPASS_ENABLE`, `IQ_MEMDEPS_ZERO_FAST_PATH`, `IQ_INSERT_ACK_PIPELINED`, `IQ_PRODUCER_TABLE_*_PORTS`. | Add at least `IQ_MEMDEPS_ZERO_FAST_PATH`, `IQ_INSERT_ACK_PIPELINED`. |
| 19 | Minor | Coverage | CL §2.9 | `iq_fatal_error` referenced (§3.1, §4.2) but not declared as output. | Declare `iq_fatal_error` in §2.9. |
| 20 | Minor | Coverage | CL §2.1, §4.1 | Partial-accept / per-slot `insert_ack` semantics undefined. | Add per-slot ack semantics. |
| 21 | Minor | HW Friendliness | CL §5.2 | Single-cycle `@update_ff` workload likely too large for IQSize ≥ 64. | Note multi-cycle option or IQSize ceiling. |
| 22 | Minor | HW Friendliness | CL §4.3 lines 339–345 | `broadcast_wakeup_pending` scan O(IQSize × MaxSrcRegs) per cycle when set. | Note area cost; gate default to IQSize ≤ 128. |
| 23 | Minor | HW Friendliness | CL §4.9, §3.1 | Consumer-pool back-pointers not invalidated at squash; dangling refs possible. | Invalidate consumer-pool entries for squashed consumers. |
| 24 | Minor | Clarity | CL §4.3 line 343, 365 | Pseudocode variable scope ambiguity (`broadcast_wakeup_pending[i]`, `any(...)`). | Wording cleanup; note OR-reduction in HW. |
| 25 | Nit | Clarity | CL §3.5 line 186 | Per-entry `wb_outstanding` field never used; only global `state_wbOutstanding` used. | Remove per-entry field or document use. |
| 26 | Nit | Clarity | CL §2.5 line 73 | `fuSquash` invariant stated only negatively. | Add positive description of full-flush vs per-thread path. |

---

### Recommended fix priority

1. **#1 (Blocker)** — add `isAlwaysReady` skips; without this the model deadlocks / false-asserts on any instruction touching a fixed-mapping register.
2. **#2, #3 (Major)** — fix `wakeDependents` `if`/`elif` and precedence; these are one-line fixes with large correctness impact.
3. **#4 (Major)** — resolve `freeUnitOnCompletion` contradiction; pick one division of labor and make §2.5/§4.4/§4.5 consistent.
4. **#5 (Major)** — specify the deferred-wakeup resume; otherwise `IQ_MAX_WAKEUP_FANOUT` < full chain deadlocks.
5. **#6, #7, #8, #9 (Major)** — complete the mem-inst / pinned-reg / recordProducer / squash-dest coverage gaps.
6. **#10, #11 (Major)** — specify the seqnum CAM and `instList` HW structures so the spec is RTL-realizable.
7. Remaining Minor/Nit items in a follow-up pass.

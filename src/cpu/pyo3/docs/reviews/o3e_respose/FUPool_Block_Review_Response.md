# FUPool Block — Review Response

> Response to: `src/cpu/pyo3/docs/reviews/o3e/FUPool_Block_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/FUPool_Block_Spec.md`
> Verification basis: gem5 C++ at `src/cpu/o3/fu_pool.{hh,cc}`, `src/cpu/o3/iew.cc`, `src/cpu/o3/inst_queue.cc`
> Scope: per-issue validity check against gem5 C++ (file:line cited), HW-friendliness assessment, and concrete spec-text proposals. CL spec files are NOT modified by this response; only recommended text is proposed.

## Verdict

**ACCEPT WITH FIXES.** The CL FUPool spec is well-structured, implementable as-written for `IssueWidth == 1`, and faithfully preserves the gem5 FUPool's four core operations, capability matrix, round-robin queues, per-FU completion-counter model, eager-free squash with `unitsToBeFreed` filter, and the `@update_once`/`@update_ff` split with explicit within-edge ordering. The two Major findings are real: (1) a cross-block completion-timing contradiction with `IQ_Block_Spec.md` §6.1 (flagged for arbitration — recommend adopting the CL FUPool's `N+opLatency` model), and (2) a multi-issue double-allocation hazard for `IssueWidth > 1` (real per gem5 C++ evidence; a combinational "claimed-this-cycle" mask fix is proposed, with an IQ-side contract note). The Minor/Nit findings are valid and resolvable with targeted spec-text edits. None of the issues block `IssueWidth == 1` implementation.

---

## Issue-by-Issue Analysis

### Issue 1: Completion timing contradicts IQ §6.1 (Major — cross-block)
- **Review claim**: CL FUPool §4.3/§5.2 fires `fu_complete_valid` at `N + opLatency`; IQ §6.1 (line 621) expects `issue + op_latency - 1`. One of the two is wrong.
- **Validity**: **VALID.** gem5 C++ schedules the `FUCompletion` event at `cpu->clockEdge(Cycles(op_latency - 1))` — `src/cpu/o3/inst_queue.cc:962-963`. Since `clockEdge(0)` is the current edge (cycle N, the issue tick) and the event fires at the start of the scheduled tick, gem5 completion fires at cycle `N + op_latency - 1`. The CL FUPool §4.3 explicitly documents a deliberate 1-cycle shift to `N + opLatency` caused by the registered-commit CL convention (allocation commits at edge N→N+1, counter begins decrementing at N+1). The IQ §6.1 statement matches gem5 C++ but contradicts the CL FUPool.
- **HW adaptation assessment**: The CL `N+opLatency` model is the **natural registered-pipeline model**: a down-counter loaded at the clock edge with `opLatency-1`, decremented at each subsequent edge, with combinational zero-detect on the registered value, reaches zero at cycle `N+opLatency`. This maps 1:1 to synthesizable RTL. gem5's `N+opLatency-1` is an event-scheduling artifact (an event scheduled `opLatency-1` cycles forward) that does not correspond to a registered counter unless one loads `opLatency-2` (the spec's offered bit-exact option), which is less intuitive and has a degenerate `opLatency==2` case (load 0). The CL deviation is a sensible, hardware-friendly adaptation.
- **Recommendation**: **Cross-block conflict — DO NOT resolve unilaterally.** Recommend adopting the CL FUPool's `N+opLatency` as canonical CL timing (more HW-friendly) and updating `IQ_Block_Spec.md` §6.1. See Cross-Block Conflict 1 for full analysis.
- **Proposed spec change**: N/A (cross-block; see Conflict 1).

### Issue 2: Multi-issue double-alloc risk (Major — cross-block)
- **Review claim**: For `IssueWidth > 1` same-op-class allocations, §2.1 claims "each slot sees the prior slot's committed `unitBusy` update," but `@update_ff` reads OLD values (writes not visible within the same edge), and `@update_once` slots read the same registered `unitBusy` → double-allocation hazard.
- **Validity**: **VALID.** gem5 C++ prevents this by mutating `unitBusy` **imperatively and in-place** inside `getUnit`: `unitBusy[fu_idx] = true;` at `src/cpu/o3/fu_pool.cc:187` (within `FUPool::getUnit`, before returning). The IQ then issues up to `totalWidth == issueWidth` instructions per cycle in a single `scheduleReadyInsts()` call — `src/cpu/o3/inst_queue.cc:878` (`while (total_issued < totalWidth ...)`) and `src/cpu/o3/inst_queue.cc:229` (`totalWidth(params.issueWidth)`). The second `getUnit` call (inst_queue.cc:920) therefore sees `unitBusy[fu0]` already set by the first call and skips to the next FU. The CL FUPool defers the `unitBusy` write to `@update_ff` (next edge), so two `@update_once` `getUnit` calls in the same cycle both read the OLD registered `unitBusy` and can return the same FU. The spec's §2.1 claim is factually wrong about PyMTL3 `@update_ff` semantics.
- **HW adaptation assessment**: gem5's immediate busy-set is a C++ imperative mutation with no direct RTL analogue (it is a same-tick combinational side effect). The CL model's deferred commit is the correct RTL-friendly decomposition, but it requires an explicit combinational claim-propagation mechanism to preserve the no-double-alloc invariant. This is a real gap, not merely underspecified.
- **Recommendation**: **Mostly internal to FUPool — propose a fix; flag the IQ-side contract.** The fix is a combinational "claimed-this-cycle" mask accumulated across `getUnit` calls within a single `@update_once` evaluation. See Cross-Block Conflict 2 for the full fix and the IQ-side coordination note.
- **Proposed spec change**: See Conflict 2.

### Issue 3: Same-cycle alloc+squash wording (Minor)
- **Review claim**: §5.5 row "Allocate + squash matches the NEW FU" says "squash applies next edge if applicable," which is misleading because `pending_squash.valid` is cleared this edge, so the squash does not re-apply.
- **Validity**: **VALID.** §4.4 sets `pending_squash.valid ← 0` at the end of the squash-commit step. §5.5 explicitly states "squash sees OLD seqnum (reads-old-values)," so a freshly-allocated FU (whose `completionSeqNum` is written in step 0) is NOT matchable in the same edge. With `pending_squash.valid` cleared, the squash does not re-apply next edge either. The new FU therefore runs to completion; the IQ discards the spurious `fu_complete_valid` via `isSquashedInIQ` (§5.4). The current wording is incorrect.
- **HW adaptation assessment**: The actual behavior (let the new FU run, discard the spurious completion) is HW-friendly: it avoids a special same-edge alloc+squash interaction and matches gem5 C++'s lazy handling — `processFUCompletion` (inst_queue.cc:823-843) does NOT check `isSquashed` before decrementing `wbOutstanding` and pushing to `instsToExecute`; squashed completions are filtered downstream.
- **Recommendation**: **Fix (internal to FUPool).** Reword §5.5 and add the design contract that the IQ must not issue and squash in the same cycle.
- **Proposed spec change**: Replace the §5.5 table row result text:
  > "No same-edge conflict; squash applies next edge if applicable"
  
  with:
  > "No same-edge conflict: squash reads OLD `completionSeqNum` (writes not visible within `@update_ff`), so the new FU is not matched this edge; `pending_squash.valid` is cleared this edge (§4.4), so the squash does not re-apply. The new FU runs to completion; the IQ MUST discard the spurious `fu_complete_valid` via `isSquashedInIQ` (§5.4). **Design contract:** the IQ MUST NOT issue and squash in the same cycle (squash is initiated by the backward bus with `commitToIEWDelay` latency, so issue and squash cannot coincide in a well-formed pipeline)."

### Issue 4: `fu_complete_valid` not gated by `squash_match` (Minor)
- **Review claim**: §4.3 combinational output `fu_complete_valid = completionActive && (counter==0)` is not gated by `!squash_match`, contradicting gem5 §3.4's stated priority rule. CL behavior is safe (IQ discards) but is an undocumented deviation.
- **Validity**: **PARTIALLY VALID.** The gem5 **spec** §3.4 states `fu_complete_valid` should be gated by `!squash_match`. However, gem5 **C++** does NOT gate the completion event: `processFUCompletion` (inst_queue.cc:823-843) fires unconditionally on the scheduled event — it does not check `inst->isSquashed()` before decrementing `wbOutstanding`, calling `freeUnitNextCycle`, or pushing to `instsToExecute`. The `FUCompletion::process()` (inst_queue.cc:206-214) likewise calls `processFUCompletion` unconditionally. Squashed completions are filtered downstream (execute/writeback check `isSquashed`). So the CL behavior (fire combinationally, IQ discards via `isSquashedInIQ`) is **consistent with gem5 C++**, and only diverges from the gem5 spec's *stated* gating rule. The CL behavior is a correct, defensible consequence of the deferred-commit CL convention: the squash state clear commits at the next edge, so the OLD registered `completionActive`/`counter` still drive `fu_complete_valid` at cycle N.
- **HW adaptation assessment**: Not gating is actually more HW-friendly: it avoids adding `squash_match` (a per-FU combinational seqnum compare) onto the `fu_complete_valid` critical path. The IQ-side discard is a single `isSquashed` CAM lookup that the IQ must perform anyway. This is a sensible adaptation.
- **Recommendation**: **Fix (internal to FUPool) — add a deviation note.** The behavior is correct; it just needs to be documented so an implementer does not attempt to add the `!squash_match` gate expecting gem5 parity.
- **Proposed spec change**: Add a new subsection (e.g., §7.1 "gem5 Deviations") or a note in §4.3:
  > **Deviation from gem5 spec §3.4 (consistent with gem5 C++):** `fu_complete_valid` is NOT gated by `!squash_match[fu]`. Due to the deferred-commit CL convention, a counter already at zero in the squash cycle still combinationally asserts `fu_complete_valid` (the squash state-clear commits at the next edge). The IQ MUST discard such completions via `isSquashedInIQ` (§5.4). This matches gem5 C++ behavior — `InstructionQueue::processFUCompletion` (`inst_queue.cc:823-843`) fires unconditionally without an `isSquashed` check — and avoids placing a per-FU seqnum compare on the completion critical path.

### Issue 5: Round-robin pointer advance internal inconsistency (Minor)
- **Review claim**: §3.2 says `idx` "advances on each `getFU()`" and "advances `idx ← (idx+1) mod size`" (combinational) AND "idx is a registered pointer advanced in `@update_ff`" (registered) — contradictory. §4.1 resolves the intent.
- **Validity**: **VALID.** gem5 C++ `FUIdxQueue::getFU` (fu_pool.cc:65-74) advances `idx++` immediately and in-place (`idx` is a plain `int` member, mutated synchronously within `getFU`). The CL model splits this into a combinational peek (local copy in `@update_once`) and a registered commit (in `@update_ff`), per the CL convention. The §3.2 prose conflates the two by describing gem5's imperative advance and the CL registered advance in the same paragraph.
- **HW adaptation assessment**: The CL split (combinational peek + registered commit) is the correct RTL decomposition: the round-robin pointer is a state register updated at the clock edge, and the combinational select logic scans starting from the registered head. This is HW-friendly.
- **Recommendation**: **Fix (internal to FUPool).** Rewrite §3.2 to separate the combinational peek from the registered commit.
- **Proposed spec change**: Replace the §3.2 bullets with:
  > - `getFU_peek_next()` is a **combinational** peek used inside `getUnit`'s `@update_once` busy-skip loop. It advances a **local combinational copy** of the head pointer (NOT the registered `idx`) so that successive peeks within one `@update_once` evaluation traverse distinct FU indices. It does NOT check `unitBusy` — the caller iterates until a free FU is found or the queue wraps.
  > - `idx` is a **registered** head pointer. It is committed in `@update_ff` (step 0 of the §5.5 ordering) to `next_idx_after(fu, oc)`, i.e., the position immediately past the FU actually allocated this cycle. The committed `idx` is visible to `getUnit` in the **next** cycle. (Matches gem5 `FUIdxQueue::getFU` at `fu_pool.cc:65-74`, which advances `idx` synchronously; the CL split separates the combinational traversal from the registered state update per the §1.1 CL convention.)

### Issue 6: Parent spec "loaded with `opLatency`" (Minor — parent)
- **Review claim**: `O3_Execution_Spec.md` §3.2 (line 254) says "a completion counter is loaded with `opLatency`"; CL FUPool §4.1/§5.2 and gem5 correctly load with `opLatency - 1`.
- **Validity**: **VALID.** gem5 C++ confirms the `op_latency - 1` semantics: the completion event is scheduled at `clockEdge(Cycles(op_latency - 1))` (inst_queue.cc:962-963), i.e., the delay from issue to completion is `op_latency - 1` cycles, corresponding to a counter loaded with `op_latency - 1` (CL) or an event scheduled `op_latency - 1` ahead (gem5). The CL FUPool §4.1 (`completionCounter[fu] ← pending_alloc[slot].op_latency - 1`) and §5.2 are correct. The parent spec's "loaded with `opLatency`" is loose wording.
- **HW adaptation assessment**: N/A (wording precision, not a behavioral deviation).
- **Recommendation**: **Fix (parent-spec edit, not FUPool).** Flag for the parent spec to be corrected.
- **Proposed spec change**: Update `O3_Execution_Spec.md` §3.2 (line 254):
  > "...For non-pipelined FUs, a completion counter is loaded with `opLatency - 1` (see FUPool §4.1/§5.2; matches gem5 `clockEdge(op_latency - 1)` at `inst_queue.cc:963`)."

### Issue 7: `fu_squash_tid` "optional" vs gem5 "recommended for SMT" (Minor)
- **Review claim**: §2.4 calls `fu_squash_tid` "optional"; gem5 §2.9 strengthened to "recommended for SMT designs."
- **Validity**: **VALID.** The rationale (without per-thread squash, SMT per-thread squashes let completion counters fire and waste FU cycles for the entire `opLatency` window) is preserved by the stronger language. The CL §2.4 SMT limitation note already describes the lazy-free cost; only the "optional" label is too weak.
- **HW adaptation assessment**: N/A (configuration guidance).
- **Recommendation**: **Fix (internal to FUPool).** Strengthen the wording.
- **Proposed spec change**: In §2.4, change:
  > "An optional `fu_squash_tid` + per-FU `completionTid[fu]` extension enables per-thread eager-free..."
  
  to:
  > "A `fu_squash_tid` + per-FU `completionTid[fu]` extension enables per-thread eager-free (cost: `ThreadIdWidth` bits per FU). This extension is **recommended for SMT designs**: without it, per-thread squashes cannot eagerly free in-flight FUs and must let completion counters fire, wasting FU bandwidth for up to `opLatency` cycles per squashed instruction (matches gem5 §2.9)."

### Issue 8: `pick_free_pending_slot()` undefined (Minor)
- **Review claim**: §4.1 and §4.2 call `slot = pick_free_pending_slot()` without defining it; for `IssueWidth > 1` the slot-assignment policy matters.
- **Validity**: **VALID.** The function is referenced but never specified. For `IssueWidth == 1` it is trivial (slot 0), but for `IssueWidth > 1` the policy affects which `pending_alloc`/`pending_free` entry is used and interacts with the Conflict 2 fix.
- **HW adaptation assessment**: A simple, deterministic policy is HW-friendly (no dynamic arbitration needed).
- **Recommendation**: **Fix (internal to FUPool).** Define the policy explicitly.
- **Proposed spec change**: Add to §3.6 or §4.1:
  > **`pick_free_pending_slot()` policy:** For `IssueWidth == 1`, always returns slot 0. For `IssueWidth > 1`, slot `i` is assigned by the issue-slot index from the IQ's `up_select_issue` loop — i.e., the `i`-th `getUnit`/`freeFU` call in a given `@update_once` evaluation targets `pending_alloc[i]`/`pending_free[i]`. This is a fixed, priority-by-issue-slot mapping (no round-robin or first-free search), so the IQ MUST call `getUnit`/`freeFU` in issue-slot order (0, 1, ..., `IssueWidth-1`), which it already does in §4.1's `up_select_issue` loop. Each slot's `valid` bit is cleared by `@update_ff` after commit, guaranteeing a slot is free at the start of each `@update_once`.

### Issue 9: `notify_completion` invoked from `@update_once` not explicit (Minor)
- **Review claim**: §1.1 lists `notify_completion` as `CallerIfcCL` and says `@update_ff` makes "no interface calls," but does not state that `@update_once` is where `notify_completion` is invoked.
- **Validity**: **VALID.** §1.1's CL Modeling Conventions table implies it (combinational outputs row + `@update_ff` "no interface calls" row) but does not state it outright. IQ §2.6/§4.5 confirm `fu_complete` is received by the IQ's `CalleeIfcCL` and buffered, which is consistent with the FUPool calling it from `@update_once`.
- **HW adaptation assessment**: N/A (clarity).
- **Recommendation**: **Fix (internal to FUPool).** Add an explicit line.
- **Proposed spec change**: Add to §1.1 (or §4.3):
  > "`@update_once` asserts `notify_completion` (CallerIfcCL) for each FU with `completionActive[fu] && completionCounter[fu] == 0`. This is the ONLY `CallerIfcCL` call site in the FUPool; `@update_ff` makes no interface calls (it only commits registered state)."

### Issue 10: Missing do-not-care / reset-timing / completion-buffer-depth notes (Minor)
- **Review claim**: Missing (a) `pipelined[opClass]` do-not-care note for unsupported op classes (gem5 §2.1); (b) reset-timing statement (gem5 §9.2: 1-cycle bulk clear for `NumFUs ≤ 32`); (c) completion-buffer depth (gem5 §3.5: `2 × IssueWidth`).
- **Validity**: **VALID.** (a) gem5 C++ `pipelined.fill(true)` at `fu_pool.cc:93` initializes `pipelined` to `true` for ALL op classes, including unsupported ones; the `capabilityList` guard makes this functionally benign but the do-not-care note aids implementers. (b) and (c) are gem5 spec notes absent from the CL spec.
- **HW adaptation assessment**: (b) reset-timing is an RTL-relevant note (bulk-clear fanout). (c) completion-buffer depth is an RTL-relevant sizing parameter.
- **Recommendation**: **Fix (internal to FUPool).** Add the three notes.
- **Proposed spec change**: Add to §3.5 (do-not-care) and §8.1 (reset timing), and expand §2.5 (completion buffer):
  > §3.5 add: "`pipelined[opClass]` retains its `true` initialization value for op classes with no supporting FU (gem5 `fu_pool.cc:93` `pipelined.fill(true)`). This is a do-not-care: `capabilityList[opClass]==0` guards all queries, so the stale `true` is never consulted."
  >
  > §8.1 add reset-timing row: "`unitBusy`/`completionActive`/`completionCounter`/`completionSeqNum`/`completionPipelined`/`fuPerCapList[c].idx` | Bulk synchronous clear; 1 cycle for `NumFUs ≤ 32` (single reset fanout); `ceil(NumFUs/32)` cycles for larger pools (segmented reset tree)."
  >
  > §2.5 expand: "When multiple counters reach zero in the same cycle, the completion bus is `CompletionWidth = Min(IssueWidth, NumFUs)` slots wide; overflow completions are buffered internally and serialized across subsequent cycles. **Recommended completion-buffer depth: `2 × IssueWidth`** (gem5 §3.5) to bound worst-case serialization latency. A single-completion-serialization fallback (1 slot, drain over `NumFUs` cycles worst-case) is acceptable for `IssueWidth == 1`."

### Issue 11: Missing `[IssueWidth]` replication in signal tables (Minor)
- **Review claim**: §2.1–§2.5 signal tables show single-slot widths without `[IssueWidth]` notation, though §3.6 has `pending_alloc[IssueWidth]`.
- **Validity**: **VALID.** §2.1 prose mentions replication ("interface is logically replicated per issue slot") but the tables do not reflect it.
- **HW adaptation assessment**: N/A (clarity for the port-width contract).
- **Recommendation**: **Fix (internal to FUPool).** Add a replication note to each table.
- **Proposed spec change**: Add a note under each of §2.1–§2.5 signal tables:
  > "**Multi-issue:** For `IssueWidth > 1`, all signals in this table are replicated `[IssueWidth]` (one set per issue slot), consistent with `pending_alloc[IssueWidth]`/`pending_free[IssueWidth]` in §3.6. For `IssueWidth == 1`, the `[IssueWidth]` dimension collapses to a single set."

### Issue 12: `@update_ff` "runs BEFORE `@update_once`" wording (Nit)
- **Review claim**: §1.1 "Critical ordering rule" wording could confuse RTL designers thinking in edge/cycle terms.
- **Validity**: **VALID (clarity).** The statement is correct PyMTL3 tick semantics but maps non-obviously to RTL.
- **HW adaptation assessment**: N/A (clarity).
- **Recommendation**: **Fix (internal to FUPool).** Add a gloss.
- **Proposed spec change**: Append to the §1.1 "Critical ordering rule" note:
  > "(RTL gloss: `@update_ff` commit ≡ rising-edge registered update; `@update_once` is the combinational logic that reads the committed state during the cycle. So a counter that reaches zero via the `@update_ff` decrement at the rising edge into cycle N produces `fu_complete_valid` combinationally during cycle N.)"

### Issue 13: §5.2 timing-table notation (Nit)
- **Review claim**: "cycles N+2 .. N+opLatency-1: counter--" is an empty range for `opLatency=2` and conflates edges with cycles.
- **Validity**: **VALID (clarity).** For `opLatency=2`, the range N+2..N+1 is empty (correct — there are no intermediate decrements; the counter goes from 1 at N+1 to 0 at N+2 via a single edge). For `opLatency=3`, the range N+2..N+2 contains one cycle but the decrement happens at the edge N+1→N+2. The wording mixes cycles and edges.
- **HW adaptation assessment**: N/A (clarity).
- **Recommendation**: **Fix (internal to FUPool).** Reword in terms of edges.
- **Proposed spec change**: In §6.1 data-flow comment and §5.2, reword:
  > "edges N+1→N+2 … N+(opLatency-1)→N+opLatency: counter-- (one decrement per edge; empty range for `opLatency==2`, meaning the single edge N+1→N+2 carries the counter from 1 to 0)."

### Issue 14: `LatencyWidth` formula (Nit — positive divergence)
- **Review claim**: CL §8 uses `ceil(log2(maxLat+1))`; gem5 §5.5/§6 uses `ceil(log2(maxLat))`. CL is more correct (maxLat=32 needs 6 bits; gem5's 5 bits can only represent 0–31).
- **Validity**: **VALID.** The CL formula correctly sizes the width to represent the value `maxLat` itself (e.g., `maxLat=32` → `ceil(log2(33)) = 6` bits, range 0–63). gem5's `ceil(log2(32)) = 5` bits can only represent 0–31, undercounting when `maxLat` is a power of 2. The CL `completionCounter` holds `opLatency-1` (so 1 bit wider than strictly needed, harmless) and `fu_op_latency`/`fu_actual_latency` hold `opLatency` (correctly sized).
- **HW adaptation assessment**: The CL formula is the correct RTL sizing. This is a positive improvement over gem5.
- **Recommendation**: **Keep.** Optionally note the positive divergence.
- **Proposed spec change**: Add a note in §8:
  > "(Note: gem5 §5.5/§6 uses `ceil(log2(maxLat))`, which undercounts when `maxLat` is a power of 2 (e.g., `maxLat=32` needs 6 bits, gem5's 5 bits represent only 0–31). The CL formula `ceil(log2(maxLat+1))` is the correct RTL width and is a deliberate improvement.)"

### Issue 15: `idx`/`size` width should be `ceil(log2(...))` (Nit)
- **Review claim**: §3.2 gives `idx` width as `log2(FUQueueDepth)` and `size` as `log2(NumFUs+1)` — should be `ceil(log2(...))` for non-power-of-2 depths.
- **Validity**: **VALID.** For non-power-of-2 depths (e.g., `NumFUs=10` → `FUQueueDepth=10`), `log2(10) ≈ 3.32` is not an integer; `ceil(log2(10)) = 4` bits is required. gem5 §5.2 uses `ceil(log2(...))`.
- **HW adaptation assessment**: N/A (correctness of width formula).
- **Recommendation**: **Fix (internal to FUPool).** Use `ceil(log2(...))`.
- **Proposed spec change**: In §3.2, change:
  > `idx    : unsigned<log2(FUQueueDepth)>`  →  `idx    : unsigned<ceil(log2(FUQueueDepth))>`
  > `size   : unsigned<log2(NumFUs+1)>`      →  `size   : unsigned<ceil(log2(NumFUs+1))>`

### Issue 16: IEW §1.9 "registered" wording for `fu_complete` (Nit — sibling)
- **Review claim**: `IEW_Block_Spec.md` §1.9 (line 142) describes `fu_complete_*` as "registered, completion event"; CL FUPool §1.1/§2.5/§4.3 defines it as combinational zero-detect.
- **Validity**: **VALID.** Confirmed: IEW spec line 142 reads "FU completion (registered, completion event)". The CL FUPool defines `fu_complete_*` as combinational (§1.1, §2.5, §4.3: `fu_complete_valid = completionActive && counter==0`). The IEW wording is ambiguous — it likely refers to the IQ buffering the event into `pending_fu_complete[]` (IQ §4.5), not the FUPool output being registered.
- **HW adaptation assessment**: N/A (cross-spec clarity).
- **Recommendation**: **Fix (IEW-spec edit, not FUPool).** Flag for the IEW spec to clarify.
- **Proposed spec change**: Update `IEW_Block_Spec.md` §1.9 (line 142) description:
  > "FU completion (FUPool output is combinational zero-detect on registered counters per FUPool §4.3; the IQ buffers the received event into `pending_fu_complete[]` per IQ §4.5)."

---

## Cross-Block Conflicts (flagged for main-agent arbitration)

### Conflict 1: FU completion timing
- **FUPool view**: `fu_complete_valid` fires at `N + opLatency` (registered model: issue at N, allocation commits at edge N→N+1, counter loaded with `opLatency-1` visible at N+1, decrements each subsequent edge, reaches 0 at cycle `N+opLatency`). Documented in FUPool §4.3/§5.2 as a deliberate 1-cycle shift from gem5. (FUPool §5.2 timing table: opLat=2→N+2, opLat=3→N+3, opLat=12→N+12.)
- **IQ view**: IQ §6.1 (line 621) states "FU completion (multi-cycle) | `op_latency` cycles | FUPool schedules `fu_complete` at `issue + op_latency - 1`." This matches gem5 C++ but contradicts the CL FUPool. It is also internally inconsistent: "op_latency cycles" latency + "issue + op_latency - 1" completion would be only `op_latency - 1` cycles of latency, contradicting the stated "op_latency cycles."
- **gem5 C++ behavior**: `cpu->schedule(execution, cpu->clockEdge(Cycles(op_latency - 1)))` at `src/cpu/o3/inst_queue.cc:962-963`. `clockEdge(0)` is the current issue tick (cycle N); `clockEdge(Cycles(op_latency - 1))` is the edge `op_latency - 1` cycles forward. The `FUCompletion` event (priority `Stat_Event_Pri`, AutoDelete — inst_queue.cc:196) fires at the start of cycle `N + op_latency - 1`, calling `processFUCompletion` (inst_queue.cc:823-843) which wakes dependents and (for non-pipelined FUs) calls `freeUnitNextCycle`. The actual `unitBusy` clear happens at the start of the NEXT tick via `processFreeUnits()` at `src/cpu/o3/iew.cc:1442-1444` (which runs before `scheduleReadyInsts()` at iew.cc:1463), so the non-pipelined FU is visible as free at cycle `N + op_latency`. **gem5 fires completion at `issue + op_latency - 1`; gem5 frees the non-pipelined FU at `issue + op_latency`.**
- **HW-friendliness analysis**:
  - **CL FUPool `N+opLatency` (registered counter)**: A down-counter is a state register loaded at the clock edge with `opLatency-1`, decremented once per edge, with combinational zero-detect on the registered value. This is the canonical RTL pattern — one register, one decrement mux, one zero-compare. The counter reaches 0 at cycle `N+opLatency`. Completion and FU-free are both cleanly registered. **This is the more hardware-friendly model.**
  - **gem5 `N+opLatency-1` (event schedule)**: gem5 achieves this by scheduling an event `opLatency-1` ticks forward from the issue tick. There is no registered counter in the C++ — `FUCompletion` is an `Event` object on the simulator's event queue. To reproduce `N+opLatency-1` in RTL with a registered counter, one must either (a) combinationally set `unitBusy` and load the counter in the issue cycle (violating the CL deferred-commit convention and creating a combinational alloc→busy path), or (b) load the counter with `opLatency-2` instead of `opLatency-1` (the spec's offered bit-exact option). Option (b) works for `opLatency ≥ 2` but is less intuitive and has a degenerate `opLatency==2` case (load 0 → "already complete" at N+1). The `N+opLatency-1` timing also races the completion with the issue of the *next* instruction into the same FU (the FU is freed at N+opLatency-1's end but the completion fires at the start of N+opLatency-1), which is awkward in RTL.
  - **Conclusion**: The CL FUPool's `N+opLatency` is a clean registered pipeline stage; gem5's `N+opLatency-1` is a simulation artifact that does not map cleanly to a registered counter. The CL deviation is a sensible HW adaptation.
- **Recommendation**: **Adopt the CL FUPool's `N+opLatency` as the canonical CL timing.** Update `IQ_Block_Spec.md` §6.1 (line 621) to match. Rationale: (1) it is more HW-friendly (clean registered counter); (2) the FUPool spec already documents the deviation and its transparency contract (IQ must treat `fu_complete_valid` as authoritative, not count cycles via `fu_op_latency` — top-level spec §5.6); (3) it resolves the IQ §6.1 internal inconsistency ("op_latency cycles" latency is only consistent with `issue + op_latency` completion, not `issue + op_latency - 1`).
- **Required change to the OTHER block (IQ)**: Update `IQ_Block_Spec.md` §6.1 line 621 from:
  > "FU completion (multi-cycle) | `op_latency` cycles | FUPool schedules `fu_complete` at issue + `op_latency - 1`"
  
  to:
  > "FU completion (multi-cycle) | `op_latency` cycles | FUPool schedules `fu_complete` at `issue + op_latency` (CL registered-counter model; gem5 fires one cycle earlier at `issue + op_latency - 1` via an event schedule — see FUPool §4.3 'Relationship to gem5'). The IQ MUST treat `fu_complete_valid` as the authoritative completion signal and MUST NOT pre-schedule wakeups by counting `fu_op_latency` cycles."
- **Flag**: For main-agent arbitration (touches the IQ sibling spec).

### Conflict 2: Multi-issue double-alloc
- **FUPool view**: §2.1 claims same-op-class allocations "are serialized through `pending_alloc_*` in `@update_ff` (each slot sees the prior slot's committed `unitBusy` update)." This is **factually incorrect** for PyMTL3: `@update_ff` reads CURRENT (old) registered values and writes next-cycle values; writes within a single `@update_ff` are NOT visible to subsequent statements in the same edge. Likewise, `@update_once` slots 0 and 1 both read the same registered `unitBusy`, so without coordination both can pick the same FU.
- **IQ view**: The IQ's `up_select_issue` (IQ §4.4) loops over issue slots in `@update_once` and calls `fu_pool.getUnit()` per slot, expecting the FUPool to return distinct FUs for same-op-class requests in the same cycle. The IQ does not impose a per-cycle-per-op-class issue cap.
- **gem5 C++ behavior**: gem5 prevents double-allocation by **imperative in-place mutation** of `unitBusy` inside `getUnit`: `unitBusy[fu_idx] = true;` at `src/cpu/o3/fu_pool.cc:187` (before returning). The IQ issues up to `totalWidth == issueWidth` instructions per cycle in a single `scheduleReadyInsts()` call — `inst_queue.cc:878` (`while (total_issued < totalWidth ...)`) and `inst_queue.cc:229` (`totalWidth(params.issueWidth)`). Each `getUnit` call (inst_queue.cc:920) therefore sees the `unitBusy` writes of all prior calls in the same tick. **gem5 uses immediate (same-tick) busy-set, not a registered/deferred update.** There is no per-cycle-per-op-class issue cap in gem5 — the cap is implicit in the busy-skip loop (`fu_pool.cc:177-183`) returning `NoFreeFU` once all FUs of a capability are busy.
- **HW-friendliness analysis**:
  - gem5's immediate busy-set has no direct RTL analogue (it is a same-tick combinational side effect on a software `vector<bool>`). The CL model's deferred commit is the correct RTL decomposition, but it requires an explicit combinational claim-propagation mechanism to preserve the no-double-alloc invariant.
  - Two HW-friendly resolutions exist:
    1. **Combinational "claimed-this-cycle" mask** (preferred for small `NumFUs`): maintain a combinational `claimed[NumFUs]` wire, reset to 0 at the start of each `@update_once` evaluation. `getUnit`'s busy-skip loop checks `unitBusy[fu] | claimed[fu]` and sets `claimed[fu] ← 1` on a successful alloc. Slot 1 sees slot 0's claim. This is a standard parallel-claim arbitration pattern (O(`NumFUs`) OR-tree per slot).
    2. **Free-list bitmap + multi-select priority encoder** (preferred for `NumFUs > 8` or `IssueWidth > 2`): `freeMask[opClass] = ~unitBusy & capabilityMask[opClass] & ~claimed`. A multi-select priority encoder picks the `IssueWidth` lowest-indexed free FUs atomically and assigns them to slots in order. This is the §4.1 "HW optimization" note made precise.
  - Both are standard RTL patterns. Resolution (1) is the minimal fix and directly preserves the §4.1 circular-queue structure; resolution (2) is the higher-throughput alternative already hinted at in §4.1.
- **Recommendation**: **Mostly internal to FUPool — propose a fix (resolution 1); flag the IQ-side contract.** The fix lives in the FUPool's `getUnit` `@update_once` body; the IQ-side contract is that the IQ MAY issue multiple same-op-class instructions per cycle and the FUPool guarantees distinct FUs (or `NoFreeFU`) via the combinational mask. The IQ does not need to change its `up_select_issue` loop (it already calls `getUnit` in slot order).
- **Proposed spec change (FUPool §2.1 and §4.1)**: Replace the §2.1 multi-issue paragraph with:
  > **Multi-issue (`IssueWidth > 1`):** The interface is logically replicated per issue slot (see §2.1–§2.5 tables). Same-op-class allocations in the same cycle are NOT serialized through `@update_ff` (writes within a single `@update_ff` edge are not visible to subsequent statements). Instead, `getUnit`'s `@update_once` busy-skip loop maintains a **combinational `claimed[NumFUs]` mask**, reset to 0 at the start of each `@update_once` evaluation. Each `getUnit` call checks `unitBusy[fu] | claimed[fu]` and sets `claimed[fu] ← 1` on a successful allocation, so a later slot in the same cycle sees the earlier slot's claim and selects a distinct FU. This matches gem5 C++ behavior (`unitBusy[fu_idx] = true` is set imperatively inside `getUnit` at `fu_pool.cc:187`, visible to the next `getUnit` call in the same `scheduleReadyInsts()` loop at `inst_queue.cc:878`). For `NumFUs > 8` or `IssueWidth > 2`, the §4.1 free-list bitmap with a multi-select priority encoder is the higher-throughput alternative.
  
  And in §4.1 `@update_once` pseudocode, change the busy-skip loop to:
  ```
  # @update_once body (combinational, same-cycle return)
  # claimed[] is a combinational wire, cleared at the start of each @update_once evaluation
  def getUnit(opClass, seqNum) -> resp:
      if !capabilityList[opClass]:
          return { no_capable: 1 }
      fu_idx  ← fuPerCapList[opClass].funcUnitsIdx[fuPerCapList[opClass].idx]
      start   ← fu_idx
      while (unitBusy[fu_idx] | claimed[fu_idx]):     # skip busy AND already-claimed-this-cycle
          fu_idx ← fuPerCapList[opClass].getFU_peek_next()
          if fu_idx == start:
              return { busy: 1 }
      claimed[fu_idx] ← 1                              # claim for this cycle (combinational)
      # ... (rest unchanged: capture pending_alloc[slot], return resp)
  ```
- **IQ-side contract (flag, not unilateral)**: The IQ's `up_select_issue` (IQ §4.4) must call `fu_pool.getUnit()` in issue-slot order (0, 1, ..., `IssueWidth-1`) so that the combinational `claimed` mask accumulates correctly. The IQ already does this. The IQ MAY issue multiple same-op-class instructions per cycle up to `IssueWidth`; the FUPool guarantees no double-allocation. No IQ-spec change is strictly required, but the IQ spec should cross-reference this contract. **Flag for main-agent confirmation that no IQ-side change is needed beyond a cross-reference.**

---

## Summary Table

| # | Issue | Validity | Action | Owner |
|---|-------|----------|--------|-------|
| 1 | Completion timing vs IQ §6.1 (Major) | VALID (inst_queue.cc:962-963) | Cross-block — recommend CL `N+opLatency`; update IQ §6.1 | Main-agent arbitrate (IQ edit) |
| 2 | Multi-issue double-alloc (Major) | VALID (fu_pool.cc:187; inst_queue.cc:878,229) | Fix FUPool: combinational `claimed` mask; flag IQ contract | FUPool (fix) + Main-agent (IQ cross-ref) |
| 3 | Same-cycle alloc+squash wording | VALID | Fix §5.5 wording + add design contract | FUPool |
| 4 | `fu_complete_valid` not gated by `squash_match` | PARTIALLY VALID (matches gem5 C++ inst_queue.cc:823-843; diverges gem5 spec) | Add deviation note (§7.1 or §4.3) | FUPool |
| 5 | Round-robin pointer advance inconsistency | VALID (fu_pool.cc:65-74) | Rewrite §3.2 | FUPool |
| 6 | Parent "loaded with opLatency" | VALID (inst_queue.cc:963) | Fix parent §3.2 line 254 | Parent spec |
| 7 | `fu_squash_tid` "optional" → "recommended for SMT" | VALID | Strengthen §2.4 wording | FUPool |
| 8 | `pick_free_pending_slot()` undefined | VALID | Define policy in §3.6/§4.1 | FUPool |
| 9 | `notify_completion` call site not explicit | VALID | Add line to §1.1/§4.3 | FUPool |
| 10 | Missing do-not-care/reset-timing/buffer-depth notes | VALID (fu_pool.cc:93) | Add three notes (§3.5, §8.1, §2.5) | FUPool |
| 11 | Missing `[IssueWidth]` replication in tables | VALID | Add replication note to §2.1–§2.5 | FUPool |
| 12 | `@update_ff` "runs BEFORE" wording | VALID (clarity) | Add RTL gloss to §1.1 | FUPool |
| 13 | §5.2 timing-table notation | VALID (clarity) | Reword in terms of edges | FUPool |
| 14 | `LatencyWidth` formula | VALID (positive divergence) | Keep; optionally note | FUPool |
| 15 | `idx`/`size` width missing `ceil` | VALID | Use `ceil(log2(...))` in §3.2 | FUPool |
| 16 | IEW §1.9 "registered" wording | VALID | Clarify IEW line 142 | IEW spec |

**Aggregate: ACCEPT WITH FIXES.** 12 issues are internal to the FUPool spec and resolvable with the proposed spec-text edits. 3 issues are cross-block (1, 2, 16) and flagged for main-agent arbitration; of these, Conflict 1 (completion timing) recommends adopting the CL FUPool's HW-friendly `N+opLatency` model and updating the IQ sibling, and Conflict 2 (double-alloc) is mostly resolvable within the FUPool via the combinational `claimed` mask with only an IQ-side cross-reference needed. Issue 6 is a parent-spec edit. None block `IssueWidth == 1` implementation.

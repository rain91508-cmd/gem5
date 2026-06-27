# FUPool Block — Review Response (o3e_2)

> Response to: `src/cpu/pyo3/docs/reviews/o3e_2/FUPool_Review.md`
> CL spec under review: `src/cpu/pyo3/docs/block_spec_cl/FUPool_Block_Spec.md` (539 lines)
> Evidence base: gem5 C++ at `src/cpu/o3/fu_pool.{hh,cc}`, `src/cpu/func_unit.hh`, `src/cpu/o3/inst_queue.{hh,cc}`; parent spec `O3_Execution_Spec.md`; ADR 0002.
> Scope: per-issue validity check against gem5 C++ (file:line cited), HW-friendliness assessment, and concrete spec-text proposals. CL spec files are NOT modified by this response; only recommended text is proposed.

## Verdict

**AGREE — APPROVED WITH REVISIONS, two Critical issues block pipelined-multi-cycle-FU configurations and must be resolved before implementation.** Round-1 applied several fixes (ADR 0002 reference, C3 self-clear, `claimed[]` mask). Round-2 correctly identifies that the round-1 fix set left two structural problems:

1. **C1 (real correctness bug, root cause = counter scope over-extension):** The CL spec loads `completionCounter`/`Active`/`SeqNum`/`Pipelined` for ALL `opLatency > 1` ops (lines 216–218), including pipelined FUs. The parent spec `O3_Execution_Spec.md` §2.4 line 156 explicitly scopes completion counters to "multi-cycle **non-pipelined** ops." gem5 C++ confirms this scope: the `FUPool` class has NO per-FU completion state whatsoever (`fu_pool.hh:79–90` — only `maxOpLatencies`, `pipelined`, `capabilityList`, `unitBusy`, `unitsToBeFreed`); pipelined multi-cycle completion is owned by the IQ via independent heap-allocated `FUCompletion` events carrying their own `DynInstPtr` (`inst_queue.hh:185–213`, `inst_queue.cc:193–203`, scheduled at `inst_queue.cc:962–963`). The CL spec's per-FU single counter cannot track two in-flight ops in a pipelined FU. **Recommended fix:** restrict counter loading to non-pipelined multi-cycle FUs (align with parent spec scope); the IQ owns pipelined multi-cycle completion timing — **cross-block change** (see Conflict 1).

2. **C2 (real, easy fix):** `squash_match[fu]` is referenced at line 261 but never declared. Must be added as a combinational wire in §3.

The Major issues (M1–M6) are all valid; M3's stance is revised from the round-1 response (now that C2 introduces `squash_match`, gating `fu_complete_valid` becomes free and aligns with the gem5 spec text). The Minor issues (m1–m11) are all valid and resolvable with targeted spec edits. One cross-block conflict (C1 → IQ pipelined-completion ownership) is flagged for main-agent arbitration.

---

## Issue-by-Issue Analysis

### C1: Single per-FU completion state cannot support back-to-back pipelined FU allocation with `opLatency > 1`

- **Location:** §3.4 (lines 147–156), §4.1 (lines 216–220), §4.3 (lines 260–279).
- **Review claim:** A single `completionCounter`/`SeqNum`/`Active`/`Pipelined` per FU is overwritten when a new op is allocated to a pipelined FU before the previous op completes (counter still counting). The previous op's completion is lost; the new op's `seqNum` is reported at the wrong cycle.
- **C++ verification:** **CONFIRMED VALID.** The gem5 `FUPool` class (`fu_pool.hh:75–207`) carries only:
  - `maxOpLatencies`, `pipelined`, `capabilityList` — pool-level constants (`fu_pool.hh:79–84`).
  - `unitBusy` — per-FU 1-bit busy vector (`fu_pool.hh:87`).
  - `unitsToBeFreed` — pending-free list (`fu_pool.hh:90`).
  - `fuPerCapList` — round-robin queues (`fu_pool.hh:126`).
  - `funcUnits` — debug names (`fu_pool.hh:132`).

  There is **no per-FU completion counter, no per-FU `SeqNum`, no per-FU `Active`/`Pipelined` register** in C++. gem5 offloads all multi-cycle completion timing to the IQ via independent `FUCompletion : public Event` objects (`inst_queue.hh:185–213`), each carrying its own `DynInstPtr inst`, `int fuIdx`, `bool freeFU` (`inst_queue.hh:188–203`, constructor at `inst_queue.cc:193–203`). The IQ allocates one such event per issued multi-cycle op (`inst_queue.cc:959–960`: `new FUCompletion(issuing_inst, fu_pool, idx, this)`) and schedules it at `cpu->clockEdge(Cycles(op_latency - 1))` (`inst_queue.cc:962–963`).

  For **pipelined** multi-cycle FUs (`inst_queue.cc:969–972`): `freeUnitNextCycle(idx)` is called **at issue** (so `unitBusy` clears at end of cycle and the FU is re-allocatable next cycle), AND the `FUCompletion` event is still scheduled and carries its own `DynInstPtr`/`fuIdx`. Two back-to-back pipelined ops on the same FU have two independent heap events — no shared counter to overwrite.

  For **non-pipelined** multi-cycle FUs (`inst_queue.cc:965–968`): `execution->setFreeFU()` is called; the FU is freed by the event's `process()` calling `processFUCompletion(inst, fuPool, fuIdx)` → `fu_pool->freeUnitNextCycle(fu_idx)` (`inst_queue.cc:833–836`). The FU stays busy until completion, so no back-to-back allocation is possible.

  The CL spec's bug trace (review §2.1) is accurate: at lines 216–218, the CL spec loads `completionCounter`/`Active`/`SeqNum`/`Pipelined` for ALL `opLatency > 1` ops including pipelined. Combined with the same-cycle `freeFU` (line 248, `unitBusy←0` at end of cycle for pipelined), the FU becomes re-allocatable in cycle N+1 while the previous op's counter is still counting — and the next allocation overwrites it.
- **Parent spec consistency:** `O3_Execution_Spec.md` §2.4 line 156 explicitly scopes: *"Completion counters: Per-FU down-counter tracking remaining cycles for multi-cycle **non-pipelined** ops."* Line 254: *"For non-pipelined FUs, a registered completion counter is loaded with `opLatency`."* The CL FUPool spec's extension of the counter to pipelined FUs (lines 216–218) **contradicts the parent spec** — this is the root cause of C1.
- **HW-friendliness:** gem5's "FUCompletion event per op" is a software abstraction (heap-allocated, scheduled on the event queue) with no direct RTL analogue. The CL `@update_ff` registered counter IS the correct RTL pattern — but only for non-pipelined FUs where at most one op is in flight per FU. For pipelined FUs, the RTL-equivalent of gem5's per-op event is a per-FU completion shift-register/FIFO of depth `maxOpLatency`, which is expensive (state = `NumFUs × maxOpLatency × (SeqNumWidth + 1)` bits). The cleaner RTL pattern is to keep the FUPool's counter scoped to non-pipelined FUs (matching gem5 and the parent spec) and let the IQ track pipelined completions via a small per-issue-slot shift register (the IQ already holds the issuing instruction and knows `fu_actual_latency`/`fu_alloc_fu_pipelined` from the `getUnit` response).
- **Recommendation:** **Cross-block conflict — flag for main-agent arbitration.** Adopt the review's Resolution Option 1 (matches gem5 IQ architecture and parent spec §2.4 scope): restrict FUPool completion state to non-pipelined multi-cycle FUs; IQ owns pipelined multi-cycle completion. See Cross-Block Conflict 1 for the full proposal and IQ-side impact.
- **Proposed spec change (FUPool side):**
  - §4.1 line 216: change `if pending_alloc[slot].op_latency > 1:` to `if pending_alloc[slot].op_latency > 1 && !pending_alloc[slot].pipelined:`.
  - §4.1 line 219 (`else:` branch): split into two cases —
    - `op_latency == 1`: `completionActive[fu] ← 0` (current behavior, no counter).
    - `op_latency > 1 && pipelined`: `completionActive[fu] ← 0` (no counter; IQ tracks completion — see IQ_Block_Spec §X).
  - §2.5 (line 96) and §3.4 (line 154): clarify that `fu_complete_valid` and `completionPipelined[fu]` apply only to non-pipelined multi-cycle FUs; pipelined multi-cycle completion is signaled by the IQ.
  - §4.3 (lines 260–279): no change needed (the counter loop naturally skips FUs with `completionActive=0`).
  - §7 state diagram: add a note that `EXECUTING (1,1)` is reachable only for non-pipelined multi-cycle FUs; pipelined multi-cycle FUs follow the `DEFERRED_FREE` path (already freed at issue).
- **Owner:** Cross-block (FUPool + IQ + parent spec). See Conflict 1.

---

### C2: `squash_match[fu]` used but never declared

- **Location:** §4.3 (line 261), §4.4 (lines 299–315).
- **Review claim:** `squash_match[fu]` is referenced in the counter-decrement gate (`if completionActive[fu] && !squash_match[fu]:`) but is never declared or defined in §3.
- **C++ verification:** **CONFIRMED VALID.** gem5 C++ does not have an equivalent combinational signal (squash in gem5 iterates the IQ's `instList[tid]` and marks `isSquashedInIQ` on `DynInst` — `inst_queue.cc:1320–1339`; the FUPool has no squash method at all in `fu_pool.hh`). So `squash_match` is a CL-only construct (the FUPool's eager-free squash is itself a CL addition over gem5 — gem5's FUPool is never told about squashes). The signal must therefore be defined entirely by the CL spec, and its absence is a real gap.
- **HW-friendliness:** The signal is a pure combinational function of registered state (`pending_squash`, `completionSeqNum`, `completionActive`) — no loops, no CAM. Cost: `NumFUs` full-width seqnum compares per squash-valid cycle. For `NumFUs > 16` the spec already notes (line 156) that a truncated 16–20-bit seqnum may be used. This is acceptable.
- **Recommendation:** **Fix (internal to FUPool).** Add `squash_match[NumFUs]` as a combinational wire in §3.4 and define it. The signal's purpose is to gate the step-2 counter loop (so a FU being squashed by step 1 is not also processed by step 2 in the same `@update_ff` edge). Under non-blocking `@=` semantics (M5), step 2 reads the OLD `completionActive`, so without the gate it would decrement/complete a FU that step 1 is zeroing — driving `fu_complete_valid=1` for a squashed FU (M3) and potentially double-clearing registers (idempotent, but the spurious `fu_complete_valid` is the real problem).
- **Proposed spec change:** Add to §3.4 (after the `completionPipelined` row):
  > | `squash_match[NumFUs]` | 1-bit **combinational** wire | `1` iff this FU's in-flight op is being squashed this cycle. Defined as:
  > `squash_match[fu] = pending_squash.valid && completionActive[fu] && (completionSeqNum[fu] > pending_squash.seqnum)`.
  > Used to (a) gate the §4.3 counter decrement/completion loop (squash takes priority), and (b) gate the combinational `fu_complete_valid` output (M3). Reads only registered state — no combinational loop. For `NumFUs > 16`, a truncated `completionSeqNumTrunc[fu]` (16–20 bits, line 156) may be substituted for the comparison to bound comparator cost; the full-width `completionSeqNum` is still used for the `fu_complete_inst_seqnum` output.

  Note: the `unitBusy[fu]` term that the review's proposal includes is **not** required here, because `squash_match` only gates the completion-counter loop (step 2), which already requires `completionActive[fu]==1`. The squash loop (step 1) uses its own match expression (line 301) covering both `completionActive` and `unitBusy && !completionActive` cases. Keeping `squash_match` scoped to `completionActive` FUs avoids redundant terms.
- **Owner:** FUPool spec (internal).

---

### M1: `getFU_peek_next()` and `next_idx_after()` undefined

- **Location:** §4.1 (lines 189–205, 222).
- **Review claim:** Two helper functions are used in pseudocode but never defined.
- **C++ verification:** **CONFIRMED VALID.** gem5 C++ `FUIdxQueue::getFU` (`fu_pool.cc:65–74`) advances `idx++` synchronously and returns `funcUnitsIdx[idx_before_advance]`. The CL model splits this into:
  - A combinational peek that advances a local copy (must NOT mutate the registered `idx`).
  - A registered commit that sets `idx` to the position past the actually-allocated FU.
- **HW-friendliness:** The split is the correct RTL decomposition. `getFU_peek_next` is a `O(log FUQueueDepth)` mux; `next_idx_after` is a small priority encoder finding `fu` in `funcUnitsIdx[]` (or a stored reverse map `fu → position` for O(1)).
- **Recommendation:** **Fix (internal to FUPool).** Adopt the review's proposed definitions, with one clarification: `next_idx_after` should be defined in terms of the FU's position in `funcUnitsIdx[]`, not the registered `idx` (which may point anywhere in the queue after the busy-skip walk).
- **Proposed spec change:** Add to §3.2 (or a new §4.1.1 "Helper Functions"):
  > **`getFU_peek_next(opClass, tmp_idx) → (next_tmp, fu_idx)`:** Combinational. Advances a local combinational pointer `tmp_idx` (NOT the registered `idx`) by one position in `fuPerCapList[opClass].funcUnitsIdx[]` and returns the new pointer plus the FU index at that position:
  > ```
  > next_tmp = (tmp_idx + 1) % fuPerCapList[opClass].size
  > return (next_tmp, fuPerCapList[opClass].funcUnitsIdx[next_tmp])
  > ```
  > Used in §4.1's busy-skip loop. The registered `idx` is NOT mutated by `getFU_peek_next` — only the local `tmp_idx` is. (Matches gem5 `FUIdxQueue::getFU` at `fu_pool.cc:65–74`, which advances `idx` synchronously; the CL split separates the combinational traversal from the registered state update per §1.1.)
  >
  > **`next_idx_after(fu, opClass) → new_idx`:** Used in `@update_ff` (step 0) to set the registered `idx` to the position immediately past the FU actually allocated this cycle, so the next cycle's `getUnit` starts scanning from the FU after the one just allocated (preserving round-robin fairness):
  > ```
  > pos = position of fu in fuPerCapList[opClass].funcUnitsIdx[0 .. size-1]
  > return (pos + 1) % fuPerCapList[opClass].size
  > ```
  > `pos` may be found by a small priority encoder over `funcUnitsIdx[]`, or by a precomputed reverse map `fuPosInQueue[opClass][fu]` (a `Num_OpClasses × NumFUs` ROM of `ceil(log2(FUQueueDepth))`-bit entries, populated at construction).
- **Owner:** FUPool spec (internal).

---

### M2: `pick_free_pending_slot()` undefined

- **Location:** §3.6 (line 170), §4.1 (line 198), §4.2 (line 235).
- **Review claim:** Slot-picking semantics unclear; dynamic picking would conflict with the in-order `@update_ff` serialization and the `claimed[]` mask contract.
- **C++ verification:** N/A — `pending_alloc`/`pending_free` are CL-only constructs (gem5's `getUnit`/`freeUnitNextCycle` mutate state in-place). The slot policy is purely a CL-modeling decision; the spec must state it.
- **Internal consistency check:** Round-1 response (Issue 8) already proposed the dedicated-slot policy: "slot `i` is assigned by the issue-slot index from the IQ's `up_select_issue` loop." The round-1 fix was **not applied to the spec text** — `pick_free_pending_slot()` is still referenced by name without definition. M2 is the round-2 re-flag of the same gap.
- **HW-friendliness:** Dedicated slots (slot `i` ↔ issue port `i`) is the HW-friendly form: fixed wiring, no runtime arbitration, no caller-side index management. It also aligns with the `claimed[]` mask contract (§2.1: "IQ MUST call `getUnit` in issue-slot order").
- **Recommendation:** **Fix (internal to FUPool).** Replace the `pick_free_pending_slot()` call with an explicit `issue_slot_idx` parameter, and document the dedicated-slot policy in §3.6.
- **Proposed spec change:**
  - In §3.6, add: "**Pending-slot mapping:** `pending_alloc[i]` and `pending_free[i]` are dedicated to issue port `i` (`i ∈ [0, IssueWidth)`). The IQ passes `issue_slot_idx = i` when calling `getUnit`/`freeFU` from issue port `i`. Each slot's `valid` bit is cleared by `@update_ff` after commit, guaranteeing a slot is free at the start of each `@update_once`. The IQ MUST call `getUnit`/`freeFU` in issue-slot order (0, 1, …, `IssueWidth-1`) so the `claimed[]` mask (§3.3) accumulates correctly for same-op-class multi-issue."
  - In §4.1 line 198 and §4.2 line 235, replace `slot = pick_free_pending_slot()` with `slot = issue_slot_idx` (and add `issue_slot_idx` to the `getUnit`/`freeFU` signatures in §2.1/§2.3, or note that it is supplied implicitly by the calling `CallerIfcCL` port index).
- **Owner:** FUPool spec (internal).

---

### M3: `fu_complete_valid` not gated by squash

- **Location:** §2.5 (lines 96–107), §4.3 (line 275), §4.4 (line 317), §5.4 (line 382).
- **Review claim:** The CL spec allows `fu_complete_valid` to fire for squashed FUs and relies on the IQ's `isSquashedInIQ` filter. The gem5 spec (§3.4 line 486) requires `fu_complete_valid` to be suppressed (gated by `!squash_match[fu]`).
- **C++ verification:** **PARTIALLY VALID — but with an important nuance.** gem5 **C++ does NOT gate** the `FUCompletion` event on squash:
  - `FUCompletion::process()` (`inst_queue.cc:205–214`) calls `iqPtr->processFUCompletion(...)` unconditionally — no `isSquashed` check.
  - `processFUCompletion` (`inst_queue.cc:822–843`) decrements `wbOutstanding`, calls `fu_pool->freeUnitNextCycle(fu_idx)`, and pushes to `instsToExecute` — again no `isSquashed` check.
  - `wakeDependents` (`inst_queue.cc:1074`) DOES assert `!completed_inst->isSquashed()` (line 1091), so squashed insts are filtered before wakeDependents — but the FUCompletion event itself fires and the FU is freed.

  So the **CL spec's approach matches gem5 C++ behavior** (allow spurious completion, IQ filters downstream). The gem5 **spec text** (review's quote) is more aggressive than the C++ — it claims `fu_complete_valid` is suppressed, but the C++ does not implement that suppression.

  However, the CL model has a structural difference from gem5 C++ that changes the trade-off: in gem5 C++, the FUCompletion event fires at a *specific scheduled tick* and there is no per-FU combinational output bus to gate. In the CL model, `fu_complete_valid[fu]` is a **continuous combinational output** driven by the registered counter — and once C2 introduces `squash_match[fu]` (a combinational signal already computed for the counter-decrement gate), gating `fu_complete_valid` with `!squash_match[fu]` is **free** (one AND gate per FU, no extra comparator, no critical-path impact). Round-1 response Issue 4 argued "not gating is more HW-friendly" — that stance is **revised** now that C2 makes the gate free.
- **HW-friendliness:** With C2's `squash_match` defined, gating is free and avoids:
  - Spurious wakeups in dependent blocks (Scoreboard/IQ) that read `fu_complete_valid` combinationally.
  - Power cost of propagating a completion through the IQ pipeline only to discard it.
  - Subtle bugs if any downstream block bypasses the `isSquashedInIQ` filter (e.g., a future RTL scoreboard that directly ANDs `fu_complete_valid` with a wakeup CAM).
- **Recommendation:** **Fix (internal to FUPool).** Gate `fu_complete_valid` with `!squash_match[fu]`. This aligns with the gem5 spec text (the more conservative of the two gem5 sources) and supersedes the round-1 response Issue 4 "deviation note" — that deviation note should be REMOVED/REPLACED since the CL spec now matches the gem5 spec text rather than diverging from it.
- **Proposed spec change:**
  - §4.3 line 275: replace
    `fu_complete_valid[fu] = completionActive[fu] && (completionCounter[fu] == 0)`
    with
    `fu_complete_valid[fu] = completionActive[fu] && (completionCounter[fu] == 0) && !squash_match[fu]`.
  - §5.4 line 382 (squash timing table): update "Cycle N: … may still assert `fu_complete_valid`" to "Cycle N: `fu_complete_valid` is suppressed by `!squash_match[fu]` (no spurious assertion); IQ need not filter completions for squashed FUs in cycle N. Cycle N+1 onward: `completionActive` cleared by squash commit, so `fu_complete_valid` remains 0."
  - §5.5 line 392 (arbitration table row): update "combinational `fu_complete_valid` NOT gated by `squash_match`" to "combinational `fu_complete_valid` gated by `!squash_match[fu]` (§4.3) — no spurious assertion; squash commit and completion commit both clear `completionActive`/`unitBusy` (idempotent)."
  - Remove the round-1 deviation note (if it was added) that said the CL spec diverges from gem5 spec §3.4 by not gating — the divergence is now eliminated.
- **Owner:** FUPool spec (internal). Depends on C2.

---

### M4: Multi-completion overflow handling underspecified

- **Location:** §2.5 (line 107).
- **Review claim:** Overflow completions (more than `CompletionWidth` counters hit zero in one cycle) are mentioned but the buffer structure, drain arbitration, FU-free timing, and squash interaction are not specified.
- **C++ verification:** N/A — gem5 C++ has no completion bus or width limit; each `FUCompletion` event is independent and fires on its own scheduled tick, so there is no overflow scenario in C++. The multi-completion buffer is purely a CL/HW construct introduced by the `CompletionWidth` parameter.
- **HW-friendliness:** A small FIFO is the standard RTL pattern. Worst-case overflow in one cycle is `NumFUs` (every FU completes simultaneously, e.g., after a long stall). Realistically overflow > `IssueWidth` is rare (issue rate bounds completion rate), so a depth-`IssueWidth` FIFO suffices in steady state, with a fallback for the pathological all-complete case.
- **Recommendation:** **Fix (internal to FUPool).** Specify a completion FIFO with explicit structure, arbitration, FU-free timing, and squash interaction.
- **Proposed spec change:** Add a new §4.6 "Multi-Completion Buffer":
  > ### 4.6 Multi-Completion Buffer
  >
  > When more than `CompletionWidth` counters reach zero in the same cycle, overflow completions are buffered in a FIFO and drained across subsequent cycles.
  >
  > **Buffer structure:** `completionBuffer`: FIFO of depth `Max(1, IssueWidth)` entries, each entry `{ fu_idx: FUIdxWidth, seqnum: SeqNumWidth, free_fu: 1 }`. (Depth `IssueWidth` covers the steady-state case where all `IssueWidth` issue slots' ops complete simultaneously. For the pathological all-`NumFUs`-complete case, the FIFO may drop entries only if `fu_complete_free_fu=1` (non-pipelined) — but dropping is unsafe because the IQ would miss the wakeup. Therefore the FIFO MUST be sized to `NumFUs - CompletionWidth` for full safety, OR the spec must guarantee that `NumFUs` simultaneous completions cannot occur by construction. We adopt the latter: in a well-formed pipeline, issue rate ≤ `IssueWidth`, so completions per cycle ≤ `IssueWidth` in steady state; the FIFO depth is `IssueWidth`. A malformed configuration (e.g., all FUs loaded with the same long latency and completing simultaneously after a stall) MUST be prevented by the IQ's issue-rate discipline.)
  >
  > **Insertion (§4.3 step 2, when `completionCounter[fu] == 0` and `!squash_match[fu]`):** If the per-cycle completion counter `< CompletionWidth`, emit on the `fu_complete` bus slot directly. Otherwise enqueue into `completionBuffer`.
  >
  > **FU-free timing (non-pipelined):** `unitBusy[fu]` is cleared at the cycle the completion is **emitted on the bus** (not when the counter hits zero), to avoid leaking the FU if its completion is buffered. This means a non-pipelined FU whose completion is buffered remains busy for `≥1` extra cycle.
  >
  > **Drain arbitration:** Each cycle, after fresh completions are emitted, drain up to `CompletionWidth - num_fresh_completions` entries from `completionBuffer`. Priority: FIFO order (oldest first). Buffered completions take priority over fresh ones only if the buffer is non-empty at the start of the cycle (to bound drain latency); otherwise fresh completions go first.
  >
  > **Squash interaction:** On `pending_squash.valid`, scan `completionBuffer` and drop entries whose `seqnum > pending_squash.seqnum` (eager drop, matching §4.4's eager-free semantics). Also gate buffered-emission with `!squash_match` (the buffered entry's `seqnum` may now match a squash captured this cycle).
  >
  > **Fallback for `IssueWidth == 1`:** `CompletionWidth = 1`; the FIFO has depth 1. Worst-case drain latency = `NumFUs - 1` cycles (all FUs complete in one cycle). This matches the gem5 spec's Option 2 fallback (line 507).
- **Owner:** FUPool spec (internal).

---

### M5: `@update_ff` blocking vs non-blocking semantics

- **Location:** §1.1 (lines 27–31), §4.3 (lines 258–259), §5.5 (lines 395–401).
- **Review claim:** The spec says `@update_ff` "reads current (old) registered values; writes produce next-cycle values" (implying non-blocking `@=`), but the pseudocode uses `←` which could be rendered as Python `=` (blocking) — ambiguity must be resolved.
- **C++ verification:** N/A — gem5 C++ has no `@update_ff` concept; this is a PyMTL3 CL modeling convention.
- **HW-friendliness:** Non-blocking `@=` is the RTL-natural semantics (all reads see start-of-cycle state, all writes commit at the edge). Blocking `=` within `@update_ff` would create order-dependent behavior that does not map to a single RTL register update.
- **Recommendation:** **Fix (internal to FUPool).** State the semantics explicitly.
- **Proposed spec change:** Add to §1.1 (and reference from §4.3 and §5.5):
  > **`@update_ff` assignment semantics:** All `←` assignments in `@update_ff` use PyMTL3 non-blocking assignment (`@=`). All reads within `@update_ff` return the value at the start of the cycle (before any `@update_ff` writes). When multiple statements within the same `@update_ff` write the same register, the write that is **last in evaluation order** (per the §5.5 step ordering: 0 → 1 → 2 → 3) takes effect for the next state; statement order within a step is implementation-defined and must not be relied upon. The `←` symbol is used throughout §4 pseudocode as a notational shorthand for `@=`; it is NOT Python blocking `=`.
  >
  > **Consequence for §5.5 ordering:** The step ordering (0=alloc, 1=squash, 2=counter, 3=free-drain) is the evaluation order, NOT a sequencing of visible side-effects within the edge. Steps 1–3 read the OLD registered values; only their writes (in step order) determine the next-cycle register values.
- **Owner:** FUPool spec (internal).

---

### M6: `LatencyWidth` formula justification

- **Location:** §8 (line 509).
- **Review claim:** The CL spec's `ceil(log2(max(maxOpLatencies[c]) + 1))` is correct for shared-width use (counter + latency outputs), but the text's claim that "gem5's 5 bits represent only 0–31" is wrong — gem5's `ceil(log2(maxLat))` is correct for counter-only width (values 0..maxLat−1).
- **C++ verification:** **CONFIRMED VALID.** gem5 C++ uses `Cycles` (a `uint64_t` wrapper, `src/base/types.hh`) and plain `unsigned` for latency storage — there is no bit-packed `LatencyWidth` in C++. The `ceil(log2(maxLat))` formula appears only in the gem5 spec text and is correct for a counter-only width (counter range 0..maxLat−1). The CL spec's `+1` is justified by sharing the width across counter (0..maxLat−1) AND latency outputs/ROM entries (1..maxLat) — a CL-specific choice, not a gem5 bug fix.
- **HW-friendliness:** Sharing one width parameter is simpler for the spec but slightly wasteful (1 extra bit for the counter). A design that uses separate widths may use `ceil(log2(maxLat))` for the counter and `ceil(log2(maxLat+1))` for latency outputs. The shared width is acceptable.
- **Recommendation:** **Fix (internal to FUPool).** Reword the justification to remove the incorrect "gem5 undercounts" claim.
- **Proposed spec change:** Replace §8 line 509 with:
  > `LatencyWidth`: `ceil(log2(max(maxOpLatencies[c]) + 1))` — width of `completionCounter`, `fu_op_latency`, `fu_actual_latency`, and `capabilityMatrix[i][j].opLatency` ROM entries (typically 4–6 bits). Sized to accommodate both the completion counter (range 0..maxLat−1) and the latency outputs/ROM entries (range 1..maxLat), requiring `ceil(log2(maxLat+1))` bits. This is a CL-specific choice for a shared width parameter; the gem5 spec's `ceil(log2(maxLat))` is correct for a counter-only width and is not an undercount. A design that uses separate widths for counters and latency outputs may use `ceil(log2(maxLat))` for the counter.
- **Owner:** FUPool spec (internal).

---

### m1: Construction algorithm not specified

- **Location:** §3.1 (lines 113–119), §3.2 (lines 121–135), §3.5 (lines 158–164).
- **Review claim:** Population of `capabilityMatrix`, `fuPerCapList.funcUnitsIdx`/`size`, and pool-level arrays from `FUDesc`/`OpDesc` is not specified.
- **C++ verification:** **CONFIRMED VALID.** gem5 C++ constructor (`fu_pool.cc:85–154`) populates these via nested loops over `p.FUList` (FUDesc) and `i->opDescList` (OpDesc), calling `fuPerCapList[j->opClass].addFU(numFU + k)` (line 119), `fu->addCapability(j->opClass, j->opLat, j->pipelined)` (line 122), `maxOpLatencies[j->opClass] = max(...)` (line 124–125), and `pipelined[j->opClass] = false` if any FU is non-pipelined (line 127–128). The CL spec needs equivalent construction pseudocode.
- **Recommendation:** **Fix (internal to FUPool).** Add a §3.6 (or §8.2) "Construction" subsection with pseudocode mirroring `fu_pool.cc:85–154`.
- **Proposed spec change (sketch):**
  > ```
  > # Construction-time (elaboration), not @update_ff
  > numFU = 0
  > for FUDesc i in FUList:
  >     if i.number == 0: continue
  >     for OpDesc j in i.opDescList:
  >         capabilityList[j.opClass] = 1
  >         for k in 0..i.number-1:
  >             fuPerCapList[j.opClass].funcUnitsIdx.append(numFU + k)
  >             fuPerCapList[j.opClass].size += 1
  >         for k in 0..i.number-1:
  >             capabilityMatrix[numFU + k][j.opClass] = { supported:1, opLatency: j.opLat, pipelined: j.pipelined }
  >         if j.opLat > maxOpLatencies[j.opClass]: maxOpLatencies[j.opClass] = j.opLat
  >         if !j.pipelined: pipelined[j.opClass] = 0
  >     numFU += i.number
  > # All other state (unitBusy, completionCounter, etc.) per §8.1 reset values.
  > ```
  > (Matches `fu_pool.cc:88–153`; `pipelined[]` initialized to all-1 per `fu_pool.cc:93` `pipelined.fill(true)`.)
- **Owner:** FUPool spec (internal).

---

### m2: Naming inconsistency `NumFUs` vs `numFU`

- **Location:** §3.3 (line 141), §3.4 (line 151), §8 (lines 505, 508).
- **Review claim:** The C++ code and gem5 spec use `numFU`; §8 uses `NumFUs`.
- **C++ verification:** **CONFIRMED.** gem5 C++ uses `int numFU` (`fu_pool.hh:129`, `fu_pool.cc:88`, etc.).
- **Recommendation:** **Fix (internal to FUPool).** Standardize on `NumFUs` (capitalized) for consistency with `Num_OpClasses`, `IssueWidth`, etc. The C++ `numFU` is a code-level identifier; the spec convention is capitalized parameters.
- **Proposed spec change:** Replace all `numFU`/`numFU` references in the CL spec with `NumFUs`. (Single global find-replace; no semantic change.)
- **Owner:** FUPool spec (internal).

---

### m3: Combinational busy-skip `while` loop not bounded

- **Location:** §4.1 (lines 191–194, 227).
- **Review claim:** The `while` loop iterates up to `size` times for a fully-busy op-class — not directly synthesizable without unrolling.
- **C++ verification:** **CONFIRMED.** gem5 C++ uses the same `while` loop (`fu_pool.cc:177–183`), which is fine in C++ but not in RTL.
- **HW-friendliness:** The loop must be implemented as a fixed-iteration (unrolled to `size` iterations) priority encoder, or replaced by the free-list bitmap + priority encoder alternative (line 227).
- **Recommendation:** **Fix (internal to FUPool).** Add an explicit note that the `while` loop is an algorithmic description; specify the unrolled implementation requirement.
- **Proposed spec change:** Add to §4.1 (after the pseudocode):
  > **HW implementation note:** The `while` busy-skip loop is an algorithmic description. In synthesizable RTL it MUST be implemented as a fixed-iteration unrolled scan (iterate `size` times, break on first free FU) or as a priority encoder over `freeMask[opClass][fu] = capabilityMatrix[fu][opClass].supported && !unitBusy[fu] && !claimed[fu]`. The variable-latency loop is NOT synthesizable as written. For `NumFUs > 8` or `IssueWidth > 2`, the free-list bitmap + priority encoder (line 227) is the recommended default — it is `O(log NumFUs)` and supports parallel same-op-class allocation without serialization.
- **Owner:** FUPool spec (internal).

---

### m4: Spurious completions at squash boundary (ties into M3)

- **Location:** §4.4 (lines 302–321).
- **Review claim:** Without `squash_match` (C2), step 2 may process a completion and clear `unitBusy` for a FU that step 1 also clears — idempotent but drives spurious `fu_complete_valid` (M3).
- **C++ verification:** N/A — gem5 C++ has no FUPool-side squash (no `squash` method in `fu_pool.hh`). The CL spec's eager-free squash is itself a CL addition.
- **Recommendation:** **Fix (internal to FUPool).** Resolved by C2 (define `squash_match`) + M3 (gate `fu_complete_valid` with `!squash_match`). With both fixes applied, step 2 skips squashed FUs (no decrement, no completion commit, no spurious `fu_complete_valid`). The "idempotent double-clear" concern in §4.4 line 319 is then unreachable.
- **Proposed spec change:** Update §4.4 line 317–319 to reflect that with `squash_match` gating (C2/M3), spurious `fu_complete_valid` no longer fires in the squash cycle:
  > **Same-cycle completion vs squash:** With `squash_match[fu]` defined (§3.4) gating both the §4.3 counter loop and the `fu_complete_valid` output (§4.3 line 275), a FU whose counter reaches zero in the same cycle as a matching squash does NOT assert `fu_complete_valid` and is NOT processed by step 2 — it is solely handled by step 1 (squash eager-free). The "idempotent double-clear" scenario (former line 319) is therefore unreachable. The IQ need not filter completions for squashed FUs in the squash cycle.
- **Owner:** FUPool spec (internal). Depends on C2 and M3.

---

### m5: Multi-cycle squash not addressed

- **Location:** §4.4 (lines 299–315).
- **Review claim:** Single-cycle squash iterates all `NumFUs` FUs combinationally with full-width `SeqNum` compare — not scalable for `NumFUs > 16`.
- **C++ verification:** N/A — gem5 C++ does not have FUPool-side squash. The CL spec's eager-free squash is a CL addition; scalability is a CL/HW concern.
- **HW-friendliness:** For `NumFUs ≤ 16`, single-cycle squash with full-width compare closes timing easily. For `NumFUs > 16`, a multi-cycle squash (2 cycles) or CAM-based squash is needed. The gem5 spec discusses this (review m5 quote).
- **Recommendation:** **Fix (internal to FUPool).** Add a scalability note.
- **Proposed spec change:** Add to §4.4:
  > **Scalability note:** The single-cycle squash loop performs `NumFUs` full-width `SeqNum` compares combinationally. For `NumFUs ≤ 16` this closes timing comfortably. For `NumFUs > 16`, the spec RECOMMENDS either (a) a 2-cycle squash (first cycle: compute `squash_match[]` and store in a register; second cycle: apply eager-free), or (b) a CAM-based squash (store `completionSeqNum[fu]` in a CAM and parallel-compare against `pending_squash.seqnum` with truncated 16–20-bit tags per line 156). The 2-cycle squash delays squashed-FU visibility by one cycle (visible at N+2 instead of N+1) — the IQ MUST account for this in its squash-handling latency. (Matches gem5 spec §3.4 multi-cycle squash discussion.)
- **Owner:** FUPool spec (internal).

---

### m6: `completionCounter` stale value note

- **Location:** §3.4 (lines 151–153), §8.1 (lines 533–534).
- **Review claim:** §3.4 notes that `completionSeqNum` retains stale values (gated by `completionActive`), but does not note the same for `completionCounter`.
- **C++ verification:** N/A — no per-FU counter in C++.
- **Recommendation:** **Fix (internal to FUPool).** Add the parallel note for `completionCounter`.
- **Proposed spec change:** Append to §3.4 `completionCounter` description:
  > "Retains stale values after completion until next allocation (similar to `completionSeqNum`); `completionActive=0` gates all reads, so stale counter values are never observed by `@update_ff` or the `fu_complete_valid` zero-detect."
- **Owner:** FUPool spec (internal).

---

### m7: Extraneous explanatory/historical material

- **Location:** §1.1 (line 47), §2.2 (line 47), §3.3 (lines 145, 156), §3.4 (line 156), §4.3 (line 283), §2.4 (line 92).
- **Review claim:** ADR 0002 reference, C++ line citations, area notes, multi-issue essays, and SMT discussion impede readability of the implementation spec.
- **Recommendation:** **Defer (internal to FUPool, low priority).** Move the cited material to a "Design Notes" appendix. This is a readability improvement, not a correctness or implementation blocker. Round-1 accepted similar material as useful rationale; round-2's re-flag is valid but lower priority than C1/C2/M1–M6. Recommend deferring to a post-implementation cleanup pass.
- **Owner:** FUPool spec (internal, deferred).

---

### m8: State diagram conflates ALLOCATED and DEFERRED_FREE

- **Location:** §7 (lines 464–497).
- **Review claim:** Both `ALLOCATED` and `DEFERRED_FREE` encode `(unitBusy=1, completionActive=0)`; the diagram should distinguish the combinational `claimed[]` state (pre-commit) from the post-commit DEFERRED_FREE state.
- **Recommendation:** **Fix (internal to FUPool).** Clarify in the state diagram legend.
- **Proposed spec change:** Update §7 table:
  > | `ALLOCATED` | (claimed=1, unitBusy=0) | **Combinational-only state** in `@update_once`: a `getUnit` call has set `claimed[fu]=1` this cycle but `@update_ff` has not yet committed. NOT observable as `(unitBusy, completionActive)` — those registers still read as `FREE` until the edge. Transitions to `DEFERRED_FREE` (pipelined/1-cycle) or `EXECUTING` (non-pipelined multi-cycle) at the next `@update_ff` edge. |
  > | `DEFERRED_FREE` | (1, 0) + in `unitsToBeFreed` | Post-`@update_ff`-commit state for pipelined/1-cycle FUs. Visible as busy to `getUnit` for the rest of the current cycle (already-committed `unitBusy=1`). |
- **Owner:** FUPool spec (internal).

---

### m9: `claimed[]` serial dependency for `IssueWidth > 2`

- **Location:** §2.1 (line 47), §3.3 (lines 141–145), §4.1 (line 227).
- **Review claim:** The `claimed[]` mask creates a serial dependency between issue slots; for `IssueWidth > 2` the free-list bitmap should be the default.
- **Recommendation:** **Fix (internal to FUPool).** Strengthen the recommendation.
- **Proposed spec change:** Update §4.1 line 227:
  > **HW optimization (RECOMMENDED default for `IssueWidth > 2` or `NumFUs > 8`):** Replace the circular-queue busy-skip loop AND the `claimed[]` mask with a per-op-class `freeMask[opClass][NumFUs]` (= `capabilityMatrix[fu][opClass].supported && !unitBusy[fu]`), updated combinationally as each issue slot claims a FU. Allocation becomes a parallel priority encoder over `freeMask` (one encoder per issue slot, with the encoder for slot `i+1` masking out slot `i`'s claimed FU). This eliminates the serial `claimed[]` chain across issue slots — `O(log NumFUs)` per slot, fully parallel. The `claimed[]` mask approach (§3.3) is acceptable for `IssueWidth ≤ 2` where the chain length is 1.
- **Owner:** FUPool spec (internal).

---

### m10: Unused `pipelined[Num_OpClasses]` array

- **Location:** §3.5 (line 164).
- **Review claim:** The pool-level `pipelined[]` array is read-only from a hardware perspective (no logic reads it; per-FU `completionPipelined` is used instead).
- **C++ verification:** **CONFIRMED.** gem5 C++ has `pipelined[Num_OpClasses]` (`fu_pool.hh:81`) and exposes it via `isPipelined(capability)` (`fu_pool.hh:198–200`), which is called by the IQ at `inst_queue.cc:956`. In the CL spec, the per-FU `fu_alloc_fu_pipelined` output (returned by `getUnit`) supersedes the pool-level query — the IQ no longer calls `isPipelined`. So the CL spec's `pipelined[]` is indeed unused by hardware, but it is NOT unused in gem5 C++.
- **Recommendation:** **Fix (internal to FUPool).** Either remove it or label it explicitly as a debug/informational constant. Removing it is cleaner (eliminates a constant array); labeling is non-functional.
- **Proposed spec change:** Replace §3.5 `pipelined[]` row with:
  > | `pipelined[Num_OpClasses]` | 1-bit | Conservative summary: 0 if ANY FU for this op class is non-pipelined. **Debug/informational only** — no FUPool logic or output reads this array (per-FU `completionPipelined` drives `fu_complete_free_fu`, and `fu_alloc_fu_pipelined` is sourced directly from `capabilityMatrix[fu][opClass].pipelined`). Retained for parity with gem5 C++ `pipelined[]` (`fu_pool.hh:81`) and `isPipelined()` (`fu_pool.hh:198–200`), which in CL is superseded by the per-FU output. May be omitted in a minimal implementation. |
- **Owner:** FUPool spec (internal).

---

### m11: Confusing naming of `getFU` (combinational peek vs mutating C++ method)

- **Location:** §3.2 (lines 133–134).
- **Review claim:** Calling the combinational peek "getFU" is misleading given the C++ `getFU()` mutates `idx`.
- **C++ verification:** **CONFIRMED.** `FUIdxQueue::getFU` (`fu_pool.cc:65–74`) mutates `idx++`.
- **Recommendation:** **Fix (internal to FUPool).** Already resolved by M1's introduction of `getFU_peek_next()`. Update §3.2 to remove the "getFU() returns … and advances idx" wording and refer to `getFU_peek_next()` (combinational, non-mutating) and `next_idx_after()` (registered commit) instead.
- **Proposed spec change:** Replace §3.2 line 133 bullet:
  > - `getFU_peek_next(opClass, tmp_idx)` is the combinational peek used in `getUnit`'s busy-skip loop (§4.1). It advances a local combinational copy `tmp_idx` (NOT the registered `idx`) and returns the FU index at the new position. It does NOT check `unitBusy` — the caller iterates until a free FU is found or the queue wraps. The registered `idx` is committed in `@update_ff` via `next_idx_after(fu, oc)` (see M1 / §4.1).
- **Owner:** FUPool spec (internal).

---

## Cross-Block Conflicts

### Conflict 1 (from C1): Pipelined multi-cycle FU completion ownership — FUPool vs IQ

- **Source issue:** C1 (Critical).
- **Conflict description:** The recommended fix for C1 — restrict the FUPool's `completionCounter`/`Active`/`SeqNum`/`Pipelined` to non-pipelined multi-cycle FUs (matching parent spec §2.4 line 156 and gem5 C++ architecture) — requires the **IQ** to take over completion timing for pipelined multi-cycle FUs. Currently the CL FUPool spec owns this (incorrectly), and the IQ spec relies on `fu_complete` from the FUPool for all multi-cycle ops.
- **gem5 C++ precedent:** gem5 C++ already follows the recommended split: the FUPool has no per-FU completion state (`fu_pool.hh:79–90`); the IQ allocates an `FUCompletion` event per issued multi-cycle op (`inst_queue.cc:959–963`) and schedules it on the CPU event queue. For pipelined FUs, the FU is freed at issue (`inst_queue.cc:969–972`) and the completion event carries only the `DynInstPtr` (no FU free needed). For non-pipelined FUs, the FU is freed by the completion event (`inst_queue.cc:965–968`, `processFUCompletion` at `inst_queue.cc:833–836`).
- **CL adaptation:** The CL FUPool's registered counter for **non-pipelined** multi-cycle FUs is a clean RTL replacement for gem5's per-op event (one FU = one in-flight op = one counter — the natural 1:1 mapping). For **pipelined** multi-cycle FUs, the CL equivalent of gem5's per-op event is a per-issue-slot shift register in the IQ: at issue, the IQ shifts `(seqnum, fu_idx, free_fu=0)` into a shift register of depth `fu_actual_latency`; when the shift register's tail slot becomes valid, the IQ asserts its own `pipelined_complete` signal. This is `IssueWidth × maxLat × (SeqNumWidth + FUIdxWidth + 1)` bits — bounded and reasonable for typical `IssueWidth ≤ 4`, `maxLat ≤ 32`.
- **Impact on `IQ_Block_Spec.md`:** The IQ spec must add a "Pipelined FU Completion Tracking" subsection specifying the shift-register structure, the issue-side shift-in, the completion-side shift-out, and the squash interaction (flush shift-register entries matching the squash seqnum). The IQ's `fu_complete` interface (currently a single CalleeIfcCL from FUPool) must be widened to accept completions from BOTH the FUPool (non-pipelined) and the IQ's internal shift register (pipelined), OR the IQ must internally OR the two completion sources.
- **Impact on `O3_Execution_Spec.md`:** §2.4 line 156 already scopes counters to non-pipelined — no parent-spec change needed (the parent spec was correct; the CL FUPool spec was the one that over-extended). §3.2 line 254 may need a clarifying note that pipelined multi-cycle completion is IQ-internal.
- **Impact on `IEW_Block_Spec.md`:** IEW consumes the IQ's completion signal — if the IQ merges the two completion sources internally, IEW sees no change. If the IQ forwards both sources separately, IEW must handle two completion paths. Recommend the IQ-merge approach (cleaner IEW interface).
- **Recommendation:** **Flag for main-agent arbitration.** This is a cross-block architectural decision affecting FUPool, IQ, and IEW specs. The recommended direction (FUPool owns non-pipelined completion only; IQ owns pipelined completion via shift register) matches gem5 C++ and the parent spec, and is the cleanest RTL decomposition. Alternative (per-FU completion FIFO in FUPool, depth `maxOpLatency` for pipelined FUs) keeps completion in the FUPool but adds significant state and does not match gem5's architectural split.
- **Owner:** Main-agent arbitration. FUPool, IQ, and parent spec edits follow the chosen direction.

---

## Summary Table

| ID | Severity | Validity | Category | Resolution | Owner |
|----|----------|----------|----------|------------|-------|
| C1 | Critical | **VALID** | Correctness | Restrict counter to non-pipelined multi-cycle FUs; IQ owns pipelined completion (matches gem5 C++ and parent spec §2.4 line 156). | **Cross-block** (Conflict 1) |
| C2 | Critical | **VALID** | Correctness | Add `squash_match[NumFUs]` combinational wire in §3.4; define as `pending_squash.valid && completionActive[fu] && (completionSeqNum[fu] > pending_squash.seqnum)`. | FUPool (internal) |
| M1 | Major | **VALID** | Correctness | Define `getFU_peek_next()` (combinational, non-mutating) and `next_idx_after(fu, oc)` (registered commit) in §3.2/§4.1. | FUPool (internal) |
| M2 | Major | **VALID** | Correctness/HW | Replace `pick_free_pending_slot()` with dedicated-slot policy: slot `i` ↔ issue port `i`. (Round-1 Issue 8 fix was not applied; re-apply.) | FUPool (internal) |
| M3 | Major | **PARTIALLY VALID** | Consistency | Gate `fu_complete_valid` with `!squash_match[fu]` (free once C2 is applied). Supersedes round-1 response Issue 4's deviation note. CL behavior matches gem5 C++; with the gate, also matches gem5 spec text. | FUPool (internal, depends on C2) |
| M4 | Major | **VALID** | Coverage | Add §4.6 "Multi-Completion Buffer": FIFO depth `IssueWidth`, drain arbitration (oldest first), FU-free at emit (not at counter-zero), squash drops matching entries. | FUPool (internal) |
| M5 | Major | **VALID** | Hardware | State explicitly that all `←` in `@update_ff` use PyMTL3 `@=` (non-blocking); reads return start-of-cycle values; last-write-in-evaluation-order wins. | FUPool (internal) |
| M6 | Major | **VALID** | Correctness | Reword §8 LatencyWidth justification: remove "gem5 undercounts" claim; clarify `+1` is for shared width across counter (0..maxLat−1) and latency outputs (1..maxLat). | FUPool (internal) |
| m1 | Minor | **VALID** | Coverage | Add construction pseudocode for `capabilityMatrix`/`fuPerCapList`/pool arrays from `FUDesc`/`OpDesc` (mirrors `fu_pool.cc:85–154`). | FUPool (internal) |
| m2 | Minor | **VALID** | Consistency | Standardize on `NumFUs` (capitalized) throughout. | FUPool (internal) |
| m3 | Minor | **VALID** | Correctness | Add HW note: `while` loop is algorithmic; must be unrolled or replaced with priority encoder / free-list bitmap. | FUPool (internal) |
| m4 | Minor | **VALID** | Correctness | Resolved by C2 + M3 (no spurious `fu_complete_valid` to double-clear). Update §4.4 to remove the unreachable idempotent-double-clear note. | FUPool (internal, depends on C2/M3) |
| m5 | Minor | **VALID** | Hardware | Add scalability note: for `NumFUs > 16`, recommend 2-cycle squash or CAM-based squash with truncated seqnum. | FUPool (internal) |
| m6 | Minor | **VALID** | Correctness | Add note that `completionCounter` retains stale values (gated by `completionActive`), parallel to `completionSeqNum` note. | FUPool (internal) |
| m7 | Minor | **VALID** | Conciseness | Defer to post-implementation cleanup: move ADR/C++ citations/area notes to a Design Notes appendix. | FUPool (internal, deferred) |
| m8 | Minor | **VALID** | Consistency | Clarify state diagram: `ALLOCATED` is combinational-only (claimed, pre-commit); `DEFERRED_FREE` is post-commit. | FUPool (internal) |
| m9 | Minor | **VALID** | Hardware | Strengthen: free-list bitmap + priority encoder is RECOMMENDED default for `IssueWidth > 2` or `NumFUs > 8` (not just an alternative). | FUPool (internal) |
| m10 | Minor | **VALID** | Consistency | Label `pipelined[Num_OpClasses]` as debug/informational only (no HW logic reads it; per-FU `completionPipelined` is used). | FUPool (internal) |
| m11 | Minor | **VALID** | Consistency | Resolved by M1: replace "getFU() advances idx" wording with `getFU_peek_next()` / `next_idx_after()` references. | FUPool (internal) |

**Counts:** 2 Critical (1 cross-block, 1 internal), 6 Major (all internal), 11 Minor (10 internal, 1 deferred). One cross-block conflict (C1) requires main-agent arbitration before implementation can proceed; all other issues are internally resolvable by FUPool spec edits.

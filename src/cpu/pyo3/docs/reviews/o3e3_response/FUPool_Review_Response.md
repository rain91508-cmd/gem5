# FUPool CL Spec — Round 3 Review Response

> **Response to:** `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3e_3/FUPool_review.md`
> **CL spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/FUPool_Block_Spec.md` (880 lines, round-2 update)
> **Evidence base:** gem5 C++ — `src/cpu/o3/fu_pool.hh` (211 lines), `src/cpu/o3/fu_pool.cc` (257 lines), `src/cpu/o3/inst_queue.hh` (FUCompletion at lines 185–213), `src/cpu/o3/inst_queue.cc` (processFUCompletion at 822–843; scheduleReadyInsts at 848–978; squash at 1294–1419); `src/cpu/o3/iew.cc` (squash at 438–509); ADRs 0006, 0008, 0009; parent spec `O3_Execution_Spec.md`.

---

## Verdict

**The round-3 review is stale: it evaluates the pre-round-2 (o3e_2) version of the FUPool spec, not the current 880-line round-2 spec.** All twelve numbered issues (C1, C2, M1–M5, Mi1–Mi5) have already been resolved in the round-2 update, and the review's specific textual claims (e.g., "missing `fu_complete_result_data`", "single completion register per FU", "undefined `getFU_peek_next`", "typo `configration`", "2 Mem FUs named MemAGU0/MemAGU1", "comment `Notify IQ/LSQ`") do not match the current spec text — verified by direct grep.

**Scorecard:**
- INVALID (already resolved in round 2): C1, C2, M1, M2, M3, M5, Mi1, Mi2, Mi3, Mi5 — 10 issues
- INVALID (resolved; review's factual premise is wrong): part of Mi4 (review claims 2 Mem FUs; spec has 1)
- PARTIALLY VALID (minor optional clarification): Mi4 (variable-latency memory-op completion routing could be cross-referenced in the Mem cluster row)
- Genuine minor gap not in the numbered issues: no explicit `isDrained`-style status output to IEW Control (gem5 has `isDrained()` at `fu_pool.hh:202-203`); the input side (`ic_drain`, spec line 148) is covered, the output side is not.

**No spec changes are required to unblock CL implementation.** One optional minor clarification (Mi4) and one optional minor addition (drain status output) are proposed below. No cross-block conflicts require main-agent arbitration.

**Recommended action:** Close the round-3 review as stale; re-run a fresh review against the round-2 spec if a substantive critique is still desired.

---

## Issue-by-Issue Analysis

### C1: Missing `fu_complete_result_data[MaxDestRegs]` interface — **INVALID (already resolved)**

**Review claim:** §1.1 lists only `fu_complete_valid`, `fu_complete_seqnum`, `fu_complete_dest_reg_idx`, `fu_complete_pc`, `fu_complete_inst`, `fu_complete_flags`; no result data bus.

**Evidence against:**
- Spec §1.2 (lines 68–73) defines the FUPool→WriteBack completion port with exactly four signals: `fu_complete_valid`, `fu_complete_seqnum`, `fu_complete_result_data[MaxDestRegs]`, `fu_complete_dest_count`. The line 72 entry reads: *"`fu_complete_result_data[MaxDestRegs]` | MaxDestRegs × RegDataWidth | FUPool → WriteBack | **Arrayed result data** (ADR 0006 D6), one entry per destination register. Each entry carries `{valid, data}` …"*
- The fields the review alleges (`fu_complete_pc`, `fu_complete_inst`, `fu_complete_flags`, `fu_complete_dest_reg_idx`) **do not exist** in the current spec — confirmed by grep (no matches).
- §2.5.1 (line 253) defines the internal storage: `completionResult[NumFUs_c][MaxDestRegs]` of type `arrayed {valid, data}`.
- §3.2 (lines 374–381) writes the pyisa execute result into `arrayed_result[MaxDestRegs]` with per-dest valid bits, captured into `pending_compute[slot].result`.
- §3.4 (lines 473, 479) drives `fu_complete_result_data` from `completionResult[fu]` (non-pipelined) / `pipelinedPipeline[fu].tail.result_data` (pipelined).
- `MaxDestRegs` is parameterized at line 801 (default 2–4, ISA-dependent), exactly as the review's own fix requests.
- ADR 0009 (lines 22, 66) mandates this exact port; the spec implements it verbatim.

**Decision:** Purely internal; no change needed. The review is reading an old draft.

---

### C2: Pipelined FU state corruption — single completion register per FU — **INVALID (already resolved)**

**Review claim:** Per-FU state is a single `fu_completion_cycle_valid` / `fu_completion_cycle` / `fu_op_seqnum`, which would be overwritten on back-to-back pipelined allocation.

**Evidence against:**
- Spec §2.5.2 (lines 257–272) defines a **per-FU shift-register pipeline of depth `opLatency`**: `pipelinedPipeline[fu][opLatency]` with each stage holding `{valid, seqnum, result_data[MaxDestRegs], dest_count}`. The header (lines 259) explicitly states: *"Pipelined FUs use an internal shift-register pipeline of depth `opLatency` … This supports back-to-back pipelined allocation (multiple in-flight ops at different pipeline stages) without the per-FU single-counter overwrite hazard (round-2 C1)."*
- §3.2 (lines 404–409) shifts new compute results into the pipeline head at compute-latch commit.
- §3.4 (lines 462–466) advances the pipeline; lines 477–480 emit completion from the tail stage.
- §8.1 (line 826) resets all pipeline stages to invalid.
- The non-pipelined path (§2.5.1) keeps the down-counter — which is correct because non-pipelined FUs have only one in-flight op at a time by definition.

**Deviation from gem5 — adaptation assessment:**
In gem5, pipelined FU completion is **not** tracked in the FUPool at all. The IQ schedules a per-instruction `FUCompletion` event (`inst_queue.hh:185–213`, scheduled at `inst_queue.cc:959–963`), and the FU is freed at issue time via `freeUnitNextCycle(idx)` (`inst_queue.cc:971`). The FUPool only tracks `unitBusy` (`fu_pool.hh:87`, `fu_pool.cc:187`) — it has zero completion state.

The CL spec's per-FU shift-register pipeline is an **intentional adaptation** required by ADR 0006: because FUPool now owns Phase B compute (pyisa dispatch + result production), it must own the completion timing too. The shift-register approach is HW-friendly (no CAM, no event scheduler, fixed-depth shift register = `O(opLatency × fu_width)` flip-flops, synthesizable). This is the correct design choice for a CL model and supersedes gem5's host-CPU-event-driven model.

**Decision:** Purely internal; no change needed.

---

### M1: Undefined helpers `getFU_peek_next()` / `next_idx_after()` — **INVALID (already resolved)**

**Review claim:** Both helpers are used in §3.2 but never defined; allocation policy unclear.

**Evidence against:**
- Spec §2.3 (lines 195–205) explicitly defines both helpers:
  - `getFU_peek_next(opClass, tmp_idx)` (lines 195–199): combinational peek that advances a local `tmp_idx` and returns the FU index at the new position; does NOT check `unitBusy`; caller iterates until a free FU is found or the queue wraps. Pseudocode: `next_tmp = (tmp_idx + 1) % size; return (next_tmp, funcUnitsIdx[next_tmp])`.
  - `next_idx_after(fu, opClass)` (lines 200–205): returns `(pos + 1) % size` where `pos` is the position of `fu` in `funcUnitsIdx[]`; used in `@update_ff` (step 0) to advance the registered `idx` past the allocated FU.
- §2.3 (lines 186–189) defines `fuPerCapList[NumClusterOpClasses_c]` with `funcUnitsIdx[]`, registered `idx`, and `size` — the round-robin state is **per-cluster per-op-class** (one `idx` per op-class within each cluster), exactly addressing the review's question "is `last_allocated_idx` per-cluster?".
- The allocation policy is round-robin (matches gem5 `FUIdxQueue::getFU` at `fu_pool.cc:65–74`, which the spec cites at line 209). §3.1 (lines 313–331) additionally implements the priority-encoder free-list scan for same-cycle multi-issue, with explicit `already_selected` masking across issue slots.

**Decision:** Purely internal; no change needed.

---

### M2: Squash eager-free timing is incorrect (same-cycle combinational write) — **INVALID (already resolved)**

**Review claim:** §3.6 says squash eager-free happens "in the same cycle", requiring combinational writes to registered `fu_busy` state.

**Evidence against:**
- Spec §3.6 (lines 506–538) implements exactly the review's prescribed fix:
  - `@update_once` captures the squash: `pending_squash ← {valid:1, seqnum: seqNum}` (line 513).
  - `@update_ff` applies the eager-free at the next edge (lines 518–538): clears `completionActive`, `completionCounter`, `completionResult`, `unitBusy` for matching non-pipelined FUs; calls `pipelinedPipeline[fu].flush_younger(...)` for pipelined FUs; filters `unitsToBeFreed`.
  - Line 508 states: *"the state clears commit at the next clock edge (visible next cycle), consistent with the CL 'state commits visible next cycle' rule (§1.1)."*
- §4.5 timing table (lines 610–616) confirms: cycle N broadcast → N `@update_once` capture → edge N→N+1 `@update_ff` eager-free → N+1 visible as free.
- §2.6 (lines 273–279) defines the combinational `squash_match[fu]` wire that gates §3.4's counter loop and `fu_complete_valid` output — this is the review's prescribed `squash_kill_vec`.
- §9 (line 867) maps squash capture to `@update_once` and (line 874) maps squash eager-free commit to `@update_ff`.

**Decision:** Purely internal; no change needed. The spec implements the review's fix verbatim (under the name `squash_match` rather than `squash_kill_vec`).

---

### M3: Operand input interface not defined as arrayed top-level port — **INVALID (already resolved)**

**Review claim:** Top-level `fu_operand_data[MaxSrcRegs]` (or per-cluster `fu_dispatch_operand_data[NumClusters][MaxSrcRegs]`) is missing; bit widths undefined.

**Evidence against:**
- Spec §1.1 (lines 49–62) defines the full ReadOperand→FUPool `fu_operand` interface as top-level per-Execute-slot ports, including:
  - `fu_operand_valid[MaxWidth]` (line 55)
  - `fu_operand_data[MaxWidth][MaxSrcRegs]` (line 56): width `MaxWidth × MaxSrcRegs × DataWidth`, direction `RO → FUPool`, *"Packaged source operand values (arrayed per `MaxSrcRegs`)"*
  - `fu_op_class[MaxWidth]`, `fu_inst_seqnum[MaxWidth]`, `fu_dest_count[MaxWidth]`, `fu_fu_idx[MaxWidth]` (lines 57–60)
- `MaxSrcRegs` is parameterized at line 800 (default 3–4, ISA-dependent), addressing the review's "define `MaxSrcRegs` as a parameter" request.
- The interface follows ADR 0006's producer/consumer model: ReadOperand is the producer, FUPool is the consumer. The per-slot (not per-cluster) layout is more HW-friendly — one Execute-slot corresponds to one set of wires, and the cluster is determined combinationally from `fu_op_class` (line 47), avoiding per-cluster fanout at the top level.

**Comparison to review's proposed fix:** The review proposes `fu_dispatch_*[NumClusters]` per-cluster ports. The spec's `fu_operand_*[MaxWidth]` per-slot ports are strictly cleaner for this architecture: the cross-queue age arbiter (ADR 0008) selects up to `IssueWidth` globally-oldest instructions per cycle, which then flow through ReadOperand Phase A and arrive at FUPool as `MaxWidth` Execute-slots — there is no per-cluster dispatch fanout at this interface. The spec's choice is the more HW-friendly design.

**Decision:** Purely internal; no change needed.

---

### M4: Per-cluster dispatch tables and op-latency configuration not specified — **INVALID (already resolved)**

**Review claim:** §6 lists FU counts but does not define dispatch mapping, opLatency per op per FU, issueLatency/pipelined mask, or FU capability symmetry within a cluster.

**Evidence against:**
- **Dispatch mapping:** §2.1 (lines 156–172) gives the static `opClass → cluster` mapping table; §2.4 (lines 211–240) defines the per-cluster `dispatch_table[NumClusterOpClasses_c]` populated at construction from pyisa's opclass→execute mapping; §8.2 (line 850) shows the construction-time population `dispatch_table_c[j.opClass] = pyisa_opclass_to_execute(j.opClass)`.
- **opLatency per op per FU:** §2.2 note (line 168) defines `fuDesc[fu][opClass] = {supported, opLatency, pipelined}` per-FU per-op-class ROM; §8.2 (line 846) populates it from `OpDesc`: `fuDesc_c[numFU_c + k][j.opClass] = {supported:1, opLatency: j.opLat, pipelined: j.pipelined}`.
- **pipelined mask:** `pipelined_c[opClass]` conservative summary is at §2.7 (line 287); per-FU pipelined flag is `fuDesc[fu][opClass].pipelined`, returned to the IQ as `fu_alloc_fu_pipelined` (§1.5, line 114). §8.2 (lines 847–848) shows the construction-time `if !j.pipelined: pipelined_c[j.opClass] = 0` logic, matching gem5 `fu_pool.cc:127–128`.
- **FU capabilities within a cluster:** §2.1 (lines 162–166) names the FUs per cluster (e.g., Int: IntALU, IntMult, IntDiv); §2.2 note (line 168) states *"An FU's supported op classes and per-op latency/pipelined flags are stored in a per-cluster `fuDesc[fu][opClass]` ROM scoped to the cluster's op classes only"* — this explicitly supports asymmetric FUs (e.g., an IntMult FU that supports only IntMult/IntDiv, not IntAlu). §8 design parameters (lines 809–815) document `FUDesc.count`, `OpDesc.opClass`, `OpDesc.opLat`, `OpDesc.pipelined`.
- **Concrete opLatency values (ADD=1, MUL=3, DIV=20):** intentionally not enumerated — these are configuration-dependent, sourced from the ISA's `FUDesc`/`OpDesc` parameters at construction. This matches gem5 exactly: `fu_pool.cc:124–128` reads `j->opLat`/`j->pipelined` from `OpDesc` params, not from any hardcoded table. The spec cannot enumerate concrete values without picking a specific ISA config.

**Deviation from gem5 — adaptation assessment:**
gem5 has no pyisa dispatch table — it uses `inst->execute(xc)` on the host CPU (ADR 0006 context, lines 7–9). The per-cluster pyisa dispatch table is an intentional CL adaptation mandated by ADR 0006 D5. The `fuDesc[fu][opClass]` ROM is the CL analogue of gem5's `FuncUnit::capabilityMap` + `maxOpLatencies`/`pipelined` arrays (`fu_pool.hh:79–84`), scoped per cluster per ADR 0008. This makes sense and is HW-friendly (small per-cluster ROM vs. gem5's full `NumFUs × Num_OpClasses` matrix).

**Decision:** Purely internal; no change needed. (Optional non-normative example table could be added for documentation, but is not required for correctness.)

---

### M5: `@update_once` vs `@update_ff` markers not delineated — **INVALID (already resolved)**

**Review claim:** §3 describes behaviors but doesn't mark combinational vs sequential.

**Evidence against:**
- §1.1 CL Modeling Conventions table (lines 26–39) explicitly maps each operation to its domain:
  - `@update_once`: `getUnit` reads, `fu_operand` latches + pyisa dispatch, `freeFU`/`squash` capture, `squash_match` read.
  - `@update_ff`: commits pending allocations/frees/squashes, loads down-counter / shifts pipeline, decrements counters, self-clears `unitBusy`/`completionActive`.
  - Same-cycle vs next-cycle semantics documented (line 34).
  - Combinational outputs documented (line 35).
  - Critical ordering rule `@update_ff` runs BEFORE `@update_once` (line 37).
- §3 pseudocode uses explicit `# @update_once body` and `# @update_ff body` comments (e.g., lines 311, 335, 359, 385, 420, 447, 510, 517).
- §9 (lines 860–878) provides a comprehensive CL Modeling Conventions table mapping every concern (allocation read, compute dispatch, free capture, squash capture, squash_match, allocation commit, compute-latch commit, counter decrement, unitBusy self-clear, free drain, squash eager-free, combinational outputs, caller interface calls) to `@update_once` or `@update_ff`.
- §4.6 (lines 619–635) documents the `@update_ff` evaluation order (steps 0–4) and the rationale for each ordering constraint.

**Comparison to review's proposed fix:** The review suggests colored `<span>` HTML markers. The spec uses explicit pseudocode comments + two structured tables, which is equally clear and more portable across renderers. Stylistic choice only.

**Decision:** Purely internal; no change needed.

---

### Mi1: Typo "configration" — **INVALID (already resolved)**

**Review claim:** §2.4 has `CFUConfiguration(cfu_configration)`.

**Evidence against:**
- Spec §2.4 (lines 211–240) contains no `CFUConfiguration` symbol at all. Grep for `configration` across the spec returns **zero matches**.

**Decision:** Purely internal; no change needed. Review is reading an old draft.

---

### Mi2: Comment "Notify IQ/LSQ" — **INVALID (already resolved)**

**Review claim:** §3.5 completion code comment says "Notify IQ/LSQ via WriteBack (ADR 0009)".

**Evidence against:**
- Spec §3.5 (lines 494–504) is now titled "`squash_match` Method (Round-2 C2)" — it is no longer the completion section. The completion logic lives in §3.4.
- Grep for `Notify IQ/LSQ` across the spec returns **zero matches**.
- §1.2 (line 66) explicitly states: *"This output goes to **WriteBack (NOT directly to the IQ)**."* — the opposite of the review's claim.
- §1.2 (line 79): *"The round-1 `fu_complete_fu_idx` and `fu_complete_free_fu` outputs to the IQ are **removed**"*

**Decision:** Purely internal; no change needed.

---

### Mi3: Seqnum squash match comparison operator not defined — **INVALID (already resolved)**

**Review claim:** "matches the squashed seqnum range" is not precisely defined.

**Evidence against:**
- Spec §3.6 (line 520): `match = (completionSeqNum[fu] > pending_squash.seqnum)` — strict greater-than (younger-than).
- §1.7 (line 147): *"Squash all FUs with `completionSeqNum[fu] > ic_squash_seqnum`"*
- §3.5 (line 501): `squash_match`: `return completionActive[fu] && (completionSeqNum[fu] > seqNum)`
- §5.2 (line 705): `for each fu with completionSeqNum[fu] > ic_squash_seqnum:`

This matches the review's prescribed fix verbatim and matches gem5's IQ squash semantics at `inst_queue.cc:1321–1322`: `while (squash_it != instList[tid].end() && (*squash_it)->seqNum > squashedSeqNum[tid])`.

**Decision:** Purely internal; no change needed.

---

### Mi4: Mem cluster FUs and LSQ relationship unclear — **PARTIALLY VALID (minor optional clarification)**

**Review claim:** Mem cluster has 2 FUs ("MemAGU0", "MemAGU1"); their purpose and LSQ interaction unclear; variable-latency completion timing unclear.

**Evidence against (review's factual premise is wrong):**
- Spec §2.1 (line 166): Mem cluster has **one** FU named `AddressCalcFU`, not two.
- §8 (line 788): `NumFUs_c` example: `Mem=1`.
- §6 cluster table (line 732): Mem row says *"Effective-address calc only (Phase B for mem); D-cache access via LSQ (Phase B2)"*.
- §2.1 (line 170): *"The AddressCalcFU computes the effective address (Phase B for memory ops). The actual memory access goes to the LSQ (Phase B2). The Mem cluster does not contain memory access FUs — only address computation."*
- ADR 0008 (line 26): *"Memory ops (MemRead, MemWrite) go to the MemIQ cluster. The AddressCalcFU computes the effective address. The actual memory access goes to LSQ (Phase B2). The MemIQ does not contain memory access FUs — only address computation."*

So the review's claim of "2 FUs" and "MemAGU0/MemAGU1" is factually wrong, and the AGU-vs-LSQ split IS documented.

**Partially valid portion:** The review's deeper question — *"How does completion timing work for memory ops where latency is variable (cache hit vs. miss)?"* — is not explicitly answered in the Mem cluster row. The answer is implicit but scattered:
- §1.3 (line 90): *"Memory instructions assert it [`ro_inst_executed`] from the LSQ (not FUPool)."*
- ADR 0006 (line 17): *"Phase B2 (memory access) stays in LSQ"*
- The implication is that FUPool completes only the Phase B address-calc step at `N + opLatency` (with the small fixed opLatency of AddressCalcFU), and the variable-latency Phase B2 completion routes LSQ → WriteBack (not through FUPool). This is architecturally correct but not cross-referenced in the Mem cluster row of §6.

**Decision:** Purely internal; optional minor clarification recommended (not required for correctness).

**Proposed spec change (optional):** Append one sentence to the §6 Mem cluster row's Notes column (line 732):

```
| **Mem** | MemRead, MemWrite (address calc only) | AddressCalcFU | Mem opClasses only | Effective-address calc only (Phase B for mem); D-cache access via LSQ (Phase B2). FUPool completes only the address-calc step at `N+opLatency` (fixed small latency); variable-latency memory-op completion (cache hit/miss) routes LSQ → WriteBack, NOT through FUPool (§1.3). |
```

---

### Mi5: Dispatch backpressure / `fu_ops_queue` definition incomplete — **INVALID (already resolved)**

**Review claim:** `fu_ops_queue` is mentioned in §1.2 but not defined in §2; dispatch token/tag protocol unclear.

**Evidence against:**
- Grep for `fu_ops_queue` across the spec returns **zero matches**. The review is referencing a stale draft.
- The current spec uses `pending_compute[MaxWidth]` (§2.8, line 295) as the per-slot compute-request buffer, with explicit type `{valid, fu_idx, op_class, seqnum, dest_count, operand_data[MaxSrcRegs]}` and behavior ("Captured by `fu_operand` handoff (`@update_once`); committed by `@update_ff`").
- The dispatch tag protocol is fully specified:
  - IQ receives `fu_alloc_fu_idx` at issue time (§1.5, line 109).
  - IQ carries this through to `iq_issue_fu_idx` → `fu_fu_idx` in the ReadOperand→FUPool handoff (§1.1, line 60): *"FU index (carried through from `iq_issue_fu_idx`) — identifies the allocated FU for the compute dispatch; correlates the issue-time `getUnit` allocation with the Execute-time compute request."*
  - Post-dispatch, FUPool fully owns the op (per ADR 0006/0008) — IQ does NOT need to track FU index downstream; completion routes FUPool → WriteBack → IQ (`wb_wake_seqnum`), and IQ CAMs by seqnum (ADR 0009).
- Backpressure is handled via the `pending_*` slot discipline: §2.8 (line 298) — *"Each slot's `valid` bit is cleared by `@update_ff` after commit, guaranteeing a slot is free at the start of each `@update_once`."* The IQ calls `getUnit`/`freeFU` in issue-slot order; over-subscription is prevented by the per-slot `pending_alloc`/`pending_free` capture.

**Decision:** Purely internal; no change needed.

---

## Additional Observation (not in the review's numbered issues): Drain/switchout output interface

The review's §2.1 coverage table notes: *"FU reset on drain/switchout | Yes | ❌ Missing | No drain/switchout interface."* This is a coverage-table observation, not a numbered issue, but worth addressing.

**Evidence:**
- gem5 `fu_pool.hh:202–206` defines `bool isDrained() const` (checks all `unitBusy == false`) and `void takeOverFrom() {}` (empty no-op).
- CL spec §1.7 (line 148) defines the **input** `ic_drain[MaxThreads]`: *"Drain request — FUPool stops accepting new `fu_operand`/`getUnit` until released."*
- CL spec §8.1 documents reset values; §9 documents `s.reset` power-on reset.
- CL spec does NOT define an `isDrained`-style **output** status back to IEW Control, nor an explicit `takeOverFrom` method.

**Assessment:** This is a genuine minor gap on the output side, but it is not a CL implementation blocker:
- `takeOverFrom()` is empty in gem5 (`fu_pool.hh:206`), so omitting it loses nothing.
- `isDrained()` in gem5 is consumed by `IEW::isDrained()` (`iew.cc:371`) along with `ldstQueue.isDrained() && instQueue.isDrained()`. In the CL architecture, IEW Control (ADR 0007) owns the control plane and can compute "FUPool drained" itself by reading `unitBusy`/`completionActive`/`pipelinedPipeline.any_valid` over a status bus — or FUPool can expose a single `fu_drained` output bit. Either is a minor addition.

**Decision:** Purely internal; optional minor addition. Not required for round-3 closure.

**Proposed spec change (optional):** Add one row to §1.7 (or a new §1.8):

```
| `fu_drained` | 1 | FUPool → IC | Asserted when all `unitBusy[c][fu]==0`, all `completionActive[c][fu]==0`, and all `pipelinedPipeline[c][fu]` stages invalid. Consumed by IEW Control's drain coordinator. Matches gem5 `FUPool::isDrained()` (`fu_pool.hh:202-203`). |
```

---

## Cross-Block Conflicts

**None.** All twelve numbered issues are purely internal to the FUPool spec. No conflicts with ReadOperand, WriteBack, IQ, LSQ, or IEW Control specs require main-agent arbitration.

The only cross-block touchpoints are:
- §1.1 `fu_operand_data[MaxSrcRegs]` from ReadOperand — consistent with ADR 0006 and the parent spec §7.3 (line 577).
- §1.2 `fu_complete_result_data[MaxDestRegs]` to WriteBack — consistent with ADR 0009 and the parent spec §7.4 (line 582).
- §1.7 `ic_squash`/`ic_drain` from IEW Control — consistent with ADR 0007.
- §1.4–§1.6 `getUnit`/`freeFU` from IQ — consistent with ADR 0008's per-cluster IQ model.

All four touchpoints are spec'd and align with their respective ADRs and sibling specs.

---

## Summary Table

| ID | Severity per review | Validity | Already resolved in round 2? | Spec change required? | Notes |
|----|---------------------|----------|------------------------------|-----------------------|-------|
| C1 | Critical | INVALID | Yes — §1.2 line 72, §2.5.1 line 253, §3.2 lines 374–381, §3.4 lines 473/479 | No | Review's claimed fields (`fu_complete_pc`, `fu_complete_inst`, `fu_complete_flags`, `fu_complete_dest_reg_idx`) do not exist in current spec (grep: 0 matches) |
| C2 | Critical | INVALID | Yes — §2.5.2 lines 257–272, §3.2 lines 404–409, §3.4 lines 462–466/477–480 | No | Per-FU shift-register pipeline of depth `opLatency`; intentional adaptation of gem5's per-instruction `FUCompletion` event model (`inst_queue.hh:185–213`) required by ADR 0006 |
| M1 | Major | INVALID | Yes — §2.3 lines 195–205 | No | Both helpers explicitly defined; round-robin state is per-cluster per-op-class |
| M2 | Major | INVALID | Yes — §3.6 lines 506–538, §2.6 lines 273–279, §4.5 lines 610–616 | No | Implements review's prescribed fix verbatim (under name `squash_match`) |
| M3 | Major | INVALID | Yes — §1.1 lines 49–62 | No | `fu_operand_data[MaxWidth][MaxSrcRegs]` defined as top-level port; per-slot layout is more HW-friendly than review's proposed per-cluster layout |
| M4 | Major | INVALID | Yes — §2.1, §2.4, §8.2, §8 params | No | Per-cluster `dispatch_table` + `fuDesc[fu][opClass]` ROM; concrete opLatency values are config-dependent (matches gem5 `fu_pool.cc:124–128`) |
| M5 | Major | INVALID | Yes — §1.1 table, §3 pseudocode comments, §9 table, §4.6 ordering | No | Explicit `# @update_once body` / `# @update_ff body` markers + two structured tables |
| Mi1 | Minor | INVALID | Yes — `configration` does not exist (grep: 0 matches); §2.4 has no `CFUConfiguration` | No | Stale draft reference |
| Mi2 | Minor | INVALID | Yes — `Notify IQ/LSQ` does not exist (grep: 0 matches); §1.2 line 66 explicitly says "NOT directly to the IQ" | No | Stale draft reference |
| Mi3 | Minor | INVALID | Yes — §3.6 line 520, §1.7 line 147, §3.5 line 501 all use strict `>` | No | Matches gem5 `inst_queue.cc:1321–1322` semantics |
| Mi4 | Minor | PARTIALLY VALID | Mostly — §2.1 line 166/170, §6 line 732, §8 line 788 document 1 FU (AddressCalcFU) + LSQ handoff | Optional 1-line clarification in §6 Mem row | Review's "2 FUs MemAGU0/MemAGU1" claim is factually wrong; variable-latency memory-op completion routing is implicit in §1.3 line 90 but not cross-referenced in §6 |
| Mi5 | Minor | INVALID | Yes — `fu_ops_queue` does not exist (grep: 0 matches); `pending_compute[MaxWidth]` is defined in §2.8 line 295; tag protocol in §1.1 line 60 + §1.5 line 109 | No | Stale draft reference |

**Additional observation (not numbered):** Drain/switchout output interface — gem5 has `isDrained()` (`fu_pool.hh:202–203`) and `takeOverFrom()` (`fu_pool.hh:206`, empty). CL spec has the input `ic_drain` (§1.7 line 148) but no `fu_drained` output to IEW Control. **Optional minor addition** of a single `fu_drained` status bit; not required for round-3 closure.

---

## Recommended Actions

1. **Close the round-3 review as stale.** It evaluates the o3e_2 spec, not the round-2 spec. All 12 numbered issues are already resolved.
2. **Optional (low priority):** Apply the Mi4 one-line clarification to the §6 Mem cluster row (cross-reference §1.3 for variable-latency memory-op completion routing).
3. **Optional (low priority):** Add the `fu_drained` output status bit to §1.7/§1.8 for parity with gem5 `isDrained()`.
4. **If a substantive critique is still desired:** Re-run a fresh round-4 review against the actual 880-line round-2 spec; the reviewer should grep the spec text before claiming fields/helpers/comments are missing.

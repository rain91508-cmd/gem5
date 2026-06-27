# O3 Execute CL Spec — Round-2 Review Resolutions

> **Scope**: 7 execution-subsystem CL block specs (Scoreboard, FUPool, IQ, PhysRegFile, MemDepUnit, IEW, LSQ) + parent O3_Execution_Spec.
> **Inputs**: 7 round-2 review files (`docs/reviews/o3e_2/`), 7 sub-agent response files (`docs/reviews/o3e2_response/`), 10 user-arbitrated decisions (3 cross-block conflicts + 7 architectural decisions).
> **ADRs**: 0006–0009 in `docs/changes/o3_execute/adr/`.

## Resolved Decisions Summary

### Cross-block conflicts (sub-agent consensus, evidence-based)

| # | Conflict | Resolution | ADR | C++ evidence |
|---|----------|------------|-----|--------------|
| R2-C1 | FUPool pipelined FU completion ownership | FUPool retains per-FU completion counters for **non-pipelined only**; pipelined FUs use internal shift-register pipeline for completion (no counter state) | 0006 | `inst_queue.hh:185-213` (IQ owns FUCompletion events in gem5); parent spec §2.4 line 156 scopes counters to non-pipelined |
| R2-C2 | IQ regScoreboard initialization | Fix **parent spec** — IQ regScoreboard init to 0 (all busy). IQ spec is correct. The IQ relies on Rename's per-instruction `readySrcIdx` for initial readiness; its own shadow scoreboard only catches the Rename→IQ-insert race window | — | `inst_queue.cc:503-510` (init to false with explicit justification), `inst_queue.hh:527-533` (shadow scoreboard comment) |
| R2-C3 | fu_complete identifier (iq_idx vs seqnum) | FUPool→WriteBack (seqnum + result_data), WriteBack→IQ (seqnum for wakeDependents). Seqnum is the identifier; no iq_idx stored in FUPool. WriteBack CAMs its in-flight table (small); IQ reuses existing dependency-graph CAM | 0009 | `inst_queue.cc:1168` (wakeDependents uses seqnum) |

### User-arbitrated architectural decisions (grilling)

| # | Decision | Resolution | ADR |
|---|----------|------------|-----|
| D1 | FUPool owns Phase B compute | FUPool accepts operand data + opClass, executes via pyisa dispatch table (opClass → execute function), produces arrayed result data at N+opLatency. FUPool owns Phase B only (not A or C) | 0006 |
| D2 | IEW split | IEW becomes control plane: Dispatch + IQ (+MemDepUnit) + IEW Control. Datapath siblings: ReadOperand, FUPool, LSQ, WriteBack. Shared siblings: Scoreboard, PhysRegFile. All inside O3 Execution block | 0007 |
| D3 | Leftover IEW functionality | (7) Retry → IEW Control; (8) SC flow → split (WriteBack datapath + IEW Control control); (11) In-flight tracking → WriteBack | 0007 |
| D4 | IQ + FUPool structure | Separated per type — 5 clusters (Int, Float, Branch, Vector, Mem), each with own IQ + dedicated FUs. Cross-queue age arbiter for multi-issue. No claimed[] mask (clusters independent) | 0008 |
| D5 | pyisa dispatch mechanism | Dispatch table indexed by opClass → pyisa execute function pointer. Static table populated at construction | 0006 |
| D6 | Multi-dest result handling | Arrayed result interface: `fu_complete_result_data[MaxDestRegs]`, each with valid+data. Single-cycle writeback for all dests | 0006 |
| D7 | Block relocation | IQ, FUPool, LSQ become siblings (NOT IEW children). IEW = control plane only. Matches user direction: datapath out of IEW, LSQ out of IEW | 0007 |

---

## Round-2 Review Response Summary (7 blocks)

### Scoreboard — 3 valid fixes, 1 invalid

| Issue | Verdict | Fix |
|-------|---------|-----|
| Critical #1: pending_unset bypass | VALID | Extend pending_sq_set bypass to pending_unset (intra-rename-group RAW) |
| Major #2: s.reset undefined | INVALID | s.reset is standard PyMTL3 implicit reset signal in @update_ff |
| Major #3: FSM arrow incomplete | VALID | Round-1 fix missed `setReg(p)` arrow — still drawn as self-loop on ready(1) instead of busy→ready transition |
| Major #4: SMT note lost | VALID | Round-1 update claimed to add SMT note but it was lost during editing. Re-apply |

### FUPool — 2 valid, 1 cross-block conflict

| Issue | Verdict | Fix |
|-------|---------|-----|
| Critical C1: pipelined FU completion | VALID + CROSS-BLOCK | See R2-C1 resolution above. FUPool over-extended counter scope to pipelined FUs |
| Critical C2: squash_match undefined | VALID | Add squash_match(seqNum) method: returns True if FU's completionSeqNum is younger than input seqNum. Used for eager-free on full-pipeline-flush |

### IQ — 2 valid bugs, 2 cross-block conflicts

| Issue | Verdict | Fix |
|-------|---------|-----|
| Critical C2: ADR 0002 challenge | NOT-A-CONFLICT | Reviewer wanted doc clarification only; ADR 0002 (N+opLatency) stands |
| Critical C3: duplicate push to instsToExecute | VALID BUG | Gate the opLatency==1 fast-path push on `op_latency == 1` only; the multi-cycle path (via fu_complete) must NOT also push. Current spec pushes in both paths |
| Major C4: fu_complete iq_idx vs seqnum | CROSS-BLOCK | See R2-C3 resolution above |
| Major C6: regScoreboard init | CROSS-BLOCK | See R2-C2 resolution above |

### PhysRegFile — APPROVED WITH MINOR REVISIONS (8 issues)

All 8 issues are internal (no cross-block impact). Key fix: undefined `slot` variable in writeReg — replace with per-port `writeReg_<w>` methods to avoid positional-slot ambiguity.

### MemDepUnit — 2 valid, no cross-block

| Issue | Verdict | Fix |
|-------|---------|-----|
| Critical #1: squash doesn't clean instsToReplay | VALID | Add instsToReplay filtering to squash(): remove entries with seqNum > squash_sn |
| Major #4: atomic handling dead code | VALID | Remove is_atomic field and related logic (gem5 MemDepUnit does not special-case atomics) |

### IEW — 21 valid, 2 invalid, 1 important correction

| Issue | Verdict | Fix |
|-------|---------|-----|
| C1: rf_write only destRegs[0] | VALID | Iterate all destRegs in rf_write generation (matches Scoreboard loop). Superseded by D6 (arrayed result interface) |
| C2: atomics not marked setExecuted | VALID with CORRECTION | **Atomics must be REMOVED from the synchronous setExecuted path**. gem5 C++ (iew.cc:1197-1209) routes atomics via async LSQ writeback like loads, NOT via synchronous setExecuted/instToCommit. The reviewer's proposed fix (assert setExecuted for all non-SC stores AND atomics) is partially wrong |
| C3: setExecuted missing for non-mem | VALID | Add setExecuted() after successful completion for phased and fallback non-memory instructions |
| C4: wb_rob_update_set_can_commit | INVALID | ROB spec §3.3 lines 285-289: set_completed AUTOMATICALLY sets can_commit=1. Separate signal is redundant |
| C5: pre-exec fault includes atomics | VALID | Change condition to `not inst.isMemRef()` (excludes IsAtomic, IsStoreConditional) |
| C6: forwardOldRegs unconditional | VALID | Move forwardOldRegs into non-memory path only; LSQ handles internally for memory |
| C7: squashed insts need set_completed | INVALID | ROB squash walk (§3.5 lines 333-334) sets can_commit=1 for squashed entries |
| C8: replayMemInst vs rescheduleMemInst label | VALID | Fix label: Commit-triggered strictly-ordered replay uses replayMemInst, not rescheduleMemInst |
| V1-V3, V5: coverage gaps | VALID | Add missing signals: mdu_violation_valid, iq_to_exec pipeline register, post-execute wbNumInst reset, wbStatus note |
| V4: bc_serialize_after_active routing | VALID | Add to IQ interface or note IEW gates iq_issue_valid |
| N1-N4, H1-H2, X1-X4: minor | VALID | Various consistency, HW, and conciseness fixes |

### LSQ — REVIEW IS OBSOLETE

The round-2 LSQ review was performed against a **pre-round-1 draft** of the spec. The current LSQ spec (866 lines) has already incorporated all round-1 resolutions (ADRs 0001–0005). Sub-agent verified all 5 Critical issues against current spec text + gem5 C++ source:

| Issue | Verdict | Evidence |
|-------|---------|----------|
| C-01: violation timing | INVALID | Current spec does violation detection at store execute (§3.4 Stage C), matching `executeStore`→`checkViolations` at `lsq_unit.cc:735`. Quoted "cache access start" text doesn't exist |
| C-02: TSO stall | INVALID | Review fabricated `needsTSOCheck()` and `resumeWait` (grep → 0 matches). gem5's `stalled` flag is for partial-forwarding, NOT TSO |
| C-03: SQ dealloc | INVALID | Current spec models both `committed` (at send) and `completed` (at response), with head-pop only on completed — matching gem5 |
| C-04: post-sync | INVALID | `postSync` does not exist in gem5's o3 LSQ (grep → 0). Fabricated |
| C-05: snoop | INVALID | Review fabricated `lqSnoop()`/`sqSnoop()`. gem5's `checkSnoop` scans LQ only with block-address matching. CL spec §1.7 matches exactly |

Only V-12 (CAM associativity) and V-16 (partial-overlap latency) are partially valid as optional minor clarifications.

**Recommendation**: Mark round-2 LSQ review as OBSOLETE. No mandatory spec changes from LSQ review.

---

## Major Architectural Changes

### 1. FUPool Owns Phase B Compute (ADR 0006)

**Before**: FUPool is pure allocation + timing metadata. IEW calls `inst->execute()` in Phase B.

**After**: FUPool accepts operand data + opClass from ReadOperand, executes via pyisa dispatch table (opClass → execute function pointer), produces arrayed result data `result_data[MaxDestRegs]` at N+opLatency. FUPool owns Phase B only (Phase A stays in ReadOperand, Phase C stays in WriteBack).

**Interface changes**:
- FUPool gains: operand input ports (`fu_operand_data[MaxSrcRegs]`, `fu_op_class`, `fu_inst_seqnum`, `fu_dest_count`)
- FUPool gains: arrayed result output (`fu_complete_result_data[MaxDestRegs]`, `fu_complete_result_valid[MaxDestRegs]`)
- FUPool keeps: `fu_complete_valid` + `fu_complete_seqnum` (now accompanied by result data)
- FUPool keeps: completion counter (non-pipelined only, per R2-C1)
- FUPool adds: pyisa dispatch table (`dispatch_table[Num_OpClasses] → execute_func`)

### 2. IEW Split into Control Plane + Datapath Siblings (ADR 0007)

**Before**: IEW is a monolithic block containing dispatch, issue, execute, writeback, squash, drain, retry, SC, backward bus.

**After**: IEW becomes the control plane (instruction lifecycle + pipeline control). Datapath blocks are siblings.

**New hierarchy** (all inside O3 Execution block):
```
O3 Execution Block (parent)
├── IEW (control plane)
│   ├── Dispatch (new) — rename→IQ routing, skid buffer, dispatch FSM
│   ├── IQ (existing, restructured) — issue scheduling, dependency graph
│   │   └── MemDepUnit (existing, unchanged) — memory dependence prediction
│   └── IEW Control (new) — squash, drain, retry, SC control, backward bus
├── ReadOperand (new, datapath) — Phase A operand read, bypass, hand-off
├── FUPool (existing, major update, datapath) — Phase B compute
├── LSQ (existing, relocated, datapath) — Phase B2 memory access
├── WriteBack (new, datapath) — Phase C writeback, in-flight tracking
├── Scoreboard (existing, shared) — register readiness
└── PhysRegFile (existing, shared) — register storage
```

**Item placement**:
- (7) Memory replay/retry → IEW Control
- (8) SC flow → split: WriteBack (datapath: route SC result) + IEW Control (control: completion/fault)
- (11) In-flight tracking → WriteBack (sink; ReadOperand/FUPool/LSQ signal issued/executed; IEW Control queries)

### 3. Separated IQ + FU Clusters (ADR 0008)

**Before**: Unified IQ (single structure, per-op-class ready sub-queues) + unified FUPool (heterogeneous FUs, capability matrix).

**After**: 5 separated clusters, each with own IQ + dedicated FUs:

| Cluster | OpClasses | IQ | FUs |
|---------|-----------|----|----|
| Int | IntAlu, IntMult, IntDiv, IprAccess, system | IntIQ | IntALU, IntMult, IntDiv |
| Float | FloatAdd, FloatCmp, FloatMult, FloatDiv, FloatSqrt, FloatCvt | FloatIQ | FPMult, FPAdd, FPDiv |
| Branch | branch, jump, return, call, trap | BranchIQ | BranchFU |
| Vector | VecALU, VecMult, etc. | VectorIQ | VecALU, VecMult |
| Mem | MemRead, MemWrite (address calc only; access via LSQ) | MemIQ | AddressCalcFU |

**Multi-issue**: Cross-queue age arbiter selects globally-oldest across all 5 cluster IQs up to IssueWidth per cycle. Each cluster independently allocates its own FUs (no `claimed[]` mask needed — clusters are independent).

### 4. FUPool Completion Routing via WriteBack (ADR 0009)

**Before**: FUPool→IQ (fu_complete_valid + seqnum), IQ tracks in-flight.

**After**: FUPool→WriteBack (fu_complete_valid + seqnum + result_data[MaxDestRegs]), WriteBack CAMs its in-flight table for matching seqnum, writes result to PhysRegFile, then signals IQ (seqnum) to wake dependents.

**Benefits**: Single output port from FUPool. WriteBack's in-flight table is small (only in-flight instructions, ≤IssueWidth×maxLatency). IQ reuses existing dependency-graph CAM (already needed for wakeDependents).

---

## Per-Block Spec Changes

### New specs to write (4)

1. **Dispatch_Block_Spec.md** — rename→IQ routing, skid buffer, dispatch FSM. Extracted from IEW §3.1-3.2.
2. **ReadOperand_Block_Spec.md** — Phase A operand read from PhysRegFile, bypass handling, hand-off to FUPool/LSQ. New block (was part of IEW §3.4 Phase A).
3. **WriteBack_Block_Spec.md** — Phase C writeback to PhysRegFile, pending WB queue, in-flight tracking, SC result datapath, FUPool completion consumer. New block (was part of IEW §3.5).
4. **IEWControl_Block_Spec.md** — squash propagation, drain, memory retry coordination (ADR 0004), SC control, backward bus aggregation. New block (was part of IEW §3.6-3.8).

### Existing specs to update (7)

5. **IEW_Block_Spec.md** — REWRITE as parent overview for control plane. Captures overall data flows and control overview. No longer a leaf block. References Dispatch, IQ, IEW Control as children.
6. **FUPool_Block_Spec.md** — MAJOR UPDATE. Add Phase B compute (pyisa dispatch table, operand input ports, arrayed result output). Scope completion counters to non-pipelined only (R2-C1). Add squash_match method (C2). Restructure into 5 cluster FUPools (ADR 0008).
7. **IQ_Block_Spec.md** — MAJOR UPDATE. Restructure into 5 cluster IQs (ADR 0008). Add cross-queue age arbiter. Remove claimed[] mask. Fix duplicate push bug (C3, gate on op_latency==1). Update completion interface to receive from WriteBack (ADR 0009).
8. **LSQ_Block_Spec.md** — MINOR UPDATE. Relocate as sibling (not IEW child). Update interface to route results to WriteBack (not IEW). Apply V-12 (CAM associativity) and V-16 (partial-overlap latency) optional clarifications.
9. **Scoreboard_Block_Spec.md** — MINOR UPDATE. Apply 3 round-2 fixes (pending_unset bypass, FSM arrow, SMT note).
10. **PhysRegFile_Block_Spec.md** — MINOR UPDATE. Apply 8 minor revisions (per-port writeReg methods, etc.).
11. **MemDepUnit_Block_Spec.md** — MINOR UPDATE. Apply 2 round-2 fixes (squash instsToReplay filtering, remove is_atomic dead code).

### Parent spec to update (1)

12. **O3_Execution_Spec.md** — UPDATE. Fix §2.1 line 133 (regScoreboard init to 0, R2-C2). Update block hierarchy diagram (new 4-block IEW split + datapath siblings + shared siblings). Update cross-block interface table (FUPool→WriteBack routing, ReadOperand→FUPool operand flow, etc.).

---

## Cross-Block Interface Changes

### New interfaces

| Interface | From → To | Description |
|-----------|-----------|-------------|
| `fu_operand_data[MaxSrcRegs]` | ReadOperand → FUPool | Operand source data for Phase B compute |
| `fu_op_class`, `fu_inst_seqnum`, `fu_dest_count` | ReadOperand → FUPool | Instruction metadata for compute dispatch |
| `fu_complete_result_data[MaxDestRegs]` | FUPool → WriteBack | Arrayed result data (valid+data per dest) |
| `fu_complete_seqnum` | FUPool → WriteBack | Seqnum for in-flight table CAM |
| `wb_wake_seqnum` | WriteBack → IQ | Seqnum for wakeDependents (replaces direct fu_complete→IQ) |
| `ro_inst_issued` | ReadOperand → WriteBack | Signal instruction entered in-flight table |
| `ro_inst_executed` | FUPool/LSQ → WriteBack | Signal instruction's executed flag (for filter) |
| `ic_squash`, `ic_drain`, `ic_retry` | IEW Control → all blocks | Control signals broadcast to all sub-blocks |
| `ic_sc_complete`, `ic_sc_fault` | IEW Control ↔ WriteBack | SC completion/fault coordination |
| `ic_backward_bus` | IEW Control → Rename | Aggregated free-entry counts from IQ/LSQ |

### Modified interfaces

| Interface | Change |
|-----------|--------|
| `fu_complete_valid` | Now goes to WriteBack (not IQ); carries result_data[MaxDestRegs] |
| `iq_issue_req` | Now goes to ReadOperand (not IEW execute); carries instruction + fu_idx |
| `lsq_execute_resp` | Now goes to WriteBack (not IEW); carries result data + seqnum |
| `rf_write` | Now from WriteBack (not IEW); same PhysRegFile write port |
| `sb_setReg` | Now from WriteBack (not IEW); same Scoreboard setReg call |
| `wb_rob_update` | Now from WriteBack (not IEW); same ROB update signals |

### Removed interfaces

| Interface | Block | Reason |
|-----------|-------|--------|
| `claimed[NumFUs]` mask | FUPool | Replaced by separated clusters (ADR 0008); clusters are independent |
| `fu_complete → IQ` direct | FUPool → IQ | Replaced by FUPool→WriteBack→IQ routing (ADR 0009) |

---

## Verification Evidence

All validity claims were verified against gem5 C++ source by sub-agents. Key evidence:

| Claim | C++ evidence |
|-------|--------------|
| IQ regScoreboard init to 0 (all busy) | `inst_queue.cc:503-510` (init to false with explicit justification comment) |
| IQ regScoreboard is IQ's own cache, not main Scoreboard mirror | `inst_queue.hh:527-533` ("a secondary scoreboard... should pretty much mirror the scoreboard that exists in the rename map") |
| IQ uses readySrcIdx from Rename for initial readiness | `inst_queue.cc:1466-1494` (addToDependents checks readySrcIdx, then IQ's own regScoreboard for race window) |
| gem5 has NO per-FU completion state (IQ owns all via FUCompletion events) | `inst_queue.hh:185-213` (FUCompletion event class), `inst_queue.cc:962-963` (scheduled at issue + opLatency - 1) |
| Atomics complete via async LSQ writeback like loads | `iew.cc:1197-1209` (isAtomic branch → executeLoad, no setExecuted/instToCommit at IEW level) |
| ROB set_completed auto-sets can_commit | ROB spec §3.3 lines 285-289 (verified by IEW sub-agent) |
| ROB squash walk handles squashed entries | ROB spec §3.5 lines 333-334 (sets can_commit=1 for squashed entries) |
| LSQ round-2 review is stale (pre-round-1 draft) | Current LSQ spec (866 lines) already has ADRs 0001-0005; review's quoted text doesn't exist in current spec |
| gem5 checkSnoop scans LQ only with block-address | `lsq_unit.cc:443-523` (checkSnoop), `:463,489` (block-address matching) |
| postSync does not exist in gem5 o3 LSQ | grep → 0 matches in lsq.hh, lsq.cc, lsq_unit.hh, lsq_unit.cc |
| needsTSOCheck does not exist in gem5 | grep → 0 matches; `stalled` flag is for partial-forwarding (`lsq_unit.hh:499-502`) |

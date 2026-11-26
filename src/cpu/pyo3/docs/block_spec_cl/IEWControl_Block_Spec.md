# IEW Control Block — Block Specification

> **Parent spec:** [IEW_Block_Spec.md](IEW_Block_Spec.md) (control-plane parent, per ADR 0007)
> **Top spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md); [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs (inside IEW control plane):** [Dispatch_Block_Spec.md](Dispatch_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md)
> **Peer specs (datapath + shared, siblings of IEW inside O3 Execution):** [ReadOperand_Block_Spec.md](ReadOperand_Block_Spec.md), [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (supersedes ~~[LSQ_Block_Spec.md](LSQ_Block_Spec.md)~~ — ADR 0043 LSQv2 cutover), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md), [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md)
> **Upstream peer:** [Commit_Block_Spec.md](Commit_Block_Spec.md), [Rename_Block_Spec.md](Rename_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md)
> **ADRs:** [0004 — Unified Memory Retry](../changes/o3_execute/adr/0004-unified-memory-retry.md), [0007 — IEW Control/Datapath Split](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), [0003 — Sticky+ack Violation](../changes/o3_execute/adr/0003-sticky-ack-violation.md); round-3 also references ADRs 0006 (FUPool completion routing) and 0009 (FUPool completion via WriteBack)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (control logic extracted from the former monolithic IEW); `src/cpu/o3/lsq_unit.hh`, `lsq_unit.cc`, `lsq.cc`, `inst_queue.cc` (violation/cacheUnblocked/squash sources)
> **Round-3 review resolutions:** [IEWControl_Review_Response.md](../reviews/o3e3_response/IEWControl_Review_Response.md), [0003-o3-execute-round3-resolutions.md](../changes/o3_execute/0003-o3-execute-round3-resolutions.md)

---

> **DEPRECATED by ADR o3_execute 0032 (2026-07-23).** IEWControl is merged into IEWCL. This spec is retained only for historical reference. Do NOT use as a design reference for new code — see IEW_Block_Spec.md and ADR 0032 instead.

---

IEW Control is the **control-plane** block inside IEW (sibling of Dispatch and IQ, per ADR 0007). It owns the pipeline-control logic that was previously scattered across the monolithic IEW: squash origination and propagation, drain coordination, the unified memory retry mechanism (ADR 0004), store-conditional (SC) completion/fault control, strictly-ordered replay, non-speculative scheduling forwarding, and the backward control-bus aggregation to Rename/Fetch.

IEW Control is a **control-only** block. It performs **no datapath operations**: it does not write the PhysRegFile, does not set Scoreboard bits, does not allocate FUs, and does not compute results. All datapath activity lives in the sibling datapath blocks (ReadOperand, FUPool, LSQ, WriteBack). IEW Control reads status from those siblings, resolves control decisions (priority, retry re-entry point, drain readiness), and broadcasts control signals (`ic_squash`, `ic_drain`, `ic_retry`) plus the aggregated backward bus.

---

## 1. Interfaces and Signals

IEW Control is a hub of control wires. It produces the `iew_to_commit` squash bundle (was IEW §1.2), consumes Commit's backward-bus squash/drain/trigger signals, broadcasts control to all IEW sub-blocks, coordinates SC completion/fault with WriteBack, queries WriteBack/FUPool/LSQ for drain and mispredict/violation status, forwards non-speculative triggers to the IQ, and aggregates the IQ/LSQ free-entry/occupancy backward bus to Rename/Fetch.

### 1.1 IEW Control → Commit: `iew_to_commit` (Registered, `iewToCommitDelay = 1` cycle)

Carries **squash/redirect signals only**. Produced by IEW Control's squash origination logic (§3.1) and squash priority resolution (§3.2). This is the same bundle formerly driven by monolithic IEW §1.2; ownership moves to IEW Control.

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | Squash request flag (per thread) |
| `ic_squash_is_mispredict[MaxThreads]` | MaxThreads | 1 = branch mispredict; 0 = memory ordering violation |
| `ic_mispredict_inst[MaxThreads]` | BranchInfoWidth | Mispredicted branch info (seqNum, tid, pc, branchType, predictedTarget, branchTaken). Valid only when `ic_squash_is_mispredict = 1` |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | Squash boundary seqNum — **diagnostic/checker only since ADR 0042**: the functional boundary key is the SRE cancel test (the request's `ic_squash_sre_id` + the indexed SRE `state`/`boundary_pos` lookup at Commit §3.7), with `ic_squash_rob_idx` supplying the instruction position. This value is retained for the raising checker and for traces. |
| `ic_next_pc[MaxThreads]` | PCStateWidth | Redirect target (correct PC for Fetch). Mispredict: `advancePC(inst.pcState)`; violation: violator load's PC (no advance) |
| `ic_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (valid when `ic_squash_is_mispredict = 1`) |
| `ic_include_squash_inst[MaxThreads]` | MaxThreads | Include the squash-causing instruction (true for memory violations, false for branch mispredicts) |

> **Update (ADR-0057, landed 2026-11-26):** the bundle above is superseded in form. `iew_to_commit` is ONE registered message carrying **per-source dedicated slots**: `ic_resolve[tid]` lanes of width `IssueWidth_Branch` (= 2), `ic_squash_branch[tid]`, and `ic_squash_lsq[tid]` (the LSQ slot carries a kind field: `violation` | `breaker` — the breaker value reserves the ADR-0043 §20 LSQv2 breaker). Slots are valid-until-consumed. There is no IEW-side arbitration attaching a resolve to whatever message leaves, and no first-tid-wins behavior; each slot is filled from its own source only. The branch-squash slot's identity carries the include = False semantics and the LSQ slot's the include = True semantics, so no include flag rides the message. At emit, the branch-squash slot is joined to the resolve lane with the same `rob_idx`: a mispredict lane's resolve is embedded in the slot as `IEWCommitBranchSquash.companion` (a copy — the lane copy is still sent; no matching lane → no companion, and nothing is synthesized). The pre-ADR-0057 columns above are retained as the historical record, consistent with this file's deprecated status.

### 1.2 Commit → IEW Control (Registered, `commitToIEWDelay` cycles)

Consumed by IEW Control's squash consumption (§3.3), strictly-ordered replay (§3.7), and non-speculative forwarding (§3.8). These are the same Commit-originated backward-bus signals formerly consumed by monolithic IEW §1.6; IEW Control is now the consumer inside IEW.

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `bc_iew_squash[MaxThreads]` | MaxThreads | Registered (`commitToIEWDelay`) | Squash request for IEW (one-shot pulse) |
| `bc_iew_squash_seqnum[MaxThreads]` | SeqNumWidth | Registered (`commitToIEWDelay`) | Squash boundary seqNum (Commit's `doneSeqNum`). Younger instructions (seqNum > this) are invalidated by IQ/LSQ/FUPool. Carried alongside `bc_iew_squash`; valid when `bc_iew_squash[tid]` is asserted. Matches gem5 `fromCommit->commitInfo[tid].doneSeqNum` (`iew.cc:446`) |
| `bc_iew_rob_squashing[MaxThreads]` | MaxThreads | Registered (held during ROB walk) | ROB is in squash mode — forces Dispatch into `Squashing`. Does NOT gate Execute/Writeback datapath |
| `bc_non_spec_seqnum[MaxThreads]` | SeqNumWidth | Registered (1-cycle pulse) | Non-speculative scheduling trigger (one-shot; forwarded to IQ, see §3.8) |
| `bc_strictly_ordered_load[MaxThreads]` | StrictOrderedLoadWidth | Registered (1-cycle pulse) | Strictly-ordered load to replay (one-shot; drives §3.7 `replayMemInst`) |
| `bc_strictly_ordered[MaxThreads]` | MaxThreads | Registered (1-cycle pulse) | Strictly-ordered flag — gates the unified-retry `reschedule` path (`iew.cc:1505`). Distinct from `bc_strictly_ordered_load` (which carries the load to replay); this flag enables the replay |

> **Serialize-after handling:** `bc_serialize_after_active` is a direct Commit→IQ signal (matching gem5, where the IQ consumes `serializeAfter` directly for not-ready gating, `iew.cc:1502-1512`). IEW Control does not intermediate — serialize-after is an IQ-internal scheduling concern, not routed through IEW Control.

### 1.3 IEW Control → all blocks: `ic_*` broadcast (Combinational, control cycle)

Broadcast control signals fan out to every IEW sub-block (Dispatch, IQ, FUPool, LSQ, ReadOperand, WriteBack) and to the shared siblings as required. These are the new cross-block control signals introduced by ADR 0007 (round-2 §"Cross-Block Interface Changes").

| Signal | Width | Timing | Consumers | Description |
|--------|-------|--------|-----------|-------------|
| `ic_squash[MaxThreads]` | MaxThreads | Combinational (broadcast) | IQ, FUPool, LSQ, ReadOperand, WriteBack | Squash-in-progress broadcast. Drives per-block squash: IQ invalidates younger entries, LSQ invalidates younger entries (committed stores survive), FUPool eager-frees in-flight FUs younger than seqNum, WriteBack filters squashed in-flight entries. Carries `ic_squash_seqnum` (§3.3 broadcast seqnum, from `bc_iew_squash_seqnum` per §3.3 for Commit-originated, or from `pending_ic_squash.seqnum` per §1.1 for IEW-originated) as the boundary. **Note:** Dispatch consumes `bc_iew_squash` directly for its time-critical skid-buffer clear + FSM `Squashing` transition (see Dispatch §1.5) — it does NOT consume `ic_squash` for skid clear (preserves gem5 dispatch timing, `iew.cc:727-738`). `ic_squash` may still be used by Dispatch for sub-block synchronization |
| `ic_drain[MaxThreads]` | MaxThreads | Registered (1-cycle delay, broadcast) | Dispatch, IQ, FUPool, LSQ, ReadOperand, WriteBack | Drain-in-progress broadcast. Buffered in `pending_ic_drain` (§2.5) and committed at `@update_ff`. Gates new issue/dispatch; coordinates the drained-ready query (§3.4). Note: the CPU-driven `stalls_drain[tid]` trigger (§1.8) is combinational same-cycle, but the `ic_drain` broadcast to sub-blocks is registered |
| `ic_retry` | RetryCmdWidth | Registered (1-cycle delay, routed) | IQ (`scheduleReadyInsts`), LSQ (`load_retry`/`load_block`), or datapath re-entry | Unified retry command (ADR 0004). Encodes `{failure_type, inst, tid}` (§2.2) and the selected re-entry point (§3.5). Buffered in `pending_ic_retry` (§2.5) and committed at `@update_ff`; routed — not a fan-out: exactly one consumer per retry event. All 5 failure types re-issue on a later cycle (matches gem5's `rescheduleMemInst`/`replayMemInst`/`retryMemInst`/`blockMemInst`/`deferMemInst`, none of which re-enter same-cycle) |

### 1.4 IEW Control ↔ WriteBack: SC coordination (Combinational, control cycle)

Per ADR 0007 item 8, the SC flow is split: WriteBack owns the SC **datapath** (routes SC result data, performs the LL/SC reservation check via `handleLockedWrite`), and IEW Control owns the SC **control** (completion/fault coordination, SC retry on failure). These signals carry SC completion/fault events from WriteBack to IEW Control and the retry ack back.

| Signal | Direction | Width | Description |
|--------|-----------|-------|-------------|
| `ic_sc_complete` | WriteBack → IEW Control | 1 + SeqNumWidth + 1 | SC completion event: `{valid, seqNum, succeeded}`. `succeeded=1` → reservation held, normal store writeback proceeds in WriteBack; `succeeded=0` → SC failure, WriteBack schedules the 1-cycle `WritebackEvent` to complete the SC with failure result (`lsq_unit.cc:905`), and signals IEW Control to drive an SC retry |
| `ic_sc_fault` | WriteBack → IEW Control | 1 + SeqNumWidth + FaultWidth | SC fault event: `{valid, seqNum, fault}`. SC encountered a fault during store writeback; IEW Control records the fault for the in-flight SC and ensures the faulting SC reaches commit (no retry) |
| `ic_sc_retry_ack` | IEW Control → WriteBack | 1 + SeqNumWidth | Retry acknowledgment: IEW Control has routed the failed SC through the unified retry mechanism (`replay` failure type, §3.5/§3.6); WriteBack may retire the in-flight SC tracking entry for the failed attempt |

> **Naming inconsistency (round-3 C3, deferred rename):** `ic_sc_complete` and `ic_sc_fault` use the `ic_` prefix (which elsewhere denotes IEW-Control-driven signals) but are in fact **WriteBack → IEW Control** events — the SC completion/fault originates in WriteBack's LL/SC reservation check (`handleLockedWrite`), not in IEW Control. The direction shown above is authoritative (resolved in round 3 per `0003-o3-execute-round3-resolutions.md` §CB IEWControl C3). Renaming to `wb_sc_complete`/`wb_sc_fault` is deferred to avoid churn; the WriteBack spec must align its direction to match (WriteBack produces these as CallerIfcCL outputs to IEW Control).

### 1.5 WriteBack / FUPool / LSQ → IEW Control: status queries (Combinational)

IEW Control consumes mispredict/violation detection and drain-status from the datapath siblings. These are read-only status inputs that feed squash origination (§3.1), drain coordination (§3.4), and unified retry (§3.5).

| Signal | Source | Width | Description |
|--------|--------|-------|-------------|
| `wb_mispredict_valid[MaxThreads]` | WriteBack | MaxThreads | A branch resolution arrived this cycle with a mispredict. WriteBack aggregates FUPool completions (ADR 0009) and forwards the mispredict event to IEW Control for squash origination. (Round-3 C2: WriteBack §1.9 must expose these as CallerIfcCL outputs to IEW Control — ADRs 0006/0007/0009 deliberate adaptation.) |
| `wb_mispredict_inst[MaxThreads]` | WriteBack | BranchInfoWidth | Mispredicted branch info (seqNum, tid, pc, branchType, predictedTarget, branchTaken). Valid when `wb_mispredict_valid` |
| `wb_branch_taken[MaxThreads]` | WriteBack | MaxThreads | Actual branch direction (valid when `wb_mispredict_valid`) |
| `lsq_violation_valid[MaxThreads]` | LSQ | MaxThreads | Memory ordering violation detected (**sticky until `violation_ack`**, ADR 0003). Per-thread. Held by LSQ until IEW Control asserts the ack. Replaces the round-2 `lsq_store_violation` (round-3 C1) |
| `lsq_violation_store_seqnum[MaxThreads]` | LSQ | SeqNumWidth | Violator **store** seqNum — the older store whose address matched (for StoreSet SSIT training — ~~+ MemDepUnit~~; training is LSQ-internal per ADR 0017/0043, [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md)). Valid while `lsq_violation_valid[tid]` is sticky. Matches LSQ `state_violator_store_seq` (LSQ §2.3) |
| `lsq_violation_store_pc[MaxThreads]` | LSQ | PCStateWidth | Violator store PC (for SSIT training — ~~in MemDepUnit~~; LSQ-internal per ADR 0017/0043). Matches LSQ `state_violator_store_pc` |
| `lsq_violation_load_seqnum[MaxThreads]` | LSQ | SeqNumWidth | Victim **load** seqNum — the younger load that executed early. This is the **squash boundary** (younger instructions are invalidated relative to this seqNum; see §3.1/§3.2 + round-3 CR1). Matches LSQ `state_violator_load_seq` |
| `lsq_violation_load_pc[MaxThreads]` | LSQ | PCStateWidth | Victim load PC (for LFST training — ~~in MemDepUnit~~; LSQ-internal per ADR 0017/0043 — AND for fetch redirect `ic_next_pc` — no advance). Matches LSQ `state_violator_load_pc` |
| `violation_ack[MaxThreads]` | IEW Control → LSQ | MaxThreads | Per-thread ack. Asserted as a **one-cycle combinational pulse** in the same `@update_once` cycle IEW Control consumes the violation (ADR 0003, §4.5). LSQ clears the sticky violation (`lsq_violation_valid[tid]` and payload fields) on receipt in `@update_ff` of the next cycle |
| `wb_inflight_count` | WriteBack | log2(MaxInFlight+1) | In-flight instruction count (issued-but-not-completed). Queried by IEW Control for drain readiness (§3.4) |
| `wb_drain_complete` | WriteBack | 1 | No in-flight instructions in WriteBack's table (drain-side assertion of `wb_inflight_count == 0`) |
| `fu_busy_count` | FUPool | log2(NumFUs+1) | Busy FU count. Queried by IEW Control for drain readiness (§3.4) |
| `fu_any_busy` | FUPool | 1 | Any FU busy (drain-side OR of `fu_busy_count > 0`) |
| `lsq_stores_inflight` | LSQ | 1 | LSQ has in-flight stores (sent to D-cache, awaiting response). Queried by IEW Control for drain readiness (§3.4) |
| `lsq_has_stores_to_wb[MaxThreads]` | LSQ | MaxThreads | LSQ has stores pending D-cache writeback (`state_storesToWB[tid] > 0`, LSQ §1.4). Consumed by IEW Active/Idle computation (§3.10) and forwarded to Commit as `iew_has_stores_to_wb` (§1.7b). Round-3 C9: this is LSQ → Commit direct, NOT through WriteBack (store writeback datapath bypasses WriteBack per gem5 `iew.cc:593-618`) |
| `cache_unblocked` | LSQ | 1 | One-cycle pulse when D-Cache transitions blocked→unblocked (LSQ §1.4). **Source is LSQ** (LSQ detects D-Cache unblock and signals IEW Control, `lsq.cc:226`/`lsq.cc:423`), NOT the D-Cache directly (round-3 CR2). Triggers release of `block`-type retry holds and forwards to IQ `cacheUnblocked()` (§3.5) |
| `squash_complete[MaxThreads]` | LSQ | MaxThreads | One-cycle pulse when the LSQ's multi-cycle squash walk finishes (LSQ §1.4, §3.8). IEW Control forwards/gates this to the IQ to resume issue after a pipelined squash (round-3 C6) |
| `iq_deferred_mem_valid` / `iq_blocked_mem_valid` | IQ | 1 / 1 | IQ has a deferred/blocked memory instruction ready for re-entry — feeds the unified retry mechanism (§3.5) |

### 1.5b Dispatch → IEW Control: drain-status queries (Combinational)

IEW Control reads Dispatch's skid-buffer empty and FSM state for drain readiness (§3.4). These were IEW-internal in gem5's monolithic `isDrained()` (`iew.cc:368-396`); the CL split (ADR 0007) requires explicit Dispatch→IEW Control status wires (round-3 C8).

| Signal | Source | Width | Description |
|--------|--------|-------|-------------|
| `dispatch_skid_empty[MaxThreads]` | Dispatch | MaxThreads | Per-thread skid buffer empty (`skidBuffer[tid].empty()`). Consumed by IEW Control drain readiness (§3.4) |
| `dispatch_status[MaxThreads]` | Dispatch | 3-bit enum × MaxThreads | Per-thread dispatch FSM state (`Running`/`Blocked`/`Unblocking`/`Squashing`/`Idle`, Dispatch §6). Consumed by IEW Control drain readiness (§3.4): drain requires `dispatchStatus[tid] in {Idle, Blocked}` |

### 1.6 IEW Control → IQ: non-speculative scheduling forward (Combinational)

Forwards Commit's `bc_non_spec_seqnum` (§1.2) to the IQ as the non-speculative release trigger. This is the same forwarding formerly performed by monolithic IEW §1.7; ownership moves to IEW Control.

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_non_spec_seqnum` | SeqNumWidth | Non-speculative scheduling trigger (forwarded from `bc_non_spec_seqnum[tid]` for the active thread) |
| `iq_non_spec_thread` | ThreadIdWidth | Per-thread target for the non-speculative release. Resolves the scalar/per-thread inconsistency: `bc_non_spec_seqnum[MaxThreads]` is per-thread (§1.2), so the IQ must know which thread the release targets |

### 1.6b IEW Control → IQ: violation forwarding for StoreSet training (Combinational)

> **SUPERSEDED (ADR 0043, LSQv2 cutover; was: the IQ→MemDepUnit StoreSet training path).** StoreSet training is **LSQ-internal** — the violation trains the StoreSet predictor directly inside the LSQ (ADR 0017: no IQ/MDU hop; predictor home: [LSQv2_StoreSetCL_SubBlock_Spec.md](LSQv2_StoreSetCL_SubBlock_Spec.md)). The `ic_violation_*` forward below is retained as the pre-ADR-0020/0043 record.

IEW Control forwards the violation payload (store + load info) to the IQ so the IQ's MemDepUnit can train the StoreSet predictor (SSIT + LFST). This replaces gem5's direct `instQueue.violation(inst, violator)` call (`iew.cc:1334`) — round-3 C1.

| Signal | Width | Description |
|--------|-------|-------------|
| `ic_violation_valid[MaxThreads]` | MaxThreads | Violation event forwarded to IQ (one-cycle combinational pulse, same cycle as `violation_ack[tid]`) |
| `ic_violation_store_seqnum[MaxThreads]` | SeqNumWidth | Store seqNum (from `lsq_violation_store_seqnum`) — SSIT training |
| `ic_violation_store_pc[MaxThreads]` | PCStateWidth | Store PC (from `lsq_violation_store_pc`) — SSIT training |
| `ic_violation_load_seqnum[MaxThreads]` | SeqNumWidth | Load seqNum (from `lsq_violation_load_seqnum`) — LFST training |
| `ic_violation_load_pc[MaxThreads]` | PCStateWidth | Load PC (from `lsq_violation_load_pc`) — LFST training |
| `ic_violation_thread` | ThreadIdWidth | Thread ID (resolves per-thread array into a scalar call to `iq.violation(store, load)`) |

> The IQ's `violation(store: DynInst, load: DynInst)` CalleeIfcCL (IQ §3.6) is driven by these fields. IEW Control reconstructs the (store, load) pair from the explicit fields — no DynInst storage in IEW Control (control-only block, §1/§8). This closes round-3 H1: IEW Control performs NO CAM lookup by seqnum to obtain the PC; the PC is an explicit payload field from LSQ (per the CL-split control/datapath separation, ADR 0007).

### 1.7 IEW Control → Rename / Fetch: backward bus aggregation (Combinational)

IEW Control aggregates free-entry counts and occupancy from IQ and LSQ and produces the backward-bus signals consumed by Rename (structural-hazard checks) and Fetch (SMT count policies). These are the same signals formerly self-generated by monolithic IEW §1.6; ownership of the **aggregation** moves to IEW Control (IQ and LSQ remain the raw-count producers).

| Signal | Width | Source of raw count | Description |
|--------|-------|---------------------|-------------|
| `bc_free_iq_entries[MaxThreads]` | log2(IQSize+1) | IQ (`iq_free_entries`) | Free IQ entries (Rename structural-hazard check) |
| `bc_free_lq_entries[MaxThreads]` | log2(LQSize+1) | LSQ (`lsq_free_lq_entries`) | Free LQ entries |
| `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | LSQ (`lsq_free_sq_entries`) | Free SQ entries |
| `bc_iq_count[MaxThreads]` | log2(IQSize+1) | IQ | IQ occupancy (Fetch SMT `IQCount` policy) |
| `bc_ldstq_count[MaxThreads]` | log2(LSQSize+1) | LSQ | LSQ occupancy (Fetch SMT `LSQCount` policy) |
| `bc_used_iq[MaxThreads]` | MaxThreads | IQ | IQ was used this cycle — Rename re-reads `bc_free_iq_entries` to avoid stale counts (`comm.hh:159`, `iew.cc:1521`) |
| `bc_used_lsq[MaxThreads]` | MaxThreads | LSQ | LSQ was used this cycle — Rename re-reads `bc_free_lq/sq_entries` to avoid stale counts (`comm.hh:160`, `iew.cc:1524`) |

> **Aggregation, not ownership:** IEW Control wires IQ/LSQ raw counts through to the backward bus. The `bc_used_iq` / `bc_used_lsq` "dirty" flags and the `updatedQueues` / `updateLSQNextCycle` gating (§2.3) are IEW Control's own coordination state, ensuring Rename/Fetch never read a stale count after a same-cycle IQ/LSQ mutation.

### 1.7b IEW Control → Commit: dedicated pass-through wires (Combinational)

Per round-3 C9 / IEW review Issue 1.1: gem5 exposes `iewStage->hasStoresToWB(tid)` as a **method call** from Commit onto the IEW stage (`iew.hh:225-228`, `commit.cc:887,1133,1189`) — NOT part of the `toCommit` TimeBuffer. The CL adaptation models this method call as a dedicated point-to-point wire. IEW Control is a pure pass-through (no logic); the source is LSQ (`lsq_has_stores_to_wb`, §1.5). **This is LSQ → Commit direct, NOT through WriteBack** — the store writeback datapath bypasses WriteBack per gem5 `iew.cc:593-618`.

| Signal | Width | Source | Description |
|--------|-------|--------|-------------|
| `iew_has_stores_to_wb[MaxThreads]` | MaxThreads | LSQ (`lsq_has_stores_to_wb`) | IEW/LSQ has stores pending D-cache writeback. Dedicated point-to-point wire to Commit (NOT part of `iew_to_commit` bundle, §1.1). IEW Control pass-through (no logic) |

### 1.8 CPU → IEW Control: drain trigger (Combinational, same-cycle wire)

| Signal | Width | Timing | Description |
|--------|-------|--------|-------------|
| `stalls_drain[tid]` | MaxThreads | Combinational (same-cycle wire, bypasses pipeline register) | CPU-driven drain request. IEW Control broadcasts `ic_drain` (§1.3) and coordinates drain readiness (§3.4) |

---

## 2. Internal Data Structures

IEW Control is a control block; its internal state is small and consists of squash-direction guards, the unified retry state, cross-phase tick flags, the IEW overall status, and pending squash-signal buffers.

### 2.1 `fetchRedirect[tid]` — one-squash-per-thread-per-cycle guard

| Variable | Type | Description |
|----------|------|-------------|
| `fetchRedirect[MaxThreads]` | `Bits1` array | Squash-already-pending-this-cycle flag. Cleared at the start of Execute-phase processing each cycle (was IEW §2.4/§3.4 `executeInsts()` clear). Only one squash direction per thread per cycle is emitted on `iew_to_commit`; an older-seqNum squash may override the in-flight one per §3.2 before the cycle closes |

> **Clearing point:** `fetchRedirect[tid]` is cleared at the start of the Execute-phase control pass each cycle (matching gem5 `iew.cc:1144`, formerly `executeInsts()`). It is NOT cleared in `@update_ff` Phase 1 preparation — see §4.3 and §8.

### 2.2 Unified retry state (ADR 0004)

Per failed memory instruction. The 5-path distinction in gem5 C++ (`iew.hh:178-190`: `rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`, `cacheUnblocked`) is collapsed into one retry state with a failure-type field that selects the re-entry point.

| Field | Width | Description |
|-------|-------|-------------|
| `failure_type` | 3-bit enum | `reschedule` \| `replay` \| `retry` \| `block` \| `defer` |
| `inst` | DynInstWidth | The failed instruction (re-execution payload: seqNum, tid, pc, op_class, phys src/dest regs, category, flags) |
| `tid` | ThreadIdWidth | Thread |

> One retry entry is live per in-flight retry event. The entry is consumed (cleared) in the same cycle the selected re-entry point is invoked (§3.5). There is no persistent retry queue — retry is a next-cycle re-issue, not a buffered hold.

### 2.3 Cross-phase tick state

| Variable | Set True | Set False | Purpose |
|----------|----------|-----------|---------|
| `updatedQueues` | Dispatch/issue/execute activity observed from sub-blocks | Start of next `tick()` | Gates the free-entry broadcast to Rename/Fetch (§3.9) — deasserts the broadcast when no queue mutated this cycle |
| `updateLSQNextCycle` | `commitStores()`/`commitLoads()` processed a `doneSeqNum` (signaled by Commit/LSQ) | After free-entry broadcast | Forces LSQ free-entry broadcast the cycle after a commit changes LSQ occupancy (prevents stale counts) |

### 2.4 IEW overall status

| Variable | Type | Description |
|----------|------|-------------|
| `iewStatus` | 1-bit enum | `Active` \| `Idle` (was IEW §6.3). `Active` when any thread has ready IQ instructions, stores pending writeback, or is unblocking; `Idle` when no internal activity across all threads (CPU may deschedule). Transition logic in §3.10 |

### 2.5 Pending squash-signal buffers (Layer 1 → Layer 5)

The `iew_to_commit` squash bundle (§1.1) is buffered into `pending_*` slots during the control `@update_once` pass and committed to the registered output at the clock edge.

| Variable | Type | Written by | Read by | Description |
|----------|------|-----------|---------|-------------|
| `pending_ic_squash[MaxThreads]` | combinational wire — `{valid: 1, is_mispredict: 1, inst: BranchInfoWidth, seqnum: SeqNumWidth, next_pc: PCStateWidth, branch_taken: 1, include_inst: 1}` | Squash origination + priority resolution (`@update_once`, Layer 1) | `@update_ff` (Layer 5) | Per-thread squash bundle buffered for the registered `iew_to_commit` output |
| `pending_ic_drain[MaxThreads]` | combinational wire — `{valid: 1}` | Drain coordination (`@update_once`, Layer 1) | `@update_ff` (Layer 5) | Per-thread drain broadcast buffered for `ic_drain` |
| `pending_ic_retry` | combinational wire — `{failure_type: 3, inst: DynInstWidth, tid: ThreadIdWidth}` | Unified retry dispatch (`@update_once`, Layer 1) | `@update_ff` (Layer 5) | Retry command buffered for the routed `ic_retry` output |

> The last consumer clears each slot: `@update_ff` clears all `pending_*` after committing to the registered output.

---

## 3. Functionalities

### 3.1 Squash origination (branch mispredict from WriteBack, memory violation from LSQ)

IEW Control originates squashes by writing `iew_to_commit` (§1.1). Two origination paths feed the priority resolver (§3.2):

| Type | Trigger | Source signal | `ic_squash_is_mispredict` | `ic_include_squash_inst` | `ic_next_pc` |
|------|---------|---------------|---------------------------|--------------------------|--------------|
| Branch mispredict | `wb_mispredict_valid[tid]` from WriteBack (which aggregates FUPool Phase B branch completions per ADR 0009) | `wb_mispredict_inst`, `wb_branch_taken` | 1 | 0 | `advancePC(inst.pcState)` |
| Memory ordering violation | `lsq_violation_valid[tid]` from LSQ (sticky, ADR 0003) | `lsq_violation_load_seqnum[tid]` (squash boundary, round-3 CR1), `lsq_violation_load_pc[tid]` | 0 | 1 | victim load's PC (no advance) |

**Pseudo-code (combinational `@update_once`):**
```
detect_squash(tid):
    # Synchronous: branch mispredict from WriteBack
    if wb_mispredict_valid[tid] and not fetchRedirect[tid]:
        candidate = {is_mispredict: 1, inst: wb_mispredict_inst[tid],
                     next_pc: advancePC(wb_mispredict_inst[tid].pcState),
                     branch_taken: wb_branch_taken[tid], include_inst: 0,
                     seqnum: wb_mispredict_inst[tid].seqNum}
        issue_squash(candidate, tid)          # → §3.2 priority resolution

    # Asynchronous: memory ordering violation from LSQ (sticky)
    if lsq_violation_valid[tid]:
        # Round-3 C1/CR1/H1: explicit payload fields from LSQ (no CAM lookup);
        # squash boundary is the LOAD seqNum (younger), not the store seqNum.
        candidate = {is_mispredict: 0,
                     inst: <load info reconstructed from lsq_violation_load_seqnum[tid]
                            + lsq_violation_load_pc[tid]>,
                     next_pc: lsq_violation_load_pc[tid],   # no advance — victim load's PC
                     branch_taken: 0, include_inst: 1,
                     seqnum: lsq_violation_load_seqnum[tid]}   # squash boundary = LOAD seqNum (younger)
        issue_squash(candidate, tid)          # → §3.2 priority resolution
        violation_ack[tid] = 1                # per-thread ack (ADR 0003, §4.5)

        # Forward violation to IQ for StoreSet SSIT/LFST training (round-3 C1)
        ic_violation_valid[tid]        = 1
        ic_violation_store_seqnum[tid] = lsq_violation_store_seqnum[tid]
        ic_violation_store_pc[tid]     = lsq_violation_store_pc[tid]
        ic_violation_load_seqnum[tid]  = lsq_violation_load_seqnum[tid]
        ic_violation_load_pc[tid]      = lsq_violation_load_pc[tid]
        ic_violation_thread            = tid
```

> **No CAM in IEW Control (round-3 H1):** IEW Control is a control-only block (§1, §8). The violation payload carries the load PC explicitly (`lsq_violation_load_pc[tid]`, from LSQ §1.1/§2.3) — IEW Control does NOT perform a CAM lookup by seqnum to obtain the PC. This replaces gem5's DynInstPtr-based access (`getMemDepViolator()` returns a DynInstPtr with PC embedded, `lsq_unit.cc:416-422`) with explicit field passing, per the CL-split control/datapath separation (ADR 0007).
>
> **Squash boundary = LOAD seqNum (round-3 CR1):** gem5 `iew.cc:1337` calls `squashDueToMemOrder(violator, tid)` where `violator` is the LOAD (`memDepViolator = ld_inst`, `lsq_unit.cc:586`); `squashDueToMemOrder` sets `toCommit->squashedSeqNum[tid] = inst->seqNum` (`iew.cc:511`) — i.e., the squash boundary is the **load's** seqNum. Instructions with seqNum > load's seqNum are squashed; the load itself is included (`includeSquashInst = true`). The earlier `lsq_store_violator_seqnum` name was ambiguous; the renamed `lsq_violation_load_seqnum[tid]` makes the boundary unambiguous.

> **IEW Control does NOT clear destination registers in PhysRegFile or unset Scoreboard bits during squash** — that is Rename's responsibility via its squash recovery path. Squashed instructions reaching WriteBack are filtered out by WriteBack's writeback filter and do not update the Scoreboard or wake dependents.

### 3.2 Squash priority and `fetchRedirect` guard

When multiple squash causes fire in the same cycle for the same thread, IEW Control resolves to exactly one squash direction. The `fetchRedirect[tid]` guard ensures only one squash is emitted per thread per cycle (was IEW §2.4/§3.6).

**Priority (highest → lowest):**
1. **Memory ordering violation** (`is_mispredict = 0`)
2. **Branch mispredict** (`is_mispredict = 1`)
3. **Older-seqNum-wins** (within the same type, the instruction with the smaller seqNum wins — it squashes a larger window)

**Overwrite comparison (within the same cycle, before `fetchRedirect` is set):**

| Type | Overwrite comparison | Rationale |
|------|----------------------|-----------|
| Branch mispredict | `seqNum < squashedSeqNum` (strict) | Strictly-older branch wins — squashes a strictly larger window |
| Memory violation | `seqNum ≤ squashedSeqNum` (non-strict — wins ties) | Violator load at the same seqNum overrides a same-cycle branch (memory ordering takes precedence) |

**Pseudo-code (combinational `@update_once`):**
```
issue_squash(candidate, tid):
    if not fetchRedirect[tid]:
        # first squash this cycle for this thread — emit
        commit_squash(candidate, tid)
        fetchRedirect[tid] = 1                # guard: no further squash this cycle
    else:
        # a squash is already pending — apply priority override
        current = pending_ic_squash[tid]
        if candidate.is_mispredict == 0 and current.is_mispredict == 1:
            # memory violation overrides branch mispredict
            commit_squash(candidate, tid)      # overwrite, keep fetchRedirect set
        elif candidate.is_mispredict == current.is_mispredict:
            # same type — older-seqNum-wins
            strict = (candidate.is_mispredict == 1)   # strict for branch, non-strict for violation
            if (strict  and candidate.seqnum <  current.seqnum) or \
               (not strict and candidate.seqnum <= current.seqnum):
                commit_squash(candidate, tid)  # overwrite, keep fetchRedirect set
        # else: lower-priority candidate dropped

commit_squash(candidate, tid):
    pending_ic_squash[tid] = {valid: 1, ...candidate}    # → @update_ff commits to iew_to_commit
```

### 3.3 Squash consumption and broadcast (`ic_squash` to all blocks)

IEW Control consumes Commit-originated squashes (`bc_iew_squash`, `bc_iew_rob_squashing`, `bc_iew_squash_seqnum` from §1.2) and broadcasts `ic_squash` (§1.3) to all IEW sub-blocks. The broadcast carries the squash boundary seqNum: for IEW-originated squashes it comes from `pending_ic_squash[tid].seqnum` (§1.1, written by §3.1/§3.2); for Commit-originated squashes it comes from `bc_iew_squash_seqnum[tid]` (§1.2, Commit's `doneSeqNum`, round-3 C7).

```
on_commit_squash(tid):
    # Broadcast to all sub-blocks (combinational @update_once)
    ic_squash[tid] = 1
    ic_squash_seqnum[tid] = bc_iew_squash_seqnum[tid]   # from Commit backward bus (round-3 C7, gem5 iew.cc:446)
    # Each consumer acts on the broadcast:
    #   Dispatch:    (consumes bc_iew_squash directly for skid clear + FSM Squashing — see Dispatch §1.5, §3.3;
    #                 NOT driven by ic_squash for skid clear, per round-3 IEW 3.2 resolution / gem5 iew.cc:727-738)
    #   IQ:          instQueue.squash(squashedSeqNum)         — invalidate younger entries
    #   LSQ:         ldstQueue.squash(squashedSeqNum)         — invalidate younger entries (committed stores survive)
    #   FUPool:      fuPool.squash(squashedSeqNum)            — eager-free in-flight FUs younger than seqNum
    #   ReadOperand: flush younger operand reads in flight to FUPool
    #   WriteBack:   filter out squashed in-flight entries (do not writeback, do not wake dependents)

    # robSquashing held → Dispatch stays in Squashing, drains Rename inputs via emptyRenameInsts()
    # Execute/Writeback datapath is NOT gated by robSquashing — squashed insts filtered individually
```

> **Two squash signals:** `bc_iew_squash` (one-shot) triggers the initial squash broadcast; `bc_iew_rob_squashing` (held during ROB walk) keeps Dispatch in `Squashing`. Both must be deasserted before Dispatch returns to `Running`. The datapath (Execute/Writeback) is never gated by `robSquashing` — squashed instructions are filtered individually via `isSquashed()` checks in WriteBack.
>
> **Dispatch skid-clear path (round-3 IEW 3.2 resolution):** Dispatch consumes `bc_iew_squash` **directly** for its time-critical skid-buffer clear + FSM `Squashing` transition (`iew.cc:727-738`), NOT the IEW-Control-broadcast `ic_squash`. This preserves gem5's dispatch timing (single point-to-point wire from the backward bus, no combinational hop through IEW Control). `ic_squash` drives only IQ, LSQ, FUPool, ReadOperand, WriteBack (§1.3). Dispatch may still use `ic_squash` for sub-block synchronization, but the skid-clear + FSM transition is on the direct `bc_iew_squash` path.
>
> **Squash completion gating (round-3 C6):** The LSQ's squash walk is pipelined (`SquashWidth` entries/cycle, LSQ §3.8). IEW Control receives `squash_complete[tid]` when the walk finishes and forwards `iq_squash_complete[tid]` to the IQ, gated by `not fetchRedirect[tid]` (a newer squash originating this cycle suppresses the resume). The IQ resumes issue for the thread only after `iq_squash_complete[tid]` is asserted.
>
> **Issue gating during squash/drain (round-3 C12):** Issue is gated **implicitly** by the sub-blocks receiving `ic_squash`/`ic_drain` — there is no separate "issue enable" signal from IEW Control. During squash, the IQ's selector naturally stops issuing invalidated entries (younger than `ic_squash_seqnum`). During drain, `ic_drain` gates new dispatch (Dispatch sets `dispatchStatus = Blocked`) and the IQ stops accepting new issue requests. This matches gem5, where the IQ's ready queue is the gate (`inst_queue.cc`).

### 3.4 Drain coordination (`ic_drain` broadcast, drain-status query)

IEW Control owns the drain coordination formerly in IEW §3.7. Drain is triggered by CPU's `stalls_drain[tid]` (§1.8, same-cycle wire) and broadcast to all sub-blocks via `ic_drain` (§1.3). Drain readiness is queried from the datapath siblings (§1.5) and Dispatch (§1.5b, round-3 C8).

| Aspect | Description |
|--------|-------------|
| **Trigger** | `stalls_drain[tid]` from CPU (same-cycle wire, bypasses pipeline register) |
| **Action** | Assert `ic_drain[tid]` broadcast; Dispatch sets `dispatchStatus[tid] = Blocked`; no new dispatch/issue |
| **Release** | `stalls_drain[tid]` deasserted |
| **Drained check** | All skid buffers empty (Dispatch), all threads Idle or Blocked-with-drain, `wb_drain_complete` (no in-flight `instToCommit` in WriteBack), `not fu_any_busy` (FUPool no busy FUs), `not lsq_stores_inflight` (LSQ no in-flight stores) |

**Pseudo-code (combinational `@update_once`):**
```
drain_coordination(tid):
    if stalls_drain[tid]:
        pending_ic_drain[tid] = {valid: 1}     # → @update_ff commits to ic_drain broadcast

    # Drain readiness query (combinational read of §1.5 + §1.5b status)
    drained[tid] = (dispatch_skid_empty[tid]            # from Dispatch (§1.5b, round-3 C8)
                    and wb_drain_complete
                    and not fu_any_busy
                    and not lsq_stores_inflight
                    and (dispatch_status[tid] in {Idle, Blocked}))   # from Dispatch (§1.5b)
    # CPU consumes `drained[tid]` to advance the drain FSM
```

### 3.5 Unified memory retry (ADR 0004) — 5 failure types, re-entry point selection

IEW Control owns the unified retry mechanism (ADR 0004, ADR 0007 item 7). The 5 distinct gem5 C++ paths (`rescheduleMemInst`, `replayMemInst`, `retryMemInst`, `blockMemInst`, `deferMemInst`) plus the `cacheUnblocked` release trigger are collapsed into one retry state (§2.2) with a `failure_type` field that selects the re-entry point. The `cache_unblocked` pulse from LSQ (§1.5, round-3 CR2) releases `block`-type holds and forwards to IQ `cacheUnblocked()`. IEW Control performs **pure control routing** — no datapath.

**Re-entry point selection by `failure_type`:**

| `failure_type` | Trigger | Re-entry point (routed by IEW Control) | Notes |
|----------------|---------|----------------------------------------|-------|
| `reschedule` | Strictly-ordered load (gated by `bc_strictly_ordered[tid]`, `iew.cc:1505`) | IQ `scheduleReadyInsts()` → re-issue next cycle | Load replayed after Commit releases the ordering constraint (§3.7) |
| `replay` | SC failure (`handleLockedWrite` returns false, signalled via `ic_sc_complete` succeeded=0), store writeback failure, partial-forwarding stall wakeup | IQ `scheduleReadyInsts()` → re-issue next cycle | SC retry driven by §3.6 |
| `retry` | D-cache NAK (cache not blocked) | LSQ `load_retry` (CallerIfcCL) → re-send to D-cache when port available | See LSQ §3.3 |
| `block` | D-cache blocked (`cache_unblocked` not yet received — source is LSQ, §1.5, round-3 CR2) | LSQ `load_block` → re-send to D-cache on `cache_unblocked` | Held until D-cache unblocks; released by `cache_unblocked` pulse from LSQ (§3.5 unblock handling) |
| `defer` | TLB miss / translation deferred (called from within the execute path, `iew.cc:1207,1221,1237`) | Direct re-entry into the execute datapath (next Execute cycle) | Bypasses `scheduleReadyInsts` — re-enters the execute path (now FUPool/LSQ datapath) directly |

**Pseudo-code (combinational `@update_once`):**
```
unified_retry():
    # Collect failure events from §1.5 status and §3.6/§3.7 triggers
    for each failure_event in {strictly_ordered_load, sc_failure, dcache_nak,
                               dcache_blocked, tlb_defer}:
        retry_state = {failure_type: classify(failure_event),
                       inst: failure_event.inst, tid: failure_event.tid}
        pending_ic_retry = retry_state              # → @update_ff commits

    # Route to the selected re-entry point (combinational dispatch)
    on pending_ic_retry (committed next cycle):
        case failure_type:
            reschedule | replay:  iq.scheduleReadyInsts()    # IQ re-issues next cycle
            retry:                lsq.load_retry(inst.seqnum, inst.tid)   # LSQ re-sends to D-cache (LSQ §1.4 expects seqnum+tid, round-3 L5)
            block:                lsq.load_block(inst.seqnum, inst.tid)   # LSQ holds until cache_unblocked (LSQ §1.4 expects seqnum+tid, round-3 L5)
            defer:                datapath.execute_reentry(inst)  # FUPool/LSQ direct re-entry

    # cache_unblocked releases all block-type holds (combinational @update_once, round-3 C5)
    on cache_unblocked:                              # one-cycle pulse from LSQ (§1.5)
        iq.cache_unblocked()                         # wake IQ's blocked-memory-inst list (matches gem5 instQueue.cacheUnblocked())
        # LSQ internally transitions blocked loads back to retry state for re-send to D-Cache
```

> The IQ's `iq_deferred_mem_valid` / `iq_blocked_mem_valid` status signals (§1.5) are inputs to this mechanism — they indicate the IQ has a deferred/blocked instruction ready for re-entry. See IQ §4.7 for the IQ-internal replay lists and LSQ §3.3 for partial-forwarding stall and `load_retry`/`load_block`.
>
> **`cache_unblocked` source (round-3 CR2):** The `cache_unblocked` pulse originates from the **LSQ** (LSQ detects the D-Cache blocked→unblocked transition and signals IEW Control, `lsq.cc:226`/`lsq.cc:423`), NOT from the D-Cache directly. IEW Control forwards it to the IQ (`iq.cache_unblocked()`) and triggers release of `block`-type retry holds. Without this, blocked memory instructions would never be re-issued — **deadlock hazard** (round-3 C5).
>
> **Single retry per cycle per thread (round-3 H2):** `pending_ic_retry` is a single slot (§2.5) — at most one retry command is committed per cycle. If multiple failure events fire in the same cycle for the same thread, priority is (highest → lowest): (1) `defer` (TLB miss — translation must complete before any re-issue), (2) `block` (D-cache blocked — holds until unblock), (3) `retry` (D-cache NAK — re-send), (4) `reschedule` (strictly-ordered load), (5) `replay` (SC failure / partial-forwarding). Lower-priority events are dropped and re-raised by their source (LSQ/IQ/WriteBack) in the next cycle if still pending. This matches gem5's behavior where each failure path independently schedules its own re-issue event — the priority is implicit in the C++ call ordering.

### 3.6 SC control (completion/fault coordination with WriteBack, SC retry on failure)

Per ADR 0007 item 8, the SC flow is split: WriteBack owns the SC **datapath** (routes SC result data, performs the LL/SC reservation check via `handleLockedWrite`), and IEW Control owns the SC **control** (completion/fault coordination, SC retry on failure). IEW Control does NOT touch SC result data or the reservation check.

**SC control flow (coordination only):**

| Step | Actor | IEW Control role |
|------|-------|------------------|
| 1–3 (Dispatch, Schedule, Execute) | Dispatch / IQ / FUPool / LSQ | None (datapath) |
| 4. Store writeback reservation check | WriteBack (calls `handleLockedWrite`) | None (datapath) |
| 4a. SC failure → `ic_sc_complete` (succeeded=0) | WriteBack → IEW Control | Receive completion event; route SC retry through the unified retry mechanism (`replay` failure type, §3.5); assert `ic_sc_retry_ack` so WriteBack may retire the failed attempt's in-flight tracking |
| 4b. SC success → `ic_sc_complete` (succeeded=1) | WriteBack → IEW Control | Receive completion event; no retry — WriteBack proceeds with normal store writeback |
| 4c. SC fault → `ic_sc_fault` | WriteBack → IEW Control | Receive fault event; record fault for the in-flight SC; ensure the faulting SC reaches commit (no retry — faults are terminal) |
| 5. Completion | WriteBack (`setExecuted`, `instToCommit`) | None (datapath) |

> **SC retry = unified retry `replay`:** an SC failure (reservation not held) is routed by IEW Control as a `replay` failure-type retry event (§3.5), which re-enters via IQ `scheduleReadyInsts()` for re-issue next cycle. The 1-cycle `WritebackEvent` that completes the failed SC with the failure result (`lsq_unit.cc:905`) is scheduled by WriteBack (datapath); IEW Control's retry is the re-issue of the SC instruction itself.
>
> **Pre-execution faults (round-3 C10/C11, ADR 0007 item C5):** Pre-execution faults (e.g., ITLB faults, null-instruction faults detected before Phase B compute) are handled in **ReadOperand** (the Phase A datapath sibling), NOT in IEW Control. ReadOperand performs the fault check and routes faulting instructions to WriteBack's `wb_rob_update_fault` path (datapath). IEW Control only handles SC faults (§3.6) because SC has a control coordination role (retry decision). Non-SC execution faults are entirely datapath (WriteBack → ROB via `wb_rob_update_fault`) and do not involve IEW Control. Trap/fault signaling to Commit therefore flows through WriteBack→ROB, not through IEW Control.

### 3.7 Strictly-ordered replay (`bc_strictly_ordered_load`, `replayMemInst`)

IEW Control handles Commit's strictly-ordered load replay (was IEW §3.8). In gem5, this calls `instQueue.replayMemInst()` (`iew.cc:1506`). In the unified retry model (ADR 0004), this is classified as failure_type `reschedule` (distinct from `replay`, which is used for SC failure / store writeback failure / partial-forwarding stall). Both `reschedule` and `replay` route to `iq.scheduleReadyInsts()` (§3.5) — the distinction is only in the trigger, not the re-entry point (round-3 CR5: the round-2 C8 comment was misleading because it claimed the label was corrected to `replayMemInst` but the failure_type remained `reschedule`; the ADR 0004 naming choice is intentional and the comment is rewritten here). The `bc_strictly_ordered_load` signal (§1.2, one-shot) carries the load to replay; `bc_strictly_ordered` (§1.2, one-shot) gates the replay.

**Pseudo-code (combinational `@update_once`):**
```
strictly_ordered_replay(tid):
    if bc_strictly_ordered_load[tid] and bc_strictly_ordered[tid]:
        # Commit releases the ordering constraint — replay the strictly-ordered load
        retry_state = {failure_type: reschedule,    # 'reschedule' re-entry point
                       inst: bc_strictly_ordered_load[tid],
                       tid: tid}
        pending_ic_retry = retry_state              # → §3.5 routes to iq.scheduleReadyInsts()
```

> **One-shot constraint:** `bc_strictly_ordered_load` and `bc_strictly_ordered` are one-shot (§4.4) — IEW Control must consume them in the same cycle they arrive. Missed consumption stalls the pipeline (the strictly-ordered load is never replayed).

### 3.8 Non-speculative scheduling forwarding (`bc_non_spec_seqnum` → IQ)

IEW Control forwards Commit's `bc_non_spec_seqnum[tid]` (§1.2, one-shot) to the IQ as the non-speculative release trigger (was IEW §1.7). The IQ holds non-speculative instructions (atomics, store-conditionals, barriers, non-speculative non-mem ops) in a not-ready state until the release fires.

**Pseudo-code (combinational `@update_once`):**
```
forward_non_spec(tid):
    if bc_non_spec_seqnum[tid] != 0:                # one-shot pulse
        iq_non_spec_seqnum  = bc_non_spec_seqnum[tid]
        iq_non_spec_thread  = tid                   # resolves per-thread inconsistency
```

> **One-shot constraint:** `bc_non_spec_seqnum` is one-shot (§4.4) — missed consumption leaves the non-spec instruction unscheduled (pipeline deadlock).

### 3.9 Backward bus aggregation (free entries, occupancy, used flags)

IEW Control aggregates IQ/LSQ raw counts (§1.5/§1.7) into the backward bus consumed by Rename (structural-hazard checks) and Fetch (SMT count policies). The aggregation is combinational routing with `updatedQueues` / `updateLSQNextCycle` gating (§2.3) to prevent stale counts.

**Pseudo-code (combinational `@update_once`, Phase 5):**
```
aggregate_backward_bus():
    # Gate: only broadcast when a queue mutated this cycle (or LSQ next-cycle flag is set)
    if updatedQueues or updateLSQNextCycle:
        for tid in 0..numThreads-1:
            bc_free_iq_entries[tid]  = iq_free_entries        # from IQ
            bc_free_lq_entries[tid]  = lsq_free_lq_entries    # from LSQ
            bc_free_sq_entries[tid]  = lsq_free_sq_entries    # from LSQ
            bc_iq_count[tid]         = iq_count               # from IQ (occupancy)
            bc_ldstq_count[tid]      = ldstq_count            # from LSQ (occupancy)
            bc_used_iq[tid]          = iq_used_this_cycle     # from IQ (dirty flag)
            bc_used_lsq[tid]         = lsq_used_this_cycle    # from LSQ (dirty flag)
    # updateLSQNextCycle is cleared after the broadcast (§2.3)
```

> Rename re-reads `bc_free_iq_entries` / `bc_free_lq_entries` / `bc_free_sq_entries` when the corresponding `bc_used_iq` / `bc_used_lsq` flag is asserted, to avoid stale counts (`comm.hh:159-160`, `iew.cc:1521-1524`).

### 3.10 IEW overall status (Active/Idle transition)

IEW Control computes the IEW overall status (was IEW §6.3). `Active` when any thread has ready IQ instructions, stores pending writeback, or is unblocking; `Idle` otherwise.

```
update_iew_status():
    any_active = OR_tid ( iq_has_ready[tid]
                       or lsq_has_stores_to_wb[tid]
                       or dispatchStatus[tid] == Unblocking )
    iewStatus = Active if any_active else Idle      # @update_ff commits
```

> `iewStatus` is only ever `Active` or `Idle` — never `Squashing`. The `any_unblocking` condition prevents premature `Idle` while a thread is draining its skid buffer.
>
> **Signal sourcing (round-3 C9):** `lsq_has_stores_to_wb[tid]` is the LSQ status input declared in §1.5 (LSQ `state_storesToWB[tid] > 0`). It is also forwarded to Commit as `iew_has_stores_to_wb` (§1.7b pass-through wire, NOT through WriteBack — store writeback datapath bypasses WriteBack per gem5 `iew.cc:593-618`). `dispatchStatus[tid]` is the Dispatch FSM state input declared in §1.5b.

---

## 4. Timing

### 4.1 Squash latency

IEW-originated squash end-to-end latency (was IEW §4.5):

```
Cycle N   (Execute/WriteBack):  mispredict detected (wb_mispredict_valid) or
                                violation detected (lsq_violation_valid[tid] sticky, round-3 C1)
    ↓ IEW Control @update_once: priority resolution → pending_ic_squash
Cycle N+1 (@update_ff commit):  iew_to_commit registered output valid
    → Commit (iewToCommitDelay = 1 cycle)
Cycle N+2 (backward bus):       bc_iew_squash registered (commitToIEWDelay)
    → Fetch/BAC redirect
```

**Total: 2 cycles** from mispredict/violation detection to fetch redirect (IEW→Commit 1 cycle + backward bus 1 cycle). With `commitToIEWDelay = 1` and an additional Fetch redirect stage, the worst-case observed redirect is **2–3 cycles**.

### 4.2 Control signal timing classification

| Category | Timing | Examples |
|----------|--------|----------|
| `iew_to_commit` squash bundle | Registered (`iewToCommitDelay = 1`) | `ic_squash`, `ic_squash_seqnum`, `ic_squash_rob_idx`, `ic_squash_sre_id`, `ic_next_pc`, ... |
| `ic_squash` broadcast to sub-blocks | Combinational (control cycle) | `ic_squash` (§1.3) |
| `ic_drain` / `ic_retry` to sub-blocks | Registered (1-cycle delay; buffered in `pending_ic_drain`/`pending_ic_retry`, §2.5) | `ic_drain`, `ic_retry` (round-3 CR3/L2) |
| `bc_iew_*` from Commit | Registered (`commitToIEWDelay`) | `bc_iew_squash`, `bc_iew_squash_seqnum`, `bc_iew_rob_squashing`, `bc_non_spec_seqnum`, `bc_strictly_ordered_*` |
| Mispredict/violation status from datapath | Combinational | `wb_mispredict_valid`, `lsq_violation_valid` (sticky) |
| Drain status queries | Combinational | `wb_drain_complete`, `fu_any_busy`, `lsq_stores_inflight`, `dispatch_skid_empty`, `dispatch_status` |
| Backward bus to Rename/Fetch | Combinational | `bc_free_iq_entries`, `bc_iq_count`, `bc_used_iq`, ... |
| `stalls_drain` from CPU | Combinational (same-cycle wire) | `stalls_drain[tid]` |

### 4.3 Per-cycle phase ordering (IEW Control's role in `tick()`)

`@update_ff` runs before `@update_once`. No interface calls inside `@update_ff`.

```
Cycle N (tick):
  Phase 1: Preparation (@update_ff)
    - Commit pending_ic_squash / pending_ic_drain / pending_ic_retry → registered outputs
    - Clear pending_* slots
    - Reset updatedQueues
    (NOTE: fetchRedirect is NOT reset here — see §2.1, §8.)

  Phase 2–3: FU/Dispatch processing (@update_once, combinational)
    - Dispatch consumes bc_iew_squash directly for skid clear + FSM Squashing (round-3 IEW 3.2)
    - Dispatch consumes ic_drain broadcast (if any); ic_squash not used by Dispatch for skid clear
    - (IEW Control has no direct role in Phase 2–3 except providing the broadcast)

  Phase 4: Execute + Writeback (@update_once, combinational)
    - fetchRedirect[tid] = False   ← cleared at start of Execute-phase control pass
    - WriteBack produces wb_mispredict_valid / wb_branch_taken
    - LSQ raises lsq_violation_valid[tid] (sticky) + 5-field payload (round-3 C1)
    - IEW Control: detect_squash(tid) → issue_squash → pending_ic_squash
        + violation_ack[tid] = 1 (per-thread, §4.5)
        + ic_violation_* forward to IQ for StoreSet training (round-3 C1)
    - IEW Control: unified_retry() → pending_ic_retry
    - IEW Control: on cache_unblocked → iq.cache_unblocked() + release block-type holds (round-3 C5)
    - IEW Control: SC control (ic_sc_complete / ic_sc_fault) → pending_ic_retry (replay)

  Phase 5: Commit-driven updates (@update_once, combinational)
    - IEW Control: on_commit_squash(tid) → ic_squash broadcast (if bc_iew_squash)
        + ic_squash_seqnum[tid] = bc_iew_squash_seqnum[tid] (round-3 C7)
    - IEW Control: forward_non_spec(tid) → iq_non_spec_seqnum
    - IEW Control: strictly_ordered_replay(tid) → pending_ic_retry (reschedule)
    - IEW Control: aggregate_backward_bus() → bc_free_* / bc_*_count / bc_used_*
    - IEW Control: forward iew_has_stores_to_wb (LSQ → Commit pass-through, round-3 C9)
    - updateLSQNextCycle cleared after backward-bus broadcast

  Phase 6: Status update (@update_ff)
    - update_iew_status() → iewStatus (Active/Idle)
```

### 4.4 One-shot signals (must be consumed same cycle)

| Signal | Consequence of missed consumption |
|--------|-----------------------------------|
| `bc_non_spec_seqnum` | Non-spec instruction remains unscheduled; pipeline deadlock |
| `bc_strictly_ordered_load` | Load not replayed; pipeline stalls |
| `bc_strictly_ordered` | Strictly-ordered replay gate missed; load not replayed |
| `fetchRedirect[tid]` | Multiple same-thread squashes per cycle suppressed (cleared at start of Execute-phase control pass each cycle) |

> **Sticky+ack signals (NOT one-shot):** `lsq_violation_valid[MaxThreads]` and its payload (`lsq_violation_store_seqnum`/`store_pc`/`load_seqnum`/`load_pc`) are held sticky by the LSQ until IEW Control asserts `violation_ack[tid]` (ADR 0003, §1.5). There is no lost-signal race — if IEW Control's `@update_once` misses a cycle, the LSQ re-raises. This replaces the gem5 C++ one-shot `getMemDepViolator` (atomic read+clear) with the HW-friendly sticky+ack handshake.

### 4.5 Sticky+ack vs one-shot summary

| Signal | Type | Rationale |
|--------|------|-----------|
| `lsq_violation_valid[MaxThreads]` + payload (`lsq_violation_store_seqnum`/`store_pc`/`load_seqnum`/`load_pc`) | Sticky + `violation_ack[MaxThreads]` | Memory violation must not be lost if IEW Control's `@update_once` misses a cycle; explicit per-thread handshake (ADR 0003, round-3 C1) |
| `bc_iew_squash` | One-shot (registered pulse) | Commit guarantees one pulse per squash event; IEW Control consumes in the arrival cycle |
| `bc_non_spec_seqnum`, `bc_strictly_ordered_load`, `bc_strictly_ordered` | One-shot (registered 1-cycle pulse) | Commit guarantees one pulse; IEW Control must forward/replay in the arrival cycle |
| `wb_mispredict_valid` | One-shot (combinational pulse) | WriteBack asserts for one cycle per mispredict event; IEW Control consumes in the arrival cycle |
| `cache_unblocked` | One-shot (combinational pulse from LSQ) | LSQ asserts for one cycle on D-Cache blocked→unblocked transition; IEW Control releases `block`-type retry holds (round-3 C5/CR2) |
| `squash_complete[MaxThreads]` | One-shot (combinational pulse from LSQ) | LSQ asserts for one cycle when its multi-cycle squash walk finishes; IEW Control forwards/gates to IQ (round-3 C6) |

> **`violation_ack` pulse width (round-3 CR4):** `violation_ack[tid]` is a **one-cycle combinational pulse** asserted in the same `@update_once` cycle IEW Control detects `lsq_violation_valid[tid]`. It is NOT held for multiple cycles. The LSQ clears `lsq_violation_valid[tid]` (and the violator payload fields) in `@update_ff` of the next cycle upon processing `pending_violation_ack[tid]` (LSQ §1.1). In the next cycle, `lsq_violation_valid[tid]` is 0, so IEW Control's `if lsq_violation_valid[tid]` guard naturally deasserts `violation_ack[tid]`. There is no risk of re-asserting ack while waiting for the squash to propagate through Commit — the ack is decoupled from the squash round-trip (ADR 0003).
>
> **Per-thread vs. global drain (round-3 L4):** `stalls_drain[tid]` and `ic_drain[MaxThreads]` are per-thread signals (SMT-aware). In single-thread configs, only `tid=0` is active and drain is effectively global. In SMT configs, each thread drains independently — the CPU's drain FSM advances only when ALL active threads report `drained[tid]=1`. This matches gem5's `isDrained()` which iterates over all threads (`iew.cc:373`).

---

## 5. Major Data Flows

### 5.1 Mispredict → squash flow

```
FUPool (Phase B branch compute) → fu_complete (result + branch resolution)
    ↓ ADR 0009 routing
WriteBack → wb_mispredict_valid[tid] + wb_mispredict_inst + wb_branch_taken
    ↓ combinational (@update_once)
IEW Control.detect_squash(tid):
    ↓ issue_squash (is_mispredict=1, include_inst=0, next_pc=advancePC)
    ↓ §3.2 priority resolution + fetchRedirect guard
    ↓ pending_ic_squash[tid]
    ↓ @update_ff commit
iew_to_commit: ic_squash=1, ic_squash_is_mispredict=1, ic_next_pc=advancePC, ic_squash_seqnum=inst.seqNum,
               ic_squash_rob_idx=inst.rob_idx, ic_squash_sre_id=inst.sre_id  # ADR 0042 keys
    → Commit (iewToCommitDelay = 1 cycle)
    → backward bus (commitToIEWDelay) → Fetch/BAC redirect (1 cycle)
Total: 2 cycles from detection to fetch redirect
```

### 5.2 Violation → squash flow

```
LSQ detects memory ordering violation
    → lsq_violation_valid[tid] (sticky) + payload {store_seqnum, store_pc, load_seqnum, load_pc}
    ↓ combinational (@update_once)
IEW Control.detect_squash(tid):
    ↓ issue_squash (is_mispredict=0, include_inst=1,
                    next_pc=lsq_violation_load_pc[tid] (no advance),
                    seqnum=lsq_violation_load_seqnum[tid]  ← squash boundary = LOAD seqNum (round-3 CR1))
    ↓ §3.2 priority resolution (memory violation > branch mispredict; non-strict seqNum compare)
    ↓ pending_ic_squash[tid]
    ↓ violation_ack[tid] = 1 → LSQ clears sticky violation (ADR 0003, §4.5)
    ↓ forward to IQ for StoreSet training (round-3 C1):
        ic_violation_valid[tid]=1 + {store_seqnum, store_pc, load_seqnum, load_pc} → iq.violation(store, load)
    ↓ @update_ff commit
iew_to_commit: ic_squash=1, ic_squash_is_mispredict=0, ic_include_squash_inst=1,
               ic_squash_seqnum=lsq_violation_load_seqnum[tid]  (LOAD seqNum, round-3 CR1),
               ic_next_pc=lsq_violation_load_pc[tid]
    → Commit → backward bus → Fetch redirect (victim load's PC)
```

### 5.3 Commit-originated squash flow (consumption + broadcast)

```
Commit → bc_iew_squash[tid] + bc_iew_squash_seqnum[tid] (registered, commitToIEWDelay)
    ↓ combinational (@update_once, Phase 5)
IEW Control.on_commit_squash(tid):
    ↓ ic_squash[tid] broadcast (§1.3)
    ↓ ic_squash_seqnum[tid] = bc_iew_squash_seqnum[tid]   (round-3 C7)
    ├─→ Dispatch:    (consumes bc_iew_squash directly for skid clear + FSM Squashing — NOT via ic_squash,
    │                round-3 IEW 3.2 resolution, gem5 iew.cc:727-738)
    ├─→ IQ:          instQueue.squash(squashedSeqNum)
    ├─→ LSQ:         ldstQueue.squash(squashedSeqNum)
    ├─→ FUPool:      fuPool.squash(squashedSeqNum)            — eager-free younger FUs
    ├─→ ReadOperand: flush younger operand reads
    └─→ WriteBack:   filter squashed in-flight entries

bc_iew_rob_squashing (held) → Dispatch stays in Squashing, drains Rename inputs
```

### 5.4 Drain flow

```
CPU → stalls_drain[tid] (same-cycle wire)
    ↓ combinational (@update_once)
IEW Control.drain_coordination(tid):
    ↓ pending_ic_drain[tid]
    ↓ @update_ff commit
ic_drain[tid] broadcast (§1.3)
    ├─→ Dispatch: dispatchStatus = Blocked; no new dispatch
    ├─→ IQ/FUPool/LSQ/ReadOperand/WriteBack: gate new issue
    ↓
Drain readiness query (combinational, §1.5 + §1.5b):
    drained[tid] = dispatch_skid_empty AND wb_drain_complete
                   AND not fu_any_busy AND not lsq_stores_inflight
    → CPU consumes drained[tid] to advance drain FSM
Release: stalls_drain[tid] deasserted → ic_drain deasserted
```

### 5.5 Unified retry flow (ADR 0004)

```
Failure event (one of 5):
    • strictly-ordered load (bc_strictly_ordered_load + bc_strictly_ordered)  → reschedule
    • SC failure (ic_sc_complete succeeded=0)                                  → replay
    • D-cache NAK                                                              → retry
    • D-cache blocked (held until cache_unblocked from LSQ, round-3 CR2)       → block
    • TLB miss / translation deferred                                          → defer
    ↓ combinational (@update_once)
IEW Control.unified_retry():
    ↓ classify → failure_type
    ↓ pending_ic_retry = {failure_type, inst, tid}
    ↓ @update_ff commit
ic_retry routed (§1.3) to the selected re-entry point:
    reschedule | replay → iq.scheduleReadyInsts()              (re-issue next cycle)
    retry               → lsq.load_retry(inst.seqnum, inst.tid)   (re-send to D-cache, round-3 L5)
    block               → lsq.load_block(inst.seqnum, inst.tid)   (hold until cache_unblocked, round-3 L5)
    defer               → datapath.execute_reentry(inst)       (direct execute re-entry)

on cache_unblocked (one-cycle pulse from LSQ, §1.5):
    → iq.cache_unblocked()                                     (wake IQ blocked-mem list, round-3 C5)
    → LSQ transitions blocked loads back to retry state
```

### 5.6 SC control flow (coordination only)

```
WriteBack store-writeback → handleLockedWrite (datapath, ADR 0007 item 8)
    ↓
    ├─ succeeded=1 → ic_sc_complete(succeeded=1) → IEW Control: no retry, normal completion
    ├─ succeeded=0 → ic_sc_complete(succeeded=0) → IEW Control: route SC retry
    │       ↓ unified_retry (failure_type=replay) → iq.scheduleReadyInsts()
    │       ↓ ic_sc_retry_ack → WriteBack retires failed attempt's in-flight tracking
    └─ fault       → ic_sc_fault → IEW Control: record fault, no retry (faults are terminal)
```

---

## 6. Control FSM States

### 6.1 IEW overall status (`iewStatus`)

IEW Control maintains the IEW overall status (was IEW §6.3). It is a 2-state machine.

```
              any activity
   ┌────────────────────────────────────┐
   │                                    │
   ▼                                    │
┌──────────┐  no activity across all    │
│  Active  │  threads (no ready IQ,     │
└──────────┘  no stores pending WB,     │
   │          no unblocking)            │
   │                                    │
   └──────────────►  ┌──────────┐  ◄────┘
                     │   Idle   │
                     └──────────┘
                        │
                        │ activity resumes
                        │ (ready IQ / stores to WB / unblocking)
                        ▼
                     ┌──────────┐
                     │  Active  │
                     └──────────┘
```

| Status | Entry condition | CPU effect |
|--------|----------------|------------|
| **Active** | Any thread has ready IQ instructions, stores pending writeback, or is unblocking | Normal tick scheduling |
| **Idle** | No internal activity across all threads | CPU may deschedule IEW |

> `iewStatus` is only ever `Active` or `Idle` — never `Squashing`. The `any_unblocking` condition prevents premature `Idle` while a thread is draining its skid buffer.

### 6.2 Per-thread squash walk coordination

IEW Control does NOT own a per-thread squash FSM — the per-thread squash walk is owned by Commit (ROB walk) and Dispatch (`dispatchStatus[tid] = Squashing`, was IEW §6.1, now owned by Dispatch). IEW Control's role is to **gate** the squash broadcast:

| IEW Control state per thread | Condition | Action |
|------------------------------|-----------|--------|
| **Idle** (no squash this cycle) | `not bc_iew_squash[tid]` and `not fetchRedirect[tid]` | No `ic_squash[tid]` broadcast; monitor `wb_mispredict_valid` / `lsq_violation_valid[tid]` for origination |
| **Originating** | `wb_mispredict_valid[tid]` or `lsq_violation_valid[tid]` detected | `fetchRedirect[tid] = 1`; emit `iew_to_commit` squash bundle (§3.1/§3.2) |
| **Broadcasting (consumed)** | `bc_iew_squash[tid]` received | `ic_squash[tid]` broadcast to all sub-blocks (§3.3) |
| **Holding** | `bc_iew_rob_squashing[tid]` held | Keep `ic_squash[tid]` asserted for IQ/LSQ/FUPool/ReadOperand/WriteBack squash state; Dispatch's `Squashing` state is held by `bc_iew_rob_squashing` directly (round-3 IEW 3.2); datapath runs normally |

> The `fetchRedirect[tid]` guard (§2.1) ensures IEW Control originates at most one squash direction per thread per cycle. The guard is cleared at the start of the Execute-phase control pass each cycle.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | compile-time | Max pipeline width (reference; IEW Control does not dispatch/issue) |
| `MaxThreads` | compile-time | Max hardware thread count (sizes all per-thread signal arrays) |
| `numThreads` | 1 | Active hardware threads (≤ `MaxThreads`) |
| `iewToCommitDelay` | 1 (fixed) | Pipeline register delay IEW Control → Commit (the `iew_to_commit` squash bundle) |
| `commitToIEWDelay` | — | Pipeline register delay Commit → IEW Control (the `bc_iew_*` backward bus) |
| `IQSize` | — | Instruction Queue capacity (sizes `bc_free_iq_entries`, `bc_iq_count`) |
| `LQSize` | — | Load Queue capacity (sizes `bc_free_lq_entries`) |
| `SQSize` | — | Store Queue capacity (sizes `bc_free_sq_entries`) |
| `LSQSize` | — | Total LSQ capacity (sizes `bc_ldstq_count`) |
| `MaxInFlight` | `IssueWidth × maxLatency` | WriteBack in-flight table depth (sizes `wb_inflight_count`) |
| `NumFUs` | — | Total functional units (sizes `fu_busy_count`) |
| `SeqNumWidth` | — | seqNum bit width |
| `BranchInfoWidth` | — | Mispredicted branch info bundle width |
| `PCStateWidth` | — | PC state width (redirect target) |
| `FaultWidth` | — | Fault encoding width |
| `StrictOrderedLoadWidth` | — | Strictly-ordered load info width |
| `ThreadIdWidth` | `ceil(log2(MaxThreads))` | Thread ID width |
| `DynInstWidth` | — | DynInst bundle width (retry payload) |
| `RetryCmdWidth` | `3 + DynInstWidth + ThreadIdWidth` | Unified retry command width (`failure_type` + `inst` + `tid`, §2.2) |
| `FailureType` | enum | `reschedule=0` \| `replay=1` \| `retry=2` \| `block=3` \| `defer=4` (3-bit enum, ADR 0004) |

### 7.1 Validation constraints

```
assert(numThreads <= MaxThreads)
assert(iewToCommitDelay == 1)            # squash bundle is 1-cycle registered
assert(MaxInFlight >= IssueWidth * maxLatency)   # WriteBack in-flight table sizing
```

---

## 8. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| Combinational squash detection (mispredict from WriteBack, violation from LSQ) | `@update_once` — pure combinational read of `wb_mispredict_valid` / `lsq_violation_valid[tid]` (round-3 C1), priority resolution, and write to `pending_ic_squash` |
| `fetchRedirect[tid]` state | `@update_ff` — cleared at the start of the Execute-phase control pass each cycle (matching gem5 `iew.cc:1144`). NOT cleared in `@update_ff` Phase 1 preparation. Modeled as a `@update_ff`-committed state bit with a combinational clear at Execute-phase entry |
| `iew_to_commit` squash bundle | `pending_ic_squash[MaxThreads]` (Layer 1, combinational wire written by `@update_once`) → `@update_ff` (Layer 5) commits to the registered `iew_to_commit` output; `pending_*` cleared after commit |
| `ic_drain` broadcast | `pending_ic_drain[MaxThreads]` (Layer 1) → `@update_ff` (Layer 5) commits to the **registered** `ic_drain` broadcast output (1-cycle delay, round-3 CR3/L2). Note: the CPU-driven `stalls_drain[tid]` trigger is combinational same-cycle, but the broadcast to sub-blocks is registered |
| `ic_retry` routed command | `pending_ic_retry` (Layer 1) → `@update_ff` (Layer 5) commits to the **registered** routed `ic_retry` output (1-cycle delay, round-3 CR3; one consumer per retry event) |
| Unified retry state (`failure_type`, `inst`, `tid`) | Combinational classification in `@update_once`; no persistent retry queue — the retry entry is consumed in the same cycle the re-entry point is invoked |
| `updatedQueues` / `updateLSQNextCycle` | `@update_ff` state — set by observed sub-block activity, cleared at start of next `tick()` / after backward-bus broadcast |
| `iewStatus` (Active/Idle) | `@update_ff` — committed at clock edge from the combinational `any_active` OR |
| Caller interface calls to sub-blocks (IQ `scheduleReadyInsts`, LSQ `load_retry(seqnum,tid)`/`load_block(seqnum,tid)`, datapath `execute_reentry`, IQ `cache_unblocked`, IQ `violation(store,load)`) | `@update_once` (combinational control routing) — driven by the committed `ic_retry` from the prior cycle's `pending_ic_retry` (retry), by `cache_unblocked` from LSQ (block release, round-3 C5), or by `lsq_violation_valid[tid]` (violation forward to IQ, round-3 C1) |
| Callee interface (`bc_iew_*` from Commit, `stalls_drain` from CPU) | `CalleeIfcCL`-style registered inputs — buffered into `pending_*` (Layer 1), `@update_ff` (Layer 5) commits to registered state where applicable |
| Sticky+ack violation handshake | `lsq_violation_valid[MaxThreads]` (round-3 C1) is a per-thread sticky input (held by LSQ with 5-field payload); `violation_ack[MaxThreads]` is a per-thread combinational `@update_once` output asserted as a one-cycle pulse in the same cycle IEW Control consumes the violation (ADR 0003, §4.5) |
| `@update_ff` runs BEFORE `@update_once` | No interface calls inside `@update_ff` — `@update_ff` only commits `pending_*` to registered outputs and clears `pending_*` slots |
| Squash priority resolution | Combinational `@update_once` — memory violation > branch mispredict > older-seqNum-wins, with the `fetchRedirect[tid]` guard ensuring one squash direction per thread per cycle |
| Backward bus aggregation | Combinational `@update_once` (Phase 5) — pure routing of IQ/LSQ raw counts to `bc_free_*` / `bc_*_count` / `bc_used_*`, gated by `updatedQueues` / `updateLSQNextCycle` |
| `iew_has_stores_to_wb` pass-through (round-3 C9) | Combinational `@update_once` — pure pass-through of `lsq_has_stores_to_wb` (LSQ §1.5) to Commit as `iew_has_stores_to_wb` (§1.7b); NOT through WriteBack |

> **No datapath in IEW Control.** IEW Control never calls `rf_write`, `sb_setReg`, `fu_alloc`, or `inst.compute`. All datapath activity is in the sibling datapath blocks (ReadOperand, FUPool, LSQ, WriteBack). IEW Control only reads status, resolves control decisions, and drives control/broadcast signals.

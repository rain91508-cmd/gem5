# IEWControl CL Spec — Round 3 Review Response

> Response to: `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3e_3/IEWControl_review.md`
> CL spec under review: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/IEWControl_Block_Spec.md` (713 lines, NEW in round 2)
> Evidence base: gem5 C++ (`src/cpu/o3/iew.hh`, `iew.cc`, `lsq_unit.hh`, `lsq_unit.cc`, `lsq.cc`, `inst_queue.cc`); ADRs 0003/0004/0007/0009; sibling specs (Dispatch, IQ, LSQ, WriteBack); IEW parent spec; IEW round-3 review response

---

## Verdict

The review is rigorous and well-grounded. Of the 24 distinct issues raised (C1–C12, CR1–CR5, H1–H3, L1–L5), my independent verification against gem5 C++ confirms:

- **20 VALID** (4 HIGH, 9 MEDIUM, 7 LOW/clarification)
- **3 PARTIALLY VALID** (CR4, H2, L4 — issue is real but framing needs adjustment)
- **1 VALID but already partially resolved by sibling review** (C9 — confirmed by IEW round-3 response Issue 1.1)
- **0 INVALID**

The HIGH-severity issues (C1, C2, CR1, CR2) are all genuine blockers for implementation. The cross-block conflicts (C2, C3, C7, C9, and the pre-flagged 3.2 `ic_squash` vs `bc_iew_squash` for Dispatch skid clear) all require main-agent arbitration because they involve interface contracts with sibling specs (WriteBack, LSQ, Dispatch) or the IEW parent spec.

**Architectural direction is correct.** IEWControl as a control-only sibling per ADR 0007 is sound; the sticky+ack violation handshake (ADR 0003) and unified retry (ADR 0004) are correctly modeled at the structural level. The issues are interface-contract gaps, naming collisions, and missing input/output declarations — not architectural errors. Most fixes are documentation/interface-table additions and renames, not redesigns.

**Independent verification of the pre-flagged cross-block conflict (3.2):** I confirm the IEW review response's conclusion. gem5 `iew.cc:727-738` `checkSignalsAndUpdate()` unambiguously drives Dispatch's skid clear + `dispatchStatus = Squashing` from `fromCommit->commitInfo[tid].squash` (= `bc_iew_squash`) directly — not through any IEWControl intermediary. Dispatch spec is gem5-faithful; IEWControl §1.3/§3.3 deviates. The Dispatch approach is more HW-friendly (no combinational hop for the time-critical skid-clear path). Recommend Option A (update IEWControl to match Dispatch).

---

## Issue-by-Issue Analysis

### C1 [HIGH] — Violation payload missing tid, store_pc, load_pc, store_seqnum; no violation→IQ forwarding

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:1318-1334` — violation handling in `executeInsts()`:
  ```cpp
  DynInstPtr violator;
  violator = ldstQueue.getMemDepViolator(tid);   // line 1324 — violator = the LOAD
  instQueue.violation(inst, violator);            // line 1334 — inst=STORE, violator=LOAD
  squashDueToMemOrder(violator, tid);             // line 1337 — squash boundary = LOAD seqnum
  ```
  The IQ's `violation()` receives BOTH the store (`inst`) and the load (`violator`) as DynInsts — needed for StoreSet SSIT/LFST training (store PC → SSID; load PC → LFST entry).
- `src/cpu/o3/lsq_unit.cc:580-586` — `memDepViolator = ld_inst` — the "violator" is the younger **load** that executed early, not the store.
- `src/cpu/o3/lsq_unit.cc:415-423` — `getMemDepViolator()` returns the load DynInst (atomic read+clear in gem5; sticky+ack in CL per ADR 0003).

**LSQ spec confirms the 5-field payload** (§1.1 line 28, §2.3 lines 207-208, §3.4 lines 509-510):
```
violation(tid, store_seqnum, store_pc, load_seqnum, load_pc)   # CallerIfcCL → IEW Control → IQ → MemDepUnit
```
LSQ exposes `state_violator_store_seq`, `state_violator_store_pc`, `state_violator_load_seq`, `state_violator_load_pc` (all per-thread, sticky).

**IQ spec confirms the consumer** (§3.6 line 161):
```
| `violation` | `store: DynInst, load: DynInst` | Forward to `memDepUnit[tid].violation()` to train StoreSet predictor. |
```

**Gap in IEWControl spec:** §1.5 (lines 77-79) only declares:
- `lsq_store_violation` — 1 bit (no `tid`)
- `lsq_store_violator_seqnum` — SeqNumWidth (ambiguous: store or load?)
- `violation_ack` — 1 bit (no `tid`)

Missing: `tid`, `store_pc`, `load_pc`, `store_seqnum`, and any IEWControl→IQ forwarding signal for StoreSet training. The name `lsq_store_violator_seqnum` is also misleading — in gem5 the "violator" is the load, not the store.

**Deviation from gem5:** This is a spec incompleteness, not a deliberate deviation. The unified retry / sticky+ack model (ADRs 0003/0004) is correct, but the payload contract between LSQ and IEWControl is underspecified.

**Decision:** Purely internal — propose fix in IEWControl spec (interface table + pseudo-code update). The IEWControl→IQ forwarding is also internal to IEWControl (add a new output + §3.x section). The LSQ→IEWControl side already matches (LSQ spec exposes all 5 fields); only IEWControl's consumer side needs updating.

**Proposed spec changes:**

1. **§1.5** — replace the three violation rows with the full 5-field payload (matching LSQ §1.1/§2.3):
```diff
-| `lsq_store_violation` | LSQ | 1 | Memory ordering violation detected (sticky until `violation_ack`, ADR 0003). Held by LSQ until IEW Control asserts the ack |
-| `lsq_store_violator_seqnum` | LSQ | SeqNumWidth | Violator load seqNum (valid while `lsq_store_violation` is sticky) |
-| `violation_ack` | IEW Control → LSQ | 1 | Asserted in the same `@update_once` cycle IEW Control consumes the violation; LSQ clears the sticky violation on receipt (ADR 0003) |
+| `lsq_violation_valid[MaxThreads]` | LSQ | MaxThreads | Memory ordering violation detected (sticky until `violation_ack`, ADR 0003). Per-thread. Held by LSQ until IEW Control asserts the ack |
+| `lsq_violation_store_seqnum[MaxThreads]` | LSQ | SeqNumWidth | Violator **store** seqNum — the older store whose address matched (for StoreSet SSIT training + MemDepUnit). Valid while `lsq_violation_valid[tid]` is sticky |
+| `lsq_violation_store_pc[MaxThreads]` | LSQ | PCStateWidth | Violator store PC (for SSIT training in MemDepUnit) |
+| `lsq_violation_load_seqnum[MaxThreads]` | LSQ | SeqNumWidth | Victim **load** seqNum — the younger load that executed early. This is the **squash boundary** (younger instructions are invalidated relative to this seqNum; see CR1) |
+| `lsq_violation_load_pc[MaxThreads]` | LSQ | PCStateWidth | Victim load PC (for LFST training in MemDepUnit, AND for fetch redirect `ic_next_pc` — no advance) |
+| `violation_ack[MaxThreads]` | IEW Control → LSQ | MaxThreads | Per-thread ack. Asserted as a one-cycle combinational pulse in the same `@update_once` cycle IEW Control consumes the violation (ADR 0003, §4.5). LSQ clears the sticky violation on receipt in `@update_ff` |
```

2. **Add a new §1.6b (IEW Control → IQ: violation forwarding for StoreSet training):**
```diff
+### 1.6b IEW Control → IQ: violation forwarding for StoreSet training (Combinational)
+
+IEW Control forwards the violation payload (store + load info) to the IQ so the IQ's MemDepUnit can train the StoreSet predictor (SSIT + LFST). This replaces gem5's direct `instQueue.violation(inst, violator)` call (`iew.cc:1334`).
+
+| Signal | Width | Description |
+|--------|-------|-------------|
+| `ic_violation_valid[MaxThreads]` | MaxThreads | Violation event forwarded to IQ (one-cycle combinational pulse, same cycle as `violation_ack`) |
+| `ic_violation_store_seqnum[MaxThreads]` | SeqNumWidth | Store seqNum (from `lsq_violation_store_seqnum`) |
+| `ic_violation_store_pc[MaxThreads]` | PCStateWidth | Store PC (from `lsq_violation_store_pc`) — SSIT training |
+| `ic_violation_load_seqnum[MaxThreads]` | SeqNumWidth | Load seqNum (from `lsq_violation_load_seqnum`) |
+| `ic_violation_load_pc[MaxThreads]` | PCStateWidth | Load PC (from `lsq_violation_load_pc`) — LFST training |
+| `ic_violation_thread` | ThreadIdWidth | Thread ID (resolves per-thread array into a scalar call to `iq.violation(store, load)`) |
+
+> The IQ's `violation(store: DynInst, load: DynInst)` CalleeIfcCL (IQ §3.6) is driven by these fields. IEW Control reconstructs the (store, load) pair from the explicit fields — no DynInst storage in IEW Control (control-only block).
```

3. **§3.1 pseudo-code** — replace `load_pc(violator_seqnum)` / `load_info(violator_seqnum)` (which imply CAM lookup, see H1) with direct payload field reads; set `seqnum: lsq_violation_load_seqnum[tid]` (the load seqNum — see CR1); set `next_pc: lsq_violation_load_pc[tid]`.

---

### C2 [HIGH] — Mispredict signals from WriteBack not defined in WriteBack spec

**Validity: VALID — cross-block conflict**

**C++ evidence:**
- `src/cpu/o3/iew.cc:1295-1311` — mispredict detection inside `executeInsts()`:
  ```cpp
  if (inst->mispredicted()) {
      ...  // DPRINTF, ppMispredict->notify
  }
  ```
  Mispredict is detected at execute time. In gem5's monolithic IEW, this directly calls `squashDueToBranch(inst, tid)` (iew.cc:473-494).
- In the CL split (ADR 0007 + ADR 0009): execute happens in FUPool (Phase B) → completion routed FUPool→WriteBack→IQ. Mispredict detection therefore lands in WriteBack (the Phase C sink that processes completions). WriteBack must surface the mispredict event to IEWControl for squash origination.

**WriteBack spec confirms the gap** (§1.9 lines 144-149):
```
| `wb_drain_done[MaxThreads]` | MaxThreads | Drain complete ... |
| `wb_sc_result[MaxThreads]` | SCResultWidth | SC result datapath indication back to IEW Control ... |
```
Only `wb_drain_done` and `wb_sc_result` are exposed as WriteBack→IEWControl outputs. The mispredict signals (`wb_mispredict_valid`, `wb_mispredict_inst`, `wb_branch_taken`) that IEWControl §1.5 (lines 74-76) requires are **absent** from the WriteBack spec.

WriteBack §1.8 (line 125) does expose `wb_rob_update_branch_taken`/`wb_rob_update_branch_mispredict` to the ROB — but these go to Commit's ROB, not to IEWControl. There is no IEWControl-bound mispredict output.

**Deviation from gem5:** This is a CL-split interface gap, not a gem5 deviation. gem5's monolithic IEW detects mispredict internally (no inter-block signal needed). The split requires an explicit WriteBack→IEWControl mispredict signal that doesn't yet exist in the WriteBack spec.

**HW-friendliness:** Option (a) — add a dedicated WriteBack→IEWControl mispredict bundle — is the more HW-friendly design. It provides a single point-to-point wire for the mispredict event, decoupled from the ROB update path. Option (b) (IEWControl snoops the ROB bundle) would couple IEWControl to the WriteBack→ROB interface and require IEWControl to demux a WritebackWidth-wide bundle. Option (c) (FUPool→IEWControl directly) bypasses the ADR 0009 routing topology (FUPool→WriteBack→IQ) and breaks the single-completion-port design.

**Decision:** Cross-block conflict → **flag for main-agent arbitration.** Recommend Option (a): coordinate with the WriteBack spec to add `wb_mispredict_valid[MaxThreads]`, `wb_mispredict_inst[MaxThreads]` (BranchInfoWidth), `wb_branch_taken[MaxThreads]` to WriteBack §1.9 as CallerIfcCL outputs to IEWControl. This is consistent with the IEW parent spec §2.5 ("Branch mispredict (WriteBack detects) → IEWControl.squashDueToBranch").

**Proposed spec changes (conditional on arbitration approving Option a):**

1. **WriteBack spec §1.9** — add three rows to the "WriteBack → IEW Control" outputs table:
```
| `wb_mispredict_valid[MaxThreads]` | MaxThreads | A branch resolution arrived this cycle with a mispredict. WriteBack aggregates FUPool Phase B branch completions (ADR 0009) and forwards the mispredict event to IEW Control for squash origination |
| `wb_mispredict_inst[MaxThreads]` | BranchInfoWidth | Mispredicted branch info (seqNum, tid, pc, branchType, predictedTarget, branchTaken). Valid when `wb_mispredict_valid` |
| `wb_branch_taken[MaxThreads]` | MaxThreads | Actual branch direction (valid when `wb_mispredict_valid`) |
```

2. **IEWControl §1.5** — already declares these signals (lines 74-76); no change needed once WriteBack is updated.

3. **IEWControl §5.1 (mispredict flow)** — already traces FUPool → WriteBack → `wb_mispredict_*` → IEWControl; no change needed.

---

### C3 [MEDIUM] — SC signal direction mismatch vs WriteBack spec

**Validity: VALID — cross-block conflict**

**C++ evidence:**
- `src/cpu/o3/lsq_unit.cc:905` — SC failure schedules a 1-cycle `WritebackEvent` (datapath, in WriteBack per ADR 0007 item 8).
- In gem5, the SC success/failure is determined inside the LSQ/store-writeback path (datapath). The "control" decision (retry vs. complete) is implicit — gem5 just re-issues via `replayMemInst` if SC failed.
- In the CL split, ADR 0007 item 8 explicitly assigns: WriteBack owns SC **datapath** (reservation check, result routing); IEWControl owns SC **control** (completion/fault coordination, retry). The completion/fault event must therefore flow **WriteBack → IEWControl** (event), and the retry ack must flow **IEWControl → WriteBack** (control directive).

**Spec conflict:**
- **IEWControl §1.4** (lines 62-66): `ic_sc_complete` and `ic_sc_fault` are declared as **WriteBack → IEW Control** (events). `ic_sc_retry_ack` is IEWControl → WriteBack. Logically correct direction.
- **WriteBack §1.9** (lines 140-141): `ic_sc_complete` and `ic_sc_fault` are declared as **IEW Control → WriteBack** (control directives). Direction reversed.
- WriteBack §3.5 (line 388-390) confirms: "`ic_sc_complete[tid]` IEW Control → WriteBack — Directs WriteBack to finalize an SC's writeback (success path control)."

The `ic_` prefix convention (used for all other IEWControl-driven signals: `ic_squash`, `ic_drain`, `ic_retry`) implies "IEWControl drives this." So the WriteBack spec's direction matches the naming convention but is **logically wrong** — the completion event originates in WriteBack (which performs the LL/SC reservation check), not in IEWControl.

Conversely, the IEWControl spec's direction is **logically correct** but uses the wrong prefix (`ic_` for a WriteBack-driven signal).

**Additional complication:** WriteBack §1.9 also exposes `wb_sc_result[MaxThreads]` (WriteBack → IEWControl) — "SC result datapath indication back to IEW Control (success/failure bit from LSQ)." This appears to be a **third** abstraction of the same SC outcome. The relationship between `wb_sc_result`, `ic_sc_complete` (IEWControl's view), and `ic_sc_fault` (IEWControl's view) is unclear.

**HW-friendliness:** The architecturally correct direction is WriteBack → IEWControl for the event (WriteBack performs the check and reports), and IEWControl → WriteBack for the ack (IEWControl decides retry). The naming should follow the `wb_`/`ic_` prefix convention: WriteBack-driven signals use `wb_`; IEWControl-driven signals use `ic_`.

**Deviation from gem5:** The split itself is the CL adaptation (gem5 is monolithic). Both specs have errors: WriteBack has the direction wrong; IEWControl has the prefix wrong. The fix is reconciliation, not choosing one over the other.

**Decision:** Cross-block conflict → **flag for main-agent arbitration.** Recommend reconciling both specs to:
- `wb_sc_complete[MaxThreads]` — WriteBack → IEWControl (event: `{valid, seqNum, succeeded}`)
- `wb_sc_fault[MaxThreads]` — WriteBack → IEWControl (event: `{valid, seqNum, fault}`)
- `ic_sc_retry_ack[MaxThreads]` — IEWControl → WriteBack (control directive: retry ack)
- **Remove** `wb_sc_result` (redundant with `wb_sc_complete.succeeded`) OR clearly document that `wb_sc_result` is the datapath-side raw bit and `wb_sc_complete` is the control-side event bundle. The two-abstraction split is confusing; consolidation is preferred.

**Proposed spec changes (conditional on arbitration):**

1. **IEWControl §1.4** — rename signals to use `wb_` prefix for WriteBack-driven events:
```diff
-| `ic_sc_complete` | WriteBack → IEW Control | 1 + SeqNumWidth + 1 | SC completion event: `{valid, seqNum, succeeded}` ... |
-| `ic_sc_fault` | WriteBack → IEW Control | 1 + SeqNumWidth + FaultWidth | SC fault event: `{valid, seqNum, fault}` ... |
-| `ic_sc_retry_ack` | IEW Control → WriteBack | 1 + SeqNumWidth | Retry acknowledgment ... |
+| `wb_sc_complete` | WriteBack → IEW Control | 1 + SeqNumWidth + 1 | SC completion event: `{valid, seqNum, succeeded}`. `succeeded=1` → reservation held, normal store writeback proceeds in WriteBack; `succeeded=0` → SC failure, WriteBack schedules the 1-cycle `WritebackEvent` to complete the SC with failure result (`lsq_unit.cc:905`), and signals IEW Control to drive an SC retry |
+| `wb_sc_fault` | WriteBack → IEW Control | 1 + SeqNumWidth + FaultWidth | SC fault event: `{valid, seqNum, fault}`. SC encountered a fault during store writeback; IEW Control records the fault for the in-flight SC and ensures the faulting SC reaches commit (no retry) |
+| `ic_sc_retry_ack` | IEW Control → WriteBack | 1 + SeqNumWidth | Retry acknowledgment: IEW Control has routed the failed SC through the unified retry mechanism (`replay` failure type, §3.5/§3.6); WriteBack may retire the in-flight SC tracking entry for the failed attempt |
```

2. **WriteBack §1.9 and §3.5** — update to match: rename `ic_sc_complete`/`ic_sc_fault` to `wb_sc_complete`/`wb_sc_fault` and reverse the direction (WriteBack produces these as CallerIfcCL outputs to IEWControl). Resolve the `wb_sc_result` redundancy.

---

### C4 [MEDIUM] — `bc_serialize_after_active` input has no functionality section

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:706-714` `checkStall()`: `robSquashing` and `instQueue.isFull(tid)` are the only stall sources checked at the dispatch level. Serialize-after is NOT handled by IEW's `checkStall`.
- `src/cpu/o3/inst_queue.cc` — serialize-after (`serializeAfter`) is handled inside the IQ: when a serializing instruction is in-flight, the IQ holds younger instructions not-ready via the MemDepUnit/non-spec mechanism. The IQ directly reads the serialize flag from the backward bus (Commit → IQ), not through IEW.
- `src/cpu/o3/iew.cc:1502-1512` — `nonSpecSeqNum` and `strictlyOrdered` from Commit are processed in `tick()`'s commit-driven phase; `serializeAfter` is not separately processed by IEW (it's an IQ-internal flag).

In gem5, `serializeAfter` is a Commit→IQ signal that the IQ consumes directly for its not-ready gating. IEW (monolithic) does not intermediate.

**Deviation from gem5:** The IEWControl spec §1.2 line 46 lists `bc_serialize_after_active[MaxThreads]` as an input with the description "visibility routed through IEW Control to IQ" — but gem5 routes this Commit→IQ directly, NOT through IEW. The IEWControl spec's claim that visibility is "routed through IEW Control" is a deviation that adds an unnecessary hop.

**HW-friendliness:** Direct Commit→IQ routing (gem5-faithful) is more HW-friendly — single point-to-point wire, no combinational hop through IEWControl. IEWControl doesn't need to know about serialize-after; it's purely an IQ-internal scheduling concern.

**Decision:** Purely internal — propose fix in IEWControl spec. Either (a) remove `bc_serialize_after_active` from IEWControl §1.2 (it's a direct Commit→IQ signal, not consumed by IEWControl), or (b) keep it as a pass-through but add a §3.11 section documenting it as a pure combinational passthrough with no IEWControl logic. Option (a) is cleaner and more gem5-faithful.

**Proposed spec change (Option a):**

1. **§1.2** — remove the `bc_serialize_after_active` row (line 46):
```diff
-| `bc_serialize_after_active[MaxThreads]` | MaxThreads | Combinational | A `SerializeAfter` is in-flight; IQ holds younger instructions not-ready (visibility routed through IEW Control to IQ) |
```

2. Add a note at the end of §1.2:
```diff
+> **Serialize-after handling:** `bc_serialize_after_active` is a direct Commit→IQ signal (matching gem5, where the IQ consumes `serializeAfter` directly for not-ready gating). IEW Control does not intermediate — serialize-after is an IQ-internal scheduling concern.
```

---

### C5 [MEDIUM] — `cache_unblocked` input not consumed by retry logic

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:586-590` — `IEW::cacheUnblocked()`:
  ```cpp
  void IEW::cacheUnblocked() {
      instQueue.cacheUnblocked();
  }
  ```
  IEW forwards `cacheUnblocked()` directly to the IQ.
- `src/cpu/o3/lsq.cc:226` and `lsq.cc:423` — the LSQ is the **source** of `cacheUnblocked()`:
  ```cpp
  iewStage->cacheUnblocked();   // LSQ calls IEW when D-Cache transitions blocked→unblocked
  ```
- `src/cpu/o3/inst_queue.cc:1240` — `InstructionQueue::cacheUnblocked()` wakes up instructions on the blocked list (`cachedRegals`/blocked mem insts).

In the CL split, the dataflow is: **LSQ detects D-Cache unblock → signals `cache_unblocked` to IEWControl → IEWControl forwards to IQ (and/or triggers `block`-type retry release)**. This matches ADR 0004's `block` failure type ("Held until D-cache unblocks").

**LSQ spec confirms** (§1.4 line 62): `cache_unblocked` is an LSQ→IEWControl CallerIfcCL output (one-cycle pulse).

**Gap in IEWControl spec:**
- §1.5 (status queries table) does NOT list `cache_unblocked` as an input.
- §3.5 (unified retry) mentions `block` as "Held until D-cache unblocks" but does not show:
  - The `cache_unblocked` input signal
  - The logic that releases the `block` hold when `cache_unblocked` arrives
  - The re-entry point (should trigger LSQ `load_retry` for the held instruction, or signal IQ to wake blocked instructions)

Without this, blocked memory instructions will never be re-issued — **deadlock hazard**.

**Deviation from gem5:** This is a spec incompleteness, not a deviation. The unified retry model (ADR 0004) correctly classifies `block` as one of the 5 failure types, but the spec doesn't close the loop on the unblock trigger.

**Decision:** Purely internal — propose fix in IEWControl spec (add input + logic).

**Proposed spec changes:**

1. **§1.5** — add `cache_unblocked` input row:
```diff
+| `cache_unblocked` | LSQ | 1 | One-cycle pulse when D-Cache transitions blocked→unblocked (LSQ §1.4). Triggers release of `block`-type retry holds (§3.5) |
```

2. **§3.5** — add the unblock handling to the unified retry pseudo-code:
```diff
     # Route to the selected re-entry point (combinational dispatch)
     on pending_ic_retry (committed next cycle):
         case failure_type:
             reschedule | replay:  iq.scheduleReadyInsts()    # IQ re-issues next cycle
             retry:                lsq.load_retry(inst)       # LSQ re-sends to D-cache
             block:                lsq.load_block(inst)       # LSQ holds until cache_unblocked
             defer:                datapath.execute_reentry(inst)  # FUPool/LSQ direct re-entry
+
+    # cache_unblocked releases all block-type holds (combinational @update_once)
+    on cache_unblocked:
+        # Wake IQ's blocked-memory-inst list (matches gem5 instQueue.cacheUnblocked())
+        iq.cache_unblocked()
+        # Re-send any LSQ-held blocked loads to the D-Cache
+        # (LSQ internally transitions blocked loads back to retry state)
```

3. **§1.3** — add `iq_cache_unblocked` as an IEWControl→IQ output (one-cycle pulse), or document that IEWControl calls `iq.cacheUnblocked()` via CallerIfcCL.

---

### C6 [MEDIUM] — `squash_complete` from LSQ not in interface

**Validity: VALID**

**C++ evidence:**
- gem5 does not have an explicit `squash_complete` signal — `IEW::squash(tid)` (iew.cc:438-470) calls `instQueue.squash(tid)` and `ldstQueue.squash(doneSeqNum, tid)` synchronously, and the IQ/LSQ complete their squash walks in the same call (or over multiple cycles internally, but with no explicit "complete" notification back to IEW).
- The CL LSQ spec (§1.4 line 63) introduces `squash_complete(tid)` as a **CL-spec addition** for the pipelined squash walk (LSQ §3.8/§5.3 — walks `SquashWidth` entries/cycle). This is a CL adaptation: gem5's monolithic call is replaced by a multi-cycle walk that needs a completion signal.

**LSQ spec confirms** (§1.4 line 63): `squash_complete | (tid) | IEW Control | One-cycle pulse when the multi-cycle squash walk finishes (IQ may resume issue).`

**Gap in IEWControl spec:** §1.5 does not list `squash_complete` as an input, and no §3.x section describes how IEWControl uses it. The review's suggestion (use it to know when it's safe to resume issue) is reasonable, but the question is whether IEWControl or IQ consumes it.

Looking at the LSQ spec's note ("IQ may resume issue"), the `squash_complete` is primarily for the **IQ** (to know when to resume issue after a pipelined LSQ squash walk). IEWControl may or may not need to intermediate.

**Deviation from gem5:** `squash_complete` is a CL-spec addition (gem5 has synchronous squash). The signal is needed because the CL LSQ walks squash over multiple cycles. This is a sensible HW adaptation.

**HW-friendliness:** Two options:
- (a) LSQ → IQ directly (skip IEWControl): IQ consumes `squash_complete` to resume issue. Simpler, fewer hops.
- (b) LSQ → IEWControl → IQ: IEWControl intermediates and gates the IQ resume on both LSQ squash complete AND no pending newer squash. More centralized but adds a hop.

Option (b) is safer if there can be a newer squash arriving while the LSQ is still walking an older one — IEWControl can suppress the resume. But this is an edge case.

**Decision:** Purely internal — propose fix in IEWControl spec. Add `squash_complete` as an input (LSQ→IEWControl per LSQ §1.4) and document IEWControl's role as a passthrough/gate to IQ. The interface contract with LSQ is already defined (LSQ produces it); IEWControl just needs to declare consumption.

**Proposed spec changes:**

1. **§1.5** — add `squash_complete` input row:
```diff
+| `squash_complete[MaxThreads]` | LSQ | MaxThreads | One-cycle pulse when the LSQ's multi-cycle squash walk finishes (LSQ §1.4, §3.8). IEW Control forwards/gates this to the IQ to resume issue after a pipelined squash |
```

2. **§3.3** — add a note on squash completion handling:
```diff
+> **Squash completion gating:** The LSQ's squash walk is pipelined (`SquashWidth` entries/cycle, LSQ §3.8). IEW Control receives `squash_complete[tid]` when the walk finishes and forwards `iq_squash_complete[tid]` to the IQ, gated by `not fetchRedirect[tid]` (a newer squash originating this cycle suppresses the resume). The IQ resumes issue for the thread only after `iq_squash_complete[tid]` is asserted.
```

3. **§1.3 or §1.6b** — add `iq_squash_complete[MaxThreads]` as an IEWControl→IQ output.

---

### C7 [MEDIUM] — Backward-bus squash missing seqnum field

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:446` — `ldstQueue.squash(fromCommit->commitInfo[tid].doneSeqNum, tid);` — the LSQ squash boundary seqnum comes from `fromCommit->commitInfo[tid].doneSeqNum`.
- `src/cpu/o3/iew.cc:443` — `instQueue.squash(tid)` — the IQ squash uses the IQ's internal `squashedSeqNum[tid]`, which was set earlier (e.g., at `iew.cc:482` `toCommit->squashedSeqNum[tid] = inst->seqNum` for branch mispredict, then Commit echoes it back via `doneSeqNum`).
- `src/cpu/o3/iew.cc:727-738` — `checkSignalsAndUpdate` reads `fromCommit->commitInfo[tid].squash` (the flag) but the seqnum used by `squash(tid)` is `fromCommit->commitInfo[tid].doneSeqNum` (a separate field).

So gem5's backward-bus squash carries BOTH a flag (`squash`) AND a seqnum (`doneSeqNum`). The CL spec's `bc_iew_squash[MaxThreads]` only models the flag — missing the seqnum.

**Dispatch spec also misses this** (§1.5 line 86): `bc_iew_squash[MaxThreads]` is MaxThreads bits only. But Dispatch doesn't need the seqnum (it just clears the skid buffer, no boundary). IEWControl DOES need the seqnum because it broadcasts `ic_squash_seqnum` to IQ/LSQ/FUPool which use the boundary to invalidate younger entries.

**Deviation from gem5:** Spec incompleteness. The seqnum must be communicated for IQ/LSQ/FUPool to know the squash boundary.

**Decision:** Purely internal — propose fix in IEWControl spec (add the seqnum field to the backward-bus input). The Commit spec must also expose this (cross-reference, but the field already exists in gem5's `doneSeqNum`).

**Proposed spec changes:**

1. **§1.2** — add `bc_iew_squash_seqnum` row:
```diff
 | `bc_iew_squash[MaxThreads]` | MaxThreads | Registered (`commitToIEWDelay`) | Squash request for IEW (one-shot pulse) |
+| `bc_iew_squash_seqnum[MaxThreads]` | SeqNumWidth | Registered (`commitToIEWDelay`) | Squash boundary seqNum (Commit's `doneSeqNum`). Younger instructions (seqNum > this) are invalidated by IQ/LSQ/FUPool. Carried alongside `bc_iew_squash`; valid when `bc_iew_squash[tid]` is asserted. Matches gem5 `fromCommit->commitInfo[tid].doneSeqNum` (`iew.cc:446`) |
```

2. **§3.3** — update the broadcast to use the backward-bus seqnum for Commit-originated squashes:
```diff
 on_commit_squash(tid):
     # Broadcast to all sub-blocks (combinational @update_once)
     ic_squash[tid] = 1
+    ic_squash_seqnum[tid] = bc_iew_squash_seqnum[tid]   # from Commit backward bus
```

---

### C8 [MEDIUM] — Dispatch status inputs not declared in interface

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:368-396` `isDrained()`:
  ```cpp
  bool drained = ldstQueue.isDrained() && instQueue.isDrained();
  for (ThreadID tid = 0; tid < numThreads; tid++) {
      if (!insts[tid].empty()) { drained = false; }
      if (!skidBuffer[tid].empty()) { drained = false; }
      drained = drained && dispatchStatus[tid] == Running;
  }
  ```
  The drain check reads `skidBuffer[tid].empty()` (skid empty) and `dispatchStatus[tid]` (FSM state). In gem5 these are IEW-internal; in the CL split they belong to Dispatch.

**Gap in IEWControl spec:** §3.4 (lines 287-291) reads `dispatch_skid_empty[tid]` and `dispatchStatus[tid]` in the drain readiness pseudo-code, but neither signal is declared in §1 (interface tables).

**Deviation from gem5:** CL-split adaptation. gem5's monolithic IEW reads these internally; the split requires explicit Dispatch→IEWControl status wires.

**Decision:** Purely internal — propose fix in IEWControl spec (add the inputs to §1). Coordinate with Dispatch spec to ensure it exposes these as outputs (cross-block, but low-risk since Dispatch already has `dispatchStatus` and `skidBuffer` as internal state).

**Proposed spec changes:**

1. **Add a new §1.5b (Dispatch → IEW Control: drain-status queries):**
```diff
+### 1.5b Dispatch → IEW Control: drain-status queries (Combinational)
+
+| Signal | Source | Width | Description |
+|--------|--------|-------|-------------|
+| `dispatch_skid_empty[MaxThreads]` | Dispatch | MaxThreads | Per-thread skid buffer empty (`skidBuffer[tid].empty()`). Consumed by IEW Control drain readiness (§3.4) |
+| `dispatch_status[MaxThreads]` | Dispatch | 3-bit enum × MaxThreads | Per-thread dispatch FSM state (`Running`/`Blocked`/`Unblocking`/`Squashing`/`Idle`, Dispatch §6). Consumed by IEW Control drain readiness (§3.4): drain requires `dispatchStatus[tid] in {Idle, Blocked}` |
```

2. **§3.4** — update the pseudo-code to reference the declared signals (already correct in logic; just needs the §1 declaration).

---

### C9 [LOW-MEDIUM] — `has_stores_to_wb` to Commit missing from `iew_to_commit`

**Validity: VALID — confirmed by IEW round-3 review response Issue 1.1**

**C++ evidence:**
- `src/cpu/o3/iew.hh:225-228`:
  ```cpp
  bool hasStoresToWB() { return ldstQueue.hasStoresToWB(); }
  bool hasStoresToWB(ThreadID tid) { return ldstQueue.hasStoresToWB(tid); }
  ```
  In gem5, IEW exposes `hasStoresToWB()` as a **method** that directly forwards `ldstQueue.hasStoresToWB()`. It is NOT part of the `toCommit` TimeBuffer — it is a separate method call from Commit onto the IEW stage.
- `src/cpu/o3/commit.cc:887,1133,1189` — `iewStage->hasStoresToWB(tid)` is called directly by Commit (not via a TimeBuffer field).
- `src/cpu/o3/lsq_unit.hh:359` — `bool hasStoresToWB() { return storesToWB; }` — the actual source is the LSQ's `storesToWB` counter.

**Spec conflict:**
- **IEW parent spec §3.4** (line 198): "It [IEWControl] also drives the dedicated `iew_block`/`iew_unblock` wires to Rename and `iew_has_stores_to_wb` to Commit." — assigns to IEWControl.
- **LSQ spec §1.4** (line 71): `has_stores_to_wb[tid]` — LSQ produces the raw signal (`state_storesToWB[tid] > 0`). Correctly the source.
- **IEWControl §1.1** (`iew_to_commit` bundle): does NOT list `iew_has_stores_to_wb` — correct, since it is a dedicated wire, not part of the bundle. But IEWControl does not document it as a separate output either.
- **IEWControl §3.10** (line 407): uses `lsq_has_stores_to_wb[tid]` in the Active/Idle computation — but does NOT document this signal in §1.5.

**Deviation from gem5:** The CL spec models `hasStoresToWB()` (a gem5 method call) as a dedicated point-to-point wire. This is a sensible HW-friendly adaptation (method calls become wires in RTL). The deviation makes sense.

**Decision:** Purely internal — propose fix in IEWControl spec (add the input + output declaration). The IEW parent spec's claim is correct as an overview; IEWControl just needs to ground it in interface tables. This was already flagged by the IEW round-3 review response (Issue 1.1) as "deferred to IEWControl child spec."

**Proposed spec changes:**

1. **§1.5** — add `lsq_has_stores_to_wb` input row:
```diff
+| `lsq_has_stores_to_wb[MaxThreads]` | LSQ | MaxThreads | LSQ has stores pending D-cache writeback (`state_storesToWB[tid] > 0`, LSQ §1.4). Consumed by IEW Active/Idle computation (§3.10) and forwarded to Commit as `iew_has_stores_to_wb` |
```

2. **Add a new §1.7b (IEW Control → Commit: dedicated pass-through wires):**
```diff
+### 1.7b IEW Control → Commit: dedicated pass-through wires (Combinational)
+
+| Signal | Width | Source | Description |
+|--------|-------|--------|-------------|
+| `iew_has_stores_to_wb[MaxThreads]` | MaxThreads | LSQ (`lsq_has_stores_to_wb`) | IEW/LSQ has stores pending D-cache writeback. Dedicated point-to-point wire to Commit (NOT part of `iew_to_commit` bundle), matching gem5's `iewStage->hasStoresToWB(tid)` method call (`iew.hh:225-228`, `commit.cc:887`). IEW Control pass-through (no logic) |
```

---

### C10 [LOW] — Pre-execution fault handling not addressed

**Validity: VALID (clarification needed)**

**C++ evidence:**
- ADR 0007 line 68: "C5 (pre-exec fault) → ReadOperand or IEW Control"
- In gem5, pre-execution faults (e.g., ITLB faults detected at fetch, or null-instruction faults) are detected in `executeInsts()` before `inst->execute()` (iew.cc:1168 `if (inst->isSquashed())` skip; the fault check is at iew.cc:1207,1221,1237 for translation-delayed).
- In the CL split, ReadOperand §3.2/§3.3 owns the Phase A fault/predicate checks (per the IEW round-3 review response Issue 2.2).

**Gap in IEWControl spec:** The spec doesn't mention pre-execution faults. If they're handled in ReadOperand (datapath sibling), the spec should state that explicitly to close the loop.

**Deviation from gem5:** CL-split adaptation. Pre-exec faults are a datapath concern (ReadOperand), not a control concern (IEWControl). IEWControl only handles SC faults (§3.6) because SC has a control coordination role.

**Decision:** Purely internal — propose a brief clarifying note in IEWControl spec.

**Proposed spec change** (add a note at the end of §3.6 or as a new §3.6b):
```diff
+> **Pre-execution faults (ADR 0007 item C5):** Pre-execution faults (e.g., ITLB faults, null-instruction faults detected before Phase B compute) are handled in **ReadOperand** (the Phase A datapath sibling), NOT in IEW Control. ReadOperand performs the fault check and routes faulting instructions to WriteBack's `wb_rob_update_fault` path (datapath). IEW Control only handles SC faults (§3.6) because SC has a control coordination role (retry decision). Non-SC execution faults are entirely datapath (WriteBack → ROB) and do not involve IEW Control.
```

This also closes C11 (trap/fault signaling note).

---

### C11 [LOW] — Trap/fault signaling to Commit not specified

**Validity: VALID (clarification needed, merged with C10)**

**C++ evidence:** General instruction faults (Phase B/B2) are passed through WriteBack→ROB via `wb_rob_update_fault` (WriteBack §1.8), not through IEWControl. SC faults are covered by §3.6. No gap — but a brief note avoids confusion.

**Decision:** Purely internal — merged with C10's proposed note (the note above already states "Non-SC execution faults are entirely datapath... do not involve IEW Control").

---

### C12 [LOW] — Issue width control not explicitly gated

**Validity: VALID (clarification needed)**

**C++ evidence:**
- `src/cpu/o3/inst_queue.cc` — the IQ's selector naturally stops issuing younger instructions after a squash (entries are invalidated) and stops issuing when `ic_drain` gates new dispatch.
- In gem5, there's no explicit "issue gate" signal from IEW to the IQ beyond the squash itself — the IQ's internal ready queue is the gate.

**Gap in IEWControl spec:** The spec covers `ic_drain` (gates new issue/dispatch) and `ic_squash` (invalidates younger entries) but doesn't explicitly state that issue is implicitly gated by these signals. A brief note would help readers understand that no separate "issue enable" signal is needed.

**Decision:** Purely internal — propose a brief clarifying note.

**Proposed spec change** (add to §3.3 or §3.4):
```diff
+> **Issue gating during squash/drain:** Issue is gated **implicitly** by the sub-blocks receiving `ic_squash`/`ic_drain` — there is no separate "issue enable" signal from IEW Control. During squash, the IQ's selector naturally stops issuing invalidated entries (younger than `ic_squash_seqnum`). During drain, `ic_drain` gates new dispatch (Dispatch sets `dispatchStatus = Blocked`) and the IQ stops accepting new issue requests. This matches gem5, where the IQ's ready queue is the gate (`inst_queue.cc`).
```

---

### CR1 [HIGH] — Violation squash uses wrong seqnum for squash boundary

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:1318-1337`:
  ```cpp
  DynInstPtr violator;
  violator = ldstQueue.getMemDepViolator(tid);   // violator = LOAD (lsq_unit.cc:586: memDepViolator = ld_inst)
  instQueue.violation(inst, violator);            // inst=STORE, violator=LOAD
  squashDueToMemOrder(violator, tid);             // squash boundary = violator->seqNum = LOAD seqNum
  ```
- `src/cpu/o3/iew.cc:497-520` `squashDueToMemOrder(inst, tid)`:
  ```cpp
  toCommit->squashedSeqNum[tid] = inst->seqNum;   // line 511 — inst is the violator (LOAD)
  ```
  The squash boundary seqNum is the **load's** seqNum (the younger, incorrectly-executed instruction). Instructions with seqNum > load's seqNum are squashed; the load itself is included (`includeSquashInst = true`, line 516).

**Gap in IEWControl spec:** §3.1 (line 199) sets `seqnum: violator_seqnum` where `violator_seqnum` comes from `lsq_store_violator_seqnum` (§1.5 line 78). The name `lsq_store_violator_seqnum` is ambiguous — it could be read as "the store's violator seqnum" (i.e., the store's seqnum) which would be WRONG. The squash boundary must be the **load's** seqNum.

The LSQ spec uses clearer names: `state_violator_store_seq` and `state_violator_load_seq` (LSQ §2.3 line 207). The IEWControl spec should adopt these.

**Deviation from gem5:** Spec ambiguity, not a deviation. The fix is to use the load's seqnum explicitly.

**Decision:** Purely internal — propose fix in IEWControl spec (rename + pseudo-code update). Depends on C1's interface fix (which introduces `lsq_violation_load_seqnum`).

**Proposed spec change** (§3.1 pseudo-code, after C1's interface fix):
```diff
     # Asynchronous: memory ordering violation from LSQ (sticky)
-    if lsq_store_violation:
-        violator_seqnum = lsq_store_violator_seqnum
-        candidate = {is_mispredict: 0, inst: load_info(violator_seqnum),
-                     next_pc: load_pc(violator_seqnum),   # no advance
-                     branch_taken: 0, include_inst: 1,
-                     seqnum: violator_seqnum}
+    if lsq_violation_valid[tid]:
+        candidate = {is_mispredict: 0,
+                     inst: <load info reconstructed from lsq_violation_load_seqnum[tid] + load_pc[tid]>,
+                     next_pc: lsq_violation_load_pc[tid],   # no advance — victim load's PC
+                     branch_taken: 0, include_inst: 1,
+                     seqnum: lsq_violation_load_seqnum[tid]}   # squash boundary = LOAD seqNum (younger)
         issue_squash(candidate, tid)          # → §3.2 priority resolution
-        violation_ack = 1                      # ack the sticky violation (ADR 0003)
+        violation_ack[tid] = 1                 # per-thread ack (ADR 0003, §4.5)
+        # Forward violation to IQ for StoreSet training (C1)
+        ic_violation_valid[tid] = 1
+        ic_violation_store_seqnum[tid] = lsq_violation_store_seqnum[tid]
+        ic_violation_store_pc[tid]    = lsq_violation_store_pc[tid]
+        ic_violation_load_seqnum[tid] = lsq_violation_load_seqnum[tid]
+        ic_violation_load_pc[tid]     = lsq_violation_load_pc[tid]
+        ic_violation_thread           = tid
```

---

### CR2 [HIGH] — `ic_squash` signal name collision

**Validity: VALID**

**C++ evidence:**
- gem5 avoids this collision by using different wire names: `toCommit->squash[tid]` (registered output to Commit, iew.cc:481/509) vs. `fromCommit->commitInfo[tid].squash` (registered input from Commit, iew.cc:727). These live in different TimeBuffer wires.
- In the CL spec, IEWControl §1.1 uses `ic_squash[MaxThreads]` for the registered `iew_to_commit` output (1-cycle delayed), and §1.3 uses `ic_squash[MaxThreads]` for the combinational sub-block broadcast. Same name, two physically distinct signals with different timing and different sources.

**Deviation from gem5:** CL-spec naming choice (gem5 avoids the collision). The fix is a rename for clarity; no semantic change.

**Decision:** Purely internal — propose fix in IEWControl spec (rename). This was already flagged by the IEW round-3 review response (Issue 3.3) as "deferred to IEWControl child spec."

**Proposed spec changes:**

1. **§1.1** — rename `ic_squash` → `ic_commit_squash` (and similarly for the other Commit-bound fields):
```diff
-| `ic_squash[MaxThreads]` | MaxThreads | Squash request flag (per thread) |
+| `ic_commit_squash[MaxThreads]` | MaxThreads | Squash request flag to Commit (per thread). Registered output — distinct from the combinational `ic_squash` broadcast in §1.3 |
-| `ic_squash_is_mispredict[MaxThreads]` | MaxThreads | ... |
+| `ic_commit_squash_is_mispredict[MaxThreads]` | MaxThreads | ... |
-| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | ... |
+| `ic_commit_squash_seqnum[MaxThreads]` | SeqNumWidth | ... |
```
(apply the `ic_commit_` prefix to all rows in §1.1)

2. **§1.3** — keep `ic_squash[MaxThreads]` as the combinational broadcast name, but add a disambiguating note:
```diff
+> **Naming distinction:** `ic_commit_squash` (§1.1) is the **registered** squash request TO Commit (1-cycle delay). `ic_squash` (§1.3) is the **combinational** squash broadcast WITHIN IEW to all sub-blocks. They are different signals with different sources: `ic_commit_squash` originates from squash origination (§3.1); `ic_squash` originates from squash consumption (§3.3, triggered by `bc_iew_squash`).
```

3. **Update all internal references** in §3.1–§3.3, §3.10, §4.3, §5.1–§5.3, §8 to use the renamed signals consistently.

---

### CR3 [MEDIUM] — `ic_retry` timing: combinational vs. registered

**Validity: VALID**

**C++ evidence:**
- gem5's `rescheduleMemInst`/`replayMemInst`/`retryMemInst`/`blockMemInst`/`deferMemInst` (iew.hh:178-190) all schedule re-issue for a **later** cycle (via `scheduleReadyInsts()` or `executeInsts()` event scheduling). None re-enter the same cycle.
- `deferMemInst` (`iew.cc:1207,1221,1237`) re-enters `executeInsts()` on the next Execute cycle — registered.
- All 5 failure types in gem5 re-issue on a later cycle, never combinationally same-cycle.

**Spec inconsistency:**
- §1.3 (line 56): `ic_retry` classified as "Combinational (routed)."
- §2.5 (line 165): `pending_ic_retry` is a "combinational wire ... read by `@update_ff` (Layer 5)" — i.e., committed at the clock edge.
- §4.3 (line 467): "IEW Control: unified_retry() → `pending_ic_retry`" (Phase 4) → "`@update_ff` commits `pending_ic_retry`" (Phase 1 of next cycle).
- §3.5 (line 320): "on `pending_ic_retry` (committed next cycle):" — explicitly registered.

So §1.3 is wrong; the other sections correctly describe registered timing.

**Deviation from gem5:** The registered timing matches gem5 (all re-issue is for a later cycle). The §1.3 classification is a spec error, not a deviation.

**Decision:** Purely internal — propose fix in §1.3 (and §1.3's `ic_drain` row, which has the same issue per L2).

**Proposed spec change** (§1.3):
```diff
-| `ic_retry` | RetryCmdWidth | Combinational (routed) | IQ (`scheduleReadyInsts`), LSQ (`load_retry`/`load_block`), or datapath re-entry | Unified retry command (ADR 0004). Encodes `{failure_type, inst, tid}` (§2.2) and the selected re-entry point (§3.5). Routed — not a fan-out: exactly one consumer per retry event |
+| `ic_retry` | RetryCmdWidth | Registered (1-cycle delay, routed) | IQ (`scheduleReadyInsts`), LSQ (`load_retry`/`load_block`), or datapath re-entry | Unified retry command (ADR 0004). Encodes `{failure_type, inst, tid}` (§2.2) and the selected re-entry point (§3.5). Buffered in `pending_ic_retry` (§2.5) and committed at `@update_ff`; routed — not a fan-out: exactly one consumer per retry event. All 5 failure types re-issue on a later cycle (matches gem5's `rescheduleMemInst`/`replayMemInst`/`retryMemInst`/`blockMemInst`/`deferMemInst`, none of which re-enter same-cycle) |
```

Also fix `ic_drain` in §1.3 (per L2):
```diff
-| `ic_drain[MaxThreads]` | MaxThreads | Combinational (broadcast) | Dispatch, IQ, FUPool, LSQ, ReadOperand, WriteBack | Drain-in-progress broadcast. Gates new issue/dispatch; coordinates the drained-ready query (§3.4) |
+| `ic_drain[MaxThreads]` | MaxThreads | Registered (1-cycle delay, broadcast) | Dispatch, IQ, FUPool, LSQ, ReadOperand, WriteBack | Drain-in-progress broadcast. Buffered in `pending_ic_drain` (§2.5) and committed at `@update_ff`. Gates new issue/dispatch; coordinates the drained-ready query (§3.4). Note: the CPU-driven `stalls_drain[tid]` trigger (§1.8) is combinational same-cycle, but the `ic_drain` broadcast to sub-blocks is registered |
```

---

### CR4 [MEDIUM] — `violation_ack` assertion cycle correct but pulse width not specified

**Validity: PARTIALLY VALID**

**C++ evidence:**
- gem5 uses atomic read+clear (`getMemDepViolator()` at lsq_unit.cc:415-423 clears `memDepViolator` in the same call). There is no multi-cycle "ack" in gem5.
- ADR 0003 replaces this with sticky+ack: LSQ holds `lsq_violation_valid` sticky until IEWControl asserts `violation_ack`. The LSQ clears the sticky violation in `@update_ff` when `pending_violation_ack` is received (LSQ §1.1 line 28).

**Spec gap:** §3.1 (line 201) sets `violation_ack = 1` but doesn't clarify:
1. That `violation_ack` is a **one-cycle combinational pulse** (asserted only in the cycle IEWControl detects the violation, deasserted next cycle).
2. That the LSQ's sticky clear happens in `@update_ff` (1-cycle later), so `violation_ack` is naturally deasserted once the LSQ clears the sticky violation.

The concern about "re-asserting ack on subsequent cycles while waiting for the squash to propagate" is **not a real issue** because:
- `violation_ack` is asserted in the same cycle IEWControl detects `lsq_violation_valid[tid]`.
- The LSQ clears `lsq_violation_valid[tid]` in `@update_ff` of the next cycle (when it processes `pending_violation_ack`).
- So in the next cycle, `lsq_violation_valid[tid]` is already 0, and IEWControl's `if lsq_violation_valid[tid]` guard naturally deasserts `violation_ack`.

So the behavior is correct, but the spec should state this explicitly.

**Deviation from gem5:** The sticky+ack model is the deliberate ADR 0003 adaptation (more HW-friendly than gem5's atomic read+clear). The adaptation makes sense.

**Decision:** Purely internal — propose a clarifying note.

**Proposed spec change** (add to §4.5 or §3.1):
```diff
+> **`violation_ack` pulse width:** `violation_ack[tid]` is a **one-cycle combinational pulse** asserted in the same `@update_once` cycle IEWControl detects `lsq_violation_valid[tid]`. It is NOT held for multiple cycles. The LSQ clears `lsq_violation_valid[tid]` (and the violator payload fields) in `@update_ff` of the next cycle upon processing `pending_violation_ack[tid]` (LSQ §1.1 line 28). In the next cycle, `lsq_violation_valid[tid]` is 0, so IEWControl's `if lsq_violation_valid[tid]` guard naturally deasserts `violation_ack[tid]`. There is no risk of re-asserting ack while waiting for the squash to propagate through Commit — the ack is decoupled from the squash round-trip (ADR 0003).
```

---

### CR5 [LOW-MEDIUM] — Strictly-ordered replay naming confusion: `reschedule` vs `replay`

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:1505-1507`:
  ```cpp
  if (fromCommit->commitInfo[tid].strictlyOrdered) {
      instQueue.replayMemInst(fromCommit->commitInfo[tid].strictlyOrderedLoad);
  ```
  gem5 uses `replayMemInst()` for strictly-ordered loads.
- However, the IQ spec §3.7 (line 169) exposes `rescheduleMemInst` as a separate method (for TLB miss/defer), distinct from `replayMemInst`. Both exist in the IQ's CalleeIfcCL interface.

**Spec inconsistency:** §3.7 (line 347-360) comment says "label corrected per round-2 issue C8: Commit-triggered strictly-ordered replay uses `replayMemInst`, not `rescheduleMemInst`" but the code then uses `failure_type: reschedule`. This is internally inconsistent: the comment says `replayMemInst` but the failure_type is `reschedule`.

Looking at the unified retry table (§3.5), `reschedule` and `replay` are distinct failure types:
- `reschedule` → strictly-ordered load (gated by `bc_strictly_ordered`)
- `replay` → SC failure, store writeback failure, partial-forwarding stall wakeup

Both route to `iq.scheduleReadyInsts()` (§3.5 line 322). So in the unified model, they share the re-entry point but differ in trigger.

**Deviation from gem5:** gem5 uses `replayMemInst()` for strictly-ordered loads (iew.cc:1506) and `rescheduleMemInst()` for TLB-deferred loads (different path). The unified retry model (ADR 0004) collapses these into `reschedule` (strictly-ordered) and `defer` (TLB miss) failure types. The naming choice (`reschedule` for strictly-ordered) is an ADR 0004 decision, not a gem5-faithful name.

The comment in §3.7 referencing "round-2 issue C8" is misleading because it claims the label was corrected to `replayMemInst` but then uses `reschedule`. The comment should be removed or rewritten.

**Decision:** Purely internal — propose fix (rewrite the comment to explain the ADR 0004 naming choice, or align the failure_type with the comment).

**Proposed spec change** (§3.7):
```diff
-IEW Control handles Commit's strictly-ordered load replay (was IEW §3.8 reschedule path; label corrected per round-2 issue C8: Commit-triggered strictly-ordered replay uses `replayMemInst`, not `rescheduleMemInst`). The `bc_strictly_ordered_load` signal (§1.2, one-shot) carries the load to replay; `bc_strictly_ordered` (§1.2, one-shot) gates the replay.
+IEW Control handles Commit's strictly-ordered load replay (was IEW §3.8). In gem5, this calls `instQueue.replayMemInst()` (`iew.cc:1506`). In the unified retry model (ADR 0004), this is classified as failure_type `reschedule` (distinct from `replay` which is used for SC failure / store writeback failure / partial-forwarding stall). Both `reschedule` and `replay` route to `iq.scheduleReadyInsts()` (§3.5) — the distinction is only in the trigger, not the re-entry point. The `bc_strictly_ordered_load` signal (§1.2, one-shot) carries the load to replay; `bc_strictly_ordered` (§1.2, one-shot) gates the replay.
```

---

### H1 [MEDIUM] — `load_pc(violator_seqnum)` implies CAM lookup in control block

**Validity: VALID**

**C++ evidence:**
- In gem5 (monolithic), `load_pc(violator_seqnum)` is not needed because `violator` is a `DynInstPtr` returned by `getMemDepViolator()` (lsq_unit.cc:416-422) — it carries the PC directly.
- In the CL split, IEWControl is control-only (no DynInst storage). It cannot do a CAM lookup by seqnum to obtain the PC. The PC must be an explicit field in the violation payload from LSQ.

**Spec gap:** §3.1 (line 197) calls `load_pc(violator_seqnum)` and `load_info(violator_seqnum)`, which imply a CAM/table lookup inside IEWControl. This violates the control-only invariant (§1, §8: "No datapath in IEW Control").

**Deviation from gem5:** This is a CL-split artifact — gem5's monolithic IEW has the DynInstPtr; the split requires explicit field passing. The fix is to use the payload fields directly (from C1's interface fix).

**Decision:** Purely internal — propose fix in §3.1 (already covered by C1/CR1's pseudo-code update).

**Proposed spec change:** See CR1's pseudo-code update — replace `load_pc(violator_seqnum)` / `load_info(violator_seqnum)` with `lsq_violation_load_pc[tid]` and the explicit field set. Add a clarifying note:
```diff
+> **No CAM in IEW Control:** IEW Control is a control-only block (§1, §8). The violation payload carries the load PC explicitly (`lsq_violation_load_pc[tid]`, from LSQ §1.1/§2.3) — IEW Control does NOT perform a CAM lookup by seqnum to obtain the PC. This replaces gem5's DynInstPtr-based access (`getMemDepViolator()` returns a DynInstPtr with PC embedded) with explicit field passing, per the CL-split control/datapath separation (ADR 0007).
```

---

### H2 [LOW] — Multiple simultaneous retry events — priority assumption

**Validity: PARTIALLY VALID**

**C++ evidence:**
- In gem5, the 5 retry paths are called from different points in `executeInsts()` and `tick()`. They don't fire simultaneously in the same cycle from the same trigger source — but multiple different failure types could theoretically fire in the same cycle (e.g., an SC failure in WriteBack + a D-cache NAK from LSQ).
- gem5 handles this implicitly because each path is a separate method call that schedules its own re-issue event; there's no central "retry arbiter."

**Spec gap:** §2.2 (line 142) says "One retry entry is live per in-flight retry event" and "no persistent retry queue." §3.5's pseudo-code uses `for each failure_event` which implies sequential processing but doesn't define priority if multiple fire in the same cycle.

In practice, the unified retry's `pending_ic_retry` is a single slot (§2.5 line 165) — only one retry command per cycle. If multiple failure events fire simultaneously, one must win.

**Deviation from gem5:** The single-slot `pending_ic_retry` is a CL simplification (gem5 allows multiple concurrent re-issue events). This is acceptable if at most one retry event fires per cycle per thread, but the spec should state the priority.

**Decision:** Purely internal — propose a priority clarification.

**Proposed spec change** (add to §2.2 or §3.5):
```diff
+> **Single retry per cycle per thread:** `pending_ic_retry` is a single slot (§2.5) — at most one retry command is committed per cycle. If multiple failure events fire in the same cycle for the same thread, priority is (highest → lowest): (1) `defer` (TLB miss — translation must complete before any re-issue), (2) `block` (D-cache blocked — holds until unblock), (3) `retry` (D-cache NAK — re-send), (4) `reschedule` (strictly-ordered load), (5) `replay` (SC failure / partial-forwarding). Lower-priority events are dropped and re-raised by their source (LSQ/IQ/WriteBack) in the next cycle if still pending. This matches gem5's behavior where each failure path independently schedules its own re-issue event — the priority is implicit in the C++ call ordering.
```

---

### H3 [LOW] — Multi-bit `DynInstWidth` payload on retry command

**Validity: VALID (clarification)**

**Spec gap:** §1.3 (line 56) classifies `ic_retry` as "Combinational (routed)" (now updated to "Registered (routed)" per CR3). The payload is `RetryCmdWidth = 3 + DynInstWidth + ThreadIdWidth` (§7 line 681) — wide. The spec should note that this is routed (point-to-point to exactly one consumer), not broadcast, to minimize fan-out.

**Decision:** Purely internal — propose a clarifying note (already partially covered by CR3's updated text).

**Proposed spec change:** The CR3 fix already adds "routed — not a fan-out: exactly one consumer per retry event." No further change needed.

---

### L1 [HIGH] — Signal name collision `ic_squash` (duplicate of CR2)

**Validity: VALID — see CR2.** Same issue, same fix.

---

### L2 [MEDIUM] — `ic_drain` labeled combinational but pending buffer implies registered

**Validity: VALID — see CR3.** The CR3 fix already addresses `ic_drain` timing. No separate fix needed.

---

### L3 [LOW] — No References section

**Validity: VALID (minor)**

**Spec gap:** The spec has no §7 References section (§7 is Design Parameters). ADRs are listed in the header but not consolidated.

**Decision:** Purely internal — propose adding a brief references section (or rename §7 to §8 and add §7 References). Low priority.

**Proposed spec change** (add a brief references note at the end of the header or as a new section):
```diff
+> **References:** ADRs 0003 (sticky+ack violation), 0004 (unified memory retry), 0007 (IEW control/datapath split), 0009 (FUPool completion via WriteBack); gem5 `src/cpu/o3/iew.hh`, `iew.cc`, `lsq_unit.hh`, `lsq_unit.cc`, `inst_queue.cc`; sibling specs (Dispatch, IQ, LSQ, WriteBack, FUPool); IEW parent spec.
```

---

### L4 [LOW] — `ic_drain` per-thread vs. global ambiguity

**Validity: PARTIALLY VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:368-396` `isDrained()` iterates over all threads — drain is checked per-thread but the CPU's drain FSM is global.
- In gem5, `stalls_drain` is per-thread (SMT-aware), but in practice for single-thread configs it's effectively global.

**Spec gap:** §1.8 has `stalls_drain[tid]` (per-thread) and §1.3 has `ic_drain[MaxThreads]` (per-thread). But drain is typically a global CPU operation. The per-thread granularity is fine for SMT but should be clarified.

**Decision:** Purely internal — propose a clarifying note.

**Proposed spec change** (add to §1.8 or §3.4):
```diff
+> **Per-thread vs. global drain:** `stalls_drain[tid]` and `ic_drain[MaxThreads]` are per-thread signals (SMT-aware). In single-thread configs, only `tid=0` is active and drain is effectively global. In SMT configs, each thread drains independently — the CPU's drain FSM advances only when ALL active threads report `drained[tid]=1`. This matches gem5's `isDrained()` which iterates over all threads (`iew.cc:373`).
```

---

### L5 [LOW] — `load_retry`/`load_block` argument format inconsistency

**Validity: VALID (minor)**

**C++ evidence:**
- LSQ §1.4 (line 60-61): `load_retry(seqnum, tid)` and `load_block(seqnum, tid)` — CallerIfcCL methods taking seqnum + tid.
- IEWControl §3.5 (line 323-324): `lsq.load_retry(inst)` and `lsq.load_block(inst)` — passes the full `inst` payload.

**Spec gap:** Argument format mismatch. IEWControl has the full retry state (`{failure_type, inst, tid}` from §2.2) but LSQ expects `(seqnum, tid)`. IEWControl should extract `seqnum` from `inst` (or from the retry state).

**Decision:** Purely internal — propose a clarifying note.

**Proposed spec change** (§3.5):
```diff
     on pending_ic_retry (committed next cycle):
         case failure_type:
             reschedule | replay:  iq.scheduleReadyInsts()    # IQ re-issues next cycle
-            retry:                lsq.load_retry(inst)       # LSQ re-sends to D-cache
-            block:                lsq.load_block(inst)       # LSQ holds until cache_unblocked
+            retry:                lsq.load_retry(inst.seqnum, inst.tid)   # LSQ re-sends to D-cache (LSQ §1.4 expects seqnum+tid)
+            block:                lsq.load_block(inst.seqnum, inst.tid)   # LSQ holds until cache_unblocked (LSQ §1.4 expects seqnum+tid)
             defer:                datapath.execute_reentry(inst)  # FUPool/LSQ direct re-entry
```

---

## Cross-Block Conflicts

The following issues require **main-agent arbitration** because they involve interface contracts with sibling specs that cannot be resolved unilaterally in the IEWControl spec:

### Conflict 1: Pre-flagged 3.2 — `ic_squash` vs `bc_iew_squash` for Dispatch skid clear

**Status: Independently verified — recommend Option A (align IEWControl with Dispatch).**

**gem5 evidence (decisive):**
- `iew.cc:727-738` `checkSignalsAndUpdate()`: `if (fromCommit->commitInfo[tid].squash) { squash(tid); ... dispatchStatus[tid] = Squashing; ... }` — Dispatch's skid clear + FSM transition is driven **directly** by `fromCommit->commitInfo[tid].squash` (= `bc_iew_squash`), NOT by any IEWControl intermediary.
- `iew.cc:438-470` `IEW::squash(tid)`: clears skidBuffer in the same `checkSignalsAndUpdate` path.
- `iew.cc:741-747`: `fromCommit->commitInfo[tid].robSquashing` similarly drives the held-`Squashing` state directly.

**Spec conflict:**
- **Dispatch spec** (§1.4 line 65, §1.5 line 86, §3.3 line 230-232): `bc_iew_squash` drives skid clear directly; `ic_squash` is "for sub-block synchronization." **gem5-faithful.**
- **IEWControl spec** (§1.3 line 54, §3.3 line 256): `ic_squash` broadcast drives "Dispatch: skidBuffer[tid].clear(); dispatchStatus[tid] = Squashing." **Deviates from gem5** — routes through IEWControl's combinational `on_commit_squash()`.

**HW-friendliness comparison:**
- **Dispatch's design (Option A):** `bc_iew_squash` → Dispatch skid clear (direct, single wire). `bc_iew_squash` → IEWControl → `ic_squash` → IQ/LSQ/FUPool/ReadOperand/WriteBack (re-broadcast). The time-critical skid-clear path is a single point-to-point wire from the backward bus, no intermediate logic. **More HW-friendly** — no timing closure hazard.
- **IEWControl's design (Option B):** `bc_iew_squash` → IEWControl → `ic_squash` → all sub-blocks including Dispatch. Adds a combinational hop through IEWControl for the time-critical skid-clear path. Couples Dispatch's squash response to IEWControl's combinational logic depth.

**Deviation assessment:** IEWControl's claim is the deviation. It does NOT make sense as a HW adaptation — it adds combinational depth without benefit. The centralized-broadcast argument is weak because IQ/LSQ/FUPool/ReadOperand/WriteBack can still receive `ic_squash` from IEWControl; only Dispatch's skid clear needs the direct `bc_iew_squash` path for timing.

**Conclusion:** I concur with the IEW round-3 review response's conclusion. **Dispatch is gem5-faithful and more HW-friendly.** IEWControl should be updated to remove Dispatch from the `ic_squash` consumer list for skid clear.

**Proposed spec change (in IEWControl spec):**

1. **§1.3** — remove Dispatch from the `ic_squash` consumer list (or annotate it):
```diff
-| `ic_squash[MaxThreads]` | MaxThreads | Combinational (broadcast) | Dispatch, IQ, FUPool, LSQ, ReadOperand, WriteBack | Squash-in-progress broadcast. Drives per-block squash: IQ invalidates younger entries, LSQ invalidates younger entries (committed stores survive), FUPool eager-frees in-flight FUs younger than seqNum, Dispatch clears skid + enters `Squashing`, WriteBack filters squashed in-flight entries. Carries `ic_squash_seqnum` (§1.1) as the boundary |
+| `ic_squash[MaxThreads]` | MaxThreads | Combinational (broadcast) | IQ, FUPool, LSQ, ReadOperand, WriteBack | Squash-in-progress broadcast. Drives per-block squash: IQ invalidates younger entries, LSQ invalidates younger entries (committed stores survive), FUPool eager-frees in-flight FUs younger than seqNum, WriteBack filters squashed in-flight entries. Carries `ic_squash_seqnum` (§1.3 broadcast seqnum, from `bc_iew_squash_seqnum` per §3.3) as the boundary. **Note:** Dispatch consumes `bc_iew_squash` directly for its time-critical skid-buffer clear + FSM `Squashing` transition (see Dispatch §1.5) — it does NOT consume `ic_squash` for skid clear (preserves gem5 dispatch timing, `iew.cc:727-738`). `ic_squash` may still be used by Dispatch for sub-block synchronization. |
```

2. **§3.3** — update the consumer list:
```diff
     # Each consumer acts on the broadcast:
-    #   Dispatch:    skidBuffer[tid].clear(); dispatchStatus[tid] = Squashing
+    #   Dispatch:    (consumes bc_iew_squash directly for skid clear + FSM Squashing — see Dispatch §1.5, §3.3; NOT driven by ic_squash)
     #   IQ:          instQueue.squash(squashedSeqNum)         — invalidate younger entries
     #   LSQ:         ldstQueue.squash(squashedSeqNum)         — invalidate younger entries (committed stores survive)
     #   FUPool:      fuPool.squash(squashedSeqNum)            — eager-free in-flight FUs younger than seqNum
     #   ReadOperand: flush younger operand reads in flight to FUPool
     #   WriteBack:   filter out squashed in-flight entries (do not writeback, do not wake dependents)
```

### Conflict 2: C2 — WriteBack spec missing mispredict signals

**Status: Cross-block conflict — flag for main-agent arbitration.**

IEWControl §1.5 requires `wb_mispredict_valid/inst/branch_taken` from WriteBack, but WriteBack §1.9 does not expose them. Recommend Option (a): add the three signals to WriteBack §1.9 as CallerIfcCL outputs to IEWControl. See C2 above for details.

### Conflict 3: C3 — SC signal direction reversed between IEWControl and WriteBack

**Status: Cross-block conflict — flag for main-agent arbitration.**

IEWControl §1.4 and WriteBack §1.9 disagree on the direction of `ic_sc_complete`/`ic_sc_fault`. Recommend reconciling to `wb_sc_complete`/`wb_sc_fault` (WriteBack→IEWControl events) + `ic_sc_retry_ack` (IEWControl→WriteBack). Also resolve the `wb_sc_result` redundancy. See C3 above for details.

### Conflict 4: C7 — `bc_iew_squash_seqnum` not in any spec's backward-bus interface

**Status: Cross-block (Commit ↔ IEWControl ↔ Dispatch).**

IEWControl needs `bc_iew_squash_seqnum` (the squash boundary seqnum from Commit). Dispatch §1.5 also doesn't list it (but doesn't need it — skid clear doesn't use a boundary). The Commit spec must expose `doneSeqNum` as `bc_iew_squash_seqnum` on the backward bus. This is a three-way interface reconciliation:
- Commit spec: expose `bc_iew_squash_seqnum[MaxThreads]` (registered, `commitToIEWDelay`)
- IEWControl spec: add `bc_iew_squash_seqnum` to §1.2 (per C7 fix above)
- Dispatch spec: no change needed (doesn't consume the seqnum)

**Decision:** Flag for main-agent arbitration (Commit spec must be updated to expose the seqnum). The IEWControl-side fix is internal (per C7).

### Conflict 5: C9 — `iew_has_stores_to_wb` ownership (parent spec vs IEWControl vs LSQ)

**Status: Cross-block — but already resolved by IEW round-3 review response Issue 1.1.**

The IEW parent spec §3.4 (line 198) says IEWControl drives `iew_has_stores_to_wb` to Commit. The LSQ spec §1.4 (line 71) exposes `has_stores_to_wb` as an LSQ status output. The IEWControl spec §1.1 doesn't list it. The IEW round-3 review response (Issue 1.1) already analyzed this and concluded: the gap is in IEWControl's interface tables (add `lsq_has_stores_to_wb` as input + `iew_has_stores_to_wb` as dedicated output). See C9 above for the proposed fix.

**No new arbitration needed** — the IEW round-3 response already deferred this to IEWControl, and my proposed fix is consistent with that deferral.

---

## Summary Table

| ID | Severity | Validity | Decision | Block |
|----|----------|----------|----------|-------|
| C1 | HIGH | VALID | Internal | IEWControl (interface + pseudo-code) |
| C2 | HIGH | VALID | **Cross-block** | IEWControl ↔ WriteBack |
| C3 | MEDIUM | VALID | **Cross-block** | IEWControl ↔ WriteBack |
| C4 | MEDIUM | VALID | Internal | IEWControl (remove or passthrough) |
| C5 | MEDIUM | VALID | Internal | IEWControl (add input + logic) |
| C6 | MEDIUM | VALID | Internal | IEWControl (add input + gating) |
| C7 | MEDIUM | VALID | **Cross-block** | IEWControl ↔ Commit (seqnum exposure) |
| C8 | MEDIUM | VALID | Internal | IEWControl (add Dispatch inputs) |
| C9 | LOW-MEDIUM | VALID | Internal (deferred from IEW review) | IEWControl (add input + output) |
| C10 | LOW | VALID | Internal | IEWControl (clarifying note) |
| C11 | LOW | VALID | Internal (merged with C10) | IEWControl (clarifying note) |
| C12 | LOW | VALID | Internal | IEWControl (clarifying note) |
| CR1 | HIGH | VALID | Internal | IEWControl (pseudo-code, depends on C1) |
| CR2 | HIGH | VALID | Internal | IEWControl (rename) |
| CR3 | MEDIUM | VALID | Internal | IEWControl (timing classification) |
| CR4 | MEDIUM | PARTIALLY VALID | Internal | IEWControl (clarifying note) |
| CR5 | LOW-MEDIUM | VALID | Internal | IEWControl (rewrite comment) |
| H1 | MEDIUM | VALID | Internal | IEWControl (covered by C1/CR1) |
| H2 | LOW | PARTIALLY VALID | Internal | IEWControl (priority clarification) |
| H3 | LOW | VALID | Internal | IEWControl (covered by CR3) |
| L1 | HIGH | VALID | Internal (duplicate of CR2) | IEWControl |
| L2 | MEDIUM | VALID | Internal (duplicate of CR3) | IEWControl |
| L3 | LOW | VALID | Internal | IEWControl (add references) |
| L4 | LOW | PARTIALLY VALID | Internal | IEWControl (clarifying note) |
| L5 | LOW | VALID | Internal | IEWControl (argument format) |
| 3.2 (pre-flagged) | MEDIUM | VALID | **Cross-block** | IEWControl ↔ Dispatch (recommend Option A: align with Dispatch) |

**Totals:**
- **26 issues** (24 from review + 1 pre-flagged cross-block conflict + L1/L2 duplicates of CR2/CR3)
- **20 VALID, 3 PARTIALLY VALID, 0 INVALID**
- **5 cross-block conflicts** requiring main-agent arbitration: 3.2 (ic_squash vs bc_iew_squash), C2 (mispredict signals), C3 (SC direction), C7 (bc_iew_squash_seqnum), C9 (has_stores_to_wb — already deferred from IEW review)
- **21 internal fixes** in IEWControl spec

**Highest-priority fixes (HIGH severity, must fix before implementation):**
1. C1 + CR1 + H1: Expand violation payload to 5 fields + forward to IQ for StoreSet training + use load_seqnum as squash boundary (single coordinated fix)
2. C2: Add mispredict signals to WriteBack spec (cross-block)
3. CR2 + L1: Rename `ic_squash` to disambiguate registered Commit-bound vs combinational broadcast

**Medium-priority fixes (should fix before implementation):**
4. 3.2: Align IEWControl with Dispatch for skid-clear trigger (cross-block, recommend Option A)
5. C3: Reconcile SC signal direction/naming with WriteBack (cross-block)
6. C5: Add `cache_unblocked` input + release logic (deadlock hazard if unfixed)
7. C7: Add `bc_iew_squash_seqnum` (cross-block with Commit)
8. C8: Add Dispatch status inputs to interface table
9. CR3 + L2: Fix `ic_retry`/`ic_drain` timing classification

The architectural direction (control-only IEWControl per ADR 0007, sticky+ack per ADR 0003, unified retry per ADR 0004) is sound. The fixes are interface-table additions, renames, and pseudo-code updates — not redesigns. Once the 5 cross-block conflicts are arbitrated and the HIGH-severity issues are fixed, the spec should be implementation-ready.

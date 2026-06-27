# IEW CL Spec — Round 3 Review Response

> Response to: `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3e_3/IEW_review.md` (round-3 review, dated 2026-06-26)
> CL spec under review: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md` (~381 lines, parent overview per ADR 0007)
> Evidence base: gem5 C++ (`src/cpu/o3/iew.hh`, `iew.cc`, `lsq_unit.hh`, `commit.cc`); ADRs 0001/0002/0003/0004/0006/0007/0008/0009; child specs (Dispatch, IQ, IEWControl, ReadOperand, FUPool, LSQ, WriteBack); parent `O3_Execution_Spec.md`; `CONTEXT.md`

---

## Verdict

**Minor revision needed — accept all issues with the modifications noted below.** The review is technically rigorous and well-evidenced. Of the 9 issues:

- **5 are VALID and fixable in the IEW overview** (2.1, 2.2, 2.3, 3.1, 3.4) — these are purely internal to the IEW parent spec.
- **1 is a VALID cross-block conflict requiring main-agent arbitration** (3.2: `ic_squash` vs `bc_iew_squash` for Dispatch skid clear) — recommend Option A (update IEW + IEWControl to match Dispatch).
- **2 are VALID but deferred to the IEWControl child spec** (1.1, 3.3) — the IEW overview is correct; the gap is in IEWControl's interface tables.
- **1 is VALID but needs no IEW-level fix** (1.2 — activity/wakeCPU coverage is appropriate at overview level).
- **2 are minor conciseness observations** (5.1 partially valid; 5.4 informational, no fix).

Because IEW is a **parent overview** (not a leaf block), the round-2 rewrite correctly defers interface tables, state, and pseudo-code to child specs. Several review issues surface at the overview level but their fix lives in a child spec — those are explicitly called out as "deferred."

The review's overall positive observations (ADR 0007 compliance, phased execution assignment, canonical Phase C ordering, squash priority, FUPool→WriteBack→IQ routing, wakeup-select critical path) are confirmed accurate against gem5 C++ and the ADRs.

---

## Issue-by-Issue Analysis

### Issue 2.1 [MEDIUM] — Execute stage latency formula incorrect

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:111` — `fromIssue = issueToExecQueue.getWire(-issueToExecuteDelay);` confirms `issueToExecuteDelay` is the **pipeline register depth** between Issue and Execute (the depth of the `iq_to_exec` / `issueToExecQueue` TimeBuffer), not the duration of the Execute stage itself.
- `src/cpu/o3/iew.hh:322-325` — `TimeBuffer<IssueStruct> issueToExecQueue;` and `fromIssue` wire — `issueToExecuteDelay` indexes backwards into the TimeBuffer, which is pipeline-register semantics.
- `src/cpu/o3/iew.cc:1266` — `inst->execute();` inside `executeInsts()` — the Execute stage body runs the FU compute, whose duration is `opLatency` (per FUPool ADR 0002) or D-Cache latency (per LSQ §4.1).
- ReadOperand §4.1 correctly decomposes: "Execute (Phase A complete + handoff): `issueToExecuteDelay` after Issue" (entry delay) and separately notes Phase B takes `opLatency` cycles (stage duration).

The IEW §5.1 formula `issueToExecuteDelay + RF_READ_LATENCY` for the Execute stage "Cycles" column is wrong on two counts:
1. It conflates **entry delay from Issue** (`issueToExecuteDelay`) with **stage duration** (variable: `opLatency` for FUPool, D-Cache latency for LSQ).
2. It double-counts `RF_READ_LATENCY` — Phase A read (`RF_READ_LATENCY`) **overlaps** with the `issueToExecuteDelay` pipeline register traversal (ReadOperand §4.2: "Phase A latency = `RF_READ_LATENCY`... the `iq_to_exec` pipeline register carries the instruction + packaged operands from Issue to Execute"). They are not additive.

With defaults (`RF_READ_LATENCY=0`, `issueToExecuteDelay=1`) the formula yields 1, which happens to mask the bug for single-cycle ALU ops but breaks for multi-cycle ops (e.g., IntMult at opLatency=3) and for loads (D-Cache hit latency).

**Deviation from gem5:** The formula itself is a CL-spec invention (gem5 has no such table); the bug is an internal spec error, not a gem5 deviation.

**Decision:** Purely internal — propose fix in IEW overview.

**Proposed spec change** (§5.1 line 274):

```diff
-| **Execute** | `issueToExecuteDelay + RF_READ_LATENCY` | Phase B (FUPool compute) / Phase B2 (LSQ D-Cache) | FUPool + LSQ |
+| **Execute** | variable: `opLatency` (FUPool Phase B) or D-Cache latency (LSQ Phase B2) | Phase B (FUPool compute) / Phase B2 (LSQ D-Cache) | FUPool + LSQ |
```

And add a footnote under the table clarifying the entry delay vs. stage duration distinction:

> **Entry delay vs. stage duration:** `issueToExecuteDelay` is the latency from Issue to Execute **entry** (the `iq_to_exec` pipeline register depth, see ReadOperand §4.1). `RF_READ_LATENCY` overlaps with this entry delay (Phase A read happens inside the pipeline register traversal). The Execute **stage duration** is variable: `opLatency` cycles for FUPool compute (ADR 0002), `DCACHE_HIT_CYCLES` (hit) or variable (miss) for LSQ loads, combinational for stores/AMO. See ReadOperand §4.1–4.3 for the authoritative Phase A→B timing decomposition.

---

### Issue 2.2 [LOW] — `defer` re-entry uses legacy `executeInsts()` name

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:1137-1138` — `void IEW::executeInsts()` is the gem5 C++ monolithic method that runs Phase A fault check, predicate check, and `inst->execute()` (iew.cc:1265-1273, 1266).
- `src/cpu/o3/iew.cc:1207,1221,1237` — `instQueue.deferMemInst(inst)` is called from inside `executeInsts()` when `isTranslationDelayed()` — confirming the `defer` path in gem5 re-enters `executeInsts()` (the same monolithic function) on the next Execute cycle.
- In the CL split (ADR 0007), `executeInsts()` is decomposed: Phase A → ReadOperand, Phase B → FUPool, Phase B2 → LSQ, fault/predicate checks → ReadOperand §3.2/§3.3. There is no `executeInsts()` function in the CL model.

IEWControl §3.5 (line 307) correctly states the `defer` re-entry point as: "Direct re-entry into the execute datapath (next Execute cycle). Bypasses `scheduleReadyInsts` — re-enters the execute path (now FUPool/LSQ datapath) directly."

The IEW overview §2.6 line 164 (`executeInsts()` direct re-entry) contradicts IEWControl's correct description and references a function that does not exist in the split architecture.

**Deviation from gem5:** This is an adaptation to the CL split — gem5's `executeInsts()` no longer exists as a single function. The IEW overview's reference to it is a leftover from the monolithic spec, not a deliberate gem5-faithfulness choice.

**Decision:** Purely internal — propose fix in IEW overview.

**Proposed spec change** (§2.6 line 164):

```diff
-| `defer` | TLB miss / translation deferred | `executeInsts()` direct re-entry |
+| `defer` | TLB miss / translation deferred | FUPool/LSQ datapath direct re-entry (bypasses IQ `scheduleReadyInsts`); see IEWControl §3.5 |
```

---

### Issue 2.3 [LOW] — Branch mispredict detection attribution imprecise

**Validity: VALID (minor)**

**C++ evidence:**
- `src/cpu/o3/iew.cc:1266` — `inst->execute();` — in gem5, branch computation happens inside `executeInsts()` via the monolithic `inst->execute()` call. The mispredict is detected at iew.cc:1288-1289 by reading `inst->mispredicted()` after execute.
- In the CL split (ADR 0006 + ADR 0009): branch compute is in FUPool Phase B (`inst.compute()` via pyisa dispatch); the result + mispredict flag route FUPool→WriteBack (ADR 0009); WriteBack aggregates and produces `wb_mispredict_valid` to IEWControl (IEWControl §1.5, §3.1).
- IEWControl §3.1 (line 179) is precise: "`wb_mispredict_valid[tid]` from WriteBack (which aggregates FUPool Phase B branch completions per ADR 0009)".
- IEW overview §2.5 line 141 says "Branch mispredict (WriteBack detects)" — this omits that the actual compute is in FUPool.

The IEW overview's wording is directionally correct (WriteBack is the signal source IEWControl consumes) but imprecise about where the compute happens. A reader unfamiliar with ADR 0009 might infer WriteBack performs the branch computation.

**Deviation from gem5:** This is a CL-split adaptation (FUPool owns Phase B per ADR 0006; WriteBack aggregates per ADR 0009). The IEW overview should reflect the ADR 0009 routing explicitly, as IEWControl §3.1 already does.

**Decision:** Purely internal — propose fix in IEW overview.

**Proposed spec change** (§2.5 line 141):

```diff
-    Branch mispredict (WriteBack detects) → IEWControl.squashDueToBranch
+    Branch mispredict (FUPool computes → WriteBack aggregates via ADR 0009) → IEWControl.squashDueToBranch
```

---

### Issue 3.1 [MEDIUM] — Monolithic fallback wording ambiguous about FUPool ownership

**Validity: VALID**

**C++ evidence:**
- `src/cpu/o3/iew.cc:1266` — `inst->execute();` — in gem5, IEW itself calls `inst->execute()` (the monolithic path). This is the wording CONTEXT.md explicitly says to avoid.
- `src/cpu/pyo3/docs/changes/o3_execute/CONTEXT.md:54` — `_Avoid_: "FUPool is pure allocation", "IEW calls inst->execute()"` — confirmed verbatim.
- In the CL split (ADR 0006 + ADR 0007): FUPool owns Phase B compute, including the monolithic fallback. ReadOperand §3.1 note (line 190) states: "ReadOperand hands them to FUPool/LSQ with a `monolithic` flag indicating FUPool should call `inst.execute(xc)` rather than the pyisa dispatch table." So the fallback is **inside FUPool**, triggered by a flag from ReadOperand.
- O3_Execution_Spec §3.3.2 confirms: the fallback path is `inst.execute(xc, trace_data)` called by the execute stage, which in the CL split is FUPool.

The IEW §4.4 line 258 ("fall back to the monolithic `inst.execute(xc)` path") and §6 line 342 ("incompatible categories fall back to monolithic `inst.execute(xc)`") do not specify that the fallback is **inside FUPool**. A reader could interpret this as IEW itself calling `inst.execute(xc)`, which (a) violates CONTEXT.md's explicit "avoid" guidance and (b) contradicts ADR 0007's control/datapath split (IEW is control-only; it has no datapath, so it cannot call `inst.execute(xc)`).

**Deviation from gem5:** This is a CL-split adaptation. The fix makes the spec consistent with the ADR 0007 split and CONTEXT.md.

**Decision:** Purely internal — propose fix in IEW overview (two locations).

**Proposed spec change 1** (§4.4 line 258):

```diff
-Instructions whose `compute()` is impure fall back to the monolithic `inst.execute(xc)` path: `CSR`, `SYSTEM_PRIV`, ... [category list]. Atomics route via async LSQ writeback like loads (not synchronous `setExecuted`). SC instructions defer `setExecuted()` to store writeback (LL/SC reservation check).
+Instructions whose `compute()` is impure fall back to the monolithic `inst.execute(xc)` path **inside FUPool** (ReadOperand hands off with a `monolithic` flag; FUPool calls `inst.execute(xc)` instead of the pyisa `inst.compute()` dispatch — see ReadOperand §3.1, FUPool §3.2, ADR 0006): `CSR`, `SYSTEM_PRIV`, ... [category list]. Atomics route via async LSQ writeback like loads (not synchronous `setExecuted`). SC instructions defer `setExecuted()` to store writeback (LL/SC reservation check).
```

**Proposed spec change 2** (§6 line 342):

```diff
-| `UsePhasedExecution` | `true` | Enable phased execution; incompatible categories fall back to monolithic `inst.execute(xc)` |
+| `UsePhasedExecution` | `true` | Enable phased execution; incompatible categories use monolithic `inst.execute(xc)` **inside FUPool** (ReadOperand sets the `monolithic` handoff flag) |
```

---

### Issue 3.2 [MEDIUM] — Cross-spec inconsistency: `ic_squash` vs `bc_iew_squash` for Dispatch skid clear

**Validity: VALID — cross-block conflict requiring main-agent arbitration**

**C++ evidence:**
- `src/cpu/o3/iew.cc:717-738` — `IEW::checkSignalsAndUpdate(ThreadID tid)`:
  ```cpp
  if (fromCommit->commitInfo[tid].squash) {
      squash(tid);
      ...
      dispatchStatus[tid] = Squashing;
      fetchRedirect[tid] = false;
      return;
  }
  ```
  The trigger for skid clear + `dispatchStatus = Squashing` is `fromCommit->commitInfo[tid].squash` — the **direct backward-bus signal from Commit**, not a control-plane broadcast from any "IEW Control" intermediary.
- `src/cpu/o3/iew.cc:741-747` — `fromCommit->commitInfo[tid].robSquashing` similarly drives the held-`Squashing` state directly.
- `src/cpu/o3/iew.cc:728` — `squash(tid)` calls `skidBuffer[tid].clear()` (iew.cc:455-466 region) — the skid clear is in the same `checkSignalsAndUpdate` path, triggered by `fromCommit->commitInfo[tid].squash`.

In CL terms, `fromCommit->commitInfo[tid].squash` = `bc_iew_squash`. So **gem5 is unambiguous: Dispatch skid clear is driven by the backward-bus signal from Commit directly**, not by any control-plane broadcast.

**Spec conflict:**
- **Dispatch spec** (§1.4 line 65, §1.5 line 86): claims `bc_iew_squash` drives skid clear directly; `ic_squash` is used only for "sub-block synchronization." This matches gem5 C++.
- **IEWControl spec** (§1.3 line 54, §3.3 line 256): claims `ic_squash` broadcast drives "Dispatch: skidBuffer[tid].clear(); dispatchStatus[tid] = Squashing." This is a deviation from gem5 — it routes the signal through IEWControl's combinational `on_commit_squash()` logic before reaching Dispatch.
- **IEW overview** (§2.5 line 147): propagates IEWControl's claim: "`bc_iew_squash → IEWControl → ic_squash broadcast → ... + Dispatch.skidClear`".

Functionally, since `ic_squash` is combinationally derived from `bc_iew_squash` in IEWControl's `on_commit_squash()` (same cycle), there is no behavioral bug. But the specs contradict each other on the actual trigger signal.

**HW-friendliness comparison:**
- **Dispatch's design (Option A):** `bc_iew_squash` drives skid clear directly. Avoids a combinational path through IEWControl for the time-critical skid-clear signal. Matches gem5 C++ (where `checkSignalsAndUpdate` reads `fromCommit` directly). This is the more HW-friendly design: the skid-clear path is a single point-to-point wire from the backward bus, no intermediate logic.
- **IEWControl's design (Option B):** `ic_squash` broadcast drives skid clear. Adds a combinational hop through IEWControl's `on_commit_squash()` (which derives `ic_squash` from `bc_iew_squash`). This couples Dispatch's time-critical squash response to IEWControl's combinational logic depth, which is a timing closure hazard in RTL.

**Deviation from gem5:** IEWControl's claim is the deviation; Dispatch's claim is gem5-faithful. The deviation does not make sense for the time-critical skid-clear path — it adds combinational depth without benefit. IEWControl's broadcast is still needed for the other consumers (IQ, LSQ, FUPool, ReadOperand, WriteBack), just not for Dispatch's skid clear.

**Decision:** Cross-block conflict → **flag for main-agent arbitration.** Recommend **Option A** (update IEW + IEWControl to match Dispatch): Dispatch skid clear is driven by `bc_iew_squash` directly; `ic_squash` broadcast drives the other sub-blocks (IQ, LSQ, FUPool, ReadOperand, WriteBack). This is more HW-friendly and gem5-faithful.

**Proposed spec changes (conditional on arbitration approving Option A):**

IEW overview §2.5 line 147:
```diff
-    bc_iew_squash → IEWControl → ic_squash broadcast → IQ.squash + LSQ.squash + FUPool.squash + Dispatch.skidClear
+    bc_iew_squash → IEWControl → ic_squash broadcast → IQ.squash + LSQ.squash + FUPool.squash + ReadOperand.squash + WriteBack.squash
+    bc_iew_squash → Dispatch.skidClear + FSM Squashing (direct, preserves gem5 dispatch timing — see Dispatch §1.5)
```

IEWControl §1.3 line 54 and §3.3 line 256 (in the IEWControl spec, not IEW): remove `Dispatch: skidBuffer[tid].clear(); dispatchStatus[tid] = Squashing` from the `ic_squash` consumer list; note that Dispatch consumes `bc_iew_squash` directly for skid clear (cross-reference Dispatch §1.5).

---

### Issue 3.3 [LOW] — `ic_squash` name collision (registered Commit output vs combinational broadcast)

**Validity: VALID — deferred to IEWControl child spec**

**C++ evidence:**
- `src/cpu/o3/iew.hh` (gem5) uses `toCommit->squash[tid]` (registered output to Commit) and `fromCommit->commitInfo[tid].squash` (registered input from Commit) — different names for different directions. There is no name collision in gem5 because the two signals live in different TimeBuffer wires.
- In the CL spec, IEWControl §1.1 uses `ic_squash[MaxThreads]` for the registered `iew_to_commit` output (1-cycle delayed), and §1.3 uses `ic_squash[MaxThreads]` for the combinational sub-block broadcast. Same name, two physically distinct signals with different timing.

The IEW overview propagates this at §2.5 lines 143 (`iew_to_commit: ic_squash=1`) and 147 (`ic_squash broadcast`). The IEW overview is accurately reflecting IEWControl's naming, so the bug originates in IEWControl.

**Deviation from gem5:** This is a CL-spec naming choice (gem5 avoids the collision by using different wire names). The fix is a rename for clarity; no semantic change.

**Decision:** Deferred to IEWControl child spec — the IEW overview accurately reflects IEWControl's (confusing) naming. The IEW overview needs no change once IEWControl is fixed; if IEWControl is renamed, the IEW overview should update its references accordingly.

**Proposed spec change (in IEWControl spec, not IEW):**
- §1.1: rename `ic_squash` → `ic_squash_to_commit` (the registered output to Commit)
- §1.3: rename `ic_squash` → `ic_squash_broadcast` (the combinational fan-out to sub-blocks)
- Update all internal references in IEWControl §3.1–§3.3, §3.10, §4.3, §8 accordingly
- IEW overview §2.5: update references to match the renamed signals (after IEWControl is updated)

---

### Issue 3.4 [LOW] — Per-cycle phase ordering uses monolithic function names

**Validity: PARTIALLY VALID**

**C++ evidence:**
- The function names in IEW §5.2 (`processFreeUnits`, `checkSignalsAndUpdate`, `dispatchInsts`, `writebackStores`, `scheduleNonSpec`) are all gem5 C++ method names:
  - `checkSignalsAndUpdate` — iew.cc:717
  - `dispatchInsts` — iew.cc (dispatch path)
  - `writebackStores` — LSQ method
  - `scheduleNonSpec` — IQ method
- In the CL split, each phase is distributed across sibling blocks: `checkSignalsAndUpdate` is split between Dispatch (squash/drain read) and IEWControl (broadcast); `dispatchInsts` is in Dispatch; `writebackStores` is in LSQ; `scheduleNonSpec` is in IQ. No single block owns the monolithic function.

The IEW §5.2 already notes at line 279: "carried over from the monolithic spec; details in child specs." This partially addresses the concern, but the phrasing still reads as if IEW calls these functions. The review's suggested clarification is reasonable but low-priority.

**Deviation from gem5:** The function names are gem5-faithful (traceability); the ambiguity is a CL-spec clarity issue, not a gem5 deviation.

**Decision:** Purely internal — propose minor clarifying note in IEW overview.

**Proposed spec change** (after §5.2 line 279, append a note):

```diff
 The O3 `tick()` runs `@update_ff` before `@update_once`. The IEW-side per-cycle ordering (carried over from the monolithic spec; details in child specs):
+
+> **Traceability note:** The phase names below (`processFreeUnits`, `checkSignalsAndUpdate`, `dispatchInsts`, `writebackStores`, `scheduleNonSpec`) are gem5 C++ method names retained for traceability with `iew.cc`. In the CL split (ADR 0007), each phase represents **coordinated action across the relevant child/sibling blocks** (Dispatch, IQ, IEWControl, FUPool, LSQ, WriteBack), not a function call from IEW. IEW itself owns no `@update_once`/`@update_ff` logic — it is a parent overview.
```

---

### Issue 1.1 [LOW] — `iew_has_stores_to_wb` not grounded in IEWControl's interface

**Validity: VALID — deferred to IEWControl child spec**

**C++ evidence:**
- `src/cpu/o3/iew.hh:225-228`:
  ```cpp
  bool hasStoresToWB() { return ldstQueue.hasStoresToWB(); }
  bool hasStoresToWB(ThreadID tid) { return ldstQueue.hasStoresToWB(tid); }
  ```
  In gem5, IEW exposes `hasStoresToWB()` as a **method** that directly forwards `ldstQueue.hasStoresToWB()`. It is NOT part of the `toCommit` TimeBuffer — it is a separate method call from Commit onto the IEW stage.
- `src/cpu/o3/commit.cc:887,1133,1189` — `iewStage->hasStoresToWB(tid)` is called directly by Commit (not via a TimeBuffer field).
- `src/cpu/o3/lsq_unit.hh:359` — `bool hasStoresToWB() { return storesToWB; }` — the actual source is the LSQ's `storesToWB` counter (registered state).
- `src/cpu/o3/lsq.cc:702-715` — `LSQ::hasStoresToWB()` aggregates per-thread LSQ unit outputs.

In the CL spec:
- **Commit spec §1.7** (line 143-147): `iew_has_stores_to_wb[MaxThreads]` — "IEW/LSQ has stores pending D-cache writeback. Dedicated point-to-point wire, not a backward-bus broadcast." Correctly models it as a dedicated wire (matching gem5's method-call semantics).
- **LSQ spec §1.4** (line 71): `has_stores_to_wb[tid]` — LSQ produces the raw signal (`state_storesToWB[tid] > 0`). Correctly the source.
- **IEWControl §3.10** (line 407): uses `lsq_has_stores_to_wb[tid]` in the Active/Idle computation — but does NOT document this signal in §1.5 (status queries table).
- **IEWControl §1.1** (`iew_to_commit` bundle): does NOT list `iew_has_stores_to_wb` — correct, since it is a dedicated wire, not part of the bundle. But IEWControl does not document it as a separate output either.
- **IEW overview §3.4** (line 198): "It also drives the dedicated `iew_block`/`iew_unblock` wires to Rename and `iew_has_stores_to_wb` to Commit." — correct as an overview statement; the gap is in IEWControl's interface tables.

**Deviation from gem5:** The CL spec models `hasStoresToWB()` (a gem5 method call) as a dedicated point-to-point wire. This is a sensible HW-friendly adaptation (method calls become wires in RTL). The deviation makes sense. The fix is documentation, not semantic.

**Decision:** Deferred to IEWControl child spec — the IEW overview's reference at line 198 is correct. The gap is in IEWControl's interface tables.

**Proposed spec changes (in IEWControl spec, not IEW):**
1. **IEWControl §1.5** (status queries table): add a row:
   ```
   | `lsq_has_stores_to_wb[MaxThreads]` | LSQ | MaxThreads | LSQ has stores pending D-cache writeback (`state_storesToWB[tid] > 0`). Consumed by IEW Active/Idle computation (§3.10) and forwarded to Commit as `iew_has_stores_to_wb` |
   ```
2. **IEWControl §1.7** (or a new §1.9): add `iew_has_stores_to_wb[MaxThreads]` as a dedicated combinational output to Commit (NOT part of `iew_to_commit` bundle, per Commit §1.7). Note that this is a pass-through of `lsq_has_stores_to_wb` (matching gem5 iew.hh:225-228 where IEW forwards LSQ's output).

---

### Issue 1.2 [LOW] — Activity/wakeCPU and idle-transition logic coverage minimal

**Validity: VALID — no IEW-level fix needed**

**C++ evidence:**
- `src/cpu/o3/iew.hh` (gem5) maintains `activityThisCycle` and `wakeCPU()` (referenced in the review at iew.hh:213-216).
- IEWControl §3.10 covers the Active/Idle transition logic (the `iewStatus` computation).
- IEWControl §2.4 documents `iewStatus` state.

The IEW overview §5.2 Phase 6 (line 291) references IEWControl §3.10 for the Active/Idle transition. This is appropriate for a parent overview — the detail lives in the child spec.

**Decision:** No fix at the IEW overview level. The review itself concludes "no fix needed at the IEW level." Accepted as a coverage observation.

---

### Issue 5.1 [LOW] — §4.4 monolithic fallback category list duplicates O3_Execution_Spec

**Validity: PARTIALLY VALID**

**C++ evidence:** The category list (`CSR`, `SYSTEM_PRIV`, `SYSTEM_FENCE`, `SYSTEM_FENCE_I`, `LSU_ATOMIC`, `LSU_LR_SC`, `ZCMP_STACK`, `ZCMP_MV`, `PSEUDO_OP`, `SYSTEM_VSETVL`, `VEC_*`) matches O3_Execution_Spec §4.2 (lines 422-432) exactly. Both specs derive from the same pyisa category decomposition.

The review's recommendation (replace inline list with a reference, keep only the architectural notes about atomics and SC) is reasonable for conciseness. However, the IEW overview is intended to be self-contained for readability (per issue 5.4's reasoning), and the category list is short (one line). This is a borderline call — both options are defensible.

**Deviation from gem5:** N/A (spec-internal duplication).

**Decision:** Purely internal — optional fix. Recommend applying the review's suggestion to reduce maintenance burden (the list must be updated in two places if categories change), but this is low-priority.

**Proposed spec change (optional, §4.4 lines 256-260):**

```diff
-Instructions whose `compute()` is impure fall back to the monolithic `inst.execute(xc)` path **inside FUPool** (ReadOperand hands off with a `monolithic` flag; FUPool calls `inst.execute(xc)` instead of the pyisa `inst.compute()` dispatch — see ReadOperand §3.1, FUPool §3.2, ADR 0006): `CSR`, `SYSTEM_PRIV`, `SYSTEM_FENCE`, `SYSTEM_FENCE_I`, `LSU_ATOMIC`, `LSU_LR_SC`, `ZCMP_STACK`, `ZCMP_MV`, `PSEUDO_OP`, `SYSTEM_VSETVL`, `VEC_*`. Atomics route via async LSQ writeback like loads (not synchronous `setExecuted`). SC instructions defer `setExecuted()` to store writeback (LL/SC reservation check).
+Instructions whose `compute()` is impure fall back to the monolithic `inst.execute(xc)` path **inside FUPool** (ReadOperand hands off with a `monolithic` flag; FUPool calls `inst.execute(xc)` instead of the pyisa `inst.compute()` dispatch — see ReadOperand §3.1, FUPool §3.2, ADR 0006). The full incompatible-category list is in [O3_Execution_Spec.md §4.2](O3_Execution_Spec.md). Atomics route via async LSQ writeback like loads (not synchronous `setExecuted`). SC instructions defer `setExecuted()` to store writeback (LL/SC reservation check).
```

---

### Issue 5.4 [LOW] — §4.1 phased execution diagram duplicates O3_Execution_Spec §3.3.1

**Validity: INFO — no fix required**

**C++ evidence:** N/A (spec-internal redundancy).

The IEW §4.1 diagram (lines 210-227) and O3_Execution_Spec §3.3.1 diagram (lines 265-283) are nearly identical. The IEW version adds block-ownership labels (ReadOperand/FUPool/WriteBack) and omits the "Central dispatcher: execute_phased(...)" line (which is a pyisa-software concept, not a CL block). The redundancy is acceptable for spec self-containment — a reader of the IEW overview should not need to flip to the parent spec to understand the phased model.

**Decision:** No fix. The review itself concludes "No fix required." Accepted as an informational observation.

---

## Cross-Block Conflicts

### Conflict 3.2: `ic_squash` vs `bc_iew_squash` for Dispatch skid clear

**Parties:**
- **IEW overview §2.5 + IEWControl §1.3/§3.3** — claim `ic_squash` broadcast drives Dispatch skid clear.
- **Dispatch §1.4/§1.5** — claim `bc_iew_squash` drives Dispatch skid clear directly (preserves "original IEW dispatch timing").

**Gem5 C++ verdict:** Dispatch is correct. `iew.cc:727-738` shows `fromCommit->commitInfo[tid].squash` (= `bc_iew_squash`) directly triggers `squash(tid)` → `skidBuffer[tid].clear()` + `dispatchStatus[tid] = Squashing` inside `checkSignalsAndUpdate()`. There is no control-plane intermediary in gem5.

**HW-friendliness verdict:** Dispatch's design is more HW-friendly. Routing the time-critical skid-clear through IEWControl's combinational `on_commit_squash()` adds a combinational hop with no benefit; the direct `bc_iew_squash` wire is a single point-to-point path with minimal logic depth. IEWControl's `ic_squash` broadcast is still needed for the other sub-blocks (IQ, LSQ, FUPool, ReadOperand, WriteBack) — just not for Dispatch's skid clear.

**Recommended resolution (Option A from the review):** Update IEW overview §2.5 line 147 and IEWControl §1.3/§3.3 to state that Dispatch skid clear is driven by `bc_iew_squash` directly; `ic_squash` broadcast drives the other sub-blocks. This aligns the specs with gem5 C++ and avoids the combinational timing hazard.

**Status: Flag for main-agent arbitration.** The resolution touches IEW (overview), IEWControl (child), and confirms Dispatch (child) — three specs. The technical recommendation is clear (Option A), but the cross-spec coordination should be confirmed by the main agent before editing.

### Other issues considered for cross-block status

- **Issue 3.3 (`ic_squash` name collision):** IEWControl-internal — the IEW overview accurately reflects IEWControl's naming. Not a cross-block conflict; fix is entirely within IEWControl (rename for clarity).
- **Issue 1.1 (`iew_has_stores_to_wb`):** IEWControl-internal — the IEW overview's statement is correct; the gap is in IEWControl's interface tables (missing §1.5 row, missing dedicated-output documentation). Not a cross-block conflict; fix is within IEWControl (add the missing table rows). The Commit spec §1.7 and LSQ spec §1.4 are already consistent with the IEW overview's statement.

---

## Summary Table

| # | Severity | Validity | Location | Decision | Fix Site |
|---|----------|----------|----------|----------|----------|
| 2.1 | MEDIUM | VALID | IEW §5.1 line 274 | Internal — fix | IEW overview (Execute stage latency formula → variable; add entry-delay vs. stage-duration footnote) |
| 3.1 | MEDIUM | VALID | IEW §4.4 line 258, §6 line 342 | Internal — fix | IEW overview (clarify FUPool ownership of `inst.execute(xc)` fallback, 2 locations) |
| 3.2 | MEDIUM | VALID (cross-block) | IEW §2.5 line 147; IEWControl §1.3/§3.3; Dispatch §1.4/§1.5 | **Flag for arbitration** — recommend Option A (Dispatch's `bc_iew_squash` direct, gem5-faithful + more HW-friendly) | IEW overview + IEWControl (after arbitration) |
| 1.1 | LOW | VALID (deferred) | IEW §3.4 line 198 (correct); gap in IEWControl §1.5/§1.7 | Deferred to child spec — fix IEWControl interface tables | IEWControl (add `lsq_has_stores_to_wb` to §1.5; add `iew_has_stores_to_wb` dedicated output doc) |
| 2.2 | LOW | VALID | IEW §2.6 line 164 | Internal — fix | IEW overview (`executeInsts()` → "FUPool/LSQ datapath direct re-entry") |
| 2.3 | LOW | VALID | IEW §2.5 line 141 | Internal — fix | IEW overview ("WriteBack detects" → "FUPool computes → WriteBack aggregates") |
| 3.3 | LOW | VALID (deferred) | IEWControl §1.1/§1.3 (IEW overview propagates) | Deferred to child spec — rename for clarity | IEWControl (rename `ic_squash` → `ic_squash_to_commit` / `ic_squash_broadcast`); IEW overview updates references after |
| 3.4 | LOW | PARTIALLY VALID | IEW §5.2 lines 279-291 | Internal — minor clarifying note | IEW overview (add traceability note after line 279) |
| 5.1 | LOW | PARTIALLY VALID | IEW §4.4 lines 256-260 | Internal — optional fix | IEW overview (replace inline category list with reference to O3_Execution_Spec §4.2) |
| 1.2 | LOW | VALID (no fix) | IEW §5.2 line 291 → IEWControl §3.10 | No fix — appropriate overview-level coverage | None |
| 5.4 | LOW (INFO) | INFO | IEW §4.1 lines 210-227 | No fix — acceptable self-containment redundancy | None |

**Totals:** 9 issues — 5 internal IEW fixes (2.1, 2.2, 2.3, 3.1, 3.4 + optional 5.1), 1 cross-block conflict for arbitration (3.2), 2 deferred to IEWControl child spec (1.1, 3.3), 1 no-fix informational (1.2, 5.4).

**Positive observations confirmed:** The review's 7 positive observations (ADR 0007 compliance, phased execution assignment, canonical Phase C ordering, squash priority, FUPool→WriteBack→IQ routing, wakeup-select critical path, cross-references) are all verified accurate against gem5 C++ and the ADRs. No corrections needed to the positive section.

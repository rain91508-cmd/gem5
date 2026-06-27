# IEWControl CL Block Spec — Review Report

**Spec under review:** `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/IEWControl_Block_Spec.md` (713 lines)
**Review date:** 2025-06-26
**Reviewer:** automated spec review

---

## Overall Assessment

The IEWControl CL block spec is a well-structured first attempt at extracting IEW's control plane into a dedicated control-only block per ADR 0007. The spec correctly identifies IEWControl as a pure-control sibling of Dispatch and IQ, properly separates control from datapath, and implements the sticky+ack violation handshake (ADR 0003) and unified memory retry (ADR 0004) at a high level. The per-cycle phase ordering (§4.3), squash priority rules (§3.2), and FSM definitions (§6) are clear and mostly HW-friendly.

However, there are **critical interface inconsistencies** with the adjacent LSQ, WriteBack, and IQ specs, **missing violation payload fields** required for StoreSet training (per CONTEXT.md), and several **gaps in functionality coverage** (serialize handling, `cache_unblocked` routing, squash seqnum on backward bus, violation→IQ forwarding, missing status inputs). The spec also uses the same signal name `ic_squash` for two different signals (Commit-bound registered output vs. internal combinational broadcast), which is a significant source of confusion.

**Verdict:** Major revisions required before this spec can be considered implementation-ready. The architectural direction is correct, but interface contracts must be reconciled with adjacent block specs and several missing signals/fields must be added.

---

## 1. Coverage

### 1.1 Well-Covered Areas

The spec covers the following functionality well:

| Functionality | Location | Notes |
|---|---|---|
| Squash origination (mispredict + violation) | §3.1, §5.1–5.2 | Priority rules clear; `include_squash_inst` correctly set |
| Squash priority + `fetchRedirect` guard | §3.2 | Memory violation > branch > older-seqNum-wins matches gem5 `iew.cc:487-519` |
| Squash consumption + broadcast | §3.3, §5.3 | Correctly routes through Commit (not immediate), matching gem5 behavior |
| Unified retry 5-type classification | §3.5, §5.5 | Correctly collapses gem5's 5 paths per ADR 0004 |
| SC completion/fault split with WriteBack | §3.6, §5.6 | Datapath vs. control split per ADR 0007 item 8 is correct conceptually |
| Strictly-ordered replay | §3.7 | Correctly uses `reschedule` path per ADR 0004 |
| Non-speculative scheduling forwarding | §3.8 | Forward `bc_non_spec_seqnum` to IQ |
| Backward bus free-entry aggregation | §3.9 | `updatedQueues`/`updateLSQNextCycle` gating correct |
| IEW Active/Idle status | §3.10, §6.1 | 2-state FSM appropriate for control block |
| Drain coordination | §3.4, §5.4 | Queries WriteBack/FUPool/LSQ for drain readiness |
| Sticky+ack violation handshake | §4.4–4.5 | Correctly models ADR 0003 |

### 1.2 Missing / Incomplete Coverage

#### C1. Violation payload missing thread ID, store PC, load PC, and store seqnum [HIGH]

**Location:** §1.5 (lines 77–79), §3.1 (lines 193–201)

The spec defines the LSQ→IEWControl violation interface as:
- `lsq_store_violation` — 1 bit (no `tid`)
- `lsq_store_violator_seqnum` — SeqNumWidth
- `violation_ack` — 1 bit (no `tid`)

But per the **LSQ spec §1.4** (line 66), the violation CallerIfcCL carries **5 fields**:
```
violation(tid, violator_seqnum, violator_pc, load_seqnum, load_pc)
```
which correspond to: `tid`, `store_seqnum`, `store_pc` (SSIT training), `load_seqnum` (squash boundary), `load_pc` (LFST training + fetch redirect).

Per **CONTEXT.md** lines 33–34: "The violation signal carries both seqnum (for squash boundary) and PC (for StoreSet SSIT/LFST training)." Per **LSQ spec §3.10** (line 644): "StoreSet training: `{store_pc, load_pc, store_seq, load_seq}` forwarded LSQ→IEW Control→IQ→MemDepUnit via `violation`."

**Missing fields:**
1. Thread ID (`tid`) — essential for SMT
2. Store PC (for SSIT training in MemDepUnit)
3. Load PC (for LFST training in MemDepUnit, **and** for fetch redirect `ic_next_pc`)
4. Store seqnum (completeness; used by MemDepUnit)
5. `violation_ack` must carry a `tid` for SMT

The pseudo-code in §3.1 (line 197) uses `load_pc(violator_seqnum)` which implies a CAM lookup by seqnum to obtain the PC. This is not acceptable for a control-only block — IEWControl must not instantiate a CAM. The PC must be carried explicitly in the violation payload.

Additionally, there is **no signal or logic in IEWControl to forward the violation payload to IQ/MemDepUnit** for StoreSet training. The IQ spec §3.6 expects a `violation(store: DynInst, load: DynInst)` CalleeIfcCL call (line 161). IEWControl must route this through (converting to explicit fields: `store_pc`, `load_pc`, `store_seqnum`, `load_seqnum`, `tid`).

---

#### C2. Mispredict signals from WriteBack not defined in WriteBack spec [HIGH]

**Location:** §1.5 (lines 74–76)

IEWControl expects three signals from WriteBack:
- `wb_mispredict_valid[MaxThreads]`
- `wb_mispredict_inst[MaxThreads]` (BranchInfoWidth)
- `wb_branch_taken[MaxThreads]`

However, WriteBack spec §1.9 (lines 144–149) defines **only two** WriteBack→IEWControl signals:
- `wb_drain_done[MaxThreads]`
- `wb_sc_result[MaxThreads]`

The mispredict signals are **absent from the WriteBack spec's output list**. Branch resolution currently flows WriteBack→ROB via `wb_rob_update_branch_taken`/`wb_rob_update_branch_mispredict` (WriteBack §1.8, line 125), but there is no corresponding signal to IEWControl for squash origination. This is a cross-spec interface gap: either (a) WriteBack must assert mispredict to IEWControl as a dedicated control signal, or (b) mispredict detection must be routed differently (e.g., FUPool→IEWControl directly, or IEWControl snoops the ROB bundle). Option (a) is consistent with the IEW parent spec §2.5 ("Branch mispredict (WriteBack detects) → IEWControl.squashDueToBranch") and requires adding these signals to WriteBack §1.9.

---

#### C3. SC coordination signal direction mismatch [MEDIUM]

**Location:** §1.4 (lines 62–66)

IEWControl defines:
- `ic_sc_complete`: WriteBack → IEWControl (`{valid, seqNum, succeeded}`)
- `ic_sc_fault`: WriteBack → IEWControl (`{valid, seqNum, fault}`)
- `ic_sc_retry_ack`: IEWControl → WriteBack (`{valid, seqNum}`)

But WriteBack spec §1.9 (lines 137–150) defines:
- `ic_sc_complete[MaxThreads]`: IEWControl → WriteBack (control directive)
- `ic_sc_fault[MaxThreads]`: IEWControl → WriteBack (control directive)
- `wb_sc_result[MaxThreads]`: WriteBack → IEWControl

The directions are **reversed** between the two specs for `ic_sc_complete` and `ic_sc_fault`. The naming prefix `ic_` suggests "IEW Control" driven signals, which would match the WriteBack spec's direction (IEWControl→WriteBack). But the IEWControl spec describes them as WriteBack→IEWControl events.

Architecturally, per ADR 0007 item 8, WriteBack performs the LL/SC reservation check (datapath) and must **notify** IEWControl of success/failure (WriteBack→IEWControl event). Then IEWControl decides on retry and acks back. The IEWControl spec's direction assignment is architecturally correct (event comes FROM WriteBack), but the `ic_` prefix is misleading. Signals WriteBack drives to IEWControl should use the `wb_` prefix (e.g., `wb_sc_complete`, `wb_sc_fault`), while IEWControl's ack to WriteBack should use `ic_` (e.g., `ic_sc_retry_ack` as currently named).

The signal naming must be reconciled between the two specs.

---

#### C4. Serialize handling is listed as input but has no functionality section [MEDIUM]

**Location:** §1.2 (line 46)

The signal `bc_serialize_after_active[MaxThreads]` is listed as a combinational input from Commit with the description: "A `SerializeAfter` is in-flight; IQ holds younger instructions not-ready (visibility routed through IEW Control to IQ)."

However, there is **no §3.x section** describing what IEWControl does with this signal. The phrase "visibility routed through IEW Control to IQ" is not a specification — it does not describe the logic, timing, or output signal. In gem5, serialization stalls are handled through the IQ's non-speculative mechanism and Dispatch stalling. The spec must either:
- Add a functionality section describing how IEWControl forwards/processes this signal to IQ (e.g., a `iq_serialize_after_active[tid]` output), or
- Clarify that this is a direct Commit→IQ signal that IEWControl merely passes through (and show the passthrough in the interface table).

---

#### C5. `cache_unblocked` input not consumed by retry logic [MEDIUM]

**Location:** §3.5 (lines 295–328), LSQ spec §1.4 (line 69)

The LSQ spec routes `cache_unblocked` (one-cycle pulse when D-Cache transitions blocked→unblocked) to IEWControl. In gem5, `IEW::cacheUnblocked()` calls `instQueue.cacheUnblocked()` which wakes up instructions on the blocked list. In the unified retry model (ADR 0004), the `block` failure type means "hold until cacheUnblocked," then re-send to D-Cache.

The IEWControl spec §3.5 mentions `block` as "Held until D-cache unblocks" but does not show:
- The `cache_unblocked` input signal in §1.5 (interface table)
- The logic that triggers the retry when `cache_unblocked` arrives
- The re-entry point for blocked instructions (should route to LSQ `load_retry` or `load_block` release)

This is a coverage gap — without `cache_unblocked` handling, blocked memory instructions will never be re-issued, causing a deadlock.

---

#### C6. `squash_complete` from LSQ not in interface [MEDIUM]

**Location:** LSQ spec §1.4 (line 70)

LSQ sends `squash_complete(tid)` to IEWControl when its multi-cycle squash walk finishes. The IEWControl spec does not list this as an input or describe its role. In a pipelined squash (LSQ walks `SquashWidth` entries per cycle, LSQ §3.8/§5.3), IQ/FUPool issue must remain gated until the LSQ completes invalidating younger entries. IEWControl should use `squash_complete` to know when it's safe to resume issue. At minimum, the interface gap must be acknowledged and a decision made on whether IEWControl or another block consumes this signal.

---

#### C7. Backward-bus squash missing seqnum field [MEDIUM]

**Location:** §1.2 (line 41)

`bc_iew_squash[MaxThreads]` is defined as MaxThreads bits (one bit per thread, flag only). But in gem5 (`iew.cc:466`), when consuming the Commit squash, the squash boundary seqnum comes from `fromCommit->commitInfo[tid].doneSeqNum`, which tells IQ/LSQ which instructions to invalidate. The backward bus squash must carry a seqnum to know the youngest non-squashed instruction. The interface needs a `bc_iew_squash_seqnum[MaxThreads]` field (SeqNumWidth).

Additionally, for IEW-originated squashes, IEWControl sends `ic_squash_seqnum` TO Commit (§1.1). Commit must then send this same seqnum back via `bc_iew_squash_seqnum` when it broadcasts the squash to IEW on the backward bus.

---

#### C8. Dispatch status inputs (`dispatch_skid_empty`, `dispatchStatus`) not in interface table [MEDIUM]

**Location:** §3.4 (lines 287–291)

The drain coordination pseudo-code reads:
```
drained[tid] = (dispatch_skid_empty[tid]
                and wb_drain_complete
                and not fu_any_busy
                and not lsq_stores_inflight
                and (dispatchStatus[tid] in {Idle, Blocked}))
```

But `dispatch_skid_empty[tid]` and `dispatchStatus[tid]` are **not listed** in any interface table (§1). These are Dispatch→IEWControl status signals needed for drain readiness but not declared. They must be added to §1 as Dispatch→IEWControl inputs.

---

#### C9. `has_stores_to_wb` to Commit missing from `iew_to_commit` [LOW-MEDIUM]

**Location:** §1.1; IEW parent spec §3.4 (line 198)

The IEW parent spec §3.4 states IEWControl drives `iew_has_stores_to_wb` to Commit (for commit drain checks). The LSQ spec §1.4 (line 78) exposes `has_stores_to_wb[tid]` as a status output. But IEWControl's `iew_to_commit` interface (§1.1) does not include this signal. This is a dedicated wire that Commit uses to know when stores are waiting to write back. It should either be listed in §1.1 or the parent spec should be updated to show it comes directly from LSQ.

---

#### C10. Pre-execution fault handling not addressed [LOW]

**Location:** ADR 0007 (line 68): "C5 (pre-exec fault) → ReadOperand or IEW Control"

ADR 0007 assigns pre-execution faults (ITLB faults at fetch, etc.) to "ReadOperand or IEW Control." The IEWControl spec does not mention pre-execution fault handling at all. If this is handled in ReadOperand (which is a datapath sibling), the spec should state that explicitly to close the loop. If IEWControl is responsible for fault signaling (beyond SC faults), a new interface and functionality section is needed.

---

#### C11. Trap/fault signaling to Commit not specified [LOW]

General instruction faults (execution faults from Phase B/B2) are passed through datapath (WriteBack→ROB via `wb_rob_update_fault`), not through IEWControl, which is correct (faults are datapath). SC faults are covered by §3.6. No gap here, but the spec should briefly note that non-SC faults are WriteBack's responsibility to avoid confusion.

---

#### C12. Issue width control not explicitly gated [LOW]

The spec covers drain gating (`ic_drain` gates new issue/dispatch) and squash broadcast (which invalidates younger entries) but does not explicitly describe how issue is gated during squash or drain. The IQ's selector naturally stops issuing younger instructions after `ic_squash`, and `ic_drain` gates new dispatch. This is likely handled implicitly by the sub-blocks receiving `ic_squash`/`ic_drain`, but a brief note would be helpful.

---

## 2. Correctness

### 2.1 Correctly Modeled

1. **Squash round-trip through Commit (§3.3, §5.3):** The spec correctly shows that IEW-originated squashes send `iew_to_commit` to Commit first, then wait for `bc_iew_squash` on the backward bus before broadcasting `ic_squash` to IQ/LSQ/FUPool. This matches gem5 `iew.cc:487-519` (originating squash sets `toCommit->squash`) vs. `iew.cc:466-478` (squash execution only on `fromCommit->commitInfo[tid].squash`).

2. **`include_squash_inst` correct:** §3.1 correctly sets `include_inst: 1` for memory violations and `include_inst: 0` for branch mispredicts, matching gem5 `squashDueToMemOrder` (line 512: `includeSquashInst[tid] = true`) vs. `squashDueToBranch` (line 497: `includeSquashInst[tid] = false`).

3. **`ic_next_pc` correct:** §3.1 correctly sets `next_pc = advancePC(inst.pcState)` for mispredicts and `next_pc = violator_pc` (no advance) for violations, matching gem5 `iew.cc:492-495` vs. `iew.cc:510-511`.

4. **`fetchRedirect` clearing point (§2.1, §4.3):** Correctly cleared at start of Execute-phase control pass (matching gem5 `iew.cc:1144`), NOT in `@update_ff` Phase 1.

5. **Priority resolution (§3.2):** Memory violation non-strict comparison (`<=`) vs. branch strict (`<`) matches gem5 `iew.cc:488` and `iew.cc:508`.

6. **Dispatch not blocked by `robSquashing` on datapath (§3.3):** Correctly notes that Execute/Writeback datapath is NOT gated by `robSquashing` — squashed insts are filtered individually. Matches gem5 behavior.

### 2.2 Correctness Issues

#### CR1. Violation squash uses wrong seqnum for squash boundary [HIGH]

**Location:** §3.1 (line 199)

The violation pseudo-code sets `seqnum: violator_seqnum` which (from §1.5) is `lsq_store_violator_seqnum`. But it's unclear whether this is the **store** seqnum or the **load** seqnum. From the LSQ spec §1.4, `violation(tid, store_seqnum, store_pc, load_seqnum, load_pc)` passes both. The squash boundary (seqnum that younger instructions are invalidated relative to) must be the **younger load's seqnum** (the load that incorrectly executed early), NOT the older store's seqnum. In gem5 `squashDueToMemOrder(violator, tid)`, `violator` is the load (the incorrectly-executed younger instruction), and `squashedSeqNum[tid] = inst->seqNum` is the load's seqnum.

The spec must clearly identify which seqnum is used as the squash boundary (load_seqnum = violator_load_seqnum).

---

#### CR2. `ic_squash` signal name collision — two different signals share the same name [HIGH]

**Location:** §1.1 (line 27) vs. §1.3 (line 54)

In §1.1, `ic_squash[MaxThreads]` is a **registered** output in the `iew_to_commit` bundle (1-cycle delay, `iewToCommitDelay = 1`).
In §1.3, `ic_squash[MaxThreads]` is a **combinational** broadcast to all IEW sub-blocks.

These are two different signals: one is a registered request TO Commit, the other is a combinational broadcast WITHIN IEW (triggered by receiving `bc_iew_squash`). Using the same name for both is a significant spec error that will cause implementation confusion. They must be named differently, e.g.:
- `ic_to_commit_squash[MaxThreads]` for the Commit-bound registered signal
- `ic_squash_broadcast[MaxThreads]` or keep `ic_squash[MaxThreads]` for the internal broadcast

Additionally, the internal broadcast must carry a seqnum (see C7), which is also called `ic_squash_seqnum` in §1.1 (the Commit-bound version). The broadcast's seqnum should also be distinctly named.

---

#### CR3. `ic_retry` timing inconsistency: combinational vs. registered [MEDIUM]

**Location:** §1.3 (line 56) vs. §2.5 (line 165), §4.3 (line 467)

§1.3 classifies `ic_retry` as "Combinational (routed)." But §2.5 describes `pending_ic_retry` as a combinational wire committed via `@update_ff` (Layer 5), and §4.3 shows retry being written to `pending_ic_retry` in Phase 4 and consumed (committed) at the next clock edge. This makes `ic_retry` a **registered** output (delayed by 1 cycle), not a combinational one.

The classification in §1.3 is wrong. If retry is to trigger re-entry next cycle (which all 5 failure types do), registered output is correct. But if any failure type requires same-cycle re-entry (e.g., `defer`), that would need a combinational path. The spec must reconcile this. Looking at gem5, `deferMemInst` (translation deferred) re-enters execute in a later cycle (the instruction is deferred back to the IQ for re-execution), so registered is actually correct for all types. §1.3 should be corrected to say "Registered (1-cycle delay)" for `ic_retry`.

---

#### CR4. `violation_ack` assertion cycle correct but not verified against broadcast timing [MEDIUM]

**Location:** §3.1 (line 201)

The spec asserts `violation_ack = 1` in the same `@update_once` cycle IEWControl detects the violation (before the squash round-trips through Commit). This is correct per ADR 0003 (ack decoupled from squash) and matches the spirit of gem5's atomic read+clear in executeInsts(). However, the pseudo-code doesn't show a guard that prevents re-asserting ack on subsequent cycles while waiting for the squash to propagate. If the LSQ holds the violation sticky and IEWControl asserts ack for multiple cycles (not just one), the LSQ clears the violation in `@update_ff` when `pending_violation_ack` is received, so it will be deasserted naturally once ack is seen. The spec should clarify that `violation_ack` is a **one-cycle pulse** (combinational in the cycle of detection, not held).

---

#### CR5. Strictly-ordered replay naming confusion: `reschedule` vs `replay` [LOW-MEDIUM]

**Location:** §3.7 (line 356)

The comment in §3.7 says: "label corrected per round-2 issue C8: Commit-triggered strictly-ordered replay uses `replayMemInst`, not `rescheduleMemInst`." But the code then uses `failure_type: reschedule` (not `replay`). Looking at the unified retry table (§3.5), `replay` is used for SC failure/partial-forwarding, while `reschedule` is used for strictly-ordered loads. In gem5, strictly-ordered loads call `replayMemInst()` in the Commit path (`iew.cc:1501-1505`), not `rescheduleMemInst()`. But both `replayMemInst` and `rescheduleMemInst` in gem5 ultimately result in re-issuing via `scheduleReadyInsts()`. The distinction between `reschedule` and `replay` in the unified model is:
- `reschedule`: re-schedule via `scheduleReadyInsts()` for next cycle (strictly-ordered loads)
- `replay`: re-schedule via `scheduleReadyInsts()` for next cycle (SC failure, partial-forwarding)

Since both re-enter at the same point, the distinction is only in the trigger. If both types have identical re-entry behavior, they could share a single failure_type. But the spec keeps them separate, which is fine — the comment about "C8 label correction" is misleading because it says replayMemInst is used but then assigns failure_type=reschedule. This is a documentation/naming inconsistency but not a functional bug.

---

## 3. Consistency

### 3.1 Consistency with ADRs

| ADR | Consistency | Notes |
|---|---|---|
| ADR 0003 (sticky+ack) | ✅ Mostly consistent | Handshake correctly modeled; but payload fields incomplete (C1) and `tid`/PCs missing |
| ADR 0004 (unified retry) | ✅ Mostly consistent | 5 failure types correctly classified; but `cache_unblocked` trigger missing (C5) and `defer` re-entry point vague |
| ADR 0007 (control/datapath split) | ✅ Consistent | IEWControl correctly positioned as control-only sibling; no datapath; SC split correct conceptually (but direction mismatch in C3) |

### 3.2 Consistency with CONTEXT.md

| CONTEXT item | Consistency | Notes |
|---|---|---|
| Sticky+ack violation | ✅ Consistent | Handshake matches CONTEXT |
| Violation payload (seqnum + PC) | ❌ Inconsistent | PC fields missing (C1); only seqnum provided |
| IEW Control queries WriteBack for drain/squash | ⚠️ Partial | Drain queries included (§3.4); squash queries not shown (item 11 says both drain AND squash) |
| FUPool completion → WriteBack (ADR 0009) | ✅ Consistent | Mispredict source correctly identified as WriteBack; but signals missing from WriteBack spec (C2) |

### 3.3 Consistency with Adjacent Block Specs

| Interface | Consistency | Notes |
|---|---|---|
| IEWControl ↔ LSQ (violation) | ❌ Inconsistent | Missing tid, store_pc, load_pc, store_seqnum (C1); `cache_unblocked` and `squash_complete` inputs missing (C5, C6); `drain_done` naming differs from LSQ §1.4 |
| IEWControl ↔ LSQ (stores_inflight, drain) | ⚠️ Partial | `lsq_stores_inflight` in §1.5 but LSQ calls it `state_storeInFlight`; naming should be aligned; LSQ provides `drain_done[tid]` (§1.4) but IEWControl uses `lsq_stores_inflight` — these are different conditions |
| IEWControl ↔ WriteBack (mispredict) | ❌ Inconsistent | Signals missing from WriteBack spec (C2) |
| IEWControl ↔ WriteBack (drain) | ⚠️ Naming mismatch | IEWControl uses `wb_drain_complete`, WriteBack uses `wb_drain_done` |
| IEWControl ↔ WriteBack (SC) | ❌ Direction mismatch | `ic_sc_complete`/`ic_sc_fault` direction reversed between specs (C3); naming prefix `ic_` vs `wb_` confused |
| IEWControl ↔ WriteBack (inflight count) | ⚠️ Partial | `wb_inflight_count` in §1.5 but WriteBack spec doesn't explicitly expose this; WriteBack has in-flight table but no count output defined |
| IEWControl ↔ IQ (non-spec) | ✅ Consistent | `iq_non_spec_seqnum`/`iq_non_spec_thread` properly defined |
| IEWControl ↔ IQ (violation/StoreSet) | ❌ Missing | No violation-to-IQ signal for StoreSet training (C1) |
| IEWControl ↔ FUPool (busy/drain) | ⚠️ Partial | `fu_busy_count`/`fu_any_busy` listed but FUPool spec doesn't explicitly expose these status outputs; also `squash()` method on FUPool is defined but `fu_any_busy` may not be |
| IEWControl ↔ Dispatch (drain status) | ❌ Missing | `dispatch_skid_empty`/`dispatchStatus` used but not declared (C8) |
| IEWControl ↔ Commit (backward bus) | ❌ Inconsistent | `bc_iew_squash` missing seqnum (C7); `has_stores_to_wb` missing (C9) |

### 3.4 Internal Consistency

1. **§1.3 vs. §3.3:** §1.3 says `ic_squash` broadcast carries `ic_squash_seqnum` from §1.1 (the Commit-bound squash seqnum), but §3.3 says the broadcast seqnum comes from Commit's squash. These are different seqnums depending on squash direction (originating vs. consuming). The spec conflates them due to the name collision (CR2).

2. **§2.5 pending_ic_drain:** §2.5 lists `pending_ic_drain[MaxThreads]` as a buffered slot committed via `@update_ff`, but §1.3 says `ic_drain` is "Combinational (broadcast)" and §1.8 says `stalls_drain` is a "same-cycle wire." If drain is triggered combinationally same-cycle, why is there a pending buffer? The spec should clarify: `stalls_drain` is combinational from CPU, but `ic_drain` broadcast is registered (1-cycle delay), OR the pending buffer is unnecessary. Looking at §3.4 pseudo-code, it writes to `pending_ic_drain` which is committed at `@update_ff`, suggesting `ic_drain` IS registered. §1.3 should be corrected.

3. **§3.5 `on pending_ic_retry` timing:** Line 320 says "on pending_ic_retry (committed next cycle):" which correctly models registered output, but §1.3 says combinational (CR3).

---

## 4. HW-Friendliness

### 4.1 Strengths

1. **Control-only design (line 13):** Explicitly states no datapath operations — no rf_write, sb_setReg, fu_alloc, or compute. Good.

2. **Small state (§2):** Only `fetchRedirect[tid]`, retry state, `updatedQueues`/`updateLSQNextCycle`, `iewStatus`, and pending buffers — no large SRAMs/CAMs. Appropriate for a control block.

3. **Clear FSM (§6):** IEW overall status is a clean 2-state FSM (Active/Idle). Per-thread squash coordination uses implicit states rather than an explicit FSM, which is acceptable.

4. **Combinational priority resolution (§3.2):** Priority resolution is a pure combinational MUX — no sequential logic needed. Good.

5. **Sticky+ack replaces atomic read+clear (§4.5):** Explicit handshake is more HW-friendly than gem5's implicit read-clear.

6. **Phase ordering (§4.3):** `@update_ff` before `@update_once`, no interface calls in `@update_ff`, matches CL modeling conventions.

### 4.2 HW-Friendliness Issues

#### H1. `load_pc(violator_seqnum)` implies CAM lookup in control block [MEDIUM]

**Location:** §3.1 (line 197)

The pseudo-code calls `load_pc(violator_seqnum)` and `load_info(violator_seqnum)`, which imply a CAM or table lookup by seqnum inside IEWControl. A control block should not have CAMs or instruction storage. The PC must be an explicit field in the violation payload from LSQ (see C1), eliminating any need for lookup.

---

#### H2. `pending_ic_retry` described as "no persistent retry queue" but retry may need buffering [LOW]

**Location:** §2.2 (line 142)

The spec says "One retry entry is live per in-flight retry event" and "no persistent retry queue." This is fine if at most one retry event fires per cycle (which is the case in the current design since retry fires on specific events). But if multiple failure events can occur in the same cycle (e.g., SC failure + D-cache NAK simultaneously), the mux in §3.5's `for each failure_event` loop would need priority resolution. The spec should state that at most one retry event is processed per cycle (and define priority if multiple fire), or add a small retry queue.

---

#### H3. Multi-bit `DynInstWidth` payload on retry command [LOW]

**Location:** §2.2 (line 139), §1.3 (line 56)

The unified retry command carries the full `DynInstWidth` payload (phys regs, op_class, flags, etc.) across the `ic_retry` routed interface. This is a wide control signal but is necessary for re-issue. The spec should note that this is routed (not broadcast) to minimize fan-out.

---

## 5. Conciseness and Clarity

### 5.1 Strengths

1. **Clear structure:** The spec follows the standard template (Interfaces → Internal Structures → Functionalities → Timing → Data Flows → FSMs → Parameters → CL Conventions).

2. **Good use of pseudo-code:** §3.1–3.10 use clear pseudo-code to describe combinational logic.

3. **Data flow diagrams (§5):** Mispredict, violation, squash, drain, retry, and SC flows are clearly diagrammed.

4. **One-shot vs. sticky classification (§4.4–4.5):** Clear table distinguishing signal types and consequences of missed consumption.

5. **No change history or legacy functions:** The spec is clean and does not include deprecated gem5 function names in active spec sections (only in parenthetical references).

### 5.2 Clarity Issues

#### L1. Signal name collision `ic_squash` [HIGH] — see CR2

Same name used for two different signals. Must be fixed.

---

#### L2. §1.3 description of `ic_retry` is contradicted by later sections [MEDIUM] — see CR3

---

#### L3. No References section [LOW]

The spec has no §7 References/Related specs section (unlike most other CL block specs, e.g., IEW_Block_Spec.md §7). ADRs are listed in the header but there's no consolidated reference list. This is minor.

---

#### L4. `ic_drain` per-thread vs. global ambiguity [LOW]

The drain trigger `stalls_drain[tid]` is per-thread (§1.8), and `ic_drain[MaxThreads]` is per-thread (§1.3). But drain is typically a global CPU operation (all threads drain simultaneously). The per-thread granularity is fine for SMT but should be clarified.

---

#### L5. `load_retry`/`load_block` method names vs. signal names inconsistent [LOW]

LSQ spec uses `load_retry(seqnum, tid)` and `load_block(seqnum, tid)` as CallerIfcCL methods. IEWControl §3.5 uses `lsq.load_retry(inst)` and `lsq.load_block(inst)` which pass the full `inst` payload. Since LSQ expects seqnum+tid, IEWControl should extract those from the retry state. Minor.

---

## Summary of Issues by Severity

### HIGH (must fix before implementation)

| ID | Location | Issue |
|---|---|---|
| C1 | §1.5, §3.1 | Violation payload missing tid, store_pc, load_pc, store_seqnum; no violation→IQ forwarding for StoreSet training |
| C2 | §1.5 | Mispredict signals (`wb_mispredict_valid/inst/branch_taken`) not defined in WriteBack spec |
| CR1 | §3.1 | Violation squash seqnum must be load_seqnum (younger load), not store seqnum; must be explicit |
| CR2 | §1.1 vs §1.3 | `ic_squash` name collision: registered Commit-bound signal vs. combinational broadcast |

### MEDIUM (should fix before implementation)

| ID | Location | Issue |
|---|---|---|
| C3 | §1.4 | SC signal direction reversed vs. WriteBack spec; `ic_` prefix misleading for WriteBack→IEWControl signals |
| C4 | §1.2 | `bc_serialize_after_active` input has no functionality section |
| C5 | §3.5 | `cache_unblocked` input missing from interface and retry logic |
| C6 | n/a | `squash_complete` from LSQ not in interface or logic |
| C7 | §1.2 | `bc_iew_squash` missing seqnum field |
| C8 | §3.4 | `dispatch_skid_empty`/`dispatchStatus` used in drain check but not declared in interface |
| C9 | §1.1 | `has_stores_to_wb` to Commit missing |
| CR3 | §1.3 vs §2.5/§4.3 | `ic_retry` timing: labeled combinational but actually registered |
| CR4 | §3.1 | `violation_ack` pulse width not specified (should be one-cycle) |
| H1 | §3.1 | `load_pc(violator_seqnum)` implies CAM in control block |
| L2 | §1.3 | `ic_drain` also labeled combinational but pending buffer implies registered |

### LOW (nice to fix / clarifications)

| ID | Location | Issue |
|---|---|---|
| C10 | n/a | Pre-exec fault handling (ADR 0007 C5) not addressed |
| C11 | n/a | Should note non-SC faults are WriteBack's responsibility |
| C12 | §3.3 | Brief note on issue gating during squash/drain |
| CR5 | §3.7 | Comment says `replayMemInst` but code uses `reschedule`; misleading |
| H2 | §2.2 | Multiple simultaneous retry events — state priority assumption |
| H3 | §2.2 | Wide DynInst payload on ic_retry — note routed (not broadcast) |
| L3 | n/a | No References section |
| L4 | §1.8 | Drain per-thread vs. global semantics |
| L5 | §3.5 | `load_retry`/`load_block` argument format inconsistency |

---

## Suggested Fixes

1. **Fix violation interface (C1/CR1/H1):** Expand §1.5 LSQ violation inputs to match LSQ spec §1.4:
   - `lsq_violation_valid[MaxThreads]` (sticky, per-thread)
   - `lsq_violation_store_seqnum[MaxThreads]` (SeqNumWidth)
   - `lsq_violation_store_pc[MaxThreads]` (PCStateWidth, for SSIT)
   - `lsq_violation_load_seqnum[MaxThreads]` (SeqNumWidth, squash boundary)
   - `lsq_violation_load_pc[MaxThreads]` (PCStateWidth, for LFST + redirect)
   - `violation_ack[MaxThreads]` (per-thread, one-cycle pulse)
   - Add an IEWControl→IQ signal for StoreSet training (e.g., `ic_violation_store_pc`, `ic_violation_load_pc`, `ic_violation_store_seqnum`, `ic_violation_load_seqnum`, `ic_violation_thread`), combinational, routed to IQ's `violation()` CalleeIfcCL.

2. **Fix signal naming collision (CR2):** Rename the Commit-bound squash signals to avoid collision with the internal broadcast. Suggest: `ic_commit_squash[MaxThreads]` etc. for the `iew_to_commit` bundle; keep `ic_squash[MaxThreads]` + `ic_squash_seqnum[MaxThreads]` for the internal combinational broadcast.

3. **Add mispredict signals to WriteBack spec (C2):** Coordinate with WriteBack spec to add `wb_mispredict_valid[MaxThreads]`, `wb_mispredict_inst[MaxThreads]`, `wb_branch_taken[MaxThreads]` as WriteBack→IEWControl CallerIfcCL outputs in §1.9.

4. **Resolve SC direction/naming (C3):** Rename WriteBack→IEWControl SC signals to `wb_sc_complete` and `wb_sc_fault` (using `wb_` prefix), keeping IEWControl→WriteBack signals as `ic_sc_retry_ack` (and possibly `ic_sc_complete_ack`). Update WriteBack spec to match.

5. **Add serialize handling section (C4):** Add §3.11 (or similar) showing how `bc_serialize_after_active` is forwarded to IQ as `iq_serialize_after_active[tid]`, combinational passthrough.

6. **Add cache_unblocked to retry logic (C5):** Add `cache_unblocked` input in §1.5; add logic in §3.5: when `cache_unblocked` fires, issue a retry of type `retry` (or `block` release) to LSQ.

7. **Add squash_complete handling (C6):** Add `squash_complete[MaxThreads]` input from LSQ in §1.5; describe how IEWControl uses it to signal IQ that issue may resume (or pass through to IQ).

8. **Add bc_iew_squash_seqnum (C7):** Add `bc_iew_squash_seqnum[MaxThreads]` (SeqNumWidth) to §1.2 as part of the Commit backward bus squash signals.

9. **Add Dispatch status inputs (C8):** Add Dispatch→IEWControl signals to §1 (e.g., `dispatch_skid_empty[MaxThreads]`, `dispatch_status[MaxThreads]` as a 3-bit enum).

10. **Fix timing classifications (CR3/L2):** Change §1.3 `ic_retry` and `ic_drain` from "Combinational" to "Registered (1-cycle delay)" to match the pending-buffer `@update_ff` model.

11. **Clarify violation_ack pulse (CR4):** Explicitly state `violation_ack` is a one-cycle combinational pulse deasserted after LSQ clears the sticky violation.

12. **Add has_stores_to_wb (C9):** Add `ic_has_stores_to_wb[MaxThreads]` to §1.1 `iew_to_commit` bundle (or clarify it goes directly LSQ→Commit without IEWControl involvement).

13. **Remove CAM-style pseudo-code (H1):** Replace `load_pc(violator_seqnum)` with direct use of `lsq_violation_load_pc[tid]` from the violation payload.

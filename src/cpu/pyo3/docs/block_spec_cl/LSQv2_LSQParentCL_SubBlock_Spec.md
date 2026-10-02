# LSQv2_LSQParentCL — top-level wiring; sole owner of the external ports — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (§3 interface contract, §4 sub-block map)
> **Reference (logic relocated from):** v1 `LSQParentCL_SubBlock_Spec.md` (deleted at cutover); XS `LSQWrapper.scala` / `LoadQueue.scala` (interconnect layer)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc` (the LSQ wrapper)
> **Implementation:** `pymtl3/o3/lsq_v2/lsq_parent_cl.py`
> **ADRs carried:** 0007 (IEW sibling), 0010 (retire_pos), 0013 (TLBI), 0020 (LSQ-owns-re-execution), 0022 (tags), 0024 (dispatch-time insert), 0033 (IQ completion ports), 0041 (barrier placeholders), 0042 (anchor law)

LSQParentCL v2 instantiates the eleven v2 sub-blocks plus the amended v1 DTLBProbeCL, owns **every** external port of Block spec §3 (children have none), and owns exactly three behaviours itself: request fan-in/fan-out (dispatch, execute, commit, squash, TLBI), status aggregation for the backward bus, and the recovery staggering FSM. It holds **no** per-entry state: every queue, pipeline and predictor state lives in a child. Self-contained: this spec + Block §3 define the whole external surface; children define their own internals.

## 0. Inherited Frozen Decisions (no re-litigation)

- **R3/R5:** clean-room `lsq_v2/` package; hard cutover; **no v1 fallback, no runtime A/B switch**.
- **V1′/R5 + I1:** per-flow allocation; atomic range reservation; redirect cancels whole ranges — the parent fans the cancel out, children execute it.
- **I5:** ≤ 1 call per interface per cycle everywhere, including parent↔child edges (multi-entry payloads).
- **D1-R2/I4:** pure post-commit drain; `squash ∩ canWB = ∅` — the parent's squash fan-out never orders a PSQ clear ahead of a canWB skip.
- **E1/I14:** `violation_signal` carries `kind ∈ {raw_nuke, rar_flush_after}`; sticky+ack (ADR 0003).
- **ADR 0041:** barrier placeholders are ordinary VSQ entries with `reqNum = 1` — the parent's insert path treats them like any store.
- **V10:** vector uops enter through the E4 ports at uop granularity; the parent never sees flows.
- **ADR 0013/0020:** TLBI full-flush semantics + eager re-translation, re-homed into the Load/Store pipelines; the parent only aggregates `has_stale`.

## 1. Interfaces

Widths symbolic per Block §2/§3. All external ports are the Block §3.1 table verbatim (frozen + E1–E4 fields) — **this section does not restate their signatures**; it states the parent-side calling discipline and the internal wiring. Per-cycle bounds are Block §3's table.

### 1.1 External (Block §3 — owned here, no child touches them)

CalleeIfcCL inputs buffered into `pending_*` (Layer 1), consumed by the routing logic of §3; CallerIfcCL outputs fired from `@update_once` (Layers 2–4) only. `snoop_resp` is the one combinational same-cycle output (ack of `snoop_inv`).

### 1.2 Internal wiring table (who calls whom; each row ≤ 1 call/port/cycle, multi-entry where marked)

| # | Edge | Payload | Timing |
|---|---|---|---|
| W1 | Dispatch router → VLQ / VSQ / VectorLSQ / StoreSetCL | `enq_alloc(vec_uop? …)` — range alloc (multi-slot payload up to `LoadInsertPorts`/`StoreInsertPorts`); StoreSet `check_inst(pc)` is a **combinational read** during `insert_*` (same-cycle return, ADR 0024 D1) | Layer 1 → children |
| W2 | Issue router → LoadUnit / VectorLSQ / StoreUnit | `execute_load` → LoadUnit s0 accept; `execute_vec_load` → VectorLSQ uop accept; `execute_store_addr`/`execute_vec_store_addr` → StoreUnit STA / VectorLSQ; `execute_store_data` → StoreUnit STD/VStd | Layer 1 |
| W3 | LoadUnit s2 → RAR / RAW / PSQ | RAR `alloc_and_query` (one per in-flight load pass); RAW `register`; PSQ `forward_query` | combinational within the pass |
| W4 | StoreUnit STA s1 → RAW / PSQ / StoreSetCL | RAW `store_addr_writeback` (store-side CAM query); PSQ `write_addr` (data-entry fields + `addrValid` + memoryType); StoreSet `updateLFST(sq_idx, ssid, storeSetHit)` | Layer 2–4 |
| W5 | LoadUnit s3 / MergeBuffer → VLQ | VLQ `mark_committed(lq_idx)` scalar; VLQ `mark_range_committed(start, num)` vector (atomic, per-uop) | Layer 2–4 |
| W6 | LoadUnit s3 → LRQ | LRQ `enqueue(uop, cause, …)` — always ready (I12) | Layer 2–4 |
| W7 | RAW → parent / StoreSetCL | RAW nuke: parent fires `violation_signal(kind='raw_nuke', payload=oldest violating load, rob_idx+sre_id per I13)`; StoreSet `violation(store_pc, load_pc)` trains | Layer 2–4 |
| W8 | RAR (via LoadUnit s3) → parent | `violation_signal(kind='rar_flush_after', payload=violating older load)` — sticky+ack like W7; at most one violation output per cycle: **raw_nuke > rar_flush_after** arbitration (W9) | Layer 2–4 |
| W9 | Violation arbiter | same-cycle RAW and RAR detections: RAW wins (a nuke also kills the RAR window); the loser re-asserts next cycle (sticky state, not dropped) | Layer 2–4 |
| W10 | PSQ write engine → D-Cache port | `dcache_store_pa_req` in order from head, `storesInFlight` cap | Layer 4 |
| W11 | D-Cache resp ports → LoadUnit / PSQ | `LoadDCacheResp`/`StoreDCacheResp` routed by `idx`/`is_frag1` per ADR 0022 | Layer 1 |
| W12 | Commit router → VLQ / VSQ | `commit_loads` → VLQ `pop_by_retire_pos`; `commit_stores` → VSQ `retire_walk` → PSQ `set_canWB(range)` | Layer 1 → 2–4 |
| W13 | Squash fan-out → every child | §3.2 table (ordered) | Layer 1 → 2–4 |
| W14 | StoreSet → LRQ / issue path | LFST wakeup: `wakeup(sq_idx)` unblocks LRQ `C_MA` waiters (Block §6.3); dependents broadcast (v1 mechanism retained, `DependentBroadcastWidth` rate limit) | Layer 2–4 |
| W15 | MergeBuffer → WriteBack ports | `create_vec_load` bundle + vector scoreboard set + `fu_real_complete` | Layer 4 |
| W16 | TLBI router | `tlbi_inv` → LoadUnit + StoreUnit pipelines; `has_stale` aggregation (combinational AND over children) → `tlbi_sync_comp` | Layer 1 / read |
| W17 | Status aggregator | reads VLQ/VSQ/PSQ free+drain state (combinational reads of committed child state) | every cycle |

### 1.3 CallerIfcCL Outputs

All Block §3.1 CallerIfcCL rows are fired **from the parent** (or by a child through a parent-provided bridge — the v1 `sq_store_*_bridge` pattern is retained where pymtl3 `//=` requires it): `lsq_execute_resp`, `violation_signal`, `translate_req` (three-way shared: parent initial path + child re-translation paths alias one DTLB port), `dcache_load_pa_req`, `dcache_store_pa_req`, `dcache_va_probe_req`/`dcache_va_probe_pa` (DTLBProbeCL-driven, parent-held), `fu_real_complete`/`fu_early_complete`/`fu_nack`, `sb_setReg` (+ vector variant, W15), `tlbi_sync_comp`, `bc_contribution`, `snoop_resp`.

## 2. Internal State

| Variable | Type | Description |
|---|---|---|
| `state_recovery[tid]` | FF ∈ {`None`, `LQ_R`, `SQ_R`, `LQ_SQ_R`} | recovery staggering FSM (§4.2); `None` = normal |
| `state_recovery_deadline[tid]` | FF int | cycles remaining in the current recovery phase (≤ 4) |
| `state_stores_to_wb[tid]` | FF int | aggregated PSQ canWB-not-yet-acked count (drives `has_stores_to_wb`) |
| `state_free_lq[tid]` / `state_free_sq[tid]` | FF int | latched per-cycle snapshots of child free counts (read in `@update_once` for the backward bus — last cycle's committed values, correct for a backward bus by construction) |
| `state_violation_hold[tid]` | FF | sticky violation payload register (ADR 0003) + `kind` |
| `pending_*` | Layer 1 buffers | one per external CalleeIfcCL (insert slots, exec slots, commit, squash, tlbi, resp FIFOs) |

The parent holds **no** LQ/SQ entries, no CAMs, no pointer pairs — those are child state (each child spec §2). **State mutation discipline:** `state_*` mutated only in `@update_ff`; CalleeIfcCL methods buffer into `pending_*`; `@update_once` computes routing + next state and fires CallerIfcCL outputs; no interface calls inside `@update_ff`.

## 3. Functionalities

### 3.1 Dispatch / insert routing

1. `insert_load`/`insert_store` (scalar): reserve one VLQ entry / one VSQ entry (`reqNum=1`) + StoreSet prediction (W1) + PSQ slot reservation via VSQ. Barrier placeholders (ADR 0041) take the store path with `barrier=True`.
2. Vector variant (E4a): the payload routes to VectorLSQ which computes the range, asks VLQ (loads) or VSQ+PSQ (stores) for the atomic reservation, and **checks the hand-off assertions** (Block §3.5(a) #1–#4; hard raise on violation).
3. Capacity: inserts are admitted only while `state_recovery[tid] is None` AND the target structure's free count covers the whole request (all-or-nothing, I1) — `rdy()` reflects both; Dispatch additionally consumes the backward-bus free counts (v1 discipline retained; over-capacity insert that slipped past the broadcast is a hard raise inside the method).
4. Index return is combinational (a read of the child's allocation head — ADR 0024 D1).

### 3.2 Squash / redirect fan-out (ordered; one `@update_once` pass, children apply at their edge)

| Order | Child | Action |
|---|---|---|
| 1 | VLQ | cancel entries with `alloc_pos > boundary_pos`; **vector ranges cancel whole** (I1); enqueue-pointer rollback completes the LQ recovery |
| 2 | VSQ | same cancel by position; snapshot-based physical-pointer restore (VSQ §4) |
| 3 | PSQ | clear `addrValid/dataValid/hasException` for canceled slots **outside the keep-window**; `canWB` entries are untouched (I4) |
| 4 | RAR / RAW | free entries whose `robIdx` flushes; the RAW `willRevoke` mask prevents a just-freed entry from firing |
| 5 | LRQ | free flushed `robIdx` entries |
| 6 | MergeBuffer | release slots of canceled uops (whole-uop) |
| 7 | VectorLSQ | cancel in-flight flow issues of canceled uops |
| 8 | StoreSetCL | `squash(squashed_num, tid)` — LFST invalidation |

Loads with an issued-but-incomplete LDA get a compensating `fu_real_complete` (v1 rule). `boundary_pos is None` is a hard error (P7).

### 3.3 Commit routing

`commit_loads` → VLQ `pop_by_retire_pos(tid, retire_pos)` (ADR 0010; retire-watermark + assertion only — the v1 commit-hold is retired, VLQ §3.5). `commit_stores` → VSQ retire walk (advances the virtual deq and the **physical** retire pointer by Σ`reqNum`) → PSQ `set_canWB` for the covered physical range. `nonSpecInstReady(rob_idx)` routes to PSQ (clears the `non_spec` stall; SC branch sets `sc_released` — sole setter, v1 rule) **and, on the SC branch, to StoreUnit `sc_eval`** (the reservation verdict → the resolution `write_data(sc_outcome)` — StoreUnit §2 / PSQ §3.2).

### 3.4 Status aggregation (W17)

Every cycle `up_bc_contribute` fills: `bc_free_lq_entries[tid] = state_free_lq[tid]` (VLQ free), `bc_free_sq_entries[tid] = state_free_sq[tid]` (min of VSQ virtual-free and PSQ physical-free), `bc_iew_has_stores_to_wb` (aggregate of `state_stores_to_wb > 0`). Constraints (v1, retained): `M(s.commit_stores) < U(up_bc_contribute)` and `M(s.store_complete) < U(up_bc_contribute)` — a store committed or acked this cycle is already reflected, so fence.i cannot release before the writeback lands. `update_next_cycle` = PSQ head popped this cycle.

### 3.5 Violation aggregation (W7–W9)

RAW nuke and RAR flush_after share the sticky `violation_signal` port: one payload register, `kind` field per I14; same-cycle arbitration RAW > RAR (loser held, re-asserted — never dropped); a second violation before `violation_ack` is dropped (v1 rule). MDP training fires once per violation (W7).

## 4. Timing

### 4.1 CL layer mapping

| Concern | Layer/site |
|---|---|
| External CalleeIfcCL intake | Layer 1 buffers |
| Routing, arbitration, fan-out, all CallerIfcCL outputs | `@update_once` (Layers 2–4) |
| State commit (recovery FSM, status latches, sticky violation) | `@update_ff` (Layer 5) |
| Child state | children's own `@update_ff` — the parent never mutates child state directly (children expose CalleeIfcCL the parent calls) |

### 4.2 Recovery staggering (the `lqRecoverStall`/`sqRecoverStall` equivalent)

XS staggers LQ (≈3 cycles) and SQ (≈4 cycles) redirect recovery with `recoverStall` holding dispatch. v2 CL: on `ic_squash`, `state_recovery[tid]` runs `LQ_R` (≤ 3 cycles: cancel-clear → pointer rollback → redirect-report) then `SQ_R` (≤ 4 cycles: cancel-clear → enq rollback → snapshot physical-pointer restore → PSQ clean), each step one CL cycle (children's walks are single-pass; the FSM exists to keep insert `rdy()` deasserted and pointer re-report ordering deterministic, not because a walk itself is slow). During recovery: inserts NACK (`rdy()` false), execute/commit calls are buffered and applied after recovery, responses are applied normally. Exit → `None`.

### 4.3 Per-cycle phase ordering

`@update_ff` (children commit, recovery FSM advances, status latches) → `@update_once` (status aggregation reads committed state; violation arbitration; routing of this cycle's buffered inputs; CallerIfcCL outputs). Same-cycle hazard: a store committed at edge N is visible to `up_bc_contribute` at N+1's `@update_once` — by construction for the backward bus (v1 constraint above).

### 4.4 Operation latencies

| Operation | Latency |
|---|---|
| insert → child reservation visible | 1 cycle (edge commit) |
| squash → children clean + inserts re-admitted | ≤ 3 (LQ) / ≤ 4 (SQ) cycles, pipelined per §4.2 |
| violation detection → `violation_signal` asserted | same cycle (Layer 4), sticky until ack |

## 5. Simplifications and Explicitly Out of Scope

- No Sbuffer, no O3↔PL2 wiring, no Uncache queue (I10/I11) — drain is direct PA, TB-served.
- Per-thread partitioning of all structures follows the v1 model (XS is single-threaded); thread interleave is a non-goal.
- The parent performs no data-path computation: no forwarding, no address math, no mask merging (all in LoadUnit/StoreUnit/PSQ/MergeBuffer).
- No MMIO ROB-head ordering or bus side-effect modelling (I11).
- No `preCommitPtr` / pre-commit drain anywhere (D1-R2).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LSQParent/`

| File | Red test |
|---|---|
| `test_walking_skeleton.py` | **first**: v2 parent with real children instantiated but zero forwarding/prediction — scalar load+store complete end-to-end through the TB responders (bring-up step 1 of the plan §1.3) |
| `test_insert_routing.py` | scalar + barrier-placeholder + vector insert routing; all-or-nothing reservation under partial capacity; combinational index return |
| `test_squash_fanout.py` | fan-out order effects: whole-range cancel (vector); `canWB` untouched (I4); compensating `fu_real_complete` for issued-incomplete loads |
| `test_recovery_stall.py` | inserts NACK during `LQ_R`/`SQ_R`; re-admitted after exit; deterministic cycle counts (3/4) under det=1 |
| `test_status_aggregation.py` | backward-bus fields vs child state; the two fence.i ordering constraints (`M(commit_stores) < U(bc)`, `M(store_complete) < U(bc)`) |
| `test_violation_arbitration.py` | RAW > RAR same-cycle; loser re-asserts; second violation before ack dropped; `kind` field correct |

## 7. v1 Delta

Replaces `LSQParentCL_SubBlock_Spec.md` **wholesale**: v1's LQCore/SQStore/StoreSet wiring, the drain FSM (`ic_drain` already deleted), and the `up_squash_walk` shape are superseded by the W1–W17 wiring table, the ordered squash fan-out, and the recovery FSM. v1's `state_lq`/`state_sq` per-entry bookkeeping moves to VLQ/VSQ; v1's `sq_snap/sq_alloc` snapshot discipline is generalized into the VSQ snapshot queue. The external surface is unchanged except Block §3 E-fields.

## 8. Open Items

None.

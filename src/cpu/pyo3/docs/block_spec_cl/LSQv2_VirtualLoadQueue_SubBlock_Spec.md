# LSQv2_VirtualLoadQueue (VLQ) — the load program-order ledger — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3 (call discipline), §4 (sub-block map)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W5/W12/W13/W17
> **Behavioral reference:** XS `VirtualLoadQueue.scala` (XS spec §7.1)
> **gem5 reference:** none (gem5 LQ is a linear array with commit-pop; the completion-driven ledger is XiangShan-specific)
> **Implementation:** `pymtl3/o3/lsq_v2/virtual_load_queue_cl.py`
> **ADRs carried:** ADR 0010 (positional discipline P7 — reused for the retire watermark), ADR 0024 D1 (combinational index return)

The VLQ stores **no data and judges no violations**. It is the single authority on *load program order*: every load **flow** occupies consecutive entries from dispatch to completion, completion is marked on the entry, and entries leave **in program order driven by completion** — never by ROB commit. The dequeue pointer is exported as `ld_wb_ptr` ("oldest not-yet-completed load"), the program-order reference point RAR and LRQ consume. One sentence: **record order, record completion, export the program-order reference point.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **R5 / I1:** one LSQ entry per **flow**; a vector uop reserves `num_ls_elem` **consecutive** entries atomically; redirect cancels whole ranges. The boundary can never split a range (all entries of a range share one `rob_idx`) — asserted, not assumed.
- **V6 / I2:** `num_ls_elem ≤ MaxFlowNum = VLEN/8` (Block §2.1); `VLQSize` from Block §2.2; **no local constants anywhere in this spec's implementation**.
- **V13:** parity `VLQSize = 120`, scaled-down 24 (Block §2.4); `VLQSize ≥ MaxFlowNum` is a config constraint (Block §2.6).
- **I5:** ≤ 1 call per interface per cycle; multi-entry payloads.
- **I6:** det=1; all walks iterate by entry index.
- **I12:** `LRQSize == VLQSize` — the LRQ's always-ready enqueue is budgeted against this capacity.
- **Parent §3.2 (order 1):** VLQ is first in the squash fan-out; its enqueue-pointer rollback completes LQ recovery.
- **Parent §4.2:** LQ recovery ≤ 3 CL cycles (`cancel-clear → pointer rollback → redirect-report`), driven by the parent `state_recovery` FSM (`LQ_R`).
- **Named-semantics trap (XS §7.1, verbatim):** `committed` here means **"executed, result valid"** — it has **nothing** to do with ROB commit. Every use of the word "commit" inside this spec means *completion*; ROB retirement is always spelled out as **retire**.

## 1. Interfaces

All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and are applied in the VLQ's single `@update_once` pass (§4.1). Widths: `LqIdxW = ceil(log2(VLQSize))`; internal pointers are **monotone extended counters** (never wrapped; the physical slot is `ptr mod VLQSize`) — the CL equivalent of XS's ptr + wrap-bit. `NumLsElemW` from Block §2.1.

### 1.1 CalleeIfcCL (called by the parent / siblings)

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `enq_alloc` | Dispatch router (W1) | `(tid, reqs: [(rob_idx, isvec, num_ls_elem)] ≤ LoadInsertPorts)` | 1 call | **All-or-nothing range reservation.** Admitted only while not recovering AND `free_count_reg ≥ Σ num_ls_elem` (the registered, pre-scan free count — §4.1). On admit: allocate `Σ num_ls_elem` consecutive extended positions, carve per-request ranges in payload order, return the per-request start positions **combinationally** (ADR 0024 D1). On NACK: no state change. |
| `mark_committed` | LoadUnit s3 (W5) | `(tid, marks: [(lq_idx, rob_idx)] ≤ LoadPorts)` | 1 call | Scalar completion marks: set `committed` on each entry. The caller asserts finality (LoadUnit §3 decision table); a replay-needed load is **not** marked and re-marks only after its successful re-execution. |
| `mark_range_committed` | MergeBuffer (W5) | `(tid, start, num, rob_idx)` | 1 call (≤ `VLoadPorts` uops complete per cycle) | Vector completion mark: set `committed` on **all** entries of `[start, start+num)` **atomically** (one pass, visible as one edge). Asserts the range matches a live vector allocation exactly (§3.2). |
| `cancel_after` | Squash fan-out (W13, order 1) | `(tid, boundary_pos)` | 1 call | Cancel every entry whose allocation position is `> boundary_pos`. `boundary_pos = None` is a hard error (P7 discipline, parent §3.2). |
| `pop_by_retire_pos` | Commit router (W12) | `(tid, retire_pos)` | 1 call | **Compatibility sink for the frozen `commit_loads` port — it does NOT free entries** (§3.5). Advances the retire watermark and enforces the retire-ordering assertions. |

### 1.2 Combinational reads (no call; read by parent W17 / RAR / LRQ / dispatch)

| Read | Consumer | Value |
|---|---|---|
| `ld_wb_ptr` | RAR (registration + release), LRQ (`C_RAR` unblock) | `state_deq_ptr[tid]` — allocation position of the oldest entry not yet dequeued. **Monotone non-decreasing.** |
| `free_count` | Dispatch router (via `rdy()`), status aggregation (W17) | `VLQSize − valid_count` (committed state; freed-this-cycle entries count from the next edge — §4.1). |
| `valid_count` / `empty` / `full` | Status aggregation | `enq_ptr − deq_ptr` / `== 0` / `== VLQSize`. |
| `recovering` | Dispatch `rdy()` | True while the parent `state_recovery` LQ_R sequence involving this tid is in flight (parent §4.2). |

### 1.3 CallerIfcCL Outputs

None. The VLQ never calls out; the redirect report (§3.4 step 3) is a combinational read by the dispatch router, and dequeue events are observable via exported counters (§3.6).

**Latency rationale (per port):** `enq_alloc` must be combinational-return because dispatch consumes the indices in the same cycle (XS `LsqEnqCtrl` precomputes and VLQ asserts equality — the CL model inverts this: VLQ is the single source, no precompute to check). `mark_*` are fire-and-forget (1 edge to visible). `cancel_after` is consumed in the same cycle's pass (squash fan-out runs before the dequeue scan — §4.1). `pop_by_retire_pos` is bookkeeping-only, so its latency is irrelevant to correctness.

## 2. Internal State

Per-thread (v1 partitioning discipline, parent §5): `state_vlq[tid] = { entries, enq_ptr, deq_ptr, retire_pos, recovering_step }`.

| Field | Reset | Written by (single writer rule) | Meaning |
|---|---|---|---|
| `entries[i]` for `i ∈ [0, VLQSize)` | `{allocated=False}` | `enq_alloc` / `mark_*` / `cancel_after` / dequeue scan — each field has exactly one writer per pass (§4.1 order) | The physical ring. |
| `entries[i].allocated` | `False` | `enq_alloc` sets; dequeue scan and `cancel_after` clear | Entry occupied. |
| `entries[i].rob_idx` | — | `enq_alloc` (only) | The owning load's ROB index; flush-consistency and debug key. All entries of a vector range carry the same value. |
| `entries[i].isvec` | `False` | `enq_alloc` (only) | Vector flow marker (statistics/debug — XS parity). |
| `entries[i].committed` | `0` on allocation | `mark_committed` / `mark_range_committed` (only) | **"Executed & result valid"** (§0 trap). Never cleared by anything except re-allocation. |
| `entries[i].vec_head` + `entries[i].head_num` | `False` / `0` | `enq_alloc` (only) | Range-head marker and its `num_ls_elem` — used **only** by the §3.2 atomicity assertion and §3.4 no-split assertion (debug-strength, not load-bearing). |
| `entries[i].debug_paddr` | — | `mark_committed` (optional) | Differential-testing aid (XS `debug_mmio`/`debug_paddr` role). |
| `state_enq_ptr` | `0` | `enq_alloc` (+ Σ), `cancel_after` (− Σ) — recovery rollback | Monotone extended allocation frontier. |
| `state_deq_ptr` | `0` | dequeue scan (only) | Monotone extended dequeue frontier = `ld_wb_ptr`. |
| `state_retire_pos` | `−1` | `pop_by_retire_pos` (only) | Watermark of ROB-retired positions (assert oracle, §3.5). |
| `pending_*` | — | Layer 1 buffers | This cycle's buffered calls. |

**Mutation discipline:** pointers move only inside the VLQ's `@update_once`; `committed` is written by exactly the two mark ports; nothing outside the VLQ ever touches `entries`. A freed slot's fields (other than `allocated`) are stale until re-allocation overwrites them — readers must check `allocated` first (XS parity: `Reg` no-reset fields).

## 3. Functionalities

### 3.1 Dispatch allocation (`enq_alloc`)

1. **Admission:** NACK unless `not recovering` AND `free_count_reg ≥ Σ_req num_ls_elem`. All-or-nothing across the whole payload — a partial payload never allocates (parent §3.1 #3; I1).
2. **Carving:** allocate a contiguous block of `Σ num_ls_elem` extended positions starting at `state_enq_ptr`; per-request range `r` spans `[start_r, start_r + num_r)`; write `allocated / rob_idx / isvec / vec_head / head_num` and clear `committed` on every entry. Physical wrap (`start mod VLQSize + num > VLQSize`) is legal and handled by extended arithmetic — the wrap-aware hit test of XS becomes arithmetic on monotone counters.
3. **Index return:** `start_r` per request, combinational.
4. **Defensive asserts (hard raise):** every request's `num_ls_elem ∈ [1, MaxFlowNum]`; no entry written was already `allocated` (guaranteed by admission, checked anyway — XS parity "断言不得重复分配已占用表项"); the request's `rob_idx` is not flushed by the active redirect (the dispatch router filters same-cycle enqueue-cancels — XS `enqCancel` — this is the backstop).

### 3.2 Completion marking (`mark_committed` / `mark_range_committed`)

1. Scalar: for each `(lq_idx, rob_idx)`: the entry must be `allocated`, not yet `committed`, and `rob_idx`-match — else hard raise. Same-cycle cancel precedence: a mark whose entry is canceled **this same pass** is **dropped silently** (the load was killed; its writeback is moot); a mark onto an entry canceled at an **earlier** cycle is a hard error (LoadUnit guarantees kills precede s3 — LoadUnit spec §3).
2. Vector: `(start, num)` must match a live range exactly — `entries[start].vec_head ∧ head_num == num` and all of `[start, start+num)` allocated, un-committed, same `rob_idx`, `isvec` — then **all** entries set `committed` in this one pass (one edge, no intermediate state observable). Per-uop atomicity is the whole point: the uop's VLQ range either fully completed or not at all (MergeBuffer whole-uop completion drives this — MergeBuffer §3).

### 3.3 Completion-driven dequeue (the load leaves at completion, in program order)

Every cycle, the dequeue scan walks from `state_deq_ptr` over the **committed-state** entries (marks arriving this cycle take effect next cycle — §4.1) and frees the **maximal contiguous prefix** of `allocated ∧ committed` entries: clear `allocated`, advance `state_deq_ptr` by the freed count. The walk is unbounded (a single `@update_once` pass; §5 drops XS's `CommitWidth=8` scan bound).

- **Why completion-driven and not retire-driven (normative):** `ld_wb_ptr` must mean *"the oldest load that has not finished executing"* because RAR's registration condition ("do older un-finished loads exist that might still execute and read newer data?") and LRQ's `C_RAR` unblock are defined against exactly that frontier. Freeing at ROB retire would lag completion and over-register; XS frees at completion and so does v2.
- **Same-cycle redirect masking (XS `deqInSameRedirectCycle` equivalent):** the pass applies `cancel_after` **before** the scan (§4.1), so an entry canceled this cycle is invisible to the scan and cannot carry the pointer away.
- Freed entries return to the free pool **at the next edge** (`free_count` is registered) — the freed-slot-next-cycle rule, identical to LQSupport FreeList FL-2.

### 3.4 Redirect cancel & recovery (`cancel_after`)

Three steps, one CL cycle each, driven by the parent `LQ_R` state (parent §4.2); the VLQ participates in all three:

| Step | Action | XS equivalent |
|---|---|---|
| 1. cancel-clear | Clear `allocated` on every entry with position `> boundary_pos`. **Whole-range guarantee:** assert the boundary never lands strictly inside a live vector range (all range entries share `rob_idx`, and the boundary is instruction-granular — a split would be a protocol bug upstream). | P0 |
| 2. pointer rollback | `state_enq_ptr −= cancel_count` where `cancel_count` counts **entries** (Σ `num_ls_elem` of canceled ranges + canceled scalars). No new allocation may be in flight (dispatch is NACKed during recovery — asserted). | P2 (`redirectCancelCount`) |
| 3. redirect report | Expose the recovered `state_enq_ptr` to the dispatch router (combinational read; the router re-bases its allocation head) and signal LQ-recovery done to the parent FSM. | P3 (`lqRedirect` → `LsqEnqCtrl`) |

Observable dispatch stall ≤ 3 cycles (`lqRecoverStall` equivalent, parent §4.2). `state_deq_ptr` never moves during recovery — dequeue restarts against the recovered state next cycle.

### 3.5 `pop_by_retire_pos` — the frozen `commit_loads` compatibility sink

The external `commit_loads(tid, youngest_seqnum, retire_pos)` port stays frozen and callable (Block §3.1); the parent routes it here (W12). In v2 it has **no freeing effect** — the v1 semantics (pop LQ head at ROB commit) is **migrated** to the completion-driven dequeue (§3.3). What remains:

1. **Watermark:** `state_retire_pos := retire_pos` (must be `≥` the old value; equal = legal no-op).
2. **Retire-ordering assertion (hard raise):** every position in `(old watermark, retire_pos]` must be dequeued **by the end of this cycle** — equivalently `retire_pos < deq_ptr_after_this_pass`. *Why this is an invariant:* retirement is in-order and requires completion, and the scan frees the maximal contiguous completed prefix, so any retiring position is necessarily already past the dequeue frontier (the one exception — completing at N, retiring at N+1 — is covered by this pass's scan, hence "by the end of this cycle").
3. `youngest_seqnum` is a diagnostic mirror (v1 parity), ignored functionally.

**The v1 `older_stores_scanned` commit-hold does not gate anything here.** Its v1 purpose (a load must not leave the LQ while an older store has not run its translate-time violation scan) is subsumed in v2 by RAW **registration**: an at-risk load stays registered in LoadQueueRAW until *all older store addresses are ready* (RAW §3 release condition) — the store's scan finds it there, independent of VLQ dequeue. The migration is recorded in §7.

### 3.6 Exports & observability

`ld_wb_ptr` (= `state_deq_ptr`), `free_count`, `valid_count`, `empty`, `full`, `recovering`, recovered-`enq_ptr` (§3.4 step 3). Counters (always-on, for tests and trace): `deq_per_cycle`, `enq_per_cycle`, `cancel_count_total`, marks dropped by same-cycle-cancel (must stay 0 in healthy runs unless redirects coincide with s3 writebacks — LoadUnit suppression makes even that rare; the counter distinguishes).

## 4. Timing

### 4.1 Intra-pass order (one `@update_once`, deterministic; det=1)

1. apply `pending_cancel_after` (clear `allocated`; recovery steps 1–3 coordinate with the parent FSM);
2. dequeue scan on **committed-state** entries (this cycle's marks excluded; this cycle's cancels included) → `deq_ptr_next`, freed count;
3. apply `pending_pop_by_retire_pos` (asserts against `deq_ptr_next`);
4. apply `pending_mark_committed` / `pending_mark_range_committed` (same-cycle-cancel marks dropped);
5. apply `pending_enq_alloc` — admission checks against `free_count_reg` (**pre-scan**: freed-this-cycle entries are not allocatable this cycle);
6. `@update_ff`: commit `entries`/pointers/watermark/`free_count_reg`.

**Same-cycle hazards closed by this order:** cancel-before-scan (§3.3), retire-assert-sees-this-scan (§3.5), mark-after-cancel drop (§3.2), alloc-not-seeing-freed-same-cycle (FL-2 parity).

### 4.2 Layer mapping & latencies

| Operation | Latency |
|---|---|
| `enq_alloc` → entries visible / indices returned | combinational return; state at next edge |
| `mark_*` → `committed` visible to the dequeue scan | next cycle (1 edge) |
| `mark_*` → entry freed (if prefix contiguous) | +1 cycle |
| `cancel_after` → dispatch re-admitted | ≤ 3 cycles (parent `LQ_R`) |
| `pop_by_retire_pos` | same-pass bookkeeping |

| Concern | Layer/site |
|---|---|
| Intake (`pending_*`) | Layer 1 |
| Scan / carving / rollback / asserts | `@update_once` |
| State commit | `@update_ff` |

### 4.3 Recovery timeline (matches parent §4.2, XS P0/P2/P3)

Cycle 1 cancel-clear → cycle 2 pointer rollback → cycle 3 report + FSM exit. The VLQ's walk itself is single-pass; the FSM exists for insert-NACK determinism and pointer re-report ordering, not for walk speed (parent §4.2 rationale).

## 5. Simplifications and Explicitly Out of Scope

- **No `LSQEnqWidth` precomputed pointer vector** (XS §7.1 has an 8-deep `enqPtrExt` register file): the CL model carves ranges arithmetically from one monotone pointer — one pass, no pointer vector to keep coherent.
- **Unbounded dequeue walk** (XS scans `CommitWidth=8`/cycle): a single-pass walk frees the whole contiguous completed prefix. Safe because every `ld_wb_ptr` consumer is combinational; timing-faithful to v1 whose own `commit_loads` pop was position-unbounded. Cycle-parity comparisons must note this (XS-parity would need a width cap — not modelled).
- No `debug_mmio` bit (v1/XS differential aids are covered by `debug_paddr`).
- No dedicated `lqDeq` event port (XS feeds `LsqEnqCtrl` a registered count): the dispatch router reads `free_count`/`enq_ptr` combinationally (§3.6) — one less registered path, same information.
- Out of scope: anything data-path (LoadUnit), violation judgement (RAR/RAW), retry scheduling (LRQ), snoop handling (E1 → RAR).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_VirtualLoadQueue/`

Red tests first (spec-set §6 discipline); det=1 everywhere (I6). Config: parity AND `MinimalLsqV2Config` (Block §2.4).

| File | Obligation |
|---|---|
| `test_fifo_alloc_dealloc.py` | FIFO discipline: alloc order = position order; free-count reflects admits/NACKs; all-or-nothing NACK leaves zero residue; double-alloc assert fires on a forced corruption. |
| `test_range_reservation_wrap.py` | `num_ls_elem` ranges (1..`MaxFlowNum`) incl. physical wrap (fill to `VLQSize − k` then allocate across the seam); no overlap; `vec_head/head_num` set; `VLQSize ≥ MaxFlowNum` boundary case. |
| `test_completion_driven_dequeue.py` | Out-of-order completion: holes block the scan; prefix frees atomically; `committed` marks arriving same cycle as scan take effect next cycle; **`commit_loads` (pop_by_retire_pos) never frees anything** — entries stay until completion-order dequeue. |
| `test_redirect_range_cancel.py` | Boundary inside a vector range → assert fires; boundary at range head → whole range canceled, `enq_ptr` rolled back by Σ`num_ls_elem`; scalar + vector mix; same-cycle cancel+mark → drop, counter increments; same-cycle cancel+dequeue-scan → canceled entry not dequeued. |
| `test_ldwbptr_monotonicity.py` | `ld_wb_ptr` non-decreasing under every operation incl. recovery; equals oldest un-dequeued position after every edge; RAR/LRQ consumer view is consistent within a cycle. |
| `test_retire_watermark.py` | `pop_by_retire_pos` walk asserts: retire-before-complete (forced) → hard raise; retire of a position freed this same pass's scan → passes; equal watermark no-op; `None` boundary → hard error. |

## 7. v1 Delta (what this retires)

- **Replaces** the order bookkeeping of `LQCoreCL_SubBlock_Spec.md` (`state_lq` `valid/completed` fields, the LQ head walk) and the `lq_idx` allocation in `LSQParentCL_SubBlock_Spec.md` (v1 §1.2 dispatch path): allocation, completion marking and freeing move here; LQCoreCL itself is retired by LoadUnit + RAR/RAW/LRQ.
- **Semantic migration 1 — pop timing:** v1 `commit_loads` popped the LQ head at ROB commit (LSQ_Block_Spec §1.3, ADR 0010/P7). v2 frees at completion in program order (§3.3) and turns the frozen port into the §3.5 watermark+assert sink. P7's positional discipline survives *inside* the watermark assertion.
- **Semantic migration 2 — `older_stores_scanned` hold:** v1 gated the commit-pop on the load-side materialised bit (LSQ_Block_Spec §3.10, ADR 0042 Design B). v2 needs no VLQ-side hold: the at-risk window is carried by LoadQueueRAW registration (RAW release = all older store addresses ready). The bit, `sq_snap`, and `state_sq_oldest_unscanned` LQ-side consumers are retired with LQCoreCL.
- **Semantic migration 3 — strictly-ordered head-poll:** v1 strictly-ordered loads polled `local_idx == lq_head` inside the LQ entry FSM (GAP-4B/ADR 0020). v2 expresses this as LRQ cause `C_SO` blocking until the load is at the head (LRQ spec §3); the VLQ is not involved.
- **New:** `ld_wb_ptr` export (no v1 counterpart — v1 had no RAR), per-uop atomic range marks (v1 had no vector memory).

## 8. Open Items

None.

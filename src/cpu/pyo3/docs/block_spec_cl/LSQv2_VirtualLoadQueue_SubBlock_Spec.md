# LSQv2_VirtualLoadQueue (VLQ) — the load program-order ledger — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3 (call discipline), §4 (sub-block map)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2b rows W1/W5/W12/W13/W17
> **Behavioral reference:** XS `VirtualLoadQueue.scala` (XS spec §7.1)
> **gem5 reference:** none (gem5 LQ is a linear array with commit-pop; the completion-driven ledger is XiangShan-specific)
> **Implementation:** `pymtl3/o3/lsq_v2/virtual_load_queue_cl.py`
> **ADRs carried:** ADR 0010 (positional discipline P7 — reused for the retire watermark), ADR 0024 D1 (combinational index return), **ADR 0043 §6a (VLQ is per-uop — the authority for this spec's shape; Block I1/I12 in their rewritten Wave-1 forms)**

The VLQ stores **no data and judges no violations**. It is the single authority on *load program order* at **uop granularity** (ADR 0043 §6a): **ONE entry per load uop** at dispatch (a scalar load = 1 uop = 1 entry), allocated in program order, completion marked on the entry, freed at **uop completion** — entries leave **in program order driven by completion**, never by ROB commit. **cflows never enter the VLQ** (the LRQ houses them — [LSQv2_LoadQueueReplay_SubBlock_Spec.md](LSQv2_LoadQueueReplay_SubBlock_Spec.md) §0). The dequeue pointer is exported as `ld_wb_ptr` ("oldest not-yet-completed load uop"), the program-order reference point RAR and LRQ consume. One sentence: **record order, record uop completion, export the program-order reference point.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **ADR 0043 §6a / Block I1 (per-uop allocation, the rewritten form):** ONE VLQ entry per load **uop** at dispatch, in order; freed at uop completion (mirrors the VSQ's per-uop shape). **[SUPERSEDED:** the per-flow range reservation (`num_ls_elem` consecutive entries), the `enq_alloc` range arithmetic, whole-range marking, and the range-splitting squash rules are retired — a per-uop mark instead; squash is uop-granular (no ranges to split — B-13 closes by construction); both queues share the uop-granular retire space (A-2 closes).]
- **D-1=B (Block §0):** all uops of one vector instruction share ONE ROB entry — `rob_idx` is NOT unique per uop; the VLQ's functional key is the entry's own allocation position (`lq_idx`, the `insert_load` return), with `rob_idx` carried for flush filtering and debug only.
- **V6 / I2:** `VLQSize` from Block §2.2; widths symbolic (**`LQIdxW`** — the canonical spelling, Block §2's "one width home"); **no local constants anywhere in this spec's implementation**. (`nsLsElem`/`NsLsElemW` remain Block §2.1 parameters — the dispatch payload's static worst-case flow count, I15 — but the VLQ no longer consumes them: no range arithmetic exists here.)
- **V13:** parity `VLQSize = 120`, scaled-down 24 (Block §2.4). ~~`VLQSize ≥ MaxFlowNum` is a config constraint~~ — **SUPERSEDED** (Block §2.6: per-uop bounds replace it; the VLQ holds one entry per uop, and the per-uop LRQ bound is `LRQSize ≥ MaxFlowNum`).
- **I5:** ≤ 1 call per interface per cycle; multi-entry payloads.
- **I6:** det=1; all walks iterate by entry index.
- ~~**I12 (old form):** `LRQSize == VLQSize` — the LRQ's always-ready enqueue is budgeted against this capacity~~ — **SUPERSEDED** (Block I12 rewritten: the LRQ is generation-backpressured — LRQ-full stalls cflow generation at the source — and `LRQSize` is an independent throughput parameter; no VLQ capacity is budgeted for the LRQ).
- **Parent §3.2 (order 1):** VLQ is first in the squash fan-out; its enqueue-pointer rollback completes LQ recovery.
- **Parent §4.2:** LQ recovery ≤ 3 CL cycles (`cancel-clear → pointer rollback → redirect-report`), driven by the parent `state_recovery` FSM (`LQ_R`).
- **Named-semantics trap (XS §7.1, verbatim):** `committed` here means **"executed, result valid"** — it has **nothing** to do with ROB commit. Every use of the word "commit" inside this spec means *completion*; ROB retirement is always spelled out as **retire**.

## 1. Interfaces

All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and are applied in the VLQ's single `@update_once` pass (§4.1). Widths: **`LQIdxW` per Block §2's "one width home" table** (the same width every `lq_idx` carrier in the set uses; defined once there, cited here — **no local `...IdxW = ceil(log2(...))` definition exists in this file**); internal pointers are **monotone extended counters** (never wrapped; the physical slot is `ptr mod VLQSize`) — the CL equivalent of XS's ptr + wrap-bit.

### 1.1 CalleeIfcCL (called by the parent / siblings)

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `enq_alloc` | Dispatch router (W1) | `(tid, reqs: [(rob_idx, isvec)] ≤ LoadInsertPorts)` | 1 call | **All-or-nothing per-uop allocation.** Admitted only while not recovering AND `free_count_reg ≥ len(reqs)` (the registered, pre-scan free count — §4.1). On admit: allocate ONE extended position per request — one per load **uop** (scalar = 1 uop = 1 entry) — and return the per-request entry ids (`lq_idx`) **combinationally** (ADR 0024 D1). On NACK: no state change. |
| `mark_committed` | LoadUnit s3 (scalar, W5) / MergeBuffer (vector per-uop, W5) | `(tid, marks: [(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts)` | 1 call | **Uop completion mark**: set `committed` on the named entry. Scalar: LoadUnit s3 of a completing scalar uop (the caller asserts finality — LoadUnit §3 decision table); a replay-needed load is **not** marked and re-marks only after its successful re-execution. Vector: the MergeBuffer at **per-uop completion** (the uop's bitmap fills — Q40, MergeBuffer §3), **including the ZERO-PARTICIPATION uop, which completes VACUOUSLY at the `alloc_slot`/`vec_exec_context` edge (ADR §15 R2 — `vstart ≥ vl` or every element masked off: no cflow can ever arrive, so it fires its ONE `create_vec_load` with the undisturbed `old_vd` and marks here; MergeBuffer §3.2 #1/#3)**; a **never-completing** uop holds its entry open — a parked pass or an unfillable bitmap (the load's R2 analog — Block §6.4 step 3; **a FAULTING access completes and marks, F-32**). **Payload form confirmed (C1-6):** `(tid, [(lq_idx, rob_idx)])` — the `lq_idx` is the uop's VLQ entry (this structure's functional key; `rob_idx` alone is NOT uop-unique under D-1=B, §0) and `rob_idx` rides for the §3.2 flush/assert check. The two producers' payloads match this tuple: LoadUnit's scalar mark is `(tid, lq_idx, rob_idx)` (LoadUnit §1.2) and the MergeBuffer's W5 edge is being aligned to the same pair (MB §1.2 — the MB slot already holds `entry_id` = the VLQ entry, MB §2; the V family's pass carries that edit). |
| ~~`mark_range_committed`~~ | ~~MergeBuffer (W5)~~ | ~~`(tid, start, num, rob_idx)`~~ | — | **SUPERSEDED (ADR 0043 §6a):** whole-range marking is retired — a vector uop occupies ONE entry, so its completion is ONE `mark_committed` on that entry (the per-uop mark). *[Cross-family note — the parent §1.2b W5 row and MergeBuffer §1.2 carry the per-uop `mark_committed` form (parent §1.2b W5: "Vector per-uop completion mark (ONE per load uop; the per-flow `mark_range_committed(start, num)` is superseded)", plus MB §1.2's per-uop row), so the earlier "their specs update in their own Gate-2 passes" caveat is struck. **That residual too is resolved:** MergeBuffer §1.2's payload tuple is **`(tid, [(lq_idx, rob_idx)])`** — the former `(tid, rob_idx)` form is **struck** there (it cannot name a sibling uop under D-1=B, where siblings share `rob_idx`) and the MB slot's `entry_id` **is** the `lq_idx` (C1-6/M16) — so the W5 producer matches this structure's `mark_committed` payload **exactly** (§1.1) and **no residual remains**.]* |
| `cancel_after` | Squash fan-out (W13, order 1) | `(tid, boundary_pos)` | 1 call | Cancel every **uop entry** whose allocation position is `> boundary_pos` — uop-granular; **no range-split rule exists** (a canceled uop's in-flight cflows die via the LRQ kill filter — LRQ §3.5). `boundary_pos = None` is a hard error (P7 discipline, parent §3.2). |
| `pop_by_retire_pos` | Commit router (W12) | `(tid, retire_pos)` | 1 call | **Compatibility sink for the frozen `commit_loads` port — it does NOT free entries** (§3.5). Advances the retire watermark and enforces the retire-ordering assertions. |

### 1.2 Combinational reads (no call; read by parent W17 / RAR / LRQ / dispatch)

| Read | Consumer | Value |
|---|---|---|
| `ld_wb_ptr` | RAR (registration + release), LRQ (`C_RAR` unblock, oldest-first selection) | `state_deq_ptr[tid]` — allocation position of the oldest entry (= the oldest not-yet-completed load **uop**) not yet dequeued. **Monotone non-decreasing.** |
| `free_count` | Dispatch router (via `rdy()`), status aggregation (W17) | `VLQSize − valid_count` (committed state; freed-this-cycle entries count from the next edge — §4.1). |
| `valid_count` / `empty` / `full` | Status aggregation | `enq_ptr − deq_ptr` / `== 0` / `== VLQSize`. |
| `recovering` | Dispatch `rdy()` | True while the parent `state_recovery` LQ_R sequence involving this tid is in flight (parent §4.2). |

### 1.3 CallerIfcCL Outputs

None. The VLQ never calls out; the redirect report (§3.4 step 3) is a combinational read by the dispatch router, and dequeue events are observable via exported counters (§3.6).

**Latency rationale (per port):** `enq_alloc` must be combinational-return because dispatch consumes the indices in the same cycle (XS `LsqEnqCtrl` precomputes and VLQ asserts equality — the CL model inverts this: VLQ is the single source, no precompute to check). `mark_committed` is fire-and-forget (1 edge to visible). `cancel_after` is consumed in the same cycle's pass (squash fan-out runs before the dequeue scan — §4.1). `pop_by_retire_pos` is bookkeeping-only, so its latency is irrelevant to correctness.

## 2. Internal State

Per-thread (v1 partitioning discipline, parent §5): `state_vlq[tid] = { entries, enq_ptr, deq_ptr, retire_pos, recovering_step }`.

| Field | Reset | Written by (single writer rule) | Meaning |
|---|---|---|---|
| `entries[i]` for `i ∈ [0, VLQSize)` | `{allocated=False}` | `enq_alloc` / `mark_committed` / `cancel_after` / dequeue scan — each field has exactly one writer per pass (§4.1 order) | The physical ring — **one entry per load uop**. |
| `entries[i].allocated` | `False` | `enq_alloc` sets; dequeue scan and `cancel_after` clear | Entry occupied. |
| `entries[i].rob_idx` | — | `enq_alloc` (only) | The owning load uop's ROB index (shared by all uops of one vector instruction — D-1=B); flush-consistency and debug key. NOT a unique uop key (§0). |
| `entries[i].isvec` | `False` | `enq_alloc` (only) | Vector uop marker (statistics/debug — XS parity). |
| `entries[i].committed` | `0` on allocation | `mark_committed` (only — scalar and vector callers alike) | **"Executed & result valid"** (§0 trap). Never cleared by anything except re-allocation. |
| ~~`entries[i].vec_head` + `entries[i].head_num`~~ | — | — | **SUPERSEDED (ADR 0043 §6a):** range-head markers are retired — no ranges exist; nothing load-bearing ever read them. |
| `entries[i].debug_paddr` | — | `mark_committed` (optional) | Differential-testing aid (XS `debug_mmio`/`debug_paddr` role). |
| `state_enq_ptr` | `0` | `enq_alloc` (+ count), `cancel_after` (− count) — recovery rollback | Monotone extended allocation frontier. |
| `state_deq_ptr` | `0` | dequeue scan (only) | Monotone extended dequeue frontier = `ld_wb_ptr`. |
| `state_retire_pos` | `−1` | `pop_by_retire_pos` (only) | Watermark of ROB-retired positions (assert oracle, §3.5). |
| `pending_*` | — | Layer 1 buffers | This cycle's buffered calls. |

**Mutation discipline:** pointers move only inside the VLQ's `@update_once`; `committed` is written by exactly one mark port; nothing outside the VLQ ever touches `entries`. A freed slot's fields (other than `allocated`) are stale until re-allocation overwrites them — readers must check `allocated` first (XS parity: `Reg` no-reset fields).

## 3. Functionalities

### 3.1 Dispatch allocation (`enq_alloc` — per-uop)

1. **Admission:** NACK unless `not recovering` AND `free_count_reg ≥ len(reqs)`. All-or-nothing across the whole payload — a partial payload never allocates (parent §3.1 #3; I1). (The load admission conjunction at the Block level additionally includes the MergeBuffer `mb_free_count` — Block §3.6; that check is the dispatch router's, not this structure's.)
2. **Allocation:** one extended position per request starting at `state_enq_ptr`; write `allocated / rob_idx / isvec` and clear `committed` on each. Physical wrap is legal and handled by extended arithmetic on monotone counters.
3. **Index return:** the per-request entry id (`lq_idx`), combinational — this id IS the uop's identity inside the load side (the LRQ entry and the Q-5′ AMO pending table key on it).
4. **Defensive asserts (hard raise):** no entry written was already `allocated` (guaranteed by admission, checked anyway — XS parity, "assert that an already-occupied table entry is never re-allocated"); the request's `rob_idx` is not flushed by the active redirect (the dispatch router filters same-cycle enqueue-cancels — XS `enqCancel` — this is the backstop).

### 3.2 Completion marking (`mark_committed` — scalar and vector per-uop)

1. For each `(lq_idx, rob_idx)`: the entry must be `allocated`, not yet `committed`, and `rob_idx`-match — else hard raise. Same-cycle cancel precedence: a mark whose entry is canceled **this same pass** is **dropped silently** (the load was killed; its writeback is moot); a mark onto an entry canceled at an **earlier** cycle is a hard error (LoadUnit guarantees kills precede s3 — LoadUnit spec §3).
2. Vector: the MergeBuffer's **per-uop** completion (Q40 — the uop's bitmap fills; participating = `[vstart, min(vl, vl_eff)) ∩ mask`) marks the uop's single entry. Per-uop atomicity is entry-granular **by construction** — one entry per uop, no range to mark atomically (the whole-range atomicity discipline of the superseded model is moot). **A ZERO-PARTICIPATION uop completes VACUOUSLY and DOES mark (ADR §15 R2):** a uop whose participating set `[vstart, min(vl, vl_eff)) ∩ mask` is **empty** (`vstart ≥ vl` — legal RVV — or every element masked off) has **no cflow to arrive**, so the MergeBuffer's arrival-only trigger never fires; without a ruled completion such a uop would never mark, its entry and its `uops[]` record would leak, and dispatch would wedge. It completes **with no memory access** at the `alloc_slot`/`vec_exec_context` edge (the MergeBuffer fires its ONE `create_vec_load` with the undisturbed `old_vd` per the `vta` policy — MergeBuffer §3.2 #1/#3), so **this mark fires normally**: the entry is marked and dequeued on the ordinary completion path, exactly like any other completing uop. State: MergeBuffer §3.2 #1 (the completion condition's empty-set term) + §3.5 (this ledger's hold rule). A **never-completing** uop holds the entry open — that is, a **parked** pass (LoadUnit row 5, the D-Cache wait) or a vector uop whose **bitmap never fills** (its cflows cannot all return) — the load's R2 analog (Block §6.4 step 3; `vstart`-resume uops below `vstart` re-issue with no-access semantics, Block §0). **A zero-participation uop is NOT this case:** it has no outstanding arrival to wait for, so it completes vacuously rather than holding. **"Failing" is NOT a hold (F-32, narrowed):** a faulting scalar or vector access **completes** with a fault payload and is marked like any other completion (LoadUnit §3.4 row 2 / MergeBuffer §3.4) — the former "a failing or parked uop holds the entry open" wording conflated the two and contradicted the scalar fault path, which marks.

### 3.3 Completion-driven dequeue (the load uop leaves at completion, in program order)

Every cycle, the dequeue scan walks from `state_deq_ptr` over the **committed-state** entries (marks arriving this cycle take effect next cycle — §4.1) and frees the **maximal contiguous prefix** of `allocated ∧ committed` entries: clear `allocated`, advance `state_deq_ptr` by the freed count. **Per-cycle bound and stop condition (HW-realizability — this walk is bounded, not open-ended):** the scan examines at most the **valid window** `state_enq_ptr − state_deq_ptr ≤ VLQSize` entries in one pass (`entries[i]` for `i` from `state_deq_ptr` to `state_enq_ptr − 1`; the free pool guarantees no `allocated` entry lies outside it), and it **stops at the first entry that is not `allocated ∧ committed`** — the freed prefix is contiguous, so the first hole terminates the walk unconditionally. The walk is therefore **bounded at `VLQSize` entries/cycle** (the ring — the degenerate all-completed window) with an unconditional stop, and `freed_count ≤ VLQSize`. This is the VLQ's analogue of PSQ §3.5's drain cursor (≤ `DcacheWritePorts`/cycle): a fixed upper bound read off the structure the walk covers. §5 records the deliberate divergence from XS's `CommitWidth=8` scan bound.

- **Why completion-driven and not retire-driven (normative):** `ld_wb_ptr` must mean *"the oldest load uop that has not finished executing"* because RAR's registration condition ("do older un-finished loads exist that might still execute and read newer data?") and LRQ's `C_RAR` unblock are defined against exactly that frontier. Freeing at ROB retire would lag completion and over-register; XS frees at completion and so does v2.
- **Same-cycle redirect masking (XS `deqInSameRedirectCycle` equivalent):** the pass applies `cancel_after` **before** the scan (§4.1), so an entry canceled this cycle is invisible to the scan and cannot carry the pointer away.
- Freed entries return to the free pool **at the next edge** (`free_count` is registered) — the freed-slot-next-cycle rule, identical to LQSupport FreeList FL-2.

### 3.4 Redirect cancel & recovery (`cancel_after` — uop-granular)

Three steps, one CL cycle each, driven by the parent `LQ_R` state (parent §4.2); the VLQ participates in all three:

| Step | Action | XS equivalent |
|---|---|---|
| 1. cancel-clear | Clear `allocated` on every entry with position `> boundary_pos` — one entry per uop; **there are no ranges to split** (B-13 closes by construction; the superseded model's whole-range guarantee assertion is retired with it). **Bound:** the walk covers exactly the canceled window `(boundary_pos, state_enq_ptr)` — `cancel_count = state_enq_ptr − boundary_pos ≤ VLQSize` entries, in the one pass (no dispatch is in flight during recovery, §3.4 step 2's asserted precondition). A canceled uop's in-flight cflows die via the LRQ kill filter (LRQ §3.5 — cause=killed). | P0 |
| 2. pointer rollback | `state_enq_ptr −= cancel_count` where `cancel_count` counts **uop entries**. No new allocation may be in flight (dispatch is NACKed during recovery — asserted). | P2 (`redirectCancelCount`) |
| 3. redirect report | Expose the recovered `state_enq_ptr` to the dispatch router (combinational read; the router re-bases its allocation head) and signal LQ-recovery done to the parent FSM. | P3 (`lqRedirect` → `LsqEnqCtrl`) |

Observable dispatch stall ≤ 3 cycles (`lqRecoverStall` equivalent, parent §4.2). `state_deq_ptr` never moves during recovery — dequeue restarts against the recovered state next cycle.

### 3.5 `pop_by_retire_pos` — the frozen `commit_loads` compatibility sink

The external `commit_loads(tid, youngest_seqnum, retire_pos)` port stays frozen and callable (Block §3.1); the parent routes it here (W12). In v2 it has **no freeing effect** — the v1 semantics (pop LQ head at ROB commit) is **migrated** to the completion-driven dequeue (§3.3). What remains:

1. **Watermark:** `state_retire_pos := retire_pos` (must be `≥` the old value; equal = legal no-op).
2. **Retire-ordering assertion (hard raise):** every position in `(old watermark, retire_pos]` must be dequeued **by the end of this cycle** — equivalently `retire_pos < deq_ptr_after_this_pass`. *Why this is an invariant:* retirement is in-order and requires completion, and the scan frees the maximal contiguous completed prefix, so any retiring position is necessarily already past the dequeue frontier; `retire_pos` arrives **late** — the scan frees the whole completed prefix in one pass (bounded at `VLQSize` entries with §3.3's stop condition; "single-pass", not "unbounded"), so the check passes whenever the memory system has had at least **one cycle** between marks becoming visible and the retire. The one exception — completing at N, retiring at N+1 — is covered by this pass's scan, hence "by the end of this cycle". Under D-1=B the watermark is instruction-granular while the dequeue is uop-granular; the assertion still holds because every uop of a retiring instruction completed (hence dequeued) before the instruction retires.
   - **Stated assumption (Q1):** the assertion rests on the ordering **retirement ⇒ completion is already visible**, which holds because (i) `mark_committed` is visible to the scan **one cycle** after it is called (§4.2 — the mark lands in `entries[i].committed` at the edge) while the ROB cannot retire an instruction in the very cycle it completes (retire reads the ROB's committed/executed state, itself a registered commitment), so a completing-at-N uop's mark is visible to a scan running at N+1 at the latest, satisfying "by the end of this cycle" for any retire at N+1 or beyond; and (ii) a **never-completing** uop — a parked pass or an unfillable vector bitmap (F-32's narrowed class) — **holds its entry open** (never marked), so it cannot be retired-and-required-dequeued by the invariant. A **faulting** uop is not this case: it completes and marks, so it is dequeued on the ordinary path. If a future change makes the mark and the retire visible in the **same** cycle (a completion-visibility path with zero register delay into the ROB), the assertion's window would pin to "by the end of this cycle" only for `retire_pos` positions whose mark is at least one edge old — the assumption above is what must be re-checked, hence stated. It is not an assertion on a spec-silent behavior: the RETIRE-vs-MARK ordering itself is a ROB/Commit property, cross-referenced here rather than owned.
3. `youngest_seqnum` is a diagnostic mirror (v1 parity), ignored functionally (the seqnum ban — Block §3.1).

**`is_not_before` is Block §0's predicate (MC-11 — cited, not redefined):** wrap-aware cyclic half-range over **VSQ ids** (`2·VSQSize`), read `(frontier, reference)` — "the frontier reached or passed the reference". The two uses in this spec (§3.5, §7's migration note) mean exactly that row's definition.

**The v1 `older_stores_scanned` commit-hold does not gate anything here.** Its v1 purpose (a load must not leave the LQ while an older store has not run its translate-time violation scan) is subsumed in v2 by RAW **registration**: an at-risk load stays registered in LoadQueueRAW until the **visibility condition** holds — `is_not_before(visibility_frontier, sq_snap)`, i.e. *every older store is **(PSQ-resident ∧ its RAW check complete)** or drained* (RAW §3.2 #1; ADR 0043 §13 R5, which **replaced** the addr-ready key — the former "all older store addresses are ready" reading released while an ORB-resident older store was still invisible, the missed-violation case R5 closes) — and the store's scan finds it there, independent of VLQ dequeue. The migration is recorded in §7.

**`commit_loads` frees nothing (M1 — confirmed against Block §6.1).** The frozen port's v2 role is exactly the two items above (watermark + assert) plus the `youngest_seqnum` diagnostic mirror (item 3): **no entry is freed, cleared or popped here.** Freeing is completion-driven (§3.3) — the load-side mirror of R1–R3 is the per-uop MergeBuffer writeback / `committed` mark, not this port. A **never-completing** uop — a parked pass or an unfillable vector bitmap — **holds its VLQ entry open** (Block §6.1 step 6: "the port frees nothing … a never-completing uop holds the VLQ entry open (the load's R2 analog)"). **A ZERO-PARTICIPATION uop is NOT a hold case (ADR §15 R2 — the liveness hole this closes):** a uop whose participating set `[vstart, min(vl, vl_eff)) ∩ mask` is **empty** (`vstart ≥ vl`, or every element masked off) has **no cflow to arrive**, so a design that waited for the MergeBuffer's arrival-only trigger would hold its entry **forever** — the entry leaks, the record leaks and dispatch wedges on a **legal RVV** encoding. Ruled: it is a **completion** — the MergeBuffer fires its ONE `create_vec_load` with the undisturbed `old_vd` per the `vta` policy at the `alloc_slot`/`vec_exec_context` edge (no bytes gathered, no cflow, no LRQ entry) and marks here (§3.2 #2); the entry then frees by the ordinary §3.3 dequeue. **Mechanism home: MergeBuffer §3.2 #1/#3** (the vacuous completion; **the trigger is the `alloc_slot`/`vec_exec_context` edge, not an arrival** — MergeBuffer §3.2 #1) — this section is the ledger's half, stating that the mark and the free are ordinary. **The two homes agree on the trigger (VERIFIED, ADR §15 R2):** this spec's three R2 clauses (§3.2 #2, §3.5, §7) each name the same `alloc_slot`/`vec_exec_context` edge and the same undisturbed-`old_vd`-per-`vta` payload as the mechanism home, so no reader can take a different completion instant from the two files. **Narrowed (F-32):** the former "a failing **or** parked uop" wording is corrected — a **faulting** access **completes** and marks (LoadUnit §3.4 row 2; MergeBuffer §4 #7), so it is freed by the ordinary dequeue and is *not* a hold case. Block §6.1's wording carries the same narrowing (the MB family's pass records it); §6 `test_completion_driven_dequeue.py` asserts it, and `test_zero_participation_completion.py` (new, R2) asserts the vacuous case.

### 3.6 Exports & observability

`ld_wb_ptr` (= `state_deq_ptr`), `free_count`, `valid_count`, `empty`, `full`, `recovering`, recovered-`enq_ptr` (§3.4 step 3). Counters (always-on, for tests and trace): `deq_per_cycle`, `enq_per_cycle`, `cancel_count_total`, marks dropped by same-cycle-cancel (must stay 0 in healthy runs unless redirects coincide with s3 writebacks — LoadUnit suppression makes even that rare; the counter distinguishes).

## 4. Timing

### 4.1 Intra-pass order (one `@update_once`, deterministic; det=1)

1. apply `pending_cancel_after` (clear `allocated`; recovery steps 1–3 coordinate with the parent FSM);
2. dequeue scan on **committed-state** entries (this cycle's marks excluded; this cycle's cancels included) → `deq_ptr_next`, freed count;
3. apply `pending_pop_by_retire_pos` (asserts against `deq_ptr_next`);
4. apply `pending_mark_committed` (same-cycle-cancel marks dropped);
5. apply `pending_enq_alloc` — admission checks against `free_count_reg` (**pre-scan**: freed-this-cycle entries are not allocatable this cycle);
6. `@update_ff`: commit `entries`/pointers/watermark/`free_count_reg`.

**Same-cycle hazards closed by this order:** cancel-before-scan (§3.3), retire-assert-sees-this-scan (§3.5), mark-after-cancel drop (§3.2), alloc-not-seeing-freed-same-cycle (FL-2 parity).

### 4.2 Layer mapping & latencies

| Operation | Latency |
|---|---|
| `enq_alloc` → entries visible / indices returned | combinational return; state at next edge |
| `mark_committed` → `committed` visible to the dequeue scan | next cycle (1 edge) |
| `mark_committed` → entry freed (if prefix contiguous) | +1 cycle |
| `cancel_after` → dispatch re-admitted | ≤ 3 cycles (parent `LQ_R`) |
| `pop_by_retire_pos` | same-pass bookkeeping |

| Concern | Layer/site |
|---|---|
| Intake (`pending_*`) | Layer 1 |
| Scan / allocation / rollback / asserts | `@update_once` |
| State commit | `@update_ff` |

### 4.3 Recovery timeline (matches parent §4.2, XS P0/P2/P3)

Cycle 1 cancel-clear → cycle 2 pointer rollback → cycle 3 report + FSM exit. The VLQ's walk itself is single-pass; the FSM exists for insert-NACK determinism and pointer re-report ordering, not for walk speed (parent §4.2 rationale).

## 5. Simplifications and Explicitly Out of Scope

- **No `LSQEnqWidth` precomputed pointer vector** (XS §7.1 has an 8-deep `enqPtrExt` register file): the CL model allocates single positions arithmetically from one monotone pointer — one pass, no pointer vector to keep coherent.
- **Dequeue walk bounded by `VLQSize`, not by XS's `CommitWidth=8`** (XS scans 8/cycle): a single-pass walk frees the whole contiguous completed prefix, examining **at most the valid window `enq_ptr − deq_ptr` (≤ `VLQSize`) entries** and stopping at the first hole (§3.3's bound and stop condition). Safe because every `ld_wb_ptr` consumer is combinational; timing-faithful to v1 whose own `commit_loads` pop was position-unbounded. Cycle-parity comparisons must note this (XS-parity would need the width cap; the `VLQSize` bound is the HW-realizable form and is what the single CL pass costs).
- **No cflow state:** cflows never enter the VLQ (ADR 0043 §6a) — per-cflow residency, replay, RAR registration, TLBI staleness, and the `early_fired` dedupe bit all live on the LRQ entry (LRQ §2); the VLQ stays a pure order ledger. **Two consequences of the G-4 split are worth stating here because they touch this ledger's exported pointer:** (i) the RAR registration has a lifetime **independent of the LRQ entry** (RAR-owned; released by `deq_not_block` against `ld_wb_ptr`, RAR §3.3) — which is exactly why `ld_wb_ptr` must mean *completion*, not *retire*, and why this spec frees at completion (§3.3's normative argument); and (ii) the VLQ never holds, frees or observes the registration — its only role in RAR's lifecycle is exporting the frontier that retires it.
- No `debug_mmio` bit (v1/XS differential aids are covered by `debug_paddr`).
- No dedicated `lqDeq` event port (XS feeds `LsqEnqCtrl` a registered count): the dispatch router reads `free_count`/`enq_ptr` combinationally (§3.6) — one less registered path, same information.
- Out of scope: anything data-path (LoadUnit), violation judgement (RAR/RAW), retry scheduling + per-cflow residency (LRQ), snoop handling (E1 → RAR), the MergeBuffer (per-uop `create_vec_load` — Q40).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_VirtualLoadQueue/`

Red tests first (spec-set §6 discipline); det=1 everywhere (I6). Config: parity AND `MinimalLsqV2Config` (Block §2.4).

| File | Obligation |
|---|---|
| `test_fifo_alloc_dealloc.py` | FIFO discipline: alloc order = position order; free-count reflects admits/NACKs; all-or-nothing NACK leaves zero residue; double-alloc assert fires on a forced corruption. |
| `test_per_uop_alloc.py` | ONE entry per load uop: scalar = 1; each uop of a multi-uop vector instruction = its own entry with consecutive positions and ONE shared `rob_idx` (D-1=B); no range fields exist (the superseded `vec_head`/`head_num` are gone); combinational `lq_idx` return consumed by the same-cycle dispatch path. |
| `test_completion_driven_dequeue.py` | Out-of-order uop completion: holes block the scan; prefix frees atomically; `committed` marks arriving same cycle as scan take effect next cycle; **`commit_loads` (pop_by_retire_pos) never frees anything** — entries stay until completion-order dequeue; a **never-completing** uop (a parked pass, or a vector uop whose bitmap never fills) holds its entry open while younger siblings complete behind it — **and a FAULTING uop does NOT (F-32): it completes with a fault payload, marks, and is dequeued on the ordinary path**. |
| `test_zero_participation_completion.py` | **(new, ADR §15 R2)** a vector uop whose participating set is EMPTY (`vstart ≥ vl` — legal RVV — or every element masked off) is **marked and dequeued on the ordinary completion path**: the MergeBuffer's vacuous completion fires (one `create_vec_load` with the undisturbed `old_vd` per `vta`) and its `mark_committed` lands here; the entry does **not** stay `allocated` and the uop is not a "never-completing" hold. Negative: assert the pre-ruling wedge is gone — a stream of zero-participation uops never exhausts the VLQ and dispatch never NACKs on a leaked entry; cross-assert MergeBuffer §6's vacuous-completion case. |
| `test_redirect_uop_cancel.py` | Uop-granular cancel: boundary between two uops of one instruction cancels exactly the younger entries (no range-split rule to invoke — B-13 by construction); `enq_ptr` rolled back by the canceled entry count; scalar + vector mix; same-cycle cancel+mark → drop, counter increments; same-cycle cancel+dequeue-scan → canceled entry not dequeued; a canceled uop's in-flight cflows die on the LRQ (cross-assert with LRQ §3.5). |
| `test_ldwbptr_monotonicity.py` | `ld_wb_ptr` non-decreasing under every operation incl. recovery; equals oldest un-dequeued position after every edge; RAR/LRQ consumer view is consistent within a cycle. |
| `test_retire_watermark.py` | `pop_by_retire_pos` walk asserts: retire-before-complete (forced) → hard raise; retire of a position freed this same pass's scan → passes; equal watermark no-op; `None` boundary → hard error; instruction-granular watermark vs uop-granular dequeue under D-1=B (all uops dequeued before the instruction's retire). |

## 7. v1 Delta (what this retires)

- **Replaces** the order bookkeeping of `LQCoreCL_SubBlock_Spec.md` (`state_lq` `valid/completed` fields, the LQ head walk) and the `lq_idx` allocation in `LSQParentCL_SubBlock_Spec.md` (v1 §1.2 dispatch path): allocation, completion marking and freeing move here; LQCoreCL itself is retired by LoadUnit + RAR/RAW/LRQ.
- **Semantic migration 1 — pop timing:** v1 `commit_loads` popped the LQ head at ROB commit (LSQ_Block_Spec §1.3, ADR 0010/P7). v2 frees at completion in program order (§3.3) and turns the frozen port into the §3.5 watermark+assert sink. P7's positional discipline survives *inside* the watermark assertion.
- **Semantic migration 2 — `older_stores_scanned` hold:** v1 gated the commit-pop on the load-side materialised bit (LSQ_Block_Spec §3.10, ADR 0042 Design B). v2 needs no VLQ-side hold: the at-risk window is carried by LoadQueueRAW registration, whose release key is the **visibility condition** — `is_not_before(visibility_frontier, sq_snap)` ≡ every older store is **(PSQ-resident ∧ its RAW check complete)** or **drained** (RAW §3.2 #1; ADR 0043 §13 R5 — the addr-ready key is **SUPERSEDED**, not supplemented: it released early against an ORB-resident store). The bit, `sq_snap`, and `state_sq_oldest_unscanned` LQ-side consumers are retired with LQCoreCL.
- **Semantic migration 3 — strictly-ordered head-poll:** v1 strictly-ordered loads polled `local_idx == lq_head` inside the LQ entry FSM (GAP-4B/ADR 0020). v2 expresses this as LRQ cause `C_SO` blocking until the load IS the head (wake = the parent-published `rob_head`, Block §3.6; LRQ spec §3); the VLQ is not involved.
- **New:** `ld_wb_ptr` export (no v1 counterpart — v1 had no RAR), the per-uop mark (scalar and vector uops mark identically — ADR 0043 §6a).
- **ADR §15 R2 — the zero-participation uop completes vacuously (§3.2 #2/§3.5):** a uop with an empty participating set (`vstart ≥ vl`, or all-masked) has no cflow to arrive, so the MergeBuffer's arrival-only trigger would leave it unmarked forever — the entry and the VectorLSQ instruction record (`ls_insts[]`, ADR §20) leak and vector-load dispatch wedges. It now completes with no memory access at the `alloc_slot`/`vec_exec_context` edge (undisturbed `old_vd` per `vta`), marks here, and frees by the ordinary §3.3 dequeue. **Mechanism home: MergeBuffer §3.2**; the ledger's half is that the mark and the free are ordinary, and that "never-completing" no longer silently absorbs this case. `test_zero_participation_completion.py` pins it.
- **v2-draft mechanism retired before implementation (ADR 0043 §6a):** the per-flow range reservation / whole-range marking / range-split squash rules of the pre-ADR-0043 draft are superseded by the per-uop ledger — recorded here so nothing resurrects them (Block §8's struck-mechanism list).
- **Carry-overs this file participated in (no VLQ-side mechanism change):** the **`LqIdxW` → `LQIdxW`** spelling (Block §2's one-width-home table is the definition site; the local `ceil(log2(...))` form this file carried is struck — §1's preamble now cites Block §2), the **RAW release** re-key to the visibility condition (VLQ §3.5/§7 — the addr-ready form was the F-27 residue), and the **F-32 narrowing** of the VLQ-entry hold to never-completing passes (§1.1/§3.2/§3.5). None changes the ledger's shape.

## 8. Open Items

None — **and the cross-family notes this register formerly carried as "two residuals" are resolved, not open.** The port-name migration `mark_range_committed` → the per-uop `mark_committed` is carried in the parent §1.2b W5 row (parent §1.2b W5 names the per-uop completion mark and strikes `mark_range_committed`, ADR 0043 §6a) and in MergeBuffer §1.2's edge. **Both former residuals are closed in their owning files:** (i) **MB §1.2's payload tuple is `(tid, [(lq_idx, rob_idx)])`** — it carries the `lq_idx` that names the sibling uop under D-1=B (siblings share `rob_idx`) and **strikes** the `(tid, rob_idx)` form, citing C1-6/M16 and noting the MB slot's `entry_id` **is** the `lq_idx` — so the W5 seam's producer matches this structure's `mark_committed` payload **exactly** (§1.1); and (ii) **Block §6.1 step 6 carries the F-32 narrowing** ("a **parked** uop (or an unfillable vector bitmap) **holds the VLQ entry open** … a scalar **fault** is a *completion* (it marks and completes with exception) … so "failing" here means never-completing only") — the same narrowing §1.1/§3.2/§3.5/§7 carry. **The VLQ side is complete and authoritative; nothing in this file is open, and the register presents no resolved ruling as open.**

# LSQv2_VirtualStoreQueue (VSQ) — the store order ledger + barrier placeholders — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §0 (concepts/invariants), §2 (sizes/credits), §3 (call discipline), §6.4a/§6.5 (the walks)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W12/W13/W17
> **Body:** [LSQv2_PhysicalStoreQueue_SubBlock_Spec.md](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) (the cflow entries; `set_can_wb`; `redirect_clean`; the ORB)
> **Behavioral reference:** XS `VirtualStoreQueue.scala` (XS spec §7.7)
> **gem5 reference:** none (gem5 has a single SQ; the virtual/physical split is XiangShan's)
> **Implementation:** `pymtl3/o3/lsq_v2/virtual_store_queue_cl.py`
> **ADRs carried:** **ADR 0043 (the authority — §2 per-uop entries + credits, §8 D-1=B + R1/R2/R3, §10 VSQ-only barrier placeholders + VSQ-id frontiers)**, ADR 0024 D1 (combinational index return), ADR 0042 (anchor law), I4 (`squash ∩ canWB = ∅`, R1 form), I19 (INV-RECOVER min-rule). **Superseded by ADR 0043:** ADR 0041's PSQ-slot barrier placeholder shape (pure placeholders are VSQ-only), D1-R2's whole-instruction retire gate (→ R1's per-uop executed-gate), the `req_num`/`StoreQueueMultiple` physical-slot arithmetic (→ free-list credits), the `entry_end_sq_idx` snapshot chain (→ VSQ-id prefix pointers).

A store that becomes visible outside the core can never be taken back, so it may leave only (a) in program order and (b) after it is known safe — in v2, **safe means its uop is EXECUTED (fault-resolved) at the ROB head** (R1, ADR 0043 §8). The VSQ is the store's **per-uop program-order ledger + safety registrar + the store-side age space**: ONE entry per store **uop**, allocated in order at dispatch alongside `nsLsElem` PSQ credit reservation; the **VSQ id is the age key** for forwarding, RAW, and the three ordering frontiers (I17); a rob-keyed ROB-head retire walk retires each EXECUTED uop's entry and releases its cflows to drain (R1), with R2 drain-then-trap and R3 post-vstart cancel for a later uop's fault. It holds **no store data** — that is PSQ's job. It is also the home of the **VSQ-only barrier placeholders** (FENCE, aq-load anchors — ADR 0043 §10). One sentence: **decide when each store uop turns from speculative into releasable, age everything by VSQ id, and restore the ledger after a flush.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **R1 / I4 (head-early per-uop drain, ADR 0043 §8):** at the ROB head, each EXECUTED (fault-resolved) uop's VSQ entry retires and its cflows drain immediately in uop order (the liveness mechanism that feeds NSQ/ORB and closes the B-3 deadlock); `squash ∩ canWB = ∅` (a `canWB` mark is never canceled). All uops of one instruction share ONE ROB entry (D-1=B, XS parity); the head retire walk is per-uop.
- **I1 (store half, ADR 0043 §2):** ONE VSQ entry per store uop at dispatch, in order; a vector store uop additionally reserves its worst-case `nsLsElem` PSQCredits **at the admission edge** (the parent evaluates `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`; the PSQ's counter is decremented at the same edge); actual cflow entries (`psLsElem ≤ nsLsElem`) are allocated by the PSQ at STA and the over-reservation released then. A pure ordering placeholder takes ONE VSQ entry and **no credit**. Scalar = 1 credit.
- **I17 (VSQ-id ordering frontiers, ADR 0043 §10):** `st_addr_ready`, `drain`, and `visibility` are VSQ-id prefix pointers per thread, published by the parent (Block §3.6); `sq_snap` is a VSQ id; the frontiers' facts come from the PSQ (PSQ §3.8).
- **I18 barrier clause:** the visibility frontier holds at a barrier VSQ entry until `barrier_processed` (a zero-cflow entry would otherwise be vacuously passed).
- **I15 (static flow count):** `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)` is a STATIC function; `vl`, `vstart`, mask values, index values, `stride`, and runtime alignment never enter the reservation arithmetic.
- **I19 (INV-RECOVER, VSQ-id form):** after redirect, every surviving reference (`sq_snap`, VSQ ids, LRQ/PSQ/ORB entry ids) denotes an allocated or surviving-range entry; ready-frontier re-base: `frontier := min(frontier, redirect_boundary)` in VSQ-id space.
- **V13 / I2:** `VSQSize = 128` parity / 32 scaled; `VSQSize ≥ its ROB share`; the ~~`VSQSize == PSQSize × StoreQueueMultiple`~~ tie is SUPERSEDED (ADR 0043 §2 — the free-list PSQ + credit metering dissolve the position identity); no local constants.
- **ADR 0043 §10 (placeholders):** FENCE and aq-load anchors occupy ONLY a VSQ entry — no PSQ slot, no free-list credit, never NSQ/ORB; `barrier_processed` on the entry ctrl; the entry carries the anchor's `rob_idx` (an aq-load anchor SHARES the load's rob_idx — C-12); placeholders are scalar-only; rl-stores/aq-AMOs keep REAL PSQ entries.
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **Parent §3.2 (order 2) / §3.3 / §4.2:** cancel-by-position first among the store structures; `commit_stores` → the rob-keyed retire walk → PSQ `set_can_wb`; recovery `SQ_R` ≤ 4 CL cycles.

## 1. Interfaces

Widths: `VsIdxW = ceil(log2(VSQSize))` — **the VSQ id** (the store-side age space; monotone extended, cyclic half-range per ADR 0042).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `enq_alloc` | Dispatch router (W1) | `(tid, reqs: [(rob_idx, uop_idx, nsLsElem, barrier, is_placeholder_anchor)] ≤ StoreInsertPorts)` | 1 call | **All-or-nothing** virtual entry reservation (§3.1). Returns per-req the VSQ id **combinationally** (ADR 0024 D1) — the caller-visible `sq_idx` echoed back at `commit_stores`/`insert` dependents, and **the age key** for `sq_snap` snapshots (an in-flight load's `sq_snap` reads it, RAW §1.1). |
| `retire_walk` | Commit router (W12; the frozen `commit_stores(tid, youngest_seqnum, retire_pos)`) | `(tid, youngest_seqnum, retire_pos)` | 1 call | The rob-keyed ROB-head retire walk (§3.2, R1): retire EXECUTED uops of the head instruction, in uop order. `retire_pos` is an **advisory** assertion watermark (Q-6, subsumed by R1 — the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`); `retire_pos = −1` is a hard error (P7). No-op if no advance. |
| `cancel_after` | Squash fan-out (W13, order 2) | `(tid, boundary_vsq_id)` | 1 call | Uop-granular cancel + recovery (§3.3). |
| `set_barrier_processed` | parent (the placeholder's processed event — **setter TBD [g-10]**) | `(tid, vsq_id)` | ≤ 1/cycle | Sets `barrier_processed` on a placeholder entry (§3.6). |

### 1.2 Outputs to PSQ (free internal interfaces, Block §3.6)

| Output | Payload | Per-cycle bound | Semantics |
|---|---|---|---|
| `set_can_wb` | `(tid, vsq_id)` | ≤ 1/cycle | R1's retire mark — PSQ sets `canWB` on the uop's linked cflow entries (PSQ §3.4). Fired per retired uop. |
| `redirect_clean` | `(tid, boundary_vsq_id)` | ≤ 1/cycle (recovery) | The cancel boundary in VSQ-id space — PSQ frees the entries + credits of squashed uops and re-bases its frontier facts (recovery step 4). |

### 1.3 Combinational reads

| Read | Consumer | Value |
|---|---|---|
| `vsq_free` | dispatch `rdy()` (one input of the admission conjunction), status (W17) | `VSQSize − valid_entries` (the OTHER input is the PSQ's free-credit count / NSQ slot — parent §3.1; the backward-bus publication: [g-7]). |
| `vsq_id_of(rob_idx, uop_idx)` / `entry fields` | RAW (`sq_snap` semantics), VectorLSQ (uop record), StoreUnit (`sc_rec`/`amo_rec` re-key, PSQ [g-14]) | The age-keyed lookup — the VSQ id of a uop's entry (allocatable at dispatch). |
| `age_matrix(a, b)` | PSQ forwarding/RAW, frontier arithmetic (`is_not_before`) | The pre-computed age relation over VSQ ids (ADR 0043 §3). |
| `frontier facts` | the parent's status publication table (Block §3.6) | Per-entry `{executed, retired, barrier, barrier_processed, cflow-resident}` — the parent derives the three prefix pointers (PSQ §3.8 gives the PSQ-side facts). |
| `empty` / `recovering` | status / dispatch | — |

### 1.4 CallerIfcCL Outputs

None external.

**Latency rationale:** `enq_alloc` returns combinationally because dispatch threads the returned `sq_idx` into the ROB and the load's `sq_snap` in the same cycle; `retire_walk` and `set_can_wb` are edge-delivered so the PSQ commit mark reads a stable frontier; `redirect_clean` is edge-delivered so the PSQ clean sees exactly one recovered value (parent §4.2 pipelining).

## 2. Internal State

Per-thread: `state_vsq[tid] = { entries, enq_ptr, deq_ptr, recovery_step }` (monotone extended counters in VSQ-id space).

| Field | Reset | Written by (single writer) | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | `enq_alloc` sets; `retire_walk`/`cancel_after` clears | Virtual entry occupied. |
| `entries[i].rob_idx` | — | `enq_alloc` (only) | Retire/cancel key. For an aq-load anchor placeholder: **SHARES the load's `rob_idx`** (C-12 — what makes `nonSpecInstReady` routing work). |
| `entries[i].uop_idx` | — | `enq_alloc` (only) | Uop sequence within the instruction (all uops share ONE ROB entry, D-1=B). |
| `entries[i].nsLsElem` | — | `enq_alloc` (only) | The reserved credit count of this uop (scalar/placeholder-anchor = the applicable rule; a pure placeholder = 0 — no credit). |
| `entries[i].barrier` / `entries[i].barrier_processed` | `False` | `enq_alloc` (only) / `set_barrier_processed` | ADR 0043 §10 placeholder marker + its processed flag (§3.6). |
| `entries[i].executed` | `False` | the execute/STD-ack path (per-uop completion) | R1's retire gate (a placeholder's "executed" = `barrier_processed`, SG-5; an AMO's = the RMW landed, C-4). |
| `entries[i].fault` | none | the fault delivery path | A later uop's fault record (R2/R3, §3.2). |
| `state_enq_ptr` / `state_deq_ptr` | `0` | `enq_alloc` / `retire_walk` (+`cancel_after` rollback) | Virtual allocation / retire frontiers (extended). |
| `recovery_step` | idle | the recovery sequence (§3.3) | 4-step participation in parent `SQ_R`. |

Struck fields (superseded at Gate 2): ~~`req_num`~~ (ADR 0043 §2/§7a — `nsLsElem` credits + free-list entries; no physical slots are owned), ~~`entry_end_sq_idx`~~ (the snapshot chain keyed physical positions, which the free list deletes; drain/retire arithmetic is now VSQ-id prefix walking, §3.2), ~~`phys_enq_ptr`/`retired_ptr`~~ (owned by no one — the PSQ free list allocates, the drain frontier is a published VSQ-id pointer).

**Mutation discipline:** pointers move only inside the VSQ's `@update_once`; entries are write-once-per-occupancy (except `barrier_processed`/`executed`, single-writer each); the retire walk never moves backward, ever (a redirect cannot un-retire).

## 3. Functionalities

### 3.1 Dispatch allocation (`enq_alloc`)

1. **Admission (all-or-nothing, parent §3.1 / Block I1):** NACK unless `not recovering` AND `vsq_free ≥ |reqs|` AND — the parent's conjunction — `(PSQ credits ≥ nsLsElem ∨ NSQ-slot-free)` per vector store req (scalar needs 1 credit; a pure placeholder needs none). `rdy()` reflects the VSQ-free term.
2. **Carve:** per request in payload order: one virtual entry at `state_enq_ptr` (write `allocated/rob_idx/uop_idx/nsLsElem/barrier`), then `state_enq_ptr += 1`. Return the VSQ id per request, combinationally. **The credit decrement is the PSQ's** (`reserve_credits`, PSQ §3.0) — fired at the same edge by the parent; this structure tracks only the entry.
3. **Asserts (hard raise):** `nsLsElem ∈ [0, MaxFlowNum]` (0 only for a pure placeholder); no overlap with an allocated entry; the parent's conjunction held for every req (defensive re-check inside the method, parent §3.1 #3 discipline).

### 3.2 Retire walk (`retire_walk` — R1's rob-keyed head walk)

All uops of one instruction share ONE ROB entry (D-1=B); the walk is **per-uop in uop order**:

1. Walk VSQ entries from `state_deq_ptr` while the entry's `rob_idx` is covered by the head instruction's retire (rob-keyed, per `youngest_seqnum`; `retire_pos` advisory) **and** the entry is `executed` (fault-resolved — R1's executed-gate; a placeholder's "executed" = `barrier_processed`, SG-5). Clear `allocated`, advance `state_deq_ptr` past each retired entry, and fire `set_can_wb(tid, vsq_id)` per retired entry — its cflows drain immediately in uop order (PSQ §3.5), **freeing PSQ credits** (the liveness mechanism that feeds NSQ/ORB).
2. **A not-yet-executed head uop holds the walk** (the instruction stays at the ROB head; its VSQ entry is the R2 waiter) — R1 never retires an un-`allValid` store (C-4 closed by construction).
3. **R2 drain-then-trap (a later uop's fault):** the fault waits until every older sibling uop's cflows have drained, then traps with **`vstart = uop_idx·(VLEN/EEW) + elem`** (byte-exact Spike parity: elements < `vstart` in memory, ≥ `vstart` not written).
4. **R3 post-vstart cancel:** the fault **cancels younger siblings' VSQ entries and undrained cflows pre-drain**; re-execution from `vstart` treats uops fully below `vstart` as no-access no-ops (their entries re-execute empty).
5. **Asserts:** the covered range is disjoint from any live cancel window (I4's VSQ-side half); monotone vs. the previous retire walk; a covered-but-unallocated entry is a hole = position accounting bug → hard raise.

### 3.3 Redirect cancel & recovery (`cancel_after`; parent `SQ_R`, ≤ 4 cycles)

| Step | Action |
|---|---|
| 1. cancel-clear | Clear `allocated` on entries with VSQ id `> boundary_vsq_id` — **uop-granular** (no ranges to split; B-13 closes by construction). |
| 2. enq rollback | `state_enq_ptr` rolls back past the cleared entries (the valid-prefix arithmetic). |
| 3. cancel fan-out | Fire `redirect_clean(tid, boundary_vsq_id)` to the PSQ — it frees the entries + credits of the squashed uops (a not-yet-STA'd uop's whole `nsLsElem` reservation returns) and re-bases its frontier facts by the **min-rule** (I19: `frontier := min(frontier, redirect_boundary)` in VSQ-id space). |
| 4. PSQ clean | PSQ-side action (PSQ §3.7). The VSQ waits for its ack to leave recovery. |

Observable dispatch stall ≤ 4 cycles (`sqRecoverStall` equivalent, parent §4.2). Retired entries are untouched (retirements never roll back; `canWB` squash-immunity is I4). Squash is uop-granular on both queues (the vstart three-case: redirect/RAW-nuke ⇒ `vstart = 0` at re-execution by invariant — Block §0).

### 3.4 Exports & status

`vsq_free`, `vsq_id_of` lookups, the `age_matrix`, frontier facts, `empty`, `recovering`; counters: `retire_per_cycle`, `cancel_count_total`, a per-uop retire-gate hold count (R1 diagnostics).

### 3.5 Uop retire walk (per-uop completion tracking)

Per-uop completion is tracked **on the VSQ entry**: `executed` is set by the uop's execute/STD-ack path (StoreUnit/VectorLSQ feed it; an AMO's = the RMW landed, a placeholder's = `barrier_processed`). The R1 walk consumes it. **R2's `vstart` arithmetic is keyed on `uop_idx·(VLEN/EEW) + elem`** — the uop index and the faulting element come from the faulting uop's record (`elem` is derived at the fault site, StoreUnit/VectorLSQ §3).

### 3.6 VSQ-only barrier placeholders (ADR 0043 §10 — supersedes ADR 0041's PSQ-slot shape)

FENCE and aq-load anchors occupy **ONLY a VSQ entry** — no PSQ slot, no free-list credit, never NSQ/ORB. **Six companions (the ruled set):**

1. `barrier_processed` lives on the VSQ entry ctrl (setter: `set_barrier_processed` — the producer is the parent's release path; v1's `fence_complete` is dead, Block §3.1. **[g-10]** ADR 0043 names the flag but not its setter — the parent/VSQ boundary must own the producer; flagged, not invented).
2. The addr-ready frontier holds at `barrier ∧ ¬processed` (a VSQ flag consult, PSQ §3.8).
3. The visibility frontier gains the barrier clause (I18 — a zero-cflow entry would otherwise be vacuously passed).
4. The drain gate holds/skips on the VSQ flag: an unprocessed placeholder entry holds the retire walk; a processed one **retires with its `rob_idx`** (no PSQ pop exists — H1's barrier no-op-pop class is deleted).
5. Placeholders are scalar-only (RVV vector memory carries no aq/rl — vector ordering is via FENCE).
6. rl-stores and aq-AMOs keep REAL PSQ entries (they have bytes; they hold the frontiers as ordinary stores).

A placeholder entry carries the anchor's `rob_idx`; an **aq-load anchor SHARES the load's `rob_idx`** (C-12). The retention package (G-5/G-6): XS's blanket NoSpec+BlockBack is REJECTED; the ROB-head aq-disable timing is kept with the delta recorded (younger loads held longer; the Q-8 window absorbs it). The squash fan-out's LoadUnit/StoreUnit rows (rsv clear via the rob_idx boundary) are the parent's (C-11).

## 4. Timing

### 4.1 Intra-pass order (`@update_once`, det=1)

1. `pending_cancel_after` (recovery steps 1–3 as scheduled by the parent FSM);
2. `pending_retire_walk` (R1 advance + `set_can_wb` fires);
3. `pending_enq_alloc` — admission against committed free counts (freed-this-cycle entries allocatable next edge — FL-2 parity);
4. `@update_ff`.

Cancel-before-retire same cycle: a redirect killing un-retired entries and a retire of older entries compose cleanly (disjoint windows by robIdx order — the retired are older than the killed). Enqueue-last: a same-cycle new allocation cannot land in a just-canceled slot (its admission reads committed state; recovery also NACKs it — defensive double-gate).

### 4.2 Latencies

| Operation | Latency |
|---|---|
| `enq_alloc` → VSQ id returned / state visible | combinational return; edge |
| `retire_walk` → `set_can_wb` fired / PSQ mark | edge N; PSQ reads it N+1 |
| `cancel_after` → dispatch re-admitted | ≤ 4 cycles (parent `SQ_R`) |
| `set_barrier_processed` → frontier clauses release | next cycle (the frontier facts are registered) |

## 5. Simplifications and Explicitly Out of Scope

- **No `preCommitPtr` / pre-commit drain** (D1-R2's descendant, R1 form): the retire walk's only safety gate is the per-uop **executed** bit at the ROB head. XS's `preCommitRelease` feedback is not built (no Sbuffer).
- **No `EnsbufferWidth`** anything (no Sbuffer; I10).
- **No physical-slot arithmetic** (superseded): ~~Σ`req_num` walks~~, ~~the `entry_end_sq_idx` snapshot chain~~, ~~`physical_free`/`phys_enq_ptr`/`retired_ptr`~~ — the PSQ free list allocates entries; the drain/visibility arithmetic is VSQ-id prefix walking (I17) with per-VSQ-entry facts from the PSQ. The snapshot recovery of §3.3 is the valid-prefix rollback, not a physical-pointer restore.
- **No credit accounting here** (the PSQ's `reserve_credits` owns the counter; the parent owns the admission conjunction and the NSQ — Block §3.6).
- Out of scope: PSQ data-path (its spec), drain gating (PSQ), StoreSet, RAW/RAR frontiers (PSQ owns the frontier facts; the parent publishes), the NSQ (parent spec).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_VirtualStoreQueue/`

| File | Obligation |
|---|---|
| `test_alloc.py` | One entry per store uop in order; VSQ id returned combinationally; all-or-nothing NACK on VSQ-free (the credit term is the parent's); `nsLsElem` recorded; a placeholder takes 1 entry + 0 credit. |
| `test_retire_walk_r1.py` | Per-uop retire in uop order at the head; `set_can_wb` fired per retired entry; an un-executed head uop holds the walk (R1 gate; C-4 shape — never retires un-`allValid`); `retire_pos=−1` → hard error; no-op walk legal; hole in window → hard raise; advisory `retire_pos` audit. |
| `test_r2_r3.py` | A later uop's fault: older siblings drain first, then trap with `vstart = uop_idx·(VLEN/EEW) + elem` (golden vectors per uop_idx/elem); R3 cancels younger siblings' entries pre-drain; re-exec uops below `vstart` are no-access no-ops. |
| `test_redirect_cancel.py` | Uop-granular cancel by VSQ id; valid-prefix rollback; `redirect_clean` fired once; a not-yet-STA'd uop's whole reservation returns (with PSQ); recovery ≤ 4 cycles; `canWB` entries never canceled (I4). |
| `test_barrier_placeholder.py` | ADR 0043 §10: placeholder = 1 VSQ entry, no PSQ slot/credit, never NSQ/ORB; `barrier_processed` gate on the retire walk (unprocessed holds, processed retires with its rob_idx); aq-load anchor SHARES the load's rob_idx; scalar-only. |
| `test_age_matrix.py` | `age_matrix`/`is_not_before` over VSQ ids (cyclic half-range); `sq_snap` is a VSQ id (raw-slot-position age never used); frontier facts exported per entry. |
| `test_i4_invariant.py` | A cancel window that would cover a retired/`canWB` uop → assert fires (constructed fault); normal redirects never trip it. |

## 7. v1 Delta (what this retires)

- **Replaces the SQ order ledger + `commit_stores` walk in `SQStoreCL_SubBlock_Spec.md`:** v1's `state_sq_canWB` per-entry bits, the `state_sq_alloc` counters, and the head→tail `canWB` walk become the per-uop rob-keyed retire walk (R1) + the PSQ's per-entry `canWB` mark.
- **The `sq_snap` producer side re-keyed:** v1's `state_sq_alloc_count` → the old v2-draft `state_phys_enq_ptr`-derived snapshot → **the VSQ id** (I17/Q27: VSQ ids have no `reqNum` skew — A-4 dissolves; the ADR 0042 half-range discipline carries over unchanged).
- **ADR 0041 barrier placeholders re-homed:** the VSQ-only shape (six companions, §3.6) supersedes the PSQ-slot shape; the v1 `state_sq_oldest_unscanned` watermark interaction is fully retired (the frontier clauses consult the VSQ flag).
- **The physical-slot ownership model retired** (`req_num`, `entry_end_sq_idx`, `phys_enq_ptr`): ADR 0043 §2's free-list PSQ + credit metering replace it.
- **New:** the VSQ-id age space + frontiers (I17/I18), R1/R2/R3 (§3.2), the VSQ-only placeholder companions (§3.6).

## 8. Open Items

- **[g-10]** `barrier_processed` setter: ADR 0043 names the flag and its companions but not its producer (v1's `fence_complete` is dead). §1.1 carries a `set_barrier_processed` callee with the producer marked TBD — the parent's release path must own it.
- **[g-13]** **R2/R3 hand-off shape:** ADR 0043 §8 rules the semantics (drain-then-trap; `vstart` formula; post-vstart cancel) but not which component traps (`retire_walk`'s fault record vs. the ROB's own trap logic) nor who computes `elem` inside the uop. §3.2 #3/#4 state the semantics with the trap-fire owner flagged.
- **[g-14]** `sq_phys_idx` key space: `amo_rec`/`sc_rec` and the Q-5′ pending table need a from-dispatch key; under the free list the PSQ entry id exists only post-STA. This spec exports `vsq_id_of(...)` as the re-key (Q27's VSQ-id space); ADR 0043 keeps the `sq_phys_idx` name (Block §3.6) — confirm the re-key.

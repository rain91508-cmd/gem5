# LSQv2_VirtualStoreQueue (VSQ) — the store order ledger + barrier placeholders — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §0 (concepts/invariants), §2 (sizes/credits), §3 (call discipline), §6.4a/§6.5 (the walks)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W12/W13/W17
> **Body:** [LSQv2_PhysicalStoreQueue_SubBlock_Spec.md](LSQv2_PhysicalStoreQueue_SubBlock_Spec.md) (the cflow entries; `set_can_wb`; `redirect_clean`; the ORB)
> **Behavioral reference:** XS `VirtualStoreQueue.scala` (XS spec §7.7)
> **gem5 reference:** none (gem5 has a single SQ; the virtual/physical split is XiangShan's)
> **Implementation:** `pymtl3/o3/lsq_v2/virtual_store_queue_cl.py`
> **ADRs carried:** **ADR 0043 (the authority — §2 per-uop entries + credits, §8 D-1=B + R1/R2/R3, §10 VSQ-only barrier placeholders + VSQ-id frontiers; §12 R1/R2/R4 = the Gate-2 rulings; §13 R5 = the R1 AMENDMENT this spec's retire walk carries — a store retires only when its cflows are PSQ-resident AND its RAW check has completed)**, ADR 0024 D1 (combinational index return), ADR 0042 (anchor law), I4 (`squash ∩ canWB = ∅`, R1 form), I19 (INV-RECOVER min-rule). **Superseded by ADR 0043:** ADR 0041's PSQ-slot barrier placeholder shape (pure placeholders are VSQ-only), D1-R2's whole-instruction retire gate (→ R1's per-uop executed-gate), the `req_num`/`StoreQueueMultiple` physical-slot arithmetic (→ free-list credits), the `entry_end_sq_idx` snapshot chain (→ VSQ-id prefix pointers), **the pre-R4 "free at retire" rule (→ R4's two named events, §2/§3.2)**.

A store that becomes visible outside the core can never be taken back, so it may leave only (a) in program order and (b) after it is known safe — in v2, **safe means its uop is EXECUTED (fault-resolved) at the ROB head** (R1, ADR 0043 §8). The VSQ is the store's **per-uop program-order ledger + safety registrar + the store-side age space**: ONE entry per store **uop**, allocated in order at dispatch alongside `nsLsElem` PSQ credit reservation; the **VSQ id is the age key** for forwarding, RAW, and the three ordering frontiers (I17); a rob-keyed ROB-head retire walk retires each EXECUTED uop's entry and releases its cflows to drain (R1), with R2 drain-then-trap and R3 post-vstart cancel for a later uop's fault. It holds **no store data** — that is PSQ's job. It is also the home of the **VSQ-only barrier placeholders** (FENCE, aq-load anchors — ADR 0043 §10). One sentence: **decide when each store uop turns from speculative into releasable, age everything by VSQ id, and restore the ledger after a flush.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **R1 (head-early per-uop drain, ADR 0043 §8/§12):** at the ROB head, each EXECUTED (fault-resolved) uop's VSQ entry **retires** and its cflows drain immediately in uop order (the liveness mechanism that feeds NSQ/ORB and closes the B-3 deadlock); `squash ∩ canWB = ∅` (a `canWB` mark is never canceled). All uops of one instruction share ONE ROB entry (D-1=B, XS parity); the head retire walk is per-uop. **`sq_snap` (R1's own ruling) is sampled pre-own-reserve:** it is the VSQ allocation frontier at the **instruction's** dispatch position, taken **before the instruction's own SQ/LQ halves reserve**, so an AMO's own SQ half lands at `vsq_id ≥ sq_snap` (Block §0/§6.3 — the consumer-side proof lives there; this spec produces the frontier the sample reads, §3.2 #1a).
- **R1 AMENDED (ADR 0043 §13 R5 — the retire precondition, no separate load gate):** for a **store**, the walk's "executed" conjunct is strengthened to **`executed` ∧ cflows PSQ-resident ∧ RAW check complete** — i.e. `set_can_wb` fires only when the uop's cflows are **PSQ-resident** (not ORB-resident, not Nacked/stale) **and** its **RAW check has completed** (the check either found nothing or nuked). Both conjuncts are **PSQ-produced facts** this structure consumes (§2's `check_complete` row; PSQ §3.4/§3.6 publish them). Consequences: (a) an **ORB-resident store holds the ROB head** until its cflows **promote** into the real PSQ, so a younger load is held **by program order** — **no separate load retire-gate exists**; (b) the *check-complete* conjunct covers the RAW check's P0–P3 latency — without it a younger load could retire inside the 3-cycle window between PSQ-residency and the nuke; (c) the ORB's ROB-freeing benefit is **reduced** (the ORB store holds the ROB, bounded by PSQ drain progress) — the accepted, recorded cost; (d) the walk can always advance (**monotone, no deadlock**) because the ORB's promote-oldest/evict-youngest policy keeps the PSQ holding the **oldest** in-flight cflows and **ORB cflows cannot drain** (no D-Cache interface; promotion is the only path) — PSQ §3.5/§3.6, Block I18/§0. **Placeholder carve-out:** a pure placeholder has no cflows and no RAW check, so both added conjuncts are vacuously true and its retire is gated exactly as before (§3.6 #4).
- **R4 (retire ≠ free, ADR 0043 §12):** the walk above is the **RETIRE** event only — it fires `set_can_wb`, advances the **retire pointer** and feeds `stores_to_wb`/fence.i; **the entry stays `allocated`**. A separate **FREE/DEALLOC** event — whole cflow link list drained ∧ freed ∧ ORB-empty (PSQ §3.5), observed via the PSQ — clears `allocated`, advances the **dealloc pointer**, and feeds `vsq_free` + the drain frontier. An entry holds its slot and its VSQ-id age key from enqueue to fully-drained ⇒ no reuse while an in-flight load's `sq_snap` could reference it ⇒ no aliasing. §2's `allocated` row and §3.2 state both events.
- **R1 AMENDED (retire requires PSQ-residency + check-complete, ADR 0043 §13 R5):** the walk's executed-gate gains **two** conjuncts for a store: the VSQ entry's cflows must be **PSQ-resident** (no cflow ORB-resident, stale or Nacked) **and** its **RAW check must have completed**. Both are PSQ-produced per-entry facts (§1.2's residency/`check_complete` rows); the walk reads them at §3.2 #1b. Consequence: an ORB-resident store **holds the ROB head** until promotion, so a **younger load is held by program order** — the amendment *is* the load-side hold (no separate load retire-gate). Accepted cost: the ORB's ROB-freeing benefit is reduced, bounded by PSQ drain progress.
- **I1 (store half, ADR 0043 §2):** ONE VSQ entry per store uop at dispatch, in order; a vector store uop additionally reserves its worst-case `nsLsElem` PSQCredits **at the admission edge** (the parent evaluates `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`; the PSQ's counter is decremented at the same edge); actual cflow entries (`psLsElem ≤ nsLsElem`) are allocated by the PSQ at STA and the over-reservation released then. A pure ordering placeholder takes ONE VSQ entry and **no credit**. Scalar = 1 credit.
- **I17 (VSQ-id ordering frontiers, ADR 0043 §10):** `st_addr_ready`, `drain`, and `visibility` are VSQ-id prefix pointers per thread, published by the parent (Block §3.6); `sq_snap` is a VSQ id; the frontiers' facts come from the PSQ (PSQ §3.8).
- **I18 barrier clause:** the visibility frontier holds at a barrier VSQ entry until `barrier_processed` (a zero-cflow entry would otherwise be vacuously passed).
- **I15 (static flow count):** `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)` is a STATIC function; `vl`, `vstart`, mask values, index values, `stride`, and runtime alignment never enter the reservation arithmetic.
- **I19 (INV-RECOVER, VSQ-id form):** after redirect, every surviving reference (`sq_snap`, VSQ ids, LRQ/PSQ/ORB entry ids) denotes an allocated or surviving-range entry; ready-frontier re-base: `frontier := min(frontier, redirect_boundary)` in VSQ-id space.
- **V13 / I2:** `VSQSize = 128` parity / 32 scaled; `VSQSize ≥ its ROB share`; the ~~`VSQSize == PSQSize × StoreQueueMultiple`~~ tie is SUPERSEDED (ADR 0043 §2 — the free-list PSQ + credit metering dissolve the position identity); no local constants.
- **ADR 0043 §10 (placeholders):** FENCE and aq-load anchors occupy ONLY a VSQ entry — no PSQ slot, no free-list credit, never NSQ/ORB; `barrier_processed` on the entry ctrl; the entry carries the anchor's `rob_idx` (an aq-load anchor SHARES the load's rob_idx — C-12); placeholders are scalar-only; rl-stores/aq-AMOs keep REAL PSQ entries.
- **I5/I6:** ≤ 1 call per interface per cycle; det=1.
- **Parent §3.2 (order 2) / §3.3 / §4.2:** cancel precedes the store-side clean among the store structures (parent §3.2's ordered fan-out); `commit_stores` → the rob-keyed retire walk → PSQ `set_can_wb`; recovery `SQ_R` ≤ 4 CL cycles.

## 1. Interfaces

Widths: `VsIdxW = ceil(log2(VSQSize))` — **the VSQ id** (the store-side age space; monotone extended, cyclic half-range per ADR 0042).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `enq_alloc` | Dispatch router (W1) | `(tid, reqs: [(rob_idx, uop_idx, nsLsElem, barrier, is_placeholder_anchor)] ≤ StoreInsertPorts)` | 1 call | **All-or-nothing** virtual entry reservation (§3.1). Returns per-req the VSQ id **combinationally** (ADR 0024 D1) — the caller-visible `sq_idx` echoed back at `commit_stores`/`insert` dependents, and **the age key** for `sq_snap` snapshots (an in-flight load's `sq_snap` reads it, RAW §1.1). |
| `retire_walk` | Commit router (W12; the frozen `commit_stores(tid, youngest_seqnum, retire_pos)`) | `(tid, youngest_seqnum, retire_pos)` | 1 call | The rob-keyed ROB-head retire walk (§3.2, R1): retire EXECUTED uops of the head instruction, in uop order. `retire_pos` is an **advisory** assertion watermark (Q-6, subsumed by R1 — the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`); `retire_pos = −1` is a hard error (P7). No-op if no advance. |
| `cancel_after` | Squash fan-out (W13, order 2) | `(tid, boundary_vsq_id)` | 1 call | Uop-granular cancel + recovery (§3.3). |
| `set_barrier_processed` | parent (the placeholder's processed event — **setter TBD [g-10]**) | `(tid, vsq_id)` | ≤ 1/cycle | Sets `barrier_processed` on a placeholder entry (§3.6). |
| `set_executed` | the uop's completion path — **StoreUnit §1.2** (an AMO's = the RMW landed, C-4/SG-5; a placeholder's = `barrier_processed`) and **VectorLSQ** for a vector uop's per-uop completion | `(tid, uop_id)` — `uop_id := (vsq_id, uop_idx)`; or the equivalent `(tid, vsq_id, uop_idx)` | ≤ 1/cycle | **The `entries[i].executed` setter (C1-10b).** Sets R1's retire gate on the named uop's VSQ entry (§3.2 #1 reads it, §3.5). Fired at the uop's completion edge — never speculatively, and never by the retire walk itself. **[g-V4-adjacent:** the exact call shape / notification surface for the STA-ack + STD-trigger / completion edges is not named by ADR 0043 (the VectorLSQ spec's [g-V4] records the same hole); the *setter port and its rule* are declared here, the *shape* is flagged, not invented.]** A placeholder's `executed` is its `barrier_processed` (SG-5) — set through `set_barrier_processed`, not through this port. |

### 1.2 Outputs to PSQ (free internal interfaces, Block §3.6)

| Output | Payload | Per-cycle bound | Semantics |
|---|---|---|---|
| `set_can_wb` | `(tid, vsq_id)` | ≤ 1/cycle | R1's **retire** mark — PSQ sets `canWB` on the uop's linked cflow entries (PSQ §3.4). Fired per retired uop. **Not the free event** (R4): the entry stays `allocated` after this fires. **Gated by R1-amended (§13 R5):** fired only when the uop's cflows are **PSQ-resident** ∧ its **RAW check is complete** (both §1.2 facts) ∧ its `executed` bit is set (§3.2 #1b). |
| `redirect_clean` | `(tid, boundary_vsq_id)` | ≤ 1/cycle (recovery) | The cancel boundary in VSQ-id space — PSQ frees the entries + credits of squashed uops and re-bases its frontier facts (recovery step 4). |
| (read) `vsq_free`-driving drained fact | the PSQ's per-VSQ-entry fully-drained fact (link list drained ∧ freed ∧ ORB-empty, PSQ §3.5/§1.2) | every cycle | **The FREE/DEALLOC input (R4):** the PSQ's drained fact is what this structure's §3.2 #1a dealloc step consumes; it feeds `vsq_free` and the drain frontier. It is **not** a retire input (retire is the walk itself). |
| (read) **cflow-resident fact** (R1-amended, §13 R5) | the PSQ's per-VSQ-entry **residency** fact — every cflow of the uop has a **real PSQ entry** (no cflow ORB-resident; no cflow stale/Nacked) | every cycle | **The retire walk's residency conjunct (§3.2 #1b):** the walk fires `set_can_wb` only when every cflow of the uop is PSQ-resident. An ORB-resident store therefore holds the head until promotion (the accepted R5 cost); a stale/Nacked cflow holds it until its fresh translation lands (PSQ §3.9). PSQ-produced; this structure only consumes it. |
| (read) **`check_complete` fact** (R1-amended, §13 R5) | the PSQ's per-VSQ-entry **RAW-check-complete** fact — the uop's RAW check (all its cflow slots, incl. the promotion-time fire for ORB-routed cflows, PSQ §3.6/C1-10a) has reached its outcome | every cycle | **The retire walk's check-complete conjunct (§3.2 #1b):** covers the RAW pipeline's P0–P3 latency (PSQ→RAW `store_addr_writeback` at STA s1 / promotion, §3.3 P0–P3) — without it a younger load could retire inside the 3-cycle window between PSQ-residency and the nuke. PSQ-produced (it owns the fire and the entry); this structure only consumes it. |

### 1.3 Combinational reads

| Read | Consumer | Value |
|---|---|---|
| `vsq_free` | dispatch `rdy()` (one input of the admission conjunction), status (W17) | `VSQSize − valid_entries` (the OTHER input is the PSQ's free-credit count / NSQ slot — parent §3.1; the backward-bus publication: [g-7]). |
| `vsq_id_of(rob_idx, uop_idx)` / `entry fields` | RAW (`sq_snap` semantics), VectorLSQ (uop record), StoreUnit (`sc_rec`/`amo_rec` re-key, PSQ [g-14]) | The age-keyed lookup — the VSQ id of a uop's entry (allocatable at dispatch). |
| `age_matrix(a, b)` | PSQ forwarding/RAW, frontier arithmetic (`is_not_before`) | The pre-computed age relation over VSQ ids (ADR 0043 §3). **This structure is its HOME (M6)** — it is exported here (as a built table or a combinational compare over the enqueue/dequeue positions), not owned by the PSQ, which reads it (PSQ §2/§3.3). |
| `frontier facts` | the parent's status publication table (Block §3.6) | Per-entry `{executed, retired, barrier, barrier_processed, cflow-resident, check-complete}` — the parent derives the three prefix pointers (PSQ §3.8 gives the PSQ-side facts; the **`cflow-resident` / `check-complete`** pair are R1-amended's retire-gate inputs, §13 R5). |
| `empty` / `recovering` | status / dispatch | — |

### 1.4 CallerIfcCL Outputs

None external.

**Latency rationale:** `enq_alloc` returns combinationally because dispatch threads the returned `sq_idx` into the ROB and the load's `sq_snap` in the same cycle; `retire_walk` and `set_can_wb` are edge-delivered so the PSQ commit mark reads a stable frontier; `redirect_clean` is edge-delivered so the PSQ clean sees exactly one recovered value (parent §4.2 pipelining).

## 2. Internal State

Per-thread: `state_vsq[tid] = { entries, enq_ptr, retire_ptr, dealloc_ptr, recovery_step }` (monotone extended counters in VSQ-id space). **Three pointers, two events (R4):** `state_enq_ptr` = the allocation frontier; `state_retire_ptr` = the RETIRE frontier (R1's head walk); `state_dealloc_ptr` = the FREE/DEALLOC frontier (the drained ∧ freed ∧ ORB-empty event). Retire and dealloc advance independently and are never the same pointer.

| Field | Reset | Written by (single writer) | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | `enq_alloc` sets; **the FREE/DEALLOC step (§3.2 #1a) clears; `cancel_after` clears** | Virtual entry occupied. **RETIRE does NOT clear it (R4)** — the entry stays `allocated` until fully drained (§3.2). |
| `entries[i].rob_idx` | — | `enq_alloc` (only) | Retire/cancel key. For an aq-load anchor placeholder: **SHARES the load's `rob_idx`** (C-12 — what makes `nonSpecInstReady` routing work). |
| `entries[i].uop_idx` | — | `enq_alloc` (only) | Uop sequence within the instruction (all uops share ONE ROB entry, D-1=B). **The pair `(vsq_id, uop_idx)` IS `uop_id`** (Block §0's one definition — H5): a VSQ entry's own index is its `vsq_id`, so `uop_id := (entry_id, uop_idx) = (vsq_id, uop_idx)` on the store side. Every per-uop consumer keyed on this entry (the `set_executed` setter, `vstd[]`, the uop record, the element→cflow map) uses that pair, never `rob_idx` alone. |
| `entries[i].nsLsElem` | — | `enq_alloc` (only) | The reserved credit count of this uop (scalar/placeholder-anchor = the applicable rule; a pure placeholder = 0 — no credit). |
| `entries[i].barrier` / `entries[i].barrier_processed` | `False` | `enq_alloc` (only) / `set_barrier_processed` | ADR 0043 §10 placeholder marker + its processed flag (§3.6). |
| `entries[i].executed` | `False` | **`set_executed` (§1.1) — the execute/STD-ack path (StoreUnit; VectorLSQ for a vector uop); a placeholder's = `set_barrier_processed`** | R1's retire gate (a placeholder's "executed" = `barrier_processed`, SG-5; an AMO's = the RMW landed, C-4). Single writer; never set by the walk that reads it. **Under the R1 AMENDMENT (§13 R5) this bit is one of THREE retire-gate conjuncts** — the other two (cflow-resident, check-complete) are **PSQ-produced facts read combinationally at the walk**, not fields here (§1.2/§3.2 #1b). |
| `entries[i].fault` | none | the fault delivery path | A later uop's fault record (R2/R3, §3.2). |
| `state_enq_ptr` | `0` | `enq_alloc` (+`cancel_after` rollback) | The allocation frontier (extended). |
| `state_retire_ptr` | `0` | `retire_walk` (only) | The **RETIRE** frontier (R4) — advanced by R1's executed-gated head walk; never moves backward (a redirect cannot un-retire). |
| `state_dealloc_ptr` | `0` | the **FREE/DEALLOC** step (§3.2 #1a, driven by the PSQ's drained fact) | The **dealloc** frontier (R4) — the oldest entry not yet fully drained. Feeds `vsq_free` and the drain frontier's VSQ-side input. |
| `recovery_step` | idle | the recovery sequence (§3.3) | 4-step participation in parent `SQ_R`. |

Struck fields (superseded at Gate 2): ~~`req_num`~~ (ADR 0043 §2/§7a — `nsLsElem` credits + free-list entries; no physical slots are owned), ~~`entry_end_sq_idx`~~ (the snapshot chain keyed physical positions, which the free list deletes; drain/retire arithmetic is now VSQ-id prefix walking, §3.2), ~~`phys_enq_ptr`/`retired_ptr`~~ (owned by no one — the PSQ free list allocates, the drain frontier is a published VSQ-id pointer). The single `deq_ptr` of the pre-R4 draft is superseded by the **two** named pointers above.

**Mutation discipline:** pointers move only inside the VSQ's `@update_once`; entries are write-once-per-occupancy (except `barrier_processed`/`executed`, single-writer each); the retire walk never moves backward, ever (a redirect cannot un-retire); the dealloc pointer never moves backward either (an entry that entered the FREE flow stays freed — only the cancel window can clear a *not-yet-drained* entry, and cancel is cleanup, not un-drain).

## 3. Functionalities

### 3.1 Dispatch allocation (`enq_alloc`)

1. **Admission (all-or-nothing, parent §3.1 / Block I1):** NACK unless `not recovering` AND `vsq_free ≥ |reqs|` AND — the parent's conjunction — `(PSQ credits ≥ nsLsElem ∨ NSQ-slot-free)` per vector store req (scalar needs 1 credit; a pure placeholder needs none). `rdy()` reflects the VSQ-free term. The credit term is **the PSQ's `free_credits`, read combinationally by the parent** (ADR 0043 §12 R2 — the parent holds no credit FF; this structure holds none either, §5).
2. **Carve:** per request in payload order: one virtual entry at `state_enq_ptr` (write `allocated/rob_idx/uop_idx/nsLsElem/barrier`), then `state_enq_ptr += 1`. Return the VSQ id per request, combinationally. **The credit decrement is the PSQ's** (`reserve_credits`, PSQ §3.0/§3.0's single-owner rule) — fired at the same edge by the parent; this structure tracks only the entry. **`sq_snap` sampling (R1):** an in-flight load's `sq_snap` reads this frontier **before** the instruction's own SQ/LQ halves are carved — the sample is taken at the instruction's dispatch position, so the AMO's own SQ half lands at `vsq_id ≥ sq_snap` (Block §0's `sq_snap` row / §6.3 owns the proof; this structure only produces the monotone frontier the sample reads).
3. **Asserts (hard raise):** `nsLsElem ∈ [0, MaxFlowNum]` (0 only for a pure placeholder); no overlap with an allocated entry; the parent's conjunction held for every req (defensive re-check inside the method, parent §3.1 #3 discipline).

### 3.2 Retire walk (`retire_walk` — R1's rob-keyed head walk) + the separate FREE/DEALLOC step (R4)

All uops of one instruction share ONE ROB entry (D-1=B); the walk is **per-uop in uop order**. **RETIRE and FREE/DEALLOC are two distinct events (ADR 0043 §12 R4 — the pre-R4 draft conflated them; `VSQ:94`'s "clear `allocated` at retire" is struck).**

**1a. FREE/DEALLOC step (`state_dealloc_ptr` — the R4 split).** Independent of the retire walk, each cycle this structure advances `state_dealloc_ptr` past every entry that is at its **free condition**: whole cflow link list **drained ∧ freed** ∧ ORB residency empty (the PSQ's drained fact, PSQ §3.5/§1.2 — the same condition the PSQ's "VSQ free condition" names, and the same one Block §6.2 step 6 / PSQ §3.8 state). For each such entry: **clear `allocated`**, advance `state_dealloc_ptr`, and feed `vsq_free` and the VSQ-side input of the `drain` frontier. Ordering note: FREE can only follow RETIRE for the same entry (`canWB` gates drain eligibility, PSQ §3.5), so the dealloc pointer never passes the retire pointer.

**1b. RETIRE (the walk itself — `state_retire_ptr`).** Walk VSQ entries from `state_retire_ptr` while the entry's `rob_idx` is covered by the head instruction's retire (rob-keyed, per `youngest_seqnum`; `retire_pos` advisory) **and the entry passes the R1-amended retire gate** — all THREE conjuncts:

1. **`executed`** — the entry's own bit (fault-resolved — R1's executed-gate; a placeholder's "executed" = `barrier_processed`, SG-5).
2. **cflow-resident** (ADR 0043 §13 R5) — every cflow of the uop has a **real PSQ entry**: **no cflow ORB-resident**, and none stale/Nacked (a stale store cflow is not address-visible; the in-order walk holds at it — PSQ §3.8/§3.9). PSQ-produced fact, read combinationally (§1.2).
3. **check-complete** (ADR 0043 §13 R5) — the uop's **RAW check has completed** (all its cflow slots fired — the STA-s1 fire for straight-to-PSQ cflows, the **promotion-time** fire for ORB-routed ones, PSQ §3.6/C1-10a — and the pipeline has reached its outcome, P0–P3). PSQ-produced fact, read combinationally (§1.2). **Why this conjunct exists:** without it a younger load could retire inside the **3-cycle window** between PSQ-residency and the nuke (`store_addr_writeback` → P0 → P1 → P2 → P3, RAW §4).

Fire `set_can_wb(tid, vsq_id)` per retired entry and **advance `state_retire_ptr`** — its cflows drain immediately in uop order (PSQ §3.5), **freeing PSQ credits** (the liveness mechanism that feeds NSQ/ORB). **Do NOT clear `allocated` here** (R4) and do NOT advance `state_dealloc_ptr` — the entry keeps its slot **and its VSQ-id age key** until step 1a's free condition is met, which is the no-aliasing guarantee (no in-flight load's `sq_snap` can reference a re-dispatched uop). RETIRE also feeds `stores_to_wb` / the fence.i constraint (Block §6.2 step 4).

**The amendment's two consequences (ADR 0043 §13 R5; both normative).** (a) **An ORB-resident store holds the ROB head** until its cflows promote into the real PSQ — so a **younger load is held by program order**, and **no separate load retire-gate exists** (this amendment IS the load-side hold; the LoadUnit's former row-6b visibility park is struck, LoadUnit §3.4). (b) **The ORB's ROB-freeing benefit is reduced** — the accepted, recorded cost, bounded by PSQ drain progress.
**Placeholder carve-out:** a pure placeholder has no cflow link list and no RAW check, so conjuncts 2 and 3 are **vacuously true** for it; its retire gate is exactly `barrier_processed` (§3.6 #4, SG-5) — the amendment changes nothing for placeholders (an rl-store/aq-AMO keeps real cflows and is gated normally; it *has* address-visible cflows and a check).
2. **A not-yet-executed head uop holds the walk** (the instruction stays at the ROB head; its VSQ entry is the R2 waiter) — R1 never retires an un-`allValid` store (C-4 closed by construction). **Likewise an executed-but-ORB-resident, or executed-but-check-pending, head uop holds the walk** (the R1 amendment) — the head holds until promotion / the check's outcome, which is what holds younger loads by program order.
3. **R2 drain-then-trap (a later uop's fault):** the fault waits until every older sibling uop's cflows have drained, then traps with **`vstart = uop_idx·(VLEN/EEW) + elem`** (byte-exact Spike parity: elements < `vstart` in memory, ≥ `vstart` not written).
4. **R3 post-vstart cancel:** the fault **cancels younger siblings' VSQ entries and undrained cflows pre-drain**; re-execution from `vstart` treats uops fully below `vstart` as no-access no-ops (their entries re-execute empty).
5. **Asserts:** the covered range is disjoint from any live cancel window (I4's VSQ-side half); monotone vs. the previous retire walk; a covered-but-unallocated entry is a hole = position accounting bug → hard raise; **`state_dealloc_ptr` never passes `state_retire_ptr`, and an entry cleared by 1a is never walked by 1b** (R4's two-pointer invariant).

**Cost note (R4).** A uop holds its VSQ slot from dispatch until **fully drained** — no longer just until retire. `VSQSize = 128` vs `PSQSize = 64` gives 2× headroom, and the in-order fast drain keeps the tail short (ADR 0043 §12 R4 records the cost).

### 3.3 Redirect cancel & recovery (`cancel_after`; parent `SQ_R`, ≤ 4 cycles)

| Step | Action |
|---|---|
| 1. cancel-clear | Clear `allocated` on entries with VSQ id `> boundary_vsq_id` — **uop-granular** (no ranges to split; B-13 closes by construction). Cancel is a *cleanup* of not-yet-drained entries: it clears `allocated` without waiting for the free condition (nothing is in flight to drain), and it never touches a `canWB` entry (I4). |
| 2. enq rollback | `state_enq_ptr` rolls back past the cleared entries (the valid-prefix arithmetic). **`state_retire_ptr` and `state_dealloc_ptr` do NOT roll back** (R4: retirements never roll back; an entry that reached the free condition has left — the cancel window is strictly younger than the retire frontier, §3.2 #5). |
| 3. cancel fan-out | Fire `redirect_clean(tid, boundary_vsq_id)` to the PSQ — it frees the entries + credits of the squashed uops (a not-yet-STA'd uop's whole `nsLsElem` reservation returns; the credit increment is the PSQ's own, PSQ §3.0/§3.7) and re-bases its frontier facts by the **min-rule** (I19: `frontier := min(frontier, redirect_boundary)` in VSQ-id space). |
| 4. PSQ clean | PSQ-side action (PSQ §3.7). The VSQ waits for its ack to leave recovery. |

Observable dispatch stall ≤ 4 cycles (`sqRecoverStall` equivalent, parent §4.2). **Retired entries are untouched** (retirements never roll back; `canWB` squash-immunity is I4) — and under R4 a retired-but-not-yet-drained entry is untouched too, keeping its slot and age key. Squash is uop-granular on both queues (the vstart three-case: redirect/RAW-nuke ⇒ `vstart = 0` at re-execution by invariant — Block §0).

### 3.3a `sq_snap` (R1 — the pre-own-reserve frontier)

`sq_snap` = the VSQ allocation frontier (`state_enq_ptr`) **at the instruction's dispatch position, sampled BEFORE the instruction's own SQ/LQ halves reserve** (ADR 0043 §12 R1). Consumers: the AMO-DRAIN `C_ST` gate and the forwarding window (Block §0/§6.3, LoadUnit, PSQ §3.3). **This structure's only role is to produce the frontier** — the sample is taken upstream at the instruction's dispatch position so that the AMO's own SQ half lands at `vsq_id ≥ sq_snap`; the proof (and the pair-exclusion consequence) lives in Block §0/§6.3 and must not be re-derived here. Cross-ref: Block §0's `sq_snap` row, Block §6.3.

### 3.4 Exports & status

`vsq_free`, `vsq_id_of` lookups, the **`age_matrix`** (this structure's export — M6: the PSQ reads it, §1.3/§2), frontier facts, `empty`, `recovering`; counters: `retire_per_cycle`, **`dealloc_per_cycle`** (R4 — the two events are counted separately so a test can assert they are distinct), `cancel_count_total`, a per-uop retire-gate hold count (R1 diagnostics), **and (R1-amended, §13 R5) the two gate-hold counters `retire_hold_orb_resident` / `retire_hold_check_pending`** — so a test can assert the head is held for the *right* reason (promotion pending vs check outcome pending), separately from the un-executed hold.

### 3.5 Uop retire walk (per-uop completion tracking)

Per-uop completion is tracked **on the VSQ entry**: `executed` is set by the uop's execute/STD-ack path (**the `set_executed` callee of §1.1** — StoreUnit/VectorLSQ feed it; an AMO's = the RMW landed, a placeholder's = `barrier_processed`). **The setter is single-writer and is never the walk that reads it** (a self-set would make the gate vacuous). The R1 walk consumes it. **R2's `vstart` arithmetic is keyed on `uop_idx·(VLEN/EEW) + elem`** — the uop index and the faulting element come from the faulting uop's record (`elem` is derived at the fault site, StoreUnit/VectorLSQ §3). **Keys:** the per-uop identity used here and by every consumer is **`uop_id := (vsq_id, uop_idx)`** (Block §0's one definition, H5) — `rob_idx` alone is NOT uop-unique under D-1=B.

### 3.6 VSQ-only barrier placeholders (ADR 0043 §10 — supersedes ADR 0041's PSQ-slot shape)

FENCE and aq-load anchors occupy **ONLY a VSQ entry** — no PSQ slot, no free-list credit, never NSQ/ORB. **Six companions (the ruled set):**

1. `barrier_processed` lives on the VSQ entry ctrl (setter: `set_barrier_processed` — the producer is the parent's release path; v1's `fence_complete` is dead, Block §3.1. **[g-10]** ADR 0043 names the flag but not its setter — the parent/VSQ boundary must own the producer; flagged, not invented).
2. The addr-ready frontier holds at `barrier ∧ ¬processed` (a VSQ flag consult, PSQ §3.8).
3. The visibility frontier gains the barrier clause (I18 — a zero-cflow entry would otherwise be vacuously passed).
4. The drain gate holds/skips on the VSQ flag: an unprocessed placeholder entry holds the retire walk; a processed one **retires with its `rob_idx`** (no PSQ pop exists — H1's barrier no-op-pop class is deleted). **Under R4 a placeholder has no cflow link list to drain, so its free condition is `link list empty (vacuous) ∧ freed (vacuous) ∧ ORB-empty (never resident)` — i.e. the free step (§3.2 #1a) completes in the same cycle the retire fires**; the two events remain distinct in accounting (they are separate counters) even when they coincide.
5. Placeholders are scalar-only (RVV vector memory carries no aq/rl — vector ordering is via FENCE).
6. rl-stores and aq-AMOs keep REAL PSQ entries (they have bytes; they hold the frontiers as ordinary stores).

A placeholder entry carries the anchor's `rob_idx`; an **aq-load anchor SHARES the load's `rob_idx`** (C-12). The retention package (G-5/G-6): XS's blanket NoSpec+BlockBack is REJECTED; the ROB-head aq-disable timing is kept with the delta recorded (younger loads held longer; the Q-8 window absorbs it). The squash fan-out's LoadUnit/StoreUnit rows (rsv clear via the rob_idx boundary) are the parent's (C-11).

## 4. Timing

### 4.1 Intra-pass order (`@update_once`, det=1)

1. `pending_cancel_after` (recovery steps 1–3 as scheduled by the parent FSM);
2. `pending_retire_walk` (R1 advance + `set_can_wb` fires — **RETIRE only**: advance `state_retire_ptr`, clear nothing);
2a. **the FREE/DEALLOC step** (§3.2 #1a) — advance `state_dealloc_ptr` past the entries whose PSQ drained fact is set, clear `allocated`, feed `vsq_free`; runs after the retire walk so a same-cycle retire whose drain already completed can free in the same pass, and after cancel (step 1) so a canceled entry is never also freed;
3. `pending_enq_alloc` — admission against committed free counts (freed-this-cycle entries allocatable next edge — FL-2 parity);
4. `@update_ff`.

Cancel-before-retire same cycle: a redirect killing un-retired entries and a retire of older entries compose cleanly (disjoint windows by robIdx order — the retired are older than the killed). Enqueue-last: a same-cycle new allocation cannot land in a just-canceled slot (its admission reads committed state; recovery also NACKs it — defensive double-gate).

### 4.2 Latencies

| Operation | Latency |
|---|---|
| `enq_alloc` → VSQ id returned / state visible | combinational return; edge |
| `retire_walk` → `set_can_wb` fired / PSQ mark | edge N; PSQ reads it N+1 |
| `set_executed` (C1-10b) → the retire gate opens | edge N; the walk reads it N+1 |
| **PSQ-residency / `check_complete` fact (R1-amended, §13 R5) → the retire gate opens** | the cycle the PSQ publishes the fact (an ORB→PSQ promotion, or the check's outcome landing at P3); the walk reads it at the next pass — **this is the hold that a younger load's program-order stall rides** |
| RETIRE (`state_retire_ptr` advance) → `stores_to_wb`/fence.i | edge N |
| PSQ's drained fact → FREE/DEALLOC (`state_dealloc_ptr` advance, `vsq_free`) | entry-driven: the cycle after the PSQ's last pop for that VSQ entry (R4; the two pointers advance independently) |
| `cancel_after` → dispatch re-admitted | ≤ 4 cycles (parent `SQ_R`) |
| `set_barrier_processed` → frontier clauses release | next cycle (the frontier facts are registered) |

## 5. Simplifications and Explicitly Out of Scope

- **No `preCommitPtr` / pre-commit drain** (D1-R2's descendant, R1 form): the retire walk's only safety gates are the per-uop **executed** bit at the ROB head **plus (R1-amended, §13 R5) the PSQ-produced residency and check-complete facts**. XS's `preCommitRelease` feedback is not built (no Sbuffer).
- **No `EnsbufferWidth`** anything (no Sbuffer; I10).
- **No physical-slot arithmetic** (superseded): ~~Σ`req_num` walks~~, ~~the `entry_end_sq_idx` snapshot chain~~, ~~`physical_free`/`phys_enq_ptr`/`retired_ptr`~~ — the PSQ free list allocates entries; the drain/visibility arithmetic is VSQ-id prefix walking (I17) with per-VSQ-entry facts from the PSQ. The snapshot recovery of §3.3 is the valid-prefix rollback, not a physical-pointer restore.
- **No single `deq_ptr`** (R4): the one retire/dealloc pointer of the pre-R4 draft is split into `state_retire_ptr` + `state_dealloc_ptr` (§2) because the two events are distinct. No mechanism is added — both were already implied by R1 (retire) and PSQ §3.5 (free).
- **No credit accounting here** (the PSQ's `reserve_credits` owns the counter — **the PSQ owns `free_credits`, the parent reads it combinationally, ADR 0043 §12 R2**, so nothing credit-related lives in this structure; the parent owns the admission conjunction and the NSQ — Block §3.6).
- Out of scope: PSQ data-path (its spec), drain gating (PSQ), StoreSet, RAW/RAR frontiers (the PSQ produces the store-side frontier facts and this structure produces the VSQ-side ones; the parent publishes), the NSQ (parent spec).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_VirtualStoreQueue/`

| File | Obligation |
|---|---|
| `test_alloc.py` | One entry per store uop in order; VSQ id returned combinationally; all-or-nothing NACK on VSQ-free (the credit term is the PSQ's counter, read by the parent — assert the parent holds no credit FF); `nsLsElem` recorded; a placeholder takes 1 entry + 0 credit; **`sq_snap` sampled pre-own-reserve: assert the sampled frontier is ≤ the AMO's own SQ half's resulting `vsq_id` (R1)**. |
| `test_retire_walk_r1.py` | Per-uop retire in uop order at the head; `set_can_wb` fired per retired entry; an un-executed head uop holds the walk (R1 gate; C-4 shape — never retires un-`allValid`) — **and (R1-amended, §13 R5) an EXECUTED head uop whose cflows are ORB-resident holds the walk until promotion, and one whose RAW check is still in flight (P0–P3) holds it until the outcome lands**; **RETIRE advances `state_retire_ptr` and does NOT clear `allocated` (R4)**; `retire_pos=−1` → hard error; no-op walk legal; hole in window → hard raise; advisory `retire_pos` audit; the two amended gate-hold counters fire for their own reasons. |
| `test_r4_retire_vs_free.py` | **The R4 split, tested end to end:** after the head walk the entry is still `allocated` and still holds its VSQ-id age key (a younger load's `sq_snap` cannot alias a re-dispatched uop); the entry clears **only** when the PSQ reports drained ∧ freed ∧ ORB-empty; `state_dealloc_ptr` advances on that event and never passes `state_retire_ptr`; `vsq_free` rises at FREE, not at RETIRE; `dealloc_per_cycle`/`retire_per_cycle` are separately observable; a placeholder's vacuous free condition (§3.6 #4) frees same-cycle but is still counted as two events. |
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
- **The pre-R4 "clear `allocated` at retire" rule is struck** (ADR 0043 §12 R4): RETIRE (`set_can_wb` + `state_retire_ptr`; the entry stays `allocated`) and FREE/DEALLOC (drained ∧ freed ∧ ORB-empty → clear `allocated`, advance `state_dealloc_ptr`, feed `vsq_free`) are two named events with two pointers (§2/§3.2); the entry holds its slot and age key enqueue→fully-drained, which is R4's no-aliasing guarantee.
- **New:** the VSQ-id age space + frontiers (I17/I18), R1/R2/R3 (§3.2), the R4 retire/free split (§2/§3.2), **the R1 amendment's two extra retire-gate conjuncts + its no-separate-load-gate consequence (§0/§3.2 — ADR 0043 §13 R5)**, the VSQ-only placeholder companions (§3.6), the `executed` setter (§1.1, C1-10b), the `age_matrix` home (§1.3, M6).

**ADR 0043 §12 (R1–R4) and §13 (R5/R6) as applied by this spec:**

| Ruling | Where this spec states it |
|---|---|
| **R1** — `sq_snap` = the VSQ allocation frontier at the instruction's dispatch position, sampled **pre-own-reserve** | §0 (the R1 bullet); §3.1 #2 (`sq_snap` sampling); §3.3a (the dedicated statement + cross-ref to Block §0/§6.3); §6 (`test_alloc.py` obligation) |
| **R1 AMENDED (§13 R5)** — a store retires only when its cflows are PSQ-resident ∧ its RAW check is complete; an ORB-resident store holds the ROB head (so a younger load is held by program order — no separate load gate) | §0 (the R1-AMENDED bullet); §1.2 (the `cflow-resident` / `check_complete` read rows); §1.3 (frontier-facts row); §2 (`executed` row note: three conjuncts); §3.2 #1b (the three-conjunct gate + the two consequences + the placeholder carve-out) and #2; §3.4 (the two hold counters); §4.2 (the fact→gate row); §5; §6 (`test_retire_walk_r1.py`) |
| **§13 liveness invariant** — ORB cflows cannot drain (no D-Cache interface); promote-oldest/evict-youngest keeps the PSQ holding the oldest ⇒ the amended gate is always satisfiable (monotone) | §0 (the R1-AMENDED bullet (d)); §3.2 #1b consequence (a). Mechanism home: PSQ §3.5/§3.6; Block I18/§0. |
| **R4** — RETIRE (`set_can_wb` + retire pointer, entry stays `allocated`) vs FREE/DEALLOC (drained ∧ freed ∧ ORB-empty) | §0 (the R4 bullet); §2 (`allocated` row + the three pointers + the two-pointer mutation rule); §3.2 (#1a/1b + #5 + the cost note); §3.3 step 2; §3.6 #4 (placeholder vacuous free); §4.1 case 2a; §4.2 rows; §6 (`test_r4_retire_vs_free.py`); §7 |
| **R2** — the PSQ owns `PSQCredits`; the parent reads it, no parent FF | §3.1 #1 (the credit term is the PSQ's `free_credits`, read by the parent); §5 ("No credit accounting here") |
| **H6/C1-8** — `sq_phys_idx` = the VSQ id | §1.3 `vsq_id_of` row (the re-key this structure exports); §8 [g-14] |

## 8. Open Items

- **[g-10]** `barrier_processed` setter: ADR 0043 names the flag and its companions but not its producer (v1's `fence_complete` is dead). §1.1 carries a `set_barrier_processed` callee with the producer marked TBD — the parent's release path must own it.
- **[g-13]** **R2/R3 hand-off shape:** ADR 0043 §8 rules the semantics (drain-then-trap; `vstart` formula; post-vstart cancel) but not which component traps (`retire_walk`'s fault record vs. the ROB's own trap logic) nor who computes `elem` inside the uop. §3.2 #3/#4 state the semantics with the trap-fire owner flagged.
- **[g-14]** `sq_phys_idx` key space: `amo_rec`/`sc_rec` and the Q-5′ pending table need a from-dispatch key; under the free list the PSQ entry id exists only post-STA. This spec exports `vsq_id_of(...)` as the re-key (Q27's VSQ-id space); ADR 0043 keeps the `sq_phys_idx` name (Block §3.6) — confirm the re-key. **Status after the H6/C1-8 fix:** all three specs now agree the key is the VSQ id (Block §0's `sq_phys_idx` row, StoreUnit §1/§2, PSQ §1) — the re-key is stated, not merely flagged.
- **[g-V4-adjacent — new, from the C1-10b fix]** The **`executed` setter's call shape**: §1.1 declares the `set_executed` port, its payload (`(tid, uop_id)` = `(vsq_id, uop_idx)`) and its rule (fired at the uop's completion edge by the StoreUnit/VectorLSQ path), but ADR 0043 does not name the notification surface for the completion/STA-ack/STD-trigger edges (the VectorLSQ spec's [g-V4] records the same hole for its record free condition). The port exists here; the *shape* is flagged, not invented. Corollary flagged in the same place: if the architect prefers the completion path to keep only the VSQ-id (dropping `uop_idx`), the setter becomes per-VSQ-entry and the walk's `executed` gate becomes uop-group-granular — that would weaken R1's per-uop gate and is **not** adopted.
- **[g-dealloc-source — new, from the R4 fix]** Which physical surface carries the PSQ's **drained fact** for the FREE/DEALLOC step: the PSQ publishes per-VSQ-entry `{addr-visible, drained, cflow-resident}` facts to the parent's publication table (§1.2/§3.8), and this structure consumes the drained one — but the parent's W-table has no row carrying that fact back down to the VSQ (W17 is the aggregation row). The mechanism is stated (§3.2 #1a); the parent-side routing row is the parent spec's edit.
- **[g-R5-facts — new, from the R1 amendment (§13 R5)]** The two **retire-gate facts** (`cflow-resident`, `check_complete`) are read by this structure (§1.2/§3.2 #1b) but their **producing surface is not named by ADR 0043**: the PSQ owns both the residency state (§3.6's ORB↔PSQ moves) and the RAW fire (PSQ §3.6/C1-10a for the promotion-time fire), so the PSQ is the producer — but whether they reach the VSQ via the parent publication table (an added row) or via a direct PSQ→VSQ free-internal interface is the **parent spec's / PSQ spec's** edit. Same class as [g-dealloc-source]. Mechanism stated; routing flagged. **Related:** the PSQ's promotion-time RAW fire's own port attribution is already flagged there as [g-V4-adjacent] (PSQ §8) — the `check_complete` fact's production depends on whoever owns that fire.

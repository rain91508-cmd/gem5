# LSQv2_LSQParentCL — top-level wiring; sole owner of the external ports — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) (§3 interface contract, §4 sub-block map)
> **Reference (logic relocated from):** v1 `LSQParentCL_SubBlock_Spec.md` (deleted at cutover); XS `LSQWrapper.scala` / `LoadQueue.scala` (interconnect layer)
> **gem5 reference:** `src/cpu/o3/lsq.hh`, `src/cpu/o3/lsq.cc` (the LSQ wrapper)
> **Implementation:** `pymtl3/o3/lsq_v2/lsq_parent_cl.py`
> **ADRs carried:** 0007 (IEW sibling), 0010 (retire_pos), 0013 (TLBI), 0020 (LSQ-owns-re-execution), 0022 (tags), 0024 (dispatch-time insert), 0033 (IQ completion ports), 0041 (barrier placeholders — superseded for pure placeholders by ADR 0043 §10), 0042 (anchor law), [0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) (cflows, free-list PSQ + ORB + NSQ, VSQ-id frontiers, D-1=B + R1–R3, the status publication table, the class-pending violation arbiter — **the authority for every vector/cflow mechanism in this spec**)

LSQParentCL v2 instantiates the eleven v2 sub-blocks plus the amended v1 DTLBProbeCL, owns **every** external port of Block spec §3 (children have none), and owns the request fan-in/fan-out (dispatch, execute, commit, squash, TLBI), status aggregation for the backward bus, the recovery staggering FSM, and — per ADR 0043 — the **NSQ** (vector-store parking, §3.6; its spec home, Block §3.6/§4 row 3), the **store-admission credit counter** (`PSQCredits`, §3.1), the **status publication table** (§3.4, Q38), and the **violation class-pending arbiter** (§3.5, Q31). It holds **no** per-entry queue state beyond the NSQ's parked vector-store uop halves: every other queue, pipeline and predictor state lives in a child. Self-contained: this spec + Block §3 define the whole external surface; children define their own internals.

## 0. Inherited Frozen Decisions (no re-litigation)

- **R3/R5:** clean-room `lsq_v2/` package; hard cutover; **no v1 fallback, no runtime A/B switch**.
- **~~V1′/R5 + I1: per-flow allocation; atomic range reservation; redirect cancels whole ranges~~** — **SUPERSEDED (ADR 0043 §2/§6a):** ONE VSQ/VLQ entry per uop + `nsLsElem` PSQCredits at the admission edge (I1, Block §0); squash is uop-granular — no ranges exist. The parent fans the uop-granular cancel out; children execute it.
- **I5:** ≤ 1 call per interface per cycle everywhere, including parent↔child edges (multi-entry payloads). **Especially load-bearing for the parent** — it routes everything (Block §9 scope note).
- **D1-R2/I4:** R1 head-early per-uop drain (I4, Block §0 — ADR 0043 §8); `squash ∩ canWB = ∅` — the parent's squash fan-out never orders a PSQ clear ahead of a canWB skip.
- **E1/I14:** `violation_signal` carries `kind ∈ {raw_nuke, rar_flush_after}`; sticky+ack (ADR 0003).
- **~~ADR 0041: barrier placeholders are ordinary VSQ entries with `reqNum = 1`~~** — **SUPERSEDED for pure placeholders (ADR 0043 §10):** FENCE and aq-load anchors occupy ONLY a VSQ entry — no PSQ slot, no free-list credit, never NSQ/ORB (§3.1 #1b). rl-stores/aq-AMOs keep real PSQ entries.
- **V10:** vector uops enter through the E4 ports at uop granularity; the parent never sees flows **or cflows** (cflow computation is VectorLSQ/STA-LDU territory; ADR 0043 §1).
- **~~ADR 0013/0020: TLBI full-flush semantics + eager re-translation, re-homed into the Load/Store pipelines~~** — **SUPERSEDED (ADR 0043 §11):** TLBI is stale-on-entry + epoch — stale marks live on LRQ (load cflows) / PSQ+ORB (store cflows) entries; per-entry re-translation; the parent publishes `tlb_walk_done` (§3.4) and aggregates `tlbi_sync_comp` (zero stale entries across the three structures).
- **ADR 0043 (2026-10-04, Q1–Q40):** the ruling authority for every vector/cflow mechanism this spec wires (Block spec header + §3.7 authority order).

## 1. Interfaces

Widths symbolic per Block §2/§3. All external ports are the Block §3.1 table verbatim (frozen + E1–E4 fields) — **this section does not restate their signatures**; it states the parent-side calling discipline and the internal wiring. Per-cycle bounds are Block §3's table.

### 1.1 External (Block §3 — owned here, no child touches them)

CalleeIfcCL inputs buffered into `pending_*` (Layer 1), consumed by the routing logic of §3; CallerIfcCL outputs fired from `@update_once` (Layers 2–4) only. `snoop_resp` is the one combinational same-cycle output (ack of `snoop_inv`).

### 1.2 Internal wiring table (who calls whom; each row ≤ 1 call/port/cycle, multi-entry where marked)

Rows W1–W18 above. **W13 (squash fan-out) and W17 (status publication) name LoadUnit/StoreUnit and every child** (C-11/F-12 closed — the fan-out omits nothing; §3.2/§3.4).

### 1.2a Combinational-read mesh (F-12's fix; every cross-child read goes through the parent)

| Reader | Read | Producer (owner) |
|---|---|---|
| LoadUnit / StoreUnit kill filters | committed-redirect register (`redirect_rob_idx[tid]`) | **the parent** — latched at the `ic_squash` edge (`@update_ff`), read by the row-1 kill filters the next cycle (C-11/F-12; publisher named here) |
| RAW §3.1/§3.2, LRQ, C_ST/C_SMF/C_MA/AMO-DRAIN sites | the three VSQ-id frontiers (`st_addr_ready`, `drain`, `visibility`) | **the parent publication table** (§3.4, Q38; computed from VSQ/PSQ/ORB committed state) |
| LoadUnit C_SO site | `rob_head` (a rob_idx) | **the parent publication table** (§3.4) |
| RAR §3.1, LRQ `C_RAR` wake | `ld_wb_ptr` | VLQ (routed by the parent, never owned) |
| RAW §1.3 | `st_addr_ready` frontier | parent publication table (a VSQ id — I17; the PSQ-position form is superseded) |
| Dispatch router / StoreSet LFST walk | PSQ/ORB free counters | PSQ (ORB home: PSQ spec §3.6) |
| StoreSet `check_inst` | SSIT+LFST tables | StoreSetCL (combinational, W1) |

| # | Edge | Payload | Timing |
|---|---|---|---|
| W1 | Dispatch router → VLQ / VSQ / VectorLSQ / StoreSetCL / NSQ | `enq_alloc(uop)` — per-uop entry alloc (ONE per uop; multi-slot payload up to `LoadInsertPorts`/`StoreInsertPorts`); vector stores additionally take `nsLsElem` PSQCredits at the admission edge or park in the NSQ (§3.1 #2); StoreSet `check_inst(pc)` is a **combinational read** during `insert_*` (same-cycle return, ADR 0024 D1) | Layer 1 → children |
| W2 | Issue router → LoadUnit / VectorLSQ / StoreUnit | `execute_load` → LoadUnit s0 accept; `execute_vec_load(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` → VectorLSQ/LoadUnit uop accept (full operand set, Block §3.5(a) E4a — ReadOperand Phase A); `execute_store_addr` → StoreUnit STA; `execute_vec_store(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN])` → VectorLSQ (E4a); `execute_store_data` → StoreUnit STD/VStd (ONE call per uop, vector — Block §3.5(c)) | Layer 1 |
| W2a | Issue router → MergeBuffer | `vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])` fired with `execute_vec_load` (B-4/Q39, Block §3.6) | Layer 1 |
| W3 | LoadUnit s2 → RAR / RAW / PSQ | RAR `alloc_and_query` (one per in-flight load **cflow**; RAR registration rides the LRQ entry, Block §6.4 step 3); RAW `register` (per cflow; intra-uop guard I16 at eligibility); PSQ `forward_query` (uniform line+bitmap key, Block §0) | combinational within the pass |
| W4 | StoreUnit STA s1 / Vector-STA → RAW / PSQ / StoreSetCL | RAW `store_addr_writeback` (per-cflow store-side CAM query — one payload slot per cflow, line-granular); PSQ `write_addr` (data-entry fields + `addrValid` + memoryType) + free-list entry allocation (one per cflow, at STA) + credit release (`nsLsElem − psLsElem`); ORB/PSQ free-list calls; StoreSet `updateLFST(sq_idx, ssid, storeSetHit)` | Layer 2–4 |
| W5 | LoadUnit s3 / MergeBuffer → VLQ | VLQ `mark_committed(lq_idx)` scalar; vector per-uop completion mark (ONE per load uop; the per-flow `mark_range_committed(start, num)` is superseded — the VLQ is per-uop, ADR 0043 §6a) | Layer 2–4 |
| W6 | LoadUnit s2/s3 → LRQ | LRQ `enqueue(cflow, cause, …)` — ONE LRQ entry per load cflow at generation (scalar-uniform, I12); **generation-side backpressure**: LRQ-full stalls cflow generation at the source (the LRQ is never an always-ready enqueue) | Layer 2–4 |
| W7 | RAW → parent / StoreSetCL | RAW nuke: parent fires `violation_signal(kind='raw_nuke', payload=oldest violating load, rob_idx+sre_id per I13)`; StoreSet trains **per PRESENTED payload** (Q31 — §3.5) | Layer 2–4 |
| W8 | RAR (via LoadUnit s3) → parent | `violation_signal(kind='rar_flush_after', payload=violating older load)` — sticky+ack like W7; arbitration at the class-pending arbiter (W9) | Layer 2–4 |
| W9 | Violation class-pending arbiter (§3.5, Q31) | one payload register + RAW/RAR class-pending bits: detectors never drop their own detections; same-cycle RAW > RAR (loser held, re-asserted); same-class retry while its class is pending dropped only when its window is covered (RAW always — inclusive-squash anchor law; RAR only vs an older-or-equal pending anchor); StoreSet trains per PRESENTED payload | Layer 2–4 |
| W10 | PSQ write engine → D-Cache port | `dcache_store_pa_req` in VSQ program order (cflow beats; up to K = `DcacheWritePorts` beats in flight within one VSQ entry), `storesInFlight` counts allocated cflow entries (ADR 0043 §2a) | Layer 4 |
| W11 | D-Cache resp ports → LoadUnit / PSQ / MergeBuffer | `LoadDCacheResp`/`StoreDCacheResp` routed by `idx`/`is_frag1` per ADR 0022; vector return beats scatter to the MergeBuffer via the reverse bank map (Block §6.4 step 2) | Layer 1 |
| W12 | Commit router → VLQ / VSQ / PSQ | `commit_loads` → VLQ `pop_by_retire_pos` (advisory watermark — Q-6); `commit_stores` → VSQ retire walk (rob-keyed, R1's per-uop executed-gate head walk) → PSQ `set_canWB` for the retired uop's cflow link list (no physical-range arithmetic — the VSQ entry holds the link head) | Layer 1 → 2–4 |
| W13 | Squash fan-out → every child (incl. LoadUnit/StoreUnit rows, C-11) | §3.2 table (ordered) | Layer 1 → 2–4 |
| W14 | StoreSet → LRQ / issue path | LFST wakeup: `wakeup(sq_idx)` unblocks LRQ `C_MA` waiters (Block §6.3); `mdp_wakeup` payloads bounded by `DependentBroadcastWidth` (Block §2.3 — the stale "dependents broadcast" gloss is retired) | Layer 2–4 |
| W15 | MergeBuffer → WriteBack ports | per-uop `create_vec_load` (Q40 — fires when THAT uop's bitmap fills) + per-uop-destination vector scoreboard set + `fu_real_complete` | Layer 4 |
| W16 | TLBI router | `tlbi_inv` → mark stale the matching in-flight translated entries ON their housing structures (LRQ load cflows / PSQ+ORB store cflows — ADR 0043 §11); `tlb_walk_done` epoch/event pulse publication (§3.4) re-arms stale entries' re-translation; `tlbi_sync_comp` = zero stale entries across the three structures (parent aggregates) | Layer 1 / read |
| W17 | Status aggregator + **the status publication table** | §3.4 (the publication table is a named W-row product, Q38) | every cycle |
| W18 | LoadUnit → StoreUnit | `amo_old_value(sq_phys_idx, data, size)` at the completing `is_amo_half` cflow's final completion (C-2 RMW hook, Block §3.6/§6.3); the `sq_phys_idx` pairing rides the Q-5′ dispatch-latched pending table keyed by `lq_idx` (Block §3.6) | Layer 2–4 |

### 1.3 CallerIfcCL Outputs

All Block §3.1 CallerIfcCL rows are fired **from the parent** (or by a child through a parent-provided bridge — the v1 `sq_store_*_bridge` pattern is retained where pymtl3 `//=` requires it): `lsq_execute_resp`, `violation_signal`, `translate_req` (three-way shared: parent initial path + child re-translation paths alias one DTLB port; **command class 3-valued** `cmd ∈ {ld, st, atom_w}` — C-10, Block §3.1; responses epoch-stamped, Block §3.3), `dcache_load_pa_req`, `dcache_store_pa_req` (cflow-beat payload width: [g-5], Block §2.1), `dcache_va_probe_req`/`dcache_va_probe_pa` (DTLBProbeCL-driven, parent-held), `fu_real_complete`/`fu_early_complete`/`fu_nack`, `sb_setReg` (+ vector variant, W15 — per-uop-destination ready-bit, Q40), `tlbi_sync_comp`, `bc_contribution`, `snoop_resp`.

## 2. Internal State

| Variable | Type | Description |
|---|---|---|
| `state_recovery[tid]` | FF ∈ {`None`, `LQ_R`, `SQ_R`, `LQ_SQ_R`} | recovery staggering FSM (§4.2); `None` = normal |
| `state_recovery_deadline[tid]` | FF int | cycles remaining in the current recovery phase (≤ 4) |
| `state_stores_to_wb[tid]` | FF int | aggregated PSQ canWB-not-yet-acked count (drives `has_stores_to_wb`) |
| `state_free_lq[tid]` / `state_free_sq[tid]` | FF int | latched per-cycle snapshots of child free counts (read in `@update_once` for the backward bus — last cycle's committed values, correct for a backward bus by construction). **`state_free_sq` semantics under credit metering: [g-7]** — ADR 0043 §11 rules the internal admission conjunction (§3.1 #2) but is **silent on what the backward-bus count publishes** (VSQ-free alone? credits? a "largest admissible" figure?). Flagged, not invented; the v1 min(VSQ-virtual, PSQ-physical) form is struck (the PSQ position identity is gone under the free list). |
| `state_psq_credits` | FF int | **the store-admission free counter** (Q34/ADR 0043 §11): init = `PSQSize + ORBSize` = `PSQCredits` (Block §2.2); decremented `nsLsElem` at the vector-store admission edge; +1 per scalar store admission (scalar `nsLsElem = 1`); incremented by the STA-time release (`nsLsElem − psLsElem`, W4) and by drain frees; **never negative** (`psLsElem ≤ nsLsElem` by construction). |
| `state_nsq[tid]` | FF structure (≤ `NSQSize` parked entries) | **the NSQ** (ADR 0043 §6 — this spec is its home, Block §3.6/§4 row 3): parked vector-store uop halves (STA+STD together), FIFO in VSQ order; promotion when `state_psq_credits ≥ head.nsLsElem` (§3.6). Vector-ONLY — scalar stores never enter (they stall their scalar IQ instead). |
| `state_redirect_rob_idx[tid]` | FF rob_idx | **the committed-redirect register** (C-11/F-12/L8): latched at the `ic_squash` edge; the LoadUnit/StoreUnit kill filters read it (§1.2a). **Publisher: the parent, here** — previously unowned. |
| `state_violation_hold[tid]` | FF | sticky violation payload register (ADR 0003) + `kind` + the RAW/RAR **class-pending bits** (§3.5, Q31) |
| `pending_*` | Layer 1 buffers | one per external CalleeIfcCL (insert slots, exec slots, commit, squash, tlbi, resp FIFOs) |

The parent holds **no** LQ/SQ entries, no CAMs, no pointer pairs beyond the NSQ's parked uop halves — those are child state (each child spec §2). **State mutation discipline:** `state_*` mutated only in `@update_ff`; CalleeIfcCL methods buffer into `pending_*`; `@update_once` computes routing + next state and fires CallerIfcCL outputs; no interface calls inside `@update_ff`.

## 3. Functionalities

### 3.1 Dispatch / insert routing (admission = credit edge + NSQ slack — Q34/ADR 0043 §11)

1. `insert_load`/`insert_store` (scalar): reserve ONE VLQ entry / ONE VSQ entry (per-uop ledger; scalar = 1 uop = 1 entry) + StoreSet prediction (W1). A scalar store takes **1 PSQCredit at the admission edge** (scalar `nsLsElem = 1`); counter = 0 stalls the scalar IQ path (the NSQ is vector-only — bounded by the STA release window).
   **1b. VSQ-only placeholders (Q26/ADR 0043 §10):** a FENCE or aq-load anchor takes ONLY a VSQ entry — **no PSQ slot, no free-list credit, never NSQ/ORB**. The parent's insert path routes it as a store insert with the placeholder ctrl bits; the anchor's `rob_idx` rides the entry (an aq-load anchor SHARES the load's rob_idx — C-12; this is what makes `nonSpecInstReady` routing work, §3.3). Placeholders are scalar-only (RVV vector memory carries no aq/rl). rl-stores/aq-AMOs keep REAL PSQ entries (they have bytes).
2. Vector variant (E4a): the payload routes to VectorLSQ which checks the hand-off assertions (Block §3.5(a) #1–#4; hard raise on violation — **the child hard-raise stays as an assert**, Q34) and the parent runs the **admission conjunction** at the same edge:
   - **store uop:** `VSQ-free ∧ (state_psq_credits ≥ nsLsElem ∨ NSQ-slot-free)` — credits are checked per request and **taken at the same edge as admission** (no within-bundle subtraction window; A-6's fix direction subsumed). On credit shortfall the uop's STA/STD halves **park in the NSQ together** (§3.6). **Dispatch's vector-store backpressure = VSQ full OR NSQ full.**
   - **load uop:** VLQ-free ∧ MergeBuffer-slot-free (`mb_free_count` is part of the admission conjunction — Block §3.5(a) #2).
3. Capacity: inserts are admitted only while `state_recovery[tid] is None` AND the admission conjunction (above) holds — `rdy()` reflects it; Dispatch additionally consumes the backward-bus free counts (v1 discipline retained; an over-capacity insert that slipped past the broadcast is a hard raise inside the method — the child's tripwire, Q34).
4. Index return is combinational (a read of the child's allocation head — ADR 0024 D1).

### 3.2 Squash / redirect fan-out (ordered; one `@update_once` pass, children apply at their edge)

| Order | Child | Action |
|---|---|---|
| 1 | VLQ | cancel entries with `alloc_pos > boundary_pos`; **uop-granular cancel** (per-uop marks — ADR 0043 §6a/§8; no ranges exist); enqueue-pointer rollback completes the LQ recovery |
| 2 | VSQ | same uop-granular cancel by position; snapshot-based pointer restore (VSQ §4); placeholder entries cancel like any VSQ entry |
| 3 | PSQ (+ORB) | clear `addrValid/dataValid/hasException` for the cflows of canceled VSQ entries **outside the keep-window**; `canWB` entries are untouched (I4); free-list entries of squashed uops return (credit arithmetic: `state_psq_credits += remaining reserved credits of squashed uops`) |
| 3b | **LoadUnit** | **NEW row (C-11/F-12):** stateless per-pass kill via the redirect register (`state_redirect_rob_idx` — §1.2a/§2); in-flight cflows die via the redirect kill filter |
| 3c | **StoreUnit** | **NEW row (C-11/F-12):** `rsv` clear via the rob_idx boundary (a reservation younger than the flush point clears — StoreUnit §3.4 #3 gains its caller); the `amo_rec`/`vstd` records of squashed uops invalidate |
| 4 | RAR / RAW | free entries whose `robIdx` flushes; the RAW `willRevoke` mask prevents a just-freed entry from firing |
| 5 | LRQ | free flushed `robIdx` entries (in-flight cflows die with cause=killed) |
| 6 | MergeBuffer | release slots of canceled uops (whole-uop) |
| 7 | VectorLSQ | cancel in-flight cflow generation of canceled uops (a stalled generator holds no LRQ entry and blocks no wake producer — I12 no-cycle) |
| 7b | **NSQ** | drop parked entries of squashed VSQ positions (their credits were never taken — a parked uop holds no credit) |
| 8 | StoreSetCL | `squash(squashed_num, tid)` — LFST invalidation (unconditional `clear_lfst`) |

Loads with an issued-but-incomplete LDA get a compensating `fu_real_complete` (v1 rule); early-completed cflows get the entry-deduped compensation (one per early, deduped by the LRQ entry's `early_fired` bit — ADR 0043 §11). `boundary_pos is None` is a hard error (P7). Squash is uop-granular on both queues; `vstart` three-case semantics at Block §0/§6.6 (redirect ⇒ `vstart = 0` by invariant).

### 3.3 Commit routing

`commit_loads` → VLQ `pop_by_retire_pos(tid, retire_pos)` (ADR 0010; **advisory watermark** — the authoritative key is `youngest_seqnum` ≡ youngest `rob_idx`, Q-6; the rob-keyed walk is R1-load's per-uop head walk, Block §6.1 step 6). `commit_stores` → VSQ retire walk (rob-keyed, R1's **executed-gate** per-uop head walk — a VSQ entry retires only when its uop EXECUTED/fault-resolved; for SC/fence placeholders "executed" = `barrier_processed`, SG-5) → PSQ `set_canWB` for the retired uop's cflow link list (the VSQ entry holds the link head — no physical-range arithmetic). `nonSpecInstReady(rob_idx)` routes to the VSQ placeholder entry that carries that `rob_idx` (an aq-load anchor shares the load's rob_idx — C-12): it sets `barrier_processed` (the release — **[g-10:** ADR 0043 names the flag and its six companions but not this setter's exact form; the parent/VSQ own it, this routing is the Block §6.5 reading]) **and, on the SC branch, to PSQ `sc_released` (sole setter, v1 rule) and StoreUnit `sc_eval`** (the reservation verdict → the resolution `write_data(sc_outcome)` — StoreUnit §2 / PSQ §3.2). R1 head-early drain follows per Block §6.4a step 5.

### 3.4 Status aggregation (W17) + the status publication table (Q38 — closes the F-7 residuals)

Every cycle `up_bc_contribute` fills: `bc_free_lq_entries[tid] = state_free_lq[tid]` (VLQ free), `bc_free_sq_entries[tid] = state_free_sq[tid]` (**under credit metering: [g-7]** — the published quantity is not ruled; admission itself is §3.1 #2's credit-edge conjunction, never this count), `bc_iew_has_stores_to_wb` (aggregate of `state_stores_to_wb > 0`). Constraints (v1, retained): `M(s.commit_stores) < U(up_bc_contribute)` and `M(s.store_complete) < U(up_bc_contribute)` — a store committed or acked this cycle is already reflected, so fence.i cannot release before the writeback lands. `update_next_cycle` = PSQ head popped this cycle.

**The parent status publication table** (per tid, Q38/ADR 0043 §11 — the F-7 orphan inputs all have a publisher now; consumers read via §1.2a's mesh):

| Published | Consumer | Meaning |
|---|---|---|
| `st_addr_ready_frontier` | RAW §3.1/§3.2 (registration/release), LRQ `C_RAW` wake, C_ST/C_MA/AMO-DRAIN sites | the oldest VSQ entry (with store bytes) not yet fully address-visible — a **VSQ-id prefix pointer** (I17; all its cflows PSQ-resident or drained) |
| `drain_frontier` | AMO-DRAIN (`C_ST` aq_class), C_SMF wake, `has_stores_to_wb` | the oldest VSQ entry not fully drained (link list empty ∧ ORB-empty) — VSQ-id prefix pointer |
| `visibility_frontier` | load completion gate (I18) | the oldest VSQ entry not PSQ-visible-or-drained + the barrier clause (Block §0 I18) |
| `rob_head` (a rob_idx) | LoadUnit C_SO wake | a strictly-ordered load completes only when it IS the head (v1 `nonSpecInstReady` analog — no new mechanism) |
| `tlb_walk_done` (epoch/event pulse) | LRQ/PSQ/ORB stale entries | re-arms all stale entries' re-translation (Q30's machinery; XS `replay_all` shape — an event pulse, not a level) |
| `mb_free_count` | load admission (§3.1 #2) | MergeBuffer free slots — part of the load admission conjunction |
| ~~`st_data_ready_vec`~~ | — | **RETIRED** (Q38/Q21): its only consumer (the non-strict C_MA single-slot-vector disjunct) is superseded by the per-uop gate — strict and non-strict both wait on the uop-granular `st_addr_ready` frontier; XS's single-slot shortcut dropped for the stricter uniform rule. **No consumer may read it.** |

### 3.5 Violation aggregation (W7–W9) — the class-pending arbiter (Q31/ADR 0043 §11; closes A-21/HD-1)

RAW nuke and RAR flush_after share the sticky `violation_signal` port: **one payload register + RAW/RAR class-pending bits**. Rules:

1. **Detectors never drop their own detections** — the drop moves to the output side (RAW `nuke_out`, RAR `resp.violation` always fire their side).
2. **Same-cycle priority RAW > RAR** — a nuke also kills the RAR window; the loser is held (sticky) and re-asserts next cycle, never dropped.
3. **Same-class retry while that class is pending is dropped only when its window is covered:** RAW — always (the anchor law's inclusive squash covers every younger violation); RAR — only vs an **older-or-equal pending anchor** (a younger RAR retry is held). The v1 "second violation before `violation_ack` is dropped" rule is superseded by this covered-window rule.
4. **StoreSet trains per PRESENTED payload** (Q31 — re-words "exactly once per nuke"): each payload actually presented on `violation_signal` trains once; a covered-and-dropped retry does not double-train; a held RAR loser trains when it is later presented.
5. ADR 0003's frozen sticky+ack port is untouched; nothing is ever silently lost.

### 3.6 The NSQ (vector-only non-scheduling queue — ADR 0043 §6; spec home: this section)

When `state_psq_credits` cannot admit a vector store uop's worst case (`credits < nsLsElem`) and the VSQ entry exists, the uop's **STA+STD halves park together in the NSQ** (`state_nsq[tid]`). Rules:

1. **Vector-only.** Scalar stores that fail the 1-credit reservation stall their (scalar, separate) IQ's dispatch path instead — scalar and vector use different IQs, the two conditions need not share a mechanism. A VLD-side NSQ was considered and **withdrawn** (the LRQ's generation-side backpressure replaces it — I12).
2. **Promotion is in VSQ order** — only when the counter covers the HEAD uop's `nsLsElem` (`state_psq_credits ≥ head.nsLsElem`); STA+STD halves promote together (credits taken at the promotion edge — the admission edge of the promoted uop).
3. **Dispatch's vector-store backpressure = VSQ full OR NSQ full** — the parent's `insert_store` `rdy()` for vector stores reflects both.
4. **Sizing:** `NSQSize` (Block §2.2; value TBD [g-3] — ADR names the structure, not the number).
5. The NSQ holds no address/data — the parked halves are the uop's STA/STD issue records; on promotion the uop issues through W2/W4 like a fresh dispatch (the VSQ entry already exists; no second VSQ allocation).
6. Credits feed the NSQ: R1 head-early per-uop drain frees credits at the head (Block §6.4a step 5) — the liveness mechanism that eventually promotes every parked uop (closes the B-3 deadlock with D-1=B).

## 4. Timing

### 4.1 CL layer mapping

| Concern | Layer/site |
|---|---|
| External CalleeIfcCL intake | Layer 1 buffers |
| Routing, arbitration, fan-out, all CallerIfcCL outputs | `@update_once` (Layers 2–4) |
| State commit (recovery FSM, status latches, sticky violation + class-pending bits, `state_psq_credits`, `state_nsq`, `state_redirect_rob_idx`) | `@update_ff` (Layer 5) |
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
| `test_insert_routing.py` | scalar + VSQ-only-placeholder (no credit taken) + vector insert routing; the admission conjunction (`VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-free)`; load: VLQ ∧ `mb_free_count`); all-or-nothing admission under partial capacity; combinational index return |
| `test_squash_fanout.py` | fan-out order effects: uop-granular cancel; **the LoadUnit/StoreUnit rows** (rsv clear via the rob_idx boundary; kill filters read `state_redirect_rob_idx` — C-11); `canWB` untouched (I4); NSQ parked-entry drop; compensating `fu_real_complete` for issued-incomplete loads |
| `test_recovery_stall.py` | inserts NACK during `LQ_R`/`SQ_R`; re-admitted after exit; deterministic cycle counts (3/4) under det=1 |
| `test_status_aggregation.py` | backward-bus fields vs child state; the two fence.i ordering constraints (`M(commit_stores) < U(bc)`, `M(store_complete) < U(bc)`); **the publication table rows** (three frontiers as VSQ ids, `rob_head`, `tlb_walk_done` pulse re-arms stale re-translation, `mb_free_count`); **`st_data_ready_vec` has zero readers** (retired, Q38) |
| `test_violation_arbitration.py` | RAW > RAR same-cycle; loser re-asserts; **class-pending bits**: same-class retry dropped only when covered (RAW always; RAR only vs older-or-equal pending anchor; a younger RAR retry held); StoreSet trains per PRESENTED payload (counter: a held loser trains exactly once, when presented); `kind` field correct |
| `test_nsq_park_promote.py` | **NEW**: credit shortfall ⇒ park (STA+STD halves together); promotion only in VSQ order when credits cover the HEAD uop's `nsLsElem`; scalar store never parks (scalar IQ stall instead); dispatch backpressure = VSQ-full ∨ NSQ-full; R1 head drain frees credits ⇒ parked uop eventually promotes (the B-3 liveness case) |
| `test_placeholder_routing.py` | **NEW**: FENCE/aq-anchor insert takes ONE VSQ entry, zero credits; `nonSpecInstReady(rob_idx)` routes to the matching placeholder entry (aq-anchor shares the load's rob_idx — C-12) and releases via `barrier_processed`; frontiers hold at `barrier ∧ ¬processed` (I18 barrier clause) |

## 7. v1 Delta

Replaces `LSQParentCL_SubBlock_Spec.md` **wholesale**: v1's LQCore/SQStore/StoreSet wiring, the drain FSM (`ic_drain` already deleted), and the `up_squash_walk` shape are superseded by the W1–W18 wiring table + §1.2a read mesh, the ordered squash fan-out (now incl. LoadUnit/StoreUnit/NSQ rows — C-11), and the recovery FSM. v1's `state_lq`/`state_sq` per-entry bookkeeping moves to VLQ/VSQ; v1's `sq_snap/sq_alloc` snapshot discipline is generalized into the VSQ snapshot queue. **New at Gate 2 (ADR 0043):** the NSQ (§3.6), the PSQ credit counter (§3.1 #2), the status publication table (§3.4 — retires `st_data_ready_vec` and the PSQ-position frontier reads), the class-pending violation arbiter (§3.5 — supersedes the v1 second-violation drop rule), the committed-redirect register as a named parent publication (§1.2a — L8/F-12), VSQ-only placeholder routing (§3.1 #1b — supersedes the parent-side ADR 0041 `reqNum=1` shape), and R1's executed-gate commit routing (§3.3). The external surface is unchanged except Block §3 E-fields.

## 8. Open Items

- **[g-7]** What `bc_free_sq_entries` publishes under credit metering (VSQ-free? credits? largest-admissible?) — ADR 0043 §11 silent; the admission conjunction itself is fully ruled (§3.1 #2).
- **[g-3]** `NSQSize` numeric value (parity + scaled) — ADR names the structure, no number.
- **[g-10]** The exact `barrier_processed` setter form on the `nonSpecInstReady` route (this spec states the routing per Block §6.5; the VSQ spec owns the ctrl-bit discipline).
- **[g-5]** Cflow beat payload width on `StoreToDCacheReq` (Block §2.1 flag — the parent owns the port; resolution is set-wide).

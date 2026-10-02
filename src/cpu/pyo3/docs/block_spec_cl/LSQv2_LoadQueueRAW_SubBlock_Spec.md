# LSQv2_LoadQueueRAW (RAW) — nuke from the violating load — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3.1 (`violation_signal` port), §5 (memoryType slices)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W3/W4/W7/W9/W13/W14
> **Support library:** [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md) (FreeList **prealloc**, 24-bit RAW key, mask CAM, `num_w_delay=2`, `violation_match` with `whole_line`)
> **Behavioral reference:** XS `LoadQueueRAW.scala` (XS spec §7.3)
> **gem5 reference:** none (gem5 relies on a full LQ scan at store issue — the registration-based structure is XiangShan's)
> **Implementation:** `pymtl3/o3/lsq_v2/load_queue_raw_cl.py`
> **ADRs carried:** ADR 0042 (anchor law: `rob_idx`+`sre_id` payload, cyclic half-range age comparison), ADR 0024 (MDP train interface)

RAW catches the classic store→load violation: a **younger** load executed early and read the **old** value; an **older** store's address arrives later and reveals the overlap. The repair is the *nuke*: squash from the **violating load itself (inclusive)** — `kind='raw_nuke'`, I14 — refetching the load so it re-reads after the store. Unlike v1 (which scans the entire LQ at every store translation), v2 **registers only loads at risk** — those that executed while an older store was still un-translated — so the store-side query is a CAM match over a small table, not a full-queue walk. One sentence: **register loads that ran ahead of an older un-translated store; when a store's address lands, CAM-match the youngest-generation table and nuke from the oldest violating load.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **D2-R2:** registration-based RAW (approved) — this block *is* that decision.
- **I13/I14:** the nuke payload anchors the violating load by `rob_idx` + `sre_id` (ADR 0042); the flavor is `raw_nuke` — squash **from the named load inclusive** (RAR's `rar_flush_after` preserves its anchor; the `kind` field distinguishes them on the shared `violation_signal` port, Block §3.2).
- **V13 / I2:** `RAWSize = 56` parity / 12 scaled (Block §2.2/§2.4); no local constants.
- **LQSupport:** FreeList **prealloc mode** (registered full/empty judgment — one cycle conservative, LQSupport §1.1), the 24-bit RAW key `paddr[27:4]` (LQSupport §3.2), `LqMaskModule` overlap, `violation_match` with the `whole_line` option (LQSupport §3.3), `num_w_delay = 2` (LQSupport §3.4 — **matched** to the store-side pipeline, §4).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1; deterministic oldest-wins scan.
- **Parent W4:** STA s1 address writeback drives the store-side query; W7: the parent fires `violation_signal` and StoreSet trains **once per violation**; W9: same-cycle RAW > RAR, loser sticky.
- **Parent W13 (order 4):** squash frees flushed `rob_idx` entries.
- **ADR 0018:** store-as-CBO — a CBO store matches at **line granularity** (`whole_line=True` in `violation_match`).

## 1. Interfaces

Widths: `RawIdxW = ceil(log2(RAWSize))`; RAW key 24 bit (LQSupport §3.2); `rob_idx` per core width with cyclic half-range comparison (ADR 0042 discipline).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `register` | LoadUnit s2 (W3) | `(tid, reqs: [(slot, lq_idx, sq_snap, rob_idx, sre_id, pc, paddr, byte_mask, is_cbo_line?)] ≤ LoadPorts)` | 1 call | Registration of at-risk loads (§3.1). `sq_snap` = the SQ allocation frontier at the load's dispatch (v1 ADR-0042 concept, retained as the registration/release key). Combinational per-req Nack (FreeList prealloc judgment) → the load goes to LRQ with `C_RAW`. |
| `store_addr_writeback` | StoreUnit STA s1 (W4) | `(tid, stores: [(rob_idx, sq_alloc, paddr, byte_mask, whole_line, tlb_miss)] ≤ storeAddrPorts)` | 1 call | The store-side CAM query driver (§3.3). `tlb_miss=True` stores carry an untrustworthy address — they latch but their detection output is suppressed (§3.3 #4). |
| `revoke` | LoadUnit s3 (W3 return path) | `(tid, entry_ids ≤ LoadPorts)` | 1 call | Free entries whose registration was unnecessary (the load replays with a different cause / raised an exception). |
| `squash_cancel` | Squash fan-out (W13, order 4) | `(tid, flushed_rob_idx_set)` | 1 call | Free flushed entries. |

### 1.2 Outputs (registered; parent W7 consumes)

| Output | Payload | Per-cycle bound | Semantics |
|---|---|---|---|
| `nuke_out` | `(valid, load_rob_idx, load_sre_id, load_pc, store_rob_idx, store_pc)` | ≤ 1/cycle | The oldest violating load of the merged STA ports (§3.3 #5). The parent fires `violation_signal(kind='raw_nuke', payload=rob_idx+sre_id per I13)` and routes `(store_pc, load_pc)` to StoreSet `violation` training — **exactly once per fired nuke** (W7). The redirect target = the **load's own PC** (from the entry), squash from the load **inclusive** (I14). |

### 1.3 Combinational reads

| Read | Consumer | Value |
|---|---|---|
| `raw_full` | LoadUnit s2 (Nack → `C_RAW`), status (W17) | FreeList `empty` (prealloc: registered judgment, one cycle conservative). |
| `free_count` | status | FreeList free count. |
| `st_addr_ready_ptr` | **input** from PSQ (read, not owned) | The store address-ready frontier — drives registration (§3.1) and release (§3.2). |

**Latency rationale:** `register`'s Nack must be combinational at s2 (the load must land in LRQ this pass, not the next); `store_addr_writeback` latches into the detection pipeline (P0) whose output fires 3 cycles later (XS `TotalSelectCycles` parity, §4); `nuke_out` is registered so the parent's violation arbitration (W9) sees stable inputs.

## 2. Internal State

Per-thread: `state_raw[tid] = { entries, free_list, nuke_pipe }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | register sets; release/squash/revoke clears | Entry occupied. |
| `entries[i].rob_idx` | — | register (only) | Age key (`is_after(entry.rob, store.rob)` = the load is younger than the store — cyclic half-range compare, ADR 0042). |
| `entries[i].lq_idx` / `sq_snap` | — | register (only) | VLQ position (debug) / the release key: the SQ frontier at the load's dispatch. |
| `entries[i].sre_id`, `pc` | — | register (only) | The anchor-law payload and the nuke redirect target (the load's own PC — the entry carries them because **the violating load is passive**: it already completed; nobody else holds its uop). |
| `entries[i].datavalid` | `False` | register (only — set **True**, optimistic) | XS-correspondence match gate (§3.3 P0). v2 registers at s2, before the pass's data outcome is knowable, so the bit is born True; the **revoke protocol** (§3.2 #3) is the operative withdrawal — soundness: §3.1 #3. |
| CAM paddr key / mask | — | register (only), `num_w_delay = 2` | 24-bit key + byte mask in the LqPAddrModule/LqMaskModule instances; written at edge N, match-visible from N+2. |
| `free_list` | full | LQSupport §1.1 (**prealloc**) | Slot allocator; registered judgment. |
| `nuke_pipe.p0/p1/p2` | invalid | the detection pipeline (§3.3) | Latched store key + need-check mask (p0), match+select result (p1), output register (p2→fire). |

**Mutation discipline:** every entry field is write-once-per-occupancy at registration; freeing never writes keys (stale until reuse); the pipeline registers are written only by the pipeline.

## 3. Functionalities

### 3.1 Registration (Load s2)

1. **Condition (XS verbatim, v2 keys):** `need_enqueue = req.valid ∧ is_before(st_addr_ready_ptr, req.sq_snap) ∧ ¬same-cycle-cancel` — register **only while an older store's address is still un-ready** (the frontier hasn't reached the position the SQ had reached at this load's dispatch). If every older store is already translated, no future store writeback can violate this load — nothing to register.
2. **What is stored:** the full §2 field set — the load's identity for the nuke (rob_idx, sre_id, pc), its CAM keys (paddr 24-bit, mask), and `datavalid = True` (optimistic — at s2 the pass's data outcome is not yet knowable; withdrawal is the revoke protocol, #3).
3. **Why optimistic-`datavalid` is sound (normative note):** registration must happen at s2 — one cycle before the earliest store writeback it can be required to catch (the matched-delay pair, §4) — when the pass's data outcome is not yet knowable, so the bit cannot snapshot "this pass produced a readable value" (XS registers at s3 and can). v2 instead **withdraws** the registration of every non-productive pass: a pass ending in replay or fault revokes at its s3 (§3.2 #3), and the `willRevoke` same-cycle mask (§3.3 P0) plus free-on-revoke guarantee such an entry never reaches a matching P0. A pass that **parks** (LoadUnit §3.5) keeps its entry and *can* be nuked — required, not benign: its s2 forward result is stale once an older store lands during the park, and the nuke is what re-executes it. Observable equivalence with XS's "`datavalid=False` never fires" rule is preserved: a load that never produced data never fires a nuke.
4. **Nack:** `need_enqueue ∧ free_list.empty` (prealloc registered judgment) → per-req Nack; the LoadUnit sends the load to LRQ with cause **`C_RAW`**, wake condition `¬raw_full ∨ is_not_before(st_addr_ready_ptr, uop.sq_snap)` (space appeared, or the last blocking store became addr-ready — in which case re-execution won't register at all, §3.1 #1).

### 3.2 Entry release

An entry frees when any holds (slot returns at the next edge, FL-2):

1. **All older stores translated:** `is_not_before(st_addr_ready_ptr, entries[i].sq_snap)` — the registration's reason is gone; no future store writeback can concern it. *Timing note (normative):* the frontier read here is the **committed** one — the store whose writeback is *this cycle* advancing the frontier is **not** yet in it, so the last-blocking-store's own query (§3.3, latched this cycle against the still-allocated entry) completes before the free lands. This alignment is the correctness keystone of the release-vs-detection race and is pinned by test.
2. **Squash:** flushed `rob_idx` (W13 order 4).
3. **Revoke:** the LoadUnit s3 named the entry (replay with another cause / exception — the registration was premature).

### 3.3 Store-side violation detection (STA s1 writeback drives; 3-stage pipeline)

For each store S in the `store_addr_writeback` payload (per STA port; `storeAddrPorts` ports merge):

1. **P0 (latch, cycle N):** `need_check[i] = allocated[i] ∧ is_after(entries[i].rob_idx, S.rob_idx) ∧ datavalid[i] ∧ ¬flushed[i] ∧ ¬revoking_this_cycle[i]` — the **willRevoke mask**: an entry being revoked this same cycle is excluded (its registration is being declared void; XS's transient `willRevoke` wire, same-cycle only). Latch `need_check`, S's key/mask/`whole_line`/`tlb_miss` into `nuke_pipe.p0`.
2. **P1 (match + oldest-select, cycle N+1):** `match[i] = need_check[i] ∧ violation_match(S.key, cam[i], S.whole_line) ∧ mask_overlap(S.mask, mask_cam[i])` (LQSupport §3.3/§1.3 — exact 24-bit key equality, or line-granularity for `whole_line` CBO stores per ADR 0018; byte overlap `(q & e) != 0`). Among matches select the **oldest** load (smallest `rob_idx` in cyclic half-range order — an oldest-wins single-pass scan; XS's `RollbackGroupSize=8` age matrix is a hardware artifact, §5). Oldest, **not** youngest: the oldest violator's nuke window covers every younger violator too — one nuke repairs all same-cycle detections.
3. **P2 (output register, cycle N+2):** the selected result + `S.tlb_miss` gate.
4. **P3 (fire, cycle N+3):** `nuke_out.valid = detected ∧ ¬S.tlb_miss` — a **TLB-missing store's address is untrustworthy** (a page-crossing mis-translate could alias); detection from it is suppressed entirely (XS `DelayN(storeIn.valid ∧ ¬store.tlbMiss, 3)` — the suppression is total, not a retry).
5. **Two-port merge (same cycle):** both STA ports' P3 results merge oldest-wins; the loser is **dropped, not held** — the winner's nuke window (squash from an older load) provably covers the loser's violating load (both loads are younger than the winning store... both windows intersect at the younger load; the older nuke kills it). Exactly one `nuke_out` per cycle.

### 3.4 Nuke payload and MDP training (W7)

`nuke_out` carries `(load_rob_idx, load_sre_id, load_pc, store_rob_idx, store_pc)`. The parent: (a) fires `violation_signal(kind='raw_nuke', payload={rob_idx, sre_id})` — I13 anchor law, squash **from the load inclusive**, target = the load's own PC; (b) calls StoreSet `violation(store_pc, load_pc)` — **once per fired nuke** (the merge of #5 already collapsed same-cycle detections to one). Same-cycle RAW+RAR at the parent: RAW wins (W9), the RAR loser is sticky and re-asserts.

## 4. Timing

| Operation | Latency |
|---|---|
| `register` (N) → entry match-visible | N+2 (`num_w_delay = 2`) |
| `store_addr_writeback` (N) → `nuke_out.valid` | N+3 (P0 latch → P1 match+select → P2 register → P3 fire) |
| entry free (any source) → slot re-allocatable | next edge (FL-2) |
| Nack (`register`) | combinational, same cycle |

**The matched-delay argument (normative — why `num_w_delay=2` and the 3-stage pipeline are a pair):** a load registering at N and the store that un-blocks it writing back at N+1: the store's P0 latch (N+1) sees the entry allocated (its release reads the committed frontier, which still lacks this store — §3.2 #1), P1 match (N+2) reads the CAM — **exactly** the cycle the 2-delayed write becomes visible. Shorten either delay alone and the last-blocking-store case misses; lengthen either and only timing (not correctness) changes. Both constants are therefore normative together.

**Intra-pass order (`@update_once`, det=1):** (1) `pending_squash_cancel`; (2) `store_addr_writeback` → P0 latch computation (need_check over committed entries, willRevoke mask over this pass's revokes); (3) `register` (FreeList prealloc judgment on committed state); (4) releases (committed frontier) + revokes; (5) P1 of the previous cycle's latch, P2/P3 advancement; (6) `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **Single-pass oldest-wins scan** replaces XS's `RollbackGroupSize=8` recursive age matrix (`TotalSelectCycles = ceil(log2(RAWSize)/log2(8)) + 1`): the CL model computes the selection in one pass at P1 and keeps the **observable** +3-cycle output timing. No `RollbackGroupSize` constant exists in v2.
- **Index-based `revoke`** (response/registration-carried ids) replaces XS's per-pipeline age-windowed revoke — same freed set.
- **Two-port merge = oldest-wins scan** replaces XS `Redirect.selectOldestRedirect` plumbing — same one-per-cycle output, same drop-the-loser semantics.
- **No load-side rollback query**: XS also broadcasts `staNukeQueryReq` into the load pipelines to catch same-cycle in-flight loads (XS §9.5 second half). v2 does not model this: the in-flight-load case is covered by the load's own s2 registration on its **re-execution** after the nuke flushes it (the nuke kills the younger in-flight load anyway — it never completes with stale data; if it already completed, it is registered and the CAM catches it). Not modelled = no behavioral gap, one less same-cycle broadcast.
- **`num_w_delay = 2` is modeled** (not simplified away) because it is behavior-load-bearing (§4).
- Out of scope: the squash machinery (IEW), StoreSet internals (StoreSetCL spec), LRQ wake scheduling (LRQ spec), RAR (its own spec).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LoadQueueRAW/`

| File | Obligation |
|---|---|
| `test_registration_condition.py` | Frontier before/after `sq_snap`; same-cycle-cancel suppressed; Nack when prealloc-`empty` → `C_RAW` in LRQ; no FreeList consumption on Nack. |
| `test_release_and_race.py` | Release when frontier crosses `sq_snap`; **the last-blocking-store case**: store writeback at N, entry release evaluated against the committed frontier → the P1 match at N+2 still fires the nuke (the keystone alignment, §3.2 #1/§4). |
| `test_detection_pipeline.py` | Register at N, store writeback at N+1 → nuke fires at N+4... (N+1)+3 = N+4 observable `violation_signal`; the matched-delay boundary: writeback at N (same cycle as register) → **no** detection (entry not yet visible) — accepted window, asserted. |
| `test_oldest_wins.py` | Two registered candidates both matching → the smaller cyclic `rob_idx` wins, one nuke, payload names the oldest; two same-cycle STA ports with detections → merge oldest-wins, loser dropped, its load covered by the winner's window (assert via downstream re-execution). |
| `test_tlb_miss_suppression.py` | `tlb_miss=True` store writeback → no nuke ever fires for it (total suppression); the same store re-executed with a good translation fires normally. |
| `test_datavalid_gate.py` | Data-less outcomes never nuke: a replaying/faulting pass revokes at s3 and its entry never reaches P0 (the willRevoke same-cycle case included); a **parked** pass keeps its entry and a landing store nukes it (§3.1 #3); the replay→re-register→match sequence (data on the second pass) works. |
| `test_nuke_payload_and_mdp.py` | Payload = the entry's rob_idx+sre_id+pc (I13); StoreSet `violation(store_pc, load_pc)` fires exactly once per nuke (counter); `kind='raw_nuke'` on the shared port; same-cycle RAW+RAR → RAW wins, RAR sticky-reasserts (with the parent). |
| `test_squash_and_revoke.py` | W13 order-4 frees; revoke frees exactly the named entries; willRevoke masks a same-cycle revoke from P0; no state corruption across recovery. |
| `test_cbo_line_match.py` | `whole_line=True` (store-as-CBO, ADR 0018) matches any offset within the line; ordinary stores exact-match. |

## 7. v1 Delta (what this retires)

- **Replaces `violation_check` in `LQCoreCL_SubBlock_Spec.md` §3.3 and the SQStoreCL-side trigger:** v1 scanned the **full per-thread LQ range** at every store translation (guarded walks, snapshot compares). v2 registers only at-risk loads (the `older_stores_scanned`-equivalent window) and the store-side query is a CAM match over `RAWSize` entries.
- **Retires the v1 load-side selector machinery:** `older_stores_scanned` (materialised bit), `sq_snap` as the *scan* age-key, and the two-sided distance-bound assert (ADR 0042 Design B) — the *concept* `sq_snap` survives as the RAW registration/release key (§1.1), and the cyclic half-range age discipline survives in `is_after`/oldest-select.
- **Timing divergence (recorded):** v1's violation fired same-cycle (combinational scan at store translate, sticky state); v2's nuke fires +3 cycles (XS pipeline parity). On violation-heavy workloads v2 lets ~3 extra cycles of younger instructions execute before the squash — same architectural outcome, different squash counts. The StoreSet acceptance target (violations → near 0) makes this rare in steady state.
- **Retires v1's `possible_load_violation` load-entry state** — the violation state lives in the RAW pipeline + the parent's sticky `violation_signal` register, not in load entries.
- **New:** per-violation MDP training coupling (W7) is explicit here (v1 trained from its scan site; same effect, new plumbing).

## 8. Open Items

None.

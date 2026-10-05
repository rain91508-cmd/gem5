# LSQv2_LoadQueueRAW (RAW) — nuke from the violating load — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §3.1 (`violation_signal` port), §5 (memoryType slices)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W3/W4/W7/W9/W13/W14
> **Support library:** [LSQv2_LQSupport_SubBlock_Spec.md](LSQv2_LQSupport_SubBlock_Spec.md) (FreeList **prealloc**, 24-bit RAW key, mask CAM, `num_w_delay=2`, `violation_match` with `whole_line`)
> **Behavioral reference:** XS `LoadQueueRAW.scala` (XS spec §7.3)
> **gem5 reference:** none (gem5 relies on a full LQ scan at store issue — the registration-based structure is XiangShan's)
> **Implementation:** `pymtl3/o3/lsq_v2/load_queue_raw_cl.py`
> **ADRs carried:** ADR 0042 (anchor law: `rob_idx`+`sre_id` payload, cyclic half-range age comparison), ADR 0024 (MDP train interface), [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §4 (RAW at cflow granularity — one payload slot per cflow, line-granular, conservative XS §7.3 parity; the intra-uop match guard at the query AND registration eligibility; VSQ-id frontiers)

RAW catches the classic store→load violation: a **younger** load executed early and read the **old** value; an **older** store's address arrives later and reveals the overlap. The repair is the *nuke*: squash from the **violating load itself (inclusive)** — `kind='raw_nuke'`, I14 — refetching the load so it re-reads after the store. Unlike v1 (which scans the entire LQ at every store translation), v2 **registers only load cflows at risk** — those that executed while an older store was still un-translated — so the store-side query is a CAM match over a small table, not a full-queue walk. **Per cflow (ADR 0043 §4):** the query and registration are cflow-granular — one payload slot per load cflow, keyed at LINE granularity (a cflow is a line access; conservative false positives accepted, XS §7.3 parity — this collapses the per-fragment payload slots of F-59/F-60). One sentence: **register load cflows that ran ahead of an older un-translated store; when a store cflow's address lands, CAM-match the youngest-generation table and nuke from the oldest violating load.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **D2-R2:** registration-based RAW (approved) — this block *is* that decision.
- **ADR 0043 §4 (cflow granularity):** RAW queries and registrations are **per cflow** — one payload slot per load cflow, **line-granular** keys (conservative, XS §7.3 parity); the per-fragment payload slots of F-59/F-60 are **superseded** (collapsed into the cflow slot). A load cflow's key is its line; a store cflow's key is its line + byte-present bitmap (the uniform forwarding key's space, Block §0).
- **ADR 0043 §4 (intra-uop match guard, I16):** the RAW query AND the registration eligibility require line match ∧ bitmap overlap ∧ **different VSQ uop** — same-uop cflow pairs never match (replaces v1's AMO self-skip and the `d_sq==0` exclusion). NOT a load self-skip: two uops of one instruction are different VSQ entries, so cross-uop ordering within an instruction stays enforced.
- **ADR 0043 §10 (VSQ-id frontiers, I17):** `sq_snap` is a **VSQ id** (the SQ allocation frontier at the load's dispatch — VSQ ids have no `reqNum` skew, A-4 dissolves); the release test is `is_not_before(st_addr_ready_frontier, sq_snap)` over VSQ ids; the frontier is published by the **parent** (LSQParentCL §3.4 publication table — never a PSQ-position pointer: physical slot order is not program order under the free list).
- **I13/I14:** the nuke payload anchors the violating load by `rob_idx` + `sre_id` (ADR 0042); the flavor is `raw_nuke` — squash **from the named load inclusive** (RAR's `rar_flush_after` preserves its anchor; the `kind` field distinguishes them on the shared `violation_signal` port, Block §3.2).
- **ADR 0043 §11 (throughput knob):** `RAWSize` is a throughput knob (occupancy ≤ `LRQSize` by construction; hard floor ≥ 2 — Block §2.6), NOT a correctness bound; Nack replay is the liveness backstop.
- **V13 / I2:** `RAWSize = 56` parity / 12 scaled (Block §2.2/§2.4); no local constants.
- **LQSupport:** FreeList **prealloc mode** (registered full/empty judgment — one cycle conservative, LQSupport §1.1), the 24-bit RAW key `paddr[27:4]` (LQSupport §3.2), `LqMaskModule` overlap, `violation_match` with the `whole_line` option (LQSupport §3.3), `num_w_delay = 2` (LQSupport §3.4 — **matched** to the store-side pipeline, §4).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1; deterministic oldest-wins scan.
- **Parent W4:** STA s1 / Vector-STA address writeback drives the store-side query (per store **cflow**); W7: the parent's class-pending arbiter presents the payload and StoreSet trains **per PRESENTED payload** (Q31 — LSQParentCL §3.5); W9: same-cycle RAW > RAR, loser sticky.
- **Parent W13 (order 4):** squash frees flushed `rob_idx` entries.
- **ADR 0018:** store-as-CBO — a CBO store cflow matches at **line granularity** (`whole_line=True` in `violation_match`; ADR 0043 §11 keeps addressed CBOs as real PSQ entries with whole-line bitmaps).

## 1. Interfaces

Widths: `RawIdxW = ceil(log2(RAWSize))`; RAW key 24 bit (LQSupport §3.2); `rob_idx` per core width with cyclic half-range comparison (ADR 0042 discipline).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Per-cycle bound | Semantics |
|---|---|---|---|---|
| `register` | LoadUnit s2 (W3) | `(tid, reqs: [(slot, lq_idx, lrq_idx, sq_snap, rob_idx, vsq_ref, sre_id, pc, paddr(line), byte_present, is_cbo_line?)] ≤ LoadPorts)` | 1 call | Registration of at-risk load **cflows** (§3.1) — ONE req per cflow (scalar = 1). `sq_snap` = the SQ allocation frontier at the load's dispatch — **a VSQ id** (I17); `vsq_ref` = the cflow's own uop's VSQ id when the load is an AMO/SC LQ half (the intra-uop guard's pairing input; None for ordinary loads — the guard's `different VSQ uop` test covers the general case). `lrq_idx` names the housing LRQ entry. Combinational per-req Nack (FreeList prealloc judgment) → the cflow goes to LRQ replay with `C_RAW`. |
| `store_addr_writeback` | StoreUnit STA s1 / Vector-STA (W4) | `(tid, stores: [(rob_idx, vsq_id, sq_alloc, paddr(line), byte_present, whole_line, tlb_miss)] ≤ storeAddrPorts)` | 1 call | The store-side CAM query driver (§3.3) — ONE payload slot per store **cflow** (line-granular; F-59/F-60's per-fragment slots are superseded). `tlb_miss=True` stores carry an untrustworthy address — they latch but their detection output is suppressed (§3.3 #4). |
| `revoke` | LoadUnit s3 (W3 return path) | `(tid, entry_ids ≤ LoadPorts)` | 1 call | Free entries whose registration was unnecessary (the load replays with a different cause / raised an exception). |
| `squash_cancel` | Squash fan-out (W13, order 4) | `(tid, flushed_rob_idx_set)` | 1 call | Free flushed entries. |

### 1.2 Outputs (registered; parent W7 consumes)

| Output | Payload | Per-cycle bound | Semantics |
|---|---|---|---|
| `nuke_out` | `(valid, load_rob_idx, load_sre_id, load_pc, store_rob_idx, store_pc)` | ≤ 1/cycle | The oldest violating load of the merged STA ports (§3.3 #5). The parent fires `violation_signal(kind='raw_nuke', payload=rob_idx+sre_id per I13)` and routes `(store_pc, load_pc)` to StoreSet `violation` training — **exactly once per fired nuke** (W7). The redirect target = the **load's own PC** (from the entry), squash from the load **inclusive** (I14). |

### 1.3 Combinational reads

| Read | Consumer | Value |
|---|---|---|
| `raw_full` | LoadUnit s2 (Nack → `C_RAW`), status (W17) | FreeList `empty` (prealloc: registered judgment, one cycle conservative). **Throughput knob** (ADR 0043 §11): occupancy ≤ `LRQSize` by construction; hard floor ≥ 2; Nack replay is the liveness backstop. |
| `free_count` | status | FreeList free count. |
| `st_addr_ready_frontier` | **input** from the **parent publication table** (read, not owned — LSQParentCL §3.4; a VSQ id, I17) | The store address-ready frontier — drives registration (§3.1) and release (§3.2); the release test is `is_not_before(st_addr_ready_frontier, sq_snap)` over VSQ ids. |

**Latency rationale:** `register`'s Nack must be combinational at s2 (the load must land in LRQ this pass, not the next); `store_addr_writeback` latches into the detection pipeline (P0) whose output fires 3 cycles later (XS `TotalSelectCycles` parity, §4); `nuke_out` is registered so the parent's violation arbitration (W9) sees stable inputs.

## 2. Internal State

Per-thread: `state_raw[tid] = { entries, free_list, nuke_pipe }`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `entries[i].allocated` | `False` | register sets; release/squash/revoke clears | Entry occupied. |
| `entries[i].rob_idx` | — | register (only) | Age key (`is_after(entry.rob, store.rob)` = the load is younger than the store — cyclic half-range compare, ADR 0042). |
| `entries[i].lq_idx` / `sq_snap` / `lrq_idx` | — | register (only) | VLQ position (debug) / the release key: **a VSQ id** — the SQ frontier at the load's dispatch (I17) / the housing LRQ entry (the registration rides it, ADR 0043 §6a). |
| `entries[i].vsq_ref` | — | register (only) | The load cflow's own uop's VSQ id when it is an AMO/SC LQ half (None otherwise) — the **intra-uop guard** input (§3.3 P1): the guard's `different VSQ uop` test; replaces v1's AMO self-skip and the `d_sq==0` exclusion (I16). |
| `entries[i].sre_id`, `pc` | — | register (only) | The anchor-law payload and the nuke redirect target (the load's own PC — the entry carries them because **the violating load is passive**: it already completed; nobody else holds its uop). |
| `entries[i].datavalid` | `False` | register (only — set **True**, optimistic) | XS-correspondence match gate (§3.3 P0). v2 registers at s2, before the pass's data outcome is knowable, so the bit is born True; the **revoke protocol** (§3.2 #3) is the operative withdrawal — soundness: §3.1 #3. |
| CAM paddr key / mask | — | register (only), `num_w_delay = 2` | **Line-granular** key (the cflow's line; conservative, XS §7.3 parity — ADR 0043 §4) + byte-present bitmap in the LqPAddrModule/LqMaskModule instances; written at edge N, match-visible from N+2. |
| `free_list` | full | LQSupport §1.1 (**prealloc**) | Slot allocator; registered judgment. |
| `nuke_pipe.p0/p1/p2` | invalid | the detection pipeline (§3.3) | Latched store key + need-check mask (p0), match+select result (p1), output register (p2→fire). |

**Mutation discipline:** every entry field is write-once-per-occupancy at registration; freeing never writes keys (stale until reuse); the pipeline registers are written only by the pipeline.

## 3. Functionalities

### 3.1 Registration (Load s2, per cflow)

1. **Condition (XS verbatim, v2 keys):** `need_enqueue = req.valid ∧ is_before(st_addr_ready_frontier, req.sq_snap) ∧ ¬same-cycle-cancel` — register **only while an older store's address is still un-ready** (the VSQ-id frontier hasn't reached the position the SQ had reached at this load's dispatch — `is_before` over VSQ ids, I17). If every older store is already translated, no future store writeback can violate this cflow — nothing to register. **Per cflow (ADR 0043 §4):** each load cflow of the pass registers its OWN entry (a vector uop with N cflows makes up to N registrations, one per LRQ entry); scalar = 1 cflow = 1 registration. **Registration eligibility carries the intra-uop guard (I16):** a cflow whose own uop's VSQ id equals an older-store candidate's VSQ id is not an at-risk pair — the guard is stated once at the match site (§3.3 P1) and the eligibility form is the same test (`different VSQ uop`).
2. **What is stored:** the full §2 field set — the load cflow's identity for the nuke (rob_idx, sre_id, pc), its CAM keys (line key + byte-present bitmap, line-granular), `vsq_ref` (the guard input), and `datavalid = True` (optimistic — at s2 the pass's data outcome is not yet knowable; withdrawal is the revoke protocol, #3).
3. **Why optimistic-`datavalid` is sound (normative note):** registration must happen at s2 — one cycle before the earliest store writeback it can be required to catch (the matched-delay pair, §4) — when the pass's data outcome is not yet knowable, so the bit cannot snapshot "this pass produced a readable value" (XS registers at s3 and can). v2 instead **withdraws** the registration of every non-productive pass: a pass ending in replay or fault revokes at its s3 (§3.2 #3), and the `willRevoke` same-cycle mask (§3.3 P0) plus free-on-revoke guarantee such an entry never reaches a matching P0. A pass that **parks** (LoadUnit §3.5) keeps its entry and *can* be nuked — required, not benign: its s2 forward result is stale once an older store lands during the park, and the nuke is what re-executes it. Observable equivalence with XS's "`datavalid=False` never fires" rule is preserved: a load that never produced data never fires a nuke.
4. **Nack:** `need_enqueue ∧ free_list.empty` (prealloc registered judgment) → per-req Nack; the LoadUnit sends the cflow to LRQ replay with cause **`C_RAW`**, wake condition `¬raw_full ∨ is_not_before(st_addr_ready_frontier, uop.sq_snap)` (space appeared, or the last blocking store became addr-ready — in which case re-execution won't register at all, §3.1 #1).

### 3.2 Entry release

An entry frees when any holds (slot returns at the next edge, FL-2):

1. **All older stores translated:** `is_not_before(st_addr_ready_frontier, entries[i].sq_snap)` — **over VSQ ids** (I17; the frontier is the parent publication table's, never a PSQ-position pointer). The registration's reason is gone; no future store writeback can concern it. *Timing note (normative):* the frontier read here is the **committed** one — the store whose writeback is *this cycle* advancing the frontier is **not** yet in it, so the last-blocking-store's own query (§3.3, latched this cycle against the still-allocated entry) completes before the free lands. This alignment is the correctness keystone of the release-vs-detection race and is pinned by test.
2. **Squash:** flushed `rob_idx` (W13 order 4).
3. **Revoke:** the LoadUnit s3 named the entry (replay with another cause / exception — the registration was premature).

### 3.3 Store-side violation detection (STA s1 writeback drives; 3-stage pipeline)

For each store S in the `store_addr_writeback` payload (per STA port; `storeAddrPorts` ports merge):

1. **P0 (latch, cycle N):** `need_check[i] = allocated[i] ∧ is_after(entries[i].rob_idx, S.rob_idx) ∧ datavalid[i] ∧ ¬flushed[i] ∧ ¬revoking_this_cycle[i]` — the **willRevoke mask**: an entry being revoked this same cycle is excluded (its registration is being declared void; XS's transient `willRevoke` wire, same-cycle only). Latch `need_check`, S's key/mask/`whole_line`/`tlb_miss` into `nuke_pipe.p0`.
2. **P1 (match + oldest-select, cycle N+1):** `match[i] = need_check[i] ∧ violation_match(S.key, cam[i], S.whole_line) ∧ mask_overlap(S.byte_present, mask_cam[i])` (LQSupport §3.3/§1.3 — line-granular key equality, or line-granularity for `whole_line` CBO store cflows per ADR 0018/ADR 0043 §11; byte overlap `(q & e) != 0`). **Intra-uop match guard (I16 — normative):** `match[i]` additionally requires `entries[i].vsq_ref ≠ S.vsq_id` (the load cflow's own uop vs. the store cflow's uop — **different VSQ uop**; line match ∧ bitmap overlap ∧ different VSQ uop is the one uniform rule, at the query AND at registration eligibility §3.1 #1). Same-uop cflow pairs NEVER match — this replaces v1's AMO self-skip and the `d_sq==0` exclusion (A-17's belt-and-braces is subsumed; the guard is NOT a load self-skip: two uops of one instruction are different VSQ entries, so cross-uop ordering within an instruction stays enforced). Among matches select the **oldest** load (smallest `rob_idx` in cyclic half-range order — an oldest-wins single-pass scan; XS's `RollbackGroupSize=8` age matrix is a hardware artifact, §5). Oldest, **not** youngest: the oldest violator's nuke window covers every younger violator too — one nuke repairs all same-cycle detections.
3. **P2 (output register, cycle N+2):** the selected result + `S.tlb_miss` gate.
4. **P3 (fire, cycle N+3):** `nuke_out.valid = detected ∧ ¬S.tlb_miss` — a **TLB-missing store's address is untrustworthy** (a page-crossing mis-translate could alias); detection from it is suppressed entirely (XS `DelayN(storeIn.valid ∧ ¬store.tlbMiss, 3)` — the suppression is total, not a retry).
5. **Two-port merge (same cycle):** both STA ports' P3 results merge oldest-wins; the loser is **dropped, not held** — the winner's nuke window (squash from an older load) provably covers the loser's violating load (both loads are younger than the winning store... both windows intersect at the younger load; the older nuke kills it). Exactly one `nuke_out` per cycle.

### 3.4 Nuke payload and MDP training (W7)

`nuke_out` carries `(load_rob_idx, load_sre_id, load_pc, store_rob_idx, store_pc)`. The parent's class-pending arbiter (LSQParentCL §3.5, Q31): (a) presents `violation_signal(kind='raw_nuke', payload={rob_idx, sre_id})` — I13 anchor law, squash **from the load inclusive**, target = the load's own PC; (b) calls StoreSet `violation(store_pc, load_pc)` — **once per PRESENTED payload** (a covered-and-dropped same-class retry does not double-train; the merge of #5 already collapsed same-cycle detections to one). Same-cycle RAW+RAR at the parent: RAW wins (W9), the RAR loser is sticky and re-asserts; a same-class RAW retry while RAW is pending is dropped only because its window is provably covered (the inclusive-squash anchor law — every younger violation is inside the pending nuke's window).

## 4. Timing

| Operation | Latency |
|---|---|
| `register` (N) → entry match-visible | N+2 (`num_w_delay = 2`) |
| `store_addr_writeback` (N) → `nuke_out.valid` | N+3 (P0 latch → P1 match+select → P2 register → P3 fire) |
| entry free (any source) → slot re-allocatable | next edge (FL-2) |
| Nack (`register`) | combinational, same cycle |

**The matched-delay argument (normative — why `num_w_delay=2` and the 3-stage pipeline are a pair; re-stated at cflow granularity, ADR 0043 §4):** a load cflow registering at N and the store cflow that un-blocks it writing back at N+1: the store's P0 latch (N+1) sees the entry allocated (its release reads the committed VSQ-id frontier, which still lacks this store — §3.2 #1), P1 match (N+2) reads the CAM — **exactly** the cycle the 2-delayed write becomes visible. The delays pair per (load cflow, store cflow): every registration is per cflow and every writeback slot is per cflow, so the N/N+1 relation holds for each pair independently regardless of how many cflows a uop split into. Shorten either delay alone and the last-blocking-store case misses; lengthen either and only timing (not correctness) changes. Both constants are therefore normative together.

**Intra-pass order (`@update_once`, det=1):** (1) `pending_squash_cancel`; (2) `store_addr_writeback` → P0 latch computation (need_check over committed entries, willRevoke mask over this pass's revokes); (3) `register` (FreeList prealloc judgment on committed state); (4) releases (committed frontier) + revokes; (5) P1 of the previous cycle's latch, P2/P3 advancement; (6) `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **Single-pass oldest-wins scan** replaces XS's `RollbackGroupSize=8` recursive age matrix (`TotalSelectCycles = ceil(log2(RAWSize)/log2(8)) + 1`): the CL model computes the selection in one pass at P1 and keeps the **observable** +3-cycle output timing. No `RollbackGroupSize` constant exists in v2. (Distinct from the **VSQ-id age matrix** — that one is the PSQ's forwarding age structure, ADR 0043 §3; RAW's age is the cyclic `rob_idx` compare, unchanged.)
- **Index-based `revoke`** (response/registration-carried ids) replaces XS's per-pipeline age-windowed revoke — same freed set.
- **Two-port merge = oldest-wins scan** replaces XS `Redirect.selectOldestRedirect` plumbing — same one-per-cycle output, same drop-the-loser semantics.
- **No load-side rollback query**: XS also broadcasts `staNukeQueryReq` into the load pipelines to catch same-cycle in-flight loads (XS §9.5 second half). v2 does not model this: the in-flight-load case is covered by the cflow's own s2 registration on its **re-execution** after the nuke flushes it (the nuke kills the younger in-flight cflow anyway — it never completes with stale data; if it already completed, it is registered and the CAM catches it). Not modelled = no behavioral gap, one less same-cycle broadcast.
- **`num_w_delay = 2` is modeled** (not simplified away) because it is behavior-load-bearing (§4).
- **Per-cflow payload slots (ADR 0043 §4):** one slot per load cflow and per store cflow in the W3/W4 calls — line-granular, conservative (a same-line non-overlapping pair is a false positive → spurious nuke; XS §7.3 parity, accepted). The per-fragment slots of F-59/F-60 are superseded; F-60's dual-cross-store same-cycle budget concern dissolves with them (a cross-line scalar store is now two cflow slots across two calls or one call's two slots — either way inside the `storeAddrPorts`-width multi-entry payload discipline, I5).
- Out of scope: the squash machinery (IEW), StoreSet internals (StoreSetCL spec), LRQ wake scheduling (LRQ spec), RAR (its own spec), the violation-arbitration policy (the parent's class-pending arbiter — RAW only detects and asserts `nuke_out`).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LoadQueueRAW/`

| File | Obligation |
|---|---|
| `test_registration_condition.py` | Frontier before/after `sq_snap` (VSQ ids); same-cycle-cancel suppressed; per-cflow registration (a vector uop's N cflows each register); Nack when prealloc-`empty` → `C_RAW` in LRQ; no FreeList consumption on Nack. |
| `test_release_and_race.py` | Release when the VSQ-id frontier crosses `sq_snap`; **the last-blocking-store case**: store cflow writeback at N, entry release evaluated against the committed frontier → the P1 match at N+2 still fires the nuke (the keystone alignment, §3.2 #1/§4). |
| `test_detection_pipeline.py` | Register at N, store writeback at N+1 → nuke fires at N+4... (N+1)+3 = N+4 observable `violation_signal`; the matched-delay boundary: writeback at N (same cycle as register) → **no** detection (entry not yet visible) — accepted window, asserted. |
| `test_intra_uop_guard.py` | **NEW**: an AMO/SC LQ-half cflow vs. its own SQ half (same VSQ id, same line, overlapping bitmap) → NO match, no nuke (replaces v1 self-skip); two uops of ONE vector instruction (different VSQ ids) with overlapping lines → match DOES fire (cross-uop ordering enforced); the guard holds at both the query (P1) and registration eligibility. |
| `test_oldest_wins.py` | Two registered candidates both matching → the smaller cyclic `rob_idx` wins, one nuke, payload names the oldest; two same-cycle STA ports with detections → merge oldest-wins, loser dropped, its load covered by the winner's window (assert via downstream re-execution). |
| `test_tlb_miss_suppression.py` | `tlb_miss=True` store writeback → no nuke ever fires for it (total suppression); the same store re-executed with a good translation fires normally. |
| `test_datavalid_gate.py` | Data-less outcomes never nuke: a replaying/faulting pass revokes at s3 and its entry never reaches P0 (the willRevoke same-cycle case included); a **parked** pass keeps its entry and a landing store nukes it (§3.1 #3); the replay→re-register→match sequence (data on the second pass) works. |
| `test_nuke_payload_and_mdp.py` | Payload = the entry's rob_idx+sre_id+pc (I13); StoreSet `violation(store_pc, load_pc)` fires once per PRESENTED payload (counter; a covered same-class retry does not double-train — with the parent); `kind='raw_nuke'` on the shared port; same-cycle RAW+RAR → RAW wins, RAR sticky-reasserts (with the parent). |
| `test_squash_and_revoke.py` | W13 order-4 frees; revoke frees exactly the named entries; willRevoke masks a same-cycle revoke from P0; no state corruption across recovery. |
| `test_cbo_line_match.py` | `whole_line=True` (store-as-CBO cflow, ADR 0018/ADR 0043 §11) matches any offset within the line; ordinary store cflows line-match with the bitmap-overlap guard. |

## 7. v1 Delta (what this retires)

- **Replaces `violation_check` in `LQCoreCL_SubBlock_Spec.md` §3.3 and the SQStoreCL-side trigger:** v1 scanned the **full per-thread LQ range** at every store translation (guarded walks, snapshot compares). v2 registers only at-risk load cflows (the `older_stores_scanned`-equivalent window) and the store-side query is a CAM match over `RAWSize` entries.
- **Retires the v1 load-side selector machinery:** `older_stores_scanned` (materialised bit), `sq_snap` as the *scan* age-key, and the two-sided distance-bound assert (ADR 0042 Design B) — the *concept* `sq_snap` survives as the RAW registration/release key (§1.1, re-keyed to a VSQ id), and the cyclic half-range age discipline survives in `is_after`/oldest-select.
- **Gate 2 (ADR 0043 §4/§10):** registration and query re-keyed per cflow (line-granular, one payload slot per cflow — F-59/F-60 fragment slots superseded); the intra-uop match guard (I16) added at P1 and at registration eligibility, replacing v1's AMO self-skip and the `d_sq==0` exclusion; `sq_snap` and the release test re-keyed to VSQ ids (the frontier is the parent publication table's — I17); MDP training re-worded per PRESENTED payload (Q31, the parent's arbiter).
- **Timing divergence (recorded):** v1's violation fired same-cycle (combinational scan at store translate, sticky state); v2's nuke fires +3 cycles (XS pipeline parity). On violation-heavy workloads v2 lets ~3 extra cycles of younger instructions execute before the squash — same architectural outcome, different squash counts. The StoreSet acceptance target (violations → near 0) makes this rare in steady state.
- **Retires v1's `possible_load_violation` load-entry state** — the violation state lives in the RAW pipeline + the parent's sticky `violation_signal` register, not in load entries.
- **New:** per-violation MDP training coupling (W7) is explicit here (v1 trained from its scan site; same effect, new plumbing).

## 8. Open Items

None.

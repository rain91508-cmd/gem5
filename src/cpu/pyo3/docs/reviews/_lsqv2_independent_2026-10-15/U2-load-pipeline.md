# U2 — Independent Review: the load pipeline (LoadUnit / RAR / RAW / LoadQueueReplay)

**Reviewer:** unit U2 (independent). **Baseline:** git commit `004886cdf8`. **Mode:** ANALYSIS-ONLY — no spec file modified; this report is the only file written.
**Scope files (read fully):** `LSQv2_LoadUnit_SubBlock_Spec.md`, `LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md`.
**Authorities read fully:** ADR 0043 (all 377 lines, chunked), plan-set Rev S3, CONTEXT.md term records (lines 589–1011), `_TEMPLATE_CL_Block_Spec.md` heading structure. Prior review material under `docs/reviews/` was NOT read (only a directory listing to confirm the output path); no WebSearch used.

**Verdict:** the four files are, on the whole, an unusually faithful and complete application of ADR 0043 — every Homes clause I could resolve names real sections, every superseded-model token I swept occurs only inside strikes/tombstones, and the load-side rulings (§12 R1/R3, §13 R5, §14 G-4/G-5/G-6/G-11/G-12, §15 R2/R4/R5, §16 g-1/g-P6/g-PE/g-L11/g-L12/g-L13/g-L14/g-L15, §17 g-P4, §20 G-4/G-10/G-11/G-13/G-16/G-18/G-30/G-31/G-33/G-34/G-35/G-36/G-37/G-38/G-41/G-42/G-44/G-45/G-48/G-49) are present with their amendments. Two major defects and three minor ones follow; no blocker found.

---

## Findings

### U2-1
- **Severity:** M (major)
- **Category:** faithfulness
- **Location:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:65` (§1.4 `visibility_frontier` read row), `:93` (§3.1 #1), `:19` (§0's §13 R5 bullet) — ADR 0043 **§20 M1** (amending §13 R5; Homes: "RAW §1")
- **Finding:** RAW states the registration/release key in the pre-M1 form and re-asserts the subsumption argument M1 falsified. §1.4: *"The oldest VSQ entry that is neither (PSQ-resident ∧ check-complete) nor drained … **Subsumes `st_addr_ready_frontier`** (an addr-unknown store has no PSQ entry ⇒ outside the PSQ, same as an ORB-evicted one)."* §3.1 #1: *"'Still invisible' = the older store is **neither (PSQ-resident ∧ its RAW check complete) nor drained** — which covers the **TLB-miss store** (no PSQ entry yet — allocation is at STA) and the **ORB-evicted store** … with **ONE condition**."* The token `sta_done` occurs **0 times** in the whole file (grep-verified).
- **Expected:** ADR §20 M1: *"both facts gain an explicit **`sta_done`** conjunct — the PSQ sets `sta_done` on the VSQ entry at the `write_addr` edge … and both facts read **false** until it is set"*, because *"a store that has not reached STA has **zero** cflows, so both read **vacuously TRUE**, and PSQ §3.8's `visibility` frontier … **passes it**. The load's RAW registration then releases, the load completes, and when the store's translation finally lands there is nothing in flight to nuke: a retired load reading stale memory, unrecoverable."*
- **Fix direction:** Add the `sta_done` conjunct to RAW §1.4's frontier definition, §0's R5 bullet and §3.1 #1/§3.2 #1 (a pre-STA older store HOLDS the frontier), matching the correction LoadUnit §1.3 already carries; RAW §6's `test_registration_condition.py` already pins the correct TLB-miss behaviour, so the text and its own test currently disagree.

### U2-2
- **Severity:** M (major)
- **Category:** consistency (cross-file seam) / coherence
- **Location:** `LSQv2_LoadQueueRAR_SubBlock_Spec.md:48` (§1.2) and `:111` (§3.4) vs `LSQv2_LoadUnit_SubBlock_Spec.md:149–159` (§3.4 decision table) and `:171/173/240` (§3.5, §5) — ADR 0043 **§20 G-37**
- **Finding:** RAR defers query responses behind the `rar_p0` staging array and assigns the absorption to a LoadUnit hold that does not exist. RAR §1.2: *"a **staged** query answers the cycle after **its own** scan, so a deferred response arrives late … **the LoadUnit parks at s3 until its slot is valid — LoadUnit §3.5**."* RAR §3.4: *"The LoadUnit already parks at s3 waiting for its response (LoadUnit §3.5), so the deferral is absorbed with **no new stall and no dropped query**."* But LoadUnit §3.5 is titled and scoped *"Park at s3 (the D-Cache wait …)"* — *"**Scope (ADR 0043 §13 R5 — this park is the D-Cache wait ONLY)**"* — row 5's condition is D-Cache-specific, and §3.4's decision table has **no row** for "RAR `resp[slot]` not yet valid". A pass whose query was staged therefore reaches s3 with an invalid response: row 4 cannot fire, rows 5/6 decide on data availability, and the late `resp[slot]` (carrying **both** `violation` and the `alloc_id` the revoke path needs) is never consumed — a silently dropped `flushAfter` detection (the G-4 defect class) or an undefined fate.
- **Expected:** ADR §20 G-37: *"`resp[slot]` is registered when *that* query is scanned, so a deferred response arrives late. The LoadUnit already parks at s3 waiting for a response, so the deferral is absorbed with no new stall."* The absorption must be implementable at the consumer: either a §3.4 hold row for a pending staged RAR response (extending §3.5's park beyond the D-Cache wait), or a guarantee that a merged W3 call's responses are all valid at the consumer's s3.
- **Fix direction:** Add a LoadUnit §3.4/§3.5 hold for "RAR response pending (staged query)" — or state the merge bound that keeps every response s3-valid — and re-scope §3.5's "D-Cache wait ONLY" sentence accordingly.

### U2-3
- **Severity:** m (minor)
- **Category:** coherence (consumer with no producer)
- **Location:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:172` (§3.7) and `:71` (§1.3 `kill_real_complete`) vs `LSQv2_LoadUnit_SubBlock_Spec.md:108` (§2 `state_coalesce`) — ADR 0043 **§20 G-45 / G-34**
- **Finding:** the LRQ gates its own kill compensation on a bit it cannot read. LRQ §3.7: *"`kill_real_complete` fires only for a uop whose `uop_early_fired` (**LoadUnit §2's per-uop bit**) is set and which will not reach the MergeBuffer's normal per-uop fire"* — but `uop_early_fired` lives in LoadUnit's `state_coalesce[tid][uop_id]`, the LRQ declares no combinational read of LoadUnit state (§1.2's read table lists only frontiers/`rar_full`/`ld_wb_ptr`/`raw_full`/`free_count`), the LRQ entry carries no uop-level early bit (the entry's `early_fired` is the scalar per-entry dedupe, which G-45 explicitly displaced on the vector path), and no squash-path payload carries the bit. LoadUnit §3.8 asserts the same gate from its side ("gated by the same `uop_early_fired` bit") without naming a carrier either.
- **Expected:** ADR §20 G-34's own discipline for this exact class — when a consumer needs a field another structure holds, the ruling names the carrier (`generation_alloc`'s payload gains `{cluster_id, iq_local_id}` and "the entry stores them"). The G-45 gate needs the same treatment.
- **Fix direction:** Declare the carrier: either the LoadUnit asserts the uop's early state on the W13 squash path, or the LRQ entry stores a per-uop early proxy written at generation — and state which structure evaluates the gate.

### U2-4
- **Severity:** m (minor)
- **Category:** clarity (two carriers for one mechanism)
- **Location:** `LSQv2_LoadUnit_SubBlock_Spec.md:58` (§1.1 `execute_load` row) vs `:58` (same row's `aq_class` note) and `:140` (§3.3 #1) — ADR 0043 **§14 G-12**
- **Finding:** the scalar path's ordering marks have two different stated carriers inside one file. The payload tuple lists them: *"(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{valid, sq_idx (a VSQ id), strict}, cluster_id, iq_local_id)"*, and the provenance note says v2 *"**adds** the dispatch-time fields … `strictly_ordered`/`aq_class` (the ordering-gate marks), and `ss_dep`"*. Yet the same row's note says `aq_class` *"is carried to this execute call by the **dispatch-latched pending table keyed by `lq_idx`** … NOT a frozen `insert_load` argument"*, and §3.3 #1 says all five marks *"reach this pass on the **parent's Q-5′-class dispatch-latched pending table** … read combinationally here by **both the scalar and the vector** halves"*. An implementer cannot tell whether `execute_load` transports the marks or the gate reads them from the table (or both — a dual copy).
- **Expected:** ADR §14 G-12: the marks ride the **Q-5′ dispatch-latched pending table** (keyed `lq_idx`); the `execute_load` payload extension should not also list them as payload members without saying which copy is authoritative.
- **Fix direction:** Pick one carrier for the scalar path (the pending table, per G-12) and mark the tuple entries as logical inputs read through it, or state the scalar payload as the carrier and narrow §3.3 #1's "both halves" to the vector half.

### U2-5
- **Severity:** m (minor)
- **Category:** clarity (self-claim falsified by its own file)
- **Location:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:154` (§6 `test_reader_guard_readers.py`) vs `:229` (§8 tombstones) — ADR 0043 **§16 g-PE** / §20 closing note
- **Finding:** the negative control asserts an exhaustive enumeration that its own file falsifies: *"every occurrence of `reader_guard` in this file is the §0 cross-ref, this row and §7's `g-PE` row — none is a carrier"*. §8's tombstone line (`:229`: *"`[g-PE]` (ADR §16: `reader_guard` is PSQ-internal; this file takes only the read half, §0/§6)"*) is a fourth occurrence. The substantive claim (no carrier) holds; the census does not.
- **Expected:** ADR §20's closing note: in-spec `grep = 0 / verified` attestations are *"deleted rather than re-certified"* — a self-falsifying census is the retired defect class.
- **Fix direction:** Reword the negative control to "no live normative use of `reader_guard` as a carrier (the §0/§6/§7/§8 mentions are cross-refs and tombstones)".

---

## Coverage table — ADR 0043 rulings whose Homes name LoadUnit / RAR / RAW / LoadQueueReplay (LRQ)

Status: **VERIFIED** = the mechanism as ruled (incl. amendments) is reflected at the cited section; **DEFECT(id)** = see finding; **NOT-FOUND** = none occurred (every Homes clause resolved to real sections).

| # | ADR 0043 ruling | Homes naming my files | Status |
|---|---|---|---|
| 1 | §11 TLBI stale-on-entry + epoch | LRQ §2/§3.6 | VERIFIED (LRQ §2 `stale`/`stale_epoch` rows; §3.6 full statement; `tlbi_inv` port declared §1.1) |
| 2 | §12 R1 `sq_snap` pre-own-reserve | LoadUnit §0/§3.9; RAW §0; LRQ §3.2 | VERIFIED (LoadUnit §0 ADR-0024 bullet + §3.9's window proof; RAW §0 bullet; LRQ §3.2 `C_ST` row) |
| 3 | §12 R3 LRQ allocates at generation | LRQ §1.1/§3.1/§7; LoadUnit §1.0/§1.2/§3.1a | VERIFIED (both edges named; s3 `enqueue` = fate only; s3 hard raise struck) |
| 4 | §13 R5 visibility registration/release key | RAW §0/§1.1/§1.4/§3.1/§3.2; LRQ §1.2/§3.2/§3.2a; LoadUnit §3.4 | **DEFECT(U2-1)** — base ruling applied; §20 M1's `sta_done` amendment missing at RAW §1/§3.1, subsumption re-asserted (LRQ/§LoadUnit cite the corrected publication; LoadUnit §1.3 carries the conjunct) |
| 5 | §13 row-6b park REPLACED (nuke repairs) | RAR §0/§5; RAW §7; LoadUnit §3.4/§3.5 | VERIFIED (LoadUnit §3.4 struck row 6b + §3.5 scope; RAW §7 R5 table; RAR §3.4 "squashed and refetched"; park survives for D-Cache wait only) |
| 6 | §14 G-1 third (deferred) RAW fire + MC-13 age re-key | RAW §1.1/§3.3/§4; LoadUnit §1.1 | VERIFIED (RAW §0 dedicated bullet, §1.1 three arrival sites, §3.3 intro/#1/#3–#4, §4; `vsq_id` age key; LoadUnit §1.1 kill-filter row covers the nuke arrival) |
| 7 | §14 G-2 `VLENB` beat + bank map on `LoadToDCacheReq` | LoadUnit §1.2 | VERIFIED (§1.2 `dcache_load_pa_req` row: `data` = VLENB-wide, `bank_map` reverse key set, E3+E5 symmetry) |
| 8 | §14 G-4 RAR owns registration lifetime | RAR §0/§1.1/§2/§3.3; LRQ §1.1/§2/§3.1/§7; LoadUnit §1.2/§3.4; RAW §1.1/§2 | VERIFIED (born at s2 `alloc_and_query`, freed by `deq_not_block`/squash/revoke only; "dies with it" struck; s3 complete frees "the LRQ slot and nothing else") |
| 9 | §14 G-5 I16 match-site-only | LoadUnit §0; RAW §0/§3.3 | VERIFIED (two sites named; registration-eligibility site dropped with the H12 fix at RAW §3.1 #1) |
| 10 | §14 G-6 nuke = squash + refetch | RAW §7; LRQ §3.5; LoadUnit §3.4/§3.5; RAR §0/§3.3 | VERIFIED (fresh dynamic instance + fresh generation-time entry + operands re-read; stored-VA departure scoped to live-entry replays at all four files) |
| 11 | §14 G-7 `tlb_walk_done` split | LRQ §1.2/§2/§3.2; LoadUnit §3.2/§3.10 | VERIFIED (per-request `tlb_hint_id` wake vs epoch LEVEL as generation tag; `C_TM` type-error form struck) |
| 12 | §14 G-8 `promoted(block_ref)` folded into visibility | LRQ §3.2; LoadUnit §3.4 | VERIFIED (LRQ `C_SMF` wake = `drain ∨ visibility`, phantom `promoted()` deleted; LoadUnit row 3 latches `C_SMF` from `forward_resp`) |
| 13 | §14 G-11 load uop-record frees at accept | LoadUnit §2/§3.1a | VERIFIED (scoped by §15 R5/§20 to `ls_insts[]`; `state_coalesce` survives the accept) |
| 14 | §14 G-12 ordering marks on the Q-5′ table | LoadUnit §1.1/§3.3/§7 | **DEFECT(U2-4)** — ruling applied, but the scalar path's marks have two conflicting stated carriers (payload tuple vs pending table) |
| 15 | §14 G-3 AMENDMENT (F1-A) `retire_ready` settled escape | LRQ §0; RAW §7 | VERIFIED (LRQ §0 I17 bullet: `retire_ready` not a cause wake; RAW §7 G-3 row) |
| 16 | §14 F1-B re-fire on re-promotion, once per (cflow, epoch) | RAW §3.3 | VERIFIED (§3.3 intro + §0 G-1 bullet; three-site census with `P0Slots = 18 ≥ 11`) |
| 17 | §14 R4 AMENDMENT (H-3) ring-distance condition | RAW §0/§1.4; LRQ §0/§1.2/§3.2a; RAR §0 | VERIFIED (RAW §0 MC-11 bullet "exactness bought by the liveness gate"; LRQ §3.2 gate paragraph; RAR §3.3 gate + §3.4 space check) |
| 18 | §14 R3 AMENDMENT (LOD-2) generation handle | LRQ §1.1/§2/§3.1/§3.3/§3.5; LoadUnit §1.0/§1.2/§2/§3.2 | VERIFIED (`generation_alloc` returns `[(lq_idx, lrq_idx)]` combinationally; latched as `lrq_entry_id`; carried back on `enqueue`) |
| 19 | §15 R2 zero-participation load completes vacuously | LoadUnit §3.1a | VERIFIED (§3.1a #1: empty participating set ⇒ no cflow, vacuous completion at the MergeBuffer) |
| 20 | §15 R4 cross-line = two cflows; UnalignQueue DELETED | LoadUnit §3.6 | VERIFIED (§3.6 #2: load keeps two-pass splice, one LRQ entry; store side = two ordinary cflows; no live UQ/`xhold` text — token sweep clean) |
| 21 | §15 R5 G-11 free-at-accept scope | LoadUnit §2/§7 | VERIFIED (`ls_insts[]` only; `state_coalesce` keeps its lifetime and outlives the hold/park) |
| 22 | §16 g-1/g-P6 pacing pair (`FlowIssueRate=1`, `alloc_width=MaxFlowNum`) | LRQ §1.1/§7/§8; LoadUnit §1.0/§1.2/§7 | VERIFIED (`k ≤ the generation width`; `k ≤ LoadPorts` demoted to the scalar-instance case; flags tombstoned) |
| 23 | §16 g-PE `reader_guard` PSQ-internal (read half) | RAW §0; RAR §0 | VERIFIED (RAW P0–P3 = four of nine sites, no port/field/publication; RAR is none of the nine) |
| 24 | §16 g-L15 `mb_index`/`lq_idx` ride `execute_vec_load` | LoadUnit §1.1/§2/§3.1a; LRQ §2 | VERIFIED (both dispatch-latched echoes on the port; `mb_link` row cites the ruling) |
| 25 | §16 g-L11 `C_FF` wakes on `data_ready_frontier` | LRQ §1.2/§3.2; LoadUnit §3.4 | VERIFIED (drain disjunct dropped; fifth frontier cited not redefined; LoadUnit §8 tombstone) |
| 26 | §17 g-11 `sc_released`/`non_spec_release` fully retired | LRQ §2/§7; RAR §2/§3.3 | VERIFIED (zero live occurrences in both files — token sweep; LRQ §7 records the retirement) |
| 27 | §17 g-L13 `rar_reg` DELETED (RAR is normative home) | LRQ §2/§7; RAR §2/§3.3 | VERIFIED (RAR §0 dedicated bullet + §2 `entries[i].lrq_idx` row; LRQ §2 struck row; no live `rar_reg` anywhere — sweep clean) |
| 28 | §17 g-P4 `tlb_walk_done` = epoch level + latched `stale_epoch` | LRQ §1.1/§1.2/§2/§3.2/§7; LoadUnit §1.1 | VERIFIED (as amended by G-7/G-10/G-30: level is a generation tag, never a wake) |
| 29 | §17 g-L14 `retranslate` 1-bit on `reissue_out` | LRQ §1.1/§1.3/§2/§3.6; LoadUnit §1.1/§3.10 | VERIFIED (both halves carried; stale re-issue departs from the entry's stored VA) |
| 30 | §17 g-L12 element→byte map re-derived from `mb_index`+`bank_map` | LRQ §1.1/§1.3/§2/§3.6; LoadUnit §1.1/§3.10 | VERIFIED (LRQ §2 `mb_link` row is the normative home; no stored set) |
| 31 | §17 g-frag1 store-side `is_frag1` KEPT | LRQ §1.1/§1.3/§2/§3.6; LoadUnit §1.1/§3.10 | VERIFIED (LoadUnit §0 ADR-0022 bullet carries the full split: load-side splice selector live; store-side line index per §20 M5) |
| 32 | §18 `g-store-pc-carrier` (PSQ-side fires present `vsq_id`) | RAW §1.3/§3.4/§8 | VERIFIED (§1.3 `nuke_out` row, §3.4 resolver, §8 CLOSED entry) |
| 33 | §20 M1 `sta_done` conjunct on both retire facts | RAW §1; LRQ §6/§0 | **DEFECT(U2-1)** (RAW); LRQ §0 partial (names `sta_done` only in the G-12 carve-out; cites the parent publication and redefines nothing) |
| 34 | §20 M2 `reserve_credits` keyed by `vsq_id` | RAW §0; LoadUnit §1 (trailing cross-ref homes) | VERIFIED (store-side credit ruling; no load-side mechanism site required; nothing contradicted) |
| 35 | §20 M3 placeholder FREE two triggers | RAW §7; LRQ §0 (trailing cross-ref homes) | VERIFIED (store-side ruling; no load-side site required) |
| 36 | §20 M4 uop shape rides the vector execute ports | LoadUnit §1.1; LRQ §2 | VERIFIED (all 8 shape fields on `execute_vec_load`; `ls_insts[]` and Q-5′ table explicitly not the carrier) |
| 37 | §20 M5 `is_frag1` = cross-line line index (store `translate_req`) | LRQ §1/§2; LoadUnit §1/§4 | VERIFIED (LoadUnit §0's ADR-0022 bullet is the full statement; `line_idx` deletion carried) |
| 38 | §20 M6 `write_addr` per-cflow call | LRQ §1/§2; LoadUnit §1/§5; RAW §2 (trailing) | VERIFIED (store-side ruling; RAW §1.1/§3.3 re-derives its own call bound from the same premise; no load-side site required) |
| 39 | §20 UnalignQueue tombstone reaches the specs | LoadUnit §0/§7 | VERIFIED (§0 + §7 cite the UQ only as deleted; sweep finds no live UQ text) |
| 40 | §20 case-collision id disambiguation (`G-n` vs `g-n`) | LoadUnit | VERIFIED (register cites correct; no collided-id misuse found) |
| 41 | §20 `mdp_wakeup` payload field is `vsq_ids` | LRQ §1/§3 | VERIFIED (§1.1 `mdp_wakeup` row spells `vsq_ids`; the struck `sq_idxs` appears once, inside its own tombstone) |
| 42 | §20 record split `uops[]`→`ls_insts[]`; `VecUopEntries` DELETED | LRQ §1/§2; LoadUnit §2/§1 | VERIFIED (LoadUnit §2's G-11 scope note names the split and deletion; zero live `uops[]`/`VecUopEntries` occurrences — sweep clean) |
| 43 | §20 PSQ EXPORTS `stale_count`/`has_stale` | LRQ §1/§4; LoadUnit §1 | VERIFIED (LRQ §1.3 output row; LoadUnit §1.2 `has_stale` port ORs both terms) |
| 44 | §20 `entries[i].fault` kept + producer | RAW §1; LRQ §6 (trailing) | VERIFIED (VSQ-side field; no load-side site required) |
| 45 | §20 `mark_store_addr_ready` shrinks to `(vsq_id)` | RAW §1/§2; LRQ §1/§3 | VERIFIED (no `ssid`/`storeSetHit` occurrence in either file — sweep clean; the wake consumed is `mdp_wakeup(vsq_ids)`) |
| 46 | §20 LRQ `scheduled` set at generation, cleared at s3 fate | RAR §0/§6; LRQ §1/§2; LoadUnit §3/§1 | VERIFIED (LRQ §0/§2/§3.1/§3.3/§4/§6/§7 + `pass_in_flight` companion; LoadUnit §3.4 row 1/§3.8 key the kill split on the pair; RAR has no `scheduled` site — soft home) |
| 47 | §20 `nuke_out` store operand = `store_vsq_id` | RAW §1.1/§3.4/§6 | VERIFIED (five-field payload; `store_pc`/`store_rob_idx` dropped; StoreSetCL resolves from `storeList[vsq_id]`) |
| 48 | §20 G-1 partial-allocation cancel return (3 branches) | RAW §0 (trailing) | VERIFIED (store-side credit ruling; no load-side site required) |
| 49 | §20 G-2 `drained` carries `sta_done` + placeholder carve-out | RAR §0; LRQ §1/§2; LoadUnit §3/§1 | VERIFIED (consumer homes cite the parent's publication and redefine no fact; LRQ §0 names `sta_done` and the carve-outs; no contradiction) |
| 50 | §20 G-3 `sta_done` clears at the admission edge | LoadQueueReplay §0 (I17) | VERIFIED (§0's I17 bullet is the consumer statement: it names `sta_done`, the `psLsElem > 0` carve-outs and the frontier publication) |
| 51 | §20 G-4 load-side squash re-keyed `(rob_idx, uop_idx)` | LRQ §3.5/§1.3; RAR §3.3; RAW §3.2; LoadUnit §1.2 | VERIFIED (as superseded by G-38: all four ports carry the range form `(boundary_rob_idx`/`lq_snap`, `include_inst)` with the pair struck and the LRQ kill-filter carve-out preserved) |
| 52 | §20 G-5 LSQ→IQ interface (`cluster_id`/`iq_local_id`) | LRQ §2; LoadUnit §2/§1 | VERIFIED (pair on `execute_vec_load`/`execute_load`; LRQ §2 entry row stores them) |
| 53 | §20 G-6 DTLBProbeCL E2 addendum scope-lock | LRQ §3.2 (`C_TM`); LoadUnit §3.1 (miss arm) | VERIFIED (`tlb_hint_id := lrq_idx` at both files; DTLB echo cited) |
| 54 | §20 G-7/G-8 ReadOperand vector operands + WriteBack sink owners | LoadUnit §1.1 | VERIFIED (§1.1 names ReadOperand Phase A as the operand producer; external owners cited) |
| 55 | §20 G-9 M5 scoped to `translate_req`; PSQ line-index field | LRQ §1/§2; LoadUnit §1/§4 | VERIFIED (LoadUnit §0 carries the load-side half; no `line_idx` in my files — sweep clean) |
| 56 | §20 G-10 stale re-arm fires ON THE MARK | LRQ §3.6 (both paragraphs); LoadUnit §3.10 | VERIFIED (mark is the wake edge; epoch compare removed from the wake condition entirely; level = generation tag) |
| 57 | §20 G-11 `tlb_hint` attribution (`tlb_hint := lrq_idx`) | LRQ §1.1/§3.2; LoadUnit §3.1; RAR §1/§2; RAW §1/§2 | VERIFIED (LRQ §2 `tlb_hint_id` row + §3.2 `C_TM` row; LoadUnit §3.1 #2/§3.2 #4; RAR/RAW have no hint site — trailing cross-refs) |
| 58 | §20 G-12 zero-participation STORE vacuous completion | RAW §7; LRQ §0 | VERIFIED (RAW §7's explicit no-obligation row — not folded into G-1(ii); LRQ §0's I17 paragraph) |
| 59 | §20 G-13 `vl`/`vstart` instruction-level; participation formula | LoadUnit §3.1a #1 and §1.1; LRQ §2 | VERIFIED (three-term formula with the obligatory `uop_idx` element-range term; no per-uop pre-slices; the fabricated "never a per-uop value" citation absent) |
| 60 | §20 ring-distance bound CONSTRUCTED (the `<VSQSize` assert) | RAR §0; RAW §1/§2; LRQ §1/§2 | VERIFIED (liveness gate stated at every compare site; the enumeration of live-reference classes is at VSQ §3.3b/Block per the ruling's main homes) |
| 61 | §20 G-16 identity outlives the kill (translate + D-Cache echo) | LRQ §1.1/§3.5; LoadUnit §3.1 + §3.2 #4; RAR §1/§2; RAW §1/§2 | VERIFIED (hold stated on both echo halves; response dropped, never consumed by a recycled slot; cannot-deadlock argument present) |
| 62 | §20 G-18 `(n+2)`-bit serial age key + never compare a stale target | RAR §0; RAW §1/§2; LRQ §1/§2; LoadUnit's `C_MA` path | VERIFIED (gate before compare at RAR §3.3/§3.4, RAW §3.2 #4/§3.3, LRQ §3.2, LoadUnit §3.3; `LQIdW`/`VSQIdW` splits named) |
| 63 | §20 G-20 `epoch` stamped on `translate_req`, echoed on result | RAR §1/§2; RAW §1/§2; LRQ §1/§2; LoadUnit §3.1/§3.2 | VERIFIED (LoadUnit half fully carried; RAR/RAW/LRQ trailing cross-refs — no stamp site in those blocks) |
| 64 | §20 G-30 epoch advances at the TLBI MARK | LRQ §2/§3.6/§3.10(phantom); LoadUnit §3.1/§3.10 | VERIFIED (LRQ §3.6 states the increment-before-latch order; LoadUnit §3.1 #2/§3.10 carry the generation-tag role; the ADR's own "LRQ §3.10" cite is phantom — §3.x ends at §3.8 — an ADR-internal issue, not a spec defect) |
| 65 | §20 G-31 Nacked slot keeps pre-translation fields; `line_idx` deleted | LoadUnit §0 | VERIFIED (§0's ADR-0022 bullet carries the deletion and the `is_frag1 = 0` retry presentation) |
| 66 | §20 G-32 fault clip at producer and retry (ordering guarantee) | LoadUnit §3.1a #3 + §3.5 | VERIFIED (guarantee stated at the generation home; park-vs-fault cross-ref present) |
| 67 | §20 G-33 load age key `LQIdW = IdxW(VLQSize)+2` | RAR §2/§3.3/§3.5; LRQ §3.2 | VERIFIED (age + release + `C_RAR`/`C_RAW` wakes all at `LQIdW`; `2·VLQSize` restated as safe distance, not modulus) |
| 68 | §20 G-34 `kill_real_complete` identity + rate | LRQ §1.1/§1.3/§2; LoadUnit §3.1a #3 | VERIFIED (pair on payload + entry; rate = IQ completion-port width, remainder queued) — but see U2-3 for the G-45 gate's missing carrier |
| 69 | §20 G-35 per-cflow partial writeback; first arrival initialises | LoadUnit §3.1a #4 + §3.5 | VERIFIED (direct partial write via reverse bank map/`mb_link`; whole-register initialisation scope; MB scatter superseded) |
| 70 | §20 G-36 RAW P0 same-pass CAM bypass | RAW §3/§1.2/§4/§3.3/§6; LoadUnit §3.5 (unchanged) | VERIFIED (bypass = CAM ∨ pending `register` payload, with age/liveness/guard gates; "accepted window" retracted) |
| 71 | §20 G-37 RAR splits allocation width from query width (`rar_p0`) | RAR §2/§3/§3.5/§4/§110(typo)/§6 | **DEFECT(U2-2)** — RAR side fully applied; the ruling's absorption premise (LoadUnit parks at s3) has no LoadUnit implementation |
| 72 | §20 G-38 squash boundary is a ROB slot (range args) | LRQ §3.5; RAW §1.4/I13-14 | VERIFIED (range form on all four files' squash ports; RAR/LoadUnit recorded as NOT dependents yet still carry the consistent range form) |
| 73 | §20 G-41 `cflow_hint := lrq_idx` on the D-Cache round trip | LoadUnit §1.1/§1.2 (+:224); LRQ §1.1/§3.5 | VERIFIED (field on request and s3 match; tag demoted to routing; G-16 hold extended to the echo) |
| 74 | §20 G-42 squash = mark-and-drain | LRQ §3.5; RAW/RAR §3 free laws; LoadUnit kill filter | VERIFIED (mark = death sentence; physical free async; credits/slots move together; no dispatch gate) |
| 75 | §20 G-43 re-write mismatch split (structural LIVE / test-layer / NC) | LoadUnit §3.1a #4 | VERIFIED (idempotent re-write stated; the value-equality and NC arms are MergeBuffer/TB homes) |
| 76 | §20 G-44 NC/MMIO loads issue at the ROB head, one shot | LoadUnit §3.1 #3 | VERIFIED (head-authorization derived locally from `rob_head` ∧ `¬isCacheable`; I11's no-head-ordering clause struck; park retry cacheable-only) |
| 77 | §20 G-45 vector early + compensation re-base to the uop | LoadUnit §2 + §3.8; LRQ §3.7 | VERIFIED (`uop_early_fired` set/clear edges; per-cflow kill settles nothing; one real per uop issue) — the gate's carrier gap is U2-3 |
| 78 | §20 G-48 VLQ entry held until D-Cache echoes land | LRQ §1.1/§3.5 | VERIFIED (`lq_free_edge(lq_idx)` condition; marked-or-completed, entry-count-based; LoadUnit/RAR correctly recorded as NOT dependents) |
| 79 | §20 G-49 below-vstart preservation via `old_vd` initialisation | LoadUnit §3.1a #1/#4 | VERIFIED (no-access uops silent on first execution and resume; whole-register initialisation is the carrier; g-V6's no-value-write half struck) |

**Coverage totals:** 79 rulings with Homes naming my four files — **77 VERIFIED, 2 DEFECT (U2-1, U2-2), 0 NOT-FOUND.**

---

## Superseded-model token sweep (Grep + scripted strike-span analysis, all 15 `LSQv2_*` specs)

Every token on the starter list was swept across the set and adjudicated occurrence-by-occurrence (a hit inside a `~~strike~~` or a tombstone/deleted/retired context is not live text):

| Superseded model | Result in my four files |
|---|---|
| per-flow PSQ slots / marker bundle / born-`vec_inactive` | 0 occurrences |
| in-entry `paddr2`/`cross` | 0 occurrences |
| `LRQSize == VLQSize` sizing tie | 0 occurrences (LRQ §0 carries the supersession) |
| `st_data_ready_vec` | only inside negations ("no `st_data_ready_vec` path exists", RETIRED notes) |
| whole-chunk splice | 0 occurrences |
| F-59/F-60/F-61/F-62 fix directions | only as superseded/collapsed references (RAW intro, LoadUnit §7) |
| `seqnum` as a functional key | only `seqnum=0` on the ADR-0033 `fu_early_complete` payload (pass-through, not a key) |
| UnalignQueue / `xhold` / high-side re-inject | only as DELETED citations (LoadUnit §0/§3.6/§7) |
| per-flow range reservation / whole-range marking | only as retired references (CONTEXT-cited; LRQ §0) |
| `sc_released`/`non_spec_release` | 0 occurrences (LRQ §7 records the retirement) |
| `VecUopEntries` | 0 occurrences (LoadUnit §7 names the deletion) |
| `mark_store_addr_ready`'s `ssid`/`storeSetHit` args | 0 occurrences in my files |
| phantom `promoted(block_ref)` | only the absence assertion (LRQ §6 `test_smf_wake.py`) |
| `rar_reg` | only deletion/tombstone/absence-assertion occurrences |
| `sq_idxs` spelling | 1 occurrence, inside its own supersession note (LRQ §1.1); `vsq_ids` is the live spelling |
| `uops[]` per-uop record | only the historical re-scoping note (LoadUnit §7) |
| per-uop `vl`/`vstart` pre-slices | 0 occurrences; instruction-level + `uop_idx` derivation carried |
| `free_width` as an accept cap | 0 occurrences; every use is the G-14 drain-rate form |
| `is_frag1` as a store-side class discriminator | 0 occurrences; store-side role is the cross-line LINE INDEX (§20 M5) |
| `line_idx` field | 0 occurrences (deletion carried at LoadUnit §0) |
| within-bundle admission subtraction | 0 occurrences in my files |
| "the load replays from its LRQ entry's stored VA" applied to a NUKE | 0 occurrences; every file scopes the stored-address departure to live-entry replays (G-6) |

No superseded model survives as live text in the four scope files.

---

## Totals

**By severity:** B (blocker): 0 · M (major): 2 · m (minor): 3 · **total: 5**

**By category:** faithfulness: 1 · consistency: 1 · coherence: 1 · clarity: 2 · self-containment: 0 · duplication: 0

## The 3 most important findings

1. **U2-1 (M, faithfulness)** — RAW states the §13 R5 visibility key without §20 M1's `sta_done` conjunct and re-asserts the falsified "one condition covers the TLB-miss store" subsumption (§1.4, §3.1 #1); the named M1 home is a half-application, and RAW's own §6 test pins the corrected behaviour its text denies.
2. **U2-2 (M, consistency/coherence)** — RAR's G-37 staged-query deferral assigns absorption to "the LoadUnit parks at s3 (LoadUnit §3.5)", but that park is scoped to the D-Cache wait only and §3.4's decision table has no hold for a pending RAR response — a deferred `violation`/`alloc_id` can be silently dropped (missed `flushAfter`).
3. **U2-3 (m, coherence)** — the LRQ's `kill_real_complete` is gated on `uop_early_fired`, a LoadUnit `state_coalesce` field with no declared carrier to the LRQ (the same producer gap G-34 closed for `{cluster_id, iq_local_id}` by naming the payload).

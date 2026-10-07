# Cross-cutting (W-row / seam) family review — LSQv2 spec set (2026-10-06, post-grill)

**Files reviewed (all 15, grep/table-driven):** `LSQv2_Block_Spec.md` (720 l), `_LSQParentCL_` (275), `_PhysicalStoreQueue_` (328), `_VirtualStoreQueue_` (283), `_StoreUnit_` (301), `_StoreSetCL_` (204), `_VectorLSQ_` (235), `_MergeBuffer_` (227), `_LoadUnit_` (305), `_VirtualLoadQueue_` (196), `_LoadQueueReplay_` (252), `_LoadQueueRAW_` (217), `_LoadQueueRAR_` (192), `_LQSupport_` (158), `_TestbenchInjection_` (115). Read in full: parent §1.2b (W-table), §1.2a, §2, §3.1–§3.7, §6, §8; Block §2.1/§2.2/§2.3/§2.6, §3.5(a), §3.6 rows.
**Authority read:** `.qoder/skills/pyo3-debug/IMPORTANT.md`; `reviews/lsqv2-post-grill-2026-10-06/00_BRIEF.md`; **ADR 0043 §1–§19 in full** (237 l); `superpowers/o3_execute/CONTEXT.md` (§589–§825 targeted); plan-set `2026-10-03-…-refinement.md` (targeted).
**Working tree:** HEAD `eabc1d9e62`, no spec edited by this reviewer.

## Verdict

1. **Faithfulness — NEEDS WORK.** The §19 rulings landed in the *narrative/§8* halves of the files they were applied to and not in the *body* halves: `bc_free_sq_entries` (g-7) is stated RULED at parent §3.4:139 and Block §2.3:213, yet the parent's own §2:94 state row still says "Flagged, not invented", PSQ:175/§8:317 and VSQ §8:279 still say **STILL OPEN**, and StoreSetCL carries g-9 (ruled in §18) as "remains open and is this spec's only open flag" (§5:149) in five places against its own §8:190 CLOSED row.
2. **Supersession — the ADR's "clean sweep" is a claim that fails at the seams.** The `rar_reg` deletion (g-L13) is applied in LRQ §2:92 and the parent's W6a row:60, but **LRQ §1's W3 bullet (:28) still routes a live `rar_reg` member through §2**; the §15-R4 `nsLsElem = 2` doubling is applied everywhere in the specs except the parent's §3.6:175 ("fail the **1-credit** reservation") and CONTEXT:624/:712; CONTEXT.md still *describes the UnalignQueue (:707–709) and G-13's `xhold` pipeline half (:797) as live mechanism.
3. **Consistency — one real self-contradiction inside the routing authority.** Parent **W4a:79** claims it "carries the formal attribution of the PSQ's **TWO** RAW fires — site 2 … and site 3 (the §3.9 deferred fire)", while **W4b:80** is that site-3 edge; PSQ:191/218/303/309/323, StoreUnit:66/82/299 and VSQ:40/258/272/283 still send site 3 to W4a, and only PSQ:220 + RAW:209 carry the disambiguation.
4. **Self-containment — mostly sound; two dead ends.** `W21` is cited by no child (13 parent hits, 0 elsewhere) and six files cite a "parent **§1.2** W-row" that does not exist (the table is §1.2b).
5. **Coherence — one ruled-mechanism collision left standing.** LoadUnit §3.6:181 makes the cross-line **load**'s high side a translated, dcache-issued **pipeline pass with no LRQ entry** ("ONE LRQ entry for the pair"), which collides with ADR §11 ("every translated thing is housed; no unhoused pipeline passes exist") and with the set-wide "one dcache beat per cflow".

**Deliverable A → the coverage matrix below. Deliverables B/C/D/E → the four lettered sections. 17 findings: 1 BLOCKER, 6 HIGH, 6 MEDIUM, 4 LOW.**

---

## Ruling → spec coverage table — DELIVERABLE A: W-ROW / EDGE COVERAGE MATRIX

Parent W-rows live at `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2b (W1:54 … W21:81). "cite" = first working-tree occurrence of the row's port name on that side.

| W# | Edge / payload (parent line) | Producer side | Consumer side | Verdict |
|---|---|---|---|---|
| W1 (54) | `enq_alloc(uop)` + `nsLsElem` credit + `check_inst` + `alloc_store` | VLQ:14, VSQ:36, VectorLSQ:5, StoreSetCL:5, NSQ parent §3.6 | StoreSetCL:5; PSQ:39 (`reserve_credits`) | **both sides present** |
| W2 (55) | `execute_load`/`execute_vec_load`(+`uop_idx`)/`execute_store_addr`/`execute_vec_store`/`execute_store_data` | LoadUnit:9, StoreUnit:11/15, VectorLSQ:5 | Block §3.5(a):355 | **present**; arity agrees (M18 `uop_idx` on both sides) |
| W2a (56) | `vec_exec_context(tid, mb_index, vma_mask, old_vd)` | parent:56 | MergeBuffer:3/§1.1, VectorLSQ:3 | **present** |
| W3 (57) | RAR `alloc_and_query`; RAW `register`; PSQ `forward_query` | LoadUnit:5 | RAR:16, RAW:92, PSQ:42 | **present but payload prose stale** — W3:57 "RAR registration **rides the LRQ entry**" vs RAR:21 "no LRQ-side handle … none exists" (see CC-9) |
| W4 (58) | RAW `store_addr_writeback` site 1 + PSQ `write_addr` + `mark_store_addr_ready` | StoreUnit:67/69 | PSQ:40, StoreSetCL:5, RAW:20 | **present**; `mark_store_addr_ready` rename landed both sides (g-P2) |
| **W4a (79)** | entry-driven `translate_req` re-issue **plus "the PSQ's TWO RAW fires"** | PSQ:9/§1.3 | DTLB (parent-owned); RAW:209 | **one side contradicts the twin row** — site 3 belongs to W4b (CC-2) |
| **W4b (80)** | `store_addr_writeback(vsq_id, paddr, byte_present, whole_line)` deferred fire | PSQ:220 | RAW:20/§1.1 (three arrival sites) | **present**; PSQ:191/218/303/309/323, StoreUnit:82/299, VSQ:272/283 still cite **W4a** for this edge |
| W5 (59) | `mark_committed(lq_idx)` scalar + per-uop vector mark | LoadUnit:41, MergeBuffer:57 | VirtualLoadQueue:34 | **present**; payload-name agrees (per-uop, `mark_range_committed` struck). Parent writes "`mark_committed(lq_idx)`", callee declares `(tid, marks:[(lq_idx, rob_idx)])` — tuple widening is only in MB/VLQ (CC-10) |
| **W6 (—)** | *does not exist* | — | — | **fixed** — the only surviving bare `W6` tokens are quoted history (LRQ:28 "the former … note is stale and struck"; parent:60, parent:250). No live `W6` citation found (the "next one" of this class is the §1.2 section cite, CC-8) |
| W6a (60) | `generation_alloc` → **returns `lrq_idx`**; `k ≤ MaxFlowNum`, `FlowIssueRate = 1` | LoadUnit:38/117, LQSupport:33 | LRQ:39 (§1.1 row) | **present both sides**, width/key-space agree; payload list at parent:60 correctly says "no `rar_reg`" |
| W6b (61) | s3 `enqueue` = fate edge only | LoadUnit:5 | LRQ:38 (handle REQUIRED) | **present** |
| W7–W9 (62–64) | `violation_signal` raw_nuke / rar_flush_after / class-pending arbiter | RAW:20, RAR:16 | parent §3.5:161; StoreSetCL:6 | **present** |
| W10 (65) | `dcache_store_pa_req`, K = `DcacheWritePorts` | PSQ:9/§1.3 | TB:99 | **present** |
| W11 (66) | D-Cache resp routing; `is_frag1` load-only | TB:79 | LoadUnit:72, PSQ:89 | **present**; UQ sequencing absent from the row (R4 applied) |
| W12 (67) | `commit_loads`/`commit_stores` → `set_can_wb` | parent §3.3:139 | VSQ:26, PSQ:5, VLQ | **present**; `set_can_wb` canonical on all four sides |
| W13 (68) | squash fan-out (§3.2 orders 1–8b) | parent:117–133 | every child §3 squash row | **present** |
| W14 (69) | `mdp_wakeup(tid, sq_idxs ≤ DependentBroadcastWidth)` | StoreSetCL:6 | LRQ:44, LoadUnit:142 | **present**; phantom `wakeup(sq_idx)` gone |
| W15 (70) | `create_vec_load` + per-uop scoreboard + `fu_real_complete` | MergeBuffer:6 | VLQ:34, TB:18 | **present by port name; no child cites the row number "W15"** (acceptable — the name seam is clean) |
| W16 (71) | `tlbi_inv`, epoch LEVEL, `tlbi_sync_comp` | parent | LRQ:42, PSQ, StoreUnit:59 | **present**; `translate_result` fan-out correctly moved to the §1.2a mesh (parent:41) |
| W17 (72) | status publication table | parent §3.4 | RAR/RAW/VLQ/VSQ/PSQ all cite W17 | **present** |
| W18 (73) | `amo_old_value(sq_phys_idx, data, size)` | LoadUnit:84 | StoreUnit:101 | **present**; `sq_phys_idx` ≡ VSQ id on both sides (one key space) |
| W18a/W18b (74/75) | pending-table latch / combinational read | parent §3.7 | LoadUnit:58/§3.3, VectorLSQ:47 | **present**; `ss_dep`/`strictly_ordered` now in the parent (MC-12 closed) |
| W19 (76) | `set_executed(tid, uop_id)` | StoreUnit:136 | VSQ:40 | **present**; the false "VectorLSQ" producer half is struck |
| W19b (77) | `set_store_delivery_done(tid, uop_id)` | StoreUnit:70 | VectorLSQ:219/229 | **present both sides** |
| **W20 (78)** | `uop_drained(tid, vsq_id)` (g-P5) | PSQ:56/§3.5 | VSQ:48 (§1.1 input), parent order 8b:133, StoreSetCL:49 | **present, three consumers, one name** — cleanest new row in the set |
| 8b (133) | `free_store(tid, vsq_id)` | parent | StoreSetCL:49/118 | **present**; identical signature both sides |
| **W21 (81)** | `(rob_idx, uop_idx) → lq_idx` + `mb_index` echo | parent §3.7#7 | **no child cites W21** (LoadUnit:59 / VectorLSQ:230 carry g-V5/g-L15 by flag id only) | **one side missing the row reference** (CC-7) |
| lettered rows | W2a, W4a, W4b, W6a, W6b, W18a, W18b, W19b all exist; **no W6, no W13a, no W5a** | — | — | the §1.2b index (:50) never lists W2a/W6a/W6b as members of any addition batch (it enumerates "base W1–W17; wave-2 W18…; grill W19b/W20/W4a; this pass W4b/W21") — the index under-enumerates its own table (CC-11) |

**Rows cited only in Block / never routed in the parent:** none — Block cites only W1 and W3, both routed. **Rows routed but never cited by a child:** W21 (see CC-7).

---

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `CC-1` | **BLOCKER** | `block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md:149` (also :20, :25, :182, :184, :189) | §18's g-9 ruling (`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0) is applied at §8:190 but the body still asserts the opposite in five places: "`[g-9]` therefore **remains open and is this spec's only open flag**". An implementer reading §5/§0/§2 cannot decide the enable's address or default. | ADR §18 g-9 ("Closes `g-9` … StoreSetCL §8's last open flag") | Re-apply §18 to §0:20, §0:25, §1.1:45, §5:149, §6:182/184, §7:189; delete the "only open flag" sentence. |
| `CC-2` | **HIGH** | `…LSQParentCL…:79` vs `:80` | W4a's own row claims "**This row also carries the formal attribution of the PSQ's TWO RAW fires — site 2 … and site 3 (the §3.9 deferred fire)**", but W4b:80 *is* site 3. Downstream, PSQ:191/218/303/309/323, StoreUnit:66/82/299, VSQ:40/258/272/283 all route site 3 to W4a; only PSQ:220 and RAW:209 know about W4b. | ADR §14 G-1(i)+F1-B; §17 g-V4-adjacent split | Strike "two" from W4a:79 → "site 2 only; site 3 rides W4b", and re-point the six child citations (the twin half-application the ADR says it fixed for `vsq_id`). |
| `CC-3` | **HIGH** | `…LoadQueueReplay…:28` | W3 bullet still says "the LRQ only **holds the back-reference** (§2 `rar_reg`, G-4)" one bullet above :29 which states "**no LRQ-side handle … none exists**" and above §2:92 which strikes the field. Live use of a deleted field name in the interface census. | ADR §17 `g-L13` (DELETE) | Re-word :28 to "the association is carried by RAR's own `entries[i].lrq_idx` (RAR §2)". This is the next instance of the class the ADR §Status line reports fixing in the parent's W6a. |
| `CC-4` | **HIGH** | `…LSQParentCL…:175` | §3.6 rule 1: "Scalar stores that fail the **1-credit reservation** stall …" — §15 R4 doubles the scalar store reservation to 2; the same file's §3.1 #1:109 carries `nsLsElem = 2`. Twin-miss of exactly the defect §19 fixed at :109. | ADR §15 R4; ADR Status line ("a fourth unflagged error … nsLsElem") | Change to "fail the **2-credit (`nsLsElem = 2`)** reservation". |
| `CC-5` | **HIGH** | `superpowers/o3_execute/CONTEXT.md:708` (+title :707, `:712`, `:797`) | The vocabulary authority still *describes* the deleted mechanism as live: "The **UnalignQueue** is the second-address home … engages if and only if the access crosses a line"; "Scalar stores need **1 credit**"; :797 keeps G-13's `xhold` pipeline half. | ADR §15 R4 (UQ **DELETED**, `nsLsElem = 2`) | Add supersession markers to the :707–709 and :797 records and correct :712; CONTEXT is brief §2 authority #2, so a live record there re-legitimises deleted mechanism. |
| `CC-6` | **HIGH** | `…PhysicalStoreQueue…:317` (+`:175`), `…VirtualStoreQueue…:279` (+`:9`), `…LSQParentCL…:94` (+`:139`, `:156`) | **Seven ruled flags are still presented as OPEN in the body/§8 of the very files §19 says it applied to** — g-7 ("[g-7 — still OPEN; the parent's]"), g-10 (parent §3.3:139 + VSQ §8:269 "STILL OPEN"), g-11 (parent:139 twice, though §17 retired it fully), g-P4 (parent:156 "**NEW flag id** … A future consolidated-index pass must register it … Flagged for ratification"). The parent's own §8:254–258 declares all of them CLOSED. | ADR §15 R3/§17 g-11/§19 g-7/g-10; Status "ZERO OPEN FLAGS" | Sweep the body halves to the §8 rulings; §3.4's `retire_ready`/`tlb_walk_done` rows and §2's `state_free_sq` row are the specific sites. |
| `CC-7` | **MEDIUM** | `…LSQParentCL…:81` | W21 (g-V5 identity resolution) has **zero** citations outside the parent: LoadUnit:59/296 and VectorLSQ:230 carry the ruling by flag id (`g-V5`/`g-L15`) and never name the row, so the parent-side row has no consumer-side anchor (the inverse of the shipped "`W6` cited but not routed" defect). | ADR §17 g-V5 ("State in … LoadUnit §1.2/§2") | Add a `W21` cite to LoadUnit §1.1/§2 and VectorLSQ §3.6 (or record W21 as parent-internal). |
| `CC-8` | **LOW** | `…LoadQueueReplay…:28`, `…MergeBuffer…:20`, `:47`, `…StoreSetCL…:16`, `…VectorLSQ…:230`, `…VirtualLoadQueue…:35`, `:196` | Six dangling section cites "parent **§1.2** W1/W2a/W5/W6a" — the parent has §1.1/§1.2a/**§1.2b**/§1.3 and no plain §1.2. A reader following the cite lands on a non-existent heading. | brief §4 (evidence discipline) | Rewrite to `§1.2b`; add it to the mechanical-census test obligation. |
| `CC-9` | **LOW** | `…LSQParentCL…:57`, `…Block_Spec…:161`, `:485`, `…LoadQueueReplay…:13` | "RAR registration **rides the LRQ entry**" survives in four routing rows after G-4/`g-L13` moved ownership to RAR with no LRQ field. Defensible as "keyed by `lrq_idx`", but it is the exact wording the deletion was issued against. | ADR §14 G-4, §17 `g-L13` | Standardise on "the RAR record is *associated with* the LRQ entry by `entries[i].lrq_idx` (owned by RAR)". |
| `CC-10` | **MEDIUM** | `…LSQParentCL…:59` | W5's payload column still names only "`mark_committed(lq_idx)`"; the callee (VLQ:34) and the producer (MB:57) both declare `(tid, marks: [(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts)`. The W-row is the routing contract, so its payload is short by `tid` + the flush-filter member. | brief §3.5 (shared-name contract) | Widen W5's payload to the callee's tuple. |
| `CC-11` | **MEDIUM** | `…LSQParentCL…:246` vs `:58/:79/:80` | `test_wrow_census.py` asserts "each suffixed row (`W4a`/`W4b`/`W19b`) **sits beside its base row**" — W4 is at :58 and W4a/W4b are the last-but-one rows (:79/:80). The file's own mechanical guard fails against its own table. | brief §1.5 (assertions the text does not prove) | Either reorder the rows or re-word the obligation. |
| `CC-12` | **MEDIUM** | `…LoadUnit…:181` | "…the pair exists only as a **pipeline pass plus the `hold.frag0` splice**, never as a second queue entry" — the cross-line **load**'s high side translates its own VA (§3.1 #2:123 `is_frag1` per side) and issues its own beat, but holds no LRQ entry. ADR §11 rules "every translated thing is housed … **no unhoused pipeline passes exist**", and Block:33/§0 rules "one dcache beat per cflow". TLBI stale cannot mark the high side; a stale-on-entry re-translation path (§3.6) does not exist for it. | ADR §11 (TLBI), §1 (beat), §6a (scalar-uniform loads) | Either make the high side a second cflow (the R4 symmetry) or state a named exception with its own stale/Nack handling. |
| `CC-13` | **MEDIUM** | `…MergeBuffer…:209`–`:213`, `:225` | §7's grill table labels g-V6/g-V7/g-V8/g-V9/g-V10 as "**the OPEN … flag**" and cites "§3.5's `[GAP g-V6 — FLAGGED, not resolved]` block" and "§5's `[GAP g-V7]` block" — neither GAP block exists any more (the only `[GAP` token in the file is on :209/:210 themselves). §8 item 6 (:225) additionally registers a **NEW** open follow-up ("`seqnum`'s upstream leg is not stated"). | ADR §17 g-V6…g-V10; Status "ZERO OPEN FLAGS" | Re-label the §7 rows as tombstones, drop the dangling `[GAP]` cites, and either rule or register item 6. |
| `CC-14` | **MEDIUM** | `…VirtualStoreQueue…:271` vs `…PhysicalStoreQueue…:318` / `…StoreUnit…:296` | `[g-14]` (`sq_phys_idx` key space) is **CLOSED** in PSQ/StoreUnit ("all three files agree") and **STILL OPEN** in VSQ §8:271 and VSQ §0:9, and no ADR section rules g-14 at all. Set-wide the flag's status is contradictory, so the key-space contract has an un-closed claim attached to it. | brief §2 authority order; §17 register-integrity batch | Either close it in VSQ against PSQ/StoreUnit or record it in the ADR as a registered residual. |
| `CC-15` | **LOW** | `…Block_Spec…:215` | §2.3's L10 note carries a live cross-file accusation: "**Residual flag:** VectorLSQ's §8 #6 still labels this 'ruling pending'; that label is stale" — VectorLSQ:231 already removed it ("the former 'ruling pending' label is **removed as stale**"). Block:2.3 is the only place still claiming the twin is unmoved. | ADR §16 g-1/g-P6 | Delete the residual sentence; keep the `≤ VLoadPorts` bound statement. |
| `CC-16` | **LOW** | `…VirtualStoreQueue…:237` | VSQ §7 describes its own §1.3 as "frontier-facts row: **four** pointers" while §0:11/:19 and §8:277 state **five**. The §7 narrative is the unmoved twin of the g-L11 count correction (the parent's §6 census asserts the word "four" must not qualify the frontier set). | ADR §16 `g-L11` | Change :237 to "five pointers". |
| `CC-17` | **MEDIUM** | `…Block_Spec…:166` | The `ORBSize` row carries both rules in one cell: "its size is a constant for the dispatch→STA window only, **independent of `PSQSize`** (ADR 0043 §2)" and "**`ORBSize = PSQSize/4`**" (sized by §17 g-2). The two cannot both hold; §2.4/§2.6 derive the scaled value from `/4`. | ADR §2 vs §17 `g-2` (later overrides) | Strike the §2 "independent of PSQSize" clause or re-mark it as a superseded §2 statement. |

---

## Supersession grep audit — DELIVERABLE B (whole set, `grep -o` counts; specs + CONTEXT.md + plan-set)

Totals are literal occurrences (a supersession note counts as an occurrence — the ADR's "clean sweep" is a claim about *live* use).

| Retired term | Total hits | Live (finding) | Supersession note | Different-but-valid referent | Key file:line of any live hit |
|---|---|---|---|---|---|
| `UnalignQueue` / bare `Unalign` | 95 | **3** (CONTEXT) | 92 | 0 | `CONTEXT.md:707`, `:708`, `:797` |
| `unalign_queue` | 0 | 0 | — | — | — |
| `uq_pending` / bare `uq` | 14 / 23 | 0 | all | — | — |
| `xhold` | 34 | **1** (CONTEXT) | 33 | 0 | `CONTEXT.md:797` |
| `paddr2` | 13 | **1** | 12 | 0 | `CONTEXT.md:707–709` (title+body treat it as the superseded v1 field *inside* a live UQ record) |
| `memory_type2` | 10 | 0 | 10 | — | — |
| `ByteMaskW` | 8 | 0 | 8 | — | LQSupport:59/146 record the correct "no live normative use" wording |
| `vec_inactive` | 11 | 0 | 11 | — | — |
| `st_data_ready_vec` | 33 | 0 | 33 | — | parent:159 keeps the "do not confuse with `data_ready`" guard |
| `numLsElem` | 19 | 0 | 17 | 2 | Block:19 (plan-set quote, marked **SUPERSEDED**), plan-set §3 (historical) |
| `set_can_wb_range` | 2 | 0 | 2 | — | — |
| `promoted(` | 7 | 0 | 7 | — | Block:700 "appears in no Block text" (self-referential only) |
| `reg_offset` | 8 | 0 | 8 | — | — |
| `flowNum` | 16 | 0 | 6 | 10 | VectorLSQ:75 `flowNum(uop)` = the **static** per-uop count (still-valid referent) |
| `is_fence_store` | 5 | 0 | 4 | 1 | Block:265 — a **frozen v1 port argument**, still carried verbatim by §3.1's freeze; the dual-class *encoding* is what §11 dissolved |
| `tlb_miss` | 9 | 0 | 9 | — | RAW:21/44/113 all strike field + suppressor (G-1 iii) |
| `LRQSize == VLQSize` | — | 0 | — | — | Block:163/:241 supersede (I12) |
| `rar_reg` | **40** | **1 live + 1 stale-wording** | 36 | — | `LSQv2_LoadQueueReplay:28` (**live**, CC-3); parent:274's "= 1 occurrence" census is itself false (actual 3) |
| `sc_released` / `non_spec_release` | 22 / 22 | 0 | 22 | — | all retirement notes; but VSQ:261's "`grep … here = 0`" census is false (10 occurrences) — see E |
| `possible_load_violation` | 6 | 0 | 6 | — | — |
| `reqNum` | 12 | 0 | 8 | 4 | Block:79/RAW:24/VSQ:226 use it only in "VSQ ids carry no `reqNum` skew" |
| `lsqIdxStart`/`lsqIdxEnd` | 4 / 4 | 0 | 8 | — | — |
| "parked uop holds its entry" (visibility) | — | 0 | — | — | Block:487 carries the F-32 narrowing ("'failing' here means never-completing only"), but `VirtualLoadQueue:196` still **cites it as un-narrowed** → stale cross-family claim (see E) |
| role-6b load park | — | 0 | 12 | — | struck in Block:80/:387/:514/:657/:674 |
| `credit_return` (VSQ-computes form) | 42 | 0 | 42 | — | every hit states the §15 R1 PSQ-computes ruling or the struck payload |
| `W6` (cited row) | 4 tokens | 0 | 4 | — | all quoted history (verified above) |
| `sq_phys_idx` for a PSQ/ORB **entry** id | — | **0** | — | — | PSQ:33/StoreUnit:29 state the structure-qualified `ps_idx`/`orb_idx` split explicitly |
| `state_psq_credits` | 10 | 0 | 10 | — | parent:95 keeps the row struck |
| `st_addr_ready_ptr` | 10 | **1** (CONTEXT) | 9 | 0 | `CONTEXT.md:621` (an "Avoid" line using the retired spelling) |
| `VLD-NSQ` | 5 | 0 | 5 | — | — |
| "RAW registration eligibility" (I16 struck site) | 13 | 0 | 8 | 5 | RAW:151 / LRQ:118 use it as the **frontier** test, which G-5/H12 retain |
| marker-bundle / Q-2(b) | 4 / 5 | 0 | all | — | — |
| `set_canWB` / `updateLFST` / `wakeup(sq_idx)` / `up_bc_contribute` / `mark_range_committed` | 2/18/3/2/6 | 0 | all | — | near-miss rename sweep is clean; the residuals are strike notes |
| **any `[g-N]` presented as OPEN** | — | **≥ 15 sites** | — | — | parent:94/:139/:156, PSQ:175/:317, VSQ:9/:269/:271/:279, StoreSetCL:20/:25/:149/:182/:184, MB:209–213, TB:107 → **CC-1/CC-6/CC-13/CC-14** |

**Net:** 8 live stale hits (5 in CONTEXT.md, 1 `rar_reg` at LRQ:28, ≥15 open-flag presentations counted separately). The ADR's clean-sweep claim holds for the **15 specs** on the field-name terms and **fails** on (a) the vocabulary authority, (b) the flag-openness dimension.

---

## DELIVERABLE C — SHARED-NAME CONTRACT (one definition per identifier)

| Identifier | Definition sites (working tree) | Verdict |
|---|---|---|
| `uop_id = (entry_id, uop_idx)` | Block:41 (§0 "the ONE definition"), Block:24/:34/:346/:362/:514/:522/:668/:678, StoreUnit:29/:55/:98/:164/:192/:262, StoreSetCL:17, VSQ:40/:77/:162, VectorLSQ:6/:12/:28/:55/:70/:101/:188/:219/:229, LoadUnit:95/:107/:297, PSQ:23, MB:46/:98/:191/:192, parent:77, TB:61/:64/:79/:107 | **AGREES set-wide.** The architectural pair is everywhere named `(rob_idx, uopIdx)` and is *distinct* from `uop_id`; CONTEXT.md carries **no** `uop_id` record at all (grep = 0) — the vocabulary authority has not absorbed the resolution (LOW, self-containment of the authority, not of the specs). |
| `sq_phys_idx` = the VSQ id (one key space) | Block:46/:292/:376, PSQ:33/:40/:318, StoreUnit:29/:101/:146/:296, parent §3.7, VectorLSQ:113 | **AGREES**; PSQ:33/StoreUnit:29 both forbid the `ps_idx`/`orb_idx` reading. Flag-status seam on the confirmation is CC-14. |
| `sq_snap` = VSQ id taken **before** own reserves | Block:47/:79/:502/:673, parent §3.7 #2:187 + W18a:74, LoadUnit:23, RAW:18/:43, VSQ:15/:226, CONTEXT:683-686 | **AGREES.** |
| `ps_idx` / `orb_idx` = entry ids, never ages | Block:46 (`PsIdxW`/`OrbIdxW` width rows :123/:124), PSQ:33, StoreUnit:29/:82/:121 | **AGREES.** |
| Frontiers — **five** | `st_addr_ready_frontier` Block:379/:582, StoreSetCL:123/:166; `drain_frontier`; `visibility_frontier`; `retire_ready_frontier` (parent:152, G-3); `data_ready_frontier` (parent:153, Block:380, LRQ:53) — parent §1.2a:38 and §3.4:145 both state "the count is FIVE" | **AGREES** except VSQ §7:237 ("four pointers" — CC-16) and LRQ:25's "consumes four of the five" (correct). |
| `free_credits` / `PSQCredits` — single owner | Block:167/:235, PSQ:76 (init `PSQSize + ORBSize`), LQSupport:18/:41, parent §2:95 (struck FF) + §3.1 #2:112 | **AGREES (§12 R2 applied).** |
| `nsLsElem` / `psLsElem` | Block:63/:491/:563/:227, VSQ:18/:95/:219, PSQ:16/:40/:199, parent:109, LQSupport:41/:133 | **AGREES** except parent:175 + CONTEXT:624/:712 (CC-4/CC-5). |
| `allValid` | Block:42 (`:= addrValid ∧ dataValid`), Block:680 (the "used with no definition anywhere" retirement row), PSQ:149/:163, StoreUnit:144/:181, VSQ:124 | **AGREES — defined once, consumed consistently.** |
| `uop_drained` | parent:78 (W20) = PSQ:56 = VSQ:48 = StoreSetCL:49 — identical `(tid, vsq_id)` | **AGREES.** |
| `generation_alloc` returns `lrq_idx` per cflow | LRQ:39 (§1.1) / :210 (`[(lq_idx, lrq_idx)]`), LoadUnit:38/:71/:99/:117/:254/:285, Block:627, parent:60 | **AGREES (R3 amendment fully landed).** |

No term in this census is *undefined* set-wide, so no BLOCKER-class self-containment finding on this axis; the only authority-level gap is the absent `uop_id` record in `CONTEXT.md` (LOW).

---

## DELIVERABLE D — NUMBER RECONCILIANCE (every occurrence vs the ruled value)

| Ruled value | Occurrence check | Verdict |
|---|---|---|
| banks = `VLENB` (16/32/64) | Block:145/:182, PSQ:15, MB:48, TB:20/:79 | **agrees** |
| `bankaddr` = `log2(64/VLENB)` = 2/1/0 | Block:151 (`BankAddrW`), PSQ:15, MB:48 | **agrees**; no hardcoded 2-bit instance found |
| one dcache beat per cflow | Block:33 (×2), PSQ:11/:15/:244, LoadUnit:11/:72/:116/:125/:251, VectorLSQ:107, TB:9/:20/:79 | **agrees** — *except* the ruled cross-line **load** pair, which is one cflow / two beats (LoadUnit:181) → CC-12 |
| `PSQCredits = PSQSize + ORBSize` at init | Block:167/:235, PSQ:76, LQSupport:18/:41 | **agrees** |
| `PSQSize = 4·MaxFlowNum` | Block:183 (+parity 64) | **agrees** |
| `ORBSize = PSQSize/4` | Block:166/:184/:190/:230, §2.4:219 (=4), PSQ:9 | **agrees numerically**; the same :166 row also still asserts "independent of `PSQSize`" → CC-17 |
| `NSQSize = MaxFlowNum` (16) | Block:168/:190/:219, parent §3.6 #4:178 | **agrees** |
| `VecUopEntries = uopNum_max = 8` | Block:148/:171, VectorLSQ (B-10 rows), §2.4 | **agrees** |
| `LRQSize ≥ MaxFlowNum` | Block §2.6:228, §2.2:163/:185 | **agrees** |
| `MB ≥ 8` | Block:169/:188/:229 | **agrees** |
| `K = DcacheWritePorts` | Block:205/:495/:562, parent:65, PSQ:159/:260, StoreUnit:17, VectorLSQ:147, TB:77 | **agrees** |
| `DTLBPorts = 7` + **named requester census** | Block:206 (LoadPorts 3 + storeAddrPorts 2 + VStoreAddrPorts 1 + entry-driven 1 = **7**), Block:240, parent:79/:85, StoreUnit:66/:177/:295 | **agrees — the 7 requesters are individually named and sum to 7** (the prior 5-vs-7 defect is closed; the former `5` survives only as a struck value in parent:85/Block:206) |
| `FlowIssueRate = 1` | Block:212, parent:60, LQSupport:33/:150/:154, LRQ:40 | **agrees** |
| `LFSTEntries = 2^SSID` | Block §2.6:231, §2.2:173, StoreSetCL:30/:65/:66 (`SSIDW = log2(LFSTEntries)`) | **agrees** (64 / 6 bits both sides) |
| StoreSet sizes 1024 / 64 / 8192 / 250000 | Block §2.2:172–175; StoreSetCL cites Block by name only (:24/:65/:66/:68/:69) | **agrees** (single-source honoured) |
| scalar store `nsLsElem = 2` | Block:32/:63/:227/:491/:563, parent:109, VSQ:18/:95/:219/:242, PSQ:16/:290 | **agrees — except parent:175 "1-credit reservation" (CC-4) and CONTEXT:624/:712 (CC-5)** |
| scalar load `nsLsElem = 1` | **stated nowhere.** No load-side `nsLsElem` exists set-wide (Block §2.1's `nsLsElem` is store-credit only; loads reserve VLQ+MB slots — Block §3.5(a) #2:345) | **missing-where-load-bearing (LOW):** the brief's "scalar load nsLsElem = 1" is superseded by §6a's "1 flow = 1 cflow = 1 LRQ entry"; no spec states that the load side has no credit field, so an implementer looking for it finds only absence |
| `write_addr` slot arity ≥ `psLsElem` worst case | PSQ:40 (`slots: [...]`) + PSQ:122/:256 ("one uop's whole cflow set, up to `MaxFlowNum` = 16 slots, **not** `storeAddrPorts+VStoreAddrPorts`"), StoreUnit:67/:121/:131 | **agrees both sides** |
| `LMUL×(nf+1) ≤ 8` operand contract | **the literal appears nowhere** (grep over 15 specs + ADR = 0). Equivalent binding exists as Block §2.1:147's `uopNum = clamp(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), {1,2,4,8})` + §2.6:553's totality assert | **agrees in clamped form; the literal ≤ 8 operand inequality is MISSING (LOW)** |
| `alloc_width = MaxFlowNum` | LQSupport:33/:150/:154, LRQ:40/:104/:166/:236/:240/:252, parent:60, Block:212 | **agrees** |
| `VStdEntries` bound named in Block §2 | Block:170/:189, StoreUnit:164 | **agrees** |

---

## DELIVERABLE E — ADR STATUS-LINE AND POSITIVE-CLAIM AUDIT

**Status line, clause by clause (verified against the working tree):**

| Claim | Verification | Verdict |
|---|---|---|
| "ALL SECTIONS APPLIED to the 15 `LSQv2_*` specs" | §18 g-9 not applied in StoreSetCL body (CC-1); §19 g-7/g-10 not applied in parent §2/§3.3/§3.4, PSQ §3.4/§8, VSQ §0/§8 (CC-6) | **FAILS** |
| "**ZERO OPEN FLAGS**" | ≥15 live open-flag statements (B, last row) + MB §8:225 registers a **new** follow-up item + `[g-14]` open in VSQ but closed in PSQ/StoreUnit | **FAILS** |
| "Every spec file is verified LF-only (`CRLF = 0`)" | `grep -c $'\r'` on all 15 → **0 in every file** | **HOLDS** |
| "with its §0–§9 heading structure unchanged" | `## `-level heading sets are **identical to `f06637c911`** for all 15 files (diff of `git show` vs HEAD = empty). But only `LSQv2_Block_Spec.md` has ten `##` sections (§0–§9); the other 14 have nine (§0–§8) | **HOLDS in substance; the wording over-describes the 14 sub-block specs** |
| "three defects the per-file waves missed: RAW `vsq_id` half-application" | RAW:110/:129 now key the age compare on `S.vsq_id`/`entries[i].sq_snap`; parent W4b:80 states the re-key | **HOLDS (fixed)** |
| "three nonexistent-`W6` citations" | only 4 bare-`W6` tokens remain, all quoted history (LRQ:28 ×2, parent:60, parent:250) | **HOLDS (fixed)** — the *next* citation defect is the six dangling "parent §1.2" cites (CC-8) |
| "parent `W6a` kept a `rar_reg` member" | parent:60 now reads "**no `rar_reg`: DELETED by ADR §17 `g-L13`**" | **HOLDS (fixed)** — but its twin LRQ:28 is live (CC-3) |
| "a fourth … parent nsLsElem" | parent:109 reads `nsLsElem = 2` | **HOLDS (fixed)** — **the fifth of exactly this class is parent:175** (CC-4), plus CONTEXT:624/:712 |

**Positive claims inside the specs that the text does not prove (each re-grepped):**

| Claim | Reality | Row |
|---|---|---|
| parent:274 "`grep rar_reg` in this file = **1**, and that one occurrence is a **quoted ABSENCE** in the W6a payload list ('`rar_reg = None` at birth')" | parent has **3** occurrences on 2 lines (:60, :274 ×2), and the string `rar_reg = None` occurs **0** times — :60 reads "no `rar_reg`: DELETED" | false count **and** fabricated quote |
| VSQ:261 "`grep sc_released`/`non_spec_release` here = 0" | 10 occurrences in VSQ (:9, :168, :261, :276) — the self-falsifying-literal trap LQSupport:59/146 explicitly documents as unsatisfiable | false as written |
| PSQ:310 / RAW:217 "`grep rar_reg` here = 0" | 1 occurrence each — the note itself | false as written (intent correct) |
| PSQ:218 "The PSQ holds **no `rob_idx`** (0 occurrences in this file)" vs RAW:215 "(`grep rob_idx` = **2**, both in prose describing the absence; `grep pc` = 0 — verified this pass)" | PSQ: 2 `rob_idx`, 0 `pc` — RAW's census is right, PSQ's "= 0" is the falsifiable form of the same fact | two files state the same census incompatibly |
| Block:678 "`lq_idx_of` = **0 occurrences set-wide**" and "the load-side bridge … does not exist" (presented as a live architect choice) | 8 occurrences set-wide, and §16 `g-L15`/§17 `g-V5` **ruled** the carrier (parent W21/§3.7 #7; Block:360/:383) | stale + false count (CC-7 adjacency) |
| Block:215 "Residual flag: VectorLSQ's §8 #6 still labels this 'ruling pending'" | VectorLSQ:231 already removed it | false cross-file accusation (CC-15) |
| `VirtualLoadQueue:196` "residuals … (i) MB §1.2 tuple must gain `lq_idx`; (ii) **Block §6.1 step 6** … must take the same F-32 narrowing" | MB:57 carries `(tid, [(lq_idx, rob_idx)])`; Block:487 carries "(F-32 narrowing)" | both residuals already landed — the VLQ cross-family note is stale |
| parent §6:246 `test_wrow_census.py` "each suffixed row sits beside its base row" | W4a/W4b are at :79/:80, W4 at :58 | assertion false against its own file (CC-11) |
| "verified/proven/cannot/guaranteed/by construction" corpus | sampled across all 15; the load-bearing ones checked here (§12 R2 single-owner, §13 liveness, R4 no-alias → Block §2.2:187 restates the ring-distance condition, G-1 carve-outs, `allValid`) hold. `LRQ:244` and `LQSupport:59/146` are the two places the set *already* states the correct "live-use, not zero-occurrence" property | the four `= 0` census claims above are the failures |

---

## Prior-review findings: fixed or not (the four the ADR claims)

| Prior finding | Claimed fixed by | Still live at HEAD? | Evidence |
|---|---|---|---|
| RAW `vsq_id` half-application | §14 G-1 AMENDMENT + last pass | **No** (fixed) | RAW:110/:129; parent W4b:80 |
| three `W6` citations | last pass | **No** (fixed) | only quoted-history tokens remain |
| parent `W6a` stale `rar_reg` | last pass | **No** in parent; **YES in its twin** | parent:60 fixed; `LRQ:28` live → **CC-3** |
| parent `nsLsElem = 1` | §19 | **No** in §3.1; **YES in §3.6** | parent:109 fixed; parent:175 "1-credit reservation" → **CC-4** |

## Cross-family claims this family makes about another family's spec

| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
| parent:139 "the PSQ … carries the residual as **[g-11]**" | PSQ §8 | **False** | PSQ:319 "~~[g-11]~~ — CLOSED, FULLY RETIRED" |
| parent:274 rar_reg census | itself | **False** | 3 occurrences, quote absent |
| parent:194 "VSQ §1.2's `uop_drained` input row is the consumer" | VSQ §1.1/§1.2 | True | VSQ:48 (input row), VSQ:103 |
| Block:215 "VectorLSQ §8 #6 still labels this ruling pending" | VectorLSQ | **False** | VectorLSQ:231 |
| VLQ:196 residuals (i)+(ii) | MergeBuffer, Block §6.1 | **Both False (already landed)** | MB:57; Block:487 |
| PSQ:323/StoreUnit:82 "W4a … carries site 3's formal attribution" | parent W4a/W4b | **Contradicted** | parent:79 vs :80 → **CC-2** |
| StoreSetCL:149 "the ADR rules the register's existence only … [g-9] remains open" | ADR §18 | **False** | §18 names bit 9 of `0x5C2`, reset 0 → **CC-1** |

## Items checked and found clean (so the main agent does not redo them)

CRLF = 0 in all 15; `##`-section sets identical to `f06637c911`; bare `W6` = quoted history only; `uop_id`, `sq_phys_idx`, `sq_snap`, `ps_idx`/`orb_idx`, `allValid`, `uop_drained`, `free_credits`/`PSQCredits`, `generation_alloc`'s `lrq_idx` return agree on both sides at every cite; W20/W19b/W4b/W18a/W18b/8b name-and-payload seams clean; `FlowIssueRate`/`alloc_width`/`k ≤ MaxFlowNum` triple applied at all three sites; DTLBPorts census = 7 with 7 individually named requesters; `K = DcacheWritePorts`, banks, `BankAddrW`, StoreSet sizes, `LFSTEntries == 2^SSID`, `write_addr` arity all consistent; supersession clean for `uq_pending`, `xhold` (specs), `memory_type2`, `ByteMaskW`, `vec_inactive`, `st_data_ready_vec`, `set_can_wb_range`, `promoted(`, `reg_offset`, `tlb_miss`, `sc_released`/`non_spec_release`, `possible_load_violation`, `lsqIdxStart/End`, `credit_return`, `VLD-NSQ`, marker-bundle, `state_psq_credits` (all hits are notes); `set_canWB`/`updateLFST`/`wakeup(sq_idx)`/`up_bc_contribute`/`mark_range_committed` near-miss sweep clean; parent's "the word four must not qualify the frontier set" holds in the parent itself (ordinal "fourth" only).

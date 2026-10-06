# Block family review — LSQv2 spec set (2026-10-06)

**Files reviewed:** `block_spec_cl/LSQv2_Block_Spec.md` (617 lines) — plus, as *cited* by it and for the
cross-family half of this assignment, all 14 other `LSQv2_*` specs (read-only, grepped and spot-read at
HEAD).
**Authority read:** `superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` (§1–§14, full) ·
`superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` (Status line + §4.4/Gate-2 table) ·
`superpowers/o3_execute/CONTEXT.md` (LSQv2 sections, spot) · `reviews/audit_2026-10-04-gate2-consolidated.md`
(the gap register incl. its post-2026-10-06 section) · `reviews/response_2026-10-06-lsqv2-closure-reviews.md`
(§2, §5a/§5b) · `reviews/review_2026-10-06-lsqv2-spec-set-closure.md` + `…-closure-review.md` (the five
closure reviews' Block-side findings) · `fixlog_2026-10-05-gateABC-block.md` · `fixlog_2026-10-06-textpass-block.md`
· the four sibling fixlogs (P/S/L/V) for the cross-family claims this file makes.

## Verdict

1. **FAITHFULNESS — good.** Every ADR 0043 §12 R1–R4, §13 R5/R6 and §14 G-1/G-2/G-3/G-5/G-6/G-7/G-8/G-11/G-12
   ruling with a Block-side site is present, at the right site, with the ruled content, and each is
   cross-referenced from a §8 per-ruling table. §14 G-4/G-9/G-10/G-13 are correctly declared to have no
   Block-side site (§8:601). No ruled-but-absent mechanism found. One over-claim: §7's sweep (c) is stated as
   failing for *six files with local `IdxW` definitions*, which is no longer true (BLK-03), and §7 (c)'s
   *pass condition* cannot be met by the file's own §2 table.
2. **SUPERSESSION — clean for the named retirement list.** I re-grepped every term on the brief's retired list
   and every other term the fixlogs claim retired. All hits are strikethrough rows, "superseded/retired"
   notes, or `~~…~~` tombstones. The four terms the P-family log claimed were live (RAW `tlb_miss`,
   VLQ `all older store addresses are ready`, the parent's `visibility` row, PSQ `visibility`/`check`) are
   genuinely fixed at HEAD (RAW:21→105 now strikes the suppressor and states the G-1 deferred fire; RAW:94 and
   RAW:40 now key on `visibility_frontier`; RAW:57 demotes `st_addr_ready_frontier` to an input this spec "NO
   LONGER uses"). §0 `I12`, §0 `uop_id`, §3.1, §6.4a, §8 are the only live-text sites for their struck
   predecessors, and each carries an explicit supersession note. **No live stale text found in the Block
   spec** except the one I17 defect in BLK-01, which is a *pre-R5 re-scoping residue* rather than a retired
   token.
3. **CONSISTENCY — one real intra-file defect, plus spelling-level nits.** BLK-01 (`I17` keeps the pre-R5
   `is_not_before(frontier, sq_snap)` form for `C_SMF`/AMO-DRAIN while `I18`/§3.6/§6.4 place promotion on the
   `visibility` frontier), BLK-05 (`hasException`, sole divergence), BLK-06 (the barrier clause's frontier
   attribution). The §0 two-key-list fix is real: `uop_id := (entry_id, uop_idx)` vs the architectural
   `(rob_idx, uopIdx)` are now *both* stated with their roles and the `*_id_of()` bridge, and no site
   equates them (`grep 'uop_id\s*[:=]\s*\(rob_idx'` = 0 set-wide).
4. **SELF-CONTAINMENT — the weakness.** The Block spec cannot carry its own arguments: `is_not_before`/
   `is_before` are used ~55 times set-wide (10 in Block) with no definition anywhere in the Block spec, the
   sub-block set, or the ADR (BLK-02); §7 sweep (c) proves three symbols are cited to §2 that §2 does not
   declare (BLK-03). Its authority role is otherwise **well founded**: every `Block §X` section the 14
   families cite actually exists and says what the citing sentence claims — I checked the citation set for
   §0, §2, §2.1–§2.6, §3.5, §3.6, §4, §5, §6.1–§6.7, §7, §8 and found no section-number error and no
   content mis-attribution (see the cross-family table).
5. **COHERENCE — holds.** The two axes the assignment names are both correctly stated and mutually
   consistent: ADR §12 R2 makes the parent read PSQ `free_credits` combinationally (§0:39, §2.2:160, §2.6:206)
   while the PSQ is the single storage site and every mutator is PSQ-side — no same-cycle write/read of one
   FF; R3's generation-time allocation is stated as the atomic combined prealloc `free_count ≥ k`
   (§7:500). The I18 liveness argument (ORB has no D-Cache interface ⇒ promotion is the only path ⇒
   promote-oldest keeps the frontier advanceable) is stated with its base case, and §6.3's `sq_snap`
   pre-own-reserve proof is stated with its two preconditions rather than asserted. No cycle, no rule pair
   that cannot both hold.

## Ruling → spec coverage table

| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
| §12 **R1** `sq_snap` = pre-own-reserve VSQ frontier; empty forward window *proven* | `LSQv2_Block_Spec.md:47` (§0 row), `:452–456` (§6.3 proof + the two preconditions), `:333` (Q-5′ stamp), `:498` (test obligation) | Yes | The `pair_vsq_ref`/I16 guard is explicitly retained as the general rule, per R1's last sentence. |
| §12 **R2** PSQ owns `PSQCredits`; parent reads combinationally, no FF | `:39`, `:160`, `:206`, `:471`, `:499` | Yes | `state_psq_credits` deleted (parent:86); single-owner sweep (b) at `:517` states the pass condition. |
| §12 **R3** LRQ allocates at generation; s3 `enqueue` = replay re-enqueue | `:73` (I12), `:156`, `:361`, `:435`, `:500` | Yes (cross-ref) | Block names it; the mechanism is LRQ/LoadUnit's, correctly deferred (`:549`). |
| §12 **R4** RETIRE vs FREE/DEALLOC as two events | `:57` (`canWB`), `:261` (retire-key note), `:444–446`, `:474`, `:550` | Yes | `state_dealloc_ptr` is the named carrier (`:446`); the old `state_deq_ptr` is gone from Block. |
| §13 **R5** visibility condition unified; subsumes addr-ready | `:79` (I18), `:48`, `:339`, `:435`, `:464`, `:558` | Yes | Registration **and** release both keyed on `visibility`; §6.1 step 4's old addr-ready口径 is fixed (`:435`). |
| §13 **R5** row-6b park REPLACED; repair = RAW nuke | `:79`, `:323`, `:436`, `:464`, `:561` | Yes | Block's §8 struck table states the park is struck and forbids re-introduction. |
| §13 **R1 AMENDED** retire = `executed` ∧ PSQ-resident ∧ check-complete | `:49`, `:57`, `:65`, `:444`, `:474`, `:560` | Yes | Both added conjuncts named; the P0–P3 rationale stated. ORB-no-drain liveness invariant carried at `:79`, `:473`, `:562`. |
| §13 **R6** `SEGMENT ∧ nf = 0` hard raise | `:563` (§8 row, cross-ref to VectorLSQ §3.1 #1) | Yes (cross-ref) | VectorLSQ:85–89 is the home and is correct. |
| §14 **G-1** third RAW fire site + `has_exception` carve-out | `:57`, `:444`, `:471`, `:486`, `:505`, `:591` | Yes | Three fire sites listed at `:471`; "replacing (not duplicating) the pre-TLBI slot, once per (cflow, epoch)". |
| §14 **G-2** `VLENB` beat + bank map; D-Cache width = `VLEN` | `:146` (`ElemDataW`), `:178`, `:249–250`, `:276`, `:418`, `:592` | Yes | `[g-5]` closed; the register lists `g-5`, `g-5a`, `g-18` closed by G-2. |
| §14 **G-3** `retire_ready` 4th frontier | `:48`, `:49`, `:207`, `:335`, `:444`, `:474`, `:593` | Yes | 12 occurrences; `[g-R5-facts]`/g-dealloc-source closed; parent §3.4 row added. |
| §14 **G-5** I16 = match sites only | `:77`, `:594` | Yes | Title now "match-site only, two sites"; `grep 'three match sites'` = 0. |
| §14 **G-6** nuke = squash + refetch; two replay kinds | `:323`, `:436`, `:464`, `:595` | Yes | `grep 'stored VA\|stored resolved'` = 0 in Block. |
| §14 **G-7** `tlb_walk_done` split (two carriers) | `:272`, `:335–336`, `:486`, `:596` | Yes | Both carriers named; the "epoch/event pulse" wording is gone from Block. |
| §14 **G-8** `promoted(block_ref)` → `visibility` | `:78` (I17), `:339`, `:597` | Yes, with one residue | Block carries **no** live `promoted(...)` token (1 hit = the §8 delta row). The residue is BLK-01: I17:78 still routes `C_SMF` through `st_addr_ready`, not `visibility`. |
| §14 **G-11** load record frees at `execute_vec_load` accept | `:210`, `:471`, `:507`, `:598` | Yes | §2.6 split into two statements (store / load); both branches of `test_uop_record_free.py` named. |
| §14 **G-12** ordering marks on the parent's pending table | `:337`, `:464`, `:599` | Yes | `VecLSQUop` stays shape-only; LoadUnit §1.1's attribution note is corrected (LoadUnit:283). |
| §14 **G-4/G-9/G-10/G-13** — no Block-side site | `:601` | Correctly declared | Verified: no Block text asserts a RAR-lifetime, credit-composition or high-side-Nack mechanism. |
| `fixlog_2026-10-06-textpass-block.md` §3 "G-2 … the `[GAP g-5]` flag is closed" | `:146` | Yes | `g-5` appears only inside the closed-form `ElemDataW` row + §8's G-2 entry. |

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| BLK-01 | MEDIUM | `LSQv2_Block_Spec.md:78` | **I17 still states the pre-R5 frontier set for `C_SMF`.** The row says "`C_ST`/`C_SMF`/`C_MA`/AMO-DRAIN arithmetic is `is_not_before(frontier, sq_snap)` over VSQ ids", while `I18:79`, `§3.6:339` and `§6.4:464` place promotion on `visibility` and `§8:597` records that G-8 folded `promoted(block_ref)` into it. The concrete divergence: a PSQ-resident store whose RAW check is in flight satisfies `st_addr_ready` but not `visibility` — so an I17-only reader clears a `C_SMF`/AMO-DRAIN wait up to 3 cycles early. (G-3's `retire_ready` deliberately carries both conjuncts, which is how the analogous hazard was handled for the retire gate.) The two frontier rows *are* correctly separated in `§0:48` and `§0:79`. | ADR §14 G-8; ADR §13 R5 | In `I17:78`, split the operand: `C_MA` waits on `st_addr_ready`; `C_ST`/`C_SMF`/AMO-DRAIN wait on `drain ∨ visibility` (the I18 condition), and C_SMF's second disjunct is the frontier whose advance promotion produces. |
| BLK-02 | MEDIUM | `LSQv2_Block_Spec.md:78–79` (uses); whole-file/§0 (absence) | **The vocabulary authority does not define its most-used predicate.** `is_not_before`/`is_before` occur ~55 times across the 15 specs (Block 10, RAW 18, LRQ 13, PSQ 4, parent 3, LoadUnit 3, VLQ 2, VSQ 2, LQSupport 1, RAR 2) and are the operands of I17, I18, all four frontier tests and every AMO-DRAIN/C_ST/C_SMF gate. There is **no definitional occurrence** in the Block spec, in any sub-block spec, or in ADR 0043 — the nearest statement is `LSQv2_LoadQueueReplay_SubBlock_Spec.md:133` ("The frontier comparisons are cyclic half-range (ADR 0042 discipline) over VSQ-id / VLQ monotone counters"), i.e. in a *consumer* file, not in Block §0. The `closure review` §5 records this as BLK-15 without severity. | ADR §10; ADR 0042 §(half-range rule) | Add one §0 row: `is_before(a, b)` ≡ `0 < ((a − b) mod 2·VSQSize) < VSQSize` (ADR 0042's wrap-aware half-range form), `is_not_before(a, b) := ¬is_before(a, b)`, both over VSQ ids unless a site names another counter; cite LRQ:133 as the consumer that already says this. |
| BLK-03 | MEDIUM | `LSQv2_Block_Spec.md:518` (sweep c), `:119–125` (§2 table), `:166–187` (§2.3) | **`§7` sweep (c)'s pass condition cannot be met, and its measurement is stale — with two symbols Block itself asks the families to rely on.** Block §3:222 declares "no `LSQv2_*` spec may carry a local `...IdxW` definition" and (c) sets the acceptance test as "*the set of declared `IdxW` symbols equals the set of used ones*". At HEAD: (i) the measurement text is stale — `grep` finds **0** files with a live local `IdxW = ceil(log2(…))` (the six were removed by the P/S/V passes), so "FAIL — six files still carry local forms" is wrong; (ii) the pass condition is still **unmet** because three used symbols have **no §2 row**: `RarIdxW` (6 uses), `RawIdxW` (4 uses) — both *cited to Block §2* by RAW:34 and RAR:32 ("`RawIdxW` is `IdxW(RAWSize)` by the Block §2 formula — **its row is not yet in Block §2's width table**") — and `ROBIdxW` (1 use, cited "Widths per Block §2" at StoreSetCL:29). `grep '\`ROBIdxW\`'` in Block = 0. (iii) (c)'s check "join against the register" is unsatisfiable for these two: the register's new-item list (audit_2026-10-04-gate2-consolidated.md:77) names "the `RawIdxW`/`RarIdxW` Block §2 width-home rows" as a bare descriptor with **no g-ID**, and the union-of-g-IDs enumeration leaves `g-22` no free slot, because (iv) `g-22` is **doubly allocated** — the register reserves it for the RAW fire's exactly-once rule (register:77; also PSQ:294 and the S fixlog:71) while the P fixlog:70 allocates it to the StoreSet predictor sizes (also StoreSetCL:185). **§8's struck-row table — the row the assignment asks me to audit for honesty — carries no row for any of this.** | closure review §5 "citation debt"; ADR §11 (credit-metered sizing names `LRQ`, not `RAW`/`RAR`) | (a) Add the two §2 rows `RarIdxW = IdxW(RARSize)` / `RawIdxW = IdxW(RAWSize)` and a `ROBIdxW` row or an explicit "core-width, not owned here" declaration; (b) re-measure (c) honestly ("0 files carry a live local form; 3 cited symbols remain unhomed") and add the "declared set == used set" failure as an open item; (c) give the width-home work its own `[g-NN]` and renumber the P-family's StoreSet-size item off `g-22`; (d) add a §8 struck row. |
| BLK-04 | LOW | `LSQv2_Block_Spec.md:519` (sweep d), `:585` (§8 measured-status row) | **Sweep (d)'s and the §8 row's measured numbers are stale.** §8:585 records "(c) and (d) marked FAIL with the reason"; (d) is stated as PASS is not claimed, so the FAIL is *correct*, but §8:585's provenance counts are stale after the sibling passes: `LqIdxW` is now 4 set-wide (Block:130/581/585 + **VLQ:188**), not the "5" of the textpass measurement, and "bank map" is now **44** across ten files (Block 8, LoadUnit 15, MergeBuffer 6, PSQ 3, VectorLSQ 3, LRQ 2, parent 1, TestbenchInjection 1, StoreUnit 1) — the fixlog's "35" is stale too. Since `LqIdxW` and "bank map" are the *naming* rows of this vocabulary authority and the VLQ:188 hit ("the `LqIdxW` → `LQIdxW` spelling") is the only live-text mention of the deprecated form, the acceptance test for the L4 sweep is not yet met set-wide. | `fixlog_2026-10-06-textpass-block.md` F-33/F-64 | Restate (d)'s measured status with a re-measured count and name VLQ:188 as the one live-text `LqIdxW` occurrence the L pass did not convert to a strike note. |
| BLK-05 | LOW | `LSQv2_Block_Spec.md:482` | `hasException` is the **only** occurrence of that spelling in the set; the sibling specs use `has_exception` uniformly (PSQ 22, StoreUnit 10, VSQ 5, Block 9 elsewhere, RAW 3, parent 2). The same sentence already uses `addrValid`/`dataValid` in camel case, so the field is being named in the PSQ's own ctrl spelling while the exception flag is not — one name, two spellings, and this is the codex file. | `fixlog_…-textpass-block.md` §5 CS-8 (the precedent for exactly this class of fix) | `has_exception`, per PSQ §2's ctrl table (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:98`). |
| BLK-06 | LOW | `LSQv2_Block_Spec.md:79` (I18) vs `:478` (§6.5 companion 2) | **The barrier clause is attached to two different frontiers inside one file.** §6.5 companion (2) says "**the addr-ready frontier** holds at `barrier ∧ ¬processed`", while I18's trailing parenthetical says "the visibility frontier **also** holds at a barrier VSQ entry until `barrier_processed`". The sibling specs put it on `st_addr_ready` and explicitly do **not** claim it on `visibility`: PSQ:199 (`st_addr_ready` "…also holds at a barrier VSQ entry until `barrier_processed`"), PSQ:200/§3.8 (`visibility` has no barrier clause), parent §3.4 (barrier clause on the `st_addr_ready` row only). An implementer reading I18 will add a redundant test to `visibility`; the frontier the gate actually uses is ambiguous. | ADR §10 companion (2) | In I18, say which frontier the clause lands on (the parent's and PSQ's choice is `st_addr_ready`) or state that Block's parenthetical is the `st_addr_ready` clause restated. |
| BLK-07 | EDITORIAL | `LSQv2_Block_Spec.md:123` (§2 width table) | `SsIdxW` is defined as `IdxW(VSQSize)` but is unused set-wide (`grep -w SsIdxW` = 0 occurrences outside the definition), and the SSID field it accompanies (`SSID` = 6 bits, StoreSetCL:29) is a used identifier with **no §2 row** — Block §2 declares itself "the single source of every constant" (`:113`). Whether §2 owns the StoreSet sizes is exactly the `[g-22]`-family question, so a reader cannot tell from Block alone whether `SsIdxW` is dead or whether the SSID width belongs here. | Block :113; `[g-22]` | Either delete `SsIdxW` as declared-unconsumed (the `ElemIdxW` row's treatment, `:143`) or add the `SSID` row it pairs with. |

**Severity summary:** BLOCKER 0 · HIGH 0 · MEDIUM 3 (BLK-01…03) · LOW 3 (BLK-04…06) · EDITORIAL 1 (BLK-07).

## Supersession grep audit

Re-run at HEAD over all 15 `LSQv2_*.md`. "Hits in family" = Block spec; "all-15" = the set-wide count, because
the Block spec's §8 stuck table's honesty claim is about the prose it retired and about what it tells the
families.

| Retired term | Hits in Block | All-15 hits | Classification | File:line |
|---|---|---|---|---|
| `vec_inactive` | 2 | 9 | Block: both strike notes. Set-wide: VSQ/PSQ notes = struck/note; **PSQ:102 `~~vec_inactive~~` struck-field row** — ok | Block:62, Block:565 |
| born-`vec_inactive` | (same) | 4 | Supersession note only | Block:62, 565 |
| `paddr2` | 2 | 11 | Block: strike note ×2; PSQ/StoreUnit: `~~paddr2~~` struck-field rows — ok | Block:276, 565 |
| `memory_type2` | 2 | 6 | Strike note (`F-62's fix direction is superseded`) | Block:276, 565 |
| `st_data_ready_vec` | 2 | 21 | Block: RETIRED note + §8 struck row. Set-wide: parent:146 `~~…~~` RETIRED; LoadUnit:88/141, LRQ:25/50/124/228 all "RETIRED (Q38)" notes — ok. **Live-consumer residue is `[g-L11]` (LRQ C_FF's data-ready wake), on the register** | Block:338, 565 |
| `set_can_wb_range` | 0 | 1 | PSQ:1 hit, in a strike/retire context — ok | — |
| `LRQ==VLQ` / `LRQSize == VLQSize` | 2 | 3 | Superseded rows/notes | Block:212, 565 |
| `numLsElem` (as a live count) | 3 | 4 | Block: :11/:19 inside `~~…~~`+`[SUPERSEDED]`, :37 a definitional gloss ("XS's `numLsElem` repurposed"). TestbenchInjection:1 = note — ok | Block:11, 19, 37 |
| `promoted(` (as a predicate) | 1 | 4 | Block: §8 G-8 delta row **only** — ok. LRQ:128/206/224: all inside "the phantom `promoted(...)` term is deleted" notes (G-8 applied in the LRQ pass) — ok | Block:597 |
| `reg_offset` | 1 | 6 | Block:32 "`reg_offset` is retired"; MB/VectorLSQ: strike notes — ok | Block:32 |
| `ByteMaskW` | 1 | 4 | Block:147 `~~ByteMaskW~~` SUPERSEDED row; LQSupport:58/145 strike/test notes — ok | Block:147 |
| `flowNum` (as a runtime count) | 7 | 9 | All uses are the **static** function `flowNum(vecMode, VLEN, EEW, nf)` (= `nsLsElem`), never a runtime count — a different, still-valid referent | Block:37,76,307 |
| `is_fence_store` dual-class | 1 | 2 | Block:236 — the **frozen v1 `insert_store` argument list retained verbatim**, not the CBO/FENCE dual-class; :263 explicitly says "no `fence_store` bit is produced" | Block:236 |
| `tlb_miss` (RAW payload) | 0 | 5 | RAW:21/105/144/174 all strike the field + §3.3 #4 suppressor (G-1(iii)) — ok; no live use | — |
| "keep-window" | 1 | 3 | Block:482 "the v1 positional 'keep-window' language is struck, M13"; parent:113/222 strike notes — **zero live uses set-wide** | Block:482 |
| "capped by `vl`-derived participation" | 0 | 0 | Fully gone | — |
| "dies with it" (visibility case) | 0 | 4 | LRQ:2 + RAR:2 (G-4's `rar_reg` lifetime, not the visibility case) — **the G-4 strike is still outstanding in LRQ:36/:86/:101**, which is the L family's file and is already a closure-review finding | — |
| "parked uop holds its entry" (visibility case) | 0 | 3 | parent:120 (NSQ, no credit), VLQ:86/192 (fault-park) — the still-valid referent; **no visibility-park use** | — |
| `reqNum` | 3 | 6 | Block: :59 `~~reqNum~~` SUPERSEDED, :78 "carry no `reqNum` skew", :565 struck list. RAW:22, VSQ:209, parent:18 all "no `reqNum` skew" reference notes — ok (a diagnostic reference to a retired term, not a use) | Block:59, 78, 565 |
| `StoreQueueMultiple` | 2 | 4 | Both inside `~~…~~` SUPERSEDED rows | Block:213, 565 |
| `lsqIdxStart`/`lsqIdxEnd` | 2 | 4 | Superseded rows/notes | Block:60, 304 |
| `st_addr_ready_ptr` | 1 | 7 | Block:519 — inside sweep (d)'s text describing the third spelling as struck (a **mention**, the term it audits). StoreSetCL:119/159/174/175 strike notes — ok. **Live use: none.** | Block:519 |
| `state_deq_ptr` (in Block) | 0 | 5 | All 5 remaining hits are VLQ's own field — the correct owner; Block now says `state_dealloc_ptr` | — |
| "loop-end ∧ all-STA-acked" | 2 | 5 | Block: :209 ("is struck — there is no loop"), :576 §8 struck row. VectorLSQ:189/201 likewise; LoadUnit:1 strike note — ok | Block:209, 576 |
| `vec_inactive` no-op-pop class | — | 2 | PSQ:165 DELETED note — ok | — |

Result: **zero live uses** of any retired term in the Block spec. The only live-text mentions of deprecated
spellings anywhere are `LqIdxW` at `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:188` (a VLQ prose sentence, not a
Block use) — BLK-04.

## Cross-family claims this family makes about another family's spec

Every row is a claim *written in the Block spec* about a sibling; I verified each at HEAD.

| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
| `Block:471`, `:576` "matching PSQ §3.6 verbatim" — ORB entries lacking address/data "prefer to stay **in the ORB**" | PSQ §3.6 | **Yes** | PSQ:169–187 §3.6 states the promotion-candidate rule with the same object; the Block row's missing-object defect (F-62) is genuinely fixed. |
| `Block:559` "§6.7 (the stale re-translation as a fire site)"; `Block:486` "A stale store cflow whose re-translation succeeds is also the **G-1 deferred RAW fire**" | PSQ §3.9 | **Yes** | PSQ:206–208 states the handler "fires `store_addr_writeback` for the entry's cflow slot, **once per (cflow, epoch)**", tagged with the new epoch — matches G-1(i) and Block's text. Owner W-row correctly flagged `[g-16]`. |
| `Block:596` "`LRQ §3.2`'s `C_SMF` row is the site that carries the wording and is aligned in the LRQ pass"; `Block:565` "the phantom `promoted(...)` term appears in no Block text" | LRQ §3.2 | **Yes (aligned)** | LRQ:128 now reads `is_not_before(drain, block_ref) ∨ is_not_before(visibility_frontier, block_ref)`; the 3 `promoted(` hits (LRQ:128/206/224) are all "the phantom term is deleted" notes. The claim was true as a *route*; the L pass landed it. |
| `Block:360`/`:549` "the registration/release keyed on the `visibility` condition … RAW §3.1 #1/§3.2 #1" | RAW §0/§1.1/§3.1/§3.2 | **Yes** | RAW:19 and RAW:22 state `is_before`/`is_not_before(visibility_frontier, sq_snap)`; RAW:40 (`register` payload), RAW:57 (`st_addr_ready_frontier` = "an input this spec **NO LONGER** uses as its registration/release key"), RAW:84, RAW:94, RAW:165 all consistent. The pre-R5 `§0` release clause the closure reviews flagged is gone. |
| `Block:561` "cross-refs: LoadUnit §3.4 (rowed struck)/§3.5, LRQ §3.2a, RAW §3.1 #1" | LoadUnit row 6b | **Yes** | LoadUnit:159 row `~~6b~~` with "**STRUCK (ADR 0043 §13 R5)**"; LoadUnit:158 row 6 "data available (**no other gate — the I18 visibility gate is STRUCK**)". Row 5's D-Cache park correctly retained. |
| `Block:594` "LoadUnit §0, Parent W3 and ADR §4 align in their own passes" (G-5, I16 narrowed to two sites) | LoadUnit §0 / Parent W3 | **Yes (both aligned)** | LoadUnit:26 "MATCH-SITE-ONLY (ADR §14 G-5; the site set is TWO, not three) … 'RAW registration eligibility' is NOT a site and is DROPPED"; Parent W3:55 "the intra-uop guard's site is the RAW query P1 only — registration eligibility is the frontier test alone, ADR §14 G-5/H12". |
| `Block:337`, `:599` "the vector uop's ordering marks ride the parent's dispatch-latched pending table (G-12) … LoadUnit §1.1's attribution note names this table, not the `VecLSQUop`" | LoadUnit §1.1 | **Yes** | LoadUnit:283 "§1.1's `execute_load` note and §3.3 #1 now name the **parent's Q-5′ dispatch-latched pending table** as the carrier for **both** paths; the former 'the vector twin's ordering marks ride the `VecLSQUop` payload' attribution (F-19) is struck"; LoadUnit:200 agrees. |
| `Block:363` "**the `cflow-resident` / `raw-check-complete` retire-gate facts (§3.4)**" produced by the PSQ | PSQ §1.2/§3.4/§3.6 | **Yes** | PSQ:145 (`set_can_wb` fires only when all three conjuncts hold) and PSQ:163/246 (`allValid`, `Test... reaches allValid`) — the facts and the `allValid` consumption are PSQ-owned; PSQ:98 `has_exception` row exists. |
| `Block:42` `allValid := addrValid ∧ dataValid` "the PSQ drain cursor's eligibility test is `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)` (PSQ §3.5)" | PSQ §3.5 | **Partly — one conjunct is undefined in the owner** | PSQ:157 quotes the expression verbatim and PSQ:94/96 define `addrValid`/`dataValid`, but **`sc_failed` is never defined**: PSQ:98 defines `is_sc`/`sc_state` (values `pending`/…) and forwarding uses `sc_state≠failed` (PSQ:128), so the drain expression names a symbol the ctrl table does not carry. Already on the register as the PSQ pass's item; not a Block defect, but Block's gloss is the only place a reader sees `sc_failed` next to a definition list. |
| `Block:188` "`accept_vec_uop` is bounded `≤ VLoadPorts` … the `+1` … is **struck** … VectorLSQ's §8 #6 still labels this 'ruling pending'; that label is stale" | VectorLSQ §1.1/§8 | **Yes** | VectorLSQ:46 "[L10 — CLOSED, the `+1` is struck"; VectorLSQ:191 "bound is `≤ VLoadPorts`; the `+1` is **struck**"; VectorLSQ:205 "[L10 — CLOSED: the `+1` is struck.]". `grep 'VLoadPorts+1'` = 0 set-wide. |
| `Block:126` "the LSQv2 spec set does not own this value … a multi-thread LSQv2 configuration must state the value it is parameterized at" | `MaxThreads` | **Yes** | No other LSQv2 spec declares a `MaxThreads` value; every other width in §2's table has a row here, so the gap is real and correctly localised. Registered as `S1a`. |
| `Block:565` "in-entry `paddr2`/`memory_type2` dual-address stores (F-62's fix direction → scalar-only UnalignQueue second PA)" | StoreUnit/PSQ | **Yes, but `[g-6]` stands** | StoreUnit:1 `paddr2` hit and PSQ's 5 are all `~~…~~` struck-field rows; `[g-6]` (does the UnalignQueue entry carry the high side's `memoryType`?) is correctly kept open at `Block:276`. |
| `Block:360` "one payload slot per cflow (conservative, XS §7.3 parity)"; `Block:581` "`LqIdxW` / 'bank map' spellings (L4) … local `...IdxW` definitions in sub-block specs (L7) | `LqIdxW` (see BLK-04) | The L4/L7 sweep claims are **not** fully landable — see BLK-03/BLK-04. | RAW:34/RAR:32 removed their local definitions but now cite a §2 row that does not exist; VLQ:188 keeps a live `LqIdxW`. |

## Items I checked and found clean

- **Header ADR links**: all 17 relative targets resolve (`dead: []`); CRLF = 0, bare CR = 0; 617 lines (the
  fixlog's "618" is off by one — the trailing newline; not a finding).
- **ADR §12 R2 coherence (same-cycle axis)**: parent reads PSQ `free_credits` combinationally; PSQ is the one
  storage site; no parent FF. Also asserted as a §7 sweep (b) pass condition (`Block:517`) and a §2.6
  validation constraint (`:206`). No write/read hazard.
- **ADR §12 R3 coherence (allocation atomicity)**: `free_count ≥ k` with `k` = cflows generating this cycle,
  stated at `:500` and mirrored in LoadUnit:26/LRQ. No per-generator poll race.
- **§6.3 AMO-DRAIN proof**: both preconditions are stated (a drained entry is never a forwarding candidate;
  the own-half exclusion is the `sq_snap` boundary itself, not a self-skip field), `:454`.
- **I18 liveness base case**: the ORB has no D-Cache interface, promotion is the only path,
  promote-oldest/evict-youngest keeps the PSQ holding the oldest ⇒ monotone; base case ("the PSQ fills before
  the ORB overflows") stated at `:79`/`:473`. Not asserted-only.
- **§0 `uop_id` vs `(rob_idx, uopIdx)`**: two key spaces now stated *as distinct* at `:34`, `:41`, `:309`,
  `:321`, `:582`, with the `*_id_of()` bridge named concretely; `grep 'uop_id := (rob_idx'` = 0 set-wide.
  The BLK-01/closure-review BLK-01 defect is genuinely closed.
- **`sq_phys_idx`**: one key space (VSQ id) at `:46`, `:262`, `:333`, `:458`; `ps_idx`/`orb_idx` reserved for
  PSQ/ORB entries; no functional read as an entry id.
- **`sq_snap`**: pre-own-reserve at `:47`; VSQ ids throughout; no PSQ-position pointer used as an age
  (`:78` check clause).
- **`allValid`**: defined `:= addrValid ∧ dataValid` with both conjuncts' own setter/clearer rows at
  `:42–44`, and the PSQ's eligibility expression it gates. Genuinely fixed (the closure review's H-F).
- **`BytePresentW` vs `ByteMaskW`**: `BytePresentW = 64` is the live forwarding coordinate space
  (`:145`, PSQ:18/82); `ByteMaskW` is a `~~…~~` SUPERSEDED row (`:147`) with no live use set-wide.
- **Parameter set / ADR-fixed values**: `banks = VLENB` (via `:138` VLENB "also the dcache bank count" +
  `:33`); `bankaddr = log2(64/VLENB)` (`:144`, `BankAddrW`); `PSQCredits = PSQSize + ORBSize` (`:160`, `:206`);
  `PSQSize`/`LRQSize ≥ MaxFlowNum` (`:200–201`); `RARSize ≥ 2` (floor) / `RAWSize ≥ 2` (`:204`) — see the note
  below on the `≥ 2·MaxFlowNum` form; `MB ≥ 8 = uopNum_max` (`:202`, `:141`); `K = DcacheWritePorts` (`:178`);
  `VStdEntries`/`VecUopEntries` = 8 with the `uopNum` `{1,2,4,8}` clamp as their size basis (`:140–141`, `:163–164`).
  *(Note, not a finding: ADR §11 states the RAR/RAW constraints as `RAW ≥ MaxFlowNum` / `RAR ≥ 2·MaxFlowNum`
  while Block §2.6:204 states the weaker `≥ 2` with the "only hard rule (a line-crossing cflow pair); otherwise
  throughput knobs" rationale. Block actually matches the plan-set Gate-2 B-11 row of the same date
  (plan-set:289) and the closure review's §2.4 reading, and Block's weaker form is the safe/looser one — the
  numbers in use (96/56 parity, 24/12 scaled) satisfy both. Flagged as a divergence in the authority's own
  text, resolved in Block's favour.)*
- **Superseded-value rows**: `§2.6:212–214` correctly strikes `LRQSize == VLQSize`,
  `VSQSize == PSQSize × StoreQueueMultiple` and `VLQSize/PSQSize ≥ MaxFlowNum`; `§2.1:147` strikes `ByteMaskW`.
- **§7 sweep (a)** ("no structure keyed on `rob_idx` alone"): no violation found — the only two "keyed on
  `rob_idx`" strings in the set are MB's *negative* statements (`MergeBuffer:63`, `:80`, `:96`).
- **§7 sweep (e)** (published-consumer completeness): the Block-side table (`:335–338`) names a consumer for
  every row (`st_addr_ready`/`drain`/`visibility`/`retire_ready`/`rob_head`/both `tlb_walk_done` carriers/
  `sq_empty`/`mb_free_count`); no orphan on the Block side. Two rows lack a transport/legaliser (`rob_head` as
  a `rob_idx`, `mb_free_count`) — already the closure reviews' PAR-11/PAR-12, on the register.
- **§7 sweep (g)** (dead links): 38 unique targets, all resolve.
- **§6.5 / §3.1 ADR 0041 contradiction (L8)**: gone — §3.1:259 now says "**NOT frozen** … carried here as
  *context*"; §6.5:478 is consistent with it.
- **§8's §12/§13/§14 per-ruling tables**: 4 + 6 + 9 rows, each naming a real site; verified by reading each
  cited line. No row cites a site that does not carry the ruling.
- **Struck `allocated`-at-retire / two-credit-counters claims**: VSQ:75/101/112/212 carry the R4 two-event
  statement and strike `VSQ:94`'s old text; parent:86 deletes `state_psq_credits`; PSQ:110 declares the
  single owner. Block's §8 rows (`:574`, `:575`) are accurate.
- **`§2.4` scaled config** matches `§2.2`'s scaled column (`VLQ 24 / RAR 24 / RAW 12 / LRQ 24 / PSQ 16 / VSQ 32
  / MB 8 / VStd 8 / VecUop 8`) with `ORBSize`/`NSQSize` correctly TBD `[g-2]`/`[g-3]`.
- **Re-runnable-assertion conversion (F-33)**: real. `§7:515–522` states seven assertions (a)–(g) with explicit
  pass conditions and measured status; the two claims the closure pass falsified are marked FAIL with reasons;
  and the reason they cannot pass on a rename alone is stated ("the defects these sweeps exist for are
  superseded *semantics* under a surviving name"). Two of the measurements are now stale (BLK-03/BLK-04) but
  the *form* is the fix the closure reviews asked for.

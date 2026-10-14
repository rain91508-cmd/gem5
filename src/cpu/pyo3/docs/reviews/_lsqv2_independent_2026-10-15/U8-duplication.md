# U8 — Independent Review: Duplicated Specification & Redundant Functionality (LSQv2 spec set, 15 files)

**Reviewer:** unit U8 · **Baseline:** git commit `004886cdf8` · **Date:** 2026-10-15
**Authority:** ADR 0043 (read in full, §1–§20) · Plan-set Rev S3 (historical, superseded) · CONTEXT.md term records (line 589+) · block-spec template
**Scope:** all 15 `LSQv2_*` specs, grep-driven and section-targeted. **Analysis-only: no spec file was modified.**

## Method

Grepped the 15 specs for the mission's distinctive shared fragments (participation formula, admission conjunction, `free_credits`, `sta_done`, the four-mutator sentence, frontier definitions, the reader-guard site list, splice/high-side wording, "one cflow", "per-uop", test-plan rows), read around every hit, clustered copies, and checked each cluster for (a) wording drift, (b) producer/consumer wiring (orphans), (c) superseded-model leftovers. The ADR's `Homes:` clauses were used to nominate single sources. Superseded-token sweep: `uops[]`/`VecUopEntries`, `uq`/`uq_pending`/`xhold`/UnalignQueue, `rar_reg`, `vec_inactive`, `has_mask`, `data_bytes`, `promoted(`, `line_idx`, `credit_return`, `sq_idxs`, `st_data_ready_vec`, `state_next_tag`, `paddr2`.

---

## Findings

### U8-01 — Admission conjunction: the credit disjunct is spelled two ways; the drifted copies re-open G-27's over-draft
- **Severity:** M (major)
- **Category:** consistency (single-sourcing violation with drift; duplication secondary)
- **Location (drifted copies — third conjunct `credits ≥ nsLsElem ∨ NSQ-slot-free`):**
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:16` (§0 ADR bullet), `:39` (`reserve_credits` row), `:98` (`free_credits` row), `:140` (§3.0)
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:18` (I1), `:97` (§3.1 #1)
  - `LSQv2_Block_Spec.md:52` (NSQ row, stall⇔negation form `credits < nsLsElem ∧ NSQ-full`)
- **Location (ruled copies — `avail ≥ nsLsElem ∨ NSQ-slot-free`):** `LSQv2_VectorLSQ_SubBlock_Spec.md:16`, `:100`; `LSQv2_Block_Spec.md:64`, `:557`; `LSQv2_LSQParentCL_SubBlock_Spec.md:45`, `:112` (§3.1 #2 — the owning copy)
- **Finding:** The vector-store admission conjunction is `VSQ-free ∧ (NSQ-empty ∨ avail − its_takes ≥ head.nsLsElem) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)`, evaluated **per request against a running `avail`** (ADR §20 G-27/G-28). In seven copies the middle conjunct is correctly post-take on `avail`, but the third conjunct is spelled `credits ≥ nsLsElem` — reading as the raw `free_credits` counter. Read literally, the credit disjunct tests the pre-bundle value while the head-priority term tests the running balance: the bundle `{16,2,2,2}` against a pool of 20 passes the third term on every request (20 ≥ 2 four times), drives `free_credits` to −2, and trips PSQ §3.7's own `free_credits ≥ 0` assert — exactly the defect G-27 closed, resurrected for one term. (PSQ:39 additionally spells the parent's evaluated conjunction as the two-term `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, dropping the head-priority middle conjunct without the scalar-store qualifier its neighbours carry.)
- **Single source:** `LSQv2_LSQParentCL_SubBlock_Spec.md` §3.1 #2 (`:112`) — the parent owns the admission edge (ADR §20 G-27/G-28 Homes). PSQ/VSQ/Block copies become one-line references ("the conjunction, per Parent §3.1 #2").
- **Fix direction:** Re-spell the third conjunct as `avail ≥ nsLsElem ∨ NSQ-slot-free` in the seven drifted copies (or replace each with a citation to Parent §3.1 #2); scope PSQ:39's two-term sentence to scalar stores.

### U8-02 — The participation formula is restated ~35 times across 12 files
- **Severity:** M (major)
- **Category:** duplication
- **Location (copies, all carrying the ADR §20 G-13 third term):**
  - `LSQv2_LoadUnit_SubBlock_Spec.md:59`, `:116` (§3.1a #1 — the normative home per G-13)
  - `LSQv2_MergeBuffer_SubBlock_Spec.md:20`, `:47`, `:69`, `:77`, `:90`, `:106`, `:107`, `:152`, `:154`, `:198`, `:199`, `:244` (13 copies in one file)
  - `LSQv2_Block_Spec.md:35`, `:382`, `:398`, `:552`, `:584`, `:660`, `:688`, `:786`
  - `LSQv2_VectorLSQ_SubBlock_Spec.md:47`, `:83`, `:107`
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:88`, `:127`
  - `LSQv2_TestbenchInjection_Spec.md:67`, `:70`, `:161`, `:178`
  - `LSQv2_StoreUnit_SubBlock_Spec.md:123`; `LSQv2_LSQParentCL_SubBlock_Spec.md:55`
- **Finding:** `Participation = [vstart, min(vl, vl_eff)) ∩ mask ∧ [uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))` is restated verbatim at ~35 sites. **Drift status: identical** — every checked copy carries the G-13 uop-range term (the first pass's nine stale restatements were repaired; no dangling `TB:65`-style citation survives). This is precisely the class ADR §20 G-13 names ("EVERY SITE THAT RESTATES THE PARTICIPATION FORMULA") and the closing note says keeps recurring: the rule is correct today, but 35 independent copies mean the next edit to the formula (e.g. a G-49-style amendment) has 35 landing sites and the set has no mechanical co-occurrence gate over them (G-24's `asserts:` covers ADR-introduced fields, not this formula).
- **Single source:** `LSQv2_LoadUnit_SubBlock_Spec.md` §3.1a #1 (`:116`) — G-13's named home. The MergeBuffer's §2 participation row (`:77`) is the merge-side's own consumer statement; its other 12 copies (and Block's §0/§6.4 restatements) should cite rather than restate.
- **Fix direction:** Nominate LoadUnit §3.1a #1 as the formula's single source; convert the ~30 non-consuming copies to one-line citations ("participation per LoadUnit §3.1a #1").

### U8-03 — The five VSQ-id frontier definitions are restated ~25 times across 6 files
- **Severity:** M (major)
- **Category:** duplication
- **Location (copies):**
  - `LSQv2_Block_Spec.md:49`–`:52` (§0 concept rows), `:557`+ (§3.6 publication table)
  - `LSQv2_LSQParentCL_SubBlock_Spec.md:167`–`:179` (§3.4 — five dense publication rows: `st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, each re-deriving the `sta_done` conjunct, barrier clause, settled escape and `psLsElem > 0` carve-out)
  - `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:250`–`:254` (§3.8 — the four + the fifth sibling)
  - `LSQv2_LoadQueueReplay_SubBlock_Spec.md:52`–`:60` (§1.2 read rows), `:133`–`:140` (§3.2 wake table)
  - `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:19` (§0 I17)
- **Finding:** Each frontier's definition — including the M1 `sta_done` conjunct, the G-2 placeholder carve-out, the G-3 settled escape, the G-12 `psLsElem > 0` reading and the G-42 mark-skip term — exists in 4–6 copies. **Drift status: identical in substance** across every copy read (the count is consistently FIVE; no copy reads four as a closed set). The duplication is ADR-mandated (each ruling's `Homes:` names Block, Parent and PSQ), so it cannot simply be deleted; the risk is the next frontier amendment (cf. M1→G-2→G-12's three successive corrections, each of which had to reach ~6 sites) landing in some copies and not others.
- **Single source:** per the ADR Homes: **definitions** = Block §0 row + Parent §3.4 publication rows; **per-entry facts** = PSQ §1.2/§3.8; **consumers** (LRQ §1.2/§3.2, VSQ §0 I17, LoadUnit §1.3) cite. The Parent §3.4 rows should be the publication home and the PSQ §3.8 bullets the fact home; Block §0 keeps the vocabulary row only.
- **Fix direction:** Mark Block §0/VSQ §0/LRQ restatements as citations of Parent §3.4 + PSQ §3.8; keep the full derivation in exactly those two homes.

### U8-04 — `sta_done`'s rule is restated ~104 times set-wide
- **Severity:** m (minor)
- **Category:** duplication
- **Location:** PSQ (owner, 36 occurrences: `:81` §2 row, `:140` §3.0, `:250`–`:254` §3.8, `:314`–`:320` §6), Block (27), Parent (7), VSQ (5), StoreUnit (4), TB (2), LoadUnit (1: `:90`), LRQ (1: `:260` cross-ref)
- **Finding:** The M1 conjunct ("both retire facts read FALSE until `sta_done` is set at `write_addr`") plus the G-3 clear rule ("cleared at the ADMISSION edge, symmetric with `nsLsElem_resv`; FREE/DEALLOC-clear rejected") is restated in every file that touches a frontier or a retire fact. **Drift status: identical** in every copy read (set edge, admission-edge clear, and the three-case pre-STA/drained/excepting distinction all match). ADR §20 G-3 itself counts 104 occurrences — the duplication is known and deliberate (per-file registers), but each copy is an independent drift site for the next amendment.
- **Single source:** PSQ §2's `sta_done` row (`:81`) + §3.1's set edge; the §8 register rows and cross-refs should cite it rather than restate the clear doctrine.
- **Fix direction:** Single-source the bit's lifecycle at PSQ §2/§3.1; convert §8-register and sibling restatements to citations.

### U8-05 — The reader-guard nine-site list: ADR's site-6 swap-invariance nuance is absent from both spec copies
- **Severity:** m (minor)
- **Category:** faithfulness (ADR §16 `g-PE`)
- **Location:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:242` (§3.6 — the enumeration home), `LSQv2_LSQParentCL_SubBlock_Spec.md:37` (§1.2a mesh row — full prose restatement); references at PSQ `:102`, `:316`, RAW `:212`, RAR `:192`, TB `:116`, `:173`, StoreUnit `:301`
- **Finding:** Both enumerations list the same nine sites — (1) forward query, (2–5) RAW P0–P3, (6) `C_SMF` `block_ref`, (7) frontier advance, (8) drain comparator, (9) LFST walk — identically. However, the ADR's `g-PE` clarification that **site (6) is swap-invariant** (`block_ref` is a VSQ id; a swap moves the slot, never the id; the load-bearing same-cycle members are sites 2–5) appears in neither spec copy; PSQ:242's lead sentence ("a swap stalls while any reader is mid-flight on the target entry") reads as guarding all nine. A future reader could either add a tenth site or "optimize" site 6 without the ADR's rationale at hand.
- **Single source:** PSQ §3.6 (`:242`) — `g-PE`'s named home; Parent §1.2a's mesh row stays a read-surface reference.
- **Fix direction:** Add the site-6 swap-invariance sentence (and "the site count stays NINE") to PSQ:242 and Parent:37, citing ADR §16 `g-PE`.

### U8-06 — The four-mutator sentence
- **Severity:** m (minor)
- **Category:** duplication
- **Location:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:144` (§3.0 — home: "The four mutators are all PSQ-side… the list is exhaustive at four"), `:98` (`free_credits` row restates "exhaustive at four"), `LSQv2_Block_Spec.md:254`, `:696`, `LSQv2_StoreUnit_SubBlock_Spec.md:107`, `LSQv2_TestbenchInjection_Spec.md:115`, `:132` (the "four-term conservation" test form)
- **Finding:** The exhaustive-four list (W1 `reserve_credits`, STA release, drain pops, cancel return) is restated in PSQ §3.0, PSQ §2's counter row, Block §2.6, StoreUnit and the TB's conservation observable. **Drift status: identical** (G-9's "no fifth mutator for the ORB data-only entry" and G-12's "mutator 2's allocation-free edge, not a fifth" riders are present in the copies read). Consistent today; the list is the credit-conservation argument's spine, so drift here directly threatens the §7 conservation asserts.
- **Single source:** PSQ §3.0 (`:144`); other copies cite.
- **Fix direction:** Keep the enumeration at PSQ §3.0 only; others reference it.

### U8-07 — C_MA's two wake paths for one condition (`mdp_wakeup` fast path vs `st_addr_ready` frontier poll)
- **Severity:** m (minor)
- **Category:** duplication (deliberate, ruled — recorded so it is not "deduplicated" away)
- **Location:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:46` (port row), `:135` (§3.2 `C_MA` wake: `is_not_before(st_addr_ready, block_ref) ∨ mdp_wakeup-hit ∨ sq_empty`), `LSQv2_StoreSetCL_SubBlock_Spec.md:39`, `:114`, `:164` (producer; "spurious-benign — LRQ's frontier poll is the normative backstop"), `LSQv2_LSQParentCL_SubBlock_Spec.md:58`, `:69` (W14), `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:173`, `:252`, `LSQv2_StoreUnit_SubBlock_Spec.md:70`, `:150`
- **Finding:** One condition (the predicted store's address is ready) has two mechanisms: an event wake (`mdp_wakeup`, XS `wakeupToLRQ` analog) and the normative frontier poll. This is **ruled, not accidental** (ADR §20's `mark_store_addr_ready` bullet: "`mdp_wakeup` a spurious-benign fast path"), and the wording is consistent across producer (StoreSetCL §3.3), consumer (LRQ §3.2) and route (Parent W14). No merge is warranted — deleting the fast path costs latency, deleting the poll removes the normative backstop.
- **Single source:** the fast-path/backstop split statement lives at StoreSetCL §3.3 + LRQ §3.2; they agree.
- **Fix direction:** Keep both; no action beyond recording the ruling so a future pass does not collapse them.

### U8-08 — Parallel staging structures: RAR's `rar_p0[]` vs RAW's `nuke_pipe.p0[]`
- **Severity:** m (minor)
- **Category:** duplication (deliberate mirror per ADR §20 G-37)
- **Location:** `LSQv2_LoadQueueRAR_SubBlock_Spec.md:79` (§2 row: `RarP0Slots ≥ LoadPorts`), `:111`, `:119`, `:125`, `:131`; `LSQv2_LoadQueueRAW_SubBlock_Spec.md:109`–`:113`, `:128`, `:158`, `:202` (`nuke_pipe.p0[]`, `P0Slots = MaxFlowNum + storeAddrPorts`)
- **Finding:** Two near-identical staging mechanisms (excess queries "staged, never dropped", scanned ≤1/cycle behind `p0_age` order, response registered at scan time) in two sibling blocks. The RAR spec explicitly mirrors RAW's ("the RAW `nuke_pipe.p0[]` mirror") and G-37 ruled the pair together, so this is duplication-by-design over two genuinely separate tables (RAR and RAW are distinct structures with distinct CAMs). Residual risk: the two sizing rules live only in their own §2 tables (`RarP0Slots ≥ LoadPorts` vs `P0Slots = MaxFlowNum + storeAddrPorts`) with **no Block §2 row for either**, so a future retuning of one need not revisit the other.
- **Single source:** none to merge (two structures); the shared *shape* statement is RAW §2/H16, cited by RAR §2.
- **Fix direction:** Keep both; add the two staging-array sizing rows to Block §2 so the pair is retuned together.

### U8-09 — Within-file duplication: §0 summaries restate §2/§3 bodies
- **Severity:** m (minor)
- **Category:** duplication
- **Location (examples):** `LSQv2_VectorLSQ_SubBlock_Spec.md:16` (§0) vs `:100` (§3.1 #2) — the admission conjunction twice in one file (ADR §20 G-28 names both restatements); `LSQv2_MergeBuffer_SubBlock_Spec.md:20` vs `:69` vs `:77` vs `:90` — the participation formula four times in one file; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:15`–`:21` (§0 ADR-carried bullets) vs `:98`/`:140`/`:250` (§2/§3.0/§3.8); `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:16`–`:19` (§0) vs `:97` (§3.1)
- **Finding:** The template mandates §0 Concepts-and-Invariants, and each file's §0 re-derives rules its §2/§3 then state normatively (credit conjunction, participation, frontier set, record split). **Drift status: identical today** (the §0 and body copies of the conjunction and formula match), but each pair is an independent drift site — the exact shape that produced the ADR's "§8 register says OPEN while the body says RULED" recurrence class, one level down.
- **Single source:** the §2/§3 body row; §0 should carry the concept name and a pointer.
- **Fix direction:** Mark §0 copies explicitly as summaries deferring to the named body row ("normative home: §3.1a #1"), per the template's "shared concepts may be inherited by explicit reference".

### U8-10 — Test-plan rows duplicated across §6 tables, Block §7 index and TB §4
- **Severity:** m (minor)
- **Category:** duplication
- **Location:** e.g. `test_credit_owner.py` at PSQ `:321` + Block §7; `test_frontiers.py` at PSQ `:320` + TB; `test_redirect_clean.py` at PSQ `:317` + Block `:562`-class rows; `test_orb.py` at PSQ `:316` + TB `:116`/`:173`; `test_stale_nack.py` at PSQ `:319`; `test_vl_vstart_instruction_level.py` at Block `:584` + VectorLSQ/TB
- **Finding:** Every sub-block §6 states its test obligations; Block §7 re-indexes them; TB §4 drives the injectable subset. Index-style duplication — acceptable and useful — but the obligation text (asserts, negative controls) is rewritten at each level rather than referenced, so an amended assert (e.g. G-1's third cancel branch added to `test_redirect_clean.py`) must reach PSQ §6, Block §7 and TB §4 independently. No missing or contradicting row was found in the swept set.
- **Single source:** the owning spec's §6 row; Block §7 stays the index and TB §4 the driver.
- **Fix direction:** Keep; add a set-equality check (Block §7 index vs each §6 table) to the Gate-2 family, mirroring the `test_wrow_census.py` discipline.

### U8-11 — Superseded-model leftovers: sweep result (clean)
- **Severity:** m (minor — verified clean, recorded as the sweep's deliverable)
- **Category:** duplication
- **Location (struck/tombstoned occurrences only):** `uops[]`/`VecUopEntries` (VectorLSQ `:204`, `:206` tombstone rows; Block `:257`–`:258`); `uq`/`uq_pending`/`xhold`/UnalignQueue (StoreUnit `:104`, `:105` struck rows; PSQ `:19`/`:326`; Block `:57`/`:107`); `rar_reg` (LRQ `:252`, `:264`; VSQ `:312`; Parent `:300` quoted-absence); `vec_inactive` (PSQ `:214` struck); `has_mask` (MB `:70` struck; Block `:56`); `data_bytes` (MB `:73`, `:185` struck); `promoted(` (LRQ `:248`; Block `:777`); `line_idx` (PSQ `:122` struck row); `credit_return` (struck at every site); `sq_idxs` (LRQ `:46` superseded note); `st_data_ready_vec` (retired rows in 8 files, each with a live `data_ready` disambiguation); `paddr2` (PSQ `:108`, Block `:57`)
- **Finding:** No deleted mechanism survives as a **live** near-duplicate of its replacement. Every swept token appears only as struck text, a tombstone row, or a quoted absence — the template's supersession convention (B.3) is being followed. In particular: no per-flow wording sits live beside the cflow wording; no `uops[]` state coexists with `ls_insts[]`; the old "one credit"/"1-credit" scalar figures and the pre-R4 conjunction appear only struck.
- **Single source:** n/a.
- **Fix direction:** No action; re-run this sweep after any future deletion ruling.

### U8-12 — Orphans and dangling consumers: sweep result (clean, one residual folded into U8-01)
- **Severity:** m (minor — verified clean)
- **Category:** coherence
- **Location (producer→consumer pairs verified wired):** `uop_drained(tid, vsq_id)` — producer PSQ §3.5 drain pop (`:367`), route Parent W20, consumer VSQ §3.2 #1a (`:232`); `lq_free_edge(lq_idx)` — producer LRQ §3.5 (`:162`), consumer VLQ §3.3 hold (`:94`, `:208`, `:210`); `sq_empty` — producer Parent §3.4 (`:176`, incl. the PAR-5 barrier conjunct), consumers LRQ `:60`/`:133`–`:136`; `data_ready_frontier` — producer Parent §3.4 (`:171`), sole consumer LRQ `C_FF` (`:133`); `field_idx`/`chunk_idx` — producer Block §3.5(a) (`:345`, `:378`), consumers VectorLSQ `:47`/`:48`/`:216`, StoreUnit `:54`, TB `:67`/`:161`; `tlb_hint`/`TlbHintW`/`TLBTxnN` — Block §2 (`:137`), PSQ `tlb_txn` (`:85`–`:92`), StoreUnit `:118`, LoadUnit `:69`; `store_vsq_id` — RAW `:121`, Parent `:266`, StoreSetCL §3.2 #0; `mb_link` — LRQ §2, LoadUnit `:119`, MB `:84`
- **Finding:** No rule was found whose consumer is missing, and no consumer without a producer, in the swept set. The two-carrier `tlb_walk_done` split (per-request `tlb_hint` match vs per-tid epoch level-as-generation-tag) is consistently stated at Parent `:173`/`:174`, LRQ `:134`/`:166`, and PSQ carries zero `stale_epoch` on the store side as G-10 requires. Residual: PSQ:39's two-term conjunction sentence (see U8-01) is the one spot where a stated rule's wording is narrower than its consumer's.
- **Single source:** n/a.
- **Fix direction:** No action beyond U8-01.

---

## DUPLICATION CLUSTER TABLE

| # | Cluster | Copies (file:line count) | Drift status | Recommended action |
|---|---|---|---|---|
| 1 | Participation formula `[vstart, min(vl, vl_eff)) ∩ mask ∧ [uop_idx·(VLEN/EEW), …)` | ~35 / 12 files (MB 13, Block 8, VectorLSQ 3, TB 4, VLQ 2, LoadUnit 2, StoreUnit 1, Parent 1) | **identical** (all post-G-13) | reference — home LoadUnit §3.1a #1 (U8-02) |
| 2 | Vector-store admission conjunction | ~19 / 8 files | **DRIFTED** — third conjunct `avail ≥` (6 copies) vs `credits ≥` (7 copies); one two-term variant (PSQ:39) | merge — owner Parent §3.1 #2 (U8-01) |
| 3 | Five VSQ-id frontier definitions | ~25 / 6 files (Parent §3.4 five dense rows, PSQ §3.8, Block §0/§3.6, LRQ §1.2/§3.2, VSQ §0) | identical in substance | reference — homes Parent §3.4 + PSQ §3.8 (U8-03) |
| 4 | `sta_done` lifecycle (M1 conjunct + G-3 admission clear) | 104 set-wide / 8 files | identical | reference — home PSQ §2/§3.1 (U8-04) |
| 5 | `reader_guard` nine-site list | 2 enumerations + 7 references / 6 files | identical; ADR site-6 swap-invariance nuance **absent** from both spec copies | reference + add carve-out note (U8-05) |
| 6 | Four-mutator sentence | ~8 / 5 files | identical | reference — home PSQ §3.0 (U8-06) |
| 7 | C_MA wake: `mdp_wakeup` fast path + `st_addr_ready` poll | ~10 / 4 files | identical, deliberate (ruled spurious-benign) | keep — no merge (U8-07) |
| 8 | Staging arrays `rar_p0[]` vs `nuke_pipe.p0[]` | 2 mechanisms / 2 files | deliberate mirror (G-37); sizing rules differ, no Block §2 rows | keep; add Block §2 sizing rows (U8-08) |
| 9 | Scalar-store `nsLsElem = 2` rule | ~12 / 8 files (Parent, VSQ, PSQ, Block, TB, StoreUnit) | identical (old "1 credit" struck everywhere) | reference — home Block §0/VSQ I1 |
| 10 | R1-amended retire precondition (PSQ-resident ∧ check-complete) | ~15 / 6 files | identical | reference — homes Block §0/§6.4a + PSQ §3.4 |
| 11 | Splice / high-side wording (load-side `hold.frag0`, line granularity) | LoadUnit home (`:17`, `:104`, `:128`, `:179`–`:186`) + 5 cross-ref files (RAR `:139`/`:141`, TB `:135`, StoreUnit `:66`/`:118`/`:298`, MB `:24`/`:84`, Block `:57`) | identical | reference — home LoadUnit §3.6 |
| 12 | Within-file §0-vs-body repetition | VectorLSQ, MB, PSQ, VSQ, Block (§0 vs §2/§3) | identical today | mark §0 copies as deferring summaries (U8-09) |
| 13 | Test-plan rows (§6 vs Block §7 vs TB §4) | ~30 test names × 2–3 levels | consistent | keep index; add set-equality check (U8-10) |
| 14 | Superseded tokens (`uops[]`, `uq`/`xhold`, `rar_reg`, `vec_inactive`, `has_mask`, `data_bytes`, `promoted(`, `line_idx`, `credit_return`, `sq_idxs`, `st_data_ready_vec`, `paddr2`) | struck-only / 10+ files | n/a — **clean** (no live leftovers) | none (U8-11) |
| 15 | `one cflow` beat wording ("one translation + one dcache beat per cflow") | ~12 / 6 files (PSQ `:15`, Block `:33`/`:299`/`:550`, LoadUnit `:11`/`:72`/`:117`/`:126`, VectorLSQ `:107`, TB `:9`/`:20`/`:134`) | identical | reference — home ADR §1 / Block §0 cflow row |
| 16 | `per-uop` ledger wording (ONE VLQ/VSQ entry per uop; cflows never enter) | ~20 / 8 files | identical | reference — home Block §0/§6a |

---

## Totals

**By severity:** Blocker 0 · Major 3 · Minor 9 · (12 findings)
**By category (primary):** duplication 10 · consistency 1 · faithfulness 1 · coherence 1 · clarity 0

## Three most important findings

1. **U8-01 (M, consistency):** the admission conjunction's credit disjunct is spelled `credits ≥ nsLsElem` in 7 copies (PSQ, VSQ, Block) against the ruled `avail ≥ nsLsElem` in the owning copy (Parent §3.1 #2) — read literally it re-opens ADR §20 G-27's bundle over-draft (`free_credits` → −2, tripping PSQ §3.7's own assert) for exactly one term of the conjunction.
2. **U8-02 (M, duplication):** the participation formula is restated ~35 times across 12 files (13 in MergeBuffer alone) — currently identical, but it is the set's most-copied normative formula with no mechanical co-occurrence gate, the exact recurrence class the ADR's closing note names.
3. **U8-03 (M, duplication):** the five VSQ-id frontier definitions (each with the `sta_done` conjunct, placeholder carve-out, settled escape and `psLsElem > 0` reading) live in 4–6 copies per frontier across Block, Parent, PSQ, LRQ and VSQ — substantively consistent today, but three successive ADR corrections (M1→G-2→G-12) each had to reach ~6 sites, and the next one will too.

**Clean sweeps (recorded, no action):** superseded-model leftovers (U8-11) — no deleted mechanism survives live beside its replacement; orphans/dangling consumers (U8-12) — every swept field/edge has a wired producer and consumer.

# R1 — ADR 0043 authority audit (LSQv2 CL block-spec set)

**Reviewer.** Panel R1 of the six-panel LSQv2 comprehensive review, 2026-10-09.
**Scope.** ADR 0043 (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`,
317 lines) audited against the 15 `LSQv2_*` specs + `LSQv2_Block_Spec.md` +
`DTLBProbeCL_SubBlock_Spec.md` in `docs/block_spec_cl/`.

**Question.** (a) Has every design decision recorded in ADR 0043 been faithfully applied to the specs?
(b) Is ADR 0043 internally consistent?

**Prior state.** `docs/reviews/response_2026-10-08-lsqv2-five-review-response.md` adjudicated the
five 2026-10-07/08 reviews and produced 21 §20 grill rulings (`G-1`…`G-21`) plus the fix waves that
applied them. Those are **not re-reported here unless still live after the fix waves**; where an
adjudicated item survived the fix wave, it is re-reported with that note.

**Method.** Every `Homes:` clause in the ADR was extracted (402 distinct `File §N` home tokens,
including the `Apply:` clauses of §1–§11) and checked (i) for section existence in the named file and
(ii) for the ruling's *mechanism* at that section, using a per-file section-range map. 402 tokens
against 18 files. §12–§19 was covered ruling-by-ruling; §20's M1/M3/M5/M6/G-1…G-22 consequence
clauses were checked at each named home.

**Headline.** The §12–§19 and §20 mechanisms are overwhelmingly applied — the token census found only
two mechanisms with **zero** set-wide presence. The defects are concentrated in the **checklist and
authority layer**: `Homes:` clauses that name sections which carry no ruling content, an ADR that
cites its own nonexistent sections, an id space that is now double-booked by the very ruling that
disambiguated it, and two withdrawn derivations that survive live in the ADR's own §1–§12 text.

---

### R1-F1 · The Status line's §20 inventory omits the entire 2026-10-08 grill batch
- **Severity:** F2 (major consistency)
- **Where:** ADR:3 (Status) vs ADR:219 (§20 heading) and ADR:255–287
- **Quote:** (ADR:3) "· **the 2026-10-07 six-review grill — eight rulings + two authority reconciliations** (§20)." / (ADR:219) "**the 2026-10-07 six-review grill — eight rulings + two authority reconciliations + the 2026-10-08 five-review grill — nine rulings G-1…G-9**"
- **Defect:** The Status line's nine-section inventory stops at the 2026-10-07 content. §20 has since
  grown to 45 bullets — M1–M6 (6), 18 unnamed "—" rulings (W4a/W4b attribution, ORBSize, the
  UnalignQueue tombstone, the case-collision disambiguation, `mdp_wakeup`, the IQ record split,
  `elem_to_cflow`, `xlate_epoch`, `stale_count`, the link list, `entries[i].fault`,
  `mark_store_addr_ready`, NSQ head priority, LRQ `scheduled`, `has_mask`, the ring-distance bound,
  `nuke_out`, `write_data`) and 21 bullets carrying `G-1`…`G-22`. None of that appears in the Status
  line, so a reader indexing the ADR from its own header sees a 21-ruling record where 45 sit.
- **Why it matters:** The Status line is the ADR's self-declared table of contents and is what the
  response file's "ADR §20 record" edits key off. An under-counted inventory makes the 2026-10-08
  rulings look unrecorded.
- **Fix:** Rewrite the §20 clause of the Status line to name both batches and the bullet count.

### R1-F2 · §20's own heading undercounts its grill by 13 rulings
- **Severity:** F2
- **Where:** ADR:219
- **Quote:** "…+ **the 2026-10-08 five-review grill — nine rulings G-1…G-9**"
- **Defect:** §20 carries `G-1`…`G-22` (22 ids in 21 bullets — `G-7`/`G-8` share one), not "nine
  rulings G-1…G-9". ADR:265–287 (G-10…G-22) postdate the heading and were never folded into it.
- **Why it matters:** The heading is the count a reader uses to decide whether a `G-n` id exists.
- **Fix:** Rename to "the 2026-10-08 five-review grill — `G-1`…`G-22` (21 bullets)".

### R1-F3 · The `G-n` id space is double-booked, and the §20 disambiguation ruling is itself stale
- **Severity:** F2
- **Where:** ADR:232 (standing rule) vs ADR:255–287; the collision is recorded at ADR:263
- **Quote:** (ADR:232) "**Standing rule: `G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill.**" / (ADR:263) "**ID NOTE: the bare id `G-10` is REUSED across sections — §14's `G-10` (`ADR:156`) is the cancel-path `nsLsElem` return carrier, a different mechanism entirely.**"
- **Defect:** ADR:232's ruling disambiguated three collided pairs and then declared a two-family
  standing rule. §20's own batch then introduced a *third* `G-n` family that collides with §14's on
  13 ids (`G-1`…`G-13`). ADR:263 records the collision for `G-10` only; the standing rule it
  contradicts is left in force.
- **Why it matters:** 13 ids are ambiguous, and the document's own resolution rule resolves them
  wrongly. This is the exact defect class §20 ruled to close, re-opened by §20 itself.
- **Fix:** Amend ADR:232's standing rule to three families — `§14 G-n`, `§20 G-n`, `[g-*] g-n` — and
  require a section prefix on every `G-n` citation, as ADR:263 already demands.

### R1-F4 · §20 M1's `Homes:` names five secondary homes that carry no `sta_done` conjunct and no §20 M1 citation
- **Severity:** F2 (partially applied / over-claimed homes)
- **Where:** ADR:223; files `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, `…LoadQueueReplay_SubBlock_Spec.md`, `…StoreSetCL_SubBlock_Spec.md`, `…StoreUnit_SubBlock_Spec.md`, `…VirtualStoreQueue_SubBlock_Spec.md`
- **Quote:** (ADR:223) "· RAW §1, LRQ §6/§0, StoreSetCL §8, StoreUnit §1/§4, VirtualStoreQueue §1/§2"
- **Defect:** `sta_done` occurrence counts at the named homes: RAW = **0**, LRQ = 1 (at §3.2a, not
  §6/§0), StoreSetCL = **0**, StoreUnit = 4 (all in §2/§3 — `:143`, `:210` — not §1/§4), VSQ = 5 (all
  in §3.2 and the §8 register, not §1/§2). `§20 M1` is cited in **zero** lines of RAW, LRQ and
  StoreSetCL. The conjunct *is* correctly carried where it belongs (PSQ §1.2/§2/§3.1/§3.8, Block §0
  `:45`/`:252`, Parent §3.4) — these five are frontier *consumers* that inherit it through the
  published pointer, e.g. RAW §1: *"the registration condition is `is_before(visibility_frontier,
  sq_snap)`"*.
- **Why it matters:** A row-level homes check (the third gate §4.5 of the prior response prescribed)
  fails all five. Over-claimed homes are the same instrument failure that hid `G-10`/`G-11`/`G-12`.
- **Fix:** Either restate the conjunct at RAW §1 / LRQ §3.2a, or re-scope M1's clause to the four
  producer homes and mark the five as "consumers by reference — no edit".

### R1-F5 · §20 M3's `Homes:` names homes the two-trigger rule never reached (applied at a different home)
- **Severity:** F2
- **Where:** ADR:225; `LSQv2_Block_Spec.md`, `…LSQParentCL_SubBlock_Spec.md`, `…LoadQueueReplay_SubBlock_Spec.md`, `…LoadQueueRAW_SubBlock_Spec.md`, `…StoreSetCL_SubBlock_Spec.md`
- **Quote:** (ADR:225) "Homes: VSQ §3.2 #1a/§3.6 #4, PSQ §3.5. · Block §2/§3, Parent §1/§3, RAW §7, LRQ §0, StoreSetCL §1"
- **Defect:** The two-trigger rule **is** applied — VSQ §3.2 #1a states *"(a) the `uop_drained(tid,
  vsq_id)` edge … (b) the RETIRE edge — an entry with no cflow link list"* (`VSQ:104-108`) and PSQ §3.5
  carries the companion. But it landed at **Block §6 (`:526`/`:554`) and Block §8's ledger row
  (`:757`), Parent §1.2b's `W20` row (`:78`) and PSQ §8** — not at the named Block §2/§3, Parent §1/§3,
  LRQ §0, RAW §7, StoreSetCL §1. `uop_drained` has **0** occurrences in LRQ, Block §2 and Block §3.
- **Why it matters:** Same instrument failure as F4: the clause points the checker at sections that
  were never edited.
- **Fix:** Re-home M3's clause to Block §6/§8, Parent §1.2b, VSQ §3.2/§8, PSQ §3.5/§8 and mark LRQ §0
  / RAW §7 / StoreSetCL §1 as not-dependents.

### R1-F6 · §12 R2's `Homes:` names two homes with **zero** `free_credits` occurrences
- **Severity:** F2 (never-applied at the named home)
- **Where:** ADR:128; `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (§1.1/§1.2), `LSQv2_StoreUnit_SubBlock_Spec.md` (§7)
- **Quote:** (ADR:128) "**Homes:** Block §0/§2.2/§2.6 · PSQ §0/§1.1/§1.2/§2/§5/§7 · Parent §2/§1.2a/§3.1 · LQSupport §0/§1.1a/§5 · VSQ §0/§1.1/§1.3/§2/§5 · **VLQ §1.1/§1.2** · VectorLSQ §0 · **StoreUnit §7** · StoreSetCL §5"
- **Defect:** `grep -c free_credits` = **0** in the VLQ spec (its §1.1 speaks only of `VLQSize` and
  `LQIdxW`) and **0** in StoreUnit §7. The PSQ-owns-credits mechanism itself is applied and verified
  at every other named home (PSQ §1.1's `reserve_credits` is keyed `(tid, [(vsq_id, nsLsElem)])`,
  Parent §2's `state_psq_credits` row reads *"DELETED (ADR 0043 §12 R2)"*, `:95`).
- **Why it matters:** The admission conjunction is stated in Parent §3.1 and Block §3; the two named
  homes are the load-side and store-side sibling statements that were simply never touched.
- **Fix:** Drop VLQ §1.1/§1.2 and StoreUnit §7 from R2's clause, or add the credit sentence to them.

### R1-F7 · §12 R3's `Homes:` names a Ports section for a generation-allocation ruling
- **Severity:** F2 (phantom section for this ruling / applied at a different home)
- **Where:** ADR:129; `LSQv2_Block_Spec.md` §2.3
- **Quote:** (ADR:129) "**Homes:** Block §2.3/§7 · LRQ §1.1/§3.1/§7 · LoadUnit §1.0/§1.2/§3.1a · LQSupport §1.1/§3.5 · Parent §1.2b"
- **Defect:** Block §2.3 is *"### 2.3 Ports (v1 scalar values carried unchanged; vector ports are new,
  V10)"* (`Block:207`). It carries no generation-allocation text; Block §7 carries no
  `generation_alloc` either (the token's Block occurrences are in §3.1/§3.5). The ruling's mechanism
  is applied at LRQ §1.1 (`generation_alloc` returns `lrq_idx` per cflow) and LoadUnit §1.2
  (`lrq_entry_id` latch) — the two homes that matter.
- **Why it matters:** The same phantom-section class the prior round flagged for M5/M6's `Block §2.3`
  pointer; this instance survived.
- **Fix:** Re-home R3 to Block §3.1/§3.5 (or §6.4) and drop §2.3/§7.

### R1-F8 · §14 G-3's `Homes:` names a Block section where `retire_ready_frontier` has zero occurrences
- **Severity:** C1 (applied-at-a-different-home)
- **Where:** ADR:149; `LSQv2_Block_Spec.md` §2.6
- **Quote:** (ADR:149) "**Homes:** Block §0/§2.6/§3.6/§7/§8 · Parent §3.4 · PSQ §1.2/§8 · VSQ §8"
- **Defect:** `retire_ready_frontier` occurs **0** times in the whole Block spec; Block names the
  published pointer `retire_ready` (Block §0 `:49`, §3.6 `:403-409` *"`retire_ready`'s settled escape
  (ADR §14's G-3 AMENDMENT — F1-A)"*). The ruling is applied; the named section is not where it sits.
- **Fix:** Re-scope to Block §0/§3.6/§8 (drop §2.6) or note the name divergence.

### R1-F9 · §16 `g-L11`'s `Homes:` names a VSQ home that is explicitly a non-site
- **Severity:** C1
- **Where:** ADR:188; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §0/§1.3
- **Quote:** (ADR:188) "**Homes:** Block §0/§2.6/§3.6/§7 · Parent §1.2a/§3.4 · LRQ §1.2/§3.2 · PSQ §1.2/§3.8 · VSQ §0/§1.3 · LoadUnit §3.4" / (VSQ:323) "**~~[g-L11]~~ — CLOSED (ADR §16); cross-ref only, no VSQ-side site.**"
- **Defect:** `data_ready_frontier` occurs **0** times in the VSQ spec, which states in two places
  (`:308`, `:323`) that there is no VSQ-side site. The ADR's clause lists it as a home anyway, and
  LoadUnit §3.4's only hit is a *tombstone* (`:305`, "TOMBSTONED") rather than the rule.
- **Fix:** Mark VSQ §0/§1.3 and LoadUnit §3.4 as cross-ref/not-a-dependent in the clause.

### R1-F10 · §20's ORBSize ruling quotes a section the ADR does not have — while its own `Homes:` clause says so
- **Severity:** F2 (phantom fact / ADR self-contradiction)
- **Where:** ADR:230
- **Quote:** "§2.3 says the ORB's sizing is 'for the dispatch→STA window only (constant, independent of `PSQSize`)'; §17 rules `ORBSize = PSQSize/4`. … and §2.3's independence claim is corrected…" — and, 40 words later, "the ADR has **no** §2.3, so the former 'this section' pointer was phantom"
- **Defect:** The ADR's headings are `1, 2, 2a, 3, 4, 5, 6, 6a, 7, 7a, 8…20`; there is **no §2.3**. The
  sentence the ruling corrects lives in §2's body (`ADR:31`: *"that window, not the resulting size, is
  what does not scale with `PSQSize`"*), which §20 itself already rewrote. The ruling body therefore
  corrects a section that does not exist, on behalf of a sentence that is already correct.
- **Fix:** Change both body references to "§2's body (`ADR:31`)".

### R1-F11 · §14 G-1's factual premise "the PSQ has zero `rob_idx` occurrences" is false
- **Severity:** C1
- **Where:** ADR:147 vs `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:23, :267, :342`
- **Quote:** (ADR:147) "the PSQ keys on `vsq_id` and has **zero** `rob_idx` occurrences" / (PSQ:267) "**The fire's payload is formed from the entry's OWN fields, and its age key is the `vsq_id` (ADR §14 G-1's AMENDMENT …). The PSQ holds **no `rob_idx**…"
- **Defect:** The PSQ has **3** `rob_idx` occurrences — all of them the *negative* statement
  ("no `rob_idx` here", "the form this spec adopts"). The ruling's intent (no live field) is right; the
  claim as written is false, and it is the premise for the whole re-key.
- **Fix:** "no **live** `rob_idx` field (3 mentions, all stating its absence)".

### R1-F12 · §12 R3/R4's line-anchored quotes are stale (anchor drift)
- **Severity:** C1
- **Where:** ADR:129 and ADR:130 vs `LSQv2_LoadQueueReplay_SubBlock_Spec.md:94`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:94`
- **Quote:** (ADR:129) "`LRQ:94`'s 'FreeList empty at s3 ⇒ hard raise' moves to **generation**" / (ADR:130) "Fix `VSQ:94`'s 'clear `allocated` at retire'"
- **Defect:** `LRQ:94` is now the `rar_reg` deletion tombstone (*"DELETED (ADR §17 `g-L13` …)"*) and
  `VSQ:94` is now the `### 3.1 Dispatch allocation (`enq_alloc`)` heading. Neither quoted sentence is
  at the cited line. Both were fixed in the specs by §17 `g-L13` and §12 R4's own edit; the ADR's
  citations were not re-derived.
- **Fix:** Cite by section (`LRQ §3.1`, `VSQ §3.2`) rather than line number, as the rest of the ADR does.

### R1-F13 · A derivation §20 explicitly WITHDRAWS survives live in the ADR's own §12
- **Severity:** F2 (ADR internal contradiction; a reader of the ADR alone re-introduces it)
- **Where:** ADR:130 (§12 R4, live) vs ADR:250 (§20 ring-distance, "*WITHDRAWN*")
- **Quote:** (ADR:130) "Cost: a uop holds a VSQ slot dispatch→drained (VSQ 128 vs PSQ 64 ⇒ 2× headroom; in-order fast drain keeps the tail short)." / (ADR:250) "**The former '128 vs 64 headroom' derivation is WITHDRAWN** — credit bounds only the store-byte class, while placeholders take a VSQ entry at **0 credit** and cancel-then-survive frees with no retire, so the allocated window is **not** credit-bounded."
- **Defect:** §20 withdrew the derivation and registered the residual as an architect sizing item at
  VSQ §8's `[ring-distance-sizing]`, but §12 R4's sentence that *contains* it has no withdrawal
  marker. The same withdrawn sentence also survives in the spec — `VSQ:141`'s *"**Cost note (R4).** A
  uop holds its VSQ slot from dispatch until **fully drained**"* — which the prior round already
  flagged (V5 B-5) and which is still live at HEAD.
- **Why it matters:** The ADR's stated withdrawal is incomplete: the derivation it struck is restated
  in the ADR itself and in the VSQ spec, so an implementer reading either re-introduces it.
- **Fix:** Strike ADR:130's parenthetical with a §20 pointer; fix `VSQ:141`.

### R1-F14 · Minor arithmetic/label slips in the Status line and §17's flag register
- **Severity:** C1
- **Where:** ADR:3 and ADR:178
- **Quote:** (ADR:3) "the `[g-*]` grill, all 36 open flags (§16–§17)" / (ADR:178) "The 54 `[g-*]` flags harvested from the 15 specs (36 open / 15 closed / 3 double-booked) are grilled here" / (ADR:5) "six of them (`Q17–Q20`, `Q22–Q24`) appear in **no file under `docs/`** (the ADR carries 11 `Q`-numbers, `CONTEXT.md` 8)"
- **Defect:** Three label slips, none of which is the flagged arithmetic (36+15+3 = 54 is stated
  correctly and the "55" error carries its own correction note):
  (i) the Status line counts §20 as *one* of "**9 sections**" while listing 9 groups — correct — but
  describes §16–§17 as holding "all 36 open flags", i.e. it presents the *open* count as the grill's
  whole content, omitting the 15 closed and 3 double-booked it says elsewhere;
  (ii) "six of them (`Q17–Q20`, `Q22–Q24`)" names **seven** numbers (Q17,Q18,Q19,Q20 + Q22,Q23,Q24);
  (iii) the "11 `Q`-numbers" count is verified correct (Q-1,Q-2,Q-3,Q-5,Q-8,Q-10,Q15,Q21,Q30,Q38,Q40),
  but the four range-named Q-numbers do appear in this very sentence, so "appear in **no file** under
  `docs/`" is literally false — it means "in no file other than this ADR".
- **Fix:** Correct the three labels.

---

## What was verified clean

- **`Homes:` section existence.** 402 extracted `File §N` home tokens against 18 files: the only
  non-existent section still named as a *live* home is R3's `Block §2.3` (F7). `PSQ §3.1a` and
  `Block §2.3` survive in the text only inside ADR:223's and ADR:227's own "was phantom" notes. The
  prior round's four broken `Homes:` targets (M6/M5 `Block §2.3`, M1 `PSQ §3.1a`, ORBSize "this
  section") are all corrected in place — **not re-reported**.
- **Mechanism presence.** Censused ~45 distinctive mechanism tokens across the 15 specs + DTLB/IQ/
  ReadOperand/WriteBack. Zero set-wide absence was found for any §12–§19 mechanism. Two §12–§19
  rulings have a *named* home with no mechanism content (F6, F7); three more have content at a
  different home (F5, F8, F9).
- **`UnalignQueue` tombstone.** §15 R4's marker is present at all three ADR sites §20:231 named —
  §7's heading/body (`ADR:71`), §11's scalar-misaligned bullet (`ADR:114`) and §14 G-13's boundary
  note (`ADR:159`). The specs carry it as deleted (LRQ:94, PSQ, Block:57). **Applied.**
- **The `[g-*]` flag arithmetic** (36+15+3 = 54) and the Status line's "nine sections" group count
  are both correct; the "55" error and the "92 bullets" error carry correction notes.
- **`Q`-number authority.** No spec cites a `Qnnn` as authority; every normative citation resolves to
  §12–§20 or a `CONTEXT.md` term record — as ADR:5 claims.
- **Blocker/wave fixes from the prior response.** M1's primary homes (PSQ §1.2/§2/§3.1/§3.4/§3.8,
  Block §0, Parent §3.4) and M3's Block ledger row (`Block:757`) now carry the ruled content — the
  two prior-round findings "M3 has no Block-side text" and "M1's `PSQ §3.1a` cite" are **closed**.
  `G-10`/`G-11`/`G-12` (the three ruled-but-never-applied §20 rulings) are applied: `tlb_hint` is a
  real field on both ports (Block §2.1's `TlbHintW` row `:135`, `alloc_tlb_txn` at PSQ §1.1, DTLB
  §1.1/§1.6), and G-12's zero-participation store reads as `psLsElem = 0` at PSQ:255 / Parent:175.

## Severity tally

| Severity | Count | Ids |
|---|---|---|
| **F1** | **0** | — |
| **F2** | **9** | R1-F1, R1-F2, R1-F3, R1-F4, R1-F5, R1-F6, R1-F7, R1-F10, R1-F13 |
| **C1** | **5** | R1-F8, R1-F9, R1-F11, R1-F12, R1-F14 |

**One-line list.** F1 · Status line's §20 inventory omits the 2026-10-08 grill batch · F2 · §20's
heading undercounts its own grill by 13 rulings · F3 · the `G-n` id space is double-booked and §20's
own disambiguation rule is stale · F4 · §20 M1's Homes names five secondary homes with no `sta_done`
conjunct · F5 · §20 M3's Homes names homes the two-trigger rule never reached · F6 · §12 R2's Homes
names VLQ §1.1/§1.2 and StoreUnit §7, both with zero `free_credits` · F7 · §12 R3's Homes names
Block §2.3, a Ports section, for a generation-allocation ruling · F8 · §14 G-3's Homes names Block
§2.6, where `retire_ready_frontier` has 0 occurrences · F9 · §16 `g-L11`'s Homes names VSQ §0/§1.3,
an explicitly non-site · F10 · §20's ORBSize ruling quotes the ADR's nonexistent §2.3 while its own
Homes clause says it has none · F11 · §14 G-1's "the PSQ has zero `rob_idx` occurrences" is false
(3, all negative) · F12 · §12 R3/R4's line-anchored quotes are stale · F13 · the "128 vs 64 ⇒ 2×
headroom" derivation §20 withdrew survives live at ADR:130 and VSQ:141 · F14 · three minor
arithmetic/label slips in ADR:3, ADR:5 and ADR:178.

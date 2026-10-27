# A1: authority and record layer

**Verdict:** 0 BLOCKER / 7 MAJOR / 6 MINOR

Baseline: HEAD `720fef444f`. Every citation below was re-derived by grep/read at HEAD this session.
Scope: ADR 0043 Status block + internal supersession coherence, the 15 specs' §8 register layer,
gate claims (Gate 3 census + live-open grep), CONTEXT.md term records, plan Status lines.

---

## Findings

### A1-1 [MAJOR][FIDELITY] — The ADR Status line and §20 heading both undercount the 2026-10-08 five-review round: "nine rulings G-1…G-9" vs a body that now carries G-1…G-22 (21 bullets).

Evidence:
- `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md:3` — the Status enumeration ends at "**the 2026-10-07 six-review grill — eight rulings + two authority reconciliations** (§20)"; the 2026-10-08 five-review round is not mentioned at all.
- `…0043….md:219` — heading reads "+ **the 2026-10-08 five-review grill — nine rulings G-1…G-9**", but §20's body runs to `- **§20 G-22 …` at `…0043….md:287` (bullets at :255–:287 = G-1…G-22, G-7/G-8 share one bullet → 21 bullets / 22 ids; Gate 3 parses "rulings parsed : 45" = 6 M + 18 idless + 21 G-bullets).
- Corroborating counts already diverge across the record: `docs/reviews/response_2026-10-08-lsqv2-five-review-response.md:506` ("the twenty-one §20 rulings it produced"); `docs/status.md:9` ("fourteen rulings, `ADR 0043 §20 G-1`…`G-14`"); `docs/status.md:24` ("19 in total (`G-1`…`G-19`)").

Authority: §20's own heading is the navigation aid for the ruling set; the fix-pass commit (`1d3c55aaca`) records "ADR now carries 21 rulings / 101 Homes clauses".
Impact: an implementer inventorying rulings from the Status line or the §20 heading undercounts by 12–13 ids — the exact undercount class that produced the ruled-but-never-applied G-10/G-11/G-12 misses recorded in `1d3c55aaca`.
Fix: update Status line 3 to name the five-review round, and §20's heading to "…five-review grill — 21 rulings, G-1…G-22 (G-7/G-8 share a bullet)".

### A1-2 [MAJOR][RECORD] — The "Application state" paragraph (Status line 7) is stale at HEAD on all four of its actionable claims.

Evidence (`…0043….md:7`, quoted): "**§14 and §15 are applied in the normative bodies but NOT in the sibling files' §8 registers, leaving ~21 live "still open" presentations across 7 files**"; "the parent's §3.1 #1 says `nsLsElem = 2`, its §3.6 still says "1-credit""; "**The authoritative open list is `docs/reviews/response_2026-10-07-lsqv2-six-review-adjudication.md` §4–§5, not this line.**"
Refutations at HEAD:
1. §8 registers now carry §14/§15 rulings as closed entries (e.g. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:376` "**~~[g-6]~~ — CLOSED by construction (ADR §15 R4)**"; :377 "**[g-7 — CLOSED: RULED by ADR §19]**"), and my §8 census finds **0** genuinely-open entries in all 15 specs (see Coverage) — matching the `1d3c55aaca` gate claim "0 live open-markers".
2. The `1-credit` half-fix is complete: the only remaining occurrence is the explanatory note `LSQv2_LSQParentCL_SubBlock_Spec.md:194` "(The "1-credit" figure predates ADR §15 R4 …; ADR §20 struck it.)" — the body now says "**2-credit** reservation (`nsLsElem = 2`".
3. The open-list pointer is superseded: `docs/reviews/response_2026-10-08-lsqv2-five-review-response.md` (§8 "Remaining and next") and `docs/status.md:2641+` Open Issues (4 live LSQv2 items) are the current registers.
4. "As of §20's writing" hedges items 1–2, but the paragraph's present-tense close ("There are open items. The authoritative open list is …") reads as current guidance and points an implementer at the wrong (older) response.

Impact: an implementer trusts the top authority block to plan work: they hunt ~21 phantom open flags across 7 files, look for a struck `1-credit`, and consult a superseded adjudication for the live tail.
Fix: add a "superseded 2026-10-08 by the five-review fix pass" line to the paragraph; repoint the open list to `status.md` Open Issues + `response_2026-10-08` §8.

### A1-3 [MAJOR][COHERENCE] — §14 G-7 still reads as fully live although §20 G-10 amends it in part; no in-place marker.

Evidence:
- `…0043….md:153` (§14 G-7) states: "(ii) **stale re-arm** keys on the per-tid **epoch LEVEL** … an entry latches `stale_epoch` at mark time and **re-arms iff ≠**." — no `[AMENDED]`/`[SUPERSEDED]` marker anywhere on the line.
- `…0043….md:263` (§20 G-10): "**RULED:** the load side re-arms **on the mark** … **removes the epoch compare from the wake condition entirely**" and its Homes: "ADR §14 G-7 (**amended in part**)".

Authority: G-10 was raised because the G-7 form is a liveness hole (BLK-7: "`tlbi_inv` landing when the tid has no outstanding walk … `tlbi_sync_comp` never asserts").
Impact: an implementer reading §14 alone (the section whose heading says "closure-review rulings") builds the superseded epoch-compare re-arm — the defect BLK-7 exists to kill. Every other amended ruling in this ADR carries an in-place marker (§4→G-5, §13 R5→M1, §15 R1→M2/G-1, §17→§20); G-7 is the exception.
Fix: append to :153 "**[AMENDED in part by §20 G-10: the epoch compare is removed from the wake; the level is a generation tag only.]**".

### A1-4 [MAJOR][COHERENCE] — §14 G-10 still asserts the superseded "VSQ computes" cancel carrier with no pointer to §15 R1, and closes on a dead "[g-20] pending ratification".

Evidence:
- `…0043….md:156` (§14 G-10): "**RULED:** the **VSQ computes** the credit return … `redirect_clean`'s payload extends to `(tid, boundary_vsq_id, credit_return)`" … "registered as **[g-20]** pending ratification of the arithmetic." — no §15 R1 marker on the line (full 1,266-char line checked).
- `…0043….md:170` (§15 R1): "**R1 — the PSQ computes `credit_return` (overrides G-10's VSQ-computes wording)**" — the override points backward; nothing points forward.
- `[g-20]` was closed long ago: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:385` "**~~[g-20]~~ — CLOSED by ADR §15 R1 (the composition flag is retired)**"; parent `…LSQParentCL…:281` same.

Impact: reading §14 in isolation (or citing it bare — 6 spec lines carry unqualified `G-10`, e.g. `LSQv2_Block_Spec.md:763`) yields the wrong carrier (VSQ-computes), which §15 R1, §20 M2 and §20 G-1 each overturned for a different reason.
Fix: mark :156 "**[SUPERSEDED by §15 R1 — the PSQ computes; amended by §20 M2 (vsq_id key) and §20 G-1 (third branch). [g-20] closed.]**".

### A1-5 [MAJOR][RECORD] — Two live defects acknowledged by the fix-pass commit are registered in neither the specs' §8 registers nor status.md Open Issues — they exist only in review documents.

Evidence:
- Commit `1d3c55aaca` message: "RAW:120's false sentence, **RAR's self-contradictory budget (stated, not patched)**, **kill_real_complete's missing IQ identity (reported, not invented)** …".
- The "stated" location is `docs/reviews/response_2026-10-08-lsqv2-five-review-response.md:381` "| L11 | **RAR query budget** *(PARTIAL)* | `RAR:108` one query/cycle vs `RAR:41` …" — a PARTIAL verdict, never patched.
- The "reported" location is `docs/reviews/review_2026-10-08-lsqv2-spec-comprehensive.md:73` "M-7 … `kill_real_complete` … `cluster_id`/`iq_local_id` 不在 LRQ 条目上" (also `_lsqv2_comprehensive_2026-10-08/A7-load-side-quality.md:8`, classed B).
- RAR's own register says there is nothing open: `LSQv2_LoadQueueRAR_SubBlock_Spec.md:192-194` "## 8. Open Items / **None.**"; LRQ's §8 six entries are all tombstones (free-width, g-L11…g-L14, g-1); neither defect appears in `docs/status.md` Open Issues (`:2641+`, greps for "budget"/"kill_real_complete" = 0 there).
- (The other live items — census section-vs-file, field_idx/chunk_idx load-port asymmetry, census hardening TODO, `VectorLsIqSize` default — **are** registered at `status.md:2651/2653/2654/2655`, but appear in **no** spec §8 either.)

Authority: the set's own rule, `response_2026-10-08…:506` order 6 — "Register the seven blockers and the four unregistered external items in `status.md`"; §8 headers ("Open Items", RAR's "None.") read as completeness claims.
Impact: an implementer auditing via §8 (or via status.md) concludes the set has zero pending text defects; two carrier/contradiction defects are invisible until they read review prose.
Fix: register L11 and M-7 in `status.md` Open Issues (or fix them), and stop RAR §8's bare "None." from claiming more than the register checked.

### A1-6 [MAJOR][RECORD] — CONTEXT.md never records the §20 record split (`ls_insts[]`, 0 occurrences) and still presents the deleted `VecUopEntries` parameter as live.

Evidence:
- `grep -c ls_insts docs/superpowers/o3_execute/CONTEXT.md` = **0** — the headline symbol of ADR §20's record-split ruling (`…0043….md:236` "**`uops[]` → `ls_insts[]`, and `VecUopEntries` is DELETED**") has no term record.
- `docs/superpowers/o3_execute/CONTEXT.md:760`: "**VecUopEntries**: named Block §2 bound on the VectorLSQ `uops[]` record table (B-10); admission folded into the W1 reservation echo." — no strike, no supersession pointer.
- Contradicted by authority and specs: `…0043….md:236` (DELETED); `LSQv2_VectorLSQ_SubBlock_Spec.md:70` "`ls_insts[rob_idx]` — … (ADR §20; REPLACES `uops[uop_id]`; the **`VecUopEntries` bound is DELETED**)"; `LSQv2_Block_Spec.md:181` "**`VecUopEntries` is DELETED**".

Authority: Status line 5 — "The normative record is §12–§20 plus the `CONTEXT.md` term records."
Impact: CONTEXT is the glossary an implementer reads first; it advertises a parameter the ADR deleted and a table (`uops[]`) that no longer exists, and gives `ls_insts[]` no entry at all.
Fix: strike/annotate `CONTEXT.md:760` and add a short `ls_insts[]` record under the six-/five-review sections.

### A1-7 [MAJOR][FIDELITY] — CONTEXT's G-18 age-key record carries the exact formula the ADR struck, and is internally inconsistent about `n`.

Evidence:
- `docs/superpowers/o3_execute/CONTEXT.md:920`: "Entry id `n` bits + **`e = 2`** … **safe distance `2n = 256`**."
- `…0043….md:279` (§20 G-18): "**Safe distance is `2^(m−1) = 2^(n+1)` — `256` ids at `VSQSize = 128`, where `n` is the **entry-id width (7 bits)**, not the entry count** (an earlier draft wrote `2n`, which reads `n` as 128 and is wrong)."
- Within CONTEXT:920 itself `n` is defined as bits, so `2n = 14`, not 256.

Impact: the struck draft formula survives in the normative-adjacent glossary; generalized to any other `VSQSize` it disagrees with the ADR (n=8: 16 vs 512), and the ring-distance assert (`G-18a`, re-based `< VSQSize`) hangs off this bound.
Fix: replace with `2^(m−1) = 2^(n+1)` in the CONTEXT record.

### A1-8 [MINOR][RECORD] — Status line 5's Q-number statistics are wrong in three ways: "six of them (Q17–Q20, Q22–Q24)" is seven ids, three of which are not ADR Q-numbers; "appear in no file under docs/" is false at HEAD; and "every normative citation resolves to a section of §12–§20 or to a CONTEXT.md term record" is refuted by the specs' own Q-cites.

Evidence (`…0043….md:5`):
- Enumeration: Q17–Q20 (4) + Q22–Q24 (3) = **7**, labelled "**six**". The ADR's actual 11 Q-numbers are Q1/Q5/Q15/Q17/Q20/Q21/Q22/Q24/Q30/Q38/Q40 (grep) — Q18/Q19/Q23 are **not** among them.
- "No file under `docs/`": all seven appear in files under docs/ at HEAD (Q17/Q20/Q22/Q24 in the ADR plus ≥2 review files each — e.g. `docs/reviews/response_2026-10-07-lsqv2-six-review-adjudication.md`; Q18/Q19/Q23 in `docs/reviews/_lsqv2_comprehensive_2026-10-07/A0-adr-authority.md`). The charitable reading — "no **spec** file" — is true (verified: 0 hits in `docs/block_spec_cl/`).
- Resolution claim: the 15 specs contain ~160 Q-cites over 15 distinct ids; CONTEXT holds only 8 (Q6 Q7 Q12 Q13 Q14 Q21 Q26 Q30). **Q39 (16 cites), Q36 (21), Q31 (16), Q27 (5), Q34 (3), Q25, Q16 occur in neither ADR 0043 nor CONTEXT** (grep = 0 for each); Q40 (49 cites) resolves only to ADR §11/:121 and `status.md:1099` — outside the claimed §12–§20/CONTEXT set.

Impact: the sentence's intent (strip Q-labels of force) holds, but its checkable supports fail; a reader hunting Q39's "§12–§20 or CONTEXT" home finds nothing, which is how unresolvable-id claims get "resolved" by invention.
Fix: restate as verifiable facts (counts 11/8 correct; "no spec file cites Q17–Q24"; drop or widen the resolution claim).

### A1-9 [MINOR][CONSISTENCY] — "§0–§9 heading structure" (Status line 9) is wrong for 14 of 15 files, and the record states both §0–§8 and §0–§9 as the verified skeleton.

Evidence: `…0043….md:9` "with its **§0–§9** heading structure unchanged". Actual last headings: `LSQv2_Block_Spec.md` → "## 9. CL Modeling Conventions"; all 14 sub-blocks → "## 8. Open Items" (grep of `^## ` per file: Block 10 headings, others 9). The record disagrees with itself: `docs/status.md:9` "15/15 **§0–§8** skeletons" and commit `1d3c55aaca` "15/15 §0-§8 skeletons", vs `docs/status.md:~79` (five-pass entry) "15/15 **§0–§9** skeletons verified correct".
Impact: a skeleton-parity check keyed on "§0–§9 in every file" fails on 14 files; the two status entries can't both be the gate that passed.
Fix: standardise on "§0–§8, plus §9 in the Block spec" in ADR line 9 and status.

### A1-10 [MINOR][RECORD] — status.md's Current Focus chain misorders/undercounts the five-review grill and has no entry for the G-20..G-22 round, the fix pass, or the census hardening.

Evidence: newest entry `docs/status.md:9` claims "the grill produced **fourteen rulings, `ADR 0043 §20 G-1`…`G-14`** … Homes count from 9 → 23"; the entry **below** it (`:24`) claims "**19 in total (`G-1`…`G-19`)** … Homes: count 9 → 28" — under prepend discipline the top entry is newer yet carries the smaller count. `grep G-20 status.md` matches only `:1008` (this review's session note) and the Open Issues RESOLVED row `:2650`; no Current Focus entry records commits `47453ac276` (20 rulings), `1d3c55aaca` (G-20..G-22 + fix pass) or `720fef444f` (census hardening).
Impact: the status board — the non-git record of what landed — stops at G-14/G-19 and contradicts itself on the count; a reader reconciling ADR vs status sees 9 vs 14 vs 19 vs 21.
Fix: prepend one entry covering G-20..G-22 + fix pass + hardening, and correct the count in the stale entry.

### A1-11 [MINOR][CONSISTENCY] — §20's standing id rule ("G-n = the §14 closure-review batch; capitalization carries the whole distinction") is no longer the whole distinction after §20 minted its own capital-G batch.

Evidence: `…0043….md:232` "**Standing rule: `G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill.** Capitalization carries the whole distinction…" — but §20's five-review rulings are also capital-G (`G-1`…`G-22`, :255–:287), colliding with §14's G-1…G-13. Only `§20 G-10` patches itself (`…0043….md:263`: "the bare id `G-10` is REUSED across sections … Every citation must say `§14 G-10` or `§20 G-10`").
Practice check (why MINOR, not MAJOR): the grep finds 44 spec lines citing `G-n` without a `§14`/`§20` qualifier; every one I sampled resolves to a §14 subject (`LSQv2_LoadQueueRAW_SubBlock_Spec.md:187-190`, `LSQv2_Block_Spec.md:738/740/741`, `LSQv2_LSQParentCL_SubBlock_Spec.md:281`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:337`), and every §20-G citation I found is section-qualified ("ADR §20 G-12" etc.).
Impact: the rule as written certifies an ambiguity that now exists; future bare citations of a reused number misresolve silently.
Fix: amend :232 — "since 2026-10-08, capital-G also numbers §20's five-review batch; always write `§14 G-n`/`§20 G-n`."

### A1-12 [MINOR][RECORD] — The five-review response's §8 self-assessment ("Nothing is left unrouted") was falsified by the follow-up verification, and the resulting 27-OPEN tally exists only in a commit message.

Evidence: `docs/reviews/response_2026-10-08-lsqv2-five-review-response.md:500` "**Nothing is left unrouted.** All seven blockers now have a ruling … the four external obligations have owners". Commit `1d3c55aaca`: "Five-review verification round (179 findings, HEAD 63a3f796e1): ADDRESSED 114 | **PARTIAL 33 | OPEN 27** | REFUTED 5." `grep -rn "OPEN 27|179 findings" docs/` → **0 hits** — no document carries the tally or its itemization.
Impact: the response's §8 cannot be used to reconstruct what verification found open; the only artifact that records 27 OPEN is git history, which implementers don't read.
Fix: annotate response §8 (or status.md) with the verification tally and the disposition of the 27.

### A1-13 [MINOR][CONSISTENCY] — CONTEXT's R5 visibility record repeats the pre-M1 vacuity rationale with no sta_done pointer, although the ADR's own copy carries the supersession marker.

Evidence: `docs/superpowers/o3_execute/CONTEXT.md:768`: "It SUBSUMES the addr-ready condition (**an addr-unknown store has no PSQ entry ⇒ outside the PSQ**)" — the argument §20 M1 falsified ("The quantifiers falsify it", `…0043….md:223`) stated flat. The ADR's copy is marked: `…0043….md:134` "**[SUPERSEDED IN PART by §20 M1: both facts this ruling rests on are empty-set universals …]**". (CONTEXT does carry the correction elsewhere — `sta_done` records at `CONTEXT.md:829/874/878` — but the R5 record itself has no forward pointer.)
Impact: a reader of the R5 record alone re-derives the pre-M1 rule; the record set's own lesson (`CONTEXT.md` delivery-unit record) is that corrections must live at the consumer.
Fix: append "(amended by §20 M1 — see the `sta_done` record)" to `CONTEXT.md:768`.

---

## Coverage (verified clean this session)

**Gate claims (re-run at HEAD):**
- `python3 tools/diag/homes_dependent_census.py` → "rulings parsed : 45", "clean=45  with-unlisted=0", **GATE 3 PASS, exit 0** — matches the record (`1d3c55aaca`, `720fef444f`). The 45 = 45 `- **§20` bullets (grep -c).
- Live-open-marker census over the 15 specs' §8 sections (bullet/table extraction + `OPEN|still open|needs an architect|TBD|TODO` grep excluding closed/struck/tombstoned contexts): **0 genuinely-open entries**; all ~113 register entries are CLOSED/STRUCK/RULED/registered/None. Matches the "0 live open-markers" gate claim; refutes ADR line 7's "~21 live" (see A1-2).
- LF-only: `grep -c $'\r'` = **0** on all 15 specs — matches Status line 9.
- W-row/W6 claims: the lone `W6` exists only as a labelled SPLIT note (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:28`); parent W6a/W6b split present (`…LSQParentCL…:60-61`); parent W6a no longer keeps `rar_reg` (`…LSQParentCL…:296` "rar_reg is DELETED … must not be re-added"); RAW's vsq_id re-key present (`…LoadQueueRAW…:22`). The five-pass commit hashes in Status line 9 (`fc69d93e7c 4df5fa3018 f745c2b718 e8cf02c66b 0bd8fafca9`) all exist with the described subjects.

**ADR internal coherence markers present (spot-checked pairs):** §4 → §14 G-5 (`:47`); §7/§11/§14 G-13 → §15 R4 (`:71`, `:114`, `:159`); §13 R5 → §20 M1 (`:134`); §15 R1 → §20 M2 + G-1 (`:170`); §17 `VecUopEntries` → §20 (`:192` "SUPERSEDED by §20, which DELETES the parameter"); §17 g-V4-adjacent RAW-fire sentence struck in place (`:197` "~~…~~ **STRUCK at §20**"); §19 EMPTY-claim corrected twice (`:211`, `:217`). Missing markers are A1-3 (G-7) and A1-4 (G-10).

**§8 register layer:** counted every entry in all 15 §8 sections (Block's §8 is a v1-delta/application register, not open-items; RAR `None.`; VLQ `None — …resolved`; RAW 1; LRQ 6; LoadUnit 4; LQSupport 3; Parent 24; MergeBuffer 10 numbered; PSQ 15; StoreSetCL 10; StoreUnit 10; Testbench 5; VectorLSQ 10; VSQ 15). Every entry is closed, struck, or explicitly declared ("REGISTERED, no open flag" — `…StoreSetCL…:222`). StoreSetCL's "Flagged to the coordinator" block (`:234-238`) is itself all RESOLVED/CLOSED/deferred-to-a-reviews-file. The four status.md-live items and the two A1-5 defects are visible only outside these registers.

**CONTEXT.md term records verified current (10 spot-checks):** cflow (`:591-593`, nsLsElem rename noted), nsLsElem (`:667`), sta_done (`:829` + G-2 `:874` + G-3 clear-at-admission `:878`), ORB/ORBSize (`:599-601`, `:619-628` + §17-vs-§2 reconciliation record), NSQ (`:623-625`, nsLsElem=2 correct), LRQ (`:651-653`), tlb_hint + store transaction table (`:900+`, G-11/G-11a/G-16/G-19), W4a/W4b split record, M2/M4/M5/M6 records, G-1's psLsElem_latched record. Defects: A1-6 (ls_insts/VecUopEntries), A1-7 (G-18 formula), A1-13 (R5 record). Gaps noted but not contradicted: no CONTEXT record for §20's NSQ head-priority or LRQ `scheduled`-birth rulings.

**Plans:** all three Status lines correctly SUPERSEDED/COMPLETE-historical (`2026-10-02-plan-set-lsq-v2.md:4`, `…-spec-set.md:8`, `…-refinement.md:3`); the refinement plan cites the five-pass commits `fc69d93e7c→e8cf02c66b` (verified) and its "ADR 0043 §15–§20" note matches ADR content; ADR Status line 11's pointer "(§3, Rev S3)" resolves (plan §3 exists; revision-history row `:374` "S3"). The plan Status lines omit the 2026-10-08 five-review round (same staleness as ADR line 3, recorded here for the plans slice's cross-check).

**Q-number arithmetic in Status line 5 that IS correct:** "the ADR carries 11 `Q`-numbers, `CONTEXT.md` 8" (grep unique counts: 11 and 8). "36 open flags" consistent with §16's corrected 54 = 36+15+3 (`:178`).

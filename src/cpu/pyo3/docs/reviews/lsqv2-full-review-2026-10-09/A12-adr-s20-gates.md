# ADR 0043 §20 as a verification instrument — LSQv2 review 2026-10-09

Reviewer A12 (read-only). Scope: §20's **Closing note** (`ADR:289`) rules that a ruling is delivered as a
per-ruling checklist (`Homes:`) and verified by three *mechanical* gates — (i) live-open-flag census,
(ii) W-row seam matrix, (iii) `tools/diag/homes_dependent_census.py`. I ran all three, tried to defeat
them, and measured whether the checklist shape can serve as the instrument.

## Verdict

Gate (iii) parses **all 45** of §20's bullets at HEAD (`ADR:223`–`ADR:287`; independently counted with
`awk 'NR>=220 && NR<=289 && /^- /' | wc -c` → 45), so the "25 of 43" parse defect the tool's own comment
records is **fixed** — but it still prints `GATE 3 PASS` for reasons that are not the checklist being
complete: it validates **45 of the 98 `Homes:` clauses in the ADR** (the 53 added to §12–§19 by
`1d3c55aaca` are outside its regex), it obtains its PASS by discarding **106 of 390** extracted
identifiers as "ambient vocabulary", and it counts a `NOT a dependent: X` disclaimer as `X` being a
home. Gates (i) and (ii) have **no machine artefact at HEAD**: (ii)'s only existence is a reviewer's
manual table last run two fix-passes ago (`A7a-wrow-seams.md`: 30 seams, 24 clean / 4 MISMATCH /
2 PARTIAL / 1 CONTRADICTED), and its declared machine form `test_wrow_census.py` (`Parent:266`) has no
test directory. `tools/diag/transport_census.py` — which the charge named as the second gate to run — is
**not** the seam matrix (it is the BPU/BAC L1/L2 runtime census) and **exits 1 at HEAD**. Because of
this, one live BLOCKER-class un-faithfulness survives all three gates: **§20 M4's ruled payload tuple is
not in the specs, and Block §3.5(a) explicitly declines the load half while calling a ruled question
unsettled.** The checklist is not yet capable of being the verification instrument: extending `Homes:`
to §12–§19 (0→53) added checklist surface without moving the instrument's denominator or its granularity.

## Findings

### F-01 [BLOCKER][A] §20 M4's ruled tuple (`field_idx`, `chunk_idx`) is absent from the load port at M4's own named home, and gate (iii) structurally cannot see it
- Where: `Block:375`, `Block:377` (M4 home 1), `LoadUnit:59`, `VectorLSQ:47`, `VectorLSQ:48`, `Parent:55` (W2), `ReadOperand:87`–`:92`; ADR home: `ADR:226`
- Quote (ADR, ruling): "**RULED:** the shape fields ride the **two vector execute ports** — `execute_vec_load` and `execute_vec_store` each gain `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`" (`ADR:226`)
- Quote (spec, refusal at the named home): "They ride `execute_vec_store` alone (the load side's carrier is not ruled here — **the load port row above is deliberately unchanged and the question is reported, not settled**)." (`Block:377`)
- Why it is a defect: premise — `ADR:226` rules the eight-field tuple onto **both** ports. Inference — at HEAD `field_idx`/`chunk_idx` appear on a port signature in exactly **2 of ~16** restatement sites (`Block:375` store row, `StoreUnit:54` store row); every `execute_vec_load` signature omits them (`Block:374`, `LoadUnit:59`, `VectorLSQ:47`, `Parent:55`, `ReadOperand:87`, `TB:67`), and six `execute_vec_store` restatements omit them too (`VectorLSQ:48`, `Parent:55`, `TB:67`, `TB:154`, `ReadOperand:91`, `StoreUnit:16`) even though `ReadOperand:84` asserts its copies are "**the same field spellings** LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1 and the parent's W2 carry". Contradiction — `VectorLSQ:126` computes the SEGMENT address as `base + (e × (nf+1) + field_idx) × (EEW/8)` and `VectorLSQ:208`/`VectorLSQ:251` rule that `field_idx` is "**an explicit payload field (Q-4's ruling; no `mod` arithmetic**)", so it is not derivable from `uop_idx`; the per-instruction record `ls_insts[rob_idx]` (`VectorLSQ:70`) deliberately excludes it and `G-5`'s IQ-entry triple is `{entry_id, mb_index, dest_vec_reg}` (`ADR:259`, `IQ_Block_Spec:423`–`:425`). A SEGMENT/INDEXED-chunking **vector load's** address therefore has no carrier anywhere in the set — an obligation with no home, and a ruled item presented as unsettled (BRIEF §2 calls this the highest faithfulness class).
- Gate blindness (the point of this slice): gate (iii) reports `M4 ok (6 ids, 12 listed files)` because `identifiers()` reduces any backticked token containing `(` to its head word — for M4 the ruled tuple `(vecMode, eew, …, field_idx, chunk_idx)` has an empty head word and is dropped, so `field_idx` **never enters the identifier set** (measured: `M4 ids: ['nsLsElem − psLsElem','vecMode','vstart','nsLsElem','execute_vec_load','execute_vec_store','uop_idx','VecLSQUop','uops[]']`). Gate (i) cannot see it either: the site carries **no `[g-*]` flag id**. Gate (ii) is not mechanised, and even manually it checks parent↔consumer rows, not ADR→spec. So all three gates pass over the defect.
- Restores: ADR 0043 §20 M4 (and §20 G-13's "EVERY SITE THAT RESTATES" principle for the port-shape group)
- Fix direction: rule the load port explicitly — either add `(field_idx, chunk_idx)` to `execute_vec_load` at all six load restatements and to the five store restatements that dropped it, or amend M4 to scope them to the store port **and** give the load's SEGMENT field index a named carrier; delete the "not settled" clause either way. One signature, restated identically at every site.

### F-02 [MAJOR][E] Gate (iii) validates 45 of 98 `Homes:` clauses — the §12–§19 half of the checklist, which `1d3c55aaca` added *in response to* the 2026-10-08 finding, is unchecked by any instrument
- Where: `homes_dependent_census.py:123` (parse regex `^- \*\*§20(?: ([^—\n]+?))? —`); `ADR:219`–`ADR:289`; §12–§19 clauses at `ADR:123`–`ADR:218`
- Quote: `m = re.match(r"^- \*\*§20(?: ([^—\n]+?))? —\s*(.*)$", raw)` (`tools/diag/homes_dependent_census.py:123`)
- Measured: bullets carrying `Homes:` **before** §20: `0` at `47453ac276` → `53` at `1d3c55aaca`/HEAD (§12 4, §13 6, §14 17, §15 5, §16 9, §17 7, §18 3, §19 2); total `Homes:` lines in the ADR 99, of which 46 in §20. The gate's denominator is unchanged at 45, so it checks 45/98 = **46 %** of the checklist the closing note rules to be the delivery unit.
- Applying the shipped logic (same `identifiers`, same `AMBIENT = 10`, same `states_rule`) to those 53 unchecked clauses: **32 of 53 report candidate unlisted dependents, 92 (ruling, file) pairs** — none of which has ever been adjudicated by a gate or recorded as not-a-dependent. **Honest calibration:** I hand-checked one sample, §19 `g-7` (`bc_free_sq_entries`, flagged `VectorLSQ`/`LQSupport`/`RAW`/`StoreSetCL`/`DTLBProbeCL`): the real consumer set is exactly `Block`(2), `Parent`(2), `PSQ`(3), `VSQ`(3), `TB`(2) — all listed except the test site — so that finding is heuristic noise. The claim is therefore "**half the checklist is unchecked**", not "the unchecked half is wrong".
- Restores: §20 Closing note gate (iii); the 2026-10-08 review's conclusion that the checklist cannot be the instrument
- Fix direction: make the parser section-agnostic (`^- \*\*.*§\d+`/every ruling bullet carrying `Homes:`) and assert the parsed count against the ADR's own `Homes:` line count; print and fail on `rulings parsed < Homes clauses`.

### F-03 [MAJOR][E] The gate's PASS is produced by an identifier-suppression heuristic, and three rulings are checked vacuously
- Where: `homes_dependent_census.py:88` (`AMBIENT = 10`), `:236`, `:251`–`:254`; `ADR:289`
- Quote: "`AMBIENT = 10 # of 19 files: an identifier this widespread is vocabulary, not a dependent. Without this the gate fires on every ruling (visibility/write_addr/nsLsElem appear everywhere)`" (`:88`–`:90`, verbatim `AMBIENT = 10`)
- Measured at HEAD: identifiers extracted across the 45 rulings **390**; dropped as ambient **106** (27 %) — the dropped set includes the load-bearing keys `write_addr`, `sta_done`, `nsLsElem`, `psLsElem`, `vsq_id`, `rob_idx`, `uop_idx`, `entry_id`, `mb_index`, `dest_vec_reg`, `sq_snap`, `block_ref`, `is_frag1`, `translate_req`, `epoch`, `stale`, `drained`, `squashed`, `allocated`, `executed`, `visibility`, `UnalignQueue`. With the suppression disabled in memory, the same code reports **35 of 45 rulings with unlisted dependents, 232 (ruling, file) pairs** — i.e. the shipped PASS is a property of the filter, not of the checklist. Three rulings are vacuous even with the filter left on: `idless-the-unalignqueue-tombstone-reaches` (**0** core ids — its only substantive identifier `UnalignQueue` is suppressed as ambient), `idless-nsq-head-priority-closes-the-starvation` (**0** ids), `G-16` (**1** id). A gate is blind to exactly what it does not parse: for these three, no file can ever be reported.
- Restores: §20 Closing note — "for each ruling, every file that states a rule about its identifiers is either named … or recorded as not-a-dependent"
- Fix direction: keep the suppression but make it *auditable*: print the per-ruling dropped set (it does: `ambient_dropped` in `--json`) as a **required** reviewer adjudication list with a recorded disposition, and fail a ruling whose core-identifier count is 0 (a ruling with no checkable identifier must be reported, not passed).

### F-04 [MAJOR][E] "Recorded as not-a-dependent" is implemented as mere text presence, which makes the checklist self-certifying
- Where: `homes_dependent_census.py:195`–`:202` (`listed_files()` scans the whole `Homes:` string); disclaimers at `ADR:243`, `ADR:245`, `ADR:248`, `ADR:250`, `ADR:253`, `ADR:268`, `ADR:285`, `ADR:287`
- Quote: "**NOT dependents (recorded so the extractor can be refined):** `LQSupport`, `LoadUnit`, `StoreSetCL`, `VectorLSQ`, `VirtualStoreQueue`, `WriteBack`" (`ADR:287`, G-22)
- Measured: 8 rulings carry a `NOT a dependent` clause, and in **every one** the disclaimed files are absorbed into `listed_files`. E.g. G-22 (`ADR:287`) → listed `{Block, LQSupport, Parent, LoadUnit, PSQ, StoreSetCL, StoreUnit, VectorLSQ, VSQ, WriteBack}` although the clause names `LoadUnit`/`LQSupport`/`StoreSetCL`/`VectorLSQ`/`VSQ`/`WriteBack` **only to disclaim them**; same for the `stale_count` ruling (`ADR:243`, disclaiming StoreUnit + VSQ), `entries[i].fault` (`ADR:245`, VLQ), `LRQ scheduled` (`ADR:248`, WriteBack), `write_data` (`ADR:253`, LoadUnit + WriteBack), `R4 ring-distance` (`ADR:250`, DTLBProbeCL), G-13 (`ADR:268`, RAR), G-21 (`ADR:285`, RAW/RAR/LRQ/MB/VLQ/DTLBProbeCL). Two consequences: (a) the disclaimer is accepted with **no evidence check** — the gate cannot distinguish "this file is a home" from "this file is not a dependent"; (b) because listed files are skipped for **all** of a ruling's identifiers (`:251`–`:254`), one disclaimer silently masks any *genuine* unlisted dependent that file has on a different identifier of the same ruling. Fastest route to a PASS becomes naming a file in order to disclaim it — this is the round's own lesson ("route by *consumer*, not by ruling name") inverted.
- Fix direction: parse the clause into `Homes:` and `NOT-a-dependent:` sub-lists; treat only the former as coverage, and require each disclaimer to carry a verifiable witness (the disclaiming file must NOT contain a row/bullet for any of the ruling's other core identifiers) — otherwise report it.

### F-05 [MAJOR][E] Gate (ii) — the W-row seam matrix — has no artefact; its machine form is an unwritten test, and `transport_census.py` is not it
- Where: `ADR:289`; `Parent:266`; `docs/reviews/lsqv2-delivered-state-review-2026-10-07/A7a-wrow-seams.md:22`–`:53`, `:292`–`:297`; `tools/diag/transport_census.py:1`–`:32`
- Quote: "**(ii)** the **W-row seam matrix** (producer → consumer: does the payload agree, does the row exist), which is the unit that has caught every cross-file defect in this set" (`ADR:289`)
- Measured: (1) no script in `tools/diag/` produces a seam matrix (`ls` → `commit_log.py diff_spike.py ff_divergence.py homes_dependent_census.py key_probe.py sched_pathkey_probe.py transport_census.py`; `grep -rln 'STILL OPEN' tools/` → no match, so gate (i) has no script either). (2) `transport_census.py` is the **L1/L2 BPU/BAC transport census** ("Run one ELF and dump the 2A.4' transport census — the acceptance instrument for the L1/L2 transport"), and at HEAD it dies on import: `ModuleNotFoundError: No module named 'pymtl3'`, **exit 1**. (3) The only artefact of gate (ii) is a human table, last run 2026-10-07 on a pre-`1d3c55aaca` tree: 30 seams, **24 clean / 4 MISMATCH (W4b, W5, W16, W19) / 2 PARTIAL (W11, W15) / 1 CONTRADICTED (W21)** — so its last recorded run did **not** pass. (4) Coverage of the row set is adequate in that run (28 rows declared at `Parent:54`–`:81` = W1,W2,W2a,W3,W4,W4a,W4b,W5,W6a,W6b,W7–W21 minus W6, +2 non-W routes = 30), and I re-sampled 10 rows at HEAD — 9 agree at both ends, see *Checked and clean*; W2's store half disagrees (F-01). (5) The machine form exists only as a future obligation: `| test_wrow_census.py | §1.2b's row index and the table **agree** — the census and the table list the SAME 28 rows …` (`Parent:266`), and `ls pymtl3/o3-block-tests/ | grep -i lsqv2` → **no directory**.
- Consequence for §20 as an instrument: two of the three "mechanical gates" are not mechanical, and the one that is (gate (iii)) validates the checklist's file list, not the specs' content. The closing note's claim that "a ruling is delivered as a per-ruling checklist … and verified by three mechanical gates" is, at HEAD, one gate plus two review habits.
- Fix direction: gate (ii) needs an instrument before any further "closed" claim — parse `Parent §1.2b` rows and each callee §1.1/§1.2/§1.3 row, compare the field lists and bounds, and fail on a payload-set difference (which is exactly what would have caught F-01: 6 of 8 `execute_vec_store` restatements and all `execute_vec_load` restatements differ from `Block §3.5(a)`'s signature).

### F-06 [MAJOR][A/E] The ADR's own status lines assert spec-state facts that are false at HEAD — the `grep = 0 / verified` attestation class, left in the authority
- Where: `ADR:7`, `ADR:9`, `ADR:217`; `status.md:18`, `status.md:32`, `status.md:78`
- Quote 1: "**§14 and §15 are applied in the normative bodies but NOT in the sibling files' §8 registers**, leaving ~21 live "still open" presentations across 7 files … **There are open items.**" (`ADR:7`)
- Quote 2: "Every spec file is verified LF-only (`CRLF = 0`) with its **§0–§9 heading structure unchanged**." (`ADR:9`)
- Measured, refuting quote 1: `grep -rn 'STILL OPEN' docs/block_spec_cl/LSQv2_*.md | wc -l` → **0**; `grep -rniE 'still open'` → **3**, all inside struck/closed sentences (`RAW:155`, `VectorLSQ:238`, `VectorLSQ:247`); §8 registers carry CLOSED tombstones for the §14/§15 flags (`LQSupport:162`/`:164`/`:166`, `MergeBuffer:221`–`:228`, `StoreUnit:306`, `PSQ:378`, `StoreSetCL:225`, `VSQ:317`). `ADR:217` already says the opposite ("an audit now finds no §8 register presenting a ruled flag as open"), so the document contradicts itself at its two most-read lines, and an implementer who reads `ADR:7` will hunt 21 non-existent open items.
- Measured, refuting quote 2: CRLF is clean (`grep -c $'\r'` → 0 for all 19 files) but **14 of the 15 specs have no §9 heading** (only `LSQv2_Block_Spec.md` has `## 9.`); the true statement is `status.md:18`'s "15/15 §0–§8 skeletons", which `status.md:78` ("`§0–§9` skeletons verified correct") contradicts.
- Why this matters to §20-as-instrument: the closing note rules this class "**deleted rather than re-certified** — four of seven were false and two were unachievable". The sweep removed it from the 15 specs and left two false instances in the authority and the status file — and neither gate (i) nor gate (iii) reads the ADR's own Status lines, so no instrument can catch it.
- Restores: §20 Closing note (attestation ruling); §20's "Net: zero open flags" correction at `ADR:217`
- Fix direction: rewrite `ADR:7`/`ADR:9` as dated historical statements (or delete the numbers), and state one current-state line per claim with the command that reproduces it; make gate (i) cover the ADR's own status lines.

### F-07 [MINOR][E] The gate has no parse-completeness or minimum-coverage assertion, and `--ruling` passes vacuously
- Where: `homes_dependent_census.py:114`–`:150`, `:228`, `:286`, `:318`; `ADR:223`–`ADR:287`
- Quote: "the gate passed on a partial parse of 25 of 43 rulings" (`homes_dependent_census.py:122`)
- Measured: parse completeness is correct **today** (45 tool vs 45 bullets) — but that is luck, not an assert: nothing compares `len(rulings)` to the section's bullet count or to the ADR's `Homes:` count (99 lines). And `--ruling G-99` (a nonexistent id) prints `clean=0 with-unlisted=0` followed by `GATE 3 PASS`, **exit 0** — a typo'd filter converts the gate into a no-op that reports success. `--ruling G-1` over-matches 11 rulings (`:228` uses a substring test), so the filter cannot be used to check one id either.
- Fix direction: assert `parsed == count of §-ruling bullets carrying Homes:` (fail loudly otherwise); make `--ruling` exact-match and exit 2 when it selects zero rulings.

### F-08 [MINOR][E] The gate is file-level only — it never checks the §-pointer a `Homes:` clause names, so a wrong home passes
- Where: `homes_dependent_census.py:195`–`:202`; `ADR:223` (M1), `ADR:227`/`ADR:262` (M5/G-9), `ADR:228` (M6), `ADR:263` (G-10)
- Quote: "**the former `PSQ §3.1a` cite was phantom (that spec has no §3.1a; the set edge is §3.1)**" (`ADR:223`); "**`Block §2.3` DROPPED (phantom: 0 `is_frag1` occurrences)**" (`ADR:227`); "the former "§3.10" citation was phantom" (`ADR:263`)
- Measured: four §20 rulings record that their own `Homes:` pointers were phantom, all caught by human adversarial checking; `listed_files()` matches file aliases only, so no instrument re-checks pointers. I built the missing check myself: **620** `file §n` targets across the 45 clauses, **0 dangling at HEAD** (my scan's 3 candidates were artefacts of my own alias selection — verified live: `LSQv2_Block §6.2`, `IQ_Block_Spec §4.6` at `IQ:407` with the three rows at `:423`–`:425` exactly as G-5 cites, `ReadOperand §3.5` at `:387`). So this is a residual-risk finding, not a content defect.
- Fix direction: resolve each `Homes:` `file §n` against the target file's heading list and report a pointer that has no heading.

### F-09 [MINOR][E] `status.md`'s "0 malformed tables" is false at HEAD, and it is one of the numbers the gate set reports as clean
- Where: `status.md:18` (`19/19 LF-only, 0 malformed tables, 15/15 §0–§8 skeletons, 0 live open-markers, all structural parity at HEAD`), `status.md:32`
- Measured: 2 malformed rows — `Parent:266` (`|` count 4 against a 2-column header at `:254`) and `VSQ:40` (7 against the 5-column header at `:34`). Both rows render as broken tables in Markdown.
- Restores: §20 Closing note's demand that numeric self-attestations be deleted or made reproducible
- Fix direction: the two rows need their embedded `|` escaped (`\|`) — note `Parent:266` already contains `` `W<base><a\|b>` `` elsewhere, so the pattern is established; and replace the claim with the command that produces it.

### F-10 [MINOR][E] Four sites still present a landed sibling edit as pending — the live-open class gate (i) is keyed away from, because none of them carries a flag id
- Where: `VLQ:34`, `VSQ:49`, `PSQ:56`, `Block:377` (the last is F-01's)
- Quote: "the MergeBuffer's W5 edge **is being aligned** to the same pair (MB §1.2 …; **the V family's pass carries that edit**)" (`VLQ:34`) — against `MB:57`, which already reads "**`(tid, [(lq_idx, rob_idx)])`** … (VLQ §1.1 `mark_committed(tid, marks: [(lq_idx, rob_idx)])`; C1-6/M16)". Likewise `VSQ:49` "The parent's W-row that publishes it is the parent spec's edit" against `Parent:78` (`W20` exists), and `PSQ:56` "the parent's read-mesh row for this export is the parent spec's edit" against `Parent:71` (W16 already aggregates both halves).
- Why it is a defect: an implementer reading the child spec concludes the payload/export is not yet settled; the closing note's defect class ("the §8 register says OPEN while the file's own body says RULED") recurs here in present-prose form, and gate (i), keyed on *flag ids*, cannot fire on it (`grep -rn 'STILL OPEN'` → 0; no `[g-*]` at these four sites).
- Fix direction: convert in-progress ownership prose into landed cross-references (`see Parent §1.2b W20`) and have gate (i) scan the present-prose open vocabulary (`is being aligned`, `carries that edit`, `not settled`, `is the parent spec's edit`) in addition to flag ids.

### F-11 [MINOR][A] §20's own numeric self-claims are not reproducible at HEAD, and its title undercounts the rulings it contains
- Where: `ADR:257` (G-3), `ADR:219` (§20 title), `ADR:261` (G-7, for contrast)
- Quote: "The bit has **104 occurrences**, **one setter** (`write_addr`) and **one clear** (the cancel path)" (`ADR:257`)
- Measured: `cat docs/block_spec_cl/LSQv2_*.md | grep -o 'sta_done' | wc -l` → **205**, so the 104 is unreproducible by the only grep that claim invites (it is a dated count, not a current-state fact — same class as F-06). Verified **true**: G-7's "`**11** sites across five LSQv2 specs say *read by ReadOperand (Phase A)*`" (`ADR:261`) → 11 occurrences in exactly 5 files; G-18's `m = n + 2 = 9`, `2^(m−1) = 256` at `VSQSize = 128` (n = 7) is arithmetically consistent; §20's `ORBSize` reconciliation's `80 ≥ 16` (parity, 64+16) and `20 ≥ 16` (minimal, 16+4) reproduce from `Block:176`–`:177`, `Block:194`, `Block:232`. And the §20 title — "eight rulings + two authority reconciliations + **the 2026-10-08 five-review grill — nine rulings G-1…G-9**" (`ADR:219`) — undercounts: the section holds **45** bullets and ids **G-1…G-22**; `ADR:3`'s Status summary repeats the same undercount. A reader navigating by the heading cannot find G-10…G-22.
- Fix direction: date-bound every count ("104 at `eabc1d9e62`") or delete it; make the §20 heading state the actual ruling and id ranges.

### F-12 [MINOR][A] G-13's "delete the fabricated citation" ruling is no longer verifiable by grep — the ADR now contains the phrase it called nonexistent
- Where: `ADR:268`, `Block:335`, `TB:65`
- Quote: "the citation *"ADR §20: never a per-uop value; there is no decode pre-slice"* **does not exist** — ADR 0043 contains no `pre-slice`, no `per-uop value` … and must be **deleted, not kept**" (`ADR:268`)
- Measured: `grep -rn 'pre-slice' docs/block_spec_cl/LSQv2_*.md` → 3 hits, none of them the fabricated attribution: `Block:335` keeps the *claim* with the ADR cite removed ("instruction-level, never a per-uop value, never a decode-time per-uop pre-slice …"), and `TB:65` cites **§20 G-13 by name** — which now legitimately contains the words (`grep -c 'pre-slice' ADR` → 1, at `ADR:268` itself). So the ruling was complied with; but the compliance check "grep = 0" is now structurally unachievable, the exact failure mode §20's closing note names for the attestation class. **Reported as a method finding, not a spec defect** (evidence rule 6).

## Checklist-shape measurement (charge item 2)

| quantity | measured value | how |
|---|---|---|
| §20 top-level bullets | **45** | `awk 'NR>=220 && NR<=289 && /^- /' \| wc -l` |
| …parsed by gate (iii) | **45** (id-carrying 28, id-less 17) | tool header `rulings parsed : 45` |
| §20 bullets with a `Homes:` clause | **45 of 45** | tool: zero `NO HOMES CLAUSE` rows |
| §20 bullets with **no** `Homes:` | **0** | id. |
| §20 sub-bullets (not separate rulings) | **3** (`ADR:237`–`:239`) | `awk … /^  - /` |
| rulings in §20 the gate cannot check at all | **1** — the Closing-note process ruling (`ADR:289`) is a paragraph, excluded by the parser's own stop condition (`:139`) | read |
| `Homes:` clauses in the whole ADR | **99** lines (53 in §12–§19, 46 in §20) | per-section count |
| …validated by gate (iii) | **45** → **46 %** | F-02 |
| identifiers extracted / dropped as ambient | **390 / 106** (27 %) | F-03 |
| rulings with ≤ 1 core identifier (vacuous) | **3** | F-03 |
| rulings whose disclaimer text counts as coverage | **8** | F-04 |
| unlisted-dependent pairs reported with the ambient filter **off** | **232 across 35 rulings** | F-03 |
| unlisted-dependent pairs reported as shipped | **0** (clean=45) | gate output |
| `Homes:` §-pointers checked by any instrument | **0 of 620** | F-08 |
| gates that are mechanical | **1 of 3** (no script for (i) or (ii)) | F-05 |

**Conclusion.** The per-ruling checklist cannot yet function as §20 rules it should. `1d3c55aaca`'s
extension of `Homes:` to §12–§19 (measured 0 → 53) did **not** fix it: it doubled the checklist while the
instrument's denominator stayed at 45, so the newly-checklisted half is still unchecked (F-02), and the
granularity problem — file names, not sections, fields, or payload equality — is untouched (F-01, F-08).
The one content-level defect this reviewer found in §20's own named homes (F-01) is invisible to all
three gates for three different structural reasons, which is the operative evidence that the gates are
keyed on artefacts (flag ids, file lists, W rows) rather than on whether the ruled change is present.

## Raw command outputs relied on

```
$ python3 tools/diag/homes_dependent_census.py            # at HEAD 720fef444f
GATE 3 — unlisted-dependent search   (0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md)
  rulings parsed : 45
  spec files     : 19
  …  M1 ok (6 ids, 8 listed files) … M4 ok (6 ids, 12 listed files) …
  …  idless-the-unalignqueue-tombstone-reaches ok (0 ids, 2 listed files)
  …  idless-nsq-head-priority-closes-the-starv ok (0 ids, 4 listed files)
  …  G-16 ok (1 ids, 10 listed files) … G-18 ok (15 ids, 9 listed files)
  clean=45  with-unlisted=0
  ambient identifiers (in >= 10 files — vocabulary, not dependents):
    C_MA, MaxFlowNum, UnalignQueue, VLEN, allocated, block_ref, data, dest_vec_reg, drain, drained,
    e = 1, entry_id, epoch, executed, free, is_frag1, location, log2, lq_idx, mb_index, miss, next,
    nsLsElem, once per, paddr, psLsElem, require, rob_idx, sq_idx, sq_snap, squashed, st_addr_ready,
    stale, translate_req, uop_idx, vaddr, violation, visibility, vl = 0, vsq_id, vstart, write_addr
  GATE 3 PASS — every identifier's files are named by their ruling.   EXIT=0

$ python3 tools/diag/homes_dependent_census.py --ruling G-99
  rulings parsed : 45
  spec files     : 19
  clean=0  with-unlisted=0
  GATE 3 PASS — every identifier's files are named by their ruling.   EXIT=0

$ python3 tools/diag/transport_census.py
  … from pymtl3 import (
  ModuleNotFoundError: No module named 'pymtl3'                          EXIT=1

$ awk 'NR>=220 && NR<=289 && /^- /' ADR | wc -l                  -> 45
$ awk 'NR>=220 && NR<=289 && /^  - /' ADR | wc -l                -> 3
$ awk 'NR>=220 && NR<=289 && /Homes/' ADR | wc -l                -> 46
$ grep -c 'Homes:' ADR                                           -> 99
$ for c in 47453ac276 1d3c55aaca HEAD; do Homes in §1-§19; done  -> 0 / 53 / 53
$ grep -n '^## 8\.' etc: §20 bullets at 47453ac276               -> 43

# in-memory recomputation (module loaded read-only; no tool edited)
rulings parsed: 45  files: 19   bullets with empty homes: []
ids total=390  core(after ambient filter)=284  dropped-as-ambient=106
rulings with <=1 core identifier: [('idless-the-unalignqueue-tombstone-reaches',0,1),
                                   ('idless-nsq-head-priority-closes-the-starv',0,0), ('G-16',1,1)]
AMBIENT OFF -> rulings with unlisted dependents: 35   total (ruling,file) pairs: 232
unchecked §12-§19 rulings with a Homes clause: 53
  of which report unlisted dependents (filter ON): 32   total pairs: 92
M4 ids: ['nsLsElem − psLsElem','vecMode','vstart','nsLsElem','execute_vec_load',
         'execute_vec_store','uop_idx','VecLSQUop','uops[]']   -> 'field_idx' present? False

# live-open-flag census (built here; gate (i) has no script)
STILL OPEN : 0     TODO : 0     FIXME : 0     'TBD' : 3 (all past-tense/closed)
'open item' : 9 (all "no open item" / closed)   g-flag tokens: 35 distinct
flag-id occurrences classified as open-presenting after closure-word filter: 0
present-prose open/deferred presentations: 5   (Block:377, VLQ:34, VSQ:49, PSQ:56, + Parent:266 self-note)
$ grep -rniE 'still open' LSQv2_*.md | wc -l   -> 3  (all struck/closed sentences)

# structural claims
CRLF: 0 in all 19 checked files
headings: 15/15 have §0..§8 ; 14/15 have NO §9 (only LSQv2_Block_Spec.md)
malformed table rows: 2  (Parent:266 pipes 4 vs 3 ; VSQ:40 pipes 7 vs 6)
sta_done occurrences: 205      'read by ReadOperand' occurrences: 11 in 5 files
field_idx on a port signature: Block:375, StoreUnit:54 only; absent from 11 other restatements
Homes §-pointers: 620 checked, 0 dangling at HEAD
bc_free_sq_entries files: Block 2, Parent 2, PSQ 3, TB 2, VSQ 3 — all in §19 g-7's Homes except TB
```

## Checked and clean

- **Gate (iii) parse completeness** — 45 parsed vs 45 bullets (independently counted); the id-less form and
  the bold `**Homes:**`/bare `Homes:` forms are both handled (`:123`, `:130`, `:144`), so the 2026-10-08
  "25 of 43" failure is genuinely fixed at HEAD, and `--json` works and reports `identifiers_checked` +
  `ambient_dropped` per ruling.
- **`Homes:` presence** — all 45 §20 rulings carry a clause (0 `NO HOMES CLAUSE`), so the checklist
  *shape* requirement of the closing note is met inside §20.
- **Gate (ii) manual re-sample, 10 rows** (charge asked for 10): `W1` ↔ `Block §3.1` `iq_dispatch_echo` and
  `IQ_Block_Spec:423`–`:425` (`entry_id`/`mb_index`/`dest_vec_reg` — all three declared, G-5 (i) landed);
  `W2` load ↔ `LoadUnit:59` ↔ `VectorLSQ:47` ↔ `Block §3.5(a):374` (identical 18-field list); `W2a` ↔
  `MergeBuffer` (`vec_exec_context(tid, mb_index, vma_mask, old_vd)`) agrees; `W4a` ↔ `PSQ §3.9`/`PSQ:269`
  agrees and both state `W4a` = DTLB re-issue only (the `ADR:229` reconciliation landed); `W4b` ↔
  `RAW:44` — the parent row's payload is "the callee's declared payload verbatim (RAW §1.1 …)", agreeing;
  `W5` ↔ `VLQ:34` ↔ `MB:57` agree on `(tid, [(lq_idx, rob_idx)])` (this was a MISMATCH in `A7a`, fixed);
  `W14` ↔ `LRQ:46` agree on `vsq_ids` (the `ADR:234` naming ruling landed); `W16` ↔ `LRQ §1.3` +
  `PSQ:56` — the store-side `stale_count`/`has_stale` export exists, so the "no producer" defect
  (`ADR:243`) is closed; `W19` ↔ `VSQ:40` agree on `(tid, uop_id, fault)` (the arity ruling landed);
  `W20` ↔ `VSQ:48`/`VSQ:85` agree on `uop_drained(tid, vsq_id)` as trigger (a) of two (`ADR:225` M3).
  Only `W2`'s store half fails (F-01).
- **§20's external obligations are landed** — `G-6`'s DTLBProbeCL E2 addendum exists
  (`DTLBProbeCL_SubBlock_Spec.md`: 53 hits for `atom_w`/`tlb_hint`/`memory_type`/`epoch`/`DTLBPorts = 7`);
  `G-7`'s ReadOperand vector operand set exists (`ReadOperand:84`–`:103`, five produced fields);
  `G-7`'s WriteBack `create_vec_load` sink exists (23 hits); `G-17`'s `VectorLsIqSize` is declared at
  `IQ:52` and `IQ:1278` exactly as the ruling cites; `G-19`'s `alloc_tlb_txn` callee is in `PSQ:40` (§1.1,
  the correct section per the ruling's own note "a callee is not declarable in §1.3") and `StoreUnit:67`.
- **§20 claims that survived re-check** — `M1`–`M6` and `G-1`–`G-22` id set is complete (`G-1…G-22`);
  `stale`/`UnalignQueue` mentions in the specs are all deletions (6 apparent live mentions inspected by hand
  are negations: `Block:141`, `Parent:270`, `PSQ:309`, `StoreUnit:114`, `StoreUnit:177`, `TB:169`), so
  §20's "the specs were right; the authority was wrong" holds; `G-13`'s "EVERY SITE THAT RESTATES THE
  PARTICIPATION FORMULA" is satisfied — 29 sites carry `min(vl, vl_eff)` and **0** state the two-term form
  without the `uop_idx·(VLEN/EEW)` third term; `G-3`'s `sta_done` clear-at-admission rule is stated in
  `PSQ §3.0`/`Block §0`; §20's `orb` arithmetic (`80 ≥ 16`, `20 ≥ 16`) and `G-18`'s `m = n + 2` reproduce.
- **The gate's own file-level logic is sound where it looks** — its stem/prefix matching, `TEST_SITES`
  bucket and alias table behave correctly on the 45 clauses (my two attempts to defeat the aliasing,
  `Block`-inside-`IQ_Block_Spec` and prefix-vs-stem, found 0 mis-matches).

## Not covered / out of reach

- I did not run the CL model or any test (none exists for LSQv2: `pymtl3/o3-block-tests/` has no
  `LSQv2_*` directory), so gate (ii)'s "does the payload agree" is checked as *text* agreement only, not
  behaviourally.
- The 232 (ruling, file) pairs from the AMBIENT-off recomputation and the 92 pairs from §12–§19 are
  **candidate** lists produced by the gate's own heuristic; I adjudicated two of them by hand (`g-7`,
  `stale_count`) and both were noise, so I report the coverage gap, not an error count. A full adjudication
  of ~324 pairs is a separate pass.
- Gate (i) "semantic status under a surviving flag-id" was re-implemented from the closing note's
  description (no script exists); my classifier's closure/open vocabularies are my own, and the 35 distinct
  `[g-*]`/`[G-*]` tokens were read at the sentence level, not by joining against `ADR:123`–`ADR:218`'s
  full flag register.
- `tools/diag/transport_census.py` could not be executed at HEAD (no importable `pymtl3`); I read its
  header and imports to establish that it is not the seam matrix, and did not attempt to make it run.
- I did not evaluate whether §20's rulings are *architecturally* correct (axes B/D for other reviewers),
  nor the plan-sets, nor CONTEXT.md's §20 lessons beyond the three the charge names.
- The v1-vs-v2 authoritativeness question (BRIEF §7.4) is untouched: `LSQ_Block_Spec.md`,
  `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md` and the v1 `LSQParentCL`/`StoreSetCL`
  siblings were only read where they appeared in my greps (`LQCoreCL:DTLBPorts`, `LSQ:DTLBPorts`).

# V12 — instrument + plan layer: reconciling conflicting measurements (LSQv2 review 2026-10-09)

Phase-2 adversarial verifier. Scope: re-measure every count two or more Phase-1 reviewers
disagreed about, and verify the plan-layer and clarity findings no other verifier owns.
HEAD `720fef444f`, branch `pycpu`. Read-only: no spec, ADR, CONTEXT, plan or code touched;
`tools/diag/*` untouched. Checkers written by me:
`_tools/v12_tables.py`, `_tools/v12_backticks.py`, `_tools/v12_gate_recompute.py`,
`_tools/v12_homes.py`, `_tools/v12_homes_targeted.py`, `_tools/v12_citations.py`,
`_tools/v12_clarity.py` (plus `_tools/v12_homes_result.json`).

## Verdict

My slice is **not** where the set's substance breaks — the spec layer survives every count I
re-measured. What breaks is the **measurement and attestation layer around it**: of the nine
disputed items, in six the reviewers were arguing from different *definitions* rather than
different facts, and in four a specific Phase-1 number is wrong. The two claims that would have
caused a real edit to a correct file — A12 F-09 ("0 malformed tables" is FALSE, 2 malformed rows)
and A12 F-06 (`ADR:7` "is false at HEAD") — both **refute**, and A12's own fix direction for F-09
asks for an escape that is already present in the byte stream. Conversely I found two live
dangling pointers nobody counted (`ADR:259` → `Block §1.2`, and `WriteBack` → `LSQv2 Block §2.15`),
and one MAJOR: `status.md:78-82` certifies Gate 2 as *clean* when no artefact of that gate exists
at HEAD and the last recorded run was not clean.

---

## 1. Malformed tables

**Claimants.** A16: 137 tables / 1,434 rows / 4,121 cells, **0 malformed**, A12's 2 rows "refuted,
their real defect is backtick corruption". A12 F-09: `status.md`'s "0 malformed tables" is FALSE —
2 malformed rows (`Parent:266`, `VSQ:40`). A18: 0 malformed, "the two apparent hits were
escaped-`\|` false positives".

**Method.** `_tools/v12_tables.py`. *Definition:* a **table** is a maximal run of consecutive lines
whose first non-whitespace char is `|`, fenced code blocks masked out; a table's **column count**
is its delimiter row's (`|---|---|`) cell count; a **cell split** is on **unescaped** pipes only
(a `|` preceded by `\` is literal GFM table text); a row is **malformed** if its cell count differs
from its delimiter row's; a table is **malformed** if it contains ≥1 malformed row. I also ran the
deliberately wrong (escape-blind) split to reproduce the false positives.

**Measured (escape-aware).** 137 tables, 1,434 rows, **4,125 cells**, **0 malformed rows,
0 malformed tables**, all 15 files. Row and table totals reproduce A16 exactly; cells differ by 4
(4,121 vs 4,125 — strip convention on empty trailing fields, immaterial).
**Measured (escape-blind).** exactly **2** rows disagree with their header: `VSQ:40` (6 vs 5) and
`Parent:266` (3 vs 2) — precisely A12's two sites.

**The two bytes in question.** Set-wide there are exactly **2** escaped pipes in the 15 files, one
per file, and both are inside the disputed rows:
- `Parent:266` — `` **the suffix rule is `W<base><a\|b>`: no renumbering …** `` (inside a code span)
- `VSQ:40` — `` `(tid, uop_id, fault: none \| (faulting-cflow id, elem, FaultInfo))` ``

**Backticks.** `_tools/v12_backticks.py` (fence-masked): lines with an ODD backtick count = **3** —
`Block:731` (27), `Parent:274` (15), `LRQ:69` (57). `Parent:266` has **64** and `VSQ:40` has **58** —
both even, so A16's "their real defect is backticks" is **not true of those two rows** (the real
backtick sites are elsewhere, and A16 names them correctly in its own F-05).

**Ruling.** **A16 and A18 right; A12 F-09 REFUTED.** The two rows are structurally valid GFM — the
excess pipe *is* the `\|` escape, which is the canonical way to write a literal pipe in a table
cell. `status.md`'s "0 malformed tables" is TRUE. A12's fix direction ("the two rows need their
embedded `|` escaped (`\|`)") asks for an edit already present in the bytes; applying it would
corrupt two correct rows. A16's sub-claim "0 escaped pipes" is itself wrong (there are exactly 2),
but it does not change its verdict.

## 2. Skeleton §0–§8 vs §0–§9

**Claimants.** A13: heading census gives §0–§8 in every file, so "all 15 authored" verifies.
A16 F-04/A12 F-06: 15/15 §0–§8; §9 in 1/15 only, so `status.md:81-82` and `ADR:9` are FALSE while
`status.md:20` is TRUE. A12: §0–§9 false for 14/15 files.

**Method.** `grep -o '^## [0-9]*'` per file (`_tools/` census, and re-verified by hand).

**Measured — actual top-level (`##`) sections, all 15 files:**

| file | top-level sections |
|---|---|
| `Block` (`LSQv2_Block_Spec.md`) | **0 1 2 3 4 5 6 7 8 9** (10) |
| `PSQ`, `VSQ`, `StoreUnit`, `StoreSetCL`, `MB`, `Parent`, `VectorLSQ`, `LoadUnit`, `LRQ`, `LQSupport`, `VLQ`, `RAW`, `RAR`, `TBInject` | **0 1 2 3 4 5 6 7 8** (9 each) — **no `## 9.` in any of the 14** |

**Ruling.** **All three right on the fact; the disagreement is only about which attestation line
is false, and that is settled:** 15/15 §0–§8 ✓, §9 present in **1/15** (Block only).
- `status.md:20` "15/15 §0–§8 skeletons" — **TRUE**.
- `status.md:81-82` "15/15 `§0–§9` skeletons verified correct" — **FALSE** (1/15).
- `ADR:9` "Every spec file is verified LF-only (`CRLF = 0`) with its §0–§9 heading structure
  unchanged" — **FALSE** as a description of 14/15 files (CRLF half is true: 0 in all 15).
A12's line cites for this are drifted: it cites `status.md:18` (the text is at `:19-20`) and
`status.md:78` (the §0–§9 claim is at `:81-82`). A16's cites are exact.

## 3. Phantom / broken `Homes:` and section citations — two different defects

**Claimants.** A9: 113 `Homes:` tokens in §16–§19 all resolve, **0 phantom homes**; "no `LRQ §3.10`"
refuted as a live defect; 2,275 alias-qualified citations → **1 failure** (`VectorLSQ:248`).
A8: all 53 §12–§19 clauses resolve, but **4** rulings name homes carrying zero of the ruling, plus
one unreconciled site list (`VSQ §2` vs `VSQ §0/§3.3a/§3.3b`). A12 F-08: "620 `file §n` targets,
**0 dangling at HEAD**", gate is section-blind. A10 F-09: `Homes:` **over**-reach.

**Method.** `_tools/v12_homes.py` — parse all 99 `Homes:` lines in the ADR (53 in §12–§19, 46 in
§20), expand `Alias §N[.M][letter]` including slash-groups (`VSQ §0/§3.3a/§3.3b`) and parenthesised
sub-items (`Block §3.5(a)` → §3.5 exists **and** its span carries `(a)`), resolve against the real
heading map of each target file; then a separate **content** test. `_tools/v12_citations.py` does
the same over the spec corpus. `_tools/v12_homes_targeted.py` re-runs A8's and A10's **own** stated
keywords against the exact section spans.

**(a) Dangling — the pointer does not resolve. Measured = 2 hits of 1,122 expanded pointers, of
which 1 is a struck/historical quote. LIVE DANGLING = 1.**
- `ADR:223` (`§20 M1`) → `PSQ §3.1a`: **not** a live pointer — the ADR line itself says "**the
  former `PSQ §3.1a` cite was phantom (that spec has no §3.1a; the set edge is §3.1)**".
- **`ADR:259` (`§20 G-5`) → `Block §1.2` — LIVE and false**: "Homes:** Block §3.5(a) (… ),
  **Block §1.2/§3** (W1's payload)". `LSQv2_Block_Spec.md` `## 1. Scope and Role` (`:86-112`) has
  **no** `### 1.x` subsection at all (18 `1.2` hits in the file are all cross-references to *other*
  files' §1.2). This is the identical phantom the spec set records as **fixed** at `VectorLSQ:248`
  ("the earlier citation read `Block §1.2's VLoadPorts row` — Block §1 has no subsections") — the
  ADR re-introduced it on 2026-10-08. → my **F-01**.

**(b) Content-empty homes — the pointer resolves, the section carries none of the ruling.
Measured: A8's 5 rulings / 9 (ruling,pointer) pairs CONFIRMED; A10's 13 over-reach pairs CONFIRMED
12/13 outright (13/13 on the precise term). My automated census, for reference: 33 pointers across
17 rulings under a lenient "any backticked ruling token" test (it does *not* flag A8's five — the
generic token set is too weak, which is exactly why A8/A10's hand-picked keywords are the better
instrument), and unusable under a "distinctive token (≤4 files)" test (863/1,122 — §0 concept tables
and §1 interface rows legitimately restate things in different words).**
A8's cases, re-measured with **her** terms, section spans only:
`§12 R2`→`VLQ §1.1`/`§1.2`: `credit`/`free_credits`/`PSQCredits` = 0 **in-section and file-wide**;
`§14 R3-AMENDMENT`→`MB §1.1`: `generation_alloc`/`lrq_entry_id` = 0;
`§14 G-12`→`MB §1.1`: `ss_dep`/`pending table`/`Q-5` = 0;
`§14 R4-AMENDMENT`→`RAW §0`+`§1.4`+`RAR §0`: `alias`/`ring-distance`/`VSQSize/2` = 0 (all four);
`§15 R4`→`VectorLSQ §0`: `R4`/`cross-line` = 0 file-wide.
Dual-list case CONFIRMED: `ADR:127` carries both "**Apply:** … VSQ §2/§3.2" and "**Homes:** … VSQ
§0/§3.3a/§3.3b …", and `VSQ §2` (`:69-92`) has **0** `sq_snap` while `sq_snap` occurs 40× in the
file — so the `Apply:` list names a content-free home and the `Homes:` list names the right one.

**(c) The reviewers conflated (a) and (b).** They are different defects with different fixes and
the numbers do not substitute for each other: **dangling = 1**, **content-empty (hand-verified) =
9 (A8) + 13 (A10) = 22**.

**Ruling.** **Both partly right, and each is right about the thing the other denies.** A9 is right
that §16–§19 `Homes:` pointers resolve (its own scope) — but its headline "0 phantom homes" does not
cover §12–§15 or §20, where I find 1 live dangling pointer. A12's "0 dangling of 620" is **REFUTED**
by `ADR:259`. A8's content-empty claims are **all confirmed** (5 rulings, not the 4 her heading
says — her body enumerates five and her fix line says "the five"; the consolidator should key this
as **5**). A10's over-reach is **confirmed**. A8's "all 53 §12–§19 clauses resolve" is confirmed by
my scan (0 dangling in §12–§19). Gate is section-blind: confirmed — `listed_files()` at
`homes_dependent_census.py:195-202` regex-matches file aliases only and never resolves a `§n`.

## 4. Gate coverage — independent reproduction

**Method.** Ran both tools at HEAD, then `_tools/v12_gate_recompute.py`, which imports
`tools/diag/homes_dependent_census.py` **read-only** and re-derives the disputed quantities with the
shipped `parse_rulings`/`identifiers`/`listed_files`/`states_rule`/`AMBIENT`.

**Live runs.**
```
$ python3 tools/diag/homes_dependent_census.py        → rulings parsed : 45 / spec files : 19
  … clean=45  with-unlisted=0 … GATE 3 PASS …          EXIT=0
$ python3 tools/diag/homes_dependent_census.py --ruling G-99
  → clean=0  with-unlisted=0   GATE 3 PASS            EXIT=0   ← A12 F-07 CONFIRMED
$ python3 tools/diag/transport_census.py
  → ModuleNotFoundError: No module named 'pymtl3'     EXIT=1   ← A12 CONFIRMED
$ python3 … --ruling G-1                              → selects 11 rulings (substring test) CONFIRMED
```
A4's reported `clean=45 with-unlisted=0` reproduces exactly.

**Recomputed numbers (mine vs A12).** Homes lines in the ADR = **99** (53 in §12–§19, 46 in §20) vs
A12's "98"; §20 rulings carrying a `Homes:` clause = **45 of 45**; so the coverage figure is
**45 of 99** (or 45 of 98 if the Closing-note paragraph is excluded — A12's own table says 99 and
its F-02 title says 98). Identifiers extracted = **390**; dropped as ambient = **106** (27 %); core
= 284 — **all three reproduce A12 exactly**. AMBIENT OFF → **35 rulings / 232 (ruling,file) pairs**
— reproduces exactly; AMBIENT ON (shipped) → 0 pairs. Vacuous rulings (≤1 core id) = **3**:
`idless-the-unalignqueue-tombstone-reaches` (0), `idless-nsq-head-priority-closes-the-starv` (0),
`G-16` (1) — reproduces. Disclaimer-counts-as-coverage = **8 rulings** — reproduces, and I read the
mechanism: `listed_files()` scans the whole `Homes:` string, so `G-22`'s "**NOT dependents
(recorded so the extractor can be refined):** `LQSupport`, `LoadUnit`, `StoreSetCL`, `VectorLSQ`,
`VirtualStoreQueue`, `WriteBack`" is absorbed — measured `G-22` listed set = 10 files including all
six disclaimants. M4's ruled tuple is invisible to the gate: reproduced
`M4 ids = ['nsLsElem − psLsElem','vecMode','vstart','nsLsElem','execute_vec_load',
'execute_vec_store','uop_idx','VecLSQUop','uops[]']`, `field_idx`/`chunk_idx` absent; mechanism
confirmed — the whole tuple ``(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`` is
one backticked token containing `(`, whose head word is empty, so `identifiers()` drops it.

**Gate (i)/(ii) artefacts.** No script for gate (i): `grep -rln 'STILL OPEN' tools/` → **no match**;
`tools/diag/` = commit_log, diff_spike, ff_divergence, homes_dependent_census, key_probe,
sched_pathkey_probe, transport_census — none emits a seam matrix. `find … -name '*wrow*'` → only
two **review reports**, no tool; `test_wrow_census.py` does not exist;
`pymtl3/o3-block-tests/` has **no `LSQv2_*` directory** (30 dirs, all v1/other blocks). A12 F-05
**CONFIRMED in full**.

**Ruling.** **A12 right on every reproduced number** (the two errors are the denominator 98→99 and
line cites in §2). A4's `clean=45 unlisted=0` is a correct reading of the tool, and it is the
*tool's* claim, not the *checklist's* completeness.

## 5. The attestation class

**Method.** Read `ADR:7`, `ADR:9`, `ADR:217`, `ADR:289`, `status.md:19-21`, `:78-82`; ran the
open-marker census.

**Measured.** `grep -rn 'STILL OPEN' LSQv2_*.md | wc -l` = **0**; `grep -rniE 'still open'` = **3**
(`RAW:155` "the amended R1 gate *still opens*", `VectorLSQ:238`, `:247` — both quoting the closed
"register said closed, spec still open" defect class). A9's 0 and A12's 3 are the same fact.

**Did §20 order this class deleted? Yes — but scoped to the specs.** `ADR:289`, verbatim:
> "The **in-spec** `grep = 0 / verified` attestations are **deleted rather than re-certified** —
> four of seven were false and two were unachievable (the token's only occurrence being inside the
> sentence asserting its absence)."

The scope word is **in-spec**. The closing note's process ruling ("**RULED (process):** … verified
by three mechanical gates **before any further 'closed' claim**") does bind the authority, so the
ADR's own un-dated attestations are still fair game — but not under the DELETED ruling.

**Ruling.** **A12 F-06 partly REFUTED, partly right; A9 right.**
- `ADR:7` — **REFUTED as "false at HEAD"**. The sentence is explicitly time-scoped and
  self-disclaiming: "**Application state — corrected 2026-10-07** … **As of §20's writing:** …
  leaving ~21 live 'still open' presentations across 7 files … The authoritative open list is
  `docs/reviews/response_2026-10-07-lsqv2-six-review-adjudication.md` §4–§5, **not this line**."
  ~21 was true then (`ADR:217` says exactly that: "this sentence was true of the ADR but FALSE of
  the spec text at `eabc1d9e62`"). `ADR:7` and `ADR:217` do **not** contradict each other; A12
  quoted `ADR:7` with its scope prefix removed. Do not delete or rewrite `ADR:7`.
- `ADR:9` — **CONFIRMED false** on "§0–§9" for 14/15 files (§2 above), and it is an un-dated
  present-state `verified` claim. MINOR, authority side.

## 6. ADR §2.3 / §6.4 and other nonexistent targets

**Method.** `grep -noE 'ADR (0043 )?§2\.3'` and `'ADR (0043 )?§6\.4'` over the 15 files, then
`Read` of each hit with 60-char context; ADR heading list; `grep -n "independent of .PSQSize"`
and `"dispatch→STA window"` across the whole ADR.

**Measured — the site list, every line verified by me:**

| site | verbatim fragment | verdict |
|---|---|---|
| `Block:176` | "`PSQSize/4` (ADR §17 — the governing formula); **ADR §2.3**'s \"independent…" | phantom |
| `Block:196` | "`PSQSize/4` (ADR §17 — **the SIZE formula**; **ADR §2.3**'s independence" | phantom |
| `Block:205` | "nothing more (ADR §20):** **ADR §2.3**'s \"independent" | phantom |
| `Block:240` | "`ORBSize = PSQSize/4` is the size, **ADR §2.3**'s \"independent" | phantom |
| `Block:245` | "constrains it (ADR §20):** **ADR §2.3**'s \"independent" | phantom |
| `Block:676` | "the SIZE**; **ADR §2.3**'s \"independent" | phantom |
| `PSQ:99` | "the formula governs the SIZE.** What **ADR §2.3** says does not" | phantom |
| `PSQ:374` | "the dispatch→STA window (**ADR §2.3**) — **not** a s…" | phantom |
| `LoadUnit:140` | "**ADR 0043 §6.4** step 3/Q21" | phantom (§6 has no subsections, no "step 3"; ADR §6 = NSQ, 2 prose lines) |
| `Block:754` | "**`ORBSize` reconciliation** (**§2.3**'s \"independent" )" | bare `§2.3`, same ADR sense — 10th site by sense |

ADR 0043 has **no §2.3 and no §6.4**: its headings are §1, §2, **§2a**, §3, §4, §5, §6, **§6a**, §7,
§7a, §8 … (numbered with `a`-suffixes, never decimals). And the quoted §2.3 sentence
*"for the dispatch→STA window only (constant, independent of `PSQSize`)"* occurs **exactly once in
the whole ADR — at `ADR:230`**, inside §20's own reconciliation bullet, which is the very line that
attributes it to "§2.3". ADR §2's body (`:29-35`) does not contain it.

**Ruling.** **A16 right; V5's 9 sites right; A10's 8 undercounts by one** (it misses a §2.3 site).
Settled count: **9 literal phantom-subsection citations (8 × `ADR §2.3` + 1 × `ADR 0043 §6.4`)**,
**10** counting the bare `§2.3` at `Block:754`. A16's sub-claim on the quoted sentence is
**CONFIRMED**: it exists nowhere except `ADR:230`. On the framing: V5 is right it is a dangling
citation (axis C) and right it is not a sizing error — the specs' substance is correct and
self-consistent (`Block:240` explicitly reconciles SIZE-vs-RATIONALE), so this is 9 bad pointers,
not a wrong constraint.

## 7. ADR §20's own counts

**Method.** `python3` occurrence counts over the 15 files; `grep -n "104 occurrences"`; §20 bullet
and id census from the shipped parser (45 rulings: 28 id-carrying + 17 id-less).

**Measured `sta_done` per file (occurrences, not lines):** Block **80** · PSQ **79** · Parent **24**
· VSQ **10** · StoreUnit **7** · TBInject **3** · LRQ **1** · LoadUnit **1** · VLQ/RAW/RAR/MB/
LQSupport/StoreSetCL/VectorLSQ **0**. **TOTAL = 205** — identical to V8's breakdown, and `cat *.md`
across the *whole* `block_spec_cl/` directory is also 205 (no v1/external file mentions it).
`ADR:257` claims: "The bit has **104 occurrences**, **one setter** (`write_addr`) and **one clear**
(the cancel path)". §20's title (`ADR:219`, repeated at `ADR:3`) is "eight rulings + two authority
reconciliations + … nine rulings **G-1…G-9**" = **19**, against **45** bullets carrying ids
**M1–M6** and **G-1…G-22**.

**Ruling.** **V8 and A12 right; A12 F-11 CONFIRMED.** 205 ≠ 104 (1.97×) and the only grep the claim
invites reproduces 205. The §20 title undercounts by 26 bullets and by 13 ids; a reader navigating
by the heading cannot find G-10…G-22.

## 8. Plan layer (A13 — unowned elsewhere)

**(a) The E2-addendum gate. CONFIRMED — MAJOR stands, but the "Batch MEM" label is wrong.**
Plan `2026-10-03-plan-set-lsq-v2-refinement.md:64`, verbatim: "Recommend one \"translate path\"
author pass covering A-item-20 + B-6 + C-10 together, **after the DTLBProbeCL E2 addendum (M13) is
written**." and `:346`: "X-9 (one translate-path pass **after the DTLBProbeCL E2 addendum**)."
ADR ruling that lifted it — `ADR:260` (§20 G-6), `Homes:` list ends:
"**plan-set-4 X-9 / M13 (gate lifts)**." Addendum exists: `DTLBProbeCL_SubBlock_Spec.md:25`
"`cmd ∈ {ld, st, atom_w}`", `:24` E2/`memory_type`, `:12` "authored **scope-locked** under
**ADR 0043 §20 G-6**". **Correction to the charge:** the gated unit is the **X-9 translate-path
author pass**, not "Batch MEM" — `Batch MEM` is `2026-10-02-plan-set-lsq-v2.md:534`
("memoryType: PMA+PBMT classifier, `DTLBToLSQResp` field, … PSQ stores the type") and is not gated
on the addendum anywhere. A13's own ledger names it correctly ("refinement X-9 gate").
**A13 right** (with the batch label fixed); the finding is MINOR-to-MAJOR as a plan-record defect,
and the plan's own `:3` says "Status: COMPLETE (superseded by the ADR — this plan-set is historical)",
which is what caps its severity.

**(b) I1/I4 collision. CONFIRMED — same ids, opposite laws; the spec is normative.**
- plan `2026-10-02-plan-set-lsq-v2-spec-set.md:404` — "| I1 | One LSQ entry per **flow**;
  `numLsElem = flowNum`; dispatch reserves the range atomically; redirect cancels whole ranges (R5). |"
- plan `:407` — "| I4 | Post-commit drain only; `squash ∩ canWB = ∅` preserved (D1-R2). |"
- spec `LSQv2_Block_Spec.md:64` — "**I1 (per-uop allocation + credit reservation)** — ONE VSQ entry
  per store uop / ONE VLQ entry per load uop at dispatch, in order…"
- spec `:67` — "**I4 (head-early per-uop drain, R1 — as amended by ADR 0043 §13 R5 and by §20 M1)**"
The plan table is titled "## 5. Cross-cutting invariants every spec must carry" (`:400`) and is
keyed I1…I11; Block §0 is the set's law layer, keyed I1…I19. The collision is **citable live**:
`refinement:285` writes "alternatives rejected (Q-2 bars reading the mask; **I1 bars partial
release**)" — under Block I1 partial release is the ruled behaviour. **Normative = the spec's
I1/I4**: the plan set is marked historical (`refinement:3`, `:6` "Authority order: **ADR 0043 §1–§20
>** … plan-set R9/R10 > spec-set S3/S4"), and Block I1/I4 restore ADR §6a/§13 R1/R5/§20 M1.
**A13 F-02 right.**

**(c) 14 test obligations. CONFIRMED exactly.** `grep -rhoE "test_[a-z0-9_]+\.py" LSQv2_*.md |
sort -u | wc -l` = **185**. All 14 names from `refinement:356-364`, grepped individually over the 15
`LSQv2_*.md` **plus** `DTLBProbeCL_SubBlock_Spec.md`: `test_tlbi_park_reissue`,
`test_stale_store_frontier`, `test_amo_pair_order`, `test_admission_bundle_size`,
`test_dual_class_cbo`, `test_violation_second_carrier`, `test_squashed_arg_ignored`,
`test_mask_participation`, `test_exec_operands`, `test_vstd_key`, `test_sta_nack_reissue`,
`test_max_range_release`, `test_capacity_maxflow`, `test_capacity_table` → **spec hits = 0 for all
14** (not 6 — I ran the full set). **A13 F-05 right; 185 reproduced to the unit.**

**(d) v1 resync Items 5/8 half-applied. CONFIRMED — with one correction that strengthens it.**
`LSQ_Block_Spec.md:53` §1.2 refined signature: "`(lq_idx, vaddr, tid, squashed=False,
predicated=False, cluster_id=0, iq_local_id=0)`" — no `inst_list_idx`, and `:41` carries the
removal banner ("the legacy `inst_list_idx` execute argument … was **REMOVED (2026-10-01
dead-interface sweep)**"). But still live: `:333` "`inst_list_idx` | InstListIdxWidth | …
(**carried from `execute_load` per §1.2 refined signature**)", `:504`
"`def execute_load(lq_idx, vaddr, tid, inst_list_idx=0, squashed=False,`", `:231` "the LSQ **MUST**
call `fu_or_lsq_done_idx(inst_list_idx)` after EVERY memory access completion — no exceptions"
under `:214` "This entire interface is **eliminated**". Plan Items: `…resync…:100-105` ("full
removal — drop the parameter from the three execute signatures, the pending slot dicts…") and
`:134-135` ("delete/banner the dead sections (§1.10 Done Index …)").
**Broader than A13's three sites:** `grep -n inst_list_idx LSQ_Block_Spec.md` = **9 lines**
(`41, 231, 333, 504, 507, 515, 520, 524, 527, 564, 582, 1005` occurrences).
**Correction: A13's code leg is wrong.** `pymtl3/o3/lsq_parent_cl.py` has exactly 2
`inst_list_idx` hits and both are **removal tombstones**, not live code:
`:1459` and `:1679` — "# ADR 0028: inst_list_idx removed (fu_or_lsq_done_idx eliminated)."
So the v1 **code is fully applied**; only the v1 **spec** is half-applied. That *narrows* the
blast radius and makes the spec the sole outlier against both the ADR and its own implementation.

## 9. Clarity items (A18 vs A16)

**Method.** `_tools/v12_clarity.py` — same escape-aware cell splitter as §1, fence-masked, with
`**`-parity checked on **all** lines (prose *and* table rows; a prose-only pass under-counts).

**Measured.**
- table cells > 1,500 chars = **74** (A18's 74 **exact**; A16's 75 is +1)
- table cells > 5,000 chars = **3** → `Block:49` 6,223 · `Parent:166` 5,199 · `VectorLSQ:70` 7,270
  (A16's "3 >5000" **exact**)
- largest cell = **7,270** at **`VectorLSQ:70`** — both agree, confirmed
- longest single line overall = **8,931** (`VectorLSQ:70`, a table row); longest **non-table** line =
  **8,022** at `LSQv2_TestbenchInjection_Spec.md:169` — reproduces A18's "worst prose line 8,022"
  exactly (so A18's "prose line" means non-table-line, and my first pass's 8,931 was not a
  contradiction)
- lines with an ODD `**` count = **17** — reproduces A18's 17 **to the site list**
  (`Block:623,626` · `Parent:50` · `RAR:17` · `PSQ:9,158,192,205,232` · `StoreSetCL:201,224` ·
  `StoreUnit:53,66,93,138` · `TBInject:110,111`); a prose-only pass gives 15 and drops
  `StoreUnit:53/66`, which is why I count table rows too
- 85 `§`-refs: A18 attributes them to "`PSQ:9`", **not** `VectorLSQ:70`. Measured: `PSQ:9`'s single
  cell is **5,029 chars** and carries **85** `§` characters — **reproduces exactly**.
  `VectorLSQ:70`'s worst cell carries **28** `§` (39 in the whole line, 694 in the file), and its
  enclosing heading is `## 2.` at depth 1, not "depth 5". The charge's "85 §-refs at depth 5" is a
  garbled merge of two different A18 numbers; A18's own text is right.
- **`382` blocks > 1,200 does NOT reproduce.** Under four defensible definitions I get
  **239** (non-table runs split at blank lines), **272** (non-table *lines* > 1,200),
  **344** (all runs incl. table rows), **400** (all lines > 1,200). 382 sits between 344 and 400,
  so A18's block metric is not stated in a form I can re-run. The cells>1500, >5000, 7,270, 8,022,
  85 and 17 figures all reproduce, so I treat 382 as an unreproducible single number, not a
  credibility problem for F-09.

**Convention claim.** The normative-body/notes split **is** stated, and A18's site is right for the
receiving half: `Block:49` states the discipline ("**The amendment history of this clause (ADR §14
G-3 AMENDMENT / F1-A) is recorded in §8's G-3 row, not in this cell; the full rule and its rationale
live at §3.6.**") and `Block:739` is the §8 G-3 row that carries it and restates the rule
parenthetically ("Amendment history of the §0 cell's `retire_ready` clause (**recorded here so §0
stays a rule, M-18**)"). Two qualifications: it is stated **twice locally, never as a set-wide rule**
(`grep` for a general statement returns only these two), and **"M-18" is not defined anywhere in
ADR 0043** (`grep -n "M-18"` → **no match**) — so the citation supporting the convention is itself
dangling. A18's `Block:228` "shows the intended discipline" leg: `Block:228` is the `[L10 …]` note on
`accept_vec_uop`/`VLoadPorts`; it contains a striking action but no convention statement — **that
half of the citation does not support the claim.**

**A18 F-03 (ORB promote rule).** CONFIRMED on substance, REFUTED on one sub-claim.
`PSQ:222` (inside `### 3.6`, `:218-239`): "**free-list + linked-list managed per-thread with age
order**; entries **lacking address or data prefer to stay**; the **oldest-best** entry promotes…".
`PSQ:225`: "**`eligible`** (defined here; §3.6 used the word undefined) = `allocated ∧ addrValid ∧
¬no_valid_translation ∧ ¬data-only`" — there is **no `dataValid` term**, and `dataValid` occurs
**0** times in PSQ lines 218-239. `data-only` is the *opposite* case (an entry carrying only data and
no address — `PSQ §3.6`, `§20 G-9` "a data-only ORB entry takes no credit decrement"), so the
"or **data**" half of the prose has no predicate counterpart and a data-lacking, address-valid ORB
entry **is** eligible. `Block:51` repeats the same prose ("An entry lacking address or data
**prefers to stay in the ORB**"). So the defect is a real **B**-class prose-vs-predicate mismatch,
inherited by `Block:51`. But A18's assertion that `Block:51`'s "(PSQ §3.6 states the same rule
verbatim)" is **false** does not hold: the phrase "entries lacking address or data prefer to stay"
is present verbatim at `PSQ:222` **inside §3.6**. A18 F-03: right that the rule is not implementable
as written; wrong that the verbatim claim is false.

**Ruling.** **A18's census reproduces; A16's is +1 on cells>1500 and one cite short**
(`Block:228`). A18 F-09's only unreproducible figure is `382`.

---

## Findings

### F-01 [MINOR][C] `ADR:259` (§20 G-5) `Homes:` names `Block §1.2`, which does not exist — the ADR re-introduced a phantom the specs record as fixed
- Where: `ADR:259` · `LSQv2_Block_Spec.md:86-112` · `LSQv2_VectorLSQ_SubBlock_Spec.md:248`
- Quote (ADR): "Homes:** Block §3.5(a) (the vector port shape group + the new row), **Block §1.2/§3**
  (W1's payload), VectorLSQ §1.1/§3.1 (the dispatch echo), IQ_Block_Spec §4.6 …"
- Quote (spec, same phantom already fixed): `VectorLSQ:248` "…the earlier citation read
  \"**Block §1.2**'s `VLoadPorts` row\" — **Block §1 has no subsections** and the row is in **§2.3**"
- Why: premise — Block `## 1. Scope and Role` has no `### 1.x` heading (census: Block top levels
  0-9; `grep -n '^#\{2,4\} 1'` → one hit, `:86`). Inference — the W1-payload half of G-5's checklist
  points at a section that cannot be read, and it is the one section the §20 closing note turns into
  gate (iii). Contradiction — the spec set already documents this exact cite as a fixed phantom.
  This is the **only live dangling `Homes:` pointer in the 1,122 I expanded**, so it is not noise.
- Restores: ADR 0043 §20 G-5 (i); §20 closing note (the checklist is the delivery unit).
- Fix direction: repoint to `Block §3` (the census) plus `Parent §1.2b` W1, or add the §1 subsection
  the cite assumes; then make the gate resolve `Homes:` §-pointers against the target heading map.

### F-02 [MINOR][C] `WriteBack_Block_Spec.md` cites `LSQv2 Block §2.15` twice — no such section exists in v1 or v2
- Where: `docs/block_spec_cl/WriteBack_Block_Spec.md:63`, `:969`
- Quote (`:969`): "| `VLoadPorts` | 1 (**LSQv2 Block §2.15**) | **Referenced: the vector sink's
  per-cycle bound.** ≤ `VLoadPorts` `create_vec_load` fire per cycle …"
- Quote (`:63`): "… `VLoadPorts` is **LSQv2 Block §2.15**'s shared vector-dispatch budget …"
- Why: `grep -c "2\.15" LSQv2_Block_Spec.md` = **0** and v1 `LSQ_Block_Spec.md` = **0**; Block §2
  subsections are 2.1-2.6 only, and the `VLoadPorts` row is `Block:221` in **§2.3**. Both cites are
  explicitly qualified "LSQv2 Block", so v1 cannot rescue them. WriteBack is a §20 G-7/G-8 named
  external home, so a phantom bound pointer there is a live self-containment break — and it fell
  through every Phase-1 scan because WriteBack is outside the 15 files (A9/A12/A16 all scoped to
  `LSQv2_*.md`).
- Restores: BRIEF axis C ("no citation to a section that does not exist"); ADR 0043 §20 G-7/G-8.
- Fix direction: repoint both to `Block §2.3` (`:221`).

### F-03 [MAJOR][A/E] `status.md:78-82` certifies Gate 2 as clean; no artefact of Gate 2 exists at HEAD and its last recorded run was not clean
- Where: `docs/status.md:78-82`; `ADR:289`;
  `docs/reviews/lsqv2-delivered-state-review-2026-10-07/A7a-wrow-seams.md`;
  `docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md:266`
- Quote (status): "**Two gates, both clean.** … **Gate 2 (W-row seam matrix): clean** (the lone `W6`
  is a labelled SPLIT note). 15/15 LF-only; 0 malformed tables; 15/15 `§0–§9` skeletons verified
  correct."
- Quote (ruling it violates): `ADR:289` "**RULED (process):** a ruling is delivered as a per-ruling
  checklist … and **verified by three mechanical gates before any further \"closed\" claim**"
- Why (chain, all verified by me this session): premise 1 — no instrument produces a seam matrix:
  `tools/diag/` has no such script, `grep -rln 'STILL OPEN' tools/` → no match (gate (i) has none
  either), `find … -name '*wrow*'` → two review reports only. Premise 2 — the only artefact is
  `A7a-wrow-seams.md`, a 2026-10-07 *manual* table run on a pre-`1d3c55aaca` tree, and it does not
  pass (it records MISMATCH/PARTIAL/CONTRADICTED rows, e.g. `:114` "R-1 W19's route names a callee
  that declares no such output — **MISMATCH**, S2"). Premise 3 — its declared machine form
  `test_wrow_census.py` (`Parent:266`) does not exist and `pymtl3/o3-block-tests/` has **no `LSQv2_*`
  directory**. Inference — "Gate 2: clean" is asserted for a gate that cannot currently be run and
  whose last recorded outcome was adverse, which is exactly the "further 'closed' claim" §20 forbids
  before verification. Contradiction — the same sentence adds a second false attestation
  ("15/15 `§0–§9` skeletons", §2 above). Not caught by any gate: gate (i) and (iii) read the specs,
  never `status.md`.
- Restores: ADR 0043 §20 closing note (delivery unit + "before any further 'closed' claim").
- Fix direction: make Gate 2 an instrument before any clean-claim (parse `Parent §1.2b` rows against
  each callee's §1.1/§1.2/§1.3 payload lists, fail on a payload-set difference), and in the interim
  replace the sentence with the command + run date that produced it, or mark it UNVERIFIED; delete
  the `§0–§9` clause.

### F-04 [NIT][E] Two Phase-1 counts that the consolidator will key are wrong as written
- `A8` F-05: heading says "**Four** §12–§15 rulings" but the body enumerates **five** and its fix
  line says "for each of the **five**". Verified number = **5 rulings / 9 (ruling,pointer) pairs**
  (§8 A8-list above; all five confirmed with A8's own keywords).
- `A12` line cites are drifted throughout: `status.md:18`→`:20`, `status.md:78`→`:81-82`,
  `Homes:` denominator "98"→**99** (53 §12–§19 + 46 §20). Its substantive counts (390/106/284,
  35/232, 3 vacuous, 8 disclaimers, 45 parsed) all reproduce.

## Checked and clean
1. **Table structure, 15/15** — 137 tables / 1,434 rows / 4,125 cells, 0 malformed rows/tables under
   escape-aware splitting; exactly 2 escaped pipes set-wide, both in the disputed rows, both correct
   GFM. `status.md:20` "0 malformed tables" TRUE; `status.md:34` "0 malformed tables" TRUE.
2. **Backtick parity** — exactly 3 odd-backtick lines (`Block:731`, `Parent:274`, `LRQ:69`), matching
   A16 F-05's list and counts (27/15/57) to the unit.
3. **Skeleton** — 15/15 have `## 0`–`## 8`; §9 in Block only; CRLF = 0 in all 15.
4. **`Homes:` resolution** — 99 clauses (53 + 46); 1,122 expanded pointers; 0 dangling in §12–§19
   (A8's positive control confirmed); 1 live dangling in §20 (F-01).
5. **`§3.10` adjudication** — LRQ §3 subsections are 3, 3.1, 3.2, 3.2a, 3.3-3.8 (**no §3.10**);
   LoadUnit has `### 3.10`. Every `§3.10` citation in the set is LoadUnit-qualified
   (`Block:586`, `LRQ:44`, `LRQ:69`, `LRQ:166` "the LoadUnit's §3.10", `VLQ:190`).
   **A9's refutation stands.**
6. **Gate (iii) behaviour** — `clean=45 with-unlisted=0` exit 0; `--ruling G-99` → PASS exit 0 with
   zero rulings; `--ruling G-1` over-matches 11; `transport_census.py` exit 1 (no importable pymtl3).
   390/106/284, 35/232, 3 vacuous, 8 disclaimers, M4 `field_idx` invisibility — all reproduced from
   the shipped logic, read-only import.
7. **Open-flag census** — `STILL OPEN` 0; `still open` 3, all quoting closed defect classes.
8. **§20 counts** — `sta_done` = 205 (per-file breakdown in §7, exactly V8's); §20 = 45 bullets,
   M1–M6 + G-1…G-22, against a title claiming 19.
9. **ADR phantom subsections** — 8 × `ADR §2.3` + 1 × `ADR 0043 §6.4`, all ten lines read; ADR has
   `§2a`/`§6a` numbering; the quoted §2.3 sentence exists only at `ADR:230`.
10. **Plan layer** — refinement `:64`/`:346` gate vs `ADR:260` "(gate lifts)" vs
    `DTLBProbeCL:25`; I1/I4 collision at all four cited lines plus the live retired-sense use at
    `refinement:285`; 185 spec-named test files; 14/14 obligations absent; v1 resync Items 5/8
    half-applied in `LSQ_Block_Spec.md` (9 lines) with the v1 **code** clean (tombstone comments at
    `lsq_parent_cl.py:1459`/`:1679`).
11. **Clarity** — 74 cells >1,500; 3 >5,000 (6,223/5,199/7,270); worst cell 7,270 at `VectorLSQ:70`;
    worst non-table line 8,022 at `TBInject:169`; 17 odd-`**` lines with the full site list; 85 `§`
    in the single `PSQ:9` header cell (5,029 chars).
12. **ORB promote rule** — `PSQ:225`'s `eligible` genuinely has no `dataValid` conjunct while
    `PSQ:222`/`Block:51` say "address **or data**"; `PSQ:9`'s verbatim-claim citation is correct.

## Not covered / out of reach
- The 33-pointer lenient keyword census in §3(b) is a heuristic I do **not** put forward as a count
  of defective homes; the hand-verified 22 (A8 9 + A10 13) are. Adjudicating the remaining ~11
  candidates needs a per-ruling read of what the ruling actually rules.
- I did not re-adjudicate the 232 (AMBIENT-off) or 92 (§12–§19) candidate pairs — both are the gate's
  own heuristic output and A12 reported two hand-checks that came back noise.
- I ran no model and no test (none exists for LSQv2); Gate 2's "does the payload agree" is text-only.
- A13's `Not covered` items remain uncovered by me too: `2026-09-22-plan-set-remove-v1.md` (1,192 L)
  unread, the XiangShan Scala `file:line` evidence in plan §0.5.x unverifiable from this tree, and
  the upstream A/B/C analysis reports that define the A-*/B-*/C-* ids.
- CONTEXT.md was not swept for vocabulary drift (166 KB, not in my slice).
- `ADR §2.3` sites were counted where the literal `ADR §2.3`/`ADR 0043 §2.3` token appears plus one
  bare `§2.3` at `Block:754`; a prose-level sweep of the *concept* "independent of PSQSize" outside
  the 15 files was not done.

# LSQv2 full-set review 2026-10-09 — index

Consolidated report: **`../review_2026-10-09-lsqv2-spec-adr0043-comprehensive-review.md`**.
Reviewed tree: branch `pycpu`, HEAD `720fef444f` — still live under the concurrent move to `c10b5a2f`
(`git diff 720fef444f HEAD -- block_spec_cl/` is empty). **Review only — no spec, ADR, CONTEXT, plan or code
edited.**
Method: 18 Phase-1 reviewers → 13 adversarial verifiers, each one problem, each one report file.

## Phase 1 — the spec and ADR slices (A1–A18)

| Report | Slice | Headline |
|---|---|---|
| `00-BRIEF.md` | shared brief | axes A–E, evidence rules (§4: verified `file:line`, verbatim quotes, grep-before-absence), severity, format. |
| `A1-block.md` | `LSQv2_Block_Spec` (root definer) | `is_before` fix confirmed by re-derivation; §8 register clean; 1 blocker (later refuted) + 4 majors; three undefined-at-use terms; stale internal censuses. |
| `A2-store-path.md` | `PSQ` + `VSQ` | 4 blockers: cancel-latch lifecycle, `enq_alloc` carve residue, retire-walk vs `set_can_wb` rate, `data_only` ORB unbounded. (Its final return stream broke; the file is complete — 14 findings, `## Checked and clean`, `## Not covered`.) |
| `A3-store-ctrl.md` | `StoreUnit` + `StoreSetCL` + `MergeBuffer` | 2 blockers (MB element-index space; MB slot recycle); the FENCE wedge reported **closed**; cross-line second `translate_req` has no issuing stage. |
| `A4-load-path.md` | `LoadUnit` + `LRQ` + `LQSupport` | 2 blockers (D-Cache response key; `do_allocate` vs per-cflow calls); `free_count`/`cflow`/`slot` undefined; M6/G-10/G-14/G-4 re-tested and found applied. |
| `A5-load-check.md` | `VLQ` + `RAW` + `RAR` | 4 blockers (`boundary_pos`, RAR's own contradiction, RAW's accepted window, `lq_idx` space 3 ways); the `rob_idx` age contradiction is **not** live. |
| `A6-parent-vector-tb.md` | `Parent` + `VecLSQ` + `TBInject` | 1 blocker (two-branch cancel at `Parent:137`); NSQ head-priority missing at its own home; `field_idx`/`chunk_idx` short-form asserted by the TB. |
| `A7-adr-s1-s11.md` | ADR §1–§11 → specs | 103 decisions ledgered: 94 PRESENT / 9 PARTIAL / 0 ABSENT. §7a naming sweep clean. |
| `A8-adr-s12-s15.md` | ADR §12–§15 → specs | 27/32 applied; bundle credit over-draft blocker; `G-n` id collision unqualified at 375/899 sites; 4 `Homes:` name empty sections. |
| `A9-adr-s16-s19.md` | ADR §16–§19 `[g-*]` grill | **0 ruled flags presented open** (344 tokens census); all 113 `Homes:` resolve, 0 phantom; refuted two 2026-10-08 claims (`LRQ §3.10`, §2.2/§2.3). |
| `A10-adr-s20-mech.md` | ADR §20 `M1`–`M6` + 18 id-less bullets | 18/24 applied; both 2026-10-08 "confirmed consequences" (M6 widths, M5 `is_frag1`) **dead at HEAD**; 2 blockers (M4 load half, M6 vs I5). |
| `A11-adr-s20-grill.md` | ADR §20 `G-1`…`G-22` | All 22 at every named home with the right formula/width/owner/cycle — the ruled-but-never-applied class is closed; `sta_done` = 205 occurrences. |
| `A12-adr-s20-gates.md` | §20 **as a verification instrument** | Gate (iii) parses 45/45 but covers 45/99 `Homes:` clauses; PASS-by-suppression (106 ids dropped); gate (ii) has no artefact. |
| `A13-plans.md` | the four plan-sets → specs | Architecture faithfully carried; the **record** is the defect: 3 of 4 plans still issue overturned instructions, `I1`/`I4` plan-vs-spec collision, 14/14 test obligations absent. |
| `A14-seams-in.md` | 72-row cross-file seam matrix | AGREES 31 / PARTIAL 13 / MISMATCH 13 / CONTRADICTED 6 / MISSING-ROW 9; `link_head` unwireable; 4 fields with no clear owner. |
| `A15-seams-out.md` | obligations to blocks outside the 15 | External addenda **are** authored at HEAD; 8 sufficiency gaps; v1/v2 authority dangling both ways. |
| `A16-hygiene-authority.md` | structure, citations, authority | 15/15 §0–§8 (§9 in 1/15 → status/ADR claims false); 0 malformed tables; 10,505 `§` scanned; 9 phantom `ADR §2.3`/`§6.4` cites. |
| `A17-coherence-adversarial.md` | scenario traces, axis D | 6 NEW blockers (ORB straddling head, NSQ fake priority, load TLBI vacuous, trap writes past `vstart`, G-18 gate operand, LRQ key); 6 refutations. |
| `A18-clarity.md` | axis E across all 15 | Force discipline good; **9 two-way-parseable rules**; `is_before`'s quadrant escape inverts the set; 74 cells > 1,500 chars. |

## Phase 2 — adversarial verification (V1–V13)

| Report | Cluster under test | Outcome |
|---|---|---|
| `V1-m4-carrier.md` | `field_idx`/`chunk_idx` carrier (6 reports) | REAL — M4 ruled both ports; 0 of 7 load declarations; SEGMENT load uncomputable; `Block:377`'s "not settled" rests on a false ADR premise. 1 line-cite refuted. |
| `V2-cancel-credit.md` | the two-branch cancel return | REAL — superseded text at **six** sites (3 missed by Phase 1); credit stranded 1…15 of 20; A11's supporting "ADR quote" is spec text. |
| `V3-intake-bounds.md` | I5 vs per-cycle production + bundle credit | REAL as a class; the bundle over-draft is a **confirmed blocker but `[gap]`** — `ADR:316` rejects the fix, so the specs are faithful. |
| `V4-vsq-recycling.md` | VSQ-id residue + G-18 gate | REAL — zero clearers for 4 fields; gate operand is a per-slot bit a recycled occupant satisfies; 2 Phase-1 claims refuted. |
| `V5-orb-nsq-liveness.md` | ORB/NSQ/MB liveness | 4 blockers confirmed new; §13's "monotone; no deadlock" argument **unsound**; MB recycle real, MB element-index downgraded to MAJOR. |
| `V6-tlb-epoch.md` | TLB attribution + epoch + tags/keys | 3 blockers confirmed (load TLBI vacuous, DTLB tag collision, D-Cache beat key); "addendum never written" refuted by counts. |
| `V7-vector-trap.md` | vector trap vs `vstart` | BLOCKER confirmed (memory written past `vstart`, both readings unsound); A6 F-07, A18 F-05, A18 F-04 refuted as phrased. |
| `V8-stadone-fence.md` | **the reviewers' own conflict** | FENCE wedge **CLOSED** — A1 F-01 refuted as blocker; A7 F-05 confirmed as a non-wedge under-hold; `sta_done` census reproduced. |
| `V9-load-check.md` | RAW/RAR/VLQ cluster | 4 blockers confirmed, incl. `RAR:110` unimplementable-as-written and the `lq_idx` width unsound at every config; A5 F-11 refuted; A4 F-03/F-05 downgraded. |
| `V10-predicates.md` | the age/precedence predicate layer | Quadrant form **inverts 50.4 %** of reachable pairs and is permissive-normative; load space UNSOUND at all 4 configs (independent of V9); frontier count settled; census = 178 uses. |
| `V11-external-owners.md` | the 8 outside-the-15 obligations | 6 sustained (2 blocker-class), 1 downgraded to MAJOR, `must-invent` refuted; composition layer routes a reader to **v1**. |
| `V12-instrument-plans.md` | **9 conflicting measurements** + plans + clarity | Settled each: malformed tables **0** (A12 refuted), §0–§8 15/15 (§0–§9 false), `Homes:` dangling **1** vs content-empty **22**, gate 45/99, `sta_done` 205, `ADR §2.3` 9–10 sites, plan `I1`/`I4` collision confirmed. **New MAJOR:** `status.md:78-82` certifies Gate 2 clean with no artefact. |
| `V13-concurrent-review.md` | reconciliation with the parallel 2026-10-09 review of the same HEAD (3 blockers / 51 majors vs this session's 18) | **Both partly right; merged confirmed blocker set = 20.** Session A caught two blockers this session missed (B19 `kill_real_complete` — 0 consumers, payload cannot form `fu_real_complete`'s identity; B20 `LRQ:146`'s dual `scheduled` writer rules with a self-defeating carve-out). A's "mutually exclusive" `st_addr_ready` claim is **refuted** — V8's FENCE-closed ruling holds. A's fix for B13 is **foreclosed** by `LQSupport:138/59`. New item 23: the shared `write_addr` slot tuple carries **no Nack bit** though `PSQ:41/123` require one — a defect invisible to both-ends seam comparison, because both ends omit it consistently. |

## V13's two blockers, for the fix wave

- **B19** `LRQ:71` fires `kill_real_complete(tid, lrq_idxs)` with **0 consumers** in Parent/Block/IQ, and
  `grep cluster_id|iq_local_id LRQ` = 0, so it cannot form `fu_real_complete`'s payload (`Block:299`); the parent
  holds that pair only as the dispatch echo *into* the IQ. Needs a carrier ruling (item 21).
- **B20** `LRQ:146` states both "the winner sets `scheduled`" and "the selection pass is not a writer"; its
  re-selection carve-out self-defeats (replay clears at `:111`, re-issue skips `generation_alloc` at `:71`) ⇒ an
  in-flight cflow with `¬scheduled` can be re-selected ⇒ two passes / double free. Needs one rule (item 22).

## Reading order for a fix wave

1. The consolidated report §2 (the 18 verified blockers) and §9 (the 20-item grill queue).
2. `V8`, `V12`, `V13` before trusting any single reviewer's count — these three adjudicate the conflicts, including one reviewer's spec quote presented as an ADR quote and one false gate attestation in `status.md`.
3. The A-report for the file you are editing, then the V-report that verified its claims.

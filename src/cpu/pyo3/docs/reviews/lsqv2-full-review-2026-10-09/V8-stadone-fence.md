# V8 — sta_done / FENCE-wedge adversarial adjudication (2026-10-09, HEAD 720fef444f)

**Adjudication: the FENCE wedge (M1/BLK-1/M3 class) is CLOSED at HEAD** — A3 and A17 are right on the wedge; A1's BLOCKER is refuted; A7 is confirmed but is a non-wedge consistency defect; A5/A10 are real-but-impactless home gaps; A11 is a self-acknowledged subsumption; A1 F-13 is refuted.

`sta_done` census (my own `grep -o -E 'sta_done|staDone|sta_complete|staComplete' | wc -l` at HEAD, occurrence counts): Block 80, PSQ 79, Parent 24, VSQ 10, StoreUnit 7, TB 3, LRQ 1, LoadUnit 1, VLQ 0, RAW 0, RAR 0, MB 0, StoreSet 0, VecLSQ 0 — the A5/A10 "V4-era" numbers reproduce exactly at HEAD; no fabrication on their side.

Ruled predicate (ADR §20 G-2): `drained = sta_done ∧ (link list empty ∧ ORB-empty)`, placeholder carve-out MANDATORY; §20 M1 adds `sta_done` to both retire facts; G-12/G-21 read "(with store bytes)" as settled `psLsElem > 0`/`= 0`; §10 companions (2)+(4) put a barrier hold on BOTH `st_addr_ready` AND the **drain gate**.

| row | drained `sta_done` | placeholder carve-out / `psLsElem` | barrier hold |
|---|---|---|---|
| Block:49 §0 | ✔ | ✔ | `st_addr_ready`+`visibility` ONLY — `drain` row has NO hold |
| Block:80/81 I17/I18 | ✔ | ✔ | two-frontier form |
| Block:410 §6.5 | — | — | asserts "one predicate on **two** frontiers" — contradicts Parent:164 |
| Block:406, :554 | ✔ | ✔ (exclusion) | — |
| PSQ §1.2 :54 / §3.8 :250–253, :255 | ✔ | ✔ | none on `drain` (:251); visibility ✔ |
| Parent:164 `drain_frontier` | ✔ | ✔ | **✔ "holds … until `barrier_processed`" (§10 companion (4), PAR-12/BLK-06)** |
| Parent:165/166 | ✔ | ✔ | ✔ / ✔ but self-admittedly vacuous |
| RAW:65 | **✘ (pre-M1 form)** | ✘ | cites Block I18 |

Per-claim verdicts:
- **A3 CLOSED — CONFIRMED.** 0-credit placeholders verified verbatim (Block:61 "no credit", VSQ:18, PSQ:24); `retire_ready` excludes placeholder + `psLsElem = 0` store (Block:406/80, PSQ:252/255, Parent:166); release chain discharged (PSQ:47/142, Parent:76 W19 listener, ADR G-21/G-22); FENCE retires on `executed`=`barrier_processed` (VSQ §3.2 #1b) set by the parent's ROB-head walk (ADR §19 `g-10`), frees on M3 trigger (b) (VSQ:85/106). No circularity: the setter does not read `drain`.
- **A1 F-01 [BLOCKER] — REFUTED as BLOCKER; PARTIAL as wording.** Block:554 does print "`sta_done` ∧ residency ∧ check-complete **hold**" for a store that "never calls `write_addr`" (PSQ:255 says every `sta_done` term is "FALSE for it for the whole of its life"), but the same sentence reconciles it: "hold **because `retire_ready` excludes it** from its candidate set (settled `psLsElem = 0`)". One behaviour, one sentence — MINOR phrasing, not a contradiction forcing two behaviours.
- **A7 F-05 [MAJOR] — CONFIRMED as a consistency defect, NOT a wedge.** §10 companion (4)'s drain barrier hold is verbatim-present only at Parent:164; absent from Block:49 and PSQ:251; Block:410 positively rules "two frontiers", contradicting the parent's three. Consumers read the parent-published pointer, so no FENCE passes an *unprocessed* state in the wired design and nothing wedges (holds are conservative); the residual is a re-derivation-by-Block/PSQ under-hold risk — the PT-H20 class in mirror direction (Block:730 precedent). MAJOR, axis A/B.
- **A5 F-05 / A10 F-03 [MAJOR] — PARTIAL.** Facts verified: RAW §1 is an M1-named home, `sta_done` = 0 in RAW, RAW:65 restates the pre-M1 formula with R5's subsumption parenthetical. But the row is an **input** ("read, not owned — LSQParentCL §3.4") and names "not yet STA'd" as an at-risk case; a pre-STA store can never read address-ready (`st_addr_ready` carries `sta_done`, Block:49/PSQ:250), so **no cycle window exists**. Faithfulness gap at a named home, zero behavioural delta → MINOR-equivalent.
- **A11 F-09 [MINOR] — CONFIRMED-fact / harmless.** Parent:166: "**Under the carve-out this clause has no candidate to act on** … it is **subsumed, not contradicted**". Documented vestigial guard, not a soundness-concealing vacuous invariant → NIT.
- **A1 F-13 [MINOR] — REFUTED.** Block:49's "G-2 must not recreate the `retire_ready` defect" explains the *drain* carve-out's necessity (`drained` would be FALSE forever at every FENCE since it has no `sta_done`); Block:406's exclusion governs a different frontier's candidate set. The rationale is live, exactly as ADR G-2 words it.
- **A17 refutation — CONFIRMED.** No live wedge in the five-frontier placeholder/zero-participation readings.

[gap] items needing an architect ruling: (1) Block:410 "two frontiers" vs Parent:164/§10-companion(4) drain barrier hold — which is the family's rule, and add it to Block:49/PSQ:251 or strike it from the parent; (2) retire fold's residency quantifier over an *expected-but-not-yet-presented* second cflow of a cross-line store — no rule states retire waits for the un-delivered half of the `psLsElem`-cycle run (adjacent to the "straddling head" item, task #5).

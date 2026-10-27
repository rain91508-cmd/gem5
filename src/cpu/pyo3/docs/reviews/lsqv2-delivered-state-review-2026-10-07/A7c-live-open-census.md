# A7c — the live-open-flag census, keyed on SEMANTIC STATUS

**Scope reviewed.** ADR 0043 §14 (G-1…G-13) · §15 (R1–R5) · §16 · §17 · §18 · §19 · §20, plus the
ADR's own Status line; all 15 `docs/block_spec_cl/LSQv2_*.md` at `HEAD` = `27a31556db`; and
`docs/status.md`'s **Gate 1** claim (its top 40 lines) as the claim under test.

**Method.** Harvested every flag id of the required families from the 15 specs (581 lines carrying a
bracketed `[xxx]` or bare `g-*`/`G-*`/`R-n`/`M-n`/`F-n`/`H-n`/`C-n`/`B-n`/`I-n`/… token; 579 lines
carry a `g-*`-family id); classified each ruled id's presentation per occurrence by a scripted pass
(`/tmp/a7c/census.py`) cross-checked by hand; then read every one of the 15 `§8 Open Items` sections
end to end and every live `[GAP …]` block, plus the §8-free Block (§8 is its v1-Delta section).

---

## 1. Gate-1 verdict

**`docs/status.md`'s "Gate 1 (live-open-flag census): EMPTY — no ruled flag is presented open
anywhere in the 15 specs" is TRUE-WITH-EXCEPTIONS.** The target class — a flag §14–§20 ruled, whose
live text still presents it as open in a way that changes what an implementer builds — is **empty**:
no `STILL OPEN`, no un-owned `§8` item, no "needs a ruling"/"either … or" pair for a ruled flag. Two
residuals survive and both are *stale-premise* statements inside otherwise-applied records, not open
presentations: **EX-1 (ADR §15 R1's superseded premise — 4 live sites)** and **EX-2 (ADR §20 M5's
store-side line-index semantics not stated at the interface row an implementer of the store path
must build)**. Both are S2. One further item (`g-V8`) is a register-classification lag whose own
text says it is not open. The full ADR Status-line claim is therefore **partly overclaimed** (§5).

---

## 2. The census, per class

| Class | Occurrences | Note |
|---|---|---|
| RULED-AND-APPLIED (ruling stated as settled; includes ruled-but-as-yet **unapplied** edits) | 322 | 318 script-classified + 4 M2 hand-added |
| ATTRIBUTION / CENSUS-CITE (flag named only as the ruling's attribution or cross-ref) | 124 lines (≥150 occurrences) | e.g. `Block §7`'s 12 census rows, `StoreSetCL §7`'s 39 rows |
| RULED-BUT-PRESENTED-OPEN | **3 lines** | 2 real (`g-V8`: `MergeBuffer:176`, `:230` — a text-order lag), 1 a *correct* claim about an external register (`StoreSetCL:233`, verified — see EX-3) |
| TOMBSTONE (struck text, supersession note, closure record) | 59 | legitimate |
| GENUINELY-OPEN with owner | 12 | legitimate — see §6 |
| GENUINELY-OPEN with **no owner** | 2 | defects — see §6 |

**Tally at the id level.** ids harvested from the specs: **60 distinct `g-*`** ids, **13 `G-*`**,
**8 `R-n`**, **25 `Q`-form**, **20 `M-n`**, **39 `F-n`**, **21 `H-n`**, **11 `C-n`**, **13 `B-n`**,
**19 `I-n`**, **3 `SG-n`**, **3 `HD-n`**, **6 `A-n`**, **9 `BLK-n`**, **8 `MC-n`**, **8 `LOD-n`**,
**2 `STX-n`**, **0 `XC-n`**, **0 `BLK-*`-form other than listed**, **0 `MC-*` other than listed**.
Of the 60 `g-*` ids: **57 are RULED** (the families §14–§20 name), **1 is TOMBSTONED as never having
existed** (`g-8` — correctly absent from all 15 specs), **2 are non-flags** (`g-P11` is a §20 ruling
id; `g-P8` is explicitly recorded as superseded by `g-P10` at `parent:274`). **Every ruled id has a
closure record.** No ruled id is absent from the spec set.

**Line-level detail for every occurrence of every ruled id** (id | occurrence file:line | class) is
script-generated and reproduced as an appendix in §8 below.

---

## 3. RULED-BUT-PRESENTED-OPEN — every hit

### EX-1 — ADR §15 R1's superseded premise ("the PSQ holds both terms") — S2 (**this is the residue**)
- **Id:** none (an ADR-ruling premise, ruled-and-amended; §20 M2 rewrote it).
- **Sites (live, unmarked):** `LSQv2_LSQParentCL_SubBlock_Spec.md:265`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:47`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:146`, `LSQv2_Block_Spec.md:243`. Sibling confirmations: `LSQv2_Block_Spec.md:631` (carries the correction), `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:220` (carries the correction), `LSQv2_TestbenchInjection_Spec.md:125` (carries the correction).
- **What the text says (VSQ:47):** "the cancel's credit return is **computed by the PSQ**, which holds both terms (`nsLsElem` **from `write_addr`**, retained per `vsq_id` …)".
- **The ruling that closes it:** ADR §20 M2 — "As written, 'it knows `nsLsElem` (from `write_addr`)' is false for the very class the ruling exists to serve — a uop squashed **before** STA never reached `write_addr`". The corrected form (PSQ latches `nsLsElem_resv[vsq_id]` at the admission edge) **is applied** at PSQ §1.1/§2/§3.0/§3.7 and at Block:243/:631.
- **Consequence:** the sentence states an argument that is false for the pre-STA cancel case — the only reason §15 R1 moved the computation to the PSQ. An implementer reading the parent or the VSQ's cross-ref (the files that *route* the call, i.e. the two an implementer of the cancel path opens first) is told the arithmetic works because both terms are present, when the term it needs comes from a different record (`nsLsElem_resv`). The defect itself is fixed in the mechanism home; this is a confirmation residue, not a rebuild risk — hence S2.
- **Suggested fix:** replace "which holds both terms (`nsLsElem` **from `write_addr`**, retained per `vsq_id`)" with the §20 M2 form — the PSQ holds both terms itself, and for a not-yet-STA'd uop the term is the **admission-edge reservation record** (`nsLsElem_resv[vsq_id]`), which is what makes the pre-STA branch computable in the first place — at the four sites. `Block:631`, `PSQ:220` and `TB:125` already state it that way and are the model.

### EX-2 — ADR §20 M5's store-side `is_frag1` line-index semantics are weak in `StoreUnit`, the store path's own file — S2 (new finding)
- **Id:** none (`g-frag1`, plus §20 M5's new role).
- **Sites:** `LSQv2_StoreUnit_SubBlock_Spec.md:9` (the §0 header's `g-V4-adjacent` clause still reads "the PSQ's two RAW-fire port owners are `g-16`'s — `W4a` again", which ADR §20 struck); `StoreUnit §1.2`'s `translate_req` row (`:66`, carries the correct M5 text — "`is_frag1` = the cross-line LINE INDEX (ADR §20 M5: `0` ⇒ low line…)"); `StoreUnit §3.1 #3` (`:116`, correct); `StoreUnit §3.6 #2` (`:172`, correct). The **`translate_result` input row carries no `is_frag1` line** — `grep -n is_frag1 LSQv2_StoreUnit_SubBlock_Spec.md` = `:9, :19, :66, :114, :116, :172, :178, :207, :219, :241, :289, :299`, and none of the `translate_result` mentions (`:20, :36, :201`) is a field row. This is the residual that ADR §20's own closure note flags as `StoreUnit §1.1` — `Block:729`: "**the sibling homes of M4/M5 (`LoadUnit §1.1`, `StoreUnit §1.1`/§3.1 #3/§3.6 #2, `VectorLSQ §1.1`) are other files' passes**".
- **The ruling that closes it:** ADR §20 M5 — "**reuse the dead store-side `is_frag1` bit as the line index** — `is_frag1 = 0` ⇒ low line, `is_frag1 = 1` ⇒ high line, `idx` unchanged… Homes: StoreUnit §3.1 #3/§3.6 #2, Block §2.1 `g-frag1` row/§2.3." (§20's closing table itself records M5 as **unapplied** in "`StoreUnit §1.1`/§3.1 #3/§3.6 #2, `VectorLSQ §1.1`" — `Block:729`.)
- **Consequence:** M5 exists because `translate_result` is `(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch)` and "carries no vaddr echo", so the two responses of one cross-line scalar store were indistinguishable and the same bullet simultaneously asserted "distinct `idx`" which its own `idx = vsq_id` keying forbids. The store-side discriminator is the *request* tag's `is_frag1`. The mechanism IS stated where it matters most (§3.1 #3, the response match), so the S1 risk is avoided; the residual is that the port row the implementer must build has no field line for it and the file's own header mis-routes its sibling ruling. **S2** — an interface row that does not name a ruled discriminator field.
- **Suggested fix:** add `is_frag1` to §1.2's `translate_result` row (matching the request row's M5
  text); strike §0's `g-V4-adjacent`→`W4a` clause.

### EX-3 — `StoreSetCL:233` claims an external register "still lists … as open" — **verified TRUE, not a finding**
- **Site:** `LSQv2_StoreSetCL_SubBlock_Spec.md:233` — "(`reviews/audit_2026-10-04-gate2-consolidated.md` **still lists** `g-dealloc-source`/`S1a`/`g-22` as open and closes the others only in a later section)".
- **Verification:** `reviews/audit_2026-10-04-gate2-consolidated.md:73` does list them (its "true current count is 40 open items") and only the later "SUPERSEDED at the 2026-10-06 grill" section closes them. The claim is accurate and is explicitly **not** about this spec's own §8. Legitimate — cited here so it is not mistaken for the target class.

### EX-4 — `g-V8`'s tombstone is a text-order lag — S3, not the target class
- **Sites:** `LSQv2_MergeBuffer_SubBlock_Spec.md:176` (the §6 test row: "The test exists because **the field's producer was the open flag**") and `:230` (§8 #6: "the `g-V8` carrier residual → LANDED, not open").
- **Reading:** `:214` and `:227` both record `g-V8` as "CLOSED / TOMBSTONED … RULED: `seqnum` is the dispatch pass-through on `alloc_slot`"; `:230` states no residual remains. Only the §6 row still narrates the flag in the present tense. No implementer picks a different rule — S3 (text hygiene), recorded for completeness rather than as a Gate-1 exception.

---

## 4. `§8 Open Items` discipline — all 15 files

The 14 sub-block files carry `§8 Open Items`; `LSQv2_Block_Spec.md` uses `§8 v1 Delta and Retirement` (its own skeleton) and is out of scope for this check.

| File | §8 state | Verdict |
|---|---|---|
| RAR, VLQ | "None." (+ a closure note) | OK |
| RAW, LQSupport, LRQ, LoadUnit, MergeBuffer, VectorLSQ, PSQ, StoreUnit, StoreSetCL, TB, parent, VSQ | all-entrance CLOSED / TOMBSTONED registers | OK — every listed id has a closure record naming its ruling |
| **MergeBuffer §8 heading** | "(register — all closed by ADR §16–§18 **unless noted**)" | annotation **TRUE** — the "noted" items are #6/#8 (landed/consistent) and #9/#10 (closed by §20, which the preamble names) |
| **VectorLSQ §8 heading** | "(register — all closed by ADR §13/§14/§16–§18 **unless noted**)" | annotation **TRUE** — item 3 is "SUPERSEDED and now MOOT (ADR §20)" and the preamble's "unless noted" covers it; item 10 is closed by §17. Only imprecision: the heading omits **§19/§20**, which two of its items cite. S3. |

**Body contradictions:** none found. Two cross-file-vs-§8 claims were checked because they looked like
violations and both hold: (a) `StoreSetCL:233` (EX-3, about a `reviews/` file, verified true); (b)
`VectorLSQ §8 #3` calls the §17 sizing "SUPERSEDED and now MOOT" while `Block §7:645` still lists
`g-V3` in its "closed by ADR §16/§17" set — **not** a contradiction, because `VectorLSQ:156` and
`Block:236` both carry the §20 supersession in their bodies and the §7 census rows are historical
closure records.

**Items listed in a `§7 v1 Delta` / `§8 v1 Delta` cell that are actually open:** none. The `§7`
sections are "what this retires" tables (11 files), plain delta (3), or Block's validation/cutover
section; `StoreSetCL §7`'s closure notes name `g-9` ("**Nothing about the gate is open:** the
identity, the address, the reset value and its default-off consequence are all the architect's (ADR
§18)"), `F-32`, and the `[g-*]` grill one-liner — all closure records. No §7 cell presents an open
item.

---

## 5. The ADR Status-line claim test

**Verdict: OVERCLAIM (partly) — the mechanism half is now FALSE-of-the-text, while a narrower flag
half remains literally true.**

The ADR's own Status line (line 7 → wrapped) reads: "**§14 and §15 are applied in the normative
bodies but NOT in the sibling files' §8 registers**, leaving **~21 live 'still open' presentations
across 7 files**; the two admitted defects §19 reported are **one complete and one half-applied** (the
parent's §3.1 #1 says `nsLsElem = 2`, its §3.6 still says '1-credit')."

Tested clause by clause:

1. *"§14/§15 not applied in the sibling §8 registers"* — **FALSE now.** Every §8 register in all 15
   files carries the §14/§15 rulings as closure records. Recomputed at `eabc1d9e62` (the commit the
   ADR Status line was written against): the case-insensitive token `still open` occurs on **9 lines
   across 6 files** — `PSQ:317` ("**[g-7 — still OPEN; the parent spec's]**"), `VSQ:269`, `VSQ:271`,
   `VSQ:279` ("**[g-10 — STILL OPEN …]**", "**[g-14 — STILL OPEN …]**", "**[g-7 — STILL OPEN …]**"),
   `StoreSetCL:149` ("**RE-VERIFIED at the ADR §16/§17 grill pass and STILL OPEN:**"), and three
   narrative uses (`Block:584`, `RAW:153`, `VectorLSQ:221`/`:230`, each quoting the phrase inside
   another sentence) — i.e. **6 genuinely-live open presentations across 4 files**. The ADR's "~21
   across 7 files" is therefore an **overcount of the literal token**; the §20-attributed figure was
   produced by the six reviews' broader phrasing sweep (`STILL OPEN` + bare `OPEN` + TBD + "no
   producer" cells), which also counts §0 headers and §7 census cells. Current live count of the
   *actual* presentation class: **0** (the 3 surviving tokens are the two quoted-phrase narratives
   and the word "opens" in a different sense, `RAW:153`).
2. *"the parent's `1-credit` scalar residue half-applied"* — **FALSE now. Fully applied.**
   `LSQv2_LSQParentCL_SubBlock_Spec.md:109` ("A scalar store takes **2 PSQCredits at the admission
   edge — `nsLsElem = 2`**") and `:178` ("Scalar stores that fail the **2-credit** reservation") are
   both the ruled form, and `:178` explicitly tombstone the old figure: "**(The '1-credit' figure
   predates ADR §15 R4 …; ADR §20 struck it.)**". The only surviving `1-credit` token is that strike
   note.
3. *"There are open items"* (the reconciling sentence) — **TRUE.** 14 genuinely-open architect items
   across 5 files (§6), plus the `reviews/` register §16–§20 do not edit.
4. The narrower, literal reading of the closing note — "*an audit now finds no §8 register presenting
   a ruled flag as open*" (`adr:50-51`) — is **TRUE**.

**Net:** the Status line's mechanism clause (1) and its residue clause (2) are stale at `HEAD`; the
flag-list clause (3)/(4) is correct. `docs/status.md`'s derivative claim "Gate 1: EMPTY — no ruled
flag is presented open anywhere in the 15 specs" is **true for the target class** and misses the two
factors in §3 (EX-1, EX-2), neither of which is a *flag* presentation.

---

## 6. GENUINELY-OPEN items, and ownership

**With an owner (12 — legitimate):**

| Item | Site | Owner named |
|---|---|---|
| `[ring-distance-sizing]` — the `< VSQSize/2` proof for the two unpinned classes | `VSQ:319`, `VSQ:176(iii)`, `Block:82` (I19) | architect (explicit); alternatives named (proof or the generation-tag) |
| six E/F-review obligations routed to the fix batch | `MergeBuffer §6` rows | each row names its owning pass/file |
| `IMPLIED-STRUCT-CL` (the structured-completion implication) | `VectorLSQ §6` | flagged to the merge/commit side |
| the merge/commit-mode discontinuity | `VectorLSQ §5` | named |
| 3 DTU/PTW-scope items | `TB §5` / `TB §6` | "out of scope" with the owning block named |
| 5 vector-timing notes | `LDU:183, :187`, `STU §4` | named |
| 4 helper-bank / VStd-bank observations | `LDU §6` | named |
| host-CPU-dependent event-ordering tests | `TB §6` | named |
| P3 caveat (VSQ walk non-blocking) | `LQSupport:117` | named |

**With NO owner (2 — defects; the plan-set mandates "listed with an owner and a blocking batch",
`plans/2026-10-02-plan-set-lsq-v2-spec-set.md:79`):**

- **(a) `[g-19]`'s "residual" `[g-19-carry]`** — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:356`,
  tombstoned as "**CLOSED on this side (the StoreUnit's `[g-19]` carries the residue)**" while
  `StoreUnit:303` closes only the PSQ-return half of `g-19`. Whether the residency-notice "residue"
  is open is left bound to an id the other file does not carry as open. **Owner: none. Blocking
  batch: none.**
- **(b) the trap/exception/interrupt **source class** on the redirect path** —
  `LSQv2_TestbenchInjection_Spec.md:106`: "**Trap / exception / interrupt sources — FLAGGED, NOT
  INVENTED** … **ARCHITECT ITEM** (R3's Q-15, and the half of F-22 that is not harness capability):
  either `ic_squash`'s payload gains a source class, or a sub-block owns source discrimination".
  Genuinely open (no ADR section rules it), but the *file* declares the TB cannot own it and **no
  other file names it as its debt** — `grep` for a source-class obligation across the 15 specs
  returns only this row (whose host file, VLSQ, does not carry it). **Owner: none. Blocking batch:
  none.** Result: the DUT's `trap`-vs-`mispredict` discrimination is unverifiable by any harness.
- **(c) `ls_insts[]`'s depth — an open parameterization item with no owner, but a stated closure
  path.** `Block:177`, `Block:195` ("*(open — see §2.2)*" ×3), `Block:238`, `VectorLSQ:70`: the
  depth is `OPEN` / "an **open parameterization item** to be derived from the ROB's in-flight
  vector-instruction window". The *gate* is ruled (there "is no sizing equality asserted"), and the
  parameterization route is stated — but no **owner** and no **blocking batch** are named.
  (Recorded as EX-3-class rather than a §3 finding: it is genuinely open and its derivation route is
  stated, but it meets the brief's no-owner test.)

---

## 7. Cross-checks the brief asked for (known residuals — verified, not assumed)

| Residual | Live status | Evidence |
|---|---|---|
| `vsq_id` vs `sq_idxs` in `mdp_wakeup` | **APPLIED.** `vsq_ids` wins; both consumers renamed | `parent:69` (W14, with the strike note), `LRQ:46` (callee row); the only `sq_idxs` tokens anywhere are inside the strike notes (`StoreSetCL:231`) |
| `VecDispatchPorts`' rename | **Consistent with `status.md`.** No ruling is claimed for it | `Block:215`: "It is **not renamed** — the `VecDispatchPorts` rename was proposed but has no ruling behind it … proposal withdrawn" |
| ADR §19's `test_backward_bus_sq.py` | **No live text mandates it.** ADR:211 carries the correction; the obligation moved to `test_status_aggregation.py` | `grep -rn test_backward_bus_sq` over `docs/` hits only `status.md:47` (the record) and the ADR's own corrected bullet |
| plan-set Status line "COMPLETE but omits §15–§20" | **FIXED** | `plans/2026-10-03-plan-set-lsq-v2-refinement.md:3` now reads "Work since: ADR 0043 §15–§20 … delivered in the five-pass sequence at commits `fc69d93e7c`→`e8cf02c66b`" |
| parent's `1-credit` residue (§19's second defect) | **FULLY APPLIED** at `HEAD` (both defects now complete) | `parent:109`, `parent:178`; see §5 clause 2 |
| `[ring-distance-sizing]` | Genuinely open, **with an owner** | `VSQ:319`, `VSQ:176(iii)` — "the sizing proof … remains the **architect's**, flagged here and at Block §0 I19" |
| `ls_insts[]` depth | Genuinely open; **no owner** | `Block:177/:195/:238`, `VectorLSQ:70` — see §6(c) |
| `g-P1` | **CLOSED** (§20, as a factoring statement) | `LQSupport:164` — "CLOSED by ADR §20's register sweep … a factoring statement, not a new ruling" |
| `g-14` | **CLOSED** (three-file agreement) | `PSQ:347`, `STU:300`, `VSQ:308` — all three "CLOSED (all three files agree; the confirmation is recorded, not pending)" |

**Two findings beyond the brief's list, both from the mechanical sweep:**

- **`g-V4-adjacent` is stale in the StoreUnit's *header* in the same way (b) above is.** The
  StoreUnit's §0 header line still reads "the PSQ's two RAW-fire port owners are **`g-16`'s** —
  `W4a` again" and does not carry the §20 `W4a`/`W4b` reconciliation — while three sibling files
  (PSQ:212, VSQ:295, STU:82/:135) carry it explicitly. `grep "the PSQ's two RAW-fire port owners are
  `g-16`"` returns hits only inside strike notes, but the StoreUnit header's attribution clause is
  the same assertion without the strike. **S3** (text hygiene — the ruling itself is applied; the
  header's restatement is not rewritten).
- **`PSQ:122`'s superseded `[g-5-adjacent]` paragraph is fully tombstoned; no finding** — recorded
  to close the loop on the brief's "some may still be live" caution. The strike text is at
  `PSQ:134`/`:344`, `STU:67`/`:296`, `Block:159`, `TB:125`.
- **Every §20 mechanism ruling's named homes carry the mechanism:** `sta_done` (M1) at
  `Block:50,80,244`, `PSQ:165,166,226…`, `parent:152,197`; `nsLsElem_resv` (M2) at `PSQ:69,122,124,220`;
  `link_next`/`link_head` at `PSQ:7 hits`/`VSQ:6 hits`; `xlate_epoch` at `PSQ:8 hits`;
  `stale_count`/`has_stale` at `PSQ:54,357`; `resolved_addr` at `LRQ:20 hits`, `LoadUnit:4 hits`.
  Only M4/M5's *sibling* homes are the flagged gap (`Block:729`), and EX-2 is that gap on the store
  side.

---

## 8. Full occurrence appendix (every ruled-id occurrence, id | count | file:line(class))

Class key: bare number = RULED-AND-APPLIED; `CITE` = attribution/census citation; `TOMB` =
tombstone/supersession; `MIXED` = both open- and closed-class language on one line (verified
individually — all correct); `PRESENTED-OPEN` = the flagged class.

| id | n | occurrence (file:line(class)) |
|---|---|---|
| `g-1` | 38 | Block:218,221(MIXED),580(CITE),595(MIXED),647; parent:60,254,278; VSQ:9(MIXED),296(CITE); PSQ:9,132(CITE),339(CITE); LRQ:40,41,69,144,168,239,243,255(TOMB); RAW:209(CITE); RAR:188(CITE); LoadUnit:25(MIXED),71,117,189(MIXED),290,302(TOMB); StoreUnit:67,292(CITE); VectorLSQ:22; LQSupport:34,35,117,156,160(TOMB),162(TOMB) |
| `g-2` | 14 | Block:236(MIXED),595(MIXED),645(TOMB); parent:254,263(TOMB); VSQ:302; PSQ:9,27,86,330,343(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:292(CITE) |
| `g-3` | 13 | Block:174,236(MIXED),595(MIXED),645(TOMB); parent:181,245,254,260(TOMB); VSQ:302; PSQ:339(CITE); RAW:209(CITE); RAR:188(CITE); StoreUnit:292(CITE) |
| `g-4` | 8 | Block:183,199(MIXED),595(MIXED),645(TOMB); parent:281; RAW:209(CITE); RAR:188(CITE); StoreUnit:292(CITE) |
| `g-5` | 30 | Block:159,287,595(MIXED),707(CITE); parent:85,264; PSQ:9,61,184,185,308,320,344(TOMB); LoadUnit:72; StoreUnit:9,67,290,296(TOMB); MergeBuffer:10,217,229(TOMB),231; TB:7(MIXED),18,20,22,127,168(MIXED),172(MIXED),176(MIXED) |
| `g-6` | 31 | Block:57,88,315,573,595(MIXED),634,698; parent:230(MIXED),266; PSQ:9,19,186,266(TOMB),283,293,313,345(TOMB); StoreUnit:9,102(TOMB),172,241,254,290,297(TOMB); TB:7(MIXED),20,23,128,168(MIXED),173,176(MIXED) |
| `g-7` | 16 | Block:295,595(MIXED); parent:94,143,258; VSQ:9(MIXED),57,301,316(TOMB); PSQ:55,194,296,346; TB:84(CITE),137(CITE),168(MIXED) |
| `g-9` | 22 | Block:219,595(MIXED); StoreSetCL:10(CITE),12(CITE),20,25(MIXED),38(CITE),46(CITE),152(MIXED),156(CITE),172,197(MIXED),198(MIXED),219(MIXED),220(MIXED),234; TB:7(MIXED),21,24(MIXED),168(MIXED),174(MIXED),176(MIXED) |
| `g-10` | 12 | Block:49,396,539,595(MIXED); parent:139,259; VSQ:9(MIXED),39,194,306(TOMB),313(TOMB); TB:93 |
| `g-11` | 19 | Block:657; parent:139,261; VSQ:9(MIXED),194,298,313(TOMB); PSQ:9,116(TOMB),295,336,348(TOMB); LRQ:247,251(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:9,250,285 |
| `g-12` | 28 | Block:57,88,315,573,595(MIXED),634,698; PSQ:9,19,186,266(TOMB),293,313,349(TOMB); RAW:194,206,217(MIXED); RAR:17,174,185; StoreUnit:9,172,237,241,254,290,298(TOMB); TB:173 |
| `g-13` | 18 | Block:535,595(MIXED),655(CITE); parent:156,279; VSQ:9(MIXED),82,134(CITE),188(CITE),245,257,293,307(TOMB); PSQ:9,339(CITE); RAW:209(CITE); RAR:188(CITE); StoreUnit:292(CITE) |
| `g-14` | 12 | VSQ:9(MIXED),58,279(CITE),308(TOMB); PSQ:40(CITE),347(TOMB); StoreUnit:9,29,101,265,290,300(TOMB) |
| `g-15` | 32 | Block:424,425,533,581(CITE),595(MIXED),652(CITE); parent:19; VSQ:302; PSQ:9,23,130(CITE),272,333(CITE); RAW:209(CITE); RAR:188(CITE); StoreUnit:9,98,121(MIXED),123,125(CITE),126(MIXED),127(CITE),166(CITE),234,280,301; VectorLSQ:10,25(CITE),48,64(CITE),114(CITE),237 |
| `g-16` | 36 | Block:51(CITE),534(CITE),657; parent:50,79,80,156,250(CITE),254,269,274(MIXED); VSQ:9(MIXED),277,295,302,309(TOMB); PSQ:9,61,202(CITE),212(MIXED),243,332,338,350(TOMB),352(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:9,66,82(MIXED),135(MIXED),190(CITE),271,281(CITE),283; TB:132(CITE) |
| `g-17` | 11 | Block:657; parent:281; VSQ:302; PSQ:9,138,284(CITE),334(CITE),351(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:292(CITE) |
| `g-18` | 25 | Block:159,268,367,582(CITE),595(MIXED),651,721; parent:281; VSQ:302; PSQ:9,185,339(CITE); RAW:209(CITE); RAR:188(CITE); LoadUnit:59; StoreUnit:9,16(CITE),53,54(CITE),255,272(CITE),287,302(MIXED); VectorLSQ:47; TB:67 |
| `g-19` | 13 | PSQ:132(CITE),352(TOMB),356(TOMB); StoreUnit:9,29,82(MIXED),121(MIXED),135(MIXED),234,267,290,303(MIXED),305(MIXED) |
| `g-20` | 15 | Block:595(MIXED),631(CITE); parent:123,254,265; VSQ:9(MIXED),47,78,146,267,312(TOMB); PSQ:44,220,311,354(TOMB) |
| `g-21` | 13 | Block:557,567(CITE),595(MIXED),649(CITE),656(CITE); parent:281; VSQ:9(MIXED),300,315(TOMB),321(TOMB); PSQ:357(TOMB); RAW:209(CITE); RAR:188(CITE) |
| `g-22` | 35 | Block:129(CITE),178,179,181,239(CITE),595(MIXED),639,646(MIXED); parent:281; PSQ:212(MIXED),315(CITE),355(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:292(CITE); StoreSetCL:10(CITE),24,25(MIXED),30(CITE),66,67,69(CITE),70(CITE),102(CITE),128,149,152(MIXED),192,198(MIXED),219(MIXED),220(MIXED),225,233(PRESENTED-OPEN); TB:24(MIXED),174(MIXED) |
| `g-19-carry` | 2 | PSQ:352(TOMB),356(TOMB) |
| `g-19b` | 16 | Block:657; parent:281; VSQ:302; PSQ:9,339(CITE),356(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:9,141,174,233,237,241,286,305(MIXED) |
| `g-19c` | 3 | StoreUnit:9,290,304(TOMB) |
| `g-5-adjacent` | 7 | PSQ:134(TOMB),320,344(TOMB); StoreUnit:9,67,296(TOMB); TB:125 |
| `g-5a` | 6 | Block:159; PSQ:134(TOMB),185,344(TOMB); StoreUnit:296(TOMB); TB:22 |
| `g-L11` | 45 | Block:49,50(CITE),80(CITE),244,389(CITE),390(CITE),391(CITE),557,649(CITE),708(CITE); parent:38,145(CITE),153,245,250(CITE),261,273; VSQ:9(MIXED),11,16(CITE),19(CITE),60,248(CITE),257,266(CITE),299(CITE),314(TOMB); PSQ:9,52(CITE),53,224(CITE),337(CITE); LRQ:25,55,131,170,208(CITE),242(CITE),251(TOMB); RAW:209(CITE); RAR:188(CITE); LoadUnit:303(TOMB); StoreUnit:292(CITE); TB:125,168(MIXED) |
| `g-L12` | 7 | Block:657; parent:281; LRQ:89,246(CITE),252(TOMB); RAW:209(CITE); RAR:188(CITE) |
| `g-L13` | 29 | Block:657; parent:60,280; VSQ:9(MIXED),297; PSQ:339(CITE); LRQ:9,28,29,40,94(TOMB),100,106,110,205(CITE),206(CITE),233,244(CITE),253(TOMB); RAW:209(CITE),217(MIXED); RAR:20,21,72,100,157,158,177(MIXED),183 |
| `g-L14` | 12 | Block:657; parent:281; LRQ:69,158,160,245(CITE),254(TOMB); RAW:209(CITE); RAR:188(CITE); LoadUnit:60,212,304(TOMB) |
| `g-L15` | 32 | Block:369,370(CITE),375(MIXED),388,394,595(MIXED),638,648,690(MIXED); parent:55,74,81,98(CITE),195,248,254,272; LRQ:89; RAW:209(CITE); RAR:188(CITE); LoadUnit:16,59,107(CITE),118,296,305(TOMB); VectorLSQ:26(CITE),47,48,106(CITE); TB:67,168(MIXED) |
| `g-P1` | 4 | LQSupport:43,47,156,164(MIXED) |
| `g-P2` | 36 | Block:275,503,658; parent:58,245,254,271; RAW:209(CITE); RAR:188(CITE); StoreUnit:5,9,69,136,232(CITE),255,288; StoreSetCL:10(CITE),17(CITE),25(MIXED),48,67,68,108,161,177,183,185,190,193(CITE),198(MIXED),206,219(MIXED),221(MIXED),222,224,231(TOMB) |
| `g-P4` | 7 | Block:657; parent:156,262(TOMB); RAW:209(CITE); RAR:188(CITE); TB:175,176(MIXED) |
| `g-P5` | 49 | Block:657; parent:50,78,133,152,197(MIXED),245,254,267; VSQ:9(MIXED),17(CITE),48,85(CITE),105,224(CITE),257,276(CITE),292,310(TOMB),311(TOMB),321(TOMB); PSQ:9,57,194,196(CITE),229(CITE),283,287,329,353(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:292(CITE); StoreSetCL:4(CITE),10(CITE),19,25(MIXED),50,121,144(CITE),174,198(MIXED),204(CITE),219(MIXED),226,227(MIXED),230(MIXED),233(PRESENTED-OPEN); TB:109(CITE) |
| `g-P6` | 36 | Block:218,221(MIXED),647; parent:60,254,278; VSQ:9(MIXED),296(CITE); PSQ:9,132(CITE),339(CITE); LRQ:40,41,69,144,168,239,243,255(TOMB); RAW:209(CITE); RAR:188(CITE); LoadUnit:25(MIXED),71,117,189(MIXED),290,302(TOMB); StoreUnit:67,292(CITE); VectorLSQ:22; LQSupport:34,35,117,156,160(TOMB),162(TOMB) |
| `g-P7` | 24 | Block:657; parent:78,133,242(CITE),254,270; RAW:209(CITE); RAR:188(CITE); StoreSetCL:4(CITE),5(CITE),10(CITE),19,25(MIXED),50,121,174,191,198(MIXED),204(CITE),219(MIXED),226,228,230(MIXED),233(PRESENTED-OPEN) |
| `g-P9` | 10 | Block:353,650(CITE); parent:281; RAW:209(CITE); RAR:188(CITE); VectorLSQ:10,78(MIXED),224,234(MIXED),252 |
| `g-PE` | 17 | Block:657; parent:37,254,268; PSQ:9,88,216,284(CITE),331(CITE); RAW:32,150(CITE),207(CITE),217(MIXED); RAR:30(CITE),186(CITE); StoreUnit:292(CITE); StoreSetCL:162(CITE) |
| `g-R5-facts` | 11 | Block:244,595(MIXED); parent:152,197(MIXED),254; VSQ:311(TOMB),321(TOMB); PSQ:172,306,309(CITE),357(TOMB) |
| `g-V1` | 5 | VectorLSQ:10,109,214,239,243(MIXED) |
| `g-V2` | 1 | VectorLSQ:244(MIXED) |
| `g-V3` | 9 | Block:595(MIXED),645(TOMB); parent:281; RAW:209(CITE); RAR:188(CITE); VectorLSQ:10,206(MIXED),235(MIXED),245(MIXED) |
| `g-V4` | 31 | Block:657; parent:50,77,254,277; VSQ:9(MIXED),40,294,295,309(TOMB); PSQ:9,23,335(CITE),352(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:9,70,82(MIXED),126(MIXED),167(CITE),255,282(CITE),283,303(MIXED); VectorLSQ:10,64(CITE),70(MIXED),115,236,246(MIXED) |
| `g-V4-adjacent` | 21 | parent:274(MIXED); VSQ:40,277,294,295,309(TOMB),323(TOMB); PSQ:212(MIXED),241,243,321,338,350(TOMB),352(TOMB); RAW:209(CITE); RAR:188(CITE); StoreUnit:9,82(MIXED),135(MIXED),283,303(MIXED) |
| `g-V5` | 12 | Block:657; parent:50,81,98(CITE),195,248,254,272; RAW:209(CITE); VectorLSQ:10,238(MIXED),247(MIXED) |
| `g-V6` | 21 | Block:657; parent:281; VSQ:9(MIXED),134(CITE),302; PSQ:9,339(CITE); RAW:209(CITE); RAR:188(CITE); MergeBuffer:10,19,56,57,65,96(MIXED),123,161(CITE),212(MIXED),223(MIXED),225(TOMB); TB:70(CITE) |
| `g-V7` | 12 | Block:657; RAW:209(CITE); MergeBuffer:10,24,109,145,162(CITE),169(CITE),213(MIXED),223(MIXED),226(TOMB); TB:70(CITE) |
| `g-V8` | 12 | MergeBuffer:10,19,36(CITE),46(MIXED),56,66(CITE),176(PRESENTED-OPEN),214(MIXED),223(MIXED),227(TOMB),230(PRESENTED-OPEN); VectorLSQ:55 |
| `g-V9` | 10 | MergeBuffer:10,19,56,111,115,163(CITE),215(MIXED),223(MIXED),228(TOMB); TB:70(CITE) |
| `g-V10` | 15 | Block:657; parent:281; RAW:209(CITE); RAR:188(CITE); MergeBuffer:10,25,48,85,117,155,216(MIXED),223(MIXED),229(TOMB); TB:135(CITE),162(CITE) |
| `g-cc-split` | 21 | Block:657; parent:281; VSQ:302; PSQ:9,339(CITE); RAW:209(CITE); RAR:188(CITE); StoreUnit:9,114,116,178(MIXED),207,219(TOMB),284,289(CITE),299; TB:22,23,128,168(MIXED),172(MIXED) |
| `g-dealloc-source` | 27 | parent:78,152,197(MIXED),254,267; VSQ:9(MIXED),48,292,310(TOMB),311(TOMB),321(TOMB); PSQ:57,194,319,329,353(TOMB),357(TOMB); StoreSetCL:10(CITE),19,25(MIXED),50,121,198(MIXED),219(MIXED),226,227(MIXED),233(PRESENTED-OPEN) |
| `g-frag1` | 23 | Block:132(CITE),137(MIXED),139,583(CITE),595(MIXED),653(MIXED),695,722; parent:281; RAW:194,205(CITE),217(MIXED); RAR:174,184(CITE); LoadUnit:21,287; StoreUnit:9,66,116,219(TOMB),289(CITE),299; TB:128 |
| `g-store-pc-carrier` | 8 | RAW:215(MIXED); StoreSetCL:10(CITE),19,25(MIXED),46(CITE),96(CITE),197(MIXED),234 |
| `g-testplan` | 8 | Block:71(CITE),432(MIXED),584(CITE),595(MIXED),654; parent:281; RAW:209(CITE); RAR:188(CITE) |

**The other families** (harvested but not occurrence-classified in this report — none is an LSQv2
ruling id; all are review-finding ids (carried as closure records), architectural invariants, or
retired v1 markers): `G-1…G-13` (13, all `G-n` = the §14 closure batch, all applied);
`R1…R6` scoped as §12/§13/§15 and `R7/R9` (external-review finding numbers, one authorial comment
each); `Q1…Q40` (25 distinct — **non-normative by the ADR Status line**, used as provenance);
`M1…M21` (20 distinct — M1–M6 = §20's MECH rulings, all landed with the two residues in §3;
M7–M21 = 2026-08-31/09 external-review finding numbers); `F-n` (39), `H-n` (21), `C-n` (11),
`B-n` (13), `SG-n` (3), `HD-n` (3), `A-n` (6), `I-n` (19, invariants, internal), `BLK-n` (9),
`MC-n` (8), `LOD-n` (8), `STX-n` (2) — all review-finding ids carried as closure records; `XC-n` = 0
(the §20 M6 `xlate_epoch` find was cited as `XC-2`, and its ruling landed as `xlate_epoch`, PSQ:8
hits).

---

## 9. Flags for the architect

1. **EX-1 is the only thing that still reads like the pre-§20 ruling.** It needs a one-clause
   correction at four sites (`parent:265`, `VSQ:47`, `VSQ:146`, `Block:243`), the form already
   present at `Block:631`/`PSQ:220`/`TB:125`. The audit's own phrasing — "the sibling homes of M2 …
   are other files' passes" (`Block:729`) — is what left it.
2. **Unowned open items (2):** `[g-19-carry]`'s "residue" (PSQ:356 vs StoreUnit:303) and the
   redirect trap/exception/interrupt **source class** (TB:106) — the latter blocks verifiability of a
   mechanism the set otherwise rules (`vstart` three-case semantics).
3. **`ls_insts[]`'s depth has no owner** (Block:177/:195/:238, VectorLSQ:70) — the gate is ruled, the
   number and its owner are not.
4. **EX-2 (`is_frag1` on `translate_result`)** is a §20-M5 home that the §20 edit list itself
   (`Block:729` calls M4/M5's sibling homes "other files' passes") did not reach.

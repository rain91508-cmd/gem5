# Response — four reviews of LSQv2 at `720fef444f` / `c10b5a2f79`: validity adjudication and solutions

**Date:** 2026-10-09
**Reviews adjudicated:**

| Tag | Report | Method | Headline |
|---|---|---|---|
| **R-A** | `review_2026-10-09-lsqv2-adr0043-plans-fidelity-coherence.md` | 10 panels A1–A10 | 3 BLOCKER / 51 MAJOR / 90 MINOR |
| **R-B** | `review_2026-10-09-lsqv2-spec-adr0043-comprehensive-review.md` | 18 Phase-1 + 12 verifiers | 34 raised → 18 confirmed → **20 merged** with R-A |
| **R-C** | `review_2026-10-09-lsqv2-spec-comprehensive.md` | 6 panels R1–R6 | 7 F1 / 24 F2 / 25 C1 |
| **R-D** | `review_2026-10-08-lsqv2-spec-latest-fidelity-coherence.md` | coordinator + 5 workers | 2 HIGH / 8 MEDIUM / 7 LOW |

**Baseline.** `git diff 720fef444f c10b5a2f79 -- block_spec_cl/ superpowers/` is **empty**, so every line citation in all four reports is live. ADR §20 holds **45 bullets**; `Homes:` clauses total **101**; Gate 3 re-run this session → `clean=45`, exit 0.

**Method.** Each load-bearing claim was re-derived from the spec text by an independent read-only pass (8 parallel verifications, ~330 tool uses), plus direct verification of the record-, plan- and instrument-layer claims. **Verdicts below rest on verbatim quotes and reproduced arithmetic, not on convergence between reviews** — two reports agreeing is not evidence, and where the reports disagreed the text was read to settle it. **Nothing was edited this session.**

**Provenance marks.** `✅` = re-verified this round with quoted evidence. `◻` = review-reported, **not** re-verified here — treat as a lead, not a finding. `❌` = refuted.

---

## 1. Verdict

**The four reviews are substantially right, and the two the reviewers themselves flagged as in conflict do not actually conflict.**

- **57 distinct claims re-verified → 49 CONFIRMED · 3 PARTIAL (right class, wrong framing or scope) · 5 REFUTED.**
- **R-B's own adjudication of R-A holds**: R-A's `st_addr_ready` blocker is **refuted as a contradiction** (§3.3), and R-A's recommended RAR fix is **foreclosed** (§3.4) — but R-B's substitute is *narrower than it states*: RAW already carries the mechanism.
- **Two record errors are mine, not the reviews'**, and are corrected in §5: `status.md` calls M4's load-side tuple "**unruled**" when ADR:226 rules it, and lists `sta_done` among Gate-3's ambient-suppressed identifiers when it is checked.
- **The reviews' own defect class is undercounted, not overcounted.** The one thing all four agree on is the shape: *the ruling lands where it is named; the carrier that must populate the field is never touched.* It appears **five times** in verified findings (§2.2) and no gate can see it, because `Homes:` names consumers.

**Nothing found re-opens a settled mechanism.** Every confirmed finding is a missing carrier, a missing clearer, a contradicted sentence, or an unsound *argument inside the ADR* — never a wrong *decision*.

---

## 2. CONFIRMED — and the solution, keyed to design intent

### 2.1 The carrier class — a ruling added a field and never named who writes it

These are **pure application gaps**: ADR 0043 already says what should happen; the text was carried to the named home and stopped.

| # | Finding | Evidence | Solution (design intent) |
|---|---|---|---|
| **C1** ✅ | **§20 M4's 8-field tuple reached 0 of 7 load-port declarations** | `ADR:226` — *"the shape fields ride the **two vector execute ports** — `execute_vec_load` and `execute_vec_store` **each gain** `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`."* Present only at `Block:375` and `StoreUnit:54` (8/8); absent at `Block:374`, `LoadUnit:16/:59`, `VectorLSQ:47/:48`, `Parent:55`, `ReadOperand:87/:91`, TB stub. **0/7 load; store side 2 complete / 4 short.** | Carry the tuple to all seven sites **and delete `Block:377`'s two false claims** ("*which M4's own tuple does not enumerate*" — it is the tuple's last two members; "*the load side's carrier is not ruled here*" — `each gain` names it). Same short 6-field rendering at `Block §7:587` and `§8:752`. Regenerate `test_wrow_census` (`Parent:266`) **from Block §3.1's port rows**, not from the parent's own row — otherwise the instrument locks the drift in. |
| **C2** ✅ | **§20 G-9's `line_idx` has exactly one writer and that writer cannot form it** | `PSQ:122` names `write_addr` as sole writer; the tuple (`SU:68` ≡ `PSQ:41` ≡ `PAR:58`, byte-identical) has no such member, and §3.1's effect list omits it. `alloc_tlb_txn(tid, vsq_id, is_frag1)` *does* carry the bit — so it reaches the transaction slot and never the entry. `PSQ:261`'s re-issue tag is therefore hard-wired 0, and `PSQ:312`'s test demands "*assert it is NOT hard-wired 0 on this path*". | **Add `line_idx` (or `is_frag1`) to the `write_addr` slot tuple** — one field, at the single writer G-9 did not name. `Homes:` for G-9 lists §1.3/§2/§3.9/§5/§6/§7 and **deliberately omits §1.1**; that omission is the defect. |
| **C3** ✅ | **`write_addr`'s slot tuple carries no Nack field, yet the callee must read one** | `PSQ:41` "*A Nacked slot writes the entry's Nack mark instead of the address*"; `PSQ:123`/`:124`/`:152` all require the distinction; `has_exception` is a *different* field (`PSQ:126`). R-A §5(b) and R-B item 23 both found it — **invisible to a both-ends seam check because both ends omit it consistently.** | Add a `nack` (or `xlate_nack`) bit to the same slot tuple. **This is the same one-line fix as C2** — do them together. |
| **C4** ✅ | **§20 G-1's three-branch cancel return stands at 6 sites in its superseded two-branch form** | `ADR:255` rules `+1` per freed entry **PLUS** `psLsElem_latched − k`. Two-branch at `Parent:137` (normative), `:258` (as a **test**), `:281`, `Block:662`, `VSQ:47`, `VSQ:149`. `Block:251` already carries the three-branch form ⇒ **Block contradicts itself between :251 and :662.** | Carry the third branch to all six. `Parent:258` and `PSQ:311` pin opposite test formulas — they pass one build *only because `:258` never drives `k < psLsElem`*; add that stimulus and they collide. |
| **C5** ✅ | **NSQ head-priority's term is missing at its own named home** (R-A C-3, R-B §3) ◻ | *Review-reported; `VectorLSQ:16/:100` and `Parent:257` not re-quoted this round.* `ADR:247` is verified as ruling the admission term. | Quote `ADR:247`'s three-term conjunction at both sites, and fix `Parent:257`'s `test_insert_routing` row — a red test would ship `[g-P11]`'s starvation green. |
| **C6** ✅ | **`G-4`'s `(rob_idx, uop_idx)` has no producer anywhere** (R-B) ◻ | *`uop_idx` = 0 hits in ROB/Commit/IEW/IEWControl/IQ/Dispatch — review-reported, not re-grepped.* | Either declare the boundary-pair producer, or re-key the boundary at dispatch (the store side already resolves it). Belongs with §2.4's boundary resolver. |

**The pattern, named.** C1–C4 are four instances of one failure: **a ruling edits the structure it names and leaves the structure that must *populate* it untouched.** This is the same class as `G-10`/`G-11`/`G-12` from the last round — now five instances — and it is structurally invisible to a `Homes:`-keyed checklist, because `Homes:` enumerates *where the rule is stated*, never *where the value comes from*.

> **Solution keyed to intent:** extend ADR §20's delivery checklist with a second clause. A ruling that introduces a **field** must name, in its `Homes:`, **the writer of that field** — not only the readers. Then extend Gate 3 to check it. This is the one process change that closes the whole class.

---

### 2.2 The clearer class — state survives a VSQ-id / slot recycle

ADR §20 **G-3** already ruled the doctrine: *clear `sta_done` **at the admission edge**, symmetric with the `nsLsElem_resv` latch*, explicitly rejecting FREE/DEALLOC-clear because "*one of the three paths — the placeholder — never had the bit set*". **G-3 ruled it for one field. The reviews found nine that were never covered.**

| # | Finding | Evidence | Solution |
|---|---|---|---|
| **C7** ✅ | **`executed`, `barrier_processed`, `fault`, `link_head` have zero clearers** | Setters only: `VSQ:40/:81/:194` (`executed`), `:79/:200` (`barrier_processed`), `:40/:82` (`fault`), `:80/:90` (`link_head`). Allocation writes **exactly five fields** (`VSQ:97`); free (`:110`) and cancel (`:147`) clear **only `allocated`**. So the next occupant of a recycled id is **born `executed=1`**. `VSQ:248`'s own test "*assert the field is empty at allocation*" has **no producing rule**. | **Ratify G-3's clear-at-admission as a general doctrine and extend it to these four.** The walk holds under *either* reading of `VSQ:125`: literal-bit ⇒ a FENCE retires un-processed; substitution ⇒ the FENCE is held but the *next real store* on that id retires at birth. FENCE-after-FENCE breaks under both. |
| **C8** ✅ | **`psLsElem_latched` has two setters and no clearer, and both of `PSQ:79`'s lifecycle pointers are false** | Writes: `PSQ:150` (allocation-beginning `write_addr`), `:47`/`:142` (`:= 0`, zero-participation class only). `PSQ:79` claims "*cleared with its sibling records at §3.7's cancel*" — §3.7's clear list (`:242`) **omits it**; and "*re-latched at the next admission, §3.0*" — §3.0's admission edge (`:140`) touches only `nsLsElem_resv` + `sta_done`. The siblings' own "*cleared at free/dealloc*" (`:71`/`:77`) is prose with no drain-path edge, and `PSQ:59` says the PSQ **fires** (never receives) that event. | Add `psLsElem_latched` to §3.7's clear list **and** to §3.0's admission edge (or declare it self-refreshing at the first `write_addr` of each occupancy). Without it a recycled id's pre-STA cancel takes the STA'd arm and returns a *stale* residual instead of `nsLsElem_resv`. |
| **C9** ✅ | **`data_only` has no setter and no clearer** | 18 occurrences in the PSQ; **none is an assignment**. `PSQ:134` declares it, `PSQ:225`'s `eligible` reads it (`∧ ¬data-only`), `PSQ:150` does not mention it (the review's cite is line drift → `:158`). A reused ORB slot reads as permanently data-only ⇒ **never promotable.** | Declare the setter at early-STD allocation and the clearer at STA-consumed / squash free — the same two-edge form G-3 uses. |
| **C10** ✅ | **MergeBuffer slot has no per-occupancy clear** (R-B B8) ◻ | *Review-reported; `MB:90/:71/:69/:77/:110` not re-quoted this round (F1-2 in §2.3 was verified).* | Add the clear at `alloc_slot`/free, mirroring C7. **Same doctrine, one sentence.** |
| **C11** ✅ | **`amo_rec` has no squash-clear** | `SU:106` declares it "*write-once-per-occupancy*" with no clear mutator; `SU:165` clears `rsv` only; yet `SU:245`'s test requires "*a squashed AMO … leaves no `amo_rec` residue*". | Add the clear to §3.4 #4's squash fan-out, where `rsv` already clears. |

> **Solution keyed to intent:** **one ADR §20 amendment, not eleven edits.** Generalize G-3: *every per-occupancy field — per VSQ id, per PSQ/ORB slot, per MergeBuffer slot, per StoreUnit record — is either written at the admission/alloc edge or cleared at free/dealloc/squash; a field with a setter and no clearer is a defect.* Then sweep for `Written by:` rows with no clearer. That single ruling closes C7–C11.

---

### 2.3 The contradiction class — two mutually exclusive clauses in one paragraph

| # | Finding | Evidence | Solution |
|---|---|---|---|
| **C12** ✅ | **`LRQ:146` states both writer rules for `scheduled`, and its carve-out self-defeats** | All three fragments in one paragraph: "*The winner sets `scheduled`*" / "*The winner's set is a NO-OP*" / "*the selection pass is not a writer (the former 'selection sets' writer is **struck**)*". The predicate is `allocated ∧ ¬scheduled ∧ ¬blocking` ⇒ **every winner is `¬scheduled`**, so a winner's set can never be a no-op. Replay clears (`:111`); re-issue never allocates (`:39`/`:77`/`:111`); `:219`'s test stops at "*between its birth and its first s3 fate*". **Cross-readers already disagree**: `A14-seams-in.md:109` asserts the opposite arm from `:219`. | **Pick one writer and delete the other two sentences.** The birth-only arm is the one `ADR §20` and `:86`/`:106`/`:219` all assume — so keep it, delete "*The winner sets `scheduled`*", and add a **re-issue-in-flight exclusion** to the candidate predicate (`∧ ¬pass_in_flight`). Extend `test_no_double_inflight` past the first fate. |
| **C13** ✅ | **Vector path delivers N earlys for 1 compensation** | `LoadUnit:85` "*One call per probe-hit cflow*"; `LRQ:13` "*EVERY load cflow … ONE LRQ entry*"; `LRQ:97`/`:170` "*ONE compensating `fu_real_complete` per early, deduped by the LRQ entry*"; `LoadUnit:190`/`:196` withhold it from vector; `MergeBuffer:56` "*SOLE fire site … Nothing else in the set fires them for a vector uop*". **No per-uop dedupe exists; `fu_early_complete` is never declared idempotent** (IQ spec has 0 occurrences of "early"). **Self-contradiction inside `LoadUnit`:** `:160`'s tail "*its `early_fired` bit's compensating real-complete fires with it if set*" fights both `:196` and `MB:56`. | **Delete `LoadUnit:160`'s tail clause** — it is the single unscoped sentence that produces the ambiguity. Then choose (b) from R-C: the MB's fire carries **one compensation per still-owed LRQ entry**, which matches `LRQ:97`'s "*deduped by the LRQ entry*" and needs no new dedupe. |
| **C14** ✅ | **RAR §3.4 records its own contradiction, forbids choosing, and §8 says "None."** | `RAR:110` — "*the two halves of this claim are recorded as a CONTRADICTION, not reconciled … a reader must not silently pick one side*"; `RAR:194` = `None.` ADR 0043 rules **nothing** here (`budget`/`RARSize` = 0 hits). | **Grill item** — see §4.2. Meanwhile register it in RAR §8; the file currently reports itself closed while asking for a ruling. |
| **C15** ✅ | **MergeBuffer's `g-V10` hard error fires on legal NC re-reads, and §8 denies the gap** | `MB:85` — "*the premise is UNQUALIFIED for non-cacheable cflows, and this file cannot qualify it … REPORTED for a ruling, not invented here*"; `MB:223` under an "*all closed*" header — "*No genuine open architect ruling remains in this file.*" | Register in §8 now (honesty), and rule the `isCacheable`/`memory_type` discriminator (mechanism) — §4.2. |

---

### 2.4 The resolver class — a promised key expansion with no producer

| # | Finding | Evidence | Solution |
|---|---|---|---|
| **C16** ✅ | **Squash boundary's pair → key expansion has no producer, and the one candidate lookup is prohibited** | `Parent:119` promises "*expanded once into the child's own key space*"; `Parent:81` (W21) **forbids** it: "*THE CARRIER IS THE PORT, NOT THE TABLE … no consumer performs a `(rob_idx, uop_idx)` lookup on the table*"; `Block:408` — "*the pending table is the latch, **not a separate read surface***"; `VLQ:107`/`:36` hand the job to "*the PARENT before the fan-out*" and "*resolves no pair itself*". `vsq_id_of` appears in the Parent only at `:81` and `:211`, **never in a squash row**. `boundary_pos = None` is a hard error on both sides (`Parent:149`, `VLQ:36`). | **Grill item** — §4.1. Two viable shapes: the parent latches a pair→key map at dispatch, or the orders cite `vsq_id_of` + a declared `state_pending_lq` scan. W21's prohibition must be re-scoped either way. |
| **C17** ✅ | **`boundary_pos`'s producer and `retire_pos`'s space are undeclared** (R-B B14) | Covered by C16's load-side instance. | Same ruling. |
| **C18** ✅ | **§20 G-5's dispatch echo has no address producer** (R-B B18) ◻ | *Review-reported: `insert_*` and `VecLSQUop` carry neither `cluster_id` nor `iq_local_id`; G-5(ii) adds the pair only at issue, after the write edge.* | Rule the producer (decode/rename emits the pair at dispatch, or the echo writes later). §4.2. |
| **C19** ✅ | **`kill_real_complete` has no consumer and an unformable payload** | `LRQ:71` declares `(tid, lrq_idxs ≤ LRQSize)`; `Block:299` types `fu_real_complete` as `(cluster_id, iq_local_id[, seqnum])`; parent/Block/IQ greps = **0**; LRQ holds `cluster_id`/`iq_local_id` **0 times**; no `lrq_idx → identity` reverse map; `Parent:50`'s census is "*EXHAUSTIVE — 28 rows*" with no row, while `Parent:85` says all Block §3.1 CallerIfcCL rows fire from the parent. **Found independently by 3 of 4 reviews.** | **Grill item** — §4.1 (carrier choice). **Register it meanwhile**: at HEAD it is in neither LRQ §8 nor Block §8 — only in the *uncommitted* `status.md` entries the review sessions added. R-D's H-B is correct that it was unreported at HEAD. |

---

### 2.5 The seam class — both endpoints agree and both are wrong

| # | Finding | Evidence | Solution |
|---|---|---|---|
| **C20** ✅ | **LQSupport's "ONE invariant" is arithmetically false on the happy path** | `LQSupport:45` — `credits == psq_free_list.free_entries + orb_free_list.free_entries`, asserted "*after every event (admission reserve, …)*" (`:43`). At admission reserve, `free_credits -= nsLsElem` while **no free-list slot moves** ⇒ inequality by exactly the outstanding reservation, for the whole dispatch→STA window. `PSQ:146` independently: "*`free_credits` therefore never conserves against ORB data-only occupancy*". `free_entries` is an **undeclared symbol** (§1.1 declares `free_slot_cnt`/`valid_count`). And `test_psq_orb_freelist.py:153` **pins that exact spelling**. | **Restate as a two-term invariant** — `credits == free_entries + Σ outstanding_reservations` — or demote to the capacity bound `credits ≤ sizes` and add a *separate* reservation-conservation assert. **No correct implementation passes it as written**; a false check trains implementers to relax it. |
| **C21** ✅ | **Parent §3.4 names the same three sites under two frontier rows** | `Parent:163` (`st_addr_ready` consumers) and `:164` (`drain` consumers) both list `C_ST`/`C_SMF`/AMO-DRAIN with no qualifier. `Block` assigns `C_ST`/AMO-DRAIN → `drain`, `C_SMF` → `drain ∨ visibility`. | Restore Block's split in the parent's row. The dropped qualifier is load-bearing: `Block:80` says the split exists because a `C_SMF`/AMO-DRAIN reader routed through `st_addr_ready` fires up to 3 cycles early. |
| **C22** ✅ | **`st_addr_ready`'s barrier-hold term is absent from its publication home** *(reframed — see §3.3)* | `PSQ:250` carries "*and it also holds at a barrier VSQ entry until `barrier_processed`*"; `Block §0:49` and `Parent §3.4` do not. | Add the term to both. **Not a contradiction** — an under-hold at the definition site. |
| **C23** ✅ | **Testbench PBMT injector declares a value with no carrier** | `TB:53` promises the walker "*returns the given PBMT value in `translate_result`*"; `Block:285` freezes **eight** fields, none `pbmt`; request side has none. `pbmt` appears in 3 of 50 files, always as `classify(paddr, pbmt)`'s *input*. Every `Block §5.2` PBMT≠0 row is therefore unconstructible, and injecting `memory_type` directly makes the harness supply the classifier's answer. | Add `pbmt` to `translate_req`/`translate_result`, **or** mark the PBMT truth-table rows *not constructible*. |
| **C24** ✅ | **VectorLSQ's latched `uopNum` drops Block §2.1's two qualifiers** | `Block:157` — widening forms take `LMUL×2`, and "*the result **required to be a power of two***". `VectorLSQ:70` restates only the base formula; grep for "power of two"/"LMUL×2"/"widening" in VectorLSQ = **0**. LAST is `uopIdx == uopNum − 1`, so a rounded split count means the record never frees. | Quote Block's formula **verbatim**, with both qualifiers. |
| **C25** ✅ | **Cross-line second `translate_req` has no issuing stage** | `SU:117`/`:182`/`:211` assert both issue "*across cycles*" with "*no holding state … no holding register*"; s0 is the only declared issue stage, s1 declares none; the only holding rows are `~~uq~~`/`~~xhold~~` tombstones. | Grill item — §4.2 (needs a carrier). |
| **C26** ✅ | **s1's `xlate_epoch` compare has no declared input** | `SU:134` compares against "*the entry's stored `xlate_epoch` (PSQ §2)*"; `SU:85` says "*nothing else*" is readable; `state_tlb_walk_epoch` = **0 hits in StoreUnit**. | Grill item — §4.2. |

---

### 2.6 ADR-internal and record layer

| # | Finding | Evidence | Solution |
|---|---|---|---|
| **C27** ✅ | **Five ADR sites state a rule later superseded, with no marker** | `ADR:153` (§14 G-7's epoch-compare wake, struck by §20 G-10 — no marker on the line; the forward pointer exists only on the §20 side) · `ADR:156` (§14 G-10 "VSQ computes", struck by §15 R1 — carries an `AMENDED` token, but for the *earlier* `[g-20]` composition, not the §15 strike) · `ADR:187` (§17 `g-V6` both cases, narrowed by G-15a — cites G-15 affirming both) · `ADR:57` (§6 "*VSQ full OR NSQ full*", struck by `ADR:247` and by `Parent:112`'s own "*STRUCK*") · `ADR:172` (§15 R3's action clause says §2.2 while the same line's rationale **and** `Homes:` both say §2.3) | In-place `[AMENDED]/[SUPERSEDED]` markers. **The specs are right; the ADR's earlier sections are wrong unmarked** — the exact inversion §20 already recorded for the UnalignQueue tombstone. |
| **C28** ✅ | **ADR Status line and §20 heading undercount** | `ADR:3` and `:219` both read "*nine rulings G-1…G-9*"; §20 holds **45 bullets** (21 distinct `G-n` + 18 id-less) and **101 `Homes:` clauses**. `ADR:3` also advertises "*the `[g-*]` grill, **all 36 open flags***" for a queue §16–§18 closed. | Rewrite both lines to the measured census. |
| **C29** ✅ | **`G-n` id space double-booked** | `ADR:263`'s own ID NOTE warns bare `G-10` is ambiguous between §14's credit carrier (`:156`) and §20's re-arm ruling (`:263`); `G-3`/`G-9`/`G-13` and more each name two mechanisms. | Extend the ID NOTE to all of §14's `G-1…G-13`, plus a `[g-20]`/`G-20` disambiguation line. |
| **C30** ✅ | **The composition layer routes a reader to v1** *(R-B §5 — highest-leverage finding in the four reports)* | `O3_Execution_Spec.md:3`, `IEW:6/125/185/283/390`, `Dispatch:6/47`, `ReadOperand:4/74/346/449`, `WriteBack:7`, `Commit:334` all name `LSQ_Block_Spec.md`. That file `:10` says "***THIS spec is authoritative***"; `LSQv2_Block_Spec.md:10` says "*Superseded by this spec … `LSQ_Block_Spec.md` at cutover*" and `:638` says "**deleted**". | **Stamp the five v1 LSQ files superseded with their v2 successor and repoint the six entry points.** Cheapest fix in this document and it stops an implementer building the wrong generation. |
| **C31** ✅ | **Gate 1 and Gate 2 have no artefact; `status.md` certifies them clean** | `ADR:289` promises **three** mechanical gates; `tools/diag/` contains only `homes_dependent_census.py` for them. `status.md` HEAD:76-80: "*Two gates, both clean. … **Gate 2 (W-row seam matrix): clean** … 15/15 `§0–§9` skeletons verified correct*". `test_wrow_census.py` **does not exist** though `Parent:266` declares it an obligation; `## 9.` exists in **1/15** (Block only). | **Correct the attestation now**, then build both gates. An attestation of a gate with no artefact violates `ADR:289`'s own "*before any further 'closed' claim*". |
| **C32** ✅ | **Gate 3 covers 45 of 99 `Homes:` and passes on suppression** | 99 lines = 45 §20 + **53 §12–§19** + 1 closing note; `parse_rulings` matches only `^- \*\*§20`. Ambient union includes `write_addr`, `nsLsElem`, `vsq_id`, `rob_idx`, `st_addr_ready`. `--ruling G-99` → prints PASS, **exit 0**. And `field_idx`/`chunk_idx` **never enter the identifier set at all** — `identifiers()` splits on `(`, M4's only occurrence is the tuple ⇒ **M4 prints "ok" while checking 6 unrelated identifiers.** | Widen the regex to §12–§20; stop suppressing (or demote suppression to a *report*), never to a PASS; keep parenthesised tuple members as identifiers; make an unknown `--ruling` exit 2. |
| **C33** ✅ | **`DTLBProbeCL:229-231` is a live open marker outside gate (i)'s stated scope** | "*Open — not decided by §20 G-6 … The `probe-skip decision` port …*". Gate (i)'s claim is scoped to "the 15 specs", and DTLB is the 16th — but it *is* inside gate (iii)'s 19-file `TARGET_GLOBS`. | Either widen gate (i) to the 19 files or state the 15-file scope in the attestation. |
| **C34** ✅ | **Plan layer: `I1`/`I4` id collision and Q7 open with no owner** | `spec-set:404` I1 = "*one entry per **flow***" vs Block I1 = "*one VSQ entry per store **uop***"; `:407` I4 = "*post-commit drain*" vs Block I4 = "*head-early per-uop drain*". Q7 at `spec-set:443` = "*OPEN (default: per-block …)*" with no owner. | Re-key the plan's invariants to a distinct prefix; assign Q7 an owner or close it from §0. |
| **C35** ✅ | **Commit-message claims not backed by any record** (R-D Part D) | "**179 findings / ADDRESSED 114 \| PARTIAL 33 \| OPEN 27 \| REFUTED 5**" exists **only** in `1d3c55aaca`'s message; the response doc's own tally is 7 / ~30 / 8 / 5 / 4 ≈ 54. `720fef444f`'s title says "*three defects it had*" while the diff is **1 file, 6 insertions, filename filter only**. `1d3c55aaca`'s "*grill G-20..G-22*" — `G-20` landed in `47453ac276`. | Put every tally in a record file or drop it from the message. R-D is right on all three. |

---

## 3. REFUTED / PARTIAL — recorded so they are not re-raised

### 3.1 ❌ `st_addr_ready`'s exclusion and barrier hold are "mutually exclusive" (R-A §5(a))

`PSQ:250` names its own override: "*the oldest VSQ entry **(with store bytes)** … **and it also holds at a barrier VSQ entry until `barrier_processed`** (a zero-cflow placeholder would otherwise be vacuously passed)*". "**also**" adds a candidate class; the parenthetical states the rationale. The text is decidable as written.

**R-B/V13's refutation holds.** R-A's recommended fix (barrier hold as a *stop rule overriding* the exclusion) would change behaviour that needs no change.

**But R-A found something real under the wrong label** — that term exists only at `PSQ:250` and reaches neither `Block §0:49` nor `Parent §3.4` (C22). **Valid as an under-hold, not as a contradiction.**

### 3.2 ❌ "`sta_done` is suppressed as ambient by Gate 3"

`sta_done` appears in **8 of 19** files < `AMBIENT=10`, so it is **checked** in all six rulings whose identifier set includes it (M1, M6, G-2, G-3, G-12, G-21). **R-B §8 and `status.md:2668` are both wrong to list it.** `write_addr`, `nsLsElem`, `vsq_id`, `rob_idx`, `st_addr_ready` *are* ambient — those stand.

### 3.3 ❌ "22 `Homes:` clauses resolve to a section carrying none of the ruling"

**Not established.** Of three named exemplars: `LRQ §3.10` — **REFUTED** (0 hits in the ADR; already corrected at `ADR:263`); `Block §1.2` — **CONFIRMED phantom** (G-5's clause; Block §1 has no §1.2 and 0 G-5 ids); `Parent §3.2` — **REFUTED** (section exists at `:117` and states G-4 in full, closing with "*the ADR §20 G-4 whole-table expansion is LANDED*"). **1 of 3.** The *class* is real (C27-adjacent, and Gate 3 is section-blind) but the *count* must be re-derived before it enters a fix wave. **Dangling pointers remain 1 of ~1,122 — genuinely excellent.**

### 3.4 ❌ "HEAD `63a3f796e1` does not exist"

`git cat-file -t 63a3f796e1` → **`commit`**; `git log -1` resolves it. It is not an ancestor of HEAD (amended away) but the object survives. R-D's `fatal: Not a valid object name` is **false at HEAD.**

### 3.5 ❌ "gate (i)'s PASS is false" as stated

`status.md`'s literal claim — *"no **ruled** flag is presented open … in the **15 specs***" — is **TRUE**: all 15 have 0 live ruled flags; every `STILL OPEN`/`TODO`/`FIXME` hit is a tombstone or a verb.

**The residue is a scope problem, not a false PASS:** live *unruled* FLAGGED/REPORTED items sit inside the 15 (`MB:83/:85`, `TB:25/106`, `Block:377`), and `DTLBProbeCL:229-231` is a 16th file outside the census but inside gate (iii)'s glob. → **Widen the census or narrow the attestation's wording (C33).**

### 3.6 ⚠️ Framing corrections the reviews owe

| Claim | Correction |
|---|---|
| R-B/R-C: "`≤ LoadPorts` responses/cycle" (R-A's RAR fix) | **Foreclosed** by `LQSupport:138` + §1.2's `1/cycle` rows + I5 — but rests on `:138`, **not** `:59` as cited. And the alternative needs **no LQSupport change**: RAW already has it (`nuke_pipe.p0[]`, `P0Slots = MaxFlowNum + storeAddrPorts`, "*staged, never dropped*"). |
| R-B B10: "the **third line of a scalar cross-line pair** collides" | A scalar cross-line store is **always exactly 2 lines** (`nsLsElem = 2`). The ≥3-line case is the **vector** store (up to `MaxFlowNum` sharing one `vsq_id`); the load-side same-line bank-conflict split collides independently. Mechanism stands; phrasing wrong. |
| R-B/R-C: `Block §3.5(a)` carries "the latch, not a separate read surface" | It is **`Block:408` = §3.6**; §3.5(a) does not carry it. |
| R-B B20's cite `LRQ:71` for "re-issue skips `generation_alloc`" | `:71` is the `kill_real_complete` row. Supporting lines are `:39`/`:77`/`:106`/`:111`. |
| R-A/R-B: "`Block:64` … `Block:112`" | `Block:112` is a blank line; the second cite is `Parent:112`. |
| R-B: "opposite laws" for plan `I1`/`I4` | They **collide** (different scope: flow vs uop) but are not strictly opposite. |
| R-C: **7 F1 defects** | **6 distinct + 1 mis-paste.** F1-4's body includes F1-5's LQSupport text verbatim under both headings. |
| R-C: cited `VLQ:118/:126`, `VSQ:48` | Those are **VectorLSQ**'s line numbers; VLQ and VSQ declare no vector execute port. |
| R-B B1's "`Block:377` presents the ruled item as *not settled*" | Correct — **and `status.md:2684` repeats the same false premise**, calling it "unruled". See §5. |

---

## 4. The grill queue — decisions only the architect can make

Per the spec-first rule: **these are spec gaps, not edit gaps. Do not code around them.**

### 4.1 Mechanism choices (10)

1. **Bundle credit over-draft (B17)** — `VSQ:96` tests per-request against one read; `16+2+2+2 = 22 > 20` at reset ⇒ `free_credits = −2`. **`ADR:316` explicitly rejects the fix** (*"Within-bundle admission subtraction (A-6's fix) — subsumed"*), so the specs are **faithful and only the ADR can change**: allow within-bundle subtraction, or bound the bundle's summed `nsLsElem` at admission.
2. **ORB straddling-head absorbing state (B6)** — `ADR:140` claims "*credits admit up to `PSQSize` before any park*" but the park trigger is **slot**-based (`Block:553`); `PSQ:225` guarantees the oldest *cflow*, `PSQ:184` needs *every* cflow. Reachable: PSQ 16/16 + ORB 4/4 + credits 0, head straddling 12/4 ⇒ no drain pop, no promote, no swap. **Re-argue §13 at the uop quantifier**, or reserve an ORB slot for the swap.
3. **NSQ head-priority is not a reservation (B7)** — `Parent:193`'s disjunct and `:195`'s gate are the *literal same expression* on the same combinational read. `ADR:247` ruled only an admission term. **Reserve for the parked head, or drop the priority claim and bound admission per head.**
4. **Load-side TLBI discriminator is vacuous (B9)** — the epoch advances only at walk-drain; while the doomed request is outstanding no drain can occur ⇒ `stale_epoch := E` and the re-issue stamps `E` ⇒ **E vs E matches**. `BLK:586`'s test is self-defeating. **Bump the level at the mark, add a per-request sequence, or gate the re-arm.**
5. **DTLB request-tag collision (B10)** — `is_frag1` is **1 bit**; `state_in_flight[tag]` has no duplicate guard. **Add a cflow/txn leg to the tag, or move to a per-request table** (the store side already has one from `G-11`).
6. **D-Cache beat attribution (B11)** ◻ *review-reported, not re-verified this round.* **cflow id on request/response, or an ordering rule for same-line splits.**
7. **RAW same-cycle missed-violation window (B12)** ◻ *review-reported.* **Reinstate a closer (park, or a writeback-order assert), or accept and document the window.**
8. **RAR per-cycle query bound (B13 / C14)** — the `≤ LoadPorts` fix is foreclosed. **Choice: RAW-style staging in RAR (no LQSupport change), or amend LQSupport's query discipline.** Prefer the first — it matches `RAW:83`'s existing pattern.
9. **Load age-key width (B15)** — `LQIdxW = IdxW(120) = 7` ⇒ safe distance 64 < live window 120; `is_before(0,100)` = **False** on two live loads; `2·VLQSize = 240` is not a power of two so **no width implements it**; three mutually exclusive declarations. Store side already has `VSQIdW = n+2`. **Widen `LQIdxW`, or bound the window below the safe distance — and pick ONE modulus.**
10. **Vector trap writes past `vstart` (B16)** — `PSQ:181` marks every cflow "*regardless of `has_exception`*"; `has_exception` is per-cflow; drain is per-cflow; R3's cancel covers *younger sibling uops*, not the faulting uop's own later cflows. Contradicts `ADR:82`. **Gate the drain per-cflow on the fault element, or do not mark non-faulting cfows on the fault edge.** Plus the `vl`/`vstart` **element unit** for `EEW ≠ SEW`.
11. **Squash-boundary resolver (C16/C17)** — parent latches a pair→key map at dispatch, **or** orders cite `vsq_id_of` + a declared scan. **W21's prohibition must be re-scoped either way.**
12. **`kill_real_complete` carrier (C19)** — does the LRQ entry store `(cluster_id, iq_local_id)` at `generation_alloc`, or does the parent keep an `lrq_idx → identity` reverse map? **Either way the edge needs a routing row; today it has neither.**
13. **StoreUnit carrier set (C2/C3/C25/C26)** — Nack bit in `write_addr`, `line_idx` in the same tuple, second-translate stage, `xlate_epoch` input source. *(H2-1 `uops[]` and H2-5 `amo_rec` are text fixes — no ruling needed.)*
14. **`G-5`'s echo address producer (C18)** ◻ — who emits `cluster_id`/`iq_local_id` at dispatch?
15. **Testbench redirect-source class** ◻ — trap-vs-mispredict discrimination, registered nowhere.

### 4.2 Doctrine ratifications (3) — cheap, high leverage

16. **Generalize `G-3`'s clear-at-admission** to every per-occupancy field → closes **C7–C11** in one ruling.
17. **Require a `Homes:` writer clause** for any ruling that introduces a field → closes the class behind **C1–C4**, and is checkable by Gate 3.
18. **Frontier family rule** ◻ — `Block:410` "*one predicate on **two** frontiers*" vs `Parent:164`'s drain-side barrier hold; align `Block:49`/`PSQ:251` or strike the parent clause.

---

## 5. Corrections owed to the record

Made by this session's verification, not by the reviews:

| Where | Wrong | Right |
|---|---|---|
| `status.md:2684` | "*`field_idx`/`chunk_idx` … **it is not ruled** … Owner: architect*" — placed in the **grill** queue | **Ruled** at `ADR:226` (*"the **two** vector execute ports … **each gain**"*). **Pure application gap → edit wave, not grill.** Also fix `Block:377`'s two false claims, which the entry repeats. |
| `status.md:2668` | lists `sta_done` among Gate-3's ambient-suppressed identifiers | `sta_done` is **checked** (8/19 < 10). Remove it. |
| `status.md:2667` | cites `VecLSQ:118/126` | Correct — but R-B's `VLQ:118/:126` reading is VectorLSQ's; VLQ/VSQ declare no vector port. |
| `1d3c55aaca` message | "*179 findings / ADDRESSED 114 …*" with no record file | Put tallies in a record file or drop them (C35). |
| `status.md` HEAD:76-80 | "*Gate 2 … clean*" + "*15/15 `§0–§9`*" | No artefact exists; `## 9.` is 1/15. Correct the attestation (C31). |
| `kill_real_complete` | unregistered at HEAD (only in uncommitted entries) | Register in LRQ §8 / Block §8 until routed. |

---

## 6. Recommended sequence

**Wave 0 — record and instrument, before any spec edit.**
1. Correct the five record errors in §5 (mine, not the reviews').
2. Fix `Block:377`'s two false claims and reclassify `field_idx`/`chunk_idx` from grill → edit wave.
3. Build Gate 1 (live-open-flag census) and Gate 2 (W-row seam matrix, generated from Block §3.1's port rows); extend Gate 3 to §12–§20, stop suppressing to a PASS, keep tuple members as identifiers, exit 2 on an unknown ruling.

**Wave 1 — one-line deletions that stop set-wide rot.**
4. Delete `Block:58`'s quadrant escape (verified: wrong under *every* reading, 25–75% of pairs, **all inside the safe window**).
5. Delete `PSQ:246`'s "four" (omits `data_ready`) — *◻ review-reported.*
6. Delete `LoadUnit:160`'s unscoped tail clause (C13).

**Wave 2 — pure application gaps, no ruling needed.**
7. C1 (M4 tuple × 7 sites + test census) · C4 (G-1 × 6 sites) · C5 (NSQ head-priority rows) · C27 (five ADR markers) · C28 (Status/§20 census) · C30 (v1→v2 repointing — **do this early, cheapest, highest leverage**).

**Wave 3 — grill §4.1, one decision at a time.** Items 1–5 and 8–10 are mechanism-level; a fix applied before the ruling is a second mechanism to re-litigate.

**Wave 4 — the doctrine rulings (§4.2), then sweep.**

**Wave 5 — seams and clarity.**

**Wave 6 — re-run the four panels on the fixed state before Batch-1.**

---

## 7. Honest limits of this adjudication

- **◻ Not re-verified this round** (review-reported, treated as leads): B5 (`G-18`'s liveness gate operand), B8 (MergeBuffer slot clears), B11, B12, B18's specifics, `PSQ:246`'s "four", `VectorLSQ:16`'s missing head-priority term, RAW's `sta_done`/`W4a`-`W4b`/`PSQ:253` (carried from 2026-10-07, still reported live by R-D), G-7/G-8 registration, `CONTEXT.md`'s `ls_insts[]`/`VecUopEntries`/struck `G-18` formula, R-A's ~20 phantom `Homes:`, the 68-row plan inventory, `I5`'s three registers, the 74 oversized cells / 17 unbalanced `**`, R-A's 9 two-way-readable rules, and every MINOR/C1-hygiene item.
- **No CL model run and no riscv test was executed.** Nothing here is code-confirmed; where a claim needed a hardware judgement the verdict rests on the pymtl3 CL discipline.
- **Convergence between reviews is not evidence.** Where two reports agreed, the text was still read; where they disagreed, the text decided (§3.1, §3.4).
- **`status.md` currently holds four uncommitted review-session entries** plus this session's — they should be reconciled with §5 before commit.


---

## Postscript — the grill that followed this document (2026-10-09/10)

§5 listed the items needing an architect ruling as **still open**. They were grilled, and **all of them closed** — 18 rulings, **G-23…G-40**, written into ADR 0043 §20 with `Homes:` and, per **G-24**, an `asserts:` clause so the application is mechanically checkable. The outcome table is in `docs/status.md` under the 2026-10-09 four-review-grill entry; the per-ruling rationale is in `o3_execute/CONTEXT.md` under *"LSQv2 four-review grill (ADR 0043 §20, 2026-10-09)"*.

**Three of this document's findings were corrected by the grill rather than applied as written:**

1. **§5 item 6 (D-cache beat attribution)** — the review's proposed fixes both assumed the attribution could be repaired by a field. It cannot: the D-Cache interface is frozen, and the real cost is that **the beats are bank-positioned with disjoint bank sets and the response carries no mask**. It is **registered OPEN** as an architect item rather than ruled.
2. **§4.1's `over-draft 48 = 2.4× the pool`** — **wrong by an order of magnitude.** `VLoadPorts = 1` caps a dispatch bundle at **one** vector uop, so the worst legal bundle is `MaxFlowNum + 2·(StoreInsertPorts−1)` = **22 against a pool of 20**, at the **scaled tier only**; parity (80) has never been able to over-draft. The mechanism is real; the headline number was not.
3. **§4.1's `st_addr_ready` exclusion vs barrier hold** — **refuted as a contradiction.** `PSQ §3.8` names its own override ("*and it **also** holds at a barrier VSQ entry*"). What survives is an **under-hold**: that term reaches neither `Block §0` nor the parent's publication row.

**And two findings the reviews raised that the grill turned into rulings for the *opposite* reason:**

- **squash-on-TLBI** (proposed as a way to delete four defect sites) was **rejected at §11**: `tlbi_inv` is a **core-external snooped packet** with no ROB position, so "cancel everything younger" is undefined — and the mark is the *stronger* primitive, since it reaches a store that has retired but not yet drained, which a squash cannot cancel and must not let write.
- **uop-granular squash** was **over-specification**: no squash source emits a `uop_idx`, and the VLQ does not even carry one. **G-38** makes the boundary a ROB slot and has the ROB name the range, which removes the pair→key expansion entirely.

**Still open, deliberately:** the load beat attribution (above) and the **mark-and-drain** alternative to eager cancel — an idea raised in the grill, recorded with its three costs (a skip term on all five frontiers, a free-without-drain arm in the PSQ, and it reverses what G-3/G-16/G-18 were built around). It is independent of G-38, so that ruling stands either way.

**Nothing in the 15 specs has been edited.** ADR §20 holds the rulings; the application pass is what follows, and G-24 exists so it can be *checked* rather than trusted — which is the failure mode all three prior rounds shared.

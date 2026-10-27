# Main-agent findings — LSQv2 spec review (2026-10-06, post-grill)

Findings I confirmed myself, independently of the six family reviewers and the two
cross-cut reviewers. Each was verified by re-reading the working tree at HEAD.
IDs `MA-n`.

**Files read in full:** `LSQv2_Block_Spec.md` (§0–§2, §4–§8 read closely);
ADR 0043 (§1–§19); the `CONTEXT.md` LSQv2 sections; the plan-set; all 15 specs
grep-swept.

---

## MA-1 — the ORB-sizing rationale contradicts the ORB-sizing ruling (MEDIUM)

**The contradiction.** ADR 0043 **§2** ends its PSQ paragraph with:

> "ORB sizing is for the dispatch→STA window only (constant, **independent of
> `PSQSize`**)."

ADR 0043 **§17** (`g-2`) then rules:

> "`ORBSize = PSQSize/4` (16 at parity …)"

These cannot both hold. The §2 clause says the size does not depend on `PSQSize`;
§17 defines it as `PSQSize/4`. The two happen to agree at the parity point only
because `64/4 = 16` — which is why the numeric tables stayed consistent while the
*rationale* diverged. §17 further makes ORB **scale with VLEN** (32, 64 at VLEN
256/512, per Block §2.2's tier table), which is the direct opposite of "constant".

**Why it matters:** the stated purpose of the ORB is to absorb one uop's
over-reservation — up to `MaxFlowNum` cflows — plus slop. `MaxFlowNum = VLEN/8`
**does** scale (32, 64 at VLEN 256/512), so §17's rule is the correct one and §2's
clause is the stale one. Under the §2 reading the ORB stays 16 while the thing it
must absorb grows to 64 — i.e. at VLEN ≥ 256 the ORB can no longer serve the purpose
the same sentence gives it. (The `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` bound
itself survives either reading, since `PSQSize = 4·MaxFlowNum` alone already clears
it; the damage is to the ORB's *function*, not to that bound.) The clause is also
the one §17's own rationale contradicts, since §17 says the ORB must absorb
"one uop's over-reservation, ≤ `MaxFlowNum`".

**Propagated to two spec files:**
- `LSQv2_Block_Spec.md:166` — the §2.2 `ORBSize` cell contains **both halves**, so it
  self-contradicts: *"…size is a constant for the dispatch→STA window only,
  independent of `PSQSize` (ADR 0043 §2) … **Sized by ADR §17 (`[g-2]` closed):
  `ORBSize = PSQSize/4`**"*.
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:77` — *"ORB sizing is a dispatch→STA-window
  constant, independent of `PSQSize` (ADR 0043 §2; **value ruled: `ORBSize =
  PSQSize/4` — ADR §17 `g-2`**)"* — same self-contradiction, and this is the file
  Block §2.2 names as the ORB parameter's *spec home*.

**Recommended resolution:** in ADR §2, strike "constant, independent of `PSQSize`"
and replace with "proportional to `PSQSize` (§17 `g-2`)". Then delete the stale
rationale phrase at `Block:166` and `PSQ:77`, keeping the ruled formula. Note this
is a **class** the grill pass was meant to catch: an early ADR section whose prose
was not reconciled when a later section ruled the number.

---

## MA-2 — `CONTEXT.md` carries live text for mechanisms ADR §15 R4 deleted (HIGH)

`CONTEXT.md` is the declared vocabulary authority for shared names ("Terms recorded
in `docs/superpowers/o3_execute/CONTEXT.md`" — ADR 0043 header). Its LSQv2
gather/scatter section was **not** swept by the R4 deletion.

**(a) `CONTEXT.md:707–709` — a live, un-struck UnalignQueue entry.**

> **Scalar misaligned: in-line native, cross-line UnalignQueue (v1 paddr2
> superseded; refines the earlier keep-UQ note)**:
> … CROSSING a 64B line boundary = ONE entry + a second address parked in the
> UnalignQueue (XS shape): the entry carries the low-side line's bytes/address, the
> UQ entry the high-side PA, drain issues both sides in order. … **The UnalignQueue
> is the second-address home** … The UnalignQueue engages if and only if the access
> crosses a line.

ADR §15 R4 **deleted** the UnalignQueue and ruled a cross-line scalar store
**two ordinary cflows**, one per line. Nothing here marks the entry superseded —
and the same file's `_Avoid_:` line (709) still advises *against* the v1 shape
rather than against the deleted model. Every other R4 surface in the 15 specs
carries an explicit "DELETED — do not re-introduce" note; this one reads as
current. The finding is not that CONTEXT disagrees with a spec, but that the
**vocabulary authority** teaches an architecture the binding authority deleted.

**(b) `CONTEXT.md:797` — a live G-13 record for the deleted `xhold` model.**

> **G-13 cross-line high side = a pipeline half** (high-side Nack retries via
> `xhold` + the StoreUnit's own `translate_req`); the UnalignQueue holds only the
> post-success high-side PA.

ADR §15 R4's own text says G-13 is superseded: *"there is no `xhold` and no
high-side special case — do not re-introduce a cross-line 'pipeline half'."* This
record is the only G-13 summary in CONTEXT and it is live.

**(c) `CONTEXT.md:795–796` — G-11 and G-12 records not carrying their later
amendments.** G-11's record says the load uop-record frees at
`execute_vec_load` accept, without ADR §15 R5's scope note (the **VectorLSQ
`uops[]` record only**; the LoadUnit coalesce record keeps its lifetime). G-12's
record still says the ordering marks ride the Q-5′ table (correct) but does not
carry the §14 G-12 **AMENDMENT**'s re-ruled **owner** (the parent). Both are
record-layer staleness of the same class.

**(d) `CONTEXT.md:805` — `st_data_ready_vec` called "a phantom — it exists in no
spec".** It does appear, in 7 spec files, as a retirement tombstone. The intended
meaning ("no live use") is right; the wording is not. EDITORIAL.

**(e) `CONTEXT.md:596–597` — the dispatch reservation is still `numLsElem`, with no
forward note to `nsLsElem`/`psLsElem`,** while `CONTEXT.md:668–669` declares
`numLsElem` ambiguous-and-avoided. LOW: internally inconsistent with its own later
term record.

**Recommended resolution:** sweep CONTEXT.md's LSQv2 sections for every §15 R4
deletion (`UnalignQueue`, `uq`, `xhold`, the high-side pass, `paddr2`) and mark each
entry superseded in place; add the §15 R5 and §14 G-12-amendment deltas to the G-11
and G-12 records. Note `docs/status.md` already records this class of work as
pending ("CONTEXT ~8 stale rows", 2026-10-06 entry) — so the finding is that **the
pass that closed the grill list did not close it in CONTEXT**, not that nobody knew.

---

## MA-3 — `CONTEXT.md` has no record for the ADR §18–§19 vocabulary, and §19 sits under a "§16–§18" heading (MEDIUM)

The grill section is headed `### LSQv2 grill pass (ADR 0043 §16–§18, 2026-10-06) —
the terms the grill introduced` (`CONTEXT.md:801`), and §19's two entries
(`bc_free_sq_entries` at :819, `barrier_processed`'s setter at :823) were appended
under it — so §19's terms live under a heading that excludes §19.

Worse, three names ADR **§18** coins have **no CONTEXT record at all**:

| Term | ADR § | CONTEXT hits |
|---|---|---|
| `VEC_LFST_ENABLE` (the `slvpredctl` bit-9 enable) | §18 `g-9` | **0** |
| `slvpredctl` (the CSR, `0x5C2`) | §18 `g-9` | **0** |
| `W4a` (the new parent row) | §16 `g-16` | **0** |

`g-9` replaces an earlier "CSR name/address TBD" with a concrete CSR and bit — a
name the specs and StoreSetCL §5 now use — and it is absent from the vocabulary
authority. `W4a` is a new interface row in the set's wiring block and is likewise
absent (CONTEXT's own "W-row discipline" entry at :~815 makes the W-row the
verification unit, which sharpens the omission).

**Recommended resolution:** retitle the section `(ADR 0043 §16–§19)`, add the
`VEC_LFST_ENABLE`/`slvpredctl` and `W4a` records, and check the rest of §16–§19's
coined names against the list in the brief (§A3).

---

## MA-4 — the plan-set is stale about its own completion (MEDIUM)

`superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md:3`:

> **Status: COMPLETE.** Grill done (Q1–Q40, 2026-10-04); ADR 0043 §12 R1–R4 + §13
> R5/R6 + §14 G-1…G-13 carry every ruling; … The closure reviews' open `[g-*]` items
> **are the next-grill agenda.**

The grill it describes as pending is **done** — ADR §16/§17 ruled all 36 items,
§18/§19 ruled the last five, and both the ADR and `docs/status.md` state "ZERO OPEN
FLAGS". The plan-set:
- names §14 as the highest authority, omitting §15–§19 entirely — `grep '§15\|§16\|
  §17\|§18\|§19\|wave-2'` in the file returns **0 hits**;
- has **no revision-history entry** for `62797e0b89` (the wave-2 pass, ~92 findings
  + 12 amendments) or the grill passes — §8 stops at **S3** (2026-10-04);
- still frames the closure reviews' flags as "the next-grill agenda" when they were
  that grill's input and are now closed.

**Why it matters:** the plan-set is one of the two documents the review brief names
as binding input ("§1/§5/§6 still bind"), and it is the natural place for the next
worker to look for the current state. It currently points them at a finished gate
and an authority list two generations old. It is *docs-layer* staleness only — it
does not contradict a spec mechanism.

**One thing I verified as NOT a defect:** the plan-set §5 Gate-1 row
`D-1 (HARD)` recommends **D-1=A** (one ROB entry per uop) while ADR §8 ruled
**D-1=B**. That looks like a live contradiction but is not: D-1 was the *grill
question*, the plan-set is its *agenda*, and ADR §8 records the ruling — the ADR
wins by the authority order the plan-set itself states. I flag it only because a
reader scanning §5 could take the recommendation as current.

**Recommended resolution:** update the Status line to name §15–§19 and the closed
grill; add the missing revision entries (S4 wave-2, S5 grill); mark the D-1 row as
superseded-by-ruling.

---

## MA-5 — `MergeBuffer` presents five ruled items as "the OPEN …" (LOW; overlaps the cross-cut reviewer)

`LSQv2_MergeBuffer_SubBlock_Spec.md:209–213` lists five rows whose first cell begins
**"the OPEN Q40 re-write-vs-skip pin"**, **"the OPEN whole-chunk × first-fault
flag"**, **"the OPEN `seqnum` producer"**, **"the OPEN multi-uop `vl_new`
question"**, **"the OPEN 'wrong-value / reasoning resume' note"** — and whose second
cell rules each (`g-V6` … `g-V10`, all RULED by ADR §16). §8's header
(`:214`) still reads `## 8. Open Items (flagged — ADR-silent; for the architect)`.

The framing is "here is the flag, here is its ruling", so the *content* is right;
but the words "the OPEN …" and the "ADR-silent" section header are now false for
these five, and this is the file the review brief warns is where a stale-open label
misleads. Compare `Block:519`'s and `VSQ:277–278`'s treatment, which use explicit
`~~[g-N]~~ — CLOSED (ADR §16 …)` strikes.

**Recommended resolution:** restate the five first cells as "~~the … pin~~" (struck)
or as "the (formerly open) … pin", and add a one-line note to §8's header that the
`g-V*` items are closed by ADR §16 with the rulings in the table above.

---

## MA-6 — Block §0 says ORB entries "never translate"; Block §6.6 and the parent's `W4a` say they do (MEDIUM)

`LSQv2_Block_Spec.md:50` (the §0 ORB term row) ends:

> "ORB entries never forward and never translate."

But the entry-driven re-translation ADR §11 mandates is fired **by the entry**, and
`LSQv2_Block_Spec.md:536` (the TLBI rule) says stale marks live on "store cflows in
their **PSQ/ORB** entries (every translated thing is housed)", and the parent's
`W4a` row (`LSQv2_LSQParentCL_SubBlock_Spec.md:79`) is *"the entry-driven
`translate_req` fired by a stale/Nacked **PSQ or ORB entry** (PSQ §3.9 — ADR §11's
entry-driven retry)"*. PSQ §3.6/§3.9 states the same. So an ORB entry **is** the
origin of a re-translation.

This is the same class as the ADR §2/§17 contradiction (MA-1): two statements
written in different waves that cannot both hold. The intended distinction is
plainly *"the ORB never originates a **first** translation (a cflow is translated
before it can be evicted into the ORB); it may drive a **re**-translation"* — the
spec does not state that, so a reader taking §0 literally would implement an ORB
with no `translate_req` path and break ADR §11's TLBI/Nack recovery.

**Recommended resolution:** reword the §0 row to "ORB entries never forward and
never originate a first translation (they are post-translation); a stale/Nacked ORB
entry drives its own re-translation (§6.6, parent `W4a`)."

---

## MA-7 — three self-refuting literal `grep = 0` claims (LOW; correctness of the record layer)

The set uses `grep <term> = 0` as its evidence idiom for a deletion. Three such
claims are literally false at HEAD:

- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:218`: *"The PSQ holds **no `rob_idx`**
  (**0 occurrences in this file**…)"* — `rob_idx` occurs 9× in that file, five of
  them inside the claim itself (`grep -c rob_idx` = 9).
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:44`: *"`grep psLsElem` in the VSQ = 0
  after this pass"* — 10 occurrences in the VSQ (all negations).
- `LSQv2_StoreUnit_SubBlock_Spec.md:248`: *"`grep` for either name in this file = 0"*
  (`sc_released`/`non_spec_release`) — 3 + 3 occurrences (all negations).

In every case the **intended** claim is true and weaker ("no such *field*", "no live
*normative use*"). This matters more than usual in this set because `343ccf84b6`
retired five claims from a prior record that had overstated, and because these
claims are what a future pass would trust instead of re-grepping.

**Recommended resolution:** reword to "zero live normative uses / no such field in
§2" and move the literal token-count assertions to the test obligations, where a
`grep` is actually the right instrument.

---

## MA-8 — SYSTEMIC: the specs' own §8 open-flag registers still list flags ADR §17/§19 closed (MEDIUM, but the headline for "is the set consistent")

ADR 0043's Status line says "**ZERO OPEN FLAGS**", and `docs/status.md` repeats it.
**That is true of the ADR and of the review-side gap register — it is NOT true of the
spec files' own §8 "Open Items" registers.** Three files still present a closed flag
as open, and in two cases the stale row sits in the same file as the text that
states the ruled answer:

| File:line | Text | Ruled by |
|---|---|---|
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:269` | `**[g-10 — STILL OPEN; the parent's]** … §1.1 carries a set_barrier_processed callee with the producer marked TBD` | ADR §19 `g-10` — producer = the parent's rob-keyed ROB-head walk; the **same file's** §1.1 (`:39`) and §3.6 #1 (`:168`) state it as RULED |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:279` | `**[g-7 — STILL OPEN; the parent's]** What the backward bus's bc_free_sq_entries publishes under credit metering` | ADR §19 `g-7` — `min(VSQ-free, floor(free_credits/2))` |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:271` | `**[g-14 — STILL OPEN; a register-side confirmation, not a mechanism]**` | ADR §17 register integrity — settled; the **other two** files (PSQ:318, StoreUnit:296) both read "CLOSED (all three files agree)" |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:317` | `**[g-7 — still OPEN; the parent spec's]** … the published backward-bus quantity is **not ruled**` | ADR §19 `g-7`; the **same file's** §1.2 (`:54`) states the ruled value |
| `LSQv2_MergeBuffer_SubBlock_Spec.md:216` + `:209–213` | §8 header `## 8. Open Items (flagged — ADR-silent; for the architect)`; five rows labelled `**[g-V6] — the OPEN …**` … `**[g-V10] — the OPEN …**` | ADR §16 — all five RULED (`g-V6`…`g-V10`), each stated in the row's own second cell |

**Why this is the headline finding for the "is the updated spec consistent and
self-contained?" question.** The ADR is closed and the *mechanism* text lands
correctly; but the artefact a reader actually consults — the spec — says otherwise
in its own register. The failure mode is concrete: an implementer skimming VSQ §8
sees "`[g-10]` STILL OPEN … producer marked TBD" and does not build the setter that
§3.6 #1 and ADR §19 both specify. This is also the **same class** the previous panel
found and the grill pass was meant to close ("the register layer overstates") — it
was closed in `reviews/audit_2026-10-04-gate2-consolidated.md` (which does carry a
"Closed as SIZING rulings (ADR §17)" section) but **not in the specs' §8 tables**.

**Recommended resolution:** sweep every `§8 Open Items` table in the 15 specs
against ADR §16–§19 and tombstone each closed id in place (`~~[g-N]~~ — CLOSED (ADR
§17/§19)`, pointing at the ruling's home section). This is mechanical and small;
it is a completeness pass, not a design change. The Block and VSQ files already use
the correct `~~[g-N]~~ — CLOSED` form elsewhere, so the form is established.
(Overlaps the store reviewer's `STG-5`/`STG-6`/`STG-9` — reported there per-file and
here systemically.)

---

## MA-9 — the ADR Status line's fixlog count is stale (LOW), and its "ZERO OPEN FLAGS" is narrower than it reads (see MA-8)

`ADR 0043` Status line: *"See the **10** `docs/reviews/fixlog_2026-10-06-grill-*.md`."*
There are **11** such files — `fixlog_2026-10-06-grill-final-two.md` (the §19 pass)
was added without updating the count.

**One candidate I checked and am NOT reporting** (recording it so the panel does not
chase it): the same line calls the ADR *"the complete LSQv2 ruling record, **8
sections**"*. That is **correct** — the phrase is followed by an enumeration of
exactly eight groups (`Q1–Q40` §1–§11 · `R1–R4` §12 · `R5/R6` §13 · `G-1…G-13`
§14 · `R1–R5` §15 · `[g-*]` §16–§17 · §18 · §19), not a claim that the document has
eight `### N.` headings (it has 19). Wording is confusing but accurate.

---

## MA-10 — "ZERO OPEN FLAGS" is overstated: `[g-P1]` was never harvested or ruled (MEDIUM, record layer)

ADR 0043's Status line and `docs/status.md` both assert **"ZERO OPEN FLAGS"** and
"the grill list is fully closed". That claim is about the **36 harvested** `[g-*]`
items plus §18/§19's five. It is **not** true of the spec set's full flag register.

`LSQv2_LQSupport_SubBlock_Spec.md:158` still carries a live, untombstoned flag:

> "[g-P1 (ORB linked-list primitive boundary): the ORB's linked-list age-order
> insertion mechanics — FreeList-adjacent primitive here vs. fully internal to the
> PSQ spec."

`g-P1` appears **nowhere in ADR 0043** (`grep g-P1` across all of §1–§19 = 0 hits).
It is not among the 36 grilled items, not in §16/§17's batch lists, and not in
§18/§19. So it was **never harvested** into the grill and **never ruled**.

**It is a known-open gap, not an undiscovered defect** — `g-P1` *is* on the
consolidated register (`reviews/audit_2026-10-04-gate2-consolidated.md:51`, family
P, "the exact primitive split"), and the brief's rule says a registered ADR-silent
item is an acceptable gap. The subject is also low-impact: it is an
implementation-*factoring* question (which spec owns the ORB's linked-list
insertion primitive), not a correctness mechanism — PSQ §3.6 states the policy it
needs (`PSQ:181`), so an implementer can proceed.

**What is wrong is the claim, not the gap.** §17's "register integrity" bullet
records that the register was reconciled (3 double-booked ids split, absent `g-8`
tombstoned, 6 register-vs-spec disagreements recorded) — but it did **not** catch
that `g-P1` is on the register and absent from the grill. A reader of ADR §17 or
`status.md` is told there is nothing open, and the one file that says otherwise is a
sub-spec's §8.

**Recommended resolution:** either (a) harvest `g-P1` into a short ADR ruling (the
PSQ owns the linked-list primitive; LQSupport supplies only the free-list) — the
spec's own text at `PSQ:181` already implies the answer; or (b) restate the claims
as "zero open flags **among the 36 harvested items**" and list `g-P1` as the known
residual. Either is one line; the current state is a claim stronger than its
evidence, which is the exact failure mode this project's review history is most
sensitive to.

---

## MA-11 — **BLOCKER**: Block §0's `is_before` definition has its operands swapped, inverting every ordering gate in the set (found by the Block reviewer; independently verified here)

`LSQv2_Block_Spec.md:57` (§0's ordering-predicate row) is the set's self-declared
**ONLY** definition of the primitive that ~114 sites use (~21 `is_before`, ~37
`is_not_before`, plus `is_after`). It states:

> "`is_before(a, b)` ≡ `0 < ((a − b) mod 2·N) < N` — **`a` is strictly older than
> `b`**"

and justifies the form by citing ADR 0042: *"the same form ADR 0042 §'HW shape'
states as `0 < ((a − b) mod 2·N) < N`"*.

**The cited form has the operands the other way round.** ADR 0042:82 reads
`0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize`, and ADR 0042's own case
analysis fixes the meaning unambiguously (`0042:84–85`):

> "The bit's set condition is '**every store `S` with `sq_alloc < sq_snap(L)`** is
> translated'" … "a bit-SET load is necessarily **OLDER** than any store that scans
> later"

i.e. ADR 0042's expression `0 < ((b − a) mod 2N) < N` denotes "`a` is older than
`b`". Block:57 transcribes it as `(a − b)` while keeping the same prose.

**Verified numerically.** With `N = 8` (mod 16), `a = 3` (older), `b = 5` (younger):
`0 < ((3 − 5) mod 16) = 14 < 8` is **FALSE**, so Block:57's form says "3 is not
older than 5" — the opposite of the row's own prose. The correct expression for that
prose is `0 < ((b − a) mod 2N) < N` = `0 < ((5 − 3) mod 16) = 2 < 8` = **TRUE**.

**Blast radius.** The consequence is directional and uniform: every gate written as
`is_not_before(frontier, sq_snap)` resolves to the wrong half of the ring, so a load
would release / a store would retire **one half-range early**. (All uses are wrong in
the *same* direction, so a same-form comparison is at least self-consistent — which
is why this survived ten review waves and a numerical test obligation
`test_frontier_monotone.py` that was accepted but never authored.) The sub-specs
correctly *cite* this row rather than redefining it (§0's exclusivity claim), so this
single line is the only place to fix — and the same fix must confirm ADR 0042's own
expression is the intended one, since Block cites it as the source.

**Recommended resolution:** swap the operands in Block:57 to
`0 < ((b − a) mod 2·N) < N`, or keep `(a − b)` and restate the prose as "`b` is
strictly older than `a`" — but the first is right, because the row's *use* sites all
read `is_before(x, y)` to mean "x older than y". Add the two-site numerical golden
case (the `N=8, a=3, b=5` above) to `test_frontier_monotone.py` as the pin.

**Why this is the headline:** it is the review's one BLOCKER, it is in the
*newly-written* vocabulary row (added by the pass under review), and it is an
ADRs-cite-the-same-line disagreement — the same defect class the pass's own Status
line says it was hunting.

---

## MA-12 — stale frontier **counts** survive in two files (LOW)

Found by the Block reviewer (BLK-17) and the parent/support reviewer (PST-7); both
verified here. The VSQ-id frontiers went three → four (ADR §14 G-3) → five (ADR §16
`g-L11`), and the count-word sweep missed two remainder sites:

- `LSQv2_Block_Spec.md:49` (§0, the R1-amended row) — the walk reads a published
  prefix pointer "exactly as the other **three** frontiers are consumed", the
  pre-`g-L11` remainder, contradicting `:48`'s "five" in the same table.
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:52` (§1.2's frontier-facts row) — the
  parent "publishes the **four** VSQ-id prefix pointers (`st_addr_ready`, `drain`,
  `visibility`, `retire_ready`)", and unlike the `:203` paragraph this one **never
  names `data_ready`**, so it is a genuine stale remainder rather than a
  self-correcting "four-of-five" enumeration.

**Contrast — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:203` is NOT a defect** (see
"Recorded clean"): it says "four" but explicitly adds "A fifth sibling, ADR §16
`g-L11`'s `data_ready`" in the same paragraph. The sweep must distinguish these two
shapes rather than grep the numeral.

**Recommended resolution:** "the other **four**" at Block:49; add `data_ready` (or
re-word) at PSQ:52.

---

## MA-13 — a stale scalar-credit figure survives, i.e. one of the ADR Status line's four "fixed" defects was **half-fixed** (MEDIUM; found by the parent reviewer as PAR-112, verified here)

ADR 0043's Status line says (fourth claimed fix): *"A fourth unflagged error was
fixed at §19's writing: the parent's admission text still said scalar `nsLsElem = 1`
after §15 R4 doubled it to 2."*

The **named** site was fixed — `LSQv2_LSQParentCL_SubBlock_Spec.md:109` (§3.1 #1) now
reads *"A scalar store takes **2 PSQCredits at the admission edge — `nsLsElem = 2`**
… The former '1 PSQCredit / `nsLsElem = 1`' text predated R4"*. But a **sibling
sentence in the same file was missed**:

> `LSQv2_LSQParentCL_SubBlock_Spec.md:175` (§3.6, the NSQ rule): *"Scalar stores that
> fail the **1-credit** reservation stall their (scalar, separate) IQ's dispatch
> path instead"*

`grep '1-credit\|1 credit\|one credit'` returns exactly this one hit set-wide, so it
is the sole residue — but it is a **credit quantity in the file that drives the
credit reservation**, and it is wrong by 2× in the direction that matters (it
under-reserves). It is the same **half-applied** pattern the Status line confesses
for RAW's `vsq_id` re-key and for the parent's `W6a` `rar_reg` member — applied at
the named site, not swept across the file.

**Recommended resolution:** change to "the 2-credit reservation" (`nsLsElem = 2`), or
to "the scalar credit reservation" to avoid restating the number. Then re-run the
`nsLsElem = 1` sweep across all 15 files (I did: this is the only live hit).

---

## MA-14 — ADR §13 R5 still carries the phrasing §14 G-6 superseded, in the ADR itself (MEDIUM; found by the VLQ/LRQ reviewer as LV-9, verified here)

**The ADR's own text was not updated by the ruling that rewrote it.** ADR 0043
**§13 R5** (`:128`) still reads:

> "On a violation the RAW nuke squashes the load (and younger); **the load replays
> from its LRQ entry's stored VA**."

ADR 0043 **§14 G-6** rules the opposite and says so explicitly:

> "a nuke is **squash + refetch, unconditionally** … the nuked load re-executes as a
> **fresh dynamic instance** with a fresh generation-time LRQ entry. The 'replays
> from its LRQ entry's stored VA' phrasing applies ONLY to **live-entry LRQ replays**.
> **Reword ADR §13 R5 + LoadUnit §3.4/§3.5**."

The instruction was applied to **LoadUnit** (`LoadUnit:225` now says "a nuke never
takes this path") and to the spec set, but **not to the ADR's own §13 R5 sentence** —
so the binding authority contains a live sentence that its own later section
superseded, with the correction instruction written three sections below it in the
same file. A reader who follows "the highest-numbered non-superseded ADR" to §13
gets the struck rule; §14 G-6 is 34 lines later.

**Recommended resolution:** apply G-6's own instruction to §13 R5 — reword :128 to
"the nuked load re-fetches as a fresh dynamic instance; only a live-entry (cause-driven)
replay re-executes from the entry's stored VA." This is a strictly intra-ADR edit and
is the class this review found repeatedly: an amend-the-other-file instruction that
reached the other file and not the one that issued it.

---

## Recorded clean (so the panel does not redo it)

- **The four defects ADR 0043's Status line claims fixed are fixed.** (a) the
  parent's `W6a` row carries no `rar_reg` member (it states the payload omits it:
  "no `rar_reg`: DELETED by ADR §17 `g-L13`"); (b) `W6a`/`W6b` both exist, so the
  "citation to a nonexistent `W6` row" class is closed for the parent's table;
  (c) `rar_reg` survives only as an explicit DELETED tombstone in RAR/LRQ/parent/VSQ;
  (d) scalar `nsLsElem = 2` is stated at every site that states it (Block §0/§2.6/
  §6.4, VSQ §0/§8, PSQ §0/§8).
- **All 15 specs kept their §0–§9 heading structure** across the three large edits
  (Block 10 top-level §0–§9; each sub-spec 9).
- **All 15 specs are LF-only** (CRLF = 0, bare CR = 0) — verified by byte count.
- **I7 (v1-delta) is satisfied set-wide:** every sub-spec's §7 names v1 mechanisms
  (2–12 v1/ADR/supersession references per file).
- **The `[g-*]` register is clean:** the 36 grill items + the last five are all
  tombstoned; no `[g-*]` is stated as open without a ruling attached.
- **The plan-set's Gate 1/2 decisions are in force or properly superseded:**
  `D-2` (`virtual_pos`/`phys_start_of`) → `dest_vec_reg`; `A-12`/`HD-3`
  (`fence_store`) → deleted with the dual-class encoding; `B-4` (`old_vd_write`) →
  `vec_exec_context` (parent-fired); `B-11` sizing; `B-16` mode-selection doctrine.
  `st_data_ready_ptr`/`st_data_ready_vec` appear only as dead names in
  supersession notes with an explicit "do not confuse" guard.
- **`docs/status.md` IS current:** it records the grill completion, the
  "ZERO OPEN FLAGS" state, and (honestly) lists the record-layer work as still
  pending — including "CONTEXT ~8 stale rows", which MA-2 independently confirms.
- **The adjacent ADRs' supersession direction is correct:**
  - **ADR 0041** (fence/aq/rl via an SQ barrier placeholder) carries an explicit
    *"Superseded (partial) by ADR 0043 §10"* note scoping the supersession to the
    **pure-placeholder** shape ("a VSQ entry only — no PSQ slot, no free-list
    credit, never NSQ/ORB"), and correctly leaves rl-stores/aq-AMOs as real PSQ
    entries. Direction and scope both right.
  - **ADR 0042** (seqnum age-key removal) carries an *"Extended by ADR 0043
    §3/§10"* note — correctly framed as an *extension* (same "position as age key"
    principle, moved to the VSQ-id space), not a supersession. And it **does**
    state the wrap-aware form ADR 0043 §0 cites: `0042:82` gives
    `0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize`, and `0042:119`
    already flags the ambiguous `|d_sq| == SQSize` boundary — so ADR 0043 §14's
    R4 AMENDMENT refines a boundary ADR 0042 had named, it does not contradict it.
- **One cross-cut candidate dismissed as a false positive:**
  `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:203` says "The **four** ordering
  frontiers …" but enumerates `data_ready` as an explicit fifth sibling in the same
  paragraph. Self-consistent — **not** a stale count.
- **A second false positive dismissed:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md:133`
  (`C_SMF`'s Condition cell) reads "the blocking store **promoted into the real PSQ
  or drained**" — a cross-cut reviewer flagged this as a live use of the ADR §14 G-8
  -deleted `promoted(block_ref)` predicate. It is **not**: G-8 deleted `promoted()`
  as a *signal/term*, while the row's *Wake* cell correctly implements the rule as
  "two published frontiers and **no third event**" (`is_not_before(drain, block_ref)
  ∨ is_not_before(visibility_frontier, block_ref)`). Prose "promote-or-drain" is
  ADR §4's own wording; the mechanism is right.
- **A third false positive dismissed:** the ADR Status line's "the complete LSQv2
  ruling record, 8 sections" is accurate (8 enumerated *groups*, not 8 headings).
  See MA-9.
- **A fourth false positive dismissed:** the parent reviewer's `PAR-107` claims
  `LSQv2_LSQParentCL_SubBlock_Spec.md:109` (§3.1 #1) "omits the NSQ disjunct and so
  contradicts §3.1 #2". It does omit it — **correctly**: ADR 0043 §6 and Block §0's
  NSQ row rule the NSQ **vector-only** ("Scalar stores stall their separate scalar IQ
  instead"), which is exactly what §3.1 #1 says. §3.1 #2's `∨ NSQ-slot-free` is the
  *vector* branch. No contradiction.

## The parent/support family (reviewer died after its findings table)

The parent reviewer died while writing its verdict, but its **findings table is
complete** (`05a_parent_cl.md`, `PAR-100`…`PAR-115`; the file is marked incomplete
because its verdict/coverage sections are missing). I verified its two load-bearing
claims: **PAR-112 is real** (now MA-13) and **PAR-107 is a false positive** (above).
The rest are consistent with this report's systemic findings — `PAR-103`/`PAR-104`/
`PAR-104b` are more **stale-open `g-7`/`g-10` sites** and more **false `grep = 0`
self-claims** (`PAR-109`, `PAR-110`), i.e. they strengthen MA-8 and MA-7 rather than
adding independent defects. `PAR-105` (`data_ready_frontier` is the only one of the
five publication rows without an "Advances on … monotone" clause) and `PAR-106`
(W4b missing from the §8 census) are genuine self-containment nits in the parent's
own tables.

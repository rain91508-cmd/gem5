# Main-agent pre-findings (found during reconnaissance / triage)

Findings I verified myself while agents run. Agents may independently report the
same — dedupe at synthesis; a finding confirmed by two readers is stronger.

---

## MA-1 — S1 — `is_frag1` line index: PSQ still carries the pre-M5 "store side never sets it" reading

**Ruling.** ADR 0043 §20 **M5** (_"a cross-line scalar store's two translations cannot
be told apart"_): the dead store-side `is_frag1` bit is **reused as the line index**
(`0` = low line, `1` = high line), `idx` unchanged, because a cross-line scalar store's
two cflows share **one `idx`** (the VSQ id) and `translate_result` **echoes no vaddr**.
The bit is stated to be **the only discriminator**. M5's declared homes:
"StoreUnit §3.1 #3/§3.6 #2, Block §2.1 `g-frag1` row/§2.3".

**Applied at the named homes.**
- `LSQv2_StoreUnit_SubBlock_Spec.md:66` (§1.2) and `:116` (§3.1 #3): correct — the bit is
  the cross-line LINE INDEX, "`idx` stays the VSQ id … so the bit is the *only* discriminator".
- `LSQv2_Block_Spec.md` §2.1: correct — "the STORE side's bit is the cross-line LINE INDEX".

**NOT applied at the referencing sites — the PSQ.** The PSQ both **produces** the
cross-line store's translate requests (the STA pass) and **re-produces** them on the
entry-driven re-translation path. Four live sites still state the pre-M5 reading:

| Site | Live text |
|---|---|
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:29` | "the store drain always presents `is_frag1 = 0`, ADR §15 R4" |
| `:61` | drain: "**The request's `is_frag1` field is hard-wired 0 on this structure's drain** (ADR §15 R4: `is_frag1` is **LOAD-ONLY**; the store side has no fragment concept)" |
| `:184` | drain issue: "`dcache_store_pa_req(… idx, is_frag1=0)`" |
| `:237` | **§1.3's entry-driven re-translation output**: "`(tag = ADR 0022 `is_sq=1`/`is_frag1=0` — the store side never sets `is_frag1`, ADR §15 R4; …)`" |
| `:266` | "**`is_frag1` is LOAD-ONLY** (Block §2.1); every store drain request and every store `translate_req` presents `is_frag1 = 0`" |
| `:313` | §8 register row for ADR §15 R4, unqualified: "`is_frag1` is load-only" |

**Why this is S1, not S3.** The PSQ's §1.3 entry-driven re-translation output is the
producer for exactly the path G-1/§3.9 added (a Nacked/TLBI-staled store cflow
re-translating). Under M5 the two requests of a cross-line store are distinguishable
**only** by this bit — `idx` is identical, and `translate_result` echoes no vaddr. If the
PSQ hard-wires the bit to 0, both lines' requests present the **same tag**, so the two
`translate_result`s are indistinguishable at the PSQ and the response cannot be routed to
its line. That is **precisely the defect M5 was written to close**, reintroduced on the
re-translation path.

**This is the ADR's own documented failure mode, one degree worse.** §20's closing note
says a cross-file ruling "propagates to the files that name it and stops there — and the
referencing site is frequently the **producer**". Here it stopped at the two files M5
**named**, and the PSQ — a producer **not named** in M5's home list — was not swept. So
M5's home list is itself **incomplete**: it must gain PSQ §1.2/§1.3/§3.5/§8.

**Suggested fix.** Either (a) amend M5's home list to add the PSQ and change `:29/:61/:184/:237/:266/:313`
to the line-index reading (store drain presents the bit of the line being drained; the
§1.3 re-issue output carries the entry's line index), or (b) if the store **drain** is
genuinely meant to keep `0` (the drain rides the entry's own PA, so the drain beat does
not need the discriminator), then **only** the `translate_req` sites (`:237`) must change
and the text must say explicitly why the drain's bit stays 0 while the re-issue's does not.
As written the file cannot distinguish the two cases and the §8 row asserts the wrong rule.

---

## MA-2 — S1/S2 — `DTLBPorts`: ADR §15 R3 ruled 7; `DTLBProbeCL_SubBlock_Spec.md` still says 5

**Ruling.** ADR 0043 §15 **R3**: Block §2.2 declared 5 with bound
`LoadPorts + storeAddrPorts` (=5) while the declared requesters are
`LoadPorts`(3) + `storeAddrPorts`(2) + `VStoreAddrPorts`(1) + the entry-driven
re-translation(1) = **7**. **RULED: `DTLBPorts = 7`.** Homes: "Block §2.2/§2.6".

**State.** The LSQv2 set carries 7 in 79 occurrences (`Block §2.2/§2.3` etc.).
**`docs/block_spec_cl/DTLBProbeCL_SubBlock_Spec.md:17` and `:108` still state the
superseded bound**: "(`DTLBPorts` is a TRUE service width, upper bound = 5 =
`LoadPorts + storeAddrPorts`)". The same file's §1.1 also still declares
`translate_req(… is_load: bool …)` — see MA-3.

**Consequence.** Two documents in the same folder state different service widths for the
same shared DTLB. An implementer of the DTLB/DTLBProbeCL builds 5 ports; the LSQ expects 7
requesters. At minimum this is a **stale external artifact** (S2); it is S1 if the DTLB
port count is read from this file.

**Note on scope.** `DTLBProbeCL_SubBlock_Spec.md` looks **v1-era**: it cites a
**deleted** parent spec (`LSQ_Block_Spec.md:3`), has a "## 5. Simplifications (TODO)"
section, no `§0–§9` skeleton, and `DTLBPorts=1` / `DTLBPorts=5` legacy text. So it may be
a "no longer authoritative" artifact — **but no LSQv2 spec says so, and four LSQv2 specs
cite "the DTLBProbeCL E2 addendum" as the owner of live obligations.** If it is dead, the
set must say so and the addendum must exist; as delivered, neither holds.

---

## MA-3 — S1 — the "DTLBProbeCL E2 addendum" (the owner of C-10, `g-P4`, E2/E3) does not exist

**Ruling.** ADR 0043 assigns live obligations **outward**:
- **§10 C-10** — `translate_req`'s `is_load` becomes a **3-valued command** (`ld`/`st`/`atom_w`)
  "so store-only pages fault with the store class"; **"owned by the DTLBProbeCL E2 addendum"**.
- **§17 `g-P4`** — "the walk-drain signal's **name** is the **DTLBProbeCL E2 addendum's**".
- The plan-set (`2026-10-03-…-refinement.md`, X-9) **gates the whole translate-path pass** on
  it ("after the DTLBProbeCL E2 addendum (M13) is written").

**State.** ~22 files reference "E2 addendum". **No such artifact exists on disk** —
`DTLBProbeCL_SubBlock_Spec.md` (mtime 2026-09-30, pre-LSQv2) returns **0** hits for
`atom_w`, `memoryType`, `epoch`, `LSQv2`, and still declares a bool `is_load`. The LSQv2
specs acknowledge it as "a separately-flagged, **not-yet-authored** artifact … a
**documentation** debt" (`LSQv2_TestbenchInjection_Spec.md:175`, `LSQv2_LoadUnit_…:18`).
Prior reviews recorded it too (`review_2026-10-06-lsqv2-spec-set-closure.md:362` PLN-06;
`_lsqv2_comprehensive_2026-10-07/A0`, and a same-day comprehensive review calls it item #3
"**external artifact not authored; blocks Batch MEM (M13)**").

**Consequence.** C-10's 3-valued command class has **no normative home**: the LSQv2 side
(`LoadUnit:69/123/201`, `StoreUnit:66`, `PSQ:237`) consumes/emits `cmd ∈ {ld, st, atom_w}`,
and the only file that could declare the producer (`DTLBProbeCL_SubBlock_Spec.md`) still
declares `is_load: bool`. An implementer of the DTLB has no `cmd` to receive. The obligation
is **known and registered**, but it is still an unowned live gap in the delivered set —
and it sits **outside the 15 files**, which is why in-set reviews do not see it.

**Judgement.** This is a **scope finding for the report**, not a new discovery: it is the
clearest instance of the set's structural problem — obligations routed to an artifact that
was never authored, in a review process whose gates only read the 15 files.

---

## MA-4 (weak, needs agent confirmation) — `g-16`'s own statement is still the pre-§20 W4a/W4b text

`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:61` cites, for the §1.3 re-issue output:
"**The re-issue rides the parent's NEW W-row `W4a`** (ADR §16 `g-16` …)" — correct — but
`LSQv2_StoreUnit_SubBlock_Spec.md:9` still carries ADR §17's **struck** sentence:
"the PSQ's two RAW-fire port owners are `g-16`'s — `W4a` again". §20 explicitly **struck**
that sentence ("§17's 'the PSQ's two RAW-fire port owners are `g-16`'s' is struck").
So StoreUnit's §9 ADR-carried banner preserves a struck claim. Severity depends on whether
the live §1.2/§3.2 bodies carry the corrected W4b attribution — **A3b/A7a to confirm.**

---

## MA-5 — S1 (BLOCKER) — a VSQ-only placeholder never leaves `retire_ready`; the ROB head wedges at the first FENCE

**Verified independently by the main agent** (the concurrent `review_2026-10-08-…` reports the same
as its B-1; I re-read the text myself and it holds).

**The rule.** ADR §20 **M1** rules that both retire-gate facts gain an explicit **`sta_done`**
conjunct: "the PSQ sets `sta_done` on the VSQ entry **at the `write_addr` edge** … and both facts
read **false** until it is set." A **pre-STA** entry is **live and HOLDS**; a drained entry LEAVES.

**The mechanism that does NOT hold.** A **VSQ-only placeholder** (FENCE, aq-load anchor — ADR §10)
takes "no PSQ slot, no credit" and **never calls `write_addr`** (`StoreUnit:117`). So `sta_done` is
**permanently false** for it.

- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:230` — `retire_ready` = "the oldest VSQ entry that is
  **live** … and **not yet (`sta_done` ∧ all cflows PSQ-resident ∧ its RAW check complete)**".
  For a placeholder every conjunct is true, so "not yet (…)" is **false** ⇒ the placeholder is
  **always** in the candidate set ⇒ it is the frontier, forever.
- `LSQv2_Block_Spec.md:80` (I17) confirms the walk reads that pointer; the VSQ's retire walk
  ANDs its own `executed` conjunct but the **pointer itself** never advances past the placeholder.
- The **decisive asymmetry, inside one file**: `PSQ:228` defines `st_addr_ready` as "the oldest VSQ
  entry **`(with store bytes)`** not yet fully address-visible", adding an explicit barrier clause;
  **`PSQ:230`'s `retire_ready` — two bullets later — has neither.** `Block:49`'s `data_ready` uses
  the "(with store bytes)" qualifier too. The consumer (`VSQ:16/132/108/127`) states the intended
  behaviour ("conjuncts 2 and 3 are **vacuously true** for it; its retire gate is exactly
  `barrier_processed`"); the three files that **own the fold** do not.

**Why §20 M3 does NOT cover it.** M3 fixed the **FREE/DEALLOC** frontier's wedge (the `vsq_free`
never returning). `retire_ready` is the **fourth frontier**, and M3's own §10 companion list never
re-touched it. So M3's liveness fix is **partial**: 128 FENCEs still wedge the **retire** walk.

**Consequence.** Every store **after** the first FENCE becomes unretirable (the walk stops at the
blocking pointer) ⇒ the ROB head wedges ⇒ deadlock. **S1 / blocker.**

**Fix.** Add `(with store bytes)` — or an explicit placeholder carve-out — to `retire_ready` at
**`PSQ §3.8`, `Block §0 I17`, `Parent §3.4`**. Do **not** fix it by making `set_barrier_processed`
set `sta_done` (the PSQ owns that edge, no port exists, and it would falsely record a placeholder as
"STA ran" for `st_addr_ready`/`data_ready`).

---

## MA-6 — S1 (BLOCKER) — a mid-allocation cancel strands `psLsElem − k` credits

**Verified independently by the main agent.**

**The rules in tension (all live):**
- **§20 M6(a)** — the credit release `nsLsElem − psLsElem` fires **once, at the call that begins the
  uop's allocation**, and M6 states explicitly: "**no counter, no partial-release rule**".
- **§20 M6(d)** — `write_addr` is **per-cflow**, so a uop's `psLsElem` entries are allocated across
  `psLsElem` **calls** (≤ `MaxFlowNum` cycles of STA pipeline occupancy).
- **§15 R1** — the cancel return is binary: a **not-yet-STA'd** uop returns its **full `nsLsElem`**;
  a **STA'd** uop returns **`+1` per allocated entry** on the normal drain free ("and returns
  nothing extra").

**The hole.** A cancel arriving after `k < psLsElem` calls **reached `write_addr`** (so R1's first
branch does not apply) but does **not** have `psLsElem` entries allocated (so R1's second branch
under-returns by `psLsElem − k`). Net for that uop: `−nsLsElem + (nsLsElem − psLsElem_full) + k < 0`.
**Monotone drift ⇒ dispatch wedge; `PSQ §6`'s "zero net drift" assertion cannot pass.**

**Reachability (the interleaving is legal, not hypothetical).** The run is explicitly multi-cycle
(`PSQ:132`, `StoreUnit:183`); `redirect_clean` executes at intra-pass **step 1, before** `write_addr`
(`PSQ:260`); `PSQ:132`'s own rule ("a slot named in this cycle's `redirect_clean` drops the write
silently") plus the StoreUnit kill filter prove the remaining calls never happen — and `PSQ:132`'s
"double-STA = protocol bug" makes the remainder unrecoverable. **Indivisibility is declared nowhere**,
so it cannot be assumed.

**Consequence.** `free_credits` drifts negative (or the free list over/under-flows), wedging dispatch.
**§15 R1's taxonomy is missing a third case.** **S1 / blocker.**

**Fix (one of):** latch `psLsElem` at the allocation-beginning call (it is already known there,
`PSQ:130`) and have §3.7/§3.0 mutator 4 return `+1` per freed entry **plus `psLsElem_latched − k`**;
or make the STA run indivisible; or extend R1's taxonomy with the partial-allocation case. Homes:
`PSQ §3.7` + §3.0's four-mutator sentence + `PSQ §2`'s `sta_nsLsElem` row (and the ADR, since this is
a defect **in §20 M6's own ruling**).

---

## MA-7 — S2 (corroborates MA-1, at finer grain) — four more live sentences deny the store-side `is_frag1` line index

The concurrent review and A9b independently found the same class at **additional sites** beyond my
MA-1: `LSQv2_Block_Spec.md:137` (a §2.1 note whose first sentence states the LINE INDEX and whose
third sentence says the bit "**has no producer and no consumer as a fragment discriminator**"),
`:695`, `:698` (live §8 rows), `StoreUnit:113`, `StoreUnit:19`, `Block:132`. So the property my MA-1
found missing in the PSQ is **also denied in Block and StoreUnit**, in live normative text, while
three other live sentences in the same files assert it. **The set is internally contradictory on
whether the cross-line discriminator exists.** Fix: strike the "no producer / no consumer" clause
wherever the LINE INDEX is live, and unify on `Block §2.1`'s `g-frag1` row.

---

## MA-8 — S2 — `Block:593` makes a false factual attestation about its own file

**Verified independently by the main agent (and reported by A7b).**

`LSQv2_Block_Spec.md:593` (§7 sweep (d), the frontier-spelling assertion) states, as the evidence for
its "zero live normative uses" conclusion:

> "the previously cited `Block:519` is **a blank line at HEAD** — the citation was stale, not the
> conclusion"

**`Block:519` is not a blank line.** It is a live normative paragraph (the AMO RMW hook / C-2/C-3
text: "At pass the RMW hook fires exactly once … `amo_old_value(sq_phys_idx, data, size)` … the
slot's ONE `write_data` with `f(old, rs2)` (C-2/C-3 …)"). And `Block:519` is cited **unchanged** at
`Block:689` and `Block:696` as a live cross-reference.

**Consequence.** The *conclusion* (that `st_addr_ready_ptr` has no live normative use) may still be
correct — the other five tokens are indeed inside strike notes — but the **stated evidence is
false**, and an auditor re-checking the claim finds the cited line occupied by normative text rather
than blank. This is the same defect class `docs/status.md` records as fixed ("6 false numeric
self-attestations deleted") and it is a **new** instance: the attestation asserts a fact about the
file that a one-line check refutes. **S2** — a false self-attestation removes a reader's ability to
trust the file's other audit claims, and this one sits inside the very sweep whose job is to prove
there are no stale citations.

**Fix.** Delete the parenthetical, or state the true fact: `Block:519` carries live normative AMO
text and is *not* an instance of the `st_addr_ready_ptr` spelling — the sixth token is elsewhere (or
does not exist). Re-derive the token count rather than restating the stale note.

---

## MA-9 — S2 — `Block:71`'s invariant I8 states a pass condition that is unachievable, and nothing reconciles it

**Verified independently by the main agent** (A9a reports it as S1; my reading is S2 — see the note).

`LSQv2_Block_Spec.md:71` — **I8 (red tests first)** — is worded as an invariant with an executable
check:

> "*Check:* the **named-path set is a subset of the on-disk test set** — every `test_*.py` a
> sub-block §6 row or this file's §7 names exists at that exact path … Pass = **zero dangling test
> paths** in either direction: no obligation names a non-existent file…"

**The pass condition is currently unachievable.** Measured on disk:

- `pymtl3/o3-block-tests/LSQv2_*` — **0 directories exist** (every §6 row in all 15 files names a
  path under one).
- `find pymtl3 -name '*LSQv2*'` — **0 files**.
- `pymtl3/o3/lsq_v2/` (the implementation dir the specs cite) — **does not exist**.

So every §6 obligation in the set dangles: I8's check returns 179 real failures today.

**Why it is not simply "the tests come later".** The set *is* pre-implementation, and the
red-test-first methodology is exactly what I8 encodes — so absent test files are expected. The
defect is that **I8's check is written as a satisfied acceptance test** and **`Block:432`'s
reconciliation covers a different artifact**: it defers the **15 `docs/block_testplan/` plan files**
(`g-testplan`), not the `test_*.py` files or the 13 `LSQv2_*` test directories I8's check requires.
An auditor running I8 as written gets 179 failures with no text saying "expected until each Batch",
and `docs/status.md`'s compliance summary ("15/15 skeletons verified", "Gate 2 clean") does not
mention I8's check either way.

**Severity.** A9a calls it S1 (an invariant asserting a state the text does not support). I record
it **S2**: it does not make anyone build the wrong hardware and the missing tests are expected work,
not a defect in the design — but it is a **false compliance claim by an invariant that presents
itself as machine-checkable**, and it should be reconciled explicitly (state in I8 that the test
files are created at each family's Batch, the way `Block:432` states it for the test plans).

**Fix.** Add the deferral sentence to I8's check (or cross-reference `Block:432` and extend it to
cover the test files), and state that I8's check is evaluated *at each Batch's acceptance*, not
against the current tree.

---

## MA-10 — the review's central methodological finding (verified by the main agent)

**The ADR's `Homes:` list is not a usable per-ruling checklist, and §20 makes it the required
delivery instrument.**

ADR §20's closing note **rules (process)** that a ruling is delivered as "a **per-ruling
checklist** — each ruling in this ADR names the files it must appear in — and verified by two
mechanical gates": (i) a live-open-flag census keyed on semantic status, and (ii) the W-row seam
matrix.

**Measured on the ADR itself:**

| Quantity | Count |
|---|---|
| Normative bullets in §12–§20 (`^- \*\*`) | **92** |
| Bullets anywhere in §12–§20 carrying a `Homes:` clause | **9** |
| … of which are in §20 | **9** (i.e. §12–§19 carry **zero**) |
| Bullets in §20 | **39** (including sub-bullets) |

So the checklist the ruling mandates exists for **9 of §20's rulings and none of §12–§19's**, and
even inside §20 it is silent for the majority. A gate that verifies "every ruling reached the files
its checklist names" therefore proves nothing about the rulings with no checklist — and **cannot
find an unlisted dependent by construction.**

**The failure this predicts is exactly what this review found.** Three independent reviewers, using
three different methods, converged on the same three unlisted dependents:

| Ruling | Named homes | The unlisted dependent that carries the consequence |
|---|---|---|
| **§20 M5** (`is_frag1` becomes the cross-line line index) | "StoreUnit §3.1 #3/§3.6 #2, Block §2.1/§2.3" | **the PSQ** — it both produces the cross-line translate requests (the STA pass) and re-produces them on the §1.3 entry-driven re-translation output, and its live text still hard-wires `is_frag1 = 0` (MA-1/MA-7) |
| **§20 M6** (`write_addr` per-cflow) | "PSQ §1.1/§3.1/§3.2, StoreUnit §3.1a/§3.2, Block §2.3" | **LQSupport** and **RAW**, whose call-bound and payload-shape text still assume the single wide call |
| **§20 M1** (`sta_done` conjunct) | "Block §0's two fact rows, PSQ §3.1a/§3.4/§3.8, parent §3.4's frontier rows" | **the fourth frontier's placeholder class** — `retire_ready`'s definition (MA-5's blocker) omits the "(with store bytes)" qualifier its sibling `st_addr_ready` carries |

**Why the two gates prescribed are blind to it:** a census keyed on *listed* homes cannot find an
*unlisted* dependent, and the W-row seam matrix finds payload disagreements only where a seam
exists in the table — a mechanism no row routes has no seam to disagree. The two known-defect
classes this review found (MA-5/MA-6, both created or left by §20's own rulings) were invisible to
both gates.

**This is the review's most consequential finding for the *process*, not the specs:** the set has
been through five fix passes and seven review generations, each verifying against the homes-lists,
and each generation finds the same class because the instrument cannot see it. Recommended
correction is in the report's §6.

---

## MA-11 — the four verified-APPLIED seams (the positive control)

So the report is not one-sided: the seam matrix **does** verify clean where the ruling named the
producer/consumer pair. Independently confirmed at both ends, current text:

`W4a`/`W4b` attribution (0 surviving misattributions outside two strike notes) · `W1`'s
`(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` re-key (§20 M2) · `W14`'s `vsq_ids` (§20) ·
`W16`'s two-sided `tlbi_sync_comp` aggregation reading LRQ **and** PSQ stale exports (§20) ·
`W7`'s `violation(store_vsq_id, load_pc)` (§20) · the `W6` SPLIT (no bare `W6` row) ·
`8b free_store(tid, vsq_id)` (`g-P7`) · `W20`'s `uop_drained` + M3's second trigger ·
the fifth frontier `data_ready` (`g-L11`) · the fourth `retire_ready` with its settled escape
(`G-3`). **24 of 30 seams CLEAN.**

---

## MA-7 REVISED (2026-10-07, after A3b's independent check) — the Block/StoreUnit half is OVER-CALLED; only the PSQ half (MA-1) stands

**A3b** (StoreUnit/StoreSetCL, reading the ADR) reported that the M5 live/struck state is
**correct at StoreUnit and Block**, and I have re-read the text myself and confirm its correction.

1. **Every "distinct `idx`" and "collects both results at s1" occurrence is inside an explicit
   `**STRUCK**` span** (`StoreUnit:116/:178/:299`). Live text at `StoreUnit:66/:116` says LINE INDEX
   and "two translates **across cycles**". → **M5 is applied at StoreUnit.**
2. **`StoreUnit:113` is not an M5 site at all** — it is the **alignment "three-way"** label
   (A3b's R-D finding). My citing it as an M5 denial was **wrong**; the real defect there is the
   3-vs-4 class-count seam with LoadUnit's F-63 fix (S2).
3. **`Block:695`/`:698` correctly carry M5** — `:695` reads "…§2.1's `ReqTagW` row records that
   `is_frag1` keeps its LOAD-side role (the fragment-splice selector) **and, per ADR §20 M5, carries
   the STORE-side LINE INDEX** on a cross-line store's two `translate_req`s (`0` = low line,
   `1` = high line; `idx` unchanged) — the v1 UnalignQueue high-side *producer* is struck, the
   **bit** is not." → **applied.**
4. **`Block:137`'s sentence is scoped, not a denial**: its full clause reads "…there is no 'high
   side' pass to splice, and `StoreUnit §1.2`'s **v1** `is_frag1` (the UnalignQueue high side) **has
   no producer and no consumer as a fragment discriminator**; the **load** side keeps its two-pass
   splice…, **while the store side's bit is re-employed as the line index**". The "no producer /
   no consumer" claim is about the **v1 fragment-discriminator role**, and the same sentence states
   the line-index role. **It is not a contradiction — it is a sentence a reader cannot parse** (it
   takes three clauses and a footnote to see the scoping). Downgrade to **S3 clarity**.

**What survives:**

- **MA-1 (the PSQ) — STANDS, S1, confirmed independently by A3a.** `PSQ:61` (the entry-driven
  re-issue output), `PSQ:266` ("**every store drain request and every store `translate_req`
  presents `is_frag1 = 0`**"), `PSQ:237`, `PSQ:29`, `PSQ:61` — live, **unscoped** denials, in the
  file that is the *sole emitter* of the re-issue path. A3a rated it **CONTRADICTED, S1**. This is
  the real instance of M5's unlisted dependent.
- **MA-7 becomes:** the M5 homes-list is still incomplete (it does not name the PSQ), and Block
  `:137` is a clarity casualty of the set's archaeology — but there is **no set-wide contradiction**
  on whether the cross-line discriminator exists. **Do not carry the original MA-7 claim into the
  report.**

**Lesson recorded for the synthesis:** A9b read without the ADR and called this S1; A3b read *with*
the ADR and refuted half of it. Where the two disagree, read the text — which is what I did here.
This is the same failure mode the set itself documents ("a reviewer finding the right site with the
wrong direction"), and it argues for the report to label findings by *which reader* they came from.

---

## MA-12 — S1 (HEADLINE) — ADR §20 **M1**'s `sta_done` conjunct is the set's most under-propagated ruling: absent from 2 parent frontier rows, absent from the VSQ, and absent from `retire_ready`'s placeholder class

**Verified by the main agent with a set-wide grep, plus three independent reviewers**
(A2a S1 ×2, A2b S1, and the concurrent session's B-1/B-3).

**The ruling (§20 M1).** "Both facts gain an explicit **`sta_done`** conjunct — the PSQ sets
`sta_done` on the VSQ entry at the `write_addr` edge … and both facts read **false** until it is
set." Without it a **pre-STA** store reads vacuously in the PASSING direction, a younger load
completes against an untranslated store, and there is nothing in flight to nuke.

**Set-wide reach of the token (`grep -c sta_done` over the 15 files):**

| File | hits | state |
|---|---|---|
| `LSQv2_PhysicalStoreQueue_…` | **26** | owner — applied |
| `LSQv2_Block_Spec` | **20** | applied (`§0` fact rows) |
| `LSQv2_LSQParentCL_…` | **3** | **partial** — present at `:152` (`retire_ready`), **0 hits at `:149` and `:153`** |
| `LSQv2_StoreUnit_…` / `LSQv2_LoadUnit_…` | 2 / 1 | consumer-side, incidental |
| **`LSQv2_VirtualStoreQueue_…`** | **0** | **MISSING — and the VSQ owns the retire walk** |
| **the other 9 files** | **0** | — |

**The five specific homes that do not carry it:**

1. **`LSQv2_LSQParentCL_…:149` — `st_addr_ready_frontier`'s row: `sta_done` = 0 hits.** Its fold
   reads "all its cflows PSQ-resident **or drained**" — an empty-set universal, **vacuously true
   pre-STA** → the pointer passes an addr-unknown store. `Block:49/:80` and `PSQ:228` both carry
   the conjunct. **CONTRADICTED (A2a R-1).**
2. **`LSQv2_LSQParentCL_…:153` — `data_ready_frontier`'s row: `sta_done` = 0 hits.** "some
   PSQ-resident cflow of it still lacks data" is an **empty existential pre-STA** → passes; yet
   `Block:49` states `data_ready` "carries the same `sta_done` conjunct". The parent is this
   frontier's publication home. **CONTRADICTED (A2a R-2).**
3. **`LSQv2_VirtualStoreQueue_…` — 0 hits anywhere.** The file that **owns the retire walk** never
   sees the conjunct (A2b R-01, S1).
4. **`retire_ready`'s placeholder class** — the MA-5 blocker (§20 M3 fixed the *free* frontier's
   FENCE wedge; M1's conjunct leaves the *retire* frontier wedged, because a placeholder never
   reaches `write_addr`).
5. **`PSQ:229`'s `drain` frontier** — the fourth `sta_done`-vacuous universal: "oldest VSQ entry
   not fully drained (link list empty ∧ ORB-empty)" is vacuously true for a pre-STA entry, so
   `visibility`'s own `¬drained` escape and the AMO `C_ST` gate both pass an untranslated older
   store (the concurrent session's B-3).

Plus **`parent:152`'s own gloss** — `retire_ready` = "¬(PSQ-resident ∧ check-complete)" — is the
**pre-M1 formula** stated three lines from the sentences that correct it (A2a S2): an implementer
coding the gloss re-opens M1.

**Why this is the headline.** M1 was written to close a *specific correctness hole*, and it was
applied at the **producer** (PSQ) and the **normative core** (Block) but reached only ~2 of its ~7
consumers. Every unpropagated site fails in the **same direction** (vacuously PASSING) and every one
re-opens the same hole M1 was ruled to close. It is also the clearest demonstration of MA-10: M1's
declared homes are "Block §0's two fact rows, PSQ §3.1a/§3.4/§3.8, parent §3.4's frontier rows" —
**`parent §3.4` is a named home and two of its rows still miss the conjunct**, so even the
*listed*-home gate was not actually run against the row list.

**Fix.** Add `sta_done` to `parent:149`, `parent:153`, `parent:152`'s gloss, `PSQ:229`'s `drain`,
and the VSQ's retire-walk read of the pointer; restate `retire_ready` to carry the placeholder
carve-out `(with store bytes)`; and widen any census to **four** `sta_done` folds, not two.

---

## MA-12 (extended) — `sta_done` also = 0 in RAW — a SIXTH file missing the conjunct

**Verified by the main agent.** A5 independently reported `grep sta_done` in
`LSQv2_LoadQueueRAW_SubBlock_Spec.md` = **0**, which I confirmed. This matters because RAW is where
the **release key** lives: RAW glosses its visibility/release condition at `:19/:65/:92/:102/:148/:167`
**without** the `sta_done` conjunct, and never scopes the `has_exception`/NC carve-out to **"at or
after STA"** (the scope §20 M1 explicitly restored — "the carve-out therefore applies at or after STA
… and **not** pre-STA").

**So the full M1 propagation map is 6 named/derived homes missing the conjunct:**
`parent:149` · `parent:153` · `parent:152`'s gloss · `PSQ:229` (`drain`) · the **VSQ** (the retire
walk) · **RAW** (the release key) — plus the two *class* gaps (`retire_ready`'s placeholder, and the
fourth-frontier summary at `PSQ:224`'s "all four" claim).

---

## MA-13 — S1 — the `rob_idx`→`vsq_id` re-key's *fifth* residue, at `RAW:118`

**Confirmed independently by A5 (A5-1) and A7b (S2-3), and re-read by the main agent.**

`LSQv2_LoadQueueRAW_SubBlock_Spec.md:118` states: "…`rob_idx` therefore does **not** survive on this
payload either (this operand was its last role); **it remains in `store_addr_writeback`, where the
guard and age keys use it (§1.1/§3.3 P0)**" — while `RAW:110`/`:111` key P0's age compare on
`vsq_id`, and `RAW:44`/`RAW:1.1`/`§2`/`§3.3`/`§4`/`§5` all carry the corrected form.

**Why S1 and not hygiene:** the sentence describes a `rob_idx`-keyed guard and age compare that
**cannot be built** — the PSQ-side fire sites hold no `rob_idx` (`grep pc|rob_idx` in the PSQ = 0),
which is precisely what G-1's amendment and §18/§20 re-keys were ruled to fix. An implementer coding
§3.4 from this paragraph rebuilds the unformable compare at the two PSQ-side fires → **missed nuke
and early `visibility` release**, i.e. the R5 hole. The fix landed at §0/§2/§3.3/§4/§5 and stopped
one paragraph short of §3.4 — the documented "stops where it was named" signature.

**This is the third instance of one disease** (A5's recommendation): a `rob_idx`/`pc` store-side key
surviving in prose after the re-key. Recommended gate: `grep -E 'age.*rob_idx|guard.*rob_idx|store_pc'`
set-wide, keyed on *semantic status* rather than struck spelling.

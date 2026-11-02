# LSQv2 Spec Set — Independent Consolidated Review (2026-11-01)

> **Read Part II as well (added later the same day).** A second, adversarial pass re-verified every point below and
> found **three further contradictions (C-10…C-12)** and **nine further findings (N-1…N-12)**, two of them blocking
> (`psq_cmt_ptr` re-opens the M1 vacuity in the commit gate; Block I1 still declares the NSQ vector-only). The
> authoritative counts and the action list are **§13** at the end of Part II; Part I's tables are kept as the
> first-pass record.

**Reviewer:** main agent (single reviewer, no sub-agents).
**Independence:** produced **without reading any other reviewer's report** — no file under `docs/reviews/` was
opened. Inputs: (a) the 15 spec files (`docs/block_spec_cl/LSQv2_*.md`), (b) the governing ADR 0043/0044 text **as
quoted inside the specs**, (c) on-disk facts (`pymtl3/o3-block-tests/LSQv2/` contents, file sizes, greps), (d) the
`pyo3-debug` skill's own methodology files (`SKILL.md`, `IMPORTANT.md`) for the project's spec-first / single-home /
red-tests-first rules.

**Question:** is the LSQv2 spec set consistent, clear, self-contained and logically coherent; is there duplicated or
redundant specification (or near-duplicates that should merge); is the architecture sound and functionally correct?

**Coverage (so the reader can weigh the review):**

| Read in full (normative parts) | Read selectively |
|---|---|
| `LSQv2_Block_Spec.md` §0–§9; `LSQv2_LSQParentCL` §0/§1/§2/§3/§8; `LSQv2_PhysicalStoreQueue` §0–§3; `LSQv2_VirtualStoreQueue` §1/§2/§3.1–§3.3b; `LSQv2_LoadUnit` §1/§2/§3.1a/§3.1–§3.10; `LSQv2_StoreUnit` §3.1/§3.1a/§3.2–§3.9; `LSQv2_MergeBuffer` §1/§2/§3.1–§3.5 | `LoadQueueRAR`, `LoadQueueRAW`, `LoadQueueReplay`, `VirtualLoadQueue`, `VectorLSQ`, `StoreSetCL`, `LQSupport`, `TestbenchInjection`: §0/§1/§3 openings, §8 registers, plus mechanism-targeted greps. **No sub-block §6/§7 was read line-by-line**; test obligations were checked mechanically (241 names vs. disk). |

Findings that depend on a partially-read file are labelled **[partial coverage]**.

---

## 0. Verdict in one page

| Criterion | Verdict | Reason |
|---|---|---|
| **Consistency** | **FAIL (repairable)** | 9 live contradictions between normative sentences (§2), all one class: an amendment was appended and the superseded sentence left standing. |
| **Clarity** | **FAIL** | Rules and six months of amendment archaeology are interleaved at *sentence* granularity — 282 `~~` marks and 44 `STRUCK` tokens in the 901-line Block spec alone. |
| **Self-containedness** | **PARTIAL** | Vocabulary, widths, encodings, ports are genuinely self-contained (the set's best property). **Deadlock-freedom is not**: two liveness proofs are "owed and undischarged", the commit gate is delegated to out-of-scope specs, and one no-alias correctness pillar is asserted rather than derived. |
| **Logical coherence** | **PARTIAL** | The mechanism *set* is coherent and mutually supporting; coherence breaks at the seams (who owns the IO/device head-hold; what a zero-participation store "satisfies"; whether the retire walk keys on `rob_idx` or `seqnum`). |
| **Duplication / redundancy** | **FAIL** | Ten rule clusters have 4–9 normative homes each with drifting wording (§5). This is the *root cause* of the contradictions, not a cosmetic issue. The claimed "single home / cited, not restated" law (~58 explicit citations) is not honoured for the highest-churn rules. |
| **Architecture soundness** | **PASS with material risk** | Implementable, physically plausible, simpler than the ORB design it replaces — except three unproved liveness/no-alias obligations and five overlapping "vacuity" carve-outs that invite divergence. |
| **Functional correctness (spec-level)** | **NOT DEMONSTRABLE TODAY** | The set's own gate (`I8`, red tests first) is **unmet**: 241 distinct `test_*.py` obligations, exactly **one** test file exists. Gate 2 is self-declared red. Nothing has been executed. |

**Bottom line.** An unusually rigorous *engineering* spec set with a genuinely good mechanism design, whose
documentary form has become its main correctness risk. It needs one editorial pass of a specific kind (collapse each
rule to one present-tense statement; move dated strikes into the ADR or a per-file "superseded" appendix), plus the
nine contradictions and three owed obligations resolved. It does **not** need a redesign.

---

## 1. What the set does well (preserve it)

1. **One real vocabulary table.** Block §0 defines Flow / Cflow / uop / `uop_id` / `nsLsElem` / `psLsElem` /
   `PSQCredits` / `sq_snap` / the three ordering predicates / the age-key space / the five frontiers. The predicate
   row is exemplary: one law (serial-number sign-of-subtraction), explicit `m`, explicit safe distance, explicit
   liveness gate, explicit operand order, and a struck "quadrant" shortcut with the measured reason it inverts.
2. **A real config spec.** Symbolic widths homed once (§2), VLEN tiers derived from `MaxFlowNum`, a mandatory
   minimal configuration. `I2` largely holds (exceptions in §6.5).
3. **Honest interface freezing.** The v1-frozen vs v2-payload split (Block §3.1) names every extension, marks dead
   v1 fields, and closes the `cluster_id`/`iq_local_id` producer chain (Dispatch → insert → IQ echo) end-to-end.
4. **Coherent cflow/bank geometry.** `banks = VLENB`, byte-per-bank beats, `bankaddr = log2(64/VLENB)`, line-membership
   coalescing, bank-multiplicity splits, worst case = flow count, `psLsElem ≤ nsLsElem` by construction; the split law
   is stated as an equality to be asserted adversarially (Block §7 / MC-9), not a hit count.
5. **Credit metering with a single owner** (PSQ `free_credits`, ADR 0043 §12 R2) and a **running `avail`** admission
   (ADR §20 G-27/G-28): one storage site, five enumerated mutators, a measured counterexample for the pre-ruling form
   (`{16,2,2,2}` overdraft), a hard-raise tripwire.
6. **The AMO-DRAIN proof** (`sq_snap` sampled pre-own-reserve ⇒ the forward window is *provably* empty) is the
   best-argued mechanism in the set.
7. **Deleting the ORB was right.** PSQ-full search + NSQ replay + re-STA re-fire removes an array, a standing atomic
   exchange and a nine-site reader guard. The landing is incomplete (§6.3), but the simplification is real.

---

## 2. Consistency: nine live contradictions

All nine are sentence-level contradictions inside or across normative text — not disagreements with an ADR.

### C-1 [BLOCKING] The store-retire walk is "rob-keyed" but its port carries no `rob_idx`

- Block §3.1 `commit_loads`/`commit_stores` row: `(tid, youngest_seqnum, retire_pos)`; "*the functional retire key is
  youngest `rob_idx` (R1 walk)*".
- Block §3.1 retire-key note + the set-wide seqnum ban: "*never a functional match key*" (also VLQ §3.2 #3,
  MergeBuffer §1.1/§2).
- VSQ §1.1 `retire_walk`: "*the authoritative key is `youngest_seqnum` (semantically youngest `rob_idx`)*";
  VSQ §3.2 #1b "rob-keyed, per `youngest_seqnum`"; Parent §3.3 "rob-keyed".
- **Why blocking.** The walk's stop condition is "the entry's `rob_idx` is covered by the head instruction's retire".
  Neither `youngest_seqnum` nor `retire_pos` *is* a `rob_idx`, and seqnum is banned as a key. So either the frozen port
  is missing a field, or seqnum *is* the functional key and the ban is false here, or the head `rob_idx` is published
  somewhere and never named.
- **Fix.** State one rule: the walk keys on the **head `rob_idx`**, delivered on **W12** (Commit sideband, exactly as
  the squash path already takes its boundary), not on the frozen `commit_stores` arguments. Delete
  "semantically youngest `rob_idx`" and mark `youngest_seqnum` inert once.

### C-2 [BLOCKING] The IO/device head-hold is homed twice, in mutually exclusive forms

- Block §0 I11 / §5 / §7 G-44: "*the `head-authorization` term … derived locally at the consumer … from the
  parent-published `rob_head` ∧ the entry's own `side_effect` … gating only IO/device passes*", Homes list includes
  "**LoadUnit §3.1 #3**".
- LoadUnit §3.3 #3 / §3.5: "*An NC pass issues its single `dcache_load_pa_req` **immediately** — **NO head hold in
  this block**"; "NC head hold DELETED (ADR §20 G-44)".
- LRQ §1.2/§3.3: the head-gate is a **LRQ selection predicate** (`head_gated`).
- **Why blocking.** Two files claim/deny the mechanism; Block's test name (`test_nc_head_only.py`) asserts an
  *issue-time* property that a *selection* gate satisfies but attributes to a *local issue* term. Following Block adds
  a redundant gate in LoadUnit; following LoadUnit deletes the only gate.
- **Fix.** Single home = **LRQ §3.3 selection** (it already owns `side_effect`/`memory_type` on the entry and defines
  "candidate"). Remove "LoadUnit §3.1 #3" from Block's Homes, rewrite I11's parenthesis to "*the gate is the LRQ
  candidate predicate `head_gated`*", and retarget the Block test's observation point.

### C-3 [BLOCKING] Zero-participation **store**: "satisfies the retire gate vacuously" vs "excluded from the candidate set"

- Block §6.4a step 5: "*a ZERO-PARTICIPATION STORE … **satisfies this gate VACUOUSLY***".
- The amendment directly below it: "*now reads as the **exclusion** reading … **not because `sta_done` ∧ residency ∧
  check-complete hold***".
- PSQ §3.4/§3.8, VSQ §3.2 #1b, Parent §3.4: consistently **exclusion** ("never asked", "not a candidate at all").
- **Why blocking.** Operationally different: "vacuous satisfaction" invites setting the facts TRUE (or granting
  `sta_done`), which PSQ §3.8 explicitly forbids and which reopens the M1 hole; exclusion requires an object-level
  skip test.
- **Fix.** Rewrite step 5 to the exclusion wording; delete the now-redundant amendment note.

### C-4 [MAJOR] The deleted uop-record free rule is still live in a flow

- Block §6.4a step 2: "**The uop record frees when its STA completion … ∧ its STD trigger delivered** — C1-2's
  store-side statement (§2.6)." Block §2.6 and §8 both say this is **superseded by SQ-Q19** (record eliminated; state
  rides the IQ entry).
- **Fix.** Replace with the IQ-entry lifetime, or delete (§2.6 already carries it).

### C-5 [MAJOR] `NSQSize == MaxFlowNum` both struck and asserted in one bullet

- Block §7 "Sizing equalities": "*`NSQSize` = the re-derived all-store parameter (the ~~`MaxFlowNum`~~ equality
  struck — ADR 0044)*" … then "*`NSQSize == MaxFlowNum` is still asserted on the same line*".
- **Fix.** Delete the parenthetical (a strike applied to only the first occurrence).

### C-6 [MAJOR] Live `ORB` references survive in Block §6.7

- "*a stale store cflow re-translates from its **PSQ/ORB entry***"; "*`tlbi_sync_comp` asserts at zero stale entries
  across **LRQ/PSQ/ORB***"; plus one more in the same section. Every other Block site applies the ADR-0044 strike.
- **Fix.** Apply the 0044 strike in §6.7 and re-run a set-wide ORB sweep that excludes strike notes/history rows (the
  current marker-radius discipline is why these survived).

### C-7 [MAJOR] MergeBuffer §3.2 #3 states the superseded value path and then contradicts itself

- Paragraph "**PRODUCER EDGE (C-F04)**": "*`create_vec_load.data` is the MergeBuffer → WriteBack handoff of the
  assembled destination value … WriteBack commits it as `rf_write_data`*".
- Directly after, the 2026-10-26 consolidation: "*`data` … is **don't-care** … WriteBack performs **no vector register
  write from this call***".
- **Fix.** Delete the C-F04 paragraph (the amendment note below preserves it) and keep signal-only.

### C-8 [MEDIUM] Three different W-row census counts

- Parent §1.2b: "*the table holds **46 rows***"; same section "*38 → **45** rows*"; Block §7 G-47 "*the **45-row**
  census*"; the table actually holds **47** (W1a–W1g =7; W2/W2a; W3–W17; W18/W18a/W18b/W19/W19b/W20/W4a/W4b/W21–W25;
  W26–W34).
- **Why it matters.** Gate 2's acceptance is defined over "each of Parent §1.2b's W-rows"; a census with a wrong
  self-count cannot certify coverage — the exact defect class the census exists to prevent.
- **Fix.** Emit the count from the table (tool), state it once, delete hand-written numerals.

### C-9 [MEDIUM] `write_resolved_addr` is normative with no W-row (and Gate 2 cannot see it)

- LRQ §1.1: "*the parent's W-table carries no W# for it, and LoadUnit §1.2's row claims none*". W33/W34 are
  `[non-port]` with callee mirrors "owed at the IQ landing" (Parent §8 OPEN).
- **Fix.** Add the rows (cheap) **or** state in Block §7 that Gate 2 covers W-numbered rows only, so a green gate is
  not read as coverage.

---

## 3. Clarity: the amendment-archaeology problem

### 3.1 Measurements

| File | lines | `~~` marks | `STRUCK` | note |
|---|---|---|---|---|
| `LSQv2_Block_Spec.md` | 901 | 282 | 44 | 437 KB; §0 alone 71 KB |
| `LSQv2_LSQParentCL` | 358 | 250 | 31 | W4a is ~4 KB of nested strikes |
| `LSQv2_PhysicalStoreQueue` | 446 | 200 | 15 | §3.6 is a "deletion record" |
| `LSQv2_MergeBuffer` | 280 | 106 | 28 | §3.5 states, strikes, and restates one rule in one cell |

Set total: **2.4 MB / 4,969 lines** for one CPU block; roughly a third is provenance, strike-through or re-litigation.

### 3.2 Why it is a correctness problem

Every contradiction in §2 shares one aetiology: **the amendment was appended (or struck) at one site and the 1–3
sibling sites that restate the rule were not updated.** The set's "single home + cited, not restated" law would
prevent this, but the law is not obeyed for the highest-churn rules (§5). Strikes then become load-bearing: a reader
must parse `~~…~~` to know which adjacent sentence is normative, and Gate 1 reduces to "is a CLOSED marker near this
id" — which is how C-5 and C-6 pass.

### 3.3 Remedy (one pass, not a rewrite)

1. **Rule-sheet extraction**: normative-only §3.x per file; all dated strikes to `## A. Superseded` (or the ADR).
2. **Delete the "2026-xx amendment (C-Exx): … is now struck" pattern from normative prose** (30+ instances) — pure
   history once the rule is rewritten; the primary source of half-applied strikes.
3. **One table per rule family** (§5) so a future amendment has exactly one place to change.
4. **Fail-closed gates**: key on rule identity, not marker proximity; enumerate W-rows from the table.

---

## 4. Self-containedness

### 4.1 Genuinely contained (good)

`memoryType` encoding + `classify()` + reserved-code fault path (Block §5); widths and age-key widths; all external
ports and per-cycle bounds; the frozen-vs-extended split; testbench injection (RAR release, PMA, vector uop stub,
responder byte-key beats, NC last-write-wins).

### 4.2 Explicitly not contained — and this is the important part

| Not contained | Where the set says so | Consequence |
|---|---|---|
| **Drain/retire liveness after ORB deletion** | PSQ §3.6: "*the replacement proof … is **owed and undischarged** … No claim in this file asserts that the replay/search machinery preserves the drain frontier's advance*"; Block §0 I18 repeats it | The set no longer proves the block cannot deadlock at `PSQ full + host store waiting`; the old promote/evict proof was deleted with the array. |
| **Commit-gate behaviour** | Parent §3.4 "*a PARKED neighbor item*"; Parent §8 "Commit-gate neighbor statement — PARKED" | The retire walk's stop condition depends on an out-of-scope gate. |
| **NSQ depth** | Block §2.2 "*the re-derivation is owed*"; Parent §3.6 rule 4 "*no number is stated here*" | An admission rule (`avail ≥ nsLsElem ∨ NSQ-slot-free`) has unspecified capacity; `I2` violated for an operative structure. |
| **No-alias / ring-distance bound** | VSQ §3.3b(iii) | See §6.1. |
| **EORN / `IORN` over-reserve allowance** | PSQ §2/§3.0 (4 mentions); **absent from Block §2** (0 hits, verified) | The admission threshold "outstanding reservations < `PSQSize + eorn`" has no Block home. |
| **Some interface bounds** | MB §1.1 "*≤ `LoadPorts` … (**assumed — no in-set derivation located**)*"; Block §3.1 `fu_real_complete` "W = … **value TBD**" | `I2`/`I5` coverage gaps. |

**Assessment.** Self-contained for *building* the block; **not** for *believing it cannot deadlock*. For a set whose
own `IMPORTANT.md` says the spec is the source of truth, liveness must be discharged in-set or carried as a
*blocking* Block §8 entry — not as "owed" in a sub-block's prose.

---

## 5. Duplication and redundancy: ten duplicate clusters (the merge list)

| # | Rule | Normative homes | Merge |
|---|---|---|---|
| D1 | **Five frontiers: definitions, folds, consumers** | Block §0 (rows), §2.6, §3.6; Parent §1.2a, §3.4 (5 rows), §8; PSQ §1.2, §3.4, §3.8 (5 bullets); VSQ §1.2, §3.2; LRQ §3.2a; RAW §1.3 | **One "frontier algebra" table** (new Block §2.7): fact → producer edge → fold → pointer → consumers → hold/escape/skip. Sub-blocks keep one consumer line. Removes ~15 restatements. |
| D2 | **`sta_done` / `cflow-resident` / `raw_check_complete`** | Block §0 (3 rows + I4/I17/I18), §2.6, §3.6; PSQ §1.2, §2, §3.0, §3.4, §3.8; VSQ §1.2, §3.2; StoreUnit §3.2 #4; LoadUnit §3.1a #3 | Fold into D1 (one row per fact). Keep one rationale paragraph (PSQ §3.8); delete six "the conjunct is not decorative" essays. |
| D3 | **Zero-participation carve-out (store + load)** | Block §0, §6.4a, §7 (×2); Parent §3.3, §3.4; PSQ §3.0, §3.8; StoreUnit §3.1a, §3.3 #6, §3.5 #3; VSQ §3.2; StoreSet §3.3; MB §3.2 #1 | One rule in PSQ §3.8 (store, settled `psLsElem = 0`) + one in MB §3.2 #1 (load). Others become cites. **Also add the rejected alternative** (dispatch forms one dummy cflow) so the five carve-outs are justified, not just accumulated. |
| D4 | **Squash fan-out / boundary range** | Block §6.6; Parent §3.2 preamble + 12 rows; VSQ §1.1/§3.3; PSQ §1.1/§3.7; MB §1.1/§3.3; VLQ §3.4; LRQ §3.5; RAR/RAW/StoreSet rows | One §6.6 table: child │ key space │ payload │ mark semantics │ physical-free pace. The current 12 rows + preamble + 8 child restatements are why "no `uop_idx` anywhere" is re-argued six times. |
| D5 | **Payload signatures** (`write_addr`, `write_data`, `translate_req/result`, `insert_*`, `set_executed`, `set_can_wb`) | Block §3.1; Parent W2/W3/W4/W18a/W19/W24/W27; PSQ §1.1; StoreUnit §1.2; LoadUnit §1.2; VectorLSQ §1.1; VLQ §1.1; VSQ §1.1 | One appendix table as the *only* copy; extend Gate 2 to check children against the appendix. The "verbatim / callee-authoritative" convention already produced 4 known drifts (reversed `byte_lanes`/`data`, missing `tid`, missing `nack`, missing `squashed`). |
| D6 | **TLBI stale/epoch** | Block §3.3, §3.6 (×2), §6.7, §7 (G-10/G-20/G-30); Parent §1.2a (×2), §2, §3.4 (2 carriers); PSQ §2, §3.9; LRQ §3.6; StoreUnit §3.2/§3.8; LoadUnit §3.2/§3.10 | One rewritten TLBI section: two carriers (`tlb_hint` = request identity, `epoch` = era tag), re-arm on the mark, level never a wake. Highest amendment churn in the set (five successive rulings) — best single-rewrite candidate. |
| D7 | **Repair taxonomy** (live-entry replay vs nuke vs stale re-translate) | Block §3.5(a), §6.1, §6.4, §6.4a; LoadUnit §3.4/§3.5/§3.9; RAW §3.3; RAR §3.4; Parent §3.2 | One "Repair: three kinds, their triggers, their `vstart`" subsection. |
| D8 | **AMO/SC two-write + RMW package** | Block §6.3; PSQ §2/§3.2; StoreUnit §3.3 #3, §3.4; LoadUnit §3.9; Parent §3.4/W19 | One phase/writer/`dataValid`/`executed` table in PSQ §3.2, cited everywhere. |
| D9 | **Identity: `uop_id` vs `(rob_idx,uop_idx)` + the bridge** | Block §0, §3.5(a) #3, §7 (H4/H5 + 3 bullets); Parent §3.7 #7, W21; VSQ §1.3/§2; MB §2; LoadUnit §2; LRQ §2 | One row in the vocabulary table + one "identity resolution" section; currently re-explained 7 times with per-site caveats about what rides the table vs the port. |
| D10 | **Placeholder / barrier six companions** | Block §6.5; VSQ §3.6 (#1–#6); Parent §3.3, §3.4; PSQ §3.4, §3.8 | VSQ §3.6 is home; delete Block/Parent restatements. |

### 5.1 Redundant *functionality* (design-level near-duplicates)

1. **`visibility` vs `retire_ready`.** Parent §3.4 admits it: "*the two folds **coincide extensionally** … no entry's
   pass/hold verdict differs; the distinction is consumer identity and formula presentation, not pointer value*." Two
   published pointers with identical values and *different* settled-escape wordings are a maintenance hazard.
   **Merge:** one `visible_retire_ready` pointer + one `¬drained` view for the RAW key, or derive one from the other
   explicitly.
2. **`st_addr_ready` vs `visibility`.** `visibility` is documented as strictly stronger; `st_addr_ready` has a single
   consumer (`C_MA`). **Merge:** express `C_MA` as `visibility ∧ address-arrived`, or publish `visibility` + an
   `addr_visible` bit.
3. **`data_ready` vs `drain`.** A strict relaxation for `C_FF`, not a duplicate — **keep**, but it must stay
   single-consumer (the set warns twice; two warnings mean the name is tempting).

### 5.2 Declared-but-inert surface (audit)

All documented, none harmful alone, together ~8 tokens an implementer must know to ignore: store-side `is_frag1`
(always 0); `boundary_pos` on `ic_squash` (always None); `squashed_num` vs `squashed_sq_idx`; `youngest_seqnum` /
`retire_pos`; `l1_data`; `is_data_prefetch`/`is_signed`/`alloc_no`/`dispatch_slot`/`is_fence_store`; the struck
`req_num` / `Range` / `VecUopEntries` / `ls_insts[]` / `st_data_ready_vec` / `canwb_propagated` / `sc_released` /
`line_idx` / `uq_pending`.
**Recommendation:** one "carried-and-must-be-ignored" table plus one negative test (`test_inert_fields.py`) asserting
each is never read — inert fields without a negative test become consumed fields.

---

## 6. Architecture soundness and functional correctness

### 6.1 The one architecture-level risk: the no-alias assert

Block I19 and VSQ §3.3b assert `max over live refs (dealloc frontier − ref.sq_snap) < VSQSize` and Block says it is
"asserted as-is and not relaxed". VSQ §3.3b then **withdraws its own derivation**:

> "[the VSQSize vs PSQSize headroom argument] is therefore **WITHDRAWN as the derivation** … a **pure placeholder**
> takes one VSQ entry and **0 credit** … the *allocated* window is not credit-bounded and can approach `VSQSize` in a
> FENCE-dominated stream. **The honest boundary statement is `min(VSQSize, whatever the credit term plus the
> placeholder coupling actually admits)` — so no sizing argument closes this class**"

Two problems:

1. **Circularity.** The bound is `< VSQSize`; the "proof" is "the live window is ≤ VSQSize"; residual classes are then
   handled by a *liveness gate*. If the gate is the real mechanism, the assert is decoration; if the assert is
   load-bearing, it is unproved. Pick one: make the gate sole (delete the assert and the ring prose) or prove the
   bound (placeholders cannot dominate the window).
2. **The gate is a correctness relaxation, and for RAW/RAR it is not obviously sound.** "A stale target resolves
   instead of being compared" is defensible for `block_ref` (a prediction). But RAW §3.1 #1 registers on
   `visibility`; releasing a registration because its target is stale assumes the target store is already drained —
   which the gate does not check. **Recommendation:** for the RAW/RAR release path, require *target-live ⇒ compare;
   target-not-live ⇒ `dealloc_frontier` has passed the id* (that is what "released" must mean). One sentence, real
   correctness value.

### 6.2 Soundness positives

- **Credit accounting is conserved and single-owner**: five enumerated mutators; M2's `vsq_id` key makes the pre-STA
  cancel computable; the `psLsElem_latched − k` residual closes the partial-run strand; the zero-participation arm
  returns at the coalesce edge and writes both latches so a later cancel returns 0. The most carefully closed
  arithmetic in the set.
- **Forwarding/RAW at line+bitmap granularity** with the intra-uop guard at exactly two sites (one rule replaces v1's
  AMO self-skip, HD-2 and C-1).
- **Mark-and-drain squash** (one cycle, parallel marks, credits move with slots) removes the ordered sequence, the
  `≤4` bound and the enqueue rollback; it composes with `rdy()` backpressure instead of a done-gate.
- **`sq_snap` pre-own-reserve** provably empties the AMO forward window (proof, not assertion).
- **Cflow/bank geometry** is physically sound and the split law is an equality with adversarial cases.
- **Replay search + NSQ holder** is a coherent replacement for the ORB: youngest in-window victim with `canWB` clear,
  whole-run replay-free, fresh reservation at re-promotion ("two closed lives"), site-1-class RAW re-fire at re-STA.

### 6.3 What is genuinely missing in the ORB elimination (beyond "owed")

1. **NSQ release semantics vs "commit pointer passes".** Parent §2/§3.6: entries release when `psq_cmt_ptr` passes.
   The commit pointer is a *fold over currently-PSQ-resident entries*; a parked store waiting for credits is by
   definition **not** PSQ-resident, so a head store can **hold the pointer at itself**, and the release rule then
   cannot fire. The set's "the head case dissolves by waiting" argument is about *retire*, not *NSQ release*.
   **This is deadlock-shaped and unaddressed.**
2. **`psq_resv_ptr` retreat floor = commit pointer** (PSQ §2/§3.0). If the waiter sits *at* the commit pointer (the
   non-strict assert allows it) and the pointer is stalled by that store, the reservation pointer pins at the waiter
   and **no younger store may schedule** (IQ gate). Break condition not stated.
3. **`eorn` has no Block home** (§4.2); recovery is "drain-pop only, `+1` per pop, capped at the allowance". A stream
   of `write_addr` failures with no pops (all entries blocked on TLB) monotonically debits it to 0 and closes
   admission. "Saturating at zero" prevents underflow, not starvation.
4. **Credit conservation across replay + re-promotion** is claimed ("two closed lives") but the invariant
   `0 ≤ free_credits ≤ PSQSize + ORBSize` is asserted while replay-free returns the whole latched run *and* the replay
   takes a fresh reservation at re-promotion. The ordering between mutator 5's payment and the re-promotion take is not
   stated (or make them one atomic edge).

Items 1–2 I would treat as **blocking for implementation** (deadlock-shaped), not merely "owed proofs".

### 6.4 Smaller functional observations

- **NC/device one-shot vs squash.** Block I11 says the pass "can no longer be squashed mid-access", yet LoadUnit
  §3.4 row 1 kills any pass in the marked range. The reconciliation is the selection gate (it cannot be mid-access
  before the head) — true, but only *after* issue; state it explicitly.
- **`tlbi_sync_comp` vs a held response.** A stale entry held by G-16 still counts stale; the mark clears on the fresh
  result, while a killed pass's response is *dropped* by PSQ §3.9. Consistent, but the drop-vs-clear interaction is
  split across PSQ §3.9 / LRQ §3.5 / Parent §3.4 — one sentence would close it.
- **`canWB` is head-only** (C-E02) yet PSQ §2 keeps `canWB` on every entry where non-heads "are never set and never
  read". Harmless but redundant: index one bit per VSQ, or state it is a convenience alias.

### 6.5 Violations of the set's own invariants (mechanical)

| Invariant | Violation(s) |
|---|---|
| `I2` — no local constants; all in §2 | `eorn`/`IORN` (PSQ §2/§3.0, **absent from Block §2**); `fu_real_complete` `W` "value TBD"; MB beat bound "assumed"; `EpochW`/`TLBTxnN` "config n" with no §2 value |
| `I5` — ≤1 call/interface/cycle | `write_data`'s bound had to be corrected by prose ("1 call" → `storeDataPorts + VStoreDataPorts`): the invariant is asserted, not constructed |
| `I8` — red tests first / named paths exist | 241 distinct `test_*.py` names; **1 file exists**. Block §0 I8 states the status honestly (PENDING) but §7's census reads as if met. Two directory conventions coexist (`o3-block-tests/LSQv2/` vs `LSQv2_<Block>/`) |
| `I20` — no exit-path clears | Two documented exceptions (`psLsElem_latched` un-cleared at cancel; `entries[i].retired` un-cleared at free). Sound, but the doctrine's blanket claim is not literally true — list the exceptions |
| §7 sweep (c) — declared widths = used widths | `VSQ §1` re-derives `m = VsIdxW + 2`, `n`, `e` — numerically equal to Block §2's `VSQIdW` row, but it is exactly the "second statement of a width" the sweep bans |
| Gate 2 — W-row ↔ callee payload equality | Self-declared red; three edges have no W-row (C-9) |
| Test-row homing (U-T01) | 23 of 272 rows have no home cite and no mechanism-resolved §3 home; 5 "shape-stated". Self-declared |

---

## 7. Why the gates did not catch §2 (method finding)

1. **Gate 1 is marker proximity, not rule identity.** A `[g-*]` counts CLOSED if `CLOSED`/`RULED`/a strike is near it
   — which is why a file can keep a struck sentence next to a live one (C-5, C-6, C-8 pass Gate 1).
2. **Gate 2 checks W-row payload sets, not prose** — it cannot see "the walk keys on `rob_idx`" against a port
   without `rob_idx` (C-1).
3. **Gate 3 is an id/section census** — it cannot see two homes for one mechanism (C-2), because both homes are
   correctly section-identified.
4. **Gate 4 checks token co-occurrence, not semantic agreement.** The M4 failure it was built for ("homes right,
   wrong row carried it") has the same shape as C-1/C-2/C-7 — and it still passes them, because the tokens do
   co-occur in each home.

**Recommendation (cheap, high value):** a **"contradiction-pair" register** — (rule id, allowed homes, forbidden
duplicates) — and a Gate-4 assertion that the rule's canonical phrasing appears in exactly one home and **in no other
file as a present-tense statement**. That is the mechanical form of the single-home law the set already claims.

---

## 8. Prioritized action list

**P0 — before any further implementation or review (textual, cheap):**
1. C-1 retire key; C-2 IO/device head-hold home; C-3 zero-participation wording.
2. Delete the stale sentences: C-4, C-5, C-6, C-7.
3. C-8 W-row count from the table; C-9 add the three W-rows (or scope Gate 2 explicitly).
4. Publish `eorn`/`IORN` in Block §2 (or delete the threshold rule).

**P1 — architecture sign-off (needs rulings, not edits):**
5. §6.1: gate-only **or** prove the ring bound; strengthen the RAW/RAR release-on-stale-target rule.
6. §6.3 #1/#2: NSQ release and `psq_resv_ptr` retreat — a non-cyclic form, or discharge.
7. §4.2: move the three undischarged obligations (drain liveness, NSQ depth, EORN) into Block §8 as explicit
   *blocking* entries.
8. D1/D2: decide the frontier-family merge (it determines how many sites change on the next liveness ruling).

**P2 — the editorial pass (one dedicated session, no new rulings):**
9. Rule-sheet extraction + `## A. Superseded` appendix per file (§3.3).
10. Apply the §5 merges, starting with D1, D4, D5, D6 (highest churn).
11. Retire the inert-field surface with one negative test.
12. Turn I8's status into a hard Block §8 entry.

**P3 — validation:**
13. Create the 15 `o3-block-tests/LSQv2_<Block>/` dirs with at least the §6 gate tests per block; I8 is presently
    *unmeetable*, so no mechanism in this set has ever been exercised.

---

## 9. Explicitly not confirmed (for the next reviewer)

- Whether the PSQ/VSQ retire-walk + commit-pointer composition deadlocks **in practice** — §6.3 #1/#2 are structural
  arguments from the stated rules; I did not simulate.
- Whether `PSQCredits` transiently exceeds its init bound across replay-free + re-promotion (§6.3 #4) — the ordering
  statement may exist in a PSQ §3.1 sub-paragraph I read only partially.
- RAR/RAW/LRQ internal arithmetic (hash widths, delayed-write visibility, the 3-stage RAW pipeline) — read only at
  interface level **[partial coverage]**.
- StoreSet predictor tables and strict decay — §0/§1/§3 openings only **[partial coverage]**.
- The exact `VLoadPorts` accept-bound derivation and the MB beat bound ("assumed") — flagged, not resolved.
- No consistency check against the CL code (`pymtl3/o3/lsq_v2/`), by design (spec review). Per `IMPORTANT.md`,
  code/spec divergence is a code bug; but the converse — code proving the spec implementable — was not used as
  evidence here.

---

## 10. Summary judgments

- **Consistent?** Not yet — 9 live contradictions, all of one repairable class.
- **Clear?** No — the normative layer is not separable from amendment archaeology. Largest readability defect and the
  cause of most consistency defects.
- **Self-contained?** For construction yes; for deadlock-freedom **no**, by the set's own admission.
- **Duplicated/redundant?** Systematically yes: 10 rule clusters with 4–9 normative homes; 3 design-level
  near-duplicates (visibility/retire_ready, st_addr_ready/visibility, data_ready/drain), of which the first two are
  extensionally equal or dominated and should be folded.
- **Architecture sound?** Yes, with three material risks (no-alias assert circularity; NSQ/reservation liveness cycle;
  zero-participation carve-out proliferation) and one process risk (unvalidated: 1 test file for 241 obligations).
- **Functionally correct?** Unknown and currently unknowable: the red-tests-first gate is unmet and Gate 2 is
  self-declared red. The *design* is credible; the *evidence* is absent.

---

# Part II — Round-2 deep dive (re-verification + additional findings, 2026-11-01)

This part re-checks every Part-I point against the text (with exact quotes), then records **12 further
findings** found by (a) reading the previously-skimmed regions at mechanism level and (b) adversarial reading of the
newest ADR-0044 mechanisms against the M1 vacuity argument. Two Part-I items are **upgraded to contradictions**
(C-11, C-12); one Part-I item is **sharpened** (6.1).

## 11. Re-verification of Part I (all points re-checked; none withdrawn)

| Part-I point | Re-check result |
|---|---|
| C-1 retire key | **Confirmed.** Block §3.1: port `(tid, youngest_seqnum, retire_pos)`, "*functional retire key is youngest `rob_idx`*", seqnum "*never a functional match key*"; VSQ §1.1: "*the authoritative key is `youngest_seqnum` (semantically youngest `rob_idx`)*"; VSQ §3.2 #1b: "*rob-keyed, per `youngest_seqnum`*". No `rob_idx` exists on the port. |
| C-2 IO/device head-hold | **Confirmed.** Block §0 I11/§7 G-44 attribute a local head-authorization term and list LoadUnit §3.1 #3 as a home; LoadUnit §3.3 #3 says "*NO head hold in this block*" and §3.5 repeats "NC head hold DELETED"; LRQ §1.2/§3.3 implement it as a selection predicate. |
| C-3 zero-participation "vacuously" | **Confirmed live** at Block §6.4a step 5 ("*satisfies this gate VACUOUSLY*") with the contradicting amendment immediately beneath. |
| C-4 stale uop-record free | **Confirmed live** at Block §6.4a step 2 vs §2.6/§8 (record eliminated, SQ-Q19). |
| C-5 `NSQSize` both struck and asserted | **Confirmed** in Block §7's single "Sizing equalities" bullet. |
| C-6 ORB residue in Block §6.7 | **Confirmed**, three live mentions ("PSQ/ORB entry", "LRQ/PSQ/ORB"). |
| C-7 MB C-F04 vs signal-only | **Confirmed**: the C-F04 "PRODUCER EDGE" paragraph is live, immediately above the 2026-10-26 signal-only consolidation. |
| C-8 W-row census count | **Confirmed and measured**: Parent says 46 and "38 → 45", Block says 45, the table contains **47** rows (W1a–W1g=7; W2/W2a; W3–W17; W18/W18a/W18b/W19/W19b/W20/W4a/W4b/W21–W25; W26–W34). |
| C-9 `write_resolved_addr` unrowed | **Confirmed** (LRQ §1.1: "*the parent's W-table carries no W# for it*"). |
| D1–D10 duplication | **Confirmed**; two more clusters found → D11/D12 below. |
| 6.1 no-alias assert | **Sharpened into contradiction C-12** (below). |
| 6.3 #1–#4 liveness/accounting | **Confirmed and extended** by N-1 and N-9 (below). |
| §4.2 `eorn` absent from Block §2 | **Confirmed** (0 hits in Block, 4 in PSQ). |
| §4.2 I8 "1 test file for 241 obligations" | **Confirmed** (`o3-block-tests/LSQv2/` holds only `conftest.py`, `pytest.ini`, `test_w0_frozen_ports.py`). |

**Two Part-I claims I would word more carefully (not withdrawn):**

- *"Three design-level near-duplicates"* (§5.1) is right for `visibility`/`retire_ready` and `st_addr_ready`/
  `visibility`; `data_ready`/`drain` is a genuine relaxation, not a duplicate (Part I already said so — keep the
  distinction if this is used as a work list).
- *"~⅓ of the text is archaeology"* is an impression; the **measured** facts are the `~~`/`STRUCK` counts and total
  size, which stand on their own.

## 12. New findings

### N-1 [BLOCKING] The newest fold (`psq_cmt_ptr`) re-opens the M1 vacuity — in the commit gate

Block I4/I18 and PSQ §3.4 document at length why a **pre-STA** store must HOLd rather than pass: with zero cflows,
"all cflows PSQ-resident ∧ check complete" is an **empty-set universal** and reads TRUE; `sta_done` exists solely to
stop that. ADR 0044 then added two *new* folds over the same per-entry universe, and **neither carries `sta_done`**:

- `psq_cmt_ptr` — PSQ §3.8: "*it advances only over entries whose cflows are all **currently** PSQ-resident, or
  drained; stale/Nacked entries **hold** it, replay-limbo entries **hold** it, partial runs **hold** it; zero-cflow
  placeholders and barriers pass it vacuously*". A **pre-STA store** is: not stale, not Nacked, not replay-limbo, not
  a partial run, **not drained**, and has zero cflows ⇒ every term passes ⇒ **the commit pointer advances past it**.
- `psq_resv_ptr` — "advances exactly when drain pops free credits": a pre-STA head produces no pop, so the pointer
  **cannot advance at it**, and (Parent §3.1 #2) "*any VSQ entry younger than the reservation pointer may not schedule
  in the IQ*" ⇒ **every younger store is blocked behind a store that has not even translated.**

**Why blocking.** `psq_cmt_ptr` is the **ROB commit gate** (Parent §3.4, PSQ §2, VSQ §2). Under the literal fold it
does not hold at the exact case ADR 0044 introduced it for (a store waiting on a TLB walk), so commit proceeds past
an untranslated store — the M1 failure mode, now in a different structure. Meanwhile the reservation pointer's
advance rule is the mirror-image stall. The two pointers cannot both be right: one passes the pre-STA head
incorrectly, the other pins it.

**Fix.** Add the `sta_done` conjunct to `psq_cmt_ptr` (a pre-STA entry HOLDS, exactly as §3.4's three cases say) and
give `psq_resv_ptr` a non-drain advance source for the entries it has already promoted/admitted (or state that its
advance is credit-driven and that no pre-STA entry may be its head — but then say which structure stalls first).

### N-2 [BLOCKING] Block I1 still declares the NSQ vector-only and scalar stores stalling the scalar IQ

Block §0's NSQ row, Parent §3.1 #1 and Parent §3.6 rule 1 all say ADR 0044 made the NSQ **all-store** and that scalar
stores park in it ("~~Scalar stores stall their separate scalar IQ instead.~~ **STRUCK (ADR 0044)**"). But Block I1
still reads:

> "*this conjunction is the VECTOR-STORE admission (the **NSQ is vector-only**; scalar-store admission is Parent
> §3.1 #2's scalar item — a scalar store takes `nsLsElem = 2` at the admission edge and a `free_credits` reading below
> `nsLsElem` **stalls the scalar IQ path**)*"

**Why blocking.** It is a second, incompatible scalar-store backpressure design stated as an invariant, in the block
that is the vocabulary authority. An implementer reading I1 (the invariant list) implements the struck v1 behaviour;
one reading §0/Parent implements parking. This is the tenth live contradiction and it is in the *admission* path.

**Fix.** Rewrite I1's parenthesis to the all-store form and cite Parent §3.6 rule 1.

### N-3 [MAJOR] `raw_check_settled` has no producer edge

PSQ §2 introduces a per-entry bit whose meaning is "*presented to RAW **and** the P0→P3 window has elapsed*", and
states it "*is written at the entry's check-settle edge — the `+3` the §4 latency row already declares*". But:

- the only PSQ↔RAW edges in the set are **PSQ → RAW** (`store_addr_writeback`, W4b) and **RAW → parent**
  (`violation`/`nuke_out`, W7). RAW exports **no** "check settled / P0–P3 elapsed" signal (its `§1.2` outputs and
  §8 register carry none), and there is no W-row for one;
- PSQ cannot observe RAW's pipeline depth, yet the value it needs (`+3`) is derived from **RAW §4's internals**
  (`num_w_delay = 2` + 3 stages).

So the retire gate's third conjunct has no producer: the bit is either never set (ROB head stalls forever) or set by
an undeclared PSQ-local timer that duplicates a cross-block latency constant. **Fix:** either add the RAW→PSQ settle
edge (one bit per fired slot, a W-row, and a payload) or define the bit as a PSQ-local countdown of the *declared*
RAW latency and move `num_w_delay` into Block §2 so the constant has a home.

### N-4 [MAJOR] The extended `rob_idx` age key has no carrier anywhere in the set

Block §0's predicate row rules: "*`m = ROBIdxW + 2` for `rob_idx` … the ROB key carries `e = 2` extra high bits
incremented whenever the ROB allocation pointer wraps*" (U-F25), while Block §2 declares `ROBIdxW` "**not owned here** —
the ROB's own `rob_idx` width (core-config parameter)". Every consumer of the wrap-aware compare is in the LSQ:
squash membership (MB §3.3, VSQ §3.3, PSQ §3.7, RAR/RAW rows), and it compares against `boundary_rob_idx`, which is
`ic_squash_rob_idx` from **Commit**. If the ROB emits only `ROBIdxW` bits, the two wrap bits must be synthesized by
the LSQ from an allocation pointer it never sees — impossible. This is the same class as C-1 (a key whose producer is
outside the set), and it is *newer*: U-F25 was ruled 2026-10-27 and only the predicate row records it.

**Fix.** Make the extended key an explicit Commit/ROB output (and add it to the "declared not-owned" rows with its
producer named), or state that squash membership runs at `ROBIdxW` with a named no-wrap window and that MB's
`is_not_before(rob_idx, …)` is *not* wrap-aware (contradicting its current wording).

### N-5 [MAJOR] Eight width rows are missing, including three functional keys

Set-wide occurrence counts (all files, all contexts): `VAddrW` 0, `PAddrW` 0, `UopIdxW` 0, `SreIdW` 0,
`ClusterIdW` 0, `IQLocalIdW` 0, `SizeW` 0, `CboTypeW` 0. Yet:

- `sre_id` is a **functional key** of the anchor law (I13: the redirect anchor and the MDP training must carry the
  same `(rob_idx, sre_id)`), and it appears on `violation_signal`, RAW §1.1's `register`, RAR's entry fields;
- `uop_idx` is a **record-key component** (`uop_id`) and a port field, with `uopNum_max = 8` implying 3 bits;
- `cluster_id`/`iq_local_id` are the **IQ echo address** (W1g/W1e), i.e. they must be wide enough to name an IQ entry;
- `vaddr`/`paddr`/`line_paddr` are stored in every PSQ slot and every LRQ entry; `size` and `cbo_type` are stored in
  the PSQ slot tuple.

Block §2 says "*no `LSQv2_*` spec may define a local capacity/width constant; all reference this section*" and §7
sweep (c) claims the declared set equals the used set. It does not. **Fix:** add rows (`VAddrW`, `PAddrW`,
`LineAddrW`, `SizeW`, `CboTypeW`, `UopIdxW`, `SreIdW`, `ClusterIdW`, `IqLocalIdW`) or declare each non-owned with its
producer, as `ROBIdxW` is.

### N-6 [MAJOR] "`VSQSize` / `VLQSize` ≥ their **ROB share**" — the quantity does not exist

Block §2.6's last row reads "*`VSQSize` / `VLQSize` ≥ their ROB share (unchanged)*". "ROB share" appears nowhere
else; the ROB's size is not an LSQv2 parameter (and `ROBIdxW` is explicitly not owned). The constraint is therefore
uncheckable — and the config-sweep obligation (§7) cannot evaluate it. **Fix:** state the share as a formula over a
named ROB parameter, or delete the row and rely on the `uopNum`/credit bounds.

### N-7 [MAJOR] A second un-homed capacity: the MergeBuffer completion queue

SQ-Q24 added `state_completion_q` (MB §2) with "*depth ≤ `VLQSize` — one record per in-flight vector load uop*". It is
an operational queue holding real state (the fired completion's identity and payload), it is not in Block §2.2, and
its depth is defined by **borrowing another structure's size** — so a tier change to `VLQSize` silently resizes the
MB. This is the same `I2` violation as `eorn` (Part I §4.2) and the second instance, which suggests the rule needs a
mechanical check (every `state_*` array/queue/counter must have a §2 row).

### N-8 [MAJOR] The RAR flush boundary is stated three ways, and the interface cannot express the correct one

- Block §3.2: "*`flushAfter` from the **older (violating)** load's own PC: **the older load's result is preserved**,
  everything strictly younger is squashed*".
- Block I14: "*the squashed range is **strictly younger** than the boundary load, whose own value is written back
  unchanged*".
- RAR §3.4/§3.5: the querying load **Q** is the subject — "*the RAR check finds a **younger** released match*";
  "*payload = **Q's** rob_idx+sre_id, target = **Q's own** PC — flushAfter: **Q's own result** … is preserved*".
- Parent §3.5 fires with "the **oldest violating** load".

Under I14 the boundary is the **registered older load L** (kill everything younger than L, including Q and everything
between L and Q). Under RAR §3.5 the boundary is **Q** (kill only younger than Q). The two differ exactly on the
loads between L and Q — which is the whole point of an RAR flush. And the declared response cannot express L:

> `resp[slot] = (alloc_id: RarIdxW or None, violation: bool)`

RAR's entry table *does* store `entries[i].rob_idx` / `uop_idx` (verified), so the information exists — it is simply
not on the response, so the parent must fall back to the querying load's identity.

**Also a terminology defect:** Block calls the older load "*violating*", but RAR's own detection defines the violating
load as the **younger** querying one; the older one is the *preserved* one. One sentence should say: "boundary = the
oldest load that read the released line after its release (L); the querying load Q is the detector".

**Fix.** Add the registered entry's `(rob_idx, sre_id)` (or `lq_idx`) to the RAR response (or let RAR fire the signal
itself, as W8's wording already suggests), and state L as the boundary in Block §3.2/§I14 and Parent §3.5.

### N-9 [MEDIUM] `eorn` is a second credit pool with undefined units and 2-credits-per-pop recovery

Deeper than Part I §4.2. PSQ §2/§3.0: "*A separate counter … initialised to the over-reserve allowance, `IORN` … The
allowance is a parameter whose value equals the over-reserve depth parameter's value*"; admission "*requires
outstanding reservations under `PSQSize + eorn`*"; retreat "*debits the counter by the waiting store's outstanding
claim — … `nsLsElem` if the store never reached STA, `psLsElem_latched − k` if it did*"; recovery "*`+1` per pop,
capped at the allowance*".

Three problems: (i) "**outstanding reservations**" is never defined (reserved? allocated? both?); (ii) the counter is
a *global* constraint, but it is debited by a *per-uop residual* (`psLsElem_latched − k`) — mixing units; (iii) each
drain pop both returns one credit (`free_credits += 1`) **and** raises the admission cap by one (`eorn += 1`), so
while below the cap a single pop restores **two** units of admission headroom — a second, unverified credit pool
whose steady-state behaviour is not analysed anywhere. It also has no Block §2 home (Part I §4.2).

**Fix.** Either delete `eorn` (the `free_credits` pool already carries the over-reserve headroom; the threshold adds
nothing that `PSQCredits` does not), or define `outstanding`, give it a §2 row, and state the pop accounting as one
unit.

### N-10 [MEDIUM] "VSQ id" denotes two different widths, and `ReqTagW.idx` cannot hold the age key

- Block §2: `SQIdxW = IdxW(VSQSize)` ("the VSQ entry id"); `VSQIdW = IdxW(VSQSize) + 2` ("the VSQ id age key").
- `ReqTagW = IdxW(max(VLQSize, VSQSize)) + 2` ⇒ `idx` is **7** bits at parity.
- StoreUnit §3.1 #3 / PSQ §2: "*`idx` = the VSQ id*"; PSQ §2's ctrl row: the entry's `vsq_id` is "*the owning VSQ
  entry (the age key)*" ⇒ **9** bits.

So the tag's `idx` names a different object than the stored `vsq_id` under the same phrase. Today every consumer
matches by `tlb_hint` (ADR 0020 G-11), so the confusion is benign — but this is the exact conflation class that
produced `U-F25` and `G-33`, and any future rule that compares a tag-derived id with a stored one will be wrong.

**Fix.** Rename in prose: `idx` = the **slot id** (`SQIdxW`/`LQIdxW`); `vsq_id`/`lq_idx` stored in entries = the
**age key** (`VSQIdW`/`LQIdW`). One sentence in Block §2.1.

### N-11 [MEDIUM] MergeBuffer cites `ElemDataW` as the beat width; Block says the beat is *not* that width

MB §1.1's cflow-return-beat row: "…*riding the extended `StoreToDCacheReq`/`LoadToDCacheReq` shape (Block §2.1
`ElemDataW`/§3.4)*". Block §2.1's `ElemDataW` row: "**64** — **Scalar** store data width … **The cflow beat is NOT
this width** … the beat field is `VLENB`". A payload row that defines its width by citing the row that explicitly
denies it. **Fix:** cite the beat width symbol (which itself needs a name — it has none; another §2 gap) and delete
the `ElemDataW` cite.

### N-12 [MEDIUM] The `uopNum` decoder contract makes legal RVV instructions "illegal at decode"

Block §2.1: the contract is `LMUL × (nf+1) ≤ 8` and for widening forms `LMUL × 2 × (nf+1) ≤ 8`, and "*an instruction
whose product exceeds the field's range … is judged an **ILLEGAL INSTRUCTION at decode** … a **reject, not a
clamp***". Consequence: `LMUL = 8` with any widening form (and `LMUL = 4, nf = 1` widening, etc.) is rejected. Those
are **legal RVV instructions**. The set's own scope claims full vector memory support ("all four addressing modes",
mask/tail/`vstart`/first-fault, `EEW ∈ {8,16,32,64}`, `LMUL` "1/2/4/8 and fractions"). So the block silently narrows
the ISA and records the narrowing as a *decoder contract* rather than as an implementation limit.

**Fix.** Restate as a **configuration/scope limit**: "this implementation supports `uopNum ≤ 8`; forms exceeding it
are unsupported (raise `illegal instruction`) — an implementation limit, not an RVV legality claim", and add it to
§1's out-of-scope table with a re-entry trigger (a wider `uopNum` field).

### D11 [DUPLICATION] New cluster: the RAR/RAR-flush boundary

Stated in Block §3.2, Block I14, Block §7 (RAR test bullet), RAR §3.3/§3.4/§3.5, Parent §3.5, StoreSet §3.2. As N-8
shows, the copies **already disagree** on the boundary and the preserved result. Merge to one RAR section statement +
one response field.

### D12 [DUPLICATION] New cluster: the admission conjunction (six homes, one formula)

Block I1, Block §6.4a step 1, Parent §3.1 #2, Parent §3.6 rule 3 (its negation), VSQ §3.1 #1, PSQ §1.1
(`reserve_credits` semantics). Five of the six are consistent; **I1 is not** (N-2). One formula, one home
(Parent §3.1 #2) and five cites is the fix — and would have prevented N-2.

### C-11 [CONTRADICTION — upgraded] RAR boundary (was N-8)

Promoted to the contradiction list: three normative statements of one boundary (Block §3.2, I14, RAR §3.5) plus a
response payload that cannot carry the boundary I14 requires. This is the **eleventh** live contradiction and, like
C-1, an interface-level one.

### C-12 [CONTRADICTION — upgraded] The ring-distance bound is simultaneously "implied by construction" and "not closable by any sizing argument"

- Block I19: "*the live entries form a contiguous allocation window of length ≤ `VSQSize`, so that window … is the
  structural bound the assert states … **it is asserted as-is and is not relaxed** by the wider key*" — i.e. the bound
  follows from construction.
- Block §2.2's VSQ tier row: "***Must be re-checked against I19's ring-distance bound** `VSQSize > (max surviving
  dispatch-to-dealloc span)`*" — i.e. it must be verified per configuration, so it does **not** follow from
  construction.
- VSQ §3.3b(iii): "*the allocated window is **not** credit-bounded and can approach `VSQSize` in a FENCE-dominated
  stream … **no sizing argument closes this class** … the honest boundary statement is `min(VSQSize, whatever the
  credit term plus the placeholder coupling actually admits)`*" — i.e. the bound is **not** implied.

Three homes of one rule, two of which deny the third's claim. Since this is the no-aliasing pillar for every VSQ-id
age compare, the contradiction is load-bearing. **Fix (as Part I §6.1):** pick *gate-only* (delete the assert and the
"structural bound" prose, keep the liveness gate as the mechanism) or *assert-plus-proof* (state the missing premise
that bounds the placeholder window, e.g. a hard cap on unconsumed placeholders, and make `VSQSize > span` a
derived inequality). Do not ship both stories.

## 13. Updated verdict and action deltas

| | Part I | Round 2 |
|---|---|---|
| Live contradictions | 9 | **12** (C-10 = N-2 scalar/NSQ; C-11 = RAR boundary; C-12 = ring-distance) |
| Blocking | 3 (C-1, C-2, C-3) | **5** (+C-10, +N-1) |
| Duplication clusters | 10 | **12** (D11 RAR boundary, D12 admission conjunction) |
| Missing §2 width/home rows | 3 items | **8 width rows + 3 capacity/threshold items** (`eorn`, `state_completion_q`, `ROB share`) |
| Architecture risks | 3 | **4** (adds: the two ADR-0044 folds `psq_cmt_ptr`/`psq_resv_ptr` are unguarded against the M1 vacuity and form a pass/stall pair) |

**Add to P0 (textual, same session):** N-2 (I1 scalar/NSQ), C-11 (RAR boundary — decide L vs Q and add the response
field), C-12 (ring-distance wording: delete one story).

**Add to P1 (rulings):** N-1 (add `sta_done` to `psq_cmt_ptr`; give `psq_resv_ptr` a non-drain advance), N-3
(RAW→PSQ settle edge **or** a PSQ-local countdown with `num_w_delay` homed in §2), N-4 (extended `rob_idx` carrier),
N-8 (RAR response identity), N-12 (LMUL support limit stated as scope).

**Add to P2 (editorial/mechanical):** N-5 (eight width rows), N-6 (`ROB share`), N-7 (`state_completion_q` §2 row),
N-9 (`eorn` units/definition or deletion), N-10 (slot id vs age key nomenclature), N-11 (beat-width symbol), D11/D12
merges. Add one mechanical check: **every `state_*` in every spec must resolve to a Block §2 row** — that single rule
catches `eorn`, `state_completion_q`, and the next one.

## 14. Residual uncertainty after round 2

- N-3 assumes RAW exports no settle signal; I verified RAW's `§1.2`/§8 by grep for `settle|complete` and found none,
  but I did not read RAW §3.3's P0–P3 pipeline line-by-line **[partial coverage]**.
- C-11's "correct" boundary (L vs Q) depends on the RAR semantics ADR 0016/0043 define outside the spec set; I have
  verified only that the **set's own three statements disagree**, which is sufficient for the finding, not for
  choosing the winner.
- N-1 assumes no other ADR-0044 text adds `sta_done` to the two new folds; the PSQ §2/§3.8 and VSQ §2 passages I read
  are the homes and contain none **[high confidence, not exhaustive]**.
- N-12: whether XiangShan itself supports `LMUL = 8` widening is not verified; the finding is about the *spec's*
  wording (illegal-at-decode vs unsupported), not about XS parity.

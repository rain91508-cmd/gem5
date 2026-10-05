# Review: LSQv2 spec-set closure — ADR 0043 + plans vs the specs at HEAD (`edcbfe4d96` → `343ccf84b6`)

**Date:** 2026-10-06 · **Commits under review:** `edcbfe4d96` ("ADR 0043 gather/scatter architecture +
Gate-2 cflow-era spec re-audit (all 15 specs)", docs-only) **plus** its follow-up `343ccf84b6`
("Gate-2 review fixes + R5/R6 rulings — LSQv2 spec set closed", docs-only).
**Question asked:** did every design change in ADR 0043 *and its related plans* reach the 15 `LSQv2_*`
specs faithfully, and is the updated spec set consistent, clear, self-contained and logically coherent?

**This is the third-generation review of this change.** `edcbfe4d96` was already reviewed twice
(`review_2026-10-05-lsqv2-gate2-cflow-spec-audit.md`, `review_2026-10-05-lsq-v2-gate2-cflow-spec-fidelity.md`),
adjudicated (`response_2026-10-05-gate2-cflow-spec-reviews.md`), and those findings are what
`343ccf84b6` claims to have applied. The specific claim under test here is the sentence in that commit:
*"All 15 LSQv2 specs are now consistent end-to-end"*, together with *"the LSQv2 spec set is closed"* and
*"Lane-A Batch-1 tests (LQSupport/VLQ/RAR/RAW) are Gate-2-clean and unblocked"*.

**Artifacts reviewed** (all under `src/cpu/pyo3/docs/`): the 15 `block_spec_cl/LSQv2_*.md`
(3 423 lines, 691 KB — read in full); `superpowers/o3_execute/adr/0043-*.md` (161 lines, the authority);
`superpowers/o3_execute/CONTEXT.md`; the three `superpowers/plans/2026-10-0{2,2,3}-plan-set-lsq-v2*.md`
(1 486 lines); `reviews/audit_2026-10-04-gate2-*` (×6), `reviews/fixlog_2026-10-05-*` (×7),
`reviews/response_2026-10-05-gate2-cflow-spec-reviews.md`, the two prior reviews, the three Phase-1
analysis reports (A/B/C), and `status.md`. The worktree is clean and HEAD's LSQv2 specs are the
`343ccf84b6` state, so this review audits the merged result, not a diff.

**Method.** Ten parallel independent auditors, each briefed to read ADR 0043 in full plus
`pyo3-debug/IMPORTANT.md` before touching a spec:
one per spec family — **Block**; **parent/support** (LSQParentCL, LQSupport, StoreSetCL,
TestbenchInjection); **PSQ/VSQ**; **store execute** (StoreUnit, MergeBuffer); **load execute** (LoadUnit,
VirtualLoadQueue); **load check** (LoadQueueRAW, LoadQueueRAR); **replay + vector** (LoadQueueReplay = the
LRQ, VectorLSQ) — plus three cross-cutting auditors: **closure verification** (did `343ccf84b6` land what
it claims, across all 15 specs), **plan-set fidelity + the open-gap register**, and a **whole-set seam
sweep** (vocabulary, W-row interfaces, parameter/width agreement, link and cross-reference integrity,
retired-term leakage, line endings). Every null search was re-run with a positive control because the UNC
mount fails silently (see the project memory on this repo's tooling); searches ran inside WSL.
The main agent then **re-derived every High finding and every reviewer disagreement from the raw files**
before recording it. Two reviewer claims were **refuted** (§4).

**Relationship to the other same-day reviews.** Three other reviews of this exact change were written into
`docs/reviews/` on 2026-10-06 by parallel sessions (`…-cflow-spec-adoption-and-coherence.md`,
`…-spec-adr0043-fidelity-coherence.md`, `…-spec-set-closure-review.md`). This document is independent of
them and differs in method: it audits **producer and consumer ends together** (a spec's mechanism is only
correct if the port that feeds it exists), and it separately verifies `343ccf84b6`'s own closure claims and
the plan/gap record layer. Where its conclusions overlap the others, the citations here are line-level; where
they conflict, §4 records what the main agent re-read in the raw files.

**Raw totals: 229 findings (40 H / 98 M / 91 L) → ≈200 distinct after merging cross-reviewer duplicates
(≈30 distinct H).** Ten H findings were reported independently by 2–4 different auditors; that convergence
is the strongest confidence signal in this report and is marked ⟂ where it applies.

---

## 1. Verdict

**The set is not closed, and it is not implementation-ready.** The two claims fail in different ways:

1. **ADR→spec translation fidelity: substantially good — ~90 %.** The closure audit ran a 114-row claim
   matrix (78 APPLIED / 9 PARTIAL / 5 NOT APPLIED) and the Block family's own fidelity matrix scored
   70 Faithful / 6 Partial / 2 Contradicts over 78 ADR rows. Rulings Q1–Q40 are, clause by clause, present
   and correctly struck where superseded: `sq_snap` = pre-own-reserve (R1), the PSQ's ownership of
   `free_credits` (R2) in the PSQ spec itself, RETIRE-vs-FREE as two named events (R4), R6's `nf = 0`
   hard-raise, the intra-uop guard, the credit-metered sizing, the AMO package C-2…C-10, TLBI
   stale-on-entry + epoch, the 13 struck mechanisms with **zero live residue**, and all 13 ADR
   "Rejected alternatives" — none silently implemented. **Every** ADR link in the set resolves (0 dead,
   verified twice with injected bogus-link controls); **CR = 0 on all 15 specs**, all three plans, the ADR
   and the review records; "docs only, no model or test changed" holds (31 files, 0 `.py`).
   The fidelity failures are **five specific rulings that did not fully cross the file boundary** (§3).
2. **Consistency, self-containment and logical coherence: does not hold.** The set fails at the **seams**
   and at the **composed-mechanism** level. The dominant defect class is not wrong prose but **unhoused
   data**: a value the ADR rules is named in the spec that must use it, but is produced by no port, stored
   in no state table, and carried by no parent W-row — so the mechanism is described perfectly and is
   nevertheless unwireable. Second class: **vacuous gates** — a frontier or free condition defined over a
   set that a placeholder / pre-STA / zero-cflow entry trivially satisfies, silently releasing exactly the
   ordering case the rule exists to hold. Third class: **liveness asserted, not implied** — the ADR's
   "Monotone; no deadlock" rests on a base case that reached no spec, and two reachable states deadlock.
   Fourth: **the retired text that survived in the file the fix wave did not visit** (R2 in LQSupport §0,
   R3 in the parent's W6 and LQSupport §1.1, R5 in RAW §0 and VLQ §3.5).
3. **A blocking gap is open while the set is declared closed.** **g-5** — a cflow is one 64 B beat
   (`banks = VLENB`, up to `VLENB` bytes), the drain port is the **frozen v1** 64-bit
   `StoreToDCacheReq.data`. This is registered as open in
   `reviews/audit_2026-10-04-gate2-consolidated.md:30`, unamended by ADR 0043 §12/§13, unresolved in every
   spec, and it makes **every** cflow drain (PSQ drain engine, vector store path, testbench responder)
   unimplementable. No fifth frozen-port extension has been approved (plan-set 1 §1.4: "Nothing else may
   move").
4. **The record-keeping no longer matches the artifacts.** ADR 0043's `## Status:` line still calls the
   R1–R4 spec edits "the outstanding spec-edit work" and never mentions §13/R5–R6; the refinement
   plan-set still says "Gate-A/B/C review fixes **in progress**"; plan-set 1 carries **zero** ADR-0043
   supersession markers on ~30 live per-flow / range / `reqNum` / `LRQ == VLQ` statements while
   spec-set §0 puts it at the **top of the authority order**; the open-gap register claims to be the
   working list at 28 IDs when the true count is **35 g-IDs / 38 open items**. Per the project's own
   iron rule (ADRs are superseded; always check the `## Status:` line first), a stale status line is not
   cosmetic — it actively misdirects the next reader.

**Recommendation: do not open Batch 1 on the current claim.** Of the four Lane-A Batch-1 files,
LQSupport and VLQ are genuinely implementable from the text; **RAR and RAW are not** (the `raw-check-complete`
fire-site set is unsatisfiable on the TLB-miss path, and the RAR registration's lifetime contradicts its own
detection law). The correct next move is one short **grill round on 6 mechanism questions** (§7), then a
single interlocking spec pass, then re-review before any code.

---

## 2. The defect classes, with the evidence that matters most

### 2.1 Unhoused data — the mechanism is ruled, described, and cannot be wired ⟂

The ADR rules a value; a spec says "consult it"; nothing produces, stores, or routes it. These are the
highest-value findings because prose-level re-auditing (which Gate 2 and both prior reviews did) cannot
catch them — they require reading the producer and consumer ends together, which is what this round did.

| # | The ruled value | Where it is consumed | What is missing | Reports |
|---|---|---|---|---|
| A | `sq_snap` | every load's RAW key (Block I17/I18) | **on no Block-declared port** — §3.5(a) retired the range echo without a replacement; §3.6 mentions it only inside the AMO-only Q-5′ bullet. LoadUnit §1.1 has it. | BLK-03 |
| B | `boundary_vsq_id` | VSQ `cancel_after`, PSQ `redirect_clean` (the whole squash fan-out) | **no producer**: the only external input is `ic_squash(squashed_num, tid, boundary_pos)`, and §3.2 order 2 says "by position" — a PSQ position, which ADR §10 retired as an age. Unwireable. | PAR-3 |
| C | the cancel increment's **amount** (`nsLsElem`) | PSQ `free_credits` (R2's fourth mutator) | `redirect_clean(tid, boundary_vsq_id)` carries no `nsLsElem`; the PSQ stores none; PSQ §3.7 / VSQ §3.3 / parent row 3 each attribute the arithmetic to the other two — a three-way circle. | PSQ-16 + PAR-2 |
| D | `mb_index` | MB scatter, `flow_fault`, the `mb_link` the LoadUnit must write at `generation_alloc` | lives on VectorLSQ's record and in the parent's W2a call; **no input port of the LoadUnit carries it**. | LD-04 |
| E | the vector uop's **shape inputs** (`vecMode`, `eew`, `vl`, `vstart`, `nsLsElem`, `vsq_id`) and the ordering marks (`ss_dep`, `aq_class`, `is_amo_half`) | StoreUnit §3.1a / LoadUnit §3.1a — i.e. **the cflow coalescing algorithm itself** | no port or read delivers them; the §3.5(a) `VecLSQUop` is a dispatch payload this block "never reads" (ADR §1). **The ADR-§1 algorithm is not executable as written.** | STX-04, LD-03, RVV-10 |
| F | the **element→cflow map** (`elem_to_cflow`) | ADR §8's per-cflow `write_data` loop | "stored on the uop record" with no write transport; the "VSQ link head" fallback needs PSQ `bank_map` reads no interface exposes; and **the cflow link head itself has no owner** (PSQ §2 says the VSQ holds it and also lists link lists as PSQ state; VSQ §2 declares no such field). | STX-06, PSQ-08 |
| G | `dest_vec_reg` | VectorLSQ's `alloc_slot` output (B-5) | no input to VectorLSQ carries it. | RVV-09 |
| H | `is_atomic` | PSQ §3.2's double-write hard assert (C-3) | neither in the `write_addr` payload nor in the ctrl state — **the assert is unevaluable**. | PSQ-15 |
| I | `is_placeholder_anchor` | `enq_alloc` payload | arrives, never defined, never stored, never distinguished from `barrier`. | PSQ-12 |
| J | `raw-check-complete` / `promoted()` / `rob_head` / the per-structure stale counts | VSQ's third retire conjunct; `C_SMF`'s and `C_FF`'s wakes; `C_SO`; `tlbi_sync_comp` | each is consumed as a published fact with **no producing port, no publication row, or a name its owner does not use**: PSQ §5 explicitly forbids the only `promoted` candidate ("no separate promote port") while the LRQ wake formula names `promoted(block_ref)`; `rob_head` is a table row with no producer; `tlbi_sync_comp` aggregates three structures with no inputs. | PSQ-11, RVV-03, PAR-11, PAR-12 |
| K | the LRQ entry's `resolved_addr` (s1 product), `rar_reg`/`early_fired` (s2 products) | replay persistence, `fu_early_complete` dedup, `C_RAR` | `generation_alloc` **requires them at the s0 birth edge**, and no later edge exists to write them. R3 moved the allocation earlier than the data that fills the entry. | RVV-05, LD-05 |
| L | `set_executed` | VSQ (the "1 of 3 conjuncts" gate) | **0 occurrences in the parent**: no W-row for the StoreUnit/VectorLSQ → VSQ edge, while VSQ §2 names two writers and asserts single-writer discipline. Also `grep uop_idx` on the whole LoadUnit file = **0**: `execute_vec_load` there omits the selector Block §3.5(a), the parent W2, VectorLSQ, StoreUnit and the TB all carry. | STX-02 + PAR claim (iv); LD-06 ⟂ CS-1 (verified by the main agent) |

### 2.2 Vacuous gates — the frontier passes the entry it exists to hold ⟂

"`st_addr_ready` = the oldest VSQ entry **(with store bytes)** not yet fully address-visible" appears at
**Block :44, LSQParentCL :134 and PSQ :193** (all three verified verbatim). ADR §10's companion (2) rules the
addr-ready frontier **holds at `barrier ∧ ¬processed`** — and a VSQ-only barrier placeholder carries **no
store bytes**, so the qualifier *is* the vacuous-pass failure the companion was written to prevent. A load
would be released past an unprocessed FENCE. `drain` (:135, "link list empty ∧ ORB-empty") has the same hole:
a zero-cflow entry satisfies it vacuously. `visibility` is handled correctly (Block :44 carries the barrier
clause), which makes the inconsistency *within one table row* rather than a design disagreement — and the
parent's own §6 test expects the barrier clause.

The same shape recurs twice more, and these two are worse because they break **R4** and **R5** outright:

- **PSQ-01 (H).** VSQ §3.2 #1a runs FREE/DEALLOC on a condition that is vacuously true for **any** entry with
  no PSQ record — every pre-STA uop and every placeholder — so `state_dealloc_ptr` passes
  `state_retire_ptr` in the first cycle after any allocation, tripping §3.2 #5's own assert and destroying
  R4's "an entry holds its slot and its VSQ-id age key until fully drained" guarantee (which is what prevents
  an in-flight load's `sq_snap` from aliasing a recycled slot). Fix: add `entry ≤ state_retire_ptr` and an
  `sta_complete` bit to the free condition.
- **PSQ-02 (H).** PSQ §3.8:195 defines `visibility` as "never passes a VSQ entry that has **any cflow** outside
  the real PSQ", and §3.4:146 defines `cflow-resident` as "every cflow holds a real PSQ entry" — both vacuously
  true for a **not-yet-STA'd or TLB-miss** store, the exact case ADR §13 R5 and Block I18 name. The same bullet
  also **drops the RAW-check-complete conjunct** that R5 puts in the condition. Effect: the published frontier
  releases a younger load's RAW registration past an invisible older store, with no nuke possible.
- **PSQ-03 (H).** PSQ §3.3 emits `block_ref` = **that entry** (`ps_idx`/`orb_idx`); the LRQ stores `block_ref` as
  a **VSQ id** (I17) and wakes on `is_not_before(drain, block_ref)`. Two id spaces joined by no rule, violating
  the PSQ's own §1:33 "`sq_phys_idx` is NOT an entry id" discipline. `C_FF`'s wake event also disagrees between
  the two ends.

### 2.3 Liveness asserted, not implied ⟂

ADR §13's invariant has three clauses: (1) the ORB has no D-Cache interface, (2) promote-oldest /
evict-youngest keeps the PSQ holding the oldest in-flight cflows, (3) **the base case — "the PSQ fills before
the ORB overflows (credits admit up to `PSQSize` before any park)"**. Clause (3) **appears in none of the 15
specs** (BLK-05), and clauses (1)–(2) are stated as conclusions rather than as enforced rules, so the ADR's
"Monotone; no deadlock" is *not implied by what the specs actually require*:

- **PSQ-04 (H).** PSQ §3.1:114 says only "allocate an entry from the free list" — two free lists, no
  preference, **no eviction branch** — and §3.6:175's evict-youngest is a "**may**". Counter-example at the
  parity config: the oldest store `S1` misses its TLB while younger stores fill the PSQ (64); `S1`'s STA then
  overflows to the ORB ⇒ not `cflow-resident` ⇒ it holds the ROB head under the amended R1 ⇒ nothing retires,
  drains, frees or swaps ⇒ credits reach 0 ⇒ **hard deadlock**. Making eviction **mandatory and
  age-compared** at allocation closes it.
- **PAR-6 (H).** NSQ liveness (§3.6 #2/#3/#6: "R1 head drain … eventually promotes every parked uop") is
  **circular**: a parked head holds no credits while younger uops keep reserving; the state
  `Σ ps_younger = PSQ + ORB` with `free = 0` is reachable and permanent, because the R5 gate plus I4 block
  younger drain. ADR §13's invariant covers ORB residency only, so it does not rescue the NSQ.
- **RVV-20 (M)** and **LD-02/RVV-01 (H)**: R1/R5's repair path also has a liveness problem — the nuke
  "replays from the LRQ entry's stored VA" while the same section **frees that entry at final completion** and
  the redirect→squash path frees it again. Both halves of the ADR collide; the repair path has no entry to
  replay from.
- **STX-03 (H).** SC × translate-Nack is unruled: `sc_rec` is recorded only on a hit, so a Nack'd SC never
  gets `sc_rec.valid`; the retry is PSQ-entry-driven with no notice back to the StoreUnit; `sc_eval` polls
  forever ⇒ ROB-head livelock. (And C-7's `PSQ-addrValid` poll has no declared read surface.)
- **PSQ-05 + RX-3 (H).** Credit **conservation** breaks in both directions: the STD-before-STA data-only ORB
  entry's credit is freed on two paths while §3.0 declares the four mutators exhaustive and "no other site
  reads or writes the counter", and with no stated decrement anywhere — over-return by 1 per early-STD uop ⇒
  inflated `free_credits` ⇒ free-list underflow. Symmetrically, **RX-2 (H)**: squashing an NSQ-parked uop
  returns `nsLsElem` credits that were **never taken** (VSQ's assert forbids recording 0) ⇒ inflation ⇒ free-list
  over-allocation. Both violate Block §7's R2 conservation assert, and PSQ §6's own
  `test_credit_owner.py` "no double increment" obligation is **unsatisfiable** against the text. This is a
  regression introduced by the M14 fix wave.

### 2.4 The retired text that survived in the untouched file ⟂

R2/R3/R5 each landed in the file the fixlog visited and missed a sibling that states the same rule. This is
the exact failure mode a per-family audit produces, and three of these were confirmed by two independent
auditors **and re-read verbatim by the main agent**:

- **R2 — LQSupport §0:18** (and header :12): "The `PSQCredits` counter arithmetic … **lives in the parent**
  (LSQParentCL §2/§3.1)" — the rule R2 deleted, citing the row R2 deleted (`LSQParentCL:83`
  "~~`state_psq_credits`~~ … **DELETED**"), in the **same file** whose §1.1a:38 and §5:130 state the opposite.
  *(CL-01 + PAR-5.)*
- **R3 — parent W6:57** and **LQSupport §1.1:32**: W6 labels the LRQ's birth edge as `enqueue(cflow, cause, …)`
  — the edge R3 designates as the **replay re-enqueue only** — and **no `generation_alloc` row exists in
  W1–W18**, while LQSupport still says "allocation happens at load **s2/s3**, one per pipeline pass". The LRQ
  spec itself notes the parent "must add the generation edge". The wiring authority therefore still states the
  pre-R3 birth point. *(CL-02 + PAR-1 + RVV-16 + LD routing — four auditors.)*
- **R5 — RAW §0:21** and **VLQ §3.5:117**: RAW's §0 I17 bullet still states the release test as
  `is_not_before(st_addr_ready_frontier, sq_snap)` four lines below its own :19 R5 bullet that says that form
  is "replaced, not supplemented", and against :56 which demotes that frontier to "diagnostic/status read
  only". VLQ:117 independently re-states "all older store addresses are ready". **Error mode = release too
  early = a missed store-to-load violation — precisely the bug R5 was ruled to close**, so "every superseded
  term now clears" does not hold. *(LCK-04 + CL-03 + CS-2 + LD-33 — four auditors.)*
- **M4 — `tlb_walk_done`'s carrier shape** is a third, contradictory form: the parent publishes a monotone
  **epoch LEVEL** (`state_tlb_walk_epoch`, §2:86) with a consumer-side `stale_epoch` latch, while the LRQ
  §1.2:53 calls it an "epoch/event **pulse**", LRQ §3.2:123 wakes on `tlb_hint_id ∈ tlb_walk_done` (a
  set-membership test on a scalar, with no `stale_epoch` field in LRQ §2), and ADR §11 + Block §3.6:324 +
  CONTEXT:728 all say "pulse". The testbench was already aligned, so **the `C_TM` wake is currently not
  evaluable**. *(CL-04 + RVV-02 + PAR-13 — three auditors.)*
- **The `raw-check-complete` fire-site set is unsatisfiable on the ordinary TLB-miss path ⟂ (H).** A store
  cflow that is Nacked or staled *straight to the PSQ* has **neither** of StoreUnit §1.2's two declared fire
  sites (STA-s1, PSQ promotion), so `raw-check-complete` never becomes true: under the amended R1 the ROB head
  is held forever, and the real PA never queries RAW ⇒ a missed violation. RAW's `tlb_miss` field and §3.3 #4's
  suppression are producer-less dead logic; "re-executed fires normally" has no producer. Three auditors
  converge (LCK-01, PLN-01, and the PSQ's PSQ-17 "no exactly-once-per-entry guard on an evict→re-promote").
  **This needs a third, ruled fire site** (deferred / post-Nack completion, once-per-(cflow, epoch), with a
  `has_exception` carve-out) — it is a mechanism question, not a text fix.

### 2.5 Coherence of the identity vocabulary (BLK-01, H) — the one that must be fixed first

`LSQv2_Block_Spec.md` defines the per-uop identity **two incompatible ways inside one §0 table**, and one of
the two self-declares as "the ONE definition":

| form | sites |
|---|---|
| `(rob_idx, uopIdx)` | header :24, §0 `Uop` :34, §3.5(a) #3 :298 ("the `uop_id` of §0"), :310 |
| `uop_id := (entry_id, uop_idx)` | §0 :41, §4 row 13 :352, §6.4 :450, §6.4a :458, §8 struck table :548 |

These are different **key spaces**: `rob_idx` names the instruction (D-1=B), `entry_id` is the uop's own
VSQ/VLQ slot. :298 enumerates the records that key on it (the VectorLSQ uop record, `vstd[]`, `sta_acked`,
`std_trigger_delivered`, `elem_to_cflow`, MB completion arbitration) and :528 declares this file "the
vocabulary authority" for exactly these spellings — so the authority contradicts itself on the first spelling
it is authoritative for, and siblings split along the line it was meant to close
(VectorLSQ/VSQ/StoreUnit on `entry_id`; MergeBuffer on `rob_idx`; VSQ :77 cites "Block §0's one definition"
for a form Block §0 also denies). Provenance: `fixlog_2026-10-05-gateABC-block.md` introduced **both** forms
in one pass (its H4 row and its H5 row) and left the choice as an unresolved **Flag #1** that lives only in
the fixlog, so nothing in the spec tells a reader which governs. **Every other fix in this review is cheaper
if this one lands first**, because the seams audit cannot check `(rob_idx, uop_idx)` joins against
`(entry_id, uop_idx)` while both are "correct".

A closely related H is **BLK-02**: §3.1's "frozen-vs-extended (B-6/M18/M10)" note at :220 puts the ADR's
vector operand set on `execute_load`/`execute_store_addr` — two **frozen v1** scalar ports — naming the wrong
ports (ADR §1 and §3.5(a) :307–308 say `execute_vec_load`/`execute_vec_store`), contradicting §3.1's own table
(:226/:227 carry none of the six fields), contradicting :253 ("vector execute ports: **not v1-frozen**"),
dropping `old_vd`, adding `barrier` to the STA payload, and appending `uop_idx` to scalar ports where a scalar
access is one uop. An implementer who reads §3.1 — the section that *defines* the frozen-interface promise —
would extend two frozen v1 ports instead of building the two new vector ports.

---

## 3. Fidelity: the five rulings that did not fully cross the file boundary

| Ruling | Where it landed | Where it did not | Severity |
|---|---|---|---|
| **§12 R2** — the PSQ owns `free_credits`, the parent holds no credit FF | PSQ §2/§3.0 (fully and correctly — "no residual parent-owns text"), parent §2:83 struck, LQSupport §1.1a:38 and §5:130 | **LQSupport §0:18 + header :12** still state parent ownership | H |
| **§12 R3** — LRQ allocates at **generation**; s3 `enqueue` is replay re-enqueue only; hard raise moves to generation; `free_count ≥ k` atomic prealloc | LRQ §0:27 / §1.1:36-37 / §3.1:97 / §3.2, LoadUnit:75 ("**This edge never allocates**") | **parent W6:57** (no `generation_alloc` row in W1–W18; `enqueue` used as the birth name), **LQSupport §1.1:32** ("allocation happens at load s2/s3") | H |
| **§13 R5** — the load's RAW registration **and** release key on the visibility condition, subsuming addr-ready | LoadUnit (row 6b struck with a correct note; row 5's D-Cache park correctly retained), RAW §1.3/§3.1/§3.2, parent §3.4:136 (with an explicit R5 SUPERSESSION note) | **RAW §0:21**, **VLQ §3.5:117**, **PSQ §3.8:195 / §3.4:146** (vacuous + missing the check conjunct) | H |
| **§13 R1 amendment** — retire = executed ∧ cflows PSQ-resident ∧ RAW-check-complete | parent **W12:63 and §3.3:124 both carry all three conjuncts** (verified verbatim), VSQ §3.2 #1b, PSQ §3.4, with the placeholder carve-out stated | StoreUnit §3.4/§1.3's SC poll half; VSQ §0/§3.2's framing sentences and parent §0:16 / §7:216 keep a one-conjunct gloss | M (sweep incompleteness, not a wrong rule) |
| **§12 R4** — RETIRE vs FREE/DEALLOC as two named events | VSQ (the pre-fix "clear `allocated` at retire" text is **genuinely gone**; the two pointers exist) | **the free condition is vacuous** (PSQ-01, §2.2 above) and **no parent W12/§3.3 text names the two pointers** or attributes the frontier advance (PAR-15) | H |

Two further fidelity notes on the authority side, which the specs cannot fix:
**ADR §2 still rules** the VectorLSQ uop record "frees at loop-end ∧ all-STA-acked", although C1-2 was
adjudicated CONFIRMED and struck from the specs (`Block :352` now says STA-complete ∧ STD-trigger-delivered) —
neither §12 nor §13 amends §2, so the declared authority still prescribes the wrong free condition (BLK
routing #9, PSQ-33/§8). And **ADR 0043 never revisited ADR 0022's response tag under cflovs**: the LoadUnit
routes translate/D-Cache responses by `idx = lq_idx`, which cannot discriminate between the concurrent cflovs
of one vector uop that Block §6 requires to complete **out of order** — an aliasing/wrong-data hole the ADR is
silent on (LD-01, H). Both belong in the grill, not in a spec edit.

---

## 4. Reviewer claims the main agent **refuted** (recorded so nobody re-litigates them)

1. *"`LSQParentCL` §3.4's publication row still describes `visibility_frontier` as the load-completion gate
   (I18, F1-1/H8) — the owner spec still asserts the gate R5 deleted."* **Not true at HEAD.** Line 136 was
   read: the row is re-scoped to "**the RAW registration/release key (R5, ADR 0043 §13)**" and carries an
   explicit "**R5 SUPERSESSION:** the former 'load-completion gate' / LoadUnit row-6b park is **struck**" with
   the replacement hold named (program order + the RAW nuke). The claim came from a stale `fixlog` line, not
   the spec. **Verdict: `343ccf84b6`'s "§3.4 visibility row re-scoped" is APPLIED.**
2. *"W12 / §3.3 still say 'R1's per-uop executed-gate' — one conjunct, contradicting the amendment."*
   **Not true at HEAD.** W12:63 and §3.3:124 both read "**AMENDED (R5, ADR §13): executed ∧ cflows-PSQ-resident
   ∧ RAW-check-complete**", with the placeholder exception explained rather than glossed. **Verdict: APPLIED.**
   The residual is narrower and real: the **§0:16 and §7:216 changelog** sentences still carry the one-conjunct
   shorthand (M), and there is **no `set_executed` W-row at all** (H, §2.1-L).
3. *"§0's 'parked uop holds its entry' referents are ambiguous."* **The commit's own claim holds.** Exactly
   three occurrences remain (MergeBuffer:111 inside "the load's R2/R3 mirror", VLQ:86, VLQ:175) and all three
   are the still-valid **fault-park**; 25 `row[- ]6b` hits and every visibility-park hit are struck or
   re-scoped notes; 9/9 `executed-gate` hits carry the amendment. The other 79 live `park` hits are four
   unrelated legitimate mechanisms (NSQ parking, ORB residency, the retained row-5 D-Cache park,
   `C_RAR`/`C_RAW`).
4. *"Plan-set §0's 'CRLF = 0 on every new file' is unsatisfiable — no repo doc satisfies it."* **No longer
   true for this set**: `tr -cd '\r' | wc -c` = **0** on all 15 specs, all three plans, the ADR and the review
   records. (This project memory is now stale and has been corrected.)

---

## 5. Consistency, clarity, self-containment — the qualitative read

**Consistency (weak at the seams, strong within files).** All 15 specs are individually well-formed; the
defects live between them. Concretely: `RarIdxW`/`RawIdxW` are **not homed** in Block §2 while Block §3 claims
absolutely that "no local `IdxW` line exists" — false for six files that each carry `XIdxW = ceil(log2(…))`
(CS-4/CL-07, L); `VLQ` still uses the deprecated `LqIdxW` (CS-5); StoreSet declares its own constants
(`SSITEntries = 1024`, `LFSTEntries = 64`, `strictResetPeriod`, `SQSize`, `StoreSetEnable`/`LFSTEnable`) that
Block §2 — the declared **single source** — does not carry (PAR-17, CS-11, PLN-08, M); `ldWbPtr` vs
`ld_wb_ptr` with no alias (CS-6); `raw-check-complete` vs the consumer's `check_complete` (CS-8, PSQ
routing-7); bare vs `_frontier`-suffixed frontier names set-wide (CS-9, LCK-13); four spellings of one key
space in Block alone with no alias declaration (BLK-20); `uopNum`'s §2.1 formula reaching 64 against
`uopNum_max = 8` sizing three capacity parameters, with the reconciling RVV `LMUL × (nf+1) ≤ 8` constraint
stated nowhere (BLK-07, M — and the fixlog recorded it only outside the spec body).
**The W-row audit is the systematic version of this and it found orphans on both sides**: W14 names a phantom
port `wakeup(sq_idx)` against a callee declared `mdp_wakeup(tid, sq_idxs ≤ DependentBroadcastWidth)` and cites
Block §6.3, which never mentions the LFST wake (PAR-7); W1 omits B-10's `VecUopEntries` admission term and has
no `alloc_store` row though StoreSet pins the LFST update to W1 (PAR-9); §1.2a claims "every cross-child read"
while missing four documented reads (PAR-10); no W-row carries PSQ `write_data` while PSQ §1.1 cites
"(W2/W4)" and W4 lists only `write_addr` (PSQ-18); no parent row for `generation_alloc` (R3) or `set_executed`
(R1-amended). TestbenchInjection §4 #4 requires observables that are on **no declared status surface** (PAR-19).

**Clarity (good) and self-containment (the weakest axis).** Prose quality is high and the supersession
apparatus is used consistently — every strikethrough carries the correct ADR section, the parent's §7 changelog
is an unusually honest record of what moved, and the Block §0 concept table is the right design. What breaks
self-containment is **citation debt**: the specs explain themselves by pointing at review artefacts the reader
is not expected to have — `(H4/C1-1)`, `(M18)`, `[g-5]`, `[g-R5-facts]`, "Review A M5 confirmed…",
"Wave-1 audit placed…", `F-32`, "the **eleven** v2 sub-blocks" (there are fourteen). PSQ-33 states this
plainly for both store-queue files: a reader cannot tell whether a rule is settled design or an open flag
without opening four review documents. Three findings-ID lists are renumbered relative to the ADR they cite
(BLK-16, the "six companions"), and `is_not_before` is used normatively in Block §0/§6.3 with **no definition
and no named home** anywhere in the set (BLK-15) — the single most-used predicate in the ordering rules.
The Block §3.6 publication-table enumeration is stale against the parent's §3.4 (omits `sq_empty`, calls
`tlb_walk_done` a pulse) in the file that declares itself the vocabulary authority (CS-3). Dangling internal
refs exist (`§8.1/§8.2/§8.4` — BLK-10), one broken code span sits inside normative config text (BLK-12), a
duplicated sentence in §2's preamble (BLK-11), and a live "must add … in its own pass" **TODO at HEAD** in
LRQ §0 (RVV-16). A "spec set closed" state should have zero of these four classes.

**Logical coherence — the honest summary.** The architecture is sound; the *documentation of its composition*
is not. Read individually, each spec's mechanism follows the ADR. Read as a system, three composed properties
that the ADR claims are **not currently derivable from the specs**: (i) **no-deadlock** (§2.3 — the base case
never landed and two reachable states deadlock); (ii) **credit conservation** (§2.3 — over-returned on the
early-STD path, returned-never-taken on the NSQ-squash path, and the fourth mutator's amount is unobtainable);
(iii) **ordering soundness** (§2.2 + §2.4 — three vacuous gates, an unsatisfiable `raw-check-complete`, and two
release rules still keyed on the superseded addr-ready test, whose shared error mode is a **missed
store-to-load violation**). Two of these (i, iii) are exactly what the R1 amendment traded away when it made
an ORB-resident store hold the ROB head, so they are not incidental typos — they are the cost of the ruling
that was never finished.

---

## 6. The record-keeping layer

| Artifact | Claim at HEAD | Reality | Verdict |
|---|---|---|---|
| `adr/0043-*.md:3` | "R1–R4 … the **outstanding** spec-edit work"; no mention of §13 | §12 + §13 both applied by `343ccf84b6` | **STALE** (and `IMPORTANT.md` tells readers to trust this line first) |
| `plans/2026-10-03-…-refinement.md:3` | "Gate-A/B/C review fixes **in progress**", "(its §12 carries R1–R4)" | fixes applied; §13 exists | **STALE** |
| `plans/2026-10-02-plan-set-lsq-v2.md:4` | "GRILL RESOLVED rounds 1–5" | ~30 live per-flow / range / `reqNum` / `LRQ == VLQ` / ADR-0041 statements carry **zero** supersession markers, while the spec-set plan puts this file **first in the authority order** | **MOST STALE** (implementers' stated input) |
| `plans/2026-10-02-…-spec-set.md:8/13` | "Authoring not started (Q9 = HOLD)", "no deferred items" | 15 specs written, three gates run, an S4 wave needed | **STALE** |
| `reviews/audit_2026-10-04-gate2-consolidated.md` | "the working open list (**28 IDs**)"; g-8 tombstoned; 5 retracted claims | the tombstone and the 5 retractions **hold**; but the R5/R6 and gateABC waves opened **12 IDs that exist only in the specs** (`g-5a`, `g-16`…`g-19b`, `g-V10`, `g-P4`, `g-R5-facts`, `g-dealloc-source`, `g-V4-adjacent`, `S1a`) plus 2 ID-less contradictions and `F-32` | **UNRECONCILED — true list is 35 g-IDs / 38 open items.** 6 of the registered 28 are now resolved-in-text (`g-14`, `g-15`, `g-V2`, `g-V5`, `g-P2`, `g-P3`); 23 remain open |
| `fixlog_2026-10-05-gateABC-consolidated.md:39/51-56` | certifies "LoadUnit §3.4 **row 6b consume** … F1-1 closed" and "two ruling items remain" | both re-verified independently; but the first certification is against the **pre-fix** text | **STALE** |
| `docs/status.md` | records the 10-06 "NOT impl-ready" verdict, newest-first | the "spec set closed" / "Lane-A unblocked" sentences are never walked back; `Last updated:` lags a day | **PARTIAL** |
| Headline gaps | — | **g-5 OPEN/blocking** (§1.3); **g-6** UQ high-side `memoryType` OPEN (M); **g-10** `barrier_processed` setter — port exists, producer unrouted (partially answered); **g-11** `sc_released` — effectively retired, residual flagged in PSQ; **g-V6** Q40 re-write-vs-skip OPEN — **the ADR's "Q40 ratified" overclaims**; **g-L11** `C_FF` wake key OPEN but correctly flagged as a conservative drain-keyed form (not a contradiction) | 6 named, **all still open** |
| `docs/block_spec_cl/` E2 addendum | Block §8 asserts a "DTLBProbeCL E2 addendum" (C-10's owner) | **that addendum does not exist** | **H** — a ruling whose owner file is absent (PLN-06) |

**Batch/lane readiness, stated plainly.** Per the plans, Batch-1 is an LSQParentCL walking skeleton, not four
test files. Of the "Gate-2-clean and unblocked" Lane-A four: **LQSupport** — implementable (one stale §0
sentence aside); **VLQ** — implementable; **RAR** — **blocked** (its `deq_not_block` law requires the
registration to outlive load completion, while LRQ §3.2a/§3.1 frees `rar_reg` "with the entry" — a **missed
`flushAfter`**; three auditors converge, both specs' own §8 open-item lists say "None"); **RAW** — **blocked**
pending the fire-site ruling (§2.4) and the `store_addr_writeback` bound (LCK-03: `≤ MaxFlowNum` = 16 is below
the merged worst case of 2 scalar + 16 vector + promotion = 18+ on a "1 call/cycle" port, so a dropped
store-cflow query = a missed violation; the `343ccf84b6` "bound fix" is incomplete).

---

## 7. Recommended next actions, in order

**Grill round (6 mechanism questions — these are rulings, not edits).**
1. **The third `raw-check-complete` fire site** for a post-Nack / post-TLBI store cflow: once-per-(cflow,
   epoch), with the `has_exception` carve-out. Closes LCK-01 / PLN-01 / PSQ-17 and the `g-R5-facts` carrier;
   unblocks RAW and the retire lane.
2. **g-5 / the store-beat payload** — either approve a 5th frozen-port extension (E5: beat payload + byte-key
   set) or re-rule the drain as `VLENB/8` sub-beats. This also settles `g-5a`, `g-18`, and STX-07's
   `write_data` call-count conflict (SU §4 can emit 5 calls/cycle vs PSQ's bound of 3 vs Block I5's one-call
   rule).
3. **RAR registration lifetime owner** — the registration must outlive the LRQ entry, or the RAR law changes.
   Decide which structure owns it and fix ADR §6a's "rides the entry" wording.
4. **R1-amendment liveness, finished**: make eviction **mandatory and age-compared** at ORB allocation
   (kills PSQ-04's counter-example), state the ADR §13 base case (clause 3) in Block I18 + PSQ §0, and rule
   the **NSQ-park** liveness separately (PAR-6 — the ADR's invariant does not cover it).
5. **`uop_id`** — adopt `uop_id := (entry_id, uop_idx)` as the record key and state that the *execute-port*
   addressing pair is `(rob_idx, uop_idx)`, resolved through the VSQ/VLQ `*_id_of()` lookup. Then the
   `(rob_idx, uop_idx)` carrier is declared on the load side too (the load analogue of
   `vsq_id_of(rob_idx, uop_idx)` is declared nowhere).
6. **Credit conservation as one arithmetic**: the early-STD data-only ORB entry's debit, the NSQ-squash
   cancel's never-taken return, `redirect_clean`'s missing amount and `boundary_vsq_id`'s producer, and
   `free_credits ≥ 0` / `≤ PSQSize + ORBSize` as a single asserted invariant. (A DRAM of four findings.)

**Then a single interlocking spec pass** for: the four surviving-retired-text sites (§2.4); the three vacuous
gates (§2.2) by adopting Block §0 I18's wording verbatim in PSQ §3.8 and adding the barrier clause to
`st_addr_ready`/`drain` at all three sites; the §2.1 unhoused-data band (D/E/F/J/L are the implementation-
blocking ones); the R3 `generation_alloc` and R1-amendment `set_executed` **W-rows** plus the `tlb_walk_done`
carrier shape across parent/LRQ/ADR/Block/CONTEXT; PSQ-01/02/03; the LoadUnit `execute_vec_load` `uop_idx`
and `idx = lq_idx` response-tag question; MergeBuffer's `rob_idx`-keyed stale-arrival filter (STX-01: a
sibling with the same `rob_idx` can inherit a freed slot's late beats ⇒ silent gather corruption); the
`C_TM`/`C_SMF`/`C_FF` wake producers; and StoreUnit's SC × Nack ruling.
**Then the record-keeping layer** (§6): four status lines, the reconciled 38-item gap register, ADR §2's
record-free sentence, the missing DTLBProbeCL E2 addendum, and `status.md`'s walk-back.
**Then re-review before code.** Do not start Batch 1 on the current claim.

**What to keep in mind about effort allocation:** ~10 % of this round's findings are text, ~30 % are
record/status, and **~60 % are end-to-end mechanism questions that only a producer+consumer read can find.**
Two rounds of prose re-audit (Gate 2's 220 rows, then the two prior reviews' 44 findings) each improved
fidelity without catching a single one of the eleven "unhoused data" defects — because the audit unit was the
file and the defect lives in the seam. The next audit cycle's unit should be the **W-row**.

---

## 8. What genuinely holds (so the architect can trust the parts that are solid)

Verified independently, several by two or three auditors plus the main agent: `st_data_ready_vec` retired
with a note and no surviving consumer; `born-vec_inactive` and the Q-2(b) marker-bundle deleted with H1's
`vec_inactive` no-op-pop class; `paddr2`/`memory_type2`/`set_can_wb_range`/per-flow ranges/`numLsElem`/
`AtomicsUnit` bypass/`LRQ == VLQ`/the VLD-NSQ — **all 13 struck mechanisms have zero live residue**; the
pre-R4 "clear `allocated` at retire" is gone; `sq_snap` = pre-own-reserve is exact where it matters
(VSQ §3.3a, Block §3.5(a), LoadUnit §1.1, parent); the three R1-amended conjuncts are present in VSQ §3.2 #1b
and PSQ §3.4 **and** in the parent's W12/§3.3; R2 is correctly and completely applied **inside the PSQ spec**;
`set_can_wb`/`redirect_clean`/`reserve_credits`/`forward_query`/`mark_stale`/`retire_walk`/`cancel_after`/
`set_executed` agree on both ends where they are declared; all parameter names/values agree with Block §2;
§6.3's R1 pre-own-reserve proof is complete with both preconditions stated; the `field_idx`/`chunk_idx`,
"keep-window" and `seqnum`-ban fixes `343ccf84b6` claims are genuinely present; **0 dead ADR links set-wide**;
**CR = 0 everywhere**; H12's split verdict landed on **both** halves (`RAW:84` struck, `RAW:102` kept,
`RAW:70` defined, `RAW:141` tested); neither overstated finding was implemented (Review A's "Block §7 has ZERO
LFST" correctly left `clear_lfst` in place); all 13 Rejected alternatives stayed rejected; R6's hard-raise sits
at VectorLSQ §3.1 #1 with the "nf = 0 in the payload is the normal non-segment flag" clarification so it is
not misread; the flow-count/cflow coalescing geometry (`banks = VLENB`, `bankaddr = log2(64/VLENB)`, one beat
per cflow, worst case = the flow count, line-membership coalescing, the 64 B-line-never-crosses-a-4 K-page
argument) is stated correctly and symmetrically on both sides, and `psLsElem ≤ nsLsElem` is provable from it.

---

## 9. Appendix — reviewer coverage and the raw reports

| Auditor | Files (lines) | Findings H/M/L | Notes |
|---|---|---|---|
| Block | `LSQv2_Block_Spec.md` (573) | 2 / 7 / 11 | 78-row ADR fidelity matrix: 70 F, 6 P, 2 C |
| Parent/support | `LSQParentCL` (226), `LQSupport` (151), `StoreSetCL` (181), `TestbenchInjection` (105) | 6 / 15 / 7 | includes the W-row seam audit |
| PSQ/VSQ | `PhysicalStoreQueue` (277), `VirtualStoreQueue` (232) | 5 / 14 / 15 | 65-row fidelity matrix; R1/R4/liveness interlock |
| Store execute | `StoreUnit` (266), `MergeBuffer` (184) | 3 / 6 / 9 (+2 H, 4 M routed) | |
| Load execute | `LoadUnit` (281), `VirtualLoadQueue` (191) | 6 / 16 / 12 | R3/R5 interaction, unhoused `mb_index`/shape inputs |
| Load check | `LoadQueueRAW` (170), `LoadQueueRAR` (164) | 4 / 7 / 2 | |
| Replay + vector | `LoadQueueReplay` = the LRQ (217), `VectorLSQ` (205) | 6 / 14 / 11 | |
| Closure verification | claim matrix over all 15 specs + 7 fixlogs + the response doc | 5 / 6 / 7 | **114 rows: 78 APPLIED, 9 PARTIAL, 5 NOT APPLIED**; re-ran every mechanical claim |
| Plan-set fidelity + gap register | 3 plans (1 486), ADR Consequences, the 6 audit tables, the 3 analysis reports | 3 / 11 / 8 | audited every "closes X" claim; reconciled register |
| Whole-set seam sweep | all 15 specs, cross-spec only | 0 / 2 / 9 | vocabulary uniformity **passed** for `uop_id`-as-spelling, `sq_phys_idx`, `sq_snap`; line endings, links, cross-refs and parameter values all passed |

**Coverage:** all 15 `LSQv2_*` specs were read in full by an owner; 9 of 15 were additionally read by a second
auditor for a cross-cutting axis. Not covered by any auditor: the `pymtl3/o3/lsq_v2/` implementation (none
exists yet — correct, this is a spec set), the sibling block specs outside the LSQ (`ReadOperand`,
`WriteBack`, `Scoreboard`) except where an LSQ spec names them as the other end of a seam, and the
XiangShan behavioural source (`xiangshan-lsq-spec.md`) — so every finding here is spec-vs-ADR or spec-vs-spec,
never spec-vs-silicon.

Per-family reports (raw reviewer output, incl. the fidelity matrices and full quotes; superseded by this
document wherever they disagree with §4): `reviews/lsqv2-closure-2026-10-06/`. One caveat about that
evidence base: the replay + vector auditor hit a resource limit part-way through writing its file, so
`replayvec.md` is complete through its fidelity matrix and its 31 findings but thin in its routing and
"checked and clean" sections — its findings are all reflected above, but treat its clean-list as unmeasured.

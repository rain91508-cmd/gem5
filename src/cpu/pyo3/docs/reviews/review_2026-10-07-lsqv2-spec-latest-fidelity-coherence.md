# Review: LSQv2 spec set — latest-state fidelity + coherence (2026-10-07)

**Scope.** Complete, independent document review of the LSQv2 spec set at HEAD
(`27a31556db`), covering the five-pass + round-3 delta (`a0da9105fa..HEAD`:
`fc69d93e7c` Pass-1 ADR §20 ten grill rulings; `4df5fa3018` Pass-2 six §20 MECH
rulings applied; `f745c2b718` Pass-3 register sweep + B1 predicate fix;
`e8cf02c66b` Pass-4/5 record layer + compliance; `0bd8fafca9` five-pass delivery
status; `2e499f92a4` four open items resolved; `77613e7e57` six-review
verification + ranking; `9b18d78759` verification fixes + uops[]/ls_insts[]
restructure; `8f43ddc00f` nine pending grill rulings; `27a31556db` round-3
verification + fixes) against the design authority **ADR 0043**
(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`,
Status: **Accepted**, 9 sections: §1–§11 · R1–R4 (§12) · R5/R6 (§13) ·
G-1…G-13 + amendments (§14) · R1–R5 (§15) · `[g-*]` grill (§16–§17) · three
closings (§18) · two finals (§19) · **the 2026-10-07 six-review grill — eight
rulings + two authority reconciliations (§20)**) and the related **plan-set**
`docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`.

**Method.** Coordinator + four independent worker agents (Q1a: §20 M1–M6 + B1;
Q1b: remaining §20 rulings + nine grill rulings + round-3 + 10-06
re-verification; Q2: consistency hunt; Q3/Q4: coherence + closure/record
integrity), all docs-only. Spec-first methodology per
`.trae/skills/pyo3-debug/IMPORTANT.md`; ADR supersession checked (ADR 0043
Accepted/live; ADR 0041's PSQ-slot placeholder shape superseded for pure
placeholders; ADR 0042 positions-as-age-keys live). The 10-06 review
`review_2026-10-06-lsqv2-spec-latest-fidelity-coherence.md` (state at
`a0da9105fa`: 3 HIGH + 10 MEDIUM + ~14 LOW + carried-over M-3/M-7/M-8, and a
FALSE "ZERO OPEN FLAGS" claim) was used **only as a verification checklist** —
every verdict below was re-derived from ADR 0043 and re-confirmed by direct
grep at HEAD. Reviewed at HEAD `27a31556db`; the working tree held no tracked
modifications during the review.

---

## Headline verdicts

- **Q1 — Fidelity: FAITHFUL, with qualifications.** Every §20 ruling (M1–M6,
  the W4a/W4b + ORBSize + UnalignQueue + id-disambiguation reconciliations, the
  structural rulings), the nine pending grill rulings, and round-3's 2 rulings
  have normative spec homes, correctly stated — with **4 PARTIALs**: the W4a/W4b
  attribution (ADR §17:195 never struck; StoreUnit:9 internally contradicts its
  own §1.2), the R4 ring-distance (VSQ:138 keeps the withdrawn "128 vs 64
  headroom" derivation as live text), the UnalignQueue tombstone (three false
  `grep = 0` attestations survive against the §20 closing-note ruling), plus 2
  stale-text defects outside the named homes (RAW §0:19 missing the `sta_done`
  conjunct; three PSQ sentences asserting store-side `is_frag1` is dead).
- **Q2 — Consistency: substantially consistent; no HIGHs.** The entire 10-06
  contradiction set is resolved (all FIXED, two LOW residuals). New from the
  five passes: **1 MEDIUM** (`write_addr` `slot` list-typed at producer/carrier
  vs tuple-typed at the PSQ callee) and **5 LOWs**. The `is_before`/`is_after`
  layer is fully consistent set-wide; **zero** "STILL OPEN" presentations remain.
- **Q3 — Coherence: all 3 chains HOLD** (R4 with an honestly-registered
  residual). **The open-items register is genuinely clean: 0 genuinely-open
  items, 0 stale presentations** — the "ZERO OPEN FLAGS" claim, FALSE as a
  textual claim at `eabc1d9e62`, is now TRUE. The g-21/g-22 collisions, g-P1,
  and g-14 are all resolved with proper records.
- **Q4 — Closure: substantially justified, with one unverifiable count.** The
  five-pass claims verify end-to-end (the 4 registered items, their resolution,
  the six-review verification + ranking, round-3's 2 rulings). The "9 residues"
  count in `27a31556db`'s title **cannot be reconciled** with its own record
  (which enumerates 6). ADR §19's CORRECTED notes are accurate; the `grep = 0`
  attestations are deleted; SUPERSEDED markers are in place.

**Defect counts (new): 0 HIGH · 7 MEDIUM · 5 LOW.** The two most
correctness-relevant are the Q1a MEDIUMs (RAW §0:19, PSQ §3.9:237) — each
contradicts a correctness-hole closure. All three 10-06 HIGHs (H-A/H-B/H-C)
and the carried-over M-3/M-7/M-8 are confirmed FIXED.

---

## Part A — Fidelity map (new §20 rulings) + 10-06 defect re-verification

### A.1 §20 M1–M6 — all FAITHFUL at named homes

| Ruling | Homes verified |
|---|---|
| **M1** pre-STA vacuity → `sta_done` conjunct | Block §0:45–46 (fact rows), PSQ §2:77 / §3.1:130,132 / §3.4:52,161,164–165, parent §3.4:151–152; G-3 drained-escape not conflated |
| **M2** `reserve_credits` keyed `(tid, [(vsq_id, nsLsElem)])` | PSQ §1.1:39 / §2:69 / §3.0:122 / §3.7:124,220,285,288; VSQ §1.1:36,78; parent W1; §12 R2 stands; ADR §15 R1 carries an explicit "AMENDED by §20 M2" note |
| **M3** placeholder free edge (two triggers) | VSQ §3.2 #1a:17 / §3.6 #4:197; PSQ §3.5:196 (`uop_drained` not overloaded) |
| **M4** shape tuple on both execute ports | Block §3.5(a):268, LoadUnit §1.1:59, StoreUnit §1.1:16, VectorLSQ §1.1:47; "role discharged" claims corrected at all three sites; G-11 preserved |
| **M5** `is_frag1` as line index | StoreUnit §3.1 #3:66 / §3.6 #2:116; Block §2.1 `g-frag1` row; "two translates across cycles" |
| **M6** `write_addr` per-cflow | PSQ §1.1:40 (exact payload, one slot/call, bound, first-call credit release + latches); §3.1:132,134; `[g-5-adjacent]` STRUCK; StoreUnit §3.1a/§3.2; Block §2.3 |

### A.2 §20 reconciliations

| Ruling | Verdict |
|---|---|
| W4a/W4b attribution | **PARTIAL (MEDIUM)** — spec homes correct (parent §1.2b, StoreUnit §1.2:281,283, PSQ, VSQ §8), but **ADR §17:195 still reads live** ("the PSQ's two RAW-fire port owners are g-16's") while §20:227 claims it "is struck"; and **StoreUnit:9 internally contradicts** its own §1.2 (ADRs-carried bullet attributes both fires to g-16/W4a) |
| ORBSize (`= PSQSize/4`; rationale vs size) | **FAITHFUL** — ADR §2.3:31, Block §2.2/§2.3/§2.4/§2.6 (tier-invariant claim struck; liveness bound `PSQCredits ≥ MaxFlowNum`) |
| UnalignQueue tombstone | **PARTIAL (MEDIUM)** — ADR §7/§11/§14 G-13 markers landed; specs have zero live UQ mechanism mentions (all 62 hits are tombstone contexts); but the §20 closing-note ruling to **delete** `grep = 0` attestations was incompletely applied — false attestations survive at Block:573, StoreUnit:241, MergeBuffer:217 |
| Case-collision ids (`G-n` vs `g-n`) | **FAITHFUL** — standing rule at ADR:230; Status arithmetic corrected (54) |

### A.3 §20 structural rulings — all FAITHFUL

`mdp_wakeup` → `vsq_ids` (parent W14:69, LRQ §1.2:46, StoreSetCL §1.2:56
normative) · uops[]→`ls_insts[rob_idx]` split (VectorLSQ:70; IQ-entry
requirement; `VecUopEntries` deleted; `elem_to_cflow` per-entry in PSQ/ORB
buffer) · `xlate_epoch` stored on PSQ entry (PSQ:107, §3.9 reads it) ·
`stale_count[tid]`/`has_stale[tid]` export (PSQ:54; parent W16:71 aggregates
both) · link list explicit (`link_next` PSQ:106, `link_head` PSQ:73/VSQ:80,
`vsq_id` as parent pointer) · `entries[i].fault` kept with producer
(VSQ:82/:134) · `mark_store_addr_ready(vsq_id)` (StoreSetCL:48; `ssid`
deleted incl. `execute_store_addr`) · NSQ head priority (parent:112, closes
`[g-P11]`) · LRQ `scheduled` at generation/cleared at s3 fate (Replay:31) ·
MergeBuffer `has_exec_context` only + loser re-arbitrates (MergeBuffer:20,70,71,99,148,158)
· R4 ring-distance enumeration + lemmas land (VSQ §3.3b:173,174; ASSERT at :157;
`[ring-distance-sizing]` residual at §8:319; headroom derivation withdrawn at
(iii)) — **PARTIAL only for the VSQ:138 residue** (see Part B) ·
`nuke_out(store_vsq_id)` (RAW §1.1:56/§3.4:118, StoreSetCL §3.2 #0, parent W7:62)
· `write_data(tid, entry_id, byte_lanes, data)` (PSQ §1.1:41 authoritative;
StoreUnit's three callers adopt it).

### A.4 Nine pending grill rulings (`8f43ddc00f`) — 8 FAITHFUL, 1 PARTIAL

xlate_epoch · stale_count export · link list · `entries[i].fault` ·
`mark_store_addr_ready` · NSQ head priority · LRQ scheduled · MergeBuffer
has_mask — all FAITHFUL (items 7–14 above). R4 ring-distance — PARTIAL
(VSQ:138 residue).

### A.5 Round-3 (`27a31556db`) — 2 rulings FAITHFUL; residues FIXED

`nuke_out` re-key and `write_data` signature both FAITHFUL. All round-3
residues verified FIXED (elem_to_cflow STOREUNIT builder, load-side beat shape
TB:127, 7-file banner §1.2→§1.2b, dangling PSQ §3.1a refs, "ORB never
translates" vs W4a, `ls_insts[]` admission term BLK-09, CONTEXT:801 heading,
PSQ frontier-fact walk + VLQ §5 cross-ref, PSQ:270, 7 bare §1.2 banners, parent
W-row census + W6 clause). **LOW:** Block §7:693's "re-measured" counts are
stale at HEAD (claims 2/19/7 for `hasException`/`has_exception`/VSQ; actual
1/20/10; sum 78 vs 82).

### A.6 B1 predicate fix — FAITHFUL; H-A closed

Block:58 (the set's ONLY definition): `is_before(a,b) ≡ 0 < ((b−a) mod 2·N) < N`
— corrected direction; `is_after(a,b) := is_before(b,a)` — defined. RAW:23
restates the corrected form and defers. Zero inverted spellings set-wide; all
~30 call sites use the `(frontier, reference)` convention; the single `is_after`
use (RAR:86) is in the VLQ space per the row's Space paragraph.

### A.7 10-06 defect re-verification

| 10-06 defect | Verdict at HEAD |
|---|---|
| H-A `is_before` inversion | **FIXED** (B1, §A.6) |
| H-B RAR g-P3 age key | **FIXED** — RAR:19 now "violation age key is the registered entry's `lq_idx`" |
| H-C `execute_vec_load` shapes | **FIXED** — all four sites carry the 16-arg form (10-arg g-L15 + 6-arg M4 shape): Parent W2:55, VectorLSQ:47, LoadUnit:59, Block §3.5(a):268 |
| M-3 `write_data` arity | **FIXED** (superseded by ruling; all callers verified) |
| M-7 RAW dangling `lrq_idx` | **FIXED** — RAW:77 marks the fields "register (only)" |
| M-8 ADR §13:128 stale G-6 | **FIXED** — struck phrasing removed from §13 |
| 10-06 MEDIUMs (M-A, M-E–M-J) | **All FIXED** (M-I/M-J with LOW residuals: Parent:245's re-homed test row; RAW:37's Widths bullet) |
| 10-06 LOWs | **All FIXED** (g-7/g-9/g-10/g-14/g-P4 stale-OPENs, PSQ:261, g-V8 caller-half, VLQ residuals, Block L10) |

---

## Part B — Consistency defects (new)

### MEDIUM (7)

**B-1 — RAW §0:19 retains the exact pre-M1 R5 sentence, without the `sta_done`
conjunct.** The producer (PSQ) and publisher (parent) are correct, but the
consumer's governing prose still reads "an addr-unknown store has NO PSQ entry
yet … *outside the PSQ*, exactly like an ORB-resident store: one condition
covers **both**" with the formula `entry.psq_resident ∧ entry.raw_check_complete
∨ entry.drained` — the sentence M1 falsified. `grep -c sta_done` in the RAW
spec = 0. **Correctness-relevant:** a reader implementing RAW registration from
RAW §0 reproduces the unrecoverable pre-STA stale-read M1 closed.

**B-2 — Three PSQ sentences assert store-side `is_frag1` is dead/never-set,
contradicting M5.** §0 ADRs-carried:9 ("store-side `is_frag1` is dead — R4"),
§3.6:266 ("`is_frag1` is LOAD-ONLY … every store `translate_req` presents
`is_frag1 = 0`"), **§3.9:237** ("the store side never sets `is_frag1`" — inside
the entry-driven re-issue **tag construction**). Under M5 a high-line
`translate_req`, including a PSQ-entry-driven re-issue, must present
`is_frag1=1`; a model built from §3.9's tag form re-opens the
indistinguishability M5 closed on the re-issue path. **Correctness-relevant.**

**B-3 — StoreUnit:9 (ADRs-carried bullet) contradicts the same file's §1.2 on
W4a/W4b.** §0 still says "the PSQ's two RAW-fire port owners are `g-16`'s —
`W4a` again, §1.2"; §1.2:281,283 correctly attribute both fires to `W4b`.
Same "fixes that stop one file short" class the five passes were meant to end.

**B-4 — ADR §17:195 was never struck.** §20:227 rules the sentence ("the PSQ's
two RAW-fire port owners are g-16's") struck; it still reads live in the
authority document itself — the ADR contradicts its own §20.

**B-5 — VSQ:138 keeps the withdrawn "128 vs 64 headroom" derivation as live
text.** "`VSQSize = 128` vs `PSQSize = 64` gives 2× headroom, and the in-order
fast drain keeps the tail short" — exactly the credit-arithmetic derivation
§20 withdrew at §3.3b(iii), two pages later in the same file.

**B-6 — False `grep = 0` attestations survive against the §20 closing-note
ruling.** Block:573 ("`grep UnalignQueue` in live code = 0" — false, 62 hits
set-wide, 13 in this file), StoreUnit:241 (same claim in `test_misaligned_scalar.py`
— false, 19 hits in that file), MergeBuffer:217 ("zero references to the deleted
UQ structure" — false, 3 hits, and they are §8 register rows). The closing note
ruled these **deleted rather than re-certified**; the deletion was incomplete.

**B-7 — `write_addr` `slot` is list-typed at producer/carrier, tuple-typed at
callee.** StoreUnit:67 and Parent:58 (W4) declare
`slot: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch,
has_exception, cbo_class, is_sc)]`; PSQ:40 declares `slot: (…)` (single tuple).
All three rows' prose says "ONE slot per call" (M6); the `[...]` brackets are
residues of the pre-M6 single-call list-payload inference M6 superseded.
Wire-type disagreement on a normative port; M6's faithful form is PSQ:40's.

### LOW (5)

**L-1 — RAW:118 drops `valid` from `nuke_out` in the §3.4 restatement.**
:56: `(valid, load_rob_idx, load_sre_id, load_pc, store_vsq_id)`; :118:
"`nuke_out` carries `(load_rob_idx, load_sre_id, load_pc, store_vsq_id)`".
ADR §20 and §1.1 include `valid`.

**L-2 — Five sites still name the deleted `uops[]` record as the shape/config
home** (LU:16, StoreU:16, StoreU:54, TB:67, TB:168), e.g. StoreU:54: "the
VectorLSQ `uops[]` record is freed at this very accept … the shape's role is
discharged at the accept". Post-§20 the record is `ls_insts[rob_idx]`
(per-instruction, freed at the **last** sibling's accept — VLSQ:138,
Replay:205), so "freed at this very accept" is also over-broad for non-last
siblings. Normative port shapes are correct everywhere; only explanatory prose
is stale. (`VecUopEntries` and uop-level `elem_to_cflow`: fully clean.)

**L-3 — Parent:245's row lacks the re-homed test obligation.** ADR §19
(corrected 2026-10-07) moved the `test_backward_bus_sq.py` obligation to the
parent's `test_status_aggregation.py` row with the boundary assertion
`publish == 0 ⟺ rdy() refuses a scalar store`; the assertion is not in the row
(though the contract itself is stated at Parent:258).

**L-4 — RAW:37's Widths bullet still lists `rob_idx` among "the age keys."**
`rob_idx` is not an age key post-G-1 (RAW:76: "NOT the age operand"; P0 =
`sq_snap`/`vsq_id` pair).

**L-5 — Block §7:693's "re-measured" counts are stale at HEAD**
(`hasException` 2→1, `has_exception` 20 not 19, VSQ 10 not 7; sum 82 not 78).

---

## Part C — Coherence + open-items register

### The three load-bearing chains — all HOLD

**Chain 1 — AMO-DRAIN non-deadlock: HOLD.** `sq_snap` sampled pre-own-reserve
(ADR §12 R1; VSQ §3.3a); dispatch allocates the SQ half first (Block §3.6
Q-5′), so the AMO's own half lands at `vsq_id ≥ sq_snap`; `C_ST`'s
`drain_frontier ≥ sq_snap` waits only for strictly-older stores — the
drain⇐RMW⇐load⇐drain cycle breaks with no new term, and the forward window
`vsq_id < sq_snap` is empty by construction. Stated identically at Block §6.3,
VSQ §3.3a, LoadUnit §3.9, RAW §0.

**Chain 2 — R1-amended liveness: HOLD.** The amended gate (VSQ §3.2 #1b:
`executed ∧ sta_done ∧ cflows-PSQ-resident ∧ RAW-check-complete`) is always
eventually satisfiable: ORB cflows reach memory only by promotion (PSQ §3.5);
promote-oldest/evict-youngest keeps the PSQ holding the oldest in-flight cflows
(PSQ §3.6) ⇒ the oldest store's cflows become PSQ-resident ⇒ retire ⇒ `canWB` ⇒
drain ⇒ free ⇒ next-oldest promotes — monotone, no deadlock. §20 M3 does not
disturb it (a placeholder's conjuncts are vacuously true; it frees on the
RETIRE edge, never holding the head for promotion). NSQ head priority
(`[g-P11]`, parent §3.1 #2) gives a parked head first claim on freed credits
with a bounded wait under in-order promotion — no starvation. The M1 `sta_done`
conjunct: pre-STA holds, but STA is StoreUnit-pipeline-driven (never retire-gated),
and the `has_exception`/NC carve-out keeps faulting stores satisfiable.

**Chain 3 — R4 no-aliasing: HOLD, with an honestly-registered residual.**
VSQ §3.3b correctly states (i) the live-reference enumeration (`sq_snap` in
LRQ/RAW entries, `block_ref` in LRQ, `ss_dep.sq_idx` in the parent Q-5′ table,
`mdp_wakeup`'s `vsq_ids`; derived compare keys excluded) and (ii) the two
pinning lemmas from existing rules (Lemma R: R1's program-ordered walk +
`canWB`-gated drain ⇒ dealloc cannot pass an unretired load's `sq_snap`;
Lemma V: release at `is_not_before(visibility_frontier, sq_snap)` with
visibility carrying `¬drained`). `< VSQSize/2` is kept as an **ASSERT**
(§3.3b:155–157), never presented as derived; the residual is registered at
VSQ §8 `[ring-distance-sizing]` as an ARCHITECT ITEM naming the
cancel-then-survive free as unpinned. **Qualifications:** the spec does not
explicitly flag the **predicted-store carriers** (`block_ref`, `ss_dep.sq_idx`)
as the second unpinned class the way ADR §20 does, and the weaker "below
`VSQSize`" bound is stated in the ADR but not the spec — the spec is less
explicit than its authority on both points.

### Open-items register audit — genuinely clean

**(i) Genuinely-open (unruled) items: 0.** Every §8 entry across all 15 specs is
CLOSED, TOMBSTONED, STRUCK, or PARTLY CLOSED with a registered architect
residual. A script scan of all §8 sections for bare `OPEN` tokens found zero
hits outside struck text or explicit "not open"/"CLOSED" context.
**(ii) Stale "open" presentations of ruled flags: 0.** No "STILL OPEN" /
live-"OPEN" presentations survive; the only "open" tokens are struck history,
an open parameterization item (`ls_insts[]` depth — a sizing parameter, not a
flag), or prose explicitly stating "not an open item".
**(iii) Id collisions and records — all resolved:** g-21 double-booked →
parent owns the surviving meaning (Parent:281; PSQ §8:357 / VSQ §8:315 record
non-use). g-22 double-booked → StoreSetCL owns it (StoreSetCL:225 CLOSED;
PSQ §8:355 renumbered). g-P1 → CLOSED by §20's register sweep as a factoring
statement (LQSupport:164). g-14 → CLOSED, three-file agreement (VSQ:308,
PSQ:347, StoreUnit:300).

**The "ZERO OPEN FLAGS" claim, FALSE as a textual claim at `eabc1d9e62`, is now
TRUE** — repaired by the Pass-3 register sweep and verified by independent
census.

---

## Part D — Record integrity (commit-message claims vs reality)

| Claim | Verdict |
|---|---|
| `0bd8fafca9` "five-pass delivery complete (gates clean, 4 items registered)" | **VERIFIED.** The 4 items: (1) `mdp_wakeup` `sq_idxs` vs `vsq_ids`; (2) `VecDispatchPorts` rename with no ADR ruling; (3) ADR §19's `test_backward_bus_sq.py` never existed; (4) plan-set Status omitting §15–§20 |
| `2e499f92a4` "resolve the four open items" | **VERIFIED.** All four confirmed resolved in text: (1) parent W14:69 `mdp_wakeup(tid, vsq_ids…)` "RULED (ADR §20)"; (2) Block:215 "It is not renamed… proposal withdrawn"; (3) ADR §19 carries the `test_status_aggregation.py` correction; (4) plan-set:3 "COMPLETE (superseded by the ADR…)" naming §15–§20 |
| `77613e7e57` "verify the six reviews… and rank them" + `9b18d78759` "fix the verification's open items" | **VERIFIED (sampled).** Ranking record exists (`verification_2026-10-07-six-reviews-addressed.md`: R2 A, R3 A, R1 A, R4 A-, R6 A-, R5 C+). The four CLASS-A fixes claimed by `9b18d78759` all verify in text (RAW:23 uninverted `is_before`; LRQ `scheduled` at generation_alloc/s3-fate; MergeBuffer `has_mask`→`has_exec_context`; uops[]→`ls_insts[]` set-wide) |
| `27a31556db` "round-3 verification + its fixes (2 rulings, 9 residues)" | **2 rulings VERIFIED** (`nuke_out`→`store_vsq_id`; `write_data` signature). **"9 residues" UNVERIFIABLE as stated:** the commit's own verification record (`verification_2026-10-07-round3-six-reviews.md` §4) enumerates **6** reviewer-items (one marked resolved), and no enumerated list of 9 residues exists in the commit message or any review record. The live residues I can verify (`[ring-distance-sizing]`, `ls_insts[]` depth, `mdp_wakeup`'s `tid` carrier, the reviews/ gap-register note, two TB harness architect items) are all honestly registered but do not sum to 9 in any documented counting |
| ADR §19's CORRECTED notes | **Accurate.** Six reviews did find ~21 live open-presentations at `eabc1d9e62` (adjudication §4.3 confirms); g-P1 closed by §20 as a factoring statement, g-14 as a register action — both check out; "an audit now finds no §8 register presenting a ruled flag as open" — confirmed by my census |
| §20 closing note: `grep = 0 / verified` attestations DELETED | **VERIFIED** (zero numeric self-attestation tokens survive; the single "ATTESTED" at parent:274 is a W-row application note) — but see B-6: the *UnalignQueue-specific* attestations the note targeted were incompletely deleted |
| SUPERSEDED.md markers | **VERIFIED.** Both `lsqv2-final-2026-10-06/SUPERSEDED.md` and `lsqv2-comprehensive-review-2026-10-06/SUPERSEDED.md` are headed "SUPERSEDED — do not cite as current", naming the pre-wave-2 commit and the two superseded claims (G-10's "VSQ computes", G-13's `xhold`) |

---

## Part E — Recommended actions (ordered)

1. **Fix the two correctness-relevant MEDIUMs:** RAW §0:19 — add the `sta_done`
   conjunct to the R5 sentence/formula (or strike it in favor of PSQ §3.8);
   PSQ §0:9 / §3.6:266 / §3.9:237 — reword to M5's line-index semantics
   (high-line `translate_req`, including re-issues, presents `is_frag1=1`).
2. **Fix the W4a/W4b residues:** strike ADR §17:195 in place; reword
   StoreUnit:9's ADRs-carried bullet to the W4b attribution.
3. **Withdraw VSQ:138's headroom sentence** (or fold it into §3.3b(iii)'s
   withdrawal); **delete or reword the three false attestations**
   (Block:573, StoreUnit:241, MergeBuffer:217) per the §20 closing-note ruling.
4. **Fix the `write_addr` slot shape:** StoreUnit:67 and Parent:58 `slot: […]`
   → `slot: (…)` to match the PSQ callee (M6).
5. **LOWs:** RAW:118 add `valid` to the `nuke_out` restatement; reword the five
   `uops[]` prose sites to `ls_insts[rob_idx]`; add the boundary assertion to
   Parent:245's row; RAW:37 drop `rob_idx` from the age-key list; correct
   Block:693's counts (1 / 20 / 10 / 82).
6. **Record hygiene:** reconcile the "9 residues" count — enumerate the 9 or
   correct the title to the documented 6; optionally name the predicted-store
   carriers as the second unpinned class in VSQ §3.3b(iii)/§8 to match ADR
   §20's explicitness.

**No defect here re-opens a settled mechanism or requires a new grill on
architecture** — the design is faithful and coherent. The work remaining is
translation hygiene (Part B), one honest count (Part D), and the two
correctness-relevant prose fixes (B-1, B-2).

---

*Reviewed at HEAD `27a31556db`. Docs-only review — no spec, model, or test file
was modified by this review, and nothing was committed.*

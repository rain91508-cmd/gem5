# Review: LSQv2 spec set — latest-state fidelity + coherence (2026-10-08)

**Scope.** Complete, independent document review of the LSQv2 spec set at HEAD
(`720fef444f`), covering the delta `9953171463..HEAD` (`47453ac276` grill and
apply 20 rulings from the five reviews + third verification gate; `1d3c55aaca`
record corrections, five-review fix pass, grill G-20..G-22; `720fef444f`
tools-only `homes_dependent_census` hardening) against the design authority
**ADR 0043**
(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`,
Status: **Accepted**, 9 sections: §1–§11 · R1–R4 (§12) · R5/R6 (§13) ·
G-1…G-13 + amendments (§14) · R1–R5 (§15) · `[g-*]` grill (§16–§17) · three
closings (§18) · two finals (§19) · **the 2026-10-07 six-review grill (§20)**,
now extended with the five-review G-1…G-22 rulings) and the related plan-set
`docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`.

**Method.** Coordinator + five independent worker agents (Q1a: new-rulings
fidelity map; Q1b: 10-07 defect re-verification; Q2: consistency hunt incl.
ReadOperand/WriteBack/DTLB/IQ cross-block edits; Q3: coherence re-derivation +
open-items register audit; Q4: record integrity), all docs-only. Spec-first
methodology per `.trae/skills/pyo3-debug/IMPORTANT.md`; ADR supersession
checked (ADR 0043 Accepted/live; ADR 0041's PSQ-slot placeholder shape
superseded for pure placeholders; ADR 0042 positions-as-age-keys live). The
10-07 review `review_2026-10-07-lsqv2-spec-latest-fidelity-coherence.md`
(state at `27a31556db`: 0 HIGH · 7 MEDIUM · 5 LOW) was used **only as a
verification checklist** — every verdict below was re-derived from ADR 0043
and re-confirmed by direct grep at HEAD. Reviewed at HEAD `720fef444f`; the
working tree held no tracked modifications during the review.

**Scope note (commit mapping).** Diff evidence shows `47453ac276` added §20
**G-1..G-20** (19 bullets; G-7/G-8 share one; G-15a/G-18a amend within their
bullets), and `1d3c55aaca` added **G-21, G-22** plus edits to G-3, G-5, G-10,
G-17 and the §12–§19 `Homes:` clauses. So **G-20 (epoch) came from
`47453ac276`**, not `1d3c55aaca` — that commit's "grill G-20..G-22" message is
loose. `720fef444f` is tools-only (verified out of spec scope).

---

## Headline verdicts

- **Q1 — Fidelity: FAITHFUL, with qualifications.** All 22 §20 G-rulings
  (G-1…G-22) have normative spec homes, correctly stated — 21 FAITHFUL, 1
  PARTIAL (G-7/G-8: the required named-owner + blocking-batch registration in
  status.md/CONTEXT.md is absent). All 7 blockers closed in spec text; the 4
  new-state items (G-11 TLB table, G-17 sizing, G-18 age key, G-19 transport)
  landed; the §12–§19 `Homes:` 0/53→53 and "101 Homes clauses" counts check
  out exactly. Qualifications: **H-A** (§15 R3's ruling body contradicts its
  own Homes), **H-B** (`kill_real_complete`'s missing IQ identity is a real,
  **unreported** gap), identifier collisions (§14 G-n vs §20 G-n; `[g-20]` vs
  `§20 G-20`), and stale counts in status.md/ADR header.
- **Q2 — Consistency: 2 HIGH · 8 MEDIUM · 7 LOW.** The headline HIGH is
  `kill_real_complete`: declared at Replay:71, routed nowhere (no W-row), and
  unformable (the LRQ entry has no `cluster_id`/`iq_local_id` fields the
  IQ-side `fu_real_complete` requires) — the fix pass itself flagged it
  "reported, not invented" but it needs an architect decision, not another
  review. The dominant defect pattern of this delta: the second commit amended
  an ADR ruling (M4's tuple) without re-running the affected prose sites.
- **Q3 — Coherence: all 3 chains HOLD** (R4 holds-with-residual, honestly
  registered). The delta added the missing pieces the 10-07 review asked for:
  the complete live-reference enumeration (5 carriers) and the two pinning
  lemmas (R, V); G-18 completes rather than supersedes R4. The open-items
  register is genuinely clean in the specs (0 live items); the 4 live register
  items in status.md are honestly described.
- **Q4 — Closure: mechanism record strong, commit-message integrity weak.**
  Gate counts (45/45), Homes counts, blocker lists, phantom-section fixes, and
  the register all verify against the files. But the messages carry five
  unverifiable claims: the "179 / 114 / 33 / 27 / 5" verification tally exists
  only in the message (the response doc tallies ~54); the cited HEAD
  `63a3f796e1` is a nonexistent object; "V4 effectively clean" has no record;
  "three B-4 residues" has no matching diff; the Block:49 "fixed" cell grew
  (5679→6349 chars, number matches nothing). The gate-hardening item is
  correctly still OPEN.

**Defect counts (new): 2 HIGH · 8 MEDIUM · 7 LOW.** 10-07 re-verification: 12
of 16 tracked items fully FIXED; B-1 (RAW §0:19 `sta_done`) and L-3
(Parent:245 test row) STILL PRESENT; L-2 partially fixed (2 of 5 `uops[]`
sites, now folded into a wider G-11 residue).

---

## Part A — Fidelity map (new §20 rulings) + 10-07 defect re-verification

### A.1 §20 G-1…G-22 — ruling → Homes table

Every ruling carries a grep-able bold `**Homes:**` clause. "✓" = home states
the ruling, correctly.

| Ruling | Verified home(s) | ✓ |
|---|---|---|
| G-1 partial-allocation cancel return (`+1`/entry + `psLsElem_latched − k`) | PSQ §2 (`psLsElem_latched` row :79), §3.0 four-mutator sentence :144, §3.7 mutator-4 third branch :242, §6 `test_redirect_clean.py` partial case :311, §7 ledger | ✓ |
| G-2 `drained` gains `sta_done` conjunct + placeholder carve-out | PSQ §1.2 fact row, §3.8 drain/visibility bullets, Parent §3.4 frontier rows, Block §0 I18 | ✓ |
| G-3 `sta_done` clears at admission edge | PSQ §2 row, §3.0, Block §0/§2.6, PSQ §6 two-occupant test, §7 ledger, VSQ §7 | ✓ |
| G-4 load-side squash keyed `(rob_idx, uop_idx)` | LRQ §3.5 :154 / §1.3 :43, RAR §3.3, RAW §3.2, LoadUnit §1.2 kill filter, MergeBuffer §3, VectorLSQ §3, Parent §3.2 fan-out, Block §6.6 :562 / §7 :615 | ✓ |
| G-5 LSQ→IQ interface declared (W1 echo + vector-port addressing) | Block §3.5(d)/§3.1 `iq_dispatch_echo`, Parent W1 `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}` :54, W2 vector ports addressing pair :55, IQ §4.6 :423–425, VectorLSQ §1.1/§3.1 | ✓ (as declared; the ruling honestly notes it was "declared and wired nowhere" until W1 carried it) |
| G-6 DTLBProbeCL E2 addendum scope-locked | DTLBProbeCL §0 tag re-spec, §1.1 `cmd∈{ld,st,atom_w}`+`epoch`+`tlb_hint` :39, §1.6 echo :85, §3.1 miss arm, §3.5 walk-drain name, `DTLBPorts=7`; Block §3.1/§3.3/§8; LRQ §3.2; LoadUnit §3.1 | ✓ |
| G-7/G-8 ReadOperand operand set + WriteBack sink owner + blocking batch | ReadOperand §3.5 :84, WriteBack §3 :63, Block §3.5(a)/§8, LoadUnit/StoreUnit/VectorLSQ §1.1, Parent W15/W2 | **PARTIAL** — homes authored, but the required "named owner + blocking batch in status.md, CONTEXT.md" registration is absent from both files |
| G-9 M5 scoped to `translate_req`; PSQ gains line-index field | PSQ §1.3/§2 (`line_idx`)/§3.9/§5/§6/§7, Parent W4a; `Block §2.3` dropped | ✓ |
| G-10 load stale re-arm on the mark; epoch = generation tag | LRQ §3.6 (both paragraphs), LoadUnit §3.10, Parent §3.4 carrier (ii) re-scoped, Block §6.7/§7, ADR §14 G-7 amended; "§20 G-10" 0→12 in LRQ, 0→5 in LoadUnit | ✓ |
| G-11/G-11a `tlb_hint` real field both ports; store TLB transaction table | Block §3.1 rows, §2.1 ReqTagW unchanged + §2 `n` param, PSQ §1.3/§2 table + full-retry + swap-update, StoreUnit §3.1/§3.2, LRQ §1.1/§3.2 (`tlb_hint_id := lrq_idx`), LoadUnit §3.1, Parent §3.4 carrier (i), DTLBProbeCL §1.1/§1.6, Block §7 tests | ✓ |
| G-12 zero-participation STORE completes vacuously | StoreUnit §3.1a/§3.3 (`set_executed`, no cflows, no `write_addr`), PSQ §3.0 credit release :142, §3.8 carve-outs (`psLsElem = 0`), VSQ §3.2 retire, Block §0/§6/§7, ADR §15 R2 amended | ✓ |
| G-13 `vl`/`vstart` instruction-level | Block §3.5(a) + :367/:526/:624/:722, LoadUnit §3.1a #1 (uop_idx term) + §1.1, MergeBuffer completion, VLQ, VectorLSQ :83, StoreUnit §3.2, ReadOperand §3.5, Parent W2, TestbenchInjection §3/§4/§5, VectorLSQ §2/§3.1, Block §7 test | ✓ |
| G-14 LRQ `free_width` = drain rate over `state_free_mask` | LQSupport §2/§1.1/§3/§6, Block §2 (`free_width` + `LRQSize % free_width == 0`), Block §7, LRQ §3.5 | ✓ |
| G-15/G-15a `squashed` narrowed to below-`vstart` case | Block §3.5(b) :393 explicit (i)/(ii) split, MergeBuffer §1/§3.4/§3.5 + port row, WriteBack §3.4, Block §7, ADR §17 g-V6 tombstone | ✓ |
| G-16 TLB txn identity outlives kill | PSQ §1.3/§2 slot-free rule, LRQ §1.1/§3.5 `lrq_idx` hold, StoreUnit §3.1/§3.2, LoadUnit §3.1/§3.2 #4, Block §7 test | ✓ |
| G-17 `LsInstEntries` + `VectorLsIqSize` | Block §2 rows :182–183 (`ceil((VectorLsIqSize+NSQSize)/2)`), §2.6, §7 tests, IQ §2.1 :52 / §9 :1278, VectorLSQ §1.2/§3.1 | ✓ |
| G-18/G-18a (n+2)-bit serial-number age key + liveness gate; assert re-based `< VSQSize` | Block §2 `VSQIdW = n+2`, §0 sign-of-subtraction `is_before`/`is_after`, I19 assert, VSQ §1.3/§3.4 + §3.3b(iii)/§8 re-scope, block_ref consumers (LRQ §3.2, RAW §3.2/§3.3, LoadUnit C_MA), StoreSet §3, RAR §3.3, Block §7 | ✓ |
| G-19 table alloc edge = StoreUnit→PSQ callee | PSQ §1.1 `alloc_tlb_txn` callee + §2 table + signature, StoreUnit §3.1 (s0 alloc) + §1.2/§3.2, Block §7 test | ✓ |
| G-20 `epoch` stamped on `translate_req`, echoed unchanged | Block §3.1 request rows + §2 `EpochW` row, DTLBProbeCL §1.1/§1.6, StoreUnit §3.1/§3.2, LoadUnit §3.1/§3.2, PSQ §2/§3.9, Parent §1.2a, Block §7 test | ✓ |
| G-21 FREE/DEALLOC follows RETIRE | VSQ §3.2 ordering note ("CAN pass" struck) + third-exit bullet, §3.3b(iii)(b), §8, StoreUnit §3.1a/§3.3, PSQ §3.8, Block §0/§7, ADR §15 R2 + §20 G-12 amended, Parent §1.2b/§3.2, VectorLSQ §2/§3.1 | ✓ |
| G-22 credit release = PSQ listener on parent W19 | PSQ §1.1 listener declaration :47 + §3.0, Parent §1.2b W19 + §3.2, StoreUnit §3.1a, Block §7 test | ✓ |

**The 7 blockers — all closed in spec text:** BLK-1 retire_ready FENCE wedge →
G-2 carve-out (PSQ §3.8, Block:49 "(with store bytes)", Parent §3.4
"retire_ready_frontier … (with store bytes — a zero-cflow placeholder is NOT a
candidate, BLK-1)"); BLK-2 partial-allocation leak → G-1 (PSQ §2/§3.0/§3.7/§6);
BLK-3 drain vacuity → G-2 (`drained = sta_done ∧ (link list empty ∧
ORB-empty)`); BLK-4 sta_done clear → G-3; BLK-5 load squash key → G-4; BLK-6
C_TM wake → G-6 (DTLBProbeCL addendum + `tlb_hint`); BLK-7 stale re-arm → G-10.
Cross-checked against the five reviews' blocker lists (V1's 3, V2's, V3's B-3,
V4's none, V5's MEDIUMs): V2's B-4 ("blocker at the scaled tier") is the one
review-labeled blocker not in the 7 — correctly excluded, the adjudication
refuted its deadlock conclusion (response §5 item 9).

**§12–§19 `Homes:` 0/53→53: EXACT** — 53 bold clauses (4+6+17+5+9+7+3+2),
every §12–§19 bullet covered; 11 spot-checks verified (R1 VSQ §3.3a, R2 PSQ
§3.0/Parent §2, R3 LRQ §1.1, R4 VSQ §3.2, R5 RAW §1.1, §14 G-1 PSQ §3.9, §14
G-4 RAR §2, §15 R1 PSQ §3.7, §15 R4 StoreUnit §2, §18 g-9 StoreSetCL §5, §19
g-7 Parent §3.4). **"101 Homes clauses": EXACT** (90 bold + 11 bare at HEAD).
**"21 rulings" counts §20-G *bullets* (21); actual rulings = 22**
(G-1…G-22). The old M1–M6 §20 rulings (six-review grill) are intact, not
clobbered.

**Fix-pass items:** G-10 at its OWN named home ✓ (LRQ 0→12, LoadUnit 0→5 —
the "ruled-but-never-applied" gap is closed); the three "unhoused facts"
housed in PSQ ✓ (`youngest_psq_record` ×2, `raw_check_settled` §2 row, ORB
entry field set declared); RAW:120's false sentence ✓ (now the 5-field
`nuke_out` with `valid`); RAR's budget ✓ (stated as contradiction, reported
for ruling — "stated, not patched" is accurate); the five phantom Homes
sections ✓ (M1's `PSQ §3.1a`, M5's `Block §2.3`, M6's `Block §2.3`, ORBSize's
"ADR §2.3 (this section)", G-10's LRQ §3.10 — all corrected in the ADR).

### A.2 10-07 defect re-verification

| 10-07 defect | Verdict at HEAD |
|---|---|
| B-1 RAW §0:19 `sta_done` conjunct | **STILL PRESENT** — `grep -c sta_done` in the RAW spec = 0; the M1 conjunct lives in Block §0:45–46 but never reached the consumer's governing prose |
| B-2 PSQ `is_frag1` dead-claims | **FIXED** — §0:9 now "store **DRAIN** always presents `is_frag1 = 0` … on a store `translate_req` the bit is the cross-line **line index**"; §3.6:292 "on the store side it is **SPLIT**"; §3.9:261 "`is_frag1` here is the cross-line LINE INDEX … NOT the 'always 0' of ADR §15 R4" |
| B-3 StoreUnit:9 W4a/W4b | **FIXED** — now "the PSQ's two RAW-fire port owners are **`W4b`**'s — NOT `g-16`'s `W4a`" |
| B-4 ADR §17:195 | **FIXED** — struck: "~~the PSQ's two RAW-fire port owners are g-16's~~ **STRUCK at §20…**" |
| B-5 VSQ:138 headroom | **FIXED** — "This ratio is a COST observation only… WITHDRAWN at §3.3b(iii)" |
| B-6 false `grep = 0` attestations | **FIXED** — all three deleted; §7 sweeps are honest semantic assertions (a)–(g) |
| B-7 `write_addr` `slot` typing | **FIXED** — all three sites tuple-typed with "ONE tuple, not a list" |
| L-1 RAW:118 `nuke_out` `valid` | **FIXED** — §3.4 restates the 5-field form with `valid` |
| L-2 five `uops[]` sites | **PARTIAL (3/5)** — LU:16 and TB fixed; StoreUnit:16/:54 still name the deleted record (folded into M-2 below) |
| L-3 Parent:245 test row | **STILL PRESENT** — 0 hits for `bc_free_sq`/`== 0 ⟺` in the row span |
| L-4 RAW:37 age keys | **FIXED** — "the **age key is `vsq_id` alone** … `rob_idx` is the oldest-select tie-break, not an age key" |
| L-5 Block §7 counts | **FIXED** (minor residual: `LqIdxW` line citations stale — "Block:143/593/689/696" vs actual 147/624/720/727) |
| 10-07 PARTIALs (W4a/W4b, ring-distance, tombstone) | **All RESOLVED** (via B-3/B-4, B-5, B-6) |

Net: **12 fully FIXED, 1 partial, 2 still present** (B-1, L-3). None regressed.

---

## Part B — Consistency defects (new)

### HIGH

**H-A — §15 R3's ruling body contradicts its own Homes.** The bullet's body
still says "update Block §2.2/§2.6" while its first sentence states "§2.3 is
the Ports section; §2.2 … carries no `DTLBPorts` row" and its Homes say
"Block §2.3/§2.6". The commit message claimed "Block §2.2 for §15 R3
(DTLBPorts is §2.3)" was fixed — the Homes were fixed, the body was not.
Record-level (the mechanism landed: Block §2.3 carries `DTLBPorts = 7`).

**H-B — `kill_real_complete` is unimplementable as specified: declared but
unrouted, with no IQ identity — and the gap is unreported.**
`LSQv2_LoadQueueReplay_SubBlock_Spec.md:71` (§1.3) declares the output
`kill_real_complete(tid, lrq_idxs ≤ LRQSize)`; §3.5 (:154) says "this
structure fires `fu_real_complete` itself on its `kill_real_complete`
output." But: zero hits for `kill_real_complete` in the Parent or Block
specs (no W-row routes it — it is not in the W1–W21 census); the LRQ entry
(§2) has no `cluster_id`/`iq_local_id` fields, while `fu_real_complete`
requires `(cluster_id, iq_local_id)` per ADR 0033 §10 and IQ's own new text
(`IQ_Block_Spec.md:427`). The LRQ cannot name the IQ entry it claims to
complete. The fix pass called this "**reported, not invented**" — but no
report note exists in LRQ §7/§8, status.md, or CONTEXT.md: the gap is open
**and** unregistered. Found independently by two workers. Needs an architect
decision, not another review cycle.

### MEDIUM

**M-1 — The M4 tuple amendment was not re-propagated: `field_idx`/`chunk_idx`
ruled on both ports, spec set disagrees.** `1d3c55aaca` amended M4's tuple to
`(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)` on **both**
ports (ADR:226 diff verified). Applied at Block:375 (store row) and StoreUnit
§1.1 — but the load-port rows lack them (Block:374 `execute_vec_load`,
LoadUnit:59 §1.1), as do the store-port spellings (Parent W2:55,
VectorLSQ:48, ReadOperand §1.4/§3.5) — contradicting Block:375, StoreUnit
§1.1, and M4. Block:377's prose is now false against the amended ruling it
cites ("**which M4's own tuple does not enumerate**" — it does; "**They ride
`execute_vec_store` alone (the load side's carrier is not ruled here**" — the
load side's carrier *was* ruled). StoreUnit:260 (§8) restates only the 6-field
shape. Per Block:377's own argument, without these fields SEGMENT/INDEXED
store addressing is uncomputable at Vector-STA; the load side has the
identical need for SEGMENT loads and no carrier. (Block:377 honestly flags
the load side as "reported, not settled" — but its two justifying claims are
factually wrong.)

**M-2 — Stale G-11 "freed at this very accept" residues (×4).**
`LSQv2_StoreUnit_SubBlock_Spec.md:16` (§0), `:54` (§1.1 row), `:260` (§8),
and `LSQv2_LSQParentCL_SubBlock_Spec.md:55` (W2) all say the VectorLSQ record
"is **freed at this very accept**". Three falsehoods each: (i) `uops[]` is
deleted (§20 re-point); (ii) G-11 is the *load* accept, not the store accept;
(iii) the re-pointed G-11 frees the per-instruction `ls_insts[rob_idx]` at
the instruction's **last** sibling's accept (LoadUnit:108, VectorLSQ:70),
never "this very accept" for a non-last sibling. Literal implementation
frees the record out from under later siblings. (Absorbs the 10-07 L-2
partial: StoreUnit:16/:54 are the same sites.)

**M-3 — Superseded M1-falsified rationale restated as live, PSQ.**
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:253`, consumer (i): "the one
condition that covers **both** the TLB-miss store and the ORB-evicted store,
**since an addr-unknown store has no PSQ entry yet and is therefore outside
the PSQ exactly like an ORB-resident one**." This is the exact claim §20 M1
falsified ("The quantifiers falsify it") — a pre-STA store is *not* "outside
the PSQ exactly like an ORB-resident one" (its facts read FALSE via the
`sta_done` conjunct, not via residency). The same paragraph's first half
correctly applies M1; its tail contradicts it.

**M-4 — Self-contradictory W4a/W4b attribution, RAW.**
`LSQv2_LoadQueueRAW_SubBlock_Spec.md:212`: "the two PSQ-side RAW-fire **port
attributions** ride **W4a**; the **deferred re-query edge itself** … is the
parent's **`W4b`**." W4a cannot be both the TLB re-issue *and* carry the two
PSQ-side RAW fires. The §20 reconciliation (PSQ:63, PSQ:92, VSQ header,
Parent:50, Parent:58) is unambiguous: W4a = DTLB re-issue only, W4b owns both
PSQ-side RAW fires, §17's "g-16 owns the two RAW fires" struck. PSQ:383
records the correction; RAW:212 was edited in this delta but says "Not this
file's to apply" — and kept the struck attribution live.

**M-5 — B-1 carried: RAW §0:19 missing the `sta_done` conjunct.**
`LSQv2_LoadQueueRAW_SubBlock_Spec.md:19` retains the exact pre-M1 R5
sentence with the formula `entry.psq_resident ∧ entry.raw_check_complete ∨
entry.drained`; `grep -c sta_done` in the RAW file = 0.
**Correctness-relevant:** a reader implementing RAW registration from RAW §0
reproduces the unrecoverable pre-STA stale-read M1 closed. (Draft fix text
exists in `docs/reviews/draft_fixes_2026-10-07-lsqv2-MEDIUMs-B1-B2.md`.)

**M-6 — Identifier collisions: §14 G-n vs §20 G-n, and `[g-20]` vs `§20
G-20`.** ~510 bare `G-n` citations in the G-1..G-13 range across specs rely
on subject context; only G-10 got an explicit ID NOTE. §-qualification
("§14 G-1", "§20 G-12") is the dominant practice (48× "§14 G-1"; 20 distinct
"§20 G-n") but no rule requires it. Separately, `[g-20]` (tombstoned closed:
Parent:281, PSQ:337, VSQ:273) is unmanaged against the new capital-G `G-20`
(epoch) — a case-insensitive search conflates them. Recommend extending the
ID NOTE pattern (or the standing §20 collision rule, which predates §20's
own G-n and covers only §14-vs-§16/17/19) to all of G-1..G-13, plus a
one-line `[g-20]`/`G-20` disambiguation note in the ADR.

**M-7 — G-7/G-8's required registration home unmet.** The ruling demands a
named owner + blocking batch in status.md and CONTEXT.md; the spec homes
(ReadOperand §3.5:84, WriteBack §3:63) are authored but the registration is
absent from both files.

**M-8 — status.md Current Focus counts stale/inconsistent.** Top entry claims
"fourteen rulings G-1…G-14" and "Homes 9→23"; the next claims "19 in total"
and "9→28" — HEAD is 22 rulings / 101 Homes clauses.

### LOW

**L-1 — Phantom section citation, WriteBack (×2).** `WriteBack_Block_Spec.md:63`
(`create_vec_load` row) and `:969` (parameter table): "`VLoadPorts` is LSQv2
Block §2.15's shared vector-dispatch budget." Block §2 has only §§2.1–2.6;
`VLoadPorts` lives at Block §2.3 (:221). Same failure class as the
phantom-Homes citations this delta claimed to fix.

**L-2 — ADR §20 M4's own problem statement is stale (in the ADR itself).**
ADR :226: "the shape lives in the VectorLSQ `uops[]` record — **which §14
G-11 frees at the very `execute_vec_load` accept that needs it**." `uops[]`
is deleted and G-11 re-pointed; the ruling and Homes are correct, but the
stated premise describes a deleted table and the old free semantics.

**L-3 — Parent:245's row lacks the re-homed test obligation.** ADR §19
(corrected 2026-10-07) moved the `test_backward_bus_sq.py` obligation to the
parent's `test_status_aggregation.py` row with the boundary assertion
`publish == 0 ⟺ rdy() refuses a scalar store`; the assertion is not in the
row (the contract itself is stated at Parent:258).

**L-4 — Block §7 `LqIdxW` line citations stale.** The "re-measured" counts
are current, but the location citations read "Block:143/593(×2)/689/696(×2)",
"VirtualLoadQueue:192" vs actual 147/624(×2)/720/727(×2), :195.

**L-5 — MergeBuffer §3.1 #1's `lq_idx`-not-in-I19 presentation is stale.**
It says "Block I19's surviving-reference enumeration … **does not list
`lq_idx`**" and flags follow-up (i) "adding `lq_idx` to Block I19's list" —
but I19 **does** list it at HEAD (Block §0:82). Follow-up (i) has landed;
MB's "FLAGGED FOR THE ARCHITECT" text is stale on that half.
Presentation-only.

**L-6 — Count drift + Block:49 cell.** "21 rulings" counts bullets, not
rulings (22); the response doc's "G-1…G-21" predates G-22. Block:49's cell is
now 6,348 chars (the "fix" added the BLK-1 carve-out text rather than
splitting it).

**L-7 — §20 header and ADR Status line stale.** Both still say "nine rulings
G-1…G-9" — §20 now holds 24 six-review bullets + 22 five-review rulings.

---

## Part C — Coherence + open-items register

### The three load-bearing chains — all HOLD

**Chain 1 — AMO-DRAIN non-deadlock via `sq_snap`: HOLDS.**
- Block §0 row 48 (`sq_snap` def): "the VSQ allocation frontier at the
  instruction's dispatch position, taken **BEFORE the instruction's own SQ/LQ
  halves reserve** (ADR 0043 §12 R1). So an AMO's own SQ half lands at
  `vsq_id ≥ sq_snap`."
- Block §6.3 ("Why this cannot deadlock"): dispatch allocates the SQ half
  first (§3.6 Q-5′ pair transport), so (i) `C_ST`'s `drain_frontier ≥ sq_snap`
  requires only **strictly-older** stores — the H2 cycle (drain ⇐ RMW ⇐
  load-completion ⇐ drain) is broken "with **no new term**"; (ii) the forward
  window `vsq_id < sq_snap` excludes the pair **by construction** (preconditions
  stated: a drained entry is never a forwarding candidate; the AMO's own half
  is excluded by the boundary itself, not a self-skip field).
- Replay §3.2 `C_ST` row: gate key is the load's own `uop.sq_snap` (sampled
  pre-own-reserve); `is_not_before(drain, uop.sq_snap) ∨ sq_empty`.
- Block §7 (~:589): a test *proving* the window empty — AMO with an older
  store still draining completes its load half while its own SQ half is still
  `vsq_id ≥ sq_snap` and undrained, plus the negative case.

**Chain 2 — R1-amended liveness via ORB-no-drain: HOLDS.**
- PSQ §0 (:20–21, the §13 R5 liveness invariant) and PSQ §3.5 (:200): the ORB
  has **no D-Cache interface** — `dcache_store_pa_req` is issued for
  **PSQ-resident** entries only; an ORB-resident cflow reaches memory **only
  by promotion**.
- PSQ §3.6 (:225–226): **promote-oldest** / **evict-youngest** keeps the
  **global minimum — the oldest in-flight cflow — PSQ-resident**; the text is
  explicit that the stronger "PSQ holds all oldest" is false and not relied on.
- Amended retire gate (PSQ §3.4 three-conjunct gate; Block §6.4a step 5): a
  store retires only when `executed ∧ sta_done ∧` cflows **PSQ-resident** `∧`
  RAW check complete; the promotion-time RAW fire (§3.6) starts the
  `raw_check_complete` window for ORB-routed cflows.
- The loop closes: oldest store PSQ-resident ⇒ retires ⇒ `canWB` ⇒ drains ⇒
  frees a slot ⇒ promote-oldest returns the next-oldest eligible ORB cflow.
  Monotone, no deadlock — stated on the weaker (correct) premise.

**Chain 3 — R4 no-aliasing + G-18: HOLDS-WITH-RESIDUAL.**
- The delta **added the missing pieces** the 10-07 review asked for: **(i)**
  the complete live-reference enumeration — **VSQ §3.3b(i)** lists **5
  carriers** (`sq_snap`, `block_ref`, `ss_dep.sq_idx`, `mdp_wakeup` `vsq_ids`,
  **the RAR registration in VLQ space, added by G-18**), mirrored at **Block
  §0 I19 (:82)** which explicitly lists `lq_idx`; **(ii)** the two pinning
  lemmas with derivations — **Lemma R** (retire pins the dealloc frontier for
  the drainable class, from `canWB`'s only-setter + drain-eligibility) and
  **Lemma V** (visibility pins it for the RAW-registration class), at **VSQ
  §3.3b(ii)**; the `(n+2)`-bit key gives `2^(m−1) = 2·VSQSize` safe distance
  with 2× margin over the live window.
- **G-18 does not supersede R4 — it completes the R4 AMENDMENT's sufficient
  condition**: the "necessary" half stays R4 (hold slot + VSQ-id age key until
  fully drained); the "sufficient" half is now **ring-distance bound PLUS the
  liveness gate**, with G-18 as its home.
- The residual is **honestly open, not papered over**: **VSQ §3.3b(iii)**
  says outright "the resolution is a **GATE, not a proof**" — the
  predicted-store carriers (`block_ref`/`ss_dep.sq_idx`, which name stores
  that may never allocate) are resolved by the normative gate (stale target
  *resolves* the dependency: prediction fails / wait releases / registration
  releases — stated at LRQ §3.2, RAW §3.3, StoreSet §3, RAR §3.3, LoadUnit
  §3.3), not by Lemma R/V. The unbounded case is a *defined resolution*,
  never a wrong answer. The old `VSQSize=128 vs PSQSize=64` headroom
  derivation is WITHDRAWN.

### New coherence surfaces

- **G-11 (store TLB transaction table + `tlb_hint`): COHERENT end to end.**
  Producer: PSQ's `tlb_txn` table (PSQ §2); alloc via the `alloc_tlb_txn`
  callee (**G-19**, PSQ §1.1) — **both** issue paths allocate at issue
  (**G-11a**): StoreUnit STA s0 for the initial translate, the PSQ itself for
  §3.9 entry-driven re-issues. The hint rides `translate_req`/`translate_result`
  both directions (Block §3.1; DTLBProbeCL §1.6 echoes it; `ReqTagW` unchanged
  — hint is off-tag, Block §2.1). Consumers: PSQ §3.9 matches responses by
  **`tlb_hint` + epoch, never by tag**; the `C_TM`/store wake compares
  `tlb_hint_id == translate_result.tlb_hint` (PSQ §2). Stale hint: **G-16** —
  a slot is held until its response lands and is matched-and-dropped, **never
  recycled on kill alone**; a kill's late response is dropped, not consumed by
  a recycled slot (Block §7 test obligation). Swap-safety: promote **and**
  evict rewrite the table's `location` field (PSQ §2/§3.6). Epoch (**G-20**):
  requester stamps, DTLB echoes unchanged; pre-invalidation results are never
  consumed. Table-full ⇒ retry, never a dropped/orphaned translate.
- **G-21 (FREE/DEALLOC FOLLOWS RETIRE): COHERENT — the premise holds in the
  VSQ text.** PSQ §0:20: "`canWB`'s ONLY setter is the rob-keyed ROB-head
  retire walk (`set_can_wb`, VSQ §3.2)"; PSQ §3.5's drain eligibility requires
  `canWB`. VSQ §3.2 #1a's ordering note states the three-point argument
  (drain-gated-on-`canWB` / M3's coincident retire-edge trigger for
  zero-cflow classes / a cancel advances neither pointer — §2 names exactly
  `enq_alloc` and 1a as the `allocated` writers); the withdrawn
  cancel-then-survive example is tombstoned at §3.3b(iii)(b).
  `state_dealloc_ptr ≤ state_retire_ptr` asserted for every class (VSQ §3.2
  #5; `test_r4_retire_vs_free.py`).
- **G-22 (zero-participation store credit release via PSQ-as-listener):
  COHERENT with §12 R2.** R2 = single credit storage (PSQ's `free_credits`
  FF), PSQ-side mutators only, parent computes no credit arithmetic (Parent
  §8 row 3). G-22 keeps all of that: the PSQ is a **listener, not a
  callee**, on the existing parent **W19** fan-out (PSQ §1.1 row 47 — "Not a
  call, and not a new port"); no new edge, no new producer; the release is
  **mutator 2's allocation-free edge**, not a fifth mutator (PSQ §3.0:142);
  it fires **at the coalesce edge**, not the ROB head (the two rejected forms
  are recorded: folding into `set_can_wb` changes timing; a new
  `reserve_credits`-pattern callee creates a second direct StoreUnit→PSQ
  edge). The double-return guard is the two latches (`sta_nsLsElem :=
  nsLsElem`, `psLsElem_latched := 0`), so a later cancel takes the STA'd arm
  and returns `0 + 0 = 0` (Parent §8 row 3).

### Open-items register audit — genuinely clean

**Spec files (`LSQv2_*.md`): 0 genuinely-open items.** No live `[g-*]` flag
(every occurrence is CLOSED/TOMBSTONED/RULED/SUPERSEDED or a historical "was
carried OPEN" tombstone), no live "OPEN"/"STILL OPEN" presentation, no
TODO/FIXME in normative text. "ZERO OPEN FLAGS" is true as a textual claim at
HEAD.

**Authoritative register = `docs/status.md` → "## Open Issues / TODOs":** the
commit claims verify exactly — `47453ac276`: 9 RESOLVED + 2 live = 11 ✓;
`1d3c55aaca`: 10 RESOLVED + 4 live = 14 ✓ (the 2 are a subset of the 4,
verified at both commits and at HEAD). The 4 live LSQv2 items:
1. **gate-hardening TODO** — `homes_dependent_census.py` reports SUCCESS on
   the wrong denominator; TODO (1) — *assert parse-count == bullet-count,
   exit 2* — is still not in the tool (it prints the count but never compares
   it), so the item remaining OPEN is honest, not stale;
2. **VectorLsIqSize config default** — IQ §9:1278: "This spec gives it **no
   numeric default of its own**";
3. **section-level `Homes:` verification** — five phantom section citations
   found by hand; the gate resolves through filenames and cannot assert a
   `§n` heading exists;
4. **unruled `field_idx`/`chunk_idx` symmetry** — on `execute_vec_store` per
   G-9/M4, Block:375/377; "the load port row above is deliberately unchanged
   and the question is reported, not settled"; owner: architect.
All four honestly described. (Non-LSQv2 register items — fv-strict,
fetch/BPU, housekeeping — out of scope, not counted in the 10/4.)

---

## Part D — Record integrity (commit-message claims vs reality)

**Verified:** the gate script runs (`45 rulings parsed, clean=45,
with-unlisted=0`, exit 0) and the ADR contains exactly 45 `- **§20` bullets —
parse count matches the real denominator; the false-pass history is honestly
recorded in both commit messages, status.md, and the tool's own
`parse_rulings` comment; `47453ac276`'s "43 rulings" claim verified (43 §20
bullets existed at that commit); 19/19 LF-only (15 `LSQv2_*` + DTLB/IQ/
ReadOperand/WriteBack specs); 15/15 `## 0.`–`## 8.` skeletons; 0 live
open-markers; 0 malformed tables (corroborated by V1's A9a-hygiene
sub-report); register "10 closed, 4 live" consistent; "all seven blockers
closed" verified against the reviews (V2's B-4 correctly excluded — its
deadlock conclusion was refuted in response §5 item 9); the V3 M-11
self-correction accurate (RAW:120 now fixed); the four wrong-target fixes
verified (M1's `PSQ §3.1a` tombstone, M5's `Block §2.3` dropped, M6's `Block
§2.3` phantom-note, ORBSize's "ADR §2.3" phantom-note, plus LRQ §3.10 and
Block §2.2-for-§15-R3 clean).

**Disproven / overstated (all in commit messages, none backed by a record
file):**
1. **"179 findings / ADDRESSED 114 | PARTIAL 33 | OPEN 27 | REFUTED 5"**
   (`1d3c55aaca`) — appears **only in the message**; no record file in
   `docs/` contains these numbers (searched all of `docs/`). The response
   doc's own tally (§2) is 7 blockers + ~30 valid + 8 partial + 5 refuted + 4
   moot (~54). Arithmetic is internally consistent, but the count is
   irreconcilable with any record — the same defect class as the flagged "9
   residues" title.
2. **"HEAD `63a3f796e1`"** — object does not exist in this repo
   (`fatal: Not a valid object name`); evidently the amended-away pre-image
   of `47453ac276`.
3. **"V4 came back effectively clean ('no longer buildable except F-1')"** —
   not recorded in any file.
4. **"ADR §13's three B-4 residues corrected"** — the commit's diff to ADR
   §13 contains **only Homes-clause additions** (zero content changes); the
   supersession annotations it could refer to were added in earlier commits.
5. **Block:49's "5679-char cell" fix** — the cell **grew** from 5768 →
   6349 chars; the number 5679 matches neither the pre-commit length nor any
   review finding.
6. **"Three defects it had"** (`720fef444f` title) — the body describes the
   filename-as-identifier cascade firing three times; the diff fixes **only
   the filename variant**. status.md says "**Partly fixed**". The title
   over-reads.
7. **"Two self-inflicted bugs are recorded in status.md"** — half-false: only
   the `4SPEC_STEMS` SyntaxError is in status.md; the "doubled backtick" bug
   is found nowhere in status.md or the response doc.
8. **"grill G-20..G-22"** (`1d3c55aaca` title) — loose: G-20 came from
   `47453ac276`; only G-21/G-22 were grilled in this commit.

**Correctly OPEN (honest, not stale):** the gate-hardening item (TODO (1)
still absent from the tool); the "reported, not invented" framing of
`kill_real_complete` — except no report note exists anywhere (see H-B).

**Bottom line:** the mechanism record is strong — gate counts, Homes counts,
ruling counts, blocker lists, phantom-section fixes, and the register all
verify against the files. The integrity failures are all in the commit
messages' unverifiable claims. The cleaner-than-actual pattern persists in
record form: counts and tallies that exist only in messages, never in a
checkable record.

---

## Part E — Recommended actions (ordered)

1. **H-B first (architect decision):** `kill_real_complete` is declared,
   unrouted, and unformable. Either route it (add the W-row + the
   `cluster_id`/`iq_local_id` fields to the LRQ entry) or strike the output
   and re-home the completion path — and **register the gap** in LRQ §7/§8
   meanwhile. This is the only HIGH that is also an unreported gap.
2. **H-A (record fix, one line):** §15 R3's body "update Block §2.2/§2.6" →
   "update Block §2.3/§2.6" to match its own Homes (mechanism already landed).
3. **M-5 + M-3 (correctness-relevant prose):** add the `sta_done` conjunct to
   RAW §0:19 (draft in `docs/reviews/draft_fixes_2026-10-07-lsqv2-MEDIUMs-B1-B2.md`);
   reword PSQ:253's consumer-(i) tail to the M1 form (pre-STA facts read
   FALSE via `sta_done`, not via residency).
4. **M-1 (amendment propagation):** re-run the M4 tuple at Block:374,
   LoadUnit:59, Parent:55, VectorLSQ:48, ReadOperand §1.4/§3.5, StoreUnit:260;
   fix Block:377's two false claims. Mechanical: re-grep every site quoting
   an amended ruling's tuple after any amendment.
5. **M-2 + M-4 (attribution hygiene):** fix the four G-11 residues
   (StoreUnit:16/:54/:260, Parent:55); fix RAW:212's W4a/W4b attribution.
6. **M-6 + M-7 + M-8 + L-7 (record/identifier hygiene):** extend the ID NOTE
   pattern to all of §14 G-1..G-13 (or widen the standing §20 collision
   rule); add a `[g-20]`/`G-20` disambiguation note; register the G-7/G-8
   owner+batch in status.md/CONTEXT.md; refresh status.md counts and the §20
   header/"nine rulings" lines.
7. **L-1, L-3, L-4, L-5 (small):** WriteBack:63/:969 → Block §2.3;
   Parent:245 add the `bc_free_sq` boundary assertion; refresh the `LqIdxW`
   citations; fix MB §3.1 #1's stale I19 presentation.
8. **Process (prevents recurrence):** after any ADR amendment, mechanically
   re-grep every spec site quoting the amended ruling (catches the M-1/M-3
   class); make the third gate assert parse-count == bullet-count (closes the
   honest hardening TODO); put verification tallies in a record file, not
   just the commit message (ends the unverifiable-count class).

**No defect here re-opens a settled ADR mechanism.** The set is faithful,
substantially consistent, and coherent; the remaining work is one architect
decision (H-B), amendment-propagation hygiene (M-1–M-4), identifier/record
hygiene (M-6–M-8, L-series), and honest commit-message discipline.

---

*Reviewed at HEAD `720fef444f`. Docs-only review — no spec, model, test, or
tool file was modified by this review.*

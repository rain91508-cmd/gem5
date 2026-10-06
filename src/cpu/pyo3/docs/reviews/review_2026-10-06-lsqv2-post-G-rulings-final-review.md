# LSQv2 spec set — post-G-rulings final review (`edcbfe4d96` + `343ccf84b6` + `f06637c911`)

**Date:** 2026-10-06 · **Review object:** the cumulative LSQv2 spec state at HEAD (byte-identical to
`f06637c911`: 15 specs in `block_spec_cl/`, ADR 0043 §1–§14, CONTEXT.md, plan-set Rev S3) ·
**Mandate:** (1) has every design change in ADR 0043 and the related plans been faithfully updated
into the spec set; (2) is the updated spec set consistent, clear, self-contained, and logically
coherent. **Method:** six independent panels (report index §8), each verifying an assigned list of
prior findings against the actual text plus a fresh sweep at the producer↔consumer seam unit of
analysis (the response doc's own §6.4 recommendation), followed by main-agent adjudication of
cross-panel findings and first-hand spot-verification of both F1s and the most-corroborated residue.

**Panel reports:** `reviews/lsqv2-final-2026-10-06/{block-psq, store-family, load-family,
parent-vector-tb, cross-consistency, fidelity}.md`

---

## 0. Verdict

1. **ADR 0043 faithfulness: PASS.** Every ruling — Q1–Q40 as recorded, §12 R1–R4, §13 R5/R6 + the
   liveness invariant, §14 G-1…G-13, the Consequences supersession ledger, and the plan-set Rev S1–S3
   obligations — has a verified spec home at the ADR's named apply-sites *and* at the sibling sites a
   ruling implies (fidelity panel, 38 tool-rounds, §2 below). The fix logs are honest: 29 sampled
   claims across all six fixlogs hold; no third-wave honesty failure in the *fix* layer.
2. **The text pass (`f06637c911`) did its job.** All three prior blockers are closed and verified in
   text: G-1's third `raw-check-complete` fire (PSQ §3.9, once per (cflow, epoch), replacing the
   pre-TLBI slot, with the has_exception/NC vacuous carve-out), G-4's RAR-owned registration lifetime
   ("dies with it" struck set-wide), and ★C1's barrier clause in `st_addr_ready` (PSQ :197, Parent
   :137). Of the response doc's rows A–O and the G-queue, **51 assigned items RESOLVED, 5 PARTIAL,
   1 OPEN, 0 REGRESSED** (§3).
3. **Not yet implementation-ready — two new mechanism seams (F1), both new to this round**, plus ~9
   C1s and a **fourth consecutive wave of the record-layer residue class**: stale gap flags that
   contradict text that has already landed (§4). Both F1s are narrow (one is a one-clause text fix;
   the other needs exactly one architect ruling on the promotion-fire re-arm law) and neither reopens
   a settled mechanism.
4. **The four qualities:** vocabulary is now uniform and the struck-semantics hunt is clean inside
   the 15 specs (§5); clarity is strong (definitions carry their load-bearing "why"); self-containedness
   breaks at five specific seams; logical coherence holds everywhere except F1-A/F1-B — and liveness
   is now *implied* rather than asserted on the paths that were asserted-only last round (the credit
   ledger conserves on all ten audited paths; the RAR/RAW registration machine closes across all
   seven arcs; the ORB liveness argument is mechanical).

---

## 1. Scope and history

- `edcbfe4d96` — ADR 0043 (cflow gather/scatter architecture, Q1–Q40) + the cflow-era rewrite of all
  15 LSQv2 specs (220 audit rows).
- `343ccf84b6` — Gate-2 review fixes; rulings R1–R4 (ADR §12) and R5/R6 (§13).
- Five closure reviews of those two commits → `response_2026-10-06-lsqv2-closure-reviews.md`
  (verified rows A–O; needs-architect queue G-1…G-13).
- `f06637c911` — the text pass applying ~30 §5a text fixes + G-1…G-13, with five per-family fixlogs.
- This round = the post-text-pass verification, at seam granularity.

## 2. Faithfulness verdict (question 1)

Per-ADR-section verdicts from the fidelity panel (full table in `lsqv2-final-2026-10-06/fidelity.md`):

| ADR section | Verdict | Notes |
|---|---|---|
| §1 split hierarchy / bank geometry / operand delivery | PASS | G-2 beat extension, M18 `uop_idx`, single `uop_id` all landed |
| §2 free-list PSQ, credits, masked-off, B-mechanics | PASS | R2 single-owner verified; Q-2(b) + born-`vec_inactive` struck with notes |
| §2a drain order | PASS | K beats; `storesInFlight` = allocated cflow entries; I4 uop-granular |
| §3 VSQ-id age matrix | PASS | VSQ-owned export, PSQ reads (M6) |
| §4 forwarding key + intra-uop guard | PASS | G-5's two-site form consistent at all five named sites |
| §5 ORB | PASS *with F1-B* | full swap + frontier as ruled; the eviction re-check seam is a soundness hole in the *ruled* mechanism, not a translation deviation |
| §6 NSQ | PASS | parent-owned, vector-only, VLD-NSQ withdrawal recorded |
| §6a load side (VLQ/LRQ) | PASS | R3 generation-alloc, scalar-uniform, G-4/G-6/G-7/G-8/G-11/G-12 landed |
| §7/§7a single address, UQ, naming | PASS | vector unaligned raises at both s0 sites; nsLsElem/psLsElem sweep complete |
| §8 vector commit (R1-amended/R2/R3/vstart/STD) | PASS | three-conjunct gate consistent in ≥5 files |
| §9 StoreSet | PASS | CSR-gated per-uop LFST; CSR name honestly flagged ADR-silent |
| §10 aq/rl/FENCE + AMO package | PASS | six companions; C-2/3/4/8/9/10 homed; C-10 rides the DTLBProbeCL E2 addendum |
| §11 sixteen carry-overs | PASS | incl. 4 frontiers, G-7 split, `st_data_ready_vec` retired (0 live readers) |
| §12 R1–R4 | PASS | every named apply-site verified (VSQ:94, LQSupport §1.1a, parent W6a/W6b…) |
| §13 R5/R6 + liveness | PASS | row-6b park struck; R6 hard-raise in VectorLSQ §3.1 #1 |
| §14 G-1…G-13 | PASS | named sites + sibling hunt agree (three RAW fire sites; `retire_ready` carrier; conserving `credit_return` with [g-20] registered) |
| Consequences ledger | PASS | every supersession struck WITH a note; B-13/A-2/SG-5/SG-7/SG-8 checkable |
| Plan-sets (Rev S1–S3 + the two 2026-10-02 plan-sets) | PASS except one | the unmet obligation is the **15 `LSQv2_*_Test_Plan.md` files** (Block §7) — 0/15 exist, unsuperseded, unflagged (C2-N below) |
| Fixlog honesty | PASS | 29/29 sampled claims hold; one V-check was hit-count-worded where live-use was meant (substance holds) |

**Answer to question 1: yes** — the design changes are all in the spec set, at the right homes, with
the two exceptions being *soundness holes in the ruled mechanisms themselves* (F1-B; and F1-A is a
G-3 definition incompleteness), not missing or deviant translations.

## 3. Resolved-verification rollup (the text pass, verified in text)

Rollup across panels 1–5 (each panel's item-level table is in its report):

| Prior item | Panel(s) | Verdict |
|---|---|---|
| [A] RAW addr-ready release key | LF | RESOLVED — RAW keys registration and release on `visibility_frontier`; only Q21's C_MA gate legitimately touches `st_addr_ready` |
| [B] PSQ visibility check-complete conjunct | BP | RESOLVED — PSQ :200 + Block :48/:79/:339 |
| [C] LQSupport "credits live in the parent" | LF | RESOLVED |
| [D] LoadUnit `uop_idx` | LF | RESOLVED — 0 → 8 occurrences, coalesce state keyed per uop |
| [E] `uop_id` dual definition | XC | RESOLVED — one record-key definition; bridge `vsq_id_of`/`lq_idx` |
| [F] `allValid` undefined | XC | RESOLVED — Block §0:42; PSQ §2 owns the conjuncts; all uses agree |
| [G] parent `generation_alloc` W-row | PT | RESOLVED — W6a/W6b split exactly per R3 |
| [H] barrier clause (PSQ + Parent) | BP, PT | RESOLVED at PSQ :197 and Parent :137 (Block :48 definition site still omits it — C2) |
| [I] MergeBuffer bare-`rob_idx` stale filter | SF | RESOLVED — `entry_id` at MB:80/:100/:110/:178; producer verified (LoadUnit:79/:117) |
| [J] SU:80/127 RAW-fire producer split | SF | PARTIAL — dissolved into an explicit 3-site split, but the ORB-half residency fork ([g-19]) is realized as two readings across files → feeds F1-B/C1 below |
| [K] VectorLSQ stale flags | PT | RESOLVED (:194/:208 struck) |
| [L] CONTEXT row-6b / VLD-NSQ | XC | PARTIAL — row-6b in replacement form; **CONTEXT:624 still offers the withdrawn VLD-NSQ; :768 keeps the struck stored-VA nuke replay** |
| [M] ADR status line | XC | RESOLVED |
| [N] Block §7 testplan files | BP, XC | **OPEN** — Block:371 still requires 15 nonexistent testplan files, unflagged |
| [O] SU fault/NC fires no RAW call | SF | RESOLVED — vacuous-complete carve-out at SU:133, VSQ, PSQ :145/:149/:208 |
| G-1(i)/(ii)/(iii) | BP, LF | RESOLVED — deferred fire, carve-out, `tlb_miss` strike all verified |
| G-2 (g-5 beat extension) | BP, FA | RESOLVED — 5th frozen-port extension documented; one beat = one call |
| G-3 (`retire_ready_frontier`) | BP, PT, SF | RESOLVED as publication **but the fact definitions leave a wedge — F1-A** |
| G-4 (RAR lifetime) | LF | RESOLVED (associator field missing from RAR §2 — C1-D) |
| G-5 (I16 two sites) | BP, LF, FA | RESOLVED set-wide |
| G-6 (nuke = squash + refetch) | LF | PARTIAL — landed in LoadUnit/LRQ; **RAW:168 keeps the pre-G-6 phrasing and RAW's G-table omits G-6** |
| G-7 (tlb_walk_done split) | PT, LF | RESOLVED — two carriers, no normative "pulse" left |
| G-8 (`promoted()` fold) | LF | RESOLVED — phantom deleted; only deletion notes remain |
| G-9 (data-only credit) | SF, FA | RESOLVED — the two "and its credit" clauses deleted; §3.0 exhaustive |
| G-10 (credit_return, conserving) | SF, BP, PT | RESOLVED — [g-20] registered on both sides; conservation arithmetic checks out |
| G-11 (load uop-record free) | PT, LF | RESOLVED — both branches of `test_uop_record_free.py` named |
| G-12 (pending-table marks) | PT, SF | RESOLVED — VecLSQUop shape-only; marks ride the Q-5′ table |
| G-13 (high-side Nack / xhold) | SF | RESOLVED — UQ = post-success, xhold = pre-success, s0 priority-1 re-inject |
| R1-amended / R2 / R3 / R4 / R5 / R6 | BP, SF, LF, PT | RESOLVED (R4's FREE-step drained-fact carrier stated three inconsistent ways — folds into F1-A's fact family) |

**0 REGRESSED** — the text pass introduced no contradiction that regresses a prior fix; every new
finding below is either a seam the closure reviews' unit of analysis (file) could not see, or
record-layer residue in files the pass's fixlog scoping did not cover (CONTEXT.md, TB, §8 flags).

## 4. New findings

Severity: **F1** = mechanism unsound/unimplementable as literally written; **C1** = broken seam
(unhoused data, vacuous gate, producer w/o consumer) or record contradicting landed text;
**C2/L1** = minor/lucidity. Full evidence in the panel reports; ids prefixed by panel
(BP/SF/LF/PT/XC/FA).

### 4.1 F1 — mechanism seams

**F1-A (BP-01; corroborated by SF-C1-2) — `retire_ready` has no settled/drained escape; the amended
R1 retire walk wedges after the first store drain.**
`visibility` carries an explicit "…and is not drained" escape and `st_addr_ready` says "all its
cflows PSQ-resident **or drained**" (PSQ §3.8), but `retire_ready` is defined as "the oldest VSQ
entry not yet (all cflows PSQ-resident ∧ its RAW check complete)" with **no drained/settled
disjunct**, and PSQ §3.4's `cflow-resident` fact is a live ⟺ ("every cflow linked … holds a **real
PSQ entry**") that a drained-and-freed cflow no longer satisfies. Parent:215's test formula
"`retire_ready_frontier` is `visibility_frontier` minus the drain conjunct" pins the strict reading.
Consequence: after the first store's cflows drain and pop, the per-entry facts go false and the
fourth frontier holds at that head forever — the ROB-head walk wedges. The same fact family's FREE
step is stated three inconsistent ways (SF: VSQ:48 free-internal read vs VSQ:235 missing parent row
vs parent:140's over-broad "closes g-dealloc-source" claim). **Fix (text-level, no ruling):** one
clause — "a drained/freed cflow counts as settled for the residency fact" (or: freed cflows unlink)
— in PSQ §3.4/§3.8 + the Parent formula, and pick one home for the FREE-step drained fact.

**F1-B (FA-01 + SF-C1-1 — one seam, found from both sides) — the promotion-time RAW fire's re-arm law
vs the (cflow, epoch) dedup. Needs one architect ruling.**
The eviction-closure story (PSQ §3.4: "if it already completed, the promotion's deferred RAW check
nukes it") requires the promotion fire to **re-fire when an addr-ready, check-complete store is
evicted to ORB and re-promoted** — the only repair path for a younger load released before the
eviction (frontier pointers are monotone; they cannot retreat). But §3.9's once-per-(cflow, epoch)
law ("keeps the total fire count per cflow equal to the number of settle events"), read as a dedup
over the promotion fire, suppresses exactly that re-fire — while dropping the dedup instead
**double-fires** every ORB-routed cflow on the normal path (SF: SU §3.2 #1b's operative clause "fire
every translated cflow" (β) + PSQ §3.6's unconditional promotion fire (α); the flags' "either
reading is implementable" is false for the cross-file pair). R5's intent — STA-s1 fire for
straight-to-PSQ, promotion fire for ORB-routed — is consistent with neither reading as written.
**Ruling needed (one line):** pick the re-arm law — e.g. eviction bumps the entry's fire-generation
(the (cflow, epoch) counter increments per promotion), or check-complete entries are
eviction-ineligible, or re-promotion always re-fires — then one text pass aligns SU/PSQ/RAW. Related
text item: LF-C2-4 (the squashed-older-store release arc needs a frontier-over-cancelled-entries
clause — same monotone-frontier-vs-entry-lifecycle family).

### 4.2 C1 — mechanism seams

- **C1-A (BP-03)** `write_addr` is a 1-call, single-uop port while `storeAddrPorts=2` admits two
  STAs per cycle — the second same-cycle STA has no transport (violates I5's own multi-entry
  convention). One-clause fix (widen the call or serialize with a named hold).
- **C1-B (BP-02)** `st_addr_ready` is vacuously satisfied pre-STA ("all cflows PSQ-resident or
  drained" over an empty cflow set) — a not-yet-STA'd older store passes the frontier, so R5's
  "per-entry form ≡ published frontier form" equivalence breaks exactly where §10's barrier clause
  exists for the same shape. Visibility covers the case via its check-incomplete clause (b);
  `st_addr_ready`'s remaining consumers (the strict gate + diagnostics per Parent §7) do not.
  Fix: "cflow set empty (not yet STA'd) ⇒ holds" clause, or re-key the strict gate to `visibility`.
- **C1-C (PT-01)** the parent's §2 state census omits the Q-5′ dispatch-latched pending table that
  W18, Block :337, LoadUnit :61/:138 and VectorLSQ all route through; Parent :9/:93 claim "no
  per-entry queue state beyond the NSQ" — false by its own W18. Self-containedness break in the
  who-calls-whom owner.
- **C1-D (LF-02)** RAR §2's field list lacks `lrq_idx` — the G-4 associator that RAR:38's payload
  carries and LRQ:28/:87 cite. Unhoused association datum.
- **C1-E (LF-03)** kill-fate seam: LoadUnit row 1 says "no enqueues" yet frees the LRQ entry
  (contradicting §1.2's exactly-once hard assert); the `early_fired` kill-path compensation is
  claimed at two sites with no single owner.
- **C1-F (LF-04; registered [g-L14])** the stale re-translation `retranslate` flag expected by
  LoadUnit:211 is absent from both payload rows (`reissue_out`, `lrq_reissue`); without it
  `tlbi_sync_comp` never reaches zero. Already self-flagged — listed because it gates TLBI bring-up.
- **C1-G (PT-02)** the TB E2 responder contract lacks the C-10 3-valued translate command
  (`ld`/`st`/`atom_w`) — `atom_w` is untestable from the TB spec.
- **C1-H (PT-03)** the TB `credit_conservation_counter` states a three-term invariant that omits
  G-10's cancel `credit_return` term — the documented check false-fails on the cancel path.

### 4.3 C1 — record layer (the fourth wave of the residue class)

- **C1-R1 (XC-01; found by four panels)** stale twin **[g-21] flags** (PSQ §8:296, VSQ §8:238) deny
  the parent G-3 rows that have landed (retire_ready :140/:169, barrier clause :137); [g-21] is also
  double-booked (Parent:234 reuses the ID for a monotonicity note). The mechanism is landed; the
  register lies. (XC rated this F1; adjudicated C1-record — see §7.)
- **C1-R2 (XC-02/03/05)** CONTEXT.md: :624 still offers the withdrawn VLD-side NSQ; :768 keeps the
  struck stored-VA nuke replay; the G-10 record states the pre-amendment Σ arithmetic that the
  specs' [g-20] composition supersedes.
- **C1-R3 (XC-04 = LF-01, two panels)** RAW:168 keeps the pre-G-6 "nuke + replay from the LRQ's
  stored VA" phrasing in its R5 application table; RAW's G-table omits G-6.
- **C1-R4 (XC-01 + PT)** the TB's g-5/g-P4 flags remain stale-open after G-2/G-7 closed them; the TB
  has no §14 ruling pass at all.

### 4.4 C2 / L1 (condensed)

Stale [g-21]-class residue aside: Block §0:48 barrier-clause omission at the definition site;
Block:371's unflagged testplan promise (item N — needs the write-the-files-or-defer decision);
gap-register tallies mis-reconciled ("40/37" vs lists summing 35; phantom g-V11…g-V15;
`g-19c`/`g-19-carry` unregistered; Block:126 S1a "not yet registered" stale); `updateLFST`'s `ssid`
(vector path) and `storeSetHit` (both paths) have no named carrier (flag for the SS lane);
`redirect_clean` caller attribution (parent fan-out vs PSQ's "caller: VSQ recovery"); no TB
`retire_ready` sampler; vector `execute_store_data` signature undeclared; VLQ §8 stale
outstanding-list + F-32 note; load-commit R1–R3 vector-fault wording (LF-C2-2); unreachable RAR
`data_valid` fold branch; vestigial LoadUnit visibility read; IdxW formula restatements
(VSQ:30/PSQ:33) + missing RarIdxW/RawIdxW Block rows; SU:53 loose `uop_id` triple; SU §7 "two
producers" residue; "oldest eligible" vs "oldest" in the liveness sentence; ADR §11 "pulse" wording
surviving inside g-P4 quotes.

## 5. The four qualities (question 2)

- **Consistent — yes, with the §4.3 record exceptions.** One `uop_id`, one `allValid`, all ten
  new carriers (`credit_return`, `retire_ready_frontier`, `stale_epoch`, `tlb_hint_id`, beat+bank
  map, `uop_idx`, `entry_id`, `allValid`, epoch tags, `redirect_clean` triple) have producers,
  consumers, and identical spelling set-wide; the 13 struck mechanisms have zero live residue; the
  13 hunted struck-semantics phrases are clean inside the 15 specs; hygiene is clean (CRLF=0 ×15,
  0 dead links, duplicates gone).
- **Clear — yes.** The load-bearing definitions state their reasons (the G-1 carve-out's
  unsatisfiability argument, the 3-cycle window, the liveness monotone chain). Remaining lucidity
  items are listed in §4.4.
- **Self-contained — mostly, with five named breaks:** the parent's undeclared pending table
  (C1-C), RAR's missing associator (C1-D), the two TB payload gaps (C1-G/H), and [g-L14]'s
  unhoused flag (C1-F). An implementer at exactly those seams must guess; everywhere else the set
  carries its own producers.
- **Logically coherent — yes except F1-A/F1-B.** Liveness is now implied on the previously
  asserted-only paths: the credit ledger conserves on all ten audited paths (dispatch/STA/drain/
  cancel pre-STA/cancel STA'd/data-only/NSQ/fault/TLBI, cancel resting on I4's canWB hard-raise);
  the RAR/RAW machine closes across all seven older-store arcs (ORB-resident, deferred-fire,
  vacuous, squash, nuke-vs-replay, RAR lifetime); the LRQ lifecycle (birth ↔ free ↔ replay reuse ↔
  stale ↔ cancel) is closed; the ORB liveness argument is mechanical given §3.5's no-ORB-interface
  drain.

## 6. What closes the set

1. **One architect ruling** — F1-B's promotion-fire re-arm law (eviction re-check vs dedup vs
   eviction-ineligibility). Nothing else needs the architect.
2. **One text pass (~18 items):** F1-A's settled-escape clause + FREE-fact single home; F1-B's
   alignment (strike SU's β clause to the R5 form); C1-A…C1-H; the record strikes C1-R1…C1-R4;
   the C2 batch (incl. the gap-tally re-registration and LF-C2-4's frontier-over-cancelled clause).
3. **The testplan decision** (Block §7 / item N): author the 15 `LSQv2_*_Test_Plan.md` files or
   mark the obligation explicitly deferred — an unflagged promise of nonexistent files cannot
   survive a fifth "closed" claim.
4. **Re-certify with the W-row unit** — the response doc's §6.4 recommendation, which this round
   followed; the two F1s are exactly the class it catches.

## 7. Cross-panel severity adjudications

- **[g-21] twins:** XC rated F1 (a blocking-looking gap flag contradicting landed text invites
  re-work); BP/SF/FA rated C2. Adjudicated **C1-record**: the mechanism is landed and verified; the
  defect is in the record, and the response doc's own standard (a blocking-looking gap cannot
  coexist with a closed claim) makes it mandatory to strike before any closure language returns.
- **P6's eviction F1 vs P2's double-fire C1:** same seam (the promotion fire's re-arm law),
  reported independently from the soundness side and the literal-text side. Merged as F1-B.
- **P1's F1-1 vs P2's FREE-carrier C1-2:** same fact family (the retire/dealloc facts); the wedge
  is the load-bearing consequence. Merged as F1-A.

## 8. Panel report index

| Panel | File | Files covered |
|---|---|---|
| 1 Block+PSQ | `lsqv2-final-2026-10-06/block-psq.md` | Block, PhysicalStoreQueue |
| 2 Store family | `lsqv2-final-2026-10-06/store-family.md` | StoreUnit, MergeBuffer, StoreSetCL, VirtualStoreQueue |
| 3 Load family | `lsqv2-final-2026-10-06/load-family.md` | LoadUnit, RAR, RAW, LRQ, LQSupport |
| 4 Parent+Vector+TB | `lsqv2-final-2026-10-06/parent-vector-tb.md` | LSQParentCL, VectorLSQ, VLQ, TestbenchInjection |
| 5 Cross-consistency | `lsqv2-final-2026-10-06/cross-consistency.md` | all 15 + CONTEXT.md + status lines |
| 6 Faithfulness | `lsqv2-final-2026-10-06/fidelity.md` | ADR 0043 §1–§14 + plan-sets + fixlogs |

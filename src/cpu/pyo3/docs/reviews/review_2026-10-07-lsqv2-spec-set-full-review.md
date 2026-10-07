# Review: the LSQv2 spec set after the grill pass — ADR 0043 §1–§19 fidelity + whole-set coherence (generation five)

**Date** 2026-10-07 · **Review object** git HEAD `eabc1d9e62` (branch `pycpu`) — the 15 `LSQv2_*`
specs in `block_spec_cl/` (~4,070 lines), ADR 0043 in its 8-section form (§1–§19), the three
plan-sets, `CONTEXT.md`'s LSQv2 term region, `status.md`, and the 11 `fixlog_2026-10-06-grill-*`
records. **Mandate:** (1) has every design change in ADR 0043 and the related plans been faithfully
carried into the spec set; (2) is the updated set consistent, clear, self-contained, and logically
coherent. **Method:** six read-only panels on a byte-exact `git archive HEAD` snapshot
(`/tmp/lsqv2rev`; all line numbers below = snapshot = HEAD) — BP (Block+Parent), SF (PSQ/StoreUnit/
VSQ), LF (LoadUnit/LRQ/VLQ/RAR/RAW), VF (VectorLSQ/LQSupport/MergeBuffer/StoreSetCL/TB), FA
(ruling→apply-site matrix + record layer), XC (cross-spec producer↔consumer seams) — followed by
main-agent first-hand verification of every F1 and of the load-bearing C1s (the quoted evidence for
F1-1…F1-3, the open-flag census, `write_addr`, W2/W4/W6a/W18a, `storeList`, ADR:128, and the PSQ
fact definitions was re-read from the raw files by the orchestrator).

**Why this review is not a duplicate.** The five 2026-10-06 review generations stop at
`f06637c911` (ADR §1–§14 + the closure text pass); none covers the four commits since:
the wave-2 fix pass `62797e0b89` (~92 findings + ADR §14 amendments + §15 R1–R5), the
`[g-*]` grill rulings `148ebc5a0b` (ADR §16–§17), the grill application `0443565e1c`
(36 flags applied to the 15 specs + ADR §18), and ADR §19 `eabc1d9e62`. The delta is
~995 inserted / 490 deleted lines across the set. This is also the **W-row re-review the ADR
itself queued** ("now the demonstrated unit") — the seam panels confirmed the claim: cross-file
seam checking is what produced half of this report's C1s.

---

## 0. Verdict

1. **Mechanism-level ADR 0043 fidelity: PASS, with named partials.** FA's ruling matrix covered
   every ruling of §12–§19 plus the six ADR amendments and the supersession ledger: every ruling
   has a landed home at its named apply-site, the ledger's struck terms are dead set-wide (85
   `UnalignQueue`, 29 `st_data_ready_vec`, 22 `sc_released`, 20 `non_spec_release`, 14 `uq_pending`,
   10 `paddr2`, 9 `vec_inactive`, 7 `reg_offset`, 6 `numLsElem`, 6 `promoted(` — every hit is a
   strike note, tombstone or test negative), and ADR line 3's four named catches are all fixed.
   The plan-set obligations (refinement plan-set §5/§6/§3.1a; the spec-set plan's §0–§8/§9
   structure contract) are met; `status.md`'s mechanical claims (15 files, LF-only, ADR §19
   present) verify; the 11 grill fixlogs sampled honest (16 claims, zero dishonest); **ADR-0050 D5
   has no LSQv2 apply-site** (its refusal vocabulary governs BTB/cPred resources only — no LSQv2
   spec declares a governed counter).
2. **Not implementation-ready: three F1s**, two new this round and one carried C1 promoted on
   verification. **F1-1** — the uop *shape* (`vecMode/eew/nf/vl/vstart/nsLsElem`) has **no declared
   carrier into the two cflow computations** (StoreUnit Vector-STA, LoadUnit coalesce): the shape
   rides dispatch in `VecLSQUop`, is held by the VectorLSQ `uops[]` record that **G-11 frees at the
   very accept edge**, and neither vector execute port nor the parent's Q-5′ table carries it —
   while both compute sites and the credit release `nsLsElem − psLsElem` need it. **F1-2** —
   §18's `g-store-pc-carrier` resolution is **unimplementable as declared**: `storeList` is
   `{valid, vsq_id, ssid, rob_idx, addr_ready}` — no `pc` — so the ruled resolver cannot form
   `store_pc`; RAW §8 states the closure in its header and disproves it in its own body. **F1-3**
   (was BP C1-1, open two rounds) — the per-entry retire facts are **empty-set universals that read
   vacuously TRUE before STA**, so `visibility`/`st_addr_ready` pass a not-yet-STA'd older store,
   falsifying §13 R5's "one condition covers the TLB-miss store": a younger load can complete ahead
   of a slow-translating older store and read stale memory undetected.
3. **The record layer regressed.** §18/§19 landed as header stamps without sweeping the flag text:
   the ADR's "ZERO OPEN FLAGS / the flag list is now EMPTY" is **false at HEAD** — `[g-P1]`
   (LQSupport §1.1a/§8) and `[g-14]` (VSQ §8) are live and unruled, `[g-7]`/`[g-10]` tombstones in
   PSQ/VSQ §8 still say STILL OPEN against their own §19-ruled text, the g-9 closure is two-tone
   across StoreSetCL/TB (StoreSetCL §5:149 is self-contradictory in one bullet), Block §8:584's gap
   census is stale, **ADR §13 R5 still carries the exact sentence G-6 struck and ordered reworded**,
   and `CONTEXT.md`'s LSQv2 term region holds ≥8 records that now contradict the specs
   (UnalignQueue, scalar credit 1, "CSR TBD", `tlb_walk_done` pulse, `rar_reg` back-reference,
   G-13 as-live, three frontiers, `numLsElem`).
4. **The route side of the W-table lagged the rulings** — the same half-application class the
   grill pass itself demonstrated (RAW's `vsq_id`): parent W2 omits the `mb_index`/`lq_idx` fields
   Block §3.5(a) mandates (and the W21 row contradicts Block:383's ruled single carrier); W6a omits
   the combinational `lrq_idx` return that LRQ:28 asserts is carried "verbatim"; W18a/§3.7 #1 omit
   the `mb_index` field the same parent's §2 row and §3.7 #7 declare; `mark_store_addr_ready`'s
   `ssid`/`storeSetHit` legs have no producer; the G-7(ii) store-side `stale_epoch` latch is claimed
   by parent/Block but exists in no PSQ/ORB state row.
5. **The four qualities:** consistency is strong (the five-frontier set is single-homed and
   consistently consumed; the credit ledger conserves on every path with the four-mutator list
   exhaustive; every Block §2 constant propagates with zero mismatches; terminology is uniform —
   zero live `numLsElem`); clarity is strong; self-containedness breaks at ~10 named seams, almost
   all on the parent's route rows; logical coherence holds on all five liveness chains (ORB
   promote-drain, NSQ promotion, VLQ/LRQ no-cycle, barrier retire, TLBI re-arm) **except at the
   F1 seams**. Prior-round blockers are genuinely closed and verified in text: F1-A's settled
   escape (+ the `W20 uop_drained` chain), F1-B's once-per-(cflow, epoch) law at PSQ, G-4's RAR
   lifetime, and the closure-review's raw-check-complete third fire.

**Counts:** 3 F1 · 19 C1 · ~24 C2 · notes. One architect decision (F1-2's carrier form), one
ruled-shape choice (F1-1), one clause fix (F1-3), and one reconciliation text pass (~40 items)
make the set Batch-1-ready.

---

## 1. Scope, deltas, and coverage

| Commit | Content | First covered by |
|---|---|---|
| `62797e0b89` | wave-2 fix pass: 12 ruling amendments + ~92 review findings; ADR §14 amendments + §15 R1–R5 | **this review** |
| `148ebc5a0b` | `[g-*]` grill: 36 open items ruled (ADR §16 + §17) | **this review** |
| `2db9ff03c0`/`ceface7646` | ADR-0050 D5 refusal vocabulary (BPredUnit v2 §7.1) | **this review** (no LSQv2 apply-site — §2.4) |
| `0443565e1c` | grill pass: 36 flags applied to the 15 specs + ADR §18 | **this review** |
| `eabc1d9e62` | ADR §19: `g-7` + `g-10` ruled; flag list "empty" | **this review** |

Panel coverage: BP — Block §0–§8, parent all W-rows/tables, 24 assigned rulings; SF — 35 assigned
rulings over PSQ/SU/VSQ + credit-ledger walk; LF — 28 assigned rulings over the five load files +
LRQ lifecycle; VF — 22 assigned rulings over the vector family + TB + StoreSetCL; FA — the §12–§19
matrix (~60 graded rows), supersession grep ledger, plan-sets, CONTEXT.md, status.md, fixlogs;
XC — the full parent W-row seam matrix, frontier set, equivalences, credit ledger, constants,
dangling references, §0 staleness, liveness chains. Panels were seeded with each other's leads to
force both-sides verification; the three F1s were each found or confirmed from at least two sides
and then re-verified first-hand.

---

## 2. Fidelity

### 2.1 Verdict and the named partials

Every §12–§19 ruling is landed at its named apply-site (FA matrix; per-family panels verified the
mechanism content, not just mentions). The partials, all narrow:

| Ruling | Partial | Evidence |
|---|---|---|
| §13 F1-B | the law is landed at PSQ §3.6/§3.9 and RAW §0/§1.1/§6, but two of the three ADR-named alignment sites lag: StoreUnit §3.2 #1b still says "once-per-cflow" (SU:132); RAW §3.3 — the named site — is silent and RAW:32 cites a phrase §3.3 does not contain | SF-3, LF-5 |
| §19 g-7 | formula landed in Block §3.1:286 + parent §3.4:143, but PSQ §1.2 (an ADR-named site) states no `min(VSQ-free, floor(free_credits/2))` and PSQ §8:317 still says "still OPEN" | BP-4 |
| §18 g-9 | identity landed (Block §2.3:213: bit 9, `0x5C2`, reset 0) but the mandated StoreSetCL §5 interface row is absent and StoreSetCL/TB bodies still say open (→ C1-12) | VF-3, BP-9 |
| §16 g-L15 | Block §3.5(a):355 + LoadUnit §1.1 carry `mb_index`/`lq_idx`; the parent's W2 row, VectorLSQ §1.1:47 and TB §3:64 do not (→ C1-1); Block §8:678 still presents the carrier as an open architect choice | BP-5, VF-4, XC-1 |
| §16 g-cc-split | tags + `is_frag1=0` + census landed; the ruling's "two translates **across cycles**, not two same-cycle requesters" sentence appears nowhere (grep = 0) | BP-14 |
| ADR §3 (link head) | "the VSQ entry holds the link head" is cited by four sites (PSQ:66, parent W12:67, Block:521, VectorLSQ:64) but no structure declares link-head state — the lists live PSQ-side keyed `vsq_id` | XC-6, SF-7 |
| ADR §2 (record free) | specs state the stricter STA-ack ∧ STD-trigger form with the supersession recorded; the ADR's own "loop-end ∧ all-STA-acked" wording was never amended (recorded, coherent) | VF-14 |
| §14 G-6 | landed in all five load-side specs; the ADR's own §13 R5 reword order was skipped (→ C1-13) | LF-3 |

### 2.2 Supersession ledger: CLEAN

Every ledgered term is dead or ruling-conformant set-wide (FA's grep census, quoted in §0.1).
`is_frag1` survives exactly as ruled (store-side producer dead, `ReqTagW` bit kept per §17
`g-frag1`); `VLD-NSQ` appears once, as the "do not re-introduce" strike (LRQ:190).

### 2.3 Plan-sets and structure

Refinement plan-set §5/§6 obligations on the spec set: all met or explicitly deferred with a ruling
reference (B-14 struck at Block:344; B-15 met — TB:63 computes `nsLsElem` from `(VLEN, EEW, vecMode,
nf)`, no `vl`; B-16 present; g-testplan's deferral is honestly stated at Block §4:421/§7:573 — the
prior OPEN item [N] is RESOLVED). Structure contract: all 14 sub-block/injection specs carry §0–§8
and Block carries §0–§9; no deviations. `status.md`'s mechanical claims verify (CRLF = 0 ×15,
heading skeletons intact, §19 present) — except the "gap register re-reconciled to 0 open" claim,
contradicted by Block §8:584 (→ C1-12).

### 2.4 Record layer

- **ADR self-consistency:** line 3's four catches are fixed (RAW's consumer-side re-key with the
  honest "the wave-2 pass did NOT land it here" note; zero bare-`W6` citations; W6a says "no
  `rar_reg`: DELETED"; parent §3.1:109 says `nsLsElem = 2`). But **ADR §13 R5's third bullet
  (ADR:128) still reads "the load replays from its LRQ entry's stored VA"** — the exact sentence
  G-6 struck and ordered reworded ("Reword ADR §13 R5"); all five specs say squash + refetch. The
  ADR also still references `test_backward_bus_sq.py` (§19 g-7), which no spec §6 or plan declares
  (the nearest obligation is the parent's `test_status_aggregation.py` backward-bus row), and the
  g-8 tombstone ordered by §17 is not findable in the set.
- **CONTEXT.md:** the LSQv2 term region contradicts the landed specs in ≥8 records: :640/:708
  (UnalignQueue serves scalar cross-page stores — deleted by §15 R4), :712 ("scalar stores need 1
  credit" — now 2), :644 (vector-LFST CSR "custom register … default TBD" — now `slvpredctl` bit 9
  reset 0), :728 (`tlb_walk_done` as an epoch/event pulse — split by G-7; also records three
  frontiers — now five), :788 (G-4's "`rar_reg` is a back-reference" — deleted by g-L13), :792
  (G-13 presented as-live with no supersession note — superseded by §15 R4), :596/:597
  (`numLsElem`/flow-entry credit wording), :616 ("retires/frees" conflates R4's two events). The
  file already knows the fix pattern (it stamps supersessions for VLD-NSQ at :624 and G-10 at
  :786) — these records just were never stamped.
- **Fixlog honesty:** 16 claims sampled across all 11 grill fixlogs (line counts, ruling
  placements, tombstone wordings) — every one verified against current text, including the honest
  "this pass closes it" self-corrections. The only drift is the "gap register reconciled" claim vs
  Block §8:584 (C1-12).
- **ADR-0050 D5:** scoped to BTB fill port / BTB request queue / cPred train buffer, vocabulary
  landed in BPredUnit v2 §7.1; grep of the 15 LSQv2 specs for `0050`/`refusal`/`_dropped` = 0. No
  apply-site owed.

---

## 3. Findings

Severity: **[F1]** mechanism seam that blocks implementation or breaks correctness/liveness of a
ruled mechanism · **[C1]** coherence defect (cross-file disagreement, non-conserving arithmetic,
dangling reference, record contradicting landed text, live remnant) · **[C2]** clarity/wording ·
**[NOTE]**. All line numbers = HEAD `eabc1d9e62`.

### 3.1 F1-class

**F1-1 — the uop shape has no declared carrier into either cflow computation.**
StoreUnit §3.1a computes the uop's active flows "per addressing mode — UNIT_STRIDE/WHOLE/STRIDED/
INDEXED/SEGMENT" from the execute-port operand set, and must release `nsLsElem − psLsElem` at the
same edge; LoadUnit §3.1a #1 computes participation = `[vstart, min(vl, vl_eff)) ∩ mask`. But
`execute_vec_load` (Block §3.5(a):355) = `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand,
vma_mask, old_vd, mb_index, lq_idx)` and `execute_vec_store` (:356) = `(..., base_vaddr, stride,
idx_operand, vma_mask)` — **no `vecMode`, `eew`, `nf`, `vl`, `vstart`, or `nsLsElem`**. The parent's
Q-5′ table (`state_pending_lq`, :98) carries the five ordering marks and explicitly **not** the
shape ("`VecLSQUop` is shape-only (Q-2), so this record is the only place the marks exist"). The
shape lives in `VecLSQUop` (Block:313–335) → the VectorLSQ `uops[]` record — which **G-11 frees at
the very `execute_vec_load` accept** (Block:239, VectorLSQ §3.2 #4, LoadUnit §3.1a #4 all claim the
shape's role "is discharged at that accept" — false as wired: the accept payload does not carry
it). The store record survives to STA-ack but no read surface into it is declared. As specified,
store-side flow enumeration/participation and the STA credit release are non-computable. (This is
PT-H6 from the seam sweep, open since then and aggravated by G-11's "role discharged" claim.)
*Fix:* add the shape fields to the two vector execute ports (the g-18 dispatch-latched-extension
pattern is the precedent), or keep the `uops[]` record alive through generation/STA and declare the
read surface — an architect choice; the port form is recommended (consistent with Q-2: shape is not
a register value, and G-11's leak closure is preserved).

**F1-2 — §18 `g-store-pc-carrier`'s ruled resolver cannot resolve (first-hand verified; found
independently by VF, BP and XC).** ADR §18: "the StoreSetCL resolves `store_pc` from its own
per-`vsq_id` `storeList`, which it already populates from `alloc_store(tid, pc, vsq_id, rob_idx, …)`
(StoreSetCL §1.1:45)". But the insert is `{vsq_id, ssid, rob_idx, addr_ready=False}` and
`state_storeList[VSQSize]` = `{valid, vsq_id, ssid, rob_idx, addr_ready}` (StoreSetCL:45/:67) —
**no `pc`**; `alloc_store`'s `pc` feeds only the SSIT lookup. The training call
`violation(store_pc, load_pc)` for the PSQ-side-fired nukes (promotion fire, §3.9 deferred fire) is
unformable. RAW §8:215 states the closure in its header and then its own body derives the
unformability and says "**Left open and flagged** … an architect choice" — a CLOSED tombstone over
an OPEN body. Impact is predictor-quality only (the nuke itself rides the load entry's fields), but
the ruled mechanism is blocked. *Fix:* add `pc` to the `storeList` record + insert (one field; the
ADR's chosen resolver then works), and align RAW §8's body to its header — or re-key the training
call on `vsq_id`, which needs a one-line ADR amendment.

**F1-3 — pre-STA vacuity of the retire facts defeats the visibility coverage claim (was BP C1-1;
open two rounds; promoted on first-hand verification).** PSQ §3.4 defines `cflow-resident` as
"every cflow linked to the VSQ entry holds a real PSQ entry" and `raw_check_complete` as "every one
of its cflow slots has been presented to RAW …" — both **empty-set universals**: a not-yet-STA'd
store has zero linked cflows, so both facts read TRUE before its address exists, and §3.8's
`visibility`/`st_addr_ready` definitions (clause (a): "has any cflow outside the real PSQ"; clause
(b): check not complete) therefore **pass** it. §13 R5's central claim — "an addr-unknown store has
no PSQ entry yet … so it is *outside the PSQ* … one condition covers the TLB-miss store" — is
falsified by the quantifiers: the pre-STA store is caught by neither clause. A younger load may
then complete (registration released, no deferred fire exists for it) before the older store's
address lands: a stale read that no mechanism repairs (in-order retire protects retirement, not
the completed value). *Fix (one clause, three homes):* the two per-entry facts are **false for any
VSQ entry that has not yet reached STA** (and for one whose cflows all carry Nack/stale marks) —
vacuity applies only to a `has_exception`/NC store *at STA* — at Block §0's fact rows, PSQ
§3.1a/§3.4/§3.8, and the parent §3.4 frontier rows.

### 3.2 C1-class

**A. Route-side half-applications (the parent's W-table and its consumers):**
- **C1-1** `execute_vec_load` payload disagreement on one wire: parent W2:55 (the firer),
  VectorLSQ §1.1:47 (the acceptor) and TB §3:64 (the driver) all list the 8-field form **without
  `mb_index`/`lq_idx`** that Block §3.5(a):355 mandates; W2's own prose even names "the `mb_index`
  join" while omitting the field. (BP-5, VF-4, XC-1)
- **C1-2** Two declared carriers for the load-side identity join: parent W21:81 makes the Q-5′
  table's W18b read edge the resolution surface while Block:383 rules "the resolution rides the
  `execute_vec_load` payload … the pending table is the latch, **not a separate read surface**".
  An implementer wiring from the parent's table never puts the ids on the wire. (XC-1)
- **C1-3** `mb_index` half-applied inside the parent itself: `state_pending_lq` (:98) and §3.7 #7
  (:192) declare the field; the W18a latch payload (:74) and §3.7 #1's field list (:186) end at
  `sc_rec_ref` — the latch edge cannot store the echo §2 says it stores. Same class as the
  demonstrated `rar_reg` catch. (XC-2)
- **C1-4** W6a (:60) states the `generation_alloc` call but **no return**; LRQ:28 asserts the row
  carries the combinational `[(lq_idx, lrq_idx)]` return "verbatim, including the combinational
  `lrq_idx` return" — it does not, and the s3 fate edge requires the handle. (XC-4)
- **C1-5** `mark_store_addr_ready(vsq_id, ssid, storeSetHit)` (W4:59): the `ssid`/`storeSetHit`
  legs from dispatch to StoreUnit have no carrier — the Q-5′ record's `ss_dep` is
  `{valid, sq_idx, strict}` (no `ssid`), W18b's StoreUnit reach names only `amo_rec`/`sc_rec`, and
  `execute_store_addr` carries `ssid` but no hit bit. Producer-less payload on a per-uop fire.
  (XC-3, SF-5 — carried from store-family C2-2)

**B. Dangling carriers:**
- **C1-6** `seqnum`'s upstream leg is missing set-wide: MergeBuffer §1.1:46 latches it from
  `alloc_slot`, but VectorLSQ §1.2:55's payload row and `VecLSQUop` (Block:313–335) carry no
  `seqnum`, and the only carrier MB names ("the parent's W1 route and VectorLSQ's `accept_vec_uop`
  echo") is undeclared; MB §8 #6 records it open while the ADR claims zero open flags. (VF-5)
- **C1-7** G-7(ii) store-side re-arm is claimed but has no state: parent §1.2a:42/§3.4:156 and
  Block:382 say LRQ/**PSQ/ORB** stale entries latch `stale_epoch` and re-arm on ≠, but
  `grep stale_epoch` in the PSQ = 0 — the PSQ re-issues on the mark alone. Scope the level-consumer
  to the LRQ or add the PSQ/ORB latch. (BP-6, XC-8)
- **C1-8** `tlbi_sync_comp`'s store-side inputs have no declared export: parent W16/PSQ:220
  aggregate "zero stale entries across LRQ/PSQ/ORB", the LRQ exports `stale_count`/`has_stale`
  (LRQ:68), the PSQ — which houses the PSQ+ORB stale marks — declares no count export and no §1.2a
  mesh row reads one. (XC-7)
- **C1-9** "The VSQ entry holds the link head" (ADR §3) cites a holder that owns no such state:
  PSQ:66, parent W12:67, Block:521, VectorLSQ:64 all attribute it; VSQ has zero link-head
  occurrences and its entry table has no such field — the lists live PSQ-side keyed `vsq_id`. One
  home + four corrected citations. (XC-6, SF-7)

**C. Correctness/transport seams:**
- **C1-10** `write_addr` (PSQ:40) is bound "**1 call**" with a single `(tid, vsq_id, …)` payload,
  while `storeAddrPorts = 2` legalizes two scalar STAs completing s1 in one cycle — two calls on a
  1-call interface, breaking the PSQ's own bound and I5. PT-H15 fixed only the RAW twin.
  Widen to a per-uop list `≤ storeAddrPorts + VStoreAddrPorts` (the `reserve_credits`/
  `forward_query` pattern) or rule the s1 drain 1/cycle and say so. (BP-8 — carried BP C1-2)
- **C1-11** LoadUnit §3.4 row 1's "s3 — exactly once per pass that reaches s3 (**hard assert**)"
  contradicts its own kill fate ("Drop silently: no marks, no signals, **no enqueues**"): a killed
  pass reaches s3 and enqueues zero times, so the assert as quantified fires on every
  squash-with-pass-in-flight; LRQ:150 ("a return from a squashed cflow is dropped at the enqueue")
  describes an arrival row 1 never sends. Scope the assert to complete/replay fates and name
  `squash_cancel` at row 1. (LF-1)

**D. Record layer (the "zero open flags" cluster and friends):**
- **C1-12** Stale-open / two-tone flag text contradicting §18/§19 and the ADR's own status line:
  `[g-P1]` "Flagged, not resolved" (LQSupport:41/:158 — the text states the resolution, the flag
  refuses to close; absent from every grill batch); `[g-14]` "STILL OPEN" (VSQ:271 — mechanism
  settled set-wide, register action only); `[g-7]` "still OPEN" (PSQ:317, VSQ:279 — ruled §19;
  PSQ §1.2 also lacks the formula); `[g-10]` "STILL OPEN" (VSQ:269, VSQ header:9, Block §0:48,
  Block §3.6:385, parent §3.3:139 — ruled §19 and landed in the same files); g-9 two-tone
  (StoreSetCL §0:20/:25, §8:189–190 incl. the now-wrong "must not hardcode a register number";
  **StoreSetCL §5:149 is self-contradictory in one bullet** — the ruling sentence prepended, the
  "remains open / do not invent" tail retained, the mandated interface row absent; TB §0:7, §7:107,
  §8:113/:115); Block §8:584's census still lists g-7/g-9/g-10/g-13 as open; RAW §8:215's CLOSED
  header over the OPEN body (F1-2). (SF-1/2, VF-3, BP-3/9, XC-9/10, FA-1)
- **C1-13** ADR §13 R5 (ADR:128) still carries the struck "replays from its LRQ entry's stored VA"
  sentence — the reword G-6 itself ordered. (LF-3)
- **C1-14** `CONTEXT.md` term region: ≥8 records contradicting the specs (list in §2.4). (FA-4)
- **C1-15** Live `rar_reg` remnants in the LRQ's own header/§0: LRQ:9 ("§2's `rar_reg` is a
  back-reference only") and :28 ("the LRQ only holds the back-reference") contradict LRQ:29/:92/:98
  (the deletion) and RAR §0 — a §0 reader would re-add the field g-L13 deleted. (LF-2, FA-6)
- **C1-16** Struck name live: Block §6.2 step 2 (:492) still calls the callee "`updateLFST`
  (StoreSet)" in normative flow text while g-P2 struck it set-wide; the parent's
  `test_status_aggregation.py` assert (`grep updateLFST` in the parent = 0, :241) is satisfiable
  only because the parent is clean — but the Block use is a live remnant of a struck name.
  (VF-6, FA-2)
- **C1-17** Block §8:678 still presents the load-side `(rob_idx, uop_idx) → lq_idx` bridge as an
  unresolved architect choice ("flags the two candidate carriers"), contradicting Block:364's
  "CLOSED by ADR §16 g-L15 … the ruling picked the port payload" in the same file. (BP-2)
- **C1-18** TB E2 responder still lacks the C-10 3-valued `cmd` (carried two rounds):
  `grep atom_w|cmd` in TB = 0; Block:269/:302 and StoreUnit:116 rule `cmd ∈ {ld, st, atom_w}` but
  the responder contract has no intake/echo and no `atom_w` fault test. (VF-8)
- **C1-19** TB's credit-conservation invariant omits the cancel term (carried two rounds): TB §4
  #4:77 asserts "reserved − STA-released − drained = 0", false on the squash path where §15 R1's
  PSQ-computed cancel return is the fourth mutator. (VF-9)

### 3.3 C2-class (compact)

1. g-cc-split's "across cycles" sentence absent (Block/parent) — BP-14. 2. Block:378 says the
C_FF/C_MA/C_ST wake input is a **VLQ** frontier — the causes are the **LRQ**'s — BP-10.
3. Block §2.6:236's `cflow-resident` flip enumeration omits the straight-to-PSQ `write_addr` case
(so the stated assert fires on every normal store) — BP-11. 4. Block §0:48's "`visibility`
**subsumes** `st_addr_ready` for its consumers" overstates against I17:79's own split — BP-12.
5. "ORB entries never forward and never translate" (Block §0:50, §6.4a:523) lacks the
reconciliation sentence with W4a's PSQ/**ORB** entry-driven re-issue — BP-13. 6. Parent §8:275
garbled cross-ref ("§1.3/§3.2 row 8b's W4a" — row 8b is `free_store`) — BP-15. 7. StoreUnit §3.2
#1b's "once-per-cflow" wording (F1-B alignment site) — SF-3. 8. PSQ:261 test label still says
"`credit_return`" (the retired payload name) — SF-4. 9. VSQ:36's `is_placeholder_anchor` field is
consumed nowhere — SF-6. 10. [g-14] tombstone status disagrees across PSQ/SU (closed) vs VSQ
(open) — SF-8. 11. RAW:32 cites a phrase §3.3 does not contain and misframes the re-promotion
hazard — LF-5. 12. LoadUnit:76's s3 payload row omits the `(tid, reqs[…])` wrapper and has broken
markdown — LF-6. 13. Stale line citations "LRQ :36/:86/:101" (the struck sites moved) — cite by §
— LF-7. 14. LRQ:39 vs :104/:166 state two failure modes for the unreachable exhaustion branch —
LF-8. 15. LRQ:67's "goes back to the issue router's load entry (W2 path)" contradicts LoadUnit's
direct s0 source (a W2 ride would re-read operands) — LF-9. 16. RAR:20's "born `None` at the LRQ's
`generation_alloc`" vestige (no field exists) — LF-4. 17. elem_to_cflow's dual-home phrasing
("stored on the uop record / reachable via the VSQ link head") persists verbatim in three files —
VF-11. 18. Block §3.6's ADR-0043 additions list never names `set_store_delivery_done` (three sites
cite the class for it) — VF-10. 19. StoreSetCL §8's recorded seams (mdp_wakeup `sq_idxs` vs
`vsq_ids` 2-against-1; parent row-8b two-tone) — VF-12. 20. PSQ §3.8's opening still says "the
**four** ordering frontiers" while the same cell folds the fifth (`data_ready`) — XC-11 (the count
is load-bearing per parent:38/:246). 21. VLQ:35's cross-family note claims MB §1.2 still needs the
`(tid, rob_idx)` tuple — MergeBuffer:57 already carries `(tid, [(lq_idx, rob_idx)])` — XC-12.
22. Block:215's "VectorLSQ's §8 #6 still labels this 'ruling pending'" is itself stale (VLSQ:231
says CLOSED) — FA-3. 23. ADR §19's `test_backward_bus_sq.py` is declared nowhere — FA-5.
24. The g-8 tombstone ordered by §17 is not findable in the set — FA.

### 3.4 Notes (not defects)

`sq_phys_idx ≡ VSQ id` never appears verbatim in RAW/LoadUnit though the substance is carried
(FA/LF); g-V5's "operand tuple rides the table" is deliberately read as identity-on-table /
values-on-port (parent §3.7 #7 — transparent, Q-2-consistent); W1 `alloc_store(… sq_idx …)` vs
`vsq_id` is a recorded alias (PAR-28); the PAR-23 squash-payload two-spelling is recorded at both
ends; VSQ:50–51's diagnostics reads have no declared cross-structure surface but the walk consumes
only the published pointer (SF-10); RAR:88's born-released `data_valid` branch is unreachable in v2
but behaviorally folded (LF-13); ADR §12 R4's "`state_deq_ptr`" name is superseded by the VSQ's
three-pointer `state_dealloc_ptr` model — specs agree, ADR name is draft-era (BP).

---

## 4. The four qualities

- **Consistent** — yes, at the mechanism layer. The five-frontier set (st_addr_ready + barrier
  clause, drain, visibility + check-complete, retire_ready + settled escape, data_ready) is
  single-homed with no phantom sixth and no retired form surviving; the credit ledger conserves on
  every path (aligned scalar −2/+1/+1, cross-line −2/+0/+1/+1, ORB data-only moves nothing, NSQ
  park takes no credit) with the four-mutator list exhaustive; every Block §2 constant propagates
  with zero mismatches and no undeclared constant was found; the three epoch spaces and the two
  RETIRE/FREE event names are uniform. The disagreements that remain are the C1 list above, and
  they are concentrated in two places: the parent's route rows and the §8/§0 record text.
- **Clear** — yes. Definitions continue to carry their load-bearing "why" (the settled escape's
  wedge scenario, the has_exception carve-out's unsatisfiability argument, the g-7 `/2` derivation).
  The two-tone flag text (C1-12) is the one clarity regressions, and it is record-layer.
- **Self-contained** — breaks at ten named seams: C1-1…C1-9 (payloads/returns/fields referenced by
  one file and undeclared at the producer), C1-16/C1-17 (in-file contradictions), plus the ADR
  self-reference `test_backward_bus_sq.py`. All are one-row or one-clause fixes; none requires a
  new mechanism.
- **Logically coherent** — the five liveness chains close with every premise stated somewhere (ORB
  promote-oldest ⇒ amended-R1 retire ⇒ drain ⇒ `uop_drained` ⇒ dealloc ⇒ promote; NSQ VSQ-order
  promotion fed by head-early retire; VLQ/LRQ no-cycle + vacuous completion; barrier retirement via
  the rob-keyed walk; TLBI frontier holds + per-entry re-translation + epoch-stamped responses) —
  except F1-3's hole in the visibility chain and F1-1's computability gap, which are exactly the
  two places where a ruled mechanism's declared inputs do not exist.

---

## 5. Prior-item status (the register)

Resolved and verified this round (samples): F1-A/G-3 settled escape + `W20` chain (BP, SF, XC);
F1-B at PSQ (SF, FA); G-4/g-L13 deletion set-wide modulo C1-15 (LF); G-6 in all five load specs
(LF); R3/R3-AMENDMENT handle chain (LF, XC); G-7 split at LRQ/parent (LF, BP); G-12 parent
ownership + W18a/b (BP, FA); G-11/R5 record lifecycle (VF, LF); §15 R1 credit return (PSQ-computed,
conserving; SF, XC); §15 R2 vacuous completion (VF, LF); §15 R4 two-cflow/UQ deletion (BP, SF, LF,
FA); §15 R3 DTLBPorts=7 with the census (BP); §17 sizing quartet + VLEN tiers + g-22 rows (BP, FA);
§18 accept_vec_uop convention (VF); §19 g-10 mechanism at all named sites (BP, SF); the [N]
testplan deferral (BP); the three demonstrated cross-file catches (RAW vsq_id, W6 citations, W6a
`rar_reg`) — all held (XC, FA).

**Still open (carried):** BP C1-1 pre-STA vacuity (→ **F1-3**, two rounds) · BP C1-2 `write_addr`
transport (→ C1-10, two rounds) · PT-H6 shape carrier (→ **F1-1**, aggravated) · PT-H10 route side
(→ C1-1/C1-2/C1-17) · PT-H12 W6a return (→ C1-4) · PT-H14 store side (→ C1-7/C1-8) · store-family
C2-2 ssid carrier (→ C1-5) · VF/PT C1-2 TB `cmd` (→ C1-18) · VF/PT C1-3 TB credit arithmetic
(→ C1-19) · store-family L1-2 `is_placeholder_anchor` (→ C2-9) · store-family L1-3 diagnostics
surface (→ NOTE) · LF L1-3/4/5 (→ C2-14/15/12).

---

## 6. Recommended sequence

1. **One architect decision — F1-2's carrier form:** add `pc` to `storeList` (the ADR's chosen
   resolver then works; recommended) or re-key `violation(vsq_id, load_pc)` with a one-line ADR
   amendment. Then align RAW §8's body to its header.
2. **One ruled-shape choice — F1-1:** shape fields on the two vector execute ports (recommended;
   g-18 precedent) vs a retained record + declared read surface; correct the three "role
   discharged" claims either way.
3. **One clause — F1-3:** "a VSQ entry with no allocated cflows satisfies neither retire fact"
   at Block §0, PSQ §3.1a/§3.4/§3.8, parent §3.4.
4. **One reconciliation text pass (~40 items):** the C1 list (route rows W2/W4/W6a/W18a/W21,
   `seqnum`, `stale_epoch`/`stale_count`, link-head home, `write_addr` bound, LoadUnit s3 assert,
   the stale-open cluster, ADR:128, CONTEXT.md stamps, LRQ header, Block:492/:678, TB `cmd` +
   credit term) and the C2 list.
5. **Re-run the two mechanical gates before re-claiming "zero open flags":** the flag census
   (`grep` for live open markers — this round's run finds exactly the C1-12 set) and the W-row seam
   matrix (the demonstrated unit; it caught 6 of this round's 12 route/carrier C1s). Batch-1 lane
   work can start in parallel on the families with no F1 (SF/LF report their files
   acceptance-ready modulo their listed C2s).

---

## 7. Panel roster

| Panel | Files | Assigned rulings | Headline result |
|---|---|---|---|
| BP | Block, LSQParentCL | 24 | conditional pass; F1-2 (SSCL side), C1-1/2/3/4/7/10/16/17 |
| SF | PSQ, StoreUnit, VSQ | 35 | no F1; C1-12's g-7/g-10 tombstones, C1-5/9; ledger conserves |
| LF | LoadUnit, LRQ, VLQ, RAR, RAW | 28 | no F1; C1-11/13/15, F1-B partial at §3.3; lifecycle closed |
| VF | VectorLSQ, LQSupport, MergeBuffer, StoreSetCL, TB | 22 | F1-1, F1-2, C1-6/12/16/18/19; g-9 two-tone confirmed |
| FA | whole set + ADR/plans/CONTEXT/status/fixlogs | §12–§19 matrix | fidelity PASS; record-layer C1-12/13/14; ledger clean; D5 out of scope |
| XC | whole set (seams) | 9 tasks | C1-1…C1-9 route-side cluster; frontiers/ledger/constants clean |

*Report by the main agent from the six panels' reports plus first-hand verification; snapshot
`/tmp/lsqv2rev` = `git archive HEAD` at `eabc1d9e625a623d5340a36aafd4bbba28188727` (md5-verified
against `git show HEAD:` for the sampled files). No file outside `docs/reviews/` was modified.*

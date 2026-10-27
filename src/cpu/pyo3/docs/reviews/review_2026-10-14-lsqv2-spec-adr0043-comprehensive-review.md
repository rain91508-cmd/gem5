# Independent Comprehensive Review — LSQv2 spec set vs ADR 0043 and the LSQv2 plan-sets

- **Date:** 2026-10-14
- **HEAD:** `004886cdf8` (`docs(lsq-v2): audit-repair round — fix all 18 findings from the two G-41..G-49 audits`)
- **Scope:** the 15 `LSQv2_*` specs in `src/cpu/pyo3/docs/block_spec_cl/`; authority ADR `0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` (§1–§20); the three LSQv2 plan-sets under `docs/superpowers/plans/`; the four `tools/diag/` gates; `docs/status.md`.
- **Independence:** this review was produced **without reading any file under `docs/reviews/`**. Only the specs, the ADR, the plan-sets, the gate tools, and `status.md` were read. Where a finding rests on a file:line, that cite was re-checked directly by the reviewer; reviewer-supplied findings that could not be reproduced are recorded and **rejected** in §7.

---

## 1. Verdict summary

| Question | Verdict | Headline |
|---|---|---|
| **Q1 — Have all ADR 0043 + plan-set design changes been faithfully updated into the spec?** | **YES at the mechanism/normative level, but NOT fully certified.** | All §1–§20 mechanisms have homes and every checked ruling's producer↔consumer pair co-occurs; retirements are clean. But **Gate 2 — the ADR's own ruled cross-file acceptance gate — FAILS at HEAD (exit 1)**, and a small set of residues are half-applied or unowned. |
| **Q2 — Is the updated spec consistent, clear, self-contained, logically coherent?** | **Mostly, with named defects.** | One **arithmetic contradiction in a normative value** (`2·VLQSize`), one **formula-vs-prose self-contradiction** (`uopNum`), phantom citations (`ADR §2.3`, `Block §2` for `lq_snap`), an undefined-but-normative term (`lq_snap`), naming drift (`vsq_snap`/`sq_snap`, `cflow_hint`/`tlb_hint`), one frontier-count label collision, and register/record staleness. No mechanism-level contradiction that changes the architecture. |
| **Q3 — Duplicated specification / redundant functionality?** | **Substantial deliberate duplication; no unjustified redundant mechanism.** | Normative rules are restated in 4–15 files; statements are *mostly* identical, but several restatements have **already drifted** (M3/M5/M7/M8 below) — duplication is the drift engine. The twin-bit pairs (`done`/`complete_pending`, `scheduled`/`pass_in_flight`, `mdp_wakeup`+poll) are justified in place. |

**Bottom line:** the LSQv2 spec set is a faithful and unusually well-tombstoned translation of ADR 0043 — the architecture survives this pass unchanged. It is **not yet certifiable as "closed"**: the ADR's own four-gate acceptance suite is not green (Gate 2), one normative age-key identity is arithmetically false, one G-35 field is specified-but-unwired, and the record layer (ADR Status line, `status.md`) contradicts HEAD. **Recommendation: do not open Batch-1 on the current "closed" claim; fix the two blockers and the record layer first.**

---

## 2. Mechanical gate baseline (the ADR's own certificates)

The ADR §20 closing note makes four mechanical gates the precondition for any further "closed" claim. Re-run at HEAD `004886cdf8`:

| Gate | Tool | Result | Note |
|---|---|---|---|
| **Gate 1** — live-open-flag census | `tools/diag/open_flag_census.py` | **PASS** (exit 0) | 396 markers; 0 unregistered live; 30 registered items, all in `status.md`. |
| **Gate 2** — W-row seam matrix | `tools/diag/wrow_census.py` | **FAIL** (exit 1) | `rows=28 ok=1 mismatch=17 unresolved=10 comparisons=51`. The ADR G-47 acceptance is `mismatch=0 unresolved=0`. |
| **Gate 3** — unlisted-dependent census | `tools/diag/homes_dependent_census.py` | **PASS** (exit 0) | `clean=72 with-unlisted=0`. |
| **Gate 4** — applied-form search | `tools/diag/applied_form_census.py` | **PASS** (exit 0) | `clean=27 failures=0`; but **45/72 rulings carry no `asserts:` clause** (see M-14). |

Gate 2's failure is **not** a stale `/tmp` artifact: re-run from scratch at HEAD with the current tool (`md5 e7fa310113d4c6596efab19b030a4edc`) it reproduces 28/1/17/10. Block §7 itself carries the measured admission: *"(Measured status note: at this pass the tool is not yet green …)"* (`LSQv2_Block_Spec.md:617`).

---

## 3. Findings (fidelity / application residues)

Severity: **BLOCKER** = defeats a "closed" certification or is a correctness/arithmetic hole in a normative value; **MAJOR** = real defect that misleads an implementer or breaks traceability, locally fixable; **MINOR** = clarity/consistency/housekeeping.

### A. Fidelity and application residues

#### A-1 [BLOCKER] Gate 2 is red; the set cannot be mechanically certified as closed
- **Evidence:** `python3 tools/diag/wrow_census.py` → `exit 1`, 17 mismatch + 10 unresolved. The 10 unresolved are *by construction* (external callees DTLB/D-Cache/WriteBack/NSQ, parent-internal rows, non-call rows W9/W17/W21), so the ruled acceptance `unresolved=0` is **unsatisfiable under the gate's own rules** even for a perfect spec set. The 17 "mismatch" rows mix three causes:
  - **tool-calibration false positives** — the Parent payload cell backticks prose, cross-references and superseded names, contradicting G-47's premise ("the house convention backticks every load-bearing payload field"). Examples at `LSQv2_LSQParentCL_SubBlock_Spec.md:59` (live backticked `mark_range_committed(start, num)` described as superseded), `:139` (`free_credits +=`, `psLsElem` in rationale prose), `:80` (former `store_addr_writeback(vsq_id, …)` form);
  - **parser defects** — `split_row:193` does not honor `\|`, so `set_executed`'s `fault: none | (…)` cell (`VSQ §1.2`) truncates to an empty set (W19); `idents:139` drops a whole token when it merely contains `/` or `.` (W4b); `port_rows:227` cannot see VSQ §1.2's input row (payload in the Port cell, W20) or WriteBack's `Signal|Width|Description` tables (W15);
  - **real residuals** — one declaration seam, A-6.
- **Why BLOCKER:** the ADR's own process rule ("verified by four mechanical gates **before any further 'closed' claim**") is violated. Either fix the gate (preferred, first), or re-rule the acceptance as `unresolved = 0 over resolvable rows`, and record Gate 2's status honestly.

#### A-2 [BLOCKER] The load-side safe distance `2·VLQSize` is arithmetically false at the adopted configuration
- **Normative claim:** `LQIdW = IdxW(VLQSize) + 2`, and "Safe distance `2^(m−1)` = `2·VLQSize`".
- **Counterexample:** `VLQSize = 120` (`LSQv2_Block_Spec.md:172`, V13) ⇒ `IdxW(120) = ceil(log2 120) = 7` ⇒ `m = 9` ⇒ `2^(m−1) = 256`, while `2·VLQSize = 240`. The identity holds on the store side only because `VSQSize = 128` is a power of two (`2·128 = 256`).
- **Sites:** `LSQv2_Block_Spec.md:58`, `:123`; `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:27`, `:198`; `LSQv2_LoadQueueRAR_SubBlock_Spec.md:73`, `:181`; ADR §20 G-33. (Plan-set inv. I2 requires a *formula*, not an identity.)
- **Fix:** state the load safe distance as `2^(IdxW(VLQSize)+1)` (= 256) and **delete "= `2·VLQSize`" on the load side**.

#### A-3 [BLOCKER] `dst_initialised` is specified-but-unwired and unread, while its register claims the file is complete
- **Evidence:** `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:65` declares `entries[i].dst_initialised`, whose set edge is "**the MB family's pass to carry — no VLQ port carries it today**"; `:206` repeats that "the port/W-row that carries that set … **does not exist yet**", yet `:210` concludes "**No open item remains in this file**".
- **Impact:** ADR §20 G-35's requirement — "the VLQ records whether the destination has been initialised" — is not delivered. Independent grep confirms **no reader** of the flag anywhere; the MergeBuffer's own `elem_valid` bitmap/`complete_pending` are the de-facto detectors (`MergeBuffer §2/§3.1`).
- **Fix (either):** declare the MB→VLQ set edge and its W-row, **or** delete the field and state that the MB bitmap is the sole first-arrival detector. Then correct §8's "no open item" sentence and register the remainder with an owner + blocking batch (plan skeleton §2).

#### A-4 [MAJOR] `kill_real_complete` has a producer and an identity, but no declared route to its consumer
- **Evidence:** LRQ declares `kill_real_complete(tid, lrq_idxs ≤ LRQSize)` → `fu_real_complete(cluster_id, iq_local_id)` (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:71`), and G-34 supplies the identity pair (`:40`, `:89`). But `kill_real_complete` occurs **exactly once** in the Parent, inside the W6a `generation_alloc` prose (`LSQv2_LSQParentCL_SubBlock_Spec.md:60`) — there is **no W-row routing it to the IQ** (compare W15, which routes the MergeBuffer's `fu_real_complete`).
- **Impact:** H13's no-pass kill compensation now has identity, rate and producer, but **no declared delivery path**; an implementer wiring W6a as written would not route it. This is the residue of the old "B19: 0 consumers" item, reduced but not closed.
- **Fix:** add the routing row (a W6-family or W15-family row into the IQ) or state explicitly that the LRQ's `kill_real_complete` is a free-internal interface carried on an existing W-row.

#### A-5 [MAJOR] Gate 4 does not cover the pre-G-24 rulings
- **Evidence:** `applied_form_census.py` reports **`NO asserts: CLAUSE` for M1–M6 and all 16 id-less §20 bullets**; only 27/72 rulings carry predicates. G-24 ruled that *any* §20 ruling that introduces a field, a payload or a formula carries an `asserts:` clause.
- **Impact:** the row-level defect class G-24 exists to catch is only checked for the rulings written after G-24. M4's historical `field_idx` load-row defect is exactly this class.
- **Fix:** retrofit `asserts:` to M1–M6 and the id-less bullets (or rule them out of scope explicitly).

#### A-6 [MINOR] Parent W18b vs LoadUnit `amo_pending` declaration seam
- Parent §1.2b W18b (`LSQv2_LSQParentCL_SubBlock_Spec.md:35`, `:75`) says the Q-5′ read carries the vector ordering marks (`sq_snap`, `ss_dep`, `aq_class`, `strictly_ordered`, `pc`); LoadUnit §1.1's `amo_pending` row (`LSQv2_LoadUnit_SubBlock_Spec.md:61`) declares only `(lq_idx → sq_phys_idx)`. The marks *are* described as reaching §3.3 #1 via the pending table (`:58`), so the mechanism agrees; only the port row under-enumerates. Add the marks to `amo_pending`'s Payload cell or cite §3.3 #1 from W18b.

---

## 4. Findings (coherence / clarity / self-containment / logical coherence)

#### B-1 [MAJOR] `ADR §2.3` is cited as authority at eight spec sites, but the ADR has no §2.3
- **Evidence:** 8 hits set-wide (`LSQv2_Block_Spec.md:178`, `:198`, `:240`, `:242`, `:248`, `:710`, `:788`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:99`, `:381`), plus ADR `:233` — while the ADR's own §20 ORBSize bullet concedes *"the ADR has **no** §2.3, so the former 'this section' pointer was phantom"*. The sentence being cited ("for the dispatch→STA window only") lives in **ADR §2**.
- **Fix:** replace `ADR §2.3` → `ADR §2` (or cite §20's reconciliation) at all sites and correct ADR `:233`.

#### B-2 [MAJOR] Block §2.1's `uopNum` formula clamps while the same cell forbids clamping
- **Evidence:** `LSQv2_Block_Spec.md:159` states the formula as ``min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), **8**)`` and, in the same cell, "an instruction whose product exceeds the field's range … is judged an **ILLEGAL INSTRUCTION at decode**, i.e. a **reject, not a clamp**" (and "the earlier … 'the field clamps' derivation is **withdrawn**"). The trailing `, 8)` is the rejected clamp.
- **Fix:** state the decoder contract `LMUL×(nf+1) ≤ 8` and drop `, 8)` from the formula.

#### B-3 [MAJOR] `lq_snap` is normative in four files but defined nowhere
- **Evidence:** normative uses in `LSQv2_Block_Spec.md:569` (§6.6), `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:110`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md:43`, `LSQv2_LSQParentCL_SubBlock_Spec.md` (§3.2 order 5). Block §0 has a full `sq_snap` row (`:48`) but **no `lq_snap` row**, and Block §2 does not record the ROB's `vsq_snap`/`lq_snap` fields; VLQ `:110` and LRQ `:43` both cite "Block §2" where no row exists.
- **Fix:** add an `lq_snap` row beside `sq_snap` in Block §0 (the LQ/VLQ allocation frontier at the instruction's dispatch position) and re-point the two citations.

#### B-4 [MAJOR] `vsq_snap` and `sq_snap` are the same frontier under two unreconciled names
- **Evidence:** Block §0 `sq_snap` (`:48`) is "the VSQ allocation frontier at the instruction's dispatch position, taken BEFORE the instruction's own SQ/LQ halves reserve"; the squash path uses `vsq_snap` exclusively (Block §6.6; Parent §3.2 orders 2/3/7b/8; VSQ §1.1; PSQ §3.7). No file states the two are identical.
- **Fix:** one sentence in the `sq_snap` row (`vsq_snap` = the ROB-stored name for `sq_snap`) or rename to one symbol.

#### B-5 [MAJOR] `cflow_hint` and `tlb_hint` carry the same `lrq_idx` with no alias statement
- **Evidence:** Block §3.1's `dcache_load_pa_req`/`LoadDCacheResp` rows say `cflow_hint := lrq_idx`; the DTLB rows say the load-side `tlb_hint` *is* `lrq_idx`. Two interfaces, two names, one value, no reconciliation — the set reconciles every other twin.
- **Fix:** one alias sentence, or unify the name.

#### B-6 [MINOR] PSQ §3.8 labels the frontier set "four" while the set-wide rule is five
- **Evidence:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:250` says "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`", while Parent §3.4 states "the frontier count is FIVE … a reader who finds 'four' anywhere in the set has a stale copy", and Block §0/§3.6 and VSQ say five. PSQ qualifies in-place (it names the fifth sibling `data_ready` and scopes its four to the facts this structure drives), so this is a **label collision**, not a mechanism error.
- **Fix:** title the PSQ list "the five frontiers (the four produced/consumed here plus the sibling `data_ready`)".

#### B-7 [MAJOR] ADR carries two live minimal-tier ORB numbers (4/20 vs the ruled 8/24)
- **Evidence:** ADR `:195` (§17 sizing) and `:233` (§20 ORBSize bullet) both state `ORBSize = 4 < MaxFlowNum = 16` / "minimal: 20 ≥ 16", while **G-46** rules `ORBSize := PSQSize/2 = 8`, pool `20 → 24`. The specs correctly follow 8/24 (`Block §2.2`/`§2.4`/`§2.6`).
- **Fix:** strike/tombstone the 4/20 statements in ADR §17 and §20, pointing at G-46.

#### B-8 [MAJOR] The ADR Status line undercounts its own §20 ruling range
- **Evidence:** the Status line enumerates "(**G-23…G-40**)", but §20's content runs to **G-49** (G-41 `cflow_hint`, G-42 mark-and-drain, G-44 NC head-hold, G-45–G-49), and every spec cites G-46/G-48/G-49.
- **Fix:** extend to `G-23…G-49`.

#### B-9 [MAJOR] Record layer contradicts HEAD (`status.md` unreconciled; ADR Status line stale)
- **Evidence:** `status.md`'s Open Issues still list the 2026-10-09 blockers as OPEN — `kill_real_complete` "0 consumers", "LRQ dual `scheduled` writers", "RAR §3.4 query-bound contradiction", "`write_addr` has no Nack signal". At HEAD these are substantively addressed: G-34 supplies the identity; LRQ `:102`/`:110`/`:194` now give `scheduled` a single setter + `pass_in_flight`; RAR §3.4 is ruled by G-37; the `write_addr` slot tuple carries `nack:1` (`StoreUnit §1.2`, `PSQ §1.1`). The ADR's own "Application state — corrected 2026-10-07" paragraph is similarly behind.
- **Impact:** the project's status board and the authority's status line both mislead a reader about what remains open.
- **Fix:** reconcile `status.md` and the ADR Status line against HEAD; the ADR already (correctly) names a review adjudication doc as the authoritative open list, so point both at it.

#### B-10 [MINOR] `StoreSetEnable` is named in StoreSetCL §5 but has no Block §2 row
- `LSQv2_StoreSetCL_SubBlock_Spec.md:157` collapses the v1 knobs into a `StoreSetEnable` param "plus the Block §2.3 row 'Vector-store LFST enable'", but Block §2 (the declared single source of every constant) contains the row wording, not the token `StoreSetEnable`. Add the row name or cite the Block row only.

#### B-11 [MINOR] I11 "No-Uncache" §5 boilerplate is not carried set-wide
- Plan-set spec-set §2 mandates the line in any memory-touching spec's §5. It is present in Block, LRQ, LoadUnit, Parent, MergeBuffer, PSQ, TB, but absent from StoreUnit, VLQ, VSQ, RAR, RAW, StoreSetCL, VectorLSQ. The substance is centralized in Block §0 I11 / §5, so this is a consistency deviation, not a hole. Add a one-line "I11: see Block §0/§5" reference to the §5 sections.

#### B-12 [MINOR] `squashed_num` vs `squashed_sq_idx` (documented in-file seam, PAR-23)
- Parent §3.2 row 8 and StoreSetCL §1.1 carry the same VSQ-id flush boundary under two names; both files document the seam. A rename should touch both together.

#### B-13 [MINOR] Block §5.3 vs DTLBProbeCL §8 on probe-skip-decision ownership (reviewer-reported; not independently re-derived here)
- Block §5.3's slice table assigns "probe-skip mechanics" to DTLBProbeCL, while `DTLBProbeCL_SubBlock_Spec.md` §8 says the `(tag, skip)` port is driven by LoadUnit §1.2/§3.2 #2 and that the file "neither realises them nor supersedes them". Reconcile the Block §5.3 row.

#### B-14 [MINOR] Empty stray file in the spec directory
- `src/cpu/pyo3/docs/block_spec_cl/13 order 5p` — 0 bytes, untracked (mtime 2026-10-11). Likely a shell-redirect accident from a prior pass. Delete.

---

## 5. Duplication and redundancy

### 5.1 Duplicated normative specification (drift-prone)
These rules are restated across many files; the statements are *mostly* identical, but the restatements are where the drift above was found:

| Rule | Sites | Status |
|---|---|---|
| Participation formula `[vstart, min(vl,vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))` | ~10 files, ~15 sites (Block ×7, MergeBuffer ×11 mentions, LoadUnit, StoreUnit, VLQ, VectorLSQ, TB, Parent) | **Identical** (G-13's uop-range term present everywhere) — but the highest-churn restatement in the set. |
| Five VSQ-id frontiers + the `sta_done`/`drained`/`visibility`/`retire_ready`/`data_ready` facts | Block §0/§3.6, Parent §3.4, PSQ §1.2/§3.8, VSQ §0/§8, LRQ §0, RAW, StoreUnit | One label collision (B-6); otherwise identical. |
| Credit arithmetic (`PSQCredits = PSQSize + ORBSize`, bundle bound `≥ MaxFlowNum + 2·(StoreInsertPorts−1)`, tiers 80/24) | Block §0/§2.2/§2.4/§2.6, PSQ §3.0/§3.7, Parent §3.1, ADR G-27/G-28 | Identical in the specs; the **ADR** carries a stale 4/20 (B-7). |
| Bank geometry / `bank_map` / reverse bank map | Block §0/§2.1, ADR §1, PSQ, MergeBuffer, LoadUnit | Identical. |
| Squash range payload `(tid, boundary_rob_idx, <snap>, include)` | Block §6.6, Parent §3.2, VLQ, VSQ, PSQ, LRQ, RAR, RAW, MB, StoreSetCL, TB | Payload identical; **naming divergent** (B-3/B-4/B-12). |
| TLB hint / epoch / `tlb_txn` table | Block §2/§3.1, LoadUnit, StoreUnit, PSQ §1.3/§2, DTLBProbeCL, ADR G-11/G-16/G-20/G-29 | Identical; the `lrq_idx` alias is unstated (B-5). |
| One `fu_real_complete` per vector uop (early/real/kill) | Block §3.1, LoadUnit §3.8, LRQ §3.7, MB §3.2/§3.3 | Identical. |

**Assessment:** the duplication is *deliberate* (each block spec is meant to be self-contained), and no two restatements were found to disagree in mechanism. But the duplication has already produced measurable drift, so the highest-churn rules (participation formula, squash payload, frontier set, credit arithmetic) should be reduced to **one normative home + citations**, with the restatements reduced to a one-line pointer.

### 5.2 Redundant functionality / overlapping carriers (all justified in place — report-only)
- MergeBuffer `done` vs `complete_pending` (MB §2/§3.2): candidate-vs-fired; the specs argue the distinction.
- LRQ `scheduled` vs `pass_in_flight` (LRQ §2/§3.3): birth-vs-reselection writer pairs; the split is what makes the kill path disjoint.
- `mdp_wakeup` fast-path + frontier poll (StoreSetCL §3.3, LRQ §3.2): belt-and-suspenders; the poll is normative and the event is spurious-benign.
- No unjustified redundant mechanism was found.

### 5.3 Retirements are clean
Grep audit for `UnalignQueue`, `xhold`, `uq_pending`, `paddr2`, `sc_released`, `st_data_ready_vec`, `VecUopEntries`, `boundary_vsq_id`, `credit_return`, `storeSetHit`, `rar_reg`, `has_mask`, `data_bytes`, `line_idx`, `reg_offset`, `ssid` returns only struck/tombstone occurrences. No deleted mechanism is described as live.

---

## 6. Explicit answers

**Q1 — Are all ADR 0043 / plan-set design changes faithfully updated into the spec?**
Yes at the mechanism level. Every §1–§20 mechanism has a home; every ruling checked (M1/M2/M4/M6, G-1/G-3/G-5/G-11/G-18/G-31/G-33/G-35/G-38/G-41/G-42/G-45/G-48/G-49) has both producer and consumer co-occurring; the plan-sets' inventory, skeleton, ADAPTs, gather/scatter mechanisms and AMO package are reflected with correct supersession markers; the deleted mechanisms are tombstoned. **But three application residues remain**: Gate 2 is red (A-1), the load age-key identity is wrong (A-2), and one G-35 field is specified-but-unwired (A-3). Two further items are unowned rather than unfaithful (A-4, A-5).

**Q2 — Is the updated spec consistent, clear, self-contained, logically coherent?**
Substantially. It is internally strong at the seams (Gate 3 finds zero unlisted dependents; the retirements and the tombstone discipline are the best in this project's spec history). It is **not yet fully coherent**: one arithmetic contradiction in a normative value (A-2), one formula/prose self-contradiction (B-2), one phantom ADR citation used as authority (B-1), one undefined-but-normative term (`lq_snap`, B-3), two naming-drift pairs (B-4, B-5), one count-label collision (B-6), and a record layer that contradicts HEAD (B-7, B-8, B-9). None of these changes the architecture; all are local fixes.

**Q3 — Duplicated specification or redundant functionality?**
Yes to duplication (deliberate, extensive, and now demonstrably drift-prone); no to unjustified redundancy. Recommend a "single normative home + citation" sweep for the four highest-churn rules.

---

## 7. Verification corrections (reviewer claims I rejected after re-checking)

I verified every headline reviewer finding against HEAD. Three claims did not survive:

1. **"Gate 2's counts are stale / not HEAD-reproducible."** **REFUTED.** I re-ran `wrow_census.py` from scratch at HEAD — `exit 1`, `28/1/17/10`, identical. The reviewer (which had no shell) inferred staleness from `/tmp` captures; the counts are live. Gate 2's red stands (A-1).
2. **"The DTLBProbeCL E2 addendum is still not-yet-authored."** **REFUTED.** `block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` now carries `memory_type` (19), `tlb_hint` (34), `atom_w` (7), `DTLBPorts = 7` (6), `epoch` (31) — G-6's addendum was authored. The TB §185 line is about a carrier *name*, not the artifact's absence.
3. **Two stale-residue claims (`mdp_wakeup`'s `tid` "still the register's"; a live `FLAGGED` LMUL×(nf+1)≤8 presentation).** **NOT FOUND.** Set-wide grep for "still the register" hits only the CLOSED `ssid`/`storeSetHit` item (`StoreSetCL:239`); grep for live `FLAGGED` markers returns **zero**. Rejected.
4. **"PSQ §3.8's 'four' is a hard contradiction."** **DOWNGRADED.** PSQ qualifies it in-place (it names the fifth sibling `data_ready` and scopes its four to this structure's facts). It is a label collision with the set-wide "five" rule, not a mechanism contradiction (B-6).
5. **"I11 Uncache boilerplate missing from PSQ/MergeBuffer."** **PARTLY REFUTED.** Those two do contain "Uncache"; the actual set missing it is StoreUnit, VLQ, VSQ, RAR, RAW, StoreSetCL, VectorLSQ (B-11).

---

## 8. Recommended actions (ordered)

1. **Fix the instrument before trusting it (A-1).** Repair `wrow_census.py` (`\|` handling; stop dropping signature tokens for interior `/`/`.`; resolve the Port-cell payload form; add an `EXTERNAL/NO-CALLEE` class printed but not counted), then re-rule the acceptance as `unresolved = 0 over resolvable rows` and re-run. Do not certify closure on Gate 2 until it is green.
2. **Fix the two normative-content blockers:** A-2 (`2·VLQSize` → `2^(IdxW(VLQSize)+1)`), A-3 (`dst_initialised` declare-or-delete + correct §8).
3. **Close the routing gap** A-4 (`kill_real_complete` → IQ row).
4. **Reconcile the record layer:** B-7 (strike ADR 4/20), B-8 (Status line to G-49), B-9 (`status.md` + ADR application-state vs HEAD). These are the items most likely to mislead the next reader.
5. **Fix the local coherence defects:** B-1 (`ADR §2.3` → `ADR §2`), B-2 (`uopNum`), B-3 (`lq_snap` row), B-4/B-5 (alias statements), B-6 (frontier label).
6. **Retrofit `asserts:`** to M1–M6 and the id-less §20 bullets (A-5), and extend Gate 4's coverage.
7. **Duplication sweep** (Q3): reduce the participation formula, the five-frontier definitions, the credit arithmetic and the squash payload to single normative homes with citations.
8. **Housekeeping:** delete the stray `block_spec_cl/13 order 5p`; add/point the I11 boilerplate; reconcile Block §5.3 vs DTLBProbeCL §8; name the `StoreSetEnable` row.

---

## 9. Method appendix

- **Sources read:** ADR 0043 in full (§1–§20, all 63 §20 bullets); the 15 `LSQv2_*` specs (targeted section reads + set-wide greps); the three LSQv2 plan-sets; the four `tools/diag/` gate sources and their outputs; `DOCS/status.md`. **No file under `docs/reviews/` was read.**
- **Delegation:** four independent read-only reviewer passes were run in parallel (W-row seam verification; half-applied/stale-residue hunt; plan-set fidelity; coherence/duplication/self-containment), each instructed not to read `docs/reviews/`. Every headline finding was then re-verified by the reviewing agent against HEAD; §7 records the corrections.
- **Limits:** the reviewers had no shell and worked from reading; the reviewing agent executed the gates and re-checked citations. This review checks the *specification*, not the RTL or the CL model; no test was run (the spec set has no `LSQv2_*` test directories or `block_testplan/LSQv2_*` files yet — an expected pre-implementation state, but note Block §0 I8 correctly marks itself PENDING F-56 rather than satisfied).
- **Gate commands:** `python3 tools/diag/open_flag_census.py`, `wrow_census.py`, `homes_dependent_census.py`, `applied_form_census.py` (run from `src/cpu/pyo3/`).

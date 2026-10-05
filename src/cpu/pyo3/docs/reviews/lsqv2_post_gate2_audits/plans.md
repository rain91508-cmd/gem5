# LSQv2 spec-set audit — RELATED PLAN-SETS vs live spec text

Auditor: independent. Repo `/home/chenpeng/gem5_workspace2`, HEAD `ad9903b463`. Live set = the 15
`src/cpu/pyo3/docs/block_spec_cl/LSQv2_*.md`. Every claim below is grep-verified against live text
(no fixlog / plan-set Status / ADR Status line was trusted). Severity: H = design change missing or
contradicting ADR 0043/sibling spec; M = blocks/misleads; L = editorial.

Headline: **no ruling of the prior authorities (response §8.1–§8.4, plan-set §3.1a, plan-set §6 Gate 0)
is still live-but-superseded, and none is never-applied.** Where ADR 0043 reverses a prior ruling the
reversal is marked in-text at every site found. The defects below are completeness/traceability
defects (M/L), not live contradictions.

---

## A. Ruling survival matrix (Q-1…Q-13, F-57/F-58/F-62, seqnum ban)

| # | Ruling (one line) | Home in live text | Class |
|---|---|---|---|
| Q-1 | MDP wait = perf mechanism; strict = defensive, "stricter is desired"; strict entries wake only on the frontier poll (no `mdp_wakeup` shortcut). | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:124` (`C_MA` wake incl. `mdp_wakeup-hit` for BOTH strict and non-strict, per-uop gate Q21); `LSQv2_StoreSetCL_SubBlock_Spec.md:119,159`. Text explicitly says strict/non-strict are now identical (ADR 0043 §11 Q21/latest) and the frontier poll is the normative backstop. | **LIVE-AND-APPLIED** |
| Q-2 | **Plan A** confirmed: all flows occupy PSQ slots (`req_num = numLsElem`); masked-off flows born `vec_inactive`; every reserved flow emits an STA bundle with `vec_active`. | Reversal marked: `Block:58` (I1), `Block:541`, `VectorLSQ:16,98,177`, `PSQ:16,102,163`. Q-2(a) (execute-side mask transport) survives: `Block:293,312`, `LoadUnit:114`, `MergeBuffer:73`. | **SUPERSEDED-BY-ADR-0043-AND-CORRECTLY-MARKED** (+ (a) LIVE) |
| Q-3 | Storage is **per-flow**: one PSQ physical slot per flow, per-flow addresses, per-slot scalar-shaped forwarding. | Reversed by ADR 0043 §1/§2 (coalesced cflows, free-list): `PSQ:11,18`, `Block:542`. No live "one slot per flow" / `req_num = numLsElem` text remains (grep = 0). `Q-3` is still cited only as the *ancestor* of the surviving `VStoreDataPorts`/`VStdEntries` bound (`Block:159`). | **SUPERSEDED-AND-MARKED** (ancestor cited; local constant finds a home in Block §2) |
| Q-4 | Explicit `field_idx` + `chunk_idx` in `VecLSQUop` (no `mod` arithmetic in the LSQ); Indexed+Segment in scope. | `Block:279-283` (`field_idx`/`chunk_idx` in the `VecLSQUop` payload); `Block:296,547`; `VectorLSQ:81,95,162` (SEGMENT `field_idx` per uop, address formula). Supersedes the `(nf+1)·(VLEN/EEW)` row. | **LIVE-AND-APPLIED** |
| Q-5 | **Withdrawn** (sideband pairing); VLQ entry gains dispatch-latched `pc`/`sq_snap`/`ss_dep{valid,sq_idx,strict}`. | Reversed by Q-5-amended (below), not by ADR 0043. The entry-fat wording survives nowhere; `Block:251`, `LoadUnit:58`, `VectorLSQ:16` all cite the amended form. | **SUPERSEDED-AND-MARKED** (self-supersession, marked) |
| Q-5' (amended) | New home = **LoadUnit-internal pending table** `{pc, sq_snap, ss_dep{valid, sq_phys_idx, strict}}` keyed by `lq_idx`, written at W1, consumed at the s0–s3 verdict, freed at complete/squash. | `Block:322` (Block §3.6), `LoadUnit:23,58,61,205`, `VectorLSQ:80`. **Incompletely rendered:** the only schema declared is `amo_pending (lq_idx → sq_phys_idx)` (`LoadUnit:61`); no field table carries `pc` / `ss_dep{valid,sq_idx,strict}`. | **LIVE-AND-APPLIED** (with M-level schema gap, see B) |
| Q-6 | `youngest_seqnum` authoritative; `retire_pos` demoted to advisory assertion watermark; VSQ retire walk re-keyed on `rob_idx`. | `Block:250,423`, `VSQ:38,105,197`, `VLQ:110-119`, `ParentCL:124`. ADR 0043 §12 R4 further splits retire/free and R5 amends the gate — both marked in the same sentences. | **LIVE-AND-APPLIED** (re-worded by R4/R5, marked) |
| Q-7 | Delete v1 at cutover; M11 fix = **Block §3 annex** restating the full frozen surface (`LSQExecuteRespBundle` field lists for create_load/store/AMO/SC, `FaultInfo`, ADR 0022 tag scheme, per-port semantics). | `Block:218-254` is the frozen-port half; the bundle half is only a stub (`Block:235` "`LSQExecuteRespBundle` (`create_load(...)`, store/AMO/SC variants)"). | **APPLIED-INCONSISTENTLY** (annex present but not "full"; see C) |
| Q-8 | Not cycle-parity; **±10% report-only** window; StoreSetCL acceptance re-worded from "cycle-equivalent" to window form; new test `perf_window_v1.py`. | `Block:496` (window + "must be RE-BASELINED after ADR 0043"), `VSQ:156` (ROB-head aq timing delta absorbed by the window). **StoreSetCL §3.6 (`:126`) still reads "cycles strictly down … prediction ON must beat OFF" with no window/re-baseline.** | **LIVE-AND-APPLIED** (Block half); StoreSetCL half MISSING (M) |
| Q-9 | "Test truth tables are hand-written; importing the model's classifier as an oracle is forbidden" as an invariant. | `Block:494`, `TestbenchInjection:14,69,92` (three sites). Home is Block §7 (as ruled), not Block §0 — matches the ruling. | **LIVE-AND-APPLIED** |
| Q-10 | F-57 RE-SCOPED: unified ≤64-bit-flow rule; whole-chunk uop = `VLENB/8` 8 B slice flows; ADR 0022's `is_frag1` 1-bit tag final, no encoding change. A-10: VLEN ∈ {128,256,512}. | `VectorLSQ:78,83,95,119`, `MergeBuffer:133,152`, `Block:296`, `TestbenchInjection:57,58,63,93`. VLEN tiers: `Block:132,135,162,188`. **F-57's ADR-0022 blocker and its resolution ("no width change needed") are stated NOWHERE** — only `is_frag1` is used as if settled. | **LIVE-AND-APPLIED** (M-level documentation gap, see C) |
| Q-11 | Batch-0 adopted: TestbenchInjection owns the shared harness (dcache/DTLB responders, PMA truth-table injection, det=1 scheduler, oracle plumbing) as a standalone pre-Batch-1 package. | Content present (`TestbenchInjection:9,69,72,99`); the package name "Batch-0" appears nowhere (grep = 0). | **SUPERSEDED-AND-MARKED** (re-labelled, not re-litigated; naming-only loss) |
| Q-12 | CRLF=0 baseline confirmed; demand Review B state its measurement baseline. | Verified live: **CRLF=0 on all 15 files**; `Block §7 Hygiene` (`Block:501`) restates CRLF=0. The Review-B challenge is a review-process artefact, correctly not carried into the specs. | **LIVE-AND-APPLIED** |
| Q-13 | INV-RECOVER: every dispatch-time physical reference carried by a surviving uop stays dereferenceable after redirect; no aliasing; ready-frontier re-base `min`-rule. | `Block:76` (I19), `Block:482`, `VSQ:23,128`, `PSQ:187,241`. ADR 0043 §12 R1/R4 supersede the *arithmetic* (positions → VSQ ids); the re-key is marked ("re-keyed", "VSQ-id space"). | **LIVE-AND-APPLIED** |
| F-57 | ADR 0022 `is_frag1` 1-bit tag cannot express VLEN>128 whole-chunk fragmentation ⇒ Gate-1 blocker. | Superseded by Q-10 (re-scoped; no encoding change). Surviving half is integrated (`LoadUnit:21`). **The blocker's existence + resolution never recorded** ⇒ a reader cannot reconstruct why `is_frag1` survives. | **SUPERSEDED-AND-MARKED** (resolution narrative absent; L/M) |
| F-58 | PSQ §3.7 frontier re-base unsound; fix = `frontier := min(old_frontier, redirect_ptr)`. | `Block:76` (I19 min-rule, "F-58's min-rule, re-keyed"), `PSQ:187,212,241`, `VSQ:23,128`. Re-keyed into VSQ-id space per ADR 0043 §10. Test `test_frontier_rebase_min.py` is named (`Block:76,482,497`). | **LIVE-AND-APPLIED** |
| F-62 | Cross-page store loses the second fragment's `memory_type`; fix = `write_addr` gains paired `memory_type2`. | Reversed by ADR 0043 §7 (single address + scalar-only UnalignQueue): `PSQ:9,102`, `Block:541`. The residual survives as an **open gap** `[g-6]` (which type the high-side beat carries — `Block:159`, `PSQ:159`). | **SUPERSEDED-AND-MARKED** (residual flagged, not dropped) |
| seqnum ban | `seqnum` never a functional match key; frozen-signature pass-through only; audit line "grep seqnum in functional code = 0" in Block §7. | `Block:251` (§3.1), `Block:497` (§7 audit line), `VLQ:115` (`youngest_seqnum` = diagnostic mirror, ignored functionally), `MergeBuffer:181` (`[g-V8]` flags the *producer*, not a key use). Gaps `[g-V8]`/`[g-14]` remain open but are producer/key-space questions, not violations. | **LIVE-AND-APPLIED** |

### Tally (17 items)

* **LIVE-AND-APPLIED — 11:** Q-1, Q-4, Q-5'(amended), Q-6, Q-8, Q-9, Q-10, Q-12, Q-13, F-58, seqnum ban.
* **SUPERSEDED-BY-ADR-0043-AND-CORRECTLY-MARKED — 5:** Q-2, Q-3, Q-5(original), Q-11, F-57, F-62 *(six markings; Q-2's (a) half is itself LIVE, and Q-5's supersession is self-inflicted by Q-5', not by the ADR — counted once).*
* **SUPERSEDED-BUT-TEXT-STILL-LIVE — 0.**
* **NEVER-APPLIED — 0.**
* **APPLIED-INCONSISTENTLY — 1:** Q-7 (annex under-delivers on the bundle variant lists).

### The §8.8 application record (Gate-0 sweep, task D)

The response §8.8 claims 26 edits / 6 specs. Plan-set §0 + §6 Gate 0 counter-claim **twelve unapplied
§8.1/§8.2/§8.4 edits + Q-6's re-wording**. Verified against live text, the substance of all twelve is
now present: Q-2(a) execute-side mask transport (`Block:293`), Q-2(b)/H1 marker-bundle removal
(`PSQ:16,102,163`), Q-3-amended `VStoreDataPorts` + `VStdEntries` (`Block:159,180`, `StoreUnit:158`),
Q-4 `field_idx`/`chunk_idx` (`Block:279-283`), Q-5' pending table (`LoadUnit:61`), Q-6 rob-keyed walk
(`VSQ:105`), the seqnum ban (`Block:251,497`), F-58 min-rule (`PSQ:187`), F-57/Q-10 flow granularity
(`VectorLSQ:78`), Q-8 window (`Block:496`), Q-9 oracle rule (`Block:494`), INV-RECOVER (`Block:76`).
So Gate 0's **substantive** demand is met. **But the record is still not reconstructible:** the audit's
own CORRECTIONS section (`audit_2026-10-04-gate2-consolidated.md:59-69`) retracts four claims and shows
the sweep's term list was incomplete; no spec carries a §8-edit provenance marker, so a future reader
cannot tell a §8 ruling from a cflow-era replacement without re-deriving it. M-level traceability gap.

---

## B. Plan-set §3.1a defect closure (B-14 / B-15 / B-16)

| # | Defect | Verdict |
|---|---|---|
| B-14 | `Block §3.5(a) #1` ended "… capped by `vl`-derived participation" (reads as a `vl`-capped `numLsElem`). | **LANDED.** `Block:296` reads "the 'capped by `vl`-derived participation' wording is **deleted** — B-14"; restated at `Block:72` (I15), `VectorLSQ:18,83,95`. Grep for the struck phrase finds **only the deletion notes; no live instance**. |
| B-15 | `TestbenchInjection §3` computed `numLsElem` from `(VLEN, EEW, vecMode, vl, nf)`; drop `vl`. | **LANDED.** `TestbenchInjection:58` — derivation is `(VLEN, EEW, vecMode, nf)`, "**`vl` is NOT a formula term**; L3/B-15 confirmed"; negative case at `:63`; test `:93` asserts invariance under a `vl`/`vstart`/mask sweep. |
| B-16 | Nothing stated that `vecMode` is fixed at decode (alignment must not select it). | **LANDED, thrice.** `Block:285` (payload comment), `Block:296` (#1), `VectorLSQ:19` (a dedicated B-16 bullet), `VectorLSQ:78,95,119` (the `UNIT_STRIDE_WHOLE` row), `TestbenchInjection:57,63` (incl. a negative "alignment-dependent fabrication" case). |

All three closed; each is marked with its B-id at the edit site. **No defect here.**

---

## C. Gate-plan / validation obligations (plan-set §7 vs live §6/§7)

### C1. Named A/B test obligations with no home (all verified by exact-name grep)

Absent from every `LSQv2_*.md`: `test_tlbi_park_reissue.py`, `test_stale_store_frontier.py`,
`test_amo_pair_order.py`, `test_admission_bundle_size.py`, `test_dual_class_cbo.py`,
`test_violation_second_carrier.py`, `test_squashed_arg_ignored.py` (A) · `test_mask_participation.py`,
`test_exec_operands.py`, `test_vstd_key.py`, `test_sta_nack_reissue.py`, `test_max_range_release.py`,
`test_capacity_maxflow.py`, `test_capacity_table.py` (B) · `perf_window_v1.py` (Q-8, named in the
response §8.3 itself). **14 of the 15 A/B names have no home**; only `test_frontier_rebase_min.py`
(F-58) landed (`Block:76`).

What actually happened: the ADR-0043 rewrite **re-homed these obligations onto new file names**, which
is legitimate but leaves the plan-set's obligation list untraceable. Verified re-homings:
`test_amo_pair_order` → `LoadUnit:262 test_amo_drain.py`; `test_squashed_arg_ignored` →
`VectorLSQ:167 test_uop_record_free.py`; `test_sta_nack_reissue` → `PSQ:242 test_stale_nack.py` +
`StoreUnit:218 test_sta_miss_fault.py`; `test_dual_class_cbo` → `PSQ:239 test_drain.py` (CBO beats) +
`ParentCL:212 test_placeholder_routing.py`; `test_violation_second_carrier` →
`ParentCL:210 test_violation_arbitration.py` (class-pending bits); `test_capacity_maxflow` /
`test_capacity_table` → `VectorLSQ:162,163` (`test_mode_segment.py`, `test_flow_count_table.py`);
`test_mask_participation` / `test_exec_operands` → `VectorLSQ:165 test_exec_context.py` +
`TestbenchInjection:93 test_vec_uop_stub.py`; `test_vstd_key` → `StoreUnit:224 test_vstd.py`;
`test_tlbi_park_reissue`/`test_stale_store_frontier` → `LoadUnit:264 test_tlbi.py` (the park case is
*deleted* by ADR 0043 §13 R5, so the obligation itself is superseded).
**No test obligation is substantively homeless; the traceability is (M).**

### C2. C-report edits

`test_sc.py` (`PSQ:237`), `test_drain.py` (`PSQ:239`), `test_cause_wake_matrix.py` (`LRQ:194`),
`test_squash_fanout.py` (`ParentCL:207`, incl. the C-11 LoadUnit/StoreUnit rows),
`test_status_aggregation.py` (`ParentCL:209`), `test_decision_table.py` (`LoadUnit:252`),
`test_amo.py` (`StoreUnit`), plus the AMO-drain-gate / AMO-after-undrained-store / C-4-hang obligations
folded into `LoadUnit:262 test_amo_drain.py` and `VSQ:197 test_retire_walk_r1.py` — **all present.**
**`test_commit_scan.py` is ABSENT** (C/G-4's per-cycle commit traversal). Its obligation survives only
as PSQ §3.4 prose; no §6 file is named for it. **M.**

### C3. Spec test files named that no plan-set obligation mentions

~120 files are named across the 15 specs; the large ADR-0043 wave added many with no plan-set ancestor,
e.g. `test_coalesce.py`, `test_orb.py`, `test_r4_retire_vs_free.py`, `test_credit_owner.py`,
`test_nsq_park_promote.py`, `test_nf_encoding.py`, `test_retire_walk_r1.py`, `test_intra_uop_guard.py`,
`test_age_matrix.py`, `test_reverse_bank_map.py`, `test_uop_record_free.py`, `test_visibility_gate.py`.
These are **legitimate new-model obligations** (ADR 0043 §1–§13 mechanisms the plan-set never reached);
they are not defects. Flagged only for the census.

### C4. Test-plan naming obligation (spec-set §0/§2 + Block §4)

`Block:357` and the spec-set skeleton require `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` (and
spec-set §2 "§6 must name concrete test files … links the test-plan file"). **The directory contains
only `BAC_/BPredUnit_/Fetch_/FTQ_Test_Plan.md` — zero `LSQv2_*_Test_Plan.md`.** The obligation is named
in the live spec but unfulfilled on disk. **M** (dangling obligation; the plan-set's `_Test_Plan.md`
tie is the only surviving form of it).

### C5. Capacity / config-sweep obligations

The plan-set's `test_capacity_maxflow`/`test_capacity_table` intent (per-VLEN capacity re-list, F-10)
is partly covered by `VectorLSQ:162,163` and `Block:201,489` (config-sweep asserts), but the
**per-VLEN *numeric* tier table is explicitly deferred** (`Block:162` `[g-4]` "the 256/512 numbers are
set at parameterization. Flagged, not invented"), and `ORBSize`/`NSQSize` have **no value at all**
(`Block:155,157` `[g-2]`/`[g-3]`). ADR 0043 §11 rules the principle only. **M** — capacity obligations
are stated but not dischargeable from the spec set alone.

---

## D. Other traceability defects found while sweeping

1. **M — `LSQv2_Block_Spec.md:235`**: Q-7's Block §3 annex does not restate the `LSQExecuteRespBundle`
   variant field lists (`create_load`/store/AMO/SC) that the Q-7 ruling named. Only `create_vec_load`
   is spelled out (`Block:314`). A v1 caller cannot be ported from the annex alone.
2. **M — `LSQv2_LoadUnit_SubBlock_Spec.md:61` + `LSQv2_Block_Spec.md:322`**: Q-5's dispatch-latched
   pending table has no schema. The amended ruling requires `{pc, sq_snap, ss_dep{valid, sq_phys_idx,
   strict}}`; the only declared surface is `amo_pending (lq_idx → sq_phys_idx)`. `pc` and the
   `ss_dep` triple ride the same table per prose but appear in no field/port row. `[g-V5]`
   (`audit_2026-10-04-gate2-consolidated.md:44`) records the adjacent transport question.
3. **M — `LSQv2_StoreSetCL_SubBlock_Spec.md:126`**: acceptance target still "cycles strictly down, …
   prediction ON must beat OFF" — no ±10% window, no "re-baselined after ADR 0043". Q-8 required
   exactly this re-wording; only Block §7 (`:496`) carries the window.
4. **L/M — F-57**: neither the ADR-0022 fragment-tag blocker nor its resolution (Q-10: "no encoding
   change is needed") is recorded in any live spec. `L` because the *outcome* (1-bit `is_frag1`,
   `Block:121,216`; scalar-only two-fragment machinery, `LoadUnit:17,125`) is correctly live.
5. **L — `LSQv2_Block_Spec.md:216`** claims "no local `...IdxW = ceil(log2(...))` line exists in any
   `LSQv2_*` spec (L7)", but `LoadQueueRAR:31` (`RarIdxW`), `LoadQueueRAW:33` (`RawIdxW`) and
   `VirtualLoadQueue:27` (`LqIdxW`) each still open with exactly that line. Shared-name rots, not
   values (same formulas) — an L-grade violation of the spec-set §0 "no local constant" rule's
   letter.
6. **L — Q-8's ±10% window is not inherited as an "absolute cycle claim" anywhere else**; verified
   that no live spec makes a cycle-parity claim (plan-set §7's "no absolute cycle claim" obligation
   **holds**).

---

## E. Spec-set §0 rules (2026-10-02) — compliance

| Rule | Verdict |
|---|---|
| Cross-references by **file + section**, never line numbers | **HOLDS.** Zero `L###`/`:NNN`-style refs to sibling spec files (the only `:<n>` hits are `conftest.py:209-219` at `TestbenchInjection:16,99` — a code-file ref, not a spec ref). All remaining `(Ln)` tokens (`Block:216,555-557`, `VectorLSQ:191`) are **finding-audit IDs** (L3/L4/L7/L8/L10), not line refs. |
| No local constants | **MOSTLY HOLDS.** Every capacity/width cites `Block §2`; the only exceptions are the three `...IdxW = ceil(log2(...))` lines in D5 above ("only the *home* moved"). No invented numeric literals found. |
| 15-file inventory, no 16th file | **HOLDS.** `ls LSQv2_*.md` = **15**. Q-7's "16th file `LSQv2_Frozen_Ports.md`" option was rejected; the annex lives in Block §3. |
| `docs/block_testplan/LSQv2_*` obligations | **NAMED BUT UNFULFILLED** — see C4. |
| CRLF = 0 | **HOLDS** — 15/15 files, `CR=0` (verified per file). |
| Authority order (plan-set R9 > spec-set > Block §2/§3/§5 > sub-block) | **HOLDS, with the ADR override recorded** — `Block:214` and `Block:334` both state "ADR 0043 supersedes the plan-set's vector sections". |

---

## Severity roll-up

* **H — 0.** No design change from the related plans is missing or contradicted at spec level; every
  ADR-0043 reversal of a §8/plan-set ruling is marked at its site.
* **M — 6:** Block §3.1 resp-bundle annex (D1); Q-5' pending-table schema (D2); StoreSetCL acceptance
  window (D3); plan-set §7 named-obligation traceability, 14/15 names re-homed (C1); missing
  `LSQv2_*_Test_Plan.md` files (C4); capacity tiers `ORBSize`/`NSQSize`/VLEN>128 TBD (C5). Plus
  `test_commit_scan.py` absent (C2).
* **L — 3:** F-57 resolution narrative (D4); local `...IdxW` lines vs Block §3's L7 claim (D5);
  Batch-0/`perf_window_v1.py` name loss (Q-11/Q-8 labels).

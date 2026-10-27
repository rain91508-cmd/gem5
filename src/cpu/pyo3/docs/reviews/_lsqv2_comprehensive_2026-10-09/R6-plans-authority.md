# R6 — Plans & Authority Layer Review (LSQv2 CL Block-Spec Set)

**Reviewer:** Panel R6 (authority layer above the specs: plan set, delta maps, record layer)
**Date:** 2026-10-09
**Mode:** READ-ONLY on all specs/ADRs/plans/status. Single output file = this file.
**Tree:** all citations verified against the current working tree; `git status` over `docs/`+`src` is clean (only an unrelated `o3_core/adr/0050` edit and this review directory), so every finding below is live at HEAD.

**Scope.** Plan set: `docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md` (663 lines), `...-lsq-v2-spec-set.md` (455), `...-refinement.md` (374) · Specs: 15 `LSQv2_*` files + `DTLBProbeCL_SubBlock_Spec.md` in `src/cpu/pyo3/docs/block_spec_cl/` · ADR 0043 (317 lines) · Record layer: `docs/superpowers/o3_execute/CONTEXT.md` (929), `docs/status.md` (2814) · Prior adjudication: `docs/reviews/response_2026-10-08-lsqv2-five-review-response.md`.

---

## Part A — Priority 1: the §7 delta-map convention (verified)

**(a) Presence and convention.** All 15 files that the plan-set skeleton (`2026-10-02-plan-set-lsq-v2-spec-set.md:62-80`) binds to the `_SubBlock_Spec`/`_Injection_Spec` skeleton carry a §7 titled **"v1 Delta (what this retires)"**: the 13 `LSQv2_*_SubBlock_Spec.md`, `LSQv2_TestbenchInjection_Spec.md:167` and `DTLBProbeCL_SubBlock_Spec.md:196`. The convention is uniform: the v1 form named, the v2 replacement, the authority that replaced it, and — since the 2026-10-07/08 rounds — a per-ruling index (bullet + table) of every ADR 0043 ruling touching the file, plus a "Not this file's to apply (registered, not invented)" exclusion list (e.g. `LSQv2_LoadQueueRAW_SubBlock_Spec.md:216-219`, `LSQv2_LoadQueueRAR_SubBlock_Spec.md:187-190`). `LSQv2_Block_Spec.md` uses its own structure (§7 = Validation and Cutover Gate, §8 = v1 Delta and Retirement) — explicitly sanctioned by the plan at `2026-10-02-plan-set-lsq-v2-spec-set.md:82-83` ("The top-level `LSQv2_Block_Spec.md` uses its own extended structure").
**No defect.**

**(b) Cross-file consistency of carried-over / deleted / superseded v1 features — checked token by token.** For each feature a §7 marks deleted/superseded, every occurrence in the other 14 files was mapped to its enclosing section:
`state_psq_credits` (deleted, ADR §12 R2), `sc_released`/`non_spec_release` (fully retired, ADR §17), `rar_reg` (deleted, ADR §17 `g-L13`), `updateLFST`→`mark_store_addr_ready` (§17 `g-P2`), `set_canWB`→`set_can_wb`, the v1 positional "keep-window", `st_data_ready_vec` (retired, Q38/§16 `g-L11`), `older_stores_scanned`, `possible_load_violation`, `violation_check`, `reschedule_to_iq`, `UnalignQueue` (deleted, §15 R4).

Every hit is a **strike record / tombstone / "cited, not restated" row**, never live normative text — e.g. `LSQv2_LSQParentCL_SubBlock_Spec.md:95` carries `state_psq_credits` inside a struck-fields table row reading "**DELETED**"; `LSQv2_StoreUnit_SubBlock_Spec.md:70` states "the former `updateLFST` spelling is struck set-wide"; `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:122` opens "The v1 `older_stores_scanned` commit-hold does not gate anything here." Live sections that mention a struck name do so only to record its retirement (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:131/:133`, `LSQv2_StoreUnit_SubBlock_Spec.md:149`, `LSQv2_StoreSetCL_SubBlock_Spec.md:129`).
**No defect: no deleted v1 feature reappears as live in any file.**

**(c) `DTLBProbeCL`'s scope lock (ADR §20 G-6) and its §8 register.** `DTLBProbeCL_SubBlock_Spec.md:196-208` is a v1-form → LSQv2-form → authority table; `:211-227` §8 registers **all seven** obligations ADR §20 G-6 scoped in, each with its homes inside this file (3-valued `cmd`, E2 `memory_type`+`epoch`, `tlb_hint` on both ports, the `tlb_hint_id` miss arm, the ADR-0022 tag re-spec `[is_sq][is_frag1][idx]`, `DTLBPorts = 7`, `g-P4`'s `tlb_walk_drain(tid)`); `:228-229` records G-20's resolution (the request-side `epoch` carrier) as decided *outside* G-6's lock; `:229-231` records what G-6 did **not** scope (see **R6-F2**). The register matches the ADR exactly; nothing is invented and nothing owed is missing.
**No defect in the spec layer.** (The record-layer consequence of the `:229` item is **R6-F2**.)

---

## Part B — Findings

### R6-F1 · status.md's newest entry states the wrong §20 ruling count, id range and `Homes:` count — and the register carries three other, mutually contradictory values
- **Severity:** F2
- **Where:** `Z:\home\cp\gem5\src\cpu\pyo3\docs\status.md:12`; contradicted by `status.md:25-28`, `status.md:2642`, `docs/reviews/response_2026-10-08-lsqv2-five-review-response.md:446-448`, and ADR 0043 itself
- **Quote:** (status.md:12) "the grill produced **fourteen rulings, `ADR 0043 §20 G-1`…`G-14`** — each with a grep-able `Homes:` clause, taking the ADR's `Homes:` count from **9 → 23**."
- **Defect:** Measured on the tree: ADR 0043 has **45 `§20` bullets**, of which **21 are `§20 G-` rulings ending at `G-22`** (`ADR:287`; `G-7`/`G-8` share one bullet, `G-11a`/`G-15a`/`G-18a` amend) and **99 `Homes:` clauses**. So "fourteen / `G-1`…`G-14` / 9 → 23" is false three ways. The register itself contradicts it: the entry immediately below (`status.md:25-28`) says "**19 in total (`G-1`…`G-19`, `G-7`/`G-8` share a bullet)**" with "`Homes:` count **9 → 28**"; the Open-Issues entry (`status.md:2642`) says "`Homes:` clauses went **9 → 44**"; and the adjudication doc the newest entry itself cites says "twenty-one … `G-1`…`G-21`" with "**9 → 100**". Four values (23 / 28 / 44 / 100) for one quantity whose measured value is 99, and three different ruling counts (14 / 19 / 21) for one §20.
- **Why it matters:** The top board entry is what an implementer reads to learn which rulings are applied. Understating the range to `G-14` hides `G-15`…`G-22` (the `squashed` carrier, the TLB-identity hold, the `(n+2)`-bit age key, the transaction-table edge, `epoch` stamping, FREE-follows-RETIRE, the zero-participation credit release) — all of which *are* in the specs. A wrong count also destroys the record's function as a checklist: you cannot tell "not yet ruled" from "ruled but mis-recorded". This is the same "record says X, tree says Y" class the set has been burned by four times.
- **Fix:** Restate the entry as 21 rulings / `G-1`…`G-22` (with the shared and amending ids noted), `Homes:` 9 → 99, and reconcile or delete the `:25-28` and `:2642` counts, which are pre-`G-20`-`G-22` snapshots.

### R6-F2 · status.md's "0 live open-markers" gate claim is false — `DTLBProbeCL` §8 carries a live open item
- **Severity:** F2
- **Where:** `Z:\home\cp\gem5\src\cpu\pyo3\docs\status.md:18` (and `:33`); counter-evidence `src\cpu\pyo3\docs\block_spec_cl\DTLBProbeCL_SubBlock_Spec.md:229-231`
- **Quote:** (status.md:18) "**Gates on the 15 specs: 15/15 LF-only, 0 malformed tables, 15/15 §0–§8 skeletons, 0 live open-markers, all structural parity at HEAD**"
  (DTLBProbeCL:229-231) "**Open — not decided by §20 G-6:** … **Out of §20 G-6's scope lock — declared by a consumer, absent here, not realised by this pass.** The `probe-skip decision` port `(tag, skip)` that LoadUnit §1.2/§3.2 #2 drives **to this block** … and E3's `memory_type` on `VAProbeReq`/`VAProbePA` (Block §3.4)."
- **Defect:** "0 live open-markers" is the report of ADR 0043 §20's mechanical gate **(i)** (the live-open-flag census). I enumerated every §8 register: the only other "OPEN" markers are struck tombstones (e.g. `LSQv2_MergeBuffer_SubBlock_Spec.md` §8 items 9-10, both "RULED (ADR §20)"), so `DTLBProbeCL:229` is the set's single live open item and the aggregate "0" is false. The item is *properly registered* in the file (home: `Block §5.3` / `LoadUnit §1.2`/`§3.2 #2`), so the spec layer is sound — it is the record's global gate claim that fails.
- **Why it matters:** A false PASS on the live-open-flag census is the exact failure mode ADR §20's process ruling was written to stop ("a gate that reports success on a partial parse is worse than no gate"). It also hides a live interface mismatch: a consumer drives a port this block does not declare, so an implementer following the record would wire nothing.
- **Fix:** Change the gate line to name the one live open item and its home (or open a status.md Open Issue with an owner/batch for the probe-skip port + E3's `memory_type` on the VA-probe ports), and re-run the census as a measured number rather than "0".

### R6-F3 · Plan-set Q7 (test-plan naming / test-dir creation) is still OPEN, contradicted by the plan's own §0 rule, and has no owner
- **Severity:** F2
- **Where:** `Z:\home\cp\gem5\src\cpu\pyo3\docs\superpowers\plans\2026-10-02-plan-set-lsq-v2-spec-set.md:443` vs `:26` and `:96`; `LSQv2_Block_Spec.md:71`
- **Quote:** (spec-set:443) "| **Q7** | Test plans: per-block files or one consolidated file? | **OPEN (default: per-block `LSQv2_<Block>_Test_Plan.md`**, matching `BAC_Test_Plan.md`; plan-set §4 keeps the suite-level view). |"
  (Block:71) "**STATUS: PENDING F-56 — this invariant is a REQUIREMENT, not a met gate.** No `pymtl3/o3-block-tests/LSQv2_*` directory exists yet … plan-set #4's F-56/Q7 (create the directories) is what closes it."
- **Defect:** §0's placement table (`spec-set:26`) already fixes the per-block path as the rule, and §2's extra obligations (`:96`) require §6 to name files under `pymtl3/o3-block-tests/LSQv2_<Block>/` — so the question Q7 marks OPEN is settled everywhere else, yet the decision row still reads OPEN with no owner, no batch and no resolution date. The substantive residue (creating the directories/plans) is real and unowned: `ls -d pymtl3/o3-block-tests/LSQv2_*` returns **0** directories and `docs/block_testplan/` contains no `LSQv2_*` file. The response doc flagged Block I8's old phrasing as VALID; the I8 text is now correctly marked PENDING (good), but it defers to Q7, which nobody owns.
- **Why it matters:** This is an open commitment in the authority layer with no owner — precisely the "bare ADR debt line with no owner" pattern ADR §20 G-7/G-8 *rejected* for the external obligations. The block spec's own gate name-plates Q7 as its blocker, so the record's silence propagates: I8 stays PENDING with no closing path, and no panel can tell who creates the test surface.
- **Fix:** Close Q7 as "per-block — settled at §0", and add an owned Open Issue (owner + blocking batch, per the G-7/G-8 convention) for creating `pymtl3/o3-block-tests/LSQv2_*/` and `docs/block_testplan/LSQv2_*_Test_Plan.md`.

### R6-F4 · One statement the ADR struck is still live and unmarked in the spec-set plan (`spec-set:360`)
- **Severity:** C1
- **Where:** `Z:\home\cp\gem5\src\cpu\pyo3\docs\superpowers\plans\2026-10-02-plan-set-lsq-v2-spec-set.md:360`; authority it contradicts: ADR 0043 `:33`
- **Quote:** (spec-set:360) "- Tests: out-of-order flow arrival → single writeback; masked-off flows (occupy entries, issue no access, write nothing); tail undisturbed vs agnostic; `vstart` skip; …"
- **Defect:** ADR 0043 §2 (`:33`) rules "**Masked-off/skipped flows allocate nothing** … the born-`vec_inactive` PSQ convention is deleted (the entry simply does not exist)", i.e. the opposite of "occupy entries". Every sibling statement of the same class was annotated when the ADR landed — `2026-10-02-plan-set-lsq-v2.md:322` strikes it in place and `:558` carries "**SUPERSEDED (ADR 0043 §2):** masked-off/skipped flows allocate nothing" — but this one row in the W4 vector card was missed. The blanket "SUPERSEDED (ADR 0043 §1–§20)" banner at `spec-set:31` covers it doctrinally, which is why this is C1, not higher.
- **Why it matters:** The response doc adjudicated this class as VALID ("masked-off … occupy entries" contradicted by ADR `:33`); the fix pass annotated two of the three sites and left this one, so the residue is still live. A reader of the vector card alone would still derive the deleted `vec_inactive` convention.
- **Fix:** Add the same strike + one-line supersession note as `:558`.

### R6-F5 · `CONTEXT.md` calls `st_data_ready_vec` "a phantom — it exists in no spec"; it exists in seven spec files
- **Severity:** C1
- **Where:** `Z:\home\cp\gem5\src\cpu\pyo3\docs\superpowers\o3_execute\CONTEXT.md:805`; counter-evidence: grep over `src\cpu\pyo3\docs\block_spec_cl\`
- **Quote:** "_Avoid_: confusing it with `dataValid` (the PSQ entry's own field) or with the **retired** `st_data_ready_vec` (a phantom — it exists in no spec)"
- **Defect:** `st_data_ready_vec` occurs ~22 times across **7** files (`LSQv2_Block_Spec`, `LSQParentCL`, `LoadQueueReplay`, `LoadUnit`, `PhysicalStoreQueue`, `StoreSetCL`, `StoreUnit`). Every occurrence is a retirement record (e.g. `LoadQueueReplay:259` "**RULED by ADR §16 (the fifth frontier `data_ready`). TO**…"), so the *substance* — that the datum is retired and superseded by the fifth frontier — is correct and consistently carried; only the parenthetical "exists in no spec" is literally false.
- **Why it matters:** This is the "in-spec `grep = 0` / `verified` attestation" class that ADR 0043 §20's closing note ordered *deleted rather than re-certified* (4 of 7 were false, 2 unachievable). It has resurfaced in the record layer two days later, in a file whose job is to be the vocabulary authority.
- **Fix:** Reword to "retired set-wide; survives only as strike records in the §3/§7 text" and cite the frontier that replaced it.

### R6-F6 · The census gate's register entries are mutually ambiguous: "RESOLVED — exists and passes" sits beside two OPEN entries calling the same gate untrustworthy, and no record carries the hardened run
- **Severity:** C1
- **Where:** `Z:\home\cp\gem5\src\cpu\pyo3\docs\status.md:2642` vs `:2649` and `:2652`
- **Quote:** (`:2642`) "**[RESOLVED 2026-10-08 — the instrument now exists and passes]** … **Result: 43 rulings parsed, `clean=43`, unlisted=0, exit 0.**"
  (`:2652`) "**[OPEN …] — `homes_dependent_census.py` reports SUCCESS on the wrong denominator; harden it before it is trusted as a gate.** … printed `GATE 3 PASS / exit 0` while parsing **25 of 43** `§20` bullets"
- **Defect:** I ran the gate on the current tree: **`rulings parsed : 45` … `clean=45 with-unlisted=0` … `GATE 3 PASS … exit 0`**, with `M1`…`M6` and every id-less bullet now individually listed — i.e. the denominator defect `:2652` was opened for is fixed (45 parsed = 45 `- **§20` bullets in the ADR; the tool even prints its own coverage), the two-`Homes:`-format bug is fixed (M2–M6 are parsed), and the filename-as-identifier cascade is filtered (`:2649` records the latter as partly fixed). Yet nothing in the register records the hardened run: `:2642` still quotes the 43-ruling snapshot, and `:2652`'s five TODOs carry no status, so a reader cannot distinguish "gate is trustworthy" from "gate printed a false PASS".
- **Why it matters:** Gate (iii) is the only instrument that validates the *checklist* rather than the specs — the unlisted-dependent class every review round has found. An ambiguous register either invites distrust of a working gate or, worse, trust of a broken one.
- **Fix:** Update `:2642` to the measured run (45/45, exit 0, date) and annotate `:2649`/`:2652` per TODO item (which landed, which — e.g. section-level assertion — remains open). The section-level gap in `:2649` is real and should stay OPEN on its own.

---

## Part C — Record-layer and authority checks that came back CLEAN (no finding)

- **Authority order is now correct and respected.** `spec-set:31` names "**ADR 0043 … §1–§20) >** plan-set R9 > this spec-set > `LSQv2_Block_Spec.md §2/§3/§5` > individual sub-block spec" and marks the plan sets SUPERSEDED; the main plan's status line (`2026-10-02-plan-set-lsq-v2.md:5`) and the refinement doc's revision history (`2026-10-03-plan-set-lsq-v2-refinement.md:374`, S3) do the same. The response doc's "authority order omits ADR 0043" item is **fixed**.
- **`ADR:9`'s stale "Queued next: Pass-1→4"** is replaced by the committed-pass list (`ADR:13`: "**Five passes are committed** … the four-step queue this line used to carry is retired") — **fixed**.
- **The twelve `§15 R3` mis-cites are fixed.** 8 occurrences remain set-wide and all are either correct (`Block:218/:256`, `DTLBProbeCL:28/:41/:176/:205` — the `DTLBPorts = 7` ruling) or self-correcting records (`LoadUnit:287` "§14, not §15 — §15 R3 is the `DTLBPorts` ruling"; `LSQParentCL:60` "§12 R3"). 
- **Attestation class.** `status.md:2645` records six live attestations removed and 24 correctly kept; spot-checked — `Block:727` now carries the restatement ("sweeps restated as **semantic assertions**"), the `UnalignQueue` false-zero claims are gone (`StoreUnit` 18, `MergeBuffer` 3, `Block` 13 hits remain but no "grep ≈ 0" claim), and `ADR:229` no longer carries the "15 specs are clean (grep = 0)" sentence.
- **W-row integrity.** Zero bare `W6` citations survive (only `W6a`/`W6b`), matching the 2026-10-07 gate-2 claim.
- **External obligations (ADR §20 G-5/G-6/G-7/G-8).** `DTLBProbeCL` E2 addendum authored and scope-locked (Part A(c)); `ReadOperand_Block_Spec.md:87-91` now carries the vector operand set (`base_vaddr`, `stride`, `idx_operand`, `vma_mask`, `mb_index`, `lq_idx`); `IQ_Block_Spec.md` carries the split tokens (14 hits); `WriteBack_Block_Spec.md` carries `create_vec_load` (23 hits). `status.md:2640/:2641` record both as RESOLVED, which matches the tree.
- **`Block §0 I8`** now carries the explicit "STATUS: PENDING F-56 … must not be read as satisfied" marker (`Block:71`), validating `status.md:2644`'s RESOLVED entry — the record is accurate here (only the Q7 owner chain it defers to is missing: **R6-F3**).
- **Bare-vs-qualified id hygiene.** The G-10 id-collision risk (`ADR:263`) is stated in the ADR and the specs qualify it ("§14 G-10" / "§20 G-10") at the sites I sampled.
- **Queue sizing (plan V13 / R8) carried through.** `Block §2.2` states VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 / PSQ 64 with the scaled-down column (24/24/12/24, PSQ 16), `ORBSize = PSQSize/4`, `PSQCredits`, `NSQSize = MaxFlowNum`, and the VLEN tier table — i.e. the plan decisions the ADR did not supersede are present in the spec, and the ones it did supersede (per-flow ranges, I1) are marked superseded in place.

---

## Tally

| Severity | Count | Ids |
|---|---|---|
| **F1** | 0 | — |
| **F2** | 3 | R6-F1, R6-F2, R6-F3 |
| **C1** | 3 | R6-F4, R6-F5, R6-F6 |

**Finding list (id · title):**
- R6-F1 · status.md's newest entry states the wrong §20 ruling count, id range and `Homes:` count (and the register carries three other contradictory values)
- R6-F2 · status.md's "0 live open-markers" gate claim is false — `DTLBProbeCL` §8 carries a live open item
- R6-F3 · Plan-set Q7 (test-plan naming / test-dir creation) still OPEN, contradicted by the plan's own §0 rule, with no owner
- R6-F4 · One ADR-struck statement ("masked-off flows occupy entries") still live and unmarked at `spec-set:360`
- R6-F5 · `CONTEXT.md` calls `st_data_ready_vec` a phantom that "exists in no spec" — it exists in seven spec files
- R6-F6 · Census-gate register entries mutually ambiguous: "RESOLVED — passes" beside two OPEN "untrustworthy" entries, with no record of the hardened 45/45 run

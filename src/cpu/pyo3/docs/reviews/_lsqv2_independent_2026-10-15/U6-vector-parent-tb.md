# U6 — Independent Review: VectorLSQ / LSQParentCL / TestbenchInjection

Reviewer: unit U6 · Baseline: git commit 004886cdf8 · Date: 2026-10-15
Scope: `LSQv2_VectorLSQ_SubBlock_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_TestbenchInjection_Spec.md`
Authorities: ADR 0043 §1–§20 (read in full), plan-set Rev S3, CONTEXT.md term records (from line 589), `_TEMPLATE_CL_Block_Spec.md`. No reviews/ file, no status.md/session_log.md, no WebSearch. Analysis-only; this report is the only file written.

---

## Findings

### U6-1
- **Severity:** m
- **Category:** faithfulness
- **Location:** `LSQv2_LSQParentCL_SubBlock_Spec.md`:265 (§6 `test_status_aggregation.py` row) · ADR §19 `g-7`
- **Finding:** The §6 row carries the five-frontier, `sq_empty`, `g-P2`, `g-3`, G-7/G-10/G-30 and G-11/G-16 assertions, but no `g-7` boundary obligation. Grep for `g-7` / `refuses` / `scalar store` over the file hits §3.4 (:159), §8 (:278) and others — never the `test_status_aggregation.py` row.
- **Expected:** ADR §19: "The obligation belongs on the parent's existing **`test_status_aggregation.py`** row (parent §6) … the boundary assertion `publish == 0 ⟺ rdy() refuses a scalar store` is **added to that row** as a test obligation."
- **Fix direction:** Append the boundary assertion (`bc_free_sq_sample == 0 ⟺ rdy()` refuses one more scalar store) to the `test_status_aggregation.py` row in §6.

### U6-2
- **Severity:** M
- **Category:** faithfulness / consistency
- **Location:** `LSQv2_TestbenchInjection_Spec.md`:18 (§0 G-7(ii) bullet), :138 (§4 #9 `tlbi_inv` row), :143/§4 #9 `stamp_epoch` row, :162/:170 (§6 constructions), :185 (§8 `g-P4` row) · ADR §20 G-30 (and G-10)
- **Finding:** §0 states "the epoch is the DUT's **walk-drain** level, never a `tlbi_inv` bump"; §4 #9 states "the DUT's level, from which the requester stamps, advances at the **walk-drain** event"; §6 constructs the stale case via "drive `tlbi_inv(tid)` + the walk-drain so the … era N is compared against an entry now at N+1". `grep G-30` over the file = 0; only G-20's responder-side re-scope is recorded.
- **Expected:** ADR §20 G-30: "the TLBI router increments `state_tlb_walk_epoch[tid]` **at the mark, before latching `stale_epoch`** … the counter counts TLBIs — a real generation — and `tlb_walk_done[tid]` keeps only its *'outstanding set is empty'* meaning." The epoch IS a `tlbi_inv` (mark) bump now; walk-drain is a separate quantity.
- **Fix direction:** Re-scope §0/§4 #9/§6/§8 to G-30's mark-time advance (the harness still drives only `tlbi_inv`; walk-drain stops being named as the era-mover).

### U6-3
- **Severity:** m
- **Category:** consistency
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md`:206 (§7 Gate-2 strike table, `g-V3` row) vs :245 (§8 #3) · ADR §20 G-17
- **Finding:** The §7 row still reads: "The new bound is the in-flight vector-**instruction** count — stated, with the exact value **left open by the ADR** (§8 #3)". §8 #3 says the opposite: "The `ls_insts[]` depth is **NOT open any more**: Block §2's `LsInstEntries` row defaults it to `ceil((VectorLsIqSize + NSQSize) / 2)`."
- **Expected:** ADR §20 G-17 rules the dedicated `LsInstEntries` row with that default; §3.1 #2 and the header already cite it.
- **Fix direction:** Update the §7 `g-V3` strike row to the G-17 closed form (or drop the "left open" clause).

### U6-4
- **Severity:** m
- **Category:** clarity / faithfulness
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md`:109 (§3.2 #4), :115 (§3.3 #3), :70 (§2, "(§2; O-6)") · ADR §14 G-11 as re-scoped by §20
- **Finding:** The record-free test is presented as ruled: "**'LAST' is the declared test `uop_idx == uopNum − 1`** … (§2; O-6)". The ADR rules free-at-accept with no last-uop qualifier and states "G-11's free-at-accept is preserved (**nothing downstream reads the record after the accept**)". The spec's own justification ("freeing at the first sibling's completion would drop the cross-uop config that the remaining siblings' cflow computations still read") conflicts with its own statements that the shape rides the ports and "this record is never read for participation at all" (§2, §3.2 #2).
- **Expected:** ADR §20 (record split): "A **load** needs nothing further — its whole record is consumed by that boundary (the record frees at `execute_vec_load` accept, which fires at issue)."
- **Fix direction:** State the LAST-uop test as a local conservative refinement (with its actual rationale), not as the ruled G-11/§20 form; resolve the "remaining siblings still read the config" vs "nothing reads the record" contradiction.

### U6-5
- **Severity:** m
- **Category:** faithfulness (row-level home drift — the G-24/G-47 class)
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md`:16 (§0), :100 (§3.1 #2) · ADR §20 G-28; same drift for §20 NSQ HEAD PRIORITY's "VectorLSQ §1" home
- **Finding:** G-28's `Homes:` names "VectorLSQ **§1**/§3.1 (the two admission-conjunction restatements, post-take form)". The two restatements live at **§0** and §3.1 #2; §1 carries only a cite of §3.1. The mechanism (running `avail`, post-take `avail − its_takes ≥ head.nsLsElem`) is fully and correctly present — the pointer, not the content, drifted.
- **Expected:** ADR §20 G-28 `Homes:` — "… VectorLSQ §1/§3.1 (the two admission-conjunction restatements, post-take form). **asserts:** `head.nsLsElem` => `avail`" (the asserts hold at both restatements).
- **Fix direction:** Re-point the ADR home or move one restatement under §1; either way make the per-ruling checklist resolvable.

### U6-6
- **Severity:** m
- **Category:** faithfulness
- **Location:** `LSQv2_VectorLSQ_SubBlock_Spec.md`:16 (§0 I1 bullet — absence) · ADR §15 R4 (`Homes:` includes "VectorLSQ §0")
- **Finding:** `grep` for `§15 R4` / `nsLsElem = 2` / `scalar store` over the file = 0. ADR §15 R4's declared VectorLSQ §0 home — the two-ordinary-cflows cross-line scalar store and its credit doubling ("**`nsLsElem = 2` for every scalar store**") — appears nowhere in the file; §0's admission restatement covers only the vector store's reservation.
- **Expected:** ADR §15 R4: "a scalar store's static worst case is 2 … so **`nsLsElem = 2` for every scalar store** … Homes: … · VectorLSQ §0".
- **Fix direction:** Add the one-clause R4 note to §0's I1 bullet (scalar stores reserve 2 credits; aligned releases 1 at STA), or record the home as satisfied-by-Parent-§3.1 in the register.

### U6-7
- **Severity:** m
- **Category:** faithfulness
- **Location:** `LSQv2_LSQParentCL_SubBlock_Spec.md`:46 (§1.2a StoreSet row — absence) · ADR §18 `g-9` (`Homes:` includes "Parent §1.2a/§1.2b")
- **Finding:** `grep VEC_LFST_ENABLE` over the parent = 0. The ruled static-configuration input (`slvpredctl.VEC_LFST_ENABLE`, bit 9 of `0x5C2`, reset 0) that the LSQ reads on the StoreSetCL has no parent-side row; §1.2a's StoreSet row names only `check_inst`/`alloc_store`.
- **Expected:** ADR §18 `g-9`: "the LSQ reads one bit, combinationally, as a **static configuration input** (`VEC_LFST_ENABLE`) on the StoreSetCL … StoreSetCL §5 gains the interface row; Block §2.3 … names the CSR bit as its architectural source" — with Parent §1.2a/§1.2b listed among the homes.
- **Fix direction:** Name `VEC_LFST_ENABLE` in the parent's StoreSet mesh/W1 rows (or record the parent as not-a-dependent in the checklist).

---

## Superseded-model sweep (grep over the three scope files)

All hits are inside strike/tombstone/deletion-note contexts; none is live text:
- `vec_inactive` / marker bundle — VectorLSQ :102/:198 ("supersedes the prior born-`vec_inactive` rule"). ✓
- `paddr2`, `UnalignQueue`, `uq_pending`, `xhold` — Parent :66/:250, TB :20/:23/:135/:183 — deletion notes only; TB :23 correctly keeps `is_frag1` OUT of the dead-name list per §20 M5. ✓
- `VecUopEntries` / `uops[` — VectorLSQ :204/:206/:235/:243/:245/:247 — all struck/superseded forms; `ls_insts[rob_idx]` is the only live record. ✓
- `rar_reg` — Parent :60 (quoted absence in W6a), :300 (deletion note). ✓
- `sq_idxs` — Parent :69 (strike, `vsq_ids` wins per §20). ✓
- `ssid` / `storeSetHit` — Parent :58 (struck), TB :80 ("`ssid` REMOVED"). ✓
- `st_data_ready_vec` — Parent :177 (RETIRED row, explicitly distinguished from the live `data_ready`). ✓
- `credit_return` — Parent :139 ("NO ~~`credit_return`~~ field", three-branch cancel incl. G-1's residual). ✓
- `state_psq_credits` — Parent :95 (DELETED row, R2). ✓
- `line_idx` — Parent :79 (G-31 strike). ✓
- `promoted(` — no phantom `promoted(block_ref)`; C_SMF keyed on drain ∨ visibility (Parent :168). ✓
- per-uop `vl`/`vstart` pre-slices — TB :65 ("the stub emits no per-uop `vl`/`vstart` pre-slice"). ✓
- NSQ-full back-pressure — Parent :200 (slogan struck; negation-of-conjunction form). ✓
- eager ordered W13 / `SQ_R ≤ 4` / recovery FSM phases — Parent :92/:119/:151/:232/:244 (G-42 mark-and-drain). ✓
- pair→key expansion / `uop_idx` on the squash path — Parent :121–:151, VectorLSQ :49/:132/:190, TB :104/:169 (G-38 range form; negative controls stated). ✓
- within-bundle subtraction — superseded by the running-`avail` form (Parent :112, VectorLSQ :16/:100), exactly as G-27 restates ADR:376's rejection. ✓
- seqnum — VectorLSQ :55 ("Functionally inert … never compared, never an ordering key"). ✓
- `lsqIdxStart/End` — TB :71 (retired with the range echo). ✓

---

## COVERAGE TABLE (ADR 0043 rulings whose `Homes:` name any of the three scope files)

| Ruling | Home file(s) in scope | Status |
|---|---|---|
| §6 NSQ (vector-only; head-priority supersedes back-pressure) | Parent §1.2b W1/§3; VectorLSQ §1 | VERIFIED (Parent §3.6 rules 0/3; VectorLSQ §0/§3.1 #2; home drift noted in U6-5) |
| §12 R1 (sq_snap pre-own-reserve) | Parent §1.2a/§3.4 | VERIFIED (W18a/§3.7 #2) |
| §12 R2 (PSQCredits owned by PSQ) | Parent §2/§1.2a/§3.1; VectorLSQ §0 | VERIFIED (§2 deleted FF; §3.1 #2; VectorLSQ §3.3 #2) |
| §12 R3 (LRQ generation allocation) | Parent §1.2b | VERIFIED (W6a/W6b) |
| §12 R4 (retire vs free/dealloc) | Parent §1.2b/§2/§3.4 | VERIFIED (W12/W20/§3.4) |
| §13 R5 + R1 AMENDED (visibility hold; retire conjuncts) | Parent §3.4/§1.2b | VERIFIED (§3.3; §3.4 rows) |
| §13 R6 (SEGMENT ∧ nf=0 raise) | VectorLSQ §2/§3.1 | VERIFIED (§2 note; §3.1 #1 assert) |
| §14 G-1 (deferred RAW fire) | Parent (W4b) | VERIFIED (W4b site 3, once per (cflow, epoch)) |
| §14 G-3 + amendment (retire_ready_frontier; settled escape) | Parent §3.4 | VERIFIED (row + Pre-STA/drained distinction) |
| §14 G-5 (match-site-only) | Parent §1.2b W3 | VERIFIED (row states the narrowed list) |
| §14 G-7 (tlb_walk_done split; G-10/G-30 re-scopes) | Parent §2/§3.4 | VERIFIED (carrier (i)/(ii) rows; mark-time advance) |
| §14 G-8 (C_SMF wake) | Parent §3.4 | VERIFIED (drain row) |
| §14 G-10 (superseded by §15 R1/§20 M2/G-1) | Parent §1.2b/§3.2 | VERIFIED (order 3; §8 g-20) |
| §14 G-11 (load record frees at accept) | VectorLSQ §2/§3.2 | VERIFIED (with U6-4 on the LAST-uop refinement) |
| §14 G-12 (marks on the Q-5′ table, parent-owned) | Parent §1.2b/§2/§3.7; VectorLSQ §1.1/§2 | VERIFIED (W18a/W18b; §3.7) |
| §15 R1 (PSQ computes cancel return; no credit_return) | Parent §1.2b/§3.2 | VERIFIED (order 3; three branches incl. G-1 residual) |
| §15 R2 (zero-participation load vacuous) | VectorLSQ §2 | VERIFIED (§2 note; §3.2 #4; §3.6; §6) |
| §15 R3 (DTLBPorts = 7) | Parent §1.2b | VERIFIED (§1.3 census) |
| §15 R4 (UnalignQueue deleted; scalar nsLsElem=2) | Parent §1.2b/§5; VectorLSQ §0 | Parent VERIFIED; **VectorLSQ DEFECT(U6-6)** |
| §15 R5 (G-11 scoped to the VectorLSQ record) | Parent §1.2b; VectorLSQ §0/§2 | VERIFIED (W19b; §2 scope note) |
| §16 g-P5 (W20 uop_drained) | Parent §1.2b/§3.4 | VERIFIED (W20; two triggers per §20 M3) |
| §16 g-16 (W4a) | Parent §1.2b | VERIFIED (row; §8) |
| §16 g-PE (reader_guard PSQ-internal) | Parent §1.2a | VERIFIED (row; stall-gate clarification) |
| §16 g-1/g-P6 (FlowIssueRate=1; alloc_width) | Parent §1.2b | VERIFIED (W6a) |
| §16 g-L11 (5th frontier data_ready) | Parent §1.2a/§3.4 | VERIFIED (five-frontier count; row) |
| §16 g-V6 (below-vstart skip) | VectorLSQ §1.1 | VERIFIED (content at §4 #3/§3.6; carrier §20 G-15a) |
| §17 g-V3 (superseded by §20 deletion) | VectorLSQ §0/§2/§7 | VERIFIED (with U6-3 stale §7 row) |
| §17 g-V4 (set_store_delivery_done) | VectorLSQ §1.3/§2/§3.4/§4; Parent §1.2b W19b | VERIFIED (both halves) |
| §17 g-V5 (operand tuple on Q-5′) | Parent §1.2b/§3.7; VectorLSQ | VERIFIED (W21/§3.7 #7; VectorLSQ §8 #5) |
| §17 g-P4 (epoch level ratified) | Parent §1.2b/§3.4; TB §8 | Parent VERIFIED; TB VERIFIED-with-U6-2 (row quotes §17 without G-10/G-30 markers) |
| §17 g-P7 (free_store, row 8b) | Parent §3.2 | VERIFIED (row 8b + W20 event chain) |
| §17 g-P2 (mark_store_addr_ready rename; args shrink) | Parent §1.2b | VERIFIED (W4 row; §6 test row) |
| §17 g-P9 (EEW=64 domain) | VectorLSQ §1.3/§2/§3.4/§4 | VERIFIED (normative home; §8 #10) |
| §18 accept_vec_uop convention | VectorLSQ §1.0/§1.1/§2/§8; Parent §1.2b | VERIFIED (§1.1 reconciliation; §8 #7) |
| §18 g-9 (VEC_LFST_ENABLE) | Parent §1.2a/§1.2b; TB §0/§8 | TB VERIFIED; **Parent NOT-FOUND → DEFECT(U6-7)** |
| §19 g-7 (bc_free_sq_entries min-formula) | Parent §2/§3.4/§8 | Mechanism VERIFIED; **§6 test row DEFECT(U6-1)** |
| §19 g-10 (barrier_processed setter) | Parent §1.2b/§3.3/§8 | VERIFIED (rob-keyed walk; §8) |
| §20 M1 (sta_done conjuncts) | Parent §3.4 | VERIFIED (visibility/retire_ready rows) |
| §20 M2 (reserve_credits keyed vsq_id) | Parent W1; VectorLSQ §1/§2 | VERIFIED (W1 payload; VectorLSQ §0/§3.1 edge) |
| §20 M3 (FREE/DEALLOC two triggers) | Parent §1/§3 | VERIFIED (W20 scope note) |
| §20 M4 (uop shape rides the ports) | Parent W2; VectorLSQ §1.1 | VERIFIED (both rows; TB §3) |
| §20 M6 (per-cflow write_addr) | Parent W4 | VERIFIED (row; bound; first-call release) |
| §20 W4a/W4b attribution | Parent §1.2b | VERIFIED (rows; census; §6 test_wrow_census) |
| §20 vsq_ids (mdp_wakeup) | Parent W14 | VERIFIED (row carries `vsq_ids`) |
| §20 mark_store_addr_ready shrink (ssid/storeSetHit deleted) | Parent W4 | VERIFIED (W4 strikes both) |
| §20 NSQ HEAD PRIORITY | Parent §1.2b W1/§3; VectorLSQ §1 | VERIFIED (§3.6 rule 0; §3.1 #2; VectorLSQ restatements) |
| §20 record split (ls_insts / IQ entry / empty store record) | Parent §1/§3; VectorLSQ §1/§2 | VERIFIED (W1 echo; VectorLSQ §2/§3.1 #3) |
| §20 elem_to_cflow per-entry | VectorLSQ §2/§1 | VERIFIED (§3.3 #2 consequences (i)–(iii)) |
| §20 PSQ stale_count export | Parent §1/§3 | VERIFIED (W16 aggregates both) |
| §20 entries[i].fault producer | Parent W19 | VERIFIED (arity ruling on the row) |
| §20 G-1 (three-branch cancel) | Parent §1/§2 | VERIFIED (order 3; §6; §8 g-20) |
| §20 G-2 (drained carries sta_done; placeholder carve-out) | Parent §3.4 | VERIFIED (drain/visibility rows) |
| §20 G-3 (sta_done clears at admission) | Parent §3 | VERIFIED (rows cite the PSQ admission-edge set/clear) |
| §20 G-4 → superseded by G-38 (squash key) | Parent §3.2 | VERIFIED (whole-table G-38 form; negative controls) |
| §20 G-5 (LSQ→IQ interface) | Parent W1/W2 | VERIFIED (echo row; ports carry the pair) |
| §20 G-11a/G-16 (tlb_hint; hold-until-echo) | Parent §1/§3 | VERIFIED (mesh row; §3.2 order 5) |
| §20 G-13 (instruction-level vl/vstart; participation intersection) | TB (all restatements); VectorLSQ | VERIFIED (TB §3; VectorLSQ §2/§3.2 #2; Parent W2) |
| §20 G-17 (LsInstEntries) | VectorLSQ (cites) | VERIFIED (with U6-3) |
| §20 G-21 (FREE follows RETIRE; zero-participation store) | Parent §3.3 | VERIFIED (§3.3 exclusion-by-`psLsElem > 0`) |
| §20 G-22 (W19 PSQ listener) | Parent §1.2b W19 | VERIFIED (row header names the PSQ) |
| §20 G-27 (running credit balance) | Parent §3.1 #2/§6 | VERIFIED (row + reset-edge bundle test) |
| §20 G-28 (post-take head priority) | Parent §3.6/§3.1; VectorLSQ §1/§3.1 | Parent VERIFIED; **VectorLSQ DEFECT(U6-5)** |
| §20 G-30 (epoch advances at the mark) | Parent §3.4 W16 | Parent VERIFIED; **TB DEFECT(U6-2)** |
| §20 G-38 (instruction-granular boundary) | Parent §3.2; VectorLSQ §1.1/§3.5; TB §3 | VERIFIED (all three) |
| §20 G-39 (dispatch echo producer) | Parent W1; VectorLSQ §1.1/§3.1 | VERIFIED (W1; §1.1/§3.1 #3) |
| §20 G-40 (redirect source not an LSQ concern) | TB §0/§3/§4/§8 | VERIFIED (all four; flag registered) |
| §20 G-41 (cflow_hint) | TB §4 #6 | VERIFIED (intake-and-echo) |
| §20 G-42 (mark-and-drain) | Parent §2/§3.2/§4.2; TB §3 | VERIFIED (all; TB semantics note) |
| §20 G-43 (re-write split; TB value-equality) | TB §4 #9/§6 | VERIFIED (respond_bytes; two test rows) |
| §20 G-44 (NC head-only; I11 strike) | Parent §5; TB §3 | VERIFIED (both; NC-head constructor) |
| §20 G-49 (below-vstart via old_vd init) | TB §6 | VERIFIED (test_vec_uop_stub row) |
| §20 ORBSize rationale re-scope | Parent §2/§1 | NOT-FOUND (no parent-side text; Block/PSQ mechanism — recorded, not counted as a defect) |
| §17 g-9/§20 M5 (is_frag1 = line index) | Parent W4a; TB §4 #7 | VERIFIED (both) |

---

## Totals

| Severity | Count |
|---|---|
| B (blocker) | 0 |
| M (major) | 1 |
| m (minor) | 6 |

| Category | Count |
|---|---|
| faithfulness | 4 (U6-1, U6-2, U6-6, U6-7) |
| consistency | 1 (U6-3) |
| clarity | 1 (U6-4, shared with faithfulness) |
| faithfulness (home drift) | 1 (U6-5) |
| self-containment / coherence / duplication | 0 |

Coverage: 62 rulings checked across the three files — 56 VERIFIED, 5 DEFECT (U6-1, U6-2, U6-5, U6-6, U6-7), 1 NOT-FOUND (§20 ORBSize rationale, recorded as not-a-defect). The three files' §8 registers agree with their bodies (VectorLSQ #1–#10, Parent g-*/G-* rows, TB g-5/g-6/g-9/g-P4/G-40) — no "register says OPEN while the body says RULED" instance found, and no live superseded-model text found by the token sweep.

## Top-3 findings

1. **U6-2 (M)** — TestbenchInjection still teaches the pre-G-30 epoch semantics (walk-drain advance, "never a `tlbi_inv` bump") in four places; ADR §20 G-30 is absent from the file (grep = 0), so the harness's stale-case recipe misdescribes the DUT it tests.
2. **U6-1 (m)** — ADR §19 ordered the `bc_free_sq_entries` boundary assertion onto the parent's `test_status_aggregation.py` row; the row never received it (grep for g-7/`refuses` in §6 = 0).
3. **U6-6 / U6-7 (m)** — Two ADR-declared homes are unapplied: §15 R4's "VectorLSQ §0" (scalar `nsLsElem = 2` appears nowhere in VectorLSQ) and §18 g-9's "Parent §1.2a/§1.2b" (`VEC_LFST_ENABLE` appears nowhere in the parent) — exactly the per-ruling-checklist class the ADR's closing note ruled on.

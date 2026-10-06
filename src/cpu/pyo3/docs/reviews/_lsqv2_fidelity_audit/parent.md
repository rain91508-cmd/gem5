# LSQv2 Fidelity + Coherence Audit — LSQParentCL (Parent) spec

**Audit type:** DOCS-ONLY (Phase-1 discipline). No canonical file edited.
**Subject:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md` (the Parent)
**Binding authority:** ADR 0043 (`.../adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`), the 2026-10-03 plan-set, and the two ruling-rationale responses (2026-10-05 Gate-2, 2026-10-06 closure).
**Scope of this pass:** ADR sections most relevant to the Parent (§2, §3.4, §6, §6a, §8, §10, §11, §12 R2–R4, §13 R5, §14 G-1/G-3/G-6/G-7/G-8/G-10/G-12), verified against the Parent and cross-checked for name/payload/frontier/credit agreement with PSQ, VSQ, LRQ (LoadQueueReplay), LoadUnit, LQSupport, VLQ.

**Overall verdict:** The Parent is faithful on the large majority of the R/G rulings that touch it — R2 (no parent credit FF), R3 (generation_alloc birth edge), R4 (retire vs free two events, by reference), G-3 (4th frontier `retire_ready_frontier`), G-7 (`tlb_walk_done` split), G-10 (`redirect_clean` credit_return carrier), the `state_psq_credits` deletion, the `st_data_ready_vec` retirement, and the NSQ backpressure rule are all present and correct. Two seams remain: **G-12 is only partially captured in the Parent** (the Q-5′ pending table's full ordering-mark field set is not enumerated, while LoadUnit attributes those marks to it — an "unhoused data" seam), and **G-6 (nuke = squash+refetch) is not stated in the Parent**. One cross-spec staleness: VSQ §8 `[g-21]` claims the Parent lacks the `retire_ready_frontier` row, but the Parent *has* it.

---

## A. Faithful-update gaps

| ADR / plan ref | Status | Spec evidence (Parent file:line) | Note |
|---|---|---|---|
| §2 — parent reads PSQ `free_credits` combinationally | PRESENT | `§2` line 86 (`~~state_psq_credits~~` DELETED; "reads it combinationally"); `§1.2a` line 43 (admission row reads PSQ `free_credits`); `§3.1 #2` line 102–104 | Correct: no parent credit FF; PSQ-owned counter read for admission + NSQ promotion. |
| §3.4 publication table — four frontiers + rob_head + tlb_walk_done + mb_free_count + st_data_ready_vec RETIRED | PRESENT | `§3.4` lines 135–146 (all four rows + `rob_head` line 141 + `tlb_walk_done` split lines 142–143 + `mb_free_count` line 144 + `st_data_ready_vec` RETIRED line 146) | All four frontiers present incl. `retire_ready_frontier` (line 140). `tlb_walk_done` correctly split per G-7. Consistent. |
| §3.4 — `tlb_walk_done` re-arming stale entries (Q30) → G-7 split | PRESENT (improved) | `§3.4` line 142 (`translate_result`/`tlb_hint_id` match, per-request) + line 143 (`state_tlb_walk_epoch[tid]` epoch LEVEL) | Parent implements the G-7 split (more correct than the literal "epoch/event pulse" phrasing). |
| §6 — NSQ backpressure = VSQ full OR NSQ full; scalar stores stall separate scalar IQ | PRESENT | `§3.6 #3` line 164; `§3.6 #1` line 162; `§3.1 #2` line 102 | Correct. VLD-NSQ withdrawn (no load-side NSQ) — consistent. |
| §6a — VLQ per-uop mirror; one entry per load uop at dispatch | PRESENT (by reference) | `W1` line 52; `W5` line 57; `§3.1 #2` line 103 (load admission = VLQ-free ∧ `mb_free_count`) | Substantive VLQ-shape definition lives in VLQ spec; Parent coordinates. No Parent defect. |
| §8 — vstart three-case semantics | PRESENT (by reference) | `§3.2` line 123; `§3.1 #1b`/`§3.3` barrier carve-outs | Substantive vstart arithmetic in VSQ/Block; Parent references only. Consistent. |
| §10 — VSQ-id ordering frontiers; sq_snap becomes a VSQ id | PRESENT (frontiers) / PARTIAL (sq_snap) | `§3.4` lines 135–140; `§1.2a` line 42 (`st_addr_ready` "a VSQ id — I17; the PSQ-position form is superseded") | Parent never *defines* `sq_snap := VSQ id, pre-own-reserve` itself — it lives in VSQ §0/§3.3a/Block §0. Not a contradiction, but the Parent does not restate the binding term; flagged as reference-only. |
| §10 — C_ST/C_SMF/C_MA/AMO-DRAIN arithmetic `is_not_before(frontier, sq_snap)` | PRESENT (by reference) | `§3.4` consumer columns (st_addr_ready→C_MA, drain→AMO-DRAIN/C_SMF, visibility→RAW) lines 137–140 | Arithmetic named in VSQ/LoadUnit; Parent publishes the frontiers consumed. Consistent. |
| §10 — AMO-DRAIN retention: placeholder VSQ entry carries anchor's rob_idx; aq-load anchor shares load's rob_idx | PRESENT | `§3.1 #1b` line 100 | Correct. |
| §10 — retention: squash fan-out gains LoadUnit/StoreUnit rows, rsv clear via rob_idx boundary | PRESENT | `§3.2` order 3b (LoadUnit) line 114 + order 3c (StoreUnit) line 115 | Correct (C-11). |
| §10 — retention: redirect-register publisher named | PRESENT | `§1.2a` line 35 + `§2` `state_redirect_rob_idx` | Correct. |
| §11 — credit edge + NSQ slack admission; credits at admission edge; free list never negative | PRESENT | `§3.1 #2` line 102–104; PSQ `reserve_credits` hard-raise on negative (PSQ §1.1 line 39) | Correct. |
| §11 — cancel credit return rides parent PSQ squash-fan-out row | PRESENT | `§3.2` order 3 line 113 | Correct. |
| §11 — VSQ computes `credit_return` | PRESENT | `§3.2` order 3 line 113 | Correct. |
| §11 — per-uop `create_vec_load` dispatch-latched pending | PRESENT (W15) | `W15` line 68 | Correct. |
| §12 R2 — PSQ owns `PSQCredits`; parent reads it; `state_psq_credits` FF DELETED | PRESENT | `§2` line 86; `§3.1 #2` line 102; `§4.1` line 179; test line 215 | Correct (closes H7/C1-11). |
| §12 R3 — LRQ allocates at GENERATION; s3 = replay re-enqueue only | PRESENT | `W6a` line 58; `W6b` line 59 | Correct; matches LRQ §2/§3.1. |
| §12 R4 — VSQ retire vs free/dealloc two named events | PRESENT (by reference) | `W12` line 65; `§3.2`/§2 references | Substantive two-event split in VSQ §2/§3.2 + PSQ §3.5; Parent references and is consistent. No Parent defect. |
| §13 R5 — visibility hold; R1 AMENDED; parent publishes visibility | PRESENT | `§3.4` visibility row line 139 + `retire_ready` row line 140; `W12` line 65; `§0` line 16 | Correct. |
| §13 — liveness invariant | PRESENT (by reference) | `§3.6 #6` line 167; `§3.4` retire_ready line 140 | Consistent. |
| §14 G-3 — 4th VSQ-id pointer `retire_ready_frontier`; VSQ retire walk ANDs its own `executed` | PRESENT | `§3.4` line 140; `§3.6` line 169 (`[g-R5-facts] — CLOSED`) | Correct. Definition matches ADR G-3 verbatim. |
| §14 G-10 — `credit_return` carrier; PSQ `free_credits += credit_return`; AMENDED conserving composition | PRESENT | `§3.2` order 3 line 113 + `[g-20]` line 233 | Correct; matches amended G-10. |
| §14 G-6 — nuke = squash + refetch unconditionally | PARTIAL / NOT STATED in Parent | Only `§3.2` (squash fan-out), `W7` line 60, `E1/I14` line 17; **no sentence "a nuke is squash + refetch unconditionally"** | G-6 carried by LRQ/LoadUnit; the Parent as the squash-fan-out authority does not restate it. |
| §14 G-7 — `tlb_walk_done` split | PRESENT | §3.4 lines 142–143 | Correct. |
| §14 G-8 — `C_SMF` promote folds into visibility | PARTIAL (by reference) | `§3.4` visibility row line 139; no explicit merged `is_not_before(drain,block_ref) ∨ is_not_before(visibility,block_ref)` in Parent | Downstream (LRQ §3.2) carries it. Not a Parent contradiction. |
| §14 G-12 — extend Q-5′ pending table to carry ordering marks; VecLSQUop shape-only; LoadUnit §1.1 attribution corrected | PARTIAL (MISSING field enumeration in Parent) | `W18` line 71 (only the AMO `sq_phys_idx` pairing named); Parent never enumerates `sq_snap`/`ss_dep`/`aq_class`/`strictly_ordered`/`pc` on its W1/Q-5′ path | LoadUnit §1.1/§3.3 #1 (line 283) attributes *both* ordering-mark paths to "the parent's Q-5′ dispatch-latched pending table", but the Parent does not declare those fields. Genuine seam (see B). |

---

## B. Internal inconsistencies (Parent + vs binding terms)

- **MAJOR — G-12 producer/consumer seam (unhoused data).** The Parent acknowledges a Q-5′ dispatch-latched pending table on the W1 path only for the AMO `sq_phys_idx` pairing (`W18` line 71). It never enumerates the full ordering-mark field set that ADR §14 G-12 requires the same table to carry (`sq_snap`, `ss_dep{valid,sq_idx,strict}`, `aq_class`, `strictly_ordered`, `pc`). LoadUnit §1.1 (line 283) states "the parent's Q-5′ dispatch-latched pending table as the carrier for both paths" and "the former VecLSQUop attribution is struck." This leaves a value the LoadUnit consumes that the Parent structure does not explicitly produce — the exact "unhoused data" class the closure reviews flagged as blocking. **Fix:** enumerate the Q-5′ pending-table fields on the Parent W1/W18 path (or add a W-row that declares them), confirming `VecLSQUop` stays shape-only.

- **MINOR — cross-spec staleness: VSQ §8 `[g-21]`.** VSQ §8 (line 238) states "The parent's side of G-3/G-1 is unedited: the parent §3.4 publication table still lists the three old frontiers (no `retire_ready` row)". This is **false against the current Parent** — the Parent §3.4 line 140 *does* carry `retire_ready_frontier` and §3.6 line 169 closes `[g-R5-facts]`. The VSQ open item was not updated after the Parent's G-3 edit, so the spec set asserts contradictory states about whether G-3's parent edit landed. No functional defect in the Parent, but a doc-integrity contradiction. (VSQ `[g-21]` and its `[g-R5-facts]` cross-ref should be re-pointed.)

- **MINOR — `credit_return` literal vs outstanding wording.** The Parent §3.2 order 3 line 113 says "sums the canceled uops' outstanding credits" (amended G-10 form), while VSQ §1.2/§3.3 (lines 47, 129) still literally says "sum `entries[i].nsLsElem`" and defers the composition to `[g-20]`. Both flags `[g-20]`, but the literal "Σ nsLsElem" in VSQ is the over-return form G-10's AMENDED explicitly rejects. Not a Parent defect, but the Parent/VSQ wording divergence on the same carrier is a coherence nit; align VSQ's wording to the Parent's "outstanding credits".

- **MINOR — G-6 (nuke = squash + refetch) absent from the Parent.** The Parent fans out squashes uniformly and never states that a RAW/RAR *nuke* is an unconditional squash+refetch of a fresh dynamic instance. Downstream (LRQ/LoadUnit) carries it, so this is under-specification in the Parent rather than a contradiction. Recommend one sentence in §3.2.

- **No contradiction found** on: the four frontiers all present and VSQ-id typed; `st_data_ready_vec` truly retired (line 146 + zero-reader test line 215); `sq_snap` is treated as a VSQ id everywhere the Parent touches it (frontiers are VSQ-id prefix pointers; no PSQ-position residue in the Parent); `retire_ready_frontier` definition matches ADR G-3; `redirect_clean` payload shape `(tid, boundary_vsq_id, credit_return)` identical across Parent §3.2, VSQ §1.2, PSQ §1.1; `set_can_wb` canonical spelling (N2) applied; `state_psq_credits` deletion total within the Parent.

---

## C. Unclear / under-specified / not self-contained

- **G-12 field set (above).** The single most under-specified carrier in the Parent: the Q-5′ pending table's geometry (key `lq_idx`, fields) is referenced but not declared, so a reader cannot tell from the Parent alone what the LoadUnit's ordering marks ride on.
- **`sq_snap` definition absent from the Parent.** The binding term "sq_snap = VSQ id, sampled pre-own-reserve" is never restated in the Parent; it is imported from VSQ/Block. The Parent is the frontier publisher, so the omission is tolerable, but the spec is not fully self-contained on this term.
- **`[g-7]` backward-bus `bc_free_sq_entries` semantics under credit metering** (Parent §3.4 line 131, §2 line 85) is explicitly flagged, not invented — acceptable, but the quantity (VSQ-free? credits? largest-admissible?) is undefined. Open, correctly flagged.
- **`[g-P4]` `tlb_walk_done` DTLB-side walk-drain signal identity** (Parent §3.4 line 143) is flagged for the DTLBProbeCL E2 addendum — the Parent defines the level + latched-epoch *reading* but not the producing signal. Acceptable (flagged), but the producing event is owned by another sub-block.
- **Generation-side backpressure `k` and combined prealloc** (`W6a` line 58): coherent, but the Parent's W6a payload list does not name the LRQ callee method explicitly (it says "LRQ `generation_alloc`"). Cross-ref OK; minor.
- **`set_executed` producer (W19, line 72).** The Parent correctly names StoreUnit as the sole store-side producer and strikes the VectorLSQ attribution (C1-5). The call shape is flagged `[g-V4-adjacent]` in VSQ; the Parent W19 payload `(tid, uop_id)` should be reconciled with VSQ's `set_executed(tid, vsq_id, uop_idx)`.

---

## D. Coherence assessment (cross-spec name agreement)

**Names / payloads — AGREE:**
- `free_credits` / `PSQCredits` — Parent §2/§3.1 + PSQ §1.1/§2/§3.0 + LQSupport §7/§1.1a: all agree the PSQ owns `free_credits` (init `PSQSize+ORBSize`), the parent reads it combinationally, no parent FF. The earlier LQSupport §0 "parent owns" residue (closure-review row C) is RESOLVED in LQSupport §7. Consistent set-wide.
- `redirect_clean(tid, boundary_vsq_id, credit_return)` — Parent §3.2, VSQ §1.2/§1.1/§3.3, PSQ §1.1/§3.7: identical payload shape and `free_credits += credit_return` semantics. Consistent.
- `set_can_wb(tid, vsq_id)` — Parent W12, VSQ §1.2, PSQ §1.1/§3.4: identical; "canWB sole setter = set_can_wb" consistent (PSQ §2 line 99, VSQ §1.2).
- Four frontiers as VSQ-id prefix pointers — Parent §3.4, VSQ §0/§1.3 (I17), Block §3.6: all four named, same definitions. Consistent (modulo the VSQ §8 `[g-21]` staleness noted in B).
- `st_data_ready_vec` RETIRED — Parent §3.4 line 146 + PSQ §264; zero live readers in Parent. Consistent.
- `generation_alloc` birth edge — Parent W6a, LRQ §2/§3.1/§216: "Only `generation_alloc` ever sets `allocated`"; s3 = replay-reuse only. Consistent. R3 fully coherent.
- `rar_reg` born `None` at `generation_alloc`, RAR owns lifetime — LRQ §2/§221 (G-4): consistent with ADR G-4; the Parent W3 routes RAR `alloc_and_query` and does not claim ownership of the lifetime. Consistent.
- `uop_idx` on `execute_vec_load` — Parent W2 line 53, LoadUnit §1.1/§284 (M18 applied): both carry `uop_idx`. The closure-review row D (LoadUnit had 0 `uop_idx`) is RESOLVED. Consistent.
- AMO pair transport via Q-5′ pending table — Parent W18, LoadUnit §1.1/§61 (`amo_pending` = Q-5′ table): agree on the carrier. Consistent (but see G-12 field-set gap).

**Payloads / carriers — DISAGREE / OPEN:**
- **G-12 ordering-mark carrier (B MAJOR):** LoadUnit attributes `sq_snap`/`ss_dep`/`aq_class`/`strictly_ordered`/`pc` to "the parent's Q-5′ dispatch-latched pending table" (LoadUnit §283), but the Parent only declares the Q-5′ table for the AMO `sq_phys_idx` pairing and does **not** enumerate those ordering-mark fields. The producer side is under-declared → seam.
- **`credit_return` wording:** Parent ("outstanding credits") vs VSQ (literal "Σ nsLsElem" + `[g-20]` flag) — see B MINOR.
- **`sq_snap` home:** defined in VSQ/Block, not the Parent — acceptable import, but the Parent publishes the frontiers that `sq_snap` is compared against without defining `sq_snap` itself.

**Frontiers / credit flow — AGREE** except the VSQ §8 `[g-21]` staleness (B MINOR) which is a doc-lag, not a semantic conflict.

**Net:** The Parent is the most coherent of the coordinated specs on the credit/frontier surface (R2, G-3, G-7, G-10 all land cleanly). The one real cross-spec seam is G-12. The vector-side (VLQ per-uop, vstart three-case) and the nuke/refetch invariant are correctly delegated to VLQ/VSQ/LRQ and are not Parent defects, but the Parent would be more self-contained if it named `sq_snap` and the Q-5′ field set.

---

## E. Top findings summary (severity)

1. **[MAJOR] G-12 not fully captured in Parent** — the Q-5′ dispatch-latched pending table's ordering-mark field set (`sq_snap`, `ss_dep{valid,sq_idx,strict}`, `aq_class`, `strictly_ordered`, `pc`) is never enumerated in the Parent, yet LoadUnit attributes those marks to it: an "unhoused data" producer/consumer seam. Add the fields to the Parent W1/W18 path.
2. **[MINOR] VSQ §8 `[g-21]` is stale** — it claims the Parent §3.4 lacks the `retire_ready_frontier` row, but the Parent has it (line 140) and closed `[g-R5-facts]` (line 169). Update VSQ's open item; spec set currently asserts contradictory G-3 state.
3. **[MINOR] `credit_return` wording diverges** — Parent says "outstanding credits" (correct, amended G-10); VSQ still literally says "Σ `entries[i].nsLsElem`" and defers to `[g-20]`. Align VSQ's text to the Parent's.
4. **[MINOR] G-6 (nuke = squash + refetch unconditionally) not stated in the Parent** — the Parent fans out squashes uniformly but never states the nuke invariant; add one sentence to §3.2.
5. **[MINOR] `sq_snap` undefined in the Parent** — binding term (VSQ id, pre-own-reserve) is imported from VSQ/Block; Parent would be more self-contained restating it.
6. **[MINOR] G-8 merged `C_SMF` wake formula** not spelled in Parent — references promotion-advances-visibility but does not state `is_not_before(drain,block_ref) ∨ is_not_before(visibility,block_ref)`; downstream (LRQ §3.2) carries it.
7. **[INFO/PASS] R2 fully landed** — `state_psq_credits` deleted (§2, §4.1, zero-reference test); PSQ owns `free_credits`; Parent reads combinationally. Closes H7/C1-11. LQSupport §0 residue also resolved.
8. **[INFO/PASS] R3 fully landed** — `generation_alloc` birth edge (W6a) + s3 replay-reuse only (W6b); matches LRQ §2/§3.1. Closes H9/C1-3/C1-4.
9. **[INFO/PASS] G-3 fully landed** — `retire_ready_frontier` present (§3.4 line 140) with ADR-correct definition; VSQ walk ANDs its own `executed`.
10. **[INFO/PASS] G-7 fully landed** — `tlb_walk_done` split into per-request `translate_result`/`tlb_hint_id` match + `state_tlb_walk_epoch` LEVEL (§3.4 lines 142–143).
11. **[INFO/PASS] G-10 fully landed** — `redirect_clean(tid, boundary_vsq_id, credit_return)` + `free_credits += credit_return` + conserving composition flagged `[g-20]` (§3.2 order 3, line 113/233). Carriers identical across Parent/VSQ/PSQ.
12. **[INFO/PASS] `st_data_ready_vec` truly retired** (§3.4 line 146 + zero-reader test) and the four frontiers are all VSQ-id typed with no PSQ-position residue in the Parent. NSQ backpressure (`VSQ full OR NSQ full`; scalar IQ stall separate) correctly stated (§3.6).

**Bottom line:** The Parent is faithful and coherent on credit ownership (R2), generation birth (R3), the four frontiers incl. `retire_ready` (G-3), the `tlb_walk_done` split (G-7), and the cancel-credit carrier (G-10). The only substantive gap is **G-12** (Q-5′ pending-table field set not enumerated → LoadUnit seam) plus a **doc-lag** in VSQ `[g-21]`. Recommended next edits: (1) enumerate the Q-5′ pending-table ordering-mark fields in the Parent W1/W18; (2) add a one-line nuke=refetch statement; (3) re-point VSQ `[g-21]`/`[g-R5-facts]`.

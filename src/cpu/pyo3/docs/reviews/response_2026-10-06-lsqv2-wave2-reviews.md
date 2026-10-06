# Response: the 2026-10-06 wave-2 LSQv2 reviews (post-text-pass)

**Reviews responded to** (all `docs/reviews/`):
- `lsqv2-comprehensive-review-2026-10-06/00_MAINAGENT_REVIEW.md` (+ `00_CONSOLIDATED_REVIEW.md`, 9 files) — verified: **37 VALID / 6 PARTIAL / 1 INVALID**
- `review_2026-10-06-lsqv2-post-textpass-full-set-audit.md` — verified: **33 VALID / 4 PARTIAL / 1 INVALID**
- `review_2026-10-06-lsqv2-post-G-rulings-final-review.md` — verified: **19 VALID / 7 PARTIAL / 0 INVALID**
- `review_2026-10-06-lsqv2-spec-3commit-fidelity-coherence.md` — verified: **12 VALID / 3 PARTIAL / 1 INVALID**
- `review_2026-10-06-lsqv2-adr0043-fidelity-comprehensive.md` — verified within the above (overlaps).

**Method:** four independent verification analyzers, each re-checking its review's BLOCKER/HIGH findings against the live text by direct grep/sed (never trusting the review). The working tree IS the artifact (`f06637c911` + merge; no spec byte changed since). I personally re-verified the two headline findings (MC-12, MC-13) and F1-A/H-3.

## 1. Verdict

**All three completed reviews are sound; none fabricated.** Combined: **~101 findings verified, ~92 VALID.** Two independent verification passes also caught **7 review errors** (mostly stale cites or mis-cited sections), so each review is evidence to check, not instruction to apply — the adjudication stands on grep.

**But the headline is not the finding count — it is that the reviews found defects in MY RULINGS.** Five of the verified BLOCKER/HIGH items are flaws in the ADR §14 rulings themselves, not in the spec text the rulings produced. Every one is a *mechanism* flaw that per-file text edits cannot catch — they only surface when a reviewer reads a ruling against the live text end-to-end.

## 2. Rulings I got wrong (all corrected at the ADR, this session)

| # | My ruling | The flaw | Correction (ADR §14) |
|---|---|---|---|
| **MC-13** | G-1: PSQ §3.9's handler fires the deferred RAW slot | **The PSQ cannot form the payload** — RAW's `store_addr_writeback` carries `rob_idx` and its P0 age compare is `is_after(entries[i].rob_idx, S.rob_idx)`, while the PSQ keys on `vsq_id` and has **0** `rob_idx` occurrences. The rule closed but the payload re-opened the hole. | **AMENDED**: re-key RAW's age compare on `vsq_id` (already in the payload) — recommended form (b); or add a VSQ reverse `rob_idx_of` export. State in both files. |
| **F1-A** | G-3: `retire_ready` = "`visibility` minus the drain conjunct" | **Removing the drain conjunct removes the frontier's escape** — once a store's cflows drain, `cflow-resident` goes false, so a naive "not (PSQ-resident ∧ check-complete)" re-includes retired entries and the **ROB-head walk wedges at them forever**. | **AMENDED**: a **drained/retired entry is SETTLED** and leaves the frontier set; state the escape in PSQ §3.4/§3.8 + Parent §3.4 + VSQ §3.2 #1b. |
| **MC-12** | G-12: the ordering marks ride "the Q-5′ pending table" | **The table is owned by no file** — Block §3.6 names "the parent's" table, the parent's only row (W18) defers to "Block §3.6", and `grep ss_dep` in the parent = 0/0. Circular ownership. | **AMENDED**: the **parent owns** it (it is the sole dispatch router); add the §2 state row + the `insert_load`/`insert_store` latch sites + LoadUnit's citation. |
| **F1-B / [g-22]** | G-1's once-per-(cflow, epoch); ADR §5 legalizes STA→evict→re-promote | The specs state both candidate rules (sticky vs re-fire) and **adopt neither**, and the two files disagree as literally written. | **RULED**: **re-fire per epoch** is required (a re-promoted entry may have a different address after re-translation); the fact is "the **current epoch's** check completed", not sticky. |
| **LOD-2** | R3: allocate the LRQ slot at generation | **The handle is unspecified** — `generation_alloc` declares no return, LoadUnit's `lrq_entry_id` has no producer, and the s3 fate payload carries no id, so a first-pass completing cflow has **nothing to name the entry to free**. | **AMENDED**: `generation_alloc` **returns the `lrq_idx` per cflow** (combinational, D1 discipline); LoadUnit latches it; the s3 fate edge carries it back. |
| **H-3** | R4: no-aliasing | **The claim is an inference that does not hold** — the specs derive it from the free rule, but a store can commit and fully drain (freeing its VSQ id) while a **younger load is still in flight holding that id in `sq_snap`**. The real condition is a **ring-distance bound** (surviving-reference span < `VSQSize/2`), not the free rule. | **AMENDED**: state the sufficient condition as the half-range/ring-distance bound + a hard assert; alternative: a generation tag on `sq_snap`. |

Plus **G-10's arithmetic** (corrected earlier this session): the literal `Σ nsLsElem` over-returns `nsLsElem − psLsElem` per STA'd uop — amended to the "outstanding credit at the cancel" composition.

## 3. Confirmed valid findings (the three completed reviews), deduplicated

**Class A — "unhoused data" (a value a spec consumes that no port produces).** The reviews' dominant class and the strongest work:
- `reader_guard` — **1 occurrence set-wide** (`PSQ:66`), no producer; the ORB swap's whole correctness rests on it.
- `translate_result` — **0 occurrences in Block §3.1's census** that `Parent:25` must follow "verbatim"; four ruled mechanisms key on it.
- G-12's Q-5′ table (MC-12); `early_fired` (no write edge); LRQ `tlbi_inv` input + `stale_epoch` (0 in PSQ/VSQ/StoreUnit); RAW's `revoke` entry ids (no producer); RAW's staging register (the spec forbids one it then assumes).
- The vector `(rob_idx,uop_idx) → lq_idx` bridge (H10) — `lq_idx_of` exists nowhere (`vsq_id_of` does).

**Class B — vacuous / wrong gates:**
- `st_addr_ready` vacuously holds pre-STA (a not-yet-STA'd store's link set is empty) — C1-B.
- The `st_addr_ready` barrier clause is missing from **Block §0's canonical row** (H20) though PSQ/Parent carry it.
- Zero-participation load uop can never complete (H24 — the MergeBuffer's arrival-only trigger).

**Class C — arithmetic/contract breaks:**
- `DTLBPorts=5` vs **7 requesters** (H22); the SEGMENT contract `LMUL×(nf+1) ≤ 8` stated nowhere (H23); RAW's `whole_line` gloss inverted (M1); LQSupport's credit invariant false at reset (H25).

**Class D — key-space errors under D-1=B:**
- RAR's age test keys on `rob_idx` (shared by siblings) — H18; RAW's worst-case slot bound disagrees with PSQ's (H15).

**Class E — interface arity/order:**
- `set_reservation` 3-arg caller vs 4-arg callee (M-1); `write_data` arg order + dropped `tid` (M-3); three `execute_vec_load` signatures (M3).

**Class F — record/status layer:** the ADR's own §3 status self-describes as "APPLIED / consistent end-to-end" while its §137 says DOWNGRADED and `[g-20]`/`[g-22]` are pending (R1); CONTEXT carries ~8 superseded rules as live text (R5); the consolidated register has `[g-21]`/`[g-22]`/`[g-dealloc-source]`/`g-18` mis-claimed (M9/M10/M11/M12); the frozen-port plan still forbids E5 (R4); the 15 named testplan files + test dirs don't exist (R8).

**Class G — the `[g-20]`/`[g-21]`/`[g-22]`/`[g-L15]` new-gap cluster** and the `[M11]` storeList uniqueness — registered, several now ruled.

## 4. What I am NOT doing

**Not a fifth per-file text pass.** The main review named the root cause precisely and I accept it: **the fix waves edit per-file and never re-read the sibling files that cite them** — the parent family added the `retire_ready` row in `f06637c911` and the two notes pointing at it were written in the same wave and never revisited. A fifth per-file pass would produce the same shape of defect. **The unit of the next pass must be the W-row / the cross-file relationship**, which is what these reviews did by hand.

## 5. Proposed plan

1. **Apply the 6 authority corrections** (5 above + G-10) — done at the ADR already this session.
2. **One interlocking fix pass, keyed on the cross-file relationship** (not per-file): for each Class-A "unhoused datum", add the producer + the consumer + the W-row **in the same edit**, re-reading the sibling that cites it. This is the reviews' recommended unit change.
3. **Reconcile the record layer** (Class F): the register's mis-claims, CONTEXT's 8 stale rows, the ADR/plan status lines, the E5 supersession marker.
4. **Then** a fresh review, and only then Batch-1.

**Honest assessment:** the architecture has survived every review unchanged — no review has re-opened a settled mechanism. What keeps failing is the *bookkeeping of its composition*: cross-file seams and record integrity. The volume is converging (the defects are smaller and more local each wave), but they will keep appearing as long as the edit unit is the file.

# Fix log — family L (load) fix pass, 2026-10-06 (wave 2: ADR 0043 §14 review fixes + §15 R1–R5)

**Files edited (6 — this family's whole assignment; no other file touched):**
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md` · `LSQv2_LoadQueueReplay_SubBlock_Spec.md` ·
`LSQv2_LoadUnit_SubBlock_Spec.md` · `LSQv2_LoadQueueRAR_SubBlock_Spec.md` ·
`LSQv2_LoadQueueRAW_SubBlock_Spec.md` · `LSQv2_MergeBuffer_SubBlock_Spec.md`

**Authority read before editing:** `.trae/skills/pyo3-debug/IMPORTANT.md`; ADR 0043 **§14 + §15**
(esp. §15 R2/R3/R4/R5); `reviews/response_2026-10-06-lsqv2-wave2-reviews.md` §2–§3;
`reviews/lsqv2-comprehensive-review-2026-10-06/{00_MAINAGENT_REVIEW,00_CONSOLIDATED_REVIEW,03_load,06_mainagent_crosscut}.md`;
`reviews/review_2026-10-06-lsqv2-post-textpass-full-set-audit.md` (PT-H12…H18);
read-only cross-checks: Block §0/§2/§3/§6/§7, LQSupport §1.1/§3, PSQ §1.1/§1.3/§2, VSQ, parent §1.2/§3.2, StoreUnit §1.1.

**Hygiene:** every file verified **CRLF = 0** after every write (`grep -c $'\r'`); all table pipe
counts re-verified consistent post-edit (0 mismatches across the 6 files); §0–§8 section structure
preserved in all 6.

---

## 1. The rulings applied

| Ruling | File(s) | Where it landed |
|---|---|---|
| **R2 — a zero-participation load uop completes VACUOUSLY** | **MergeBuffer** (mechanism home), **VLQ** (ledger half), LoadUnit (the cflow former's clause) | MB §3.2 #1 (the completion condition is **assessed per cycle and is vacuously true on an empty participating set**; the trigger is the **`alloc_slot`/`vec_exec_context` edge**, not an arrival; `has_exec_context` stays the precondition) + §3.2 #3 (the same fire path) + §6 `test_zero_participation.py` + the new §7 R2 struck/added table. VLQ §1.1 (`mark_committed`'s vector clause) / §3.2 #2 / §3.5 / §6 `test_zero_participation_completion.py` / §7. LoadUnit §3.1a #1 ("no cflow" must not be read as "not yet generated"). |
| **R3 — `generation_alloc` RETURNS the `lrq_idx`** | **LRQ**, **LoadUnit** | LRQ §1.1 `generation_alloc` (**returns `[(lq_idx, lrq_idx)]` combinationally, D1 discipline**, one per cflow, ascending-`lq_idx` order, producer named = the `do_allocate` slot return) + §1.1 `enqueue` (**`lrq_idx` REQUIRED on every req** — it is what the fate frees/reuses) + §3.1 kinds 1/2 (addressed by `lrq_idx`, replacing the `sched_index`-only-on-re-issue reading) + §4 latency row + §6 `test_generation_handle.py` + §7. LoadUnit §1.0 s0 row, §1.2 (**new `generation_alloc`/`generation_hold` output row — LOD-7**: this file had no row though §1.0/§3.1a named it the caller), §2 (`s0_l`/`s2_l`/`hold.park` — **`lrq_entry_id`'s producer is now stated: the birth-returned `lrq_idx`, latched at the generation edge, NOT an s2 product**), §3.1a #3, §6. |
| **R4 — the load side of the cross-line change** | LoadUnit, RAR, RAW, (MergeBuffer/MB unaffected) | LoadUnit §0 ADR 0022 bullet (**`is_frag1` is LOAD-ONLY**, Block §2.1 `[g-frag1]`; one remaining setter = the scalar line-crossing load's high-side pass; §3.6 #2 (**the high side is a LOAD-side pipeline half, not an entry and not a store-side structure** — the "store-side UnalignQueue thing" reading struck; a cross-line scalar **store** is two ordinary cflows with two PSQ entries) + §3.6 #4 (the low side owns the single entry, named by its `lrq_idx`). RAR §0 (low-line-only **confirmed correct**, and now for R4's reason — `[g-12]` closes by construction; nothing load-side changed beyond deleting the reading). RAW §7's new R4 row (a high-line store cflow is an **ordinary** payload slot). |
| **R5 — G-11's free-at-accept is scoped to the VectorLSQ `uops[]` record ONLY** | LoadUnit (+ MergeBuffer cross-ref) | LoadUnit §2 `state_coalesce` row — **SCOPE OF G-11 paragraph**: the free-at-accept is the **`uops[]` record's**; **this block's coalesce/state record must OUTLIVE the hold/park** (it re-generates the stalled uop's cflows) and is discharged at the completion of the uop's cflow generation or on squash. §3.1a #4's G-11 note re-scoped. §6 `test_record_lifetimes.py`. MergeBuffer §0's new R5 cross-ref (the MB slot is not in G-11's scope either). |

## 2. The verified text defects fixed

| ID | File:site | Fix |
|---|---|---|
| **RAW:21** (`visibility_frontier` release clause) | RAW §0/§1.1/§3.1/§3.2 | **Verified already fixed by the P family** — all four sites key on `is_before`/`is_not_before(visibility_frontier, sq_snap)`; the addr-ready form is demoted to the §1.4 diagnostic row with the "replaced, not supplemented" reason. No change needed; recorded. |
| **RAW:168 / LOD-5** | RAW §7 (R5 index table) | The index row read "the park is not the repair (**nuke + replay from the LRQ's stored VA**)" — G-6's strike had not reached RAW. **Re-worded** to "the repair is NOT a stored-VA replay: squash + refetch, a fresh dynamic instance with a fresh generation-time LRQ entry, operands re-read; the stored-VA departure is the LIVE-ENTRY kind only". A **G-6 row added to RAW's G-table** (§7). |
| **H18** | RAR §2/§3.4 | §3.4's younger-than filter **re-keyed from `rob_idx` to `lq_idx`** (uop-unique under D-1=B; the sibling case silently missed before), with the space check (VLQ space, `2·VLQSize`) and the half-range exactness premise. §2's two field rows re-stated (`lq_idx` = age **and** release key; `rob_idx` = squash key + anchor payload only). §6 `test_age_key_uop.py` (sibling-uop positive, bare-`rob_idx` negative, wrap case). |
| **LOD-3** | LoadUnit §3.4 row 6 (+ row 2, §3.7, §3.8) | The **vector carve-out**: `fu_real_complete`/`sb_setReg`/`create_vec_load` do **not** fire from LoadUnit on the vector path — they are the **MergeBuffer's per-uop fire (Q40)**; this block contributes only the return-beat scatter. Made symmetric at row 2 (whose "nothing else" now names the three). §6 `test_vector_fire_carveout.py`. MergeBuffer §1.2's `create_vec_load` row records the receiving half ("this block is the SOLE fire site of these three on the vector path"). |
| **LOD-4** | RAR §2 (+§0) | **`entries[i].lrq_idx` added** (alloc-written, payload-supplied) — the association carrier LRQ §2/§3.1/§3.5 and RAR §0 cited, which existed only as an `alloc_and_query` payload member. RAR §0's G-4 bullet names it. §6 `test_rar_association_field.py`. |
| **H12** | LRQ §1.1/§2/§3.1/§6 | **Payloads reconciled with the mutation discipline.** `generation_alloc` now carries `(cflow, uop, cause, block_ref, resolved_addr, mb_link?)` — the fields §2 says it writes (it previously carried none of `uop`/`cause`/`block_ref`); `rar_reg` and `tlb_hint_id` are **explicitly not** payload members (born `None`). §6 `test_payload_completeness.py`. |
| **H13** | LRQ §1.1/§1.3/§3.5/§3.7, LoadUnit §3.8 | **`early_fired` gets its write edge**: the new **`set_early_fired` callee port** (producer = LoadUnit's s2 early site, now named there). **The no-pass kill path**: LRQ §1.3's new **`kill_real_complete`** output fires the owed compensating `fu_real_complete` for a killed `early_fired ∧ ¬real_fired ∧ ¬scheduled` entry (held on `C_MA`/`C_ST`/`C_SMF` or parked — **no pass exists, so LoadUnit's row-1 kill path could never fire it**); the two kill paths are stated disjoint on `scheduled`. §6 `test_early_fired_write_edges.py` (LRQ) / `test_early_fired_edge.py` (LoadUnit). |
| **H14** | LRQ §1.1/§1.3/§3.6, (LoadUnit §1.2 consumes) | **The missing `tlbi_inv` callee port added** (parent W16 route) as the sole writer of `stale` + the `stale_epoch` latch; **`stale_count`/`has_stale` added as §1.3 outputs** — the export §3.6 asserted (`tlbi_sync_comp` counts them) and LoadUnit §1.2 ORs, with no producer before. §6 `test_tlbi_ports.py`. **Store-side (`stale_epoch` in PSQ/VSQ/SU) is the S family's — untouched here.** |
| **H16** | RAW §2/§3.3/§4/§6 | `nuke_pipe.p0` declared as an **ARRAY**: `p0[0..P0Slots-1]`, `P0Slots = MaxFlowNum + storeAddrPorts` (the port's own bound), with `p0_occupied` + `p0_age`. The staging claim is now homed and determinism stated (a staged contributor is older-or-equal in arrival, so the oldest-wins winner is invariant); §4's latency row states **N+3 per contributor, `≤ N+3+P0Slots−1` for a maximal call**. §6 `test_staging_p0.py`. |
| **H17** | RAW §1.1/§1.2(+§1.3→§1.4 renumber)/§3.1/§4/§5/§6 | **A response interface added**: §1.2 `resp[slot] = (alloc_id, nacked)`, registered s2→s3, mirroring RAR §1.2 — the producer of the `entry_ids` `revoke` consumes. §1.1's `revoke` row names it; §4's intra-pass order populates it; §2's state tuple gains `resp`; §5's revoke bullet re-worded; §6 `test_squash_and_revoke.py` extended. |
| **LOD-1** | LRQ §1.1/§3.8, LoadUnit §3.1a #3 | **`k ≤ LoadPorts` DERIVED, not asserted**: the bound follows from **`FlowIssueRate = 1`** (Block §2.3 — one cflow/cycle/issuing source) over the `LoadPorts` sources that can generate in a cycle, which is exactly why LQSupport §1.1's LRQ `alloc_width = LoadPorts` suffices. Both sites name the **three files a `[g-1]` "unpaced" ruling must move together** (the bound, `alloc_width`, Block §2.3's knob). R3/I12's only unproven premise is thereby discharged — or explicitly re-opened. |
| **M-1** | LoadUnit §1.2/§3.9 | `set_reservation` call sites are now the **4-argument** form `(tid, paddr, size, rob_idx)`, matching StoreUnit §1.1's callee. |
| **M-3** | LoadUnit §3.9 | The `write_data` citation is aligned to **PSQ §1.3/§3.2** and the file explicitly carries **no arity claim** for a call it never issues (the S side owns the argument order). |
| **LOD-5** | (see RAW:168 above) | — |
| **MC-11** | RAW §0, LRQ §0, VLQ §3.5 | `is_before`/`is_not_before` now **cite Block §0's predicate row** (the set's single definition) at each file's first use, stating the direction convention, the strict/non-strict split, the VSQ-id space, and the half-range exactness condition (Block §0/I19's R4 bound). They are **not redefined** anywhere in L. |
| **LOD-7** (bonus, same seam as R3) | LoadUnit §1.2/§3.1a #3 | LoadUnit is named the **assembler of the per-cycle union** (coalesce emit + scalar s0 accept → one `generation_alloc` call, ascending `lq_idx`) and the source of the ordering key — the "no stated assembler" half of LOD-7. |

## 3. Rulings the family's edits did NOT need to make (checked, left alone)

- **R1 (§15)** — the PSQ computes `credit_return`; no L-file participates. Not touched.
- **R3 (§15, DTLBPorts=7)** — Block §2.2 already carries it. Not touched.
- **H12's** registration-eligibility clause (G-5) and **I16's** two-site narrowing — already correct in
  LoadUnit §0/§3.9 and RAW §0/§1.1/§3.1 (#3); verified, not re-edited.

## 4. Flags — unresolved / for the architect (not invented)

1. **`[g-1]` (`FlowIssueRate`) is now load-bearing, not cosmetic.** LOD-1's fix makes `k ≤ LoadPorts`
   *depend* on `FlowIssueRate = 1` being the pacing rule. If the architect rules generation **unpaced**,
   three artifacts must move together (LRQ §1.1/§3.8's bound, LQSupport §1.1's LRQ `alloc_width`,
   Block §2.3's knob) — stated in the text at both L sites so the dependency cannot rot silently.
2. **`[g-L13]` (`rar_reg` back-reference vs deletion)** — unchanged and now **decoupled**: LOD-4's new
   RAR `entries[i].lrq_idx` carries the association, so deleting the LRQ-side `rar_reg` is purely
   mechanical. Flagged, not decided.
3. **`[g-L14]` (the `retranslate` flag's carriage on `reissue_out`)** — still open on both halves; this
   pass did not invent a field. LRQ §3.6 + LoadUnit §3.10/§8 still flag it.
4. **`[g-L15]` (`mb_index`/`entry_id` carrier into the coalesce stage)** — unchanged; the R5 scope fix
   (`state_coalesce` keeps its lifetime) actually **removes one argument** for the combinational-read
   alternative (the record now demonstrably outlives the accept), which is recorded in LoadUnit §2 but
   **the carrier choice itself is still flagged, not decided**.
5. **H16's `P0Slots` sizing** is derived from §1.1's own call bound (`MaxFlowNum + storeAddrPorts`); if
   that bound ever moves, `P0Slots` moves with it — stated in RAW §2.
6. **The `[g-12]` "closed by construction" claim (RAW §7 / RAR §0)** rests on R4's store-side edit
   landing in the **S family's** files (PSQ/StoreUnit). This family's text asserts only the *load-side
   consequence*; neither file edits the store side.

## 5. New inconsistencies introduced (self-audit)

**None found.** Specific checks run after the edits: (a) table pipe-counts per file — 0 mismatches;
(b) CRLF = 0 in all six; (c) `§1.3`→`§1.4` renumbering in RAW chased through every internal cite
(3 fixed, the remaining `§1.3` is `LQSupport §1.3` — a different document); (d) the `lrq_idx` rename
chased through LRQ (3 sites) so no `sched_index` remains as a fate-edge key (it survives only as the
`reissue_out` payload's own field name, which is correct — that IS the selection handle);
(e) the R2 addition does not contradict §3.5's "a never-completing uop holds its entry open": the
zero-participation uop is explicitly excluded from that class at all three sites (MB, VLQ, LoadUnit).

**One item a reader should know:** `RAW:21`'s release clause was **already correct** — the P family's
fix landed. The brief's "verify" is discharged with the check recorded in §2 rather than an edit.

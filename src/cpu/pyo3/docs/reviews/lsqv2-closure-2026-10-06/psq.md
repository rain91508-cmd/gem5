# PSQ/ORB + VSQ — LSQv2 review vs ADR 0043 (HEAD = 343ccf84b6+)

Reviewer: parallel spec reviewer #S2 (physical/virtual store queues).
Mode: DOCS-ONLY. No repository file was modified; no tests were run.
All searches were executed **inside WSL** (`wsl.exe -d Ubuntu-22.04 -- grep/sed`) per the mount caveat.
Every null result was re-verified against a known-present string in the same file
(final sanity batch: `promote-oldest` ×4 in PSQ, `barrier_processed` ×15 in VSQ — both returned matches,
so the null results reported below are trustworthy).

---

## 0. Coverage

### Files read in full

| File | Lines | Read |
|---|---|---|
| `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | 277 | 1–277 (all) |
| `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | 232 | 1–232 (all) |

### Authority / cross-reference material read

| File | Extent |
|---|---|
| `/home/cp/gem5/.trae/skills/pyo3-debug/IMPORTANT.md` (the `.qoder/skills` path is a symlink to `.trae/skills`) | full |
| `.../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` | full (161 lines, §1–§13 + Consequences + Rejected) |
| `.../block_spec_cl/LSQv2_Block_Spec.md` | targeted: §0 rows (`sq_snap`, VSQ-id frontiers, I18, ORB, UnalignQueue), §2/§2.1/§2.2/§2.6 parameter tables, §3.1, §3.5(a)/(c), §3.6 publication table, §4 rows 10/12/13, §6.2 steps 1–6, §6.4a, §7 |
| `.../block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md` | targeted: §1.2 W1–W18 rows, §1.2a read mesh, §2 (`state_psq_credits` deletion, `state_nsq`), §3.1 #2, §3.2 row 3/3c, §3.6 NSQ |
| `.../block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md` | targeted: §0 (V2-F2), §1.1/§1.2 port rows (`set_executed`, PSQ `write_data`, `amo_old_value`), §2 (`vstd[u]`), §3.1a/§3.2/§3.3/§3.4/§3.5/§3.6 headers + AMO/SC text |
| `.../block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md` | targeted: §0 (R5 bullet), §1.1 (`register`, `store_addr_writeback`, `revoke`), §3.1/§3.3 P0–P3, §4, §6 |
| `.../block_spec_cl/LSQv2_LoadQueueReplay_SubBlock_Spec.md` | targeted: §0 I17, §1.1 `enqueue`, §2 `block_ref` row, §3.2 cause table (`C_FF`/`C_MA`/`C_ST`/`C_SMF`) |
| `.../block_spec_cl/LSQv2_StoreSetCL_SubBlock_Spec.md` | targeted: §0 (LFST update point, ADR 0043 §9), §1.1/§1.2, §2 (`state_lfst`, `state_storeList`), §3.1/§3.3/§3.4 |
| `.../block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md` | line 79 only (to resolve PSQ §3.5's `LoadUnit:79` citation) |
| `.../docs/reviews/fixlog_2026-10-05-R5R6.md` | §"rulings restated" + the per-file VSQ/PSQ change tables |
| `.../docs/reviews/fixlog_2026-10-05-gateABC-S-store.md` | targeted: M7, M14, R4 rows + the residual-gap list |
| `.../docs/reviews/response_2026-10-05-gate2-cflow-spec-reviews.md` | section headings + §3.1/§3.2 (the overstated/disputed adjudications) |
| `.../docs/reviews/review_2026-10-05-lsq-v2-gate2-cflow-spec-fidelity.md` | targeted grep only (`block_ref`, `evict`, `liveness`) — to avoid re-reporting adjudicated items |

### NOT covered (deliberately out of scope)

- The other 11 `LSQv2_*` specs beyond the targeted greps above (LoadUnit pipeline rows, MergeBuffer, VectorLSQ, LQSupport, VirtualLoadQueue, LoadQueueRAR, TestbenchInjection) — read only where a PSQ/VSQ cross-reference had to be resolved.
- `superpowers/o3_execute/CONTEXT.md` (the glossary) and the three plan-set files — **not read**. The ADR was taken as the sole authority per IMPORTANT.md's supersession rule; no term in my two files needed a CONTEXT lookup that the ADR did not already settle.
- `reviews/audit_2026-10-04-gate2-S-store.md` (the 49-row Gate-2 audit) — not read in full; only the two review files and the two fixlogs were sampled, to check whether a finding of mine had already been adjudicated.
- Any `.py` implementation file. Per the "spec first" iron rule and the docs-only mandate, no code was consulted; every finding below is a spec-text defect.
- Git history was not inspected beyond the HEAD state of the two files (the copies I read are byte-identical `cp`s of HEAD).

### Method note

Both target files were copied to `C:\Users\chenpeng\AppData\Local\Temp\lsqv2-review-2026-10-06\copy_PSQ_spec.md`
and `copy_VSQ_spec.md` because the `Read` tool on the UNC path returned `EIO`. Line numbers in this report are
the originals' (the copies are byte-identical; `wc -l` = 277 / 232 on both sides).

---

## 1. Fidelity matrix

Verdicts: **F** = Faithful, **P** = Partial, **M** = Missing, **C** = Contradicts, **n/a** = not this file's ruling.
Finding IDs in the last column refer to §2 below.

| # | ADR 0043 ruling | Spec locations (file:§:line) | Verdict | Note |
|---|---|---|---|---|
| 1 | §1 bank geometry (VLEN buffer, byte *n* ↔ bank *n*, `BankAddrW`, one beat per cflow, conflict split) | PSQ §0:15, §2:82, §3.5:158 | F | Restated verbatim; the H13 byte-key-set consequence is drawn correctly. |
| 2 | §2 free list; dispatch reserves `nsLsElem`; STA allocates `psLsElem`, releases the delta | PSQ §0:16, §1.1:39–40, §2:74, §3.0:108, §3.1:114; VSQ §0:19, §3.1:95–96 | F | Arithmetic and edge (`reserve_credits` at admission) match. |
| 3 | §2 one VSQ entry per uop at dispatch, in order | VSQ §0:19, §3.1:96 | F | — |
| 4 | §2 masked-off/skipped flows allocate nothing; born-`vec_inactive` deleted; Q-2(b) marker-bundle retires; H1's `vec_inactive` no-op-pop class deleted | PSQ §0:16, §2:102 (struck), §3.5:163, §6:239 | P | `vec_inactive` and the no-op-pop class are correctly struck and tested. **Q-2(b)'s marker-bundle rule is never named** in either file (Block §0 I1:90 does name both) → PSQ-24. |
| 5 | §2 ORB sizing = dispatch→STA-window constant, independent of `PSQSize` | PSQ §2:75, §8[g-2]:267 | P | The rationale is reproduced but contradicts §3.6:171's second ORB role (post-STA overflow), which is the role the liveness proof needs → PSQ-13. |
| 6 | §2a drain in VSQ program order; K = `DcacheWritePorts` beats in flight per VSQ entry; `storesInFlight` counts allocated cflow entries; I4 at uop granularity | PSQ §0:20, §1.2:54, §3.5:151 | F | Matches Block §2 `DcacheWritePorts` row and parent W10. |
| 7 | §2a a VSQ entry frees only when its whole link list is drained ∧ freed ∧ ORB-empty | PSQ §1.2:56, §3.5:165, §3.8:194; VSQ §0:17, §3.2:103 | C | The condition is stated but is **vacuously true for any entry with no PSQ record** → PSQ-01. |
| 8 | §3 pre-computed age matrix over VSQ ids; each PSQ entry carries its VSQ id; entries of one VSQ linked; **the VSQ entry holds the link head** | PSQ §0:17, §2:66/68/93, §3.3:129, §5:221; VSQ §1.3:59, §3.4:139 | P | VSQ-id field ✓; PSQ correctly disclaims owning the matrix (M6). But the **link head has no owner** (PSQ says the VSQ holds it and also lists the lists as PSQ state; VSQ §2 declares no such field) → PSQ-08. Matrix dimensions/write events unspecified + a position-derived alternative → PSQ-09. |
| 9 | §3 physical slot order is nowhere used as an age | PSQ §2:68, §3.3:129, §3.8:197, §5:221; VSQ §1.3:59, §5:187, §6:202 | P | Clean everywhere except VSQ §1.3:59's "a combinational compare over the **enqueue/dequeue positions**" → PSQ-09. |
| 10 | §4 uniform key `{line PA, 64-bit bitmap}`; coverage ⊆; single youngest match; no merge | PSQ §0:18, §2:82, §3.3:124–137 | F | Supplier/blocker two-class split is a sound refinement of C1-7/M21. |
| 11 | §4 uncovered (incl. two cflows of one uop) → `C_SMF`, wake on promote-or-drain | PSQ §3.3:136, §3.6:178–181, §5:224 | P | Both wake events are produced here. But the **wake key is emitted as an entry**, not a VSQ id → PSQ-03; and the "no separate promote port" claim does not match the consumer's `promoted(block_ref)` term → PSQ-11. |
| 12 | §4 intra-uop guard = line match ∧ bitmap overlap ∧ **different VSQ uop**, at all three match sites | PSQ §0:18, §3.3:129/136 | P | §0 restates the ADR's three-site predicate; §3.3's operative rule is a different predicate (`vsq_id == Q.pair_vsq_ref`, AMO/SC only). Reconcilable via ADR §12 R1's "`pair_vsq_ref` … the general same-instruction rule", but the two forms are never reconciled in-file → PSQ-22. RAW-side sites are the RAW spec's. |
| 13 | §4/§5 ORB entries never forward and never translate | PSQ §3.3:126–127/139, §3.6:171 | F | "never run the STA-time **first** translation" is a correct local reconciliation of ADR §5's blanket "never translate" vs §11's ORB re-translation origin. |
| 14 | §5 ORB: free-list + **age-ordered linked list** per thread; lacking addr/data prefers to stay; oldest-best promotes; youngest replaced; PSQ keeps a youngest record; full bidirectional swap incl. addr-ready evictions | PSQ §2:66/75, §3.6:171–176 | P | Policy prose is faithful, but §2 declares **no ORB age list and no ORB entry field set**, and "oldest **eligible**" is undefined → PSQ-09. Eviction is permissive ("may") and absent from §3.1 → PSQ-04. |
| 15 | §5 correctness rests solely on the visibility frontier | PSQ §3.6:171, §3.8:195 | C | See #21. |
| 16 | §5 reader-guard: a swap stalls while any reader is mid-flight (6 named reader classes) | PSQ §2:66 (`reader_guard`), §3.6:183, §6:240 | P | Nine sites enumerated, matching the ADR's six classes. But `reader_guard` has **no set/clear rule, no reporting interface, no granularity**, and two sites name readers that do not exist in their owning specs → PSQ-07. |
| 17 | §5 free counter init = PSQ + ORB entries | PSQ §2:74, §3.0:108 | F | — |
| 18 | §6 NSQ is **vector-only**; scalar stores stall their scalar IQ | VSQ §3.1:95 | P | The admission conjunction is restated without scoping the `∨ NSQ-slot-free` disjunct to vector reqs (the parent scopes it correctly) → PSQ-25. |
| 19 | §7 single address; `paddr2`/`cross`/`memory_type2` struck; scalar-only UQ; vector unaligned raises | PSQ §0:19, §2:81/102, §3.5:159, §5:222, §7:249 | F | Strikes are complete and annotated with the right ADR sections. |
| 20 | §7a `nsLsElem`/`psLsElem` naming sweep | both files throughout | F | No `numLsElem` residue found in either file. |
| 21 | §8 R1 head-early per-uop drain (as amended) | PSQ §0:20, §3.4:141–147; VSQ §0:15–18, §3.2:105–115 | F | All three conjuncts present in VSQ §3.2 #1b and PSQ §3.4. |
| 22 | §8 R2 drain-then-trap + `vstart = uop_idx·(VLEN/EEW) + elem` | VSQ §3.2:116, §6:199 | F | Owner of the trap fire flagged as [g-13] — acceptable. |
| 23 | §8 R3 post-vstart cancel | VSQ §3.2:117, §6:199 | F | — |
| 24 | §8 **vstart three-case**, incl. case (3) interrupt mid-R1-drain ⇒ drain-then-interrupt | VSQ §3.3:131 (case (1) only) | M | `interrupt` appears in **neither** file (verified by grep). Under R4 the wait condition is the head's FREE event, which no section states → PSQ-14. |
| 25 | §8 STD routing uop-granular; per-cflow `write_data` via the element→cflow map; ORB entries carry their own data | PSQ §0:23, §1.1:41, §3.2:120, §3.6:171 | F | — |
| 26 | §8 **STD-before-STA**: early STD temp-stored in an ORB data-only entry, read out + routed at STA | PSQ §1.1:41, §3.2:120, §3.6:171, §3.7:187 | C | The mechanism exists, but its **credit accounting contradicts §3.0's exhaustive mutator list** and it has no admission bound → PSQ-05, PSQ-06. |
| 27 | §9 vector LFST entries per-uop, CSR-gated | n/a (StoreSetCL owns; PSQ §5:228 puts StoreSet out of scope) | n/a | Relevant only to reader-guard site 9 → PSQ-07. |
| 28 | §10 VSQ-only placeholders: no PSQ slot, no credit, never NSQ/ORB | PSQ §0:24, §3.6:169; VSQ §0:25, §3.6:147 | F | PSQ's supersession note (Q26) is correctly placed. |
| 29 | §10 companion 1 — `barrier_processed` on the VSQ entry ctrl | VSQ §2:79, §3.6:149 | F | Setter flagged [g-10] — acceptable. |
| 30 | §10 companion 2 — the **addr-ready** frontier holds at `barrier ∧ ¬processed` | VSQ §3.6:150 (cites PSQ §3.8); PSQ §3.8:193 | M | PSQ §3.8 states a barrier clause **only for `visibility`**, and its `st_addr_ready` gloss carries a "(with store bytes)" filter that excludes placeholders → PSQ-10. |
| 31 | §10 companion 3 — the visibility frontier gains the barrier clause | PSQ §3.8:195; VSQ §0:21, §3.6:151 | F | — |
| 32 | §10 companion 4 — the drain gate holds/skips on the VSQ flag; a processed barrier retires with its `rob_idx`, no pop exists | VSQ §3.6:152; PSQ §3.5:163 | P | Present, but §3.6 #4's "frees in the same cycle the retire fires" is asserted with no mechanism and contradicts §3.2 #1a's "independent of the retire walk" → PSQ-01. |
| 33 | §10 companion 5 — H1's no-op-pop classes lose the barrier class | PSQ §3.5:163, §6:239 | F | — |
| 34 | §10 companion 6 — placeholders are scalar-only | VSQ §3.6:153 | F | — |
| 35 | §10 a placeholder carries the anchor's `rob_idx`; an aq-load anchor shares the load's `rob_idx` | VSQ §2:76, §3.6:156 | P | Stated; but the `enq_alloc` payload's `is_placeholder_anchor` field — the only thing that distinguishes an anchor from a FENCE and from a real rl-store/aq-AMO — is never defined or stored → PSQ-12. |
| 36 | §10 rl-stores/aq-AMOs keep real PSQ entries; the SQ half holds the frontiers as an ordinary store | PSQ §0:24, §3.6:154(VSQ); VSQ §3.6:154 | F | — |
| 37 | §10 VSQ-id ordering frontiers; `sq_snap` is a VSQ id; `is_not_before(frontier, sq_snap)` | PSQ §3.3:129, §3.8:197; VSQ §0:20 | F | — |
| 38 | §10 AMO-DRAIN `C_ST` gate needs only strictly-older stores drained | PSQ §3.3:129 (`in_window` = strictly older); VSQ §3.3a:135 | F | The consumer-side proof is correctly delegated to Block §6.3. |
| 39 | §10 C-3 single-write discipline (STD accept for `is_atomic` calls no `write_data`) | PSQ §0:24, §3.2:120 | P | Rule stated; but `is_atomic` is **not** in the `write_addr` payload nor in the ctrl table, so the PSQ cannot evaluate "outside the SC/AMO resolution forms" → PSQ-15. |
| 40 | §10 C-4 retire-never-`committed` closed by R1's executed-gate | PSQ §0:24, §3.4:143; VSQ §3.2:115 | F | — |
| 41 | §11 TLBI stale marks live on PSQ+ORB entries; both frontiers hold; per-entry re-translation; epoch-stamped responses; `tlbi_sync_comp` = zero stale across LRQ/PSQ/ORB | PSQ §0:25, §2:95, §3.8:197, §3.9:201 | F | The "stale and Nack are one entry state" unification is faithful. |
| 42 | §11 cflow translate Nack = entry-driven retry (the entry keeps its mark and drives re-translation) | PSQ §3.1:114, §3.9:201, §1.3:60 | F | Port declared; the missing parent W-row is correctly flagged [g-16]. |
| 43 | §11 addressed CBOs are real PSQ entries (zero = a zero-byte cflow; clean/flush/inval = whole-line bitmap, no data; drain issues the maintenance action; FENCE ≠ CBO in one VSQ entry); addressless ops stay VSQ-only | PSQ §0:25, §2:86, §3.1:114, §3.3:127, §3.5:160 | F | "Addressless ops stay VSQ-only" is only implicit (via VSQ §3.6); acceptable. |
| 44 | §11 scalar misaligned: in-line native, cross-line via the UQ, drain both sides in order, UQ engages ⟺ line crossing | PSQ §0:19, §2:100 (`uq_pending`), §3.5:159, §5:222 | P | Faithful; the pop rule does not tie "final resp" to `uq_pending` → PSQ-27. |
| 45 | §11 store admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free), credits at the edge; the free list can never go negative | PSQ §0:16, §3.0:108; VSQ §3.1:95 | F | — |
| 46 | §11 credit-metered sizing (`PSQCredits ≥ MaxFlowNum`, no instruction-level PSQ constraint) | PSQ §0:16 | F | Agrees with Block §2.6:196. |
| 47 | §11 `st_data_ready_vec` RETIRED | PSQ §3.8:197, §5:253, §6:243 | F | — |
| 48 | §12 R1 `sq_snap` = the VSQ allocation frontier at the instruction's dispatch position, sampled **pre-own-reserve**; an AMO's own SQ half lands at `vsq_id ≥ sq_snap` | VSQ §0:15, §3.1:96, §3.3a:135, §6:196; PSQ §1.1:42, §3.3:129 | F | VSQ §3.3a states it exactly as ruled and correctly refuses to re-derive Block's proof. |
| 49 | §12 R2 the PSQ owns `free_credits` (init `PSQSize + ORBSize`); the parent reads it combinationally; the parent's credit FF is deleted; four PSQ-side mutators | PSQ §1.1:39, §2:74, §3.0:110, §3.7:187, §5:229, §6:244, §7:259; VSQ §3.1:95, §5:189 | P | **No PSQ or VSQ text says the parent owns or mirrors the counter** (verified by grep) — R2's core is faithfully applied and matches Block §2.2/§2.6 and the parent's `state_psq_credits` deletion row. Two defects: the mutator list is not actually exhaustive (→ PSQ-05) and the cancel mutator's **amount** is unobtainable from the stated interface (→ PSQ-16). |
| 50 | §12 R4 RETIRE (set_can_wb, retire pointer, entry stays `allocated`) vs FREE/DEALLOC (clears `allocated`, advances the dealloc pointer = `state_deq_ptr`, feeds `vsq_free` + the drain frontier); the pre-R4 "clear `allocated` at retire" text is gone | PSQ §1.2:56, §3.5:165, §3.8:194; VSQ §0:17, §2:71/75/83/84/87, §3.2:101/103/111/118, §3.3:127, §4.1:164, §5:188, §6:198, §7:211 | C | The old "clear `allocated` at retire" text **is** gone (grep-verified; only the strike note at VSQ:101 and the delta note at VSQ:211 mention it) and the two pointers are consistently named in both files. But the FREE condition as written fires **before** retire → PSQ-01. |
| 51 | §13 R5 the visibility condition = an older store that is **neither (PSQ-resident ∧ its RAW check complete) nor drained**; it subsumes addr-ready; an addr-unknown store has no PSQ entry and is therefore outside the PSQ | PSQ §3.8:195, §3.4:146–147, §1.2:52; VSQ §1.2:50–51 | C | PSQ §3.8's formula (a) omits the **check-complete** conjunct and (b) is vacuously true for a not-yet-STA'd store, while the same bullet claims to cover "the TLB-miss store" → PSQ-02-a, PSQ-02-b. |
| 52 | §13 R5 the row-6b load park is REPLACED; the hold is program order | PSQ §3.3:139, §3.8:195, §5:224; VSQ §0:16/18, §3.2:113 | F | — |
| 53 | §13 R1 AMENDED: `set_can_wb` gains both conjuncts; an ORB-resident store holds the ROB head; the check-completed conjunct covers P0–P3 | VSQ §0:16/18, §1.2:47/50/51, §2:80, §3.2:105–115, §3.4:139, §4.2:177, §5:185, §6:197; PSQ §0:20, §1.1:43, §1.2:52, §3.4:141–147 | P | All three conjuncts are stated in VSQ §3.2 #1b and PSQ §3.4, and nothing normative still says "executed" alone **except** the VSQ intro (line 11) and §0's R1 bullet (line 15), which carry no amendment marker → PSQ-23. Two near-duplicate R1-AMENDED bullets with a divergent, dangling cross-ref → PSQ-21. The "3-cycle window" is asserted without a once-per-entry guard on the fire → PSQ-17. |
| 54 | §13 R5 the store's RAW check fires when the store enters the PSQ (STA s1 straight / PSQ promotion for ORB-routed) | PSQ §3.6:176/181, §3.4:147, §1.3:60; VSQ §1.2:51 | P | Both fire points are named and the promotion-time fire's port owner is correctly flagged [g-V4-adjacent]. **No exactly-once-per-entry guard**: an entry evicted after a straight-to-PSQ STA and later re-promoted fires again, and nothing says whether `raw-check-complete` is sticky or re-armed → PSQ-17. |
| 55 | §13 liveness invariant: the ORB has no D-Cache interface; `dcache_store_pa_req` for PSQ-resident entries only; promotion is the only path to memory; promote-oldest/evict-youngest keeps the PSQ holding the oldest ⇒ monotone, no deadlock; the starter is guaranteed | PSQ §0:21, §3.5:153, §3.6:173–176; VSQ §0:16(d) | C | The invariant is stated in the right places, but **the policy as specified does not imply it**: §3.1's allocation procedure has no eviction branch and §3.6's eviction is a "may". Counter-example in PSQ-04. The starter's parenthetical is also wrong → PSQ-26. |
| 56 | §13 R6 `SEGMENT ∧ nf=0` hard-raise | n/a (VectorLSQ §3.1 #1) | n/a | Correctly absent from both files. |
| 57 | §8 D-1=B one ROB entry per vector instruction; uops share `rob_idx` | VSQ §0:15, §2:77, §3.2:99, §3.5:143 | F | `uop_id := (vsq_id, uop_idx)` matches Block §0 (H5). |
| 58 | I4 `squash ∩ canWB = ∅` | PSQ §0:20, §3.4:143, §3.7:187, §6:241; VSQ §2:83, §3.3:126, §6:203 | F | Both halves asserted. |
| 59 | I19 frontier re-base min-rule in VSQ-id space | PSQ §3.7:187, §3.8:197; VSQ §0:23, §3.3:128 | F | — |
| 60 | ADR 0024 D1 combinational index return | PSQ §1.1:40; VSQ §1.1:37, §1.4:67 | F | — |
| 61 | V2-F1 an issued successful SC may forward; `sc_failed` never forwards | PSQ §0:22, §2:98, §3.2:120, §3.3:126/139, §6:237 | F | — |
| 62 | H6/C1-8 `sq_phys_idx` = the VSQ id; entry ids are `ps_idx`/`orb_idx` | PSQ §1:33, §1.1:40, §7:263; VSQ §1.3:58, §8[g-14]:229 | P | Stated emphatically and consistently — which is what makes §3.3's `block_ref` = "that entry" a violation of the spec's own key-space discipline → PSQ-03. |
| 63 | Interface rows agree on both ends (PSQ ↔ VSQ ↔ StoreUnit ↔ parent) | PSQ §1.1/§1.2/§1.3; VSQ §1.1/§1.2/§1.3 | P | `set_can_wb` and `redirect_clean` agree on both ends ✓. Mismatches: `write_data`'s parent W-row does not exist (PSQ-18); the VSQ's three fact reads vs the PSQ's "consumer = parent publication table" (both flagged [g-R5-facts]/[g-dealloc-source] — routed, not a new finding); `block_ref`'s key space (PSQ-03). |
| 64 | Parameter names/values agree with Block §2 | PSQ §0:27, §1:33, §2:74; VSQ §0:24, §1:31 | F | `PSQSize=64`, `VSQSize=128`, `ORBSize` TBD [g-2] (Block §2:155 agrees), `MaxFlowNum = VLEN/8`, `DcacheWritePorts=1`, `PsIdxW`/`OrbIdxW`/`BytePresentW=64`/`BankAddrW`/`NsLsElemW`/`VsIdxW` all match Block §2.1/§2.2. No numeric disagreement found. |
| 65 | Every §-cross-reference resolves | both files, all sections | P | Resolved: Block §0/§2/§2.1/§2.2/§2.6/§3.1/§3.3/§3.5(a)/(c)/§3.6/§4 rows 10/12/13/§5/§6.2 steps 1–6/§6.3/§6.4a, VSQ §1.1/§1.2/§1.3/§2/§3.2/§3.3/§3.4/§3.5/§3.6, PSQ §1.2/§1.3/§2/§3.0–§3.9, StoreUnit §1.2/§3.1a/§3.2/§3.3/§3.5/§3.6, RAW §1.1/§3.1/§4, `LoadUnit:79`. **Unresolved/stale:** PSQ §2:66's "(§3.6)" for the link head (PSQ-08); PSQ §3.1:116's `RAW:37` bound (PSQ-19); PSQ §3.2:120's "StoreUnit §2" (PSQ-28); VSQ §0:16's "§2's `check_complete` row" (PSQ-21); VSQ §3.6 #2's "PSQ §3.8" for the addr-ready barrier clause (PSQ-10). |

---

## 2. Findings

Severity: **H** = correctness/coherence defect · **M** = incomplete translation / stale-but-normative / ambiguous fire-condition / missing parameter-interface / implementation-blocking ADR-silent gap · **L** = clarity/self-containment/hygiene.

### H — correctness / coherence

---

#### PSQ-01 · **H** · The R4 FREE/DEALLOC condition is vacuously true for any VSQ entry with no PSQ record, so `state_dealloc_ptr` runs ahead of `state_retire_ptr` in the first cycle after *every* allocation

**Files:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` §3.2 #1a : 103, §3.2 #5 : 118, §3.6 #4 : 152, §4.1 : 164; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §1.2 : 52/56, §3.5 : 165, §3.8 : 194
**ADR:** §12 R4 (and §8 R1 for the placeholder case)

> VSQ:103 — "**1a. FREE/DEALLOC step (`state_dealloc_ptr` — the R4 split).** Independent of the retire walk, each cycle this structure advances `state_dealloc_ptr` past every entry that is at its **free condition**: whole cflow link list **drained ∧ freed** ∧ ORB residency empty"
> VSQ:118 — "**`state_dealloc_ptr` never passes `state_retire_ptr`, and an entry cleared by 1a is never walked by 1b** (R4's two-pointer invariant)."

**What is wrong.** Every term of the free condition is a universal quantification over a cflow link list. For a VSQ entry that has **no linked cflows**, all three terms are vacuously satisfied. Two classes of entry are in that state:

1. **Every store uop between `enq_alloc` and its STA.** Allocation happens at dispatch; the PSQ link list is created at STA (PSQ §3.1:114). So at cycle *N+1* after dispatch the entry's free condition is already true.
2. **Every VSQ-only placeholder** (FENCE / aq-load anchor), permanently — by ADR §10 it never allocates an entry.

Walk the mechanism: dispatch allocates VSQ entry 0 (`enq_ptr`=1, `retire_ptr`=0, `dealloc_ptr`=0). Next pass, §4.1 step 2a runs the FREE step, sees entry 0's vacuous free condition, clears `allocated[0]` and advances `dealloc_ptr` to 1. Assert #5 (`dealloc_ptr` never passes `retire_ptr` = 0) fires immediately. **The spec is unsatisfiable as written for the first store of any run.** If the assert is instead treated as the normative rule, then the FREE step can never run at all and no VSQ entry ever frees (`vsq_free` never rises ⇒ dispatch deadlocks at `VSQSize`).

Two further consequences if the vacuity is not closed:
- The freed slot is re-allocatable (§4.1 step 3, "freed-this-cycle entries allocatable next edge"), so the still-in-flight uop's STA then links cflows to a **deallocated VSQ id**, tripping PSQ §3.1:114's own assert ("the VSQ entry is allocated") — and R4's no-aliasing guarantee (the entry "holds its slot and its VSQ-id age key from enqueue to fully-drained") is exactly what fails.
- A placeholder's VSQ entry (with its `rob_idx`, `barrier` and `barrier_processed` state) frees while it is still needed to hold the addr-ready and visibility frontier clauses (ADR §10 companions 2/3) and to gate the retire walk.

VSQ §3.2 #1a's defence — "Ordering note: FREE can only follow RETIRE for the same entry (`canWB` gates drain eligibility, PSQ §3.5)" — is an *argument from the real-store case only*. It is invalid for both vacuous classes: a placeholder has no entry to gate on `canWB`, and a pre-STA uop has no entry either. VSQ §3.6 #4 then asserts the placeholder conclusion ("the free step (§3.2 #1a) completes in the same cycle the retire fires") with **no mechanism** — and it cannot hold, because §3.2 #1a is explicitly "independent of the retire walk" and the PSQ publishes no fact at all for a VSQ id it has no record of (PSQ §1.2:52 lists the facts as "per-VSQ-entry" without saying what is published for an entry with no cflows).

**Suggested fix.** Make the retire a *conjunct*, not an argument:
- VSQ §3.2 #1a: change the free condition to `entry ≤ state_retire_ptr (retired) ∧ PSQ drained fact ∧ ORB-residency empty`, and delete the "Independent of the retire walk" phrase (replace with "a separate step and pointer, gated on the retire pointer").
- Add a per-VSQ-entry **`sta_complete`** bit (see PSQ-02) so that a not-yet-STA'd uop's drained fact is `false`, not vacuous.
- PSQ §1.2/§3.5/§3.8: state explicitly that the per-VSQ-entry facts are published as `false`/`not-drained` for any VSQ id with no PSQ record, and that a placeholder's free is driven by the VSQ's own vacuous-link-list case (i.e. name which structure evaluates it).
- VSQ §3.6 #4: replace the unsupported "same cycle" claim with the gated rule ("a placeholder is at its free condition in the first pass in which it is retired").

---

#### PSQ-02 · **H** · The `visibility` frontier and the `cflow-resident` fact are vacuously satisfied by a not-yet-STA'd store, and the frontier's definition omits the RAW-check-complete conjunct — both contradict ADR §13 R5

**(a) Vacuity — the TLB-miss store is *not* covered, though the same bullet claims it is.**

**File:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.8 : 195, §3.4 : 146, §1.2 : 52
**ADR:** §13 R5 ("an addr-unknown store has **no PSQ entry yet** (allocation is at STA), so it is *outside the PSQ* exactly like an ORB-resident store — one condition covers **the TLB-miss store** and the ORB-evicted store")

> PSQ:195 — "`visibility` = … the frontier never passes a VSQ entry that has **any cflow outside the real PSQ** (ORB-resident, stale, or Nacked — addr-ready or not)."
> PSQ:195 (same bullet) — "the one condition that covers **both the TLB-miss store** and the ORB-evicted store"
> PSQ:146 — "**`cflow-resident`**: true ⟺ **every cflow linked to the VSQ entry** holds a **real PSQ entry**"

**What is wrong.** A TLB-miss store's STA has not completed, so it has **zero** linked cflows. "Any cflow outside the real PSQ" is then false and "every cflow … holds a real PSQ entry" is true — so the published `visibility` frontier **advances past** it and `cflow-resident` reads **true**. That is the precise opposite of the ADR's ruling and of Block §0's own text, which is correct:

- Block §0 I18:75 — "an older store that is **neither (PSQ-resident ∧ its RAW check complete) nor drained** … an addr-unknown store has **no PSQ entry yet** … so one condition covers the TLB-miss store"; and "an ORB-resident (**or not-yet-STA'd**, or stale/Nacked) older store holds the ROB head".
- Block §0 VSQ-id-frontiers row:44 — "`visibility` = the R5 condition — the oldest VSQ entry **not (PSQ-resident ∧ its RAW check complete)** and not drained".

The three enumerated non-resident states in PSQ §3.8 ("ORB-resident, stale, or Nacked") all presuppose an entry exists. Note the stale/Nack case *is* handled (PSQ §3.1:114 allocates the entry and writes the mark), so the hole is specific to the pre-STA / TLB-miss window — which is exactly the case R5 names.

**Impact.** The `visibility` frontier is the RAW registration/release key (RAW §3.1 #1: register while `is_before(visibility_frontier, sq_snap)`, release at `is_not_before`). If it advances past an older store whose address is still unknown, a younger load's RAW registration **releases**, the load completes, its LRQ entry frees at completion, and the older store's RAW check — which fires only when it enters the PSQ (R5) — finds nothing to nuke (RAW §3.3 P0's gate is `allocated[i]`). Result: an undetected store→load ordering violation, with no repair path, since the row-6b park is struck and the load may already have retired. `st_addr_ready` has the same vacuity ("all its cflows PSQ-resident or drained"), which weakens the `C_MA`/`C_ST` wakes.

The **retire** path is accidentally protected: StoreUnit §1.2:45 fires `set_executed` at the `write_addr` effect edge and VectorLSQ at STA-complete, so `executed` implies post-STA. The frontier is not gated by `executed`, so the protection does not extend to it.

**(b) The missing conjunct.**

> PSQ:195 — "`visibility` = **I18's condition, re-scoped by §13 R5** … the frontier never passes a VSQ entry that has any cflow outside the real PSQ"

**What is wrong.** ADR §13 R5 and Block §0 define the condition as **(PSQ-resident ∧ its RAW check complete)** ∨ drained. PSQ §3.8's formula carries only the residency half. PSQ §1.2:52 reinforces the omission by assigning `raw-check-complete` exclusively to "the VSQ retire walk's gate conjuncts". Consequence: the frontier the parent publishes would release a younger load inside the P0–P3 window between PSQ-residency and the nuke — the exact window R5's third conjunct exists to close (VSQ §3.2 #1b:109 states the rationale correctly; PSQ §3.8 does not implement it). RAW §6's own obligation ("a store that is PSQ-resident but whose check is still in P0–P3 does NOT release the entry") therefore cannot be met from the producer side.

**Suggested fix.** Restate PSQ §3.8's `visibility` as: *the oldest VSQ entry that is neither (`sta_complete` ∧ every cflow PSQ-resident ∧ its RAW check complete) nor fully drained, plus the barrier clause* — and add the same `sta_complete` qualifier to §1.2's `cflow-resident` fact and to §3.4's definition. Add `sta_complete` (per VSQ id, set by the `write_addr` path, cleared by `redirect_clean`) to PSQ §2's state so the fact has a storage site. Mirror the qualifier in §3.8's `st_addr_ready` gloss.

---

#### PSQ-03 · **H** · `block_ref` is emitted as a PSQ/ORB **entry**, but its only consumer stores and compares it as a **VSQ id**

**Files:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.3 : 133/135/136, §1.2 : 51, §3.6 : 183 (reader-guard site 6)
**Consumer:** `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §2 : 84, §3.2 cause table : 122/124/126
**ADR:** §4 (`C_SMF`/wake on promote-or-drain), §10 (VSQ-id frontiers, I17), §12 R1

> PSQ:135 — "→ **`data_invalid`** → LoadUnit raises LRQ `C_FF` with `block_ref` = **that entry** (wake on its data)."
> PSQ:136 — "→ **`incomplete`** → LRQ `C_SMF` with `block_ref` = **that entry**, **wake on promote-or-drain**"
> LRQ:84 — "`entries[i].block_ref` … What it waits on — a **VSQ id** (I17): the predicted VSQ entry (`C_MA`), the blocking store (`C_FF`/`C_SMF` …)"

**What is wrong.** Two different key spaces are being joined. The LRQ's wake arithmetic is `is_not_before(drain, block_ref)` / `is_not_before(st_addr_ready, block_ref)` over **VSQ ids** (LRQ §0 I17:24, §3.2:122–126). The PSQ hands over an **entry reference** (`ps_idx`/`orb_idx`). Comparing a PSQ slot index against a VSQ-id prefix pointer is meaningless — the wake would fire on unrelated slots and never on the intended one, so `C_FF`/`C_SMF` waiters would hang or wake spuriously.

This also violates the PSQ spec's own key-space discipline, which it states at length:

> PSQ:33 — "**`sq_phys_idx` is NOT an entry id**: it is the **VSQ id** — the store-side, dispatch-time (pre-STA) key space"

and it breaks the ADR §10/I17 rule that all ordering arithmetic is over VSQ ids. Reader-guard site (6) ("`C_SMF` block_ref", PSQ:183) is written from the entry-id reading, so the guard's sixth site is also mis-keyed: if `block_ref` is a VSQ id, a swap of one entry of that uop does not "vanish" the reference, and the guard needs re-justification.

Secondary mismatch in the same bullet: PSQ §3.3 says `C_FF`'s wake is "on its data" (the entry's `dataValid`), and PSQ §1.2 offers `entry_ctrl(entry_id)` to "LRQ (`C_FF` per-entry wake polls)" — but LRQ §3.2:122 states `C_FF`'s wake as `is_not_before(drain, block_ref) ∨ sq_empty`, i.e. on *drain*, not on data, and polls no `entry_ctrl`. The two ends disagree on both the key and the event.

**Suggested fix.** In PSQ §3.3, set `block_ref` = **the blocking entry's `vsq_id`** for all three outcomes (`cbo_blocked`, `data_invalid`, `incomplete`) and say so explicitly (the PSQ has it: §2's ctrl `vsq_id` field). Reconcile the `C_FF` wake event with LRQ §3.2 (either the LRQ gains a per-entry `entry_ctrl` poll, or the PSQ drops the "wake on its data" gloss). Re-word reader-guard site (6) in terms of a VSQ-id reference plus, if the guard is still wanted, the entry-id set that VSQ id maps to.

---

#### PSQ-04 · **H** · The ADR §13 liveness invariant is asserted but not implied: §3.1's allocation procedure has no eviction branch and §3.6's evict-youngest is permissive, so the ORB can hold the oldest in-flight cflow with no promotion possible ⇒ deadlock

**File:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.1 : 114, §3.6 : 171/174/175, §3.5 : 153, §0 : 21
**ADR:** §5 ("a new issue may replace the youngest PSQ entry into ORB"), §13 liveness invariant ("promote-oldest / evict-youngest keeps the PSQ holding the **oldest** in-flight cflows … **Monotone; no deadlock**")

> PSQ:114 — "For each cflow slot in payload order: **allocate an entry from the free list** (`psLsElem` slots total), link it to `vsq_id` …"
> PSQ:175 — "**Evict-youngest (the replacement half).** A new issue needing a slot **may** replace the youngest PSQ entry into the ORB"
> PSQ:153 — "**Monotone; no deadlock.**"

**What is wrong.** §3.5 and §3.6 both derive the no-deadlock claim from "promote-oldest / evict-youngest keeps the PSQ holding the oldest in-flight cflows". But the mechanism that would keep that invariant true — an age-compared eviction **at allocation time** — is nowhere normative:

- §3.1, the section that *is* the allocation procedure, says only "allocate an entry from the free list". §2 declares **two** free lists (`psq_free_list`, `orb_free_list`) and §3.1 never states which is preferred, never mentions eviction, and gives no branch for "`psq_free_list` empty".
- §3.6:171 supplies the only overflow behaviour: the ORB's second entry kind is "**full post-STA cflows** (data+line, already translated) **that found no real PSQ slot**" — i.e. overflow goes to the ORB, no eviction.
- §3.6:175's eviction is a "**may**", triggered by "a new issue needing a slot", and §3.6:174's promotion is triggered only by "a drain pop … or a swap [being] taken". Neither is mandatory, and no age comparison between the arriving cflow and the PSQ's youngest record is stated.

**Counter-example (parity config, `PSQSize=64`, `ORBSize=8`, `PSQCredits=72`).** STA is out-of-order — a store issues when its operands and translation are ready — and R5 itself relies on an addr-unknown store having no entry while younger stores do.

1. `S1` (VSQ id 1, the oldest, `nsLsElem=2`) takes a TLB miss; its STA is stalled. It holds 2 reserved credits, no entries.
2. Younger scalar stores `S2…S65` dispatch and STA, filling the PSQ to 64 entries. Credits held = 64 + 2 = 66, `free_credits` = 6.
3. `S1`'s translation lands and its STA runs. `psq_free_list` is empty ⇒ per §3.6:171 its 2 cflows go to the **ORB**.
4. `S1` is now ORB-resident ⇒ `cflow-resident` false ⇒ under R1-amended it **cannot retire** ⇒ it **holds the ROB head** (PSQ §3.4:143, VSQ §3.2:113).
5. All 64 PSQ entries are younger than `S1`; the retire walk is in VSQ order and holds at `S1`, so none of them gets `canWB` ⇒ no drain ⇒ **no PSQ slot ever frees** ⇒ no promotion (§3.6:174's only other trigger is a swap, which needs a new issue).
6. The remaining 6 credits admit 6 more scalar stores; their STAs also find the PSQ full and go to the ORB (now 8 = full). `free_credits` = 0 ⇒ no further dispatch ⇒ **no new issue ⇒ no swap**.

Terminal state: the oldest in-flight cflow is ORB-resident, the ORB is full, the PSQ is full of non-retirable younger cflows, credits are zero, and none of the three promotion triggers (drain pop / swap / new issue) can ever fire. **Hard deadlock**, falsifying §3.5:153's and §0:21's "Monotone; no deadlock."

With a **mandatory, age-compared** eviction the same trace makes progress: at step 3 `S1` evicts the 2 youngest PSQ entries into the (empty) ORB and takes their PSQ slots ⇒ `S1` is PSQ-resident ⇒ retires ⇒ drains ⇒ frees slots ⇒ promotes. The credit invariant guarantees the slots exist: `S1`'s own `nsLsElem` reservation is still held, so live entries ≤ `PSQCredits − nsLsElem`, leaving ≥ `psLsElem` places across PSQ+ORB; `f_p + f_o ≥ psLsElem` ⇒ placing `min(psLsElem, f_p)` directly and evicting the rest into the `f_o` free ORB slots always fits. So the fix is exactly one rule, and the invariant becomes provable.

A second, related break: a uop whose cflow set is split PSQ/ORB (some placed, some overflowed) is **not** `cflow-resident`, so if it is the oldest it deadlocks the same way. Mandatory eviction of *younger* entries prevents the split for an older arriver, which is why the rule must be age-compared and not merely "evict when full".

**Suggested fix.** Make the policy normative in §3.1 (the allocation procedure), not descriptive in §3.6:
> For each cflow slot: (i) if `psq_free_list` is non-empty, allocate a PSQ slot; (ii) else if the PSQ's `youngest_psq_record` is **younger** than this cflow's `vsq_id` (age via the VSQ `age_matrix`) and `orb_free_list` is non-empty and the youngest entry is not `canWB`, evict it into the ORB and take its slot; (iii) else allocate from `orb_free_list`. Assert: case (iii) is reached only when the arriving cflow is the youngest in-flight.
Then §3.5/§3.6's invariant paragraph can cite (ii) as the mechanism, and §6's `test_orb.py` obligation ("keeps the oldest in-flight cflow PSQ-resident across an adversarial swap stream") becomes satisfiable — as written it is not, because nothing forces the property.

---

#### PSQ-05 · **H** · The STD-before-STA data-only ORB entry's credit is freed twice: §3.0 declares four exhaustive mutators and "no other site … writes the counter", while §3.2/§3.7 free "its credit" *in addition* to the `nsLsElem − psLsElem` release and *in addition* to the whole-reservation cancel return

**File:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.0 : 110, §3.2 : 120, §3.7 : 187, §2 : 74
**ADR:** §12 R2 (the four mutators), §8 (STD-before-STA — the ADR is silent on this entry's credit)

> PSQ:110 — "The four mutators are all PSQ-side … (1) `reserve_credits(−nsLsElem)`; (2) the STA allocation path's release `+(nsLsElem − psLsElem)`; (3) drain frees `+1` per popped entry; (4) cancel `+` the returned reservation … **No other site reads or writes the counter.**"
> PSQ:120 — "(a) **consumed at STA**: … the data-only entry (**and its credit**) is freed **in that same STA path**"
> PSQ:187 — "including an **ORB data-only** entry, which is freed here **along with its credit** (§3.2's release condition (b), M14)"

**What is wrong.** The data-only entry's credit has **no stated decrement** and **two stated increments**, both of which collide with mutators already in the exhaustive list.

- *STA path.* Mutator (2) returns `nsLsElem − psLsElem`, which by construction is the exact amount needed to leave `psLsElem` credits held for the `psLsElem` live cflow entries. §3.2's "(and its credit)" returns **one more** in the same pass ⇒ held = `psLsElem − 1` for `psLsElem` live entries ⇒ `free_credits` over-reads by 1 per STD-before-STA uop.
- *Cancel path.* §3.7 returns "a not-yet-STA'd uop's whole `nsLsElem` reservation" **and** the data-only entry's credit ⇒ over-return by 1.
- Accumulated over-return inflates `free_credits` above the true `PSQSize + ORBSize − live` value, so the parent's admission test (`credits ≥ nsLsElem ∨ NSQ-slot-free`) admits stores the free lists cannot house ⇒ allocation from an empty `psq_free_list`/`orb_free_list`. The inverse reading (the data-only entry draws on the reservation and its "credit" is not separately returned) makes §3.2/§3.7's wording wrong instead, and leaves the entry's ORB-slot occupancy **outside** the credit invariant — which is what breaks the sizing argument that PSQ-04's fix relies on (`live entries + reservations ≤ PSQCredits` ⇒ ORB occupancy ≤ `ORBSize`).

Either reading is a defect; the spec does not say which holds. Note this text was *added* by the M14 fix (`fixlog_2026-10-05-gateABC-S-store.md` row M14), i.e. it is a regression introduced by the fix wave, and it directly undermines the R2 single-owner census that §6's `test_credit_owner.py` is obliged to assert ("conservation across the four mutators … no double-decrement/double-increment path").

**Suggested fix.** Pick one and state it in §3.0:
- (i) Add a **fifth mutator**: `−1` at the early-STD data-only ORB allocation, and require the admission test to budget for it (or bound early-STD concurrency — see PSQ-07); keep §3.2/§3.7's "+1 on consume/cancel" as its inverse. Then the STA-path release stays `+(nsLsElem − psLsElem)` and the accounting closes; or
- (ii) State that the data-only entry **draws on the uop's existing reservation** and consumes no separate credit, and delete "and its credit" from §3.2 and "along with its credit" from §3.7 (the entry's *slot* frees; the credit was never separately taken).
Also extend §6's `test_credit_owner.py` to run the STD-before-STA path in both directions and assert the counter, not just the slot.

---

### M — incomplete translation / stale text / ambiguous fire-condition / missing interface

---

#### PSQ-06 · **M** · No admission or backpressure rule for the early-STD data-only ORB entry; its occupancy is not bounded by anything in the spec

**File:** PSQ §3.2 : 120, §3.6 : 171, §2 : 75, §8[g-17] : 276 · **ADR:** §8 (STD-before-STA), §2 (ORB sizing) — ADR silent on the bound

§3.2 says the data-only entry is allocated by the early `write_data` form and freed at exactly two events, and [g-17] correctly makes leak-freedom a test obligation. But nothing states what happens when `orb_free_list` is **empty** at an early-STD `write_data`: no NACK, no stall of the STD path, no drop rule. Nor is occupancy bounded: `VStdEntries = 8` (Block §2:159) bounds in-flight **vector STD delivery**, not ORB temp-store residency (a data-only entry outlives its `vstd[]` latch if STA is delayed), and a **scalar** STD-before-STA has no bound at all. Because the entry's credit status is itself contradictory (PSQ-05), the credit invariant cannot be relied on to bound it either. This is implementation-blocking and it interacts with PSQ-04: ORB slots consumed by data-only entries reduce the eviction headroom the liveness fix needs.

**Fix:** state the allocation-time behaviour on ORB-full (stall the STD/VStd call and hold the `vstd[uop]` latch, or NACK and let the StoreUnit retry), and bound concurrent data-only entries by a named Block §2 parameter (or by `VStdEntries` explicitly extended to cover the temp-store residency).

---

#### PSQ-07 · **M** · `reader_guard` is declared as state and its nine sites enumerated, but the guard has no set/clear rule, no reporting interface and no defined stall semantics; two of the nine sites name readers that do not exist in their owning specs

**File:** PSQ §2 : 66, §3.6 : 183, §6 : 240 · **ADR:** §5 (reader-guard)

> PSQ:183 — "**Reader-guard:** a swap stalls while any reader is mid-flight on the target entry — the **nine-site vanished-entry impact surface**: (1) forward query, (2–5) RAW P0/P1/P2/P3, (6) `C_SMF` block_ref, (7) frontier advance, (8) drain comparator, (9) LFST walk."

- `reader_guard` appears exactly once as state (§2) and once as a rule (§3.6). Nothing says its shape (per-entry bits? a count? a mask of the nine sites?), who sets it, who clears it, when it is sampled, or what "a swap stalls" means operationally (does the swap defer to a later pass, or does the whole `@update_once` block? §4's step (8) says only "reader-guard checked first").
- **Site (8) "drain comparator" does not exist.** `comparator` occurs once in the file — in this list. §3.5's drain engine has a `drain_cursor` and an eligibility predicate, no comparator.
- **Site (9) "LFST walk" does not read PSQ/ORB entries.** StoreSetCL §2 keys `state_lfst[64]` and `state_storeList` on the **VSQ id** (`sq_idx`/`vsq_id`, per-uop, ADR 0043 §9), never on a `ps_idx`/`orb_idx`; its only "walk" is the §3.4 squash `storeList` CAM compare on `vsq_id`. PSQ §5:228 itself puts StoreSet out of scope. So no LFST reader can be mid-flight on a swap target.
- Sites (2–5) are also questionable: RAW's P0–P3 pipeline **latches the store's payload by value** (`rob_idx, vsq_id, sq_alloc, paddr(line), byte_present, whole_line, tlb_miss` — RAW §1.1:40), so a swap of the source entry does not invalidate an in-flight check unless `sq_alloc` is an entry id that is later re-read (RAW never says it is).

**Fix:** either define the guard (per-entry `reader_busy` bits, set by the `forward_query`/`store_addr_writeback`/frontier-walk paths, cleared at the reader's registered outcome, sampled combinationally before a swap, with "stall" = defer the swap to the next pass) and delete or re-ground sites (8) and (9), or narrow the list to the readers that actually hold an entry reference. This is the ADR's list, so if sites (8)/(9) are kept they need a named mechanism in the owning spec.

---

#### PSQ-08 · **M** · The cflow link head has no owner: ADR §3 and PSQ §2 (twice) say the VSQ entry holds it, PSQ §2 also lists the link lists as PSQ state, and the VSQ §2 state table declares no such field

**File:** PSQ §0 : 17, §2 : 66, §2 : 93, §3.1 : 114; VSQ §2 : 73–85 (whole table) · **ADR:** §3 ("Entries of one VSQ are linked; **the VSQ entry holds the link head**")

> PSQ:66 — "`state_psq[tid] = { … per-VSQ-entry link lists (VSQ-id-keyed; **each VSQ entry's head is held by the VSQ, §3.6**) … }`"
> PSQ:93 — "`vsq_id` / `link_next` … the link-list next (**the VSQ entry holds the head**)."

One sentence declares the lists PSQ state and the head VSQ state; the "§3.6" citation points at the ORB section, which says nothing about link heads. VSQ §2's field table has `allocated/rob_idx/uop_idx/nsLsElem/barrier/barrier_processed/executed/fault` plus the three pointers and `recovery_step` — **no link-head field** — yet StoreUnit §2/§3.5 relies on the map being "reachable via the **VSQ link head**" for the element→cflow routing, and PSQ §3.5's drain cursor "walks VSQ ids in order, then each entry's link list", and §3.1 links each new entry "to `vsq_id`" without saying who is updated. Implementation-blocking: an implementer cannot tell whether the head lives in the VSQ (needing a VSQ write port from the PSQ's allocation path, which no interface row carries) or in a PSQ-side VSQ-id-keyed table.

**Fix:** pick one. Cheapest and most consistent with §2's "per-VSQ-entry link lists (VSQ-id-keyed)" is a PSQ-side head table indexed by VSQ id — then delete "the VSQ entry holds the head" from §0/§2:93, re-point §2:66's citation, and re-word StoreUnit's "reachable via the VSQ link head" (route). If the ADR's VSQ-side form is kept, the VSQ §2 table needs the field and §1.2 needs a write row from the PSQ allocation path.

---

#### PSQ-09 · **M** · The ORB entry's field set is never specified and the ORB's age-ordered linked list is missing from §2's state; "oldest **eligible**" is undefined

**File:** PSQ §2 : 66/75, §3.6 : 171/174 · **ADR:** §5 ("free-list + **linked-list** managed per-thread **with age order**; entries lacking address or data prefer to stay; the **oldest-best** entry promotes")

§2 declares `{ orb[j] for j ∈ [0, ORBSize) }` and `orb_free_list` — the free pool — but **no age-ordered occupancy list**, and no field table for `orb[j]` (the PSQ side gets full `data[i]`/`ctrl[i]` tables). §3.6 needs at minimum: a kind bit (data-only vs post-STA cflow), `vsq_id`, `addrValid`/`dataValid`, the `no_valid_translation` mark (§3.9 requires ORB entries to carry marks and drive re-translation), the `bank_map`/`paddr`/`data` payload, and an age-order next pointer. Without the age list, "promote-oldest" (§3.6:174) has no data structure. Separately, `eligible` is used once (line 174) and never defined, and it must be reconciled with the ADR's "entries lacking address or data **prefer to stay**": does a data-lacking entry get skipped by promote-oldest (then a younger eligible one promotes ahead of it, which is fine) or block promotion (then it can stall the head — see the liveness discussion in PSQ-04)?

**Fix:** add an `orb[j]` field table to §2, add `orb_age_list` (per-thread, age-ordered, with the head = the promotion candidate), and define `eligible` = `¬data-only ∧ (addrValid ∨ has no address to wait for) ∧ ¬no_valid_translation` — or whatever the intended rule is — plus an explicit statement of whether an ineligible older entry blocks a younger one's promotion.

---

#### PSQ-10 · **M** · ADR §10 companion 2 (the **addr-ready** frontier holds at `barrier ∧ ¬processed`) is absent from PSQ §3.8, whose `st_addr_ready` gloss actively excludes placeholders; VSQ §3.6 #2 cites PSQ §3.8 for it

**Files:** VSQ §3.6 #2 : 150; PSQ §3.8 : 193/195 · **ADR:** §10 (six companions), Block §6.5/§0

> VSQ:150 — "2. The addr-ready frontier holds at `barrier ∧ ¬processed` (a VSQ flag consult, **PSQ §3.8**)."
> PSQ:193 — "`st_addr_ready` = the oldest VSQ entry (**with store bytes**) not yet fully address-visible (all its cflows PSQ-resident or drained);"

PSQ §3.8 attaches a barrier clause **only** to `visibility` (line 195), and its `st_addr_ready` definition carries a "(with store bytes)" filter that a FENCE/aq-anchor placeholder does not satisfy — so read literally the addr-ready frontier **passes** a barrier, the opposite of companion 2. The only available reconciliation is §3.8's own closing sentence ("the addr-ready condition is **subsumed** by the visibility condition"), which requires the reader to chain two statements and which ADR §10 does not license (the ADR lists companions 2 and 3 as separate clauses; §13 R5 subsumes addr-ready only *for its consumers*). Impact if implemented literally: `C_MA`'s wake `is_not_before(st_addr_ready, block_ref)` (LRQ §3.2:124) releases a load past an unprocessed FENCE.

**Fix:** add the barrier clause to PSQ §3.8's `st_addr_ready` bullet and drop or qualify "(with store bytes)" ("…not yet fully address-visible, **or a barrier entry with `barrier_processed` clear**"). Note Block §0:44 carries the same "(with store bytes)" gloss → route.

---

#### PSQ-11 · **M** · PSQ §5's "no separate promote port … both release events surface through the `visibility`/`drain` frontier facts" is contradicted by the consumer's wake formula, which names a `promoted(block_ref)` predicate no publication row carries

**File:** PSQ §5 : 224, §3.6 : 178–181 · **Consumer:** LRQ §3.2 : 126

> PSQ:224 — "**No separate promote port** (M7): … both release events surface through the `visibility`/`drain` frontier facts the parent publishes (§3.6/§3.8), and the woken load re-queries `forward_query` unchanged."
> LRQ:126 — "`C_SMF` … **`is_not_before(drain, block_ref) ∨ promoted(block_ref)`**"

`promoted(·)` is not one of the three published frontiers and is not defined anywhere in the set as a publishable quantity. If the intent is `promoted(x) ≡ is_not_before(visibility, x)`, then the LRQ should say so and PSQ §5's claim holds; as written the two files disagree about whether a fourth surface exists. This is the M7 fix's own subject matter (fixlog row M7 records "no separate promote port" as the applied change), so the residue is on the consumer side but the claim being falsified is in my file.

**Fix:** in PSQ §3.6/§5 state the equivalence explicitly ("the promote half of the wake **is** `is_not_before(visibility, block_ref)`; there is no `promoted()` predicate") and route the LRQ wording change.

---

#### PSQ-12 · **M** · `is_placeholder_anchor` arrives in the `enq_alloc` payload but is never defined, never stored, and never distinguished from `barrier`

**File:** VSQ §1.1 : 37, §3.1 #2 : 96, §2 : 73–85 · **ADR:** §10 (FENCE and aq-load anchors; rl-stores/aq-AMOs keep real entries)

> VSQ:37 — "`(tid, reqs: [(rob_idx, uop_idx, nsLsElem, barrier, is_placeholder_anchor)] ≤ StoreInsertPorts)`"
> VSQ:96 — "**Carve:** per request in payload order: one virtual entry at `state_enq_ptr` (write `allocated/rob_idx/uop_idx/nsLsElem/barrier`)"

The carve list omits `is_placeholder_anchor`, and §2's table has no field for it. Yet three normative rules depend on distinguishing an **aq-load anchor** (shares the load's `rob_idx`, VSQ §2:76; `nonSpecInstReady` routing) from a **FENCE** and from a **real rl-store/aq-AMO** (which takes a PSQ entry and a credit): the `nsLsElem = 0` assert (§3.1 #3), the `rob_idx`-sharing rule, and the "scalar-only" companion. As written an implementer cannot tell whether `barrier` covers both, whether the anchor flag is dropped on the floor, or how a placeholder-anchor differs from a real aq-AMO store uop in the same payload.

**Fix:** either fold the flag into `barrier` (and say the anchor's identity is carried by `rob_idx` sharing plus `nsLsElem = 0`), or add `entries[i].is_anchor` to §2 and to the carve list with its three consequences named.

---

#### PSQ-13 · **M** · The ORB's sizing rationale ("dispatch→STA window only, constant, independent of `PSQSize`") is inconsistent with the ORB's post-STA overflow role, so [g-2]'s value cannot be derived

**File:** PSQ §2 : 75, §3.6 : 171, §8[g-2] : 267 · **ADR:** §2 vs §5 (an ADR-internal tension reproduced without reconciliation)

> PSQ:75 — "ORB sizing is a **dispatch→STA-window constant, independent of `PSQSize`** (ADR 0043 §2; value TBD [g-2])."
> PSQ:171 — "Two entry kinds: **data-only** (early STD temp-store …) and **full post-STA cflows** (data+line, already translated) **that found no real PSQ slot**."

The second kind is a *post*-STA overflow function whose occupancy is driven by PSQ pressure and by out-of-order STA, not by the dispatch→STA window. It is also the role that PSQ-04's liveness fix makes load-bearing (the ORB is the eviction sink). A value derived from the stated rationale would be sized for the wrong consumer. Neither file states the sizing constraint that the overflow + eviction role implies (e.g. `ORBSize ≥ MaxFlowNum` so one maximal uop's cflow set can be evicted/placed at once — which PSQ-04's arithmetic needs: `f_p + f_o ≥ psLsElem` with `psLsElem` up to `MaxFlowNum`).

**Fix:** record both roles in §2/[g-2] and add the derived constraint `ORBSize ≥ MaxFlowNum` (or whatever the eviction argument requires) so the TBD value has a floor; route the same to Block §2:155.

---

#### PSQ-14 · **M** · ADR §8's vstart three-case (3) — interrupt mid-R1-drain ⇒ drain-then-interrupt — is absent from both files

**File:** VSQ §3.3 : 131 (case (1) only), §3.2 #3/#4 (R2/R3 = case (2)) · **ADR:** §8 ("(3) interrupt mid-R1-drain: drain-then-interrupt (the interrupt waits for the head's full drain + commit — R2's shape, latency invisible, no interrupt-resume bookkeeping)")

> VSQ:131 — "Squash is uop-granular on both queues (the vstart three-case: **redirect/RAW-nuke ⇒ `vstart = 0`** at re-execution by invariant — Block §0)."

`interrupt` appears in **neither** file (grep-verified). The three-case enumeration is invoked by name but only case (1) is stated, and case (3) is the one whose wait condition R4 changed: "the head's full drain" is now the head uop's **FREE/DEALLOC** event (`state_dealloc_ptr` advance), not its retire. No section says that an interrupt at the ROB head waits for the head uop's FREE, nor which structure holds the interrupt until then. Given that R1's head-early drain is the mechanism that makes an interrupt land mid-drain, this is a live case, not a theoretical one.

**Fix:** add to VSQ §3.2 (or §3.3) a fourth numbered item: "**Interrupt at the head (ADR §8 vstart case 3):** the interrupt is held until the head instruction's uops reach their FREE/DEALLOC event (§3.2 #1a) and commit — drain-then-interrupt, R2's shape; no interrupt-resume bookkeeping, `vstart` unchanged." Route the ROB/Commit-side half.

---

#### PSQ-15 · **M** · `is_atomic` is used normatively (C-3's single-write discipline and the double-write assert's exception) but is neither in the `write_addr` payload nor in the ctrl state, so the assert is unevaluable

**File:** PSQ §0 : 24, §3.2 : 120, §1.1 : 40, §2 : 88–101 · **ADR:** §10 C-3, and the checklist item on §3.2's double-write hard assert

> PSQ:120 — "**AMO single-write (C-3):** STD accept for an `is_atomic` slot writes NO slot … Asserts: `allocated`; the once-per-entry discipline (any second `write_data` **outside the SC/AMO resolution forms** is a hard error …)"

The `write_addr` payload is `(tid, vsq_id, nsLsElem, slots: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, **is_sc**)])` — it carries `is_sc` but not `is_atomic`; the ctrl table has `is_sc`/`sc_state` but no atomic marker. The PSQ therefore cannot distinguish an AMO's single RMW write from an ordinary STD write, and cannot evaluate "outside the SC/**AMO** resolution forms". The double-write hard assert (which the checklist requires the PSQ side to state — it does state it) is unenforceable for the AMO half. ADR §10 C-2 keeps `amo_rec` in the StoreUnit, so the PSQ need not model the RMW; but it does need a one-bit marker to make its own assert well-formed.

**Fix:** add `is_atomic` to the `write_addr` slot payload and to PSQ §2's ctrl table (set at allocation, never cleared except by pop/cancel), and re-word the assert as "a second `write_data` to an entry that is neither `is_sc` (resolution form) nor `is_atomic` (its one RMW write) is a hard error". Route the payload addition to StoreUnit §1.2 and parent W4.

---

#### PSQ-16 · **M** · The cancel mutator's **amount** is unobtainable from the stated interface, and the three specs attribute the arithmetic to each other in a circle

**Files:** PSQ §3.7 : 187, §3.0 : 110; VSQ §3.3 step 3 : 128; parent §3.2 row 3 : 110 · **ADR:** §12 R2 ("the cancel increment rides the parent's existing PSQ squash-fan-out row")

> PSQ:187 — "a not-yet-STA'd uop's whole `nsLsElem` reservation returns **via the VSQ's cancel arithmetic, VSQ §3.3**"
> VSQ:128 — "a not-yet-STA'd uop's whole `nsLsElem` reservation returns; **the credit increment is the PSQ's own**, PSQ §3.0/§3.7"

The parent's row 3 agrees with the VSQ ("**returns the credits on the PSQ's `free_credits`** (a not-yet-STA'd uop's whole `nsLsElem` reservation, plus +1 per freed entry … the parent fires no credit arithmetic of its own"). So all three say the PSQ applies the increment — but the PSQ **cannot compute it**: `redirect_clean(tid, boundary_vsq_id)` carries only the boundary; the PSQ does not store reservations (they live in VSQ `entries[i].nsLsElem`, VSQ §2:78); and for a not-yet-STA'd uop there is no PSQ entry to derive anything from. `+1 per freed entry` is computable; the reservation return is not. A wrong amount drifts the single admission counter in either direction (too low ⇒ dispatch deadlock; too high ⇒ free-list underflow).

**Fix:** widen the `redirect_clean` payload to `(tid, boundary_vsq_id, reqs: [(vsq_id, nsLsElem_return)])` supplied by the VSQ's cancel walk (it has the field), or add a PSQ-side per-VSQ-id reservation table written at `reserve_credits` and cleared at STA/cancel. Then delete the circular attributions and name one producer of the amount. Route the parent W13 row-3 wording.

---

#### PSQ-17 · **M** · No exactly-once-per-entry guard on the RAW-check fire: an entry evicted after a straight-to-PSQ STA and later re-promoted fires a second check, and nothing says whether `raw-check-complete` is sticky or re-armed

**File:** PSQ §3.6 : 176/181, §3.4 : 147; VSQ §1.2 : 51, §3.2 #1b : 109 · **ADR:** §13 R5 ("the store's RAW check fires when the store enters the PSQ — STA s1 for straight-to-PSQ; PSQ promotion for ORB-routed")

> PSQ:181 — "**A cflow's RAW query fires at PSQ promotion (= visibility)** — for straight-to-PSQ entries this coincides with STA."
> PSQ:147 — "`raw-check-complete`: true ⟺ … **every one of its cflow slots has been presented to RAW** … and the RAW pipeline's P0→P3 window has elapsed"

ADR §5 permits **full bidirectional swap including addr-ready evictions**, so the sequence STA(→PSQ, check fires) → evict-to-ORB → re-promote(check fires again) is legal and unremarkable. Neither file states a once-per-entry guard, and neither says what happens to the `raw-check-complete` fact on eviction: if it stays true, the VSQ retire gate's third conjunct is satisfied by a stale check while a new one is in flight; if it re-arms to false, a uop that has **already retired** (`canWB` set, squash-immune by I4) can have its fact flip back — and no rule says what the walk or the drain does then. Also unstated: whether the *eviction* of an entry whose check is in P0–P3 is what the reader-guard is meant to block (PSQ-07), which would make the two rules interdependent.

**Fix:** add to §3.6 a per-entry `raw_fired` bit (set at the STA-s1 or promotion fire, cleared only by pop/cancel) making the fire exactly-once, and state that `raw-check-complete` is **sticky** once reached (so a later eviction cannot un-satisfy a retire gate that already fired). If instead re-firing on re-promotion is intended, say so and define the fact's re-arm rule plus the interaction with an already-set `canWB`.

---

#### PSQ-18 · **M** · No parent W-row carries PSQ `write_data`; PSQ §1.1 cites "(W2/W4)", but parent W2 is the inbound issue-router row and W4 lists only `write_addr` — and the PSQ header's own W-row list omits W2

**File:** PSQ header : 4, §1.1 : 41 · **Parent:** §1.2 W2 : 52, W4 : 55 · **Also:** StoreUnit §1.2 : 71 repeats "(W2/W4)"

> PSQ:41 — "| `write_data` | StoreUnit STD / VStd (**W2/W4**) | …"
> PSQ:4 — "**Wiring parent:** … §1.2 rows **W1/W3/W4/W10/W11/W13/W16/W17**"

Parent W2 is "Issue router → LoadUnit / VectorLSQ / StoreUnit" carrying `execute_load`, `execute_vec_load`, `execute_store_addr`, `execute_vec_store`, `execute_store_data` — all *inbound to* the StoreUnit, none outbound to the PSQ. Parent W4 is "StoreUnit STA s1 / Vector-STA → RAW / PSQ / StoreSetCL" and enumerates RAW `store_addr_writeback`, PSQ `write_addr` + free-list allocation + credit release, "ORB/PSQ free-list calls", and StoreSet `updateLFST` — **no `write_data`**. So the STD data path (scalar STD accept, the VStd per-cflow routing loop, the AMO RMW write, the SC resolution write, and the early STD-before-STA form) has no wiring row, and the PSQ's own header row list is inconsistent with its §1.1 citation.

**Fix:** add a parent W-row (or extend W4) for "StoreUnit STD/VStd → PSQ `write_data` (per-cflow byte routing; the early `(vsq_id, vs_value)` form; the AMO RMW write; the SC resolution write)", and fix the PSQ header's row list to include it. Route to the parent spec; StoreUnit §1.2:71 needs the same correction.

---

#### PSQ-19 · **M** · PSQ §3.1's characterisation of the RAW-side bound is stale and cites the wrong line

**File:** PSQ §3.1 : 116 · **RAW:** §1.1 : 40 (not :37)

> PSQ:116 — "The RAW-side twin (**`RAW:37`'s `store_addr_writeback` ≤ `storeAddrPorts`**) is **the RAW spec's bound to fix**, not this file's."

RAW §1.1 line **40** already reads: "`store_addr_writeback` … `≤ MaxFlowNum per call, one slot per cflow — a maximal vector store uop delivers its whole cflow set in one call (scalar carries ≤ storeAddrPorts; **H10/C1-9 aligned**)`". The bound the PSQ tells the reader is unfixed is fixed, and RAW:37 is the `register` row, not `store_addr_writeback`. This is stale-but-normative-looking text that sends an implementer to change a spec that is already correct (and would re-break the H10/C1-9 alignment if acted on).

**Fix:** delete the sentence or re-word to "the RAW-side twin already carries the matching `≤ MaxFlowNum per call` bound (RAW §1.1 `store_addr_writeback`)". Prefer section-name citations over line numbers throughout — `LoadUnit:79` in §3.5:158 happens still to resolve, but line-number citations rot silently.

---

### L — clarity / self-containment / hygiene

---

#### PSQ-20 · **L** · `allValid` is used normatively in both files but is defined in neither

PSQ §3.4:143 ("the head drain can never pass an un-`allValid` slot"), §3.5:155 (drain eligibility `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)`), §6:235; VSQ §3.2:115, §6:197. PSQ §2's ctrl table declares `addrValid` and `dataValid` separately and never defines `allValid`. Presumably `addrValid ∧ dataValid`, but the drain eligibility predicate is normative and should not rest on an undefined v1/XS term. **Fix:** add "`allValid := addrValid ∧ dataValid`" to PSQ §2 and cite it from §3.5.

#### PSQ-21 · **L** · VSQ §0 carries two near-duplicate "R1 AMENDED" bullets with divergent cross-references, one of which is dangling

VSQ:16 and VSQ:18 state the same amendment twice. Line 16 cites "(**§2's `check_complete` row**; PSQ §3.4/§3.6 publish them)"; §2's table has **no** `check_complete` row, and its `executed` row explicitly says the other two conjuncts "are **not fields here** (§1.2/§3.2 #1b)". Line 18 cites "(§1.2's residency/`check_complete` rows)", which is correct. Duplicate normative bullets with a wrong pointer invite an implementer to add a VSQ field the spec forbids. **Fix:** merge into one bullet and keep the §1.2 citation.

#### PSQ-22 · **L** · The intra-uop guard is stated with two different predicates in the same file, unreconciled

PSQ §0:18 gives ADR §4's form — "cflow-vs-cflow matching (forward CAM, RAW violation query, RAW registration eligibility) requires line match ∧ bitmap overlap ∧ **different VSQ uop**" — while §3.3:129 gives the operative forward-CAM form — "an entry whose `vsq_id` equals `Q.pair_vsq_ref` (the AMO/SC LQ half's own SQ half) never matches". These differ in extension: §0's form is a same-*uop* test with no query-side identity, §3.3's is a same-*instruction* test keyed on a field that "is present only for AMO/SC LQ halves" (§1.1:42). ADR §12 R1 does call `pair_vsq_ref` "the general same-instruction rule", so §3.3 is defensible — but the reader cannot tell whether a same-uop *store* cflow pair is excluded by the guard or handled only by "no merge" (§3.3:136 asserts "I16's same-uop pair never matches as one", which is a third phrasing). **Fix:** one paragraph in §3.3 stating that §0's "different VSQ uop" clause operationalises on the forward path as the `pair_vsq_ref` exclusion, and that same-uop cflow pairs are handled by the no-merge/partial-cover rule, not by the guard.

#### PSQ-23 · **L** · The VSQ's framing sentence and §0's R1 bullet state the retire gate as "EXECUTED … at the ROB head" with no amendment marker

VSQ:11 — "in v2, **safe means its uop is EXECUTED (fault-resolved) at the ROB head** (R1, ADR 0043 §8)"; VSQ:15 — "each EXECUTED (fault-resolved) uop's VSQ entry **retires**". Both are correct pre-amendment and both are followed by the amendment, but neither carries a "(as amended by §13 R5)" marker of the kind PSQ §0:20 does. Per the review ground rules this is the "reader cannot tell what is normative" case, not a struck-text case. **Fix:** append "(strengthened for stores by ADR 0043 §13 R5 — see the next bullet)" to both.

#### PSQ-24 · **L** · PSQ §0 records the deletion of the born-`vec_inactive` convention but not the Q-2(b) marker-bundle rule that ADR §2 and its Consequences retire alongside it

PSQ:16 — "**Masked-off/skipped flows allocate nothing** (no entry, no credit beyond the released over-reservation; the born-`vec_inactive` convention is deleted)." ADR §2 says "**the Q-2(b) marker-bundle rule retires**" in the same breath, and Block §0 I1:90 records both ("the Q-2(b) marker-bundle rule **and** the born-`vec_inactive` PSQ convention are superseded"). A reader of the PSQ spec alone would not know the marker-bundle rule is dead. **Fix:** add "…; the Q-2(b) marker-bundle rule is superseded with it (Block §0 I1)".

#### PSQ-25 · **L** · VSQ §3.1 #1's admission conjunction applies the `∨ NSQ-slot-free` disjunct to every request, though ADR §6 rules the NSQ vector-only

VSQ:95 — "`(PSQ credits ≥ nsLsElem ∨ NSQ-slot-free)` per vector store req (**scalar needs 1 credit**; a pure placeholder needs none)". The parenthetical does not exclude scalars from the disjunct, and ADR §6 says "scalar stores stall their separate scalar IQ instead" (the parent's §3.1 #2/§3.6 and its `test_nsq_park_promote.py` obligation "scalar store never parks" scope it correctly). Harmless in practice because the VSQ's check is a defensive re-check of a stricter parent test, but as written it would accept a scalar admitted on an NSQ slot. **Fix:** "…per **vector** store req (a scalar req's term is `credits ≥ 1` alone — the NSQ is vector-only, ADR 0043 §6)".

#### PSQ-26 · **L** · The liveness "starter" argument's parenthetical is wrong as written

PSQ:21 (and ADR §13) — "The starter is guaranteed because the PSQ fills before the ORB overflows (**credits admit up to `PSQSize` before any park** — §3.0)". Credits are `PSQSize + ORBSize` (PSQ §2:74), so admission does **not** stop at `PSQSize`; §3.0 contains no such statement. The real guarantee is PSQ-first allocation (an entry reaches the ORB only when `psq_free_list` is empty) — which is precisely the rule PSQ-04 shows is missing from §3.1. **Fix:** re-word to "…because an entry is placed in the ORB only when the PSQ's free list is empty (§3.1's allocation preference), so the PSQ is full before the ORB is used", and land it together with PSQ-04's fix.

#### PSQ-27 · **L** · The drain pop rule does not tie "the final resp" to the UnalignQueue high side, though §2 declares `uq_pending` for exactly that

PSQ §3.5:165 — "On the final resp of an entry (or immediately for no-op pops): pop the cursor past it, clear the ctrl entry, **free its credit**"; §3.5:159 sequences the UQ high side after the low side's resp; §2:100 declares `uq_pending` = "the UnalignQueue high side still owed". Nothing says an entry with `uq_pending` set is **not** popped (and its credit not freed) at the low side's response, and the drain eligibility predicate (§3.5:155) does not mention `uq_pending`. **Fix:** add "∧ ¬uq_pending" to the pop condition, or state that for a cross-line entry the "final resp" is the `is_frag1=1` response.

#### PSQ-28 · **L** · Two imprecise cross-references

- PSQ §3.2:120 — "**SC two-write discipline (the producer side is StoreUnit §2)**". StoreUnit §2 is *Internal State*; the producer rule is StoreUnit §3.3 #4 and §3.4 #1a. (`sc_rec` does live in StoreUnit §2, so the citation is arguable but misleading.)
- PSQ §2:66 — the link-head clause cites "**§3.6**", which is the ORB section (see PSQ-08).

#### PSQ-29 · **L** · `entry_ctrl(entry_id)` returns a `drained` field that PSQ §2's ctrl table does not declare

PSQ §1.2:53 — "Read of `(addrValid, dataValid, canWB, sc_state, **drained**)`". §2's ctrl table declares `allocated`, `vsq_id`/`link_next`, `addrValid`, `no_valid_translation`, `dataValid`, `has_exception`, `is_sc`/`sc_state`, `canWB`, `in_flight`/`uq_pending` — no `drained`. Presumably `¬allocated` or "popped", but it is the field the LRQ's `C_FF` poll is said to use. **Fix:** define it (or replace it with `allocated`/`¬in_flight`).

#### PSQ-30 · **L** · The drain cursor's initialization, VSQ-id enumeration source and post-redirect re-start rule are unstated

PSQ §2:66 declares `drain_cursor (VSQ-id + link position)` and §3.5:151 says it "walks VSQ ids in order, then each entry's link list", but nothing says where it starts, what supplies the ordered VSQ-id sequence (the VSQ's `state_retire_ptr`? an age-ordered scan of occupied entries? the age matrix?), or how it re-bases after `redirect_clean` (§3.7 mentions only "frontier re-base … the min-rule"). With `K = DcacheWritePorts = 1` at parity this is a small hole, but at higher tiers K beats per VSQ entry are in flight and the cursor's shape matters. **Fix:** one sentence naming the enumeration source and the re-base rule.

#### PSQ-31 · **L** · Two producers are named for the one published `drain` frontier, unreconciled

VSQ §2:84 — "`state_dealloc_ptr` … Feeds `vsq_free` and **the drain frontier's VSQ-side input**"; PSQ §3.8:194 — "`drain` = the oldest VSQ entry not fully drained (link list empty ∧ ORB-empty)", derived from the PSQ's per-VSQ-entry facts. If the dealloc pointer *is* the oldest not-yet-freed entry, the two are the same pointer and "VSQ-side input" is redundant; if they are different inputs the parent needs a combination rule, which no file gives. **Fix:** state that `drain` **is** `state_dealloc_ptr` (published via the parent) and that the PSQ's drained fact is its per-entry input, or name the combination rule.

#### PSQ-32 · **L** · VSQ §2's `executed` row names two writers while asserting "single writer"

VSQ:80 — "Written by (single writer): **`set_executed` (§1.1)** … ; **a placeholder's = `set_barrier_processed`**", and VSQ §2's Mutation discipline:89 / §3.5:143 repeat "single-writer". The intended reading is clearly "one writer per entry kind" (a store's is `set_executed`, a placeholder's is `set_barrier_processed`), and §1.1:41 says a placeholder's bit is set "through `set_barrier_processed`, **not** through this port" — but §2's row as written declares two writers of one field. **Fix:** "…single writer **per entry kind**: `set_executed` for a store uop; `set_barrier_processed` for a placeholder (which has no separate `executed` bit — the walk reads `barrier_processed`, §3.2 #1b conjunct 1)."

#### PSQ-33 · **L** · The unexplained finding-ID vocabulary makes both files non-self-contained

Both files are dense with IDs whose only source is the Gate-2 audit and the two review documents: `H1/H5/H6/H7/H10/H13`, `M2/M4/M6/M7/M8/M12/M13/M14/M18/M21`, `C1-3/4/7/8/9/10a/10b/11/12`, `A-4/A-6/A-12/A-20/A-21`, `B-1…B-14`, `C-1…C-12`, `D-1`, `F-7/F-32/F-59…F-62`, `G-1/G-2/G-5/G-6`, `HD-1…HD-5`, `SG-1…SG-8`, `I1…I19`, `Q-1…Q-10/Q15/Q16/Q21/Q26/Q27/Q30/Q31/Q38/Q39/Q40`, `P7`, `V2-F1…F4`, `E2/E3/E4a`, `W1…W18`, `[g-2]…[g-17]`. Neither file has a legend, and Block §0 defines only a subset (the I-series and a few terms). Some are load-bearing for a normative rule — e.g. PSQ §3.5:155's drain eligibility is glossed as "(**H1's two-level split**, minus the deleted classes)", and VSQ §1.1:38's `retire_pos = −1` hard error is justified only by "(**P7**)". An implementer building from the spec set alone cannot resolve them. **Fix:** a one-line legend in Block §0 (or a `docs/reviews/ID-legend.md`) mapping each ID family to its source document, cited from both files' headers.

#### PSQ-34 · **L** · VSQ §3.2's list structure obscures which text is a numbered rule

The section runs "**1a.**", "**1b.**", then two unnumbered but explicitly normative paragraphs ("**The amendment's two consequences (ADR 0043 §13 R5; both normative).**", "**Placeholder carve-out:**"), then "2.", "3.", "4.", "5.". The markdown ordered list is broken by 1a/1b, so items 2–5 renumber from 1 in most renderers, and the two normative paragraphs sit outside the numbering while carrying normative force. **Fix:** promote the two paragraphs to numbered items (1c, 1d) or to explicit `> **Normative:**` callouts.

---

## 3. Self-containment & clarity assessment

**Could an implementer build the PSQ/ORB and the VSQ from these two specs alone?** For the *shape*, largely yes — the two files are unusually explicit about what is struck, what supersedes what, and which structure owns which fact; the R2 single-owner rule, the R4 two-event split, the R1-amended three-conjunct gate, the §11 stale/Nack unification and the §7 single-address model are all stated in operational form with matching test obligations. For the *mechanism*, no — four things block a build:

1. **The ORB is described, not specified.** §3.6 gives the ADR's policy prose almost verbatim but no data structures (§2 declares no ORB age list and no ORB entry field table), no eligibility definition, no allocation preference between the two free lists, no eviction trigger or age comparison, and a reader-guard with no set/clear semantics (PSQ-04/07/09). The ORB is where the R1 amendment, R4 and the liveness invariant all interlock, and it is the least-specified part of either file.
2. **The composition of the three interlocking rulings does not make progress as written.** The R4 FREE step fires before RETIRE (PSQ-01); the visibility frontier that R5 makes the sole correctness carrier is vacuous for a pre-STA store and missing a conjunct (PSQ-02); and the promote-oldest/evict-youngest policy that the liveness invariant depends on is permissive rather than mandatory, which admits a concrete deadlock (PSQ-04). Each of these is a *one-rule* fix, but all three are needed before the composed mechanism is provably live.
3. **Two key spaces are joined without a rule.** `block_ref` is emitted as an entry and consumed as a VSQ id (PSQ-03); the link head is claimed by both structures and declared by neither (PSQ-08). Both are the kind of mismatch that produces silently wrong behaviour rather than an error.
4. **Credit accounting is asserted exact but is not.** §3.0's "no other site reads or writes the counter" is falsified by §3.2/§3.7's data-only-entry credit (PSQ-05), and the cancel increment has no obtainable amount (PSQ-16). The spec's own `test_credit_owner.py` obligation ("no double-decrement/double-increment path") would fail against the text as written.

**Clarity positives worth keeping:** the supersession notes cite the correct ADR sections in every instance I checked (§7 for `paddr2`, §2 for `vec_inactive`, §10 for `barrier`, §12 R4 for the pre-R4 free rule); the struck text is genuinely struck rather than left ambiguous; the `[g-*]` open-item lists are honest and specific, and several of them ([g-5], [g-16], [g-V4-adjacent], [g-R5-facts], [g-dealloc-source]) correctly refuse to invent a frozen-port form; the §7/§12 "where this spec states it" tables make the ADR→spec mapping auditable, which is what let me find the two rows whose claims the body does not support (R4, §13 liveness).

**Clarity negatives beyond the findings above:** the files are extremely dense — PSQ §3.2 and §3.6 are single paragraphs of 300+ words carrying five separate mechanisms each; bolding is used for emphasis on roughly 15% of all words, which defeats its purpose; and the same rule is typically stated 3–5 times (§0, §1.2, §3.x, §6, §7/§12) with small wording drifts, which is how PSQ-02(b), PSQ-21 and PSQ-31 arose. A "one normative home per rule, everything else a pointer" pass would remove a class of these defects.

---

## 4. Cross-spec issues to route

| # | Route to | Issue | Origin finding |
|---|---|---|---|
| R-1 | **LoadQueueReplay** | `block_ref` is defined as a VSQ id (LRQ §2:84) but the PSQ emits an entry; also LRQ §3.2's `C_FF` wake is `is_not_before(drain, block_ref) ∨ sq_empty` while PSQ §3.3 says "wake on its data" and offers `entry_ctrl` polls the LRQ never mentions. One of the two must change. | PSQ-03 |
| R-2 | **LoadQueueReplay** | `C_SMF`'s wake `is_not_before(drain, block_ref) ∨ **promoted(block_ref)**` names a predicate the PSQ says does not exist (PSQ §5:224 "no separate promote port"). Restate as `is_not_before(visibility, block_ref)` or define `promoted()`. | PSQ-11 |
| R-3 | **LSQParentCL** | No W-row carries StoreUnit→PSQ `write_data`; W2 is the inbound issue row and W4 lists only `write_addr`. Add or extend a row. | PSQ-18 |
| R-4 | **LSQParentCL** | The PSQ squash-fan-out row (§3.2 row 3) says the PSQ returns "a not-yet-STA'd uop's whole `nsLsElem` reservation" but the row's own call is `redirect_clean(tid, boundary_vsq_id)` — widen the payload or name the amount's producer. Also [g-16] (no row for the PSQ/ORB `translate_req` re-issue) and [g-R5-facts]/[g-dealloc-source] (no row carrying the drained / `cflow-resident` / `check_complete` facts down to the VSQ walk) remain open in both my files and are the parent's edits. | PSQ-16 |
| R-5 | **Block** | §0's `st_addr_ready` gloss carries the same "(with store bytes)" filter as PSQ §3.8 and so also excludes barrier placeholders from ADR §10 companion 2. Block §0 I18 *is* correct on the not-yet-STA'd case — PSQ §3.8 is the outlier — so the fix direction is clear, but Block §0:44's `visibility` formula should be the one PSQ §3.8 adopts verbatim. | PSQ-02, PSQ-10 |
| R-6 | **Block §2 / §2.6** | `ORBSize` is TBD [g-2] with the rationale "a constant for the dispatch→STA window only"; the ORB's post-STA overflow + eviction-sink role needs a floor (`≥ MaxFlowNum`?) recorded before the value is chosen. | PSQ-13 |
| R-7 | **StoreUnit** | §1.2:71 repeats the wrong "(W2/W4)" citation for PSQ `write_data`; §1.2's `write_addr` slot payload must gain `is_atomic` if PSQ §3.2's double-write assert is to be evaluable; §2/§3.5's "reachable via the **VSQ link head**" depends on PSQ-08's ownership decision. | PSQ-15, PSQ-18, PSQ-08 |
| R-8 | **LoadQueueRAW** | PSQ §3.6's promotion-time fire ([g-V4-adjacent]) needs a formal port owner: RAW §1.1:40 already names "the PSQ's promotion-time fire for ORB-routed cflows" as a caller, but parent W4 attributes the interface to the StoreUnit/Vector-STA only. Also confirm whether `sq_alloc` in the RAW payload is a PSQ entry id (it determines whether reader-guard sites 2–5 are real). | PSQ-07, PSQ-17 |
| R-9 | **StoreSetCL** | Reader-guard site (9) "LFST walk" implies an LFST reader holding a PSQ/ORB entry reference; StoreSetCL keys everything on the VSQ id. Either the PSQ drops the site or StoreSet must name the reference. | PSQ-07 |
| R-10 | **Commit / ROB (+ VSQ)** | ADR §8's vstart case (3) — interrupt mid-R1-drain ⇒ drain-then-interrupt — is in no LSQv2 file; under R4 the wait condition is the head uop's FREE event. Needs an owner. | PSQ-14 |
| R-11 | **LoadUnit** | PSQ §3.3:139 and §3.8:195 both assert the LoadUnit's row-6b visibility park is struck; LoadUnit §3.4/§3.5 should be confirmed to carry the strike (the LoadUnit reviewer's item — noting it here because my files depend on it for the R5 program-order-hold argument to close). | — |

---

## 5. Checked and clean

Verified present, correctly formed, and consistent with ADR 0043 and the named siblings. No finding raised.

**Fidelity — rulings that landed correctly**

- **§12 R2 (PSQ owns `PSQCredits`)** — the strongest-applied ruling in these files. `free_credits` init `PSQSize + ORBSize` (PSQ §2:74), the four mutators enumerated with the correct signs (PSQ §3.0:110), the parent's combinational read and the deleted `state_psq_credits` FF both stated (PSQ §2:74, §3.0:110, §5:229), and a dedicated census test (§6:244). Grep for "parent owns" / "parent's counter" / "mirrors" / `state_psq_credits` across both files returns **no** residual text assigning ownership or a mirror to the parent — the only hits are the negations. Agrees with Block §2.2:39/§2.6:202 and the parent's §2:83 deletion row.
- **§12 R1 (`sq_snap` pre-own-reserve)** — VSQ §3.3a:135 states the definition exactly as ruled, names the consumers, and correctly refuses to re-derive Block's proof; VSQ §3.1 #2:96 ties it to the carve order; VSQ §6:196 has the falsifiable obligation ("the sampled frontier is ≤ the AMO's own SQ half's resulting `vsq_id`"). PSQ §3.3:129's `in_window` = "strictly older than `Q.sq_snap`" gives the "strictly-older stores only" consequence for the AMO-DRAIN `C_ST` gate. Matches Block §0:43.
- **§12 R4 — the pre-R4 text is genuinely gone.** Grep confirms "clear `allocated` at retire" survives only inside VSQ §3.2:101's strike note and §7:211's delta note; VSQ §2:75's `allocated` row, §3.2 #1b:111 ("**Do NOT clear `allocated` here**") and §5:188 all state the split. The two pointers are consistently named in both files (`state_retire_ptr` / `state_dealloc_ptr`; PSQ §1.2:56 uses "the dealloc pointer") and match PSQ §3.5/§3.8 and ADR §2a. (The *condition* is defective — PSQ-01 — but the naming/split translation itself is faithful.)
- **§13 R1 AMENDED — all three conjuncts, in both files.** VSQ §3.2 #1b:105–109 numbers them and gives the P0–P3 rationale; PSQ §3.4:143 states the same three from the producer side and §1.1:43 says the callee "fires only when the VSQ walk's **three** gate conjuncts hold". VSQ §5:185 correctly re-words the "only safety gate is `executed`" simplification. The placeholder carve-out (VSQ §3.2:114, §3.6 #4) is a sound and necessary addition the ADR does not spell out.
- **§13 R5 — the store's RAW check fires at PSQ entry, at both fire points.** PSQ §3.6:181 states the promotion-time fire with the entry's own translated fields and the same payload shape as STA; §3.4:147 states the STA-s1 fire for straight-to-PSQ; VSQ §1.2:51 consumes it. RAW §0:20 and §1.1:40 independently confirm both fire points, so the "already wired" claim in ADR §13 R5 holds. (Once-per-entry is PSQ-17; the port owner is correctly flagged [g-V4-adjacent].)
- **§2a drain order** — VSQ program order, K = `DcacheWritePorts` beats per VSQ entry, `storesInFlight` counts allocated cflow entries and "never reserved credits", I4 at uop granularity: PSQ §0:20, §1.2:54, §3.5:151, §6:239. Matches Block §2:174, §6.2 step 5, parent W10.
- **§4 forwarding** — the uniform key, coverage ⊆, single-entry youngest match by VSQ-id age, no merge, the two-class supplier/blocker split making `cbo_blocked` reachable, `sc_failed`/`has_exception` exclusion, and the ORB non-candidacy are all stated and all have test obligations (PSQ §3.3, §6:236). V2-F1 (an issued successful SC may forward) is carried correctly (§0:22, §3.2, §6:237).
- **§10 barriers** — all six companions are present in VSQ §3.6 (1 flag, 2 addr-ready, 3 visibility, 4 drain gate + `rob_idx` retire with no pop, 5 scalar-only, 6 rl/aq-AMO keep real entries), the anchor `rob_idx` sharing is stated in §2:76 and §3.6:156, "no PSQ slot, no credit, never NSQ/ORB" appears in §0:25 and §3.6:147, and the PSQ side has correctly deleted both the barrier field (§2:102 struck) and the barrier no-op-pop class (§3.5:163) with a supersession note at the old home (§3.6:169). Only companion 2's PSQ-side implementation is missing (PSQ-10).
- **§11** — TLBI stale and translate Nack unified into one `no_valid_translation` entry state (PSQ §2:95, §3.9:201), both frontiers hold at marked entries (§3.8:197, §3.9), per-entry re-translation from PSQ **and** ORB entries, epoch-stamped response matching, `tlbi_sync_comp` = zero stale across LRQ/PSQ/ORB. Addressed CBOs are real entries with the correct three sub-cases and the maintenance-action drain beat (§2:86, §3.1:114, §3.3:127, §3.5:160); "a FENCE and a CBO are never the same VSQ entry" is stated twice. Scalar misaligned in-line/cross-line/UQ-engages-⟺-line-crossing and "vector unaligned raises" are all present (§0:19, §3.5:159, §5:222).
- **§2 masked-off flows** — "allocate nothing" is stated in §0:16, the field is struck in §2:102, the no-op-pop class is deleted in §3.5:163, and §6:235/239 turn both into assertions ("assert no entry is created for either"). Only the Q-2(b) name is missing (PSQ-24).
- **§7/§7a** — `paddr2`/`cross`/`memory_type2` struck with the right ADR citation (§2:102, §5:222, §7:249); `nsLsElem`/`psLsElem` used throughout with no `numLsElem` residue.
- **I4 / I19 / ADR 0024 D1 / V2-F1** — `squash ∩ canWB = ∅` asserted on both the PSQ side (§3.4:143 "sole setter", §3.7:187 hard raise) and the VSQ side (§2:83, §3.3:126, §6:203); the min-rule re-base is in VSQ-id space in both files; combinational index return is stated for `write_addr` (entry ids) and `enq_alloc` (VSQ id).

**Mechanical pass**

- **Cross-references that resolve** (spot-checked against the target files): Block §0 (`sq_snap`, VSQ-id frontiers, I17/I18, ORB, UnalignQueue rows), §2/§2.1/§2.2/§2.6, §3.1, §3.5(a)/(c), §3.6 (publication table + spec-home assignments rows 10/12/13), §4 rows 10/12/13, §5, §6.2 steps 1–6, §6.3, §6.4a; VSQ §1.1/§1.2/§1.3/§2/§3.2/§3.3/§3.4/§3.5/§3.6; PSQ §1.1/§1.2/§1.3/§2/§3.0–§3.9; StoreUnit §1.2/§3.1a/§3.2/§3.3/§3.5/§3.6; RAW §1.1/§3.1/§4; LQSupport §1.1a/§3.5; `LoadUnit:79` (the "byte-key set from the reverse bank map" citation is correct). Unresolved/stale ones are listed in PSQ-08/10/19/21/28 and matrix row 65.
- **Parameter names and values agree with Block §2** — `PSQSize = 64` (parity) / 16 (scaled), `VSQSize = 128` / 32, `ORBSize` TBD [g-2] on both sides, `PSQCredits = PSQSize + ORBSize`, `PSQCredits ≥ MaxFlowNum`, `MaxFlowNum = VLEN/8` (16/32/64), `DcacheWritePorts = 1`, `VStdEntries = 8`, `VStoreDataPorts = 1`, `PsIdxW`/`OrbIdxW`/`BytePresentW = 64`/`BankAddrW`/`NsLsElemW`/`VsIdxW`. No numeric or naming disagreement found. The PSQ's `write_addr` slot bound (`psLsElem ≤ MaxFlowNum`, one call per uop) matches Block §2.1's `MaxFlowNum` row and RAW's `≤ MaxFlowNum per call`.
- **Interface rows that agree on both ends** — PSQ `set_can_wb` (§1.1:43, caller "VSQ retire walk (VSQ §1.2)") ↔ VSQ §1.2:47 (output to PSQ, same payload `(tid, vsq_id)`, same ≤1/cycle bound, same R1-amended gating); PSQ `redirect_clean` (§1.1:44, caller "VSQ recovery (VSQ §3.3)") ↔ VSQ §1.2:48 and §3.3 step 3 (same payload `(tid, boundary_vsq_id)`); PSQ `reserve_credits` (§1.1:39, W1) ↔ parent W1 and §3.1 #2; PSQ `forward_query` (§1.1:42, W3) ↔ parent W3; PSQ `mark_stale` (§1.1:45, W16) ↔ parent W16; PSQ `dcache_store_pa_req` (§1.3:60, W10/W11) ↔ parent W10/W11 and Block §3:239; VSQ `retire_walk` (§1.1:38, W12) ↔ parent W12; VSQ `cancel_after` (§1.1:39, W13) ↔ parent W13; VSQ `set_executed` (§1.1:41) ↔ StoreUnit §1.2:45 (same payload `(tid, uop_id) = (tid, vsq_id, uop_idx)`, same two-producer attribution, same edge timing). Latency tables are mutually consistent (`set_can_wb` edge N / read N+1 on both sides; `enq_alloc` combinational return on both sides).
- **Struck text is complete and correctly annotated** — every strike I found in both files carries a "(superseded by ADR 0043 §x)" or equivalent note naming the right section: `cross`/`paddr2`/`memory_type2` → §7, `vec_inactive` → §2, `barrier`/`barrier_processed` (PSQ side) → §10, `sc_released` → §10/C-4 with [g-11] flagged, `set_can_wb_range(phys_lo, phys_hi)` → §3/free list, `req_num` → §2/§7a, `entry_end_sq_idx` → §2, `phys_enq_ptr`/`retired_ptr` → §2, the single `deq_ptr` → §12 R4, `VSQSize == PSQSize × StoreQueueMultiple` → §2, `st_data_ready_vec` → Q21/Q38, ADR 0041's PSQ-slot placeholder → §10, "No `UnalignQueue`" → §7/§11. No incomplete strike and no wrong-section note found.
- **No live contradiction from struck text** — per the review ground rules I did not report struck text; the only strike-adjacent finding is PSQ-24 (a rule retired by the ADR that neither file names).
- **Terms defined somewhere in the set** — `cflow`, `nsLsElem`/`psLsElem`, `ps_idx`/`orb_idx`, `sq_phys_idx`, `uop_id`, `sq_snap`, `visibility`/`st_addr_ready`/`drain` frontiers, `is_not_before`, `PSQCredits`, `VStdEntries`, `bankaddr`/`bank_map`/`byte_present`, `no_valid_translation`, `barrier_processed`, `C_SMF`/`C_FF`/`C_MA`/`C_ST`/`C_SO`, `aq_class`, `cbo_class`, `UnalignQueue`, `NSQ`, `ORB`, `I4`/`I17`/`I18`/`I19` — all resolvable from Block §0/§2 or the owning sub-block spec. Undefined: `allValid` (PSQ-20), `eligible` (PSQ-09), `drained` as a ctrl field (PSQ-29), `is_placeholder_anchor` (PSQ-12), `drain comparator` (PSQ-07), `promoted()` (PSQ-11), plus the ID-vocabulary problem (PSQ-33).
- **Test obligations track the rulings** — PSQ §6's eleven files and VSQ §6's eight files each name the ADR ruling they exercise, including the three newest (`test_credit_owner.py` for R2, `test_r4_retire_vs_free.py` for R4, and the R5 additions to `test_retire_mark.py`/`test_orb.py`/`test_frontiers.py`/`test_retire_walk_r1.py`). Two obligations are unsatisfiable against the current text and are therefore evidence for the H findings rather than separate findings: `test_orb.py`'s "keeps the oldest in-flight cflow PSQ-resident across an adversarial swap stream" (PSQ-04) and `test_credit_owner.py`'s "no double-decrement/double-increment path" (PSQ-05).
- **Not a finding, recorded for the adjudicator** — PSQ §3.6:171's "ORB entries never … run the STA-time **first** translation" is a *correct* local reconciliation of ADR §5's blanket "ORB entries never forward and never translate" against ADR §11's "a Nacked cflow keeps its mark in the PSQ/**ORB** entry and drives its own re-translation". The ADR contains the tension; the spec resolves it in the only workable way and says why. Likewise PSQ §3.1:116's rejection of chunked `write_addr` calls (with [g-5a] recorded instead of a port width invented) and §3.5:158's refusal to widen `StoreToDCacheReq` ([g-5]) are the right calls under IMPORTANT.md's "STOP when a spec gap is needed" rule.

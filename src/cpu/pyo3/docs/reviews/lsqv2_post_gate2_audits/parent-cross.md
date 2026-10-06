# LSQv2 parent + whole-set cross-cutting audit — independent, fresh

Repo `/home/chenpeng/gem5_workspace2`, HEAD `ad9903b463`. Docs-only; nothing under `src/cpu/pyo3/` touched.
Primary file: `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md` (226 ll.).
Authority: ADR 0043 §1–§13. All findings verified against live text by grep/read; fixlogs and the
consolidated record's own claims were NOT trusted (several are stale — see B.2 / B.4).

Severity: **H** = contradicts the ADR or a sibling spec on a correctness-relevant mechanism; M; L.
Paths below are relative to `src/cpu/pyo3/docs/block_spec_cl/` unless stated.

---

## PART A — LSQParentCL, clause-by-clause vs ADR §1–§13

Verdict: **A-clean on every checkpoint the brief listed.** No H; three M/L (A-1…A-4).

| # | ADR clause | Live text | Verdict |
|---|---|---|---|
| A-a | §11 + §12 R2 admission conjunction | `:99` store `VSQ-free ∧ (free_credits ≥ nsLsElem ∨ NSQ-slot-free)`; `:100` load `VLQ-free ∧ mb_free_count`; `:101` "not a latched parent value". Read is of **PSQ** `free_credits` (`:46`, `:83`, `:99`) | **OK** |
| A-b | §12 R2 single owner | `:83` `state_psq_credits` struck+DELETED with the mutator census; `:46` mesh row reads PSQ `free_credits`, StoreSet-LFST read removed (Q1); `:174` "No credit FF here" | **OK** (zero live parent credit FF) |
| A-c | W1/W2/W2a/W4/W5/W10/W12 | `:51` W1 `reserve_credits`+NSQ park; `:52` W2 `uop_idx` on both vector execute ports, `execute_store_data` ONE/uop; `:53` W2a; `:55` W4 per-cflow RAW + `nsLsElem−psLsElem` release + per-uop `vsq_id` LFST key; `:56` W5 per-uop mark; `:61` W10 K beats + `storesInFlight` counts cflows; `:63` W12 amended 3-conjunct walk + `set_can_wb` canonical | **OK** |
| A-d | §6 NSQ | `:84`, `:153-164` vector-only, VSQ-order promotion on the PSQ counter read, dispatch = VSQ∨NSQ full, credits taken at the promotion edge (`:158`) | **OK** |
| A-e | §11 publication table | `:130-141`: three VSQ-id frontiers, `rob_head`, `tlb_walk_done` (**level**, `:138`), `mb_free_count`, `sq_empty` (M5), `st_data_ready_vec` **RETIRED** `:141` | **OK** |
| A-f | §13 R5 fan-out | `:108-118` incl. LoadUnit `:111` / StoreUnit `:112` (rsv clear via rob_idx boundary), PSQ cancel-increment on order 3 `:110`, `canWB` untouched | **OK** |
| A-g | §13 R5 W12/§3.3 wording | `:63` + `:124` both state the **three** conjuncts (executed ∧ PSQ-resident ∧ RAW-check-complete) and the P0–P3 rationale | **OK** (not one conjunct) |
| A-h | R5 re-scope of `visibility_frontier` | `:136` IS the re-scoped row ("R5 SUPERSESSION: the former 'load-completion gate' / LoadUnit row-6b park is struck"): consumers = RAW reg/release & the PSQ promotion-time check; no load-completion consumer survives anywhere in the parent | **OK** |
| A-i | `keep-window` gone | `:110` struck ("no 'keep-window' language exists in v2"); only `:110`/`:216` mention it as struck | **OK** |
| A-j | `vec_exec_context` uniqueness | `:53` W2a is the sole producer; VectorLSQ §1.2 `:56`, MergeBuffer §0/§1.1, LoadUnit §1.0 all defer to it | **OK** |
| A-k | `atom_w` | `:73` `cmd ∈ {ld, st, atom_w}`; consistent with Block §3.1/§5.3, LoadUnit §1.2/§3.1 #2, StoreUnit §1.2/§3.1 #3 | **OK** |
| A-l | SC/`sc_released` routing | `:124` `sc_eval` armed-intent via `nonSpecInstReady` SC branch; the PSQ `sc_released` route is **STRUCK** ([g-11]) matching PSQ `:102` struck-field list | **OK** (struck + flagged, not resurrected) |
| A-m | status/aggregation surface | `:128` bc fields + the two fence.i ordering constraints; `:82`/`:220` [g-7] for `bc_free_sq_entries` | **OK** |

### A-1 (parent, L) `LSQParentCL:9` — count error
"instantiates the **eleven** v2 sub-blocks plus the amended v1 DTLBProbeCL". Block §4 rows 3–15 = 13
sub-block specs; the parent instantiates the other **twelve** (LQSupport, VLQ, RAR, RAW, LRQ, VSQ, PSQ,
LoadUnit, StoreUnit, VectorLSQ, MergeBuffer, StoreSetCL) + DTLBProbeCL. Off by one.

### A-2 (parent, M) `LSQParentCL:57` — W6 is not R3-correct
W6 reads "LoadUnit **s2/s3** → LRQ `enqueue(cflow, cause, …)` — ONE LRQ entry per load cflow **at
generation**". A generation-time allocation cannot be carried by an s2/s3 edge row; the row also names no
`generation_alloc`/`generation_hold`. LRQ §0 `:27` itself records this ("the parent's W6 row names the s2/s3
edge and **must add the generation edge in its own pass**") and LoadUnit §1.2 `:75` says the s3 edge
"**never allocates**". The most-edited file still carries the pre-R3 shape → the R3 seam has no correct
parent row (PSQ's R3 pointer is the only one), which is exactly the "seam coherence" class.

### A-3 (parent, M) `LSQParentCL:164` — the R1-amended facts have no publication row
[g-R5-facts] is flagged honestly (producer = PSQ §3.4, consumer = VSQ §3.2), but the §3.4 publication table
(`:130-141`) — which the parent declares normative and complete ("the F-7 orphan inputs all have a
publisher now") — publishes neither `cflow-resident` nor `raw-check-complete`. So the *only* gate of the
whole R1 amendment crosses a parent boundary with no declared carrier. It is flagged, not silently missing
(hence M, not H), but the parent is the natural home and the table claims completeness.

### A-4 (parent, L) `LSQParentCL:136` — frontier spelled three ways inside one table
The publication table writes `st_addr_ready_frontier` / `drain_frontier` explicitly, then the same table's
consumer rows write bare `st_addr_ready` (`:46`, `:134`) and bare `drain`/`visibility`. Cosmetic but see B.1.

---

## PART B — whole-set cross-cutting pass

### B.1 Name integrity (grep of all 15; deviations with file:line)

| Symbol | Verdict |
|---|---|
| `sq_phys_idx` ≡ VSQ id | **Clean.** 26 cites; every one either the definition (Block §0 `:42`) or the explicit negative ("never a PSQ slot" — PSQ §1 `:33`, StoreUnit §1 `:29`, Block §3.1 `:251`) |
| `free_credits` / `PSQCredits` | **Clean.** one spelling each; single owner restated in Block `:39`/`:156`/`:202`, PSQ `:74`/`:110`, LQSupport `:38`/`:130`, parent `:83` |
| `psLsElem` / `nsLsElem` | **Clean** (no `numLsElem` live; Block `:37` only as the repurposing gloss) |
| `byte_present` / `BytePresentW` | **Clean** (field vs width; `ByteMaskW` only in strikes) |
| `set_can_wb` | **Clean** (`set_canWB` lives only inside the parent's N2 retirement note, `:63`/`:216`) |
| `entry_id`, `vsq_id`, `sq_snap` | **Clean** |
| `retire`/`free`/`dealloc` | **Clean** (VSQ §2 three pointers + `state_retire_ptr`/`state_dealloc_ptr`/`vsq_free`) |
| `uop_id` | **M — two live tuples.** Block §0 `:41` defines `uop_id := (entry_id, uop_idx)` (stores `(vsq_id, uop_idx)`, loads `(lq_idx, uop_idx)`); StoreUnit `:29`, VSQ `:77`, VectorLSQ `:70`, MB `:95` match. But **Block §0's Uop row `:34`** and **Block §3.5(a) #3 `:298`** both call **`(rob_idx, uopIdx)`** "the uop identity" / "the `uop_id` of §0", and MB §3.2 #6 arbitrates on `(rob_idx, uop_idx)`. Two distinct pairs are named `uop_id` in the vocabulary-authority file. Live normative. |
| `uopIdx` vs `uop_idx` | **L (declared split).** `uopIdx` = the `VecLSQUop` payload field (Block `:278`; VectorLSQ `:46`/`:95`; Testbench `:56-57`); `uop_idx` = the execute-port selector and every record key (Block `:307-308`). Block §0 `:41` calls the three spellings "legacy … all denote this pair" — self-documented, but it defeats "ONE spelling". |
| `st_addr_ready` vs `st_addr_ready_frontier` | **L.** `_frontier` (12 uses) only in RAW/StoreSetCL/parent; the bare short form (46 uses) is what Block, LoadUnit, LRQ, PSQ, VSQ, StoreUnit all use live. Same class: `drain` vs `drain_frontier` (15), `visibility` vs `visibility_frontier` (29). No `_ptr`/`_vec` survivor except inside supersession notes. |
| `sq_idx` vs `vsq_id` | **L (documented).** StoreSetCL uses `sq_idx` as its primary spelling (~20 uses) with the g-P2 gloss at `:17` and `:181`; `updateLFST` is written `vsq_id` (`:46`, `:103`). |
| `check_complete` / `check-complete` / `raw-check-complete` | **M — three spellings for one retire-gate fact.** PSQ §1.2 `:52` uses `raw-check-complete` (and `:147`, `:262`), RAW `:139` writes `check-complete`, VSQ §1.2 `:51` writes `check_complete` and §3.2 `:109` writes `check-complete` (7 vs 9 uses in one file). The symbol the VSQ walk gates on should have one spelling. |
| `flow_fault` (also `flow_data`) | **L — live in LoadUnit, retired in MergeBuffer.** LoadUnit `:80` (output port `vector flow_fault`), `:154` (row 2), `:188` are live normative; MB `:47`/`:103`/`:172` declare it "LoadUnit's live signal *name* for the same edge (cross-family naming item, not a second interface)". Acknowledged, not reconciled. |

### B.2 Superseded-term sweep — live normative uses found

Zero live uses (verified, each occurrence is a strike/gloss): `numLsElem`, `reqNum`, `StoreQueueMultiple`,
`lsqIdxStart`/`lsqIdxEnd`, `ByteMaskW`, `reg_offset` (all 6 cites are retirement notes), `vec_inactive`,
marker bundles, `paddr2`/`memory_type2`/`cross`, `st_data_ready_vec`, `st_data_ready_ptr`,
`set_can_wb_range`, `mark_range_committed`, `state_psq_credits`, `sc_released` (parent `:124` strike +
PSQ `:102`/`:251`/`:272` + [g-11]), `st_addr_ready_ptr`/`st_addr_ready_vec` (only StoreSetCL's M12 note
naming the *former* names), positional frontiers, PSQ-slot barrier placeholders, `LRQSize == VLQSize`,
`flow_map`, `keep-window`. Non-defects kept deliberately: `retire_pos` (frozen `commit_loads` arg, demoted
to an advisory watermark — VLQ §3.5) and `is_fence_store` (frozen `insert_store` arg).

- **B.2-a (H) `LSQv2_LoadQueueRAW_SubBlock_Spec.md:21`** — live restatement of the **superseded release key**.
  §0 (headed "no re-litigation") states: "the release test is `is_not_before(st_addr_ready_frontier,
  sq_snap)` over VSQ ids". Two bullets above, `:19` rules the opposite ("`is_before(st_addr_ready_frontier,
  sq_snap)` … is **replaced, not supplemented**" by the visibility condition, ADR §13 R5), and §3.2 #1
  `:93` implements the visibility key. `:21` is un-struck, sits *after* the corrective bullet, and is
  presented as an inherited frozen decision → an implementer can derive the missed-violation release.
  This is the exact class the R5 fixlog claimed closed.
- **B.2-b (L) `LSQv2_LoadQueueRAW_SubBlock_Spec.md:21`** also still cites ADR "§10" as the authority for the
  frontier arithmetic (it is §10's I17 statement, but the release half was re-ruled in §13 R5 — see a).

### B.3 Seam coherence

| Contract | Parties checked | Result |
|---|---|---|
| Admission conjunction | ADR §11 ↔ parent `:99-101` ↔ Block I1 `:58`/§2.6 `:202` ↔ VSQ `:95` ↔ PSQ `:16`/`:39` ↔ VectorLSQ `:96` ↔ Testbench `:60` | **agree** |
| Load completion counting `[vstart, min(vl,vl_eff)) ∩ mask` | Block §0 `:35`/§3.5(b) `:314`/§6.4 #4 `:451` ↔ MB §2 `:73`/§3.2 `:86` ↔ VLQ §3.2 `:86` ↔ VectorLSQ §4 #2 `:139` | **agree** |
| ORB reader-guard site list = 9 | Block I18 `:75` (forward query, RAW P0–P3, `C_SMF` block_ref, frontier advance, drain comparator, LFST walk) ↔ PSQ §3.6 `:183` (1–9, identical, same order) | **agree, identical** |
| R1-amended three-conjunct gate | VSQ §3.2 #1b `:105-111` ↔ PSQ §3.4 `:141-147` ↔ StoreUnit `:69`/`:171` ↔ Block §0 I4 `:61`/`canWB` `:53`/§6.2 #4 `:430`/§6.4a #5 `:460` ↔ parent `:63`/`:124` | **agree, all three conjuncts everywhere**; placeholder vacuity stated in VSQ/Block (PSQ `:143` states only the executed carve-out — minor) |
| R5 visibility key, no survivor of the struck gate | RAW `:19`/`:93`/`:94` ✓, LRQ `:108`/`:116` ✓, LoadUnit `:88`/`:159` (row 6b struck)/`:263` ✓, PSQ `:139`/`:195` ✓, Block I18 `:75` ✓, parent `:136` ✓ | **two survivors**: B.2-a (H) and ↓ |
| — **B.3-a (M) `LoadQueueReplay:48` vs `:129`** | §1.2's `visibility` row says "**No LRQ entry is held on it and no re-issue rides it**", but §3.2's `C_RAW` wake is exactly `¬raw_full ∨ is_not_before(visibility, uop.sq_snap)` — an LRQ entry *held* on the visibility frontier and *re-issued* when it passes. §3.2a `:113` repeats the absolute claim. The two statements cannot both be literally true. |
| Beat payload (PSQ drain / MB beat / LoadUnit) | PSQ §3.5 `:157-158` (byte-key set + `bank_map`) ↔ MB §1.1 `:46`/§3.1 #2 `:80` ↔ LoadUnit §1.2 `:79` | **agree** |
| `uop_id` definition | see B.1 (Block `:34`/`:298` vs §0 `:41`) | **deviation, M** |
| cflow-formation owner | Block §4 row 13 `:352` ("**NOT** the cflow computation … StoreUnit §3.1a / LoadUnit §3.1a") ↔ VectorLSQ §0 `:24` ↔ StoreUnit §3.1a `:117` ↔ LoadUnit §3.1a `:112` | **agree** (M2 landed) |

- **B.3-b (M) beat key disagrees in one party.** TestbenchInjection `:74` asserts "**`uop_id` (not bare
  `rob_idx`) is the per-uop key in every beat/return record**", while the sender (LoadUnit `:79`) and the
  receiver (MB §1.1 `:46`, whose stale-arrival filter `:79`/`:99` is literally on `rob_idx`) both carry
  `rob_idx` + `mb_index`. `mb_index` already names the uop, so the mechanism is sound, but the Testbench
  obligation contradicts the two mechanism specs it must drive.
- **B.3-c (L) `LoadQueueReplay:53`/`:201`** still describe `tlb_walk_done` as an "epoch/event **pulse**";
  the parent §3.4 `:138` rules a **level** (+ per-entry latched epoch) and Testbench `:105` samples it as a
  level. Poll-based semantics make this benign, but the parent explicitly marked the pulse form as the M4 defect.

### B.4 Structural / mechanical

- **CRLF and lone CR = 0 on all 15 files** (byte-level check: `\r` count == `\r\n` count, both 0 everywhere). ✓
- **Ragged table row: `LSQv2_StoreUnit_SubBlock_Spec.md:69`** — 5 cells in the 4-column §1.2 outputs table
  (the `set_executed` row; the extra pipe comes from the bracketed `**[g-V4-adjacent: …]**` text). Only
  ragged row in the set. ✓ elsewhere.
- **Skeleton:** Block = 10 sections (§0–§9); the 12 sub-block specs = 9 (§0–§8); TestbenchInjection = 9
  (§0–§8, its §1/§2 are subject sections, not the standard "Interfaces/State" — acceptable for an
  injection spec). MergeBuffer §2 and VectorLSQ §2 carry extended titles; still §2. ✓
- **Gap tags.** All in-spec tags resolve to the consolidated list or are self-marked NEW:
  in-list = g-1…g-7, g-9…g-15, g-V1…g-V9, g-L11, g-L12, g-P1…g-P3; NEW-marked = g-16, g-17, g-18, g-19,
  g-19b, g-P4, g-R5-facts, g-dealloc-source, g-V4-adjacent, g-V10. Two exceptions:
  - **B.4-a (L) `LSQv2_Block_Spec.md:122` `[GAP S1a]`** (`MaxThreads` value) is neither in the consolidated
    list nor marked "new/register it" — the only unregistered gap id in the set.
  - **B.4-b (L) `LSQv2_StoreSetCL_SubBlock_Spec.md:17` vs `:181`** — `g-P2` carries two subjects: the
    key-space gloss (`:17`) and the F-32 `updateLFST` rename (`:181`). Related, but the id is reused for a
    different statement than the consolidated list's ("F-32 rename").
- No gap-ID collision otherwise: the parent `:138` explicitly avoids `g-13`/`g-16` and takes `g-P4`.
- **Dead links = 0** across all 15 (every relative md link resolves; Block §7(e)'s L2 sweep verified).
- **B.4-c (L) `LSQv2_Block_Spec.md:124`** — the sentence "Every sub-block spec that previously opened with a
  local `XIdxW = ceil(log2(...))` line now cites these rows instead — the formula is unchanged there; only
  the *home* moved." appears **verbatim twice** in one paragraph.
- **B.4-d (L) `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:116`** cites `RAW:37` for the `store_addr_writeback`
  bound; line 37 is the `register` row (the writeback row is `:40`) and that bound has already been changed
  to `≤ MaxFlowNum` (RAW `:40`, H10/C1-9). The PSQ's "the RAW spec's bound to fix" is a stale absolute-line
  cross-reference to a fixed defect.

### B.5 Fatal cross-file omissions / structures specified nowhere

- **B.5-a (M) the UnalignQueue has no capacity anywhere.** Block §0 `:52` names it, StoreUnit §2 `:100`
  declares the `uq` record `{paddr, memory_type?}`, PSQ `:100` carries the `uq_pending` bit — but Block
  §2.2's capacity table has **no UQ row** and no `UQSize`/`UQDepth` symbol exists in the set (grep = 0).
  ADR §7/§11 makes the UQ an engaged mechanism ("one entry + the high-side PA in the UnalignQueue"), so it
  is the one ADR mechanism with no sized home. No gap id covers it.
- **B.5-b (M) StoreSetCL `storeList` has no deallocation path.** `state_storeList` is inserted by
  `alloc_store` (`StoreSetCL:84`) and invalidated **only** by `squash` (`:112`). Nothing removes an entry
  when the store retires, drains, or its VSQ slot deallocs (R4: the VSQ slot is reused after fully-drained).
  A subsequently re-dispatched store reusing the old VSQ id therefore inserts a **second** live entry with
  the same `vsq_id`, breaking invariant §2 #2 (`:73`, "at most one live entry per `vsq_id`") and giving
  `updateLFST`'s CAM lookup (`:105`) two hits with independent `addr_ready` bits. Consequence is bounded
  (mdp_wakeup is spurious-benign and LFST liveness survives), but the capacity (`SQSize`-class) also never
  drains, which is the same defect's other face.
- **Named-but-unspecified check, otherwise clean:** the **LRQ** (LoadQueueReplay, full spec), the
  **AtomicsUnit** (deliberately absent — Block §1 `:96` "v1 AMO = LQ+SQ pair (ADR 0024 D3) is kept";
  StoreUnit §5 `:208` "No AtomicsUnit block"), the ORB (PSQ §3.6), the NSQ (parent §3.6), the violation
  arbiter (parent §3.5), the VStd loop (StoreUnit §3.5), the element→cflow map (StoreUnit §3.1a), the age
  matrix (VSQ §1.3/§3.4) all have homes. Every ADR §1–§13 mechanism (bank geometry, credit metering, NSQ,
  ORB, R1/R2/R3, AMO-DRAIN, CBO entries, placeholders, TLBI stale/epoch, class-pending bits, Nack retry,
  early-complete dedupe, per-uop `create_vec_load`, exec-context, INV-RECOVER, R5, R6) is stated somewhere
  and cross-referenced by both a producer and a consumer. The only unnamed carriers are the already-flagged
  ones ([g-R5-facts], [g-dealloc-source], [g-16], [g-19], [g-V4], g-P4/S1a).

---

## Summary

**1 H, 7 M, 12 L.**

- **H:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:21` — live, un-struck restatement of the addr-ready release
  key in the "no re-litigation" section, contradicting ADR §13 R5 and the same file's `:19`/§3.2.
- **M:** `LSQv2_LSQParentCL_SubBlock_Spec.md:57` (W6 lacks the R3 generation edge — the only router row for
  LRQ birth); `LSQv2_Block_Spec.md:34`+`:298` (`uop_id` called `(rob_idx, uopIdx)` while §0 `:41` defines it
  as `(entry_id, uop_idx)`); `LSQv2_LoadQueueReplay_SubBlock_Spec.md:48` vs `:129` (an LRQ entry *is* held
  and re-issued on the visibility frontier — the absolute denial contradicts the C_RAW wake);
  `LSQv2_LSQParentCL_SubBlock_Spec.md:164` (the R1-amended gate's two facts have no publication-table row);
  `LSQv2_TestbenchInjection_Spec.md:74` (beat key said to be `uop_id` while sender/receiver carry
  `rob_idx`+`mb_index`); `LSQv2_StoreSetCL_SubBlock_Spec.md:84`/`:112` (`storeList` never deallocates ⇒
  VSQ-id reuse breaks its uniqueness invariant); `LSQv2_StoreUnit_SubBlock_Spec.md:100` + `LSQv2_Block_Spec.md:145`
  (the UnalignQueue has no capacity parameter anywhere).
- **L:** parent `:9` "eleven sub-blocks" (should be twelve); `check_complete`/`check-complete`/
  `raw-check-complete` spelled three ways (PSQ `:52`/`:147`, RAW `:139`, VSQ `:51`/`:109`); Block `:122`
  `[GAP S1a]` unregistered; StoreSetCL `:17`/`:181` `g-P2` dual subject; StoreUnit `:69` ragged table row;
  Block `:124` duplicated sentence; PSQ `:116` stale/miscited `RAW:37`; LRQ `:53`/`:201` "pulse" vs the
  parent's LEVEL; VectorLSQ `:122`+`:205` stale claim that Block §3.5(a) lacks `field_idx`/`chunk_idx`
  (Block `:279`/`:282` carry both); Level-A name shorthands (`st_addr_ready`/`drain`/`visibility` vs the
  `_frontier` forms); `uopIdx`/`uop_idx` and `sq_idx`/`vsq_id` declared dual spellings; `flow_fault` live in
  LoadUnit but retired in MergeBuffer.

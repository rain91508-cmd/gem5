# Coverage Ledger — LSQv2 STE100 spec set

One entry for each unit of each source file. A unit is one numbered rule, one bullet, one paragraph, or one table row in the source. Dispositions:

- **CARRIED** — the unit's functional statements are in the twin, at the location given.
- **TEST-MAPPED** — a source test row; the twin has no test section, and the entry names the twin sections whose statements the test verifies.
- **DROPPED-provenance** — ruling history, decision provenance, delta or tombstone register material. No functional statement is lost: the entry names the twin location of any mechanism the unit records.
- **DROPPED-rationale** — a choice argument or proof sketch. Any bound the sketch supports is carried as a bound at the location given.

## MergeBuffer — `LSQv2_MergeBuffer_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title, "(V7/V15/V16)" tag | DROPPED-provenance | Twin title, tag removed |
| "Decisions carried" banner | DROPPED-provenance | The decisions stand as statements in twin §0 |
| Behavioral-reference line (XS) | DROPPED-provenance | — |
| v1 reference line | DROPPED-provenance | — |
| Parent spec line | CARRIED | Twin header block |
| Wiring parent line | CARRIED | Twin header block |
| Consumes line | CARRIED | Twin header block |
| Produces line | CARRIED | Twin header block |
| Implementation line | CARRIED | Twin header block |
| Introduction ¶1 (slot, bitmap, one exec context) | CARRIED | Twin introduction ¶1 |
| Introduction ¶2 (beats, byte-key set, `entry_id`) | CARRIED | Twin introduction ¶2 |
| Introduction ¶3 (completion, fire, fault hold) | CARRIED | Twin introduction ¶3 |

### §0 Inherited Frozen Decisions (16 bullets)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §0 heading tag "(no re-litigation)" | DROPPED-provenance | Twin §0 heading is "Decisions in Force" |
| One shared merge structure | CARRIED | §0 |
| Mask, `vta`, `vstart` are initialisation-time | CARRIED | §0 |
| Full first-fault | CARRIED | §0 |
| One `create_vec_load` for each uop | CARRIED | §0 |
| `vl_new` sideband | CARRIED | §0 |
| The `squashed` argument | CARRIED | §0 |
| Vstart-resume | CARRIED | §0 |
| One exec context behind one flag | CARRIED | §0 |
| Unmasked `vm = 1` caller contract | CARRIED | §0 |
| One producer (parent W2a) | CARRIED | §0 |
| `dest_vec_reg` on `alloc_slot`, no `reg_offset` | CARRIED | §0 |
| Slot free by completion or squash only | CARRIED | §0 |
| Slot identity (`mb_index`, `entry_id`) | CARRIED | §0 |
| Alignment invariant | CARRIED | §0 |
| Slot shape and the re-write split | CARRIED | §0 |
| Interface rate, det=1 | CARRIED | §0 |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (Layer-1 buffering, `@update_once` / `@update_ff`) | CARRIED | §1 lead |
| §1.0 row `alloc_slot` | CARRIED | §1.0 |
| §1.0 row `vec_exec_context` | CARRIED | §1.0 |
| §1.0 row cflow return beat / fault | CARRIED | §1.0 |
| §1.0 row `create_vec_load` | CARRIED | §1.0 |
| §1.0 row `vrf_partial_write` | CARRIED | §1.0 |
| §1.0 row VLQ uop completion mark | CARRIED | §1.0 |
| §1.0 row `dst_initialised_set` | CARRIED | §1.0 |
| §1.1 row `alloc_slot` | CARRIED | §1.1. The source's "U-T08" tag on the bound is dropped as provenance; the bound and its Block §2.3 reference stand |
| §1.1 row `fault_state_free` | CARRIED | §1.1 |
| §1.1 row `vec_exec_context` | CARRIED | §1.1 |
| §1.1 row `cflow_return_beat` | CARRIED | §1.1 |
| §1.1 row `cflow_return_fault` | CARRIED | §1.1 |
| §1.1 row `squash` | CARRIED | §1.1 |
| §1.2 row `create_vec_load` | CARRIED | §1.2 |
| §1.2 row `vrf_partial_write` | CARRIED | §1.2, including the offer/grant bound statements |
| §1.2 row VLQ uop completion mark | CARRIED | §1.2 |
| §1.2 row `dst_initialised_set` | CARRIED | §1.2 |
| §1.2 row truncation squash request | CARRIED | §1.2 |
| §1.2 row drop naming | CARRIED | §1.2 |
| §1.2 row `mb_free_count` | CARRIED | §1.2 |

### §2 Slot State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| State row `valid`, `tid`, `rob_idx`, `uop_idx` | CARRIED | §2 |
| State row `dest_vec_reg` | CARRIED | §2 |
| State row `seqnum` | CARRIED | §2 |
| State row shape fields (`nsLsElem` … `chunk_idx`) | CARRIED | §2 |
| State row `vl_eff` | CARRIED | §2 |
| State row `fs_idx` | CARRIED | §2 |
| State row `instr_fault_state` (fault-record table) | CARRIED | §2 |
| State row `old_vd` | CARRIED | §2 |
| State row `mask` | CARRIED | §2 |
| State row `has_exec_context` | CARRIED | §2 |
| State row `complete_pending` | CARRIED | §2 |
| State row `done` | CARRIED | §2 |
| State row `elem_valid` | CARRIED | §2 |
| State row `byte_arrived` | CARRIED | §2 |
| State row `dst_initialised` | CARRIED | §2 |
| State row fault fields (`fault_info`, `fault_elem`, `has_fault`) | CARRIED | §2 |
| State row `state_completion_q` | CARRIED | §2 |
| State row `state_vrf_write_q` | CARRIED | §2 |
| Paragraph: no gathered data array | CARRIED | §2 |
| Paragraph: Participation (normative) | CARRIED | §2 |
| Paragraph: `elem_valid` indexing under widening and narrowing | CARRIED | §2 |
| Storage totals: lead paragraph | CARRIED | §2 |
| Storage totals: table (5 rows, totals 11,261 / 4,157) | CARRIED | §2, carried verbatim |
| Storage totals: symbolic-fields paragraph | CARRIED | §2 |

### §3.1–§3.2

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.1 #1 stale filter | CARRIED | §3.1 #1, including the lifetime invariant |
| §3.1 #2 byte-key partial write | CARRIED | §3.1 #2, including both guards, the merge, and the arrival gate |
| §3.1 #3 re-write split (i)/(ii)/(iii) | CARRIED | §3.1 #3 |
| §3.1 #4 re-evaluate completion | CARRIED | §3.1 #4 |
| §3.2 #1 completion condition and vacuous case | CARRIED | §3.2 #1. The deferral bound is carried as a bound; its pool-drain derivation is compressed to the bound's supporting statements |
| §3.2 #2 (struck assembly item in the source) | CARRIED | §3.2 #2, as the functional statements only: no completion-time assembly, destination written on the arrival path, `vl_eff` slot-local. The strike history is not carried |
| §3.2 #3 clean completion | CARRIED | §3.2 #3, including the completion-time tail restore |
| §3.2 #4 exec-context precondition | CARRIED | §3.2 #4 |
| §3.2 #5 per-uop timing | CARRIED | §3.2 #5 |
| §3.2 #6 arbitration | CARRIED | §3.2 #6. The window bound and the progress statement are carried; the derivation is compressed |

### §3.3–§3.5

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.3 ¶1 mark predicate | CARRIED | §3.3 |
| §3.3 ¶2 mark effect, logical death, asynchronous free | CARRIED | §3.3 |
| §3.3 ¶3 early-pair settlement | CARRIED | §3.3 |
| §3.3 ¶4 truncation squash as a squash source | CARRIED | §3.3 |
| §3.3 ¶5 drop naming | CARRIED | §3.3 |
| §3.3 ¶6 fault record not freed in this pass | CARRIED | §3.3 |
| §3.4 #1 fault latch and fault-time re-initialisation | CARRIED | §3.4 #1 |
| §3.4 #2 trap at `fault_elem == e_first`, finality gate | CARRIED | §3.4 #2 |
| §3.4 #3 partial success, younger-sibling squash under `vta = 0` | CARRIED | §3.4 #3 |
| §3.4 #4 non-`fof` whole-uop trap | CARRIED | §3.4 #4 |
| §3.4 #5 faulted slot hold, recycle budget, grant gate | CARRIED | §3.4 #5. The budget bound is carried as a bound |
| §3.4 #5 closing progress paragraph (Q-44) | DROPPED-rationale | Its functional content — the bounded hold, faulted-first drain, no cap on the hold — is carried in §3.4 #5 and §3.2 #6 |
| §3.4 #6 faulting cflow sets no `elem_valid` | CARRIED | §3.4 #6 |
| §3.4 #6a `vl_new` carrier and fire-time guard | CARRIED | §3.4 #6a |
| §3.4 #6a closing final-value argument | DROPPED-rationale | The fire-time guard and the exactly-one-carrier statement are carried in §3.4 #6a |
| §3.4 #7 parked uop holds its VLQ entry | CARRIED | §3.4 #7 |
| §3.4 #8 no live value-equality hard error | CARRIED | §3.4 #8, as prohibitions. The ruling history is not carried |
| §3.5 introduction (resume re-issue) | CARRIED | §3.5 |
| §3.5 #1 no cflow, no access, `squashed = True` | CARRIED | §3.5 #1 |
| §3.5 #2 ready-bit re-arm | CARRIED | §3.5 #2 |
| §3.5 #3 ordinary-completion properties (i)/(ii)/(iii) | CARRIED | §3.5 #3. Test mentions in the source item are not carried; the tests are in the §6 map below |
| §3.5 #4 cross-references | CARRIED | §3.5 #4 |

### §4 Timing and §5 Simplifications / Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §4 row `alloc_slot` return | CARRIED | §4 |
| §4 row context visible | CARRIED | §4 |
| §4 row beat → bitmap | CARRIED | §4 |
| §4 row `vrf_partial_write` grant | CARRIED | §4 |
| §4 row clean completion → free + enqueue | CARRIED | §4 |
| §4 row record → fire | CARRIED | §4 |
| §4 row `squash` → mark | CARRIED | §4 |
| §4 row freed → re-allocatable | CARRIED | §4 |
| §5 bullet `vl_new` sideband transport | CARRIED | §5 |
| §5 bullet `sext`, narrowing legal | CARRIED | §5 |
| §5 bullet whole-chunk granularity | CARRIED | §5 |
| §5 bullet register-side MGU out of scope | CARRIED | §5 |
| §5 bullet no `VlMergeBufferSize` / `VsMergeBufferSize` split | CARRIED | §5 |
| §5 bullet out-of-scope list | CARRIED | §5 |

### §6 Test Obligations — test map (no test section in the twin)

| Source test row | Disposition | Twin sections whose statements the test verifies |
|---|---|---|
| `test_ooo_arrival.py` | TEST-MAPPED | §3.1 #1, #2, #3; §3.2 #1, #3 |
| `test_dst_initialised_consumer.py` | TEST-MAPPED | §2 (`dst_initialised`); §3.1 #2; §1.2 (`dst_initialised_set`) |
| `test_rewrite_mismatch_hard_error.py` | TEST-MAPPED | §3.1 #3; §3.4 #8 |
| `test_zero_participation.py` | TEST-MAPPED | §3.2 #1, #6; §3.5 |
| `test_mask.py` | TEST-MAPPED | §2 (Participation); §3.1 #2 |
| `test_unmasked_uop.py` | TEST-MAPPED | §0 (unmasked contract); §1.1 (`vec_exec_context`); §2 (`mask`) |
| `test_segment_participation.py` | TEST-MAPPED | §2 (Participation); §3.2 #1 |
| `test_tail.py` | TEST-MAPPED | §3.1 #2; §3.4 #3 |
| `test_vstart.py` | TEST-MAPPED | §2 (Participation); §3.1 #2 |
| `test_vstart_resume.py` | TEST-MAPPED | §3.5; §3.2 #1 |
| `test_first_fault.py` | TEST-MAPPED | §3.4 #1, #2, #3 |
| `test_first_fault_completed_sibling.py` | TEST-MAPPED | §3.4 #3; §3.3 |
| `test_multi_uop_vl_new.py` | TEST-MAPPED | §3.4 #3, #6a; §1.2 |
| `test_fault_record_lifecycle.py` | TEST-MAPPED | §2 (`instr_fault_state`); §1.1 (`alloc_slot`, `fault_state_free`) |
| `test_stale_arrival.py` | TEST-MAPPED | §3.1 #1; §3.4 #5 |
| `test_exec_context_merge.py` | TEST-MAPPED | §2 (`mask`, `old_vd`, `has_exec_context`); §3.1 #2; §3.2 #4 |
| `test_per_uop_writeback.py` | TEST-MAPPED | §0; §3.2 #3, #5 |
| `test_reverse_bank_map.py` | TEST-MAPPED | §1.1 (`cflow_return_beat`); §3.1 #2 |
| `test_vrf_partial_write.py` | TEST-MAPPED | §1.2 (`vrf_partial_write`); §3.1 #2 |
| `test_extension.py` | TEST-MAPPED | §2 (widening and narrowing); §3.1 #2; §5 |
| `test_whole_chunk.py` | TEST-MAPPED | §5; §3.4 #1, #4 |
| `test_squash.py` | TEST-MAPPED | §3.3 |
| `test_mark_drain.py` | TEST-MAPPED | §3.3; §4 |
| `test_w5_mark_payload.py` | TEST-MAPPED | §1.2 (VLQ mark); §3.2 #3 |
| `test_completion_arbitration.py` | TEST-MAPPED | §2 (`state_completion_q`); §3.2 #6 |
| `test_slot_release_at_last_writeback.py` | TEST-MAPPED | §3.2 #3; §1.2 (`mb_free_count`) |
| `test_faulted_slot_exception.py` | TEST-MAPPED | §3.4 #5; §3.2 #3 |
| `test_fault_window_guard.py` | TEST-MAPPED | §3.1 #2; §3.4 #1 |
| `test_elem_alignment_invariant.py` | TEST-MAPPED | §0 (alignment invariant); §3.1 #2 |
| `test_exec_context_producer.py` | TEST-MAPPED | §0 (one producer); §1.1 (`vec_exec_context`) |
| `test_alloc_backpressure.py` | TEST-MAPPED | §1.0; §1.1 (`alloc_slot`); §1.2 (`mb_free_count`) |
| `test_seqnum_passthrough.py` | TEST-MAPPED | §1.1 (`alloc_slot`); §2 (`seqnum`); §1.2 |

### §7 v1 Delta — provenance register

Every §7 unit is DROPPED-provenance. The register records struck forms and their replacements; each replacement's functional statement stands at its mechanism home in the twin, as noted.

| Source unit | Disposition | Mechanism home in the twin |
|---|---|---|
| Introduction paragraph (v1 has no vector path) | DROPPED-provenance | — |
| Superseded v2-draft mechanisms paragraph | DROPPED-provenance | §1.1, §2, §3.5 |
| G-35 table: gather array `data_bytes[VLENB]` struck | DROPPED-provenance | §2; §3.1 #2 |
| G-35 table: completion-time assembly struck | DROPPED-provenance | §3.2 #2 |
| G-35 table: `old_vd` as merge source struck | DROPPED-provenance | §2 (`old_vd`) |
| G-35 table: scatter-into-slot beat semantics struck | DROPPED-provenance | §3.1 #2 |
| G-35 table: `create_vec_load` `data` as data path struck | DROPPED-provenance | §1.2; §3.2 #3 |
| G-38 bullet (squash boundary is a ROB slot) | DROPPED-provenance | §1.1 (`squash`); §3.3 |
| Gate-2 table: beat payload / `elem_idx_inside_vd` struck | DROPPED-provenance | §3.1 #2 |
| Gate-2 table: `has_mask` flag struck | DROPPED-provenance | §0; §2 |
| Gate-2 table: per-beat `mask` field struck | DROPPED-provenance | §3.1 #2 |
| Gate-2 table: W5 mark payload `(tid, rob_idx)` struck | DROPPED-provenance | §1.2 |
| Gate-2 table: `flow_fault` channel name struck | DROPPED-provenance | §1.1; §3.4 |
| Gate-2 table: VectorLSQ as `vec_exec_context` producer struck | DROPPED-provenance | §0; §1.1 |
| Gate-2 table: arbitration by `rob_idx` alone struck | DROPPED-provenance | §3.2 #6 |
| Gate-2 table: "`uop_idx` implicit via `entry_id`" struck | DROPPED-provenance | §3.2 #6 |
| Gate-2 table: stale filter keyed on `rob_idx` struck | DROPPED-provenance | §3.1 #1 |
| Gate-2 table: "`rob_idx` filter makes the free safe" struck | DROPPED-provenance | §3.3 |
| Gate-2 table: masked-off arriving byte struck | DROPPED-provenance | §2; §3.1 #2 |
| Gate-2 table: "parked/failing uop" narrowed to park | DROPPED-provenance | §3.4 #7 |
| Gate-2 table: `e0 = vstart` struck | DROPPED-provenance | §3.4 #2 |
| R2 table: arrival-only completion trigger struck | DROPPED-provenance | §3.2 #1 |
| R2 amendment paragraph (store half registration) | DROPPED-provenance | — (another block's mechanism) |
| Grill table: `g-V6` tombstone | DROPPED-provenance | §3.5 |
| Grill table: `g-V7` tombstone | DROPPED-provenance | §3.4 #1 |
| Grill table: `g-V8` tombstone | DROPPED-provenance | §1.1; §2 |
| Grill table: `g-V9` tombstone | DROPPED-provenance | §3.4 #6a |
| Grill table: `g-V10` tombstone | DROPPED-provenance | §3.1 #3; §3.4 #8 |
| Grill table: `g-5` beat width | DROPPED-provenance | §1.1 (`cflow_return_beat`) |

### §8 Open Items — tombstone register

Every §8 unit is DROPPED-provenance. The register records closed rulings; each ruling's functional statement stands at its mechanism home in the twin, as noted.

| Source unit | Disposition | Mechanism home in the twin |
|---|---|---|
| Status line (return bounds derived) | DROPPED-provenance | §1.1 bounds stand as statements |
| Status line (no flag remains open) | DROPPED-provenance | — |
| Status paragraph (the grill closed the open list) | DROPPED-provenance | — |
| #1 below-`vstart` re-issue has no access | DROPPED-provenance | §3.5 |
| #2 min-faulted-element rule | DROPPED-provenance | §3.4 #1 |
| #3 `seqnum` pass-through | DROPPED-provenance | §1.1; §2 |
| #4 truncating uop only fires `vl_new` | DROPPED-provenance | §3.4 #6a |
| #5 re-write disagreement is a hard error | DROPPED-provenance | §3.1 #3; §3.4 #8 (in its landed structural / test-layer split form) |
| #6 `seqnum` upstream leg stated | DROPPED-provenance | §1.1 |
| #7 `g-5` tombstone, no text site | DROPPED-provenance | §1.1 (beat width) |
| #8 `alloc_slot` bound / `mb_free_count` admission | DROPPED-provenance | §1.1; §1.2 |
| #9 one context, `has_mask` deleted, unmasked all-ones | DROPPED-provenance | §0; §1.1; §2 |
| #10 losing candidate re-arbitrates, not dropped | DROPPED-provenance | §3.2 #3, #6 |
| Amendment note (C-F11 wording) | DROPPED-provenance | §3.4 #7 |
| #11 live check structural only | DROPPED-provenance | §3.1 #3 |
| #12 early pair settles at the uop | DROPPED-provenance | §1.2; §3.3 |
| #13 field and chunk terms in the participation formula | DROPPED-provenance | §1.1; §2; §3.2 #1 |
| #14 the `vrf_partial_write` port | DROPPED-provenance | §1.2 |
| #15 narrowing hard raise struck | DROPPED-provenance | §2; §5 |
| #16 write-queue depth and storage total | DROPPED-provenance | §2 |

### MergeBuffer totals

| Disposition | Units |
|---|---|
| CARRIED | 113 |
| TEST-MAPPED | 32 |
| DROPPED-provenance | 54 |
| DROPPED-rationale | 2 |
| **Total source units** | **201** |

## Block — `LSQv2_Block_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Parent spec line | CARRIED | Twin header block (short-name form) |
| Top spec line | CARRIED | Twin header block |
| Sibling specs line | CARRIED | Twin header block (short-name form) |
| gem5 reference line | DROPPED-provenance | — |
| XiangShan reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| "ADRs carried" line | DROPPED-provenance | — |
| "Superseded by this spec" line | DROPPED-provenance | — |
| "New ADRs required" line | DROPPED-provenance | — |
| Introduction paragraph (function, frozen interface, self-contained claim) | CARRIED | Twin introduction; the proof-discharge sentences in the source paragraph are provenance and are not carried |
| Plan-set blockquote: authority order | DROPPED-provenance | The governing-set rule is stated in the twin's requirements declaration |
| Plan-set blockquote: from-scratch rebuild, hard cutover | DROPPED-provenance | — |
| Plan-set blockquote: SUPERSEDED one-entry-per-uop bullet | DROPPED-provenance | Replacement carried at §0 I1 and §2.2 |
| Plan-set blockquote: VLEN derivation, `MaxFlowNum = VLEN/8` | CARRIED | §2.1 |
| Plan-set blockquote: XiangShan queue sizes | CARRIED | §2.2 |
| Plan-set blockquote: no Sbuffer, no O3↔PL2 wiring | CARRIED | §1 out-of-scope table; §9 scope statement |
| Plan-set blockquote: no LoadQueueUncache | CARRIED | §0 I11; §1 out-of-scope table |
| Plan-set blockquote: vector uop split at decode+rename | CARRIED | §3.5(a) |
| 2026-10-19 amendment blockquote (C-I02) | DROPPED-provenance | — |
| 2026-10-19 amendment blockquote (C-I06) | DROPPED-provenance | — |

### §0 Concepts and Invariants

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Status banner (C-E24) | DROPPED-provenance | Meta status surface; the statuses live at their own sites |
| Template Variant B declaration | DROPPED-provenance | Meta; the twin preserves source numbering, so no remapping note is needed |
| Reset behaviour paragraph | CARRIED | §0 |
| Concept row: Flow | CARRIED | §0 |
| Concept row: Cflow | CARRIED | §0 |
| Concept row: Uop (vector) | CARRIED | §0 |
| Concept row: `vl_eff` | CARRIED | §0 |
| Concept row: `sc_rec` | DROPPED-provenance | Dissolved mechanism; replacement facts are the VSQ entry's `sc_verdict_pending` bit (VSQ §2) and verdict-time reads (StoreUnit §3.4 #2) |
| Concept row: `nsLsElem` | CARRIED | §0 |
| Concept row: `psLsElem` | CARRIED | §0 |
| Concept row: `PSQCredits` | CARRIED | §0 |
| Concept row: VSQ id (age key) | CARRIED | §0 |
| Concept row: `uop_id` | CARRIED | §0 |
| Concept row: `allValid` | CARRIED | §0 |
| Concept row: `addrValid` | CARRIED | §0 |
| Concept row: `dataValid` | CARRIED | §0 |
| Concept row: `sta_done` | CARRIED | §0 |
| Concept row: `cflow-resident` / `raw-check-complete` | CARRIED | §0 |
| Concept row: `sq_phys_idx` | CARRIED | §0 |
| Concept row: `sq_snap` (incl. the `vsq_snap` split) | CARRIED | §0 |
| Concept row: Reservation pointers | CARRIED | §0 |
| Concept row: VSQ-id frontiers | CARRIED | §0 |
| Concept row: `st_addr_ready` | CARRIED | §0 |
| Concept row: `drained` | CARRIED | §0 |
| Concept row: `visibility` | CARRIED | §0 |
| Concept row: `retire_ready` | CARRIED | §0 |
| Concept row: `data_ready` | CARRIED | §0 |
| Concept row: R1-amended | CARRIED | §0 |
| Concept row: STRUCK ORB row | DROPPED-provenance | Replacement = PSQ-full search + NSQ replay (PSQ §3.1; Parent §3.6), carried in the NSQ row and §0 I-items |
| Concept row: NSQ | CARRIED | §0 |
| Concept row: `ld_wb_ptr` | CARRIED | §0 |
| Concept row: `released` | CARRIED | §0 |
| Concept row: `memoryType` | CARRIED | §0 |
| Concept row: Merge-buffer slot | CARRIED | §0 |
| Concept row: Cross-line scalar store | CARRIED | §0 |
| Concept row: `is_before` / `is_not_before` / `is_after` | CARRIED | §0 |
| Concept row: Space | CARRIED | §0 |
| Concept row: `canWB` | CARRIED | §0 |
| Concept row: vstart (three-case) | CARRIED | §0 |
| SUPERSEDED row: credit metering | DROPPED-provenance | Replacement carried at §0 I1 and §2.2 |
| SUPERSEDED row: per-uop VLQ/VSQ entries | DROPPED-provenance | Replacement carried at §0 I1 |
| Amendment note (C-E10…C-E15) | DROPPED-provenance | — |
| Amendment note (C-E07) | DROPPED-provenance | The strictly-stronger statement is carried in the `visibility` row |
| Amendment note (C-E05) | DROPPED-provenance | The all-store scope is carried in §0 I1 |
| Amendment note (C-I01) | DROPPED-provenance | — |
| Amendment note (C-E08) | DROPPED-provenance | The home split is carried in the I18 unit |
| I1 (per-uop allocation + credit reservation), incl. its Check clause | CARRIED | §0 I1 |
| I2 (VLEN derivation), incl. Check | CARRIED | §0 I2 |
| I3 (memoryType), incl. Check | CARRIED | §0 I3 |
| I4 (post-commit per-uop drain), incl. Check | CARRIED | §0 I4 |
| I5 (one call per interface per cycle), incl. Check | CARRIED | §0 I5 |
| I6 (determinism), incl. Check | CARRIED | §0 I6 |
| I7 (v1 delta), incl. Check | DROPPED-provenance | — (removed 2026-12-06 by the 2nd-round fix batch; disposition corrected 2026-12-06, repair batch) |
| I8 (red tests first), incl. Check and STATUS | CARRIED | §0 I8; the PENDING status is a functional fact for implementers and is carried |
| I9 (vector boundary), incl. Check | CARRIED | §0 I9 |
| I10 (no Sbuffer), incl. Check | CARRIED | §0 I10 |
| I11 (no Uncache queue; IO/device head-hold), incl. Check | CARRIED | §0 I11 |
| I12 (LRQ generation-side backpressure), incl. Check | CARRIED | §0 I12 |
| I13 (train/lookup index identity), incl. Check | CARRIED | §0 I13 |
| I14 (older-result preservation, RAR), incl. Check | CARRIED | §0 I14 |
| I15 (static flow count), incl. Check | CARRIED | §0 I15 |
| I16 (intra-uop match guard), incl. Check | CARRIED | §0 I16 |
| I17 (VSQ-id ordering frontiers), incl. Check | CARRIED | §0 I17 |
| I18 (visibility condition), incl. Check | CARRIED | §0 I18 |
| I19 (INV-RECOVER), incl. Check | CARRIED | §0 I19 |
| I20 (clear-at-admission doctrine), incl. Check | CARRIED | §0 I20 |

### §1 Scope and Role

| Source unit | Disposition | Twin location / note |
|---|---|---|
| In-scope paragraph | CARRIED | §1 |
| Out-of-scope row: Sbuffer | CARRIED | §1 |
| Out-of-scope row: O3↔PL2 wiring | CARRIED | §1 |
| Out-of-scope row: LoadQueueUncache | CARRIED | §1 |
| Out-of-scope row: IO/device ordering IN / bus side effects | CARRIED | §1 |
| Out-of-scope row: `HybridUnit` | CARRIED | §1 |
| Out-of-scope row: WPU / LWT / LVP / LAP / memory rename | CARRIED | §1 |
| Out-of-scope row: LRQ cooldown and special mode | CARRIED | §1 |
| Out-of-scope row: 13-cause replay vector, `C_BC`/`C_DR` | CARRIED | §1 |
| Out-of-scope row: data prefetch, MSHR, bank arbitration | CARRIED | §1 |
| Out-of-scope row: AtomicsUnit bypass path | CARRIED | §1 |
| Out-of-scope row: CBO state machines beyond store-as-CBO | CARRIED | §1 |
| Out-of-scope row: PMP | CARRIED | §1 |
| Out-of-scope row: NC write-combining | CARRIED | §1 |
| Out-of-scope row: vector unaligned / misaligned support | CARRIED | §1 |
| Replay-cause mnemonic gloss | CARRIED | §1 |

### §2 Parameters and Configuration

Notation rows of the §2 tables are carried character-for-character; the ledger groups them by table and names the prose-bearing rows individually.

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §2 lead paragraph ("one width home") | CARRIED | §2 |
| Width table: all width rows (notation) | CARRIED | §2 width table |
| Width table: `VsIdxW` deprecated-alias row | DROPPED-provenance | Tombstone; the live width is the `SQIdxW` row |
| Width table: struck ORB-width row | DROPPED-provenance | Replacement = the per-slot invalidated flag (PSQ §2) |
| Width table: REMOVED epoch-width row | DROPPED-provenance | Replacement = per-entry serialization (LRQ §3.6) |
| Note: commitWidth configurability | CARRIED | §2 notes |
| Note: RollbackGroupSize | DROPPED-provenance | The functional residue — no such constant exists in v2 — is stated at RAW |
| Note: `is_frag1` (load-side selector; store-side presents-0 rule) | CARRIED | §2 notes |
| Note: naming (L4 spellings) | CARRIED | §2 notes |
| §2.1 Vector geometry: lead + geometry table (notation) | CARRIED | §2.1 |
| §2.1 SUPERSEDED forwarding-coordinate row | DROPPED-provenance | — |
| §2.2 Queue capacities table (notation) | CARRIED | §2.2 |
| §2.2 shared-queue restatement | CARRIED | §2.2 |
| §2.2 VLEN tier table (notation) | CARRIED | §2.2 |
| §2.2 note: what the tier table does and does not claim | CARRIED | §2.2 |
| §2.3 Ports table (notation) | CARRIED | §2.3 |
| §2.3 costing paragraph | CARRIED | §2.3 |
| §2.4 Minimal parity configuration | CARRIED | §2.4 |
| §2.4a Multi-thread configuration (partitions, legal-N lists, widths, arbitration) | CARRIED | §2.4a |
| §2.5 PMA injection surface | CARRIED | §2.5 |
| §2.6 Validation constraints (bullet set) | CARRIED | §2.6 |

### §3 External Interface Contract

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3 lead (frozen v1 + extensions E1–E4) | CARRIED | §3 |
| §3.1 Frozen v1 ports: port table (signatures notation; prose cells compressed) | CARRIED | §3.1 |
| §3.1 frozens paragraph | CARRIED | §3.1 |
| §3.1 retire-key / seqnum-ban / CBO-FENCE / vector-port notes | CARRIED | §3.1 |
| §3.2 E1 snoop/release | CARRIED | §3.2 |
| §3.2 RAR lifetime paragraph | CARRIED | §3.2 |
| §3.3 E2 | CARRIED | §3.3 |
| §3.4 E3 | CARRIED | §3.4 |
| §3.5(a) `VecLSQUop` code block | CARRIED | §3.5(a), character-for-character (see the report's J-VecLSQUop: the block's comments carry provenance tokens) |
| §3.5(a) assumptions 1–4 | CARRIED | §3.5(a) |
| §3.5(a) execute-port table | CARRIED | §3.5(a) |
| §3.5(a) `old_vd` / shape / `mb_index` prose | CARRIED | §3.5(a) |
| §3.5(b) `vldout` channel, incl. the `squashed` two-carrier definition | CARRIED | §3.5(b) |
| §3.5(c) VStd producer | CARRIED | §3.5(c) |
| §3.5(d) dispatch echo | CARRIED | §3.5(d) |
| §3.6 Free interfaces: `amo_old_value`, `vec_exec_context`, `set_store_delivery_done` | CARRIED | §3.6 |
| §3.6 publication table + per-frontier consumers | CARRIED | §3.6 |
| §3.6 `data_ready` full statement | CARRIED | §3.6 |
| §3.6 `retire_ready` settled escape | CARRIED | §3.6 |
| §3.6 `tlb_walk_done` split | CARRIED | §3.6 |
| §3.6 ordering-marks table | CARRIED | §3.6 |
| §3.6 `retire_ready` consumer + barrier hold | CARRIED | §3.6 |
| §3.6 `st_data_ready_vec` retirement | CARRIED | §3.6 |
| §3.6 visibility consumers + violation register + head priority + NSQ | CARRIED | §3.6 |
| §3.7 Authority order and future consequences | SPLIT: future consequences CARRIED; authority order DROPPED-provenance (removed 2026-12-06) | §3.7 |
| §3.8 Async fault record output (tuple, attribution, emission, return path, boundary) | CARRIED | §3.8 |

### §4 Sub-block Map

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Delegation note | CARRIED | §4 |
| Sub-block map table (15 rows) | CARRIED | §4; File column in short-name form |
| Code / tests lines | CARRIED | §4 |
| Test-plan deferral note | CARRIED | §4 |

### §5 memoryType

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §5.1 Encoding table (notation) + predicates | CARRIED | §5.1 |
| §5.2 `classify()` code block | CARRIED | §5.2, character-for-character |
| §5.2 no-PTE path + precedence | CARRIED | §5.2 |
| §5.3 Propagation paragraph | CARRIED | §5.3 |
| §5.3 per-spec slices table | CARRIED | §5.3 |
| §5.3 head-hold note | CARRIED | §5.3 |
| §5.3 out-of-scope line | CARRIED | §5.3 |

### §6 End-to-end Flows

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Delegation note (FSM homes) | CARRIED | §6 |
| §6.1 Scalar load, steps 1–6 | CARRIED | §6.1 |
| §6.2 Scalar store, steps 1–6 | CARRIED | §6.2 |
| §6.3 LR/SC / AMO: AMO-DRAIN + deadlock argument | CARRIED | §6.3 |
| §6.3 RMW hook | CARRIED | §6.3 |
| §6.3 AMO/SC `set_executed` non-coincidence proof | DROPPED-rationale | The bound itself (≤ 5 calls per cycle) is carried at §6.3; the proof is a derivation |
| §6.3a LR/SC reservation contract summary (five bullets) | CARRIED | §6.3a |
| §6.4 Vector load uop, steps 1–5 | CARRIED | §6.4 |
| §6.4a Vector store uop, steps 1–5 | CARRIED | §6.4a |
| §6.4a zero-participation exclusion note | CARRIED | §6.4a |
| §6.4a partial-drain rejection | CARRIED | §6.4a |
| §6.5 Fence & non-spec placeholders | CARRIED | §6.5 |
| §6.6 Squash / redirect (ROB-slot boundary, range arguments, mark-and-drain, owner conjunct) | CARRIED | §6.6 |
| §6.7 TLBI stale-on-entry | CARRIED | §6.7 |

### §9 CL Modeling Conventions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Conventions table: state mutation | CARRIED | §9 |
| Conventions table: ordering | CARRIED | §9 |
| Conventions table: calls | CARRIED | §9 |
| Conventions table: backward bus | CARRIED | §9 |
| Conventions table: squash | CARRIED | §9 |
| Conventions table: prefix walk | CARRIED | §9 |
| Conventions table: widths | CARRIED | §9 |
| Conventions table: tests | CARRIED | §9 |
| Conventions table: external dependencies (list of 10) | CARRIED | §9 |
| Conventions table: assumptions register | CARRIED | §9 |
| Scope statement | CARRIED | §9 |
| §9.1 Cross-file port index | CARRIED | §9.1; File column in short-name form |

### §7 Validation and Cutover Gate — test map (no test section in the twin)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Census preamble | DROPPED-provenance | Meta; the gate counts live with the gates |
| Census appendix (U-T01) | DROPPED-provenance | Meta |
| Parity suite bullet | TEST-MAPPED | Verifies §2.2, §2.4, §6 |
| Vector bullet (one test file for each addressing mode) | TEST-MAPPED | Verifies §2.1, §3.5, §6.4, §6.4a |
| §20 G-series obligation bullets (35 bullets: G-8, G-10 – G-16, G-18 – G-20, G-22 – G-24, G-26, G-27, G-29, G-31, G-33 – G-49 as listed in the source) | TEST-MAPPED | 33 bullets; each names the twin sections whose statements it verifies (§0, §2.6, §3.1 – §3.6, §6 as cited in the bullet) |
| §20 G-25 obligation bullet (STRUCK) | DROPPED-provenance | Tombstone; replacement = NSQ replay / PSQ-full search (§0 NSQ row; §3.6) |
| §20 G-32 obligation bullet (MOOT) | DROPPED-provenance | Tombstone |
| W0 frozen-port contract bullet | TEST-MAPPED | Verifies §3.1 |
| ADR 0043 mechanisms bullet | TEST-MAPPED | Verifies §0, §2.2, §3.5, §6 |
| Gate-2 rulings bullet (R1 – R4 / C1-2 / H1 / H4) | TEST-MAPPED | Verifies §0, §3.6, §6.2 |
| g-21 frontier-monotonicity proof (8 units: the walk, Lemma F, the stale window, the victim-exclusion lemma, `resp_frontier`'s lifecycle, the settled escape, the squash re-base, clause (d)) | DROPPED-rationale | A proof, not a requirement; the frontier definitions it proves about are carried at §0 and §3.6, and its obligation bullet is TEST-MAPPED above |
| §17 sizing + flag-closure obligations bullet | TEST-MAPPED | Verifies §2.2, §2.3 |
| `test_redirect_key.py` bullet | TEST-MAPPED | Verifies §3.1, §6.6 |
| memoryType bullet | TEST-MAPPED | Verifies §5 |
| RAR bullet | TEST-MAPPED | Verifies §0 I14, §3.2 |
| Perf window bullet | TEST-MAPPED | Report-only; verifies no twin statement |
| Seqnum ban bullet | TEST-MAPPED | Verifies §3.1 |
| Gate-2 review sweeps bullet (a) – (g) | TEST-MAPPED | Verifies §0, §2, §3, §9 set-wide |
| Metrics bullet | TEST-MAPPED | Verifies no twin statement (observability list) |
| Cutover gate bullet | TEST-MAPPED | Verifies §2.4, §7's own parity/config statements as mapped above |
| Hygiene bullet | TEST-MAPPED | Verifies §0 I6 |

### §8 v1 Delta and Retirement — provenance register

The third column gives the mechanism home in the twin for any mechanism the register row records.

| Source unit | Disposition | Mechanism home in the twin |
|---|---|---|
| Status preamble | DROPPED-provenance | — |
| Reading guide (nine tables) | DROPPED-provenance | — |
| Tables (1) – (9): v1 delta/retirement rows; §12 R1 – R4 rows; §15 R1 – R5 rows; §16/§17 [g-*] rows; §13 R5/R6 rows; superseded-v2-draft prose + Struck/Replaced-by table; §14 G-1 – G-13 rows; §20 grill rows (M1 – M6 and residue); §11/§18/§19 rows (87 register rows in total) | DROPPED-provenance | The live mechanisms the rows record are carried at §0 (concept rows and I1 – I20), §2, §3.1 – §3.8, §5, and §6.1 – §6.7, as each row's subject names |

### Block totals

| Disposition | Units |
|---|---|
| CARRIED | 160 |
| TEST-MAPPED | 48 |
| DROPPED-provenance | 119 |
| DROPPED-rationale | 9 |
| **Total source units** | **336** |

Grouped entries: the §2 notation tables and the §3.1 port table are counted as one unit per table in this fragment's §2/§3 sections, with their prose-bearing rows named individually; the §8 register is counted by its row total (87) in one grouped entry. All other sections are one entry per source unit.

## Parent — `LSQv2_LSQParentCL_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title, version tags removed |
| Parent-spec line (Block §0/§3/§4 inclusion) | CARRIED | Twin header block, short-name form |
| Reference lines (v1 file, XS files, gem5 `lsq.hh`/`lsq.cc`) | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| "ADRs carried" banner | DROPPED-provenance | The decisions stand as statements in twin §0 |
| Dated amendment note in the header | DROPPED-provenance | — |
| Introduction ¶ (instantiation, ownership list) | CARRIED | Twin introduction ¶1 |
| Introduction ¶ (shared vocabulary, `cflow`, VSQ id, predicates) | CARRIED | Twin introduction ¶2 |
| Struck ORB-array passage in the introduction | DROPPED-provenance | The live residue, `ORBSize` as the over-reserve depth parameter, is carried at twin §3.1 #2 |

### §0 Decisions (10 bullets)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant declaration and clean-room cutover | CARRIED | §0 |
| One VSQ/VLQ entry per uop, `nsLsElem` credits at the admission edge (I1) | CARRIED | §0 |
| Squash granularity and frontier-range cancel | CARRIED | §0 |
| D-1=B, `rob_idx` never names a uop | CARRIED | §0 |
| I5 one call per interface per cycle | CARRIED | §0 |
| Four-condition store retire rule | CARRIED | §0 |
| `squash ∩ canWB = ∅` | CARRIED | §0 |
| `violation_signal` kinds, sticky with ack | CARRIED | §0 |
| FENCE and aq-load anchor placement | CARRIED | §0 |
| V10 E4 entry, cflow computation homes | CARRIED | §0 |
| TLBI stale-on-entry, `tlbi_sync_comp` aggregate | CARRIED | §0 |
| Ruling-authority bullet (decision provenance) | DROPPED-provenance | — |

### §1.1 Lead and layering

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (symbolic widths, Block §3.1 ports not restated) | CARRIED | §1 lead |
| CalleeIfcCL buffering into `pending_*`, CallerIfcCL from `@update_once` | CARRIED | §1 lead |
| `snoop_resp` combinational exception | CARRIED | §1 lead |

### §1.2a Read mesh (scope note + rows 1–19 in source numbering)

The source numbers its rows (1)–(19) inside prose notes; the twin carries the source numbering. Row (3) is not carried, so the twin's numbering has a gap at 3. The two `rob_head` rows are separate rows, (5) and (6).

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Scope note (parent's own reads are not cross-child reads) | CARRIED | §1.2a lead |
| Row (1) pending table Q-5′ | CARRIED | §1.2a row 1 |
| Row (2) committed-redirect register | CARRIED | §1.2a row 2 |
| Row (3) `reader_guard` | DROPPED-provenance | The mechanism is deleted with no live owner, setter, clearer, or consumer. The row's routing clarification is functional and is carried at §1.2a closing paragraph: routing is by `tlb_hint` and `cflow_hint`, a tag is never a routing key, no tag field names a generation |
| Row (4) six VSQ-id frontiers | CARRIED | §1.2a row 4 |
| Row (5) `rob_head` to LoadUnit C_SO | CARRIED | §1.2a row 5 |
| Row (6) `rob_head` to VSQ retire walk | CARRIED | §1.2a row 6 |
| Row (7) `sq_empty[tid]` to LRQ wakes | CARRIED | §1.2a row 7 |
| Row (8) `translate_result` fan-out and `tlb_hint` match | CARRIED | §1.2a row 8 |
| Row (9) `tlb_walk_done[tid]` level and re-arm | CARRIED | §1.2a row 9 |
| Row (10) `ld_wb_ptr` routing | CARRIED | §1.2a row 10 |
| Row (11) `st_addr_ready` to RAW §1.3 | CARRIED | §1.2a row 11 |
| Row (12) PSQ `free_credits` admission read | CARRIED | §1.2a row 12 |
| Row (13) SSIT and LFST tables | CARRIED | §1.2a row 13 |
| Row (14) `age_matrix(a, b)` ownership | CARRIED | §1.2a row 14 |
| Row (15) `rar_full` | CARRIED | §1.2a row 15 |
| Row (16) `raw_full` | CARRIED | §1.2a row 16 |
| Row (17) `stale_count[tid]` / `has_stale[tid]` | CARRIED | §1.2a row 17 |
| Row (18) `vsq_free`, `empty`, `recovering` | CARRIED | §1.2a row 18 |
| Row (19) `lq_free_edge(lq_idx)` condition | CARRIED | §1.2a row 19 |

### §1.2b Wiring table (60 rows)

Each W row is one source unit. Payload notation is carried character-for-character in the twin §1.2 table. Ruling tags, dates, and amendment notes inside row prose are stripped as provenance in every row; the disposition below records the row's functional content only.

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Census preamble (row history, amendment log, gate seam notes) | DROPPED-provenance | The functional residue is carried at twin §1.2 lead: 60 rows, the owner `tid` as the first field of each element tuple, the `element.tid == entry.tid` assert, one call per port per cycle, and the two no-row parent-internal calls |
| W1a `enq_alloc` | CARRIED | §1.2b W1a |
| W1b `enq_alloc` (VLQ) | CARRIED | §1.2b W1b |
| W1c `check_inst` | CARRIED | §1.2b W1c |
| W1d `alloc_store` | CARRIED | §1.2b W1d |
| W1e `accept_vec_uop` | CARRIED | §1.2b W1e |
| W1f `reserve_credits` | CARRIED | §1.2b W1f |
| W1g `iq_dispatch_echo` | CARRIED | §1.2b W1g |
| W2 execute calls | CARRIED | §1.2b W2 |
| W2a `vec_exec_context` | CARRIED | §1.2b W2a |
| W3 s2 calls | CARRIED | §1.2b W3 |
| W4 STA s1 calls | CARRIED | §1.2b W4 |
| W5 `mark_committed` | CARRIED | §1.2b W5 |
| W6a `generation_alloc` | CARRIED | §1.2b W6a |
| W6b `enqueue` | CARRIED | §1.2b W6b |
| W7 `violation` training call | CARRIED | §1.2b W7 |
| W8 `violation_signal` | CARRIED | §1.2b W8 |
| W9 class-pending arbiter (non-port) | CARRIED | §1.2b W9 |
| W10 `dcache_store_pa_req` | CARRIED | §1.2b W10 |
| W11 D-Cache response routing | CARRIED | §1.2b W11 |
| W12 commit router | CARRIED | §1.2b W12 |
| W13 squash fan-out | CARRIED | §1.2b W13 |
| W14 `mdp_wakeup` | CARRIED | §1.2b W14 |
| W15 MergeBuffer to WriteBack | CARRIED | §1.2b W15 |
| W16 TLBI router | CARRIED | §1.2b W16. The row's epoch and generation-tag history is DROPPED-provenance; the live mark, slot-flag, drop, and aggregate statements are carried |
| W17 status aggregator (non-port) | CARRIED | §1.2b W17 |
| W18 `amo_old_value` | CARRIED | §1.2b W18 |
| W18a pending-table latch edge | CARRIED | §1.2b W18a |
| W18b pending-table read edge (non-port) | CARRIED | §1.2b W18b |
| W19 `set_executed` | CARRIED | §1.2b W19 |
| W19b `set_store_delivery_done` | CARRIED | §1.2b W19b |
| W20 `uop_drained` | CARRIED | §1.2b W20 |
| W4a `translate_req` re-issue | CARRIED | §1.2b W4a |
| W4b site-3 `store_addr_writeback` | CARRIED | §1.2b W4b |
| W21 identity seam (non-port) | CARRIED | §1.2b W21. The row's status and deletion-warning prose is DROPPED-provenance; the mechanism statements are carried |
| W22 `dst_initialised_set` | CARRIED | §1.2b W22 |
| W23 `fu_real_complete` mask | CARRIED | §1.2b W23 |
| W24 `write_data` | CARRIED | §1.2b W24 |
| W25 `kill_cflow` | CARRIED | §1.2b W25 |
| W26 `revoke` | CARRIED | §1.2b W26 |
| W27 `alloc_tlb_txn` | CARRIED | §1.2b W27 |
| W28 `set_reservation` | CARRIED | §1.2b W28 |
| W29 `lrq_reissue` | CARRIED | §1.2b W29 |
| W31 `alloc_slot` | CARRIED | §1.2b W31 |
| W32 cflow return beat and fault | CARRIED | §1.2b W32 |
| W33 `replay_notify` (non-port) | CARRIED | §1.2b W33. The row's gate and census meta paragraphs are DROPPED-provenance; payload and function are carried |
| W34 `replay_free` | CARRIED | §1.2b W34. The row's census meta paragraph is DROPPED-provenance; payload and function are carried |
| W35 `write_resolved_addr` | CARRIED | §1.2b W35 |
| W36 `set_resp_pending` | CARRIED | §1.2b W36 |
| W37 `clear_resp_pending` | CARRIED | §1.2b W37 |
| W38 `release_amo_hold` | CARRIED | §1.2b W38 |
| W39 `dcache_echo_issued` | CARRIED | §1.2b W39 |
| W40 `dcache_echo_landed` | CARRIED | §1.2b W40 |
| W41 `excl_in_flight` set and clear (non-port) | CARRIED | §1.2b W41 |
| W42 `nc_sc_verdict` | CARRIED | §1.2b W42 |
| W43 `tlb_echo_issued` | CARRIED | §1.2b W43 |
| W44 `tlb_echo_landed` | CARRIED | §1.2b W44 |
| W45 `clear_sc_verdict_pending` | CARRIED | §1.2b W45 |
| W46 `fault_state_free` | CARRIED | §1.2b W46 |
| W47 `mark_dest_release_pending` | CARRIED | §1.2b W47 |
| W48 `dest_release_push` (non-port) | CARRIED | §1.2b W48 |
| W3 note, the nine reader-guard site enumeration | DROPPED-provenance | History of a deleted interlock; no live mechanism. Mechanism home: none, the interlock is deleted |

### §1.3 External outputs

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Parent fires every CallerIfcCL row, child bridge rule | CARRIED | §1.3 |
| Output list (notation) | CARRIED | §1.3 |
| `translate_req` bundled port, dedicated lanes, no stamp, `DTLBPorts` census | CARRIED | §1.3 |

### §2 State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `state_recovery[tid]` row | CARRIED | §2 |
| Deleted phase-countdown row | DROPPED-provenance | Tombstone; mechanism home is §4.2, the one-cycle mark pass |
| `state_stores_to_wb[tid]` row | CARRIED | §2 |
| `state_free_lq[tid]` / `state_free_sq[tid]` row, looser-minimum publication | CARRIED | §2 |
| Deleted PSQCredits row | DROPPED-provenance | Tombstone; the live content is carried at §1.2a row 12 and §3.1: the parent holds no credit counter, and every mutator is PSQ-side |
| `state_nsq` row | CARRIED | §2 |
| `state_redirect_rob_idx[tid]` row | CARRIED | §2 |
| `state_pending_lq[tid][lq_idx]` row | CARRIED | §2 |
| Deleted epoch row | DROPPED-provenance | Tombstone; the live content is carried at §2 closing: no epoch counter exists, freshness is structural |
| `excl_in_flight[tid]` row, with the orphan clear | CARRIED | §2 |
| `state_violation_hold[tid]` row | CARRIED | §2 |
| `pending_*` row | CARRIED | §2 |
| Closing paragraph (no queue state, age-matrix ownership, mutation discipline) | CARRIED | §2 closing paragraphs |

### §3.1 Dispatch and admission

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 scalar inserts, 2-credit take, STA release | CARRIED | §3.1 #1 |
| #1b placeholders | CARRIED | §3.1 #1b |
| #2 store-uop admission conjunction, running `avail`, pointer advance, global counter, over-reserve threshold | CARRIED | §3.1 #2 |
| #2 load-uop gate | CARRIED | §3.1 #2 (load uops) |
| #2 participation item | CARRIED | §3.1 #2 (participation). The item is a home assignment only; the formula stays at LoadUnit §3.1a #1 |
| #3 capacity, `rdy()`, hard raise | CARRIED | §3.1 #3 |
| #4 combinational index return | CARRIED | §3.1 #4 |

### §3.2 Squash fan-out

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Preamble (mark-and-drain, one emission, orders as delivery targets, canonical spelling, callee spellings) | CARRIED | §3.2 lead |
| Boundary-key statement (ROB slot, extended `rob_idx`, sidebands, start source, key spaces) | CARRIED | §3.2 lead |
| Per-order prose bullets, orders 1–8c | CARRIED | §3.2 table rows and lead. Each bullet's functional content is carried in its table row |
| Contract table order 1 VLQ | CARRIED | §3.2 order 1 |
| Contract table order 2 VSQ | CARRIED | §3.2 order 2 |
| Contract table order 3 PSQ, with the cancel-return computation | CARRIED | §3.2 order 3 |
| Contract table order 3b LoadUnit | CARRIED | §3.2 order 3b |
| Contract table order 3c StoreUnit | CARRIED | §3.2 order 3c |
| Contract table order 4 RAR and RAW | CARRIED | §3.2 order 4 |
| Contract table order 5 LRQ, with the held-entry mark | CARRIED | §3.2 order 5 |
| Contract table order 6 MergeBuffer | CARRIED | §3.2 order 6 |
| Contract table order 7 VectorLSQ | CARRIED | §3.2 order 7 |
| Contract table order 7b NSQ | CARRIED | §3.2 order 7b |
| Contract table order 7c pending table | CARRIED | §3.2 order 7c |
| Contract table order 7d `excl_in_flight` | CARRIED | §3.2 order 7d |
| Contract table order 8 StoreSetCL, with the PAR-23 name seam | CARRIED | §3.2 order 8. The seam is carried as a naming statement: the payload is the same, no rename occurs |
| Contract table order 8b `free_store` | CARRIED | §3.2 order 8b |
| Contract table order 8c `cancel_return` | CARRIED | §3.2 order 8c |
| Contract-home sentence | CARRIED | §3.2, after the table |
| Closing paragraph (compensating `fu_real_complete`, `boundary_pos` None, mark-not-free, side effects at the mark) | CARRIED | §3.2 closing |

### §3.3 Commit routing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `commit_loads` advisory watermark, `seqnum` echo | CARRIED | §3.3 |
| Commit-gated load retire, diversion report, deferred destination release | CARRIED | §3.3 |
| `commit_stores` retire walk and `set_can_wb` | CARRIED | §3.3 |
| `nonSpecInstReady` placeholder routing, SC branch, idempotent walk | CARRIED | §3.3 |
| Struck `sc_released` route narrative | DROPPED-provenance | The live content is carried positively at §3.3 closing: the SC release path is `barrier_processed` plus the `sc_verdict_pending` bit only |
| R1 head-early drain cross-reference | CARRIED | §3.3 closing |

### §3.4 Status aggregation and publication table

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Lead paragraph (`bc_contribution` fields, refusal contract, ordering constraints) | CARRIED | §3.4 lead |
| Commit-gate paragraph | CARRIED | §3.4 |
| Gate-read-path paragraph | CARRIED | §3.4 |
| Publication-table introduction (per tid, mesh reads, six frontiers, skip term) | CARRIED | §3.4 |
| Row `st_addr_ready_frontier` | CARRIED | §3.4 table |
| Row `drain_frontier` | CARRIED | §3.4 table |
| Row `visibility_frontier` | CARRIED | §3.4 table. The row's supersession narrative is DROPPED-provenance; the consumer list and condition cite are carried |
| Row `retire_ready_frontier` | CARRIED | §3.4 table |
| Row `psq_cmt_ptr` | CARRIED | §3.4 table |
| Row `psq_resv_ptr` | CARRIED | §3.4 table |
| Row `data_ready_frontier` | CARRIED | §3.4 table. The row's scope caveat about Block-owned inference is DROPPED-provenance; the consumer, condition cite, and wake form are carried |
| Row `resp_frontier` | CARRIED | §3.4 table |
| Row `rob_head` | CARRIED | §3.4 table |
| Row `sc_verdict_pending[tid]` | CARRIED | §3.4 table |
| Row `nc_sc_held_dests[tid]`, with the load-side skip-and-release companion | CARRIED | §3.4 table |
| Row carrier (i) `translate_result` / `tlb_hint_id` | CARRIED | §3.4 table |
| Row carrier (ii) | DROPPED-provenance | Deleted tombstone row. The live content is carried at §1.2a row 9, §1.2b W16, and LRQ §3.6: re-arm on the mark, per-entry serialisation, no stamp |
| Row `mb_free_count` | CARRIED | §3.4 table |
| Row `sq_empty[tid]` | CARRIED | §3.4 table |
| Row `cflow-resident` / `raw-check-complete` | CARRIED | §3.4 table |
| Retired `st_data_ready_vec` row | DROPPED-provenance | Dead name with no consumer. No mechanism home exists |
| Settled paragraph, the zero-participation-store rule home | CARRIED | §3.4 closing |

### §3.5 Violation arbitration

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Introduction (shared sticky port, one payload register, class-pending bits) | CARRIED | §3.5 lead |
| Rule 1 detectors never drop | CARRIED | §3.5 rule 1 |
| Rule 2 RAW over RAR priority, held loser | CARRIED | §3.5 rule 2 |
| Rule 3 covered retry, held retry, RAR×RAR oldest load | CARRIED | §3.5 rule 3 |
| Rule 4 training per presented payload, breaker exception | CARRIED | §3.5 rule 4 |
| Rule 5 frozen port untouched | CARRIED | §3.5 rule 5 |
| Rule 6 breaker class exemption | CARRIED | §3.5 rule 6 |
| Breaker paragraph (LRQ request, W8 form, Commit receipt) | CARRIED | §3.5 closing |

### §3.6 The NSQ

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Introduction (holder creation, shared instance, release, replay form) | CARRIED | §3.6 lead |
| Closure block before rule 0 (decision narrative) | DROPPED-provenance | Mechanism home is §3.6 rule 0 |
| Rule 0 WAIT-BEHIND, with the convoy consequence | CARRIED | §3.6 rule 0 |
| Rule 0 bound derivation | DROPPED-rationale | The bound itself is carried at §3.6 rule 0: the head promotes within a bounded window from credits becoming available |
| Rule 1 all-store | CARRIED | §3.6 rule 1 |
| Rule 2 promotion, round-robin, one grant, AMO load-half re-issue, retreat removal | CARRIED | §3.6 rule 2 |
| Rule 3 backpressure | CARRIED | §3.6 rule 3 |
| Rule 4 sizing, value and no-holder-outlives statement | CARRIED | §3.6 rule 4 |
| Rule 4 sizing derivation | DROPPED-rationale | The value `NSQSize = VSQSize` and the no-holder-outlives statement are carried at §3.6 rule 4 |
| Rule 5 holder form | CARRIED | §3.6 rule 5 |
| Rule 6 liveness, per-owner bound, global park, release, restored lemma | CARRIED | §3.6 rule 6 |
| Struck cross-thread passage inside rule 6 | DROPPED-provenance | Superseded text; the live global-park mechanism follows it in the source and is carried at §3.6 rule 6 |
| Squash pointer paragraph | CARRIED | §3.6 closing |
| Dispatch-atomicity paragraph | DROPPED-provenance | A cross-reference and a neighbour-dependency note, not an NSQ mechanism. The cross-reference target is Block §3.5(d) |

### §3.7 The pending table

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Ownership paragraph | CARRIED | §3.7 lead |
| Point 1 state and lifetime | CARRIED | §3.7 point 1 |
| Point 2 latch site, with the re-promotion latch | CARRIED | §3.7 point 2 |
| Point 3 read edge | CARRIED | §3.7 point 3 |
| Point 4 carrier reason and `amo_std_done` | CARRIED | §3.7 point 4 |
| Point 5 squash clear | CARRIED | §3.7 point 5 |
| Point 6 test obligation (`test_pending_table.py`) | TEST-MAPPED | Twin §3.7 points 1–5, whose statements the test verifies |
| Point 7 identity resolution | CARRIED | §3.7 point 7 |
| Point 8 replay-free kill, steps (i)–(iv) | CARRIED | §3.7 point 8 |
| Closure block after point 8 (decision narrative) | DROPPED-provenance | Mechanism homes are §3.4's `retire_ready_frontier` row for the facts half and §1.2b W20 for the routing half |

### §3.8 Memory-type matrix

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Summary-only statement and home-governs rule | CARRIED | §3.8 lead |
| Cacheable row, loads and stores | CARRIED | §3.8 table |
| Plain NC row, loads and stores | CARRIED | §3.8 table |
| NC LR row, loads and stores | CARRIED | §3.8 table |
| IO/device row, loads and stores | CARRIED | §3.8 table |
| Forwarding note | CARRIED | §3.8 closing |

### §4 Timing and layers

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §4.1 layer mapping table, four rows | CARRIED | §4.1. Ruling tags inside the rows are stripped as provenance |
| §4.2 mark-pass recovery condition | CARRIED | §4.2 |
| §4.2 three-face timing reconciliation | CARRIED | §4.2. The reconciliation is carried as the one-event three-point statement; the amendment tag is stripped |
| §4.2 nuke equals squash plus refetch | CARRIED | §4.2 closing |
| §4.3 per-cycle phase ordering and the same-cycle hazard | CARRIED | §4.3 |
| §4.4 latency row, insert | CARRIED | §4.4 |
| §4.4 latency row, NSQ head promotion | CARRIED | §4.4. The ruling tags in the cell are stripped as provenance; the bound is carried |
| §4.4 latency row, squash mark pass | CARRIED | §4.4 |
| §4.4 latency row, violation signal | CARRIED | §4.4 |

### §5 Scope limits

| Source unit | Disposition | Twin location / note |
|---|---|---|
| No Sbuffer in the LSQ, no Uncache queue | CARRIED | §5 |
| No UnalignQueue, two-cflow cross-line store, prepend link rule | CARRIED | §5. The closure narrative around the deleted mechanism is DROPPED-provenance; the two-cflow model and link rule are carried |
| Partitioning, per-thread and shared instances | CARRIED | §5 |
| No parent data-path computation | CARRIED | §5 |
| No bus side-effect modelling, with the IO/device head-gated load rule | CARRIED | §5. The strike narrative in the unit is DROPPED-provenance; the head-gate rule and the NC discriminator are carried |
| No `preCommitPtr` | CARRIED | §5 |

### §6 Test obligations

Every §6 unit is TEST-MAPPED. The twin has no test section. Each entry names the twin sections whose statements the test verifies.

| Source test row | Disposition | Twin sections whose statements the test verifies |
|---|---|---|
| `test_walking_skeleton.py` | TEST-MAPPED | §1, §3.1, §3.3 |
| `test_insert_routing.py` | TEST-MAPPED | §3.1 #1–#4, §1.2b W1a–W1g, §1.2b W1f |
| `test_squash_fanout.py` | TEST-MAPPED | §3.2, §4.2 |
| `test_w6_generation_edge.py` | TEST-MAPPED | §1.2b W6a, §1.2b W6b |
| `test_recovery_stall.py` | TEST-MAPPED | §4.2, §2 `state_recovery` |
| `test_status_aggregation.py` | TEST-MAPPED | §3.4, §1.2a rows 4–9 |
| `test_violation_arbitration.py` | TEST-MAPPED | §3.5 |
| `test_nsq_park_promote.py` | TEST-MAPPED | §3.6 rules 0–6, §3.1 #2 |
| `test_nsq_replay.py` | TEST-MAPPED | §3.6 rule 2, §1.2b W33, §3.4 `psq_cmt_ptr` and `psq_resv_ptr` rows |
| `test_cross_tid_free_credits.py` | TEST-MAPPED | §3.1 #2, §3.6 rule 2 |
| `test_cross_tid_nsq_promotion.py` | TEST-MAPPED | §3.6 rule 2 |
| `test_pending_table.py` | TEST-MAPPED | §3.7, §1.2b W18a, §1.2b W18b, §1.2b W21, §3.2 order 7c |
| `test_amo_dealloc_reissue.py` | TEST-MAPPED | §3.7 point 8, §1.2b W34, §1.2b W38 |
| `test_amo_pair_direct_read.py` | TEST-MAPPED | §3.7 point 8 |
| `test_placeholder_routing.py` | TEST-MAPPED | §3.1 #1b, §3.3, §3.4 frontier barrier clauses |
| `test_drain_chain.py` | TEST-MAPPED | §1.2b W20, §3.2 order 8b |
| `test_wrow_census.py` | TEST-MAPPED | §1.2b, all 60 rows |

### §7 v1 delta register

Every §7 unit is DROPPED-provenance. The register records what the v2 set replaced and which decision replaced it. No functional statement is lost: each mechanism the register names has its home in the twin section given.

| Source unit | Disposition | Mechanism home in the twin |
|---|---|---|
| Wholesale-replacement statement and the wiring, fan-out, and recovery summary | DROPPED-provenance | §1.2b, §3.2, §4.2 |
| Gate-2 landing list (NSQ, credit counter, publication table, arbiter, redirect register, placeholder routing, three-conjunct retire) | DROPPED-provenance | §3.6, §3.1 #2, §3.4, §3.5, §1.2a row 2, §3.1 #1b, §3.3 |
| Struck-items list (deleted credit flip-flop, struck SC route, epoch level, `sq_empty` publication, keep-window strike, mesh counter read removal, spelling and key alignments, consumer naming, age-matrix home) | DROPPED-provenance | §3.1 #2, §3.3, §1.2a row 9, §3.4 `sq_empty` row, §3.2 order 3, §1.2a row 12, §1.2b W12, §1.2a row 4, §2 |
| Generation-edge split, frontier consumer re-scope, hint-match split, range-form payload, attribution narrowing, sub-block count, keying and spelling alignments | DROPPED-provenance | §1.2b W6a and W6b, §3.4, §1.2a row 8, §3.2 order 3, §1.2b W3, §1.2b W14, §1.2b W1c and W1d, §3.2 order 8 |
| Pending-table homing, slogan strike, `sq_empty` derivation, barrier clauses, settled escape, guard read surface, routing naming, ports census, queue deletion, return computation | DROPPED-provenance | §3.7, §3.1 #2, §3.4 `sq_empty` row, §3.4 table, §1.2a row 1, §1.2a row 8, §1.3, §5, §3.2 order 3 |
| Seam-row landings (drained edge, guard internality, re-issue row, delivery-done row, pacer bound, callee spelling, NSQ sizing, fifth frontier, removal callee, over-reserve cross-reference, deferred-fire row, identity row, census guard) | DROPPED-provenance | §1.2b W20, §1.2a closing paragraph, §1.2b W4a, §1.2b W19b, §1.2b W6a, §1.2b W4, §3.6 rule 4, §3.4 `data_ready_frontier` row, §3.2 order 8b, §3.1 #2, §1.2b W4b, §1.2b W21, §1.2 |
| Running-balance admission, post-take head priority, ROB-slot squash boundary, dispatch identity pair, source-independent kill path | DROPPED-provenance | §3.1 #2, §3.6 rule 0, §3.2, §3.1 #1, §3.2 lead |
| ORB overturn and all-store NSQ conversion note | DROPPED-provenance | §3.6, §3.4, §1.2b W33 |

### §8 Open items register

Every §8 unit is DROPPED-provenance. The register is closed items only: the status line states 0 open items, and each entry records a closure. No functional statement is lost: each mechanism the entry records has its home in the twin location given.

| Source unit | Disposition | Mechanism home in the twin |
|---|---|---|
| Status line, 0 open items | DROPPED-provenance | — |
| `bc_free_sq_entries` looser-minimum publication closure | DROPPED-provenance | §2 `state_free_sq` row, §3.4 lead |
| `barrier_processed` setter form closure | DROPPED-provenance | §3.3 |
| All-store depth supersession closure | DROPPED-provenance | §3.6 rule 4 |
| `sc_released` full retirement closure | DROPPED-provenance | §3.3 closing |
| Epoch-level split ratification note | DROPPED-provenance | §1.2a row 9. The note's latched-half mechanism is itself superseded in the source; the live level-only form is carried |
| `ORBSize` sizing closure and reinterpretation | DROPPED-provenance | §3.1 #2, §0 |
| Cflow beat payload width closure | DROPPED-provenance | §1.3 |
| Credit-return composition closure | DROPPED-provenance | §3.2 order 3 |
| Cross-line `memoryType` closure | DROPPED-provenance | §5 |
| Drained-fact routing closure | DROPPED-provenance | §1.2b W20 |
| `reader_guard` internality closure | DROPPED-provenance | §1.2a row 3 entry in this ledger; no twin mechanism, the guard is deleted |
| Entry-driven re-issue row closure | DROPPED-provenance | §1.2b W4a |
| Removal callee closure | DROPPED-provenance | §3.2 order 8b |
| Callee rename closure | DROPPED-provenance | §1.2b W4 |
| Operand-tuple table closure | DROPPED-provenance | §1.2b W21, §3.7 point 7 |
| Fifth-frontier homing closure | DROPPED-provenance | §3.4 `data_ready_frontier` row |
| Deferred RAW fire row attestation | DROPPED-provenance | §1.2b W4b |
| Store-side level-consumer scope closure | DROPPED-provenance | §1.2a row 9, §3.4 carrier (i) row |
| Head-priority closure | DROPPED-provenance | §3.6 rule 0 |
| Delivery-done notification closure | DROPPED-provenance | §1.2b W19b |
| Generation pacer closure | DROPPED-provenance | §1.2b W6a |
| `vstart` owner cross-reference | DROPPED-provenance | §3.2 lead |
| Deleted association cross-reference | DROPPED-provenance | §1.2b W6a, payload carries no such field |
| No-site census group closure | DROPPED-provenance | §1.3 and §3.4 for the two parent-adjacent consequences named in the entry |
| Name-seam by-design closure | DROPPED-provenance | §3.2 order 8 |
| IQ-side mirror and sizing and gate-form closure lines | DROPPED-provenance | §1.2b W33, §3.6 rule 4, §3.4 commit-gate paragraph |
| AMO hold-past-completion closure | DROPPED-provenance | §2 `state_pending_lq` row, §3.7 point 1, §1.2b W38 |

### Parent totals

| Disposition | Count |
|---|---|
| CARRIED | 201 |
| TEST-MAPPED | 18 |
| DROPPED-provenance | 62 |
| DROPPED-rationale | 2 |
| **Total source units** | **283** |

## LoadUnit — `LSQv2_LoadUnit_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title, kept verbatim |
| Parent spec line | CARRIED | Twin header block, short-name form |
| Wiring parent line | CARRIED | Twin header block, short-name form |
| Consumes line | CARRIED | Twin header block |
| Behavioral-reference line (XS) | DROPPED-provenance | — |
| v1 reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| ADRs-carried line | DROPPED-provenance | The decisions stand as statements in twin §0 |
| Introduction (shared instances, stage map, cflow unit) | CARRIED | Twin introduction |
| Amendment blockquote (id-family qualification) | DROPPED-provenance | — |
| Amendment blockquote (ORB elimination conformance) | DROPPED-provenance | Its mechanism statements stand at §3.4 row 6, §3.5 |
| §0 Variant line | CARRIED | Twin §0 lead |

### §0 Inherited Frozen Decisions (14 bullets)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Stage-map adjudication | CARRIED | §0 |
| Cflow form of the pipeline | CARRIED | §0 |
| Misaligned split, line granularity | CARRIED | §0 |
| VIPT probe | CARRIED | §0 |
| Strictly-ordered re-execution | CARRIED | §0 |
| No Uncache queue | CARRIED | §0 |
| Request tag | CARRIED | §0 |
| Completion and wakeup signals | CARRIED | §0 |
| LQ+SQ pair and AMO-DRAIN | CARRIED | §0 |
| memoryType delivery | CARRIED | §0 |
| One LRQ entry per cflow at generation | CARRIED | §0 |
| Intra-uop match guard, match sites only | CARRIED | §0 |
| One `create_vec_load` per uop | CARRIED | §0 |
| Interface rate | CARRIED | §0 |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (widths, pending buffers, call bounds) | CARRIED | §1 lead |
| §1.0 stage row s0 | CARRIED | §1.0 |
| §1.0 stage row s0a | CARRIED | §1.0 |
| §1.0 stage row s0b | CARRIED | §1.0 |
| §1.0 stage row s1 | CARRIED | §1.0 |
| §1.0 stage row s2 | CARRIED | §1.0 |
| §1.0 stage row s3 | CARRIED | §1.0 |
| §1.0 amendment note (2-way translate result) | DROPPED-provenance | The 2-way form stands at §1.0 row s1, §3.2 #1 |
| §1.0 arbitration row 1 (high side) | CARRIED | §1.0 |
| §1.0 arbitration row 2 (LRQ re-issue) | CARRIED | §1.0 |
| §1.0 arbitration row 3 (vector cflow) | CARRIED | §1.0 |
| §1.0 arbitration row 4 (new scalar load) | CARRIED | §1.0 |
| §1.0 arbitration paragraph (losers, preemption bound, liveness) | CARRIED | §1.0 |
| §1.1 row `execute_load` | CARRIED | §1.1 |
| §1.1 row `execute_vec_load` | CARRIED | §1.1 |
| §1.1 row `lrq_reissue` | CARRIED | §1.1 |
| §1.1 row `amo_pending` | CARRIED | §1.1 |
| §1.1 row `tlbi_inv` | CARRIED | §1.1 |
| §1.1 row `kill_cflow` | CARRIED | §1.1 |
| §1.1 redirect kill filter row | CARRIED | §1.1 |
| §1.1 Testbench-as-producer paragraph | CARRIED | §1.1 |
| §1.2 row `translate_req` | CARRIED | §1.2 |
| §1.2 row LRQ `generation_alloc` / `generation_hold` / `write_resolved_addr` | CARRIED | §1.2 |
| §1.2 row `dcache_load_pa_req` | CARRIED | §1.2 |
| §1.2 row RAR `alloc_and_query` / `revoke` | CARRIED | §1.2 |
| §1.2 row RAW `register` / `revoke` | CARRIED | §1.2 |
| §1.2 row PSQ `forward_query` | CARRIED | §1.2 |
| §1.2 row LRQ `enqueue` | CARRIED | §1.2 |
| §1.2 row `dcache_echo_issued` | CARRIED | §1.2 |
| §1.2 row `dcache_echo_landed` | CARRIED | §1.2 |
| §1.2 row `tlb_echo_issued` | CARRIED | §1.2 |
| §1.2 row `tlb_echo_landed` | CARRIED | §1.2 |
| §1.2 row VLQ `mark_committed` | CARRIED | §1.2 |
| §1.2 row `violation_req` | CARRIED | §1.2 |
| §1.2 row `lsq_execute_resp` | CARRIED | §1.2 |
| §1.2 row vector return-beat scatter | CARRIED | §1.2 |
| §1.2 row `rf_partial_write` | CARRIED | §1.2 |
| §1.2 row vector `flow_fault` | CARRIED | §1.2 |
| §1.2 row `fu_*` / `sb_setReg` signals | CARRIED | §1.2 |
| §1.2 row `set_reservation` | CARRIED | §1.2 |
| §1.2 row `amo_old_value` | CARRIED | §1.2 |
| §1.2 struck row (LRQ entry early-fired bit) | CARRIED | §1.2 — carried as a no-call row: the dedupe point is this block's record (§2, §3.8) |
| §1.2 row `has_stale` | CARRIED | §1.2 |
| §1.3 combinational reads | CARRIED | §1.3 |
| §1.3 latency rationale paragraph | DROPPED-rationale | Its structural facts (edge-separated stages, s3 combinational decision, exactly-once effects) stand at §1.3 close |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §2 lead (shared instances, per-thread latches) | CARRIED | §2 lead |
| Field row `s0_l` | CARRIED | §2 |
| Field row `s0_loss_streak` | CARRIED | §2 |
| Field row `s1_l` | CARRIED | §2 |
| Field row `s2_l` | CARRIED | §2 |
| Field row `s3_l` | CARRIED | §2 |
| Field row `hold.park` | CARRIED | §2 |
| Field row `state_early_fired[lrq_idx]` | CARRIED | §2 |
| Field row `state_split_dest` | CARRIED | §2 |
| Field row `state_split_done` | CARRIED | §2 |
| Field row `stale` | CARRIED | §2 |
| Field row `state_coalesce` | CARRIED | §2 |
| Mutation-discipline paragraph | CARRIED | §2 |

### §3.1a Vector-LDU coalesce stage

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 Participation computation | CARRIED | §3.1a #1 |
| #2 Coalesce by line | CARRIED | §3.1a #2 |
| #3 Generation gating | CARRIED | §3.1a #3 |
| #4 Return-beat routing and uop-record lifetime | CARRIED | §3.1a #4 |
| Amendment blockquote (s0a/s0b staging, coalescing scope) | CARRIED | §3.1a staging paragraph — functional content only |
| Amendment blockquote (route-only writer) | DROPPED-provenance | The route-only rule stands at §3.1a #4 |
| Re-write mismatch bullet | CARRIED | §3.1a |

### §3.1 s0 and §3.2 s1

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.1 #1 Arbitration, address, alignment classes | CARRIED | §3.1 #1 |
| §3.1 #2 `translate_req` issue, tag, hint, echo | CARRIED | §3.1 #2 |
| §3.1 #3 High-side pending | CARRIED | §3.1 #3 |
| §3.1 #4 Vector cflow pass form | CARRIED | §3.1 #4 |
| §3.1 #5 Vector unaligned raise | CARRIED | §3.1 #5 |
| §3.1 #6 Scalar misaligned native in-line | CARRIED | §3.1 #6 |
| §3.2 #1 Translate result, `write_resolved_addr`, echo landed | CARRIED | §3.2 #1 |
| §3.2 #2 No probe-skip | CARRIED | §3.2 #2 |
| §3.2 #3 Fault latch | CARRIED | §3.2 #3 |
| §3.2 #4 Miss latch and identity hold | CARRIED | §3.2 #4 |
| §3.2 #5 TLBI-stale pointer | CARRIED | §3.2 #5 |
| §3.2 #6 IO/device diversion and retire-ready report | CARRIED | §3.2 #6 |
| §3.2 #7 Second-page rule (with head-device and head-NC sub-bullets and four tail outcomes) | CARRIED | §3.2 #7 |

### §3.3 s2 and §3.4 s3

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.3 #1 Ordering gate (verdict bullets, `excl_in_flight` hold, gate-hold NACK, orphan release) | CARRIED | §3.3 #1 |
| §3.3 #2 Query bundle | CARRIED | §3.3 #2 |
| §3.3 #3 PA read (NC one-shot, page-crossing NC form, diversions) | CARRIED | §3.3 #3 |
| §3.3 #4 Park-loop pointer | CARRIED | §3.3 #4 |
| §3.4 lead (priority order, `cflow_hint` matching, echo landed, annulled pass) | CARRIED | §3.4 lead |
| §3.4 row 1 (kill) | CARRIED | §3.4 row 1 |
| §3.4 row 2 (fault) | CARRIED | §3.4 row 2 |
| §3.4 row 3 (replay, RAR-response gate) | CARRIED | §3.4 row 3 |
| §3.4 row 3b (head replay, high side done) | CARRIED | §3.4 row 3b |
| §3.4 row 4 (RAR violation fire) | CARRIED | §3.4 row 4 |
| §3.4 row 5 (park) | CARRIED | §3.4 row 5 |
| §3.4 row 5c (head partial write) | CARRIED | §3.4 row 5c |
| §3.4 row 5d (high-side partial write) | CARRIED | §3.4 row 5d |
| §3.4 row 6 (complete) | CARRIED | §3.4 row 6 |
| §3.4 struck row 6b (visibility gate) | CARRIED | §3.4 row 6b — the gate's non-existence and its replacements are functional and stand in the twin |
| §3.4 row-6 note | CARRIED | §3.4 |
| §3.4 cause arbitration paragraph | CARRIED | §3.4 |
| §3.4 NC one-shot reconciliation paragraph | CARRIED | §3.4 |
| §3.4 What-is-NOT-here paragraph | CARRIED | §3.4 |

### §3.5 Park, §3.6 Misaligned path, §3.7 Vector cflow pass

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.5 park paragraph (s2 re-execution, persistence, occupancy) | CARRIED | §3.5 |
| §3.5 Scope paragraph | CARRIED | §3.5 |
| §3.5 Rationale item (i) (v1 wait semantic) | DROPPED-rationale | — |
| §3.5 Rationale items (ii) and (iii) with the taken fallback (9th cause `C_DM`, environment premise) | CARRIED | §3.5 |
| §3.5 bullet (row-6b park replaced) | CARRIED | §3.5 |
| §3.5 bullet (NC head hold deleted) | CARRIED | §3.5 |
| §3.6 #1 In-line misalignment | CARRIED | §3.6 #1 |
| §3.6 #2 Line-crossing split | CARRIED | §3.6 #2 |
| §3.6 #3 Head completion and sibling wait | CARRIED | §3.6 #3 |
| §3.6 #4 Per-half writes and single completion | CARRIED | §3.6 #4 |
| §3.6 #5 Fault merge | CARRIED | §3.6 #5 |
| §3.6 #6 Per-side replay | CARRIED | §3.6 #6 |
| §3.6 #7 Two RAR entries, two RAW slots | CARRIED | §3.6 #7 |
| §3.6 #8 Head replays after injection | CARRIED | §3.6 #8 |
| §3.7 Vector cflow pass paragraph | CARRIED | §3.7 |

### §3.8 Signal discipline, §3.9 LR / AMO, §3.10 TLBI

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.8 bullet `fu_early_complete` (scalar and vector forms) | CARRIED | §3.8 — the deleted-envelope ranges and the citational parenthetical are dropped inside this entry as provenance |
| §3.8 bullet scalar split-load early fire | CARRIED | §3.8 |
| §3.8 bullet piece-writing loads (load-bearing fire forms) | CARRIED | §3.8 |
| §3.8 bullet `fu_nack` | CARRIED | §3.8 |
| §3.8 bullet `fu_real_complete` + `sb_setReg` | CARRIED | §3.8 |
| §3.8 bullet Q36 deduped compensation (scalar and vector) | CARRIED | §3.8 |
| §3.9 bullet LR | CARRIED | §3.9 |
| §3.9 bullet AMO load half (gate holds, RMW hook) | CARRIED | §3.9 |
| §3.9 AMO empty-window proof framing | DROPPED-rationale | Its two preconditions and their consequences stand as statements at §3.9 |
| §3.9 bullet NC/MMIO AMOs fault, NC LR commit gate | CARRIED | §3.9 |
| §3.9 bullet strictly-ordered / `aq` marks | CARRIED | §3.9 |
| §3.10 TLBI annulment (one source paragraph, four twin paragraphs) | CARRIED | §3.10 |

### §4 Timing and §5 Simplifications / Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §4 row s0 accept → s1 | CARRIED | §4 |
| §4 row `translate_req` → `translate_result` | CARRIED | §4 |
| §4 row s1 → s2 → s3 | CARRIED | §4 |
| §4 row scalar shift register (L1) | CARRIED | §4 |
| §4 row scalar shift register (L2) | CARRIED | §4 |
| §4 row vector shift register | CARRIED | §4 |
| §4 row RAR/RAW/PSQ responses | CARRIED | §4 |
| §4 row D-Cache accept → response | CARRIED | §4 |
| §4 row s3 completing pass | CARRIED | §4 |
| §4 row s3 replaying pass | CARRIED | §4 |
| §4 row `reissue_out` → s0 re-entry | CARRIED | §4 |
| §4 row TLBI annulment | CARRIED | §4 |
| §4 row `violation_req` → ack | CARRIED | §4 |
| §4 row coalesce stage → first cflow | CARRIED | §4 |
| §4 closing paragraph (minimum latency, intra-instance order) | CARRIED | §4 |
| §5 bullet no fast-replay loop | CARRIED | §5 |
| §5 bullet no `MisalignBuffer` | CARRIED | §5 |
| §5 bullet misaligned replay-cause merge reduced | CARRIED | §5 |
| §5 bullet no data-source merge | CARRIED | §5 |
| §5 bullet no MMIO ordering modelling | CARRIED | §5 |
| §5 bullet park instead of a replay cause | CARRIED | §5 |
| §5 bullet park-window RAR staleness | CARRIED | §5 |
| §5 bullet no bank/MSHR/WPU/prefetch modeling | CARRIED | §5 |
| §5 bullet probe mechanics out of scope | CARRIED | §5 |
| §5 bullet MergeBuffer internals out of scope | CARRIED | §5 |
| §5 bullet out-of-scope list | CARRIED | §5 |

### §6 Test Obligations — test map (no test section in the twin)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `test_stage_contract.py` | TEST-MAPPED | §1.0, §4, §0 (interface rate) |
| `test_s0_arbitration.py` | TEST-MAPPED | §1.0, §3.1a #3, §2 |
| `test_coalesce_cross_tid.py` | TEST-MAPPED | §2, §3.1a #3, §3.8 |
| `test_coalesce.py` | TEST-MAPPED | §3.1a #1–#4 |
| `test_alignment_classes.py` | TEST-MAPPED | §3.1 #1, #5, §3.2 #3 |
| `test_return_payload_entry_id.py` | TEST-MAPPED | §3.1a #4, §1.2 |
| `test_generation_handle.py` | TEST-MAPPED | §3.1a #3, §1.2, §2 |
| `test_early_fired_write_edges.py` | TEST-MAPPED | §3.8, §3.4 row 1, §1.1, §2 |
| `test_vector_fire_carveout.py` | TEST-MAPPED | §3.7, §3.4 row 6, §3.8 |
| `test_record_lifetimes.py` | TEST-MAPPED | §2, §3.1a #4, §3.8 |
| `test_generation_gates.py` | TEST-MAPPED | §3.1a #3, §3.3 #1 |
| `test_decision_table.py` | TEST-MAPPED | §3.4 |
| `test_replay_causes.py` | TEST-MAPPED | §3.4 row 3, §3.2 #4, §3.1 #2, §1.1 |
| `test_force_virt_delivery.py` | TEST-MAPPED | §3.1 #2, §1.1 |
| `test_gate_hold_nack.py` | TEST-MAPPED | §3.3 #1, §3.8 |
| `test_row3_rar_gate.py` | TEST-MAPPED | §3.4 row 3 |
| `test_forward_outcomes.py` | TEST-MAPPED | §3.3 #2, §3.4 rows 3, 6 |
| `test_violation_rar.py` | TEST-MAPPED | §3.4 rows 4, 5c, 6 |
| `test_park.py` | TEST-MAPPED | §3.5, §3.4 row 5 |
| `test_nc_nonaccept_replay.py` | TEST-MAPPED | §3.3 #3, §3.4 row 3, §3.5 |
| `test_misaligned.py` | TEST-MAPPED | §3.6, §3.4 rows 3b, 5c, 5d, 6 |
| `test_vector_cflow.py` | TEST-MAPPED | §3.7, §3.1a #4, §3.1 #5 |
| `test_adr0033_signals.py` | TEST-MAPPED | §3.8, §3.4 |
| `test_probe_skip.py` | TEST-MAPPED | §3.2 #2, §1.2 |
| `test_ordering_gate.py` | TEST-MAPPED | §3.3 #1, §1.1 |
| `test_amo_drain.py` | TEST-MAPPED | §3.9, §3.3 #1 |
| `test_visibility_gate.py` | TEST-MAPPED | §3.4 rows 5, 6, §3.5, §5 |
| `test_tlbi.py` | TEST-MAPPED | §3.10, §1.2 |
| `test_lr_amo.py` | TEST-MAPPED | §3.9 |
| `test_nc_lr_sc_monitor.py` | TEST-MAPPED | §3.9, §3.3 #1, #3, §3.4 row 6, §1.3 |
| `test_shift_register_early.py` | TEST-MAPPED | §3.8, §4 |

### §7 v1 Delta — provenance register

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Execution-path replacement bullet | DROPPED-provenance | Mechanism at §1.0, §3 |
| `violation_check` scan retirement bullet | DROPPED-provenance | Mechanism at RAW |
| In-entry D-Cache retry retirement bullet | DROPPED-provenance | Mechanism at LRQ, §3.8 |
| Translate staging bullet | DROPPED-provenance | Mechanism at §4 |
| Retired v1 load-entry state bullet | DROPPED-provenance | Mechanism at §2 |
| Retired v2-draft mechanisms bullet | DROPPED-provenance | Mechanisms at §3.1a, §3.1 #5, §3.3 #1, §3.9, §3.10 |
| New-mechanisms bullet | DROPPED-provenance | Mechanisms passim |
| Struck visibility-gate bullet | DROPPED-provenance | Mechanism at §3.4 row 6b, §3.5, §5 |
| ADR-delta group lead (six items touch this block) | DROPPED-provenance | — |
| Delta item: generation handle | DROPPED-provenance | Mechanism at §1.2, §2, §3.1a #3 |
| Delta item: free-at-accept scope | DROPPED-provenance | Mechanism at §2, §3.1a #4 |
| Delta item: cross-line load form | DROPPED-provenance | Mechanism at §0, §3.6 |
| Delta item: vector fire carve-out | DROPPED-provenance | Mechanism at §3.4 row 6, §3.7, §3.8 |
| Delta item: `set_reservation` arity | DROPPED-provenance | Mechanism at §1.2, §3.9 |
| Delta item: generation-width bound | DROPPED-provenance | Mechanism at §3.1a #3, §1.2 |
| ADR-delta group lead (six rulings touch this block) | DROPPED-provenance | — |
| Delta item: match-guard site set | DROPPED-provenance | Mechanism at §0, §3.9 |
| Delta item: nuke as squash + refetch | DROPPED-provenance | Mechanism at §0, §3.4 row 6, §3.5 |
| Delta item: uop-record free edge | DROPPED-provenance | Mechanism at §3.1a #4 |
| Delta item: ordering-mark carriers | DROPPED-provenance | Mechanism at §1.1, §3.3 #1 |
| Delta item: `execute_vec_load` echoes and `entry_id` | DROPPED-provenance | Mechanism at §1.1, §3.1a #4 |
| Delta item: coalesce keying | DROPPED-provenance | Mechanism at §2 |
| Other verified defects bullet | DROPPED-provenance | Mechanisms at §0, §1.1, §3.1 #1, §3.2 #4, §3.10 |

### §8 Open Items — tombstone register

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Status line (0 live items) | DROPPED-provenance | — |
| Tombstone: NACK timing and `WAKE_LEAD` | DROPPED-provenance | Mechanism at §3.8 |
| Tombstone: `FlowIssueRate` pacer and generation width | DROPPED-provenance | Mechanism at §3.1a #3, §3.7 |
| Tombstone: LRQ `C_FF` wake form | DROPPED-provenance | Home is LRQ §3.2; no change in this block |
| Tombstone: `retranslate` flag carrier | DROPPED-provenance | Mechanism at §1.1, §3.10 |
| Tombstone: `execute_vec_load` carrier | DROPPED-provenance | Mechanism at §1.1, §2 |

### LoadUnit totals

| Disposition | Count |
|---|---|
| CARRIED | 166 |
| TEST-MAPPED | 31 |
| DROPPED-provenance | 36 |
| DROPPED-rationale | 3 |
| UNCLASSIFIED | 0 |
| **Total** | **236** |

## StoreUnit — `LSQv2_StoreUnit_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Parent spec line | CARRIED | Twin header block (short-name form) |
| Wiring parent line | CARRIED | Twin header block (short-name form) |
| Consumes line | CARRIED | Twin header block (short-name form) |
| Behavioral-reference line (XS) | DROPPED-provenance | — |
| v1 reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| "ADRs carried" banner | DROPPED-provenance | The decisions stand as statements in twin §0/§3 |
| Introduction paragraph (STA/STD roles, shared pipelines, AMO package) | CARRIED | Twin introduction |
| 2026-10-19 amendment note (id-prefix convention) | DROPPED-provenance | — |
| 2026-11-01 amendment note (ORB elimination landing) | DROPPED-provenance | Functional residue (no ORB; PSQ-full replay) carried at §3.2 #1a, §5 |

### §0 Inherited Frozen Decisions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant statement line | CARRIED | §0 lead |
| STA/STD split bullet | CARRIED | §0 |
| Vector operand set + shape-on-port bullet | CARRIED | §0 |
| Allocation + release bullet (scalar `nsLsElem = 2`) | CARRIED | §0 |
| RAW shape bullet (intra-uop guard at match sites only) | CARRIED | §0 |
| Alignment bullet (no UnalignQueue) | CARRIED | §0 |
| E2/E3 + Block §5.3 slice bullet | CARRIED | §0 |
| AMO-DRAIN bullet | CARRIED | §0 |
| Endpoint rule bullet (V2-F2) | CARRIED | §0 |
| Reservation partitioning bullet | CARRIED | §0 |
| AMO pair transport bullet | CARRIED | §0 |
| I5/I6 + global port totals bullet | CARRIED | §0 |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (widths, entry keys, `sq_phys_idx` ≡ VSQ id, per-uop keys) | CARRIED | §1 lead |
| §1.0 STA s0 row | CARRIED | §1.0 |
| §1.0 STA s1 row | CARRIED | §1.0 |
| §1.0 STD single-stage note | CARRIED | §1.0 |
| §1.0 arbitration row 1 (vector) | CARRIED | §1.0 |
| §1.0 arbitration row 2 (scalar) | CARRIED | §1.0 |
| §1.0 deleted priority-1 row + note (UnalignQueue high-side pass) | DROPPED-provenance | Absence stated at §1.0 closing note and §3.6 |
| §1.1 row `execute_store_addr` | CARRIED | §1.1 (ruling history in the cell stripped; payload facts kept) |
| §1.1 row `execute_vec_store` | CARRIED | §1.1 |
| §1.1 row `execute_store_data` | CARRIED | §1.1 |
| §1.1 row `set_reservation` | CARRIED | §1.1 |
| §1.1 row `amo_old_value` | CARRIED | §1.1 |
| §1.1 row `nc_sc_verdict` | CARRIED | §1.1 |
| §1.1 row `tlbi_inv` | CARRIED | §1.1 |
| §1.1 row `snoop_inv` | CARRIED | §1.1 |
| §1.1 row (redirect kill filter) | CARRIED | §1.1 |
| §1.1 TB-as-producer note | CARRIED | §1.1 closing note |
| §1.2 row `translate_req` | CARRIED | §1.2 |
| §1.2 row `alloc_tlb_txn` | CARRIED | §1.2 |
| §1.2 row `write_addr` | CARRIED | §1.2 |
| §1.2 row `store_addr_writeback` | CARRIED | §1.2 |
| §1.2 row `mark_store_addr_ready` | CARRIED | §1.2 (rename history stripped; canonical-name statement kept) |
| §1.2 row `set_executed` | CARRIED | §1.2 |
| §1.2 row ready events | CARRIED | §1.2 |
| §1.2 row `write_data` | CARRIED | §1.2 |
| §1.2 row STA response | CARRIED | §1.2 |
| §1.2 row SC completion | CARRIED | §1.2 |
| §1.2 row `has_stale` | CARRIED | §1.2 |
| §1.2 C1-10a note, site-1 bullet | CARRIED | §1.2 closing note |
| §1.2 C1-10a note, site-2 bullet (promotion fire) | DROPPED-provenance | No site 2 exists; stated at §1.2 closing note and §3.2 #1b |
| §1.2 C1-10a note, site-3 bullet | CARRIED | §1.2 closing note |
| §1.2 C1-10a note, closing paragraph (W4a/W4b attribution) | CARRIED | §1.2 closing note |
| §1.3 combinational-reads paragraph | CARRIED | §1.3 |
| §1.3 amendment note (deleted epoch read; poll locality history) | DROPPED-provenance | Poll-locality statement carried at §1.3 |
| §1.3 latency rationale paragraph | CARRIED | §1.3 |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §2 lead (split of the per-thread umbrella) | CARRIED | §2 lead |
| Row `sta[i].s0_l` / `s1_l` | CARRIED | §2 |
| Row `std[p]` | CARRIED | §2 |
| Row `vstd[(tid, vsq_id, uop_idx)]` | CARRIED | §2 |
| Row `state_rsv[tid]` | CARRIED | §2 |
| Row `amo_rec` (eliminated record) | DROPPED-provenance | Mechanism home §3.3 #3; absence stated at §2 lead |
| Row `fault_latch[(tid, vsq_id)]` | CARRIED | §2 (struck clip text removed; latch role kept) |
| Row `uq` (deleted) | DROPPED-provenance | Absence stated at §2 lead, §3.6, §5 |
| Row `xhold` (deleted) | DROPPED-provenance | Absence stated at §2 lead, §3.6, §5 |
| Mutation discipline paragraph | CARRIED | §2 closing paragraph |

### §3.1 STA s0

| Source unit | Disposition | Twin location / note |
|---|---|---|
| First-arrival clear paragraph | CARRIED | §3.1 lead |
| #1 arbitration / scalar / vector | CARRIED | §3.1 #1 |
| #2 alignment three-way (a/b/c) | CARRIED | §3.1 #2 |
| #3 translate issue + `tlb_hint` + retry + slot lifetime | CARRIED | §3.1 #3 |
| #4 barrier short-circuit | CARRIED | §3.1 #4 |

### §3.1a Vector-STA cflow computation

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Compute paragraph (modes, coalescing, s1 allocation, map build, RAW fire) | CARRIED | §3.1a ¶1 |
| Staging fork paragraph (s0a split) | CARRIED | §3.1a ¶2 |
| Zero-participation arm paragraph | CARRIED | §3.1a ¶3 |
| Zero-participation "Rejected" alternatives sentences | DROPPED-rationale | The arm itself is carried at §3.1a ¶3 |
| `vstart` three-case paragraph | CARRIED | §3.1a ¶4 |
| Ownership note lead | CARRIED | §3.1a ¶5 |
| Ownership bullet: per-entry map home | CARRIED | §3.1a bullet 1 |
| Ownership bullet: VectorLSQ may not build | CARRIED | §3.1a bullet 2 |
| Ownership bullet: no-deadlock | CARRIED | §3.1a bullet 3 |
| Ownership bullet: shape-carrier corollary | CARRIED | §3.1a bullet 4 |

### §3.2 STA s1

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Participation-formula lead | CARRIED | §3.2 lead |
| #1 Hit lead (flag check, attribution, no free) | CARRIED | §3.2 #1 |
| #1a `write_addr` + credit release | CARRIED | §3.2 #1a |
| #1a replay-search trigger paragraph | CARRIED | §3.2 #1a |
| #1b RAW site-1 fire | CARRIED | §3.2 #1b |
| #1b residency-closure paragraph (discriminator history) | DROPPED-provenance | Disjointness stated at §3.2 #1b and §1.2 closing note |
| #1c `mark_store_addr_ready` duty | CARRIED | §3.2 #1c (incl. SC/AMO/`set_executed` closing lines) |
| #2 pass completion / `accept` | CARRIED | §3.2 #2 |
| #3 Miss (Nack) + capacity arm + Nacked slot writes | CARRIED | §3.2 #3 |
| #4 Fault (latch, mark rule, vacuous check, NC/MMIO arm, replay) | CARRIED | §3.2 #4 (struck clip arms removed) |
| #5 mixed hit/Nack per-slot rule | CARRIED | §3.2 #5 |
| Once-per-(cflow, generation) bullet | CARRIED | §3.2 closing bullets |
| Fire-site attribution bullet | CARRIED | §3.2 closing bullets |

### §3.3 STD + AMO package

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 scalar accept (chain iteration, park-first, cross-line cap) | CARRIED | §3.3 #1 |
| #2 data-ready edge | CARRIED | §3.3 #2 |
| #3 lead + STD `rs2` write bullet | CARRIED | §3.3 #3 |
| #3 load-half gate bullet | CARRIED | §3.3 #3 |
| #3 compute-on-arrival bullet | CARRIED | §3.3 #3 |
| #3 `set_executed` bullet | CARRIED | §3.3 #3 |
| #3 replay bullet (full re-execution) | CARRIED | §3.3 #3 |
| #4 SC STD two-write | CARRIED | §3.3 #4 |
| #5 once-per-entry | CARRIED | §3.3 #5 |
| #6 zero-participation data silence | CARRIED | §3.3 #6 |

### §3.4 SC

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 `set_reservation` guard | CARRIED | §3.4 #1 |
| #2 verdict poll lead + gate + live reads | CARRIED | §3.4 #2 |
| #2 cacheable resolution (a)–(c) | CARRIED | §3.4 #2 |
| #2 NC arm + dest-release hold + replay | CARRIED | §3.4 #2 |
| #3 three-term verdict + `same_set` | CARRIED | §3.4 #3 |
| #4 squash clear at the mark | CARRIED | §3.4 #4 |
| #5 snoop clear | CARRIED | §3.4 #5 |

### §3.5 VStd

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 trigger | CARRIED | §3.5 #1 |
| #2 routing loop + STD-before-STA | CARRIED | §3.5 #2 |
| #2 park-first paragraph (vector arm) | CARRIED | §3.5 #2 |
| #3 once-per-cflow + `set_executed` + zero-participation exception | CARRIED | §3.5 #3 |
| #4 park Nack + retry | CARRIED | §3.5 #4 |

### §3.6 Scalar misaligned store

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 in-line | CARRIED | §3.6 #1 |
| #2 line-crossing two-cflow rule | CARRIED | §3.6 #2 |
| #2 "gone with the UnalignQueue" bullet | CARRIED | §3.6 #2 bullet 1 (absence statements are functional) |
| #2 both-Nack / one-Nack bullet | CARRIED | §3.6 #2 bullet 2 |
| #3 drain is PSQ machinery | CARRIED | §3.6 #3 |
| #4 vector misaligned never reaches here | CARRIED | §3.6 #4 |
| Settled pass-structure note | CARRIED | §3.6 closing note (openness history stripped) |

### §3.7 Ordering rules

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet: STA/STD order-independence | CARRIED | §3.7 |
| Bullet: park Nack + retry, scalar | CARRIED | §3.7 |
| Bullet: STA pipeline occupancy | CARRIED | §3.7 |
| Bullet: drainability + retired ≠ freed | CARRIED | §3.7 |
| Amendment note (set_can_wb attribution history) | DROPPED-provenance | Attribution stated in the bullet above |
| Bullet: double-STA/double-STD + re-STA distinction | CARRIED | §3.7 |
| Bullet: no cross-instance reorder | CARRIED | §3.7 |

### §3.8 TLBI + translate Nack

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Main paragraph (stale marking, re-issue, per-cflow scope, `has_stale`, retry ownership) | CARRIED | §3.8 ¶1 |
| Orphan-discard paragraph | CARRIED | §3.8 ¶2 |

### §3.9 Kill / redirect discipline

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Kill-filter paragraph (marked range, no slot free, pass identity, no `set_executed`) | CARRIED | §3.9 |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Timing rows 1–17 (STA, vector STA, search, re-issue, orphan, cross-line, STD, VStd, SC poll, AMO, `set_executed`, re-translate) | CARRIED | §4 table (rows in source order) |
| Intra-pass order paragraph | CARRIED | §4 closing paragraph |

### §5 Simplifications and Explicitly Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet: no UnalignQueue / `is_frag1` never set | CARRIED | §5 |
| Bullet: no `youngCrossHead` kill | CARRIED | §5 (superseded-model justification removed) |
| Bullet: no `waitStoreS2` | CARRIED | §5 |
| Bullet: no replay queue / IQ re-issue for Nacks | CARRIED | §5 |
| Bullet: store replay on PSQ-full (narrow rule) | CARRIED | §5 |
| Bullet: no AtomicsUnit block | CARRIED | §5 |
| Bullet: no commit-time store writeback | CARRIED | §5 |
| Bullet: no `staNukeQueryReq` broadcast | CARRIED | §5 (rationale re-point kept as the bypass statement) |
| Bullet: out-of-scope list | CARRIED | §5 |

### §6 Test Obligations — test map (no twin section, Q2 (c))

| Source unit | Disposition | Twin sections verified |
|---|---|---|
| `test_sta_hit_effects.py` | TEST-MAPPED | §3.1 #3/#4, §3.2 #1a/#1b/#1c, §0 |
| `test_sta_miss_fault.py` | TEST-MAPPED | §3.2 #3/#4/#5, §3.8, §3.1 lead |
| `test_vec_sta_cflow.py` | TEST-MAPPED | §3.1a, §3.2 #1a/#1b |
| `test_store_s0a_coalesce.py` | TEST-MAPPED | §3.1a |
| `test_zero_participation_store.py` | TEST-MAPPED | §3.1a, §3.3 #6 |
| `test_std_chain_iteration.py` | TEST-MAPPED | §3.3 #1 |
| `test_sta_std_order.py` | TEST-MAPPED | §3.7, §3.5 #2 |
| `test_std_delivery.py` | TEST-MAPPED | §3.3 #1/#5, §1.2 |
| `test_raw_drive.py` | TEST-MAPPED | §3.2 #1b/#5, §3.6 #2 |
| `test_sc.py` | TEST-MAPPED | §3.4 #1/#2/#3/#4/#5 |
| `test_sc_cross_tid.py` | TEST-MAPPED | §3.4 #2, §2 |
| `test_vstd.py` | TEST-MAPPED | §3.5 #1/#2/#3, §2 |
| `test_amo.py` | TEST-MAPPED | §3.3 #3 |
| `test_misaligned_scalar.py` | TEST-MAPPED | §3.6, §3.1 #2, §3.2 #5 |
| `test_tlbi.py` | TEST-MAPPED | §3.8 |
| `test_v2f2_endpoint.py` | TEST-MAPPED | §0, §3.3 #2 |
| `test_redirect_key.py` | TEST-MAPPED | §3.9, §1.1 |
| §6 closing amendment note (squash-membership predicates) | TEST-MAPPED | §3.9 (wrap-aware predicate form is stated there via Block §0's predicate row) |

### §7 v1 Delta — DROPPED-provenance (whole section)

All 40 units of §7 (8 delta bullets, 20 ruling-application table rows, 11 grill-application table rows, 1 no-StoreUnit-site paragraph) are DROPPED-provenance: the section is a delta register against v1 and a ruling-application index. No functional statement is lost — each mechanism the register names is stated normatively in the twin at its home: STA/STD decomposition (§0, §3.1, §3.3), reservation re-homing (§2, §3.4), the SC verdict poll (§3.4 #2), the endpoint rule (§0, §3.3 #2), the VStd shape (§3.5), the AMO package (§3.3 #3), the two-cflow misaligned model (§3.6), and the port surfaces (§1.1, §1.2).

### §8 Open Items — DROPPED-provenance (whole section)

All 12 entries of §8 are DROPPED-provenance: the section is a closed-item tombstone register. No functional statement is lost — the outcomes the entries record are stated normatively in the twin: the beat payload shape (§1.2 `write_data` row; Block §2.1/§2.3, PSQ §1.3/§3.5), the per-entry `memoryType` (§3.6 #2), the second line's RAW/forwarding coverage (§3.6 #2, §3.2 #1b), the cross-line pass structure (§3.6 closing note, §4), the `sq_phys_idx` key agreement (§1 lead, §2), the map-builder ownership (§3.1a), the `barrier` carrier (§1.1, §3.1 #4), the faulting store's vacuous RAW check (§3.2 #4), the mixed hit/Nack per-slot rule (§3.2 #5), the parked neighbor items (§5), and the s0a split (§3.1a).

### StoreUnit totals

| Disposition | Units |
|---|---|
| CARRIED | 149 |
| TEST-MAPPED | 18 |
| DROPPED-provenance | 65 |
| DROPPED-rationale | 1 |
| UNCLASSIFIED | 0 |
| **Total** | **233** |

## VectorLSQ — `LSQv2_VectorLSQ_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Contents line | CARRIED | Twin contents (carried sections 0–5 only) |
| Parent spec line | CARRIED | Twin header block (short-name form) |
| Wiring parent line | CARRIED | Twin header block |
| Consumes line | CARRIED | Twin header block |
| Produces line | CARRIED | Twin header block, provenance stripped |
| Behavioral reference line (XS) | DROPPED-provenance | — |
| v1 reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| "Decisions carried" banner | DROPPED-provenance | The decisions stand as statements in twin §0. The banner's normative-home claim for the whole-chunk mode has its mechanism home at twin §2's `UNIT_STRIDE_WHOLE` row |
| Introduction paragraph (uop agent summary) | CARRIED | Twin introduction |
| Amendment note (citation-form convention) | DROPPED-provenance | A note about the source text's own citation forms |

### §0 Inherited Frozen Decisions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §0 heading tag "(no re-litigation)" | DROPPED-provenance | Twin §0 heading is "Decisions in Force" |
| Variant line | CARRIED | §0 lead. The per-file structure clause is provenance and is not carried |
| Per-uop allocation + credit reservation | CARRIED | §0 |
| Scalar-store home (scalar reservation summary) | CARRIED | §0 |
| VLEN-derived constants, flow ceiling | CARRIED | §0 |
| Static flow count | CARRIED | §0 |
| Mode selection at decode | CARRIED | §0 |
| Four addressing modes normative | CARRIED | §0 |
| Uop split belongs to decode/rename | CARRIED | §0 |
| V-ports and the pacing knob | CARRIED | §0 |
| Operand delivery on the execute ports, with the store-side replay contrast | CARRIED | §0. The contrast is a functional statement about store replay and is carried as a statement |
| Cflow-compute boundary | CARRIED | §0 |
| Dispatch and completion routes (E4a/E4b/E4c) | CARRIED | §0 |
| `vec_replay` identity | CARRIED | §0 |
| Interface rate, det=1 | CARRIED | §0 |
| The per-uop record is the IQ entry | CARRIED | §0, including the free-edge forms for loads and stores |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (widths, Layer-1 buffering, `@update_ff`) | CARRIED | §1 lead |
| §1.0 row `accept_vec_uop` | CARRIED | §1.0 |
| §1.0 row `execute_vec_load` / `execute_vec_store` | CARRIED | §1.0 |
| §1.0 row `squash` | CARRIED | §1.0 |
| §1.1 row `accept_vec_uop` | CARRIED | §1.1. The closure narrative for the struck `+1` inside the unit is DROPPED-provenance; its prohibition residue (the bound is exactly `VLoadPorts`, no `+1` exists) is carried in the Bound cell |
| §1.1 row `execute_vec_load` | CARRIED | §1.1 |
| §1.1 row `execute_vec_store` | CARRIED | §1.1 |
| §1.1 row `squash` | CARRIED | §1.1 |
| §1.2 row MergeBuffer `alloc_slot` | CARRIED | §1.2 |
| §1.2 row "not produced here" (`vec_exec_context`) | CARRIED | §1.2 |
| Wiring note (router owns `enq_alloc`) | CARRIED | §1.2, after the table |
| Port-name reconciliation | CARRIED | §1.2, as "Port names". The rename debate and closure narrative inside the unit are DROPPED-provenance; the convention (both names denote the same edge) is carried |
| Gate note (NSQ head priority) | CARRIED | §1.2 |
| §1.3 lead (the delivery-done notification) | CARRIED | §1.3 |
| §1.3 census row `set_store_delivery_done` | CARRIED | §1.3 |

### §2 Internal State and the Flow Count

| Source unit | Disposition | Twin location / note |
|---|---|---|
| State row iq-idx latch (the tracking entry) | CARRIED | §2, including the `uopNum` kind-split (notation, quoted from Block §2.1) and the free-condition statement |
| State row `fs_idx` dispatch latch | CARRIED | §2, including the mismatch behaviour |
| State row `pending_*` | CARRIED | §2 |
| Flow-count lead (`nsLsElem ≤ MaxFlowNum`) | CARRIED | §2. The lead's normative-home framing is carried as "This §2 states the `flowNum` formula"; the deleted back-pointer history inside the unit is DROPPED-provenance |
| Flow row `UNIT_STRIDE` | CARRIED | §2 |
| Flow row `UNIT_STRIDE_WHOLE` | CARRIED | §2, including the `EEW = 64` constraint, the decode override, and the store-side statements. The rejected-alternative discussion inside the unit is DROPPED-rationale |
| Flow row `STRIDED` | CARRIED | §2 |
| Flow row `INDEXED` | CARRIED | §2 |
| Flow row `SEGMENT(nf)` | CARRIED | §2. The struck-form narrative inside the unit is DROPPED-provenance; the fixed count and the `uopNum` placement are carried |
| Flow row `SEGMENT_STRIDED(nf)` | CARRIED | §2. The golden-reference macro rationale inside the unit is DROPPED-rationale; the EMUL arm statement is carried |
| Flow row `SEGMENT_INDEXED(nf)` | CARRIED | §2. Same note as the strided row: the LMUL arm statement is carried |
| Post-table paragraph (participation application) | CARRIED | §2 |
| Zero-participation paragraph | CARRIED | §2. The wedge narrative is compressed to its consequence statement (the uop never completes; its entries never free) |
| Natural-alignment invariant paragraph | CARRIED | §2 |
| `nf` lead line | CARRIED | §2 |
| `nf` bullet 1 (domain, −1 encoding) | CARRIED | §2 |
| `nf` bullet 2 (`nf = 0` hard raise) | CARRIED | §2. The golden-reference macro rationale inside the unit is DROPPED-rationale; the encoding fact (field 0 means 1 field, segment-ness derives from `nf ≠ 0`) is carried as a statement |
| `nf` bullet 3 (count unit, non-segment flag) | CARRIED | §2, as twin bullets 3 and 4 |

### §3.1 Dispatch accept

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.1 #1 contract assertions | CARRIED | §3.1 #1. The stale parenthetical that names `uopIdx` as the free edges' last-test input is DROPPED-provenance: the last test is dissolved (§3.2 #4), and consecutiveness is carried without it |
| §3.1 #2 reservation request and admission conjunction | CARRIED | §3.1 #2, including the fault-record allocation. The struck post-take form and the superseded record-depth gate inside the unit are DROPPED-provenance; the conjunction is carried in its current form |
| §3.1 #3 latch the iq idx only | CARRIED | §3.1 #3 |
| §3.1 #4 masked-off flows allocate nothing | CARRIED | §3.1 #4 |

### §3.2 Load uop issue

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.2 #1 accept, no state marked, no `vec_exec_context` fire | CARRIED | §3.2 #1 |
| §3.2 #2 Vector-LDU coalescing, LRQ allocation, ordering gates and marks | CARRIED | §3.2 #2 |
| §3.2 #3 replay via the LRQ, joint case, AMO exception | CARRIED | §3.2 #3 |
| §3.2 #4 uop-record lifetime | CARRIED | §3.2 #4. The zero-participation case list is carried in the corrected form (`vstart == vl`) per §2's own amendment; this item's `vstart ≥ vl` wording conflicts with §2 and the §3.1 #1 raise, and §2 governs |

### §3.3 Store uop issue and the free condition

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.3 #1 accept, no flag marked, `executed` tracks STA progress | CARRIED | §3.3 #1 |
| §3.3 #2 Vector-STA cflows, PSQ allocation, credit release, the map | CARRIED | §3.3 #2. Judgment: the source's bare "(§3.5)" for the STD routing loop is resolved to StoreUnit §3.5, the delivery section the source itself cites at §1.3 |
| §3.3 #3 uop-record free condition | CARRIED | §3.3 #3. The retired-wording narrative inside the unit is DROPPED-provenance; the condition, the resolution via the latch, and the no-loop statement are carried |
| §3.3 #4 Nacked cflow never re-enters | CARRIED | §3.3 #4 |

### §3.4 Addressing modes

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Chunk-offset paragraph | CARRIED | §3.4 lead |
| Row `UNIT_STRIDE` | CARRIED | §3.4 |
| Row `UNIT_STRIDE_WHOLE` | CARRIED | §3.4 |
| Row `STRIDED` | CARRIED | §3.4 |
| Row `INDEXED` | CARRIED | §3.4 |
| Row `SEGMENT(nf)` | CARRIED | §3.4. The struck cross-family flag inside the unit is DROPPED-provenance; the payload-carry statement is carried |
| Row `SEGMENT_STRIDED(nf)` | CARRIED | §3.4 |
| Row `SEGMENT_INDEXED(nf)` | CARRIED | §3.4 |
| Destination byte offsets paragraph, with the SEW≠EEW composition | CARRIED | §3.4. The retired flow-era name note inside the unit is DROPPED-provenance |

### §3.5 Squash

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.5 #1 range drop of the tracking entries, late-notification rule | CARRIED | §3.5 #1 |
| Amendment blockquote (mark/drain alignment, replay-free) | CARRIED | §3.5, as the unnumbered "Replay-free" paragraph. The blockquote's amendment history and its mark/drain restatement are DROPPED-provenance (the mechanism stands at §3.5 #1); the replay-free statement is functional and is carried |
| §3.5 #2 no double-cancel | CARRIED | §3.5 #2 |
| §3.5 #3 `vstart` three-case | CARRIED | §3.5 #3 |
| Amendment blockquote (index-unit correction note) | DROPPED-provenance | A note about a correction to the source text; §3.5 #3 carries the SEW form |

### §3.6 Per-uop completion

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.6 paragraph (observational completion, free-edge resolution) | CARRIED | §3.6 |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Timing row `accept_vec_uop` → latch / echo | CARRIED | §4 |
| Timing row `accept_vec_uop` → `alloc_slot` | CARRIED | §4 |
| Timing row `execute_vec_load` accept → residence ends | CARRIED | §4 |
| Timing row `execute_vec_store` accept → no mark | CARRIED | §4 |
| Timing row delivery-done → residence ends | CARRIED | §4 |
| Timing row `squash` → entries dropped | CARRIED | §4 |
| Timing row per-cycle accept bound | CARRIED | §4 |
| Budgets paragraph (accept pacing vs cflow generation) | CARRIED | §4 |

### §4.1 Ordering and Policy Rules

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Cross-reference (numbering) note | DROPPED-provenance | Meta-commentary about citations of this file. The twin preserves the item numbering by the set's rule, so the citations resolve unchanged |
| §4.1 #1 reservation-versus-participation | CARRIED | §4.1 #1 |
| §4.1 #2 load completion is per-uop | CARRIED | §4.1 #2 |
| §4.1 #3 `vstart` preservation | CARRIED | §4.1 #3 |
| §4.1 #4 tail treatment | CARRIED | §4.1 #4 |
| §4.1 #5 whole-chunk load-only, `EEW = 64`, decode override both sides | CARRIED | §4.1 #5 |
| §4.1 #6 cflow-order freedom, ordered carve-out | CARRIED | §4.1 #6 |
| §4.1 #7 no same-uop matching | CARRIED | §4.1 #7 |

### §5 Simplifications and Explicitly Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Not in the replay path | CARRIED | §5 |
| Cflow formation is not here | CARRIED | §5 |
| Vector-store LFST entries CSR-gated | CARRIED | §5 |
| No register reads here | CARRIED | §5 |
| No `HybridUnit`, `isLastElem` not modeled | CARRIED | §5 |
| Out-of-scope line | CARRIED | §5 |

### §6 Test Obligations (test map — the twin has no test section)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §6 heading and test-directory line | TEST-MAPPED | The rows below |
| `test_fs_idx_latch.py` | TEST-MAPPED | §2 (dispatch latch), §3.1 #2 |
| `test_mode_unit_stride.py` | TEST-MAPPED | §3.4 (`UNIT_STRIDE`, `UNIT_STRIDE_WHOLE` rows), §2 (flow table, alignment invariant), §3.1 #1, §4.1 #5 |
| `test_mode_strided.py` | TEST-MAPPED | §3.4 (`STRIDED` row), §2 |
| `test_mode_indexed.py` | TEST-MAPPED | §3.4 (`INDEXED` row), §2 |
| `test_indexed_ordered_store.py` | TEST-MAPPED | §4.1 #6, §3.4 (`INDEXED` row) |
| `test_indexed_width.py` | TEST-MAPPED | §3.4 (`INDEXED` row), §1.1 (execute payloads) |
| `test_mode_segment.py` | TEST-MAPPED | §2 (`nf` domain, segment rows), §3.4 (segment rows), §3.1 #1 |
| `test_uopidx_dest_order.py` | TEST-MAPPED | §3.1 #1 (consecutive `uopIdx`), §3.4 (segment rows) |
| `test_flow_count_table.py` | TEST-MAPPED | §2 (flow table) |
| `test_alloc_contract.py` | TEST-MAPPED | §3.1 #1, §3.1 #2, §1.2 (`alloc_slot`) |
| `test_exec_context.py` | TEST-MAPPED | §1.2 (not-produced row), §3.2 #1 |
| `test_iq_entry_record.py` | TEST-MAPPED | §2 (iq-idx latch), §3.2 #4, §3.3 #3 |
| `test_uop_record_free.py` | TEST-MAPPED | §3.3 #3, §3.2 #4, §3.5 #1 |
| `test_iq_idx_thread_isolation.py` | TEST-MAPPED | §2 (iq-idx latch), §3.1 #3 |
| `test_record_free_and_vacuous.py` | TEST-MAPPED | §2 (zero-participation), §3.2 #4, §3.6 |
| `test_cflow_formation.py` | TEST-MAPPED | Cross-reference only in the source: the tests live in LoadUnit/StoreUnit §6. This twin's stake is the boundary statements at §3.2 #2 and §3.3 #2 |
| `test_squash.py` | TEST-MAPPED | §3.5 #1, §3.5 #2 |
| `test_mark_drain.py` | TEST-MAPPED | §3.5 #1 |
| `test_vec_replay_birth.py` | TEST-MAPPED | §0 (`vec_replay` identity), §3.2 #3 |
| `test_vec_replay_relatch.py` | TEST-MAPPED | §3.1 #3, §1.1 (`execute_vec_store`), §3.2 #3 (AMO exception) |
| `test_nf_encoding.py` | TEST-MAPPED | §2 (`nf` domain), §3.1 #1 |

### §7 v1 Delta (register — dropped wholesale)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Lead paragraph (new versus v1) | DROPPED-provenance | History. The scalar-path bypass statement's scope home is twin §0 (this block handles vector uops only) |
| Superseded-mechanisms paragraph | DROPPED-provenance | The live forms stand at §3.2/§3.3 (no flow loops), §3.3 #2 (the map), §3.1 #2 (per-uop entries), §3.1 #4 (masked-off), §1.2 (`dest_vec_reg`), §3.2 #1 (context producer), §3.6 (per-uop mark), §5 (LFST), §3.3 #3 (entry-driven retry) |
| Struck row: `uops[rob_idx]` record key | DROPPED-provenance | Mechanism home §2 (iq-idx latch) |
| Struck row: record-key load-side corollary | DROPPED-provenance | Mechanism home §2 |
| Struck row: `VecUopEntries` bound | DROPPED-provenance | Mechanism home §2 (the bound is the IQ's own depth) |
| Struck row: `SEGMENT(nf)` per-uop count | DROPPED-provenance | Mechanism home §2 (`SEGMENT` row) |
| Struck row: addressing-row enumeration | DROPPED-provenance | Mechanism home §3.4 |
| Struck row: `vec_exec_context` fired by VectorLSQ | DROPPED-provenance | Mechanism home §1.2 |
| Struck row: execute payloads without a selector | DROPPED-provenance | Mechanism home §1.1 |
| Struck row: record frees at loop-end | DROPPED-provenance | Mechanism home §3.3 #3 |
| Struck row: this block computes cflows | DROPPED-provenance | Mechanism home §0, §5 |
| Struck row: `accept_vec_uop` bound with `+1` | DROPPED-provenance | Mechanism home §1.1, §4 |
| Struck row: load record free condition flag | DROPPED-provenance | Mechanism home §3.2 #4 |
| Struck row: ordering marks on the uop record | DROPPED-provenance | Mechanism home §3.2 #2, §1.1 |
| Struck row: stale `field_idx` flag (landed) | DROPPED-provenance | Mechanism home §3.4 |
| Struck row: assertions retained | DROPPED-provenance | The retained assertions stand at §3.1 #1 |
| Struck row: segment `nf = 0` neutral posture | DROPPED-provenance | Mechanism home §3.1 #1, §2 |
| Wave-2 row: whole-chunk slice straddle (VEC-1) | DROPPED-provenance | Mechanism home §2 (`UNIT_STRIDE_WHOLE` row), §3.1 #1, §3.4, §4.1 #5 |
| Wave-2 row: one wire, two rates (VEC-2) | DROPPED-provenance | Mechanism home §1.1 |
| Wave-2 row: unresolved cross-spec citation (MC-5) | DROPPED-provenance | Mechanism home §4, §1.1 (the bound cites Block §2.3) |
| Wave-2 row: zero-participation uop (R2) | DROPPED-provenance | Mechanism home §2, §3.2 #4, §3.6 |
| Wave-2 row: free-at-accept scope (R5) | DROPPED-provenance | Mechanism home §2 (iq-idx latch row, scope statement) |
| Grill row: whole-chunk `EEW = 64` domain (g-P9) | DROPPED-provenance | Mechanism home §2 (`UNIT_STRIDE_WHOLE` row) |
| Grill row: `VecUopEntries` sizing (g-V3) | DROPPED-provenance | Mechanism home §2 |
| Grill row: delivery-done surface (g-V4) | DROPPED-provenance | Mechanism home §1.3, §3.3 #3 |
| Grill row: map builder (g-15) | DROPPED-provenance | Mechanism home §3.3 #2 |
| Grill row: operand-set transport (g-V5) | DROPPED-provenance | Mechanism home §3.2 #2 |
| Grill row: load-record free condition (g-V1) | DROPPED-provenance | Mechanism home §3.2 #4 |

### §8 Open Items (register — all closed; dropped wholesale)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §8 #1 record free condition | DROPPED-provenance | Mechanism home §3.2 #4, §2 |
| §8 #2 free-condition wording | DROPPED-provenance | Mechanism home §3.3 #3 |
| §8 #3 record sizing rule | DROPPED-provenance | Mechanism home §2 |
| §8 #4 delivery-done surface | DROPPED-provenance | Mechanism home §1.3, §3.3 #3 |
| §8 #5 operand-set transport | DROPPED-provenance | Mechanism home §3.2 #2 |
| §8 #6 the `+1` bound | DROPPED-provenance | Mechanism home §1.1, §4 |
| §8 #7 port-name convention | DROPPED-provenance | Mechanism home §1.2 ("Port names") |
| §8 #8 segment kind with `nf = 0` | DROPPED-provenance | Mechanism home §3.1 #1, §2 |
| §8 #9 `field_idx` payload carry | DROPPED-provenance | Mechanism home §3.4 |
| §8 #10 whole-chunk domain, two-file fix | DROPPED-provenance | Mechanism home §2 (`UNIT_STRIDE_WHOLE` row) |
| §8 #11 replay after residence ends | DROPPED-provenance | Mechanism home §3.2 #3, §5 |

### VectorLSQ totals

| Disposition | Units |
|---|---|
| CARRIED | 102 |
| TEST-MAPPED | 22 |
| DROPPED-provenance | 47 |
| DROPPED-rationale | 0 |
| UNCLASSIFIED | 0 |
| **Total** | **171** |

DROPPED-rationale is zero at whole-unit granularity: three units carry a rationale part that is dropped inside a CARRIED unit (the §2 `UNIT_STRIDE_WHOLE` row's rejected alternative, the §2 segment rows' golden-reference rationale, and the §2 `nf` bullet's golden-reference rationale), each noted at its entry.

## LoadQueueReplay (LRQ) — `LSQv2_LoadQueueReplay_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Behavioral-reference line (XS) | DROPPED-provenance | — |
| gem5 reference line | DROPPED-provenance | — |
| "ADRs carried" line | DROPPED-provenance | The decisions stand as statements in twin §0 |
| Parent spec line | CARRIED | Twin header block (short-name form) |
| Wiring parent line | CARRIED | Twin header block |
| Support library line | CARRIED | Twin header block |
| Implementation line | CARRIED | Twin header block |
| Consumes / Produces lines | CARRIED | Twin header block. Not present in the source header; derived from §1 (judgment call, flagged in the batch report) |
| Introduction ¶1 (one entry for each cflow, generation to completion) | CARRIED | Twin introduction ¶1 |
| Introduction ¶2 (LRQ-full stall at the source, no NSQ/ORB) | CARRIED | Twin introduction ¶2 |

### §0 Design decisions (13 bullets)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| One entry for each cflow, born at generation | CARRIED | §0 |
| No per-thread partition (one shared array, one free list) | CARRIED | §0 |
| Six frontiers, four consumed here | CARRIED | §0 |
| Every wake may be spurious | CARRIED | §0 |
| TLBI stale mark lives on the entry | CARRIED | §0 |
| No load-completion gate on `visibility` | CARRIED | §0 |
| Selection is banked | CARRIED | §0 |
| Commit gate is a selection predicate | CARRIED | §0 |
| `C_DM` waits on a level, not a wake | CARRIED | §0 |
| The breaker is the settled escape | CARRIED | §0 |
| Echo bits guard the free | CARRIED | §0 |
| Condemnation replaces eras | CARRIED | §0 |
| No RAR handle exists | CARRIED | §0 |

### §1 Interface

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (CalleeIfcCL form) | CARRIED | §1 lead |
| §1.1 row `enqueue` | CARRIED | §1.1 |
| §1.1 row `generation_alloc` | CARRIED | §1.1. The source's width-bound parenthetical moved from the payload cell to the semantics cell (judgment call, flagged in the batch report) |
| §1.1 row `generation_hold` | CARRIED | §1.1 |
| §1.1 row `write_resolved_addr` | CARRIED | §1.1 |
| §1.1 row `squash_cancel` | CARRIED | §1.1 |
| §1.1 row `replay_kill` | CARRIED | §1.1 |
| §1.1 row `tlbi_inv` | CARRIED | §1.1 |
| §1.1 struck early-fired row | CARRIED | §1.1. Carried as a functional absence statement (no early-fired write edge) |
| §1.1 row `mdp_wakeup` | CARRIED | §1.1 |
| §1.1 row `dcache_echo_issued` | CARRIED | §1.1 |
| §1.1 row `dcache_echo_landed` | CARRIED | §1.1 |
| §1.1 row `tlb_echo_issued` | CARRIED | §1.1 |
| §1.1 row `tlb_echo_landed` | CARRIED | §1.1 |
| §1.2 row `st_addr_ready` frontier | CARRIED | §1.2 |
| §1.2 row `drain` frontier | CARRIED | §1.2 |
| §1.2 row `visibility` frontier | CARRIED | §1.2 |
| §1.2 row `data_ready` frontier | CARRIED | §1.2 |
| §1.2 row `rob_head` | CARRIED | §1.2 |
| §1.2 row `rar_full`, `ld_wb_ptr` | CARRIED | §1.2 |
| §1.2 row `raw_full`, `visibility` frontier | CARRIED | §1.2 |
| §1.2 row `tlb_walk_done` | CARRIED | §1.2 |
| §1.2 row `sq_empty` | CARRIED | §1.2 |
| §1.2 row `dcache_load_pa_rdy[bank]` | CARRIED | §1.2 |
| §1.2 row `free_count` | CARRIED | §1.2 |
| §1.2 design-principle paragraph (every wake may be spurious) | CARRIED | §1.2 |
| §1.3 amendment note above the output table | DROPPED-provenance | Amendment record; the outputs stand at §1.3 |
| §1.3 row `reissue_out` | CARRIED | §1.3 |
| §1.3 row `stale_count` / `has_stale` | CARRIED | §1.3 |
| §1.3 deleted-output row | CARRIED | §1.3. Carried as a functional absence statement (no such output; no `state_coalesce` query) |
| §1.4 kill-notification paragraph | CARRIED | §1.4 |
| §1.4 "Latency rationale" paragraph | DROPPED-rationale | The functional timing statements stand at §1.4 "Timing shape" |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §2 preamble (one shared structure, global index, owner field) | CARRIED | §2 lead |
| §2 row `entries[i].allocated` | CARRIED | §2 |
| §2 row `entries[i].scheduled` | CARRIED | §2 |
| §2 row `entries[i].pass_in_flight` | CARRIED | §2 |
| §2 row `entries[i].committed` | CARRIED | §2 |
| §2 row `entries[i].commit_priv` | CARRIED | §2 |
| §2 row `entries[i].release_owed` | CARRIED | §2 |
| §2 row `entries[i].uop` | CARRIED | §2 |
| §2 row `entries[i].cflow` | CARRIED | §2 |
| §2 row `entries[i].cluster_id` / `entries[i].iq_local_id` | CARRIED | §2 |
| §2 row `entries[i].resolved_addr` | CARRIED | §2 |
| §2 row `entries[i].memory_type` | CARRIED | §2 |
| §2 row `entries[i].mb_link` | CARRIED | §2 |
| §2 row `entries[i].cause` | CARRIED | §2 |
| §2 row `entries[i].blocking` | CARRIED | §2 |
| §2 row `entries[i].block_ref` | CARRIED | §2 |
| §2 row `entries[i].tlb_hint_id` | CARRIED | §2. The source's ambiguous "(§3.2 #1 filter)" cite is not carried (judgment call, flagged in the batch report) |
| §2 row `rar_reg` (DELETED) | CARRIED | §2. Carried as a functional absence statement (no RAR-association field) |
| §2 row `entries[i].stale` | CARRIED | §2 |
| §2 row `early_fired` (STRUCK) | CARRIED | §2. Carried as a functional absence statement (no early-fired bit in the entry) |
| §2 row `free_list` | CARRIED | §2 |
| §2 row `entries[i].echo_pending` | CARRIED | §2 |
| §2 row `entries[i].tlb_echo_pending` | CARRIED | §2 |
| §2 row `entries[i].req_condemned` | CARRIED | §2 |
| §2 row `breaker_last_victim` | CARRIED | §2 |
| §2 row `breaker_pending` | CARRIED | §2 |
| §2 row `stale_last[bank]` | CARRIED | §2 |
| §2 row `rr_last_served[bank]` | CARRIED | §2 |
| §2 "Split kept" note | DROPPED-rationale | The split stands as the §2 field rows themselves |
| §2 mutation-discipline paragraph | CARRIED | §2 closing paragraph |

### §3 Functionalities

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.1 birth paragraph (`generation_alloc` at the source, partial accept) | CARRIED | §3.1 |
| §3.1 fate kind 1 Complete (free) | CARRIED | §3.1 #1 |
| §3.1 fate kind 2 Replay (reuse) | CARRIED | §3.1 #2 |
| §3.1 closing paragraphs (flushed-range drop, exactly-once termination) | CARRIED | §3.1 |
| §3.2a body (no visibility gate, store-side hold, RAW key, nuke = squash+refetch) | CARRIED | §3.2a |
| §3.2a "Why the replacement is sound" paragraph | DROPPED-rationale | The mechanism stands at §3.2a |
| §3.2a test bullet | TEST-MAPPED | §3.2a; verified by `test_visibility_gate.py` (§6) |
| §3.2 lead (frontier ownership) | CARRIED | §3.2 lead |
| §3.2 row `C_FF` | CARRIED | §3.2 |
| §3.2 row `C_TM` | CARRIED | §3.2 |
| §3.2 row `C_MA` | CARRIED | §3.2 |
| §3.2 row `C_ST` | CARRIED | §3.2 |
| §3.2 row `C_SMF` | CARRIED | §3.2 |
| §3.2 row `C_SO` | CARRIED | §3.2 |
| §3.2 row `C_RAR` | CARRIED | §3.2 |
| §3.2 row `C_RAW` | CARRIED | §3.2 |
| §3.2 row `C_DM` | CARRIED | §3.2 |
| §3.2 post-table paragraph (Block §0 predicate-row cite) | CARRIED | §3.2 |
| §3.2 post-table paragraph (`block_ref` liveness gate) | CARRIED | §3.2 |
| §3.2 post-table paragraph (ring-distance pointer to VSQ §3.3b) | CARRIED | §3.2 |
| §3.3 candidate predicate | CARRIED | §3.3 |
| §3.3 stale class | CARRIED | §3.3 |
| §3.3 per-bank bounded stale drain | CARRIED | §3.3 |
| §3.3 commit gate | CARRIED | §3.3 |
| §3.3 ready gate | CARRIED | §3.3 |
| §3.3 banked selection Stages 1–2 | CARRIED | §3.3 |
| §3.3 amendment blockquote 1 | DROPPED-provenance | Amendment record; functional content at §3.3 body |
| §3.3 amendment blockquote 2 | DROPPED-provenance | Amendment record; functional content at §1.1 / §2 |
| §3.3 amendment blockquote 3 | DROPPED-provenance | Amendment record; functional content at §3.3 body |
| §3.4 kind 1 data-return completion | CARRIED | §3.4 #1 |
| §3.4 kind 2 nuke | CARRIED | §3.4 #2 |
| §3.4 kind 3 IO/device completion | CARRIED | §3.4 #3 |
| §3.5 squash predicate | CARRIED | §3.5 |
| §3.5 vacuous delivery | CARRIED | §3.5 |
| §3.5 free ownership | CARRIED | §3.5 |
| §3.5 nuke case | CARRIED | §3.5 |
| §3.5 drained frees | CARRIED | §3.5 |
| §3.5 replay-free kill | CARRIED | §3.5 |
| §3.5 free rule (`C_KILLED ∧ ¬echo_pending ∧ ¬tlb_echo_pending`) | CARRIED | §3.5 |
| §3.5 breaker-pending clear | CARRIED | §3.5 |
| §3.5 kill-window membership | CARRIED | §3.5 |
| §3.6 mark | CARRIED | §3.6 |
| §3.6 eligibility on the mark | CARRIED | §3.6 |
| §3.6 serialization | CARRIED | §3.6 |
| §3.6 condemnation (`req_condemned`) | CARRIED | §3.6 |
| §3.6 LoadUnit annulment composition | CARRIED | §3.6 |
| §3.6 fresh-result clear | CARRIED | §3.6 |
| §3.6 transport | CARRIED | §3.6 |
| §3.7 compensation (LoadUnit-owned) | CARRIED | §3.7 |
| §3.7 replay-free exception | CARRIED | §3.7 |
| §3.8 capacity | CARRIED | §3.8 |
| §3.8 partial accept | CARRIED | §3.8 |
| §3.8 liveness statements (wake producers, settled escape, `data_ready` ≠ `drain`, third resident class) | CARRIED | §3.8 |
| §3.8 liveness proof / induction framing | DROPPED-rationale | The functional obligations stand at §3.8 "Liveness" |
| §3.8 F1 near-full discharge | CARRIED | §3.8 |
| §3.9 pending latch | CARRIED | §3.9 |
| §3.9 detection (i) / (ii) / (iii) | CARRIED | §3.9 |
| §3.9 extended class (ii′) / (iii′) | CARRIED | §3.9 |
| §3.9 rotation | CARRIED | §3.9 |
| §3.9 victim selection | CARRIED | §3.9 |
| §3.9 no-victim case | CARRIED | §3.9 |
| §3.9 invocation (`violation_signal(kind=breaker, …)`) | CARRIED | §3.9 |

### §4 Timing / Concurrency

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §4 timing table (blocking evaluation, selection bounds) | CARRIED | §4 |
| §4 intra-pass order steps (0)–(6) with (3a) | CARRIED | §4 |
| §4 selection-visibility rule | CARRIED | §4 |
| §4 replay-free ordering | CARRIED | §4 |
| §4 layer mapping | CARRIED | §4 |

### §5 Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §5 scope bullets | CARRIED | §5 |

### §6 Tests (no twin §6; all rows TEST-MAPPED)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `test_enqueue_kinds.py` | TEST-MAPPED | §3.1 |
| `test_rar_lifetime.py` | TEST-MAPPED | §3.1, §2 (no RAR-association field) |
| `test_generation_hold.py` | TEST-MAPPED | §1.1, §3.8 |
| `test_cause_wake_matrix.py` | TEST-MAPPED | §3.2 |
| `test_pass_order_placement.py` | TEST-MAPPED | §4 |
| `test_priority.py` | TEST-MAPPED | §3.3 |
| `test_replay_from_entry.py` | TEST-MAPPED | §3.1, §3.3 |
| `test_vec_cflow_identity.py` | TEST-MAPPED | §2, §3.1 |
| `test_generation_handle.py` | TEST-MAPPED | §1.1, §3.1 |
| `test_no_double_inflight.py` | TEST-MAPPED | §2, §3.3 |
| `test_early_fired_write_edges.py` | TEST-MAPPED | §1.1, §2 (absence statements) |
| `test_tlbi_ports.py` | TEST-MAPPED | §1.1, §3.6 |
| `test_payload_completeness.py` | TEST-MAPPED | §1.1, §1.3 |
| `test_visibility_gate.py` | TEST-MAPPED | §3.2a |
| `test_smf_wake.py` | TEST-MAPPED | §3.2 |
| `test_replay_free_frontier_hold.py` | TEST-MAPPED | §3.5 |
| `test_tlbi_stale.py` | TEST-MAPPED | §3.6 |
| `test_stale_bound.py` | TEST-MAPPED | §3.3 |
| `test_early_complete_dedupe.py` | TEST-MAPPED | §3.7 |
| `test_spurious_wake.py` | TEST-MAPPED | §1.2, §3.2 |
| `test_liveness_stress.py` | TEST-MAPPED | §3.8 |
| `test_squash.py` | TEST-MAPPED | §3.5 |
| `test_io_dev_head_gate.py` | TEST-MAPPED | §3.3 |
| `test_lrq_full_breaker.py` | TEST-MAPPED | §3.9 |
| `test_lrq_breaker_cross_tid.py` | TEST-MAPPED | §3.9 |
| `test_reissue_cross_tid.py` | TEST-MAPPED | §3.3 |
| `test_banked_selection.py` | TEST-MAPPED | §3.3 |

### §7–§8 Registers

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §7 v1 delta section | DROPPED-provenance | Delta record; the current mechanisms stand at their §3 homes |
| §8 tombstone register | DROPPED-provenance | Tombstone record; each retired mechanism's absence is stated at its §1/§2 home |

### LRQ totals

| Disposition | Units |
|---|---|
| CARRIED | 142 |
| TEST-MAPPED | 28 |
| DROPPED-provenance | 9 |
| DROPPED-rationale | 4 |
| UNCLASSIFIED | 0 |
| **Total** | **183** |

## VLQ — `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Parent spec line | CARRIED | Twin header block (short-name form) |
| Wiring parent line | CARRIED | Twin header block |
| Behavioral-reference line (XS) | DROPPED-provenance | — |
| gem5 reference line | DROPPED-provenance | No functional content (a non-reference) |
| Implementation line | CARRIED | Twin header block |
| "ADRs carried" banner | DROPPED-provenance | The decisions stand as statements in twin §0 |
| Amendment blockquote (citation-form ruling) | DROPPED-provenance | — |
| Introduction ¶ (per-uop ledger, completion-driven free, `ld_wb_ptr`) | CARRIED | Twin introduction ¶¶1–2 |

### §0 Inherited Frozen Decisions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant lead line | CARRIED | §0 lead |
| Per-uop allocation (one entry per load uop, freed at completion) | CARRIED | §0 bullet 1 |
| AMO exception (entry held past completion, no fresh `lq_idx`) | CARRIED | §0 bullet 2 |
| SUPERSEDED range-reservation text inside the AMO bullet | DROPPED-provenance | Retired mechanism; the per-uop form stands at §0 bullet 1 |
| D-1=B (one ROB entry per vector instruction; `lq_idx` is the key) | CARRIED | §0 bullet 3 |
| V6 / I2 (widths from Block §2; no local constants; `nsLsElem` not consumed) | CARRIED | §0 bullet 4, §1 lead |
| V13 (`VLQSize` parity/minimal values) | DROPPED-provenance | Superseded sizing; the per-uop bound form stands at §0 bullet 1 |
| I5 (≤ 1 call per interface per cycle; multi-entry payloads) | CARRIED | §0 bullet 5 |
| I6 (det=1; walks iterate by entry index) | CARRIED | §0 bullet 5 |
| SUPERSEDED I12 text (LRQ capacity budgeting) | DROPPED-provenance | Superseded; generation backpressure is the LRQ's own statement |
| Parent §3.2 order 1 + the boundary key (range-form `cancel_after`) | CARRIED | §0 bullets 6–7 |
| SUPERSEDED pair-expansion narrative inside that bullet | DROPPED-provenance | Mechanism home: §3.4 range derivation |
| Parent §4.2 (one-cycle mark; parent FSM times the exit) | CARRIED | §0 bullet 8 |
| Named-semantics trap (`committed` = executed, result valid) | CARRIED | Twin introduction ¶3 |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (widths cited from Block §2; age-key space; safe distance) | CARRIED | §1 lead ¶¶2–3 |
| "Never wrapped" wording-correction narrative inside the lead | DROPPED-provenance | The functional residue (wrap legal, monotone counter) is carried at §1 lead ¶3 |
| §1.1 row `enq_alloc` | CARRIED | §1.1 |
| §1.1 row `mark_committed` | CARRIED | §1.1 |
| §1.1 row `dst_initialised_set` | CARRIED | §1.1 |
| §1.1 empty-port row (SUPERSEDED whole-range marking + cross-family note) | DROPPED-provenance | Retired range marking; the per-uop payload agreement stands at the §1.1 `mark_committed` row |
| §1.1 row `cancel_after` | CARRIED | §1.1 |
| §1.1 row `release_amo_hold` | CARRIED | §1.1 |
| §1.1 row `pop_by_retire_pos` | CARRIED | §1.1 |
| §1.2 row `ld_wb_ptr` | CARRIED | §1.2 |
| §1.2 row `free_count` | CARRIED | §1.2 |
| §1.2 row `valid_count` / `empty` / `full` | CARRIED | §1.2 |
| §1.2 row `recovering` | CARRIED | §1.2 |
| §1.3 statement (no outputs) | CARRIED | §1.3 |
| §1.3 latency rationale paragraph | CARRIED | §1.3, restated as per-port latency statements |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §2 lead (per-thread `state_vlq[tid]` bundle) | CARRIED | §2 lead |
| SQ scope note + static-partition paragraph | CARRIED | §2 ¶2 |
| No-local-recovery-state statement (parent FSM drives §3.4) | CARRIED | §2 ¶3 |
| `recovering_step` removal record | DROPPED-provenance | The no-state statement stands at §2 ¶3 |
| §2 row `entries[i]` | CARRIED | §2 table |
| §2 row `entries[i].allocated` | CARRIED | §2 table |
| §2 row `entries[i].rob_idx` | CARRIED | §2 table |
| §2 row `entries[i].isvec` | CARRIED | §2 table |
| §2 row `entries[i].fs_idx` | CARRIED | §2 table |
| §2 row `entries[i].amo_hold` | CARRIED | §2 table |
| §2 row `entries[i].committed` | CARRIED | §2 table |
| §2 row `entries[i].dst_initialised` | CARRIED | §2 table (record-only statement carried in full) |
| §2 row `entries[i].retired` | CARRIED | §2 table (record-only statement carried in full) |
| §2 SUPERSEDED range-head row | DROPPED-provenance | Retired mechanism; the per-uop form stands at §0 bullet 1 |
| §2 row `entries[i].debug_paddr` | CARRIED | §2 table |
| §2 row `state_enq_ptr` | CARRIED | §2 table |
| §2 row `state_deq_ptr` | CARRIED | §2 table |
| §2 row `state_retire_pos` | CARRIED | §2 table |
| §2 row `pending_*` | CARRIED | §2 table |
| §2 row `free_count_reg` | CARRIED | §2 table |
| Mutation discipline paragraph | CARRIED | §2 closing paragraph |

### §3.1 Dispatch allocation

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 Admission | CARRIED | §3.1 #1 |
| #1 `ls_insts` elimination narrative | DROPPED-provenance | The no-per-instruction-record-term residue is carried at §3.1 #1 |
| #2 Allocation | CARRIED | §3.1 #2 |
| #3 Index return | CARRIED | §3.1 #3 |
| #4 Defensive asserts | CARRIED | §3.1 #4 |

### §3.2 Completion marking

| Source unit | Disposition | Twin location / note |
|---|---|---|
| #1 Mark rules and same-cycle cancel precedence | CARRIED | §3.2 #1 |
| #2 Vector per-uop mark; zero-participation vacuous completion; never-completing hold; `vstart` tri-state; faulting completes | CARRIED | §3.2 #2 |

### §3.3 Completion-driven dequeue

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Scan paragraph (three-class walk, bound, stop condition) | CARRIED | §3.3 |
| The free rule's hold paragraph (echo hold, delivery form, visibility, replay-free neutrality, AMO hold) | CARRIED | §3.3 |
| The accepted-stall argument inside the hold paragraph | DROPPED-rationale | The stall statement and its termination conditions are carried at §3.3 |
| Bullet: why completion-driven and not retire-driven | CARRIED | §3.3 bullet 1 (the `ld_wb_ptr` meaning statement; the XS comparison clause is not carried) |
| Bullet: same-cycle redirect masking | CARRIED | §3.3 bullet 2 |
| Bullet: freed entries return at the next edge | CARRIED | §3.3 bullet 3 |

### §3.4 Redirect cancel and recovery

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Preamble (the squash delivers the mark) | CARRIED | §3.4 lead |
| Step 1 row (cancel-MARK) | CARRIED | §3.4 table |
| Step 2 row (forward-only, no rollback) | CARRIED | §3.4 table |
| Step 3 row (redirect report) | CARRIED | §3.4 table |
| Range derivation paragraph | CARRIED | §3.4 (the pair-key retirement record inside it is provenance; the kill form it names is carried at step 1) |
| Multi-step-phase retirement note | CARRIED | §3.4 closing note (functional residue: one-cycle mark; `state_deq_ptr` never moves in recovery) |
| Replay-free paragraph (no VLQ kill) | CARRIED | §3.4 closing paragraph |

### §3.5 `pop_by_retire_pos`

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Lead (frozen sink, no freeing effect) | CARRIED | §3.5 lead |
| Item 1 (watermark, per-call jump bound, retire record) | CARRIED | §3.5 #1 |
| Item 2 (retire-ordering assertion and its four exemptions) | CARRIED | §3.5 #2 |
| Item 2 "why this is an invariant" proof sketch | DROPPED-rationale | The assertion and its stated assumption are carried at §3.5 #2 |
| Item 2 stated assumption (retirement implies visible completion) | CARRIED | §3.5 #2 |
| Item 3 (`youngest_seqnum` diagnostic mirror) | CARRIED | §3.5 #3 |
| `is_not_before` paragraph | CARRIED | §3.5 |
| `older_stores_scanned` paragraph | CARRIED | §3.5 (functional residue: the hold gates nothing here; RAW registration carries the window; the visibility condition is the release key) |
| `commit_loads` frees nothing paragraph (incl. the zero-participation restatement) | CARRIED | §3.5 closing paragraph (restatement carried per the 1:1 ruling) |

### §3.6 Exports and observability

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Exports and counters paragraph | CARRIED | §3.6 |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §4.1 steps 1–6 (intra-pass order) | CARRIED | §4.1 |
| §4.1 same-cycle hazards sentence | CARRIED | §4.1 closing paragraph |
| §4.2 latency table (5 rows) | CARRIED | §4.2 (the fault-completion row carries the corrected, hold-qualified form) |
| §4.2 layer mapping table | CARRIED | §4.2 |
| §4.3 recovery timeline paragraph | CARRIED | §4.3 |

### §5 Simplifications / Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet: no `LSQEnqWidth` pointer vector | CARRIED | §5 bullet 1 |
| Bullet: dequeue walk bound `VLQSize` (incl. the scan cost bound) | CARRIED | §5 bullet 2 (cost derivation compressed to its bound statements) |
| Bullet: no cflow state (incl. the two RAR-lifetime consequences) | CARRIED | §5 bullet 3 |
| Bullet: no `debug_mmio` bit | CARRIED | §5 bullet 4 |
| Bullet: no dedicated `lqDeq` event port | CARRIED | §5 bullet 5 |
| Bullet: out-of-scope list | CARRIED | §5 bullet 6 |

### §6 Test Obligations

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §6 lead (red tests first; parity and minimal configs) | TEST-MAPPED | All rows below, at their named sections |
| `test_fifo_alloc_dealloc.py` | TEST-MAPPED | §3.1, §2 (`free_count_reg`) |
| `test_per_uop_alloc.py` | TEST-MAPPED | §0 bullets 1 and 3, §3.1 |
| `test_completion_driven_dequeue.py` | TEST-MAPPED | §3.2, §3.3 |
| `test_zero_participation_completion.py` | TEST-MAPPED | §3.2 #2, §3.5 |
| `test_redirect_uop_cancel.py` | TEST-MAPPED | §3.4, §3.3 |
| `test_mark_drain.py` | TEST-MAPPED | §3.4 step 1, §3.3 |
| `test_ldwbptr_monotonicity.py` | TEST-MAPPED | §1.2, §3.3 |
| `test_retire_watermark.py` | TEST-MAPPED | §3.5 |
| `test_retired_bit.py` | TEST-MAPPED | §2 (`retired` row), §3.5 #1 |

### §7 v1 Delta

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet: replaces the v1 order bookkeeping | DROPPED-provenance | Delta record; mechanism home: the whole twin |
| Migration 1 (pop timing) | DROPPED-provenance | Mechanism home: §3.3, §3.5 |
| Migration 2 (`older_stores_scanned` hold) | DROPPED-provenance | Mechanism home: §3.5 |
| Migration 3 (strictly-ordered head-poll) | DROPPED-provenance | Mechanism home: §3.5 (release key); the poll itself is LRQ's |
| Bullet: new exports and the per-uop mark | DROPPED-provenance | Delta framing; mechanism homes: §1.2, §3.2 |
| Zero-participation completion (R2 restatement) | DROPPED-provenance | Mechanism home: §3.2 #2, §3.5 |
| Load age key (`LQIdW` / `LQIdxW` restatement) | DROPPED-provenance | Mechanism home: §1 lead, §2 pointer rows |
| Destination-initialised flag (restatement) | DROPPED-provenance | Mechanism home: §2 `dst_initialised` row, §1.1 |
| Squash boundary is a ROB slot (restatement) | DROPPED-provenance | Mechanism home: §3.4, §1.1 `cancel_after` row |
| Retired v2-draft mechanism note | DROPPED-provenance | Mechanism home: §0 bullet 1 |
| Carry-overs paragraph (spelling, RAW re-key, narrowing) | DROPPED-provenance | Mechanism homes: §1 lead, §3.5, §3.2 #2 |

### §8 Open Items

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `[dst-init-edge]` register entry (closed) | DROPPED-provenance | Closed record; mechanism home: §1.1 `dst_initialised_set` row, §2 |
| Echo-hold delivery register entry (closed resolution record) | DROPPED-provenance | Resolution record; mechanism home: §3.3 hold paragraph |
| Closing paragraph (both entries closed; set-wide items at their own sites) | DROPPED-provenance | — |

### VLQ totals

| Disposition | Units |
|---|---|
| CARRIED | 85 |
| TEST-MAPPED | 10 |
| DROPPED-provenance | 27 |
| DROPPED-rationale | 2 |
| UNCLASSIFIED | 0 |
| **Total** | **124** |

## VSQ — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Parent spec line | CARRIED | Twin header block (short-name form) |
| Wiring parent line | CARRIED | Twin header block (Parent §1.2b rows W1/W12/W13/W17) |
| Body line | CARRIED | Twin header block (Body: PSQ) |
| Behavioral-reference line (XS) | DROPPED-provenance | — |
| gem5-reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| "ADRs carried" banner | DROPPED-provenance | The decisions stand as statements in twin §0; mechanisms at §2/§3 |
| ADR 0058 paragraph | DROPPED-provenance | Functional content carried: fold §2, commit gate §3.2, interval test §3.3b, barrier vacuous pass §3.6 |
| Introduction paragraph | CARRIED | Twin introduction |
| 2026-10-19 amendment note (C-I02) | DROPPED-provenance | — |

### §0 Inherited Frozen Decisions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant line | CARRIED | §0 head |
| R1 bullet | CARRIED | §0 (sq_snap sampling also at §3.1 #2, §3.3a) |
| R1 amended bullet | CARRIED | §0 (gate home §3.2 #1b; struck sub-clauses (a)/(c) and the standing-exchange text dropped with the bullet's provenance) |
| R4 bullet | CARRIED | §0 (mechanisms §3.2 #1a, §3.3b) |
| I1 bullet | CARRIED | §0 (admission §3.1 #1) |
| I17 bullet | CARRIED | §0 (facts §1.3) |
| I18 bullet | CARRIED | §0 (free gate §3.2 #1a (b), §3.6 #4) |
| I15 bullet | CARRIED | §0 |
| I19 bullet | CARRIED | §0 (min-rule also §3.3 step 3) |
| V13 / I2 bullet | CARRIED | §0 (partition also §2) |
| ADR 0043 §10 (placeholders) bullet | CARRIED | §0 (mechanism §3.6) |
| I5/I6 bullet | CARRIED | §0 |
| Parent §3.2/§3.3/§4.2 bullet | CARRIED | §0 (mark §3.3, walk §3.2 #1b) |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Widths paragraph | CARRIED | §1 |
| §1.1 row `enq_alloc` | CARRIED | §1.1 |
| §1.1 row `retire_walk` | CARRIED | §1.1 |
| §1.1 row `cancel_after` | CARRIED | §1.1 |
| §1.1 row `set_barrier_processed` | CARRIED | §1.1 |
| §1.1 row `set_sc_verdict_pending` | CARRIED | §1.1 |
| §1.1 row `clear_sc_verdict_pending` | CARRIED | §1.1 |
| §1.1 row `mark_dest_release_pending` | CARRIED | §1.1 |
| §1.1 row `set_executed` | CARRIED | §1.1 |
| §1.1 row `set_resp_pending` | CARRIED | §1.1 |
| §1.1 row `clear_resp_pending` | CARRIED | §1.1 |
| §1.2 row `set_can_wb` | CARRIED | §1.2 |
| §1.2 row `redirect_clean` | CARRIED | §1.2 |
| §1.2 row `uop_drained` (input edge) | CARRIED | §1.2 |
| §1.2 row `retire_ready` (read) | CARRIED | §1.2 (the "why a pointer" argument inside the source cell is rationale, not a separate unit) |
| §1.2 row `cflow-resident` (read) | CARRIED | §1.2 |
| §1.2 row `raw_check_complete` (read) | CARRIED | §1.2 |
| §1.3 row `vsq_free` | CARRIED | §1.3 |
| §1.3 row `vsq_id_of` / entry fields | CARRIED | §1.3 |
| §1.3 row `age_matrix` | CARRIED | §1.3 |
| §1.3 row frontier facts | CARRIED | §1.3 |
| §1.3 row `sc_verdict_pending` publication | CARRIED | §1.3 |
| §1.3 row `empty` / `recovering` | CARRIED | §1.3 |
| §1.4 "None external." | CARRIED | §1.4 |
| §1.4 Latency rationale paragraph | DROPPED-rationale | Its timing facts stand in the §4.2 rows |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Preamble paragraph (three pointers, two events) | CARRIED | §2 |
| Commit-pointer fold paragraph | CARRIED | §2 |
| Pointer-triple inputs paragraph | CARRIED | §2 |
| SQ scope note + static partition | CARRIED | §2 |
| State row `allocated` | CARRIED | §2 table |
| State row `marked` | CARRIED | §2 table |
| State row `rob_idx` | CARRIED | §2 table |
| State row `uop_idx` | CARRIED | §2 table |
| State row `nsLsElem` | CARRIED | §2 table (the source's "dispatch reservation record" phrasing is not carried verbatim — "reservation" is registered in the LL/SC sense; the twin says "the dispatch record". See the report's sense flags) |
| State row `barrier` / `barrier_processed` | CARRIED | §2 table |
| State row `sc_verdict_pending` | CARRIED | §2 table |
| State row `force_virt` | CARRIED | §2 table |
| State row `amo_op` | CARRIED | §2 table |
| State row `amo_pair_lq_idx` | CARRIED | §2 table |
| State row `dest_phys_reg` | CARRIED | §2 table |
| State row `dest_release_pending` | CARRIED | §2 table |
| State row `chunk_idx` | CARRIED | §2 table |
| State row `link_head` | CARRIED | §2 table (the source row's own-"§6" pointer to the at-allocation assert is dropped — the twin has no §6; the assert fact itself is carried, and the test is TEST-MAPPED at §6 `test_alloc.py`) |
| State row `executed` | CARRIED | §2 table |
| State row `retired` | CARRIED | §2 table |
| State row `canWB` | CARRIED | §2 table |
| State row `fault` | CARRIED | §2 table |
| State row `resp_pending` | CARRIED | §2 table |
| State row `state_enq_ptr` | CARRIED | §2 table |
| State row `state_retire_ptr` | CARRIED | §2 table |
| State row `state_dealloc_ptr` | CARRIED | §2 table |
| State row `recovery_step` | CARRIED | §2 table |
| Struck-fields paragraph | DROPPED-provenance | Surviving fact (two pointers supersede the single `deq_ptr`) at §5 |
| Mutation discipline paragraph | CARRIED | §2 |

### §3.1 Dispatch allocation

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Item 1 (admission) | CARRIED | §3.1 #1 (incl. the all-store NSQ fact from the source's struck-note residue) |
| Item 2 (carve) | CARRIED | §3.1 #2 |
| Item 3 (asserts) | CARRIED | §3.1 #3 |

### §3.2 Retire walk + FREE/DEALLOC step

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Intro paragraph (per-uop walk, two events) | CARRIED | §3.2 head |
| #1a bound / stop / resume paragraph | CARRIED | §3.2 #1a |
| #1a trigger (a) `uop_drained` | CARRIED | §3.2 #1a (a) |
| #1a trigger (b) retire edge | CARRIED | §3.2 #1a (b) |
| #1a landing (c) marked async free | CARRIED | §3.2 #1a (c) |
| "Why `uop_drained` is not overloaded" paragraph | CARRIED | §3.2 #1a |
| Per-entry settle paragraph | CARRIED | §3.2 #1a |
| Ordering note intro + point (i) | CARRIED | §3.2 #1a ordering note (i) |
| Ordering note point (ii) | CARRIED | §3.2 #1a ordering note (ii) |
| Ordering note point (iii) | CARRIED | §3.2 #1a ordering note (iii) (the withdrawn re-allocation sub-claim is dropped with the note's provenance; its surviving consequence — no rule re-sets `allocated` after a cancel — is stated at §3.3b (iii)(b)) |
| Ordering note consequence paragraph | CARRIED | §3.2 #1a (the "Rejected:" alternatives inside it are dropped as rationale within the carried unit) |
| Ordering note closing paragraph (both invariants) | CARRIED | §3.2 #1a |
| #1b intro (walk form, four conjuncts) | CARRIED | §3.2 #1b |
| #1b bound / stop / resume + skip term paragraph | CARRIED | §3.2 #1b |
| #1b conjunct 1 (`executed`) | CARRIED | §3.2 #1b conjunct 1 |
| #1b conjuncts 2+3 (`retire_ready` read, with sub-bullets) | CARRIED | §3.2 #1b conjuncts 2–3 |
| #1b conjunct 4 (`commits`) | CARRIED | §3.2 #1b conjunct 4 |
| #1b candidate set / settled escape paragraph | CARRIED | §3.2 #1b |
| #1b item 1 (normal retire) | CARRIED | §3.2 #1b item 1 |
| "The amendment's two consequences" paragraph | DROPPED-provenance | Both consequences are struck in the source's own current form; the surviving load-side hold stands at §0 (R1 amended) and §3.2 #2 |
| Commit-gate paragraph | CARRIED | §3.2 #1b |
| Placeholder carve-out | CARRIED | §3.2 #1b |
| `has_exception` carve-out | CARRIED | §3.2 #1b |
| Vacuous retire (zero-participation store) | CARRIED | §3.2 #1b |
| Item 2 (head-uop holds) | CARRIED | §3.2 #2 |
| Item 3 (store trap `vstart`, trap grant, ordering guarantee) | CARRIED | §3.2 #3 |
| 2026-10-19 amendment blockquote (C-D08) | DROPPED-provenance | Its functional content (the `vstart` formula's SEW form, the below-`vstart` no-op rule) is carried at §3.2 #3 |
| Item 4 (R3 post-`vstart` cancel) | CARRIED | §3.2 #4 |
| Item 5 (asserts) | CARRIED | §3.2 #5 |
| Head grant paragraph | CARRIED | §3.2 #1b (head grant) |
| Cost note (R4) | CARRIED | §3.2 (the withdrawn headroom derivation is named only as withdrawn; its refutation stands at §3.3b (iii)) |
| `free_store` listener bullet | CARRIED | §3.2 |

### §3.3 Redirect cancel & recovery

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Step 1 (cancel-MARK) | CARRIED | §3.3 step 1 |
| Step 2 (forward-only, no rollback) | CARRIED | §3.3 step 2 |
| Step 3 (cancel fan-out) | CARRIED | §3.3 step 3 |
| Step 4 (mark delivery) | CARRIED | §3.3 step 4 |
| Closing paragraph (sequence retired, retired entries untouched) | CARRIED | §3.3 |

### §3.3a `sq_snap`

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `sq_snap` paragraph | CARRIED | §3.3a |
| 2026-10-19 amendment note (C-E23, reorder) | DROPPED-provenance | — |

### §3.3b The no-alias condition — the RING-DISTANCE BOUND

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Necessary-not-sufficient paragraph + counterexample | CARRIED | §3.3b |
| Sufficient-condition paragraph (bound + gate) | CARRIED | §3.3b |
| Hard assert box | CARRIED | §3.3b |
| Why-the-partition-depth paragraph + settled form | CARRIED | §3.3b |
| Liveness gate paragraph (incl. `sq_snap` exemption, marked target) | CARRIED | §3.3b |
| (i) Live-reference enumeration (five carriers + derived operands) | CARRIED | §3.3b (i) |
| (i) closing paragraph ("live" until the carrier frees) | CARRIED | §3.3b (i) (the source's "named at §6" pointer is rendered as the test file name itself — the twin has no §6; the row is TEST-MAPPED below) |
| (ii) Lemma R | CARRIED | §3.3b (ii) |
| (ii) Lemma V | CARRIED | §3.3b (ii) |
| (iii) Residual classes + gate resolution | CARRIED | §3.3b (iii) (the withdrawn class (b) narrative and the rejected-option record are compressed to their surviving facts: no producer for the class, the gate-enforced bound, no generation tag carried) |
| Interval-test reuse paragraph | CARRIED | §3.3b |

### §3.4 Exports & status

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Exports + counters paragraph | CARRIED | §3.4 (the source cell's struck fragments around `retire_hold_check_pending` are resolved to the surviving reading: the counter exists and separates check-pending holds from un-executed holds — see the report's judgment calls) |
| `age_matrix` export bullet | CARRIED | §3.4 (the source's key token `VSQIdW` is carried verbatim; §1 states the same key as `m = SQIdxW + 2` — source inconsistency, carried, flagged in the report) |

### §3.5 Uop retire walk

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Per-uop completion paragraph | CARRIED | §3.5 |

### §3.6 VSQ-only barrier placeholders

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Intro line (VSQ-only occupancy) | CARRIED | §3.6 head |
| Companion 1 (`barrier_processed` producer, surviving release-ordering flag) | CARRIED | §3.6 #1 |
| Companion 2 (addr-ready hold) | CARRIED | §3.6 #2 |
| Companion 3 (visibility barrier clause) | CARRIED | §3.6 #3 |
| Companion 4 (drain gate, free on trigger (b)) | CARRIED | §3.6 #4 |
| Companion 5 (scalar-only) | CARRIED | §3.6 #5 |
| Companion 6 (rl-stores / aq-AMOs keep PSQ entries) | CARRIED | §3.6 #6 |
| Commit-pointer vacuous pass paragraph | CARRIED | §3.6 |
| Closing paragraph (anchor `rob_idx`; fan-out rows are the parent's) | CARRIED | §3.6 (the XS retention-package sentences inside it are dropped as rationale within the carried unit) |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §4.1 order list (steps 1, 2, 2a, 3, 4) | CARRIED | §4.1 (numbering preserved, gap-free as in the source) |
| §4.1 closing paragraph (cancel-before-retire, enqueue-last) | CARRIED | §4.1 |
| §4.2 row `enq_alloc` | CARRIED | §4.2 |
| §4.2 row `retire_walk` | CARRIED | §4.2 |
| §4.2 row `set_executed` | CARRIED | §4.2 |
| §4.2 row facts → `retire_ready` → gate | CARRIED | §4.2 |
| §4.2 row RETIRE → `stores_to_wb`/fence.i | CARRIED | §4.2 |
| §4.2 row drained fact → FREE/DEALLOC | CARRIED | §4.2 |
| §4.2 row `cancel_after` → dispatch | CARRIED | §4.2 |
| §4.2 row `set_barrier_processed` | CARRIED | §4.2 |
| §4.2 row walk bounds | CARRIED | §4.2 |
| §4.2 amendment blockquote (C-G09, latency derivations) | DROPPED-rationale | Every latency term it derives stands in the §4.2 rows |

### §5 Simplifications and Explicitly Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| No `preCommitPtr` bullet | CARRIED | §5 |
| No `EnsbufferWidth` bullet | CARRIED | §5 |
| No physical-slot arithmetic bullet | CARRIED | §5 (the source's "valid-prefix rollback" phrase is conformed to §3.3's landed form: the recovery acts on the canceled range only and restores no physical pointer — flagged in the report) |
| No single `deq_ptr` bullet | CARRIED | §5 |
| No credit accounting bullet | CARRIED | §5 |
| STD-before-STA park bullet | CARRIED | §5 |
| Out-of-scope bullet | CARRIED | §5 |

### §6 Test Obligations

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §6 intro (§13-liveness mapping) | DROPPED-provenance | Mechanism homes: §0 (R1 amended), §2 (fold), §3.2 (gate) |
| `test_alloc.py` | TEST-MAPPED | §0 I1, §1.1, §2, §3.1, §3.3a |
| `test_retire_walk_r1.py` | TEST-MAPPED | §1.1, §1.2, §3.2 #1b/#2, §3.4 |
| `test_retire_walk_multi_head.py` | TEST-MAPPED | §1.1, §3.2 #1b |
| `test_commit_pointer_fold.py` | TEST-MAPPED | §2 |
| `test_commit_gate_stall.py` | TEST-MAPPED | §3.2 #1b, §3.6 #1 |
| `test_retired_bit.py` | TEST-MAPPED | §2, §3.2 #1b/#5 |
| `test_r4_retire_vs_free.py` | TEST-MAPPED | §3.2 #1a/#1b, §3.3b, §3.6 #4 |
| `test_r2_r3.py` | TEST-MAPPED | §1.1, §2, §3.2 #3/#4, §3.5 |
| `test_redirect_cancel.py` | TEST-MAPPED | §1.1, §1.2, §3.1 #1, §3.3 |
| `test_mark_drain.py` | TEST-MAPPED | §3.2 #1a, §3.3, §3.3b |
| `test_barrier_placeholder.py` | TEST-MAPPED | §0, §3.2 #1a, §3.6 |
| `test_age_matrix.py` | TEST-MAPPED | §1.3, §3.4 |
| `test_i4_invariant.py` | TEST-MAPPED | §3.2 #5, §3.3 |

### §7 and §8

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §7 v1 delta (whole section, incl. ruling-application tables) | DROPPED-provenance | Grouped entry; every mechanism it records stands at its §0–§5 home |
| §8 open-items tombstone register (whole section) | DROPPED-provenance | Grouped entry; closed-item mechanisms stand at their §0–§5 homes |

### VSQ totals

| Disposition | Count |
|---|---|
| CARRIED | 151 |
| TEST-MAPPED | 13 |
| DROPPED-provenance | 12 |
| DROPPED-rationale | 2 |
| UNCLASSIFIED | 0 |
| **Total** | **178** |

## PSQ — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`

Source at baseline e39528ed87 (391,240 bytes). Twin: 99,292 bytes, sections 0–5, no §6 (test obligations mapped here), §7/§8 dropped as provenance.

### Totals

| Disposition | Count |
|---|---|
| CARRIED | 181 |
| TEST-MAPPED | 32 |
| DROPPED-provenance | 79 |
| DROPPED-rationale | 3 |
| UNCLASSIFIED | 0 |
| **Total source units** | **295** |

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title line | CARRIED | Twin title, unchanged |
| Parent spec line | CARRIED | Header, short-name form (Block §0/§2/§3.4/§5/§6.4a) |
| Wiring parent line | CARRIED | Header (Parent §1.2b rows W1, W3, W4, W10, W11, W13, W16, W17) |
| Ledger line | CARRIED | Header (VSQ) |
| Implementation line | CARRIED | Header |
| XS behavioral-reference line | DROPPED-provenance | — |
| v1-reference line | DROPPED-provenance | — |
| "ADRs carried" banner | DROPPED-provenance | — |
| Dated amendment note 1 | DROPPED-provenance | — |
| Dated amendment note 2 | DROPPED-provenance | — |
| Introduction paragraphs (3) | CARRIED | Introduction |

### §0 Inherited Frozen Decisions → twin §0 Decisions in Force

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §0 bullets (20): bank geometry, free list and credits, scalar stores, masked-off flows, age, forwarding and RAW key, intra-uop guard, single address, post-commit drain, retire gate facts, liveness, SC forwarding, STD routing, delivery notification, barriers and AMO, marks, memory type, sizes, interface rate, drain transport | CARRIED | Twin §0, one bullet each, same order, provenance tags stripped |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (widths, entry identity) | CARRIED | §1 lead |
| §1.1 mutation-discipline paragraph | CARRIED | §1.1 lead |
| §1.1 port rows (12): `reserve_credits`, `alloc_tlb_txn`, `write_addr`, `write_data`, `replay_search`, `forward_query`, `set_can_wb`, `redirect_clean`, `mark_stale`, `cancel_return`, W19 listener row, free_store listener row | CARRIED | §1.1 table, same order, payloads and bounds verbatim, semantics cells rewritten in STE |
| §1.2 surface rows (5): `forward_resp[slot]`, frontier facts, `entry_ctrl`, `stale_count`/`has_stale`, drain/free status | CARRIED | §1.2 table, same order |
| §1.2 drained-feeds-FREE paragraph | CARRIED | §1.2 closing paragraph |
| §1.3 paragraphs (3): drain output, re-issue output, latency | CARRIED | §1.3 |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| State bundle paragraph | CARRIED | §2 lead |
| `nsLsElem_resv` record | CARRIED | §2 |
| `elem_to_cflow` housing statement | CARRIED | §2 |
| `link_head` record (advance-first composition) | CARRIED | §2 |
| `sta_nsLsElem` record | CARRIED | §2 |
| `psLsElem_latched` record | CARRIED | §2 |
| `addr_arrived_cnt` record | CARRIED | §2 |
| `sta_done` record | CARRIED | §2 |
| No-PSQ-age-matrix statement | CARRIED | §2 |
| `tlb_txn` table record with its 7 bullets (size, both paths allocate, full ⇒ retry, allocation priority with the two no-starvation bounds, free condition, `invalidated` flag, not-a-tag, allocation edge) | CARRIED | §2 |
| `free_credits` row (five-mutator list in the Meaning cell) | CARRIED | §2 credit table |
| `psq_free_list` row (ORBSize per-tier values) | CARRIED | §2 credit table |
| Deleted evict-youngest selector row | DROPPED-provenance | Surviving functional statement carried at §2: no evict-youngest selector exists |
| Deleted swap-guard paragraph | DROPPED-provenance | Surviving matching facts carried at §2: responses matched via the outstanding-beat table by `idx`, translate responses by `tlb_hint`, `location` written once at `write_addr` |
| Reservation-pointers paragraph (`psq_resv_ptr`, `psq_cmt_ptr`, `eorn` cap form) | CARRIED | §2 |
| `outstanding_beats` paragraph | CARRIED | §2 |
| `data[i]` rows (7): vaddr/`line_paddr`, `bank_map`/`byte_present`, `size`, `data` (two-tenant rule, read-before-write, park-reuse inversion, vector reuse order), `memory_type`, `fault_priv`, `cbo_class` | CARRIED | §2 data table, same order |
| `ctrl[i]` rows (15): `allocated`, `vsq_id`/`link_next`, `tid`, `deferred_fired`, `addrValid`, `no_valid_translation`, `dataValid`, `has_exception`, `data_arrived`, `is_sc`/`sc_state`, `force_virt`, `amo_state`, `in_flight`, `raw_check_settled` (settle-gated set rule), `alloc_gen` | CARRIED | §2 ctrl table, same order |
| `ctrl[i]` deleted rows (3): era row, `is_frag1` row, propagation row | DROPPED-provenance | Fields do not exist; the drain's `is_frag1` = 0 rule is carried at §1.3/§3.5 |
| Struck-fields paragraph | CARRIED | §2, compressed to the functional residues (no second-address field, no `uq`/`uq_pending`, placeholder flags on the VSQ entry, no `sc_released`/`non_spec_release`) |
| `settle_record` paragraph (two 3-stage delay lines, push events, voiding) | CARRIED | §2 |
| `data_only` paragraph | CARRIED | §2 closing paragraph. Note: the source gives this field no ctrl-table row; its definition lives in this paragraph in both sets |

### §3.0 Credit accounting

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Lead (two admission edges, keyed latch, `sta_done` clear, scalar lifetime arithmetic, asserts) | CARRIED | §3.0 |
| Zero-participation release paragraph | CARRIED | §3.0 |
| Five-mutator list (numbered 1–5) | CARRIED | §3.0, numbering preserved |
| Data-only-no-sixth-mutator statement | CARRIED | §3.0 ("No other edge moves the counter") |
| Over-reserve counter paragraph (threshold form, retreat debit, empty-search debit, recovery, minimal-tier cap 24 ≥ 22-bundle bound) | CARRIED | §3.0 |
| PT01 proof (10 numbered cases + corollary) | DROPPED-rationale | The invariant `outstanding + free_credits = PSQCredits`, the bounds `0 ≤ eorn ≤ IORN`, and the threshold equivalence are carried as statements at §2 and §3.0 |
| Pointer advance/retreat/monotonicity paragraph | CARRIED | §3.0 |

### §3.1 STA write

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Pointer-motion reconciliation paragraph | CARRIED | §3.1 |
| Per-cflow effect paragraph (incl. the `settle_record` push at the presenting call) | CARRIED | §3.1 |
| One-call-one-cflow paragraph (port dedication, FreeList preview/confirm, cross-line reverse order, accepted cost, three-arm outcome, CBO classes, asserts) | CARRIED | §3.1 |
| PSQ-full trigger + replay search + replay-free (selection, empty = found-false, partial-run/hole class, multi-lane serialization, window assert, eligibility, AMO full re-execution, self-replay wait arms (1)–(5), pointer independence, retreat and floor, window cancel, vacuous retreat, head grant exit) | CARRIED | §3.1 |
| Struck slot-bound paragraph | DROPPED-provenance | Surviving fact carried at §3.1: a uop's cflow count is at most `MaxFlowNum` |

### §3.2 STD write

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Interface / form-tag paragraph + routing | CARRIED | §3.2 |
| Early form + Nack + retry (search with parking uop as W, empty result ⇒ cancel + retreat + `eorn` debit + re-promotion, resolution write waits for capture accept) | CARRIED | §3.2 |
| Four-event release rule (a)–(d) | CARRIED | §3.2, lettering preserved |
| `cbo_zero` forwards zeros | CARRIED | §3.2 |
| SC two-write discipline | CARRIED | §3.2 |
| AMO two-write discipline | CARRIED | §3.2 |
| Asserts (allocated; second write outside resolution forms is a hard error) | CARRIED | §3.2 |
| `data_arrived` + NC-arm paragraph (NC SC beat precedes resolution, verdict on Parent §1.2b W42, no PSQ resolution write) | CARRIED | §3.2 |

### §3.3 Forwarding

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Three class predicates (Suppliers / Blockers / Type-blocked, `isCacheable` type gate) | CARRIED | §3.3, stated as the classification rule with the type gate |
| Owner conjunct paragraph | CARRIED | §3.3 |
| `in_window` / key-match / intra-uop guard definitions | CARRIED | §3.3 |
| Rules 1–3 with rule 2's five arms (`cbo_blocked`, `hit`, `data_invalid` → `C_FF`, `incomplete` → `C_SMF` with wake on `drain ∨ visibility`, type-blocked → memory `incomplete` poll / device `miss`) | CARRIED | §3.3, numbering preserved |
| Closing paragraphs (pending SC = ¬`dataValid`, `has_exception` in no class, no second-residency class, stale/Nacked = §3.9 object) | CARRIED | §3.3 |

### §3.4 Retire mark

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Ingress paragraph | CARRIED | §3.4 |
| Three fire sources with conjuncts (walk with 4 conjuncts, trap grant without, head grant keeps (i)–(iii)) | CARRIED | §3.4 |
| Mark set regardless of `has_exception`; placeholder / zero-participation mark nothing | CARRIED | §3.4 |
| `canWB`-lives-on-VSQ-entry paragraph (no propagation, wedge closure, no backpressure, squash safety) | CARRIED | §3.4 |
| The two facts (`cflow-resident`, `raw_check_complete`, A-21 boundary: `has_exception` alone, setters exactly two) | CARRIED | §3.4 |
| `sta_done` three-cases list (Nacked store not in the third case) | CARRIED | §3.4 |
| Settled-escape paragraph | CARRIED | §3.4 |

### §3.5 Drain engine

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Issue-order lead | CARRIED | §3.5 |
| Cursor paragraph (DEFERS stale/Nacked/limbo/empty, data-not-arrived head stalls in-thread, ordered-uop carve-out, head advance, round-robin arbitration, follow validation) | CARRIED | §3.5 |
| Drain-consults-retire-mark paragraph (incl. PL2 WAR safety) | CARRIED | §3.5 |
| Settled-outcome guard paragraph | CARRIED | §3.5 |
| Eligibility formula + cancel-marked exclusion | CARRIED | §3.5, formula verbatim |
| Issue classes + byte-key set + cross-line scalar + CBO maintenance beat + issue gates with the Sbuffer-intent statements (i)–(iii) + `has_exception`/`sc_failed` no-op pop | CARRIED | §3.5 |
| Accept-completion paragraph (pop, credit, slot return, `resp_pending`, three-conjunct fully-drained condition vs `drained`) | CARRIED | §3.5 |
| Local-visibility paragraph | CARRIED | §3.5 |
| Pop-fires-`uop_drained` paragraph (`stores_to_wb`, `has_stores_to_wb`) | CARRIED | §3.5 |
| Response-consumption paragraph (`nc_store_comp` record, `nc_sc_verdict` on W42, `excl_in_flight` clear on W41, full table stalls, Sbuffer-absorb timing) | CARRIED | §3.5 |
| Placeholder paragraph (pop is not the sole FREE/DEALLOC source) | CARRIED | §3.5 |

### §3.6 [DELETED] → twin §3.6 Replay replaces the over-reserve buffer

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Supersession note (placeholders are VSQ-only, VSQ §3.6; no barrier model) | CARRIED | §3.6 |
| Deletion statement (exchange / promotion-fire / ORB-array mechanisms do not exist) | CARRIED | §3.6 |
| Replacement list (reservation pointers, replay search, replay-free, IQ NSQ replay past the commit gate, STA-s1 re-fire + deferred fire as the only RAW fire sites, drain as the only wake) | CARRIED | §3.6 |
| Liveness claim with environment premise (finite accept, finite response) | CARRIED | §3.6, stated as bounds/claims |
| Liveness proof legs L1–L5 + conclusion argument | DROPPED-rationale | The claim, the youngest-first victim order over (W, `psq_resv_ptr`], and the eligibility rule are carried at §3.6/§3.1 |
| "Former Homes" paragraph | DROPPED-provenance | — |
| `test_liveness_watchdog.py` (named in §3.6 prose) | TEST-MAPPED | §3.6 of the twin carries the liveness claim it guards |

### §3.7 Redirect clean

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Mark paragraph (range predicate, immediate logical death, field-clear list, credit records survive) | CARRIED | §3.7 |
| Payment paragraph (three return branches keyed on `sta_nsLsElem` written, never `canWB`, data-only on the same arm, response discard, I19 frontier re-base, settle-record voiding, edge visibility) | CARRIED | §3.7 |

### §3.8 Ordering frontiers

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Lead paragraph (six frontiers, owner-filtered facts, mandatory placeholder carve-out) | CARRIED | §3.8 |
| Walk paragraph (shared ready mask, seven folds, monotone prefix advance, cancel-mark skip term, stale/Nacked hold, `sq_snap` arithmetic, `st_data_ready_vec` retired) | CARRIED | §3.8 |
| Frontier bullets (6): `st_addr_ready`, `drain` (barrier term), `retire_ready` (placeholder exclusion), `visibility` (clauses (a)/(b), ¬drained escape, barrier clause, not-equivalent note), `data_ready` (settled escape, no barrier clause, stale-mark arrival conjunct), `resp_frontier` | CARRIED | §3.8, same order |
| Zero-participation paragraph (settled test, three effects, pre-STA not excluded) | CARRIED | §3.8 |
| Commit-pointer paragraph (full-residency fold, holds, commit-only hold, vacuous placeholder pass, recomputed never stored, not a published frontier) | CARRIED | §3.8 |
| Home-designation paragraph | DROPPED-provenance | The definitions themselves are carried at §3.8 |
| Lemma R/V paragraph | DROPPED-provenance | The surviving reference is carried at §3.8: the walks rely on the ring-distance non-alias assert at VSQ §3.3b |

### §3.9 TLBI stale + translate Nack

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Mark paragraph (owner filter, retired exception, settle-record voiding) | CARRIED | §3.9 |
| Nack paragraph (same mark, pre-translation fields already written) | CARRIED | §3.9 |
| Re-issue paragraph (tuple, slot allocation at §2 priority, match by `tlb_hint`, flagged slot dropped matched-and-dropped, fresh result clears the mark, rides Parent §1.2b W4a) | CARRIED | §3.9 |
| Retry-fault paragraph (fault sets `has_exception`, no cflow drains, `canWB` never set, unretired only, `FaultInfo` element rule, misalignment at s0) | CARRIED | §3.9 |
| Deferred-fire paragraph (once per (cflow, generation) on `deferred_fired`, settle push, StoreSet addr-ready mark on the same edge, rate bound 4 at parity, fact at the fire) | CARRIED | §3.9 |
| Arbitration paragraph (oldest-first per thread, link-list order, round-robin across threads, one-cycle-per-fire-ahead bound, ≤ `PSQSize` pending, supersede in place) | CARRIED | §3.9 |
| Replay-interaction paragraph (reset list, orphan discard, no fresh generation, RAW re-fire at re-STA, no RAR state, StoreSet re-mark on the replay-free edge) | CARRIED | §3.9 |
| Width paragraph (≤ `DeferredFirePorts`, default 1, one unfired result per (cflow, generation)) | CARRIED | §3.9 |
| Payload paragraph (entry's own fields, age key `vsq_id`, no `rob_idx`, `has_exception` fires nothing) | CARRIED | §3.9 |
| Closing bullet (once per (cflow, generation) and once per replay, second mark re-arms) | CARRIED | §3.9 closing paragraph |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Timing table rows (13): `write_addr` (incl. `link_head` on every call), failed `write_addr` → same-pass search, replay-free → credit at edge N, `write_data`, `forward_query` at N+1, `set_can_wb` at edge N, drain issue→accept→pop, `redirect_clean` mark next cycle / free via order 8c, stale/Nack ≥ 2 cycles, fresh result → fire → fact at fire + 3, P0→P3 at N+3, drain/re-STA re-query, `retire_ready` one cycle behind | CARRIED | §4 table, same order |
| C-G02 amendment blockquote | DROPPED-provenance | Surviving content is in the `write_addr` timing row |
| Intra-pass order (1)–(10) | CARRIED | §4, numbering preserved |
| Step-(3)/step-(6) composition paragraph | CARRIED | §4 |
| PT14 budget: the bound (one-cycle selection, candidates ≤ `PSQSize`, 64 parity / 16 minimal, constant per-candidate work) | CARRIED | §4 "Selection budget" |
| PT14 budget: the derivation | DROPPED-rationale | — |

### §5 Simplifications / Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullets (10): single-stage PA forwarding, no PSQ-side age table, no UnalignQueue (incl. the do-not-widen prohibition and the three drain-safety statements), no DeqModule FSMs, no separate promote port, no `waitStoreS2`, no `preCommitPtr` (walk bound restated), no physical enqueue/retire pointers, out-of-scope list, no parent-held credit flip-flop | CARRIED | §5, same order |

### §6 Test Obligations — no twin section (Q2 (c))

All rows TEST-MAPPED to the twin sections that carry the guarded statements. The mapping document for the set points each test at these sections.

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `test_write_paths.py` | TEST-MAPPED | §3.1, §3.2 |
| `test_forwarding.py` | TEST-MAPPED | §3.3 |
| `test_sc.py` | TEST-MAPPED | §3.2, §3.5 |
| `test_retire_mark.py` | TEST-MAPPED | §3.4 |
| `test_drain.py` | TEST-MAPPED | §3.5 |
| `test_accept_release.py` | TEST-MAPPED | §3.5, §3.0 |
| `test_local_visibility_accept.py` | TEST-MAPPED | §3.5 |
| `test_resp_frontier_gates.py` | TEST-MAPPED | §3.5, §3.8 |
| `test_drain_barrier_hold.py` | TEST-MAPPED | §3.8 |
| `test_write_addr_ports.py` | TEST-MAPPED | §1.1, §3.1 |
| `test_data_only_placement.py` | TEST-MAPPED | §2, §3.2 |
| `test_retreat_frees_data_only_park.py` | TEST-MAPPED | §3.1, §3.2 |
| `test_partial_chain_park.py` | TEST-MAPPED | §3.2 |
| `test_data_only_park_nack.py` | TEST-MAPPED | §3.2 |
| `test_force_virt_reissue.py` | TEST-MAPPED | §3.9 |
| `test_squash_releases_data_only_park.py` | TEST-MAPPED | §3.7 |
| `test_redirect_clean.py` | TEST-MAPPED | §3.7 |
| `test_mark_drain.py` | TEST-MAPPED | §3.5, §3.7 |
| `test_stale_nack.py` | TEST-MAPPED | §3.9 |
| `test_tlb_txn_arbitration.py` | TEST-MAPPED | §2 |
| `test_frontiers.py` | TEST-MAPPED | §3.8 |
| `test_credit_owner.py` | TEST-MAPPED | §3.0 |
| `test_shared_drain_rr.py` | TEST-MAPPED | §3.5 |
| `test_replay_search.py` | TEST-MAPPED | §3.1 |
| `test_pointers.py` | TEST-MAPPED | §2, §3.8 |
| `test_replay_refire.py` | TEST-MAPPED | §3.9 |
| `test_eorn.py` | TEST-MAPPED | §3.0 |
| `test_forwarding_owner.py` | TEST-MAPPED | §3.3 |
| `test_global_credits.py` | TEST-MAPPED | §3.0 |
| Unnamed DELETED test row 1 | TEST-MAPPED | Deleted-obligation record; its subject is §3.1 |
| Unnamed DELETED test row 2 | TEST-MAPPED | Deleted-obligation record; its subject is §3.6 |

### §7 v1 Delta — DROPPED-provenance wholesale

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §7 prose bullets (7) | DROPPED-provenance | Delta register against v1; the mechanisms live at §1–§5 of the twin |
| §7 ruling tables (2 tables, 30 rows) | DROPPED-provenance | Ruling provenance; mechanism homes are the twin sections named in the §0–§5 entries above |

### §8 Open Items — DROPPED-provenance wholesale

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §8 entries (27) | DROPPED-provenance | Closed-item register. Mechanism homes for the entries that record landed mechanisms: the data-only-park Nack item → §3.2; the W4-F19(a) item → §3.5; the W4-T33(a) `resp_pending` items → §3.5; the W4-PF04-vector(a) item → §2/§3.2; the PF12 per-req tid item → §1.1/§3.3. The remaining entries record dispositions whose functional content is carried at the §0–§5 locations above |

## RAW — `LSQv2_LoadQueueRAW_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Contents line | CARRIED | Twin header block |
| Parent spec line | CARRIED | Twin header block (short-name form) |
| Wiring parent line | CARRIED | Twin header block |
| Support library line | CARRIED | Twin header block. The source's ruling-tag parenthetical is stripped |
| Behavioral-reference line (XS) | DROPPED-provenance | — |
| gem5 reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| "ADRs carried" line | DROPPED-provenance | The decisions stand as statements in twin §0 |
| 2026-10-19 amendment note (cite qualification) | DROPPED-provenance | — |
| Introduction ¶1 (the store-to-load violation, the registration) | CARRIED | Twin introduction ¶1 |
| Introduction ¶2 (the check, the nuke, the two fire sites) | CARRIED | Twin introduction ¶2 |

### §0 Design decisions (19 bullets)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| D2-R2 (the nuke anchor) | CARRIED | §0 |
| Cflow granularity | CARRIED | §0 |
| Intra-uop match guard, match sites only | CARRIED | §0 |
| `sq_snap` pre-own-reserve | CARRIED | §0 |
| The registration/release key is the visibility condition | CARRIED | §0 |
| The store's RAW check fires at PSQ entry | CARRIED | §0 |
| The second fire site (the deferred fire) | CARRIED | §0 |
| The age operand is `vsq_id` | CARRIED | §0 |
| `is_before` / `is_not_before` | CARRIED | §0 |
| VSQ-id frontiers | CARRIED | §0 |
| I13/I14 (anchor payload, training) | CARRIED | §0 |
| Throughput knob | CARRIED | §0 |
| V13 / I2 | CARRIED | §0 |
| LQSupport (the shared machinery) | CARRIED | §0 |
| I5/I6 | CARRIED | §0 |
| Parent W4 (the writeback port) | CARRIED | §0 |
| Parent W13 (order 4, the mark) | CARRIED | §0 |
| `reader_guard` | CARRIED | §0, functional residue only: no port, field, or publication for a reader guard stands in this block, and the pipeline reads PSQ state. The bullet's history is dropped |
| ADR 0018 item | CARRIED | §0 |

### §1 Interface

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (CalleeIfcCL form) | CARRIED | §1 lead |
| §1.1 row `register` | CARRIED | §1.1 |
| §1.1 row `store_addr_writeback` | CARRIED | §1.1 |
| §1.1 row `squash_cancel` | CARRIED | §1.1 |
| §1.1 row `revoke` | CARRIED | §1.1 |
| §1.2 Response (`state_raw_resp`, the `revoke` ids' producer) | CARRIED | §1.2. The heading's ruling tag is stripped |
| §1.3 row `nuke_out` | CARRIED | §1.3 |
| §1.3 row `settle_sta_pulse` | CARRIED | §1.3 |
| §1.3 row `settle_deferred_pulse` | CARRIED | §1.3 |
| §1.4 row `raw_full` | CARRIED | §1.4 |
| §1.4 row `free_count` | CARRIED | §1.4 |
| §1.4 row `visibility_frontier` | CARRIED | §1.4 |
| §1.4 row `st_addr_ready_frontier` | CARRIED | §1.4 |
| §1 latency paragraph (registered at the edge, read at the stated stages) | CARRIED | §1 |

### §2 Internal state

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §2 lead (one array, one free list) | CARRIED | §2 lead |
| Row `entries[i].allocated` | CARRIED | §2 |
| Row `entries[i].tid` | CARRIED | §2 |
| Row `entries[i].rob_idx` / `entries[i].uop_idx` | CARRIED | §2 |
| Row `entries[i].lq_idx` / `sq_snap` / `lrq_idx` | CARRIED | §2 |
| Row `entries[i].vsq_ref` | CARRIED | §2 |
| Row `entries[i].sre_id`, `pc` | CARRIED | §2 |
| Row `entries[i].datavalid` | CARRIED | §2 |
| Row CAM paddr key / mask | CARRIED | §2 |
| Row `free_list` | CARRIED | §2 |
| Row `nuke_pipe.p0/p1/p2` | CARRIED | §2 |
| Row `deferred[tid]` | CARRIED | §2 |
| Row `state_raw_resp` | CARRIED | §2 |
| Mutation discipline paragraph | CARRIED | §2 |

### §3 Functionalities

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.1 #1 Registration condition | CARRIED | §3.1 #1 |
| §3.1 #2 Per-cflow registration, the frontier read | CARRIED | §3.1 #2 |
| §3.1 #3 The parked pass and the nuke | CARRIED | §3.1 #3. The source's argument framing is dropped; the mechanism statements stand |
| §3.1 #4 The Nack case (the wake condition) | CARRIED | §3.1 #4 |
| §3.1 H12 paragraph (the guard at the match sites) | CARRIED | §3.1 |
| §3.2 lead | CARRIED | §3.2 lead |
| §3.2 #1 All older stores visible | CARRIED | §3.2 #1 |
| §3.2 #2 Squash (the mark) | CARRIED | §3.2 #2 |
| §3.2 #3 Revoke | CARRIED | §3.2 #3 |
| §3.2 #4 The struck arm | CARRIED | §3.2 #4, under the heading "No release at the frontier value": the standing prohibitions are functional (no bit-read at the frontier value, no release fires on it) |
| §3.3 lead (the two fire sites, the pipeline shape) | CARRIED | §3.3 lead |
| §3.3 #1 P0 (candidate gate, the same-pass bypass) | CARRIED | §3.3 #1 |
| §3.3 #2 P1 (the match, the willRevoke mask) | CARRIED | §3.3 #2 |
| §3.3 #3 P2/P3 (the fire, the pulses) | CARRIED | §3.3 #3 |
| §3.3 #4 The intra-uop guard at P1 | CARRIED | §3.3 #4 |
| §3.3 #5 The cross-thread merge, the deferred candidate | CARRIED | §3.3 #5 |
| §3.3 trailing bullet (one detection run for each translation) | CARRIED | §3.3 |
| §3.3 trailing bullet (the check-complete census) | CARRIED | §3.3 |
| §3.4 Nuke payload and MDP training | CARRIED | §3.4 |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §4 row: registration to visibility | CARRIED | §4 |
| §4 row: writeback P0 to P3 | CARRIED | §4 |
| §4 row: the deferred fire | CARRIED | §4 |
| §4 row: the settle pulses | CARRIED | §4 |
| §4 row: the merge loser | CARRIED | §4 |
| The matched-delay pair paragraph | CARRIED | §4, under the heading "The matched-delay pair" |
| The intra-pass order paragraph | CARRIED | §4. The order's steps (1)–(7) stand as numbered |

### §5 Simplifications and out of scope (7 bullets)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Single-pass oldest-wins scan | CARRIED | §5 |
| Index-based `revoke` | CARRIED | §5 |
| Two-port merge = oldest-wins scan | CARRIED | §5 |
| No load-side rollback query | CARRIED | §5 |
| `num_w_delay = 2` is modeled | CARRIED | §5 |
| Per-cflow payload slots | CARRIED | §5 |
| Out of scope (squash machinery, StoreSet internals) | CARRIED | §5 |

### §6 Test obligations (22 rows)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `test_registration_condition.py` | TEST-MAPPED | Test map: twin §3.1 #1 |
| `test_release_and_race.py` | TEST-MAPPED | Test map: twin §3.2 #1 |
| `test_replay_refire.py` | TEST-MAPPED | Test map: twin §3.3 (site 1 re-fire) |
| `test_sq_snap_gate_exempt.py` | TEST-MAPPED | Test map: twin §0, §3.1 |
| `test_detection_pipeline.py` | TEST-MAPPED | Test map: twin §3.3, §4 |
| `test_same_cycle_bypass.py` | TEST-MAPPED | Test map: twin §3.3 #1 |
| `test_reader_guard_readers.py` (deleted in the source set) | TEST-MAPPED | Test map: twin §0 and §1 carry the absence statements (no reader-guard port or field) |
| `test_intra_uop_guard.py` | TEST-MAPPED | Test map: twin §3.3 #4 |
| `test_oldest_wins.py` | TEST-MAPPED | Test map: twin §3.3 #5 |
| `test_nack_stale_fire.py` | TEST-MAPPED | Test map: twin §3.1 #4, §3.3 |
| `test_merged_call_bound.py` | TEST-MAPPED | Test map: twin §1.1, §3.3 |
| `test_datavalid_gate.py` | TEST-MAPPED | Test map: twin §1.2, §3.3 |
| `test_nuke_payload_and_mdp.py` | TEST-MAPPED | Test map: twin §3.4 |
| `test_squash_and_revoke.py` | TEST-MAPPED | Test map: twin §3.2 #2, #3 |
| Struck row (H16 staging design) | TEST-MAPPED | Test map: covered by `test_parallel_p1.py`'s sections below |
| `test_parallel_p1.py` | TEST-MAPPED | Test map: twin §3.3 #1, #2 |
| `test_nuke_repair_is_refetch.py` | TEST-MAPPED | Test map: twin §3.1 #3 |
| `test_cbo_line_match.py` | TEST-MAPPED | Test map: twin §3.3 #2 |
| `test_cross_tid_nuke_tid.py` | TEST-MAPPED | Test map: twin §3.4 |
| `test_deferred_candidate.py` | TEST-MAPPED | Test map: twin §3.3 #5 |
| `test_p0_tid_conjunct.py` | TEST-MAPPED | Test map: twin §3.3 #1 |
| `test_raw_key_fold_alias.py` | TEST-MAPPED | Test map: twin §2, §3.3 |

### §7 v1 delta register (28 units)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §7 lead bullet: replaces `violation_check` | DROPPED-provenance | — |
| §7 lead bullet: retires the v1 load-side selector machinery | DROPPED-provenance | — |
| §7 lead bullet: Gate 2 re-keying | DROPPED-provenance | — |
| §7 lead bullet: Gate-2 follow-up (the visibility key) | DROPPED-provenance | — |
| §7 lead bullet: timing divergence (recorded) | DROPPED-provenance | — |
| §7 lead bullet: retires v1's `possible_load_violation` state | DROPPED-provenance | — |
| §7 lead bullet: new MDP training coupling | DROPPED-provenance | — |
| §7 table 1 row: registration/release re-keyed to the visibility condition | DROPPED-provenance | The ruling's substance stands at twin §0, §3.1, §3.2 |
| §7 table 1 row: the subsumption argument | DROPPED-provenance | The mechanism stands at twin §3.1 #1 |
| §7 table 1 row: the store-side check fires at PSQ entry | DROPPED-provenance | The mechanism stands at twin §0, §3.3 |
| §7 table 1 row: the park is not the repair | DROPPED-provenance | The mechanism stands at twin §3.1 #3 |
| §7 table 2 row: G-1 (the deferred fire site) | DROPPED-provenance | The mechanism stands at twin §0, §3.3 |
| §7 table 2 row: G-3 (`retire_ready`) | DROPPED-provenance | Not this file's mechanism |
| §7 table 2 row: G-6 (a nuke is squash + refetch) | DROPPED-provenance | The mechanism stands at twin §3.1 #3 |
| §7 table 2 row: G-7 (the `tlb_walk_done` split) | DROPPED-provenance | The source itself marks it not this file's carrier |
| §7 "not this file's" paragraph | DROPPED-provenance | — |
| §7 table 3 row: R4 (cross-line = two cflows) | DROPPED-provenance | The mechanism stands at twin §0 |
| §7 table 3 row: G-6 (`LOD-5`'s fix) | DROPPED-provenance | The mechanism stands at twin §3.1 #3 |
| §7 table 3 row: MC-11 (`is_before`/`is_not_before`) | DROPPED-provenance | The mechanism stands at twin §0 |
| §7 table 3 row: MC-13 (the age operand) | DROPPED-provenance | The mechanism stands at twin §0, §3.4 |
| §7 table 3 row: H16 (the P0 staging register, discarded) | DROPPED-provenance | The standing design stands at twin §3.3 |
| §7 table 3 row: H17 (the `revoke` ids' producer) | DROPPED-provenance | The mechanism stands at twin §1.2 |
| §7 table 3 row: §15 R2 as amended (the zero-participation store half) | DROPPED-provenance | — |
| §7 table 4 row: `g-frag1` | DROPPED-provenance | — |
| §7 table 4 row: `g-12` (tombstone) | DROPPED-provenance | — |
| §7 table 4 row: `g-PE` (`reader_guard`) | DROPPED-provenance | The absence statement stands at twin §0 |
| §7 table 5 row: G-36 (the same-pass bypass) | DROPPED-provenance | The mechanism stands at twin §3.3 #1 |
| §7 table 5 row: G-38 (the squash boundary) | DROPPED-provenance | The mechanism stands at twin §3.2 #2 |

### §8 Closed items (4 units)

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §8 lead (no open item remains in this file) | DROPPED-provenance | — |
| `[g-store-pc-carrier]` (closed) | DROPPED-provenance | The mechanism stands at twin §3.4 |
| U-073 (closed: the dropped merge loser's training loss is accepted) | DROPPED-provenance | The merge stands at twin §3.3 #5 |
| Tombstones paragraph (`[g-12]`, `[g-frag1]`) | DROPPED-provenance | — |

### Totals

| Disposition | Count |
|---|---|
| CARRIED | 88 |
| TEST-MAPPED | 22 |
| DROPPED-provenance | 36 |
| DROPPED-rationale | 0 |
| **Total** | **146** |

Rationale fragments dropped inside carried units (not whole units): the §3.1 #3 argument framing, the §3.2 #1 keystone commentary's argumentative half (the timing relation itself is carried), and the §0 `reader_guard` bullet's history. UNCLASSIFIED: none.

## RAR — `LSQv2_LoadQueueRAR_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title, unchanged |
| Contents line | CARRIED | Twin Contents line, carried sections only |
| Parent spec line | CARRIED | Twin header block |
| Wiring parent line | CARRIED | Twin header block |
| Support library line | CARRIED | Twin header block |
| Behavioral-reference line (XS) | DROPPED-provenance | The XS fidelity stands as a statement at twin §0 |
| gem5 reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| ADRs carried line | DROPPED-provenance | — |
| Introduction paragraph (the invariant, registration, release, query, flushAfter) | CARRIED | Twin introduction |
| 2026-10-19 amendment blockquote (citation-form ruling) | DROPPED-provenance | — |

### §0 Inherited Frozen Decisions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant sentence of the §0 lead | CARRIED | §0 lead |
| §9.2 meta-commentary of the §0 lead | DROPPED-provenance | — |
| E1 bullet (`snoop_inv` semantics, producer, repair form, age sense) | CARRIED | §0 |
| Per-cflow registration bullet (registration rides the LRQ entry, line-granular, no fragment pairs) | CARRIED | §0 |
| Cross-line bullet (load registers twice; a cross-line store is two ordinary cflows) | CARRIED | §0 |
| C1-5 bullet (one registration for each cflow) | CARRIED | §0 |
| Age-matrix bullet (age key is `lq_idx`; the VSQ-id age matrix is the VSQ's) | CARRIED | §0 |
| Registration-lifetime bullet (born at s2 `alloc_and_query`, freed only by RAR's own law, never by the LRQ free) | CARRIED | §0 |
| Lifetime bullet, closing consequence narrative (the missed-flushAfter scenario) | DROPPED-rationale | The outlives-completion statement is carried at §0 and §3.3 #1 |
| `rar_reg` deletion bullet (no association field on either side; do not re-introduce) | CARRIED | §0 |
| Throughput-knob bullet (`RARSize` knob, floor 2, margin rationale, per-request admission) | CARRIED | §0 |
| Throughput-knob bullet, size-1 serialization derivation | DROPPED-rationale | The floor of 2 is carried at §0 and §3.5 |
| Violation-register bullet (payload surfaces through the parent's class-pending arbiter) | CARRIED | §0 |
| Anchor-law bullet (payload names `rob_idx` + `sre_id`, LoadUnit-constructed) | CARRIED | §0 |
| Sizes bullet (`RARSize` 96 / 24, no local constants) | CARRIED | §0 |
| LQSupport bullet (FreeList non-prealloc, 16-bit hash, match kinds, `num_w_delay = 1`) | CARRIED | §0 |
| NC/device exemption bullet (memoryType slice in Block §5; distinct NC state) | CARRIED | §0 |
| Interface-rate bullet (one call per interface per cycle, det=1, CAM iteration by index) | CARRIED | §0 |
| Squash-mark bullet (W13 marks; the mark is the death sentence; free is an own async step) | CARRIED | §0 |
| `reader_guard` bullet (RAR is not a site and takes no guard) | CARRIED | §0 |
| `reader_guard` bullet, nine-site enumeration and deletion history | DROPPED-provenance | The sites and the deletion stand at PSQ §3.6 and Parent §1.2a |
| XS fidelity bullet (hash, match semantics, fold initial value, full threshold, 2-cycle detection) | CARRIED | §0 |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 lead (no local widths; `RarIdxW` from Block §2; Layer-1 buffering) | CARRIED | §1 lead |
| §1.1 row `alloc_and_query` | CARRIED | §1.1 |
| §1.1 row `release` | CARRIED | §1.1 |
| §1.1 row `revoke` | CARRIED | §1.1 |
| §1.1 row `squash_cancel` | CARRIED | §1.1 |
| §1.2 response paragraph (`resp[slot]` form, `alloc_id`, `include_anchor`, slot space) | CARRIED | §1.2 |
| §1.3 row `rar_full` | CARRIED | §1.3 |
| §1.3 row `free_count` | CARRIED | §1.3 |
| §1.3 row `ld_wb_ptr` | CARRIED | §1.3 |
| §1.4 outputs paragraph (no direct outputs; the violation surfaces at LoadUnit s3) | CARRIED | §1.4 |
| §1.4 latency paragraph | CARRIED | §1.4, as timing facts; the rationale framing is not carried |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Pooled-state lead (one pooled `state_rar`, no `[tid]` dimension) | CARRIED | §2 lead |
| Row `entries[i].allocated` | CARRIED | §2 |
| Row `entries[i].tid` | CARRIED | §2 |
| Row `entries[i].rob_idx` / `entries[i].uop_idx` | CARRIED | §2; the struck pair-key narrative is not carried, the not-a-squash-key and not-the-age-key statements are |
| Row for the struck `entries[i].lrq_idx` field | CARRIED | §2, as the negative statement: no such field, the association is recorded nowhere |
| Row `entries[i].lq_idx` (age key and release key, `LQIdW`, safe distance) | CARRIED | §2 |
| `lq_idx` row, worked numeric examples (depth 120 / 60 safe-distance arithmetic) | DROPPED-rationale | The safe-distance rule, a distance not a modulus, is carried at §2 |
| Row `entries[i].released` | CARRIED | §2 |
| Row `entries[i].is_nc_or_device` | CARRIED | §2 |
| Row CAM key | CARRIED | §2 |
| Row `free_list` | CARRIED | §2 |
| Row `last_release` | CARRIED | §2 |
| Row `resp_buf[slot]` | CARRIED | §2 |
| Mutation discipline paragraph | CARRIED | §2 |

### §3.1 Allocation

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Rule 1, registration condition (`need_enqueue`, `same-cycle-cancel`, per-cflow counts) | CARRIED | §3.1 #1 |
| Rule 2, NC/device exemption (distinct NC state, no preset) | CARRIED | §3.1 #2; the struck-preset explanation is not carried, the no-preset prohibition is |
| Rule 3, born-released fold (formula, None arm, caller-side constant) | CARRIED | §3.1 #3 |
| Rule 3, ruling-history parentheticals and struck-arm narratives | DROPPED-provenance | The two surviving arms and the no-`data_valid`-arm, no-NC-arm statements are carried in rule 3 |
| Rule 4, Nack | CARRIED | §3.1 #4 |
| Rule 5, asserts | CARRIED | §3.1 #5 |

### §3.2 Release marking

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.2 prose (mask, set-only, NC skip, registered visibility, per-cycle bound, owner-agnostic marking) | CARRIED | §3.2 |
| Summary table row Intake | CARRIED | §3.2 table |
| Summary table row Commit | CARRIED | §3.2 table |
| Summary table row Birth fold | CARRIED | §3.2 table |
| Summary table row Resident mark | CARRIED | §3.2 table |
| Summary table row Effect | CARRIED | §3.2 table |

### §3.3 Entry freeing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.3 introduction (logically dead at the mark; physical free is an own async step) | CARRIED | §3.3 |
| Arm 1, `deq_not_block` | CARRIED | §3.3 #1 |
| Arm 2, squash (the mark) | CARRIED | §3.3 #2 |
| Arm 3, revoke | CARRIED | §3.3 #3 |
| Arm 4, liveness gate (stale target, cancel-marked hole) | CARRIED | §3.3 #4 |
| Cross-carrier note (the gate at the other carriers' sites) | CARRIED | §3.3 |
| VLQ-space bound paragraph | CARRIED | §3.3 |
| Freed-entry stale-garbage sentence | CARRIED | §3.3 |

### §3.4 Violation query

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Match formula paragraph, `include_anchor` definition, query-side NC gate | CARRIED | §3.4 |
| Per-cycle bound paragraph (separate allocation and query widths, per-lane ports) | CARRIED | §3.4 |
| Per-cycle bound paragraph, replaced staging-design narrative | DROPPED-provenance | The per-lane port rule is carried at §3.4 |
| Age-key paragraph (the key is `lq_idx`, not `rob_idx`; space check) | CARRIED | §3.4 |
| Age-key paragraph, worked numeric examples (depth 120 / 60 safe-distance arithmetic) | DROPPED-rationale | The safe-distance rule is carried at §3.4 |
| `ldld_vio_check_enable` sentence | CARRIED | §3.4 |
| Consumer-action paragraph (the fire, the inter-instruction and intra-instruction arms, RAW-over-RAR arbitration) | CARRIED | §3.4 |
| Identification ratification paragraph (the rejected alternative boundary) | DROPPED-rationale | Its functional residue, the boundary at Q and the inter-arm result standing, is carried in the consumer-action paragraph |
| Store-replay bullet (a re-STA registers nothing here) | CARRIED | §3.4 |
| Slot-validity bullet (every slot valid at N+1, no park for a deferred response) | CARRIED | §3.4 |
| Park re-query paragraph | CARRIED | §3.4 |
| Admission-wait bullet (the wait is the Nack-and-wake of §3.5) | CARRIED | §3.4 |

### §3.5 Full, Nack and the `C_RAR` wake

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.5 paragraph (`rar_full` margin, per-request admission, wake condition, throughput knob) | CARRIED | §3.5 |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Timing table row `alloc_and_query` → entries written / `resp_buf` valid | CARRIED | §4 |
| Timing table row release → `released` visible | CARRIED | §4 |
| Timing table row entry allocated → visible / markable | CARRIED | §4 |
| Timing table row violation detect → `violation_signal` | CARRIED | §4 |
| Timing table row entry free → slot re-allocatable | CARRIED | §4 |
| Intra-pass order paragraph | CARRIED | §4, rendered as a numbered list with the same five steps in the same order |
| Visibility matrix paragraph (markable and visible windows, the parked and non-parked arms) | CARRIED | §4 |

### §5 Simplifications and Explicitly Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Hash-collision bullet (spurious benign flushAfter, fail-safe direction) | CARRIED | §5 |
| One-release / CAM read-port count bullet | CARRIED | §5 |
| Scalar misaligned registration-count bullet | CARRIED | §5 |
| Index-based revoke bullet | CARRIED | §5 |
| Superseded fragment-pair bullet | DROPPED-provenance | Its live content stands at §0, §3.1 #1, and the §5 registration-count bullet |
| No release-source modelling bullet (TB injector is the only producer) | CARRIED | §5 |
| `ldld_vio_check_enable` construction-time flag bullet | CARRIED | §5 |
| StoreUnit `rsv` clear bullet | CARRIED | §5 |
| Out-of-scope bullet | CARRIED | §5 |

### §6 Test Obligations

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Hard rule (release-driven cases use the TestbenchInjection release injector) | TEST-MAPPED | §3.2, §3.1 #3 |
| `test_release_marking.py` | TEST-MAPPED | §3.2, §2 |
| `test_registration_condition.py` | TEST-MAPPED | §3.1 #1, §3.3 #1 |
| `test_per_cflow_registration.py` | TEST-MAPPED | §0, §3.1 #1, §3.5 |
| `test_born_released_fold.py` | TEST-MAPPED | §3.1 #3, §3.1 #2, §4 |
| `test_age_key_uop.py` | TEST-MAPPED | §3.4, §2, §3.3 #4 |
| `test_rar_lifetime.py` | TEST-MAPPED | §3.4, §1.2, §4 |
| `test_nack_and_wake.py` | TEST-MAPPED | §3.1 #4, §3.5, §3.3 #1 |
| `test_per_lane_parallel_scan.py` | TEST-MAPPED | §3.4, §3.2, §3.1 |
| `test_rar_association_field.py` | TEST-MAPPED | §0, §2, §3.3 #1 |
| `test_registration_lifetime.py` | TEST-MAPPED | §0, §3.3 |
| `test_free_and_revoke.py` | TEST-MAPPED | §3.3, §1.1 |
| `test_redirect_and_squash.py` | TEST-MAPPED | §1.1, §3.3 #2 |
| `test_hash_false_positive.py` | TEST-MAPPED | §5, §3.2 |
| `test_cross_tid_match.py` | TEST-MAPPED | §3.4, §2 |
| `test_pooled_assoc_survival.py` | TEST-MAPPED | §2 |
| `test_park_requery.py` | TEST-MAPPED | §3.4 |
| `test_same_cycle_closure.py` | TEST-MAPPED | §4, §3.4 |

### §7 v1 Delta

| Source unit | Disposition | Twin location / note |
|---|---|---|
| New-structure bullet | DROPPED-provenance | The structure stands as the whole twin |
| v1 `snoop_inv` semantics bullet | DROPPED-provenance | Mechanism home: §0, §3.2 |
| v1 LL/SC reservation-clear bullet | DROPPED-provenance | Mechanism home: §5 (the StoreUnit `rsv` statement) |
| v1 blanket re-execution bullet | DROPPED-provenance | Mechanism home: §3.4 |
| Gate 2 bullet (per-cflow re-keying, sizing class, NC wording, arbiter routing) | DROPPED-provenance | Mechanism homes: §0, §3.1 #2, §3.5 |
| Gate-A/B/C bullet (one-registration law as live text, margin rewording, age-matrix ownership) | DROPPED-provenance | Mechanism homes: §0, §3.1 #1, §3.5, §5 |
| ADR §15 delta lead line | DROPPED-provenance | Register furniture |
| R4 delta bullet | DROPPED-provenance | Mechanism home: §0 |
| H18 delta bullet (age key re-keyed to `lq_idx`) | DROPPED-provenance | Mechanism homes: §3.4, §2 |
| LOD-4 delta bullet (the association carrier, later struck) | DROPPED-provenance | Mechanism homes: §2, §0 |
| §20 delta bullet (age-key width, separate allocation and query widths) | DROPPED-provenance | Mechanism homes: §2, §3.4, §3.5 |
| §20 delta bullet (squash boundary is a ROB slot) | DROPPED-provenance | Mechanism homes: §1.1, §2, §3.3 #2 |
| `rar_reg` tombstone bullet | DROPPED-provenance | Mechanism home: §0 |
| §16/§17 ruling-table lead line | DROPPED-provenance | Register furniture |
| Ruling-table row `g-L13` | DROPPED-provenance | Mechanism home: §0 |
| Ruling-table row `g-frag1` | DROPPED-provenance | Mechanism home: §0 (no RAR path reads or writes `is_frag1`; the load high-side statement stands in the cross-line bullet) |
| Ruling-table row `g-12` | DROPPED-provenance | Mechanism home: §0 |
| Ruling-table row `g-PE` | DROPPED-provenance | Mechanism home: §0 |
| Not-this-file's-to-apply paragraph | DROPPED-provenance | Register furniture; no RAR-side mechanism |

### §8 Open Items

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Status line (all entries closed; tombstone register) | DROPPED-provenance | Register furniture |
| Query-budget item (separate allocation and query widths) | DROPPED-provenance | Mechanism home: §3.4 |

### RAR totals

| Disposition | Count |
|---|---|
| CARRIED | 93 |
| TEST-MAPPED | 18 |
| DROPPED-provenance | 30 |
| DROPPED-rationale | 5 |
| UNCLASSIFIED | 0 |
| **Total source units** | **146** |

## LQSupport — `LSQv2_LQSupport_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title line | CARRIED | Twin title, unchanged |
| Parent spec line | CARRIED | Twin header block, short-name form (Block §0, §2, §4) |
| Reference line (logic relocated from XS) | DROPPED-provenance | The XS fidelity requirement stands as a statement at §0 and in the introduction |
| gem5 reference line | DROPPED-provenance | — |
| Implementation line | CARRIED | Twin header block |
| ADRs carried line | DROPPED-provenance | The decisions stand as statements in twin §0, §1.1, §1.1a |
| Introduction ¶ (parts library, three components, hard requirement) | CARRIED | Twin introduction ¶1 |
| Shared vocabulary ¶ (`cflow`, `flow`, `nsLsElem`, `psLsElem`, ORB, VSQ id, credit owner) | CARRIED | Twin introduction ¶2. The ORB-elimination statement is carried as the live fact: the name survives only as the over-reserve depth parameter, no array and no policy home |
| Amendment note (2026-10-19, C-I02 — cite qualification) | DROPPED-provenance | — |
| Amendment note (2026-10-19, C-E36 — strike de-duplication) | DROPPED-provenance | The strike's single home is §1.1a's disposition below |

### §0 Inherited Frozen Decisions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant lead (Block §0 declaration, no per-file §9.2) | CARRIED | §0 lead |
| D2-R2/R2 bullet (registration RAW, FreeList RAR consume the library) | CARRIED | §0. The decision-id label is dropped; the statement stands |
| I2 bullet (sizes reference Block §2, no local constants) | CARRIED | §0 |
| I5 bullet (≤ 1 call per interface per cycle) | CARRIED | §0 |
| I6 bullet (det=1, deterministic CAM scan) | CARRIED | §0 |
| XS §7.6 fidelity bullet (hash, match kinds, write delays, pending-free mask + `freeWidth` drain, `size % freeWidth == 0`) | CARRIED | §0. The drain rate is spelled `free_width`, the set's own spelling |
| ADR 0043 §2/§12 R2 bullet (PSQ free-list managed, one global instance, `PSQCredits` is the PSQ's own counter, parent holds no credit FF) | CARRIED | §0, with the ADR wrapper removed; the boundary is restated at §1.1a |

### §1.1 FreeList

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1.1 heading instantiation parenthetical (RAR non-prealloc, RAW prealloc, LRQ non-prealloc, PSQ STA-time) | CARRIED | §1.1 lead |
| Table row `can_allocate` | CARRIED | §1.1 table |
| Table row `allocate_slot` | CARRIED | §1.1 table |
| Table row `do_allocate` | CARRIED | §1.1 table |
| Table row `free` (full-width accept, marked-not-freed for in-flight TLB responses, pending set, drain rate) | CARRIED | §1.1 table. The XS `FreeList.scala` code spellings are dropped; the `size % free_width == 0` invariant stands |
| Table row `empty` / `valid_count` | CARRIED | §1.1 table |
| Bullet `prior_confirmed_this_cycle` | CARRIED | §1.1 |
| Bullet alloc width per consumer (incl. the PSQ per-cflow aggregation and the struck-justification note) | CARRIED | §1.1. The width stands as a declared over-wide safe bound; the strike narrative is dropped |
| Bullet instance count (SQ-Q1 collapse to one instance per queue type) | CARRIED | §1.1. The ruling-id label is dropped; the statement stands |
| Bullet the pacing pair (`alloc_width = MaxFlowNum`, `FlowIssueRate = 1` pacer, partial accept, two widths never summed) | CARRIED | §1.1. Ruling tags, dates, and the witness-row meta-direction are dropped; every bound and the partial-accept rule stand |
| Bullet pre-alloc mode (RAW only, registered window, one-`alloc_width` headroom) | CARRIED | §1.1 |
| Bullet `can_allocate` wrap discipline (monotone extended counters, `IdxW(size) + 2` width) | CARRIED | §1.1. The unit's *Check:* pointer is a test obligation; the wrap case stands in the §6 test map (`test_freelist.py`) |
| Invariant FL-1 (never double-alloc) | CARRIED | §1.1. The *Check:* pointer stands in the §6 test map (`test_freelist.py`) |
| Invariant FL-2 (freed-slot delay, per drained slot) | CARRIED | §1.1. The *Check:* pointer stands in the §6 test map (`test_freelist.py`) |

### §1.1a The PSQ Boundary

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Main paragraph, live text (FreeList serves the PSQ free list; `PSQCredits` is the PSQ's own `free_credits`; the parent reads it combinationally and holds no credit FF) | CARRIED | §1.1a |
| Struck C20 block inside the main paragraph (the one-term equality, its falsity at admission reserve and on cancel returns, the undeclared `free_entries` symbol) | DROPPED-provenance | The live consequence stands at §1.1a: no equality holds at this library, and the two-term conservation is the PSQ's statement |
| Struck formula line (`credits ≤ psq_free_list.size + orb_free_list.size`, with the reset counterexample) | DROPPED-provenance | The live capacity bound stands at §1.1a |
| Capacity bound paragraph (bound not equality; `psLsElem ≤ nsLsElem`; `nsLsElem ≤ MaxFlowNum`) | CARRIED | §1.1a |
| [g-P1] register paragraph (ORB primitive-vs-policy factoring closure) | DROPPED-provenance | Its live content stands at §1.1a: this library supplies only the slot-id primitive, and no ORB policy home remains |

### §1.2 `LqPAddrModule`

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Table row `write` | CARRIED | §1.2 table |
| Table row `read` | CARRIED | §1.2 table |
| Table row `violation_match` | CARRIED | §1.2 table. The source cell cites the match kinds at "(§4)"; the kinds' home is §3.3, and the twin cites §3.3 (see the report's judgment calls) |
| Table row `release_violation_match` | CARRIED | §1.2 table, citing §3.3 as above |
| Table row `release_match` | CARRIED | §1.2 table, citing §3.3 as above |
| `num_write = 3` paragraph (write-bank count; the match side is not capped at 3) | CARRIED | §1.2 |

### §1.3 `LqMaskModule`

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Table row `write` / `read` (key = `BytePresentW`-bit byte-present bitmap) | CARRIED | §1.3 table |
| Table row `overlap_match` | CARRIED | §1.3 table |
| `ByteMaskW` retirement note inside the `write`/`read` row (no live normative use; occurrences survive only in strike notes) | DROPPED-provenance | The live key statement stands in the row: the key is the `BytePresentW`-bit bitmap. The retirement guard stands in the §6 test map (`test_mask_key_width.py`) |

### §1.4 CallerIfcCL Outputs

| Source unit | Disposition | Twin location / note |
|---|---|---|
| None — purely reactive | CARRIED | §1.4 |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Row `state_free_list[size]` | CARRIED | §2 table |
| Row `state_fl_head` / `state_fl_tail` | CARRIED | §2 table |
| Row `state_fl_count` | CARRIED | §2 table |
| Row `state_free_mask[size]` (pending-free set, full-width accept, exactly-once, per-instance producer discipline) | CARRIED | §2 table |
| Row `state_cam_key[consumer][size]` | CARRIED | §2 table |
| Row `state_cam_pending[...]` | CARRIED | §2 table |
| Row `state_alloc_window[...]` | CARRIED | §2 table |
| State mutation discipline paragraph | CARRIED | §2 |

### §3 Functionalities

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §3.1 lead + RAR hash formula block | CARRIED | §3.1. The formula block is notation and stands character-for-character |
| §3.2 RAW key paragraph (24-bit fold, 256 MB alias, structural aliases, 50-bit PA width, `[1:0]` retained with no match consumer) | CARRIED | §3.2. The "(§6)" golden-vector pointer is dropped; the decomposition stands in the §6 test map (`test_raw_key_golden.py`) |
| §3.3 heading note (kinds 2–3 bit-identical to XS, kind 1 diverges) | CARRIED | §3.3 lead |
| §3.3 table row kind 1 `violation_match` | CARRIED | §3.3 table |
| §3.3 table row kind 2 `release_violation_match` | CARRIED | §3.3 table |
| §3.3 table row kind 3 `release_match` | CARRIED | §3.3 table |
| §3.3 fail-safe paragraph (no false negatives; kind-3 false positive is a spurious release mark, set-only and non-consuming) | CARRIED | §3.3 |
| §3.4 delayed-write visibility paragraph | CARRIED | §3.4 |
| §3.5 ¶1 two-phase allocation summary | CARRIED | §3.5 |
| §3.5 ¶2 free drain (full-width accept, ≤ `free_width` pops, ascending order, shared-instance lag) | CARRIED | §3.5 |
| §3.5 ¶3 consumer stages (LRQ generation edge, partial accept; PSQ per-cflow `write_addr` with aggregated confirm) | CARRIED | §3.5 |
| §3.5 ¶4 VSQ-id age matrix out-of-scope cross-reference | CARRIED | §3.5. The matrix's home is VSQ §3.4, §1.2; this library never sees a VSQ id |
| §3.5 ¶5 drain update formulas + modulo-index rule | CARRIED | §3.5 |
| §3.6 scope paragraph (RAR + RAW only; the LRQ kill-filter is a different mechanism) | CARRIED | §3.6 |
| §3.6 the rule (MARK on `squash_cancel`, `include_inst` predicate pair, ROB-slot boundary, `rob_idx`-only key) | CARRIED | §3.6. The ruling tags are dropped; the predicate forms stand as notation |
| §3.6 MARK-is-not-free paragraph | CARRIED | §3.6 |
| §3.6 structure-specific pointers paragraph | CARRIED | §3.6 |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Table row `can_allocate` / `allocate_slot` / match queries / `read` | CARRIED | §4 table |
| Table row `do_allocate` / `free` commit | CARRIED | §4 table |
| Table row freed slot re-allocatable | CARRIED | §4 table |
| Table row written key matchable | CARRIED | §4 table |
| Phase ordering paragraph (queries see committed keys only) | CARRIED | §4 |

### §5 Simplifications and Explicitly Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet no banked write ports | CARRIED | §5 |
| Bullet `LqVAddrModule` not built | CARRIED | §5 |
| Bullet no age selection here; the age matrix is the VSQ's | CARRIED | §5 |
| Bullet no multi-port arbitration (per-lane RAR ports, per-P0-slot RAW evaluation) | CARRIED | §5. The amendment wrappers are dropped; the per-lane and per-slot rules stand |
| Bullet `LqRawDataModule` collapsed | CARRIED | §5 |
| Bullet the `PSQCredits` counter is not here (credit arithmetic and the cancel-path return are the PSQ's) | CARRIED | §5 |
| Garbled tail of the same bullet (a spliced restatement of the ORB deletion and the age-matrix home) | DROPPED-provenance | Its content stands at §1.1a (no ORB home) and §3.5/§5 (the age matrix is the VSQ's) |
| Bullet RAR/RAW keys stay fragment-free (line granularity, one payload slot per cflow) | CARRIED | §5. The ruling-id tags are dropped; the granularity statement stands |

### §6 Test Obligations — no twin section (Q2 (c)); the test map

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Row `test_rar_hash_golden.py` | TEST-MAPPED | Verifies twin §3.1 |
| Row `test_raw_key_golden.py` | TEST-MAPPED | Verifies twin §3.2 |
| Row `test_match_kinds.py` | TEST-MAPPED | Verifies twin §3.3 |
| Row `test_delayed_write.py` | TEST-MAPPED | Verifies twin §3.4, §1.2, §1.3 |
| Row `test_freelist.py` | TEST-MAPPED | Verifies twin §1.1, §2, §3.5 |
| Row `test_free_burst_drain.py` | TEST-MAPPED | Verifies twin §1.1 (the `free` row, FL-2), §3.5 |
| Row `test_squash_mark_wrap.py` | TEST-MAPPED | Verifies twin §3.6 |
| Row `test_psq_orb_freelist.py` | TEST-MAPPED | Verifies twin §1.1, §1.1a, §3.5 |
| Row `test_mask_key_width.py` | TEST-MAPPED | Verifies twin §1.3 |

### §7 v1 Delta

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Lead statement (entirely new; the library retires nothing by itself) | DROPPED-provenance | v1 delta register material |
| Consumer-set and wrap-discipline restatement | DROPPED-provenance | The statements stand at twin §1.1, §2 |
| `ByteMaskW` retirement restatement | DROPPED-provenance | The live key statement stands at twin §1.3 |
| Credit-boundary restatement (the PSQ's counter, read by the parent) | DROPPED-provenance | The statement stands at twin §1.1a, §5 |
| Age-matrix home and ORB boundary restatements | DROPPED-provenance | The statements stand at twin §3.5, §1.1a |
| ADR §15/§16 restatements (C20 strike pointer, `alloc_width = MaxFlowNum`, the PSQ computes the cancel return) | DROPPED-provenance | The statements stand at twin §1.1, §1.1a, §5 |

### §8 Open Items

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Tombstone entry 1 (`alloc_width` interim is the ruling) | DROPPED-provenance | The ruling stands as live text at twin §1.1 (the pacing pair) and §3.5 |
| Tombstone entry 2 (the Block-side half of the same ruling) | DROPPED-provenance | The statement stands at twin §1.1 (the pacing pair) |
| Tombstone entry 3 ([g-P1] ORB boundary closure) | DROPPED-provenance | The boundary stands at twin §1.1a |
| Tombstone entry 4 (C20 recorded gap; the capacity bound landed at §1.1a) | DROPPED-provenance | The capacity bound stands at twin §1.1a |

### Totals

| Disposition | Count |
|---|---|
| CARRIED | 73 |
| TEST-MAPPED | 9 |
| DROPPED-provenance | 20 |
| DROPPED-rationale | 0 |
| UNCLASSIFIED | 0 |
| **Total source units** | **102** |

## StoreSetCL — `LSQv2_StoreSetCL_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title line | CARRIED | Twin title. The "(strict mode + clear_lfst fix)" tag is dropped as provenance. |
| Header: Parent spec line | CARRIED | Twin header block |
| Header: Wiring parent line | CARRIED | Twin header block. The g-P5/g-P7 tags are stripped. |
| Header: Consumes line | CARRIED | Twin header block |
| Header: Produces line | CARRIED | Twin header block |
| Header: Behavioral reference (XS) line | DROPPED-provenance | XS stays a named fact source in factual statements only. |
| Header: v1 reference line | DROPPED-provenance | v1 history |
| Header: Implementation line | CARRIED | Twin header block |
| Header: ADRs carried line | DROPPED-provenance | ADR citations are not authority in a twin. |
| Introduction paragraph (incl. the "One sentence:" summary) | CARRIED | Twin introduction |
| Amendment blockquote (dated) | DROPPED-provenance | Its functional content is carried at §3.3 and §3.4 #1. |

### §0 Decisions in Force

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant paragraph | CARRIED | Twin §0 opening. The paragraph's §9.2 meta-clause is DROPPED-provenance (a statement about the spec set, not the block). |
| Bullet: combinational `check_inst` at dispatch | CARRIED | Twin §0 |
| Bullet: key migration (squash payload is the `sq_idx` boundary) | CARRIED | Twin §0 |
| Bullet: key-space gloss (`vsq_id` spellings) | CARRIED | Twin §0 |
| Bullet: LFST update point = store dispatch | CARRIED | Twin §0. The stale-window justification inside the bullet is DROPPED-rationale. |
| Bullet: W-row pins (W1/W4/W7/W9/W13/W14/W20/W34) | CARRIED | Twin §0, compressed to signatures, the `(tid, vsq_id)`-only call shape, slice routing, and the removal chain. |
| Bullet sub-unit: W4-deletion "Not the reason" argument | DROPPED-rationale | Argument for a rejected reading; the pin itself is carried. |
| Bullet: vector LFST entries, CSR-gated | CARRIED | Twin §0 |
| Bullet: address-edge notification at `write_addr` | CARRIED | Twin §0 |
| Bullet: unconditional squash clear | CARRIED | Twin §0 (rule only; the fix narrative is provenance). |
| Bullet: strict mode | CARRIED | Twin §0 (rule only). |
| Bullet: rates | CARRIED | Twin §0 |
| Bullet: sizing by citation to Block §2.2 | CARRIED | Twin §0 |
| Bullet: grill record ([g-*] tags) | DROPPED-provenance | Ruling record, not a requirement. |
| Bullet: zero-net-effect evidence | DROPPED-provenance | Evidence narrative; the acceptance residue is TEST-MAPPED at §3.6 below. |

### §1 Interfaces

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §1 preamble (widths) | CARRIED | Twin §1 |
| §1.0 contract row: `check_inst` | CARRIED | Twin §1.0 |
| §1.0 contract row: buffered calls | CARRIED | Twin §1.0 |
| §1.0 contract row: `VEC_LFST_ENABLE` | CARRIED | Twin §1.0 |
| §1.0 contract row: `mdp_wakeup` | CARRIED | Twin §1.0 |
| §1.1 row: `check_inst` | CARRIED | Twin §1.1 |
| §1.1 row: `alloc_store` | CARRIED | Twin §1.1 |
| §1.1 row: `violation` | CARRIED | Twin §1.1 |
| §1.1 row: `mark_store_addr_ready` | CARRIED | Twin §1.1 |
| §1.1 row: `squash` | CARRIED | Twin §1.1 |
| §1.1 row: `free_store` | CARRIED | Twin §1.1 |
| §1.1 row: `replay_free` | CARRIED | Twin §1.1 |
| §1.2 row: `mdp_wakeup` | CARRIED | Twin §1.2. The tid phrasing follows §3.3 step 2's operative form (see the report's judgment calls); the "v1 dependents broadcast successor" clause is dropped as history. |
| §1.3 combinational reads paragraph | CARRIED | Twin §1.3 |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Reset-dominance paragraph | CARRIED | Twin §2 |
| State row: `state_ssit` | CARRIED | Twin §2. The "(judgment:)" markers in the source are carried as plain statements. |
| State row: `state_lfst` | CARRIED | Twin §2. The cell's "threshold clear" clearer is carried as written (see the report's flags). |
| State row sub-unit: struck `rob_idx` field narrative | DROPPED-provenance | The functional residue (no `rob_idx` field, no reader) is carried in the row's Shape cell. |
| State row: `state_lfst_allocPtr` | CARRIED | Twin §2 |
| State row: `state_storeList` | CARRIED | Twin §2. The capacity claim and its key premises are carried; the full derivation is DROPPED-rationale. |
| State row: `state_clearCounter` | CARRIED | Twin §2 |
| State row: `state_strictCounter` | CARRIED | Twin §2 |
| State row: `state_ssid_recency` | CARRIED | Twin §2 |
| State row: `pending_*` | CARRIED | Twin §2 |
| `xor_fold_hash` definition paragraph | CARRIED | Twin §2 |
| Invariant 1 (LFST validity) | CARRIED | Twin §2 |
| Invariant 2 (storeList uniqueness) | CARRIED | Twin §2 |
| Invariant 2 sub-unit: "§6's test carries the negative case" clause | TEST-MAPPED | §6 `test_storelist_removal_edges` below. |
| Invariant 3 (strict is a SET property) | CARRIED | Twin §2 |
| Invariant 4 (dispatch read-before-write) | CARRIED | Twin §2 |
| Clear-at-admission doctrine line | CARRIED | Twin §2 |

### §3.1 Dispatch prediction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Item 1 (index, partitioning) | CARRIED | Twin §3.1 #1 |
| Item 2 (miss tuple, LFST owner match, fold-collision semantics) | CARRIED | Twin §3.1 #2 |
| Item 3 (`ss_dep` composition, consumer liveness-gate obligation) | CARRIED | Twin §3.1 #3 |
| Item 4 (`alloc_store`, insert on hit and miss, `k=3/4` wrap overwrite, `StoreInsertPorts` bound) | CARRIED | Twin §3.1 #4 |
| Item 5 (same-cycle ordering, `check_inst` load/store call bounds) | CARRIED | Twin §3.1 #5 |
| XS-mapping blockquote | DROPPED-provenance | The stage-mapping deviation is carried at §5 bullet 1; the return-widening half is v1 history. |

### §3.2 Violation training

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Intro paragraph (`violation` rate, `kind=breaker` non-training) | CARRIED | Twin §3.2 opening |
| #0 (the `store_pc` resolver) | CARRIED | Twin §3.2 #0. Re-key history is DROPPED-provenance; lookup, drop rule, and two-consumer fact are carried. |
| Rule 1 (hash both PCs, read pre-rewrite SSIT slots) | CARRIED | Twin §3.2 #1 |
| Rule 2 (SSID link: store else load else LRU, owner `tid`, false sharing) | CARRIED | Twin §3.2 #2 |
| Rule 3 (`strict` set rule on pre-rewrite SSIT slots) | CARRIED | Twin §3.2 #3 |
| Rule 4 (absent-record guard — drop, never mis-train, no retroactive insert) | CARRIED | Twin §3.2 #4 |
| Rule 5 (threshold clear with same-owner LFST exemption) | CARRIED | Twin §3.2 #5 |
| Closing note (`strict` sole producer, violation never touches LFST) | CARRIED | Twin §3.2 closing paragraph |
| Amendment blockquote (C-E21) | DROPPED-provenance | Ruling record; the content is already in the rules. |

### §3.3 Store address ready and wakeup

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Delivery paragraph | CARRIED | Twin §3.3 opening |
| Zero-participation store uop (zero calls, `addr_ready=False`, frontier exclusion, `free_store` exit) | CARRIED | Twin §3.3 |
| Step 1 (mark) | CARRIED | Twin §3.3 step 1 |
| Step 2 (bundled `mdp_wakeup`, `DependentBroadcastWidth` no-overflow bound) | CARRIED | Twin §3.3 step 2 |
| Step 3 (translation `clear_lfst`, pointer repair) | CARRIED | Twin §3.3 step 3 |
| Step 4 (replay re-mark `replay_free`, identity-guarded resurrect no-overwrite rule, re-STA `has_exception` suppression) | CARRIED | Twin §3.3 step 4 |

### §3.4 Squash and LFST clear

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Intro paragraph (synchronous mark, non-conserved, replay is not squash) | CARRIED | Twin §3.4 opening |
| #1 (`storeList` walk, `is_not_before` in both arms) | CARRIED | Twin §3.4 #1 |
| Amendment blockquote (C-C20/C-B09) | DROPPED-provenance | Ruling record; the content is already in #1. |
| #2 (unconditional `clear_lfst`, pointer repair, per-cycle work bound `VSQSize/NumEnabledThreads + 2·LFSTEntries`) | CARRIED | Twin §3.4 #2 |
| #3 (`clear_lfst_fires > 0` requirement) | CARRIED | Twin §3.4 #3 |
| #4 (what squash preserves) | CARRIED | Twin §3.4 #4 |
| #5 (`free_store`, two-trigger agnosticism, unconditional `clear_lfst`, explicitly no pointer repair) | CARRIED | Twin §3.4 #5 |
| #6 (three-edge `clear_lfst_fires` accounting: squash, `free_store`, translation clear) | CARRIED | Twin §3.4 #6 |
### §3.5 Strict mode

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet: strict bit and the frontier | CARRIED | Twin §3.5. The frontier is named positively as `st_addr_ready_frontier` (Parent §3.4); the name-fix narrative is dropped as provenance. |
| Bullet: set condition | CARRIED | Twin §3.5 |
| Bullet: reset | CARRIED | Twin §3.5 |
| Bullet: liveness gate | CARRIED | Twin §3.5 |

### §3.6 Zero-net-effect evidence

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Evidence narrative | DROPPED-provenance | Run evidence, not a requirement. The twin has no §3.6 (a gap, per the numbering rule). |
| Acceptance targets (violations near 0; `clear_lfst_fires > 0`; ON-beats-OFF byte-exact A/B; cycles within the Block §7 ±10% report-only window) | TEST-MAPPED | Targets attach to twin §3.4 #3, §3.5, and Block §7. |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Timing row: `check_inst` | CARRIED | Twin §4 |
| Timing row: `alloc_store` | CARRIED | Twin §4 |
| Timing row: `violation` | CARRIED | Twin §4 |
| Timing row: `mark_store_addr_ready` | CARRIED | Twin §4 |
| Timing row: `squash` | CARRIED | Twin §4 |
| Timing row: `free_store` | CARRIED | Twin §4 |
| Timing row: `replay_free` | CARRIED | Twin §4 |
| Same-cycle composition paragraph | CARRIED | Twin §4 closing paragraph |

### §5 Simplifications / Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet: stage-mapping deviation | CARRIED | Twin §5 |
| Bullet: sizes are Block §2.2's | CARRIED | Twin §5 |
| Bullet: PC hash | CARRIED | Twin §5 |
| Bullet: shared SSIT | CARRIED | Twin §5 |
| Bullet: CSR surface (incl. the `VEC_LFST_ENABLE` table) | CARRIED | Twin §5. The `slvpredctl` bit facts are carried as architectural facts, without the citation wrapper. |
| Bullet: `mdp_wakeup` spurious | CARRIED | Twin §5 |
| Bullet: SSID LRU | CARRIED | Twin §5 |
| Bullet: `reader_guard` no-port statement | CARRIED | Twin §5. Only the coherent claims are carried (guard is PSQ-internal, set/cleared by the PSQ, published nowhere, read through Parent §1.2a, no StoreSet port exists or is missing, PSQ §3.6 is its deletion home); the source bullet's tail is partially garbled. |
| Bullet: vector MDP scope | CARRIED | Twin §5 |
| Bullet: no credit path | CARRIED | Twin §5. The PSQ arithmetic values are not restated; the bullet's own doctrine sends the reader to PSQ §3.0/§3.1. |
| Bullet: out of scope | CARRIED | Twin §5 |
| Bullet: `mark_store_addr_ready` naming record | DROPPED-provenance | A strike record for the port name; the name itself is carried at §1.1. |

### §6 Tests

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `test_dispatch_prediction` | TEST-MAPPED | Verifies twin §3.1. No test section in the twin. |
| `test_two_slot_lfst` | TEST-MAPPED | Verifies twin §3.1 #2/#4, §3.4 #2. |
| `test_vector_lfst_csr` | TEST-MAPPED | Verifies twin §3.1 #4, §5 CSR row. |
| `test_violation_training` | TEST-MAPPED | Verifies twin §3.2. |
| `test_storelist_removal_edges` | TEST-MAPPED | Verifies twin §2 invariant 2, §3.4 #5. |
| `test_clear_lfst_fires` | TEST-MAPPED | Verifies twin §3.4 #3. |
| `test_strict_mode` | TEST-MAPPED | Verifies twin §3.5. |
| `test_mark_store_addr_ready_wakeup` | TEST-MAPPED | Verifies twin §3.3. |
| `test_replay_remark` | TEST-MAPPED | Verifies twin §3.3 step 4. |
| `test_thresholds` | TEST-MAPPED | Verifies twin §3.2 rule 5, §3.5. |
| `test_cross_tid_ssit` | TEST-MAPPED | Verifies twin §2, §3.1 #1. |
| `test_cross_tid_lfst` | TEST-MAPPED | Verifies twin §3.1 #2, §3.4 #2. |
| `test_cross_tid_mdp_wakeup` | TEST-MAPPED | Verifies twin §3.3 step 2. |
| `test_v1_suite_migration` | TEST-MAPPED | Suite-level migration check. |
| `test_faulted_store_predictor_cleanup` | TEST-MAPPED | Verifies twin §3.4. |
| `test_xor_fold_hash` | TEST-MAPPED | Verifies twin §2 hash formula. |

### §7, §7.1, §8

| Source unit | Disposition | Twin location / note |
|---|---|---|
| §7 v1 Delta (18 bullets + 1 cutover bullet, 19 units) | DROPPED-provenance | v1 history and delta register. No twin §7 (a gap). |
| §7.1 (intro + 12 bullets, 13 units) | DROPPED-provenance | Restatements; every rule's home is its mechanism section (§3.1–§3.5). No twin §7.1 (a gap). |
| §8 Open Items (12 units, all closed tombstones) | DROPPED-provenance | Closed-item register. No twin §8 (a gap). |

## TestbenchInjection — `LSQv2_TestbenchInjection_Spec.md`

Note on the source name: the source file is `LSQv2_TestbenchInjection_Spec.md` (no `_SubBlock`); the twin keeps the same filename (`LSQv2_TestbenchInjection_Spec.md`). This file specifies the testbench itself, so it has no test section of its own in the twin: its §6 test obligations are TEST-MAPPED like every other file's, and the twin's sections end at §5 (§6, §7, §8 are gaps).

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title line | CARRIED | Twin title, unchanged |
| Parent spec line (Block §3.2, §3.5, §5) | CARRIED | Twin header block, unchanged cites |
| Sibling specs line (§6 test-obligation pointers to other files) | CARRIED | Twin header block, reworded without §6 pointers: the twin set carries no test sections, so the pointer form cannot resolve; the obligation statement stands |
| gem5 reference line | DROPPED-provenance | — |
| Implementation line (testbench-only, no implementation) | CARRIED | Twin header block |
| ADRs carried line (ADR 0022, 0039, 0045) | DROPPED-provenance | The decisions stand as statements in twin §0 and §4 #3 |
| Introduction ¶1 (harness surfaces, §0–§5 shape, not the template shape) | CARRIED | Twin introduction ¶1 and §0 lead |
| Introduction ¶2 (consumer lists live in each section) | CARRIED | Twin introduction ¶2 |

### §0 Decisions in Force

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant lead (Block §0 declaration, no per-file §9.2) | CARRIED | §0 lead |
| Bullet: testbench release injector is mandatory (PL2 absent) | CARRIED | §0 |
| Bullet: PMA injection per test; hand-written oracle, no model-derived oracle | CARRIED | §0. The bullet's self-cite (this file's §4 #1) is dropped as a same-document pointer the twin states at §4 #1 itself |
| Bullet: vector uop stub emits the decode-side split | CARRIED | §0 |
| Bullet: memory interfaces are TB-served | CARRIED | §0 |
| Bullet: rate discipline and det = 1 | CARRIED | §0. The forward pointer to §5 is dropped; §5 carries the determinism statements |
| Bullet: final beat form (frozen payloads, no third form) | CARRIED | §0 |
| Bullet: TLBI-mark re-arm rule (no response-side epoch; walk-drain aggregation feeds `tlbi_sync_comp`) | CARRIED | §0. The bullet's superseded-response-epoch narrative is dropped; the live rule stands. Also stated at §4 #3 |
| Bullet: RAW fire-site observability (PSQ §3.9 site) | CARRIED | §0 |
| Bullet: `retire_ready` publication and the settled escape | CARRIED | §0. The escape is glossed in place (a drained, freed, or deallocated entry leaves the frontier set) |
| Bullet: IQ-entry lifetime at accept (IQ only; LoadUnit coalesce state excluded) | CARRIED | §0 |
| Bullet: ordering marks on the pending table, not the payload | CARRIED | §0 |
| Bullet: zero-participation load vacuous completion | CARRIED | §0 |
| Bullet: zero-participation store vacuous completion | CARRIED | §0 |
| Bullet: no Uncache queue (LRQ + park loop is the whole mechanism) | CARRIED | §0 |
| Bullet: cflow-beat responder; cross-line two-cflow order | CARRIED | §0 |
| Bullet: no high-side / UQ model; `is_frag1` presented as 0 | CARRIED | §0 |
| Bullet: `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0; two legal drivers | CARRIED | §0. The CSR address is carried as the notation the source states |
| Bullet: ownership of the remaining surfaces (redirect, commit drivers, capacity, NC gate) | CARRIED | §0 |
| Bullet: kind-split emission constraint (`uopNum_max = 8`) | CARRIED | §0, short form; the full bounds stand at §3's closing paragraph |
| Bullet: sole-producer claim scoped per-block | CARRIED | §0 |
| Bullet: two configurations (per-block / integration); bypass defined; integration boundary rules | CARRIED | §0 |
| Bullet: harness-completion census (201 constructable / 39 observe-only / 4 NOT constructable of 244, dated) and the four named missing surfaces | DROPPED-provenance | A dated measurement record. The four named surfaces (MergeBuffer return-beat fault injector, Rename/FreeList producer–observer, L1D Sbuffer overlay responder model, VSQ entry-state fault injector) have no mechanism statement anywhere in source §§1–5, so no twin home exists; flagged in the sweep report for the parent's review |

### §1 RAR Release Injector

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Purpose | CARRIED | §1 |
| Consumers | CARRIED | §1 |
| Table row API | CARRIED | §1 table |
| Table row Alignment | CARRIED | §1 table |
| Table row Determinism | CARRIED | §1 table |
| Table row Counters | CARRIED | §1 table |
| Table row Negative case — behavioural statement (zero releases ⇒ no `flushAfter`, violation counter 0) | CARRIED | §1 table |
| Table row Negative case — test obligation (the full LR/SC run) | TEST-MAPPED | §6's `test_rar_release_injector.py` row |
| Table row Relationship to v1 | DROPPED-provenance | The residue (the E1 port, not the v1 NukeGen path) already stands in the Purpose |
| Table row Same-cycle discipline | CARRIED | §1 table. The row's forward obligations on a future producer stand as statements |
| Closing note (releases queued, fired from the TB tick, at most one per cycle) | CARRIED | §1, closing paragraph. The latency-rationale framing is dropped; the mechanism fact stands |
| Amendment note (2026-10-19, C-G13 — producer contract is permanent) | DROPPED-provenance | The permanence statement stands in the Same-cycle discipline row |

### §2 PMA Injection

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Purpose | CARRIED | §2 |
| Consumers | CARRIED | §2 |
| Table row API | CARRIED | §2 table |
| Table row PBMT override (same-4K-page match, last match wins, no `pbmt` field on the result) | CARRIED | §2 table |
| Table row Default | CARRIED | §2 table |
| Table row Feeds | CARRIED | §2 table |
| Table row Constraint (overlap, last match wins, no merge) | CARRIED | §2 table |
| Amendment note (C-G13 — last-match-wins for `pbmt_map`) | DROPPED-provenance | The rule stands in the PBMT override and Constraint rows |

### §3 Vector Uop Stub — main table

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Purpose | CARRIED | §3 |
| Consumers | CARRIED | §3 |
| Table row API (emit calls, W1 echo sourcing, W31 bypass firing) | CARRIED | §3 table |
| Table row Instruction→uops decomposition | CARRIED | §3 table |
| Table row Field derivation (formula, `nf = 0` segment raise, hand-written expectations) | CARRIED | §3 table |
| Table row Execute side (E4a operand set, both execute ports, store data) | CARRIED | §3 table. The LoadUnit coalesce and StoreUnit STA computations are stated as consumers of the fields, with the no-other-carrier fact |
| Table row Credit/admission observability | CARRIED | §3 table |
| Table row Completion observation | CARRIED | §3 table |
| Table row Coverage knobs (incl. `vstart_resume`, `vl_eff`, `vl_new`) | CARRIED | §3 table |
| Table row Negative cases | CARRIED | §3 table. The retired range-echo negative case is dropped with the row's provenance: the live negative set stands |

### §3 Scalar stub subsection

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Subsection intro (scalar memory is a separate injection surface) | CARRIED | §3, scalar stub lead |
| Covers row | TEST-MAPPED | §6's `test_scalar_stub.py` row; the twin names the surface at the subsection lead |
| Table row API (frozen scalar field sets, no `ssid` field) | CARRIED | §3 scalar table |
| Table row Address construction | CARRIED | §3 scalar table |
| Table row Scalar `nsLsElem = 2` (split law −2/+1/+1, crossing 0 at STA) | CARRIED | §3 scalar table |
| Table row Cross-line pair | CARRIED | §3 scalar table |
| Table row Same-cycle discipline | CARRIED | §3 scalar table |

### §3 Placeholder, barrier, and CBO subsection

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Subsection intro | CARRIED | §3, placeholder lead |
| Covers row | TEST-MAPPED | §6's `test_placeholder_barrier.py` row |
| Table row Placeholder API (kind set {fence, aq_anchor} only) | CARRIED | §3 placeholder table |
| Table row `barrier_processed` driver (`nonSpecInstReady`) | CARRIED | §3 placeholder table |
| Table row CBO API | CARRIED | §3 placeholder table |
| Table row Barrier hold assertions | CARRIED | §3 placeholder table |
| `rl_anchor` removal narrative (inside the Placeholder API row) | DROPPED-provenance | The live kind set stands in the row; no `rl` anchor kind exists |

### §3 Redirect / squash subsection

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Subsection intro (this file owns the surface) | CARRIED | §3, redirect lead |
| Covers row | TEST-MAPPED | §6's `test_redirect_squash.py` row |
| Table row API (frozen `ic_squash`, sidebands, TB-side ROB stub counters) | CARRIED | §3 redirect table |
| Table row How the squash reaches the DUT (mark-and-drain, aftermath surface) | CARRIED | §3 redirect table |
| Table row Trap / exception / interrupt sources — port facts (no source field, arity unchanged, `vstart` carried on the execute ports) | CARRIED | §3 redirect table |
| Table row Trap row — test obligations (the three constructible cases) | TEST-MAPPED | §6's `test_redirect_squash.py` row |

### §3 Commit / retire subsection

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Subsection intro (drivers for the two frozen commit ports) | CARRIED | §3, commit lead |
| Covers row | TEST-MAPPED | §6's `test_commit_drivers.py` row |
| Table row API (frozen payload, seqnum echo, advisory `retire_pos`) | CARRIED | §3 commit table |
| Table row What a call does (W12 routing, retire walk, `rob_head` publication) | CARRIED | §3 commit table |
| Table row The head hold (emit-and-withhold; no commit-gate knob) | CARRIED | §3 commit table |
| Table row Same-cycle discipline (`commitWidth`, CL instantiation 1) | CARRIED | §3 commit table |
| Table row `fault_state_free` driver (W46) | CARRIED | §3 commit table |

### §3 Capacity / watermark subsection

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Subsection lead | CARRIED | §3, capacity lead |
| Table row API (`prefill_psq(n)`; no reservation-pointer driver; test-only initial-state knobs) | CARRIED | §3 capacity table. The row's Block §7 register cite is dropped: the twin set's Block has no §7 |
| Deleted `occupy_credits(k)` surface (struck in the source) | DROPPED-provenance | A removed surface; nothing stands in the twin |

### §3 NC commit-gate subsection

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Subsection intro | CARRIED | §3, NC gate lead |
| Table row Construction (`emit_nc_load`, PMA-declared range, both arms, no gate wire) | CARRIED | §3 NC table. The row's Block §7 register cite is dropped as above |

### §4 Responder Obligations

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Introduction (responders extend the monkey-patch surface) | CARRIED | §4 lead |
| Consumers (i)–(iii) | CARRIED | §4 |
| #1 Type observable (hand-written expected tables; model classifier never the oracle) | CARRIED | §4 #1 |
| #2 Probe fires regardless (no zero-`VAProbeReq` observable) | CARRIED | §4 #2 |
| #3 E2 responder (classify import, `tlb_hint` intake-and-echo, no epoch field) | CARRIED | §4 #3. The PAR-4 superseded-epoch narrative and the F-25 override-deletion narrative are dropped; the live statements stand positively |
| #3 `cmd` intake (`cmd ∈ {ld, st, atom_w}`, per-class keying, seven-field response) | CARRIED | §4 #3 |
| #3 No responder-owned state | CARRIED | §4 #3 |
| #3 The stale case (DUT-produced via `tlbi_inv`; decidable via `stale_drop_count`) | CARRIED | §4 #3 |
| #4 Counters (per-type, `cmd_class_count`, beat/drop/action counters, `per_uop_entry_count`) | CARRIED | §4 #4 |
| #4 Credit conservation counter (five-term form over `free_credits`, all five mutators) | CARRIED | §4 #4 |
| #4 What the testbench observes (`write_addr` not TB-observable; conditional per-cflow probe shape) | CARRIED | §4 #4. The dangling same-document cite to a §4.0a is dropped; the probe convention paragraph carries the rule |
| #4 Beat and frontier samplers (K = `DcacheWritePorts`; six frontiers named) | CARRIED | §4 #4 |
| #4 Probe convention (test-only probe, global-pool `free_credits`) | CARRIED | §4 #4 |
| #4 Deleted epoch sampler (struck in the source) | DROPPED-provenance | A removed surface; nothing stands in the twin |
| #5 LRQ replay visibility (control-plane causes; no uncache-buffer bypass) | CARRIED | §4 #5 |
| #6 Cflow beats (i) frozen PA-request payloads | CARRIED | §4 #6 (i). The payload tuples are the frozen Block §3.1 pair (`StoreToDCacheReq`, `LoadToDCacheReq`) and the `LoadDCacheResp` response, carried as notation. CORRECTED 2026-12-05: the first twin draft stated invented tuples under a false character-for-character claim here; the full re-audit found them and the re-audit fix batch restored the frozen forms |
| #6 (ii) `cflow_hint` intake-and-echo; beat tuple not on this channel | CARRIED | §4 #6 (ii) |
| #6 (iii) Non-contiguous byte-key set | CARRIED | §4 #6 (iii) |
| #6 (iv) Settled width (`VLENB` settled) | CARRIED | §4 #6 (iv) |
| #6 System-monitor model (`excl` / `exok`) | CARRIED | §4 #6 |
| #7 Cross-line store responder (two cflows, one shared `idx`, own-`vaddr` keying) | CARRIED | §4 #7. The DTLBPorts census parenthetical is dropped: census colour, no mechanism |
| #8 Maintenance-action responder | CARRIED | §4 #8 |
| #9 Control plane (`tlbi_inv`, `translate_nack`, `translate_fault`, `respond_after`, `respond_bytes`) | CARRIED | §4 #9 |
| #9 Deleted echo-override bullet (struck in the source) | DROPPED-provenance | The live residue stands as one sentence: no echo-override driver exists |
| #10 Samplers (six frontiers; `sq_empty_sample`; `bc_free_sq_sample` global-pool form) | CARRIED | §4 #10 |
| #11 Store-buffer absorb completion | CARRIED | §4 #11 |

### §5 Determinism

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Bullet det = 1 | CARRIED | §5 |
| Bullet no `id()`-keyed state, no identity sort, no GC-order dependence | CARRIED | §5 |
| Bullet cycle-relative timing | CARRIED | §5 |
| Bullet explicit `seed` | CARRIED | §5 |

### §6 Test Obligations

The intro paragraph (red tests must exist before injector use by other specs' tests) and every row are TEST-MAPPED: the twin carries no test section. The obligation files named are the source's own test files.

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Intro paragraph | TEST-MAPPED | This section's head note |
| `test_rar_release_injector.py` | TEST-MAPPED | §1 (incl. its Negative case row) |
| `test_pma_injection.py` | TEST-MAPPED | §2 |
| `test_vec_uop_stub.py` | TEST-MAPPED | §3 main table |
| `test_vector_stub_coverage.py` | TEST-MAPPED | §3 Coverage knobs row |
| `test_scalar_stub.py` | TEST-MAPPED | §3 scalar subsection Covers |
| `test_placeholder_barrier.py` | TEST-MAPPED | §3 placeholder subsection Covers |
| `test_redirect_squash.py` | TEST-MAPPED | §3 redirect subsection Covers and trap row |
| `test_commit_drivers.py` | TEST-MAPPED | §3 commit subsection Covers |
| `test_nc_commit_gate.py` | TEST-MAPPED | §3 NC subsection |
| `test_responder_type_observable.py` | TEST-MAPPED | §4 #1 |
| `test_responder_counters.py` | TEST-MAPPED | §4 #4 |
| `test_responder_cmd_intake.py` | TEST-MAPPED | §4 #3 |
| `test_responder_tlb_hint_echo.py` | TEST-MAPPED | §4 #3, §4 #6 (ii) |
| `test_responder_cflow_beats.py` | TEST-MAPPED | §4 #6 |
| `test_cross_line_store_responder.py` | TEST-MAPPED | §4 #7 |
| `test_responder_control_plane.py` | TEST-MAPPED | §4 #9 |
| `test_frontier_samplers.py` | TEST-MAPPED | §4 #4, §4 #10 |
| `test_cross_line_two_cflow_order.py` | TEST-MAPPED | §0, §4 #7 |
| `test_zero_participation_load.py` | TEST-MAPPED | §0 |
| `test_zero_participation_store.py` | TEST-MAPPED | §0 |
| `test_tlbi_stale_response.py` | TEST-MAPPED | §4 #3 |
| `test_lrq_replay_visibility.py` | TEST-MAPPED | §4 #5 |
| `test_integration_per_block.py` | TEST-MAPPED | §0 two-configurations bullet |
| `test_integration_parent_composed.py` | TEST-MAPPED | §0 two-configurations bullet |
| `test_bypass_vs_integration.py` | TEST-MAPPED | §0, §3 |
| `test_determinism.py` | TEST-MAPPED | §5 |

### §7 v1 Delta

All of §7 is the file's history against v1. Every unit is DROPPED-provenance; the mechanism residue of each stands in the twin at the location named.

| Source unit | Disposition | Twin location / note |
|---|---|---|
| v1 surface replacement narrative (injector/stub/responder replace the v1 surfaces) | DROPPED-provenance | The surfaces stand at §1–§4 |
| Gate 2 obligations narrative | DROPPED-provenance | The obligations stand at §3 and §4 |
| Gate-A/B/C harness-completion narrative (incl. the dated census) | DROPPED-provenance | See the §0 census entry above |
| Wave-2 surfaces narrative (scalar stub, placeholder, redirect, commit drivers) | DROPPED-provenance | The surfaces stand at §3's subsections |
| Grill confirmations narrative | DROPPED-provenance | The confirmed statements stand at §0, §3, §4 |
| §20 items list | DROPPED-provenance | The items' mechanism homes are §0, §3, §4 as itemised in §8 below |

### §8 Open Items

| Source unit | Disposition | Twin location / note |
|---|---|---|
| [g-5] cross-line two-cflow question | DROPPED-provenance | Closed as a statement: §4 #6, §4 #7, and the §0 cflow-beat bullet carry the ruling |
| [g-6] shared-`idx` question | DROPPED-provenance | Closed as a statement: §4 #7 and the §0 cflow-beat bullet |
| [g-9] `VEC_LFST_ENABLE` driver question | DROPPED-provenance | Closed as a statement: the §0 CSR bullet names both legal drivers |
| [LMUL] kind-split bound (segment and non-segment forms) | CARRIED | §3, closing paragraph after the main table; the short form stands in §0 |
| [g-P4] sampler-set question | DROPPED-provenance | Closed as a statement: the §4 #4 sampler set and §4 #10 carry the full set |
| C-G15 confirmation note | DROPPED-provenance | — |
| [§20 G-40] trap-source question | DROPPED-provenance | Closed as a statement: the §3 redirect trap row carries the source-less redirect ruling |
| Status-of-flags bullet (meta status of the §8 items) | DROPPED-provenance | Meta-commentary on the source file itself |

## DTLBProbeCL — `DTLBProbeCL_SubBlock_Spec.md`

### Header and introduction

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Title | CARRIED | Twin title |
| Parent spec line | CARRIED | Twin header block, short-name form |
| Wiring parent line | CARRIED | Twin header block, short-name form |
| Consumers line | CARRIED | Twin header block; the ADR cite in the LRQ §3.6 gloss is stripped, the wake statement stands |
| Behavioral-reference line (XS, ADR 0015) | DROPPED-provenance | The probe's behavior is stated at twin §0 and §3.1 |
| Implementation line | CARRIED | Twin header block |
| ADRs carried line | DROPPED-provenance | — |
| Introduction paragraph (block role, in-flight state, probes, routing) | CARRIED | Twin introduction |
| "v1 sub-block kept + amended" paragraph (cutover disposition, scope lock) | DROPPED-provenance | History and scope meta-commentary |

### §0 Inherited Frozen Decisions

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Variant sentence of the §0 lead | CARRIED | §0 lead |
| ADR 0022 tag bullet (bit field, `ReqTagW`, pure bit extraction, D-Cache tag key) | CARRIED | §0 |
| G-11 amendment sub-bullet (routing is not identification; the match datum is `tlb_hint`) | CARRIED | §0 |
| G-29 amendment sub-bullet, functional statements (tag on the wire unchanged, routing only; both tables indexed `(is_sq, tlb_hint)`; independent entries per tag) | CARRIED | §0 |
| G-29 amendment sub-bullet, rejected alternatives (wider `ReqTagW`, retagging, separate queue) | DROPPED-rationale | — |
| `idx` bullet (VLQ id / VSQ id; cross-line pair shares `idx` under one VSQ entry; responses attributed by `tlb_hint`; store side presents `is_frag1` as `0`; load side fragment-splice selector) | CARRIED | §0 |
| Pre-ADR-0022 tag form sub-bullet | DROPPED-provenance | Superseded form |
| ADR 0015 bullet (probe channel belongs to this block; `l1_hit` consumer only at LoadUnit; no probe-skip port; probe fires regardless of `isCacheable`; parallel issue) | CARRIED | §0 |
| ADR 0039 bullet (`fault` is a descriptor on both ports; per-request self-contained VM context) | CARRIED | §0; the ADR 0057 supersession narrative is not carried |
| E2 bullet (`classify()` runs here at translation time; Block §5 owns encoding, precedence, `isCacheable`) | CARRIED | §0 |
| C-10 bullet (3-valued `cmd`; `atom_w` store class for non-LR atomics, SC, and the `is_amo_half` cflow; no `is_load`) | CARRIED | §0; the XS parity tag phrase is not carried, the class rule stands |
| Two-carriers bullet ((i) `C_TM` wake is the per-request match; (ii) no epoch level, re-arm on the `tlbi_inv` mark, LRQ serialization, `tlb_walk_done` outstanding-set-empty only) | CARRIED | §0, as positive statements; the DELETED framing is stripped |
| R4 bullet (no UnalignQueue; cross-line store is two ordinary cflows under one VSQ entry) | CARRIED | §0 |
| R3 bullet (`DTLBPorts` is a derived service width) | CARRIED | §0; the census itself stands at §1.1 |
| Scope-lock bullet (G-6 scope, the G-20 epoch obligation and its discharge by removal) | DROPPED-provenance | Meta-commentary; the removal itself is carried at §1.1 and §1.6 |

### §1.1 Translation Request

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `translate_req` row (`tlb_hint` a real field, off-tag, requester-supplied; `cmd` 3-valued; tag form; `force_virt` override and two-stage walk) | CARRIED | §1.1 table |
| Era-absence passage inside the row (no epoch field; freshness structural at PSQ §2 / LRQ §3.6; hint stable across re-issue) | CARRIED | §1.1, paragraph after the table |
| Probe-groups passage (LQ group `DcacheReadPorts` = 3, SQ group `storeAddrPorts` = 2, independent; `min(DTLBPorts, count)` service; membership by side) | CARRIED | §1.1, second paragraph after the table |
| `DTLBPorts` definition paragraph | CARRIED | §1.1; the "replaces the earlier ≤ 5" clause is DROPPED-provenance inside this unit and is not carried |
| Census row 1 (`LoadPorts` = 3) | CARRIED | §1.1 census table |
| Census row 2 (`storeAddrPorts` = 2) | CARRIED | §1.1 census table |
| Census row 3 (`VStoreAddrPorts` = 1) | CARRIED | §1.1 census table |
| Census row 4 (entry-driven re-translation = 1) | CARRIED | §1.1 census table |
| Census total row (7) | CARRIED | §1.1 census table |
| Normative property 1 (load side contributes `LoadPorts` only; a vector load's translate is not a separate requester) | CARRIED | §1.1 |
| Normative property 2 (`DTLBPorts` bounds call rate, not service latency; arbitrated service; the = 1 default does not stand) | CARRIED | §1.1 |

### §1.2 DTLB Request

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `dtlb_req` row (in-core MMU producer; `force_virt` forwarded, two-stage walk; `cmd` verbatim; `tlb_hint` rides for the echo only; self-contained VM context field list) | CARRIED | §1.2 table |

### §1.3 DTLB Response

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `dtlb_resp` row (MMU `epoch` echo and the unstamped sentinel; `tlb_hint` echoed unchanged; `is_sq` not carried; fault descriptor field glosses; at most one response per cycle) | CARRIED | §1.3 table, as stated in the source; the `epoch` field is the MMU-side port field and no statement in this file consumes it |

### §1.4 Speculative L1 Probe

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `dcache_va_probe_req` row (no `memory_type` on the live VA form; VA-leg position do-not-care) | CARRIED | §1.4 table |
| `dcache_va_probe_pa` row (PA for tag comparison at cycle N+1, carries the `classify()` result) | CARRIED | §1.4 table |
| `dcache_va_probe_cancel` row (cancel from the fault arm and the miss-recovery arm; L1D frees the entry and synthesizes the abort; exactly one completion, XOR with the PA leg) | CARRIED | §1.4 table |

### §1.5 L1 Probe Response

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `dcache_va_probe_resp` row (`hit` semantics; the miss abort on a DTLB-missed request) | CARRIED | §1.5 table |

### §1.6 Translation Result

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `translate_result` row (seven fields; `l1_hit` bypass; `l1_data` reserved, produced at §3.3, consumed by no block; fault descriptor) | CARRIED | §1.6 table |
| `memory_type` bullet (computed at translation time; valid whenever `fault` is None; consumer must not key on it on a fault arm) | CARRIED | §1.6 |
| Removed-epoch bullet (no epoch field on either port; no generation comparison; freshness structural; stale-clear is the fresh result; no `xlate_epoch` spelling) | CARRIED | §1.6, as absence statements |
| `tlb_hint` bullet (seventh field, echoed; own width; not `tag`; `tlb_hint_id` naming; the `C_TM` predicate; the echo reads the identity-keyed §2 entry) | CARRIED | §1.6; the source's "PSQ/ORB location" spelling is rendered "transaction-table slot id (PSQ §1.3/§2)" — ORB is a dissolved concept in the set |

### §2 Internal State

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `state_in_flight` row (identity key `(is_sq, tlb_hint)`; disjoint hint namespaces; uniqueness by construction and by the hold; `cmd` and the latched hint) | CARRIED | §2 table |
| `state_pending_pa` row (same identity key; same-tag requests never overwrite each other's staged PA) | CARRIED | §2 table |
| Deleted `tag_alloc_counter` row (tombstone) | DROPPED-provenance | Its functional residue stands at §2 after the table: this block never allocates a tag |

### §3.1 `translate_req`

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Step 1 (identity-keyed save; the unoccupied-slot hard assert; the save never overwrites a live entry) | CARRIED | §3.1 #1 |
| Step 2 (`dtlb_req` in the §1.2 form; hint rides for the echo; `force_virt` keys the two-stage walk; `cmd` rides) | CARRIED | §3.1 #2 |
| Step 3 (speculative probe issue) | CARRIED | §3.1 #3 |
| Miss-arm passage (no completing result on a miss; `miss(tlb_hint_id)` with `tlb_hint_id := tlb_hint`; the encoding LoadUnit §3.2 #4 names; no epoch on the arm or the wake) | CARRIED | §3.1, "The miss arm" |
| Identity-outlives-the-kill passage (the id is held until its response lands and is matched-and-dropped; this block only echoes it; the alias hazard the hold closes) | CARRIED | §3.1, "The identity outlives the kill" |

### §3.2 `dtlb_resp`

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Key-formation paragraph ((arrival side, echoed `tlb_hint`); no tag decode, no tag-to-entry map) | CARRIED | §3.2 lead |
| Step 1 (miss: keep the entry in flight, surface the miss arm) | CARRIED | §3.2 #1 |
| Step 2 (fault arm: no `classify()`; fault `translate_result`; probe completes by cancel, never by PA; PBMT=11 surfaces as a fault on this arm; `memory_type` position do-not-care) | CARRIED | §3.2 #2 |
| Step 3 (completion: `classify()` and the staged `memory_type`; PA leg for the probe; identity-keyed `state_pending_pa` save) | CARRIED | §3.2 #3 |
| Closing paragraph (every response carries its own request's hint, fixed at accept; pre-invalidation result unconsumable structurally; attribution is mechanical) | CARRIED | §3.2 closing paragraph |

### §3.3 `dcache_va_probe_resp`

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Probe-pair completion invariant (exactly one completion per accepted probe: PA leg or cancel leg) | CARRIED | §3.3 lead |
| Scope tail of the invariant paragraph (the cancel leg's version scoping) | DROPPED-provenance | — |
| Attribution paragraph (strictly in-order channel; one response per probe; hit latency; the miss abort; in-order consumption against the oldest outstanding request; the response's tag selects nothing; no timeout) | CARRIED | §3.3 |
| Step 1 (`hit = True` result) | CARRIED | §3.3 #1 |
| Step 2 (`hit = False` result; parent sends `dcache_pa_req`) | CARRIED | §3.3 #2 |
| Exception (the miss abort is consumed and discarded; no result; the request completes at the walk) | CARRIED | §3.3 #2 exception |
| Single-slot registered-output blockquote | DROPPED-provenance | Superseded form; its arbitration semantics are carried by the multi-slot unit below |
| Multi-slot result blockquote (at least `DTLBPorts` result slots; DTLB results before deferred L1 results; deferred results latched and drained, never dropped) | CARRIED | §3.3, "Result output" |

### §3.4 DTLB Miss Recovery

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Step 1 (the probe cannot complete; no PA at cycle N+1; the comparison never runs) | CARRIED | §3.4 #1 |
| Step 2 (the cancel leg completes the parked pair from this arm; the abort is consumed and discarded) | CARRIED | §3.4 #2; the clause that names the former implicit/timeout completion practice is DROPPED-provenance inside this unit and is not carried |
| Step 3 (the requester holds `tlb_hint_id` and waits on the per-request match) | CARRIED | §3.4 #3 |
| Step 4 (walk-completion result, `l1_hit = False`; the parent re-issues via `dcache_pa_req`; the held id cannot alias; phase-sequential sends, no same-request arbitration) | CARRIED | §3.4 #4 |

### §3.5 Walk-Drain Signal

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Lead passage (the ratification and deletion history of the carrier shape and the latched copy) | DROPPED-provenance | The surviving facts stand in the table rows below |
| The signal name `tlb_walk_drain(tid)` | CARRIED | §3.5 lead |
| Definition row (one-cycle event on the transition of the outstanding set to empty; not a level) | CARRIED | §3.5 table |
| Naming-home row | DROPPED-provenance | Meta-commentary about the set; the name itself is carried |
| Producer row (the parent, from its per-tid aggregation; no counter; this block does not drive it; `state_in_flight` is the DTLB-side view) | CARRIED | §3.5 table |
| Effect row (the parent republishes `tlb_walk_done[tid]`, the outstanding-set-empty quantity, and advances nothing else) | CARRIED | §3.5 table |
| Consumers row (the LRQ re-arm keys on the `tlbi_inv` mark, not on this event; `C_TM` is not a consumer) | CARRIED | §3.5 table |
| Not-the-same-as row (`tlb_walk_drain` the event, `tlb_walk_done[tid]` the level; the two survivors are distinct) | CARRIED | §3.5 table |

### §4 Timing

| Source unit | Disposition | Twin location / note |
|---|---|---|
| DTLB hit + L1 hit row | CARRIED | §4 table |
| DTLB hit + L1 miss row | CARRIED | §4 table |
| DTLB miss row | CARRIED | §4 table |

### §5 Simplifications and Explicitly Out of Scope

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `DTLBPorts` service-width bullet (three-way sharing; upper bound `DTLBPorts` = 7) | CARRIED | §5; the "replacing 5" and legacy-default clauses are not carried (the default's status stands at §1.1) |
| DTLB miss modeling bullet (multi-cycle latency, no page walk FSM) | CARRIED | §5 |
| IMPLEMENTED bullet (parent issues two `translate_req` calls) | DROPPED-provenance | Implementation-status marker; the two-request cross-line fact is carried at §0 |
| IMPLEMENTED bullet (stale re-translation wired) | DROPPED-provenance | Implementation-status marker; the re-translation facts are carried at §1.1 and §3.2 |

### §6 Test Obligations

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `test_translate_req_tag.py` | TEST-MAPPED | §0, §1.1, §1.3 |
| `test_duplicate_request_identity.py` | TEST-MAPPED | §1.6, §2, §3.1, §3.2, §3.3 |
| `test_cmd_class.py` | TEST-MAPPED | §1.1, §1.2, §1.6 |
| `test_translate_result_fields.py` | TEST-MAPPED | §1.6, §3.2 |
| `test_pbmt_reserved_fault.py` | TEST-MAPPED | §3.2 |
| `test_tlb_hint_wake.py` | TEST-MAPPED | §1.6, §3.1, §3.3, §3.4 |
| `test_service_width.py` | TEST-MAPPED | §1.1, §5 |
| `test_walk_drain_event.py` | TEST-MAPPED | §3.5 |
| `test_dtlb_probe_cl.py` | TEST-MAPPED | §3.3, §3.4 |

### §7 v1 Delta

| Source unit | Disposition | Twin location / note |
|---|---|---|
| `is_load` → `cmd` row (`translate_req`) | DROPPED-provenance | The current form stands at §0, §1.1, §3.1 |
| `is_load` → `cmd` row (`dtlb_req`) | DROPPED-provenance | The current form stands at §1.2 |
| Tag-form row (offset form → bit field) | DROPPED-provenance | The current form stands at §0 |
| `translate_result` 5 fields → 7 fields row | DROPPED-provenance | The current form stands at §1.6 |
| Miss-arm producer row | DROPPED-provenance | The current form stands at §3.1 |
| `DTLBPorts` bound row | DROPPED-provenance | The current form stands at §1.1 |
| Walk-drain naming row | DROPPED-provenance | The current form stands at §3.5 |
| Parent-citation row | DROPPED-provenance | The current form stands in the twin header |

### §8 Open Items

| Source unit | Disposition | Twin location / note |
|---|---|---|
| Register introduction line | DROPPED-provenance | Scope register, meta-commentary |
| Obligation 1 (`cmd` on `translate_req`) | DROPPED-provenance | Register row; the obligation itself is carried at §0, §1.1, §1.2, §3.1 |
| Obligation 2 (`memory_type` on `translate_result`) | DROPPED-provenance | Register row; carried at §1.6, §3.2, §3.3 |
| Obligation 3 (`tlb_hint` on both ports) | DROPPED-provenance | Register row; carried at §0, §1.1, §1.6, §2, §3.1–§3.4 |
| Obligation 4 (the `tlb_hint_id` miss arm) | DROPPED-provenance | Register row; carried at §3.1 |
| Obligation 5 (the tag re-spec) | DROPPED-provenance | Register row; carried at §0, §1.1 |
| Obligation 6 (`DTLBPorts` census) | DROPPED-provenance | Register row; carried at §0, §1.1, §5 |
| Obligation 7 (the walk-drain signal name) | DROPPED-provenance | Register row; carried at §3.5 |
| Closed G-20 item (the request-side `epoch` carrier, resolved and then removed) | DROPPED-provenance | The removal is carried at §1.1, §1.6, §2, §3.1 as absence statements |
| Closed G-29 item (the tables' identity key) | DROPPED-provenance | The keying is carried at §0, §1.6, §2, §3.1, §3.2 |
| Open struck item (the probe-skip decision port does not exist) | DROPPED-provenance | The absence is carried at §0 and §1.6 |

### DTLBProbeCL totals

| Disposition | Count |
|---|---|
| CARRIED | 72 |
| TEST-MAPPED | 9 |
| DROPPED-provenance | 31 |
| DROPPED-rationale | 1 |
| UNCLASSIFIED | 0 |
| **Total** | **113** |

---

## Corrections — 2026-12-05 fix batch (Gemini STE100 audit validation)

# LRQ — fix-batch corrections (2026-12-05)

- Source §1.1 `tlb_echo_landed` row — CORRECTION: the twin's §1.1 row stated the stale single form (payload `(tid, lrq_idx)`, bound ≤ `LoadPorts`). The ruled vector form is restored: payload `(tid, landed: [(tid, lrq_idx)] ≤ DTLBPorts)`, caller LoadUnit s1 (W44), 1 call/cycle, and the clear applies to each named entry. Disposition remains CARRIED to twin §1.1.
- Source §1.1 `mdp_wakeup` row — CORRECTION: the source's bounds were missing from the twin's §1.1 row. Restored in the payload cell: `(tid, vsq_ids)` per group, ≤ `MaxThreads` groups, total `vsq_ids` ≤ `DependentBroadcastWidth`. Disposition remains CARRIED to twin §1.1.
- Source §3.4 (return path), complete kind — CORRECTION: twin §3.4 item 1 carried two fabricated sentences (a vector release at "MergeBuffer §3.6" fired by a LoadUnit `data_arrived_notify` (W36) edge; neither the section nor the edge exists). Both sentences are removed, with the orphaned "This structure does not fire that edge." The source completion fact is now stated: a vector cflow's completion is a direct partial write into the renamed destination; a scalar cflow's completion is a scalar writeback. Disposition remains CARRIED to twin §3.4 item 1.
- Source §3.5 field-state table ("The kill window, composed") — NEW UNIT: content carried in §3.5/§4 prose (tables not reproduced as tables). Two of its facts were previously implicit only and are now stated explicitly at twin §3.5: while an entry is held, its `allocated` bit stays set and the slot cannot recycle; the mark does not clear the entry's stored address or cflow payload.
- Source §4 latency table — NEW UNIT: content carried in §3.5/§4 prose (tables not reproduced as tables).

# Ledger correction entries — fix batch, Block + MergeBuffer (2026-12-05)

Source: Gemini STE100 audit validation (validation_2026-12-05-gemini-ste100-audit-DRAFT.md).
These entries correct the sweep's original ledger entries for the two files.

## Block — `LSQv2_Block_Spec.md`

### Correction — §2 width table (supersedes the grouped §2 entry)

- The sweep's grouped ledger entry for §2 claimed "Width table: all width rows
  (notation) — CARRIED". That claim was WRONG: two rows had no twin home.
- `MaxThreads` row (source §2 width table) — **CARRIED, restored 2026-12-05**:
  twin §2 width table, after the `TlbHintW` row. Config `P.MaxThreads`,
  value = 1 (the bare-metal testbench and parity configuration value, the only
  configuration this set is parameterized for); a core parameter, not
  LSQv2-owned. The restoration also repairs §2.4a's pointer to "§2's
  width-table row", which dangled while the row was absent.
- `NumEnabledThreads` row (source §2 width table) — **CARRIED, restored
  2026-12-05**: twin §2 width table, after the `MaxThreads` row. Config,
  value = 1 at the stated configurations; the count of enabled threads, stated
  by the configuration alongside `MaxThreads`; a core parameter, not
  LSQv2-owned.

## MergeBuffer — `LSQv2_MergeBuffer_SubBlock_Spec.md`

### Correction — §3.1 #3 (the earlier entry folded this clause into a wholesale CARRIED)

- Source §3.1 #3's negative clause "no `memory_type` discriminator is needed on
  the beat or on the slot" — **CARRIED, restored 2026-12-05**: twin §3.1 #3,
  among the item's closing negative statements, as "No `memory_type`
  discriminator exists on the beat or on the slot."

### Correction — §1.1 / §2 `alloc_slot` exclusions (the earlier entries recorded the `vecMode` half only)

- Source §1.1 `alloc_slot` payload site: the exclusion is `vecMode`/`nf` only —
  the `nf` half was absent from the twin. **CARRIED, restored 2026-12-05**:
  twin §1.1 `alloc_slot` row now reads "`vecMode` and `nf` are not on this
  payload. No mechanism in this block reads `vecMode` or `nf`."
- Source §2 latch site: the exclusion is `vecMode`/`nf` only — the `nf` half
  was absent from the twin. **CARRIED, restored 2026-12-05**: twin §2
  shape-fields row now reads "The `vecMode` and `nf` fields are not latched",
  and the row's closing payload sentence reads "The payload does not carry
  `vecMode` or `nf`."

### VSQ / RAR / LQSupport / StoreSetCL / small sites

Wording-level corrections inside units already recorded CARRIED; no disposition changes: VSQ ruling-tag attribution removed (mechanism names; §0 decision labels and label pointers stand); RAR XS provenance wrappers stripped to fact form; LQSupport pinpoint XS cites removed and one prose-cell semicolon split; StoreSetCL §6.4 cite anchored to Block; LoadUnit §3.4 row 6b restated as prohibition-only tombstone form and history narratives restated positively; StoreUnit, VectorLSQ, VLQ, Parent, TestbenchInjection, DTLBProbeCL, PSQ history-word and reference-form fixes as recorded in landing_2026-12-05-ste100-fix-batch-DRAFT.md.

---

## De-duplication pass — 2026-12-05 (corrected Q3)

Within-file restatements converted to references to their mechanism homes; §0 bullets compressed only where fully homed. Per-file entries:

# Ledger fragment — de-dup pass (corrected Q3), Block + Parent (2026-12-05)

Units whose twin rendering changed from a statement to a reference to the
stating section in the same file. Disposition of every unit below stays
CARRIED; only the twin rendering changed. The home statement is untouched
in every case.

## Block — `LSQv2_Block_Spec.md`

| Source unit | Change | Home (twin) | Reference site (twin) |
|---|---|---|---|
| §2.1 `ElemDataW` row — the `write_addr` per-cflow call-bound statement | statement → reference | §0, Concept row: `PSQCredits` | §2.1 `ElemDataW` row |
| §0 Concept row: NSQ — the `psq_resv_ptr` advance sentences | statement → reference | §0, Concept row: Reservation pointers | §0 NSQ row |
| §2 width row: `LQIdW` — the safe-distance, depth-120, and liveness-gate sentences | statement → reference | §0, Concept row: Space | §2 `LQIdW` row |
| §3.4 closing paragraph (cross-line scalar stores) — the two-cflow mechanism sentences | statement → reference (the no-`paddr2` shape, no second-address home, and mixed-attribute sentences stay as statements) | §0, Concept row: Cross-line scalar store | §3.4 closing paragraph |
| §6.2 Scalar store, step 4 — the `sta_done` vacuity paragraph | statement → reference | §0, Concept row: `sta_done` | §6.2 step 4 |
| §6.4a Vector store uop, step 5 — the `sta_done` hold paragraph | statement → reference | §0, Concept row: `sta_done` | §6.4a step 5 |
| §6.4a Vector store uop, step 5 — the settled-escape paragraph | statement → reference | §3.6, the `retire_ready` settled escape | §6.4a step 5 |
| §6.4a Vector store uop, step 5 — the retire ≠ free recap | statement → reference | §6.2 step 6 | §6.4a step 5 |
| §2.2 `PSQCredits` row — the owner, parent-read, and five-mutator sentences | statement → reference | §0, Concept row: `PSQCredits` | §2.2 `PSQCredits` row |
| §2.4 Minimal parity configuration — the ORBSize "absorb" reading sentences | statement → reference (the tier's liveness sentence stays) | §2.2, `ORBSize` row | §2.4 |
| VLEN tiers table, `ORBSize` row — the window-basis and reading-status sentences | statement → reference (the parity-and-above equality sentence stays) | §2.2, `ORBSize` row | VLEN tiers table, `ORBSize` row |
| §2.6 Validation constraints — the size-formula `ORBSize` bullet (the later ORBSize bullet) | statement → reference (the config-sweep assert sentence stays) | §2.6, the per-uop `PSQCredits` bound bullet | §2.6, the size-formula bullet |
| §3.1 `snoop_inv` row — the routing sentences | statement → reference | §3.2 | §3.1 `snoop_inv` row |
| §3.6 Head priority bullet — the exclusive-claim, wait-behind, and bounded-wait sentences | statement → reference (the shared-NSQ scoping sentence stays) | §0 I1 | §3.6 Head priority bullet |
| §6.2 Scalar store, step 2 — the cross-line tag-form sentences | statement → reference | §2, the `is_frag1` notes | §6.2 step 2 |
| §6.6 Squash / redirect — the `vstart` three-case enumeration sentence | statement → reference | §0, Concept row: `vstart` | §6.6 |
| §3.1 post-frozen note: Retire key — the retire-key and seqnum sentences | statement → reference (the walk and retire ≠ free sentences stay) | §3.1, the `commit_loads` / `commit_stores` row | §3.1 post-frozen notes |
| §6.1 Scalar load, step 6 — the retire-key sentences | statement → reference | §3.1, the `commit_loads` / `commit_stores` row | §6.1 step 6 |
| §0 Concept row: VSQ-id frontiers — the closing pre-STA / drained sentences | statement → reference | §0, Concept row: `sta_done` | §0 VSQ-id frontiers row |
| §2 Shared-queue restatement paragraph — the admission sentences | statement → reference | §0, Concept row: `PSQCredits` | §2 shared-queue paragraph |
| §2.4a Multi-thread configuration — the shared-pools admission sentence | statement → reference | §0, Concept row: `PSQCredits` | §2.4a |
| §2.6 Retire-gate fact production bullet — the `sta_done` set, clear, and born-clean sentences | statement → reference (the fact definitions and asserts stay) | §0, Concept row: `sta_done` | §2.6 Retire-gate bullet |
| §2.6 Single-owner credits bullet — the opening ownership sentences, and the repeated single-owner sentence | statement → reference; one repeated sentence dropped | §0, Concept row: `PSQCredits` | §2.6 Single-owner credits bullet |
| §3.1 `ic_squash` row — the `vstart` sentences | statement → reference | §0, Concept row: `vstart` | §3.1 `ic_squash` row |
| §6.2 Scalar store, step 6 — the no-alias tail | statement → reference | §0 I19 | §6.2 step 6 |
| VLEN tiers table, `VSQSize` row — the live-window sentences | statement → reference | §0 I19 | VLEN tiers table, `VSQSize` row |
| §3.2 RAR lifetime paragraph — the lifetime-protection sentences | statement → reference (the squash-clear and fan-out sentences stay) | §0 I19 | §3.2 RAR lifetime paragraph |
| §6.2 Scalar store, step 5 — the K definition sentences and the `storesInFlight` gloss | statement → reference | §2.3, `DcacheWritePorts` row | §6.2 step 5 |
| §3.4 opening paragraph — the duplicated L1-probe sentence | two statements → one statement with reference | §5.3 | §3.4 opening paragraph |
| §2.1 `uopNum` row — the `VStdEntries` sizing sentences | statement → reference | §2.1, `uopNum_max` row | §2.1 `uopNum` row |

## Parent — `LSQv2_LSQParentCL_SubBlock_Spec.md`

| Source unit | Change | Home (twin) | Reference site (twin) |
|---|---|---|---|
| §3.4 publication row: `psq_resv_ptr` — the advance-site sentences | statement → reference (the row's existing citation to §3.1 #2 and §3.6 rules 0/2 is the reference; the retreat, search-window, and re-base sentences stay) | §3.1 #2; §3.6 rule 2 | §3.4 `psq_resv_ptr` row |
| §3.6 Rule 0 — the closing `psq_resv_ptr` advance sentences | statement → reference | §3.1 #2 | §3.6 rule 0 |
| §3.6 Rule 3 — the stall-condition sentence | statement → reference (the park-vs-stall sentences stay) | §3.1 #2 | §3.6 rule 3 |

## §0 adjudication (2026-12-05)

§0 bullets compressed only where a sentence is fully homed in the body;
the bullet keeps its head and a one-line gist, and the homed sentences
become a pointer. Sentences not fully homed stand verbatim. Disposition
of every unit below stays CARRIED; only the twin rendering changed.

| Source unit | Change | Home (twin) | Reference site (twin) |
|---|---|---|---|
| §0 I17 — the `sta_done`-vacuity paragraph (universe list, vacuous truth, hold/leave) | statement → reference | §0, Concept rows: `sta_done`; VSQ-id frontiers | §0 I17 |
| §0 I17 — the placeholder-exclusion sentences (not a candidate, `sta_done` stays 0, ROB-head wedge, "(with store bytes)" exclusion, `barrier_processed` gate) | statement → reference | §0, Concept row: `retire_ready` | §0 I17 |
| §0 I4 — the retire-conjunct restatement (two sentences) | statement → reference | §6.2 step 4 | §0 I4 |
| §0 I12 — the per-cflow structure, generation allocation, completion free, and independent-throughput-parameter sentences | statement → reference | §2.2, `LRQSize` row | §0 I12 |
| §0 I12 — the LRQ-full generation-stall sentence | statement → reference | §2.2, `LRQSize` row | §0 I12 |
| §0 I14 — the two-arm restatement and the RAW nuke inclusive-squash sentence | statement → reference | §3.2 | §0 I14 |
| Parent §0 placeholder bullet — the four anchor sentences (the rl-store sentence is homed at the same place) | statement → reference (gist + pointer form) | Parent §3.1 #1b | Parent §0 |

Kept verbatim (not fully homed, or outside the flag's named scope):
I17's zero-participation sentences (the settled `psLsElem > 0` reading
stands nowhere else in Block; the `set_executed` retire timing and the
never-settled-out claim are homed at PSQ §3.8, another file); I17's
`reqNum`-skew sentence (no home in Block); I4's vacuity paragraph and
tail sentences (the flag named the conjunct restatement only; the
paragraph carries I4's retire-walk framing); I12's replay sentence (not
in the §2.2 `LRQSize` row), its RAR-registration sentence (homed at
§2.2's RAR row, not the named row), and its free-list-exhaustion
sentence (the "never a mid-pipeline hold" half is not in the row);
I14's Q-setup sentences (the Q naming is I14's own).

# De-dup corrections — LRQ + PSQ (2026-12-05, corrected Q3 pass)

Twin-only wording changes. Each entry names a source unit whose twin
rendering changed from a second statement to a reference. The home
statement stands unchanged in the twin section named. Dispositions of
the units themselves are unchanged (all remain CARRIED at their homes).

## LoadQueueReplay (LRQ) — `LSQv2_LoadQueueReplay_SubBlock_Spec.md`

| Source unit | Home (twin) | Reference site (twin) | Change |
|---|---|---|---|
| §1.1 row `generation_alloc` (no RAR registration at birth) | §2 (no-RAR-association row), §3.1 | §1.1 row `generation_alloc` | "No RAR registration exists at birth. No RAR handle is written at birth." → "No RAR registration or handle exists at birth (§2, §3.1)." |
| §1.2 row `visibility` frontier (the nuke account) | §3.2a | §1.2 row `visibility` frontier | The five nuke sentences (squash + refetch, fresh instance, fresh entry, no stored-address replay, entry freed at completion) → "A completed-ahead load is repaired by the RAW nuke (§3.2a)." |
| §1.2 row `rob_head` (the commit gate's two terms) | §3.3 (commit gate) | §1.2 row `rob_head` | "A candidate only under two terms. The entry is marked committed. The drain frontier has passed its `sq_snap`." → "A candidate only under §3.3's commit-gate terms." |
| §1.2 row `free_count` (the accepted prefix) | §3.8 (partial accept) | §1.2 row `free_count` | "The accepted prefix is the longest prefix of the cycle's request list that this count covers." → "The accepted prefix is §3.8's partial-accept rule." |
| §2 row `echo_pending` (free-rule gloss) | §3.5 (free rule) | §2 row `echo_pending` | "A marked entry is not freed while the bit is set." deleted; the preceding sentence already carries the §3.5 reference. |
| §2 row `tlb_echo_pending` (free-rule gloss) | §3.5 (free rule) | §2 row `tlb_echo_pending` | Same deletion as the `echo_pending` row. |
| §2 row `committed` (the diversion-enabled retire) | §3.3 (commit gate) | §2 row `committed` | The four retire sentences (retire-ready report at the s1 diversion, no completion wait, report precedes and enables) → "For a gated entry, the retire is the diversion-enabled retire (§3.3)." |
| §2 row `stale` (the clear condition) | §3.6 (the fresh-result clear) | §2 row `stale` | "The clearing result's request was issued after the latest mark. That request was never condemned." → the narrow-clear heading carries (§3.6); the condemned-drop clause stays as the `req_condemned` row pointer. |
| §2 row `req_condemned` (drop mechanics; every mark condemns) | §3.6 (condemnation) | §2 row `req_condemned` | The five drop-mechanics sentences → "The condemned answer drops on landing (§3.6)." The four every-mark sentences → "Every mark condemns (§3.6)." Field definition and the one-bit-exact block stay. |
| §3.1 birth paragraph (partial accept) | §3.8 (partial accept) | §3.1 birth paragraph | Longest-prefix, fills-to-full, refusal/re-presentation, and serialized-decision sentences removed under the §3.8 pointer in the lead sentence. §3.1 keeps set composition, pacing, the width, and the split-accept case (not stated at §3.8). |
| §3.1 fate paragraph (kill compensation) | §3.7 | §3.1 fate paragraph | "The notification names every killed entry. This structure fires no compensation itself." and the settle-at-most-once / no-compensation-call sentences removed; lead and delivery sentences carry (§3.7). The pass-class sentences stay (§3.1-local). |
| §3.1 kind 2 (`tlb_hint_id` value) | §2 row `tlb_hint_id` | §3.1 kind 2 | "Its value is `lrq_idx`, the entry's own id. The rewrite therefore writes the handle that the pass already holds." deleted; the writer statement already carries (§2). |
| §3.1 kind 2 (re-issue departure) | §1.3 row `reissue_out` | §3.1 kind 2 | "The re-issue never re-reads the operand group." deleted; departure sentence carries (§1.3). |
| §3.4 item 2 (Nuke) | §3.2a, §3.5 (the nuke case) | §3.4 item 2 | The item (number kept) is now a reference: squash-and-refetch, not a completion of a resident entry; the victim's entry was already freed at its completion (§3.2a, §3.5). Anchor redirect, fresh entry, operand re-read, and no-stored-address content stands at the homes. |
| §3.5 replay-free kill paragraph (unconditional notification) | §3.7 | §3.5 replay-free kill paragraph | "The notification is unconditional." deleted; the settle-check sentence carries (§3.7). |
| §3.9 pending-latch paragraph | §2 row `breaker_pending`, §3.5 (clear rule) | §3.9 pending-latch paragraph | "The gate covers both victim classes and every thread." and "One jam therefore produces exactly one firing." removed; the gated-off sentence carries (§2). The only-squash sentence stays (§3.9-local). |

## PSQ — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`

| Source unit | Home (twin) | Reference site (twin) | Change |
|---|---|---|---|
| §1.1 row `reserve_credits` (pointer advance) | §2 (reservation pointers) | §1.1 row `reserve_credits` | Producers, head-first order, and monotonicity sentences → the advance sentence carries (§2). The call-ordering sentences (pairs in program order; dispatch-first, promotion-second) stay (§1.1-local). |
| §1.1 W19 listener row (zero-participation release) | §3.0 (the zero-participation release) | §1.1 W19 listener row | The release arithmetic, the two latch writes, the `nsLsElem_resv` source, the neither-`sta_done`-nor-`link_head` clause, and the coalesce-edge sentence → "performs the zero-participation release (§3.0)". The transport account and the `set_can_wb` disambiguation stay. |
| §1.1 row `set_can_wb` (trap grant, head grant) | §3.4 (the three fire sources) | §1.1 row `set_can_wb` | The two grants' full sentences → "The call also fires from the trap-step fault-edge grant and from the head grant (§3.4, VSQ §3.2 #1b)." |
| §1.1 row `replay_search` (selection) | §3.1 (PSQ-full and the replay search) | §1.1 row `replay_search` | Youngest-in-window selection, window form, ring-test mask, window assert, and no-sentinel/self-replay sentences → "Selection is a single-cycle combinational selection (§3.1)." The do-not-care victim-field sentence stays (§1.1-local response encoding). |
| §1.1 row `mark_stale` (retired exception) | §3.9 (the mark) | §1.1 row `mark_stale` | The exception's two arms and the drains-under-the-old-mapping sentence → "A retired entry is excepted (§3.9)." |
| §2 reservation pointers (`psq_cmt_ptr`) | §3.8 (the commit pointer) | §2 reservation pointers paragraph | Fold definition, oldest-non-resident naming, all-resident frontier, and recomputed-never-stored sentences → "`psq_cmt_ptr[tid]` is the per-owner commit pointer, §3.8's full-residency fold." |
| §3.0 pointer paragraph | §2 (reservation pointers), §3.1 (retreat) | §3.0 pointer paragraph | Advance producers, retreat trigger, window-cancel, and monotonicity sentences → "The pointer's advance and retreat discipline is §2's statement (§1.1, §3.1)." The squash re-base sentences stay (stated only here). |
| §3.4 the two facts | §1.2 (frontier facts row) | §3.4 the two facts paragraph | Both facts' defining formulas and the outcome-arrival sentence → the paragraph reads the §1.2 facts and keeps the drain-flip consequence and the vacuous-arm boundary block (stated only here). |

## §0 adjudication (2026-12-05)

Rule applied: a §0 bullet is compressed only where its sentences are
fully homed in the body. The bullet keeps its head and a one-line gist;
homed sentences become a pointer to the home. Any sentence whose
content is not in the body stays verbatim. Each home was verified
first-hand against the twin body before compression.

### LRQ §0 — all three flagged bullets fully homed, all compressed

| Bullet | Home (verified) | Result |
|---|---|---|
| One entry for each cflow, born at generation | §3.1 (birth at the source; s3 fate edge never allocates, kind 1 frees, kind 2 reuses) | Head + gist + (§3.1). All five sentences homed. |
| No load-completion gate stands on `visibility` | §3.2a lead account (store-side hold (i); RAW registration/release key (ii); nuke = squash + refetch, never a stored-address replay) | Head + gist + (§3.2a). All four sentences homed. |
| The commit gate is a selection predicate | §3.3 commit gate ("A gated entry that is not yet a candidate simply waits in the entry. No queue, no park structure, and no pass in flight exist for that wait.") | Head + the §3.3 wait statement as gist + (§3.3). All three sentences homed. |

### PSQ §0 — compressed per sentence; unhomed sentences kept verbatim

| Bullet | Homed → pointer | Kept verbatim (not fully homed) |
|---|---|---|
| Free list and credits | Reserve/STA-release/global-counter/first-come/same-pool/`PSQCredits = PSQSize + ORBSize`/`ORBSize`-parameter-only content → gist + (§3.0, §2) | "Both free lists are single global instances." (no body statement) / "`PSQCredits ≥ MaxFlowNum` (Block §2.6)." (bound not stated in the body) / "No instruction-level PSQ constraint exists, credit metering and the NSQ replace it." (no body statement) |
| Post-commit drain | The `canWB` setters enumeration → "The `canWB` setters are the three fire sources of §3.4." | Sentence 1 (non-speculative at the ROB head — the body states the canWB drain gate at §3.4/§3.5, not this formulation) / both grant-population sentences (§3.4 states the grants with less population detail: "the uops below a faulting uop", "finished uops below a blocked head uop") / "their bytes land without the instruction committing" / "their freed entries serve the blocked uop" / the `squash ∩ canWB = ∅` sentence (the body carries the substance only across §3.4 squash safety and §3.7's never-in-range statement, never as this claim) |
| Retire gate facts | All sentences → gist + (§1.2, §3.4). §1.2 carries the two facts, the `sta_done` conjunct, the vacuous-truth argument, and the `retire_ready` publication; the retire conjuncts stand at §1.1/§3.4. | None. |
| Forwarding and RAW key | Key, coverage, youngest-single-match, uncovered → gist + (§3.3) (§3.3 rule 1 and rule 2 arms (b)/(d)) | "RAW checks work at line granularity, with one payload slot per cflow." (no body statement; the one-payload-slot-each statement stands only in the §0 Single address bullet) |
| Marks | One-state, entry-driven re-translation, frontier hold (§3.8: a stale or Nacked entry does hold its frontier), `tlb_hint`-alone matching, slot-flag freshness, addressed CBOs as real entries → gist + (§3.9, §2, §3.8) | "No era stamp rides a translate response." (the body states no stamp on the re-issue request, §1.3 — not on the response) / "A FENCE and a CBO are never the same VSQ entry." (no body statement) |
| STD routing | Routing by the entry's own element set only (§3.2), the `dataValid` definition (§2 row), the element-set tenancy window and buffer-becomes-data (§2 `data` row) → gist + (§3.2, §2) | "STD is uop-granular (StoreUnit §3.5)." (cross-file statement, not homed in this file's body) / "The map builder is the StoreUnit STA." (no body statement) / "A park-reused entry keeps its parked bytes and takes no element-set write." (§2's tenancy rule states the element set overwrites the parked data at a `write_addr` allocation, with the STD path reading the parked data before the allocation — the bullet's in-place-consumption form is not stated in the body) |

# De-dup pass (corrected Q3) — LoadUnit, StoreUnit, VSQ — 2026-12-05

Each entry: a source unit whose twin rendering changed from a full
statement to a reference. Home = the twin section that keeps the full
statement. Reference site = the twin location converted.

## LoadUnit — `LSQv2_LoadUnit_SubBlock_Spec.md`

- §3.4 intro, probe/PA-read port separation — home §3.3 #3 → reference
  at §3.4 intro ("share no port (§3.3 #3)").
- §3.7, LRQ partial accept + per-uop ordering gate on generation —
  home §3.1a #3 → reference at §3.7.
- §3.5, RAW nuke = fresh dynamic instance (fresh LRQ entry, operand
  re-read) — home §3.4 row 6 → reference at §3.5 (park-specific
  sentences kept: no re-entry into `hold.park`, no stored-address use).
- §3.5 "Row-6b park" bullet, nuke triggers and anchor payload — home
  §3.4 row 6 → reference at the bullet.
- §3.4 Row-6 note, 9th cause `C_DM` for the NC non-accept — home §3.5
  → reference at the Row-6 note.
- §3.3 #2, latched fault issues no query bundle — home §3.2 #3 →
  reference at §3.3 #2.
- §3.3 #3, latched fault issues no PA read / skips s2 — home §3.2 #3 →
  reference at §3.3 #3.
- §3.3 #3, IO/device s1 diversion mechanics (commit-gated pending
  entry, no s2 read, fire once after commit, retire-ready report) —
  home §3.2 #6 → reference at §3.3 #3 (device paragraph; the re-entry
  and s2-issue sentences kept).
- §3.3 #3, NC LR diversion (same edge, commit gate, retire-ready
  report) — home §3.2 #6 → reference at §3.3 #3 (discriminator,
  PA-channel, and no-ordering-gate sentences kept).
- §3.2 #4, identity hold (slot held until the answering
  `translate_result` lands matched-and-dropped; kill does not free) —
  home §3.1 #2 → reference at §3.2 #4.
- §3.1 #6, in-line misaligned class (one cflow, bank map, no second
  translate, no splice) — home §3.1 #1(b) → reference at §3.1 #6
  (line-crossing and second-page pointers kept).
- §3.6 #1, in-line misalignment case (bank pattern, one translate, one
  beat) — home §3.1 #1(b) → reference at §3.6 #1 (no-splice sentences
  kept, citing §3.1 #6).
- §3.6 #3, head's s3 masked partial write and `head_done` set — home
  §3.4 row 5c / §3.6 #4 → reference at §3.6 #3 (the two head-park cases
  kept).

## StoreUnit — `LSQv2_StoreUnit_SubBlock_Spec.md`

- §3.1 #1, scalar `nsLsElem = 2` is a literal, not a port field or a
  derivation — home §0 → reference at §3.1 #1.
- §3.1a, credit release fires once (first call batched / marked call
  streaming; `psLsElem` availability) — home §3.2 #1a → reference at
  §3.1a (`nsLsElem` rides every call kept).
- §3.2 closing bullet, once per (`cflow`, `generation`) — home §3.2
  #1b → reference at the closing bullet.
- §3.2 closing bullet, fire-site attribution (`W4` / `W4b` / `W4a`) —
  home §1.2's post-table note → reference at the closing bullet.
- §3.5 #2, element→cflow map decomposition (per entry, written by
  `write_addr`, no uop-level map, no link-head indirection) — home
  §3.1a ownership block → reference at §3.5 #2 (the loop's read of the
  routed entry's own set kept).
- §3.3 #6, zero-participation completion edge releases the full
  `nsLsElem` reservation — home §3.1a → sentences removed at §3.3 #6;
  the completion-edge reference to §3.1a stands there.
- §3.3 #1, second `write_data` is a hard contract violation (PSQ §3.2
  assert) — home §3.3 #5 → reference at §3.3 #1.
- §3.9, `tlb_txn` slot freed only at response matched-and-dropped —
  home §3.1 #3 → reference at §3.9.
- §2 mutation discipline, `set_reservation` guard (invalid or
  older-or-equal) — home §3.4 #1 → reference at §2.
- §3.1 #2b, cross-line tag form (two ordinary tags, same `idx`, same
  `is_frag1 = 0`, distinguished by nothing in the tag, response
  attributed by `tlb_hint`, own line `vaddr`) — home §3.6 #2 →
  reference at §3.1 #2b (class facts and the no-UnalignQueue sentence
  kept).

## VSQ — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

- §3.1 #2, `sq_snap` sampling (pre-own-reserve sample at the dispatch
  position; AMO SQ half lands at `vsq_id ≥ sq_snap`) — home §3.3a →
  reference at §3.1 #2 (proof pointer and this structure's role kept).
- §3.3 step 3, cancel credit return's three branches (not-yet-STA'd
  full `nsLsElem`; STA'd +1 per entry; partially-allocated residual) —
  home §1.2 `redirect_clean` row → reference at §3.3 step 3 (payment
  landing and min-rule re-base kept).
- §3.6 #4, placeholder free condition and trigger (b) (free completes
  in the retire cycle; `uop_drained` never fires; wedge without (b)) —
  home §3.2 #1a(b) → reference at §3.6 #4 (accounting-distinctness
  sentences kept).
- §3.5, `vstart` arithmetic, `+ elem` drop, `elem` derivation and
  ownership — home §3.2 #3 → reference at §3.5 (the `fault`-leg identity
  sentence kept).
- §3.4, `age_matrix` export key and liveness-gate application — home
  §1.3 `age_matrix` row (gate: §3.3b, stated at §3.4's own intro) →
  reference at §3.4's bullet.
- §1.2 `uop_drained` row, FREE/DEALLOC three-conjunct condition —
  home §3.2 #1a → reference at the §1.2 row.
- §3.3 step 2, marked entry's asynchronous physical free (clears
  `allocated`, returns `vsq_free`, passes `state_dealloc_ptr`) — home
  §3.2 #1a landing (c) → reference at §3.3 step 2.
- §2 intro, `state_dealloc_ptr` gloss (drained ∧ freed ∧ all resps
  arrived event) — home §3.2 #1a → reference at §2.

## §0 adjudication

Rule applied: a §0 bullet is compressed only where its sentences are
fully homed in the body — the bullet keeps its head and a one-line
gist, homed sentences become a pointer, and any sentence not fully
homed stays verbatim.

### LoadUnit — `LSQv2_LoadUnit_SubBlock_Spec.md`

- §0 "The VIPT probe" — probe-skip absence, zero-`VAProbeReq`
  absence, firing regardless of `isCacheable`, VA-indexed / never
  reaches the bus, NC never early-completes — home §3.2 #2 (NC
  early-completion also §3.8) → pointer at the bullet. Kept verbatim:
  the DTLBProbeCL ownership sentence and the "exactly one live slice:
  the `l1_hit` consumer" sentence — the ownership scoping and the
  exclusivity claim are not stated in the body.
- §0 "No Uncache queue" — probe-fires sentence → §3.2 #2 pointer;
  IO/device LRQ wait, commit condition, drain-frontier condition,
  plain-NC non-diversion → §3.2 #6 pointer; NC one-cflow form →
  §3.1 #1(c) pointer. Kept verbatim: normal-pipeline thesis, replay
  through the LRQ on ordinary causes, no bus side-effect modelling,
  and the `C_SO`/`C_ST` / AMO / monitor-path sentences (no verified
  body home in this file).
- §0 "The completion and wakeup signals" — pop fire, blind
  just-in-time fire, one compensating real, scalar record dedupe,
  vector per-uop dedupe, no LRQ early-fired bit — home §3.8 →
  pointer at the bullet; the ownership sentence kept as the gist.
- §0 "One LRQ entry for each cflow, allocated at generation" —
  generation-time allocation, s3 `enqueue` as re-enqueue only,
  LRQ-full source refusal, partial accept, longest prefix,
  re-presentation, per-uop generation gate — home §3.1a #3 →
  pointer at the bullet. Kept verbatim: no load-side NSQ, no
  load-side ORB, the narrow VLQ hold and its two hold classes, and
  the faulting-access-is-a-completion sentences (no body home in
  §3.1a #3).

### StoreUnit — `LSQv2_StoreUnit_SubBlock_Spec.md`

- §0 "Allocation and release" — the scalar release arithmetic
  (`2 − psLsElem`; `2 − 1 = 1` aligned; `2 − 2 = 0` line-crossing;
  remainder through the entry's drain free) — home §3.2 #1a →
  pointer at the bullet. Kept verbatim: everything else, including
  the static `nsLsElem = 2` literal fact and its Block §0 I15
  rationale — §0 is that fact's home (the §3.1 #1 merge rests on
  it), and the vector runtime-`nsLsElem` contrast.

### VSQ — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

- §0 "R1 amended" — four-conjunct gate, commit-event fire,
  faulting-store no-fire, `retire_ready` fold, pointer-and-`executed`
  read, always-advance drain, placeholder carve-out, `has_exception`
  carve-out — home §3.2 #1b → pointer at the bullet (head unchanged).
  Kept verbatim: the check-complete disjunct ("reached its outcome
  or is vacuous" — the phrase is not restated at §3.2 #1b, which
  cites PSQ §3.8 for the fact) and the cannot-fit replay-search
  sentence (cross-pointers to PSQ §3.5 / §3.1 and Block I18 not
  carried at #1b). The trap-step grant sentence already stood as a
  pointer (§3.2 #3) and stands. Note: the bullet's placeholder
  sentence said the added conjuncts are "vacuously true" for a
  placeholder; §3.2 #1b states the exclusion framing instead (not a
  candidate, not "vacuously true") — the compression defers to the
  body's form.
- §0 "R4" — retire effects, FREE/DEALLOC condition, `uop_drained`
  delivery, triggers (a)/(b), landing (c), non-overload rule,
  FREE-follows-RETIRE — homes §3.2 #1a and #1b → pointer at the
  bullet (head unchanged). Kept verbatim: the gist sentence, the
  no-alias allocated-span sentence, the ring-distance + liveness
  gate sentence (§3.3b), and the closing §2/§3.2 pointer sentence.
- §0 "I1 (store half)" — credit-at-promotion rule and the
  decrement-at-whichever-edge-fires rule — home §3.1 #1 (with
  §3.1 #2's `reserve_credits` decrement) → pointer at the bullet.
  Kept verbatim: all other sentences (admission-conjunction pointer
  already stood; the STA allocation/release, placeholder, scalar
  `nsLsElem = 2`, and aligned/line-crossing release sentences have
  no home in §3.1 #1).

# De-dup corrections — MergeBuffer / VectorLSQ / RAW / RAR (2026-12-05)

Corrected Q3 (file-level 1:1; a statement stands once at its mechanism
home, restatements become references). Each entry names a source unit
whose twin rendering changed from a second statement to a reference.
Disposition of every unit remains CARRIED; the statement stands once,
at the home named. No source unit changed disposition.

## MergeBuffer — `LSQv2_MergeBuffer_SubBlock_Spec.md`

- §1.0 `vrf_partial_write` row — DE-DUP: the sole-writer clause is now a
  reference to §3.1 #2 (the write path's home).
- §1.1 `alloc_slot` row (the `uop_idx` role) — home confirmed at §1.1;
  the §2 `valid` row's restatement of it is now a reference to §1.1.
- §1.1 `squash` row — DE-DUP: the no-pair-set / no-`uop_idx`-emitted
  sentences removed; the membership statement stands at §3.3.
- §1.1 `vec_exec_context` row — DE-DUP: the `has_mask` absence (home §2
  `mask` row), the `e_first` candidate formula (home §2 fault-record
  row), and the no-other-chunk-bits sentence (home §2 `mask` row) are
  now references or removed; the row keeps the caller contract.
- §1.2 `create_vec_load` row — DE-DUP: the early-pair settlement
  summary is now a reference to §3.3. The row remains the home for
  "the completion signal, not the data path".
- §2 `valid` row — DE-DUP: the pair-set/boundary sentences removed
  (home §3.3); the `uop_idx` role is now a reference to §1.1.
- §2 shape-fields row (`entry_id`) — DE-DUP: the lifetime-invariant
  restatement removed; the row keeps its pointer sentence, the
  invariant stands at §3.1 #1.
- §2 `seqnum` row — DE-DUP: the inertness restatement is now a
  reference to §1.1.
- §2 `fs_idx` row — DE-DUP: the direct-indexed / no-keyed-match
  sentences removed; the access form stands at the §2 fault-record row.
- §2 fault-record row (lifetime) — DE-DUP: the W46 fire enumeration and
  the exactly-once sentence are now a reference to §1.1
  `fault_state_free`.
- §2 `dst_initialised` row — DE-DUP: the arrival flag rule is now a
  pointing clause to §3.1 #2; the sole-writer sentence removed
  (home §3.1 #2).
- §2 `elem_valid` row — DE-DUP: the flag-rule sentences removed; the
  row's §3.1 #2 pointer governs.
- §2 `state_vrf_write_q` row — DE-DUP: the offer/grant restatements
  compressed to the staged-set sentence with a §1.2 reference.
- §2 Participation paragraph — DE-DUP: the `vm = 1` sentence is now a
  reference to §1.1 and the §2 `mask` row.
- §3.2 #1 — DE-DUP: the participating-set formula is now a reference
  to the §2 participation set; the per-position policy mapping is now
  a reference to §3.1 #2.
- §3.2 #2 — DE-DUP: the sole-writer sentence and the `sext` sentence
  removed (home §3.1 #2); the not-the-data-path sentence removed
  (home §1.2).
- §3.2 #3 — DE-DUP: the zero-participation offer-bound restatement is
  now a reference to §3.2 #1; the closing signal and sole-writer
  sentences removed (homes §1.2, §3.1 #2).
- §3.4 #2 — DE-DUP: the `e_first` definition restatement is now a
  reference to §2.
- §3.4 #5 — DE-DUP: the filter-key justification sentences removed;
  the argument stands at §3.1 #1.
- §4 `completion record → fire` row — DE-DUP: the signal-only clause
  removed (home §1.2).
- §5 `sext` bullet — DE-DUP: the narrowing-legality sentences are now
  covered by the §2 key-spanning reference.
- §5 whole-chunk bullet — DE-DUP: the min-rule restatement removed;
  the §3.4 #1 pointer stands alone.

## VectorLSQ — `LSQv2_VectorLSQ_SubBlock_Spec.md`

- §1.1 `execute_vec_store` row — DE-DUP: the map-housing sentences are
  now a §3.3 #2 reference on the STA sentence.
- §1.3 — DE-DUP: the element-to-cflow map paragraph is now a reference
  to §3.3 #2.
- §3.2 #1 — DE-DUP: the `vec_exec_context` non-firing restatement is
  now a reference to §1.2 (the not-produced row).
- §3.2 #4 — DE-DUP: the load free-edge sentence removed (the free
  condition stands at §2); the zero-participation partner case is now
  a reference to §2 with its free-edge point kept.
- §3.3 #3 — DE-DUP: the map sentence removed (home §3.3 #2); the
  notification-surface restatement is now a reference to §1.3.
- §3.6 — DE-DUP: the free-edge restatement compressed to references to
  §3.2 #4 and §3.3 #3; the zero-participation tail is now a reference
  to §2.
- §4 `accept_vec_uop` row — DE-DUP: the record-ownership sentence
  removed.
- §4 `execute_vec_load` row — DE-DUP: the restated premises compressed
  to references to §1.1, §2, §3.1 #3.
- §4 `squash` row — DE-DUP: the range-test restatement removed; the
  §3.5 #1 pointer stands alone.
- §4.1 #1 — DE-DUP: the rule is now a reference to §3.1 #4 and §2
  (number kept).
- §4.1 #2 — DE-DUP: the completion restatement compressed to a §3.6
  reference.
- §4.1 #5 — DE-DUP: the `EEW = 64` sentences and the `vl1re8.v` form
  sentences are now references to §2.

## RAW — `LSQv2_LoadQueueRAW_SubBlock_Spec.md`

- §1.1 `register` row — DE-DUP: the registration/release test sentences
  are now a reference to §1.4 (`visibility_frontier` row).
- §1.1 `store_addr_writeback` row — DE-DUP: the age-operand and re-key
  restatement is now references to §3.3 P0 and §3.4.
- §1.3 `nuke_out` row — DE-DUP: the store-operand justification is now
  the §3.4 reference alone.
- §2 `nuke_pipe` row — DE-DUP: the `P0Slots` census restatement
  compressed; the census stands at §3.3.
- §3.1 #1 — DE-DUP: the intra-uop guard paragraph is now a reference
  to §3.3 P1 with the registration-local point (no candidate at
  registration) kept.
- §3.2 #1 — DE-DUP: the addr-ready restatement is now a reference to
  §3.1 #1.
- §3.3 P1 — DE-DUP: the `byte_present` footprint definition is now a
  reference to §1.1; the in-flight consequence is kept.
- §3.3 #4 — DE-DUP: the settle-pulse semantics are now a reference to
  §1.3; the detection-suppression cluster is now a reference to §1.1.
- §3.3 #5 — DE-DUP: the deferred-register frees enumeration removed;
  the lifecycle stands at the §2 `deferred` row.

## RAR — `LSQv2_LoadQueueRAR_SubBlock_Spec.md`

- §1.1 `alloc_and_query` row — DE-DUP: the query-width cluster
  compressed to references to §3.4.
- §1.2 — DE-DUP: the `include_anchor` sibling sentence is now a
  reference to §3.4.
- §1.4 — DE-DUP: the boundary-reconstruction sentences are now a
  reference to §1.2.
- §2 mutation discipline — DE-DUP: the NC `released` sentence removed
  (home §2 `is_nc_or_device` row).
- §3.2 — DE-DUP: the NC `released` sentence removed (homes §2, §3.1 #2).
- §3.3 #1 — DE-DUP: the association cluster is now a reference to §2;
  the never-learns-of-an-LRQ-free consequence is kept.
- §3.4 — DE-DUP: the safe-distance gloss sentence removed (home §2
  `lq_idx` row).
- §3.4 slot-validity bullet — DE-DUP: the response-timing restatement
  is now a reference to §1.2.
- §3.4 admission-wait paragraph — DE-DUP: the scan-timing restatement
  compressed to the per-cycle-bound reference.
- §5 misaligned bullet — DE-DUP: the bullet is now a reference to
  §3.1 #1 (lead kept).

## §0 adjudication (2026-12-05)

Rule applied: a §0 sentence was compressed only where its content is
fully homed in the body; the bullet head, a one-line gist, and a pointer
to the home remain. Sentences not fully homed stay verbatim. Intro
paragraphs: only pointer-less full repeats compressed.

### MergeBuffer

- §0 "One `create_vec_load` for each uop" — DE-DUP (one clause only,
  per the flag): "This call is the completion signal, not the data
  path." now carries its home pointer (§1.2, whose row states the
  sentence verbatim). Rest of the bullet unchanged.
- §0 "Slot identity" — DE-DUP: the `entry_id`/`rob_idx` identity facts
  (homes §2, §3.1 #1), the dispatch reservation and `mb_free_count`
  admission facts (homes §1.1, §1.2), and the release rule (homes
  §3.2 #3, §3.3) are now gist + pointers. All facts retained in the
  bullet in short form.
- §0 "The exec context is one context behind one flag" — DE-DUP: the
  participation-window formula sentence compressed to a pointer to
  §2's Participation paragraph, which states the three terms
  normatively; the `vec_exec_context` arrival sentence gained its
  (§1.1, §2) pointer. KEPT VERBATIM: "The context never rides the
  dispatch payload, because a dispatch-time register value is not
  readable." (the rationale clause is not stated in the body) and the
  three unit sentences (`vl`/`vstart` in SEW units, uop range unit,
  byte stride) — not stated in the body in that form.
- §0 "Slot shape and the re-write rule" — DE-DUP: the §3.1 #3 (i)
  detail clause ("`elem_valid` never un-sets, and the beat's keys stay
  inside the uop's element range") compressed to the (i) pointer;
  §3.1 #3 states it in full. Rest of the bullet already pointer-form.
- Intro — DE-DUP: the pointer-less full repeat "The `create_vec_load`
  call is the completion signal, not the data path." deleted (homed at
  §1.2 and retained in the §0 bullet). The §3.1 #1 filter sentence and
  the §3.2 completion-timing sentences in the intro already carry
  pointers — left alone.

### VectorLSQ

- §0 "The per-uop record is the IQ entry" — DE-DUP: the free condition
  in full (both free edges and the latch resolution; homes §2's
  free-condition statement, §3.2 #4, §3.3 #3) and the squash range-test
  formula (home §3.5 #1) compressed to gist + pointers. The
  `set_store_delivery_done` keyed-surface sentences stay (their home
  detail is §1.3/§3.3 #3, cited in place).
- §0 "Operand delivery" — DE-DUP (partial): the replay re-read pair
  (re-translate/re-query from the LRQ entry's stored resolved address;
  the operand group is never re-read) merged into one sentence with
  its home pointer (§3.2 #3). KEPT VERBATIM: the operand-set /
  ReadOperand / never-reads-a-register sentences (not stated in the
  body in full) and the two replayed-store sentences (the store
  recompute and re-delivery facts are not homed in this file's body).
- §0 "The cflow-compute boundary" — DE-DUP: the computation-parts
  enumeration (coalescing, splits, PSQ/LRQ allocation, reverse bank
  map, credit release) and the map housing compressed to one pointer
  sentence (§3.2 #2, §3.3 #2). The boundary's own statements stay.
- Intro — DE-DUP: the reservation-form pair (loads: VLQ entry +
  MergeBuffer slot; stores: VSQ entry + `nsLsElem` PSQ credits) was a
  pointer-less full repeat of §3.1 #2 — deleted, and the router
  sentence now carries the (§3.1 #2) pointer. The `vec_exec_context`
  non-firing pair compressed to one pointer sentence (§1.2).

### RAW

- §0 "The registration and release key is the visibility condition" —
  DE-DUP: both condition sentences gained their home pointers
  (§3.1 #1, §3.2 #1); the two covered-store sentences folded into one
  (§3.1 #1); the addr-ready direction pair compressed to §3.1 #1's own
  form ("releases too early for a replay-freed store"). KEPT VERBATIM:
  "A per-entry VSQ check over all VSQ entries `< sq_snap` is
  equivalent to the published frontier." (not stated in the body) and
  the parent/PSQ publication pointers.
- §0 "The deferred fire is the second fire site" — DE-DUP (partial):
  the once-per-(cflow, generation) / replaces / does-not-duplicate
  triple merged with its home pointers (§1.1, §3.3); the two-site
  enumeration compressed to one sentence (§3.3). KEPT VERBATIM: the
  untrustworthy-address rationale pair (the s1 address is
  untrustworthy; no later fire presents the re-translated address) and
  the `has_exception` vacuous-completeness triple (its home is
  PSQ §3.4, cross-file; not stated in this file's body).
- §0 "The age operand is `vsq_id`, not `rob_idx`" — DE-DUP: the
  derivation restatement (the `write_addr` tuple / PSQ §2 field-table
  absences, the forward-only `vsq_id_of` export, the payload-carriage
  sentences) compressed; homes §3.3 P0 (the standalone age-operand
  statement) and §3.4 (the re-key derivation in full). KEPT VERBATIM:
  the closing equivalence sentence ("VSQ ids are program-order, so the
  compare is equivalent to the `rob_idx` form.") and the no-new-state
  sentence — neither is stated as a standalone fact in the body.
- Intro — NO CHANGE: the visibility-condition sentences are summary
  form and carry the PSQ §3.8 pointer; no pointer-less full repeat of
  §1.4 exists in the intro paragraphs.

### RAR

- §0 E1 bullet — DE-DUP (partial): the two-arm repair restatement
  compressed behind a §3.4 pointer lead (the `include_anchor`-set
  detail dropped into the home). KEPT VERBATIM: the `snoop_inv`
  surface and TB-producer sentences (the bullet's primary content) and
  the `kind`-default / age-sense sentences (not homed in this file's
  body).
- §0 "The age key is `lq_idx`" — DE-DUP: the sibling-`rob_idx`
  derivation sentence merged with its home pointers (§2, §3.4, which
  state the derivation in full). KEPT VERBATIM: the VSQ age-matrix
  sentences (the matrix's consumers and this file's non-ownership are
  not stated in the body).
- §0 "The registration lifetime is RAR's own law" — DE-DUP: the birth
  sentences merged, the association sentences merged behind the §2
  pointer (home: §2's no-`lrq_idx` row), and the outlives-completion
  sentence gained its home pointer (§3.3 #1). The four-arms sentence
  stays (it is the bullet's gist of §3.3).
- §0 "No association field exists" — DE-DUP: the recorded-nowhere
  sentence folded into the follows-in-either-direction sentence behind
  the §2 pointer (home: §2's no-`lrq_idx` row, near-verbatim). KEPT
  VERBATIM: "A writer must not re-introduce a `rar_reg` name on the
  LRQ side." (a writer instruction, not stated in the body).
- §0 "Squash marks" — DE-DUP: the death-sentence / logically-dead /
  asynchronous-free triple merged behind the (§3.3 #2) pointer, and
  the drains-locally sentence dropped into its home (§3.3 #2 states
  the paced drain).

# De-dup pass (corrected Q3) — small files: LQSupport, StoreSetCL, VLQ, TestbenchInjection, DTLBProbeCL

Each entry: a source unit whose twin rendering changed from a statement
to a reference. The home statement stands untouched at the named home.
Disposition remains CARRIED for every unit; only the rendering at the
repeat site changed.

## LQSupport — `LSQv2_LQSupport_SubBlock_Spec.md`

- Shared vocabulary ¶ (ORB) — the sentence "No ORB array exists, and no
  ORB policy home remains" is now a reference at the introduction
  ("The ORB boundary is stated at §1.1a"). Home: §1.1a main paragraph.
- `num_write = 3` paragraph — the three per-kind bound sentences
  (`violation_match` `P0Slots`, `release_violation_match` `LoadPorts`,
  `release_match` 1) are now a reference ("Each kind's bound stands in
  the table"). Home: the §1.2 table's Bound column.
- §3.5 ¶2 free drain — the `size % free_width == 0` invariant sentence
  is now a reference ("stands at §1.1 (the `free` row)"), and the burst
  delay sentence is now a reference ("The burst delay stands at §1.1
  (FL-2)"). Homes: §1.1 table row `free`; §1.1 invariant FL-2.
- §3.5 ¶3 consumer stages — three restatements are now references: the
  generation-union bounds ("The union's bounds stand at §1.1 (the
  pacing pair)"), the `≤ LoadPorts` scalar-instance form ("The
  scalar-instance form stands at §1.1"), and the PSQ `write_addr`
  aggregation trio ("The aggregation and its count bound stand at
  §1.1"). Homes: §1.1 pacing-pair bullet; §1.1 alloc-width bullet.

## StoreSetCL — `LSQv2_StoreSetCL_SubBlock_Spec.md`

- §3.1 item 1 (index) — the mask no-op sentence is now a pointing
  clause ("The mask is a no-op (§2)"). Home: §2 `xor_fold_hash`
  passage.
- §3.3 Delivery paragraph — "One call per store uop, never per cflow"
  and the per-cycle bound (the Block §2.3 census sum, 4 at parity) are
  now one reference ("The call's rate and per-cycle bound stand at
  §1.1 (`mark_store_addr_ready`)"). Home: §1.1 row
  `mark_store_addr_ready`.
- §3.4 #5 (`free_store`, the second removal edge) — the reused-`vsq_id`
  stale-entry chain (id reuse, no-squash commit path, stale entry,
  second live entry) is now a reference ("the reused-`vsq_id`
  stale-entry chain stands at §2 (invariant 2)"). Home: §2 invariant 2
  (storeList uniqueness). §3.4 #5 keeps its own conclusions (the commit
  path / flush path removal edges).

## VLQ — `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`

- Introduction ¶ (`ld_wb_ptr` export) — the pointer's definition ("the
  oldest load uop that has not yet completed") is now a reference
  ("`ld_wb_ptr` (§1.2)"). Home: §1.2 row `ld_wb_ptr`.
- §1.1 row `enq_alloc` — the AMO because-clause (entry held past
  completion, re-issue reuses the held `lq_idx`) is now a reference
  ("(§3.4)"). Home: §3.4 "Replay-free: no VLQ kill" paragraph.
- §1.1 row `cancel_after` — the derivation trio (no `uop_idx` emitted,
  entries carry `rob_idx`/`isvec` only, no pair expansion / parent
  resolution / CAM over `rob_idx`, `boundary_rob_idx` never a lookup
  key) is now one reference ("The range derivation stands at §3.4").
  Home: §3.4 "How the cancel range is derived" paragraph.
- §1.3 latency paragraph — "No fresh index is ever taken, because the
  entry is held past completion" is now a reference ("The held entry is
  the replay-free case of §3.4"). Home: §3.4.
- §2 row `entries[i].amo_hold` — the `release_amo_hold` trigger
  sentence and the squash-frees sentence are now references ("The
  release trigger stands at §3.3." / "The hold's squash behaviour
  stands at §1.1 (`release_amo_hold`)"). Homes: §3.3 AMO-hold
  paragraph; §1.1 row `release_amo_hold`.
- §3.3 free rule's hold paragraph (AMO hold part) — the class-3 pass
  condition restatement is now a reference ("The entry's pass
  condition is class 3's"), and the squash trio (hold does not block
  the fan-out, squashed entry freed in any case, no release necessary)
  is now a reference ("The hold's squash behaviour stands at §1.1
  (`release_amo_hold`)"). Homes: §3.3 three-class walk, class 3;
  §1.1 row `release_amo_hold`.
- §3.4 step 1 row (cancel-MARK) — the echo-hold condition sentence
  ("not freed and not recyclable until every D-Cache response … has
  landed and been matched or dropped") is now a pointing clause
  ("while the hold binds (§3.3)"). Home: §3.3 free rule's hold
  paragraph.
- §3.5 `commit_loads` frees nothing paragraph — the never-completing
  hold's case appositive and the zero-participation mechanism
  restatement (the `create_vec_load` edge, the undisturbed `old_vd`
  under the `vta` policy, the two-homes trigger sentence) are now
  references ("holds its VLQ entry open (§3.2 #2)"; "Its vacuous
  completion stands at §3.2 #2"). Home: §3.2 #2.
- §4.1 step 5 — the freed-entries sentence now carries its home
  pointer ("(§3.3)"). Home: §3.3 "Freed entries return at the next
  edge" bullet.

## TestbenchInjection — `LSQv2_TestbenchInjection_Spec.md`

- §3 scalar table, row Cross-line pair — the pair's form sentences
  (two ordinary cflows under one VSQ entry, one shared `idx`, nothing
  in the tag tells them apart, both `is_frag1 = 0`, each request's own
  line-specific `vaddr`, attribution by `tlb_hint`) are now one
  reference ("The cross-line pair's form stands at §4 #7"). Home:
  §4 #7. The row keeps its stub-side obligations.
- §4 #4 Beat and frontier samplers — the `sq_empty_sample` definition
  sentences (records the `sq_empty` disjunct; without it the disjunct
  is unassertable) are now a reference ("The companion sample is
  `sq_empty_sample` (#10)"). Home: §4 #10.

## DTLBProbeCL — `DTLBProbeCL_SubBlock_Spec.md`

- §1.1 post-table paragraph (no era field) — the two consumer-side
  freshness sentences (the PSQ store-side slot flag; the LRQ
  serialized load-side re-issue) are now a pointing clause on the
  summary sentence ("structural at the consumers (§1.6)"). Home: §1.6
  Removed-epoch bullet.
- §1.1 Probe-groups passage — the `min(DTLBPorts, count)` service
  sentences are now a reference ("The shared DTLB's service rule is
  property 2 of the census below"). Home: §1.1 normative property 2.
- §1.6 `tlb_hint` bullet — the tag-limit restatement ("`tag = [is_sq]
  [is_frag1][idx]` is per-uop plus a single `is_frag1` bit. The tag
  therefore cannot identify one cflow of a multi-cflow uop") and the
  duplicate "The hint is not `tag`" are now one reference ("The tag's
  limit stands at §1.1"). Home: §1.1 `translate_req` row.
- §3.1 miss-arm passage — the tag-limit pair ("A tag cannot identify
  one cflow of a multi-cflow uop. With `tlb_hint_id := tag`, two
  cflows of one vector uop on different pages would be
  indistinguishable") is now a reference ("The tag's limit stands at
  §1.1"). Home: §1.1 `translate_req` row.
- §3.1 step 1 (identity-keyed save) — "Two requests that share a tag
  hold two independent entries" is now a reference ("The identity
  keying stands at §2"). Home: §2 `state_in_flight` row.
- §3.4 step 2 (probe-pair completion by cancel) — the abort sentences
  (L1D frees the probe-track entry and synthesizes the `hit = False`
  abort; §3.3 consumes and discards it; the cancel leg produces the
  abort) are now one reference ("The abort's synthesis and
  consumption stand at §3.3"). Home: §3.3 probe-pair completion
  invariant and attribution paragraphs.
- §5 `DTLBPorts` service-width bullet — the `min(DTLBPorts, count)`
  service sentence, the census pointer sentence, and the upper-bound
  sentence (7 at the current parameter values) are now one reference
  ("The service rule, the bound, and the census stand at §1.1"). Home:
  §1.1 census and normative property 2. The bullet keeps its
  three-way-sharing statement.

## §0 adjudication

The flagged §0 bullets of the five small files, adjudicated sentence by
sentence against the named body homes. A sentence was compressed only
where the home states it in full; every other sentence stands verbatim.
Disposition remains CARRIED for every unit.

### LQSupport

- §0 "Hash match semantics" — the `size % free_width == 0` invariant
  sentence and the four-consumer scope sentence are now one reference
  ("stand at §1.1"). Homes: §1.1 `free` row (the invariant); §1.1's
  opening instantiation sentences (RAR, RAW, LRQ, PSQ).
- §0 "The PSQ consumes the FreeList primitive" — the instance, counter
  identity, initial value, ownership, parent-read, no-flip-flop, and
  slot-id-only sentences are now a reference to §1.1a. KEPT VERBATIM:
  "The counter decrements by `nsLsElem` at admission" and "The counter
  increments at the STA-time release and at drain frees" — §1.1a states
  the counter's granularity and that it moves at admission reserve, but
  states neither rule; no body section of this file states them (§5
  defers credit arithmetic to the PSQ).

### StoreSetCL

- §0 "W-row pins" — the four `free_store` removal-chain sentences are
  now one reference ("stands at §1.1 and §3.4 #5"). Homes: §1.1
  `free_store` row (the parent-routed chain); §3.4 #5 (the chain, the
  second removal edge). The bullet's other W pins stand verbatim (not
  flagged).
- §0 "Vector LFST entries" — the whole bullet is now head, gist, and
  pointers. Homes: §1.1 `alloc_store` row and §3.1 #4 (gate, per-uop
  form, thrash, CSR-off invisibility, RAW-orders consequence); §5 CSR
  row and §5 vector-MDP scope (the bit; instruction-PC query/training).
- §0 "Strict mode" — the set-condition sentence and the
  failing-training clear sentence are now one reference ("stand at
  §3.2 rule 3"). Homes: §3.2 rule 3 (`strict_new` computation, the
  unconditional write); §3.5 set-condition entry. The bullet's other
  sentences stand verbatim (not flagged).
- §0 "Rates and sizes" — the `mark_store_addr_ready` exception
  sentences are now one reference ("its per-cycle bound stands at
  §1.1"). Home: §1.1 `mark_store_addr_ready` row (the census bound, 4
  at parity). The bullet's other sentences stand verbatim (not
  flagged).

### VLQ

- §0 "The AMO load-half exception" — the no-invalidation, `lq_idx`
  retention, held-past-completion, no-completed-corner, and
  no-fresh-entry sentences are now a gist with a §3.4 pointer. Home:
  §3.4 "Replay-free: no VLQ kill" paragraph. KEPT VERBATIM: "No second
  `enq_alloc` call is made for the load half" — §3.4 states the entry
  stays allocated and keeps its original `lq_idx`, but no body section
  states the no-second-`enq_alloc` rule in call terms.
- §0 "The cancel range" — the whole bullet is now head, gist, and a
  §3.4 pointer. Home: §3.4 step 1 and "How the cancel range is
  derived" (range start as `boundary_pos`, `include_inst`, no
  `uop_idx`, no pair expansion / parent resolution / CAM).

### TestbenchInjection

- §0 "The stale re-arm fires at the TLBI mark" — the walk-drain
  aggregation sentences, the `tlbi_sync_comp` feed, and the
  no-epoch-level sentences are now one reference ("stand at §4 #3").
  Homes: §4 #3 "No responder-owned state" and "The stale case"
  paragraphs. KEPT VERBATIM: "The re-arm fires at the `tlbi_inv(tid)`
  landing itself, before the entries are marked" (§4 #3 states the
  re-arm fires on the mark; it does not state the before-the-mark
  timing) and "The re-arm fires on the mark, never on a comparison"
  (§4 #3's no-era-compared statement covers the stale-result
  rejection, not the re-arm trigger).
- §0 "The retire-gate facts are parent-published" — the whole bullet
  is now head, gist, and pointers to §4 #4 and §4 #10. Home: §4 #4
  "The beat and frontier samplers" (the `retire_ready` publication,
  the sampler, the hold assertion, the settled escape).
- §0 "The responder serves cflow beats" — the beat-service gist
  stands; the cross-line sentences are now a pointer sentence (§4 #6,
  §4 #7). Homes: §4 #6 (the beat contract); §4 #7 (two cflows, two
  beats, link-list order). KEPT VERBATIM: "No UnalignQueue exists and
  no second PA exists" (no body statement; `UnalignQueue` occurs in
  this file only in §0), "Each cflow has its own line PA and its own
  `memoryType`" (§4 #7 states the own line PA; it does not state the
  per-cflow `memoryType`), and "The low line comes first, because
  the low side is the link head" (no body statement anywhere in the
  file).
- §0 "A zero-participation load uop completes vacuously" — STANDS
  UNTOUCHED. §3, its only in-file pointer, homes only the emission
  capability (the coverage knobs `vl`, `vstart`, mask pattern) and
  expressly defers the vacuous completion to §0 (the `vstart_resume`
  knob paragraph). The empty-set conditions, the DUT completion edge
  (MergeBuffer §3.2, cross-file), the negative-case assertion, and the
  `create_vec_load` firing have no home in this file's body.
- §0 "A zero-participation store uop completes vacuously" — STANDS
  UNTOUCHED: no body home in this file (its facts are StoreUnit/PSQ
  homes, cross-file).
- §0 "The vector-LFST gate has a real CSR target" — STANDS UNTOUCHED:
  no body home in this file (`VEC_LFST_ENABLE` occurs only in this
  bullet).

### DTLBProbeCL

- §0 "Routing is not identification" — the whole bullet is now head,
  gist, and pointers. Homes: §1.1 `translate_req` row (requester
  supplies the hint; the hint does not ride the tag; `ReqTagW`
  unchanged); §1.6 `tlb_hint` bullet (the per-request match datum; the
  echo); §2 (the tag is requester-supplied routing).
- §0 "The tables key on identity" — the whole bullet is now head,
  gist, and pointers. Homes: §2 state rows (both tables keyed
  `(is_sq, tlb_hint)`; two same-tag requests never overwrite); §1.6
  (the echo).
- §0 "The command class has three values" — the whole bullet is now
  head, gist, and a §1.1 pointer. Home: §1.1 `translate_req` row (the
  three-valued class, the `atom_w` arms, the store-class fault at both
  halves, no `is_load`).
- §0 "`DTLBPorts` is a service width" — the two restated sentences are
  now a pointer. Home: §1.1 (the service rule, property 2's bound, the
  derived census). The bullet's census citation was already a §1.1
  pointer; only the service rule/bound restatement was compressed.
- §0 "No UnalignQueue exists" — STANDS UNTOUCHED: no body home in
  this file (`UnalignQueue` occurs only in this bullet).


## Re-audit fix batch — 2026-12-05 (F1–F16)

A full re-audit (record: audit_2026-12-05-ste100-full-reaudit-DRAFT.md)
verified every de-dup merge in this ledger against its home — zero
losses — and dispositioned every review finding. The fixes below
landed in the twins the same day. No source unit's disposition changes
except the TestbenchInjection §4 #6(i) entry, corrected in place above.

- TestbenchInjection §4 #6(i)/(ii) (F1): the responder payloads are
  the frozen Block §3.1 pair and the `LoadDCacheResp` response; the
  `cflow_hint` intake-and-echo is stated on the load channel, and the
  store side echoes its tag (`idx`, `is_frag1`).
- LRQ §1.1, §3.6 (F5): `tlbi_inv` payload is `(tid)`; the invented
  VA-match sentence is deleted. LRQ §3.3 (F16): the gated classes'
  `memory_type` values are stated by enumeration.
- StoreSetCL §3.1 #2 (F6): the `LoadInsertPorts` per-tid call rate is
  stated at the `check_inst` item.
- MergeBuffer §5 (F7): the whole-chunk bullet states the `VLENB/8`
  slice count. MergeBuffer §1.2 and LoadUnit §1.2 (F14): the
  PhysRegFile reference takes the qualified form.
- Block §2 (F8): the `ReqTagW` row names the DTLB in-flight state
  fields (`state_in_flight`, `state_pending_pa`).
- LoadUnit §3.3, §3.5, §3.6 (F2, F3): the Q36 tags and the
  deleted-form history sentences are restated in fact form.
- VSQ §0, §3.2 (F4, F10): the `preCommitRelease` provenance clause is
  restated in fact form; prose semicolons are split or comma-joined
  (13 lines; the §3.3 heading's semicolon stands as source-mirroring).
- VLQ §3.4 (F9): the recovery table's XS-equivalent column is dropped.
- Parent §1.1 (F13): the source's §1.1 heading is restored over the
  external-ports content. Parent §3.4, §3.6 area (F11, F12): the
  StoreSetCL and L1DCache short names are spelled in registry form.
- TestbenchInjection §6 table, DTLBProbeCL §3.4 (F15): two de-dup
  pointers made precise (§4 #3 for the `tlb_hint` attribution; §1.4
  for the abort's synthesis leg, at the `dcache_va_probe_cancel`
  row). No content moved.

---

# 2nd-Round Gemini Audit Fix Batch — 2026-12-06

Fixes applied one file at a time from `docs/reviews/gemini_ste100_audit_2026-12-05-2nd/`, verified against `block_spec_cl/` and `REQUIREMENTS.md`.

## TestbenchInjection — `LSQv2_TestbenchInjection_Spec.md`

- §4 #6(iii)/(iv) & System-monitor model: restored `bankaddr`-level byte placement, K-beat discipline (`≤ DcacheWritePorts` beats/cycle per VSQ entry), and exact System-monitor semantics (`excl=1` read registers, `excl=1` write checks, `exok:1` pass/fail with data transfer, overflow fail, unsupported-range Normal Okay + async fault record, invalidation on another hart's overlapping write or same-hart intervening store, SC consumption on pass or fail; removed fabricated `snoop_resp` clear).
- §4 #8 Maintenance-action responder: replaced fabricated `maintenance_action_count`, nonexistent non-addressed form, false exclusive-beat claim, and wrong `Block §0 I5` citation with exact `cbo.clean`/`cbo.flush`/`cbo.inval` (record action + line, no memory mutation), `cbo.zero` (real zero-byte write), `cbo_action_count`, and FENCE-vs-CBO never-share-VSQ-entry rule.
- §4 #9 Control plane: restored exact APIs and semantics from source (`tlbi_inv(tid)` driving frozen `tlbi_inv(tid)`, `translate_nack(tag)`, `translate_fault(tag, FaultInfo)`, `respond_after(tag, data, delay_cycles)`, `respond_bytes(tag, round → data)` opt-in per-round script; removed fabricated `ic_tlbi_inv`, delayed-nack inversion, and wrong signatures).
- §4 #10 Samplers: restored missing 6th frontier sampler `resp_frontier_sample` and exact `bc_free_sq_sample` formula `bc_free_sq_entries[tid] = min(VSQ_free[tid], free_credits_global)` (global credits, per-thread `VSQ_free[tid]`).
- §4 #11 Store-buffer absorb completion: restored back-pressure withhold obligation and per-beat absorb recording; removed false drain-free-at-absorption-edge claim.
- §3 & polish: added strided-segment bound to §3 kind-split paragraph, fixed `RAW §1.4` → `RAW §1.1` (and `VectorLSQ §2, §3.4`, `PSQ §3.9`, `Parent §1.2b W31`/`W46`), split 30w sentence at `fault_state_free`, removed remaining `would`/perfect tenses and British spellings (`behaviour*`/`neighbour`), and corrected ledger L3632 filename note.

## StoreSetCL — `LSQv2_StoreSetCL_SubBlock_Spec.md`

- §3.1: restored exact 5-item source structure — miss tuple `(False, 0, False, False, 0)` and SSIT fold-collision rules (#2), `ss_dep` composition and consumer liveness gate (#3), `k=3/4` same-SSID wrap-overwrite rule (#4), and replaced fabricated #5 with same-cycle ordering plus both `LoadInsertPorts` and `StoreInsertPorts` `check_inst` bounds.
- §3.2: rebuilt directly from source — added `kind=breaker` non-training rule and fixed `Parent §3.6 rule 0` → `Parent §3.5`; removed fabricated LFST write on `violation` (restored Rule 4 absent-record guard + closing no-LFST-write rule); replaced fabricated LFST `strict_new` formula with pre-rewrite SSIT slot check (`old_load_slot.valid ∧ old_store_slot.valid ∧ same ssid`); restored store-else-load-else-LRU SSID linking without fabricated LFST eviction or SSIT merge sweeps.
- §3.3: restored zero-participation store uop zero-call rule (removing garbled "untracked stores" rewrite); restored `DependentBroadcastWidth` no-overflow proof in step 2; fixed step 4 replay-free resurrect guard so two valid slots naming other stores are a no-op (never overwriting a live producer) and added U-F30 re-STA `has_exception=True` suppression.
- §3.4: fixed `free_store` (#5) to explicitly run no pointer repair (drain order clears older slot first) and restored two-trigger agnosticism; restored #2 per-cycle work bound `VSQSize / NumEnabledThreads + 2·LFSTEntries`; replaced fabricated #6 with three-edge `clear_lfst_fires` accounting (squash, `free_store`, translation clear).
- §3.5, §4, §5 & ledger: aligned §3.5 set condition to old SSIT slots; restored §4 `| Operation | Latency |` schema and squash-before-`alloc_store` composition with `free_store` explicitly unordered; restored §5 `| Input | Kind | Read | Why |` table, `StoreSetEnable`, and clean `reader_guard` absence statement; stripped all 31 semicolons, all 13 `XS` citations, all `would`/perfect tenses, all walls ≥ 250w, and all >25w sentences; corrected `COVERAGE_LEDGER.md` §3.1–§3.4 in place.

## PSQ — `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`

- §2 & §3.0 `eorn`: restored `eorn` as a single global scalar cap counter (`0 ≤ eorn ≤ IORN`, initialized to `IORN = ORBSize`) beside `free_credits`, replacing fabricated per-key `eorn[(tid, vsq_id)]`.
- §2 state tables & fields: restored Block §0 I20 exact headers (`| Field | Reset | Set / cleared by | Meaning |` and `| Field | Set / cleared by | Meaning |`) and Reset values on all three tables; fixed inverted `data` park-reuse tenancy (`write_addr` writes no element set into a park-reused entry, and vector reuse order routes out parked bytes); fixed `fault_priv` writer to `write_addr` (the slot's `priv`); fixed `sta_done` set edge to allocation-beginning (batched) / marked (streaming) call and removed false zero-participation set claim; fixed `elem_to_cflow` consumer to STD routing.
- §3.1, §3.3, §3.4: fixed cross-line arrival order (low line first, high line second prepending as `link_head`), `psq_resv_ptr` retreat targets (`pre-victim` / `pre-W`) and `(target, old psq_resv_ptr]` window cancel; fixed §3.3 forwarding so the **youngest** match over all three classes decides (allowing a younger supplier ahead of an older CBO) and added `cbo_zero` to arm (b); clarified §3.4 `has_exception` (callee sets `canWB` regardless, while retire-walk commit conjunct withholds `set_can_wb` on a faulting uop).
- §3.5 Drain engine: fixed cursor follow-validation (mismatched recycled `link_next` stops the walk and restarts from `link_head` rather than raising); replaced fabricated drain-time `raw_check_settled` guard with Source's `cflow-resident` withholding of `set_can_wb`; fixed Sbuffer-absorb response timing (cacheable store response arrives at Sbuffer absorb, clearing `outstanding_beats` and advancing `resp_frontier`, while Sbuffer drain writes are fire-and-forget).
- §3.8 Ordering frontiers & `psq_cmt_ptr`: restored full normative definitions for `st_addr_ready` (arrival count, PSQ residency, `¬stale/Nacked`, drained, barrier), `visibility` (RAW check complete + FENCE `resp_frontier`), `data_ready` (drained/freed settled escape and persistence through §3.9 TLBI staleness), `resp_frontier` (VSQ entry bit `resp_pending`), and `psq_cmt_ptr` (full-residency fold holding on pre-STA, stale/Nacked, replay-limbo, and partial runs — never on STD data arrival).
- §4 Intra-pass order & polish: restored the exact 10-step causal order from Source L389 including `set_can_wb` (step 6), `forward_query` (step 8), and the step-(3) `mark_stale` vs. step-(6) `set_can_wb` composition; fixed broken mixed ref `(Block §6.7, §3.9)` → `(§3.9, Block §6.7)` at §1.2; removed `deleted forms` (§3.6), `Behaviour` (§0), all remaining `would`/perfect tenses, and all >25w sentences.

## StoreUnit — `LSQv2_StoreUnit_SubBlock_Spec.md`

- §3.3 #1 Scalar STD accept: restored Park-first (`cflow-resident` check including same-pass STA s1 allocations, `form=park`), cross-line scalar STD accept cap (`≤ 1`/cycle, port-0 priority, port-1 deferral in `std[1]`), 64 B line-boundary byte split, `cbo_zero=True` for `cbo.zero`, and marker write for non-zero CBOs; removed fabricated `form=scresolve`, `form=early`, and nonexistent `§5 error class`.
- §3.4 #2a Cacheable SC resolution write: fixed fabricated `form=resolve_variant` with `byte_lanes`/`data` to exact `write_data(tid, form=resolve, entry_id, sc_outcome=success|failed)` (`byte_lanes`/`data` absent per PSQ §1.1, §3.2).
- §3.4 #4 `rsv` squash clear: fixed direct semantic inversion from unconditional clear to range-tested clear (`rsv.rob_idx` in marked range under `ic_include_squash_inst`, Parent §3.2 order 3c, no `uop_idx` stored on `rsv`).
- §3.5 #2–#4 VStd: replaced fabricated `psq_resv_ptr` + "park's own chain" in #2 with exact `cflow-resident` check and single whole-uop `write_data(tid, form=park, vsq_id, vs_value)` reused at STA; restored all four omitted #3 rules (`set_executed`, `vstd` normal-completion free, zero-participation double-fire guard, `set_store_delivery_done` on Parent §1.2b W19b) and removed fabricated per-cflow park contradiction; fixed direct #4 empty-search inversion (cancels `vstd`, retreats `psq_resv_ptr` to `pre-W`, frees VStd lane, debits `eorn`, and replays into NSQ instead of holding VStd polling).
- §3.9 Kill / redirect discipline: restored `squashed=True` STD drop, `no set_executed` for killed passes, and pass-side matching identity (`uop_id` / `vsq_id`); replaced fabricated `VSQ free_store → PSQ cancel (Parent W4)` and `Parent §3.7` with `VSQ cancel_after → PSQ redirect_clean` (Parent §1.2b W13, Parent §3.2).
- Provenance, xrefs & STE100 polish: stripped both `ADR 0022` citations, fixed `§3.1 #1b` → `§3.1 #2`, bare `§3.9` → `PSQ §3.9`, unbalanced `**`, and unanchored `Parent W*` rows; removed residual `v1`/`retired`/`amended`/`deleted` wording, all semicolons, all `would`/`will`/perfect tenses, all 16 walls ≥ 250w, and all 71 sentences > 25w (18,528w → ~7,500w).

## LRQ — `LSQv2_LoadQueueReplay_SubBlock_Spec.md`

- §1.1 CalleeIfcCL: restored exact 1-call vec-form signatures for `enqueue`, `write_resolved_addr`, `dcache_echo_issued`, `dcache_echo_landed`, and `tlb_echo_issued`; restored `tid`, `cause`, `block_ref` in `generation_alloc`; restored `squash_cancel(tid, lq_snap, include_inst)` (removing fabricated `flush_kind`); replaced fabricated `replay_kill(tid, lrq_idx)` with exact `replay_kill(tid, lq_idx)` (Parent §3.7 W34 AMO load-half free).
- §3.3 Commit gate & Banked selection: removed `memoryPbmtNc` (`b001`) from the diverted side-effecting IO/device class (leaving the 3 `bit2 ∨ bit1` encodings `memoryPbmtIo`, `devicePbmtNc`, `deviceIo`) and restored the NC LR commit-mark-only rule (no drain term); restored `uop.lq_idx` (`LQIdW` against `ld_wb_ptr`) as the age key for both normal and stale selection, removing `uop.rob_idx` and fabricated `RobIdW`.
- §3.5 Squash & kill: replaced fabricated `is_after_incl` with `is_not_before(uop.lq_idx, lq_snap)` in both arms; restored `replay_kill(tid, lq_idx)` (AMO load half), vacuous `lq_free_edge(lq_idx)` delivery on empty flushed positions, same-pass scan rule, and the 5-row kill-window state summary table; resolved landing-pass free and last-entry `lq_free_edge` internal contradictions.
- §3.9 LRQ-full squash-breaker: rebuilt completely from source — `breaker_pending` one-outstanding-firing gate, stalled-thread cyclic rotation via `breaker_last_victim`, Class 1 (IO/device not at `rob_head`) then Class 2 (oldest `blocking` waiter not at `rob_head`, excluding `C_DM`), smallest `uop.lq_idx` skipping `rob_head`, and exact `violation_signal(kind=breaker, rob_idx, sre_id)` sticky+ack W8 payload (non-training, exempt from violation class-pending).
- §4 Timing & polish: restored the 13-row operation latency table, exact `(0)`–`(6)` intra-pass order (OR-combining step-(1) and step-(2) frees into one LQSupport `free` call), exact next-pass selection-visibility rule (reversing the false same-pass claim), and replay-free ordering; fixed `LoadUnit §1.1, §1.4` (3×), `StoreSet §3` → `StoreSetCL §3`, all semicolons, all `would`/perfect tenses, all 12 walls ≥ 250w, and all >25w sentences (16,169w → ~6,250w).

## Block — `LSQv2_Block_Spec.md`

- High-severity Round-2 cleanups: removed legacy/meta `I7 (v1 delta)` (marking it `DROPPED-provenance` in substance), stripped all remaining semicolons (including `§2.1 uopNum`, `§5.1`, and `§1 C_SMF`), stripped `§3.7` plan-set/ruling-set governance meta-commentary (keeping items 1–3 future consequences) and `§4` test-plan deferral commentary, and rewrote `§6` FSM intro without v1 historical framing.
- Cross-references & anchors: fixed `PSQ §3.9, §6.7` → `§6.7's stale-clear and PSQ §3.9`, `StoreSet §0, §3.3` → `StoreSetCL §0, §3.3`, `MB §2/§3.1` → `MergeBuffer §2, §3.1`, `Parent W4 and W4b` → `Parent §1.2b W4 and W4b`, `Parent W19b` → `Parent §1.2b W19b`, `PSQ §2 and §3.0` → `PSQ §2, §3.0`, and qualified `Parent §4.1`/`§4.2`/`§4.4`.
- STE100 & readability polish: split all remaining >25w sentences (0 >25w), removed all remaining `would` and perfect-tense clauses, converted British spellings (`behaviour`/`neighbour`/`serialisation`/`initialis*`) to US English (preserving registered `first-arrival initialisation`), and broke all 22 non-table monolithic paragraphs ≥ 250w into concise sub-paragraphs.

## VSQ — `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`

- Provenance & punctuation cleanup: stripped all 54 semicolons (53 in table cells plus the §3.3 heading), all 36 ruling tags (`R1`–`R4`, `D-1=B`, `(R4)` in `### 3.2` heading), all 11 `amended` mentions, and all `retired` history notes (rewriting prohibitions directly).
- Cross-references & anchors: fixed `set_can_wb (§1.1)` → `set_can_wb (§1.2)`, bare `§3.9` → `PSQ §3.9`, `StoreSet §3` (2×) → `StoreSetCL §3`, `Parent's §3.7` → `Parent §3.7`, all 12 `Parent W*` anchors to `Parent §1.2b W*`, British `neighbourhood`, and informal `lives there`.
- STE100 & concision polish: split all 89 sentences > 25w (0 > 25w), removed all 26 `would`/perfect tenses, broke all 11 monolithic blocks ≥ 250w (0 walls), and tightened verbose repeats while preserving all 21 headings, all 6 tables (exact row parity), and 100% of functional semantics (18,058w → ~6,150w).

## LoadUnit — `LSQv2_LoadUnit_SubBlock_Spec.md`

- Concision & readability overhaul: compressed 29,435w → ~8,100w (21.7% of full source, eliminating all 6 subsections > 100% of source and all 34 monolithic blocks ≥ 250w, including the 1,211w §3.8 wall and 873w §3.4 Row 6 cell) while preserving all 22 headings, all 7 tables (exact row parity), and 100% of functional coverage.
- Cross-references & formatting: fixed broken `IQ §6.1a` (2×) → `IQ §5.4, §6`, fixed all 3 ambiguous mixed external+self chains (`§1.1, §3.10, LRQ §1.3, §3.2 #1`, `§3.10, LRQ §3.6`, `§3.5, RAW §3.3, §5`), replaced `StoreSet` (2×) → `StoreSetCL`, fixed unmatched `**` at §3.4 Row 6, and stripped residual `retired`/`deleted`/`no longer`/`amended`/`v1`/`C-8` wording and British `Behaviour`.
- STE100 compliance: split all 55 sentences > 25w (0 > 25w), eliminated all semicolons and all 38 `would`/perfect-tense clauses.

## MergeBuffer — `LSQv2_MergeBuffer_SubBlock_Spec.md`

- Concision, de-dup & readability: compressed 17,599w → ~5,000w (14.5% of full source), eliminating all 18 monolithic blocks ≥ 150w (including the 1,249w §3.1 #2, 901w §3.2 #1, 781w §3.2 #3, 599w §3.2 #6, and 597w `instr_fault_state` walls) and deduplicating repeated §1/§2/§3 mechanism prose while preserving all 15 headings, all 6 tables (exact row parity, restoring 2-column `| Event | Latency |` in §4), and 100% of functional coverage.
- STE100 & provenance polish: split all 20 sentences > 25w (0 > 25w), stripped all 31 `would`/perfect-tense clauses and ~10 counterfactual why-not rationale sentences, anchored all 5 `Parent W*` pointers to `Parent §1.2b W*`, fixed duplicate `at at most` (2×), converted British `initialis*` (99×) and `behaviour` (2×) to US English (keeping backticked `dst_initialised`/`dst_initialised_set` verbatim), normalized `reallocate`/`rewrite`/`testbench`/`resolved_addr`, and removed `superseded` (§3.4 #6a).

## Parent — `LSQv2_LSQParentCL_SubBlock_Spec.md`

- Minor polish pass: stripped all 5 remaining semicolons in §1.2b (W4, W12, W24), fixed `StoreSet` → `StoreSetCL` at W4, replaced informal `§... there` in §1.2a rows 17–18 with `LRQ §1.3`, `PSQ §1.2`, and `VSQ §1.2, §1.3`, stripped 3 residual ruling tags (`D-1=B`, `R1` ×2) and 3 `v1` phrases, trimmed the single 26w sentence at §3.4 `resp_frontier`, eliminated all 7 present-perfect verbs, converted British spellings (`Behaviour`/`behaviour`/`acknowledgement`/`initialises`/`serialis*`/`modelling`) to US English, split the 2 walls ≥ 250w (§3.1 #2 and §3.6 Rule 2), and aligned §5's IO/device gate note with `committed` (matching §3.8 and LRQ §3.3).

## VectorLSQ — `LSQv2_VectorLSQ_SubBlock_Spec.md`

- Minor polish pass: stripped all 4 semicolons at §2 `iq-idx latch` (`uopNum` kind-split cited to Block §2.1), fixed all 6 imprecise pointers (`§4 #3/#4/#5` → `§4.1 #3/#4/#5` ×5, `Parent §3 #2` → `Parent §3.1 #2` ×2), anchored `Parent W19b` (2×) to `Parent §1.2b W19b`, stripped residual `R1–R3`/`old per-uop row`/`old sta_issued`/`is gone`, converted all British spellings (`Behaviour`/`behaviour`/`serialises`/`initialisation`/`initialising`/`modelled`) to US English, split all 5 >25w sentences, eliminated all 3 `would` and 5 present-perfect clauses, and broke/tightened all 12 blocks ≥ 250w (0 walls).

## VLQ — `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`

- Minor polish pass: stripped all 5 remaining semicolons (2 table cells at §2 `dst_initialised` and §4.2 `enq_alloc`, plus 3 headings at §1.2, §3.4, §4.1), anchored all 4 `Parent W22` pointers to `Parent §1.2b W22`, split both 27w sentences at §1.1 `cancel_after`, removed the 1 `would` and all 6 present-perfect verbs, converted all 17 British spellings (`Behaviour`/`behaviour`/`initialis*`/`judgement`) to US English (keeping backticked `dst_initialised`/`dst_initialised_set` verbatim), broke all 4 blocks ≥ 250w (§3.2 #2, §3.4 step 1, §3.4 cancel-range derivation, §3.5 #2), trimmed rationale at §3.3 and wordiness in §3.6, and aligned §5 bullet 3's cross-file attribution with LRQ §2, RAR §2, and LoadUnit §2 (noting source L187 lag).

## RAW — `LSQv2_LoadQueueRAW_SubBlock_Spec.md`

- Minor polish pass: fixed broken bare `§3.9` (§3.4) → `PSQ §3.9`, fixed imprecise `Block §2.1` (§1) → `Block §2` (`RawIdxW`) and `VSQ §1.2` (§5) → `VSQ §1.3` (`age_matrix`), replaced `StoreSet` (2×) → `StoreSetCL`, removed all 3 heading semicolons (§1.2, §1.3, §3.3), converted British `Behaviour` (§0) to US `Behavior`, removed informal `reads it there` (§3.4), split all 7 >25w sentences, eliminated all 16 non-simple tenses (`would` 9×, `will` 1×, perfect 6×), and broke/tightened all 7 blocks ≥ 250w (0 walls).

## RAR — `LSQv2_LoadQueueRAR_SubBlock_Spec.md`

- Minor polish pass: stripped remaining `XS` citation wrapper (§0) and `M18` tag (§2), fixed source-inherited errata (`VSQ-id frontier (ld_wb_ptr)` → `VLQ frontier`, `VSQ §1.2 age_matrix` → `VSQ §1.3`, `Block §2.1 width table` → `Block §2`), removed heading semicolon (§1.2) and informal `stands there` (§4), converted all British spellings (`behaviour*`/`modelled`/`modelling`) to US English, split all 5 >25w sentences, eliminated all 11 non-simple tenses (`would` 2×, perfect 9×), and broke/tightened all 4 blocks ≥ 250w (§1.1, §1.2, §3.5, §4 Visibility matrix).

## LQSupport — `LSQv2_LQSupport_SubBlock_Spec.md`

- Minor polish pass: stripped all 5 external `XS` provenance citations (Intro, §1.2, §3.3 ×2, §5), removed all 3 table-cell semicolons (§1.1 `do_allocate`/`free`, §2 `state_free_list`), reconciled the §1.1 vs. §3.5 `psLsElem` wording, fixed `VSQ §1.2` → `VSQ §1.3` (`age_matrix`) at §3.5, qualified header `Block §2`/`Block §4`, converted British `Behaviour` (§0) to US `Behavior`, and split the single 258w block (§1.1 `The pacing pair`).

## DTLBProbeCL — `DTLBProbeCL_SubBlock_Spec.md`

- Polish pass: fixed `Block §2.1` → `Block §2` (`ReqTagW` in §0 and §1.1), qualified header `Block §3.1`/`§3.3`/`§5`/`§3.6`, trimmed the single 26w sentence at §2 (`0 > 25w`), removed the 1 `would` and 2 present-perfect clauses, and logged the completion of all 16 specifications.

# Repair Batch — 2026-12-06 (post-2nd-round audit)

Landed from §3 of the audit record `audit_2026-12-06-ste100-2nd-round-and-fixes-DRAFT.md`:

- Block §0 I19: the hold condition is restored to the source form — a response counts when it lands and is matched or dropped. The 2nd-round rewrite's "lands and drops" never fired for a matched response.
- MergeBuffer: ten statements the 2nd-round rewrite dropped are restored — §1.2 scoreboard ready-bit timing and offer/grant equality, the `WritePorts[Vec]` derivation, §1.1 the `ElemDataW` payload shape, §3.2 #3 the `wbOutstanding` drain tie, §3.1 #2 the same-cycle arrivals bound, §3.4 #5 the no-stall and no-cap sentences, §3.3 the vacuous no-completion-record sentence, §3.3 the `pass_in_flight` ground and the `cause = C_KILLED` free, §0 the LoadUnit/StoreUnit alignment check, §2 the shape-tuple home. The affected units' CARRIED dispositions are correct again as of this batch.
- Ledger corrections: the I7 unit entry now reads DROPPED-provenance, and the §3.7 unit entry is split (future consequences CARRIED, authority order DROPPED-provenance).
- Corrections to the 2nd-round appendix's mechanical claims: "stripped all remaining semicolons" did not hold at that commit — Block §3.5(a)'s code comments held 9 semicolons, and no §1 `C_SMF` semicolon existed at the baseline. The comment semicolons are removed by this batch, so the set is now semicolon-free. The "100% functional coverage" wording for the VSQ and LoadUnit compressions is qualified: load-bearing mechanisms were verified by spot audit, and the MergeBuffer losses above show that full certification was not achieved by that pass. The over-length prose sentences the audit named are split in this batch (MergeBuffer §3.2 #3 and §3.4 #5, Parent §3.1, StoreUnit's two named bullets, Block §2.1's decoder contract). Sentences whose length is notation enumeration stand under Q1 (a).

## U5 landing — 2026-12-12 (revoke arm of the RAW annulment removed)

Ruling: the December 2026 five-review consolidation's item U5, option (b prime), ruled 2026-12-12. The source RAW checker file's entry-release section no longer annuls a pending detection on a revoke: the selection fires as latched, in the pipeline and in the deferred register, because the nuke is keyed on the load's reorder-buffer slot and the re-executed load is cancelled by the fired squash in range, which also covers every younger load the merge dropped as covered. The squash arm of the annulment stands in full. The victim entry identities latched only as the revoke test's operand are removed from the pipeline result and from the deferred payload. Twin sections conformed in the same step: RAW sections 2, 3.2 item 3, 3.3 items 3 to 5, and 4. The source test rows for the squash-and-revoke test and the deferred-candidate test are restated to the new form. A dated note in the original set's ruling record carries the history.

# Per-thread nuke path landing — 2026-12-12

Ruling: the per-thread fire ruling of 2026-12-12. The RAW checker's violation firing path is per-thread from end to end. The checker output is one port for each thread. The detection output stage is one register pair for each thread. Each thread's candidate fires three cycles after the presentation on its own port. The parent violation register, its class-pending bits, and its arbiter are per-thread. The boundary violation ports are one for each thread. Training follows each presented payload once. The parent issues at most one training call in each cycle and alternates between threads when both are owed. Twin sections conformed in the same step: RAW sections 1.3, 1.4, 2, 3.2, 3.3, 3.4, 4, and 5; Parent sections 1.2b rows W7 to W9 and 3.5; Block sections 2.4a, 3.1, and 3.6.

Tombstones (retired 2026-12-12; the names are never reused):
- The deferred candidate register of the RAW checker (source RAW section 2 row, twin RAW section 2 row). The register held the cross-thread output merge's loser. No cross-thread merge exists, so the register has no successor.
- The source test name `test_deferred_candidate.py`. The obligation is restated as `test_per_thread_nuke.py` in the source RAW test section. The old name is retired and never reused.

# Violation signal LSQ v2 update — 2026-12-12

Ruling: the violation signal port is updated for LSQ v2 (user, 2026-12-12). The Block section 3.1 name cell carries the per-thread form in both sets. The Parent W8 row names the same form. The frozen-port census pin carries the same form. The wiring census indexes an indexed port name under its base name. The payload and the sticky-with-acknowledgment discipline are unchanged.

# U1 commit-gate landing — 2026-12-12

Ruling: U1 ruled (a) (user, 2026-12-12). The commit fold holds on the unsettled check. The full-residency fold gains the check class at its PSQ definition home. A resident entry that has not drained and whose RAW check is incomplete holds the fold. The class reads the existing per-entry check-complete fact. An entry that owes no check does not hold the fold on this class. The hold is bounded by the check's fixed latency from the entry's last presentation. The hold clears when the outcome lands. The hold does not depend on drain. The Parent status section carries the class in its commit-pointer row and its commit-gate paragraph. Twin sections conformed in the same step: PSQ sections 2 and 3.8, Parent section 3.4.

# U2 landing — 2026-12-13

Ruling: U2 ruled (a) (user, 2026-12-13). The trap grant and the post-trap cancel classify siblings by chunk in both sets. The VSQ definition home states the trap order. The granted set is exactly the set of uops fully below the restart position. Siblings in the faulting chunk are cancelled and run again at re-execution. The Block layout item carries the exception as a reference. The load mirror carries the same classification.

## Appendix — 2026-12-13 U25 landing (mapping restore for the wholly-truncated sibling)

U25 (a), RULED 2026-12-13 (chat-raised item, not from the five reviews): a new member `dest_alias_old` on `create_vec_load`, defined at source Block §3.5(b) and its twin. Source MergeBuffer §3.2 #3 sets it at the release pass for a clean sibling whose whole range sits at or after the standing record's truncated length under an undisturbed tail, in place of the restore write; the completion queue record carries it (source §2, twin §3.2 #3). Source WriteBack carries the consumer half (§1.2 member row and census row, §3.4 third class); WriteBack has no twin. The ADR carries a dated plain-words note on the section 20 G-49 bullet. The pose's static half (a first-execution zero-participation uop) is NOT landed — see the landing record's J1. Test map: source MergeBuffer §6 gains the row `test_dest_alias_old.py` (new).

## Appendix — 2026-12-13 U3 landing (vl_new carrier finality)

U3 (a), RULED 2026-12-13: the carrying fire is finality-gated. Source MergeBuffer §3.4 #6a gains the gate (a fire that would carry the truncation value waits until every sibling uop has resolved — completed, fault-latched, or squashed — witnessed by the record's context bits and the slot census), §3.4 #3 states the hold on the carrying fire, §3.4 #5 counts the gate among the pre-readiness holds outside the recycle budget, and §2's pending-completion row enumerates the new hold; the twin carries the same statements in its §3.4 #3/#5/#6a. The earlier correction story (a provisional value corrected by a later fire) is deleted in both sets and superseded by a dated note in the ADR. Test map: source MergeBuffer §6 gains the row `test_vl_new_finality.py` (new).


## Appendix — 2026-12-13 U4 landing (serialized page-crossing NC beats)

U4 (b), RULED 2026-12-13: the two beats of a non-contiguous page-crossing NC read issue in sequence. Source LoadUnit §3.3 #3 gains the serialization (the head beat issues alone; its landing holds the bytes in the entry instead of completing; a continuation re-issue issues only the tail beat; the tail landing completes with the merged datum), and §3.4 gains row 5e (the hold-in-entry fate); source LRQ §2 gains the held-beat fields `head_beat_data`/`head_beat_landed` and the echo multiplicity proof is restated in its serialized form, §3.3 gains the continuation candidate class; the twins carry the same statements (LoadUnit §3.3 #3 and row 5e, LRQ §2 rows and §3.3 predicate). Test map: source LRQ §6 gains the row `test_two_beat_serialization.py` (new).

## Appendix — 2026-12-14 U6 landing (ordered drain by generation order)

U6, re-ruled 2026-12-14 in the user's own form (the posed (a)/(b) fixes are superseded): the analysis splits by the shape's `ordered` bit. Unordered uops take no change — drain order inside the uop is free, and the minimum faulting element is already recorded by the per-uop fault latch. For ordered uops the drain-time minimum-element comparison is DELETED: source StoreUnit §3.1a gains descending, run-bounded cflow formation (one continuous run of a line per cflow; only the indexed modes can split a line into runs), so the Q-11 prepend leaves the link list in strictly ascending element order; source PSQ §3.5's carve-out is replaced by link-order drain (no element-index state is read at drain), VectorLSQ §3.3 #6 conformed, and the fault latch (StoreUnit §2, §3.2 #4) becomes a minimum-fold over the formation run. The twins carry the same statements (StoreUnit §3.1a and §2/§3.2 #4, PSQ §3.5, VectorLSQ §3.3 #6). Test map: source VectorLSQ §6's `test_indexed_ordered_store.py` row is rewritten in the new form (no new test file).

## Appendix — 2026-12-14 U7 landing (park decision reads arrival only)

U7 RULED (a) 2026-12-14 and landed: the StoreUnit park decision (scalar §3.3 #1, vector §3.3 #2) no longer reads `cflow-resident`. Source PSQ §3.4 gains the `cflow-arrived` fact — the arrival triple (sta_done, full count, every linked cflow holding a real entry) without the stale/Nack validity term; StoreUnit §1.3 and both park arms read it, and a fully arrived chain with a stale or Nacked cflow routes into its entries instead of parking. `cflow-resident` is unchanged for the retire gate, the settled-outcome guard and the RAW vacuity boundary. Twins carry the same statements (PSQ §3.4 park-read paragraph; StoreUnit §1.3 and both arms). Test map: new source PSQ §6 row `test_park_arrival_only.py` (no twin test section per Q2 (c)).

## Appendix — 2026-12-14 U8 landing (parks are replay-search victims)

U8 RULED (a) 2026-12-14 and landed: a data-only park is an eligible replay-search victim. Source PSQ §3.1's selection and eligibility text gains the park arm (selected by its own entry's key in the youngest-in-window order; retire-mark term vacuous; freed slot-only, the victim life's credit closing on its chained entries and residual); §2's discriminator paragraph strikes the never-a-victim exclusion; §6's placement row is conformed and a new row `test_park_victim.py` covers the all-parks state. Twin: §3.1 selection conformed, §2 `data_only` paragraph conformed, and the §2 `psq_free_list` invariant sentence corrected as a judgment fix (the list is empty exactly when every slot is held by a live entry or an outstanding park; a park holds a slot and moves no credit). The source §2 row never carried the falsified sentence.

## Appendix — 2026-12-15 U9 landing (the replay_freed kill mark)

U9 RULED (b) 2026-12-15 and landed: a per-uop `replay_freed` mark (PSQ §2, both sets) is set at every replay-free — victim free, window cancel, self-replay — and cleared at the fresh reservation take. Source PSQ §3.1's backstop drop gains the mark arm (a call for a marked uop drops silently; the arrival counter's parenthetical conformed), and §3.9's reset paragraph states the set and the mark's coverage of what hint attribution cannot reach (a result already in the s1 register, the run's un-issued cflows). StoreUnit §3.2 #1a and §3.9 (both sets): the STA/STD pass dies on the mark. New source test row `test_replay_freed_mark.py`.

## Appendix — 2026-12-15 U10 landing (the cancel return's k domain)

U10 RULED (a) 2026-12-15 and landed: PSQ §3.7 defines `k` once, at the formula's head, as this cancel's own per-entry frees — the marked, resident, credit-carrying entries the cancel frees through the ordinary per-entry payment. A data-only park never enters `k` (its slot returns without a payment); an entry that already left by another edge is excluded (its credit already returned there). The payment is computed once per canceled uop under exactly one branch. Branch (b)'s gloss and branch (c)'s former lifetime definition conformed; the twin's branch (b) wording and one-payment statement conformed; the source `test_redirect_clean.py` row gains the domain case.

## Appendix — 2026-12-15 U11 landing (the C_SMF wake split)

U11 RULED (a) 2026-12-15 and landed: LRQ §3.2's `C_SMF` wake splits at registration — a blocker already visibility-passed registers drain-only (its visibility is an event already past; the arm could only re-fire the same `incomplete` at pipeline rate until drain); the visibility arm stands for a blocker not yet visibility-passed (still landing, or replay-freed into the neither-resident-nor-drained class awaiting re-fire). PSQ §3.3's partial-cover and type-blocked arms now cite the split; `test_smf_wake.py` gains case (d), the anti-spin case. Twins conformed.

## Appendix — 2026-12-15 U23 landing (the verdict-pending free gate)

U23 RULED (a) 2026-12-15 and landed: VSQ FREE/DEALLOC is gated on `sc_verdict_pending` — §3.2 #1a's dealloc advance holds at a verdict-pending entry, which frees on the advance that consumes the W45 clear, its trigger's other conjuncts already settled. VSQ §2's bit row states the gate; StoreUnit §3.4 #2's NC arm states that its live `dest_phys_reg` read at the delivery (and the F3 dest-release read at the same delivery) is sound under the gate. New source test row `test_nc_sc_verdict_free_gate.py`. Twins conformed. This closes Category A of the 2026-12-06 consolidation: every grill item U1–U11 and U23 is ruled and landed.

## Appendix — 2026-12-15 judgment batch (U1 J3 + U12–U22, U24)

Landed on the user's word ("Land both", 2026-12-15): the U1 J3 conform
(source VSQ §2 fold restatement and §6 fold test row gain the U1 RAW-check
class) and the consolidation's Category B+D judgment set. U12/U13/U14/U20
conform TestbenchInjection §4 (one-directional publish contract; `tlb_hint`
attribution; classify scoping; the `sbuf_empty` tie). U22 corrects the twin
PSQ §2 byte-PA definition; U15 the twin StoreSetCL counter rule; U16 the
PSQ §0 age-matrix housing (both sets). U17 sweeps the NC-vacuity claim out of
Block in both sets (the vacuous case is `has_exception` alone). U18 runs the
D1 pointer repair on StoreSetCL §3.4 #5's `free_store` edge; U19 states
`sre_id` minting (caller-minted input to `insert_load`). U21 lands M5's
`data_ready` truth, the Block §0 `addrValid` clearers, M15's cursor
reconciliation, M32's `PhysVecRegW`/`VlmaxW` rows, M33's
`T := NumEnabledThreads`, the Block §6.6 recovery/credit sentences, MN-22's
table heading, MJ-28's per-incarnation delivery-done, the M-7 trap-arm scope,
M-8's mask definition, M-10's StoreSet training statement, C3's ordinal, and
C6's hash-comment scope. U24 corrects the twin Parent W10/W18/W19
attributions, the twin LoadUnit row-6 W42 cite, the placeholder class (F13,
with the cacheable-SC `set_executed` enumeration completed), `priv`'s
producer (F17), the RAW bypass's named P0 matches and slot gate (F10), the
segment cover's per-instruction scope (F5), the `amo_std_done` accept
clarification (F8), the fault-record key note (M9), the V10 cite (M12), the
VLQ recovery timeline (M6), and Parent §3.2's order-1/order-5 wording (M7).
Full record: `docs/reviews/landing_2026-12-15-judgment-batch-DRAFT.md`.
Gates at baseline after the batch (Gate 2 60/60, Gate 3 127/13, Gate 4 PASS,
tests 10 passed).

## Appendix — 2026-12-15 audit-fix landing (R1–R3 + minor conforms)

Landed on the user's word after the consolidation-valid-items audit
(`docs/reviews/audit_2026-12-15-consolidation-valid-items-DRAFT.md`):
R1 — twin LRQ §2 gains the `head_beat_data` / `head_beat_landed` field
rows (the U4 held-beat state, cited by twin LoadUnit §3.3 #3 and used by
the twin LRQ §3.3 continuation predicate, was undeclared at its home).
R3 — twin StoreSetCL §5's `free_store` row no longer states "(no pointer
repair)"; it runs `clear_lfst` with the D1 pointer repair (§3.4 #5), per
U18. U13 — twin TestbenchInjection §4 #7 gains the bookkeeping clause
(`vaddr` keying is testbench bookkeeping of requests only). U20 — twin
TestbenchInjection §4 #9's `sbuf_empty` bullet gains the L1DCache §1.17
cite, the Block §0 I10 pin, and the aggregate/term names. Source-side
companions (no twin text): R2 (PSQ §3.3 type-blocked poll passage and §6
row conformed to the U11 split), U3 (MergeBuffer §6 case (ii) in gated
terms), U12 (TB §4 #10 quotation without the equivalence glyph). U17's
disposition labels were expressly left alone by the user's word.

## Appendix — 2026-12-18 CC-11 leg 1 landing (option (a′))

Ruled by the user 2026-12-18: the page-crossing NC two-beat form
(R-D Fk1 (a), U4 (b)) is deleted. The access takes the §3.6 split pair:
two cflows, two LRQ entries, independent translations, per-half partial
writes, one completion. The tail type gate stands at the tail s1 against
`state_split_head_type`. Deleted with the form: the `tail_paddr` record
component, the `head_beat_data` / `head_beat_landed` fields, LoadUnit
§3.4 row 5e (tombstone kept), the LRQ §3.3 continuation class, and the
dictionary term "continuation pass". U-005 stands within one page.
Full record: `docs/reviews/landing_2026-12-18-cc11-two-entry-pair-DRAFT.md`.
Gates at baseline after the landing (Gate 2 60/60, Gate 3 127/13,
Gate 4 PASS, tests 10 passed).

## Appendix — 2026-12-19 OPT-6 landing (option (a))

Ruled by the user 2026-12-19: a store uop in UNIT_STRIDE mode reserves
the cflow bound `ceil(VLENB/64)+1` credits instead of the flow count.
`flowNum` stays the flow count. The bound is unconditional: one
contiguous VLENB-byte interval touches at most that many 64 B lines,
and no two of its bytes share a bank, so no bank-conflict split can
occur. I15, the VectorLSQ §2 table and its contract assert, the VSQ
restatements, and ADR §7a carry the arm. The load side and the
segment, strided, and indexed modes are untouched.
Full record: `docs/reviews/landing_2026-12-19-opt6-unit-stride-bound-DRAFT.md`.
Gates at baseline after the landing (Gate 2 60/60, Gate 3 127/13,
Gate 4 PASS, tests 10 passed).

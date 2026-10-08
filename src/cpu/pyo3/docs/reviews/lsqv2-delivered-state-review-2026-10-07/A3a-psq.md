# A3a — Physical Store Queue (PSQ), `docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (357 lines)

**Scope reviewed.** ADR 0043 §2/§2a, §3, §4 (PSQ half), §5, §8, §11 (PSQ half), §12 R2/R4, §13 R5 + the liveness invariant, §14 G-1/G-2/G-3(+AMD)/G-8/G-9/G-10(→§15 R1)/F1-B, §15 R1/R4, §16 g-P5/g-PE, §17 g-2/g-3/g-4/g-17, §18 g-store-pc-carrier, §19 g-7, §20 M1/M2/M3/M6 + the §20 carrier-set rulings (`xlate_epoch` store, `stale_count` export, `link_head` write, `elem_to_cflow` per-entry, cflow link list). Read the PSQ whole in windows; swept the 15-file set for the mechanism tokens (`is_frag1`, `psLsElem`, `sta_done`, `link_next`, `stale_count`, `every tier`, `credit_return`, `promoted()`, `UnalignQueue`, `rob_idx`, `pc`, `[g-`), and read the exact sibling sites the rulings name (Block §0/§2.1/§2.2/§2.6/§3.6, parent W1/W16/W20/§3.4, VSQ §1.2/§2/§3.2, StoreUnit §1.1/§1.2/§3.1/§3.2/§3.5/§4, RAW §0/§1.1/§2/§3.3, LQSupport §1.1/§1.1a/§6).

**Method.** Every verdict below is read from live text; tombstones and "CLOSED" labels were treated as claims and the surrounding normative statement was read. Line numbers are from `grep -n`/`sed -n` at HEAD `27a31556db`.

## 1. Verdict tally

| Verdict | Count |
|---|---|
| APPLIED | 44 |
| PARTIAL | 6 |
| MISSING | 1 |
| CONTRADICTED | 4 |
| OVERCLAIM | 1 |
| N/A (ADR-internal history) | 2 |
| **Total** | **58** |

## 2. S1 findings (an implementer builds the wrong hardware)

### R-1 §20 M5 (`is_frag1` = the cross-line LINE INDEX) is not applied in the PSQ — five live sentences assert the store side never sets it  — **CONTRADICTED, S1**
- **Requirement (ADR §20 M5, with §17 `g-frag1`):** the store-side `is_frag1` bit on a `translate_req` is the **cross-line line index** (`0` = low line, `1` = high line), `idx` unchanged; Block §2.1 records it as a **three-role** bit and StoreUnit §1.2/§3.1 #3 present the line index on every store `translate_req`.
- **Home checked:** `docs/block_spec_cl/LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:9, 29, 61, 237, 266`; the sibling setter `docs/block_spec_cl/LSQv2_StoreUnit_SubBlock_Spec.md:66,116`; the authority `docs/block_spec_cl/LSQv2_Block_Spec.md:132,137,139`.
- **What the text says (§1.3, :61):** "declares the **`translate_req` re-issue output** `(tag = ADR 0022 `is_sq=1` + `is_frag1=0`, vaddr, tid, cmd …)`"; and (§5, :266): "**`is_frag1` is LOAD-ONLY** (Block §2.1); every store drain request and every store `translate_req` presents `is_frag1 = 0`".
- **Consequence:** a PSQ/ORB-**entry-driven re-issue** (§3.9) for a cross-line scalar store's two cflows under ONE VSQ id presents **two requests with identical `(idx, is_frag1, epoch)`**, and the §3.9 matcher ("by ADR 0022 tag + epoch") cannot separate the two responses — the wrong line's PA is written into an entry, and the drain ships it to the wrong line. The PSQ is the **only** structure that emits the entry-driven re-issue, so this is the one place M5 was not propagated.
- **Suggested fix:** replace `is_frag1=0` with `is_frag1 = <this cflow's line index>` at :61 and :237, and rewrite :266's load-only claim to Block §2.1's three-role form (drain = 0, `translate_req` = line index, load = fragment-splice).

### R-2 `raw_check_complete` has no carrier: the R5 retire gate's third conjunct is not evaluable  — **MISSING, S1**
- **Requirement (ADR §13 R5 + §14 F1-B, homes "PSQ §3.4/§3.6/§3.9"):** the fact "the **current epoch's** check has completed" is PSQ-produced; the PSQ "**clears the old-epoch fact when the epoch advances**".
- **Home checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:52, 107, 113–114, 161–165, 212` (§1.2's fact row, §2's ctrl table, §3.4's derivation, §3.6's exactly-once paragraph).
- **What the text says (:107):** `xlate_epoch` "must be STORED, not merely consumed … both the once-per-epoch count and 'clears the old-epoch result when the epoch advances' need the **entry's current epoch as state** to compare against" — but the ctrl table (:103–114) contains no check-fired bit, no fired-epoch, and no P0–P3 elapsed timer, and §2's per-thread record (:67) holds only `nsLsElem_resv`/`sta_nsLsElem`/`sta_done`/`link_head`/`youngest_psq_record`/`reader_guard`/`drain_cursor`/free lists.
- **Consequence:** the fact §3.4 defines ("every cflow slot has been presented to RAW **and** the P0→P3 window has elapsed") has neither a presented-bit nor an elapsed-window mechanism, so `retire_ready` — hence `set_can_wb`, hence the drain — can never be observed to flip true. An implementer invents undocumented per-entry state to make R5's gate satisfiable, and the "clears the old-epoch result" half of F1-B has nothing to clear.
- **Suggested fix:** add the carrier to §2's entry state (e.g. `raw_checked_epoch` + a 3-cycle settle counter, or state the fact as a per-entry bit written by each of the three fire sites and cleared when `xlate_epoch` advances) and name it in §3.4/§3.6/§3.9.

### R-3 §8's `[g-2]` entry survives with the two claims ADR §20 struck, one of them arithmetically false  — **CONTRADICTED, S1**
- **Requirement (ADR §20's ORBSize reconciliation):** "`ORBSize = PSQSize/4` is the size … 'the ORB must absorb one uop's over-reservation (≤ `MaxFlowNum`)' is a **PERFORMANCE expectation, not a liveness constraint: it does NOT hold at `MinimalLsqV2Config`** (`ORBSize = 4 < MaxFlowNum = 16`), so Block §2.2/§2.4's claim that it 'holds at every tier' is **struck**."
- **Home checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:343`; sibling corrected sites `LSQv2_Block_Spec.md:172,190,237,645`.
- **What the text says (:343):** "Basis recorded there: the ORB must absorb **one uop's over-reservation (≤ `MaxFlowNum`) plus slop**, and `ORBSize = PSQSize/4` satisfies **`ORBSize ≥ MaxFlowNum` at every tier by construction** (it is tight at parity — 16 = 16 — …)".
- **Consequence:** the sentence is false at the scaled tier (4 ≥ 16 is false) and it re-asserts the exact struck basis. An implementer reading only the PSQ's §8 sizes/justifies the ORB on a constraint that does not hold, and the file's own §8 header ("no question remains") certifies it.
- **Suggested fix:** replace with Block §2.2/§2.6's reconciled form (the SIZE is the §17 formula; the dispatch→STA window is the rationale; the liveness bound is the per-uop `PSQCredits ≥ MaxFlowNum`), and delete the "absorb … plus slop" basis.

### R-4 `youngest_psq_record` is named as state but never defined, written or read  — **MISSING, S1**
- **Requirement (ADR §5):** "a new issue may **replace the youngest PSQ entry into the ORB** (the PSQ keeps a youngest record)"; §3.6 makes evict-youngest the load-bearing half of the liveness invariant.
- **Home checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:67` (the only occurrence in the file — `grep -n youngest_psq_record` = 1 hit), §3.6 :202–208.
- **What the text says (:67):** `state_psq[tid] = { … , youngest_psq_record, reader_guard, drain_cursor … }` — with no field row, no writer, no reader, and no semantics; §3.6 says only "the PSQ keeps a youngest record".
- **Consequence:** evict-youngest has no selector, so the policy that preserves "the PSQ holds the oldest" — the entire §13 liveness proof — is unimplementable as specified; an implementer picks an arbitrary youngest rule (e.g. slot order, which §0 (:17) says is *not* program order) and the no-deadlock argument no longer holds by construction.
- **Suggested fix:** give `youngest_psq_record` a §2 row (value = the youngest PSQ entry's `vsq_id` (+ link position), written by `write_addr` when the new entry is younger, maintained on promotion/eviction/pop) and have §3.6 cite it.

## 3. S2 findings

### R-5 The ORB array has no field declaration  — **MISSING, S2**
- **Requirement (ADR §20's link-list ruling + §5 + §11):** "each **PSQ/ORB** entry gains a successor pointer (`link_next`)" and "each **PSQ/ORB** entry stores its own element set in its `data` buffer"; §3.9 requires an ORB entry to carry `xlate_epoch` and `no_valid_translation`; §3.6 declares two ORB entry kinds (data-only / full cflow).
- **Home checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:67` (`orb[j]`), §2's tables `:90–99` (headed `data[i]`, `i ∈ [0, PSQSize)`) and `:101–114` (headed `ctrl[i]`).
- **What the text says (:67):** the per-thread record adds "+ { `orb[j]` for j ∈ [0, `ORBSize`) }" and nothing else; every field table is PSQ-array-scoped.
- **Consequence:** an implementer cannot build the ORB (its `link_next`, `xlate_epoch`, mark bit, bitmap and data/`dataValid` fields are all undefined), and §3.9's "the entry's stored `xlate_epoch` (§2's ctrl row)" resolves to a table that indexes only the PSQ array.
- **Suggested fix:** add an ORB entry state table (`orb[j].data`/`.ctrl`) or state explicitly that ORB entries reuse the PSQ `data`/`ctrl` shapes with the PSQ-only fields (`canWB`, `in_flight`, `sc_state`) unused.

### R-6 ORB capacity pressure is unstated: a full ORB has no backpressure or stall rule  — **MISSING, S2**
- **Requirement (ADR §2/§11):** admission = "`VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`" — **no ORB-occupancy term**; §3.2/§3.6 let an early-STD uop take a data-only ORB slot, and §3.6 parks post-STA cflows that find no real PSQ slot.
- **Home checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:39` (`reserve_credits` semantics), `:85–86` (`free_credits`/`orb_free_list` rows), `:122` (§3.0's admission conjunction), `:138`+`:202` (§3.2/§3.6), `:180` (§3.5's "the PSQ's role is …").
- **What the text says:** `orb_free_list` is only "Entry id pools … allocation/frees"; no cycle states what happens when it is empty while a uop still owes a data-only temp-store or an overflow cflow.
- **Consequence:** `ORBSize` can be exhausted by uops whose credits were legally admitted (credits admit up to `PSQSize` before any park — the §0 :21 starter claim), leaving an admitted uop with nowhere to put its early STD data: the implementation must either stall the STD (no rule, no stall state) or drop data (silent corruption). This is the one path where the "no deadlock" proof's own starter premise ("the PSQ fills before the ORB overflows") is not a bound on ORB *occupancy*.
- **Suggested fix:** state the ORB-full rule (e.g. the STD accept stalls and holds the uop's data in the StoreUnit's `vstd[u]` latch until a slot frees, or admission gains an ORB-occupancy conjunct) and add it to the §13 liveness paragraph.

### R-7 §3.9's "replaces, not duplicates" rule has no identifying state on either side  — **PARTIAL, S2**
- **Requirement (ADR §14 G-1(i)):** the deferred fire "**replacing** (not duplicating) the pre-TLBI slot, once per **(cflow, epoch)**".
- **Home checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:241–244` (§3.9's fire paragraph); consumer side `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44,108,113,125` (`store_addr_writeback` arrivals, `nuke_pipe.p0[]`/`p0_occupied`/`p0_age`).
- **What the text says (:244, quoted in :244/§3.9):** "tagged with the **new epoch**, and it **replaces** (does not duplicate) the pre-TLBI slot" — with no statement of *which* slot, *what state* identifies it, or which of the two wins when both are live in RAW's P0 array.
- **Consequence:** the rule is unencodable as written: on the TLBI-stale path the pre-TLBI slot may already have left RAW's pipeline (nothing to replace), and on the Nack path there never was one — yet RAW's P0 array is aged only by `p0_age` and its occupancy is per-cycle, so "replace" has no target. A test cannot distinguish "replaced" from "duplicated".
- **Suggested fix:** state the replacement operand (e.g. "the PSQ does not re-fire for an entry whose `raw_checked_epoch == xlate_epoch`; the entry's `xlate_epoch` write IS the replacement, and the RAW side's `p0_age` retires any same-`vsq_id` slot it still holds") in §3.9 and mirror it in RAW §3.3.

### R-8 `ORB sizing is a dispatch→STA-window constant, independent of PSQSize` survives uncorrected  — **CONTRADICTED, S2**
- **Requirement (ADR §20):** "§2.3's independence claim is corrected to name the **rationale** — the dispatch→STA window — as what does not scale with `PSQSize`, **not the resulting number**."
- **Home checked:** `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:86`; corrected sibling `LSQv2_Block_Spec.md:172,190,237`.
- **What the text says (:86):** "ORB sizing is a dispatch→STA-window constant, independent of `PSQSize` (ADR 0043 §2; **value ruled: `ORBSize = PSQSize/4`** …)" — the size is asserted independent of `PSQSize` in the same sentence that gives it as `PSQSize/4`.
- **Consequence:** the row contradicts itself and the corrected authority; an implementer reading only the PSQ retains the pre-§20 confusion between rationale and formula.
- **Suggested fix:** adopt Block §2.2's wording (the SIZE is `PSQSize/4`; the *window* is what does not scale).

### R-9 `LQSupport`'s per-event credit-conservation invariant cannot hold under the PSQ's admission/STA split  — **CONTRADICTED, S2** (home is the sibling; the PSQ supplies the model)
- **Requirement:** ADR §20 M2's "the leak … survives, and PSQ §6's 'zero net drift' assertion cannot pass" is the defect M2 closed; the counter must conserve **over a uop's lifetime**.
- **Home checked:** `docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md:43` and `:151`; PSQ's model at `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:85, 122`.
- **What the text says (`LQSupport:43`):** "the credit counter and the free lists are related by the **dynamic conservation form**, asserted **after every event** (admission reserve, STA release, entry alloc, drain free, cancel return): `credits == psq_free_list.free_entries + orb_free_list.free_entries`" — where "admission reserve" and "entry alloc" are listed as **separate** events.
- **Consequence:** `reserve_credits` decrements the counter while **no** free-list slot is taken (allocation is at STA, one cflow per call — PSQ §3.1), so immediately after an admission reserve `credits = C − nsLsElem` while both free lists are still full: the asserted equality fails on the very first event it enumerates. An implementer implementing the assert as written gets a permanent failure; an implementer "fixing" it by taking free-list slots at admission re-introduces reservation≠allocation and breaks the free-list model and the M6 re-homing.
- **Suggested fix:** restate the invariant as a **lifetime** (zero net drift from admission to free, per uop) plus `credits ≤ all-slots` as the bound, and drop "after every event" — or define a reserved-but-unallocated offset term. Add the same one-line scope note to PSQ §3.0.
- **Note:** PSQ's own lifetime arithmetic **is** conserving and I verified it trace-by-trace (see R-14's trace); this finding is only about the sibling's over-strong per-event form.

## 4. S3 findings (clarity / naming / citation / hygiene)

1. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:9` — the header's `g-15` parenthetical cites "§3.1a", a section the PSQ does not have (its sections are §3.0–§3.9). The same dangling cite is named in ADR §20 M1's home list ("PSQ §3.1a/§3.4/§3.8") and is acknowledged as dangling by `LSQv2_StoreUnit_SubBlock_Spec.md:130`; the PSQ's own §7 table cites the correct home (`§3.1`). Fix: `§3.1`.
2. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:224` — "The **four** ordering frontiers …" while the same file's §1.2 (:52) and §3.8's own walk paragraph (:226) say "the **five** pointers"; the parenthetical's "fifth sibling" hedge does not remove the count clash. State five, or say "this section's four".
3. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:292` — §7's v1-Delta cites `SQStoreCL_SubBlock_Spec.md §3.4 (forwarding), §3.5 (commit/`canWB` walk), §3.6 (write engine/drain)`; in that file forwarding is §3.3, `commit_stores` is §3.6 and the write engine is §3.10. Three wrong section numbers.
4. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:292` — cites "v1's `state_sq_canWB`"; that symbol exists in `LSQ_Block_Spec.md:76`, not in `SQStoreCL` (whose field is `state_sq[idx].canWB`).
5. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:53` — `entry_ctrl` "Read of `(addrValid, dataValid, canWB, sc_state, drained)`" — `drained` is not a declared ctrl field (§2's table). Name it as the derived fact or drop it.
6. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:182,279` — `allValid` is used without definition or cross-ref (it is Block §0's `addrValid ∧ dataValid`). Give the Block §0 pointer.
7. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:18` — the intra-uop guard site is named "the **forward CAM**"; in this file the site is `forward_query`/§3.3. The "forward CAM" is v1 (`SQStoreCL` §3.3) terminology.
8. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:192,196` — the `uop_drained` transport is called "the parent's NEW W-row" without its id; VSQ §1.2 (:48) and the parent (:78) both name it **W20**. Name it here.
9. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:355` — §8's `[g-21]` tombstone ends by naming "the genuinely open residual … the parent-side W-row that clocks/publishes the frontier-fact rows" with no owning flag id and inside a struck entry — the only live-adjacent open item in a §8 that otherwise reads as fully closed.
10. `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:132` — "linked in arrival order **so** the low line is the VSQ link head" is an inference whose premise (the STA serializes the two translations low-then-high) is stated only in the StoreUnit (§4's cross-line row), not here, while §0 (:19) and §3.5 (:186) rely on "low side = link head" as a fact.

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | §2 free-list managed; worst-case `nsLsElem` reserved at dispatch | APPLIED | PSQ:16, 39, 85 |
| 2 | §2 over-reservation released at STA (`free += nsLsElem − psLsElem`) | APPLIED | PSQ:40, 85, 122 |
| 3 | §2/§20 M6(a) release fires **once**, at the allocation-beginning call | APPLIED | PSQ:40, 122, 130, 249 |
| 4 | §2 actual entries allocated from the free list at STA, one per cflow | APPLIED | PSQ:40, 130 |
| 5 | §2a cflow entries drain in VSQ program order | APPLIED | PSQ:180, 186 |
| 6 | §2a ≤ K = `DcacheWritePorts` beats in flight within one VSQ entry | APPLIED | PSQ:180 |
| 7 | §2a a VSQ entry retires/frees only when its whole link list is drained AND freed AND ORB residency empty | APPLIED | PSQ:192, 57 |
| 8 | §2a `storesInFlight` counts **allocated cflow entries** | APPLIED | PSQ:55, 180 |
| 9 | §2 masked-off/skipped flows allocate nothing; born-`vec_inactive` deleted | APPLIED | PSQ:16, 116, 190 |
| 10 | §2 (B-mechanics) STD pacing `VStoreDataPorts`, Block §2's `VStdEntries` bound | **PARTIAL** | PSQ:41 names `storeDataPorts + VStoreDataPorts`; `VStdEntries` appears **0** times in the PSQ (Bound Block §2.4:225, StoreUnit:239). The bound is the StoreUnit's, but the PSQ's `VStdEntries` carrier-site is not cited |
| 11 | §3 pre-computed age matrix over VSQ ids; each entry carries its VSQ id | APPLIED | PSQ:17, 79, 106 |
| 12 | §3 entries of one VSQ are linked; the VSQ entry holds `link_head` | APPLIED | PSQ:17, 73, 106, 130 |
| 13 | §20 the link is explicit: `link_next` per PSQ entry, `link_head` on the VSQ; incremental arrival-order threading | APPLIED (PSQ half) | PSQ:73, 106, 130 |
| 14 | §4 uniform `{line PA, 64-bit byte-present bitmap}` key | APPLIED | PSQ:18, 95, 141 |
| 15 | §4 coverage = requested ⊆ bitmap, single-entry youngest match, no merge | APPLIED | PSQ:18, 152–154 |
| 16 | §4 uncovered incl. two cflows of one uop → `C_SMF` | APPLIED | PSQ:154 |
| 17 | §4 RAW at line granularity, one payload slot per cflow | APPLIED | PSQ:18, 163–165 |
| 18 | §14 G-5 intra-uop guard = line ∧ overlap ∧ different VSQ uop, at the two narrowed sites only | APPLIED | PSQ:18, 148; `grep 'registration eligibility'` = 0 |
| 19 | §5 ORB free-list + linked-list, age order; entries lacking address/data stay | APPLIED | PSQ:202 |
| 20 | §5 oldest-best promotes into PSQ | APPLIED | PSQ:202, 206 |
| 21 | §5 a new issue may replace the **youngest** PSQ entry into ORB | **PARTIAL** | PSQ:202, 207 — policy stated, but the selector `youngest_psq_record` is undefined (R-4) |
| 22 | §5 full bidirectional swap incl. addr-ready evictions | APPLIED | PSQ:202 |
| 23 | §5 visibility frontier: the addr-ready frontier never passes a VSQ entry with any cflow outside the real PSQ | APPLIED | PSQ:21, 231 |
| 24 | §5/§13 a younger load may not complete until every older VSQ entry is PSQ-visible or drained | APPLIED | PSQ:20, 231 |
| 25 | §5 reader-guard with its nine named sites | APPLIED | PSQ:17 (:88), :216 |
| 26 | §5 free counter's init = `PSQSize + ORBSize` | APPLIED | PSQ:85, 122 |
| 27 | §5 ORB entries never forward and never translate | APPLIED | PSQ:157, 202 |
| 28 | §8 STD routing: per-cflow `write_data` loop via the STA-computed element→cflow map | APPLIED | PSQ:23, 71, 138 |
| 29 | §8 ORB entries carry their own data bytes | APPLIED (as ORB state) | PSQ:71, 202 — but the ORB field set is undeclared (R-5) |
| 30 | §8 STD-before-STA: early data temp-stored in an ORB data-only entry, read out + routed at STA | APPLIED | PSQ:138, 202 |
| 31 | §11 addressed CBOs are real entries; cbo.zero = a real zero-byte cflow; clean/flush/inval = whole-line bitmap, no data; drain issues the maintenance action | APPLIED | PSQ:25, 99, 130, 187 |
| 32 | §11 a FENCE and a CBO are never the same VSQ entry; addressless ops VSQ-only | APPLIED | PSQ:25, 130, 200 |
| 33 | §11 CBO drain beat issues the maintenance action | APPLIED | PSQ:187 |
| 34 | §11 Store admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, credits read at the admission edge | APPLIED | PSQ:16, 39, 122 |
| 35 | §11 cflow translate Nack = entry-driven retry (entry keeps its mark and drives re-translation) | APPLIED | PSQ:130, 237 |
| 36 | §11 `fu_early_complete` entry-deduped compensation | **N/A** | No PSQ site — StoreUnit/LoadUnit mechanism (PSQ:9 lists no site) |
| 37 | §11 credit-metered sizing `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum`; `LRQ ≥ MaxFlowNum`; `MB ≥ 8` | APPLIED (PSQ term) | PSQ:16, 85; Block:233 |
| 38 | §12 R2 PSQ **owns** `free_credits`, init `PSQSize + ORBSize` | APPLIED | PSQ:85, 124 |
| 39 | §12 R2 the parent's `state_psq_credits` FF is DELETED; combin. read | APPLIED | PSQ:124 |
| 40 | §12 R2 exactly four mutators, all PSQ-side; the list is exhaustive | APPLIED | PSQ:85, 124 |
| 41 | §12 R2/§20 M2 the reservation key is `vsq_id`; the PSQ latches it at the admission edge | APPLIED | PSQ:39, 69, 122 |
| 42 | §12 R4 VSQ RETIRE vs FREE/DEALLOC are two named events; §3.5's pop clears the ctrl; the dealloc is the settling event | APPLIED | PSQ:57, 192, 196 |
| 43 | §12 R4 nothing says "clear `allocated` at retire" | APPLIED | `grep 'clear .allocated. at retire'` = 0; PSQ:57 |
| 44 | §13 R5/§14 the store's RAW check fires when the store enters the PSQ (STA s1 / promotion / the G-1 deferred site) | APPLIED | PSQ:163–165, 212, 241 |
| 45 | §13 R5 a store retires only when cflows PSQ-resident AND the check completed | APPLIED | PSQ:20, 161–165 |
| 46 | §13 I18 visibility hold | APPLIED | PSQ:20, 231 |
| 47 | §13 liveness: ORB cflows cannot drain (no D-Cache interface; drain engine issues for PSQ-resident only) | APPLIED | PSQ:21, 180 |
| 48 | §13 liveness: promotion is the only ORB→memory path | APPLIED | PSQ:180, 210 |
| 49 | §13 liveness: promote-oldest/evict-youngest keeps the PSQ holding the oldest; monotone, no deadlock | **PARTIAL** | PSQ:21, 206–207 — the proof is written, but its load-bearing selector is undefined (R-4) and the ORB-full case is unruled (R-6) |
| 50 | §13 liveness: the starter is guaranteed (the PSQ fills before the ORB overflows) | **PARTIAL** | PSQ:21 — stated, but it bounds cflow parking only, not ORB **occupancy** (data-only entries), which is exactly what can pre-fill the ORB (R-6) |
| 51 | §14 G-1 the third RAW fire site at §3.9's fresh epoch-stamped result, tagged with the new epoch | APPLIED | PSQ:241 |
| 52 | §14 G-1 fire **once per (cflow, epoch)**, **replacing** the pre-TLBI slot | **PARTIAL** | PSQ:241, 244 — "once per (cflow, epoch)" stated; the replacement's identifying state is unstated (R-7) |
| 53 | §14 G-1 the fact = "reached its outcome **or is vacuous**" (`has_exception`/NC carve-out) | APPLIED | PSQ:52, 165 |
| 54 | §20 M1 the carve-out is scoped **at-or-after-STA** | APPLIED | PSQ:77, 167, 231 |
| 55 | §14 G-1's AMENDMENT: the PSQ/RAW age compare is **re-keyed on `vsq_id`**, stated in both files | APPLIED | PSQ:241, 243; RAW:22, 76, 110 |
| 56 | §14 G-3 `retire_ready` = the oldest VSQ entry **live** and not yet (all cflows PSQ-resident ∧ check-complete) | APPLIED | PSQ:52, 230 |
| 57 | §14 G-3 AMD the settled escape: a drained/freed/retired entry SETTLED and leaves the set | APPLIED | PSQ:174, 230 |
| 58 | §14 G-3 AMD the escape stated in PSQ §3.4 **and** §3.8; a single home for "drained ⇒ freed" | APPLIED | PSQ:174, 230; home named at PSQ:174 |
| 59 | §14 F1-B the fire is once per (cflow, epoch) uniformly; a **re-fire on re-promotion is required** | APPLIED | PSQ:13, 212 |
| 60 | §14 F1-B the fact is "the **current epoch's** check has completed", not a sticky per-slot bit | APPLIED | PSQ:212 |
| 61 | §14 F1-B the PSQ **clears the old-epoch fact when the epoch advances** | **MISSING** | PSQ:212 asserts the clear; no carrier exists for the fact to clear (R-2) |
| 62 | §14 G-8 `C_SMF` wake = `is_not_before(drain, block_ref) ∨ is_not_before(visibility, block_ref)`; promotion advances the frontier; phantom `promoted()` deleted | APPLIED | PSQ:154; `grep 'promoted()'` = 0 |
| 63 | §14 G-9 an ORB data-only entry takes **no new decrement**; credit accounted at STA; §3.0's four mutators stays exhaustive; the two "and its credit" clauses deleted | APPLIED | PSQ:85, 126, 138 |
| 64 | §14 G-10 superseded by §15 R1; `redirect_clean`'s payload = `(tid, boundary_vsq_id)`, no `credit_return` field | APPLIED | PSQ:44, 220, 311 |
| 65 | §16 g-P5 the drain pop fires `uop_drained(tid, vsq_id)` — the same event that frees the credit + advances the drain frontier; an event edge | APPLIED | PSQ:57, 192 |
| 66 | §16 g-PE `reader_guard` is PSQ-internal, set/cleared here, no publication | APPLIED | PSQ:88 |
| 67 | §16 g-PE a translate/D-Cache response matches by the ADR-0022 tag whose `idx` is the VSQ id (swap-invariant); epoch = generation; the guard covers the same-cycle race | APPLIED | PSQ:88, 216 |
| 68 | §17 g-17 the ORB data-only free rule is two-event (STA-consumed or squash), confirmed + its test | APPLIED | PSQ:138, 284, 351 |
| 69 | §17 g-2/§20 `ORBSize = PSQSize/4`; the formula governs the size | APPLIED | PSQ:27, 86, 343 |
| 70 | §20 the liveness bound is the per-uop `PSQCredits ≥ MaxFlowNum, not "absorb one uop's over-reservation"; no surviving "holds at every tier" claim | **CONTRADICTED** | PSQ:343 (R-3) |
| 71 | §20 §2.3's independence claim names the **rationale**, not the number | **CONTRADICTED** | PSQ:86 (R-8) |
| 72 | §20 M6 `write_addr` is per-cflow: one slot per call, bound `≤ storeAddrPorts + VStoreAddrPorts` | APPLIED | PSQ:40, 132 |
| 73 | §20 M6(a) the credit release fires once, at the allocation-beginning call | APPLIED | PSQ:40, 122, 130 |
| 74 | §20 M6(b) `sta_nsLsElem[vsq_id]` latched on the first call | APPLIED | PSQ:40, 75, 130 |
| 75 | §20 M6(c) the `[g-19]` structure-qualified return is one id per call | APPLIED | PSQ:40, 132 |
| 76 | §20 M6(d) a uop occupies its STA pipeline for `psLsElem` cycles | APPLIED | PSQ:40, 132, 249 |
| 77 | §20 M6 `PSQ:122`'s `[g-5-adjacent]` paragraph STRUCK (now at :134) | APPLIED | PSQ:134 |
| 78 | §20 M6 `g-5a`'s record (now :344) points to M6 | APPLIED | PSQ:344 |
| 79 | §20 M1 the PSQ sets **`sta_done`** on the VSQ entry at the `write_addr` edge; both retire facts read false until set | APPLIED | PSQ:77, 130, 164–165 |
| 80 | §20 M1 homes PSQ §3.1/§3.4/§3.8 (ADR writes "§3.1a") | **PARTIAL** | PSQ:130, 163–168, 224–231; the ADR's/header's "§3.1a" is dangling (S3-1) |
| 81 | §20 M1 the settled escape is not conflated with the `sta_done` conjunct (pre-STA HOLDS vs drained LEAVES) | APPLIED | PSQ:171, 174, 230 |
| 82 | §20 M2 `reserve_credits` keyed by `vsq_id`, payload `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` | APPLIED | PSQ:39, 122 |
| 83 | §20 M2 the PSQ latches the reservation at the admission edge; the single `free_credits` owner stands | APPLIED | PSQ:69, 124 |
| 84 | §20 M3 a zero-cflow placeholder's free is the VSQ's retire-edge **second** trigger; `uop_drained` not overloaded; the PSQ declares nothing | APPLIED | PSQ:196, 319 |
| 85 | §20 the entry ctrl gains **`xlate_epoch`**, written by `write_addr`, read by §3.9 | APPLIED | PSQ:107, 237, 249 |
| 86 | §20 the PSQ **exports** `stale_count[tid]`/`has_stale[tid]` | APPLIED | PSQ:54, 244 |
| 87 | §20 `elem_to_cflow` moves into the PSQ/ORB entry's own data buffer, **per-entry**; sizing 8 B/16 B @128, 48 B/64 B @512 | APPLIED | PSQ:71, 97 — recomputed: 16 indices × 4 b = 8 B @128; 64 × 6 b = 48 B @512. **Arithmetic holds** |
| 88 | §20 the STD routing loop reads only its own entry's set (no VSQ-link-head indirection) | APPLIED | PSQ:71, 138 |
| 89 | §20 the ORB data-only entry takes no credit (re-affirmed) | APPLIED | PSQ:126 |
| 90 | §15 R1 the PSQ computes the whole cancel return (pre-STA = full `nsLsElem`; STA'd = `+1`/entry on the normal free) | APPLIED | PSQ:220 |
| 91 | §15 R1 + §20 M2 the pre-STA term is keyed from the admission-edge record | APPLIED | PSQ:69, 220 |
| 92 | §18 g-store-pc-carrier the PSQ-side fires present `vsq_id`; the PSQ carries no `pc`/`rob_idx` | APPLIED | PSQ:241; `grep -c pc` = 0, `rob_idx` only in the absence statements |
| 93 | §19 g-7 the PSQ §1.2/§8 carries the `bc_free_sq_entries` publishing side | APPLIED | PSQ:55, 192, 349 |
| 94 | §15 R4 the UnalignQueue/`uq`/`uq_pending`/`xhold` are DELETED (tombstones only) | APPLIED | `grep -i 'unalignqueue\|uq_pending\|xhold'` → only tombstones (PSQ:19, 114, 116, 266, 293) |
| 95 | §15 R4 a cross-line scalar store is two ordinary cflows, each with its own PA + `memoryType`; `nsLsElem = 2` per scalar store | APPLIED | PSQ:16, 19, 94, 186 |
| 96 | §14 G-2 `StoreToDCacheReq` gains a `VLENB`-wide beat + per-byte bank map | APPLIED | PSQ:61, 185 |
| 97 | §20 M5 the store-side `is_frag1` is the cross-line LINE INDEX | **CONTRADICTED** | PSQ:61, 237, 266 (R-1) |
| 98 | §2/§5 `ORBSize = PSQSize/4` sized to the dispatch→STA window, not to absorption | **CONTRADICTED** | PSQ:86, 343 (R-3, R-8) |
| 99 | §8 Open Items: nothing presents a ruled flag as live-open | APPLIED | PSQ:341–357 — all entries tombstoned CLOSED (one unnamed residual noted at :355, S3-9) |
| 100 | Fixpoint/cycle-freedom: every walk bounded with a stated stop condition + resume state | APPLIED | PSQ:226 (the frontier walk, ≤ `VSQSize`, pointer as resume state), :260 |
| 101 | Producer/consumer seams for every call the PSQ introduces | **PARTIAL** | `redirect_clean`/`write_addr`/`forward_query`/`set_can_wb`/`mark_stale`/`entry_ctrl`/`stale_count` all have both ends (PSQ:39–55); `translate_req`'s attribute is correct (`W4b`, PSQ:61/243). Gaps: R-6 (ORB-full has no producer-side rule) and R-7 (the replacement slot) |

### Credit-conservation traces (verified, no defect)

- **aligned scalar:** `−2` (admission) `+1` (STA, `nsLsElem − psLsElem = 2 − 1`) `+1` (one drain pop) = **0** — PSQ:122 agrees.
- **line-crossing scalar:** `−2`, `+0` (psLsElem = 2), `+1 +1` (two pops) = **0** — PSQ:122, 192.
- **squash pre-STA:** `−2` (admission) then `+2` from `nsLsElem_resv[vsq_id]` = **0** — PSQ:69, 220.
- **squash mid-allocation (after call 1 of 2):** `−2`, `+1` (release already fired on the first call), `+1` (the one allocated entry freed) = **0**; the never-allocated second entry contributes no pop. **Conserving.** — PSQ:220, 132.
- **early-STD uop:** admission `−2`, STA `+1`, one pop `+1` = **0**; the ORB data-only entry moves no credit (§14 G-9). — PSQ:126, 138.

The four-mutator invariant **is** conserving on every path I could construct; the R-9 finding is about the *sibling's* per-event assertion form, not about PSQ arithmetic.

## 6. Flags for the architect (spec gaps, open decisions)

1. **R-2's carrier (S1)** is the set's central liveness gate missing its state. Decide the home and shape of the `raw_check_complete` result (per-entry bit + fired-epoch, or per-uop) — and whether the 3-cycle P0–P3 settle is modelled as a counter or as a "the fire is the fact" simplification. This is a **mechanism** decision, not an edit.
2. **R-6 (ORB full)** has no home in the ADR at all: every existing admission rule is credit/VSQ/NSQ-based. Either the ORB gains an admission conjunct (a new mechanism, and `bc_free_sq_entries`/NSQ back-pressure would need to know) or the STD accept gains a stall-and-hold rule. Needs a ruling.
3. **ADR §20 M1's "PSQ §3.1a"** should be corrected to "PSQ §3.1" in the ADR (its home list), so the corrected home list does not re-seed the dangling cite the PSQ header still carries (S3-1).
4. **R-9's invariant form** — the LQSupport per-event equality should be restated set-wide as a lifetime drift bound; it currently contradicts the PSQ's admission/STA split that M2/M6 depend on.
5. **`§14 G-3 AMD`'s "single home of the drained⇒freed fact"** is named at PSQ:174 as "the VSQ's FREE/DEALLOC (R4, VSQ §3.2 #1a)" while §3.5 (:192) makes the PSQ's pop the producer — consistent, but the architect may want the single home spelled as one sentence in Block §0 so a future pass does not re-derive it in a third place.

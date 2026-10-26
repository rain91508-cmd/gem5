# LSQv2 Spec Set — Independent Comprehensive Review (2026-10-26)

**Scope reviewed (spec text only):** the 15-file LSQv2 spec set under `src/cpu/pyo3/docs/block_spec_cl/` —
`LSQv2_Block_Spec.md` (893 L, ~417 KB) plus the 13 sub-block specs and `LSQv2_TestbenchInjection_Spec.md`.

**Independence statement:** this review was produced without reading any other reviewer's report in
`docs/reviews/` (folder contents were listed only to avoid filename collision). No adjudication files,
responses, consolidation reports, or fix logs were consulted. Findings derive solely from the spec text
as of HEAD (branch `pycpu`, spec files dated 2026-10-26 06:32).

**Method:** the main agent read `LSQv2_Block_Spec.md` front-to-back, read the Parent, PSQ, VSQ,
LoadUnit, LRQ, VectorLSQ, VLQ, RAR, StoreSet, LQSupport, TestbenchInjection, StoreUnit (§0–§1/§3
portions) and MergeBuffer (interface-level) specs, and then ran set-wide consistency greps
(residue symbols, W-row citations, positional line refs, restatement counts, strikethrough density).
ADR 0043 itself was **not** opened; rulings were assessed as applied in the spec text — which is the
correct frame for a self-containment review, and is itself one of the findings (§6.4 below).

**Review questions:** Is the spec set (a) consistent, (b) clear, (c) self-contained, (d) logically
coherent, and are there (e) duplicated specifications or (f) redundant/very-similar functionality
that should be merged?

---

## 1. Verdict (summary)

| Dimension | Verdict | Basis |
|---|---|---|
| Logical coherence of the core design | **Sound** | The credit/ORB/NSQ/frontier architecture, the `sta_done` vacuity fix, mark-and-drain squash, per-cflow LRQ/PSQ symmetry, and the RAW three-fire-site closure are internally coherent and deadlock-argued at each level. The invariant layer (§0 I1–I20) holds together. |
| Consistency across files | **Good but broken in ~12 places** | Several rulings (SQ-Q19 record elimination, C-D03, C-D02/G-55, §14 G-8/BLK-01 split, SQ-Q13 per-owner, C-D08 SEW) were propagated to only a subset of the files that restate them. §3 below lists every concrete contradiction found, with evidence. |
| Clarity | **Weak** | Normative cells run 1–5 KB with 4-deep nested supersession strikethrough; amendment blockquotes interrupt normative lists; ≥40 positional `File:NNN` references, several already verifiably drifted. §4. |
| Self-containment | **Largely met, 6 violations** | The "every rule stated here or in one of the 14 sibling specs" claim is structurally right, but some normative anchors live outside the set (a `docs/reviews/` numbers file that Block §7 simultaneously disowns; unwritten ReadOperand/WriteBack producer obligations; the DTLBProbeCL addendum; a cited Parent §5 sentence that Parent §5 records as replaced). §5. |
| Duplication / redundancy | **Severe** | The set-wide discipline is "cite-first, don't restate", but the hub itself restates the admission conjunction ≥10×, the `sta_done` vacuity argument ≥10×, the ORBSize reconciliation ≥6×, the `is_frag1` C-C23 strike ≥12×; Block §8 and every sub-spec §7 re-narrate the normative body. Several genuine design-level near-duplicates exist and are *ruled* kept (§6). |

The set is **not yet ready to be certified "consistent"** — not because the architecture is wrong, but
because the supersession mechanics (strikethrough-in-place) that maintain its history have themselves
become the main source of divergence: a rule edited in its "home" file silently contradicts the
restatements the same discipline forbids but that exist anyway.

---

## 2. HIGH findings — direct contradictions and normative residue

**H-1. SQ-Q19 (`ls_insts` elimination) propagated to only ~half the set; one file contradicts Block on the load admission test.**
SQ-Q19 (2026-10-22) eliminated the per-instruction `ls_insts[]` record (aligned it to the IQ entry) and deleted the `ls_insts_free` admission conjunct (Block §2.2 "SQ shared-queue restatement"; Parent §3.1 #2 load bullet: "the two-term load gate … no `ls_insts` term remains"). Residue that still treats the record as a live LSQ structure:
- `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:90` — §3.1 #1 states the load admission **additionally includes "the `ls_insts_free` term"**, citing "Block §0 I1/§2.2" — Block has deleted exactly that conjunct. This is a load-admission predicate mismatch between Block/Parent and VLQ, i.e. a functional, not editorial, contradiction.
- `LSQv2_TestbenchInjection_Spec.md:24, 84, 189` — §0 asserts the stub's `test_uop_record_free` "asserts the `ls_insts[]` record slot is released"; §3 calls `nsLsElem` "the one the `ls_insts[]` record deliberately omits"; §6's `test_empty_participation_uop.py` frees "the `ls_insts[]` record … + VLQ entry + MB slot".
- `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:210` — §7 R2 row: "the entry and the VectorLSQ instruction record (`ls_insts[]`, ADR §20) leak".
- `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:84` — §2 `uop_idx` row: the record "is now the per-INSTRUCTION `ls_insts[rob_idx]`" (omits the SQ-Q19 elimination in the same cell that mentions the per-uop move).
- `LSQv2_StoreUnit_SubBlock_Spec.md:20` (§0) and `LSQv2_LoadQueueReplay_SubBlock_Spec.md:231` (§6) — carry `ls_insts[]` as the live record in frozen-decision/test text (StoreUnit §1.1's row does carry the correction; §0 does not).
- `LSQv2_Block_Spec.md:613` (§6.4a step 2) — "**The uop record frees when its STA completion ∧ its STD trigger delivered** — C1-2's store-side statement (§2.6)" and "the load-side record frees at `execute_vec_load` accept — ADR §14 G-11, §2.6": normative flow text asserting a record free that §2.6 itself opens by declaring the record non-existent ("SUPERSEDED by SQ-Q19 … the per-instruction record these conditions freed no longer exists"). Block §8 compounds it: line 854's right cell cites "**§2.2's `ls_insts[]` row** (the new record … exact value left open)" — no such row exists in §2.2 (deleted per line 219); line 772 cites "the `LsInstEntries` row = `ceil((VectorLsIqSize + NSQSize) / 2)`" — no `LsInstEntries` row exists anywhere; line 857 names "`ls_insts[]` machinery's mechanism home … VectorLSQ §0/§2/…" — VectorLSQ §2 is now an iq-idx latch row.
**Fix:** sweep `ls_insts`/`LsInstEntries`/`ls_insts_free` through all 15 files; correct VLQ §3.1 #1 first (admission terms), Block §6.4a step 2, Block §8 rows, TB §0/§3/§6, VSQ §2, StoreUnit §0, LRQ §6.

**H-2. `reserve_credits` per-cycle bound: `≤ 2` pairs vs `≤ StoreInsertPorts` (4) — inconsistent in three files, including internally within PSQ.**
The ruled draw-rate is 2 (ADR §20 G-55 / C-D02): Parent W1f "(tid, [(vsq_id, nsLsElem)] ≤ 2) — two at the ruled draw-rate width"; PSQ §1.1 "≤ 2"; VSQ §1.1/§5 and Block §8 §15-R1 row (line 758) and Block §7 G-27 bullet ("{16,2,2,2} drawn over two cycles") all say 2. But **Block §2.6** (line 291) states the payload as `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` and **PSQ §3.0** (line 160) also writes `≤ StoreInsertPorts` *while citing §1.1*, which says `≤ 2`. A worst-case bundle test written against the §2.6 form would drive 4 pairs/cycle and violate the Parent/PSQ §1.1 bound.
**Fix:** make §2.6 and PSQ §3.0 state `≤ 2` (or `min(StoreInsertPorts, 2)` with the ruling cite).

**H-3. `alloc_tlb_txn` is simultaneously "not a parent W-row" and parent row W27.**
Block §3.1's `alloc_tlb_txn` census row (line 330) says: "**NOT a Parent W-row:** §20 G-19 rejects a new parent W-row for this edge; the edge is the StoreUnit→PSQ internal callee". Parent §1.2b created **W27** (`alloc_tlb_txn`, StoreUnit STA s0 → PSQ) for exactly this edge (C-E31 addition, in the 45-row census, asserted by `test_wrow_census.py`). PSQ §1.1's own row cites the caller as "StoreUnit STA s0 (W4 — the `write_addr` family)" — a third attribution. Additionally, housing this internal edge inside §3.1 contradicts the §3.1/§3.6 division-of-labor note (line 307): "§3.1 is the frozen external contract (the sole contract home)".
**Fix:** rewrite the Block §3.1 row to match W27 (or move the row to §3.6 and cite W27); fix PSQ §1.1's "(W4)" cite.

**H-4. Does anything in `C_ST` wait on `st_addr_ready`? Block §3.6 says yes; Parent §3.4 says no.**
Block §3.6 per-frontier consumer restatement (line 457): "`st_addr_ready` → **`C_MA`** … **and `C_ST`'s residual address-visible half**". Parent §3.4 `st_addr_ready_frontier` row (line 201): struck "`C_ST`/`C_SMF`/AMO-DRAIN sites` … **(BLK-01 SPLIT, Block §0: those gates do NOT wait on this frontier** … this frontier's gate consumer is `C_MA` alone)". Block §0 I17 itself lists only `C_MA → st_addr_ready`. The publication table's consumer sets are supposed to be identical ("restated here so sweep (e) has the real edges") — they are not.
**Fix:** delete the "C_ST residual" from Block §3.6 or restate Parent's split in I17; pick one.

**H-5. MergeBuffer completion arbitration: "no pending-fire queue" (Block §6.4) vs `state_completion_q` (MergeBuffer §0/§2/§3.2, SQ-Q24).**
Block §6.4 step 4 (line 607, F4-11(f)): "a MergeBuffer completion-arbitration loser **retains `complete_pending`, its `elem_valid` bitmap and its gathered bytes, and re-arbitrates next cycle** … **the slot IS the holding state; no pending-fire queue is introduced** (MergeBuffer carries the rule)". MergeBuffer §0 (line 12, SQ-Q24, 2026-10-22): "for a CLEAN completion **the bitmap-filling beat releases the slot that same cycle and the ONE fire drains later from the pending-completion queue** (§2's `state_completion_q` row, §3.2 #3/#6); a FAULTED slot keeps the fired form". Same test (`test_completion_arbitration.py`) is cited for both. These are opposite mechanisms for where a pending fire lives (slot vs queue) and when the slot frees (after the fire vs at the bitmap-filling beat).
**Fix:** propagate SQ-Q24 into Block §6.4 step 4 (and check §3.5(b) "losing-slot" wording).

**H-6. `vstart = uop_idx·(VLEN/EEW) + elem` survives in four places after C-D08's correction to SEW.**
Block §6.4a step 5 and §8 g-13 row: SEW. VSQ §3.2 #3 corrected (C-D08 amendment, line 150, "here and in the §8 `g-13` row", per §20 G-60 element-unit ruling). Still EEW: **VSQ §3.5 (line 210)**, **VSQ §6 `test_r2_r3.py` (line 273, "golden vectors")**, **VSQ §8 [g-13] tombstone (line 342)** and **[fault-carrier] (line 352)**. Since `vl`/`vstart` are SEW-unit element indices (G-60, MB §2), the store-side uop-range term is `VLEN/SEW` (MB uses SEW everywhere). A golden-vector test written from the EEW line is wrong for every `EEW ≠ SEW` fault.
**Fix:** 4 replacements in VSQ; add `SEW` to the C-D08 propagation list.

**H-7. "subsumes addr-ready" — struck by C-E07, still live in two normative sites.**
Block §0 `visibility` row (line 60): "**Guard — do not merge the two predicates**" + C-E07 amendment striking "subsumes". But **Block §4 row 7** (line 490) describes RAW as "the registration/release keyed on the `visibility` condition (§13 R5 — **subsumes addr-ready**)", and **PSQ §3.8** (line 286): "The addr-ready condition **is subsumed** by the visibility condition for the RAW consumer (§13 R5 states them as one condition there …)". Parent §3.4 carries the strike correctly. The C-E07 pass fixed the §0 rows and Parent but not the map row or PSQ §3.8.
**Fix:** reword both to "covers/stronger-than".

**H-8. ORB liveness kept-entry: "global minimum" (Block §0, VSQ) vs per-owner minimum (PSQ §0/§3.6, Parent §3.4, Block §6.4a step 4, Block §8 line 797 — SQ-Q13).**
Block §0 ORB row (line 66): "keeps **the global minimum — the single oldest in-flight cflow — PSQ-resident**" (with the per-owner exchange note 3 sentences later in the same row); VSQ §0 bullet (d) (line 20), VSQ §6 preamble (line 265), VSQ §7 §13 row (line 302) likewise say "global minimum". PSQ §0's dedicated liveness bullet (line 27) is explicit: per-owner, read per owner, and "the PSQ can hold an entry younger than one still in the ORB". At `MaxThreads > 1` the two phrasings differ in which entries may be stranded; with `MaxThreads = 1` they coincide, which is presumably why it survived. Same file-internal inconsistency pattern as H-9/H-10.
**Fix:** replace "global minimum" with "per-owner minimum" at the four sites (or state once that at `MaxThreads = 1` they coincide, and per-owner is the normative form).

**H-9. ORBSize liveness: "the **only** liveness constraint" was struck (C-D03), still asserted twice, and the numeric illustrations conflate the two bounds.**
Block §2.6 first bullet amendment (line 278): "**'ONLY' is struck** — the dispatch-bundle bound strictly dominates". Yet: **Block §8 ORB-reconciliation row** (line 850): "§2.6 (the per-uop `PSQCredits ≥ MaxFlowNum` **named as the only liveness constraint** — parity 80 ≥ **22**, minimal 24 ≥ 22)" — the 22 is the bundle bound's threshold, so the cell names one constraint and checks it against the other's number; **PSQ §8 [g-2]** (line 423): "The **only** liveness constraint is §2.6's per-uop `PSQCredits ≥ MaxFlowNum`, and it holds at every tier (parity 80 ≥ 16; minimal 24 ≥ 22 …)" — same threshold conflation. §2.2's ORB row and tier note also mix "(parity 80 ≥ 22; minimal 24 ≥ 22)" into a sentence listing *both* bounds. The reconciliation of `ORBSize = PSQSize/4` vs "independent" vs "absorb ≤ MaxFlowNum" is otherwise consistent — but it is narrated in full **six** times (§2.2 row, §2.2 tier row, §2.2 tier note, §2.6 bullet 1, §2.6 bullet 5, §8 row, PSQ §8) with slightly different claims each time; §2.6 bullet 5 (line 286) says "the liveness constraint … **below**" while its own per-uop statement is **above** it.
**Fix:** keep the §2.6 pair as the single reconciliation home; reduce the rest to cites; fix "only" ×2 and "80 ≥ 22"-style threshold mixing.

**H-10. The zero-participation store's release edge and `sta_nsLsElem` latch contradict §0's latch rule.**
Block §0 `PSQCredits` row (line 47): "`sta_nsLsElem[vsq_id]` … latched **on the first call for that uop** (`write_addr`)"; Block §0 `sta_done` row says `sta_done` is "`write_addr`-set, else clear". For the zero-participation store (never calls `write_addr`), Block §7 G-12/G-22 bullet (line 653) and PSQ §3.0 (line 162) latch `sta_nsLsElem := nsLsElem` and `psLsElem_latched := 0` **at the `set_executed` coalesce edge** — a third edge not in §0's description, and the reason PSQ §3.7 adds "the branch key is `sta_nsLsElem` being written, **not** `sta_done`" (G-12, line 171/177), which itself qualifies the §0/§3.4 wording that `sta_done` is the STA-status key. Nothing numerically contradictory — but the *definition* of "reached STA" now has two carriers and §0's rows describe only one. Same family: Block §0 `drained` row (line 59) says "Definition: PSQ §3.5" while the frontier fold is PSQ §3.8; Block claims `data_ready`'s "Definition: PSQ §3.8 (cited, not restated)" but PSQ §3.8 defers the fifth fold to §1.2 — cited-definition homes that do not point where the definition lives.

**H-11. The not-yet-STA'd cancel-credit payment rides an edge the routing home does not list.**
PSQ §3.7 (line 273): the not-yet-STA'd arm "**PAYS on the VSQ's FREE/DEALLOC edge (the existing `free_store(tid, vsq_id)` row, W-8b)** … the `nsLsElem_resv` record is read at that edge"; VSQ §3.2 (line 156, C-E22(a)): "the PSQ's sole edge consumption is PSQ §3.7's not-yet-STA'd credit payment". But Parent §3.2 order 8b (line 181) — the fan-out home for that event — lists exactly three consumers of `uop_drained` (VSQ dealloc, order-8b StoreSet `free_store`, drain frontier) and names **no PSQ listener**; PSQ §1.1's own free_store pseudo-row (line 57) says "the listener is StoreSetCL's `free_store`". The PSQ's payment edge exists only in two of the three files that must wire it.
**Fix:** add the PSQ listener to Parent order 8b (or give it its own W-leg like W19's second-listener treatment).

**H-12. `vstart > vl` is simultaneously "legal RVV" and "unreachable — admission raise".**
VectorLSQ §2 R2 (line 97) and TB §6 (line 189): C-F05 narrowed the vacuous cases to `vstart == vl` / `vl = 0`, "`vstart > vl` … unreachable past the Block §3.5(a) #4 admission raise". Block §0 `drained` row, Block §7 G-12 bullet, PSQ §3.8, VSQ §3.2 all still write "`vl = 0` / `vstart ≥ vl` — **legal RVV**", i.e. assert legality of the raising case. VectorLSQ §6 R6 note (line 103) compounds the ≥-family confusion elsewhere: a store `SEGMENT ∧ nf = 0` hard-raises while the payload row says "`nf = 0` = non-segment" — that pair is *deliberate* and well documented; the `vstart` pair is drift.
**Fix:** one global substitution "`vstart ≥ vl`" → "`vstart == vl` (or `vl = 0`)" outside raise contexts, or state the raise as applying only to the LSQ-facing contract and permit ≥ as shorthand — say which.

**H-13. StoreSet §2 contradicts itself and cites a Parent sentence Parent §5 records as replaced.**
`state_ssit` row: "**ONE shared table** — tid folded into the hash; no per-thread partition is reserved" (SQ-Q28); `state_lfst`: shared, owner-tid field; but `state_storeList`: "**the array is per-thread** — the parent's per-thread partitioning rule is **unchanged** (Parent §5 — 'Per-thread partitioning of all structures follows the v1 model'…)" and "all **four** of this block's per-tid structures are indexed by the caller's tid first". Parent §5 (line 290) replaced exactly that quoted rule ("this replaces the former v1-model sentence — per-thread partitioning of all structures no longer holds"). One block now holds: two shared tables + one "per-thread" table + a blanket per-tid claim, citing deleted authority.
**Fix:** decide storeList's partitioning under the SQ scope and rewrite §2's three cells; the §3.4 #1 walk predicate must match.

**H-14. W-row citations are systemically stale — the mechanism Gate 2's own tool exists to catch, and the gate is self-declared not green.**
Parent §1.2b declares "**there is NO bare `W1`**; a table or index that lists a bare `W1` … is a defect", and `test_wrow_census.py` asserts 45 rows. Yet bare `(W1)` is cited as the caller row in Block (1), PSQ (3×: header wiring row "W1/W3/W4/W10/W11/W13/W16/W17", §1.1 `reserve_credits`, §3.0), VSQ (header "W1/W12/W13/W17", §1.1 `enq_alloc`), StoreSet (§0 line 20, §1.1 ×2), VLQ (§1.1), MergeBuffer, VectorLSQ (§1.1; the parent row is W1e), LRQ §0 line 32 ("W6 row" where the parent has only W6a/W6b). Header wiring lists are incomplete too: PSQ's list omits W4a/W4b/W19/W24/W27 (all edges PSQ declares or consumes); VSQ's omits W20; LoadUnit's ("W2/W3/W5/W6b/W8/W11/W16") omits W6a/W18/W23/W25/W26/W28/W29/W32; LRQ's omits W25/W29. RAW §1.1 still attributes all three `store_addr_writeback` sites to W4 after the §20 W4b reconciliation. Parent §7's own delta says "W1a–W1f, W2–W24 wiring table" (6-way W1 split, no W25–W32) against its 45-row census. Block §7's Gate-2 status note admits `wrow_census` is not green and that `W19b` is "UNRESOLVED both before and after this pass (no Block port row matches the method it names)".

**H-15. Positional line-number references are used as normative pointers and several already drift.**
The set cites other files' rules by line number: `Block:709` (Block §7 parity-suite note; the Q-8 window it names is at line 714 — **drifted**), the §0 C-E24 banner's "stated at :89 / :672" (I8 is at :93; the Gate-2 note at :679 — **both drifted**), `Block:383` (Parent W21 "Block:383 — g-L15's ruling"; the g-L15 carrier ruling is at :429–:433/:461 — **drifted**), `Block:60/:62` (line-internal, currently right), `Parent:25`, `PSQ:60`, `LoadUnit:79`, `RAW:37/RAR:35` (a corrected pair — of an earlier RAW:34/RAR:32), `StoreSetCL:29→:30`, `LRQ :679` (C-I06: "not locatable — no action"), `Rename_Block_Spec.md:334`, `params.py:125`, `conftest.py:209-219`, parent's `W4:76 vs W4a:97/W4b:98`. These all silently rot on the next edit; several already have. The `LRQ §3.10` / `RAR §110` phantom cites show the set knows how to fix *section* phantoms — the same hygiene has not been applied to line-number pointers.

**H-16. Smaller but real:**
(a) LRQ §3.5's heading "Squash (uop-granular)" — body and Block §6.6 are instruction-granular (G-38); §0 line 32's "W13 (order 5): squash **frees** flushed entries" predates G-42's mark semantics that §1.1/§3.5 now state.
(b) Block §2 line 167's "`commitWidth` is configurable (G-57)" is unreconciled with VSQ §3.2 #1b's retire-walk bound "one `commit_stores` serves **ONE** ROB-head instruction ⇒ ≤ `uopNum_max`/call" and the dealloc trigger-(b) bound — at `commitWidth > 1` both bounds are understated (Block W12's "≥ store retire number per cycle, configurable" already concedes multi-instruction commits).
(c) Block §3.1's status row lists `stale_count[tid]` as "(LRQ §1.3 export…)" while PSQ §1.2 now carries the store-half export too — the §3.1 row cites only the LRQ half (Parent §1.2a mesh row carries both; the frozen-table row lags).
(d) Block §3.1 `dcache_va_probe_req` row gives `VAProbeReq(tag, vaddr, memory_type)` with the type "don't-care (B5)" while §3.4 says the DTLBProbeCL "live VA form carries no type" — don't-care-field vs no-field should be stated once.
(e) `iq_completion_port_width` appears in §3.1's `fu_real_complete` row as "parameter, **value TBD**" with no §2 row and no declared owner (contrast `VectorLsIqSize`, which §2.2 explicitly declares IQ-sourced); §7 line 695 still calls it "the open §2.2 parameterization item" though §2.2 records the item as closed/declared-elsewhere. §2's "single source of every constant" claim (§2.2 note, "no LSQv2_* spec may define a local capacity") has this and `P0Slots` (RAW §2 defines `P0Slots` as a derived sum of Block ports; used as a capacity parameter in PSQ §3.6/RAW/Parent W4/W4b; swept by nothing — §7 sweep (c) checks only `XIdxW` symbols) as the two holes.
(f) Block §3.1's `insert_load` frozen row carries `sq_idx` (the AMO pair position at dispatch) with no gloss at the row; §3.6's first bullet and Parent §3.7 supply it — a first-time reader meets an undefined key on a frozen signature.
(g) `has_stale` aggregation: LoadUnit §1.2's OR is "in-flight pass marks AND LRQ entry marks", Block §3.1 status reads row and PSQ §1.2/Parent §1.2a add the PSQ∪ORB half — three partial enumerations of the same OR, each complete only in union.

---

## 3. Consistency items verified CLEAN (in fairness to the set)

The review actively looked for these and found them propagated correctly:
- The two "cleanups by deletion" — `has_mask` → `has_exec_context` (ADR §20) and `amo_rec` elimination (C-C21) — are **consistently** propagated across Block §0/§3.6/§4/§6.3/§7, PSQ, StoreUnit, LoadUnit, Parent, VSQ.
- The seqnum ban (C-A13 scope), `uop_id` law (architectural pair vs record key, `*_id_of()` bridge), `vsq_id` canonical with `sq_idx`/`sq_phys_idx` aliases, `ps_idx`/`orb_idx` separation (H6/C1-8) — coherent set-wide including the `(tid, vsq_id)` re-key.
- The five-frontier count (`data_ready` as fifth) is carried uniformly; the `retire_ready`/`visibility` near-duplication is *explicitly ruled* non-merged (dedupe rejected on the record) at every restatement.
- The four-mutator credit ledger, `free_credits` single ownership, the §20 G-1 residual (`psLsElem_latched − k`), G-42's "credits move with slots", the zero-participation release-as-mutator-2's-second-edge — arithmetic is conserved identically in Block §0/§2.6/§6.2/§6.4a/§7, Parent §3.1/§3.6/order 3, PSQ §2/§3.0/§3.5/§3.7/§6.
- RAW's re-keyed age (`is_after(entries[i].sq_snap, S.vsq_id)`), the `vsq_ref`/`pair_vsq_ref` two-operand design, `None`-as-defined-value registration logic, the P0 same-cycle bypass (G-36), and the site-1/2/3 merge-census arithmetic (`(storeAddrPorts+VStoreAddrPorts) + DcacheWritePorts + DeferredFirePorts = 5 = P0Slots`) agree across RAW/PSQ/Parent/Block.
- LRQ's 9-cause set, wake equations (incl. G-11's `C_FF → data_ready`, G-8's `C_SMF` promote-or-drain, G-33's `LQIdW` compares, G-10's mark-re-arm/tag), the `scheduled`/`pass_in_flight` pair, G-16's slot hold, G-48's VLQ twin, the breaker (`kind=breaker`, G-59/G-63) — coherent with Block and Parent.
- RAR's `deq_not_block` at `LQIdW`, staged-query split (G-37), `rar_full ≥ 2×LoadPorts`, `rar_reg` deletion (g-L13) with RAR as the normative carrier — all three files agree.
- The frozen-port baseline vs v2-contract split (C-E28), `predicated`/`squashed` vestigiality (Gap-1), `ssid`/`storeSetHit` shrink, `updateLFST → mark_store_addr_ready`, `mdp_wakeup(tid, vsq_ids)` (`sq_idxs`/`wakeup` phantom names retired), `bc_contribution`/`set_can_wb` spellings — no live pre-ruling spelling found.
- `ByteMaskW` retirement, `bank_map`/`LQIdxW` naming (L4) — live text complies (residue only inside strike notes, as §7 (d) admits).
- The two replay kinds (live-entry stored-address replay vs nuke squash+refetch) — identical doctrine at Block §3.5(a)/§6.1/§6.4, LoadUnit §0/§3.5, LRQ §3.2a/§3.5, RAW §3.2, Parent §4.2.
- `MaxThreads = 1` stated-value closure (S1a), `TidW = 0` degenerate reading, `VSQIdW = n+2` / no-wrap-bit-branch predicate law, ring-distance bound and five-carrier enumeration — Block §0, VSQ §3.3b, PSQ §3.8, LRQ §0/§3.2, RAR §2 agree.
- Gate/flag register hygiene: `[g-21]`/`[g-22]` double-booking, `[g-11]` vs `g-L11`, `§14 G-12` vs `§20 G-12` collisions are *discovered and registered* by the files themselves (§8s) — that specific failure mode is handled better than most.

---

## 4. Clarity assessment

**C-1. Normative text and change history are the same text.** The set's supersession idiom is strikethrough-in-place. Strikethrough-pair counts: Parent 83, Block 74, PSQ 72, MergeBuffer 53, StoreUnit 44, VSQ 38, LoadUnit 36, VLQ 29, LRQ 23, LRQ-adjacent files 2–16. A first reader must parse e.g. LoadUnit §0's `is_frag1` bullet — one bullet carrying three superseded readings of the same bit — or LRQ §3.3, where a struck "no-op" paragraph is *itself* struck by its successor inside the same cell. The struck text is not just historical: it frequently re-states the wrong rule at full detail (a reader who stops at the first clause gets a false rule; several of the §2 findings above are exactly live fragments of such chains that were *not* struck).
**Recommendation:** adopt the pattern Block §8 already uses — normative present tense only; move supersession chains to a per-file `Change log` section (or the existing fixlog docs). Reserve strikethrough for a single "struck → replaced by §X" line.

**C-2. Amendment callouts fragment normative lists.** Block §0's invariant list I1…I20 is interrupted by four "> 2026-10-19 amendment (C-…)" blockquotes *inside* table/list flow (between the `visibility` row and `retire_ready` row, mid-I-list); §2's width table has amendment notes inserted between rows (they render as stray paragraphs mid-table). Same pattern in PSQ §2 (C-D01 note inside the free-list table) and §4's timing table (C-G02 note splits a latency row's cell across a blockquote — the row continues after the quote).
**Recommendation:** hoist amendments out of tables/lists.

**C-3. Cell sizes.** The record holders — Block §0 rows `uop_id`, `is_before`, ORB, NSQ, `st_addr_ready` (2–4 KB each); Block §6.2 step 6, §6.6 (≈5 KB each); PSQ header line 9 (a single ~6 KB "ADRs carried" paragraph); PSQ §3.6's C1-10a note (≈4 KB); Parent §1.2b's census paragraph (≈4 KB) — exceed what a reader can hold as one proposition. Several contain parentheticals three levels deep where the operative conjunct and its provenance argument are in the same sentence.
**Recommendation:** factor each §0 row into `Rule` / `Why` / `History` lines (the rows already contain those three materials, undifferentiated).

**C-4. Terminology and naming drift (set has done well here, but):**
- "commit" (VLQ = completion) vs "retire" — the §0 trap note is excellent; the vocabulary then holds.
- `cflow_hint ≡ tlb_hint` stated twice (Block §2 TlbHintW row, §3.1 dcache row) with the load-side-only caveat carried in only one of the two.
- `violation_req` (LoadUnit §1.2 port row) vs `violation_signal` (Block §3.1, Parent W8) for the LoadUnit→parent RAR presentation — one interface, two names, no reconciliation note (compare the `accept_vec_uop`/route-name reconciliation that VectorLSQ §1.1 does state).
- `dataValid` vs `data_ready` vs retired `st_data_ready_vec`: the disambiguation is stated four times (Block §3.6, §7 sweep (d), Parent §3.4 retired row, LRQ §1.2 row); one canonical note would serve.
- LRQ `enqueue`/`reissue_out`/`reissue rate`: "1/cycle (assumed decision, architect-reversible)" vs the ruled `FlowIssueRate` pacer — distinguished correctly, but the "must not be conflated" sentence appears twice in the same section.

**C-5. Mechanical markdown damage** (renders wrongly, and several sit on the seams of tables that carry bounds):
Block line 252 "…would exceed this census and `DTLBPorts`." (incomplete clause); line 279/286 unbalanced `**` closing a sentence with `).`; line 580 trailing `**` inside bold; line 820 unbalanced paren; LRQ line 44 dangling "…, §1.1's `generation_hold` row)" inside the `generation_alloc` payload cell; LRQ line 46 `write_resolved_addr` row missing its closing table pipe; LRQ line 174 sentence starting lowercase mid-paragraph; Parent line 205 trailing empty cell pipe; PSQ line 296–297 (C-C19 amendment quote interrupts the §3.9 sentence it annotates, leaving "— the write that makes …" dangling).

---

## 5. Self-containment assessment

The declared bar ("every rule … stated here or in one of the 14 sibling/injection specs; a reader needs no v1 spec and no XiangShan source") is **mostly met** — the §0 vocabulary, the width/parameter single-source law, the cite-first homes, and the TB-injection spec's reciprocal producer/consumer lines (C-G13) are genuinely strong practice. Six exceptions, in descending severity:

1. **StoreSet §0 makes a `docs/reviews/` report a normative acceptance baseline** (`review_2026-08-31-lrsc-storeset-effectiveness.md`: "1007 trainings / 3899-3899") — while Block §7's perf-window bullet says "the 2026-08-31 StoreSet acceptance numbers are **not inherited**". The two files must agree: either the numbers are in StoreSet §3.6/Block §7 (self-contained) or they are not a baseline.
2. **Unwritten-producer dependencies (self-acknowledged, still blocking):** §20 G-7/G-8 rows record ReadOperand carrying "0 of 8 vector operand tokens" and WriteBack declaring "no vector sink", with "OWNER + BLOCKING BATCH" assigned — the spec set is implementable only after those sibling edits land; likewise the DTLBProbeCL E2 addendum ("authoring scope-locked", §20 G-6) is a *v1 file* the set depends on for `classify()`/epoch/miss-arm semantics but is not one of the 15 files. The §3.7 "future consequences" pattern handles the deferred items well; the *unwritten sibling text* is a different category the block "self-contained" claim quietly absorbs.
3. `iq_completion_port_width` (TBD, no owner row — §2/H-16(e)); `VectorLsIqSize` ("IQ-configured", declared against IQ §9 — acceptable model, and the *one* row the set handles the right way — but it shows the §2.2 table admits non-owned constants by fiat, so "single source of every constant" is really "single source of every **LSQ-owned** constant" — the header should say so).
4. The ADR-citation load: the specs delegate *decisions* to ADR 0043 §§11–20 (~2,000 ruling-id references across the set) and the Block §0 `is_before` row itself cites "ADR 0042's HW-shape gloss" as a co-definition. A reader without ADR 0043 cannot verify statements like "`ADR §20 G-28` is the live home" — though §3.7's authority order (plan-set R9 > spec-set S3 > block > sub-blocks; ADR 0043 supersedes plan-set vector sections) makes the *precedence* self-contained even where the *rationale* is not. The line "the plan-set document itself … is authoritative for the plan set" (C-I16) additionally anchors authority to a **docs/superpowers/plans/** file — outside the 15.
5. `MaxThreads = 1` is "the only configuration any spec in this set is parameterized for", yet ~30 rulings (SQ-Q1…Q31, per-owner exchange, per-tid heads, owner-filtered walks, `cross_tid` tests, `(tid, vsq_id)` keys) regulate 2-thread behaviour the set simultaneously declares untested and unbuildable-by-configuration ("any multi-thread LSQv2 configuration must state its own MaxThreads and re-check"). This is coherent as forward-looking design weight, but it is design weight that no §6 test can currently discharge — the coherence of those rulings (e.g. H-8's global-vs-per-owner phrasing) is therefore also untestable residue, not just redundancy.
6. Block §6/§4's two "nothing is unstated" M-16 delegation notes (no §4 Timing, no §6 FSM) are exemplary self-containment hygiene — worth noting as the model the other gaps should follow.

---

## 6. Duplicated specification and redundant functionality (the merge list)

**6.1 Duplication of rule text (same rule restated where it should be cited).** Per restatement counts (exact-form grep + reads):
| Rule (declared home) | Full restatements found |
|---|---|
| Vector-store admission conjunction + head-priority post-take term (Parent §3.1 #2 / §3.6 rule 0) | Block §0 I1-check, §0 NSQ row, §3.6 HEAD PRIORITY bullet, §6.4a step 1, §7 G-27, §7 mechanisms bullet; Parent §1.2a row, §3.1 #2, §3.6 rules 0/3/6, §6 two test rows; VSQ §3.1 #1, §0 I1; VectorLSQ §3.1 #2 ≈ **13 sites**, each carrying the full formula including struck pre-take forms |
| `sta_done` / pre-STA vacuity argument (PSQ §3.8; Block-level home §0 I18) | Block §0 ×4 rows, I4, I17, I18, §2.6, §6.1 step 5, §6.2 step 4, §6.4a step 5, §7 ×3 bullets, §8 M1 row; Parent W4b/W21 field asserts; PSQ §1.2, §2 record, §3.4 (×2), §3.8 preamble; VSQ §0, §1.2; LRQ §1.3 ≈ **20+** |
| ORBSize size/rationale/performance three-way reconciliation | §2.2 (row + tier row + tier note), §2.6 (two bullets), §8 row, PSQ §8 — **6–7×** |
| Zero-participation store package (parent §3.4 "single home" vs Block I18 "single home" vs PSQ §3.8 "definition home" — three "single homes") | Block §0 ×2, I17, §6.4a, §7 ×2, §8 §15-R2 row, §2.6; Parent §3.1 rule, §3.4 end ¶, W19; PSQ §1.1 listener row, §3.0 ¶2, §3.4, §3.8 ¶; VSQ §0 I17/M3, §3.2 1a(b)/1b, §3.5, §7 rows; TB §0; LRQ §0 ≈ **20+** |
| is_frag1 C-C23/G-31 strike ("presented as 0 on every store-side request") | Block §0, §2.1 ×2 notes, §6.2 step 2, §7 g-frag1 bullet + R4 bullet + mechanisms bullet, §8 ×3 rows; PSQ header, §0, §1.1, §1.3, §2 struck row, §3.5, §5, §6, §7 R4 row, §8; LoadUnit §0; StoreUnit ×3; Parent W4a; RAR §0 — ≈ **25**, each a full narration |
| Authority order (plan-set R9 > S3 > block > sub-blocks; ADR 0043 supersedes) | Block ×3 (context block, §3 lead, §3.7), Parent §0 — verbatim 3× in one file |
| §20 G-10/G-30 mark-advance rationale ("compare never fires at the re-arm instant") | Block §3.6 bullet, §6.7, §7 bullet; Parent §1.2a, §2 row, §3.4 carrier row, §6 test row; LRQ §1.2, §3.6 ×2 — ~**10×** |

**Merge recommendation:** for each, keep the home verbatim, convert the rest to one-line cites. This is the single highest-leverage edit in the set: most §2 contradictions (H-1…H-13) are restatements that diverged, and every restatement doubles the propagation surface of the next ruling.

**6.2 Structural duplication (same content in two forms *by design*):**
- Block §8 (lines 730–859) is a five-table "rulings as applied" ledger whose right-hand cells re-narrate §0/§2/§6/§7 in prose (e.g. §8's M1, `ls_insts`, `elem_to_cflow`, ORBSize rows are near-verbatim duplicates). Every sub-spec §7/§8 repeats the pattern. The ledger is valuable as an audit register; it should be a separate document per file (it already has a natural home in the fixlog docs) so that a ruling lands once in the normative body plus one ledger line, not in 25 places.
- The §4 sub-block map's one-line roles (Block) and each file's §0 preamble re-state ownership rulings (g-15 map-builder is narrated in Block §4 rows 12/13, §6.4a steps 2/3, §7, §8 row, and in VectorLSQ/StoreUnit/PSQ §0s — ~8×).

**6.3 Near-duplicate functionality worth reviewing for merge (design level):**
1. **`st_addr_ready` vs `visibility` vs `retire_ready` vs `data_ready`** — four prefix folds over the same per-entry fact set; `retire_ready` = `visibility` minus `¬drained`, `st_addr_ready` = `visibility` minus clause (b). The "must not deduplicate" ruling is well argued (C_SMF's 3-cycle divergence) — *keep*, but the four-fold machinery is the set's largest conceptual redundancy and deserves a single fold-generator statement (one fold over the fact tuple + a per-frontier conjunct mask) instead of four hand-written folds at PSQ §3.8 + §0 rows + Parent §3.4.
2. **`uop_drained`'s three consumers vs the not-yet-STA'd payment (H-11)** — one event, three fan-out legs named in three different files; the W20/8b/PSQ-listener triad should be one table row set.
3. **`dst_initialised` on both MB slot and VLQ entry (G-35/C-F06/W22)** — the functional reader is the MB; the VLQ copy + W22 edge exist "as the record". A record with no reader is observability, not specification — candidate to fold the W22 edge into the completion mark or drop the VLQ field.
4. **`entries[i].retired` on VSQ and VLQ, `debug_paddr`, `pop_by_retire_pos`, `retire_pos`, `youngest_seqnum`, `store_seq` pass-throughs** — a family of frozen-signature/oracle records (each ruled "advisory/assert-only, never functional"). Individually fine (frozen-surface compatibility), collectively this is the set's second-largest redundancy class; a §3.x "dead-carrier register" table would let a reader see them as one policy.
5. **`scheduled` + `pass_in_flight` (LRQ)** — two bits for "a pass is in flight" over disjoint windows (G-20/G-34 pair); a one-line merge into `passes_in_flight: 0..2` would be simpler, though the split is *derivable* and documented — lowest-priority merge.
6. **`cflow_hint` ≡ `tlb_hint` (load side)** — two field names for one value on two external ports, frozen surfaces; keep, but the alias currently has a load-side-only caveat in one of its two statements (§3 finding C-4).
7. **Parent §1.2a mesh vs §1.2b W-rows vs Block §3.1 vs each callee's §1.1** — every internal edge is censused in up to four places (alloc_tlb_txn is the visible failure: three different attributions, H-3/H-14). This quadruple census is what Gate 2's `wrow_census` automates — its payload-equality check should be extended from Parent↔callee to Block §3.1↔Parent↔callee rows.

---

## 7. Recommended action list (by priority)

**P0 — contradiction fixes (each is a spec-writable-now defect):** H-1 (ls_insts sweep + VLQ admission term), H-2 (reserve_credits ≤ 2), H-3 (alloc_tlb_txn/W27/§3.1 placement), H-4 (C_ST/st_addr_ready), H-5 (MB completion queue), H-6 (SEW ×4 in VSQ), H-13 (StoreSet §2 partitioning), H-7/H-8/H-9 (struck-claim residues), H-11 (8b PSQ listener), H-12 (`vstart ≥ vl` wording).
**P1 — register/hygiene:** H-14 (W-citation alignment — effectively "make `wrow_census` green", per its own acceptance line, incl. `W19b`'s missing Block port row); H-15 (replace all `File:NNN` refs with §-refs; fix the two verified drifted ones first); H-16(a–f); C-5 markdown breakage.
**P2 — structural (clarity/duplication):** §6.1 restatement→cite conversion (start with admission conjunction, `sta_done`, ORBSize, is_frag1); split §8-style ledgers out of normative sections; factor §0 rows into Rule/Why/History; hoist amendment callouts out of tables; add `P0Slots`/`iq_completion_port_width` rows (or declare-not-own rows like `ROBIdxW`) to Block §2 and extend sweep (c) beyond `XIdxW`.
**P3 — coherence decisions to make explicitly:** commitWidth > 1 bounds (H-16(b)); the multi-thread (SQ) package's testability story vs `MaxThreads = 1` (§5.5); StoreSet acceptance-baseline ownership (§5.1); fold-generator restatement of the five frontiers (§6.3.1).

---

## 8. Bottom line

As a *design*, the LSQv2 spec set is coherent, adversarially reasoned, and unusually honest about its own
open gates (I8 red-tests, Gate 2 census, test-plan deferral — all surfaced, not hidden). As *specification
artifacts*, the 15 files currently fail the consistency bar in ~15 loci (§2) concentrated in one unpropagated
record-elimination ruling and in supersession residue, and they fail the clarity/duplication bar systemically:
the "cite, not restate" law is honored ~45 times and broken ~100, and the set carries its own change history
inside the normative text (≈500 strikethrough pairs), which is simultaneously its best audit record and the
direct cause of most of the divergences above. The fixes are mechanical, not architectural; the priority is
to stop restating, then reconcile the restatements that already diverged.

*— Review produced 2026-10-26 in the main agent (no sub-agents), independent of all other reports in this folder.*

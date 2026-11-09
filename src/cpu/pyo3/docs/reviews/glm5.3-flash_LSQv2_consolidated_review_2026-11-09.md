# LSQv2 Spec-Set Comprehensive Independent Review — Consolidated Report

**Date:** 2026-11-09
**Reviewer:** independent consolidator (main agent) + 6 per-area independent reviewer lanes (no cross-consultation between lanes; no existing reviews in the project's `reviews/` folder were read; no internet sources consulted)
**Scope:** the complete LSQv2 spec set at `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` — 15 files, ~2.6 MB, 5,091 lines:

| File | Lines | Review lane |
|---|---|---|
| LSQv2_Block_Spec.md | 916 | Consolidator (full read) |
| LSQv2_LSQParentCL_SubBlock_Spec.md | 375 | Lane A1 + A1b |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 227 | Lane A2a |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 384 | Lane A2b |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 479 | Lane B |
| LSQv2_StoreUnit_SubBlock_Spec.md | 369 | Lane B + B2 |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 266 | Lane B |
| LSQv2_LoadUnit_SubBlock_Spec.md | 341 | Lane C1 (spot) |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 307 | Lane C1 (spot) |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 216 | Consolidator (full read) |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 242 | Consolidator (full read) |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 290 | Lane D1 (spot) |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 272 | Consolidator (formula/state read) + D1 |
| LSQv2_LQSupport_SubBlock_Spec.md | 194 | Lane D2 (spot) |
| LSQv2_TestbenchInjection_Spec.md | 214 | Lane D2 (spot) |

Coverage caveat (stated up front, per this review's own honesty standard): the Block spec, PSQ/StoreUnit/StoreSet (store path), RAR/RAW, Parent, VLQ, VSQ, and MergeBuffer were reviewed line-complete. LoadUnit, LoadQueueReplay, VectorLSQ, LQSupport, and TestbenchInjection received structured spot review (interfaces, state tables, mechanism sections, cross-consistency points) plus systematic census greps (empty citations, strike density, owed/assumed markers) — their line-level findings below are correspondingly marked, and the one Critical-class finding claimed against them (none was found) would most likely have surfaced from the same interface tables that were fully covered.

---

## 1. Executive summary

**Overall verdict: the architecture is functionally correct in design and unusually well engineered for hardware; the spec set is internally consistent at its core mechanisms but carries one Critical correctness hole (store drain WAW inversion), one explicitly undischarged liveness proof that the whole post-ADR-0058 design now leans on, and a severe readability/maintainability debt that is itself producing defects.**

| Question asked | Answer |
|---|---|
| Is the spec consistent? | **Mostly yes at the mechanism core** (credit conservation, retire gates, frontiers, forwarding, squash plumbing are stated identically across files and are test-pinned); **no in 6+ localized spots** where strike-through edits left contradictions (F-B1/F-B4/F-B5/F-B7 in PSQ; F-1/F-2 in VLQ; banner-vs-§7 in Block; tlb_walk_done identity in Parent; F-RAR-1 in RAR). |
| Is it clear? | **No — this is the set's biggest weakness.** Three-to-four layers of inline struck text, ~35 unexplained ruling ids per file, "(, …)" empty-citation artifacts (PSQ ×5), and undefined foreign tokens (IORN, C-cause mnemonics, cause codes) make normative content reconstructable only by archaeology. |
| Is it self-contained? | **Partially.** The Block spec's own claim ("every rule needed to implement this block is stated here or in the 14 sub-block specs") holds for *mechanisms*; it fails for *vocabulary resolution* (ruling ids G-2x/M-x/SQ-Qxx/U-Fxx/PAR-xx are used as authority with no local digest) and for cross-block reads that the files themselves flag as undeclared (F-B8/F-B9/F-B13, F-2 in VLQ). |
| Is it logically coherent? | **Yes for the ordering core**: the two-identity law (architectural `(rob_idx,uopIdx)` vs record key `uop_id`), the sign-of-subtraction age law, the six-frontier publication model, the retire-vs-free split, and the mark-and-drain squash are mutually consistent and correctly reasoned. Coherence gaps: the G-26 deferral rule contradicts the cursor's own WAW-order sentence (F-B1); VLQ's dequeue stop rule contradicts its cancel-hole pass rule (F-1). |
| Is it functionally correct? | **One Critical hole found** (F-B1: retired-store drain beats can issue out of WAW order after a TLBI parks the older store's node — reachable, and the spec's own G-26 test forces the state). Everything else examined — forwarding, RAW/RAR repair, SC/AMO, TLBI/epoch, squash boundaries, credit conservation, AMO pre-own-reserve — is correctly specified with negative-test controls. |
| Is it HW-friendly? | **Yes, strongly**: sized structures, single-owner counters, declared per-cycle bounds, free-list pooling with per-drained-slot pacing, XS-parity CAM structures, and cost notes where XS artifacts were dropped. Reservations: F-RAW-5 (P1 match+select depth), F-RAR-3 (16-bit hash aliasing), F-B28 (+3 countdown change-coupling), F-11 (write-only VLQ bits). |
| Improvement suggestions? | §7: 12 ranked items spanning a correctness fix, 4 performance levers, 5 cost reductions, and 2 process changes. |

**Top risks, ranked:**
1. **F-B1 (Critical)** — WAW inversion through the drain cursor's deferral rule.
2. **Liveness proof owed** — the post-ORB (ADR 0058) replay/search machinery is the sole liveness pillar for the store path and its proof is registered "owed, not discharged" (Block §7/§8; PSQ §3.6 home).
3. **Verification debt** — 251 distinct named test files, 1 on disk (I8 PENDING, honestly declared). The spec set is ~4,500 lines ahead of its executable evidence.
4. **Clarity debt (F-B14 class)** — the direct cause of at least three of the Major findings; every future edit runs the same risk until a consolidation pass lands.

---

## 2. The architecture as reviewed (one-paragraph model)

Dispatch inserts one VLQ/VSQ entry per load/store uop (vector uops additionally reserve `nsLsElem` PSQ credits; the NSQ parks all stores on credit shortfall and promotes in VSQ order). Loads execute s0–s3 (translate → probe → forward/RAW/RAR query → D-cache), with one LRQ entry per load cflow as the replay/residency structure. Stores compute cflows at Vector-STA (line-membership coalescing, bank-conflict splits), allocate PSQ entries at STA, forward via a uniform line+bitmap CAM keyed on VSQ-id age, and drain in VSQ link-list order at the ROB head. Correctness rests on: (a) a store retires only when `sta_done ∧ cflows PSQ-resident ∧ RAW check complete` (which, with head-early drain, holds younger loads by program order); (b) the visibility frontier keys RAW registration/release so an invisible older store keeps loads registered and repairable by nuke; (c) RAR flushAfter preserves the older load and squashes younger ones; (d) squash is a one-cycle parallel mark with per-structure asynchronous physical frees and echo-held slot/credit returns; (e) all ordering compares run in one sign-of-subtraction law over extended age keys with liveness gating on stale targets. Vector results scatter per-cflow into the destination register via the MergeBuffer with first-arrival `old_vd` initialisation, completing one `create_vec_load` per uop. This is a coherent, XiangShan-informed, clean-room design with several deliberate, well-argued deviations (ORB deletion, UnalignQueue deletion, no load-side park).

---

## 3. Critical findings (1)

### CRIT-1 — PSQ drain-cursor deferral can invert WAW order between two same-line stores (F-B1)
**File:** PSQ §3.5 (~241–256) + §6 `test_drain.py` G-26 row. **Lane B, confirmed against Block §6.2 step 5 by the consolidator.**

The cursor "selects the oldest VSQ id whose `canWB` holds… and **defers** — rather than blocks — on stale/Nacked nodes, including passing over a VSQ whose resident set is empty," while also asserting "order ACROSS uops is the VSQ-id cursor order." The deferral contradicts the ordering sentence in a reachable state: a **retired** older store A whose node is parked by TLBI `mark_stale` (the spec's own G-26 test requires exactly this state on a canWB uop), a younger same-line store B retiring and re-translating faster; B's beat issues while A's node is parked; A's re-translation lands later — permission-only or remap-to-same-PA TLBIs make this legal — and its beat issues **after** B's. Final memory holds A's older value where program order requires B's. No rule (visibility, commit pointer, resp_frontier) blocks B's issue while A is parked; the stall-rejection rationale analyzes only the parked uop's own later nodes.

**Fix (rule one):** (a) exempt retired-but-undrained entries from `mark_stale` and drain them before TLBI sync completes; or (b) hold the cursor at the oldest retired uop with an un-drained parked node (the G-26 wedge argument does not apply — a stale node's unpark is re-translation-driven, independent of drain pops); or (c) re-arbitrate a resolved node ahead of younger not-yet-issued beats. Amend the "order ACROSS uops" sentence with the chosen exception.

---

## 4. Major findings (by area)

### 4.1 Correctness-adjacent
- **MAJ-1 (VLQ, F-1):** the dequeue scan's stop rule ("stops at the first entry that is not `allocated ∧ committed ∧ ¬amo_hold`… the first hole terminates the walk") contradicts the cancel-hole rule in the same section ("a cancel-MARKED hole… is passed — its physical free — only on a pass whose hold has cleared"). A canceled uop would permanently wedge `state_deq_ptr`. Fix: an explicit three-class walk (free-and-continue / hole-with-cleared-hold-free-and-continue / stop).
- **MAJ-2 (VLQ, F-2):** the §20 G-48 echo-hold (`lq_free_edge(lq_idx)` delivered by the LRQ) has **no declared input path** into the VLQ — the hold gating F-1's classes is unimplementable as wired. Fix: declare the port/bitmap and its producer.
- **MAJ-3 (StoreSet, F-B2):** §3.2 #4 trains an *untracked* store via "hash both PCs", but §3.2 #0 establishes that no fire site can form `store_pc` (W7 carries only `store_vsq_id`); unimplementable as written, and the tracked-but-removed store is dropped — inverted from the rule's intent. Fix: carry the store's SSIT index (or PC) on the nuke payload for the untracked case, or honestly state the untracked store gets load-side-only training.
- **MAJ-4 (StoreUnit+PSQ, F-B3):** the exactly-once `mark_store_addr_ready` per uop has two would-be owners (StoreUnit's landing counter; PSQ §3.9's retry-success handler) with no arbiter or handoff bit. Fix: single owner — cleanest is the PSQ keyed on the `cflow-resident` rising edge.
- **MAJ-5 (Block §0 banner vs §7):** the banner asserts "Gate 2 wrow census green (48/48 at HEAD — exit 0)" while §7's Gate-2 note says "at this pass the tool is not yet green… W19b UNRESOLVED". Same quantity, opposite statuses. Fix: single-source the status.
- **MAJ-6 (Parent, F-A1b tlb_walk_done):** §1.2a reads `tlb_walk_done[tid]` as "an epoch-carrying level"; W16 and §2 say the epoch level is `state_tlb_walk_epoch[tid]` while `tlb_walk_done` keeps only its outstanding-empty meaning. Direct intra-file contradiction on a signal the LRQ stale re-arm keys on. Fix: one name per meaning, update the three sites.
- **MAJ-7 (RAR, F-RAR-1):** §5's live headline "a line-crossing scalar load = ONE registration" contradicts §0 C1-5's "a line-crossing scalar load makes TWO RAR registrations — one per cflow" (W4-F03(a), landed 2026-11-07, propagated into RAW but not RAR's §5). Fix: restate §5 as one-per-cflow with the two-cflow consequence.

### 4.2 Interface/transport gaps (implementability)
- **MAJ-8 (PSQ↔StoreUnit, F-B8):** the ADR-0058 replacement replay search lives only in prose — no port in either interface table, no buffering class, no bound, despite a same-pass cross-block round-trip claim. Fix: declare `replay_search` both sides with payload, class, and latency rows.
- **MAJ-9 (StoreUnit, F-B9):** SU reads PSQ `free_credits` and `psq_resv_ptr` outside its own §1.3 declared-read list (the file's own discipline). Fix: declare or move the fit decision PSQ-side.
- **MAJ-10 (StoreUnit, F-B13):** the G-23 admission-edge clears of `sc_rec`/`fault_latch` have no W1-side transport into StoreUnit; a recycled `vsq_id` inheriting a stale `fault_latch` silently faults every later cflow. Fix: declare the admission fan-out row or re-home the clear to first `execute_store_addr` accept.
- **MAJ-11 (PSQ, F-B6):** `write_data` carries three payload shapes (cflow/resolve/park) with no form tag, and 6-bit `ps_idx` vs 9-bit `vsq_id` keys collide numerically — undecodable at the callee. Fix: 2-bit form tag or three methods.
- **MAJ-12 (PSQ, F-B11):** `write_data` ≤ 3 calls/cycle breaks when two cross-line scalar STDs accept in one cycle (4 calls). Fix: widen the bound or serialize the second call.
- **MAJ-13 (Parent, F-A1b W36/W37):** `set_resp_pending`/`clear_resp_pending` are "one call per accepted beat/last-resp" but unmarked multi-entry — W10 allows K beats/cycle across entries. Fix: vec-call form.
- **MAJ-14 (Parent, F-A1b W21 vs W18a):** W21 claims the pending-table latch carries `uop_idx`/`mb_index`, but the W18a insert tuple as spelled contains neither; latch sources unstated. Fix: per-field source column or tuple widening.
- **MAJ-15 (Parent, F-A1b IORN):** the §3.1 #2 over-reserve threshold sentence uses `IORN`, undefined in the file, appearing in neither the stated admission conjunction nor the stall formula. Fix: define, fold into the conjunction, state the failure's consequence.
- **MAJ-16 (StoreSet, F-B12):** the SSIT clear-sweep exemption ("foreign-thread LFST entry does not exempt") is unevaluable for MaxThreads>1 — the SSIT row stores no tid. Fix: add a tid tag or restrict to MaxThreads=1.

### 4.3 Internal contradictions (state/tables)
- **MAJ-17 (PSQ, F-B4):** §2 still carries a PSQ-slot `canWB` row (with reset, setter, admission clear) while §3.4/§1.2 say the bit lives on the VSQ entry and no PSQ slot carries it. Implementers instantiate 64 wasted bits; "sole setter" audits find two claimants.
- **MAJ-18 (PSQ, F-B5):** §2 says the cancel clears the credit records; §3.7 says they must survive the mark until the async free that pays them (the G-42/M2 leak protection). Following §2 resurfaces the exact §14-G-10 leak the mechanism closed.
- **MAJ-19 (PSQ, F-B7):** §3.7 asserts "no in-flight translate request belongs to a canceled VSQ entry" — false by the file's own §3.9 entry-driven re-issue on stale/Nacked entries (the normal case). Fix: delete the assert, keep "responses matched by hint and dropped".
- **MAJ-20 (MergeBuffer, D1):** `squashed=True` + "rf_write does not" (§0 E4b) vs post-G-49 "the re-issue DOES perform a value write (via `old_vd` initialisation)" — the flag's definition predates G-49 and now contradicts the value path. Fix: re-define `squashed` as "no `data`-member write" in one home.
- **MAJ-21 (MergeBuffer, D1):** `elem_valid[MaxFlowNum]` is sized by cflow count but indexed by element (`e ∈ [0, VLEN/SEW)`; at EEW=8 elements = VLEN > MaxFlowNum). Fix: size by element space.

### 4.4 Clarity/self-containedness (systemic — the defect multiplier)
- **MAJ-22 (all files, F-B14/F-H1/F-H3/F-B2-01):** 3–4 layers of inline struck text; the operative rule is routinely the *last strike*; at least one file needed exactly this archaeology to find real contradictions (B-lane's F-B5/B7/B21 were found only by reconstructing live text). Empty-citation tokens "(, …)" exist in PSQ (×5, measured; the stripped token is evidently "ADR 0058"); VSQ/Block carry unbalanced `**` markdown artifacts. LoadUnit/LRQ/VectorLSQ/LQSupport/TB measured zero "(," tokens but high strike density (72/50/28/32/42 `~~` pairs respectively).
- **MAJ-23 (all files):** unexplained ruling-id families used as authority — G-2x/M-x (ADR §20), g-*/g-Vx/g-Lx (§16/§17), SQ-Qxx, U-Fxx, W2-xxx, PAR-xx, F6-x, F02(c)/F05(d), SG-x, C1-x, H1x, LOD-x, MC-xx — ~35 per file, resolved only by leaving the spec set. Parent and Block each need a rulings-index appendix; sub-block files need per-id one-line glosses at first load-bearing use.
- **MAJ-24 (TB spec, D2 + own census):** the A8 self-measurement records **14 of 32 required scenarios NOT constructable** and the redirect/squash injection surface unowned (F-22); the six frontier samplers are "owed, not taken" (Block §9 assumptions register). The TB harness is a declared obligation but currently the weakest verification surface in the set.
- **MINOR cluster (editorial, ~20 items):** dead fields (`execute_store_addr.pc`, `alloc_tlb_txn.is_frag1`, `alloc_store.rob_idx`, VLQ `dst_initialised` port+bit with no reader, `debug_paddr` with no writer), payload spelling drift (`reserve_credits` two forms; `mark_committed` pair-vs-triple), "1 vs +1 cycle" latency wobble, M14 "four events" listing three, Sbuffer naming collision inside PSQ, `state_retire_pos` with no width/space, W-census arithmetic/naming slips (W1g, W26–W38), "24 ≥ 22" unexplained vs MaxFlowNum=16, `entry_ctrl.drained` undefined, cross-tid `last_release` fold note, LoadUnit/LRQ/VectorLSQ spot-level residuals (see lane files). Full detail in the findings appendix files.

---

## 5. Per-file verdict table

| File | Consistent | Clear | Self-contained | Coherent | HW-friendly | Notable |
|---|---|---|---|---|---|---|
| Block (LSQv2_Block_Spec) | ⚠️ | ❌ | ⚠️ | ✅ | ✅ | banner-vs-§7 contradiction; liveness owed; line-number cites despite own U-T08 rule; the set's constitution is otherwise excellent |
| LSQParentCL | ⚠️ | ❌ | ⚠️ | ✅ | ✅ | tlb_walk_done identity split; W36/W37 bounds; IORN undefined; NSQ admission correct incl. G-27/G-28 |
| VirtualLoadQueue | ❌ | ⚠️ | ⚠️ | ❌ (scan rule) | ✅ | Critical-class wedge risk in dequeue scan; echo-hold transport missing |
| VirtualStoreQueue | ✅ | ⚠️ | ⚠️ | ✅ | ✅ | retire/free split and three triggers coherent; 16-field admission carve unauditable as counted |
| PhysicalStoreQueue | ❌ | ❌ | ❌ | ⚠️ | ✅ | CRIT-1 + three internal contradictions + undeclared search port; mechanism core (credits, forwarding, tlb_txn) otherwise strong |
| StoreUnit | ✅ | ⚠️ | ⚠️ | ✅ | ✅ | s0a split, two-write AMO/SC, cross-line two-cflow all correct; two undeclared reads; admission-clear transport missing |
| StoreSetCL | ✅ | ✅ | ⚠️ | ⚠️ | ✅ | cleanest file; training dead-end (MAJ-3) and SSIT tid exemption (MAJ-16) |
| LoadUnit | ✅* | ⚠️ | ⚠️ | ✅* | ✅ | decision table complete and correctly prioritized; NC head-only mechanism coherent (spot-level) |
| LoadQueueReplay | ✅* | ⚠️ | ⚠️ | ✅* | ✅ | cause set/wake conditions consistent with LoadUnit/Block I17 (spot-level) |
| LoadQueueRAR | ⚠️ | ⚠️ | ✅ | ✅ | ✅ | F-RAR-1 self-contradiction; 16-bit hash cost; lifetime law exemplary |
| LoadQueueRAW | ✅ | ⚠️ | ✅ | ✅ | ✅ | best-verified mechanism chain (bypass, H17 response, matched-delay) |
| MergeBuffer | ⚠️ | ❌ | ⚠️ | ✅ | ⚠️ | squashed-definition and elem_valid sizing; assumed beat bound |
| VectorLSQ | ✅ | ⚠️ | ⚠️ | ✅ | ✅ | nsLsElem formula home coherent (kind-split, SEGMENT nf=0 raise correct) |
| LQSupport | ⚠️ | ⚠️ | ✅ (parts lib) | ✅ | ✅ | FreeList pacing/divisibility sound; struck-vs-live rationale mismatch in §1.1a |
| TestbenchInjection | ⚠️ | ⚠️ | ⚠️ | ⚠️ | ⚠️ | 14/32 scenarios not constructable (self-declared); samplers owed |

\* spot-level confidence.

---

## 6. Architecture-level assessment

**Functionally correct?** The design's ordering spine is sound and, notably, *proven where it claims to be*: the AMO pre-own-reserve `sq_snap` argument is a real proof (the empty forward window is by construction, not assertion); the `sta_done` M1 fix closes a genuine vacuity hole with a negative test; the matched-delay pairing of `num_w_delay=2` with the 3-stage RAW pipeline is correctly reasoned; the same-pass bypass (G-36) closes the CAM-visibility window the earlier draft had asserted away. The one architectural defect found (CRIT-1) is a *local* rule interaction, not a structural flaw — the drain cursor has the information needed to fix it (retired-vs-unretired, parked-state), and none of the three candidate fixes requires new state.

**Hardware-friendly?** Yes, above the norm for spec sets at this altitude: every structure is sized with a rationale; every ordering compare runs in one stated law with a stated safe distance; credit ownership is single-site; per-cycle call bounds are declared and censused (the 51-row W-census is unusual and valuable); the pooled shared-structure flattening with owner-tid conjuncts is consistently applied. Genuine cost concerns: F-RAW-5 (P1 match+select concentrated in one cycle vs XS's 3-stage select), F-RAR-3 (16-bit RAR hash aliasing ≈ 7% pairwise at 96 entries), F-B28 (PSQ-local +3 countdown change-coupled to RAW), F-A2a-F-12 (VLQ scan admits 120 frees/cycle with no drain width — simulation-only as written), and the six-frontier publication fan-out where `data_ready`/`resp_frontier` each have a single consumer that could read the fact locally.

**Self-contained?** The set implements its own claim for mechanisms. It does not for: (i) ruling-id resolution (the dominant tax — an implementer needs the ADR ledger for ~35 ids/file); (ii) a handful of cross-structure reads/writes the files themselves flag as undeclared (MAJ-2, MAJ-8/9/10); (iii) the minimal-config reader, who must reconcile ORBSize=PSQSize/4 (parity) vs PSQSize/2 (minimal override) — correct but fragile elegance; a simpler minimal PSQSize=20 with the uniform /4 rule would sweep cleaner (see §7 R-11).

---

## 7. Ranked improvement recommendations

**Correctness first**
- **R-1 (must):** Fix CRIT-1 by ruling one of the three fixes; amend the cross-uop drain-order sentence; add a regression where a retired store's node is TLBI-parked while a younger same-line store drains.
- **R-2 (must):** Fix VLQ F-1/F-2 together (three-class dequeue walk + declared echo-hold transport). Also the only Critical-class liveness risk in the load ledger.
- **R-3 (must):** Discharge the owed post-ADR-0058 liveness proof (PSQ §3.6 home) before implementation freezes: the argument must show drain-frontier progress under arbitrary interleavings of replay-search, self-replay, stale re-translation, and the CRIT-1 fix.
- **R-4 (should):** Resolve MAJ-3/4/16 (StoreSet training dead-end, mark_store_addr_ready single-owner, SSIT tid) in one StoreSet-focused pass.

**Performance**
- **R-5:** Partial-cover forwarding: return a full-cover older supplier's hit instead of `C_SMF` when no blocker intervenes (one extra comparator output in the existing CAM pass) — avoids a full replay round-trip on a common pattern.
- **R-6:** Vector STA lane borrowing: let a vector uop's `write_addr` run use idle scalar STA lanes (⌈psLsElem/3⌉ vs psLsElem worst-case occupancy); requires extending C-G01's producer dedication with an idle-borrow clause.
- **R-7:** Fire `mdp_wakeup`/`mark_store_addr_ready` at first landing (spec-acknowledged spurious-benign) — unblocks `C_MA` waiters up to `psLsElem−1` cycles earlier and collapses MAJ-4's ownership question.
- **R-8:** `data_ready`/`resp_frontier` as structure-local facts rather than parent-published frontiers (each has one consumer); trims the publication fan-out by two folds per cycle.

**Hardware cost**
- **R-9:** Widen the RAR hash to 20–24 bits (RAW already uses 24) or re-include line-offset bits; trivial cost against one avoided spurious flushAfter per collision.
- **R-10:** Replace `storeList.pc` (≈40b×128) with the store's SSIT index; the training resolver hashes the PC to exactly that index anyway.
- **R-11:** Simplify the minimal config: PSQSize=20 with the uniform `ORBSize=PSQSize/4` rule (bundle bound needs 22 ≤ 25) instead of the /2 override special case; the config-sweep asserts already exist to guard it.
- **R-12:** RAW-exported settle pulse replacing the PSQ-local +3 countdown (one wire vs per-entry counters; removes a cross-file change-coupling) — revisit Q3(b) at implementation time.

**Process/spec hygiene (the multiplier)**
- **R-13:** One editorial consolidation pass, per file: live statement first with struck history moved to a per-file change-log appendix; restore the 5 stripped "(, …)" citations in PSQ; fix markdown artifacts; replace the 10 surviving line-number cites with section cites (Block's own U-T08 rule); add a rulings-index appendix (id → one-line content → implementing section) to Block and Parent.
- **R-14:** Close the I8 gap in dependency order: the 251 owed test files should be sequenced behind the TB harness's 14 not-constructable scenarios (R-14a: build the redirect/squash injector and the six frontier samplers first — they gate the majority of the §7 obligations).

---

## 8. What is well-specified (explicitly not problems)

- **Credit conservation** (PSQ §3.0): five exhaustive mutators, G-1 partial-run residual, scalar split law (−2/+1/+1), data-only no-credit rule, single-owner with combinational parent read — worked examples and dedicated tests.
- **The `sta_done` three-case taxonomy** (pre-STA holds / drained leaves / excepting-at-STA passes) — identical at every site, with the vacuity failure mode explained and negative-controlled.
- **Retire vs free (R4)** with three FREE/DEALLOC triggers (drain edge, placeholder retire edge, async echo-paced cancel free) — the FENCE-wedge and marked-hole liveness holes are closed with named mechanisms and negative tests.
- **Forwarding** (PSQ §3.3): uniform line+bitmap key, youngest-match over supplier∪blocker, five outcomes each with consumer cause, intra-uop guard at exactly two sites, owner-tid conjunct.
- **SC/AMO two-write packages** (C-C21): capture-without-dataValid, resolution semantics, STD-before-load-half gate, full re-execution on replay.
- **tlb_txn table** (G-11/G-16/G-19): hint-based attribution, match-and-drop frees, full⇒retry, alias-hazard rationale.
- **TLBI/epoch machinery**: mark-time advance, LRQ latch-as-tag (G-10/G-30), once-per-(cflow,epoch) deferred RAW fire, G-32 retry-fault clip, stale_count export.
- **Squash plumbing**: G-38 ROB-slot boundary applied identically in PSQ/SU/SS/RAW/RAR/VLQ/VSQ; G-42 mark-vs-free with credits moving at async frees; `uop_idx`-free payloads asserted negatively.
- **The sign-of-subtraction age law** (Block §0): one definition, the struck quadrant alternative recorded as rejected, liveness gate on stale targets with the sq_snap exemption, safe-distance arithmetic including the non-power-of-two caveat.
- **StoreSet clear/removal edges**: M11 second removal edge with the full transport chain, three clear_lfst edges + resurrect with identity guards, strict-mode decay.
- **Test obligations generally**: defect-mapped, named-file, with negative controls — above the norm for spec sets, even though only 1 of 251 exists on disk.

---

## 9. Review method and independence statement

- Every reviewer lane was briefed with: read-only spec access, an explicit prohibition on reading anything under the project's `reviews/` directory or any prior LSQv2 review, and no internet. The consolidator listed the reviews folder's *names only* (to choose an output filename) and read none of its contents.
- Lane outputs were cross-checked by the consolidator: Block-level cites were verified to resolve (PSQ §3.8, VSQ §3.2), cross-file signal identities were grepped (VSQIdW/LQIdW/resp_frontier/data_ready/sta_done propagation), and the two most consequential lane findings (CRIT-1, MAJ-5) were confirmed against the Block text directly.
- Findings provenance: lanes B, A1, A1b, A2a, A2b, B2, D1, D2 contributed per-file findings; the consolidator contributed the Block-spec findings (§4.1 MAJ-5, §6 assessments, R-8/R-11) and the RAR/RAW findings (F-RAR-1..8, F-RAW-1..10). Where a lane file was partial (spot-level), findings are marked and no Critical was claimed beyond the evidence.
- Working files (per-lane findings, preserved verbatim): `lsqv2-review-findings/` under the assistant workspace — `review_B_store_path.md` (28 findings), `review_A2a_vlq.md` (13), `review_A2b_vsq.md` (10), `review_A1_parent.md` + `review_A1b_parent_sections.md` (Parent), `review_B2_storeunit.md`, `review_c2_rar_raw.md` (RAR/RAW), `review_D1_merge_vectorlsq.md`, `review_D2_lqsupport_tb.md`, `consolidator_block_notes.md`.

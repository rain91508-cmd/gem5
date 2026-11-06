# LSQv2 Specification Set — Consolidated Independent Review

- **Scope:** all 15 documents matching `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` (Block spec + 13 sub-block specs + TestbenchInjection), read in full by this reviewer.
- **Independence:** the three existing reports in `docs/reviews/` were **not opened**; filename collision was the only interaction with that directory.
- **Method:** full sequential read of every file; cross-file consistency checks on the load-bearing mechanisms (frontier machinery, credit accounting, squash, identity keys, port censuses, timing bounds); evaluation against the set's own template gate (`_TEMPLATE_CL_Block_Spec.md` Appendix C) and against functional-correctness reasoning for an OoO load/store queue.

---

## 1. Executive summary

The LSQv2 spec set is an unusually thorough, XiangShan-derived load/store queue design (per-uop virtual ledgers VLQ/VSQ, per-cflow physical structures LRQ/PSQ, registration-based RAW, release-tracked RAR, StoreSet MDP, vector cflow pipelines). Its **correctness spine is coherent and, on close reading, sound in its stated mechanisms**: the six VSQ-id ordering frontiers with the `sta_done` conjunct close the pre-STA vacuity hole; the store-retire-gate/program-order hold plus RAW-nuke repair is a consistent replacement for the struck load-side visibility park; the retire/free split with its two triggers plus marked-async-free is complete; the ring-distance bound + liveness gate argument for recycled age keys is correctly derived (with the honest caveat that the gate is a distributed invariant). HW-friendliness is explicitly engineered: every walk has a stated bound/stop/resume, staging arrays come with overflow-freedom proofs, the credit counter has exactly one owner and an exhaustive five-mutator list, and all widths are symbolic with a single home.

The set's two systemic weaknesses are **(a) readability**: the normative text is buried under an enormous inline amendment overlay (strikethroughs, supersession banners, ruling dates, and at least 20 review-id families), in direct violation of the template's own "no change-history narrative" rule; and **(b) admitted open items that gate implementation**: the replay/search liveness proof is explicitly owed and undischarged after the ORB deletion (ADR 0044), `NSQSize` has no stated value, the six-frontier monotonicity test does not exist, the parent's publication table has not been updated to the six-frontier form of the 2026-11-04 accept-release ruling, and 242 of 243 named test files do not exist (I8 PENDING, honestly declared).

**Verdict:** architecture — sound and implementable in principle; specification quality — very high on completeness and self-scrutiny, poor on concision; readiness — **not cutover-ready** until the P1 items in §7 are discharged.

---

## 2. What the architecture is (one page)

- **Virtual ledgers (program order):** VLQ (one entry per load uop; completion-driven dequeue; exports `ld_wb_ptr`), VSQ (one entry per store uop; the VSQ-id age space; rob-keyed retire walk gated on `executed ∧ cflows-PSQ-resident ∧ RAW-check-complete`).
- **Physical structures:** PSQ (free-list cflow entries, credit-metered admission, uniform `{line PA, 64-bit bitmap}` forwarding with youngest-match over the VSQ age matrix, uniform VSQ-order drain), LRQ (one entry per load cflow from generation; cause-coded replay scheduler; RAR registration rides the entry).
- **Violation machinery:** RAW registers at-risk load cflows keyed on the **visibility frontier** (covers TLB-miss and replay-limbo stores with one condition); store checks fire at STA s1 / replay re-STA (site 1) and at the PSQ's fresh epoch-stamped result (site 3, once per `(cflow, epoch)`); nuke = squash + refetch. RAR tracks released lines for the older-load-must-not-read-newer invariant (`flushAfter`, older result preserved).
- **Ordering law:** six per-thread VSQ-id prefix frontiers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`), folds produced by the PSQ, published by the parent, consumed by named gates; all age compares are sign-of-subtraction over `m = IdxW(size) + 2` serial numbers with a safe distance `2^(m−1)` and a liveness gate (stale target ⇒ resolve, never compare).
- **Admission/flow control:** worst-case credit reservation (`nsLsElem`; scalar store = 2) at the admission edge against one PSQ-owned global `free_credits`; STA releases `nsLsElem − psLsElem`; over-subscription parks in the all-store NSQ (parent-owned, per-tid heads, head-priority post-take) and replays from the IQ after ADR 0044 deleted the ORB.
- **Vector path:** uops (VLEN-sized, one ROB entry per instruction under D-1=B) → flows (static, `nsLsElem ≤ MaxFlowNum = VLEN/8`) → cflows (runtime line-membership coalescing + bank-conflict splits, one D-cache beat each, `VLENB`-wide with per-byte bank map); MergeBuffer does first-arrival policy initialisation + per-element completion bitmap and fires ONE `create_vec_load` per uop; per-cflow partial writes go directly into the renamed destination (ADR §20 G-35).
- **Squash:** instruction-granular ROB-slot boundary with dispatch-time frontiers (`vsq_snap`/`lq_snap`) stored in the ROB and driven on Commit sidebands; mark-and-drain in one parallel pass; no pointer rollback; credits return with physical frees.

---

## 3. Consistency findings (cross-file)

The set is **highly consistent** on its load-bearing mechanisms. Verified end-to-end, with matching definitions in every home file: `uop_drained` (PSQ pop → VSQ FREE trigger (a), not overloaded for placeholders), `sta_done` (set at the first `write_addr` call, cleared at the admission edge, conjunct on both retire facts and every cflow-universe frontier), RETIRE vs FREE/DEALLOC as two events on two pointers with FREE-follows-RETIRE for every class (G-21's three-point argument), scalar `nsLsElem = 2`, the five-mutator credit list, `is_frag1 = 0` on every store-side request (post G-31), `DTLBPorts = 7` census, the W4/W4a/W4b attribution, the kill-compensation identity/rate (G-34/G-45), and the TLBI mark-time epoch advance (G-30) with the epoch demoted to a generation tag (G-10). The three findings below are the drift that remains.

### C-1 (P1, cross-file contradiction) — the frontier count is six, but the parent's publication table says five
PSQ §3.8 defines and VSQ §0/I17 carry **six** frontiers including `resp_frontier` (2026-11-04 accept-release ruling), and Block §0's `VSQ-id frontiers` row says "the **six** ordering frontiers … published by the parent (§3.6)". But `LSQv2_LSQParentCL` §3.4 still opens with "**The frontier count is FIVE**" and its publication table has **no `resp_frontier` row**; Block §0 I17 (the per-gate operand bullet) likewise still enumerates five. The set's own rule ("a reader who finds four anywhere has a stale copy") is now self-inflicted at six-vs-five. The 2026-11-04 ruling landed in PSQ/VSQ/Block but not in the parent's publication home. **Fix:** add the `resp_frontier` row to Parent §3.4, update the count in the preamble and in Block I17, and re-run Gate 2.

### C-2 (P2, same-section contradiction) — `resp_frontier` consumer sentence
PSQ §3.8's `resp_frontier` bullet says "the fence and CBO gates of the `drain` and `visibility` bullets above read this frontier; **no other fold in this section reads it**" — while the sentence itself asserts two readers inside the same section. The intent is clear (the drain/visibility barrier-gate arms are the only consumers), but as written the bullet contradicts itself. **Fix:** reword to "no frontier *fold* other than the two barrier-gate arms consumes it."

### C-3 (P2, un-derived declared assumption) — MergeBuffer beat/fault arrival bound
`cflow_return_beat` / `cflow_return_fault` are bounded "≤ `LoadPorts` vector cflows **(assumed — no in-set derivation located for this bound)**" (MergeBuffer §1.1, honest C-D12 note). Since vector cflows arbitrate into the shared load instances (C-A14) and completion is pipelined at one per instance per cycle, `≤ LoadPorts` is almost certainly right, but the receiver's capacity claim rests on an assumption, not a census. **Fix:** derive it from the instance arbitration exactly as `P0Slots` was derived for RAW (the set already knows how to do this and does it well elsewhere).

### C-4 (P3, minor drift)
- Block §7 (g) claims "every relative `*.md` link resolves"; the set also references files outside the LSQv2 family (DTLBProbeCL addendum, IQ/Commit/ROB/ReadOperand/WriteBack neighbor specs) whose LSQ-relevant rows are "parked" — the links resolve, the **content** does not yet exist (six declared external dependencies, Block §9). This is honestly declared but means the frozen-port surface is implementable only against a moving neighbor baseline; the W33 `replay_notify` IQ-side mirror is the sharpest case (payload is "a landing decision, not a cross-checked seam").
- Editorial duplication: PSQ §3.9's deferred-fire paragraph contains a duplicated clause ("not at STA s1 (…StoreUnit §3.2 #3 fires no RAW call) and not at STA s1 (…)").
- Parent §1.2b W20 vs Block §6.2 step 6 agree on the three triggers; VSQ §3.2 #1a's per-cycle bound ("≤ N + uopNum_max + marked frees") matches PSQ §3.5's pop-rate bound. Consistent.

---

## 4. Clarity, self-containedness, concision

### K-1 (P1) — the amendment overlay defeats the template's own concision rule
The template requires "concise — no legacy interfaces, no change-history narrative" (guidance 3(f)). The delivered text is the opposite: §0 rows run to 600–6,400 characters; single sentences carry 3–5 nested amendments (e.g. Block §0's `is_before` row, the `sta_done` row, VSQ §3.2's ordering note); every file interleaves live rules with struck text, `SUPERSEDED`/`STRUCK` banners, ruling dates, and id families (`F-*`, `MC-*`, `C-*`, `W-*`, `U-*`, `U-PF*`, `PAR-*`, `LOD-*`, `H-*`, `STO-*`, `BLK-*`, `LDU-*`, `VEC-*`, `SQ-Q*`, `g-*`, `G-*`, `R1–R5`, `M1–M6`, plus gate ids). Reconstructing "what is the rule today" requires undoing strikes inline. **This is the set's largest quality debt.** Recommendation: one cutover pass that (i) moves every superseded ruling to a compact per-file history appendix (the §8 tables already do this — extend the pattern), (ii) leaves only live text in §§0–5, and (iii) states each rule once, positively, without its strike history. The content is all there; it needs one flattening edit per file.

### K-2 (P1) — alias density
Documented, but heavy: `vsq_id`/`sq_idx`/`sq_phys_idx` (one space, three spellings), `raw-check-complete`/`raw_check_complete`/`check_complete`, `cflow_hint ≡ tlb_hint` (load side only), `ldWbPtr`/`ld_wb_ptr`, `uopIdx`/`uop_idx`/`uop_id`, two different `boundary_pos` meanings (frozen-vestigial vs live range bound), `W4`/`W4a`/`W4b`, fire-site numbering with a deleted site 2, `ORBSize` surviving as a parameter after its array's deletion, and a frontier count that moved 4→5→6. Each alias is individually declared with a home; the cumulative tax on a fresh reader is high. A single "canonical names" table per file (5–10 rows) would remove most of it.

### K-3 (P2) — self-containedness holds at the set level, not the file level
Block §0 declares the honest version: "stated here or in one of the 14 sub-block / injection specs." In practice one predicate (`visibility`) requires Block §0 (vocabulary) + PSQ §3.8 (fold definition, "this section governs in case of any drift") + Parent §3.4 (publication) + RAW §3.1/§3.2 (consumer) to implement. The single-homing discipline is *stated* everywhere and mostly followed, but the reader-chasing burden is real, and the home-designation notes ("W2-T22 … this section is the single operative home … Block/Parent cite rather than restate") are themselves layered amendments. The 15-file set is self-contained; no single file is. For a spec set that will be implemented file-by-file, consider one generated "implementation digest" artifact (per sub-block: its ports, its state, its rules with the folds inlined) — mechanical to produce from the current homes and a large readability win.

### K-4 (P2) — declared template deviations
The Variant-B deviations are declared once and closed (F7-3/F7-4): sub-blocks carry "Inherited Frozen Decisions" instead of template §0, no per-file §9.2 Assumed Decisions (they live in ADR 0043/CONTEXT.md), and several bounds are in-file "assumed" annotations (MB beat bound, LRQ re-issue rate 1/cycle, `L1_HIT_LAT`/`L2_HIT_LAT` unvalued). Acceptable, but the assumed items should be enumerated in one place (Block §9's assumptions register does list three — add the MB bound and the re-issue rate to it for completeness).

---

## 5. Functional correctness and logical coherence

### 5.1 The correctness spine — verified sound as specified
- **Pre-STA vacuity (ADR §20 M1):** the `sta_done` conjunct on `cflow-resident` and `raw_check_complete`, plus the same conjunct on every cflow-universe frontier fold and on `drained`, is the right fix and is applied consistently in all five homes (Block §0, PSQ §2/§3.1/§3.4/§3.8, Parent §3.4, VSQ §1.2/§3.2). The C-E37 `addr_arrived_cnt == psLsElem_latched` full-arrival gate correctly closes the second-order hole (a partial run satisfying residency over its arrived subset).
- **The three frontier cases are kept distinct everywhere** (PRE-STA holds / DRAINED leaves via the settled escape / EXCEPTING-at-STA passes) with the placeholder and zero-participation carve-outs (BLK-1, G-12) applied at every consumer; the "do not grant a placeholder `sta_done`" guard is stated at every relevant site.
- **Retire/free split (R4 + G-21):** `canWB`-gated drain pins dealloc behind retire for the drainable class; placeholders and zero-participation stores retire-and-free coincident via trigger (b); cancel-marks advance neither pointer, so the dealloc pointer never leads. The withdrawn counterexample is correctly retracted.
- **RAW detection window:** registration keyed on the visibility frontier (covers TLB-miss and replay-limbo stores), optimistic-`datavalid` + revoke protocol, the `num_w_delay = 2` + P0→P3 matched-delay pairing stated as a normative pair, and the same-pass P0 bypass (G-36) closing the same-cycle register/writeback window. The keystone timing (last-blocking-store's own query completing before the release lands) is correctly argued and test-pinned.
- **RAR:** registration born at s2, freed only by RAR's own law (`deq_not_block`/squash/revoke) — the registration correctly outlives its LRQ slot; the `lq_idx` age key at `LQIdW` fixes the D-1=B sibling-collision hole (H18); NC born-released preset is conservative-correct.
- **TLBI:** stale-on-entry with the mark as the re-arm edge, epoch as a pure generation tag, doomed pre-mark responses refused by the tag, `tlbi_sync_comp` fully produced on both sides (LRQ + PSQ exports). The G-30 mark-time advance argument is correct and its failure mode (the old compare-based wake never firing with no outstanding walk) is well explained.
- **Identity/alias discipline:** `uop_id = (entry_id, uop_idx)` under D-1=B is applied at every per-uop record; the G-48 lifetime hold (`lq_idx` not recyclable until all D-Cache echoes land) makes the MergeBuffer `entry_id` filter sound without window arithmetic; the kill path's `lrq_idx` hold (G-16, translate + D-Cache echo halves) prevents reuse-after-kill aliasing that the epoch could not catch.
- **Vector uop handling:** instruction-level `vl`/`vstart` with the `uop_idx`-derived slice term in participation (G-13); zero-participation completion on both load (R2) and store (G-12) sides with credit release at the coalesce edge; `vstart` three-case with the VSQ head walk as the sole `vstart` computer (g-13); below-`vstart` preservation via the `old_vd` initialisation (G-49) is coherent under renaming (no restore needed; the faulting destination commits at trap entry).
- **AMO-DRAIN:** the pre-own-reserve `sq_snap` makes the empty-forward-window claim *proven*, not asserted, and the C-C21 two-write RMW (rs2 resident before the load-half read via `amo_std_done`) closes the operand race. NC atomics faulting (C-8) and the IO/device head-hold (G-44, discriminator = PMA side-effect, not `¬isCacheable`) are consistent across Block/LoadUnit/LRQ/StoreUnit.

### 5.2 Residual correctness risks (ranked)
- **R-A (P1) — the replay/search liveness proof is owed and undischarged (post-ADR 0044).** PSQ §3.6/§0, VSQ §0 (d), and Block §6.4a step 4 all state the obligation explicitly and claim no replacement proof. The waiting-composition argument (drain consults `canWB`, never commit) plus the PSQ-full search (window `(W, psq_resv_ptr]`, victims canWB-clear) plus self-replay and the EORN cap is *plausible* — at one thread, any PSQ-full state that blocks the head store's run necessarily contains a younger in-window scheduled entry (all entries older than the head have retired and drained), so a victim exists; the cross-thread case drains independently. But the composition with the commit gate, the reservation-pointer retreat floor, and the EORN debit/recovery is nowhere proven, and the commit-gate form itself is parked in the Commit/ROB specs. **This is the single largest admitted gap.** Recommendation: discharge it as a written proof (monotone measure: each search either frees ≥ 1 slot or the window is empty; in the empty-window case enumerate the occupants and show drain progress) *before* cutover, and add the `test_liveness_stress.py`-class adversarial drive that Block §7 already names but that does not exist.
- **R-B (P1) — the liveness gate is a distributed invariant.** Ordering correctness past the safe distance rests on "a stale target resolves, it is never compared" being applied at every one of ~71 compare sites across ≥ 6 files (LRQ wakes, LoadUnit gate, RAR free law, StoreSet `ss_dep`, RAW releases, VSQ §3.3b). The predicate is centralized; the gate is not — each site restates it, and `sq_snap` is *exempt* (frontier bound), so the store-age compares run on the ring bound + prefix monotonicity alone. One omitted gate read silently inverts an age relation. Recommendation: make the gate part of the exported primitive — one `order_or_resolve(frontier_or_id, ref)` helper homed at Block §0 (with the target-liveness read built in and the `sq_snap` exemption as a typed variant) — so a call site physically cannot omit it. This converts a review-time invariant into a type-level one.
- **R-C (P2) — the 2026-11-04 accept-release landing is hours old and touches many consumers.** Credit return, `uop_drained`, and the drain frontier moved to accept-completion; `resp_frontier` is new and gates CBO and barrier beats; the outstanding-beat table holds the slot idx until the response. The internal consistency checks pass (free condition unchanged, VSQ `resp_pending` clear-only effects, fence/aq-anchor gating by kind), but this ruling has had no soak time and interacts with the drain cursor, the reservation-pointer advance (accept-pop-driven), and the EORN recovery (accept-pop-only). It should be the first target of the parity suite once tests exist.
- **R-D (P2) — scalar store `nsLsElem = 2` always.** Correct by I15's static law, and the aligned-store release path is fully specified (`2 − 1` at STA) — but it doubles credit pressure for the (overwhelmingly common) aligned store and adds a per-store release event. See §6 S-4 for the alternative; correctness is not at risk, cost is.
- **R-E (P3) — `commit_stores` is a compatibility shell.** The walk is actually keyed on the parent-published `rob_head`; the frozen port's `youngest_seqnum`/`retire_pos` are echo/watermark only (Q-6). Fine, but a reader implementing from Block §3.1 alone would wire the wrong trigger; the Block row could state "functional key = `rob_head` publication" more prominently (it currently lives in the Q-6 notes).
- **R-F (P3) — the RAR/RAR-hash false-positive surface** (16-bit hashed keys, one release/cycle, conservative `rar_full` margin) is correctly bounded as benign-by-design (spurious `flushAfter`), with the park re-query (U-F12) closing the park-window staleness. No action needed; noted because it is a performance, not correctness, lever.

---

## 6. Hardware-implementation friendliness

**Genuinely good, and unusually explicit for a spec set:**
- Every multi-cycle walk states a per-cycle bound, stop condition, and resume state (the R3 F-17 sweep results are visible in the text): PSQ drain cursor (≤ `DcacheWritePorts`), frontier-fact walk (≤ `VSQSize`, single-pass prefix, pipelining called out as the HW form), VSQ retire walk (≤ `uopNum_max`), VLQ dequeue scan (≤ `VLQSize`, stops at the first hole), cancel walks (closed windows), pending-table clear (≤ `VLQSize` parallel compare). No unbounded loops, no polling-without-bound anywhere.
- Staging structures are sized from producer censuses with overflow-freedom proofs: `rar_p0` (`RarP0Slots ≥ LoadPorts`, one staged query per parked lane), `nuke_pipe.p0[4]` with `p0_age` deterministic order, `state_completion_q ≤ VLQSize`, `tlb_txn` 16 slots with full ⇒ retry, the outstanding-beat table with backpressure-not-overwrite.
- Single-owner discipline: one `free_credits` FF, exhaustive five-mutator list, no parent mirror (R2 census), clear-at-admission (G-23) making recycled state born-clean and the at-allocation assert observable.
- Widths symbolic with one home (Block §2's width table + sweep (c) as the acceptance test); `IdxW` discipline enforced by tooling (Gates 1–4).
- Storage is modest: PSQ 64 × VLEN data (~1 KB at VLEN=128) + ctrl; LRQ 120 × (cflow + uop id + address); RAR 96 × 16-bit hash; RAW 56 × (24-bit key + 64-bit mask); MergeBuffer 16 × (mask + old_vd + bitmap) after G-35 dropped the gathered copy (~3·VLEN → ~VLEN + MaxFlowNum per slot — a real saving the set quantifies).
- Determinism (det=1), I5's one-call-per-interface rule with the F6-4 no-carve-out hardening, and the fixed-priority arbitrations are all directly synthesizable forms.

**Costs worth noting (not defects):**
- Six per-thread frontier prefix walks + the commit-pointer fold re-scans up to `VSQSize` entries per cycle each; in RTL these pipeline into one shared pass, but the spec's "fold is recomputed, never stored-and-re-based" form should be read as a per-cycle scan budget (the set says exactly this — good).
- The per-cflow `write_addr` (up to 3 calls/cycle, producer-dedicated ports, aggregated FreeList confirm) plus the per-cflow RAW fire and the per-entry element-set write into the data buffer make the STA s1 a wide multi-output stage; the `psLsElem`-cycle STA occupancy it buys is the honest cost of per-cflow delivery (recorded as such).
- The `+3` settle constant in PSQ (`raw_check_settled`) duplicates RAW's P0–P3 depth — the file itself flags the change-coupling; a RAW-exported settle signal would remove the duplication (P3 suggestion).

---

## 7. Prioritized issue list

**P1 (must fix before implementation/cutover):**
1. Discharge the replay/search liveness proof (R-A) with the written argument + adversarial test; do not let "waiting dissolution" stand as the proof.
2. Reconcile the frontier count to six at Parent §3.4 and Block I17 (C-1); re-run Gate 2.
3. Centralize the liveness gate into the compare primitive (R-B).
4. Cutover pass to flatten the amendment overlay (K-1) — the set is otherwise unreadable at implementation time.
5. State the `NSQSize` re-derivation (currently open in three files; the parent's own NSQ state is bounded by an unstated number).
6. Land the I8 test set (242 of 243 files missing) and the `g-21` monotonicity test; until then the set's own status banner must keep saying Gate 2/I8 not green (it does — keep it that way).

**P2 (should fix):**
7. Derive the MergeBuffer beat/fault bound (C-3); fix the `resp_frontier` consumer wording (C-2); add the MB bound + re-issue rate to Block §9's assumptions register.
8. Land or explicitly de-scope the six external dependencies (W33 IQ mirror, commit-gate form, Dispatch deferred insertion, ReadOperand/WriteBack batches, DTLBProbeCL E2 addendum) — each is declared, but the frozen surface is not implementable against "parked" neighbors.
9. Soak the 2026-11-04 accept-release ruling (R-C) first in the parity suite.
10. Canonical-names table per file (K-2).

**P3 (nice to have):**
11. Export a RAW settle signal instead of the duplicated `+3` countdown; dedupe the duplicated PSQ §3.9 clause; prominent `rob_head` note on `commit_stores`.

---

## 8. Performance and cost improvement suggestions

All suggestions are grounded in stated parameters; none changes the correctness contract.

- **S-1 — raise the vector cflow pacing.** `FlowIssueRate = 1` cflow/cycle/pipeline plus `DcacheWritePorts = 1` means a 16-cflow uop (VLEN=128, worst case) takes ≥ 16 cycles to translate-generate and ≥ 16 to drain; at VLEN=512 (64 cflows) this dominates vector memory throughput. The DTLB census has headroom (`DTLBPorts = 7` vs. steady-state use of ≤ 3 + 1): allow a vector STA/LDU to issue 2–4 translates/cycle for cflows on distinct lines (the pacer exists precisely because a same-page burst would exceed it; a per-line split respects the DTLB's real constraint). Cost: wider translate-issue mux + slightly wider `generation_alloc` arbitration. Re-derive `alloc_width` only if generation width grows.
- **S-2 — widen the store drain.** `DcacheWritePorts = 1` (K = 1 beat in flight per VSQ entry) is the drain bottleneck; the K-beat machinery is already parameterized — `K = 2` costs one more outstanding-beat record class and one more write port, and directly halves vector-store drain time.
- **S-3 — merge the two-frontier publication.** The set records (honestly) that `retire_ready` and `visibility` folds coincide extensionally and keeps both for documentation reasons. In hardware, compute one prefix walk and derive both publications (they differ only in candidate-set presentation); six walks → five.
- **S-4 — drop the always-2 scalar reservation (optional, trades dispatch guarantee for steady-state credit pressure).** The existing PSQ-full search already handles allocation failure at the STA edge with self-replay; reserving 1 credit at dispatch and letting the rare cross-line store take its second credit at STA (falling back to the search/park path it already has) removes the per-aligned-store release event and halves scalar credit pressure. Trade-off to weigh: dispatch-time admission no longer bounds the scalar worst case, so a stream of cross-line stores shifts back-pressure from dispatch to STA — measure before adopting.
- **S-5 — two-entry forward merge for the same-uop pair.** `incomplete → C_SMF` replay fires exactly when two same-uop cflows jointly cover the request (I16 forbids them matching as one). Since same-uop pairs are the only legal co-covering case, a 2-entry merge (union the bitmaps of the two youngest same-uop matches) closes frequent vector strided/segment forwards without a replay round-trip. Cost: slightly wider CAM reduction logic; guarded by the same I16 rule.
- **S-6 — compress the MergeBuffer slot.** After G-35 the slot still latches `mask[VLEN]` + `old_vd[VLEN]` per uop. The mask is consumed only through the participation test and the first-arrival policy; storing it as 1 bit per SEW element (VLEN/SEW ≤ 64) and `old_vd` only until first arrival (it is consumed once) reclaims ~VLEN bits/slot.
- **S-7 — hardware fold sharing.** The commit-pointer fold, the six frontier walks, and `sq_empty`'s two-conjunct derivation all walk the same VSQ/PSQ committed state in the same cycle; one shared owner-filtered pass publishing all eight derived values is the natural RTL shape (the spec's per-fold presentation should not be read as per-fold hardware).
- **S-8 — NSQ promotion width.** Promotion is one head/cycle; under sustained credit starvation this serializes recovery. A 2-entry promotion width (same per-owner FIFO rule, both heads tested against the running `avail`) is a small arbiter change with bounded benefit; keep 1/cycle if the parity window shows the park case is rare.

---

## 9. Closing judgment

Against the set's own fourteen-point quality gate: items 1–9 and 11–14 are substantially met (with the exceptions itemized above — the monotonicity proof, the test set, and the six-frontier publication drift); item 10 (traceability to gem5 C++) is intentionally re-aimed at XiangShan and is met in that frame with gem5 deviations labeled. Item 13 (HW-friendly) is the strongest dimension; item 12's spirit (no change-history narrative) is the weakest. The design itself — per-uop ledgers, credit metering, visibility-keyed RAW, mark-and-drain squash, and the cflow/bank-map vector path — is coherent, internally cross-checked to an unusual degree, and implementable; the remaining work is proof discharge (liveness, monotonicity), the parent-side 2026-11-04 conformance, and one merciless editing pass.

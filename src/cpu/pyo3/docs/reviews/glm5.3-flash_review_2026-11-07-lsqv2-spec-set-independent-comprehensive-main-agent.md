# LSQv2 Spec-Set Independent Comprehensive Review — Main Agent, 2026-11-07

**Scope reviewed:** the 15 LSQv2 files in `src/cpu/pyo3/docs/block_spec_cl/` — `LSQv2_Block_Spec.md` plus the 13 `*_SubBlock_Spec.md` files and `LSQv2_TestbenchInjection_Spec.md` (≈2.6 MB / ≈3,900 lines of very long lines).
**Review dimensions:** consistency · clarity · self-containedness · logical coherence · functional correctness · hardware-implementation friendliness.
**Independence:** no prior review in `docs/reviews/` was opened. All findings below were derived by direct reading and cross-checking of the spec set itself.
**Reviewer coverage note (honesty):** read in full — Block, Parent, PSQ (§1–§5, incl. §3.0–§3.9), VSQ (§1–§3.6), VLQ (§3.1–§3.6), LRQ/Replay (§3.1–§3.9), RAW (§1–§4), RAR (§1–§5), LoadUnit (§1.0–§3.5, incl. §3.1a), StoreUnit (§3.1–§3.2, incl. §3.1a), MergeBuffer (§1.0–§3.4), LQSupport (§1–§5). Read only via the Block-level census and cross-references: VectorLSQ, StoreSetCL, TestbenchInjection bodies, and the §6/§7/§8 delta tables of the sub-blocks. Findings that depend on those files are marked as such.

---

## 0. Verdict summary

**The architecture is functionally sound as specified.** The memory-ordering model (RAR release/flushAfter + RAW registration keyed on the `visibility` condition + per-uop ordering gates with the per-frontier operand split + the R1-amended store-retire program-order hold) is internally consistent across all files that state it, the known correctness holes (pre-STA vacuity M1, partial-run arrival C-E37, the F1-A settled-escape wedge, the placeholder/zero-participation pins) are closed by mechanisms that are stated consistently in their definition homes, and the credit/conservation arithmetic checks out (five mutators, `-nsLsElem + (nsLsElem−psLsElem) + psLsElem = 0`). The vector pipeline (uop → flows → cflows, per-cflow `write_addr`, per-entry `elem_to_cflow` in the PSQ data buffer, first-arrival whole-register initialisation, zero-participation vacuous completions on both load and store sides) is coherent end to end.

**It is not, however, a clean read, and it is not yet provably complete.** The dominant defects are documentation-shape defects (amendment archaeology interleaved with normative text; deep cite-chains), one undeclared external interface (the vector register-file partial-write path), two genuine cross-file rule conflicts around per-cycle call discipline (`reserve_credits` shape; `uop_drained` call model), one unowned width (`iq_completion_port_width`, "value TBD"), and a set of explicitly owed proofs (post-ORB liveness, frontier monotonicity, eorn readings) that the set honestly flags as undischarged.

Severity tags: **[H]** should be fixed before implementation cutover; **[M]** fix in the next pass; **[L]** cosmetic/hygiene.

---

## 1. Consistency findings

### 1.1 [H] `reserve_credits` payload bound — three files state three different shapes
- Block §2.6: "`reserve_credits` is keyed by `vsq_id` — `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`".
- Parent §1.2b W1f: "`(tid, [(vsq_id, nsLsElem)] ≤ 2)` — two at the ruled draw-rate width (ADR §20 G-55)"; Parent §3.1 #2: "≤ 2 per call … ≤ `StoreInsertPorts` reservations per cycle **across calls**".
- PSQ §1.1: "**ONE VEC CALL per cycle**, up to 2 pairs"; PSQ §3.0: "the ≤ `StoreInsertPorts` figure is the per-cycle reservation total **across the cycle's calls**".

As written these cannot all hold. If there is ONE call per cycle with ≤ 2 pairs, the per-cycle reservation total is ≤ 2, not ≤ `StoreInsertPorts` = 4, and the §2.6/G-27 bundle-bound reasoning (worst bundle `{16,2,2,2}` = 4 stores, one per insert port) requires 4 reservations in flight in a bundle. If instead there are multiple calls per cycle ("across calls", the "two-call decrement" of dispatch-edge + NSQ-promotion-edge in Parent §3.1 #2/§3.6 rule 2), that is repeated calls on one interface, which Block §0 I5/F6-4 forbids absent a declared multi-interface (the multi-interface escape exists — `write_addr` uses it — but `reserve_credits` never declares it). Not a correctness bug (the 22-credit bound still holds as an upper bound over two cycles), but the interface shape is undetermined and three files disagree. **Fix:** pick one form (recommended: multi-interface, one port per insert lane, ≤ 2 pairs each, per-cycle total ≤ `StoreInsertPorts`), state it once in Block §2.6, and align W1f/PSQ §1.1/§3.0.

### 1.2 [M] `uop_drained(tid, vsq_id)` — per-pop call model conflicts with I5
W20 (Parent §1.2b) fires one call per drain pop; Block §6.2 step 6 says explicitly "the PSQ pop rate is the call count per cycle, not a vector width". The outstanding-beat table permits more than one entry to complete in a cycle, so two or more pops (hence calls) in one cycle are legal — a direct instance of the multi-call that I5/F6-4 forbids with "no I5 carve-out". The set resolved the same class of conflict elsewhere by vec consolidation (`set_can_wb` is "ONE VEC CALL per cycle") or multi-interface (`write_addr`). **Fix:** either declare `uop_drained` vec-form (≤ pop-rate/cycle, consistent with VSQ §3.2 #1a's "≤ N entries/cycle" bound) or multi-interface; today the text and I5 contradict.

### 1.3 [M] `iq_completion_port_width` (the `W` of `fu_real_complete`) is "value TBD"
Block §3.1 (`fu_real_complete` row) and Parent W23 both leave `W` TBD, while §2 declares itself the single source of every constant (I2) and the set deliberately stated the values of other foreign parameters (`MaxThreads = 1`, `SSID = 6`). The set's own S1a precedent ("the gap was the *unstated value*") applies here. **Fix:** give `W` a §2 row (even as a declared-IQ-owned value like `VectorLsIqSize`).

### 1.4 [L] Stale census line inside Parent §7
Parent §7 says "the §1.2b row census is a **W1a–W1f, W2–W24** index"; §1.2b and §6 (`test_wrow_census.py`) both state 48 rows (W1a–W1g, W2–W25, W26–W35, plus six suffixed). The §7 sentence predates the W1g/W25+ additions. Cosmetic but it is exactly the kind of internal drift the set's own sweeps are meant to catch.

### 1.5 [L] Deprecated width spelling still live in a home file
Block §2 declares `VsIdxW` a deprecated alias of `SQIdxW`; VSQ §1.3's `age_matrix` row still keys the description on "the `m = VsIdxW + 2` sequence number". Acknowledged-alias discipline covers it, but the alias survives in a definition-adjacent site.

### 1.6 [L] Unvalidated bounds marked as assumptions
MergeBuffer §1.1: the `cflow_return_beat` / `cflow_return_fault` per-cycle bounds are annotated "≤ `LoadPorts` vector cflows **(assumed — no in-set derivation located; architect to confirm/derive)**". Honest, but it is an open census item on a hot path.

### 1.7 Verified-consistent seams (positive findings)
To be explicit about what was checked and holds:
- The **six VSQ-id frontiers** (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`) are named identically and count identically at Block §0/§3.6, Parent §1.2a/§3.4 and PSQ §3.8, with the three-home agreement note ("this section governs in case of drift") and per-frontier consumer split (BLK-01) present at all three.
- The **`sta_done` conjunct (ADR §20 M1)** appears with the same semantics (set at the `write_addr` edge; cleared at the admission edge; three cases PRE-STA HOLDS / DRAINED LEAVES / EXCEPTING PASSES) at Block §0/§2.6/§6.2, PSQ §2/§3.1/§3.4/§3.8, Parent §3.4, VSQ §3.2 #1b, LoadUnit §1.3.
- **Squash fan-out**: ROB-slot boundary + `vsq_snap`/`lq_snap` sidebands + `include` selection is stated identically in Block §6.6, Parent §3.2 (orders 1–8c), VLQ §3.4, VSQ §3.3, PSQ §3.7, LRQ §3.5, RAW/RAR §1.1 (via LQSupport §3.6), MergeBuffer §3.3 — with no `uop_idx` anywhere and per-owner `tid` conjuncts on all shared structures.
- **TLBI**: mark-time epoch advance (G-30), mark-driven re-arm (G-10), per-request `tlb_hint` wake for `C_TM` (G-7(i)), load-side-only `stale_epoch` tag (g-P10), G-16 echo holds on LRQ `lrq_idx` and VLQ `lq_idx`, and the two-sided `stale_count` aggregation all agree across Block §6.7, Parent §1.2a/§2/§3.4, LRQ §3.6, PSQ §3.9, LoadUnit §3.10.
- **Credit conservation**: the five-mutator list, the zero-participation same-edge release with the two cancel-return latches, the G-1 partial-run residual `psLsElem_latched − k`, and data-only no-credit movement are stated compatibly in Block §0/§2.6, PSQ §3.0/§3.2/§3.7, Parent §3.1 #2/W19, StoreUnit §3.1a/§3.2.
- **Numeric internal checks pass**: `P0Slots = (2+1)+1 = 4` matches RAW §2/§3.3's census; `DTLBPorts = 3+2+1+1 = 7`; `PSQCredits` 80 ≥ 22 and 24 ≥ 22; `120 % 4 == 0`, `24 % 4 == 0` for every FreeList instance's size; the predicate-usage census (58+117+65 = 240) is arithmetically closed; VSQIdW = 9 ⇒ safe distance 256 vs window 128; LQIdW = 9 ⇒ 256 vs 240 with the "distance, not modulus" correction.

---

## 2. Self-containedness findings

### 2.1 [H] The vector register-file (VRF) partial-write interface is undeclared
ADR §20 G-35 (as landed by C-F03) routes every vector-load cflow beat LoadUnit → MergeBuffer, and the **MergeBuffer is the SOLE writer of the VRF partial beats** ("write the byte into the renamed destination register", MergeBuffer §3.1 #2; LoadUnit §3.1a #4 "this block performs no VRF write itself"). But no interface for that write exists anywhere in the set:
- Block §3.1's external-port census has no VRF/PhysRegFile write row;
- MergeBuffer §1.2's output list (`create_vec_load`, VLQ mark, `dst_initialised_set`, `mb_free_count`) has none;
- Block §9's scope statement enumerates the LSQ's call peers ("WriteBack bundle ports, IEW violation, DTLB, D-Cache/TB responder, IQ completion ports, scoreboard, TLBI controller, backward bus") — PhysRegFile/VRF is not among them.

An implementer wiring the MergeBuffer cannot derive the transport (CalleeIfcCL call? parent bridge? per-byte write-enable granularity?), and the §9 scope statement is violated by the mechanism as written. This is the set's largest self-containedness gap. **Fix:** declare the VRF partial-write surface (port, payload = `(tid, dest_vec_reg, byte-key set, data)`, bound, and whether it is parent-bridged), and add PhysRegFile/VRF to §9's peer list.

### 2.2 [M] Single-homing is rigorous but chains are deep
The set's stated self-containedness claim — "every rule needed to implement this block is stated here or in one of the 14 sub-block / injection specs" — holds at set level, and the homes are designated with "governs in case of drift" notes. But a single rule commonly requires 3–5 files: the six frontiers (Block §0 vocabulary → PSQ §3.8 definitions → Parent §3.4 publication → consumers in RAW/LRQ/VSQ), the retire gate (Block I4 → VSQ §3.2 #1b → PSQ §3.4 → Parent W12), admission (Block I1 → Parent §3.1 #2 → PSQ §3.0). This is a deliberate anti-drift trade, not a defect, but it means **no single file is implementable alone**; the claim should be read (and perhaps worded) as set-level only.

### 2.3 [M] ADR-anchored rationale debt
Several load-bearing rationales live only in ADR text or are explicitly owed: the post-ORB liveness obligation is transferred "undischarged" with "no replacement proof asserted" (Block §8, PSQ §3.5/§3.0); the eorn threshold readings are "proof owed"; the `raw_check_settled` +3 countdown is "flagged for the user's overrule". The spec set is honest about these, but a reader seeking *why* for the ORB-replacement scheme must reconstruct it from ADR 0044 + three spec files.

### 2.4 [L] Frozen-surface discipline is good
The v1-frozen vs v2-contract split for `execute_load`/`execute_store_addr` (C-E28), the vestigial-field dispositions (`predicated`, `squashed`, `boundary_pos=None`), and the seqnum-ban scope note (C-A13) are models of how to keep a frozen surface auditable. `snoop_inv` was added to the census by BLK-06 — the one formerly-missing frozen port is now listed.

---

## 3. Clarity findings

### 3.1 [M] Amendment archaeology is interleaved with normative text
Nearly every normative paragraph carries inline strike-through history, dated rulings (`RULED 2026-11-05, option (c)`), and supersession notes. Extracting the *effective* rule requires filtering `~~…~~`, `[SUPERSEDED…]`, and "STRUCK (ADR …)" at every sentence. This is auditable and honest, and the strike-notes often carry the reason the current form is what it is — but the effective-rule density is low: e.g. Block §0's `is_before` row or the `sta_done` row each require reading ~1,500 words to retain ~200 words of rule. A machine-generated "current-form" projection (the strike-notes already carry the ids a tool would need) would materially reduce review and implementation cost. **Recommendation, not a correctness defect.**

### 3.2 [M] The alias web is disciplined but heavy
`uop_id` vs the architectural `(rob_idx, uopIdx)`; `vsq_id`/`sq_idx`/`sq_phys_idx`; `raw-check-complete`/`raw_check_complete`/`check_complete`; `tlb_hint`/`cflow_hint`/`tlb_hint_id`; `sq_snap`/`vsq_snap`; `ld_wb_ptr`/`ldWbPtr`; `stale`/`no_valid_translation`. Each is acknowledged, single-homed, and most carry an explicit "do not conflate" warning — the discipline is good; the count is high and occasionally a reader must re-verify which alias a sentence uses (e.g. PSQ §3.7's `vsq_id` vs Block §0's three-spelling glossary).

### 3.3 [L] Line lengths
Files average 350–900 bytes/line (several lines exceed 3 KB). This hurts diff review, the set's own grep-based gates, and any column-constrained reader. The hygiene section mandates CRLF=0 but not line-length.

### 3.4 Positive clarity practices worth keeping
- The **"three cases must not be conflated"** warnings (PRE-STA / DRAINED / EXCEPTING) are repeated at every site that could conflate them.
- The **per-frontier consumer split (BLK-01)** states the concrete 3-cycle divergence (`st_addr_ready` vs `visibility`) that motivated it.
- **Numeric self-audits** embedded in text (usage counts, tier arithmetic, P0Slots derivation) are checkable and correct.
- **Honest status banners** (I8 PENDING, Gate 2 not green, g-21 UNMET, "the proof is owed") — the set never lets an unmet gate read as met.
- The **staging forks and pacing rulings** (C-A14 s0a/s0b, D2 store-side fork, FlowIssueRate/alloc_width pair) each state why the split exists and where the kernel is shared.

---

## 4. Logical coherence / functional correctness

### 4.1 The ordering model is sound and closed
- **RAR**: registration condition `is_after(lq_idx, ld_wb_ptr)`; age key corrected to `lq_idx` at `LQIdW` (the H18 fix is real — a `rob_idx`-keyed compare cannot fire within one instruction under D-1=B); born-released fold with `data_valid=False` constant from the sole caller (dead term retained deliberately, with a test obligation); staged query (G-37) with the LoadUnit s3 park absorbing the deferral; flushAfter preserves the older (querying) load's result (W2-PF05(a) identification is coherent).
- **RAW**: registration/release keyed on the `visibility` condition; P0 age `is_after(entries[i].sq_snap, S.vsq_id)` — the MC-13 re-key is forced (the PSQ-side fire holds no `rob_idx`) and correct; the G-36 same-pass bypass closes the same-cycle register/writeback window that `num_w_delay=2` would otherwise open (the matched-delay argument at RAW §4 is coherent and now has no hole); intra-uop guard at P1 only; oldest-wins merge with per-thread round-robin; once-per-(cflow, epoch) at all fire sites.
- **The load-side hold** is produced entirely by R1-amended's store-retire gate (a not-yet-PSQ-resident / replay-limbo / pre-STA store holds the ROB head), with the RAW nuke (squash + refetch, fresh dynamic instance) as the repair — the row-6b park is struck consistently at every site that used to carry it (LoadUnit §3.4/§3.5, LRQ §3.2a, RAW, Block §6.1/§6.4), and §3.2a's "why the replacement is sound" argument is correct: under the old gate a load withheld from completion; under the new one it completes and is nuked.
- **Store retire vs free vs drain** (R4 + M3 + G-21 + F05(d)): retire (`set_can_wb` on the VSQ entry, pointer advance, entry stays `allocated`) vs FREE/DEALLOC (whole link list drained ∧ freed ∧ all resps arrived; two triggers + the G-42 async landing) are two events on two pointers with the `state_dealloc_ptr ≤ state_retire_ptr` invariant now argued for every class (the counterexample that broke it was withdrawn with a stated reason: no rule re-sets `allocated` after a cancel). The drain cursor defers parked nodes without stalling (G-26) — the wedge argument is stated and correct.
- **AMO/LR/SC**: `sq_snap` sampled pre-own-reserve breaks the drain⇐RMW⇐load⇐drain cycle structurally; the forward window is provably empty at pass (drained entries are never candidates; own half excluded by the `sq_snap` boundary; the `pair_vsq_ref` guard covers the general case); the C-C21 two-write form (STD capture with `dataValid` held + resolution write) composes with the STD gate (`amo_std_done`) so `rs2` is resident before the read; C-8 NC-atomic fault and C-9 misaligned raise remove the fragment machinery entirely.
- **TLBI**: the G-30 mark-time epoch advance plus the G-10 mark-driven re-arm plus the per-request `tlb_hint` wake form a self-consistent trio; the doomed-response case is handled by the post-mark tag; `tlbi_sync_comp` has producers on both sides.

### 4.2 The one significant open correctness debt: the post-ORB liveness proof
The ORB deletion (ADR 0044) removed the promote/evict machinery *and* the liveness invariant that made the amended retire gate provably satisfiable. The replacement is the PSQ-full search + NSQ self-replay + waiting dissolution. The mechanism is plausible and its wait-arm chain is stated (PSQ §3.1), but the set says, twice, that **the progress argument is owed and not discharged** (PSQ §3.5: "no deadlock is claimed here beyond the Q15 waiting composition — its replacement is undischarged"; PSQ §3.0: "the proof of these readings is owed"; Block §8: "no replacement proof is asserted in this file"). Related owed items: the eorn threshold-form readings, the six-frontier monotonicity proof (`g-21`, test file does not exist), and the `retire_ready`-vs-`visibility` extensional-coincidence claim (Parent §3.4 states it as "RULED, keep distinct"). **[H] for cutover:** this proof is the correctness spine of the store path; it should be written (or the search's self-replay arm proven terminating) before the design is frozen, not after.

### 4.3 Vacuity/pin holes — all closed, consistently
- M1 `sta_done` (pre-STA vacuity), C-E37 `addr_arrived_cnt` (partial-run vacuity), the F1-A settled escape (drained re-admission wedge), BLK-1 placeholder exclusion (FENCE wedge), G-12/G-21 zero-participation carve-out (`psLsElem = 0` settled-empty test), and PAR-5's `sq_empty` barrier conjunct are each stated at their definition homes and consumed compatibly everywhere checked.
- The FREE-follows-RETIRE ordering (G-21) now has a stated three-point argument; the "cancel-then-survive" counterexample was withdrawn with the observation that no rule re-sets `allocated` after a cancel.

### 4.4 Smaller correctness observations
- **[L] `raw_check_settled` change-coupling**: the PSQ-local `+3` countdown duplicates RAW's P0–P3 depth. The set flags it ("a RAW pipeline change must update this countdown") and marks it derivation-for-overrule. Acceptable for the CL model; in RTL this wants a RAW-exported settle signal or a shared constant.
- **[L] LoadUnit park occupancy**: a parked pass holds its pipeline instance and blocks that instance's s0/s1. With `LoadPorts = 3` instances, three long D-Cache waits stall all load issue (backpressure, not deadlock; the fallback `C_DM` cause is recorded). The RAR-slot-valid hold (5b) and the C-C16 replay gate compose correctly.
- **[L] `born-released` fold's `data_valid` term is dead** (the sole caller presents False) — retained as XS-verbatim with a test; fine, but it is dead logic by construction and the set says so.
- **[L] The NSQ-full admission term is unreachable by construction** (holders ≤ live VSQ entries = `NSQSize`); harmless belt-and-braces, worth a one-line note.

---

## 5. Hardware-implementation friendliness

**Favourable:**
- **Bounded walks everywhere, with stated per-cycle bounds and resume state**: VSQ retire ≤ `uopNum_max`; VSQ dealloc ≤ `N + uopNum_max` + echo-paced landings; VLQ dequeue ≤ `VLQSize` with a stop-at-first-hole; PSQ drain ≤ `DcacheWritePorts`; frontier folds as one per-entry fact-vector evaluation + seven prefix reductions over a shared ready mask (W3-F07) instead of seven per-fold evaluations; PSQ-full search as a precomputed victim bitmask + youngest-set-bit selection in one combinational pass. These are genuinely RTL-shaped statements, rare in CL specs.
- **Per-cycle call bounds and multi-interface escapes** (`write_addr` per STA lane; vec-form `set_can_wb`; block-level vec query bundle with slot-indexed responses) — the I5 discipline is mostly engineered-around rather than violated. The two violations found (§1.1, §1.2 above) are the exceptions to fix.
- **CAM discipline with explicit write-latency pairing** (`num_w_delay` 1/2 and the matched-delay argument; the G-36 bypass closing the residual window), **two-phase FreeList** with a `free_width` drain and `size % free_width == 0` checked per tier, and **monotone extended counters** for every ring (no modular wrap arithmetic).
- **Identity hygiene**: `uop_id = (entry_id, uop_idx)` under D-1=B; `cflow_hint`/`tlb_hint` attribution replacing tag-keyed response matching; the `entry_id` filter guarding MB slots against sibling reuse — each closes a real alias class, and each is testable.

**Concerns:**
- **[M] Width/area hot spots are named but not always budgeted**: the Q-5′ pending table is 15 fields × 2×`VLQSize` records with a parallel `rob_idx`-range clear (≤ `VLQSize` compares/cycle) — stated, cost-acknowledged; the PSQ per-entry `data` buffer is dual-tenant (element set → data) which saves a map array but serialises the STD router behind `write_addr` tenancy — workable, but the router must respect the tenancy window ("no reader may touch the buffer in that window except the STD router") — an RTL ordering hazard worth an assert.
- **[M] Store-side throughput**: a vector store uop occupies its STA lane for up to `MaxFlowNum` cycles (FlowIssueRate = 1); with `VStoreAddrPorts = 1`, worst-case vector-store issue is 1 uop/16 cycles. Recorded as an accepted cost; a perf-sensitive tier should re-derive it.
- **[L] Wide buses**: `LoadToDCacheReq`/`StoreToDCacheReq` carry `VLEN`-wide data + a 64-bit bank map + `cflow_hint`; `execute_vec_load` carries `old_vd[VLEN]`. Consistent with one-beat-per-cflow, but the VLEN=512 tier doubles the beat — the tier table does not revisit port widths (only `DcacheReadPorts`/`DcacheWritePorts` are fixed at 3/1 across tiers).
- **[L] The undeclared VRF write path (§2.1) is also an HW question** — per-byte write enables into a vector register file from the MB need a defined port and grant discipline.

---

## 6. Validation state (what the set itself admits)

The set is unusually honest; for the record, these are open **by its own statement**: I8 PENDING (exactly 1 of 251 distinct test files exists on disk); the 15 test-plan files deferred (0/15 exist, by ruling); Gate 2 tool not green (mismatch/unresolved rows; `W19b` unresolved by design); `g-21` frontier-monotonicity proof UNMET; the post-ORB liveness proof owed; cflow beat/fault bounds assumed; six frontier samplers owed; `L1_HIT_LAT`/`L2_HIT_LAT` unvalued; LRQ re-issue rate assumed (1/cycle); `iq_completion_port_width` TBD; several derivations explicitly "flagged for the user's overrule" (P0Slots value, `raw_check_settled` exactness, cursor-state ownership, F05(d) bound survival).

**Consequence for this review**: the architecture-level verdict in §0 rests on the text's internal coherence, not on any executed test. The validation plan's shape is good (red-first I8, gate tools, config sweeps, adversarial split-law matrix) but is essentially unexecuted.

---

## 7. Recommendation list (ordered)

1. **[H]** Write (or formally adopt) the post-ORB store-path liveness proof: PSQ-full search termination + self-replay progress + `retire_ready`/`psq_cmt_ptr` hold dissolution. This is the set's only unproven correctness spine.
2. **[H]** Declare the MergeBuffer→VRF partial-write interface (port, payload, bound, bridge) and add PhysRegFile/VRF to Block §9's peer list.
3. **[H]** Reconcile the `reserve_credits` interface shape (one call ≤2 pairs vs ≤`StoreInsertPorts` across calls vs multi-interface) across Block §2.6 / Parent W1f+§3.1 #2+§3.6 / PSQ §1.1+§3.0.
4. **[M]** Give `uop_drained` a vec-form or multi-interface declaration consistent with I5.
5. **[M]** State `iq_completion_port_width` in §2 (value or declared-foreign-with-value, per the S1a precedent).
6. **[M]** Derive or rule the MB return-beat/fault per-cycle bounds (currently "assumed").
7. **[L]** Fix Parent §7's stale W-row census line; purge the `VsIdxW` alias from VSQ §1.3; consider a line-length hygiene rule and a generated "current-form" projection of the strike-laden normative text.

---

## 8. Bottom line

**Consistent:** yes, with two concrete rule-shape conflicts (§1.1, §1.2) and one stale census line — all fixable editorially; the deep structures (frontiers, credits, squash, TLBI, vector identity) agree across every file that states them.
**Clear:** the *content* is unambiguous once extracted; the *form* (amendment archaeology, alias density, line length) makes that extraction expensive. A current-form projection would resolve most of it without losing auditability.
**Self-contained:** as a 15-file set, yes (modulo the undeclared VRF write path and the explicitly-owed ADR-anchored proofs); as any single file, no — and the set says so.
**Logically coherent:** yes — the ordering model, the retire/free/drain split, the credit ledger, and the vector cflow pipeline each close.
**Functionally correct:** as specified, with the reservation that the post-ORB liveness argument is owed and the validation suite is unexecuted. The known hole classes (vacuity, pinning, aliasing, reuse-after-kill) each have a stated, mechanically-checkable closure.
**HW friendly:** above-average for a CL spec — bounded walks, explicit per-cycle bounds, combinational selection shapes, and named accepted costs; the open items are the call-discipline conflicts, the VRF write port, and store-lane throughput at scale.

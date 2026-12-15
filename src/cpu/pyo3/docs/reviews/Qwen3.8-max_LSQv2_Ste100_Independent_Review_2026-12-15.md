# LSQv2 Spec Set (ste100) — Independent Consolidated Review

- **Date:** 2026-12-15
- **Reviewer:** main agent (single reviewer, no sub-agents)
- **Material reviewed:** all 15 files matching `block_spec_cl_ste100/LSQv2*` (~4,213 lines):
  - `LSQv2_Block_Spec.md` (block skeleton, §0 vocabulary/invariants, §2 parameters, §3 contract, §5 memoryType, §6 flows)
  - `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_LoadUnit_SubBlock_Spec.md`, `LSQv2_StoreUnit_SubBlock_Spec.md`
  - `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`
  - `LSQv2_LoadQueueRAR_SubBlock_Spec.md`, `LSQv2_LoadQueueRAW_SubBlock_Spec.md`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md`
  - `LSQv2_MergeBuffer_SubBlock_Spec.md`, `LSQv2_VectorLSQ_SubBlock_Spec.md`, `LSQv2_StoreSetCL_SubBlock_Spec.md`
  - `LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_TestbenchInjection_Spec.md`
- **Independence statement:** this review was produced without reading any other reviewer's report in `reviews/` and without reading the original copies under `block_spec_cl/`. Only the ste100 spec texts above were read (plus two mechanical greps for signal names whose hits on non-spec files were not used).

---

## 1. Executive summary

**Verdict.** The LSQv2 ste100 spec set is an unusually mature, internally disciplined cycle-level contract. The core architecture — per-uop virtual ledgers (VLQ/VSQ) over a per-cflow physical layer (LRQ/PSQ), a single VSQ-id age space with six published ordering frontiers, registration-based RAW with a visibility condition, release-marked RAR, credit reservation with STA-time release, post-commit per-uop drain, and a gather-free MergeBuffer — is **functionally coherent as specified**: I found no mechanism-level deadlock, no correctness hole in the ordering/visibility/repair machinery, and the credit, aliasing, and lifetime arguments close under their stated premises.

The set is **not fully consistent in its details**. I found **4 major inconsistencies** (each a real hazard for an implementer who follows one file over another) and **~10 minor cross-file misalignments**, listed with locations and fixes in §3–§4. The most consequential are:

1. `set_store_delivery_done` is never assigned a producer for **zero-participation vector store uops** (VectorLSQ says the coalesce edge fires it; StoreUnit's coalesce edge does not list it) — a potential permanent IQ-entry leak for that uop class.
2. `dcache_load_pa_rdy[bank]`, the `C_DM` ready gate consumed by the LRQ, has **no declared producer anywhere** in the set.
3. Block §0's drain-eligibility formula omits the `nc_sc_ready` term that PSQ §3.5 requires (NC SC beats issue ahead of resolution).
4. Parent §3.4's claim that `visibility` and `retire_ready` "coincide in value on every entry" is contradicted by the placeholder/barrier rules the same set states.

**Hardware friendliness.** The architecture is largely implementation-friendly (free-list physical queues, uniform forwarding key, registered CAM responses, no gathered vector data buffer, structural TLBI freshness instead of epochs, direct-indexed predictor tables). The main cost/timing risks are the seven per-cycle combinational frontier folds over up to 128 entries, the "pre-computed age matrix" formulation (which should be a comparator, not a stored 128×128 matrix), and the multi-port hashed CAMs. Details and cost-reduction suggestions are in §7.

**Performance.** The accepted-cost records (1-beat/cycle drain, 1-cflow/cycle generation and translation, ROB-head commit hold behind un-translated stores, NSQ wait-behind convoys) are all explicit and deadlock-free, but several are worth revisiting as knobs; suggestions are in §8.

---

## 2. Architecture assessment — logical coherence by mechanism

This section walks the load-bearing mechanisms and states whether the logic closes. References use `File §x.y`.

### 2.1 Identity and age spaces — coherent
- One VSQ-id age space (`VSQIdW = n+2`), one VLQ age space (`LQIdW`), sign-of-subtraction predicates defined once (Block §0), consumed everywhere. The `(n+2)` extension, the safe distance `2^(m−1)`, the span assert `≤ VSQSize` (VSQ §3.3b, Block §0 I19), and the **liveness gate** (never compare a stale target; read `allocated ∧ ¬marked` first) form a complete no-alias package. The `sq_snap` exemption (frontier bound, not stored id) is stated consistently at every compare site (LRQ §3.2, RAW §3.2 #4, StoreSetCL §3.1 #3, RAR §3.3 #4, VSQ §3.3b).
- The `uop_id := (entry_id, uop_idx)` record key and the one-time `(rob_idx, uopIdx) → uop_id` resolution (store side `vsq_id_of`, load side port-carried `lq_idx`) are stated consistently; no `rob_idx`-only per-uop keying survives anywhere I checked.

### 2.2 Credits and PSQ admission — coherent and conserving
- Five exhaustive mutators of `free_credits` (PSQ §3.0), single storage site, parent reads combinationally and holds no credit FF. Scalar lifetime arithmetic (−2/+1/+1 aligned, −2/+0/+1/+1 cross-line) nets zero. Cancel-return branches keyed on `sta_nsLsElem`-written (PSQ §3.7) correctly distinguish pre-STA, release-unfired, and release-fired uops, and the replay-free residual (`psLsElem − k`) closes the partial-run case (Block §2.6).
- The dispatch-bundle bound `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` holds at both tiers (80 ≥ 22 parity, 24 ≥ 22 minimal) because admission evaluates against a running `avail`, not a stale read. The minimal tier's `ORBSize = PSQSize/2` override exists exactly to buy the 2 credits the bound needs — the tier logic is careful and self-consistent.

### 2.3 Visibility, retire gate, and the `sta_done` doctrine — coherent
- The pre-STA vacuity problem (zero-cflow universals reading true before translation) is closed by the explicit `sta_done` conjunct on both retire-gate facts and on all five cflow-universe frontier folds, with the three carve-outs (zero-cflow placeholders, zero-participation stores, `has_exception` at-or-after-STA) each stated with its reason. The settled-escape discipline (drained/freed entries leave frontier candidate sets and are never re-admitted) is stated at every site that needs it and is the right fix for the otherwise-wedging re-inclusion.
- The program-order load hold (store-retire gate holds the ROB head; no load park; loads completing ahead are repaired by RAW nuke) is a consistent design choice with the repair path fully specified (fresh dynamic instance, fresh LRQ entry, operands re-read).

### 2.4 Forwarding — coherent
- Uniform key `{line PA, 64-bit byte-present bitmap}`, youngest match by VSQ-id age, intra-uop guard at the two match sites only, type gate (cacheable→cacheable only), five outcomes mapping cleanly onto `C_FF`/`C_SMF`/miss. Pending-SC reads as `¬dataValid`, `has_exception` entries are class-less, stale/Nacked entries are non-candidates. The `data_ready` fifth frontier for `C_FF` (instead of `drain`) is a genuine latency improvement with no new state.

### 2.5 RAW — coherent, with the race explicitly closed
- Registration/release keyed on the `visibility` frontier (one condition covering TLB-miss and replay-limbo stores) is the right key; the addr-ready form would release too early and the spec says so. The matched-delay pair (`num_w_delay = 2` + P0–P3 pipeline) plus the same-pass P0 bypass and the release-reads-committed-frontier timing note (RAW §3.2 #1) close the release-vs-detection race. Optimistic `datavalid` + index-based `revoke` is sound (non-productive passes withdraw; parked passes keep detection, which is required). The per-translation once-only detection discipline (site 1 STA/re-STA, site 3 deferred fire, `deferred_fired` + `alloc_gen` settle matching) is complete.

### 2.6 RAR — coherent and fail-safe
- Per-cflow registration riding the LRQ entry, `lq_idx` age key, `ld_wb_ptr` frontier free, liveness-gate free for cancel holes, born-released fold covering the CAM write hole (N−1, N releases), NC/device exemption, set-only `released`, 16-bit hash with false-positives-only direction. The two-arm repair (`include_anchor`) preserves the older load's result inter-instruction and flushes the anchor intra-instruction — consistent with Block §0 I14 and the `violation_signal.kind` vocabulary.

### 2.7 Replay (LRQ) — coherent and live
- Generation-side stall (no load-side NSQ/ORB), partial accept of the combined `generation_alloc`, banked selection with per-thread oldest + cross-thread RR, bounded stale drain, echo holds protecting `lrq_idx`/`lq_idx` lifetimes, `C_KILLED` hold-and-drop, and the LRQ-full squash-breaker with `breaker_pending` single-fire latch. Every cause has an external-progress wake (LRQ §3.8); the breaker discharges the all-residents-waiting-on-ROB-head occupancy. I found no replay livelock: `C_RAR`/`C_RAW` become-oldest disjuncts and the breaker together guarantee forward progress.

### 2.8 Squash/recovery — coherent
- One-cycle parallel mark, forward-only allocation, no pointer rollback, async physical frees, credits move only with slots, `squash ∩ canWB = ∅`, range starts carried as ROB-stored exclusive frontiers (`vsq_snap`/`lq_snap`) on sidebands, each child walking its own key space (no `rob_idx` CAM, no `uop_idx` on the fan-out). The echo-drop-paced async free (VLQ §3.3, VSQ §3.2 #1a landing (c), LRQ §3.5) is the right mechanism to keep ids unaliased while marked holes drain.

### 2.9 TLBI — coherent, epoch-free
- Stale-on-entry with structural freshness (load side: serialized one-outstanding per entry + condemned-response drop; store side: flagged `tlb_txn` slots, matched-and-dropped) is a clean elimination of epoch stamps. The retired-store exception (drain under old mapping) is architecturally sound and keeps `tlbi_sync_comp` from waiting on committed drains.

### 2.10 Vector completion path — coherent with one gap
- Gather-free MergeBuffer (per-element bitmap + first-arrival policy initialization + idempotent rewrite), per-uop completion and per-uop `create_vec_load`, `state_completion_q` decoupling slot release from fire arbitration, faulted-first preemption with a bounded wait, single-`vl_new` carrier with finality gating, truncation squash for undisturbed tails, and the `entry_id`-keyed stale-arrival filter resting on the VLQ lifetime hold. This is a complete design. The one gap (zero-participation store delivery notification, §3 finding F-1) is on the store side of the same edge.

### 2.11 LR/SC/AMO — coherent
- AMO-DRAIN with pre-own-reserve `sq_snap` breaks the drain⇐RMW⇐load cycle structurally (Block §6.3 proves the forward window empty rather than asserting it). The two-write AMO/SC discipline, the `amo_std_done` STD gate composed with `C_ST`, the closed 4-mutator reservation list, the cacheable-vs-NC same-hart-store split (documented against the A-extension requirement), the NC monitor path with `excl`/`exok` and `excl_in_flight` orphan release, and the AMO/SC `set_executed` non-coincidence proof (Block §6.3) all check out.

### 2.12 memoryType — coherent
- 3-bit/5-value encoding, PMA+PBMT classification with PBMT=11 faulting pre-classify, probe-fires-regardless, type carried on every PA access, per-spec slice table, and the forwarding type gate all agree across Block §5, LoadUnit, StoreUnit, PSQ, and the testbench responder obligations.

### 2.13 Determinism and testability
- `det=1` everywhere, one-call-per-interface-per-cycle with multi-entry payloads (I5), intra-pass orders stated per structure, red-test discipline declared (I8, honestly marked currently unsatisfiable), and a comprehensive injection spec (release injector, PMA/pbmt injection, vector/scalar stubs, redirect/commit drivers, response control plane, six-frontier samplers, credit-conservation probe). The per-block vs integration test-configuration distinction (TestbenchInjection §0) is well drawn.

---

## 3. Major findings (must resolve before implementation)

### F-1. Zero-participation vector store uops have no `set_store_delivery_done` producer — IQ-entry leak
- **VectorLSQ §2 (zero-participation paragraph)** and **§1.3** state that for a zero-participation store uop, `set_store_delivery_done(tid, uop_id)` fires at StoreUnit's coalesce-stage edge, ending the uop's IQ-entry residence.
- **StoreUnit §3.1a (zero-participation uop)** fires only `set_executed` (W19) and the PSQ W19 credit release at that edge — it does **not** list `set_store_delivery_done`.
- **StoreUnit §3.5 #3** fires `set_store_delivery_done` only at the delivery-completion edge ("when all cflows' `write_data` calls finish and STA lands"), and its zero-participation guard only forbids a *second* `set_executed`; a zero-participation uop never delivers (`§3.3 #6`: no `write_data`), so under StoreUnit's text the notification never fires.
- **Consequence:** the store uop's IQ entry and VectorLSQ tracking latch never free → permanent resource leak for `vl = 0` / `vstart ≥ vl` vector stores.
- **Fix:** add `set_store_delivery_done(tid, uop_id)` to StoreUnit §3.1a's coalesce-stage edge (same edge as `set_executed`), and fix VectorLSQ §1.3's citation (it cites "StoreUnit §3.5 #3" for the coalesce-stage fire).

### F-2. `dcache_load_pa_rdy[bank]` has no declared producer
- **LRQ §1.2** consumes `dcache_load_pa_rdy[bank]` from "LoadUnit instance `bank`" as the `C_DM` ready gate; **LRQ §3.2/§3.3** gate `C_DM` selection on it.
- No such output exists in **LoadUnit §1.2** (caller outputs table), **Block §3.1** (frozen ports), or **TestbenchInjection §4** (responder obligations). LoadUnit §5 explicitly disclaims bank modeling ("No bank, MSHR, WPU, or prefetch modeling").
- **Consequence:** the `C_DM` retry path (NC non-accept) is specified against a signal with no source; an implementer must invent one.
- **Fix:** declare the producer. The natural owner is the D-Cache responder/TB (an accept-readiness level per LoadUnit bank) with a row in TestbenchInjection §4 and a LoadUnit §1.2 pass-through, or restate `C_DM` selection as unconditionally ready in the CL model (non-accept already models refusal).

### F-3. Block §0 drain-eligibility formula omits `nc_sc_ready`
- **Block §0 (`allValid` row):** eligibility test is `allocated ∧ drain-marked ∧ (allValid ∨ has_exception ∨ sc_failed)`.
- **PSQ §3.5 (Eligibility):** `allocated ∧ drain-marked ∧ (allValid ∨ has_exception ∨ sc_failed ∨ nc_sc_ready)`.
- The `nc_sc_ready` term is load-bearing: NC SC beats issue **before** resolution (the inverted order of PSQ §3.2/§3.5, StoreUnit §3.4 #2 NC arm). Block §0 labels its row "the Block-level statement only", so an implementer reading Block §0 gets a formula that would wedge NC SC drains.
- **Fix:** add `∨ nc_sc_ready` to the Block §0 formula (or cite PSQ §3.5 verbatim).

### F-4. Parent §3.4 overclaims `visibility` ≡ `retire_ready ∧ ¬drained`
- **Parent §3.4 (`retire_ready_frontier` row):** "The predicate `visibility` is `retire_ready ∧ ¬drained`. The two folds coincide in value on every entry."
- This is contradicted by the set's own placeholder rules: `visibility` **holds** at a barrier VSQ entry until `barrier_processed` (plus `resp_frontier` for FENCE) (Block §0 I18, PSQ §3.8, VSQ §3.6 #3), while `retire_ready` **excludes** zero-cflow placeholders from its candidate set entirely (Block §0 `retire_ready` row, PSQ §3.8) so the pointer passes them. At a FENCE entry the two pointers therefore differ.
- **Fix:** qualify the statement to "coincide on all entries with store bytes; placeholders are handled by the barrier clause on `visibility` and candidate exclusion on `retire_ready`." The "must not be deduplicated" instruction is fine and should stay.

---

## 4. Minor findings (editorial / alignment)

| # | Location | Issue | Suggested fix |
|---|---|---|---|
| M-1 | StoreSetCL §3.5 vs §2 table, §3.1 #4, Block §2.2 | `state_strictCounter` advance is "per `alloc_store` **hit** effect" in §3.5 but "per `alloc_store` effect" everywhere else (miss-born records included). Additionally the counter-increment bullet in §3.1 #4 is nested under the "On hit:" list while the paragraph body says hit-and-miss alike. | Pick one rule (Block §2.2's "per effect" is the natural one) and restate in all three places; lift the increment bullet out of the "On hit:" list. |
| M-2 | StoreSetCL §0, §2 | Cites **Block §2.2** as the home of `DependentBroadcastWidth`; the row lives in **Block §2.3 (Ports)**. | Fix the citation. |
| M-3 | MergeBuffer §3.4 #5 | Bounded wait "`MergeBufferSize·T` cycles (**32 parity, 16 minimal**)" implies `T = 2`, but both stated configurations run `NumEnabledThreads = 1` (values would be 16 / 8). | Re-evaluate at the stated `N` or state the `N = 2` evaluation explicitly. |
| M-4 | Block §6.3 vs §6.3a / StoreUnit §3.4 #3 | One-liner "SC verdict = `valid ∧ same-line ∧ LR-older`" uses *line* granularity; the normative verdict is `same_set` at `LRSCReservationSetSizeExp` (8 B configured). | Rewrite as `valid ∧ same-set ∧ LR-older`. |
| M-5 | StoreUnit §1.2 (`set_executed` row) | "five arms across four paths" but the same row enumerates six fire sites (scalar STA, AMO RMW, cacheable SC resolution, NC head gate, vector delivery, zero-participation). VSQ §1.1's "≤ 5/cycle (2 scalar STA + 1 vector delivery + 1 AMO-or-SC + 1 zero-participation)" and Block §6.3's exclusion proof are the consistent form. | Re-word to match VSQ §1.1's census. |
| M-6 | VSQ §4.1 step 3 | References "FreeList drains at ≤ `free_width`/cycle per drained slot (LQSupport §1.1, §3.5)". The VSQ is **not** an LQSupport FreeList consumer (consumers are RAR/RAW/LRQ/PSQ per LQSupport §1.1 and Block §2.6); VSQ slots return via its own dealloc pointer at the next edge. | Delete the FreeList clause; keep the next-edge return. |
| M-7 | VSQ §1 | "`SQIdxW` … (`n = log2(VSQSize)`)" omits the `/ NumEnabledThreads` partition of Block §2's width home. Equal at `N = 1`, wrong form for `N > 1`. | Restate as `log2(VSQSize / NumEnabledThreads)` or cite Block §2 verbatim. |
| M-8 | Block §3.5(a) `entry_id` / TestbenchInjection §3 / Parent §3.1 #4 | The `VecLSQUop.entry_id` echo rides `insert_*` **in the same call** that returns the id; the stub contract says it "fills it from the `insert_*` return". The caller-side mechanism (Parent §3.1 #4: combinational read of the child's allocation head) is never tied to the echo contract, making the hand-off read as circular. | Add one sentence to Block §3.5(a)/Parent §3.1: the caller obtains the expected id combinationally from the child's allocation head and the callee validates the echo. |
| M-9 | Parent §1.2b preamble | "Two parent-internal calls carry no W-row by design (`replay_kill`, `set_barrier_processed`)", but other W-less edges exist and are normative: PSQ `replay_search` (PSQ §1.1: "no parent W-row"), RAW settle pulses (RAW §1.3: "not parent-routed and carries no W row"; TestbenchInjection §0 acknowledges it). | Extend the W-less edge inventory (or add rows) so the wiring census is actually complete. |
| M-10 | Block §3.1 `translate_result` row / §3.5(b) | `l1_data` is carried with "no LSQv2 consumer … reserved". Fine as a frozen-form decision, but no rule states what producers must drive (arbitrary? zero?). | State a producer obligation (e.g., don't-care, TB drives 0) to keep end-to-end tests deterministic. |
| M-11 | RAR §1.1 vs Block §3.1 | RAR's internal `release` port is "no queue and no ack" while frozen E1 `snoop_inv` has the same-cycle `snoop_resp` ack. Reconcilable (different layers) but reads contradictory on first pass. | Add a one-line note in RAR §1.1 that the block-boundary ack is `snoop_resp` and the internal callee is post-ack. |

---

## 5. Clarity assessment

**Strengths.**
- The "single home + cited not restated" discipline is applied seriously; most rules have exactly one normative home, and the Block §0 concept table, the §2 width home, and the §9.1 cross-file port index are genuinely useful navigation aids.
- Every per-occupancy field has a `Set / cleared by` column, and the clear-at-admission doctrine (I20) removes a whole class of exit-path bugs by construction.
- Accepted costs and rejected alternatives are recorded in-line (e.g., 1-beat drain, no exchange mechanism, no load park), which makes the design rationale auditable.

**Weaknesses.**
- **Density and indirection.** Many critical rules are stated as prose paragraphs with 5–8 cross-references each (e.g., Block §0 `sta_done`, `PSQCredits`, and `sq_snap` rows). The redundancy that protects per-file self-containment also creates drift risk — and indeed produced F-3, F-4, M-1, M-5. A short machine-checkable "formula sheet" appendix (frontier definitions, credit mutators, eligibility formulas) per file would reduce this.
- **Frontier definitions read backwards.** "The oldest VSQ entry not yet X: `<formula for X>`" (PSQ §3.8) requires the reader to infer that the formula is the pass-condition the fold advances over. Naming the two directions explicitly (pass-condition vs hold-condition) would prevent misimplementation.
- **Predicate operand order** is correct everywhere I checked, but the `(frontier, reference)` convention appears in three slightly different wordings (Block §0, RAW §0, LRQ §3.2). One canonical sentence would suffice.

---

## 6. Self-containedness assessment

The set largely meets its own claim ("a reader needs no v1 spec for this block", with the ten §9 external dependencies as the only exceptions). Verified self-contained: all widths (§2 home, no local `IdxW` in children — I checked all 14 children), all replay causes (LRQ §0), the memoryType authority (Block §5 slices), the async fault record (Block §3.8), and the injection surfaces (TestbenchInjection §0 sole-producer claim).

**Gaps:**
- F-2 (`dcache_load_pa_rdy[bank]` producer) is a true self-containedness hole.
- `FaultInfo` is carried on many edges but its internal shape is inherited frozen vocabulary; no file of the set defines its fields. Acceptable if the project dictionary owns it, but the set should name the owner explicitly.
- `L1_HIT_LAT` / `L2_HIT_LAT` are open assumptions (Block §9 assumptions register) — honest, but LoadUnit §3.8's early-complete timing is unusable for validation until they are pinned.
- DTLBProbeCL, IQ, Commit/ROB, WriteBack, PhysRegFile, Scoreboard obligations are cited but out of set; the ten-dependency list covers them. No undeclared dependencies found beyond F-2.

---

## 7. Hardware implementation friendliness

### 7.1 What maps well
- **Free-list physical queues + monotone extended pointers** (LQSupport) — standard, wrap-safe, O(1) alloc/free; the two-phase preview/confirm fits RTL.
- **Registered CAM/query responses** (forwarding +1, RAR/RAW responses at s3) keep match logic off the critical path of the load pipeline.
- **Uniform forwarding key** (line + 64-bit bitmap) avoids a separate misalign/fragment CAM; scalar in-line misalignment being native bank-mapped removes an entire legacy structure (no UnalignQueue anywhere).
- **No gathered vector data buffer** in MergeBuffer (~11.3 Kbit total at parity, §2 storage table) is a large area win; the cost is pushed to byte-masked VRF write ports, which are declared as a neighbor obligation (Block §2.2, §9 dep 10).
- **Structural TLBI freshness** (no epoch counters/latches) and **no stored age tags on `sq_snap`** remove whole classes of comparison state.
- **Direct-indexed predictor tables** (storeList as RAM + full-tag check, SSIT direct-mapped, LFST 2-way per SSID) are cheap; the LRU SSID recency is a bounded rank order, not timestamps.
- **Drain engine** with a stored cursor + follow-validation, K beats/cycle, and an outstanding-beat table is a conventional store-drain FSM-free design.

### 7.2 Cost/timing risks to watch
1. **Seven combinational folds per cycle** (six frontiers + `psq_cmt_ptr`) over up to 128 VSQ entries (PSQ §3.8 "shared ready mask", 7 bit-plane folds). The spec explicitly defers the timing/area budget ("a separate derivation, not stated"). For RTL, evaluate **incremental pointer advance** (walk-from-pointer with squash re-base) instead of full per-cycle recomputation; monotonicity makes them equivalent and the walk bound (≤ VSQSize/cycle) is already stated.
2. **"Pre-computed age matrix"** (Block §0 VSQ-id row; VSQ §1.3 `age_matrix(a,b)` export). If read literally as a stored 128×128 relation, that is ~16 Kbit of FFs with O(n²) enqueue update. Since the set already mandates sign-of-subtraction compares, the matrix should be realized as **on-demand comparators** at the (few) match sites; recommend the spec say so.
3. **Multi-port CAMs:** RAR needs `LoadPorts + 1` read ports on a 96×16-bit hashed CAM; RAW needs `P0Slots` parallel match lanes (24-bit key + 64-bit mask) at P1; PSQ forwarding scans 64 entries with line+bitmap overlap. All are bounded and specified, but banking/partitioning decisions are left open (LQSupport §5 drops banking as "hardware floorplanning"). Flag for the RTL spec.
4. **PSQ two-tenant data buffer** (`elem_set` then store bytes in the same VLEN buffer, read-before-write discipline, park-reuse tenancy inversion — PSQ §2). Area-efficient but timing-fragile; an RTL spec should consider a small separate `elem_set` RAM per entry if the buffer read/write ordering becomes critical.
5. **Dispatch admission path** reads `free_credits`, NSQ head state, `mb_free_count`, VLQ/VSQ free counts combinationally in program order with a running `avail` (Parent §3.1 #2). This is the widest combinational cone in the block; the `eorn` threshold read adds to it. Worth a timing note in the RTL plan.
6. **Non-power-of-two VLQ depth (120)** requires constant-modulo slot computation; fine, but the spec's own reminder that low-bit slicing is illegal there (VLQ §1) should carry into RTL lint rules.

---

## 8. Suggestions

### 8.1 Performance
1. **Drain width knob (`DcacheWritePorts`).** At K=1 a maximal vector store uop drains in 16 cycles and ordered uops are capped at 1 beat/cycle by rule. For vector-heavy configs, K=2–4 with the same cursor logic is a small change (the spec already names K as the knob) and directly cuts store-drain-bound head stalls.
2. **Translation pacing.** A maximal uop issues 16 sequential `translate_req`s (FlowIssueRate=1) on a DTLB shared with 6 other requesters. Consider (a) a per-uop translation batch port or (b) a same-page fast path (contiguous unit-stride cflows almost always share a page; one walk/hit could cover the run). This is the largest vector latency in the store path after drain.
3. **Commit hold behind un-translated stores.** `psq_cmt_ptr` holds at pre-STA entries, so a TLB-miss store at head stops *commit* of all younger instructions until re-translation lands (walk latency is unbounded/event-driven). The set explicitly accepts this ("the head case dissolves by waiting"). For a higher-performance variant, consider decoupling instruction commit from store `canWB` for younger *loads* (the RAW/visibility machinery already repairs ordering; only the store's own retire needs residency). This is a documented trade-off, not a defect.
4. **NSQ convoy.** Wait-behind + global park serializes all store dispatch (both threads) behind one credit-blocked head, with promotions at 1/cycle. Deadlock-free and bounded, but for SMT>1 consider a small per-thread credit floor or per-thread park scopes as a future knob (currently explicitly rejected: "no per-thread reserve exists").
5. **RAR hash width.** 16-bit keys give line-collision false positives (benign flushAfters). If measured spurious-flush rate is high, widening to 18–20 bits is cheap (CAM key only) and keeps the fail-safe direction.
6. **StoreSet strict mode under fold collisions** can impose frontier waits with no real producer (StoreSetCL §3.1 #2/#3 acknowledges this). Acceptable as backstopped-by-RAW; consider a collision-detection bit on SSIT rows only if profiling shows harm.

### 8.2 Hardware cost
1. Realize `age_matrix` as comparators, not a stored matrix (§7.2-2) — largest single saving.
2. Incremental frontier advance instead of 7 full recomputing folds (§7.2-1).
3. `state_completion_q` and `instr_fault_state` depths (≤ VLQSize) are correct bounds (records outlive MergeBuffer slots; fault records outlive completion), but both are candidates for **asserted tighter operational bounds** (e.g., completion queue occupancy ≤ in-flight-uop population) to allow smaller physical RAMs with overflow asserts.
4. The `eorn` cap counter and threshold compare (PSQ §3.0) implement an admission-shaping heuristic; if RTL admission timing is tight, evaluate folding the threshold into the `free_credits` compare as a single precomputed bound.
5. `outstanding_beats` stores `paddr` + `fault_priv` per record only for the async-fault path; consider storing a compressed form or fetching `priv` from the VSQ-side record at response time if the table becomes large at bigger PSQ tiers.

### 8.3 Spec hygiene
1. Fix F-1…F-4 and M-1…M-11 (§3–§4).
2. Add the machine-checkable formula appendix suggested in §5.
3. Pin `L1_HIT_LAT`/`L2_HIT_LAT` (Block §9 assumption register) before early-complete timing tests are written.
4. Name the owner of the `FaultInfo` shape in Block §3.1.

---

## 9. Conclusion

The ste100 LSQv2 spec set is **consistent at the architecture level and functionally correct as a cycle-level contract**: ordering, visibility, repair, credit conservation, aliasing, lifetime, and liveness arguments are each closed with stated premises, and the hard cases (pre-STA vacuity, replay limbo, zero-participation, placeholder barriers, NC SC inverted order, TLBI freshness, first-fault truncation) have explicit, reasoned treatments. It is also **hardware-friendly in its fundamentals** (free lists, registered matches, no vector gather buffer, structural freshness), with the frontier-fold/age-matrix/CAM-port items being the main RTL planning work.

The set is **not yet implementation-ready as written** because of the four major cross-file inconsistencies (F-1…F-4), each of which would produce a real bug in a faithful single-file implementation (an IQ-entry leak, an undriven gate, a wedged NC SC drain, or a misbuilt frontier fold). These are small, localized fixes; after them and the M-list alignment, the set can be handed to implementation.

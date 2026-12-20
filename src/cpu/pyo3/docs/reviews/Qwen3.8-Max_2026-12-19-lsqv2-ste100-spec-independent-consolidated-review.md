# LSQv2 STE100 Spec Set — Independent Consolidated Review

- **Reviewer:** Qwen3.8-Max (main agent only, no sub-agents)
- **Date:** 2026-12-19
- **Scope:** `./block_spec_cl_ste100/LSQv2*` — all 15 files, read in full:
  `LSQv2_Block_Spec.md` (Block), `LSQv2_LSQParentCL_SubBlock_Spec.md` (Parent),
  `LSQv2_LQSupport_SubBlock_Spec.md` (LQSupport), `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (RAR),
  `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (RAW), `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (LRQ),
  `LSQv2_LoadUnit_SubBlock_Spec.md` (LoadUnit), `LSQv2_StoreUnit_SubBlock_Spec.md` (StoreUnit),
  `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (PSQ), `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (VSQ),
  `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (VLQ), `LSQv2_MergeBuffer_SubBlock_Spec.md` (MergeBuffer),
  `LSQv2_VectorLSQ_SubBlock_Spec.md` (VectorLSQ), `LSQv2_StoreSetCL_SubBlock_Spec.md` (StoreSetCL),
  `LSQv2_TestbenchInjection_Spec.md` (TB).
- **Independence:** This review was produced without reading any other reviewer's report and without
  reading the original copy at `./block_spec_cl/LSQv2*`. All findings derive solely from the STE100 set.
- **Method:** Full read of every file, cross-referencing port tables, width tables, invariants, wake
  conditions, squash fan-out rows, credit accounting, and timing/layer conventions.

---

## 1. Executive summary

**Overall verdict: PASS with defects.** The set is a mature, unusually disciplined CL-model specification.
It is functionally coherent at the architecture level: the core correctness pillars (post-commit per-uop
drain, the `visibility` condition as the single RAW registration/release key, registration-based RAW with
nuke-from-the-violating-load, RAR flushAfter with older-result preservation, the `sta_done` anti-vacuity
conjunct, credit conservation with five exhaustive mutators, mark-and-drain squash with forward-only
allocation, and stale-on-entry TLBI with structural freshness) are each stated once, cross-referenced
consistently in the main, and defended with explicit liveness and no-alias arguments.

The defects found are almost all **editorial/consistency defects, not architecture defects**. The three
that matter most:

| # | Severity | Finding |
|---|---|---|
| F1 | **High** | Cross-line scalar store link/drain order is self-contradictory: Block §0 and PSQ §3.1 say the **high** line is the link head (drain high→low), while PSQ §0, Parent §5, StoreUnit §3.6 #2, VSQ §2, and TB §0/#7 say the **low** line is the link head (drain low→first). PSQ §3.1 and StoreUnit §3.6 #2 also disagree on which line *arrives first*. Architecturally benign (two different lines, same uop age, and PSQ §3.5 "order within a uop is free"), but it is a direct spec-vs-spec contradiction an implementer must resolve. |
| F2 | **Medium** | The no-alias hard-assert bound is stated two ways: Block §0 I19 says span ≤ `VSQSize` (total), VSQ §3.3b says span ≤ `VSQSize / NumEnabledThreads` (per-thread). They coincide at `NumEnabledThreads = 1` (the only tested config) but diverge for N>1, where the Block form would admit spans up to the full aggregate and break the `2^(m−1)` safety margin. The per-thread form (VSQ §3.3b) is the correct one; Block I19 should be aligned to it. |
| F3 | **Medium** | The "no direct child-to-child calls" rule (Block §9 scope statement) is contradicted by at least four W-row-less edges: `replay_kill` and `set_barrier_processed` (declared parent-internal), plus RAW→PSQ `settle_sta_pulse`/`settle_deferred_pulse` (RAW §1.3: "not parent-routed and carries no W row") and StoreUnit→PSQ `replay_search` (PSQ §1.1: "no parent W-row"). Parent §1.2b's preamble accounts for only the first two. TB §0 acknowledges the settle pulses as "specified direct edges," so the set is aware, but Block §9's blanket rule and the "two parent-internal calls" count are stale. |

Everything else is Low severity (duplicate row numbers, a stale cross-reference, terminology collisions,
dead fields). None of the findings overturn a correctness argument; F1 and F2 are the only ones that could
cause divergent implementations.

**Counts:** 3 High/Medium findings above + 12 Low findings (§3) + 6 clarity notes (§4). Functional
correctness assessment: §5. Hardware friendliness: §6. Performance/cost suggestions: §7.

---

## 2. What the set does well (strengths)

1. **Single-home discipline.** Nearly every concept has one declared home and is cited elsewhere
   ("cited, not restated"). Examples: the ordering predicates (`is_before`/`is_not_before`/`is_after`)
   defined once at Block §0; all widths in Block §2's one width home; `memoryType` encoding/classification
   once in Block §5 with per-spec slices; the replay-cause set once in LRQ §0; `async_fault_record` once in
   Block §3.8. This makes the set auditable and is the main reason the cross-file consistency is as good as
   it is.
2. **Explicit vacuity defenses.** The `sta_done` conjunct (pre-STA stores must not pass empty-set
   universals), the settled escape (drained/freed entries must not re-enter `retire_ready`), the
   zero-cflow-placeholder carve-out, and the zero-participation `psLsElem = 0` exclusion are each stated
   with the failure mode they prevent. This is the hardest part of a store-queue spec and it is handled
   rigorously.
3. **Liveness is argued, not asserted.** I19's no-alias condition pairs a ring-distance bound with a
   liveness gate and a hard assert; PSQ §3.6 gives an L1–L5 liveness proof for replay; the NSQ head-priority
   wait-behind rule has an explicit bounded-wait argument; the LRQ-full squash-breaker (§3.9) discharges the
   all-residents-waiting cycle.
4. **Credit conservation is checkable.** Five exhaustive mutators on one global `free_credits`, a
   parent-holds-no-flip-flop rule, and a testbench `credit_conservation_counter` (TB §4 #4) that closes over
   all five. The scalar lifetime arithmetic (−2/+1/+1 aligned, −2/+0/+1/+1 cross-line) is spelled out.
5. **Structural freshness instead of epochs.** TLBI correctness without era stamps (load side serializes
   re-issue behind the in-flight response; store side flags `tlb_txn` slots) is a clean, hardware-friendly
   design and is argued carefully in Block §6.7, LRQ §3.6, and PSQ §3.9.
6. **Honest scoping.** I8 openly states the red-test gate "cannot be satisfied today"; the VLEN tiers and
   the multi-thread config are marked formula-evaluated-but-untested; `L1_HIT_LAT`/`L2_HIT_LAT` are listed
   as open assumptions owed in owner files. The spec does not pretend to be further along than it is.

---

## 3. Consistency findings

### F1 (High) — Cross-line scalar store: link head and drain order contradict across files

- Block §0, "Cross-line scalar store" row: "the **high side's cflow is the link head**, and the low side's
  cflow follows. The ordinary per-VSQ drain issues them in that order."
- PSQ §3.1: "The **low line lands first**, and the **high line lands second as `link_head`**. Drain walks
  the VSQ chain from `link_head` (**high line, then low line**)."
- PSQ §0: "The drain order is the VSQ link-list order, and the **low side is the link head**."
- Parent §5: "The cflows link with the **low line as the head** … The pair **drains low line first**."
- StoreUnit §3.6 #2: "The **high line arrives first** and the **low line prepends as `link_head`**. The
  pair **drains low line first**."
- VSQ §2 `link_head` row: "(**low line first** for cross-line scalar)."
- TB §0 / §4 #7: "The **low line comes first**, because the **low side is the link head**."

So two files (Block §0, PSQ §3.1) say high-is-head/drain-high-first, and five sites say
low-is-head/drain-low-first; PSQ §3.1 and StoreUnit §3.6 #2 also disagree on arrival order (low-first vs
high-first). Under prepend semantics the last-arriving cflow becomes head, so "which arrives first" and
"which is head" are linked and both pairs disagree. **Impact:** benign for correctness (distinct lines, one
uop, and PSQ §3.5 explicitly frees intra-uop beat order for unordered uops), but an implementer must pick.
**Fix:** pick one order (the majority "low is head, drain low first" reading is the better-supported one),
and align Block §0 and PSQ §3.1 to it, including the arrival-order sentence.

### F2 (Medium) — No-alias assert bound: total vs per-thread form

- Block §0 I19: "The hard assert … is: surviving-reference span ≤ `VSQSize`."
- VSQ §3.3b: "Hard assert: max over live VSQ-space references of (`sq_snap` − `state_dealloc_ptr`) ≤
  `VSQSize / NumEnabledThreads` (128 at parity …)."

At `NumEnabledThreads = 1` both are 128. For N>1 the Block form allows a span up to the aggregate
`VSQSize`, which equals or exceeds the safe distance `2^(m−1)` computed on the per-thread depth (e.g. N=2:
per-thread depth 64, `m = 8`, safe distance 128 = aggregate 128), defeating the margin the assert exists to
protect. Since all VSQ-space references are per-thread, the per-thread bound is the correct generalization.
**Fix:** restate Block §0 I19's assert as span ≤ `VSQSize / NumEnabledThreads` and note the safety property
follows from the per-thread depth being < `2^(m−1)`.

### F3 (Medium) — Direct child-to-child edges vs the "everything routes through the parent" rule

Block §9: "No LSQ sub-block calls another block's ports directly except through the parent." Parent §1.2b
preamble: "Two parent-internal calls carry no W-row by design. The calls are `replay_kill` (§3.7 point 8)
and `set_barrier_processed` (§3.4)." But the set also contains:
- RAW §1.3 `settle_sta_pulse` / `settle_deferred_pulse`: "The PSQ consumes the pulse directly … It is a
  registered point-to-point edge. It is not parent-routed and carries no W row."
- PSQ §1.1 `replay_search`: caller "StoreUnit (§3.1, §4 step 5 — no parent W-row)."

TB §0 recognizes the settle pulses as legitimate "specified direct edges that carry no W row" in the
integration configuration, so the set is not unaware. But Block §9's blanket rule and Parent §1.2b's count
of "two" are both stale. **Fix:** either amend Block §9 to enumerate the allowed direct-edge exceptions
(settle pulses, `replay_search`) or route them through the parent; and update Parent §1.2b's preamble count.

### F4 (Low) — Parent §1.2a read-mesh row numbers are duplicated and gapped

The mesh table numbers rows 1, 2, then jumps to 4…19, then reuses 15–19 for a second group
(`rar_full`, `raw_full`, `stale_count`/`has_stale`, `vsq_free`/`empty`/`recovering`, `lq_free_edge`). Row 3
is absent and rows 15–19 each name two different data. Any cross-reference to "§1.2a row 15/16/17/18/19" is
ambiguous. **Fix:** renumber uniquely.

### F5 (Low) — StoreSetCL §3.3 step 2 cites Block §2.2 for `DependentBroadcastWidth`; the definition lives in Block §2.3

The port/width value is a §2.3 (Ports) row. Minor citation drift.

### F6 (Low) — "RAR registration rides the entry" contradicts RAR's no-association rule

Block §0 I12 ("RAR registration rides the entry"), Block §4 row 8 (LRQ one-liner), and LRQ §0 all use the
phrase, but RAR §0/§2 are emphatic: "No association field exists on either side … No field of the entry
records which LRQ entry houses the registrant … The LRQ holds no RAR identifier," and RAR §3.3 #1 states the
registration **outlives** its registrant's LRQ entry. "Rides the entry" misreads as both a storage claim and
a lifetime claim, both false. **Fix:** replace the phrase with "RAR registration is born at the cflow's
`alloc_and_query` and outlives the housing LRQ entry (RAR §3.3)."

### F7 (Low) — `committed` means two different things in VLQ vs LRQ

VLQ §0 explicitly redefines `committed` = "executed, with the result valid … no relation to ROB commit."
LRQ §2 `entries[i].committed` is the ROB-commit-gate release mark set by the parent commit walk. Both files
are internally careful, but the cross-file collision is a real foot-gun for readers and implementers.
**Fix:** rename one (e.g. VLQ's to `completed` or LRQ's to `commit_gated_release`).

### F8 (Low) — Block §3.1 `fu_early_complete` vector timing vs LoadUnit §3.8

Block §3.1: "The early complete fires at the **first probe hit** among the uop's cflows." LoadUnit §3.8
form (b): the per-uop shift register is "timed to the **last cflow's writeback**" (`predicted_fill =
max(expected_data)`). These describe different instants (probe-hit trigger vs data-arrival timing) and read
as contradictory. **Fix:** state in Block §3.1 that the early is *armed* by probe progress but *fires* timed
to the last cflow's expected data arrival, per LoadUnit §3.8.

### F9 (Low) — Block §0 I19 cites "VSQ §3.3" for the assert; the home is VSQ §3.3b

Minor citation drift (the no-alias subsection is §3.3b).

### F10 (Low) — Dead/reserved fields carried on live interfaces

- `translate_result.l1_data`: "rides … but LoadUnit does not consume the field … Disposition: reserved."
- StoreSetCL `state_storeList.rob_idx`: "written at insert. No rule in this file reads the field."
- RAR `alloc_and_query` `data_valid`: "reserved and inert (always False)."
- Frozen insert fields `is_data_prefetch`, `is_signed`, `alloc_no`, `dispatch_slot`, `is_fence_store`:
  "carried and unread."
- `ic_squash.boundary_pos`, `commit_*` `youngest_seqnum`: vestigial pass-throughs.

Each is individually documented, so this is not a defect, but the set carries a notable amount of dead
payload. For a hardware target these are free to drop; for the CL model they are harmless. Recommend a
single "dead-field census" note in Block §3.1 so a future cleanup is one diff.

### F11 (Low) — Block §4 row 6 (RAR) one-liner has a stray fragment

"… keyed by the cflow identity. entry." — trailing stray word.

### F12 (Low) — `bc_free_sq_entries` published as the loose min while the tight count is documented

Parent §2: publishes `min(VSQ_free[tid], free_credits_global)` but notes the tight count is
`min(VSQ_free[tid], ⌊free_credits_global/2⌋)` (each scalar store costs 2 credits). Documented as
"early-indication gate only," and TB §4 #10 asserts only the one-directional implication
(`publish == 0 ⇒ rdy() refuses`). Consistent, but a consumer reading the loose value as an exact admissible
count would be misled. Keep the caveat visible at the Block §3.1 row too.

### F13 (Low) — `devicePbmtNc` is "RVWMO weak" in the §5.1 table yet commit-gated as side-effecting

Block §5.1 gives `devicePbmtNc` (b101) memory order "RVWMO weak," but LRQ §3.3's `side_effect = bit2 ∨ bit1`
test treats it as side-effecting (commit-gated), because bit2 (isDeviceRegion) is set. This is defensible
(device regions are gated by PMA side-effect, not by the ordering column) and Parent §3.8 states the
discriminator is PMA side-effect. But the juxtaposition of a "weak" ordering label with commit-gating
deserves a one-line note in Block §5.1 that device-region gating is independent of the ordering column.

### F14 (Low) — `alloc_slot` caller attribution drift

MergeBuffer §1.1 lists the caller as "VectorLSQ (VectorLSQ §1.2)"; Parent §1.2b W31 lists "Dispatch →
MergeBuffer." Reconcilable (VectorLSQ is the dispatch agent), but the two attributions should name the same
producer. Minor.

### F15 (Low) — Parent §1.2b skips W30

The wiring table runs …W29, W31… with no W30. Cosmetic, but invites confusion about whether a row was
deleted.

---

## 4. Clarity and self-containedness

**Self-containedness: strong.** The set meets its own claim that "a reader needs no v1 spec for this
block." Every sub-block opens with the same requirement header, declares its parent/sibling/implementation
paths, and pulls shared vocabulary from Block §0 "by inclusion." Widths are never defined locally; replay
causes, memory types, and predicates are each single-sourced. The TestbenchInjection spec closes the
producer gap for the three behaviors with no in-model producer (RAR release, PMA, vector uops), and the
per-block vs integration configuration distinction (TB §0) is exactly the right level of rigor.

**Clarity: good but dense.** The prose is terse to the point that some load-bearing facts are buried in
table cells (e.g. the `write_data` form tag, the `tlb_txn` allocation priority). Specific notes:

1. The Block spec is very long and mixes normative invariants, port census, and rationale freely. The §0
   concept table cells carry multi-paragraph arguments (e.g. `sta_done`, `PSQCredits`, the predicate row).
   This is complete but hard to review; extracting the I1–I20 invariants into a numbered list with one-line
   summaries would help.
2. The `sq_snap` vs `vsq_snap` split is correct and now has a single home (Block §0 `sq_snap` row), but the
   two names are near-identical and the distinction (pre-own-reserve vs exclusive post-dispatch) is subtle.
   A two-row comparison table at first use would prevent misreading.
3. "Retire" vs "free/dealloc" as distinct events is stated repeatedly (good), but VLQ's redefinition of
   "committed" (F7) undermines the otherwise clean retire/commit/complete vocabulary.
4. The `visibility` vs `retire_ready` relationship is stated two ways: Block §3.6 says they are
   "deliberately not deduplicated," while Parent §3.4 says "The predicate `visibility` is `retire_ready ∧
   ¬drained`. The two folds coincide in value on every entry." These are reconcilable (same value, distinct
   consumers) but read as contradictory on first pass. One sentence tying them together would remove the
   tension.
5. The "accepted cost" notes (16-cycle vector drain, 1-cycle FlowIssueRate, head-hold convoy) are honest and
   well-placed. Keep them.
6. The sheer number of cross-references ("cited, not restated") means a single edit to a home section can
   silently desync many citers. The set would benefit from a machine-checked cross-reference index (the
   folder already contains `_xref_scan.py`, suggesting this is underway).

---

## 5. Functional correctness assessment

I evaluated each correctness pillar and found the arguments sound. Summary by pillar:

1. **Store ordering / post-commit drain (I4, §6.2, VSQ §3.2, PSQ §3.5).** Stores retire only under the
   four-conjunct gate (`executed`, cflow-resident, RAW-check-complete, instruction-commits), drain only
   after `canWB`, and `squash ∩ canWB = ∅`. The retire≠free split with `state_dealloc_ptr ≤
   state_retire_ptr` proved per class is clean. The head-grant and trap-grant extensions are bounded and
   argued. **Sound.**
2. **RAW detection (RAW §3, Block I18).** Registration/release keyed on one `visibility` condition avoids
   the addr-ready-too-early release for replay-limbo and TLB-miss stores. The matched-delay pair
   (`num_w_delay = 2` + 3-stage P0–P3 pipeline) plus the same-pass P0 bypass closes the
   register-vs-writeback race; the release-vs-detection race is closed by reading the committed frontier
   (RAW §3.2 #1 timing note). The `datavalid`-optimistic + revoke-withdrawal protocol is explicit about its
   soundness. Fail-safe direction (hash fold ⇒ false positives only, never a missed violation) is correct:
   identical addresses always produce identical keys, so a real overlap always matches. **Sound.**
3. **RAR (RAR §3).** Per-cflow line registration, set-only `released`, born-released fold covering the
   CAM write hole, older-result preservation with the intra-instruction `include_anchor` arm. The
   registration lifetime (outlives the LRQ entry, freed by `ld_wb_ptr` frontier / squash / revoke /
   liveness gate) is stated as RAR's own law and is consistent with I19's lifetime protection. **Sound.**
4. **AMO-DRAIN deadlock freedom (Block §6.3).** Taking `sq_snap` pre-own-reserve so the AMO's own SQ half
   lands at `vsq_id ≥ sq_snap` genuinely breaks the drain⇐RMW⇐load-completion⇐drain cycle, and makes the
   forward window provably empty. The `set_executed` ≤5/cycle proof (AMO and SC fires never coincide) is a
   careful per-thread case split. **Sound.**
5. **LR/SC (Block §6.3a, StoreUnit §3.4, LoadUnit §3.9).** Cacheable reservation with a closed 4-mutator
   list, 8 B reservation-set granularity, SC three-term verdict; NC path via the System monitor with
   `excl_in_flight` one-outstanding-per-hart and an orphan-release condition. The same-hart-intervening-store
   split (cacheable: non-mutator; NC: monitor fails) is explicitly grounded in the A-extension's
   "other-hart only" requirement. **Sound and well-documented.**
6. **TLBI stale-on-entry (Block §6.7, LRQ §3.6, PSQ §3.9).** No epochs; load side serializes one
   outstanding `translate_req` per entry and drops the condemned response; store side flags `tlb_txn` slots
   and matches-and-drops flagged responses; retired stores drain under the old mapping (correct, since they
   are committed). `tlbi_sync_comp` aggregates both structures' stale counts. **Sound.**
7. **Squash/recovery (Block §6.6, Parent §3.2).** Instruction-granular, mark-and-drain, forward-only
   allocation, one-cycle mark pass, per-key-space range arguments (`vsq_snap`/`lq_snap`), owner conjuncts on
   shared structures, and I19 governing surviving references. The logical-death-at-mark /
   physical-free-async split is applied uniformly. **Sound.**
8. **Vector semantics (Block §3.5, VectorLSQ, MergeBuffer, LoadUnit §3.1a, StoreUnit §3.1a).** The
   flow→cflow model with line-membership coalescing and bank-conflict splits, `nsLsElem` static reservation
   with STA-time release, first-arrival initialization (mask/tail/`vstart` policy), idempotent rewrite,
   fault-only-first with `vl_new` single-carrier and finality gating, and `vstart` three-case are mutually
   consistent. The natural-alignment invariant (every flow ≤8 B aligned to its extent ⇒ no flow straddles a
   line) is what makes `psLsElem ≤ nsLsElem` and the per-element `elem_valid` bitmap sound, and it is stated
   on both the formation and merge sides. **Sound.**
9. **memoryType (Block §5).** 3-bit/5-value encoding with reserved-code assert, PMA+PBMT classification,
   probe-fires-regardless, type-on-PA-access, NC-atomic-fault, and per-spec slices. The forwarding type gate
   (only cacheable→cacheable forwards) and the IO/device commit gate are consistent with the encoding.
   **Sound** (see F13 for one labeling note).
10. **Credit accounting (PSQ §3.0, Block §2.6).** Five exhaustive mutators, single owner, bundle-sum bound
    `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` satisfied at both tiers (80 ≥ 22, 24 ≥ 22), and the
    `eorn` over-reserve cap with retreat debit/recovery. **Sound and testably conserved.**

**Residual risk areas (not defects, but where correctness leans on an argument rather than a mechanism):**
- The release-vs-detection race (RAW §3.2 #1) rests on the committed-frontier read ordering; it is argued,
  but it is the most timing-sensitive invariant in the set and deserves a dedicated red test.
- The no-alias condition depends on the liveness gate being applied at *every* compare site. The sites are
  enumerated (LRQ §3.2, RAW §3.3, StoreSetCL §3, RAR §3.3, LoadUnit §3.3, VSQ §3.3b), but a single missed
  site would silently reintroduce aliasing. A static check that every `is_before`/`is_not_before` call site
  is paired with a liveness-gate read would harden this.
- IO/device commit-gate correctness depends on the breaker (LRQ §3.9) always being able to find a victim;
  the two-class victim search with head-sparing is plausible but is the newest-looking mechanism and merits
  focused tests.

---

## 6. Hardware implementation friendliness

**Friendly aspects.**
- **Clear-at-admission doctrine (I20)** and single-writer discipline eliminate the classic
  missed-clear-on-exit bug class; every per-occupancy field is born clean. This maps directly to RTL with
  reset/alloc-time initialization.
- **No stored age matrix** — the age relation is a combinational predicate export; no O(n²) matrix flops.
- **FreeList with two-phase allocate and pending-free drain** is a standard, cheap hardware pattern; the
  `size % free_width == 0` invariant and FL-2 freed-slot delay are implementable with simple counters.
- **Structural TLBI freshness** (no epoch counters, no comparators) saves state and avoids a whole class of
  wrap bugs.
- **Bounded walks everywhere** with explicit per-cycle caps (retire ≤ `uopNum_max`, cancel ≤ `VSQSize`,
  StoreSet squash ≤ `VSQSize/N + 2·LFSTEntries`, replay search ≤ `PSQSize`).
- **Deterministic arbitration** (work-conserving round-robin, oldest-wins) with named rotation state.

**Cost/feasibility concerns.**
1. **Seven prefix folds per cycle.** The parent computes six VSQ-id frontiers plus `psq_cmt_ptr` each cycle
   from committed state (PSQ §3.8: one shared ready mask, seven folds over up to `VSQSize` entries). Seven
   prefix scans of 128 entries per cycle is a real combinational block; at the VLEN=256/512 tiers
   (`VSQSize` 256/512) this will not close timing as a pure combinational fold. Plan to register the folds
   or incrementalize them (advance-on-event with re-base on squash) before RTL.
2. **CAM read-port counts.** RAR needs `LoadPorts` query ports + 1 release port (4 read ports at parity);
   RAW needs `P0Slots = 4` `violation_match` + 4 `overlap_match` evaluations per cycle; PSQ forwarding scans
   the window per load lane. LQSupport §5 explicitly drops banked write ports as "floorplanning," but the
   *read* port counts are behavioral here and expensive in silicon. This is the single largest
   micro-architecture cost in the set.
3. **Non-power-of-two VLQ depth (120).** Slot projection is `ptr mod 120`, a true modulo, not a bit slice
   (VLQ §1 acknowledges this). It also constrains legal thread counts (120's odd factors). Rounding VLQ to
   128 would restore bit-slice slots and simplify the age/slot projection at small area cost.
4. **MergeBuffer writes the VRF directly.** Up to `LoadPorts = 3` byte-masked partial vector-register
   writes per cycle from MergeBuffer, in addition to WriteBack's scalar path. Byte-masked VRF write ports
   are costly; Block §2.2 correctly logs this as a PhysRegFile neighbor obligation, but it should be priced
   early in physical design.
5. **Wide one-cycle transports.** `fu_real_complete` is an `IQSize`-wide mask; `kill_cflow` can name up to
   `LRQSize` entries in the squash cycle; the pending-table clear (order 7c) walks up to `VLQSize` records
   in one cycle with "no resume point." All are fine in CL, all need banking or multi-cycle paths in RTL.
6. **Single-beat drain (`DcacheWritePorts = 1`)** is a functional simplification that also bounds drain
   logic, but see §7 for the performance implication.
7. **`tlb_txn` 16-slot global table with entry-driven-first allocation priority** is small and fine; the
   priority asymmetry is bounded on both sides (PSQ §2), which is good.

**Verdict:** the architecture is implementable; the hot spots are the per-cycle frontier folds, the CAM
read ports, and the MergeBuffer VRF write path. None is a blocker; all should be floorplanned early.

---

## 7. Suggestions (performance and hardware cost)

### Performance
1. **Raise `DcacheWritePorts` to 2 (or add a second drain issue slot).** A maximal vector store uop
   (16 cflows) takes 16 cycles to drain at 1 beat/cycle; this is the dominant serialization for scatter and
   for store-heavy vector kernels. Doubling the drain width halves head-of-line drain latency and directly
   feeds the NSQ promotion loop faster (drain is the credit-return engine). Cost: one extra D-Cache write
   port and a 2-way drain arbiter.
2. **Raise `FlowIssueRate` to 2 for the vector STA/LDU pipelines.** Generation pacing at 1 cflow/cycle
   means a maximal uop occupies its STA pipeline 16 cycles. A rate of 2 halves vector store address
   generation and translation demand. This must be co-designed with `DTLBPorts` (currently 7) and the
   `write_addr` per-cycle bound (`storeAddrPorts + VStoreAddrPorts = 3`), which are the actual caps.
3. **Consider limited multi-store forward merge for `C_SMF`.** Today an `incomplete` forward (a load covered
   only by the union of two older stores) replays with `C_SMF` rather than merging. The common case is two
   adjacent scalar stores covering one load; a 2-store merge at the forwarding CAM would cut replay traffic
   meaningfully on store-dense code. This is explicitly out of scope now ("no multi-store merge"), so treat
   as a measured upgrade, not a spec defect.
4. **StoreSet strict mode is conservative by construction** (a strict load waits on the whole
   `st_addr_ready` frontier up to `sq_snap`). The decay via `strictResetPeriod` is good; consider also
   clearing `strict` on a configurable number of successful non-violating completions to reduce persistent
   frontier waits.
5. **The commit gate at `psq_cmt_ptr` holds ROB commit on the RAW check (3 cycles).** Bounded and correct,
   but it serializes commit behind the check for store-heavy heads. If commit pressure shows up, the check
   latency (P0–P3) is the knob to shorten.

### Hardware cost
6. **Round `VLQSize` to a power of two (128).** Removes the mod-120 slot arithmetic, simplifies the
   `LQIdW`/`LQIdxW` projection, and widens the legal thread-count set. The 7.5×`MaxFlowNum` sizing ratio is
   a throughput choice, not a correctness bound, so this is low-risk.
7. **Register or incrementalize the six frontiers + commit fold.** Replace the seven per-cycle combinational
   prefix folds with event-driven pointer advance (advance when the blocking fact clears) plus a full
   recompute only on squash re-base. This is the highest-leverage RTL change for the frontier logic.
8. **Bank the RAR/RAW CAMs** (the spec already names `numWBank = 8` as a dropped floorplanning concern).
   Reintroduce banking for read ports too, or time-multiplex the query lanes, to cut port count.
9. **Drop the dead fields (F10) in any hardware-facing payload revision** (`l1_data`, `storeList.rob_idx`,
   RAR `data_valid`, the five frozen insert fields). They are free in CL but real bits in RTL.
10. **Budget the MergeBuffer→VRF write path early.** If 3 byte-masked vector write ports are too expensive,
    an alternative is to stage completed uop data in a small write buffer and drain it into the VRF at a
    lower rate, trading completion latency for port count. The current signal-only `create_vec_load` design
    already separates completion from data, which makes this option available without touching the
    completion protocol.

---

## 8. Bottom line

The LSQv2 STE100 spec set is **consistent, clear enough, self-contained, and logically coherent to a high
bar**, and the architecture it describes is **functionally correct by its own arguments** and **feasible to
implement**, with known and honestly-logged cost hot spots. The defects worth fixing before implementation
are concentrated and small:

1. Resolve the cross-line store link/drain-order contradiction (F1).
2. Align the no-alias assert to the per-thread bound (F2).
3. Reconcile the direct-edge exceptions with the parent-routing rule (F3).
4. Renumber Parent §1.2a rows (F4) and fix the minor citation/terminology drifts (F5–F15).

None requires an architectural change. The performance suggestions in §7 (drain width, generation rate,
frontier incrementalization, power-of-two VLQ) are the highest-leverage improvements and are all compatible
with the existing invariants.

# LSQv2 Spec Set — Consolidated Independent Review (2026-11-09)

> **Scope:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2*` — 15 files, ~5,100 lines:
> `LSQv2_Block_Spec.md` + 14 sub-block/injection specs (LSQParentCL, LQSupport, VirtualLoadQueue,
> VirtualStoreQueue, PhysicalStoreQueue, LoadQueueRAR, LoadQueueRAW, LoadQueueReplay, LoadUnit,
> StoreUnit, MergeBuffer, VectorLSQ, StoreSetCL, TestbenchInjection).
>
> **Method:** every file read in full by one reviewer; cross-file claims verified against the cited
> home sites; consistency, clarity, self-containedness, logical coherence, functional correctness,
> hardware friendliness, and performance/cost improvement potential assessed.
>
> **Independence:** this review was performed from the spec texts alone. No other reviewer's report
> (including prior LSQv2 reviews in this folder) was read at any point. Findings are numbered
> (F-1 … F-n) and each carries the file/section evidence it was found at.

---

## 1. Executive Summary

The LSQv2 spec set is an unusually disciplined piece of hardware specification work: single-homed
definitions, machine-checkable invariants, bounded walks with named stop conditions and resume
state, an explicit ruling trail (ADR 0043 §1–§20, ADR 0058, and dated amendments), and — rare in
spec work — an *honest gap register* that declares its own unmet obligations rather than hiding
them. Judged as a design, the architecture is **functionally correct in its central ordering and
recovery mechanisms** (the `sta_done`/settled-escape family, the RAW-nuke repair loop, the
AMO-DRAIN window proof, the credit-conservation arithmetic, the echo-identity holds) with **one
undischarged correctness obligation: the post-ORB replay/search liveness proof** (F-2). Judged as
a buildable blueprint it is **hardware-friendly in discipline but heavy in state** — a large
number of CAM/record arrays and several wide bitmap matches that invite consolidation (§7). Its
largest weakness is not architectural but **procedural**: the verification debt (251 named test
files, 1 on disk) is an order of magnitude larger than any design gap (F-1), and the text itself
has accumulated enough supersession archaeology that extracting "the live rule" now costs real
effort (F-3).

**Verdict table**

| Question | Verdict | Key evidence |
|---|---|---|
| Consistent? | **Yes, with 4 localized stale-text defects** | F-4 … F-7 below |
| Clear? | **Adequate but over-dense**; live rules buried in strike history | F-3 |
| Self-contained? | **Yes, by design** (cite-first discipline); external seams honestly declared | §3 |
| Logically coherent? | **Yes** — the R5/M1/G-42/G-48 mechanism family interlocks correctly | §4 |
| Functionally correct? | **Yes by design argument**, modulo one undischarged liveness proof | F-2, §5 |
| HW-friendly? | **Yes in discipline; costly in state** | §6, §7 |
| Perf/cost improvements available? | **Yes** — 6 concrete suggestions | §7, §8 |

---

## 2. What the spec set says (one-paragraph orientation)

The LSQ v2 is a clean-room rebuild of the O3 load/store queue around XiangShan's sub-queue
architecture: per-uop ledgers (VLQ/VSQ) keyed by extended-width age keys, credit-metered
store allocation (`nsLsElem` at dispatch, `psLsElem` cflows at STA), a free-list PSQ of cflow
entries with a uniform `{line PA, 64-bit bitmap}` forwarding key, per-cflow load residency
(LRQ) with a 9-value replay cause set, registration-based RAR/RAW with the visibility frontier
as the RAW registration/release key, an all-store NSQ with commit-gate re-issue (ADR 0058
replacing the deleted ORB), a per-cflow vector load/store datapath (coalesce → cflow → one
TLB translate + one `VLENB`-wide dcache beat per cflow) with MergeBuffer partial-write
completion, and mark-and-drain squash recovery. Ordering rests on six VSQ-id prefix frontiers
(`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`) folded
by the parent from PSQ-produced per-entry facts.

---

## 3. Consistency & Self-Containedness

### 3.1 Cross-file consistency — what holds

The set's consistency machinery is real, not aspirational:

- **Widths** are homed once (Block §2 "one width home" table) and sub-blocks cite rather than
  redefine; the `VSQIdW = n+2` / `LQIdW = n+2` age-key split (ADR §20 G-18/G-33) is applied
  uniformly at every compare and storage site checked (PSQ, RAW, RAR, StoreSetCL `state_lfst`,
  MB slot `entry_id`, LRQ compares).
- **The predicate law** (`is_before`/`is_not_before`/`is_after`, sign-of-subtraction over the
  extended key, `(frontier, reference)` convention) has exactly one definition (Block §0) and
  every wake/gate row checked (LRQ §3.2's 8-cause table, RAW §3.1/§3.2, LoadUnit §3.3, VSQ
  §3.3b, StoreSetCL §3.4) uses it in the ruled operand order with the liveness-gate exemption
  applied consistently to `sq_snap` and strict-mode `block_ref` only.
- **Port payloads** agree between producer and callee declarations: `write_addr`/`write_data`
  (PSQ §1.1 authoritative, StoreUnit §1.2 adopts verbatim), `generation_alloc`'s combinational
  `[(lq_idx, lrq_idx)]` return (LRQ §1.1 ↔ LoadUnit §1.2), `set_store_delivery_done` (Block §3.6
  ↔ Parent W19b ↔ VectorLSQ §1.3), `uop_drained` (Parent W20 ↔ VSQ §1.2 ↔ PSQ §3.5),
  `kill_cflow` (LRQ §1.4 ↔ LoadUnit §1.1), `mark_store_addr_ready(tid, vsq_id)` (StoreUnit ↔
  StoreSetCL §1.1). The 51-row Parent W-table (§1.2b) matches the child declarations spot-checked.
- **The M1 family** — `sta_done` conjunct on both retire-gate facts, the pre-STA HOLDS /
  drained LEAVES / excepting-AT-STA PASSES three-case discipline, the `psLsElem = 0`
  zero-participation carve-out, the placeholder carve-out — is stated identically at Block §0,
  PSQ §3.4/§3.8, VSQ §3.2 #1b and LoadUnit §1.3; the negative cases ("a reader must not
  conflate the two") are stated at each home.
- **ADR 0058 (ORB deletion)** is landed in all 15 files without residual live ORB mechanism;
  every ORB reference is either struck-with-replacement or a tombstone naming the replacement
  (reservation pointers + PSQ search + NSQ replay + commit gate).

### 3.2 Defects found (localized stale/contradictory text)

- **F-4 (Medium, stale text — the one real contradiction): RAR cross-line registration count.**
  `LSQv2_LoadQueueRAR_SubBlock_Spec.md` §0 (3rd bullet) still says a line-crossing scalar load
  "is still **one cflow** whose two halves are a pipeline splice … so it still **registers once**",
  and §5's fragment-pair bullet keeps a live clause "never two RAR registrations"; §5's
  "Scalar misaligned loads" bullet says in one sentence "the count is **1, not 2**" and in the
  next "a line-crossing scalar load = **two** RAR registrations". The normative ruling
  (W4-F03(a), C1-5 as amended, RAR §3.1 #1, RAR §6 `test_per_cflow_registration.py`, LoadUnit
  §3.6 #7, LRQ §2) is **TWO registrations (one per cflow)**. The same stale "single RAR
  registration" wording appears in `LSQv2_TestbenchInjection_Spec.md` §3 (scalar stub "Covers"
  row). A reader can plausibly build the wrong structure from RAR §0/§5 alone. **Fix:** delete
  the stale clauses; make the §0 bullet and §5 state one number.
- **F-5 (Low, loose wording): RAW cross-line "two slots in one call" residue.**
  `LSQv2_LoadQueueRAW_SubBlock_Spec.md` §5 says a cross-line store's two cflow slots ride
  "two calls **or one call's two slots**", but ADR §20 M6 + `FlowIssueRate = 1` make the two
  cflows cross-cycle from one STA pipeline (PSQ §3.1, StoreUnit §3.6), so "one call's two
  slots" is unreachable for a single pipeline. Harmless, but it contradicts the census premise
  (`P0Slots = 4`) the same file builds.
- **F-6 (Low, deliberate coupling — flagged for awareness): the `raw_check_settled` +3
  countdown duplicates RAW's P0→P3 depth** (PSQ §2 ctrl row). The spec acknowledges the
  change-coupling ("a RAW pipeline change must update this countdown; no RAW-exported settle
  signal exists"). This is a two-home constant in a set that otherwise enforces one-home
  constants (I2). Suggest exporting a settle event from RAW at implementation (§7, S-6).
- **F-7 (Low, stated derivation debt): MergeBuffer cflow return beat/fault bound `≤ LoadPorts`
  is annotated "assumed — no in-set derivation located"** (MergeBuffer §1.1, C-D12). The bound
  is right (≤ LoadPorts cflow completions/s3 per cycle) but the derivation should be stated to
  close the annotation.

### 3.3 Self-containedness

Genuinely strong. Every cross-file term carries a "definition home / this file states its own
half" split (`uop_id`, `sq_phys_idx` ≡ VSQ id, `cflow-resident`/`raw-check-complete` spellings,
`elem_to_cflow` per-entry home, `LQIdW`/`SQIdxW`). Block §0's glossary rows give the vocabulary;
TestbenchInjection closes the "no producer exists" class of gaps (RAR release injector, PMA
table, vector/scalar stubs). External seams that remain **outside** the set (DTLBProbeCL E2
addendum, IQ W33 mirror + replay path, ReadOperand Phase A, WriteBack `isSquashed`, Commit/ROB
gate, PL2/Sbuffer) are declared as parked/owed in Block §9 rather than silently assumed — the
right posture.

---

## 4. Logical Coherence

The design's hard problems are ordering and recovery, and the mechanism family interlocks
correctly as traced:

1. **Vacuity fix (M1).** Both retire-gate facts are empty-set universals over cflow sets;
   `sta_done` (set at `write_addr`, cleared at admission per G-3) converts "no address *yet*"
   from a vacuous pass into a hold. The settled escape (F1-A) prevents the dual failure (a
   drained entry re-admitting itself). The three cases (pre-STA / drained / excepting-at-STA)
   are distinguished at every site checked. Coherent.
2. **Program-order hold without a load park (R5).** The store-retire gate holds the ROB head
   instead of parking loads; completed-ahead loads are repaired by the RAW nuke (squash+refetch,
   §14 G-6), which requires the RAW registration/release key to be the *visibility* condition —
   the re-key is present at RAW §3.1/§3.2 and the release-vs-detection race is pinned by the
   "committed frontier" timing note (RAW §3.2 #1). Coherent, and the failure mode the design
   avoids (registration releasing early against a replay-limbo store) is explicitly covered.
3. **AMO-DRAIN deadlock-freedom.** `sq_snap` sampled pre-own-reserve ⇒ the own SQ half sits at
   `vsq_id ≥ sq_snap` ⇒ the drain gate and the empty forward window need only strictly-older
   stores (Block §6.3, LoadUnit §3.9). The C_ST + `amo_std_done` STD gate compose without
   circularity (the RMW compute never waits for its own operand). Coherent.
4. **Credit conservation.** Five mutators (reserve / STA release / drain free / cancel return /
   replay-free) against one PSQ-owned counter, with the three-branch cancel return
   (`nsLsElem_resv` pre-STA arm, per-entry frees + `psLsElem_latched − k` residual) closing the
   partial-run leak. The arithmetic checked out on the worked cases (aligned scalar −2/+1/+1;
   line-crossing −2/0/+1/+1; zero-participation −nsLsElem/+nsLsElem; replay-free = full run +
   residual with fresh reservation at re-promotion). Coherent.
5. **Identity outliving kills (G-16/G-41/G-48).** `lrq_idx`/`tlb_txn` slots held until in-flight
   translate and D-Cache echoes are matched-and-dropped; the VLQ `lq_idx` hold feeds the MB
   stale-arrival filter; the liveness gate resolves stale compare targets instead of comparing
   them. The no-wedge argument (DTLB/D-Cache always answer) is sound. Coherent.

**F-2 (High, the one undischarged coherence obligation): post-ADR-0058 liveness proof.** The
ORB's standing exchange carried a head-advance proof; with the array deleted, the replacement
liveness ("PSQ-full search + NSQ replay + waiting composition + commit gate") is explicitly
**not proved** — PSQ §3.6 deletion record: "the replacement proof … is owed and undischarged.
No claim in this file asserts that the replay/search machinery preserves the drain frontier's
advance"; Block §8 lists it as a live item ("post-ORB liveness owed"). Several sub-results exist
(the restored `in-window ⇒ holder` lemma, rule-0 head priority, retreat floor at `psq_cmt_ptr`),
but no monotone-measure argument closes the loop (victim replay → re-promote → re-STA → search
recurrence). Until that proof exists, a pathological PSQ-full/replay interleaving cannot be
ruled out by the text alone. This is the single most important item on the spec's own register
and this review confirms it is real, not bookkeeping.

---

## 5. Functional Correctness

Checked against the usual correctness obligations for an OoO LSQ:

- **Memory ordering / memory model:** RVWMO-sane. Forwarding = youngest full-covering entry
  with the intra-uop guard at exactly the two match sites (I16/§14 G-5); no-merge `C_SMF`
  is conservative (spurious replay, never a wrong value); NC/IO one-shot head issue (§20 G-44)
  plus PL2-side NC visibility (W4-PF09) is coherent; local store visibility at accept
  (W4-F11(b)) is argued against the L1D Sbuffer overlay — the spec correctly notes its
  correctness now leans on the L1D/PL2 neighbor specs (ADR 0045 amendment moves the gate's
  proof there), an external dependency to keep on the seam list.
- **Violations:** RAW detection is registration-based with the matched-delay pair
  (`num_w_delay = 2` + P0–P3) proven tight, and the same-cycle window is closed by the
  same-pass bypass (§20 G-36) — a subtle hole that was found and closed. RAR's `flushAfter`
  preserves the older load and kills strictly younger (W2-PF05 anchor ruling) — correct.
  Nuke = squash+refetch (not stored-VA replay) is applied uniformly; the two replay kinds
  (live-entry vs nuke) are distinguished at every site checked.
- **Traps/vector restart:** `vstart` three-case, R2 drain-then-trap owned by the VSQ head walk
  with the `chunk_idx`-based `vstart` formula (W4-F04-J3), G-49's `old_vd`-initialisation
  preservation (including the all-below resume as a vacuous completion) — traced consistent
  across StoreUnit §3.1a, VSQ §3.2 #3, MB §3.4/§3.5.
- **Corner cases explicitly closed:** zero-participation load/store (§15 R2 / §20 G-12/21),
  FENCE/aq placeholders (M3 two-trigger free), 128-FENCE wedge, `SEGMENT ∧ nf = 0` illegal,
  mixed hit/Nack per-slot RAW fire (g-19b), SC/AMO two-write discipline (C-C21), TLBI
  mark-time epoch (G-30/G-10), bank-conflict-split attribution (G-41), first-fault
  min-element truncation (g-V7), `vl_new` truncating-uop exclusivity (g-V9).

Residual correctness risks beyond F-2: (i) the accept-vs-response local-visibility argument
depends on L1D/PL2 overlay correctness (external); (ii) the `raw_check_settled` +3 coupling
(F-6) can silently desynchronize if RAW is retuned; (iii) all correctness-relevant invariants
are asserted but — see §6 — essentially untested (F-1).

---

## 6. Hardware-Implementation Friendliness

**Strengths (the spec is written like an RTL microarchitecture, unusually):**

- Every walk carries a per-cycle bound, stop condition and resume state (review R3 F-17 sweep:
  VLQ dequeue ≤ VLQSize, VSQ retire ≤ `uopNum_max`, dealloc advance = trigger rates, PSQ
  drain = `DcacheWritePorts`, frontier folds = one fact-vector eval + prefix reductions
  (W3-F07), StoreSet squash walk = `VSQSize + LFSTEntries` one pass).
- Producer-dedicated `write_addr` ports (C-G01), aggregated FreeList confirms (U-F04),
  precomputed victim/frontier bitmasks instead of iterative walkers (W3-F07), one-call-per-
  interface with multi-entry payloads (I5), combinational index returns (ADR 0024 D1),
  clear-at-admission doctrine (G-23) making every recycled entry born-clean — all
  RTL-realizable shapes.
- Determinism contract (I6, det=1) and the Next-State/5-layer CL discipline (Block §9) map
  cleanly onto `@update_ff`/`@update_once` → FF/comb RTL.

**Friction points (HW cost — see suggestions S-1…S-3):**

- **State volume keyed on `(tid, vsq_id)`:** PSQ alone carries `nsLsElem_resv`, `sta_nsLsElem`,
  `psLsElem_latched`, `addr_arrived_cnt`, `sta_done` (5 arrays), plus StoreUnit's `sc_rec` and
  `fault_latch`; each is write-once-per-occupancy with an admission-edge clear. All share one
  key and one lifetime — prime candidates for one multi-field RAM (S-1).
- **CAM budget:** RAR 16-bit-hash CAM (96×), RAW 24-bit key + mask CAM (56×) with the P0
  bypass, PSQ forward CAM over 64 entries × 64-bit bitmap + age matrix, StoreSet `storeList`
  (128× CAM) + SSIT/LFST; the forwarding match (`B ∩ entry.bitmap ≠ ∅` + coverage test) is a
  64-input AND-OR per entry per query.
- **The PSQ data buffer is two-tenant** (element set → data) with a park-reuse tenancy inversion
  and a partial-chain park split — implementable (the `dataValid` gate separates phases) but
  delicate; it deserves the adversarial tests the spec already lists.
- **Latency constants left as parameters** (`L1_HIT_LAT`/`L2_HIT_LAT`, DTLB hit/miss latency)
  feed the early-wakeup shift-register depths; the spec's U-PF10 constraints (`L1_HIT_LAT >
  ISS_LAT = 2`) must be enforced at configuration or the depths go negative.

---

## 7. Suggestions — Performance

- **S-4 (throughput, highest leverage): raise the vector cflow generation/accept rate.**
  `FlowIssueRate = 1` cflow/cycle/pipeline makes a maximal vector store/load occupy its STA/LDU
  pipeline for `psLsElem` cycles (≤ 16 at VLEN=128) and the drain for `psLsElem` beats at
  `DcacheWritePorts = 1` — a 16-cycle round trip per maximal uop per side. The spec marks
  `FlowIssueRate` "not a tuning knob without a new ruling" (Block §2.3) — so the recommendation
  is precisely to take that ruling: allow 2 cflows/cycle into the STA/LDU (pipelined s0a already
  forms 1/cycle) and/or dual-issue `write_addr` on `storeAddrPorts = 2`, keeping `K` drain
  beats ≥ 2. Everything downstream (M6 per-cflow calls, LRQ `alloc_width`, RAW P0 census) is
  already parameterized to absorb it.
- **S-5: multi-store forwarding merge to kill `C_SMF`.** v2 forbids forwarding merge across
  entries (uniform key, single-entry youngest cover); a two-entry byte-level merge (or simply
  "youngest per-byte") converts most `C_SMF` replays into hits at the cost of a wider data mux.
  `C_SMF` is the most performance-relevant replay cause; the wake (`drain ∨ visibility`) is
  conservative. This is an explicit v2 scope cut — worth revisiting behind a config bit.
- **S-6: replace the PSQ `raw_check_settled` +3 countdown with a RAW-exported settle event.**
  Removes F-6's desync hazard and one global-ish timer; RAW already computes the P3 outcome.
- **S-7: widen the RAR scan (and/or LRQ re-issue) rate.** RAR's query is staged ≤ 1/cycle
  behind `rar_p0` (G-37) and LRQ `reissue_out` is 1/cycle (assumed decision). Both are
  conservative-by-rule, not by hazard; 2/cycle cuts replay round-trips under load, at the cost
  of a second CAM read port (RAR) or a wider oldest-scan (LRQ).
- **S-8: quantify the RAW-nuke cost before cutover.** Detection is +3 and repair is a full
  squash+refetch of the load's instruction. That is the ruled repair (§14 G-6), and the StoreSet
  discipline is designed to make it rare — but the only acceptance window is the ±10% report-only
  cycle window. The parity suite should record nuke counts and refetch cycles per benchmark so
  the cost is measured, not assumed (the Q-8 re-baselining note already anticipates this).
- **S-9 (minor): the s3 park occupies a whole LoadPorts instance** (s0/s1 stall behind it). The
  `C_DM` + LRQ-retry fallback is already recorded (LoadUnit §3.5) — adopt it if parity shows the
  stall dominating, per the spec's own instruction.

---

## 8. Suggestions — Hardware Cost

- **S-1: merge the per-`(tid, vsq_id)` record arrays into one structure.** PSQ's five arrays
  (`nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `sta_done`) share
  key, lifetime and clear discipline (all born at admission, cleared at admission); StoreUnit's
  `sc_rec`/`fault_latch` are the same shape. A single (say) 128×~60-bit RAM with one write port
  per edge class preserves the spec's semantics and removes 6–7 small CAM-like arrays. The spec
  is silent on physical factoring (it rules semantics, not layout), so this is free to take.
- **S-2: hash-prefilter the PSQ forward CAM.** The forward query currently matches
  `{line PA, bitmap}` over the whole 64-entry array per query per LoadPort. A small line-hash
  prefilter (like RAR's 16-bit fold) that gates the expensive bitmap/coverage stage cuts the
  comparator count substantially; false positives are already an accepted class (C_SMF
  conservative), so a hash is safe if the coverage test stays exact on the survivors.
- **S-3: age-matrix realization.** VSQ §1.3 exports `age_matrix(a,b)` "as a built table or a
  combinational compare over the enqueue/dequeue positions"; a 128×128 table is 16 Kbit — the
  combinational `is_before` compare over the extended keys is cheaper and already the ruled
  predicate. Fix the export as the compare form at implementation and delete the table option,
  or the two forms may diverge. Likewise the MB `elem_to_cflow` re-derivation and the two-tenant
  data buffer (S-10, low): keeping the element set in a *separate* small array beside the data
  buffer (8 B/16 B as computed) removes the tenancy inversion at trivial cost — the spec chose
  reuse to avoid new state, but with S-1's consolidation there is headroom.
- **S-11: `DcacheWrTagW`/outstanding-beat table (PSQSize = 64 records)** is correctly sized by
  rule; consider deriving the tag width from the *outstanding* bound (`K + latency`) rather than
  `PSQSize` if the tag pool turns out oversized — a small saving, not urgent.

---

## 9. Verification Debt & Open-Risk Register (confirming the spec's own register)

| Item | Status | Comment |
|---|---|---|
| F-1: 251 named tests vs 1 on disk (`test_w0_frozen_ports.py`) | **UNMET (declared, I8 PENDING)** | The single largest gap; every mechanism above is asserted-in-prose only. The §6/§7 obligation tables are excellent test *plans* — they need building. |
| F-2: post-ORB replay/search liveness proof | **OWED (declared)** | See §4 — the one real correctness obligation. |
| `g-21` six-frontier monotonicity proof (`test_frontier_monotone.py`) | **UNMET (declared)** | The frontier family is the design's spine; the proof should precede cutover. |
| Block §9 owed derivations (beat/fault bounds, frontier samplers, L1/L2 latency values, LRQ re-issue rate) | **OWED (declared)** | Small, tractable. |
| Gate tools (`wrow_census`, `applied_form_census`, `open_flag_census`) | acceptance lines stated; last measured status partial | Keep the pre-commit gate set green before the next landing. |
| External seams (DTLBProbeCL addendum, IQ W33/replay, ReadOperand, WriteBack, Commit gate) | parked in owner files | Correctly declared; track at integration. |

---

## 10. Bottom Line

- **Architecture:** sound. The ordering/repair core (frontiers + `sta_done` + RAW-nuke + credit
  metering) is coherent under the corner cases the set itself enumerates, and the design makes
  its trade-offs explicit (no Sbuffer, no multi-store merge, nuke-not-repair, park-not-replay).
  The one hole is the liveness proof the ORB deletion left behind (F-2) — close it before cutover.
- **Spec quality:** high on rigor and honesty, low on readability. The strike-history
  accumulation has crossed the point where a fresh implementer needs a normative-only distillation
  (F-3); the fix is an editorial compaction pass, not a redesign.
- **Hardware:** implementable as written; expect real area in CAMs and per-uop records, addressable
  by S-1/S-2/S-3. Performance headroom exists at the generation/drain width (S-4) and in the
  forwarding merge cut (S-5); both are ruled-decisions, not hidden work.
- **Priority order:** (1) build the test suite (F-1); (2) prove replay/search liveness (F-2);
  (3) fix the RAR stale-text contradiction (F-4); (4) land S-6 (cheap, removes a desync
  hazard); (5) take the FlowIssueRate ruling (S-4) with parity measurements in hand.

*(End of report — independent review, no other reviewer's report consulted.)*

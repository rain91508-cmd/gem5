# LSQv2 Spec Set — Consolidated Independent Architecture Review

**Date:** 2026-12-01
**Scope:** all 15 files `src/cpu/pyo3/docs/block_spec_cl/LSQv2_*` (~5,426 lines)
**Method:** full line-by-line read of every file in the set, in the main agent; no sub-agents; no other reviewer's report was read (independence requirement). Findings below cite file + section only.
**Review questions:** (1) is the spec consistent, clear, self-contained, logically coherent; (2) is the architecture functionally correct and hardware-implementation friendly; (3) suggestions for performance and hardware cost.

---

## 1. Executive Summary

**Verdict in one paragraph.** The LSQv2 spec set describes a XiangShan-class load/store queue with a per-uop ledger layer (VLQ/VSQ), a physical cflow layer (PSQ/LRQ), registration-based violation detection (RAR/RAW), an all-store parking/replay queue (NSQ), a vector merge buffer, and a StoreSet predictor. As an *architecture*, it is **functionally sound and unusually well-argued**: ordering, credit conservation, liveness, and alias-safety are each backed by explicit proofs or invariant statements, and the corner-case space (zero-participation uops, placeholders, line/page crossing, sibling-rob_idx reuse, wrap, TLBI races) has been systematically enumerated and closed. As a *document set*, it is **consistent and logically coherent but weak on clarity and qualified on self-containedness**: the normative text is interleaved with several months of amendment archaeology (STRUCK/SUPERSEDED/RULED stamps, four-generation design churn, dated ruling ids), and correctness authority is repeatedly delegated to external ADR texts that are cited but not restated. As a *hardware target*, the CL model is faithful and HW-aware (bounded walks, quantified storage, XS-parity staging), but several constructs — the six per-cycle combinational frontier folds, the combinational dispatch-admission chain, NSQ instruction storage, and pipeline-instance-occupying parks — would need re-timing or restructuring before silicon. The single largest program risk is validation: per the spec's own invariant I8, only 2 of 279 named test files exist on disk, so every correctness argument here is *paper-proven, not machine-proven*.

**Ratings (this reviewer's judgment):**

| Dimension | Rating | One-line basis |
|---|---|---|
| Consistency | **Strong (A−)** | Single-home rules, census gates, alias tables; residual drift risk from multi-home restatement |
| Clarity | **Weak (C)** | Dense multi-KB table cells; normative law interleaved with amendment archaeology |
| Self-containedness | **Qualified (C+)** | Set-internal cross-refs are disciplined; heavy unresolved dependence on ADR corpus + external blocks |
| Logical coherence | **Very strong (A)** | Explicit proofs (PT01, L1–L5, AMO-DRAIN, matched-delay), invariant-first writing |
| Functional correctness | **High confidence, unproven by tests (A− on paper)** | No logical hole found in this read; several correctness-critical mechanisms are subtle and test-less |
| HW friendliness | **Mixed (B−)** | Good storage/timing hygiene in most structures; frontier folds + admission path + NSQ storage are the hot spots |

---

## 2. Architecture as Read (reviewer's reconstruction)

- **Load side:** VLQ (120, one entry per load uop, completion-driven dequeue, exports `ld_wb_ptr`) · LRQ (120 aggregate, one entry per load *cflow*, birth at generation, 10-value cause set, banked oldest-first re-issue) · LoadUnit (s0–s3 scalar pipes + s0a/s0b vector coalesce; stateless-per-pass; s3 decision table rows 1/2/3/3b/4/5/5c/5d/6) · MergeBuffer (16 slots; direct partial writes into the renamed destination; first-arrival whole-register initialization; per-uop completion queue) · RAR (96, hashed-line registrations, release marking, flushAfter).
- **Store side:** VSQ (128 per-uop ledger, retire gate = executed ∧ sta_done ∧ PSQ-resident ∧ RAW-check-complete ∧ commit) · PSQ (64 free-list cflow entries; uniform line+bitmap forwarding key; drain in VSQ order at K=DcacheWritePorts=1) · NSQ (all-store parking, NSQSize=VSQSize, replay via W33 `replay_notify`; ADR 0058 eliminated the ORB) · StoreUnit (STA s0/s1 + s0a vector coalesce; STD chain accept; AMO two-write RMW; SC verdict; LR/SC reservation) · StoreSet (SSIT 1024 / LFST 64×2 slots / storeList VSQSize, strict mode).
- **Cross-cutting:** six VSQ-id prefix frontiers (`st_addr_ready`, `drain`, `visibility`, `retire_ready`, `data_ready`, `resp_frontier`) published by the parent as combinational folds; sign-of-subtraction age compares on extended ids (VSQIdW/LQIdW = n+2) with a liveness gate on stale targets; mark-and-drain squash (G-42) with instruction-granular ROB-slot boundaries (G-38); TLBI stale-on-entry with structural freshness (no era stamps after 2026-11-26); AMO-DRAIN with pre-own-reserve `sq_snap`; commit-gated one-shot IO/device loads; vector cflow coalescing by line membership with bank-conflict split (VLENB banks, one dcache beat per cflow).

---

## 3. Spec Quality Review

### 3.1 Consistency — strong, mechanically policed, with residual multi-home risk

**Strengths (evidence):**
- *Single-definition discipline.* Predicates `is_before`/`is_not_before` defined once (Block §0 predicate row) and "cited, not redefined" at ~20 RAW sites, every LRQ wake row, VLQ §3.5, StoreSet §3.5. Widths live in one home (Block §2): no local `ceil(log2(...))` definitions survive in any sub-block (each file's §1 preamble says so; e.g. RAW §1, RAR §1, VLQ §0). The `VSQIdW`/`VsIdxW` and `LQIdW`/`LQIdxW` age-key-vs-slot-index splits (G-33/G-18) are applied uniformly, including the honest non-power-of-two note (safe distance 256 vs window 240 at parity — VLQ §1, RAR §2).
- *Key-space alias management.* The `sq_idx`/`vsq_id`/`sq_phys_idx`/`producer_sq_idx` aliases are declared once at StoreSet §0 (g-P2 gloss) with per-consumer spellings preserved; `cflow_hint ≡ tlb_hint` on the load side is stated at LoadUnit §1.2/§3.2; `entry_id` = `lq_idx` identity chain is consistent across VectorLSQ/LoadUnit/MergeBuffer.
- *Wiring census.* The parent's 60-row W-table is checked by a Gate-2 tool against callee port rows (Parent §1.2b; gate GREEN per Block §7). Payload arity seams are explicitly closed (e.g. `mark_committed` list arity C1-6/M16 across LoadUnit/MB/VLQ; `set_reservation` 4-arg fix M-1).
- *Conservation bookkeeping.* PSQ credit accounting names exactly five mutators with an inline induction (PT01, PSQ §3.0); the TB-side five-term conservation counter (TB §4 #4) matches; LQSupport §1.1a honestly strikes a one-term equality it could not satisfy (C20) and re-homes the two-term conservation in the PSQ.

**Weaknesses / risks:**
- **C-1 (multi-home restatement).** The same rule is frequently restated at a "surface home", "definition home", and "mechanism home" (e.g. the `sta_done` conjunct appears in Block I4/I17/I18/§2.6/§3.6/§6.2/§6.4a/§7; the participation formula appears in LoadUnit §3.1a #1 as home and is restated in MB §2 and VectorLSQ §2/§4). The set manages drift by sweeps, but every sweep is manual and the files show evidence of past drift (e.g. MB §1.1 `seqnum` carrier residual; StoreSet `st_addr_ready_vec` phantom had to be hunted, F-46 correcting a false "zero occurrences" claim). This is the set's main *future* consistency risk.
- **C-2 (naming sprawl with vestigial fields).** `is_frag1` survives on the store side as an always-0 "class discriminator" kept for encoding stability (g-frag1), with ~2KB of LoadUnit §0 text explaining what it is not; `seqnum` is a functionally-inert pass-through (Block §3.1 seqnum ban) still riding three payloads; `addr_ready` in storeList is definitional-only with no operational reader (StoreSet §2 admits it); `ByteMaskW` is struck but cannot be grepped to zero because strike notes must name it (LQSupport §6 guard). Each is documented, but the accumulation is wire/field debt.
- **C-3 (dual contracts).** Block §3.1 carries a v1-frozen row and a v2 contract row for `execute_load` ("nothing in v2 may read" the vestigial args — Block B12); the frozen `ic_squash` keeps a vestigial `boundary_pos=None` arg coexisting with live sidebands of the same name (VLQ §1.1 name-collision note). Frozen-surface compatibility is a real constraint, but the dual rows are a misreading hazard.

### 3.2 Clarity — the set's weakest dimension

- **CL-1 (amendment archaeology in normative text).** Every file interleaves live law with strike history. Representative cells: Block §0 `is_before` row (~6KB including ring-distance and liveness-gate archaeology), LoadUnit §0 `is_frag1` paragraph, LRQ §2 `scheduled` cell (three paragraphs explaining a defect the ruling fixed), MB §2 `instr_fault_state` cell (~1.5KB). A first-time implementer must actively filter STRUCK/SUPERSEDED/RULED stamps to extract the operative rule. The StoreSet "§7.1 Current rules" pattern (one code path each, history above) is the right mitigation but is used by only one file.
- **CL-2 (paragraph density).** Block §7 census prose (~5KB single paragraph, B13), LRQ §3.3 selection (~2KB single paragraph), RAW §3.3 #5 merge, MB §3.2 #1/#3. These are precise but exceed reviewable cell size.
- **CL-3 (four-generation churn visible).** VectorLSQ shows `uops[rob_idx]` → `uops[uop_id]` → per-instruction `ls_insts[]` → IQ-entry-as-record (SQ-Q19) in one file's strike tables; LRQ shows `scheduled` semantics rewritten twice (ADR §20, then G-34 companion `pass_in_flight`); RAW discarded an entire P0 staging design (H16) for parallel P1 (Q3(b)). The final states are clean, but the reader pays the history tax inline.
- **CL-4 (opaque terminology).** `eorn`/`IORN` over-reserve counters, `nsLsElem`/`psLsElem`, `sq_snap`/`lq_snap`/`boundary_pos`, `cflow` vs `flow` — all defined, none intuitive; the Block §0 concept table is the glossary but is itself archaeology-dense (B1).

### 3.3 Self-containedness — qualified pass

- Within the set, files consistently cite homes instead of redefining (good). The Block spec's claim that "a reader needs no v1 spec and no XiangShan source" is *almost* true — but:
- **SC-1 (ADR dependency).** Authority for load-bearing mechanisms lives in ADR 0043/0058/0042/0035/§14–§20 texts that are cited by section/ruling id but not restated (e.g. "U-002 jump-over fix (a), RULED 2026-11-18" content is nowhere in the set; the G-35/G-42/G-48/G-49 ruling bodies are external). An implementer without the ADR corpus cannot re-derive *why* for dozens of rules.
- **SC-2 (external block contracts).** The IQ-entry-as-record mechanism is "an interface the LSQ requires of the IQ" (VectorLSQ §0/§2) — a hard dependency on an external block honoring per-uop residence semantics; Commit edges are marked "REQUIRED FOR LSQ V2" (fault-retire arm, interrupt-take arm — MergeBuffer §1.1 `fault_state_free`); DTLBProbeCL is consumed but its addendum is "a separately-flagged, not-yet-authored artifact" (RAR §8 g-P4 note); the RAR release producer is the TB until PL2 exists.
- **SC-3 (test plans deferred).** 0/15 test plans exist (deferred by ruling per Block §7); 2/279 named test files exist on disk (I8 PENDING). The spec is, in its own words, "drafted, not authored" for validation.

### 3.4 Logical coherence — the set's strongest dimension

- Proofs are inline and named: PT01 credit conservation (five mutators, induction); post-ORB liveness proof L1–L5 with the LRQ breaker discharging the one residual ring (U-013); AMO-DRAIN empty-forward-window proof (pre-own-reserve `sq_snap` + SQ-half-allocated-first — LoadUnit §3.9 (a)/(b)); the RAW matched-delay argument pairing `num_w_delay=2` with the 3-stage pipeline and closing the same-cycle case by the G-36 bypass (RAW §4, retracting an earlier "accepted window"); fail-safe-direction proofs for both hash schemes (bit-dropping merges addresses only — LQSupport §3.3); the MB stale-filter lifetime invariant (G-48: id cannot recycle while referenced) replacing ring-distance reasoning; the VLQ retire-ordering assert with its four named exemptions.
- Vacuous/degenerate cases are treated as first-class: zero-participation load/store completions (R2/G-12/G-21) with explicit wedge arguments; placeholder vacuous retire; `vstart==vl` vs `vstart>vl` distinction (C-F05); the "failing ≠ holding" narrowing (F-32).
- Where reasoning is asserted rather than derived, the spec says so: TLBTxnN=16 "accepted ceiling, not a derivation" (Block B7); the ±10% cycle window is report-only; the U-073 training-loss bound carries its own caveat. This honesty raises confidence in the parts that *are* derived.

---

## 4. Functional Correctness Assessment

**Overall: high confidence on paper; no correctness hole found in this read.** The ordering model (R1-amended store retire gate + RAW-registration-on-invisibility + nuke-repair, replacing the load-side visibility park) is coherent: a load that completes ahead of an invisible older store is *guaranteed registered* (registration keys on the same visibility condition the release uses), and the store's retire gate holds the ROB head so program order is enforced on the store side while the nuke provides the repair. The deliberate trade (complete-and-repair vs withhold) is explicitly recorded (§13 R5) with its cost (extra squash traffic under violation-heavy code, mitigated by StoreSet strict mode).

**Correctness-critical mechanisms that deserve the first tests (all currently test-less on disk):**

1. **RAW same-pass bypass (G-36)** — P0 must match the pending `register` payload around the 2-cycle CAM write latency; the window it closes is exactly the same-cycle register+writeback race (RAW §3.3 #1, §4). A subtle combinational path; the former "accepted window" was retracted, i.e. this was once a real hole.
2. **Visibility-keyed registration/release (§13 R5)** — the whole nuke-repair model rests on registration being keyed `is_before(visibility_frontier, sq_snap)` and *not* on the addr-ready frontier (which releases too early for replay-freed limbo stores). The limbo-hold (cleared `sta_done` + M1 conjuncts holding the frontier during replay) is the load-bearing interaction between PSQ replay and RAW (LRQ §3.7, RAW §3.2 #1).
3. **Head grant (VSQ §3.2, U-001 wedge fix)** — a third `canWB` setter that retires a prefix of uops *pre-commit* to dissolve the PSQ-full wedge. Sound under the restart-from-zero + fault-never-grants arguments, but it is the most unusual mechanism in the set (bytes land pre-commit for granted uops) and needs dedicated stress tests.
4. **Early-complete speculation (LoadUnit §3.8)** — per the U-005 ruling, consumer operand reads are ungated, so the blind shift-register fire forms (scalar split-load second-pop rule, vector per-uop last-cflow timing, NACK-in-read-cycle) are *load-bearing correctness*, not timing convenience. Any slip = silent partial-register read. Highest-priority verification surface in this reviewer's judgment.
5. **G-48/G-16 echo holds** — killed entries' slots (LRQ `lrq_idx`, VLQ `lq_idx`, MB `entry_id`) are held until translate/D-Cache echoes land-and-drop; the `lq_free_edge` delivery (with vacuous arm Q-10(a)) is the alias-window closure. Cross-structure invariant chain (LRQ ↔ VLQ ↔ MB) — must be tested jointly.
6. **TLBI without stamps** — structural freshness via per-entry one-outstanding-request serialization + mark-driven re-arm + `req_condemned` for second marks (LRQ §3.6, Grill 9). The 2026-11-26 stamp removal simplified the design but moved all weight onto the serialization argument.
7. **First-fault machinery (MB §3.4)** — incremental `e_first` formation with the finality gate (Grill 3(a)), truncation squash source (U-012, vta=0 case), `vl_new` carried by the truncating uop only (g-V9). Several 2026-11-25/28 rulings here; young code paths.
8. **Page-crossing NC second-page rule (LoadUnit §3.2 #7, R-D Fk1, RULED 2026-11-29)** — one day old at review time: paired tail translation, s1 hold, two-beat non-contiguous form. Newest corner case in the set; treat as provisional until tested.

**Liveness.** Argument structure is complete: every LRQ cause's wake producer is external to the LRQ (§3.8); the two genuine cycles (LRQ-full ring of waiters around an ungenerated head; PSQ-full wedge) are discharged by the squash-breaker (U-013 extended victim class, `breaker_pending` one-firing-per-jam latch) and the head grant respectively; the no-victim residue is argued via independent channel progress; global park (U-031(d)) is a crude-but-total MT admission fix. The IO/device commit gate is non-circular (diversion = retire-ready report; retire never waits on the gate). Watchdog tests are owed (U-107) and not yet written.

**Environmental premises (stated, worth repeating):** D-Cache/DTLB accept and answer in finite time (park and C_TM liveness); the RAR release producer presents every line-leaving event exactly once (no ack — a dropped release is undetectable by the DUT); Commit/ROB honors the REQUIRED edges; the IQ honors per-uop residence.

---

## 5. Hardware-Implementation Friendliness

**HW-friendly aspects:**
- Bounded everything: per-cycle walk bounds stated for every scan (VLQ dequeue ≤ VLQSize with PT14 cost derivation; StoreSet clear walk ≤ slice + 2·LFSTEntries; LRQ banked scans; RAW P1 parallel at P0Slots=4; free-mask drain ≤ free_width/cycle). The "no unbounded iteration, no cursor, no resume state" discipline (StoreSet §3.4 #2) is exactly what an RTL reviewer wants.
- Storage quantified where it matters (MB totals table: 11,261 bits parity / 4,157 minimal; fault-record table 25×VLQSize; write-staging depth derived to LoadPorts entries).
- CAM key pragmatism: 16-bit RAR hash and 24-bit folded RAW key with documented fail-safe false-positive-only semantics, instead of full-width PA CAMs; storeList given an explicit RTL form (direct-indexed RAM + age-tag check, not a 128-compare CAM — StoreSet §2).
- Mark-and-drain squash (G-42): 1-cycle parallel mark, async physical frees at each child's own pace — removes all squash-path handshakes.
- XS-parity pipeline staging (s0–s3, registered translate, `num_w_delay` modeling, +3 RAW detect) and explicit CL-vs-HW divergences recorded (single-pass oldest scan vs XS age matrix; VLQSize-bounded dequeue vs CommitWidth=8).
- Vector datapath: direct partial writes eliminated the MB gather array (~3·VLEN → ~2·VLEN+MaxFlowNum+VLENB per slot); the s0a coalesce split was taken specifically to avoid O(N²) single-cycle scatter compute (StoreUnit W4-F16a).

**HW-hostile constructs (in rough severity order):**
- **HW-1. Six combinational frontier prefix folds per cycle** (PSQ §3.8, parent §3.4): each is a prefix reduction over up to 128 VSQ entries with per-entry ready masks (sta_done ∧ PSQ-resident ∧ check-complete conjuncts), settled escapes, barrier clauses, and cancel-mark skip terms. This is the deepest combinational logic in the design and its timing budget is explicitly *owed* ("separate owed derivation"; PT14 discharged only PSQ search + VLQ scan). At scaled tiers (VSQ 256+ at VLEN=512) this compounds.
- **HW-2. Combinational dispatch admission** (Parent §3.1 #2): program-order running-avail evaluation across the dispatch bundle with credit subtraction, own-head-empty wait-behind, NSQ head priority (post-take form, G-28), and the global park conjunct — all feeding a same-cycle NACK. Long critical path at the dispatch front.
- **HW-3. NSQ instruction storage** (Parent §3.6, P3): NSQSize=VSQSize=128 parked stores each holding a full instruction reference for replay — effectively a second store-instruction buffer. Significant area, and the replay path re-issues through W33 into the normal admission machinery.
- **HW-4. Park occupies a pipeline instance** (LoadUnit §3.5): a parked pass holds its LoadUnit instance's s3 register (stalling s0/s1 behind it) for an environment-bounded but unbounded-in-cycles duration; multiple concurrent parks = multiple dead instances. The spec rejects park-to-replay conversion for cacheable passes under the finite-accept premise.
- **HW-5. Per-entry per-cycle status mesh** (LRQ §1.2/§3.2): 120 entries × (6 frontier compares + sq_empty + mdp_wakeup bundle match + liveness-gate bit-reads into VSQ state + head/ready gates). The "every wake may be spurious" design principle keeps it simple (no wakeup-cancel scoreboard — a real simplification vs XS), but the aggregate comparator fabric is wide.
- **HW-6. PSQ forwarding CAM**: 64 entries × (line PA tag + 64-bit byte bitmap + youngest-match via VSQ-id age matrix + 3-class outcome) in one s2→s3 pass; the age matrix itself (VSQ-owned, 128×128-class) feeds forwarding and frontier arithmetic.
- **HW-7. VRF write pressure from MB**: first-arrival whole-register (VLEN-bit) initialization writes plus per-beat masked partial writes through one combined ≤LoadPorts grant/cycle port; fault re-initialization can re-write bands repeatedly as `fault_elem` lowers. Needs a VRF write port sized for VLEN-wide masked writes.
- **HW-8. Iterative chain walks in combinational paths**: STD accept iterates the PSQ link chain from `link_head` (StoreUnit C-C12(2)); SC verdict poll walks to the first-byte entry each cycle. Bounded (scalar ≤2 slots) but serial.
- **HW-9. AMO RMW in the arrival cycle** (StoreUnit S5): `amo_old_value` → compute → resolution `write_data` in the same pass, i.e. an RMW ALU with a PSQ-buffer read port in StoreUnit.
- **HW-10. Breaker + head-grant detection scans** (LRQ §3.9, VSQ head grant): rare-path but nontrivial control (full-queue detection, victim scans, pending latches, RR rotation).

---

## 6. Improvement Suggestions

### 6.1 Performance (prioritized)

1. **Drain bandwidth (high value, parameterized cost).** K = DcacheWritePorts = 1 makes a maximal vector uop take up to 16 drain cycles and serializes all store visibility behind one beat/cycle (Block B10 accepted cost). Recommend making `DcacheWritePorts ≥ 2` a first-class scaled configuration and re-deriving the dependent census (PSQ drain cursor, `lifetime_beat_count`, frontier fold widths). This is the single largest vector-store throughput lever in the model.
2. **Vector issue budget.** VLoadPorts=1 + VStoreAddrPorts=1 + shared accept budget 1 + FlowIssueRate=1 compose to very low vector throughput by construction (B11, U-014 costing record). If vector performance is in scope, raise the accept/issue budget before optimizing anything downstream; the spec's own pacing rulings (g-1/g-P6) are written against the 1/cycle pacer and would need their witness rows updated.
3. **Park timeout → replay conversion (revisit).** The spec rejects converting cacheable parks to LRQ replays, relying on the finite-accept premise. A bounded park timer that converts to a `C_DM`-style replay after N cycles would cap worst-case instance loss (HW-4) at negligible steady-state cost, and would make the park's liveness premise locally enforceable rather than environmental.
4. **Forwarding merge.** No multi-store merge (C_SMF replay on partial coverage) is XS parity, but a 2-youngest merge for the common adjacent-store pattern would cut C_SMF replays; cost is forward-CAM complexity — recommend measuring C_SMF rates first (counters exist) before adopting.
5. **StoreSet tuning hooks.** Strict mode + clear/strict-reset periods + 2-slot LFST are well chosen; vector LFST defaults off (CSR-gated). Recommend an A/B campaign once tests exist (the acceptance baseline machinery — byte-exact ON/OFF comparison — is already specified at StoreSet §3.6).
6. **LRQ cross-bank fairness.** Banked selection accepts cross-bank age inversion (younger entry in bank B departs before older in bank A — LRQ §3.3 "accepted consequence"). Fine for parity; if tail-latency matters, add a 2-bank oldest-compare promotion (cheap: only the two bank winners need comparing).

### 6.2 Hardware cost (prioritized)

1. **Register the frontier folds (HW-1).** The consumer discipline already tolerates one-cycle staleness everywhere it matters (LRQ wakes are poll-based with next-pass selection visibility; spurious wakes are benign). Computing the six frontiers from *registered* PSQ state and publishing them one cycle late would collapse the fold depth into a pipeline stage at near-zero semantic cost — the spec's own wake model makes this safe. The admission path (HW-2) can likewise use the already-loose `bc_free_sq_entries` style conservative publication with a registered credit snapshot. This is the highest-leverage HW change available.
2. **Compact NSQ replay descriptors (HW-3).** Replace full instruction references with a compact replay descriptor (PC + decoded shape + register pointers + `nsLsElem`), or route store replay through the IQ replay mechanism that the AMO path already uses (NSQ-as-IQ-replay-queue is the stated reading of W33). Either halves the storage without changing the admission/replay contract.
3. **Age-compare fabric.** The set already prefers sign-of-subtraction on extended ids for frontiers; extend the same discipline to the PSQ forwarding youngest-match (per-entry age comparator tree or column-encoded age bitmap) instead of a materialized age matrix, and state the matrix as one *implementation*, not the contract (VSQ owns/exports it today — M6).
4. **Liveness-gate bit reads (HW-5).** Reading the target VSQ entry's `allocated`/`marked` bits per compare per cycle is a VSQ port fan-out. Consider latching a per-entry "block_ref live" shadow updated on the target's free/mark edge (the gate's semantics — stale target resolves the wait — are preserved as long as the shadow is set-only-conservative). Trade: one more piece of serialized state; the spec deliberately avoids such caches, so this is a suggestion to evaluate, not adopt.
5. **MB initialization bandwidth (HW-7).** The whole-register first-arrival fill is simple and correct; if VLEN-wide masked write bandwidth becomes tight, the alternative is deferring the fill to a per-element init-bitmap consulted by the VRF read path — but that moves complexity into rename/read. Keep the current form at VLEN=128/256; revisit at 512.
6. **Keep the good artifacts:** the bounded-walk statements, storage tables, and RTL-form notes (storeList direct-indexed RAM) should be promoted into a dedicated "HW realization notes" appendix per file — they currently sit inside §2/§5 prose.

### 6.3 Spec-process suggestions (to protect the investment)

1. **Clean-room normative extract.** Generalize StoreSet §7.1's "current rules" pattern: per file, a short section (or companion file) stating only the operative rules with zero archaeology. The body keeps the history; implementers read the extract. This is the cheapest large clarity win available.
2. **Vendor the load-bearing ADR rulings.** For the ~10 rulings that carry correctness weight (G-35/G-42/G-48, §13 R5, §12 R1, §14 G-1/G-4/G-6, ADR 0058 Q1, G-18 liveness gate), restate the ruling body inline at the definition home so the set is auditable without the ADR corpus.
3. **Close the validation gap (highest program priority).** I8's red-tests-first discipline is the set's own invariant; 2/279 files exist. Suggested first wave (from §4's critical list): visibility nuke-repair end-to-end, same-pass bypass, head grant wedge, early-fire forms incl. split/vector, G-48 hold chains, vacuous completions (load+store), TLBI mark/serialization, page-crossing NC.
4. **Author DTLBProbeCL addendum** (currently referenced-but-unauthored; RAR §8 records the debt) and pin the Commit-side REQUIRED edges in a contract test.
5. **Extend the gate suite to a full alias/canonical-spelling table** (the Gate-2 census tooling exists and is GREEN — generalize it to the naming sprawl in C-2).
6. **Freeze window.** Rulings dated 2026-11-25…30 (Grill 12/13/14, R-D Fk1, U-032, U-136, H-4) show the design still settling in its final week before this review. Recommend a ruling freeze + one consolidation sweep before implementation starts, so implementers target a stable snapshot.

---

## 7. Per-File Summary Table

| File | Lines | Role | Reviewer's note |
|---|---|---|---|
| Block_Spec | 1018 | Concepts, params, ports, invariants I1–I20, flows | The constitution; densest archaeology (B1–B25). Census prose needs splitting. |
| LSQParentCL | 403 | Instantiation, W-rows (60), admission, publication, NSQ home, violation arbiter | W-row census is a strength; admission path is HW-2; NSQ storage is HW-3. |
| PhysicalStoreQueue | 521 | Cflow entries, credits (PT01), forwarding, drain, frontiers (operative home), TLBI retry | Credit machinery intricate but proven (Q1–Q8); frontier fold home of HW-1. |
| VirtualStoreQueue | 396 | Per-uop store ledger, retire gate, head grant, cancel, ring-distance no-alias | Head grant (V1/V2) is the most subtle liveness mechanism; retire gate is the ordering keystone. |
| StoreUnit | 374 | STA/STD pipelines, coalesce, AMO/SC/LR, TLBI pipe-half | AMO arrival-cycle compute (S5), cross-line latch 2-cycle hold (S4); s0a split is HW-motivated. |
| LoadUnit | 363 | s0–s3 + vector coalesce, decision table, park, early-complete, LR/AMO, TLBI annulment | Largest correctness surface (LU3 early-fire forms); park instance occupation (LU2). |
| LoadQueueReplay | 338 | Per-cflow residency, 10 causes, banked selection, breaker, stale class | Wake model elegant ("spurious wakes benign"); breaker is sound but heavy control (LRQ4). |
| MergeBuffer | 318 | Vector completion, direct partial writes, first-fault, vacuous completion | Storage quantified (H-4); fault-record/finality-gate machinery subtle (MB3); 2 tests unconstructable. |
| VectorLSQ | 284 | Dispatch agent; flowNum home; alignment invariant; free-edge resolution | Hollowed to a minimal agent by SQ-Q19; IQ-entry dependency is the contract risk (VLSQ2). |
| StoreSetCL | 277 | MDP predictor, strict mode, clear edges, replay re-mark | V2-F1..F4 fixes grounded in measured v1 inertness; §7.1 current-rules pattern exemplary. |
| LoadQueueRAW | 251 | Registration-based store→load violation, P0–P3 pipe, nuke | Visibility-key unification + same-pass bypass are the crown jewels; folded key pragmatics good. |
| VirtualLoadQueue | 228 | Load order ledger, completion-driven dequeue, G-48 hold | Clean; retire-assert exemption list (4) is a complexity smell (VLQ2). |
| LoadQueueRAR | 220 | Load-load ordering, release marking, flushAfter | H18 age-key fix was a real bug; association-carried-nowhere is principled; release producer contract is a modeling gap until PL2. |
| LQSupport | 196 | FreeList, hash CAMs, mask CAM, shared squash-mark rule | Clean factoring; C20 self-strike shows boundary honesty; FL-2 per-drained-slot propagated well. |
| TestbenchInjection | 239 | Injectors, responders, samplers, two test configurations | Constructability census is best-in-class; 4 declared unconstructable scenarios; integration rows deferred to U-047. |

---

## 8. Bottom Line

The LSQv2 spec set is one of the most rigorously argued microarchitecture documents this reviewer has read: its invariants are named, its proofs are inline, its corner cases are enumerated, and its own defects (H16 staging, H18 age key, G-36 window, VEC-1 straddle, H1/B-2 segment overflow, F-39 NC preset, the v1-inert predictor) are documented as found-and-fixed rather than hidden. The architecture is functionally correct on paper and the XS-parity grounding keeps it honest. The two things that should worry a project lead are not logic but *ergonomics and proof*: (1) the archaeology layer makes the operative law hard to extract and will slow every new implementer, and (2) essentially none of the 279 named tests exist yet, so the machine has not yet confirmed any of the arguments above. Fix those two — a clean-room extract plus an aggressive first wave of red tests on the eight mechanisms listed in §4 — and this design is ready to implement. The HW-cost items (frontier-fold registration, NSQ compaction, drain bandwidth) are parameter-level or pipeline-level changes that the spec's own disciplines (spurious-wake tolerance, mark-and-drain, bounded walks) already make safe to take.

*— end of report —*

# U3 — Independent Review: VLQ / LQSupport / MergeBuffer (LSQv2 spec set)

- Reviewer unit: U3 (independent; load-side structures)
- Baseline: git commit 004886cdf8
- Date: 2026-10-15
- Authority: ADR 0043 (`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`, read in full) > plan-set Rev S3 (2026-10-03, read in full) > CONTEXT.md term records (from :589).
- Scope files (read in full): `LSQv2_VirtualLoadQueue_SubBlock_Spec.md`, `LSQv2_LQSupport_SubBlock_Spec.md`, `LSQv2_MergeBuffer_SubBlock_Spec.md`.
- Method: ADR read fully first (chunked), then plan-set S3, then the three scope files; every ruling whose `Homes:` names one of the three files located and quote-checked; token sweeps (Grep, content mode, all 15 `LSQv2_*` specs) for the superseded-model list. No reviews/ content, no status.md/session_log.md, no WebSearch. Analysis-only: no spec file modified.

---

## 1. Findings

### U3-1
- **Severity:** B
- **Category:** coherence
- **Location:** `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:119-120` (§3.5 item 2, the retire-ordering hard raise), interacting with `:94` (§3.3, the G-48 hold), `:152` (§4.2 latency table), `:138` (§4.1 step 2). ADR: §20 G-48 (hold) + §3.5's own invariant.
- **Finding:** §3.5 item 2 makes the retire watermark a **hard raise**: "every position in `(old watermark, retire_pos]` must be dequeued **by the end of this cycle** — equivalently `retire_pos < deq_ptr_after_this_pass`", justified by "retirement is in-order and requires completion, and the scan frees the maximal contiguous completed prefix, so any retiring position is necessarily already past the dequeue frontier". But §4.2 (G-48 application) explicitly strikes the hold-is-a-no-op claim for fault completions: "a FAULT completion marks at the minimum-fault arrival with the bitmap NOT full and sibling echoes still in flight … so the hold BINDS there and this entry frees only once those echoes have landed and been matched-or-dropped (§3.3)". A faulting vector uop **completes and marks** (F-32, §3.2 #1: "'Failing' is NOT a hold"), can therefore retire (trap at the head), while its own non-faulting sibling cflows' echoes are still in flight — MB §3.4 #5 drops those late arrivals, and §15 R2/R3 wait only on **older sibling uops**, not the faulting uop's own cflows. At that retire, `deq_ptr` has not passed the faulting uop's position (the G-48 hold binds) ⇒ the §3.5 assert hard-raises on a **legal path**. §3.5's G-48 adjudication covers only the cancel-MARKED hole ("in-order retire cannot pass it either") — for that class the claim is true (a canceled instruction never retires); for the fault-completed class it is false, and the spec never reconciles them. `test_retire_watermark.py` (§6) has no fault-with-outstanding-echo case.
- **Expected:** ADR §20 G-48: "the VLQ entry, and with it `lq_idx`, is not freed and therefore not recyclable until every D-Cache response issued under that uop's cflows has landed and been matched-or-dropped … normal completion is unaffected … it binds only the kill/fault/discard paths".
- **Fix direction:** scope the §3.5 assert to non-held positions (state the fault-completed hold as an accepted retire-vs-dequeue reorder, or gate the assert on `lq_free_edge` having fired for the range), and add the fault+echo case to `test_retire_watermark.py`.

### U3-2
- **Severity:** M
- **Category:** self-containment (also faithfulness to §20 G-35's record half)
- **Location:** `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:65` (§2 `dst_initialised` row), `:81` (§3.1 #2 clear), `:206` (§8 `[dst-init-edge]`); contra `LSQv2_MergeBuffer_SubBlock_Spec.md:84` (§3.1 #2). ADR: §20 G-35 ("the VLQ records whether the destination has been initialised").
- **Finding:** G-35's ledger flag is specified **but unwired in both directions**. VLQ §2: "set by **the MergeBuffer's first-arrival initialisation** (MergeBuffer §3, ADR §20 G-35 …) … **The set edge's port/W-row is the MB family's pass to carry — no VLQ port carries it today; recorded as a cross-file residual, §8**", and §8 claims "The MB family's pass names the edge (its §1.2/§3)". But MergeBuffer §3.1 #2 says only: "**The VLQ records whether the destination has been initialised** (the flag's home is VLQ §2 — **not this block's**; recorded here because the initialising write is this block's)" — it names the *fact*, disclaims the *edge*, and declares no port, payload member or W-row that sets the flag. Grep across `block_spec_cl/`: `dst_initialised` occurs only in the VLQ file. Net: a per-occupancy field whose only declared mutator is the admission-edge **clear** (VLQ §3.1 #2); the set has no producer anywhere in the 15-file set, and the two files point at each other for its ownership.
- **Expected:** ADR §20 G-35: "…and the **VLQ records whether the destination has been initialised**" — a ruled fact needs a declared set edge (port + W-row) per the set's own per-ruling delivery rule (§20 closing note) and G-23's mutation discipline.
- **Fix direction:** rule and declare the set edge (e.g. the MB's first-arrival initialisation writes `dst_initialised` via a named W-row, or the flag is re-homed to the MB slot with the VLQ citing it); align VLQ §8's "the MB names the edge" claim with MB's actual text.

### U3-3
- **Severity:** m
- **Category:** clarity
- **Location:** `LSQv2_MergeBuffer_SubBlock_Spec.md:140` (§5, "sext source"). ADR: §20 record split; §14 G-12.
- **Finding:** "**`sext` source:** the extension rule arrives on the `VecLSQUop` (`sext: bool`; Block §3.5(a) alongside `fof`)" — while §1.1/§2 latch `sext` from the **`alloc_slot` payload** and the §20 record split (uops[] → `ls_insts[]`, per-uop state to the IQ entry) plus §14 G-12 ("`VecLSQUop` stays shape-only") make "arrives on the VecLSQUop" a stale/ambiguous carrier attribution: `sext` is per-instruction encoding state (record-split class), and neither `VecLSQUop`'s own payload list nor a transport from it to this block is declared here.
- **Expected:** §20 record split: cross-uop config lives on `ls_insts[rob_idx]`; per-uop dispatch→issue state rides the IQ entry; the slot latches what `alloc_slot` carries.
- **Fix direction:** re-point §5 to the actual carrier (the `alloc_slot` payload member, sourced from the dispatch echo / `ls_insts[]`).

### U3-4
- **Severity:** m
- **Category:** clarity (self-contradictory register presentation)
- **Location:** `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:210` (§8 closing paragraph) vs `:206` (§8 `[dst-init-edge]`). ADR: §20 closing note (register honesty).
- **Finding:** "No open item remains in this file — **both register entries above are closed** … (The `[dst-init-edge]` entry is a cross-file residual recorded here — **owed by the MB family in its own pass**, not open on this file's side …)". The parenthetical concedes the residual is owed and — per U3-2 — not yet landed anywhere; presenting it inside a "no open item remains / both closed" claim is exactly the "§8 register says closed while the body says owed" presentation the ADR's closing note rules against. A reader of §8's first sentence takes the set edge as delivered.
- **Expected:** ADR §20 closing note: registers must present a ruled-but-unlanded item as outstanding for its owning family, not as closed.
- **Fix direction:** restate `[dst-init-edge]` as OPEN-pending-MB-family (or close it only once U3-2's edge is declared).

### U3-5
- **Severity:** m
- **Category:** duplication
- **Location:** `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:34` (§1.1 `mark_committed` row), `:88` (§3.2 #2), `:127` (§3.5), `:197` (§7) — the §15 R2 zero-participation rule restated near-verbatim four times; and `:21` (§0 bullet), `:36` (§1.1 `cancel_after` row), `:106`/`:110` (§3.4), `:200` (§7) — the G-38 range derivation restated in full four to five times. ADR: §15 R2; §20 G-38.
- **Finding:** Each restatement is individually consistent (the spec even argues the triple agreement at §3.5), but the participation formula, the vacuous-completion trigger, the `lq_snap`-as-`boundary_pos` payload, and the no-`uop_idx`/no-pair enumeration are each copied wholesale, so a future ruling must be re-applied at 4–5 sites per file (the exact "left nine restatements stale" failure mode §20 G-13 records for this set).
- **Expected:** ADR §20 G-13's own lesson: restatement sites are a liability; one normative statement + cross-references.
- **Fix direction:** keep one normative home per mechanism per file (§3.2 #2 for R2; §3.4 for G-38) and reduce the others to one-line cross-refs.

---

## 2. COVERAGE TABLE — every ADR 0043 ruling whose `Homes:` names VLQ / LQSupport / MergeBuffer

Status: VERIFIED = the cited section was located and the mechanism quote-checked against the ADR text (including amendments/supersession markers). NOT-FOUND = the named home section carries no content for the ruling.

### VirtualLoadQueue (VLQ)

| Ruling | VLQ home (ADR) | Status |
|---|---|---|
| §6a (per-uop ledger; LRQ as cflow structure; range reservation retired) | §0 shape authority | VERIFIED (§0/§1.1/§3.1/§5/§7; superseded range text struck throughout) |
| §12 R2 (PSQ owns `free_credits`; parent reads children combinationally) | VLQ §1.1/§1.2 | VERIFIED (§1.1 admission reads registered `free_count_reg`; §1.2 `free_count`/`recovering` combinational reads — pattern present, no contradiction) |
| §13 R5 (visibility hold subsumes addr-ready) | VLQ §7 | VERIFIED (§7 migration 2 + §3.5: `is_not_before(visibility_frontier, sq_snap)`, addr-ready SUPERSEDED) |
| §15 R2 (zero-participation vacuous completion) | VLQ §3.2/§3.5/§7 | VERIFIED (all three sites; store half explicitly disclaimed at §1.1 — matches §20 G-12/G-21) |
| §17 g-V10 (re-write mismatch HARD ERROR) | VLQ §1.1 | VERIFIED (§1.1's mark discipline: replay-needed load not marked, re-marks after successful re-execution; live G-43 split correctly homed in MB) |
| §18 `accept_vec_uop` naming convention | VLQ §1.1 | VERIFIED (port `enq_alloc` consistent with the W1 route name; no rename) |
| §20 M6 (+ consolidated id-less bullets) | VirtualLoadQueue §7 | NOT-FOUND (§7 carries no M6 content; the `nsLsElem`-non-consumption note sits at §0. The ADR's consolidated homes are declared catch-alls — noted, not raised as a finding) |
| §20 record split (`uops[]`→`ls_insts[]`, `VecUopEntries` deleted) | VirtualLoadQueue §1/§2 | VERIFIED (§0/§7 cite `ls_insts[]` and the deletion; VLQ holds no per-uop uops[] table) |
| §20 `entries[i].fault` — NOT a dependent | recorded | VERIFIED (VLQ correctly consumes no fault leg) |
| §20 G-4 (load-side squash key) | VirtualLoadQueue §1/§3 | VERIFIED (G-4's pair withdrawn for the squash key per §20 G-38; strikes present at §1.1/§3.4/§7; G-4's surviving LRQ-kill half correctly disclaimed) |
| §20 G-12/G-21 (zero-participation store) | VirtualLoadQueue §1 | VERIFIED (§1.1: "no store-side obligation and no store-side test is owed by this structure") |
| §20 G-13 (participation formula sites) | VLQ :86/:123 (§3.2 #2/§3.5) | VERIFIED (both restatements carry the `uop_idx`-range term) |
| §20 G-14 (`free_width` = drain rate) | VirtualLoadQueue §0 | VERIFIED (§3.3's freed-slot-next-cycle rule cites LQSupport §1.1/§3 "per drained slot … ≤ free_width per cycle, ADR §20 G-14") |
| §20 G-17 (`LsInstEntries`, `ls_insts_free` admission) | VirtualLoadQueue §7 | VERIFIED (content present — §3.1 #1 carries the `ls_insts_free` term citing Block §0 I1/§2.2; the named home §7 itself carries nothing — off-by-one home cite, noted) |
| §20 G-33 (`LQIdW = IdxW(VLQSize)+2` load age key; wrap wording) | VLQ §2/§4 | VERIFIED (§1 preamble, §2 pointer rows, §3.1 #2 wrap, §7 bullet; Block §2 cited as the one width home) |
| §20 G-38 (squash boundary is a ROB slot; pair expansion retired) | VLQ §1.1/§3.4 | VERIFIED (range payload `(tid, boundary_rob_idx, boundary_pos=lq_snap, include)`; no `uop_idx`/pair; §6 test updated) |
| §20 G-42 (mark-and-drain squash) | VLQ §3.4 | VERIFIED (one-cycle mark, no rollback, forward-only, async free; §4.3/§6 aligned) |
| §20 G-48 (VLQ entry held until echoes land; `lq_free_edge` delivery) | VLQ §3.2/§3.4 | DEFECT (U3-1 — the §3.5 retire-assert is not reconciled with the fault-completion hold; the §3.2/§3.4 mechanism itself is correctly applied, and `lq_free_edge` resolves at LRQ :162) |
| §20 G-35 (destination-initialised flag on the ledger) | VLQ §2 | DEFECT (U3-2 — flag present, clear ruled, but the set edge is declared nowhere and MB disclaims ownership) |

### LQSupport

| Ruling | LQSupport home (ADR) | Status |
|---|---|---|
| §12 R2 (credit counter is the PSQ's; parent reads it) | §0/§1.1a/§5 | VERIFIED (§1.1a boundary verbatim; no parent credit FF anywhere) |
| §12 R3 (LRQ allocates at generation; atomic combined `do_allocate(k)`) | §1.1/§3.5 | VERIFIED (§3.5: generation edge, `free_count ≥ k`, "not per pipeline pass at s2/s3") |
| §13 liveness invariant (ORB promote-oldest; PSQ free lists) | §0 | VERIFIED (§0 carries §2/§5 free-list consumption; policy correctly disclaimed to PSQ §3.6) |
| §14 G-9 (ORB data-only credit: no new decrement) | §1.1/§5 | VERIFIED (no credit arithmetic in the lib; §1.1a/§5 boundary) |
| §14 G-10 (cancel-return carrier) | §5 | VERIFIED (§5 cites §15 R1; no `credit_return` field; boundary intact) |
| §15 R1 (PSQ computes `credit_return`) | §5 | VERIFIED (§5: "the PSQ computes `credit_return` from its own `nsLsElem`/`psLsElem` records (ADR §15 R1 …)") |
| §16 g-1/g-P6 (pacing pair; LRQ `alloc_width = MaxFlowNum`) | §1.1/§3.5 | VERIFIED (§1.1 pacing-pair bullet in full; §3.5; §8 tombstones for [g-P6]/[g-1]) |
| §20 M2 (`reserve_credits` keyed by `vsq_id`) | §5/§1 | VERIFIED (boundary-only file; no contradicting keying restated) |
| §20 M6 (`write_addr` per-cflow; PSQ alloc_width over-wide bound) | §1.1/§3.5/§6 | VERIFIED (§1.1: declared width retained, justification STRUCK per M6; §3.5; §6 `test_psq_orb_freelist.py` rescoped per C20) |
| §20 ORBSize (= PSQSize/4; performance note struck) | §1 | VERIFIED (§1.1a states the primitive boundary; no `ORBSize ≥ MaxFlowNum` claim anywhere) |
| §20 G-1 (three-branch cancel return) | §5/§1 | VERIFIED (boundary statement survives; the arithmetic correctly homed at PSQ) |
| §20 G-14 (`state_free_mask`; accept full width; drain ≤ free_width; `LRQSize % free_width = 0`) | §2/§1.1/§3/§6 | VERIFIED (§2 field row; §1.1 `free` row re-typed; §3.5 drain step; §6 `test_free_burst_drain.py` with G-16 scoping; XS `require` quoted) |
| §20 G-37 (RAR allocation vs query width — §5 unchanged) | §5 | VERIFIED (§5's I5 one-query/cycle invariant intact and cited as the constraint G-37 preserves) |
| §20 G-22 / G-27 / G-29 / G-34 / G-42 / G-47 — NOT dependents | recorded | VERIFIED (each disclaimer accurate: only `redirect_clean` boundary mentions, size references, and port-name mentions) |

### MergeBuffer

| Ruling | MergeBuffer home (ADR) | Status |
|---|---|---|
| §6a (MergeBuffer unchanged in shape + exec-context) | §0/§2/§3 | VERIFIED (per-uop slot + per-element bitmap retained; shape unchanged as amended by G-35) |
| §14 G-2 (VLENB-wide beat + per-byte bank key set) | §1.1/§2 | VERIFIED (§0/§1.1 beat width + key set; §6 `test_reverse_bank_map.py`) |
| §14 G-11 (load record frees at `execute_vec_load` accept) | §0 | VERIFIED (§0's §15 R5 scope note, re-pointed to `ls_insts[]` per §20) |
| §14 G-12 (ordering marks ride the Q-5′ pending table) | §1.1 | VERIFIED (no marks on the slot; shape-only payload consistent) |
| §14 R3-AMENDMENT (`generation_alloc` returns `lrq_idx`) | §1.1 | VERIFIED (`entry_id` = the VLQ entry rides `alloc_slot`; slot identity pair (`mb_index`, `entry_id`)) |
| §15 R2 (vacuous completion; mechanism home) | §2/§3.2/§3.5/§6 | VERIFIED (§3.2 #1 trigger at the `alloc_slot`/`vec_exec_context` edge; §6 `test_zero_participation.py`; §7 table) |
| §15 R5 (G-11 scoped to the VectorLSQ record only) | §0 | VERIFIED (§0 cross-ref; "Neither is this block's slot") |
| §16 g-L15 (`mb_index` + vector `lq_idx` transport) | §1.1 | VERIFIED (`mb_index` returned combinationally; `entry_id` on the payload) |
| §16 g-V6 (below-vstart re-issue; as amended by §20 G-49) | §3.5 | VERIFIED (no-access half stands; no-value-write half struck with G-49's `old_vd` carrier; §3.5 #1–#3) |
| §17 g-V7 (min-faulted-element rule over the key set) | §1.1/§3.1/§3.4/§6 | VERIFIED (§3.4 #1 (i)–(iii) derivation; §5 whole-chunk instance; §0 alignment invariant as the soundness basis) |
| §17 g-V8 (`seqnum` dispatch pass-through) | §1.1/§3.1/§3.4/§6 | VERIFIED (§1.1/§2 latch + re-emit; inert; upstream leg recorded LANDED at §8 item 6) |
| §17 g-V9 (only the truncating uop fires `vl_new`) | §3.4/§6 | VERIFIED (§3.4 #6a — uop-identity carrier, both orderings; §6 `test_multi_uop_vl_new.py`) |
| §17 g-V10 (HARD ERROR, as split by §20 G-43) | §3.1/§3.4/§6 | VERIFIED (§3.1 #3 (i)/(ii)/(iii); §3.4 #8 tombstone; §6 three-half test; "live signal" claim struck) |
| §18 `accept_vec_uop` convention | §1.0/§1.1 | VERIFIED (names consistent; no rename) |
| §20 M4 (shape rides the vector execute ports) | §5/§1 | VERIFIED (§1.1 `alloc_slot` latches the shape; §5 receipt) — minor carrier-naming issue U3-3 |
| §20 record split | §1/§2 | VERIFIED (§0 R5 bullet cites `ls_insts[]`; per-slot shape retention sanctioned) |
| §20 F-10a (`has_exec_context` one field; `has_mask` deleted; all-ones encoding) | §1/§2 | VERIFIED (§2 `mask`/`has_exec_context` rows; §1.1 contract; §6 `test_unmasked_uop.py`; §8 item 9) |
| §20 F-10b (completion-fire loser re-arbitrates from its slot) | §1/§2 | VERIFIED (§2 `complete_pending`; §3.2 #3/#6; no queue; §6 `test_completion_arbitration.py`; §8 item 10) |
| §20 G-5 (LSQ→IQ interface declared; W1/W2 carry the identity pair) | §1/§4 | VERIFIED (`mb_index` produced at `alloc_slot`; `vec_exec_context` correctly parent-fired W2a — M17) |
| §20 G-7/G-8 (ReadOperand/WriteBack owners — MB as dependent) | §1/§2 | VERIFIED (sole fire site statement at §1.2; `create_vec_load` data-content question flagged to Block §3.5(b), honestly recorded) |
| §20 G-12/G-21 (zero-participation store) | §6/§7 | VERIFIED (§7's explicit no-expression note: store vacuous completion is StoreUnit's; no store-side test added here) |
| §20 G-13 (participation restatements gain the uop-range term) | :20/:47/:77/:90/:156/:190 | VERIFIED (every restated formula carries `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`) |
| §20 G-23 (clear-at-admission doctrine) | §2 (slot fields) | VERIFIED (every per-occupancy row: "cleared at `alloc_slot` (ADR §20 G-23 …)"; `dst_initialised`-equivalent discipline respected) |
| §20 G-33 (load age key; MB §3 wrong ring-distance claim struck) | §3 | VERIFIED (§3.1 #1's ring-distance reading struck and replaced by the G-48 lifetime invariant; widths correctly left to Block §2) |
| §20 G-35 (per-cflow partial writeback; first-arrival initialisation; gather retired) | §1.2/§2/§3 | VERIFIED (§2 `data_bytes` STRUCK; §3.1 #2 partial write + first-arrival init incl. agnostic-ones; §3.2 #2 assembly struck; §7 table; storage ~3·VLEN → ~VLEN + MaxFlowNum) |
| §20 G-38 (squash = instruction-range membership) | §0/§3.3/§6 | VERIFIED (§1.1 squash payload `(tid, boundary_rob_idx, include_inst)`; pair struck everywhere incl. §7; `uop_idx` retained as slot state only) |
| §20 G-40 — NOT a dependent | recorded | VERIFIED (§8's own test obligations correctly distinguished from the TB flag) |
| §20 G-41 — NOT a dependent | recorded | VERIFIED (beat rows carry no `cflow_hint`; LoadUnit owns it) |
| §20 G-43 (re-write mismatch split: structural / test-layer / NC) | §3.1 #3 / §8 item 11 | VERIFIED (full split applied; SCOPE QUALIFIER struck; TB obligations recorded as existing) |
| §20 G-45 (early/compensation per-uop) | §1.2/§3.3 | VERIFIED (MB fire is THE settlement; §8 item 12 discharged; kill-half aligned) |
| §20 G-47 — NOT a dependent | recorded | VERIFIED (only §8 register markers, the census's own subject) |
| §20 G-48 (filter soundness = lifetime invariant) | §3.1 | VERIFIED (§2 `entry_id` row + §3.1 #1: hold-not-window; ring-distance strike present) |
| §20 G-49 (below-vstart preservation unifies under `old_vd` init) | §3.2 #1 / §3.5 | VERIFIED (vacuous completion as the all-below carrier; no-value-write half struck; committed-partial-result premise stated; tests updated) |
| §20 G-15/G-15a (`squashed` = case (ii) only) | §1/§3.4/§3.5 + port row | VERIFIED (§1.0/§1.2: `squashed` set only on the below-`vstart` case; redirect-squash = `WriteBack.isSquashed`; fault = `fault_info`, disjoint) |
| §20 G-39 — NOT a dependent | recorded | VERIFIED (field-provenance note only) |

**Superseded-model token sweeps (Grep, content mode, all 15 `LSQv2_*` specs):** `paddr2`, `UnalignQueue`, `st_data_ready_vec`, `sq_idxs`, `VecUopEntries`, `rar_reg`, `line_idx`, `promoted(`, `vec_inactive`, marker bundle, `within-bundle`, `sc_released`/`non_spec_release`, whole-chunk splice, `uops[]`, `has_mask`, `flow_fault`, `elem_idx_inside_vd`, `range_echo`, `old_vd_write`, `has_old_vd`, `is_frag1`, `mark_range_committed` — **zero live occurrences in the three scope files**; every hit inside them is a strike/tombstone/supersession note that names its retiring ruling (spot-read and confirmed). `free_width` appears only as a drain rate (G-14 applied); `seqnum` only as the inert pass-through (g-V8).

---

## 3. Totals

| Severity | Count |
|---|---|
| B (blocker) | 1 (U3-1) |
| M (major) | 1 (U3-2) |
| m (minor) | 3 (U3-3, U3-4, U3-5) |

| Category | Count |
|---|---|
| coherence | 1 (U3-1) |
| self-containment | 1 (U3-2) |
| clarity | 2 (U3-3, U3-4) |
| duplication | 1 (U3-5) |
| faithfulness | 0 standalone (U3-2 carries a G-35 faithfulness component) |
| consistency | 0 |

Coverage: 55 ruling×file home entries checked (18 VLQ, 14 LQSupport, 29 MergeBuffer incl. recorded NOT-dependents); 51 VERIFIED, 2 DEFECT, 2 NOT-FOUND (both ADR-side consolidated/catch-all home cites, footnoted, not raised).

## 4. Three most important findings

1. **U3-1 (B)** — VLQ §3.5's retire-ordering hard raise fires on a legal path: a fault-completed uop can retire while its G-48 echo hold still pins `deq_ptr` (§3.5's G-48 adjudication covers only cancel-marked holes).
2. **U3-2 (M)** — G-35's `dst_initialised` ledger flag has no declared set edge anywhere in the set, and VLQ §8 and MB §3.1 #2 contradict each other over who owns it.
3. **U3-5 (m)** — VLQ restates the §15 R2 and G-38 mechanisms 4–5 times each; the set's own G-13 lesson (restatement sites go stale) says single-source them.

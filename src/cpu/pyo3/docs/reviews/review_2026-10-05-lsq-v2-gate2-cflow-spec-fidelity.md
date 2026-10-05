# Review: LSQv2 Gate-2 cflow-era spec re-audit — commit `edcbfe4d96` (2026-10-05)

**Scope:** independent fidelity + coherence review of the 15 LSQv2 spec rewrites in commit
`edcbfe4d96` ("ADR 0043 gather/scatter architecture + Gate-2 cflow-era spec re-audit") against
ADR 0043, the plan-set (`2026-10-03-plan-set-lsq-v2-refinement.md`, Rev S1–S3), and the analysis
reports A/B/C. The spec files at HEAD are byte-identical to the commit (only BPredUnit changed
since — unrelated).

**Method:** six independent read-only review passes — five per-family fidelity reviewers
(Block / S-store / L-load / V-vector / P-parent-support) plus one whole-set cross-cutting
reviewer (straggler sweep, name integrity, seam coherence, cross-ref verification). Every check
was performed against the live spec text, **not** against the commit's own audit claims; the
audit tables (`audit_2026-10-04-gate2-*.md`, 220 rows) were themselves treated as review objects.

**Inputs:** ADR `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`;
plan-set `docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`; analyses
`docs/reviews/analysis_2026-10-03-lsq-v2-{A,B,C}*.md`; audit tables `docs/reviews/audit_2026-10-04-gate2-*.md`;
the 15 specs `docs/block_spec_cl/LSQv2_*.md`; CONTEXT.md term records.

---

## 1. Verdict

**The commit is substantially faithful and the audit record is honest, but the spec set is not
yet implementation-ready:** two ADR-ruled slices never landed on the load side (the I18
visibility-frontier load-completion gate; the C-10 `atom_w` translate class), one ADR-ruled fact
is misstated (VectorLSQ's uop-record key claims `rob_idx` uniqueness, contradicting the ratified
D-1=B), and twelve contradiction-class defects (C1) survive in and across the newly written text —
most consequentially the LRQ entry birth point (three incompatible statements), the under-keyed
MergeBuffer W5 completion mark, and the live-vs-struck `sc_released` seam between parent and PSQ.

By the numbers: every numbered ADR 0043 clause (§1–§11, Consequences,Rejected-alternatives
dispositions) maps to live spec text in all 15 files with **two F1 exceptions and one misstatement**;
**210 of the 220 audit rows verify exactly as described** (10 row discrepancies, all
location-level or overstatement — no invented mechanisms found); the consolidated record's four
cross-sweep claims hold as worded (with two scope qualifications); the 29-item gap list is
genuine (26 confirmed silent, 2 arguably answerable-by-implication, 1 misfiled-as-silent);
~10 live stragglers/self-containedness defects remain **outside** the audit's 9-term sweep list.

Recommended disposition: **fix the 2 F1s + the protocol-level C1s before any implementation**
(they are spec defects, not ADR-silent gaps — the ADR already rules them), batch the editorial
items (F3/S1/F2) into one follow-up docs commit, and carry the new rulings the C1s expose
(PSQCredits ownership, LRQ birth point, "VSQ entry retires/frees" wording) onto the grill agenda
alongside the existing g-list.

---

## 2. ADR 0043 fidelity assessment

All five family passes produced a full clause→§-matrix; every ADR section §1–§11 plus the
Consequences closures (SG-5/SG-7/SG-8, B-13, A-2, F-61/F-62, Q-2(b)/`vec_inactive`, Q-8
re-baseline, naming sweep) is PRESENT-FAITHFUL somewhere in the set, with the store-side
mechanism cluster (free-list PSQ, ORB §3.6 home, NSQ parent home, AMO package C-2/3/4/6/7/8/9/10,
VSQ-id frontiers, R1/R2/R3 + verbatim `vstart` formula, six barrier-placeholder companions) and
the load-side restructure (VLQ per-uop with ranges struck, LRQ scalar-uniform per-cflow,
generation-side backpressure, no-cycle, TLBI stale-on-entry + epoch, entry-deduped
`fu_early_complete`) verified clause by clause. The Block spec's section numbering is stable
exactly as the audit claims (§0–§9 with §6.4a inserted), so cross-spec §citations remain valid.
Plan-set Rev S3's re-sequencing and the response-doc §8 rulings were verified via the audit rows
that fold them in (all rows checked); no separate plan-set-only design change was found missing —
consistent with the ADR's Status line making it the binding authority over the plan-set's vector
sections.

The exceptions:

### F1-1 — The I18 visibility-frontier load-completion gate has no load-side consumer
**ADR §4/§5:** "a younger load may not complete until every older VSQ entry is PSQ-visible or
drained, woken on promote-or-drain." The parent publishes it with a named consumer
(LSQParentCL §3.4: `visibility_frontier` | "load completion gate (I18)"), but **neither LRQ nor
LoadUnit implements it**: LRQ §1.2/§3.2 wake keys are `st_addr_ready`/`drain`/`rob_head`/space/
walk-done only (no `visibility`, no promote-or-drain wake), and LoadUnit §1.3's read list and
§3.4 decision table have no visibility gate. Under full bidirectional ORB swap "including
addr-ready evictions" with "ORB entries never forward", a younger load whose covering store is
ORB-resident forward-misses and reads the D-Cache; the set's only implicit protection
(st_addr_ready holding at ORB-resident entries + PSQ promotion-time RAW re-query) is not stated
as the ruled gate. Found independently by the L-family pass and the cross-set pass.
**Disposition: spec defect — add the gate (or take a ruling that the conservative drain-only
form replaces it, which must then be recorded as an ADR delta, not silently).**

### F1-2 — C-10 `atom_w` translate class missing from the LoadUnit half
**ADR §10:** "`translate_req`'s `is_load` becomes a 3-valued command (`ld`/`st`/`atom_w` …) so
store-only pages fault with the store class." StoreUnit §1.1 carries it for the SQ half
(`cmd ∈ {st, atom_w}`), but LoadUnit §1.2 pins `cmd = ld` unconditionally and its §3.9 AMO
section never names the command class — the `is_amo_half` cflow's translate, the half LoadUnit
itself issues, is unaddressed; a store-only-page AMO would fault with the load class at the LQ
half. **Disposition: spec defect — one-line fix in LoadUnit §1.2/§3.9.**

### MISSTATED — VectorLSQ uop-record key vs D-1=B
VectorLSQ §0: "`uops[rob_idx]` … unique per in-flight uop by ROB construction." ADR 0043 §8
rules **one ROB entry per vector instruction (D-1=B)** and explicitly rejects per-uop ROB
entries — so all sibling uops of one instruction share `rob_idx` and the uniqueness claim is
false. This revives analyzer B-1's unsound key on the uop record: two store uops of one
instruction share `sta_acked`/`std_trigger_delivered`/`elem_to_cflow`, and the §3.3 #3 free
condition fires when the first sibling's pair arrives, dropping the map its sibling's cflows
still route through. The fix is already present in the payload (`uopIdx`, Block §3.5(a);
`entry_id`) — only the record index is wrong. Aggravator: MergeBuffer §3.2 #6's "oldest
`rob_idx` first" arbitration cannot order same-`rob_idx` siblings. No audit row covers this
(coverage gap). **Disposition: re-key the record by (rob_idx, uopIdx); fix MB arbitration key.**

---

## 3. Findings

Severity: **F1** ADR-ruled content missing/misstated · **C1** contradiction/incoherence ·
**F3** live use of a superseded mechanism · **S1** set-level self-containedness defect ·
**F2** audit-row error · **Q1** clarity/self-containedness (single file) · **N2** nit.

### 3.1 F1 — see §2 (2 items + 1 misstatement)

### 3.2 C1 — contradictions (12)

| # | Where | The two sides | Note |
|---|---|---|---|
| C1-1 | VectorLSQ §0 (+MB §3.2 #6) vs ADR §8 | `uops[rob_idx]` "unique per in-flight uop" vs D-1=B shared robIdx | = the §2 MISSTATED item; highest-impact defect in the set |
| C1-2 | Block §2.2/§6.4a vs VectorLSQ §3.3 #3 | Block live rule "uop record frees at loop-end ∧ all-STA-acked" vs VectorLSQ's superseded-in-precision "STA completion ∧ STD trigger delivered" (g-V2 half-landed) | At STA-done/STD-pending the Block rule frees the record holding the element→cflow map the VStd loop still consumes |
| C1-3 | LRQ §1.1/§3.1 vs LoadUnit §3.1a/§3.4 | LRQ entry birth stated three incompatible ways: born at s3 enqueue (LRQ §1.1, "FreeList empty at s3 ⇒ hard raise") vs allocated at generation with s0-accept = 1-flow generation and `lrq_entry_id` already on the s1→s2 edge (LoadUnit §3.1a/§2) vs first-pass free/reuse references (LoadUnit §3.4) | No reading is self-consistent; Q36's `early_fired` home and double-issue behavior differ per reading. Needs a mechanism ruling |
| C1-4 | LRQ §3.1 kind 1 | "FreeList empty at s3 ⇒ protocol bug — hard raise" is reachable on legal paths: `generation_hold` is a `free_count==0` poll up to 3 cycles earlier with no reservation-at-accept, multiple generators run concurrently, and scalar s0 accepts are never stated to be gated by `free_count` | A legal race or a scalar arrival at LRQ-full trips the raise §3.8 reserves for upstream protocol bugs |
| C1-5 | LoadUnit §3.6 #7 + §6 `test_misaligned.py` vs RAR §0/§5/§6 | Line-crossing scalar load: LoadUnit says "the pair registers its own keys (head+tail entry pair)" / test asserts a head+high-side RAR **pair**; RAR says "a line-crossing scalar load registers ONE entry (fragment-pair supersession pinned)" / "never two RAR registrations" | RAR §3.5/§0 still argue margins with "a line-crossing cflow pair occupies two entries across two passes" — the struck two-registration model survives in live text |
| C1-6 | MergeBuffer §1.2 vs VLQ §0/§1.1 | W5 completion mark payload `(tid, rob_idx)` vs VLQ's functional key `(tid, lq_idx, …)` ("rob_idx is NOT unique per uop"); the MB slot holds `entry_id` (the mark target) but §1.2's payload omits it | Under D-1=B the mark cannot name which sibling uop to mark. LoadUnit's scalar mark `(tid, lq_idx, rob_idx)` is the correct form |
| C1-7 | PSQ §3.3 rule 2 vs its own rule 1 candidate filter | Candidates require `¬cbo(clean/flush/inval)`, yet rule 2 awards `cbo_blocked` when "youngest is a non-zero CBO (clean/flush/inval)" | As written a CBO-occupied line yields `miss`, never `cbo_blocked`; intent (CBOs block, never supply) recoverable but the text contradicts itself |
| C1-8 | PSQ §1.1 `write_addr` vs StoreUnit §1/§2 (+[g-14]) | PSQ: "Returns the allocated entry ids … the StoreUnit keys `sc_rec`/`amo_rec` **on them**" vs StoreUnit keys both on the **VSQ id** (`sc_rec[vsq_id]`), necessarily — the Q-5′ path is dispatch-time, no entry id exists then | Stale parenthetical contradicting the file's own [g-14] resolution |
| C1-9 | PSQ §1.1 `write_addr` slot bound vs PSQ §3.1a / ADR §1–§2 | Slots "≤ storeAddrPorts + VStoreAddrPorts" (=3) vs §3.1a allocating the uop's **whole cflow set in one call** at s1 ("allocate `psLsElem` entries") and worst-case cflows per uop = the flow count (16 at parity, up to 64) | Also contradicts `test_vec_sta_cflow.py`'s "worst case = flow count" obligation |
| C1-10 | PSQ §3.6/StoreUnit §1.2 and VSQ §2/§3.5 — deferred edges with no declared ports | (a) "A cflow's RAW query fires at PSQ promotion" (ORB-routed cflows) but PSQ §1.3 declares no RAW output and stateless StoreUnit cannot fire later; (b) VSQ `entries[i].executed` "set by the execute/STD-ack path … StoreUnit/VectorLSQ feed it" but VSQ §1.1's callee table has no setter port | Both mechanisms unwireable as specified |
| C1-11 | Parent §2 / PSQ §2 / LQSupport §1.1a / VSQ §3.1 | `PSQCredits` free counter double-owned: parent `state_psq_credits` ("the store-admission free counter", init PSQSize+ORBSize) and PSQ `free_credits` (same arithmetic, "The `PSQCredits` counter (Block §2.2)") — two FF counters, no mirror/sync rule; LQSupport says "the parent's", VSQ says "the PSQ's" | Needs a single-owner + mirror ruling |
| C1-12 | Parent §3.3 vs PSQ §2/§8 (+[g-11]) | Parent live: "on the SC branch, to PSQ `sc_released` (sole setter, v1 rule)" vs PSQ: `sc_released` struck as superseded by R1's executed-gate, residual flagged [g-11] | Live seam calls a port the callee spec no longer declares; also pre-empts the open g-11 ruling (parent tags [g-10] in the same sentence but not [g-11]) |

Wording-level (recorded, not blocking): **two senses of "VSQ entry retires/frees"** — ADR §2a /
Block §6.2 step 5 / PSQ §3.5 ("drained ∧ freed ∧ ORB-empty", "feeds the VSQ free condition") vs
Block §6.2 step 4 / VSQ §3.2 / ADR §8 R1 (retire walk at the executed-gate, pre-drain, then
cflows "drain immediately"). The mechanics are coherent (slot frees at the gate; the drained fact
feeds the drain frontier) but the phrase "VSQ free condition" cannot mean the VSQ slot, which VSQ
§2 frees at retire — one ruling on which event the words name.

### 3.3 F3 — live stragglers (all OUTSIDE the audit's 9-term sweep list)

1. **LQSupport §1.3 (`:56`):** live normative RAW key "key = `ByteMaskW`-bit byte mask" —
   `ByteMaskW` is struck in Block §2.1 and RAW §2 now stores the cflow 64-bit byte-present
   bitmap. Should be `BytePresentW` (also S1: the symbol is defined nowhere live).
2. **StoreSet §3.5 (`:119`):** live "must" statement keyed on `st_addr_ready_ptr` (the superseded
   position-pointer symbol; semantics = the current VSQ-id `st_addr_ready` frontier) and names
   **`st_addr_ready_vec`, a port that exists nowhere** (the retired port is `st_data_ready_vec`)
   — the only occurrence in the set; a reader grepping it finds a phantom.
3. **LoadUnit §3.6 #7 / §6** two-RAR-registration text for the line-crossing scalar load — the
   LoadUnit half of C1-5.

The audit's own straggler claim **holds for the nine terms it lists** (74 occurrences, all
supersession notes / the `nsLsElem` repurposing gloss / the frozen `insert_store` signature —
re-verified by grep) — but the sweep's term list was incomplete; the three above are the proof.

### 3.4 S1 — self-containedness

- **`uopNum` / `uopNum_max` never parameterized** — used in Block §2.2 (MergeBufferSize,
  VStdEntries, VecUopEntries), §2.6, MergeBuffer §0, VectorLSQ §8 [g-V3], TestbenchInjection §3;
  violates Block I2 ("no bare numeric capacity"; every constant a formula over §2 parameters).
  No other symbol of this class found except the two below.
- **`ByteMaskW`** live in LQSupport (see F3-1). **`MaxThreads`** (Block §3 `TidW` formula) has
  no value row (v1 carry-over, minor).
- **Dangling/mis-targeted cross-refs (8):** "Block §6a" ×5 (LoadUnit `:25/:50/:117`, VLQ `:34/:86`)
  — Block has no §6a; ADR 0043 §6a is meant. "StoreUnit §3.6" ×2 in LoadUnit (`:195/:232`) — the
  AMO package is StoreUnit §3.3 (§3.6 is scalar-misalignment; PSQ's identical-looking ref is
  correct, confirming stale numbering). "RAW §3.4" in LRQ §3.2 (C_RAW row) — RAW §3.4 is nuke/
  training; the addr-ready condition is RAW §3.1–3.2. Block §6.6 "VSQ §4" — recovery is VSQ §3.3.
  (15+ other spot-checked refs verified good.)
- **Block-only (Q1):** the cause mnemonics `C_SMF`/`C_MA`/`C_SO`/`C_ST` are used in Block
  I17/I18/§3.6/§6.4 without expansion; the only anchor is §1's out-of-scope row pointing at LRQ
  spec §3.

### 3.5 Q1/N2 compendium (per-file, non-blocking)

- **Block:** row-50 nit ("§8.8" vs §8.4); ADR §7 "cross-page" vs §11 "line-crossing" resolved
  silently in favor of §11 (correct — worth a one-line note); `E4c` double duty (live in §3.1,
  "as-written superseded" in §3.5(c)); §0 drain-frontier gloss defines the drained condition, not
  the frontier's.
- **PSQ/VSQ/StoreUnit:** §3.3 `incomplete` → "wake on its drain" is narrower than ADR's
  "promote-or-drain" (the promote half only in §3.8 — not self-contained); "SC/fence
  placeholders" phrase in PSQ §3.4 (an SC is not a placeholder; echoes the ADR's own loose
  Consequences wording); `allValid` used (PSQ §3.4/§3.5, StoreUnit §3.7) but never defined;
  StoreUnit §3.1 #3 names `is_frag1` on `translate_req` but §1.2's payload omits it; VSQ §0
  legacy "cancel-by-position" phrase; StoreUnit §3.2 #3 mixed hit/Nack vector uop under-registers
  the hit cflows' RAW registration (ADR equally silent — candidate gap); `sc_eval(tid, rob_idx)`
  vs `sc_rec[vsq_id]` with no `rob_idx→vsq_id` lookup available under §1.3.
- **VLQ/LRQ/LoadUnit:** VLQ §1.1/§8 cross-family note now false ("parent W5 and MB §1.2 still
  name the old port; their specs update in their own Gate-2 passes" — they landed; the
  consolidated sweep even records it fixed) while VLQ's "Open Items: None" gloss stands; LRQ
  `mb_link` self-description conflict (§2 `{mb_index, elem-key set}` vs §8 "stored-minimum
  `mb_index` + bank map"); LRQ C_ST `block_ref` = "the blocking store" vs §3.2's wake keying on
  `uop.sq_snap`; **gap-ID collision**: LRQ/LoadUnit/L-audit use [g-11]/[g-12] for C_FF wake key /
  LRQ field set where the consolidated list means `sc_released` disposition / UQ coverage (the
  L ones are g-L11/g-L12) — a reader following LRQ §8 lands on the wrong gap; LRQ §3.2 C_RAW
  mis-cite "(RAW §3.4)"; LoadUnit `has_stale` scope differs §1.2 (in-flight ∧ entry marks) vs
  §3.10 (in-flight only — §1.2's is the coherent one); LoadUnit §1.1 `execute_load` W2 payload
  drops frozen `squashed`/`predicated` and adds 10 fields with no provenance note vs Block §3.1's
  frozen signature; LRQ §3.8 liveness argument still cites STA/STD execution as C_FF's producer
  after the g-11 re-key; parent W6 "LoadUnit s2/s3" vs LRQ §1.1 "LoadUnit s3"; VLQ §3.5 #2
  retire-ordering hard raise silently assumes completion visibility lags retirement ≥1 cycle.
- **VectorLSQ/MergeBuffer:** VectorLSQ §1.1 "≤ VLoadPorts+1" unexplained "+1"; MB §1.1 cflow-beat
  `mask` field never defined; MB §3.4 #2 "`e0 = vstart` after participation" ambiguous when
  `mask[vstart]=0`; port `accept_vec_uop` exists only in VectorLSQ (parent W1 routes via generic
  `enq_alloc(uop)`; the §1.2 wiring note papers over it).
- **Parent/StoreSet/TB:** Parent §1.2a mesh row gives StoreSet's LFST walk a read of PSQ/ORB free
  counters nothing justifies (v1 leftover in a rewritten file); StoreSet §5 says the ADR rules
  the vector-LFST CSR's "default-TBD" (ADR §9 states only existence); naming drift:
  `updateLFST(sq_idx,…)` (StoreSet/parent W4) vs `updateLFST(vsq_id,…)` per-uop (StoreUnit) —
  StoreSet never mentions the [g-14] re-key; parent W12/W10 "PSQ `set_canWB`" vs PSQ/VSQ
  `set_can_wb` (camel vs snake); `VsIdxW` (VSQ/StoreUnit) duplicates Block §3's `SQIdxW`.
- **Cross:** StoreUnit §3.1a lists `UNIT_STRIDE_WHOLE` among Vector-STA modes which VectorLSQ
  §4 #5 forbids on the store path (defensively asserted upstream — fine, but worth a gloss);
  Block §6.7's "no unhoused pipeline passes exist" is overclaimed given LoadUnit §3.10(i)'s
  pass-in-flight stale window (LoadUnit handles it correctly; the Block gloss doesn't).

---

## 4. The commit's own audit record — verification

### 4.1 Per-family row checks (220 rows)

| Family | Rows | Verified exact | Discrepancies |
|---|---|---|---|
| Block (`audit_2026-10-04-gate2-block.md`) | 54 | 52 | rows **34** ("§8 records the CBO/fence dual-class strike" — it is recorded only in §3.1's note, not §8's 11-item list) and **24** ("§7 updated" with a vector-LFST obligation — Block §7 has none; the obligation lives in StoreSet's `test_vector_lfst_csr.py`); nit row 50 (§8.8/§8.4) |
| S (`…gate2-S-store.md`) | 49 | 47 | rows **S5** ("V12 struck in §0" — strike lives in header/§3.5/§7) and **S9** ("§0 bullet" for C-8 — C-8 lives in §3.2 #4/§5/§7/test rows) |
| L (`…gate2-L-load.md`) | 38 | 36 | row **11** ("Block §2.6's `RARSize/RAWSize ≥ 2` floor cited" — zero occurrences of RARSize/RAWSize in the LRQ spec) and row **33** ("§1.2 `generation_hold` cross-ref" — it is §1.3) |
| V (`…gate2-V-vector.md`) | 33 | 31 | rows **V6** ("§0 row" for `dest_vec_reg` — it is §1.2/§2/§7) and **M8** (`reg_offset` retirement "noted in §0/§7" — MB §7 omits it; it is §0 B-5/§1.2/§2) |
| P (`…gate2-P-parent-support.md`) | 46 | 44 | rows **D-2/D-3** (each attributes one sub-edit to RAW §5; the subsumption note is RAW §3.3 P1 and the frontier note §3.2 #1/§0) |

**Total: 210/220 rows verify exactly.** All ten discrepancies are location-cite or
overstatement errors — **no row claims an edit that does not exist somewhere, and no invented
mechanism was found in any spec.** One coverage gap: no row covers the VectorLSQ record-key
defect (C1-1).

### 4.2 The consolidated record's cross-sweep claims

1. **CRLF=0 — HOLDS** (mechanically re-verified on all 15 files).
2. **Straggler classification — HOLDS as worded**, for the nine terms it lists; the sweep's
   term list was incomplete (`ByteMaskW`, `st_addr_ready_ptr`/`st_addr_ready_vec` stragglers
   outside it — §3.3).
3. **Cross-family port-name integrity — HOLDS at the name level, partial at the payload level:**
   parent W5/MB §1.2/VLQ all carry the per-uop `mark_committed` edge and `alloc_slot` carries
   `entry_id` end-to-end — but the verification missed MB §1.2's `(tid, rob_idx)` payload
   (C1-6), and VLQ §1.1/§8 still carry the now-false "their specs update in their own Gate-2
   passes" note (Q1).
4. **g-15 — HOLDS:** attribution wording only; every mechanics statement (VectorLSQ emits
   nothing; StoreUnit §3.1a computes at STA s0; LoadUnit §3.1a symmetric) agrees, and it was
   routed to the gap list rather than silently reconciled.

Additional audit-internal errata (do not affect row substance): the consolidated table's
per-family class tallies do not reconcile with the family tables' own labels (S: "22/15/12/—"
vs 24/15/8/2 by first-listed class; L: "10/16/8/4" vs 10/19/13/4); the P table's closing
per-file divergence-count histograms miscount three files (Parent, StoreSetCL,
TestbenchInjection — sums of 7 for 6-row tables, swapped counts).

### 4.3 The 29-gap list — verdicts

| Gaps | Verdict |
|---|---|
| g-1 FlowIssueRate, g-2 ORBSize, g-3 NSQSize, g-4 VLEN tiers, g-5 beat payload vs frozen 64-bit port, g-6 UQ high-side memoryType, g-7 `bc_free_sq_entries`, g-9 LFST CSR name, g-10 `barrier_processed` setter, g-11 `sc_released`/`non_spec_release` disposition, g-12 UQ high-side RAW/forward coverage, g-13 R2/R3 trap-fire owner, g-V1 load-record free, g-V2 free-condition wording, g-V3 VecUopEntries sizing, g-V4 STA-ack/STD-trigger surface, g-V5 W2→STA/LDU transport, g-V6 Q40 re-write-vs-skip, g-V7 whole-chunk × first-fault, g-V8 seqnum producer, g-V9 multi-uop `vl_new`, g-L11 C_FF wake key, g-P1 ORB linked-list primitive, g-P2 F-32 rename | **GENUINELY SILENT** — none is answered by ADR text or live spec text. Spot-verified highlights: g-V6 confirmed NOT picked anywhere (MB §3.5: "Do not implement either silently"); g-L11 confirmed — no data-ready frontier exists in the post-ADR publication table, so the drain-keyed conservative form is the only available key; g-5 confirmed against the v1 frozen port (64-bit `StoreToDCacheReq.data`) |
| g-14 `sq_phys_idx` vs VSQ-id re-key | **ANSWERED BY IMPLICATION** (ADR §2+§3+§10: STA-time free-list allocation deletes any dispatch-time position; §10 makes VSQ id the store-side key space — the ADR's retained `sq_phys_idx`/"stamps its position" is pre-free-list language). The flag is honest but over-cautious; only the *name* needs ratifying |
| g-15 cflow-compute boundary | **MISFILED-as-silent / editorial** — ADR §1/§8 rule the compute site ("the Vector-STA", "STA-computed element→cflow map"); the residual is Block §4 row 13's attribution wording (which spec file owns "Vector-STA"), which the consolidated record itself concedes |
| g-L12 LRQ entry field set | **ARGUABLY ANSWERED** at ADR §6a (return beats write via the reverse bank map ⇒ re-derive form; entry needs line + bank map + `mb_index`) — but the spec's own §2 vs §8 descriptions of `mb_link` disagree (§3.5 Q1), so the flag accidentally guards a real internal wobble |
| g-P3 age-matrix home | **ANSWERED IN PRACTICE** (LQSupport §3.5/§5 defer to PSQ §3.3/§3.6 per the Wave-1 inventory), pending architect ratification — correctly kept on the list |

---

## 5. Per-file quality verdict

| File | Fidelity | Quality |
|---|---|---|
| LSQv2_Block_Spec | Faithful, all clauses | Good. Vocabulary authority solid; coined names carry provenance; strikes exemplary; 11-item "do not re-introduce" list. Docked: `uopNum`, C-cause mnemonics, Vector-STA ownership ambiguity (g-15 residue) |
| PhysicalStoreQueue | Faithful (incl. complete §3.6 ORB: swap rules, 9-site reader-guard, frontier) | Good, docked for C1-7/8/9/10a + wake-wording self-containedness |
| VirtualStoreQueue | Faithful (six companions, R1/R2/R3 + verbatim formula, frontiers) | Good, docked for the undeclared `executed` setter (C1-10b) |
| StoreUnit | Faithful (full AMO package incl. C-2/C-3; cflow compute at STA s0) | Good, docked for C1-10a + mixed hit/Nack + `sc_eval` keying |
| VirtualLoadQueue | Faithful (ranges thoroughly struck, per-uop mark) | Good, docked for the stale cross-family note + retire-timing assumption |
| LoadQueueReplay | Structurally right | Wobbly: entry-birth incoherence (C1-3), hard-raise hole (C1-4), `mb_link` self-contradiction, gap-ID collision |
| LoadUnit | Strongest file — but two ruled slices missing (F1-1 load-side half, F1-2) | Good otherwise; payload-provenance ambiguity on the frozen `execute_load` port |
| VectorLSQ | Faithful except the record key (C1-1) | Good otherwise; entry_id echo form throughout |
| MergeBuffer | Faithful (exec-context, Q40, reverse-bank-map, idempotent re-writes) | Good, docked for the W5 mark payload (C1-6) |
| LSQParentCL | Faithful (NSQ home, publication table with `st_data_ready_vec` retired explicitly, class-pending arbiter exact) | Excellent, docked for C1-11/12 + mesh-row oddity |
| LQSupport | Faithful | Excellent §1.1a boundary; docked for F3-1 |
| LoadQueueRAR | Faithful (per-cflow, fragment strikes) | Excellent, but C1-5's LoadUnit side disagrees with its one-registration law |
| LoadQueueRAW | Faithful (intra-uop guard at both sites, per-pair matched delay) | Excellent |
| StoreSetCL | Faithful (CSR gate, per-uop, F-32 discipline exemplary) | Very good; F3-2 + `updateLFST` key drift |
| TestbenchInjection | Faithful (cflow-beat responder conditional on g-5, epoch/CBO/cflow counters asserted) | Very good |

**Set-level hygiene (verified by grep across all 15):** no live per-flow PSQ entries, per-flow
ranges, position-based frontiers, PSQ-slot barrier placeholders, born-`vec_inactive`, `LRQSize
== VLQSize`, `paddr2`/`memory_type2`, or per-flow byte-mask CAM keys survive anywhere — every
remaining occurrence is a supersession note. Masked-off-flows-allocate-nothing has no dissenting
text in 8 files. The scalar-uniformity statements agree everywhere the scalar path is touched.
The admission conjunction is identical at the same edge in Block I1 / parent §3.1 / VSQ §3.1 /
PSQ §3.0. Load-completion counting is identical in Block/MergeBuffer/LoadUnit/VLQ. ORB
reader-guard = the same 9-site list in Block I18 and PSQ §3.6. g-15 is attribution-only.

---

## 6. Recommended disposition

**P0 — fix before implementation (spec defects; ADR already rules them):**
1. F1-1: add the I18 visibility-frontier load-completion gate to LRQ/LoadUnit (or take an
   explicit architect ruling replacing it with the conservative drain-only form, recorded as an
   ADR delta).
2. F1-2: LoadUnit translate command class gains `atom_w` for the `is_amo_half` cflow.
3. C1-1: re-key the VectorLSQ uop record by (rob_idx, uopIdx); fix MB §3.2 #6 arbitration key.
4. C1-3/C1-4: one ruling on the LRQ entry birth point (generation-time allocation is what
   LoadUnit §3.1a and the ADR's "allocates one LRQ entry at generation" say — then LRQ §1.1's
   s3-enqueue birth and the s3 hard raise must be rewritten, and a reservation-at-accept or
   single-generator serialization must close the race).
5. C1-2: strike the Block's "loop-end ∧ all-STA-acked" live text (fold into g-V2's resolution).
6. C1-5: align LoadUnit §3.6/`test_misaligned.py` to RAR's ONE-registration law (and purge the
   two-entry pair text from RAR §0/§3.5).
7. C1-6: MergeBuffer §1.2 W5 payload gains the uop key (`lq_idx` or `entry_id`).
8. C1-8/C1-9: fix PSQ §1.1 `write_addr` (drop the entry-id keying parenthetical; re-derive the
   slot bound from the one-call whole-cflow-set allocation — this also feeds the g-5 cluster).
9. C1-10: declare the two missing ports (PSQ→StoreUnit promotion-time RAW query; VSQ `executed`
   setter) — or route both to the g-V4/g-10 ruling cluster where they naturally belong.
10. C1-11/C1-12: single-owner ruling for `PSQCredits` (parent vs PSQ) and reconcile the parent's
    live `sc_released` route with PSQ's strike (tag [g-11] at the parent).

**P1 — editorial batch (one docs commit):** F3-1/2/3 stragglers; the 8 dangling cross-refs;
`uopNum` parameterization; `ByteMaskW`→`BytePresentW` in LQSupport; gap-ID collision
(g-L11/g-L12 relabel in LRQ/LoadUnit); VLQ stale cross-family note; the Q1/N2 compendium (§3.5);
audit-table errata (§4.1 rows, §4.2 tallies) if the audit tables are kept as standing records.

**P2 — carry onto the grill agenda** (alongside g-1..g-P3): the "VSQ entry retires/frees"
wording ruling; `PSQCredits` ownership (if not resolved as P0-10); StoreSet `updateLFST` re-key;
the mixed hit/Nack RAW-registration corner (candidate new gap).

The existing 29-gap list needs no retraction: g-14/g-L12 can be closed by implication at the
next grill with a one-line ratification each; g-15 closes as an editorial fix.

---

*Review passes: Block (agent), S-store (agent), L-load (agent), V-vector (agent),
P-parent-support (agent), cross-set (agent); synthesized 2026-10-05. Docs-only review; no
model, test, or spec files were modified.*

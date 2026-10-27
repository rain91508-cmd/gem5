# LSQv2 Spec Set — Independent Comprehensive Review (consistency · clarity · self-containment · coherence · duplication)

**Date:** 2026-10-27
**Baseline:** `ebe1f3920c` ("LSQv2: repair PSQ §6 test_data_only_placement truncation", 2026-10-26), branch `pycpu`
**Independence:** written from the specs only. No prior reviewer report, consolidation, triage, fixlog or response document under `docs/reviews/` was opened. Every finding below was re-derived from the spec text and, where checkable, from a scripted check.
**Method:** read `LSQv2_Block_Spec.md` in full (§0–§9, 893 lines / 418 KB); read the interface, state and controlling-function sections of the 14 sub-block specs; then five machine checks over all 15 files (2.14 MB / 4,876 lines):
1. cross-file section-reference resolution,
2. intra-file section-reference resolution,
3. relative-markdown link resolution,
4. named-test-file existence vs the tree,
5. spelling/formula divergence counts for the seams the Block declares it owns.

**Corpus:** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_{Block, LSQParentCL, PhysicalStoreQueue, VirtualStoreQueue, VirtualLoadQueue, LoadQueueRAR, LoadQueueRAW, LoadQueueReplay, LoadUnit, StoreUnit, MergeBuffer, VectorLSQ, LQSupport, StoreSetCL, TestbenchInjection}*.md`

---

## 1. Verdict

| Dimension | Verdict | Basis |
|---|---|---|
| **Internal reference integrity** | **Strong** | 2,932 cross-file `File §n` references checked: all resolve except one, which is the strike-note recording a phantom ref (`RAR §110`, Block:30). Zero dead `.md` links (§7 sweep (g) holds). |
| **Logical coherence of the mechanisms** | **Strong** | The safety cores — `sta_done` pre-STA vacuity (M1), placeholder exclusion (BLK-1), zero-participation carve-out (G-12/G-21), running-`avail` + post-take head priority (G-27/G-28), ORB-no-drain liveness — are mutually consistent wherever they are stated. I could not find a rule that contradicts another rule *in intent*. |
| **Consistency of the statements** | **Weak** | 10 findings (H1–H10) where the same interface, key, bound, vocabulary or configuration is stated two incompatible ways, including two that propagate to a neighbouring spec (H3, H6). |
| **Self-containment** | **Qualified — the claim at Block:13 is too strong** | The set is closed on *section* references but not on *content*: it normatively depends on `DTLBProbeCL`, `Commit`, `WriteBack`, `ReadOperand`, `IQ_Block_Spec`, `PhysRegFile`, carries one parameter with no value (H7/M8-class), one neighbour spec citing a deleted Block row (H3), and five frozen insert-port fields with no consumer and no disposition (M8). |
| **Clarity** | **Below the set's own standard** | Single-line paragraphs up to 6.4 KB; one row (`is_before`) is 4.9 KB and contains a struck sub-form; the same predicate citation "(Block §0's predicate row)" appears 50 times; revision narrative is inline in normative text (155 `STRUCK`, 131 `DELETED`, 110 `SUPERSEDED`, 71 `tombstone`). A first-time reader cannot execute from this text without a linear read of all 15 files. |
| **Duplication / redundancy** | **The dominant defect** | 9 duplication classes (§5), of which 3 are genuine merge candidates (H7 `visibility`/`retire_ready`; M3 `W21`; M4 `dst_initialised`) and 1 is structural (D6: the specs carry their own changelog). |

**Overall:** the design is coherent and unusually well-cross-referenced; the *documentation* of it has outrun its own single-home discipline. The set's declared gates (1/2/4) check flags, W-row payload sets and applied-form co-occurrence — none of them checks Block↔sub-block **prose** overlap, and the Parent spec says so itself: *"no tooling covers Block↔sub-block prose overlap (Gate 2 covers W-rows only)"* (Parent:82). Most of §4 below is exactly the class of defect that unguarded seam produces.

---

## 2. High-severity findings (contradictions an implementer can hit)

### H1 — `reserve_credits` payload bound: two different values for one interface
The admission-edge credit call is spelled with **two incompatible per-call caps**:

| Site | Spelling |
|---|---|
| Block §2.6:291 | `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` → **4** at parity |
| Parent §3.1 #2:143 | `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` → **4** |
| Block §7 (§20 G-27 bullet):659 | "at the `reserve_credits` bound of **≤ 2 pairs per call** (ADR §20 G-55 — C-D02)" |
| Block §8 (§15 R1 row):758 | `(tid, [(vsq_id, nsLsElem)] ≤ 2 pairs)` |
| Parent W1f:71 | `reserve_credits(tid, [(vsq_id, nsLsElem)] ≤ 2)` |
| PSQ §1.1 / §3.0 | `≤ 2` — "one vec call, up to 2 (`vsq_id`,`nsLsElem`) pairs (ADR §20 G-55)" |

Both are cited to ADR rulings (M2 gives the key, G-55/C-D02 gives the width), so this is not a stale-precedence question — the `≤ StoreInsertPorts` sites never absorbed G-55. **Consequence:** the worst-case dispatch bundle in §2.6's `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` bound is derived from a 4-request bundle "drawn over two cycles at the `reserve_credits` bound of ≤ 2" (Block:659). With `≤ 4` the two-cycle framing is unnecessary; with `≤ 2` the bundle bound is right but the port row is wrong. Gate 2 (W-row payload comparison) cannot catch this: `≤ 2` vs `≤ StoreInsertPorts` is prose, not a backticked identifier difference.
**Fix:** make Parent §3.1 #2 and Block §2.6 read `≤ 2`; state the number once (it belongs in Block §2.3 as a port row, per §2:140's one-source rule, not inside an admission formula).

### H2 — Squash granularity: four live sites still say "uop-granular, no ranges"
ADR §20 G-38, restated in §6.6:628 and §9:886, rules the boundary is an **instruction-granular ROB slot** and that squash "**cancels instruction ranges on both queues**". Amendment C-B07 (Block:891) struck the "squash is uop-granular" phrasing — **in §9 only**. It survives verbatim in normative text at:
- Block:78 (§0 `Range` row): "squash is uop-granular — no ranges to split (B-13 closes by construction)"
- Block:82 (I1): "Squash/redirect is uop-granular."
- Block:418 (§3.5(a)): "squash is uop-granular (no ranges)"
- Block:616 (§6.4a step 5): "Squash is uop-granular."

These are not harmless shorthand: I1 and §3.5(a) are the two sections an implementer reads for the allocation/cancel contract, and "no ranges" is exactly the property the VLQ/VSQ range walks (`cancel_after`/`redirect_clean` over a `vsq_snap`/`lq_snap` range) contradict.
**Fix:** rewrite the four sites as "per-uop entries; **instruction-granular** boundary (ROB slot), range cancel in each queue's own key space — see §6.6".

### H3 — A deleted record is cited as live, and a neighbour spec depends on it
SQ-Q19 (Block:219, §2.6:293, §2.4:268) **eliminates** the per-instruction `ls_insts[]` record and its sizing parameter; `VecUopEntries` is deleted (ADR §20). But §8's delta tables still assert the opposite in present tense:
- Block:772 — "the VectorLSQ record **is now** the per-instruction `ls_insts[]`, §2.2, **whose depth is the `LsInstEntries` row = `ceil((VectorLsIqSize + NSQSize) / 2)`**"
- Block:854 — "**§2.2's `ls_insts[]` row** (the new record, its three-way field split and its sizing statement — bound = in-flight vector **instructions**, exact value left open)"
- Block:857 — "The `ls_insts[]` machinery's mechanism home is `VectorLSQ §0/§2/§3.1–§3.3/§3.5/§3.6`"

Neither `ls_insts[]` nor `LsInstEntries` exists anywhere in §2 (verified by enumeration of §2.1–§2.6 rows). The blast radius is outside the set: `IQ_Block_Spec.md:1290` still says "`VectorLsIqSize` … the LSQ's vector-load admission gate reads it to size its instruction-record table — `LsInstEntries = ceil((VectorLsIqSize + NSQSize) / 2)`, the LSQv2_Block_Spec §2 row that is marked IQ-sourced and **cites back to this row**". Two specs now describe a shared row that neither carries — a genuine circular-and-stale seam, and it is the only place `LsInstEntries` is defined.
Related residue: §6.4a step 2 (Block:613) still states "The **uop record frees** when its STA completion … ∧ its STD trigger delivered", and §7 keeps "C1-2 / record free" (Block:689) and "§14 G-11 / record free" (Block:695) as live obligations while §2.6:293 declares those free conditions superseded by the IQ-entry lifetime.
**Fix:** rewrite 772/854/857 in the past tense with the SQ-Q19 supersession named on the row; re-issue the `IQ_Block_Spec.md:1290` row (it is the external half of this defect); re-scope 613/689/695 to "IQ-entry residence edges" as §2.6 already does.

### H4 — `violation_signal.kind` has a third value the contract home does not admit
Block §3.1 declares itself "the sole contract home" (Block:307, C-G14). Its §3.2:364 defines `kind` with two values, and **I14:99** makes that a testable law: "the two flavors are distinguishable on the **one** field `violation_signal.kind` … and **on nothing else**". The Parent rules a **third** value with different behaviour: `kind=breaker` — non-training, exempt from class-pending, forwarded without waiting on violation ordering (Parent §3.5 rule 4/rule 6:222/224, ADR §20 G-59/G-63; detection at LRQ §3.9). Block mentions `breaker` once, in a side bullet at §3.6:466, never in §3.2 and never in the §3.1 port row.
**Consequence:** I14's check, as written, is an oracle that rejects a correct build; and the frozen-signature test `test_w0_frozen_ports.py` (Block:671) has no enumerated `kind` domain to assert.
**Fix:** add `{raw_nuke, rar_flush_after, breaker}` to the §3.1 row and §3.2; re-word I14 to "three kinds; two carry class-pending, `breaker` carries none and does not train".

### H5 — `MaxThreads = 1` versus a ~100-site two-thread design
Block §2:163 rules `MaxThreads = 1` and is explicit that it is "**the only configuration any spec in this set is parameterized for**", and that `TidW = IdxW(1) = 0` bits. The shared-queue (SQ) package then makes owner identity normative everywhere: "every shared-pool entry or record that stores a per-thread id … **also carries its owner `tid`**, and every compare against such an id **gains the owner conjunct**" (Block:219); "`PSQCredits` … ONE global counter **for both threads together**" (Block:47, §2.6:276); per-tid NSQ heads with round-robin/skip-empty arbitration (Block:67, Parent §3.6 rules 0/2/6); owner-filtered frontier folds, `stores_to_wb`, `sq_empty` (Parent §3.4:193/210); owner conjuncts added to every squash fan-out row (Block:628, Parent §3.2). Counts across the set: `owner field` 25, `owner conjunct` 12, `owner-filter` 12, `per-owner` 17, `per-tid` 41, `both threads` 23.

At `TidW = 0` there is no owner value to store, every owner conjunct is `true`, every per-tid head is the only head, the round-robin has one participant, and "aggregate for both threads" is identical to "per-thread" — i.e. the entire SQ restatement is **unobservable and unassertable in the only configuration the set admits**, while Block:219 simultaneously claims the sizes are now aggregates (which *changes their meaning* the moment a second thread exists, halving per-thread capacity against the XS "adopted verbatim" numbers of V13).
**Fix (decision needed, not a wording fix):** either (a) state `MaxThreads = 2` as the SQ configuration and re-check `TidW`, the §2.2 tier table and the `bc_free_sq_entries` formula for it, or (b) mark the SQ owner machinery **normative-but-inactive** with a single sentence in §0 ("at the parity configuration every owner conjunct is vacuous; the machinery is specified for the MT configuration, which no test in §7 drives") and delete the "both threads together" phrasing from the parity-tier rows. Today the text does neither and reads as though parity is a 2-thread config.

### H6 — `P0Slots` is a locally defined capacity, violating §2:140
Block §2:140: "No `LSQv2_*` spec may define a local capacity/width constant; all reference this section." RAW §1.1/§3.3:88 defines **`P0Slots = (storeAddrPorts + VStoreAddrPorts) + DcacheWritePorts + DeferredFirePorts`**, and Parent W4/W4b:76/98 and PSQ §3.6:262 consume `P0Slots = 5` from that home. There is no §2.3 row. Meanwhile §2.3:244 carries the structurally analogous `RarP0Slots ≥ LoadPorts` ("RAR §2 staging-array depth … This row is the relation's home") — two `*P0Slots` quantities with the same name shape, different owners (Block vs RAW) and different formulas, one of them outside the one-source rule. §7 sweep (c) audits only `XIdxW` definitions, so a capacity definition escapes every gate.
**Fix:** add `P0Slots` to Block §2.3 with its formula and provenance, keep `RarP0Slots`, and state in one sentence why the two differ (query-side vs store-side staging). If they are in fact the same staging-array pattern, unify them.

### H7 — `visibility` and `retire_ready` are near-duplicate frontiers; the stated reason for keeping both is not a value argument
Four of the five frontiers fold per-entry PSQ facts; two of them fold **the same facts**:
- `visibility` = oldest VSQ entry with ¬(`sta_done` ∧ cflow-resident ∧ check-complete) ∧ ¬`drained` (+ barrier clause) — Block:60, I18:103, PSQ §3.8
- `retire_ready` = oldest **live** VSQ entry (with store bytes) ¬(`sta_done` ∧ cflow-resident ∧ check-complete) — Block:63, PSQ §3.8:285

Parent §3.4:204 states the relation directly: "`retire_ready_frontier` … is **`visibility_frontier` minus the drain conjunct**". The prohibition on merging (Block:462, Parent:204) is justified by "`visibility` is the RAW registration/release key and carries the `¬drained` escape, `retire_ready` is the head-walk gate and carries the settled escape" — but `¬drained` and the settled escape **do the same work**: a drained-and-freed entry is excluded from both. Different consumers is not a different value. Working the cases, the pointers differ in exactly one situation: **an unprocessed barrier placeholder**, which `visibility` holds (explicit barrier clause) and `retire_ready` excludes (BLK-1), the VSQ walk then re-imposing the hold via its own `executed = barrier_processed` conjunct.
So the set maintains two prefix walks, two published rows, two "do not deduplicate" warnings and a stream of carve-out prose (BLK-1, PAR-11) to keep them aligned — where one pointer plus a consumer-side barrier term would do.
**Recommendation (needs a ruling, not a rewrite):** either (a) merge to one pointer `store_visible` and have `visibility`'s consumers add the barrier term, with the equivalence proved for the no-barrier case; or (b) keep both but replace the current justification with the *only* divergence that exists (the barrier clause) and a one-line proof that they otherwise coincide. Option (b) is cheap and closes a live mis-reading risk: three sites (Block:57, §2.6:292, Parent:204) each say "near-identical" without defining the delta.

### H8 — `mb_free_count` is attributed to an invariant that does not contain it
Three Block sites say the load's MergeBuffer-slot term belongs to **§0 I1**: §3.5(a) #2:413 ("`mb_free_count` is a term of the admission conjunction — §0 I1"), §3.6:456 ("part of the load admission conjunction"), §6.4 step 1:604 ("the admission conjunction includes `mb_free_count` — §0 I1"). I1:82's conjunction is `VSQ-free ∧ (NSQ-empty ∨ …) ∧ (avail ≥ nsLsElem ∨ NSQ-slot-free)` and the same line states "**this conjunction is the VECTOR-STORE admission**". The load conjunction (`VLQ-free ∧ MergeBuffer-slot-free`) exists only at Parent §3.1 #2:144, which is also what VectorLSQ §3.1 #2:112 and MergeBuffer §2:65 cite correctly.
**Fix:** repoint the three Block cites to Parent §3.1 #2, and consider giving Block §2.6 a one-line load-admission row so the Block-level claim of "every rule needed is stated here or in a sub-block it maps" (§13) is not carried by a cite to a sibling that the Block mis-names.

### H9 — `sq_empty` is attributed to the wrong structure
Block §3.6:456 publishes `sq_empty` as "a **VLQ** `C_FF`/`C_MA`/`C_ST` wake input". `C_FF`/`C_MA`/`C_ST` are LRQ replay causes; the consumers are the LRQ's wake rows (Block §3.6:457, Parent §1.2a:46, Parent §3.4:210). One word, but §3.6 is the publication home that sweep (e) ("every row names at least one consumer") cross-walks, so the error is inside the check that is supposed to catch orphaning.
**Fix:** VLQ → LRQ at Block:456; add the consumer-structure name to sweep (e)'s pass condition (an orphan check that accepts a wrong owner still passes).

### H10 — Parent's D-Cache response routing contradicts the ruling that changed it
ADR §20 G-41 rules the load return is attributed per cflow by `cflow_hint` and states the defect explicitly: the s3 match is "**never** the ADR 0022 routing `idx` (whose per-uop value is identical for both halves of a split, which is the measured collision this ruling closes)" (Block:672; the payload is in Block §3.1:337/341). Parent W11:84 still reads "`LoadDCacheResp(idx, is_frag1, data, fault, cflow_hint)` **routed by `idx`/`is_frag1` per ADR 0022**". The field was added; the routing sentence was not updated. The TB responder's matching law lives in TestbenchInjection §4, so an implementer taking the Parent row literally rebuilds the collision the ruling removed.
**Fix:** Parent W11 → "routed by `cflow_hint` (load) / `idx` (store ack); the `idx`+`is_frag1` pair is the frozen v1 splice selector, not the load attribution key (ADR §20 G-41)".

---

## 3. Medium findings

**M1 — Parent's own field list is inconsistent with the claim about it.** Parent §3.7 #1:248 lists `state_pending_lq` fields as ending at `amo_std_done` and asserts "the **same field list** as §2's row and W18a's latch record (C1-3: **all three end at `mb_index`** — `amo_std_done` appended … at §2 and here alike)". §2:129 carries one more field (`force_virt`, C-C09 2026-10-24). So §3.7 is stale in both of its claims (the "same list" and the "end at `mb_index`" tiebreak). W18a:92 defers to §2 for the fields, so only §2 is right. Fix: add `force_virt` to §3.7 #1 and delete the "all three end at" assertion (a tiebreak clause that cannot survive an append).

**M2 — `alloc_tlb_txn` still carries the field the ruling emptied.** ADR §20 G-31 (broad reading, C-C23) rules no line index exists on the store side: every store-side request presents `is_frag1 = 0` (Block:171/173, §7:709). The callee is still declared `(tid, vsq_id, is_frag1)` at Block §3.1:330, Parent W27:105, PSQ §1.1:106, StoreUnit §1.2:126. The set is otherwise scrupulous about vestigial arguments (`predicated`/`squashed` get a dedicated Gap-1 note at Block:316; `ssid` gets "REMOVED, RULED 2026-10-07"; `boundary_pos` gets a C-B04 "vestigial … denotes nothing" note at Block:334) — and W27:105 performs exactly that reasoning for the sibling argument `tid` ("retained … and is redundant", SQ-Q18(a)) while leaving `is_frag1` unmentioned. Fix: annotate the argument as always-`0` and non-semantic, in the same form.

**M3 — `W21` is a W-row that exists to describe two other W-rows.** Parent W21:99 states of itself: "this row **adds NO third mechanism**", "the latch is W18a … the read is combinational, on the W18b surface", "**THE CARRIER IS THE PORT**", "this row is a **SEAM**, not a third edge", and it closes with the instruction that a future pass deleting it must delete it from three in-file sites "and must not be deleted on the strength of 'no child cites the row number' alone". A row that is documentation of two other rows, and whose own text anticipates its deletion, should not occupy the W-census that Gate 2 checks payload-by-payload. Recommend folding its normative content into W18b's Timing cell and retiring the row (with the census index and `test_wrow_census.py` updated together, as the row itself requires).

**M4 — `dst_initialised` is stored twice; one copy has no reader.** Block §3.5(a):427 says "**the VLQ records** whether the destination has been initialised"; the VLQ carries `entries[i].dst_initialised` (VLQ §2:74, §3.1 #2 clear-at-admission, §6/§7 references); the MergeBuffer carries the per-slot copy (MB §2:83/§2:94); Parent W22:100 rules "**the functional consumer is the MergeBuffer** … the VLQ's role on this edge is **the record** (no VLQ-side functional reader)". A replicated state bit with no reader at the second copy is exactly the class §20 G-23's clear-at-admission doctrine was written to make observable — both copies are admission-cleared, so nothing distinguishes them, and `test_dst_initialised_consumer.py` asserts only the MB side. Recommend: either drop the VLQ field (and re-word ADR §20 G-35's sentence Block quotes), or state in one line what the VLQ's copy is *for* (e.g. a squash-side check), otherwise it is dead state with a port attached.

**M5 — Line-number citations used as normative pointers are systematically stale.** The set cites peers by absolute file line, which rotates on every edit. Verified misses at HEAD:
- Block:34 — "I8 PENDING (F-56 — stated at **:89**)" → I8 is at **93**; "Gate 2 not green (stated at **:672**)" → the Gate-2 status note is at **679** (672 is the G-41 bullet).
- Block §7(c):719 — "`IdxW(N) := ceil(log2(N))` (**§2:134** …)" → the formula line is **165**; 134 is the replay-cause gloss.
- Block §7:642 — "the Q-8 report-only ±10% window, **Block:709**" → the perf-window bullet is **714**; 709 is the `g-frag1` bullet.
- Block §2.6:279 — "tripped **PSQ §3.7**'s own non-negativity assert" → `free_credits ≥ 0` lives in **PSQ §3.0**.
- Sibling widths lines cited at Block:719/821 as `RAW:37 / RAR:35 / PSQ:33 / VSQ:30 / StoreSetCL:30` → measured at HEAD ≈ 40 / ≈ 39 / 39 / 35 / ≈ 35, i.e. all four off, while the rows assert they were "re-measured per R2 BLK-07" and are now correct.
- MB:51 and VectorLSQ:166 cite "**Block :235** — the accept bound's home" for `VLoadPorts`; the `VLoadPorts` row is **Block:255** (declared the single home at Block:264). PSQ:115 cites "Block :259" for the per-tier `ORBSize` form; 259 is `free_width`, the tier rows are 208/228/285. TB:17 cites "Block :30 style" for the §-shape deviation; the deviation statement is Block:36 (30 is the C-I06 phantom-ref note).
Note the asymmetry: **section-number** cross-refs are clean (2,932/2,932 resolvable); only the numeric-line class rots. Fix: ban line-number pointers in normative text (rule: "cite `File §n`, never `File:NNN`"), and add a gate that fails on `:\d{2,4}` outside strike notes.

**M6 — I8's status sentence is contradicted by the tree.** Block:93 says "**No `pymtl3/o3-block-tests/LSQv2_*` directory exists yet**". `pymtl3/o3-block-tests/LSQv2/` **does** exist (`conftest.py`, `pytest.ini`, `test_w0_frozen_ports.py`) — and `test_w0_frozen_ports.py` is a Block-level §7 obligation (Block:671) that I8's subset check resolves only if the path convention admits a non-`<Block>` directory. Substantively I8 is still unmet and correctly labelled PENDING (230 distinct `test_*.py` names across the set; 1 exists). Fix: (a) correct the status sentence to "`LSQv2/` exists (W0 only); no `LSQv2_<Block>/` directory exists"; (b) decide whether `LSQv2/` is a permanent home for Block-level tests — §4:500 and §9:889 name only `LSQv2_<Block>/`.

**M7 — A parameter with no value and no home.** Block §3.1:344 makes `fu_real_complete`'s vector `vec[W]` where "**W = `iq_completion_port_width`, parameter, value TBD**". `iq_completion_port_width` has no §2 row (verified) — against §2:140 ("single source of every constant"), §2:213's own IQ-sourcing pattern (which *does* declare the sourcing), and I2 ("every flow-count/width constant derives from §2 parameters; no spec contains a bare numeric capacity"). Three downstream rules depend on the number: the kill-compensation drain ("one per killed LRQ entry, at the IQ completion-port width per cycle; the remainder is QUEUED"), §7's G-34 bullet:664 ("drive one `kill_cflow` naming **k > the IQ completion-port width**"), and Parent W23:101. Fix: give it a §2.3 row with a value or an explicit "configuration states it; the parity value is X" line — the set has already done this correctly for `MaxThreads` and `ROBIdxW` (S1a / MC-18 pattern), so this is an omission, not a different philosophy.

**M8 — Frozen insert-port fields with no consumer and no disposition; the out-of-scope join is vector-only.** `is_data_prefetch`, `is_signed`, `alloc_no`, `dispatch_slot`, `is_fence_store` occur **only** in the two port listings (Block §3.1:322/323, Parent W18a:92) and nowhere else in the 15 files — no reader, no vestigial note, no supersession. LoadUnit §5:263 excludes the corresponding machinery ("No bank/MSHR/WPU/**prefetch** modeling"), but Block §1's out-of-scope table does not list prefetch, and **I9:94 defines OUT as "§1's out-of-scope table ∪ each *vector* sub-block spec's own §5 list"** — so an exclusion stated in a non-vector sub-spec's §5 never joins against §1. That is a coverage-law gap in the one invariant built to make scope judgeable. Fix: extend I9's union to *every* sub-block §5; add §1 rows for prefetch/MSHR/bank-modeling; annotate the five dead arguments as v1-compatibility-carried-and-unread (the `predicated` form).

**M9 — The authority order is stated three times and leaves one conflict undecided.** Block:17, Block:305 (§3 opening) and Block:475 (§3.7) each restate "plan-set R9 > spec-set S3 > this block spec > sub-block specs; ADR 0043 … supersedes the plan-set's **vector sections**". The ranking is therefore *silent* on ADR-0043-vs-plan-set conflicts outside the vector sections — in the very clause whose purpose is to decide conflicts. §3.7 adds a fourth element ("deviations go to the plan-set §7 first") absent from the other two. Fix: one authority row in §0 with the non-vector case decided (recommend: ADR 0043 wins, being later and mechanism-specific), cited from §3 and §3.7.

**M10 — Directional wording inverted at two "above/below" pointers.** Block:55 — "The widths are defined once in §2's 'one width home' table **above**" (§2 is below §0). Block §2.6:286 — "The liveness constraint is the per-uop `PSQCredits` bound **below**" (the bound is line 276, above). Both are inside rows that insist on single-home precision, so the pointer is load-bearing. Fix: replace with section cites (`§2.2` / `§2.6 first bullet`).

**M11 — `ldWbPtr` / `ld_wb_ptr` is an undeclared spelling pair.** Block §0:68 defines the concept as `ldWbPtr`; Block:74 and six other files use `ld_wb_ptr` (7 vs 46 uses, both spellings present in the Block, RAR and LRQ files). The set *does* declare equivalents for the comparable cases (`sq_snap ≡ vsq_snap`, single home at Block:56; the three `uop_idx` spellings, Block:49), so this is an omission rather than a policy. Fix: declare one canonical and the other an alias in §0, and extend sweep (d)'s pass condition beyond the five frontier tokens.

**M12 — §3.5 subsection order is (a), (d), (b), (c).** Block:378 (a), Block:435 (d), Block:445 (b), Block:447 (c). "(d)" was inserted mid-section when ADR §20 G-5/G-39 landed, and three sites cite "§3.5(d)" as if it were last. Cheap fix: renumber or move (d) after (c).

**M13 — A table row broken by an inserted blockquote.** Block:62 (the C-E07 amendment note) sits between §0 concepts-table rows 60 (`visibility`) and 63 (`retire_ready`), splitting the markdown table. In rendered form `retire_ready` and `data_ready` leave the table. Same class: Block:80 and Block:84/86 notes inside the I-list. Fix: move amendment notes after the table/section.

**M14 — "single home" now names three different things.** The set uses it for (i) the *definition* home, (ii) the *publication* home, and (iii) "the Block-level **single home** of the `sta_done` conjunct" (Block:105) while the same sentence says "PSQ §3.8 **is the definition home**"; Parent:213 then declares "**this paragraph is the declared single home** of the zero-participation-store rule". Three files each hold "the" single home of the same rule. Fix: adopt two tokens — *definition home* and *surface home* — and require that any site using "single home" means definition.

**M15 — §6.4a/§7 record-free obligations outlive the record.** See H3's second half: Block:613, 689, 695 still carry record-free edges as live text; §2.6:293 supersedes them. Fix: re-scope the three sites to the IQ-entry residence edges that §2.6 already states.

**M17 — a phantom file reference in the section that reports unverifiable counts.** Block §7's census (Block:638, "re-verified per-row 2026-10-25") points its 23 uncited rows at `docs/reviews/o6_per_row_home_verification_2026-10-25-DRAFT.md` — **no such file exists anywhere in the repo** (verified: `find . -name "*o6_per_row*"` → empty), and the counts it accompanies (272 rows / 216 cited / 33 resolved / 23 uncited) are recomputed by no tool in the set. Sweep (g) ("every relative `*.md` **link** in this file resolves") passes with 0 hits precisely because this citation is inline backticked text, not a `](…)` link — so the dead-reference gate has a coverage hole exactly where the unverifiable numbers are. Fix: land the file or delete the cite; extend sweep (g) to backticked paths.

**M16 — One phantom reference survived the amendment that claimed to remove them.** Block:30 (C-I06) records "`ADR §2.3` (×6) re-pointed to ADR §20 … the ADR has **no §2.3**". Block:850 still opens a §8 delta row with "**§2.3's** 'independent of `PSQSize`'" twice. Because Block §2.3 exists and is the *Ports* section, the surviving token is actively misleading at HEAD. Fix: rewrite Block:850 to "ADR §20's `ORBSize` reconciliation bullet".

---

## 4. Clarity assessment (why the set is hard to use)

1. **Paragraph-per-line typography.** 893 lines hold 418 KB (mean 470 B/line, max 6.4 KB). Several single lines exceed the size of a small sub-spec's whole §3. This defeats the Read/diff/grep tooling the set's own gates rely on: Gate 4 (`applied_form_census.py`) and Gate 2 (`wrow_census.py`) both operate at line granularity, and a 6.4 KB line makes a per-row pass condition unfalsifiable in practice.
2. **Revision narrative inside normative sentences.** Counts across the 15 files: `STRUCK` 155, `DELETED` 131, `SUPERSEDED` 110, `tombstone` 71, `UnalignQueue` 84 (a structure deleted since ADR §15 R4), `has_mask` 17 (a field deleted since ADR §20). Example: Block:72's row must be read through three nested strikes to discover that the operative rule is "two ordinary cflows, each `is_frag1 = 0`". The strike-preservation habit is deliberate (anti-resurrection), but the effect is that **the normative content is a minority of the text**.
3. **Cite-then-restate.** "(cited, not restated here)" appears 52 times, yet the citing sentence usually restates the rule *and* its rationale — e.g. Block:54 restates both `sta_done` conjuncts in the same cell that says the facts are "cited, not restated". The convention cannot be checked by any existing gate (see §5, D6).
4. **Self-inflicted indirection.** "(Block §0's predicate row)" is appended to `is_before`/`is_not_before` uses 50 times set-wide, including 9 times inside Block §0 itself. The predicate is 4.9 KB and contains a struck alternative form. Recommendation: keep the definition, delete the 50 citations (a §0 pointer plus §2's width rows already pin it), and move the struck quadrant-form to the ADR.
5. **Un-unioned enumerations.** §7's census (Block:638: "272 test rows … 216 carry a home cite … 23 have neither") is prose with counts that no tool in the set recomputes; the referenced verification draft is a `_DRAFT` filename. Either make it a gate output or drop the numbers.

---

## 5. Duplication and redundant functionality (the set's main structural issue)

**D1 — the `sta_done` vacuity argument is written out 17 times.** `sta_done` appears 201 times; the full derivation ("zero cflows ⇒ both universals vacuously TRUE ⇒ a younger load retires against stale memory, unrecoverable") is re-stated with rationale at Block:53, 54, 57, 59, 60, 63, 64, 65, 89 (I4), 102 (I17), 103 (I18), 292 (§2.6), 458–459 (§3.6), 584 (§6.2 step 4), 616 (§6.4a step 5), 696–697 (§7), plus PSQ §3.4/§3.8 and Parent §3.4. Block:847 states the intent ("stated together everywhere so the §14 G-3 settled escape is not conflated with M1"). Cost: any amendment to the vacuity argument must land in ~17 places, and the set's own history shows it does not (M15/M16 are exactly the residue of prior partial passes). Recommend: definition at PSQ §3.8 + one §0 row; every other site reduces to "`sta_done` conjunct (PSQ §3.8)" — and encode that as a gate predicate (see §6).

**D2 — the five-frontier set is defined in four places.** Block §0 rows (58–64), Block I17/I18, Block §3.6 bullets (457–466), Parent §3.4 table (201–205), PSQ §3.8 bullets (283–287). Each carries its own carve-out prose (barrier clause, BLK-1, G-2, G-12, settled escape, skip term). This is where H7 (near-duplicate frontiers) and M14 (home-claim collision) both originate.

**D3 — the zero-participation-store rule is stated in full eight times.** Block:59, 102, 616, 698, 750 (twice — see D4), Parent:143/194/213, PSQ §3.8:287, VSQ §3.2 #1b, VectorLSQ §2 R2, StoreUnit §3.1a — while Parent:213 declares itself the single home.

**D4 — a duplicated row inside one table.** Block's §8 table "**ADR 0043 §12 (the Gate-2 review rulings R1–R4)**" (header at 746) contains rows R1 (748), R2 (749), and a **second** row beginning "**R2 (ADR §15) — a zero-participation load uop completes VACUOUSLY**" (750) whose subject is an ADR §15 ruling — and which is then repeated as its own row in the §15 table at 759. One table has two rows numbered R2, one of them in the wrong table and duplicated below.

**D5 — the admission conjunction has three spellings.** Block:82/67/467/612 vs Parent:143/237 vs VectorLSQ:112 differ on `head` vs `own-head` (SQ-Q12(c) form), on `≤ StoreInsertPorts` vs `≤ 2` (H1), and on whether `mb_free_count` belongs (H8). A single conjunction that §0 I1 calls *the* invariant has no canonical string in the set.

**D6 — three structurally similar park/promote mechanisms, with no stated reason they cannot share one.** NSQ (vector-store pre-STA parking, VSQ-order promotion gated on credits, per-owner heads, round-robin skip-empty — Block:67, Parent §3.6 rules 0–6), ORB (post-STA over-reserve buffer, promote-oldest/evict-youngest with a standing age exchange — Block:66, PSQ §3.6), and the LRQ's generation-side backpressure (no park at all — Block:97 I12). The Block rules out load-side NSQ/ORB twice (I12, §5) and forbids merging ORB with PSQ, but never addresses whether NSQ's park/promote walk and the ORB's promote-oldest walk are one mechanism with two admission tests. Given D1–D5, the cheapest structural win in the set would be a short §0 comparison table (park unit / trigger / order key / release event / liveness argument) for these three — it would also make the "no load-side NSQ" argument checkable rather than asserted.

**D7 — Parent's W-census paragraph restates the table it indexes.** Parent:62 enumerates all 45 rows in prose, then the table lists them again, then the same paragraph re-explains the suffix scheme twice ("there is NO bare W1 … there is NO bare W6"). The arithmetic is internally consistent (7 + 4 + 2 + 19 + 7 + 6 = 45 ✓), so this is pure redundancy plus a sync hazard the row itself flags ("keep this list and the table in sync").

**D8 — intentional but unmarked prose overlap: W18a.** Parent:92 restates Block §3.1's `insert_load`/`insert_store` tuples "verbatim — Gate 2 cross-checks them field-by-field; the cite is the pointer, the restatement is the check. C-G18's cite-only form was **reverted** 2026-10-21 for exactly this reason." That is a deliberate decision that Block §3.1 is *not* the sole contract home in fact (contra Block:307). Either record the exception next to C-G14's division-of-labour statement, or replace the restatement with the gate.

**D9 — duplicated state rather than duplicated prose.** The two concrete merge candidates found in the state tables: `dst_initialised` (M4) and the parent's `state_pending_lq` array, which is a second per-load-uop record over the same index space, with the same lifetime and the same squash clear, as the VLQ entry — the parent's stated reason is "the parent is the sole dispatch router" (Parent:41/§3.7), but `entries[i].rob_idx` and `isvec` are written by the *same* dispatch edge into the *same* structure via `enq_alloc` (W1b), so the reason does not distinguish the two. Worth one design question: can the five marks live on the VLQ entry (one record, one clear, no order-7c walk)?

---

## 6. Gate coverage gaps (why these survived the four gates)

| Gate | What it checks | What it cannot catch | Findings that slipped |
|---|---|---|---|
| Gate 1 `open_flag_census.py` | live `[g-*]`/`[GAP]` flags | rules that are stale without being flagged | H3, M16 |
| Gate 2 `wrow_census.py` | backticked identifier set equality per W-row | prose semantics of the same row; bounds written as numbers | H1, H10, M1, M2 |
| Gate 3 (per-home) | — | — | — |
| Gate 4 `applied_form_census.py` | co-occurrence of tokens across a ruling's homes | absence of a *value* difference; duplicate definitions of the same token | H7, D1–D6 |
| §7 sweeps (a)–(g) | `uop_id` keying, credit single-owner, `XIdxW` home, frontier spelling, consumer orphans, gap register, dead links | **capacity definitions outside §2**; wrong-owner consumer names; line-number pointers; **backticked (non-link) path citations**; non-vector §5 exclusions | H6, H9, M5, M8, M17 |

Four additions would have caught most of §2–§3 mechanically:
1. **Numeric-bound equality check** — for each named port/payload, all `≤ N` / formula spellings must be identical strings across the 15 files (catches H1, D5).
2. **Banned-pointer + citation-resolution check** — fail on `File:NNN` in normative text (allow it only inside strike notes and §8 history tables), and resolve *backticked* paths/§§ as well as markdown links, which is the hole M17 fell through (catches M5, M17).
3. **Out-of-scope join across every §5**, not just vector specs, with §1's table as the union operand (catches M8).
4. **A real prose-overlap tool.** Parent:82 states the need in one clause: "no tooling covers Block↔sub-block prose overlap (Gate 2 covers W-rows only)". Given D1–D6 that is now the highest-value missing gate: a sentence-level near-duplicate detector (normalized clause hash over §§0/§2/§3 of each file, reporting any rule stated verbatim in >1 home) would turn "cited, not restated" from an aspiration into an assertion.

---

## 7. What holds up (recorded because it had to be verified to know)

- **`memoryType` (§5) is fully self-consistent.** All five codes satisfy `isDeviceRegion = bit2`, `isMMIO = bit1`, `isPbmtNC = bit0 ∧ ¬bit1`, `isCacheable = (code == b000)`; every branch of `classify()` lands on a defined code; the reserved codes `011/100/110` are unreachable from every branch; the PBMT-over-PMA precedence and the PMA-non-cacheable→`memoryPbmtIo` mapping agree with the cited XS behaviour. This is the cleanest section in the set.
- **Cflow/bank geometry arithmetic closes.** `VLENB = VLEN/8`, `BankAddrW = log2(64/VLENB)` = 2/1/0 at 128/256/512, `line offset = n + VLENB·bankaddr[n]` spans exactly 64 B at every tier; `MaxFlowNum = VLEN/8`; `NsLsElemW = ceil(log2(MaxFlowNum))+1` = 5 at parity; the split law `cflows-per-(uop,line) = max bank multiplicity ≤ nsLsElem` is what makes `psLsElem ≤ nsLsElem` true, and VectorLSQ §2's natural-alignment invariant supplies the premise.
- **Sizing/liveness is coherent and re-derivable.** `PSQSize = 4·MaxFlowNum`, `ORBSize = PSQSize/4` (tier-overridden to `/2` at minimal, §20 G-46), `PSQCredits = PSQSize + ORBSize`: parity 80 ≥ 22, minimal 24 ≥ 22 — both verified; `LRQSize % free_width == 0` holds at 120/24/256/512; the "absorb one uop's over-reservation" claim is correctly demoted to a performance expectation with the counterexample (`ORBSize = 8 < MaxFlowNum = 16`) stated in three places.
- **The age-key law is right and the arithmetic checks out.** `VSQIdW = n + 2` ⇒ `m = 9` at `VSQSize = 128`, safe distance `2^(m−1) = 256 = 2·VSQSize`; the load-side `LQIdW` note correctly refuses the `2·VLQSize` shortcut at 120 (`2^7 = 256 ≠ 240`); G-33's counterexample (`is_before(0,100)` inverting at `IdxW(VLQSize)`) is consistent with the sign-of-subtraction definition; the liveness-gate-first rule (stale target resolves, never compares) is stated identically at Block:74, :150, :147, §7:650 and in RAR/LRQ.
- **§4's file map matches the tree** (15 files, all present; `VecUopEntries`/`ls_insts` are the only row-level residue, H3) and **§4:502's test-plan census is accurate** (0 of 15 `docs/block_testplan/LSQv2_*` plans exist — verified). The one citation in §7 that does *not* resolve is the `o6_per_row_home_verification…DRAFT.md` file behind the row-census counts (M17).
- **No live architect-ruling-wed item anywhere in the set.** MergeBuffer §8's five `OPEN — ARCHITECT RULING OWED` items, which the raw text suggests are open, are all struck and ruled by ADR §20 (items 9–13) — verified line by line. Every `[g-*]` id in Block carries a tombstone or a ruling cite.
- **The `is_before` direction law and the `(frontier, reference)` call convention** are stated once, completely, and every sampled use across the 14 sub-specs matches it — including the 50 sites that cite it. The mechanism is sound; only its citation density is a problem.

---

## 8. Recommended action order

1. **Correct the four implementer-facing contradictions** — H1 (credit bound), H2 (squash granularity), H4 (`kind=breaker`), H10 (response routing) — plus H9 (`sq_empty` → LRQ) and H8 (`mb_free_count` home). Each is a small text edit; none changes a mechanism.
2. **Land the external half of H3** — Block:772/854/857 in past tense *and* `IQ_Block_Spec.md:1290`'s `LsInstEntries` row. Until both move, two specs describe a table that no longer exists.
3. **Decide H5 (`MaxThreads`) and H6 (`P0Slots`)** — these need rulings, not edits: H5 because the SQ machinery is either a configuration or dead text; H6 because a capacity formula lives outside the one-source section and has a near-namesake.
4. **Rule on H7 (`visibility` vs `retire_ready`) and M4 (`dst_initialised`)** — the two real merge candidates; both are cheap to fold, and both currently carry three or more carve-out paragraphs of maintenance prose.
5. **Adopt the two citation rules and run the four §6 checks** (ban `File:NNN`, extend the out-of-scope join, add numeric-bound equality, build the prose-overlap census). Then schedule D1–D3 as one mechanical consolidation pass: `sta_done` → 2 homes, frontiers → 2 homes, zero-participation → 2 homes, admission conjunction → 1 string. That pass is where most of the set's remaining reading cost is.

**Findings:** 10 high (H1–H10), 17 medium (M1–M17), 9 duplication classes (D1–D9), plus 4 gate-coverage gaps (§6). Every claim above is cited to `file:line` and was re-checked against the text at `ebe1f3920c`; the five machine checks (§1 Method) are reproducible with plain `grep`/`awk` and the reference/link resolvers quoted in §4 and §5.

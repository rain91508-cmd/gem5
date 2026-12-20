# LSQv2 STE100 spec set — independent consolidated review

**Date:** 2026-12-19
**Scope:** the 16 spec files of `src/cpu/pyo3/docs/block_spec_cl_ste100/` (`LSQv2_*` × 15 plus `DTLBProbeCL_SubBlock_Spec.md`), read in full, plus `PROJECT_DICTIONARY.md` and `REQUIREMENTS.md` as program documents.
**Independence:** this review read no file under `docs/reviews/` (the directory was listed only to pick a non-colliding filename), and read no file of the source set `docs/block_spec_cl/LSQv2*`. Every finding below was derived from the STE100 twins alone.
**Method:** full read of all 16 files, then targeted cross-file verification of identifiers, widths, per-cycle bounds, reference targets and normative orderings. Line numbers cited are the twins' own.

---

## 1. Verdict

| Dimension | Assessment |
|---|---|
| Functional correctness of the architecture | **Sound in its core.** The ordering argument (visibility frontier + `sta_done` + RAW registration keyed on that frontier + store-side retire gate) is complete and, as far as this review could trace it, closes the store-to-load hazard without a load-side park. Two correctness-adjacent risks found (H1, H5). |
| Internal consistency | **Weak in a specific, fixable way.** 6 HIGH and 14 MEDIUM defects, almost all of the form "two files state the same fact differently". The mechanism set is not wrong; the statements about it disagree. |
| Clarity | **Good at the mechanism level, poor at the cross-file level.** Each file's §3 is precise and testable. Cross-file facts (per-cycle bounds, carriers, admission conjunctions, drain order) are restated in several homes and drift. |
| Self-containment | **Mostly achieved, with a real residue.** 2 dangling references (M1), a reference registry that omits 7 cited neighbours (M14), and one invariant (I8) that cannot be satisfied by this set (M13). |
| Hardware-implementation friendliness | **Mixed.** The widths, parameterisation and credit arithmetic are exemplary. The combinational structures (7 frontier folds over 128 entries, 4×56-entry RAW CAM + oldest-select, 3×64-entry forward CAM youngest-select) and the 1-call-per-interface discipline are not. |
| Performance / area headroom | **Substantial, and concentrated in three places:** the 1-beat/cycle store drain against a 22-credit/cycle reservation rate, the RAW/RAR registration capacity against vector cflow counts, and the unbounded single-cycle prefix folds. |

**Overall:** this is a specification an implementation team can build from, but not one they can build from without adjudication. The defects are concentrated in the "seams" between files, which is exactly where an implementer has no single authority to consult.

---

## 2. HIGH findings

### H1 — The `sta_done` born-clean guarantee (I20) is not structural for parked stores

**Where:** Block §0 `sta_done` row (line 31) and I20 (line 92); PSQ §2 `sta_done` row (line 102) and §3.0 (line 166); Parent §3.1 #2 (line 170) and §3.6 rule 2 (line 271); VSQ §3.1 #1 (line 118).

Block §0 states that `reserve_credits` "clears it at the admission edge: the accept resets `sta_done[vsq_id] = 0`. So a recycled VSQ id is born with `sta_done = 0`, whatever free path its previous occupant took." I20 goes further and makes this a set-wide doctrine: "Every per-occupancy field is written at its admission or alloc edge, or cleared there. No per-occupancy field is left to an exit path… Free/dealloc-clear does not stand. That form depends on an enumerated set of exit paths reaching the clearer."

But a **parked** store takes its credits at the NSQ promotion edge, not at dispatch (Parent §3.6 rule 2: "Credits are taken at the promotion edge through `reserve_credits`"; Parent §3.1 #2: "A parked holder takes `0`"). The VSQ entry is nevertheless allocated at dispatch (W1a `enq_alloc`, VSQ §3.1 #1). So for a parked store the PSQ-side per-`(tid, vsq_id)` records — `sta_done`, `nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `replay_freed` — are **not** cleared at the entry's admission edge. They are cleared only by the exit-path clearer that PSQ §2 lists as "at key free" (and by replay-free / `redirect_clean`).

That is precisely the form I20 rejects. The whole `sta_done` mechanism exists to close the pre-STA vacuity hole (Block §0 `sta_done` row: "Without the admission-edge clear, the id is born 1 on its second and every later occupant, and the pre-STA hole reopens on each one"). Today the hole is masked because "key free" happens to fire on every free path. One unenumerated free path reopens it, and I20's own text says such enumeration is not a structural guarantee.

**Fix:** clear the whole per-`(tid, vsq_id)` record at the VSQ `enq_alloc` edge, independent of credit reservation. Concretely: give the PSQ a listener on W1a (`alloc_key(tid, vsq_id)`) that clears `sta_done`, `nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt` and `replay_freed`; `reserve_credits` then only decrements the counter and advances `psq_resv_ptr`. This also makes I20's claim literally true for every field in that table.

### H2 — Cross-line scalar store: arrival order and link/drain order are specified both ways

**Where (says high line is the head, drains first):** Block §0 "Cross-line scalar store" row (line 48): "the high side's cflow is the link head, and the low side's cflow follows. The ordinary per-VSQ drain issues them in that order." PSQ §3.1 (line 190): "A cross-line scalar store links in reverse arrival order by prepend. The low line lands first, and the high line lands second as `link_head`. Drain walks the VSQ chain from `link_head` (high line, then low line)."

**Where (says low line is the head, drains first):** PSQ §0 (line 29): "The drain order is the VSQ link-list order, and the low side is the link head." StoreUnit §3.6 #2 (line 219): "The high line arrives first and the low line prepends as `link_head`. The pair drains low line first." Parent §5 (line 345): "The cflows link with the low line as the head. The issuing pass presents the high line first… The pair drains low line first." VSQ §2 `link_head` row (line 101): "low line first for cross-line scalar". TestbenchInjection §0 (line 33): "The low line comes first, because the low side is the link head. The issuing pass presents the high line first."

The two groups disagree on **both** the arrival order (low-first vs high-first) and the resulting `link_head`. Four files say low-first, two say high-first. The drain order of a store's two lines is architecturally invisible for two different lines, so this is unlikely to be a correctness bug — but `link_head` is load-bearing in three other places (PSQ §3.5's cursor follow-validation, PSQ §3.5's ordered-uop link order, and StoreUnit §3.4 #2's "under prepend, the first-byte entry is the chain tail"), so an implementer cannot pick one and be safe.

**Fix:** pick one and state it in exactly one home. Recommend: StoreUnit §3.6 owns the arrival order (it is the STA that issues the two `translate_req`s); PSQ §3.1 owns the prepend rule; Block §0, Parent §5, PSQ §0, VSQ §2 and TestbenchInjection §0 cite, not restate.

### H3 — `mark_store_addr_ready` is specified as up to 4 calls per cycle on one interface, contradicting I5

**Where:** StoreSetCL §0 (line 31): "Every interface takes at most one call per cycle, with `det = 1`, **except `mark_store_addr_ready`** (§1.1)." StoreSetCL §1.1 (line 53): "Per-cycle bound: at most `(storeAddrPorts + VStoreAddrPorts) + DeferredFirePorts` calls per cycle (Block §2.3). At parity this equals 4." Block §2.3 `DependentBroadcastWidth` (line 252) endorses the same 4-per-cycle firing.

Block §0 I5 (line 62) is unconditional: "Multi-call is forbidden… A multi-call case is never resolved by repeated calls on one interface." Block §9 (line 742) is explicit that no exception exists: "≤ 1 call for each interface in each cycle (§0 I5). Multi-call is forbidden. **No I5 carve-out exists**: consolidate into one call, or use multiple interfaces."

The set is internally inconsistent about whether I5 has a carve-out. Note that the sibling edges do it correctly: `write_addr` resolves the same 3-wide need with "one port per STA lane" (PSQ §3.1: "The STA ports are producer-dedicated, one port per STA lane"), and `store_addr_writeback` resolves its 4-wide need with "≤ `P0Slots` slots per call, 1 call" (RAW §1.1).

**Fix:** change `mark_store_addr_ready` to one call per cycle carrying a `≤ 4`-entry payload `(tid, [(tid, vsq_id)])`, or to one port per firing lane. Then delete the StoreSetCL §0 exception and the Block §2.3 sentence that ties `DependentBroadcastWidth` to a *call* count rather than an entry count.

### H4 — The retire path's per-cycle call bound is inconsistent and breaks I5 at `commitWidth > 1`

**Where:** Block §3.1 `commit_loads` / `commit_stores` row (line 359): bound "1/cycle/thread". Parent §1.2b W12 (line 94): "The retire walk fires once per retiring head instruction, at most commit width per cycle. `set_can_wb` is one vector call per cycle." VSQ §1.1 `retire_walk` (line 40): "≤ commit width per cycle, one per retiring head instruction". VSQ §1.2 `set_can_wb` (line 54): "1 vec call per `retire_walk` firing (up to commit width per cycle)". PSQ §1.1 `set_can_wb` (line 59): "One vec call per `retire_walk` firing… Up to commit-width vec calls per cycle in a multi-head cycle."

Block §2 (line 168) says `commitWidth` is configurable and "the current CL model's 1 is one instantiation, not the architecture's bound". So at `commitWidth = 2` the VSQ would issue two `retire_walk` calls and two `set_can_wb` calls per cycle on one interface each — an I5 violation — while W12 and Block §3.1 assert one call per cycle. At `commitWidth = 1` the statements coincide, which is why the contradiction has survived.

**Fix:** state the bound as one call per cycle per interface carrying up to `commitWidth × uopNum_max` entries, and derive the `set_can_wb` payload width from that. Update Block §3.1, W12, VSQ §1.1/§1.2 and PSQ §1.1 together.

### H5 — The vector ordering gate's stage is stated in two incompatible places

**Where (gate holds generation, i.e. before s0b):** LoadUnit §3.1a #3 (line 147): "(ii) Section 3.3's per-uop ordering gate holds the uop's whole cflow generation until clear." Block §6.4 step 3 (line 688): "The uop's whole cflow generation is held until the gate passes." VectorLSQ §3.2 #2 (line 133): "The uop's whole cflow generation holds until the gate passes (Block §6.4 step 3)."

**Where (gate is at s2, after generation and translation):** LoadUnit §3.3 (line 186) is titled "s2 — per-uop ordering gate and query bundle", and §1.0's stage table (line 47) puts the gate at s2. LoadUnit §3.3 #1's gate-hit behaviour is "skips query bundle and PA read".

The two readings differ materially. Under the s0a reading, a `C_ST`/`C_SO`/`C_MA`-held vector uop consumes no LRQ entry, no `translate_req`, no `tlb_txn` slot and no DTLB port while it waits. Under the s2 reading, every cflow has already been born into the LRQ, translated, and — for a `C_ST` wait that can last until the ROB head — holds an LRQ entry and a DTLB transaction for the whole wait. The second reading also makes LoadUnit §3.1a #3's "holds the uop's whole cflow generation" false.

There is a third possibility the text does not exclude: the gate is evaluated once per uop at s0a for vectors and at s2 for scalars/re-issues. Nothing states that, and §3.3 #1 says "Evaluated once per uop", which fits the s0a reading but not the s2 placement.

**Fix:** decide the vector gate stage, state it once in LoadUnit §3.1a, and have §3.3 #1 and §1.0's stage table cite it. If the gate stays at s2, delete the "holds cflow generation" language from LoadUnit §3.1a #3, Block §6.4 step 3 and VectorLSQ §3.2 #2, and state the LRQ/DTLB occupancy cost of a held uop explicitly.

### H6 — No W-row routes the PSQ deferred-fire `mark_store_addr_ready`

**Where:** PSQ §3.9 (line 332): "The StoreSet addr-ready mark lands on the same edge when the fire completes the uop's translated set." StoreUnit §3.2 #1c (line 160): "When no STA landing completes the set, PSQ §3.9's retry-success edge or re-STA carries the duty." StoreSetCL §1.1 (line 53) counts the deferred fire in the per-cycle bound: "2 scalar STA, 1 vector STA, and 1 PSQ §3.9 deferred fire."

But Parent §1.2b's only row naming `mark_store_addr_ready` is W4 (line 85): "STA s1 → RAW, PSQ, StoreSetCL". W4b (line 107) is "PSQ → RAW, `store_addr_writeback`, site 3 only". W4a is the DTLB re-issue. No row carries PSQ → StoreSetCL. StoreSetCL §1.1's Caller column names StoreUnit only. The wiring table claims to be the complete internal wiring census ("Two parent-internal calls carry no W-row by design. The calls are `replay_kill` and `set_barrier_processed`"), so a third undeclared edge exists.

**Fix:** add the row (e.g. `W4c | PSQ → StoreSetCL | mark_store_addr_ready(tid, vsq_id) | fired at the §3.9 fresh-result edge when the fire completes the uop's translated set; shares the W4 per-cycle bound`), and update StoreSetCL §1.1's Caller column.

---

## 3. MEDIUM findings

**M1 — Two dangling references, both of which the coverage ledger claims were removed.**
PSQ §3.6 (L3) cites "(Block §7)"; Block has §0–§6 and §9 only. RAW §5 cites "the folded-key collisions (§6)"; RAW has §0–§5 only. The ledger asserts both were dropped (`COVERAGE_LEDGER.md` line 3771: "The row's Block §7 register cite is dropped: the twin set's Block has no §7"; line 3342: 'The "(§6)" golden-vector pointer is dropped'). The ledger and the twins disagree, so the ledger cannot be used as evidence of reference integrity.

**M2 — Parent §1.2a read-mesh row numbers are duplicated and one is missing.** The rows are numbered `1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 15, 16, 17, 18, 19` (lines 43–65). Row 3 is absent; rows 15–19 appear twice with different content (`psq_cmt_ptr` / `psq_resv_ptr` / `sc_verdict_pending` / `nc_sc_held_dests` / `mb_free_count` versus `rar_full` / `raw_full` / `stale_count` / `vsq_free` / `lq_free_edge`). Parent §2 cites "§1.2a row 1", so the numbering is a live reference target. Renumber to a single sequence, or drop the numbers and reference by datum name.

**M3 — The liveness-gate target-bit reads are absent from the read mesh and from the producers' read surfaces.** Four sites require a cross-child combinational read of another queue's per-entry validity bits: LRQ §3.2 (line 153, `block_ref` → VSQ `allocated`/`marked`), StoreSetCL §3.1 #3 (line 105, `ss_dep.sq_idx` → VSQ `allocated`), LoadUnit §3.3 #1 (line 189, `block_ref` → VSQ `allocated`/`marked`), RAR §3.3 #4 (line 120, VLQ entry `allocated`). VSQ §1.3 (line 66) lists only "RAW, VectorLSQ, StoreUnit" as entry-field consumers, and Parent §1.2a has no row for a VSQ-entry or VLQ-entry bit read. Parent §1.2a states "The mesh covers cross-child reads"; these four are cross-child reads outside it. This is also a hardware cost that is currently invisible: a fan-out of `VSQSize` validity bits to three consumers.

**M4 — `bc_free_sq_entries` is called an upper bound but is not one.** Block §3.1 (line 379): "`bc_free_sq_entries` is an upper bound on the count of further scalar stores admissible." Parent §2 (line 148): "The tight count is `min(VSQ_free[tid], ⌊free_credits_global/2⌋)`. The published figure is the looser minimum." TestbenchInjection §4 #10 (line 195) makes it explicit: "At `free_credits_global = 1` the published value is 1. A scalar store still refuses there." A value of 1 published against 0 admissible is not an upper bound. Either publish the tight count, or restate the contract as "an early-indication gate that may over-report by up to ⌊free_credits/2⌋".

**M5 — VA-probe group widths contradict the translate-request census.** Block §3.1 (line 370) and DTLBProbeCL §1.1 (line 40) size the LQ VA-probe group at `DcacheReadPorts` (3) and the SQ group at `storeAddrPorts` (2). But the store side issues up to `storeAddrPorts + VStoreAddrPorts` = 3 `translate_req` per cycle plus the entry-driven re-translation (DTLBProbeCL §1.1's census, lines 44–50), and every accepted `translate_req` also issues a speculative probe (DTLBProbeCL §3.1 step 3, line 110). The SQ probe group therefore needs 4 lanes, not 2; the LQ group needs 4 when the entry-driven re-translation is load-side. Either widen the groups or state that the probe is issued only on a subset of the census (and which).

**M6 — An `epoch` field exists on `dtlb_resp` while the set asserts none exists.** DTLBProbeCL §1.3 (line 67) declares `dtlb_resp(tag, paddr, fault, miss, epoch: int = 0, tlb_hint)`. DTLBProbeCL §1.6 (line 90) says "No era field exists. No epoch field exists on either port." Block §3.3 (line 398) says "No epoch stamp rides the response", Block §3.6's `tlb_walk_done` split (line 504) says "No epoch level exists", DTLBProbeCL §3.5 (line 164) says "No epoch counter exists", and TestbenchInjection §4 #3 (line 150) says "Tests assert that no response carries an `epoch` field". The freshness argument of the whole TLBI design is "structural, no stamp exists to compare". At the MMU boundary a stamp does exist. Either delete `epoch` from `dtlb_resp`, or state that it is carried and never read, and adjust the "no stamp exists" argument to "no stamp is read".

**M7 — The MergeBuffer fault-record table has no Block §2.2 row and is missing from the published admission conjunction.** MergeBuffer §2 (line 90) sizes `instr_fault_state` at depth `VLQSize`, and VectorLSQ §3.1 #2 (line 123) makes "at sibling 0 a MergeBuffer fault record" a load-admission term. Block §2.2's capacity table has no row for it, Block §2.6 has no constraint for it, and the published load admission conjunction — Parent §3.1 #2 (line 174: "The load gate is `VLQ-free ∧ MergeBuffer-slot-free`") and Block §3.5(a) #2 (line 443) — omits it. The mechanism exists (`alloc_slot` returns `¬ok`), but the conjunction that three files publish is incomplete, and Block §2's claim to be "the single source of every constant this set reads" is false for this table.

**M8 — Two carriers for the scalar ordering marks, no precedence rule.** Parent §3.7 #3 (line 293): "LoadUnit §3.3 #1's gate reads `sq_snap`, `ss_dep`, `aq_class`, `strictly_ordered`, and `pc`. The gate serves the scalar path and the vector path alike." LoadUnit §3.3 #1 (line 186): "Vector marks … read from Parent's `lq_idx`-keyed pending table (not `VecLSQUop`). **Scalar marks ride `execute_load`** (§1.1)." Block §3.1's v2 `execute_load` payload (line 352) carries `sq_snap` and `ss_dep`, and the pending table is latched for every `insert_load`. Which source wins on a mismatch is unstated.

**M9 — The IO/device post-commit fault is described as both a trap and a non-retroactive record.** Block §0 I11 (line 69): "If the load faults, the fault trap overwrites the speculative trap entry. The interrupt stays latched." Block §3.8 (line 535): "This output is the only disposition of a post-commit external fault in the set. No mechanism in the set faults an already-committed instruction retroactively." LoadUnit §3.4 row 6 (line 214) emits the `device_load` async record. The instruction has already retired at the s1 diversion (Parent §3.3), so a trap on it would be retroactive. Pick one and delete the other.

**M10 — MergeBuffer §2's area table contradicts its own prose.** The prose (line 97) says "Completion record = 21 / 19 bits" and enumerates `uop_idx` 3 + `entry_id` 9/7 + `dest_vec_reg` 7 + `squashed` 1 + `dest_alias_old` 1 = 21/19. The table (line 103) says "20 / 18" and the 11,261-bit total is computed with 20. The same paragraph counts `fault_elem` as 7 bits while §2's field table (line 89) declares it "`VlmaxW` wide", and Block §2 (line 149) defines `VlmaxW = IdxW(VLMAX) + 1 = 8`. The completion record's `vl_new` field appears in neither total nor in the "symbolic fields … stay outside these totals" list (line 109). The totals are the only area numbers in the set, so they should be exact.

**M11 — W19's callee is spelled three ways.** Parent §1.2b W19 (line 103) reads "StoreUnit → Parent". VSQ §1.1 (line 46) reads "StoreUnit (Parent §1.2b W19, sole store-side producer)". PSQ §1.1 (line 63) reads "Parent §1.2b W19 (`StoreUnit → VSQ`, and the PSQ for the zero-participation credit release)" and declares the PSQ "the second listener". The W19 row itself does not mention the PSQ listener, so the table that claims to be the wiring census omits one of the edge's two callees.

**M12 — RAR's VLQ-space bound is strict where Block §0 I19 rules it must be non-strict.** RAR §3.3 (line 124): "the maximum over live RAR registrations of (`lq_idx` − `ld_wb_ptr`) is **less than** `VLQSize / NumEnabledThreads`. The strict form is safe. The span reaches at most the partition depth minus one." Block §0 I19 (line 91): "The assert's form is the non-strict form. A load that dispatches with the ring full gives span exactly `VSQSize`, so the strict form is false at a legal state." At `VLQSize = 120` a registration taken when the ring is full gives span exactly 120, and RAR's assert fires at a legal state.

**M13 — Block §0 I8 cannot be satisfied by this set.** I8 (line 64) requires "Every sub-block spec §6 names real test files under `pymtl3/o3-block-tests/LSQv2_<Block>/`". The STE100 set has no §6 in any twin by design (`REQUIREMENTS.md` Q2 (c): "no test sections in the twins"; test obligations live in `COVERAGE_LEDGER.md`). I8's own text acknowledges the on-disk state, but not that the section it points at does not exist. Restate I8 as a ledger obligation, or accept it as a source-set invariant that the twins do not carry.

**M14 — The out-of-set short-name registry is incomplete.** `REQUIREMENTS.md` §References lists "Commit, IQ, ROB, MMU, ReadOperand, WriteBack" as the documents outside the 16 that use the short-name form. The twins also cite `L1DCache` (§1.17, §3.9, I9/P4), `PL2` (§3.9), `PhysRegFile` (§2, §4.2, §7), `Rename` (§3.4), `Scoreboard` (§3.3), `FUPool`, and `DTLB`/`MMU §1.2/§1.9/§3.5/§3.8/§3.11`. A reader applying the stated resolution rule cannot resolve seven of them.

---

## 4. LOW findings

- **L1** Parent §1.2b skips W30 with no tombstone (60 rows, W1a…W48 minus W30). No file references W30, so this is cosmetic, but `REQUIREMENTS.md` requires a removal record.
- **L2** `TlbHintW = max(IdxW(LRQSize), TLBTxnN)` (Block §2, line 160) spends 7 bits on every store `translate_req`/`translate_result` while the store side needs only `TLBTxnN` = 4. Three bits × 7 lanes of wasted wire.
- **L3** The LRQ FreeList's `alloc_width = MaxFlowNum` (16) against a real generation union bound of `LoadPorts + 1` = 4, or 7 with cross-line splits (LQSupport §1.1, line 44). The declared width sizes the `do_allocate` request list, not an occurrence, but a 16-wide preview/confirm network for a 7-wide reality is over-provisioned.
- **L4** `state_coalesce[(tid, entry_id, uop_idx)]` (LoadUnit §2, line 132) is "bounded by per-thread VLQ partition depth with no accept stall" — 120 entries holding operands, coalesce cursor, computed cflow set and the `uop_early_fired` bit. The real occupancy of the operand/cursor half is the number of uops in the coalesce window, which under `VLoadPorts = 1` and `FlowIssueRate = 1` is a handful. Only the `uop_early_fired` bit needs the long lifetime, and the MergeBuffer slot already exists per uop. Splitting the record would remove most of the table.
- **L5** The load side keeps `is_frag1` as a fragment-splice selector (Block §2, line 172; LoadUnit §3.1 #2) while Block §0 (line 48) says "The high side is a real cflow, not a pipeline splice." Both statements are about the load side's two-cflow split. Reconcile the vocabulary.
- **L6** `l1_data` rides `translate_result` with no consumer (Block §3.1 line 356, DTLBProbeCL §1.6 line 87: "reserved"). At 64 bits × `DTLBPorts` responses this is a dead field on a timing-critical port.

---

## 5. Hardware-implementation friendliness

### 5.1 What is well done

- **One width home.** Block §2's width table with symbolic `IdxW(...)` formulas, and the discipline that no sub-block declares a local width, is the right structure. Verified: no twin opens with a local `XIdxW = ceil(log2(...))` line.
- **Credit arithmetic.** The five-mutator closed list (PSQ §3.0), the two-branch cancel return keyed on `sta_nsLsElem` written (PSQ §3.7), and the conservation identity `free_credits + outstanding = PSQCredits` are exact and checkable. The dispatch-bundle bound `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` (Block §2.6) is a genuinely good catch of a real overdraft, and the minimal-tier `ORBSize` override exists precisely to satisfy it.
- **Age keys.** The `(n+2)`-bit extended key with sign-of-subtraction comparison, the explicit safe distance `2^(m−1)`, the depth-120 note (`2^(m−1) = 256 ≠ 240`), and the liveness gate are correct and unusually careful. The non-strict assert form (I19) is right.
- **Free-list primitive.** LQSupport §1.1's monotone extended counters, two-phase preview/confirm, `free_width` drain with `size % free_width == 0`, and FL-1/FL-2 are clean and reusable.
- **Failure modes are named.** "A credit exists if and only if a slot is free", "A marked entry never holds a frontier", "squash ∩ canWB = ∅" are the kind of invariants that make a design verifiable.

### 5.2 Where an implementation will struggle

| Structure | Concern | Evidence |
|---|---|---|
| PSQ frontier folds | Seven prefix folds (six frontiers + `psq_cmt_ptr`) over up to `VSQSize` = 128 entries, each entry's fact derived from owner-filtered reads of the shared 64-entry cflow array. The walk "examines at most `VSQSize` entries per cycle" (PSQ §3.8, line 307; Block §9, line 745). A 128-deep priority/prefix chain, seven times, in one cycle. | PSQ §3.8, Block §0 "VSQ-id frontiers" row |
| RAW P1 | 4 contributors × 56 entries of (24-bit key CAM + 64-bit mask CAM) compared in parallel, then an oldest-wins selection over 4 × 56 candidates by wrap-aware `rob_idx` with `uop_idx` tie-break, all at P1 (one cycle). | RAW §3.3 #2 (line 141), §2 (line 101) |
| PSQ forward CAM | 3 lanes × 64 entries × (line PA compare + 64-bit bitmap overlap), then a youngest-match over VSQ-id age per lane, response registered. | PSQ §3.3 (line 228), §1.1 (line 58) |
| RAR CAM | 4 read ports (3 query + 1 release) over 96 entries of a 16-bit hashed key, each lane scanning in its presentation cycle with no staging. | RAR §3.2 (line 101), §3.4 (line 132), §5 (line 181) |
| LRQ selection | Per bank (`lrq_idx mod LoadPorts`), 40 entries scanned, per-thread oldest by `lq_idx`, then cross-thread round-robin, plus a stale-class preemption bit — three banks in parallel every cycle. | LRQ §3.3 (line 169) |
| Store drain | `DcacheWritePorts = 1` for the whole LSQ across all threads; per-thread cursors arbitrate round-robin for one slot. A data-not-arrived head stalls its whole thread. | PSQ §3.5 (lines 261, 263), Block §2.3 (line 254) |
| Vector STA | One vector-STA pipeline at `FlowIssueRate = 1`, so a uop occupies the pipeline for `psLsElem` cycles (up to 16). `VStoreAddrPorts = 1`. | StoreUnit §3.1a (line 142), §3.7 (line 231) |
| Vector LDU | Same on the load side: one coalesce pipeline at 1 cflow/cycle, plus a 4-source s0/s0b arbitration with a preemption counter. | LoadUnit §1.0 (line 50), §3.1a (line 147) |
| Pending table | `state_pending_lq[tid][lq_idx]` — 120 entries × 8 fields, read combinationally by LoadUnit s0/s2 and StoreUnit, cleared by a full-array walk at squash. | Parent §2 (line 151), §3.2 order 7c (line 200) |

The single most consequential structural fact is that **the store drain is 1 beat per cycle for the entire block while dispatch can reserve up to 22 credits per cycle** (§6.1 below).

---

## 6. Performance and hardware-cost recommendations

### 6.1 Raise the store drain rate, or decouple credit return from drain (highest impact)

At parity: `DcacheWritePorts = 1`; credits return one per cflow accept-pop (PSQ §3.0 mutator 3); a dispatch bundle can reserve up to `MaxFlowNum + 2·(StoreInsertPorts−1)` = 22 credits (Block §2.6). The over-reservation release at STA returns `nsLsElem − psLsElem`, which is 0 for a maximal vector store uop. So the sustained store cflow rate is **1 per cycle** against a reservation rate up to 22 per cycle, and a full `PSQSize = 64` takes 64 cycles to drain. Every downstream structure inherits this: NSQ promotion is paced by credit return (Parent §3.6 rule 6), so the NSQ parks almost everything under any vector store load; a 16-cflow uop occupies its STA pipeline 16 cycles (StoreUnit §3.7) and its drain 16 cycles (Block §2.3, "That cost is accepted").

Recommendations, in order of payoff:
1. Raise `DcacheWritePorts` to 2–4 and let one VSQ entry issue up to K beats per cycle (the outstanding-beat table already bounds concurrency independently of K — Block §2.3 says so explicitly). Cost: K D-Cache write ports plus K response slots.
2. Allow two cflows of *different lines* of the same VSQ entry to issue in the same cycle; keep the link-list order only for same-line pairs. This needs a per-line conflict check in the cursor, which the `bank_map`/`byte_present` state already supports.
3. If the D-Cache port count is fixed, return credits at **retire** rather than at **drain-pop** for the *credit* counter only, keeping the slot free at pop. This breaks "a credit exists if and only if a slot is free" (Block §6.6) and would need a separate "credit" and "slot" accounting pair plus a proof that the two cannot diverge into an admission hole. Worth evaluating only if (1) and (2) are unavailable.

### 6.2 Size RAW and RAR for vector cflow counts, not for one uop

`RAWSize = 56` and `RARSize = 96`, against `LRQSize = 120` and a per-uop registration count of up to `MaxFlowNum` = 16 (RAW §3.1 #1: "A vector uop with N cflows makes up to N registrations"). The stated floor `RAWSize ≥ MaxFlowNum` (Block §2.6) covers exactly one uop. With `MergeBufferSize = 16` in-flight vector load uops, the registration demand is up to 256, so a vector-load burst behind any invisible older store will Nack into `C_RAW`/`C_RAR` replay churn. Worse, the invisibility can be caused by a single credit-starved store parked in the NSQ: its `sta_done = 0` holds the visibility frontier, which holds every younger load's RAW registration (RAW §3.1 #1), which fills RAW, which replays the loads.

Recommendations:
1. Raise `RAWSize` toward `LRQSize` (or at least to `MergeBufferSize × MaxFlowNum / 2`), and state the floor as a function of the in-flight vector-load uop bound rather than of one uop.
2. Make the RAW registration **per uop with a per-cflow byte mask** rather than per cflow: one CAM entry per uop carrying the union of its cflows' line keys, or one entry per (uop, line) instead of per cflow. The nuke is instruction-granular anyway (RAW §3.4), so per-cflow granularity buys nothing at the output.
3. Add a cheap pre-filter so a load does not register against a store that is pre-STA *and* whose NSQ park is the only reason it is invisible — this needs a new mechanism and is probably not worth it; (1) and (2) are.

### 6.3 Bound the frontier folds

PSQ §3.8's walk may advance up to `VSQSize` = 128 entries in one cycle, seven folds deep. The frontiers are monotone by construction, so a bounded advance is a pure latency change, not a correctness change.

Recommendations:
1. Store the six frontiers as pointers and advance each by at most N entries per cycle (N = 4 or 8), with the resume state being the pointer itself — which §3.8 already describes ("The resume state is the pointer itself. The next cycle's walk starts at the published pointer"). Make the bound explicit and add it to Block §9's prefix-walk row.
2. Compute the six folds from one shared ready mask with a single priority-encoded prefix network and six tap points, rather than seven independent chains. The mask already exists ("The facts are computed once per entry per cycle, into a shared ready mask. Seven folds read the mask's bit-planes", PSQ §3.8).
3. Register the per-entry facts one cycle ahead of the fold (the spec already says `retire_ready` "registers one cycle behind the facts", PSQ §4), and apply the same to all six for uniformity.

### 6.4 Restructure the RAW P1 selection

P1 does 4 × 56 CAM compares plus a 4 × 56 oldest-wins scan by wrap-aware `rob_idx` with an `uop_idx` tie-break, in one cycle. Two cheap improvements:
1. Do the oldest-select **per contributor** first (56-entry, one comparator tree) and then a 4-way merge. Same result, shallower logic.
2. Replace the wrap-aware `rob_idx` comparator with a precomputed per-entry age rank (a small monotone counter written at registration and re-based at squash). The rank makes the selection a plain integer minimum.

### 6.5 Reduce the mask CAM to a register array

`LqMaskModule` is a second CAM (64-bit × 56 entries × 4 ports) alongside the 24-bit key CAM (LQSupport §1.3). The overlap test is `(query_mask & entry_mask) != 0` — a plain AND over a register array, not an associative search. Keeping the mask in the entry's own flops and doing the AND in the P1 logic removes one CAM. Same argument applies to the PSQ forward key's 64-bit `byte_present` bitmap: it is compared against a query, so it can be a register array plus AND, with only the line PA in the CAM.

### 6.6 Trim the per-uop record tables

The set currently keeps, per in-flight load uop: a VLQ entry, a parent pending-table record (8 fields), a LoadUnit `state_coalesce` record (operands + cursor + cflow set + early-fired bit), a MergeBuffer slot, an LRQ entry per cflow, a RAR entry per cflow and a RAW entry per cflow. Per in-flight store uop: a VSQ entry, an NSQ holder, a PSQ per-`(tid,vsq_id)` record set (6 fields), a PSQ entry per cflow, a `vstd` record and a `fault_latch` record.

Recommendations:
1. Merge the parent's pending-table record into the VLQ entry. The pending table is keyed by `lq_idx` and its lifetime is the VLQ entry's lifetime (Parent §3.7 #1), so it is a second copy of the same index. The only reason it is separate is that the parent owns it — an ownership decision, not a hardware one.
2. Split `state_coalesce` as described in L4: keep the operands/cursor in a small window-sized table and move `uop_early_fired` into the MergeBuffer slot, which already exists per uop and already has the right lifetime.
3. Merge `fault_latch[(tid, vsq_id)]` into the VSQ entry's `fault` field. The VSQ entry already carries `fault` (VSQ §2, line 105) and StoreUnit already writes it via `set_executed`'s fault leg; the separate latch exists only because the STA needs to fold the minimum `elem` before the uop's last cflow lands. Keep the fold, drop the table, by accumulating into the VSQ entry through a single-writer rule.

### 6.7 Lower-risk micro-optimisations

- Return the `l1_data` field to a real consumer or delete it (L6): 64 bits × 7 lanes on `translate_result`.
- Narrow the store-side `tlb_hint` to `TLBTxnN` (L2): 3 bits × 7 lanes on both request and response.
- Size the LRQ FreeList preview/confirm network to `LoadPorts + 1` (L3) instead of `MaxFlowNum`.
- Set `DTLBPorts`'s seventh lane to be shared by load-side and store-side entry-driven re-translation only if the census is re-derived; today the census counts one entry-driven requester total, but DTLBProbeCL §1.1 says it "rides the group of its own side", which makes the LQ and SQ groups 4 wide (M5). Fixing M5 also fixes the probe-group width.

---

## 7. What this set gets right (and should not be changed)

- The **visibility condition** as a single predicate covering the TLB-miss store, the replay-limbo store, the stale store and the check-pending store, with `sta_done` closing the empty-set vacuity — this is the strongest idea in the design and it is stated with its failure mode spelled out (Block §0 `sta_done` row, I18).
- The **program-order hold instead of a load park**: a load that completed ahead of an invisible store is repaired by a RAW nuke, and the store-side retire gate produces the hold. This removes an entire class of load-side deadlock.
- **`squash ∩ canWB = ∅`** and the mark-and-drain squash with forward-only allocation. The "logical death is instantaneous, physical release is not" discipline is stated consistently and its consequences (credits move with slots, no admission gate waits on a free) are followed through.
- The **RAW matched-delay pair** (`num_w_delay = 2` with a 3-stage pipeline) with the same-pass P0 bypass closing the N/N+2 window (RAW §4). This is a real timing-closure argument, correctly stated as a pair.
- The **LRQ-full squash-breaker** as an explicit liveness escape with a closed victim-class list and a single-shot latch (LRQ §3.9). Most designs leave this implicit.
- The **replay search with youngest-first victim selection, a `¬canWB` filter, and the `psq_cmt_ptr` floor** (PSQ §3.1), replacing an over-reserve buffer array with five named mechanisms and a liveness argument (PSQ §3.6).
- The **STE100 discipline itself**: 25-word sentences, one term per concept, no provenance, no history. The set is far more implementable than a spec that carries its own decision history. The dictionary (172 lines, 151 terms) is complete for the concepts it registers.

---

## 8. Suggested adjudication order

1. **H1** — the `sta_done` born-clean hole for parked stores. This is the only finding with a plausible path to a silent wrong-answer.
2. **H5** — the vector ordering-gate stage. It changes LRQ and DTLB occupancy under a held uop, so it changes sizing.
3. **H2** — cross-line link order. Cheap to fix, and it unblocks three dependent mechanisms.
4. **H3, H4, H6** — the I5 and wiring-table inconsistencies. All three are one-line edits once ruled.
5. **M1, M2** — dangling references and mesh numbering. Mechanical.
6. **M3–M14** — the remaining medium items, several of which (M3, M5, M7) have hardware-cost consequences and should be ruled before implementation starts.
7. **§6.1** — the drain-rate decision. This is the one architectural change worth making before the RTL starts, because it is cheap now and expensive later.

---

## Appendix A — verification notes

- All 16 spec files read in full (4,801 lines total including the two program documents; the 16 spec files are 4,415 lines).
- Cross-checks performed by targeted search: reference targets (`Block §7`, `§6`, `W30`, mesh row numbers), the `mark_store_addr_ready` call graph, the cross-line link-order statements, the `bc_free_sq_entries` contract, the VA-probe group widths, the `epoch` field's presence, the `commitWidth`-dependent call bounds, and the six-frontier count.
- Confirmed by search that no file in the set references `W30`, that `Block §7` and `RAW §6` do not exist, that Parent §1.2a's rows are `1,2,4,…,19,15,…,19`, and that the only W-row naming `mark_store_addr_ready` is W4.
- Not verified: nothing in this report depends on the source set, the coverage ledger's dispositions, or any other review. Where the ledger contradicts a twin (M1), the twin was treated as authoritative and the contradiction reported.

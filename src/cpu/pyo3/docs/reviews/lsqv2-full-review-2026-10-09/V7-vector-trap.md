# V7 vector-trap / vector-drain adversarial verification — LSQv2 review 2026-10-09

Phase-2 verifier for task #7. Method: ADR §8/§20 quotes vs spec text at HEAD 720fef444f; scenario traces;
grep censuses run by me (brief §4 rules — no reused line numbers).

## Authority quotes (verbatim, ADR 0043)
- `ADR:77` heading: "### 8. Vector commit: D-1=B + R1 head-early per-uop drain + R2 drain-then-trap + R3 post-vstart cancel"
- `ADR:82`: "**R2 Drain-then-trap** — a later uop's fault waits until every older sibling uop's cflows have drained, then traps with `vstart = uop_idx·(VLEN/EEW) + elem`. Memory state at trap is byte-exact Spike: elements < vstart in memory, ≥ vstart not written."
- `ADR:83`: "**R3 Post-vstart cancel** — the fault cancels younger siblings' VSQ entries and undrained cflows pre-drain; …"
- `ADR:268` (§20 G-13): "**RULED:** `vl` and `vstart` are the **instruction-level CSR snapshot, identical for every sibling uop**, … **Consequence (obligatory):** `LoadUnit §3.1a #1`'s participation formula … must intersect with the uop's element range `[uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))`."

## Verdicts
| claim | verdict | sev |
|---|---|---|
| 1. A17 F-04 trap writes past `vstart` | **CONFIRMED** | BLOCKER |
| 2. A18 F-05 whole-record kill vs last-uop free | **REFUTED** as stated (stale-sentence residue) | MINOR |
| 3. A17 F-07 SEW/EEW unit mix + "33 sites" | **PARTIAL** — mismatch CONFIRMED, count REFUTED | MAJOR |
| 4a. A11 F-08 §15 R2 ledger rows "still load" | **PARTIAL** (amendment applied at :654, missing at :663) | MINOR |
| 4b. A1 F-05 G-13 test needs different sibling `nsLsElem` | **CONFIRMED** (unsatisfiable obligation) | MINOR |
| 5. A6 F-07 "0 hits / no producer or test obligation" | **REFUTED** as phrased | NIT residue |
| 6. A6 gap-D SEGMENT load carrier "unsettled vs landed" | **PARTIAL** (different halves; SEGMENT vstart mapping is a `[gap]`) | — |
| 7. A18 F-04 MB:85 "deferred HARD ERROR" | **REFUTED** as phrased (error is RULED; only NC-scope open) | context for V6 |

## 1. Fault-at-`vstart=k` trace (gather store, uop k, cflow f_e faults, siblings e′>e valid)
1. STA s1: `fault → write_addr(has_exception)` + fault completion (StoreUnit:36); `write_addr` is PER-CFLOW, one slot each, `has_exception` per slot (StoreUnit:68) — the mixed hit/fault uop is RATIFIED per-slot (§3.2 #5, `g-19b`).
2. Same edge: `set_executed(tid, uop_id, fault: (faulting-cflow id, elem, FaultInfo))` sets `executed` AND `entries[i].fault` (VSQ:40, VSQ:194; VSQ:82: "`has_exception` … lives on a **PSQ cflow entry**, while `entries[i].fault` is a LATER uop's fault record").
3. Head walk reaches k: conjunct 1 `executed` = fault-resolved (VSQ:125); 2∧3 via `retire_ready` — faulting cflow's check vacuous, siblings' checks settled at the STA fire (VSQ:126-128; PSQ §3.4 (iii)).
4. Retirement of the faulting head is MANDATED: "a faulting head store must retire, not stall" (VSQ:135) → `set_can_wb(tid, vsq_id)` fires per retired entry (VSQ:132).
5. PSQ:181: "set `canWB` on every linked entry of the uop … The mark is set **regardless of `has_exception`**".
6. Drain classes are PER-CFLOW: normal → `dcache_store_pa_req` (PSQ:204); "`has_exception` … no-op pop" (PSQ:208). Cflows **above** the fault element are normal-class ⇒ **memory written at element indices ≥ vstart**.
7. Decisive contradiction: `ADR:82` "≥ vstart not written" vs PSQ:181+PSQ:204+VSQ:135. No vstart/fault-elem term exists in PSQ §3.5 eligibility (`grep vstart` PSQ: hits at :9/:142/:255/:313 only — none gates drain); `vl_eff` truncation is load-side fof only (Block:35).
8. Cancels cannot reach them: VSQ §3.3:147 clears "`allocated` on entries with VSQ id `> boundary_vsq_id`" (strictly younger); PSQ §3.7:242 "never `canWB` (I4: a canWB entry in the canceled range is a hard raise)"; VSQ:11 "A store that becomes visible outside the core can never be taken back." Claim's "both cancels are strictly-younger" verified.
9. Opposite branch refuted too: if the walk instead held k un-retired, its entry is freed by neither trigger (a) `uop_drained` nor (b) retire, and cancel spares it → `allocated` sticks (same wedge class M3 fixed for FENCE) — and contradicts VSQ:135. Both readings break; BLOCKER stands.
**Conclusion: YES — memory is written past `vstart`; deciding quote `ADR:82` vs PSQ:181 "regardless of `has_exception`" + PSQ:204.** The entry-level sentence "it retires and drains as a no-op pop" (VSQ:135) cannot be the fix either: it would drop the elements < vstart that Spike had already written (R2 other half).

## 3. EEW/SEW census (my greps, 15 files)
- `uop_idx·(VLEN/EEW)`: 50 occurrences, 41 lines, 9 files (Block 10, VSQ 8, MergeBuffer 11, VecLSQ 4, VLQ 2, LoadUnit 2, TBInject 2, StoreUnit 1, Parent 1). Full triple `[vstart, min(vl, vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW)` = 23. `VLEN/EEW` = 114. Claimed "33 sites" matches none → count REFUTED; scale understated.
- `VLEN/SEW`: exactly **1** occurrence set-wide — Block:366 "`vstart ≤ vl`, `vl ≤ LMUL × VLEN/SEW` (VLMAX of the uop)". No reconciliation rule anywhere.
- Concrete divergent config: SEW=8, LMUL=2, VLEN=128, EEW=64 (`vle64/vse64` group): Block:366 admits `vl = 32`; the EEW-unit uop partition covers only `[0, LMUL·VLEN/EEW) = [0,4)` ⇒ elements 4..31 nameable by `vstart ≤ vl` belong to no uop; Block:577's obligatory assert "the union of the siblings' participating sets is exactly `[vstart, min(vl, vl_eff)) ∩ mask`" is FALSE there; and the zero-participation trigger enumerated as "`vl = 0` or `vstart ≥ vl`" (StoreUnit:124, Block:654) misses all-skip at `vstart ∈ [4, vl)`. Mirror case SEW=64/EEW=8: range width VLEN/EEW=16 vs 2 register elements per uop (8× overshoot of the fault-attribution window).
- Note: the EEW formula is ADR-native (`ADR:82`) — the specs are faithful to §8; the SEW bound is spec-local (Block:366). **[gap]** neither ADR §8 nor §20 G-13 rules the element UNIT of `vl`/`vstart` for EEW≠SEW memory ops (RVV's EVL = min(vl, LMUL·VLEN/EEW) reading is stated nowhere) — architect ruling needed, not invented here.

## 4. G-13 application + ledger rows
- Applied at every restatement I found: Block:377, :393, :545, :577; StoreUnit:122 ("`vl`/`vstart` are the INSTRUCTION-level CSR snapshot, identical for every sibling uop (ADR §20 G-13)"); VecLSQ:101, :107; TBInject:65, :67, :70. No miss found.
- A11 F-08: PARTIAL. Block:654 title reads "R2 (ADR §15) — a zero-participation **load** uop completes VACUOUSLY" but the row CONTAINS "STORE HALF (ADR §20 G-12, amending this row)". Block:663 (the §15 table pointer-row) keeps the load-only title AND load-only homes ("Mechanism home: MergeBuffer §3.2 + VLQ §3.5") — the store homes (StoreUnit §3.1a / PSQ §3.0 / VSQ §3.2 #1b) live only in the other row. MINOR ledger hygiene, not a missing ruling.
- A1 F-05: CONFIRMED (contradiction, not `[gap]`). Block:577 requires siblings "presenting **different** `nsLsElem`"; `nsLsElem = flowNum(vecMode, VLEN, EEW, nf)` is static and uop-independent (Block:78/I15, Block:363), and TBInject:154 asserts it "invariant under a `vl` sweep" — siblings of one instruction cannot differ. The test as written is unsatisfiable; the rest of the G-13 assert is constructible.

## 5. A6 F-07 grep counts (my runs, 15 files)
- "head-early": 17 lines / 5 files (Block 6, Parent 7, VSQ 2, PSQ 1, VecLSQ 1). "post-vstart": 4 lines / 3 files (Block 1, VSQ 2, VecLSQ 1). "byte-exact": 6 lines / 3 files, of which §8-relevant = 2 (Block:554, VSQ:137; StoreSet's 4 are predictor-parity, unrelated). "drain-then-trap": 16 lines / 6 files incl. TBInject 1.
- Test obligations EXIST: VSQ §6:251 `test_r2_r3.py` ("older siblings drain first, then trap with `vstart = …` (golden vectors per uop_idx/elem)… assert the HEAD WALK is the trap owner"); Block §7:587 ("R1 head-early per-uop drain … / R2 drain-then-trap / R3 post-vstart cancel + the `vstart` three-case semantics"); producers: TBInject:70 `vstart_resume`/`vl_eff`/`vl_new` knobs, §4 #9 `translate_fault(tag, FaultInfo)`, §6:159 `test_empty_participation_store.py`.
- Claim REFUTED as phrased ("0 hits", "no producer or test obligation"). True residue (NIT): within TBInject itself the three tokens are 0, no harness §6 row asserts byte-exact memory state AT trap (that assertion lives only in VSQ §6), and TBInject:106 "What is NOT constructible: a test that asserts the DUT distinguishes `trap` from `mispredict` at the kill filter" — but that text explicitly declares it "FLAGGED, NOT INVENTED… ARCHITECT ITEM" (`ic_squash` has no source field), i.e., a declared open item, not a hidden gap.

## 2. A18 F-05 — refutation
VecLSQ:132 squash rule is self-defended and consistent with M4: "the uops a mid-instruction boundary spares are the *older* ones, and dispatch is in program order, so every one of them has already taken the record at its own `accept_vec_uop` … and reads the shape from the **execute port** thereafter"; Block:377: "nothing downstream reads the record after the instruction's last uop has issued"; Block:615 (`test_redirect_key.py`) drives exactly the survivor case with the older sibling surviving on port payload. No surviving per-uop record consumer ⇒ "a surviving sibling loses cross-uop config" REFUTED. Real residue (MINOR, axis E): VecLSQ:109 keeps an un-tombstoned rationale — "freeing at the first sibling's completion would drop the cross-uop config that the remaining siblings' cflow computations still read" — contradicted inside its own paragraph ("the record is a pure config holder and the free edge is a liveness/area matter") and by :101 ("this record is never read for participation").

## 6. A6 gap-D — confined to drain/exception consequences
- Block:377 verified: "They ride `execute_vec_store` alone (the load side's carrier is **not ruled here** — the load port row above is deliberately unchanged and the question is **reported, not settled**)" — and the load rows (Block:374, VecLSQ:47 read in full) carry no `field_idx`/`chunk_idx`, while VecLSQ:120/§3.4 consumes `field_idx` for SEGMENT addressing at cflow formation. VecLSQ:126/§8 #9 (VecLSQ:251) "[CLOSED — Q-4 payload carry: LANDED] `field_idx` … on the `VecLSQUop`" is scoped to the Block §3.5(a) **record listing** — accurate for that half; no direct contradiction, but the "LANDED/CLOSED" label overreads. (Carrier ruling itself: V1 owns.)
- Drain/exception consequence = **[gap]**: for SEGMENT, `uopNum` carries the `(nf+1)` factor (Block:363), so the flattened `uop_idx` does not map to elements, and R2's trap value `vstart = uop_idx·(VLEN/EEW) + elem` (VSQ:137, Block:554) returns a non-architectural element index for a field-group uop (fault at element e, field f ⇒ formula ≈ uop_idx·(VLEN/EEW)+elem ≠ e); R3's "uops fully below `vstart`" class is undefined under field-grouped splits. ADR §8:82-83 is SEGMENT-silent — needs an architect ruling, not an invented rule.

## 7. A18 F-04 — MB:85 characterization
REFUTED as phrased: the hard error is RULED, not deferred — MB:85: "ADR §17 `g-V10` rules that a replayed cflow whose re-write **disagrees** … is a **HARD ERROR (RAISE)** … **There is no fourth behavior**". What is reported-open at the same line is the scope qualifier: "As written the HARD ERROR therefore fires on a legitimate NC re-write … **REPORTED for a ruling, not invented here**" (no `memory_type`/`isCacheable` term on the return beat or slot). Context for V6; not a vector-drain finding.

## Not covered / out of scope
ROB/commit trap-delivery (`commit_stores` semantics for a trapping head instruction) lives outside the 15 files; the trace assumes VSQ:135's mandated retire. RVV-architecture EVL/vstart-unit ruling is an architect decision (flagged `[gap]` above, not adjudicated). Credit/ORB consequences verified only where they touch the drain cluster; V2/V5 own them.

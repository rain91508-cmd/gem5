# Response: the two Gate-2 cflow spec reviews (2026-10-05)

**Responds to:** `review_2026-10-05-lsqv2-gate2-cflow-spec-audit.md` (Review A: H1–H13, M1–M22, L1–L10) and `review_2026-10-05-lsq-v2-gate2-cflow-spec-fidelity.md` (Review B: 2×F1, 1 misstatement, C1-1…C1-12, F3, S1, Q1/N2).
**Method (main agent):** every headline finding re-verified by direct grep against the 15 specs at HEAD (`edcbfe4d96`) + the merge (`f2136d9da4`). Verdicts below are *mine*, not the reviewers'.

## 1. Verdict

**Both reviews are substantively sound and worth acting on. Review A is the stronger** (it found the audit-record and gap-list integrity problems, which Review B's "audit record is honest" understates). Neither invents defects: I found **zero fabricated findings**. I did find **two overstated claims** (§3.1) and **one disputed finding** where the correct verdict is a split (§3.2). The overall judgment both reviews reach — *the translation is faithful but the set is not yet implementation-ready* — **holds**.

**Scale:** ~44 distinct valid findings after dedup (H1–H13 → 13, M1–M22 → 22, minus the 4 that are C1-duplicates; F1-1/F1-2/misstatement → 3; C1 × 12 → 12, minus duplicates of H-findings; F3 × 3; S1; plus audit-record and gap-list errata). Of these: **8 are correctness-relevant and block implementation; ~16 are wiring/self-containedness; the rest are editorial.**

## 2. Adjudication — confirmed findings and their fixes

Fix class: **[R]** = architect ruling needed (mechanism/ADR delta) · **[S]** = spec-text fix (ADR already rules it) · **[E]** = editorial.

### 2.1 Correctness-relevant (Gate A)

| ID | Claim | Verdict | Evidence (verified) | Fix |
|---|---|---|---|---|
| **H2** | AMO-DRAIN cycle: drain ⇐ RMW ⇐ load-completion ⇐ drain | **CONFIRMED — real as written, with a clean fix** | `LoadUnit:195` C_ST holds the AMO read until `drain_frontier ≥ sq_snap`; `sq_snap` is taken at the **LQ half's** dispatch, and the SQ half is allocated **first** (`Block §3.5(a)`, ADR §10 "dispatch allocates the SQ half first"), so `sq_snap` > the SQ half's VSQ id ⇒ the gate waits for the AMO's **own** SQ half to drain; that half's `dataValid` comes only from the RMW (`PSQ:111`, `StoreUnit:129`), which needs the load's `amo_old_value`. Cycle confirmed. | **[R] + [S]** The break is the **intra-uop pair exclusion extended to the drain gate**: C_ST's `drain_frontier ≥ sq_snap` must exclude the AMO's own SQ half (the `pair_vsq_ref` / I16 guard already in RAW/PSQ). This is the same rule the guard uses everywhere else; the ADR states the empty-window precondition (M9) but not the pair exclusion. Ratify the pair exclusion, then state it in `LoadUnit §3.9`/`§3.3`, `Block §6.3`, `PSQ §3.3` |
| **H1 / B-2** | `MaxFlowNum` contradicted by the SEGMENT formula | **CONFIRMED** | `VectorLSQ:78` `SEGMENT(nf) = (nf+1)·(VLEN/EEW)`; `Block:110` `NsLsElemW = ceil(log2(MaxFlowNum))+1` = 5 bits; at parity (VLEN=128, EEW=8, nf=7) `nsLsElem = 128` ⇒ overflows `NsLsElemW`/`ElemIdxW` and falsifies `Block §2.6`'s `PSQCredits ≥ MaxFlowNum`. Plan-set **B-2** accepted-unapplied. | **[S]** Apply B-2: `nsLsElem = VLEN/EEW` for SEGMENT with `field_idx` per uop (Q-4), OR widen the widths/bounds. Recommend the former (matches XS §4.3.1 `UopNumDecoder`; keeps `Validity` the sizing invariants) |
| **H4 / C1-1 / misstatement** | VectorLSQ `uops[rob_idx]` "unique per in-flight uop by ROB construction" — false under D-1=B | **CONFIRMED (highest-impact)** | `VectorLSQ:27` states it verbatim; D-1=B (`Block:34`) makes all sibling uops share `rob_idx` ⇒ two store uops collide in `sta_acked`/`std_trigger_delivered`/`elem_to_cflow`; `MergeBuffer §3.2 #6`'s "oldest `rob_idx` first" arbitration cannot order siblings. This is plan-set **B-1**, unflagged by the audit. | **[R]+[S]** Re-key the record by `(rob_idx, uopIdx)` (the `uopIdx` is already in the E4a payload, `Block §3.5(a)`); re-key MB §3.2 #6 arbitration to `(rob_idx, uopIdx)` |
| **H5** | `uop_id` undefined and non-unique under D-1=B | **CONFIRMED** | `StoreUnit:54/:89/:147` carry `uop_id`; three spellings (`uopIdx` Block, `uop_idx` VSQ, `uop_id` StoreUnit); VSQ's field is `uop_idx` (`VSQ:70`). | **[S]** Define `uop_id := (vsq_id, uop_idx)`; align the three spellings |
| **H6 / C1-8** | `sq_phys_idx` names two key spaces | **CONFIRMED** | `PSQ:32` "`sq_phys_idx` names the allocated entry — PSQ slot or ORB slot"; `StoreUnit:91/:120` key `sc_rec[vsq_id]`/`amo_rec[vsq_id]` (necessarily — the Q-5′ table is dispatch-time, pre-allocation). | **[S]** Drop `PSQ:32`'s PSQ-slot reading of `sq_phys_idx`; keep `ps_idx`/`orb_idx` as the entry-id names (PSQ §2 already defines `PsIdxW`/`OrbIdxW`) and reserve `sq_phys_idx` for the VSQ id, matching StoreUnit and [g-14] |
| **H7 / C1-11** | `PSQCredits` has two owners and two counters | **CONFIRMED** | `Parent:81` `state_psq_credits` ("the store-admission free counter", init `PSQSize+ORBSize`) and `PSQ:63/:69` `free_credits` (same arithmetic, "The `PSQCredits` counter"); `LQSupport:38` says "the parent's", `PSQ:69` says "The `PSQCredits` counter". Cancels incremented by both (`Parent:107` and `PSQ` §3.7). | **[R]** Single owner. Recommend **parent owns `state_psq_credits`** (admission is the parent's router); the PSQ reads it and returns frees to it (one mirror rule stated). Remove PSQ's `free_credits` FF or make it an explicit read of the parent's |
| **H9 / C1-3 / C1-4** | LRQ entry birth stated three incompatible ways | **CONFIRMED** | `LoadUnit:116` "Each generated cflow allocates its LRQ entry **AT GENERATION**"; `LoadUnit:75` LRQ `enqueue` fires "**s3** — exactly once per replaying pass"; `LRQ:94` "Generation … allocate a FreeList slot … **FreeList empty at s3 ⇒ protocol bug — hard raise**". | **[R]** One ruling: generation-time allocation (what ADR §6a says, what `LRQ:94`/`LoadUnit:116` agree on). Then `LoadUnit:75`'s "s3 enqueue" port statement must be rewritten (the s3 call is the *replay re-enqueue*, not the first allocation), and C1-4's race closed by a reservation-at-accept or single-generator serialization |
| **H13** | MB beat interface cannot express a bank-conflict-split cflow | **CONFIRMED** | `MB:46` beat = `(mb_index, rob_idx, elem_idx_inside_vd, mask, data)` — one contiguous range at a single element index; `MB:80` writes "at `elem_idx_inside_vd` over the beat's own byte range, flow size = `EEW/8`"; `LoadUnit:79` sends "`(…, byte-key set from the reverse bank map, data)`". A split cflow's bytes sit at unrelated offsets. | **[S]** Make the beat carry the **byte-key set** (per-byte valid bits within the line) — MB §1.1/§3.1 #2 adopt LoadUnit's form; `elem_valid[e]` derives from the keyed bytes, not `elem_idx_inside_vd/(EEW/8)` |

### 2.2 Wiring / self-containedness (Gate B)

| ID | Claim | Verdict | Fix |
|---|---|---|---|
| **H8 / F1-1** | `visibility_frontier` published, no consumer | **CONFIRMED** (`Parent:133` publishes; no LRQ/LoadUnit gate reads it) | **[R]** Either add the load-completion gate to LRQ/LoadUnit, or rule the conservative drain-only form (recorded as an ADR delta) |
| **F1-2** | `atom_w` missing from LoadUnit's translate | **CONFIRMED** (`LoadUnit:69/:122` `cmd = ld` only; StoreUnit has it) | **[S]** LoadUnit `translate_req` carries `cmd ∈ {ld, atom_w}` for the `is_amo_half` cflow |
| **M3** | `resolved_addr` omits the VA the re-translate needs | **CONFIRMED** (`LRQ:77` "line PA + bank map"; `LRQ` §3.6 re-translates from it) | **[S]** Add the VA to `resolved_addr` (the one operand a replay may never re-read) |
| **M4** | `tlb_walk_done` has no producer rule | **CONFIRMED** (`Parent:135` publishes a "pulse"; no event rule) | **[S]** Define the producing event + how a pulse carries an epoch (or make it a level) |
| **M5** | `sq_empty` is an orphan input | **CONFIRMED** (consumed `LRQ:102/:104/:105`; not in LRQ §1.2 read table; not published) | **[S]** Add to LRQ §1.2 + publish from the parent (or derive from the drain frontier) |
| **M6** | age matrix: home asserted but claimed by two | **PARTIALLY** (`VSQ:52/:113` export `age_matrix`; `LQSupport:110` assigns it to "the PSQ spec's"; PSQ §2 lists no such state) | **[S]** Ratify **VSQ owns it** (it already exports it); fix LQSupport's note |
| **M7** | `C_SMF`'s promote-or-drain half unhomed | **CONFIRMED** (`PSQ:121` / LRQ state only the drain key) | **[S]** State the promote wake (ORB→PSQ) producer |
| **M8** | entry-driven re-translation has no port | **CONFIRMED** (`PSQ:168` re-issues via "the parent"; no §1.1/§1.3 port; StoreUnit also claims it) | **[S]** Declare the port + a parent W-row |
| **M9** | the empty-window proof is asserted, never proven | **CONFIRMED** (three sites assert it; the two preconditions unstated) | **[S]** State preconditions (a) drained entries are never candidates, (b) the pair exclusion — the same fix as H2 |
| **M10** | `aq_class` / `barrier` have no carrier to the execute port | **CONFIRMED** (`LoadUnit:58` receives `aq_class`; no carrier named; `StoreUnit:108` uses `barrier`; `execute_store_addr` carries none) | **[S]** Name the carriers (dispatch-latched pending table for `aq_class`; the barrier flag on the STA payload) |
| **M13** | "keep-window" undefined | **CONFIRMED** (`Parent:107`) | **[S]** Define or strike (v1 positional residue) |
| **M14** | data-only ORB entry free condition unstated | **CONFIRMED** (`PSQ:148`) | **[S]** State the release (STA-consumed, or squash) |
| **M16 / C1-6** | MB W5 payload omits the VLQ key | **CONFIRMED** (`MB:55/:92` `(tid, rob_idx)`; `VLQ:34` needs `lq_idx`) | **[S]** MB W5 payload → `(tid, [(lq_idx, rob_idx)])` |
| **M17** | `vec_exec_context` has three claimed producers | **CONFIRMED** (`VectorLSQ:55`, `Parent:51`, `LoadUnit:59`) | **[S]** One producer (the parent's W2a, per Block §3.6) |
| **M18 / g-V5** | vector execute ports carry no per-uop selector | **CONFIRMED** (`VectorLSQ:46/47` `(tid, rob_idx)` only; D-1=B shares `rob_idx`) | **[S]** Add `uop_idx` to the vector execute ports (the scalar twin carries `lq_idx`); **g-V5 is misdirected** (the operand transport is wired — it needs relabelling) |
| **C1-5** | LoadUnit two-registration vs RAR one-registration | **CONFIRMED** (`LoadUnit:178` "the head+tail entry pair of RAR §3.5" vs `RAR:16/:128` "never two RAR registrations") | **[S]** Strike `LoadUnit:178`'s pair text; align to RAR's one-per-cflow law |
| **C1-7 / M21** | PSQ `cbo_blocked` unreachable | **CONFIRMED** (`PSQ:115` filter excludes `cbo(clean/flush/inval)`; `PSQ:122` awards `cbo_blocked` for "youngest is a non-zero CBO") | **[S]** Fix the filter/rule pair (CBOs block, never supply) |
| **C1-9 / H10** | `write_addr` slot bound < a uop's cflow count | **CONFIRMED** (`PSQ:39` ≤ 3 vs `psLsElem` = cflow count ≤ 16) | **[S]** Re-derive the bound (`psLsElem` per call, or chunked calls with a stated rule); feeds the g-5 cluster |
| **C1-10a/b** | PSQ promotion-time RAW output / VSQ `executed` setter undeclared | **CONFIRMED** (`PSQ:148` / `VSQ:73`) | **[S]** Declare both ports (or fold to the g-V4/g-10 ruling cluster) |
| **C1-2** | Block `loop-end ∧ all-STA-acked` vs VectorLSQ's free condition | **CONFIRMED** | **[S]** One statement (fold into g-V2) |
| **H3 / C1-wording** | VSQ "frees at retire" vs "drained ∧ freed ∧ ORB-empty" | **CONFIRMED as wording** (`VSQ:94` clears `allocated` at retire; `PSQ:142`/ADR §2a say drained ∧ freed ∧ ORB-empty) | **[R]** One ruling on which event "VSQ free condition" names (mechanics are coherent; the phrase is not) |
| **M11 / C1-12** | parent routes to a struck `sc_released` | **CONFIRMED** (`Parent:121` "to PSQ `sc_released` (sole setter, v1 rule)"; `PSQ:97/:213/:223` struck it) | **[S]** Strike the parent's `sc_released` route; tag [g-11] |
| **M12 / F3-2** | StoreSet uses the superseded `st_addr_ready_ptr` + a phantom `st_addr_ready_vec` | **CONFIRMED** (`StoreSetCL:119`) | **[S]** Re-key to `st_addr_ready_frontier`; delete the phantom |
| **H11 / F3-1** | live `ByteMaskW` in LQSupport | **CONFIRMED** (`LQSupport:56`; struck in `Block:115`) | **[S]** → `BytePresentW` (and add the term to the sweep list) |
| **M15** | nf=0 unit vs the per-element cflow rule | **CONFIRMED as a question** | **[R]** Clarify (nf is `1..8`; the formula's `nf=0` case needs a stated meaning or is unreachable) |

### 2.3 Editorial (Gate C)

L1 (Block §6a dangling refs ×5 — confirmed), L2 (10 dead ADR links in the Block header — pre-existing), L3 (`uopNum`/`vl_eff`/`sc_rec` undefined in the set), L4 (spelling splits), L5, L6 (CONTEXT lacks 6 coined terms), L7, L8 (Block same-file contradiction: §3.1 lists ADR 0041 frozen vs §3.1's supersession), L10, S1 (self-containedness list), the Q1/N2 compendium. **All valid; batch into one docs pass.**

## 3. Where the reviews themselves need correction

### 3.1 Two overstated claims (I checked)
1. **Review A §5.3: "Block §7 has ZERO LFST".** **Imprecise.** `Block:435` (§7's metrics) carries `clear_lfst` fire count; `Block:154` (`§2.1` param row) and `Block:76` (`§1` in-scope) both state the vector-LFST CSR. The *audit-row location nit* has merit (the vector-LFST **test obligation** lives only in StoreSetCL, not Block §7) but the literal claim is false. Downgrade to "audit row 24 cites the wrong section".
2. **Review B §1: "the audit record is honest".** **Understates.** The `sc_released` (M11), `st_addr_ready_ptr` (M12) and un-listed `ByteMaskW` (H11) live uses directly falsify the consolidated record's "no live normative uses found" — the sweep's term list was incomplete, and the record certified it clean. Review A is right; Review B's "holds as worded" is only true because B added the "for the nine terms it lists" qualifier.

### 3.2 One disputed finding — the verdict is a split
**H12 (Review A: RAW's intra-uop criterion "stated three incompatible ways", "cannot be written unambiguously") vs Review B (RAW rated "Excellent").**
**Verified: the mechanism is operable; one sentence is wrong.**
- `RAW:97` (P1, normative) `match[i] = … ∧ entries[i].vsq_ref ≠ S.vsq_id` — correct and complete: at match time a store candidate `S` exists, `vsq_ref` is the load cflow's own uop's VSQ id (`None` for ordinary loads), so `None ≠ S.vsq_id` is vacuously true (ordinary loads always match, correctly) and the AMO's own SQ half is excluded (correctly). 
- `RAW:79`'s trailing clause — "**the eligibility form is the same test**" — **is wrong**: registration eligibility (`is_before(st_addr_ready_frontier, sq_snap)`) has no store candidate to compare against. That one clause is the entire H12.
**Verdict: Review A is right that `RAW:79` is defective; Review B is right that RAW is otherwise sound.** Fix = strike `RAW:79`'s "eligibility form is the same test" clause and say plainly: *the guard is a match-site (P1) rule only; `vsq_ref = None` for ordinary loads; registration eligibility is the frontier test alone.* This also means `test_intra_uop_guard.py` **is** writable (Review A's "cannot be written unambiguously" is overstated).

### 3.3 Confirmed-but-undersold
Review A's **§5 (audit-record integrity)** and **§6 (gap-list integrity)** are the reviews' most valuable sections and are **valid**: I confirmed **g-8 is genuinely absent** from the consolidated (28 rows, no tombstone) while the commit message promises "g-1..g-15"; and the class-tally miscounts are real. The consolidated record needs a correction pass.

## 4. Fix plan

### Gate A — correctness, before any implementation (8 items)
H2 (+M9) pair-exclusion ruling · H1/B-2 SEGMENT · H4/C1-1 `(rob_idx,uopIdx)` · H5 `uop_id` · H6/C1-8 `sq_phys_idx` · H7/C1-11 credit owner · H9/C1-3/C1-4 LRQ birth · H13 beat byte-key set.
**Of these, 4 need architect rulings** (H2, H7, H9, H3-wording) — they are mechanism questions, not text: **route to a grill.** The other 4 are spec-text fixes under existing ADR rules.

### Gate B — wiring/self-containedness (16 items)
F1-2 · M3–M10 · M13/M14 · M16 · M17 · M18 · C1-2 · C1-5 · C1-7 · C1-9 · C1-10 · M11/M12 · H11. Mostly one-liners; 2 need rulings (H8/F1-1 visibility gate; M15 nf=0).

### Gate C — editorial + record integrity
L1–L10 · S1 · Q1/N2 · **consolidated-record corrections** (g-8 tombstone → 28 with the missing IDs restored as g-16..; class tallies; audit-row location fixes; ADR 0043 Status line → Q1–Q40 + applied; ADR 0041/0042 supersession notes; plan-set Status) · CONTEXT.md coined terms · the stale VLQ cross-family note.

### Batch-1 impact (both reviews agree; confirmed)
**Lane-A is *not* clean**: LQSupport (H11 `ByteMaskW`) and RAW (H12 `:79` one clause) need fixes; VLQ and RAR are clean. The consolidated record's "Lane-A unblocked" claim must be corrected.

## 5. What I recommend
1. **Grill the 4 Gate-A rulings** (AMO pair-exclusion; `PSQCredits` owner; LRQ birth point; VSQ retire/free wording) — these are the only true design questions; everything else is a translation defect under rules already made.
2. **Then one Gate-B/C spec-fix pass** (implementers, per family, as in Gate 2) covering the confirmed text defects + the record corrections.
3. **Do not start Batch-1 Lane-A** until H11 + the H12 clause land (both one-liners); Lane-B/C were gated anyway.

# LSQv2 Fidelity + Coherence Audit — PSQ / StoreUnit / StoreSetCL (DOCS-ONLY)

**Scope:** ADR 0043 (§1–§14) as applied to three sub-block specs:
- `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (PSQ)
- `LSQv2_StoreUnit_SubBlock_Spec.md` (StoreUnit)
- `LSQv2_StoreSetCL_SubBlock_Spec.md` (StoreSetCL)

**Discipline:** Phase-1 docs-only review. No canonical file was edited. This report is the sole deliverable.
**Method:** every ADR decision / G-ruling touching these three specs was located and checked against the spec text (file:line cited). Parent/LRQ/RAW/LoadUnit/VSQ specs are referenced only for cross-structure coherence where the three specs themselves name the gap.

---

## A. Faithful-update gaps

| # | ADR / plan ref | Status | Spec evidence (file:line) | Note |
|---|---|---|---|---|
| A1 | §2 free-list: reserve `nsLsElem` at dispatch, release `nsLsElem−psLsElem` at STA, allocate one entry/cflow, ONE VSQ entry/uop, masked-off allocate nothing (born-`vec_inactive` DELETED) | PRESENT | PSQ §2 `free_credits` row (PSQ:74); PSQ §3.0 (PSQ:106–112); PSQ §3.1 (PSQ:116); StoreUnit §3.1a (SU:120); PSQ §2 struck fields `vec_inactive` (PSQ:102) | Fully present and consistent. |
| A2 | §2a drain in VSQ program order; K beats/VSQ entry; retire/free only when link-list drained∧freed∧ORB-empty; `storesInFlight` = allocated cflows; I4 uop-granular | PRESENT | PSQ §3.5 (PSQ:151–167); PSQ §1.2 (PSQ:54) | Present. |
| A3 | §3 age matrix over VSQ ids; each PSQ entry carries VSQ id; entries of one VSQ linked; VSQ holds link head | PRESENT | PSQ §2 (PSQ:66–69), §3.3 `in_window` (PSQ:131), PSQ §1.2 (PSQ:52–56) | Present. Note PSQ explicitly does NOT own the age matrix (M6, reads VSQ export) — consistent with ADR "pre-computed age matrix". |
| A4 | §4 uniform forwarding key `{line PA, 64-bit bitmap}`; cflow bank map expands combinationally; coverage=`requested⊆entry`; youngest single-entry match no merge; uncovered→`C_SMF` wake on promote-or-drain; RAW one slot/cflow | PRESENT | PSQ §3.3 (PSQ:124–142) | Present. |
| A5 | §4 intra-uop guard: line match ∧ bitmap overlap ∧ DIFFERENT VSQ uop at forward CAM + RAW query (**G-5 drops "RAW registration eligibility"**) | **CONTRADICTED / PARTIAL** | PSQ §0 (PSQ:18) and PSQ §3.3 (PSQ:131) still read: *"cflow-vs-cflow matching (forward CAM, RAW violation query, **RAW registration eligibility**) requires …"* | G-5 (ADR §14) narrowed the I16 site list to forward CAM + RAW query P1 and **dropped** "RAW registration eligibility". PSQ §0/§3.3 still carry the pre-G-5 three-site wording. Not reconciled. |
| A6 | §5 ORB: free-list+linked-list per-thread, age order, oldest-best promotes, new issue may replace youngest PSQ entry, FULL bidirectional swap incl addr-ready eviction, visibility frontier sole correctness pillar, reader-guard stalls swap, free-counter init = PSQ+ORB, ORB never forwards/translates, no D-Cache interface, promote-oldest/evict-youngest | PRESENT | PSQ §3.6 (PSQ:169–188) | Present and detailed. |
| A7 | §7 one address/entry; `paddr2`/`cross` dropped; UnalignQueue scalar cross-page only; vector unaligned RAISES | PRESENT | PSQ §2 (PSQ:81), §3.1/§5 (PSQ:116,233); StoreUnit §3.1 #2c (SU:114) | Present. |
| A8 | §7a naming `nsLsElem`/`psLsElem` | PRESENT | PSQ §2/§3.0/§3.1; StoreUnit §1/§3.1a/§3.2; StoreSetCL N/A (no credits) | Consistent. |
| A9 | §9 vector LFST CSR-gated, per-uop (never per-cflow), vector-load SSIT query at instr PC, LFST path perf-only | PRESENT | StoreSetCL §0 (SSCL:20), §1.1 `alloc_store` (SSCL:44), §5 (SSCL:148) | Present. |
| A10 | §10 VSQ-only barrier placeholders (no PSQ slot/credit); `barrier_processed` on VSQ ctrl; addr-ready + visibility frontiers hold at barrier∧¬processed; drain gate holds/skips; H1 no-op-pop loses barrier class; scalar-only; rl/aq-AMO keep real PSQ entries | PRESENT (partial) | PSQ §3.4 (PSQ:145 — "SG-5, VSQ §3.2" barrier clause); PSQ §3.8 `st_addr_ready`/`visibility` barrier clause (PSQ:197,200); PSQ §3.5 no-op-pop deletes `barrier`/`vec_inactive` classes (PSQ:165) | Barrier *clauses* present. The VSQ-side `barrier_processed` setter / drain-gate hold/skip is owned by VSQ (out of these three) — cross-referenced, not contradicted. |
| A11 | §10 AMO-DRAIN scope = AMO+LR+SC; load half marked `aq_class` at dispatch; C_ST holds PA read until `drain_frontier ≥ sq_snap`; forward window provably empty; RMW fires once; NC/MMIO fault | PRESENT | StoreUnit §3.3 #3 (SU:140); PSQ §3.8 (PSQ:202) | Present. The "provably empty" rests on R1 pre-own-reserve `sq_snap` (A12). |
| A12 | §10 `sq_snap` becomes a VSQ id; §12 R1 `sq_snap` = pre-own-reserve frontier (closes AMO-DRAIN cycle, makes window empty) | PRESENT | PSQ §1.1 `forward_query` (PSQ:42); PSQ §3.3 `in_window` (PSQ:131); StoreUnit §3.3 #3 (SU:140) | Present. |
| A13 | §10 C-2..C-10 (RMW hook at final completion; single-write C-3; retired by R1 C-4; misaligned AMO raises C-9; atomic translate class `atom_w` C-10; C-6 SC verdict; C-7 `sc_eval` armed-intent; C-8 NC/MMIO fault) | PRESENT | StoreUnit §3.3 (SU:136–154) | Present. |
| A14 | §11 TLBI stale-on-entry + epoch; marks on PSQ+ORB entries; per-entry re-translation; epoch-stamped responses; `tlbi_sync_comp`=zero stale; addressed CBOs = real PSQ entries; scalar misaligned in-line/cross-line; cflow Nack entry-driven retry; credit-metered sizing; `st_data_ready_vec` RETIRED | PRESENT | PSQ §3.9 (PSQ:204–210); PSQ §3.1 CBO (PSQ:116); StoreUnit §3.8/§3.2 #3; PSQ §3.8 `st_data_ready_vec` RETIRED (PSQ:202); StoreUnit §3.3 #2 (SU:139) | Present. |
| A15 | §11 parent status publication table `rob_head` + `tlb_walk_done` join; **G-7 splits `tlb_walk_done` into two carriers** | PARTIAL | Three specs still reference a single `tlb_walk_done` epoch level (PSQ §3.8 only mentions "both ordering frontiers hold at stale entries"; parent-spec split is the owner — PSQ §8 `[g-21]` and parent §3.4 carry it). The three specs do NOT contradict the split but do NOT state it either; they defer to parent/LRQ. | Cross-spec; the three specs do not themselves carry the G-7 two-carrier form (it lives in LRQ §1.2/§3.2 + parent §3.4). Not a defect here, but the G-7 split is not reflected in PSQ/StoreUnit's stale-rearm wording (PSQ §3.9 "re-arm matches by epoch" is consistent with the level carrier). |
| A16 | §12 R2 PSQ owns `PSQCredits`; parent reads combinationally; `state_psq_credits` FF deleted; four mutators | PRESENT | PSQ §2 `free_credits` row (PSQ:74); PSQ §3.0 (PSQ:110) | Present. |
| A17 | §12 R4 VSQ retire vs free are TWO events; slot frees at fully-drained | PRESENT | PSQ §1.2 (PSQ:54–56); PSQ §3.5 (PSQ:167); PSQ §3.8 `drain` frontier (PSQ:198) | Present. |
| A18 | §13 R5 visibility hold = load RAW registration/release key on visibility condition subsuming addr-ready; store RAW check fires when store enters PSQ (STA s1 / ORB promotion); R1 AMENDED + row-6b park REPLACED | PRESENT | PSQ §3.4 (PSQ:143–149), §3.8 (PSQ:200), §3.6 (PSQ:180) | Present. |
| A19 | §13 liveness invariant: ORB no D-Cache, promote-oldest/evict-youngest | PRESENT | PSQ §0 (PSQ:21), §3.5 (PSQ:155), §3.6 (PSQ:175–178) | Present. |
| A20 | §14 G-1 third `raw-check-complete` fire site = PSQ §3.9 fresh epoch-stamped result, once per (cflow, epoch), replacing pre-TLBI slot; fact = "reached outcome OR vacuous"; strike producer-less `tlb_miss` payload | **PARTIAL** | Third fire site + vacuous carve-out: PSQ §3.4 (PSQ:148–149), §3.6 (PSQ:183), §3.9 (PSQ:208). Strike of `tlb_miss` payload is in **RAW spec** (LSQv2_LoadQueueRAW §1.1/§3.3, RAW:174), NOT one of these three — out of scope, so not a gap in these three. | The three specs correctly implement G-1's fire-site + carve-out. The `tlb_miss` strike lives in RAW (correct owner); not applicable to PSQ/StoreUnit/StoreSet. |
| A21 | §14 G-2 `StoreToDCacheReq` VLENB beat + per-byte bank-address map; D-Cache width → VLEN; g-5 CLOSED | PRESENT | PSQ §1.3 (PSQ:60), §3.5 (PSQ:159–160), §8 tombstone (PSQ:284) | Present. |
| A22 | §14 G-3 fourth VSQ-id pointer `retire_ready`; parent publishes two facts; VSQ walk ANDs `executed` | PRESENT | PSQ §1.2 (PSQ:52), §3.4 (PSQ:145,199), §3.8 (PSQ:199), §8 (PSQ:276) | Present (as facts/pointer). Parent publication table still lists only 3 + no `retire_ready` row — cross-spec gap `[g-21]`, see B/C. |
| A23 | §14 G-8 `promoted()` folded into visibility; `C_SMF` wake = `is_not_before(drain) ∨ is_not_before(visibility)` | PARTIAL | The folding lives in **LRQ §3.2 / RAW §3** (the `C_SMF` wake formula), not in these three; PSQ §3.6/§3.8 correctly state promotion advances `visibility` (PSQ:181,200). PSQ §8 `[g-21]` notes parent publication table lacks `retire_ready` + barrier clause. | The three specs align with G-8's *substance* (promotion = visibility advance); the literal formula is owned by LRQ/RAW. No contradiction. |
| A24 | §14 G-9 ORB data-only entry no new credit decrement; draws nsLsElem pool; accounted at STA | PRESENT | PSQ §3.0 (PSQ:112), §3.2 (PSQ:122), §3.7 (PSQ:191), §6 (PSQ:255) | Present. |
| A25 | §14 G-10 cancel-path `nsLsElem` return on `redirect_clean` payload `(tid, boundary_vsq_id, credit_return)`; PSQ `free_credits += credit_return`; **AMENDED arithmetic = outstanding credit, NOT raw ΣnsLsElem** | **CONTRADICTED (internal — see B1)** | PSQ §1.1 `redirect_clean` (PSQ:44) and §3.0 mutator 4 (PSQ:110) and §6 `test_redirect_clean.py`/`test_credit_owner.py` (PSQ:252,255) still say *"`credit_return` is the VSQ's sum of `entries[i].nsLsElem` over the canceled uops"* — the literal (non-conserving) ADR wording — while PSQ §3.7's interpretation flag (PSQ:191) states the conserving "outstanding-credit" composition and `[g-20]` records the literal reading over-returns. | The three specs present TWO conflicting definitions of `credit_return` (literal ΣnsLsElem vs. conserving outstanding-credit). Flagged `[g-20]` but not reconciled internally. This is the headline BLOCKER. |
| A26 | §14 G-13 cross-line scalar high-side Nack/re-inject; `xhold` pipeline half; UQ holds only post-success high-side PA; re-inject at s0 pri 1 | PRESENT | StoreUnit §1.0 (SU:42–47), §2 `xhold` (SU:102), §3.6 #2 (SU:165–169), §6 (SU:233) | Present and detailed. |

---

## B. Internal inconsistencies

### B1 — BLOCKER: `credit_return` composition is defined two contradictory ways within the PSQ spec
- PSQ §1.1 `redirect_clean` (PSQ:44): *"`credit_return` is the VSQ's sum of `entries[i].nsLsElem` over the canceled uops (ADR §14 G-10)"*.
- PSQ §3.0 (PSQ:110) repeats the same "sum of `entries[i].nsLsElem`".
- PSQ §3.7 (PSQ:191) then says the literal sum *over-returns* an already-STA'd uop by exactly `nsLsElem−psLsElem`, and the conserving form is "outstanding credit at the cancel" (full `nsLsElem` for not-yet-STA'd, one per `psLsElem` for STA'd) — flagged `[g-20]` for ratification, but the two definitions coexist in the same document.
- Consequence: a canceller reading §1.1/§3.0 builds a different `free_credits` than §3.7's conserving form. The test obligations (PSQ:252,255) inherit the literal wording. **This is the exact non-conservation G-10 was meant to close.** Ruled as BLOCKER: a reader cannot tell which arithmetic is normative; the G-10 AMENDED composition is recorded only as an open flag, not applied to the normative interface text.

### B2 — MAJOR: intra-uop guard still lists the G-5-dropped site
- PSQ §0 (PSQ:18) and §3.3 (PSQ:131): *"cflow-vs-cflow matching (forward CAM, RAW violation query, **RAW registration eligibility**) requires …"*.
- ADR §14 G-5 explicitly removes "RAW registration eligibility" from the I16 site list ("registration has no store candidate to compare against — H12"). The PSQ text was not updated to the narrowed list, so it names a guard site that ADR says does not exist. Either the PSQ is wrong or ADR §4's own list (which still shows the three sites at ADR:41) is stale — both need the G-5 narrowing applied consistently.

### B3 — MAJOR: StoreUnit's "ORB residency unobservable at s1" contradicts PSQ's `write_addr` return signature
- StoreUnit §1.2 C1-10a (SU:81) and §3.2 #1b (SU:128) argue the RAW s1 fire cannot tell PSQ-resident vs ORB-routed cflows because *"`write_addr`'s return carries entry links, no residency bit"*.
- But PSQ §1.1 `write_addr` (PSQ:40) returns entry ids as **`ps_idx` (PSQ slot) vs `orb_idx` (ORB slot)** — the index *space itself* is the residency discriminator. A `ps_idx` return IS PSQ-resident; an `orb_idx` return IS ORB-routed. Therefore the StoreUnit's "unobservable" claim is false against the PSQ interface as written. This undercuts the [g-19] "(α) add a residency discriminator" reading (it already exists as the index kind) and leaves the (β) "fire for every translated cflow" reading unjustified by the stated reason.

### B4 — MAJOR: StoreSetCL `storeList` never cleared on retire/drain → VSQ-id reuse breaks uniqueness invariant
- StoreSetCL §2 invariant #2 (SSCL:73): *"at most one live entry per `vsq_id`"*.
- StoreSetCL §3.4 (SSCL:110–116) clears `storeList` entries **only on `squash`** (walk + `clear_lfst`). Nothing removes an entry when its VSQ entry retires/drains/deallocs.
- StoreSetCL §8 `[M11]` (SSCL:186) acknowledges this: *"a VSQ-id reuse after a fully-drained dealloc inserts a second live entry with the same `vsq_id` and breaks §2 #2's uniqueness invariant … which edge owns the removal is not ruled."*
- This is an internal inconsistency between the stated invariant and the only-cancel removal path; flagged but unresolved. Severity MAJOR because the invariant is "normative, observable" and the reuse is routine (R4: a VSQ slot frees at drain).

### B5 — MAJOR (under-specified → latent inconsistency): RAW-check fire exactly-once vs re-promotion not ruled
- ADR §5 permits full bidirectional swap **including addr-ready evictions**, so the sequence STA (site i fires) → evict to ORB → re-promote (site ii fires again) is legal.
- PSQ §3.6 (PSQ:183) raises this as `[g-22]`: *"Exactly-once is not yet fully specified"*; it lists candidate rules (A: per-entry `raw_fired` bit + sticky fact; B: re-fire intended) and **adopts neither**.
- The reader-guard (PSQ:185–187) excludes a mid-flight eviction interleave but does NOT resolve whether a re-promotion re-fires the check or whether `raw_check_complete` is sticky. R5 needs the fact sticky (a `canWB`-set uop is squash-immune by I4). Unresolved → potential double-fire or a gate that re-opens. Flagged MAJOR under-specified.

### B6 — MAJOR: StoreUnit mixed hit/Nack vector uop under-specified (RAW under-registration risk)
- StoreUnit §3.2 #5 (SU:134) `[g-19b]`: a vector STA uop whose slot set is partly translated / partly Nacked is not ruled; taking the all-Nack path would **under-register the hit cflows' RAW** (they are alive in the PSQ with trustworthy addresses). Recorded as safe per-slot reading but NOT implemented as a mechanism. Latent inconsistency between §3.2 #1 (hit path) and #3 (Nack path) when both occur in one `write_addr` call.

### B7 — MINOR: StoreSetCL predictor sizes (`SSITEntries`, `LFSTEntries`, `StoreSetClearThreshold`, `strictResetPeriod`) have no Block §2 home
- StoreSetCL §0 (SSCL:24) flags `[g-22]`: Block §2 is declared the single source yet carries none of these predictor-family sizes. Internal inconsistency between the "single source" claim and the actual parameter locality. MINOR (cosmetic/parameterization).

### B8 — MINOR: parent publication table not updated to four frontiers + `retire_ready` + barrier clause
- PSQ §3.8 (PSQ:195,200) and §8 `[g-21]` (PSQ:296) note the parent §3.4 still lists three frontiers, no `retire_ready` row, and the `st_addr_ready` row lacks the barrier clause. This is cross-spec (parent owner), but these three specs' frontier consumers (RAW registration keyed on `visibility`, not `st_addr_ready`) depend on the parent publishing `retire_ready` correctly. MINOR-to-MAJOR cross-boundary gap; recorded.

---

## C. Unclear / under-specified / not self-contained

- **C1 — C1-10a (StoreUnit) "unobservable ORB half" is contradictory and unresolved.** The StoreUnit leaves the s1 RAW-fire-vs-ORB-routing in two readings (α/β) (SU:81,128) relying on PSQ's return not carrying a residency bit — but it does (ps_idx/orb_idx, B3). The spec is not self-contained: it punts the notice to the PSQ while the PSQ's interface already answers it. Needs a single chosen reading reconciled with PSQ §1.1.
- **C2 — G-10 `credit_return` arithmetic left as a flag, not a ruling (B1).** The normative interface text (§1.1/§3.0/§6) is the non-conserving literal; the conserving form lives only in §3.7's interpretation note. A reviewer cannot implement G-10 from these specs without resolving `[g-20]`.
- **C3 — G-1 exactly-once / sticky fact unruled (B5).** No chosen rule A or B; the RAW-fire re-promotion case is open. Affects R5's squash-immune `canWB` guarantee.
- **C4 — Mixed hit/Nack vector STA uop (B6).** No mechanism; flagged `[g-19b]`.
- **C5 — StoreSetCL `storeList` removal edge (B4).** No owner for the drain-time clear; `M11` open.
- **C6 — G-7 two-carrier `tlb_walk_done` not reflected in PSQ/StoreUnit's stale-rearm prose.** PSQ §3.9 says "re-arm matches by epoch" (consistent with the level carrier) but never states the per-request `tlb_hint_id` match vs per-tid epoch-level split. A reader of the three specs would not learn the split that G-7 mandated; the carrier lives in parent/LRQ.
- **C7 — `sq_phys_idx` re-key confirmation `[g-14]` still "to confirm".** PSQ §1 (PSQ:33), StoreUnit §1/§2, and the ADR all now state `sq_phys_idx` ≡ VSQ id, and the three specs agree (PSQ `sc_rec[vsq_id]`, StoreUnit `amo_rec[vsq_id]`). The "confirm" flag is stale — the re-key is actually applied consistently across all three. Low risk; the flag could be closed.
- **C8 — ORB `data-only` entry leak-check `[g-17]` is a test obligation, not a mechanism.** PSQ §3.2 (PSQ:122) asserts "no third case" but only provides test obligations. Acceptable (the two events are enumerated), but the "no third case" claim is not proven in the spec body.
- **C9 — D-Cache beat width wording.** PSQ §3.5 drain call shows `data[VLENB]` (PSQ:159) while the prose says "the D-Cache read/write data width aligns to VLEN" (PSQ:160). `VLENB`-wide = `VLEN` bytes (VLENB banks × 1 byte), so consistent, but the field name `data[VLENB]` vs width `VLEN` is potentially confusing for an implementer. Minor clarity gap.
- **C10 — `updateLFST` port name `[F-32]` still misnamed ("does not write the LFST").** StoreSetCL §5/§8 (SSCL:147,181) flags it; renaming touches the W4 pin shared with StoreUnit/parent and was never ADR-ruled, so it stays. Cross-structure coherence risk if a reader expects the name to match behavior.

---

## D. Coherence assessment (PSQ ↔ StoreUnit ↔ StoreSetCL)

**Names / keys — COHERENT.**
- `nsLsElem`/`psLsElem`: identical spelling and semantics across PSQ and StoreUnit. StoreSetCL correctly has no credit vocabulary.
- `sq_phys_idx` = VSQ id: PSQ §1 (PSQ:33) and StoreUnit §1/§2 (`sc_rec[vsq_id]`, `amo_rec[vsq_id]`) agree; entry ids are `ps_idx`/`orb_idx` (never used as the SC/AMO key). Consistent.
- `uop_id := (vsq_id, uop_idx)`: StoreUnit §1 (SU:29) is the single definition; StoreSetCL uses `vsq_id` per-uop and preserves `ss_dep.sq_idx`/`producer_sq_idx` as consumer-facing names with the alias declared (SSCL:17). Coherent.

**Payloads / interfaces — COHERENT (with one contradiction).**
- `updateLFST(vsq_id, ssid, storeSetHit)` called by StoreUnit STA s1 at `write_addr` edge (StoreUnit §1.2, SU:68) and received by StoreSetCL §1.1 (SSCL:46) and §3.3 (SSCL:101) — key, timing, and per-uop semantics match exactly.
- `write_addr` payload `(vsq_id, nsLsElem, slots…)` → returns `(ps_idx|orb_idx)` links: PSQ §1.1 (PSQ:40) ↔ StoreUnit §1.2 `write_addr` row (SU:66) agree.
- `set_can_wb`, `redirect_clean`, `store_addr_writeback`, `forward_query`, `reserve_credits`, `write_data`, `mark_stale` — PSQ caller/callee rows match StoreUnit's usage.
- **Contradiction:** StoreUnit's C1-10a "no residency bit on `write_addr` return" (B3) contradicts PSQ's ps_idx/orb_idx return — the one place the three specs disagree on a payload's meaning.

**Frontiers / credit flow — COHERENT in intent, cross-spec gap on publication.**
- PSQ produces `addr-visible / drained / cflow-resident / raw_check_complete` per-VSQ-entry facts and the four frontiers are published by the parent. StoreSetCL does not consume frontiers (it emits `mdp_wakeup` + is consumed by LRQ `C_MA`). The `retire_ready` fourth pointer and the barrier clause on `st_addr_ready`/`visibility` are pending the parent spec edit (`[g-21]`, B8/C8-area).

**ORB / credit ownership — COHERENT.**
- PSQ owns `free_credits` (R2), parent reads combinationally, four mutators, ORB data-only adds no 5th (G-9). StoreUnit never owns a credit counter. Consistent.

**AMO-DRAIN window emptiness — COHERENT.**
- StoreUnit §3.3 #3 (SU:140) and PSQ §3.8 (PSQ:202) both key on `sq_snap` (pre-own-reserve VSQ id) and `is_not_before(frontier, sq_snap)`; the "provably empty forward window" is reconstructed consistently.

**Verdict:** The three specs are mutually coherent on naming, key spaces, payloads, and credit ownership, with two real defects: (1) the `write_addr` return residency semantics contradiction (B3) and (2) the `credit_return` arithmetic contradiction (B1), plus several open under-specified items (B4–B6, C1–C6) that are flagged but not ruled.

---

## E. Top findings summary (severity)

1. **[BLOCKER] B1 — `credit_return` defined two contradictory ways** inside PSQ (literal Σ`nsLsElem` in §1.1/§3.0/§6 vs. conserving "outstanding-credit" in §3.7/`[g-20]`); G-10's AMENDED arithmetic is not applied to normative text.
2. **[MAJOR] B2 — intra-uop guard still lists G-5-dropped "RAW registration eligibility"** at PSQ §0/§3.3; ADR §14 G-5 narrowing not applied to PSQ wording.
3. **[MAJOR] B3 — StoreUnit's "ORB residency unobservable at s1" contradicts PSQ's `write_addr` return** which already discriminates `ps_idx` vs `orb_idx`; undermines the [g-19] α/β split.
4. **[MAJOR] B4 — StoreSetCL `storeList` cleared only on squash**, never on drain → VSQ-id reuse breaks the §2 #2 uniqueness invariant (`[M11]` open).
5. **[MAJOR] B5 — RAW-check fire exactly-once vs re-promotion unruled** (`[g-22]`); re-promotion under full bidirectional swap may double-fire or un-stick `raw_check_complete`, threatening R5's squash-immune `canWB`.
6. **[MAJOR] B6/C4 — mixed hit/Nack vector STA uop under-specified** (`[g-19b]`); hit cflows' RAW can be under-registered.
7. **[PARTIAL] A5/A20/A23 — G-1 fire-site+carve-out and G-8 visibility-fold are faithfully present**; only the literal G-8 `C_SMF` formula (LRQ/RAW owner) and the G-7 two-carrier split (parent/LRQ owner) are not restated in these three — acceptable cross-ownership but deferred.
8. **[MINOR] B8/C6 — parent publication table still 3 frontiers, no `retire_ready`, no barrier clause** (`[g-21]`); these three specs' frontier consumers depend on the parent being edited.
9. **[MINOR] B7 — StoreSetCL predictor sizes lack a Block §2 home** (`[g-22]`); "single source" claim inconsistent.
10. **[LOW] C7 — `sq_phys_idx`≡VSQ id re-key is actually applied consistently** across all three; the `[g-14]` "confirm" flag is stale and should be closed.
11. **[LOW] C9 — drain beat field `data[VLENB]` vs width `VLEN`** naming could confuse an implementer though numerically equal.
12. **[LOW] C10 — `updateLFST` misnamed (never writes LFST)** (`[F-32]`); rename never ADR-ruled; cross-structure confusion risk if name taken literally.

**Bottom line:** Faithful-update of the cflow/free-list/ORB/credit/AMO/G-1/G-2/G-3/G-9/G-10/G-13 mechanism set is largely present and coherent across the three specs. The set is **not implementation-ready** on two counts: the `credit_return` arithmetic contradiction (B1) and the `write_addr`-return residency contradiction (B3), plus four open under-specified items (B4–B6, C6) that ADR §14 left as flags rather than rulings. These match the ADR's own "spec set closed claim DOWNGRADED" status note (ADR:137).

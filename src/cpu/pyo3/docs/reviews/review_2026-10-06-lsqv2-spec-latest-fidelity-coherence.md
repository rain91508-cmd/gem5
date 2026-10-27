# Review: LSQv2 spec set — latest-state fidelity + coherence (2026-10-06)

**Scope.** Complete, independent document review of the LSQv2 spec set at HEAD
(`eabc1d9e62`), covering the wave-2 delta (`f06637c91..HEAD`: `86d4dfb177`
ADR §14 seven amendments + §15 R1–R5 grill; `62797e0b89` wave-2 fix pass —
12 ruling amendments + ~92 findings; `148ebc5a0b` [g-*] grill, all 36 flags
ruled (ADR §16+§17); `0443565e1c` grill pass applied + ADR §18; `eabc1d9e62`
ADR §19, the final two flags) against the design authority **ADR 0043**
(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`,
Status: **Accepted**, 8 sections: Q1–Q40 (§1–§11) · R1–R4 (§12) · R5/R6 (§13) ·
G-1…G-13 + amendments (§14) · R1–R5 (§15) · the `[g-*]` grill, all 36 flags
(§16–§17) · three closing rulings (§18) · two final rulings (§19)) and the
related **plan-set** `2026-10-03-plan-set-lsq-v2-refinement.md`.

**Method.** Coordinator + six independent worker agents (fidelity §§14–15,
fidelity §§16–17, fidelity §§18–19 + morning-defect re-verification,
consistency hunt, coherence + gap-register audit, record integrity), all
docs-only. Spec-first methodology per `.trae/skills/pyo3-debug/IMPORTANT.md`;
ADR supersession checked (ADR 0043 Accepted/live; ADR 0041's PSQ-slot
placeholder shape superseded for pure placeholders; ADR 0042 positions-as-age-keys
live). The morning review
`review_2026-10-06-lsqv2-spec-3commit-fidelity-coherence.md` (which covered the
state at `f06637c91` and found 3 HIGH + 12 MEDIUM + 6 LOW + 1 carried-over)
was used **only as a verification checklist** — every verdict below was
re-derived from ADR 0043 and re-confirmed by direct grep at HEAD. Reviewed at
HEAD `eabc1d9e62`. Out of scope: `2db9ff03c0`/`ceface7646` (ADR-0050 D5
model-code change to `bpred_unit_v2_cl.py`) — noted as a boundary only.

---

## Headline verdicts

- **Q1 — Fidelity: FAITHFUL, with qualifications.** Every ruling in ADR 0043
  §§14–19 (seven §14 amendments, §15 R1–R5, all 36 §16–§17 `[g-*]` flags, three
  §18 closings, two §19 finals) has a normative spec home, correctly stated,
  with supersessions struck. Qualifications: the g-8 tombstone exists only in a
  fixlog (not in any spec); g-V8's caller-half (`seqnum` on VectorLSQ's
  `alloc_slot` row) is an open residual recorded as a follow-up; the
  g-store-pc-carrier wiring is incomplete (§18's "StoreSetCL resolves `pc`"
  has no documented retention field, and RAW §8's own body contradicts its
  closure title).
- **Q2 — Consistency: NOT fully consistent.** 3 HIGH + 10 MEDIUM live defects,
  plus a new stale-text class: the §18/§19 passes updated mechanism rows but
  missed §8 open-items rows and §0 headers, leaving ~14 live sentences that
  declare already-ruled flags OPEN (files internally contradictory). The known
  failure mode persists — superseded semantics under surviving names — now in
  bookkeeping form.
- **Q3 — Coherence: 2 of 3 chains HOLD; the third is NARROWED, not closed.**
  AMO-DRAIN non-deadlock and R1-amended liveness re-derive cleanly. The R4
  no-aliasing amendment is faithfully stated (VSQ §3.3b, Block I19) and is the
  honest form of closure the morning review asked for — but it pushes the gap
  into an unproven sizing claim (no reference enumeration, no pinning lemmas;
  `< VSQSize/2` vs "spans ≥ N" terminology wrinkle). The "ZERO OPEN FLAGS"
  claim is **FALSE as a textual claim**: 8 stale STILL-OPEN sites, 1 unaccounted
  flag (g-P1), 1 real wiring residual (g-store-pc-carrier), and 2 unflagged
  wave-2 defects — an **inverted `is_before` formula** in the set's single
  predicate definition (the most serious new find) and `is_after` used but never
  defined.
- **Q4 — Closure: NOT justified as stated.** Mechanically, every flag is ruled
  (except the g-store-pc-carrier wiring residual); textually, ~14 live
  sentences contradict the "grill list EMPTY" claim. The residual fix is small
  and bounded (Part E).

---

## Part A — ADR 0043 → spec fidelity map (new sections) + morning-defect re-verification

### A.1 §14 amendments (seven)

| Ruling | Spec home(s) | ✓/✗ |
|---|---|---|
| G-1 AMENDMENT: RAW age compare re-keyed on `vsq_id`, form (b) | RAW:22/:76/:110 (P0 `is_after(entries[i].sq_snap, S.vsq_id)`; pre-amendment `is_after(entry.rob, store.rob)` struck); PSQ:216/:218 ("Stated in both files") | ✓ |
| G-3 AMENDMENT: settled escape on `retire_ready` | PSQ:155 (§3.4) / :207 (§3.8); Parent:152 (§3.4 row); VSQ:118 (§3.2 #1b); single home of "drained ⇒ freed" named at Parent:152 | ✓ |
| F1-B / [g-22]: RAW fire once per (cflow, epoch), re-fire on re-promotion | StoreU:77–80 (§3.2 #1b); PSQ:191 (§3.6) / :216 (§3.9); RAW:21/:44 (§3.3); tombstones PSQ:326, VSQ:275 | ✓ |
| R4 AMENDMENT: no-alias rests on the ring-distance bound | VSQ:144–150 (§3.3b, "its home"); VSQ:17; Block:81 (I19), :496, :626 — free rule necessary-not-sufficient + counterexample + bound + hard assert + generation-tag alternative flagged undecided | ✓ |
| R3 AMENDMENT: `generation_alloc` returns `lrq_idx` per cflow | LRQ:38/:39 (§1.1); LoadU:71/:76 (§1.2); LoadU:99/:101/:104 (§2 — `lrq_entry_id` producer named) | ✓ |
| G-10 AMENDMENT: outstanding-only arithmetic, then §15 R1 overrides carrier | PSQ:199 (§3.7); VSQ:38/:47/:137/:240; PSQ:288 — "VSQ computes NOTHING credit-related (ADR §15 R1, superseding §14 G-10)"; `[g-20]` tombstoned VSQ:275, PSQ:325 | ✓ |

### A.2 §15 R1–R5

| Ruling | Spec home(s) | ✓/✗ |
|---|---|---|
| R1: PSQ computes the whole cancel return; `redirect_clean` = (tid, boundary_vsq_id), no `credit_return` field | PSQ:44/:199/:112 (§3.0 mutator 4); VSQ:240, PSQ:288 (G-10 SUPERSEDED both files) | ✓ |
| R2: zero-participation load uop completes vacuousy at alloc_slot/vec_exec_context | MB:89 (§3.2 #1) / :155; VLQ:86 (§3.2 #2) / :121 (§3.5 — "the two homes agree on the trigger") / :178 | ✓ |
| R3: `DTLBPorts = 7` | Block:206 (§2.2 — derivation supersedes the earlier 5) / :240 (§2.6) | ✓ |
| R4: cross-line scalar store = TWO ordinary cflows; UnalignQueue DELETED; `nsLsElem = 2` every scalar store | Block:56/:130/:135/:686; StoreU:92/:102/:103 (`~~uq~~`/`~~xhold~~` DELETED) / :168/:172/:267; PSQ:290/:316; RAR:174 (`[g-12]` tombstone); Parent:226; 0 live `uq`/`uq_pending` remnants; 0 scalar `nsLsElem=1` hits | ✓ |
| R5: G-11 free-at-accept scoped to VectorLSQ `uops[]` only | VecLSQ:70 (§2 — "SCOPE OF G-11") / :172; LoadU:107 (§2 — "NOT the record G-11 frees") / :257 | ✓ |

### A.3 §16–§17: all 36 `[g-*]` flags

Every flag verified with a normative home. Wiring: g-P5 (new parent W-row
`uop_drained(tid, vsq_id)`, Parent:78; PSQ:175 fire; VSQ:48/:103 consumer —
`[g-dealloc-source]` tombstoned PSQ:324, VSQ:273, Parent:263); g-1/g-P6
(Block:212, LQSupport:33, Replay:40/:166); g-15 (SU:123 normative home,
Block:413–414); g-16 (Parent:79 W4a); g-PE (PSQ:79/:195); g-L15 (LU:59,
Block:355–360); g-cc-split (SU:114/:116/:171/:177); g-V6 (MB:122–125); g-L11
(Block:48/:638, Parent:153, Replay:129 — drain disjunct DROPPED). Sizing:
ORBSize=PSQSize/4, NSQSize=MaxFlowNum, VecUopEntries=8, MaxThreads=1,
VLEN tiers (Block:166–230/:567/:634); g-22 StoreSet sizes (Block:173–175/:231/:568).
Behaviour: g-11 retired (PSQ:106/:307/:319, SU:248/:281); g-13 (VSQ:125/:218);
g-17 (PSQ:126/:261/:322); g-19b (SU:140/:231/:239); g-L13 `rar_reg` DELETED
(RAR:21/:72/:157/:177/:183, Replay:29/:39). MergeBuffer: g-V7 (MB:108/:144),
g-V8 (MB:46/:56/:66 — caller-half residual, see Part B), g-V9 (MB:114),
g-V10 (MB:84/:154). Call shapes: g-V4 (Parent:77 W19b, SU:70 — Block §3.6
class attribution, interface unnamed in Block); g-V5 (Parent:81/:98/:192,
VLSQ:221/:230); g-P4 (Parent:156/:258); g-P9 (Block:344); g-P7 (Parent:133,
SS:184); g-P2 (Parent:58, SU:253); g-18 (SU:53/:270/:283/:298, Block:260/:267 —
**closes the morning's M-12 mis-claim**); g-L14 (Replay:67/:158/:251, LU:60/:212);
g-L12 (Replay:87/:243/:249); g-frag1 (SU:285, Block:251); g-21
(Block:546/:556/:645); g-testplan (Block:421/:573/:643); g-V4-adjacent split
(SU:82, VSQ:272, PSQ:323). Register integrity: g-21/g-22/g-V4-adjacent each
single-meaning now; the 6 register-vs-spec disagreements resolved (g-15, g-18,
g-P4, g-V5, g-P2, g-19/g-19b). Partial: the g-8 tombstone exists only in
`fixlog_2026-10-06-grill-block.md:45`, not in any spec.

### A.4 §18–§19

| Ruling | Spec home(s) | ✓/✗ |
|---|---|---|
| g-9: `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0 | Block:213 (§2.3); StoreSetCL §8:204 (CLOSED); TB:24 (CLOSED); TB:113 (static-config read) — but StoreSetCL §5:149 and TB §8:113/:115 contradict (see Part B) | ✓/stale |
| accept_vec_uop naming pin: convention, both names kept | VecLSQ:60 (§1.1 — stated as convention with LRQ/`enqueue` precedent); VecLSQ:232 (§8 #7) | ✓ |
| g-store-pc-carrier: PSQ fires present `vsq_id`; StoreSetCL resolves `store_pc` | RAW §8:215 (CLOSED title); StoreSetCL §1.1:45 (`alloc_store` args) — but the body is "Left open and flagged" and no `pc` retention field is documented (see Part B) | partial |
| g-7: `bc_free_sq_entries` = `min(VSQ-free, floor(free_credits / 2))`, contract `== 0 ⟺ rdy()` refuses one more scalar store | Parent §3.4:143 / §8:254; PSQ:54 (§1.2); Block:286 (§3.1) — but stale OPEN texts (see Part B); `test_backward_bus_sq.py` does not exist (ADR's test claim unbacked) | ✓/stale |
| g-10: `barrier_processed` setter = parent's rob-keyed ROB-head walk | VSQ:39 (§1.1) / :168 (§3.6); Parent:139 (§2) / §8:255; Block:528 (§6.5) — but stale OPEN texts (see Part B) | ✓/stale |

### A.5 Morning-defect re-verification (from `review_2026-10-06-lsqv2-spec-3commit-fidelity-coherence.md`)

| ID | Morning defect | Now |
|---|---|---|
| H-1 | G-10 raw-Σ operative sentences | **FIXED** — VSQ:38 "computes NOTHING credit-related"; old §3.3 sum deleted (VSQ:137); PSQ:199 outstanding-only; 0 live `sums entries[i].nsLsElem` |
| H-2 | RAW:168 pre-G-6 nuke phrasing | **FIXED** — RAW:179/:187 reworded per G-6 |
| H-3 | R4 no-aliasing asserted, not derived | **NARROWED** — amendment faithfully stated (VSQ §3.3b, Block I19) with counterexample + ring-distance bound + hard assert + adversarial test obligation (`test_r4_retire_vs_free.py`, VSQ:217); the generation-tag alternative is an explicitly undecided architect choice. The gap moved from "invalid inference" to "valid inference ⇐ unproven sizing": no enumeration of "live references" for the assert's max, and the two pinning lemmas (in-order retire pins dealloc ≤ unretired load's `sq_snap`; visibility pins dealloc below surviving RAW registrations' `sq_snap`) are unstated. Also a terminology wrinkle: bound stated as `< VSQSize/2` (= 64) vs "spans ≥ N", N = VSQSize (= 128) — safe direction, 2× apart. |
| M-1 | `set_reservation` arity | **FIXED** — LoadU:83 4-arg form; LoadU:200 call site; §8:289 tombstone |
| M-2 | C-9 load-half home | **FIXED** — LoadU:207 raise in the AMO section (+ LoadU:269 test obligation); not in the §3.1 s0 four-way as suggested, but the home exists |
| M-3 | `write_data` arity/order | **STILL PRESENT** — PSQ:41 `(tid, entry_id, byte_lanes, data)` vs StoreU:72 `(entry_id, byte_lanes, routed data)`, StoreU:144 `(entry_id, data, byte_lanes, …)`, StoreU:165 `(entry_id, byte_lanes, routed_bytes)`; no wave touched it |
| M-4 | Block `execute_store_data` row | **FIXED** — Block:268 dual-marked with StoreUnit §1.1 authority |
| M-5 | TB `[g-5]` | **FIXED** — TB:22/:107 CLOSED with the G-2 ruled shape |
| M-6 | I16 §0 summaries | **FIXED** — PSQ:18 / StoreU:18 strike the third site |
| M-7 | RAW:70 dangling `lrq_idx` | **STILL PRESENT** — the row (now RAW:77) still documents `lrq_idx` as "the housing LRQ entry" with no caveat; `grep -i dangling` in RAW = 0; Replay:115 asserts the G-6 position while the promised RAW-side caveat never landed |
| M-8 | ADR §13:128 stale G-6 sentence | **STILL PRESENT** — ADR:128 still reads "the load replays from its LRQ entry's stored VA", the exact phrasing G-6 struck; G-6 at ADR:144 directs the reword |
| M-9/M-10 | `[g-21]`/`[g-22]` collisions | **FIXED** — each single-meaning now (g-21: parent's monotonicity; g-22: StoreSet's four predictor sizes); PSQ:326/:328 and VSQ:263/:278 retire the false uses |
| M-11 | `[g-dealloc-source]` mis-claimed | **FIXED** — properly closed via g-P5's `uop_drained` W-row (Parent:78/:194, VSQ:273/:48, PSQ:175/:263) |
| M-12 | g-18 overstated closure | **FIXED** — genuinely closed by §17's explicit approval (SU:53/:270/:283/:298, Block:260) |
| L-1 | VLQ:192 residuals note | still present (stale) |
| L-2 | PSQ:118 "to fix" note | FIXED |
| L-3 | Block:215 L10 residual flag | still present (VecLSQ §8 #6 now CLOSED; Block's note stale) |
| L-4/L-5/L-6 | fixlog record staleness / register location | still present (record-only) |

---

## Part B — Consistency defects (Q2)

### HIGH

**H-A — the `is_before` formula is inverted (Block §0:57, replicated RAW §0:23).**
The row defines `is_before(a, b) ≡ 0 < ((a − b) mod 2·N) < N` — "`a` is strictly
**older** than `b`". This contradicts the row's own prose
(`is_not_before(frontier, sq_snap)` reads "the frontier has advanced **to or
past** `sq_snap`") and ADR 0042's HW shape
(`0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize` for "store O older
than the load", i.e. `is_before(a,b) ⟺ 0 < ((b−a) mod 2N) < N`). Counter-case
F=12, S=11: (12−11) mod 256 = 1 ∈ (0,128) ⇒ `is_before` TRUE ⇒
`is_not_before` FALSE — contradicts the prose. This is the set's **only**
predicate definition and ~71 use sites follow the prose convention; it was
**introduced in the wave-2 pass** (`62797e0b89`). One-character-class fix:
`(a−b)` → `(b−a)`.

**H-B — RAR §0's g-P3 bullet still names `rob_idx` as the violation age key;
§3.4's own row says `lq_idx` (H18 residue).**
`RAR:19`: "RAR's only age key is the registered entry's `rob_idx` (cyclic
half-range compare, §3.4)". `RAR:71` (the `entries[i].rob_idx` row): "**NOT the
violation age key (H18)** … `is_after(entries[i].rob_idx, Q.rob_idx)` is
**false for two siblings** … The age key is `entries[i].lq_idx` (next row)".
The §0 summary cites §3.4, which contradicts it. An implementer building the
violation age compare off §0 gets a compare that is vacuously false for two
sibling uops of one instruction — the intra-instruction RAR violation never
fires. The H18 re-key landed in §3.4 but not the §0 summary.

**H-C — `execute_vec_load` has two payload shapes: the ruled g-L15 10-arg form
vs a stale 8-arg form.**
Ruled: `Block:355` / `LU:59` —
`(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN],
old_vd[VLEN], mb_index, lq_idx)`. Stale: `Parent:55` (W2) /
`VectorLSQ:47` — the same 8-arg tuple **without** `mb_index`/`lq_idx`.
The parent's W2 row is the issue-router edge; missing `mb_index`/`lq_idx` means
the ruled dispatch-latched echoes never reach the coalesce stage — breaking the
`lq_idx` record-key bridge and the `mb_link` join. `uop_idx` (M18) is present at
all four sites, so this is an arity defect, not an M18 regression.
`execute_vec_store` is consistent everywhere.

### MEDIUM

**M-A — LRQ §0 keeps two "RAR back-reference" statements after g-L13 deleted
`rar_reg`.**
`Replay:28`: "…the LRQ only **holds the back-reference** (§2 `rar_reg`, G-4)."
`Replay:9`: "**§14 G-4** (RAR owns the registration's LIFETIME — §2's `rar_reg`
is a back-reference only)". vs `Replay:29` (one bullet later): "**The RAR
association lives in RAR's own field**; this structure keeps NO back-reference
(…**`rar_reg` is DELETED, not retained**)". Two statements in one file, one
bullet apart, assert opposite mechanisms; honoring the stale two re-introduces
the deleted field. (The parent's W6a row and Block carry the deletion
correctly.)

**M-B — `write_data` arity/order (carried over, untouched by any wave).**
PSQ:41 callee: `(tid, entry_id, byte_lanes, data)`; StoreU:72
`(entry_id, byte_lanes, routed data)`; StoreU:144
`(entry_id, data, byte_lanes, sc_outcome=none, cbo_zero)`; StoreU:165
`(entry_id, byte_lanes, routed_bytes)`. The only remaining morning
mechanism-interface defect. (Related LOW: StoreU's callers also drop the
callee's `tid` prefix — notation-level, ports are per-instance, but the set's
own convention spells `tid` on comparable calls.)

**M-C — RAW:77's dangling `lrq_idx`: G-6's "fix RAW §2" never applied.**
Still documents `lrq_idx` as "the housing LRQ entry" with no caveat, while
Replay:115 asserts the G-6 position (entry freed at completion; `lrq_idx`
meaningless at nuke time). Morning M-7, still present.

**M-D — ADR §13:128 never reworded per G-6.**
Still reads "the load replays from its LRQ entry's stored VA" — the exact
phrasing G-6 struck (G-6 at ADR:144 directs "Reword ADR §13 R5"). LoadUnit was
reworded; the design authority was not. Morning M-8, still present.

**M-E — g-store-pc-carrier: title says CLOSED, body says "Left open and
flagged".**
RAW §8:215: "`[g-store-pc-carrier]` — CLOSED: RULED by ADR §18… What remains
is the payload's other two store fields… **Left open and flagged**… the loss
is the **MDP training call** for PSQ-side-fired nukes". `nuke_out` declares
`(store_rob_idx, store_pc)` with no `vsq_id`; `StoreSetCL.violation` takes
`(store_pc, load_pc)`; parent W7 states no `vsq_id`→pc resolution. §18's
"StoreSetCL resolves `pc` from `storeList`" never landed as wiring — and the
documented `storeList` entry `{valid, vsq_id, ssid, rob_idx, addr_ready}`
retains no `pc`. Predictor-quality only (the nuke itself is unaffected), but a
genuine open residual under a CLOSED title.

**M-F — g-P1 has no closure record anywhere.**
"Flagged, not resolved" (LQSupport §1.1a:41, §8:158); absent from ADR §§16–19
and the register's closure list. Substance is settled (ORB policy homed in PSQ
§3.6; LQSupport owns only the free-list primitive), but it is the one flag
with no closure record.

**M-G — `is_after` is used but never defined.**
RAR §3.1/§3.3/§3.5, Replay §3.2, StoreSetCL §3.4 use it; Block §0 calls it
"the distinct `is_after`" with no formula. (Companion to H-A: once the
`is_before` inversion is fixed, `is_after` needs its formula too.)

**M-H — `VEC_LFST_ENABLE` interface row never landed in StoreSetCL §5.**
ADR §18: "StoreSetCL §5 gains the interface row". What landed is the §5:149
prose bullet — no tabular interface row for the static-config input exists in
§5 or §1.1.

**M-I — `test_backward_bus_sq.py` does not exist (unbacked ADR §19 claim).**
ADR: "Contract stated; `test_backward_bus_sq.py` asserts `publish == 0 ⟺ rdy()`
refuses a scalar store at the boundary." `find` = 0 hits; Parent §6's
`test_status_aggregation.py` covers backward-bus fields vs child state but no
obligation asserts the boundary contract.

**M-J — PSQ:218 cites a non-existent RAW line.**
Its motivation paragraph cites "`RAW:41`/`RAW:102`'s
`is_after(entries[i].rob_idx, S.rob_idx)`" as current text; no RAW line
contains that form (the operative P0 is `is_after(entries[i].sq_snap,
S.vsq_id)` at RAW:110). The ruling statement in the paragraph is correct; the
citation is stale. (Same class: Parent:250's uncorrected "PSQ §3.9 and RAW §3.3
both cite the parent's W4a" framing — the P fixlog itself corrected this;
RAW:37/:44's prose wobbles "the age uses `rob_idx`".)

### LOW (editorial / stale notes — the §18/§19 tombstone-vs-body class)

~14 live sentences declare already-ruled flags OPEN, because the §18/§19 passes
applied rulings to mechanism rows but missed §8 open-items rows and §0 headers:
- **g-7 (ruled §19):** VSQ:9 (header), VSQ:264 (§7 census), VSQ:279 (§8 —
  "**[g-7 — STILL OPEN**; the parent's]… **Not ruled by ADR §16/§17**"),
  PSQ:175, PSQ:317 (§8) — while PSQ:54 / Parent:143 say RULED.
- **g-10 (ruled §19):** VSQ:269 (§8 — "**[g-10 — STILL OPEN**; the parent's]"),
  VSQ:9, Block:48/:385, Block:584 (§7 census) — while VSQ:39/:168 /
  Parent:139/:255 / Block:528 say RULED.
- **g-9 (ruled §18):** StoreSet:20/:25/:149 ("**remains open and is this spec's
  only open flag**" — self-contradictory in one line, since §8:190/:204 say
  CLOSED), StoreSet:184/:189, TB:7 (header), TB:107/:115 ("g-9 OPEN — the grill
  does not rule it" — internally contradictory section).
- **g-14 (settled):** VSQ:271 (§8 — "**[g-14 — STILL OPEN**; a register-side
  confirmation]") — while PSQ:318 and StoreU:296 carry struck tombstones and
  the external register lists it closed.
- **g-P4:** Parent:156 ("Flagged for ratification") vs Parent:258
  ("RATIFIED… CLOSED") — the register already lists it closed.
- Also: RAW:44 vs RAW:215 stale forward reference (§1.1 "see §8's open item"
  vs §8's own closure note); PSQ:261 bare `credit_return` name (post-R1
  naming ambiguity, not a live field); Block:215 L10 residual (morning L-3);
  VLQ:192 residuals note (L-1); L-textpass §4.B.1/B.2 false-at-HEAD
  (L-4); textpass-S `grep 'three fire sites'` recipe (L-5); gap register
  still external, `audit_2026-10-04-gate2-consolidated.md` (L-6); g-8 tombstone
  only in `fixlog_2026-10-06-grill-block.md:45`; g-V8 caller-half
  (`seqnum` missing on VectorLSQ §1.2's `alloc_slot` row, VLSQ:55) recorded as
  the one cross-file follow-up in §8 #3; ADR §4's still-three-site guard
  paragraph and ADR §2:29's VectorLSQ-free text (G-5/G-11 rewords not applied
  in-place in the ADR).

### Verified clean

Zero live `rob_idx` age compares in RAW (G-1 re-key complete); credit ownership
(R2) set-wide; `uop_idx` on vector ports; UnalignQueue remnants (0 live; only
deletion notes + g-frag1's kept bit); scalar `nsLsElem=2` set-wide (0 `=1`
remnants); W6 citations (no dangling); visibility keying (all 82 hits key on
the visibility condition); g-P5 `uop_drained` payload/timing agreement;
`data_ready_frontier` five-frontier enumeration; DTLBPorts=7 census;
§14 R4 amendment stated identically in VSQ §3.3b and Block I19.

---

## Part C — Clarity, self-containedness, coherence (Q3)

### Load-bearing correctness chains (re-derived from the specs)

**(i) AMO-DRAIN non-deadlock via `sq_snap` — HOLDS.**
`sq_snap` = VSQ alloc frontier sampled **before the instruction's own SQ/LQ
halves reserve**; dispatch allocates the **SQ half first** (parent W18a/§3.7,
Block:376) ⇒ own SQ half lands at `vsq_id ≥ sq_snap`. Block §6.3 (502–506) and
LoadUnit §3.9 (201–203) state the identical two-precondition proof:
(a) `drain_frontier ≥ sq_snap` ⇒ every `vsq_id < sq_snap` has left the PSQ
(frontier = oldest not-fully-drained; forward CAM matches PSQ-resident only,
ORB never forwards); (b) the own half is excluded by the `sq_snap` boundary
itself — no self-skip field. VSQ §3.3a produces the frontier and cross-refs the
proof; RAW §0:18 states the consequence. "No new term" is literal. Complete as
stated.

**(ii) R1-amended liveness via ORB-no-drain — HOLDS.**
(1) ORB has **no D-Cache interface** — drain issues `dcache_store_pa_req` for
PSQ-resident entries only (PSQ §3.5:161); promotion is the sole path to memory.
(2) **promote-oldest/evict-youngest** (PSQ §3.6:183–186) keeps the PSQ holding
the oldest in-flight cflows. (3) Oldest store is PSQ-resident ⇒ amended gate
satisfiable: `executed` (progress assumption), PSQ-resident (policy),
check-complete (three fire sites STA/promotion/§3.9 + `has_exception` vacuous
carve-out + reader-guard excluding mid-flight-eviction races). (4) canWB ⇒
drain ⇒ free slot ⇒ promote-next is the monotone step; starter guaranteed (PSQ
fills before ORB; ORB park bounded by G-9 + §3.0's four credit mutators). Stated
at PSQ §3.5/§3.6, Block I18, VSQ §0(d)/§3.2. Complete as stated. (Nit: "oldest
*eligible*" leaves "eligible" implicit; the reader-guard paragraph bounds
transient ineligibility.)

**(iii) R4 no-aliasing — NARROWED, not closed.**
The §14 R4 amendment is faithfully stated (VSQ §3.3b "its home", Block I19,
VSQ §0-R4, Block §6.2 step 6): free rule necessary-not-sufficient + the
concrete counterexample (head-early retire + drain outrunning a younger
in-flight load), the ring-distance bound as the sufficient condition, the hard
assert `surviving-reference span < VSQSize/2`, the adversarial test obligation
(`test_r4_retire_vs_free.py`, VSQ:217), and the generation-tag alternative
flagged as an explicitly undecided architect choice. This is the honest form of
closure the morning review asked for ("prove the lemma **or rule**") — the
architect ruled, and the ruling is normatively homed. But the gap moved, not
closed: the supporting sentence ("`VSQSize = 128` vs `PSQSize = 64` (2×
headroom)… comfortable in practice") is a plausibility note, not a derivation.
Exact missing pieces: (1) an enumeration of "live references" for the assert's
max (without it the assert isn't implementable as a test); (2) the two pinning
lemmas — in-order retire pins dealloc at/below any unretired load's `sq_snap`,
and the visibility condition pins dealloc below any surviving RAW registration's
`sq_snap`. The gap is now "no-alias ⇐ ring bound (valid inference) ⇐ sizing
(unproven)". Terminology wrinkle: bound stated as `< VSQSize/2` (= 64) vs
"spans ≥ N", N = VSQSize (= 128) — safe direction, 2× apart; "half the ring"
is ambiguous (128-id ring vs 256 compare space).

### Gap-register audit

**"ZERO OPEN FLAGS" is FALSE as a textual claim.** Classes:

**A. Stale STILL-OPEN bookkeeping — 8 sites** (mechanism ruled, §7/§8 census
text not updated): g-7 (PSQ §8:317, VSQ §8:279/:264/:9, Block §7(f):584);
g-10 (VSQ §8:269/:9, Block:48/:385/:584); g-9 (StoreSetCL §5:149/:20/:25/:184/:189,
TB:7/:107/:115); g-14 (VSQ §8:271); g-P4 (Parent:156 vs :258). Root cause: the
§19 commit updated mechanism sections but not the §7/§8 census text; the stale
notes cite "not ruled by §16/§17" / Block §7(f)'s "remain open", which §§18/19
superseded.

**B. Genuinely open / unaccounted:** (1) RAW §8's `[g-store-pc-carrier]`
residual — title CLOSED, body "Left open and flagged" (predictor-quality, M-E
above); (2) g-P1 — "Flagged, not resolved", no closure record anywhere
(substance settled, M-F above).

**C. ID integrity — PASS.** g-21, g-22, g-V4-adjacent each single-meaning;
g-8 tombstoned (zero spec occurrences; tombstone in the external register);
g-19c, g-19-carry single-use. No new collisions.

**D. The 6 register-vs-spec disagreements (§17) — 5 resolved, 1 partial:**
g-15, g-18, g-V5, g-P2, g-19/g-19b resolved; g-P4 partial (§8 closed, §2:156
inline note stale).

**E. Unflagged wave-2 holes:** (1) inverted `is_before` formula (H-A — the most
serious new find); (2) `is_after` used but never defined (M-G); (3) the
g-store-pc-carrier residual (M-E). Checked and clean: `uop_drained` ordering vs
drain frontier (W20 names all three consumers); `data_ready_frontier` producer
(PSQ `dataValid` → parent fold; scope caveat honestly recorded).

**F. Register location — still external** (morning L-6 partially addressed):
authority remains `docs/reviews/audit_2026-10-04-gate2-consolidated.md`; Block
§7(f) is the new in-spec sweep joining flags against it, but its counts are
stale (says g-7/g-9/g-10 remain open).

### Clarity

New §14–§19 terms (`ring-distance bound`, `settled escape`, `uop_drained`,
`data_ready_frontier`, `outstanding credit`, `vacuous completion`) are each
defined once in the ADR amendments and used consistently (5/17/10/31/41 hits,
no conflicting senses); no used-before-defined found. **Defined-twice-incompatibly:**
(1) the `is_before` formula vs its prose vs ADR 0042 (H-A); (2) the R4 bound
as `< VSQSize/2` vs "spans ≥ N". `is_after` is used-before-defined (M-G).

**Self-containedness:** implementable as written except where the register is
corrupted — the ~14 stale OPEN sentences, the g-store-pc-carrier wiring gap,
and the H-A formula inversion cannot be resolved by an implementer without the
architect.

---

## Part D — Record integrity (commit / fixlog / review claims vs reality)

**Mechanism claims: sound. "Cleaner-than-actual" certification persists in
narrowed, record-layer form.**

- Commit `0443565e1c`'s three cross-file defects: **CONFIRMED** — RAW's
  `vsq_id` re-key fully applied (0 live `rob_idx` age compares; `rob_idx`
  survives only as oldest-select tie-break + nuke anchor); zero dangling W6
  cites; parent W6a `rar_reg` removed — modulo `Replay:28`'s still-live
  "LRQ holds the back-reference (§2 `rar_reg`)" sentence (M-A).
- Commit `eabc1d9e62`'s unflagged `nsLsElem = 1` fix: **CONFIRMED** — landed at
  Parent:109; no other live scalar remnants.
- CRLF = 0 in all 15 specs: **CONFIRMED**. §0–§9 heading structure:
  **CONFIRMED** with nuance (all 15 have §0–§8; only the Block spec has §9 —
  the convention is intact and uniform).
- Fixlog claims: **9/9 sampled claims confirmed** (block B1–B3, S-psq S1–S3,
  P-parent P1–P3). `response_2026-10-06-lsqv2-wave2-reviews.md`: **5/5
  headline claims confirmed** (MC-13 re-key, F1-A settled escape, MC-12 parent
  owns Q-5′ table, LOD-2 `lrq_idx` return, Class-A reader_guard).
- Morning Part-D items: **REPAIRED** — g-P4 now has an explicit ADR §17 ruling
  (ADR:188) with parent/TB tombstones; g-18 genuinely closed by §17's approval;
  the g-21/g-22 collisions closed by §17's register-integrity action.
- **REFUTED: "ZERO OPEN FLAGS" / "grill list is now EMPTY" as textual claims**
  (Part C). No mechanism question is actually open (except the M-E wiring
  residual), but ~14 live sentences contradict the certification.
- Dated-record notes (not defects): the S-psq/P fixlogs' "g-7 / g-10 genuinely
  OPEN — Left OPEN" entries are true pass-time records, superseded by §19; the
  `lsqv2-final-2026-10-06/` panels are reviews of the **old** (`f06637c911`)
  state — stale in several places (e.g. store-family.md's G-10 "VSQ computes"
  is superseded by §15 R1; its G-13 `xhold` by §15 R4's UQ deletion) and must
  not be cited as current.

---

## Part E — Recommended actions (ordered)

1. **Fix the HIGHs (mechanism-affecting):** H-A (invert the `is_before`
   formula at Block §0:57 + RAW §0:23, `(a−b)` → `(b−a)`); H-B (reword RAR:19's
   g-P3 bullet to `lq_idx`, matching §3.4); H-C (add `mb_index, lq_idx` to the
   `execute_vec_load` payload at Parent:55 W2 and VectorLSQ:47).
2. **Fix the MEDIUM interface/record defects:** M-B (`write_data` →
   `(tid, entry_id, byte_lanes, data)` set-wide); M-C (add the G-6 caveat to
   RAW:77's `lrq_idx` row); M-D (reword ADR §13:128 per G-6); M-G (define
   `is_after`'s formula in Block §0); M-J (fix PSQ:218's RAW citation);
   M-H (add the `VEC_LFST_ENABLE` interface row to StoreSetCL §5);
   M-A (strike Replay:28/:9's back-reference statements).
3. **Repair the gap register:** strike/replace the ~14 stale STILL-OPEN rows
   and §0 headers (VSQ §0/§7/§8, PSQ §3.5/§8, StoreSetCL §0/§5/§8,
   TestbenchInjection §0/§8); close g-P1's record (or tombstone it as
   settled-by-factoring); refresh Block §7(f)'s counts; land the g-8 tombstone
   in a spec file.
4. **Decide the two architect items:** (a) the g-store-pc-carrier wiring —
   either land §18's "StoreSetCL resolves `pc` from `storeList`" (document the
   `pc` retention field and the PSQ-side wire) or downgrade the closure to the
   honest predictor-quality residual; (b) the R4 ring-distance bound — either
   state the reference enumeration + the two pinning lemmas, or rule the
   generation-tag alternative.
5. **Record hygiene:** add the `test_backward_bus_sq.py` boundary-contract
   obligation (or retract the ADR's claim); refresh the stale cross-family
   notes (Block:215, VLQ:192); note the `lsqv2-final-2026-10-06/` panels as
   superseded-by-wave-2 so they are not cited as current.

None of the above re-opens a settled ADR mechanism — the architecture is
faithful and the mechanisms are homed. The remaining work is the inverted
predicate (H-A), three cross-file residues (H-B, H-C, M-A), the last untouched
morning interface defect (M-B), bookkeeping repair (the stale OPEN class), and
two architect decisions (pc-carrier wiring, R4 bound provability).

---

*Reviewed at HEAD `eabc1d9e62`. Docs-only review — no spec, model, or test file was modified by this review.*

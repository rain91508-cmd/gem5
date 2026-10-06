# Review: LSQv2 spec set — 3-commit fidelity + coherence (2026-10-06)

**Scope.** Complete, independent document review of the LSQv2 spec changes in
three commits — `edcbfe4d96` (ADR 0043 gather/scatter architecture + Gate-2
cflow-era re-audit of all 15 specs), `343ccf84b6` (Gate-2 review fixes + R5/R6
rulings), `f06637c91` (closure-review text pass + G-1…G-13 rulings, ADR 0043 §14)
— against the design authorities **ADR 0043**
(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`,
Status: **Accepted**, 14 sections: §1–§14, Q1–Q40, R1–R6, G-1–G-13) and the
related **plan-set** `docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`
(Rev S1–S3), plus the Phase-1 analysis reports A/B/C.

**Method.** Coordinator + six independent worker agents (fidelity §§1–7a,
fidelity §§8–14, consistency hunt, clarity/coherence + gap-register audit,
closure verification, record-integrity), all docs-only. Spec-first methodology
per `.trae/skills/pyo3-debug/IMPORTANT.md`; ADR supersession checked
(ADR 0043 Accepted/live; ADR 0041's PSQ-slot placeholder shape superseded for
pure placeholders; ADR 0042 positions-as-age-keys live). The prior review
`review_2026-10-06-lsqv2-spec-adr0043-fidelity-coherence.md` (which reviewed
`edcbfe4d96`+`343ccf84b6` and found 9 defects) was used **only as a verification
checklist** — every claim below was re-derived from ADR 0043 and re-confirmed by
direct grep at HEAD. Reviewed at HEAD `05e8cbfe5b`; the LSQv2 specs and ADR 0043
are byte-identical between `f06637c91` and HEAD (verified by
`git diff f06637c91..HEAD`), so this review covers the post-`f06637c91` state.

---

## Headline verdicts

- **Q1 — Fidelity: FAITHFUL, with 3 mechanism-level defects.** Every ADR 0043
  mechanism (§1–§14, Q1–Q40, R1–R6, G-1–G-13) and every plan-set/analysis item
  has a normative spec home, correctly stated, with supersessions struck —
  except: (a) **G-10's amended `credit_return` arithmetic is contradicted by the
  operative cancel-path sentences** (VSQ:38/:129, PSQ:191 still state the rejected
  raw-Σ form — credit over-return); (b) **C-9's misaligned-atomic raise has no
  load-half home** (LoadUnit s0 classification has no atomic term); (c) **G-6's
  "Reword ADR §13 R5" never landed** — the ADR itself now contains both the stale
  sentence and the ruling superseding it.
- **Q2 — Consistency: NOT fully consistent — 9 live contradictions**
  (3 HIGH incl. the G-10 and G-6 items above, 6 MEDIUM, 2 LOW; details in
  Part B). The known failure mode persists: superseded *semantics* under
  surviving *names*.
- **Q3 — Coherence: two of three load-bearing chains HOLD; the third has a GAP.**
  AMO-DRAIN/`sq_snap` non-deadlock HOLDS; R1-amended liveness via ORB-no-drain
  HOLDS; **R4 no-aliasing is asserted, not derived** — a concrete
  drain→reuse→alias interleaving is not ruled out by the stated premises
  (architect question). The `[g-*]` register is honest in intent but corrupted in
  two places (**g-21 and g-22 ID collisions**) and three claimed closures are
  disputed (g-18, g-dealloc-source mis-claimed; g-P4 partially stale).
- **Q4 — Closure: 8 of 9 prior defects FIXED; the "spec set closed" claim is still
  hedged — and the hedge is still needed.** M-2 (`set_reservation` arity) is
  still present and was never addressed by any wave. All 13 G-rulings have
  normative homes, but G-10's operative text contradicts its amendment.

**New defects found by this review: 3 HIGH, 12 MEDIUM, 6 LOW.**
Carried over (not new): 1 MEDIUM (M-2, from the prior review).

---

## Part A — ADR 0043 → spec fidelity map

"✓" = present, correctly stated, supersessions struck, verified by grep at HEAD.
File abbreviations: Block=`LSQv2_Block_Spec.md`, Parent=`LSQv2_LSQParentCL_SubBlock_Spec.md`,
LQSup=`LSQv2_LQSupport_SubBlock_Spec.md`, RAR=`LSQv2_LoadQueueRAR_SubBlock_Spec.md`,
RAW=`LSQv2_LoadQueueRAW_SubBlock_Spec.md`, Replay=`LSQv2_LoadQueueReplay_SubBlock_Spec.md`,
LoadU=`LSQv2_LoadUnit_SubBlock_Spec.md`, MB=`LSQv2_MergeBuffer_SubBlock_Spec.md`,
PSQ=`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, SSet=`LSQv2_StoreSetCL_SubBlock_Spec.md`,
StoreU=`LSQv2_StoreUnit_SubBlock_Spec.md`, TB=`LSQv2_TestbenchInjection_Spec.md`,
VecLSQ=`LSQv2_VectorLSQ_SubBlock_Spec.md`, VLQ=`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`,
VSQ=`LSQv2_VirtualStoreQueue_SubBlock_Spec.md`.

| ADR ref | Mechanism / ruling | Spec home(s) | Verdict |
|---|---|---|---|
| §1 | Instruction→LMUL uops→flows→cflows; cflow = one uop's active bytes in one 64 B line | Block:33; StoreU:120; LoadU:112–117; VecLSQ:83 | ✓ |
| §1 | Bank geometry (banks=VLENB, `bankaddr=log2(64/VLENB)`), one beat/cflow, bank-conflict splits | Block:33; StoreU:120; PSQ:60 | ✓ |
| §1 | Load-side symmetry (Vector-LDU coalesce, 1 translate + 1 beat/cflow, reverse bank map) | LoadU:116; Block:33/:463; Parent:64; Replay:204 | ✓ |
| §1 + B-6 | Operand delivery on execute ports (`base_vaddr`, `stride`, `idx_operand`, `vma_mask`, `old_vd`); ReadOperand Phase A; VectorLSQ never reads registers | Block:318–319/:323; LoadU:16/:59; StoreU:16; VecLSQ:48–53 | ✓ |
| §1 | Replay re-translates from LRQ stored address (live-entry only) | Block:323; LoadU:16; Replay:104/:204 | ✓ |
| §2 | Free-list PSQ; dispatch reserves `nsLsElem`; STA allocates `psLsElem`, releases `nsLsElem−psLsElem`; one VSQ entry/uop at dispatch | Block:39/:62; PSQ:16/:116; Parent:52/:102; VSQ:18 | ✓ |
| §2 | Masked-off flows allocate nothing; Q-2(b) retired; born-`vec_inactive` deleted | Block:62/:565; PSQ:16/:102/:165; VecLSQ:98/:177 | ✓ |
| §2 | B-5 `dest_vec_reg` on MB `alloc_slot`; B-9 `VStoreDataPorts`/`VStdEntries`; B-10 `VecUopEntries` | MB:45/:64; Block:184/:163/:327; StoreU:25/:158; VecLSQ:70/:164 | ✓ |
| §2a (Q5) | Drain in VSQ program order; K=`DcacheWritePorts` beats; `storesInFlight`=allocated cflows; I4 at uop granularity | PSQ:153/:54; Block:363/:482; VSQ:46/:103 | ✓ |
| §3 | VSQ-id age matrix; PSQ entry carries VSQ id; linked entries, VSQ holds link head | Block:40; PSQ:68/:93; VSQ:103 | ✓ |
| §4 | Uniform `{line PA, 64-bit bitmap}` key; youngest-match; `C_SMF`; RAW line-granular one slot/cflow | PSQ:18/:138/:180; Replay:128; StoreU:18/:120 | ✓ |
| §4 + G-5 | Intra-uop guard, match-site-only (forward CAM + RAW query P1) | Block:77; RAW:17/:103; LoadU:26/:203; Parent:55 | ✓* |
| §5 | ORB smart extension; full bidirectional swap; visibility frontier; reader-guard; free-counter init PSQ+ORB; ORB never forwards/translates | PSQ:169/:173/:180/:187; Block:50/:79/:39 | ✓ |
| §6 | Vector-only NSQ; VSQ-order promotion; STA+STD together; VLD-NSQ withdrawn; backpressure = VSQ-full ∨ NSQ-full | Parent:160–163/:87/:99/:102; Block:51 | ✓ |
| §6a | VLQ per-uop ledger; LRQ per-cflow physical structure (gen-side backpressure, I12 tie superseded, scalar-uniform) | VLQ:14/:60/:187; Replay:20/:22/:99/:103–104/:161; LoadU:25 | ✓ |
| §6a | Load commit mirrors R1–R3; MDP gates per-uop; MergeBuffer shape unchanged | MB:19/:87/:107; LoadU:25/:116–117 | ✓ |
| §7 | One address/PSQ entry (`paddr2` superseded); UnalignQueue scalar-cross-line only; **vector unaligned raises** (F-61/F-62 superseded) | PSQ:19/:81/:102/:260; StoreU:162/:211; LoadU:17/:125; Block:86/:276/:565 | ✓ |
| §7a | `nsLsElem`/`psLsElem` naming; zero residual `numLsElem` | Block:37–38/:285/:307/:565 | ✓ |
| §8 | R1 head-early per-uop drain (+§13 R5 amendment); R2 drain-then-trap; R3 post-vstart cancel; vstart 3-case | Block:65/:474/:482/:58; VSQ:15/:46/:117–118; PSQ:20/:143; Parent:16 | ✓ |
| §8 | STD uop-granular routing; STD-before-STA ORB temp-store | Block:327/:209; StoreU §3.5; PSQ §3.2/§3.6/:112 | ✓ |
| §9 | CSR-gated vector LFST, per-uop (never per-cflow); vector-load SSIT at instruction PC | SSet:20/:43/:148; Block:186; VecLSQ:150; StoreU:68 | ✓ |
| §10 | VSQ-only barrier placeholders + 6 companions; VSQ-id ordering frontiers; `sq_snap`=VSQ id | VSQ:20/:24; PSQ:24/:197–200; Block:78/:478; Parent:137–140 | ✓ |
| §10 | AMO-DRAIN (AMO+LR+SC): `aq_class`→`C_ST`; C-2 RMW hook; C-3 single-write; C-4 R1-retire; C-6 SC 3-term; C-7 armed-intent; C-8 NC fault; C-10 `atom_w` | Block:333/:448/:456/:458; LoadU:83/:122/:140/:200–206; StoreU:100/:140/:147/:153; Parent:71/:127 | ✓ |
| §10 C-9 | Misaligned AMO/SC raises `addr_misaligned` | StoreU:114 (store/SC half) | **MISSING (load half)** — LoadU:121 s0 four-way has no atomic term |
| §11 | TLBI stale-on-entry + epoch; violation class-pending bits; addressed CBOs = real entries | PSQ:204–208/:197; LoadU §3.10; Replay §3.6; Block:340; Parent:62 | ✓ |
| §11 | Scalar in-line native / cross-line UQ; credit-edge+NSQ-slack admission; Nack entry-driven retry; `fu_early_complete` dedup; credit-metered sizing | LoadU §3.6; StoreU §3.6/:132; PSQ:19; Parent:102; Replay:90; Parent:123; Block:200 | ✓ |
| §11 | Parent publication table; `st_data_ready_vec` retired; exec-context call; per-uop `create_vec_load` (Q40) | Parent:137–146; Block:325/:338/:465; Replay:50; VecLSQ:134 | ✓ |
| §12 R1 | `sq_snap` pre-own-reserve (breaks AMO-DRAIN cycle; proves empty window) | VSQ:15/§3.3a; Block:47/:451–454/:547; LoadU:200–201 | ✓ |
| §12 R2 | PSQ owns `PSQCredits`; parent reads combinationally; `state_psq_credits` FF deleted | PSQ:74/:110; Parent:86/:102; LQSup §1.1a | ✓ |
| §12 R3 | LRQ allocates at generation; s3 `enqueue`=replay re-enqueue; `free_count ≥ k` atomic prealloc | Block:464; LoadU:115–116; Replay §3.1 | ✓ |
| §12 R4 | VSQ RETIRE (`set_can_wb`+retire ptr, stays `allocated`) vs FREE/DEALLOC (drained∧freed∧ORB-empty) | Block:444/446/501/550; VSQ:15/§3.2; PSQ:56 | ✓ |
| §13 R5 | Visibility hold unified (subsumes addr-ready); row-6b park replaced; ORB-no-drain liveness invariant | Block:79/:339/:561–562; Parent:139; RAW §0/§3.1; LoadU §3.4/§3.5; Replay:163 | ✓ |
| §13 R6 | `SEGMENT ∧ nf=0` hard-raise | VecLSQ:85–89/:207; Block:510/:563 | ✓ |
| §14 G-1 | Deferred epoch fire (3rd RAW site, once per (cflow, epoch)); `has_exception` vacuous-complete; `tlb_miss` field struck | PSQ:149/:208; RAW:21/:174; StoreU:76/:120/:128/:133 | ✓ |
| §14 G-2 | `StoreToDCacheReq` 5th frozen-port extension; VLEN-wide dcache data; closes [g-5] | Block:146/:250; Parent:231; PSQ:60/:160 | ✓ |
| §14 G-3 | `retire_ready_frontier` 4th prefix pointer; closes g-R5-facts | Parent:140/:169; Block:48/:335/:593; PSQ:199; VSQ §1.2 | ✓ |
| §14 G-4 | RAR owns lifetime; "dies with it" struck | RAR:19; Replay:28/:221 | ✓ |
| §14 G-5 | I16 narrowed to two match sites | Block:77; LoadU:26; Parent:55; RAW:17 | ✓* |
| §14 G-6 | Nuke = squash+refetch; stored-VA replay scoped to live-entry replays | Replay:29/:147/:222; Block:595; LoadU §3.4 | ✓* |
| §14 G-7 | `tlb_walk_done` split (per-request `tlb_hint_id` match + per-tid epoch LEVEL) | Parent:142–143; Replay:89/:151; Block:336/:596 | ✓ |
| §14 G-8 | `promoted()` deleted; `C_SMF` wake = drain ∨ visibility | Replay:128/:224; Block:597 | ✓ |
| §14 G-9 | ORB data-only entry: no new credit decrement; four-mutator list exhaustive | PSQ:74/:112/:277 | ✓ |
| §14 G-10 | Cancel-path `credit_return` carrier; amended outstanding-only arithmetic + [g-20] | VSQ:47/:129; PSQ:191/:293; Parent:233 | **CONTRADICTED** — operative sentences keep raw-Σ form |
| §14 G-11 | Load uop-record free at `execute_vec_load` accept | LoadU:117; VecLSQ:134 | ✓ |
| §14 G-12 | Pending table carries vector ordering marks; `VecLSQUop` shape-only | Block:337; Parent §3.6; VecLSQ:47; LoadU:58 | ✓ |
| §14 G-13 | `xhold` (pre-success pending) vs UnalignQueue (post-success sequencing) | StoreU:166–168/:211 | ✓ |
| Plan S1–S3 | B-1…B-16, D-1, G-1..G-8/HD items resolved or carried; plan-set Status COMPLETE; ADR 0043 supersedes plan-set vector sections | Block:34/:60/:139/:142/:200/:296/:304/:323/:472/:503/:565/:571; TB:57–58/:93/:100; VecLSQ:19/:78/:95/:122/:177/:208; MB:80; plan-set:3 | ✓ |
| Analysis A/C | 7 ADAPTs → §11 + `[g-*]`; C-1/C-11 → §10/retention; C-2/C-3/C-9/C-10 under AMO-DRAIN | Block:340/:456/:458; Parent:62; StoreU §3.4 #4 | ✓ |

\* Qualified: §4/G-5 — the operative §3 tables are correctly narrowed, but the
§0 summaries at PSQ:18 and StoreU:18 retain the pre-G-5 three-site phrasing
(Part B, M-7). G-6 — the mechanism landed in LoadUnit/Replay, but RAW:168's
application row and ADR §13:128 itself keep the pre-G-6 phrasing (Part B, H-2).

**Plan-set fidelity.** The plan-set's Status line correctly records ADR 0043
superseding its vector sections (Rev S3). The pre-ADR grill agenda (D-1=B chosen;
G-1=AMO-DRAIN; G-2=AMO+LR+SC; HD-3 superseded by §11; B-14/B-15/B-16 spec-text
defects) is resolved by ADR 0043 or carried as named spec mechanism. **No
plan-set decision is silently dropped.**

## Part B — Consistency defects (Q2)

Live contradictions at HEAD, graded by impact. Every item re-confirmed by grep.

### HIGH

**H-1 — G-10: operative cancel-path sentences retain the rejected raw-Σ arithmetic.**
ADR 0043 §14 G-10's 2026-10-06 amendment rules `credit_return` = the credit
*still outstanding* at the cancel — a not-yet-STA'd uop contributes its whole
`nsLsElem`, a STA'd uop contributes one per allocated `psLsElem` entry via the
normal per-entry free — explicitly **NOT** a raw `Σ nsLsElem`. The amended
composition is stated only in the `[g-20]` notes, while the three operative
sentences keep the pre-amendment form:
- `VSQ:38` (`cancel_after` row): *"computes the cancel's `credit_return` — the
  sum of `entries[i].nsLsElem` over the uops it cancels"*
- `VSQ:129` (§3.3 step 3): *"sum `entries[i].nsLsElem` over them"* — in the same
  paragraph as the `[g-20]` note admitting a literal `Σ nsLsElem` over-returns
- `PSQ:191` (§3.7): *"sums `entries[i].nsLsElem` over the canceled uops"*
An implementer following the operative text over-returns `nsLsElem − psLsElem`
per STA'd uop, inflating `free_credits` and over-admitting stores.
Fix: reword the three operative sentences to the outstanding-only form; keep
`[g-20]`'s "pending ratification" flag.

**H-2 — RAW:168 (§7 delta table): G-6 struck phrasing applied to a nuke.**
> `| the park is not the repair (nuke + replay from the LRQ's stored VA) | §3.1 #3 … |`
G-6 ruled nukes are squash + refetch unconditionally; "replays from its LRQ
entry's stored VA" applies ONLY to live-entry LRQ replays. An implementer
honoring this row retains the LRQ entry across the nuke — re-creating the struck
row-6b park (Replay §3.2a warns exactly this).
Fix: reword to "(nuke = squash + refetch, a fresh dynamic instance; the
stored-VA replay is the live-entry LRQ kind only)".

**H-3 — R4 no-aliasing is asserted, not derived (coherence gap).**
VSQ:17/§3.2 and Block:446 state "entry holds slot + VSQ-id age key from enqueue
to fully-drained ⇒ no in-flight load's `sq_snap` can reference a re-dispatched
uop". The final ⇒ does not follow: a load L with `sq_snap = X+1` can stay
in-flight (e.g. LRQ replay) while older store S1 (id X) retires and fully drains;
slot X frees per R4 and younger store S2 reuses id X; L's re-issued forward
query then matches S2-as-X as an *older* store — a false forward. Nothing in
VSQ §2/§3.2, PSQ §3.5, or Block §6.2 rules this out (the id space is cyclic by
design, VSQ:30/ADR 0042). The chain needs the missing lemma or an additional
mechanism (generation discipline or snapshot-lifetime bound) — an architect
question, not a text fix.

### MEDIUM

**M-1 — `set_reservation` arity: LoadUnit 3-arg vs StoreUnit 4-arg (prior M-2, still present).**
`LoadU:82` (§1.2): `set_reservation(tid, paddr, size)`; `StoreU:55` (§1.1):
`set_reservation(tid, paddr, size, rob_idx)`, and StoreU:97/:146 store
`rsv.rob_idx` for the C-11 squash-clear. The callee requires `rob_idx`; the
caller does not send it. **No wave of the closure pass addressed it** — none of
the five 2026-10-06 fixlogs mentions `set_reservation`.
Fix: add `rob_idx` to LoadUnit §1.2's payload.

**M-2 — C-9 misaligned-atomic raise has no load-half home.**
ADR §10 C-9: an AMO/SC whose address is not aligned to its size raises
`addr_misaligned` — no fragment split, no second translate. Store/SC half is
homed (StoreU:114); but LoadU:121's s0 four-way (aligned / in-line-misaligned
scalar / line-crossing head / vector-unaligned→raise) has **no atomic term**, and
the AMO-load-half section (LoadU:200–206) covers `aq_class`/C_ST/`atom_w` but not
alignment. A misaligned AMO load half (or LR) would take the scalar misaligned
path — including the line-crossing split C-9 forbids.
Fix: add the atomic term to LoadU §3.1's classification (raise before the
(b)/(c) classes).

**M-3 — `write_data` argument order + `tid` prefix disagree.**
PSQ:41 (callee): `(tid, entry_id, byte_lanes, data ≤ VLEN bits routed by the
element→cflow map)`; StoreU §1.1 row: `(entry_id, byte_lanes, routed data)`
(drops `tid`); StoreU §3.2 #1: `write_data(entry_id, data, byte_lanes,
sc_outcome=none, cbo_zero)` (swaps data/byte_lanes); StoreU §3.5 #2:
`write_data(entry_id, byte_lanes, routed_bytes)`.
Fix: adopt PSQ §1.3's form set-wide — `(tid, entry_id, byte_lanes, data)`.

**M-4 — Block:239 `execute_store_data` port row shows only the v1 payload.**
The `execute_load`/`execute_store_addr` rows above carry "v1-frozen baseline /
v2 scalar payload (authority: LoadUnit/StoreUnit §1.1)" dual markings; this row
shows only `(sq_idx, data, tid, squashed)` while describing a vector form whose
payload appears nowhere in the row. The v2 contract is StoreU:54 — scalar
`(tid, vsq_id, data, squashed=False)`, vector `(tid, uop_id, vs_value[VLEN])`.
Fix: give the row the same dual marking with authority StoreUnit §1.1.

**M-5 — TB:74/:100/:104 still carry `[g-5]` as open, though G-2 closed it.**
> *"**[GAP g-5:** … The Block resolution (none stated — flagged there) governs;
> this responder's obligation is stated conditionally … Flagged, not resolved.]"*
"The Block resolution (none stated)" is factually wrong — G-2's VLENB-wide
beat-data field + per-byte bank map is the ruled shape (Block:146/:250;
PSQ:60). A TB implementer would leave the beat width open when the set fixed it.
Fix: close `[g-5]` in TB §4 #6/§7/§8 and state the ruled shape.

**M-6 — PSQ:18 + StoreU:18 §0 summaries retain the pre-G-5 three-site I16 list.**
Both still list "RAW registration eligibility" as an intra-uop-guard site after
G-5 narrowed I16 to match-sites only (forward CAM + RAW query P1; the
registration site was dropped as ill-formed). The operative §3 tables are
correctly narrowed — summary-only residue, but in the normative-adjacent §0.
Fix: strike the third site from both §0 bullets (G-5's alignment checklist at
Block:594 omits these two files, which explains the miss).

**M-7 — RAW:70's dangling `lrq_idx`: G-6's "fix RAW §2" never applied, while
Replay §3.2a:110 asserts it was.**
G-6's fix list says "fix RAW §2's dangling `lrq_idx`" (the LRQ entry is freed at
the load's completion, so at nuke time the index is dangling; the nuke rides the
anchor-law `rob_idx+sre_id+pc`). RAW:70 still documents `lrq_idx` as "the
housing LRQ entry" with no caveat — a cross-file contradiction with Replay's
assertion.
Fix: add the G-6 caveat — `lrq_idx` is live only while the LRQ entry is resident;
meaningless at nuke time.

**M-8 — ADR 0043 §13:128 never reworded per G-6.**
G-6 explicitly directs "Reword ADR §13 R5 + LoadUnit §3.4/§3.5". LoadUnit was
reworded; the ADR's own sentence still reads: *"On a violation the RAW nuke
squashes the load (and younger); the load replays from its LRQ entry's stored
VA."* — the exact phrasing G-6 struck. The design authority now contains both
the stale sentence and the ruling superseding it.
Fix: reword ADR §13's sentence per G-6.

**M-9 — `[g-22]` ID collision.**
`PSQ:183/:294` = "the RAW fire exactly-once rule across STA→evict→re-promote"
(the register's meaning); `SSet:24/§8` redefines `[g-22]` as "the four StoreSet
predictor sizes have no Block §2 home" (PAR-17). Two different open items, one
ID; the consolidated register carries only the RAW meaning, leaving the StoreSet
item unaddressable by ID.
Fix: rename one (e.g. StoreSet's → `[g-S17]`).

**M-10 — `[g-21]` double-use + stale premises.**
The register's `g-21` = "frontier monotonicity asserted not proven" (Parent:234
matches). But PSQ:296 and VSQ:236/:238 redefine it as "the parent's side of
G-3/G-1 is unedited" — and that premise is **factually stale**: Parent §3.4 HAS
the `retire_ready` row (Parent:140) and marks `[g-R5-facts — CLOSED]`
(Parent:169).
Fix: delete the stale PSQ/VSQ redefinitions; keep the register's meaning.

**M-11 — `[g-dealloc-source]` mis-claimed closed.**
Parent:140/:169 claim G-3 "closes g-R5-facts and g-dealloc-source", but
VSQ:235 still flags it open — correctly: G-3 ruled the *retire-fact* carrier
(`retire_ready` = PSQ-resident ∧ check-complete); g-dealloc-source asks which
surface carries the *drained* fact for the FREE/DEALLOC step, a different fact
with no named parent→VSQ W-row. The parent's closure note conflates the two.
Fix: re-open `[g-dealloc-source]` as the drained-fact carrier question.

**M-12 — g-18 closure overstated.**
The f06637c91 message certifies g-18 closed via G-2, but `[g-18]` remains open
in the specs (StoreU:52/:273) — honestly: G-2's operative ruling approves the
*`StoreToDCacheReq`* 5th extension (data path); g-18 is the *`execute_store_addr`*
`barrier` widening (issue path), a different port the ruling never names. The
Block textpass's own "Not applied" list agrees it is still flagged.
Fix: correct the record; keep the flag open pending a ruling on the issue path.

### LOW

**L-1 — VLQ:192 (§8) cross-family residuals note: both items already landed.**
Claims (i) MB §1.2's payload tuple still needs `lq_idx` and (ii) Block §6.1 step 6
still needs the F-32 narrowing — but MB:56 already carries
`(tid, [(lq_idx, rob_idx)])` and Block:437 already carries the F-32 narrowing.
Fix: strike/refresh the note.

**L-2 — PSQ:118 stale "to fix" note + wrong line cite.**
*"The RAW-side twin (RAW:37's store_addr_writeback ≤ storeAddrPorts) is the RAW
spec's bound to fix, not this file's."* The bound is already fixed (RAW:41,
C1-18: `≤ MaxFlowNum + storeAddrPorts`, test at RAW:145), and "RAW:37" doesn't
exist.
Fix: record the C1-18 fix as landed with the correct cite.

**L-3 — Block:188 L10 "residual flag" stale.**
Warns that "VectorLSQ's §8 #6 still labels this 'ruling pending'"; VecLSQ §8 #6
now reads "**[L10 — CLOSED]** … the former 'ruling pending' label is removed
as stale".
Fix: update Block:188.

**L-4 — L-textpass §4.B.1/B.2 present mid-pass reads as HEAD state.**
Both are false at HEAD (Block:437 took the F-32 narrowing; RAW:21 was fixed by
the P pass after the L agent's read). Record-only staleness, not a spec defect.

**L-5 — textpass-S V-column phrasing imprecise.**
The verification recipe says `grep 'three fire sites'`; the specs' actual
phrasing is "three sites" (StoreU:120). Substance landed; the recipe as written
is not reproducible.

**L-6 — the gap register lives outside the spec set.**
Block §7 sweep (f) requires every `[g-*]` to have "a tombstone or an entry in
the consolidated register", but the register is
`docs/reviews/audit_2026-10-04-gate2-consolidated.md:70-77`, not a spec file —
and S1a is explicitly "not yet in the consolidated gap register" (Block:126).

### Verified clean (no defect)

Visibility keying set-wide (RAW §0/§1.1/§1.3/§3.1#1/§3.2#1, VLQ §3.5/§7, VSQ,
LoadU all key on `visibility_frontier`; remaining `st_addr_ready` reads are
legit C_MA/C_ST gates); R2 credit ownership (PSQ owns `free_credits`, parent
reads combinationally, `state_psq_credits` FF deleted); no rob_idx-only identity
keys (per-uop records key on `uop_id=(entry_id,uop_idx)`/VSQ-id); `uop_idx`
present on `execute_vec_load`/`execute_vec_store` at all six sites; "dies with
it" struck at all three LRQ sites; phantom `promoted()` deleted; row-6b
visibility park struck; RAW `tlb_miss` payload struck; `tlb_walk_done` split
into per-request `tlb_hint_id` match + epoch level everywhere.

## Part C — Clarity, self-containedness, coherence (Q3)

### Load-bearing correctness chains (re-derived from the specs)

**(i) AMO-DRAIN non-deadlock via `sq_snap` — HOLDS.**
Block:47/:452–454, LoadU:200–201, VSQ:135–137 state identically:
`sq_snap` = the VSQ allocation frontier at the instruction's dispatch position,
taken *before* the instruction's own SQ/LQ halves reserve; dispatch allocates
the SQ half first, so the AMO's own SQ half lands at `vsq_id ≥ sq_snap`; hence
`C_ST`'s `drain_frontier ≥ sq_snap` waits only for strictly-older stores. The
gate existed before — R1 only re-keys what `sq_snap` denotes, so the cycle
(drain ⇐ RMW ⇐ load-completion ⇐ drain) is cut at exactly one edge **with no
new term**; the forward-window exclusion is structural (`vsq_id < sq_snap` vs
`≥`). Complete as stated.

**(ii) R1-amended liveness via ORB-no-drain — HOLDS.**
PSQ:21/§3.5/§3.6, Block I18, VSQ:224: the ORB has **no D-Cache interface** —
promotion into the PSQ is the sole path by which an ORB cflow reaches memory;
promote-oldest/evict-youngest keeps the PSQ holding the oldest in-flight cflows,
so the VSQ-program-order drain frontier always advances; the amended retire gate
(PSQ-resident ∧ check-complete) is then always eventually satisfiable
(check-complete follows promotion/STA/G-1-fire within bounded latency;
`executed` by the standard execution-progress assumption); canWB ⇒ drain ⇒
free ⇒ promote-next is the monotone step; the starter is guaranteed because
credits admit `PSQSize` before any ORB park. Complete as stated.

**(iii) R4 no-aliasing — GAP FOUND (H-3 above).**
The hold-until-drained mechanism (RETIRE ≠ FREE; clear `allocated` only at
drained ∧ freed ∧ ORB-empty) is fully specified and stated identically
everywhere, but the final implication — "no reuse while an in-flight load's
`sq_snap` could reference it" — is **asserted, not derived**. The needed lemma
("*fully drained* implies *no in-flight `sq_snap` references the id*") does not
follow from in-order retirement, and a concrete interleaving refutes it (load L
with `sq_snap = X+1` outliving store S1's drain and id-X reuse by younger store
S2 → false forward). The id space is cyclic by design. The one-liner at
VSQ:17/:112 and Block:446 presents the conclusion as settled; the text should
hedge until the lemma is proven or an additional mechanism (generation
discipline, snapshot-lifetime bound) is ruled.

### Gap-register audit

Register authority: `docs/reviews/audit_2026-10-04-gate2-consolidated.md:70-77`
("GAP REGISTER — post-2026-10-06"); ~40 open items / 37 unique g-IDs.

**New registrations — all honest ADR-silent gaps:** g-20 (G-10 composition,
PSQ:293/VSQ:237/Parent:233); g-L13 (`rar_reg` back-reference vs deletion,
Replay:230); g-L14 (`retranslate` flag transport, Replay:231/LoadU:292); g-L15
(`mb_index`/`entry_id` carrier, LoadU:59/:284/:293); [M11] (`storeList`
squash-only invalidation vs VSQ-id reuse, SSet:175/:186).

**Claimed closures:**
| ID | Verdict |
|---|---|
| g-5, g-5a | REAL — closed by G-2 (PSQ:284, StoreU:268, Parent:231, Block:146; ruled text at PSQ:160) |
| g-18 | NOT REAL — mis-claimed (M-12 above) |
| g-R5-facts | REAL — `retire_ready_frontier` row exists (Parent:140), closed notes at Parent:169/VSQ:236/Block:207 |
| g-dealloc-source | NOT REAL — mis-claimed (M-11 above) |
| g-V1 | REAL — closed by G-11 (VecLSQ §8 #1, rule at §3.2 #4) |
| g-P4 | PARTIAL — G-7 did rule the carrier (Parent:142–143 implement the two-carrier split), but Parent:230's flag text predates G-7 and the honest residual (DTLB-side walk-drain signal identity, left to the DTLBProbeCL E2 addendum) is real. Flag description needs updating, not deletion; f06637c91's "closes g-P4" is false as stated. |

**Corrupted:** g-21 and g-22 ID collisions (M-9, M-10). Spot-checks of the
remaining flags (g-2/g-3, g-7, g-9..g-11, g-13/g-14, g-16, g-19/19b, g-V3/V4/V6–V10,
g-L11/L12, g-P1, S1a) read as genuine ADR-silent routing/sizing/naming holes —
none ruled by ADR §12–§14; no unflagged ADR-silent hole found in this pass.

### Clarity notes

The set is heavily cross-referenced and the references checked resolve; the
`raw_check_complete` (symbol) vs `raw-check-complete` (prose) duality is
intentional and documented (Block:45). Issues: the two ID collisions; two
factually-stale flag premises (PSQ:296/VSQ:238 g-21; Parent:230 g-P4); the
register living outside the spec set (L-6); near-duplicate liveness paragraphs
(PSQ:21 §0 overview vs PSQ:155 §3.5 — acceptable restatement, but future edits
must mirror); chain-(iii) overconfidence (H-3).

**Self-containedness:** implementable as written *except* where the register is
corrupted — the g-21/g-22 collisions and the three disputed closures (g-18,
g-dealloc-source, g-P4) cannot be resolved by an implementer without the
architect.

---

## Part D — Record integrity (fixlog / status / response claims vs reality)

The records are **substantially accurate** — the "cleaner-than-actual" pattern of
the two prior waves is much reduced: Block §7 sweeps are deliberately marked
FAIL where they fail, sweep semantics moved from token-absence to live-use, and
the "spec set closed" claim is hedged in `status.md` and the f06637c91 message.
Verified landed: the 12-term superseded-term sweep (all remaining hits are
strike-throughs/census/history); M18 `uop_idx`; R2's FF deletion; G-1…G-13 per
family; the five reviews' headline A–O defects; `uop_id` one-definition;
`allValid` definition; W6a/W6b split; C1-9/C1-18/C1-20; G-10 carrier;
`[g-R5-facts]` closure.

**Remaining integrity defects:**
1. **f06637c91's message falsely certifies g-P4 CLOSED** — `[g-P4]` is open at
   LSQParentCL:143/:230 and TB:106, and the P fixlog's own find-register lists
   it as kept. (Nuance per Part C: G-7 ruled the carrier; the honest residual is
   the DTLB-side signal identity — the certification is still false as stated.)
2. **The same message overstates the g-18 closure** (M-12) — the
   barrier-carrier frozen-port aspect is still open and was never ruled.
3. **`[g-22]` ID collision** (M-9) — both fixlogs claim a "new [g-22]"; the
   register carries only the RAW meaning; the StoreSet meaning is orphaned.
4. **`[g-21]` double-use** (M-10) — stale S-family notes (PSQ:296, VSQ:236/:238)
   vs the registered P-family meaning.
5. **Stale cross-family notes at HEAD** — Block:188 (L10), VLQ:192 (F-32),
   VSQ:236 (parent W-row) — the "retired text in the sibling file the fix wave
   did not visit" residue class.
6. **L-textpass §4.B.1/B.2 present mid-pass reads as HEAD state** (L-4) — both
   false at HEAD.

The 2026-10-05 `status.md` "spec set is now closed" entry is unretracted history
beneath the 2026-10-06 downgrade — normal log behavior, noted for completeness.
The ADR §14 status note and `status.md` correctly hedge "closed", but the hedge
cites only the `[g-*]` agenda and a W-row re-review — it does not yet account
for M-1 (`set_reservation`), H-1/H-3, or the ID collisions.

---

## Part E — Recommended actions (ordered)

1. **Fix the HIGHs (mechanism-affecting, all small):** H-1 (reword the three
   G-10 operative sentences to outstanding-only); H-2 (reword RAW:168's
   parenthetical); H-3 (architect: prove the R4 no-aliasing lemma or rule an
   additional mechanism — do not ship the asserted ⇒).
2. **Fix the MEDIUM interface/signature defects:** M-1 (`set_reservation` +
   `rob_idx` in LoadUnit); M-2 (C-9 atomic term in LoadU §3.1); M-3
   (`write_data` → `(tid, entry_id, byte_lanes, data)` set-wide); M-4
   (Block:239 dual marking); M-5 (close `[g-5]` in TB); M-6/M-7 (G-5/G-6 §0/§2
   residues); M-8 (reword ADR §13:128 per G-6).
3. **Repair the gap register:** M-9/M-10 (rename one of each collided ID);
   M-11 (re-open `[g-dealloc-source]`); correct the g-18 and g-P4 records
   (M-12, Part C); refresh the stale cross-family notes (L-1, L-3) and the
   mid-pass fixlog reads (L-4).
4. **Re-run a semantic sweep** keyed on *semantics* (addr-ready-as-release,
   parent-owns-credits, rob_idx-only keys, ports-without-uop_idx,
   struck-phrasing in delta tables) — the token sweep is clean, but H-2/M-6/M-7
   show the semantic class still leaks.
5. **Then** the "spec set closed" claim can be made honestly — with the ~40
   `[g-*]` items as the next-grill agenda as the record already states.

No defect here re-opens a settled ADR mechanism except H-3 (which needs an
architect ruling, not a re-grill of the architecture). Everything else is
translation hygiene, interface alignment, and record honesty.

---

*Reviewed at HEAD `05e8cbfe5b`. Docs-only review — no spec, model, test, or
record file was modified by this review; no commits made.*

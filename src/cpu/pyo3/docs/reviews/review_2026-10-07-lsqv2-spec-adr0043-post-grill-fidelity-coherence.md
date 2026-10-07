# Review: LSQv2 spec set vs ADR 0043 §1–§19 — fidelity + coherence (2026-10-07)

**Scope.** A complete, independent review of the LSQv2 spec set at HEAD
(`eabc1d9e62`) against the design authority **ADR 0043** — now **19 sections**
(Q1–Q40 + R1–R6 + §14 G-1…G-13 + §15 wave-2 R1–R5 + §16/§17 the `[g-*]` grill +
§18/§19 the last five architect rulings) — and the related plan-sets.

**Three questions:**
1. Have all design changes in ADR 0043 and the related plans been **faithfully**
   updated into the spec?
2. Is the updated spec **consistent**?
3. Is it **clear, self-contained, logically coherent**?

**Method (main agent, no sub-agents, per instruction).** Read at HEAD: ADR 0043
(all 19 §), the Block spec (all 721 lines), `response_2026-10-06-lsqv2-wave2-reviews.md`,
`review_2026-10-06-lsqv2-post-G-rulings-final-review.md`, and the plan-set. For
the other 14 `LSQv2_*` specs — whose pre-wave-2 baseline I reviewed line-by-line
in `review_2026-10-06-lsqv2-spec-adr0043-fidelity-coherence.md` (commit
`726ed8c397`) — I verified the §14–§19 delta by direct grep at every named
apply-site and every §8 open-item register. **Every finding below is re-confirmed
against the raw text with file:line.** This is a fresh verification, not a
re-statement of the prior reviews (several of which predate §18/§19).

**Review object note.** HEAD's `LSQv2_*` specs are the product of four passes
since my last review: wave-2 checkpoint (`86d4dfb1`), wave-2 fix (`62797e0b`),
`[g-*]` grill (`148ebc5a`+`0443565e`, ADR §16–§18), and the final two rulings
(`eabc1d9e`, ADR §19). The prior round's 9 defects and the two mechanism seams
(F1-A/F1-B) are the input this round re-checks.

---

## Verdict (headline)

**Q1 — Fidelity: PASS.** Every ADR 0043 ruling across all 19 sections has a
verified normative home at its named apply-site. The four newest ruling batches
(§14 G-1…G-13, §15 R1–R5, §16/§17 grill, §18/§19) are all in the spec text: the
five VSQ-id frontiers, the three RAW fire sites, `retire_ready` + its settled
escape, the R4 UnalignQueue deletion (cross-line = two ordinary cflows), the
G-2 `VLENB`-wide beat (E5, the 5th frozen-port extension), all sizing formulas,
and the last five rulings (g-7/g-9/g-10/g-store-pc-carrier/accept_vec_uop).
**No ADR mechanism is missing, mis-homed, or contradicted at the mechanism
level.** The prior round's 9 defects (H-1 LoadUnit `uop_idx`, H-2 RAW addr-ready
release, M-1 LQSupport credit owner, M-2 `set_reservation` arity, M-3 VLQ
wording, M-4/L-*) are **all fixed and verified**; F1-A (`retire_ready` settled
escape) and F1-B (once-per-(cflow,epoch) re-fire) are **both ruled and landed
consistently**.

**Q2 — Consistency: the mechanism text is consistent; the RECORD LAYER is not.**
The §18/§19 rulings landed in the spec *bodies* and in the parent's §8, but were
**not propagated to the sibling files' §8 open-item registers or to Block §7(f)'s
gap census** — leaving **six live stale-open contradictions (RR-1…RR-6 below),
four of them intra-file** (a file's §8 says a flag is "STILL OPEN" while the same
file's §1/§3 body says "RULED"). ADR §19's own headline — *"Net: zero open
flags. The LSQv2 grill list is fully closed"* — is **falsified** by those §8/§7(f)
lists. This is the **fifth consecutive wave of the same record-layer residue
class** the wave-2 response diagnosed ("what keeps failing is the bookkeeping of
composition, not the architecture").

**Q3 — Clear / self-contained / coherent: coherent in mechanism, with one real
seam and a clarity tax.** The mechanism graph is sound (I re-derived the
AMO-DRAIN, R1-amended-liveness, R4-no-alias, and credit-conservation chains —
all hold). But (a) **one genuine mechanism seam (MS-1):** §18's g-store-pc-carrier
ruling — "StoreSetCL resolves `store_pc` from its per-`vsq_id` storeList" — is
**not implemented in StoreSetCL §3.2**, the file that owns it; and (b) the
record-layer contradictions (Q2) are a **clarity tax**: an implementer reading
VSQ §8 or PSQ §8 would believe g-10/g-7 are unruled and re-grill settled
questions.

**Bottom line.** The architecture has again survived every review unchanged — no
settled mechanism re-opened. The spec set is **faithful and mechanically
coherent, but its bookkeeping is not closed**, so ADR §19's "zero open flags"
claim is not yet true of the spec text. What remains is **not** design work: it
is (1) one record-sync pass to reconcile every §8 register + Block §7(f) against
the §18/§19 rulings, and (2) one mechanism edit to land §18's g-store-pc-carrier
in StoreSetCL §3.2. Until then, "the grill list is fully closed" is a claim about
the ADR, not about the spec set.

---

## Part A — ADR 0043 §14–§19 → spec fidelity (the new delta)

§1–§13 fidelity is unchanged from my prior review (PASS). This table traces the
**new** ruling batches to their verified homes. "✓" = grep-confirmed at HEAD.

| ADR | Ruling | Verified spec home(s) | ✓ |
|---|---|---|---|
| §14 G-1 | 3rd `raw-check-complete` fire (PSQ §3.9 deferred, once/(cflow,epoch), replaces pre-TLBI slot) + `has_exception`/NC vacuous carve-out; **AMENDED (MC-13):** age operand re-keyed `rob_idx`→`vsq_id`; strike RAW's `tlb_miss` | Block §6.4a step2/§6.7; PSQ §3.4/§3.9; RAW §0:21/§3.3; StoreUnit §3.2 | ✓ |
| §14 G-2 | g-5: `StoreToDCacheReq` gains `VLENB`-wide beat + bank-map (E5, 5th frozen-port ext); D-Cache width → `VLEN` | Block §2.1 ElemDataW/§3.1:280/§3.4; PSQ §3.5 | ✓ |
| §14 G-3 | `retire_ready` = 4th VSQ-id frontier (parent publishes; VSQ walk ANDs `executed`); **AMENDED (F1-A): settled escape** (drained/freed ⇒ leaves set) | Block §0 frontiers/§3.6/§6.2step6; parent §3.4:152; PSQ §3.4; VSQ §3.2#1b | ✓ |
| §14 G-4 | RAR owns registration lifetime; "dies with it" struck; `rar_reg`→back-ref/deleted | LRQ §2; RAR §0/§3.1; (`g-L13` deletes `rar_reg`) | ✓ |
| §14 G-5 | I16 = match-site-only (forward CAM + RAW P1); registration-eligibility dropped | Block §0 I16:78; RAW §0:17/§3.3; LoadUnit §0 | ✓ |
| §14 G-6 | nuke = squash+refetch (fresh instance); "stored-VA replay" = live-entry LRQ only | Block §3.5(a):366/§6.1step5; LoadUnit §0:16; LRQ §3.2a; CONTEXT:768/790 | ✓ |
| §14 G-7 | `tlb_walk_done` split: per-request `tlb_hint_id` (C_TM wake) + per-tid epoch LEVEL (stale re-arm) | Block §3.3/§3.6; parent §3.4:138; LRQ §2/§3.2 | ✓ |
| §14 G-8 | `promoted(block_ref)` folds into visibility; C_SMF wake = drain ∨ visibility | Block §0 I17:79; LRQ §3.2; phantom `promoted()` deleted | ✓ |
| §14 G-9/G-10 | ORB data-only credit draws from reserved pool; cancel-return conserving arithmetic | PSQ §3.2/§3.7; (**G-10 superseded by §15 R1** — PSQ computes) | ✓ |
| §14 G-11 | load uop-record frees at `execute_vec_load` accept | Block §2.6:239; VectorLSQ §3.2#4; **§15 R5 scopes it to VectorLSQ `uops[]` only** (LoadUnit `state_coalesce` keeps its lifetime — LoadUnit §2:107) | ✓ |
| §14 G-12 | vector ordering marks ride parent's dispatch-latched pending table; **AMENDED (MC-12): parent OWNS it** | parent §2 `state_pending_lq`/§3.7/W18a-b; Block §3.6:383; LoadUnit §1.1 | ✓ |
| §14 G-13 | cross-line high-side Nack / xhold | **SUPERSEDED by §15 R4** (UQ deleted ⇒ no high side) | ✓ |
| §14 R4-AMEND | no-alias rests on ring-distance bound (`span < VSQSize/2`), not the free rule; hard assert | Block §0 I19:81/§6.2step6; VSQ §3.3 | ✓ |
| §14 R3-AMEND | `generation_alloc` returns `lrq_idx`/cflow (D1); LoadUnit latches; s3 fate carries it | LRQ §1.1; LoadUnit §1.2/§2 | ✓ |
| §14 F1-B | RAW fire once-per-(cflow,**epoch**), re-fires on re-promotion; not sticky | PSQ §3.6:191/§3.9; StoreUnit §3.2#1b; RAW §0/§3.3 | ✓ |
| §15 R1 | PSQ computes `credit_return` (overrides G-10); `redirect_clean` = `(tid, boundary_vsq_id)`, no field | Block §0:39/§2.6:235; PSQ §3.7; VSQ §1.1/§3.3; parent §3.2 order3 | ✓ |
| §15 R2 | zero-participation load uop completes VACUOUSLY (`create_vec_load` w/ old_vd, no cflow) | Block §7:561/§8:612; MergeBuffer §3.2 + VLQ §3.5 (home) | ✓* |
| §15 R3 | `DTLBPorts = 7` (7 requesters) | Block §2.3:206/§2.6:240; parent §1.3 | ✓ |
| §15 R4 | cross-line scalar store = TWO ordinary cflows; **UnalignQueue DELETED**; scalar `nsLsElem = 2`; g-6/g-12/F-62 close by construction | Block §0 cross-line row:56/§2.1 is_frag1 note/§3.4; StoreUnit §0/§3.1/§3.6; PSQ §2/§3.5 | ✓ |
| §15 R5 | G-11 free-at-accept scoped to VectorLSQ `uops[]` only | Block §8:624; VectorLSQ §2; LoadUnit §2:107 | ✓ |
| §16 g-P5 | PSQ drain pop fires new parent W-row `uop_drained(tid,vsq_id)` (the FREE/DEALLOC carrier + retire_ready settle event) | parent §1.2b W20; PSQ §3.5:175; VSQ §3.2#1a/§8 | ✓ |
| §16 g-1/g-P6 | pacing: `FlowIssueRate=1`/pipeline; LRQ+LQSupport `alloc_width=MaxFlowNum` | Block §2.3:212; LRQ §3.8; LQSupport §1.1 | ✓ |
| §16 g-L11 | 5th frontier `data_ready`; C_FF wake = `is_not_before(data_ready,block_ref) ∨ sq_empty` (drain disjunct drops) | Block §0:48/§3.6:380; parent §3.4; LRQ §3.2 C_FF row | ✓ |
| §16 g-L15 | `mb_index` + vector `lq_idx` ride `execute_vec_load` | Block §3.5(a):355/§3.5:358; LoadUnit §1.1:59 | ✓ |
| §16 g-PE / g-15 / g-cc-split / g-V6 | reader_guard PSQ-internal; map builder = StoreUnit STA; two ordinary tags (DTLBPorts=7 holds); below-vstart re-issue skips value write | PSQ §3.6:195; StoreUnit §3.1a; Block §4 row12; MergeBuffer §3.5 | ✓ |
| §17 sizing | `ORBSize=PSQSize/4`(16), `NSQSize=MaxFlowNum`(16), `VecUopEntries=uopNum_max`(8), `MaxThreads=1` stated, VLEN-tier formulas, StoreSet 4 sizes | Block §2.2/§2.4/§2.6 tier table; parent §3.6#4; StoreSetCL §0:24 | ✓ |
| §17 g-11/g-13/g-17/g-19b/g-V4/g-V5/g-V7..10/g-P2/g-P4/g-P7/g-L12/g-L13/g-L14/g-16/g-frag1/g-21/g-testplan | the singleton batch | Block §7/§8 census; StoreUnit/VSQ/RAW/LRQ/MergeBuffer/parent §8 tombstones | ✓ |
| §18 g-9 | vector-LFST CSR = `slvpredctl.VEC_LFST_ENABLE` bit 9 (`0x5C2`), reset 0 | Block §2.3:213 ✓; StoreSetCL §5:149 ✓ — **but see RR-2** | ✓ (body) |
| §18 accept_vec_uop | naming pin closes as a CONVENTION (both names kept) | VectorLSQ §1.1:60/§8:232 ✓ | ✓ |
| §18 g-store-pc-carrier | PSQ-side fires present `vsq_id`; **StoreSetCL resolves `store_pc` from its storeList** | RAW §8:215 ✓ — **but see MS-1** (StoreSetCL side not landed) | ⚠ |
| §19 g-7 | `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))` | Block §3.1:286 ✓; parent §3.4:143/§8:3 ✓; PSQ §1.2:54/§7:273 ✓ — **but see RR-3** | ✓ (body) |
| §19 g-10 | `barrier_processed` setter = parent's rob-keyed ROB-head walk | VSQ §1.1:39/§3.6:168 ✓; parent §8:4 ✓ — **but see RR-1** | ✓ (body) |

\* §15 R2's mechanism home (MergeBuffer §3.2 / VLQ §3.5) is cited by Block §7/§8;
I verified the Block-side statement and cross-refs but did not re-read those two
files line-by-line this pass (their baseline was clean last round).

**Plan-set fidelity.** The plan-set's Status still correctly subordinates its
vector sections to ADR 0043. No plan obligation is silently dropped. The one
long-standing unmet item — the 15 `LSQv2_*_Test_Plan.md` files (0/15 exist) — is
now **explicitly DEFERRED by ruling** (ADR §17 `g-testplan`; Block §4:421/§7:573),
so it is no longer an unflagged promise. **Faithful.**

**Answer to Q1: yes** — all design changes through ADR §19 are in the spec set at
the right homes. The only fidelity gap is MS-1 (§18's g-store-pc-carrier consumer
side), which is a *mechanism not written in its owning file*, not a deviation.

---

## Part B — Record-layer contradictions (Q2) — the fifth wave

**Root cause (matches the wave-2 response's own diagnosis):** §18 and §19 are the
last two commits. §19 changed **only the ADR**; §18's grill pass applied "36
flags to the 15 specs" but g-7/g-9/g-10 were ruled in **§19, after** that pass.
So the bodies + the parent's §8 got the §18/§19 rulings, but the **sibling §8
registers and Block §7(f)'s census did not** — each still reflects the pre-§18/§19
state. The edit unit was again the file, and the cross-file register was not
re-read. Every row below is a **live contradiction**, grep-confirmed.

| ID | Flag | Body says RULED/CLOSED | Register/census still says OPEN | Class |
|---|---|---|---|---|
| **RR-1** | g-10 (§19) | VSQ §1.1:39 + §3.6:168 "RULED, ADR §19"; Block §6.5:528 "CLOSED §19"; parent §8:4 CLOSED | **VSQ §8:269 "STILL OPEN; the parent's"**; **VSQ §0 header:9 lists g-10 OPEN**; **Block §7(f):584 "g-10 remain open"** | **intra-file (VSQ)** + cross-file |
| **RR-2** | g-9 (§18) | Block §2.3:213 "RULED §18, `slvpredctl` bit 9"; StoreSetCL §8:190 "CLOSED §18" | **StoreSetCL §0:20 "name/address/default NOT ruled [g-9]"**; **StoreSetCL §5:149 "RE-VERIFIED … STILL OPEN … only open flag"**; Block §7(f):584 "g-9 remain open" | **intra-file (StoreSetCL, 3 sites)** |
| **RR-3** | g-7 (§19) | PSQ §1.2:54 + §7:273 "RULED §19"; Block §3.1:286 "RULED §19"; parent §8:3 CLOSED | **PSQ §3.5:175 "[g-7] … open"**; **PSQ §8:317 "still OPEN"**; Block §7(f):584 "g-7 remain open"; VSQ §0 header:9 lists g-7 OPEN | **intra-file (PSQ)** + cross-file |
| **RR-4** | g-13 (§17) | VSQ §8:4 CLOSED; Block §6.4a step5 RULED | **Block §7(f):584 lists g-13 in "remain open" while the same sentence says "now ruled: the VSQ head walk, ADR §17"** | **intra-sentence (Block §7f)** |
| **RR-5** | ADR §19 headline | — | **ADR §19:209 "Net: zero open flags. The LSQv2 grill list is fully closed"** vs the RR-1…RR-4 open lists + Block §7(f)'s "g-7, g-9, g-10, g-13 remain open" | ADR vs specs |
| **RR-6** | g-store-pc-carrier (§18) | RAW §8:215 (head) "CLOSED: RULED by ADR §18" | **RAW §8:215 (same entry, tail) "Left open and flagged … an architect choice, not this spec's to make"** — the §18 closure was prepended, the pre-§18 "left open" argument not struck | **intra-entry (RAW §8)** |

**Why this matters (not cosmetic).** These are the exact class the wave-2 response
flagged as the recurring failure. Concretely:
- An implementer building the VSQ placeholder path reads **VSQ §8:269 "g-10 STILL
  OPEN — the parent's release path must own it"** and would re-raise a question
  ADR §19 already ruled (and VSQ's own §1.1/§3.6 already state the answer). Same
  for g-7 (PSQ §8) and g-9 (StoreSetCL §5/§0).
- **RR-5 is the headline integrity problem:** ADR §19 declares the grill list
  empty, but four flags are still listed open in the spec text. A "fully closed"
  claim that the specs contradict is the same overstatement my prior review
  (RR-class) and Review A before it both caught. It cannot survive a sixth
  "closed" claim un-reconciled.

**Fix (record-sync pass, no mechanism change):** for each of g-7/g-9/g-10/g-13,
strike the "OPEN" text in the sibling §8 registers + Block §7(f) and replace with
the §18/§19 tombstone (the bodies already carry it); in RAW §8 strike the tail
"left open" argument of the g-store-pc-carrier entry (RR-6); reconcile ADR §19's
"zero open flags" with whatever genuinely remains (see MS-1). This is ~10
one-line edits across VSQ/PSQ/StoreSetCL/RAW/Block.

---

## Part C — One real mechanism seam (Q3 self-containedness)

**MS-1 — §18's g-store-pc-carrier ruling is not implemented in StoreSetCL (its
owning file).** ADR §18 rules: *"the PSQ-side fires present `vsq_id` … and the
StoreSetCL resolves `store_pc` from its own per-`vsq_id` storeList."* RAW §8:215
cites this as CLOSED. But:
- **StoreSetCL §3.2** (`violation(store_pc, load_pc)`) still takes `store_pc`
  directly and states no `vsq_id → store_pc` resolution path; its rule 4 even
  says *"no retroactive storeList insert"* — the opposite of a storeList lookup
  for the training operand.
- **RAW §3.4:118 / §1.3:56** still carry `store_pc`/`store_rob_idx` on `nuke_out`,
  and RAW §8:215 itself concedes *"the PSQ holds neither (`grep pc` = 0)"* — so a
  nuke fired from a **PSQ-side site** (promotion, or the §3.9 deferred fire) has
  no `store_pc` to put on the payload.

So the ruling that closes the gap (StoreSetCL resolves `store_pc` from `vsq_id`)
is **stated in the ADR and cited in RAW, but not written into StoreSetCL §3.2**,
which is where the mechanism must live. **Impact: predictor-quality only** — the
nuke itself rides the load entry's own `rob_idx`/`sre_id`/`pc` (unaffected); what
breaks is the MDP `violation(store_pc,…)` training call for PSQ-side-fired nukes.
Not a correctness hole, but it is a real self-containedness break: the file that
owns the resolution does not state it. **Fix:** StoreSetCL §3.2 (and §1.1's `violation`
row) gains the `vsq_id`-keyed `store_pc` resolution ADR §18 rules — or the `violation`
signature changes to carry `vsq_id` and StoreSetCL does the lookup. One edit, in
one file.

*(This is the only mechanism-level gap I found. Everything else the set consumes
has a verified producer at HEAD — including the ten new carriers the prior final
review listed: `credit_return`, `retire_ready_frontier`, `stale_epoch`,
`tlb_hint_id`, the beat+bank-map, `uop_idx`, `entry_id`, `allValid`, epoch tags,
`redirect_clean`, plus this round's `uop_drained`/W20, `data_ready`, `mb_index`,
the vector `lq_idx`, and the parent's `state_pending_lq`.)*

---

## Part D — The four qualities (Q3)

- **Consistent — yes in mechanism, no in record.** One `uop_id`, one `allValid`,
  one `sq_phys_idx ≡ VSQ id`, five uniformly-spelled frontiers, all §14–§19
  carriers with producer+consumer+W-row. The 13 struck mechanisms have zero live
  residue (verified: `numLsElem` live only in a retirement note; `ByteMaskW`,
  `sc_released`, `st_addr_ready_ptr/_vec`, `state_psq_credits`, UnalignQueue/`uq`/
  `xhold` all struck-with-note). **But six record-layer contradictions (Part B)
  are live**, four of them a file contradicting itself.
- **Clear — yes, minus the record tax.** The load-bearing definitions carry their
  "why" (the G-1 vacuous-carve-out unsatisfiability argument, the F1-B
  once-per-epoch rationale, the R4 ring-distance bound, the `is_before`/
  `is_not_before` direction convention now defined once at Block §0:57). The
  clarity defect is **not** prose — it is that §8 registers tell the reader the
  opposite of §1/§3 bodies (RR-1…RR-3).
- **Self-contained — one break (MS-1).** Every seam the prior final review named
  (parent's pending table, RAR associator, TB payloads, g-L14 retranslate) is now
  homed. The single remaining break is MS-1: StoreSetCL does not state the
  store_pc resolution ADR §18 assigned to it.
- **Logically coherent — yes.** Re-derived at HEAD: **AMO-DRAIN** (pre-own-reserve
  `sq_snap` ⇒ empty forward window, no cycle); **R1-amended liveness** (ORB-no-drain
  + promote-oldest ⇒ monotone, gate always satisfiable); **retire_ready settled
  escape** (F1-A: drained/freed entries leave the set ⇒ no head-walk wedge);
  **F1-B** (once-per-(cflow,epoch) + reader-guard excludes the mid-flight-eviction
  race); **R4 no-alias** (now correctly resting on the ring-distance bound, not the
  free rule); **credit conservation** (PSQ-computed return; not-yet-STA'd ⇒ whole
  `nsLsElem`, STA'd ⇒ per-entry; scalar `nsLsElem=2` releases 1 when aligned).
  All hold. The one inference I checked hardest — G-3's `retire_ready` vs
  `visibility` non-dedup — is explicitly guarded ("a future reader must not
  collapse them", Block §0:48/§3.6:384).

---

## Part E — Recommended actions (ordered)

1. **One record-sync pass (~10 one-liners, no mechanism change):** reconcile
   RR-1…RR-6 — strike the stale "OPEN" text for g-7/g-9/g-10/g-13 in VSQ §8 +
   §0-header, PSQ §3.5/§8, StoreSetCL §0/§5, Block §7(f), and RAW §8's
   g-store-pc-carrier tail; align them to the §18/§19 tombstones the bodies
   already carry. **Re-run the sweep keyed on register-vs-body agreement**, not on
   struck-spelling greps (the sweep that missed these hunts identifier spellings;
   these are semantic-status residues under surviving flag-ids).
2. **One mechanism edit (MS-1):** land §18's g-store-pc-carrier in StoreSetCL §3.2
   (the `vsq_id → store_pc` resolution, or the signature change). Until then ADR
   §19's "zero open flags" is not true — MS-1 is a genuinely open mechanism seam.
3. **Then re-certify with the W-row/record unit** (the response doc's §6.4
   recommendation, which the last two rounds followed for mechanism and which the
   record layer now needs): the defects are all at the register↔body seam and the
   one ruling↔owner seam, exactly what a per-file pass cannot see.
4. **Downgrade ADR §19's "grill list fully closed"** to "closed except MS-1 +
   the record-sync pass" until 1–2 land.

**No defect here re-opens a settled mechanism or needs a new architecture grill.**
The design is faithful (§1–§19 all homed) and coherent (all liveness/no-alias/
conservation chains re-derived and hold). The remaining work is bookkeeping
(Part B), one un-landed ruling in its owning file (MS-1), and an honest record
(Part E.4) — the same shape the last four rounds converged on, now smaller and
more local than any prior wave.

---

## Appendix — delta vs my prior review (`726ed8c397`, 2026-10-06)

| Prior finding | Status at HEAD |
|---|---|
| H-1 LoadUnit `execute_vec_load` missing `uop_idx` | **FIXED** (LoadUnit §0:16/§1.1:59 now carry `uop_idx` + `mb_index` + `lq_idx`) |
| H-2 RAW §0 release test on `st_addr_ready_frontier` | **FIXED** (RAW §0:24 re-keyed to `visibility_frontier`; the addr-ready release clause is gone) |
| M-1 LQSupport "credits live in the parent" | **FIXED** (0 occurrences; §1.1a/§5 say PSQ-owned) |
| M-2 `set_reservation` 3-arg vs 4-arg | **FIXED** (LoadUnit §1.2:83/§3.9:200 now 4-arg, matches StoreUnit §1.1) |
| M-3 VLQ addr-ready release wording | **FIXED** (VLQ §3.5:119/§7:187 re-keyed to the visibility condition) |
| M-4 ADR Status line stale | **PARTIALLY** (Status now lists R1–R6 + applied; but §19's "zero open flags" is the new headline overstatement — RR-5) |
| L-1/L-2/L-3 editorial dups | **FIXED** (VSQ dup bullet merged; Block §2 dup sentence gone; plan-set Status updated) |
| [g-5] cflow beat vs frozen 64-bit port (prior BLOCKER) | **RULED + LANDED** (§14 G-2 / E5, `VLENB`-wide beat; Block §2.1/§3.1) |
| — (new this round) | RR-1…RR-6 record-layer stale-open; MS-1 g-store-pc-carrier consumer side |

*Reviewed at HEAD `eabc1d9e62`. Docs-only review — no spec, model, or test file
was modified by this review.*

# A6 — Parent / VectorLSQ / TestbenchInjection — LSQv2 review 2026-10-09

Slice: `LSQv2_LSQParentCL_SubBlock_Spec.md` (`Parent`, 297 l), `LSQv2_VectorLSQ_SubBlock_Spec.md`
(`VecLSQ`, 252 l), `LSQv2_TestbenchInjection_Spec.md` (`TBInject`, 177 l). Read in full at HEAD
`720fef444f`. Review only; no spec/ADR/code edited.

## Verdict

**Not clean.** The parent slice is the best-maintained of the three and carries almost every §16/§17/§20
ruling named to it (W1/W2 dispatch echo, `reserve_credits` keying, W4a's `is_frag1` line index, the five
frontiers, W20/W21/W4b, G-4's whole-table pair expansion), but it states §15 R1's **two-branch** cancel
return and *argues against* the §20 G-1 third branch that PSQ §3.2's own row implements — a credit
contradiction on the squash path (F-01, BLOCKER). `VecLSQ` is materially un-faithful on one ruled design
change whose named home it is (the §20 NSQ head-priority term, F-02) and forbids, in its own record row
and its own §6 test row, the execute-edge write that its load free edge is (F-04). `TBInject` still
asserts the superseded `level ≠ latched stale_epoch` trigger twice (F-05) and lists no producer or
obligation for any of ADR §8's three vector-commit drain behaviours (F-07). Three rulings whose
`Homes:` name these files are applied in Block/PSQ/StoreUnit but not here (M4-store-port, G-1, G-10).
Five items are `[gap]`/ADR-internal and are reported UP unresolved (G-A…G-E).

## Findings

### F-01 [BLOCKER][B/D/A] The parent's cancel-return rule forbids the §20 G-1 third branch that the PSQ implements — two credit outcomes at one cycle
- Where: `Parent:137` (§3.2 order 3) + `Parent:258` (§6 `test_squash_fanout.py`); contradicting
  `PhysicalStoreQueue:242` (§3.7) and `PhysicalStoreQueue:79` (§2 `psLsElem_latched`).
- Quote (`Parent:137`): "a **not-yet-STA'd** uop returns its full `nsLsElem` (no entry exists from which
  the PSQ could infer it — the leak G-10 closed), a **STA'd** uop returns `+1` per allocated entry on the
  normal drain free (returning more would over-return by the `nsLsElem − psLsElem` STA already released)."
- Quote (`PSQ:242`): "a uop that **did** reach STA contributes **one per allocated entry** through the
  ordinary per-entry free above **PLUS the latched residual `psLsElem_latched[vsq_id] − k`** … so the uop
  returns **exactly `psLsElem_latched`** in total: `k + (psLsElem_latched − k)`."
- Why it is a defect (the required sequence, squash mid-cflow-run — also the mid-vector-exception case):
  premise 1, `Parent:137` states the return is `+1` per allocated entry and that "**returning more would
  over-return**"; premise 2, ADR §20 M6(a)+(d) make the allocation run `psLsElem` cycles long and release
  `nsLsElem − psLsElem` once at the first call, so a cancel landing after `k < psLsElem` calls strands
  `psLsElem − k`; contradiction: at that one cycle the parent's row forbids exactly the residual the PSQ
  row mandates. Net effect is a stranded credit (1 for a cross-line scalar, up to 15 for a maximal vector
  uop), and the parent's own §6 obligation "**no leak, no double-return for an already-STA'd uop**"
  (`Parent:258`) is then asserted in its two-branch form and fails against a G-1-compliant PSQ. The parent
  register has **no** §20 G-1 entry (`grep -n "psLsElem_latched" Parent` → 1 hit, and that single hit uses
  the three-branch form only inside the zero-participation sub-case: "returns `k + (psLsElem_latched − k) =
  0 + 0 = 0`"), so the general rule and the special case in the *same cell* disagree.
- Restores: ADR 0043 §20 G-1 (amending §15 R1; `Homes:` dependents include `Parent §1/§2`); §20 M6.
- Fix direction: state the three-branch composition (not-yet-STA'd ⇒ `nsLsElem`; STA'd ⇒ `k +
  (psLsElem_latched[vsq_id] − k)`) in §3.2 order 3, delete the "returning more would over-return"
  parenthetical, restate §6's `test_squash_fanout.py` obligation in the three-branch form, and register
  §20 G-1 in §8.

### F-02 [MAJOR][A] §20's NSQ head-priority admission term is missing at its own named home, `VectorLSQ`
- Where: `VecLSQ:16` (§0) and `VecLSQ:100` (§3.1 #2).
- Quote (`VecLSQ:16`): "**ADR 0043 §2 + I1 (per-uop allocation + credit reservation):** ONE VSQ entry per
  store uop … (admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`)"
- Quote (`VecLSQ:100`): "stores — ONE VSQ entry (in order) + `nsLsElem` PSQCredits at the admission edge
  (`VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, I1 / ADR 0043 §11 …)"
- Why it is a defect: ADR §20 "NSQ HEAD PRIORITY closes the starvation" **RULED** "vector-store admission
  gains `∧ (NSQ empty ∨ the head's promotion fits this cycle)`" and its `Homes:` are "Block §3 …, Parent
  §1.2b W1 / §3 …, VirtualStoreQueue §1 …, **VectorLSQ §1 (the vector-store admission gate)**". Both of
  this file's restatements carry the pre-ruling two-term form and cite I1 as their source, while Block §0's
  I1 row itself now reads `VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (credits ≥ nsLsElem ∨
  NSQ-slot-free)` (`Block:64`). Evidence of absence: `grep -n "NSQ-empty\|head\.nsLsElem"
  LSQv2_VectorLSQ_SubBlock_Spec.md` → **0 hits**. An implementer reading the block's own frozen-decisions
  list will build the starvable gate.
- Restores: ADR 0043 §20 NSQ-head-priority ruling (aka `[g-P11]` CLOSED); §6.
- Fix direction: restate the three-term conjunction at both sites and cross-cite `Parent §3.6` rule 0.

### F-03 [MAJOR][B/A] `execute_vec_store` omits the ruled `field_idx`/`chunk_idx` at all three slice sites, and TBInject asserts the wrong set as "the ruled form"
- Where: `Parent:55` (W2), `VecLSQ:48` (§1.1), `TBInject:67` (§3 execute side), `TBInject:154` (§6
  `test_vec_uop_stub.py`), `Parent:266` (§6 `test_wrow_census.py`).
- Quote (`VecLSQ:48`): "`execute_vec_store` | Issue router (W2) | `(tid, rob_idx, **uop_idx**, base_vaddr,
  stride, idx_operand[≤VLEN], vma_mask[VLEN], **vecMode, eew, nf, vl, vstart, nsLsElem**, cluster_id,
  iq_local_id)`"
- Contradiction (`Block:375`, the normative signature): "`execute_vec_store` … `(…, vecMode, eew, nf, vl,
  vstart, nsLsElem, **field_idx, chunk_idx**, cluster_id, iq_local_id)`", and `Block:377`: "without them
  the Vector-STA cannot address a SEGMENT store's field group or an INDEXED-with-chunking store's chunk, so
  the **SEGMENT/INDEXED store address is uncomputable at the only stage that computes it**."
  `StoreUnit:54` (the consumer) already carries `**field_idx, chunk_idx**`.
- Why it is a defect: ADR §20 M4's `Homes:` are "Block §3.5(a), LoadUnit §1.1, StoreUnit §1.1,
  **VectorLSQ §1.1**" and its dependents include "Parent §1/§2"; the parent's W2 row and VectorLSQ's own
  callee row are the two rows an implementer wires, and both are short by two fields. `TBInject:154`
  upgrades the error into a test: it asserts the port form as "(ADR §20 M4; **the ruled 10-field-plus-shape
  form**, Block §3.5(a))" listing only `(vecMode, eew, nf, vl, vstart, nsLsElem, cluster_id, iq_local_id)`
  — so the harness pins the defect. `VecLSQ:126` compounds it: the SEGMENT row says `field_idx` "is carried
  on the `VecLSQUop` at decode" — the **dispatch** payload — while §3.4's formulas are "consumed by
  Vector-STA/LDU at cflow formation", i.e. at the execute edge; and the record `ls_insts[]` (§2) holds no
  `field_idx`. Absence verified: `grep -n "field_idx" LSQv2_LSQParentCL_SubBlock_Spec.md` → **0 hits**;
  `… LSQv2_TestbenchInjection_Spec.md` → 0 hits; in `VecLSQ` every hit is a formula/dispatch mention, none
  on the store port.
- Restores: ADR 0043 §20 M4 as applied at Block §3.5(a); §20 G-5(ii).
- Fix direction: add `field_idx, chunk_idx` to the `execute_vec_store` signature in Parent W2, VecLSQ §1.1
  and TBInject §3, and correct TBInject §6 + Parent §6's census assert to the same field list.

### F-04 [MAJOR][B/D] VecLSQ forbids "execute-edge write" while its own load free edge is an execute edge — the record-leak wedge the file says it closed
- Where: `VecLSQ:70` (§2 record row) and `VecLSQ:186` (§6 `test_ls_insts_record.py`); contradicting
  `VecLSQ:39`, `:109`, `:138`, `:146`, `:148`, `:152`.
- Quote (`VecLSQ:70`): "**There is NO execute-edge write:** the record is read-only after the latch, because
  the shape rides the two execute ports (§1.1, ADR §20 M4) and no per-uop state is marked on it at issue."
- Quote (`VecLSQ:146`, §4 timing): "`execute_vec_load` accept → **instruction record freed when it was the
  last sibling** … the accept pass itself; the slot is re-allocatable from the next edge."
- Why it is a defect: the same §2 cell lists "**the instruction's free condition** (§3.2 #4 / §3.3 #3)" in
  its *Written when* column one sentence earlier, so the cell contradicts itself; and §6 turns the
  contradiction into an acceptance test — "assert the record is **read-only after the latch** (no
  execute-edge write)" (`VecLSQ:186`) — which `test_uop_record_free.py` in the very next row simultaneously
  requires to free "at the `execute_vec_load` accept of the instruction's last sibling" (`VecLSQ:187`). A
  build obeying §2/§6 either never frees the load record (the wedge §3.2 #4 names: "a record that is never
  released wedges dispatch") or fails its own test. The intended meaning is "no per-uop *content* write",
  which the literal wording does not say.
- Restores: ADR §14 G-11 as re-scoped by §20; §15 R5.
- Fix direction: scope the prohibition to content/per-uop fields and name the free as the one execute-edge
  write (pending-op at the accept, committed at `@update_ff`), and re-word §6's assert to match.

### F-05 [MAJOR][A/B] TBInject asserts the superseded epoch-trigger rule twice; §20 G-10 appears nowhere in the file
- Where: `TBInject:124` (§4 #3) and `TBInject:125` (§4 #4 `stale_epoch_sample`); contradicting
  `Parent:42`, `Parent:170`, `Parent:261`.
- Quote (`TBInject:124`): "the requester stamps the parent's `state_tlb_walk_epoch[tid]` … **and the stale
  re-arm is "re-arms iff the published level ≠ its latched `stale_epoch`"**."
- Quote (`TBInject:125`): "**`stale_epoch_sample`** (`tlb_walk_done`'s epoch level per cycle — the
  M4/G-7(ii) form: **a stale entry re-arms on `≠`, so a test can assert no re-arm without a walk-drain
  event**)."
- Why it is a defect: ADR §20 G-10 RULED the load side "re-arms **on the mark** … and **removes the epoch
  compare from the wake condition entirely**"; `Parent:170` states "**the `level ≠ latch` compare is NOT
  part of the wake condition** (it is dropped)", and `Parent:261` makes the opposite build a test failure:
  "a `tlbi_inv(tid)` that lands with **no outstanding walk** (no walk-drain, no level move) still re-arms
  every stale entry … **A build whose wake is `level ≠ latch` fails the first half by construction**."
  TBInject's sampler obligation therefore demands an assertion ("no re-arm without a walk-drain event")
  that a compliant DUT cannot satisfy, and its `≠` sentence is the pre-G-10 form. Absence verified:
  `grep -c "G-10" LSQv2_TestbenchInjection_Spec.md` → **0**; the file's ADR bullet (`:18`) enumerates
  G-1/G-2/G-3/G-7(ii)/G-11/G-12 and G-20 but never G-10.
- Restores: ADR 0043 §20 G-10 (dependents `Block §6.7/§7 test_tlbi.py`, `Parent §3.4`).
- Fix direction: replace both `≠` sentences with the mark-driven re-arm + generation-tag reading, and
  re-aim `stale_epoch_sample` at the no-outstanding-walk case (re-arms, level unmoved).

### F-06 [MAJOR][C] The parent's load conjunction uses `ls_insts_free`, but the parent has no read path and no publication row for it
- Where: `Parent:113` (§3.1 #2), `Parent:114` (§3.1 #3), `Parent:35–46` (§1.2a mesh), `Parent:161–173`
  (§3.4 table); owner split with `VecLSQ:100`.
- Quote (`Parent:113`): "**load uop:** VLQ-free ∧ MergeBuffer-slot-free ∧ `ls_insts_free` (… **`ls_insts_free`
  is the third term — Block §0 I1: the instruction's `ls_insts[]` record must be free (`remaining = depth −
  popcount(valid) ≥ 1`), or the table over-subscribes**)."
- Quote (`Parent:159`, §3.4 preamble): "the parent status publication table … **the F-7 orphan inputs all
  have a publisher now**; consumers read via §1.2a's mesh."
- Why it is a defect: `ls_insts[]` occupancy is **VectorLSQ** state (`VecLSQ:100` calls it "this block's own
  record gate"), yet §1.2a — whose header is "every cross-child read goes through the parent" — carries no
  row for it, and §3.4's table publishes `mb_free_count` for exactly the analogous term but no
  `ls_insts_free`/`LsInstEntries` row. Meanwhile §3.1 #3 assigns the whole conjunction to the parent: "the
  parent runs the **admission conjunction** at the same edge … `rdy()` reflects it". Inference: the parent
  cannot evaluate its own stated `insert_load` `rdy()` for a load uop; the only alternative — VectorLSQ
  folding admission into the W1 echo (`VecLSQ:46`, "admission folded into the W1 echo — B-10") — is a
  *second* owner, reached only after the parent has already accepted the insert, which contradicts §3.1
  #3's "all-or-nothing" NACK at `rdy()`. Two owners, one undeclared read edge.
- Restores: ADR §20 G-17 (`ls_insts_free` gate; `Homes:` include `Parent §2/§1`); Block §0 I1.
- Fix direction: pick one evaluator and publish it — either add a `ls_insts_free` row to §3.4 beside
  `mb_free_count` plus a §1.2a mesh row, or state that the term is VectorLSQ's tripwire only and remove it
  from the parent's `rdy()` conjunction.

### F-07 [MAJOR][A] TBInject lists no producer or obligation for any of ADR §8's vector-commit drain behaviours, while declaring itself the sole external producer
- Where: `TBInject:28` (§0 ownership claim), `TBInject:98–107` (§3 redirect row), `TBInject:146–165` (§6).
- Quote (`TBInject:28`): "The sub-blocks' §6 files state their assertions; **this file is the sole external
  producer spec for all of them, so a sub-block that finds a §6 scenario unconstructible against these
  surfaces has found a defect here**."
- Quote (`TBInject:106`): "**What is NOT constructible:** a test that asserts the DUT distinguishes `trap`
  from `mispredict` at the kill filter."
- Why it is a defect: ADR §8 creates three externally-visible behaviours and each needs a producer here —
  R1 head-early per-uop drain (one ROB entry, k per-uop drains before the instruction completes: the
  observable is `uop_drained`/W20 + the credit frees), R2 drain-then-trap byte-exactness
  (`vstart = uop_idx·(VLEN/EEW) + elem`, "elements < vstart in memory, ≥ vstart not written"), R3
  post-vstart cancel of younger siblings. Grep results for this file: `head-early` → **0**, `post-vstart`
  → **0**, `byte-exact` → **0**, `drain-then-trap` → **1** (only inside `:106`'s "not constructible"
  disclaimer). §6 has rows for the vacuous cases (`test_empty_participation_uop.py`,
  `test_empty_participation_store.py`) and for redirect/squash, but none driving the
  mid-instruction-fault-after-k-drains sequence whose owner VSQ §3.2 #3 (`VirtualStoreQueue:137`,
  `test_r2_r3.py`) presumes. The `:106` row converts the missing producer into a standing architect item
  rather than discharging it.
- Restores: ADR 0043 §8 (D-1=B, R1/R2/R3); §7 (vector unaligned raises — that half *is* covered,
  `TBInject:70`); BRIEF §7 item on §7-obligations.
- Fix direction: add one injection surface + one §6 row per §8 rule (per-uop drain sampler, a
  element-addressable store fault so `vstart` is checkable, and the R3 younger-sibling cancel), or
  explicitly re-home each to a sibling file that owns the producer.

### F-08 [MAJOR][C/D] `uopNum` is not derivable for widening instructions, so the record's LAST-uop test under-counts and the slot leaks
- Where: `VecLSQ:70` (§2 `uopNum` cell), `VecLSQ:109` (§3.2 #4), `VecLSQ:115` (§3.3 #3), `VecLSQ:186`
  (§6); against `Block:157` (§2.1 `uopNum` row) and `Block:336` (`VecLSQUop` fields).
- Quote (`VecLSQ:70`): "it is Block §2.1's `uopNum` = `min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)`,
  evaluated **at `accept_vec_uop`** — the one edge where all four operands (`lmul`, `eew`, `sew`, `nf`) ride
  the payload".
- Quote (`Block:157`): "**`min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)`** for segments (widening
  `WVV/WVW/VVW/VWREDU/VWREDO`: `LMUL×2`), the result required to be a **power of two**".
- Why it is a defect: the restatement drops the widening substitution and the power-of-two requirement, and
  `VecLSQUop` carries no widening-class field (`Block:336` gives `sext`, which is zero/sign and "moot when
  EEW == SEW", not the `WVV/WVW/…` class). Worked case LMUL=1, EEW=8, SEW=16, nf=0: this file derives
  `max(1, 0.5, 1) = 1`; Block/decode gives `max(1, 1, 2) = 2`. Then `uop_idx == uopNum − 1`
  (`VecLSQ:109`) fires at sibling 0, freeing the record, and never fires at sibling 1, which re-latches
  (§3.1 #3 "the first accepted uop … writes it") and leaves it valid forever — the record-slot leak whose
  stated consequence is "`vector-load dispatch wedges after an in-flight window's worth of instructions`".
- Restores: ADR §20 G-13 (one name, one meaning for `vl`/`vstart`) — the granularity half **is** correct
  here (`VecLSQ:70`, `:83`, `:101`, `Parent:55`, `TBInject:65/:67`); this finding is the *value*, not the
  granularity.
- Fix direction: either carry `uopNum`/`isLastUop` (or a widening class bit) on `VecLSQUop`, or cite
  decode's value instead of re-deriving it here; add the power-of-two assert to §3.1 #1.

### G-A [MINOR][A] `[gap]` — ADR §20's `ls_insts[]` field list is exclusive and excludes `uopNum`; the spec adds it and cites a non-ADR id
- Where: `VecLSQ:70` ("**`uopNum` is the LAST-UOP DISCRIMINATOR (**O-6** …)"), `VecLSQ:109`, `:115`, `:186`,
  `:187` (five O-6 citations); ADR `0043…md:237`.
- Quote (ADR §20 record bullet): "**`ls_insts[]` — the per-INSTRUCTION record (replaces `uops[]`).** Keyed
  `rob_idx`, one per vector instruction; holds **only** the cross-uop config (`vecMode/sew/eew/nf/fof/sext`,
  `vl/vstart/vma/vta`)."
- Why it is a defect: the ADR's enumeration is exclusive and contains no `uopNum`, yet §3.2 #4/§3.3 #3's
  free rule requires a last-uop discriminator and §2's own text proves neither execute port nor
  `set_store_delivery_done` carries one. "O-6" is **not** an ADR id — `grep -on "O-6[^.]\{0,200\}"` over
  ADR 0043 returns nothing; the token lives only in `docs/reviews/lsqv2-*-2026-10-06/*` and
  `review_2026-10-08-*`. So a spec-invented field is presented as ruled, under an id an implementer cannot
  look up in the authority. **Reported UP; not resolved.**
- Fix direction: route through the grill to amend §20's record bullet (an 11th cross-uop field) and cite
  the ADR, not the review folder.

### G-B [MINOR][A] `[gap]` — ADR §6's backpressure slogan carries no supersession marker; the spec strikes it citing review tags
- Where: `Parent:196`, `Parent:112`, `Parent:270` (PAR-3/PT-H3 strike); ADR `0043…md:57`.
- Quote (ADR §6): "Dispatch's vector-store backpressure = VSQ full OR NSQ full."
- Quote (`Parent:196`): "The sentence "**VSQ full OR NSQ full**" (the ADR §6 shorthand) is **STRUCK**: it
  contradicts this file's own §3.1 #2 and Block §0's NSQ row."
- Why it is a defect: the strike is substantive and correct (the ADR sentence omits both the credit-shortfall
  park and §20's head-priority stall), but the ADR itself was never marked — `grep -on
  "VSQ full OR NSQ full"` finds one live unamended occurrence, and `grep -c "PAR-3"` on the ADR → **0**, so
  the spec cites review tags as its authority over its own ruling document. A reader of §6 alone rebuilds
  the starvable gate. **Reported UP.**
- Fix direction: §20-style supersession marker on ADR §6's sentence, pointing at the §20 head-priority
  ruling + Block §0 I1.

### G-C [MINOR][A] `[gap]` — ADR §8 still houses the element→cflow map on the deleted uop record / VSQ link head
- Where: ADR `0043…md:85` (§8 STD routing); `VecLSQ:64`, `VecLSQ:114`, `Parent:19` (all correct).
- Quote (ADR §8): "a per-cflow `write_data` loop routes bytes via the STA-computed element→cflow map (**on
  the uop record / VSQ link head**); ORB entries carry their own data bytes."
- Why it is a defect: §20's `elem_to_cflow` ruling moved the map "into the PSQ/ORB entry's own data buffer"
  and says "the former 'reach via the VSQ link head' indirection disappears with the map", and §20 deleted
  the uop record entirely. The specs are right and the authority is stale — the same failure mode §20's own
  UnalignQueue-tombstone bullet names ("**The specs were right; the authority was wrong**"), but that
  bullet enumerated only three live mentions (§7 heading/body, §11, §14 G-13) and missed §8. **Reported UP.**

### G-D [MINOR][C] `[gap]` — the SEGMENT *load* `field_idx` carrier is explicitly unsettled in Block but presented as fully landed here
- Where: `VecLSQ:126` ("**[LANDED:** … the earlier cross-family flag that the listing did not yet show them
  is struck"), `VecLSQ:251` (§8 #9 "**No cross-family edit remains on this item**"), `VecLSQ:182`
  (`test_mode_segment.py` asserts the address with `field_idx` per uop); Block `:377`.
- Quote (`Block:377`): "They ride `execute_vec_store` alone (**the load side's carrier is not ruled here —
  the load port row above is deliberately unchanged and the question is reported, not settled**)."
- Why it is a defect: §3.4's SEGMENT row is direction-agnostic ("consumed by Vector-STA/**LDU** at cflow
  formation") and the load port signature (`Block:374`) has no `field_idx`, while the record holds none
  either; so a SEGMENT *load*'s per-uop field group has no carrier, and this file records the item as
  closed rather than open. **Reported UP as an ADR/spec gap.**

### G-E [MINOR][B] `[gap]` §15 R3's own DTLBPorts section citation is self-contradictory, and Parent inherits it
- Where: `Parent:85` (§1.3); ADR `0043…md:170` (§15 R3); `Block:218`/`Block:256`/`Block:664`.
- Quote (`Parent:85`): "**R3/PT-H22 ALIGNMENT — the shared DTLB service width is `DTLBPorts = 7`** (**Block
  §2.2/§2.6**)".
- Why it is a defect: R3's own body says "**§2.3 is the Ports section; §2.2 is Queue capacities and carries
  no `DTLBPorts` row**", yet its RULED sentence orders "update Block §2.2/§2.6" and the parent copied that
  pair. At HEAD `DTLBPorts` occurs in Block §2.2 at **0** lines (grep → `:218` in §2.3, `:256` in §2.6), and
  Block's own §8 ledger (`:664`) records the row as "§2.3 (`DTLBPorts` row…)". The parent's W4a requester
  census (`Parent:79`) is correct; only the section citation is wrong. **The ADR's RULED line contradicts
  its own finding — reported UP.**

### F-09 [MINOR][B] Parent §6's `test_insert_routing.py` row restates the superseded two-term store conjunction
- Where: `Parent:257` vs `Parent:112`, `Parent:191`, `Parent:196`, `Parent:263`, `Block:64`.
- Quote (`Parent:257`): "the admission conjunction (`VSQ-free ∧ (free_credits ≥ nsLsElem ∨ NSQ-free)`; …".
- Why it is a defect: §3.1 #2 rules three terms ("`VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧
  (free_credits ≥ nsLsElem ∨ NSQ-slot-free)`") and §1.2b's header instructs "keep this list and the table in
  sync"; `test_nsq_park_promote.py` (`Parent:263`) carries the ruled form including "the HEAD-PRIORITY case
  (rule 0, RULED 2026-10-07)", so two rows of one §6 table specify one gate differently, and the TDD-first
  row pins the older one.
- Fix direction: restate the three-term conjunction in `test_insert_routing.py`.

### F-10 [MINOR][B] VecLSQ §7's strike table says the `ls_insts[]` depth is left open; §8 #3 and §2 say it is closed
- Where: `VecLSQ:206` vs `VecLSQ:245`, `VecLSQ:70`, `VecLSQ:3`.
- Quote (`VecLSQ:206`): "The new bound is the in-flight vector-**instruction** count — stated, with the **
  exact value left open by the ADR (§8 #3)**".
- Quote (`VecLSQ:245`): "**The `ls_insts[]` depth is NOT open any more: Block §2's `LsInstEntries` row
  defaults it to `ceil((VectorLsIqSize + NSQSize) / 2)`**".
- Why it is a defect: §7's row delegates its claim to §8 #3, which states the opposite; an implementer
  reading §7 would leave the parameter undefined although §3.1 #2 (`VecLSQ:100`) already enforces a value
  at the gate.
- Fix direction: correct the §7 cell to cite the landed `LsInstEntries` row.

### F-11 [MINOR][B] Parent narrates a live VSQ §1.1 mis-attribution that no longer exists at HEAD
- Where: `Parent:76` (§1.2b W19); `VirtualStoreQueue:40`.
- Quote (`Parent:76`): "The **VectorLSQ half of VSQ §1.1's "and VectorLSQ" attribution is NOT this edge** —
  VectorLSQ declares no such output (it never completes uops); the vector-store producer is StoreUnit's VStd
  path alone (C1-5)."
- Why it is a defect: VSQ §1.1 at HEAD already reads "the uop's completion path — **StoreUnit §1.2 is the
  sole store-side producer**", so the parent cites a quoted phrase that no longer occurs in the file it
  cites. Harmless in effect, but it leaves a cross-reference an implementer cannot resolve.
- Fix direction: re-state as a closed note ("VSQ §1.1 now names StoreUnit §1.2 as sole producer").

### F-12 [MINOR][E] Bare `G-10` citations in Parent, against §20's standing disambiguation rule
- Where: `Parent:137` ("**R1/G-10: assert…**", "the leak G-10 closed", "[g-20]'s composition flag"),
  `Parent:149`, `Parent:258`, `Parent:281` ("The G-10 `credit_return` composition question").
- Quote (ADR §20 id-disambiguation bullet): "**ID NOTE: the bare id `G-10` is REUSED across sections —
  §14's `G-10` (`ADR:156`) is *the cancel-path `nsLsElem` return carrier*, a different mechanism entirely.**
  Every citation must say **`§14 G-10`** or **`§20 G-10`**; a bare `G-10` is ambiguous".
- Why it is a defect: §20 makes the qualified form a rule and the parent is one of the named collided
  registers; every bare use in this file means §14, and one (`Parent:137`, "the leak G-10 closed") sits
  three lines from a §20 M2/G-12 discussion, which is exactly the mis-read the rule exists to prevent.
- Fix direction: qualify every `G-10`/`G-1`/`g-1`/`G-13`/`g-13` occurrence in Parent.

### F-13 [NIT][D/E] NSQ sizing: the stated premise derives a need of one slot, the value is `MaxFlowNum`
- Where: `Parent:197` (§3.6 rule 4), `Parent:96` (§2 `state_nsq`), `Block:178`.
- Quote (`Parent:197`): "**`NSQSize = MaxFlowNum` = 16** … the admission conjunction (§3.1 #2) needs the NSQ
  to take **one maximal uop's park**, and a uop's worst case is `MaxFlowNum`".
- Why it is a defect (derived, not stated): §3.6 rule 5 and §2 park "the uop's STA/STD halves **together**"
  in one NSQ entry, so a maximal uop consumes **one** slot, not `MaxFlowNum`; the premise as written
  justifies `NSQSize ≥ 1`. The value itself is ruled (ADR §17 `g-3`) and no unsoundness follows (16 slots
  is over-provisioned, and F-02's head-priority term, not capacity, is the starvation guard), but the
  derivation conflates slots with credits.
- Fix direction: state `MaxFlowNum` as the ruled capacity and give the real argument (headroom for
  several parked uops while the head waits on the drain rate), or drop the "one maximal uop's park"
  premise.

### F-14 [NIT][E] Densest table cells in the set are all in this slice
- Where: `Parent:270` (7,867 chars on one line), `VecLSQ:70` (8,931), `TBInject:169` (8,022); Parent has 31
  lines > 1,500 chars and 7 > 3,000; VecLSQ 18/3; TBInject 10/7.
- Why it is a defect: axis E's "5000-character table cells"; each of the three worst cells in the slice is
  simultaneously a §2/§6 normative row, so a single missed clause (e.g. F-04's `There is NO execute-edge
  write` sentence sitting inside §2's record cell) is invisible to review and to a renderer's reader.
  Refuted sub-claim: the tables are not malformed — a column-count sweep over all three files found one
  apparent mismatch at `Parent:266` which is an escaped pipe (`W<base><a\|b>`), and a `\*\*\s*\|` sweep
  found no dangling emphasis inside any cell.

## Checked and clean

Same evidence rules; each verified by reading the line at HEAD or by the grep named.

- **`is_frag1` line index (§20 M5 / G-9) — applied at Parent, contrary to the report I was asked to
  re-test.** `Parent:79` (W4a) reads "`is_frag1` here is `0` for the low line and `1` for the high line
  (ADR §20 M5/G-9), carried by the PSQ entry's §2 `line_idx` field; it is NOT the `is_frag1=0` of ADR §15
  R4, which governs the DRAIN only", and it opens the same cell with "`is_frag1` = the cross-line LINE
  INDEX". Grep of `is_frag1` in Parent returns `:58` (W4 payload), `:66` (W11 load-side splice selector),
  `:79`, `:85`, `:246`; **no re-issue site is hard-wired to `0`**. `TBInject:83` and `TBInject:128`/`:160`
  carry the matching `(idx, is_frag1)` responder rule, and `Block:143` carries the M5 note. The PSQ half is
  out of my slice.
- **G-4's whole-table pair expansion is landed in Parent §3.2.** `Parent:119` states the boundary is one
  `(rob_idx, uop_idx)` pair and `Parent:121–129` expand it row by row for orders 1, 2/3, 3b/3c, 4, 5, 6, 7,
  7b/8/8b and 7c, and `Parent:149` attests "nothing here is pending". §1.2a's row-2 kill-filter entry
  (`Parent:36`) makes "a `rob_idx`-only read … a hard raise" explicit, matching G-4's `Homes:` for Parent.
  `VecLSQ:132` (§3.5 #1) is the one deliberate exception and states why (per-instruction record, so the
  test is the pair's `rob_idx` component) — that is a reasoned asymmetry, not a stale row.
- **§20 M2 (`reserve_credits` keyed by `vsq_id`) is applied at every Parent site**: `Parent:54` (W1),
  `Parent:95` (§2 deleted-FF row), `Parent:112` (§3.1 #2), `Parent:195` (§3.6 rule 2) all give
  `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`, and `Parent:112` explains the un-STA'd branch the key
  exists for. `TBInject:115` carries the same four-mutator/`vsq_id`-keyed census.
- **§12 R2 / §20 R1–R2 credit single ownership.** `Parent:95` deletes `state_psq_credits` ("A parent-held
  mirror FF would be a second counter"), `Parent:114` makes the admission read combinational on the PSQ's
  `free_credits`, and `Parent:261`/`:263` turn both into asserts. Consistent with `PSQ` owning the counter.
- **Frontier count is five everywhere in this slice.** `Parent:38`, `:159`, `:167`, `:266` and
  `TBInject:125`, `:137`, `:155` all state five (`st_addr_ready`, `drain`, `visibility`, `retire_ready`,
  `data_ready`), the retired `st_data_ready_vec` row (`Parent:173`) explicitly distinguishes itself from
  `data_ready`, and `TBInject:125` adds the `data_ready_frontier_sample` + `sq_empty_sample` pair with the
  "The frontier set is FIVE; nothing in this file may present it as four" rule.
- **ORB/NSQ visibility vs ADR §5.** `Parent:37` renders §5's reader-guard as the expanded nine-site list
  (forward query + RAW P0–P3 + `C_SMF` `block_ref` + frontier advance + drain comparator + LFST walk = 9),
  rules it PSQ-internal with "the parent holds NO row for it", and states the swap-stall rule — faithful to
  §5 including the swap-stall sentence. `Parent:95` matches §5's "free counter's init = PSQ + ORB entries".
  The `visibility_frontier` row (`Parent:165`) carries §5's "PSQ-visible-or-drained, woken on
  promote-or-drain" and correctly marks §13 R5's supersession of the load-completion reading rather than
  silently dropping it.
- **NSQ has defined exits and no wedge as written.** Park (rule 2), in-order promotion at
  `free_credits ≥ head.nsLsElem` (`Parent:195`), and squash drop with no credit held
  (`Parent:144` order 7b, consistent with credits being taken only at the promotion edge). Liveness closes:
  §2.6's `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` holds at both tiers (parity 80 ≥ 16, minimal 20 ≥
  16 per §20's ORBSize bullet), so the parked head's `nsLsElem` is always eventually coverable by older
  drains, and rule 0 (`Parent:191`) removes the arrival-stream dependency. Vector-only membership
  (`Parent:194` rule 1) matches §6.
- **§20 G-13 `vl`/`vstart` granularity is applied at all four sites in this slice** — `VecLSQ:70` (record
  row + "ABSENT FROM THE PER-UOP TABLES BY CONSTRUCTION"), `VecLSQ:83` and `VecLSQ:107`/`:101`,
  `Parent:55` (W2's participation formula with the `uop_idx` term), `TBInject:65`/`:67` ("IDENTICAL on
  every sibling uop"; "the stub emits no per-uop `vl`/`vstart` pre-slice"). Set-wide `grep -rn
  "pre-slice\|preslice"` returns three hits, all stating the ruled position or negating the old one — the
  fabricated-citation half of G-13 is clean here too.
- **§20 M4's shape group and G-5's echo pair** are present on both vector execute ports at
  `Parent:55`, `VecLSQ:47`/`:48`, `TBInject:67`, `:154` (`vecMode/eew/nf/vl/vstart/nsLsElem` +
  `cluster_id`/`iq_local_id`); only `field_idx`/`chunk_idx` are missing from the store port (F-03).
- **§20 G-11/G-20 fan-out and epoch echo** are consistent: `Parent:41` and `:85` route `translate_result`
  by `tlb_hint` and strike the `tag`-keyed form; `TBInject:124` makes both fields intake-and-echo with the
  single named `stamp_epoch` override (F-25), and `TBInject:124`/`:131` keep PAR-4's "never on `tlbi_inv`".
- **Self-containment of the decode/IQ-side obligations — the two checks I was asked to run, at HEAD:**
  `IQ_Block_Spec.md` carries the record split — `grep -c mb_index` = 2, `dest_vec_reg` = 2,
  `iq_local_id` = 7, `cluster_id` = 12, and `VectorLsIqSize` is defined at `IQ_Block_Spec.md:1278` (and
  forward-referenced at `:52`), so §20 G-5/G-17's IQ homes are landed; `VecLSQUop` at `Block:330–352`
  carries `sew, lmul, eew, nf, uopIdx, field_idx, chunk_idx, vecMode` but **no `uopNum`**, which is exactly
  why F-08 and G-A matter. `docs/superpowers/o3_execute/VECTOR_LMUL_UOP_SPLITTING_REQUIREMENTS.md` exists
  (3,928 B) but contains **0** occurrences of `uopNum` — the splitting contract this slice consumes lives in
  Block §2.1/`Block:594`, not in that file.
- **W-row census is arithmetically sound.** Counting the `W#` column of `Parent:54–81` gives 28 rows
  (W1–W21 with no bare W6, plus W2a, W4a, W4b, W18a, W18b, W19b), matching `Parent:50`'s index and the
  `test_wrow_census.py` assert at `Parent:266`, including the "W4a/W4b sit after W20" adjacency
  correction.
- **Dead-spelling sweep for the record restructure.** `grep -rn "uops\[" LSQv2_*.md` returns hits only in
  supersession/strike contexts (`VecLSQ:6/28/204/243/247`, `Block:758`, `LoadUnit:288`), and
  `grep -rn "VecUopEntries" LSQv2_*.md` returns only "DELETED"/struck rows. No live site in this slice uses
  the dead per-uop spelling; `ls_insts[rob_idx]` is used consistently (`VecLSQ:70/101/109/115/132`,
  `Parent:113/127`).
- **§7 vector unaligned and §11 carry-overs.** `TBInject:70` states "vector unaligned RAISES at s0 — ADR
  0043 §7: the stub uses it as a negative case, expecting the address-misaligned FaultInfo, never a fragment
  merge", and `VecLSQ:87` carries §7's EEW-natural-alignment raise as the guard underpinning
  `cflow_count ≤ issued flows`. Parent §0's line 20 restates §11's TLBI stale-on-entry + epoch reversal with
  the three-structure `tlbi_sync_comp` aggregation, and `Parent:71` adds the §20 PSQ `stale_count`/
  `has_stale` half.
- **Parent↔VecLSQ/VSQ interface names agree**: `set_store_delivery_done(tid, uop_id)` (`Parent:77` W19b ↔
  `VecLSQ:64`), `uop_drained(tid, vsq_id)` (`Parent:78`), `free_store(tid, vsq_id)` (`Parent:147`),
  `mark_store_addr_ready(vsq_id)` (`Parent:58`), `set_can_wb` (`Parent:67`), `mdp_wakeup(tid, vsq_ids)`
  (`Parent:69`), `set_executed(tid, uop_id, fault)` with the fault leg produced (`Parent:76`, matching
  `VirtualStoreQueue:82`).
- **V10/cflow ownership boundary** — `Parent:19` and `VecLSQ:24`/`:169` agree that VectorLSQ computes no
  cflows and that the store-side builder is StoreUnit §3.1a per §16 `g-15`, with the mis-attributed
  "VectorLSQ/STA-LDU territory" phrasing struck.
- **`VEC_LFST_ENABLE`** — `TBInject:24` and `:175` carry §18's ruled identity (bit 9 of `0x5C2`, reset 0)
  with both legal drivers and no shadow register; §8's provenance note correctly records that §16/§17 did
  not rule it.
- **VecLSQ §164's I16/G-5 narrowing** matches §14 G-5 (the intra-uop guard's site is the RAW query P1 plus
  the PSQ CAM, not registration eligibility) and cites `RAW §3.3`/`PSQ §3.3`.

## Not covered / out of reach

- PSQ, VSQ, VLQ, Block, StoreUnit, LoadUnit, LRQ, RAR, RAW, StoreSet, MergeBuffer, LQSupport and DTLBProbeCL
  were read only for cross-checking a claim in my three files; their internals, and in particular whether
  §20 G-1/G-10/M4/M5/G-17 are correctly applied *there*, belong to the owning reviewers.
- I did not run `tools/diag/homes_dependent_census.py` (BRIEF §7 item 1) or any CL model/test; the review is
  read-only and my task did not authorise execution.
- Line-number-based citations are for HEAD `720fef444f` with `docs/status.md` locally modified; the three
  spec files themselves are unmodified in my working tree.
- Whether `O-6`, `PAR-3`, `PT-H3`, `C1-5` and similar tags denote rulings the ADR will adopt is a grill
  question, not a spec question; I verified only that the token is or is not present in ADR 0043.
- Timing realizability of every CL claim in these files was spot-checked (record free committing at
  `@update_ff` per `VecLSQ:144`/`:146`, the combinational `free_credits` read at the admission edge, the
  per-cflow `write_addr` pacing) but not exhaustively; no `SAME-CYCLE` claim in this slice was found
  unrealizable beyond F-04's contradiction.

# Independent Consolidated Review — Dispatch / Rename / IQ (spec + CL)

> **v2 (2026-10-30):** Round-2 update after the spec-rebuild pass. Every Round-1 finding is now
> annotated `RESOLVED` (with the ruling that settled it and the spec change applied) or `OPEN`
> (no ruling exists — needs a grill decision or a CL fix). §0–§2 are the current status; §3 is the
> four review questions **re-answered against the updated specs**; §4 preserves the Round-1
> (2026-10-28) finding text for the record.
>
> **Round-1 provenance:** performed fresh from the specs, ADRs, and CL code only; no other
> reviewer's report in `docs/reviews/` was read. No tests were run (review-only).
> **Round-2 actions taken:** `IQ_Block_Spec.md` rebuilt (normative = ADR 0027/0033+P3r4/0034+P7/0042
> model; superseded model → Appendix A); `Dispatch_Block_Spec.md` rebuilt (Round-9 FIFO+rdy+4-FSM
> ruling); `Rename_Block_Spec.md` and `RenameMap_Block_Spec.md` updated (confidence signal,
> checkpoint interface/CAM ownership, trap path, capture timing, position keys, SC can_commit);
> `FreeList_Block_Spec.md` links fixed.

---

## 0. Round-2 resolution ledger

Rulings used: `o3_execute/CONTEXT.md` **Dispatch Round-9 grilling (2026-07-09)** and **IQ Round-8
grilling (2026-07-09)** · **ADR 0027** (STA/STD) · **ADR 0033** + P3 round-4 amendment (wakeup
engine, drain invariant) · **ADR 0034** + P7 amendment (SRE) · **ADR 0041** (fence/aq/rl) ·
**ADR 0042** (position keys, `dispatch_slot`) · **ADR 0043 §20 G-5/G-39** (echo edge, returning
`iq_dispatch`) · **ADR 0005** (+ its 2026-07-05 review amendment) · **ADR 0006** · **ADR 0009** ·
**ADR 0010** · plans **2026-08-05 Fix A** (checkpoint save after dispatch; phys-reg-leak handling),
**2026-08-05 trap-handler**, **2026-09-05** (P1/P2/P7), **2026-09-25** (P8 D7/#80), **2026-09-26**
(Design C).

| ID | Round-1 finding | Status | Ruling / action |
|----|-----------------|--------|-----------------|
| S1 | IQ spec normative body = superseded model | **RESOLVED** | ADR 0033+P3r4 / 0034+P7 / 0027. IQ spec rebuilt; live model normative; old model → Appendix A. |
| S2 | Insert contract contradiction (batched vs per-slot ack; `recordProducer` caller) | **RESOLVED (contract)** / sub-item OPEN | ADR 0033 §2 rules batched `iq_dispatch`, rdy ≥ `len(reqs)` counting pending, all-or-nothing retry — now stated in both specs; `recordProducer` caller resolved as Dispatch (ADR 0007 owns the gem5 `iew.cc:1058` path). **OPEN sub-item:** the NOP-bypass-vs-normal-insert mechanism itself is unruled (IQ §3.1 `OPEN`). |
| S3 | Dispatch spec (skid+5-FSM) vs CL (FIFO+rdy+4-FSM) | **RESOLVED** | Round-9 grilling rules FIFO + rdy() backpressure + 4-state FSM; skid/5-FSM/`sortInsts`/`Unblocking` explicitly rejected (gem5 C++ artifact). Spec rebuilt. `ic_drain` removal ruled (dead-interface sweep, LSQ §1.3). `bc_dispatched*` demoted to shadow-counter mode (LOW open: unpopulated in CL baseline). |
| S4 | `fe_branch_confidence_high[tid]` stale in normative text | **RESOLVED** | ADR 0005 2026-07-05 review amendment: per-instruction `dr_inst_branch_confidence_high`. Text fixed in Rename §3.9 + RenameMap §2.4. |
| S5 | RenameMap seqnum/FreeList-checkpoint text vs ADR 0006/0009 | **RESOLVED** | Normative text purged: Phase 1 is RenameMap-only; seqnum diagnostic; §8 constraints 5/7 re-keyed (ext-distance). |
| S6 | Checkpoint signal names / "optional" vs ADR 0005 mandate | **RESOLVED** | Names unified (`rmap_ckpt_save_done_id`, `rmap_ckpt_id`, `rmap_ckpt_restore_tid`); "optional" removed (mandatory, ADR 0005). |
| S7 | Checkpoint CAM ownership ambiguous (Rename vs RenameMap) | **RESOLVED** | P8 D7 / #80: RenameMap owns the tag store + CAM; `rmap_ckpt_restore_id` is a hint; Rename consumes the returned slot. Stated in Rename §1.3 + RenameMap §4.6. |
| S8 | Dead `../changes/` ADR links | **RESOLVED** | All in-scope specs re-pointed to `../superpowers/`; rebuilt specs carry working links. |
| S9 | Naming/production mismatches (`ri_size`, `readySrcIdx`, `iew_block`) | **RESOLVED** | Unified in the rebuilt specs (`bc_iew_block`/`bc_iew_unblock` single spelling; `src_ready`; `ri_size` documented derivable). |
| S10 | Dead IQ subsystems spec'd as normative | **RESOLVED** | Moved to IQ Appendix A (supersession map with ADR pointers). |
| S11 | `canRename(inst)` undefined / capacity-check mismatch | **RESOLVED** | Grounded contract: `can_rename()` pre-check (RenameMap §4.5) + per-slot `rename_resp_valid` authoritative; undefined per-instruction call removed (Rename §3.2). Residual policy question folds into C2. |
| S12 | Specs seqnum-keyed vs model position-keyed | **RESOLVED** | P7 / ADR 0009/0010/0034-P7/0042: all walk-range / drain / squash predicates re-keyed to alloc positions in Rename/RenameMap/IQ/Dispatch; seqnum labeled diagnostic. |
| M1 | ADR 0033 wakeup engine unstated | **RESOLVED** | IQ §3.2/§4.1/§5.2–§5.4 now state consumer_mask/pending_src_count/producer_mask/producer_seqnums/acked masks, dedup, single-fire, NACK pinning (incl. the P3 round-4 backstop the CL implemented). |
| M2 | ADR 0034 SRE squash unstated | **RESOLVED** | IQ §2.5/§3.6/§4.4/§5.6 state the SRE model + P7 position predicate + `was_squashed` sticky flag. |
| M3 | ADR 0027 STA/STD unstated | **RESOLVED** | IQ §2.6/§3.3/§5.8 state the split, paired_idx, RS2→STD routing, AMO/SC dual-register + paired-atomic slot ownership (ADR 0033 §9 addendum). |
| M4 | ADR 0041 fence/aq/rl anchors unstated | **RESOLVED** | Dispatch §2.5 states the anchor allocation rules. |
| M5 | P1/P2/P7/ADR 0042 position keys unstated | **RESOLVED** | `rob_idx`/`alloc_no`/`sre_id`/`dispatch_slot` threaded through Rename §1.2, Dispatch §2.1/§2.4, IQ §3.1/§3.5. |
| M6 | Trap squash path unstated | **RESOLVED** | Rename §3.8 states `bc_trap_squash` → `arch_map_restore`, forced-checkpoint re-arm, boot re-seed (plan-set 2026-08-05). |
| M7 | Producer-tracking interfaces unstated | **RESOLVED** | Dispatch §2.3/§2.7 + IQ §3.1/§4.2 state `sb_set_producer`/`sb_get_producer`/`iq_set_dependency` (ADR 0033 §2/§11). |
| M8 | Bulk commit / bundle call shapes | **RESOLVED** | Already spec'd (RenameMap §2.2/§4.3); noted vs CL `rename_bundle` shape (benign). |
| M9 | W1 echo fields + `VectorLsIqSize` spec'd but absent in CL | **OPEN** | Ruled present (ADR 0043 §20 G-5/G-39) — spec keeps the contract (IQ §3.9, explicit `OPEN` marker). CL has zero occurrences; LSQv2 admission sizing depends on it. Needs: implement in CL **or** re-rule/strike. |
| M10 | `bc_serialize_after_active` gate absent in CL | **OPEN** | Known gap #10 (never asserted); no ruling removes or implements it. CL uses undocumented BranchIQ CondBranch serialization. Needs grill. |
| M11 | CL re-decodes machInst vs "object reference" statement | **RESOLVED** | Documented as CL artifact + RTL note (Rename §1.2, Dispatch §2.1). |
| M12 | SC `set_can_commit` row vs revision 6c | **RESOLVED** | Revision 6c (user-approved) folded: SC can_commit only via SQ ack (Rename §3.7). |
| C1 | rename_cl FreeList-empty abort missing undo (leak) | **OPEN — bug** | The mechanism is ruled (plan-set 2026-08-05 Fix A "phys reg leak handling"): `clear_bypass()`+`clear_alloc()` on abort. The `not all_valid` path (rename_cl.py ~L2069) skips it while the other two abort paths apply it. Needs: CL fix + regression test. |
| C2 | Partial-rename policy contradiction (no-rollback vs bundle-undo) | **OPEN** | No ADR/plan rules it. Spec retains the gem5-faithful statement with an `OPEN` marker (Rename §3.2); CL is bundle-atomic-with-undo. Needs grill (recommend adopting the CL contract + fixing C1). |
| C3 | `iq_dispatch` rdy/partial-accept mismatch | **SPEC RESOLVED / CL OPEN** | Spec states the ADR 0033 all-or-nothing contract (Dispatch §2.3, IQ §3.1); CL partial-fulfillment deviation marked `OPEN`. |
| C4 | Checkpoint capture timing (before vs after trigger rename) | **RESOLVED** | plan-set 2026-08-05 Fix A (grill-approved "move checkpoint_save after dispatch") rules the CL convention: capture **incl.** the trigger's rename; Phase-2 bound = trigger alloc position (exclusive). ADR 0005 §8's pre-rename pairing noted as the equivalent older convention — never mix the pairings (Rename §3.9). |
| C5 | Stale-wakeup drop is silent (flag only) | **RESOLVED (as ruled)** | ADR 0033 P3 round-4: `producer_mask` + seqnum compare **are** the correctness mechanism; flag is diagnostic. Spec records it (IQ §4.1/§5.4). Optional hardening (fatal under test) remains a recommendation. |
| C6 | R→IEW pipeline register absent in CL | **RESOLVED** | Round-9 contract: method call + rdy backpressure, same-cycle consume in CL, RTL may register (Rename §1.2/§4.2, Dispatch §2.1). |
| C7 | `handleMiscRegWaW` unimpl. + serializeAfter hold unimpl. | **PART OPEN** | Misc-WAW stays a declared known gap (Rename §3.5) — low. serializeAfter = M10, OPEN. |
| H-a | Specs advertise non-synthesizable normative structures | **RESOLVED** | S1 fix; superseded shapes confined to Appendix A. |
| H-b | CL select full-scan vs ready-queue shape | **SPEC RESOLVED / CL note** | Round-8 grilling rules per-cluster N×N age-matrix selection (cross-queue arbiter eliminated — now in IQ §2.2); ready-queue enqueue stated (ADR 0033 §5.6). CL full-scan noted as unrepresentative-of-RTL simplification (low). |
| H-c | `producer_seqnums` per-entry cost | **RESOLVED (as ruled)** | P3 round-4 documents the filter as design (HW-translatable backstop); cost note retained in IQ §4.1 with the cheaper-encoding option flagged. |
| H-d | Dispatch white-box `_free_count()` probe | **RESOLVED (spec) / CL under C3** | Spec states the interface-level batched rdy contract; the probe folds into the C3 CL-divergence item. |
| H-e | Rename critical path / bypass CAM cost | **RESOLVED** | Retained with existing mitigations (Rename §4.3); no ruling needed. |
| H-f | 1 load + 1 store/cycle LSQ bound | **OPEN (perf)** | Known M1 limitation; widening is a future LSQ change (documented in Dispatch §2.4). |
| H-g | `iq_dispatch` pending-scan cost | **RESOLVED** | HW collapse noted (free bitmap accounts for reserved slots). |

**Tally after Round 2: RESOLVED ×27 · OPEN ×7** (C1, C2, C3-CL, M9, M10, H-f, and the S2
NOP-bypass sub-item) **+ 2 low known-gaps** (misc-WAW impl, CL select scan).

---

## 1. Open items — what each needs

| ID | Needs | Suggested route |
|----|-------|-----------------|
| C1 | CL fix: add `clear_bypass()`/`clear_alloc()` undo to the `not all_valid` abort path in `rename_cl.py` (~L2069), matching the other two abort paths; regression test with mid-bundle FreeList exhaustion | Trivial-to-small implementation fix (mechanism already ruled by plan-set 2026-08-05 Fix A) — dispatch a fix through the standard flow |
| C2 | Choose the partial-rename contract: gem5-faithful prefix-commit (spec) vs bundle-atomic abort+undo (CL) | Grill (recommend bundle-atomic + C1 fix — simpler invariant: no partial batches in flight) |
| C3-CL | Align CL `iq_dispatch` with the ADR 0033 all-or-nothing rdy (or amend ADR 0033 to bless partial fulfillment + un-pop) | Grill-lite: pick one contract; then CL or spec edit |
| M9 | Implement the W1 dispatch-echo family (`entry_id`/`mb_index`/`dest_vec_reg` + `{cluster_id, iq_local_id}` on LSQ inserts + `VectorLsIqSize`) **or** re-rule/strike ADR 0043 §20 G-5's IQ-side half | Grill before LSQv2 admission sizing |
| M10 | Decide the SerializeAfter hold: implement `bc_serialize_after_active` per spec, or rule BranchIQ's local CondBranch serialization (plus a dead-field cleanup) as the mechanism | Grill (BranchIQ rule is the tested behavior) |
| H-f | LSQ pending-slot widening to recover multi-mem-op dispatch bandwidth | Future perf work (documented) |
| S2 sub-item | NOP handling: normal IQ insert (CL) vs gem5 `recordProducer` bypass | Grill when touching NOP efficiency |
| H-b (low) | CL select full-scan → ready-queue shape if RTL timing conclusions are needed from CL | Optional fidelity improvement |

---

## 2. Round-1 executive summary (2026-10-28, superseded by §0/§3)

| Question | Round-1 verdict |
|----------|-----------------|
| Spec consistent / clear / self-contained / coherent? | **No, not as a set** (S1–S12) — IQ spec normative body was a superseded architecture; Dispatch contradicted IQ and the CL on insert + flow control; Rename/RenameMap carried stale seqnum/FreeList text. |
| Hardware friendly? | **Mixed** — live design HW-sane; specs advertised non-synthesizable shapes (H-a); CL select scan + `producer_seqnums` cost concerns (H-b/H-c). |
| Functionally correct? | **Mostly, with hardening evidence**; C1 leak path + C4 capture contradiction flagged. |
| CL matches spec / missing function statements? | **No** — 12 missing-statement groups (M1–M12), 3 blocks diverged from normative text. |

---

## 3. The four review questions — RE-ANSWERED (2026-10-30, against the updated specs)

### Q1. Is the spec consistent, clear, self-contained, and logically coherent?
**Yes, at the design level — with the residual OPEN items explicitly marked in-line.** The three
specifications now describe one architecture: Dispatch's Round-9 FIFO+rdy flow control feeding the
batched `iq_dispatch` (ADR 0033) whose return value and dependency-setup duties are stated
identically on both the Dispatch (producer) and IQ (consumer) sides; the IQ spec's normative body is
the live wakeup/squash model (consumer-mask counters + SRE lazy squash) rather than an archaeological
dig; Rename/RenameMap speak the position-keyed (P7/P8) recovery language everywhere, with the
checkpoint CAM's single ownership and the trap-vs-mispredict split stated once. Cross-spec
naming is unified (`bc_iew_block`, `src_ready`, checkpoint signals). What keeps this from an
unqualified "yes": the OPEN items are *marked* rather than *resolved* — C2's two recovery contracts
and S2's NOP path still leave a reader two choices, and M9/M10 describe contracts with no live
implementation. Self-containment is now good: a reader needs the ADR set for rationale, but the
normative statements no longer contradict it.

### Q2. Is the spec hardware friendly (CAM minimized, logic levels balanced, throughput/latency optimized)?
**Yes for the ruled design; the remaining costs are documented and bounded.** The normative
structures map directly to HW: fixed-width `consumer_mask`/`acked_mask` bitvectors (no dependency
CAM, no linked lists), counter-based readiness, O(1) SRE wrong-path checks, free-bitmap allocation,
per-cluster N×N age matrices with ready-queue/priority-encode selection (the Round-8 grilling
eliminated the wide cross-queue compare along with the superseded global arbiter), 1R1W skid-free
flow control, bounded checkpoint tag window with construction asserts. Latency is explicit and
tight (`ISS_LAT=2`, `WAKE_LEAD=3` with the NACK-guard cycle; insert→select 1 cycle). Known costs,
all documented: the `producer_seqnums` stale-wakeup backstop (per-entry seqnum store — flagged in
IQ §4.1 with a cheaper-encoding option), the Rename lookup→SB critical path (mitigation noted), the
1-load-1-store LSQ dispatch bound (H-f, open perf item), and the pending-but-unimplemented W1 echo
family (M9) whose `VectorLsIqSize` sizing question is still live. The select path is the deepest
combinational round; FU allocation has been moved out of it (FUPool owns Phase B), which keeps the
budget sane.

### Q3. Is the design functionally correct?
**The ruled mechanisms are coherent and the CL exhibits strong hardening, but one concrete defect
and two contract ambiguities remain (not test-verified in this review).** Correctness-supporting
structure now visible in the specs: the P3 round-4 drain invariant (a slot frees only after issue,
preventing stale-mask delivery to recycled GIDs), single-fire completion asserts, the producer_mask
+ seqnum backstop, NACK pinning and the drop-at-ReadOperand re-issue machine, SRE cascading-squash
handling, the checkpoint coverage re-arm after every restore (trap and mispredict), and
allocation-conservation invariants. Remaining: **C1** — the FreeList-empty abort path in
`rename_cl.py` omits the ruled allocation-undo and can leak physical registers (HIGH, fixable
now); **C2/C3-CL** — the rename partial-rename policy and the `iq_dispatch` accept semantics each
have two live contracts, and the current pairings were never stress-proven against each other;
**M10** — the spec'd SerializeAfter hold is unimplemented (mitigated in practice by the tested
BranchIQ serialization, but the wrong-path window is spec-open).

### Q4. Does the CL implementation match the spec, and is the spec missing function statements?
**After the rebuild, the spec and CL describe the same design — the Round-1 gap has largely
inverted from "spec missing statements" to "a short, named list of CL deviations and unimplemented
contracts."** All 12 missing-function-statement groups are now stated in the specs (M1–M8, M11,
M12 resolved; M5/M6/M7 written in). The remaining CL-vs-spec deltas are exactly the OPEN list:
C1 (bug), C2/C3-CL (contract alignment), M9 (echo family unimplemented despite being spec'd and
LSQ-load-bearing), M10 (serializeAfter), the S2 NOP-bypass sub-item, plus two low-fidelity notes
(CL select full-scan vs ready queues; white-box scoreboard read at insert). One structural caveat:
because the specs were rebuilt from the *ruled* design (which the CL implements), future CL changes
must now track spec changes — the previous drift direction (CL ahead of spec) has been closed, and
the `OPEN:` markers in the specs are the single place to watch.

---

## 4. Round-1 findings archive (2026-10-28 — text preserved; see §0 for statuses)

*(The detailed finding descriptions below are the original review body. Per-finding status is in
the §0 ledger; where a finding was resolved by the spec rebuild, the current normative text lives in
the rebuilt `IQ_Block_Spec.md` / `Dispatch_Block_Spec.md` and the updated `Rename_Block_Spec.md` /
`RenameMap_Block_Spec.md`.)*

### 4.1 Spec quality findings (S1–S12)
S1 — IQ spec normative body described the pre-ADR-0020/0028/0033 model (seqnum CAM, dependGraph
chain-walk, MDU, instList, `fu_or_lsq_done_idx`, `wb_wake_seqnum`) with supersession notes layered
on top; the live design had no consolidated normative statements. S2 — Dispatch §1.2 (batched
all-or-nothing `iq_dispatch`) vs IQ §3.1 (per-slot insert + partial ack) both presented as current;
`recordProducer` caller contradiction (Dispatch vs "IEW, not Dispatch"). S3 — Dispatch spec's
gem5-faithful skid buffer + 5-state FSM + M2 squash walk + `bc_dispatched*` accounting vs the CL's
per-thread FIFO + rdy backpressure + 4-state FSM + P7-D4 drain; `ic_drain` spec'd but removed in
CL. S4 — `fe_branch_confidence_high[tid]` left in normative trigger text despite its own
supersession note. S5 — RenameMap §2.3/§4.6/§6.3/§8 kept seqnum CAM keys and FreeList-atomic
checkpoint restore as normative text. S6 — checkpoint signal name/optionality mismatches. S7 —
checkpoint CAM ownership (Rename pseudo-code vs RenameMap single-source). S8 — all `../changes/`
ADR links dead. S9 — `ri_size`/`readySrcIdx`/`iew_block` naming drift. S10 — dead IQ subsystems
(nonSpecInsts dict, instList, seqnum CAM, MDU, replay lists) spec'd with reset values and drain
conditions. S11 — `canRename(inst)` undefined; `rmap_can_rename_result` semantics differed between
specs. S12 — specs seqnum-keyed while the model is position-keyed (P7/P8).

### 4.2 Missing function statements (M1–M12)
M1 ADR 0033 wakeup engine (consumer_mask, pending_src_count, producer dedup, stale-wakeup filters,
early-ack/NACK, single-fire). M2 ADR 0034 SRE lazy squash (sre_id threading, shadow, position
check, was_squashed). M3 ADR 0027 STA/STD split (2 slots, paired_idx, RS2→STD, dual-register).
M4 ADR 0041 fence/aq/rl SQ barrier placeholders. M5 P1/P2/P7/ADR 0042 keys (rob_idx, alloc_no,
dispatch_slot, sre_id). M6 trap squash (bc_trap_squash, arch_map_restore, forced re-arm). M7
producer tracking (sb_set_producer/sb_get_producer/iq_set_dependency). M8 bulk commit/bundle shapes.
M9 W1 echo fields + VectorLsIqSize (spec'd, zero CL occurrences — OPEN). M10
bc_serialize_after_active (spec'd, never asserted — OPEN). M11 dict+re-decode vs object-reference
statement. M12 SC set_can_commit vs revision 6c.

### 4.3 Correctness findings (C1–C7)
C1 (HIGH) — `rename_cl.py` `not all_valid` abort path (~L2069) skips the `clear_bypass()`/
`clear_alloc()` undo applied by the other two abort paths; pending bypass writes + FreeList pops
commit while the batch is retried → phys-reg leak/spec_map pollution (OPEN — bug). C2 — spec's
"partial rename retained (no rollback)" vs CL whole-batch abort+retry (OPEN). C3 — `iq_dispatch`
rdy/partial-accept: spec both sides disagreed; CL was a third variant (spec resolved per ADR 0033;
CL divergence OPEN). C4 — checkpoint capture point (spec pre-rename vs CL post-trigger) — RESOLVED
by plan-set 2026-08-05 Fix A in the CL's favor. C5 — stale-wakeup drop + diagnostic flag (RESOLVED
per P3 round-4). C6 — R→IEW register absent in CL (RESOLVED per Round-9 contract). C7 —
handleMiscRegWaW unimplemented (declared gap) + serializeAfter hold unimplemented (= M10, OPEN).

### 4.4 Hardware findings (H-a–H-g)
H-a — specs advertised non-synthesizable normative structures (RESOLVED via rebuild). H-b — CL
select full-table scan vs ready-queue shape (spec resolved per Round-8; CL note). H-c —
`producer_seqnums` per-entry seqnum store cost (RESOLVED as ruled design; cost documented). H-d —
Dispatch white-box `_free_count()` probe (spec resolved; folds into C3-CL). H-e — Rename critical
path + intra-bundle bypass CAM (documented, mitigations kept). H-f — 1 load + 1 store/cycle LSQ
bound (OPEN perf). H-g — `iq_dispatch` pending scan (HW collapse noted).

### 4.5 Positive observations (Round-1, still valid)
Extensive CL hardening (single-fire asserts, stale-wakeup filters, lost-wakeup guards, phys-reg
conservation invariant, P8 construction asserts, CAM-miss hard errors, fail-loud P7 directives);
good latency budgeting (registered-select split, deferred FU allocation); sensible SMT/parameter
surface; FreeList single-write count discipline; checkpoint tag window sizing with construction
asserts.

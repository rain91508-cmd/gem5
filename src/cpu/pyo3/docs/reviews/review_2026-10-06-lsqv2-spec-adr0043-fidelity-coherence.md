# Review: LSQv2 spec set vs ADR 0043 — fidelity + coherence (2026-10-06)

**Scope.** A complete, independent review of the LSQv2 spec changes in commit
`edcbfe4d96` (ADR 0043 + the Gate-2 cflow-era re-audit of all 15 specs) and its
follow-up `343ccf84b6` (Gate-2 review fixes + R5/R6 rulings — "LSQv2 spec set
closed"), against the design authority **ADR 0043** (13 sections: Q1–Q40 +
R1–R6) and the related **plan-set** `2026-10-03-plan-set-lsq-v2-refinement.md`
(Rev S1–S3).

**Three questions asked:**
1. Have all design changes in ADR 0043 and the related plans been **faithfully**
   updated into the spec?
2. Is the updated spec **consistent** (no cross-file / intra-file contradiction)?
3. Is it **clear, self-contained and logically coherent**?

**Method (main agent, no sub-agents, per instruction).** Read every artifact at
HEAD (`ad9903b463`; the `LSQv2_*` specs are unchanged since `343ccf84b6` — verified
by `git diff 343ccf84b6..HEAD`): ADR 0043 (all 13 §), the plan-set (S1–S3),
the two Gate-2 reviews + `response_2026-10-05`, both fixlogs, and all 15
`LSQv2_*` specs. Every finding below is re-confirmed by direct grep against the
raw files (file:line cited). Verdicts are mine.

---

## Verdict (headline)

**Q1 — Fidelity: substantially FAITHFUL.** Every mechanism ADR 0043 rules
(§1–§13, Q1–Q40, R1–R6) has a normative home in the spec set, correctly stated,
with supersessions struck and cross-referenced. I found **no ADR mechanism that
is missing, mis-homed, or contradicted at the mechanism level.** This matches
the prior Gate-2 audit's own conclusion ("the translation is faithful").

**Q2 — Consistency: NOT fully consistent.** The R5/R6 and R2 follow-up passes
left **live stale text** that directly contradicts the ruling applied elsewhere
in the *same* file or a sibling file. Two are correctness-relevant
(H-1, H-2 below). The consolidated fixlog's claim that "all superseded terms
have zero live uses" and "shared names uniform" is **not true** — the sweep was
incomplete, exactly the failure mode Review A flagged one wave earlier.

**Q3 — Clear / self-contained / coherent: mostly, with caveats.** The set is
well-structured and honest about its own gaps (the `[g-*]` flags are genuine
ADR-silent items, not invented mechanism). But: (a) one gap — **[g-5]**, the
cflow beat payload vs the frozen 64-bit `StoreToDCacheReq.data` — is a real
**frozen-interface blocker** that makes the store-drain path unimplementable as
written until ruled; (b) a handful of editorial duplications and one stale ADR
Status line reduce clarity and mis-state completion.

**Bottom line:** the spec set is **faithful and near-closed, but not yet
"closed"** as `343ccf84b6`'s message and `status.md` claim. It needs one more
short cleanup pass (the 9 defects below, ~all one-liners) and one architect
ruling on **[g-5]** before Batch-1 implementation is safe. None of the defects
re-opens a settled mechanism; they are translation residues.

---

## Part A — ADR 0043 → spec fidelity (mechanism map)

Every ADR section traced to its normative home(s). "✓" = present, correctly
stated, supersessions struck. This is the evidence for the Q1 verdict.

| ADR 0043 | Mechanism | Spec home(s) | ✓ |
|---|---|---|---|
| §1 | cflow (per-64B-line coalesced), bank geometry (banks=VLENB, `bankaddr=log2(64/VLENB)`), one beat/cflow, bank-conflict splits, symmetric load+store; B-6 operand set on execute ports; replay re-translates from LRQ stored addr | Block §0 Cflow row / §3.5(a); PSQ §0/§3.1; StoreUnit §3.1a; LoadUnit §3.1a/§3.7; VectorLSQ §3.4 | ✓ |
| §2 | free-list PSQ; dispatch reserves `nsLsElem`, STA allocates `psLsElem` + releases delta; masked-off flows allocate nothing (`vec_inactive` deleted); ORB sizing = dispatch→STA window | PSQ §0/§3.0/§3.1; Block I1/§2.2/§2.6; VectorLSQ §0 | ✓ |
| §2a | drain in VSQ program order; K=DcacheWritePorts beats/VSQ entry; `storesInFlight`=allocated cflows; I4 at uop granularity | PSQ §3.5; Block §6.2 step5 | ✓ |
| §3 | VSQ-id age matrix; PSQ entry carries VSQ id; linked entries, VSQ holds link head | VSQ §3.4/§1.3 (home, M6); PSQ §2 (reads, doesn't own) | ✓ |
| §4 | uniform `{line PA, 64-bit bitmap}` key; youngest-match, no merge; `C_SMF` on uncovered incl. same-uop pair; RAW line-granular one slot/cflow; **intra-uop guard at all 3 match sites** | PSQ §3.3; RAW §3.3 P1 (I16); Block I16 | ✓ |
| §5 | ORB smart PSQ extension; full bidirectional swap incl. addr-ready evictions; visibility frontier = sole correctness pillar; reader-guard; free-counter init = PSQ+ORB; ORB never forwards/translates | PSQ §3.6; Block §0 ORB row/I18 | ✓ |
| §6 | NSQ vector-only park; VSQ-order promotion; STA+STD together; VLD-NSQ withdrawn; backpressure = VSQ-full ∨ NSQ-full | Parent §3.6 (home); Block §0 NSQ row | ✓ |
| §6a | **load redesign:** VLQ per-uop ledger; LRQ per-cflow physical structure (scalar-uniform, generation-side backpressure, I12 tie superseded); load commit mirrors R1–R3; MDP gates per-uop; MergeBuffer shape unchanged | VLQ (whole); LRQ §0/§3.1/§3.8; Block I12/§6.4 | ✓ |
| §7 | one address/PSQ entry (`paddr2` superseded); UnalignQueue scalar-cross-line only; **vector unaligned raises** (F-61/F-62 superseded) | PSQ §0/§5; StoreUnit §3.1#2c/§3.6; LoadUnit §3.1#5; Block §1/§0 UnalignQueue | ✓ |
| §7a | `nsLsElem`/`psLsElem` naming (`numLsElem` repurposed) | Block §0 rows; §2.1 `NsLsElemW` | ✓ |
| §8 | one ROB entry per vector instruction (D-1=B); **R1** head-early per-uop drain; **R2** drain-then-trap (`vstart=uop_idx·(VLEN/EEW)+elem`); **R3** post-vstart cancel; vstart 3-case; STD uop-granular + per-cflow routing + ORB temp-store | VSQ §3.2; Block §0 vstart/§6.4a; StoreUnit §3.5; PSQ §3.2 | ✓ |
| §9 | vector stores get LFST entries, **CSR-gated**, per-uop (never per-cflow); vector-load SSIT at instruction PC; perf-only, RAW backstops | StoreSetCL §0/§1.1/§5; Block §2.3 | ✓ |
| §10 | VSQ-only barrier placeholders (6 companions); VSQ-id ordering frontiers; **AMO-DRAIN** (AMO+LR+SC) via `aq_class`→`C_ST`; C-2 RMW hook / C-3 single-write / C-6 SC 3-term / C-7 armed-intent / C-8 NC fault / C-9 misaligned raise / C-10 `atom_w`; retention pkg (G-5/G-6 reject XS NoSpec) | VSQ §3.6; Block §6.3/§6.5; LoadUnit §3.9; StoreUnit §3.3/§3.4; PSQ §3.3 | ✓ |
| §11 | TLBI stale-on-entry + epoch; violation class-pending bits; addressed CBOs = real entries; scalar in-line native / cross-line UQ; admission credit-edge + NSQ slack; Nack entry-driven retry; `fu_early_complete` entry-dedup; credit-metered sizing; parent publication table (`st_data_ready_vec` retired); exec-context call; per-uop `create_vec_load` (Q40) | Block §6.6/§6.7/§3.6; PSQ §3.9; LRQ §3.6/§3.7; Parent §3.4/§3.5; MergeBuffer §3.2 | ✓ |
| §12 R1 | `sq_snap` = pre-own-reserve VSQ frontier (breaks AMO-DRAIN cycle; proves empty window) | Block §0/§6.3 (proof); VSQ §3.3a; LoadUnit §3.9; RAW §0/§1.1 | ✓ |
| §12 R2 | PSQ owns `PSQCredits` (`free_credits`); parent reads combinationally; `state_psq_credits` FF deleted | PSQ §2/§3.0; Block §2.2/§2.6; Parent §2/§3.1 | ✓ (but see **M-1**) |
| §12 R3 | LRQ allocates at GENERATION; s3 `enqueue` = replay re-enqueue; `free_count ≥ k` atomic prealloc | LRQ §3.1/§3.8; LoadUnit §3.1a#3; Block I12 | ✓ |
| §12 R4 | VSQ RETIRE (`set_can_wb`+retire ptr, stays `allocated`) vs FREE/DEALLOC (drained∧freed∧ORB-empty) | VSQ §2/§3.2; PSQ §1.2/§3.5; Block §6.2 | ✓ |
| §13 R5 | visibility hold unified: RAW registration/release key = visibility condition (subsumes addr-ready); store check fires at PSQ entry (STA/promotion); **row-6b park STRUCK**; **R1 AMENDED** (store retires only PSQ-resident ∧ check-complete ⇒ ORB store holds ROB head ⇒ load held by program order); ORB-no-drain liveness invariant | Block §0 I18/I4/§3.6/§6.1/§6.2/§6.4; VSQ §0/§3.2; PSQ §3.4/§3.5/§3.6/§3.8; RAW §0/§3.1/§3.2; LoadUnit §3.4 row6b-struck/§3.5; LRQ §3.2a | ✓ (but see **H-2**, **M-3**) |
| §13 R6 | `SEGMENT ∧ nf=0` = hard-raise (Spike `vle32_v.h`: field = count−1 ⇒ 0 = 1 field = non-segment) | VectorLSQ §2/§3.1#1/§8#8; Block §7 | ✓ |

**Plan-set fidelity (Q1, plans side).** The plan-set's own Status line correctly
records that **ADR 0043 supersedes its vector sections** (Rev S3). The
pre-ADR grill agenda (D-1, G-1..G-8, HD-1..HD-4, the Gate-1..6 rows) is either
(a) resolved by ADR 0043 (D-1=B chosen; G-1=AMO-DRAIN; G-2=AMO+LR+SC; HD-3
superseded by §11; etc.) or (b) carried as a named mechanism in the specs. The
three Phase-1 analyzer reports (A/B/C) map cleanly: A's 7 ADAPTs → §11 + the
`[g-*]` set; B's 13 mechanisms → §1/§2/§6a + the B-* fixes; C's 12 gaps → §10
+ the C-* package. **No plan-set decision is silently dropped.** B-14/B-15/B-16
(the verifier's three spec-text defects) are all applied (Block §3.5(a)#1 strike;
TestbenchInjection §3 "no `vl` term"; VectorLSQ §0/B-16). **Faithful.**

---

## Part B — Consistency defects (Q2)

These are **live contradictions** left by the R5/R6 and R2 passes. Graded by
impact. Each cites file:line at HEAD.

### HIGH

**H-1 — `execute_vec_load` is missing `uop_idx` in LoadUnit (M18 not applied to the load pipeline).**
- `Block §3.5(a)` (`LSQv2_Block_Spec.md:307`), `Parent W2`
  (`LSQParentCL:52`), `VectorLSQ §1.1` (`VectorLSQ:47`), and
  `TestbenchInjection §3` (`TestbenchInjection:59`) all carry
  `execute_vec_load(tid, rob_idx, **uop_idx**, base_vaddr, …)`.
- **LoadUnit does not:** `LoadUnit:16` (§0) and `LoadUnit:59` (§1.1 payload row)
  both read `execute_vec_load(tid, rob_idx, base_vaddr, stride, idx_operand, vma_mask, old_vd)` — **no `uop_idx`**.
- Why it matters: M18 is *correctness-relevant*, not editorial. Under D-1=B all
  sibling uops share `rob_idx`; the LoadUnit is the entry to the Vector-LDU
  coalesce stage, and without `uop_idx` it cannot address a specific load uop
  mid-instruction (the same argument StoreUnit/VectorLSQ state). The consolidated
  fixlog claims M18 landed ("the vector execute ports gain `uop_idx`") — it landed
  on 4 of 5 files; **LoadUnit was missed.**
- Fix: add `uop_idx` to LoadUnit §0 line 16 and §1.1 line 59 (one-liner each),
  matching Block §3.5(a).

**H-2 — RAW §0 still states the release test on the *addr-ready* frontier, contradicting R5 in the same file.**
- `RAW:19` (§0, the R5 bullet) and `RAW:57`/`RAW:83`/`RAW:93` (§1.3/§3.1/§3.2)
  correctly key registration/release on `visibility_frontier`.
- **`RAW:21`** (§0, the "ADR 0043 §10 (VSQ-id frontiers, I17)" bullet) still
  reads: *"the release test is `is_not_before(**st_addr_ready_frontier**, sq_snap)`
  over VSQ ids."*
- This is a **live normative contradiction inside one file**: §0 line 19 says the
  release key is `visibility_frontier` and that the addr-ready form "releases too
  early … a missed violation"; line 21 states the addr-ready form as the release
  test. A reader implementing from §0 gets the wrong (unsafe) key. The
  consolidated fixlog's "all superseded terms have zero live uses … `st_addr_ready_ptr`/`_vec`"
  sweep did not catch `st_addr_ready_frontier`-as-release-key (it only hunted the
  `_ptr`/`_vec` spellings).
- Fix: re-word `RAW:21`'s release clause to `visibility_frontier` (or strike the
  release half of that bullet and cross-ref §0/§3.2).

### MEDIUM

**M-1 — LQSupport §0 + header still say `PSQCredits` arithmetic "lives in the parent" (R2 residue).**
- R2 (ADR §12) rules the **PSQ** owns `free_credits`; the parent only reads it.
- `LQSupport:38` (§1.1a) and `LQSupport:130` (§5) are **correct** ("the PSQ's
  counter, read by the parent").
- **`LQSupport:7`** (header, ADRs-carried) says *"credit arithmetic lives in the
  parent/PSQ"* and **`LQSupport:18`** (§0 bullet) says *"The `PSQCredits` counter
  arithmetic … lives in the **parent** (LSQParentCL §2/§3.1)."* Both contradict
  R2 and the same file's §1.1a/§5.
- Fix: re-word line 7 and line 18 to "the PSQ owns `free_credits`; the parent
  reads it (ADR 0043 §12 R2)".

**M-2 — `set_reservation` signature disagrees across LoadUnit / StoreUnit.**
- `LoadUnit:82` (§1.2) and `LoadUnit:199` (§3.9): `set_reservation(tid, paddr, size)` — **3 args**.
- `StoreUnit:55` (§1.1): `set_reservation(tid, paddr, size, rob_idx)` — **4 args**; and `StoreUnit:97`/`§3.4#1` store `rsv.rob_idx`, which C-11's squash-clear needs (`rsv.rob_idx` younger than flush point → clear).
- The callee (StoreUnit) requires `rob_idx`; the caller (LoadUnit) does not send
  it. Not an ADR-0043 regression (the reservation registers are an ADR 0002
  carry-over), but it is a real cross-file interface inconsistency in a set that
  claims self-containedness, and it would break the C-11 squash-clear if
  implemented from LoadUnit's signature.
- Fix: add `rob_idx` to LoadUnit §1.2/§3.9's `set_reservation`.

**M-3 — VLQ describes the RAW release condition in stale addr-ready terms.**
- `VLQ:117` (§3.5): *"an at-risk load stays registered in LoadQueueRAW until
  **all older store addresses are ready** (RAW §3 release condition)."*
- `VLQ:184` (§7): *"RAW release = **all older store addresses ready**."*
- R5 changed the release key to the **visibility condition** (PSQ-resident ∧
  check-complete, or drained), which *subsumes* addr-ready. These two VLQ
  cross-refs still state the pre-R5 addr-ready semantics. Descriptive, not a
  mechanism the VLQ owns — but inconsistent with R5 and with RAW §3.2.
- Fix: re-word both to "until every older store is visible (PSQ-resident ∧
  check-complete) or drained — RAW §3.2 (ADR 0043 §13 R5)".

**M-4 — ADR 0043 Status line is stale (says R1–R4 + Gate-A/B/C fixes are "outstanding"; they are applied).**
- `ADR 0043:3`: *"…the R1–R4 rulings and the Gate-A/B/C review fixes are the
  **outstanding spec-edit work**…"* — but `343ccf84b6` applied exactly those
  (per its own message and both fixlogs), and ADR §12/§13 now carry R1–R6.
- Review A already flagged "ADR 0043 Status line stale"; the response doc's Gate-C
  plan listed the fix ("ADR 0043 Status line → Q1–Q40 + applied"); the
  consolidated fixlog claims record corrections landed. The Status line still says
  "outstanding" and omits R5/R6 from the headline — **a claimed fix that did not
  land** (record-integrity, see Part D).
- Fix: Status → "Accepted — Q1–Q40 + R1–R6; all spec edits APPLIED
  (`edcbfe4d96` + `343ccf84b6`)".

### LOW (editorial / clarity — do not affect correctness)

**L-1 — VSQ §0 has two near-duplicate "R1 AMENDED" bullets.** `VSQ:16` (full, with
consequences (a)–(d) + placeholder carve-out) and `VSQ:18` (a strict subset).
Redundant; merge into one to avoid divergence risk.

**L-2 — Block §2 repeats a whole sentence verbatim.** `Block:124`:
*"Every sub-block spec that previously opened with a local `XIdxW = ceil(log2(...))`
line now cites these rows instead — the formula is unchanged there; only the home
moved."* appears **twice** in the same paragraph. Delete one.

**L-3 — plan-set Status line stale.** `plan-set:3`: "Gate-A/B/C review fixes
**in progress**" — they are complete (`343ccf84b6`). Update to "applied".

---

## Part C — Clarity, self-containedness, coherence (Q3)

**Coherent: yes.** The mechanism graph is internally sound. I specifically
re-derived the load-bearing correctness chains and they hold:
- **AMO-DRAIN non-deadlock (R1).** `sq_snap` sampled pre-own-reserve + SQ-half-
  allocated-first ⇒ own SQ half at `vsq_id ≥ sq_snap` ⇒ `C_ST`'s
  `drain_frontier ≥ sq_snap` waits only for strictly-older stores ⇒ the
  drain⇐RMW⇐load⇐drain cycle is broken with no new term. Stated identically in
  Block §6.3, VSQ §3.3a, LoadUnit §3.9, RAW §0. **Consistent and proven, not
  asserted** (this was H2/M9; correctly closed).
- **R1-amended liveness (R5 + ORB-no-drain).** ORB has no D-Cache interface ⇒
  ORB cflow reaches memory only by promotion; promote-oldest/evict-youngest keeps
  the PSQ holding the oldest in-flight cflows ⇒ the drain frontier always
  advances ⇒ the amended retire gate (PSQ-resident ∧ check-complete) is always
  eventually satisfiable ⇒ monotone, no deadlock. Stated in ADR §13, PSQ
  §3.5/§3.6, VSQ §0/§3.2, Block I18. **Coherent.**
- **R4 no-aliasing.** VSQ entry holds slot + VSQ-id age key from enqueue to
  fully-drained ⇒ no in-flight load's `sq_snap` can alias a re-dispatched uop.
  VSQ §2/§3.2, PSQ §1.2. **Coherent.**
- **The `num_w_delay=2` ↔ 3-stage-RAW pairing** (RAW §4) and the **RAR born-released
  fold** (RAR §3.1#3) are both stated as jointly-normative with the visibility
  argument. **Coherent.**

**Self-contained: mostly, with one real blocker.** The specs cross-reference by
file+section and mostly avoid restating each other's mechanisms. The `[g-*]`
open items are **honestly flagged ADR-silent gaps, not invented mechanism** —
this is the correct discipline (IMPORTANT.md "STOP on spec gap"). But one of them
is load-bearing for implementability:

- **[g-5] — the cflow beat cannot ride the frozen store port (BLOCKER for the
  store-drain path).** A cflow beat carries up to `VLENB` **bank-scattered**
  bytes (16 B at VLEN=128 = 128 bits) plus a per-byte key set (H13), but the
  frozen `StoreToDCacheReq.data` is **64 bits** and its address/size is a single
  contiguous span (`Block:142` ElemDataW=64; `Block:239`; PSQ §3.5; StoreUnit §8;
  TestbenchInjection §4#6). Every one of those sites flags it and **does not
  invent a width** — correct discipline, but it means the E3 store-drain interface
  is **not implementable as frozen** under the cflow model. This is the single
  most consequential open item: it needs an architect ruling (widen
  `StoreToDCacheReq`, or add a keyed-beat field) before the PSQ drain engine can
  be built. The set is "coherent" here only in the sense that it consistently
  *defers* the question — it is not yet *self-contained* for the store datapath.

The remaining ~30 `[g-*]` flags (g-1 FlowIssueRate, g-2 ORBSize, g-3 NSQSize,
g-6 UQ high-side memoryType, g-7 `bc_free_sq_entries`, g-9 vector-LFST CSR name,
g-10 `barrier_processed` setter, g-11 `sc_released` residual, g-12 cross-line
high-side RAW coverage, g-13 R2/R3 trap owner, g-15 `elem_to_cflow` map owner,
g-16 PSQ re-translate W-row, g-17 data-only-ORB leak check, g-18 barrier carrier
frozen-port, g-19/g-19b residency notice / mixed hit-Nack, g-V1..V10, g-L11/L12,
g-P1..P4, g-R5-facts, g-dealloc-source, S1a MaxThreads) are genuine ADR-silent
routing/sizing/naming holes — each honestly recorded at its owner spec, none
blocking the *scalar* Batch-1 path, several blocking the *vector* path. They are
the correct next-grill agenda, not defects.

**Clear: yes, minus the editorial items in Part B (L-1/L-2) and the stale Status
lines (M-4/L-3).** The Block spec is a strong vocabulary authority (§0 concept
table, §2 "one width home", §8 as-applied tables for §12/§13). Sub-block §7 v1-delta
and §8 open-item sections are consistently present.

---

## Part D — Record integrity (fixlog claims vs. reality)

The consolidated fixlog (`fixlog_2026-10-05-gateABC-consolidated.md:37-38`) and
`status.md` assert the set is **closed** and that:
> "All superseded terms have zero live uses … `st_addr_ready_ptr`/`_vec` …
> Shared names uniform across the set …"

**This is overstated.** The sweep hunted the *named* struck spellings
(`state_psq_credits`, `ByteMaskW`, `sc_released`, `st_addr_ready_ptr`,
`st_addr_ready_vec`, `numLsElem`, …) but missed:
- `st_addr_ready_frontier` used as the **release key** (H-2) — a live use of the
  superseded *semantics* under a surviving *name*;
- "credit arithmetic lives in the parent" (M-1) — R2's superseded ownership under
  descriptive prose;
- "all older store addresses are ready" (M-3) — R5's superseded release semantics;
- `execute_vec_load` without `uop_idx` in LoadUnit (H-1) — M18 claimed applied.

This is the **same class of miss** Review A flagged one wave earlier ("the sweep's
term list was incomplete, and the record certified it clean"). The record again
certifies cleaner-than-actual. **Recommendation:** the "closed" claim in
`status.md:515` and `343ccf84b6`'s message should be downgraded to "closed except
the Part-B cleanup pass + the [g-5] ruling", and the sweep re-run keyed on
*semantics* (addr-ready-as-release, parent-owns-credits, rob_idx-only keys,
ports-without-uop_idx), not just on struck identifier spellings.

---

## Part E — Recommended actions (ordered)

1. **One short cleanup pass (all one-liners, no mechanism change):** H-1, H-2,
   M-1, M-2, M-3, M-4, L-1, L-2, L-3. Re-run a *semantic* sweep (Part D) to
   confirm no other addr-ready-as-release / parent-owns-credit / rob_idx-only-key
   / missing-`uop_idx` residues survive.
2. **Architect ruling on [g-5]** (cflow beat width vs the frozen 64-bit
   `StoreToDCacheReq.data`) — the store-drain path is unimplementable without it.
   This is the gating item for the vector store path; the scalar Batch-1 path
   (LQSupport/VLQ/RAR/RAW) is unaffected once H-2 lands.
3. **Then Batch-1 Lane-A** is genuinely clean (LQSupport H11 fixed; RAW needs only
   H-2). Lane-B/C remain gated on the `[g-*]` rulings as documented.
4. **Downgrade the "spec set closed" claim** in `status.md` until 1–3 land.

**No defect here re-opens a settled ADR mechanism or requires a new grill on
architecture** — the design is faithful and coherent. The work remaining is
translation hygiene (Part B), one frozen-interface ruling ([g-5]), and an honest
record (Part D).

---

*Reviewed at HEAD `ad9903b463`; `LSQv2_*` specs unchanged since `343ccf84b6`.
Docs-only review — no spec, model, or test file was modified by this review.*

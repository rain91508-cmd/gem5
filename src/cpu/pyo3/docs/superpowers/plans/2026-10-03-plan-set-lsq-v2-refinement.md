# Plan-set: LSQv2 spec-set refinement (2026-10-03)

> **Status: COMPLETE (superseded by the ADR — this plan-set is historical).** The 2026-10-04 grill (Q1–Q40) and the Gate-A/B/C + closure-review text passes are APPLIED. **Work since:** ADR 0043 §15–§20 (the wave-2 rulings, the `[g-*]` grill, the three closing rulings, the two final rulings, and the 2026-10-07 six-review grill), delivered to the 15 `LSQv2_*` specs in the five-pass sequence at commits `fc69d93e7c`→`e8cf02c66b`. **ADR 0043 is the binding authority** (§1–§20); this plan-set's vector sections are historical. *(Corrected 2026-10-07: the former closing clause — "the closure reviews' open `[g-*]` items are the next-grill agenda" — was stale; that grill ran as §16–§17 and its successor rulings as §18–§20.)*
> analyzers (A: v1-inherited adjudication; B: multi-flow gather/scatter; C: AMO/ordering).
> It is the implementers' authoritative input **only after** the grill gate resolves §5.
> Authority order: **ADR 0043 §1–§20 >** existing plan-set R9/R10 > spec-set S3/S4 > Block §2/§3/§5 > sub-block. **SUPERSEDED (ADR 0043 §1–§20):** these plan-sets are historical and are superseded by ADR 0043 wherever they conflict.
> Prior rulings in `docs/reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md` §8
> (Q-1…Q-13, F-57…F-62, seqnum ban, INV-RECOVER) are **authoritative and not re-litigated**.

**Source reports (Phase 1 deliverables):**
- `docs/reviews/analysis_2026-10-03-lsq-v2-A-v1-inherited-adjudication.md`
- `docs/reviews/analysis_2026-10-03-lsq-v2-B-multiflow-gather-scatter.md`
- `docs/reviews/analysis_2026-10-03-lsq-v2-C-amo-ordering.md`

**Session type:** docs-only (Phase 1). No model code, no test run, no `sa-*` copy. Nothing committed.

---

## 0. Method and scope

The architect posed three questions about the 15-file `LSQv2_*` spec set:

1. Which **v1-inherited functional parts** are unsuitable for the v2 architecture?
2. Is **true gather/scatter** (multi-flow-per-uop) actually supported — especially the store
   flow reservation (flow count unknown at insertion?), and out-of-order STA/STD?
3. Is the **v1 AMO/ordering architecture** still feasible in v2?

Each question went to one analyzer. All three found the architecture intact and the gaps
concentrated in **wiring, not model**. Aggregate: **A: 7 ADAPT + 1 DROP + 10 gaps + 6 decisions;
B: 13 mechanisms + 12 gaps + 6 decisions (2 hard); C: 12 gaps + 8 decisions.** Counts overlap on
shared surfaces (§1).

**A cross-cutting process finding (main-agent action, not a design item).** B verified that
**twelve edits** ruled in response §8.1/§8.2/§8.4 are **unapplied** in the spec files, and A
verified that **Q-6's rob-keyed VSQ retire re-wording is unapplied**. The response doc's own §8.8
"Application record" lists 6 files and does **not** include PSQ, StoreUnit §3.5, or VectorLSQ
§1.1/§1.2/§3.1/§3.3/§5. So the response's "applied" record is **incomplete**. Before any Gate-2
work, re-verify every §8 ruling against the files (§6 Gate 0).

---

## 1. Cross-fix conflicts (READ FIRST)

Eight surfaces are touched by more than one analyzer. Nine of the twelve "problem groups" below
are independent; the remaining conflicts are resolved here so implementers never edit the same
region twice.

| # | Surface | A | B | C | Resolution |
|---|---|---|---|---|---|
| **X-1** | `write_addr` payload (PSQ §1.1/§3.1; StoreUnit §1.2) | item 12: add `fence_store` bit | B-8: add `vec_active` field | — | **One combined edit.** Two independent additions to the same struct. Author: the B pass (it owns the vector payload), with A's `fence_store` bit folded in. |
| **X-2** | PSQ slot lifecycle (§2 `ctrl`, §3.4 commit scan, §3.5 drain gate, §3.6 barrier, §3.7 re-base) | item 12 (no-op-pop list), item 17 (`C_SMF` on the AMO pair) | H1 + B-8 (`vec_inactive` born-resolved, two-level drain gate) | C-3 (double-write assert), C-4 (per-cycle commit traversal) | **Serialize in this order:** (1) H1 + B-8 establish the slot lifecycle (`pop_eligible` vs `issue_vs_noop`, born-resolved `vec_inactive`); (2) C-4's per-cycle traversal + C-3's `write_data` discipline land on top (they assume the lifecycle); (3) A's classification rows last (they name the no-op classes the first step defined). **One author per step, sequential.** |
| **X-3** | StoreUnit §3.x (the heaviest overlap) | item 12 (§3.1 #4, §3.2 #1a), item 17 (§3.2 #1c) | B-7 (§3.2 #3, §3.3 #4), B-8 (§3.1), B-9 (§3.5 #2) | C-2 (§3.3 #3), C-3 (§3.3 #3), C-6 (§3.4 #2), C-7 (§3.4 #2) | **Single author pass, C first.** C's edits delete the §3.3 #3 bypass row and rewrite §3.4 #2 (`sc_eval` armed-intent, 3-term verdict) — structural. A item 12 and B-8 then add fields to the *restructured* §3.x. Order: **C → B → A.** |
| **X-4** | RAW (§1.1, §3.1, §3.2, §3.3) | item 4 (`sq_snap` edge), item 17 (§3.3 P0 self-skip), item 20 (§3.2 #1 stale release) | B-11 (§3.1 sizing) | — | **A owns the semantics columns; B owns sizing; RAR/RAW sizing paired with Block §2.6.** Low risk — different paragraphs. |
| **X-5** | Block §0 (invariants), §2.6 (constraints), §3.5 (payloads) | item 4 (INV-RECOVER addendum), Gap 1 DROP | B-1, B-2, B-13 (new invariants + formula), B-3/D-1 (liveness) | — | **Block §0 invariant block authored once** (B-1's per-uop key + B-13's range-widening + A's INV-RECOVER addendum are three additions to one section). §2.6 sizing pairs with A item 6's admission subtraction (same sentence: what the count means). |
| **X-6** | VSQ §3.2 + Parent admission/status | item 2 (`retire_pos` spaces), item 6 (within-bundle subtraction), SG-5 (`non_spec_release` precondition) | B-3/D-1 (liveness, needs a `retire`-walk statement), B-10 (uop-table bound + `mb_free_count`) | C-5 (`sq_drain_ptr`/`rob_head`/`tlb_walk_done`/`st_data_ready_vec` producers), C-12 (aq placeholder association) | **D-1 must be ruled first** (B-3, B-1, A item 2 all depend on the uop→ROB mapping). Then **one parent §1.4 status table** is authored carrying A item 6's free count, C-5's four orphans, B-10's `mb_free_count` — a single "who publishes what" table, not four edits. |
| **X-7** | The three frontier rules (F-58 min-rule; A SG-1 stale store address; C `sq_drain_ptr` monotonicity) | SG-1 (stale store address readiness) | — | C G-1/G-8 (`sq_drain_ptr` correctness-bearing), C-4 | **State all three together in Block §0 / PSQ §3.6–§3.8.** They are distinct frontiers (`st_addr_ready_ptr` vs `st_data_ready_ptr` vs `deq_ptr`) with three different rules, and a reader currently cannot tell them apart. One subsection, three named rules. |
| **X-8** | AMO pair handling | item 17 (self-skip `d_sq==0`; HD-2 recommends explicit `is_amo_half` + paired `rob_idx`) | — | C-1 (pair transport), C-2 (RMW hook via Q-5′ pending table), C G-1 (AMO-DRAIN) | **A's §2.5 deferred this to C, and C delivered.** Reconciliation: under **AMO-DRAIN (C G-1)**, the AMO never RAW-registers and its forward window is provably empty, so **A's HD-2 self-skip is subsumed for the forwarding half** and A's RAW-side `d_sq==0` exclusion becomes belt-and-braces (keep it as an assert). The pair transport A's HD-2 wanted is exactly C's C-2 `amo_old_value` path (Q-5′ pending table). **One mechanism, not two.** |

**Cross-cutting finding worth the architect's attention (X-9).** A's item 20 (TLBI epoch rework), B's
B-6 (execute-side operand set), and C's C-10 (atomic translate command class) are three
**independent changes to the same `translate_req` / stage-latch region** (Block §3.1, LoadUnit §1.1/§2/§3.10,
StoreUnit §2/§3.8, DTLBProbeCL addendum). They do not conflict semantically, but they all touch the
stage latches and the DTLB request surface. Recommend one "translate path" author pass covering
A-item-20 + B-6 + C-10 together, after the DTLBProbeCL E2 addendum (M13) is written.

---

## 2. Problem A — v1-inherited parts adjudication

**Report:** `analysis_2026-10-03-lsq-v2-A-v1-inherited-adjudication.md`.
**Verdict:** 27 items → KEEP 20 / ADAPT 7 / REPLACE 0 / DROP 0; 2 gaps → Gap 1 DROP, Gap 2 ADAPT.

### 2.1 The 7 ADAPTs (mechanisms)

| ID | Mechanism to change | Root cause | Owner |
|---|---|---|---|
| **A-2** | `retire_pos`: one number, two queues, two spaces | VLQ is per-flow, VSQ per-uop; the space is undefined (F-16) and Q-6's rob-key re-wording never landed; VLQ §3.5's assert is a hard raise on a normal path | Parent (the only component holding the pair map) translates per receiver; comparison becomes advisory |
| **A-4** | `sq_snap` producer split | `phys_enq_ptr` is the allocation *tail*; v1's snapshot was the *next-store index* — with `reqNum > 1` an off-by-`reqNum` snapshot silently drops one RAW registration ⇒ **missed RAW**; forwarding and RAW use different right edges with no shared statement | VSQ `enq_alloc` returns it read-back; add the coexistence invariant to INV-RECOVER |
| **A-6** | Insert admission vs the backward-bus count | v1 was 1:1 instruction:entry; v2 is request-size dependent (`Σ num_ls_elem` / `Σ req_num`) while the broadcast is one count/tid/cycle → a legal bundle passes the broadcast and over-allocates; the hard raise is a *legal path* in v2 and impossible in RTL | Parent publishes the count + a within-bundle running subtraction; child keeps its all-or-nothing check as a tripwire |
| **A-12** | Dual-class CBO / fence placeholder | One `cbo_type` + `barrier` cannot express v1's `is_fence_store = (cbo_type==ZERO)`; the port split makes the two indistinguishable → a real CMO silently skipped, or a placeholder issued to the responder | StoreUnit resolves at STA s1 into one `fence_store` bit in `write_addr`; PSQ no-op-pops it |
| **A-17** | "SC violation scan kept" is false | v2 has **no** SC-side scan; the repair is RAW registration + nuke (strictly stronger). The sentence hides an ownership gap for the AMO LQ half | Restate normatively; make the paired-slot self-skip explicit and insert-order independent (**see C, X-8**) |
| **A-20** | Eager TLBI re-translation | "Unchanged from v1, re-homed" is false — there is no entry array to mark/scan each cycle; six verified risks: parked passes cannot re-translate, response routing has no epoch, stale-clear re-timed, **stale store addresses have no `stale` notion at all** (absent from PSQ and VSQ) | Stale set = in-flight *passes* via a per-pass `xlate_epoch` vs a per-`tid` `tlbi_epoch`; PSQ freeze-or-defer (**HD-4**) |
| **A-21** | One sticky violation register vs two carriers | v2's RAW can produce two carriers the v1 single-scan world could not: a **held RAR loser** + a newly detected violation. A literal one-register drop **loses a RAR `flushAfter`** — the only protection against the older-load-reads-new-data hazard | Detection-side drop vs output-side hold, one class-pending bit (**HD-1**) |

### 2.2 Gap verdicts

- **Gap 1 (`predicated` fast path): DROP.** Unreachable given the position-only frozen port
  (`predicated` is indistinguishable from `predicated=True`); the real predicated-false case
  still works via x0-read + LRQ. Record `predicated` as vestigial in Block §3.1/§8.
- **Gap 2 (execute-time `squashed`): ADAPT.** The redirect kill filter covers 100% of *reachable*
  cases (a `squashed=True` call implies the issuing IQ entry survived the squash that set the
  flag — impossible for a redirect-committed flush). Only the disposition + a sweep of the
  v1-carrying paragraphs are missing.

### 2.3 Spec gaps (A)

SG-1 stale store addresses (PSQ/VSQ have no `stale` notion) · SG-2 parked pass under TLBI ·
SG-3 DTLB response routing under re-translation (no epoch in ADR 0022's tag) · SG-4 AMO LQ-half
completion *(→ C)* · SG-5 `non_spec_release` precondition unowned · SG-6 early-complete × park ×
probe-skip dedupe · SG-7 ADR 0041 barrier-marking table inherited by citation only · SG-8 VLEN vs
`numLsElem == flowNum` as a capacity identity · SG-9 probe-skip predicate vs XS `mmio` (test-visible) ·
SG-10 load/store memoryType paths independent (no action).

---

## 3. Problem B — multi-flow gather/scatter (gather loads / scatter stores)

**Report:** `analysis_2026-10-03-lsq-v2-B-multiflow-gather-scatter.md`.
**Verdict:** architecture **sound**, not yet a spec. 4 SOUND / 3 SOUND-BUT-UNSPECIFIED / 2 BROKEN;
13 mechanisms; 6 decisions (2 hard).

### 3.1 The architect's core question — answered

> **"The flows number may be unknown at insertion time."** — **False in the committed design.**
> Every `flowNum` row is a **static** function of (vecMode, EEW, VLEN, nf); `vl`, `vstart`, the
> mask value, index values, `stride`, and runtime alignment **never** enter the reservation
> arithmetic. This is *why* Q-2 ruled all flows occupy slots (the mask is unreadable at dispatch).
> XS's own `GenRealFlowNum` (`VecCommon.scala:88-122`) is likewise static.

**But** the store path's out-of-order halves do have real holes (below), and one is a deadlock.

### 3.1a Re-verification (2026-10-04) — the static-count claim STANDS, adversarial check

The architect challenged the "static count" claim (each gathered element has a different address, so
"surely the flow count varies"). A dedicated adversarial verifier attempted to falsify it across
every legal RVV mode. **Verdict: the claim STANDS** — no legal `(mode, VLEN, EEW, SEW, NF, LMUL)`
combination makes the *reserved* count data-dependent. Counterexamples tried and why each fails:
fault-only-first (`.ff` changes the *completion* condition, not the count — reservation precedes
issue), masked/`vstart`/tail (participation only, VectorLSQ §2 explicitly mask-independent),
indexed `EMUL` (count follows **data** width; index width affects only the uop count),
fractional/oversized LMUL (absorbed by the decode split), `vsetvl` (requires a pipeline flush —
a `vtype`-flush invariant the spec already relies on, Block §3.5(a) #4), and misalignment (changes
**occupancy** — RAR/RAW fragment entries, B-11 — never the reservation).

**The precise boundary (state it this way in the spec):**
> **Static** (reserved at dispatch): `numLsElem = flowNum(vecMode, VLEN, EEW, nf)` — the number of
> VLQ entries / PSQ physical slots reserved as one atomic range. **Runtime** (per-flow, at execute):
> `vl`, `vstart`, mask bits, stride/index operands, base, alignment — which select **which**
> already-reserved flows issue, how each is addressed, and how many *occupancy* side-records
> (RAR/RAW fragments, replay entries) they generate.

**Three spec-text defects the verifier found (add to Gate 3):**
- **B-14 (dangling contradiction):** `Block §3.5(a) #1` ends "… capped by `vl`-derived participation"
  — this literally reads as `numLsElem` being `vl`-capped, the opposite of VectorLSQ §2. **Strike it.**
- **B-15 (over-declared TB input):** `TestbenchInjection §3` says the stub computes `numLsElem` from
  `(VLEN, EEW, vecMode, vl, nf)` — `vl` is a coverage knob, not a formula term. **Drop `vl`.**
- **B-16 (latent naming risk):** the `UNIT_STRIDE_WHOLE` row key says "the **aligned** whole-chunk
  uop", and nothing states the mode is chosen at *decode* from the instruction form. If mode
  selection ever became alignment-dependent, `VLENB/8` vs `VLEN/EEW` differ for loads ⇒ the count
  becomes runtime-dependent. **One sentence: "`vecMode` is fixed by the instruction form at decode;
  alignment never selects the mode."** (Moot for stores — §4 #5 forbids whole-chunk stores.)

### 3.1b The real gather/scatter blocker (revised framing)

**Correction to the Phase-1 tone.** The scheme is *functionally specified* but **not wireable**, and
XS has nothing implemented to inherit. Evidence: XS spec §4.3.5 (post-merge) — strided/indexed
"逐元素迭代 **未完成，且不设陷阱**", a single 16 B access at `rs1` with silent wrong results;
`Rename.scala:367` sets `numLsElem := 1.U` unconditionally; `GenRealFlowNum` has **zero call
sites**; `NewLoadUnit.scala:182` computes `vaddr = rs1 + SignExt(imm)` with no stride/index term;
LDU s3 `DontCare // TODO` on the iteration fields. So v2 goes **further than XS**, not inheriting.

**Therefore B-6 is not "one of several gaps" — it is THE gather/scatter blocker.** The addressing
table (VectorLSQ §3.4) needs per-flow `base + e·stride` and `base + index_operand[e]`, but the
execute ports carry **none of it**:`execute_vec_load(tid, rob_idx, old_vd)` / `execute_vec_store(tid,
rob_idx)`. `stride` and `index_operand` have no transport at all, and `base` exists only on
`accept_vec_uop` at **dispatch** (an unsound dispatch-time register read; the scalar path deliberately
takes its address from `AddressCalcFU` at *execute*, pyisa ADR 0002). Until B-6 lands, no gather can
be addressed. **B-6 is therefore Gate-1 (already listed above), restated as the primary vector
deliverable** — not a Gate-2 refinement.

### 3.2 The three deadlocks + one unsound key

| ID | Hole | Class |
|---|---|---|
| **B-4** | The mask never reaches the **MergeBuffer**: `alloc_slot` fires at *dispatch* with only `vma`/`vta` *policy* bits; the mask value has no field and per Q-2 is unreadable at dispatch; masked-off elements **never arrive** ⇒ a uop with a masked element in `[vstart, vl)` **never completes** ⇒ VLQ fills ⇒ Nack ⇒ hang | **DEADLOCK** |
| **B-3** | A maximal vector **store instruction** needs ≤512 PSQ slots vs 64, and slots free only post-commit ⇒ deadlock **iff** the instruction's uops share a `rob_idx` | **DEADLOCK (conditional on D-1)** |
| **B-13** | A nuke/redirect boundary landing **inside** a vector range ⇒ the MergeBuffer waits for flows that will never re-issue ⇒ permanent hang (not just an assert risk) | **HANG** |
| **B-1** | `uop_id := rob_idx` asserted "unique per in-flight uop by ROB construction" — **false for vector** (XS §4.3.1: all uops share one `robIdx`) ⇒ two store uops of one instruction collide in `vstd[rob_idx]` (shared `delivered` bitmap = corruption) | **UNSOUND KEY** |

### 3.3 The remaining mechanisms

B-2 (`SEGMENT` flowNum `(nf+1)·(VLEN/EEW)` is still live and illegal — H2 accepted, **unapplied**) ·
B-5 (`dest_vec_reg` has no producer; `reg_offset` is wrong field — retired by construction) ·
B-6 (no vector execute call carries base/stride/index/mask; the store bundle's `vaddr` has no
producer at all) · B-7 (STA TLB-miss Nack re-issue has no producer once the record is freed) ·
B-8 (marker-bundle rule unapplied; three contradicting sites; the bundle lacks `vec_active`) ·
B-9 (`VStoreDataPorts` pacing + the `vstd` bound absent from Block §2) · B-10 (`uops[]` unbounded;
`flow_map` re-derivability true but unwritten; STD-side `phys_start` origin unnamed) ·
B-11 (`RAWSize=56` breaks at VLEN≥512 aligned / ≥256 misaligned; RAR at 512) ·
B-12 (§8.4's capacity formula is **instruction**-level, so F-10's per-uop table would be 8× wrong).

### 3.4 Capacity (B)

Per-uop flows ≤ `MaxFlowNum` for element modes; the violations are in the **violator queues**:

| structure | need (worst per uop) | 128 | 256 | 512 |
|---|---|---|---|---|
| PSQ physical | `VLEN/8` | 16≤64 ✓ | 32≤64 ✓ | **64=64 ✓ (zero headroom)** |
| RAR misaligned (2/frag) | `2·VLEN/8` | 32≤96 ✓ | 64≤96 ✓ | **128>96 ✗** |
| RAW aligned | `VLEN/8` | 16≤56 ✓ | 32≤56 ✓ | **64>56 ✗** |
| RAW misaligned | `2·VLEN/8` | 32≤56 ✓ | **64>56 ✗** | **128>56 ✗** |

Instruction-level (liveness, D-1-dependent): at the **parity** config (VLEN=128, EEW=8, `uopNum=8`)
the total is already 128 flows vs 64 PSQ slots.

---

## 4. Problem C — AMO / LR-SC / aq-rl-FENCE ordering feasibility

**Report:** `analysis_2026-10-03-lsq-v2-C-amo-ordering.md`.
**Verdict:** **feasible with named amendments**; no structural redesign; 12 new gaps; 8 decisions.

### 4.1 Premise correction (important)

> **v1's AMO is NOT `non_spec`.** `lsq_parent_cl.py:893`: `"non_spec": is_sc or is_fence_store`.
> v1's AMO LQ half is an **ordinary speculative OoO load**; its SQ half is an ordinary commit-gated
> store whose data is overwritten with `f(new)` when the LQ half's D-Cache response arrives
> (`lq_core_cl.py:1590-1591` → `sq_store_cl.py:1395-1426` → gate `:2590-2594`). Atomicity comes from
> (i) write-after-commit and (ii) the **forwarding CAM + violation-scan repair**, not from a
> drain-then-execute gate.

Consequence: the portable v1 contract is **forwarding + repair**; what v2 must re-home is the LQ half.

### 4.2 Largest single risk

**C-4** — the AMO's SQ half can **retire but never become `committed`** (the commit scan is
range-based and `set_can_wb_range` fires only on frontier advance, while the AMO's slot reaches
`allValid` only after the AtomicsUnit round-trip, which is *after* retirement). The slot then sits
at the PSQ head in `addrValid ∧ dataValid ∧ ¬committed` ⇒ **in-order drain HOL-blocks the whole
thread**. PSQ §3.4's own "re-examined every cycle" sentence contradicts the mechanism it names.

### 4.3 The 12 gaps (C)

C-1 AMO self-skip / pair transport missing (fatal both ways: self-deadlock `C_FF`, or forwarding the
*new* value as *old*) · C-2 RMW hook unowned (`set_amo_data` has no v2 home) · C-3 AMO STD accept
conflicts with PSQ's double-write hard assert · **C-4 (the hang above)** · C-5 `sq_drain_ptr`
producer missing (F-7 reconfirmed, **upgrades to Gate 1**) · C-6 **SC verdict wrong**: v2 says
"`reservation_valid` only" but v1 code checks three terms (`reservation_valid ∧ same-line ∧
LR-older-than-SC`, `sq_store_cl.py:2650-2655`) · C-7 `sc_eval` is an ungated single-shot (a lost
release permanently wedges the drain gate) · C-8 NC/MMIO atomics → access fault unspecified ·
C-9 misaligned atomics (v1 latent, **v2 actively wrong** — it splits them) · C-10 atomic translate
command class missing (`translate_req` has only `is_load`; XS uses `atom_write`) · C-11 reservation
squash-clear has no caller (F-12's StoreUnit half) · C-12 aq placeholder association unstated.

### 4.4 The recommended AMO mechanism (C G-1)

> **AMO-DRAIN:** an `is_amo_half` access must not issue its D-Cache PA read until every older store
> of its thread has left the PSQ. **Reuse the existing `C_ST` cause** (mark the AMO's load uop with
> `aq_class` at dispatch, derivable from the frozen `is_atomic`), the existing `sq_drain_ptr`, and
> the existing LRQ `C_ST` wake. **No new port, no new cause, no self-skip field**: when the gate
> passes, the forward window `[deq_ptr, min(sq_snap, phys_enq_ptr))` is **empty by construction**,
> so the AMO reads the D-Cache (which provably holds every older store's bytes) and the RMW hook
> fires **exactly once** (no post-gate replay cause can fire). Costs one drain wait per AMO — the
> same cost XS pays (Sbuffer drained before an atomic, XS §12/§14.2).

---

## 5. Consolidated grill list (decisions required)

Ordered by gate. Each has the analyzer's recommendation. **This is the grill agenda.**

### Gate 1 — contract-stability decisions (block Batch-1 tests)

| # | Decision | Options | Rec. | Source |
|---|---|---|---|---|
| **D-1 (HARD)** | **ROB identity of a v2 vector uop** — gates B-1, B-3, A-2 | A: one ROB entry per uop; B: one per instruction (XS) | **A** — the blocker is liveness, not area (under B a large vector store cannot dispatch all uops nor retire, a spin D1-R2 removed the escape from) | B |
| **G-1** | AMO read ordering: gate or repair? | (i) AMO-DRAIN; (ii) speculative + recompute path; (iii) LSQ "wait PSQ empty" | **(i)** — uses only existing mechanisms; empty window; single RMW | C |
| **G-2** | AMO drain-gate scope | (a) AMO only; (b) AMO+LR+SC; (c) all `¬isCacheable` | **(b)** — XS-faithful; reject (c) (NC ordering is a fault question, not a drain question) | C |
| **G-3** | AtomicsUnit boundary | (a) LSQ-internal; (b) separate sub-block; (c) TB responder | **(a)** — rd-before-retire forces the read pre-commit regardless; (c) changes two frozen signatures | C |
| **G-4** | Commit-scan re-examine | (a) traverse `[deq_ptr, retired_ptr)` every cycle; (b) extend ROB completion to include the AtomicsUnit write | **(a)** — local, closes the generic class | C |
| **HD-1** | Item 21 violation register | (a) literal one-register (loses the RAR loser); (b) detection-side drop + output-side hold + class-pending bit; (c) two registers | **(b)** | A |
| **HD-2** | Item 17 AMO self-skip | (a) keep `d_sq==0` (insert-order dependent); (b) explicit `is_amo_half` + paired-`rob_idx`; (c) exclude AMO from RAW | **(b)** — *but see X-8: under AMO-DRAIN this shrinks to an assert* | A |
| **HD-3** | Item 12 dual-class CBO/fence | (a) StoreUnit resolves at STA s1 → one `fence_store` bit; (b) fold into `cbo_type`; (c) drop the dual-class instruction | **(a)**, contingent on SG-7 | A |
| **HD-4** | Item 20 stale store address | (a) freeze-on-stale (`ctrl.translate_stale` gates the frontier walk); (b) defer-the-write (stale pass discards effects, re-translates) | **(b)** if the epoch form lands, else (a) | A |
| **Q-5/E4a** | **B-6 vector execute operand set — THE gather/scatter blocker** | extend `execute_vec_load`/`execute_vec_store` with `base_vaddr`/`stride`/`idx_operand[≤VLEN]`/`vma_mask[VLEN]`, read by ReadOperand (Phase A) | **Yes** — without it no gather can be addressed; ≤VLEN bits = one slice, one cycle; sequential with A-item-20 + C-10 on the translate path (X-9) | B |
| **F-7/C-5** | Publish `sq_drain_ptr` (+ `rob_head`, `tlb_walk_done`, `st_data_ready_vec`) | (i) promote to Gate 1; (ii) leave editorial | **(i)** — under AMO-DRAIN it is correctness-bearing | C |
| **B-4** | MergeBuffer execute-context | extend `old_vd_write` → `vec_exec_context(tid, mb_index, vma_mask, old_vd)` fired with `execute_vec_load` | **Yes** — one call, no new port; closes the deadlock | B |

### Gate 2 — vector batch

| # | Decision | Rec. | Source |
|---|---|---|---|
| **D-6 (HARD)** | VLEN road map vs V13 verbatim XS sizes | **(c)** VLEN-tiered config table (parity stays XS-sized, derived sizes above) | B |
| **D-2** | Store-side flow identity at STD time | **(a)** `virtual_pos` + combinational VSQ `phys_start_of(vpos)` | B |
| **D-3** | Alternative to per-flow worst-case reservation? | **Keep V5/R5**; alternatives rejected (Q-2 bars reading the mask; I1 bars partial release) | B |
| **D-4** | Mask transport to the VStd loop | **(a)** transport `vma_mask[VLEN]` on `execute_store_data` | B |
| **D-5** | VectorLSQ uop-record lifetime | **(b)** hold until loop-end ∧ all STA acks ∧ STD arrival; bounded table | B |
| **B-2** | `SEGMENT` flowNum static fix (`VLEN/EEW` + `field_idx`) | **Yes** (H2 accepted, unapplied) | B |
| **B-11** | RAR/RAW sizing constraints | `RAWSize ≥ MaxFlowNum`; `RARSize ≥ 2·MaxFlowNum` | B |

### Gate 3 — correctness-of-reasoning edits

| # | Decision | Rec. | Source |
|---|---|---|---|
| **C-6** | SC verdict three terms (`valid ∧ same-line ∧ LR-older`) | **Yes** — v1 code + spec both have it; the parity suite is its gate | C |
| **C-7** | `sc_eval` armed-intent (polled under `sc_rec.valid ∧ addrValid`) | **Yes** — a lost release wedges the drain gate | C |
| **C-8** | NC/MMIO atomics → access fault | **Yes** — XS `AtomicsUnit.scala:304-321` | C |
| **C-9** | Misaligned atomics → `addr_misaligned` (no split) | **Yes** — v2 is actively wrong today | C |
| **C-10** | Atomic translate command class (`atom_write`) | **Yes** — DTLBProbeCL addendum + LoadUnit `translate_req` | C |
| **C-11** | Squash fan-out rows for LoadUnit/StoreUnit + `rsv` clear | **Yes** (F-12's other half) | C |
| **C-12** | aq placeholder association (shares the aq load's `rob_idx`) | **Yes** — one sentence | C |
| **A-2/A-4/A-17/A-20** | The four semantic restatements | **Yes** (A-20 is the largest; HD-4/HD-5 sub-rules) | A |
| **G-5** | XS blanket NoSpec+BlockBack? | **Reject** — keep v1's per-instruction marks (record as rejected alternative) | C |
| **G-6** | aq-disable timing | **Keep** v2's ROB-head timing; **record the delta** | C |
| **G-8** | INV-RECOVER sufficient for `sq_snap` at atomics? | **Yes + one sentence** (the drain frontier never moves backward) | C |
| **A-21/HD-1** | Violation register shape | as Gate-1 HD-1 | A |
| **B-14** | Strike "capped by `vl`-derived participation" from Block §3.5(a) #1 (it reads as `numLsElem` being `vl`-capped) | **Yes** — dangling contradiction | Verification |
| **B-15** | TestbenchInjection §3: `numLsElem` computed from `(VLEN, EEW, vecMode, nf)`, not `…, vl, …` | **Yes** — `vl` is a coverage knob | Verification |
| **B-16** | State "`vecMode` is fixed by the instruction form at decode; alignment never selects the mode" | **Yes** — else the count becomes runtime-dependent if mode selection changes | Verification |

### Gate 4 — parameters and config discipline

**A-6** (admission subtraction) · **A-12/HD-3** (`fence_store` bit) · **B-9** (`VStdEntries` +
`VStoreDataPorts`) · **B-10** (bounded uop table) · **B-11** (sizing) · **B-12** (granularity label) ·
**A-SG-8** · one new Block §2.7 parameters table (F-11's pending item) · re-run the I2 grep audit
**from inside WSL** (the review's tooling caveat).

### Gate 5/6 — completeness, editorial, bookkeeping

A-SG-1…SG-10 remainder; F-12/F-17/F-18/F-20/F-22/F-23…F-56 (already adjudicated); F-43 (spec-set →
S4), F-56 (create the `LSQv2_*` test dirs, decide Q7), F-55 (CRLF rule); **the unapplied-ruling
sweep (§6 Gate 0)**.

---

## 6. Gate plan (implementation order)

**Gate 0 (new, do first) — unapplied-ruling sweep.** Re-verify every §8.1/§8.2/§8.4 ruling against
the files; apply the twelve missing edits + Q-6's rob-keyed VSQ re-wording. This is a correctness
prerequisite: B's analysis shows the unapplied state is **not inert** (it leaves three deadlocks).

**Gate 1 — contract stability** (blocks Batch-1 tests): the Gate-1 decision rows above. Per §1's
serialization: PSQ lifecycle (H1+B-8) → AMO lifecycle (C-3/C-4) → A's classification; and the
StoreUnit single-pass order **C → B → A**.

**Gate 2 — vector batch**: Gate-2 rows.

**Gate 3 — correctness of reasoning**: Gate-3 rows (cheap, high value).

**Gate 4 — parameters/config**: Gate-4 rows.

**Gate 5/6 — completeness/editorial/bookkeeping.**

**Merge-order assignments (from §1):** X-2 (three steps, sequential) · X-3 (StoreUnit: C→B→A) ·
X-5 (Block §0 one author) · X-6 (D-1 first, then one parent §1.4 table) · X-9 (one translate-path pass
after the DTLBProbeCL E2 addendum).

---

## 7. Validation implications (aggregate)

**Regression floor (unchanged):** the Block §7 parity suite in both §2.2 and §2.4 configs; the
`rv64ua-p/v/vv-lrsc` violation counts (**C-6's acceptance gate**); the Q-8 ±10% report-only cycle
window (re-baselined after Batch-1; **no absolute cycle claim** in this plan-set).

**New/changed test obligations** are enumerated per report: A (§5): `test_tlbi_park_reissue.py`,
`test_stale_store_frontier.py`, `test_amo_pair_order.py`, `test_admission_bundle_size.py`,
`test_dual_class_cbo.py`, `test_violation_second_carrier.py`, `test_squashed_arg_ignored.py`.
B (§6): `test_mask_participation.py`, `test_exec_operands.py`, `test_vstd_key.py`,
`test_sta_nack_reissue.py`, `test_max_range_release.py`, `test_capacity_maxflow.py` (×2),
`test_capacity_table.py`. C (§5): AMO-drain-gate test, AMO-after-undrained-store test, the C-4 hang
test, plus edits to `test_sc.py`, `test_commit_scan.py`, `test_drain.py`, `test_cause_wake_matrix.py`,
`test_squash_fanout.py`, `test_status_aggregation.py`, `test_decision_table.py`, and a **rewrite** of
`test_amo.py` (G-3 deletes the bypass row it pins).

---

## 8. Revision history

| Date | Rev | Change |
|---|---|---|
| 2026-10-03 | S1 | Phase-1 synthesis of Analyzer A/B/C reports; cross-fix conflict section (§1); consolidated grill list (§5); gate plan (§6). **Awaiting grill.** |
| 2026-10-04 | S2 | Merged `origin/pycpu` `63cb97e9e7` (XS spec §4.3 rewrite + 4 model files). **§3.1a added:** adversarial re-verification of the static-flow-count claim → **STANDS** (no legal RVV mode has a runtime count); boundary stated; three new spec-text defects B-14/B-15/B-16 (Gate 3). **§3.1b added:** corrected framing — gather/scatter is functionally specified but not wireable; XS has nothing implemented (spec §4.3.5, `Rename.scala:367`, zero `GenRealFlowNum` call sites); **B-6 promoted to the primary Gate-1 vector deliverable.** |
| 2026-10-04 | S3 | **THE ARCHITECT GRILLED A NEW GATHER/SCATTER ARCHITECTURE (25 rulings) — ADR 0043 supersedes this plan-set's vector sections.** New concepts ruled: **cflows** (coalesced per-line, bank-shaped VLEN-sized entries, one beat, bank-conflict splits; symmetric load+store), **free-list PSQ** (dispatch reserves nsLsElem worst case, STA allocates psLsElem actual + releases delta), **ORB** (smart PSQ extension, full bidirectional swap incl. addr-ready evictions, visibility frontier as the sole correctness pillar, reader-guard), **VST NSQ** (vector-only), **VSQ-id age matrix** for forwarding, **uniform line+bitmap forwarding key + intra-uop match guard** (one rule replacing v1 AMO self-skip / HD-2 / C-1-forward), **D-1=B + R1 head-early per-uop drain / R2 drain-then-trap / R3 post-vstart cancel** (Spike-grounded), **load-side redesign: VLQ per-uop (mirrors VSQ), LRQ = per-cflow physical structure (scalar-uniform, generation-side backpressure, I12 superseded), VLD-NSQ withdrawn**, vector unaligned RAISES (F-61/F-62 superseded; ~~UnalignQueue scalar-only~~ **SUPERSEDED (ADR 0043 §15 R4):** the UnalignQueue is DELETED — a cross-line scalar store is two ordinary cflows), CSR-gated vector LFST entries, uop-granular squash + vstart 3-case semantics, STD uop-granular with per-cflow routing + ORB temp-store for early STD. **Gate 2 must be re-authored against ADR 0043** (the cflow model), not the per-flow PSQ text; B-6's operand-set fix is now part of the cflow STA contract. CONTEXT.md carries all 25 term records. |

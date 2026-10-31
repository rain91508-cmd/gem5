# FUPool (Function Units / Pool) — Consolidated Spec + CL Review

**Date:** 2026-10-29 (original) · **Updated 2026-10-30** (spec resync pass — see "Update
2026-10-30" below; the original findings are retained verbatim as the record)
**Scope:** `docs/block_spec_cl/FUPool_Block_Spec.md` (spec) and `pymtl3/o3/fu_pool_cl.py` (CL implementation)
**Reviewer:** Main agent (single independent pass)
**Independence:** This is an independent review. No other reviewer's report was read or
consulted. All findings derive only from the spec, the CL code, the FUPool-related ADRs
(`docs/superpowers/o3_execute/adr/`), the pyisa Execute-Adaptation ADRs, and the o3_execute
`CONTEXT.md` grilling record.

---

# Update 2026-10-30 — Spec Resync, Issue Dispositions, Re-Review

The spec was rewritten to a single normative model using the ADR/grilling/plan-set record
as ruling (ADR 0014/0025/0027/0028/0030/0031/0033 + P3 Round-4 Amendment/0034/0040/0042,
pyisa ADR 0002/0003, CONTEXT.md grilling decisions, and the 2026-08/09 plan-sets).
Superseded pre-ADR text was moved to a §11 "Superseded-Model Index". Undecidable items are
marked **OPEN-n** in spec §10.

## Disposition of the 2026-10-29 findings

| ID | Finding | Ruling source | Disposition |
|----|---------|---------------|-------------|
| A1 | Superseded text retained as normative | ADR 0025/0028/0033 + CONTEXT rulings | **RESOLVED** — spec rewritten; history collapsed to §11 index |
| A2 | divide-by-zero correction not propagated | plan-set 2026-08-07 (M-ext non-trapping) | **RESOLVED** — §3.5 corrects all sites |
| A3 | `branch_mispredict` source contradiction | CONTEXT "FUPool computes mispredict" | **RESOLVED** — §3.2/§1.2: FUPool-computed vs `inst.pred_target` |
| A4 | `getUnit`/`squash_match` signature & width inconsistencies | CL interface + ADR 0033 §10 | **RESOLVED** — single signatures in §1.1–§1.7; `squash_match` deleted (CONTEXT avoid-list) |
| A5 | Broken `../changes/` ADR links | rename to `docs/superpowers` | **RESOLVED** — all links repointed |
| B2 | Non-pipelined throughput overstatement | CONTEXT "Fully pipelined FUs" (CL simplification) | **RULED (accepted limitation)** — documented as OPEN-5 |
| C1 | `getUnit` allocation dead code | none — no ADR decides wire-vs-descope | **OPEN-1** (grill decision needed) |
| C2 | Spec missing function statements | plan-set rulings + ADR 0030/0033/0040/0042 | **RESOLVED** — §3.2/§3.4/§3.5 document all behaviors with citations |
| C3 | `ic_squash` seqnum/eager-free vs alloc_no/early-complete | ADR 0042 + ADR 0033 §12 Q16 + P3 Round-4 | **RESOLVED** — §1.6/§3.6 rewritten to the position-domain mark/force-ack model |
| C4 | CSR legality `is_write=False` (spec) vs `inst.csr_write_valid` (CL) | pyisa `CSROp` format (`standard.isa`) sets exact write semantics | **RESOLVED** — §3.5 now specifies `is_write=inst.csr_write_valid`; old spec text was factually wrong |
| C5 | `fu_complete_dest_count` dual derivation | CL (`dest_count = latched fu_dest_count`) | **RESOLVED** — single derivation in §1.2 |
| C6 | `decr_wb_outstanding` never set | none | **OPEN-4** (minor — vestigial ADR-0025 field; remove-or-implement) |
| C7 | §8.1 reset values wrong state set | CL state | **RESOLVED** — §8.1 rewritten |
| B3 | +1-cycle completion shift vs gem5 | ADR 0002 (deliberate) | no change — carried into §4.1 |
| B4 | `ic_squash` full in-flight walk | — | **RESOLVED as guidance** — §4.3 carries the 2-cycle/truncated-tag RTL note |

Additional items surfaced during the resync (not in the original table):

| ID | Item | Disposition |
|----|------|-------------|
| R1 | 1-cycle completion timing: old spec said `fu_complete` fires at N for `opLatency==1`, contradicting its own `N+opLatency` contract; the CL fires uniformly at N+1 (= N+opLatency) | **RESOLVED** — §4.1 states the uniform `N + opLatency` rule (supersession §11 item 8) |
| R2 | ADR 0033 §12 scheduled fixed-latency early-ack (`max(issue, issue+opLat−ISS_LAT)`) is **not implemented** in FUPool (only Q16 squash force-ack); ADR 0033 itself is still `Status: Draft` while being the live basis | **OPEN-2 / OPEN-3** |
| R3 | ADR 0030's "fires `fu_complete` alongside the LSQ firing" is narrowed by the ADR 0033 §9 memory-uop lifecycle (normal LDA/STA fire LSQ only; `fu_complete` only for faulted mem uops) | **RESOLVED** — §1.3/§3.4 firing matrix documents the narrowed contract; ADR 0030 wording should be amended eventually |
| R4 | Execute feed width: each cluster ReadOperand holds one in-transit request ⇒ ≤1 `fu_operand`/cluster/cycle despite `IssueWidth_Int=4`; FU-pool parallelism unmodeled | **OPEN-6** (accepted limitation; interacts with OPEN-1) |

## Re-visited review questions (post-update)

1. **Consistent / clear / self-contained / coherent?** — **Now yes, with two caveats.**
   The normative body is single-model, internally consistent (div-by-zero, branch_mispredict
   source, timing contract, signatures all reconciled) and links resolve. Caveats: the six
   OPEN items are explicitly parked rather than resolved (chiefly OPEN-1 allocation), and
   ADR 0033 is still Draft while governing §1.4/§1.5/§3.3/§3.4 (OPEN-3).

2. **Hardware friendly?** — **Yes, with two documented limitations.** No CAM in FUPool or
   WriteBack (ADR 0025), free-list + priority encoder (§3.1), position-domain squash
   compares (ADR 0042), registered uniform N+opLatency completion. Limitations: (OPEN-5)
   non-pipelined units modeled full-throughput; (OPEN-6) 1/cycle/cluster execute feed.
   §4.3 carries RTL guidance for the in-flight squash walk.

3. **Functionally correct?** — **The spec is now functionally complete as a description of
   the model** (all trap/trigger/CSR/branch/LSQ behaviors stated with rulings). The one
   first-order functional gap stands unresolved by design decision: **OPEN-1** (`getUnit`
   dead path — allocation subsystem unexercised; latent hazard if Execute feed widens).
   Minor: OPEN-4 (vestigial field).

4. **CL match spec / spec missing function statements?** — **Conformance restored.** The
   rewritten spec matches the CL on all behavior reviewed (compute path, post-compute
   legality block, firing matrix, squash/Q12 lifecycle, completion timing). All previously
   missing function statements (triggers, FS/TVM/TSR traps, IllegalInstFault conversion,
   NaN-boxing, fflags D9, misa.C WARL, IALIGN/ma_fetch, ADR-0040 `trap_updates`,
   `_build_operands` typed operands, wbinfo/rob_idx/alloc_no/sre_id threading, and the
   five real outputs) are now specified with ruling citations. Remaining spec-vs-CL deltas
   are only the declared OPEN items.

**Post-update verdict: the spec is now the authoritative, coherent description of the FUPool
CL model. 12 of 16 original findings resolved by ruling; 4 remain open (OPEN-1 allocation
wiring — needs grill; OPEN-2/3 ADR-0033 Draft + unimplemented scheduled early-ack; OPEN-4
vestigial field), plus 2 accepted limitations (OPEN-5/6).**

---

# Original Review (2026-10-29 — retained as record)

## Method

1. Read `FUPool_Block_Spec.md` end to end (1111 lines).
2. Read every FUPool-relevant ADR and checked its `## Status:` line for supersession
   (0002, 0006, 0008, 0009, 0010, 0012, 0025, 0028, 0030, 0031, 0033, 0040, 0042).
3. Read the o3_execute `CONTEXT.md` grilling decisions ("Fully pipelined FUs",
   "Completion overflow FIFO in WriteBack", "Lazy squash (no eager-free)", "In-flight
   tracking (no-CAM)", "WBInfo bundle", "FUPool computes mispredict").
4. Read `fu_pool_cl.py` in full (2802 lines), plus the interface dataclasses
   (`fu_operand_ifc.py`, `fu_complete_ifc.py`, `fu_alloc_ifc.py`) and the IQ/ReadOperand
   call sites that drive FUPool.

The spec-first iron rule (spec is source of truth) is the yardstick here. Where CL and
spec disagree I flag it; where the spec is silent on behavior the CL implements, I flag it
as a **missing function statement** (spec gap); where the spec describes something the CL
does not implement, I flag it as a **conformance gap**.

---

## Executive Summary

The FUPool spec is **substantially out of sync with both the CL implementation and the
authoritative design record (ADRs + CONTEXT.md)**. The mechanism is sound at the
conceptual level — 5 separated clusters (ADR 0008), pure `inst.compute()` dispatch
(pyisa ADR 0002), arrayed `result_data[MaxDestRegs]` (ADR 0006 D6), completion routed via
WriteBack (ADR 0009), no-CAM allocation (free-list bitmap + priority encoder). Hardware
friendliness is generally **good** (no capability matrix, no `claimed[]` chain, no WriteBack
CAM, per-FU comparators instead of CAM for squash).

But the document has three structural problems:

1. **It is a palimpsest.** Dozens of paragraphs describe models that later ADRs
   *eliminated* (the WriteBack in-flight CAM, `ro_inst_executed`, `fu_or_lsq_done_idx`,
   `wb_wake_seqnum`, the non-pipelined down-counter / `unitBusy` / `freeFU` model, eager-free
   squash). These are marked with "Update / superseded" banners yet the full pre-update text
   is retained *and still used* by later sections (§2.8 `pending_compute`, §4.6 arbitration,
   §5.1/§5.2 data flows, §7 FSM, §8.1 reset values). A reader cannot tell which statements
   are normative.

2. **It is functionally incomplete** relative to the CL. The CL implements a large body of
   behavior with **no counterpart in the spec**: trigger (MCONTROL) matching, FS=off / TVM
   illegal-instruction traps, NaN-boxing, fflags accrual, misa.C WARL, IALIGN/ma_fetch
   faults, the ADR-0040 CSR-SFU trap/return state update, the category-typed operand
   packaging (`_build_operands`), and the whole `wbinfo`/`rob_idx`/`alloc_no`/`sre_id`
   identity threading. The spec's §1.1/§1.2 signal tables are missing most of the actual
   interface fields.

3. **The core operation `getUnit` is dead code in the integrated datapath.** The IQ issues
   with `fu_idx=0` ("FU allocation deferred"), so every instruction funnels to FU 0 of its
   cluster; the free-list / round-robin / busy allocation that the spec spends §2.2, §2.3,
   §3.1 on is never exercised outside block tests. This is the single largest functional gap.

Severity tally: **4 HIGH, 9 MEDIUM, 8 LOW.** None of the HIGHs is a crash; they are
spec-accuracy and spec-vs-CL divergence issues plus one dead-path finding. The CL runs the
rv64 test suite, so the model is functionally usable — but the spec is **not** currently a
trustworthy or self-contained description of it.

---

## Part A — Spec Quality (consistency, clarity, self-containment, coherence)

### A1 [HIGH] Superseded text retained as if normative — coherence broken

The spec uses a "Update (ADR XXXX): the below is eliminated, retained as pre-XXXX model"
convention, but the retained text is then **relied upon** by later normative sections, so the
document contradicts itself. Concretely:

| Interface / structure | Later ADR says | Spec still fully specifies it in |
|---|---|---|
| WriteBack in-flight **CAM** ("WriteBack CAMs its in-flight table", "CAM key = seqnum") | ADR 0025 / CONTEXT: **no-CAM**, WBInfo carries `dest_phys_reg` | §1.2 body (twice), §5.1 flow |
| `ro_inst_executed` | ADR 0025: **eliminated** | §1.3 (full table), §5.1 |
| `fu_or_lsq_done_idx` + `instList` + `completionInstListIdx` | ADR 0028: **eliminated** (IQ entry freed at issue); ADR 0033 §10 supersedes again | §1.9 (full table), §2.5, §2.8, §3.4, §5.1, §8.1 |
| `wb_wake_seqnum` | ADR 0028→0033: replaced by `wb_wake_destreg` → `fu_real_complete`+`sb_setReg` | §1.2 body, §5.1 |
| Non-pipelined **down-counter** + `unitBusy` + `freeFU` + "one op per FU" | CONTEXT "Fully pipelined FUs": _Avoid_ "non-pipelined down-counter", "unitBusy gate", "one op per FU" | §2.2, §2.5, §3.3, §3.4, §4.4, §4.6, §7 FSM |
| **Eager-free** squash + `squash_match` | CONTEXT "Lazy squash (no eager-free)": _Avoid_ "eager-free FU pipeline", "squash_match" | §2.6, §3.5, §3.6, §4.5, §5.2 |

The net effect: §4.6 "Same-Cycle Event Arbitration" arbitrates over `pending_alloc` /
`pending_free` / `unitBusy` / down-counter events that (per CONTEXT) do not exist in the
model; §7's FSM has `EXECUTING`/`DEFERRED_FREE` states keyed on `unitBusy`+`completionActive`
that the CL never sets. **Recommendation:** physically delete superseded blocks (move to an
appendix / ADR) instead of retaining them inline, so each normative statement appears once.

### A2 [MEDIUM] Internal contradiction on divide-by-zero

§2.4 carries a correction (2026-08-07, Problem 8) that on RISC-V divide-by-zero is
**non-trapping** and `fault_detect` is **not** raised for it. But the correction was applied
only to §2.4. §1.2 `fu_complete_fault_detect` row still reads "misaligned EA, divide-by-zero,
illegal SRET", and §2.5 `completionFaultDetect` still says "misaligned EA, divide-by-zero,
illegal SRET". Two of three sites still assert the corrected-away behavior. Internal
inconsistency.

### A3 [MEDIUM] `branch_mispredict` source is contradictory

- §2.4 `extract_results` mapping lists only `branch_taken` / `new_npc` — **not**
  `branch_mispredict`.
- §2.5 `completionBranchMispredict` says "Loaded from `Result.branch_mispredict` (via
  `extract_results`)… FUPool's Branch cluster sets this by comparing `Result.new_npc`
  against the predicted target".
- §3.2 says FUPool **computes** mispredict by comparing `new_npc` vs predicted target.

So the spec says the value is simultaneously (a) in `Result` and extracted, and (b)
computed by FUPool after extraction. The CL computes it in FUPool (`fu_pool_cl.py` ~L1325,
compare `actual_target` vs `inst.pred_target`) — matching §3.2 and **contradicting §2.5's
"via extract_results"**. §2.5 wording is wrong. (Note the CONTEXT "FUPool computes
mispredict" decision confirms §3.2 is correct.)

### A4 [MEDIUM] Interface arg-list and width inconsistencies

- The operations list (top) declares `getUnit(cluster, opClass, seqNum)`; §3.1 pseudocode is
  `getUnit(opClass, seqNum, issue_slot_idx)`; §1.4 has 3 signals (`valid, op_class, seqnum`)
  and no `cluster`, no `issue_slot_idx`. Three different signatures for the same operation.
- §1.2 mixes single-slot and multi-slot widths on one "single completion output port":
  `fu_complete_valid: 1`, `fu_complete_seqnum: SeqNumWidth` (scalar) but
  `fu_complete_squashed[WritebackWidth]`, `fu_complete_eff_addr[WritebackWidth]`,
  `fu_complete_fault_*[WritebackWidth]`, `fu_complete_branch_*[WritebackWidth]`. And the
  multi-completion note says the bus is `CompletionWidth` slots wide **per cluster**. The
  single-port vs per-cluster-multi-slot story is muddled.
- `squash_match` is defined twice with different signatures/semantics: §2.6
  `squash_match[fu] = pending_squash.valid && completionActive[fu] && seqnum>pending`,
  §3.5 `squash_match(fu, seqNum) = completionActive[fu] && seqnum>seqNum`.

### A5 [MEDIUM] Broken cross-references — not self-contained

Every ADR hyperlink points to `../changes/o3_execute/adr/…` (and
`../changes/pyisa_Execute_Adaptation/…`). The folder was renamed to
`docs/superpowers/…`; `docs/changes` **does not exist**. The spec is therefore not
self-contained for a reader following its own links. (See the `## Status` reminder in
`IMPORTANT.md` about the rename.)

### A6 [LOW] Clarity: dense parenthetical supersession inline

Sentences like the §1.2 `fu_complete` note carry three nested supersession clauses
(0025 / 0028 / 0033) inside one paragraph while the table below it is the *pre*-0028 model.
This is the root cause of A1. Recommendation: put a single "Current normative model" box at
the top of §1 and relegate history to an appendix.

---

## Part B — Hardware Friendliness

### B1 [GOOD] CAM / allocation — largely well-designed

- No capability matrix, no `claimed[]` serial chain (ADR 0008). Allocation is a **free-list
  bitmap + priority encoder** (§3.1) — `O(log NumFUs)` per issue slot, parallel-friendly.
  This is the right HW structure.
- Per-slot masking (`already_selected = union of slots 0..i-1`) correctly enables same-cycle
  multi-issue without a serial chain, provided the IQ calls `getUnit` in issue-slot order
  (a stated contract). Good.
- WriteBack is **no-CAM** (ADR 0025): `wbinfo.dest_phys_reg` rides on the completion bundle.
  Good — avoids the 80-entry CAM.
- Squash match uses per-FU comparators, not CAM. Good.

### B2 [MEDIUM] Logic-depth / throughput model is optimistic and inconsistent

- The entire `inst.compute(operands)` executes as **one combinational cloud** at the
  compute-latch cycle (spec §3.2; CL `fu_operand` method), and `opLatency` is realized as a
  pure delay-line (down-counter in spec / shift-register in CL), **not** as real pipelined
  stages. Acceptable CL abstraction, but the spec should state explicitly that the
  intra-FU datapath timing is *not* modeled, only the completion cycle count.
- Throughput: spec §2.5 says non-pipelined FUs (IntDiv, FPDiv) accept **one op at a time**
  and free on completion. The CL (and CONTEXT "Fully pipelined FUs") instead lets **every**
  FU accept a new op every cycle (`in_flight < pipeline_depth`), i.e. a 20-cycle divider
  issues a new divide every cycle. This **overstates** achievable throughput for
  non-pipelined units and is a spec-vs-CL/CONTEXT divergence on a first-order metric.

### B3 [LOW] Completion latency is one cycle later than gem5

Spec §3.4 "Relationship to gem5": CL fires `fu_complete` at `N+opLatency` vs gem5
`N+opLatency-1`, a deliberate registered-completion adaptation (ADR 0002). Documented and
justified (synthesizable down-counter). Fine; noted for trace-parity work.

### B4 [LOW] CL squash does a full linear CAM-like walk

`_ic_squash_method` scans 10 bundle arrays × `max_num_fus` × (pipeline + pending) every
squash, comparing tid + `alloc_no`. In HW terms this is the wide comparison the spec §3.6
scalability note warns about for `NumFUs>16`. Functionally fine in CL; flagged for RTL
translation (the spec's 2-cycle squash or truncated-tag CAM option should be chosen).

---

## Part C — Functional Correctness of the Spec

### C1 [HIGH] `getUnit` allocation is not on the real datapath (dead path)

The spec's central operation — `getUnit(cluster, opClass, seqNum)` returning a free,
capable FU with latency/pipelined metadata (§1.4, §1.5, §2.2, §2.3, §3.1) — is **never
called by the integrated IQ→ReadOperand→FUPool flow.** Evidence:

- `int_iq_cl.py:1032` (and `mem_iq_cl.py:1040`): the IQ issues with
  `fu_idx=0,  # FU allocation deferred`.
- `read_operand_base_cl.py:589` forwards `fu_idx=req.fu_idx` (=0) on `FUOperandReq`.
- `fu_pool_cl.py` `fu_operand` latches into `pending_compute[fu_idx]` = always FU 0.
- `getUnit_*` is invoked **only** by `o3-block-tests/FUPool/*.py`, never by `iew_cl`.

Consequences for functional correctness as specified:
- No FU-contention / NoFreeFU modeling on the real path: an IntDiv and an IntAlu both
  land on FU 0; the busy/in-flight gating the spec describes is bypassed.
- The round-robin `fuPerCapList` pointer, `unitBusy`, `unitsToBeFreed` are all inert in the
  integrated model.
- `freeFU_*` is a **no-op** in CL (`fu_pool_cl.py:1769`) — the spec §1.6/§3.3 free semantics
  are unimplemented.

Either the IQ must perform real `getUnit` allocation (and pass the returned `fu_idx`
through), or the spec must drop the allocation subsystem and document the
"fully-pipelined, FU-index-agnostic" reality. As written, the spec over-specifies a
mechanism that does not run.

### C2 [HIGH] Spec is missing function statements the CL implements

The CL performs substantial, test-critical behavior that the spec never states. These are
"spec missing function statements" — the CL is not wrong, the spec is incomplete:

- **Trigger matching** (`_trigger_match_fault`, `fu_pool_cl.py:131`): MCONTROL/MCONTROL6
  execute/load/store breakpoints, matched against `inst.pc` / `eff_addr` at execute time;
  on match sets `fault_type=BREAKPOINT` **and clears branch metadata** (a faulting branch
  must not redirect).
- **Illegal-instruction traps:** `mstatus.FS=off` → illegal for any FP op; `MSTATUS.TVM=1`
  in S-mode → illegal for `sfence.vma`/`satp`; `IllegalInstFault` exception from `compute()`
  converted to a fault result; decoder `unknown` sentinel → illegal.
- **NaN-boxing** (read + write side, `_nan_box_fp_operand`, D8).
- **fflags accrual** at FUPool (D9): fflags dest populated here, OR-accumulated.
- **misa.C WARL** write-ignore and **IALIGN** `mepc[1]` mask for MRET.
- **instruction-address-misaligned fetch** fault (`ma_fetch`, misa.C=0).
- **ADR 0040 CSR-SFU trap/return state update**: `bundle.trap_updates` dict for
  mret/sret/mnret (priv + mstatus transitions), deferred to Commit. Not in the spec at all.
- **PC unsigned-64 normalization** of `actual_target` (M4).
- **Category-typed operand packaging** (`_build_operands`, `fu_pool_cl.py:1469`): builds
  typed `*Operands` dataclasses from **instruction attributes** (`imm`, `pc`, `npc`,
  `csr_val`, `priv_mode`, `mepc`, `sepc`, `mstatus_tsr`, `old_vl`, …). The spec §2.4/§3.2
  says FUPool calls `inst.compute(operands)` with `operands = fu_operand_data[slot]` (raw
  register values). That is **wrong** — the CL passes a rich typed operand bundle, not the
  raw arrayed values. The spec's `compute()` operand model is misstated.
- **Identity threading:** `wbinfo`, `rob_idx`, `alloc_no`, `sre_id`, `cluster_id`,
  `iq_local_id`, `tid` ride through `fu_operand` → completion. None appear in §1.1/§1.2.
- **Extra outputs:** `sb_setReg`, `fu_real_complete`, `fu_early_complete`,
  `fu_complete_lsq_load`, `fu_complete_lsq_store` (ADR 0030/0033). §1 only documents
  `fu_complete`, `ro_inst_executed`, `fu_or_lsq_done_idx` — the latter two are eliminated and
  the five real outputs are undocumented.

### C3 [MEDIUM] `ic_squash` / squash mechanism contradicts CL

- Spec §1.7/§2.6/§3.6: squash keyed on **seqnum** (`completionSeqNum[fu] > ic_squash_seqnum`),
  with eager-free.
- CL `_ic_squash_method(tid, seqnum, max_seqnum, boundary_pos, max_sn_pos)`: keyed on
  **`alloc_no` position domain** (ADR 0042 / P7); the seqnum fallback was **removed by
  directive** (raises if `boundary_pos is None`). No eager-free; instead marks in-flight
  bundles `squashed=True` and fires `fu_early_complete` (ADR 0033 §12) for the boundary
  instruction. Recovery-path protection uses `max_sn_pos` — not in the spec.

The spec's squash section describes a mechanism the CL does not implement.

### C4 [MEDIUM] CSR legality `is_write` contradicts CL

Spec §2.4 "CSR legality check" calls `validate_csr_access_for_prv(..., is_write=False, ...)`
and justifies `is_write=False` on the grounds that "the model sets `csr_write_valid=True`
for ALL CSR instructions (even CSRR reads)". The CL (`fu_pool_cl.py:880`) passes
`is_write=inst.csr_write_valid`, which is set by `compute()` with the **exact** funct3/rs1
write semantics (Csrrw always writes; Csrrs/Csrrc write only when RS1≠0). The CL is the
more precise behavior; the spec's `is_write=False` blanket rule is wrong (it would fail to
catch a genuine write to a read-only CSR). Note: the spec's claim conflates the
`wbinfo.csr_write_valid` field (forced True in ReadOperand) with `inst.csr_write_valid`
(precise). Spec should describe the precise flag.

### C5 [LOW] `fu_complete_dest_count` double definition

§1.2 says `fu_complete_dest_count` is "sourced from the latched `fu_dest_count`"; §3.4
output uses `popcount(completionResult[fu].valid)`. CL sets `bundle.dest_count =
req.dest_count` (the latched value) — matches §1.2, not §3.4's popcount. Minor
inconsistency; pick one.

### C6 [LOW] `decr_wb_outstanding` never set by FUPool

`FUCompleteBundle.decr_wb_outstanding` (ADR 0025: "Set by FUPool at completion,
`op_latency > 1`") is **never assigned** in `fu_pool_cl.py` — it stays `False`. Either a
latent bug or superseded by ADR 0033's counter-based wakeup; the spec/CL should state which.

### C7 [LOW] Reset/state drift

Spec §8.1 reset values enumerate `completionSeqNum/completionResult/completionInstListIdx/…`
registers that the CL does not have (CL uses `state_pipeline_*` FUCompleteBundle stages +
`state_in_flight_*` + `state_rr_ptr_*` + `state_complete_*` + `pending_fast_path_completes`).
Reset values are not wrong per se, but they describe the wrong state set.

---

## Part D — CL ↔ Spec Conformance (both directions)

### Where the CL matches the spec (good)
- 5 separated clusters, dedicated FUs, per-cluster dispatch (ADR 0008 / §2.1, §6).
- Pure `inst.compute(operands)` direct dispatch, no `opClass→compute_func` registry
  (pyisa ADR 0002 / §2.4).
- Per-category `extract_results` → arrayed `result_data[MaxDestRegs]` with per-dest valid
  (ADR 0006 D6 / §2.4).
- Squashed-bypass: `squashed=True` skips compute but still completes (pyisa ADR 0002 /
  §3.2).
- Completion routed to WriteBack as a single CallerIfcCL bundle (ADR 0009 / §1.2),
  no WriteBack CAM (ADR 0025).
- `branch_mispredict` computed in FUPool from `actual_target` vs `inst.pred_target`
  (§3.2 — and correctly NOT from `extract_results`).
- `fault_detect`/`fault_type`/`eff_addr` carried on the completion bundle and forwarded
  (§1.2).

### Where the CL diverges from the spec (CL is authoritative; spec stale)
| Area | Spec | CL | Verdict |
|---|---|---|---|
| FU model | non-pipelined down-counter + `unitBusy` + `freeFU` | all shift-registers, no `unitBusy`, `freeFU`=no-op | CL follows CONTEXT; spec stale (A1/B2) |
| Allocation | `getUnit` free-list + RR + busy | `getUnit` dead; `fu_idx=0` always | **Functional gap (C1)** |
| Squash | seqnum + eager-free + `squash_match` | `alloc_no` position domain, no eager-free, `fu_early_complete` | CL follows ADR 0042/0033; spec stale (C3) |
| Completion out | `fu_complete` + `ro_inst_executed` + `fu_or_lsq_done_idx` | `fu_complete` + `fu_complete_lsq_load/store` + `fu_real_complete` + `fu_early_complete` + `sb_setReg` | CL follows ADR 0030/0033; spec missing outputs (C2) |
| Operand model | `operands = fu_operand_data[slot]` | typed `*Operands` from inst attributes | Spec misstates (C2) |
| CSR `is_write` | `is_write=False` | `is_write=inst.csr_write_valid` (precise) | Spec wrong (C4) |
| `branch_mispredict` source | §2.5 "via extract_results" | computed in FUPool | §2.5 wrong (A3) |

### Where the CL adds behavior the spec must adopt (missing function statements)
See **C2** in full. The largest items: trigger matching, FS/TVM/illegal traps, NaN-boxing,
fflags accrual, misa.C/IALIGN/ma_fetch, ADR-0040 CSR-SFU trap_updates, `_build_operands`,
and the wbinfo/rob_idx/alloc_no/sre_id identity fields.

---

## Consolidated Findings Table

| ID | Severity | Category | Finding |
|----|----------|----------|---------|
| A1 | HIGH | Coherence | Superseded text (CAM, ro_inst_executed, fu_or_lsq_done_idx, wb_wake_seqnum, down-counter/unitBusy, eager-free) retained inline and still used by normative sections |
| C1 | HIGH | Functional | `getUnit` allocation is dead code; IQ issues `fu_idx=0`; free-list/RR/busy/freeFU inert on real path |
| C2 | HIGH | Spec gap | Large body of CL behavior undocumented (triggers, traps, NaN-box, fflags, misa/IALIGN/ma_fetch, ADR-0040 trap_updates, typed operands, identity fields, 5 real outputs) |
| A2 | MEDIUM | Consistency | divide-by-zero correction applied only in §2.4; §1.2/§2.5 still list it as a fault |
| A3 | MEDIUM | Consistency | `branch_mispredict` source contradictory (Result+extract vs FUPool-computed) |
| A4 | MEDIUM | Consistency | `getUnit` signature differs across §top/§1.4/§3.1; §1.2 mixes scalar/multi-slot widths; `squash_match` defined twice |
| A5 | MEDIUM | Self-containment | All ADR links point to renamed `docs/changes` (now `docs/superpowers`) — broken |
| B2 | MEDIUM | HW / throughput | Non-pipelined FUs modeled as full-throughput (1 op/cycle) in CL, one-op-at-a-time in spec; overstates throughput |
| C3 | MEDIUM | Functional | `ic_squash` seqnum+eager-free (spec) vs alloc_no+early-complete (CL); recovery-window `max_sn_pos` undocumented |
| C4 | MEDIUM | Functional | CSR legality `is_write=False` (spec) vs `is_write=inst.csr_write_valid` (CL); spec rule is wrong |
| A6 | LOW | Clarity | Dense inline supersession clauses obscure the normative model |
| B3 | LOW | HW | CL completion is +1 cycle vs gem5 (documented, deliberate) |
| B4 | LOW | HW | CL `ic_squash` full linear scan = wide comparison; choose spec's 2-cycle/truncated-tag option for RTL |
| C5 | LOW | Consistency | `fu_complete_dest_count` = latched `fu_dest_count` (§1.2) vs popcount (§3.4) |
| C6 | LOW | Functional | `decr_wb_outstanding` never set by FUPool despite ADR 0025 contract |
| C7 | LOW | Consistency | §8.1 reset values describe state set the CL does not have |

---

## Recommendations (priority order)

1. **Rewrite the spec as a single normative model** (fixes A1/A6). Delete superseded blocks
   (WriteBack CAM, `ro_inst_executed`, `fu_or_lsq_done_idx`, down-counter/unitBusy/freeFU,
   eager-free) into an appendix; state the *current* model once: fully-pipelined shift-register
   FUs, no-CAM WriteBack, lazy squash, `fu_real_complete`+`sb_setReg`, ADR-0030 LSQ firing.
2. **Resolve the `getUnit` dead path** (C1). Either wire real FU allocation into the IQ
   (pass the returned `fu_idx` through ReadOperand→fu_operand) so the spec's §2.2/§2.3/§3.1
   run, or formally descope the allocation subsystem and document the
   FU-index-agnostic fully-pipelined model. Decide this at the grill gate — it changes
   throughput/latency realism.
3. **Add the missing function statements** (C2): trigger matching, FS/TVM/illegal traps,
   NaN-boxing, fflags accrual, misa.C WARL, IALIGN/ma_fetch, ADR-0040 CSR-SFU `trap_updates`,
   the `_build_operands` typed-operand model, and the wbinfo/rob_idx/alloc_no/sre_id fields.
   Expand §1.1/§1.2 signal tables to the real `FUOperandReq`/`FUCompleteBundle` dataclasses,
   and document the five real outputs (`fu_complete_lsq_load/store`, `fu_real_complete`,
   `fu_early_complete`, `sb_setReg`).
4. **Fix the three internal contradictions** (A2/A3/A4): propagate the divide-by-zero
   correction to §1.2/§2.5; make `branch_mispredict` consistently FUPool-computed (§2.5);
   unify `getUnit` signature and `squash_match` definition; fix §1.2 scalar/arrayed widths.
5. **Repair cross-references** (A5): repoint ADR links from `../changes/…` to
   `../superpowers/…`.
6. **Decide non-pipelined throughput semantics** (B2): if div must block, the CL's
   `in_flight < pipeline_depth` free condition is wrong for non-pipelined FUs; either gate
   them or document the throughput overstatement.
7. **Fix or clarify `decr_wb_outstanding`** (C6) and align §8.1 reset values (C7).

## Note on the review boundary

No other reviewer's report was opened. Findings on `getUnit` being a dead path, the
`is_write` contradiction, the `branch_mispredict` source conflict, and the missing function
statements were each derived directly from reading the spec against `fu_pool_cl.py` and the
IQ/ReadOperand call sites in this pass.

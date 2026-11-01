# FUPool (Function Units / Pool) — Independent Consolidated Review

**Date:** 2026-10-31
**Scope:** FU/FUPool block spec (`docs/block_spec_cl/FUPool_Block_Spec.md`, rev 2026-10-30) vs CL implementation (`pymtl3/o3/fu_pool_cl.py`), interfaces (`fu_alloc_ifc.py`, `fu_operand_ifc.py`, `fu_complete_ifc.py`, `iq_fu_pool_ifc.py`), config (`params.py` FU tables), governing ADRs (0002/0006/0008/0009/0012/0025/0027/0028/0030/0031/0033/0034/0040/0042), pyisa integration (ADR 0003, `phase_executor.extract_results`, `phase_dataclasses`), CONTEXT.md grilling records, parent `O3_Execution_Spec.md`, and block tests (`o3-block-tests/FUPool/`).
**Independence:** This review was performed without reading any file under `docs/reviews/`. All findings derive from first-hand reads of the spec, CL code, interfaces, ADRs, and tests cited above.
**Method:** Main-agent static review; line-level cross-check of every normative spec statement (§1–§11) against the implementation, plus hand-simulation of the shift-register lifecycle timing.

---

## 0. Verdict Summary

| Question | Verdict |
|---|---|
| Spec consistent, clear, self-contained, logically coherent? | **Substantially yes.** The 2026-10-30 resync is well-structured, its normative citations are real (verified against CONTEXT.md and the ADRs), and its self-identified gaps (OPEN-1..6) are **accurate** — all six were independently re-verified, incl. `fu_idx=0` at `int_iq_cl.py:1032`. Main defect is a **cross-document contradiction** on the Q16 force-ack (S1) plus a handful of statements the resync missed (S2, S3, S4). |
| Spec hardware friendly? Functional correct? | **Yes on the big axes**: no CAM anywhere, shift-register pipelines, position-domain squash compares, WBInfo no-CAM completion, fixed-size pre-allocated fast-path buffer, uniform N+opLatency contract. Medium notes: the squash walk iterates dead pipeline slots (H3); the §3.2 execute-cycle combinational chain is deep and unmapped to RTL stages (H4); the §3.1 allocator as specified is not implementable as written (S11). |
| Does the CL match the spec? Is the spec missing statements? | **The CL matches the normative spec closely.** No case found where the CL implements something the spec forbids. The spec is **missing** statements for: squashed STA/AMO/SC completion firings (S5), `max_sn_pos=None` semantics (S9), the silent extractor fallback (C7), and the safe `result_data` bound behavior (S4). One dormant invariant break: `in_flight` is never maintained for op_lat==1 FUs (C2). |

Findings are tagged **High / Medium / Low / Info** by (correctness impact × blast radius). "Dormant" = no effect on the current integrated model, but a trap when the related open item is resolved.

---

## 1. Spec Quality — Consistency, Clarity, Self-Containedness, Coherence

### S1 — HIGH — Q16 force-ack: ADR 0033 P3 Round-4 says "DELETED"; CL spec + CL implement it
ADR 0033's P3 Round-4 Amendment (2026-09-06), item 3, states: *"Q16 force-ack FIRE DELETED (`force_ack_squashed_speculation`): liveness proven … force-ack was O(depth) acceleration, not liveness."* Read at face value this deletes the Q16 force-early-complete fire globally.

However:
- The CL fires `fu_early_complete` on `alloc_no == boundary_pos` in `_ic_squash_method` for **both** the pending/complete arrays and every pipeline stage (fu_pool_cl.py:1922-1939, 2026-2041), citing "ADR 0033 §12 Q16".
- The 2026-10-30 CL spec resync makes this **normative**: §1.4 ("fired only as the Q16 force-early-complete on squash boundary match"), §1.6 action table, §3.6.
- CONTEXT.md:553 ("squash force-ack … immediate — bypasses timing") still supports the immediate force-ack as current doctrine.

The Round-4 amendment's problem/decision narrative is scoped to the **LSQParent squash walk and LQ entries** (it names `force_ack_squashed_speculation`, an LSQ function; the retained half is the L1/L2 shift-register clear). But the amendment text never says "LSQ-side only", and ADR 0033 §12 Q16 is written generically for FU/LSQ. **A reader of ADR 0033 alone must conclude FUPool's `fu_early_complete`-on-squash is dead code; a reader of the CL spec concludes it is normative.** This is the single largest coherence defect in the FU documentation set. Resolution is a grill decision: either (a) add an explicit amendment note "item 3 deletes the LSQ-walk fire only; the FUPool `ic_squash` force-ack is retained", or (b) rule the FU-side fire dead and remove it from CL + spec (the Round-4 liveness argument applies verbatim: dependents of a squashed producer are themselves squashed and drain as NOPs regardless).

### S2 — MEDIUM — §1.4 describes the `producer_seqnum` receiver check that Round-4 deleted
Spec §1.4: "`producer_seqnum` is a D4-race defense (stale-slot suppression), not a mask key." ADR 0033 Round-4 item 5: *"Early-complete receiver seqnum check DELETED in both `_fu_early_complete_method`s (proven dead …). `producer_seqnum` kept as diagnostic payload."* The spec's "defense" wording contradicts the ADR's "deleted, diagnostic only". Update §1.4 accordingly.

### S3 — MEDIUM — Three-way contradiction on the RR pointer advance
- §2.2: "`state_rr_ptr[cluster]` — round-robin allocation pointer (**advanced per allocation**)."
- §9: "`up_shift` — … RR advance" (i.e., in `@update_ff`, unqualified).
- CL (fu_pool_cl.py:2769-2789): advances **every non-reset cycle**, allocation or not.

Since `getUnit` is combinational and reads `state_rr_ptr`, per-cycle advance makes round-robin order cycle-dependent, not allocation-dependent — even the block tests that exercise `getUnit` inherit this. Pick one doctrine (per-allocation is the hardware-sensible one; it requires moving the advance into the allocation path or a pending-alloc capture) and fix §2.2/§9 to agree.

### S4 — LOW — §3.2 step 7 `result_data` rule is wrong as written (the CL is safer)
Spec: "result_data[d] = {valid: d<dest_count, data: dest_vals[d]}". CL (fu_pool_cl.py:1196-1212) bounds the loop by `min(len(extracted.dest_vals), len(bundle.result_data))`; entries beyond that keep `valid=False`. If `dest_count > len(dest_vals)` ever occurred, the spec's literal rule would mark garbage data valid; the CL's behavior (leave invalid) is the safe one. Rewrite the spec line to match the implemented, safe semantics, and state the extractor contract (each category's extractor returns exactly `dest_count` entries or fewer).

### S5 — MEDIUM — §3.4 firing matrix missing rows: squash-marked STA / AMO / SC at natural completion
`ic_squash` marks **all** in-flight bundles `squashed=True` including STA/AMO/SC — the uop-type gate only excludes them from the *fast-path buffer*, not from the mark (fu_pool_cl.py:1968-1974, 2058-2064). At natural completion the CL then does:
- squashed STA (fault_detect False on a fresh object) → fires `fu_complete_lsq_store(..., squashed=True)` to the LSQ;
- squashed AMO → fires **both** `fu_complete_lsq_load` and `fu_complete_lsq_store` with `squashed=True`;
- squashed SC → fires `fu_complete_lsq_store` with `squashed=True`.

§3.4 has rows for "STA normal", "AMO", "SC" and "LDA squashed" — but **no rows for a squash-marked STA/AMO/SC**. Whether the LSQ honors `squashed` on these firings is an LSQ-spec question, but the FUPool spec must state what FUPool fires (the CL behavior above) so the two specs can be checked against each other. Add three rows.

### S6 — LOW — §1.2 field table vs `FUCompleteBundle` dataclass drift
The dataclass has three fields absent from the §1.2 table:
- `trap_redirect` (ADR 0040 comment) — **never written by FUPool** (zero assignment sites); either vestigial (treat like OPEN-4's `decr_wb_outstanding`) or owned elsewhere and mis-documented;
- `fp_flags` — the D9 revision moved OR-accrual into FUPool's fflags *dest* population; the top-level `fp_flags` field is never written by FUPool and its docstring still describes the removed WB `_fp_flags_or` path;
- `is_sc` — set only on the LSQ→WB conversion path, never by FUPool; worth one line in §1.2 ("not produced by FUPool").

Also still present despite §1.8 elimination: the `ROInstExecutedReq` dataclass (fu_complete_ifc.py:575-599, docstring cites the eliminated "§1.3") and an **unused import** of it in fu_pool_cl.py:115.

### S7 — LOW — Parent spec and gem5-flavor spec staleness (cross-spec consistency)
- `O3_Execution_Spec.md` §2.4 still lists the **capability matrix** as a FUPool data structure and the Issue post-condition says "FU marked busy" — both eliminated by ADR 0008 / the fully-pipelined model. The parent carries ADR-0012 update banners but not ADR-0008 ones.
- `block_spec_gem5/FUPool_Block_Spec.md` describes the fully superseded model — capability matrix, `unitBusy`, `unitsToBeFreed`, per-FU completion counters, `getUnit(opClass, seqNum)`, and **eager squash** ("FUPool eagerly frees all in-flight FUs and cancels pending completion counters"), which directly contradicts lazy squash (pyisa ADR 0002; CL spec §1.8 item 6). If this flavor is retained as a gem5-fidelity reference it needs a banner stating which model is authoritative for the CL and that the squash doctrines differ; as it stands the two FUPool specs give opposite squash answers.

### S8 — LOW — Interface docstring drift
- `fu_alloc_ifc.py` cites "Spec §1.4/§1.5/§1.6" (old numbering; getUnit is now §1.7/§3.1).
- `fu_complete_ifc.py` header cites "§1.3 (ro_inst_executed)" (eliminated); the `FUCompleteBundle` docstring says WriteBack "still calls wakeDependents" and "signals IQ via wb_wake_seqnum" — both eliminated by ADR 0028/0033.
- `fu_operand_ifc.py`: "valid: request valid (non-squashed, …)" contradicts `squashed=True` requests being valid requests.
Comment-only (trivial-fix carve-out), but they actively mislead a code-first reader.

### S9 — LOW — §1.6: `max_sn_pos=None` semantics undefined
The P7 hard error covers a missing `boundary_pos` only. The CL treats `max_sn_pos=None` (or <0) as **no upper bound** — every bundle younger than the boundary is marked. Correct for a full flush; wrong for a range squash whose caller forgot the bound. State the None semantics in §1.6 (and consider whether None should also be a hard error for range squashes).

### S10 — INFO — OPEN-1..OPEN-6 verified accurate (strength)
Independently re-verified: OPEN-1 (`fu_idx=0` "FU allocation deferred" at int_iq_cl.py:1032; getUnit/freeFU dead on the real path), OPEN-2 (no scheduled early-ack anywhere in FUPool), OPEN-4 (`decr_wb_outstanding` never set/read), OPEN-5 (IntDiv/FPDiv accept 1 op/cycle), OPEN-6 (single in-transit feed per cluster). The spec's honesty about its own gaps is a strength; keep the OPEN table maintained.

---

## 2. Hardware Friendliness

### H1 — GOOD — No CAM; no seqnum compares
- WriteBack is no-CAM (ADR 0025): per-instruction metadata rides `wbinfo`; FUPool keeps no lookup structure.
- Squash matching is position-domain `(tid, alloc_no)` small-int compares (ADR 0042), not full-width seqnums.
- Completion state lives in the shift-register stage itself — no separate counter/seqnum register file (supersession §11 item 5 is correctly removed).

### H2 — GOOD — Pipeline structure and timing are clean
- Per-FU shift registers give 1 op/cycle/FU sustained throughput; `in_flight < opLatency` is the right free condition for a fully pipelined FU.
- Back-to-back completion verified safe: `up_shift` recycles `state_complete` (fired-flag) **before** the shift/tail-swap in the same edge, so a new completion can land the cycle after the previous fired (fu_pool_cl.py:2507-2528 precede the cluster shifts).
- Timing hand-simulation: `fu_operand` at N → stage-0 insert at edge N→N+1 → tail swap at edge (N+opLat−1)→(N+opLat) → fires at N+opLat. Matches §4.1/§4.2 exactly, including op_lat==1 (fires N+1 via the registered `state_complete`), superseding the old combinational statement (§11 item 8). The swap-cascade shift (empties migrate backward, valid contents forward) was verified for op_lat ∈ {1,2,3} with back-to-back issue.

### H3 — MEDIUM — `ic_squash` walk iterates dead pipeline slots
The walk iterates `cfg_max_num_fus × cfg_max_op_latency` stages per cluster (6×20=120/cluster, 600 total) regardless of per-FU op_lat, while real in-flight slots number only Σ(count×lat) ≈ 65 (Int 4×1+1×3+1×20=27; Float 2×4+1×4+1×12=24; Branch 3; Vector 2×1+1×4=6; Mem 5). An RTL translation that mirrors the loops burns ~530 dead comparators. §4.3 gives guidance only for `NumFUs_c > 16`; add the per-FU stage specialization point (iterate `count[f]×lat[f]`, not `maxNumFUs×maxLat`). Same applies to the spec's §3.6 text ("walks all in-flight bundles").

### H4 — MEDIUM — §3.2 execute-cycle combinational chain is deep and unmapped to stages
One model cycle contains: `_build_operands` (category dispatch + NaN-box reads) → `inst.compute()` → FS-off trap → CSR legality → TVM → ADR 0040 trap_updates → `extract_results` → M4 mask → IALIGN mepc mask → ma_fetch → mispredict compare → trigger match → fflags dest + NaN-box write → misa.C WARL. This is fine for a CL model but is the entire execute-stage cone for RTL. The spec presents §3.2 as one sequential block with no stage mapping. Recommend a short normative note classifying each refinement as *compute-input gating* (FS-off, TVM — could gate issue), *post-compute result refinement* (masks, mispredict, fflags), and *fault override* (trigger, ma_fetch), with the note that RTL distributes them across the FU's latency stages. Related: `pipelined` in the FU config is documentary only (§8) — fine, but OPEN-5's RTL-fidelity note should reference H4.

### H5 — LOW — Allocator design (§3.1) is not implementable as specified (dormant under OPEN-1)
Spec §3.1's freeMask includes `& ~already_selected` with "the IQ must call getUnit in issue-slot order" — but the CL `getUnit` is a stateless per-call method: two same-cycle calls read identical `in_flight`/`state_rr_ptr` and return the **same fu_idx**; there is no pending-alloc capture or per-slot masking mechanism, and none is plannable without more design (the callee cannot know its call ordinal). Either the spec should describe an implementable mechanism (e.g., a per-cycle `pending_alloc_mask` captured in Layer 1 and cleared at the edge), or descope per-slot masking explicitly when OPEN-1 is resolved. Related dormant mismatch: the CL returns `op_latency = actual_latency = FU's own latency` (fu_pool_cl.py:586-594) while §3.1 and the `FUAllocResp` docstring say `op_latency = maxOpLatencies[op_class]` (conservative upper bound).

### H6 — LOW — Vector cluster: one opClass spans two FUs with different latencies
Both `VecALU` (lat 1) and `VecMult` (lat 4) support only `OpClass_SimdAdd` (params.py:743-746). With allocation wired, an op's latency would depend on which FU the RR pointer happens to name — latency becomes allocation-dependent. Currently masked by OPEN-1 (`fu_idx=0` always → always the lat-1 VecALU; the VecMult config entry is dead). Spec §2.1's "(SimdAdd placeholder)" hint should be upgraded to a explicit caveat or the opClasses split.

### H7 — GOOD — Buffering and scheduling hygiene
- Fast-path buffer is a fixed-size pre-allocated array + count (R24) with a sound worst-case bound (`5·maxFUs·(maxLat+2)+8` covers ic_squash marking all in-flight + a full feed); `ic_squash.rdy` gates capacity per R20.
- The registered `state_fast_path_completes` buffer breaks the same-cycle `fu_operand → up_fire` arc, keeping `M(fu_complete) < M(bypass_query)` satisfiable — good scheduling-aware design, and `M(ic_squash) < U(up_fire_completions)` is present as §9 requires.
- All `@update_ff` loops are `cfg_*`-bounded; no interface calls inside `@update_ff`; reset rebuilds via the same const helpers (R17).

### H8 — INFO — Known, documented throughput fidelities
OPEN-5 (non-pipelined IntDiv/FPDiv accept 1 op/cycle — overstates real HW) and OPEN-6 (≤1 `fu_operand`/cluster/cycle — 4 IntALUs and 5 AGUs under-fed) are accurately documented. One hazard to note for when OPEN-6 is fixed: `pending_compute[fu]` is a single slot with **no occupancy assert** — a wider feed silently overwrites (drops) ops. Add an assertion before widening the feed.

---

## 3. CL vs Spec Fidelity and Functional Correctness

### C1 — GOOD — Core datapath and firing matrix match the spec
Verified statement-by-statement against §3.2–§3.5: squashed bypass (skip compute, Q12 fast path, LDA included, STA/STD/AMO/SC excluded — P3 Round-4 exactly), STA/STD dealloc-at-issue exclusion (Fix B), LDA normal → LSQ-only firing, LDA/STA faulted → WB routing with replicated `fu_real_complete`+`sb_setReg`, AMO → both LSQ firings, SC → store firing with LDA lifecycle, non-squashed non-mem → `fu_complete`+`fu_real_complete`+`sb_setReg`(per dest), squashed non-mem → `fu_complete` only (WB drops), sb_setReg suppressed when squashed. All match §3.4.

### C2 — HIGH (dormant) — `in_flight` is never maintained for op_lat==1 FUs
The op_lat==1 path in `up_shift` (fu_pool_cl.py:2536-2545 and per-cluster replicas) swaps `pending_compute ↔ state_complete` without touching `state_in_flight_*`. For 1-lat FUs (IntALU×4, BranchFU×2, CsrSFU, VecALU×2, AddressCalcFU×5 — 13 of 21 FUs) `in_flight` stays 0 forever, so §3.1's free condition `in_flight < opLatency` is vacuously true and §2.2's definition ("number of valid pipeline entries") is violated. Dormant while OPEN-1 keeps the allocator unwired, but it will bite the moment allocation is wired (a 1-lat FU would never report busy) — and it silently invalidates any block test that expects `in_flight` to reflect occupancy on 1-lat FUs. Fix together with the OPEN-1 grill decision.

### C3 — MEDIUM — Q12 fast-path fire timing: CL fires at N+1; ADR says "at the issue cycle"
ADR 0033 §9 prerequisite 3 and Round-4 item 1 say `fu_real_complete` for squashed ops fires "immediately at issue (**cycle issue**, NOT issue+op_latency)". The CL buffers into `pending_fast_path_completes` at N and fires at **N+1** (registered commit at the edge, then `up_fire_completions`). The CL spec §4.2 documents this honestly ("issue cycle, fired the cycle after the registered buffer commit"), and block-test docstrings ("same cycle as fu_operand") actually assert only "one fire after one sim_tick", so nothing fails — but the three documents give three different answers to "when does the IQ slot free?". Behavior is benign (dependents need ReadOperand latency anyway); reconcile the wording to "buffered at N, fired at N+1".

### C4 — MEDIUM — `fu_early_complete` fired from Layer 1, contra §9's own convention
§9's convention table says all CallerIfcCL outputs are fired in `@update_once` (Layer 4), but the Q16 force-ack fires `s.fu_early_complete(...)` directly inside the `ic_squash` CalleeIfcCL method body (fu_pool_cl.py:1935-1939, 2037-2041). This is deliberate ("immediately") but contradicts the spec's own convention table — add an explicit exception row to §9 (or note that Q16 is the sanctioned Layer-1 fire), otherwise a checker/reader treats it as a violation.

### C5 — LOW — Squash-marked bundle lifecycle is correct
Marked bundles persist through shift-register swaps (marking mutates the object in flight), complete as `squashed=True`, and WriteBack drops their effects — matches §3.6 including the "computation not cancelled" CL simplification. The P7 hard errors (`boundary_pos is None` / `alloc_no is None` → RuntimeError) match §1.6's directive note.

### C6 — GOOD — §3.5 legality/trap refinements all implemented and correctly ordered
Verified: IllegalInstFault → duck-typed fault result (covers every attribute the extractors read directly — checked against `phase_executor.py` extractors and `ExtractedResult`); decoder `unknown` sentinel → illegal fault, benign mock completion otherwise; FS=off; CSR legality via `validate_csr_access_for_prv` with exact `csr_write_valid` semantics; TVM (sfence.vma + satp 0x180); TSR (inside pyisa Sret.compute, per spec); trigger match (execute vs pc; load/store vs eff_addr gated by uop_type; clears branch metadata); M4 unsigned normalization (applied at extraction AND in the mispredict compare); IALIGN mepc[1] mask for MRET when misa.C==0; ma_fetch fault (mcause=0 sentinel routing); misa.C WARL guard (`npc % 4 != 0`); NaN-boxing read+write sides (incl. the R2-C fcvt dest-format fix); fflags dest population (D9, `od[fflags_src] | flags&0x1F`, fcsr-family `new_csr_val & 0xFF`); ADR 0040 Mechanism-1 return dicts (SRET/MRET/MNRET mirror of pyisa do_sret/do_mret), exceptions produce no dict (Commit head-time generator) — all match §3.5. Mispredict: computed from `pred_target` compare, suppressed on fault_detect and trigger, `is_branch` from op class (ADR 0048 P2.2) — matches §3.2 step 8 including the return-from-trap suppression rationale.

### C7 — LOW — Asymmetric failure posture between the two dispatch tables
`_build_operands` raises `ValueError` on an unhandled category, but `extract_results` silently returns an **empty** `ExtractedResult` (all zeros/False) for an unknown category (phase_executor.py:1554-1556). A category present in one table but missing from the other yields silently-wrong (zero) results rather than an error. State the intended failure posture in §3.2 (or make the extractor raise too).

### C8 — LOW — Dead code / stale comments in fu_pool_cl.py
- `state_drain_int/float/branch/vector/mem` — written at construct and reset, never read (drain interface removed 2026-10-01).
- `_find_free_fu` helper (line 524) — never called (getUnit re-implements the scan inline).
- Unused imports: `FUAllocReq`, `FUFreeReq`, `ROInstExecutedReq` (lines 107-116).
- Module docstring still says "@update_once — fire fu_complete + **fu_or_lsq_done_idx**" (eliminated, §1.8 item 3); the CallerIfc comment block mentions "**fu_drained**" (removed); the "ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed **at issue time**)" comment is wrong for non-STA/STD (freed at `fu_real_complete` per ADR 0033 §9).
- `BGE_DEBUG` print at module import (lines 34-36) runs on every import regardless of use; typo `req.operoperands_data` in a debug block (line 1142, guarded so benign).
All comment-only/mechanical (trivial-fix carve-out), but the docstring contradictions should go with the next touch.

### C9 — INFO — Structural strength: fresh-object recycle eliminates stale-field hazards
`up_shift` recycles a **new** `FUCompleteBundle` per fired slot and fired objects are never re-captured (verified across op_lat 1 and >1 object flows, including the swap-cascade hole migration). Consequently set-only fields (`trap_updates`, `fault_*`, `eff_addr`) can never leak across ops — an important non-obvious safety property worth one sentence in §2.2 so future edits don't replace the recycle with object reuse.

### C10 — INFO — Interface-adjacent observation (owners: LSQ/WB)
`LSQExecuteRespBundle.to_fu_complete_bundle()` (fu_complete_ifc.py:426-454) forwards `rob_idx` but **drops `alloc_no`** (and `is_branch`) — if any WB/ROB consumer keys squash-window logic on `alloc_no` for LSQ-sourced completions, it reads 0. Also `WBInfo.dest_phys_reg`/`FUCompleteBundle.result_data` default factories hardcode 2 entries, matching today's `MaxDestRegs=2` (params.py:42) but silently wrong if the §8 "2–4" range is ever exercised — consider deriving defaults from params.

---

## 4. Test Coverage Observations

- 49 block tests across 4 files (`test_fu_pool_cl.py`, `_adr0033.py`, `_adr0033_primary.py`, `_adr0033_speculation.py`, `_adr0033_squash_force_ack.py`). Covered: reset, getUnit responses (incl. no_capable/busy paths), compute latch, squashed bypass, 1-cycle completion, `fu_real_complete`/`sb_setReg` firing and suppression, Q12 exclusions (LDA/STA/STD), early-complete basics, ic_squash force-ack.
- **Gaps** (recommend adding): (a) multi-cycle end-to-end completion timing on a lat>1 FU (e.g., IntDiv at N+20) and back-to-back throughput on one pipelined FU — the swap-cascade/recycle interplay is currently only hand-verified; (b) an `ic_squash` window test (boundary force-ack + younger marked + `alloc_no > max_sn_pos` survivor) — the recovery-path survival rule has no block test; (c) the §3.4 AMO/SC and faulted-LDA/STA rows; (d) mispredict field computation at FUPool level (currently exercised only via ISA e2e).
- The squashed-fire tests assert "1 fire after 1 tick" and cannot distinguish N vs N+1 (see C3) — if the timing doctrine is ever made strict, tighten these.

---

## 5. Prioritized Recommendations

| P | Action | Type |
|---|---|---|
| 1 | Resolve S1: grill decision on the FU-side Q16 force-ack vs ADR 0033 Round-4 item 3; then amend the ADR (scoping note) or remove the fire from CL+spec. Also fix S2 (`producer_seqnum` wording). | Spec/ADR (grill) |
| 2 | Add §3.4 rows for squash-marked STA/AMO/SC (S5); define `max_sn_pos=None` semantics (S9). | Spec |
| 3 | Fold C2 (`in_flight` for lat-1 FUs), S3 (RR pointer doctrine), and H5 (per-slot masking mechanism) into the OPEN-1 grill — they are all allocator-wiring preconditions. | Spec+CL (grill) |
| 4 | Resync §1.2 field table (S6) and the interface docstrings (S8, C8); delete `ROInstExecutedReq` + unused imports + `state_drain_*` + `_find_free_fu`. | Trivial carve-out |
| 5 | Fix §3.2 step 7 wording to the safe bound behavior (S4); note the extractor fallback posture (C7); add the §9 Layer-1 fire exception row (C4); reconcile Q12 timing wording across ADR/spec/tests (C3). | Spec |
| 6 | Add §4.3/§3.2 RTL guidance: per-FU stage specialization for the squash walk (H3) and the §3.2 stage-mapping note (H4); VecMult/VecALU opclass caveat (H6). | Spec |
| 7 | Add the four block tests listed in §4. | Tests |
| 8 | Parent/gem5 spec banners (S7) — one paragraph each. | Spec |

---

## 6. What Was Checked and Found Correct (for the record)

- Interface field lists (`FUOperandReq` ⊇ §1.1 table; `FUCompleteBundle` ⊇ §1.2 modulo S6; `FUAllocResp` encoding matches the mutually-exclusive response contract).
- FU config tables match §2.1 exactly (counts, latencies, cluster membership, CsrSFU opclass set incl. `SYSTEM_PRIV_ROUTE`/`SYSTEM_FENCE_I`/`CSR_*`; `NumFUs_Mem == LoadPorts+storeAddrPorts` assert).
- Constraint `M(ic_squash) < U(up_fire_completions)` (+rdy) present as §9 requires; registered fast-path buffer breaks the `fu_operand → up_fire` arc as §2.5 describes.
- `ic_squash` position-domain semantics: boundary force-ack, `(boundary, max_sn]` marking, `> max_sn` untouched — matches §1.6/§3.6 and the IEW call site passes `(pos, tail_pos)` consistently.
- All five CONTEXT.md-cited grilling records exist ("Fully pipelined FUs", "FUPool computes mispredict", "Single VecBits per dest", "Lazy squash", "In-flight tracking (no-CAM)", "WBInfo bundle", "Completion overflow FIFO in WriteBack").
- pyisa integration per ADR 0003: category-typed Operands dataclasses for all ~30 categories, direct `inst.compute()`, `_RESULT_EXTRACTOR_DISPATCH` module-level import — matches §8.2.

*End of report.*

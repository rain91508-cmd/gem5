# Response to Review: FP ISA Support (2026-08-10 commits)

**Date:** 2026-08-12
**Review:** `review_2026-08-11-fp-isa-support.md`
**Commits under review:**
- C1 `9debb2ddf9` — FP main merge (5 mechanisms + D8/D3 + uimm fix)
- C2 `bdcb75dd93` — D9 fflags as renamable register
- C3 `c7b5e8759f` — D4 load-wakeup race fix
- C4 `332863f352` — R2-A+B IEEE flag completeness + fmin
- C5 `6ad1a39e75` — R2-C fcvt/fclass correctness
**Validator:** Claude (automated code cross-reference)
**Method:** Each finding verified against actual code at HEAD (`pymtl3/`), the
plan-set (`2026-08-10-plan-set-fp-rv64uf-ud.md`), ADRs 0007/0033, block specs,
`status.md`, and `session_log.md`. No claim taken on the review's word alone.

---

## 1. Summary — all 21 findings verified

| Verdict | Count | Findings |
|---------|-------|----------|
| **CONFIRMED** | 18 | F1.2, F1.4, F1.5, F2.1, F2.2, F2.3, F2.4, F2.5, F3.1, F3.2, F3.3, F3.4, F3.5, F4.1, F4.2, F4.3, F5.1, F5.3 |
| **CONFIRMED-with-nuance** | 2 | F1.3 (not isolated to Fle_s; execute() not fully dead), F5.1 (sub-claim refuted, no bug) |
| **REFUTED** | 0 | — |

**No finding is refuted.** The review is technically accurate. Corrections are
limited to stale line numbers (code moved since the review was written) and
two scope expansions noted below. Per-commit verdicts (APPROVE /
APPROVE-WITH-FINDINGS) stand.

---

## 2. Corrections and nuances

### 2.1 F1.3 — `execute()` NameError is NOT isolated to `Fle_s`; execute() is not fully dead

Confirmed the bug: `isa_header.py:24785,24787` do `flags |= 0x10` with no prior
`flags` assignment → UnboundLocalError (a NameError subclass) if called. **But
two corrections:**

1. **Not isolated to Fle_s.** The identical uninitialized-`flags` bug exists in
   every generated FP compare `execute()` — Flt_s (24863/24865), Feq_s
   (24942/24944), Fle_d (25157/25159), Fle_h (25529/25531), etc. `Fadd_s.execute`
   (21780) is clean (`flags = int(_r.flags)`, full assignment). The fix must be
   applied in the generator for the whole compare family, not one method.
2. **Not fully dead code.** The o3 CL path dispatches via `inst.compute(operands)`
   (fu_pool_cl.py:702), so the review's ADR-0012 dead-code framing is right for
   the CL model. But `riscv_executor_pyisa.py:313` calls `decoded_inst.execute(self.xc)`
   on the `use_phased=False` simple-pipeline path — the bug is reachable there.

**Recommendation unchanged but resized:** strip the `flags` logic from
`execute()` in the generator, across the compare family, not just Fle_s.

### 2.2 F2.1 — race confirmed; review's §4.4 narrative is partially stale

The actionable F2.1 finding is accurate: WriteBack (`write_back_cl.py:721-726`)
calls `wb_csr_write` with **no rdy guard**, Commit (`commit_cl.py:1368-1372`)
**does** guard with `s.cmt_csr_write.rdy()`, both route to the same
`_pending_write` slot (iew_cl.py:401 and 435), and CSRFile's `_write_method`
(`csr_file_cl.py:208-223`) assigns without an overwrite guard. **No M<U
constraint orders the two writers** — iew_cl.py's six `add_constraints` blocks
never mention csr_file/wb_csr_write/cmt_csr_write, and csr_file_cl.py has no
`add_constraints` at all.

**Nuance 1 — §4.4 first half is stale.** The review's §4 narrative ("a CSR op
writing 0x001/0x002/0x003 completing in the same cycle as an FP op with flags…
OR-accrual's wb_csr_write OVERWRITES the CSR op's pending write") describes the
**pre-D9 D3 mechanism**. D9 fixed exactly that: fcsr-family CSR ops now SKIP
`wb_csr_write` (`write_back_cl.py:721-726`, `if not _is_fcsr_family`), and the
OR-accrual moved to FUPool. The residual race is the one F2.1 describes: WB's
**non-fcsr** CSR write (e.g. mepc) colliding with Commit's fflags write in one
cycle.

**Nuance 2 — the intended exclusion is documented but unenforced.** The
collision is argued impossible at `iew_cl.py:428-433`: "fcsr-family CSR ops skip
WB's wb_csr_write, and non-fcsr CSR ops never retire an fflags dest, so no
same-cycle collision." Combined with CSR serialization (all 6 funct3 variants
retain `IsNonSpeculative`/`IsSerializeAfter`), the specific collision is likely
unreachable in current tests. **But that is an argument in a comment, not a
constraint** — the reviewer's core point stands: under `det=0`/random scheduling
nothing enforces it. `PYMTL3_DETERMINISTIC_SCHED=1` masks it.

**Severity:** MED is fair as latent-hardening debt. **Recommended action**
(cheap): add `M(s.write_back.wb_csr_write) < M(s.commit.cmt_csr_write)` (or the
reverse that preserves the intended semantic) + a rdy guard at WB's call site,
or give Commit its own `_pending_cmt_write` slot. Not blocking current FP PASS.

### 2.3 F3.3 — missing constraints: EXPANDED (now 6+ cancel sites, not 4)

Confirmed. The only constraints on the L1/L2 shift registers are
`lq_core_cl.py:2528-2529` (`U(up_once_force_ack_clear) < U(up_once_l1_shift)` /
`< U(up_once_l2_shift)`), covering only the Q16 force-ack clear. The cancel
sites at 1426/1508/1575 (`up_process`, split-fragment merge ×2 + non-split
D-Cache completion), 2295 (`up_once_load_translated`, forward-hit completion),
**and 2173/2276 (D5/P7 stall cancels, same blocks)** all lack equivalent U<U
constraints. The seqnum-mismatch suppression is the only defense. Since the
review was written, more cancel sites have been added (P7 cancel-at-stall,
`658e19ed4d`) — the finding is if anything broader now.

### 2.4 F5.1 — assignment confirmed; "flags initialized to 0 first" sub-claim refuted

`decoder.isa:2872-2873` and generated `isa_header.py:25951-25954` do
`flags = _cvt[1]` (plain `=`, not `|=`). **But there is no `flags = 0` init in
the body or the generated `execute()`** — the init exists only in `compute()`
(isa_header.py:24807-style). The review's "no bug" conclusion still holds (fresh
assignment, no uninitialized read), but the stated reason is wrong. Worth a
consistency sweep when R2-A/B convention review happens, as the review says.

### 2.5 F1.2 — EXPANDED: the ADR-recording debt is broader than D3

Confirmed: no D3 ADR exists; the only ADR covering fflags OR-accrual is ADR 0007
(D9, which superseded D3). **But the plan-set's D6 decision ("Record: flw
NaN-box, fdiv IEEE-754, FP-CSR aliasing, fflags path") is also unpaid** — grep
across all `superpowers/*/adr/` finds NO ADR for flw NaN-box, fdiv IEEE-754, or
FP-CSR aliasing. Only the "fflags path" is recorded (ADR 0007). So the debt is
**3 ADRs missing, not 1**. Recommend a single follow-up doc commit writing brief
historical ADRs (or a consolidated FP-data-path ADR) for: D3→D9 evolution, flw
NaN-boxing, fdiv IEEE-754 helper policy (exact-Fraction golden model), FP-CSR
aliasing.

### 2.6 Line numbers throughout are stale relative to HEAD

The review cites post-commit line numbers from 2026-08-11; HEAD now reflects
intervening commits (`658e19ed4d` block-test/ma_data fixes, `a4300c1878` rvc
age-guard). Verified examples: Q16 constraint is 2528-2529 (review: 2225-2226);
wb_csr_write wiring is iew_cl.py:401/435 (review: 380/396-410); WB call site is
721-726 (review: 717-722). Substance unaffected.

---

## 3. Findings that needed no correction (all CONFIRMED)

| Ref | Finding | Verification |
|-----|---------|--------------|
| F2.2 | ADR 0007 D9-5 mandated 3 spec amendments; only O3_Control_Spec done | `grep -ci "fflags\|D9"`: O3_Control 2, ReadOperand 0, O3_Execution 0. `git show --stat bdcb75dd93` touches only O3_Control_Spec (+2). |
| F3.1 | ADR 0033 §12 Q15 payload extension not amended | `0033:392` verbatim: "Shift register entry payload: Only `(cluster_id, iq_local_id)` — NO mask." Seqnum field added (`lq_core_cl.py:289, 322`) without amending Q15 or documenting cancel-at-completion. Correct STOP-rule application: this is a spec gap that should have gated implementation. |
| F3.2 | D4 plan-deferral deviation without explicit user re-approval on record | Plan-set D4 section: "Recommended: file as known issue, do NOT fix in this task." `session_log.md` records the analyzer dispatch + commit but **no explicit user-approval line**. status.md:141-142 records "FP feature COMPLETE (2026-08-10)" retroactively. |
| F3.5 | LQCore spec silent on L1/L2 shift speculation | LQCoreCL_SubBlock_Spec.md (634 lines): only "shift" hit is the frag-merge bit-shift formula (line 583). No L1_HIT_LAT/L2_HIT_LAT/fu_early_complete. Mechanism lives only in ADR 0033 §12 + code. |
| F2.3 | VecElem bug fix bundled into D9 commit | `git show bdcb75dd93`: all 3 files touched; diff `-NumPhysVecRegs (256)` → `+NumPhysVecElemRegs (32)`. |
| F2.4 | `fflags_read_1` instantiated but unused | csr_file_cl.py:253-259 creates both ports; iew_cl.py:414-418 wires all 5 RO clusters to read_0 only. |
| F2.5/F3.4 | BGE_DEBUG in production code | **EXPANDED:** 70 occurrences across **18 files** (review listed 7): decode 10, rename 14, fu_pool 13, write_back 9, dispatch 6, commit 6, lq_core 6, iq 3, iew 3, rob 3, int_iq 4, fetch 2, free_list 2, bac 2, read_operand 2, mem_iq 1, o3_control 1, scoreboard 1. All 70 env-gated. Plus a `BGE_DBG` variant at write_back_cl:733. |
| F4.1 | `_sqrt_bits` uses host `math.sqrt` | fp.py:1315 `math.sqrt(fa)`; negative input → default NaN + NV (fp.py:1312-1313), no crash. |
| F4.2 | `_arith2_bits` two-path; no "double is exact" comment | Result bits via host-double round-trip (1237-1255), flags via Fraction (1277-1281); OverflowError handling (1254-1268) + `exp_r == inf_exp` OF check (1272-1275) present. No such comment in fp.py — the only one is in generated isa_header.py:21775-21777. |
| F4.3 | `_frac_norm` single-count | fp.py:1107 `e = bit_length diff`, divides once (1108-1111); fix-up loops at most one step. |
| F5.3 | float→float fcvt sets no NV on sNaN | fp.py:1739-1744 returns canonical qNaN for ANY NaN, `math.isnan` never distinguishes sNaN. IEEE default-NaN propagation, RISC-V §8.4 sNaN→NV violated. |
| F1.4/F1.5 | D8 width Python reflection; TB deferral not HW-realistic | Confirmed as LOW/TB-only; correct at CL level. |

---

## 4. Cross-cutting: the test-status table is consistent

The review's "Test status as of 2026-08-11" matches `status.md`: uf 11/11,
ud 12/12, ui 51/51, um 13/13, uc 1/1, ua 19/19; block tests 0 failures across
29 dirs; 1100-run random-schedule sweep (1090 + 10 lrsc cap-only TIMEOUTs →
PASS @60K). Two notes:

1. **rv64uc-p-rvc "(1) 1/1"** is one test passing across 10 perm-seeds — the
   count is right.
2. **Post-review:** a new rvc deadlock was found and fixed 2026-08-12
   (`a4300c1878`, `sq_head += 1` age-guard) after this review was written. Not
   an error in the review; flagging so the review's "rvc green" is not read as
   the current state without the age-guard fix.

---

## 5. Overall verdict

The review is **accurate and actionable**. All 21 findings verified; zero
refuted. The corrections are: F1.3 is wider than stated (whole compare family)
and execute() is not fully dead; F2.1's §4.4 narrative is stale (D9 already
fixed the pre-D9 hazard — the F2.1 finding itself is the correct post-D9 state);
F3.3 and F2.5 are broader than stated; F1.2 expands to a 3-ADR (not 1) debt.

**Recommended action order:**
1. **HF1 spec/ADR amendment debt** — the substantive work. Amend ReadOperand §1.7
   + O3_Execution §4.1 (F2.2), amend ADR 0033 §12 Q15 for the seqnum payload +
   cancel-at-completion (F3.1), write the missing D6 ADRs (flw NaN-box, fdiv
   IEEE, FP-CSR aliasing) + D3→D9 note (F1.2).
2. **F3.2** — needs a user record: confirm D4 implementation was approved
   (session_log has the dispatch but no explicit approval line); if approved,
   note it in the plan-set + status.md.
3. **HF2 constraint hardening** — the F2.1 rdy guard + ordering constraint and
   the F3.3 U<U constraints for the cancel sites are cheap, unenforced today,
   and the right time to add is before broader FP workloads or RTL conversion.
4. **LOW cleanup** — strip BGE_DEBUG (70 occurrences / 18 files, plus `BGE_DBG`),
   fix the compare-family `execute()` flags init in the generator (F1.3),
   document `_sqrt_bits` as host-float reference (F4.1), add the `_arith2_bits`
   invariant comment (F4.2), track sNaN-NV under R2-A follow-up (F5.3).

None of these block the current 23/23 FP PASS state, matching the review's
conclusion.

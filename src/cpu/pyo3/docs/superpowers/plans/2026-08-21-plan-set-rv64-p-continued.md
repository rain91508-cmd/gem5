# Plan-set 2026-08-21: rv64*-p-* regression cluster — continued analysis

Phase-1 analyzers dispatched 2026-08-21 (team workflow) for auipc, mi-mafetch,
ua-amo, uc-rvc, building on the 2026-08-20 plan-set. Each report is on file at
`<copy>/ANALYZER_REPORT.md`. This is the authoritative grill/implementer input.

## Cross-fix conflicts (read first)

- **`commit_cl.py` is touched by BOTH Problem 1 (illegal-CSR fault on a non-spec
  head) and the pending Problem 2-A (ADR-0016 hist leak, `rob_set_end_of_bb`
  emit) from the prior plan-set.** Sequence: land Problem 1 first (low-risk,
  in-spec), then force-re-copy canonical for 2-A so it starts from the fixed
  commit_cl.py.
- **`per_thread_fetch_cl.py` (Problem 2, auipc) and `fu_pool_cl.py`/`decode_cl.py`
  (Problem 3, rvc) are disjoint** from commit_cl.py and from each other → run in
  parallel.

---

## Problem 1 — rv64mi illegal / ma_fetch [and likely breakpoint]: illegal-CSR trap lost in Commit (CONFIRMED, shared root cause)

### Root cause
`csrwi mnstatus,8` (CSR 0x744) at `0x800000e4` is illegal in rv64gc. FUPool sets
`fault_detect=True, ft=ILLEGAL_INSTRUCTION`; the fault is carried on a NON-SPEC
(not-yet-executed CSR) ROB head. In `commitInsts()` the non-spec release branch
(Step 8, ~commit_cl.py:1223) is an `elif` evaluated BEFORE the §3.6 fault/trap
branch (~commit_cl.py:1264), so the faulted head is released benign (no trap).
Independently confirmed by the mafetch, ua-amo and auipc analyzers (diverge #38;
mepc=0x800000e4, mtval=0x74445073 as Spike shows).

### Affected block(s)
`o3/commit_cl.py` — `commitInsts()` non-spec-release vs fault/trap ordering/guards.

### Proposed mechanism (faithful spec restoration, NOT a design change)
When `head.robhi_fault.fault_valid` is true AND the head is a not-yet-executed
non-spec (CSR/system) head, route to the §3.6 `cpu_trap`/trap-squash path. Concretely:
gate the Step-8 non-spec release with `and not head.robhi_fault.fault_valid`, or
evaluate the fault branch above the non-spec release. Restores
`Commit_Block_Spec.md` §3.2/§3.6/§3.11 precedence: a fault must never be consumed
benignly by the non-spec release.

### Validation set
`rv64mi-p-illegal` → trap at 0x800000e4 then mtvec handler → tohost; `ma_fetch`
same trap before its misaligned-fetch tests; regression `rv64mi-p-*` (15 other),
`rv64si-p-*`, `rv64ui-p-add`. After the fix, re-check ma_fetch's downstream misa.C
wedge (may be Problem 2 / per_thread_fetch).

### Spec/ADR ref + flags
Restores `Commit_Block_Spec.md` §3.2/§3.6/§3.11; prior plan
`2026-08-20-plan-set-rv64-regression-cluster.md` Problem 1.
**None (in-spec).** NOTE: status.md earlier phrased this as "non-spec head never
released → trap branch unreachable"; the mafetch analyzer localizes it more
precisely as branch-ordering in the `elif` chain. Either phrasing → same fix.

---

### Root cause
`per_thread_fetch_cl.py` pre-decode reconciliation control-miss reads the raw
per-cycle FTQ-head `_pending_ftq_predicted_taken` (set once/cycle at ~line 913)
instead of the per-instruction gated `fd_inst_pred_taken` (= `ftq_predicted_taken
and is_exit`). A non-branch, non-exit instruction inside a branch FT block (whose
exit is predicted taken) is wrongly flagged control-miss → resteer + FT-pop +
skipped advance → the same PC refetches forever (auipc wedges at `li gp,2`
@0x80000190). `build_inst` (lines 1567-1568) already gates correctly.

### Affected block(s)
`o3/per_thread_fetch_cl.py` — fetch-loop control-miss / `is_exit` gating.

### Proposed mechanism
Gate the control-miss check by `is_exit` (match `build_inst`'s `pred_taken =
ftq_predicted_taken and is_exit`): only the FT terminal instruction may trigger
control-miss; all others advance to `current_pc = next_pc`. In-spec extension of
`Fetch_Block_Spec.md` §3.4.

### Validation set
`rv64ui-p-auipc` → exit=1 tohost; regression `rv64ui-p-*` (48 others),
`rv64ui-v-add` (bpred arc), Fetch / BPredUnit block tests.

### Spec/ADR ref + flags
`Fetch_Block_Spec.md` §3.4. **FLAG — SPEC-GAP:** §3.4 does not state `pred_taken`
applies only to the exit instruction; recommend documenting the per-exit reading
(already encoded in `build_inst`). Low-risk.

---

## Problem 3 — rv64uc-p-rvc exit=71/73: taken-uncond fall-through not squashed (CONFIRMED, HARD DECISION)

### Root cause
A C.J (`0xa011`) at `0x8000224a` resolves taken with `pred_target == actual_target`
(both 0x8000224e), so FUPool `branch_mispredict (actual != pred)` and Decode §3.3
Case-2 (`actual != pred_pc`) both stay False → no squash/redirect. But the FT is a
straight-line `is_branch=False` block that also fetched the younger fall-through
`0x8000224c = j <fail>`; that wrong-path instruction is never squashed and commits
→ fail (exit=71; exit=73 on default seed).

### Affected block(s)
`o3/fu_pool_cl.py` (taken-uncond redirect / branch_mispredict), `o3/decode_cl.py`
(early-mispredict / end_of_bb), uses ADR-0016 `end_of_bb` discriminator.

### Proposed mechanism (HARD DECISION — choose at grill)
- **(A) FUPool redirect:** when a taken unconditional branch's FT was not already
  ended at that branch, always redirect to `actual_target` + squash the younger
  in-flight fall-through, even if `pred == actual`. Most complete; touches FUPool
  redirect policy.
- **(B) Decode end_of_bb:** when a C.J/uncond sits inside an `is_branch=False` FT,
  mark `fd_inst_end_of_bb` + issue the decode redirect to `actual_target` even if
  `actual == pred_pc`, flushing the younger fall-through at decode (matches ADR-0016).
- Respect the spec'd benign fixtures: NOP elimination (`c.nop` need not commit) and
  `csrwi mnstatus` execution.
- **Recommend (A) or (B)**; both implement the same missing rule.

### Validation set
`rv64uc-p-rvc` → exit=1; `rv64uc-p-*` family; no regression on `rv64ui/uf/ud`,
`rv64mi-p-ma_fetch` (misaligned-fetch guard at fu_pool_cl.py:915 untouched);
FUPool / Decode block tests.

### Spec/ADR ref + flags
`Decode_Block_Spec.md` §3.3, `FUPool_Block_Spec.md` §3.4, ADR 0015 (uncond
resteer) + ADR 0016 (end_of_bb). **3 FLAGS — SPEC-GAP** (all the same missing rule:
taken uncond whose correctly-predicted target coincides with pred must still flush
its fetched fall-through) **+ FLAG — HARD-DECISION** (A vs B). Prior plans:
2026-08-07/08/12 C-extension.

---

## Problem 4 — rv64ua AMO cluster: NOT REPRODUCIBLE (resolved by re-verification)

### Root cause / finding
All 13 "TIMEOUT" AMOs PASS at HEAD (19/19 @60K; `lrsc` the sole 20K-cap
known-slow, needs ~53.8K, PASSes @60K). The 13-AMO figure was a stale
status-board artifact. **No AMO code change proposed.** The only real defect the
gold trace surfaces is the illegal-CSR benign-commit = Problem 1 (out of AMO scope).

### Action
Correct `status.md` (rv64ua 19/19 @60K, 18/19 @20K, lrsc cap-only); route the
illegal-CSR issue through Problem 1.

---

## Pending from prior plan-set (NOT re-analyzed this session; reasonably grill separately)

### Problem 2-A — ADR-0016 hist over-hold leak (rv64ui-p-fence_i)
Per-row free predicate = design change (spec-gap). Covered in
`2026-08-20-plan-set-rv64-regression-cluster.md` §2-A. Needs its own grill before
implement (per-row free predicate; HW-unfriendly guard risk flagged). Sequence
after Problem 1 (shares commit_cl.py).

---

## Recommended sequencing (for grill)

1. **P1 (commit_cl.py illegal-CSR fault)** — single, low-risk, in-spec; common
   cause of the rv64mi cluster; also de-conflicts commit_cl.py with 2-A.
2. **Problem 4** — doc-only (fix status.md); can be done immediately.
3. **Problem 2 (auipc, per_thread_fetch)** — in-spec, low-risk, parallel-safe.
4. **Problem 3 (rvc)** — after grill chooses A vs B.
5. **Problem 2-A (fence_i hist leak)** — separate grill for the per-row redesign.
## Problem 2 — rv64ui-p-auipc wedge: fetch control-miss livelock (CONFIRMED)
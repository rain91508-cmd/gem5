# ADR 0044: Atomic pre-commit pool gate for predict (check-all-before-any, lazy 1:1) + RAW SM→`bac.up_tick` ordering edges

- **Status:** Accepted (2026-09-15, user decision)
- **Supersedes:** nothing. **Closes the orphan-pool spec gap** left by
  `12501da8cb` (the lazy-successor redesign dropped ADR-0023's eager 2-alloc
  predict but inherited the partial-alloc window: cpred-lookup allocates its ck
  *before* `hist_alloc` runs, so a later hist-side refusal/truncation race can
  orphan the already-allocated ck) and **revives the never-landed bclri-era
  gate** as a permanent design point under the lazy 1:1 budget.
- **Extends / restores:** ADR-0014 (1:1 hist↔ck; "a checkpoint with no owner
  exhausts the pool" — here the owner is lost when hist never lands),
  ADR-0023 / ADR-0042 / ADR-0043 (lazy successor / train≡lookup index — the
  gate is per-path-need, not eager-2), ADR-0004 (pending-buffer-all: the
  pre-check consults `_count_free_available`, i.e. the pending-buffer state).
- **Related:** plan-set `2026-09-15-plan-set-v-lb-timeout.md` (problem
  `v-lb-timeout`), BPredUnit_Block_Spec §1.1 (`bpu_hist_full`) + §3.1
  (`predict()` pseudo-code), bclri precedent constraints `o3_core_cl.py:405–427`.

## Context

`rv64ui-v-lb` TIMEOUTs on the Sv39 (v-) suite at perm `832989866` (the CI seed);
perms 0–9 and `rv64ui-p-lb` pass. Phase-1 analyzer (watcher, zero model edits):
at the freeze `hist=19/64, ck=0free/64, ftq=0, fetch=FtqWait, bac=Running` —
the **cpred checkpoint pool is pinned full** while hist is fine. An orphan
ratchet (`ck rows no live hist row claims`) grows monotonically 1→47 in ~19K
cycles. Chain: pinned ckpt pool → `cpred_lookup_req.rdy()` False at the predict
entry gate → every predict returns `(resp_valid=0, bpu_hist_full=1)` → BAC takes
its spec-correct "BPU could not predict → no FTQ insert" stall → FTQ drains →
Fetch parks in `FtqWait` forever. Not a wrong-value bug: Spike passes v-lb
(tohost=1); the model just never reaches the pass path.

Greedy-min schedule bisection (69 candidates → 1) found a *sufficient* pin:
`U(chkpt.up_process) < U(lsq.up_bc_contribute)` flips TIMEOUT→PASS. But the user
requested a RAW-dependency audit before landing any constraint (the project's
Trap-#17/#18/#20 discipline: a bisection winner is empirically sufficient, not
data-flow justified). Static audit result:

- `up_bc_contribute` (`lsq_parent_cl.py:2439–2448`) reads **no** BPU SM state —
  it reads only `state_free_lq/sq_entries` / `state_has_stores_to_wb`. The
  bisection-winner edge works only *transitively* (bc_contribute →
  aggregate_bc → backward_bus pins a global tie-break), i.e. it is a cosmetic
  determinism pin, not a RAW edge. **Reject it** — a tree already carrying a
  known "dead edges" cleanup issue should not knowingly add new ones.
- The **real** same-cycle reader of the SMs' fresh `_next_*` (which
  `_compute_next` in `up_process` writes) is the **predict entry gate itself**,
  inlined in `bac.up_tick` → `bpu._predict`: `hist_is_full()` and
  `cpred_lookup_req.rdy()` = `not chkpt.is_full()`, and the allocs, all read
  `_find_free()` → `_next_free_head` (`storage_manager_cl.py:370–385`). A block
  that reads those must run **after** the SM's `up_process`, else it sees last
  cycle's `_next_*`. That is a genuine RAW edge and the legitimate ordering fix.
- The release side of the same SMs was **already** RAW-constrained
  (`U(chkpt|hist_buf.up_process) < U(up_bpu_comb)`, `bpred_unit_cl.py:1054–1055`).

Empirical A/B/C on the copy confirmed the RAW-true set passes the full battery
(v-lb@832989866 + perms 0–2 + nondet×2 + **0 orphan-ratchets** + bclri/v-and/
p-lb screen); the cosmetic pin passes too but is data-flow-unsupported.

## Decision

Two parts, both required for full liveness closure:

### Part 1 — RAW-true ordering edges (`o3_core_cl.py`)

Pin every BPU checkpoint/history StorageManager's `up_process` (its
`_compute_next`) BEFORE the consumer that reads its fresh `_next_*` — the
predict gate inside `bac.up_tick`:

```python
U(s.frontend.bac.bpu.cpred.chkpt.up_process)     < U(s.frontend.bac.up_tick),
U(s.frontend.bac.bpu.hist_buf.up_process)        < U(s.frontend.bac.up_tick),
U(s.frontend.bac.bpu.ras.ckpt_sram.up_process)   < U(s.frontend.bac.up_tick),
U(s.frontend.bac.bpu.ipred.ckpt_sram.up_process) < U(s.frontend.bac.up_tick),
```

(Real SM attribute paths verified: GshareCL→`.chkpt`, BPredUnitCL→`.hist_buf`,
RASCL→`.ckpt_sram`, SimpleIndirectPredictorCL→`.ckpt_sram`.) Do NOT reuse the
bisection winner. HW-justified: a real predictor's pool-free-list "available"
flag is combinational from the committed row state, so the predict gate
inherently sees the fresh count — the edge pins the CL model to that hardware
truth. Cycle-free (verified; no `UpblkCyclicError`).

### Part 2 — atomic pre-commit pool gate (`bpred_unit_cl.py::_predict`)

Before issuing **any** allocation in `_predict`, prove the whole per-path need
can be covered by **all** pools it will touch (free-available rows AND the
per-cycle `cfg_max_allocs` pending buffer), then reject the **entire** predict
with `(resp_valid=0, bpu_hist_full=1)` if any pool cannot cover. Per-path need
under lazy 1:1: **1 hist row + 1 applicable ck** (cpred always on a BTB-hit;
RAS ck only on a call, iPred ck only on an indirect — an over-approximation
that never under-counts). This is exactly the never-landed `_sm_can_cover` +
`_bpred_atomic_pool_gate` design, re-derived for the lazy model, and it gives
`StorageManager._count_free_available` (`storage_manager_cl.py:422`, landed
with zero callers) its intended reader.

Consequence: the mid-predict "pool-full backpressure" clause in spec §3.1 that
let a predict allocate a ck and *then* discover hist had no row is replaced.
After the pre-commit gate proves cover, the `hist_alloc` `RuntimeError` path is
structurally unreachable within a covered predict → it becomes a
should-never-fire assert, not a legal backpressure return that orphans the ck.

## Rejected alternatives

- **Part 1 cosmetic pin alone / ∪ RAW set (the exact bisection winner)**:
  empirically sufficient but no dataflow behind it → knowingly-add a dead edge
  to a tree cleaning up dead edges. Rejected for the RAW-true subset.
- **Part 2 as post-failure rollback** (on hist `RuntimeError`, explicitly free
  the already-allocated ck): smaller diff, but dealloc-of-a-pending-alloc is the
  mid-cycle pattern ADR-0004 exists to avoid, and every future early-return
  between lookup and hist_alloc must remember the rollback — re-openable by the
  next refactor. Rejected for check-all-before-any.
- **Raise the hist/ckpt SM capacity**: masks the leak, does not restore 1:1.
  Rejected (same reasoning as the bclri alloc-cap decision).
- **No doc change**: Part 2 reverses a spec-legal path (the §3.1 LATER-allocation
  backpressure), so it must be spec-amended before code (spec-first iron rule).

## Consequences

- BPredUnit spec §1.1 + §3.1 amended to the atomic pre-commit contract.
- `_count_free_available` gains a caller; its docstring's promise is kept.
- A rejected predict leaves zero orphans regardless of schedule → Part 1's
  edge is now an ordering-hygiene guarantee, not the sole liveness defense.
- The bclri-era "dead marker-block edge" precedent (`up_fu_early_complete <
  up_bc_contribute` ×5, where early_complete is a literal `pass`) is flagged
  for a separate future constraint-audit round (Open Issue), not touched here.

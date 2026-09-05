# Plan-Set: BTB install→visibility 1-cycle fix (missing same-cycle constraint)

**Date:** 2026-09-05
**Status:** AUTHORIZED by user (2026-09-05, "add the missing constraints and test if it works")
**Source analysis:** session_log.md 2026-09-05 entry; analyzer on copy
`sa-btb-vis-latency-pymtl3` (env-gated diagnostics `PYO3_BTB_VIS_DEBUG` retained in the copy).
**Working copy (shared analyzer/implementer):** `src/cpu/pyo3/sa-btb-vis-latency-pymtl3/`
**Merge surface:** `src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py` (fix-only; diagnostics stay behind)

## Problem P1 — BTB install→visibility latency is 2 cycles (intended 1)

### Finding (measured)
- Install (`btb_update_req` → `BTBCL._pending_update` set in `up_bpu_comb`) becomes
  visible to `BTBCL._access` 2 cycles later, min=typ=max, 54/54 events, deterministic.
- The N+1 post-redirect fetch-time re-scan of the just-installed PC misses 36/36
  (systematic race); first real hit is at the next fetch of that PC (tight self-loop:
  6 cyc; 2-inst loop-back: 39 cyc). Straight-line bge: 38 installs, zero hits ever.
- Root cause: `bpred_unit_cl.py:856/857/875` give cpred/RAS/ipred the same-cycle edge
  `U(up_bpu_comb) < U(s.<sub>.up_process)`; BTB alone has none. The method-level
  `U(up_bpu_comb) < M(s.btb_update_req)` (:848) does not compose across btb_cl's
  internal `M(s.update_req) < U(up_process)` forwarder, so `up_bpu_comb`'s buffering
  call may run after BTB's `up_process` dispatch in the same tick → pending applies
  one tick late.

### Mechanism (authorized — implement ONCE)
**Invariant:** an entry installed via `btb_update_req` during cycle N's update phase is
visible to every `access_req` for that PC from cycle N+1 onward, independent of the
relative schedule order of `up_bpu_comb` and BTB `up_process`.

**Change:** add the missing same-cycle ordering edge in `BPredUnitCL`'s constraint list,
mirroring :856-857:

```
U(up_bpu_comb) < U(s.btb.up_process)
```

Placement: in the "Explicit cross-component ordering" constraint group, immediately
after `U(up_bpu_comb) < U(s.ras.up_process)`. That is the ENTIRE fix.

**Expected effect:** pending applies in cycle N → `up_btb` commits to `_state_entries`
at the N→N+1 edge → the N+1 fetch-time re-scan HITS. Install→visibility = 1 cycle.

### Validation (all in the copy, via WSL — see implementer prompt for commands)
1. **Elaboration:** the model must elaborate without `UpblkCyclicError`. If a cycle
   forms, STOP — that is a plan gap (do NOT switch to the `_access` read-your-install
   forward without re-grill).
2. **Mechanism effect (discriminators, diagnostics on):** `rv64ui-p-bge` and the
   tight-loop ELF with `PYO3_BTB_VIS_DEBUG=1` must show `APPLY_NEXT` in the SAME cycle
   as `BUF_UPDATE` and the N+1 `ACCESS` hitting. End-to-end: tight-loop first-hit 6→2-3
   cyc; blt loop-back 39→~2 cyc.
3. **Behavior/correctness:** rv64ui-p spread (bge, beq, add, sw, jal, + neighbors) all
   PASS with correct tohost. Cycle counts MAY change (fewer race-miss squashes) — that
   is the intended behavior change; record before/after. No test may newly FAIL/TIMEOUT.
4. **Regression:** BPred/Fetch/FrontEnd block tests pass; ziccid-family and any pinned
   per-test perm-seed conventions followed per existing test infra.

### Cross-fix conflicts
None — single problem, single file (`bpred_unit_cl.py` constraint list). No other plan
touches this file in this session.

### Flags carried from analysis
- SPEC GAP (separate follow-up, NOT in this plan): BPredUnit_Block_Spec §3.6/§4.x must
  state install→visibility timing.
- Config hazard (separate follow-up, NOT in this plan): `cfg_updateBTBAtSquash=True`
  construct default vs `params.py:119 UpdateBTBAtSquash=False`.

## Revision round 2 (2026-09-06) — in-spec: SAME edge, root cause found, acceptance metric corrected

Analyzer round 2 (on copy `sa-btb-vis2-pymtl3`, baseline `4ba814d650`) established:

1. **True root cause of the 2-cycle visibility:** the pre-existing M-form edge
   `U(up_bpu_comb) < M(s.btb_update_req)` (bpred_unit_cl.py, now :871) is **dead scheduling code**:
   pymtl3's GenDAGPass propagates `M(m)` edges only through method calls visible in each block's own
   AST (`all_upblk_calls`), and `s.btb_update_req` is invoked only inside construct-local helpers
   (`_do_update_step`, `_do_squash`, `_do_placeholder_alloc`) — so NO edge was ever generated. Every
   schedule layout drains btb `up_process` before `up_bpu_comb` buffers → installs land in
   `_next_entries` one tick late.
2. **The "layout fragility" verdict from round 1 was a metric artifact, not a property of the fix:**
   with the explicit `U(up_bpu_comb) < U(s.btb.up_process)` edge present, `PYO3_BTB_VIS_DEBUG`
   counters show **delayed_apply=0 and access_hit_false=0 across det=0 AND all 10
   PYMTL3_SCHED_PERM_SEED schedules** — 1-cycle visibility in every layout. The copy-vs-canonical
   bge cycle/squash differences (2731/24 vs 2331/51) are the det=0 `id()` coin-flip (path-dependent:
   byte-identical code gives canonical 2680/22 vs copy 2330/45) plus a commit/backward-bus cadence
   race (fast vs slow regime) — unrelated to BTB. The earlier canonical merge was therefore probably
   effective all along; it was reverted on a polluted acceptance metric.

### Revised mechanism (AUTHORIZED as in-spec: same mechanism, understood + proven)
Unchanged: add `U(up_bpu_comb) < U(s.btb.up_process)` as a first-class sibling of the cpred (:879)
and ras (:880) edges, with a comment naming the helper-call-invisibility reason. Copy
`sa-btb-vis2-pymtl3` already carries the proven edge (+comment) and the ported diagnostics.
The N→N+1 half of the invariant is guaranteed by the @update_ff register boundary; the edge supplies
the same-cycle buffering order. Explicit U<U edges enter `top._dag.all_constraints` directly,
bypassing the AST call-recording hole — hence layout-robust.

### Acceptance metric (CORRECTED — supersedes the round-1 validation criteria)
- PRIMARY: `PYO3_BTB_VIS_DEBUG` counters — `delayed_apply=0` and `access_hit_false=0` for ALL
  installs, under det=0 AND PYMTL3_SCHED_PERM_SEED 0-9.
- Functional: rv64ui-p spread 8/8 PASS (bge, beq, add, sw, jal, bne, lw, auipc); BPredUnit block
  suite (96 tests); loop-ELF discriminator (self-loop first-hit 6→1 cyc).
- **DO NOT gate on cycle counts or `cpred mispred squash`** — both are polluted by the det=0
  id() coin-flip and the commit-cadence race (flagged for a future round).
- Canonical verification: structural (the edge must appear in canonical's derived schedule, e.g.
  dump_sched_hq) + functional tests + the copy-side across-regime BTBVIS proof. Canonical has no
  diagnostics and must not get any.

### Deferred companion items (NOT in this change; separate decisions)
1. Four M-form edges whose methods are helper-only-called (`cpred.update_hist_req`,
   `cpred.train_req`, `cpred.squash_to_req`, `btb_update_req`) are equally dead — annotate or
   remove (hard decision: PendingVarCheckPass baseline references them) → future grill.
2. TRAPS.md candidate: "M(m) edges are silently dead when m is called only through construct-local
   helpers — GenDAGPass expands helper reads/writes but not calls."
3. Commit/backward-bus cadence race (fast 9,10,11,12.. vs slow 9,0,10,0,11,0.. regime) — root cause
   of the det=0 bimodality pollution; future analyzer round (likely Task-2 adjacent).
4. Spec gap stands: BPredUnit_Block_Spec §3.6 "BTB is updated immediately so subsequent predictions
   for this PC hit" is unqualified — should state the invariant + the guaranteeing edge. (The
   remote 3.4/3.5.3 update `10d1d00775` does not touch this.)

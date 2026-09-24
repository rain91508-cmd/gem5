# Plan-set: I1 schedule fix (edge 2), I1 checker, §1.5 pulses — 2026-09-24

**Status: APPROVED by the user at the grill (2026-09-24): the §4.6 amendment
is applied (edge 2 normative); implement P1→P2→P3 in that order.**

Inputs:
- Analyzer report on `rv64ui-v-beq` (copy `src/cpu/pyo3/sa-mispred-verify-pymtl3`,
  logs `/tmp/mispred_run4.{log,err}`; inherited env-gated diagnostics
  `MISPRED_DIAG`, `I1_TRAIN_DIAG`, `MISPRED_TRACE_KEYS/PCS`, control
  `I1_PROBE_CONSTRAINT`).
- Spec (authoritative, amended today): `BPredUnit_CL_v2_Block_Spec.md`
  §0 I1-observable, §1.5 i1 predicate, §4.6 naming disambiguation + parent
  edge 2, §6 composition-order-sweep anchor.
- Perf-counter re-point already merged in the worktree (unstaged):
  `o3/perf_counters.py` + TB `get_perf[...]` sources.

## Cross-fix conflict section

All three problems touch **`pymtl3/o3/bpred_unit_v2_cl.py`**; P2 additionally
the i1 increment site inside the same predict path P1 changes the schedule of.
Merge order is therefore STRICTLY **P1 → P2 → P3**; P3's TB/registry edit also
touches `o3_testbench/o3_core_bare_metal_tb_cl.py` + `o3/perf_counters.py`
(already modified this session — stage on top, never revert). P2 and P3 may
re-copy canonical **after** the prior merge (`make_pymtl3_copy.sh --force`).

## P1 — i1-schedule-edge (the defect fix)

- **Root cause** — cPred's register-drain pass (`cpred.up_process`) is placed
  by the composition BEFORE `bac.up_tick`/`bpu.up_process`; nothing orders it
  after its producer. The corrective's `set_ghr_req(g')` issued at S is
  drained at S+1 → `_state_ghr` shows `g'` only at S+2, while the ANB
  entry-alloc at S+1 reads `_state_ghr` (`gshare_v2_cl.py:341` curr_ghr) and
  stores a stale H₀. The existing `M(cpred.set_ghr) < U(cpred.up_process)`
  edges do not transitively force caller-before-drain.
- **Evidence** — 239/888 correctives trained a different counter cell than
  they looked up (first: pc `0x8000294c`, predict idx 2604 vs train idx 2668);
  control edge flips all violations to 0 with type-1 888→153, cycles
  35220→15508, PASS, identical mem ops. §4.6 "Edge 2" now records these.
- **Affected blocks/functions** — `BPredUnitV2CL` constraint section only
  (`bpred_unit_v2_cl.py`, the `add_constraints` block at :1862; the control's
  env-gated line is at :1873-1874). No behavioral code changes.
- **Mechanism (functional spec)** — make the control edge unconditional:
  `U(bpu.up_process) < U(cPred.up_process)` added in the BPU's own
  `add_constraints` (BPU is cPred's parent — §4.6 Edge 2 names this site).
  Strip the `I1_PROBE_CONSTRAINT` gate and all diagnostic `add_constraints`
  residue at merge. Watch for `UpblkCyclicError` (traps #14/#16/#17): the
  control run proves the graph stays acyclic.
- **Repro + validation** — target: `rv64ui-v-beq` PASS, cycles ≈15.5K (clean
  tree, `MISPRED_DIAG` off); with `I1_TRAIN_DIAG=1` on the pre-strip copy:
  0 IDX-MISMATCH. Regression: `rv64ui-p` 48-suite (48/48 expected), block
  suites BPredUnitV2/BACV2/FTQ/Fetch/Decode green, §6 sweep: ≥5 perm seeds →
  identical cycle counts.
- **Spec ref** — §4.6 Edge 2, §4.1/§4.4/I3 timings it restores. No spec gap.

## P2 — i1-checker (make I1 observable)

- **Root cause** — `i1_violation` fires only when the row's ckpt pointer is
  dangling ("ckpt gone"), never on value inequality; it read 0 through the
  entire P1 defect window (§0's 2026-09-24 note; §1.5 now forbids
  existence-only implementations).
- **Evidence** — analyzer ran with the checker armed: 239 violations while
  `get_perf()["i1_violation"] == 0`.
- **Affected blocks/functions** — `BPredUnitV2CL._predict_ft` lookup path
  (the increment site is `~:1474`; the row + `curr_ghr` are both already in
  hand at every predict).
- **Mechanism** — at every non-reject `predict_ft` with a live row: fire
  `_next_i1_violation += 1` when `chkpt_ghr_at(row.ckpt_idx) != curr_ghr(tid)`.
  Keep the existing dangling case (subsumed or additive — must not weaken).
  Non-vacuity is REQUIRED by §0/§1.5: a test that temporarily removes P1's
  edge (sub-agent copy) must see the counter > 0 on `rv64ui-v-beq`; with P1,
  it must read 0 on v-beq and the p-suite. Acceptance in `--fv-strict` style:
  non-zero fails the run (mirror `release_accounting_mismatch` posture).
- **Repro + validation** — v-beq `i1_violation==0`; constructed-violation
  test passes; BPredUnitV2 suite green; cl_checker-clean.
- **Spec ref** — §0 I1 (observable), §1.5, R15 no-fallback posture.
  Dependency: merge only after P1 (else it fires on the old schedule by
  design).

## P3 — sec1.5-pulses (observability)

- **Gap** — §1.5 names `mispred_squash` and `btb_window_hit`; v2 implements
  neither (this session's numbers required diagnostics to produce them).
- **Affected blocks/functions** — `BPredUnitV2CL._do_squash` (type-1 accepted
  → `mispred_squash += 1`, count ISSUED correctives at rdy-accept, not at
  BAC-signal time — the merge/retry rule BAC §3.2 makes the honest anchor);
  `BTB_v2.window_req` resp path (`btb_window_hit += 1` when `count > 0`);
  `get_perf()` dict; `o3/perf_counters.py` REGISTRY; TB
  `_PERF_COUNTER_SOURCES` (`get_perf[...]` pattern exists).
- **Mechanism** — two plain counters, §1.5 semantics, no per-class split
  (per-class breakdown stays diagnostic — the analyzer's
  `mispred_diag.py` proves the method if ever needed again).
- **Repro + validation** — v-beq: `mispred_squash ≈ 153 + (post-P1 residual)`,
  `btb_window_hit > 0`; no cycle delta vs P1 (counters are read-only).
- **Open item for the user (NOT blocking P1/P2)** — `ft_member_hist` (§1.5
  histogram, §7 acceptance axis): implement now or record Deferred in §9?
  Recommend: defer, separate plan.

## Stop rules for implementers

No mechanism iteration — a plan gap (edge rejected by the scheduler, checker
fires post-P1, pulse placement ambiguous under R9 merge) is REPORTED, not
worked around. Budget 10 cycles, then "stuck".

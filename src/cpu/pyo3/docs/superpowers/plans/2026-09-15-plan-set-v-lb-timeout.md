# Plan-set — `rv64ui-v-lb` TIMEOUT (name: `v-lb-timeout`)

Date: 2026-09-15 · Source report: pyo3-ci @ `6d98dbae71` (FAIL 3/2672) · Phase 1 analyzer report synthesized by main agent.

## Symptom

`rv64ui-v-lb` (Sv39 virtual-memory signed-byte load) TIMEOUTs at 60K cycles on
perm `832989866` (the CI seed) and default det; **passes at perms 0–9 @27631**.
Every neighbor passes unconditionally: `rv64ui-p-lb`, `v-lbu`@27631, `v-lh`@27597,
`v-lw`@27596, `v-ld`@27308, `v-ld_st`, `v-sb`. So the failure is
**schedule-dependent liveness**, not a wrong-value bug and not ELF-specific
(signed-byte-LOAD just happens to be the workload whose branch density + perm
interaction drains the pool).

**Not a wrong-value failure**: Spike `rv64ui-v-lb` PASSES (tohost=`1` at
`0xffffffffffe02284`; the trailing `0xe02288 j 0` self-loop is normal
pass-termination, verified by main agent against `p-lb`). The model never
reaches the pass path — it stalls. (Corrects analyzer's "FAIL terminates at
test 17" misread.)

## Root cause (analyzer, evidence-backed)

**Schedule-dependent leak of the BPU cpred **checkpoint** pool → frontend starvation.**

Freeze state at the hang (host-side watcher, zero model edits):
`hist=19/64  ck=0free/64  ftq=0  fetch=FtqWait  bac=Running@0xffffffffffe02124`.
The **hist pool is fine; the ckpt pool is pinned full.** Orphan ratchet
(`cs - claim`, ck rows no live hist row claims) grows monotonically
1→47 in ~19K cycles; each growth event is a squash/commit cycle that frees a
hist row **without the paired ck truncate**, because the commit-walk release
(`lsq::up_bc_contribute`) read the cpred-chkpt SM's `_state` one cycle stale
relative to the SM's own `up_process` (`_compute_next`, pending-buffer commit).

Deadlock chain: ckpt pool pinned → `s.cpred_lookup_req.rdy()` is False at the
predict entry gate (`bpred_unit_cl.py:1142`, rdy = `not chkpt.is_full()`) →
every predict returns `BPUPredictResp(valid=False, bpu_hist_full=True)` →
BAC takes its spec-exact "BPU could not predict → no FTQ insert" stall
(`bac_cl.py:~921–936` break) → FTQ drains to 0 → Fetch parks in `FtqWait`
forever. BAC is the **victim, not the culprit** (its stall is spec-correct).

**Signature match**: same family as bclri-alloc residual (missing `U<U` edges
around pool release, fixed in `o3_core_cl.py`) and P2 (pool-full → BAC
backpressure). Precedent constraint block: `o3_core_cl.py:405–427` (the 5
`up_fu_early_complete < up_bc_contribute` edges).

## Cross-fix conflict check

Single problem this round. Touched files: `o3_core_cl.py` (constraints) and —
if Part 2 is authorized — `bpred_unit_cl.py::_predict`. No other active plan-set
targets `o3_core_cl.py` scheduling right now; `o3_core_cl.py:405–427` is the
merge anchor (add alongside, mirror the comment style). **Low conflict risk.**

## G2 — RAW verification result (static verifier, 2026-09-15) — **plan-gap trigger**

The static RAW audit (user-requested) **contradicts the analyzer's root-cause
narrative** and the plan's Part-1 edge:

- `StorageManagerCL.up_process` = `_compute_next()`; the LIVE accessors
  (`is_full`, `head/tail/count`, `find_oldest_bpu_anchor`,
  `_count_free_available`, alloc-path `_find_free`) read `_next_*`. So any
  block calling them must run AFTER that SM's `up_process` — that's the true
  RAW criterion.
- **`lsq::up_bc_contribute` calls NO BPU-SM accessor** (reads only
  `state_free_lq/sq_entries`, `state_has_stores_to_wb`). The "bc_contribute
  read the cpred-chkpt SM stale" story is FALSE against code. The bisection
  winner edge is a **cosmetic tie-break** that works transitively via the
  bc-contribute→aggregate-bc→backward-bus chain (Trap #16/#18 signature:
  greedy-min bisection finds a *sufficient perm-fixer*, not a *justified* one).
- The **real same-cycle readers** of the SMs' fresh `_next_*`:
  (1) the predict entry gate + allocs, inlined in `bac.up_tick` → `bpu._predict`
  (`hist_is_full()`, `cpred_lookup_req.rdy()` = `not chkpt.is_full()`, then the
  allocs); (2) the release path inside `up_bpu_comb` — **already**
  RAW-constrained in bpred_unit_cl.py:1054–1055
  (`U(chkpt.up_process|hist_buf.up_process) < U(up_bpu_comb)`).
- **The bclri precedent itself is a weak template**: `up_fu_early_complete` is
  a literal `pass` marker block, so those ×5 edges are "order a dead node"
  tie-breaks too. Do not launder that shape into the BPU.
- Recommended RAW-true replacement set:
  `U(chkpt | hist_buf | ras-ckpt | ipred-ckpt .up_process) < U(s.frontend.bac.up_tick)`
  (cycle-free per analysis; also gives Part 2's pre-check its natural ordering).

**Consequence**: Part 1 as written is being re-tested empirically (agent
`vlb-edge-abtest`, 2026-09-15): Exp A = RAW-true set, Exp B = bisection winner
(parity control), Exp C = A∪B; battery = v-lb@832989866 + perms 0–2 + nondet×2
+ orphan-ratchet@perm + bclri/v-and/p-lb screen. **Per the SKILL plan-revision
loop this is an in-spec revision of Part 1 (same mechanism class: pin SM→
consumer order); whichever set lands, the bisection-winner edge, if kept, is
annotated determinism-only, not RAW.** The Part-2 mechanism is unaffected —
arguably strengthened: the real gate reader is `bac.up_tick`, so a pre-check
that consults `_count_free_available` needs the SMs fresh-ordered before the
predict, which is exactly what the RAW-true set provides.

## G3 — empirical A/B/C verdict (agent `vlb-edge-abtest`, 2026-09-15) + final Part-1 set

Baseline reproduced on copy (TIMEOUT@60K @832989866; ratchet 1→47; ck 64/64).
All three arms ran the full battery (v-lb@832989866, perms 0/1/2, det-off ×2,
orphan-ratchet run, bclri@711016624 / v-and@0 / p-lb screen):

| arm | v-lb@832989866 | perms 0–2 | det-off ×2 | orphan ratchet | screen |
|---|---|---|---|---|---|
| A — 4 RAW edges `<SM>.up_process < bac.up_tick` | PASS@27631 | PASS | PASS | **0 ratchets**, HALTED exit 1 | all PASS |
| B — bisection winner (cosmetic) | PASS@27631 | PASS | PASS | 0 ratchets | identical |
| C — A∪B | PASS@27631 | PASS | PASS | 0 ratchets | identical |

Decomposition: each A edge alone also fixes it — all sets are sufficient pins
on the same shared predict gate; the discriminator is data-flow justification.
**User decision (2026-09-15): land A alone; drop B.** Real SM attribute paths
verified: `cpred.chkpt`, `hist_buf`, `ras.ckpt_sram`, `ipred.ckpt_sram`.

## G4 — doc form (user decision): spec §1.1/§3.1 amendment + ADR → **DONE 2026-09-15**

- **ADR-0044** `docs/superpowers/o3_core/adr/0044-atomic-pool-gate-and-raw-sm-edges.md`
  (Accepted): Part-1 RAW edges + Part-2 atomic pre-commit gate as permanent
  design point; rejected alternatives documented (cosmetic pin, rollback,
  cap-raise). Spec-gap flag from Phase 1 resolved.
- **BPredUnit_Block_Spec** §1.1 `bpu_hist_full` row + §3.1 Phase-0 pseudo-code
  amended to the atomic pre-commit contract (replaces the 2026-09-13/14
  mid-predict backpressure clauses; hist_alloc RuntimeError becomes
  should-never-fire assert). **The implementer codes TO THIS spec text.**

## Grill decisions (2026-09-15, user-confirmed)

- **G1 scope = Part 1 + Part 2** (both). Confirmed.
- **bclri gate fate (user Q)**: the bclri-era atomic gate was NOT replaced by
  lazy — it was an unfinished merge. Verified by main agent: `_sm_can_cover` /
  `_bpred_atomic_pool_gate` are absent from every committed tree (all history,
  `-S`); only the orphaned helper `_count_free_available` landed. The gate's
  per-path need (cold=2hist+2ck) is stale under lazy 1:1 (1 hist + 1 ck).
- **Part 2 shape = pre-check both pools** (not rollback). Before
  `cpred_lookup_req`, count free-available in BOTH pools against the path's
  lazy need; reject the whole predict via `bpu_hist_full` if either can't
  cover. Gives `_count_free_available` its intended caller. Permanent design
  point → spec §5.2.1 amendment (resolves the spec-gap flag).
- **Part 1 breadth = symmetric bundle, gated on RAW verification (G2, agent
  running)**: user asked to confirm each edge aligns with a real same-cycle
  RAW dependency (write→read into the SM's `_next_*`) — cosmetic/determinism
  edges are to be dropped or annotated, not silently added.
- **Merge order**: single implementer, one problem; canonical `git diff HEAD`
  surface = o3_core_cl.py (constraints), bpred_unit_cl.py (gate),
  storage_manager_cl.py (caller wiring, no SM change), spec §5.2.1 + CONTEXT.

## Proposed mechanism — functional spec

Restore invariant: **no legal same-cycle schedule may let the commit-walk
release read a stale ckpt-SM pending state, and no predict may commit its
cpred-lookup ck alloc while its hist-row outcome is still unresolved.** Two
parts:

### Part 1 — schedule discipline (analyzer-confirmed, minimal set = 1)

Add in `o3_core_cl.py`, mirroring the bclri precedent block + comment style:

```
U( s.frontend.bac.bpu.cpred.chkpt.up_process ) < U( s.iew.lsq.up_bc_contribute )
```

Greedy-min bisection (69 candidates → 1) shows this single edge flips
perm 832989866 TIMEOUT→PASS@27660 and PASS under default det schedule. Sibling
single edges (chkpt.up_process < up_aggregate_bc / control.up_backward_bus /
decode.up_dispatch / fetch.up_dispatch / bac.up_tick) each *also* fix it
individually — the passing consensus is "order the ckpt SM's `_compute_next`
against the backward-bus / dispatch / predict-gate consumers."

**Open grill decision (G1)**: land the single minimal edge, or the
defensive symmetric bundle (also `hist_buf.up_process < up_bc_contribute`,
and ras/ipred ckpt SMs) to close the analogous latent windows the same
fuzzing surfaced for siblings? Analyzer's data supports the single edge as
*sufficient*; the symmetric bundle matches the "symmetric instances" precedent
language already in the bclri block.

### Part 2 — liveness closure (recommended co-fix; STRUCTURAL, schedule-agnostic)

Make the predict a transaction at the BPU gate: **verify both pools can cover
the per-path need before issuing either alloc** (check-all-before-any), so a
rejected predict leaves zero orphans regardless of schedule. This is exactly
the bclri-era **atomic pool gate** (`_sm_can_cover` + `_bpred_atomic_pool_gate`)
that was grill-authorized for bclri but **never landed** — only its helper
`StorageManager._count_free_available` (`storage_manager_cl.py:422`) arrived,
orphaned with **zero callers** (main-agent verified). The lazy redesign
(`12501da8cb`) left the partial-alloc window open: `_predict` calls
`cpred_lookup_req` (allocates a ck, `bpred_unit_cl.py:1206`) **before**
`hist_alloc` (`:1485`); if `hist_alloc` raises `RuntimeError`, the function
returns `bpu_hist_full` but the ck is already allocated → orphan. Part 2
would use the orphaned `_count_free_available` helper to pre-check both pools
before the lookup, or roll the ck back when the hist alloc fails.

## Spec / ADR refs

- **ADR-0014** `docs/superpowers/o3_core/adr/0014-btb-miss-no-hist-gem5-aligned.md`
  (`## Status: Accepted`) — "1:1 hist↔ck: cPred checkpoint allocated only for a
  BTB-hit; orphaned checkpoints exhaust the pool." Part 1+2 both restore this.
- **BPredUnit_Block_Spec** §5.2.1 (SM-fullness gate BEFORE any sub-predictor
  op — code already gates on `hist_is_full() or cpred_lookup_req.rdy()` at
  `:1142`, but a full-*after-entry* partial alloc still leaks), §1.1/§6.1
  (rejected predict → `bpu_hist_full`).
- **BAC_Block_Spec** §3.3 Priority-5 — spec-exact stall (victim, correct).
- **ADR-0023 / 0042 / 0043** — lazy-successor / train≡lookup index. Part 2's
  1:1 alloc framing is consistent with lazy (1 predict ⇔ 1 hist ⇔ 1 ck).

## FLAGS for the grill gate

- **SPEC-GAP FLAG (blocks Part 2, not Part 1)**: BPredUnit spec is silent on
  ck-row **ownership when the hist-side alloc fails after the lookup already
  allocated a ck** (the partial-alloc predict window). It is also **ambiguous
  whether the bclri-era atomic check-all-before-any gate is a permanent design
  decision or was consciously superseded** by the lazy redesign — commit
  `12501da8cb`'s message says eager was "replaced", yet the gate's helper
  landed with no caller (an unfinished merge, not a documented reversal).
  → Needs a grill decision + possibly a spec/ADR amendment before Part 2 codes.
- **Hard decision**: Part 1-only is HW-neutral and precedented, but leaves the
  orphan window structurally open (a *different* perm could re-leak via the
  partial-alloc path). Part 1+2 closes it but adds a combinational pre-commit
  check. **Analyzer + main agent recommend Part 1+2** with Part 2 gated by the
  same bclri precedent.

## Repro recipe + validation set

```
cd /home/chenpeng/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=/home/chenpeng/gem5/src/cpu/pyo3/sa-v-lb-timeout-pymtl3
PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=832989866 timeout 700 \
  /home/chenpeng/gem5/venv/bin/python3 tools/sched_bisect/pyo3_run_one.py \
  rv64ui-v-lb --max-cycles 60000
```

**Must-pass:**
- `rv64ui-v-lb` @perm 832989866 + perms 0–9 + det=1.
- Neighbors: `rv64ui-p-lb`, `v-lbu`, `v-lh`, `v-lw`, `v-ld`, `v-ld_st`, `v-sb`.
- Arc guards (pool/schedule touched): `rv64uzbs-v-bclri` @perm 711016624,
  `rv64uziccid-v-ziccid`, `rv64uc-v-rvc`, `rv64mi-p-illegal`, `rv64ui-p-add`.
- Block suites: BPredUnit, BAC, Fetch, FrontEnd, LSQ (bc-contribute ordering
  touched).
- **Orphan-watch under the failing perm**: rerun the ratchet watcher
  (`watch_orphan_diff.py`) on the fixed model @perm 832989866 →
  `maxorph` must stay 0 (no ratchet growth).

## Copy / diagnostics (Phase 2 inherits; main agent strips at merge)

Copy: `sa-v-lb-timeout-pymtl3/`. Host-side diagnostics only (no model `.py`
touched — `diff -rq` clean): `watch_pools.py`, `watch_orphan_diff.py`,
`watch_orphan_ops.py`. Evidence: `/tmp/vlb_ratchet.log`, `/tmp/vlb_greedy.log`,
`/tmp/vlb_minimal.txt`, `/tmp/sched_hq_vlb/`.

## G5 — Implementation + verification closed (2026-09-15)

Implementer landed both parts on the copy (battery 18/18 sims PASS, 0 ratchets,
no assertion flips, no plan gap). Cherry-picked fix-only into canonical
(`o3_core_cl.py` +14, `bpred_unit_cl.py` +87/−8 — gate methods + entry call +
hist_alloc reject→assert). Verification agent on canonical (all banners
"using ORIGINAL"): v-lb PASS@27631 @832989866, perms 0/1/2 + nondet PASS@27660,
guards bclri(2 perms)/ziccid@177571/mi-p-illegal/p-add/p-lb/v-lbu/v-lh all
PASS; suites BAC 96 / Fetch 186 / FrontEnd 72 / StorageManager 28 / LSQParent
265 green; BPredUnit 94/2 = the 2 KNOWN-PRE-EXISTING train-cl reds (no new;
ADR-0044 assert never fired incl. 2-cycle-mode tests). **Verdict SAFE TO
STAGE** — staged with docs; commit + pyo3-ci re-run = user decision.
Known-innocent notes: 27631↔27660 schedule tie-break bimodality; RAS/iPred
cover over-approximation (conservative rejects = recoverable backpressure);
promo-tail alloc lives in `_do_squash` (outside the predict transaction) — left
alone; latent 2-cycle-mode stage-2 cover window → Open Issue.

---

## ROUND 2 (same session) — problem `train-combined`

**Verdict (analyzer, 2026-09-15): MODEL bug — leaked module-level state; tests are
spec-correct and stay untouched.** The 2 `test_combined_training_pipeline[_commit_mode]`
reds are NOT stale (H1 refuted: both PASS standalone; 9 seeds + 20 random-schedule runs
green) and NOT the ADR-0044 gate (H2 refuted: pre-0044 bpred file swapped in → same
2F/94P). Root cause: `bpred_unit_cl.py:98` keeps the FIXC (ADR-0042 conformance,
`5b1a6c9882`) resolved-post-squash-GHR hand-off in a **module-level dict `_VFX_PEND`**
that survives every `BPredUnitCL()` construction. `test_bpred_unit_cl.py::test_perf_mispredicts_increments_on_mispredict_commit` / `::test_placeholder_commit_time_corrective_squash` (the only tests ending on an unresolved corrective squash — alphabetical collection = CI ordering) poison it; the next test's fresh predictor boots with a stale GHR residue (seed `{0:4}` → exact cycle-12 early-taken; `{0:32768}` → exact cycle-2; deterministic — state, not schedule). Decisive probe: an autouse fixture that ONLY clears `_VFX_PEND` → 96/96.

**Authorized mechanism (user decision 2026-09-15: "Model fix + audit issue")** —
move the FIXC hand-off to component-owned per-thread state on `BPredUnitCL`:
`_state_vfx_pend[tid]` / valid bit initialized cold in `construct`, written by the
`_do_squash` FIXC arm, consume-and-clear in `_predict` (same `res>=0` sentinel
semantics as today's `value+1` encoding), cleared in the reset branch so `sim_reset()`
yields a cold predictor. Intra-instance behavior byte-for-byte unchanged (single DUT
per sim; ISA tests unaffected — ADR-0044's own invariant "no submodule state written
from the parent's @update_once" violated at module scope is what this restores).
Test-side conftest clearing: NOT the fix (belt-and-suspenders at most; analyzer's
probe proved the model fix alone suffices).

**Validation:** BPredUnit suite combined 96/0 (the CI-ordering repro: full-suite run);
standalone 2 tests still green; BAC suite (also constructs BPredUnitCL); guard ISA
rv64ui-v-and + rv64ui-v-lb@832989866 (ADR-0044 landed today — semantics-preserving
change must not move them). Audit deliverable: inventory of module-level mutable
functional containers across o3 blocks → status.md Open Issue (not fixed this round).

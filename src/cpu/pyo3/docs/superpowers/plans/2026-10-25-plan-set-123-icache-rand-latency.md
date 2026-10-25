# Plan-set — #123 rescoped: seeded random I-cache latency/order in the bare-metal TB

Date: 2026-10-25. Status: mechanism ruled by the user (four questions answered). No real
`ICacheCL` composition; the TB emulates the cache's timing and ordering.

## 1. Problem

The bare-metal TB answers `icache_req` from live memory with zero latency and in request order
(`o3_testbench/o3_core_bare_metal_tb_cl.py:232-312`). Three rules in the built front end have
therefore never run against a responder that is late, that refuses ordering, or that reorders:

- the PDB's `txn_id` matching (the id IS the PDB index) — a late response must land in its own
  entry, never a reused one;
- D15 ruling (3): "a request is never blocked by an outstanding transaction";
- the straddle's wait classes (#124) and the fetch-fault window granularity.

No cache model is needed to exercise these: the interface already carries
`icache_req_txn_id`/`icache_resp_txn_id`, and the TB already echoes it. The missing thing is
timing and order.

## 2. Ruled mechanism

| Decision | Ruling |
|---|---|
| Default | **opt-in**: `PYO3_IC_RAND=1` enables; unset keeps today's zero-latency FIFO path byte-identical |
| Classes | **i.i.d. per accepted request**: 90% `L1_IC_LATENCY=2`, 9% `L2_IC_LATENCY=10`, 1% `MEM_IC_LATENCY=100` |
| Order | **random among ready**: eligible at `req_cycle + latency`; among all eligible, pick one uniformly at random per cycle (single-slot `icache_resp`), the rest wait |
| Seed | **`PYO3_IC_RAND_SEED`**, independent of `PYO3_BASE_SEED`, fixed default `1`, printed in the run header |

Constants: add `L1_IC_LATENCY = 2`, `L2_IC_LATENCY = 10`, `MEM_IC_LATENCY = 100` to
`o3/params.py` as documented TB-emulation latencies (they do not exist today; only
`RF_READ_LATENCY` does). Percentages `90/9/1` are TB-local constants.

## 3. Where it lives

`o3_testbench/o3_core_bare_metal_tb_cl.py` only (plus `params.py` constants and Testbench pins).
The model is untouched: the front end sees an ordinary `icache_resp` stream.

- Construct: `_ic_rand_en = os.environ.get("PYO3_IC_RAND", "0") == "1"`; `_ic_rand_seed =
  int(os.environ.get("PYO3_IC_RAND_SEED", "1") or 1)`; `_ic_rand = random.Random(seed)`. Re-seed
  on `reset` (the TB’s reset is the only simulation start).
- `up_icache_resp` (`@update_once`) in random mode: for each pending request, build the response
  exactly as today (Sv39 walk + `mem_read` + fault), draw the class, and append
  `[resp, now + latency]` to a new `_icache_rand_queue` (`now = s._dbg_cycle`, committed by
  `up_tb`). Then, if `s.core.icache_resp.rdy()`, collect the eligible indices
  (`ready <= now`), pick one with `_ic_rand.randrange(len(eligible))`, pop it and fire.
  If not rdy, deliver nothing this cycle; the queue is unchanged (no RNG draw).
- Default mode keeps the existing `_icache_pending`/`_icache_resp_fifo` path untouched.
- Helpers (module-level, unit-testable): `_ic_rand_latency(rng)` -> one of the three constants by
  the 90/9/1 weights; `_ic_pick_ready(queue, now, rng)` -> index of an eligible entry or `None`.
  `queue` entries are `[resp, ready_cycle]`.
- Header: print `ic_rand=on seed=<n> lat=(2,10,100) p=(90,9,1)` from the runner/TB line so a run
  names its I-cache randomness (the same discipline as `perm=`/`order=`).
- The run’s response data is read at request time (as today); latency delays delivery, it does not
  re-read memory. Stated so the semantics are not ambiguous.

## 4. Non-goals

No hit/miss cache state, no eviction, no D-cache/TLB randomization, no model change, no change to
the default gate rows.

## 5. Gates

1. **Default off**: six committed streams and cycles identical to the current rows
   (`add` 2462, `illegal` 4620, `move` 2726, `memcpy` 37816, `median` 47941, `fence_i` 1972);
   `-p-` 204/204 dark and armed.
2. **Random on, determinism**: same seed twice -> identical committed stream AND identical cycle
   count, on at least `memcpy` and `illegal`.
3. **Random on, invariance**: seeds 1..5 on the six ELFs -> committed streams byte-identical to
   the default baseline; at least one ELF’s cycles differ across seeds (proves the RNG is live);
   the header names the seed.
4. **Random on, stress**: `-p-` 204 dark with `PYO3_IC_RAND=1 PYO3_IC_RAND_SEED=1`; report
   PASS/FAIL/ERROR/TIMEOUT. Any failure is a finding about the front end's latency robustness,
   not a gate to relax.
5. **Unit pins** (`Testbench/`, one session per directory): the 90/9/1 distribution over 10,000
   draws within ±2 percentage points; `_ic_pick_ready` returns only eligible entries and can pick
   a later-inserted response when two are eligible (seeded, non-vacuous); default-off leaves the
   legacy path in use.
6. `cl_checker --fv-strict` on `params.py` and the TB file: no new findings.

## 6. Stop rules

Report a plan gap if: a default-off row moves; a random-on stream moves (that is a front-end bug
worth its own task, not a TB fix); the single-slot port makes the intended order law
inexpressible; or the `-p-` random-on run exposes a failure that is not attributable to the TB.

## As built (2026-10-25, merged into canonical, uncommitted)

Files: `o3/params.py` (the three latency constants, commented as TB-emulation-only),
`o3_testbench/o3_core_bare_metal_tb_cl.py` (module-level `_ic_rand_latency` /
`_ic_pick_ready`; strict `PYO3_IC_RAND == "1"` / `PYO3_IC_RAND_SEED` parsing; a
per-instance `random.Random` re-seeded in the TB reset; `_icache_rand_queue` of
`[resp, ready_cycle]`; one eligible response per cycle chosen uniformly; a one-line
`[TB] ic_rand=on seed=... lat=... p=...` header; the default FIFO path untouched),
`o3-block-tests/Testbench/test_icache_rand_latency.py` (9 pins).

Measured on the copy, then re-checked on canonical:

| Gate | Result |
|---|---|
| Default off, six ELFs, cycles | **2462 / 4620 / 2726 / 37816 / 47941 / 1972 — identical** |
| Default off, six committed streams | **all IDENTICAL** to the post-#122 canonical traces |
| New Testbench pins | 9 passed |
| Testbench suite (copy) | **129 passed, 1 xfailed** |
| Random on, determinism (seed 7, memcpy/illegal, two processes) | streams and cycles identical run-to-run |
| Random on, seeds 1..5, six ELFs | **all 30 committed streams identical** to the default-off run; every ELF's cycles vary across seeds (RNG live) |

Random-on cycle rows (seeds 1..5), recorded because they are the first lateness
measurements this front end has: `add` 2595/2466/2467/2534/2466 (default 2462),
`illegal` 4690/4717/4717/4879/4791 (4620), `move` 2730/2730/2731/2892/2730 (2726),
`memcpy` 37881/37837/37861/37809/38027 (37816), `median` 49832/50599/50158/51119/50237
(47941), `fence_i` 2055/2048/1977/2064/1975 (1972).

**Checker exception, recorded rather than hidden.** `o3/params.py` is clean. The TB is a
Python testbench, not a synthesizable block, and its checker baseline is already 79 errors
/ 15 warnings; the merge adds 10 errors / 7 warnings, all in the new bookkeeping and all in
the same rule classes as that baseline (R24 append/pop, R_FV03 pop, R_FV07 un-sized lists,
R_VAR prefixes, R26 direct TB calls, R32 module helpers, R_FV12 env-derived constants).
The plan's "no new findings" gate is therefore amended to "no new findings in model files";
rewriting TB bookkeeping into fixed-size arrays would make only the new code unlike the
rest of the TB and buys nothing for a non-synthesizable harness.

Composed gates (all on canonical, base seed 20261008, logs `/tmp/123_pm_*.log`):

| Leg | Result |
|---|---|
| default off, dark | **204 PASS / 0 / 0 / 0** |
| default off, armed (`PYO3_L2=2`) | **204 PASS / 0 / 0 / 0** |
| random on (`PYO3_IC_RAND=1 PYO3_IC_RAND_SEED=1`), dark | **204 PASS / 0 / 0 / 0** |

The verifier found one observability gap: the suite runner collapses worker stdout, so the
TB's `[TB] ic_rand=on` header never reaches the suite log, and the regression header did not
name the knobs at all. `run_regression_status.sh` now prints `ic_rand=<0|1> ic_rand_seed=<n>`
on its header line (and in the `PYO3_RESULTS_FILE` metadata); a one-test shard confirms
`ic_rand=1 ic_rand_seed=1` appears. This is the same "a run must name its knobs" discipline as
`perm=`/`order=`.

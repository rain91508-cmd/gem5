# Plan-set — #122: remove the cross-edge read from `lsq::up_clear` (routed status)

Date: 2026-10-25. Status: authorized by the user (mechanism chosen: **routed status**).
Scope: one problem, #122. No other open issue is in this change.

## 1. Problem and verified root cause

`@update_ff` order must not affect results (user ruling, ADR-0053). It does affect
cycles: reversing the commit list moves `rv64mi-p-illegal` 4544 → 4548 and
`memcpy` 37793 → 37795, streams identical.

Root cause, localized by the analyzer and re-verified:

- `s.core.iew.lsq::up_clear` (`o3/lsq_parent_cl.py:2177`, `@update_ff`) reads eight
  variables owned by its children's `@update_ff` blocks:
  `lq_core.state_lq_count`, `sq_store.state_store_count`,
  `sq_store.state_storesToWB`, `sq_store.state_storesInFlight`,
  `sq_store.pending_store_complete(+_tid)`, `sq_store.pending_commit_stores(+_tid)`.
- The children write/clear those with plain `=` on the same edge, so "commit order"
  is evaluation order: a parent scheduled after the child sees the post-write value.
- The analyzer's AST scan of all 46 `@update_ff` blocks found no other cross-component
  `state_*`/`pending_*` read.

Verified on canonical (no copy) with `tools/diag/ff_order_sweep.py::_run_one`:

```
sorted                     4544  350 lines
reversed                   4548  350 lines
move sq_store::up_clear    4548  350 lines
move lsq::up_clear         4544  350 lines
```

This falsifies ADR-0053's sentence "the sensitivity needs a wholesale reorder — no
single-block placement moved anything". The ADR needs an amendment (mark, do not
silently edit). Separately, the sweep's `--perm` is inert: `run_o3_trace.py:243`
overwrites `PYMTL3_SCHED_PERM_SEED` from `--seed 1`; the perm labels in the ADR table
are decorative.

## 2. Ruled mechanism — children publish, parent registers (strict 5-layer)

The parent must not read child `state_*` or `pending_*` at the edge. The status is
routed instead:

| Layer | Component | Act |
|---|---|---|
| 1 | parent | two `CalleeIfcCL` setters (`lq_status_in`, `sq_status_in`) store fresh messages into `_pending_lq_status`, `_pending_sq_status` |
| 4 | `lq_core` / `sq_store` | a new `@update_once` publish block computes the child's own status from **own** state + **own** pending and calls `status_to_parent` (a `CallerIfcCL` wired to the parent setter) |
| 2 | parent | one `@update_once` aggregate block reads the two own pendings, computes `_next_free_lq_entries`, `_next_free_sq_entries`, `_next_has_stores_to_wb`, and clears the pendings (last consumer) |
| 5 | parent | `up_clear` commits `_next_* → state_*`; it reads no child state |

Timing argument (why values and cycles are unchanged): at cycle N the child's publish
block runs after the cycle's `commit_stores`/`store_complete` calls (M<U) and reads
its own state as committed at edge N plus the same-cycle pendings — exactly what the
parent's `up_clear` reads at edge N+1 under the current path-sorted order. The parent's
commit at edge N+1 makes the values visible in cycle N+1, as today.

### Exact surfaces

- `lq_core` publishes its per-thread `state_lq_count` (fresh list object).
- `sq_store` publishes `(store_count_list, any_stores_to_wb)` where
  `any_stores_to_wb` reproduces today's expression verbatim:
  `any(storesToWB[t] > 0 or storesInFlight[t] or (pending_store_complete and tid==t)
  or (pending_commit_stores and tid==t) for t)`.
- Parent computes `free = cfg_*_per_thread − count` and registers the aggregate bool.
- The exported `state_free_lq_entries`, `state_free_sq_entries`,
  `state_has_stores_to_wb` keep their names, values, timing and readers (method-phase
  readers at `:705,779,829,912`, backward-bus contribution at `:2375-2378`).

### Constraints

- `sq_store`: `M(s.commit_stores) < U(up_once_publish_status)`,
  `M(s.store_complete) < U(up_once_publish_status)`,
  `M(s.status_to_parent) < U(up_once_publish_status)`.
- `lq_core`: `M(s.status_to_parent) < U(up_once_publish_status)`.
- parent: `M(s.lq_status_in) < U(up_once_status_aggregate)`,
  `M(s.sq_status_in) < U(up_once_status_aggregate)`.

### Naming

- setters write only `_pending_*`;
- the aggregate writes only `_next_*`;
- `up_clear` writes only `state_*` (plus its existing own-pending clears);
- children's publish blocks write nothing (compute + ext call);
- fresh list/tuple per publish (R32: no shared mutable object).

## 3. What does NOT change

- The three register names, their reset values, their readers and the backward-bus
  timing.
- `has_stores_to_wb`'s aggregate semantics (per-thread replication of one bool).
- The `M(commit_stores)/M(store_complete) < U(up_bc_contribute)` edges already present.
- Any other `@update_ff` block (the AST scan found no other cross-component read).

## 4. Spec/ADR items for the merge (main agent, not the implementer)

1. `LSQ_Block_Spec.md` §1.4: replace "combinational reads of `state_*`" with the
   sampled-and-registered law, and delete the false parenthetical "`@update_once`
   (which runs before `@update_ff`)" — in this model it runs after.
2. Same section: the `has_stores_to_wb[tid]` row says `state_storesToWB[tid] > 0`, but
   the code (preserved here) ORs `storesInFlight` and this-cycle pendings and aggregates
   across threads. Restate the row to the code. Flagged as a spec gap; #122 does not
   change the semantics.
3. ADR-0053 amendment: the single-move falsification above, the "no ff-ordering
   primitive exists" finding (ff endpoints are excluded from `schedule_intra_cycle` and
   `GenDAGPass`'s implicit WR<RD), the routed-status remedy, and the `--perm` tool
   defect.
4. `docs/status.md` entry with every number and command.

## 5. Gates (all must pass before merge)

1. Fix reproduction: with the routed design, path-sorted, reversed, and **all 46
   single-block moves** on `rv64mi-p-illegal` and `memcpy` report the same cycle count
   and a stream identical to canonical. This is the non-vacuity proof: the sweep must
   become flat, not merely stay green.
2. Five-ELF streams byte-identical to canonical (`add`, `illegal`, `move`, `memcpy`,
   `median`); cycles equal to the canonical row (2456 / 4544 / 2699 / 37793 / 47935).
3. Block suites, one pytest session per directory from inside it, `PYTHONDONTWRITEBYTECODE=1`:
   LSQParent, LQCore, SQStore, StoreSet, DTLBProbe (changed/adjacent), plus Fetch, FTQ,
   FrontEnd.
4. `cl_checker --fv-strict` on the three changed model files, no new findings.
5. `-p-` 204/204 dark and armed.
6. New pins (minimum):
   - the parent's `up_clear` source contains no `lq_core`/`sq_store` attribute read
     (regression tripwire on the exact defect);
   - a fixture drives a child publish and shows the register updates on the next edge
     with the published value (routed path is live, not dead code);
   - the register surface (`state_free_*`, `state_has_stores_to_wb`) still reads the
     same in the existing tests.

## 6. Stop rules for the implementer

Report a plan gap, do not iterate, if: any committed stream moves; the routed path
needs a fourth model file; a constraint cannot express the required order (M<M on a
helper-called method is the known trap); a suite fails for a reason not traceable to a
translation error; or the 10-cycle budget is exhausted.

## Revision 2 (2026-10-25) — combinational exact status (user-ruled)

The routed-register design was built and measured: invariant, streams identical, but
`illegal` 4548 / `memcpy` 37795 — the parent-first value. Two findings killed it:

1. The free count lags one cycle. The insert guards treat the broadcast as exact
   (`lsq_parent_cl.py:705-715`, hard `RuntimeError`) and dispatch's insert `rdy()`
   checks only pending-slot availability (`:786`), so a one-cycle-stale free count
   over-admits a burst and crashes.
2. Reading the children's **committed** `state_*` in `@update_once` or in a callee
   method is legal (the rule forbids uncommitted reads, not committed ones), so the
   exact design is also the compliant one.

### Ruled mechanism (replaces §2's routed register)

| Quantity | Where it lives | Why exact |
|---|---|---|
| `free_lq_entries(tid)` | computed at every use: the four insert-guard sites (`:705,779,829,912`), `up_bc_contribute`, and a public getter | `cap − lq_core.state_lq_count[tid]` is committed state, stable all cycle, includes every allocation applied at the edge |
| `free_sq_entries(tid)` | same | `cap − sq_store.state_store_count[tid]` |
| `has_stores_to_wb()` | `sq_store` publishes its own aggregate (own state + own pendings) in its own `@update_once`; the parent setter stores `_pending_has_wb`; `up_bc_contribute` reads it | same cycle, M(commit_stores/store_complete) < U(publish) < (setter) < U(contribute); no parent register |

- Delete `state_free_lq_entries`, `state_free_sq_entries`, `state_has_stores_to_wb`,
  the `up_clear` status computation/commit, the parent aggregate block, `_next_*`, and
  the `lq_status_in` port + lq_core publish (no consumer).
- Keep the sq_store publish + parent setter built in revision 1.
- Exported surface becomes `free_lq_entries(tid)`, `free_sq_entries(tid)`,
  `has_stores_to_wb()`; the LSQParent tests that assert the `state_*` attributes are
  restated to these (test-infra mechanics).
- `up_bc_contribute` fills the bus from the same expressions; keep its existing
  `M(commit_stores)/M(store_complete) < U(...)` edges and add
  `M(sq_status_in) < U(up_bc_contribute)`.
- No `@update_ff` reads any peer. Invariance is by construction.

### Timing and its one open number

The counts reproduce canonical exactly (same committed state the children-first edge
read). `has_stores_to_wb` is published after the cycle's `commit_stores`/
`store_complete` calls, so it may release fence.i one cycle *earlier* than the old
register — the spec's stated intent. That is a behaviour change to MEASURE, not assume:
report the five-ELF cycles; if a stream moves, stop.

### Gates (amended)

- Sweep flat on `rv64mi-p-illegal` and `memcpy` at the **measured** baseline (expected
  4544 / 37793), all 46 moves + reversal, streams identical.
- Five-ELF streams byte-identical; report cycles.
- New non-vacuity pin for the class this revision exists for: fill a queue to capacity
  and show the guard's free count is exact (the over-admission case the register lag
  would have caused).
- Suites, checker, `-p-` 204 dark and armed as before; add `rv64ui-p-fence_i` to the
  ELF set because the `has_stores` timing is the only behaviour that can move.

## As built and gated (2026-10-25, merged into canonical, uncommitted)

Model (fix): `o3/lsq_parent_cl.py` (status registers deleted; exact
`free_lq_entries`/`free_sq_entries`; sq_store setter + `_pending_has_wb`; bus from
committed counts; `up_clear` reads no peer), `o3/sq_store_cl.py` (own-state+own-pending
`has_stores_to_wb` publish in `@update_once`), `o3/lq_core_cl.py` + `o3/o3_core_cl.py`
(comment-only). Tests: `LSQParent/test_lsq_parent_cl.py` (6 restatements),
`LSQParent/test_lsq_parent_cl_122_exact_status.py` (6 new pins incl. the full-capacity
guard witness), `SQStore` docstring.

Gates on the merged tree:

| Gate | Result |
|---|---|
| LSQParent / LQCore / SQStore / StoreSet / DTLBProbe | 261 / 127 / 119 / 22 / 29 PASS |
| `cl_checker --fv-strict`, 4 changed model files | 8 errors on `lsq_parent` = HEAD baseline, **0 new** (one R20 waiver: a per-cycle level has no buffer to be unavailable); `sq_store`/`lq_core`/`o3_core` unchanged from baselines |
| Six committed streams vs pre-#122 canonical | **all IDENTICAL** (`add` 473, `illegal` 350, `move` 1037, `memcpy` 25716, `median` 11490, `fence_i` 316 lines) |
| FF sweep, `rv64mi-p-illegal` | **47/47 at 4620**, streams identical |
| FF sweep, `memcpy` | **47/47 at 37816**, streams identical |
| `-p-` 204, dark (`PYO3_BASE_SEED=20261008`) | **204 PASS / 0 / 0 / 0** |
| `-p-` 204, armed (`PYO3_L2=2`, same seed) | **204 PASS / 0 / 0 / 0** |

Cycle rows on the merged tree: `add` 2462, `illegal` 4620, `move` 2726, `memcpy`
37816, `median` 47941, `fence_i` 1972. This is a measurement, not evidence (ADR-0053):
the evidence is the flatness + identical streams.

One flagged deviation, audited: revision 1's extra
`U(sq_store.up_once_writeback_stores) < U(publish)` cannot coexist with the
publish→bus edge (16-block SCC). Dropped with the argument recorded in
`sq_store_cl.py`: the SC-failure `pending_store_complete` is redundant with the
child's own committed `storesToWB` in the cycle it fires (the decrement is staged in
`next_storesToWB` and commits at the next edge). The R20 waiver applies to
`sq_status_in`, matching the 23 existing waivers for pure-state setters.

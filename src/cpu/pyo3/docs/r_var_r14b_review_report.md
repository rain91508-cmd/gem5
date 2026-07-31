# R_VAR / R14b Remediation — Review Report

**Scope:** Review of uncommitted working-tree changes (on top of committed `df56ae1d92`)
resolving `cl_check` R_VAR and R14b violations, compared against reference commit
`29d74c4a828`.

**Date:** 2026-07-31

---

## 1. What Changed

The uncommitted working-tree changes touch 3 substantive files + 6 tooling files.

### 1.1 `lq_core_cl.py` — staged per-writer buffer chain

The single `s.next_lq` mirror (which had R14b multi-writer violations because ~8
`@update_once` blocks wrote to it) is split into 6 per-writer buffers. Each
`@update_once` writer now owns exactly one `next_lq_*` and seeds it from the
previous writer via a shallow list alias:

```
B(violation) → A(process) → D(unstall_pf) → dep → tlbi → G(translated)
```

- `up_copy_lq_state_to_next` removed; `up_once_violation_process` is now the
  chain head (`s.next_lq_B = s.state_lq`, alias — not list copy).
- Each subsequent writer: `s.next_lq_X = list(s.next_lq_prev)`.
- `@update_ff` commits the tail: `s.state_lq = s.next_lq_G`
  ([lq_core_cl.py:2175](../pymtl3/o3/lq_core_cl.py#L2175)).
- Layer-1 callees `_has_stale`, `_force_ack_squashed_speculation` fixed to read
  `state_lq` (not `next_lq`) — fixes review issue I2.

### 1.2 `sq_store_cl.py` — same pattern, 9 buffers

```
B(copy) → A(process) → T(translated) → W(waiting) → dep(broadcast)
       → E(executed) → WB(writeback) → tlbi(mark) → G(scan)
```

- `up_copy_sq_state_to_next` retained as the B (first) writer
  (`s.next_sq_B = s.state_sq`).
- Each writer owns exactly one `next_sq_*` buffer.
- `@update_ff` commits `s.state_sq = s.next_sq_G`.

### 1.3 `test_lq_core_cl.py` — 5 test corrections

The violation tests were testing *impossible* scenarios against the unchanged
`violation_check` logic:

- The load was `seqnum=1` with `store_seqnum=2` (older than store → skipped by
  `if entry["seqnum"] <= store_seqnum: continue`).
- The load was never marked `completed` (no `dcache_resp` call).

Fixed to `seqnum=5` (younger than store) + `dcache_resp(...)` (load completed).
The violation logic itself is **byte-identical** to `29d74c4a828`.

### 1.4 Tooling files — `PYO3_PYMTL3_COPY` env var

`run_o3_trace.py`, `commit_log.py`, `dump_sched_hq.py`, `probe_resolve.py`,
`pyo3_run_one.py`, `run_all_rv64ui_p.sh` — add `PYO3_PYMTL3_COPY` env var
support for sub-agent isolated model copies. No model impact.

---

## 2. R_VAR / R14b Status

| Check | `29d74c4a828` | Working tree |
|---|---|---|
| R_VAR violations | 2 errors (sq_store) | **0** |
| R14b violations | 2 errors (sq_store) | **0** |
| R14b waivers in `o3/` | present | **0** (none remain) |

Verified via `cl_checker --rule R_VAR,R14b pymtl3/o3/` →
`No violations found. (118 waiver(s) applied)`.

Remaining 118 waivers are all `R15` (same-tick state visibility) and `R32`
(interface composition) — unrelated to this effort.

---

## 3. Functionality vs `29d74c4a828`

| Suite | `29d74c4a828` | Working tree | Verdict |
|---|---|---|---|
| LQCore tests | 5 fail / 111 pass | **0 fail / 116 pass** | ✅ Fixed |
| SQStore tests | 5 fail / 111 pass | 5 fail / 111 pass | ⚪ No change (pre-existing) |
| rv64ui-p-add | — | PASS (det=1, 2015 cycles) | ✅ |
| rv64ui-p-bge | — | PASS (det=1, 1819 cycles) | ✅ |

### 3.1 LQCore — 5 failures fixed

The 5 LQCore failures at `29d74c4a828` were testing impossible scenarios
(older load flagged as violator; non-completed load flagged). The working tree
corrects the tests to match the unchanged violation logic. No assertions were
weakened.

### 3.2 SQStore — 5 pre-existing failures (not a regression)

The 5 SQStore failures are **pre-existing** — they fail identically at
`29d74c4a828` (verified via temporary git worktree). They stem from the
`forward_query` test's `state_sq[0]["data_valid"]` poke pattern, not this
refactor. Specifically:

- `TestForwardQuery::test_forward_full_coverage_hit`
- `TestForwardingCAMMatrix::test_zero_fill_forward`
- `TestPartialForwardStallSeqnum::test_forward_query_returns_6_tuple_on_partial`
- `TestPartialForwardStallSeqnum::test_forward_query_returns_zero_seqnum_on_full_hit`
- + 1 additional

### 3.3 rv64ui-p integration — no regression

`rv64ui-p-add` and `rv64ui-p-bge` pass with deterministic scheduling
(`PYMTL3_DETERMINISTIC_SCHED=1`). An initial `rv64ui-p-add` run under
non-deterministic scheduling (`det=0`) timed out — this is the known
`SimpleSchedulePass` non-determinism (documented in status.md), not a
regression.

### 3.4 Net

No regressions introduced by the working-tree changes.

---

## 4. 5-Layer CL Compliance Assessment

| Layer | Status | Notes |
|---|---|---|
| **L1 callees** | ✅ Fixed | `_has_stale`, `_force_ack_squashed_speculation` now read `state_lq` (was `next_lq`) |
| **L2-4 @update_once** | ✅ Clean | Each writer owns exactly one `next_*_X`; R14b single-writer satisfied |
| **L5 @update_ff** | ✅ Clean | Commits chain tail `state_lq = next_lq_G`; no interface calls |
| **Constraints** | ✅ Clean | Full chain ordering: `B<A<D<dep<tlbi<G` (+ sq equivalent) |
| **Shallow-alias fragility** | ⚠️ Known | See §4.1 below |

### 4.1 Shallow-alias fragility (known, documented)

The chain uses `list(prev)` shallow copies, so every `next_lq_*[i]` is the
*same dict object* as `state_lq[i]`. This means `@update_once` dict mutations
(e.g. `entry["fsm"] = "translated"`) are visible through `state_lq` —
technically bending the "only `@update_ff` modifies `state_*`" rule.

This is:

- **Functionally equivalent** to the original `29d74c4a828` behavior (which
  mutated `state_sq` directly in `@update_once`).
- **Intentional** — the `next_lq_B = state_lq` *alias* (not list copy)
  preserves external between-tick test pokes to `state_lq[i][field]`. A
  `deepcopy` or per-entry reconstruction would silently introduce a 1-cycle
  delay and break same-cycle semantics.
- Documented extensively in-code and in
  [r_var_review_issues.md](r_var_review_issues.md) issue I3.

The only fully-clean alternatives are:

- **(b)** Large refactor to pending-ops buffer (buffer operations, not state
  copy).
- **(c)** Follow the `int_iq_cl.py` / `mem_iq_cl.py` double-buffer pattern
  (fully clean, but significant rework).

Both are deferred as future work.

### 4.2 Layer-1 callee reads (review issue I2 — fixed)

In `df56ae1d92` (committed), the Layer-1 callee helpers (`_has_stale`,
`_force_ack_squashed_speculation` in `lq_core_cl.py`; `forward_query`,
`_set_dependent_by_seq`, etc. in `sq_store_cl.py`) read `next_X` instead of
`state_*` — a deviation from the `29d74c4a828` behavior (which read `state_*`
directly). The working-tree changes restore all of these to read
`state_lq` / `state_sq`, matching the reference commit. This was verified by
diffing the callee read sources across `29d74c4a828`, `df56ae1d92`, and the
working tree.

---

## 5. Issues Introduced by This Change

Beyond the shallow-alias fragility (§4.1, known and documented), the
working-tree changes introduce one new class of checker violation. All other
issues in [r_var_review_issues.md](r_var_review_issues.md) (I4, I5, I6) are
pre-existing from `df56ae1d92` and are **not** introduced by this change — they
are listed in §5.2 for completeness.

### 5.1 R17: 15 `next_*` chain buffers never reset in `@update_ff` (NEW)

The 15 new per-writer chain buffers are declared in `construct()` but **never
assigned a reset value** in any `@update_ff` `if s.reset:` branch:

| File | Variables | Count |
|---|---|---|
| [lq_core_cl.py:243-248](../pymtl3/o3/lq_core_cl.py#L243-L248) | `next_lq_B, _A, _D, _dep, _tlbi, _G` | 6 |
| [sq_store_cl.py:188-196](../pymtl3/o3/sq_store_cl.py#L188-L196) | `next_sq_B, _A, _T, _W, _dep, _E, _WB, _tlbi, _G` | 9 |

**Impact on cl_check error count:**

| State | R17 errors | Total errors |
|---|---|---|
| `29d74c4a828` | 0 (no `next_*` buffers existed) | — |
| `df56ae1d92` (HEAD) | 2 (`next_lq`, `next_sq`) | 13 |
| **Working tree** | **15** (6 + 9 split buffers) | **24** |

The single `next_lq` / `next_sq` R17 errors at `df56ae1d92` were split into
6 + 9 = 15 errors — a net increase of +11 total cl_check errors, all from R17.

**Functional impact: None.** The chain seeding
(`s.next_lq_B = s.state_lq`, `s.next_lq_A = list(s.next_lq_B)`, …) overwrites
every `next_*` buffer each cycle before it is read, and the reset branch
reinitializes `state_lq` / `state_sq` (via `_make_*_entries()`), which the first
post-reset `@update_once` seeds from. So the missing resets are harmless at
runtime — this is purely a static-checker compliance regression.

**Recommended fix** (cleanest option): add the resets to the `@update_ff`
reset branch — 6 lines in `lq_core_cl.py`, 9 lines in `sq_store_cl.py`:

```python
# In up_clear @update_ff, if s.reset: branch
s.next_lq_B = _make_lq_entries()
s.next_lq_A = _make_lq_entries()
# ... (one per buffer)
```

Alternative: `# cl_check: allow R17` waivers with justification (less clean).

### 5.2 Pre-existing issues NOT introduced by this change (for completeness)

These remain from `df56ae1d92` (committed) and are outside the working-tree
scope. The working tree does not touch these files:

- **I4** — Confusing `_state_pending_*` / `_state_next_pending_*` naming in
  `int_iq_cl.py`, `mem_iq_cl.py`, `write_back_cl.py`. R_VAR passes (prefix
  keys off `state`), but the embedded `pending`/`next` tokens mislead humans.
- **I5** — FV-strict violations (`R_FV07` unsized arrays, `R_FV02`
  `range(len(...))`) in `int_iq_cl.py`, `mem_iq_cl.py`. Only matters under
  `--fv-strict` / Z3.
- **I6** — Cosmetic paren-dedent noise in `sq_store_cl.py` (e.g.
  `(local_sq_head - 1 - offset) % ...` reformatted across lines). Introduced
  by `df56ae1d92`; the working-tree diff (vs HEAD) is clean of it.
- **5 SQStore test failures** — `TestForwardQuery` /
  `TestPartialForwardStallSeqnum` fail identically at `29d74c4a828`; caused by
  the `forward_query` test's between-tick `state_sq[0]["data_valid"]` poke
  pattern, not this refactor.

---

## 6. Bottom Line

The changes **achieve the R_VAR/R14b goal** (2 errors → 0, zero R14b waivers
across the entire `o3/` directory), **fix 5 LQCore test failures** (by
correcting impossible test scenarios, not weakening assertions), and
**introduce no functional regressions**.

The 5-layer discipline is restored at the variable-write level. The residual
shallow-alias fragility is a known, documented trade-off that preserves the
original `29d74c4a828` same-cycle semantics. The 5 pre-existing SQStore
failures are unrelated to this work and were already failing at the reference
commit.

**One new issue is introduced:** the 15 split `next_*` chain buffers trigger
R17 violations (never reset in `@update_ff`) — a +11 net increase in cl_check
errors. This is functionally harmless (the buffers are overwritten every cycle
by chain seeding) but should be cleaned up by adding reset assignments to the
`@update_ff` reset branch (see §5.1).

---

## 7. Verification Commands

```bash
# R_VAR/R14b check (0 violations expected)
cd src/cpu/pyo3
PYTHONPATH=pymtl3 python -m cl_checker --rule R_VAR,R14b pymtl3/o3/

# R17 check (15 violations currently — see §5.1; 0 after fix)
PYTHONPATH=pymtl3 python -m cl_checker --rule R17 pymtl3/o3/lq_core_cl.py pymtl3/o3/sq_store_cl.py

# LQCore tests (0 failures expected)
python -m pytest pymtl3/o3-block-tests/LQCore/ -q

# SQStore tests (5 pre-existing failures, unchanged)
python -m pytest pymtl3/o3-block-tests/SQStore/ -q

# Integration tests (deterministic scheduling)
PYMTL3_DETERMINISTIC_SCHED=1 python _run_one_test_worker.py rv64ui-p-add
PYMTL3_DETERMINISTIC_SCHED=1 python _run_one_test_worker.py rv64ui-p-bge
```

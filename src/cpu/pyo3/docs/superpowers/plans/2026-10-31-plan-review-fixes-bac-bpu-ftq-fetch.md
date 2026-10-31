# BAC/BPU/FTQ/Fetch review fixes — implementation plan (2026-10-31)

**Status:** approved for implementation. This plan is the authority for the
review-fix package; the four design rulings below are settled, not options.

**Inputs**

- `docs/reviews/bac-v2-cl-code-issues-consolidated-2026-10-28.md` —
  C-01…C-11.
- `docs/reviews/ftq-fetch-cl-code-issues-consolidated-2026-10-30.md` —
  F-01…F-13 and §5.
- Tree: `pycpu` at `24729b472e` (the FTQ/Fetch spec apply pass), with the
  TAGE-2B commit `9f5a1d3d10` below it. Line numbers below were re-read
  against this tree; function names are the durable citation when lines shift.
- Prior plan `~/.qoder/plans/lively-glade-bear.md`: its D17 increment is
  **incomplete** (F-01) and its #129 ledger work has an off-by-one (F-02).
  This package closes those two items; it does not re-open the withdrawn
  multi-FT work.

## 1. Rulings (settled)

| ID | Ruling |
|---|---|
| C-01 | **Pending-inclusive fullness.** The FTQ's fullness test counts the insert requests buffered for this cycle and subtracts the pop buffered for this cycle. The cycle whose insert fills the queue latches `FTQFull`; no insert is dropped on the full transition. |
| C-02 | **Commit supersedes decode.** A commit-origin squash always wins over a pending decode-origin squash: the pending decode event is replaced, not retained. Same-origin events keep oldest-wins. A commit that arrives after this cycle's decode squash was already issued is **held** (never dropped). The superset property follows from commit being architecturally older than any decoded instruction; that premise is stated in the spec, and the precedence arm is asserted. |
| C-04 | **Single-thread scope + assert.** The commit-update port is single-thread scoped (`MaxThreads = 1` is the validated scope). BAC checks `update_req.rdy()` and raises on violation; the BPU refuses the port if called with multiple threads. No per-tid update port in this package. |
| C-06 | **Spec downgrade.** Assertion A's "ENFORCED" claim is downgraded to a producer obligation. The code enforces validity and liveness; identity is not checked and no identity token is added. |

Additional dispositions from the same review pass:

- **F-04/F-05 deferred** under the G7 multi-thread TODO. Do not add a partial
  SMT guard: no response `tid` field, no wider pop buffer with the same
  unconditional clear.
- **F-03 counter approved** as hardening. It does not replace C-01; it makes
  a refusal visible if a future producer ignores `rdy`.
- **F-06/F-07/F-08 are no-code.** The 2026-10-30 spec pass already aligned
  them. Do not move seqnum assignment, populate `fd_inst_fetch_tick`, add a
  `hasEnoughData` gate, wire a second producer to plain `insert`, or add
  `TrapPending` to parked-fault delivery.
- **C-07/C-09 are no-code.** Code is correct; the spec text is the defect.
  Do not "fix" the corrected payload or the associative queries toward the
  old spec.
- **C-10/C-11 and §5 are code hygiene**, except the named spec-only rows.

## 2. Cross-review reconciliation

These are the places the two reviews touch each other and must not be
implemented twice with different meanings.

1. **C-01 vs F-03.** F-03 says the refused-insert drop is "not reachable in
   the default configuration." That is true only of the plain test-only port;
   the BAC path *does* reach a silent SM refusal at the full transition today,
   which is C-01. C-01's gate removes that path; F-03's counter observes any
   remaining/future refusal. F-03's wording is therefore narrowed, not used to
   downgrade C-01.
2. **C-01 vs C-05.** C-05's `assert ftq_insert.rdy()` is only safe if
   `rdy()` agrees with pending-inclusive fullness. The FTQ's insert `rdy`
   must allow an insert when the committed SM is full **but a pop is buffered
   for this apply pass**, because that pop frees the slot before the insert.
   Both laws land together; a test pins the full→pop→insert sequence.
3. **F-10 vs C-11.** The stale `get_oldest_bpu_anchor` docstring is deleted
   with the method (F-10); do not fix it in place. The BAC guard that the
   port is absent stays.
4. **F-09 vs F-12.** The squash-flush getter (F-09) is the only BPU view of
   the FTQ's flush record. The direct `_state_sq_flush_*` read is not retained
   as an alternative.
5. **F-12 vs F-04/F-05.** Deleting `_pending_predicted_branch`, the vacuous
   `pt_icache_req_valid` veto, and `find_oldest_bpu_anchor` is not an SMT
   fix. The SMT response/pop issues remain open.
6. **F-01 vs D17.** F-01 is a D17 compliance bug, not a new law. The seal and
   `TrapPending` are added to the IALIGN arm exactly as the surfaced and
   parked arms already do.
7. **F-11 vs test semantics.** The Fetch tests currently use `NoGoodAddr` as
   "a truly ineligible state." Those tests are restated to use
   `QuiescePending` (the only ineligible state left) or deleted when they
   duplicate it; value 12 remains a deliberate retired hole.

## 3. Invariants that must not move

- **Streams are the oracle.** Cycle counts are schedule-sensitive (#118);
  cross-tree cycle deltas are evidence only when the committed streams are
  byte-identical and the toggle is a real boolean.
- No source edits while a regression is running.
- The FTQ and Fetch laws from ADR-0052 remain: no cached FTQ head, the fill is
  the only pop, one fill per cycle, the peek cursor is the requester's only
  queue read, and `do_squash` is the only full clear.
- One squash per tid per cycle. C-02 must not create a second same-cycle
  issue; the held-commit case is a next-cycle retry.
- One insert per producer per cycle. C-05's assert makes a violation loud;
  it is not a retry mechanism.

## 4. Preconditions and baseline

Work on a copy, not canonical, until the gates pass:

```bash
cd src/cpu/pyo3
COPY=$(tools/make_pymtl3_copy.sh review-fixes)
export PYO3_PYMTL3_COPY="$COPY"
```

Before any edit, record the current suite baselines (one pytest session per
directory, Trap #30):

```bash
for d in Fetch ICache FTQ BACV2 BPredUnitV2 FrontEnd Decode Commit O3Control Testbench; do
  (cd pymtl3/o3-block-tests/$d && \
   PYTHONDONTWRITEBYTECODE=1 /home/chenpeng/gem5/venv/bin/python -m pytest -q)
done
```

The measured baseline at `24729b472e` on 2026-10-31 is:

| Suite | Result |
|---|---|
| Fetch | **270 passed** |
| FTQ | **157 passed** |
| BACV2 | **99 passed** |

The other seven suites are recorded by the same command before Step 1. The
tree is green at HEAD, so every new failure in this package is a regression;
there is no inherited failing set to excuse. The Step 4 deletions are
expected to reduce the Fetch/FTQ/BACV2 node counts by the tests they retire,
and every removed test must be named in the commit message.

Also record the six-program stream baseline into a fresh directory:

```bash
mkdir -p /tmp/reviewfix-baseline
for e in rv64ui-p-add rv64uc-p-rvc rv64ud-p-structural \
         rv64uziccid-p-ziccid; do
  PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  /home/chenpeng/gem5/venv/bin/python tools/run_o3_trace.py \
    riscv-tests/isa/$e --no-ifc-trace --no-line-trace --seed 1 \
    --max-cycles 120000 -o /tmp/reviewfix-baseline
done
for e in memcpy median; do
  PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
  /home/chenpeng/gem5/venv/bin/python tools/run_o3_trace.py \
    riscv-tests/benchmarks/$e.riscv --no-ifc-trace --no-line-trace --seed 1 \
    --max-cycles 120000 -o /tmp/reviewfix-baseline
done
```

`ziccid` is gated on PASS + "the illegal `a0=1 && a1=0` combination is never
committed", not on stream identity (its stale-path trip count is
implementation-defined; the D14 ruling records the exact 18-instruction
hunk). The other five are byte-identical gates.

## 5. Step 0 — decision record

Create `docs/superpowers/o3_core/adr/0056-review-fix-ftq-fullness-squash-precedence.md`
with four numbered decisions: pending-inclusive fullness, commit-over-decode
precedence (including the held-commit case), single-thread commit update, and
the Assertion-A downgrade. State the superseded readings explicitly, including
C-01's proof that F-03's "not reachable" applied only to the plain port.
No model code in this step.

Gate: none beyond a read-through against this plan.

## 6. Step 1 — F-01 and F-02 (blockers)

### Failing tests first

1. `Fetch/test_fetch_v2_d14_two_slot_fill.py`, class
   `TestTheFetchFaultSeal`:
   `test_an_ialign_fault_seals_at_the_first_misaligned_position`.
   - Stage `_AB0` over `[0x1000, 0x1020)`, seat the pointer on granule 1
     (`current_pc = 0x1002`), set `pt_misa_c = 0`, status `Running`.
   - Tick once: exactly one fault DynInst, `fd_inst_fault ==
     FAULT_TYPE_MISALIGNED_FETCH`, status `TrapPending`, and
     `_pending_assembly_sealed is True`.
   - Release `TrapPending -> Running` (the fixture does this) and tick three
     more times: zero emitted instructions, `fetch_fault_seal_cycles`
     increments each cycle.
   - `do_squash(0x2000)`: seal false, pointer `-1`; a fresh `_entry` fills and
     emits again.
   - This test fails today: every 2-mod-4 PC advances by 4 to another
     misaligned PC, so the unsealed arm emits a fault every cycle.
2. `Fetch/test_fetch_v2_ft_stamped_pdb.py`, new class
   `TestAbandonUnsentTopSlot`:
   `test_abandoning_the_top_slot_returns_it_to_the_free_list`.
   - Allocate all eight ledger slots (`_icache_buf_allocate`), assert the last
     returned index is 8, leave it `Allocated`.
   - Call `abandon_unsent_icache_entry(8)`.
   - Assert the free-list head is 8 and the next allocation returns 8.
   - Fails today at the `idx >= _cfg_num_icache_entries` guard (slot 8 is
     never freed).

### Code

- `per_thread_fetch_cl.py` IALIGN arm (currently
  `:1525-1548`): after `build_inst` and `pt_activity = True`, set
  `_pending_status = FetchStatus.TrapPending` and
  `_pending_assembly_sealed = True`, then keep the pointer advance and
  `break`. This is the same pair the surfaced-fault arm at `:1563-1575`
  already writes.
- `abandon_unsent_icache_entry` (`:2948-2965`): the guard becomes
  `idx <= 0 or idx > s._cfg_num_icache_entries`. Valid indices are
  `1..entries`; index 0 is the sentinel.

### Spec/comment

- `Fetch_Block_Spec.md` §3.9: name the IALIGN arm as a **surfaced** fault for
  seal purposes, and say explicitly that a 2-mod-4 PC with `misa.C=0` yields
  exactly one fault DynInst per fault encounter, never one per cycle.
- No change to the parked-delivery rule (G10d/G10q): a parked fault seals but
  sets no `TrapPending`.

### Gate

- Fetch suite: the two new pins pass; no new failures beyond the Step 0
  baseline.
- Six streams: byte-identical; `ziccid` PASS and no illegal combination.
  F-01 is not expected to fire in any of them (their `misa.C` is set); F-02's
  leak may affect cycles, not the stream.
- `-p-` 204/204 dark and armed. If a misaligned-fetch test changes cycle
  count, record it as the intended F-01 effect; a stream change is a stop.
- `cl_checker --fv-strict` on `per_thread_fetch_cl.py`: no new findings.

## 7. Step 2 — C-01, C-05, F-03 (the FTQ insert/full contract)

### Failing tests first

**FTQ-level, `FTQ/test_ftq_full_pending.py` (new):**

1. `test_a_pending_insert_counts_as_full_before_the_edge` — fill to 7, buffer
   one `bac_to_ftq` request, call `is_full(0)` before the edge: true.
2. `test_a_pending_pop_makes_room_only_after_it_applies` — fill to 8, buffer
   one pop, call `is_full(0)`: **true** (the SM applies `push_back` before
   `pop_front`, so a buffered pop cannot serve a same-pass insert); after the
   pop commits, `is_full(0)` is false and `rdy()` is true. See the
   correction below.
3. `test_a_refused_insert_is_counted_and_visible` — fill to 8, call
   `insert(0, req)` directly (ignoring `rdy`), tick, assert
   `ftq_inserts_refused == 1`, the queue did not grow, and the residual law
   still holds.
4. `test_a_normal_fill_never_refuses` — the same fill with no direct-port
   abuse: refused == 0. Plus
   `test_a_control_drop_is_not_counted_as_capacity_refusal` for F-07's
   same-cycle-squash contract.

**BAC-level with the real FTQ, `BACV2/test_bac_v2_ftq_contract.py` (new):**

Build with `real_predict=True`, `real_ftq_status=True` (new harness option;
default false keeps every existing pin byte-identical), L2 on, branch-less
scripted windows, no Fetch attached. Add a test-only helper that un-scripts
`ftq_is_full`/`ftq_is_ready` so BAC reads the real FTQ.

5. `test_the_insert_that_fills_the_ftq_latches_full_in_the_same_cycle` —
   fill to seven with tick requests, then drive the **8th insert on a cycle
   with no tick request** (P9 cannot screen it). Assert `FTQFull`, size 8,
   inserts 8, refused 0; a second no-request cycle adds nothing. This is the
   non-vacuous C-01 pin: against a state-only `is_full`, the 8th insert does
   not latch and the no-request consume hands the SM a ninth entry.
6. `test_a_pop_reopens_the_queue_after_its_shadow_commits` — fill to 8; pop;
   the FTQ shadow shows the pop one tick later and BAC resumes on the
   following tick; inserts 9 and refused 0.
7. `test_a_backpressured_finalize_insert_raises_not_drops` — force
   `dut.ftq_insert.rdy.method = lambda: False` on the consume cycle; expect
   `AssertionError` naming the unchecked-insert law.
8. `test_a_backpressured_generation_insert_raises_not_drops` — the same for
   the L2-off generation path.

### Code

- **FTQ effective count.** Add a local helper:
  `state_count[tid] + pending_inserts_for(tid)`, where both
  `_pending_insert` and `_pending_bac_insert` count. Do **not** subtract
  `_pending_pop_tid`: the SM's `_compute_next` applies `push_back` (Step
  1b) before `pop_front` (Step 5), so a buffered pop cannot make room for a
  same-pass insert. Use the helper in `is_full` and `num_free_entries`.
  `is_ready` is status-based and unchanged; `size` and `is_empty` remain the
  committed diagnostics views.
- **Insert `rdy` must agree with the SM.** `bac_to_ftq_rdy`/`insert_rdy`
  remain `not sm_is_full()` plus the pending-slot test. A pending pop is not
  room until it applies; reporting it as room would make `rdy` true while
  the SM still refuses the entry. The one-cycle pop bubble the review
  accepts is therefore explicit.
- **C-05 asserts.** `assert s.ftq_insert.rdy()` before the insert at
  `bac_v2_cl.py:779` and `:1306`, with a message that names the one-insert
  invariant and points at the real-FTQ test.
- **F-03 counter.** Add `ftq_inserts_refused` (SM `push_back` returned
  INVALID) and `ftq_inserts_dropped_control` (status INVALID or same-cycle
  squash/reset skip) to the pending/state perf pair, reset them, and expose
  both in `get_perf()`. Increment at each of the two apply sites, never at
  the port method.
- **BPU comment.** Update the "cannot be LOST" argument at
  `bpred_unit_v2_cl.py`'s `_notify_ftq_full` / finalize comment to cite C-01
  (pending-inclusive post-insert fullness) and C-05 (caller assert), rather
  than assuming a consumer that checks before taking.

### Spec

- `FTQ_Block_Spec.md` §4.9: replace "queries read committed state" for
  `isFull`/`numFreeEntries` with the pending-insert-inclusive definition.
  State that a pending pop is not subtracted: the SM applies push_back before
  pop_front, and the freed slot is visible after the pop applies. Add a
  row/sentence for the two refusal counters in §4.1a and the perf table.
- `BAC_CL_v2_Block_Spec.md` §3.3/§4.6: the post-insert fullness check is
  pending-inclusive; the insert call is `rdy`-guarded.
- `BPredUnit_CL_v2_Block_Spec.md` §3.3: finalize's stall is driven by a
  level that already includes the buffered insert; no change to the
  `notify_ftq_full` edge.

### Gate

- FTQ, BACV2, BPredUnitV2 suites; the new real-FTQ tests.
- Six streams byte-identical; cycles may move (C-01 removes the one-cycle
  full-release bubble and the refusal).
- `-p-` 204/204 dark and armed; TAGE-armed 204 if the TAGE shard is being
  run in this branch.
- `cl_checker --fv-strict` on `ftq_cl.py`, `bac_v2_cl.py`,
  `bpred_unit_v2_cl.py` (BPU baseline errors unchanged).

## 8. Step 3 — C-02, C-03, C-04 (squash precedence, reset, update port)

### Failing tests first

`BACV2/test_bac_v2_squash_merge.py` (new):

1. `test_a_commit_squash_replaces_a_pending_decode_squash` — hold
   `squash_req` not-ready; issue a decode squash (`dec_bpu_squash`, target
   `0x2000`); it is buffered. Next cycle, while still not-ready, issue a
   commit squash (`bc_commit_squash`, `ci.pc = 0x3000`). Assert the redirect
   is `0x3000`, the retained payload is the commit's, and no decode payload
   reaches the BPU when the port frees; the commit does.
2. `test_a_commit_squash_is_held_after_the_decode_squash_issued_this_cycle` —
   hold the decode pending; on the next cycle free the port **and** present
   the commit, so P0a issues decode first. Assert the commit is buffered, the
   PC is `0x3000`, and the next tick issues the commit (decode, then commit;
   no drop).
3. `test_same_origin_oldest_wins` — two decode (or two commit) events while
   pending: the first payload is retained, the second is dropped.
4. `test_set_pc_drops_a_pending_squash`,
   `test_clear_states_drops_a_pending_squash`,
   `test_deactivate_drops_a_pending_squash` — arm a pending squash, call the
   reset, then free the port and tick; zero BPU squash calls and the PC is
   the reset PC.
5. `BACV2/test_bac_v2_update_port.py`:
   `test_a_backpressured_commit_update_raises` — force
   `dut.update_req.rdy.method = lambda: False` and drive a commit row;
   expect `AssertionError`.
6. `BPredUnitV2/test_bpred_unit_v2_cl.py` (or a small new file):
   `test_the_commit_update_port_is_single_thread_scoped` — construct with
   `cfg_num_threads=2` and call `update_req`; expect the scoped-port
   `AssertionError`.

### Code

- **Pending record.** `_next_pending_squash[tid]` becomes
  `(anchor, squash_type, payload, rc_pc, source)` with
  `source in {COMMIT, DECODE}`. `_issue_squash` gains the source argument;
  `_retry_squash` passes the pending source. The per-tick `issued_tick`
  gains a companion `issued_source` local.
- **P1 commit arm.**
  - If no squash is issued this tick and the pending slot holds a decode
    event: clear the slot and fall through to the normal commit issue path.
    If the commit issues, the decode is gone; if it does not, `_buffer_retry`
    stores the commit. Apply the commit redirect in either case.
  - If a decode event was issued this tick (`issued_source == DECODE`):
    buffer the commit (apply its redirect, set `Squashing`, keep the slot)
    instead of dropping it; it retries next cycle.
  - If a commit event was issued this tick (or a commit is already pending):
    drop the younger commit, as oldest-wins.
- **P3a decode arm.** If anything was issued this tick or the pending slot is
  occupied, drop the younger decode event; it can never supersede a commit.
- **`_buffer_retry` docstring.** Replace the false "redirect applied
  immediately, status does not hold" paragraph with the actual law: the
  redirect is immediate, `Squashing` holds until the slot empties, and the
  BPU event is retried, never dropped.
- **Precedence assertion.** In the supersede arm only, assert
  `new.source == COMMIT and old.source == DECODE`; a decode event replacing
  a commit is a bug. The spec states the older-commit premise that makes the
  commit anchor's free set a superset; no history-list walk is added (the
  block fixtures do not allocate the BPU arena, and a walk would assert on
  their empty state rather than on the model law).
- **C-03 clear.** Add a per-tick `_pending_squash_clear[tid]` flag set by
  `set_pc`, `clear_states`, and `deactivate_thread`. At the top of `up_tick`,
  seed the pending slot to `None` when the flag or `_pending_deactivate[tid]`
  is set, and clear the flag. This runs **before P0a**, so a reset cannot
  re-issue the old squash. `set_pc`/`clear_states` also write
  `_next_pending_squash[tid] = None` for same-tick visibility. The deactivate
  leg keeps its status/PC/FTQ reset.
- **C-04.** At BAC `:876`, `assert s.update_req.rdy()` before the call. At
  BPU `_buffer_update`, assert `s.cfg_num_threads == 1` with the scoped-port
  message. Keep `_update_rdy`'s any-tid reduction; at the supported scope it
  is one tid. State the scope in the spec; do not invent a per-tid port.

### Spec

- `BAC_CL_v2_Block_Spec.md` §3.2/§3.3: the squash merge table gains
  "commit > decode; same-origin oldest wins"; the held-commit case is stated
  as a next-cycle retry. §3.5: `set_pc`, `clearStates`, and deactivate clear
  the pending squash; delete the stale `_next_resteer_ack` /
  `_pending_bac_resteer` references. §1.6: `update_req` is single-thread
  scoped and its `rdy` is checked.
- `BPredUnit_CL_v2_Block_Spec.md` §1.4/§3.3: the BPU sees at most one
  squash per tid per cycle because BAC owns precedence; the update port is
  single-thread scoped. Keep the drain law unchanged.

### Gate

- BACV2 and BPredUnitV2 suites; the new pins.
- Six streams byte-identical (all three items are latent today); `ziccid`
  PASS + no illegal combination.
- `-p-` 204/204 dark and armed; TAGE-armed 204 if available.
- `cl_checker --fv-strict` on `bac_v2_cl.py`, `bpred_unit_v2_cl.py`.

## 9. Step 4 — deletions and hygiene (F-09…F-13, C-10, C-11, §5)

This step must be **behaviour-neutral**. Streams stay byte-identical; if a
stream moves, the deletion was not a deletion.

### F-09 — squash-flush getter

- `FTQCL.get_sq_flush(tid)` returns `(flush_bits, flush_seq)` from committed
  state, exactly the §4.4a contract. Add it as a CalleeIfcCL and keep the
  fields private.
- BPU `_evaluate_sq_pair` calls `ftq.get_sq_flush(tid)` instead of
  `ftq._state_sq_flush_bits[tid]` / `_state_sq_flush_seq[tid]`.
- Tests: FTQ pin that the getter returns the same values as the record for a
  squash (including `bb_idx is None` setting no bit and reset setting no
  record); BPU test that the evaluator still produces the orphan result after
  the getter substitution. A source grep must show no `_state_sq_flush_`
  reference in `bpred_unit_v2_cl.py`.

### F-10 — delete `get_oldest_bpu_anchor` / `find_oldest_bpu_anchor`

- Delete the FTQ callee, its port, and the method docstring (`ftq_cl.py`
  around `:551-607`); delete `StorageManagerCL.find_oldest_bpu_anchor`
  (`storage_manager_cl.py:1609-1624`) and the two module-docstring rows.
- Delete or rewrite the FTQ tests that call it:
  `test_ftq_cl_spec_alignment.py` (the "Difference 4" block and the
  fallback test) and `test_ftq_cl_spec_v3_window.py` §8. Replace with
  `assert not hasattr(ftq, "get_oldest_bpu_anchor")`.
- Keep `test_bac_v2_cl.py:603-613`'s absence guard for
  `ftq_get_oldest_bpu_anchor`.

### F-11 — retire `NoGoodAddr`

- Delete `FetchStatus.NoGoodAddr = 12` and `_is_valid_paddr`
  (`per_thread_fetch_cl.py:216`, `:3389-3397`). Leave 12 as a deliberate
  hole with a comment, alongside the existing 11 hole; do not renumber a wire
  width silently.
- Tests: replace `NoGoodAddr` with `QuiescePending` in
  `test_fetch_cl.py` (F-32, F-35, F-80) and in
  `test_per_thread_fetch_cl.py`; delete PT-280 (duplicate of the
  QuiescePending test), restate PT-282 as
  `test_quiesce_pending_exits_on_squash`, and restate PT-41 as
  "12 is retired and `NoGoodAddr` is absent."

### F-12 — delete the three dead controls

1. `_pending_predicted_branch` (`:612`), the walk check (`:1670-1671`), the
   getter/setter (`:3142-3143`, `:3176-3182`), all resets, and the
   `TestPredictedBranch` tests (PT-290/291). The FT terminal law already
   ends the walk. Keep the response field `pt_new_predicted_branch` as a
   constant-False interface field (it has serialization and no consumer;
   removing the carrier is wider than F-12 authorizes), and correct its doc
   to say "retired; always false." Remove the getter assertions at
   `test_per_thread_fetch_cl.py:151`/`:201` rather than inventing a new
   value for them.
2. The vacuous `pt_icache_req_valid` veto in `_request_next_ft`
   (`:2243-2244`). Keep the response field and its FetchCL consumer; only
   the self-veto on a freshly built request goes.
3. `StorageManagerCL.find_oldest_bpu_anchor` (`:1609-1624`) and its
   docstring (the non-branch inheritance rule is v1; v2 stamps every FT).

### F-13 — delete the dead txn_id counters

- Delete `_pending_next_next_txn_id` (`:432`), `_state_next_txn_id`
  (`:457`), their reset/latch lines (`:789`, `:814`, `:961`, `:3287`), and
  the comments at `:2977`/`:3016`. The normative law is index-is-`txn_id`;
  no-free-while-outstanding remains the safety law. State in the commit that
  the counter was not a guard.

### C-10 — `_slots_bitmap` parameter

- Drop the unused `min_inst_size` argument (`bac_v2_cl.py:113`) and the
  `MIN_INST_SIZE` argument at the one call (`:1317`). The mask is
  `1 << rec.offset`.

### C-11 — hygiene

- Fix the duplicate "2." in `_decode_type0_anchor`'s docstring
  (`bac_v2_cl.py:488-503`).
- Delete `BACTickResp` (`interfaces/bac_ctrl_ifc.py`), its import in
  `bac_v2_cl.py`/`frontend_cl.py`, and the never-returned
  `_next_status_change`/`_next_activity` fields and writes. Keep the local
  `status_change` used by the transition logic.
- Correct `_buffer_retry`'s docstring (with C-02's code; if C-02 already
  landed, verify it).
- Align the BAC §2.1 `_num_taken` row with the code comment: it is a per-tick
  local budget, not a register.
- Fix the BAC §1.2 `ftq_squash` sentence: it is a full per-tid clear, not a
  "flush ≥ squash_pc's FT". Do not change the clear.
- §5 comment rot: FTQ "HW encoding: Invalid=0, Valid=1, Locked=2" (Locked is
  gone); any head-register / `read_head` / SRAM-bubble comment; FetchCL Step 7
  "Pop FTQ head entry after consuming its fetch target range" (the pop is at
  the fill); `set_predicted_branch` docstring (goes with F-12); the
  `fd_inst_fetch_tick` "Set by FetchCL" comment (nothing sets it; it is
  carried at 0 per G10b).
- Distinguish historical statements from stale ones: a sentence that records
  a deletion is allowed; a present-tense sentence describing a deleted
  mechanism is not. Use the supersession notice style the project already
  uses.

### Gate

- Fetch, FTQ, BPU, BACV2, FrontEnd suites. The deleted tests are named in the
  commit; every remaining test passes. A new failure is a regression.
- Six streams byte-identical; `ziccid` PASS + no illegal combination.
- `-p-` 204/204 dark and armed.
- `cl_checker --fv-strict` on all changed model files.
- `spec_law_scan.py` clean.

## 10. Step 5 — remaining spec/doc corrections (C-06…C-09, C-11)

### C-06 — Assertion A downgrade (no code)

- `BAC_CL_v2_Block_Spec.md` §0.1/§3.3: replace "Assertion A must be
  ENFORCED, not assumed" and "both must hold" with:
  - the producer obligation: every commit event carries the committing
    instruction's own stamped row;
  - the consumer check: validity is enforced at producer and consumer;
    reachability is a liveness check, not an identity check;
  - the residual risk: a live-but-wrong row passes; no identity token is
    added in this package.
- `BPredUnit_CL_v2_Block_Spec.md` §3.3: the same wording at `_do_update`.
- Add a short code comment at BPU `_do_update` stating exactly what is
  checked (non-`None`, live row, reachability) and what is assumed.

### C-07 — corrective payload (no code)

- BAC §1.5: remove `bc_is_call` from the "forwarded verbatim" list (the
  carrier has no such field; call-ness is recovered from `branch_type`).
- State the units at each boundary: bytes on the commit bundle, the 0/1 enum
  on `BPUSquashReq`, and the conversion site.
- Record the dormant risk: a future consumer of the squash payload must not
  treat the hardcoded `False` as a real call bit.

### C-08 — key-form guard tool

- Strengthen `BPredUnitV2/test_spec_last2byte_keying.py`: strip all
  whitespace in `_norm` and add variable-agnostic regex shapes matching
  `*PC - *BASE >> 1`, including dotted names and parentheses
  (`Z.pc - R.ft_wbase`, `(PC - WINDOW_BASE)`, `PC-WINDOW_BASE`). Add
  positive/negative unit tests for the shape: the start form matches, the
  key form (`key - R.ft_wbase`) does not.
- Run the strengthened guard **before** fixing the spec: it must fail on
  BPU §3.4 step 2 (`ft_off = (Z.pc - R.ft_wbase) >> 1`) and on any BAC §4.2
  hit it finds. Record the failing output as the non-vacuity witness.
- Rewrite those rows in key form (`ft_off = (key(Z) - R.ft_wbase) >> 1`,
  with `key(Z) = _last2byte_key(Z.pc, Z.inst_size)`), then the guard is
  green. Do not change `_member_ft_off`; it is already key-based.

### C-09 — associative query hardware form (no code)

- BAC §1.3/§1.6: state that `bb_idx_covering_pc` is an 8-entry range compare
  (fine as hardware) and that `hist_is_reachable` is assertion-only in RTL,
  with the ordered-ring/head-tail form or an explicit CAM cost. Do not make
  the CL walk functional.

### C-11 spec-only rows

- BAC §2.1 `_num_taken`: state it is a local wire (0..1), not state.
- BAC §1.2 `ftq_squash`: full per-tid clear.
- Delete the stale v1 `_next_resteer_ack` / `_pending_bac_resteer`
  references in §3.5.

### Status and glossary

- `CONTEXT.md`: add **Pending-inclusive fullness**, **Squash source
  precedence**, and **Provisional FTQ occupancy** only if the terms are not
  already covered; do not restate code.
- `docs/status.md`: one entry per step with the commands and numbers, the
  baseline counts, the new pin names, the 204 rows, the stream hashes,
  and the deferred F-04/F-05 scope. Record C-01's cycle effect and any
  F-01 fault-test cycle change explicitly; do not quote a cross-tree cycle
  delta without byte-identical streams.

## 11. Verification matrix

| Gate | When | Pass condition |
|---|---|---|
| Fetch suite | Steps 1, 4 | New pins pass; no failure outside the Step 0 baseline; Step 4 removes the stale pins it owns |
| FTQ suite | Steps 2, 4 | New pending/full/refusal pins pass; F-09 getter pin; F-10 absence pin |
| BACV2 suite | Steps 2, 3, 4 | Real-FTQ full test, precedence/reset/update pins; existing pins unchanged except stated test restatements |
| BPredUnitV2 suite | Steps 2, 3, 4 | No new failures; TAGE suite unaffected (if present) |
| FrontEnd/ICache/Decode/Commit/O3Control/Testbench | Steps 2–4 | No new failures; ICache unchanged but run because it is always part of the front-end gate |
| `cl_checker --fv-strict` | every step | No new errors/warnings; BPU baseline 39/3/27 unchanged |
| `spec_law_scan.py` | Steps 4–5 | clean |
| six streams | Steps 1–4 | five byte-identical; `ziccid` PASS + illegal combination never committed |
| `-p-` 204 | Step 1 (after), Step 2, Step 3, Step 4 | 204/204 dark and armed; any change explained by a named step |
| TAGE-armed 204 | Step 2/3 if the shard is available | 204/204; record separately from dark/armed |

Commands:

```bash
cd src/cpu/pyo3/pymtl3/o3-block-tests/<Dir> && \
  PYTHONDONTWRITEBYTECODE=1 /home/chenpeng/gem5/venv/bin/python -m pytest -q

cd src/cpu/pyo3 && PATH=/home/chenpeng/gem5/venv/bin:$PATH ./run_regression_status.sh
cd src/cpu/pyo3 && PYO3_L2=1 PATH=/home/chenpeng/gem5/venv/bin:$PATH ./run_regression_status.sh

cd src/cpu/pyo3/pymtl3 && /home/chenpeng/gem5/venv/bin/python -m cl_checker --fv-strict \
  o3/bac_v2_cl.py o3/bpred_unit_v2_cl.py o3/ftq_cl.py o3/storage_manager_cl.py \
  o3/per_thread_fetch_cl.py o3/fetch_cl.py \
  o3/interfaces/bac_ctrl_ifc.py o3/interfaces/ftq_ctrl_ifc.py \
  o3/interfaces/per_thread_fetch_ifc.py

cd src/cpu/pyo3 && /home/chenpeng/gem5/venv/bin/python tools/spec_law_scan.py
```

Streams use the Step 0 command. Do not compare cycle counts across trees
without the byte-identical stream check.

## 12. Risks and stop conditions

- **C-01 effective-count formula.** It assumes `up_ftq_sm` has not yet
  consumed the pending slots when `is_full` is called (the `M(bac_to_ftq) <
  U(up_ftq_sm)` edge). If a call site can read after that pass, the count is
  short. The real-FTQ tests cover the BAC ordering; a new call site must
  respect the same edge. Stop and report if a test finds double counting.
- **C-01 `rdy` vs pop.** If `bac_to_ftq_rdy` still uses committed
  `sm_is_full` alone, the same-cycle pop+insert test will raise on C-05's
  assert. That is the intended detector; fix the rdy projection, not the
  assert.
- **C-02 held commit.** The held case issues two BPU squashes on consecutive
  cycles (decode, then commit). That is legal and tested; if the BPU's
  one-outstanding rule makes the second impossible, stop and report, do not
  drop the commit.
- **F-01 seal.** The IALIGN arm now sets `TrapPending`; a test that expects
  multiple fault DynInsts on a misaligned stream changes correctly. Do not
  preserve the old count.
- **F-02 top slot.** The guard change is one character; the test is the
  proof. If the allocation returns a different slot first, the test is
  wrong, not the fix.
- **Deletion step.** If any stream moves, a deletion changed behaviour.
  Revert it and find the hidden use; do not accept a stream delta as
  "expected".
- **F-04/F-05.** If any fix tempts a partial SMT guard, stop: the scope is
  single-thread and the TODO is explicit.

## 13. Definition of done

1. F-01 and F-02 are closed with their pins.
2. C-01/C-05/F-03 land together; the real-FTQ test shows the 8th insert
   latches full, no ninth insert, no refusal.
3. C-02/C-03/C-04 land with precedence/reset/update pins; commit-over-decode
   and the held-commit case are tested.
4. F-09/F-10/F-11/F-12/F-13, C-10 and C-11 are deleted/restated, and the
   streams do not move.
5. C-06/C-07/C-08/C-09 and the C-11 spec rows are corrected; the key-form
   guard is proven to fail on the old text before it passes.
6. Suites and `cl_checker` are at baseline or better; `spec_law_scan` clean.
7. `-p-` 204/204 dark and armed; streams recorded; `status.md` carries the
   exact commands and numbers.
8. F-04/F-05 and the multi-thread TODO remain explicitly deferred. Nothing in
   this package claims SMT correctness.

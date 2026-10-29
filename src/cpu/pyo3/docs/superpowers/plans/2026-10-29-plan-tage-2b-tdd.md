# TAGE v2 (phase 2B) — TDD implementation plan

**Date:** 2026-10-29
**Spec:** BPU v2 §1.6.2a (the normative target); ADR-0049 §10/§11;
ADR-0050 D3/D4/D5; plan-set S16/S17/S21b.
**Status:** TAGE-1…5, the stage-2/stage-3 split, the `TageV2CL` component,
BPU selection and the component's path ownership landed (103 TAGE tests: 25
core + 13 storage + 13 select + 17 training + 12 checkpoint/path + 8
read/select split + 9 component + 6 path-component; BPU suite 674 passed + 1
xfail). TAGE requires `L2Enable = true` and `predict_latency = 4`; the
reject-only pins are restated as selection pins. The component is
`cl_checker --fv-strict` clean with 8 documented waivers. The BPU's
accept/result wiring and the L1-owned checkpoint payload remain.

## Rules

1. **Test first.** Every production function/behavior is watched RED before
   it is written; RED is recorded in the increment report, not just claimed.
2. **One behavior per test**, named for the spec rule it pins; expected
   values are recomputed independently in the test where the arithmetic
   allows it.
3. **Minimal code to green.** No feature beyond the current test; refactor
   only while green.
4. **No diagnostics in the merge.** Env-gated probes are throwaway.
5. **Per-directory pytest session** (Trap #30), `cl_checker --fv-strict` on
   every changed model file, and `spec_law_scan --dir docs/block_spec_cl`
   after any spec edit.
6. **Cross-tree oracle = the committed stream** (ADR-0053). Cycle counts are
   only read from a matched same-tree pair, and never as causal evidence.
7. The spec is authoritative. A test that contradicts §1.6.2a is a spec gap
   to report, not a test to relax.

## Increments

### TAGE-1 — core contract (LANDED 2026-10-29)

`o3/tage_v2_cl.py`: `path_push`, `path_fold`, `path_folds`, `rotl10`,
`tage_bank`, `tage_within`, `tage_index`, `tage_tag`, `tage_base_index`, and
the geometry constants. `test_tage_v2_core.py`: 25 tests — ladder/geometry,
10-bit push and 400-bit wrap, H_i folds for every ladder length, G_i rotate,
16-slot bank conflict-freeness, bank unchanged by history, within/index/tag/
base formulas, the S21 2-byte pair, and the H_i-vs-bank separation.

Gate: `25 passed`, watched RED first (module missing, then `NotImplementedError`).

### TAGE-2 — table storage and the bank write buffers (LANDED 2026-10-29)

`TageEntry` (valid/tag12/counter2/useful2), `TageTables` (8 × 1024 tagged +
1024 × 2 b base, 32 banks, 4-entry per-bank buffers, read-first + bypass,
atomic multi-array enqueue, explicit drain). `test_tage_v2_tables.py`: 13
tests — invalid read; buffered write bypasses; full bank refuses the whole
event and leaves other targets untouched; writes to one cell merge and do not
consume depth; drain moves the oldest entry and only one; same-bank different
cells do not merge; base array has its own buffers; field widths reject
over-wide entries; default geometry is the spec's.

Gate: 13 passed, watched RED first (missing classes, then `NotImplementedError`).

### TAGE-3 — window read and select (LANDED 2026-10-29)

`select_slot`/`select_window` read the 16 slots × 9 arrays through the banked
tables, merge the buffers, form the 12-bit tag, select provider/alternate/base
by longest match, emit the final 2-bit counter, the D6 sat sample and the
per-slot snapshot. `test_tage_v2_select.py`: 13 tests — all-base window;
one-match provider; longest match and next-match alternate; base fallback;
tag mismatch; same-cycle buffered visibility; provider value over base; slot
order; per-table `H_i`; provider index; base prediction bit; strict D6 sat;
alternate identity.

Gate: 13 passed; TAGE-1/2 still green (51 total).

### TAGE-4 — training policy (LANDED 2026-10-29)

Provider/base counter updates, useful on provider/alternate disagreement,
mispredict-only allocation in the two longest non-provider not-useful tables,
`uroom` 0..2, weak-actual new counter, `useful = 0`, D6 provider-write-only
(entry read still charged), interior-member recompute from the checkpoint
`H_i`, provider identity recompute, base-provider three-write corner.
`test_tage_v2_train.py`: 17 tests — counter steps, useful up/down/saturation,
agreement no-op, mispredict allocation and tags, `uroom` skips, no allocation
on correct, base provider, D6 withhold/useful/mispredict/base, interior
recompute, atomic refusal and retry.

Gate: 17 passed; TAGE-1/2/3 still green.

### TAGE-5 — path/checkpoint contract (LANDED 2026-10-29)

`TageCheckpoint` (raw P, H_i, GHR, terminal provider/alternate/sat/base),
`checkpoint_alloc`/`checkpoint_terminal`, `corrective_path`, and
`PathHistory` (front/lookahead raw P, stage-1 lookahead, finalize front,
retry restore, squash restore). `test_tage_v2_checkpoint.py`: 12 tests —
payload 568/576 bits, allocation image, stage-4 terminal-only, H0 reader vs
live folds, corrective re-application, stage-1/finalize/retry/squash motion,
pre-advance checkpoint path.

Gate: 12 passed; TAGE-1…4 still green (80 total). The L1-owned checkpoint
store and its generalized reader/writer wiring belong to TAGE-6.

### TAGE-6a — stage-2 read / stage-3 select split (LANDED 2026-10-29)

`SlotReads` + `read_slot`/`read_window` (stage 2: indices, expected tags,
table entries, base index/counter) and `select_slot_reads`/
`select_window_reads` (stage 3: compare the registered tags, select). The
`select_slot`/`select_window` composition is unchanged, so the earlier select
and training tests pin the same law. `test_tage_v2_reads.py`: 8 tests —
per-table index/tag, base index/counter, buffer merge, 16-slot window,
registered-read select equals the composition, a later table change does not
alter a registered snapshot, and the read is per slot not per BTB member.

Gate: 8 passed; all 88 TAGE tests green.

### TAGE-6b — the `TageV2CL` component (LANDED 2026-10-29)

`TageV2CL` wraps the pure stages in the CL pipeline: stage 1 index/tag
formation at the call, stage 2 read, stage 3 select, stage 4 the BPU's
finalize. `window_at`, `window_result`, `train_req` and `counter_at` are the
ports; the result is held until `window_result` consumes it, a full pipeline
lowers `window_at.rdy()`, and a refused train returns `False` without mutating
anything. `test_tage_v2_component.py`: 9 tests — result latency, in-order
results, held-result backpressure, terminal snapshot, `counter_at`, train
update, refused-then-retried train, train visibility to the next window, and
reset. `cl_checker --fv-strict`: no violations (5 waivers: the window/train
`rdy` functions are local and event-aware, and `TageTables` is a plain data
structure rather than a component).

Gate: 9 passed; all 97 TAGE tests green; fv-strict clean. The BPU transport,
the L1-owned 576-bit checkpoint wiring are TAGE-6c.

### TAGE-6c.1 — BPU selection (LANDED 2026-10-29)

`cfg_cpred_l2_type = "TAGE"` now instantiates `TageV2CL` instead of raising.
The construct requires `L2Enable = true` and `predict_latency = 4`; the BPU
wires `window_at`, the new `window_result`, `train_req` and `counter_at`. The
two phase-2B rejection pins are restated: the latency-2 and dark-transport
configurations raise, and the legal one constructs the TAGE child. The
`U(up_process) < U(cpred_l2.up_process)` edge stays gshare/bimodal-only until
6c.2 owns the TAGE ordering.

Gate: the three selection pins pass; the full BPredUnitV2 suite is 668 passed
+ 1 xfail. TAGE is selectable but not yet runnable end-to-end: the finalize
transport reads `window_result` and the checkpoint wiring in 6c.2.

### TAGE-6c.2a — TAGE path ownership (LANDED 2026-10-29)

`TageV2CL` now owns the path registers. `window_at(keys, count, image,
path_mode=True)` uses the pre-advance lookahead folds for the stage-1 image and
advances the lookahead by the accepted FT's branch keys; `finalize_path` pushes
the final keys onto the front; `retry_path` restores the lookahead from the
front; `squash_path` restores both from the checkpoint and re-applies the
leading members + Z; `checkpoint_image` returns the pre-advance front and its
folds. Every `WindowResult` carries the pre-advance `h_i` for the checkpoint.
`test_tage_v2_path_component.py`: 6 tests — pre-advance image, successive
windows, finalize front, retry, checkpoint image, squash.

Gate: 6 passed; all 103 TAGE tests green; BPU suite 674 + 1 xfail;
`cl_checker --fv-strict` clean (8 waivers: the event-aware accept/train rdys,
the plain-data table methods, and the one pending accept slot).

### TAGE-6c.2b — BPU accept/result transport (LANDED 2026-10-29)

Scope, in order: (1) expose the TAGE update blocks so the BPU's
`U(up_process) < U(cpred_l2.up_process)` edge applies; (2) at the BPU accept,
call `window_at(keys, count, branch_keys, path_mode=True)` with the FT's L1
BTB member keys; (3) at finalize, replace the combinational `window_at` read
with `window_result()` for the per-member `l2vals`, and call `finalize_path`
with the final member keys; (4) on §3.9 retry, call `retry_path`.

**As built.** The accept is captured in `predict_ft` as
`_pending_tage_req[tid] = (wkeys[16], resident_member_keys)`, and issued by
`_issue_tage_accepts()` at the END of the BPU's `up_process`, **after** the
finalize loop (choice (a) of the ordering blocker below). `_vet_l2_members`
consumes exactly one `window_result()` per finalized window — including the
L2-miss abstention and the branch-less window, or the stage-3 hold would
outlive its claimant — and `finalize_path` receives the FT's final resident
keys (fixed-size build, then slice; no `append` in the block). §3.9 retry
calls `retry_path`. The TAGE train is skipped in `_train_both_tables` until
6c.3 supplies the checkpoint reader.

**The edge is load-bearing and was measured failing without it.** The accept
is buffered inside `up_process` while the TAGE's own `up_process` consumes it;
if that block is free to run first, the accept enters stage 1 one cycle late
and the latency-4 result misses the finalize: the transport pin failed with
`window_result() is None` inside `_vet_l2_members`. The BPU now carries
`U(up_process) < U(cpred_l2.up_process)` for every L2 engine.

**Transport kill (a squash or a retry voids accepted windows).** The BPU's
ring and the TAGE pipeline shadow each other, and emptying only the ring left
a killed younger window's stage-3 result for the next finalize. The TAGE gains
`flush_pipeline` (a command that empties stages 1-3 and drops a pending
accept), and `window_at.rdy()` treats a pending flush as a free pipeline, so
the accept issued after the kill in the same pass survives. It is called at
all three sites: the in-tick void branch (`_flush_tage_pipeline`, for BAC's
squash/resteer cadence), the between-tick void applied by `up_commit` (which
may not call a child port, so it publishes `_state_tage_flush_owed` and
`up_process` pays it), and `_do_retry` (a retry kills the younger windows).
A void and a fresh accept may share a pass legitimately — BAC applies the
squash before generating the new stream — but a **retry** is decided after
BAC has already generated this cycle's younger window, so `_do_retry` also
drops that buffered accept (`_pending_tage_req[tid] = None`); without it the
TAGE holds a result for a window the ring has already killed.
The squash's *path* restore is still 6c.3; until then a commit squash leaves
the TAGE path stale (prediction accuracy, not architecture).

**Single-thread boundary.** The TAGE's `front`/`lookahead` and its
retry/squash command slots are thread state (§7.1) but phase 2B builds one
copy, and a second thread would interleave two FT streams through it. The BPU
refuses `cfg_num_threads != 1` with TAGE; the checkpoint payload is already
per-thread, and the path split belongs to 6c.3.

Pins: `test_a_tage_window_flows_accept_to_finalize`,
`test_a_branch_less_window_still_consumes_its_tage_result`,
`test_a_squash_flushes_the_tage_pipeline_before_the_next_accept` (two-window
witness: A finalizes, B is stranded by the squash, C must read its own seeded
image; falsified by disabling the owed flush),
`test_a_retry_drops_the_younger_window_it_kills` (a shape retry with a
same-pass younger accept; falsified by disabling the drop),
`test_tage_refuses_multiple_threads_until_its_path_is_per_thread`, and the two
component flush pins (`test_a_flush_discards_the_in_flight_result_and_frees_the_port`,
`test_a_window_accepted_in_the_flush_cycle_survives_it`).

Gate: TAGE suite **109 passed + 1 xfail** (the due-gate pin stays xfail until
the composed 6c.4 order); BPredUnitV2 **681 passed + 2 xfailed**;
`cl_checker --fv-strict` TAGE clean (9 waivers) and BPU **39 errors / 3
warnings / 27 waivers**, the canonical verdict (the two new findings it
raised — R20 on `_pending_tage_req` and R24 on `append` — were fixed in
place; R33 is waived for the one construct-level string decode).

Plan-check history (kept for the record):
- `TageV2CL.up_process`/`up_tage` were construct-local; the construct now
  exposes both and the BPU edge applies (674 + 1 xfail at that step).
- **Transport ordering.** `predict_ft` runs before the BPU's finalize, so a
  callee-time `window_at` sees the due window's result as still held; choice
  (a) — buffer at the callee, issue after `_do_finalize` — is what landed.
- `_vet_l2_members` used the combinational `window_at`; it now branches on the
  engine and reads `window_result` for TAGE.
- The checkpoint payload/train adapter/commit-squash restore remain 6c.3.

### TAGE-6c.3a — the L1-owned checkpoint payload (LANDED 2026-10-29)

The entry stays L1-owned: `chkpt_alloc` still stores `(valid, ghr)` on the ANB
entry-alloc path, unchanged for gshare/bimodal. At the **same** finalize the
TAGE's stage 4 completes the entry it just allocated:

- the pre-window raw `P` from `cpred_l2.checkpoint_image()` (read before
  `finalize_path` advances the front);
- its `H_i` — the consumed `window_result.h_i`, i.e. **the image the read
  used** (I1).  It equals `folds(P)` in the steady state; an early version
  asserted that, and the composed trap tests (`rv64si-p-scall/dirty`,
  `rv64ua-p-lrsc`) proved it too strong: a type-0 bulk squash leaves the
  lookahead stale (the open item below), so the carried image and the committed
  front's folds can legitimately differ.  The resolve names the carried image;
  `P` stays the committed front for the corrective;
- the accept-time GHR (`w["tag_image"]`, I1); and
- the stage-3 terminal map for `w["terminal_slot"]` via
  `checkpoint_terminal`, or the allocation image alone for an all-NT window.

The stored entry becomes `(valid, ghr, map)`, so `chkpt_ghr_at` — and every
gshare/bimodal consumer — reads exactly the value the alloc wrote; the map is
a `TageCheckpoint`. New ports: `chkpt_write` on the L1 owner engines (forwarding
`StorageManager.write_entry`), the BPU's `cpred_chkpt_write`, and the TAGE
`checkpoint_image` caller. `_vet_l2_members` now returns the consumed
`window_result` as its ninth value so finalize can snapshot the terminal.
A continuing (non-allocating) window does not rewrite the row's checkpoint.

Pins: `test_the_finalize_writes_the_pre_window_path_and_the_terminal_map` and
`test_a_later_row_stores_the_front_advanced_by_the_earlier_row` (two windows,
the second implicitly uses GHR=1 and its own path image). Gate: BPU **683
passed + 2 xfailed**; checker gshare 0 errors / 26 warnings (baseline 27),
bimodal and TAGE clean, BPU canonical.

### TAGE-6c.3b — the resolve train adapter + D5 hold (LANDED 2026-10-29)

The TAGE's port is now the spec's shape with the D6 sample:
`train_req(key, taken, ckpt_idx, d6_sat=False)`. It reads the L1-owned map at
`ckpt_idx` through the construct-injected reader (`cfg_chkpt_reader`, wired to
the BPU's `_shared_chkpt_payload` -> the L1's `chkpt_payload_at`), uses the
map's `H_i` as the event's image (I1), derives `predicted_taken` from the
TAGE's own selected counter, and recomputes provider/alternate from the tables
(S16). The pure `plan_train`/`train_resolve` keep their 8-argument form.

The BPU's TAGE leg in `_train_both_tables` sends the event once per resolve.
The row's D6 bit is passed as `d6_sat` rather than filtering the event: the L1
leg keeps the pair-level filter (its write is withheld), while the TAGE applies
**provider-only** withholding and still executes the useful update, both
allocations and the base (spec §5). Consequently the pair-skew census is
gshare-only — "L1 filtered, TAGE executed" is the designed D6 behaviour, not a
skew. A refused event (bank buffers full) is **held** in
`_state_pending_tage_train[tid]` and re-offered ahead of the next resolve; a
second refusal while the slot is held is the should-never-fire
`cpred_l2_train_skid_full` (the composed rates make it unreachable: one resolve
per cycle, every bank drains one entry per cycle, and a bank needs at most one
slot per event).

The TAGE also exposes `chkpt_path_at(tid, idx) -> {P, H_i}` for 6c.3c.

Pins: `test_a_train_indexes_at_the_checkpoints_h_i_image` (component),
`test_a_resolve_trains_the_tage_at_the_rows_checkpoint_image` (the live front
after finalize is a different image, so a live read would miss the provider),
and `test_a_refused_tage_train_is_held_and_reoffered`; the last two were
falsified by disabling the TAGE leg / the hold. Gate: BPU **686 passed + 2
xfailed**; checker gshare 0/26, bimodal and TAGE clean, BPU canonical.

### TAGE-6c.3c — the corrective raw-P restore (LANDED 2026-10-29)

A type-1 squash now repairs the TAGE path in `_do_squash`, next to `g'`: read
the anchor row's map (`cpred_chkpt_payload`), collect the row's resident keys
with slot < Z's guarded slot (`_member_ft_off`) in program order (fixed-size
build + count), and call the TAGE's `squash_path(map, leading_keys,
last2byte_key(z_pc, z_size))`. The TAGE's ff restores
`front = corrective(P, leading, z_key)` and `lookahead = front` — the path
analogue of `g'`, and the same leading-member set the `k_cnt + 1` GHR push
counts.

A **type-0 bulk squash** has no Z to re-apply; it keeps the pipeline flush
(the void) and leaves the path at its speculative value, which is an
accuracy-only staleness on traps/redirects, not an architectural one. If the
spec's §6 "a squash's path repair" is meant to include type 0, that needs a
Z-less restore rule (`P` + leading keys before the resume, no push) — recorded
as an open spec question, not implemented speculatively.

Pin: `test_a_corrective_restores_the_tage_path_from_the_anchor_map` (two-member
window, Z = the interior; the restored path is `push(0, z_key)`, not the
post-finalize `push(k_int, k_term)`); falsified by disabling the call. Gate:
BPU **687 passed + 2 xfailed**; checkers at baseline.

### TAGE-6c.4 — composed TAGE-L2 (LANDED, accuracy measured 2026-10-29)

**Configuration path.** `cfg_cpred_l2_type` now travels TB -> `O3CoreCL` ->
`FrontendV2` -> `BACV2` -> `BPredUnitV2CL` (the BAC already accepted it; the
three parents did not pass it). The worker gains `--cpred-l2-type` and the
regression runner `PYO3_L2_TYPE` (with `PYO3_L2=4`); `run_o3_trace.py` gains
`--cpred-l2-type` and `--l2`, and TAGE implies `L2Enable + predict_latency 4`.
The trace harness passes both through the bare-metal TB, so the committed
streams are comparable across engines.

**The shared-pipeline admission gate (a real defect the composed benchmarks
found).** The first composed `memcpy`/`median` runs asserted at
`window_at.rdy()` inside `_issue_tage_accepts`. The due gate admitted the 4th
accept whenever the eldest ring window was due, but a due finalize can still
**stall** (FTQ full / no entry coverage); the TAGE's held result then keeps the
pipe full and the accept has nowhere to go. `_tage_accept_admissible(tid)` now
answers the accept question the way the issue site sees it: room **now**, or
the pass's finalize will consume the held result — the eldest is due
(`age + 1 >= bound`) **and** the finalize is not stalled on the terms it will
test (`_pending_ftq_full` / `_can_cover_entry`). Exposed and pinned by
`test_the_accept_gate_refuses_when_a_full_pipe_cannot_be_drained`.

**Streams.** Normalized by dropping `seq=`, the physical-register suffix
`(reg=Ppid)`, and the final `# HALTED cyc=` line (the architectural fields are
PC/register/value). All runs PASS:

| program | engine pair | cycles | stream |
|---|---|---|---|
| `rv64ui-p-add` | dark gshare vs TAGE | 2463 -> 2523 | identical |
| `rv64uc-p-rvc` | dark gshare vs TAGE | 1720 -> 1605 | identical |
| `memcpy` | armed gshare vs TAGE | 37,870 -> **37,619** | identical (42,859 lines) |
| `median` | armed gshare vs TAGE | 49,789 -> **55,067** | identical (18,289 lines) |

**The path truncation (a real bug the composed A/B exposed).** The TAGE was
advancing the raw-P path with **every BTB record in the window**, but the FT is
truncated at its terminal (§3.1 step 5's GHR law) — post-terminal PCs are dead.
Both the accept-time member keys and the finalize's `fkeys` now stop at the
terminal (`i <= terminal_idx` / `slot <= terminal_slot`); a branch-less window
still captures its (empty-path) TAGE request in its own early-return arm.
This is pinned twice, at the lookahead (accept leg) and at the front (finalize
leg), and each half was falsified by restoring the untruncated keys.  It cut
median's retry storm (3,770 -> 3,284) but did not remove it.

**Accuracy (the A/B this plan owed), median, armed pair, post-truncation:**

| counter | gshare L2 | TAGE |
|---|---|---|
| FTs predicted | 35,320 | 28,717 |
| mispredict squashes | 2,780 | **2,986** |
| fills issued by a retry | 0 | **3,284** |
| trains withheld by D6 | 2,011 | 1,507 |

The TAGE is **0.66% faster on memcpy and 10.6% slower on median** than the
armed gshare (was 18.2% before the path fix). The median shape is still a
retry storm: the TAGE's L2 direction disagrees with the L1 provisional often
enough to re-form 3,284 windows, and its mispredict count is higher even though
the training-event count is the same. That is a real accuracy cost, not a
correctness defect (the streams are identical). The next investigation is the
S17 owed test — `uroom == 0` on mispredicts and long-run useful-bit
saturation — plus whether the L1-fill / retry loop is converging at all under
two different algorithms. No adaptive useful reset is added speculatively.

**Type-0 squash consequence (found by the 204, fixed by softening the map
law).** The 204 TAGE set first died on `rv64si-p-scall` / `dirty` / `lrsc` at
the `folds(P) == carried H_i` assertion: a trap/redirect (type-0) leaves the
lookahead stale (the open item recorded under 6c.3c), so the next window's
carried image is not `folds(front)`. The map now stores the carried `H_i` (the
read's image) and keeps `P` for the corrective; the resolve uses the former.
The three trap tests then pass (scall 1,507; dirty 2,404; lrsc 17,056 cycles)
with the correct `EXIT=1`. The type-0 path repair itself remains the open spec
question.

**Final `-p-` gates, all on the same frozen tree and venv PATH:**

| set | command | result |
|---|---|---|
| dark (one-cycle) | `./run_regression_status.sh` | **204/204 PASS** |
| gshare L2 armed | `PYO3_L2=4 ./run_regression_status.sh` | **204/204 PASS** |
| TAGE L2 armed | `PYO3_L2=4 PYO3_L2_TYPE=TAGE ./run_regression_status.sh` | **204/204 PASS** |

Every TAGE row names `l2=4 l2type=TAGE`. The TAGE changes are gated by
`_cfg_cpred_l2_is_tage`, and the gshare/bimodal checkpoint payload keeps its
`(valid, ghr)` prefix, so the two older sets are behaviour-neutral as well as
passing.

### TAGE-6 — four-stage pipeline and BPU transport

Stage 1 accept+index; stage 2 banked read; stage 3 select+snapshot; stage 4
finalize; `predict_latency = 4`; in-flight/skid 4; the train hold/retry, the
active-bank port rule, and the stage-3 → stage-4 carrying registers.
`test_tage_v2_pipeline.py` + the BPU transport tests.

Tests: one window per cycle at stage 1; the response is valid exactly at
stage 3; a window at the in-flight bound deasserts `ready`; a held train is
re-offered and never dropped; a hot-window write drains (bubble, no loss);
the stage-3 values are the stage-4 fill values; a late response is never
misattributed.

Gate: TAGE-6 tests + Fetch/FTQ/ICache/BACV2/FrontEnd suites unaffected.

### TAGE-7 — composition and gates

`cfg_cpred_l2_type = "TAGE"` selection, L1/L2 triple, retry, fill,
abstention, `L1 ⊆ L2`, the composed TAGE-L2 with L1 gshare/bimodal.
`test_tage_v2_composed.py`.

Final gates: per-directory suites; `-p-` 204 dark and armed; the six ELF
committed streams byte-identical to canonical where expected; `cl_checker
--fv-strict`; `spec_law_scan`; accuracy A/B vs the shipped gshare L2
(the 2B plan owes an accuracy number, not an accuracy claim).

## Recorded implementation reading

The spec's "four writes" atomic event assumes a tagged provider. When the
base is the provider, the provider counter and the base update are the same
cell, so the event has **three distinct targets**; the atomic check is over
the distinct target banks. TAGE-4 pins this case. This is an implementation
reading of §1.6.2a §5, recorded here so it is not silently re-invented.

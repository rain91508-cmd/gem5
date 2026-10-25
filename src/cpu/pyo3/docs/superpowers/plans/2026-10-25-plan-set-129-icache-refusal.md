# Plan-set — #129: TB outstanding-cap refusal, and the request hold it exposes

Date: 2026-10-25. Mechanism guard ruled by the user (`pt_icache_req_blocked`). One problem.

## 1. Why a model change is required first

`fetch_cl` checks the I-cache port's rdy and leaves the request buffered when refused
(`fetch_cl.py:692-695`), but two facts make that buffer not a hold:

1. **It is cleared every cycle.** `up_dispatch` Step 1 resets
   `_next_caller_icache_req_valid = False` and `_next_caller_icache_req = None`
   (`:559-562`). A refused request therefore disappears at the next cycle: the PDB entry
   allocated for it stays `Allocated` forever, the cursor has already advanced, and the
   target is never re-asked.
2. **It is a single shared slot** and Step 4 ticks every fetching thread. Once the port
   can refuse, a held request can be overwritten by another thread's or another cycle's
   `pt_icache_req_valid`; the "no second writer" comment (`:664-671`) only holds while the
   port never refuses.

So a refusing responder must be paired with a real request hold. Ruled guard:
`pt_icache_req_blocked` on the tick request (user-approved), plus the persistent pending
buffer it presupposes.

## 2. Model mechanism (the minimum that makes refusal safe)

- `interfaces/per_thread_fetch_ifc.py`: `PerThreadFetchTickReq` gains
  `pt_icache_req_blocked: bool = False` (+ `to_dict`/`from_dict`).
- `per_thread_fetch_cl._request_next_ft`: first check — if
  `tick_req.pt_icache_req_blocked`, return before the squash/rearm logic, **before any
  allocation and before the cursor advance**. A vetoed target is asked for later, never
  skipped (D15's atomic allocate/request/consume).
- `fetch_cl`:
  - Replace the per-cycle `_next_caller_icache_req{,_valid}` with a persistent
    `_pending_caller_icache_req{,_valid}` (clear in reset and squash; NOT in Step 1).
  - Step 6: buffer a pt request only when the pending slot is empty. A second
    `pt_icache_req_valid` while the slot is full is a protocol violation — assert (the
    blocked flag should have prevented it), with a diagnostic message.
  - Step 7: send iff pending-valid and `icache_req.rdy()`; clear only on send.
  - `_build_tick_req`: `pt_icache_req_blocked = s._pending_caller_icache_req_valid`.
    This is re-read per thread iteration, so it also closes the same-cycle multi-thread
    overwrite.
  - Squash/reset: clear the pending request (the ledger entry it named is cleared too).
  - Naming: a persistent pending buffer is `_pending_*`; no `_next_*` for it.
- No change to the ledger, the requester's grant law, or the fill/pop laws.

## 3. TB mechanism

- `PYO3_IC_MAX_OUTSTANDING` (int, default 0 = unlimited), active only with
  `PYO3_IC_RAND=1`. When `outstanding = len(_icache_rand_queue) + len(_icache_pending)`
  reaches the cap, the intercepted `s.core.icache_req.rdy.method` returns False
  (replacing the unconditional `lambda: True` at `o3_core_bare_metal_tb_cl.py:1434`).
  Accepted requests are counted in `_icache_pending` until the TB's update block moves
  them to the queue; delivered responses leave the queue, freeing capacity.
- Header gains `max_os=<n>` when enabled. Add a peak-outstanding counter for the report.
- Default-off path (no `PYO3_IC_RAND` / cap 0) is untouched: rdy stays always true.

## 4. Gates

1. Default off: six ELFs cycles + streams identical to the current rows
   (2462 / 4620 / 2726 / 37816 / 47941 / 1972); `-p-` 204 dark and armed.
2. Random + cap 4: six ELFs streams identical to default-off; cycles vary; the TB reports
   refusals and peak outstanding = 4 (the port-refusal path actually fires).
3. Random + cap 16 (above PDB depth 8): the ledger-full path is exercised; report
   `pdb_live` peak and whether the requester's `free_list_head == 0` early return fires
   (add a counter if none exists).
4. `-p-` 204 dark with `PYO3_IC_RAND=1 PYO3_IC_RAND_SEED=1 PYO3_IC_MAX_OUTSTANDING=4`.
5. Suites: Fetch, FrontEnd, Testbench (one session per directory). New pins:
   - `pt_icache_req_blocked` -> no allocation, no cursor advance, no request;
   - a refused caller request survives a cycle and is sent with the SAME txn_id when rdy
     returns, with the ledger count unchanged during the hold;
   - a squash clears the held request;
   - TB: rdy false at the cap, true below it, cap 0 always true.
6. `cl_checker --fv-strict` on the changed model files: no new findings. (The TB's
   pre-existing bookkeeping findings are the recorded #123 exception.)

## 5. Measurement for #95's geometry question

Report, per ELF and cap (4, 16): peak TB outstanding, TB refusal cycles, `pdb_allocs`,
`pdb_live` peak, and whether the ledger-full return fires. A depth change (4/16) is only
licensed if the data shows the current depth 8 is the binding limit; otherwise record the
null and keep 8.

## 6. Stop rules

Default-off rows move; a stream moves under cap; the pending hold needs a third mechanism;
a suite fails untraceably; or 10 fix-test cycles exhausted.

## As built (2026-10-25, merged into canonical, uncommitted)

Model: `PerThreadFetchTickReq.pt_icache_req_blocked` (first veto in `_request_next_ft`);
`fetch_cl`'s caller request is now a persistent `_pending_caller_icache_req{,_valid}` (not
cleared by Step 1, cleared by the Step 7 send, a squash of its tid, or reset), with
`_build_tick_req` carrying the blocked flag per thread iteration; a second request while
the slot is full asserts. TB: `PYO3_IC_MAX_OUTSTANDING` (0 = off, random mode only) makes
`s.core.icache_req.rdy` false at the cap; peak/refusal records and a `[TB] ic_cap` line;
the runner header now carries `ic_cap=<n>`.

**Leak fix found by the implementer's flag and fixed before merge.** A held request dropped
by a squash was never sent, so no response would drain the `Discarded` ledger entry. Added
`per_thread_fetch_cl.abandon_unsent_icache_entry(idx)` and called it from
`_clear_held_icache_req`; pinned by `test_a_squash_of_the_naming_thread_frees_the_unsent_entry`.

Measured after the fix:

| cap | add | illegal | move | memcpy | median | fence_i | peak_os | refusals |
|---|---|---|---|---|---|---|---|---|
| 4 | 2665 | 4620 | 2808 | 37858 | 50096 | 1979 | 4 | 112/451/50/221/3278/70 |
| 16 | 2595 | 4690 | 2730 | 37881 | 49832 | 2055 | 6–8 | 0 |

All 12 streams identical to default-off. Cap 16 is byte-for-byte the no-cap random row,
outstanding never exceeds 8, and `pdb_full_refusals` still fires — **the ledger depth 8 is
the binding limit, not the port**; no depth change is licensed. The cap-4 refusals are the
first exercise of the port-refusal path, and the held request survives them.

Default off: six rows 2462/4620/2726/37816/47941/1972 and streams identical. Suites: Fetch
269, FrontEnd 21, Testbench 134 + 1 xfail (copy; TB unchanged by the leak fix). Checker:
`fetch_cl`, `per_thread_fetch_cl`, `per_thread_fetch_ifc`, `perf_counters` all at baseline
(no findings).

Composed gates (canonical, base seed 20261008, logs `/tmp/129_pm_*.log`): default dark
**204/204**, default armed **204/204**, cap-4 random dark **204/204**. The cap-4 leg's
header names `ic_rand=1 ic_rand_seed=1 ic_cap=4` (runner header extended with
`ic_cap=`), so the log proves the refusal path was on.

## Layer note (review 2026-10-25): the hold is a pending buffer, not `state_*`

`_pending_caller_icache_req{,_valid}` is written, read and cleared entirely inside
`up_dispatch` (@update_once, Layer 4) — `_process_per_thread_resp` sets it, Step 7 sends and
clears it, `_clear_held_icache_req` clears it on squash — and is only touched by `up_ff` in
the reset branch (Layer 5 reset). Per the `pymtl3-modeling` table, `pending_*` may be written
by Layer 4 and read by Layers 2-4, its lifetime is "until consumed", and its last consumer
clears it: all three hold. The one nuance to keep in view is that this pending op is a
depth-1 backpressure queue, so "until consumed" can be many ticks rather than one; it is not
architectural state, and in RTL it becomes a register like every pending buffer. A stricter
registered form (`_state_held_*` committed by `@update_ff`, with a same-cycle `_pending_*`
fast path to keep the never-refused timing) would be a structural change, not required by
the table and not taken.

Prefix audit: the model is checker-clean (`cl_checker --fv-strict` on `fetch_cl`,
`per_thread_fetch_cl`, `per_thread_fetch_ifc`, `perf_counters`: no findings). The testbench's
randomizer/cap fields (`_ic_rand_en`, `_ic_rand_seed`, `_icache_rand_queue`,
`_ic_max_outstanding`) are R_VAR/R_FV12/R14 findings under the recorded TB exception — a
testbench is not a synthesizable block; renaming them would be cosmetic.

## FTQ=PDB depth sweep (#130, 2026-10-25) — null, keep 8

Follow-up to §5, run in a copy with FTQEntries and FetchLookaheadBytes moved together
(1:1 preserved) at 4/8/16, random I-cache with the port above depth (`cap=32`), plus a
seed-3 stability pair and default-off points.

Depth was really taken: `pdb_live_peak == depth` at 6/6 ELFs for every depth; refusals fall
sharply (median 6973 → 3533 → 1452; memcpy 314 → 186 → 12); TB peak outstanding rises
8 → 10 at 16; `finalize_stalled = 0` everywhere; `ftq_live <= depth`.

| ELF (seed 1) | d4 cyc | d8 cyc | d16 cyc |
|---|---|---|---|
| add | 2483 | 2592 | 2459 |
| illegal | 4842 | 4687 | 4638 |
| move | 2727 | 2727 | 2725 |
| memcpy | 37785 | 37878 | 37826 |
| median | 50575 | 49829 | 50260 |
| fence_i | 1968 | 2052 | 1973 |

Seed 3: memcpy 37853/37808/37832 (d16 − d8 = +24, sign flips vs seed 1's −52), median
50159/50050/50483 (d16 is +433 slower at both seeds; d8 fastest at both). Default-off
cycles are identical at every depth (2459/4617/2723/37813/47938/1969 within the copy; the
copy's 2–3-cycle offset from canonical is the id()-derived ff order, ADR-0053), and all 42
committed streams are identical.

Decision, per the rule stated before measuring: **keep 8**; a deeper ledger is not faster,
a shallower one is not better, and depth has no default-timing cost. No model change.

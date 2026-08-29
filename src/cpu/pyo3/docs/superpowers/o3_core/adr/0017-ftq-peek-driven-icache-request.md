# ADR 0017: FTQ-Peek-Driven I-Cache Request

**Status: Accepted (2026-08-28) — implemented in copy `sa-vv-ziccid-pymtl3`**

## Context

`rv64ui-v-add` and `rv64uziccid-{p,v}-ziccid` under Sv39 (`-v-`) TIMEOUT (livelock in
the frontend I-cache path). The v3.1 Discarded-drain + index-as-txn_id fixes
(plan-set 2026-08-28) are correct and kept, but they expose a pre-existing
**single-slot limit** in `fetch_cl`'s request dispatch:

- `_next_caller_icache_req` carries at most ONE I-cache request per cycle.
- Yet `_fetch_cache_line` (the demand path, current line) and
  `_pipeline_icache_accesses` (the linear prefetch path, `current_line + blkSize`)
  can BOTH issue a request in the same cycle (routine after a squash redirects
  fetch while a prefetch is already in flight).
- The second writer overwrites the first → a never-dispatched request's
  allocated linked-buffer entry leaks → all slots leak → the fetch livelocks
  re-issuing the same line forever (`_icache_buf_has_pending` never clears).

Fixing this with a multi-entry request buffer would be a band-aid. The deeper
problem is the second request SOURCE: the blind linear prefetch (`current_line +
blkSize`) is wrong whenever the next fetch target is non-sequential (a branch
target). The correct next line to prefetch is the NEXT fetch-target's `start_pc`
line — readily available from the FTQ.

## Decision

**Eliminate the linear prefetch; drive the (optional) second I-cache request
source from the FTQ peek** — a second read port on the frontend StorageManager
that exposes the next fetch target with its own advance handshake.

### 1. StorageManager: optional 2nd (peek) read port + internal read-stall

A new `cfg_enable_peek_port` (default `False`) ctor param adds a second read of
the head entry that advances at its OWN pace:

- Per-thread `_state_peek_head`/`_next_peek_head` (init `INVALID`), and
  `_state_read_stall`/`_next_read_stall` (init `False`).
- New CalleeIfcCLs: `peek_peek(tid)` (reads the peek cursor's entry via the same
  `_find_in_next_data_upd`→`_state_data` path as `peek_front`),
  `peek_advance(tid)` (buffered), `get_read_stall(tid)`, `peek_reset(tid)`.
- The 1st port (`pop_front`/`peek_front`) is **coupled**: a `pop_front` may not
  advance the head PAST the peek. When the peek is positioned on the same entry
  as the head and no peek-advance is pending this cycle, the pop asserts an
  **INTERNAL read-stall** and is dropped; the caller sees only the deasserted
  `rdy`. When a peek-advance IS pending the same cycle, the **same-cycle
  3-action** advances BOTH heads and deasserts the stall. The read-stall is
  internal to the SM; the caller sees only `rdy`.
- On squash/clear/reset the peek re-tracks the new head and read-stall is
  cleared (`_compute_next` Steps 6/7), plus a `peek_reset` for the host to invoke
  same-cycle (0-cycle, independent of the SM clear's 1-cycle commit latency).

BPU-mode SMs (hist_buf/cPred/RAS/iPred) leave the port disabled → untouched.

### 2. FTQ: expose the peek read interface

The FTQ's SM is constructed with `cfg_enable_peek_port=True`. New FTQ-external
CalleeIfcCLs routed to the SM (0-cycle from committed SM state, on the SM RAW
head — NOT the registered `_head_reg`, which has 1-cycle SRAM bubbles):
`ftq_peek_peek(tid)` (returns `FTQHeadEntry` or `None`), `ftq_peek_advance(tid)`,
`ftq_peek_read_stall(tid)`, `ftq_peek_valid(tid)`, `ftq_peek_reset(tid)`.
`up_ftq_sm` Phase 2 (squash/reset per tid) calls the peek reset so the peek
re-tracks the new head and clears read-stall immediately.

### 3. Fetch: request-source switch (ONE source per cycle per thread)

Delete `_pipeline_icache_accesses` (and the `pt_new_issue_pipelined_ifetch`
plumbing). The ONLY second I-cache request source is a new
`_issue_peek_icache_request`, driving the I-cache request from the FTQ peek:

- Gating: peek valid AND NOT peek read-stall AND peek line != current fetch line
  (skip duplicate) AND no pending request for the peek line AND the peek line is
  not behind the current fetch position.
- On issue: `txn_id = _icache_buf_allocate(line(peek_start_pc))` (v3.1
  `txn_id = idx` unchanged), set `pt_icache_req_valid/vaddr/txn_id`, and advance
  the peek the SAME cycle via `pt_ftq_peek_advance` → `fetch_cl` buffers
  `_pending_ftq_peek_advance[tid]` → Step 7 dispatches `ftq_peek_advance`.
- Every FTQ-pop site also sets `pt_ftq_peek_advance` so the SM performs the
  same-cycle 3-action and never drops a pop.
- **Invariant: ONE request source per cycle per thread — demand XOR peek.** A
  guard skips the peek if the demand path already issued this cycle, so the
  single-slot `_next_caller_icache_req` is never a two-writer race.

The peek only issues for the CURRENT FTQ chain (on squash the FTQ clears and the
peek resets to the new head), so it never re-issues a draining line.

### Non-sequential correctness gain

The linear prefetch fetched `buf_pc + blkSize` even when the next FT was a branch
target (wrong line). The FTQ peek fetches the ACTUAL next FT `start_pc` line
(branch target when taken, `end_pc + instSize` when not-taken) — the
decode-expected stream, fewer wrong-line fetches + fewer stale-response drains.

## Why coherent

- The read-stall coupling (1st port cannot pass the peek) keeps two independent
  readers of the same queue coherent with no shared advance authority: the FTQ
  pops only when the peek has advanced, and the peek advances only when the
  fetch issues a prefetch (or pairs a pop).
- HW-friendly: 2 SRAM read addresses + per-thread stall reg + 1-bit arbiter;
  the peek is pure-combinational second read of the same head SRAM word.

## Spec / ADR impact

- Fetch_Block_Spec §3.10 (§3.10 Pipelined I-Cache Prefetch) rewritten to the
  FTQ-peek request; §4.2 (per-cycle phase ordering) Phase 4 updated; §1.2 / §3.1
  FTQ→Fetch interface gains the peek fields; §2.6 notes the request source is
  the peek (v3.1 `txn_id = idx` + Discarded-drain text kept).
- Fetch_Block_Spec §3.3/§3.4 (Bug A/B, grill 2026-08-27 FINAL): the FTQ-bounded
  uniform stop-and-jump at the FT end — `pc == ftq_end_pc && pred_target != 0`
  → `pc = pred_target` (next FT start), `redirected` flag, pop, FtqWait; the
  post-loop commit is guarded by `not redirected`.  This is the
  "fetch follows the FTQ" mechanism that Bug A/B realizes.
- FTQ_Block_Spec §1.2 / §3.3 new peek read interface + read-stall; §3.2 SRAM
  port "1 read port" → "1 read + 1 peek port (optional)".
- Frontend_Block_Spec §2.2 StorageManager gains the optional 2nd peek read port
  + read-stall coupling.

**ADR 0011 flush interaction (implementer translation fix, 2026-08-28):** with
the v3 `txn_id = idx` + v3.1 Discarded-drain, the fetch_cl ADR 0011 flush path
no longer drops a pending I-cache response (`_pending_icache_resp[tid] = None`).
The flush's `_icache_buf_squash()` marks Allocated entries Discarded; a stale
response routed to a Discarded entry is consumed to FREE it (never delivers
data).  Dropping the pending response would ORPHAN the Discarded entry (its
response never arrives, the free list stays empty, fetch livelocks).  The flush
still squashes the buffer and fires the I-Cache flush request; only the
response-drop is removed (the pre-v3 `txn_id=0` collision it guarded against is
obsolete).

Does NOT supersede ADR 0015/0016 (uncond resteer / end-of-bb discriminator).
Composes with the kept v3.1 icache fixes (ADR 0013/0014 txn_id index encoding,
Discarded-drain squash).

## Tasks / status

1. Analyzer (round 4) — feasibility + full functional spec: DONE.
2. Grill gate (2026-08-28) — USER-AUTHORIZED design: DONE.
3. Implementer — realized once in `sa-vv-ziccid-pymtl3`; validation set run.
4. Merge + commit — pending.

## Related

ADR 0011 (SMC store-to-fetch coherence — orthogonal), the v3.1 icache linked-
buffer fixes (index-as-txn_id, Discarded-drain), plan-set
`2026-08-27-plan-set-vv-lrsc-ziccid.md` Revision round 4.

# ADR 0008: Commit SMT Arbitration — RoundRobin + Inline Backfill

## Status: Accepted (implemented 2026-09-25, selection level)

Supersedes the `OldestReady` policy in Commit_Block_Spec §2.4. Part of the
seqnum-removal plan (P6); rulings D1–D3 in
`docs/superpowers/plans/2026-09-25-plan-set-seqnum-p6-p8-feasibility.md`.

## Context

Three arbitration policies were analyzed (P6 feasibility, 2026-09-25):

1. **Spec §2.4 `OldestReady`** — smallest *head* seqnum among ready heads.
2. **The seqnum-removal plan's original mechanism** — largest head→alloc
   distance. Refuted: that distance equals ROB occupancy (`count[tid]` ring
   invariant), which provably picks the wrong thread after unbalancing
   squashes/stalls (age inversion during refill).
3. **The then-current code** — smallest *tail* (`rob_youngest_seqnum`)
   seqnum, while its comment claimed "head seqnum". Deviated from spec §2.4
   and read the 48-bit seqnum functionally.

**User ruling (D2):** the goal of SMT arbitration is thread **fairness** and
**full commit-bandwidth utilization** — "simply use round robin selection of
ready ROB entries from one thread first; if there're commit slots left,
select next thread inline."

## Decision

`RoundRobin` with **inline backfill** is the only arbitration policy:

- Per cycle, starting at the RR pointer over `Running` threads: commit from
  the selected thread while its head is ready and commit slots remain.
- On a non-ready/absent head, advance the RR pointer to the next `Running`
  thread inline and keep filling; stop at `commitWidth` exhaustion or no
  ready thread.
- Backfill never packs commits behind a trap/squash-pending head.
- The `OldestReady` branch and its `rob_youngest_seqnum` arbitration read
  are **deleted**. No seqnum is read anywhere in arbitration.

## Consequences

### Positive
- Arbitration is pure pointer logic — zero seqnum reads, fully
  HW-translatable (P6's goal achieved beyond the amended mechanism).
- Fairness: a ready thread is never skipped in favor of a stalled one.
- Fixes the pre-existing spec deviation (tail-vs-head) by removal.

### Negative / filed
- **The CL model retires one entry per cycle** ("Multiple retires in one
  cycle are not modeled here"; `commitWidth=8` is structurally 1). Full
  multi-retire bandwidth utilization requires: per-thread head export
  (today `rob_head_inst` is populated only for the polled thread), a
  multi-slot `rob_retire`/`cmt_rmap_req` path, and multi-slot
  `commit_stores` buffering. **Filed as its own work item — not P6.**
  Until then, backfill degrades to ready-thread selection at the single
  retire slot.
- A fault-without-`can_commit` on a non-polled thread is indistinguishable
  from a stalled head in the head snapshot; it fires via the fallback path
  (same cycle at MaxThreads=1; deferred for SMT).
- Verification: Commit 70 / ROB 59 / O3Control 45 block suites PASS;
  rv64ui-p-add smoke cycle-identical (2454) with byte-identical commit log.

# ADR 0041: Fence/AQ/RL Ordering via SQ Barrier Placeholder Reusing the Load→Store Dependency

> **Status:** Accepted (grilled 2026-09-05)
> **Supersedes (partial):** ADR 0029 — the dummy **LQ** fence entry and the
> seqnum-based `is_load_barred`/`is_store_barred` age scan. The dummy **SQ**
> fence entry is retained and repurposed as the barrier anchor.
> **Related:** [ADR 0029 (FENCE tracks via LQ/SQ entries)](0029-fence-tracks-via-lsq-entries.md),
> [ADR 0024 (LSQ gap resolution)](0024-lsq-gap-report-resolution-decisions.md)
> **Motivation:** remove all functional uses of the fetch seqnum
> (`seqnum` must be diagnostic-only, per the hardware-design goal).

## Context

FENCE / `.aq` / `.rl` ordering decomposes into four instruction pairs:

| Pair | Ordering requirement | Existing mechanism |
|---|---|---|
| st → st | younger store waits on older store | SQ is program-ordered — free |
| ld → st | younger load waits on older overlapping store | existing address-overlap SQ scan |
| **ld → ld** | younger load waits on older fence-load / acquire | **none — seqnum age scan** |
| **st → ld** | younger store waits on older acquire-load | **none — seqnum age scan** |

ADR 0029 implements the missing two pairs by scanning LQ/SQ for older
un-completed fence/acquire/release entries via `entry["seqnum"] < seqnum`
(`lsq_parent_cl.py:1002-1037`). That is a 48-bit comparator network in the
LSQ insert path — the seqnum used functionally, violating the
diagnostic-only goal.

**Key observation:** LSQ insertion is strictly in program order (dispatch
inserts head-of-queue first). Therefore "older than me" == "already present
in the table when I insert". An age *comparison* is unnecessary — an
active-barrier *presence* test has identical semantics.

## Decision

**Ordering is anchored by placeholder entries in the SQ, and younger
operations depend on them through the existing load→store dependency
mechanism — extended with one `barrier` flag so an active placeholder
always-overlaps.**

### 1. Anchor allocation

- **FENCE (any variant):** allocates ONE placeholder entry in the SQ with
  `is_fence_store=True` and `barrier=True`. The ADR 0029 dummy **LQ**
  entry is removed entirely (a full `fence rw,rw` no longer calls
  `insert_load`).
- **Load with `aq`:** its REAL LQ entry keeps `is_acquire=True`; in
  addition a placeholder SQ entry with `barrier=True` is allocated at the
  same dispatch position. (The aq load itself cannot anchor ld/ld or
  st/ld from the LQ, because the dependency mechanism only scans SQ.)
- **Store with `rl`:** its own SQ entry serves as the anchor — set
  `is_release=True` **and** `barrier=True` on the real entry. No extra
  placeholder.

### 2. Dependency enforcement (the `barrier` flag)

The existing load→store dependency check (younger load scans older SQ
entries for address overlap) gains one term:

```
wait_on_entry = address_overlaps(load, entry) OR entry.barrier (active)
```

While a placeholder is **active**, every younger load waits on it
regardless of address — this is the unconditional ld/ld edge.

For **st/ld** (younger store waits on older acquire-load): **SQ program
order alone enforces it — no additional gating.** The placeholder occupies
the acquire-load's program-order position in the SQ, and store memory
writes are commit-gated (`canWB` is set by `_commit_stores` at the
commit boundary), so no younger store can write back before the
placeholder commits. This is the same reason st/st ordering is free.
The `barrier` flag gates ONLY the load side (ld/ld).

### 3. Placeholder lifecycle

| Phase | Action |
|---|---|
| Dispatch | allocate SQ placeholder (`barrier=True`); FENCE no longer allocates an LQ entry |
| Active | bars younger loads (always-overlap term) and younger stores (commit-order term) |
| Trigger executes | the corresponding fence completes / aq load executes → placeholder **disabled** (`barrier=False`), un-barring younger **loads**; younger **stores** were never gated by the flag — they wait only for the placeholder's **commit**, which SQ program order already guarantees |
| Commit/squash | placeholder commits like any SQ entry (it stores nothing); squash invalidates it like any SQ entry — no special seqnum logic |

Disabling at execution (not commit) releases younger **loads** early —
matching ADR 0029's semantics that a completed barrier no longer bars
younger ops. Younger **stores** are released by the placeholder's commit
via SQ order; per the user's grilled design ("stores wait for the
placeholder to commit first"), and both release paths satisfy freeing
the barrier.

### 4. What is removed

- `is_load_barred(seqnum)` / `is_store_barred(seqnum)` seqnum
  comparisons in `lsq_parent_cl.py` — replaced by the barrier term in the
  SQ scan (loads) and the commit-order check (stores).
- The `is_fence_load` LQ flag and the dummy LQ fence entry.
- `fence_complete` seqnum matching — the placeholder is disabled by the
  fence's own completion event (identified by `sq_idx`), not by CAM.
- Non-spec release matching (`nonSpecInstReady(seqnum)`) is already
  covered by the seqnum-removal plan's `sq_idx`/rob_idx decision and is
  not re-specified here.

### 5. Cost / HW translation

One `barrier` bit per SQ entry (plus existing `is_fence_store` /
`is_acquire` / `is_release` flags). The load's SQ scan adds one OR term.
No comparators, no new tables, no seqnum anywhere in the path. Placeholders
consume SQ slots only while active; fence/aq/rl are rare
(<0.1% dynamic), so SQ capacity impact is negligible (same argument as
ADR 0029).

# ADR 0008: CommitCL LSQ Pass-through CallerIfcCL Ports

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Adds 5 missing CallerIfcCL outputs to CommitCL. Complements IEWCL's existing 7 LSQ pass-through aliases (per IEW E2E coverage grilling 2026-07-12).

## Context

IEWCL exports 7 aliases for LSQ CalleeIfcCL inputs (per the 2026-07-12 grilling):
- `s.commit_stores = s.lsq.commit_stores`
- `s.commit_loads = s.lsq.commit_loads`
- `s.nonSpecInstReady = s.lsq.nonSpecInstReady` (refactored per ADR 0006)
- `s.fence_complete = s.lsq.fence_complete`
- `s.violation_ack = s.lsq.violation_ack`
- `s.tlbi_inv = s.lsq.tlbi_inv` (external)
- `s.snoop_inv = s.lsq.snoop_inv` (external)

These IEW-side CalleeIfcCL inputs need drivers. `tlbi_inv`/`snoop_inv` come from external (interrupt controller / cache snoop). The other 5 come from Commit. But CommitCL has NO CallerIfcCL outputs for `commit_stores`, `commit_loads`, `nonSpecInstReady`, `fence_complete`, `violation_ack` — they are missing entirely.

## Decision

**Add 5 CallerIfcCL outputs to CommitCL:**
- `s.commit_stores = CallerIfcCL(Type=...)` — fire when stores reach commit head (per-thread)
- `s.commit_loads = CallerIfcCL(Type=...)` — fire when loads reach commit head (per-thread)
- `s.nonSpecInstReady = CallerIfcCL(Type=int)` — fire when non-speculative instruction reaches commit head (seqnum)
- `s.fence_complete = CallerIfcCL(Type=int)` — fire when FENCE reaches commit (seqnum)
- `s.violation_ack = CallerIfcCL(Type=...)` — fire when Commit acknowledges a memory-ordering violation (per-thread or seqnum)

These are fired from Commit's existing `up_commit` @update_once at the appropriate commit-stage transitions. O3ControlCL aliases them (`s.commit_stores = s.commit.commit_stores`, etc.). O3CoreCL wires each to IEW's matching CalleeIfcCL input via `//=`.

## Rationale

- **Closes the IEW-side CalleeIfcCL gap**: IEW exports these aliases expecting drivers; without Commit-side CallerIfcCLs, they were dead CalleeIfcCL inputs (no producer).
- **Explicit Commit→LSQ signaling**: matches gem5's pattern where Commit drives LSQ store/load commit signals directly.
- **Aliases through O3Control**: matches the existing pattern for `cpu_trap` (Commit→external) and `rename_to_iew` (Rename→IEW).
- **No backward bus routing**: these are point-to-point signals, not bus-broadcastable; routing them through the backward bus would conflate per-instruction signaling with per-thread state.

## Consequences

- CommitCL gains 5 new CallerIfcCL outputs. Their types must be defined (likely dataclasses or simple int/seqnum).
- O3ControlCL aliases all 5: `s.commit_stores = s.commit.commit_stores`, etc.
- O3CoreCL wires `s.control.commit_stores //= s.iew.commit_stores` (×5).
- Existing Commit tests may need updates to stub these new CallerIfcCLs if they were relying on their absence.

## Considered Options

1. **Add 5 CallerIfcCLs to CommitCL** (accepted) — explicit, matches gem5 pattern, aliases through O3Control.
2. **Route via backward bus** (rejected) — backward bus is per-thread state, not per-instruction events; conflation.
3. **IEW polls Commit via combinational query** (rejected) — inverts the producer/consumer direction; Commit should push, not be polled.

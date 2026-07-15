# ADR 0006: IEW nonSpecInstReady Internal Fan-out (Drop scheduleNonSpec)

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Simplifies the Commit→IEW non-speculative-ready wiring. Replaces two separate IEW CalleeIfcCL inputs with one.

## Context

IEWCL has TWO CalleeIfcCL inputs that accept a seqnum from Commit:
- `IEW.scheduleNonSpec(seqnum)` — fans out to 5 IQ clusters (int/branch/float/vector/mem)
- `IEW.nonSpecInstReady(seqnum)` — aliased from `s.lsq.nonSpecInstReady` (LSQ only)

Both fire with the same seqnum at the same time (Commit detects non-spec-ready and signals both). PyMTL3 `//=` is one-to-one (one CallerIfcCL → one CalleeIfcCL), so wiring one Commit CallerIfcCL to both IEW ports is not directly possible. The prior alternatives were: (a) two Commit CallerIfcCLs, (b) one CallerIfcCL with O3CoreCL bridge @update_once, or (c) merge inside IEW.

## Decision

**Drop IEW's `scheduleNonSpec` CalleeIfcCL. Refactor `nonSpecInstReady` to internally fan out to IQ clusters + LSQ.** The new `IEW.nonSpecInstReady(seqnum)` CalleeIfcCL:
- Method: calls `s.iq.{int,branch,float,vector,mem}_iq.scheduleNonSpec(seqnum)` AND `s.lsq.nonSpecInstReady(seqnum)` in one shot.
- rdy: AND of all 6 callee rdys (IQ clusters + LSQ).

Commit exposes ONE `nonSpecInstReady` CallerIfcCL. O3ControlCL aliases it. O3CoreCL wires `s.control.nonSpecInstReady //= s.iew.nonSpecInstReady` (single `//=`).

## Rationale

- **Single Commit port**: Commit's @update_once fires one CallerIfcCL output (not two with same args).
- **Single O3Control alias**: `s.nonSpecInstReady = s.commit.nonSpecInstReady`.
- **Single `//=` at O3CoreCL**: no bridge @update_once needed.
- **Symmetric with other Commit→LSQ pass-throughs**: matches the alias pattern of `commit_stores`, `commit_loads`, etc.

## Consequences

- IEW's `scheduleNonSpec` CalleeIfcCL is removed.
- IEW's `nonSpecInstReady` CalleeIfcCL changes from "alias of LSQ port" to "new CalleeIfcCL that fans out to IQ + LSQ".
- CommitCL adds `s.nonSpecInstReady: CallerIfcCL` (was missing).
- O3ControlCL aliases `s.nonSpecInstReady = s.commit.nonSpecInstReady`.

## Considered Options

1. **One IEW port with internal fan-out** (accepted) — single Commit port, single alias, single `//=`.
2. **Two Commit CallerIfcCLs (nonSpecInstReady + scheduleNonSpec)** (rejected) — redundant; both fire same seqnum at same time.
3. **O3CoreCL bridge @update_once** (rejected) — adds glue logic at top level; mixes orchestration with decoding.

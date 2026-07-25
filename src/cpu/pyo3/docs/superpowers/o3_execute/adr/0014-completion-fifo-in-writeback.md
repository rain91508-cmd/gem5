# ADR 0014: Completion Overflow FIFO in WriteBack (not FUPool)

> **Status:** Accepted
> **Date:** 2026-07-05
> **Relationship:** Supersedes FUPool_Block_Spec.md §1.2 multi-completion note ("overflow completions are buffered internally")
> **Related:** [ADR 0009 — FUPool completion routing via WriteBack](0009-fupool-completion-via-writeback.md), [CONTEXT.md — Completion overflow FIFO in WriteBack](../CONTEXT.md)

## Context

The FUPool spec §1.2 states that when multiple FUs complete in the same cycle, the completion bus is `CompletionWidth_c = Min(IssueWidth_c, NumFUs_c)` slots wide per cluster, and "overflow completions are buffered internally and serialized across subsequent cycles." This implies a per-cluster completion FIFO inside FUPool.

During the Round 3 grilling session (2026-07-05), the user observed that the completion overflow buffer could alternatively live in WriteBack — keeping FUPool focused on computation and pushing bandwidth management to WriteBack. WriteBack already needs a buffer for cross-cluster completion aggregation (5 clusters × CompletionWidth_c completions converge on WritebackWidth PhysRegFile write ports).

## Decision

**The completion overflow FIFO lives in WriteBack, not FUPool.**

FUPool fires all completions per cycle (up to `NumFUs_c` per cluster) without internal buffering. Each completion is a `fu_complete` CallerIfcCL call with a `FUCompleteBundle` dataclass. WriteBack receives all completions, buffers them in an internal completion FIFO (depth sized to absorb burst completions), and drains at `WritebackWidth` per cycle.

The IQ's `wbOutstanding` counter (CONTEXT.md "Round-3 Terms") prevents WriteBack buffer overflow by limiting in-flight multi-cycle completions. The IQ stops issuing multi-cycle ops when `wbOutstanding` hits a threshold.

### Implications for FUPool

- **No internal completion FIFO** in FUPool.
- **No `CompletionWidth_c` bus width limit** — FUPool fires all completing FUs each cycle.
- **No completion arbitration** in FUPool — every FU that completes fires its own `fu_complete` call.
- **Simpler FUPool**: shift-register tail valid → fire `fu_complete` → shift out. No FIFO, no round-robin selection, no overflow tracking.

### Implications for WriteBack

- **WriteBack owns the completion buffer** (per-cluster or unified, sized to absorb worst-case burst).
- **WriteBack drains at `WritebackWidth` per cycle** — excess completions wait in the buffer.
- **WriteBack CAM lookup** must handle multiple completions per cycle (up to `NumFUs_c` per cluster × 5 clusters in the worst case, though `wbOutstanding` limits this in practice).

## Alternatives Considered

### Completion FIFO inside FUPool (spec §1.2 literal)

Per-cluster completion FIFO in FUPool. Overflow completions buffered and serialized.

**Rejected because:** FUPool's job is computation (Phase B). Adding bandwidth management to FUPool mixes concerns — computation timing with writeback bandwidth. WriteBack already needs a buffer for cross-cluster aggregation, so having a second buffer in FUPool is redundant. The user explicitly preferred keeping FUPool focused on computation.

### No FIFO anywhere, stall shift-register on overflow

FUPool stalls the shift-register shift for FUs whose completions don't fit on the completion bus.

**Rejected because:** Stalling the shift-register blocks the entire FU pipeline — a stalled completion prevents new ops from entering the pipeline, reducing throughput. This models a structural bottleneck at the completion bus that doesn't exist in real hardware (real hardware uses a completion FIFO).

## Consequences

- FUPool §1.2 spec note "overflow completions are buffered internally" is **superseded** — the buffer is in WriteBack.
- FUPool `CompletionWidth_c` parameter becomes advisory (max completions per cycle per cluster) rather than a hard bus width limit.
- WriteBack spec (Round 6) must define the completion buffer structure, depth, and drain policy.
- The `wbOutstanding` counter in the IQ is the primary mechanism preventing WriteBack buffer overflow.
- FUPool tests verify that all completing FUs fire `fu_complete` in the same cycle (no internal serialization).

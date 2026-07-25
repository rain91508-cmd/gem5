# ADR 0016: Load-on-Load Violation Detection

> **Status:** Accepted
> **Date:** 2026-07-05
> **Related:** [CONTEXT.md — Load-on-load violation](../CONTEXT.md), [LSQ_Block_Spec.md §3.7](../../../docs/block_spec_cl/LSQ_Block_Spec.md)

## Context

In an O3 CPU with out-of-order load execution, an older load may complete after a younger load to the same address. If a snoop/invalidation from another hart modified the cache line between the two loads, the older load returns stale data while the younger load returns fresh data — a load-on-load ordering violation.

The LSQ spec §3.7 defines a load-on-load violation scan gated by `LSQCheckLoads` (default True). The mechanism: when a load completes, scan younger LQ entries for address overlap. If a younger load to the same address already completed and the cache line was snoop-marked, signal a violation.

## Decision

**Implement load-on-load violation detection.**

The `possible_load_violation` flag on LQ entries is set when a snoop invalidates a cache line that an in-flight older load is accessing. When a younger load completes to the same address, it checks if any older entry has `possible_load_violation=True`. If so, a violation is signaled and the pipeline squashes from the older load.

The scan is similar to the store→load violation scan: combinational CAM of younger LQ entries at load completion time. The violation signal follows the same sticky+ack handshake as store→load violations (ADR 0003).

## Alternatives Considered

### Skip load-on-load detection (rely on pipeline ordering)

For TSO/RISC-V, loads execute in program order per thread, so load-load reordering cannot occur within a single thread. However, the D-Cache itself can cause observable reordering: Load A misses (slow), Load B hits (fast) to the same address, and between them a store from another hart modifies that address. Load A returns stale data, Load B returns fresh data. This is observable even on TSO.

**Rejected because:** incorrect for multi-core RISC-V (RVWMO permits load-load reordering).

### Treat all loads as strictly-ordered (serialize at commit)

Serializing all loads at commit would eliminate load-load violations but destroy O3 load performance. Not acceptable.

## Consequences

- LQCoreCL needs a completion-time scan of younger LQ entries (new @update_once logic)
- `possible_load_violation` flag must be set by snoop invalidation (requires D-Cache snoop interface)
- Violation signal uses the same sticky+ack path as store→load violations
- Pipeline squash and replay from the violating older load

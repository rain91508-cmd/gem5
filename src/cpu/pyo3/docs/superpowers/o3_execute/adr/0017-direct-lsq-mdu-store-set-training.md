# ADR 0017: Direct LSQ→MemDepUnit StoreSet Training Path

> **Status:** Accepted
> **Date:** 2026-07-05
> **Related:** [CONTEXT.md — Physical-address dependency checking](../CONTEXT.md), [MemDepUnit_Block_Spec.md §3.6](../../../docs/block_spec_cl/MemDepUnit_Block_Spec.md)

## Context

When the LSQ detects a memory-ordering violation (a younger load read stale data from an older store to the same address), the violation payload must be forwarded to the MemDepUnit for StoreSet training (SSIT/LFST update). The training uses the PCs of both the violating store and the violating load to update the StoreSet predictor, so that on re-dispatch the load waits for the store.

The spec defines two paths from the LSQ detection event:
- **Path 1 (pipeline squash):** LSQ → IEW Control → Commit → squash → re-dispatch
- **Path 2 (StoreSet training):** LSQ → IEW Control → IQ → MemDepUnit.violation(store_pc, load_pc)

Path 2 routes through IEW Control and IQ before reaching MemDepUnit. This adds latency to training (the trained dependency takes effect on the next dispatch of the load PC after squash recovery).

## Decision

**Direct LSQ→MemDepUnit violation path (bypass IEW Control/IQ).**

The LSQ calls `MemDepUnit.violation(store_pc, load_pc)` directly via a CalleeIfcCL connection. This eliminates the IEW Control → IQ routing latency, allowing the StoreSet training to complete before the squashed load is re-dispatched.

### Safety analysis

The violation is detected at store execute time (Stage C, §3.4). The pipeline squash (Path 1) is initiated by the same event via the sticky violation signal to IEW Control. The squash and training are independent paths:
- Training (Path 2, direct LSQ→MDU): combinational, completes in 1 cycle
- Squash (Path 1, via IEW Control): takes multiple cycles (squash walk + re-fetch + re-decode + re-dispatch)

Since training completes before re-dispatch (the load must be re-fetched, re-decoded, re-dispatched — many cycles), the trained dependency is visible by the time the load reaches the MemDepUnit `insert()` on re-dispatch. No ordering hazard exists.

## Alternatives Considered

### Route via IEW Control → IQ → MemDepUnit (spec path)

The spec defines the violation payload routing through IEW Control and IQ. This adds 2-3 cycles of latency before training reaches MemDepUnit. For the common case (single violation, no pipeline backpressure), the training still completes before re-dispatch. But for back-to-back violations (multiple loads hitting the same stale address), the extra latency reduces training effectiveness.

**Rejected because:** unnecessary latency. The direct path is safe (training completes before re-dispatch) and simpler (no intermediate routing).

## Consequences

- LSQParentCL needs a `mdu_violation` CallerIfcCL port connected to MemDepUnit's `violation` CalleeIfcCL
- The violation PC payload (store_pc, load_pc) is forwarded directly, not via IEW Control
- The squash path (sticky violation → IEW Control) remains unchanged — training and squash are independent
- IEW Control does not need to route violation PCs (simplifies IEW Control interface)

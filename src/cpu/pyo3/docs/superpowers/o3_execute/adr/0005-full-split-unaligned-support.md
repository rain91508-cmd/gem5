# ADR 0005: Full Two-Fragment Split/Unaligned Support in LSQ

## Status: Accepted

gem5 models split/unaligned accesses via `SplitDataRequest`: a memory access spanning two cache lines or two pages is split into two fragments, each translated separately, with partial-fault tracking (one fragment may fault while the other succeeds). We decided to model the full two-fragment split mechanism in the LSQ CL spec rather than simplifying to "single-fragment only; unaligned traps to ISA." This matches gem5 fidelity and supports RISC-V implementations that handle unaligned accesses in hardware (rather than trapping). The cost is significant LSQ complexity: a split state machine, dual-translation tracking, and partial-fault handling.

## Considered Options

- **Full two-fragment split** — adopted. Matches gem5 fidelity, supports HW unaligned handling, needed if the target RISC-V implementation doesn't trap on unaligned.
- **Single-fragment only, trap to ISA** — rejected. Simplest (no split state machine) and matches many real RISC-V implementations, but limits the model to trap-on-unaligned cores only.
- **Hybrid (within-line only)** — rejected. Middle ground that adds a within-line split state machine but avoids dual-translation; doesn't fully cover cross-page unaligned.

## Consequences

- LSQ §3.3/§3.4 must add the split state machine (two-fragment tracking, dual-translation, partial-fault).
- The `dtlb_req`/`dcache_req` interfaces must support dual-fragment requests.
- `effAddrValid` transitions must account for split completion semantics.
- TLBI/stale-translation handling (`hasStaleTranslation` field) is also included in scope.

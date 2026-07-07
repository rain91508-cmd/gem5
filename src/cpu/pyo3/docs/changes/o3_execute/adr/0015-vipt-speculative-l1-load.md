# ADR 0015: VIPT Speculative L1 Load with Parallel DTLB Translation

> **Status:** Accepted
> **Date:** 2026-07-05
> **Relationship:** Extends LSQ_Block_Spec.md §3.3 (load execute), §1.5 (D-Cache interface)
> **Related:** [CONTEXT.md — VIPT speculative L1 load](../CONTEXT.md), [ADR 0004 — Unified memory retry](0004-unified-memory-retry.md)

## Context

The LSQ spec §3.3 defines a sequential load pipeline: DTLB translation → dependency check (SQ forwarding CAM) → D-Cache access. The total load latency for an L1 hit is `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` (default: 1 + 1 = 2 cycles).

During the Round 7 grilling session (2026-07-05), the user proposed a VIPT (Virtually Indexed, Physically Tagged) L1 D-Cache optimization: send a speculative L1 probe using the virtual address IN PARALLEL with the DTLB translation, reducing L1 hit latency to `DTLB_HIT_CYCLES` (1 cycle — L1 access overlaps with translation).

## Decision

**VIPT speculative L1 load with parallel DTLB translation.**

### Flow

1. **Cycle N (load executes):** LSQ sends VA to DTLB AND speculative L1 probe (VA-indexed, no refill) in parallel.
2. **Cycle N+1 (DTLB hit, 1-cycle):**
   - DTLB returns PA
   - LSQ sends PA to L1 for tag comparison (separate signal on va_probe interface)
   - L1 tag check: hit → data available (load latency = 1 cycle); miss → LSQ sends PA to L2 (can refill L1)
   - SQ forwarding CAM runs with PA (parallel or after L1 tag check)
3. **Cycle N+M (DTLB miss, M-cycle page walk):**
   - Speculative L1 probe fails (no PA for tag comparison at N+1)
   - Wait for DTLB to return PA
   - LSQ re-issues load to L1 with PA (normal path, can refill)

### Two D-Cache interfaces

1. `dcache_va_probe` — speculative L1 access: VA at cycle N, PA at cycle N+1 (for tag check), no refill on miss. Returns {hit, data} or {miss, no_data}.
2. `dcache_pa_req` — normal PA-based access: PA, can trigger miss/refill. Can selectively bypass L1 lookup when va_probe already returned L1 miss.

### Cancellation logic

- If `dcache_va_probe` hit AND SQ forwarding missed → use L1 data, cancel `dcache_pa_req`.
- If `dcache_va_probe` miss AND SQ forwarding missed → send `dcache_pa_req` (bypass L1, go to L2).
- If SQ forwarding hit → use forwarded data, cancel both L1 and L2.
- If `dcache_va_probe` failed (DTLB miss) → re-issue via `dcache_pa_req` after TLB returns.

## Alternatives Considered

### Sequential DTLB → L1 (current spec)

DTLB translation completes, then L1 access. Load latency = DTLB_CYCLES + L1_CYCLES = 2 cycles for L1 hit.

**Rejected because:** The user wants to optimize load latency. The parallel approach reduces L1 hit latency to 1 cycle (DTLB_CYCLES only).

### Virtual-address L1 (gem5 C++ model)

Use virtual addresses for L1 access and dependency checking. No DTLB needed for L1 hits. Fastest (0-cycle DTLB for L1 hits).

**Rejected because:** Incorrect under virtual-address aliasing (two VAs → same PA). The physical-address mandate (ADR for dependency checking) applies to L1 tag comparison too.

## Consequences

- LSQ has two D-Cache interfaces (`dcache_va_probe` + `dcache_pa_req`) instead of one.
- LSQ FSM has a new state for speculative L1 probe pending.
- L1 hit latency: DTLB_HIT_CYCLES (1 cycle, parallel access).
- L1 miss latency: DTLB_HIT_CYCLES + L2_latency.
- DTLB miss latency: DTLB_miss_latency + L1_access (re-issued, no speculative benefit).
- The D-Cache model must support VIPT (virtually-indexed, physically-tagged) operation.
- The `dcache_va_probe` interface needs a late PA signal (sent cycle N+1, not cycle N).

# ADR 0018: CBO-as-Store in LSQ

> **Status:** Accepted
> **Date:** 2026-07-05
> **Related:** [CONTEXT.md — CBO-as-store](../CONTEXT.md), [LSQ_Block_Spec.md §3.5](../../../docs/block_spec_cl/LSQ_Block_Spec.md)

## Context

Cache maintenance operations (CBO.INVAL, CBO.CLEAN, CBO.FLUSH, CBO.ZERO) are RISC-V instructions that operate on the cache hierarchy. They are not loads (no data returned) and not stores (no store data written by the core). However, they need to go through the memory pipeline to reach the D-Cache.

## Decision

**Treat CBOs as stores in the LSQ.**

CBOs allocate an SQ entry, participate in the store writeback pipeline, and write to the D-Cache at commit. They differ from regular stores in three ways:
1. **Excluded from forwarding CAM** — CBOs have no data to forward to loads
2. **Carry `cbo_type` on `dcache_store_write`** — the D-Cache needs to distinguish INVAL/CLEAN/FLUSH/ZERO
3. **No violation scan** — CBOs don't create memory-ordering violations

The `cache_maintenance` flag on the SQ entry distinguishes CBOs from regular stores. The `cbo_type` field encodes the specific CBO operation.

## Alternatives Considered

### Treat CBOs as loads

CBOs could be treated as loads that go to the D-Cache and return (no data). But loads don't go through the store writeback pipeline, and CBOs need to be ordered with respect to stores (a CBO.FLUSH must happen after all older stores complete).

**Rejected because:** ordering against stores requires SQ pipeline.

### Separate CBO queue

A dedicated CBO queue separate from LQ and SQ. Most complex but cleanest separation.

**Rejected because:** unnecessary area. CBOs are rare (one per ~10K instructions). Sharing the SQ is acceptable.

## Consequences

- SQStoreCL `insert` accepts `cache_maintenance` and `cbo_type` parameters
- Forwarding CAM skips entries with `cache_maintenance=True`
- `dcache_store_write` interface gains a `cbo_type` field, renumbered by plan-set DECISION 2 (2026-08-13): `0 = NONE` (regular store), `1 = CBO.INVAL`, `2 = CBO.CLEAN`, `3 = CBO.FLUSH`, `4 = CBO.ZERO`. The enum `CboType` lives in `o3/interfaces/lsq_dcache_ifc.py`. `cbo_type` semantics: `size` is cache-block metadata (64 bytes) for CBOs, not a byte count of data written by the core.
- Only CBO.ZERO causes a memory write (the TB cache emulation zeros the block-aligned 64-byte region); INVAL/CLEAN/FLUSH are cache-hint no-ops that still ack (ADR 0018 + plan-set DECISION 2: the core carries cbo_type/address to the cache interface, it does not decide which op zeros)
- No violation scan triggered for CBO stores
- CBOs participate in TSO store ordering (one CBO in flight at a time)

# ADR 0022: Bit-Field D-Cache/DTLB Tag Scheme

> **Status:** Accepted
> **Date:** 2026-07-07
> **Round:** 10
> **Supersedes:** The additive tag offset scheme documented in ADR 0021 C10 Decision 4 and CONTEXT.md "Split D-Cache access (page-boundary)"
> **Builds on:** ADR 0005 (full split/unaligned), ADR 0021 C10 (split D-Cache access)

## Context

The LSQ routes D-Cache responses and DTLB translation results back to the originating entry using a tag carried in the request. The prior scheme (ADR 0021 C10 Decision 4) used additive offsets:

- LQ frag0 tag = `lq_idx`
- LQ frag1 tag = `lq_idx + (LQSize + SQSize)`
- SQ frag0 tag = `lq_idx + LQSize` (where `lq_idx` is actually `sq_idx`)
- SQ frag1 tag = `sq_idx + LQSize + (LQSize + SQSize)`

This scheme requires arithmetic to encode and decode tags: the parent's `dcache_resp` handler must check `tag >= LQSize` for store routing, then subtract offsets and compare against `LQSize + SQSize` to distinguish frag1. The arithmetic is error-prone and makes the routing logic hard to follow.

During the Round-10 grilling session for the 10 critical LSQ gaps, the user proposed a bit-field encoding that is cleaner for decoding (pure bit extraction, no arithmetic) and unifies the tag namespace across LQ/SQ and frag0/frag1.

## Decision

Adopt a **bit-field tag scheme** `[is_sq:1][is_frag1:1][idx:N]` where `N = ceil(log2(max(LQSize, SQSize)))`.

### Encoding (default config: LQSize=SQSize=32, N=5)

| Tag range | is_sq | is_frag1 | idx range | Meaning |
|-----------|-------|----------|-----------|---------|
| 0–31 | 0 | 0 | 0–31 | LQ frag0 (aligned load or frag0 of split load) |
| 32–63 | 0 | 1 | 0–31 | LQ frag1 (frag1 of split load) |
| 64–95 | 1 | 0 | 0–31 | SQ frag0 (aligned store or frag0 of split store) |
| 96–127 | 1 | 1 | 0–31 | SQ frag1 (frag1 of split store) |

Total tag space = `4 * max(LQSize, SQSize)` = 128 (7 bits).

### Decoding

```python
idx       = tag & ((1 << N) - 1)
is_frag1  = (tag >> N) & 1
is_sq     = (tag >> (N + 1)) & 1
```

### Application

Applied uniformly to:
- DTLB `translate_req(tag, vaddr, tid, is_load)` — tag identifies the requesting entry
- DTLB `translate_result(tag, paddr, fault, ...)` — tag routes the result back
- D-Cache `dcache_load_pa_req(pa, size, seqnum, tag)` — tag identifies the requesting load fragment
- D-Cache `dcache_store_pa_req(pa, size, data, cbo_type, tag)` — tag identifies the requesting store fragment
- D-Cache `dcache_resp(tag, data, fault)` — tag routes the response back to LQ or SQ, frag0 or frag1
- `store_complete(tid, sq_idx, is_frag1)` — the parent decodes the tag from `dcache_resp` and passes `sq_idx` + `is_frag1` to SQStoreCL

### Constraint

Requires `LQSize` and `SQSize` to be **powers of two** (already true: both are 32). This ensures `idx` fits in `N` bits without gaps. If a future config uses non-power-of-two queue sizes, the bit-field scheme would need padding or revert to additive.

## Rationale

1. **Cleaner decoding** — bit extraction (`tag >> N & 1`) is simpler and less error-prone than arithmetic (`tag - LQSize - SQSize`).
2. **Uniform routing** — the parent's `dcache_resp` handler uses the same bit-extraction logic for both DTLB and D-Cache responses, regardless of LQ vs SQ or frag0 vs frag1.
3. **HW-friendly** — bit extraction maps directly to wire slicing in RTL; arithmetic requires adders/comparators.
4. **Same tag width** — the bit-field scheme uses the same 7-bit tag space (128 values) as the prior additive scheme (`2 * (LQSize + SQSize)` = 128), so DTLBProbeCL's `cfg_max_tags` is unchanged.

## Alternatives Considered

1. **Additive offset scheme (prior)** — `frag0 = idx`, `frag1 = idx + LQSize + SQSize`, `SQ frag0 = idx + LQSize`, `SQ frag1 = idx + LQSize + LQSize + SQSize`. Rejected because arithmetic decoding is error-prone and the four offset values are magic numbers that depend on config parameters.

2. **Two separate tag namespaces** — one for DTLB, one for D-Cache. Rejected because it doubles the tag state and creates confusion about which namespace applies to which interface.

3. **Per-entry in-flight tracking without tags** — the D-Cache could use a per-request cookie instead of a tag. Rejected because it requires the D-Cache to maintain state per in-flight request, which is less scalable than a stateless tag-based routing scheme.

## Consequences

- All tag computation sites in LQCoreCL, SQStoreCL, DTLBProbeCL, and the parent must be refactored to use the bit-field encoding.
- The parent's `dcache_resp` and `translate_result` handlers must decode tags using bit extraction.
- `store_complete` signature changes from `store_complete(tid)` to `store_complete(tid, sq_idx, is_frag1)` — the parent decodes the tag and passes the decoded fields.
- DTLBProbeCL's `cfg_max_tags` remains `4 * max(LQSize, SQSize)` = 128 (unchanged from `2 * (LQSize + SQSize)` = 128 for the default config).
- CONTEXT.md "Split D-Cache access (page-boundary)" term updated to reference the bit-field scheme.

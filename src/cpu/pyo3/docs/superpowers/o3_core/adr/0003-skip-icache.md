# ADR 0003: Skip I-Cache Entirely in FrontendCL

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Eliminates `icache_cl.py` from FrontendCL composition. The standalone ICacheCL component is preserved (used by tests); only the integration into FrontendCL is removed.

## Context

`ICache_Block_Spec.md` specifies I-Cache as a child of Frontend, mediating between Fetch and external memory/ITLB. The spec defines 7 interface groups (Fetch→I-Cache, I-Cache→Memory, I-Cache→ITLB, ITLB→I-Cache, Flush). The original `frontend_cl.py` does NOT instantiate ICacheCL — only declares an `icache_req_sink` CalleeIfcCL (a no-op). The CL ICacheCL implementation exists but is unused in FrontendCL.

The pyo3_cpu_cl.py wrapper expects to integrate O3CoreCL with external MMU/cache models — meaning I-Cache/ITLB can be modeled externally (in pyo3_cpu_cl.py) rather than inside O3CoreCL.

## Decision

**Skip I-Cache entirely in FrontendCL.** Fetch's `icache_req` (CallerIfcCL, FetchToICacheReq) and `icache_resp` (CalleeIfcCL, ICacheToFetchResp) are aliased directly to O3CoreCL's external interfaces (`ifetch_request` / `ifetch_response` or similar — naming TBD by pyo3_cpu_cl.py integration). No ICacheCL instantiation in FrontendCL or O3CoreCL.

Translation (ITLB) is handled by the external memory system: Fetch's `icache_req` carries the VA; pyo3_cpu_cl.py routes the request to the MMU/cache model which translates and returns data.

## Rationale

- **Simplifies FrontendCL**: removes a non-existent child (ICacheCL was never instantiated in production FrontendCL).
- **Aligns with pyo3_cpu_cl.py wrapper**: the wrapper is responsible for wiring O3CoreCL to external memory/cache/TLB models. Internal I-Cache would conflict with this layering.
- **Preserves ICacheCL component**: standalone `icache_cl.py` is kept (tests still exercise it); only the integration is removed.
- **No ITLB port on Fetch needed**: Fetch's existing `icache_req` (VA + tid + txn_id) carries everything the external translator needs.

## Consequences

- FrontendCL has 2 CallerIfcCL outputs to O3CoreCL: `icache_req`, `decode_to_rename`. No ITLB-related ports.
- O3CoreCL exposes `icache_req` / `icache_resp` as the I-side external interface (renamed at pyo3_cpu_cl.py level if needed).
- ICache_Block_Spec.md is still valid as a standalone component spec; the "Parent spec: Frontend" header is no longer accurate (FrontendCL does not compose ICacheCL).
- Future work: if a CL-level I-Cache model is needed for performance simulation, add it as a sibling component to O3CoreCL inside pyo3_cpu_cl.py (external to the CPU core).

## Considered Options

1. **Skip I-Cache entirely** (accepted) — FrontendCL was never actually instantiating it; aligns with pyo3_cpu_cl.py wrapper; simplest.
2. **Instantiate ICacheCL in FrontendCL** (rejected) — would require implementing all 7 spec interfaces and integrating ITLB; contradicts the existing pattern where pyo3_cpu_cl.py owns external cache integration.
3. **Add a separate itlb_req/itlb_resp port pair on Fetch** (rejected) — duplicates ITLB logic that should live in the external memory system.

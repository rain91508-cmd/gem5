# ADR 0002: FrontendCL Alias Pattern for Output Exposure

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Replaces the CalleeIfcCL sink + re-fire pattern in the original `frontend_cl.py`.

## Context

The original `frontend_cl.py` exposed Fetch's `icache_req` (CallerIfcCL) and Decode's `decode_to_rename` (CallerIfcCL) by declaring matching CalleeIfcCL sinks (`s.icache_req_sink`, `s.decode_to_rename_sink`) that merely counted and discarded inputs. This pattern:
- Loses the actual output (sub-component's CallerIfcCL fires into a no-op sink)
- Forces parent to add glue logic to re-fire external CallerIfcCL outputs
- Hides Type information (sink method takes `req` without type)
- Disguises dead outputs as "wired" (sink increments a counter, looks alive)

The same anti-pattern was applied to Decode's BPU correction output (`s.decode_bpu_correction_sink`).

## Decision

**Replace all CalleeIfcCL sinks with direct aliases** of the sub-component's CallerIfcCL:
- `s.icache_req = s.fetch.icache_req` (CallerIfcCL with Type=FetchToICacheReq propagated)
- `s.decode_to_rename = s.decode.decode_to_rename` (CallerIfcCL with proper Type)
- (BPU correction is consumed internally by BAC; no external exposure needed — see ADR 0004)

The alias pattern uses Python assignment, not `//=`. PyMTL3 supports this for CallerIfcCL: the parent's port IS the sub-component's port (same object reference). Caller-side aliases propagate Type from the sub-component's declaration.

## Rationale

- **Single source of truth**: The sub-component's CallerIfcCL is the only declaration; no duplicate stub at parent.
- **Type preservation**: Type=FetchToICacheReq etc. propagates through the alias — no information loss.
- **No glue logic**: At O3CoreCL, `s.frontend.icache_req //= s.ifetch_request` works directly.
- **Symmetric with IEWCL pattern**: IEWCL already uses aliases extensively (`s.wb_rf_write = s.write_back.rf_write`, `s.commit_stores = s.lsq.commit_stores`, etc.). FrontendCL should match.

## Consequences

- `frontend_cl.py` drops `_pending_icache_req_count` / `_pending_last_icache_req` / `_pending_decode_to_rename` state and their associated @update_ff logic.
- The `icache_req_sink` / `decode_to_rename_sink` / `decode_bpu_correction_sink` CalleeIfcCL ports are removed.
- FrontendCL's external interface becomes simpler: 2 CallerIfcCL outputs (`icache_req`, `decode_to_rename`) + 3 CalleeIfcCL inputs (`backward_ctrl`, `icache_resp`, `bac_resteer_from_bac`).

## Considered Options

1. **Alias pattern** (accepted) — single source of truth, type preservation, symmetric with IEWCL.
2. **Keep CalleeIfcCL sink + re-fire pattern** (rejected) — duplicates outputs, loses Type, adds boilerplate, hides dead outputs.
3. **Re-declare CallerIfcCL at parent with Type=None** (rejected) — same as sink pattern, just shifts the problem; Type=None hides the actual interface type.

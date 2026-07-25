# ADR 0013: Full TLBI Controller Integration in Baseline CL Model

> **Status:** Accepted (2026-07-10 grilling: implement `TlbiControllerCL` block now)
> **Date:** 2026-06-26 (accepted), 2026-07-10 (implementation decision)
> **Round:** 3
> **Resolves:** LSQ §1.8/§3.3 TLBI interface gap (LSQ issue 3.6)

## Context

ADR 0005 (Full Split Unaligned Support) includes TLBI/stale-translation handling in the LSQ's scope. The LSQ spec has a `has_stale_translation` field on LQ/SQ entries and references `startStaleTranslationFlush()`, `checkStaleTranslations()`, and `TLBI_EXT_SYNC_COMP` in §3.3 — but defines no external interface for TLBI invalidation.

gem5 handles TLBI via the `TLB` + `PageTable` + `MMU` hierarchy, which is outside the O3 CPU model. The LSQ's role is to mark entries as stale when a TLBI invalidates their translation, then re-translate on next access. A TLBI sync barrier ensures all stale entries are re-translated before the TLBI is acknowledged.

## Decision

**Full TLBI controller integration in the baseline CL model — `TlbiControllerCL` block to be implemented (2026-07-10 grilling).**

Add two interfaces to the LSQ (ALREADY WIRED in current code):

1. **`tlbi_inv` (CalleeIfcCL, TlbiControllerCL → LSQ):**
   - Args: `(tid)` — full flush of all valid LQ/SQ entries for the target thread (no addr-range filtering per project constraints).
   - LSQ sets `has_stale_translation = 1` on all valid LQ/SQ entries for `tid`.
   - Buffered to `pending_tlbi_inv[tid]`; committed by `@update_ff`.

2. **`tlbi_sync_comp` (CallerIfcCL, LSQ → TlbiControllerCL):**
   - Args: `(tid)`
   - Asserted in `@update_once` when all stale entries for `tid` have been re-translated or invalidated by squash.
   - Acts as a sync barrier — the TlbiControllerCL waits for this before signaling completion to Commit.

**`TlbiControllerCL` block (2026-07-10 grilling — to be implemented):**
- New file: `src/cpu/pyo3/pymtl3/o3/tlbi_controller_cl.py`
- A small control block (sync barrier logic, no data paths).
- **Interfaces:**
  - `tlbi_req` (CalleeIfcCL, Commit → TlbiControllerCL): Commit calls `tlbi_req(tid)` when SFENCE.VMA commits. Buffered to pending; committed by `@update_ff`.
  - `tlbi_complete` (CallerIfcCL, TlbiControllerCL → Commit): Signals Commit that the TLBI sync barrier is complete for `tid`.
  - `lsq_tlbi_inv` (CallerIfcCL, TlbiControllerCL → LSQ): Broadcasts `tlbi_inv(tid)` to the LSQ.
  - `lsq_tlbi_sync_comp` (CalleeIfcCL, LSQ → TlbiControllerCL): Receives sync completion from LSQ.
- **Behavior:**
  1. On `tlbi_req(tid)`: set `pending_tlbi_req[tid]=True`.
  2. `@update_ff` commits: set `state_tlbi_in_flight[tid]=True`.
  3. `@update_once`: if `state_tlbi_in_flight[tid]` and not yet sent `tlbi_inv`: call `lsq_tlbi_inv(tid)`, set `state_inv_sent[tid]=True`.
  4. `@update_once`: if `state_inv_sent[tid]` and `lsq_tlbi_sync_comp` received for `tid`: clear state, call `tlbi_complete(tid)`.
- **Full flush only:** No addr-range filtering (per project constraint: "TLBI invalidation must perform a full flush of all valid LQ/SQ entries for the target thread").

## Alternatives Considered

1. **State tracking only, defer controller:** LSQ sets `has_stale_translation` and re-translates locally on next access, without a sync barrier. No `tlbi_sync_comp` output. Rejected — without a sync barrier, there's no way to guarantee all stale translations are flushed before resuming, which is a correctness requirement for TLBI semantics.

2. **Remove TLBI from LSQ scope:** Drop `has_stale_translation` and all TLBI references. Rejected — loses ADR 0005's stale-translation handling and is not faithful to gem5's TLBI support.

3. **TLBI handled inside LSQ without external controller:** LSQ detects TLBI internally (e.g., via a CSR write to a TLBI control register). Rejected — TLBI is an architectural event that may affect multiple blocks (TLB, LSQ, other cores' LSQs), not just the local LSQ. A controller is needed for coordination.

4. **Commit drives LSQ tlbi_inv directly (2026-07-10 grilling — rejected):** Have Commit call `lsq.tlbi_inv(tid)` directly and receive `lsq.tlbi_sync_comp` directly. Simpler for single-core, but: doesn't scale to multi-core (where TLBI must broadcast to all cores' LSQs), couples Commit to LSQ sync timing, and violates this ADR's "separate controller" decision.

## Consequences

- **LSQ §1.9** (new subsection): define `tlbi_inv` and `tlbi_sync_comp` interfaces. ✅ Already implemented.
- **LSQ §3.3**: stale-translation re-translation paragraph and pseudocode. ✅ Already implemented.
- **New block:** `TlbiControllerCL` (`tlbi_controller_cl.py`) — to be implemented.
- **Commit spec**: must define `tlbi_req` output to TlbiControllerCL (when SFENCE.VMA commits). To be implemented.
- The TlbiControllerCL is a small control block — its complexity is in the sync barrier logic, not in data paths.

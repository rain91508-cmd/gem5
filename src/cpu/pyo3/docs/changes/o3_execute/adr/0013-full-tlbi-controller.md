# ADR 0013: Full TLBI Controller Integration in Baseline CL Model

> **Status:** Accepted
> **Date:** 2026-06-26
> **Round:** 3
> **Resolves:** LSQ §1.8/§3.3 TLBI interface gap (LSQ issue 3.6)

## Context

ADR 0005 (Full Split Unaligned Support) includes TLBI/stale-translation handling in the LSQ's scope. The LSQ spec has a `has_stale_translation` field on LQ/SQ entries and references `startStaleTranslationFlush()`, `checkStaleTranslations()`, and `TLBI_EXT_SYNC_COMP` in §3.3 — but defines no external interface for TLBI invalidation.

gem5 handles TLBI via the `TLB` + `PageTable` + `MMU` hierarchy, which is outside the O3 CPU model. The LSQ's role is to mark entries as stale when a TLBI invalidates their translation, then re-translate on next access. A TLBI sync barrier ensures all stale entries are re-translated before the TLBI is acknowledged.

## Decision

**Full TLBI controller integration in the baseline CL model.**

Add two interfaces to the LSQ:

1. **`tlbi_inv` (CalleeIfcCL, TLBI controller → LSQ):**
   - Args: `(tid, addr_or_range)`
   - LSQ sets `has_stale_translation = 1` on all LQ/SQ entries for `tid` whose `phys_addr` falls in the invalidated range (or all entries if full flush).
   - Buffered to `pending_tlbi_inv[tid]`; committed by `@update_ff`.

2. **`tlbi_sync_comp` (CallerIfcCL, LSQ → TLBI controller):**
   - Args: `(tid)`
   - Asserted in `@update_once` when all stale entries for `tid` have been re-translated or invalidated by squash.
   - Acts as a sync barrier — the TLBI controller waits for this before completing the TLBI operation.

A **separate TLBI controller block spec** must be written. The TLBI controller:
- Receives TLBI instructions from Commit (SFENCE.VMA, etc.).
- Broadcasts `tlbi_inv` to all LSQ instances (per-thread).
- Waits for `tlbi_sync_comp` from all LSQs before signaling completion to Commit.
- May also drive TLB flush signals (out of scope for the LSQ spec).

## Alternatives Considered

1. **State tracking only, defer controller:** LSQ sets `has_stale_translation` and re-translates locally on next access, without a sync barrier. No `tlbi_sync_comp` output. Rejected — without a sync barrier, there's no way to guarantee all stale translations are flushed before resuming, which is a correctness requirement for TLBI semantics.

2. **Remove TLBI from LSQ scope:** Drop `has_stale_translation` and all TLBI references. Rejected — loses ADR 0005's stale-translation handling and is not faithful to gem5's TLBI support.

3. **TLBI handled inside LSQ without external controller:** LSQ detects TLBI internally (e.g., via a CSR write to a TLBI control register). Rejected — TLBI is an architectural event that may affect multiple blocks (TLB, LSQ, other cores' LSQs), not just the local LSQ. A controller is needed for coordination.

## Consequences

- **LSQ §1.9** (new subsection): define `tlbi_inv` and `tlbi_sync_comp` interfaces.
- **LSQ §3.3**: add stale-translation re-translation paragraph and pseudocode.
- **New spec needed:** TLBI controller block spec (peer block, to be written in a future round).
- **Commit spec**: must define `tlbi_req` output to the TLBI controller (when SFENCE.VMA commits).
- The TLBI controller is a small control block — its complexity is in the sync barrier logic, not in data paths.

# ADR 0021: LSQ Gap Resolution — TLBI, Snoop ReExec, Split D-Cache Access

> **Status:** Accepted
> **Date:** 2026-07-06
> **Round:** 9
> **Resolves:** CRITICAL gaps C3, C4, C10 from the independent LSQ review
> **Supersedes:** Partially supersedes ADR 0013 (TLBI interface — clarifies full-flush scope, eager re-translation, sub-block ownership)
> **Builds on:** ADR 0020 (LSQ-owns-re-execution)

## Context

An independent review of the LSQ implementation identified 10 CRITICAL gaps. Of these, 5 required design decisions (C3, C4, C6, C7, C10); the rest (C1, C2, C5, C8, C9) are pure implementation work with no design ambiguity. C6 and C7 were resolved in a prior grilling session (wiring fix + `up_ff_store_complete` batch-pop). This ADR records the three remaining design decisions: C3 (TLBI), C4 (Snoop ReExec), and C10 (Split/unaligned D-Cache access).

## C3 — TLBI / Stale-Translation

### Problem

The `tlbi_inv` CalleeIfcCL buffers `pending_tlbi_inv` but no `@update_once`/`@update_ff` processes it. No `has_stale_translation` field exists on LQ/SQ entries. `tlbi_sync_comp` is declared but never asserted. The TLBI path is a complete stub.

### Decisions

1. **Full flush only** — `tlbi_inv(tid)` marks all in-flight entries for `tid` as stale, matching gem5's `startStaleTranslationFlush` ([lsq_unit.cc:1264-1276](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L1264)). No addr-range filtering. RISC-V SFENCE.VMA ranged flush is handled by the TLBI controller (future spec) — it broadcasts full-flush `tlbi_inv` regardless of range.

2. **Eager re-translation** — sub-blocks actively scan for `has_stale_translation=1` entries each cycle and re-issue DTLB immediately (not lazy/on-next-access). Stale flag cleared only after D-Cache response arrives (full re-execution: DTLB → D-Cache → clear), matching gem5's `_hasStaleTranslation = false` in `recvTimingResp` ([lsq.cc:1174](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1174)).

3. **Sub-block owned** — LQCoreCL/SQStoreCL own `has_stale_translation` flag, scan logic, and re-translation requests. Parent only forwards `tlbi_inv` to both sub-blocks and aggregates `tlbi_sync_comp`.

4. **Sub-block drives re-translation** — each sub-block gets a new `translate_req(tag, vaddr, tid)` CallerIfcCL for re-translation. Parent keeps `parent_translate_req` for initial translation (when VA first issued to LSQ). Both wire to `dtlb_probe.translate_req`.

5. **Stale filter** — only entries with `eff_addr_valid=1 && !completed=1` (translation started, not yet D-Cache-responded) are marked stale. Matches gem5's `markAsStaleTranslation` filter (`!Complete && !Discarded && TranslationStarted`, [lsq.cc:1142-1145](file:///home/cp/gem5/src/cpu/o3/lsq.cc#L1142)).

6. **Sync barrier** — parent asserts `tlbi_sync_comp(tid)` when both `lq_core.has_stale(tid)==False` AND `sq_store.has_stale(tid)==False`.

### Prerequisite

LQ/SQ entries must store `vaddr` (currently missing — vaddr was only used at execute time, not persisted). Re-translation requires the original vaddr to re-issue DTLB.

### Alternatives Considered

- **Addr-ranged TLBI** (rejected): more efficient but complex; gem5 doesn't do it; SFENCE.VMA ranged flush is rare.
- **Lazy re-translation** (rejected): sync barrier may stall forever if no one re-accesses the stale entry.
- **Parent-owned scan** (rejected): breaks sub-block encapsulation; parent would reach into LQ/SQ arrays.

## C4 — Snoop ReExec

### Problem

The snoop handler only sets `possible_load_violation=True` — no ReExec, no force-squash, no LL/SC clear. Spec §1.7 required ReExec but implementation was incomplete.

### Decisions

1. **LSQ-owns-re-execution** — on snoop invalidation, the LSQ re-executes matching in-flight loads by clearing `completed` and re-issuing `dcache_load_pa_req` with the **existing** PA.

2. **NO DTLB re-trigger** — snoop only invalidates the cache line, not the translation. The LQ entry already holds `phys_addr` from the prior DTLB translation. Re-issue D-Cache only. (Exception: DVM/TLBI operations that invalidate translations DO require DTLB re-trigger — that's C3, not normal snoop.)

3. **Committed loads NOT snooped** — committed loads are already popped from the LQ by `commit_loads`. A snoop arriving after commit is a normal coherence event, not a violation (the load globally ordered before the snoop-triggering store). Verified against gem5: `checkSnoop` iterates `loadQueue` which only contains uncommitted loads ([lsq_unit.cc:458-478](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L458)).

4. **TSO force-squash** — under TSO, once one hit is found in a thread, set `force_squash=True` for the rest of the iteration — all younger same-tid loads get ReExec (clear `completed`, re-issue D-Cache).

5. **LL/SC** — if matching load has `is_lr` flag, clear `state_reservation_valid[tid]` (handles `handleLockedSnoopHit` equivalent).

6. **`is_resp` informational only** — distinguishes standalone snoop from ReadRespWithInvalidate piggyback; LQ scan logic is identical for both.

### Difference from gem5

gem5 sets a `ReExec` fault on the snooped load ([lsq_unit.cc:501](file:///home/cp/gem5/src/cpu/o3/lsq_unit.cc#L501)), which re-executes the entire instruction including DTLB because gem5's pipeline cannot distinguish "PA still valid" from "need full re-exec". The LSQ-owns-re-execution model is more efficient — it skips DTLB and only re-issues the D-Cache request.

### Alternatives Considered

- **Pipeline-level ReExec** (rejected): re-executes entire instruction including DTLB — wasteful since PA is still valid.
- **Squash committed loads** (rejected): impossible — committed loads are already popped from LQ; under TSO, a committed load globally ordered before the snoop-triggering store is not a violation.

## C10 — Split/Unaligned D-Cache Access

### Problem

The LSQ detects page-boundary splits and issues two DTLB translate_reqs, but:
- `up_once_load_translated` issues a SINGLE `dcache_load_pa_req(phys_addr, size, seqnum)` — WRONG for split (should be two requests, one per fragment).
- No split D-Cache response merging.
- No split D-Cache access for stores.
- Violation check uses single `(phys_addr, size)` — misses frag1 overlaps.
- Snoop scan uses `phys_addr + size` — wrong range for split loads.

### Decisions

1. **Page boundary only** — LSQ splits at 4KB page boundaries. Within a page, the D-Cache handles cache-line splits internally (cache controller detail, not LSQ concern). Sufficient for correctness (page-boundary split is the only case where different PAs are needed).

2. **No forwarding for split** — split loads skip the SQ CAM `forward_query` entirely (both fragments go to D-Cache). Split stores are marked non-forwardable (subsequent loads skip them in SQ CAM). Simplest correct approach — split loads are rare, forwarding optimization loss is minimal, D-Cache has committed store data.

3. **Per-fragment CAM scan**:
   - **Violation check (store → LQ)**: split stores call `violation_check` TWICE — once for `(frag0_pa, frag0_size)` and once for `(frag1_pa, frag1_size)`. Fix sticky-violation drop: second call must NOT be dropped just because `state_violation_valid[tid]` is already True (Load A might overlap frag0, Load B might overlap frag1 — both need detection).
   - **Snoop scan (D-Cache → LQ)**: for split loads, check both `frag0_paddr` and `frag1_paddr` ranges against the snoop address.
   - **Multi-cycle scan** (RTL optimization hint): 1 cycle for aligned-only, 2 cycles for split (one per fragment), 4 cycles for split-vs-split (frag0×frag0, frag0×frag1, frag1×frag0, frag1×frag1). CL model can do full scan in one combinational `@update_once` cycle.

4. **D-Cache response tag** — reuse DTLB tag scheme: frag0 D-Cache tag = `lq_idx` (or `sq_idx + lq_size` for stores); frag1 D-Cache tag = `lq_idx + (lq_size + sq_size)`. Parent's `dcache_resp` handler checks `tag >= (lq_size + sq_size)` to identify frag1. Same routing logic as DTLB `translate_result`.

5. **Response merging** — when both frag0 and frag1 D-Cache responses arrive: `data = frag0_data | (frag1_data << (frag0_size * 8))`. Set `completed=True` only when BOTH received. Partial fault: one fragment may fault while the other succeeds (track `frag0_fault` / `frag1_fault` separately).

### Alternatives Considered

- **Page + cache-line split** (rejected): matches gem5's `SplitDataRequest` but adds within-page split state and multi-fragment merge complexity. D-Cache can handle cache-line splits internally.
- **Per-fragment forwarding** (rejected): each fragment calls `forward_query` separately, merge forwarded data with D-Cache response. Too complex for rare case.
- **Extended violation_check interface** (rejected): passing both fragments in one call. Changes interface; two separate calls are simpler.
- **Force ordered split stores** (rejected): mark as strictly_ordered. Overly conservative — kills memory parallelism.

## Consequences

### Spec updates
- **LSQ_Block_Spec.md §1.7** (Snoop ReExec): updated with no-DTLB-retrigger, committed-load exclusion, `is_resp` informational.
- **LSQ_Block_Spec.md §1.9** (TLBI): updated with full-flush, eager, sub-block owned, DTLB path split, vaddr prerequisite.
- **LSQ_Block_Spec.md §3.3/§3.4** (Split D-Cache): needs update for per-fragment D-Cache requests, response merging, no-forward-for-split, per-fragment CAM scan.
- **LSQ_Block_Spec.md §5.4** (Snoop flow diagram): updated with no-DTLB-retrigger.

### Implementation work
- **C3**: add `has_stale_translation` field, `tlbi_inv` CalleeIfcCL to sub-blocks, `translate_req` CallerIfcCL to sub-blocks, `has_stale()` method, `vaddr` field to entries, parent aggregation for `tlbi_sync_comp`.
- **C4**: implement ReExec in snoop handler (clear `completed`, re-issue D-Cache), TSO force-squash, LL/SC clear.
- **C10**: implement split D-Cache access in `up_once_load_translated`, split store writeback, response merging, per-fragment violation_check, snoop scan fix for split loads.

### New ADR cross-references
- ADR 0013 (TLBI controller): partially superseded by C3 decisions (full-flush, eager, sub-block owned).
- ADR 0020 (LSQ-owns-re-execution): C4 snoop ReExec is a direct application.
- ADR 0005 (Full split/unaligned): C10 clarifies implementation approach (page boundary only, no forward for split).

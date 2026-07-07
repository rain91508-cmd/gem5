# Round 7 Review — LSQ (4 Sub-Blocks, ALL Gaps Implemented)

> **Spec:** [LSQ_Block_Spec.md](../../../docs/block_spec_cl/LSQ_Block_Spec.md)
> **ADRs:** [ADR 0015 — VIPT speculative L1 load](adr/0015-vipt-speculative-l1-load.md)
> **Total tests:** 87 (DTLBProbe:13 + SQStore:26 + LQCore:18 + LSQParent:30)
> **cl_checker:** All 4 sub-blocks: 0 errors
> **Methodology:** TDD (test-first) for all 17 remaining gaps

## All 17 Remaining Gaps Implemented

### P2 — Completeness (7 features)

1. **Entry FSM transitions** — `up_once_load_translated`/`up_once_store_translated` continuation blocks; `translated` transient state triggers forwarding CAM + D-Cache request (LQ) or EA capture + violation scan (SQ)
2. **D-Cache load request path** — `dcache_req` CallerIfcCL on LQCoreCL, issued by translated continuation when no SQ forward hit
3. **Violation payload + sticky+ack** — 4-field payload `(store_seqnum, store_pc, load_seqnum, load_pc)`, sticky state with `violation_ack` CalleeIfcCL, oldest-store-wins semantics
4. **Squash handling** — `ic_squash` CalleeIfcCL, LQ/SQ squash walks in `@update_ff` (MDU_SquashWidth entries/cycle), `squash_complete` pulse
5. **fu_or_lsq_done_idx** — CallerIfcCL on LSQParentCL, fired at completion, carries `inst_list_idx`
6. **Load replay/retry** — `load_retry`, `load_block`, `cache_unblocked` CallerIfcCLs, `failure_type` classification {None, Retry, Block}
7. **Drain/status signals** — `state_drain_done`, `state_free_lq_entries`, `state_free_sq_entries`, `state_has_stores_to_wb`, `ic_drain` CalleeIfcCL

### P3 — Advanced Features (10 features)

8. **SC/LR handling** — `state_reservation_valid`/`state_reservation_addr`, `set_reservation` CalleeIfcCL, SC failure fast-complete
9. **TLBI integration** — `tlbi_inv` CalleeIfcCL, `tlbi_sync_comp` CallerIfcCL, `has_stale_translation` field
10. **Split/unaligned access** — `split` field on LQ/SQ entries (SplitState)
11. **Barrier/FENCE** — `is_release` flag on SQ entries
12. **Strictly-ordered loads** — `strictly_ordered` flag on LQ entries
13. **Cache maintenance** — `cache_maintenance` flag on SQ entries, excluded from forwarding CAM
14. **VIPT cancellation** — `l1_cancelled` field on DTLBProbe, set on DTLB miss/fault
15. **Forwarding CAM decision matrix** — Atomic→stall+replay, zero-fill→zero-data forward, cache_maintenance→excluded
16. **Two-stage store commit-writeback** — `canWB` field, `state_storeInFlight`, `state_storesToWB`, `state_storeWBIt`
17. **Load-on-load violation scanning** — `possible_load_violation` flag on LQ entries

## Round 7 Sign-Off

- ✅ 87 LSQ tests pass (4 sub-blocks, up from 45)
- ✅ All 4 sub-blocks cl_checker --fv-strict: 0 errors
- ✅ All 17 remaining gaps implemented using TDD
- ✅ No regression (230 total tests across 10 blocks)

**Round 7 FULLY COMPLETE.** Ready to proceed to Round 8 (IQ).

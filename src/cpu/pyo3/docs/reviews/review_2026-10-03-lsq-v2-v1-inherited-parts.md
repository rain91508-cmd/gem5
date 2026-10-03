# LSQv2 — Inventory of Functional Parts Inherited from LSQ v1

**Date:** 2026-10-03
**Type:** spec exploration (pyo3-debug skill, main-agent analysis; no test failure, no code touched)
**Scope:** every *functional* mechanism in the LSQv2 spec set that originates in LSQ v1. Frozen interface signatures / port-compatibility plumbing are excluded except where the re-used surface carries a semantic that must be named (e.g. `snoop_inv` re-semantics). XS-derived and entirely-new structures are noted only as contrast.

**Method:** read all 15 LSQv2 specs (`block_spec_cl/LSQv2_*.md`) plus the v1 parent spec; cross-checked every v1 citation against `LSQ_Block_Spec.md`, `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`. The spec set is built around this question: invariant **I7** requires each sub-block spec §7 to name the v1 mechanism it replaces, and Block §3.1 lists the ADR semantics "inherited verbatim" — this review consolidates those §7s and verifies them against the v1 sources.

---

## A. Ordering, allocation, positions (mostly verbatim)

1. **Dispatch-time allocation + combinational index return** (ADR 0024 D1). Entries allocated at `insert_*`, execute only fills fields, the index is read combinationally off the allocation head with the tail increment committed at `@update_ff`. Reappears as VLQ/VSQ `enq_alloc` (VLQ §3.1, VSQ §3.1).
2. **The whole P7/ADR-0010 positional discipline**: allocation position as the order key, `retire_pos` commit pops, `boundary_pos` squash with `None` = hard error, no-seqnum-fall-back, monotone extended counters. The `commit_loads` pop itself is migrated to completion-driven dequeue (VLQ §3.5), but P7 survives inside the retire-watermark assertion, and cancel-by-position is used by every structure.
3. **Cyclic half-range age discipline (ADR 0042)**: `is_after`/`is_before` wrap-aware compares and `rob_idx` age keys are used everywhere (RAW oldest-select, LRQ wakes, reservation squash-clear).
4. **`sq_snap` — the dispatch-time SQ-frontier snapshot** (v1 `state_sq_alloc_count`, ADR-0042 Design B). The producer moves to VSQ's `phys_enq_ptr` (VSQ §7), but the concept survives as the RAW registration/release key and the forwarding age-window bound. Only the load-side materialized `older_stores_scanned` bit is retired.
5. **Per-thread partitioning of every structure** "follows the v1 model" (Parent §5 — XS is single-threaded).
6. **Multi-port insert slot pools (4/4), hard-raise on overflow (no retry), and dispatch consuming backward-bus free counts** — v1 discipline retained verbatim (Parent §3.1 #3).
7. `youngest_seqnum` rides both frozen commit ports as a **diagnostic mirror, functionally ignored** (VLQ §3.5, VSQ §3.2 — "v1 parity").

## B. Store path: STA/STD, commit, drain

8. **ADR 0027 STA/STD decomposition, order-independent halves, `allValid` gating** — carried wholesale; the v2 StoreUnit spec is its first normative home (v1 had it implemented but undocumented).
9. **Two-stage commit writeback (ADR 0021 C6)**: `commit_stores` stage-1 sets canWB, drain is stage 2. Renamed `canWB` → `ctrl.committed`, moved into the VSQ retire walk + PSQ `set_can_wb_range`; the 2026-09-30 `squash ∩ canWB = ∅` invariant is carried as I4.
10. **The post-commit in-order write engine**: head-of-queue issue, `storesInFlight ≤ DcacheWritePorts` cap, per-store ack → pop, rdy()-based backpressure (v1 ADR 0024 D4 `state_isStoreBlocked`) → the `in_flight` cap. PSQ §7: "v1's write engine becomes the uniform drain."
11. **`has_stores_to_wb` accounting (committed-not-drained) + the fence.i release gate + both ordering constraints** `M(commit_stores) < U(up_bc_contribute)`, `M(store_complete) < U(up_bc_contribute)` — verbatim (Parent §3.4). Same for the **`update_next_cycle` head-pop pulse (M2)**.
12. **`cbo_type` store-as-CBO (ADR 0018)** on the drain request, and CBO stores matching at line granularity (`whole_line=True`) in the RAW query.

## C. Forwarding (semantics kept, v1 algebra)

13. **Store→load forwarding**: youngest-match, full-cover hit, the v1 byte-rotation assembly algebra ("v1 forwarding algebra", PSQ §3.3), **PA-based exact matching with no VA-alias/`matchInvalid` case — explicitly "v1 parity"**, and the age-window clamp `[deq_ptr, min(Q.sq_snap, phys_enq))`. New in v2: no multi-store merge, `cbo_zero` forwards zeros, `sc_failed` excluded, `incomplete` → `C_SMF`.

## D. Misaligned two-fragment access (ADR 0005)

14. **The entry-level frag slots are v1's.** v1 LQ entry carries `frag0_data/frag0_fault/frag0_received` ×2 plus a `split` dict `{frag0_paddr, frag1_paddr, …}`; v1 SQ carries `split {frag0/frag1 paddr/size/data/in_flight/done}`. In v2 the **store side keeps it in-entry** — PSQ `paddr`/`paddr2`/`cross`, now plus per-fragment `memory_type`/`memory_type2` (F-62). The **load side moves it off the entry into the pipeline**: LoadUnit `hold.frag0` splice (same shift-merge algebra as v1's `frag0_data | (frag1_data << frag0_size*8)`), StoreUnit `xhold` + one combined `write_addr`.
15. **Per-fragment translation** (page-crossing correctness), **ADR 0022 `is_frag1` tag routing**, **one completion per shared `lq_idx` / both-fragments-done**, and **partial-fault with frag0 priority** (gem5 `PartialFault`) — all carried.
16. **v1's per-fragment violation scan** (split store calls `violation_check` twice, once per fragment) becomes two RAW payload slots on one call. Two recorded deviations: v1 marked split stores **non-forwardable** (v2 forwards per-fragment), and v1 issued both fragments up front (v2 sequences frag1 after frag0's resp).

## E. LR/SC, non-spec, ordering classes

17. **The whole v1 LR/SC skeleton (ADR 0024 D3 + v1 §3.9/§1.13)**: SC = LQ+SQ pair, LR an ordinary load, `non_spec` stall until `nonSpecInstReady` **matched on rob_idx** (v1 P2 rule), `sc_released` sole-setter = `nonSpecInstReady`, **drain on release ≠ commit** (v1 §1.13), reservation registers (ADR 0002) with squash-clears-younger, **verdict = `reservation_valid` only** (no address compare — v1 single-hart rule), and SC translation + violation scan running speculatively while `non_spec` holds execution (Block §6.3 "v1 rule kept"). v2 changes: issued-successful-SC may forward (V2-F1), the `sc_eval` re-plumb, two-write discipline.
18. **Strictly-ordered / aq-class uop marks from dispatch** (ADR 0020/GAP-4B): the mark is still uop-carried with v1 semantics; the head-poll is re-expressed as LRQ causes `C_SO`/`C_ST` — same LSQ-owns-re-execution semantics, new home.

## F. Barrier placeholders (ADR 0041)

19. FENCE/aq/rl anchor **SQ barrier placeholder entries** occupying a VSQ entry + PSQ slot (`reqNum=1`); born **frontier-holding** (the re-expression of v1's `state_sq_oldest_unscanned` watermark semantics — "ACTIVE counts as an un-scanned store"), `non_spec_release` → transparent, no-op pop at head. `fence_complete` stays dead.

## G. TLBI (ADR 0013/0021) — semantics verbatim, re-homed

20. Full-flush `tlbi_inv(tid)`, stale filter = translated-but-unresponded, **eager** re-translation (active scan each cycle, not lazy), stale flag cleared only after re-execution completes, `tlbi_sync_comp` = aggregation of children's `has_stale`, persisted `vaddr` in entries, and the ADR-0021 three-way shared `translate_req` (parent initial + sub-block re-translation paths alias one DTLB port). Block §6.7: "Unchanged from v1, re-homed into the LoadUnit/StoreUnit pipelines."

## H. Violation handshake and MDP

21. **ADR 0003 sticky+ack handshake** on `violation_signal`, `violation_ack` clears, **"a second violation before ack is dropped"** — the v1 rule, kept in Parent §3.5 (the RAW>RAR same-cycle arbiter is new; the drop rule is v1's).
22. **The ADR-0042 anchor-law payload**: `rob_idx` + `sre_id` (plus `load_seq`/`load_pc`, all v1 fields; only `kind` is new).
23. **The StoreSet predictor itself** (gem5 MDU → v1 StoreSetCL as 4th sub-block): SSIT (direct-mapped, xor-fold) + LFST + storeList + clearCounter threshold, **combinational `check_inst` at dispatch** (ADR 0024 D1), **direct training on violation** (ADR 0017), squash invalidation. v2 changes: LFST write moves to dispatch, `clear_lfst` unconditional (V2-F3), strict mode (V2-F4), seqnum→`sq_idx` re-key, and the v1 dependents-bit-vector/`pending_producers` consumer model is retired for `ss_dep`+`C_MA`.

## I. Completion signals, faults, probes, squash

24. **ADR 0033 signal discipline with identical fire sites**: `fu_real_complete`+`sb_setReg` at every final completion including the translation-fault site, `fu_early_complete` on L1-hit speculation, `fu_nack` undo, and the **Q13 compensating real-complete on kill-after-early** (LoadUnit §3.8 — "exactly the v1 Q13 narrowing").
25. **ADR 0039 `FaultInfo` end-to-end**, fault completes via `lsq_execute_resp(fault_info)`, faulting store drains as a no-op pop (v1's F2 store-page-fault fix), mtval = faulting VA.
26. **DTLBProbeCL is the only v1 sub-block that survives** (E2-amended): the VIPT probe channel (ADR 0015), `l1_hit` → speculative wakeup, and the whole probe/response surface are v1 machinery; only probe-skip is new.
27. **Squash rules carried**: walk-all single pass, squashed stores never write memory (v1's clear-`canWB`-and-`sc_released` → v2's I4 keep-window + assert), LR/SC reservation clear, and the **compensating `fu_real_complete` for issued-but-incomplete loads** (v1 rule, Parent §3.2).

**Conventions carried as-is:** the 5-layer CL pattern (Layer-1 `pending_*` buffering, `@update_ff`-only state mutation, I5 ≤ 1 call/port/cycle), det=1 everywhere. **Negative carry-over:** v1's dead interfaces (`ic_drain`, `fence_complete`, `squash_complete`, `ldstq_count`, `ro_inst_executed`) stay dead — v2 does not resurrect them.

---

## Appendix 1 — v1 LQ-entry field → v2 home (the user's frag-slot question, generalized)

v1 `state_lq` fields (LQCoreCL §2 state table) and where each lands in v2:

| v1 LQ entry field | v2 home |
|---|---|
| `valid` | VLQ `allocated` (ledger); data-path state is per-pass |
| `seqnum` | dropped (rob_idx + positions; `youngest_seqnum` diagnostic only) |
| `vaddr / phys_addr / size / data / pc` | LoadUnit stage latches (stateless per pass) |
| `eff_addr_valid` | per-pass (no entry-level bit) |
| `completed` | VLQ `committed` — **redefined** as "executed, result valid"; ROB retirement spelled "retire" |
| `sq_head` | superseded by `sq_snap` (RAW registration/release key + forward window) |
| `strictly_ordered` | uop mark → LRQ `C_SO`/`C_ST` causes |
| `possible_load_violation` | retired — RAR release marking + RAW CAM replace it (supersedes ADR 0016) |
| `split` + `frag0/1_data/fault/received` | LoadUnit `hold.frag0` splice + per-pass fragments; PSQ-side equivalent stays in-entry (`paddr2`/`cross`) |
| `fsm` (idle/translated/waiting_resp/waiting_split_resp/complete) | retired — stateless per-pass; waits = LRQ causes + s3 park |
| `predicted_producer_seqnum / pending_producers / stalled / stalling_store_seq` | `ss_dep` + `C_MA` + LRQ (the dependents consumer model retired) |
| `pending_resp / resp_data` | stage latches + PSQ/RAR registered responses |
| `has_stale_translation` | LoadUnit/StoreUnit per-pass `stale` marks (TLBI re-homed) |
| `sqIt` | retired (full-scan iteration gone) |
| `sq_snap` | RAW entry field (registration/release key) |
| `older_stores_scanned` | retired — RAW registration *is* the at-risk window |
| `sre_id` | RAW entry field + violation payload (I13 anchor law) |
| `is_atomic` | uop flags (AMO pair, STD bypass to AtomicsUnit) |
| `inst_list_idx` | already dead in v1 (ADR 0028) |
| `squashed` | redirect kill filter (LoadUnit §3.4 row 1) |
| `predicated` | **orphaned** — see Gap 1 |
| `cluster_id / iq_local_id / force_virt` | uop payload carried |

v1 SQ entry → v2 PSQ (abridged): `eff_addr_valid`→`ctrl.addrValid`, `data_valid`→`ctrl.dataValid`, `canWB`→`ctrl.committed` (sole setter = VSQ-driven commit scan), `issued`→drain `in_flight`/`frag1_pending`, `fault_info`→`ctrl.has_exception` (+ FaultInfo response), `split`→`paddr2`/`cross` (+`memory_type2`), `is_sc`/`sc_state`/`sc_released`/`cbo_type` carried, `barrier`→`barrier`/`barrier_processed` frontier-hold, `has_stale_translation`→StoreUnit pass `stale` marks.

## Appendix 2 — v1-vs-v2 behavior deltas recorded in the specs (expectation resets, not gaps)

- RAW nuke fires **+3 cycles** after the store writeback (XS pipeline parity) vs v1's same-cycle combinational scan (RAW §7).
- `commit_loads` **no longer frees** LQ entries — completion-driven dequeue does; the frozen port is a watermark+assert sink (VLQ §3.5).
- Split stores become **forwardable** per-fragment (v1: non-forwardable).
- Translate is now s0-request / s1-registered-result — one extra cycle vs v1's same-cycle surface (LoadUnit §7).
- The recovery stagger FSM (LQ 3 / SQ 4 cycles, insert-NACK during recovery) is **XS-derived, not v1** — v1's squash was a single walk-all pass.

## Gaps / observations

1. **`predicated` fast path is orphaned.** v1 had a predicated-false load fast bypass (LQ entry field + a named completion site). The frozen `execute_load` port keeps the `predicated` arg, but no v2 sub-block spec defines the fast path — the LoadUnit uop payload (§1.1) omits it entirely. Either it is intentionally dropped (then the frozen arg is vestigial) or it is a spec-set hole. Needs a ruling.
2. **Execute-time `squashed` bypass** (v1 §3.11) is re-expressed as the redirect kill filter; the frozen arg remains on all three execute ports but the v2 LoadUnit payload does not carry it — same class as Gap 1, lower stakes (the kill filter covers the redirect case; a genuinely-arrived-late squashed execute call has no specified behavior in v2).
3. Spec-set-internal recorded deltas (Appendix 2) already have dispositions; none re-flagged here.

## References

- LSQv2 spec set: `block_spec_cl/LSQv2_Block_Spec.md` + 13 sub-block specs + `LSQv2_TestbenchInjection_Spec.md` (same directory)
- v1 specs: `block_spec_cl/LSQ_Block_Spec.md`, `LSQParentCL_SubBlock_Spec.md`, `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md` (deleted at cutover, Block §8)
- ADRs as cited inline: 0003, 0005, 0010, 0013, 0015, 0016 (superseded), 0017, 0018, 0020, 0021, 0022, 0024, 0027, 0033, 0035, 0039, 0041, 0042

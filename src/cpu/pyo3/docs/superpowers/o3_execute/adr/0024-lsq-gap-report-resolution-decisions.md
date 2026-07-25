# ADR 0024: LSQ Gap Report Resolution Decisions

**Date:** 2026-07-07
**Status:** Accepted
**Supersedes:** None (refines ADR 0020)
**Context:** [LSQ_GAP_REPORT.md](../LSQ_GAP_REPORT.md) identified 17 gaps (6 CRITICAL, 5 HIGH, 6 MEDIUM). This ADR documents 6 hard-to-reverse design decisions made during the grilling session resolution.

---

## Context

The LSQ gap report (2026-07-07) identified that the LSQ CL implementation, while functionally correct for its existing test suite (303 tests), deviates from the spec in 17 places. The 6 CRITICAL gaps block end-to-end pipeline integration: no dispatch-time allocation (C1), no StoreSetCL (C2), no dependent-loads mechanism (C3), no non-speculative handling (C4), no `fu_or_lsq_done_idx` (C5), no squashed-bypass (C6).

During the grilling session (Round 10), 4 decisions were made that are hard to reverse, surprising without context, and the result of real trade-offs. This ADR records them.

---

## Decision 1: Dispatch-time insert with combinational return

**Choice:** `insert_load`/`insert_store` CalleeIfcCL methods return the allocated `lq_idx`/`sq_idx` COMBINATIONALLY (computed from current `state_lq_alloc[tid]` tail pointer). The actual tail increment is committed by `@update_ff` next cycle.

**Alternatives considered:**
- **Buffered + read-back:** `insert_load` buffers; a separate `get_lq_idx(seqnum)` method reads back the index after `@update_ff` allocates. Two-cycle dispatch latency. Strictly follows CL 5-Layer (no `state_*` read in CalleeIfcCL) but adds a cycle and a second interface.
- **Direct allocation:** `insert_load` directly writes `state_*` and returns index. Violates CL 5-Layer pattern (CalleeIfcCL must not write `state_*`), risks same-cycle double-insert getting same index.

**Rationale:** Combinational return matches gem5's DynInst.lqIdx pattern (the index is `tail` before increment). The CL 5-Layer violation is acceptable because the CalleeIfcCL only READS `state_lq_alloc[tid]` (doesn't write it) — the write still happens in `@update_ff`. Same-cycle double-insert is not a concern because dispatch is single-issue per thread (one `insert_load` per tid per cycle). The returned index is correct because `@update_ff` will commit `tail = tail + 1`, making the returned index point to the newly allocated entry.

**Consequences:**
- IEW must call `insert_load`/`insert_store` at dispatch and store the returned index in the DynInst
- At execute, `execute_load(lq_idx, ...)` / `execute_store(sq_idx, ...)` use the dispatch-allocated index
- Existing tests that call `execute_load` with allocation must be updated to call `insert_load` first

---

## Decision 2: StoreSetCL as new file + MDU deletion

**Choice:** Create `store_set_cl.py` containing ONLY the SSIT/LFST/storeList/clear-counter predictor logic (extracted from `mem_dep_unit_cl.py`). Delete `mem_dep_unit_cl.py` entirely.

**Alternatives considered:**
- **Rename + strip:** Rename `mem_dep_unit_cl.py` to `store_set_cl.py`, strip non-predictor logic. Less new code but carries old naming baggage and requires careful pruning of 600+ lines.
- **Wrapper:** Keep `mem_dep_unit_cl.py`, create `store_set_cl.py` as a thin wrapper. Two-hop indirection but minimal code change.

**Rationale:** The MDU is not wired into any pipeline block (`o3_control_cl.py` has no MDU references; `iew_cl.py` imports the old `LSQCL` stub, not `LSQParentCL`). Deleting it is safe. Creating a new file with only the predictor logic produces cleaner code (StoreSetCL is ~300 lines vs MDU's 600+) and aligns with ADR 0020's 4-component decomposition. The MDU's memDeps/dependInsts/instsToReplay logic is deleted (ADR 0020: LSQ owns re-execution). The MDU's non-spec/barrier logic moves to LSQParentCL (C4).

**Consequences:**
- `store_set_cl.py` is a new file (~300 lines)
- `mem_dep_unit_cl.py` is deleted
- StoreSetCL is LSQ-private (instantiated in LSQParentCL as 4th sub-block)
- StoreSetCL interface: `check_inst(pc) → (valid, producer_seqnum)` (combinational), `violation(store_pc, load_pc)`, `issue_store(seqnum)`, `squash(squashed_num, tid)`

---

## Decision 3: AMO as LQ+SQ pair (no dual response)

**Choice:** AMO instructions allocate BOTH an LQ entry (for the read/old value) AND an SQ entry (for the write/new value) at dispatch. The LQ entry reads the old value via the normal load path. The SQ entry writes the new value via the normal store path. No dual-response mechanism needed.

**Alternatives considered:**
- **Reuse dcache_resp + extend store_complete:** D-Cache sends AMO old value via `dcache_resp(tag, data=old_value, fault)`. Parent routes to `sq_store.store_complete(tid, sq_idx, is_frag1, old_value)`. SQStoreCL sends second `lsq_execute_resp(seqnum, old_value, is_load=1)`. Extends store_complete with optional old_value param.
- **Separate dcache_amo_resp interface:** Add a new D-Cache interface specifically for AMO completions. Cleaner separation but adds interface complexity.

**Rationale:** The LQ+SQ pair approach reuses the existing load and store paths without adding new interfaces or extending `store_complete`. The LQ entry reads the old value via `dcache_resp` → `lsq_execute_resp` (the normal load completion path). The SQ entry writes the new value via `store_complete` (the normal store completion path). The key constraint: the LQ entry is marked `is_atomic` to prevent forwarding from its own SQ entry (it needs the OLD value). The SQ entry's `non_spec` flag gates execution until commit (atomicity).

**Consequences:**
- AMOs consume 2 LSQ entries (1 LQ + 1 SQ) instead of 1
- The LQ entry's `is_atomic` flag must be checked in the SQ forwarding CAM to skip the AMO's own SQ entry
- Multi-core atomicity is a known limitation (requires D-Cache AMO support for true atomicity; the LSQ TSO ordering provides single-core correctness)
- No `store_complete` signature change needed for AMO old value

---

## Decision 4: Store backpressure via rdy() (no NACK)

**Choice:** The LSQ handles D-Cache backpressure via the CL `rdy()` guard. Before sending a store, the LSQ checks `dcache_store_pa_req.rdy()`. If not ready, set `state_isStoreBlocked[tid]=True` and retry next cycle (don't advance WBIt). No `dcache_req_retry` CallerIfcCL.

**Alternatives considered:**
- **NACK-based (spec M5 original):** D-Cache sends NACK; LSQ handles `dcache_req_retry` CallerIfcCL. Matches the spec's original `state_isStoreBlocked` + `dcache_req_retry` design.
- **Stall-on-full:** LSQ stalls the entire writeback engine when any store can't be sent. Simpler but lower throughput.

**Rationale:** CL interfaces use `rdy()` guards, not NACK responses. The `rdy()` pattern is the PyMTL3 CL convention — the caller checks `rdy()` before calling, and the callee guarantees to accept if `rdy()` returns True. Adding a NACK path would violate this convention and create a redundant backpressure mechanism. The `state_isStoreBlocked` register still exists (for status reporting and retry-loop tracking), but the trigger is `rdy()==False` rather than a NACK response.

**Consequences:**
- No `dcache_req_retry` CallerIfcCL on LSQParentCL
- `state_isStoreBlocked[tid]` is set when `dcache_store_pa_req.rdy()` returns False
- `up_once_writeback_stores` checks `rdy()` before sending; if False, retries same store next cycle
- The spec's `dcache_req_retry` interface is removed from the spec (superseded by rdy() convention)

---

## Decision 5: Extend `check_inst` to return `(valid, ssid, producer_seq)` + wire `issue_store` (ADR 0025 N1 fix, 2026-07-08)

**Choice:** Extend `StoreSetCL.check_inst(pc)` to return a 3-tuple `(valid, ssid, producer_seqnum)` instead of the 2-tuple `(valid, producer_seqnum)`. The SSID (StoreSet ID linking a load PC and store PC) is stored on the SQ entry at `insert_store` time (new `ssid` field, separate from `predicted_producer_seq`). At execute time (when a store enters `fsm='executed'`), fire `issue_store(seqnum, ssid)` so the LFST is updated with the latest-issued store seqnum for that SSID.

**Background — gap N1 (CRITICAL, not MEDIUM as initially reported):** The re-review report ([LSQ_RE_REVIEW_REPORT.md](../LSQ_RE_REVIEW_REPORT.md) gap N1) found that `issue_store` is never called from `LSQParentCL`. This breaks StoreSet prediction **completely** (not "slowly" as the report claimed): the violation handler only updates SSIT, not LFST, and `check_inst` requires BOTH SSIT valid AND LFST valid to return a producer seqnum. Without `issue_store`, LFST is never populated, so `check_inst` always returns `(False, 0)` — even after violations. As a side effect, the C3 dependent-loads mechanism is also dead in production (no producer prediction → `dependents` bit vector never set → `pending_producers` never incremented). Severity elevated from MEDIUM to CRITICAL.

**Terminology clarification:** The SQ entry field `predicted_producer_seq` (added in Decision 2 / C2) has a self-contradictory comment claiming it holds "the SSID it belongs to" — it actually holds the producer's **seqnum** (returned by `check_inst`), not the SSID. The N1 fix introduces a **separate** `ssid` field on the SQ entry to hold the store's own StoreSet ID. `predicted_producer_seq` is unchanged (still holds the producer seqnum, used for C3 dependent-loads setup).

**Alternatives considered:**
- **Add `get_ssid(pc)` method:** Keep `check_inst` returning 2-tuple; add a separate combinational `get_ssid(pc) → (valid, ssid)` method. Avoids interface change but requires a second SSIT lookup at dispatch (minor perf cost, two method calls).
- **Reuse `predicted_producer_seq` as SSID (report's suggestion):** WRONG — that field holds the producer's seqnum, not the store's SSID. Conflating these breaks C3 dependent-loads setup.
- **Call `issue_store` at insert time (dispatch):** Contradicts spec §3.3 ("when a store issues (executes)"). LFST would point to stores that haven't issued yet, causing loads to wait for stores still in the SQ.

**Rationale:** Extending `check_inst` to return the SSID alongside the existing values avoids a redundant SSIT lookup (the SSID is already computed inside `check_inst` via `_ssit_lookup`). The 3-tuple return is backward-incompatible but all callers are internal to the LSQ (parent + tests), so the update is contained. The `ssid` field on the SQ entry is the natural place to carry the value from dispatch to execute time. Firing `issue_store` at execute time (when `fsm` transitions to `executed`) matches the spec and ensures the LFST always points to actually-issued stores.

**Consequences:**
- `check_inst(pc)` returns `(valid, ssid, producer_seq)` — all callers updated (parent `insert_load`/`insert_store` + tests)
- New `ssid` field on SQ entry (default 0; 0 means no StoreSet prediction for this PC)
- `issue_store(seqnum, ssid)` is fired when a store enters `fsm='executed'` (one-shot gate per entry, like `dependents_broadcast`)
- LFST is populated at store execute time → `check_inst` returns valid producer seqnums → C3 dependent-loads mechanism is activated
- `predicted_producer_seq` field is unchanged (still holds producer seqnum); its comment is corrected to remove the "SSID" confusion

---

## Decision 6: All instruction decode info at insert (dispatch) time, not execute time (N2 fix refinement, 2026-07-08)

**Choice:** All instruction DECODE info (access size, flags, op type) is captured at `insert_load`/`insert_store` (dispatch time), NOT at `execute_load`/`execute_store` (execute time). Only EXECUTE-time computed values (effective address, store data) and IQ-issue-path values (`inst_list_idx`, `squashed`) remain on the execute-time signatures.

**Background — gap N2 refinement:** N2 found that `insert_store` is missing `is_sc` and `mem_size` args (spec §1.1 signature: `insert_store(seqnum, tid, pc, is_atomic=False, is_sc=False, mem_size=0) → sq_idx`). During the grilling session, the user established the broader principle: "all instruction decode info need to be set at insert time, not execute time." This means `mem_size` and `is_lr` (currently on `execute_load`/`execute_store`) must MOVE to `insert_load`/`insert_store`, not just be added.

**Refined signatures (replaces ADR 0024 D1 execute-time signatures):**

| Method | Refined signature | Returns |
|--------|-------------------|---------|
| `insert_load` | `(seqnum, tid, pc, mem_size=0, is_lr=False, strictly_ordered=False) → lq_idx` | allocated `lq_idx` |
| `insert_store` | `(seqnum, tid, pc, mem_size=0, is_atomic=False, is_sc=False, ...) → sq_idx` | allocated `sq_idx` |
| `execute_load` | `(lq_idx, vaddr, tid, inst_list_idx=0, squashed=False)` | void |
| `execute_store` | `(sq_idx, vaddr, data, tid, inst_list_idx=0, squashed=False)` | void |

**Fields by phase:**
- **Dispatch-time (insert):** `seqnum`, `tid`, `pc`, `mem_size`, `is_lr`, `is_sc`, `is_atomic`, `is_release`, `is_all_zeros`, `cache_maintenance`, `cbo_type`, `non_spec`, `is_data_prefetch`, `strictly_ordered`, `ssid` (from StoreSet)
- **Execute-time (execute):** `vaddr` (effective address, computed by ALU), `data` (store data, computed by ALU), `inst_list_idx` (from IQ issue path), `squashed` (from IQ issue path)

**Alternatives considered:**
- **Keep `size` on `execute_store` (current design):** `size` is available at decode time (it's the instruction's access size), so deferring it to execute time is unnecessary. Having it at insert time enables earlier violation CAM setup and size-based dependents matching.
- **Add `mem_size` to insert but keep `size` on execute (redundant):** Two sources of truth for the same value — confusing and error-prone.

**Rationale:** Instruction decode info is known at dispatch time. Setting it at insert time (not execute time) is cleaner: the SQ/LQ entry is fully populated with decode info at dispatch, and execute time only fills in the computed values (vaddr, data). This matches the gem5 O3CPU pattern where `memReq` is built from the DynInst's decode-time fields. It also enables the StoreSet dependent-loads mechanism to use the access size for matching (not just address) once the dependents bit is set.

**Consequences:**
- `insert_load` gains `mem_size` and `is_lr` args; `execute_load` loses `size` and `is_lr`
- `insert_store` gains `mem_size` and `is_sc` args; `execute_store` loses `size`
- SQ entry's `size` field is set at insert time (not execute time)
- LQ entry's `size` field is set at insert time; `is_lr` set at insert time
- All existing tests that pass `size`/`is_lr` to `execute_load`/`execute_store` must be updated to pass them to `insert_load`/`insert_store` instead
- Spec §1.1 and §1.2 (ADR 0024 D1 refined signatures) are updated to reflect the new arg distribution

---

## Implementation Priority

Per the gap report and grilling session:
1. **C1 + C2** (dispatch allocation + StoreSetCL) — must be done together
2. **C3** (dependent-loads bit vector) — builds on C2
3. **C4** (non-spec handling) — independent
4. **C5** (`fu_or_lsq_done_idx`) — independent, requires `inst_list_idx` plumbing
5. **C6** (squashed-bypass) — builds on C5
6. **H1–H5** (correctness gaps) — can be done in parallel
7. **M2, M4, M5, M6** (feature gaps) — lower priority
8. **N1** (`issue_store` wiring — ADR 0024 D5) — CRITICAL, activates StoreSet prediction + C3 dependent-loads
9. **N2** (`is_sc` + `mem_size` on `insert_store`, move decode info to insert — ADR 0024 D6) — MEDIUM, activates SC fast-complete path + enforces decode-info-at-insert principle

---

## References

- [LSQ_GAP_REPORT.md](../LSQ_GAP_REPORT.md) — the 17-gap analysis
- [ADR 0020](0020-lsq-owns-re-execution.md) — LSQ-owns-re-execution (4-component decomposition)
- [CONTEXT.md](../CONTEXT.md) — Round 10 terms (Dispatch-time LSQ allocation refined, StoreSetCL, Dependent-loads broadcast refined, etc.)

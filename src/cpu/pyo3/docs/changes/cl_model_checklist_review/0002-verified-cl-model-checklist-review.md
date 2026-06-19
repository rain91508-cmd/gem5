# Verified CL Model Checklist Review Report

**Date:** 2026-06-17
**Reviewer:** Independent Verification (PyMTL3 Modeling Skill)
**Scope:** Independent verification of `0001-cl-model-checklist-review.md` against source code and `CL_MODELING_CHECKLIST.md`

---

## Executive Summary

This report independently verifies the claims in the original review (`0001-cl-model-checklist-review.md`) by cross-referencing each finding against the actual source code and the authoritative CL Modeling Checklist.

**Verification Results:**
- **14 files reviewed**
- **~100 claims examined**
- **CONFIRMED:** 52 claims (genuine violations)
- **FALSE_POSITIVE:** 6 claims (review mischaracterized correct patterns as violations)
- **NEEDS_NUANCE:** 14 claims (partially correct but missing important context)
- **MISSED_ISSUES:** 5 issues not identified in the original review

The original review overcounts violations in several areas by mischaracterizing intentional design patterns as violations. The most significant false positives are around the two-phase checkpoint allocation pattern and the `_next_`/`_reg_` state update pattern. However, the review correctly identifies genuine systemic issues: dynamic lists, plain dicts, missing `rdy()` methods, and state mutation in `@update_once`.

---

## False Positives in the Original Review

These claims in the original review are **incorrect** and should be retracted:

### FP-1: `chkpt.alloc()` in Combinational Methods Does NOT Violate State Discipline

**Original Claim (Section 1.1, Section 7):** "chkpt.alloc() called in combinational method" is listed as a state mutation violation in `bimodal_cl.py`, `gshare_cl.py`, `tage_cl.py`, `indirect_pred_cl.py`, and `ras_cl.py`.

**Verification:** FALSE_POSITIVE

`alloc()` follows the **intended two-phase allocation pattern**:
1. `alloc()` only reserves an index via `_find_free()`, adds it to the reserved set, and buffers data into `_pa_tid[]`, `_pa_idx[]`, `_pa_data[]` arrays. It does NOT write to `s.data[]`, `_head[]`, `_tail[]`, or `_next_ptr[]`.
2. `_commit_pending_allocs()` is the method that actually writes buffered data to SRAM. It is called from `@update_ff` blocks in every host component before any SRAM reads.

This is explicitly documented in `storage_manager_cl.py` lines 91-97:
> "CL state-update discipline: alloc() / insert_after() / push_back() only reserve an index and buffer the allocation data. The @update_ff block auto-commits pending allocations by writing to the SRAM."

The two-phase timing is also safe: `bb_idx` returned by `alloc()` is used only as an identifier token in the response struct. It is never used to call `get_by_index()` in the same combinational phase. All SRAM reads via `get_by_index(bb_idx)` occur inside `@update_ff` methods, which execute AFTER `_commit_pending_allocs()` has written the buffered data.

**Affected files:** `bimodal_cl.py` (L192-198), `gshare_cl.py` (L194-200), `tage_cl.py` (L332-340), `indirect_pred_cl.py` (L296-304), `ras_cl.py` (L204-212, L240-252)

### FP-2: `_next_*`/`_reg_*` Pattern is NOT "Multiple Writers"

**Original Claim (Section 1.2):** "Multiple writers to same state variable" in `bpred_unit_cl.py` for `_next_pipe_occupied`, `_next_pipe_resp`, `_next_pipe_stage1`.

**Verification:** FALSE_POSITIVE

The `_next_pipe_*` variables follow the correct CL `_next_`/`_reg_` pattern:
- `_reg_pipe_*` (registered state): ONLY written by `@update_ff` at lines 328-330 (reset) and 343-345 (commit)
- `_next_pipe_*` (next-state wires): written by combinational methods and by `@update_ff` (after commit)

The `@update_ff` writing `_next_*` after committing is the standard pipeline register pattern: (1) commit `_next_*` to `_reg_*`, then (2) compute new `_next_*` for the next cycle. This is explicitly documented at lines 153-155 and 271-272. `_reg_*` has a single writer (`@update_ff`), and `_next_*` follows the expected combinational/sequential split.

### FP-3: `Type=None` Interfaces Passing Data is NOT a Violation

**Original Claim (Section 4):** "bpu_update_req and bpu_squash_req have Type=None but pass data" in `bac_cl.py`.

**Verification:** FALSE_POSITIVE

The `Type` parameter in `CallerIfcCL`/`CalleeIfcCL` specifies the **return type**, not the argument type. `Type=None` means the interface returns no value (void), which is correct:
- `bpu_update_req` calls `BPredUnitCL._buffer_update`, which returns nothing
- `bpu_squash_req` calls `BPredUnitCL._buffer_squash`, which also returns nothing -- the response is provided through a separate `bpu_squash_resp` interface (`Type=BPUSquashResp`)

Passing data as call arguments is the expected behavior and is unrelated to the `Type` parameter.

### FP-4: `s.reset` Referenced But Not Declared is NOT an Issue

**Original Claim (Section 6):** "s.reset referenced in @update_ff but never declared as port" in `storage_manager_cl.py`.

**Verification:** FALSE_POSITIVE

`s.reset` is a built-in implicit signal in PyMTL3 that is automatically available on all `Component` instances. Every other CL component in this codebase also uses `s.reset` without declaring it. This is standard PyMTL3 practice and requires no explicit port declaration.

### FP-5: Two-Phase Checkpoint Allocation Does NOT Create Timing Hazards

**Original Claim (Section 7):** "Two-phase checkpoint allocation creates timing hazards" -- "If a train or squash_to operation targets a checkpoint in the same cycle it was allocated, it may not find the entry."

**Verification:** FALSE_POSITIVE

All `@update_ff` blocks follow the same safe ordering: commit allocs first (`_commit_pending_allocs()`), then process reads. The `bb_idx` is never used to read SRAM in the same combinational phase as allocation. The timing is safe by construction.

### FP-6: Direct Calls to Sub-Component CalleeIfcCL Interfaces is Standard CL Pattern

**Original Claim (Section 4):** "Direct method calls between components" in `bpred_unit_cl.py` to BTBCL, CPred, RASCL, IPred.

**Verification:** FALSE_POSITIVE (for bpred_unit_cl.py specifically)

All calls in `bpred_unit_cl.py` go through `CalleeIfcCL` interfaces (e.g., `s.btb.access_req(...)`, `s.cpred.lookup_req(...)`). A parent component calling a child's `CalleeIfcCL` directly is the standard and correct pattern in PyMTL3 CL. `CallerIfcCL` wiring is only needed for sibling or external connections.

---

## Needs-Nuance Findings

These claims are partially correct but require important context:

### NN-1: StorageManager's 6 Methods Mutate State Outside @update_ff

**Original Claim (Section 1.1):** "6 methods (release_head, squash_to, reset_storage, pop_front, clear, write_entry) directly mutate state"

**Verification:** CONFIRMED the methods mutate state, but the characterization as a "violation" is misleading.

The docstring at lines 95-96 explicitly states: "They MUST be called from the host's @update_ff block." All host components DO call them from `@update_ff` blocks (verified across all 7 host components). The discipline is documented and followed in practice, but there is no programmatic enforcement -- the contract is purely conventional. The real issue is **lack of enforcement**, not **violation of discipline**.

**Recommendation:** Add runtime assertions to verify these methods are called from `@update_ff` context, or wrap them so they can only be called from within the host's `@update_ff`.

### NN-2: Direct Calls to StorageManager Bypass CalleeIfcCL

**Original Claim (Section 4):** "Direct method calls to StorageManager bypass CalleeIfcCL interfaces" in all predictor files.

**Verification:** NEEDS_NUANCE -- the claim is overbroad.

Most StorageManager methods ARE exposed as `CalleeIfcCL` interfaces (`alloc`, `release_head`, `squash_to`, `reset_storage`, `get_by_index`, `is_full`, etc.). Only `_commit_pending_allocs()` bypasses CalleeIfcCL. The `_` prefix conventionally indicates an internal/private method. The claim should be narrowed to: "`_commit_pending_allocs()` bypasses CalleeIfcCL and is called directly from host components' `@update_ff` blocks."

### NN-3: Multi-Phase Dependencies in @update_ff

**Original Claim (Section 1.3):** Multi-phase dependencies in `btb_cl.py`, `indirect_pred_cl.py`, `ras_cl.py`, `ftq_cl.py`.

**Verification:** NEEDS_NUANCE -- dependencies exist but are intentional and documented.

- **btb_cl.py (L165-197):** Phase 2 reads `s.lru` modified by Phase 1. This is intentional: the update processes BEFORE MRU update so that eviction reads the pre-access LRU order. Lines 133-136 and 176 explicitly document this.
- **ras_cl.py (L129-157):** 5 sequential phases with dependencies. The ordering is intentional and documented with inline comments (L142-143, L148-149). Calling it a "5-phase pipeline" is misleading -- it is sequential processing within a single `@update_ff`, not a pipeline.
- **ftq_cl.py (L460-590):** 4-phase pipeline with documented inter-phase dependencies. The ordering is correct: clear_head_history before pop_head, control signals before data operations.

The real concern is that these patterns work correctly in simulation but may not translate directly to RTL, where each `@update_ff` block maps to a single clock edge. The sequential processing within `@update_ff` is a valid CL modeling technique; RTL conversion will need to handle the multi-step logic appropriately.

### NN-4: BAC's `_tick_resp` Written in @update_once

**Original Claim (Section 1.1):** "_tick_resp array written in @update_once" in `bac_cl.py`.

**Verification:** NEEDS_NUANCE

`_tick_resp` is persistent state (component attribute) but is overwritten every cycle by `@update_once`. It functions as a per-cycle output response, not as registered state. The pattern works correctly but does not follow the strict `_next_`/`_reg_` pattern. This is a style concern, not a functional bug.

### NN-5: BAC's Sub-Sub-Component Access

**Original Claim (Section 4):** "Direct calls to s.bpu.btb.access_req() bypass CalleeIfcCL" in `bac_cl.py`.

**Verification:** NEEDS_NUANCE

The call `s.bpu.btb.access_req()` does go through CalleeIfcCL -- `s.bpu.btb.access_req` is a `CalleeIfcCL`. However, BAC reaches through the BPU component hierarchy to access a sub-sub-component (BTB) directly. This is a **layering violation** -- BAC should ideally access the BTB through BPU's own interface, not by reaching into BPU's internal sub-components. The code comments on this at line 541.

### NN-6: BAC's FTQ Calls

**Original Claim (Section 4):** "Direct calls to s.ftq.get_oldest_bpu_anchor()" in `bac_cl.py`.

**Verification:** NEEDS_NUANCE

These calls DO go through CalleeIfcCL -- `get_oldest_bpu_anchor` is a `CalleeIfcCL` in FTQCL. The BAC comment about "lacking rdy() callbacks" (lines 222-223) is misleading. The calls are standard parent-child CalleeIfcCL invocations, not raw method calls.

### NN-7: FTQ's Multiple @update_ff Blocks

**Original Claim (Section 1.2):** "Multiple @update_ff blocks updating same StorageManager state" in `ftq_cl.py`.

**Verification:** NEEDS_NUANCE

There is only ONE `@update_ff` block in FTQCL itself (`up_ftq`). StorageManagerCL has its own `@update_ff` block that auto-commits pending allocations. FTQCL explicitly coordinates this by calling `s.sm._commit_pending_allocs()` twice (lines 432, 436) to handle scheduling uncertainty. This is an intentional cross-component coordination pattern, not an accidental conflict.

### NN-8: `_pending_decode_bpu_correction` in FrontendCL

**Original Claim (Section 1.1):** "_pending_decode_bpu_correction mutated in CalleeIfcCL methods" in `frontend_cl.py`.

**Verification:** NEEDS_NUANCE

This is NOT the standard pending buffer pattern ("buffer in combinational, consume in @update_ff"). Instead, it is "buffer in one CalleeIfcCL method, consume in another CalleeIfcCL method." The consumption happens when the external `bac_backward_ctrl` CalleeIfcCL is invoked, which is event-driven. The `@update_ff` only clears it on reset. The pattern works correctly for its purpose but deviates from the standard CL discipline.

### NN-9: Priority Ordering for Simultaneous Operations

**Original Claim (Section 7):** "No priority defined when multiple operations arrive same cycle" in predictor files.

**Verification:** NEEDS_NUANCE

- **RAS (`ras_cl.py`):** Has explicit, documented 5-phase priority ordering in `@update_ff` (lines 129-157) with inline comments explaining dependencies.
- **All other predictors:** Process operations in FIFO insertion order with no explicit priority documentation. The FIFO ordering is implicit and relies on the caller enqueueing operations in the correct order. There is no formal priority enforcement mechanism.

### NN-10: O(N) Operations

**Original Claim (Section 2):** Various O(N) operations listed.

**Verification:** NEEDS_NUANCE -- some have justification, some don't.

| File | Operation | Complexity | Justification | Verdict |
|------|-----------|------------|---------------|---------|
| `btb_cl.py` L236-238 | `list.remove()`/`list.insert()` | O(assoc) | Comment: "Parallel scan: OK for small assoc (typically 2-4 ways)" | Acceptable |
| `tage_cl.py` L313-319 | Tagged table search | O(num_tables) | None | Needs comment |
| `bpred_unit_cl.py` L815 | History walk | O(max_hist_depth) | None | Needs comment |
| `storage_manager_cl.py` L203-216 | `_find_free()` | O(depth * max_reserved) | Comment: "Bounded by depth (<=64 entries)" | Acceptable |
| `per_thread_fetch_cl.py` L1272 | `_icache_buf_find_by_txn_id()` | O(max_outstanding) | Comment: "bounded by small constant" | Needs explicit format |
| `ras_cl.py` L273-282 | `_read_stack()` scan | O(depth) | Comment: "Bounded by RAS depth" | Needs explicit format |
| `fetch_cl.py` L878 | `_count_fetching_threads()` | O(max_threads) | None | Needs comment |

### NN-11: Per-Thread Fetch I-Cache Buffer In-Place Modification

**Original Claim (Section 1.1):** "I-cache linked buffer state modified outside @update_ff" in `per_thread_fetch_cl.py`.

**Verification:** NEEDS_NUANCE

The file's own docstring (lines 25-26) explicitly acknowledges this: "I-cache linked buffer state is modified in-place during combinational phase (known violation; acknowledged incomplete refactoring)." Similarly, lines 21-22 acknowledge: "_interrupt_pending and _trap_pending are persistent state set by CalleeIfcCL methods (violation of CL discipline; should be buffered through pending wires)."

These are **known, acknowledged violations** that the developers are aware of. They should still be tracked but are not new findings.

### NN-12: `drain_fetch_queue()` Returns Dynamic List

**Original Claim (Section 3):** "result in drain_fetch_queue() uses .append()" in `per_thread_fetch_cl.py`.

**Verification:** NEEDS_NUANCE

Line 1561: `result.append(...)` in `drain_fetch_queue()`. This is a local variable returned to the caller, not persistent state. However, the return type is a Python list, which cannot be directly converted to RTL. The interface should use a fixed-size array return type instead.

### NN-13: Fetch Queue State Mutated in @update_once

**Original Claim (Section 1.1):** "FetchQueue state (_fq_*) mutated in @update_once" in `fetch_cl.py`.

**Verification:** CONFIRMED -- this is a genuine violation. `_fq_push_tail`, `_fq_pop_head`, `_fq_flush_all` directly mutate persistent state arrays and are called from `up_dispatch` (`@update_once`, line 386). The `@update_ff` block only mutates `_fq_*` during `s.reset`. During normal operation, all `_fq_*` mutations occur in `@update_once`.

### NN-14: Decode's CalleeIfcCL Mutates State Directly

**Original Claim (Section 1.1):** "_dr_pop_method (CalleeIfcCL) directly mutates _dr_* state" in `decode_cl.py`.

**Verification:** CONFIRMED -- `_dr_pop_method` (CalleeIfcCL, line 478) calls `_dr_pop_head(tid)` (line 470), which directly mutates `s._dr_data`, `s._dr_valid`, `s._dr_head`, etc. Since CalleeIfcCL methods can be invoked from any context, `_dr_*` state can be mutated outside `@update_ff`.

---

## Confirmed Issues

These claims from the original review are verified as correct:

### Section 1: State Update Discipline

| File | Lines | Issue | Severity |
|------|-------|-------|----------|
| `fetch_cl.py` | 446, 467, 535, 834, 946 | `_fq_*` state mutated in `@update_once` | Critical |
| `decode_cl.py` | 464-473, 601-615 | `_dr_pop_method` (CalleeIfcCL) directly mutates `_dr_*` state | Critical |
| `decode_cl.py` | 1081, 1146, 1188 | `_pb_*`/`_dr_*` push/pop called from `@update_once` | Critical |
| `per_thread_fetch_cl.py` | 273-274, 1498, 1505 | `_interrupt_pending`, `_trap_pending` set by CalleeIfcCL methods (acknowledged) | High |
| `per_thread_fetch_cl.py` | 1292-1312, 1333-1335 | I-cache buffer state modified in-place during combinational phase (acknowledged) | High |
| `frontend_cl.py` | 204-210 | Mutating incoming `req` parameter in `_bac_backward_ctrl_method` | Medium |

### Section 2: Algorithmic Complexity

| File | Lines | Operation | Issue |
|------|-------|-----------|-------|
| `tage_cl.py` | 313-319 | Tagged table search | O(num_tables), no justification comment |
| `bpred_unit_cl.py` | 815-916 | History walk in `_do_update` | O(max_hist_depth), no justification comment |
| `fetch_cl.py` | 878-894 | `_count_fetching_threads()` | O(max_threads), no justification comment |
| `per_thread_fetch_cl.py` | 1272, 1425 | `_icache_buf_find_by_txn_id()`, `_icache_buf_has_pending()` | Comment says "bounded" but not explicit `# Parallel scan: OK for small N` format |
| `ras_cl.py` | 273-282 | `_read_stack()` scan | Same -- comment not in explicit format |

### Section 3: Data Structures

**Dynamic Lists (CONFIRMED):**

| File | Lines | List | Pattern |
|------|-------|------|---------|
| `bimodal_cl.py` | 108, 218, 227 | `_pending_updates` | `.append()` |
| `gshare_cl.py` | 95, 215, 220, 228 | `_pending_updates` | `.append()` |
| `tage_cl.py` | 168, 355, 360, 370 | `_pending_updates` | `.append()` |
| `indirect_pred_cl.py` | 159, 319, 323, 333, 337 | `_pending_updates` | `.append()` |
| `ras_cl.py` | 89-93, 207, 293, 315 | `_pending_squash_to`, `_pending_commits`, `_pending_stack_writes` | `.append()` |
| `bpred_unit_cl.py` | 256-257, 673, 755 | `_pending_updates`, `_pending_squashes` | `.append()` |
| `fetch_cl.py` | 681 | `_next_priority_list` | `.append()` (acknowledged: "RTL: use bitmask instead") |
| `frontend_cl.py` | 227, 230, 241, 244 | `_icache_req_log`, `_decode_to_rename_log` | `.append()` (debug-only) |

**Note:** `valid_insts` in `fetch_cl.py` (L940, 951) and `decoded_insts` in `decode_cl.py` (L1140) are **local variables**, not persistent state. These are acceptable.

**Plain Dicts (CONFIRMED):**

| File | Lines | Data Structure |
|------|-------|----------------|
| `bimodal_cl.py` | 103 | `{"valid": False, "tid": 0, "ghr": 0}` |
| `gshare_cl.py` | 89 | `{"valid": False, "tid": 0, "ghr": 0}` |
| `tage_cl.py` | 144-148, 158-163 | `{"tag": 0, "counter": 0, "useful": 0}`, `{"valid": False, "tid": 0, "ghr": 0, "path_hist": 0}` |
| `indirect_pred_cl.py` | 64-71, 140 | `{"valid": False, "tid": 0, "ghr": 0, "path_hist": 0}`, `{"valid": False, "tag": 0, "target": 0}` |
| `ras_cl.py` | 33-43 | `{"valid": False, "tid": 0, "tos": 0, "used": 0, "pushed": False, "poped": False, "saved_tos_addr": 0}` |
| `btb_cl.py` | 45-57 | `{"valid": False, "tag": 0, "target": 0, ...}` |
| `storage_manager_cl.py` | 133 | Default `entry_factory = lambda: {}` |

**Non-Power-of-2 Modulo (CONFIRMED):**

| File | Lines | Expression |
|------|-------|------------|
| `ras_cl.py` | 210, 237, 255 | `% s.depth` -- not validated as power of 2 |
| `per_thread_fetch_cl.py` | 1566, 1774 | `% s._fetch_queue_size` -- not validated as power of 2 |

### Section 4: Interfaces

**Missing rdy() Methods (CONFIRMED):**

| File | Count | Key Interfaces Missing rdy |
|------|-------|----------------------------|
| `storage_manager_cl.py` | 18 of 21 | `release_head`, `squash_to`, `reset_storage`, `pop_front`, `clear`, `write_entry`, `peek_front`, and 11 read-only interfaces |

**Direct Method Calls That ARE Genuine Violations:**

| File | Lines | Caller | Callee | Issue |
|------|-------|--------|--------|-------|
| `bac_cl.py` | 550 | BACCL | BTBCL (via `s.bpu.btb`) | Layering violation: sub-sub-component access |
| `fetch_cl.py` | 505 | FetchCL | PerThreadFetchCL | `_process_cache_completion()` -- internal mutation method |
| `fetch_cl.py` | 677, 692, 716 | FetchCL | PerThreadFetchCL | `wake_from_quiesce()`, `clear_states()`, `reset_stage()` -- mutation methods without CallerIfcCL |
| `decode_cl.py` | 457-458 | DecodeCL | N/A | `decode_drain_sel` CallerIfcCL defined but never driven |

**Note:** Calls in `bpred_unit_cl.py` to sub-component CalleeIfcCL interfaces are NOT violations (see FP-6). Calls in `ftq_cl.py` to `s.sm.*` from `@update_ff` are correct per StorageManager's contract (see NN-1).

### Section 5: Data Types

**Bit Widths Not Explicit (CONFIRMED):**

All predictor files use plain Python `int` for fields that should have documented bit widths (e.g., `ghr`, `tag`, `counter`, `tos`, `target`). This is a documentation gap, not a functional bug.

### Section 6: Reset and Initialization

**Incomplete Reset Coverage (CONFIRMED):**

| File | Lines | State Not Reset |
|------|-------|-----------------|
| `fetch_cl.py` | 1103-1173 | `_pending_ftq_clear_head_history`, `_pending_ftq_pop_req` |
| `frontend_cl.py` | 227, 241 | `_icache_req_log`, `_decode_to_rename_log` (debug-only) |

### Section 7: Timing and Cycle Accuracy

**Simultaneous Operations Not Defined (CONFIRMED):**

| File | Lines | Operations |
|------|-------|------------|
| `gshare_cl.py` | 98-117 | No priority for simultaneous lookup/update/train/squash |
| `bimodal_cl.py` | 111-130 | Same |
| `indirect_pred_cl.py` | 162-186 | Same |
| `ras_cl.py` | 96-111 | Same (though RAS has documented ordering in @update_ff) |

### Section 8: Dead Code and Redundancy

**Dead State (CONFIRMED):**

| File | Lines | Dead State |
|------|-------|------------|
| `frontend_cl.py` | 155-158 | `_pending_bc`, `_pending_icache_resp` -- initialized, reset, consumed but never written with meaningful data |
| `decode_cl.py` | 457-458 | `decode_drain_sel` CallerIfcCL never driven |
| `per_thread_fetch_cl.py` | 1530-1537 | `latch_state()` -- deprecated no-op |

**Unused Parameters (CONFIRMED):**

| File | Lines | Parameter |
|------|-------|-----------|
| `btb_cl.py` | 79, 85 | `num_threads` stored but never used |
| `per_thread_fetch_cl.py` | 1084 | `static_inst=None` parameter never used |

**Debug Code Not Isolated (CONFIRMED):**

| File | Lines | Debug Code |
|------|-------|------------|
| All predictor files | Various | `checkpoint_count()` -- O(N) debug-only method exposed as public |
| `frontend_cl.py` | 227-252 | `_icache_req_log`, `_decode_to_rename_log` -- unbounded debug logging |
| `decode_cl.py` | 1287-1291 | Trace logic in `@update_once` |

### Section 9: Documentation

**Docstring/Output Mismatch (CONFIRMED):**

| File | Lines | Issue |
|------|-------|-------|
| `frontend_cl.py` | 361-366, 400-401 | Docstring shows `ic=1 it=0 dr=2 sq=0 bp=0` but actual output is `ic=1 dr=2 bp=0` |

**Missing State Invariants (CONFIRMED):**

| File | Lines | Issue |
|------|-------|-------|
| `ras_cl.py` | 1-18 | Header documents interface contract but not state invariants |

---

## Missed Issues (Not in Original Review)

These issues were not identified in the original review:

### MI-1: StorageManager `_commit_pending_allocs()` Bypasses CalleeIfcCL

While the original review noted "direct method calls to StorageManager," it did not specifically identify that `_commit_pending_allocs()` is the ONLY method that bypasses CalleeIfcCL. All other StorageManager methods are properly wrapped. This should be addressed by either:
- Making `_commit_pending_allocs()` a CalleeIfcCL with `rdy=lambda: True`
- Or documenting it as an internal coordination method that is exempt from the interface requirement

**Files affected:** All predictor files, `ftq_cl.py`

### MI-2: StorageManager's `_find_free()` Called from `rdy` Lambdas

`_find_free()` is O(depth * max_reserved) and is called from `alloc_rdy` (line 480) and `insert_after_rdy` (line 526). This means readiness checks are O(N) combinational operations per cycle, which could create timing issues in RTL.

**File:** `storage_manager_cl.py` lines 480, 526

### MI-3: Per-Thread Fetch `drain_fetch_queue()` Returns Dynamic List

The `drain_fetch_queue()` method (line 1543) returns a Python list built with `.append()`. While the list is a local variable, the return type itself is a dynamic list that cannot be directly converted to RTL. The interface should use a fixed-size array return type.

**File:** `per_thread_fetch_cl.py` line 1543-1568

### MI-4: Per-Thread Fetch `_icache_buf_allocate()` Mutates State in Combinational Context

`_icache_buf_allocate()` (lines 1277-1314) directly mutates `_icache_buf_state`, `_icache_buf_vaddr`, `_icache_buf_data`, `_icache_free_list_head`, `_icache_buf_head`, `_icache_buf_tail`, `_icache_buf_count`, and `_next_txn_id`. These are called from `_fetch_cache_line()` and `_pipeline_icache_accesses()`, which are called from `tick()` via `_tick_dispatch()` (CalleeIfcCL). This is the same acknowledged violation as the I-cache buffer in-place modification.

**File:** `per_thread_fetch_cl.py` lines 1277-1314

### MI-5: `decode_cl.py` `_pb_flush_all` and `_dr_flush_all` Called from Backward Ctrl Processing

The original review noted push/pop in `@update_once` but missed that `_pb_flush_all` and `_dr_flush_all` are also called from backward control processing in `up_dispatch` (lines 1058-1059), which is also `@update_once`. These flush methods directly mutate state.

**File:** `decode_cl.py` lines 1058-1059

---

## Revised Top 10 Critical Issues

Based on the verified findings, the top 10 most critical issues for RTL conversion are:

1. **Dynamic lists in all predictor files** -- `_pending_updates`, `_pending_squashes`, `_pending_commits`, etc. use `.append()` which is not synthesizable. Replace with fixed-size arrays and write pointers.

2. **Plain dicts instead of @dataclass** -- All checkpoint entries, BTB entries, and target cache ways use plain Python dicts. Convert to `@dataclass` with explicit field types.

3. **fetch_cl.py: State mutated in @update_once** -- `_fq_*` state mutated in `@update_once` instead of `@update_ff`. Must restructure to use pending buffer pattern.

4. **decode_cl.py: State mutated in @update_once and CalleeIfcCL** -- `_pb_*`/`_dr_*` state mutated in `@update_once`; `_dr_pop_method` (CalleeIfcCL) directly mutates state.

5. **storage_manager_cl.py: 18 CalleeIfcCL ports missing rdy()** -- Prevents proper handshaking. Add `rdy` lambdas to all declarations.

6. **per_thread_fetch_cl.py: I-cache buffer in-place modification** -- Acknowledged violation; I-cache linked buffer state modified in combinational phase without double-buffering.

7. **Non-power-of-2 modulo indexing** -- `ras_cl.py` (`% s.depth`) and `per_thread_fetch_cl.py` (`% s._fetch_queue_size`) without power-of-2 validation.

8. **BAC layering violation** -- `s.bpu.btb.access_req()` reaches through BPU hierarchy to access sub-sub-component directly.

9. **Missing O(N) justification comments** -- Several O(N) operations lack the required `# Parallel scan: OK for small N` format.

10. **Incomplete reset coverage** -- `fetch_cl.py` and `frontend_cl.py` have state variables not reset in `@update_ff`.

---

## Summary Statistics

| Category | Original Review Count | Verified Count | Change |
|----------|----------------------|----------------|--------|
| Confirmed violations | ~100 | 52 | -48 (false positives and overcounting removed) |
| False positives | 0 | 6 | +6 (new category) |
| Needs-nuance | 0 | 14 | +14 (new category) |
| Missed issues | 0 | 5 | +5 (new findings) |

**Key Takeaway:** The original review correctly identifies the systemic issues (dynamic lists, plain dicts, missing rdy(), state mutation in @update_once) but overcounts violations by mischaracterizing intentional design patterns (two-phase allocation, _next_/_reg_ pattern, parent-child CalleeIfcCL calls) as violations. The verified violation count is approximately half the original estimate.

---

**Report Generated:** 2026-06-17
**Verification Tool:** PyMTL3 Modeling Skill (Independent Verification)
**Source Review:** `0001-cl-model-checklist-review.md`
**Checklist Version:** CL_MODELING_CHECKLIST.md (as of 2026-06-17)

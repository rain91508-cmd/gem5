# CL Model Checklist Violations Report — VERIFIED

**Generated:** June 17, 2026

**Methodology:** Independent verification of each claimed violation in the original review against actual source code. Each violation classified as:
- **TRUE** — violation confirmed
- **FALSE POSITIVE** — not a violation (combinational wire, documented pattern, etc.)
- **PARTIAL** — partially true, partially false positive
- **UNCERTAIN** — depends on parameter configuration

**Reference:** [CL_MODELING_CHECKLIST.md](file:///home/cp/gem5/.trae/skills/pymtl3-modeling/CL_MODELING_CHECKLIST.md)

---

## Executive Summary

Original report claimed **52 violations** across 14 files. Verified result: **42 TRUE violations**, **7 FALSE POSITIVES**, **3 PARTIAL/UNCERTAIN**.

After grilling session (June 17, 2026) with domain expert:
- **3 UNCERTAIN items resolved → FALSE POSITIVES** (parameters constrained to power of 2)
- **StorageManager redesign** eliminates 3 original violations via global free list (see [ADR-0001](../adr/0001-storage-manager-global-free-list.md))
- **CL_MODELING_CHECKLIST.md updated** with debug-only code and line_trace guidelines

Key corrections:
1. StorageManager's `_pending_allocs`/`_inserts` and `_alloc_reserved` follow the documented pending-buffer pattern — **FALSE POSITIVES**
2. `_squash_resp` (bpred_unit_cl.py) is a combinational response wire — **FALSE POSITIVE**
3. `_pending_squashes` (bpred_unit_cl.py) is bounded by rdy condition (size ≤ 1) — **FALSE POSITIVE**
4. StorageManager O(N) loops have documented "Parallel scan: OK" comments — **FALSE POSITIVES** (also moot after free list redesign)
5. `_icache_buf_has_pending` has a justification comment — **FALSE POSITIVE**
6. All modulo operations use power-of-2 parameters — **FALSE POSITIVES** (resolved from UNCERTAIN)

---

## 1. State Update Discipline (Critical)

Original claim: 15 violations. Verified: **10 TRUE, 0 PARTIAL, 2 FALSE POSITIVE, 0 UNCERTAIN**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [bac_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bac_cl.py) | `_last_valid_bb_idx` updated outside `@update_ff` | 186, 267-268, 590, 661 | **TRUE** | Persistent state modified in `@update_once` rather than buffered through pending variable |
| 2a | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | `_squash_resp` modified outside `@update_ff` | 651, 692, 696, 699, 710 | **FALSE POSITIVE** | Combinational response wire — written and read in the same combinational phase as `squash_resp` method return value |
| 2b | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | `_placeholder_preallocated` modified outside `@update_ff` | 696, 699, 710 | **TRUE** | Persistent flag modified in combinational `_buffer_squash` and read in `@update_ff` `_do_squash_placeholder` — crosses cycle boundary |
| 3 | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | `_squash_resp`, `_placeholder_preallocated` not reset in `@update_ff` | 284-303 | **TRUE** | Neither variable is explicitly assigned in the `if s.reset:` branch of `up_bpu` |
| 4 | [decode_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py) | `reset_stage()` modifies `_reg_*` and `_next_*` outside `@update_ff` | 1460-1514 | **TRUE** | Direct modification of both registered state (`_reg_*`) and next-state wires (`_next_*`) outside `@update_ff` |
| 5 | [decode_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py) | Buffer state modified in both `@update_once` and `@update_ff` | 502-633, 1316-1337 | **TRUE** | `_pb_*` and `_dr_*` arrays modified directly in `@update_once` helper methods (push/pop/flush) |
| 6 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | `_fq_*` arrays modified in `@update_once` via helper methods | 1009-1062, 449, 470, 538 | **TRUE** | Fetch queue state (`_fq_push_tail`, `_fq_pop_head`, `_fq_flush_all`) modified in `@update_once` |
| 7 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | `reset_stage()`, `clear_states()` modify state outside `@update_ff` | 691-706, 709-741 | **TRUE** | Directly modify `_ftq_head`, `_icache_resp_buf`, `_bac_resteer_ack_buf`, `_fq_*` state |
| 8 | [ftq_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ftq_cl.py) | `_pending_push_to_fetch` updated in both `@update_ff` and `@update_once` | 567, 596, 630, 640, 655, 662, 700 | **TRUE** | Set to `True` in `@update_ff` and `False` in `@update_once` — same variable, two update domains |
| 9 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | `_interrupt_pending`, `_trap_pending` modified outside `@update_ff` | 606, 1489, 1496 | **TRUE** | Persistent state flags modified in CalleeIfcCL methods (combinational) |
| 10 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | I-cache buffer state modified in-place outside `@update_ff` | 1280-1400 | **TRUE** | I-cache linked buffer (`_icache_buf_*`, `_icache_free_list_*`) modified in multiple combinational paths; code comments acknowledge incomplete refactoring |
| 11 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | Temp variables `_resp`, `_current_ftq_*` not cleared after use | 487, 716-717 | **TRUE** | Stale values persist across cycles; should be cleared or modeled as local variables |
| 12 | [storage_manager_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/storage_manager_cl.py) | `_alloc_reserved` modified in `alloc()` (outside `@update_ff`) | 110, 139 | **FALSE POSITIVE** | Documented pending-buffer pattern: `_alloc_reserved` acts as combinational reservation; entries committed to SRAM in `commit_pending_allocs()` from `@update_ff` |
| 13 | [storage_manager_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/storage_manager_cl.py) | `_pending_allocs`, `_pending_inserts` modified in `alloc()`, `insert_after()` | 111, 140 | **FALSE POSITIVE** | Canonical pending buffer pattern — these ARE the buffers that are consumed by `commit_pending_allocs()` in `@update_ff` |

---

## 2. Algorithmic Complexity

Original claim: 11 violations. Verified: **5 TRUE, 6 FALSE POSITIVE, 0 UNCERTAIN**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [decode_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py) | Modulo with non-power-of-2 `max_threads` | 979, 1131 | **FALSE POSITIVE** | `MaxThreads` is constrained to power of 2 per spec Section 8. Modulo maps to bitwise AND in RTL. |
| 2 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | O(N) list membership check `tid not in _next_priority_list` | 685 | **TRUE** | O(N) operation on common path (thread activation). N is `max_threads` (small constant) but no justification comment. Can be replaced with bitmask in RTL. |
| 3 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | `_priority_list` dynamically grows with `append()` | 174, 217, 686 | **TRUE** | `_next_priority_list.append(tid)` (line 686) dynamically grows the list by one per thread activation; bounded by `max_threads` but still uses `list.append()`. Add note for RTL: use bitmask. |
| 4 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | Non-power-of-2 modulo `% _max_threads` unconfirmed | 615, 617 | **FALSE POSITIVE** | Same as #1 — `MaxThreads` is power of 2 per spec. |
| 5 | [ftq_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ftq_cl.py) | O(N) iteration on common-case without justification comment | 585-596, 601-611, 617-640 | **TRUE** | Multiple `for tid in range(s._max_threads)` loops; N is `max_threads` (small constant, ≤8). Add `# Bounded by max_threads (small constant)` comment. |
| 6 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | O(N) linear scans `_icache_buf_find_by_txn_id()`, `_icache_buf_has_pending()`, Discarded scan | 1256-1258, 1416-1421, 1392-1396 | **PARTIAL** | `_icache_buf_find_by_txn_id` (1256-1258) and Discarded scan (1392-1396) lack justification — **TRUE**. `_icache_buf_has_pending` (1416-1421) has "O(max_outstanding) but bounded by small constant" comment — **FALSE POSITIVE** |
| 7 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | `_fetch_queue_size` modulo without power-of-2 confirmation | 1557, 1764-1765 | **FALSE POSITIVE** | `FetchQueueDepth` is constrained to power of 2 per spec. |
| 8 | [storage_manager_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/storage_manager_cl.py) | `_find_free()` O(depth) scan without "OK for small N" comment | 220-223 | **FALSE POSITIVE** | Line 219 has explicit comment: `# Parallel scan: OK for small depth (<=64 entries)`. Also moot after free list redesign (O(1) alloc). |
| 9 | [storage_manager_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/storage_manager_cl.py) | `squash_to()` O(depth) loop for freeing entries | 286-296 | **FALSE POSITIVE** | Line 284 has explicit comment: `# Bounded loop: OK for small depth (<=64 entries)`. Also moot after free list redesign (O(1) append). |
| 10 | [storage_manager_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/storage_manager_cl.py) | `_is_reachable()` O(depth) scan | 307-314 | **FALSE POSITIVE** | Bounded by depth (≤64 entries). To be replaced with debug assertion per grill session. |

---

## 3. Data Structures

Original claim: 6 violations. Verified: **6 TRUE, 1 FALSE POSITIVE**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | `_pending_updates` is dynamic Python list | 230 | **TRUE** | Unbounded within cycle: `rdy=lambda: True`, any number of callers can append |
| — | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | `_pending_squashes` is dynamic Python list | 231 | **FALSE POSITIVE** | Bounded to ≤1 via admission control: `rdy=lambda: len(s._pending_squashes) == 0`; effectively a scalar |
| 2 | [gshare_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/gshare_cl.py) | `_pending_updates` is dynamic Python list | 93 | **TRUE** | Same pattern — unbounded within cycle, all interfaces always ready |
| 3 | [bimodal_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bimodal_cl.py) | `_pending_updates` is dynamic Python list | 107 | **TRUE** | Same pattern |
| 4 | [ras_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ras_cl.py) | `_pending_stack_writes`, `_pending_squash_to`, `_pending_commits` are dynamic lists | 88-92 | **TRUE** | All three are dynamic lists; `_pending_stack_writes` additionally uses O(N) reverse scan in `_read_stack` |
| 5 | [indirect_pred_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/indirect_pred_cl.py) | `_pending_updates` is dynamic Python list | 158 | **TRUE** | Same pattern — 4 interface methods with `rdy=lambda: True` can all append |
| 6 | [tage_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/tage_cl.py) | `_pending_updates` is dynamic Python list | 167 | **TRUE** | Same pattern |

---

## 4. Interfaces

Original claim: 6 violations. Verified: **5 TRUE, 1 FALSE POSITIVE**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [bac_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bac_cl.py) | Direct calls to sub-component methods (FTQ/BPU) | 336, 370, 433, 451, 461, 467, 484, 490, 547 | **TRUE** | Bypasses `CalleeIfcCL`/`CallerIfcCL` interfaces; calls sub-component methods directly |
| 2 | [bac_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bac_cl.py) | Direct access to sub-component internal state | 849, 851 | **TRUE** | `s.ftq._sm.count[tid]` and `s.bpu.hist_buf.count[tid]` read internal StorageManager state directly |
| 3 | [bac_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bac_cl.py) | `Type=None` interfaces pass data | 207-208, 221-223 | **TRUE** | `Type=None` interfaces carry implicit data rather than using typed interface structs |
| 4 | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | `Type=None` interfaces `update_req`, `squash_req` pass implicit data | 258-262 | **TRUE** | `update_req` and `squash_req` are `Type=None` but carry implicit data through pending buffers |
| 5 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | `Type=None` interfaces pass data | 145-146, 383, 444, 484, 488, 493, 568 | **TRUE** | `pt_squash_*`, `pt_control_*`, `ftq_clear_head_history` use `Type=None` with implicit data |
| 6 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | `Type=None` interfaces pass data | 417, 422, 440, 444 | **TRUE** | `squash_ifc`, `control_ifc` use `Type=None` with implicit data |

---

## 5. Data Types

Original claim: 7 violations. Verified: **7 TRUE**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | `_make_hist_entry()` returns plain dict, not `@dataclass` | 78-102 | **TRUE** | Returns `dict` with string keys — not synthesizable; should use `@dataclass` |
| 2 | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | Int fields lack documented bit widths | 87-102 | **TRUE** | None of the dict values specify bit widths (e.g., `"type"`, `"pc"`, `"condBbIdx"`) |
| 3 | [decode_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py) | Integer fields lack explicit bit widths | 175-212 | **TRUE** | `@dataclass` fields like `dec_squash_next_pc: int = 0` lack documented bit width ranges |
| 4 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | `StallFlags` uses `__init__` instead of `@dataclass` | 78-87 | **TRUE** | Should use `@dataclass` per Checklist Section 5 |
| 5 | [ftq_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ftq_cl.py) | `FTQEntry` uses `__slots__` instead of `@dataclass` | 56-88 | **TRUE** | Should convert to `@dataclass` per Checklist |
| 6 | [ftq_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ftq_cl.py) | Int fields lack documented bit widths | 80-87 | **TRUE** | `tid`, `start_pc`, `end_pc`, etc. have no bit width documentation |
| 7 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | Fields lack documented bit widths | 247, 254-260, 279-290 | **TRUE** | `_pc`, `_fetch_offset`, `_next_txn_id`, `_fetch_queue_*` fields lack bit width documentation |

---

## 6. Reset and Initialization

Original claim: 2 violations. Verified: **2 TRUE**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [ftq_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ftq_cl.py) | `FTQEntry` fields not reset in `@update_ff` reset branch | 525-548, 80-87 | **TRUE** | Individual `FTQEntry` fields (`tid`, `start_pc`, etc.) are not explicitly reset in the `@update_ff` reset branch; only the StorageManager entries are cleared |
| 2 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | `_resp`, `_current_ftq_*` not reset in `@update_ff` | 301, 305-306, 314-377 | **TRUE** | Temporary variables declared as state fields but not explicitly reset in `@update_ff` reset branch |

---

## 7. Timing and Cycle Accuracy

Original claim: 1 violation. Verified: **1 TRUE**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | In-place state modification creates combinational timing mismatch | 1280-1400 | **TRUE** | I-cache buffer state modified in-place in combinational methods; writes are visible same-cycle, which would not match RTL register timing |

---

## 8. Dead Code and Redundancy

Original claim: 5 violations. Verified: **4 TRUE, 1 FALSE POSITIVE**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | Unused parameter `_req` in `_drain_complete()` | 718 | **TRUE** | `s._drain_complete(s, _req)` — `_req` parameter is never used in the method body |
| 2 | [decode_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py) | `decode_drain_sel` interface never used | 457, 409-411, 1279-1284 | **TRUE** | Interface exists but is never called from any consumer |
| 3 | [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | `_trace_enabled` never modified after initialization | 179 | **FALSE POSITIVE** | While `_trace_enabled` is never modified within fetch_cl.py itself, it IS set by `FrontendCL.set_trace_enabled()` which propagates to `s.fetch._trace_enabled`. This is a standard debug flag pattern. |
| 4 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | Unused parameters in multiple methods | 666, 1261, 1326, 1371, 1403, 1715 | **TRUE** | Multiple methods have parameters (`tid`, `vaddr`) that are never used in the method body |
| 5 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | State fields never modified after initialization | 222-235, 231 | **TRUE** | Several state fields are initialized in `construct()` but never modified thereafter (should be constants, not state) |

---

## 9. Documentation

Original claim: 2 violations. Verified: **2 TRUE**

| # | File | Claim | Lines | Verdict | Reasoning |
|---|------|-------|-------|---------|-----------|
| 1 | [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | Missing interface contract and state invariants in header | 1-7 | **TRUE** | Module docstring only describes purpose and spec reference; no interface contract or state invariants. (Class docstring has parameter docs but not contract/invariants.) |
| 2 | [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | State invariants not documented in header | 1-18 | **TRUE** | Header describes purpose but lacks explicit state invariants documentation |

---

## 10. Files Without Violations (Confirmed)

| File | Status |
|------|--------|
| [frontend_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/frontend_cl.py) | **Confirmed: No violations** |
| [btb_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/btb_cl.py) | **Confirmed: No violations** |

Both files serve as good reference implementations for CL modeling discipline.

---

## Summary by File

| File | Original Count | Verified Count | Most Critical Issue |
|------|---------------|----------------|---------------------|
| [per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) | 11 | 10 (+1 FP) | I-cache buffer state modified outside `@update_ff` |
| [decode_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py) | 7 | 7 | `reset_stage()` modifies state outside `@update_ff` |
| [fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) | 7 | 6 (+1 FP) | `_fq_*` arrays modified in `@update_once` |
| [bpred_unit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py) | 7 | 8 (+1 FP) | State variables modified outside `@update_ff` |
| [bac_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bac_cl.py) | 4 | 4 | Direct sub-component calls bypassing interfaces |
| [ftq_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ftq_cl.py) | 5 | 5 | Multi-phase dependency in `@update_ff` |
| [storage_manager_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/storage_manager_cl.py) | 3 | 0 (3 FP) | No violations — all original claims are false positives |
| [gshare_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/gshare_cl.py) | 1 | 1 | Dynamic list for pending updates |
| [bimodal_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bimodal_cl.py) | 1 | 1 | Dynamic list for pending updates |
| [ras_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/ras_cl.py) | 1 | 1 | Dynamic lists for pending operations |
| [indirect_pred_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/indirect_pred_cl.py) | 1 | 1 | Dynamic list for pending updates |
| [tage_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/tage_cl.py) | 1 | 1 | Dynamic list for pending updates |
| [frontend_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/frontend_cl.py) | 0 | 0 | No violations |
| [btb_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/btb_cl.py) | 0 | 0 | No violations |

**Key changes from original:**
- storage_manager_cl.py: 3 violations → 0 (all FALSE POSITIVES — documented patterns)
- bpred_unit_cl.py: 7 → effectively 8 (one claim split: _squash_resp FP, _placeholder_preallocated TRUE)

---

## Key Differences from Original Report

### FALSE POSITIVES Removed (7)

1. **`_squash_resp` (bpred_unit_cl.py)**: Combinational response wire, not state
2. **`_pending_squashes` (bpred_unit_cl.py)**: Bounded ≤1 by admission control
3. **`_alloc_reserved` (storage_manager_cl.py)**: Documented reservation set
4. **`_pending_allocs`/`_pending_inserts` (storage_manager_cl.py)**: Canonical pending buffer pattern
5. **storage_manager_cl.py O(N) loops**: All have "OK for small N" comments
6. **`_icache_buf_has_pending` (per_thread_fetch_cl.py)**: Has justification comment
7. **`_trace_enabled` (fetch_cl.py)**: Standard debug flag, modified externally

### UNCERTAIN Items (3 → 0, all resolved)

1. ~~**decode_cl.py modulo max_threads**~~ → **FALSE POSITIVE**: `MaxThreads` is power of 2 per spec
2. ~~**fetch_cl.py modulo max_threads**~~ → **FALSE POSITIVE**: `MaxThreads` is power of 2 per spec
3. ~~**per_thread_fetch_cl.py modulo fetch_queue_size**~~ → **FALSE POSITIVE**: `FetchQueueDepth` is power of 2 per spec

---

## Recommended Fix Priority (Updated)

### High Priority (Block RTL Conversion)

1. **State Update Discipline** — Move all persistent state mutations to `@update_ff` blocks
   - per_thread_fetch_cl.py I-cache buffer (10+ state variables)
   - decode_cl.py preload/decode-rename buffer arrays
   - fetch_cl.py fetch queue arrays
   - bac_cl.py `_last_valid_bb_idx`
2. **Multi-phase dependencies** — Remove cross-phase reads in `@update_ff` (ftq_cl.py)
3. **Dynamic Python lists** — Replace with fixed-size valid-flag arrays (8 remaining instances after removing FP)

### Medium Priority

1. **Interface violations** — Remove direct sub-component calls (bac_cl.py), convert `Type=None` interfaces
2. **Data types** — Convert dicts/`__slots__` to `@dataclass`, document bit widths on all integer fields
3. **Reset initialization** — Ensure all state has explicit reset values (bpred_unit_cl.py `_squash_resp`, `_placeholder_preallocated`; ftq_cl.py `FTQEntry` fields)

### Low Priority (Cleanup)

1. **Algorithmic complexity** — Add `# Bounded by max_threads (small constant)` comments to O(max_threads) loops (ftq_cl.py, per_thread_fetch_cl.py)
2. **Dead code** — Remove unused parameters and state fields
3. **Documentation** — Add missing interface contracts and invariants (bpred_unit_cl.py, per_thread_fetch_cl.py)
4. **Trace isolation** — Move `_trace_enabled` checks from `@update_once` to `line_trace()` methods

### Design Improvements (ADR-0001)

- **StorageManager global free list** — Replace `valid[N]` + `count[tid]` with global free list (`free_head`/`free_tail`). Eliminates O(N) priority encoder, O(N) squash_to loop, and `_is_reachable()`. See [ADR-0001](../adr/0001-storage-manager-global-free-list.md).

---

## Files Without Violations (Confirmed)

- [frontend_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/frontend_cl.py)
- [btb_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/btb_cl.py)

These files serve as good reference implementations for the CL modeling discipline.

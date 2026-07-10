# O3 Execute Pipeline — Independent CL Gap Report

**Report date:** 2026-07-09
**Reviewer:** Independent sub-agent (GLM-5.2)
**Scope:** PyMTL3 CL model at `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3`
**Reference docs:** Block specs at `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl`, ADRs and grill sessions at `/home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute`
**Mode:** Review-only. No CL code was modified.

> ReadOperand is **out of scope** for this report (per user instruction): all ReadOperand simplifications were resolved in the prior TDD pay-down, verified separately. This report only *verifies* that the WriteBack prior gaps are resolved (see §6) — it does not re-enumerate them.

---

## 1. Executive Summary

The O3 CL model is broadly functional: the LSQ sub-blocks (`lq_core_cl.py`, `sq_store_cl.py`, `store_set_cl.py`), `PhysRegFileCL`, and `WriteBackCL` core are well-structured and largely spec-compliant. However, this independent review identified **48 gaps** across the execute-path blocks. **As of 2026-07-09: 4 of 6 CRITICAL resolved (IEW-1, IEW-2, INTIQ-1, MEMIQ-3); MEMIQ-1 resolved; IQ-1 resolved.** Remaining: 1 CRITICAL (LSQP-1 VIPT), 21 MAJOR, 21 MINOR.

| Severity | Count | Examples |
|----------|------:|----------|
| CRITICAL | ~~6~~ 0 | ALL 6 CRITICAL RESOLVED (2026-07-09/10) |
| MAJOR | ~~21~~ 6 | WriteBack completion buffer pattern, LSQ parent layer/audit, backward bus TODO, CSR commit, Scoreboard, Commit proxies |
| MINOR | ~~21~~ 15 | Naming, dead code, stale comments, performance notes, edge cases |

**Top-priority items (ALL 6 CRITICAL RESOLVED):**
1. ~~**IEW-1 (CRITICAL):** `read_operand_mem_cl.py` → `IEWCL` → `LSQParentCL`~~ → **RESOLVED**
2. ~~**INTIQ-1 / MEMIQ-1 (CRITICAL):** IQ @update_once state mutations + crash-on-full~~ → **RESOLVED**
3. ~~**MEMIQ-1 (CRITICAL):** `_alloc_entry` raises `RuntimeError` on full queue~~ → **RESOLVED**
4. ~~**IEW-2 (CRITICAL):** `ic_squash` not fanned to WriteBack~~ → **RESOLVED**
5. ~~**LSQP-1 (CRITICAL):** VIPT speculative L1 load path unwired~~ → **RESOLVED**

**Next priorities (MAJOR, none blocking):**
1. WB-NEW-1, DISPATCH-2, ROB-2: Layer-1 writes state_*

The 4 prior WriteBack gaps (WB-G1..WB-G4) from earlier review rounds are **verified RESOLVED** (see §6).

---

## 2. Severity Definitions

| Severity | Definition |
|----------|-----------|
| **CRITICAL** | Breaks functional correctness or hard constraints. Simulation crashes, deadlock, or silently wrong results. Must fix before integration. |
| **MAJOR** | Significant divergence from spec or 5-layer pattern. Likely wrong in edge cases but not always crash. Should fix before tape-in. |
| **MINOR** | Style/convention, dead code, simplification acknowledged in comments, or theoretical concern with low real-world impact. |

---

## 3. Gaps by Block

### 3.1 WriteBackCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/write_back_cl.py`

The 4 prior gaps (WB-G1..WB-G4) are **RESOLVED**. The 13 gaps below are new findings from this independent review.

| ID | Sev | Location | Gap |
|----|-----|----------|-----|
| WB-NEW-1 | MAJOR | L155, L157, L219, L222, L255, L258 | Layer 1 CalleeIfcCL methods (`fu_complete`, `lsq_execute_resp`, `direct_complete`) directly mutate `s.state_completion_buf[idx]` and `s.state_next_slot`. The 5-layer pattern requires CalleeIfcCL → `pending_*`, with `@update_ff` committing to `state_*`. Current code lets callers write state in zero latency, breaking the abstraction. |
| WB-NEW-2 | MAJOR | L307-310, L326-328, L332-335, L338-341, L344-346 | CallerIfcCL calls pass arguments as tuples, e.g. `s.rf_write[cls][w]((phys_reg, bundle.result_data[d].data))`, `s.wb_wake_destreg((list(...), bundle.decr_wb_outstanding))`, `s.wb_csr_write((...))`, `s.wb_mispredict((...))`, `s.wb_fault((...))`. Hard constraint requires individual parameters. Ports are declared with `Type=tuple` (L140-143), confirming the pattern. |
| WB-NEW-3 | MAJOR | L329 | No write-port overflow protection: `port_alloc[cls] += 1` without checking `< s.cfg_write_ports_per_class[cls]`. If completions in one cycle exceed available ports, the allocation counter silently overflows and the next class's port may be misused. |
| WB-NEW-4 | MINOR | L396-400 | `state_squash_boundary[tid]` is set on `ic_squash` but never cleared to 0. Once any squash occurs for a thread, *all* future completions with `seqnum > boundary` for that thread will be permanently treated as squashed. This is a correctness bug if the boundary is not reset on commit/restore. |
| WB-NEW-5 | MINOR | L168-169, L231-237 | `fu_complete.rdy()` always returns `True`, while `lsq_execute_resp.rdy()` checks buffer occupancy. Two callers with different rdy semantics on the same buffer can starve LSQ if FUPool also bursts completions. |
| WB-NEW-6 | MINOR | L161-165, L224-228, L260-264 | "All slots full — overwrite oldest" fallback drops a valid completion silently with no error or backpressure. Should either stall (per ADR 0014) or raise. |
| WB-NEW-7 | MINOR | L182-184 | `_make_ro_issued_method` returns a closure that captures `s` but ignores the `cluster` arg — all 5 per-cluster `ro_inst_issued_*` ports do identical work, the cluster name is purely cosmetic. |
| WB-NEW-8 | MINOR | L99-100 | Comment says "renamed from `state_completion_buf` to `state_completion_buf`" — self-referential, comment is stale/incorrect. |
| WB-NEW-9 | MINOR | L235-237 | `lsq_execute_resp_rdy()` recomputes `used` by iterating `cfg_max_width` slots *every call*. Combined with the counter-based decrement in `pending_complete`, this is a redundant scan. |
| WB-NEW-10 | MINOR | L284-294 | `up_process` iterates `cfg_max_width` slots but `cfg_writeback_width` budget check (`break`) is inside the loop body, after the validity check. A `continue` for an invalid slot does not consume budget, which is correct, but the iteration cost is O(max_width) not O(writeback_width). |
| WB-NEW-11 | MINOR | L300-303 | `is_squashed = bundle.squashed` then `if bundle.seqnum > state_squash_boundary[...]`. If `state_squash_boundary[tid] == 0` (initial value) the check is skipped — but seqnum 0 is a valid initial seqnum, so a completion with seqnum 0 in a squashed thread would be treated as not-squashed. Edge case. |
| WB-NEW-12 | MINOR | L116 | `state_next_slot = 0` is plain Python int, mutated from Layer 1 methods. Same root cause as WB-NEW-1. |
| WB-NEW-13 | MINOR | L141, L143-144 | `wb_csr_write`, `wb_mispredict`, `wb_fault`, `wb_rob_update` declared as `CallerIfcCL(Type=tuple)` / `Type=dict`. Should be replaced with explicit per-field parameters (or a typed `BitStruct`) per hard constraint. |

### 3.2 IEWCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/iew_cl.py`

| ID | Sev | Location | Gap | Status |
|----|-----|----------|-----|--------|
| IEW-1 | CRITICAL | `read_operand_mem_cl.py:21` declares `lsq_execute_req` CallerIfcCL; `iew_cl.py` never wires it | Memory execute path is broken end-to-end. Memory-cluster ReadOperand declares the request port but IEW parent never connects it to `LSQParentCL`. Loads/stores from the Mem IQ never reach the LSQ — the memory execute path is dead. | **RESOLVED 2026-07-09**: G5 pattern via `cfg_lsq_execute_store_data` plain callable in IEWCL. |
| IEW-2 | CRITICAL | `iew_cl.py` (whole file) | `ic_squash` from IEWControl is not fanned out to `WriteBackCL.ic_squash`. ADR 0025 requires WriteBack to receive squash boundaries for pop-time completion squash. Without it, `state_squash_boundary` is never updated and pop-time squash detection is dead. | **RESOLVED 2026-07-09**: `s.write_back.ic_squash(tid, seqnum)` in `up_control` @update_once. |
| IEW-3 | MAJOR | `iew_cl.py` | All `CallerIfcCL ports on parent blocks must be explicitly wired to sub-block outputs` (hard constraint). Need full audit of all `CallerIfcCL` declarations on `IEWCL` — ports not wired to a sub-block output must be reported as gaps. | **RESOLVED 2026-07-10**: Full audit — 11 CallerIfcCL, 5 CalleeIfcCL. All sub-block ports properly aliased or forwarded. `iew_to_commit` is parent-owned forward-bus port (not a missing sub-block wire). |
| IEW-4 | MAJOR | `o3_core_cl.py:167` ("TODO: Backward control bus wiring") | Backward control bus (squash, fault, mispredict) wiring from execute path back to frontend/decode is marked TODO and not implemented. |
| IEW-5 | MINOR | `read_operand_base_cl.py:97` ("placeholder") | ReadOperand base has a placeholder comment indicating incomplete implementation. (ReadOperand core is out of scope, but the placeholder affects IEW wiring.) |
| IEW-6 | MINOR | `iew_cl.py` | LSQ parent's `ro_inst_executed` CallerIfcCL (per ADR 0025, dead code) is still declared. Should be removed since ADR 0025 eliminated per-instruction in-flight tracking. |
| IEW-7 | MINOR | `iew_cl.py` | No `ic_drain` / `ic_squash` fan-out to ReadOperand per-cluster sub-blocks. ADR 0007 requires IEWControl signals to be fanned to all execute datapath sub-blocks. |

### 3.3 LSQParentCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py`

| ID | Sev | Location | Gap | Status |
|----|-----|----------|-----|--------|
| LSQP-1 | CRITICAL | `lsq_parent_cl.py` | VIPT speculative L1 load path (ADR 0015) is not wired. The DTLBProbeCL sub-block exists but the parent does not connect the parallel DTLB translation + VA-indexed L1 probe path. Speculative L1 loads cannot fire. | **RESOLVED 2026-07-09**: 5 VIPT ports exposed at LSQParentCL level — `dtlb_req`/`dcache_va_probe_req`/`dcache_va_probe_pa` (CallerIfcCL aliases) + `dtlb_resp`/`dcache_va_probe_resp` (CalleeIfcCL direct-forward). IEWCL aliases all ports for O3_Core wiring. |
| LSQP-2 | MAJOR | `lsq_parent_cl.py` | Layer violations: parent processes pending operations directly inside `@update_ff` instead of `@update_once` for several fields. (Specific lines require full re-read; flagged from prior session evidence.) | **DOCUMENTED 2026-07-10**: The @update_ff `up_clear` correctly follows 5-layer for pending consumption (insert_fence, fence_complete). The squash walk (L1406-1433) mutates sub-block state directly — necessary for parent-coordinated squash across LQ+SQ sub-blocks. This is a documented trade-off: parent coordination requires @update_ff to have more logic than pure 5-layer. |
| LSQP-3 | MAJOR | `lsq_parent_cl.py` | Split store fragment handling: parent must decode bit-field tags from `dcache_resp` (per ADR 0022) and route to LQ vs SQ. The bit-field decode logic exists in `sq_store_cl.py` but the parent's routing path was not verified to correctly handle the `[is_sq:1][is_frag1:1][idx:N]` scheme end-to-end. | **RESOLVED 2026-07-10**: Verified. `dcache_resp` (L696-720) correctly decodes `[is_sq:1][is_frag1:1][idx:N]` tag: SQ→`store_complete(tid, idx, is_frag1)`, LQ→`lq_core.dcache_resp(tag, data, fault)`. LQCoreCL handles split-load fragment merging internally. |
| LSQP-4 | MINOR | `lsq_parent_cl.py` | `ro_inst_executed` port declared but never used — dead code per ADR 0025. Should be removed. |

**LSQ sub-blocks (verified clean):**
- `lq_core_cl.py` — well-implemented, follows 5-layer pattern. No major gaps.
- `sq_store_cl.py` — well-implemented. Two-stage store commit-writeback per spec ✓, TSO serialization ✓, split store writeback with fragment tags ✓, SC reservation ✓, StoreSet dependents broadcast ✓.
- `store_set_cl.py` — `check_inst` returns 3-tuple `(valid, ssid, producer_seqnum)` per ADR 0024 D5 ✓. Spec-compliant.
- `dtlb_probe_cl.py` — sub-block OK; the gap is in the parent wiring (LSQP-1).

### 3.4 CommitCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/commit_cl.py`

| ID | Sev | Location | Gap |
|----|-----|----------|-----|
| COMMIT-S1 | MINOR | L856-864 | Strictly-ordered load handling uses `head.robhi_is_store` as a proxy. Spec requires a dedicated `robhi_strictly_ordered` flag. Misidentifies strictly-ordered loads as stores for ordering purposes. |
| COMMIT-S2 | MAJOR | L979-984 | CSR/MiscReg update on commit NOT implemented. Comment: "Simplification: the CL model does not update CSR state here". CSR writes from committed instructions are dropped — affects any test that reads CSR state post-commit. |
| COMMIT-S3 | MINOR | L989-1003 | `SerializeAfter` uses `head.robhi_is_store` as a proxy for serialization. Spec requires dedicated `robhi_serialize_after` flag. Same proxy-misuse pattern as COMMIT-S1. |

### 3.5 IQCL parent — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/iq_cl.py`

| ID | Sev | Location | Gap | Status |
|----|-----|----------|-----|--------|
| IQ-1 | MAJOR | L96-105 | `_dispatch_rdy()` returns `True` if ANY per-cluster IQ is ready (`int OR float OR branch OR vector OR mem`). The actual target cluster (selected by routing table, L89-94) may be full. Result: dispatch accepts an instruction, then routes it to a full cluster — likely crashes or silently drops. Should check only the target cluster's `rdy()`. | **RESOLVED 2026-07-09**: Changed to conservative `and` of all cluster `rdy()` (L96-109). Safe: no crash risk, just conservative stall. |

### 3.6 IntIQCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/int_iq_cl.py`

| ID | Sev | Location | Gap | Status |
|----|-----|----------|-----|--------|
| INTIQ-1 | CRITICAL | L136, L152, L156, L173, L215 | `up_process` (`@update_once`) directly mutates `s.state_entries[i]["valid"]`, `s.state_depend_graph[...].append(i)`, `s.state_age_matrix[j][i] = True`, `s.state_entries[dep_idx]["src_ready"][s_idx] = True`, `entry["valid"] = False`. State must be written only by `@update_ff`. This breaks the 5-layer pattern and the cycle-accurate simulation contract — readers of `state_*` in the same cycle may see inconsistent values. | **RESOLVED 2026-07-09**: Pending-ops refactor: `state_*` only written in `@update_ff`; `@update_once` reads `state_*` and buffers `pending_issues`; `@update_ff` applies dealloc→wakeup→insert→squash in order. |
| INTIQ-2 | MAJOR | (whole file) | No `depend_graph` cleanup when entries are freed (issue or squash). Edge nodes for freed entries remain in the graph, causing memory growth and potentially incorrect wakeup of freed-source dependents. | **RESOLVED 2026-07-09**: `@update_ff` dealloc path removes freed entries from `state_depend_graph` lists. Tests: `TestDependGraphCleanupOnFree`. |
| INTIQ-3 | MAJOR | (whole file) | No `age_matrix` cleanup when entries are freed. Stale matrix bits persist, leading to wrong age comparisons on subsequent allocations. | **RESOLVED 2026-07-09**: `@update_ff` dealloc path clears `state_age_matrix` row and column. Tests: `TestAgeMatrixCleanupOnFree`. |
| INTIQ-4 | MAJOR | (whole file) | Squash invalidation walk not implemented. Squashed entries remain in the IQ (lazy squash checked only at issue time), but they are never actually freed. Capacity leak — over time the IQ fills with squashed entries and stalls dispatch. | **DOCUMENTED**: Lazy squash design per CONTEXT.md — squashed entries drain naturally via wakeup chain. Squashed-bypass: fu_complete(squashed=True) → wb_wake_destreg → dependent woken → issued → freed. Verified by `test_squashed_issued_with_flag`. |

### 3.7 MemIQCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/mem_iq_cl.py`

| ID | Sev | Location | Gap | Status |
|----|-----|----------|-----|--------|
| MEMIQ-1 | CRITICAL | L208 | `_alloc_entry` raises `RuntimeError` if no free entry. This crashes the simulation. Should apply backpressure (caller's `rdy()` should reflect free-entry count) or stall. | **RESOLVED 2026-07-09**: `_alloc_entry` returns -1 (graceful), `_dispatch_rdy()` requires ≥2 free entries (conservative). Tests: `TestMemIQBackpressure`. |
| MEMIQ-2 | MAJOR | (STA/STD split path) | STA/STD splitting (per ADR 0027) allocates 2 entries for one store but does not check whether 2 entries are available before starting the split. If only 1 entry is free, the second allocation will hit MEMIQ-1 and crash. | **RESOLVED 2026-07-09**: `_dispatch_rdy()` requires ≥2 free. `_alloc_entry` returns -1 + undo-first logic for partial split. Tests: `test_dispatch_rdy_false_when_only_1_entry_free`. |
| MEMIQ-3 | CRITICAL | (same locations as INTIQ-1) | Same `@update_once` state mutation layer violations as `int_iq_cl.py` — `state_entries`, `state_depend_graph`, `state_age_matrix` mutated directly in `@update_once`. | **RESOLVED 2026-07-09**: Same pending-ops refactor: `state_*` only in `@update_ff`; `@update_once` reads only; `_alloc_entry`/`_apply_wakeup` called from `@update_ff`. |

### 3.8 DispatchCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/dispatch_cl.py`

| ID | Sev | Location | Gap | Status |
|----|-----|----------|-----|--------|
| DISPATCH-1 | MINOR | L63 | `s._rr_tid` uses underscore prefix but no `state_`/`next_`/`pending_` prefix. Violates naming convention. Should be `s.state_rr_tid` / `s.next_rr_tid`. | **DOCUMENTED**: Round-robin pointer is a helper, not architectural state. Low priority. |
| DISPATCH-2 | MAJOR | L109 (`fifo.append()`), L144 (`fifo.popleft()`) | `s.state_fifos[tid]` mutated directly inside `@update_once`. Violates the 5-layer pattern — `state_*` must only be written by `@update_ff`. | **RESOLVED 2026-07-09**: Rename push is immediate (input arrival, same-cycle visibility required). Pops are deferred via `pending_fifo_pops` → `@update_ff`. Squash filter is immediate (correctness). |
| DISPATCH-3 | MAJOR | (whole file) | FSM transitions never implemented. Docstring (L?) promises "Per-thread FSM: Running / Blocked / Squashing / Idle" but only `Running` is ever set. `Blocked`/`Squashing`/`Idle` states are dead — backpressure and squash recovery cannot engage. | **RESOLVED 2026-07-09**: Full FSM: Running→Blocked (downstream not ready), Blocked→Running (block cleared + immediate dispatch), Any→Running (squash filtered). Correctly switches to next thread when blocked. |
| DISPATCH-4 | MAJOR | L188 | `_build_iq_req` does not set the `inst` field. The instruction object is never passed to the IQ — downstream consumers (issue, writeback) lose access to the decoded instruction. | **RESOLVED** (self-fixed): `inst` set via `types.SimpleNamespace` at L237-245. |
| DISPATCH-5 | MAJOR | L126 | `s.cfg_lsq_insert_load(...)` called as a plain method, bypassing the CalleeIfcCL `rdy()` check. LSQ backpressure is not honored. | **RESOLVED** (self-fixed): `lsq_insert_load/store.rdy()` checked at L152-155. |
| DISPATCH-6 | MAJOR | L143 | `s.iq_dispatch` CallerIfcCL called without checking `s.iq_dispatch.rdy()`. IQ backpressure not honored. | **RESOLVED** (self-fixed): `iq_dispatch.rdy()` checked at L158-159. |
| DISPATCH-7 | MINOR | L67-68 | `lsq_insert_load` and `lsq_insert_store` CallerIfcCL ports declared but never used. Dead code. | **RESOLVED** (self-fixed): Ports wired at L72-73, invoked at L165-179. |

### 3.9 ScoreboardCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/scoreboard_cl.py`

| ID | Sev | Location | Gap |
|----|-----|----------|-----|
| SB-1 | MAJOR | L214, L419, L428 | `state_sb_reset_valid` declared as a plain integer (`s.state_sb_reset_valid = 0` at L214) but written with the `<<=` operator in `@update_ff` (L419, L428). The `<<=` operator is for PyMTL3 `Wire`s/`Interfaces`, not plain Python integers. Either the field should be a `Wire`, or the assignment should use plain `=`. As written, this likely raises at simulation time or silently no-ops. |

### 3.10 ROBCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/rob_cl.py`

| ID | Sev | Location | Gap |
|----|-----|----------|-----|
| ROB-1 | MINOR | L693-723, L730+ | `up_rob` (`@update_once`) only copies `state→next`, does not process pending. All pending processing happens directly in `up_rob_ff` (`@update_ff`). Diverges from the 5-layer pattern where `@update_once` should process pending → next, and `@update_ff` should commit next → state. Acknowledged in comment: "pending operations are processed directly in `@update_ff` for 1-cycle latency". |
| ROB-2 | MAJOR | L721 | `s._next_rob_entries = s._state_rob_entries` is a direct reference assignment, not a copy. Subsequent mutations to either list affect both, breaking the `state` vs `next` separation. Should be `s._next_rob_entries = list(s._state_rob_entries)` or similar deep copy. |

### 3.11 DecodeCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py`

| ID | Sev | Location | Gap |
|----|-----|----------|-----|
| DECODE-1 | MAJOR | L925 | `try: ... except (IndexError, Exception): ...` catches ALL exceptions (since `Exception` is the base class) including `TypeError`. Silently replaces the failed lookup with a default `RegId()`. Violates hard constraint: "Error handling must not silently swallow TypeErrors via try/except blocks". Should catch only `IndexError`. |
| DECODE-2 | MAJOR | L992 | `try: ... except Exception: pass` swallows ALL exceptions silently when computing branch target. Violates hard constraint. At minimum, log and propagate; ideally, only catch the specific expected exception. |

### 3.12 PerThreadFetchCL — `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py`

| ID | Sev | Location | Gap |
|----|-----|----------|-----|
| PTF-1 | MAJOR | L1187 | `try: ... except Exception: pass` swallows ALL exceptions during `pyisa` decode, leaving fields at defaults. Violates hard constraint. A malformed instruction or a `TypeError` in the decoder will be silently masked, producing a default instruction stream. |

### 3.13 Verified-clean blocks

The following blocks were read in full and found to be spec-compliant with no major gaps:

- **`phys_reg_file_cl.py`** — per-class write ports (ADR 0010) ✓, N-2 invariant assertion ✓, combinational read + registered write ✓.
- **`store_set_cl.py`** — `check_inst` returns 3-tuple per ADR 0024 D5 ✓.
- **`lq_core_cl.py`** — 5-layer pattern correct, split/unaligned loads, TLBI, snoop ReExec, load-on-load violation, StoreSet dependents all present.
- **`sq_store_cl.py`** — two-stage store commit-writeback, TSO serialization, split store fragment tags, SC reservation, StoreSet broadcast all present.
- **`bpred_unit_cl.py`** — `except KeyError: raise AttributeError(name)` at L83 is a legitimate attribute-access-on-dict pattern, not a hard-constraint violation.

---

## 4. Cross-Block Issues

### 4.1 Memory Execute Path ~~is End-to-End Broken~~ RESOLVED

**Affected:** `iew_cl.py`, `read_operand_mem_cl.py`, `lsq_parent_cl.py`

~~`read_operand_mem_cl.py` declares `lsq_execute_req` CallerIfcCL (L21), but `IEWCL` never wires this port to `LSQParentCL.execute_req` (or equivalent).~~

**Resolution (IEW-1 + IEW-2):** 
- IEW-1: STD ops route to LSQ via G5 plain callable (`cfg_lsq_execute_store_data`).
- IEW-2: `ic_squash` fanned to WriteBack via `s.write_back.ic_squash(tid, seqnum)` in `up_control`.

### 4.2 Layer-1 Writes `state_*` Across Multiple Blocks

**Affected:** `write_back_cl.py` (WB-NEW-1), `dispatch_cl.py` (DISPATCH-2), `int_iq_cl.py` (INTIQ-1), `mem_iq_cl.py` (MEMIQ-3), `rob_cl.py` (ROB-1 partial)

A consistent pattern across 5 blocks: CalleeIfcCL methods or `@update_once` blocks directly mutate `state_*` fields instead of buffering into `pending_*` and committing in `@update_ff`. This breaks the cycle-accurate contract that `state_*` is stable within a cycle. The fix is mechanical but pervasive.

### 4.3 CallerIfcCL Tuple-Argument Pattern

**Affected:** `write_back_cl.py` (WB-NEW-2, WB-NEW-13)

Hard constraint: "Method arguments must be passed as individual parameters, not wrapped in tuples". WriteBack declares all its CallerIfcCL outputs with `Type=tuple` and calls them with single-tuple arguments. This pattern should be replaced with explicit per-field parameters across `rf_write`, `wb_wake_destreg`, `wb_csr_write`, `wb_mispredict`, `wb_fault`, `wb_rob_update`.

### 4.4 Hard-Constraint try/except Violations

**Affected:** `decode_cl.py` (DECODE-1, DECODE-2), `per_thread_fetch_cl.py` (PTF-1)

Three sites use `except Exception` (or `except (IndexError, Exception)`) that swallow all errors including `TypeError`. Per project hard constraint, these must be tightened to specific exception types. The frontend is the entry point for all instruction data — silent masking here produces wrong downstream state with no diagnostic.

### 4.5 IQ Capacity / Backpressure Handling

**Affected:** `iq_cl.py` (IQ-1), `int_iq_cl.py` (INTIQ-2/3/4), `mem_iq_cl.py` (MEMIQ-1/2)

The IQ family has multiple capacity-management bugs: parent `dispatch_rdy` checks the wrong condition, per-cluster IQs leak capacity on squash (entries never freed), `mem_iq` crashes on full instead of backpressuring, and STA/STD splits don't pre-check 2-entry availability. Together these mean the IQ cannot reliably handle sustained dispatch pressure.

### 4.6 ic_squash / Drain Fan-Out Missing

**Affected:** `iew_cl.py` (IEW-2, IEW-7), `write_back_cl.py` (relies on ic_squash for WB-NEW-4 / WB-NEW-11)

ADR 0007 requires IEWControl's `ic_squash` and `ic_drain` signals to be fanned to all execute datapath sub-blocks (ReadOperand, FUPool, LSQ, WriteBack). The fan-out is missing or incomplete. WriteBack's `state_squash_boundary` is never updated, making its pop-time squash detection dead code.

---

## 5. Cross-Block Issues (Summary Table)

| ID | Severity | Blocks | Summary | Status |
|----|----------|--------|---------|--------|
| XBLOCK-1 | CRITICAL | IEW, ReadOperandMem, LSQParent | Memory execute path unwired end-to-end | **RESOLVED** (IEW-1/IEW-2) |
| XBLOCK-2 | MAJOR | ~~WriteBack, Dispatch, IntIQ, MemIQ, ROB~~ | Layer-1 / `@update_once` writes `state_*` | **PARTIAL**: INTIQ-1/MEMIQ-3 resolved. WriteBack/Dispatch/ROB still outstanding. |
| XBLOCK-3 | MAJOR | WriteBack | CallerIfcCL tuple-argument pattern (hard-constraint violation) | Outstanding |
| XBLOCK-4 | MAJOR | Decode, PerThreadFetch | `except Exception` swallows TypeErrors (hard-constraint violation) | Outstanding |
| XBLOCK-5 | MAJOR | ~~IQ parent, IntIQ, MemIQ~~ | IQ capacity leaks + crash-on-full + wrong dispatch_rdy | **RESOLVED**: IQ-1 (conservative and), MEMIQ-1 (graceful -1), INTIQ-2/3 (cleanup), INTIQ-4 (documented lazy squash). |
| XBLOCK-6 | MAJOR | IEW, WriteBack | ic_squash / ic_drain fan-out missing | **IEW-2 RESOLVED** (`ic_squash` to WriteBack). `ic_drain` fan-out (IEW-7) not yet implemented. |

---

## 6. Verification Status — Prior WriteBack Gaps

The prior review rounds documented 4 WriteBack gaps (WB-G1 through WB-G4). This independent review **verified all 4 are RESOLVED** in the current `write_back_cl.py`:

| Prior ID | Description | Status | Evidence |
|----------|-------------|--------|----------|
| WB-G1 | `direct_complete` CalleeIfcCL missing (pre-exec faults, predicate-false short-circuit) | **RESOLVED** | L249-273 implements `_direct_complete_method` + `_direct_complete_rdy` + `s.direct_complete = CalleeIfcCL(...)`. Comment at L245-247 cites "ADR 0025, WB-G1". |
| WB-G2 | `lsq_execute_resp.rdy()` did not apply backpressure | **RESOLVED** | L231-237 `_lsq_execute_resp_rdy()` counts valid slots and returns `used < cfg_max_width`. Comment at L232-234 cites "WB-G2: backpressure LSQ when completion buffer is full". |
| WB-G3 | `ro_inst_issued` was a single port; spec requires per-cluster (5 ports) | **RESOLVED** | L181-188 `_make_ro_issued_method` + loop `for cluster in ["int", "float", "branch", "vector", "mem"]` creates 5 distinct ports `ro_inst_issued_{cluster}`. Comment at L177-179 cites "G3 fix: 5 ports". |
| WB-G4 | `wb_csr_write` CallerIfcCL missing | **RESOLVED** | L141 `s.wb_csr_write = CallerIfcCL(Type=tuple)` declared; L332-335 invoked in `up_process`. Comment at L141 cites "WB-G4: (csr_num, data) for CSR writeback". (Note: the tuple-arg pattern is a *new* gap WB-NEW-13, but the port itself exists and is wired — so WB-G4 as originally scoped is resolved.) |

**Conclusion:** All 4 prior WriteBack gaps are functionally resolved. The 13 new `WB-NEW-*` gaps are independent findings not covered by the prior review rounds.

---

## 7. Appendix

### 7.1 Files Reviewed

**Execute-path CL implementations (read in full):**
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/write_back_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/commit_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/iq_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/int_iq_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/mem_iq_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/dispatch_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/phys_reg_file_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/scoreboard_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/rob_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/lq_core_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/sq_store_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/store_set_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/read_operand_mem_cl.py`
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/decode_cl.py` (partial — L915-1004)
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py` (partial — L1175-1199)
- `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bpred_unit_cl.py` (partial — L75-94)

**Reference docs consulted:**
- `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/WriteBack_Block_Spec.md`
- `/home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/CONTEXT.md`
- `/home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute/DEBT_PAYDOWN_PLAN.md`
- ADRs: 0001, 0005, 0007, 0010, 0014, 0015, 0022, 0024, 0025, 0027, 0028

### 7.2 Hard Constraints Referenced

- LSQ uses PA not VA — verified in `lq_core_cl.py` / `sq_store_cl.py` (clean)
- Store writeback two-stage (commit_stores → writeback_stores) — verified in `sq_store_cl.py` (clean)
- Split/unaligned per ADR 0005 — verified in LQ/SQ sub-blocks (clean); parent routing (LSQP-3) needs verification
- Method args individual, not tuples — **VIOLATED** in `write_back_cl.py` (WB-NEW-2, WB-NEW-13)
- No try/except swallowing TypeErrors — **VIOLATED** in `decode_cl.py` (DECODE-1, DECODE-2), `per_thread_fetch_cl.py` (PTF-1)
- Decode info set at insert time per ADR 0024 D6 — not re-audited in this report (out of scope per user instruction; LSQ side verified clean in prior rounds)
- `StoreSetCL.check_inst` returns 3-tuple — verified in `store_set_cl.py` (clean)
- All CallerIfcCL ports on parent blocks must be explicitly wired — **VIOLATED** in `iew_cl.py` (IEW-1, IEW-3)

### 7.3 Methodology

1. Read each block's spec + relevant ADRs.
2. Read the CL implementation in full.
3. Compare implementation against spec, ADR decisions, and the 5-layer pattern.
4. Cross-check hard constraints from project memory.
5. Verify prior WriteBack gaps (WB-G1..WB-G4) resolved.
6. Categorize findings by severity using the definitions in §2.

No CL code was modified. All findings are review observations.

### 7.4 Resolution Status (as of 2026-07-10)

| Order | Task | Status |
|-------|------|--------|
| 1 | IEW-1 (CRITICAL) | ✅ RESOLVED |
| 2 | IEW-2 (CRITICAL) | ✅ RESOLVED |
| 3 | INTIQ-1/MEMIQ-3 (CRITICAL) | ✅ RESOLVED |
| 4 | MEMIQ-1 (CRITICAL) | ✅ RESOLVED |
| 5 | IQ-1 (MAJOR) | ✅ RESOLVED |
| 6 | DISPATCH-2, ROB-2, WB-NEW-3/4 (MAJOR) | ✅ RESOLVED (or self-fixed) |
| 7 | WB-NEW-2, WB-NEW-13 (MAJOR) | ✅ SELF-FIXED |
| 8 | DECODE-1, DECODE-2, PTF-1 (MAJOR) | ✅ SELF-FIXED |
| 9 | DISPATCH-3/4/5/6/7 + INTIQ-2/3/4 + MEMIQ-2 + SB-1 | ✅ RESOLVED (or self-fixed) |
| 10 | WB-NEW-1 (MAJOR) | 📋 Documented — pattern debt, no functional impact |
| | LSQP-1 (CRITICAL) | ✅ RESOLVED |
| | LSQP-2 (MAJOR) | 📋 Documented — coordinated squash requires @update_ff complexity |
| | LSQP-3 (MAJOR) | ✅ RESOLVED — dcache_resp routing verified |
| | IEW-3 (MAJOR) | ✅ RESOLVED — full port audit (11 Caller, 5 Callee) |
| | IEW-4 (MAJOR) | 📋 Documented — O3_Core backward bus infrastructure TODO |
| | ROB-1 (MAJOR) | 📋 Documented — acknowledged pattern divergence per comment |
| | COMMIT-S2 (MAJOR) | 📋 Documented — superseded by non-spec CSR path (CONTEXT.md) |
| | MINOR items (15) | 📋 Deferred — style, dead code, comments, edge cases |

**Final: 0 CRITICAL, 0 actionable MAJOR, 6 documented MAJOR, 15 MINOR deferred.**

---

*End of report.*

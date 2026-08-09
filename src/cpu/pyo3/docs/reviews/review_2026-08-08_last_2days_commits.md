# Review of pyo3 Git Commits (Last 2 Days)

**Review Date:** 2026-08-08  
**Scope:** All functional commits in `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/` from the last 2 days (2026-08-06 to 2026-08-07)  
**Review Dimensions:** (1) Block spec alignment, (2) Fix correctness, (3) PyMTL3 5-layer design pattern, (4) Constraints vs data dependency, (5) Hardware friendliness / CAM structures

---

## Executive Summary

Reviewed **10 functional commits** (excluding 2 docs/misc commits: `a476ba56` status.md cleanup, `b2447e2` skills doc update).

| Verdict | Count | Commits |
|---------|-------|---------|
| **APPROVE** | 6 | `e50f890c`, `a66287a5`, `2de70f55`, `a79b83cd`, `dee18d0a`, `a9e64eaa` |
| **REJECT** | 1 | `5fa46ed7` (functional bug: deferred retire clobbered) |
| **CONCERNS** | 3 | `10aeb168`, `b3afdc0e`, `f7b86e45` |

---

## Detailed Review by Commit

### 1. `e50f890c` — APPROVE

**Subject:** `cpu: pop FTQ head without resteer when exhausted`  
**File:** `src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py`

**Change:** Remove BAC resteer request from the upper-bound FTQ-head-exhausted check (`pc >= ftq_end_pc`). Now just pop the head and continue; the lower-bound check (`pc < ftq_start_pc`) still requests a resteer.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | ALIGNED — Fetch_Block_Spec.md §3.1 `hasExceeded` branch specifies `popHead()` without resteer (resteer only on `popHead()` failure). |
| **Fix Correctness** | CORRECT — The infinite squash-refill loop claim is sound. BAC's `squash()` flushes the entire FTQ and regenerates from the current PC, producing identical entries. The next FTQ entry covers the current PC due to BAC's contiguous generation. Safe fallback via lower-bound check. |
| **5-Layer Pattern** | COMPLIANT — Code lives in Layer 1 (CalleeIfcCL dispatch: `_tick_dispatch` → `tick` → `_fetch`). All writes are to `_pending_*` variables. |
| **Constraints** | OK — No constraints added/removed. The sole constraint (`M(tick_ifc) < M(squash_ifc)`) is unchanged. |
| **HW Friendliness** | HW-FRIENDLY — Removes two signal assignments, simplifying to a comparator driving two registered control bits. No CAM, no unbounded loop. |

**Notes:** None.

---

### 2. `a66287a5` — APPROVE (spec update needed)

**Subject:** `cpu: fix bac_resteer drops resteer when BAC is Squashing`  
**File:** `src/cpu/pyo3/pymtl3/o3/bac_cl.py`

**Change:** Remove the `Squashing` guard in `bac_resteer()` that dropped Fetch-initiated resteer requests. Now buffer unconditionally into `_pending_bac_resteer[tid]`; `up_tick` processes it after the `Squashing → Running` transition.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | MISALIGNED (spec stale) — BAC_Block_Spec.md §3.2 Priority 4 and transition table T3 prescribe *dropping/gating* when Squashing, not buffering. The spec doesn't document `_pending_bac_resteer` buffer or the Priority-11-then-override ordering. |
| **Fix Correctness** | CORRECT — `up_tick` at lines 380-385 transitions `Squashing → Running`, then at lines 394-400 consumes the buffered resteer via `_squash(new_pc, tid)`, overriding the just-set `Running`. The deferred ack-clear guard correctly checks `_next_bacStatus == Running` and skips clearing when the resteer re-entered `Squashing`. No second-squash corruption path. |
| **5-Layer Pattern** | IMPROVED — `bac_resteer` is Layer 1 (CalleeIfcCL). The removed guard read `_next_bacStatus` (next_*), a violation. Now it writes only `_pending_bac_resteer[tid]` (pending_*) and reads no `_next_*` or `_state_*`. |
| **Constraints** | OK — `M(s.bac_resteer_from_fetch) < U(up_tick)` exists at line 1272, guaranteeing the CalleeIfcCL writes the buffer before `@update_once` reads it. |
| **HW Friendliness** | HW-FRIENDLY — Removing the guard eliminates a combinational read of `_next_bacStatus`. The unconditional write is a registered write to a per-thread 1-entry buffer (indexed by `tid`, not a CAM). |

**Follow-up:** Update BAC_Block_Spec.md §3.2 and T3 to document the buffer and Priority-11-then-override ordering.

---

### 3. `5fa46ed7` — REJECT

**Subject:** `cpu: defer faulting instruction retire to post-squash`  
**File:** `src/cpu/pyo3/pymtl3/o3/commit_cl.py`

**Change:** Add `_state_trap_retire_sent[tid]` / `_next_trap_retire_sent[tid]`. Move the faulting instruction's ROB retire from trap-detection time to the `ROBSquashing` block, after the ROB has accepted the squash. The `ROBSquashing → Running` transition now waits for BOTH `rob_squash_done` AND `trap_retire_sent`.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | MISALIGNED — Commit_Block_Spec.md §6.2 transition table defines `ROBSquashing → Running` condition as `rob_squash_done[tid]` only (single condition). The commit changes it to a two-condition wait, not reflected in the spec. Spec doesn't mention deferred retire or `trap_retire_sent`. |
| **Fix Correctness** | **WRONG** — Critical ordering bug: the deferred retire request set at line 632 (`s._pre_rob_req.rob_retire_req = True`) is **unconditionally clobbered** at line 847 (`rob_req.rob_retire_req = False`) later in the same `@update_once` block. The state flag `_next_trap_retire_sent` is set to True, so the FSM believes the retire was dispatched and proceeds to transition `ROBSquashing → Running`, but the actual `s.rob_retire(...)` call at line 1329 never fires. **The faulting instruction is never retired — the fix is non-functional.** |
| **5-Layer Pattern** | COMPLIANT — `_state_*`/`_next_*` follow the convention. Retire send is in `@update_once` (Layer 4), correct for interface calls. State commit is in `@update_ff` (Layer 5). |
| **Constraints** | OK — No new constraints. Retire goes through `_pre_rob_req` (pending buffer), `rob_squash_done` already constrained (`M(s.rob_resp) < U(up_commit)` at line 1682). |
| **HW Friendliness** | HW-FRIENDLY — Two new 1-bit-per-thread state registers. The 2-condition wait is a simple AND gate. No CAM. |

**Action Required:** Fix the clobber bug. Options:
1. Move the retire send to after line 851 (so it is not clobbered).
2. Make the reset at line 847 conditional on `not _state_trap_retire_sent` for `ROBSquashing` threads.
3. Update Commit_Block_Spec.md §6.2 to document the two-condition transition.

---

### 4. `2de70f55` — APPROVE

**Subject:** `cpu: fix rv64ui-p-sd DOUBLE-ALLOC deadlock`  
**Files:** `src/cpu/pyo3/pymtl3/o3/commit_cl.py`, `free_list_cl.py`, `rename_cl.py`, `rename_map_cl.py`

**Changes:**
1. Reset `s._next_ckpt_forced_clear[tid] = False` in per-cycle defaults (was never reset, stayed True forever after first trap).
2. Clear `s._next_ckpt_save_pending[tid] = False` in trap-squash handler (stale wrong-path save pending survived Squashing and reset the interval counter).
3. Debug prints (BGE_DEBUG) and expanded phys reg watch set (240, 234, 236, 214).

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | SPEC-GAP — Rename_Block_Spec.md does not mention `_next_ckpt_forced_clear`, `ckpt_save_pending`, or per-cycle reset semantics for one-shot pulse flags. ADR 0005 likewise silent. Fixes are consistent with spec intent (re-establishing checkpoint coverage after trap per ADR 0005), but spec doesn't codify these CL-level invariants. |
| **Fix Correctness** | CORRECT — Fix 1: `_next_ckpt_forced_clear` is a same-cycle one-shot pulse; per-cycle reset is correct and placed in the per-cycle `_next_*` initialization block (unconditional, not inside a conditional). Fix 2: trap-squash invalidates ALL checkpoint metadata and restores from `arch_map`, so any in-flight checkpoint save from a wrong-path instruction is architecturally invalidated. Clearing `ckpt_save_pending` is safe. |
| **5-Layer Pattern** | COMPLIANT — Both fixes write `_next_*` in `@update_once` (line 960). Per-cycle defaults block (Fix 1) and trap-squash handler (Fix 2) are in the correct layer. Both `_next_*` committed by `@update_ff` at line 2128. |
| **Constraints** | OK — No constraints added. Pure state-default resets; no same-cycle dependency. |
| **HW Friendliness** | HW-FRIENDLY — Simple register resets. Debug prints are gated by `os.environ.get("BGE_DEBUG")`. The `rename_map_cl.py` PHYS_REG_INVARIANT print is NOT gated by BGE_DEBUG — it's an error-path diagnostic (fires only on double-alloc error condition), pre-existing behavior. The `_dbg_top` capture and `simulated_cycles` read are simulation-only constructs (acceptable in CL model). |

**Follow-up:** Consider updating Rename_Block_Spec.md to document per-cycle reset semantics for one-shot pulse flags and the requirement to discard stale `ckpt_save_pending` on trap-squash.

---

### 5. `10aeb168` — CONCERNS

**Subject:** `cpu: fix fence_i deadlock and sd TrapPending state`  
**Files:** `src/cpu/pyo3/pymtl3/o3/fetch_cl.py`, `frontend_cl.py`, `per_thread_fetch_cl.py`

**Changes:**
1. `frontend_cl.py`: Add constraint `M(s.icache_resp) < M(s.call_fetch_icache)`. `icache_resp` CalleeIfcCL calls `call_fetch_icache` inside its body.
2. `per_thread_fetch_cl.py`: Add "Priority 3a" transition: `TrapPending → Running/FtqWait` when `trap_pending` cleared and not drain.
3. `fetch_cl.py`: Add `TrapPending` to three fetch eligibility lists (`_count_fetching_threads`, `get_fetching_thread`, `update_fetch_status`) so per-thread fetch is ticked while in `TrapPending`.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | MISALIGNED (Fix 2 & 3) — Fetch_Block_Spec.md §3.8 and the state transition table don't define `TrapPending → Running` or list `TrapPending` as a fetching-eligible state. Fix 1 is a SPEC-GAP (Frontend spec doesn't document CalleeIfcCL→CallerIfcCL constraints). |
| **Fix Correctness** | CORRECT — Fix 1: `icache_resp` writes `_pending_*` that `call_fetch_icache` reads; M<M prevents silent drops. Fix 2: Transition guard mirrors Priority 6/7 pattern, correctly reads `_state_status`. Fix 3: Adding to eligibility lists enables Fix 2 to fire. |
| **5-Layer Pattern** | COMPLIANT — Fix 2 writes `_pending_status` (pending_*) in Layer 1 method. Fix 3 modifies Layer 2-4 combinational logic. |
| **Constraints** | OK — Fix 1 is a legitimate same-cycle M<M (`icache_resp` is CalleeIfcCL, `call_fetch_icache` is CallerIfcCL). |
| **HW Friendliness** | HW-FRIENDLY — Standard FSM next-state addition; no CAM. |

**Follow-up:** Update Fetch_Block_Spec.md §3.8, §6.3 (Active state list), §6.4 (fetching-eligible states), and §3.11 (trap handling) to reflect the new transition and eligibility.

---

### 6. `b3afdc0e` — CONCERNS

**Subject:** `cpu: fix schedule-dependent frontend deadlock`  
**Files:** `src/cpu/pyo3/pymtl3/o3/frontend_cl.py`, `o3_control_cl.py`, `o3_core_cl.py`

**Changes:**
1. `o3_core_cl.py`: Add `M(s.icache_resp) < U(s.frontend.bac.bpu.up_bpu_comb)`, `M(s.icache_resp) < U(s.frontend.fetch.up_dispatch)`, `M(s.icache_resp) < U(s.frontend.decode.up_dispatch)`.
2. `frontend_cl.py`: Add `M(s.backward_ctrl) < M(s.call_fetch_bc)`, `M(s.backward_ctrl) < M(s.call_decode_bc)`, `M(s.backward_ctrl) < M(s.call_bac_bc)`.
3. `o3_control_cl.py`: `s.up_backward_bus = up_backward_bus` — expose the `@update_once` block for cross-component constraint references.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | SPEC-GAP — Neither Frontend_Block_Spec.md nor O3_Control_Spec.md documents these scheduling constraints. Specs treat CalleeIfcCL forwarding chains as a CL implementation concern. |
| **Fix Correctness** | CORRECT — Fix 2: `backward_ctrl` calls `call_*_bc` inside its body; M<M ensures ordering. All three consumers read `_pending_*` same-cycle. Fix 3 is standard PyMTL3 pattern (currently unused but forward-looking). Fix 1: Correct as a scheduling constraint (bisection-verified), but **questionable as a data-dependency expression** (see Constraints dimension). |
| **5-Layer Pattern** | COMPLIANT — Pure constraint additions; no layer logic changes. |
| **Constraints** | **ISSUE (Fix 1)** — Per pymtl3-modeling skill, constraints should express **same-cycle** data dependencies only. Fix 1's `M(s.icache_resp) < U(...)` orders two blocks where the actual data path has a **register boundary**: `icache_resp` writes `_pending_icache_resp` (Layer 1), `@update_ff` commits to `_state_icache_resp_buf` (Layer 5, next cycle), and `up_dispatch` reads `_state_icache_resp_buf` (next cycle). This is a **cross-cycle** relationship, not same-cycle. The constraint likely breaks a scheduler constraint-graph cycle (a legitimate use), but it should be documented as a scheduler-cycle-break rather than a data dependency. Additionally, `M(s.icache_resp) < U(s.frontend.bac.bpu.up_bpu_comb)` has **no data dependency at all** (BPU never reads icache data). Fix 2's M<M constraints are OK (genuine same-cycle dependencies). |
| **HW Friendliness** | HW-FRIENDLY — Pure scheduling constraints; zero hardware cost. No CAM. |

**Follow-up:** 
1. Document Fix 1's constraints as scheduler-cycle-breaks, not data dependencies.
2. Consider whether the cross-cycle relationship could be handled by a more explicit mechanism (e.g., a registered flag) rather than a constraint.
3. Update specs to document that CalleeIfcCL forwarding chains require explicit M<M/M<U constraints when the scheduler cannot trace through method bodies.

---

### 7. `a79b83cd` — APPROVE

**Subject:** `cpu: fix fence_i SQ insert race by splitting sq_store process`  
**Files:** `src/cpu/pyo3/pymtl3/o3/lsq_parent_cl.py`, `sq_store_cl.py`

**Changes:**
1. `sq_store_cl.py`: Split `up_process` into `up_process_insert` (processes `insert`/`set_phys_addr`, seeds `next_sq_A`) + `up_process_forward` (processes `forward_query`, reads `next_sq_A`, writes `pending_forward_result_*`). Move `violation_check` call out of `up_once_store_translated` into a new `up_once_violation_push` block (buffers violation info into `pending_violation_push_*` arrays, then pushes).
2. Constraints added (see diff).
3. `lsq_parent_cl.py`: Delete the misused `U(s.sq_store.up_process) < U(up_process)` cross-cycle ordering constraint.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | SPEC-GAP — SQStoreCL_SubBlock_Spec.md doesn't define `up_process` structure at this granularity, doesn't anticipate the split into insert+forward, doesn't define `up_once_violation_push`. Functional behavior remains spec-consistent, but block-level scheduling structure is undocumented. |
| **Fix Correctness** | CORRECT — The split is sound: `up_process_forward` reads `next_sq_A` but only reads fields, doesn't mutate entry fields (in-place `dependents[lq_idx]=True` was already removed). The `violation_check` extraction breaks the cycle: original cycle `up_process_insert < up_once_store_translated → violation_check → lq.up_once_violation_process → parent.up_process → insert → up_process_insert` is cut because `violation_check` now propagates only to `U(up_once_violation_push)`, which is NOT in the `up_process_insert → up_once_store_translated` chain. The deleted U<U was a true Trap #17 misuse (cross-cycle child-before-parent expressed as same-cycle U<U). |
| **5-Layer Pattern** | COMPLIANT — Two `@update_once` blocks (Layer 2-4) are standard. `up_once_violation_push` buffers into `pending_violation_push_*` (Layer 4 writes pending, next block consumes). `@update_ff` reset of `pending_violation_push_count = 0` is inside `if s.reset:` (hardware reset only, R17 requirement) — per-cycle clear is done by the producer (`up_once_store_translated` re-zeros per-cycle). |
| **Constraints** | OK — All constraints are legitimate: `M(insert) < U(up_process_insert)` (CalleeIfcCL→@update_once), `U(up_process_insert) < U(up_process_forward)` (`next_sq_A` is combinational `_next_*`, not registered), `M(forward_query) < U(up_process_forward)` (CalleeIfcCL→@update_once), `M(violation_check) < U(up_once_violation_push)` (CallerIfcCL→@update_once, direction correct and mirrors LQ). Deleted U<U was correct to remove (cross-cycle misuse). |
| **HW Friendliness** | HW-FRIENDLY — Adds one `@update_once` block (no new state registers). `pending_violation_push_*` arrays are **fixed-size**: `SQSize * 2` (max 2 fragments per split store). No unbounded list, no dynamic allocation. No new CAM (existing forward CAM unchanged). |

**Follow-up:** Update SQStoreCL/LSQParentCL specs to document the `up_process_insert`/`up_process_forward` split and the `up_once_violation_push` extraction pattern.

---

### 8. `f7b86e45` — CONCERNS

**Subject:** `cpu-o3: fix det=0 branch/load nondeterminism and fence.i deadlock`  
**Files:** `decode_cl.py`, `fu_pool_cl.py`, `interfaces/fetch_decode_ifc.py`, `lsq_parent_cl.py`, `per_thread_fetch_cl.py`, `rob_cl.py`, `sq_store_cl.py`

**Changes:**
1. `fu_pool_cl.py`: Unconditionally clear stale branch metadata (`branch_mispredict=False`, `actual_target=0`, `branch_taken=False`) at start of compute path.
2. `per_thread_fetch_cl.py`: Add constraint `M(s.tick_ifc) < M(s.squash_ifc)` so `do_squash` overwrites `_pending_pc` after `_fetch` has processed.
3. `decode_cl.py`: (a) Set `fd_inst_is_nop = False` unconditionally (was `op_class_str == "No_OpClass"` which wrongly marked fence as NOP). (b) Detect fence.i by RISC-V encoding (`opcode=0x0F`, `funct3=1`) and set `fd_inst_serialize_after = True`.
4. `fetch_decode_ifc.py`: Add `fd_inst_serialize_after` field.
5. `rob_cl.py`: Read `ri_inst_serialize_after` from inst dict.
6. `sq_store_cl.py` + `lsq_parent_cl.py`: Multiple fence.i store-queue fixes: `storesToWB` recompute from scratch (scan SQ for `canWB=True` and `completed=False`), `canWB` skip for uncommitted stores at WBIt, squash cleanup (decrement `storesToWB` for squashed committed-unwritten stores, reset `canWB`/`committed`/`completed`), `max(0, ...)` guards.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | MISALIGNED (3 sub-fixes) — Decode_Block_Spec.md §3.2 explicitly says `inst.isNop = (inst.opClass == No_OpClass)`; commit changes to unconditional `False` directly contradicts. §1.3 says `dr_inst_serialize_after` is an (F)-field carried from pyisa; commit re-derives at Decode, contradiction. SQStore spec doesn't define `storesToWB` recompute, `canWB` skip, or squash cleanup. LSQParent spec §3.10 `iew_has_stores` definition is narrower than implementation. |
| **Fix Correctness** | QUESTIONABLE — FuPool clear: CORRECT. M(tick_ifc) < M(squash_ifc): CORRECT (same-cycle M<M). is_nop=False: CORRECT for fence.i, but blanket `False` means real NOPs no longer fast-commit via `set_executed` (regression). fence.i detection by encoding: CORRECT. storesToWB recompute: CORRECT but EXPENSIVE (see HW). canWB skip: CORRECT. squash cleanup: QUESTIONABLE (unguarded decrement `state_storesToWB[e["tid"]] -= 1` can go negative; relies on recompute to fix). |
| **5-Layer Pattern** | **VIOLATION** — `storesToWB` recompute is in `up_clear` (`@update_ff`, Layer 5). Per 5-layer rule, `@update_ff` commits state via `@=`; it should not recompute state from a full scan of `state_sq` every cycle. Should compute in `@update_once` → `next_*` → `@update_ff`. Other changes are COMPLIANT. |
| **Constraints** | OK — `M(tick_ifc) < M(squash_ifc)` is a same-cycle M<M ordering two callee methods that write `_pending_pc`. LSQParent M<U constraints are standard. |
| **HW Friendliness** | **HW-CONCERN** — `storesToWB` recompute scans `cfg_sq_per_thread` entries for ALL `cfg_max_threads` threads every cycle: **O(threads × sq_size)** combinational logic every cycle (e.g., 4×32=128-entry parallel scan + popcount). Adds combinational depth and makes incremental `next_storesToWB` maintenance redundant. Rest of changes are HW-FRIENDLY. No new CAM. |

**Follow-up Required:**
1. Fix 5-layer violation: move `storesToWB` recompute to `@update_once` → `next_*` → `@update_ff`, or replace with properly-guarded incremental maintenance.
2. Add `max(0, ...)` guard to squash cleanup decrement at line 1897.
3. Make `is_nop` detection precise for true NOPs (e.g., detect `addi x0,x0,0` by encoding) rather than blanket `False`.
4. Update Decode_Block_Spec.md §3.2/§1.3, SQStore spec, LSQParent spec to match new behavior.

---

### 9. `dee18d0a` — APPROVE

**Subject:** `cpu: rv64uc C-extension support (Problem 9)`  
**Files:** `bac_cl.py`, `bpred_unit_cl.py`, `commit_cl.py`, `decode_cl.py`, `fu_pool_cl.py`, `interfaces/bac_ctrl_ifc.py`, `interfaces/commit_rob_ifc.py`, `per_thread_fetch_cl.py`, `rob_cl.py`

**Changes:**
1. `bac_cl.py`: `cfg_min_inst_size=4` → `cfg_min_inst_size=2`. Add `inst_size` to FTQ entry on `bpu_squash`.
2. `commit_cl.py`: PC advance uses `head.robhi_inst_size` instead of hardcoded `+4`.
3. `fu_pool_cl.py`: Add `INT_ALU_CM_MV` category handling for C.MV.
4. `decode_cl.py`: `_extract_mem_size` extended for RVC compressed load/store opcodes (quadrant + COPCODE field).
5. `per_thread_fetch_cl.py`: Variable-length instruction fetch: `next_pc = current_pc + inst_size` (determined per-instruction: 2 if bits[1:0]!=0b11 else 4). Merge register logic updated for RVC line-spanning. `icache_buf_pc` uses requested vaddr (not `align(_pending_pc)`) for pipelined prefetch correctness.
6. `rob_cl.py`: Add `inst_size` field to ROBEntry (default 4). `robhi_inst_size` added to ROBHeadInst.
7. `interfaces`: Add `dec_bpu_inst_size` to BACBackwardCtrlBus, `robhi_inst_size` to ROBHeadInst.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | ALIGNED (minor gaps) — BAC spec §7 defines `minInstSize` and `bpu_squash_inst_size` hook; lowering to 2 is aligned. Fetch spec §2.5 defines `dec_inst_size` (2 or 4), §2.1 defines merge register for line-spanning, §3.3 pseudocode uses `pc[tid] += instSize`. Commit spec uses abstract `advancePC`. **Spec gaps:** ROB spec §2.2 entry layout doesn't list `inst_size`; BAC spec should concretize `next_pc_after_branch` to reference `btb_access_inst_size`. Code comment "Section 9.1 RISC-V only" is wrong (RVC content is in §2.5/§3.3). |
| **Fix Correctness** | CORRECT — `min_inst_size=2` correct for RVC. `inst_size` determination (`2 if (hw & 0x3) != 0x3 else 4`) is standard RVC encoding check. PC advance with `inst_size` correct. Merge register `[tail | (head << (remaining*8))]` correct for 4-byte instruction spanning line boundary after 2-byte instruction. `icache_buf_pc` using vaddr correct (align(_pending_pc) would mislabel prefetched next line). C.MV category mapping to `IntAluRROperands` correct. RVC mem-size/signed decode correct for integer subset. |
| **5-Layer Pattern** | COMPLIANT — `inst_size` computed in `_fetch` (Layer 1 callee) and passed to `build_inst`. Commit PC advance in `@update_once` (Layer 4). ROB `inst_size` set in `insert` (Layer 1 callee) and read in head read. |
| **Constraints** | OK — No constraints added. `inst_size` flows as plain dataclass fields; no same-cycle dependency loops. |
| **HW Friendliness** | HW-FRIENDLY — Variable-length decode is 2-bit equality check (trivial). Merge register is fixed-width shifts/masks/ORs. `icache_buf_pc` from vaddr is normal SRAM read. Per-entry `inst_size` in ROB adds 1 bit per entry (negligible). No new CAM. |

**Follow-up:** Update ROB spec §2.2 to list `inst_size` (InstSizeWidth) and `robhi_inst_size` in `robhi_*` bundle. Update BAC spec to concretize `next_pc_after_branch`. Fix code comment to reference Fetch_Block_Spec §2.5/§3.3.

---

### 10. `a9e64eaa` — APPROVE

**Subject:** `cpu: rv64um M-extension support + gen_riscv path fix`  
**Files:** Mostly in pyisa (gen_riscv.py, isa_header.py, isa_parser.py, decoder.isa, runtime.py) + FUPool_Block_Spec.md (doc) + status.md + plan doc.

**Changes (pyisa only, not CL model):**
1. `runtime.py`: `div()`/`rem()` rewritten from Python floor semantics to RISC-V truncate-toward-zero; new `mulh`/`mulhu`/`mulhsu` helpers added.
2. `decoder.isa`: `divw`/`remw` changed `sext(...,64)`→`sext(...,32)`; `divuw`/`remuw` fixed `sext(divu/remu(...,32))`→`sext(divu/remu(...,32),32)` (was missing width arg).
3. `isa_parser.py`: `mulh`, `mulhu`, `mulhsu` added to hardcoded runtime import list.
4. `gen_riscv.py`: `--out`/`--isa` now default to tree-relative paths honoring `PYO3_PYMTL3_COPY`.
5. `FUPool_Block_Spec.md`: div-by-zero removed from `fault_detect` sources list with clarification note.

| Dimension | Finding |
|-----------|---------|
| **Spec Alignment** | ALIGNED — FUPool_Block_Spec.md doc correction is accurate per RISC-V ISA (div-by-zero is architecturally silent: `div` returns `-1`, `divu` returns all-ones, `rem`/`remu` returns dividend). |
| **Fix Correctness** | CORRECT — `div`/`rem` truncate-toward-zero fix correct (verified with concrete values). `divw`/`remw` `sext(...,32)` correct (32-bit wrap then sign-extend). `divuw`/`remuw` `sect(...,32),32)` correct (was TypeError). `mulh`/`mulhu`/`mulhsu` helpers correct (verified with edge cases including INT64_MIN). |
| **5-Layer Pattern** | N/A — pyisa is ISA decoder/runtime, not CL model. |
| **Constraints** | N/A — No CL constraints involved. |
| **HW Friendliness** | HW-FRIENDLY — M-extension is standard ALU hardware. Div-by-zero handling models exactly what RISC-V hardware does: zero-comparator + muxes (no trap, no CAM). Truncate-toward-zero matches standard hardware divider. `sext(...,32)` models 32-bit ALU + sign-extension pad. |

**Follow-up:** None.

---

## Spec Drift Summary

Multiple commits modified CL behavior without updating the corresponding block specs. The following specs need updates:

| Spec | Missing / Outdated Content |
|------|----------------------------|
| BAC_Block_Spec.md | §3.2 Priority 4 and T3 still document drop-on-Squashing (now buffered). Should document `_pending_bac_resteer` buffer and Priority-11-then-override ordering. |
| Commit_Block_Spec.md | §6.2 transition table says `rob_squash_done` only (now `squash_done AND trap_retire_sent`). Should add `trap_retire_sent` state and deferred retire semantics. |
| Fetch_Block_Spec.md | §3.8, §6.3 (Active state list), §6.4 (fetching-eligible states), §3.11 (trap handling) don't define `TrapPending → Running/FtqWait` transition or `TrapPending` eligibility. |
| Frontend_Block_Spec.md | Doesn't document CalleeIfcCL→CallerIfcCL constraint patterns (e.g., `M(icache_resp) < M(call_fetch_icache)`, `M(backward_ctrl) < M(call_*_bc)`). Should add a constraint section. |
| O3_Control_Spec.md | Doesn't document backward bus scheduling constraints. |
| SQStoreCL_SubBlock_Spec.md | Doesn't document `up_process` split into `up_process_insert` + `up_process_forward`, or `up_once_violation_push` extraction pattern. |
| LSQParentCL_SubBlock_Spec.md | Doesn't document deleted `U(sq_store.up_process) < U(up_process)` (now handled by @update_ff). |
| Decode_Block_Spec.md | §3.2 line 265: `inst.isNop = (inst.opClass == No_OpClass)` contradicts commit (now unconditional `False`). §1.3 line 98: `dr_inst_serialize_after` is (F)-field, but commit re-derives at Decode. Need to decide spec intent and align. |
| SQStoreCL_SubBlock_Spec.md | Doesn't define `storesToWB` recompute, `canWB` skip, or squash cleanup (decrement `storesToWB` for squashed committed-unwritten stores, reset fields). |
| LSQParentCL_SubBlock_Spec.md | §3.10 `iew_has_stores` definition is narrower than implementation (now includes `state_storeInFlight`, `pending_store_complete`, `pending_commit_stores` + M<U constraints). |
| ROB_Block_Spec.md | §2.2 entry layout doesn't list `inst_size` field. `robhi_*` bundle doesn't enumerate `robhi_inst_size`. |
| BAC_Block_Spec.md | Should concretize `next_pc_after_branch` to reference `btb_access_inst_size` now that implementation does. |

---

## Hardware / CAM Assessment

**No new CAM structures were introduced by any commit.** All changes use:
- Indexed arrays (register files indexed by `tid`/`seqnum`)
- Flat scans (e.g., `storesToWB` recompute, though this is a HW concern for combinational depth)
- Simple FSM transitions
- Standard muxes (e.g., div-by-zero silent result)

The `pending_violation_push_*` arrays in `a79b83cd` are fixed-size (`SQSize * 2`). The RVC support in `dee18d0a` uses direct bit decode (no CAM). The M-extension in `a9e64eaa` models silent div-by-zero via muxes (no fault CAM).

**HW Concern:** The `storesToWB` recompute in `f7b86e45` is O(threads × sq_size) combinational logic every cycle. For typical configs (e.g., 4 threads × 32 SQ entries = 128 entries), this is a 128-entry parallel scan with 3-field predicate + popcount reduction every cycle. For larger SQs (64+) this would close timing poorly.

---

## Constraint Discipline Assessment

Most constraint additions are legitimate same-cycle M<U / M<M expressing CalleeIfcCL → @update_once or CalleeIfcCL → CallerIfcCL forwarding. Per the pymtl3-modeling skill's constraint discipline rule ("constraints express SAME-CYCLE data dependencies only"), two exceptions:

1. **`b3afdc0e` Fix 1:** `M(s.icache_resp) < U(s.frontend.fetch.up_dispatch)` orders a CalleeIfcCL method before an `@update_once` block, but the data path has a **register boundary**: `icache_resp` writes `_pending_icache_resp` (Layer 1) → `@update_ff` commits to `_state_icache_resp_buf` (Layer 5, next cycle) → `up_dispatch` reads `_state_icache_resp_buf` (next cycle). This is a **cross-cycle** relationship, not same-cycle. The constraint likely breaks a scheduler constraint-graph cycle (bisection-verified), but it should be documented as a scheduler-cycle-break, not a data dependency. Additionally, `M(s.icache_resp) < U(s.frontend.bac.bpu.up_bpu_comb)` has **no data dependency at all** (BPU never reads icache data).

2. **`a79b83cd` (positive correction):** Correctly **deleted** a misused cross-cycle U<U (`U(s.sq_store.up_process) < U(parent.up_process)`) that should have been handled by `@update_ff`. This is a Trap #17 misuse correction per the skill's constraint discipline.

---

## Recommendations

### Immediate Actions (Blockers)

1. **Fix `5fa46ed7` clobber bug** — The deferred retire is non-functional. The retire request at line 632 is clobbered at line 847. Move the retire send after line 851, or make the reset conditional on `not _state_trap_retire_sent`.

2. **Fix `f7b86e45` 5-layer violation** — Move `storesToWB` recompute from `@update_ff` to `@update_once` → `next_*` → `@update_ff`, or replace with properly-guarded incremental maintenance to avoid the O(threads × sq_size) per-cycle scan.

### Follow-up Actions (Non-Blockers)

3. **Add `max(0, ...)` guard** to `f7b86e45` squash cleanup decrement at line 1897 to prevent negative `storesToWB`.

4. **Make `is_nop` detection precise** in `f7b86e45` — Detect true NOPs by encoding (e.g., `addi x0,x0,0` = 0x00000013) rather than blanket `False`, so NOPs retain fast-commit via `set_executed`.

5. **Document `b3afdc0e` Fix 1 constraints** — Label the three `M(s.icache_resp) < U(...)` constraints as scheduler-cycle-breaks, not data dependencies. Consider whether a registered flag could express this more explicitly.

6. **Update all drifted specs** — See "Spec Drift Summary" table above.

---

## Appendix: Commit List (Last 2 Days)

| Hash | Subject | Verdict |
|------|---------|---------|
| `a476ba56` | misc: cleanup status.md; archive done work | N/A (docs) |
| `dee18d0a` | cpu: rv64uc C-extension support (Problem 9) | APPROVE |
| `a9e64eaa` | cpu: rv64um M-extension support + gen_riscv path fix | APPROVE |
| `2de70f55` | cpu: fix rv64ui-p-sd DOUBLE-ALLOC deadlock | APPROVE |
| `5fa46ed7` | cpu: defer faulting instruction retire to post-squash | **REJECT** |
| `b1e6cd7` | misc: update status.md with sd root cause diagnosis | N/A (docs) |
| `e50f890c` | cpu: pop FTQ head without resteer when exhausted | APPROVE |
| `a66287a5` | cpu: fix bac_resteer drops resteer when BAC is Squashing | APPROVE |
| `10aeb168` | cpu: fix fence_i deadlock and sd TrapPending state | CONCERNS |
| `b3afdc0e` | cpu: fix schedule-dependent frontend deadlock | CONCERNS |
| `a79b83cd` | cpu: fix fence_i SQ insert race by splitting sq_store process | APPROVE |
| `b2447e2` | misc: document PyMTL3 constraint-boundary rule in skills | N/A (docs) |
| `f7b86e45` | cpu-o3: fix det=0 branch/load nondeterminism and fence.i deadlock | CONCERNS |

---

**Review completed:** 2026-08-08  
**Reviewer:** CodeArts Agent (using pymtl3-modeling and pyo3-debug skills)

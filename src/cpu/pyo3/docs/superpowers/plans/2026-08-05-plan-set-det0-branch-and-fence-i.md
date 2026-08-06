# Plan-Set: det=0 Branch Target +8 Error + fence_i TIMEOUT

**Date:** 2026-08-05
**Status:** Phase 1 analysis complete. Two mechanisms identified. Awaiting user grill gate.

---

## Cross-Fix Conflict Section

Problem 4 (det=0 branch +8) and Problem 5 (fence_i TIMEOUT) touch different
blocks and have no file-level conflicts. They can be implemented in parallel.

- Problem 4: `fu_pool_cl.py` (clear stale bundle metadata), possibly `per_thread_fetch_cl.py` (add constraint)
- Problem 5: `decode_cl.py` (propagate serialize_after, fix is_nop), `dispatch_cl.py` (propagate serialize_after), `commit_cl.py` (existing code works once input is set)

---

## Problem 4: det=0 Branch Target +8 Error (lb/lbu/lhu/ld)

### Root Cause (TWO complementary bugs)

**Bug A (Analyzer finding - stale bundle metadata):** `fu_pool_cl.py`'s `fu_operand` method has code paths that do NOT clear `bundle.branch_mispredict`, `bundle.actual_target`, or `bundle.branch_taken` when filling a reused bundle. When bundles are recycled via the @update_ff swap pattern, stale branch metadata from a previous branch instruction persists. WriteBack's `up_process` (line 687) checks `if bundle.branch_mispredict:` without verifying the instruction is actually a branch, so a stale `True` triggers a redirect to a stale `actual_target`.

Three uncleared paths:
1. Line 731-734 (no extractor): only sets `result_data[d].valid = True`
2. Line 735-748 (no compute method - SimpleNamespace fallback): sets valid/seqnum/tid but NOT branch fields
3. Line 528-560 (squashed bypass): SAFE because `squashed=True` makes WriteBack skip

The non-branch path at line 717-730 clears `branch_mispredict = False` (line 730) but does NOT clear `actual_target` or `branch_taken`. This is SAFE only because `branch_mispredict = False` prevents WriteBack from reading `actual_target`.

**Bug B (Main agent finding - missing scheduling constraint):** No constraint between `tick_ifc` and `squash_ifc` in `per_thread_fetch_cl.py`. Both CalleeIfcCL methods write `_pending_pc`. Under det=0, the scheduler may order `squash_ifc` before `tick_ifc`, allowing `_fetch` to advance `_pending_pc` past the redirect target.

### Evidence

**Bug A evidence:**
- FUPool spec line 329: "Valid only for Branch-cluster ops; zero for other clusters"
- FUPool spec line 469: defaults are `branch_taken: 0, branch_mispredict: 0, actual_target: 0`
- Code violates spec: `else` paths at lines 731, 735 don't reset branch fields
- WriteBack line 687: `if bundle.branch_mispredict:` - no branch category guard
- Bundle reuse via swap at lines 1707-1715

**Bug B evidence:**
- BGE_DEBUG confirms FUPool computes correct `actual_target=0x800002b0` (seq=531)
- WriteBack sees correct `actual_target=0x800002b0` (WB_MISPREDICT sn=531)
- Commit sees correct `next_pc=0x800002b0` (CMT_IEW_SQUASH seq=531)
- `do_squash` receives correct `new_pc=0x800002b0` (cyc=324)
- But committed instructions start at 0x800002b8 (+8)
- No constraint between `tick_ifc` and `squash_ifc` in per_thread_fetch_cl.py
- `_fetch` advances PC by variable amounts (0x08-0x20 per call)
- +8 is consistent across TWO different branches (0x800002d0->0x800002b8, 0x800003f8->0x80000420)

**Note:** Bug A may not directly cause the +8 (the stale target would need to be exactly +8 from two different correct targets). Bug B more directly explains the consistent +8 pattern. Both are real bugs that should be fixed.

### Proposed Mechanism

**Fix A (primary - clear stale bundle metadata):**

In `fu_operand`, unconditionally clear `branch_mispredict = False`, `actual_target = 0`, `branch_taken = False` at the TOP of the bundle-population section, BEFORE any category-specific branching. This ensures that regardless of which code path is taken (normal compute, no extractor, no compute method, squashed bypass), the branch fields start from a clean state.

Specifically: after acquiring the `bundle` reference (lines 515-526) and BEFORE the `if req.squashed:` check (line 528), add the unconditional clear. Then the existing branch-specific logic (lines 677-716) overwrites these defaults for actual branch/jump instructions.

This is the SAME pattern already applied to `branch_mispredict` at line 730, extended to also cover `actual_target` and `branch_taken`, and moved to the top so it covers ALL paths.

**Fix B (complementary - add scheduling constraint):**

Add `M(s.tick_ifc) < M(s.squash_ifc)` in `PerThreadFetchCL.construct()` to ensure `squash_ifc` always runs AFTER `tick_ifc` in the same cycle. This ensures `do_squash` overwrites `_pending_pc` with the correct redirect PC after `tick_ifc` has processed the previous fetch.

**Recommendation:** Implement BOTH fixes. Fix A addresses a spec violation (stale branch metadata). Fix B addresses a missing scheduling constraint. Both are needed for full correctness.

### Repro Recipe + Validation Test Set

```bash
cd /home/cp/gem5/src/cpu/pyo3
# Reproduce (canonical, det=0):
PYMTL3_SEED=0 PYTHONHASHSEED=0 python3 _run_one_test_worker.py rv64ui-p-lb --max-cycles 5000
# Expected: FAIL exit=19

# Verify fix (det=0):
PYMTL3_SEED=0 PYTHONHASHSEED=0 python3 _run_one_test_worker.py rv64ui-p-lb --max-cycles 5000
# Expected: PASS exit=1

# Full regression (det=0):
./run_all_rv64ui_p.sh 1800 5000

# Regression (det=1):
PYMTL3_DETERMINISTIC_SCHED=1 ./run_all_rv64ui_p.sh 1800 5000

# Block tests:
PYTHONPATH="pymtl3:pymtl3/pyisa/out" python3 -m pytest o3-block-tests/ -x -q
```

### Spec/ADR Ref + Flags

- **FUPool spec §3.2/§3.4:** branch fields "zero for other clusters" - Fix A restores this
- **PerThreadFetch spec §2.11:** silent on tick_ifc vs squash_ifc ordering - Fix B clarifies
- **Trap #13/#19:** missing constraint / path-dependent scheduling
- **Flag: spec gap (both fixes)** - clarifying constraints, not design changes
- **Flag: HW-friendly** - both fixes align with hardware behavior

---

## Problem 5: fence_i TIMEOUT

### Root Cause

`fence.i`'s `IsSerializeAfter` flag is never propagated from the pyisa `staticInst` through Decode to the ROB entry, so the `SquashAfterPending` pipeline-flush mechanism (Commit Block Spec Section 3.8) is never triggered. Additionally, `fence.i`'s `opClass = "No_OpClass"` causes Decode to classify it as a NOP (`is_nop=True`), bypassing the non-speculative dispatch path entirely. After fence.i commits without serialization, the pipeline deadlocks.

### Evidence

1. **fence.i treated as NOP:** `decode_cl.py:1121` sets `is_nop = (opClass == "No_OpClass")`; Fence_i has `opClass = "No_OpClass"`. BGE_DEBUG: fence.i (seq=521) has `[CMT_COMMIT]` but NO `[FU_ENTRY]`.
2. **`serialize_after` never set:** `rob_cl.py:1959` reads `inst.get("serialize_after", False)` - always False because Decode/Dispatch don't propagate `IsSerializeAfter`.
3. **Commit's SquashAfterPending never fires:** `commit_cl.py:1296` checks `head.robhi_serialize_after` - always False.
4. **Pipeline deadlocks:** rename stuck at Unblocking for 4867/5000 cycles; dispatch FIFO stuck at 12/16; last commit seq=521 (fence.i).
5. **CONTEXT.md Known Gap #10:** `bc_serialize_after_active` never asserted.

### Proposed Mechanism

**Mechanism A (Primary - fixes timeout): Propagate `serialize_after` through the pipeline.**

1. Decode (or Dispatch, which already re-derives `is_non_speculative` from `IsNonSpeculative`) must also re-derive `serialize_after` from `IsSerializeAfter` and set it on the instruction record.
2. Rename must carry `serialize_after` through to the ROB insert request (field already exists; ROB reads it at line 1959).
3. Commit's existing SquashAfterPending code (lines 1296-1305) will then trigger correctly.

**Mechanism B (Correctness - complementary): Exclude fence.i from NOP classification.**

1. Decode's `is_nop` logic must check `IsNonSpeculative` / `IsSerializeAfter` - if True, `is_nop = False` even when `opClass == "No_OpClass"`.
2. This causes fence.i to enter the ROB with `executed=False`, triggering the non-speculative path: commit fires `nonSpecInstReady`, fence.i executes in FUPool, WriteBack marks complete, then commit retires and triggers SquashAfterPending.

**Recommendation:** Implement Mechanism A first (fixes timeout). Mechanism B is needed for correctness (store ordering before fence.i) but is a larger change - implement second.

### Repro Recipe + Validation Test Set

```bash
cd /home/cp/gem5/src/cpu/pyo3
# Reproduce:
PYTHONHASHSEED=0 PYMTL3_SEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 tools/diag/commit_log.py --test rv64ui-p-fence_i --max-cycles 5000
# Last commit: seq=521 pc=0x800001d0 (fence.i), then hang

# Verify fix:
python3 _run_one_test_worker.py rv64ui-p-fence_i --max-cycles 5000
# Expected: PASS exit=1
```

### Spec/ADR Ref + Flags

- **Commit Block Spec §3.8:** SquashAfterPending - spec correct, impl has check but input never set
- **Decode Block Spec line 98:** (F)-fields not populated by Decode - spec gap causing `serialize_after` loss
- **Decode Block Spec line 265:** `isNop = (opClass == No_OpClass)` - spec gap: needs exclusion for serialization instructions
- **Flag: spec gap** - both mechanisms require spec clarification
- **Flag: HW-friendly** - aligns CL model with hardware decode behavior

---

## Implementation Order

1. **Problem 4 Fix A** (clear stale bundle metadata) - `fu_pool_cl.py`
2. **Problem 4 Fix B** (add tick_ifc < squash_ifc constraint) - `per_thread_fetch_cl.py`
3. **Problem 5 Mechanism A** (propagate serialize_after) - `decode_cl.py` / `dispatch_cl.py`
4. **Problem 5 Mechanism B** (fix is_nop classification) - `decode_cl.py`

Fixes 1+2 can be done in parallel with 3+4 (no file conflicts).

# O3 Execute Debt Pay-Down Plan

> **Session:** Grilling sessions 2026-07-08 (debt discovery) + 2026-07-09 (WriteBack gap analysis)
> **Purpose:** Handoff document for future sessions to implement debt fixes before Round 8 (IQ)
> **Status:** Original 8 debt items resolved. 4 NEW WriteBack gaps + 5 simplification opportunities identified (2026-07-09 grilling).

---

## Grilling Addendum (2026-07-08 Session)

Four design refinements emerged during grilling:

### D1 Simplified: Read phys_reg from Instruction object (not new fromIQ[] args)
The original D1 proposed adding `phys_src_regs` + `phys_dest_regs` as new `fromIQ[]` CalleeIfcCL arguments. Investigation confirmed Rename writes `inst.phys_src_reg[s]` and `inst.phys_dest_reg[d]` onto the Instruction object at dispatch, and the IQ reads these same fields internally (`dependGraph`, `wakeDependents` §5.3–§5.4). **Simplified:** ReadOperand reads `inst.phys_src_reg[s]` directly from the object it already receives. No new interface arguments. Effort: ~30 lines (was ~100).

### D4 Scoped: Remove LSU_* categories (route to LSQ, not FUPool)
The original plan listed 25+ categories. Per ADR 0008 cluster routing, Mem categories (`LSU_INT_LOAD`, `LSU_INT_STORE`, `LSU_FLOAT_*`, `LSU_ATOMIC`, `LSU_LR_SC`, etc.) route ReadOperand→LSQ, not ReadOperand→FUPool. Scoped to ~18 non-Mem categories. CSR/System follow existing IQ spec cluster assignment: `CSR_*`/`SYSTEM_VSETVL`/`SYSTEM_FENCE` → Int cluster; `SYSTEM_PRIV` → Branch cluster.

### D3 Expanded: Remove BOTH try/except blocks
The outer `try/except Exception` (line 444) AND the inner `try/except ImportError` in `_build_operands` (line 503) are both removed. With D4 complete, all categories produce valid Operands dataclasses — unhandled paths should fail hard. Imports move to module level.

### ADR 0027: STA/STD store decomposition (future)
Stores optionally decomposed into STA (address calc via AddressCalcFU) + STD (data delivery to LSQ) micro-ops. Gated by `SplitStoreMicroOps` parameter (default False). Primary benefit: store PA enters LSQ forwarding CAM before data is ready. Scheduled post-debt-paydown (Round 8+). See `adr/0027-sta-std-store-decomposition.md`.

---

## Executive Summary

This document captures the results of a grilling session on the O3 execution subsystem's implemented rounds (1-7). The session identified **8 debt items** across the PhysRegFile, Scoreboard, FUPool, ReadOperand, WriteBack, and LSQ blocks. Three items are **high-severity functional gaps**; the rest are cosmetic.

**Grilling decisions are FINAL** — implementation sessions should follow this plan without re-debating the design.

---

## O3 Execution Rounds Status

| Round | Block | Status | Tests | Notes |
|-------|-------|--------|-------|-------|
| 1 | PhysRegFile | Complete | 27 | Per-class SRAM arrays, N-2 invariant |
| 2 | Scoreboard | Complete | 28 | Same-cycle bypass, priority arb |
| 3 | FUPool | Complete | 28 | 5 clusters, pyisa compute() |
| 4 | MemDepUnit | **DELETED** | — | ADR 0024: replaced by StoreSetCL in LSQ |
| 5 | ReadOperand | Complete | 63 | 4 simplifications removed this session |
| 6 | WriteBack | **4 GAPS** | 59 | ADR 0025 no-CAM; gaps found 2026-07-09 (see §WriteBack Gaps) |
| 7-10 | LSQ (4 sub-blocks) | Complete | 467 | DTLBProbe, SQStore, LQCore, StoreSet |
| 8 | IQ (6 files) | **DONE** | 10 | 5 cluster IQs + parent, ADR 0028 |
| 8b | ReadOperand decomp | **NOT STARTED** | — | 5 per-cluster instances from base class |
| 8c | IEW parent wiring | **NOT STARTED** | — | Compose IQ+RO+FUPool+LSQ |
| 9 | Dispatch | **FILE NOT CREATED** | — | — |
| 10 | IEWControl | **FILE NOT CREATED** | — | — |
| 11 | IEW parent | **STUB** | 0 | Instantiates IQ+LSQ, no wiring |

**Next steps:** Fix WriteBack gaps + simplifications → Round 8 (IQ implementation)

---

## Debt Items (8 Total)

### High-Severity Functional Gaps

| # | File | Line(s) | Issue | Decision |
|---|------|---------|-------|----------|
| **5** | `read_operand_cl.py` | 263 | `s.rf_read` never called — operands always zeros. `_do_handoff` uses mock-only `inst.get_dest_phys_reg(d)` pattern. | **Extend fromIQ[] interface with `phys_src_regs` + `phys_dest_regs`** (see D1) |
| **3** | `fu_pool_cl.py` | 397-444 | `try/except Exception` catches ALL exceptions including TypeError. Violates project_memory hard constraint "must not silently swallow TypeErrors". | **Remove try/except entirely** (see D3) |
| **4** | `fu_pool_cl.py` | 455-504 | `_build_operands` only handles 5 categories (INT_ALU_RR/RI, BRANCH, LSU_INT_LOAD/STORE). Float/Vector/CSR categories return None → `compute(None)` fails. | **Add all ~25 categories** (see D4) |

### Cosmetic Items (Batch at End)

| # | File | Line(s) | Issue | Fix |
|---|------|---------|-------|-----|
| 1 | `write_back_cl.py` | 23 | Stale comment "WBInfo integration is a separate debt item" | Delete line — WBInfo is integrated |
| 2 | `lsq_parent_cl.py` | 19-21 | Stale header "Skip split/unaligned, SC, barrier, TLBI" — all implemented | Update header to reflect complete status |
| 6 | `o3_core_cl.py` | 167 | TODO: backward control bus wiring | Keep as-is (Round 11 work) |
| 8 | `LSQ_SESSION_STATUS.md` | — | Stale — Test 4 rewrite done, passes | Update session status doc |

---

## Grilling Session 2026-07-09: WriteBack Gap Analysis

A second grilling session cross-referenced the current `write_back_cl.py` implementation against WriteBack spec + ADR 0025 (no-CAM) + CONTEXT.md glossary. **4 new gaps** and **5 simplification opportunities** were identified. The session also confirmed that `ro_inst_executed` is correctly absent per ADR 0025 (not a gap), and the per-class crossbar is already implemented (ROUND6_REVIEW stale).

### WriteBack Gaps (4 Total)

#### WB-G1 (HIGH): `direct_complete` CalleeIfcCL missing

**Problem:** CONTEXT.md defines `direct_complete` as a CallerIfcCL from ReadOperand to WriteBack for short-circuit completions (pre-execution faults, predicate-false instructions). ReadOperand produces this signal. WriteBack has **no `direct_complete` CalleeIfcCL consumer port** — only `fu_complete` and `lsq_execute_resp` are consumed. Pre-execution faults and predicate-false instructions leak in-flight counters and never trigger IQ wakeDependents.

**Fix:** Add `direct_complete` CalleeIfcCL on WriteBack, process identically to `fu_complete` (with `decr_wb_outstanding=0`).

#### WB-G2 (HIGH): `lsq_execute_resp.rdy()` must backpressure LSQ

**Problem:** IQ `wbOutstanding` counter is sufficient backpressure for FUPool completions (IQ controls issue rate). But IQ cannot predict LSQ completion rate — LSQ can burst completions exceeding WriteBack processing bandwidth. Currently `lsq_execute_resp.rdy()` always returns `True`, so LSQ overflow silently overwrites the circular buffer. LSQ memory completion bundles (PhysRegFile writes, Scoreboard setReg, IQ wakeup) are lost.

**Fix:** Implement real `rdy()` backpressure on `lsq_execute_resp` when WriteBack's completion buffer is full. FUPool `fu_complete.rdy()` can remain `True` (IQ wbOutstanding is sufficient gate).

#### WB-G3 (MEDIUM): `wb_wake_seqnum` must carry `decr_wb_outstanding` bit

**Problem:** FUCompleteBundle carries `decr_wb_outstanding: bool` (FUPool computes `op_latency > 1`; LSQ always 0). WriteBack uses it internally for `pending_in_flight` delta, but `wb_wake_seqnum` is declared as `CallerIfcCL(Type=int)` — only `seqnum` is forwarded. The IQ needs `decr_wb_outstanding` to maintain its `wbOutstanding` drain counter per CONTEXT.md. Currently latent (IQ is a stub), but blocks IQ implementation.

**Fix:** Change `wb_wake_seqnum` to `CallerIfcCL(Type=tuple)` carrying `(seqnum, decr_wb_outstanding)`.

#### WB-G4 (MEDIUM): CSR write path unimplemented

**Problem:** WBInfo carries `csr_num` and `csr_write_valid`, but `up_process` never reads them. WriteBack spec §1.10 and §3.2 step 7 define `wb_csr_write` CallerIfcCL → separate CSR file. PhysRegFile §1 explicitly excludes MiscReg/CSR ("lives in a separate ThreadContext CSR file"). No CSR file component exists in the CL model. CSRRS/CSRRW/CSRRC instruction results are silently discarded after flowing through the full pipeline.

**Fix:** Add `wb_csr_write` CallerIfcCL on WriteBack + create CSR file component (or stub) with write interface.

### Withdrawn / Not Gaps

| Claim | Reason |
|-------|--------|
| `ro_inst_executed` missing | ADR 0025 line 52: eliminated — "completion IS the executed signal" |
| `pending_wb_queue` FIFO for FUPool | IQ `wbOutstanding` counter sufficient backpressure |
| Single write port / no crossbar | Per-class crossbar IS implemented (lines 133-136, 277-287); ROUND6_REVIEW stale |

### Simplification Opportunities (Schedule with Gaps)

| # | File | Item | Effort |
|---|------|------|--------|
| S1 | `read_operand_cl.py`, `write_back_cl.py` | Strip `ro_inst_issued` to bare `tid` (drop `seqnum`, `flags` — vestiges of CAM design) | 5 min |
| S2 | `write_back_cl.py` | Drop `result_data` from `wb_rob_update` (ROB doesn't need it — PhysRegFile written at Phase C per ADR 0001) | 5 min |
| S3 | `write_back_cl.py` | Fix `_class_of_phys_reg` CC hardcode (`+ 0` → use `cfg_num_cc_regs`) | 5 min |
| S4 | `fu_complete_ifc.py` | Fix stale docstring "WriteBack CAMs its in-flight table" (ADR 0025: no CAM) | 1 min |
| S5 | `write_back_cl.py` | Fix `result_data` iteration in `wb_rob_update` to respect `dest_count` (or removed entirely per S2) | 1 min |
| S6 | `write_back_cl.py` | Rename `state_complete` to `state_completion_buf` (clarify it's a circular buffer, not a "complete" flag) | 2 min |

---

## Grilling Decisions

### D1: ReadOperand fromIQ[] Interface Extension (Debt #5) — **SUPERSEDED**

> The original D1 below proposed new `fromIQ[]` arguments. The grilling addendum simplified this: ReadOperand reads `inst.phys_src_reg[]` directly from the Instruction object (set by Rename at dispatch, used by IQ internally per IQ_Block_Spec.md §5.3–§5.4). No new CalleeIfcCL arguments needed. See Grilling Addendum §D1 above for details. The text below is retained for historical reference.

**Problem:** The pyisa Instruction class only exposes architectural register indices (`get_src_reg_idx(i)`), not physical register IDs. The physical mapping (`DynInstRename.ri_inst_phys_src_reg`) is created by Rename and stored in the IQ. ReadOperand needs physical register IDs to call `PhysRegFile.read_reg()`.

**Solution:** Pass physical register IDs on the `fromIQ[]` interface at issue time.

**Interface change:**
```python
# Before (current signature):
def fromIQ_0(inst, fu_idx, squashed, inst_list_idx)

# After (new signature):
def fromIQ_0(inst, fu_idx, squashed, inst_list_idx, phys_src_regs, phys_dest_regs)
```

Where:
- `phys_src_regs: List[PhysRegId]` — physical source register IDs (MaxSrcRegs entries)
- `phys_dest_regs: List[PhysRegId]` — physical destination register IDs (MaxDestRegs entries)

**Why PhysRegId objects?**
- Type-safe (matches `DynInstIQExec.iqis_phys_src_reg` / `iqis_phys_dest_reg`)
- PhysRegFile.read_reg() dispatches by reg_class internally
- Avoids flat-index arithmetic in the hot path

**Why pass dest_regs too?**
- Consistency — src and dest come from the same interface
- Removes the mock-only `inst.get_dest_phys_reg(d)` pattern
- WBInfo population uses the passed list

**Implementation steps:**

1. **fromIQ CalleeIfcCL methods** — extend signature:
   ```python
   def method(inst, fu_idx, squashed, inst_list_idx, phys_src_regs, phys_dest_regs):
       entry["phys_src_regs"] = phys_src_regs
       entry["phys_dest_regs"] = phys_dest_regs
   ```

2. **pending_fromIQ entry schema** — add fields:
   ```python
   entry = {
       "valid": False, "inst": None, "fu_idx": 0,
       "squashed": False, "inst_list_idx": 0, "processed": False,
       "phys_src_regs": [PhysRegId()] * cfg_max_src_regs,
       "phys_dest_regs": [PhysRegId()] * cfg_max_dest_regs,
   }
   ```

3. **`_do_handoff` function** — replace mock pattern:
   ```python
   # Before:
   wbinfo.dest_phys_reg[d] = inst.get_dest_phys_reg(d)
   
   # After:
   wbinfo.dest_phys_reg[d] = entry["phys_dest_regs"][d].flat_index
   ```

4. **Operand read logic** — replace placeholder zeros:
   ```python
   # Before:
   operands_data[src_idx] = 0
   
   # After:
   phys_reg = entry["phys_src_regs"][src_idx]
   operands_data[src_idx] = s.rf_read(phys_reg)  # actual PhysRegFile read
   ```

**Test impact:**
- All 63 ReadOperand tests need signature updates
- `MockInstruction.get_dest_phys_reg(d)` usage replaced by `phys_dest_regs` from interface
- New tests for rf_read invocation

**Dependencies:**
- **IQ Round 8:** IQ must populate `phys_src_regs` and `phys_dest_regs` from `DynInstIQExec` at issue time
- **PhysRegFile:** `rf_read` CallerIfcCL already declared

**ADR:** Create ADR 0026 (see below)

---

### D3: Remove FUPool try/except (Debt #3)

**Rationale:** Per grilling discussion, hardware doesn't raise Python exceptions. The pyisa `compute()` method returns a Result dataclass with `fault_detect=True` for operand-dependent faults. The try/except was catching programming errors (missing category, buggy compute), not hardware behavior.

**Implementation:**
```python
# Before:
try:
    result = req.inst.compute(operands)
    ...
except Exception as e:
    bundle.fault_detect = True
    bundle.fault_type = 0xFF

# After:
result = req.inst.compute(operands)  # let exceptions propagate
```

**Test impact:** Tests that relied on `fault_type=0xFF` for failing compute() will now raise exceptions. Fix by providing valid operands (addressed by D1 + D4).

---

### D4: Extend FUPool `_build_operands` for All Categories (Debt #4)

**Rationale:** The current implementation handles only 5 categories. The phase_executor defines ~25+ categories with specific Operands dataclasses. Missing categories return None → `compute(None)` fails.

**Implementation:**
1. Import ALL Operands dataclasses:
   ```python
   from pyisa.riscv.phase_dataclasses import (
       # Existing:
       IntAluRROperands, IntAluRIOperands, BranchOperands,
       LsuIntLoadOperands, LsuIntStoreOperands,
       # Add:
       FpuRROperands, FpuRIOperands, FpuFMAOperands, FpuCompareOperands,
       FpuFloatToIntOperands, FpuIntToFloatOperands, FpuFmvpDxOperands, FpuFcvtLdOperands, FpuFliOperands,
       LsuFloatLoadOperands, LsuFloatStoreOperands, LsuAtomicOperands, LsuLrScOperands,
       LsuCboOperands, LsuPrefetchOperands, LsuCmPushPopRetOperands,
       JumpJalOperands, JumpJalrOperands, JumpCJOperands, JumpCJROperands, JumpCmJaltOperands,
       LuiAuipcOperands, IntAluCmMVSAOperands,
       CsrOperands, SystemPrivOperands, SystemFenceOperands, SystemFenceIOperands, SystemVsetvlOperands, SystemMiscStubOperands,
       VecAluVVOperands, VecAluVXOperands, VecMaskOperands,
       VecWholeRegMoveOperands, VecScalarMoveOperands, VecExtractToScalarOperands,
       VecLsuUnitStrideLoadOperands, VecLsuUnitStrideStoreOperands, VecLsuStubOperands,
   )
   ```

2. Add `elif` branches for each category:
   ```python
   elif category == 'FPU_RR':
       return FpuRROperands(
           src_val_0=operands_data[0] if len(operands_data) > 0 else 0,
           src_val_1=operands_data[1] if len(operands_data) > 1 else 0,
       )
   # ... similar for other categories
   ```

3. For categories needing extra fields (PC, imm, CSR values), read from `inst`:
   ```python
   elif category == 'BRANCH':
       return BranchOperands(
           src_val_0=operands_data[0] if len(operands_data) > 0 else 0,
           src_val_1=operands_data[1] if len(operands_data) > 1 else 0,
           pc_val=getattr(inst, 'pc', 0),
           npc_val=getattr(inst, 'npc', 0),
           imm=getattr(inst, 'imm', 0),
       )
   ```

**Test impact:** Existing 28 tests unchanged. New categories tested when pyisa generates corresponding instructions.

---

## Fix Schedule (Updated 2026-07-09 Grilling)

### Phase 1: WriteBack Gaps (must complete before IQ Round 8)

| Order | Task | File | Effort | Blocker? |
|-------|------|------|--------|----------|
| 1 | **WB-G1**: Add `direct_complete` CalleeIfcCL consumer | `write_back_cl.py` | ~20 lines | HIGH |
| 2 | **WB-G2**: `lsq_execute_resp.rdy()` backpressure to LSQ | `write_back_cl.py` | ~15 lines | HIGH |
| 3 | **WB-G3**: `wb_wake_seqnum` carry `decr_wb_outstanding` bit | `write_back_cl.py` + `iq_cl.py` | ~10 lines | MEDIUM |
| 4 | **WB-G4**: CSR write path (`wb_csr_write` + CSR file) | `write_back_cl.py` + new file | ~50 lines | MEDIUM |
| 5 | **S1-S6**: Simplification opportunities (batch) | Multiple | ~20 min | No |

### Phase 2: IQ (Round 8) — after Phase 1 complete

| Order | Task | File | Effort | Blocker? |
|-------|------|------|--------|----------|
| 6 | IQ parent CL (routing, wb_wake_destreg broadcast) | `iq_cl.py` | ~200 lines | Yes |
| 7 | IntIQCL sub-component | `int_iq_cl.py` | ~300 lines | Yes |
| 8 | FloatIQCL sub-component | `float_iq_cl.py` | ~200 lines | Yes |
| 9 | BranchIQCL sub-component | `branch_iq_cl.py` | ~200 lines | Yes |
| 10 | VectorIQCL sub-component | `vector_iq_cl.py` | ~200 lines | Yes |
| 11 | MemIQCL sub-component (STA/STD/LDA) | `mem_iq_cl.py` | ~400 lines | Yes |
| 12 | IQDispatchReq + IQIssueReq dataclasses | `interfaces/` | ~50 lines | Yes |
| 13 | Update wb_wake_seqnum → wb_wake_destreg in WriteBack | `write_back_cl.py` | ~20 lines | Yes |

**Parallel execution:** WB-G1 and WB-G3 can be done in parallel (independent code paths). WB-G2 depends on G1 (shared completion buffer logic). WB-G4 is independent. S1-S6 batched at end of Phase 1.

### Already Done (2026-07-08 Session)

| Order | Task | File | Status |
|-------|------|------|--------|
| — | D4: Extend `_build_operands` | `fu_pool_cl.py` | ✅ Done |
| — | D3: Remove try/except blocks | `fu_pool_cl.py` | ✅ Done |
| — | D1: Read `phys_reg` from inst object | `read_operand_cl.py` | ✅ Done |
| — | Cosmetic cleanup (#1, #2, #8) | Multiple | ✅ Done |
| — | ADR 0027 (STA/STD) | — | Deferred (Round 8+) |

---

## ~~ADR 0026~~ — SUPERSEDED

*(The interface extension described below is superseded by the simplified D1 in the Grilling Addendum. ReadOperand reads `inst.phys_src_reg[]` directly from the Instruction object — no new fromIQ[] arguments needed. ADR 0026 was never filed.)*

<details>
<summary>Original ADR 0026 draft (historical)</summary>

```markdown
# ADR 0026: ReadOperand phys_reg Interface Extension

## Status
Accepted (grilling session 2026-07-08)

## Context
The pyisa Instruction class exposes only architectural register indices 
(`get_src_reg_idx(i)`). The physical mapping is created by Rename and 
stored in the IQ's internal DynInstIQExec. ReadOperand needs physical 
register IDs to call PhysRegFile.read_reg() for source operand values.

Currently, ReadOperand uses placeholder zeros for all operands and a 
mock-only `inst.get_dest_phys_reg(d)` pattern for destinations.

## Decision
Extend the `fromIQ[]` CalleeIfcCL interface to pass physical register IDs:

**Before:**
```python
fromIQ_0(inst, fu_idx, squashed, inst_list_idx)
```

**After:**
```python
fromIQ_0(inst, fu_idx, squashed, inst_list_idx, phys_src_regs, phys_dest_regs)
```

Where `phys_src_regs` and `phys_dest_regs` are `List[PhysRegId]`.

## Rationale
1. **Type safety:** PhysRegId objects match DynInstIQExec's iqis_phys_src_reg type
2. **Consistency:** Both src and dest come from the same interface
3. **Removes mock pattern:** `inst.get_dest_phys_reg(d)` never existed on real pyisa

## Consequences
- ReadOperand tests need signature updates (~63 tests)
- IQ (Round 8) must populate phys_src/dest_regs at issue time
- WBInfo population uses passed phys_dest_regs instead of inst.get_dest_phys_reg()
```

</details>

---

## Key References

### Spec Files
| Spec | Location |
|------|----------|
| ReadOperand Block Spec | [`block_spec_cl/ReadOperand_Block_Spec.md`](block_spec_cl/ReadOperand_Block_Spec.md) |
| FUPool Block Spec | [`block_spec_cl/FUPool_Block_Spec.md`](block_spec_cl/FUPool_Block_Spec.md) |
| PhysRegFile Block Spec | [`block_spec_cl/PhysRegFile_Block_Spec.md`](block_spec_cl/PhysRegFile_Block_Spec.md) |
| IQ Block Spec | [`block_spec_cl/IQ_Block_Spec.md`](block_spec_cl/IQ_Block_Spec.md) |

### Implementation Files
| File | Role |
|------|------|
| [`o3/read_operand_cl.py`](../../pymtl3/o3/read_operand_cl.py) | ReadOperand CL component |
| [`o3/fu_pool_cl.py`](../../pymtl3/o3/fu_pool_cl.py) | FUPool CL component |
| [`o3/phys_reg_file_cl.py`](../../pymtl3/o3/phys_reg_file_cl.py) | PhysRegFile CL component |
| [`o3/interfaces/fu_complete_ifc.py`](../../pymtl3/o3/interfaces/fu_complete_ifc.py) | FUCompleteBundle, WBInfo |
| [`o3/interfaces/iq_exec_ifc.py`](../../pymtl3/o3/interfaces/iq_exec_ifc.py) | DynInstIQExec with iqis_phys_src_reg |
| [`pyisa/riscv/phase_executor.py`](../../pymtl3/pyisa/riscv/phase_executor.py) | Category → Operands mapping |
| [`pyisa/riscv/phase_dataclasses.py`](../../pymtl3/pyisa/riscv/phase_dataclasses.py) | Operands/Result dataclasses |

### Test Files
| File | Tests |
|------|-------|
| [`o3-block-tests/ReadOperand/test_read_operand_cl.py`](../../pymtl3/o3-block-tests/ReadOperand/test_read_operand_cl.py) | 63 |
| [`o3-block-tests/FUPool/test_fu_pool_cl.py`](../../pymtl3/o3-block-tests/FUPool/test_fu_pool_cl.py) | 28 |
| [`o3-block-tests/PhysRegFile/test_phys_reg_file_cl.py`](../../pymtl3/o3-block-tests/PhysRegFile/test_phys_reg_file_cl.py) | 27 |

### Context & ADRs
| File | Purpose |
|------|---------|
| [`CONTEXT.md`](CONTEXT.md) | Glossary of O3 execute terms |
| [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) | 11-round bottom-up plan |
| [`adr/0025-writeback-no-cam-interface-enrichment.md`](adr/0025-writeback-no-cam-interface-enrichment.md) | WBInfo + no-CAM design |
| [`adr/0011-iq-owns-iq-to-exec.md`](adr/0011-iq-owns-iq-to-exec.md) | IQ owns fromIQ[] pipeline register |

---

## Hard Constraints (from project_memory.md)

These constraints MUST be honored during implementation:

```
- All CallerIfcCL ports on parent blocks must be explicitly wired to sub-block outputs
- Method arguments must be passed as individual parameters, not wrapped in tuples
- Error handling must not silently swallow TypeErrors via try/except blocks
- All instruction decode info (size, is_sc, is_lr, is_atomic, flags) must be set at insert time
```

---

## Next Session Checklist

### 2026-07-08 Session (Complete)
- [x] Grilling session: D1 simplified, D4 scoped, D3 expanded, ADR 0027 created
- [x] Update CONTEXT.md with grilling decisions
- [x] Update DEBT_PAYDOWN_PLAN with grilling addendum + revised schedule
- [x] Implement D4: Extend `_build_operands` for ~18 non-Mem categories
- [x] Implement D3: Remove both try/except blocks from `fu_pool_cl.py`
- [x] Implement D1: Read `inst.phys_src_reg[]` + wire `s.rf_read()` call
- [x] Run test suites (FUPool: 29/29, ReadOperand: 64/64)
- [x] Batch cosmetic cleanup (#1, #2, #8)

### 2026-07-09 Session (Complete)
- [x] Grilling session: WriteBack gap analysis across `write_back_cl.py` vs spec + ADR 0025 + CONTEXT.md
- [x] Confirmed: `ro_inst_executed` correctly absent (ADR 0025), per-class crossbar already implemented
- [x] Identified 4 WriteBack gaps (WB-G1: direct_complete, WB-G2: LSQ backpressure, WB-G3: decr_wb_outstanding, WB-G4: CSR write)
- [x] Identified 6 simplification opportunities (S1-S6)
- [x] Updated DEBT_PAYDOWN_PLAN + CONTEXT.md with findings
- [x] Clarified: IQ implementation is next blocking round after WriteBack gaps closed

### Next Implementation Session
- [ ] Implement WB-G1: `direct_complete` CalleeIfcCL consumer in WriteBack
- [ ] Implement WB-G2: `lsq_execute_resp.rdy()` backpressure to LSQ
- [ ] Implement WB-G3: `wb_wake_seqnum` carry `decr_wb_outstanding` bit
- [ ] Implement WB-G4: CSR write path (`wb_csr_write` + CSR file component)
- [x] Implement S1-S6: Simplification opportunities (batch cleanup)
- [x] Run WriteBack test suite (70/70 passing)
- [x] Update ROUND6_REVIEW.md to reflect current implementation state
- [x] ADR 0028: Combined IQ entry + wb_wake_destreg wakeup interface
- [x] IQ grilling session: 5 separate per-cluster IQs, N×N age matrix, MemIQ STA/STD/LDA, per-cluster sizing
- [ ] Begin Round 8: IQ implementation (5-cluster, TDD) — see §Round 8 IQ Plan below
- [ ] Update `wb_wake_seqnum` → `wb_wake_destreg` in WriteBack (ADR 0028)

---

*End of handoff document.*
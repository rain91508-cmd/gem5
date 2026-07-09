# O3 Execute Debt Pay-Down Plan

> **Session:** Grilling session 2026-07-08
> **Purpose:** Handoff document for future sessions to implement debt fixes before Round 8 (IQ)
> **Status:** Grilling complete (2026-07-08), implementation pending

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
| 6 | WriteBack | Complete | 59 | ADR 0025 no-CAM |
| 7-10 | LSQ (4 sub-blocks) | Complete | 467 | DTLBProbe, SQStore, LQCore, StoreSet |
| 8 | IQ | **STUB** | 0 | Empty @update_ff, pass-body methods |
| 9 | Dispatch | **FILE NOT CREATED** | — | — |
| 10 | IEWControl | **FILE NOT CREATED** | — | — |
| 11 | IEW parent | **STUB** | 0 | Instantiates IQ+LSQ, no wiring |

**Next steps:** Fix debt items → Round 8 (IQ implementation)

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

## Grilling Decisions

### D1: ReadOperand fromIQ[] Interface Extension (Debt #5)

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

## Fix Schedule (Updated 2026-07-08 Grilling)

| Order | Task | File | Effort | Blocker? |
|-------|------|------|--------|----------|
| 1 | D4: Extend `_build_operands` (~18 non-Mem cats, module-level imports) | `fu_pool_cl.py` | ~80 lines | No |
| 2 | D3: Remove both try/except blocks (outer + inner ImportError) | `fu_pool_cl.py` | 2 lines | Depends on D4 |
| 3 | D1: Read `phys_reg` from inst object, wire `rf_read` call | `read_operand_cl.py` + tests | ~30 lines | No |
| 4 | Cosmetic cleanup (#1, #2, #8) | Multiple | 10 min | No |
| — | #6 (o3_core_cl.py TODO) | — | — | Keep as-is (Round 11) |
| — | ADR 0027 (STA/STD decomposition) | — | — | Post-debt-paydown (Round 8+) |

**Parallel execution:** Tasks 1-3 can be done in parallel. Task 4 batched at end.

### Key Differences from Original Plan
- D1: reads `inst.phys_src_reg[]` from existing object (no new CalleeIfcCL args)
- D4: 18 categories (not 25), LSU_* removed, CSR/System → Int/Branch clusters
- D3: two try/except blocks removed (not one), imports at module level
- New ADR 0027 for STA/STD (post-debt-paydown, not blocking)

---

## ADR 0026 Content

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

- [x] Grilling session complete (2026-07-08): D1 simplified, D4 scoped, D3 expanded, ADR 0027 created
- [x] Update CONTEXT.md with grilling decisions
- [x] Update DEBT_PAYDOWN_PLAN with grilling addendum + revised schedule
- [ ] ~~Create ADR 0026~~ (superseded — D1 simplified, no interface extension needed)
- [ ] Implement D4: Extend `_build_operands` for ~18 non-Mem categories (module-level imports)
- [ ] Implement D3: Remove both try/except blocks from `fu_pool_cl.py`
- [ ] Implement D1 (simplified): Read `inst.phys_src_reg[]` + wire `s.rf_read()` call in `read_operand_cl.py`
- [ ] Update ReadOperand tests for rf_read invocation (remove `inst.get_dest_phys_reg(d)` pattern)
- [ ] Run full test suite (~620 tests across all blocks)
- [ ] Batch cosmetic cleanup (#1, #2, #8)
- [ ] Future: ADR 0027 STA/STD decomposition (Round 8+)

---

*End of handoff document.*
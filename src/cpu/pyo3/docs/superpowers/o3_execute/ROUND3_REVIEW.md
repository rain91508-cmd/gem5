# Round 3 Review — FUPool CL Component

> **Spec:** [FUPool_Block_Spec.md](../../../docs/block_spec_cl/FUPool_Block_Spec.md)
> **Implementation:** [fu_pool_cl.py](../../../pymtl3/o3/fu_pool_cl.py)
> **Interfaces:** [fu_complete_ifc.py](../../../pymtl3/o3/interfaces/fu_complete_ifc.py), [fu_operand_ifc.py](../../../pymtl3/o3/interfaces/fu_operand_ifc.py), [fu_alloc_ifc.py](../../../pymtl3/o3/interfaces/fu_alloc_ifc.py)
> **Params:** [params.py](../../../pymtl3/o3/params.py) (added FU config: NumFUs per cluster, opLatencies, opClass→cluster map, width params)
> **pyisa fixes:** [phase_dataclasses.py](../../../pymtl3/pyisa/riscv/phase_dataclasses.py) (ExtractedResult fields, SystemPrivResult deprecation), [phase_executor.py](../../../pymtl3/pyisa/riscv/phase_executor.py) (9 VEC_* extractors, _extract_system_priv cleanup)
> **Tests:** [o3-block-tests/FUPool/](../../../pymtl3/o3-block-tests/FUPool/) — 28 tests, all passing
> **cl_checker:** `python -m cl_checker --fv-strict o3/fu_pool_cl.py` → **0 errors, 10 warnings** (advisory R32/R33)
> **ADRs:** [ADR 0014](adr/0014-completion-fifo-in-writeback.md) (completion FIFO in WriteBack), [VECTOR_LMUL_UOP_SPLITTING_REQUIREMENTS.md](VECTOR_LMUL_UOP_SPLITTING_REQUIREMENTS.md) (deferred LMUL>1)

---

## 1. Grilling Session Decisions (2026-07-05)

12 design decisions resolved through the grill-with-docs skill:

| # | Decision | Choice | Impact |
|---|----------|--------|--------|
| 1 | R3 scope | Fix pyisa gaps first, then FUPoolCL | Fixed ExtractedResult, added VEC_* extractors |
| 2 | trap_detect | Remove from ExtractedResult; use op_class + fault_detect | pyisa ADR 0002 compliance |
| 3 | branch_mispredict | FUPool computes (compare Result vs. prediction) | FU reads inst.pred_target/pred_taken |
| 4 | VEC_* extractors | All 9, single VecBits per dest | No LMUL>1 (deferred) |
| 5 | Vector LMUL | No LMUL>1 (deferred, requirements file written) | Known limitation |
| 6 | FU completion | Pipelined shift-register only | No down-counter, no unitBusy gate |
| 7 | getUnit allocation | Free = in_flight < pipeline_depth | Allows opLatency ops in flight per FU |
| 8 | Writeback backpressure | No FU stall, WriteBack absorbs via buffer | ADR 0014 |
| 9 | Instruction object | ReadOperand dereferences, passes object to FUPool | FUPool decoupled from IQ |
| 10 | extract_results | Direct import from pyisa.riscv.phase_executor | No dispatch table in FUPool |
| 11 | FU config | Static in params.py (gem5 defaults) | 5 clusters, 15 FUs total |
| 12 | Squash | Lazy (no eager-free, squashed=true flag) | No ic_squash input |

---

## 2. Spec Coverage Matrix

| Spec Section | Implementation | Tests | Status |
|--------------|----------------|-------|--------|
| §1.1 fu_operand | `fu_operand_<cluster>` CalleeIfcCL, FUOperandReq dataclass | TestFuOperand (2 tests) | ✅ |
| §1.2 fu_complete | `fu_complete` CallerIfcCL, FUCompleteBundle dataclass | TestFuCompleteBundle (3 tests) | ✅ |
| §1.3 ro_inst_executed | (defined in interface, used by WriteBack Round 6) | (n/a) | ✅ |
| §1.4 getUnit | `getUnit_<cluster>` CalleeIfcCL, FUAllocResp | TestGetUnit (5 tests) | ✅ |
| §1.5 alloc response | FUAllocResp with fu_idx/no_capable/busy/latency | TestGetUnit | ✅ |
| §1.6 freeFU | `freeFU_<cluster>` CalleeIfcCL (no-op in pipelined model) | TestFreeFU (1 test) | ✅ |
| §1.7 ic_drain | `state_drain_<cluster>` state variables | (implicit) | ✅ |
| §1.8 fu_drained | `fu_drained` CalleeIfcCL, checks all pipelines empty | TestReset, TestCompletionTiming | ✅ |
| §1.9 fu_or_lsq_done_idx | `fu_or_lsq_done_idx` CallerIfcCL, fires with fu_complete | (fires in @update_once) | ✅ |
| §2.1 5 clusters | Int, Float, Branch, Vector, Mem with dedicated FUs | TestClusterConfig (5 tests) | ✅ |
| §2.2 per-FU state | state_pipeline, state_in_flight, state_rr_ptr per cluster | TestPerClusterState (3 tests) | ✅ |
| §2.4 pyisa dispatch | Direct inst.compute() + extract_results() import | TestPyisaIntegration (4 tests) | ✅ |
| §2.5 shift-register pipeline | Per-FU shift-register, op_lat==1 bypass | TestCompletionTiming (2 tests) | ✅ |
| §3.1 getUnit allocation | in_flight < pipeline_depth, round-robin | TestGetUnit | ✅ |
| §3.2 fu_operand compute | inst.compute(operands) + extract_results(result) | TestPyisaIntegration | ✅ |
| §3.2 squashed bypass | squashed=true skips compute, still fires fu_complete | TestFuOperand::test_squashed_bypass | ✅ |
| §3.3 freeFU | No-op (fully pipelined model) | TestFreeFU | ✅ |
| §3.4 completion | @update_ff shift + @update_once fire fu_complete | TestCompletionTiming | ✅ |
| §3.6 reset | @update_ff reset branch re-inits all state | TestReset (3 tests) | ✅ |
| §4.3 N+opLatency | 1-cycle bypass, multi-cycle shift-register | TestCompletionTiming | ✅ |
| §6 cluster mapping | opClass→cluster in params.py get_cluster_for_opclass() | TestClusterConfig | ✅ |
| §7 design params | NumFUs, opLatencies, FUIdxWidth, LatencyWidth in params.py | TestClusterConfig | ✅ |
| §8.1 reset values | All pipelines empty, rr_ptrs=0, drained=True | TestReset | ✅ |

---

## 3. pyisa Layer Fixes

| Fix | File | Change |
|-----|------|--------|
| ExtractedResult fields | phase_dataclasses.py | Added `branch_mispredict`, `store_data`; removed `trap_detect`/`trap_type`/`trap_cause`; `dest_vals` size=2 |
| SystemPrivResult | phase_dataclasses.py | `trap_detect`/`trap_type`/`trap_cause` kept as DEPRECATED (generated code compat), extractor ignores them |
| VEC_* extractors | phase_executor.py | Added 9 extractors: VecAluVV/VX/Mask/WholeRegMove/ScalarMove/ExtractToScalar/LsuUnitStrideLoad/Store/Stub |
| _extract_system_priv | phase_executor.py | Removed trap_* references, uses fault_detect/fault_type only |

---

## 4. cl_checker --fv-strict Compliance

```
$ python -m cl_checker --fv-strict o3/fu_pool_cl.py
--- Summary: 0 errors, 10 warnings ---
```

**Warnings (advisory, not blocking):**
- R32: External function call `FUCompleteBundle()` in @update_once (advisory)
- R33: String literals on CalleeIfcCL ports (advisory, use Enum)

**Key fixes applied:**
- R_FV02: All range() bounds in @update_ff use `s.cfg_*` variables (no function parameters)
- R_FV08: Replaced `FUCompleteBundle()` calls in @update_ff with in-place `.valid = False` clearing
- R_FV08: `_make_pipeline_stages` and `_make_pending_compute` use `[None] * N` + for-loop (no append/comprehension)
- R_VAR: Renamed `pending_complete_*` → `state_complete_*` (written by @update_ff, read by @update_once)
- R17: Reset branch re-inits all state via same const_func calls as construct

---

## 5. Test Coverage Summary

**Total: 28 tests, all passing**

| Test Class | Tests | Coverage |
|------------|-------|----------|
| `TestReset` | 3 | §3.6, §8.1: pipelines empty, fu_drained=True, rr_ptrs=0 |
| `TestGetUnit` | 5 | §1.4: fu_idx for supported, no_capable for unsupported, latency, float/mem clusters |
| `TestFuOperand` | 2 | §3.2: stores result in pending_compute, squashed bypass |
| `TestCompletionTiming` | 2 | §4.3: 1-cycle completes at N+1, fu_drained=False when multi-cycle in pipeline |
| `TestFuCompleteBundle` | 3 | §1.2: defaults, no trap_* fields, has branch_mispredict |
| `TestClusterConfig` | 5 | §6, §7: 5 clusters, Int/Float/Mem FU configs, MaxOpLatency |
| `TestPyisaIntegration` | 4 | §3.2: real ADD compute(), category, extract_results(), end-to-end through FUPool |
| `TestFreeFU` | 1 | §1.6: no-op in pipelined model |
| `TestPerClusterState` | 3 | §2.2: pipeline/in_flight arrays exist, stages sized to MaxOpLatency |

---

## 6. Deviations from Spec

### 6.1 Modeling Choices (Aligned with Grilling Decisions)

1. **Fully pipelined FUs (no busy gate):** All FUs are modeled as fully pipelined shift-registers. Non-pipelined FUs (IntDiv) can accept a new op every cycle. This is a CL modeling simplification per the grilling decision.

2. **Completion FIFO in WriteBack (ADR 0014):** FUPool fires all completions per cycle without internal buffering. WriteBack owns the overflow buffer. Supersedes spec §1.2 "overflow buffered internally."

3. **Lazy squash (no eager-free):** No `squash_match`, `squash()`, or `ic_squash` input. Squashed instructions carry `squashed=true` through the pipeline.

4. **1-cycle op bypass:** For opLatency==1, pending_compute goes directly to state_complete (bypasses shift-register). This ensures fu_complete fires at N+1 (not N+2).

5. **Branch cluster has 0 FUs** (Round 3 state; UPDATED by ADR 0031, implemented 2026-07-12): The pyisa decoder now assigns `opClass='CondBranchOp'` for BEQ/BNE and `opClass='DirectBranchOp'` for JAL/JALR. FU_Branch has 2 BranchFUs. IQ routing key-mismatch bug (2026-07-13) means instructions still default-route to IntIQ until Dispatch is fixed to use `ri_inst_op_class`.

6. **SystemPrivResult keeps deprecated trap_* fields:** The generated `isa_header.py` still sets `_result.trap_detect` etc. Removing the fields would break generated code. Kept as deprecated; extractor ignores them.

### 6.2 Known Limitations

1. **No LMUL>1 support:** Vector instructions produce single VecBits per dest. LMUL>1 requires decoder-level uop splitting (deferred, see VECTOR_LMUL_UOP_SPLITTING_REQUIREMENTS.md).

2. **Limited Operands dataclass construction:** `_build_operands()` handles only 5 categories (INT_ALU_RR, INT_ALU_RI, BRANCH, LSU_INT_LOAD, LSU_INT_STORE). Other categories fall back to None (compute() handles gracefully or faults).

3. **No multi-completion testing:** Tests verify single completions. Multiple FUs completing simultaneously is architecturally supported but not explicitly tested.

4. **CallerIfcCL not connected:** fu_complete and fu_or_lsq_done_idx CallerIfcCL ports are declared but not connected to a receiver in tests. The @update_once fires the calls, but without a receiver the calls are no-ops.

---

## 7. Cross-Block Dependencies

| Consumer Round | Consumer Block | Interface Used | Notes |
|----------------|----------------|----------------|-------|
| Round 5 (ReadOperand) | ReadOperand | `fu_operand_<cluster>` CalleeIfcCL | ReadOperand dereferences instList_idx, passes Instruction object + operands |
| Round 6 (WriteBack) | WriteBack | `fu_complete` CallerIfcCL (FUCompleteBundle) | WriteBack CAMs seqnum, writes PhysRegFile, signals IQ |
| Round 8 (IQ) | IQ | `getUnit_<cluster>`, `freeFU_<cluster>` CalleeIfcCL | IQ allocates FUs at issue time |
| Round 8 (IQ) | IQ | `fu_or_lsq_done_idx` CallerIfcCL | IQ releases instList entry on done signal |
| Round 10 (IEWControl) | IEWControl | `fu_drained` CalleeIfcCL | Drain status for context switches |

---

## 8. Round 3 Sign-Off

- ✅ All 12 grilling decisions implemented
- ✅ pyisa gaps fixed (ExtractedResult, VEC_* extractors, trap_* removal)
- ✅ 5-cluster FUPoolCL with shift-register pipelines
- ✅ Real pyisa ADD instruction end-to-end test passing
- ✅ 28 tests pass
- ✅ cl_checker --fv-strict: 0 errors
- ✅ ADR 0014 created (completion FIFO in WriteBack)
- ✅ LMUL requirements file written
- ✅ No regression in PhysRegFile (27) / Scoreboard (28) tests

**Round 3 COMPLETE.** Ready to proceed to Round 4 (MemDepUnit).

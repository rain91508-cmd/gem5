# Round 5 Review — ReadOperand CL Component

> **Spec:** [ReadOperand_Block_Spec.md](../../../docs/block_spec_cl/ReadOperand_Block_Spec.md)
> **Implementation:** [read_operand_cl.py](../../../pymtl3/o3/read_operand_cl.py)
> **Tests:** [o3-block-tests/ReadOperand/](../../../pymtl3/o3-block-tests/ReadOperand/) — 16 tests, all passing
> **cl_checker:** `python -m cl_checker --fv-strict o3/read_operand_cl.py` → **0 errors, 3 warnings** (advisory R32)

---

## 1. Spec Coverage

| Spec Section | Implementation | Tests | Status |
|--------------|----------------|-------|--------|
| §1.1 fromIQ | Per-slot CalleeIfcCL `fromIQ_<slot>(inst, fu_idx, squashed, inst_list_idx)` | TestFromIQ (3 tests) | ✅ |
| §1.2 rf_read | `rf_read` CallerIfcCL port (declared; PhysRegFile connection in IEW parent) | TestInterfaces | ✅ |
| §1.3 fu_operand | Per-cluster CallerIfcCL `fu_operand_<cluster>(FUOperandReq)` | TestClusterRouting (3 tests) | ✅ |
| §1.5 ro_inst_issued | `ro_inst_issued` CallerIfcCL (seqnum, short_circuit) | TestInterfaces | ✅ |
| §3.1 Operand read pipeline | @update_once: reads operands, packages FUOperandReq, routes to cluster | TestProcessing (3 tests) | ✅ |
| §3.1 Squashed bypass | Squashed instructions still processed (forwarded to FUPool) | TestSquashedBypass | ✅ |
| §6 Reset | @update_ff reset clears all pending_fromIQ | TestReset (2 tests) | ✅ |

---

## 2. Simplifications (TODO)

- RF_READ_LATENCY=0 (combinational read, no operand_buf latching)
- MaxThreads=1 (skip per-thread drain)
- Skip CSR read port (not needed for basic IntAlu ops)
- Skip predicate cache and pre-exec fault detection
- Skip ic_squash handling
- Skip lsq_execute_req (defer to LSQ round)
- CallerIfcCL calls guarded with try/except (test mode without connected receivers)

---

## 3. Round 5 Sign-Off

- ✅ 16 tests pass
- ✅ cl_checker --fv-strict: 0 errors
- ✅ No regression (129 total tests across 5 blocks)

**Round 5 COMPLETE.** Ready to proceed to Round 6 (WriteBack).

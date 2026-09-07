# ADR 0025: WriteBack No-CAM (Interface Enrichment via WBInfo Bundle)

> **Status:** Accepted
> **Date:** 2026-07-08
> **Relationship:** Deviates from WriteBack_Block_Spec.md §2.1 (In-flight tracking table CAM)
> **Related:** [ADR 0009 — FUPool completion routing via WriteBack](0009-fupool-completion-via-writeback.md), [ADR 0014 — Completion overflow FIFO in WriteBack](0014-completion-fifo-in-writeback.md), [CONTEXT.md — In-flight tracking (no-CAM), WBInfo bundle](../CONTEXT.md)

## Context

The WriteBack spec §2.1 specifies an 80-entry in-flight tracking table CAM (depth ≤ IssueWidth × maxLatency = 4 × 20 = 80), keyed by `seqnum`, holding 17 per-instruction fields: `seqnum, dest_phys_reg, dest_count, thread, flags, issued, executed, pending_wb, isSquashed, squashed_from_fu, pinned_writes_remaining, op_latency, fault_detect, fault_type, branch_taken, branch_mispredict, branch_info`. The CAM's stated purposes are: (1) match completions to dest_phys_reg, (2) track instruction lifecycle, (3) carry op_latency for multi-cycle drain accounting, (4) hold branch metadata for forwarding, (5) hold fault info for forwarding, (6) track pinned_writes_remaining, (7) handle squash filtering, (8) detect drain condition, (9) filter writeback (skip already-written entries).

During the WriteBack/ReadOperand debt pay-down grilling session (2026-07-08), the user observed that the Instruction object (per pyisa ADR 0002) already carries decode-scope metadata (`destRegSpecs`, `csr_num`, `op_class`, `op_latency`), and FUPool/LSQ already produce result data + branch/fault info on the completion interface. This means the CAM would **duplicate** metadata that is already available at the completion point — the CAM exists in gem5's C++ model only because gem5's DynInst pointer lifecycle is uncertain at completion time, forcing WriteBack to cache everything it needs.

The user refined the design: "instead of holding an instruction object reference, the read operand should read necessary info and pass it to Fu or LSQ. So there's no worry of instruction object removed." This led to the WBInfo bundle — ReadOperand extracts decode-scope info from the Instruction object at Phase A and passes it as structured data alongside the object on `fu_operand`/`lsq_execute_req`. FUPool/LSQ forward WBInfo on `fu_complete`/`lsq_execute_resp`. WriteBack receives WBInfo on completions — no CAM, no Instruction object dependency.

## Decision

**Eliminate the in-flight tracking CAM (spec §2.1). Replace with interface enrichment (WBInfo bundle on completions) + a per-thread in-flight counter for drain detection.**

### Interface enrichment (WBInfo bundle — minimal)

A new `WBInfo` dataclass carries ONLY the decode-scope fields WriteBack needs that are NOT already on FUCompleteBundle, extracted by ReadOperand at Phase A:

```python
@dataclass
class WBInfo:
    tid: int                          # per-thread counter decrement, squash boundary lookup
    dest_phys_reg: List[int]          # MaxDestRegs entries — for rf_write, sb_setReg, wb_rob_update
    flags: int                        # IsControl, IsCall, IsReturn, IsMemRef, etc. — routing, ROB update
    csr_num: int                      # valid when csr_write_valid
    csr_write_valid: bool             # CSR writeback gating
```

Fields NOT in WBInfo (already on FUCompleteBundle or eliminated):
- `seqnum`, `dest_count`, `inst_list_idx` — already on FUCompleteBundle
- `op_latency` — replaced by `decr_wb_outstanding` bit on each completion (computed by FUPool at completion as `op_latency > 1`; LSQ and direct_complete always set it to 0)
- `initial_pinned` — eliminated per ADR 0006 D6 (single-cycle multi-dest writeback, no pin tracking)

WBInfo is added to:
- `fu_operand` bundle (ReadOperand → FUPool): carries WBInfo alongside Instruction object + operands
- `lsq_execute_req` bundle (ReadOperand → LSQ): same
- `FUCompleteBundle` (FUPool → WriteBack): FUPool latches WBInfo at compute-latch, forwards on completion (adds `decr_wb_outstanding` bit computed from op_latency)
- `lsq_execute_resp` bundle (LSQ → WriteBack): LSQ forwards WBInfo on completion (`decr_wb_outstanding` always 0 — memory ops don't affect wbOutstanding)
- `direct_complete` bundle (ReadOperand → WriteBack): carries WBInfo + {seqnum, dest_count, inst_list_idx, result_data, decr_wb_outstanding=0} since it bypasses FUCompleteBundle

FUPool still receives the Instruction object (needed for `inst.compute(operands)` per pyisa ADR 0002), but WriteBack does NOT — WriteBack only needs WBInfo.

### Per-thread in-flight counter (drain detection)

WriteBack maintains `state_in_flight_count[MaxThreads]` (per-thread counter). `ro_inst_issued` carries only `{seqnum, tid}` — its sole purpose is to increment `state_in_flight_count[tid]` at issue time. The counter is decremented at every completion (`fu_complete`, `lsq_execute_resp`, `direct_complete`). Drain condition: `state_in_flight_count[tid] == 0 && pending_wb_queue.empty()`.

> **Status note (2026-09-07, seqnum-removal plan-set):** `ro_inst_issued` now carries **bare `tid`** — the `seqnum` payload was dropped (DEBT_PAYDOWN_PLAN S1 / seqnum-removal plan-set). The model fires `ro_inst_issued(inst.tid)` and WriteBack's consumer is `def method(tid)`; the per-thread counter increment purpose is unchanged.

`ro_inst_executed` is eliminated as a separate signal — its purpose (mark executed for writeback filter) is implicit in completion arrival. A completion IS the executed signal.

### Squash handling

Squash is detected at completion time by comparing `bundle.seqnum` against `state_squash_boundary[tid]` (per-thread, updated on squash signal from IEW Control). If `seqnum > state_squash_boundary[tid]`, the completion is squashed — WriteBack skips PhysRegFile write + Scoreboard set, but still calls `wakeDependents` (via `wb_wake_seqnum`) so the wakeup chain completes and dependents can decrement `wbOutstanding` (avoids deadlock). This matches the squashed-bypass invariant already in CONTEXT.md.

### Short-circuit completions (direct_complete)

Instructions that short-circuit before Phase B compute (pre-execution faults detected at operand read, predicate-false instructions) use a separate `direct_complete` CallerIfcCL from ReadOperand to WriteBack, carrying `{seqnum, tid, result_data, WBInfo}`. WriteBack processes it identically to `fu_complete`. `ro_inst_issued` is still called (counter increment) so drain detection stays accurate.

## 9-Purpose Avoidability Analysis

All 9 stated purposes of the spec §2.1 CAM are avoidable without the CAM:

| # | CAM Purpose | Avoidable via | Notes |
|---|-------------|---------------|-------|
| 1 | Match completions to `dest_phys_reg` | WBInfo on `fu_complete`/`lsq_execute_resp` | ReadOperand extracts `dest_phys_reg[]` at Phase A; no lookup needed |
| 2 | Track instruction lifecycle (issued/executed/completed) | Completion arrival IS the lifecycle signal | No per-instruction state to track — completion = executed = ready-to-writeback |
| 3 | Carry `op_latency` for multi-cycle drain accounting | `decr_wb_outstanding` bit on each completion | FUPool computes `decr_wb_outstanding = (op_latency > 1)` at completion; LSQ and direct_complete always set 0. IQ's `wbOutstanding` counter is decremented based on this bit, not from CAM-stored `op_latency` |
| 4 | Hold branch metadata for forwarding | Already on `FUCompleteBundle` | `branch_taken`, `branch_mispredict`, `actual_target`, `branch_info` are produced by FUPool at Phase B |
| 5 | Hold fault info for forwarding | Already on `FUCompleteBundle` | `fault_detect`, `fault_type` are produced by `compute()` at Phase B |
| 6 | Track `pinned_writes_remaining` | Avoidable — ADR 0006 D6 single-cycle multi-dest writeback | All dests of one instruction write in the same cycle; no multi-cycle pin tracking needed |
| 7 | Handle squash filtering | `seqnum > state_squash_boundary[tid]` check at completion | Per-thread boundary register, updated on squash signal |
| 8 | Detect drain condition | `state_in_flight_count[tid]` counter | Increment at `ro_inst_issued`, decrement at completion; drain = counter == 0 && queue empty |
| 9 | Filter writeback (skip already-written) | Implicit in completion arrival + squash check | A completion arrives exactly once per instruction; no double-write possible |

## Alternatives Considered

### CAM per spec §2.1 (80-entry, seqnum-keyed)

Implement the 80-entry CAM exactly as specified, with all 17 per-instruction fields. WriteBack CAMs on `seqnum` at every completion to recover `dest_phys_reg` and other metadata.

**Rejected because:**
- **Duplicates metadata already on the completion interface.** `dest_phys_reg`, `op_latency`, branch info, and fault info are all available at the completion point (produced by FUPool/LSQ). The CAM only exists in gem5's C++ model because DynInst pointer lifetime is uncertain — a PyMTL3 CL model doesn't have this constraint.
- **Adds a large associative structure.** 80-entry CAM with 17 fields per entry is a significant hardware cost (and CL modeling complexity) for no functional benefit when the data is already available on the interface.
- **Conflicts with pyisa ADR 0002.** ADR 0002 says the Instruction object carries decode-scope metadata and `compute()` is a method on the object. The CAM model assumes WriteBack needs to cache this metadata separately — but if ReadOperand extracts it into WBInfo at Phase A, the metadata flows through the pipeline alongside the object, arriving at WriteBack on every completion.
- **CAM walk for drain is wasteful.** Walking 80 entries every cycle to check "all drained" is O(80) per thread; a per-thread counter is O(1).

### CAM with reduced fields (minimal CAM)

Keep a small CAM (e.g., seqnum + dest_phys_reg only) to avoid the full 17-field table, but still match completions to dest_phys_reg via CAM lookup.

**Rejected because:**
- Even a minimal CAM is unnecessary if WBInfo carries `dest_phys_reg` on the completion interface.
- Adds CAM lookup latency to the writeback path (must CAM before rf_write) — without the CAM, WriteBack reads `dest_phys_reg` directly from the completion bundle.
- Still has the drain-walk problem (or requires a parallel counter, making the CAM redundant).

## Consequences

### WriteBack changes
- **Delete** the in-flight tracking table CAM (spec §2.1) — not implemented.
- **Add** `state_in_flight_count[MaxThreads]` counter (increment on `ro_inst_issued`, decrement on every completion).
- **Add** `state_squash_boundary[MaxThreads]` register (updated on squash signal from IEW Control).
- **Add** `lsq_execute_resp` CalleeIfcCL consumer (carries WBInfo + result_data).
- **Add** `direct_complete` CalleeIfcCL consumer (short-circuit path from ReadOperand).
- **Enrich** `FUCompleteBundle` with WBInfo fields (or nested WBInfo dataclass).
- **Fix** current bugs: `rf_write((seqnum, data))` → `rf_write((dest_phys_reg, data))`; `sb_setReg(seqnum)` → `sb_setReg(dest_phys_reg)`.
- **Remove** `try/except (TypeError, AttributeError)` blocks (violates project_memory hard constraint).
- `ro_inst_executed` consumer is eliminated (implicit in completion arrival).

### ReadOperand changes
- **Add** WBInfo extraction at Phase A (read decode-scope fields from Instruction object, package into WBInfo).
- **Add** `direct_complete` CallerIfcCL for short-circuit cases (pre-exec fault, predicate-false).
- **Add** `ro_inst_issued` CallerIfcCL producer (carries `{seqnum, tid}` only).

### FUPool changes
- **Add** WBInfo latch at compute-latch (store WBInfo from `fu_operand`, forward on `fu_complete`).
- **Enrich** `fu_operand` CalleeIfcCL signature to accept WBInfo alongside Instruction object + operands.

### LSQ changes
- **Enrich** `lsq_execute_req` CalleeIfcCL to accept WBInfo.
- **Enrich** `lsq_execute_resp` CallerIfcCL to carry WBInfo alongside result_data.

### Spec impact
- WriteBack spec §2.1 (In-flight tracking table CAM) is **superseded** by this ADR.
- WriteBack spec §1.1 (`fu_complete_seqnum` as "CAM key into in-flight table") is **superseded** — `seqnum` is now used only for squash filtering (`seqnum > state_squash_boundary[tid]`), not CAM lookup.
- The pending WB queue (spec §2.2) remains as specified — it buffers completions that exceed WritebackWidth per cycle, separate from the in-flight counter.

### Test impact
- WriteBack tests: replace CAM-based tests with counter-based drain tests; add WBInfo-based writeback tests; add squash-boundary tests; add direct_complete tests.
- ReadOperand tests: add WBInfo extraction tests; add direct_complete producer tests.
- FUPool tests: add WBInfo latch+forward tests.
- LSQ tests: add WBInfo forward tests on `lsq_execute_resp`.

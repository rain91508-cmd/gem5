# ReadOperand CL Block Spec — Review Report

**Spec under review:** `docs/block_spec_cl/ReadOperand_Block_Spec.md`
**Reviewer:** Automated spec review (o3e_3)
**Date:** 2026-06-26
**References checked:** O3_Execution_Spec, CONTEXT.md, ADR 0006, ADR 0007, PhysRegFile_Block_Spec, FUPool_Block_Spec, IQ_Block_Spec, gem5 `src/cpu/o3/iew.cc` (lines 1137–1286), `src/cpu/o3/inst_queue.cc`

---

## Overall Assessment

The ReadOperand spec is **well-structured, architecturally aligned with ADR 0006/0007, and covers most Phase A functionality comprehensively**. The block correctly positions itself as a datapath sibling (not IEW child), owns Phase A only (read operands → package → hand off), and cleanly separates pre-exec fault short-circuit and predicate-false `forwardOldRegs` from the compute/writeback path. The dataclass packaging approach, dual handoff (FUPool for non-memory, LSQ for memory), and WriteBack in-flight tracking interface are all conceptually sound and consistent with the phased execution model.

However, there is **one critical timing/correctness bug** in the operand-read pipeline (rf_read_req/rf_read_data alignment with the `iq_to_exec` pipeline register), **one interface mismatch** with the IQ spec, and several medium/low-severity issues around missing signals, squash code bugs, and monolithic-path handling that must be resolved before implementation.

**Verdict: Major revision required** — the critical timing bug would produce incorrect operand values in hardware/CL simulation.

---

## Issues by Severity

### Critical

#### C1. rf_read_req/rf_read_data not aligned with `iq_to_exec` pipeline — reads wrong register values

**Location:** §1.2 (lines 32–44), §3.1 (lines 142–175), §4.3 (lines 348–366)

**Problem:** The spec drives `rf_read_req_*` combinationally from `iq_issue_*` (the *input* of the `iq_to_exec` pipeline register) in the **Issue cycle**, but then calls `package_operands(fromIssue_inst, rf_read_data)` from `fromIssue[]` (the *output* of the pipeline register) in the **Execute cycle**, `issueToExecuteDelay` cycles later. Since `rf_read_phys_reg[]` is driven combinationally by the current cycle's `iq_issue_*`, by the time the instruction reaches `fromIssue[]` at Execute cycle N+D, `rf_read_data[]` contains values for the instruction entering the pipeline *this* cycle (N+D), not for the instruction emerging at `fromIssue[]` (issued at cycle N). This results in reading the wrong source register values for every instruction.

**Concrete example (RF_READ_LATENCY=0, issueToExecuteDelay=1):**
- Cycle N: `iq_issue_insts[0]` = Inst A (srcRegs = R1, R2). `rf_read_phys_reg[0]` = R1, `rf_read_phys_reg[1]` = R2. `rf_read_data[0..1]` = R1val, R2val. Inst A enters `iq_to_exec`.
- Cycle N+1: `fromIssue[0]` = Inst A. But `iq_issue_insts[0]` = Inst B (srcRegs = R3, R4), so `rf_read_phys_reg[0..1]` = R3, R4 and `rf_read_data[0..1]` = R3val, R4val. `package_operands(A, rf_read_data)` reads R3val/R4val — **wrong operands for Inst A**.

**Root cause:** The read request and read data are tied to issue-slot position on a *cycle-by-cycle* basis, but the instruction travels through a multi-cycle pipeline register. The data returned by PhysRegFile in cycle N+D is not the data requested for Inst A in cycle N — it is data for the newly issued Inst B.

**Fix (choose one):**

**Option A (recommended — simplest HW):** Drive `rf_read_req_*` from `fromIssue[]` (the Execute-cycle pipeline head) instead of from `iq_issue_*` (Issue-cycle input). This moves the entire Phase A read into the Execute cycle:
- RF_READ_LATENCY=0: `rf_read_req` → `rf_read_data` → `package_operands` → handoff all in the same Execute cycle. `operand_buf` is a pure combinational pass-through.
- RF_READ_LATENCY=1: Add a 1-cycle staging buffer between Execute (req) and Execute+1 (data+package+handoff), or extend `iq_to_exec` depth by 1.
- The Issue cycle then does zero RF work — it merely latches `iq_issue_*` into `iq_to_exec`.

This option makes the timing diagram consistent: "Cycle N+D (Execute): fromIssue[] emerges → drive rf_read_req from fromIssue[].srcRegs → rf_read_data returns → package_operands → handoff."

**Option B:** Latch the read data alongside the instruction in `iq_to_exec`. Extend `iq_to_exec_reg` to carry the read data values (one DataWidth per MaxSrcRegs per slot per stage), and capture `rf_read_data` at the Issue cycle (for RF_READ_LATENCY=0) or one cycle later (for RF_READ_LATENCY=1). This makes `iq_to_exec` a combined instruction+operand pipeline. `operand_buf` then becomes unnecessary (the pipeline itself carries operands).

Either fix works. Option A is simpler and matches the "Phase A = Execute-cycle read" mental model; Option B preserves the Issue-cycle read intent but widens the pipeline register significantly.

Regardless of the fix chosen, the §3.1 pseudo-code, §4.2 latency table, and §4.3 timing diagram must be made self-consistent so that (a) the request and data correspond to the same instruction, and (b) the cycle-by-cycle walkthrough in §4.3 is accurate.

---

### High

#### H1. IQ → ReadOperand interface type mismatch (wires vs. CallerIfcCL)

**Location:** ReadOperand §1.1 (lines 19–30), §7 (line 562); IQ_Block_Spec §3.4 (lines 130–137)

**Problem:** ReadOperand §1.1 defines the IQ input as wire signals (`iq_issue_valid[]`, `iq_issue_insts[]`, `iq_issue_fu_idx[]`, `iq_issue_size`), and §7 explicitly states "No callee interface — ReadOperand is a caller-only datapath block... It exposes no CalleeIfcCL — IQ drives `iq_issue_*` as wires."

However, the IQ spec §3.4 defines the interface as a **CallerIfcCL method**:
```
issue_req(valid[IssueWidth]: bool, insts[IssueWidth]: DynInst, size: log2(IssueWidth+1))
issue_req.rdy() → ReadOperand-side flow control
```

These two interface definitions are incompatible — one is wire-based, the other is method-based. The CL modeling conventions for these two approaches differ significantly (buffering, rdy/val handshake, `@update_once` vs `@update_ff` commit).

**Fix:** Reconcile the two specs. Options:
- **Wire-based (recommended for datapath):** Update IQ §3.4 to drive wire signals (`iq_issue_valid[]`, etc.) rather than calling a `issue_req` CalleeIfcCL. This matches the convention already used for `fu_operand` (RO→FUPool) and `lsq_execute_req` (RO→LSQ) which are wire-based, and it avoids method-call overhead on a wide datapath carrying MaxWidth DynInsts.
- **Method-based:** Update ReadOperand to expose a `CalleeIfcCL` `issue_req()` method, add a `pending_issue` Layer-1 buffer, and commit in `@update_ff`. This adds latency (issue visible next cycle).

Also note: the IQ spec uses `IssueWidth` while ReadOperand uses `MaxWidth` for the same parameter. These must be unified (pick one name, use consistently).

#### H2. `srcRegClass[]` not listed in the `iq_issue_insts[]` payload

**Location:** §1.1 line 26, §3.1 line 155

**Problem:** The §1.1 signal table describes `iq_issue_insts[]` as carrying "phys src/dest regs, op_class, category, flags..." but does **not** list `srcRegClass[MaxSrcRegs]` (the register class per source operand). However, §3.1 pseudo-code line 155 drives `rf_read_reg_class[slot*MaxSrcRegs + s] = iq_issue_insts[slot].srcRegClass[s]`, and the PhysRegFile requires `classValue()` to select the correct SRAM array (Int/Float/Vec/...). The register class is essential information that must be carried from IQ to ReadOperand — without it, ReadOperand cannot route reads to the correct per-class PhysRegFile SRAM.

Note: `srcRegClass` can be derived from the `PhysRegId.classValue()` if the source registers are carried as full `PhysRegId` structs (with `classValue()` + `index()`), but the spec should state this explicitly rather than assuming it.

**Fix:** Either (a) add `srcRegClass[MaxSrcRegs]` (or state that `srcRegs[]` entries carry the full PhysRegId with classValue) to the `iq_issue_insts[]` payload description in §1.1, or (b) state that ReadOperand extracts class from `srcRegs[s].classValue()`.

#### H3. Monolithic fallback flag missing from `fu_operand` interface

**Location:** §1.3 (lines 46–59), §3.1 (line 190); FUPool §2.4 (line 240)

**Problem:** §3.1 line 190 states that incompatible categories (CSR, SYSTEM_*, LSU_ATOMIC, etc.) "still flow through ReadOperand for operand read, but ReadOperand hands them to FUPool/LSQ with a `monolithic` flag indicating FUPool should call `inst.execute(xc)` rather than the pyisa dispatch table." The FUPool spec §2.4 line 240 also references this: "Incompatible categories... hand off with a `monolithic` flag; FUPool calls `inst.execute(xc)`."

However, the `fu_operand` signal table in §1.3 does **not** include a `monolithic` or `is_monolithic` signal. There is no way for FUPool to distinguish a phased-compatible instruction from a monolithic-fallback instruction on the `fu_operand` interface. Additionally, the monolithic path requires passing the actual `DynInst` (or `xc`/`inst` reference) to FUPool for `inst.execute(xc)`, but `fu_operand` only carries `op_class`, `seqnum`, `dest_count`, `fu_idx`, and `fu_operand_data[]` — not the DynInst itself.

**Fix:** Add to the §1.3 signal table:
- `fu_is_monolithic[MaxWidth]` (1 bit): 1 = this slot is a monolithic-fallback instruction (FUPool calls `inst.execute(xc)` instead of pyisa dispatch)
- A mechanism for passing the DynInst or equivalent context for monolithic execution. Options:
  - Carry `inst` (DynInstWidth) in the `fu_operand` bundle, or
  - Have FUPool look up the instruction by seqnum from a local CAM/table (adds state to FUPool), or
  - State explicitly that monolithic instructions are handled by a separate path (not via FUPool) and remove them from ReadOperand's FUPool handoff.

The simplest fix: add `fu_is_monolithic[MaxWidth]` and carry the DynInst in a `fu_inst[MaxWidth]` field (DynInstWidth), matching how `lsq_execute_inst[MaxWidth]` is already passed to LSQ (§1.4 line 69).

---

### Medium

#### M1. `tid` variable scoping bug in squash pseudo-code

**Location:** §3.6 (lines 317–320)

**Problem:** The `@update_ff` squash loop iterates `for stage in 0..issueToExecuteDelay` and `for slot in 0..MaxWidth-1`, then compares `iq_to_exec_reg[stage][slot].seqNum > ic_squash_seqnum[tid]`. The variable `tid` is not defined in this scope — the outer loop iterates `tid` (from the combinational part lines 307–308) but the `@update_ff` loop does not. This is a copy-paste bug from the combinational section.

**Fix:** Add thread iteration to the `@update_ff` loop, or read `tid` from the pipeline stage entry (i.e., `iq_to_exec_reg[stage][slot].tid`):
```
for stage in 0..issueToExecuteDelay:
    for slot in 0..MaxWidth-1:
        for tid in 0..MaxThreads-1:
            if ic_squash_valid[tid] and iq_to_exec_reg[stage][slot].tid == tid:
                if iq_to_exec_reg[stage][slot].seqNum > ic_squash_seqnum[tid]:
                    iq_to_exec_valid_reg[stage][slot] <<= 0
```

#### M2. `readySrcIdx[]` not explicitly handled or checked

**Location:** §1.1, §3.1; O3_Execution_Spec §2.1 (line 116)

**Problem:** The DynInst entering execution carries `readySrcIdx[]` (source readiness bits from Rename's Scoreboard query), per O3_Execution_Spec §2.1. The IQ should only issue instructions whose sources are all ready, guaranteeing that ReadOperand reads valid data. ReadOperand §1.2 note (line 44) correctly explains that no value-bypass is needed because the `iq_to_exec` delay ensures the registered write is visible. However, the spec:
1. Does not explicitly state the invariant that IQ guarantees all sources are ready before issue.
2. Does not mention what happens if a source is *not* ready (e.g., if a mispeculated issue occurs due to a wakeup race).
3. Does not carry `readySrcIdx[]` in the `iq_issue_insts[]` payload (which is fine if it's not needed, but the assumption should be documented).

In gem5, the IQ's internal shadow scoreboard ensures sources are ready before select/issue. The CL model should explicitly state this invariant: "IQ guarantees `src_ready[s] == 1` for all issued instructions (per IQ_Block_Spec); ReadOperand does not check readiness and unconditionally reads all MaxSrcRegs source operands for every issued instruction."

**Fix:** Add a brief note in §1.1 or §3.1 stating the IQ readiness guarantee, so the invariant is clear to implementors.

#### M3. NOP / no-dest instruction handling not specified

**Location:** §3 (all)

**Problem:** O3_Execution_Spec §3.1 line 233 states: `if decoded.IsNop → bypass IQ/LSQ, mark complete immediately`. However, it's ambiguous whether NOPs (a) are handled by Dispatch and never reach IQ/ReadOperand, or (b) flow through IQ as `No_OpClass`/`NoNeedFU` and reach ReadOperand.

If NOPs reach ReadOperand, they should: not read operands, not assert `fu_operand_valid`/`lsq_execute_req_valid`, and signal `ro_inst_issued_short_circuit=1` to WriteBack (like pre-exec-fault/predicate-false). The spec does not address this.

The IQ spec §3.4 mentions `NoNeedFU` ("Not generated by FUPool; IQ detects `opClass == No_OpClass` BEFORE calling getUnit and skips allocation entirely"), confirming NOPs/no-opclass instructions reach IQ issue. They will arrive at ReadOperand with no FU allocated.

**Fix:** Add a short subsection or explicit handling in §3.1/§3.4 for instructions with no FU / NOPs: drive `ro_inst_issued_valid=1`, `ro_inst_issued_short_circuit=1`, suppress `fu_operand_valid` and `lsq_execute_req_valid`. This can be as simple as an additional early-exit check before the FUPool/LSQ handoff (similar to §3.2/§3.3).

#### M4. Memory instruction with pre-exec fault — predicate-false override inconsistency

**Location:** §3.2 (lines 192–214), §3.3 (lines 216–238)

**Problem:** §3.2 correctly states that non-memory instructions with pre-exec faults short-circuit (skip FUPool/LSQ). §3.3 states predicate-false handling applies to **both** memory and non-memory instructions (unconditionally). This matches gem5 `iew.cc:1242` which short-circuits stores with fault OR !predicate OR !SC.

However, §3.2 says "memory instructions with a pre-exec fault route through the LSQ (Phase B2), which handles the fault in its async writeback path." But the §3.5 `lsq_handoff()` pseudo-code calls `pre_exec_fault_short_circuit(slot)` first (line 278), which for memory+fault returns `False` (correct, proceeds), then `predicate_false_handling(slot)` (line 279), which for memory+predicate-false returns `True` (correct, short-circuits). So memory instructions with pre-exec fault DO reach LSQ — good.

But §3.5 line 285-288 unconditionally sets `lsq_execute_base_data` and `lsq_execute_store_data` from `operand_buf[slot]`. If a memory instruction has a pre-exec fault, does ReadOperand still drive base_data/store_data? The operand read still happens (since pre-exec fault doesn't prevent rf_read_req), so data is available. But driving potentially garbage register values to LSQ for a faulted instruction may cause issues if LSQ attempts to compute EA from garbage. In gem5, the fault is checked in `ldstQueue.executeLoad/executeStore` which handles it. This is probably fine but should be clarified: a pre-exec-faulted memory instruction's operand data may be don't-care; LSQ must detect the fault before using the operands.

**Fix:** Add a note in §3.5 clarifying that for memory instructions with pre-exec faults, `lsq_execute_base_data`/`lsq_execute_store_data` are don't-care and LSQ is responsible for fault detection (matching gem5 where executeLoad/executeStore receives the faulted inst and handles it).

#### M5. Cross-class store data width not addressed

**Location:** §1.4 (lines 69–72); O3_Execution_Spec §4.1 (line 414)

**Problem:** `LsuFloatStoreOperands` has "1 int + 1 float src" per O3_Execution_Spec §4.1 (base address = IntReg, store data = FloatReg). The ReadOperand spec §1.4 defines `lsq_execute_store_data[MaxWidth]` as a single `DataWidth` field. PhysRegFile returns values in per-class widths (IntDataWidth=64, FltDataWidth=64, VecDataWidth=512–2048, VecPredDataWidth=256–512). For float stores, store data comes from FloatRegFile (FltDataWidth=64); for vector stores, it comes from VecRegFile (wider).

The spec uses `DataWidth` ambiguously — it should be `MaxDataWidth` (widest across all classes, matching PhysRegFile §7) to accommodate vector/FP store data without truncation. This also applies to `fu_operand_data[MaxSrcRegs]` which may carry float/vec source values.

**Fix:** Change `DataWidth` to `MaxDataWidth` for `fu_operand_data`, `lsq_execute_base_data`, `lsq_execute_store_data`, and `rf_read_data` to explicitly indicate these are wide buses carrying the maximum register data width. PhysRegFile already defines `MaxDataWidth` (§7 line 377).

---

### Low

#### L1. rf_read_ready backpressure stall mechanism not specified

**Location:** §1.2 (line 41), §3.1 (line 156)

**Problem:** The spec mentions `rf_read_ready` (backpressure signal, default tied to 1) and says "if deasserted, stall the slot (do not advance iq_to_exec)" but does not describe how single-slot stalling works in a pipeline register. A pipeline register with per-slot stall requires either (a) per-slot valid bits with bubble insertion/advance hold logic, or (b) a full pipeline stall (all slots) when any slot is blocked. Since `rf_read_ready` defaults to 1 (structural prevention ensures port oversubscription never occurs per §6.1), this is a safety-net only.

**Fix:** Since `rf_read_ready` is optional and defaults to 1, either:
- Remove it from the interface (keep it as an implementation note), or
- Specify that `rf_read_ready` deasserts the ENTIRE `iq_to_exec` advance (global stall, not per-slot) when any read port is oversubscribed. Add a note that structural prevention (§6.1 constraint) makes this a fatal-error safety net that should never trigger in correct operation.

#### L2. `rf_read_reg_class[]` flat-indexed but per-class port budgeting needed

**Location:** §1.2 (lines 38–40), §6.1 (line 546)

**Problem:** `rf_read_req_valid/phys_reg/reg_class` are flat-indexed as `[MaxWidth × MaxSrcRegs]`. The PhysRegFile has per-class read port budgets (`ReadPorts[class]`, PhysRegFile §7). The spec's §6.1 validation constraint says `NumPhysRegFileReadPorts >= MaxWidth * MaxSrcRegs` per-class, which is correct. However, with multi-class instructions (e.g., float load reads IntReg for base address), the per-class port count must account for worst-case mix, not just MaxWidth×MaxSrcRegs. This is a minor point since typical MaxWidth=4, MaxSrcRegs=3 designs provision 8+ Int and 4+ Float read ports.

**Fix:** This is already captured by the §6.1 constraint; no action needed. The reviewer notes it for awareness.

#### L3. `operand_buf` purpose slightly ambiguous with corrected timing

**Location:** §2.2 (lines 113–121), §7 (line 557)

**Problem:** Once C1 is fixed (rf_read at Execute cycle from `fromIssue[]`), the `operand_buf` becomes primarily useful for the RF_READ_LATENCY=1 case (latch read data for one cycle). For RF_READ_LATENCY=0, it's a combinational pass-through. The spec's current description (written before the timing fix) says it "bridges the Phase A read (Issue cycle) and the Phase B/B2 handoff (Execute cycle)" — which would be inaccurate if C1 is fixed by moving read to Execute cycle.

**Fix:** After C1 fix, update §2.2 to reflect that `operand_buf` stages read data when RF_READ_LATENCY=1, or is absorbed into combinational logic when RF_READ_LATENCY=0. If Option B (carry operands in iq_to_exec) is chosen for C1, `operand_buf` is removed entirely.

#### L4. Redundant / slightly confusing dual-timing description in §4.2

**Location:** §4.2 (lines 337–345)

**Problem:** The §4.2 table says for RF_READ_LATENCY=0, issueToExecuteDelay=1: "rf_read_req and rf_read_data in the same Issue cycle; operands packaged and latched into iq_to_exec; handoff at Execute (N+1)." But §2.1 `iq_to_exec` pipeline carries DynInstWidth, not packaged operands (that's what `operand_buf` is for). This creates confusion about what's "latched into iq_to_exec." After C1 is fixed, this row should be updated.

**Fix:** Update §4.2 table entries to be consistent with the C1 fix (whichever option is chosen).

#### L5. `fu_fu_idx` correlation between IQ allocation and Execute handoff

**Location:** §1.1 (line 27), §1.3 (line 57)

**Problem:** The `fu_idx` is allocated by IQ at Issue cycle (N) and carried through `iq_to_exec_fu_idx_reg` to Execute cycle (N+D), where it's passed to FUPool via `fu_fu_idx`. FUPool uses it to correlate the Execute-time compute request with the Issue-time `getUnit` allocation. For non-pipelined multi-cycle FUs, the FU was marked busy at N+1 (allocation commit), and the counter/shift-register must be loaded at N+D+1 (compute-latch commit). This correlation is correct but fragile if there's any chance of the FU being freed/reallocated between N and N+D. The spec should note that FUs allocated to in-flight (issued-but-not-yet-compute-latched) instructions remain busy and cannot be reallocated until either the compute-latch occurs or a squash invalidates the instruction.

Looking at FUPool spec §3.1, `unitBusy[fu]` is set at allocation commit (edge N→N+1) and only cleared at completion (non-pipelined self-clear) or freeFU (pipelined) or squash. For non-pipelined FUs, `unitBusy` stays set until completion, so the `fu_idx` correlation is safe. For pipelined FUs, `freeFU` is called at issue (per IQ §3.5 line 146), which frees `unitBusy` at end of cycle N — meaning the FU CAN be reallocated at N+1 while the previous instruction is still in `iq_to_exec`. This is intentional for pipelined FUs (back-to-back issue), but FUPool needs to track multiple in-flight ops per FU via the shift-register pipeline (FUPool §2.5.2), not just a single completionSeqNum. This is already handled by FUPool's shift-register design. No fix needed in ReadOperand, but a cross-reference note could prevent confusion.

**Fix:** Add a note in §1.3: "`fu_fu_idx` is carried through from IQ allocation (§1.1). For pipelined FUs, the FU may be reallocated before this instruction reaches Execute; FUPool matches the compute request to its shift-register pipeline via seqNum (not fu_idx alone), per FUPool_Block_Spec §2.5.2."

---

## Criteria-by-Criteria Summary

### 1. Coverage — **Good (with gaps)**

| Requirement | Status | Notes |
|-------------|--------|-------|
| IQ interface (issued insts with renamedSrcIdx[]) | ✅ Covered | §1.1 — but see H1 (interface type mismatch) and H2 (srcRegClass) |
| PhysRegFile read ports | ✅ Covered | §1.2 — but see C1 (critical timing alignment bug) |
| Operand dataclass packaging | ✅ Covered | §3.1 table is comprehensive (covers all phased categories from O3_Execution_Spec §4.1) |
| Immediate handling (RI-type) | ✅ Covered | §3.1 IntAluRIOperands, BranchOperands |
| PC/NPC handling (branches/jumps) | ✅ Covered | §3.1 LuiAuipcOperands, BranchOperands, JUMP_* |
| fu_operand_data[MaxSrcRegs] to FUPool | ✅ Covered | §1.3, matches ADR 0006 and FUPool §1.1 |
| Bypass handling (forwardOldRegs/predicate-false) | ✅ Covered | §3.3; no value-bypass (§1.2 note, correct per CONTEXT.md) |
| readySrcIdx[] / source readiness guarantee | ⚠️ Mentioned implicitly | §1.2 note covers value-bypass but doesn't state IQ readiness invariant explicitly (see M2) |
| NOP handling | ❌ Missing | See M3 |
| Monolithic flag on fu_operand interface | ❌ Missing | See H3 |

### 2. Correctness — **Critical bug present**

| Concern | Status | Notes |
|---------|--------|-------|
| Operand read at Phase A time | ⚠️ Timing bug | rf_read_req driven at Issue cycle but data used at Execute cycle — C1 |
| Uses renamedSrcIdx[] for PhysRegFile reads | ✅ Correct | §1.2, §3.1 |
| Packages operands by category | ✅ Correct | §3.1 table is accurate |
| Routes to FUPool/LSQ by opClass/category | ✅ Correct | §3.4/§3.5 split by is_memref is correct |
| Pre-exec fault short-circuit | ✅ Correct logic | §3.2 condition (fault + !is_memref) matches gem5 semantics |
| Predicate-false forwardOldRegs | ✅ Correct logic | §3.3 unconditional application matches gem5 iew.cc:1267-1268, with SC exception correctly noted |
| Squash invalidation | ⚠️ Code bug | `tid` scoping error — M1 |

### 3. Consistency — **Mostly good, 2 interface mismatches**

| Requirement | Status | Notes |
|-------------|--------|-------|
| Owns Phase A only (no compute/writeback) | ✅ Consistent | Per ADR 0006 — no PhysRegFile write ports, no compute logic |
| Datapath sibling of IEW | ✅ Consistent | Per ADR 0007 — preamble, §1.6, §7 all consistent |
| Output fu_operand_data[MaxSrcRegs] to FUPool | ✅ Consistent | §1.3 matches FUPool §1.1 signal names/widths |
| No PhysRegFile write ports | ✅ Consistent | Explicitly stated in preamble and §1.2 |
| IQ interface consistency | ❌ Mismatch | Wires (RO spec) vs. CallerIfcCL method (IQ spec) — H1 |
| Monolithic path flag | ❌ Missing | Both RO and FUPool specs reference it but neither defines the signal — H3 |
| ADR 0009 completion routing (FUPool→WB, not through RO) | ✅ Consistent | §1.3 note line 59, §5.1 all correctly show ReadOperand off the completion path |
| 5-cluster model (ADR 0008) | ✅ Consistent | ReadOperand doesn't need to know about clusters; fu_op_class + fu_fu_idx routing is FUPool's responsibility |

### 4. HW-friendliness — **Good**

| Concern | Status | Notes |
|---------|--------|-------|
| Operand selection muxing | ✅ Clean | `package_operands` category selection is a simple category→source-mapping MUX, no complex logic |
| Dataclass packaging | ✅ HW-friendly | Typed dataclasses are CL sugar; underlying interface is flat `fu_operand_data[MaxSrcRegs]` array — maps directly to a wide wire bus |
| Read port arbitration | ✅ Structural prevention | §6.1 validation constraint ensures port budgets; optional `rf_read_ready` as safety net |
| Pipeline register management | ⚠️ Needs C1 fix | After C1 fix, pipeline/operand-buffer structure is straightforward |
| Per-slot squash gating | ✅ Clean | Combinational gating of handoff signals is standard practice |
| No FSMs | ✅ Datapath-only | No complex control FSMs; all combinational logic + pipeline registers |

### 5. Conciseness — **Excellent**

| Concern | Status | Notes |
|---------|--------|-------|
| Clear structure | ✅ Yes | Interfaces → Data Structures → Functionalities → Timing → Data Flows → Parameters → CL Conventions |
| No legacy functions | ✅ Yes | No dead code paths from gem5 C++ (e.g., no `FUCompletion` event queue artifacts) |
| No change history | ✅ Yes | Spec is forward-looking; no revision history embedded |
| Appropriate cross-references | ✅ Yes | Pointers to ADRs, related block specs, and gem5 line numbers |
| Pseudo-code readable | ✅ Yes | §3 pseudo-code is clear and maps to CL constructs |
| Slightly redundant sections | ⚠️ Minor | Some timing descriptions in §4.2/§4.3 repeat information from §1.2/§3.1, but acceptable for a spec |

---

## Recommended Fix Priority

1. **Fix C1** (critical timing alignment) — choose Option A (read at Execute cycle) or Option B (carry operands in iq_to_exec), update §1.2, §3.1, §4.2, §4.3 accordingly.
2. **Fix H1** (IQ interface type mismatch) — reconcile with IQ spec (wire-based recommended for datapath).
3. **Fix H2** (srcRegClass in payload) — add to signal table or clarify PhysRegId carries classValue.
4. **Fix H3** (monolithic flag) — add `fu_is_monolithic[]` and DynInst pass-through, or define alternative monolithic path.
5. **Fix M1** (squash tid scoping bug).
6. **Address M2–M5** (readiness invariant note, NOP handling, faulted-mem-operand note, MaxDataWidth).
7. **Address L1–L5** (backpressure stall, operand_buf wording, cross-reference notes).

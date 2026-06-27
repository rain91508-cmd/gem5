# ReadOperand Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (datapath):** [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md)
> **Sibling specs (shared):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** none (leaf datapath block)
> **Architectural ADRs:** [ADR 0006 — FUPool owns Phase B compute](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), [ADR 0007 — IEW control/datapath split](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), [ADR 0009 — FUPool completion via WriteBack](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (Phase A logic extracted from `executeInsts()`, iew.cc:1265-1273)

ReadOperand is the **Phase A owner** of the O3 execution datapath. It receives issued instructions from the IQ (registered through the `iq_to_exec` pipeline register), reads source operand values from the PhysRegFile, packages them into typed `Operands` dataclasses (see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3), performs the pre-execution fault short-circuit and predicate-false `forwardOldRegs` handling that used to live in IEW `executeInsts()` (iew.cc:1265-1273), and hands the packaged operands off to the FUPool (Phase B) for compute and to the LSQ (Phase B2) for memory access. Per ADR 0006, FUPool owns Phase B; per ADR 0007, ReadOperand is a datapath sibling of FUPool/LSQ/WriteBack (a child of the O3 Execution block, **not** a child of IEW). ReadOperand owns Phase A only — it has no compute logic and no PhysRegFile write port.

---

## 1. Interfaces and Signals

ReadOperand is a **datapath block** with five producer/consumer interfaces plus one control input from IEW Control. It makes `CallerIfcCL` calls into PhysRegFile (read) and produces valid/data wires toward FUPool, LSQ, and WriteBack. The `iq_to_exec` pipeline register (depth `issueToExecuteDelay`) is owned and advanced by ReadOperand.

### 1.1 IQ → ReadOperand: `iq_to_exec` (Registered, `issueToExecuteDelay` cycles)

Carries issued instructions from the IQ. The IQ performs wakeup→select→FU-alloc internally (see [IQ_Block_Spec.md](IQ_Block_Spec.md) §3) and produces `iq_issue_*`; ReadOperand latches these into the `iq_to_exec` pipeline register and advances the register in `@update_ff`. The `fu_idx` allocated by the IQ is carried alongside the instruction so FUPool can correlate the handoff.

| Signal | Width | Description |
|--------|-------|-------------|
| `iq_issue_valid[MaxWidth]` | MaxWidth | Per-slot issue valid (Issue cycle, combinational from IQ) |
| `iq_issue_insts[MaxWidth]` | DynInstWidth each | Issued instructions: seqNum, tid, pc, phys src/dest regs, op_class, category, flags (IsLoad/IsStore/IsAtomic/IsStoreConditional/IsBarrier/IsNop), predicate ref, fault |
| `iq_issue_fu_idx[MaxWidth]` | FUIdxWidth each | FU index allocated by the IQ (correlates the FUPool handoff) |
| `iq_issue_size` | log2(MaxWidth+1) | Number of issued instructions (derivable from `popcount(iq_issue_valid[])`) |

> The `iq_to_exec` pipeline register is the Phase A carrier. Its input is `iq_issue_*` (Issue cycle); its output is `fromIssue[]` (Execute cycle, `issueToExecuteDelay` later). Phase A `rf_read_req` is asserted combinationally from the register input in the Issue cycle; operand packaging and Phase B/B2 handoff happen combinationally from the register output in the Execute cycle (see §3.1, §4).

### 1.2 ReadOperand → PhysRegFile: `rf_read` (Combinational, Issue cycle)

ReadOperand is the **consumer** of PhysRegFile read ports. Per [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §1, reads are combinational `CalleeIfcCL` `readReg()` calls indexed by physical register ID. ReadOperand drives one read request per source operand per issued slot. The PhysRegFile is the producer of `rf_read_data`; ReadOperand is the consumer.

| Signal / Method | Width | Direction | Description |
|------------------|-------|-----------|-------------|
| `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) | RO → PRF | Per-source-operand read request valid (Issue cycle, registered via `iq_to_exec` input) |
| `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | RO → PRF | Physical source register per operand (from issued inst's `srcRegs[]`) |
| `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | RO → PRF | Register class (Int/Float/Vec/...) — routes to the correct sub-file read port |
| `rf_read_ready` | 1 | PRF → RO | Read-port backpressure (stalls Phase A when deasserted; default tied to 1 — see PhysRegFile §1) |
| `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × DataWidth | PRF → RO | Source data, available `RF_READ_LATENCY` cycles after request (0 = same cycle, 1 = next cycle) |

> **No value-bypass from PhysRegFile.** Same-cycle producer→dependent wakeup is via the Scoreboard's readiness-bypass (see [CONTEXT.md](../changes/o3_execute/CONTEXT.md)); PhysRegFile writes are registered and visible only next cycle. A dependent issued in cycle N reads PhysRegFile in cycle N+1 (via the `iq_to_exec` register), by which time the registered write has committed — so no value-bypass is required for correctness. This invariant is preserved unchanged from the monolithic IEW spec (former §1.3).

### 1.3 ReadOperand → FUPool: `fu_operand` (Combinational, Execute cycle)

ReadOperand is the **producer** of operand data + metadata for Phase B compute; FUPool is the **consumer** (per ADR 0006). These are the new interfaces introduced by the round-2 split (see [0002-o3-execute-round2-resolutions.md](../changes/o3_execute/0002-o3-execute-round2-resolutions.md) §"Cross-Block Interface Changes"). One set of signals per Execute-slot; only slots that pass the Phase A gate (not squashed, not pre-exec-faulted, not predicate-false — see §3.2, §3.3) assert `fu_operand_valid`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_operand_valid[MaxWidth]` | MaxWidth | RO → FUPool | Per-slot Phase B handoff valid (Execute cycle). Asserted only for non-memory, non-faulted, predicate-true phased-compatible instructions |
| `fu_operand_data[MaxWidth][MaxSrcRegs]` | MaxWidth × MaxSrcRegs × DataWidth | RO → FUPool | Packaged source operand values (arrayed per MaxSrcRegs). FUPool indexes by the op's actual source count |
| `fu_op_class[MaxWidth]` | OpClassWidth | RO → FUPool | Instruction opClass — indexes FUPool's pyisa dispatch table (ADR 0006) |
| `fu_inst_seqnum[MaxWidth]` | SeqNumWidth | RO → FUPool | Instruction seqNum — FUPool stores it for completion routing to WriteBack (ADR 0009) and squash matching |
| `fu_dest_count[MaxWidth]` | log2(MaxDestRegs+1) | RO → FUPool | Number of valid destination registers — sizes the arrayed result interface (`fu_complete_result_data[MaxDestRegs]`, ADR 0006) |
| `fu_fu_idx[MaxWidth]` | FUIdxWidth | RO → FUPool | FU index (carried through from `iq_issue_fu_idx`) — identifies the allocated FU for the compute dispatch |

> The handoff is combinational in the Execute cycle: ReadOperand packages the `Operands` dataclass (see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3) from `rf_read_data`, selects the dataclass variant by `category`, and drives `fu_operand_data` + metadata. FUPool latches the request into its FU pipeline and produces `fu_complete_result_data[MaxDestRegs]` at N+opLatency (ADR 0002, ADR 0006). ReadOperand does **not** wait for FUPool completion — completion routes FUPool→WriteBack (ADR 0009), bypassing ReadOperand.

### 1.4 ReadOperand → LSQ: `lsq_execute_req` (Combinational, Execute cycle)

For memory instructions (loads, stores, atomics, SC), ReadOperand drives the LSQ execute request to enter Phase B2. The LSQ owns Phase B2 (D-Cache access); ReadOperand hands off the instruction + base operand (effective-address source) and the LSQ performs the access. Authoritative LSQ-side timing is [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §4.1.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `lsq_execute_req_valid[MaxWidth]` | MaxWidth | RO → LSQ | Per-slot Phase B2 entry valid (Execute cycle). Asserted for IsLoad/IsStore/IsAtomic/IsStoreConditional instructions that pass the Phase A gate (not squashed, not pre-exec-faulted, predicate-true) |
| `lsq_execute_is_load[MaxWidth]` | MaxWidth | RO → LSQ | 1 = load (incl. LR), 0 = store/AMO/SC |
| `lsq_execute_inst[MaxWidth]` | DynInstWidth | RO → LSQ | Instruction payload (seqNum, tid, pc, phys src/dest regs, op_class, category, flags) |
| `lsq_execute_base_data[MaxWidth]` | DataWidth | RO → LSQ | Base-address source operand value (read from PhysRegFile in Phase A) — LSQ computes effective address in Phase B |
| `lsq_execute_store_data[MaxWidth]` | DataWidth | RO → LSQ | Store data operand value (read from PhysRegFile in Phase A); valid only for stores/AMOs |

> Atomics and store-conditionals route through the LSQ (Phase B2), not the synchronous FUPool Phase B path — matching the gem5 C++ model where atomics complete via async LSQ writeback like loads (`iew.cc:1197-1209`, round-2 resolution C2). ReadOperand drives `lsq_execute_req` for these categories and does **not** assert `fu_operand_valid` for them.

### 1.5 ReadOperand → WriteBack: `ro_inst_issued` (Combinational, Execute cycle)

ReadOperand signals WriteBack that an instruction has entered the in-flight tracking table (ADR 0007 item 11: in-flight tracking is owned by WriteBack as the sink/completion point). This is the entry signal — the corresponding exit signals (`ro_inst_executed` from FUPool/LSQ) are produced by the compute/memory blocks, not ReadOperand.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ro_inst_issued_valid[MaxWidth]` | MaxWidth | RO → WB | Per-slot entry valid. Asserted for every instruction that exits Phase A into Phase B/B2 (or the pre-exec-fault short-circuit path, §3.2) — i.e., every instruction that becomes in-flight from WriteBack's perspective |
| `ro_inst_issued_seqnum[MaxWidth]` | SeqNumWidth | RO → WB | Instruction seqNum — WriteBack inserts into its in-flight table (CAM-indexed by seqnum per ADR 0009) |
| `ro_inst_issued_short_circuit[MaxWidth]` | MaxWidth | RO → WB | 1 = instruction bypassed FUPool/LSQ via pre-exec fault short-circuit (§3.2) or predicate-false `forwardOldRegs` (§3.3); WriteBack routes it directly to the pending-WB path without waiting for `ro_inst_executed` |

> `ro_inst_issued` is the in-flight table **insert** event. WriteBack's table is small (≤ `IssueWidth × maxLatency` entries, ADR 0009). The short-circuit flag lets WriteBack distinguish "in-flight awaiting compute" (needs `ro_inst_executed` before writeback) from "already complete, route to pending WB now" (pre-exec fault / predicate-false — no compute occurred).

### 1.6 IEW Control → ReadOperand: `ic_squash` (Registered, control plane)

Per ADR 0007, IEW Control broadcasts control signals to all sub-blocks. ReadOperand consumes `ic_squash` to clear in-flight operand reads for squashed seqnums (§3.6). ReadOperand does **not** originate squashes (mispredict/violation detection stays in the compute/memory blocks: FUPool for branches, LSQ for memory violations, routed to IEW Control via WriteBack).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ic_squash_valid[MaxThreads]` | MaxThreads | IC → RO | Squash request flag (per thread) |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | IC → RO | Squash all instructions younger than this seqNum |
| `ic_drain[MaxThreads]` | MaxThreads | IC → RO | Drain request — ReadOperand stops accepting new `iq_issue_*` (no new Phase A entry) until released |

> ReadOperand is a datapath block; it has no squash FSM of its own. It only **reacts** to `ic_squash` by invalidating in-flight operand buffer entries (§3.6) and to `ic_drain` by gating the Phase A entry. Squash origination and the backward-bus aggregation live in IEW Control (see [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)).

---

## 2. Internal Data Structures

ReadOperand holds per-issue-slot state that bridges the Phase A read (Issue cycle) and the Phase B/B2 handoff (Execute cycle). All state is committed in `@update_ff`; combinational reads use `pending_*` wires (Layer 1) per the CL convention (see [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §4.1).

### 2.1 `iq_to_exec` Pipeline Register

| Variable | Type | Description |
|----------|------|-------------|
| `iq_to_exec_reg[issueToExecuteDelay+1][MaxWidth]` | Pipeline[DynInstWidth] | Carries issued instructions from Issue (cycle N) to Execute (cycle N + `issueToExecuteDelay`). Depth = `issueToExecuteDelay + 1` slots. Advanced in `@update_ff` (§7). The Execute-side head is `fromIssue[]` |
| `iq_to_exec_fu_idx_reg[issueToExecuteDelay+1][MaxWidth]` | Pipeline[FUIdxWidth] | Carries the IQ-allocated `fu_idx` alongside each instruction |
| `iq_to_exec_valid_reg[issueToExecuteDelay+1][MaxWidth]` | Pipeline[Bits1] | Per-slot valid bit through the pipeline register |

### 2.2 Per-Issue-Slot Operand Buffer

One buffer slot per Execute-slot (`MaxWidth` total). Holds the packaged `Operands` dataclass + metadata between Phase A read completion and Phase B/B2 handoff. When `RF_READ_LATENCY = 0`, the buffer is a combinational pass-through (operands packaged and handed off in the same Execute cycle); when `RF_READ_LATENCY = 1`, the buffer latches the packaged operands for one cycle.

| Variable | Type | Description |
|----------|------|-------------|
| `operand_buf[MaxWidth]` | OperandsDataclassWidth each | Packaged source operand values, selected into the typed dataclass variant by `category` (see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3: `IntAluRROperands`, `IntAluRIOperands`, `LuiAuipcOperands`, `LsuIntLoadOperands`, `LsuIntStoreOperands`, `BranchOperands`, `FpuRROperands`, etc.) |
| `operand_buf_valid[MaxWidth]` | Bits1 each | Slot holds valid packaged operands |
| `operand_buf_meta[MaxWidth]` | MetaWidth each | Latched instruction metadata for handoff: seqNum, op_class, dest_count, fu_idx, category, flags (IsLoad/IsStore/IsAtomic/IsStoreConditional), predicate result, fault |

### 2.3 Predicate Cache (per-slot)

| Variable | Type | Description |
|----------|------|-------------|
| `predicate_cache[MaxWidth]` | Bits1 each | Evaluated `readPredicate()` result captured at Phase A entry. Drives the predicate-false `forwardOldRegs` short-circuit (§3.3). The predicate register is part of the instruction's architectural state; the cache latches the evaluated boolean so the handoff decision is combinational in the Execute cycle |

### 2.4 Fault Detection State (per-slot)

| Variable | Type | Description |
|----------|------|-------------|
| `fault_buf[MaxWidth]` | FaultWidth each | Pre-execution fault captured from the issued instruction at Phase A entry. Drives the pre-exec fault short-circuit (§3.2). Non-zero fault on a non-memory instruction skips FUPool/LSQ handoff and routes directly to WriteBack via `ro_inst_issued_short_circuit` |
| `is_memref[MaxWidth]` | Bits1 each | Latched `inst.isMemRef()` flag (true for IsLoad/IsStore/IsAtomic/IsStoreConditional). Gates the pre-exec fault short-circuit: only **non-memory** instructions short-circuit on fault (round-2 resolution C5 — excludes atomics/SC, which route via LSQ async writeback) |

> **Origin of the fault:** the pre-execution fault is carried into the IQ by the instruction (e.g., ITLB fault from decode, or a fault set before issue). It is **not** generated by ReadOperand — ReadOperand only detects it and short-circuits. The fault was previously detected in IEW `executeInsts()` (iew.cc:1265-1273); per ADR 0007 this logic moves to ReadOperand because it occurs at the operand-read stage, before FUPool compute.

---

## 3. Functionalities

### 3.1 Operand Read Pipeline (Issue → rf_read_req → rf_read_data → package)

The Phase A pipeline. Combinational read+package in `@update_once`; pipeline register advance in `@update_ff` (§7).

**Pseudo-code (Phase A, combinational `@update_once`):**
```
phaseA_read():
    # Issue-cycle path: drive rf_read_req from iq_issue_* (iq_to_exec input)
    for slot in 0..MaxWidth-1:
        if iq_issue_valid[slot] and not ic_drain[iq_issue_insts[slot].tid]:
            for s in 0..MaxSrcRegs-1:
                rf_read_req_valid[slot*MaxSrcRegs + s] = 1
                rf_read_phys_reg[slot*MaxSrcRegs + s] = iq_issue_insts[slot].srcRegs[s]
                rf_read_reg_class[slot*MaxSrcRegs + s] = iq_issue_insts[slot].srcRegClass[s]
        # rf_read_ready backpressure: if deasserted, stall the slot (do not advance iq_to_exec)

    # Execute-cycle path: fromIssue[] is the iq_to_exec head
    for slot in 0..MaxWidth-1:
        if fromIssue_valid[slot] and not fromIssue_inst[slot].isSquashed:
            # Phase A completes: package operands into typed dataclass
            operands = package_operands(fromIssue_inst[slot],
                                        rf_read_data[slot*MaxSrcRegs : slot*MaxSrcRegs+MaxSrcRegs])
            operand_buf[slot]        = operands
            operand_buf_valid[slot]  = 1
            operand_buf_meta[slot]   = {fromIssue_inst[slot].seqNum,
                                        fromIssue_inst[slot].op_class,
                                        fromIssue_inst[slot].dest_count,
                                        fromIssue_fu_idx[slot],
                                        fromIssue_inst[slot].category,
                                        fromIssue_inst[slot].flags,
                                        fromIssue_inst[slot].readPredicate(),
                                        fromIssue_inst[slot].fault}
            is_memref[slot]          = fromIssue_inst[slot].isMemRef()
```

**`package_operands` dataclass selection** (by `category`, see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3):

| Category | Dataclass | Source mapping |
|----------|-----------|----------------|
| `INT_ALU_RR` | `IntAluRROperands(src_val_0, src_val_1)` | `rf_read_data[0], rf_read_data[1]` |
| `INT_ALU_RI` | `IntAluRIOperands(src_val_0, imm)` | `rf_read_data[0]`, imm from inst |
| `LUI_AUIPC` | `LuiAuipcOperands(pc_val, imm)` | pc from inst, imm from inst |
| `BRANCH` | `BranchOperands(src_val_0, src_val_1, pc_val, npc_val, imm)` | `rf_read_data[0..1]`, pc/npc/imm from inst |
| `JUMP_JAL` / `JUMP_JALR` / `JUMP_CJ` / `JUMP_CJR` | Branch/Jump variants | pc/npc/imm + (src for JALR/CJR) |
| `FPU_RR` / `FPU_RI` / `FPU_FMA` / `FPU_COMPARE` / `FPU_FLOAT_TO_INT` / `FPU_INT_TO_FLOAT` | `FpuRROperands(...)`, etc. | `rf_read_data[0..2]` |
| `LSU_INT_LOAD` / `LSU_FLOAT_LOAD` | `LsuIntLoadOperands(src_val_0)` | `rf_read_data[0]` (base) |
| `LSU_INT_STORE` / `LSU_FLOAT_STORE` | `LsuIntStoreOperands(src_val_0, src_val_1)` | `rf_read_data[0]` (base), `rf_read_data[1]` (store data) |

> Incompatible categories (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_* — see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.2) do **not** use the phased path. They still flow through ReadOperand for operand read, but ReadOperand hands them to FUPool/LSQ with a `monolithic` flag indicating FUPool should call `inst.execute(xc)` rather than the pyisa dispatch table. The operand dataclass for these is a passthrough `MonolithicOperands(all_src_data[])`.

### 3.2 Pre-Execution Fault Short-Circuit (fault → skip FUPool → forward to WriteBack)

If a **non-memory** instruction carries a fault before execute (e.g., ITLB fault from decode), ReadOperand skips the FUPool/LSQ handoff to preserve the fault and routes the instruction directly to WriteBack. This logic moves from IEW `executeInsts()` (iew.cc:1265-1273) to ReadOperand per ADR 0007 — it occurs at the operand-read stage, before FUPool compute.

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
pre_exec_fault_short_circuit(slot):
    inst_meta = operand_buf_meta[slot]
    if fault_buf[slot] != NoFault and not is_memref[slot]:
        # Skip FUPool/LSQ compute — preserve the fault
        fu_operand_valid[slot]          = 0      # no Phase B handoff
        lsq_execute_req_valid[slot]     = 0      # no Phase B2 handoff
        # Signal WriteBack: instruction is already "complete" (with fault), route to pending WB
        ro_inst_issued_valid[slot]          = 1
        ro_inst_issued_seqnum[slot]         = inst_meta.seqNum
        ro_inst_issued_short_circuit[slot]  = 1   # WB does not wait for ro_inst_executed
        return True   # short-circuited
    return False
```

**Condition (round-2 resolution C5):** `fault != NoFault and not inst.isMemRef()`. This **excludes** IsLoad, IsStore, IsAtomic, and IsStoreConditional — memory instructions with a pre-exec fault route through the LSQ (Phase B2), which handles the fault in its async writeback path (matching gem5 `iew.cc:1197-1209` where atomics route via `executeLoad`/async writeback, not synchronous `setExecuted`).

> The fault is **not** generated by ReadOperand — it is carried in from the IQ. ReadOperand only detects and short-circuits. The short-circuit flag (`ro_inst_issued_short_circuit`) tells WriteBack to route the instruction to the pending-WB queue immediately without waiting for `ro_inst_executed` from FUPool/LSQ.

### 3.3 Predicate-False Handling (forwardOldRegs before FUPool handoff)

When an instruction's predicate is false (`!readPredicate()`), the instruction becomes a register-state no-op: `forwardOldRegs()` restores the pre-rename destination values so the instruction writes back the architecturally-correct (old) destination values. This logic moves from IEW `executeInsts()` (iew.cc:1267-1268) to ReadOperand per ADR 0007 — it occurs before FUPool compute, at the operand-read stage.

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
predicate_false_handling(slot):
    inst_meta = operand_buf_meta[slot]
    if not predicate_cache[slot]:        # !readPredicate()
        # Restore pre-rename dest values — instruction is a register-state no-op
        forwardOldRegs(inst_meta)        # sets inst.destRegs[i].value = inst.oldDestRegs[i].value
        # Skip FUPool/LSQ compute — no useful work to do
        fu_operand_valid[slot]          = 0
        lsq_execute_req_valid[slot]     = 0
        # Signal WriteBack: route directly to pending WB with old dest values
        ro_inst_issued_valid[slot]          = 1
        ro_inst_issued_seqnum[slot]         = inst_meta.seqNum
        ro_inst_issued_short_circuit[slot]  = 1
        return True   # predicate-false short-circuited
    return False
```

> **`forwardOldRegs` is unconditional for predicate-false instructions** — it applies to both memory and non-memory instructions (the round-2 resolution C6 scoped the *unconditional* `forwardOldRegs` bug to the non-memory path in the old IEW spec; in ReadOperand the predicate-false check is the sole gate, and it correctly applies to all instruction types since a predicate-false memory op also produces no useful D-cache write). For non-conditional stores/atomics with a false predicate, the short-circuit matches the gem5 "store early completion on fault/false-predicate" path (iew.cc:1242-1251): they are marked complete and sent to WriteBack immediately, bypassing the store writeback path. **Exception:** store-conditionals defer `setExecuted()` to store writeback (see [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §3.9) — a predicate-false SC still short-circuits (it cannot succeed without a reservation), but a predicate-true SC proceeds to the LSQ.

### 3.4 FUPool Handoff (Drive fu_operand_data + metadata)

For non-memory, non-faulted, predicate-true, phased-compatible instructions, ReadOperand drives the FUPool Phase B handoff. Per ADR 0006, FUPool owns Phase B compute via its pyisa dispatch table (`dispatch_table[opClass] → execute_func`).

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
fupool_handoff(slot):
    inst_meta = operand_buf_meta[slot]
    # Gate: not short-circuited by fault (§3.2) or predicate-false (§3.3)
    if pre_exec_fault_short_circuit(slot):    return
    if predicate_false_handling(slot):        return
    if is_memref[slot]:                       return   # memory ops go to LSQ (§3.5)

    # Non-memory phased-compatible (or monolithic fallback) → FUPool Phase B
    fu_operand_valid[slot]   = 1
    fu_operand_data[slot]    = operand_buf[slot].src_values   # arrayed [MaxSrcRegs]
    fu_op_class[slot]        = inst_meta.op_class
    fu_inst_seqnum[slot]     = inst_meta.seqNum
    fu_dest_count[slot]      = inst_meta.dest_count
    fu_fu_idx[slot]          = inst_meta.fu_idx

    # Signal WriteBack: instruction is in-flight, awaiting FUPool completion
    ro_inst_issued_valid[slot]          = 1
    ro_inst_issued_seqnum[slot]         = inst_meta.seqNum
    ro_inst_issued_short_circuit[slot]  = 0   # WB waits for ro_inst_executed from FUPool
```

> ReadOperand's role ends at the handoff. FUPool latches the request, executes via pyisa dispatch, and produces `fu_complete_result_data[MaxDestRegs]` at N+opLatency (ADR 0002, ADR 0006). Completion routes FUPool→WriteBack (ADR 0009) — ReadOperand is **not** on the completion path. WriteBack CAMs its in-flight table (inserted via `ro_inst_issued`) for the matching seqnum and writes the result to PhysRegFile.

### 3.5 LSQ Handoff for Memory Ops (Drive lsq_execute_req)

For memory instructions (loads, stores, atomics, SC) that pass the Phase A gate (not squashed, not pre-exec-faulted, predicate-true), ReadOperand drives the LSQ execute request to enter Phase B2. The LSQ owns Phase B2 (D-Cache access); ReadOperand hands off the instruction + base/store-data operands.

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
lsq_handoff(slot):
    inst_meta = operand_buf_meta[slot]
    # Gate: not short-circuited by fault (§3.2) or predicate-false (§3.3)
    if pre_exec_fault_short_circuit(slot):    return
    if predicate_false_handling(slot):        return
    if not is_memref[slot]:                   return   # non-mem ops go to FUPool (§3.4)

    # Memory op → LSQ Phase B2 entry
    lsq_execute_req_valid[slot]  = 1
    lsq_execute_is_load[slot]    = inst_meta.IsLoad
    lsq_execute_inst[slot]       = inst_meta.inst
    lsq_execute_base_data[slot]  = operand_buf[slot].src_val_0     # base address source
    if inst_meta.IsStore or inst_meta.IsAtomic:
        lsq_execute_store_data[slot] = operand_buf[slot].src_val_1 # store data source

    # Signal WriteBack: instruction is in-flight, awaiting LSQ completion
    ro_inst_issued_valid[slot]          = 1
    ro_inst_issued_seqnum[slot]         = inst_meta.seqNum
    ro_inst_issued_short_circuit[slot]  = 0   # WB waits for ro_inst_executed from LSQ
```

> Atomics and store-conditionals route through the LSQ, not the synchronous FUPool Phase B path (round-2 resolution C2). The LSQ performs the effective-address computation (Phase B for memory ops is EA calc, which the LSQ owns) and the D-Cache access (Phase B2). Authoritative timing is [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §4.1: forwarded load = `DTLB_HIT_CYCLES + FORWARDING_LATENCY`; D-Cache load = `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` (hit) or variable (miss); store/AMO execute = same cycle (combinational); AMO old-value = async; SC failure = 1-cycle `WritebackEvent`.

### 3.6 Squash Handling (Clear in-flight operand reads for squashed seqnums)

ReadOperand is a datapath block — it does **not** originate squashes. It reacts to `ic_squash` from IEW Control (§1.6) by invalidating in-flight operand buffer entries whose seqnum is younger than the squash seqnum. This prevents squashed instructions from handing off to FUPool/LSQ.

**Pseudo-code (combinational `@update_once` + `@update_ff`):**
```
on_squash():
    # Combinational: gate the handoff for squashed entries THIS cycle
    for slot in 0..MaxWidth-1:
        for tid in 0..MaxThreads-1:
            if ic_squash_valid[tid] and operand_buf_meta[slot].tid == tid:
                if operand_buf_meta[slot].seqNum > ic_squash_seqnum[tid]:
                    # Squashed: do not hand off to FUPool/LSQ, do not signal WriteBack
                    fu_operand_valid[slot]          = 0
                    lsq_execute_req_valid[slot]     = 0
                    ro_inst_issued_valid[slot]      = 0
                    operand_buf_valid[slot]         = 0   # clear (committed in @update_ff)

    # @update_ff: invalidate iq_to_exec pipeline register entries younger than squash seqnum
    for stage in 0..issueToExecuteDelay:
        for slot in 0..MaxWidth-1:
            if iq_to_exec_reg[stage][slot].seqNum > ic_squash_seqnum[tid]:
                iq_to_exec_valid_reg[stage][slot] <<= 0
```

> **Squashed instructions already in the iq_to_exec pipeline register** are invalidated in-place (valid bit cleared) so they do not emerge at the Execute-side head. This mirrors the gem5 `isSquashed()` check in `executeInsts()` (IEW §3.4) — but in ReadOperand the check is applied at Phase A entry rather than at execute, preventing wasted PhysRegFile reads and FUPool/LSQ handoffs for already-squashed instructions. ReadOperand does **not** clear destination registers in PhysRegFile or unset Scoreboard bits during squash — that is Rename's responsibility (see [IEW_Block_Spec.md](IEW_Block_Spec.md) §3.6).

---

## 4. Timing

### 4.1 Pipeline Stage Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **Issue (Phase A entry)** | 1 | IQ issues → `iq_to_exec` pipeline register input → **Phase A start**: assert `rf_read_req_*` from issued inst's srcRegs |
| **Phase A read** | `RF_READ_LATENCY` (0 or 1) | PhysRegFile read latency. 0 = combinational (`rf_read_data` same cycle as `rf_read_req`); 1 = registered (`rf_read_data` next cycle) |
| **Execute (Phase A complete + handoff)** | `issueToExecuteDelay` after Issue | `fromIssue[]` emerges from `iq_to_exec` head → package operands → pre-exec fault check (§3.2) → predicate check (§3.3) → FUPool handoff (§3.4) / LSQ handoff (§3.5) / WriteBack in-flight insert (§1.5) |

### 4.2 Phase A Latency

**Phase A latency = `RF_READ_LATENCY`** (the PhysRegFile read latency). The `iq_to_exec` pipeline register (`issueToExecuteDelay` cycles) carries the instruction + packaged operands from Issue to Execute.

| `RF_READ_LATENCY` | `issueToExecuteDelay` (recommended) | Phase A behavior |
|-------------------|--------------------------------------|------------------|
| 0 (combinational read) | 1 | `rf_read_req` and `rf_read_data` in the same Issue cycle; operands packaged and latched into `iq_to_exec`; handoff at Execute (N+1) |
| 1 (registered read) | ≥ 2 | `rf_read_req` at Issue (N); `rf_read_data` at N+1; operands packaged at N+1; handoff at Execute (N + `issueToExecuteDelay`) |

### 4.3 Phase A → Phase B Handoff Timing

```
Cycle N        (Issue):      IQ issues inst → iq_to_exec reg input
                                Phase A start: rf_read_req_valid[] asserted
                                (if RF_READ_LATENCY = 0: rf_read_data[] available same cycle)

Cycle N+L      (Phase A end): rf_read_data[] available (L = RF_READ_LATENCY)
                                operands packaged into typed dataclass (§3.1)

Cycle N+D      (Execute):    fromIssue[] emerges from iq_to_exec head (D = issueToExecuteDelay)
                                Phase A complete: package_operands(fromIssue, rf_read_data)
                                §3.2 pre-exec fault check → §3.3 predicate check
                                §3.4 FUPool handoff (fu_operand_*) OR
                                §3.5 LSQ handoff (lsq_execute_req_*) OR
                                §3.2/§3.3 short-circuit to WriteBack (ro_inst_issued_short_circuit=1)
                                §1.5 WriteBack in-flight insert (ro_inst_issued)

Cycle N+D+opLat (FUPool complete): FUPool → WriteBack (fu_complete_*, ADR 0009) — ReadOperand NOT involved
Cycle N+D+memLat (LSQ complete):   LSQ → WriteBack (lsq_execute_resp, ADR 0009) — ReadOperand NOT involved
```

> **ReadOperand is off the completion path.** Once the handoff is driven (Execute cycle), ReadOperand's role for that instruction ends. FUPool/LSQ signal completion directly to WriteBack (ADR 0009); WriteBack CAMs its in-flight table (inserted by `ro_inst_issued`) for the matching seqnum.

### 4.4 Per-Cycle Phase Ordering (within `tick()`)

`@update_ff` runs before `@update_once`. No interface calls inside `@update_ff`.

```
Cycle N (tick):
  Phase 1: Preparation (@update_ff)
    - Advance iq_to_exec pipeline register (commit Issue-cycle inputs to next stage)
    - Clear operand_buf_valid for slots invalidated by squash (§3.6)
    - Clear consumed pending_* wires

  Phase 2: Phase A read + handoff (@update_once, combinational)
    - phaseA_read()         [Issue-cycle path: drive rf_read_req from iq_issue_*]
    - Execute-cycle path:   [fromIssue[] → package_operands → §3.2/§3.3/§3.4/§3.5 handoff]
```

**Phase ordering constraints:**

| Constraint | Rationale |
|-----------|-----------|
| `@update_ff` (pipeline advance) before `@update_once` (handoff) | The Execute-side head `fromIssue[]` must reflect this cycle's pipeline state before the handoff reads it |
| `rf_read_req` (Issue cycle) before `rf_read_data` (Phase A end) | PhysRegFile read latency — `rf_read_data` is available `RF_READ_LATENCY` cycles after `rf_read_req` |
| Pre-exec fault check (§3.2) before FUPool handoff (§3.4) | Faulted non-mem instructions must not consume FU resources |
| Predicate check (§3.3) before FUPool handoff (§3.4) | Predicate-false instructions must not compute (no useful work) |
| `ro_inst_issued` (in-flight insert) in the same Execute cycle as the handoff | WriteBack's in-flight table must contain the seqnum before FUPool/LSQ completion arrives (ADR 0009) |

### 4.5 Combinational vs. Registered Signal Classification

| Category | Timing | Examples |
|----------|--------|----------|
| `iq_issue_*` (IQ → ReadOperand) | Combinational from IQ (Issue cycle) | `iq_issue_valid`, `iq_issue_insts`, `iq_issue_fu_idx` |
| `iq_to_exec` pipeline register | Registered (`issueToExecuteDelay`) | `fromIssue[]` (Execute-cycle head) |
| `rf_read_req_*` (ReadOperand → PhysRegFile) | Combinational (Issue cycle, from `iq_issue_*`) | `rf_read_req_valid`, `rf_read_phys_reg`, `rf_read_reg_class` |
| `rf_read_data_*` (PhysRegFile → ReadOperand) | Combinational (0) or registered (1) per `RF_READ_LATENCY` | `rf_read_data` |
| `fu_operand_*` (ReadOperand → FUPool) | Combinational (Execute cycle) | `fu_operand_valid`, `fu_operand_data`, `fu_op_class`, `fu_inst_seqnum`, `fu_dest_count` |
| `lsq_execute_req_*` (ReadOperand → LSQ) | Combinational (Execute cycle) | `lsq_execute_req_valid`, `lsq_execute_is_load`, `lsq_execute_inst` |
| `ro_inst_issued_*` (ReadOperand → WriteBack) | Combinational (Execute cycle) | `ro_inst_issued_valid`, `ro_inst_issued_seqnum`, `ro_inst_issued_short_circuit` |
| `ic_squash_*` (IEW Control → ReadOperand) | Registered (`commitToIEWDelay`) | `ic_squash_valid`, `ic_squash_seqnum`, `ic_drain` |

---

## 5. Major Data Flows

### 5.1 IQ Issue → rf_read → Package → FUPool Handoff (non-memory phased path)

```
IQ.select + FUPool.alloc (Issue cycle)
    ↓ iq_issue_* (combinational from IQ)
    ↓ iq_to_exec pipeline register input
    ↓
ReadOperand.phaseA_read (Issue cycle)
    ├─→ rf_read_req_valid[] = 1                    [combinational, per src operand]
    ├─→ rf_read_phys_reg[]  = inst.srcRegs[]
    └─→ rf_read_reg_class[] = inst.srcRegClass[]
    ↓
PhysRegFile.readReg (combinational or +RF_READ_LATENCY)
    ↓ rf_read_data[]                              [Phase A output]
    ↓
ReadOperand.package_operands (Execute cycle, from fromIssue[])
    ├─→ select dataclass by category              [IntAluRROperands / BranchOperands / ...]
    └─→ operand_buf[slot] = packaged operands
    ↓
ReadOperand §3.2 pre-exec fault check
    ├─→ fault + non-mem? → §3.2 short-circuit to WriteBack (skip FUPool)
    └─→ no fault (or mem) → continue
    ↓
ReadOperand §3.3 predicate check
    ├─→ !readPredicate()? → §3.3 forwardOldRegs + short-circuit to WriteBack (skip FUPool)
    └─→ predicate true → continue
    ↓
ReadOperand §3.4 FUPool handoff (Execute cycle)
    ├─→ fu_operand_valid, fu_operand_data[MaxSrcRegs], fu_op_class,
    │   fu_inst_seqnum, fu_dest_count, fu_fu_idx
    └─→ ro_inst_issued_valid, ro_inst_issued_seqnum, ro_inst_issued_short_circuit=0
    ↓
FUPool Phase B compute (N+opLatency, ADR 0006)
    └─→ fu_complete_result_data[MaxDestRegs] → WriteBack (ADR 0009, bypasses ReadOperand)
```

### 5.2 Memory Ops → LSQ Handoff (Phase B2 entry)

```
IQ.select + FUPool.alloc (Issue cycle)
    ↓ iq_issue_* (carries IsLoad/IsStore/IsAtomic/IsStoreConditional)
    ↓ iq_to_exec pipeline register
    ↓
ReadOperand.phaseA_read (Issue cycle)
    └─→ rf_read_req for base (+ store data) source operands
    ↓
PhysRegFile.readReg
    ↓ rf_read_data[]                              [base addr source, store data source]
    ↓
ReadOperand.package_operands (Execute cycle)
    └─→ LsuIntLoadOperands(src_val_0) / LsuIntStoreOperands(src_val_0, src_val_1)
    ↓
ReadOperand §3.2 pre-exec fault check
    ├─→ fault + mem? → does NOT short-circuit (mem ops route via LSQ async WB)
    └─→ continue
    ↓
ReadOperand §3.3 predicate check
    ├─→ !readPredicate()? → §3.3 forwardOldRegs + short-circuit (store early completion, iew.cc:1242-1251)
    └─→ predicate true → continue
    ↓
ReadOperand §3.5 LSQ handoff (Execute cycle)
    ├─→ lsq_execute_req_valid, lsq_execute_is_load, lsq_execute_inst,
    │   lsq_execute_base_data, lsq_execute_store_data
    └─→ ro_inst_issued_valid, ro_inst_issued_seqnum, ro_inst_issued_short_circuit=0
    ↓
LSQ Phase B2 (EA calc + D-Cache access, LSQ §4.1 timing)
    └─→ lsq_execute_resp → WriteBack (ADR 0009, bypasses ReadOperand)
```

### 5.3 Pre-Exec Fault / Predicate-False Short-Circuit Flow

```
ReadOperand Phase A (Execute cycle)
    ↓ fromIssue[] + rf_read_data[]
    ↓
§3.2: fault_buf[slot] != NoFault and not is_memref[slot]?
    └─→ YES: skip FUPool/LSQ
        ├─→ fu_operand_valid = 0, lsq_execute_req_valid = 0
        └─→ ro_inst_issued_valid = 1, ro_inst_issued_short_circuit = 1
            ↓
            WriteBack: route directly to pending WB queue (no wait for ro_inst_executed)
            ↓
            WriteBack Phase C: wakeDependents → setReg → rf_write → wb_rob_update
                               (with fault / old dest values)
    ↓ NO
§3.3: not predicate_cache[slot]?
    └─→ YES: forwardOldRegs (restore pre-rename dest values)
        ├─→ fu_operand_valid = 0, lsq_execute_req_valid = 0
        └─→ ro_inst_issued_valid = 1, ro_inst_issued_short_circuit = 1
            ↓
            WriteBack: route directly to pending WB queue (no compute occurred)
```

### 5.4 Squash Flow (consumed from IEW Control)

```
IEW Control (mispredict from FUPool / violation from LSQ, routed via WriteBack)
    ↓ ic_squash_valid[tid], ic_squash_seqnum[tid] (registered, commitToIEWDelay)
    ↓
ReadOperand §3.6 on_squash
    ├─→ Invalidate operand_buf slots with seqNum > ic_squash_seqnum
    │   (gate fu_operand_valid = 0, lsq_execute_req_valid = 0, ro_inst_issued_valid = 0)
    └─→ @update_ff: invalidate iq_to_exec pipeline register entries with seqNum > ic_squash_seqnum
    ↓
(No FUPool/LSQ/PhysRegFile cleanup by ReadOperand — FUPool eager-frees via ic_squash directly,
 Rename handles PhysRegFile/Scoreboard rollback, LSQ handles its own squash)
```

---

## 6. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | compile-time | Max pipeline width; bounds the number of ReadOperand issue/execute slots |
| `MaxSrcRegs` | compile-time (3–4, ISA-dependent) | Max source registers per instruction — sizes `rf_read_req_*` and `fu_operand_data[MaxSrcRegs]` arrays |
| `MaxDestRegs` | compile-time (2–4, ISA-dependent) | Max destination registers per instruction — bounds `fu_dest_count` |
| `MaxThreads` | compile-time | Max hardware thread count — sizes `ic_squash_valid[MaxThreads]` |
| `RF_READ_LATENCY` | 0 | PhysRegFile read latency: 0 (combinational) or 1 (registered). When 1, `issueToExecuteDelay` should be ≥ 2 (see §4.2). This is the **Phase A latency** |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (`iq_to_exec` depth). Carries issued instructions + packaged operands from Phase A entry to Phase B/B2 handoff |
| `commitToIEWDelay` | — | Pipeline register delay Commit→IEW (backward bus); bounds `ic_squash` arrival latency at ReadOperand |
| `PhasedCompatibleCategories` | see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.1 | Categories using the phased path (INT_ALU_*, LUI_AUIPC, BRANCH, JUMP_*, FPU_*, LSU_INT/FLOAT_LOAD/STORE). ReadOperand packages these into typed dataclasses for FUPool/LSQ handoff |
| `PhasedPhaseB2Categories` | LSU_* categories | Categories requiring Phase B2 (memory access via LSQ) — ReadOperand drives `lsq_execute_req` for these instead of `fu_operand_*` |
| `MonolithicFallbackCategories` | see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.2 | Categories falling back to `inst.execute(xc)` (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_*). ReadOperand still reads operands but hands off with a `monolithic` flag |

### 6.1 Validation Constraints

```
assert(MaxSrcRegs >= max_src_regs_for_any_phased_category)
assert(issueToExecuteDelay >= 1)
assert(RF_READ_LATENCY in {0, 1})
assert(if RF_READ_LATENCY == 1 then issueToExecuteDelay >= 2)
assert(MaxWidth >= issueWidth)         # ReadOperand slots >= IQ issue bandwidth
assert(NumPhysRegFileReadPorts >= MaxWidth * MaxSrcRegs)   # per-class budget, see PhysRegFile §1
```

---

## 7. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| **Combinational read + package** (`phaseA_read`, `package_operands`, handoff decision) | `@update_once` — pure combinational logic reading `fromIssue[]` + `rf_read_data[]` and driving `fu_operand_*` / `lsq_execute_req_*` / `ro_inst_issued_*` |
| **Pipeline register advance** (`iq_to_exec`) | `@update_ff` — commit Issue-cycle inputs to the next pipeline stage at the clock edge; advance the head to `fromIssue[]` |
| **Operand buffer latch** (`operand_buf`, `predicate_cache`, `fault_buf`) | `@update_ff` — latch packaged operands + metadata at the clock edge when `RF_READ_LATENCY = 1`; combinational pass-through when `RF_READ_LATENCY = 0` |
| **Squash invalidation** | `@update_ff` — clear `iq_to_exec_valid_reg[]` and `operand_buf_valid[]` for squashed seqnums at the clock edge (§3.6) |
| **`pending_*` for buffered handoffs** | ReadOperand uses `pending_*` combinational wires (Layer 1) for the handoff signals (`fu_operand_*`, `lsq_execute_req_*`, `ro_inst_issued_*`) when the consumer is a `CalleeIfcCL` block; these are cleared by `@update_ff` after the consumer latches them. When the consumer takes wires directly (valid/data buses), `pending_*` is not needed — the wires are driven combinationally in `@update_once` |
| **Caller interface calls to PhysRegFile** (`readReg`) | `@update_once` (combinational Phase A read) — `readReg` is a pure combinational `CalleeIfcCL` method (see [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §4.1) |
| **`@update_ff` runs BEFORE `@update_once`** | No interface calls inside `@update_ff` (PyMTL3 rule). The pipeline register advance commits previous-cycle issue inputs before `@update_once` reads `fromIssue[]` |
| **No callee interface** | ReadOperand is a **caller-only** datapath block (it makes `CallerIfcCL` calls into PhysRegFile and drives wires toward FUPool/LSQ/WriteBack). It exposes no `CalleeIfcCL` — IQ drives `iq_issue_*` as wires, IEW Control drives `ic_squash` as wires |
| **Reset** | `s.reset` (implicit PyMTL3 power-on reset) clears `iq_to_exec_valid_reg[]` and `operand_buf_valid[]` to 0 (all slots invalid). No explicit reset signal is exposed — ReadOperand has no FSM state to reset beyond the pipeline register and operand buffer |

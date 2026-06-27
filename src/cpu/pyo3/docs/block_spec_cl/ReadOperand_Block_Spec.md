# ReadOperand Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (datapath):** [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQ_Block_Spec.md](LSQ_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md)
> **Sibling specs (shared):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** none (leaf datapath block)
> **Architectural ADRs:** [ADR 0006 — FUPool owns Phase B compute](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), [ADR 0007 — IEW control/datapath split](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), [ADR 0009 — FUPool completion via WriteBack](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), [ADR 0011 — IQ owns iq_to_exec](../changes/o3_execute/adr/0011-iq-owns-iq-to-exec.md), [ADR 0012 — Pure compute, trap at Commit](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (Phase A logic extracted from `executeInsts()`, iew.cc:1265-1273)

ReadOperand is the **Phase A owner** of the O3 execution datapath. It receives issued instructions from the IQ (registered through the `iq_to_exec` pipeline register), reads source operand values from the PhysRegFile, packages them into typed `Operands` dataclasses (see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3), performs the pre-execution fault short-circuit and predicate-false `forwardOldRegs` handling that used to live in IEW `executeInsts()` (iew.cc:1265-1273), and hands the packaged operands off to the FUPool (Phase B) for compute and to the LSQ (Phase B2) for memory access. Per ADR 0006, FUPool owns Phase B; per ADR 0007, ReadOperand is a datapath sibling of FUPool/LSQ/WriteBack (a child of the O3 Execution block, **not** a child of IEW). ReadOperand owns Phase A only — it has no compute logic and no PhysRegFile write port.

---

## 1. Interfaces and Signals

ReadOperand is a **datapath block** with five producer/consumer interfaces plus one control input from IEW Control. It consumes `fromIQ[]` (the registered output of the IQ-owned `iq_to_exec` pipeline register, per ADR 0011) and makes `CallerIfcCL` calls into PhysRegFile (read); it produces valid/data wires toward FUPool, LSQ, and WriteBack. Per ADR 0011, the `iq_to_exec` pipeline register (depth `issueToExecuteDelay`) is owned and advanced by the IQ, not ReadOperand.

### 1.1 IQ → ReadOperand: `fromIQ[]` (Registered, CallerIfcCL; ADR 0011)

Carries issued instructions from the IQ. The IQ performs wakeup→select→FU-alloc internally (see [IQ_Block_Spec.md](IQ_Block_Spec.md) §3) and pushes the issued bundle via its `issue_req` `CallerIfcCL` interface. Per ADR 0011, **the IQ owns the `iq_to_exec` pipeline register**: IQ's `@update_once` writes the bundle into the register at cycle N (Issue cycle); ReadOperand consumes `fromIQ[]` — the registered output — at cycle N+1 (Execute cycle). The `fu_idx` allocated by the IQ is carried alongside the instruction so FUPool can correlate the handoff. ReadOperand does **not** own or advance the `iq_to_exec` register; it is a pure consumer of `fromIQ[]`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fromIQ_valid[MaxWidth]` | MaxWidth | IQ → RO | Per-slot issue valid (Execute cycle, registered output of IQ's `iq_to_exec` per ADR 0011) |
| `fromIQ_inst[MaxWidth]` | DynInstWidth each | IQ → RO | Issued instructions: seqNum, tid, pc, phys src/dest regs, op_class, category, flags (IsLoad/IsStore/IsAtomic/IsStoreConditional/IsBarrier/IsNop), predicate ref, fault |
| `fromIQ_fu_idx[MaxWidth]` | FUIdxWidth each | IQ → RO | FU index allocated by the IQ (correlates the FUPool handoff) — registered alongside each instruction |

> Per ADR 0011, the `iq_to_exec` pipeline register is owned by the IQ; `fromIQ[]` is its registered output (Execute cycle, available cycle N+1 after IQ writes at cycle N). Phase A `rf_read_req` is asserted combinationally from `fromIQ[]` (the register output) in the Execute cycle; the Issue cycle merely latches the issued bundle (pushed via IQ's `issue_req` CallerIfcCL, H1) into `iq_to_exec` (owned by IQ per ADR 0011). No `iq_issue_*` raw wires cross the IQ→ReadOperand boundary (H1 fix). Operand packaging and Phase B/B2 handoff happen combinationally in the same Execute cycle (see §3.1, §4). For `issueToExecuteDelay > 1`, the CL model adds 1 extra cycle vs gem5 (the CallerIfcCL hop) — see ADR 0011.

### 1.2 ReadOperand → PhysRegFile: `rf_read` (Combinational, Execute cycle)

ReadOperand is the **consumer** of PhysRegFile read ports. Per [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §1, reads are combinational `CalleeIfcCL` `readReg()` calls indexed by physical register ID. ReadOperand drives one read request per source operand per issued slot. The PhysRegFile is the producer of `rf_read_data`; ReadOperand is the consumer.

| Signal / Method | Width | Direction | Description |
|------------------|-------|-----------|-------------|
| `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) | RO → PRF | Per-source-operand read request valid (Execute cycle, driven from `fromIQ[]`) |
| `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | RO → PRF | Physical source register per operand (from issued inst's `srcRegs[]`) |
| `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | RO → PRF | Register class (Int/Float/Vec/...) — routes to the correct sub-file read port |
| `rf_read_ready` | 1 | PRF → RO | Read-port backpressure (stalls Phase A when deasserted; default tied to 1 — see PhysRegFile §1) |
| `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × MaxDataWidth | PRF → RO | Source data, available `RF_READ_LATENCY` cycles after request (0 = same cycle, 1 = next cycle). All operand data buses are `MaxDataWidth`-wide (PhysRegFile §7) to accommodate any register class without truncation; scalar classes use only the low `DataWidth[class]` bits |

> **No value-bypass from PhysRegFile.** Same-cycle producer→dependent wakeup is via the Scoreboard's readiness-bypass (see [CONTEXT.md](../changes/o3_execute/CONTEXT.md)); PhysRegFile writes are registered and visible only next cycle. A dependent issued in cycle N reads PhysRegFile in cycle N+1 (via `fromIQ[]`, the registered output of IQ's `iq_to_exec` per ADR 0011), by which time the registered write has committed — so no value-bypass is required for correctness. This invariant is preserved unchanged from the monolithic IEW spec (former §1.3).

### 1.3 ReadOperand → FUPool: `fu_operand` (Combinational, Execute cycle)

ReadOperand is the **producer** of operand data + metadata for Phase B compute; FUPool is the **consumer** (per ADR 0006). These are the new interfaces introduced by the round-2 split (see [0002-o3-execute-round2-resolutions.md](../changes/o3_execute/0002-o3-execute-round2-resolutions.md) §"Cross-Block Interface Changes"). One set of signals per Execute-slot; only slots that pass the Phase A gate (not squashed, not pre-exec-faulted, not predicate-false — see §3.2, §3.3) assert `fu_operand_valid`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_operand_valid[MaxWidth]` | MaxWidth | RO → FUPool | Per-slot Phase B handoff valid (Execute cycle). Asserted only for non-memory, non-faulted, predicate-true instructions (NoNeedFU slots are excluded — see §3.7) |
| `fu_operand_data[MaxWidth][MaxSrcRegs]` | MaxWidth × MaxSrcRegs × MaxDataWidth | RO → FUPool | Packaged source operand values (arrayed per MaxSrcRegs). FUPool indexes by the op's actual source count. `MaxDataWidth`-wide to accommodate any register class (M5) |
| `fu_op_class[MaxWidth]` | OpClassWidth | RO → FUPool | Instruction opClass — indexes FUPool's pyisa dispatch table (ADR 0006) |
| `fu_inst_seqnum[MaxWidth]` | SeqNumWidth | RO → FUPool | Instruction seqNum — FUPool stores it for completion routing to WriteBack (ADR 0009) and squash matching |
| `fu_inst_tid[MaxWidth]` | TidWidth | RO → FUPool | Instruction thread id (ADR 0012 — part of the pure-compute interface; needed for completion routing and per-thread tracking) |
| `fu_dest_reg_ids[MaxWidth][MaxDestRegs]` | MaxWidth × MaxDestRegs × PhysRegIdWidth | RO → FUPool | Destination physical register IDs (ADR 0012 — pure-compute interface carries dest reg IDs so FUPool's Result dataclass can tag results without a DynInst reference) |
| `fu_dest_count[MaxWidth]` | log2(MaxDestRegs+1) | RO → FUPool | Number of valid destination registers — sizes the arrayed result interface (`fu_complete_result_data[MaxDestRegs]`, ADR 0006) |
| `fu_fu_idx[MaxWidth]` | FUIdxWidth | RO → FUPool | FU index (carried through from `fromIQ_fu_idx`) — identifies the allocated FU for the compute dispatch |

> The handoff is combinational in the Execute cycle: ReadOperand packages the `Operands` dataclass (see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3) from `rf_read_data`, selects the dataclass variant by `category`, and drives `fu_operand_data` + metadata. Per ADR 0012, all FU operations use pure `compute(operands)` — the `fu_operand` interface carries only `{seqnum, tid, op_class, source_operands[MaxSrcRegs], dest_reg_ids[MaxDestRegs]}` (plus `fu_idx` and `dest_count` for routing/sizing); **no `DynInst` and no `monolithic` flag** cross the RO→FUPool boundary. SYSTEM_PRIV traps are detected by `compute()` (returns a `trap_detect` bit) and executed at Commit via `ExecContext` (ADR 0012). FUPool latches the request into its FU pipeline and produces `fu_complete_result_data[MaxDestRegs]` at N+opLatency (ADR 0002, ADR 0006). ReadOperand does **not** wait for FUPool completion — completion routes FUPool→WriteBack (ADR 0009), bypassing ReadOperand.

> `fu_fu_idx` is carried through from IQ allocation (§1.1). For **non-pipelined** FUs, `unitBusy` stays set until completion (FUPool §2.5.1), so the `fu_idx` correlation is stable. For **pipelined** FUs, the FU may be freed (`freeUnitNextCycle`, IQ §3.5) and reallocated before this instruction reaches Execute; FUPool matches the compute request to its shift-register pipeline via `fu_inst_seqnum` (not `fu_idx` alone), per FUPool §2.5.2. ReadOperand merely forwards both `fu_fu_idx` and `fu_inst_seqnum` — it does not track FU liveness (L5).

### 1.4 ReadOperand → LSQ: `lsq_execute_req` (Combinational, Execute cycle)

For memory instructions (loads, stores, atomics, SC), ReadOperand drives the LSQ execute request to enter Phase B2. The LSQ owns Phase B2 (D-Cache access); ReadOperand hands off the instruction + base operand (effective-address source) and the LSQ performs the access. Authoritative LSQ-side timing is [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §4.1.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `lsq_execute_req_valid[MaxWidth]` | MaxWidth | RO → LSQ | Per-slot Phase B2 entry valid (Execute cycle). Asserted for IsLoad/IsStore/IsAtomic/IsStoreConditional instructions that pass the Phase A gate (not squashed, not pre-exec-faulted, predicate-true) |
| `lsq_execute_is_load[MaxWidth]` | MaxWidth | RO → LSQ | 1 = load (incl. LR), 0 = store/AMO/SC |
| `lsq_execute_inst[MaxWidth]` | DynInstWidth | RO → LSQ | Instruction payload (seqNum, tid, pc, phys src/dest regs, op_class, category, flags) |
| `lsq_execute_base_data[MaxWidth]` | MaxDataWidth | RO → LSQ | Base-address source operand value (read from PhysRegFile in Phase A) — LSQ computes effective address in Phase B |
| `lsq_execute_store_data[MaxWidth]` | MaxDataWidth | RO → LSQ | Store data operand value (read from PhysRegFile in Phase A); valid only for stores/AMOs |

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
| `ic_drain[MaxThreads]` | MaxThreads | IC → RO | Drain request — ReadOperand stops driving Phase A from `fromIQ[]` (no new `rf_read_req` / handoff) until released |

> ReadOperand is a datapath block; it has no squash FSM of its own. It only **reacts** to `ic_squash` by invalidating in-flight operand buffer entries (§3.6) and to `ic_drain` by gating the Phase A entry. Squash origination and the backward-bus aggregation live in IEW Control (see [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)).

---

## 2. Internal Data Structures

ReadOperand holds per-issue-slot state for the Phase A read and Phase B/B2 handoff, both of which occur in the Execute cycle (per ADR 0011 and the C1 fix, `rf_read_req` is driven from `fromIQ[]` at Execute cycle — see §3.1). All state is committed in `@update_ff`; combinational reads use `pending_*` wires (Layer 1) per the CL convention (see [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §4.1). The `iq_to_exec` pipeline register itself is owned by the IQ (ADR 0011) and is **not** ReadOperand state — see [IQ_Block_Spec.md](IQ_Block_Spec.md) §3.4.

### 2.1 `iq_to_exec` Pipeline Register (owned by IQ — ADR 0011)

Per ADR 0011, the `iq_to_exec` pipeline register is **owned and advanced by the IQ**, not ReadOperand. ReadOperand is a pure consumer of `fromIQ[]` (the registered output, available at Execute cycle N+1 after IQ writes at cycle N). The register definition (`iq_to_exec_reg`, `iq_to_exec_fu_idx_reg`, `iq_to_exec_valid_reg`) lives in [IQ_Block_Spec.md](IQ_Block_Spec.md) §3.4. ReadOperand holds **no** `iq_to_exec` state of its own; the only state ReadOperand holds is the per-slot operand buffer, predicate cache, and fault detection state (§2.2–§2.4).

### 2.2 Per-Issue-Slot Operand Buffer

One buffer slot per Execute-slot (`MaxWidth` total). Per the C1 fix (ADR 0011), both the Phase A read and the Phase B/B2 handoff occur in the Execute cycle (driven from `fromIQ[]`). `operand_buf` stages packaged operands only when `RF_READ_LATENCY == 1` (latch read data for one Execute cycle before package+handoff). When `RF_READ_LATENCY == 0`, it is a combinational pass-through with no register state — `rf_read_req`, `rf_read_data`, `package_operands`, and the handoff all happen combinationally in the same Execute cycle (L3).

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

### 3.1 Operand Read Pipeline (Execute: fromIQ[] → rf_read_req → rf_read_data → package)

The Phase A pipeline. Per ADR 0011 and the C1 fix, the entire Phase A (`rf_read_req`, `rf_read_data`, package) occurs in the Execute cycle, driven from `fromIQ[]` (the registered output of IQ's `iq_to_exec`). The Issue cycle merely latches the issued bundle (pushed via IQ's `issue_req` CallerIfcCL, H1) into `iq_to_exec` (owned by IQ). Combinational read+package in `@update_once`; no `iq_to_exec` advance in ReadOperand's `@update_ff` (the register is in the IQ).

**Pseudo-code (Phase A, combinational `@update_once`):**
```
phaseA_read():
    # Execute-cycle path: fromIQ[] is the registered output of IQ's iq_to_exec (ADR 0011)
    for slot in 0..MaxWidth-1:
        if not fromIQ_valid[slot]:
            continue
        if ic_drain[fromIQ_inst[slot].tid]:
            continue   # drain: hold this slot (no new Phase A entry)
        if fromIQ_inst[slot].isSquashed:
            continue   # squashed in-flight; do not read/hand off (§3.6)

        # Drive rf_read_req from fromIQ[] (Execute cycle, C1 fix)
        for s in 0..MaxSrcRegs-1:
            rf_read_req_valid[slot*MaxSrcRegs + s] = 1
            rf_read_phys_reg[slot*MaxSrcRegs + s]  = fromIQ_inst[slot].srcRegs[s]
            rf_read_reg_class[slot*MaxSrcRegs + s] = fromIQ_inst[slot].srcRegClass[s]

        # Phase A completes: package operands into typed dataclass
        operands = package_operands(fromIQ_inst[slot],
                                    rf_read_data[slot*MaxSrcRegs : slot*MaxSrcRegs+MaxSrcRegs])
        operand_buf[slot]        = operands
        operand_buf_valid[slot]  = 1
        operand_buf_meta[slot]   = {fromIQ_inst[slot].seqNum,
                                    fromIQ_inst[slot].tid,
                                    fromIQ_inst[slot].op_class,
                                    fromIQ_inst[slot].dest_count,
                                    fromIQ_inst[slot].destRegs[],
                                    fromIQ_fu_idx[slot],
                                    fromIQ_inst[slot].category,
                                    fromIQ_inst[slot].flags,
                                    fromIQ_inst[slot].readPredicate(),
                                    fromIQ_inst[slot].fault}
        is_memref[slot]          = fromIQ_inst[slot].isMemRef()

    # rf_read_ready backpressure (L1): if deasserted, ReadOperand deasserts
    # issue_req.rdy() (the CallerIfcCL backpressure to IQ, ADR 0011) for this
    # cycle — a global stall that holds all slots. Per §6.1,
    # NumPhysRegFileReadPorts >= MaxWidth*MaxSrcRegs per class structurally
    # prevents oversubscription, so rf_read_ready is a fatal-error safety net
    # that should never deassert in correct operation.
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

> Incompatible categories (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_* — see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.2) now flow through the **same phased path** per ADR 0012. All FU operations use pure `compute(operands)` — there is no `monolithic` flag and no `inst.execute(xc)` fallback on the `fu_operand` interface. ReadOperand reads their operands, packages them into the appropriate typed dataclass, and hands them to FUPool which dispatches to `compute()` for all categories. CSR write results are returned in the Result dataclass (WriteBack writes them at Phase C); memory side effects (AMO, LR/SC) are handled by the LSQ (Phase B2); SYSTEM_PRIV traps are detected by `compute()` returning a `trap_detect` bit and executed at Commit via `ExecContext` (ADR 0012).

> **Readiness invariant (M2):** the IQ guarantees `src_ready[s] == 1` for all `s` of every issued instruction (IQ §3.4 Select pre-condition). ReadOperand does **not** check `readySrcIdx[]` and unconditionally reads all `MaxSrcRegs` source operands for every issued slot. `readySrcIdx[]` is therefore not carried in the `fromIQ_inst[]` payload. If a mis-speculated issue occurs (e.g., a wakeup race), ReadOperand reads whatever value is in PhysRegFile — the result is later squashed via §3.6.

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

For non-memory, non-faulted, predicate-true instructions (excluding NoNeedFU slots — see §3.7), ReadOperand drives the FUPool Phase B handoff. Per ADR 0006 and ADR 0012, FUPool owns Phase B compute via pure `compute(operands)` dispatch for all categories; there is no `monolithic` fallback and no `DynInst`/`ExecContext` on the `fu_operand` interface (`dispatch_table[opClass] → execute_func`).

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
fupool_handoff(slot):
    inst_meta = operand_buf_meta[slot]
    # Gate: NoNeedFU short-circuits before fault/predicate checks (§3.7)
    if inst_meta.fu_idx == NoNeedFU:
        nop_short_circuit(slot)
        return
    # Gate: not short-circuited by fault (§3.2) or predicate-false (§3.3)
    if pre_exec_fault_short_circuit(slot):    return
    if predicate_false_handling(slot):        return
    if is_memref[slot]:                       return   # memory ops go to LSQ (§3.5)

    # Non-memory -> FUPool Phase B (pure compute(), ADR 0012)
    fu_operand_valid[slot]   = 1
    fu_operand_data[slot]    = operand_buf[slot].src_values   # arrayed [MaxSrcRegs]
    fu_op_class[slot]        = inst_meta.op_class
    fu_inst_seqnum[slot]     = inst_meta.seqNum
    fu_inst_tid[slot]        = inst_meta.tid                   # ADR 0012
    fu_dest_reg_ids[slot]    = inst_meta.destRegs[]            # ADR 0012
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

> **M4 — faulted-mem operand data is don't-care.** For memory instructions carrying a pre-execution fault, `lsq_execute_base_data`/`lsq_execute_store_data` are **don't-care**: the LSQ detects the fault inside `executeLoad`/`executeStore` (gem5 `iew.cc:1213, 1229`) before using the operands to compute an effective address. ReadOperand still drives the operands (the read happened in Phase A regardless of fault), but their values are ignored by the LSQ for faulted instructions.

### 3.6 Squash Handling (Clear in-flight operand reads for squashed seqnums)

ReadOperand is a datapath block — it does **not** originate squashes. It reacts to `ic_squash` from IEW Control (§1.6) by invalidating in-flight operand buffer entries whose seqnum is younger than the squash seqnum. This prevents squashed instructions from handing off to FUPool/LSQ.

**Pseudo-code (combinational `@update_once` + `@update_ff`):**
```
on_squash():
    # Combinational: gate the handoff for squashed entries THIS cycle
    # M1 fix: read tid from the entry itself (not from an unbound loop var)
    for slot in 0..MaxWidth-1:
        entry_tid = operand_buf_meta[slot].tid
        if ic_squash_valid[entry_tid] and \
           operand_buf_meta[slot].seqNum > ic_squash_seqnum[entry_tid]:
            # Squashed: do not hand off to FUPool/LSQ, do not signal WriteBack
            fu_operand_valid[slot]          = 0
            lsq_execute_req_valid[slot]     = 0
            ro_inst_issued_valid[slot]      = 0
            operand_buf_valid[slot]         = 0   # clear (committed in @update_ff)

    # @update_ff: commit operand_buf_valid clears from above.
    # NOTE (ADR 0011): iq_to_exec pipeline register entries are invalidated by
    # the IQ itself (IQ §3.6), NOT by ReadOperand — the register is IQ-owned.
    # ReadOperand only clears its own operand_buf_valid[].
    for slot in 0..MaxWidth-1:
        entry_tid = operand_buf_meta[slot].tid
        if ic_squash_valid[entry_tid] and \
           operand_buf_meta[slot].seqNum > ic_squash_seqnum[entry_tid]:
            operand_buf_valid[slot] <<= 0
```

> Per ADR 0011, squashed instructions in the `iq_to_exec` pipeline register are invalidated **by the IQ** (IQ §3.6) — ReadOperand does not touch `iq_to_exec`. ReadOperand's squash handling only invalidates its own `operand_buf_valid[]` entries (above). Additionally, ReadOperand checks `fromIQ_inst[slot].isSquashed` in `phaseA_read()` (§3.1) to skip squashed entries that arrive via `fromIQ[]` — this mirrors the gem5 `isSquashed()` check in `executeInsts()` (IEW §3.4) — but in ReadOperand the check is applied at Phase A entry rather than at execute, preventing wasted PhysRegFile reads and FUPool/LSQ handoffs for already-squashed instructions. ReadOperand does **not** clear destination registers in PhysRegFile or unset Scoreboard bits during squash — that is Rename's responsibility (see [IEW_Block_Spec.md](IEW_Block_Spec.md) §3.6).

---

### 3.7 NoNeedFU / No_OpClass Handling (NOP short-circuit)

Instructions with `op_class == No_OpClass` (NoNeedFU; `fu_idx == -1`) reach ReadOperand per IQ §3.4 and gem5 `inst_queue.cc:912-939` — the IQ selects them, allocates `fu_idx = -1` (NoNeedFU), and pushes them to `fromIQ[]` like any other issued instruction. ReadOperand handles them as a short-circuit: no operand read, no FU, no LSQ — the instruction is already complete and routes directly to WriteBack's pending-WB path.

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
nop_short_circuit(slot):
    inst = fromIQ_inst[slot]
    # No operand read needed (NOPs have no sources; harmless if a source is read)
    for s in 0..MaxSrcRegs-1:
        rf_read_req_valid[slot*MaxSrcRegs + s] = 0
    # No FU, no LSQ
    fu_operand_valid[slot]          = 0
    lsq_execute_req_valid[slot]     = 0
    # Signal WriteBack: route directly to pending WB (instruction already complete)
    ro_inst_issued_valid[slot]          = 1
    ro_inst_issued_seqnum[slot]         = inst.seqNum
    ro_inst_issued_short_circuit[slot]  = 1
```

> This mirrors gem5 `iew.cc:1265-1273` where a fault-free non-mem instruction with no useful work still calls `setExecuted()` + `instToCommit()`. The NoNeedFU check is invoked at the top of `fupool_handoff`/`lsq_handoff` (§3.4/§3.5) before the fault/predicate gates: `if inst_meta.fu_idx == NoNeedFU: nop_short_circuit(slot); return`. The parent spec O3_Execution_Spec §3.1 line 233 ("IsNop → bypass IQ/LSQ") is inaccurate — NOPs/No_OpClass instructions **are** issued by the IQ (IQ §3.4, gem5 `inst_queue.cc:912-939`) and reach ReadOperand via `fromIQ[]`; they do not bypass the IQ. The parent spec should be corrected separately to match IQ §3.4 and gem5.

---

## 4. Timing

### 4.1 Pipeline Stage Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **Issue** | 1 | IQ issues and writes the bundle into its `iq_to_exec` pipeline register via `issue_req` CallerIfcCL (ADR 0011). **No `rf_read_req` at this cycle** — Phase A has not started. |
| **Execute (Phase A: read + package + handoff)** | 1 cycle after Issue (common case `issueToExecuteDelay == 1`) | `fromIQ[]` emerges (registered output of IQ's `iq_to_exec`, ADR 0011) → **Phase A start**: assert `rf_read_req_*` from `fromIQ_inst[].srcRegs[]` → `rf_read_data[]` → package operands → pre-exec fault check (§3.2) → predicate check (§3.3) → NoNeedFU short-circuit (§3.7) → FUPool handoff (§3.4) / LSQ handoff (§3.5) / WriteBack in-flight insert (§1.5) |
| **Phase A read latency** | `RF_READ_LATENCY` (0 or 1) | PhysRegFile read latency within the Execute cycle. 0 = combinational (`rf_read_data` same Execute cycle as `rf_read_req`); 1 = registered (`rf_read_data` next cycle; package+handoff at Execute+1) |

### 4.2 Phase A Latency

**Phase A latency = `RF_READ_LATENCY`** (the PhysRegFile read latency), occurring within the Execute cycle. Per ADR 0011, the `iq_to_exec` pipeline register (`issueToExecuteDelay` cycles) is owned by the IQ and carries only the instruction (DynInstWidth) — not packaged operands — from Issue to Execute.

| `RF_READ_LATENCY` | `issueToExecuteDelay` (recommended) | Phase A behavior |
|-------------------|--------------------------------------|------------------|
| 0 (combinational read) | 1 | `rf_read_req` and `rf_read_data` both in the Execute cycle (driven from `fromIQ[]`); operands packaged and handed off in the same Execute cycle (N+1) |
| 1 (registered read) | ≥ 1 | `rf_read_req` at Execute (N+D); `rf_read_data` at N+D+1; operands packaged and handed off at N+D+1 (D = `issueToExecuteDelay`) |

### 4.3 Phase A -> Phase B Handoff Timing (C1 fix: Execute-cycle read+package+handoff)

Per ADR 0011 and the C1 fix, the Issue cycle (N) only latches `iq_to_exec` (owned by IQ); **no `rf_read_req` is asserted at cycle N**. Phase A (read + package + handoff) all occurs in the Execute cycle (N+D, D = `issueToExecuteDelay`), driven from `fromIQ[]`.

```
Cycle N        (Issue):      IQ issues inst -> iq_to_exec pipeline register (IQ-owned, ADR 0011)
                                  IQ's @update_once writes the bundle via issue_req CallerIfcCL
                                  ReadOperand: NO rf_read_req, NO rf_read_data, NO handoff
                                  (Phase A has not started)

Cycle N+D      (Execute):    fromIQ[] emerges (registered output of IQ's iq_to_exec, ADR 0011)
                                  Phase A start: rf_read_req_valid[] asserted from fromIQ_inst[].srcRegs[]
                                  if RF_READ_LATENCY = 0:
                                      rf_read_data[] available same Execute cycle
                                      -> package_operands(fromIQ, rf_read_data) (§3.1)
                                      -> §3.2 pre-exec fault check -> §3.3 predicate check
                                      -> §3.4 FUPool handoff (fu_operand_*) OR
                                         §3.5 LSQ handoff (lsq_execute_req_*) OR
                                         §3.2/§3.3 short-circuit to WriteBack (ro_inst_issued_short_circuit=1) OR
                                         §3.7 NoNeedFU short-circuit (No_OpClass)
                                      -> §1.5 WriteBack in-flight insert (ro_inst_issued)
                                  if RF_READ_LATENCY = 1:
                                      rf_read_data[] available at N+D+1
                                      -> latch fromIQ[] into operand_buf at N+D (@update_ff)
                                      -> at N+D+1: package_operands(operand_buf, rf_read_data)
                                         -> §3.2/§3.3/§3.4/§3.5/§3.7 handoff (as above)

Cycle N+D+opLat (FUPool complete): FUPool -> WriteBack (fu_complete_*, ADR 0009) -- ReadOperand NOT involved
Cycle N+D+memLat (LSQ complete):   LSQ -> WriteBack (lsq_execute_resp, ADR 0009) -- ReadOperand NOT involved
```

> **ReadOperand is off the completion path.** Once the handoff is driven (Execute cycle), ReadOperand's role for that instruction ends. FUPool/LSQ signal completion directly to WriteBack (ADR 0009); WriteBack CAMs its in-flight table (inserted by `ro_inst_issued`) for the matching seqnum.

### 4.4 Per-Cycle Phase Ordering (within `tick()`)

`@update_ff` runs before `@update_once`. No interface calls inside `@update_ff`. Per ADR 0011, ReadOperand does **not** advance the `iq_to_exec` pipeline register (IQ owns and advances it via its own `@update_ff`); ReadOperand is a pure consumer of `fromIQ[]`.

```
Cycle N (tick) — Execute-cycle path (C1 fix, ADR 0011):
  Phase 1: Preparation (@update_ff)
    - (iq_to_exec NOT advanced by ReadOperand — IQ owns it per ADR 0011)
    - if RF_READ_LATENCY = 1: latch fromIQ[] into operand_buf[] for slots that
      asserted rf_read_req in the previous Execute cycle (carryover for registered read)
    - Clear operand_buf_valid for slots invalidated by squash (§3.6)
    - Clear consumed pending_* wires

  Phase 2: Phase A read + handoff (@update_once, combinational; all at Execute cycle)
    - read source operands:
        rf_read_req_valid[] = fromIQ_valid[]                      [driven from fromIQ[], C1 fix]
        rf_read_phys_reg[]  = fromIQ_inst[].srcRegs[]             [Execute cycle]
        rf_read_reg_class[] = fromIQ_inst[].srcRegClass[]
    - rf_read_data[] available same cycle (RF_READ_LATENCY = 0) or next cycle (1)
    - package_operands(fromIQ[] or operand_buf[], rf_read_data)   [§3.1]
    - §3.2 pre-exec fault check -> §3.3 predicate check -> §3.7 NoNeedFU short-circuit
    - §3.4 FUPool handoff (fu_operand_*) OR
      §3.5 LSQ handoff (lsq_execute_req_*) OR
      §3.2/§3.3/§3.7 short-circuit to WriteBack (ro_inst_issued_short_circuit=1)
    - §1.5 WriteBack in-flight insert (ro_inst_issued)
```

**Phase ordering constraints:**

| Constraint | Rationale |
|-----------|-----------|
| `@update_ff` (operand_buf latch + squash clear) before `@update_once` (read + handoff) | operand_buf must hold this cycle's latched `fromIQ[]` before `@update_once` packages from it (RF_READ_LATENCY = 1 path); squash clears must propagate before the handoff decision |
| `rf_read_req` (Execute cycle, from `fromIQ[]`) before `rf_read_data` (Execute or Execute+1) | PhysRegFile read latency — `rf_read_data` is available `RF_READ_LATENCY` cycles after `rf_read_req` (C1 fix: both timing references anchored at Execute, not Issue) |
| Pre-exec fault check (§3.2) before FUPool handoff (§3.4) | Faulted non-mem instructions must not consume FU resources |
| Predicate check (§3.3) before FUPool handoff (§3.4) | Predicate-false instructions must not compute (no useful work) |
| NoNeedFU short-circuit (§3.7) before FUPool/LSQ handoff | No_OpClass instructions have no FU/LSQ work; must short-circuit to WriteBack to avoid spurious handoffs |
| `ro_inst_issued` (in-flight insert) in the same Execute cycle as the handoff | WriteBack's in-flight table must contain the seqnum before FUPool/LSQ completion arrives (ADR 0009) |

### 4.5 Combinational vs. Registered Signal Classification

| Category | Timing | Examples |
|----------|--------|----------|
| `issue_req` CallerIfcCL (IQ → ReadOperand, ADR 0011) | CallerIfcCL call (IQ is caller; pushes bundle to IQ-owned `iq_to_exec` register at Issue cycle) | `issue_req` (carries `fromIQ_valid[]`, `fromIQ_inst[]`, `fromIQ_fu_idx[]` payload) |
| `iq_to_exec` pipeline register (IQ-owned, ADR 0011) | Registered (`issueToExecuteDelay`) — owned and advanced by IQ, **not** ReadOperand | `fromIQ[]` (Execute-cycle registered output) |
| `rf_read_req_*` (ReadOperand → PhysRegFile) | Combinational (**Execute cycle**, driven from `fromIQ[]`; C1 fix) | `rf_read_req_valid`, `rf_read_phys_reg`, `rf_read_reg_class` |
| `rf_read_data_*` (PhysRegFile → ReadOperand) | Combinational (0) or registered (1) per `RF_READ_LATENCY` | `rf_read_data` |
| `fu_operand_*` (ReadOperand → FUPool, ADR 0012 pure-compute) | Combinational (Execute cycle) | `fu_operand_valid`, `fu_operand_data`, `fu_op_class`, `fu_inst_seqnum`, `fu_inst_tid`, `fu_dest_reg_ids`, `fu_dest_count`, `fu_fu_idx` |
| `lsq_execute_req_*` (ReadOperand → LSQ) | Combinational (Execute cycle) | `lsq_execute_req_valid`, `lsq_execute_is_load`, `lsq_execute_inst`, `lsq_execute_base_data`, `lsq_execute_store_data` |
| `ro_inst_issued_*` (ReadOperand → WriteBack) | Combinational (Execute cycle) | `ro_inst_issued_valid`, `ro_inst_issued_seqnum`, `ro_inst_issued_short_circuit` |
| `ic_squash_*` (IEW Control → ReadOperand) | Registered (`commitToIEWDelay`) | `ic_squash_valid`, `ic_squash_seqnum`, `ic_drain` |

---

## 5. Major Data Flows

### 5.1 IQ Issue → rf_read → Package → FUPool Handoff (non-memory phased path)

```
IQ.select + FUPool.alloc (Issue cycle, N)
    ↓ issue_req CallerIfcCL (IQ pushes bundle to IQ-owned iq_to_exec, ADR 0011)
    ↓ IQ's @update_once writes bundle into iq_to_exec (IQ-owned; ReadOperand does NOT touch it)
    ↓ (issueToExecuteDelay cycles elapse — D = issueToExecuteDelay)
    ↓
ReadOperand.phaseA_read (Execute cycle, N+D; C1 fix — all from fromIQ[])
    ├─→ rf_read_req_valid[] = fromIQ_valid[]      [combinational, Execute cycle, C1 fix]
    ├─→ rf_read_phys_reg[]  = fromIQ_inst[].srcRegs[]
    └─→ rf_read_reg_class[] = fromIQ_inst[].srcRegClass[]
    ↓
PhysRegFile.readReg (combinational or +RF_READ_LATENCY)
    ↓ rf_read_data[]                              [Phase A output, Execute cycle or Execute+1]
    ↓
ReadOperand.package_operands (Execute cycle, from fromIQ[] / operand_buf[] if RF_READ_LATENCY=1)
    ├─→ select dataclass by category              [IntAluRROperands / BranchOperands / ...]
    └─→ operand_buf[slot] = packaged operands (latched @update_ff only if RF_READ_LATENCY=1)
    ↓
ReadOperand §3.2 pre-exec fault check
    ├─→ fault + non-mem? → §3.2 short-circuit to WriteBack (skip FUPool)
    └─→ no fault (or mem) → continue
    ↓
ReadOperand §3.3 predicate check
    ├─→ !readPredicate()? → §3.3 forwardOldRegs + short-circuit to WriteBack (skip FUPool)
    └─→ predicate true → continue
    ↓
ReadOperand §3.7 NoNeedFU short-circuit
    ├─→ op_class == No_OpClass (fu_idx == -1)? → short-circuit to WriteBack (skip FUPool)
    └─→ has FU → continue
    ↓
ReadOperand §3.4 FUPool handoff (Execute cycle, ADR 0012 pure-compute)
    ├─→ fu_operand_valid, fu_operand_data[MaxSrcRegs], fu_op_class,
    │   fu_inst_seqnum, fu_inst_tid, fu_dest_reg_ids[MaxDestRegs], fu_dest_count, fu_fu_idx
    │   (no DynInst, no monolithic flag — ADR 0012)
    └─→ ro_inst_issued_valid, ro_inst_issued_seqnum, ro_inst_issued_short_circuit=0
    ↓
FUPool Phase B compute (N+D+opLatency, ADR 0006)
    └─→ fu_complete_result_data[MaxDestRegs] → WriteBack (ADR 0009, bypasses ReadOperand)
```

### 5.2 Memory Ops → LSQ Handoff (Phase B2 entry)

```
IQ.select + FUPool.alloc (Issue cycle, N)
    ↓ issue_req CallerIfcCL (carries IsLoad/IsStore/IsAtomic/IsStoreConditional; ADR 0011)
    ↓ IQ's @update_once writes bundle into iq_to_exec (IQ-owned; ReadOperand does NOT touch it)
    ↓ (issueToExecuteDelay cycles elapse — D = issueToExecuteDelay)
    ↓
ReadOperand.phaseA_read (Execute cycle, N+D; C1 fix — all from fromIQ[])
    └─→ rf_read_req for base (+ store data) source operands, driven from fromIQ_inst[].srcRegs[]
    ↓
PhysRegFile.readReg
    ↓ rf_read_data[]                              [base addr source, store data source; Execute cycle or Execute+1]
    ↓
ReadOperand.package_operands (Execute cycle, from fromIQ[] / operand_buf[] if RF_READ_LATENCY=1)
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
ReadOperand Phase A (Execute cycle, from fromIQ[]; C1 fix)
    ↓ fromIQ[] + rf_read_data[]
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
    ↓ NO
§3.7: op_class == No_OpClass (fu_idx == -1)?
    └─→ YES: NoNeedFU short-circuit (no FU/LSQ work — NOP/seed inst)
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
    └─→ (iq_to_exec invalidation is the IQ's responsibility — IQ owns the register per ADR 0011;
         ReadOperand only gates its own combinational handoff outputs and clears operand_buf)
    ↓
(No FUPool/LSQ/PhysRegFile cleanup by ReadOperand — FUPool eager-frees via ic_squash directly,
 Rename handles PhysRegFile/Scoreboard rollback, LSQ handles its own squash, IQ invalidates iq_to_exec)
```

---

## 6. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `MaxWidth` | compile-time | Max pipeline width; bounds the number of ReadOperand issue/execute slots |
| `MaxSrcRegs` | compile-time (3–4, ISA-dependent) | Max source registers per instruction — sizes `rf_read_req_*` and `fu_operand_data[MaxSrcRegs]` arrays |
| `MaxDestRegs` | compile-time (2–4, ISA-dependent) | Max destination registers per instruction — bounds `fu_dest_count` and `fu_dest_reg_ids[MaxDestRegs]` (ADR 0012) |
| `MaxDataWidth` | compile-time | Max operand data bus width across all register classes (Int/Float/Vec/CC/VecElem/VecPred/Mat). Sizes `rf_read_data`, `fu_operand_data`, `lsq_execute_base_data`, `lsq_execute_store_data` (M5). See [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §7 — scalar classes use only the low `DataWidth[class]` bits |
| `MaxThreads` | compile-time | Max hardware thread count — sizes `ic_squash_valid[MaxThreads]` and `fu_inst_tid[MaxWidth]` (ADR 0012) |
| `RF_READ_LATENCY` | 0 | PhysRegFile read latency: 0 (combinational) or 1 (registered). 0 = `rf_read_data` and handoff both in the Execute cycle; 1 = `rf_read_data` at Execute+1, handoff at Execute+1 (operand_buf latches `fromIQ[]` at Execute). This is the **Phase A latency** within the Execute cycle |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (`iq_to_exec` depth, IQ-owned per ADR 0011). Carries only issued instructions (DynInstWidth + fu_idx) from Issue to Execute — **not** packaged operands (operands are read at Execute from PhysRegFile). For `issueToExecuteDelay > 1`, the CL model adds 1 extra cycle vs gem5 (CallerIfcCL hop, ADR 0011) |
| `commitToIEWDelay` | — | Pipeline register delay Commit→IEW (backward bus); bounds `ic_squash` arrival latency at ReadOperand |
| `PhasedCompatibleCategories` | see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.1 | Categories using the phased path (INT_ALU_*, LUI_AUIPC, BRANCH, JUMP_*, FPU_*, LSU_INT/FLOAT_LOAD/STORE). ReadOperand packages these into typed dataclasses for FUPool/LSQ handoff |
| `PhasedPhaseB2Categories` | LSU_* categories | Categories requiring Phase B2 (memory access via LSQ) — ReadOperand drives `lsq_execute_req` for these instead of `fu_operand_*` |

> **No `MonolithicFallbackCategories` parameter (ADR 0012).** Round 2 carried a `MonolithicFallbackCategories` list (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_*) with a `monolithic` flag on the `fu_operand` interface. ADR 0012 removes this entirely: all FU operations use pure `compute(operands)` — 9 of the 10 former-fallback categories are pure-able (side effects handled by WriteBack/LSQ), and SYSTEM_PRIV traps are detected by `compute()` (returns `trap_detect`) and executed at Commit. The `fu_operand` interface carries no `DynInst` and no `monolithic` flag.

### 6.1 Validation Constraints

```
assert(MaxSrcRegs >= max_src_regs_for_any_phased_category)
assert(issueToExecuteDelay >= 1)
assert(RF_READ_LATENCY in {0, 1})
assert(MaxWidth >= issueWidth)         # ReadOperand slots >= IQ issue bandwidth
assert(NumPhysRegFileReadPorts >= MaxWidth * MaxSrcRegs)   # per-class budget, see PhysRegFile §1
assert(MaxDataWidth >= max(DataWidth[class] for class in RegClass))   # M5: data bus wide enough for any class
```

---

## 7. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| **Combinational read + package** (`phaseA_read`, `package_operands`, handoff decision) | `@update_once` — pure combinational logic reading `fromIQ[]` + `rf_read_data[]` (Execute cycle, C1 fix) and driving `fu_operand_*` / `lsq_execute_req_*` / `ro_inst_issued_*`. No `iq_issue_*` wires are consumed (H1: IQ↔ReadOperand is CallerIfcCL `issue_req`, ADR 0011) |
| **Pipeline register advance** (`iq_to_exec`) | **ReadOperand does NOT advance `iq_to_exec`** — IQ owns and advances the register via its own `@update_ff` (ADR 0011). ReadOperand is a pure consumer of the registered output `fromIQ[]` (Execute cycle). No `@update_ff` logic in ReadOperand touches `iq_to_exec` |
| **Operand buffer latch** (`operand_buf`, `predicate_cache`, `fault_buf`) | `@update_ff` — **`RF_READ_LATENCY = 0`**: combinational pass-through (no latch; `package_operands` reads `fromIQ[]` + `rf_read_data[]` directly in `@update_once`, handoff same Execute cycle). **`RF_READ_LATENCY = 1`**: 1-cycle staging latch — `@update_ff` latches `fromIQ[]` (inst metadata + fu_idx) into `operand_buf[]` at the Execute cycle so that next cycle's `@update_once` can package `operand_buf[]` + `rf_read_data[]` and drive the handoff at Execute+1 (L3) |
| **Squash invalidation** | `@update_ff` — clear `operand_buf_valid[]` for squashed seqnums at the clock edge (§3.6). **`iq_to_exec` invalidation is the IQ's responsibility** (IQ owns the register per ADR 0011); ReadOperand only gates its own combinational handoff outputs and clears its own `operand_buf` |
| **`pending_*` for buffered handoffs** | ReadOperand uses `pending_*` combinational wires (Layer 1) for the handoff signals (`fu_operand_*`, `lsq_execute_req_*`, `ro_inst_issued_*`) when the consumer is a `CalleeIfcCL` block; these are cleared by `@update_ff` after the consumer latches them. When the consumer takes wires directly (valid/data buses), `pending_*` is not needed — the wires are driven combinationally in `@update_once` |
| **Caller interface calls to PhysRegFile** (`readReg`) | `@update_once` (combinational Phase A read) — `readReg` is a pure combinational `CalleeIfcCL` method (see [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §4.1) |
| **`@update_ff` runs BEFORE `@update_once`** | No interface calls inside `@update_ff` (PyMTL3 rule). ReadOperand's `@update_ff` performs: (a) `operand_buf[]` latch of `fromIQ[]` for the `RF_READ_LATENCY = 1` carryover path, (b) squash-driven `operand_buf_valid[]` clears (§3.6), (c) `pending_*` wire clears. These all commit before `@update_once` reads `fromIQ[]` + `operand_buf[]` + `rf_read_data[]` to drive the Execute-cycle handoff. (Note: IQ's `@update_ff` advances `iq_to_exec` independently — ReadOperand does not participate) |
| **IQ→ReadOperand interface is CallerIfcCL (H1, ADR 0011)** | ReadOperand is the **consumer** of IQ's `issue_req` `CallerIfcCL` (IQ is the caller; it pushes the issued bundle into the IQ-owned `iq_to_exec` register at Issue cycle). ReadOperand reads the registered output `fromIQ[]` (Execute cycle) — it does **not** expose a `CalleeIfcCL` to IQ, and IQ does **not** drive `iq_issue_*` as raw wires into ReadOperand (H1 fix: wire-based interface replaced by CallerIfcCL). ReadOperand does make `CallerIfcCL` calls into PhysRegFile (`readReg`) and drives wires toward FUPool/LSQ/WriteBack |
| **No callee interface** | ReadOperand is a **caller-only** datapath block for its producers/consumers (makes `CallerIfcCL` `readReg` calls into PhysRegFile; drives wires toward FUPool/LSQ/WriteBack). It exposes no `CalleeIfcCL`. IEW Control drives `ic_squash` as wires (control-plane broadcast, ADR 0007) |
| **Reset** | `s.reset` (implicit PyMTL3 power-on reset) clears `operand_buf_valid[]` to 0 (all slots invalid). It does **not** touch `iq_to_exec` (IQ owns and resets that register, ADR 0011). No explicit reset signal is exposed — ReadOperand has no FSM state to reset beyond the operand buffer |

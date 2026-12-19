# ReadOperand Block — Block Specification

> **Parent spec:** [O3_Execution_Spec.md](O3_Execution_Spec.md)
> **Sibling specs (datapath):** [FUPool_Block_Spec.md](FUPool_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md), [WriteBack_Block_Spec.md](WriteBack_Block_Spec.md)
> **Sibling specs (control plane):** [IEW_Block_Spec.md](IEW_Block_Spec.md), [IQ_Block_Spec.md](IQ_Block_Spec.md)
> **Sibling specs (shared):** [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md), [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md)
> **Child specs:** none (leaf datapath block)
> **Architectural ADRs:** [ADR 0006 — FUPool owns Phase B compute](../changes/o3_execute/adr/0006-fupool-owns-phase-b-compute.md), [ADR 0007 — IEW control/datapath split](../changes/o3_execute/adr/0007-iew-control-datapath-split.md), [ADR 0009 — FUPool completion via WriteBack](../changes/o3_execute/adr/0009-fupool-completion-via-writeback.md), [ADR 0011 — IQ owns iq_to_exec](../changes/o3_execute/adr/0011-iq-owns-iq-to-exec.md), [ADR 0012 — Pure compute, trap at Commit](../changes/o3_execute/adr/0012-pure-compute-trap-at-commit.md)
> **pyisa integration ADRs:** [pyisa ADR 0002 — Scope Boundary (compute() produces only source-operand-dependent values; Instruction object reference on `fu_operand`/`iq_to_exec`)](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md)
> **gem5 reference:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (Phase A logic extracted from `executeInsts()`, iew.cc:1265-1273)

ReadOperand is the **Phase A owner** of the O3 execution datapath. It receives issued instructions from the IQ (registered through the `iq_to_exec` pipeline register), reads source operand values from the PhysRegFile, packages them into typed `Operands` dataclasses (see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3), performs the pre-execution fault short-circuit and predicate-false `forwardOldRegs` handling that used to live in IEW `executeInsts()` (iew.cc:1265-1273), and hands the packaged operands off to the FUPool (Phase B) for compute and to the LSQ (Phase B2) for memory access. Per ADR 0006, FUPool owns Phase B; per ADR 0007, ReadOperand is a datapath sibling of FUPool/LSQ/WriteBack (a child of the O3 Execution block, **not** a child of IEW). ReadOperand owns Phase A only — it has no compute logic and no PhysRegFile write port. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the `iq_to_exec` and `fu_operand` bundles carry the **pyisa Instruction object reference** (not a `DynInst`); instruction metadata (`op_class`, `seqNum`, `tid`, `srcRegSpecs`, `destRegSpecs`, `csr_num`, ...) is read from the object by the consuming block. ReadOperand reads `inst.srcRegSpecs`/`inst.numSrcRegs` from the object to allocate PhysRegFile read ports, and reads CSR value(s) via a CSR read port (§1.7) for CSR/VSETVL/SYSTEM_PRIV categories so they can be packaged into the Operands dataclass and passed to `compute()`.

---

## 0. Variant

Variant: LSQv2 variant declared at Block §0 (Variant statement); this file's §0/§§ structure and §9.2 follow that declaration.

---

## 1. Interfaces and Signals

ReadOperand is a **datapath block** with five producer/consumer interfaces plus one control input from IEW Control. It consumes `fromIQ[]` (the registered output of the IQ-owned `iq_to_exec` pipeline register, per ADR 0011) and makes `CallerIfcCL` calls into PhysRegFile (read); it produces valid/data wires toward FUPool, LSQ, and WriteBack. Per ADR 0011, the `iq_to_exec` pipeline register (depth `issueToExecuteDelay`) is owned and advanced by the IQ, not ReadOperand.

### 1.1 IQ → ReadOperand: `fromIQ[]` (Registered, CallerIfcCL; ADR 0011)

Carries issued instructions from the IQ. The IQ performs wakeup→select→FU-alloc internally (see [IQ_Block_Spec.md](IQ_Block_Spec.md) §3) and pushes the issued bundle via its `issue_req` `CallerIfcCL` interface. Per ADR 0011, **the IQ owns the `iq_to_exec` pipeline register**: IQ's `@update_once` writes the bundle into the register at cycle N (Issue cycle); ReadOperand consumes `fromIQ[]` — the registered output — at cycle N+1 (Execute cycle). Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the `iq_to_exec` bundle carries **ONLY the pyisa Instruction object reference** (plus the IQ-allocated `fu_idx`, the `squashed` lazy-squash flag, and the `instList_idx` for instList lifecycle — these are control-plane/routing signals, not instruction metadata). No `seqNum`/`tid`/`op_class`/`category`/`flags` Bits wires cross the IQ→ReadOperand boundary: ReadOperand reads `inst.srcRegSpecs`/`inst.numSrcRegs` from the object to allocate PhysRegFile read ports, and reads `inst.csr_num`/`inst.category`/`inst.op_class`/etc. from the object at Phase A as needed. ReadOperand does **not** own or advance the `iq_to_exec` register; it is a pure consumer of `fromIQ[]`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fromIQ_valid[MaxWidth]` | MaxWidth | IQ → RO | Per-slot issue valid (Execute cycle, registered output of IQ's `iq_to_exec` per ADR 0011) |
| `fromIQ_inst[MaxWidth]` | InstRefWidth each | IQ → RO | **pyisa Instruction object reference** (pyisa ADR 0002). In CL simulation, a Python reference; in RTL, micro-op bits (decoded fields). Carries all decode-scope metadata on the object: `seqNum`, `tid`, `pc`, `op_class`, `category`, `srcRegSpecs`/`numSrcRegs`, `destRegSpecs`/`numDestRegs`, `csr_num`, flags (IsLoad/IsStore/IsAtomic/IsStoreConditional/IsBarrier/IsNop), predicate ref, fault. ReadOperand reads `srcRegSpecs`/`numSrcRegs` from the object to drive `rf_read_req` (§1.2), and reads `csr_num`/`category` from the object to drive the CSR read port (§1.7). NOT a `DynInst` — no rename maps, no speculative state, no `ExecContext`, no `execute()` (pyisa ADR 0002) |
| `fromIQ_fu_idx[MaxWidth]` | FUIdxWidth each | IQ → RO | FU index allocated by the IQ (correlates the FUPool handoff) — control-plane routing signal, registered alongside each instruction (NOT instruction metadata) |
| `fromIQ_squashed[MaxWidth]` | MaxWidth | IQ → RO | **Lazy-squash flag** (pyisa ADR 0002). Set at issue time by the IQ's lazy-squash check (`inst.seqNum > squash_boundary[inst.tid]`, read from the object). When `=1`: the IQ still issued the instruction (so completion/wakeup propagation can flow through FUPool/WriteBack), but ReadOperand should pass the flag through to FUPool on `fu_operand` (§1.3) so FUPool bypasses `compute()`. Distinct from `ic_squash` (§1.6), which arrives post-issue from IEW Control for full-pipeline-flush squashes |
| `fromIQ_inst_list_idx[MaxWidth]` | InstListIdxWidth each | IQ → RO | **instList entry index** (pyisa ADR 0002). Carried from the IQ's `issue_req` bundle. ReadOperand forwards it on `fu_operand` (§1.3) so FUPool can emit `fu_or_lsq_done_idx` at completion to release the instList entry (drop the Instruction object reference → Python GC frees it). NOT a seqnum; this is for instList lifecycle management |

> **Update (ADR o3_execute 0028, 2026-07-23):** The `fromIQ_inst_list_idx[MaxWidth]` signal in the table above is **eliminated**. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted, Combined IQ Entry), the IQ entry itself is the instruction object holder and is deallocated at issue time when the entry is freed; there is no separate instList, so no `instList_idx` crosses the IQ→ReadOperand boundary. The downstream `fu_or_lsq_done_idx` feedback path from FUPool/LSQ to IQ is also eliminated (see §1.3 below and FUPool §1.9). The mention of `fromIQ_inst_list_idx` in the "Object reference only" note further below (as one of "the only Bits wires on `fromIQ[]`") is likewise stale post-0028. The signal descriptions above/below are retained as the pre-0028 model.

> Per ADR 0011, the `iq_to_exec` pipeline register is owned by the IQ; `fromIQ[]` is its registered output (Execute cycle, available cycle N+1 after IQ writes at cycle N). Phase A `rf_read_req` is asserted combinationally from `fromIQ[]` (the register output) in the Execute cycle; the Issue cycle merely latches the issued bundle (pushed via IQ's `issue_req` CallerIfcCL, H1) into `iq_to_exec` (owned by IQ per ADR 0011). No `iq_issue_*` raw wires cross the IQ→ReadOperand boundary (H1 fix). Operand packaging and Phase B/B2 handoff happen combinationally in the same Execute cycle (see §3.1, §4). For `issueToExecuteDelay > 1`, the CL model adds 1 extra cycle vs gem5 (the CallerIfcCL hop) — see ADR 0011.

> **Object reference only on `iq_to_exec` (pyisa ADR 0002):** the `iq_to_exec` register does NOT carry `seqNum`/`tid`/`op_class`/`category`/`flags` as separate Bits wires. All instruction metadata is on the pyisa Instruction object, which is a Python reference flowing through the pipeline register in CL simulation (in RTL, these would be micro-op bit bundles). ReadOperand reads whatever fields it needs (`srcRegSpecs`, `numSrcRegs`, `csr_num`, `category`, `op_class`, `readPredicate()`, `fault`, `isMemRef()`) directly from the object at Phase A. The only Bits wires on `fromIQ[]` are control/routing signals: `fromIQ_valid`, `fromIQ_fu_idx`, `fromIQ_squashed`, `fromIQ_inst_list_idx`.

### 1.2 ReadOperand → PhysRegFile: `rf_read` (Combinational, Execute cycle)

ReadOperand is the **consumer** of PhysRegFile read ports. Per [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §1, reads are combinational `CalleeIfcCL` `readReg()` calls indexed by physical register ID. ReadOperand drives one read request per source operand per issued slot. The physical register IDs and register classes are read from the pyisa Instruction object's `srcRegSpecs[]` (per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md) — no `srcRegs[]` Bits wire on `fromIQ[]`); ReadOperand iterates `s in 0..inst.numSrcRegs-1` (also from the object) to drive the per-source-operand read requests. The PhysRegFile is the producer of `rf_read_data`; ReadOperand is the consumer.

| Signal / Method | Width | Direction | Description |
|------------------|-------|-----------|-------------|
| `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) | RO → PRF | Per-source-operand read request valid (Execute cycle, driven from `fromIQ[]`; enabled for `s < inst.numSrcRegs` read from the object) |
| `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | RO → PRF | Physical source register per operand (from `inst.srcRegSpecs[s]` read off the object — pyisa ADR 0002) |
| `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | RO → PRF | Register class (Int/Float/Vec/...) — routes to the correct sub-file read port (from `inst.srcRegSpecs[s].regClass` on the object) |
| `rf_read_ready` | 1 | PRF → RO | Read-port backpressure (stalls Phase A when deasserted; default tied to 1 — see PhysRegFile §1) |
| `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × MaxDataWidth | PRF → RO | Source data, available `RF_READ_LATENCY` cycles after request (0 = same cycle, 1 = next cycle). All operand data buses are `MaxDataWidth`-wide (PhysRegFile §7) to accommodate any register class without truncation; scalar classes use only the low `DataWidth[class]` bits |

> **No value-bypass from PhysRegFile.** Same-cycle producer→dependent wakeup is via the Scoreboard's readiness-bypass (see [CONTEXT.md](../changes/o3_execute/CONTEXT.md)); PhysRegFile writes are registered and visible only next cycle. A dependent issued in cycle N reads PhysRegFile in cycle N+1 (via `fromIQ[]`, the registered output of IQ's `iq_to_exec` per ADR 0011), by which time the registered write has committed — so no value-bypass is required for correctness. This invariant is preserved unchanged from the monolithic IEW spec (former §1.3).

### 1.3 ReadOperand → FUPool: `fu_operand` (Combinational, Execute cycle)

ReadOperand is the **producer** of the Phase B compute request; FUPool is the **consumer** (per ADR 0006). Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the `fu_operand` bundle carries the **pyisa Instruction object reference + source operand data values + CSR value** (and the `squashed`/`fu_idx`/`instList_idx` control/routing flags). It does **NOT** carry `op_class`, `dest_reg_ids`, `seqnum`, or `tid` as Bits wires — FUPool/WriteBack read those directly from the object reference where needed (e.g., FUPool reads `inst.op_class` for cluster selection + `inst.compute(operands)` dispatch; FUPool reads `inst.seqNum` for `completionSeqNum[fu]`; WriteBack reads `inst.destRegSpecs`/`inst.numDestRegs` from the same object reference that arrives on `fu_complete`). One set of signals per Execute-slot; only slots that pass the Phase A gate (not pre-exec-faulted, not predicate-false — see §3.2, §3.3) assert `fu_operand_valid`. Squashed-flagged instructions (lazy squash, §1.1) still assert `fu_operand_valid` so FUPool can complete them for wakeup propagation.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fu_operand_valid[MaxWidth]` | MaxWidth | RO → FUPool | Per-slot Phase B handoff valid (Execute cycle). Asserted for non-memory, non-faulted, predicate-true instructions (NoNeedFU slots excluded — §3.7). **Also asserted for squashed-flagged instructions** (`fromIQ_squashed=1`) so FUPool can bypass `compute()` and still emit `fu_complete` for wakeup propagation (§3.4) |
| `fu_operand_inst[MaxWidth]` | InstRefWidth each | RO → FUPool | **pyisa Instruction object reference** (pyisa ADR 0002). Same object reference that arrived on `fromIQ_inst[]` (§1.1), forwarded unchanged. FUPool reads `inst.op_class` (cluster selection + latency), `inst.seqNum` (completion routing via `completionSeqNum[fu]`, ADR 0009; squash matching), `inst.tid` (per-thread tracking), `inst.destRegSpecs`/`inst.numDestRegs` (forwarded to WriteBack via the same object reference on `fu_complete`), and calls `inst.compute(operands)` directly (no `opClass→compute_func` registry, pyisa ADR 0002). NOT a `DynInst` — no `ExecContext`, no `monolithic` flag (ADR 0012) |
| `fu_operand_data[MaxWidth][MaxSrcRegs]` | MaxWidth × MaxSrcRegs × MaxDataWidth | RO → FUPool | **Source operand data values** (pyisa ADR 0002). Packaged source operand values arrayed per `MaxSrcRegs`, each `MaxDataWidth`-wide. FUPool indexes by the op's actual source count (`inst.numSrcRegs` read from the object). `MaxDataWidth`-wide to accommodate any register class (M5). Don't-care for squashed-flagged instructions (FUPool bypasses `compute()`) |
| `fu_operand_csr_val[MaxWidth]` | MaxWidth × CsrDataWidth | RO → FUPool | **CSR value** read via the CSR read port (§1.7) at Phase A, indexed by `inst.csr_num` from the object. Passed to `compute()` via the Operands dataclass (e.g., `CsrOperands.csr_val` for CSR ops; `VsetvlOperands(old_vl, old_vtype, ...)` for VSETVL; `SystemPrivOperands(priv_mode, mepc, sepc, ...)` for SYSTEM_PRIV — see §3.1 dataclass table). Valid only for CSR/VSETVL/SYSTEM_PRIV categories; don't-care otherwise and for squashed-flagged instructions |
| `fu_operand_squashed[MaxWidth]` | MaxWidth | RO → FUPool | **Squashed-bypass flag passthrough** (pyisa ADR 0002). Forwarded from `fromIQ_squashed[]` (§1.1). When `=1`: FUPool SKIPS `inst.compute(operands)` (no actual computation) but still sends `fu_complete` to WriteBack with `fu_complete_squashed=1` (WriteBack skips PhysRegFile write but still calls `wakeDependents`), and still emits `fu_or_lsq_done_idx` to the IQ for instList entry release. ReadOperand still reads source operands normally (simpler control — see §3.1) — FUPool ignores `fu_operand_data`/`fu_operand_csr_val` for squashed instructions |
| `fu_operand_inst_list_idx[MaxWidth]` | InstListIdxWidth each | RO → FUPool | **instList entry index** (pyisa ADR 0002). Forwarded from `fromIQ_inst_list_idx[]` (§1.1). FUPool latches it in `completionInstListIdx[fu]` and emits it on `fu_or_lsq_done_idx` at completion — used by the IQ to release the instList entry (drop the Instruction object reference → Python GC frees it). NOT a seqnum; this is for instList lifecycle management |
| `fu_fu_idx[MaxWidth]` | FUIdxWidth each | RO → FUPool | FU index (carried through from `fromIQ_fu_idx`) — control-plane routing signal, identifies the allocated FU for the compute dispatch; correlates the issue-time `getUnit` allocation with the Execute-time compute request |

> **Update (ADR o3_execute 0028, 2026-07-23):** The `fu_operand_inst_list_idx[MaxWidth]` signal in the table above is **eliminated**. Per [ADR 0028](../changes/o3_execute/adr/0028-combined-iq-entry-wakeup-interface.md) (Accepted, Combined IQ Entry), the separate instList is removed; FUPool no longer latches `completionInstListIdx[fu]` and no longer emits `fu_or_lsq_done_idx` at completion (see FUPool §1.9). ReadOperand no longer forwards `instList_idx` on `fu_operand`. The `fu_operand_squashed` row's reference to "still emits `fu_or_lsq_done_idx` to the IQ for instList entry release" is likewise stale post-0028. The signal descriptions above are retained as the pre-0028 model.

> The handoff is combinational in the Execute cycle: ReadOperand packages the `Operands` dataclass (see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3) from `rf_read_data` + `csr_read_data`, selects the dataclass variant by `inst.category` (read from the object), and drives `fu_operand_data` + `fu_operand_csr_val` + the object reference + control flags. Per ADR 0012, all FU operations use pure `compute(operands)` — per pyisa ADR 0002, the `fu_operand` interface carries **only `{object reference, source_operands[MaxSrcRegs], csr_val, squashed, fu_idx, instList_idx}`** as Bits-relevant content; **no `DynInst`, no `ExecContext`, no `monolithic` flag, and no `op_class`/`dest_reg_ids`/`seqnum`/`tid` as separate Bits wires** cross the RO→FUPool boundary (those are read from the object by the consumer). SYSTEM_PRIV traps are unconditional (detected at decode, type carried by `op_class`); operand-dependent faults (illegal SRET from U-mode, misaligned EA, div-by-zero) are detected by `compute()` returning `fault_detect`/`fault_type` (pyisa ADR 0002 refines ADR 0012). FUPool latches the request into its FU pipeline and produces `fu_complete_result_data[MaxDestRegs]` at N+opLatency (ADR 0002, ADR 0006). ReadOperand does **not** wait for FUPool completion — completion routes FUPool→WriteBack (ADR 0009), bypassing ReadOperand.

> `fu_fu_idx` is carried through from IQ allocation (§1.1). For **non-pipelined** FUs, `unitBusy` stays set until completion (FUPool §2.5.1), so the `fu_idx` correlation is stable. For **pipelined** FUs, the FU may be freed (`freeUnitNextCycle`, IQ §3.5) and reallocated before this instruction reaches Execute; FUPool matches the compute request to its shift-register pipeline via `inst.seqNum` (read from the object reference, NOT a separate `fu_inst_seqnum` Bits wire — pyisa ADR 0002), per FUPool §2.5.2. ReadOperand merely forwards `fu_fu_idx` + the object reference — it does not track FU liveness (L5).

### 1.4 ReadOperand → LSQ: `lsq_execute_req` (Combinational, Execute cycle)

For memory instructions (loads, stores, atomics, SC), ReadOperand drives the LSQ execute request to enter Phase B2. The LSQ owns Phase B2 (D-Cache access); ReadOperand hands off the **pyisa Instruction object reference** + base/store-data operand values and the LSQ performs the access. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the LSQ reads `inst.seqNum`/`inst.pc`/`inst.IsLoad`/`inst.IsStore`/`inst.IsAtomic`/`inst.IsStoreConditional`/`inst.srcRegSpecs`/`inst.destRegSpecs`/etc. directly from the object reference — no `seqNum`/`tid`/`op_class`/`category`/`flags` Bits wires on `lsq_execute_req`. Authoritative LSQ-side timing is [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §3.1 and the sub-block §4s (v1 §4.1 folded there at the cutover, ADR 0043).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `lsq_execute_req_valid[MaxWidth]` | MaxWidth | RO → LSQ | Per-slot Phase B2 entry valid (Execute cycle). Asserted for IsLoad/IsStore/IsAtomic/IsStoreConditional instructions that pass the Phase A gate (not pre-exec-faulted, predicate-true) |
| `lsq_execute_is_load[MaxWidth]` | MaxWidth | RO → LSQ | 1 = load (incl. LR), 0 = store/AMO/SC (read from `inst.IsLoad` on the object) |
| `lsq_execute_inst[MaxWidth]` | InstRefWidth each | RO → LSQ | **pyisa Instruction object reference** (pyisa ADR 0002). Same object reference that arrived on `fromIQ_inst[]` (§1.1), forwarded unchanged. LSQ reads `inst.seqNum`/`inst.pc`/`inst.IsLoad`/`inst.IsStore`/`inst.IsAtomic`/`inst.IsStoreConditional`/`inst.srcRegSpecs`/`inst.destRegSpecs`/etc. directly from the object. NOT a `DynInst` |
| `lsq_execute_base_data[MaxWidth]` | MaxDataWidth | RO → LSQ | Base-address source operand value (read from PhysRegFile in Phase A) — LSQ computes effective address in Phase B |
| `lsq_execute_store_data[MaxWidth]` | MaxDataWidth | RO → LSQ | Store data operand value (read from PhysRegFile in Phase A); valid only for stores/AMOs |

**The vector operand set — the gather/scatter enabler (ADR 0043 §1 "Operand delivery (the B-6 fix, cflow form)", §20 G-7).** The scalar rows above carry one base value and one store-data value; a vector memory op needs five, because a `STRIDED` stride, an `INDEXED` gather/scatter index, and the load-side mask and merge template are all register values the LSQ is forbidden to fetch for itself (Q-2/B-6: VectorLSQ/LoadUnit/StoreUnit never read a register and never use a dispatch-time register value for addressing). ADR 0043 §1 therefore routes all five through **this Phase A read** and onto the vector execute ports, symmetric with the frozen vector `execute_store_data` producer — ADR §1 calls that delivery path the gather/scatter enabler, and without it no `INDEXED` address can be formed anywhere downstream. The ruled payload shapes (Block §3.5(a) E4a — the same field spellings LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1 and the parent's W2 carry):

```
execute_vec_load (tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN],
                   vma_mask[VLEN], old_vd[VLEN], mb_index, lq_idx,
                   vecMode, sew, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx, cluster_id, iq_local_id)

execute_vec_store(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN],
                  vma_mask[VLEN], vecMode, sew, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx, cluster_id, iq_local_id)
```

ReadOperand produces the **operand half** of those two payloads — the five fields in the table below. The fields riding beside them are **not** register reads and are not ReadOperand's to produce: `uop_idx` (M18), `mb_index`/`lq_idx` (the ADR §16 `g-L15` dispatch-latched echoes) and the uop-SHAPE group `(vecMode, sew, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)` (ADR §20 M4 — `field_idx` = SEGMENT's per-uop field-group ordinal, `chunk_idx` = the chunking modes' per-uop chunk ordinal, carried so a field group/chunk of the vector operand is addressable at the port) are dispatch-latched echoes of the uop's own `VecLSQUop` and of the parent's Q-5′ pending-table record — the shape is explicitly **not** a register value, which is precisely why Q-2 places it on the port and not in a register read (Block §3.5(a); LSQParentCL §1.2b W2). **`cluster_id`/`iq_local_id` — the IQ-entry addressing pair (Block §3.5(d)) — ride both payloads the same way: neither is a register read, and neither is ReadOperand's to produce.**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `base_vaddr` | `MaxDataWidth` | RO → LSQ | **Base virtual-address operand** for `UNIT_STRIDE`/`STRIDED`/`INDEXED` addressing — a register value read in Phase A on §1.2's `rf_read` ports, the vector twin of `lsq_execute_base_data` above. Carried on **both** `execute_vec_load` and `execute_vec_store` |
| `stride` | `MaxDataWidth` | RO → LSQ | **Signed byte stride** for `STRIDED` (negative strides are legal — VectorLSQ §3.4's `STRIDED` row computes `base + e × stride`). Read in Phase A; carried on both vector ports. The field rides the payload for every vector memory op; only `STRIDED` consumes it (ADR 0043 §1) |
| `idx_operand` | `≤ VLEN` | RO → LSQ | **Index operand for `INDEXED` — the gather/scatter address source, one register slice**, ≤ `VLEN` bits (ADR 0043 §1). Returned on the wide PhysRegFile read of [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §1/§7 — the `Vec` class returns `MaxDataWidth` in a single combinational `readReg` call. Carried on both vector ports |
| `vma_mask` | `VLEN` | RO → LSQ | **Per-element active mask** for this uop's `VLEN`-wide register slice. **Unmasked encoding (ADR 0043 §20; MergeBuffer §1.1/§2): an instruction carrying no mask (`vm = 1`) presents `vma_mask = all-ones`** — a producer contract on this read / the `execute_vec_load` port side, never an inference a consumer may draw, because `mask[e] = 1 ∀e` is what keeps the participation test `[vstart, min(vl, vl_eff)) ∩ mask ∩ [uop_idx·(VLEN/EEW), (uop_idx+1)·(VLEN/EEW))` (LoadUnit §3.1a #1 — the uop element-range term is part of it) from evaluating empty on the highest-frequency path. The same value supplies the `vma_mask` argument of `vec_exec_context(tid, mb_index, vma_mask, old_vd)`, which the parent fires on the `execute_vec_load` edge (W2a; Block §3.6) — one Phase A read, two consumers, no dispatch copy |
| `old_vd` | `VLEN` | RO → LSQ | **Pre-write value of the uop's destination vector register `dest_vec_reg`** — the template the MergeBuffer assembles against (`vma`/`vta`/`< vstart`, MergeBuffer §3.2 #2) and the value a zero-participation completion re-commits (ADR 0043 §15 R2). A register value read here at Phase A, **never** a dispatch payload (Q-2: a dispatch-time register value is unreadable). Carried on **`execute_vec_load` only** — the store port carries no `old_vd` (Block §3.5(a)). **On trap-resume this read carries the COMMITTED pre-trap partial result (the faulting instruction's destination commits at trap entry — Commit §3.6, §20 G-49's carrier), so the below-vstart initialization reproduces the preserved elements exactly (ADR §20 G-49 — MergeBuffer §3.1 #2/§3.5, LoadUnit §3.1a #4).** |

**Which register-file ports, and in which phase.** All five are read on **§1.2's `rf_read` ports** — `rf_read_req_valid`/`rf_read_phys_reg`/`rf_read_reg_class` out, `rf_read_data` in, `PhysRegFile.readReg` as a combinational `CalleeIfcCL` — driven in the **Execute cycle**, i.e. inside Phase A, and packaged with the scalar sources before the §3.5 handoff. There is no second read interface and no CSR-port read (§1.7 serves the CSR/VSETVL/SYSTEM_PRIV categories only): a vector memory op's operand set exists exactly once in the design, produced by this read, and no LSQ block may re-read a register to recover it. `RF_READ_LATENCY` (§4.2) applies to these five exactly as it does to the scalar sources — 0 = same Execute cycle, 1 = Execute+1. Sources are named by `inst.srcRegSpecs[]`/`inst.numSrcRegs` read off the pyisa Instruction object; `old_vd`'s source is the destination's renamed physical register `dest_vec_reg`, read for its **pre-write** value, which is why it is listed separately from the object's source list rather than folded into it.

**Replay does not re-enter this read (ADR 0043 §1).** A **live-entry LRQ replay** (cause-driven re-issue) re-translates and re-queries from its LRQ entry's stored resolved address — line + `bank_map` — and the operand group is **never re-read**. Only a **nuke** (RAW violation or RAR `flushAfter`), which is squash + refetch, brings a fresh dynamic instance back through Phase A to read the operand set again (LoadUnit §1.1/§3.1a #1; Block §3.5(a)).

> Atomics and store-conditionals route through the LSQ (Phase B2), not the synchronous FUPool Phase B path — matching the gem5 C++ model where atomics complete via async LSQ writeback like loads (`iew.cc:1197-1209`, round-2 resolution C2). ReadOperand drives `lsq_execute_req` for these categories and does **not** assert `fu_operand_valid` for them.

### 1.5 ReadOperand → WriteBack: `ro_inst_issued` (Combinational, Execute cycle)

ReadOperand signals WriteBack that an instruction has entered the in-flight tracking table (ADR 0007 item 11: in-flight tracking is owned by WriteBack as the sink/completion point). This is the entry signal — the corresponding exit signals (`ro_inst_executed` from FUPool/LSQ) are produced by the compute/memory blocks, not ReadOperand.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ro_inst_issued_valid[MaxWidth]` | MaxWidth | RO → WB | Per-slot entry valid. Asserted for every instruction that exits Phase A into Phase B/B2 (or the pre-exec-fault short-circuit path, §3.2) — i.e., every instruction that becomes in-flight from WriteBack's perspective |
| `ro_inst_issued_seqnum[MaxWidth]` | SeqNumWidth | RO → WB | Instruction seqNum — WriteBack inserts into its in-flight table (CAM-indexed by seqnum per ADR 0009) |
| `ro_inst_issued_short_circuit[MaxWidth]` | MaxWidth | RO → WB | 1 = instruction bypassed FUPool/LSQ via pre-exec fault short-circuit (§3.2) or predicate-false `forwardOldRegs` (§3.3); WriteBack routes it directly to the pending-WB path without waiting for `ro_inst_executed` |

> **Update (ADR o3_execute 0025, 2026-07-23):** The "in-flight tracking table" described in this section (CAM-indexed by seqnum, ADR 0007 item 11 / ADR 0009) is **superseded**. Per [ADR 0025](../changes/o3_execute/adr/0025-writeback-no-cam-interface-enrichment.md) (Accepted, WriteBack No-CAM), WriteBack eliminates the CAM-based in-flight table and uses a **per-thread in-flight counter** instead; the **WBInfo bundle** (carried alongside `fu_complete`/`ro_inst_executed`) conveys all metadata (`dest_phys_reg`, `dest_count`, `flags`, `op_latency`, `initial_pinned`) that was previously sent on `ro_inst_issued`. The `ro_inst_issued` interface is reduced to a minimal entry signal; the `short_circuit` flag is retained. The exit signal `ro_inst_executed` (from FUPool/LSQ) is likewise reduced — see FUPool §1.3. The "insert into in-flight table" / "CAM-indexed by seqnum" descriptions above and below are retained as the pre-0025 model.
>
> **Update (2026-09-07, seqnum-removal plan-set):** The `ro_inst_issued` interface is now **bare `tid`** — the `seqnum` payload was dropped (DEBT_PAYDOWN_PLAN S1 / seqnum-removal plan-set). The model fires `ro_inst_issued(inst.tid)` (one arg) and WriteBack's consumer is `def method(tid)`; its sole purpose remains incrementing the per-thread in-flight counter.

> `ro_inst_issued` is the in-flight table **insert** event. WriteBack's table is small (≤ `IssueWidth × maxLatency` entries, ADR 0009). The short-circuit flag lets WriteBack distinguish "in-flight awaiting compute" (needs `ro_inst_executed` before writeback) from "already complete, route to pending WB now" (pre-exec fault / predicate-false — no compute occurred).

### 1.6 IEW Control → ReadOperand: `ic_squash` (Registered, control plane)

Per ADR 0007, IEW Control broadcasts control signals to all sub-blocks. ReadOperand consumes `ic_squash` to clear in-flight operand reads for squashed seqnums (§3.6). ReadOperand does **not** originate squashes (mispredict/violation detection stays in the compute/memory blocks: FUPool for branches, LSQ for memory violations, routed to IEW Control via WriteBack).

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `ic_squash_valid[MaxThreads]` | MaxThreads | IC → RO | Squash request flag (per thread) |
| `ic_squash_seqnum[MaxThreads]` | SeqNumWidth | IC → RO | Squash all instructions younger than this seqNum |
| `ic_drain[MaxThreads]` | MaxThreads | IC → RO | Drain request — ReadOperand stops driving Phase A from `fromIQ[]` (no new `rf_read_req` / handoff) until released |

> ReadOperand is a datapath block; it has no squash FSM of its own. It only **reacts** to `ic_squash` by invalidating in-flight operand buffer entries (§3.6) and to `ic_drain` by gating the Phase A entry. Squash origination and the backward-bus aggregation live in IEW Control (see [IEWControl_Block_Spec.md](IEWControl_Block_Spec.md)).

> **`ic_squash` vs `fromIQ_squashed` (two distinct squash mechanisms, pyisa ADR 0002):** `ic_squash` (this section) is the **post-issue full-pipeline-flush** path — a squash detected AFTER issue (e.g., branch mispredict at Phase B completion) arrives from IEW Control and ReadOperand invalidates already-latched `operand_buf` entries (§3.6). `fromIQ_squashed` (§1.1) is the **lazy issue-time** path — the IQ's issue logic detects `inst.seqNum > squash_boundary[inst.tid]` (read from the object) at issue time and still issues the instruction with `squashed=true` so completion/wakeup propagation can flow through FUPool/WriteBack; ReadOperand passes this flag through to FUPool on `fu_operand` (§1.3) and FUPool bypasses `compute()`. Both mechanisms coexist: `ic_squash` catches squashes that occur while an instruction is in flight; `fromIQ_squashed` catches squashes that occurred before issue.

### 1.7 ReadOperand → CSRFile: `csr_read` (Combinational, Execute cycle — pyisa ADR 0002)

For CSR-dependent categories (CSR_*, SYSTEM_VSETVL, SYSTEM_PRIV), ReadOperand reads the current CSR value(s) at Phase A so they can be packaged into the Operands dataclass and passed to `compute()`. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), `compute()` produces only source-operand-dependent values; the **old CSR value** is a source-operand-equivalent input (it's the architectural state the FU needs to compute the new value or detect a fault), so ReadOperand reads it at Phase A and packages it into the Operands dataclass. ReadOperand inspects `inst.csr_num` and `inst.category` (both from the pyisa Instruction object — no Bits wires on `fromIQ[]`) to determine which CSR(s) to read. The CSRFile is the producer of `csr_read_data`; ReadOperand is the consumer. CSR writes (the `new_csr_val` side-effect) are NOT performed by ReadOperand — they are handled by WriteBack at Phase C (pyisa ADR 0002: side effects live in CL block specs, not in `compute()`).

| Signal / Method | Width | Direction | Description |
|------------------|-------|-----------|-------------|
| `csr_read_req_valid[MaxWidth]` | MaxWidth | RO → CSRFile | Per-slot CSR read request valid (Execute cycle, driven from `fromIQ[]` for CSR/VSETVL/SYSTEM_PRIV categories — `inst.category` read from the object) |
| `csr_read_num[MaxWidth]` | CsrNumWidth | RO → CSRFile | CSR number to read (from `inst.csr_num` on the object — pyisa ADR 0002). For SYSTEM_PRIV, the specific CSRs (`mstatus`, `mepc`, `sepc`, etc.) are derived from `inst.category`/`inst.op_class` rather than a single `csr_num` |
| `csr_read_data[MaxWidth]` | CsrDataWidth | CSRFile → RO | **CSR value** for CSR ops (CSRRW/CSRRS/CSRRC/imm variants). Packaged into `CsrOperands.csr_val`. Available same Execute cycle (combinational read) |
| `csr_read_vl[MaxWidth]` | VlWidth | CSRFile → RO | For VSETVL: old `vl` CSR value. Packaged into `VsetvlOperands.old_vl` |
| `csr_read_vtype[MaxWidth]` | VtypeWidth | CSRFile → RO | For VSETVL: old `vtype` CSR value. Packaged into `VsetvlOperands.old_vtype` |
| `csr_read_priv_mode[MaxWidth]` | PrivModeWidth | CSRFile → RO | For SYSTEM_PRIV: current privilege mode (M/S/U) — read to detect illegal SRET from U-mode (operand-dependent fault, returned via `Result.fault_detect`/`fault_type` by `compute()`, pyisa ADR 0002). Packaged into `SystemPrivOperands.priv_mode` |
| `csr_read_mepc[MaxWidth]` | PcWidth | CSRFile → RO | For SYSTEM_PRIV: `mepc` CSR value (for SRET/MRET fault detection). Packaged into `SystemPrivOperands.mepc` |
| `csr_read_sepc[MaxWidth]` | PcWidth | CSRFile → RO | For SYSTEM_PRIV: `sepc` CSR value (for SRET fault detection). Packaged into `SystemPrivOperands.sepc` |
| `csr_read_ready` | 1 | CSRFile → RO | Read-port backpressure (stalls Phase A when deasserted for CSR ops; default tied to 1) |

> **CSR value is an input to `compute()`, not a side effect (pyisa ADR 0002):** the three-way classification puts the **old CSR value** in category 1 (source-operand-dependent input — it's the architectural state the FU reads to compute the new value or detect a fault). The **new CSR value** (`new_csr_val` in the `Result` dataclass) is in category 1 (computed by `compute()`). The **CSR write** (writing `new_csr_val` to the CSR file) is in category 3 (side effect, owned by WriteBack at Phase C). ReadOperand only does the read; it does not write CSRs. This matches the PhysRegFile pattern: ReadOperand reads source operands, WriteBack writes destination registers.

> **CSR read for SYSTEM_PRIV fault detection:** the illegal-SRET fault (executing SRET in U-mode) is operand-dependent in the pyisa model — `compute()` needs `priv_mode` as an input to detect it. So ReadOperand reads `priv_mode` (and `mepc`/`sepc` for trap-target computation) via the CSR read port and packages them into `SystemPrivOperands`. The unconditional trap TYPE (ECALL/MRET/SRET/WFI) is NOT detected by `compute()` — it comes from `op_class` read by Commit from the object (pyisa ADR 0002 refines ADR 0012). Only the operand-dependent fault detection (illegal SRET) is in `compute()`'s scope.

> **D9 amendment — fcsr-family CSR ops and fflags-class sources (ADR 0007):** With fflags as a renamable register class (ADR 0007, REG_CLASS_FFLAGS=7), the fcsr-family CSR ops (csr_num ∈ {0x001, 0x002, 0x003}) and flag-raising FPU opClasses get an **implicit `(FFLAGS,0)` source** injected at decode (see [decode_cl](Decode_Block_Spec.md) D9 mechanism, ADR 0007 step 1). ReadOperand therefore reads the **renamed fflags physical value** for these ops — via the CSRFile's `fflags_read` SRAM read port (2R+2W, D9-1) — and packages it as the fcsr-family CSR value (`inst.csr_val = operands[fflags_src]`, ADR 0007 step 4), NOT via `csr_read(tid, csr_num)` on the architectural CSR. All other CSRs (mepc, mstatus, etc.) are read via `csr_read` as before. The `fflags_read` port is combinational (same Execute cycle), consistent with the `csr_read` timing above.

---

## 2. Internal Data Structures

ReadOperand holds per-issue-slot state for the Phase A read and Phase B/B2 handoff, both of which occur in the Execute cycle (per ADR 0011 and the C1 fix, `rf_read_req` is driven from `fromIQ[]` at Execute cycle — see §3.1). All state is committed in `@update_ff`; combinational reads use `pending_*` wires (Layer 1) per the CL convention (see [Scoreboard_Block_Spec.md](Scoreboard_Block_Spec.md) §4.1). The `iq_to_exec` pipeline register itself is owned by the IQ (ADR 0011) and is **not** ReadOperand state — see [IQ_Block_Spec.md](IQ_Block_Spec.md) §3.4.

### 2.1 `iq_to_exec` Pipeline Register (owned by IQ — ADR 0011; object reference payload per pyisa ADR 0002)

Per ADR 0011, the `iq_to_exec` pipeline register is **owned and advanced by the IQ**, not ReadOperand. ReadOperand is a pure consumer of `fromIQ[]` (the registered output, available at Execute cycle N+1 after IQ writes at cycle N). Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), the register payload is **the pyisa Instruction object reference + control/routing flags only** (`iq_to_exec_valid`, `iq_to_exec_inst` (object ref), `iq_to_exec_fu_idx`, `iq_to_exec_squashed`, `iq_to_exec_inst_list_idx`) — **no** `seqNum`/`tid`/`op_class`/`category`/`flags` Bits wires (those are read from the object by the consumer). The register definition lives in [IQ_Block_Spec.md](IQ_Block_Spec.md) §3.4. ReadOperand holds **no** `iq_to_exec` state of its own; the only state ReadOperand holds is the per-slot operand buffer, predicate cache, and fault detection state (§2.2–§2.4).

### 2.2 Per-Issue-Slot Operand Buffer

One buffer slot per Execute-slot (`MaxWidth` total). Per the C1 fix (ADR 0011), both the Phase A read and the Phase B/B2 handoff occur in the Execute cycle (driven from `fromIQ[]`). `operand_buf` stages packaged operands only when `RF_READ_LATENCY == 1` (latch read data for one Execute cycle before package+handoff). When `RF_READ_LATENCY == 0`, it is a combinational pass-through with no register state — `rf_read_req`, `rf_read_data`, `package_operands`, and the handoff all happen combinationally in the same Execute cycle (L3).

| Variable | Type | Description |
|----------|------|-------------|
| `operand_buf[MaxWidth]` | OperandsDataclassWidth each | Packaged source operand values (+ CSR value for CSR/VSETVL/SYSTEM_PRIV categories), selected into the typed dataclass variant by `inst.category` (read from the object — see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.3: `IntAluRROperands`, `IntAluRIOperands`, `LuiAuipcOperands`, `LsuIntLoadOperands`, `LsuIntStoreOperands`, `BranchOperands`, `FpuRROperands`, `CsrOperands(csr_val)`, `VsetvlOperands(old_vl, old_vtype, ...)`, `SystemPrivOperands(priv_mode, mepc, sepc, ...)`, etc.) |
| `operand_buf_valid[MaxWidth]` | Bits1 each | Slot holds valid packaged operands |
| `operand_buf_inst[MaxWidth]` | InstRefWidth each | **pyisa Instruction object reference** (pyisa ADR 0002). Latched from `fromIQ_inst[]` so the handoff in `@update_once` can forward it on `fu_operand_inst[]` (§1.3) and read object fields (`inst.category`, `inst.op_class`, `inst.seqNum`, `inst.IsLoad`/`IsStore`/`IsAtomic`/`IsStoreConditional`, `inst.readPredicate()`, `inst.fault`, `inst.isMemRef()`) combinationally. NOT a `DynInst`. When `RF_READ_LATENCY = 0`, this is a combinational pass-through of `fromIQ_inst[]` (no latch) |
| `operand_buf_fu_idx[MaxWidth]` | FUIdxWidth each | Latched `fromIQ_fu_idx[]` — control-plane routing signal forwarded on `fu_fu_idx[]` (§1.3) |
| `operand_buf_squashed[MaxWidth]` | Bits1 each | Latched `fromIQ_squashed[]` (pyisa ADR 0002) — lazy-squash flag forwarded on `fu_operand_squashed[]` (§1.3). When `=1`: ReadOperand still reads operands and hands off to FUPool (simpler control), FUPool bypasses `compute()` |
| `operand_buf_inst_list_idx[MaxWidth]` | InstListIdxWidth each | Latched `fromIQ_inst_list_idx[]` (pyisa ADR 0002) — forwarded on `fu_operand_inst_list_idx[]` (§1.3) for instList lifecycle management |

> **No latched `seqNum`/`op_class`/`dest_count`/`destRegs`/`tid`/`category`/`flags` meta (pyisa ADR 0002):** the prior `operand_buf_meta[]` (which latched all instruction metadata as Bits) is removed. All instruction metadata is read directly from the pyisa Instruction object reference (`operand_buf_inst[]`) at handoff time by the consuming block — FUPool reads `inst.op_class`/`inst.seqNum`/`inst.tid`/`inst.destRegSpecs`/`inst.numDestRegs`, WriteBack reads `inst.destRegSpecs`/`inst.numDestRegs` from the same object reference forwarded on `fu_complete`. ReadOperand only latches the control/routing flags (`fu_idx`, `squashed`, `inst_list_idx`) that are NOT on the object, plus the evaluated `predicate_cache[]` (§2.3) and `fault_buf[]`/`is_memref[]` (§2.4) which are Phase-A-evaluated results.

### 2.3 Predicate Cache (per-slot)

| Variable | Type | Description |
|----------|------|-------------|
| `predicate_cache[MaxWidth]` | Bits1 each | Evaluated `readPredicate()` result captured at Phase A entry. Drives the predicate-false `forwardOldRegs` short-circuit (§3.3). The predicate register is part of the instruction's architectural state; the cache latches the evaluated boolean so the handoff decision is combinational in the Execute cycle |

### 2.4 Fault Detection State (per-slot)

| Variable | Type | Description |
|----------|------|-------------|
| `fault_buf[MaxWidth]` | FaultWidth each | Pre-execution fault captured from the issued instruction (`inst.fault` read from the object) at Phase A entry. Drives the pre-exec fault short-circuit (§3.2). Non-zero fault on a non-memory instruction skips FUPool/LSQ handoff and routes directly to WriteBack via `ro_inst_issued_short_circuit` |
| `is_memref[MaxWidth]` | Bits1 each | Latched `inst.isMemRef()` flag (read from the object — true for IsLoad/IsStore/IsAtomic/IsStoreConditional). Gates the pre-exec fault short-circuit: only **non-memory** instructions short-circuit on fault (round-2 resolution C5 — excludes atomics/SC, which route via LSQ async writeback) |

> **Origin of the fault:** the pre-execution fault is carried into the IQ by the instruction (e.g., ITLB fault from decode, or a fault set before issue). It is **not** generated by ReadOperand — ReadOperand only detects it and short-circuits. The fault was previously detected in IEW `executeInsts()` (iew.cc:1265-1273); per ADR 0007 this logic moves to ReadOperand because it occurs at the operand-read stage, before FUPool compute.

---

## 3. Functionalities

### 3.1 Operand Read Pipeline (Execute: fromIQ[] → rf_read_req → rf_read_data → package)

The Phase A pipeline. Per ADR 0011 and the C1 fix, the entire Phase A (`rf_read_req`, `rf_read_data`, package) occurs in the Execute cycle, driven from `fromIQ[]` (the registered output of IQ's `iq_to_exec`). The Issue cycle merely latches the issued bundle (pushed via IQ's `issue_req` CallerIfcCL, H1) into `iq_to_exec` (owned by IQ). Combinational read+package in `@update_once`; no `iq_to_exec` advance in ReadOperand's `@update_ff` (the register is in the IQ).

**Pseudo-code (Phase A, combinational `@update_once`):**
```
phaseA_read():
    # Execute-cycle path: fromIQ[] is the registered output of IQ's iq_to_exec (ADR 0011).
    # Per pyisa ADR 0002, fromIQ_inst[slot] is the pyisa Instruction object REFERENCE
    # (not a DynInst); all instruction metadata is read from the object via inst.<field>.
    for slot in 0..MaxWidth-1:
        if not fromIQ_valid[slot]:
            continue
        inst = fromIQ_inst[slot]    # pyisa Instruction object reference (pyisa ADR 0002)
        if ic_drain[inst.tid]:
            continue   # drain: hold this slot (no new Phase A entry)
        # NOTE: no isSquashed skip here. Per pyisa ADR 0002, the IQ may issue a
        # squashed instruction with fromIQ_squashed[slot]=1 (lazy squash) so that
        # completion/wakeup propagation can flow through FUPool/WriteBack. ReadOperand
        # reads operands normally (simpler control) and passes the squashed flag
        # through to FUPool on fu_operand_squashed[] (§1.3); FUPool bypasses compute().
        # (ic_squash-driven invalidation of in-flight entries is handled in §3.6.)

        # Drive rf_read_req from inst.srcRegSpecs[] on the object (pyisa ADR 0002:
        # no srcRegs[] Bits wire on fromIQ[]). Iterate inst.numSrcRegs (from object).
        for s in 0..MaxSrcRegs-1:
            if s < inst.numSrcRegs:
                rf_read_req_valid[slot*MaxSrcRegs + s] = 1
                rf_read_phys_reg[slot*MaxSrcRegs + s]  = inst.srcRegSpecs[s].physReg
                rf_read_reg_class[slot*MaxSrcRegs + s] = inst.srcRegSpecs[s].regClass
            else:
                rf_read_req_valid[slot*MaxSrcRegs + s] = 0   # beyond actual src count

        # CSR read for CSR/VSETVL/SYSTEM_PRIV categories (pyisa ADR 0002, §1.7).
        # ReadOperand inspects inst.category + inst.csr_num (from the object) to drive
        # the CSR read port; the old CSR value(s) are packaged into the Operands
        # dataclass so compute() can use them.
        if inst.category in {CSR_*, SYSTEM_VSETVL, SYSTEM_PRIV}:
            csr_read_req_valid[slot] = 1
            csr_read_num[slot]       = inst.csr_num    # from object
            # For VSETVL: csr_read_vl/vtype are read by the CSRFile (§1.7)
            # For SYSTEM_PRIV: csr_read_priv_mode/mepc/sepc are read (§1.7)
            csr_val = {csr_read_data[slot], csr_read_vl[slot], csr_read_vtype[slot],
                       csr_read_priv_mode[slot], csr_read_mepc[slot], csr_read_sepc[slot]}
        else:
            csr_read_req_valid[slot] = 0
            csr_val = None

        # Phase A completes: package operands (+ CSR value) into typed dataclass.
        # Dataclass variant selected by inst.category (read from the object).
        operands = package_operands(inst,
                                    rf_read_data[slot*MaxSrcRegs : slot*MaxSrcRegs+MaxSrcRegs],
                                    csr_val)
        operand_buf[slot]            = operands
        operand_buf_valid[slot]      = 1
        operand_buf_inst[slot]       = inst                # object reference (pyisa ADR 0002)
        operand_buf_fu_idx[slot]     = fromIQ_fu_idx[slot]
        operand_buf_squashed[slot]   = fromIQ_squashed[slot]    # lazy-squash passthrough
        operand_buf_inst_list_idx[slot] = fromIQ_inst_list_idx[slot]
        # Phase-A-evaluated results (NOT object metadata):
        predicate_cache[slot]        = inst.readPredicate()
        fault_buf[slot]              = inst.fault
        is_memref[slot]              = inst.isMemRef()

    # rf_read_ready / csr_read_ready backpressure (L1): if deasserted, ReadOperand
    # deasserts issue_req.rdy() (the CallerIfcCL backpressure to IQ, ADR 0011) for
    # this cycle — a global stall that holds all slots. Per §6.1,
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
| `CSR_*` (CSRRW/CSRRS/CSRRC/imm variants) | `CsrOperands(src_val_0, csr_val)` | `rf_read_data[0]` (rs1/zimm), `csr_read_data` via CSR read port (§1.7, `inst.csr_num` from object) |
| `SYSTEM_VSETVL` | `VsetvlOperands(src_val_0, src_val_1, old_vl, old_vtype, imm)` | `rf_read_data[0..1]` (avl, new_vtype), `csr_read_vl`/`csr_read_vtype` via CSR read port (§1.7) |
| `SYSTEM_PRIV` | `SystemPrivOperands(priv_mode, mepc, sepc)` | `csr_read_priv_mode`/`csr_read_mepc`/`csr_read_sepc` via CSR read port (§1.7 — for illegal SRET fault detection) |

> Incompatible categories (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_* — see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.2) now flow through the **same phased path** per ADR 0012. All FU operations use pure `compute(operands)` — there is no `monolithic` flag and no `inst.execute(xc)` fallback on the `fu_operand` interface. ReadOperand reads their operands (+ CSR value(s) for CSR/VSETVL/SYSTEM_PRIV via the CSR read port, §1.7), packages them into the appropriate typed dataclass, and hands them to FUPool which dispatches to `compute()` for all categories. Per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), `compute()` produces only source-operand-dependent values: CSR write results (`new_csr_val`) are returned in the Result dataclass (WriteBack writes them at Phase C); memory side effects (AMO, LR/SC) are handled by the LSQ (Phase B2); operand-dependent faults (illegal SRET from U-mode, misaligned EA, div-by-zero) are detected by `compute()` returning `fault_detect`/`fault_type`, while unconditional traps (ECALL/MRET/SRET/WFI) come from `op_class` read by Commit from the object (pyisa ADR 0002 refines ADR 0012).

> **Readiness invariant (M2):** the IQ guarantees `src_ready[s] == 1` for all `s` of every issued instruction (IQ §3.4 Select pre-condition). ReadOperand does **not** check `readySrcIdx[]` and unconditionally reads all `MaxSrcRegs` source operands for every issued slot. `readySrcIdx[]` is therefore not carried in the `fromIQ_inst[]` payload. If a mis-speculated issue occurs (e.g., a wakeup race), ReadOperand reads whatever value is in PhysRegFile — the result is later squashed via §3.6. **NACK gate (ADR §20 G-61):** a NACK arriving in the read cycle suppresses the read — the IQ drops the NACKed consumer at ReadOperand (IQ §6.1a); such a consumer never reaches this block's unconditional read.

### 3.2 Pre-Execution Fault Short-Circuit (fault → skip FUPool → forward to WriteBack)

If a **non-memory** instruction carries a fault before execute (e.g., ITLB fault from decode), ReadOperand skips the FUPool/LSQ handoff to preserve the fault and routes the instruction directly to WriteBack. This logic moves from IEW `executeInsts()` (iew.cc:1265-1273) to ReadOperand per ADR 0007 — it occurs at the operand-read stage, before FUPool compute.

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
pre_exec_fault_short_circuit(slot):
    inst = operand_buf_inst[slot]   # pyisa Instruction object reference (pyisa ADR 0002)
    if fault_buf[slot] != NoFault and not is_memref[slot]:
        # Skip FUPool/LSQ compute — preserve the fault
        fu_operand_valid[slot]          = 0      # no Phase B handoff
        lsq_execute_req_valid[slot]     = 0      # no Phase B2 handoff
        # Signal WriteBack: instruction is already "complete" (with fault), route to pending WB
        ro_inst_issued_valid[slot]          = 1
        ro_inst_issued_seqnum[slot]         = inst.seqNum    # read from object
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
    inst = operand_buf_inst[slot]   # pyisa Instruction object reference (pyisa ADR 0002)
    if not predicate_cache[slot]:        # !readPredicate()
        # Restore pre-rename dest values — instruction is a register-state no-op
        forwardOldRegs(inst)        # sets inst.destRegs[i].value = inst.oldDestRegs[i].value
                                    # (destRegSpecs read from the object)
        # Skip FUPool/LSQ compute — no useful work to do
        fu_operand_valid[slot]          = 0
        lsq_execute_req_valid[slot]     = 0
        # Signal WriteBack: route directly to pending WB with old dest values
        ro_inst_issued_valid[slot]          = 1
        ro_inst_issued_seqnum[slot]         = inst.seqNum    # read from object
        ro_inst_issued_short_circuit[slot]  = 1
        return True   # predicate-false short-circuited
    return False
```

> **`forwardOldRegs` is unconditional for predicate-false instructions** — it applies to both memory and non-memory instructions (the round-2 resolution C6 scoped the *unconditional* `forwardOldRegs` bug to the non-memory path in the old IEW spec; in ReadOperand the predicate-false check is the sole gate, and it correctly applies to all instruction types since a predicate-false memory op also produces no useful D-cache write). For non-conditional stores/atomics with a false predicate, the short-circuit matches the gem5 "store early completion on fault/false-predicate" path (iew.cc:1242-1251): they are marked complete and sent to WriteBack immediately, bypassing the store writeback path. **Exception:** store-conditionals defer `setExecuted()` to store writeback (see [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §6.3 — AMO-DRAIN; v1 §3.9 retired at the cutover) — a predicate-false SC still short-circuits (it cannot succeed without a reservation), but a predicate-true SC proceeds to the LSQ.

### 3.4 FUPool Handoff (Drive fu_operand: object reference + source_operands + csr_val + squashed flag)

For non-memory, non-faulted, predicate-true instructions (excluding NoNeedFU slots — see §3.7), ReadOperand drives the FUPool Phase B handoff. Per ADR 0006 and ADR 0012, FUPool owns Phase B compute via pure `compute(operands)` dispatch for all categories; per [pyisa ADR 0002](../changes/pyisa_Execute_Adaptation/adr/0002-pyisa-scope-boundary.md), FUPool calls **`inst.compute(operands)` directly** (no `opClass→compute_func` registry — the method is on the pyisa Instruction object). There is no `monolithic` fallback and no `DynInst`/`ExecContext` on the `fu_operand` interface. The `fu_operand` bundle carries the object reference + source operand data + CSR value + control flags (§1.3); it does NOT carry `op_class`/`dest_reg_ids`/`seqnum`/`tid` as Bits wires (FUPool/WriteBack read those from the object reference).

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
fupool_handoff(slot):
    inst = operand_buf_inst[slot]   # pyisa Instruction object reference (pyisa ADR 0002)
    # Gate: NoNeedFU short-circuits before fault/predicate checks (§3.7)
    if operand_buf_fu_idx[slot] == NoNeedFU:
        nop_short_circuit(slot)
        return
    # Gate: not short-circuited by fault (§3.2) or predicate-false (§3.3)
    if pre_exec_fault_short_circuit(slot):    return
    if predicate_false_handling(slot):        return
    if is_memref[slot]:                       return   # memory ops go to LSQ (§3.5)

    # Non-memory -> FUPool Phase B (pure compute(), ADR 0012 + pyisa ADR 0002).
    # Bundle carries object reference + source_operands + csr_val + control flags.
    # NO op_class/dest_reg_ids/seqnum/tid as Bits wires — FUPool reads them from inst.
    fu_operand_valid[slot]          = 1
    fu_operand_inst[slot]           = inst                          # object reference (pyisa ADR 0002)
    fu_operand_data[slot]           = operand_buf[slot].src_values  # arrayed [MaxSrcRegs], MaxDataWidth each
    fu_operand_csr_val[slot]        = operand_buf[slot].csr_val     # CSR value (valid for CSR/VSETVL/SYSTEM_PRIV; else don't-care)
    fu_operand_squashed[slot]       = operand_buf_squashed[slot]    # lazy-squash flag passthrough (pyisa ADR 0002)
    fu_operand_inst_list_idx[slot]  = operand_buf_inst_list_idx[slot]  # for FUPool's fu_or_lsq_done_idx
    fu_fu_idx[slot]                 = operand_buf_fu_idx[slot]      # control-plane routing (from IQ allocation)

    # Signal WriteBack: instruction is in-flight, awaiting FUPool completion.
    # seqnum read from the object (NOT a Bits wire on fu_operand).
    ro_inst_issued_valid[slot]          = 1
    ro_inst_issued_seqnum[slot]         = inst.seqNum                # read from object
    ro_inst_issued_short_circuit[slot]  = 0   # WB waits for ro_inst_executed from FUPool
```

> ReadOperand's role ends at the handoff. FUPool latches the request, reads `inst.op_class`/`inst.seqNum`/`inst.tid`/`inst.destRegSpecs`/`inst.numDestRegs` from the object reference, calls `inst.compute(operands)` directly (pyisa ADR 0002), calls per-category `extract_results(result)` to populate the arrayed `fu_complete` Bits fields, and produces `fu_complete_result_data[MaxDestRegs]` at N+opLatency (ADR 0002, ADR 0006). Completion routes FUPool→WriteBack (ADR 0009) — ReadOperand is **not** on the completion path. WriteBack CAMs its in-flight table (inserted via `ro_inst_issued`) for the matching seqnum and writes the result to PhysRegFile.

> **Squashed-flag passthrough behavior (pyisa ADR 0002):** when `operand_buf_squashed[slot]=1`, ReadOperand **still** drives `fu_operand_valid[slot]=1` and reads source operands normally (simpler control — no special-case skip path in `phaseA_read`). FUPool sees `fu_operand_squashed[slot]=1`, SKIPS `inst.compute(operands)` (no actual computation), and still sends `fu_complete` to WriteBack with `fu_complete_squashed=1` (so WriteBack skips PhysRegFile write but still calls `wakeDependents`) and `fu_or_lsq_done_idx` to the IQ (so the instList entry is released). The `fu_operand_data`/`fu_operand_csr_val` for squashed instructions are don't-care (FUPool ignores them). This avoids a separate squashed-skip path in ReadOperand and lets wakeup propagation flow through FUPool/WriteBack uniformly.

### 3.5 LSQ Handoff for Memory Ops (Drive lsq_execute_req)

For memory instructions (loads, stores, atomics, SC) that pass the Phase A gate (not squashed, not pre-exec-faulted, predicate-true), ReadOperand drives the LSQ execute request to enter Phase B2. The LSQ owns Phase B2 (D-Cache access); ReadOperand hands off the instruction + base/store-data operands.

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
lsq_handoff(slot):
    inst = operand_buf_inst[slot]   # pyisa Instruction object reference (pyisa ADR 0002)
    # Gate: not short-circuited by fault (§3.2) or predicate-false (§3.3)
    if pre_exec_fault_short_circuit(slot):    return
    if predicate_false_handling(slot):        return
    if not is_memref[slot]:                   return   # non-mem ops go to FUPool (§3.4)

    # Memory op → LSQ Phase B2 entry. The LSQ receives the object reference
    # (lsq_execute_inst) so it can read inst.seqNum/inst.pc/inst.IsLoad/etc.
    # directly from the object — same pattern as fu_operand (pyisa ADR 0002).
    lsq_execute_req_valid[slot]  = 1
    lsq_execute_is_load[slot]    = inst.IsLoad                  # read from object
    lsq_execute_inst[slot]       = inst                          # object reference (pyisa ADR 0002)
    lsq_execute_base_data[slot]  = operand_buf[slot].src_val_0   # base address source
    if inst.IsStore or inst.IsAtomic:                            # read from object
        lsq_execute_store_data[slot] = operand_buf[slot].src_val_1   # store data source

    # Signal WriteBack: instruction is in-flight, awaiting LSQ completion.
    # seqnum read from the object.
    ro_inst_issued_valid[slot]          = 1
    ro_inst_issued_seqnum[slot]         = inst.seqNum            # read from object
    ro_inst_issued_short_circuit[slot]  = 0   # WB waits for ro_inst_executed from LSQ
```

**Vector memory ops — the Phase A read behind the vector execute ports (ADR 0043 §1 B-6/Q39; §20 G-7).** A `VEC_*` load/store passes the same §3.2 / §3.3 / §3.7 gates as a scalar one; what differs is the payload. ReadOperand reads the five operands of §1.4's vector table **in this same Execute cycle** and presents them as the operand half of the vector execute ports (Block §3.5(a) E4a) — the vector members of this same Phase B2 handoff. ReadOperand computes no flow, forms no cflow, and reads no register on the LSQ's behalf: VectorLSQ/LoadUnit/StoreUnit never read a register and never use a dispatch-time register value for addressing (Q-2). The identity and shape fields that ride beside the operand half on the port (`uop_idx`, `mb_index`, `lq_idx`, and `(vecMode, sew, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`) are dispatch-latched on the LSQ's issue-router edge (LSQParentCL §1.2b W2) — they are not register reads, and ReadOperand produces none of them.

**Pseudo-code (combinational `@update_once`, Execute cycle):**
```
lsq_handoff_vector(slot):
    inst = operand_buf_inst[slot]   # pyisa Instruction object reference (pyisa ADR 0002)
    # Gate: the same three Phase A gates as the scalar path (§3.2 / §3.3 / §3.7).
    if pre_exec_fault_short_circuit(slot):    return
    if predicate_false_handling(slot):        return
    if not is_memref[slot]:                   return

    # Phase A read of THIS cycle (§1.2 rf_read ports; §1.4's vector table) yields
    #   base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN]
    # and those five values are the operand half of the vector execute ports:
    #   execute_vec_load  <- base_vaddr, stride, idx_operand, vma_mask, old_vd
    #   execute_vec_store <- base_vaddr, stride, idx_operand, vma_mask
    #   (Block §3.5(a) E4a — the field spellings the consumers carry)
    lsq_execute_req_valid[slot]  = 1
    lsq_execute_is_load[slot]    = inst.IsLoad       # read from object
    lsq_execute_inst[slot]       = inst              # object reference (pyisa ADR 0002)
    # The scalar members lsq_execute_base_data / lsq_execute_store_data declared in
    # §1.4 belong to the scalar path; a vector memory op's base / stride / index /
    # mask / old_vd travel on the vector half declared in §1.4.

    # Signal WriteBack: in-flight, awaiting LSQ completion (as in §3.5 above).
    ro_inst_issued_valid[slot]          = 1
    ro_inst_issued_seqnum[slot]         = inst.seqNum            # read from object
    ro_inst_issued_short_circuit[slot]  = 0   # WB waits for ro_inst_executed from LSQ
```

> **What the LSQ may assume of this read (the contract).** The five values are present and valid at the Execute cycle for every vector memory op that passes the §3.2/§3.3/§3.7 gates. `stride` is the signed byte stride; `idx_operand` is one register slice ≤ `VLEN` bits per beat (successive beats in element order for an INDEXED uop with `idx_eew > EEW` — VectorLSQ §3.4); `old_vd` is the pre-write `dest_vec_reg` value; and `vma_mask` is **all-ones when the instruction carries no mask** (`vm = 1` — the ruled encoding, §1.4). Nothing downstream may substitute a dispatch-time value for any of them, and no downstream block may read a register to recover them (Q-2/B-6). The operand group reaches this point **once per dynamic instance**: a live-entry LRQ replay never re-reads it, a nuke brings a fresh instance back through Phase A (§1.4's replay note).

> Atomics and store-conditionals route through the LSQ, not the synchronous FUPool Phase B path (round-2 resolution C2). The LSQ performs the effective-address computation (Phase B for memory ops is EA calc, which the LSQ owns) and the D-Cache access (Phase B2). Authoritative timing is [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §3.1 and the sub-block §4s (ADR 0043 cutover): forwarded load = `DTLB_HIT_CYCLES` (combinational; `FORWARDING_LATENCY` deleted -- LSQ spec §4.5); D-Cache load = `DTLB_HIT_CYCLES + DCACHE_HIT_CYCLES` (hit) or variable (miss); store/AMO execute = same cycle (combinational); AMO old-value = async; SC failure = 1-cycle `WritebackEvent`.

> **M4 — faulted-mem operand data is don't-care.** For memory instructions carrying a pre-execution fault, `lsq_execute_base_data`/`lsq_execute_store_data` are **don't-care**: the LSQ detects the fault inside `executeLoad`/`executeStore` (gem5 `iew.cc:1213, 1229`) before using the operands to compute an effective address. ReadOperand still drives the operands (the read happened in Phase A regardless of fault), but their values are ignored by the LSQ for faulted instructions.

### 3.6 Squash Handling (Clear in-flight operand reads for squashed seqnums — `ic_squash` path)

ReadOperand is a datapath block — it does **not** originate squashes. It reacts to `ic_squash` from IEW Control (§1.6) by invalidating in-flight operand buffer entries whose seqnum is younger than the squash seqnum. This is the **post-issue full-pipeline-flush** path (distinct from the lazy issue-time `fromIQ_squashed` flag — see §1.6 note). It prevents already-latched squashed instructions from handing off to FUPool/LSQ.

**Pseudo-code (combinational `@update_once` + `@update_ff`):**
```
on_squash():
    # Combinational: gate the handoff for squashed entries THIS cycle.
    # M1 fix: read tid/seqNum from the object reference (NOT from a latched meta —
    # pyisa ADR 0002: tid/seqNum are on the pyisa Instruction object).
    for slot in 0..MaxWidth-1:
        inst = operand_buf_inst[slot]   # pyisa Instruction object reference
        entry_tid = inst.tid            # read from object
        if ic_squash_valid[entry_tid] and \
           inst.seqNum > ic_squash_seqnum[entry_tid]:    # seqNum read from object
            # Squashed post-issue: do not hand off to FUPool/LSQ, do not signal WriteBack
            fu_operand_valid[slot]          = 0
            lsq_execute_req_valid[slot]     = 0
            ro_inst_issued_valid[slot]      = 0
            operand_buf_valid[slot]         = 0   # clear (committed in @update_ff)

    # @update_ff: commit operand_buf_valid clears from above.
    # NOTE (ADR 0011): iq_to_exec pipeline register entries are invalidated by
    # the IQ itself (IQ §3.6), NOT by ReadOperand — the register is IQ-owned.
    # ReadOperand only clears its own operand_buf_valid[].
    for slot in 0..MaxWidth-1:
        inst = operand_buf_inst[slot]
        entry_tid = inst.tid
        if ic_squash_valid[entry_tid] and \
           inst.seqNum > ic_squash_seqnum[entry_tid]:
            operand_buf_valid[slot] <<= 0
```

> Per ADR 0011, squashed instructions in the `iq_to_exec` pipeline register are invalidated **by the IQ** (IQ §3.6) — ReadOperand does not touch `iq_to_exec`. ReadOperand's `ic_squash` handling only invalidates its own `operand_buf_valid[]` entries (above). ReadOperand does **not** clear destination registers in PhysRegFile or unset Scoreboard bits during squash — that is Rename's responsibility (see [IEW_Block_Spec.md](IEW_Block_Spec.md) §3.6).

> **`ic_squash` vs `fromIQ_squashed` (pyisa ADR 0002 — two distinct squash paths, do not conflate):**
> - **`ic_squash` (this section, §1.6):** post-issue full-pipeline-flush. A squash is detected AFTER an instruction has been issued and latched into `operand_buf[]` (e.g., branch mispredict detected at Phase B completion in FUPool, memory violation detected in LSQ). IEW Control broadcasts `ic_squash_seqnum[tid]`; ReadOperand invalidates already-latched `operand_buf[]` entries with younger seqnum. These instructions never reach FUPool/LSQ.
> - **`fromIQ_squashed` (§1.1, §3.1, §3.4):** lazy issue-time squash. The IQ's issue logic detects `inst.seqNum > squash_boundary[inst.tid]` at issue time and STILL issues the instruction with `fromIQ_squashed=1` so completion/wakeup propagation can flow through FUPool/WriteBack. ReadOperand does NOT invalidate these — it reads operands normally, hands off to FUPool with `fu_operand_squashed=1`, and FUPool bypasses `compute()` but still completes for wakeup. This avoids leaking instList entries (pyisa ADR 0002: Commit no longer walks instList, so squashed instructions must complete the execute path to release their instList entry).
>
> The old `fromIQ_inst[slot].isSquashed: continue` skip in `phaseA_read()` (which mirrored gem5's eager `isSquashed()` check) is **removed** per pyisa ADR 0002 — in the lazy-squash model, the IQ issues squashed instructions deliberately (with the flag), so ReadOperand must let them through to FUPool for bypass completion.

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

> This mirrors gem5 `iew.cc:1265-1273` where a fault-free non-mem instruction with no useful work still calls `setExecuted()` + `instToCommit()`. The NoNeedFU check is invoked at the top of `fupool_handoff`/`lsq_handoff` (§3.4/§3.5) before the fault/predicate gates: `if operand_buf_fu_idx[slot] == NoNeedFU: nop_short_circuit(slot); return`. The parent spec O3_Execution_Spec §3.1 line 233 ("IsNop → bypass IQ/LSQ") is inaccurate — NOPs/No_OpClass instructions **are** issued by the IQ (IQ §3.4, gem5 `inst_queue.cc:912-939`) and reach ReadOperand via `fromIQ[]`; they do not bypass the IQ. The parent spec should be corrected separately to match IQ §3.4 and gem5.

---

## 4. Timing

### 4.1 Pipeline Stage Decomposition

| Stage | Cycles | Function |
|-------|--------|----------|
| **Issue** | 1 | IQ issues and writes the bundle into its `iq_to_exec` pipeline register via `issue_req` CallerIfcCL (ADR 0011). **No `rf_read_req` at this cycle** — Phase A has not started. |
| **Execute (Phase A: read + package + handoff)** | 1 cycle after Issue (common case `issueToExecuteDelay == 1`) | `fromIQ[]` emerges (registered output of IQ's `iq_to_exec`, ADR 0011; object reference + control flags per pyisa ADR 0002) → **Phase A start**: assert `rf_read_req_*` from `inst.srcRegSpecs[]`/`inst.numSrcRegs` (read from the object) + `csr_read_*` for CSR/VSETVL/SYSTEM_PRIV (§1.7) → `rf_read_data[]`/`csr_read_*` → package operands → pre-exec fault check (§3.2) → predicate check (§3.3) → NoNeedFU short-circuit (§3.7) → FUPool handoff (§3.4) / LSQ handoff (§3.5) / WriteBack in-flight insert (§1.5) |
| **Phase A read latency** | `RF_READ_LATENCY` (0 or 1) | PhysRegFile read latency within the Execute cycle. 0 = combinational (`rf_read_data` same Execute cycle as `rf_read_req`); 1 = registered (`rf_read_data` next cycle; package+handoff at Execute+1) |

### 4.2 Phase A Latency

**Phase A latency = `RF_READ_LATENCY`** (the PhysRegFile read latency), occurring within the Execute cycle. Per ADR 0011, the `iq_to_exec` pipeline register (`issueToExecuteDelay` cycles) is owned by the IQ and carries the pyisa Instruction object reference + control flags (per pyisa ADR 0002 — NOT a `DynInst`-width metadata bundle) — not packaged operands — from Issue to Execute.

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

Cycle N+D      (Execute):    fromIQ[] emerges (registered output of IQ's iq_to_exec, ADR 0011;
                                  object ref + control flags per pyisa ADR 0002)
                                  Phase A start: rf_read_req_valid[] asserted from inst.srcRegSpecs[]
                                  (read off the object); csr_read_* for CSR/VSETVL/SYSTEM_PRIV (§1.7)
                                  if RF_READ_LATENCY = 0:
                                      rf_read_data[] + csr_read_* available same Execute cycle
                                      -> package_operands(inst, rf_read_data, csr_val) (§3.1)
                                      -> §3.2 pre-exec fault check -> §3.3 predicate check
                                      -> §3.4 FUPool handoff (fu_operand_*) OR
                                         §3.5 LSQ handoff (lsq_execute_req_*) OR
                                         §3.2/§3.3 short-circuit to WriteBack (ro_inst_issued_short_circuit=1) OR
                                         §3.7 NoNeedFU short-circuit (No_OpClass)
                                      -> §1.5 WriteBack in-flight insert (ro_inst_issued)
                                  if RF_READ_LATENCY = 1:
                                      rf_read_data[] available at N+D+1
                                      -> latch fromIQ[] (object ref + control flags) into operand_buf_* at N+D (@update_ff)
                                      -> at N+D+1: package_operands(operand_buf, rf_read_data, csr_val)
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
    - read source operands (inst = fromIQ_inst[] object reference, pyisa ADR 0002):
        rf_read_req_valid[] = fromIQ_valid[] (for s < inst.numSrcRegs)  [driven from fromIQ[], C1 fix]
        rf_read_phys_reg[]  = inst.srcRegSpecs[s].physReg               [Execute cycle, read from object]
        rf_read_reg_class[] = inst.srcRegSpecs[s].regClass              [read from object]
    - if inst.category in CsrReadCategories: csr_read_* driven from inst.csr_num (§1.7)
    - rf_read_data[] + csr_read_* available same cycle (RF_READ_LATENCY = 0) or next cycle (1)
    - package_operands(inst, rf_read_data, csr_val)                     [§3.1]
    - vector memory ops: base_vaddr / stride / idx_operand / vma_mask / old_vd
      come from this same Phase A pass and leave on the vector half of the LSQ
      handoff (§3.5 — the operand half of execute_vec_load / execute_vec_store)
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
| `issue_req` CallerIfcCL (IQ → ReadOperand, ADR 0011) | CallerIfcCL call (IQ is caller; pushes bundle to IQ-owned `iq_to_exec` register at Issue cycle) | `issue_req` (carries `fromIQ_valid[]`, `fromIQ_inst[]` (object ref), `fromIQ_fu_idx[]`, `fromIQ_squashed[]`, `fromIQ_inst_list_idx[]` payload — pyisa ADR 0002: object reference + control flags only, no metadata Bits wires) |
| `iq_to_exec` pipeline register (IQ-owned, ADR 0011; object ref payload per pyisa ADR 0002) | Registered (`issueToExecuteDelay`) — owned and advanced by IQ, **not** ReadOperand | `fromIQ[]` (Execute-cycle registered output: object reference + `fu_idx`/`squashed`/`inst_list_idx` control flags) |
| `rf_read_req_*` (ReadOperand → PhysRegFile) | Combinational (**Execute cycle**, driven from `inst.srcRegSpecs[]`/`inst.numSrcRegs` read off the object on `fromIQ[]`; C1 fix) | `rf_read_req_valid`, `rf_read_phys_reg`, `rf_read_reg_class` |
| `rf_read_data_*` (PhysRegFile → ReadOperand) | Combinational (0) or registered (1) per `RF_READ_LATENCY` | `rf_read_data` |
| `csr_read_*` (ReadOperand → CSRFile, pyisa ADR 0002) | Combinational (**Execute cycle**, driven from `inst.csr_num`/`inst.category` read off the object — §1.7) | `csr_read_req_valid`, `csr_read_num`, `csr_read_data`, `csr_read_vl`, `csr_read_vtype`, `csr_read_priv_mode`, `csr_read_mepc`, `csr_read_sepc` |
| `fu_operand_*` (ReadOperand → FUPool, ADR 0012 pure-compute + pyisa ADR 0002) | Combinational (Execute cycle) | `fu_operand_valid`, `fu_operand_inst` (object ref), `fu_operand_data[MaxSrcRegs]`, `fu_operand_csr_val`, `fu_operand_squashed`, `fu_operand_inst_list_idx`, `fu_fu_idx` — NO `fu_op_class`/`fu_inst_seqnum`/`fu_inst_tid`/`fu_dest_reg_ids`/`fu_dest_count` Bits wires (read from object by FUPool) |
| `lsq_execute_req_*` (ReadOperand → LSQ) | Combinational (Execute cycle) | `lsq_execute_req_valid`, `lsq_execute_is_load`, `lsq_execute_inst` (object ref, pyisa ADR 0002), `lsq_execute_base_data`, `lsq_execute_store_data` |
| `ro_inst_issued_*` (ReadOperand → WriteBack) | Combinational (Execute cycle) | `ro_inst_issued_valid`, `ro_inst_issued_seqnum` (CAM key for WriteBack's in-flight table — control signal, not instruction metadata), `ro_inst_issued_short_circuit` |
| `ic_squash_*` (IEW Control → ReadOperand) | Registered (`commitToIEWDelay`) | `ic_squash_valid`, `ic_squash_seqnum`, `ic_drain` |

---

## 5. Major Data Flows

### 5.1 IQ Issue → rf_read → Package → FUPool Handoff (non-memory phased path)

```
IQ.select + FUPool.alloc (Issue cycle, N)
    ↓ issue_req CallerIfcCL (IQ pushes bundle to IQ-owned iq_to_exec, ADR 0011)
    ↓   Bundle = {fromIQ_valid, fromIQ_inst (OBJECT REF), fromIQ_fu_idx,
    ↓              fromIQ_squashed, fromIQ_inst_list_idx}  (pyisa ADR 0002: object ref + control flags only)
    ↓ IQ's @update_once writes bundle into iq_to_exec (IQ-owned; ReadOperand does NOT touch it)
    ↓ (issueToExecuteDelay cycles elapse — D = issueToExecuteDelay)
    ↓
ReadOperand.phaseA_read (Execute cycle, N+D; C1 fix — all from fromIQ[])
    ├─→ inst = fromIQ_inst[slot]  (pyisa Instruction object reference — pyisa ADR 0002)
    ├─→ rf_read_req_valid[] = fromIQ_valid[] (for s < inst.numSrcRegs)
    ├─→ rf_read_phys_reg[]  = inst.srcRegSpecs[s].physReg    (read from object)
    ├─→ rf_read_reg_class[] = inst.srcRegSpecs[s].regClass   (read from object)
    └─→ if inst.category in {CSR_*, SYSTEM_VSETVL, SYSTEM_PRIV}:
            csr_read_req_valid[] = 1;  csr_read_num[] = inst.csr_num  (§1.7, read from object)
    ↓
PhysRegFile.readReg + CSRFile.read (combinational or +RF_READ_LATENCY)
    ↓ rf_read_data[] + csr_read_data[]/vl/vtype/priv_mode/mepc/sepc  [Phase A output]
    ↓
ReadOperand.package_operands (Execute cycle, from fromIQ[] / operand_buf[] if RF_READ_LATENCY=1)
    ├─→ select dataclass by inst.category (read from object)
    │   [IntAluRROperands / BranchOperands / CsrOperands(csr_val) / VsetvlOperands(...) / ...]
    └─→ operand_buf[slot] = packaged operands (latched @update_ff only if RF_READ_LATENCY=1)
        + operand_buf_inst/fu_idx/squashed/inst_list_idx (control flags, pyisa ADR 0002)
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
ReadOperand §3.4 FUPool handoff (Execute cycle, ADR 0012 pure-compute + pyisa ADR 0002)
    ├─→ fu_operand_valid, fu_operand_inst (OBJECT REF), fu_operand_data[MaxSrcRegs],
    │   fu_operand_csr_val, fu_operand_squashed (lazy-squash passthrough),
    │   fu_operand_inst_list_idx, fu_fu_idx
    │   (NO fu_op_class/fu_inst_seqnum/fu_inst_tid/fu_dest_reg_ids/fu_dest_count Bits wires —
    │    FUPool reads inst.op_class/seqNum/tid/destRegSpecs from the object ref; pyisa ADR 0002)
    │   (no DynInst, no monolithic flag — ADR 0012)
    └─→ ro_inst_issued_valid, ro_inst_issued_seqnum (= inst.seqNum from object), ro_inst_issued_short_circuit=0
    ↓
FUPool Phase B compute (N+D+opLatency, ADR 0006; inst.compute(operands) direct — pyisa ADR 0002)
    └─→ fu_complete (object ref + result_data[MaxDestRegs] + fault_detect/branch metadata) → WriteBack
        (ADR 0009, bypasses ReadOperand)
```

### 5.2 Memory Ops → LSQ Handoff (Phase B2 entry)

```
IQ.select + FUPool.alloc (Issue cycle, N)
    ↓ issue_req CallerIfcCL (carries object ref + fu_idx/squashed/inst_list_idx; ADR 0011 + pyisa ADR 0002)
    ↓   (IsLoad/IsStore/IsAtomic/IsStoreConditional are read from inst.* by the LSQ, NOT Bits wires on issue_req)
    ↓ IQ's @update_once writes bundle into iq_to_exec (IQ-owned; ReadOperand does NOT touch it)
    ↓ (issueToExecuteDelay cycles elapse — D = issueToExecuteDelay)
    ↓
ReadOperand.phaseA_read (Execute cycle, N+D; C1 fix — all from fromIQ[])
    └─→ rf_read_req for base (+ store data) source operands, driven from inst.srcRegSpecs[] (read from object)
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
ReadOperand §3.5 LSQ handoff (Execute cycle, pyisa ADR 0002)
    ├─→ lsq_execute_req_valid, lsq_execute_is_load (= inst.IsLoad from object),
    │   lsq_execute_inst (OBJECT REF), lsq_execute_base_data, lsq_execute_store_data
    └─→ ro_inst_issued_valid, ro_inst_issued_seqnum (= inst.seqNum from object), ro_inst_issued_short_circuit=0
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
| `MaxSrcRegs` | compile-time (3–4, ISA-dependent) | Max source registers per instruction — sizes `rf_read_req_*` and `fu_operand_data[MaxSrcRegs]` arrays. ReadOperand iterates `s < inst.numSrcRegs` (read from the object) to drive the actual read requests (pyisa ADR 0002) |
| `MaxDestRegs` | compile-time (2–4, ISA-dependent) | Max destination registers per instruction — bounds the `fu_complete_result_data[MaxDestRegs]` array on FUPool→WriteBack (ADR 0006 D6). NOT carried on `fu_operand` per pyisa ADR 0002 — FUPool/WriteBack read `inst.destRegSpecs`/`inst.numDestRegs` from the object reference |
| `MaxDataWidth` | compile-time | Max operand data bus width across all register classes (Int/Float/Vec/CC/VecElem/VecPred/Mat). Sizes `rf_read_data`, `fu_operand_data`, `lsq_execute_base_data`, `lsq_execute_store_data` (M5). See [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §7 — scalar classes use only the low `DataWidth[class]` bits |
| `VLEN` | — (ISA/config vector register width, LSQv2 Block §2) | Vector register width in **bits**. Sizes the vector operand half of the LSQ handoff (§1.4, §3.5): `idx_operand` is one register slice ≤ `VLEN` bits per beat (multi-beat for `idx_eew > EEW`, VectorLSQ §3.4), and `vma_mask` and `old_vd` are `VLEN` bits each. ReadOperand's `Vec`-class operand staging must cover it — PhysRegFile §1/§7 return the `Vec` class on the `MaxDataWidth` bus in one combinational `readReg` call, so the `MaxDataWidth` row above is the bus these three ride |
| `MaxThreads` | compile-time | Max hardware thread count — sizes `ic_squash_valid[MaxThreads]`. `tid` is NOT carried as a Bits wire on `fu_operand` (read from `inst.tid` by FUPool per pyisa ADR 0002) |
| `InstRefWidth` | compile-time (CL: pointer-width; RTL: micro-op bundle width) | Width of the pyisa Instruction object reference (pyisa ADR 0002). In CL simulation, a Python reference (pointer-width); in RTL, the decoded micro-op bit bundle. Sizes `fromIQ_inst[]`, `fu_operand_inst[]`, `lsq_execute_inst[]`, `operand_buf_inst[]` |
| `CsrDataWidth` | compile-time (XLEN, e.g., 64) | Width of a CSR value. Sizes `fu_operand_csr_val[]`, `csr_read_data[]` (§1.7) |
| `CsrNumWidth` | compile-time (12 for RISC-V) | Width of a CSR number. Sizes `csr_read_num[]` (read from `inst.csr_num` on the object) |
| `InstListIdxWidth` | compile-time | Width of the instList entry index (pyisa ADR 0002). Sizes `fromIQ_inst_list_idx[]`, `fu_operand_inst_list_idx[]`, `operand_buf_inst_list_idx[]` |
| `RF_READ_LATENCY` | 0 | PhysRegFile read latency: 0 (combinational) or 1 (registered). 0 = `rf_read_data` and handoff both in the Execute cycle; 1 = `rf_read_data` at Execute+1, handoff at Execute+1 (operand_buf latches `fromIQ[]` at Execute). This is the **Phase A latency** within the Execute cycle |
| `issueToExecuteDelay` | 1 | Pipeline register delay Issue→Execute (`iq_to_exec` depth, IQ-owned per ADR 0011). Per pyisa ADR 0002, carries the pyisa Instruction object reference + control flags (`fu_idx`, `squashed`, `inst_list_idx`) — NOT packaged operands, NOT metadata Bits wires. Operands are read at Execute from PhysRegFile (and CSRFile for CSR ops). For `issueToExecuteDelay > 1`, the CL model adds 1 extra cycle vs gem5 (CallerIfcCL hop, ADR 0011) |
| `commitToIEWDelay` | — | Pipeline register delay Commit→IEW (backward bus); bounds `ic_squash` arrival latency at ReadOperand |
| `PhasedCompatibleCategories` | see [O3_Execution_Spec.md](O3_Execution_Spec.md) §4.1 | Categories using the phased path (INT_ALU_*, LUI_AUIPC, BRANCH, JUMP_*, FPU_*, LSU_INT/FLOAT_LOAD/STORE, CSR_*, SYSTEM_VSETVL, SYSTEM_PRIV — all pure-able per ADR 0012 + pyisa ADR 0002). ReadOperand packages these into typed dataclasses for FUPool/LSQ handoff |
| `PhasedPhaseB2Categories` | LSU_* categories | Categories requiring Phase B2 (memory access via LSQ) — ReadOperand drives `lsq_execute_req` for these instead of `fu_operand_*` |
| `CsrReadCategories` | {CSR_*, SYSTEM_VSETVL, SYSTEM_PRIV} | Categories for which ReadOperand drives the CSR read port (§1.7) at Phase A. `inst.category` + `inst.csr_num` (read from the object) determine which CSR(s) to read |

> **No `MonolithicFallbackCategories` parameter (ADR 0012 + pyisa ADR 0002).** Round 2 carried a `MonolithicFallbackCategories` list (CSR, SYSTEM_*, LSU_ATOMIC, LSU_LR_SC, ZCMP_*, PSEUDO_OP, SYSTEM_VSETVL, VEC_*) with a `monolithic` flag on the `fu_operand` interface. ADR 0012 removes this entirely: all FU operations use pure `compute(operands)`. pyisa ADR 0002 refines further: `compute()` produces only source-operand-dependent values (old CSR value is an input; new CSR value is an output; CSR write is a WriteBack side effect); operand-dependent faults (illegal SRET, misaligned EA, div-by-zero) are detected by `compute()` returning `fault_detect`/`fault_type`; unconditional traps (ECALL/MRET/SRET/WFI) come from `op_class` read by Commit from the object. The `fu_operand` interface carries no `DynInst`, no `monolithic` flag, and no `op_class`/`dest_reg_ids`/`seqnum`/`tid` as separate Bits wires (pyisa ADR 0002).

### 6.1 Validation Constraints

```
assert(MaxSrcRegs >= max_src_regs_for_any_phased_category)
assert(issueToExecuteDelay >= 1)
assert(RF_READ_LATENCY in {0, 1})
assert(MaxWidth >= issueWidth)         # ReadOperand slots >= IQ issue bandwidth
assert(NumPhysRegFileReadPorts >= MaxWidth * MaxSrcRegs)   # per-class budget, see PhysRegFile §1
assert(MaxDataWidth >= max(DataWidth[class] for class in RegClass))   # M5: data bus wide enough for any class
assert(NumCsrFileReadPorts >= MaxWidth)   # at least one CSR read port per Execute slot (§1.7)
```

---

## 7. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| **Combinational read + package** (`phaseA_read`, `package_operands`, handoff decision) | `@update_once` — pure combinational logic reading `fromIQ[]` (object reference + control flags, pyisa ADR 0002) + `rf_read_data[]` + `csr_read_*` (§1.7) (Execute cycle, C1 fix) and driving `fu_operand_*` / `lsq_execute_req_*` / `ro_inst_issued_*`. Reads `inst.srcRegSpecs`/`inst.numSrcRegs`/`inst.csr_num`/`inst.category`/`inst.readPredicate()`/`inst.fault`/`inst.isMemRef()` directly from the pyisa Instruction object reference. No `iq_issue_*` wires are consumed (H1: IQ↔ReadOperand is CallerIfcCL `issue_req`, ADR 0011) |
| **Pipeline register advance** (`iq_to_exec`) | **ReadOperand does NOT advance `iq_to_exec`** — IQ owns and advances the register via its own `@update_ff` (ADR 0011). ReadOperand is a pure consumer of the registered output `fromIQ[]` (Execute cycle). Per pyisa ADR 0002, the register carries the object reference + control flags only (no metadata Bits wires). No `@update_ff` logic in ReadOperand touches `iq_to_exec` |
| **Operand buffer latch** (`operand_buf`, `operand_buf_inst`, `operand_buf_fu_idx`, `operand_buf_squashed`, `operand_buf_inst_list_idx`, `predicate_cache`, `fault_buf`) | `@update_ff` — **`RF_READ_LATENCY = 0`**: combinational pass-through (no latch; `package_operands` reads `fromIQ[]` + `rf_read_data[]` + `csr_read_*` directly in `@update_once`, handoff same Execute cycle). **`RF_READ_LATENCY = 1`**: 1-cycle staging latch — `@update_ff` latches `fromIQ[]` (object reference + control flags `fu_idx`/`squashed`/`inst_list_idx`) into `operand_buf_*` at the Execute cycle so that next cycle's `@update_once` can package `operand_buf[]` + `rf_read_data[]` and drive the handoff at Execute+1 (L3). Per pyisa ADR 0002, NO latched `seqNum`/`op_class`/`dest_count`/`destRegs`/`tid`/`category`/`flags` meta — those are read from the object reference at handoff time |
| **Squash invalidation (ic_squash path, §3.6)** | `@update_ff` — clear `operand_buf_valid[]` for squashed seqnums at the clock edge. Reads `inst.tid`/`inst.seqNum` from the object reference (pyisa ADR 0002). **`iq_to_exec` invalidation is the IQ's responsibility** (IQ owns the register per ADR 0011); ReadOperand only gates its own combinational handoff outputs and clears its own `operand_buf`. **Distinct from `fromIQ_squashed` lazy-squash passthrough** (§1.1, §3.1, §3.4) — those instructions are NOT invalidated; they flow through to FUPool with `fu_operand_squashed=1` for bypass completion |
| **`pending_*` for buffered handoffs** | ReadOperand uses `pending_*` combinational wires (Layer 1) for the handoff signals (`fu_operand_*`, `lsq_execute_req_*`, `ro_inst_issued_*`) when the consumer is a `CalleeIfcCL` block; these are cleared by `@update_ff` after the consumer latches them. When the consumer takes wires directly (valid/data buses), `pending_*` is not needed — the wires are driven combinationally in `@update_once` |
| **Caller interface calls to PhysRegFile** (`readReg`) | `@update_once` (combinational Phase A read) — `readReg` is a pure combinational `CalleeIfcCL` method (see [PhysRegFile_Block_Spec.md](PhysRegFile_Block_Spec.md) §4.1). Indexed by `inst.srcRegSpecs[s].physReg` read from the object |
| **Caller interface calls to CSRFile** (`readCsr`, §1.7) | `@update_once` (combinational Phase A read) — for CSR/VSETVL/SYSTEM_PRIV categories, ReadOperand reads CSR value(s) via the CSR read port, indexed by `inst.csr_num`/`inst.category` from the object (pyisa ADR 0002). The old CSR value is packaged into the Operands dataclass and passed to `compute()` |
| **`@update_ff` runs BEFORE `@update_once`** | No interface calls inside `@update_ff` (PyMTL3 rule). ReadOperand's `@update_ff` performs: (a) `operand_buf_*` latch of `fromIQ[]` (object ref + control flags) for the `RF_READ_LATENCY = 1` carryover path, (b) `ic_squash`-driven `operand_buf_valid[]` clears (§3.6), (c) `pending_*` wire clears. These all commit before `@update_once` reads `fromIQ[]` + `operand_buf_*` + `rf_read_data[]` + `csr_read_*` to drive the Execute-cycle handoff. (Note: IQ's `@update_ff` advances `iq_to_exec` independently — ReadOperand does not participate) |
| **IQ→ReadOperand interface is CallerIfcCL (H1, ADR 0011; object ref payload per pyisa ADR 0002)** | ReadOperand is the **consumer** of IQ's `issue_req` `CallerIfcCL` (IQ is the caller; it pushes the issued bundle into the IQ-owned `iq_to_exec` register at Issue cycle). ReadOperand reads the registered output `fromIQ[]` (Execute cycle) — it does **not** expose a `CalleeIfcCL` to IQ, and IQ does **not** drive `iq_issue_*` as raw wires into ReadOperand (H1 fix: wire-based interface replaced by CallerIfcCL). Per pyisa ADR 0002, the bundle carries the pyisa Instruction object reference + control flags (`fu_idx`, `squashed`, `inst_list_idx`) only — no `seqNum`/`tid`/`op_class`/`category`/`flags` Bits wires. ReadOperand does make `CallerIfcCL` calls into PhysRegFile (`readReg`) and CSRFile (`readCsr`), and drives wires toward FUPool/LSQ/WriteBack |
| **No callee interface** | ReadOperand is a **caller-only** datapath block for its producers/consumers (makes `CallerIfcCL` `readReg` calls into PhysRegFile and `readCsr` calls into CSRFile; drives wires toward FUPool/LSQ/WriteBack). It exposes no `CalleeIfcCL`. IEW Control drives `ic_squash` as wires (control-plane broadcast, ADR 0007) |
| **Reset** | `s.reset` (implicit PyMTL3 power-on reset) clears `operand_buf_valid[]` to 0 (all slots invalid). It does **not** touch `iq_to_exec` (IQ owns and resets that register, ADR 0011). No explicit reset signal is exposed — ReadOperand has no FSM state to reset beyond the operand buffer |

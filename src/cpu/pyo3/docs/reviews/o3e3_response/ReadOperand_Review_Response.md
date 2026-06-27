# ReadOperand CL Spec — Round 3 Review Response

> **Response to:** `docs/reviews/o3e_3/ReadOperand_review.md` (Automated spec review, 2026-06-26)
> **CL spec under review:** `docs/block_spec_cl/ReadOperand_Block_Spec.md` (round-2, ~564 lines)
> **Evidence base:** `src/cpu/o3/iew.hh`, `src/cpu/o3/iew.cc` (lines 1137–1286), `src/cpu/o3/inst_queue.cc` (lines 905–944, 756), `docs/block_spec_cl/O3_Execution_Spec.md`, `docs/block_spec_cl/IQ_Block_Spec.md`, `docs/block_spec_cl/FUPool_Block_Spec.md`, `docs/block_spec_cl/PhysRegFile_Block_Spec.md`, ADRs 0006/0007/0008/0009
> **Architectural context:** Round-2 resolutions are treated as fixed (ReadOperand is NEW in round 2, datapath sibling of IEW per ADR 0007; owns Phase A only; pre-exec fault short-circuit and predicate-false `forwardOldRegs` moved from IEW `executeInsts()`). No round-2 decision is re-litigated below.

---

## Verdict

**Major revision required** — concurring with the reviewer. The spec is architecturally well-aligned with ADR 0006/0007 and the phased model, but **C1 is a genuine critical correctness bug** in the spec's own (new) Phase A read infrastructure, and there are **two cross-block interface conflicts (H1, H3)** that require main-agent arbitration because they cannot be resolved by editing ReadOperand alone. The remaining issues (M1–M5, L1–L5) are purely internal and can be fixed by spec edits to ReadOperand.

**Cross-block conflicts requiring arbitration: 2** (H1 — IQ↔ReadOperand interface type; H3 — monolithic flag + DynInst pass-through on `fu_operand`).
**Purely internal issues: 13** (C1, H2, M1–M5, L1–L5).

A key finding: gem5 C++ has **no analogue** to C1 because gem5's `DynInst::execute()` reads operands directly from the PhysRegFile via the `ExecContext` in the same call (`iew.cc:1265-1268`) — there is no separate "rf_read_req at issue cycle, rf_read_data at execute cycle" infrastructure. C1 is therefore a flaw in the CL spec's *new* Phase A design, not a deviation from gem5. Likewise, the parent spec §3.1 line 233 ("IsNop → bypass IQ/LSQ") contradicts both the IQ spec and gem5 `inst_queue.cc:912-939` (No_OpClass insts *are* issued); this surfaces as M3.

---

## Issue-by-Issue Analysis

### C1 — rf_read_req/rf_read_data not aligned with `iq_to_exec` pipeline — **VALID (Critical, internal)**

**Validity: VALID.** This is a real correctness bug in the spec's own design.

**Evidence (spec):**
- §3.1 lines 150–155 (Issue-cycle path): drives `rf_read_phys_reg[slot*MaxSrcRegs + s] = iq_issue_insts[slot].srcRegs[s]` combinationally from the **input** of the `iq_to_exec` pipeline register.
- §3.1 lines 158–163 (Execute-cycle path): `package_operands(fromIssue_inst[slot], rf_read_data[...])` reads `rf_read_data` alongside `fromIssue[]`, the **output** of the same pipeline register, `issueToExecuteDelay` cycles later.
- §1.2 line 38 describes `rf_read_req_valid` as "Issue cycle, registered via `iq_to_exec` input" — confirming the request is tied to the Issue-cycle slot position.

Because `rf_read_phys_reg[]` is recomputed every cycle from the *current* `iq_issue_*`, by the time instruction A (issued at cycle N) emerges at `fromIssue[]` at cycle N+D, `rf_read_data[]` reflects the operands of whatever instruction is being issued at cycle N+D, not A's. The reviewer's cycle-by-cycle example is correct.

**Evidence (gem5 — no analogue):** `iew.cc:1265-1268` calls `inst->execute()` which reads operands directly via the `ExecContext` (which fetches from `regFile` by `classValue()`/`index()` per O3_Execution_Spec §2.6/§3.6). gem5's `issueToExecQueue` (`iew.hh:322`, `fromIssue` wire at `iew.hh:325`, delay `issueToExecuteDelay` at `iew.hh:391`) carries only the `DynInstPtr`, not operand data — and the read happens at execute time inside `execute()`. So gem5 is immune to this class of bug by construction. C1 is a CL-spec design flaw, not a gem5 deviation.

**HW-friendliness of fixes:**
- **Option A (drive `rf_read_req` from `fromIssue[]` at Execute cycle) — RECOMMENDED.** Moves the entire Phase A read into the Execute cycle. The `iq_to_exec` register carries only `DynInstWidth` (no operand widening). For `RF_READ_LATENCY=0`, `operand_buf` becomes a combinational pass-through. For `RF_READ_LATENCY=1`, a 1-cycle staging buffer (or +1 `iq_to_exec` depth) holds the read data. This matches the "Phase A = Execute-cycle read" mental model and keeps the pipeline register narrow.
- **Option B (carry operands in `iq_to_exec`)** — widens the pipeline register by `MaxWidth × MaxSrcRegs × MaxDataWidth` per stage. Expensive in area and routing; rejected unless a future requirement forces Issue-cycle reads.

**Deviation from gem5?** Option A is *closer* to gem5's actual behavior (read at execute time) than the current spec — it is an adaptation toward HW faithfulness, and it makes sense.

**Decision:** Purely internal → propose fix (Option A).

**Proposed spec change (Option A):**
- §1.2: retitle to "ReadOperand → PhysRegFile: `rf_read` (Combinational, **Execute cycle**)"; change line 38 description from "Issue cycle, registered via `iq_to_exec` input" to "Execute cycle, driven from `fromIssue[]`".
- §1.1 line 30 note: delete "Phase A `rf_read_req` is asserted combinationally from the register input in the Issue cycle"; replace with "Phase A `rf_read_req` is asserted combinationally from `fromIssue[]` (the register **output**) in the Execute cycle; the Issue cycle merely latches `iq_issue_*` into `iq_to_exec`."
- §3.1 pseudo-code: merge the two loops into a single Execute-cycle loop that drives `rf_read_req_*` from `fromIssue_inst[slot].srcRegs[]` and `srcRegClass[]`, then immediately calls `package_operands(fromIssue_inst[slot], rf_read_data[...])`. Delete the "Issue-cycle path" block (lines 149–156).
- §4.2 table: update both rows so request and data are both at Execute (N+D); for `RF_READ_LATENCY=1`, package+handoff at N+D+1.
- §4.3 walkthrough: rewrite so cycle N (Issue) only latches `iq_to_exec`; cycle N+D (Execute) drives req→data→package→handoff.
- §4.5 row for `rf_read_req_*`: change "Combinational (Issue cycle, from `iq_issue_*`)" → "Combinational (Execute cycle, from `fromIssue[]`)".
- §7 line 557: clarify `operand_buf` is a combinational pass-through for `RF_READ_LATENCY=0` and a 1-cycle staging latch for `RF_READ_LATENCY=1` (also resolves L3).

---

### H1 — IQ → ReadOperand interface type mismatch (wires vs. CallerIfcCL) — **VALID (High, cross-block conflict)**

**Validity: VALID.** The two specs define mutually incompatible interfaces for the same edge.

**Evidence:**
- ReadOperand §1.1 lines 25–28: wire signals `iq_issue_valid[MaxWidth]`, `iq_issue_insts[MaxWidth]`, `iq_issue_fu_idx[MaxWidth]`, `iq_issue_size`.
- ReadOperand §7 line 562: "IQ drives `iq_issue_*` as wires."
- IQ §3.4 lines 130–137: "`issue_req` (CallerIfcCL, issue-cycle) … `issue_req.rdy()` → ReadOperand-side flow control."
- IQ §3.4 line 132: "1-cycle registered bundle (the IQ writes the bundle in cycle N via `@update_once`; ReadOperand consumes it in cycle N+1)."

There is also a **secondary ownership conflict**: IQ §3.4 asserts the 1-cycle register lives on the IQ/ReadOperand CallerIfcCL boundary ("ReadOperand consumes it in cycle N+1"), while ReadOperand §1.1/§2.1 asserts ReadOperand **owns** the `iq_to_exec` pipeline register (`issueToExecuteDelay` depth, advanced in `@update_ff`). If both are kept, the bundle is delayed twice; if only one is kept, the two specs disagree on who owns the staging.

**Naming inconsistency:** IQ uses `IssueWidth` (§3.4 line 136); ReadOperand uses `MaxWidth` (§1.1). These must be unified.

**HW-friendliness comparison:**
- **Wire-based (ReadOperand's proposal) — MORE HW-FRIENDLY.** (1) Consistent with the other two ReadOperand datapath handoffs already specified as wires: `fu_operand_*` (RO→FUPool, §1.3) and `lsq_execute_req_*` (RO→LSQ, §1.4). (2) The consumer-side pipeline register matches HW practice (the input pipeline register of a stage sits at the consumer). (3) Avoids CallerIfcCL method-call overhead on a wide bus carrying `MaxWidth` full `DynInst`s. (4) Keeps ReadOperand genuinely caller-only (§7), matching its self-description.
- **Method-based (IQ's proposal) — LESS HW-FRIENDLY.** Forces ReadOperand to expose a `CalleeIfcCL issue_req()`, contradicting its §7 "caller-only datapath block" declaration, and adds a Layer-1 `pending_issue` buffer + `@update_ff` commit just to receive the bundle.

**Deviation from gem5?** gem5 uses a `TimeBuffer<IssueStruct>` (`iew.hh:322`) — a wire/time-buffer carrying the issue bundle from IQ to IEW execute, with no method call. The wire-based proposal is therefore *more faithful* to gem5's `TimeBuffer` model than IQ's CallerIfcCL proposal.

**Decision:** Cross-block conflict → **flag for main-agent arbitration.** Recommend adopting the wire-based interface (ReadOperand's proposal) and reconciling IQ §3.4 to drive wires, with ReadOperand owning `iq_to_exec`. This requires editing both specs.

**Proposed spec change (contingent on arbitration favoring wires):**
- ReadOperand §1.1: keep as-is (wires).
- ReadOperand §7 line 562: keep "IQ drives `iq_issue_*` as wires."
- IQ §3.4: replace the `issue_req` CallerIfcCL method with wire outputs `iq_issue_valid[IssueWidth]`, `iq_issue_insts[IssueWidth]`, `iq_issue_fu_idx[IssueWidth]`, `iq_issue_size`; delete the "1-cycle registered bundle … ReadOperand consumes it in cycle N+1" sentence (the `iq_to_exec` register at ReadOperand provides this delay). Delete `issue_req.rdy()`.
- Both specs: unify `IssueWidth` ≡ `MaxWidth` (pick `MaxWidth` — already used throughout ReadOperand and by `fu_operand`/`lsq_execute_req` slot arrays; update IQ §3.4 accordingly, or add a one-line alias `MaxWidth == IssueWidth` in O3_Execution_Spec §6).

If arbitration instead favors the method-based interface, ReadOperand §1.1/§7 must be rewritten to expose a `CalleeIfcCL issue_req()` and a `pending_issue` Layer-1 buffer; this is the larger edit and breaks the caller-only invariant.

---

### H2 — `srcRegClass[]` not listed in the `iq_issue_insts[]` payload — **VALID (High, internal)**

**Validity: VALID.** The signal is consumed but not declared.

**Evidence:**
- ReadOperand §1.1 line 26: payload enumerated as "seqNum, tid, pc, phys src/dest regs, op_class, category, flags (…), predicate ref, fault" — no `srcRegClass[]`.
- ReadOperand §3.1 line 155: `rf_read_reg_class[slot*MaxSrcRegs + s] = iq_issue_insts[slot].srcRegClass[s]` — consumes a field not declared in §1.1.
- O3_Execution_Spec §2.6 lines 183–186: `PhysRegId` carries `classValue()` (RegClassType enum, 0=Int … 7=Misc) which "Selects which SRAM array." PhysRegFile §1 requires `classValue()` to route to the correct per-class read port.

**Deviation from gem5?** None — gem5's `PhysRegId` (`reg_class.hh`) carries the class. This is a spec-internal declaration gap.

**Decision:** Purely internal → propose fix.

**Proposed spec change:**
- §1.1 line 26: extend the payload description to: "Issued instructions: seqNum, tid, pc, phys src/dest regs (as full `PhysRegId` carrying `classValue()` + `index()`), op_class, category, flags (IsLoad/IsStore/IsAtomic/IsStoreConditional/IsBarrier/IsNop), predicate ref, fault."
- Add a one-line note under the §1.1 table: "`srcRegClass[s]` is sourced from `srcRegs[s].classValue()` (PhysRegId; O3_Execution_Spec §2.6). ReadOperand uses it to route each read to the correct per-class PhysRegFile SRAM."

---

### H3 — Monolithic fallback flag missing from `fu_operand` interface — **VALID (High, cross-block conflict)**

**Validity: VALID.** Both ReadOperand and FUPool reference a `monolithic` flag that neither interface actually defines, and the monolithic path additionally requires a `DynInst`/`xc` reference that `fu_operand` does not carry.

**Evidence:**
- ReadOperand §1.3 lines 50–57: `fu_operand` signal table lists only `fu_operand_valid`, `fu_operand_data[MaxSrcRegs]`, `fu_op_class`, `fu_inst_seqnum`, `fu_dest_count`, `fu_fu_idx`. No monolithic flag, no DynInst.
- ReadOperand §3.1 line 190: "hands them to FUPool/LSQ with a `monolithic` flag indicating FUPool should call `inst.execute(xc)` rather than the pyisa dispatch table."
- FUPool §2.4 line 240: "Incompatible categories … hand off with a `monolithic` flag; FUPool calls `inst.execute(xc)` rather than the dispatch table."
- FUPool §2.5 line 856 (note): "for monolithic-fallback opClasses, set to `monolithic_execute` wrapper."
- FUPool §2.4 line 230 (dispatch semantics): `execute_func = dispatch_table[opClass]` — for monolithic, the wrapper needs `inst` + `xc`, neither of which is in `pending_compute[MaxWidth] = {valid, fu_idx, op_class, seqnum, dest_count, operand_data[MaxSrcRegs]}` (FUPool §2.8 line 295).

**HW-friendliness of fixes:**
- **Add `fu_is_monolithic[MaxWidth]` (1 bit) + `fu_inst[MaxWidth]` (DynInstWidth) — RECOMMENDED.** This mirrors the existing `lsq_execute_inst[MaxWidth]` (ReadOperand §1.4 line 69) which already passes the full DynInst to LSQ. Consistent, minimal new state, and FUPool's `monolithic_execute` wrapper gets the `inst`/`xc` it needs. The `fu_is_monolithic` bit selects between the dispatch-table path and the `inst.execute(xc)` path inside FUPool.
- **CAM lookup by seqnum inside FUPool** — adds a seqnum→inst CAM to FUPool, duplicating WriteBack's in-flight CAM. Rejected: extra state, extra area, and FUPool is not the natural owner of in-flight DynInst storage.
- **Separate monolithic path (not via FUPool)** — would require a parallel handoff block and a second WriteBack entry path. Rejected: fragments the datapath and contradicts ADR 0006 ("FUPool owns Phase B compute" — including the monolithic fallback, which is still Phase B).

**Deviation from gem5?** In gem5, monolithic execution is `inst->execute()` called directly from IEW (`iew.cc:1266`), with `inst` already in hand. The CL split (ADR 0006) moves compute into FUPool, so the `inst` must cross the RO→FUPool boundary — this is an *adaptation to the split*, and it makes sense. The fix is consistent with how `lsq_execute_inst` already works.

**Decision:** Cross-block conflict → **flag for main-agent arbitration.** Affects both ReadOperand §1.3 and FUPool §2.4/§2.8. Recommend adding `fu_is_monolithic[MaxWidth]` and `fu_inst[MaxWidth]` to both specs.

**Proposed spec change (contingent on arbitration):**
- ReadOperand §1.3 table: add two rows:
  - `fu_is_monolithic[MaxWidth]` | MaxWidth | RO → FUPool | 1 = monolithic-fallback instruction; FUPool calls `inst.execute(xc)` instead of the pyisa dispatch table.
  - `fu_inst[MaxWidth]` | DynInstWidth each | RO → FUPool | Full DynInst payload for monolithic execution (mirrors `lsq_execute_inst`, §1.4). Phased-compatible slots may drive don't-care.
- ReadOperand §3.4 pseudo-code: set `fu_is_monolithic[slot] = (inst_meta.category in MonolithicFallbackCategories)` and `fu_inst[slot] = inst_meta.inst`.
- FUPool §2.8 `pending_compute`: add `is_monolithic: 1` and `inst: DynInstWidth` fields.
- FUPool §2.4: update dispatch semantics to branch on `is_monolithic`: if 1, call `monolithic_execute(inst, xc)`; else `dispatch_table[opClass](operand_data, inst_metadata)`.

---

### M1 — `tid` variable scoping bug in squash pseudo-code — **VALID (Medium, internal)**

**Validity: VALID.** Copy-paste bug.

**Evidence:** ReadOperand §3.6 lines 317–320: the `@update_ff` loop iterates `stage` and `slot` but references `ic_squash_seqnum[tid]` where `tid` is not bound in this loop (it is bound only in the combinational loop at lines 307–308).

**Decision:** Purely internal → propose fix.

**Proposed spec change:** Read `tid` from the pipeline entry itself (the entry already carries `tid` per §1.1 payload). Replace lines 317–320 with:
```
for stage in 0..issueToExecuteDelay:
    for slot in 0..MaxWidth-1:
        entry_tid = iq_to_exec_reg[stage][slot].tid
        if ic_squash_valid[entry_tid] and \
           iq_to_exec_reg[stage][slot].seqNum > ic_squash_seqnum[entry_tid]:
            iq_to_exec_valid_reg[stage][slot] <<= 0
```
(This is cleaner than nesting a `for tid` loop, since each pipeline entry belongs to exactly one thread.)

---

### M2 — `readySrcIdx[]` / IQ readiness invariant not stated — **VALID (Medium, internal)**

**Validity: VALID.** The invariant is implicit but should be explicit.

**Evidence:**
- O3_Execution_Spec §2.1 line 116: DynInst carries `readySrcIdx[]` (source readiness from Rename Scoreboard query).
- ReadOperand §1.2 line 44 note: explains no value-bypass is needed because `iq_to_exec` delay ensures the registered write is visible — but does not state that IQ guarantees sources are ready at issue.
- IQ §3.10 lines 199–201: `iqii_src_ready[MaxSrcRegs]` from Rename; IQ only issues when all `src_ready[]` set (Select pre-condition, O3_Execution_Spec §3.2).
- gem5: `inst_queue.cc` Select only issues instructions whose sources are ready (regScoreboard / dependency graph).

**Decision:** Purely internal → propose fix (a documented invariant, no behavior change).

**Proposed spec change:** Add a note under §1.1 (or §3.1):
> **Readiness invariant:** the IQ guarantees `src_ready[s] == 1` for all `s` of every issued instruction (IQ §3.4 Select pre-condition). ReadOperand does **not** check `readySrcIdx[]` and unconditionally reads all `MaxSrcRegs` source operands for every issued slot. `readySrcIdx[]` is therefore not carried in the `iq_issue_insts[]` payload. If a mis-speculated issue occurs (e.g., a wakeup race), ReadOperand reads whatever value is in PhysRegFile — the result is later squashed via §3.6.

---

### M3 — NOP / no-dest / NoNeedFU instruction handling not specified — **VALID (Medium, internal + parent-spec inconsistency)**

**Validity: VALID.** NOPs reach ReadOperand, but the spec does not say what to do with them. There is also a contradiction in the parent spec.

**Evidence:**
- O3_Execution_Spec §3.1 line 233: "if decoded.IsNop → bypass IQ/LSQ, mark complete immediately" — claims NOPs bypass IQ.
- IQ §3.4 lines 640–642: `if inst.op_class == No_OpClass: fu_idx = -1; op_latency = 1; pipelined = False` — No_OpClass insts **are** selected, issued with `fu_idx = -1` (NoNeedFU), and appended to `issued_insts` (line 651) → they reach ReadOperand.
- gem5 `inst_queue.cc:912-939`: `idx = FUPool::NoNeedFU;` then `if (idx > FUPool::NoFreeFU || idx == FUPool::NoNeedFU || idx == FUPool::NoCapableFU) { … instsToExecute.push_back(issuing_inst); }` — No_OpClass instructions **are** pushed to `instsToExecute` and issued to execute.

So the parent spec line 233 is **wrong** (contradicts both IQ spec and gem5). NOPs/No_OpClass instructions reach ReadOperand with `fu_idx = -1` (NoNeedFU). ReadOperand must handle them.

**Decision:** Purely internal (ReadOperand side) + flag the parent-spec inconsistency for separate fix. Propose ReadOperand fix here.

**Proposed spec change:** Add a new subsection §3.7 "NoNeedFU / No_OpClass handling":
> Instructions with `op_class == No_OpClass` (NoNeedFU; `fu_idx == -1`) reach ReadOperand per IQ §3.4 and gem5 `inst_queue.cc:912-939`. ReadOperand handles them as a short-circuit:
> - Drive `rf_read_req_valid[] = 0` for all `MaxSrcRegs` source slots (no operand read needed — NOPs have no sources; harmless if a source is read).
> - Drive `fu_operand_valid[slot] = 0` and `lsq_execute_req_valid[slot] = 0` (no FU, no LSQ).
> - Drive `ro_inst_issued_valid[slot] = 1`, `ro_inst_issued_seqnum[slot] = inst.seqNum`, `ro_inst_issued_short_circuit[slot] = 1` (WriteBack routes directly to pending WB — the instruction is already complete).
>
> This mirrors gem5 `iew.cc:1265-1273` where a fault-free non-mem instruction with no useful work still calls `setExecuted()` + `instToCommit()`. The parent spec §3.1 line 233 ("IsNop → bypass IQ/LSQ") is inaccurate and should be corrected separately to match IQ §3.4 and gem5.

Add an early-exit check at the top of `fupool_handoff`/`lsq_handoff` (§3.4/§3.5): `if inst_meta.fu_idx == NoNeedFU: nop_short_circuit(slot); return`.

---

### M4 — Memory instruction with pre-exec fault — operand data driving clarification — **PARTIALLY VALID (Medium, internal)**

**Validity: PARTIALLY VALID.** The spec is functionally correct (memory+fault proceeds to LSQ, matching gem5); the reviewer's concern is a documentation gap, not a bug.

**Evidence:**
- ReadOperand §3.2 line 200: `if fault_buf[slot] != NoFault and not is_memref[slot]:` — memory+fault does **not** short-circuit (correct).
- ReadOperand §3.5 lines 283–288: unconditionally drives `lsq_execute_base_data`/`lsq_execute_store_data` from `operand_buf[slot]` for memory ops.
- gem5 `iew.cc:1197-1209`: atomics with a fault call `executeStore` and defer on translation delay; the fault is detected/handled inside `ldstQueue.executeStore`/`executeLoad`.
- gem5 `iew.cc:1242-1251`: stores with `fault != NoFault` early-complete via `setExecuted()` + `instToCommit()` — the LSQ sees the faulted inst and handles it.

So driving the (possibly garbage) operand data to LSQ is harmless: LSQ detects the fault in `executeLoad`/`executeStore` before computing the effective address from those operands. The spec should just say so.

**Subtle note (beyond the reviewer's point):** the spec §3.3 note claims `forwardOldRegs` is "unconditional for predicate-false instructions … applies to both memory and non-memory." In gem5, `forwardOldRegs()` is called **only** on the non-mem path (`iew.cc:1267-1268`); predicate-false *stores* go through `executeStore` + early-completion (`iew.cc:1242-1251`) without `forwardOldRegs`. For stores (no dest reg) the architectural effect is the same (no useful write); for predicate-false *atomics* with a dest reg the two diverge. This is out of scope for M4 but should be flagged for a separate predicate-path audit (it touches the round-2 C6 resolution, which is not re-litigated here — only noted).

**Decision:** Purely internal → propose fix (clarifying note only).

**Proposed spec change:** Add a note to §3.5 after line 288:
> For memory instructions carrying a pre-execution fault, `lsq_execute_base_data`/`lsq_execute_store_data` are **don't-care**: the LSQ detects the fault inside `executeLoad`/`executeStore` (gem5 `iew.cc:1213, 1229`) before using the operands to compute an effective address. ReadOperand still drives the operands (the read happened in Phase A regardless of fault), but their values are ignored by the LSQ for faulted instructions.

---

### M5 — Cross-class store data width not addressed (`DataWidth` vs `MaxDataWidth`) — **VALID (Medium, internal)**

**Validity: VALID.** `DataWidth` is ambiguous and under-wide for vector/FP store data.

**Evidence:**
- ReadOperand §1.4 lines 70–71: `lsq_execute_base_data[MaxWidth]` and `lsq_execute_store_data[MaxWidth]` typed `DataWidth`.
- ReadOperand §1.3 line 53: `fu_operand_data[MaxWidth][MaxSrcRegs]` typed `DataWidth`.
- ReadOperand §1.2 line 42: `rf_read_data[MaxWidth × MaxSrcRegs]` typed `DataWidth`.
- O3_Execution_Spec §4.1 line 414: `LSU_FLOAT_STORE` has "1 int + 1 float src" — store data comes from FloatRegFile (FltDataWidth=64).
- O3_Execution_Spec §4.2 line 432: `VEC_*` categories (future) carry vector data.
- PhysRegFile §7 line 377: `MaxDataWidth = max(IntDataWidth, FltDataWidth, VecDataWidth=512–2048, VecPredDataWidth=256–512, MatDataWidth=512–4096)`.
- PhysRegFile §2.2 line 38: wide-class reads return `MaxDataWidth`-wide values.

`DataWidth` is class-specific and varies (64 for Int/Float, up to 4096 for Mat). A single bus carrying any class's data must be `MaxDataWidth`-wide to avoid truncation.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** Globally replace `DataWidth` with `MaxDataWidth` in §1.2 (`rf_read_data`), §1.3 (`fu_operand_data`), §1.4 (`lsq_execute_base_data`, `lsq_execute_store_data`). Add a one-line note in §1.2: "All operand data buses are `MaxDataWidth`-wide (PhysRegFile §7) to accommodate any register class without truncation; scalar classes use only the low `DataWidth[class]` bits." Update the §6 parameter table to reference `MaxDataWidth` (cross-ref PhysRegFile §7).

---

### L1 — `rf_read_ready` backpressure stall mechanism not specified — **VALID (Low, internal)**

**Validity: VALID.** The stall semantics are underspecified, but the signal defaults to 1 and §6.1 structurally prevents oversubscription.

**Evidence:** ReadOperand §1.2 line 41 (`rf_read_ready`, default 1) and §3.1 line 156 ("if deasserted, stall the slot (do not advance iq_to_exec)"). Per-slot stalling of a pipeline register is non-trivial (per-slot valid + bubble insertion, or global stall).

**Decision:** Purely internal → propose fix (global stall, fatal-error safety net).

**Proposed spec change:** Replace §3.1 line 156 with: "If `rf_read_ready == 0`, ReadOperand deasserts the **entire** `iq_to_exec` advance for this cycle (global stall — all slots hold). Per §6.1, `NumPhysRegFileReadPorts >= MaxWidth × MaxSrcRegs` per class structurally prevents oversubscription, so `rf_read_ready` is a fatal-error safety net that should never deassert in correct operation. If a per-slot stall is desired in a future design, it requires per-slot valid bits with bubble insertion and is out of scope here."

---

### L2 — `rf_read_reg_class[]` flat-indexed but per-class port budgeting needed — **VALID (Low, internal, no action)**

**Validity: VALID but already captured.** The §6.1 constraint `NumPhysRegFileReadPorts >= MaxWidth × MaxSrcRegs` (per-class) covers worst-case mix. The reviewer's multi-class port-budgeting concern (e.g., float load reads IntReg for base) is a stricter bound only if ports are *dedicated* per class; with the §6.1 per-class budget, MaxWidth×MaxSrcRegs per class already bounds it. **No spec change needed.** Concur with reviewer's "no action needed."

---

### L3 — `operand_buf` purpose ambiguous with corrected timing — **VALID (Low, internal, subsumed by C1)**

**Validity: VALID.** The current §2.2 description ("bridges the Phase A read (Issue cycle) and the Phase B/B2 handoff (Execute cycle)") becomes inaccurate once C1 is fixed by Option A.

**Decision:** Purely internal → propose fix (folded into C1 fix).

**Proposed spec change:** Update §2.2 to: "`operand_buf` stages packaged operands when `RF_READ_LATENCY == 1` (latch read data for one Execute cycle before handoff). When `RF_READ_LATENCY == 0`, it is a combinational pass-through (no register state)." If C1 Option B is chosen instead, delete `operand_buf` entirely (operands ride in `iq_to_exec`).

---

### L4 — Redundant / confusing dual-timing description in §4.2 — **VALID (Low, internal, subsumed by C1)**

**Validity: VALID.** §4.2 line 343 says operands are "latched into `iq_to_exec`," but §2.1 says `iq_to_exec` carries `DynInstWidth` (not packaged operands) — `operand_buf` is what holds packaged operands. This inconsistency collapses once C1 is fixed.

**Decision:** Purely internal → propose fix (folded into C1 fix).

**Proposed spec change:** Rewrite the §4.2 table after the C1 fix so each row describes: (a) where `rf_read_req` is driven (Execute, from `fromIssue[]`), (b) when `rf_read_data` is available (same Execute cycle for L=0; next cycle for L=1), (c) when package+handoff occur (Execute for L=0; Execute+1 for L=1). Delete the "latched into `iq_to_exec`" phrasing — `iq_to_exec` carries only the DynInst.

---

### L5 — `fu_fu_idx` correlation between IQ allocation and Execute handoff — **VALID (Low, internal)**

**Validity: VALID.** The correlation is correct but fragile for pipelined FUs; a cross-reference note prevents confusion.

**Evidence:**
- ReadOperand §1.1 line 27 / §1.3 line 57: `fu_idx` allocated at IQ (Issue cycle N), carried through `iq_to_exec_fu_idx_reg`, handed off at Execute (N+D).
- FUPool §2.5.2 (pipelined shift-register): pipelined FUs support multiple in-flight ops via the shift-register pipeline, matched by `seqNum` (not `fu_idx` alone).
- IQ §3.5 line 146: `freeUnitNextCycle` is called at issue for pipelined FUs — the FU can be reallocated at N+1 while the previous inst is still in `iq_to_exec`.

For non-pipelined FUs, `unitBusy` stays set until completion (FUPool §2.5.1), so `fu_idx` correlation is safe. For pipelined FUs, the shift-register pipeline (keyed by seqNum) handles multi-in-flight tracking — `fu_idx` alone is insufficient, but FUPool already does the right thing.

**Decision:** Purely internal → propose fix (cross-reference note).

**Proposed spec change:** Add a note to §1.3 after line 57:
> `fu_fu_idx` is carried through from IQ allocation (§1.1). For **non-pipelined** FUs, `unitBusy` stays set until completion (FUPool §2.5.1), so the `fu_idx` correlation is stable. For **pipelined** FUs, the FU may be freed (`freeUnitNextCycle`, IQ §3.5) and reallocated before this instruction reaches Execute; FUPool matches the compute request to its shift-register pipeline via `fu_inst_seqnum` (not `fu_idx` alone), per FUPool §2.5.2. ReadOperand merely forwards both `fu_fu_idx` and `fu_inst_seqnum` — it does not track FU liveness.

---

## Cross-Block Conflicts

Two issues cannot be resolved by editing ReadOperand alone and require main-agent arbitration:

| ID | Conflict | Blocks affected | Recommendation |
|----|----------|-----------------|----------------|
| **H1** | IQ↔ReadOperand interface type: IQ §3.4 defines `issue_req` as a `CallerIfcCL` method with a 1-cycle registered bundle at the boundary; ReadOperand §1.1/§7 defines the same edge as wire signals (`iq_issue_*`) and claims ReadOperand owns the `iq_to_exec` pipeline register. The two models also disagree on who owns the staging register. Secondary: `IssueWidth` (IQ) vs `MaxWidth` (ReadOperand) naming. | `IQ_Block_Spec.md` §3.4; `ReadOperand_Block_Spec.md` §1.1, §7 | Adopt **wire-based** interface (ReadOperand's proposal) — consistent with `fu_operand`/`lsq_execute_req` (also wires), consistent with gem5's `TimeBuffer<IssueStruct>` (`iew.hh:322`), preserves ReadOperand's caller-only invariant, avoids CallerIfcCL overhead on a wide DynInst bus. Reconcile IQ §3.4 to drive wires; unify width name to `MaxWidth`. |
| **H3** | Monolithic-fallback flag + DynInst pass-through on `fu_operand`: ReadOperand §3.1 line 190 and FUPool §2.4 line 240 both reference a `monolithic` flag, but neither `fu_operand` (ReadOperand §1.3) nor `pending_compute` (FUPool §2.8) defines it. The monolithic path also needs the `DynInst`/`xc` for `inst.execute(xc)`, which `fu_operand` does not carry. | `ReadOperand_Block_Spec.md` §1.3, §3.4; `FUPool_Block_Spec.md` §2.4, §2.8 | Add `fu_is_monolithic[MaxWidth]` (1 bit) and `fu_inst[MaxWidth]` (DynInstWidth) to the `fu_operand` bundle, mirroring the existing `lsq_execute_inst[MaxWidth]` (§1.4). Update FUPool `pending_compute` and dispatch semantics to branch on `is_monolithic`. |

Both recommendations favor the ReadOperand spec's existing conventions (wires for datapath handoffs, DynInst pass-through for monolithic mirroring LSQ handoff). If the main agent disagrees, the larger edits fall on ReadOperand (it would have to expose a `CalleeIfcCL issue_req` for H1, or invent a separate monolithic path for H3).

---

## Summary Table

| ID | Sev | Validity | Type | Decision | Spec change |
|----|-----|----------|------|----------|-------------|
| C1 | Critical | VALID | Internal | Propose fix (Option A) | Move `rf_read_req` to Execute cycle (from `fromIssue[]`); rewrite §1.2, §1.1 note, §3.1, §4.2, §4.3, §4.5, §7 |
| H1 | High | VALID | **Cross-block** | **Flag for arbitration** | Recommend wire-based (ReadOperand proposal); reconcile IQ §3.4; unify `MaxWidth`/`IssueWidth` |
| H2 | High | VALID | Internal | Propose fix | Add `srcRegClass` (via `PhysRegId.classValue()`) to §1.1 payload description + note |
| H3 | High | VALID | **Cross-block** | **Flag for arbitration** | Add `fu_is_monolithic[]` + `fu_inst[]` to §1.3 and FUPool §2.4/§2.8 |
| M1 | Medium | VALID | Internal | Propose fix | Read `tid` from `iq_to_exec_reg[stage][slot].tid` in §3.6 @update_ff loop |
| M2 | Medium | VALID | Internal | Propose fix | Add IQ readiness invariant note to §1.1/§3.1 |
| M3 | Medium | VALID | Internal + parent inconsistency | Propose fix (ReadOperand) + flag parent §3.1 line 233 | Add §3.7 NoNeedFU short-circuit; correct parent spec separately |
| M4 | Medium | PARTIALLY VALID | Internal | Propose fix (note) | Add don't-care note for faulted-mem operands in §3.5; flag predicate-false-mem `forwardOldRegs` divergence for separate audit |
| M5 | Medium | VALID | Internal | Propose fix | `DataWidth` → `MaxDataWidth` in §1.2/§1.3/§1.4 + note |
| L1 | Low | VALID | Internal | Propose fix | Specify global `iq_to_exec` stall on `rf_read_ready==0`; fatal-error safety net |
| L2 | Low | VALID | Internal | No action | Already captured by §6.1 |
| L3 | Low | VALID | Internal | Propose fix (folded into C1) | Update §2.2 `operand_buf` description post-C1 |
| L4 | Low | VALID | Internal | Propose fix (folded into C1) | Rewrite §4.2 table post-C1 |
| L5 | Low | VALID | Internal | Propose fix | Add pipelined-FU `seqNum`-matching cross-reference note to §1.3 |

**Counts:** 14 issues (1 Critical, 3 High, 5 Medium, 5 Low). 2 cross-block conflicts (H1, H3) flagged for main-agent arbitration. 12 internal fixes proposed (C1 fix subsumes L3/L4). 1 parent-spec inconsistency noted (O3_Execution_Spec §3.1 line 233 vs IQ §3.4 vs gem5 `inst_queue.cc:912-939`) for separate correction. 1 additional predicate-path divergence noted (M4 sub-note) for separate audit without re-litigating round-2 C6.

# WriteBack CL Block Spec Review

**Reviewed file:** `docs/block_spec_cl/WriteBack_Block_Spec.md` (673 lines)
**Reviewer:** Automated spec review
**Date:** 2025-04-26
**Review criteria:** Coverage, Correctness, Consistency, HW-friendliness, Conciseness

---

## Overall Assessment

The WriteBack CL block spec is a well-structured and largely thorough specification that correctly defines the new Phase C owner block extracted from the monolithic IEW per ADR 0007. It successfully captures the canonical Phase C ordering (`wakeDependents → setReg → rf_write → wb_rob_update`) from ADR 0001, the FUPool→WriteBack→IQ completion routing from ADR 0009, and the FUPool-owns-Phase-B / WriteBack-owns-Phase-C separation from ADR 0006. The in-flight tracking table, pending WB queue, SC datapath/control split, and squash/drain handling are all present and well-described.

However, there are **3 high-severity issues** (missing cross-block interfaces, incorrect writeback filter semantics), **6 medium-severity issues** (hardcoded dest_count, missing signals, interface dimensioning mismatches, pseudocode errors), and **4 low-severity issues** (hierarchy labeling, unpopulated fields, etc.) that must be resolved before this spec can serve as a definitive implementation reference.

**Verdict: Changes requested** — the high-severity issues (particularly the missing mispredict signaling path to IEW Control) are blocking.

---

## Issues Found

### HIGH Severity

#### H1. Missing `wb_mispredict_*` outputs to IEW Control (§1.9)

**Location:** §1.9 (lines 144–150); cross-ref: `IEWControl_Block_Spec.md` §1.5 (lines 74–76)

**Problem:** WriteBack's output to IEW Control (§1.9) defines only `wb_drain_done` and `wb_sc_result`. However, IEW Control §1.5 explicitly lists three mispredict-related status inputs it expects from WriteBack:

| Signal | Source | Description |
|--------|--------|-------------|
| `wb_mispredict_valid[MaxThreads]` | WriteBack | A branch resolution arrived this cycle with a mispredict |
| `wb_mispredict_inst[MaxThreads]` | WriteBack | Mispredicted branch info (seqNum, tid, pc, branchType, predictedTarget, branchTaken) |
| `wb_branch_taken[MaxThreads]` | WriteBack | Actual branch direction |

These signals are required for IEW Control's squash origination (§3.1 "Squash origination (branch mispredict from WriteBack, memory violation from LSQ)"). Without them, mispredicted branches cannot trigger redirects, breaking control flow.

Additionally, the mispredict signal must carry the complete `BranchInfoWidth` payload (seqnum, PC, predicted target, actual target, branch type) so IEW Control can populate `ic_mispredict_inst` and `ic_next_pc` on `iew_to_commit` (IEWControl §1.1 lines 29–31).

**Suggested fix:** Add `wb_mispredict_valid[MaxThreads]`, `wb_mispredict_inst[MaxThreads]` (BranchInfoWidth), and `wb_branch_taken[MaxThreads]` to the WriteBack→IEW Control output table in §1.9. Add logic in §3.2 (Phase C) to detect branch mispredicts and drive these signals (concurrent with wb_rob_update).

---

#### H2. Missing `branch_taken`/`branch_mispredict`/`branch_info` signals on `fu_complete` (§1.1)

**Location:** §1.1 (lines 25–31); cross-ref: §1.8 (lines 125–126), FUPool_Block_Spec §1.2 (lines 68–73), §3.2 pseudocode (lines 302–303)

**Problem:** The `fu_complete` interface carries `result_data[]` (register write data) but does not carry branch resolution metadata (`branch_taken`, `branch_mispredict`, `actual_target/pc`). Yet §1.8 defines `wb_rob_update_branch_taken` and `wb_rob_update_branch_mispredict`, and H1 requires these to be forwarded to IEW Control. The Phase C pseudocode (§3.2 lines 302–303) reads `inst.branch_taken` and `inst.branch_mispredict` from the pending WB queue entry, but:
1. The pending WB queue element (§2.2 line 197) declares these fields.
2. The FUPool completion handler (§3.1 lines 253–262) pushes entries with "..." and never populates these fields.
3. The LSQ handler (§3.4 lines 344–354) also does not populate them (correctly—memory ops are not branches).

FUPool §1.2 fu_complete signals (lines 68–73) also omit branch metadata, and the pyisa `execute_func` returns only `result_data[MaxDestRegs]` (FUPool §2.4 line 223), not branch info. The Branch cluster (FUPool §2.1 line 164) executes branch/jump/call/return ops and must produce taken/mispredict/actual-target as part of completion.

**Suggested fix:**
1. Add `fu_complete_branch_taken` (1 bit), `fu_complete_branch_mispredict` (1 bit), and `fu_complete_branch_info` (BranchInfoWidth—carries actual target, branch type, etc.) to the `fu_complete` signal table in §1.1.
2. Propagate these through the pending WB queue push in §3.1.
3. Update FUPool spec §1.2 to match.

---

#### H3. Writeback filter incorrectly blocks younger instructions behind `!isExecuted` (§3.3, §4.3)

**Location:** §3.3 (line 320), §4.3 (lines 493–496); cross-ref: gem5 `iew.cc:1387–1426`

**Problem:** The writeback filter states that `!inst.isExecuted()` causes the queue head to be "retained" with "younger entries stall behind." §4.3 line 496 claims "This matches gem5's behavior for strictly-ordered loads and deferred SC completion."

This is **incorrect** and does not match gem5. In gem5's `writebackInsts()` (`iew.cc:1387–1426`):
```cpp
while (toCommit->insts[inst_num] != NULL) {
    DynInstPtr inst = toCommit->insts[inst_num];
    if (!inst->isSquashed()) {
        ppToCommit->notify(inst);          // ALWAYS sent to commit
        if (inst->isExecuted() && inst->getFault() == NoFault) {
            instQueue.wakeDependents(inst); // only wake/setReg when executed
            for (int i=0; i<inst->numDestRegs(); i++)
                scoreboard->setReg(inst->renamedDestIdx(i));
        }
    }
    inst_num++;  // ALWAYS advances, never stalls on !isExecuted
}
```

Key differences:
1. **All instructions are forwarded to commit** (`ppToCommit->notify`) regardless of executed status — the ROB handles ordering/waiting.
2. **The loop always advances** to the next instruction — there is no head-of-line blocking.
3. **Wake/setReg are gated** by `isExecuted()`, but instruction progress is not.
4. Non-executed instructions (e.g., strictly-ordered loads waiting for commit release) are sent to commit, later **replayed** (re-executed via retry), and come through writeback a second time when they have completed.

The spec's "retain and block" behavior would cause a strictly-ordered load at the queue head to block all younger completing instructions for many cycles (until commit releases it), creating unnecessary head-of-line blocking. This is both a performance bug and a semantic mismatch with gem5.

**Suggested fix:**
1. Change the `!isExecuted` filter behavior from "Skip — retain in queue" to "Phase C partial: forward to ROB (`wb_rob_update_set_completed=0` or separate `wb_rob_update_set_executed=0`), suppress `rf_write`/`sb_set`/`wake`, advance queue pointer."
2. Remove the "Retains queue head — younger entries stall behind" and "pointer does NOT advance" semantics.
3. Update §4.3 line 496 to accurately describe gem5 behavior.
4. Ensure the ROB can handle instructions that arrive at writeback but aren't yet executed (ROB marks them not-ready; commit waits).

---

### MEDIUM Severity

#### M4. LSQ response handler hardcodes `dest_count: 1` — wrong for regular stores (§3.4)

**Location:** §3.4 line 348

**Problem:**
```python
pending_wb_queue.push({
    ...
    result_data:   [{valid: 1, data: resp.result}],   # single dest for loads/AMO
    dest_count:    1,                           # loads/AMO have 1 dest
    ...
})
```

The `lsq_execute_resp` is sent for **all** memory operations: loads (1 dest), AMOs (1 dest), SC (1 dest), and **regular stores (0 dests)**. Regular non-AMO/non-SC stores have no destination register — they write only to memory. The LSQ calls `execute_resp(seqnum, tid, is_load=0, fault=NoFault, result=0, forwarding_valid=0)` for stores (LSQ §3.4 line 483). With `dest_count=1` hardcoded, regular stores would incorrectly assert `rf_write_req_valid` and `wb_sb_set_req_valid` for a non-existent dest register (entry.dest_phys_reg[0] would be uninitialized/zero).

**Suggested fix:** Change `dest_count: 1` to `dest_count: entry.dest_count` (from the in-flight table, set authoritatively at `ro_inst_issued`). Correspondingly, construct `result_data[]` to match: for dest_count=0, all entries are `{valid:0}`; for dest_count=1, result_data[0] = resp.result.

---

#### M5. `lsq_execute_resp` missing effective address — `wb_rob_update_effective_addr` has no source (§1.2, §1.8)

**Location:** §1.2 (lines 38–46), §1.8 (line 126), §3.4 (lines 344–354); cross-ref: LSQ_Block_Spec §1.4 (line 58), §2.2 (line 144 `phys_addr`)

**Problem:** `wb_rob_update_effective_addr[WritebackWidth]` is defined (§1.8) as the effective address for load/store, but neither `fu_complete` (correctly—ALU ops have no memory address) nor `lsq_execute_resp` carries this field. The LSQ `execute_resp` args are `(seqnum, tid, is_load, fault, result, forwarding_valid)` (LSQ §1.4 line 58) — no address. The effective/physical address is stored in LSQ internal state (`state_lq[].phys_addr`, `state_sq[].phys_addr`, LSQ §2.2/§2.3 lines 144/177) but is not transmitted to WriteBack.

For FUPool-completing ops, `effective_addr` can be zero/don't-care (non-memory). For LSQ-completing ops (loads/stores/AMO/SC), WriteBack has no way to populate `wb_rob_update_effective_addr`.

**Suggested fix:** Add `lsq_execute_resp_effective_addr` (AddrWidth) to §1.2. The LSQ should populate this from `state_lq[lq_idx].phys_addr` / `state_sq[sq_idx].phys_addr` when issuing `execute_resp`. Alternatively, add a separate query interface from WriteBack to LSQ for address lookup, but adding it to execute_resp is simplest.

---

#### M6. `rf_write` interface dimensioned as `WritebackWidth` slots, inconsistent with multi-dest and per-class write ports (§1.5)

**Location:** §1.5 (lines 82–87), §3.2 (lines 291–295); cross-ref: §1.6 wb_sb_set (lines 97–98, correctly uses `WritebackWidth × MaxDestRegs`), PhysRegFile_Block_Spec §2.2 (line 51 fixed port mapping, line 57 budget)

**Problem:** `wb_sb_set_req_valid` is correctly dimensioned `WritebackWidth × MaxDestRegs` with flat indexing `slot*MaxDestRegs + d` (matching Scoreboard §1.1 line 20 which expects `wbWidth × MaxDestRegs` setReg slots). However, `rf_write_req_valid` is dimensioned only `WritebackWidth` (one per writeback slot, not per dest register). The §3.2 pseudocode loops over `d in 0..inst.dest_count-1` and asserts `rf_write_req_valid = 1` for each dest — but this would overwrite the same signal in combinational logic, and there are not enough valid bits for multi-dest.

Additionally, PhysRegFile uses **per-class** write ports (`WritePorts_Int`, `WritePorts_Float`, etc.) with **fixed port mapping** (PhysRegFile §2.2 line 51: "writeback slot w ↔ pending slot w (no runtime arbitration)"). It requires "the Writeback stage structurally guarantees ≤ WritePorts[class] writes/cycle" (line 57). An instruction with two integer dests (e.g., on ISAs with condition codes or paired registers) writing from writeback slot w would consume two Int write ports, but the fixed mapping assigns slot w to pending slot w per class.

Three sub-issues:
1. **Flat dimension mismatch:** rf_write should be dimensioned `WritebackWidth × MaxDestRegs` like wb_sb_set, or writeback slots must be allocated per-write (not per-instruction) with an internal mux.
2. **Per-class port arbitration:** When `WritebackWidth=2` and `MaxDestRegs=2`, worst-case writes per class could be up to 4 (if two multi-dest instructions target the same class), but PhysRegFile provides only `WritePorts[class] = WritebackWidth` ports. Either WritePorts must be `WritebackWidth × MaxDestRegs`, or WriteBack must arbitrate/stall when per-class budgets are exceeded, or multi-dest instructions must be restricted to one dest per class (structurally).
3. **Fixed port mapping compatibility:** The current fixed mapping assumes writeback slot index w maps directly to PhysRegFile write port w per class. With multi-dest, a second dest needs a second port index.

**Suggested fix:**
1. Dimension `rf_write_req_valid`, `rf_write_phys_reg`, `rf_write_data`, `rf_write_reg_class` as `[WritebackWidth × MaxDestRegs]` arrays with flat indexing, matching wb_sb_set.
2. Either increase PhysRegFile `WritePorts[class]` to `WritebackWidth × MaxDestRegs`, or add explicit per-class write port arbitration in §3.2 (with stalling when budget exceeded), or document the structural constraint that multi-dest instructions never write two regs to the same class in the same cycle (true for RISC-V, may not hold for all ISAs).
3. Update §1.5 commentary and PhysRegFile §2.2/§4.2 to be consistent.

---

#### M7. `pinnedWritesToComplete` indexing and decrement logic errors (§2.3, §3.2)

**Location:** §2.1 (line 166 entry fields), §2.3 (line 216), §3.2 pseudocode (lines 282–288)

**Problem:**
1. **Missing entry field:** §2.1 lists in-flight entry fields but does not include `pinnedWritesToComplete`. §2.3 declares it as a separate `pinnedWritesToComplete[seqnum]` array indexed by seqnum, which would require a separate CAM/addressable structure. Since every in-flight instruction has this counter, it should be a field of the in-flight table entry (alongside `issued`, `executed`, `pending_wb`), not a separate seqnum-indexed array.
2. **Incorrect decrement pseudocode:**
```python
# Line 282:
pinnedWritesToComplete[inst.seqnum]--        # decrement per dest

# Lines 285-288:
for dest in inst.dest_phys_reg[:inst.dest_count]:
    if pinnedWritesToComplete[inst.seqnum] == 0:
        wb_sb_set_req_valid = 1
        wb_sb_set_phys_reg  = dest
```
The decrement (line 282) fires **once per instruction** (before the loop), not **once per dest** as the comment says. The loop then checks `== 0` for each dest — but with a single decrement of `dest_count` → `dest_count-1`, the counter is never 0 for dest_count ≥ 2. The correct logic should be:
```python
remaining = inst.pinned_writes_remaining
for d, dest in enumerate(inst.dest_phys_reg[:inst.dest_count]):
    remaining -= 1
    if remaining == 0:
        wb_sb_set_req_valid[flat_idx] = 1
        wb_sb_set_phys_reg[flat_idx] = dest
```
Or (since §2.3 line 218 acknowledges "all dests of an instruction complete in a single Phase C cycle"), simply assert wb_sb_set for all dests unconditionally after rf_write — the counter is essentially dead code for the common path but must be correct for edge cases.

**Suggested fix:**
1. Move `pinned_writes_remaining` into the in-flight table entry fields (§2.1).
2. Fix the pseudocode in §3.2 to decrement per-dest within the loop and assert setReg when reaching 0.
3. Update §2.3 to reference it as an entry field rather than a separate array.

---

#### M8. LSQ completion handler does not set `executed=1` (§3.4)

**Location:** §3.4 (lines 344–354); cross-ref: §3.5 (line 380, which does set executed=1 for SC failure), §1.4 (line 74)

**Problem:** §3.5 step 3 for SC failure explicitly sets `executed=1` in the in-flight table when the `WritebackEvent` fires (line 380). However, the normal LSQ response path (§3.4 lines 344–354) only sets `entry.pending_wb = 1` (line 354) and does **not** set `entry.executed = 1`. The executed flag is supposed to be set by `ro_inst_executed` (§1.4), which for memory instructions is asserted by LSQ (line 74). But:

- For async loads (D-Cache response), §4.4 line 504 says "sets ro_inst_executed" — suggesting LSQ does assert ro_inst_executed concurrently with lsq_execute_resp.
- For combinational stores/AMOs, does LSQ assert ro_inst_executed in the same cycle as execute_resp? LSQ §1.4 line 65 says ro_inst_executed is for "Load/store execute completes."
- For SC success, ro_inst_executed is asserted "at store writeback time" (§3.5 line 392).

If LSQ always asserts ro_inst_executed (a separate CallerIfcCL method) concurrently with or before execute_resp, then executed=1 will be set via the `ro_inst_executed` handler (§3.6 line 401). However, the ordering between two separate CallerIfcCL calls in the same cycle is not guaranteed in CL modeling. If execute_resp arrives in `pending_lsq_execute_resp` and ro_inst_executed arrives in `pending_ro_inst_executed` in the same cycle, the `@update_once` processing order matters: if execute_resp is processed first, pending_wb is set but executed is still 0, causing the filter to block in the next cycle.

More critically, for regular loads/stores/AMO that execute successfully, the LSQ should assert ro_inst_executed. But the LSQ spec does not show explicit ro_inst_executed calls alongside execute_resp calls (lines 303–304, 355–356, 418, 483). This could leave executed=0, causing the instruction to be stuck at the writeback filter.

**Suggested fix:**
1. For defensive correctness, set `entry.executed = 1` in the §3.4 push path (alongside `entry.pending_wb = 1`), at least for non-SC paths where the result has clearly arrived. The ro_inst_executed signal from LSQ can then be a no-if-already-set operation, or redundant.
2. Alternatively (preferred), explicitly document in §1.4/§3.4 that lsq_execute_resp and ro_inst_executed are always asserted in the same cycle for memory ops, and that ro_inst_executed is processed first in @update_once. But the defensive set is safer.
3. Verify LSQ spec calls ro_inst_executed at every execute_resp site.

---

#### M9. Per-cluster FUPool completion inputs not addressed (§1.1)

**Location:** §1.1 (line 23); cross-ref: ADR 0008 (5 clusters), FUPool_Block_Spec §2.1 (line 162–166 clusters), §1.2 (line 64 single port), §1.4 note (line 47)

**Problem:** §1.1 says "Single output port from FUPool (per ADR 0009)." However, ADR 0008 splits FUPool into 5 clusters (Int, Float, Branch, Vector, Mem). FUPool §2.1 confirms 5 clusters, each with its own FUs. FUPool §1.4 note (line 47) says interfaces in §1.4–§1.6 are replicated per cluster, but §1.1–§1.3 (including fu_complete) "carry an implicit cluster tag derived from fu_op_class" — suggesting a single shared interface. FUPool §1.2 line 77 says multi-completion per cluster uses `CompletionWidth = Min(IssueWidth, NumFUs_in_cluster)` slots with internal serialization.

The spec is ambiguous: are there 5 separate fu_complete CalleeIfcCL inputs to WriteBack (one per cluster FUPool instance), or one multiplexed/completion-bus input? If 5 clusters complete simultaneously (one per cluster), WriteBack must accept up to 5 completions in a single cycle, but §1.1 shows single-bit valid and single-value signals. The pending WB queue and backpressure mechanism must be sized for this.

**Suggested fix:** Clarify §1.1: either (a) define one fu_complete port per cluster (5 ports), each single-completion, and update §3.1 to iterate over all 5 pending per-cluster completions, or (b) define fu_complete as an arrayed interface `[NumClusters]` or with `CompletionWidth` slots, and document the FUPool-internal serialization/arbiter. Ensure the pending WB queue enq bandwidth matches the worst-case per-cycle completions (5 per-cluster + LSQ responses).

---

### LOW Severity

#### L10. Sibling spec hierarchy labeling is incorrect (line 5)

**Location:** Lines 5–7

**Problem:** Line 5 lists "Sibling specs (control plane): IEW_Block_Spec, Dispatch_Block_Spec, IQ_Block_Spec, IEWControl_Block_Spec." Per ADR 0007, the hierarchy is:
- O3 Execution (parent)
  - IEW (control plane container)
    - Dispatch (child of IEW)
    - IQ (child of IEW)
    - IEW Control (child of IEW)
  - ReadOperand (datapath sibling)
  - FUPool (datapath sibling)
  - LSQ (datapath sibling)
  - **WriteBack (datapath sibling)**  ← this block
  - Scoreboard (shared resource sibling)
  - PhysRegFile (shared resource sibling)

Dispatch, IQ, and IEW Control are **children of IEW**, not siblings of WriteBack. IEW_Block_Spec IS a sibling (same parent O3 Execution). This is cosmetic but could cause confusion about the block hierarchy.

**Suggested fix:** Restructure lines 5–7:
- **Sibling specs (datapath):** ReadOperand_Block_Spec, FUPool_Block_Spec, LSQ_Block_Spec
- **Sibling spec (control plane container):** IEW_Block_Spec
- **Nieces/nephews (children of IEW):** Dispatch_Block_Spec, IQ_Block_Spec, IEWControl_Block_Spec
- **Sibling specs (shared resources):** PhysRegFile_Block_Spec, Scoreboard_Block_Spec

---

#### L11. Pending WB queue element declares fields never populated (§2.2)

**Location:** §2.2 line 197; cross-ref: §3.1 (lines 253–262), §3.4 (lines 344–354)

**Problem:** The pending WB queue element declares `branch_taken, branch_mispredict, effective_addr, misc_reg_val[], misc_reg_idx[]` (line 197). However:
- `branch_taken`/`branch_mispredict` are never assigned in the §3.1 or §3.4 push pseudocode (both use "..." which omits them). This is a consequence of H2 (missing branch signals on fu_complete).
- `effective_addr` is never assigned (consequence of M5).
- `misc_reg_val[]`/`misc_reg_idx[]` are never assigned and never driven in §3.2 outputs.

These fields either need to be properly populated (once H2/M5 are fixed) or removed if unused (misc reg writes typically occur at commit, not writeback).

**Suggested fix:** After fixing H2 and M5, ensure all pending WB queue fields are populated in §3.1/§3.4. Remove `misc_reg_val[]`/`misc_reg_idx[]` if not used at writeback, or document when they are valid.

---

#### L12. Misc reg write signals in wb_rob_update have no producer (§1.8)

**Location:** §1.8 line 127; cross-ref: §3.2 (lines 297–305)

**Problem:** `wb_rob_update_misc_reg_val[WritebackWidth][MaxMiscRegs]` and `wb_rob_update_misc_reg_idx[WritebackWidth][MaxMiscRegs]` are defined but never assigned in the §3.2 pseudocode (lines 297–305 only assign set_completed, fault, branch_taken, branch_mispredict, dest_reg, result). Neither fu_complete nor lsq_execute_resp carries misc reg data. In typical OoO pipelines (including gem5), CSR/misc register writes occur at commit time (in-order, non-speculative), not at execute/writeback.

**Suggested fix:** Remove misc_reg_val/misc_reg_idx from wb_rob_update if WriteBack is not responsible for forwarding them. If some ISAs require misc reg writes at execute, document the source path and add signals to fu_complete.

---

#### L13. FUPool fault hardcoding may be incomplete (§3.1 line 260)

**Location:** §3.1 line 260

**Problem:** Line 260 hardcodes `fault: NoFault` with comment "FUPool Phase B is pure compute." In gem5, `inst->execute()` can return faults for non-memory instructions (e.g., illegal instructions, unimplemented opcodes, floating-point exceptions configured to trap), though many such faults are detected at decode/rename. The FUPool spec §2.4 line 240 mentions a `monolithic_execute` wrapper that calls `inst.execute(xc)` for incompatible categories, which can produce faults.

If FUPool's pyisa dispatch or monolithic path can produce faults for non-memory instructions, the fault must be propagated via fu_complete and should not be hardcoded to NoFault.

**Suggested fix:** Add `fu_complete_fault` to §1.1 (default NoFault for pure compute ops) and use it in §3.1 instead of hardcoding NoFault. If this is a deliberate architectural decision that Phase B ALU compute cannot fault (faults detected pre-execute), add an explanatory note referencing the decision/ADR.

---

## Coverage Checklist (per user-requested items)

| Required Feature | Covered? | Notes |
|------------------|----------|-------|
| Input from FUPool: fu_complete_valid/seqnum/result_data[] | ✅ Yes | §1.1 — but missing branch flags (H2) and fault (L13) |
| Input from LSQ: load completion (D-Cache data return) | ✅ Yes | §1.2 lsq_execute_resp — but missing effective_addr (M5), dest_count bug (M4), executed flag (M8) |
| PhysRegFile write ports (rf_write, multi-dest/arrayed) | ⚠️ Partial | §1.5 — dimensioning mismatch (M6), per-class arbitration not addressed |
| Scoreboard setReg for each dest reg | ✅ Yes | §1.6 — correctly dimensioned, but pinnedWrites logic buggy (M7) |
| wb_wake_seqnum output to IQ | ✅ Yes | §1.7 — correctly specified per ADR 0009 |
| wb_rob_update output to ROB | ⚠️ Partial | §1.8 — branch/effective_addr/misc fields have no source (H2, M5, L12) |
| iew_to_commit signaling (mispredict/violation squash) | ❌ No | Misrouted: per ADR 0007, mispredict signals go WriteBack→IEW Control (iew_to_commit is IEW Control→Commit). WriteBack→IEW Control mispredict signals missing (H1) |
| In-flight instruction tracking (issued/executed/completed) | ✅ Yes | §2.1 — good CAM design, correct sizing per ADR 0009 |
| Sub-step ordering: wakeDependents → setReg → rf_write → wb_rob_update | ✅ Yes | §3.2 — correct canonical order per ADR 0001 / parent spec §3.4 |
| Store-conditional result handling | ✅ Yes | §3.5 — clean datapath/control split per ADR 0007 |
| Drain/squash queries from IEW Control | ✅ Yes | §3.7, §3.8 — drain_done and squash filter present |

---

## Consistency Checklist (per user-requested items)

| Consistency Point | Consistent? | Notes |
|-------------------|-------------|-------|
| Owns Phase C only (ADR 0006/0007) | ✅ Yes | Explicitly stated lines 11–13 |
| Datapath sibling of IEW (ADR 0007) | ✅ Yes | Line 11; but sibling labeling misleading (L10) |
| Completion routing: FUPool→WriteBack→IQ (ADR 0009) | ✅ Yes | §1.1, §1.7 explicitly state this; fu_complete→IQ removed per FUPool spec |
| seqnum as identifier (no iq_idx in FUPool) (ADR 0009) | ✅ Yes | §1.1 line 32, §1.7 line 111 |
| In-flight table CAM (≤ IssueWidth × maxLatency) (ADR 0009) | ✅ Yes | §2.1 line 164 |
| wb_wake_seqnum to IQ (not fu_complete to IQ) (ADR 0009) | ✅ Yes | §1.7 |
| Phase C rf_write in WriteBack (not Phase B) (ADR 0001) | ✅ Yes | §1.5, §1.1 commentary line 87 |
| Sub-step ordering matches parent spec §3.4 | ✅ Yes | wake→setReg→rf_write→rob_update correct |

---

## HW-Friendliness Assessment

The in-flight table (small CAM ≤80 entries) and pending WB queue (bounded FIFO, depth WritebackWidth×2) are HW-friendly. The arrayed result interface correctly avoids dynamic muxing for multi-dest where possible. However:

1. **Write port arbitration (M6):** The rf_write interface needs either explicit per-class arbitration or structural over-provisioning to match PhysRegFile's fixed port mapping. Currently underspecified.
2. **Head-of-line blocking (H3):** The !isExecuted retain behavior would create unnecessary stalls in HW. Fixing it to process-and-advance (like gem5) is actually simpler HW (no stall logic at the queue head) and higher performance.
3. **Pending WB queue write bandwidth (M9):** With 5 FUPool clusters + LSQ, the queue must accept up to ~6 completions per cycle worst-case. The depth (2×WritebackWidth) may be insufficient if WritebackWidth is small (e.g., 2) and cluster completions burst.
4. **pinnedWritesToComplete as CAM-indexed array (M7):** Making it an in-flight entry field is HW-friendlier (no parallel CAM lookup needed).

---

## Conciseness Assessment

The spec is well-organized with clear sections (Interfaces, Data Structures, Functionalities, Timing, Data Flows, Parameters, CL Conventions). It avoids legacy gem5 function names except as cross-references and uses CL-model-appropriate terminology. §5 (data flow diagrams) and §7 (CL conventions table) are particularly clear. Suggested cleanups after fixing issues above:

- Remove `misc_reg_val[]`/`misc_reg_idx[]` from wb_rob_update and pending WB queue if unused (L11/L12).
- Remove or justify `pinnedWritesToComplete` as a separate counter if all dests always write in one cycle (§2.3 line 218 already notes it's largely redundant).
- Fix the §6 sibling hierarchy (L10) for clarity.

---

## Summary of Required Changes

| # | Severity | Issue | Section |
|---|----------|-------|---------|
| H1 | HIGH | Add wb_mispredict_* outputs to IEW Control | §1.9 |
| H2 | HIGH | Add branch_taken/mispredict/branch_info to fu_complete | §1.1, §3.1; coordinate with FUPool spec |
| H3 | HIGH | Fix !isExecuted filter to not block younger entries; don't claim gem5 match | §3.3, §4.3 |
| M4 | MEDIUM | Use entry.dest_count instead of hardcoding 1 in LSQ handler | §3.4 line 348 |
| M5 | MEDIUM | Add effective_addr to lsq_execute_resp | §1.2; coordinate with LSQ spec |
| M6 | MEDIUM | Fix rf_write dimensioning/arbitration for multi-dest and per-class ports | §1.5, §3.2; coordinate with PhysRegFile spec |
| M7 | MEDIUM | Fix pinnedWritesToComplete: entry field + correct decrement logic | §2.1, §2.3, §3.2 |
| M8 | MEDIUM | Set executed=1 in LSQ completion handler (or document ordering) | §3.4 |
| M9 | MEDIUM | Address per-cluster FUPool completion input bandwidth | §1.1 |
| L10 | LOW | Fix sibling hierarchy labeling | Lines 5–7 |
| L11 | LOW | Populate or remove unused pending WB queue fields | §2.2 |
| L12 | LOW | Remove or justify misc_reg signals in wb_rob_update | §1.8 |
| L13 | LOW | Add fault to fu_complete or document pure-compute guarantee | §1.1, §3.1 |

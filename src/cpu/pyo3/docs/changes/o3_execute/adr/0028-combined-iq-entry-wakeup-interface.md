# ADR 0028: Combined IQ Entry + wb_wake_destreg Wakeup Interface

> **Status:** Accepted
> **Date:** 2026-07-09
> **Relationship:** Supersedes `wb_wake_seqnum` (WB-G3) in WriteBack; eliminates `fu_or_lsq_done_idx`, `instList` as separate structure, seqnum CAM in IQ
> **Related:** ADR 0001 (Phase C regfile write), ADR 0008 (5 separated IQ clusters), ADR 0009 (FUPool completion via WriteBack), ADR 0020 (LSQ owns re-execution), ADR 0024 (StoreSetCL LSQ-private), ADR 0025 (WriteBack no-CAM)

## Context

The 2026-07-09 IQ grilling session identified two simplifications:

1. **Combined IQ entry**: The spec defined `instList[entry]` as a separate structure from IQ entries, with separate lifecycle management (IQ entry freed at issue, instList freed at `fu_or_lsq_done_idx` callback). This doubles entry management. Since the Instruction object passes from IQ→ReadOperand→FUPool/LSQ at issue time, the IQ entry can hold the object and be freed immediately at issue — no separate instList needed.

2. **wb_wake_destreg**: WriteBack's `wb_wake_seqnum((seqnum, decr_wb_outstanding))` required the IQ to CAM-lookup the producer's destination registers from its entries. But WriteBack already has `dest_phys_reg[]` in WBInfo — it can send the destination register flat indices directly. The IQ then does direct-indexed `dependGraph[flatIndex]` lookups with O(1) complexity — no CAM needed.

## Decision

### Combined IQ Entry

Each IQ entry IS the instruction object holder:

```
IQ Entry = {
    inst: Instruction object,        // from Dispatch
    tid: int,
    phys_dest_reg_flat: List[int],  // MaxDestRegs entries, for producer registration
    src_ready: List[bool],          // MaxSrcRegs, per-source readiness tracking
    dependents: List[List[int]],    // per-dest dependents list (or dependGraph-based)
}
```

Lifecycle:
- **Allocate** at dispatch: Instruction object stored, dependGraph updated, ready queue entry created.
- **Deallocate** at issue: Object reference moved to IQIssueReq bundle → ReadOperand → FUPool/LSQ. IQ entry freed.

Eliminates:
- `instList` as separate array
- `inst_list_idx` on issue bundle
- `fu_or_lsq_done_idx` CallerIfcCL from FU/LSQ to IQ
- instList lifecycle management (free at FU/LSQ completion → free at issue)

### wb_wake_destreg Interface

WriteBack→IQ wakeup signal:

```python
s.wb_wake_destreg = CallerIfcCL(Type=tuple)  # (dest_reg_flat_indices: List[int], decr_wb_outstanding: bool)
```

WriteBack extracts `dest_phys_reg[]` from `bundle.wbinfo` (populated by ReadOperand at Phase A, carried through FUPool/LSQ on completion bundles). The IQ processes:

```python
def wake_dependents(dest_reg_flat_indices, decr_wb_outstanding):
    for flat_idx in dest_reg_flat_indices:
        for dep in dependGraph[flat_idx]:
            dep.src_ready[src_idx] = True
            if all_srcs_ready(dep):
                ready_queue.push(dep)
    if decr_wb_outstanding:
        state_wbOutstanding -= 1
```

Supersedes `wb_wake_seqnum` — IQ no longer needs to CAM-lookup seqnum to find dest regs.

## Rationale

1. **No seqnum CAM**: IQ only uses seqnum for issue-time squash check (read from Instruction object `inst.seqNum`) and display/debug. No CAM needed for wakeup or entry management.

2. **Single entry lifecycle**: One allocate, one deallocate. No separate tracking for instList vs IQ entry.

3. **WriteBack already has dest regs**: WBInfo carries `dest_phys_reg[]` on every completion bundle. Forwarding it costs nothing in bandwidth (MaxDestRegs=2 integers) and saves the IQ a CAM.

4. **`fu_or_lsq_done_idx` eliminated**: The FUPool and LSQ no longer need a callback to IQ. They already receive the Instruction object on `fu_operand`/`lsq_execute_req` and forward it through the pipeline — the object lives as long as the completion bundle exists.

## Consequences

### WriteBack Changes
- Replace `s.wb_wake_seqnum = CallerIfcCL(Type=tuple)` → `s.wb_wake_destreg = CallerIfcCL(Type=tuple)`
- Replace `s.wb_wake_seqnum((seqnum, decr_wb_outstanding))` → `s.wb_wake_destreg((list(bundle.wbinfo.dest_phys_reg[:bundle.dest_count]), bundle.decr_wb_outstanding))`
- Update tests (TestDecrWbOutstanding) to verify dest_reg flat indices are sent

### IQ Changes
- Combined entry: single array with both dispatch metadata and readiness tracking
- No `instList` separate array
- No `fu_or_lsq_done_idx` CalleeIfcCL
- No seqnum CAM
- `wb_wake_destreg` CalleeIfcCL: direct `dependGraph[flatIndex]` lookup

### LSQ Changes
- Remove `fu_or_lsq_done_idx` CallerIfcCL
- Remove `ro_inst_executed` CallerIfcCL (already eliminated per ADR 0025)

### FUPool Changes
- No changes (already receives Instruction object on `fu_operand` per pyisa ADR 0002)

## Alternatives Considered

### wb_wake_seqnum (rejected)
WriteBack sends seqnum, IQ CAMs instList to find producer's dest regs, then walks dependGraph. Requires a seqnum→entry CAM per cluster. More state, more tracking.

### Separate instList (rejected)
IQ entry and instList entry have different lifecycles, requiring two free-lists, two allocation points, and `fu_or_lsq_done_idx` callback. Adds complexity for no benefit — the Instruction object passes to ReadOperand at issue time and IQ doesn't need it afterward.

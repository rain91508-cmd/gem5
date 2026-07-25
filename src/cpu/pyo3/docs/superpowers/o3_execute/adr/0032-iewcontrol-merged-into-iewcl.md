# ADR 0032: IEWControl Merged into IEWCL

> **Status:** Accepted
> **Date:** 2026-07-13
> **Relationship:** Follows ADR 0007 (IEW Control/Datapath Split); refines ADR 0020/0024 (LSQ-owns-re-execution). Marks `IEWControl_Block_Spec.md` as STALE.
> **Related:** ADR 0025 (WriteBack no-CAM — eliminated `ro_inst_executed`), ADR 0028 (Combined IQ entry — eliminated `fu_or_lsq_done_idx`)

## Context

ADR 0007 split the monolithic IEW into a control-plane block (IEWControl) and datapath siblings (ReadOperand, FUPool, LSQ, WriteBack). IEWControl owned 7 functions: squash origination/propagation, drain coordination, unified memory retry, SC completion/fault control, strictly-ordered replay, non-speculative scheduling forwarding, and backward-bus aggregation.

ADR 0020/0024 (LSQ-owns-re-execution) eliminated 4 of these functions:
- **Unified memory retry** → LSQ detects ALL memory-instruction stall/retry/block/unblock internally; `ic_retry` removed.
- **SC completion/fault control** → SC failure handled entirely in SQStoreCL (fast-complete without D-Cache write); `ic_sc_complete`/`ic_sc_fault`/`ic_sc_retry_ack` removed.
- **Strictly-ordered replay** → LSQ internally reschedules strictly-ordered loads until commit-head; no IEWControl coordination.
- **cache_unblocked retry release** → LSQ internally releases `block`-type retry holds; no IEWControl routing.

This leaves IEWControl with only 3 functions:
1. **ic_squash fan-out** — broadcast squash to sub-blocks (already implemented in IEWCL per Round 10/11)
2. **Drain coordination** — `stalls_drain` input + `ic_drain` broadcast + `drain_complete` query (planned: Phase 2 of 2026-07-13 coverage plan)
3. **Backward-bus aggregation** — gather IQ/LSQ/Dispatch free-entry/occupancy signals, fire `backward_ctrl_out` (planned: Phase 3)

## Decision

**Merge IEWControl INTO IEWCL.** No separate `iew_control_cl.py` file; the 3 remaining functions live as `@update_once`/`@update_ff` blocks in `iew_cl.py`. The parent (`IEWCL`) directly:
- Receives `bc_iew_squash` and fans out `ic_squash` to sub-blocks (Round 10/11 — already done)
- Receives `stalls_drain` via CalleeIfcCL, broadcasts `ic_drain` via 6 CallerIfcCL outputs, exposes `drain_complete` CalleeIfcCL (Phase 2)
- Aggregates sub-block `bc_contribution` CallerIfcCL outputs via fan-in, fires `backward_ctrl_out` every cycle (Phase 3)

## Rationale

The 3 remaining functions are too thin to justify a separate block:
- **ic_squash fan-out** is a 1-line broadcast per sub-block — no business logic.
- **Drain coordination** is a 2-field state machine (`state_ic_drain[tid]` + `drained[tid]`) — simpler to keep with the parent that owns the sub-block references.
- **Backward-bus aggregation** is a 3-input merge into a single `BackwardCtrlBus` payload — no cross-block coordination.

A separate IEWControl block would require:
- 7+ `CalleeIfcCL` inputs on IEWControl (one per sub-block for drain status)
- 6+ `CallerIfcCL` outputs from IEWControl (ic_drain broadcast)
- Pass-through wiring in IEWCL for every IEWControl↔sub-block signal
- Extra `//=` connections that add no value (IEWControl has no private state)

Merging into IEWCL eliminates this boilerplate. IEWCL already holds references to all sub-blocks; querying them directly (via CalleeIfcCL or field reads) is simpler than routing through an intermediary.

## Consequences

- **`IEWControl_Block_Spec.md` is STALE.** It describes a separate block that does not exist as a file. The spec's interface tables (§1.1–1.8) and behavioral sections (§3.1–§3.10) are still conceptually relevant but attribute interfaces to a non-existent block. A STALE banner pointing to this ADR + `IEW_Block_Spec.md` should be added. Full fold of still-relevant content (drain §3.4, backward bus §3.9) into `IEW_Block_Spec.md` is deferred to a separate spec-cleanup task.
- **`IEW_Block_Spec.md` needs expansion** (deferred) to absorb drain coordination (§3.4) and backward-bus aggregation (§3.9) from IEWControl spec.
- **Dead producers in FUPool/LSQ** (`ro_inst_executed`, `fu_or_lsq_done_idx`) are artifacts of the pre-merge spec — they fired into IEWControl's (now non-existent) consumers. ADR 0025/0028 already eliminated the consumers; the producers are removed in Phase 1 of the 2026-07-13 coverage plan.
- **`ic_retry`, `ic_sc_complete`, `ic_sc_fault`, `ic_sc_retry_ack`** are obsolete — never implemented in IEWCL, never needed (LSQ-owns-re-execution). The spec sections §1.4 (SC coordination), §3.5 (unified retry), §3.7 (strictly-ordered replay) are STALE.

## Considered Options

1. **Merge into IEWCL** (accepted) — 3 remaining functions are too thin for a separate block; eliminates pass-through wiring boilerplate.
2. **Keep IEWControl as separate block** (rejected) — would require 13+ pass-through wires in IEWCL for no functional benefit; IEWControl has no private state worth encapsulating.
3. **Merge into o3_control_cl.py** (rejected) — o3_control owns commit-side backward bus + rename fan-out; mixing IEW-internal control (ic_drain, ic_squash) with o3-wide control violates ADR 0007's control/datapath split boundary.

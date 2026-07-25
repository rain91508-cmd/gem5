# ADR 0004: BAC Backward Bus Merged into BackwardCtrlBus

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Supersedes the two-bus topology (BackwardCtrlBus + BACBackwardCtrlBus) at the top level. Adds `bc_bb_idx` field to `BackwardCtrlBus`.

## Context

`BackwardCtrlBus` carries Commit/ROB/Rename/IEW per-thread signals backward from Commit to Frontend/Rename/IEW. `BACBackwardCtrlBus` carries similar per-thread signals to BAC plus Decode BPU correction fields (`dec_bpu_*`). Most fields overlap semantically (commit_info, stalls_drain, bc_commit_bb_idx). Only `bc_bb_idx` (BAC's per-thread buffer index) is unique to `BACBackwardCtrlBus`.

FrontendCL originally had TWO external CalleeIfcCL inputs: `backward_ctrl` (BackwardCtrlBus) + `bac_backward_ctrl` (BACBackwardCtrlBus). O3ControlCL only generates `BackwardCtrlBus` — no separate BAC bus producer exists.

## Decision

**Merge BAC-specific fields into BackwardCtrlBus.** Add `bc_bb_idx: List[int]` (default 0) to `BackwardCtrlBus`. FrontendCL derives its internal `BACBackwardCtrlBus` from `BackwardCtrlBus` + Decode BPU correction (which is internal to Frontend, not external). Remove `bac_backward_ctrl` as an external input on FrontendCL.

O3ControlCL's `up_backward_bus` populates `bus.bc_bb_idx[tid] = 0` (default; BAC buffer index tracking not yet wired — placeholder for future). Single bus type flows from O3Control to Frontend/Rename/IEW.

## Rationale

- **Single bus type at top level**: one `BackwardCtrlBus` payload, three consumers (Rename, Frontend, IEW) extract what they need. Eliminates the second bus type's parallel pipeline.
- **BAC's `bc_bb_idx` is per-thread**: fits naturally as a `List[int]` field on `BackwardCtrlBus` alongside other per-thread indices (`bc_commit_bb_idx`, `bc_non_spec_seqnum`, etc.).
- **Decode BPU correction stays internal**: BPU correction is a Frontend-internal signal (Decode→BAC within Frontend). It does NOT need to flow through O3Control.
- **FrontendCL interface simplification**: drops `bac_backward_ctrl` external input — FrontendCL takes only one `backward_ctrl: CalleeIfcCL(BackwardCtrlBus)`.

## Consequences

- `BackwardCtrlBus` gains a new field `bc_bb_idx: List[int]` (length MaxThreads, default 0). The `to_dict()` / `from_dict()` methods are updated.
- `BACBackwardCtrlBus` is still used internally by FrontendCL (constructed from `BackwardCtrlBus` + Decode correction), but no longer appears at the O3CoreCL interface.
- O3ControlCL's `up_backward_bus` adds `bus.bc_bb_idx[tid] = 0` (or sourced from Commit when wired).
- FrontendCL's `bac_backward_ctrl` external CalleeIfcCL input is removed.

## Considered Options

1. **Merge into BackwardCtrlBus (add bc_bb_idx)** (accepted) — single bus type, simplifies top-level wiring, Frontend derives BAC bus internally.
2. **Keep two-bus topology, O3Control generates both** (rejected) — duplicates bus construction logic; O3Control would need a separate `bac_backward_ctrl_out` CallerIfcCL.
3. **Drop BACBackwardCtrlBus entirely, BAC reads from BackwardCtrlBus directly** (rejected) — BAC's `bc_bb_idx` field would still need to live somewhere; merging is cleaner than dropping.

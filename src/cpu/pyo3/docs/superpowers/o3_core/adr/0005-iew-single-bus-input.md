# ADR 0005: IEW Single backward_ctrl_in CalleeIfcCL Bus Input

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Aligns IEW's external interface with Frontend's single-bus pattern. Removes per-signal CalleeIfcCL inputs.

## Context

IEWCL exposes multiple per-signal CalleeIfcCL inputs that derive from the backward bus: `bc_iew_squash(tid, seqnum)`, `stalls_drain(tid)`, `scheduleNonSpec(seqnum)`. Each requires a separate CallerIfcCL output from O3ControlCL to drive it, plus `//=` wiring at O3CoreCL. The pattern is asymmetric with FrontendCL, which takes a single `backward_ctrl: CalleeIfcCL(BackwardCtrlBus)` input.

The merged `BackwardCtrlBus` already carries `bc_iew_squash[tid]`, `bc_non_spec_seqnum[tid]`, and `stalls_drain[tid]` — IEW's per-signal inputs are just decoding the bus.

## Decision

**Replace IEW's per-signal CalleeIfcCL inputs with a single `backward_ctrl_in: CalleeIfcCL(BackwardCtrlBus)`.** IEW internally decodes the bus and populates its existing `pending_ic_squash_seqnum[tid]` and `pending_stalls_drain[tid]` buffers — no behavioral change to internal @update_once/@update_ff blocks.

`scheduleNonSpec` is removed entirely (see ADR 0006 for the merged `nonSpecInstReady` port).

O3ControlCL adds a new `iew_backward_ctrl: CallerIfcCL(BackwardCtrlBus)` output, fired by `up_backward_bus` alongside `call_rename_bc` and `backward_ctrl_out`. O3CoreCL wires `s.control.iew_backward_ctrl //= s.iew.backward_ctrl_in`.

## Rationale

- **Symmetric with Frontend**: Frontend takes one `BackwardCtrlBus` input; IEW now matches.
- **Single source of truth**: bus is built once in O3Control.up_backward_bus, consumed by 3 CallerIfcCL outputs (Rename, Frontend, IEW). Each consumer extracts what it needs.
- **Eliminates per-signal boilerplate**: no more `iew_bc_squash` / `iew_stalls_drain` / `iew_scheduleNonSpec` CallerIfcCLs in O3Control.
- **Existing internal logic preserved**: IEW's `up_control` (ic_squash fan-out) and `up_commit_drain` / `up_broadcast_drain` (drain logic) read from the same `pending_*` buffers; only the buffer population source changes.

## Consequences

- IEW drops `bc_iew_squash`, `stalls_drain`, `scheduleNonSpec` CalleeIfcCL inputs.
- IEW adds `backward_ctrl_in: CalleeIfcCL(BackwardCtrlBus)` — internally decodes and populates `pending_ic_squash_seqnum[tid]` from `bus.bc_iew_squash[tid]` + `bus.bc_non_spec_seqnum[tid]`, and `pending_stalls_drain[tid]` from `bus.stalls_drain[tid]`.
- O3Control adds `iew_backward_ctrl: CallerIfcCL(BackwardCtrlBus)` output, fired in `up_backward_bus` with rdy guard.
- O3Control drops `iew_bc_squash` / `iew_stalls_drain` / `iew_scheduleNonSpec` CallerIfcCL outputs (never existed in current code — were planned but never added).

## Considered Options

1. **Single backward_ctrl_in bus input** (accepted) — symmetric with Frontend, single source of truth, eliminates boilerplate.
2. **Keep per-signal CalleeIfcCL inputs, O3Control adds per-signal CallerIfcCL outputs** (rejected) — duplicates bus decoding at O3Control level; adds 3+ ports and `//=` wires.
3. **Keep per-signal CalleeIfcCL inputs, O3CoreCL adds @update_once to decode bus** (rejected) — puts fan-out logic at top level; mixes orchestration with decoding.

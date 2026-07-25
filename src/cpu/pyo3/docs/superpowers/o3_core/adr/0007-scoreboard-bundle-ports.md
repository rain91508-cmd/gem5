# ADR 0007: Scoreboard Bundle Ports Alongside Per-Slot Ports

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Adds bundle-level CalleeIfcCL ports to ScoreboardCL. Per-slot ports remain for backwards compat.

## Context

ScoreboardCL exposes per-slot CalleeIfcCL ports:
- `unsetReg_<i>_<d>` (i ∈ [0, MaxRenameWidth), d ∈ [0, MaxDestRegs))
- `setReg_<w>_<d>` (w ∈ [0, WritebackWidth), d ∈ [0, MaxDestRegs))
- `setRegSquash_<s>_<d>` (s ∈ [0, SquashWidth), d ∈ [0, MaxDestRegs))
- `getReg_<i>_<s>` (i ∈ [0, MaxRenameWidth), s ∈ [0, MaxSrcRegs))

Created via `setattr` in loops. No bundle-level interface.

RenameCL sends bundles: `s.sb_set = CallerIfcCL()` (Type=RenameScoreboardSetReq), called via `s.sb_set(sb_set_req)`. WriteBackCL sends single PhysRegId: `s.sb_setReg = CallerIfcCL()`. These bundle/single CallerIfcCLs do not match Scoreboard's per-slot CalleeIfcCL pattern — direct `//=` is impossible.

The original `o3_core_cl.py` had broken `s.rename.sb_req //= s.scoreboard.unset_req` and `s.iew.wb_sb_req //= s.scoreboard.set_req` (neither side had matching port names).

## Decision

**Add bundle-level CalleeIfcCL ports to ScoreboardCL that internally dispatch to the per-slot pending_unset/pending_wb_set arrays.** Keep per-slot ports for backwards compat (existing tests use them).

New ports:
- `s.unset_req = CalleeIfcCL(RenameScoreboardUnsetReq)` — accepts the rename bundle, internally iterates valid entries and populates `pending_unset[i][d]`.
- `s.set_req = CalleeIfcCL(PhysRegId)` — accepts a single PhysRegId (from WriteBack), internally routes to the right `pending_wb_set[w][d]` based on physical reg flat index and class.

At O3CoreCL:
- `s.rename.sb_set //= s.scoreboard.set_req` (rename bundle → scoreboard bundle port)
- `s.rename.sb_unset //= s.scoreboard.unset_req` (rename bundle → scoreboard bundle port)
- `s.iew.wb_sb_setReg //= s.scoreboard.set_req` (WriteBack single reg → scoreboard bundle port; same port, since WriteBack also sends PhysRegId)

Wait — Rename sends `sb_set` (RenameScoreboardSetReq bundle) and WriteBack sends `sb_setReg` (single PhysRegId). These are different types. Need TWO bundle ports:
- `s.set_req = CalleeIfcCL(RenameScoreboardSetReq)` — for Rename's bundle
- `s.setReg = CalleeIfcCL(PhysRegId)` — for WriteBack's single reg (already exists as per-slot, add bundle version that routes to per-slot)

Actually, WriteBack's `sb_setReg` already exists as a single CalleeIfcCL taking PhysRegId — this can be aliased directly to a single-reg CalleeIfcCL on Scoreboard. Only Rename's bundle needs a new port.

## Rationale

- **Eliminates per-slot wiring explosion**: MaxRenameWidth × MaxDestRegs ports is 8 × 4 = 32 unset ports, 8 × 4 = 32 getReg ports, etc. Bundle ports collapse to 1 each.
- **Backwards compat**: per-slot ports remain — existing tests (e.g., `test_scoreboard_cl.py`) that call `unsetReg_0_0(phys_reg)` still work.
- **Type safety**: bundle port carries a typed dataclass (`RenameScoreboardUnsetReq`), not `Type=None` stubs.

## Consequences

- ScoreboardCL adds 1 new bundle port: `unset_req: CalleeIfcCL(RenameScoreboardUnsetReq)`. The existing per-slot `setReg_<w>_<d>` ports remain for WriteBack; alternatively, also add `set_req: CalleeIfcCL(PhysRegId)` if a bundle interface is wanted for symmetry (not strictly needed — WriteBack could keep using per-slot or the existing single `setReg` if it exists).
- Rename's `s.sb_set` / `s.sb_unset` CallerIfcCLs are wired `//= s.scoreboard.set_req` / `//= s.scoreboard.unset_req` at O3CoreCL.
- WriteBack's `s.sb_setReg` CallerIfcCL is wired `//= s.scoreboard.setReg` (existing port, no Scoreboard change).
- Per-slot ports remain declared for backwards compat — existing tests pass.

## Considered Options

1. **Add bundle ports alongside per-slot** (accepted) — minimal Scoreboard change, backwards compat preserved.
2. **Replace per-slot with bundle only** (rejected) — breaks existing tests; large refactor for marginal cleanup.
3. **Adapter component** (rejected) — extra component at O3CoreCL to dispatch bundle to per-slot; more boilerplate than adding ports to Scoreboard directly.

# ADR 0010: Move ScoreboardCL inside IEWCL

> **Status:** Accepted
> **Date:** 2026-07-15
> **Relationship:** Supersedes the "Scoreboard as top-level shared resource" portion of [ADR 0001](0001-o3-core-composition.md). Refines [ADR 0007](0007-scoreboard-bundle-ports.md) by relocating 3 of 4 bundle ports to IEW's boundary.

## Context

ADR 0001 placed `ScoreboardCL` at O3CoreCL level as a peer of FrontendCL / O3ControlCL / IEWCL, treating it as a "shared resource" written by Rename (unset/set/query) and WriteBack (set via `wb_set_req`). The O3CoreCL composition was 4 sub-components, with 4 `//=` wirings at the top level:

```python
s.control.rename.sb_unset //= s.scoreboard.unset_req
s.control.rename.sb_set   //= s.scoreboard.set_req
s.control.rename.sb_query //= s.scoreboard.query_req
s.iew.wb_sb_setReg       //= s.scoreboard.wb_set_req
```

Although the wiring works, the "shared resource" framing obscures the real ownership: Scoreboard's only writer is WriteBack (inside IEW), and its busy-bit state is conceptually paired with PhysRegFile's register-value state (both written together by WriteBack, both tracking per-phys-reg metadata). Rename is the only reader outside IEW. The asymmetry — one internal writer, one external reader — makes IEW the natural owner, not O3Core.

## Decision

**Move `ScoreboardCL` inside `IEWCL` as a peer of `PhysRegFileCL`.** Three CalleeIfcCL bundle ports are aliased to IEW's boundary to serve Rename: `sb_unset`, `sb_set`, `sb_query`. The fourth bundle port (`wb_set_req`) becomes internal IEW wiring (`s.write_back.sb_setReg //= s.scoreboard.wb_set_req`), and the `iew.wb_sb_setReg` external CallerIfcCL is dropped.

After the move:

```python
# Inside IEWCL.construct():
s.scoreboard = ScoreboardCL()  # peer of s.phys_reg_file
s.write_back.sb_setReg //= s.scoreboard.wb_set_req   # internal IEW wiring
# IEW boundary aliases (CalleeIfcCL — Rename calls these):
s.sb_unset = s.scoreboard.unset_req
s.sb_set   = s.scoreboard.set_req
s.sb_query = s.scoreboard.query_req
```

```python
# At O3CoreCL (3 wirings, down from 4):
s.control.rename.sb_unset //= s.iew.sb_unset
s.control.rename.sb_set   //= s.iew.sb_set
s.control.rename.sb_query //= s.iew.sb_query
# (No wb_setReg wiring — now internal to IEW)
```

### Port migration table

| Old location | Old name | New location | New name | Notes |
|---|---|---|---|---|
| `O3CoreCL.scoreboard` | (sub-component) | `IEWCL.scoreboard` | (sub-component) | Peer of `phys_reg_file` |
| `IEWCL.wb_sb_setReg` | CallerIfcCL | (dropped) | — | Internal IEW `//=` wiring |
| `O3CoreCL.scoreboard.unset_req` | CalleeIfcCL | `IEWCL.sb_unset` | CalleeIfcCL (alias) | Rename caller |
| `O3CoreCL.scoreboard.set_req` | CalleeIfcCL | `IEWCL.sb_set` | CalleeIfcCL (alias) | Rename caller |
| `O3CoreCL.scoreboard.query_req` | CalleeIfcCL | `IEWCL.sb_query` | CalleeIfcCL (alias) | Rename caller (returns `RenameScoreboardQueryResp`) |
| `O3CoreCL.scoreboard.wb_set_req` | CalleeIfcCL | `IEWCL.scoreboard.wb_set_req` | (internal) | Wired by `s.write_back.sb_setReg //= ...` |

## Rationale

- **Encapsulation**: Scoreboard is conceptually IEW's outward-facing "register-busy state" service. IEW maintains the busy bits via WriteBack; Rename queries IEW (not a "shared Scoreboard"). The 4-component O3Core composition collapses to 3, with Scoreboard's existence visible only at the IEW level where it logically belongs.
- **Coupling to PhysRegFile**: Scoreboard and PhysRegFile form a natural "register state pair" — PhysRegFile holds values, Scoreboard holds busy bits, both written by WriteBack. Placing them as siblings inside IEW makes this pairing explicit in the composition.
- **Marginal O3Core simplification**: Drops 1 //= wiring (the `wb_sb_setReg` path). The 3 remaining wirings redirect from `scoreboard.*_req` to `iew.sb_*` — symmetric `s.control.rename.sb_X //= s.iew.sb_X` form.
- **No latency cost**: Alias pattern (`s.sb_unset = s.scoreboard.unset_req`) propagates Type and shares the same method/rdy — zero extra cycles vs. direct wiring.
- **Test impact is contained**: Only IEW tests need updating (conftest mock for `wb_sb_setReg` is removed; spy in `test_iew_cl.py` is retargeted from `dut.wb_sb_setReg.method` to `dut.scoreboard.wb_set_req.method`). Scoreboard standalone tests (33) are unaffected — `ScoreboardCL` remains a standalone component. Rename, O3Control, and Frontend tests are unaffected.

## Consequences

- O3CoreCL no longer names Scoreboard as a sub-component. ADR 0001's "4 sub-components" framing is revised to 3.
- IEW's external CalleeIfcCL surface grows by 3 ports (`sb_unset`, `sb_set`, `sb_query`) and shrinks by 1 CallerIfcCL (`wb_sb_setReg`). Net +2 ports on IEW, but O3Core's wiring surface shrinks by 1 //= line.
- Rename's CallerIfcCLs (`sb_unset`, `sb_set`, `sb_query`) are now wired to IEW rather than to Scoreboard directly. The `//=` is symmetric so there is no topological ordering concern at the CL level — `@update_once` / `@update_ff` scheduling semantics are unchanged.
- `IEWCL.line_trace()` should include a `SB:` segment (replacing the previous `SB:` segment that was at O3CoreCL level via `s.scoreboard.line_trace()`).
- Future ADRs describing Scoreboard's interface (e.g., a hypothetical "absorb Scoreboard into WriteBack" change) would now reference IEW rather than O3Core.

## Considered Options

1. **Move Scoreboard inside IEW as peer of PhysRegFile** (accepted) — encapsulation + coupling-to-PhysRegFile benefits; minor test updates; ADR 0001 revised.
2. **Keep Scoreboard at O3CoreCL as a shared resource** (rejected) — preserves the original "shared" framing but obscures IEW's ownership of register-busy state. Forces O3Core to know about an IEW-internal concern.
3. **Move Scoreboard inside WriteBackCL** (rejected) — over-couples to WriteBack; WriteBack's siblings (IQ, ReadOperand, LSQ) don't share dataflow with Scoreboard. Would also require WriteBack to expose 3 CalleeIfcCLs for Rename, blurring WriteBack's role as a writer-only.
4. **Place Scoreboard as last IEW sub-component without semantic grouping** (rejected) — purely positional, loses the conceptual pairing with PhysRegFile.

# ADR 0009: Drop trace_request and Top-level PC/arch_reg State from O3CoreCL

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Removes dead stubs and duplicated state from the original `o3_core_cl.py`.

## Context

The original `o3_core_cl.py` had:
- Line 113: `s.trace_request = CallerIfcCL(Type=None)` — declared at top level
- Line 142: `s.commit.trace_request //= s.trace_request` — **broken**: CommitCL has no `trace_request` attribute (grep confirms only 2 hits, both in o3_core_cl.py itself).
- Line 115: `s.pc = 0` — single PC; but [commit_cl.py:174](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/commit_cl.py#L174) has per-thread `_state_pc = [0] * s._cfg_max_threads` and exposes `get_pc(tid)`.
- Line 116: `s.reg_arch = [0] * 32` — only 32 entries, single-threaded; Commit has no arch reg state; PhysRegFile (inside IEW) holds physical regs, not arch regs.
- O3ControlCL had `s.cpu_trap = CallerIfcCL()` (Type=None, never wired to `s.commit.cpu_trap`) and `s.rename_to_iew = CallerIfcCL(Type=None)` (never wired to `s.rename.rename_to_iew`) — both dead stubs.

## Decision

**Drop trace_request entirely from O3CoreCL.** No trace_request port at top level. The gem5 checker hook will be added later in `pyo3_cpu_cl.py` when integration resumes — it can wrap O3CoreCL with a separate trace adapter component.

**Drop `s.pc` and `s.reg_arch` from O3CoreCL.** O3CoreCL is stateless beyond what sub-components own. PC is exposed via `Commit.get_pc(tid)` method (already exists at commit_cl.py:1318), aliased through O3ControlCL (`s.get_pc = s.commit.get_pc` — method alias, not a port). Per-thread architectural register file state is deferred — no arch reg queries on O3CoreCL for now.

**Alias O3Control's `cpu_trap` and `rename_to_iew` directly from sub-components:**
- `s.cpu_trap = s.commit.cpu_trap` (replaces Type=None stub)
- `s.rename_to_iew = s.rename.rename_to_iew` (replaces Type=None stub; real Type=RenameToIEWReq propagates)

## Rationale

- **Dead code removal**: trace_request was wired to a non-existent attribute — broken. The alias approach for cpu_trap/rename_to_iew was already used elsewhere in the codebase (IEW's `s.wb_rf_write = s.write_back.rf_write`, etc.).
- **Stateless O3CoreCL**: matches ADR 0001's "stateless beyond sub-components" principle. Removing duplicated top-level state eliminates the per-thread vs single-thread mismatch (the old `s.pc = 0` and `s.reg_arch = [0] * 32` were single-threaded, but the actual model is per-thread).
- **Future trace support**: pyo3_cpu_cl.py can add a trace adapter as a sibling component wrapping O3CoreCL — no need to bake the trace_request stub into O3CoreCL now.
- **Type preservation**: aliasing `rename_to_iew` from RenameCL propagates `Type=RenameToIEWReq` instead of the misleading `Type=None` stub. Same for `cpu_trap`.

## Consequences

- O3CoreCL no longer has `s.trace_request`, `s.pc`, `s.reg_arch` attributes.
- O3CoreCL exposes `get_pc(tid)` method (aliased from O3Control → Commit).
- No arch reg getter/setter at top level (deferred to future work).
- O3ControlCL's `cpu_trap` and `rename_to_iew` aliases replace the Type=None stubs.
- pyo3_cpu_cl.py integration (future work) will add trace adapter separately.

## Considered Options

1. **Drop trace + drop state + alias** (accepted) — clean stateless top level; future work handles trace.
2. **Keep trace_request stub** (rejected) — preserves a broken wire; no consumer exists.
3. **Push trace_request + arch reg state into Commit** (rejected) — overloads Commit with concerns outside its scope.

# ADR 0001: O3CoreCL Composition (Frontend + O3Control + IEW + Scoreboard)

> **Status:** Accepted
> **Date:** 2026-07-14
> **Relationship:** Replaces the flat 12-component composition in the original `o3_core_cl.py`. Aligns with `pyo3_cpu_cl.py` wrapper that integrates O3CoreCL with PyO3MMUCL and PyO3PL2CacheCL.

## Context

The original `o3_core_cl.py` instantiated 12 flat sub-components (BAC, FTQ, Fetch, Decode, Rename, IEW, Commit, ROB, PhysRegFile, FreeList, RenameMap, Scoreboard) and tried to wire them directly. This produced multiple broken `//=` connections (`s.rename.sb_req //= s.scoreboard.unset_req` — neither port exists; `s.iew.wb_sb_req //= s.scoreboard.set_req` — neither port exists; `s.commit.trace_request //= s.trace_request` — Commit has no trace_request; `s.iew.lsq.lsq_dtlb_req` — `s.iew.lsq` is internal not exposed at this level). The 3 sub-parent components (FrontendCL, O3ControlCL, IEWCL) already exist and compose their internal sub-blocks; only the top-level orchestration was missing.

## Decision

**Compose O3CoreCL from 4 sub-components: FrontendCL, O3ControlCL, IEWCL, ScoreboardCL.** Each sub-component owns its internal hierarchy and exposes a small set of CallerIfcCL outputs (aliased) and CalleeIfcCL inputs (aliased). O3CoreCL wires them together at the top level. PhysRegFile lives inside IEW (consumed by ReadOperand/WriteBack). FreeList and RenameMap live inside RenameCL. ROB lives inside O3ControlCL. Scoreboard is a top-level shared resource between Rename (unset) and WriteBack (set). Stateless beyond sub-components.

## Rationale

- **Single source of truth for each block's internals**: FrontendCL already composes BAC+Fetch+Decode and exposes aliased outputs. O3ControlCL already composes Rename+Commit+ROB and wires them per spec §3. IEWCL already composes Dispatch+IQ+FUPool+LSQ+WriteBack+PhysRegFile per ADR 0007 (IEW control/datapath split). Promoting these existing compositions to top-level children eliminates the duplication.
- **Scoreboard as top-level shared resource**: Both Rename (unsetReg) and WriteBack (setReg) write to Scoreboard. Placing Scoreboard at O3CoreCL level avoids nesting it inside either O3ControlCL or IEWCL (which would create a parent→child cross-hierarchy dependency).
- **Stateless O3CoreCL**: All CPU state lives inside sub-components (PC in Commit, phys regs in PhysRegFile inside IEW, scoreboard bits in Scoreboard, etc.). O3CoreCL itself owns no state — it's pure wiring + aliases. This makes the top-level trivial to reason about.

## Consequences

- The original 12 flat sub-components become nested inside the 3 main sub-parents.
- O3CoreCL exposes ~16 external CallerIfcCL/CalleeIfcCL ports (cache, TLB/MMU, invalidation, interrupt/trap/fault). See CONTEXT.md "External Interfaces".
- `get_pc(tid)` is exposed as a method (not a port) — aliased from Commit via O3Control. No arch reg queries for now (deferred per ADR 0009).
- pyo3_cpu_cl.py integration (wrapping with PyO3MMUCL and PyO3PL2CacheCL) is left for future work.

## Considered Options

1. **Compose from 3 main sub-parents + Scoreboard** (accepted) — matches existing decomposition; minimal new wiring at top level; stateless.
2. **Keep flat 12-component composition** (rejected) — would require re-implementing Frontend/O3Control/IEW internal wiring; duplicates existing logic; proven broken in the original file.
3. **Compose from FrontendCL + O3ControlCL + IEWCL + PhysRegFile + Scoreboard (PhysRegFile at top level)** (rejected) — PhysRegFile is only consumed by ReadOperand/WriteBack (both inside IEW); promoting it adds pass-through aliases without benefit.

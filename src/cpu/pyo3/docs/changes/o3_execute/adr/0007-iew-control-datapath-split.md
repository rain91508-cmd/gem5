# ADR 0007: IEW Control/Datapath Split

## Status: Accepted

## Context

In gem5 C++, IEW (`iew.hh`) is a monolithic block that owns IQ, FUPool, LSQ as members and handles dispatch, issue orchestration, execute, writeback, squash, drain, retry, store-conditional flow, and backward control bus. The CL spec (round 1) followed this structure: IEW was a single 875-line leaf block spec.

This monolithic structure has several problems:
1. IEW mixes control logic (squash, drain, retry) with datapath (operand read, compute, writeback).
2. The spec is large and hard to verify — 23 issues found in round-2 review.
3. It doesn't match HW reality where a pipeline controller is separate from the datapath.
4. It makes FUPool a pure timing block (no compute), which is a C++ artifact (see ADR 0006).

## Decision

**Split IEW into control plane + datapath siblings.** IEW becomes the control plane (instruction lifecycle + pipeline control). Datapath blocks are siblings, not children.

### New hierarchy (all inside O3 Execution block)

```
O3 Execution Block (parent)
├── IEW (control plane)
│   ├── Dispatch (new) — rename→IQ routing, skid buffer, dispatch FSM
│   ├── IQ (existing, restructured) — issue scheduling, dependency graph
│   │   └── MemDepUnit (existing, unchanged) — memory dependence prediction
│   └── IEW Control (new) — squash, drain, retry, SC control, backward bus
├── ReadOperand (new, datapath) — Phase A operand read, bypass, hand-off
├── FUPool (existing, major update, datapath) — Phase B compute (ADR 0006)
├── LSQ (existing, relocated, datapath) — Phase B2 memory access
├── WriteBack (new, datapath) — Phase C writeback, in-flight tracking
├── Scoreboard (existing, shared) — register readiness
└── PhysRegFile (existing, shared) — register storage
```

### Leftover functionality placement

| Function | Placed in | Rationale |
|----------|-----------|-----------|
| (7) Memory replay/retry (ADR 0004) | IEW Control | Pure control signal routing (LSQ↔IQ↔FUPool); no datapath |
| (8) Store conditional flow | Split: WriteBack (datapath) + IEW Control (control) | WriteBack routes SC result data; IEW Control handles completion/fault coordination |
| (11) In-flight instruction tracking | WriteBack | Sink/completion point; producers (ReadOperand, FUPool, LSQ) signal issued/executed; IEW Control queries for drain/squash |

### Block relocation (D7)

IQ, FUPool, LSQ are **siblings** of IEW (not children). This matches user direction: datapath out of IEW, LSQ out of IEW. In gem5 C++, IEW owns these as members, but for CL modeling, the control/datapath separation is cleaner than the C++ ownership model.

Scoreboard and PhysRegFile remain top-level shared siblings (used by Rename outside IEW).

## Considered Options

- **Control plane + datapath siblings (adopted)** — Clean separation of concerns. IEW = control plane (instruction lifecycle + pipeline control). Datapath blocks = data plane (independent data movers). Matches user direction. 4 new specs + 3 updated specs + 1 rewritten spec.
- **Keep IEW as wrapper with internal sub-modules** — Less disruptive to spec structure. Matches gem5 C++ (IEW is one class). But doesn't achieve the goal of breaking IEW's monolithic structure.
- **4 blocks: 3 datapath + IEW Control (IQ/FUPool/LSQ as IEW children)** — Keeps gem5 C++ ownership. But mixes control+datapath in IEW hierarchy; contradicts user direction to move datapath out.
- **5 blocks: elevate FUPool + IEW Control** — Most granular. But FUPool is already a sibling (has its own spec); no need to "elevate" it.

## Consequences

- 4 new specs: Dispatch, ReadOperand, WriteBack, IEW Control.
- IEW spec rewritten as parent overview (overall data flow + control overview, no longer a leaf block).
- IQ, FUPool, LSQ specs updated (relocated as siblings + interface changes).
- O3_Execution_Spec updated (new hierarchy diagram + cross-block interfaces).
- Scoreboard, PhysRegFile, MemDepUnit specs largely unchanged (MemDepUnit stays as IQ child).
- IEW round-2 review issues (C1-C8, V1-V5, N1-N4, H1-H2, X1-X4) are distributed across the new sub-block specs:
  - C1 (multi-dest rf_write) → resolved by ADR 0006 (arrayed result interface)
  - C2 (atomics not setExecuted) → resolved by moving execution to FUPool (atomics route via async LSQ writeback)
  - C3 (setExecuted missing) → resolved by FUPool owning Phase B (FUPool signals completion, not IEW)
  - C5 (pre-exec fault) → ReadOperand or IEW Control (pre-exec fault check before routing to FUPool)
  - C6 (forwardOldRegs) → ReadOperand or FUPool (predicate-false handling in datapath)
  - C8 (replayMemInst label) → IEW Control (retry coordination)
  - V1-V5, N1-N4, H1-H2, X1-X4 → distributed to appropriate sub-blocks

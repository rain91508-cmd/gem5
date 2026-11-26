# ADR 0010: Per-Class WritePorts for PhysRegFile

> **Status:** Accepted
> **Date:** 2026-06-26
> **Round:** 3
> **Supersedes:** Round-2 uniform `WritePorts[*] = WritebackWidth` (in PhysRegFile §7)

**Supersession note (2026-11-26):** ADR-0057 §1 supersedes this ADR's
global-cap premise. The global `WritebackWidth` is deleted as a processing
cap; the per-class write-port *mapping* below survives, restated as the
producer-bound assertion `WritePorts[class] := WritebackWidth_<class>`,
with each class width a formula over existing parameters (WriteBack
spec §1.5/§3.2 and PhysRegFile §1/§7 carry the amended form). The
`min(WritebackWidth, ...)` derivation below stands as the historical
record of the round-3 decision.

## Context

The PhysRegFile provides write ports for the Writeback stage to commit results. Round 2 set all classes to `WritePorts[class] = WritebackWidth` (uniform). With ADR 0008's separated IQ + FU clusters, each cluster has its own `IssueWidth_c` and writes to specific register classes. A uniform port count over-provisions classes written by few clusters (wasting SRAM ports) and under-provisions classes written by many clusters (bottlenecking writeback throughput).

gem5's C++ PhysRegFile uses a uniform `numPhysRegs`-indexed array with no explicit port limit — writes are functionally instantaneous in C++. The CL/HW model must explicitly provision SRAM write ports, making the port count a real hardware cost.

## Decision

Derive `WritePorts` per-class from the cluster→class mapping:

```
WritePorts[class] = min(WritebackWidth, Σ IssueWidth_c for clusters writing to class)
```

**Cluster → class mapping:**

| Class | Writing Clusters | WritePorts |
|-------|-----------------|------------|
| IntReg | Int, Branch, Mem | min(WBWidth, IssueWidth_Int + IssueWidth_Branch + IssueWidth_Mem) |
| FloatReg | Float, Mem | min(WBWidth, IssueWidth_Float + IssueWidth_Mem) |
| VecReg | Vector, Mem | min(WBWidth, IssueWidth_Vector + IssueWidth_Mem) |
| CCReg | Int, Float | min(WBWidth, IssueWidth_Int + IssueWidth_Float) (0 for RISC-V) |
| VecElem | Vector | min(WBWidth, IssueWidth_Vector) |
| VecPred | Vector | min(WBWidth, IssueWidth_Vector) |
| Mat | Vector | min(WBWidth, IssueWidth_Vector) |

The WriteBack → PhysRegFile interface becomes per-class: each class has its own set of `writeReg_<w>` methods (w = 0 .. WritePorts[class]-1). WriteBack includes a crossbar router that maps completing instructions' destination register classes to the appropriate per-class write ports.

The `min(WritebackWidth, ...)` cap ensures no class exceeds the overall writeback bandwidth — the Writeback stage processes at most `WritebackWidth` completions per cycle, so no class can receive more than that regardless of cluster issue bandwidth.

## Alternatives Considered

1. **Uniform `WritePorts[*] = WritebackWidth`** (round-2 approach): Simple, but wastes ports on single-cluster classes (VecElem, VecPred, Mat) and may under-provision multi-cluster classes (IntReg with 3 clusters). Rejected for HW cost.

2. **Uniform `WritePorts[*] = Σ IssueWidth_c`** (total issue bandwidth): Over-provisions all classes to the maximum possible. Wastes ports on classes with few writers. Rejected.

3. **Per-class without `min` cap**: Could exceed `WritebackWidth` for IntReg (3 clusters). WriteBack can't process more than `WritebackWidth` completions/cycle, so extra ports would be unused. The `min` cap avoids this.

## Consequences

- **PhysRegFile §7** must replace the uniform derivation with the per-class table.
- **PhysRegFile §2.2** per-port `writeReg_<w>` methods are already per-class; only the count changes.
- **WriteBack §1.6** (PhysRegFile write interface) must be updated to per-class ports with crossbar router.
- **FUPool** cluster→class mapping table (§6) must be cross-referenced.
- Classes with `NumPhysRegs = 0` (e.g., CCReg for RISC-V) still get `WritePorts = 0` — no ports instantiated.

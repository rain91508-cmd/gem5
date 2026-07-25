# ADR 0008: Separated IQ + FU Clusters Per Type

## Status: Accepted

## Context

In gem5 C++, the IQ is a single unified structure (`InstructionQueue` class) that holds all instruction types. It has per-op-class ready sub-queues (`readyInsts[Num_OpClasses]`) for efficient scheduling, but the main IQ is unified with a global age-ordered list (`listOrder`) for fairness. The FUPool is similarly unified — a single pool of heterogeneous FUs with a capability matrix (`capabilityMatrix[NumFUs][Num_OpClasses]`), where each FU can support multiple op classes.

The unified model has HW implications:
1. The IQ's wakeDependents CAM is full-IQ-size (64-128 entries) — large and slow.
2. The FUPool's capability matrix is `NumFUs × Num_OpClasses` (~80 op classes) — large ROM.
3. Multi-issue requires the `claimed[]` combinational mask to ensure same-cycle same-op-class allocations get distinct FUs.

## Decision

**Separated IQ + FU clusters per instruction type.** 5 clusters, each with its own IQ + dedicated FUs.

### Cluster grouping

| Cluster | OpClasses | IQ | FUs |
|---------|-----------|----|----|
| Int | IntAlu, IntMult, IntDiv, IprAccess, system | IntIQ | IntALU, IntMult, IntDiv |
| Float | FloatAdd, FloatCmp, FloatMult, FloatDiv, FloatSqrt, FloatCvt | FloatIQ | FPMult, FPAdd, FPDiv |
| Branch | branch, jump, return, call, trap | BranchIQ | BranchFU |
| Vector | VecALU, VecMult, etc. | VectorIQ | VecALU, VecMult |
| Mem | MemRead, MemWrite (address calc only; access via LSQ) | MemIQ | AddressCalcFU |

### Multi-issue

A **cross-queue age arbiter** selects globally-oldest across all 5 cluster IQs up to `IssueWidth` per cycle. Each cluster independently allocates its own FUs — the `claimed[]` mask is no longer needed (clusters are independent, no same-cycle same-op-class contention across clusters).

The cross-queue arbiter is a 5-way age compare (manageable depth). Each cluster's IQ has its own age-ordered ready queue; the arbiter peeks each cluster's oldest and selects the globally-oldest, repeating up to IssueWidth.

### Memory address calculation

Memory ops (MemRead, MemWrite) go to the MemIQ cluster. The AddressCalcFU computes the effective address. The actual memory access goes to LSQ (Phase B2). The MemIQ does not contain memory access FUs — only address computation.

## Considered Options

- **5 clusters: Int, Float, Branch, Vector, Mem (adopted)** — Balanced granularity. Each cluster has enough entries to be useful. 5-way age arbiter is manageable. Memory address calc uses dedicated AddressCalcFU (avoids contention with IntIQ).
- **Unified IQ + unified FUPool (gem5 model)** — Matches gem5 C++. Flexible FU sharing. Age-fair across types. Larger CAM (full IQ size). Multi-issue via `claimed[]` mask.
- **3 clusters: Int(+branch+mem), Float, Vector** — Fewer clusters, simpler arbiter. But branch and int compete for IntFUs (may bottleneck on branch-heavy code).
- **7 clusters: fine-grained per OpClass category** — Most granular but many clusters are sparse (atomic, system are rare). 7-way age compare is complex. Wastes area on dedicated FUs for rare op types.

### Trade-offs

| Aspect | Unified (gem5) | Separated (5 clusters) |
|--------|---------------|----------------------|
| wakeDependents CAM | Full IQ size (64-128) | Per-cluster (smaller, ~16-32 each) |
| FU sharing | Flexible (any FU → any op class) | No sharing (dedicated per type) |
| Multi-issue | `claimed[]` mask (serial slots) | Independent clusters (parallel alloc) |
| Age fairness | Global `listOrder` (natural) | Cross-queue arbiter (5-way compare) |
| Area | Shared FUs (efficient) | Dedicated FUs per type (may idle) |
| Spec complexity | Single IQ + single FUPool | 5 IQs + 5 FU clusters |

## Consequences

- IQ spec requires major restructure: 5 cluster IQs, cross-queue age arbiter, remove `claimed[]` mask.
- FUPool spec requires major restructure: 5 cluster FUPools, each with dedicated FUs + pyisa dispatch table (ADR 0006).
- The cross-queue age arbiter is a new sub-block (could be part of IEW Control or a standalone arbiter).
- Multi-issue no longer needs `claimed[]` mask — clusters are independent.
- FU sharing across types is lost — a quiet period for IntALU cannot use idle FPMult. This is an area cost for simpler arbitration.
- gem5 C++ deviation: this is a major departure from gem5's unified model. The CL model will have different scheduling behavior (separated queues may have different fairness characteristics).

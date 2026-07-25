# ADR 0009: FUPool Completion Routing via WriteBack

## Status: Accepted

## Context

When an FU completes an instruction (at N+opLatency per ADR 0002), it must signal completion to two consumers:
1. **IQ** — to wake dependents via the dependency graph (`wakeDependents` at `inst_queue.cc:1168`).
2. **WriteBack** — to write the result to PhysRegFile and update in-flight tracking (item 11, placed in WriteBack per ADR 0007).

In gem5 C++, the `FUCompletion` event (`inst_queue.hh:185-213`) fires directly into the IQ — the IQ processes completion, wakes dependents, and the IEW writeback stage picks up the result from `inst.result` (which was computed at execute time by `inst->execute()`). There is no separate "result routing" because the result is already stored in the DynInst object.

With FUPool now owning Phase B compute (ADR 0006), the result data is produced by the FUPool at completion time. The result must be routed to WriteBack (for PhysRegFile write) and the completion must be signaled to IQ (for wakeDependents). The question is the routing topology and the identifier used.

## Decision

**FUPool→WriteBack (seqnum + result_data), WriteBack→IQ (seqnum for wakeDependents).**

### Topology

```
FUPool ──(fu_complete_valid + seqnum + result_data[MaxDestRegs])──→ WriteBack
                                                                      │
                                                                      ├── CAM in-flight table for seqnum
                                                                      ├── Write result to PhysRegFile
                                                                      ├── Update Scoreboard (setReg)
                                                                      ├── Update ROB (set_completed)
                                                                      └── Signal IQ ──(wb_wake_seqnum)──→ IQ
                                                                                                          │
                                                                                                          └── wakeDependents(seqnum)
```

### Identifier: seqnum (not iq_idx)

FUPool stores only `seqnum` (already needed for squash matching). No `iq_idx` stored in FUPool — keeps FUPool decoupled from IQ's internal indexing scheme.

WriteBack CAMs its in-flight table for the matching seqnum. The in-flight table is small (only in-flight instructions, typically ≤ `IssueWidth × maxLatency` entries, e.g., 4×20 = 80 entries for a 4-issue machine with 20-cycle max latency).

IQ receives `wb_wake_seqnum` from WriteBack and CAMs its dependency graph for the matching seqnum. This CAM already exists in gem5's `wakeDependents` (`inst_queue.cc:1168`) — the dependency graph is indexed by physical register flat index, and the seqnum identifies which producer completed.

## Considered Options

- **FUPool→WriteBack→IQ (adopted)** — Single output port from FUPool. WriteBack does the seqnum CAM (on its small in-flight table). IQ reuses existing dependency-graph CAM. Minimizes FUPool output ports; reuses existing IQ CAM.
- **FUPool→IQ→WriteBack** — IQ uses `iq_idx` (no CAM) but FUPool stores extra state. WriteBack receives from IQ (serial path, adds latency). Couples FUPool to IQ indexing.
- **FUPool→IQ + WriteBack (parallel)** — Two CAMs on seqnum (IQ + WriteBack). Both CAMs are needed anyway (IQ for wakeDependents, WriteBack for in-flight). No extra FUPool state. Two output ports from FUPool.
- **FUPool stores both (dual output)** — FUPool stores both `iq_idx` (for IQ direct index) and `seqnum` (for WriteBack). No CAM in IQ, CAM in WriteBack. Two output ports. Extra FUPool state (`iq_idx` per FU).

### Trade-offs

| Aspect | FUPool→WriteBack→IQ | Parallel (FUPool→both) |
|--------|---------------------|----------------------|
| FUPool output ports | 1 | 2 |
| FUPool state | seqnum only (already needed) | seqnum only |
| WriteBack CAM | Yes (in-flight table, small) | Yes (same) |
| IQ CAM | Yes (dependency graph, already exists) | Yes (same) |
| Latency | FUPool→WriteBack→IQ (1 extra hop) | FUPool→IQ (direct) |
| Interface simplicity | Single port, serial routing | Dual port, parallel routing |

The adopted option (FUPool→WriteBack→IQ) has a 1-extra-hop latency for wakeDependents, but this is acceptable because:
1. WriteBack processes completion in the same cycle it receives it (combinational CAM + PhysRegFile write request).
2. IQ's wakeDependents can fire in the same `@update_once` phase (WriteBack signals IQ via CallerIfcCL, IQ processes in its `@update_once`).
3. The extra hop is invisible at cycle-level because WriteBack and IQ both process in the `@update_once` phase of the same cycle.

## Consequences

- FUPool has a single completion output port: `fu_complete_valid + fu_complete_seqnum + fu_complete_result_data[MaxDestRegs]`.
- WriteBack has a new output to IQ: `wb_wake_seqnum` (signals that an instruction completed, IQ uses it for wakeDependents).
- IQ no longer receives `fu_complete_*` directly — it receives `wb_wake_seqnum` from WriteBack.
- This resolves the R2-C3 cross-block conflict: seqnum is the identifier, no iq_idx stored in FUPool.
- WriteBack's in-flight table must support seqnum CAM (small, ≤80 entries).
- IQ's dependency graph CAM (already exists in gem5) is reused.

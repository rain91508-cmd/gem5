# ADR 0004: Unified Memory Retry Mechanism

## Status: Accepted

gem5 models 5 distinct memory replay/retry paths in IEW (`iew.hh:178-190`): Reschedule (strictly-ordered load), Replay (SC failure / store writeback failure), Retry (D-cache NAK), Block (D-cache blocked), Defer-translation (TLB miss deferred). Each has its own method and re-entry point. We decided to collapse these into a single unified retry mechanism: one retry path with a failure-type field (`reschedule | replay | retry | block | defer`) that selects the re-entry point (`scheduleReadyInsts` vs `executeInsts` direct re-entry). The 5-path distinction is largely a gem5 C++ event-schedule artifact — in HW, all 5 result in re-issuing the instruction, differing only in trigger and re-entry point. The unified mechanism captures the essential correctness behavior (each failure mode has a specific re-entry semantics) without 5 separate code paths.

## Considered Options

- **Unified retry with failure-type field** — adopted. Captures correctness, reduces spec/RTL complexity.
- **5 distinct paths (gem5-faithful)** — rejected. Unnecessarily complex for CL/RTL; the distinction is a C++ artifact.
- **Out-of-scope** — rejected. Memory replay/retry is correctness-critical for an O3 core.

## Consequences

- IEW §3.4/§4.8 must add the unified retry state machine with failure-type field.
- The IQ `iq_deferred_mem_valid` / `iq_blocked_mem_valid` signals become status fields consumed by the unified retry mechanism.
- SC essentials (canWB at execute without setExecuted, reservation check at store writeback, 1-cycle failure completion) are added to IEW §3.4.

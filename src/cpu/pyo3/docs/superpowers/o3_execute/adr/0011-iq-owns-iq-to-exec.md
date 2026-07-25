# ADR 0011: IQ Owns iq_to_exec Pipeline Register

> **Status:** Accepted
> **Date:** 2026-06-26
> **Round:** 3
> **Resolves:** ReadOperand §1.1 vs IQ §3.4 contradiction on iq_to_exec ownership

## Context

gem5's `issueToExecQueue` (`iew.hh:322`, a `TimeBuffer<IssueStruct>` of depth `issueToExecuteDelay`) carries issued instructions from the IQ's `scheduleReadyInsts()` to the IEW's `executeInsts()`. In gem5 C++, this is a TimeBuffer wire — neither block "owns" it; both read/write through the buffer.

The CL model must assign explicit ownership because PyMTL3 requires a single owner for each stateful register. Round 2 left this ambiguous:
- **ReadOperand §1.1** claimed ReadOperand owns and advances the `iq_to_exec` pipeline register.
- **IQ §3.4** defined a `CallerIfcCL` issue interface that pushes a registered bundle (implying IQ owns the register).

This contradiction caused a Critical bug (ReadOperand C1): `rf_read_req` was driven from `iq_issue_*` (Issue cycle, IQ's CallerIfcCL input) while `rf_read_data` was consumed alongside `fromIssue[]` (Execute cycle, pipeline register output) — a timing mismatch.

## Decision

**IQ owns the `iq_to_exec` pipeline register. ReadOperand consumes `fromIQ[]` at Execute cycle.**

- IQ's `issue_req` CallerIfcCL (`§3.4`) pushes the issued bundle. IQ's `@update_once` writes the bundle into the pipeline register at cycle N.
- ReadOperand's `fromIQ[]` is the registered output, available at cycle N+1 (Execute cycle).
- ReadOperand drives `rf_read_req` from `fromIQ[]` (Execute cycle), not from `iq_issue_*` (Issue cycle). This fixes the C1 timing mismatch.
- The pipeline register carries only `DynInstWidth` (instruction metadata) — not packaged operands. Operand data is read from PhysRegFile at Execute cycle.

## Alternatives Considered

1. **ReadOperand owns iq_to_exec (wire-based issue interface):** IQ exposes combinational `iq_issue_*` wires; ReadOperand latches them into its own pipeline register. This was the round-2 ReadOperand design. Rejected because:
   - The `CallerIfcCL` interface (IQ §3.4) is more PyMTL3-idiomatic than raw wires.
   - IQ ownership keeps the issue decision and the pipeline register write in the same block, simplifying the squash path (IQ can invalidate the pipeline register on squash).
   - Wire-based interfaces don't support `rdy()` backpressure cleanly.

2. **Shared ownership (TimeBuffer emulation):** Model the TimeBuffer as a standalone block. Rejected — adds a block with no real logic, complicates the block hierarchy, and PyMTL3 doesn't have native TimeBuffer support.

## Consequences

- **ReadOperand §1.1/§2.1** must be updated: remove ownership of `iq_to_exec`; consume `fromIQ[]` instead.
- **ReadOperand §3.1** (C1 fix): merge Issue-cycle and Execute-cycle loops into a single Execute-cycle loop driving `rf_read_req` from `fromIssue[]`.
- **IQ §3.4** is confirmed correct (CallerIfcCL, IQ owns register).
- **Timing note:** For `issueToExecuteDelay == 1` (common case), behavior is identical to gem5. For `issueToExecuteDelay > 1`, the CL model adds 1 extra cycle (the CallerIfcCL hop). This is an acceptable adaptation — the parameter is typically 1 in production configs.
- The `fromIssue[]` and `fromIQ[]` terminologies are unified to `fromIQ[]` throughout.

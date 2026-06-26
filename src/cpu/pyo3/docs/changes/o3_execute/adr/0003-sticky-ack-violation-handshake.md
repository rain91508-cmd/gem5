# ADR 0003: LSQ Violation Signal Sticky+Ack Handshake

## Status: Accepted

gem5 C++ uses an atomic read+clear for the memory violation signal: `getMemDepViolator()` reads and clears the violator in one call (`lsq_unit.cc:415-423`), and `iew.cc:1322` comments "this clears the violation signal." We decided to use a sticky+ack handshake instead: the LSQ holds `lsq_store_violation` asserted until IEW asserts `violation_ack`. This is NOT a correctness issue — the squash itself is driven by `checkViolations` returning a `M5PanicFault` independently of `getMemDepViolator` (which only feeds StoreSet training). The sticky+ack model is more HW-friendly: it provides an explicit handshake (no lost-signal race if IEW's `@update_once` misses a cycle), and the LSQ can re-raise if not yet acked. The gem5 spec §3.2 also recommends sticky+ack for HW implementations.

## Considered Options

- **Sticky+ack** — adopted. Explicit handshake, no lost-signal race, matches gem5 spec HW recommendation.
- **One-shot (gem5 C++ faithful)** — rejected. Fragile in CL/RTL: if the consumer's `@update_once` misses the cycle, the signal is lost.

## Consequences

- `violation_ack` must be added as an IEW→LSQ input in the LSQ §1 interface table.
- IEW §1.10/§4.8 must be updated from "one-shot" to "sticky until `violation_ack`."
- The violation payload carries both seqnum + PC (see CONTEXT.md).

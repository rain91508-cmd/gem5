# ADR 0002: FUPool Registered N+opLatency Completion

## Status: Accepted

gem5 C++ schedules `FUCompletion` at `issue + op_latency - 1` via `cpu->clockEdge(Cycles(op_latency - 1))` (`inst_queue.cc:962-963`), an artifact of gem5's event-schedule where the event fires at the end of the last latency cycle. We decided to use `N + opLatency` (issue at N, `fu_complete` fires at N+opLatency) in the CL model — a clean registered down-counter that fires at the clock edge after the last latency cycle. This is a 1-cycle shift from gem5's bit-exact timing but is more HW-friendly: a registered counter is directly synthesizable, whereas gem5's event-fires-at-end-of-cycle semantics map awkwardly to RTL.

## Considered Options

- **N+opLatency (registered)** — adopted. Clean registered down-counter, directly synthesizable, matches CL `@update_ff` discipline.
- **N+opLatency-1 (gem5-faithful)** — rejected. Requires a combinational pre-edge completion that races with the issue slot; maps awkwardly to RTL.

## Consequences

- IQ §6.1 must be updated from `issue + op_latency - 1` to `N + opLatency`.
- O3_Execution_Spec line 254 ("loaded with opLatency") must be updated to clarify the registered model.
- The 1-cycle shift is documented as a deliberate CL adaptation in FUPool §4.3.

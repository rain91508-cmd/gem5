# ADR 0001: PhysRegFile Write in Phase C (Writeback) Instead of Phase B (Execute)

## Status: Accepted

In gem5 C++, the PhysRegFile is written at EXECUTE time via `inst->execute()` → ExecContext (`iew.cc:1266`), while `writebackInsts()` only calls `wakeDependents` + `scoreboard->setReg` (`iew.cc:1407,1416`). We decided to place `rf_write` in Phase C (writeback) in the CL model, grouping it with `wakeDependents` and `setReg`. This is functionally equivalent — the value is available next cycle either way (registered write commits at the clock edge; the dependent reads next cycle) — and more HW-friendly because it consolidates regfile write-port usage to one phase instead of two. The deviation is documented in PhysRegFile §6.2 and IEW §3.5.

## Considered Options

- **Phase C (writeback)** — adopted. Consolidates write ports, groups all writeback mutations, functionally equivalent.
- **Phase B (execute, gem5-faithful)** — rejected. Splits writeback mutations across phases, uses the regfile write port in two phases, no functional benefit.

## Consequences

- All three CL specs (PhysRegFile, IEW, O3_Execution_Spec) must agree on Phase C placement.
- The canonical writeback sub-step order is `wakeDependents → setReg → rf_write → wb_rob_update` (non-semantic in CL since all buffer to `pending_*` and commit at `@update_ff`).

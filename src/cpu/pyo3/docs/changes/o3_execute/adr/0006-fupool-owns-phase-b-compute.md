# ADR 0006: FUPool Owns Phase B Compute

## Status: Accepted

## Context

The O3 pipeline uses phased execution: Phase A (operand read), Phase B (compute), Phase B2 (LSU/D-cache), Phase C (writeback). In gem5 C++, IEW's `executeInsts()` calls `inst->execute()` to perform the actual computation in Phase B, producing `inst.result` which is then written to PhysRegFile in Phase C. The FUPool is purely an allocation + timing metadata block — it returns `fu_idx + latency + pipelined flag` and signals completion at N+opLatency, but performs no computation.

This is a C++ artifact: gem5's `DynInst::execute()` is a Python ISA-callable method that runs on the host CPU, not on a hardware FU. In real hardware, the FU contains the ALU/multiplier/datapath and produces the result. The gem5 model separates "which FU" (FUPool) from "what computation" (DynInst::execute) because in software simulation, the computation happens on the host CPU regardless of which FU is assigned.

## Decision

**FUPool owns Phase B compute.** FUPool accepts operand data + opClass from ReadOperand, executes via a pyisa dispatch table, and produces arrayed result data at N+opLatency.

### Specifics

1. **Phase ownership**: FUPool owns Phase B only. Phase A (operand read from PhysRegFile) stays in ReadOperand. Phase C (writeback to PhysRegFile) stays in WriteBack. FUPool has no PhysRegFile interface.

2. **pyisa dispatch**: FUPool has a static dispatch table indexed by `opClass → pyisa execute function pointer`. At construction, the table is populated from pyisa's opclass→execute mapping. At Phase B, FUPool looks up `execute_func = dispatch_table[opClass]` and calls `execute_func(operand_data, inst_metadata) → result_data`.

3. **Arrayed result interface**: FUPool's result output is arrayed: `fu_complete_result_data[MaxDestRegs]`, each with `valid + data`. For single-dest instructions (majority), only `result_data[0]` is valid. For multi-dest (AMO, branch-with-link), multiple entries are valid. pyisa execute returns a tuple/list of results. This resolves the C1 issue (rf_write only destRegs[0]).

4. **Completion counter scope (R2-C1)**: FUPool retains per-FU completion counters for **non-pipelined multi-cycle ops only**. Pipelined FUs use an internal shift-register pipeline for completion (the pipeline itself is the counter — no separate counter state). This matches the parent spec §2.4 line 156 ("multi-cycle non-pipelined ops") and avoids the per-FU FIFO complexity that would be needed for pipelined FUs.

## Considered Options

- **FUPool owns Phase B only (adopted)** — Clean interface boundary. FUPool has operand-input + result-output ports; ReadOperand/WriteBack route data. FUPool stays decoupled from PhysRegFile. Keeps ADR 0001 (Phase C regfile write in WriteBack) intact.
- **FUPool owns Phase A+B+C (full datapath)** — Most HW-realistic (real FUs read operands and write results). But couples FUPool to PhysRegFile, complicates spec, and removes WriteBack's coordination role (ADR 0001).
- **FUPool owns Phase B + output latch** — Hybrid; FUPool latches result, WriteBack reads latched result. Cleaner timing for multi-cycle FUs but adds handshake for result pickup.
- **Keep execution in IEW (gem5 model)** — Rejected. IEW becomes too large (monolithic). User direction: move datapath out of IEW.

## Consequences

- FUPool spec requires major update: add operand input ports, arrayed result output, pyisa dispatch table, restructure into 5 cluster FUPools (ADR 0008).
- IEW spec no longer calls `inst->execute()` — ReadOperand routes operands to FUPool, WriteBack routes results to PhysRegFile.
- ADR 0002 (N+opLatency completion) is naturally satisfied by the FU's pipeline depth — the completion counter (non-pipelined) or shift-register (pipelined) IS the timing mechanism.
- C1 fix (multi-dest rf_write) is naturally resolved by the arrayed result interface.
- New interfaces: `fu_operand_data[MaxSrcRegs]` (ReadOperand→FUPool), `fu_complete_result_data[MaxDestRegs]` (FUPool→WriteBack).

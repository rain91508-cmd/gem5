# Testbench Design — Running RISC-V ELF on O3CoreCL

## Glossary

**O3CoreCL Bare-Metal Testbench (TbCL)**:
A PyMTL3 Component wrapping O3CoreCL that provides: (1) identity TLB (PA=VA) with configurable FIFO latency, (2) paged sparse memory pre-loaded from a RISC-V ELF, (3) I-Cache fetch responder with loaded-range fault detection, (4) D-Cache load/store responder with configurable FIFO latency, (5) magic-store exit detection at a configurable MMIO address, (6) fixed 2-cycle VIPT VA probe coordination (even-cacheline hit). All ADR 0011 (CSRFileCL) and ADR 0012 (testbench) features are **implemented and tested**. 42 block-level tests pass. End-to-end ELF execution reaches ROB but stalls at Rename→IEW boundary (instruction never dispatched). The testbench is the first real consumer of O3CoreCL's new external interface ports.
_Avoid_: "gem5 wrapper", "PyO3CPUCL" (that wrapper is stale, uses old interface names), "agent" (vague - use TbCL).

**wire_handlers()**:
A method on O3CoreBareMetalTbCL that wires all testbench handler methods to O3CoreCL's external CallerIfcCL ports after `apply()` + `sim_reset()` (CallerIfcCL.method is only available after elaboration). Also sets `.rdy.method = lambda: True` on all intercepted CallerIfcCL ports (required because the O3 pipeline calls `.rdy()` which needs a non-None method). Called by `run_elf()` automatically.

**cfg_initial_pc**:
A parameter on O3CoreCL (and all sub-components: BACCL, FetchCL, PerThreadFetchCL, CommitCL) that sets the reset PC during `sim_reset()`. Replaces the old `init_pc()` white-box hack. The testbench reads the ELF entry point via `read_elf_entry()` before constructing the pipeline, and passes it as `cfg_initial_pc`. All sub-components initialize their PC to this value during `@update_ff` reset. See ADR 0012 (refined).

**Magic store exit**:
Testbench termination mechanism. The RISC-V program writes its exit code to a fixed MMIO address (default 0x80001000) via a normal store instruction. The testbench intercepts the store via `lsq_dcache_store_pa_req` - if `phys_addr == EXIT_ADDR`, the store is suppressed (not written to memory), the store data is captured as the exit code, and the testbench sets `halted = True`. Convention matches QEMU/Renode bare-metal test harnesses.
_Avoid_: "ebreak halt" (we don't implement ebreak handling).

**Identity TLB**:
Testbench-provided TLB agent. Intercepts `lsq_dtlb_req(tag, vaddr, tid, is_load)` and responds via `dtlb_resp(tag, paddr=vaddr, fault=0, miss=False)` with configurable latency via FIFO response queue. No TLB state - every access hits with PA=VA.
_Avoid_: "page table walk", "TLB miss handler" (testbench always hits).

**Fixed-latency VA probe**:
The VA probe interface uses a fixed 2-cycle pipeline: cycle N receives `va_probe_req(tag, vaddr)`, cycle N+1 expects `va_probe_pa(tag, paddr)` (if absent, treat as miss), cycle N+2 fires `va_probe_resp(tag, hit, data)`. Hit decision: `hit = (paddr >> 6) & 1 == 0` (even 64B cachelines hit, odd miss). No queueing - single register per tag. VA probe latency is NOT configurable (fixed 2-cycle), unlike TLB/I-Cache/D-Cache which use configurable FIFO latency.
_Avoid_: "always hit", "always miss", "combinational VA probe", "variable-latency VA probe".

**Paged sparse memory**:
Testbench memory model. `pages: Dict[int, bytearray]` keyed by page number (4 KiB pages). Page fault on first access allocates a zero page. ELF PT_LOAD segments populate pages at load time. Access via `mem_read(addr, size) -> int` and `mem_write(addr, size, data)` methods (little-endian byte packing).
_Avoid_: "flat 4 GiB bytearray" (rejected - too much RSS), "per-byte dict" (rejected - too slow).

**Loaded address range tracking**:
The testbench tracks `(vaddr, size)` ranges from ELF PT_LOAD segments. The I-Cache fetch responder checks if `req.vaddr` falls inside any loaded range. Fetches outside loaded ranges return `icache_resp_fault=1` (non-zero fault code). This catches NULL-pointer fetches and programs that wander into uninitialized memory.
_Avoid_: "fault below 0x1000" (too aggressive), "always fault=0" (hides bugs).

**CSRFileCL (prerequisite, ADR 0011)**:
A sub-component of IEWCL (peer of PhysRegFileCL) holding per-thread CSR state. Provides `read(tid, csr_num) -> int` CalleeIfcCL (combinational, called by ReadOperandBaseCL.csr_read at Execute time) and `write(tid, csr_num, value)` CalleeIfcCL (called by WriteBack via wb_csr_write at commit time). **Implemented and wired.** Required because the old `ReadOperandCL.csr_read` (on the deprecated base class) was a dangling CallerIfcCL - any CSR-using RISC-V instruction crashed the simulation. Mirrors gem5 C++ O3's `RiscvISA::miscRegFile` design. See ADR 0011.
_Avoid_: "CSR file in testbench" (rejected - must be inside O3 per Q9 decision), "silent drop CSR writes" (rejected - can't run real programs).

**run_elf() factory**:
Standalone function that combines `read_elf_entry()` + `load_elf()` + tick loop + timeout into a single call. Reads ELF entry before constructing the pipeline (passes as `cfg_initial_pc`). Returns exit code from magic store (0=pass, non-zero=fail). Raises `TimeoutError` if `max_cycles` exceeded. Lives in `o3_testbench/o3_core_bare_metal_tb_cl.py`.
_Avoid_: "run forever" (rejected - needs timeout safety net), "silent timeout" (rejected - must raise loudly).

**cfg_initial_pc parameter chain**:
`cfg_initial_pc` flows from O3CoreCL → FrontendCL → (BACCL + FetchCL → PerThreadFetchCL) and O3CoreCL → O3ControlCL → CommitCL. Each component uses it during `@update_ff` reset instead of hardcoded 0. Added 2026-07-15, replaces the old white-box `init_pc()` hack. PC is still set at construction time, so `read_elf_entry()` must be called first.

**Rename→IEW deadlock (current issue)**:
The pipeline reaches ROB=1 (1 instruction inserted) but never dispatches it to IEW. Fetch goes FtqWait, Decode buffers are empty, Rename has processed 1 instruction, ROB has 1 entry, IEW is completely empty. The instruction in the ROB is never issued to IQ/FUPool. Likely causes: (1) Dispatch not receiving the rename-to-iew bundle, (2) Scoreboard signaling issues, (3) Physical register file not ready, (4) IQ not issuing due to wakeup/select logic. This is a downstream pipeline issue — the testbench and frontend are working correctly.

---

## Co-simulation glossary (added with ADR 0013)

**Strict-Lockstep Co-Simulation (cosim)**:
Online verification mode in which each architectural instruction the CL retires
drives exactly one retired-instruction step of Spike, and the resulting
architectural state delta is compared; the run **aborts on the first mismatch**.
Contrast with the offline post-hoc text diff (`tools/diag/diff_spike.py`). The
cosim is a pure external observer — it never perturbs CL scheduling. See ADR 0013.
_Avoid_: "co-sim", "trace diff" (that is the offline flow), "the checker" (ambiguous with gem5 CheckerCPU).

**Self-Checking Oracle**:
The cosim discipline in which the CL side of every comparison is read from the CL's
own committed state (ROB entry, physical register file, CSR file, store writeback
stream) — never back-doored from Spike. A wrong CL value is a mismatch, not a value
Spike overwrites. This is what makes cosim a checker rather than a golden-model driver.
_Avoid_: "back-door injection", "apply Spike's writes into the CL".

**Architectural Retirement Event**:
The unit of comparison — one instruction actually retired by the CL, together with its
PC, encoding, register/FP/CSR writes, and memory stores. A **trap** is one composite
Retirement Event (faulting instruction with no state writes, then trap-CSR writes, then
the PC redirect). A true-NOP is a Retirement Event the CL legitimately *omits* (ADR 0012)
and the cosim reconciles by Absorbed-NOP.
_Avoid_: "step", "cycle", "commit" used loosely (a Spike *step* and a CL *retirement* are
the same thing only after Absorbed-NOP and serialize reconciliation).

**Absorbed-NOP**:
A Spike retired-instruction step that the cosim skips because the CL never committed it —
permitted **only** when the instruction functions as a NOP (empty write set and
`pc_next == pc + insn_size`). An absorbed step that is not NOP-like is itself a mismatch,
so a *lost CL commit* cannot be laundered as a dropped NOP. Enforces ADR 0012.
_Avoid_: "skip any extra spike insn", "PC match without audit".

**Store Write-Set**:
The set of `(physical-address, data, size)` memory writes attributable to one Retirement
Event. The two models keep **independent memory images**; correctness is proven by
comparing Store Write-Sets per instruction, not the images — so a wrong-PA, wrong-data,
duplicate, or lost store is caught at the instruction that made it. A bad *load* is caught
via its destination-register write. See ADR 0013.
_Avoid_: "shared memory", "compare memory images", "compare load data" (Spike records load
addresses only, never the loaded value).

**SC Back-Annotation**:
The one intentional TB→Spike input channel: the exclusive-monitor verdict (SC pass/fail) is
owned by the **testbench**, not decided inside either core — today single-core always-pass; a
future multicore TB injects a remote-core snoop to force SC-fail. That verdict is pushed into
Spike before its SC step, and the **data write and resulting memory** — not the verdict — are
compared.
_Avoid_: "force Spike's SC to match the CL's rd" (that would make the result-compare
tautological; the verdict is a TB external event, not a CL internal to check).

**Spike Step Record**:
The structured per-retired-instruction payload the modified Spike fork returns over the
pybind11 binding: PC, encoding, privilege, the register/FP/CSR write list, and the memory
read/write list carrying **both VA and PA**. It is the in-memory form of what `--log-commits`
prints as text, captured at Spike's per-step log clear-point.
_Avoid_: "parsing the --log-commits text" (the binding reads the structures, not the log file).

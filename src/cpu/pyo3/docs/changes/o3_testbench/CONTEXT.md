# Testbench Design — Running RISC-V ELF on O3CoreCL

## Glossary

**O3CoreCL Bare-Metal Testbench (TbCL)**:
A PyMTL3 Component wrapping O3CoreCL that provides: (1) identity TLB (PA=VA) with configurable FIFO latency, (2) paged sparse memory pre-loaded from a RISC-V ELF, (3) I-Cache fetch responder with loaded-range fault detection, (4) D-Cache load/store responder with configurable FIFO latency, (5) magic-store exit detection at a configurable MMIO address, (6) fixed 2-cycle VIPT VA probe coordination (even-cacheline hit). All ADR 0011 (CSRFileCL) and ADR 0012 (testbench) features are **implemented and tested** except real riscv-tests integration (requires riscv64-unknown-elf-gcc build). The testbench is the first real consumer of O3CoreCL's new external interface ports.
_Avoid_: "gem5 wrapper", "PyO3CPUCL" (that wrapper is stale, uses old interface names), "agent" (vague - use TbCL).

**wire_handlers()**:
A method on O3CoreBareMetalTbCL that wires all testbench handler methods to O3CoreCL's external CallerIfcCL ports after `apply()` + `sim_reset()` (CallerIfcCL.method is only available after elaboration). Replaces the manual wiring in conftest.py. Called by `run_elf()` automatically.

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
Standalone function that combines `load_elf()` + `init_pc()` + tick loop + timeout into a single call. Returns exit code from magic store (0=pass, non-zero=fail). Raises `TimeoutError` if `max_cycles` exceeded. Lives in `o3_testbench/o3_core_bare_metal_tb_cl.py`.
_Avoid_: "run forever" (rejected - needs timeout safety net), "silent timeout" (rejected - must raise loudly).

**White-box PC initialization**:
`dut.init_pc()` sets `commit._state_pc[0]`, `commit._next_pc[0]`, and `bac._next_bacPC[0]` to `elf_entry`. Needed because O3CoreCL has no `set_pc(tid)` method. Fragile across O3 refactors - documented as technical debt.
_Avoid_: "set_pc port" (planned future work - not adding to O3CoreCL API).

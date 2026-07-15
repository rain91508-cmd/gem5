# Testbench Design — Running RISC-V ELF on O3CoreCL

## Glossary

**O3CoreCL Bare-Metal Testbench (TbCL)**:
A PyMTL3 Component wrapping O3CoreCL that provides: (1) identity TLB (PA=VA) with configurable latency, (2) paged sparse memory pre-loaded from a RISC-V ELF, (3) I-Cache fetch responder, (4) D-Cache load/store responder, (5) magic-store exit detection at a configurable MMIO address. **VIPT VA probe coordination (3-port) is NOT yet implemented** — the LSQ's speculative L1 preload path will stall without it. The testbench is the first real consumer of O3CoreCL's new external interface ports.
_Avoid_: "gem5 wrapper", "PyO3CPUCL" (that wrapper is stale, uses old interface names), "agent" (vague — use TbCL).

**Magic store exit**:
Testbench termination mechanism. The RISC-V program writes its exit code to a fixed MMIO address (default 0x80001000) via a normal store instruction. The testbench intercepts the store via `lsq_dcache_store_pa_req` — if `phys_addr == EXIT_ADDR`, the store is suppressed (not written to memory), the store data is captured as the exit code, and the testbench sets `halted = True`. Convention matches QEMU/Renode bare-metal test harnesses.
_Avoid_: "ebreak halt" (we don't implement ebreak handling), "cycle limit" (no safety net — programs that loop forever must be killed externally).

**Identity TLB**:
Testbench-provided TLB agent. Intercepts `lsq_dtlb_req(tag, vaddr, tid, is_load)` and responds via `dtlb_resp(tag, paddr=vaddr, fault=0, miss=False)` with 1-cycle latency via `@update_once`. No TLB state — every access hits with PA=VA.
_Avoid_: "page table walk", "TLB miss handler" (testbench always hits).

**VIPT VA probe coordination**:
**NOT YET IMPLEMENTED.** The O3CoreCL exposes three VA-probe ports. The TbCL should coordinate them: (1) queue `lsq_dcache_va_probe_req` (tag+vaddr) without responding, (2) when matching `lsq_dcache_va_probe_pa` (tag+paddr) arrives, (3) fire `dcache_va_probe_resp` (tag, hit=(paddr>>6)&1==0, data=memory[paddr]). Models a direct-mapped L1 with 64B cachelines where even cachelines hit, odd cachelines miss. Currently unconnected.
_Avoid_: "always hit", "always miss", "combinational VA probe".

**Paged sparse memory**:
Testbench memory model. `pages: Dict[int, bytearray]` keyed by page number (4 KiB pages). Page fault on first access allocates a zero page. ELF PT_LOAD segments populate pages at load time. Access via `mem_read(addr, size) -> int` and `mem_write(addr, size, data)` methods (little-endian byte packing).
_Avoid_: "flat 4 GiB bytearray" (rejected — too much RSS), "per-byte dict" (rejected — too slow).

**CSRFileCL (prerequisite, ADR 0011)**:
A sub-component of IEWCL (peer of PhysRegFileCL) holding per-thread CSR state. Provides `read(tid, csr_num) -> int` CalleeIfcCL (combinational, called by ReadOperandBaseCL.csr_read at Execute time) and `write(tid, csr_num, value)` CalleeIfcCL (called by WriteBack via wb_csr_write at commit time). **Implemented and wired.** Required because the old `ReadOperandCL.csr_read` (on the deprecated base class) was a dangling CallerIfcCL — any CSR-using RISC-V instruction crashed the simulation. Mirrors gem5 C++ O3's `RiscvISA::miscRegFile` design. See ADR 0011.
_Avoid_: "CSR file in testbench" (rejected — must be inside O3 per Q9 decision), "silent drop CSR writes" (rejected — can't run real programs).

**run_elf() factory**:
**NOT YET IMPLEMENTED.** Planned high-level API that combines `load_elf()` + `init_pc()` + tick loop + timeout into a single function call. Returns exit code from magic store, raises TimeoutError on max_cycles exceeded. See ADR 0012 §Test API.

**White-box PC initialization**:
`dut.init_pc()` sets `commit._state_pc[0]`, `commit._next_pc[0]`, and `bac._next_bacPC[0]` to `elf_entry`. Needed because O3CoreCL has no `set_pc(tid)` method. Fragile across O3 refactors — documented as technical debt.
_Avoid_: "set_pc port" (planned future work — not adding to O3CoreCL API).

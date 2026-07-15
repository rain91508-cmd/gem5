# ADR 0012: O3CoreCL Bare-Metal Testbench (TbCL)

> **Status:** Implemented (2026-07-15)
> **Date:** 2026-07-15
> **Relationship:** Depends on ADR 0011 (CSRFileCL inside IEW) as prerequisite. First real consumer of O3CoreCL's external interface ports (per ADR 0001–0010).

## Context

O3CoreCL exposes a clean external interface (I-Cache, D-TLB, D-Cache VA probe, D-Cache PA load/store, invalidation, trap/fault) per ADR 0001. The existing `pyo3_cpu_cl.py` wrapper is **stale** — it uses old interface names (`mmu_ifetch_request`, `dmem_request`, `set_pc`) that don't match O3CoreCL's new ports. There is no working testbench that can run a RISC-V ELF end-to-end through the O3 pipeline.

To validate the O3 implementation against real RISC-V programs (e.g., `riscv-tests/isa/rv64ui-p-*`), we need a testbench that:
1. Wraps O3CoreCL as a PyMTL3 Component
2. Provides identity TLB (PA=VA) with configurable latency
3. Provides I-Cache fetch responder backed by ELF-loaded memory
4. Provides D-Cache load/store responder with VIPT VA probe coordination
5. Detects program termination via magic store to a configurable exit address
6. Loads RISC-V ELF executables via `pyelftools`

## Decision

**Implement `O3CoreBareMetalTbCL` as a PyMTL3 Component** that composes O3CoreCL and provides memory/TLB agent services. Expose a `run_elf()` factory function as the test API.

### Component shape

```python
class O3CoreBareMetalTbCL(Component):
    def construct(s,
                  exit_addr,               # magic store exit address (required)
                  max_threads=1,           # default 1, configurable
                  mem_latency=1,           # configurable memory latency (cycles)
                  tlb_latency=1,            # configurable TLB latency (cycles)
                  cacheline_size=64,        # bytes, for VA probe coordination
                  max_cycles=1_000_000):    # safety limit
        s.core = O3CoreCL(cfg_max_threads=max_threads)
        # ... wiring and memory model setup ...
```

### Wiring (TbCL → O3CoreCL) — method-based interception

Unlike the `//=` wiring pattern shown in the decision, all O3CoreCL external
CallerIfcCL ports are **intercepted by replacing `.method`** in the conftest
after `apply()` + `sim_reset()`. This is necessary because `//=` only works
for CallerIfcCL → CalleeIfcCL connections, not for intercepting a
CallerIfcCL output and providing a CalleeIfcCL response. The testbench stores
handler references as `s._*_method` in `construct()`, and `conftest.py`
wires them after elaboration:

```python
# In conftest.py (after apply() + sim_reset()):
dut.core.lsq_dtlb_req.method = dut._dtlb_req_method
dut.core.icache_req.method = dut._icache_req_method
dut.core.lsq_dcache_load_pa_req.method = dut._dcache_load_pa_req_method
dut.core.lsq_dcache_store_pa_req.method = dut._dcache_store_pa_req_method

# CalleeIfcCL inputs: no-op mocks (single-hart bare-metal, no traps/coherence)
dut.core.cpu_trap.method = lambda *a, **kw: None
dut.core.wb_fault.method = lambda *a, **kw: None
dut.core.tlbi_inv.method = lambda *a, **kw: None
dut.core.snoop_inv.method = lambda *a, **kw: None
```

Each handler buffers requests to a `s._*_pending` list. An `@update_once`
block processes the pending list and fires the corresponding CalleeIfcCL
response (e.g., `s.core.dtlb_resp`, `s.core.icache_resp`).

### Memory model (refined 2026-07-15)

- **Paged sparse dict**: `s.pages: Dict[int, bytearray]` keyed by page number (`paddr >> 12`), 4 KiB pages.
- **ELF loading**: iterate PT_LOAD segments, copy `p_filesz` bytes from ELF file into pages. If `p_memsz > p_filesz`, zero-fill the difference (BSS). Track `(vaddr, memsz)` ranges for fetch fault detection.
- **Loaded range tracking**: `s.loaded_ranges: List[(vaddr, size)]` populated by `load_elf()`. I-Cache fetch responder checks if `req.vaddr` falls inside any range. Fetches outside return `icache_resp_fault=1`.
- **Page fault**: on first access to an uninitialized page, allocate a zeroed 4 KiB bytearray. Loads return 0, stores allocate the page.
- **Load/store to uninitialized address**: return 0 (load) or allocate fresh page (store). Programs legitimately write to stack/BSS outside PT_LOAD.

### Identity TLB (refined 2026-07-15)

- `LSQToDTLBReq(vaddr, tid, is_load)` -> `DTLBToLSQResp(paddr=vaddr, fault=FaultInfo(), miss=False)`.
- Configurable latency via FIFO response queue (`tlb_latency` param, default 1 cycle).
- No TLB state - every access hits with PA=VA.

### VIPT VA probe coordination (refined 2026-07-15)

Fixed 2-cycle pipeline - NO queueing needed:
1. Cycle N: `va_probe_req(tag, vaddr)` arrives -> store (tag, vaddr) in pending register.
2. Cycle N+1: `va_probe_pa(tag, paddr)` may arrive.
   - If it arrives: compute `hit = (paddr >> 6) & 1 == 0` (even 64B cachelines hit), `data = mem_read(paddr, 8)`.
   - If it does NOT arrive: treat as miss (`hit=False, data=0`).
3. Cycle N+2: fire `va_probe_resp(tag, hit, data)`.

VA probe latency is fixed (2-cycle) and NOT configurable, unlike TLB/I-Cache/D-Cache which use configurable FIFO latency. This matches the DTLBProbeCL's expectation that va_probe_req and va_probe_pa are exactly 1 cycle apart (DTLB identity translation = 1 cycle).

### Magic store exit detection

- Intercept `lsq_dcache_store_pa_req` CallerIfcCL.
- If `phys_addr == exit_addr`:
  - Capture `store_req.data` as exit code.
  - Suppress the store (don't write to memory).
  - Set `s.exit_code = data`.
  - Set `s.halted = True`.
  - Fire `lsq_dcache_store_resp` with `fault=0` (ack the store).
- Testbench's `sim_tick()` loop checks `s.halted` and stops.

### Initial PC (white-box hack)

- After `sim_reset()`, `dut.init_pc()` sets:
  - `s.core.control.commit._state_pc[0] = elf.entry`
  - `s.core.control.commit._next_pc[0] = elf.entry` (needed because `get_pc()` reads `_next_pc`)
  - `s.core.frontend.bac._next_bacPC[0] = elf.entry` (BAC's cached next-PC)
- May need to set FTQ or other frontend state — test and iterate.

### Test API (implemented)

The testbench exposes `load_elf()` and `init_pc()` as separate methods.
The `run_elf()` factory function (combining load + run + timeout) is
**not yet implemented** — pending integration testing with real riscv-tests.

```python
# Low-level API (used by tests):
dut.load_elf(elf_path)  # Loads ELF PT_LOAD segments into memory, sets elf_entry
dut.init_pc()            # White-box PC initialization (sets commit._*_pc, bac._next_bacPC)

# Planned high-level API (not yet implemented):
def run_elf(elf_path, exit_addr=0x80001000, ...) -> int:
    """Run a RISC-V ELF on O3CoreCL bare-metal testbench.
    Returns: exit code from magic store (0 = pass, non-zero = fail).
    Raises: TimeoutError if max_cycles exceeded.
    """
    ...

## Rationale

- **PyMTL3 Component form**: allows `//=`, `sim_reset`/`sim_tick` lifecycle, `line_trace`, cl_check. Matches O3's own pattern.
- **Paged sparse memory**: lower RSS than flat 4 GiB bytearray, O(1) lookup, lazy page allocation. Sufficient for bare-metal tests.
- **Configurable latency**: tests can model L1 (1 cycle) or L2 (10 cycles) by changing `mem_latency`. Default 1-cycle matches typical L1.
- **Magic store exit**: convention from QEMU/Renode bare-metal harnesses. Program writes exit code to fixed address; testbench captures it. No ebreak handling needed.
- **White-box hack for PC**: avoids adding `set_pc` to O3CoreCL (keeps O3 API minimal). Acceptable for testbench — production wrapper would need a clean `set_pc` method (future work).
- **`run_elf()` factory**: simplest test API. One function call per test case. Matches `riscv-tests` convention where each test is a self-contained ELF.

## Consequences

- First real validation of O3CoreCL's external interface. May surface wiring bugs or rdy/method contract violations not caught by block-level tests.
- White-box hack couples testbench to O3Core's internal structure (`commit._state_pc`, `bac._next_bacPC`). Fragile across refactors — future O3 changes may break the testbench. Documented as technical debt.
- Test programs must be linked to NOT use address `exit_addr` for anything other than exit signaling.
- Test programs must set up `sp` themselves (testbench doesn't touch registers).
- No interrupt/timer support — programs using interrupts won't work.
- No ebreak/ecall/mret/sret handling — trap mechanism is future work.

## Considered Options

1. **PyMTL3 Component testbench with `run_elf()` factory** (accepted) — idiomatic, matches O3 pattern, simple test API.
2. **Plain Python class** (rejected) — loses `//=`, cl_check, sim lifecycle. Fragile rdy/method management.
3. **Flat 4 GiB bytearray memory** (rejected) — too much RSS, no benefit over paged sparse dict for sparse access patterns.
4. **Always-miss VA probe** (rejected) — unrealistic, loses 1 cycle per load vs. coordinated hit/miss model.
5. **Cycle limit + magic halt** (rejected) — user chose magic store only, no cycle limit safety net. Programs that loop forever must be killed externally.
6. **Add `set_pc` to O3CoreCL** (rejected) — user chose white-box hack to keep O3 API minimal.
7. **Silent drop CSR writes** (rejected) — blocks CSR-using programs. CSRFileCL (ADR 0011) is prerequisite.

## Implementation plan (refined 2026-07-15)

1. **Prerequisite**: Implement ADR 0011 (CSRFileCL inside IEW). ✅
2. Create `o3_testbench/` directory under `pymtl3/`. ✅
3. Implement `O3CoreBareMetalTbCL` component:
   - Memory model (paged sparse dict, ELF loading, loaded-range tracking) ✅
   - TLB responder (configurable FIFO latency, identity PA=VA) 🔄 (1-cycle now, FIFO pending)
   - I-Cache responder (8-byte fetch, loaded-range fault detection) 🔄 (fault=0 now, range tracking pending)
   - D-Cache load/store responder (configurable FIFO latency) 🔄 (1-cycle now, FIFO pending)
   - VA probe coordinator (fixed 2-cycle, even-cacheline hit) ❌ **NOT YET IMPLEMENTED**
   - Magic store exit detector ✅
4. Implement `run_elf()` factory function (standalone, TimeoutError on max_cycles). ❌ **NOT YET IMPLEMENTED**
5. Add `pyelftools` to dependencies. ✅
6. Tests: `o3-block-tests/Testbench/` - 32 tests across 8 test classes. ✅
7. Integration: run `riscv-tests/isa/rv64ui-p-add` as the first real ELF test. ❌ **NOT YET TESTED**

## Implementation Summary (2026-07-15)

Completed using strict TDD methodology. Files created/modified:

**Created:**
- [o3_testbench/o3_core_bare_metal_tb_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py) — O3CoreBareMetalTbCL component (~350 LOC). Provides: paged sparse memory (4 KiB pages, lazy allocation, little-endian byte access), identity TLB agent (PA=VA, 1-cycle via @update_once), I-Cache fetch responder (8 bytes from memory), D-Cache load/store responder (backed by memory, configurable exit_addr), magic store exit detection (suppresses store, sets halted/exit_code, acks the store), ELF loading via pyelftools (load_elf), white-box PC initialization (init_pc).
- [o3_testbench/__init__.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3_testbench/__init__.py) — Package init.
- [o3-block-tests/Testbench/](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/) — 32 tests across 6 test classes (TestConstruction: 6, TestPagedSparseMemory: 9, TestIdentityTLB: 2, TestICacheFetchResponder: 2, TestDCacheLoadResponder: 2, TestDCacheStoreResponder: 5, TestELFLoading: 3, TestWhiteBoxPCInit: 3).

**Modified:**
- [o3block-tests/Testbench/conftest.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/conftest.py) — Wiring: replaces `.method` on O3CoreCL's external CallerIfcCL ports (lsq_dtlb_req, icache_req, lsq_dcache_load_pa_req, lsq_dcache_store_pa_req) with testbench handlers. Mocks trap/fault/invalidation ports.

**Test results:** All 32 testbench tests pass (6 construction + 9 memory + 2 TLB + 2 I-Cache + 2 D-Cache load + 5 D-Cache store/exit + 3 ELF loading + 3 PC init).

### Not yet implemented
1. **VIPT VA probe coordination** (3-port: va_probe_req → va_probe_pa → va_probe_resp). The 3 ports are not wired — LSQ's VIPT preload path will stall waiting for responses.
2. **`run_elf()` factory function** — combines load_elf + init_pc + tick loop + timeout into a single call.
3. **Configurable latency** — mem_latency/tlb_latency params stored but not used; all responders use 1-cycle @update_once.
4. **Fetch fault on bad address** — I-Cache responder always returns fault=0, never signals fault for unloaded segments.
5. **Real riscv-tests integration** — no actual RISC-V ELF has been run through the testbench (requires riscv64-unknown-elf-gcc or pre-built binaries).

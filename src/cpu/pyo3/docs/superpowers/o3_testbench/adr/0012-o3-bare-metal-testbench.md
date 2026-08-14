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

### Identity TLB (refined 2026-07-15; SUPERSEDED 2026-08-14 by ADR 0039)

- `LSQToDTLBReq(vaddr, tid, is_load)` -> `DTLBToLSQResp(paddr=vaddr, fault=FaultInfo(), miss=False)`.
- Configurable latency via FIFO response queue (`tlb_latency` param, default 1 cycle).
- No TLB state - every access hits with PA=VA.

> **SUPERSEDED:** the identity TLB is replaced by the MMU-outside-core interface
> (ADR 0039, 2026-08-14). The TB now performs a functional Sv39 3-level walker
> and a two-stage walker (hypervisor). The request carries a per-request VM
> context (`LSQToDTLBReq` extended with size/cur_priv/MPRV/MPP/SUM/MXR/v/
> force_virt/satp/vsatp/hgatp/hade_m/hade_h); the response carries a fault
> descriptor (`FaultInfo` with fault_addr/fault_addr2/fault_inst). The TB must
> emit at most one `dtlb_resp` per cycle. See ADR 0039 for the full contract.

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

## Implementation plan (final 2026-07-15)

1. **Prerequisite**: Implement ADR 0011 (CSRFileCL inside IEW). ✅
2. Create `o3_testbench/` directory under `pymtl3/`. ✅
3. Implement `O3CoreBareMetalTbCL` component:
   - Memory model (paged sparse dict, ELF loading, loaded-range tracking) ✅
   - TLB responder (configurable FIFO latency, identity PA=VA) ✅
   - I-Cache responder (8-byte fetch, loaded-range fault detection) ✅
   - D-Cache load/store responder (configurable FIFO latency) ✅
   - VA probe coordinator (fixed 2-cycle, even-cacheline hit) ✅
   - Magic store exit detector ✅
4. Implement `run_elf()` factory function (standalone, TimeoutError on max_cycles). ✅
5. Add `pyelftools` to dependencies. ✅
6. Tests: `o3-block-tests/Testbench/` - 42 tests across 10 test classes. ✅
7. Integration: run `riscv-tests/isa/rv64ui-p-add` as the first real ELF test. 🔄 **IN PROGRESS** — hand-crafted ELF reaches ROB=1, stalls at Rename→IEW boundary.

## Implementation Summary (2026-07-15)

Completed using strict TDD methodology. Files created/modified:

**Created:**
- [o3_testbench/o3_core_bare_metal_tb_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py) — O3CoreBareMetalTbCL component (~530 LOC). Provides: paged sparse memory (4 KiB pages, lazy allocation, little-endian byte access), identity TLB agent with configurable FIFO latency, I-Cache fetch responder with loaded-range fault detection, D-Cache load/store responder with configurable FIFO latency, fixed 2-cycle VA probe coordinator (even-cacheline hit), magic store exit detection, ELF loading via pyelftools (load_elf), `cfg_initial_pc` parameter for PC initialization (replaces old `init_pc()`), `read_elf_entry()` helper, `wire_handlers()` for test setup, `run_elf()` factory function.
- [o3_testbench/__init__.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3_testbench/__init__.py) — Package init.
- [o3-block-tests/Testbench/](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/) — 42 tests across 11 test classes (TestConstruction: 6, TestPagedSparseMemory: 9, TestIdentityTLB: 2, TestConfigurableLatency: 3, TestICacheFetchResponder: 4, TestDCacheLoadResponder: 2, TestDCacheStoreResponder: 5, TestELFLoading: 3, TestInitialPC: 3, TestVAProbeCoordinator: 3, TestRunElfFactory: 2).
- [o3-block-tests/Testbench/test_integration_run_elf.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/test_integration_run_elf.py) — Integration tests with hand-crafted RISC-V ELF binaries (no cross-compiler needed).

**Modified (ADR 0004 — BAC backward bus derivation):**
- [o3/frontend_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/frontend_cl.py) — `_backward_ctrl_method` now derives `BACBackwardCtrlBus` from `BackwardCtrlBus` and forwards to BAC via `_forward_bac_bc_from_backward_bus()`. No separate `bac_backward_ctrl` external input needed per ADR 0004. The derivation maps `commit_info.squash`→`bc_commit_squash`, `bc_bb_idx`, `stalls_drain`→`bc_drain_stall`, etc., and merges Decode BPU correction.
- [o3/o3_core_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/o3_core_cl.py) — Removed `bac_backward_ctrl` external port (no longer needed per ADR 0004).

**Modified (cfg_initial_pc parameter chain — 7 files):**
- [o3/o3_core_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/o3_core_cl.py) — Added `cfg_initial_pc=0` param, passes to FrontendCL and O3ControlCL.
- [o3/frontend_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/frontend_cl.py) — Added `cfg_initial_pc=0` param, passes to BACCL and FetchCL.
- [o3/bac_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/bac_cl.py) — Added `cfg_initial_pc=0` param; reset uses `s._cfg_initial_pc` for `_state_reg_bacPC` and `_next_bacPC`.
- [o3/fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/fetch_cl.py) — Added `cfg_initial_pc=0` param, passes to PerThreadFetchCL. Also fixed: `_pending_bc = None` after consuming pending backward bus in `@update_ff`.
- [o3/per_thread_fetch_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/per_thread_fetch_cl.py) — Added `cfg_initial_pc=0` param; reset uses `s._cfg_initial_pc` for `_state_pc` and `_next_pc`.
- [o3/o3_control_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/o3_control_cl.py) — Added `cfg_initial_pc=0` param, passes to CommitCL.
- [o3/commit_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/commit_cl.py) — Added `cfg_initial_pc=0` param; reset uses `s._cfg_initial_pc` for `_state_pc` and `_next_pc`. Also fixed: backward bus defaults changed from `free_rob_entries=0, rob_empty=False` to `free_rob_entries=ROBSize, rob_empty=True`.

### Integration findings (2026-07-15)

**Bugs found and fixed:**

1. **BAC stuck in Idle** — BAC's state machine requires `tick_req_ifc` every cycle. Per ADR 0004, `BACBackwardCtrlBus` should be derived from `BackwardCtrlBus` internally in FrontendCL, but this derivation was never implemented. **Fix**: Implemented ADR 0004 derivation in `_backward_ctrl_method`.

2. **CallerIfcCL `.rdy.method` was None** — `wire_handlers()` set `.method` on intercepted CallerIfcCL ports but not `.rdy.method`. The O3 pipeline calls `.rdy()` which calls `.rdy.method()` — was None → crash. **Fix**: Set `.rdy.method = lambda: True` for all intercepted ports.

3. **Fetch `_pending_bc` not cleared after consumption** — `@update_ff` consumed `_pending_bc_valid` but didn't set `_pending_bc = None`. The rdy lambda checks `not (_pending_bc_valid or _pending_bc is not None)`, so non-None `_pending_bc` kept rdy False forever. **Fix**: Added `s._pending_bc = None` after consumption.

4. **Commit backward bus defaults caused Rename block** — After reset, `_next_bc_free_rob_entries[tid]` defaulted to 0 (ROB full) and `_next_bc_rob_empty[tid]` defaulted to False (not empty). Rename saw 0 free ROB entries and blocked immediately. **Fix**: Changed defaults to `ROBSize` and `True` respectively.

**Current pipeline state** (hand-crafted 3-instruction ELF at 0x1000):
- ✅ BAC: Idle→Running, generates non-branch FT entries at correct PC
- ✅ Fetch: Idle→Running→FtqWait, fetches from I-Cache
- ✅ Decode: receives instructions, sends to Rename
- ✅ Rename: processes 1 instruction, inserts into ROB
- ✅ ROB: gets 1 entry at cycle ~7
- ❌ **Deadlock at Rename→IEW boundary**: The instruction in the ROB is never dispatched to IEW. IEW is completely empty. FTQ fills up, Fetch goes FtqWait, pipeline stalls. No execution, no commit.

**Remaining issues to debug:**
1. **Rename→IEW deadlock**: 1 instruction in ROB, IEW empty. Check: Dispatch reception of rename_to_iew bundle, Scoreboard signals, IQ wakeup/select, Physical register file readiness, WriteBack stall.
2. **No real riscv-tests**: Once the pipeline executes the 3-instruction program, test with `rv64ui-p-*` binaries (needs `riscv64-unknown-elf-gcc` or pre-built).

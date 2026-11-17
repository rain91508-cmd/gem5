# ADR 0011: Add CSRFileCL inside IEWCL

> **Status:** Implemented (2026-07-15)
> **Date:** 2026-07-15
> **Amended (2026-08-25):** the `misa` default below changed from
> `0x8000000000141129` (C=0) to `0x800000000014112D` (C=1) by
> Fetch_Block_Spec §2.5 **GRILL DECISION 3** (2026-08-13, commit
> `8ce8f595ad` — RVC-always-on, IALIGN=16). The model constant is
> `MISA_DEFAULT` in `csr_file_cl.py`. See
> `2026-08-13-plan-set-rv64mi-si-trap-privilege.md`.
> **Relationship:** Prerequisite for the O3CoreCL bare-metal testbench (see `o3_testbench/CONTEXT.md`). Pairs with ADR 0010 (Scoreboard inside IEW) - both move shared arch state into IEW. Supersedes the dangling `ReadOperandCL.csr_read` CallerIfcCL.

## Context

The PyMTL3 O3 currently has **no CSR file component**. The situation:

- **`ReadOperandCL.csr_read`** is a `CallerIfcCL(Type=int)` declared at [read_operand_cl.py:115](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/read_operand_cl.py) but **never wired anywhere**. Calling `s.csr_read.method(csr_num)` raises `TypeError: 'NoneType' object is not callable`.
- **`WriteBackCL.wb_csr_write`** is exposed at O3CoreCL boundary as `s.wb_csr_write = s.iew.wb_csr_write` — but the testbench would have to capture it externally and there's no read-back path.
- **`MaxMiscRegs = 2`** in params — far too small for real RISC-V (which has ~250 CSRs).
- **ROB entries** already carry `num_misc_dests`, `dest_misc_reg_idx[]`, `dest_misc_reg_val[]` arrays — the bookkeeping for MiscReg writeback exists, just no storage backing it.
- **Scoreboard** tracks MiscReg busy state (`cfg_num_misc = MaxMiscRegs`).

Any RISC-V program using CSR instructions (csrr, csrrw, csrrs, csrrc, vsetvl, ebreak, ecall, wfi, mret, sret) will crash the simulation. This blocks running real RISC-V ELF executables on the O3.

## Reference: gem5 C++ O3 CSR design

Investigation of `/home/cp/gem5/src/cpu/o3/` and `/home/cp/gem5/src/arch/riscv/`:

1. **State location**: `RiscvISA::miscRegFile` — a `std::vector<RegVal>` inside the per-thread `ISA` object. NOT in PhysRegFile. The ISA object lives in ThreadContext, accessed via `cpu->isa[tid]`.
2. **Read path**: `CPU::readMiscReg(misc_reg, tid)` → `isa[tid]->readMiscReg(misc_reg)`. Synchronous, called from `DynInst::execute()` at Execute time. Combinationally readable.
3. **Write path**: `CPU::setMiscReg(misc_reg, val, tid)` → `isa[tid]->setMiscReg(misc_reg, val)`. Called at Commit time (non-speculative).
4. **CSR count**: `MiscRegIndex` enum at [arch/riscv/regs/misc.hh:70](file:///home/cp/gem5/src/arch/riscv/regs/misc.hh) has ~250 entries (MISCREG_PRV, MISCREG_STATUS, MISCREG_MEPC, MISCREG_PMPCFG0..3, MISCREG_PMPADDR00..15, MISCREG_VSTART, MISCREG_VL, etc.).
5. **MiscReg = CSR**: gem5's "MiscReg" is RISC-V's "CSR" — same concept, different name. The PyMTL3 O3 already uses "MiscReg" terminology in ROB/Scoreboard.
6. **Non-speculative**: CSR ops are tagged `IsNonSpeculative` / `IsSerializeAfter` in `arch/riscv/insts/`. They block in IQ until reaching ROB head, then execute non-speculatively.

## Decision

**Add a new `CSRFileCL` component as a sub-block of `IEWCL`, as a peer of `PhysRegFileCL` and `ScoreboardCL`.** The component provides:

- **State**: per-thread CSR storage. `s._state_csr[tid]` is a `Dict[int, int]` (or `bytearray` of size `MaxMiscRegs * 8`), lazy-initialized. Default CSR values match RISC-V spec (e.g., `mhartid=0`, `misa=...`, `mstatus=...`).
- **`read(csr_num: int) -> int`** CalleeIfcCL: combinationally readable. Called by `ReadOperandCL.csr_read` at Execute time. Returns the current CSR value.
- **`write(csr_num: int, value: int)`** CalleeIfcCL: registered (1-cycle latency). Called by `WriteBackCL.wb_csr_write` at commit time. Updates CSR state on the next cycle.
- **`read_no_effect(csr_num) -> int`** method (Python, not CallerIfcCL): for testbench/debug inspection.

### Wiring (inside IEWCL)

```python
# After PhysRegFile and Scoreboard instantiation:
s.csr_file = CSRFileCL(cfg_max_threads=cfg_max_threads)

# Wire ReadOperandCL.csr_read (5 clusters) → CSRFile.read
s.ro_int.csr_read    //= s.csr_file.read
s.ro_float.csr_read  //= s.csr_file.read
s.ro_branch.csr_read //= s.csr_file.read
s.ro_vector.csr_read //= s.csr_file.read
s.ro_mem.csr_read    //= s.csr_file.read

# Wire WriteBackCL.wb_csr_write → CSRFile.write (internal)
s.write_back.wb_csr_write //= s.csr_file.write
```

### O3CoreCL external surface change

- `s.wb_csr_write` CallerIfcCL is **dropped** from O3CoreCL (was `s.wb_csr_write = s.iew.wb_csr_write`). CSR writes now terminate inside IEW.
- No new external ports added on O3CoreCL — CSR is purely internal.

### `MaxMiscRegs` parameter change

- `O3Params.MaxMiscRegs` is increased from `2` to `4096` (covers all RISC-V CSRs by CSR number range 0x000–0xFFF).
- Alternative: keep `MaxMiscRegs` small for the per-instruction `dest_misc_reg_idx[]` arrays (ROB, WriteBack bundle) but use a separate `MaxCSRNum = 4096` for the CSRFile's storage. Recommended — keeps per-instruction arrays compact while allowing full CSR address space.

### CSRFileCL component shape

```python
class CSRFileCL(Component):
    def construct(s, cfg_max_threads=P.MaxThreads, cfg_num_csrs=4096):
        s._cfg_max_threads = cfg_max_threads
        s._cfg_num_csrs = cfg_num_csrs
        # Per-thread CSR storage: dict for sparse, fallback to default values
        s._state_csr = [dict() for _ in range(cfg_max_threads)]
        # Default CSR values per RISC-V spec (misa, mhartid, etc.)
        s._default_csr = _init_default_csrs()

        def _read_method(csr_num):
            tid = 0  # XXX: how does ReadOperand know tid? See Open Questions
            if csr_num in s._state_csr[tid]:
                return s._state_csr[tid][csr_num]
            return s._default_csr.get(csr_num, 0)

        s.read = CalleeIfcCL(method=_read_method, rdy=lambda: True)

        # write is registered — buffer to pending, commit on next cycle
        s._pending_write = None

        def _write_method(csr_num, value):
            s._pending_write = (csr_num, value)

        s.write = CalleeIfcCL(method=_write_method, rdy=lambda: s._pending_write is None)

        @update_ff
        def up_csr_write():
            if s.reset:
                # Initialize defaults
                for tid in range(s._cfg_max_threads):
                    s._state_csr[tid] = dict(s._default_csr)
            else:
                if s._pending_write is not None:
                    csr_num, value = s._pending_write
                    s._state_csr[0][csr_num] = value  # XXX: tid
                    s._pending_write = None
```

## Rationale

- **CSRFileCL inside IEW** (not at O3Core): mirrors the C++ O3 design where MiscRegFile lives in the ISA, which is conceptually part of the execution core. Places CSR storage alongside PhysRegFile (values) and Scoreboard (busy bits) — the three together form the per-thread architectural state.
- **Combinational read, registered write**: matches C++ O3 where `readMiscReg` is a synchronous lookup but `setMiscReg` happens at commit. Read happens at Execute, write happens at Commit — natural pipeline ordering.
- **Per-thread dict (sparse) over flat array**: CSR space is 4096 entries but most are unused per program. Dict avoids 32 KiB per thread of zeroed storage. Lookup is O(1) amortized.
- **`MaxMiscRegs` stays small for per-instruction arrays**: each instruction writes at most 1-2 CSRs. Keeping `MaxMiscRegs=2` for ROB/WriteBack bundle arrays stays compact. CSRFile's storage uses separate `MaxCSRNum=4096`.
- **Defaults per RISC-V spec**: `mhartid=0`, `misa=0x800000000014112D` (RV64G + C, per GRILL DECISION 3 — see Status note above), `mstatus=0` (M-mode, interrupts disabled). Allows most bare-metal programs to start without explicit CSR setup.

## Consequences

- `O3CoreCL.wb_csr_write` external port is removed. Any external consumer (e.g., a future debugger) must use `csr_file.read_no_effect(csr_num)` via white-box access to `dut.iew.csr_file`.
- CSR-using RISC-V programs now run without crashes.
- `ReadOperandCL.csr_read` is no longer dangling — wired to `CSRFileCL.read`.
- Testbench (TbCL) doesn't need to handle CSR writes — they terminate inside O3.
- Future: trap handling (ebreak/ecall/mret) will need CSRFileCL to expose `mtvec`, `mepc`, `mcause` and a trap-entry mechanism. Out of scope for this ADR.

## Open Questions

1. **CSR read `tid` argument**: `ReadOperandCL.csr_read` is currently `CallerIfcCL(Type=int)` taking just `csr_num`. But CSR state is per-thread. Need either:
   - (a) Extend the interface to `CallerIfcCL(Type=Tuple[int, int])` taking `(tid, csr_num)`, or
   - (b) Have ReadOperandCL know its own tid (passed at construct time, since each RO cluster is per-thread?), or
   - (c) Assume MaxThreads=1 for now (matches bare-metal testbench use case).
   - **Resolution (2026-07-15, implemented)**: Option (a) chosen. `CSRFileCL.read(tid, csr_num) -> int` and `CSRFileCL.write(tid, csr_num, value)` both take `tid` as the first keyword argument. `ReadOperandBaseCL.csr_read` is `CallerIfcCL(Type=int)` (return type), called as `ro.csr_read(tid=0, csr_num=0x340)`. `WriteBackCL.wb_csr_write` call site at [write_back_cl.py:333](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/write_back_cl.py) extended from 2 args `(csr_num, value)` to 3 args `(tid, csr_num, value)`.

2. **Default CSR values**: Which CSRs need non-zero defaults? `misa`, `mhartid`, `mstatus`, `mtvec`, `mie`? Or all-zero (programs must explicitly init what they need)?
   - **Resolution (2026-07-15, implemented)**: `misa=0x800000000014112D` (RV64G + C; C bit per GRILL DECISION 3, 2026-08-13 — see Status note) is the only non-zero default. All others return 0. Implemented in [csr_file_cl.py:39](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/csr_file_cl.py) as `MISA_DEFAULT` constant, applied during reset in `up_csr_write` @update_ff block.

3. **CSR read fault handling**: If a program reads a non-existent CSR (e.g., `cycle` when not implemented), should it fault or return 0?
   - **Resolution (2026-07-15, implemented)**: Return 0. `CSRFileCL.read` uses `s._state_csr[tid].get(csr_num, 0)` - absent keys return 0. Real fault handling requires the trap mechanism (future work).

## Implementation Summary (2026-07-15)

Completed using strict TDD methodology. Files created/modified:

**Created:**
- [csr_file_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/csr_file_cl.py) - CSRFileCL component (107 LOC). Per-thread sparse dict storage, combinational `read(tid, csr_num) -> int`, registered `write(tid, csr_num, value)` with 1-cycle latency via `@update_ff`. Reset restores `misa` default.
- [o3-block-tests/CSRFile/](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/CSRFile/) - 11 unit tests across 5 test classes (construction, read, write, multi-thread, overwrite/reset).

**Modified:**
- [iew_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/iew_cl.py) - Instantiated `s.csr_file = CSRFileCL(cfg_max_threads=cfg_max_threads)` as peer of PhysRegFile + Scoreboard. Wired `s.write_back.wb_csr_write //= s.csr_file.write` (internal). Wired all 5 ReadOperand clusters' `csr_read //= s.csr_file.read`. Dropped external `s.wb_csr_write = s.write_back.wb_csr_write` alias.
- [o3_core_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/o3_core_cl.py) - Dropped `s.wb_csr_write = s.iew.wb_csr_write` alias. CSR writes now terminate inside IEW.
- [write_back_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/write_back_cl.py) - Extended `wb_csr_write` call from 2 args `(csr_num, value)` to 3 args `(tid, csr_num, value)`.
- [read_operand_base_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3/read_operand_base_cl.py) - Added `s.csr_read = CallerIfcCL(Type=int)` (was only on the deprecated `ReadOperandCL` base class, not on `ReadOperandBaseCL` used by the 5 cluster subclasses).
- [o3-block-tests/IEW/conftest.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/IEW/conftest.py) - Dropped stale `dut.wb_csr_write.method` mock (port no longer exists at IEW boundary).
- [o3-block-tests/IEW/test_iew_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/IEW/test_iew_cl.py) - Added 8 new tests (TestCSRFileIntegration: 3, TestCSRWiringWriteBack: 2, TestCSRWiringReadOperand: 3). Updated 3 existing CSR tests to use new 3-arg signature and spy on `dut.write_back.wb_csr_write.method` instead of removed `dut.wb_csr_write.method`.
- [o3-block-tests/WriteBack/test_write_back_cl.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/WriteBack/test_write_back_cl.py) - Updated 2 tests to expect 3-arg `(tid, csr_num, value)` signature.
- [o3-block-tests/WriteBack/conftest.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/WriteBack/conftest.py) - Updated mock signature to accept variable args.

**Test results:** All 1894 block-level tests pass (was 1888 before, +6 net: +11 CSRFile, +8 IEW CSR integration, -13 existing IEW/WriteBack CSR tests updated in place).

## Considered Options

1. **CSRFileCL inside IEW as peer of PhysRegFile** (accepted) — mirrors C++ O3 design, encapsulates arch state, makes CSR read available at Execute time.
2. **CSRFileCL at O3CoreCL level as peer of (former) Scoreboard** (rejected) — forces O3Core to know about CSR concerns, parallels the rejected "shared Scoreboard" pattern. CSR is execution-core state, belongs in IEW.
3. **Testbench provides CSR file externally** (rejected) — exposes `csr_read` CalleeIfcCL at O3CoreCL boundary. But CSR reads happen at Execute (every cycle potentially), and crossing the O3Core boundary per CSR read is wasteful. Also leaves O3 unable to run without a testbench.
4. **Silent drop CSR writes, leave csr_read dangling** (rejected) — blocks any CSR-using program. Unworkable for real RISC-V ELFs.
5. **Absorb CSR into PhysRegFile** (rejected) — PhysRegFile's role is integer/float register values indexed by PhysRegId. CSRs are a different address space (CSR number, not PhysRegId). Mixing them conflates two concepts.

## Implementation plan

1. Create `csr_file_cl.py` with `CSRFileCL` component (~150 LOC).
2. Add `MaxCSRNum = 4096` to `O3Params`.
3. Wire `CSRFileCL` into `IEWCL` (3 lines of //=, plus alias for `read` to handle 5 RO clusters — actually each RO cluster's `csr_read` needs its own //= to the same `s.csr_file.read` CalleeIfcCL, or we use a fanout pattern).
4. Remove `s.wb_csr_write = s.iew.wb_csr_write` from `O3CoreCL`.
5. Tests: `o3-block-tests/CSRFile/` — basic read/write, default values, multi-thread (deferred).
6. Verify existing IEW tests still pass (CSRFile is additive — no existing test uses CSR).


---

## Amendment (2026-11-17): mstatus reset seed under grill G1

The original seed decision above predates grill ruling **G1** (plan-set
`docs/superpowers/plans/2026-11-17-plan-set-dhry2-cosim.md`, user-approved
2026-11-17): the CSRFile reset seed of `_state_csr[0x300]` is now
**0xA00000000 (UXL=2, SXL=2, MPP=U)** — Spike parity per
`mstatus_csr_t::compute_mstatus_initial_value()` (U ext present ⇒ MPP=PRV_U) —
not the `0xA00001800` / MPP=M wording in the original decision text. Storage
legalization is `legalize_mstatus_storage` at the four 0x300/sstatus/trap/FUPool
sites. CI evidence: run 44041587852 flagged the stale
`test_write_sstatus_zero_preserves_uxl_sxl` expectation; fixed test-only in
gem5 `88414b44a5`.

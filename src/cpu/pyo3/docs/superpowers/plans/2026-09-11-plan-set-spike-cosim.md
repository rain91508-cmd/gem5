# Plan-Set: Spike Lockstep Co-Simulation for the O3 CL Model

Date: 2026-09-11
Session: cosim (grill-gate output — the authoritative input for implementers)
Owner decisions: user, grilled to consensus 2026-09-11. See
`docs/superpowers/o3_testbench/adr/0013-spike-lockstep-cosim.md`.

Goal: replace the post-hoc `tools/diag/diff_spike.py` text-diff with an **online
strict-lockstep checker**: for each architectural instruction the CL retires,
step Spike exactly one retired instruction and compare the resulting state
delta — registers, CSRs, memory stores, PC and encoding.

This is not a CL bug-debug plan-set; it is an infrastructure build. The
analyze → grill → implement split is kept, but "analyzers" are spike/TB
exploration agents and "implementers" build the binding / the CL readout / the
driver.

---

## 0. Cross-cutting decisions (grill outcomes — these are AUTHORIZED, do not revisit)

| # | Decision | Outcome |
|---|---|---|
| D1 | Coupling | **Strict lockstep, abort on first mismatch.** Spike is *driven* (one retired insn per CL commit), not free-run. |
| D2 | CL-side truth | **True self-checking.** The CL side of every compare is read from the CL's own committed state (PRF/ROB/CSR/SQ), never back-doored from Spike. |
| D3 | Physical memory | **Two independent memories.** Seed both from the ELF; compare the *store write sets*, not the images. |
| D4 | Binding | **pybind11 extension over the forked libriscv.** Gem5 already builds `pyo3_cpu.cc` with pybind11; reuse the headers (no pip install needed). |
| D5 | Spike fork | Modify the **fork `rain91508-cmd/riscv-isa-sim`**, branch off the gem5-pinned HEAD `90786228` (NOT fork-master, which is 108 commits ahead). |
| D6 | Bring-up | **`sim_t` with DTB ON + `--pc=<ELF entry>`.** Verified by measurement (see §1.3): gives Sv39 (`set_max_vaddr_bits(39)` comes from the DTS parse) *and* starts both models at `0x80000000` with no boot-ROM instructions. |
| D7 | Step primitive | **Drive `processor_t::step(1)` directly**, not `sim_t::step(1)`. Avoids the `yield_load_reservation()` + `devices->tick()` side effects at the `INTERLEAVE=5000` boundary. |
| D8 | Trap representation | **Composite event**: faulting insn (PC+encoding, assert NO dest/mem writes) → trap-CSR writes → PC redirect to `tvec`. |
| D9 | CSR scope | Compare **architectural CSRs** (trap + explicit CSR-instr writes), **exclude** `time/mcycle/minstret/cycle` and counters (CPI mismatch is unfixable). |
| D10 | v1 state scope | **int regs + FP regs + CSR + stores + PC/encoding.** FP compares **raw 64-bit** value and `fflags` as a *separate* architectural write (no NaN-box canonicalization). Vector out of scope. |
| D11 | NOP / 1:1 | **Absorb a Spike step only when it matches ADR-0012's real elimination predicate** (opClass ∈ {IntAlu,IntMult,IntDiv} ∧ num_dests==0 ∧ no fault ∧ ¬serialize_after ∧ ¬branch ∧ ¬return, incl. `c.addi/c.addiw/c.li/c.mv/c.add` rd=x0) — *not* merely "empty write set + fall-through" (the loose form also matches not-taken branches / load-to-x0, which the CL does NOT drop). Non-qualifying absorbed step = FAIL. **REVISED 2026-09-12 (user): tighten to ADR-0012 predicate; Task B's stricter form accepted.** |
| D12 | Serialize | `step_one()` **returns the next genuinely-retired instruction**, absorbing `PC_SERIALIZE_BEFORE` no-op steps internally. |
| D13 | Cosim placement | **External Python driver** wrapping `sim_tick()` (the `commit_log.py` pattern). No pymtl3 `@update_once`, no CL source change → cannot perturb scheduling. |
| D14 | Commit-record source | Driver **introspects ROB + PRF** (public `commit.get_*` accessors + `_state_rob_entries` / `prf.state_int/state_float`). Reuses the proven `commit_log.py` capture. |
| D15 | CL store record | The **TB dcache writeback stream** (`_dcache_store_pa_req_method`), collected into an ordered stream during the run. |
| D16 | Store pairing | **Both store streams collected during the run, diffed to a bounded skew window** (default 64 commits). Catches wrong-PA / wrong-data / duplicate / lost stores. |
| D17 | Store address space | **Extend Spike's `log_mem_write` to carry BOTH VA and PA** (`mmu.cc:414` currently logs only `original_addr`); compare **PA↔PA** against the CL's `phys_addr`. |
| D18 | Spike logging patch | The fork gains a **structured step-record API** (`step_one() -> StepRecord`) reading the existing `state.log_*` per-step buffers, **plus a fast-path memory-logging fix** so TLB-hit stores are logged (see §1.2 — today `mmu.h:151` writes `host_addr` and skips the push). |
| D19 | SC verdict (REVISED 2026-09-12) | **Three sources; default = Spike-NATURAL + compare.** Let Spike's own reservation decide the SC and compare its `rd` to the CL's (strongest — neither side forced). **Measured VIABLE**: `rv64ua-p-lrsc` agrees on all 1028 SCs incl. the 3 deliberate no-reservation/consumed-reservation fails, both reach pass. The `INTERLEAVE=5000` spurious-fail source is structurally absent (D7 steps `processor_t` directly). Fallbacks: `cl` = back-annotate the CL's verdict into Spike (equivalent since CL rd IS the verdict); `tb` = future multicore snoop-injection. The original "always-pass" default was measured HARMFUL (desyncs lrsc at commit 88). Binding channel: `set_sc_verdict(-1 off / 0 fail / 1 pass, one-shot)`. |
| D20 | ISA scope | **v1 restricted to Spike-supported ISA**: `rv64gc` (+ zicsr/zifencei, i.e. `--isa=rv64gc` covers ui/um/uc/ua/uf/ud). Bitmanip (`zbb/zba/zbs/zicond`) via the Spike `--isa` string if enabled. **Custom `Ziccid` is excluded** — Spike has no implementation; those tests are not co-simmed in v1. |
| D21 | Enable/disable | **Runtime opt-in flag** (env `PYO3_COSIM=1` + driver arg); default OFF so the CL regression is byte-identical to today. |
| D22 | v1 bar | **A lens, not a CI gate.** "Works" = green (zero mismatch, absorbed-NOP stream excepted) on a named `-p-` seed set (start: `rv64ui-p-add`, `-and`, `-rvc`, `-fmadd`, `-lrsc`). Mismatches elsewhere are findings to triage. |

---

## 1. Verified facts from this session's exploration (implementers: do not re-derive)

### 1.1 Spike already keeps the per-instruction write set
`state_t` (`riscv/processor.h:212`) holds `log_reg_write` (`map<reg_t,freg_t>`,
key = `(num<<4)|type`, type 0=int/1=fp/2=vec/4=CSR), `log_mem_read`,
`log_mem_write` (`vector<tuple<reg_t,uint64_t,uint8_t>>`). `commit_log_reset()`
clears them at the start of `execute_insn_logged()` (`riscv/execute.cc:172`) and
the printer consumes them immediately. **So D18 is mostly plumbing**: read those
maps at the clear-point instead of printing.

- CSR writes ARE logged (`csrs.cc:69`) — v1 can compare them (D9).
- FP writes ARE logged — raw 64-bit, matches D10.
- `log_mem_read` pushes `(vaddr, 0, len)` — the **value is never recorded**; so
  load correctness is proven only via the destination-register write (D2/D10).

### 1.2 Fast-path memory logging gap (needs the D18 patch)
`mmu_t::store()` / `load()` fast path (`riscv/mmu.h:151,111`) writes
`*(target_endian*)host_addr` directly when `aligned && tlb_hit`, and
`MMU_OBSERVE_STORE/LOAD` are empty by default (`mmu.h:33-38`). The ONLY pusher
of `log_mem_write/read` is the slow path (`mmu.cc:414,321`). **I measured a small
test (`rv64ui-p-sd`) and every store was logged, so I did not prove a miss
empirically — but the code path can skip it.** Implementers must:
(a) instrument a store-heavy Spike run to confirm whether TLB-hit stores are
missed, and (b) if so, log the fast path (wire `MMU_OBSERVE_*` to the log
vectors) — this is the same edit as D18's logging fix and D17's PA capture.
Do NOT assume "--log-commits output is already complete"; the text log and the
in-memory log share this same code path.

### 1.3 Bring-up mode was measured, not assumed
- `spike --disable-dtb --pc=0x80000000`: starts at the ELF entry, but
  **`set_max_vaddr_bits` stays 0** (it's set only in the DTS-parse block past the
  `if(!dtb_enabled) return` at `sim.cc:102`). So `-v-` Sv39 tests hit
  `unsupported satp mode`. Confirmed: `rv64uziccid-v-ziccid` dies instantly.
- `spike --pc=0x80000000` (DTB ON, D6): **verified working** for `-p-`
  (`rv64ui-p-add`, starts at `0x80000000`, exits 0) AND `-v-` (`ziccid-v` runs
  183K+ insns to its terminal spin; `fmadd-v` traces FP writes `f10 0x3ff0...`).
  Boot ROM at `0x1000` is *not executed* because `--pc` overrides `state.pc`
  (`sim.cc:113`, `sim.cc:294`).
- Consequence of D6: the binding constructs a real `sim_t` (needs `dtc` at build
  and runtime — both present; `dtc` is `/usr/bin/dtc`), and the fork must set the
  **same** ISA/`start_pc` the CL uses, per test class. Any Spike machine-config
  (paging, PMP, extensions) that doesn't match the CL is a divergence source —
  treat it as a permanent obligation, not a one-time fix.

### 1.4 The CL side already exposes most of what D14 needs
- `rob_cl.py` `ROBEntry`: `pc`, `inst_word`, `num_dests`, `flat_dest_reg[]`,
  `phys_dest_reg[]`, `is_store`, `fault`, `trap_updates`, `dest_fflags_val`,
  `is_store_conditional`, `is_lr`, `is_atomic`.
- `phys_reg_file_cl.py`: `state_int`, `state_float[idx]`, `state_vec[...]`;
  reg-class constants `REG_CLASS_INT=0/FLOAT=1/VEC=2/VEC_ELEM=3`
  (`interfaces/types.py:38`).
- `commit_cl.py`: per-thread `_state_last_committed_seqnum` is the retire
  detector; commit is **1 instruction/cycle** on the retire path
  (`rob_retire_count=1` at 1328/1427/1820); the only `count=commit_width` site
  (1367) is a squashed-only drain that does NOT advance last-committed.
- `csr_file_cl.py`: `_state_csr[tid]` is the committed CSR dict — the CSR
  readout for D9 exists (unlike memory/FP which the driver reads elsewhere).
- `sq_store_cl.py`: `state_reservation_valid/addr`, `entry["sc_failed"]`,
  `set_reservation`/`clear_reservation` ports — the **SC verdict source for
  D19**, and the store-data source for D15 (via the TB writeback, not SQ).

### 1.5 Interface record fields present/absent (drives D14/D15 work)
- `StoreToDCacheReq` (`interfaces/lsq_dcache_ifc.py`): `phys_addr, size, data,
  cbo_type, idx, is_frag1`. **No `pc`, no `seqnum`** — so a CL store cannot be
  attributed to an instruction from the writeback record alone. D16's
  skew-window stream-diff exists precisely to avoid needing that tag; if the
  implementer finds it unworkable, *that* is when a PC/seqnum tag is added to the
  dcache request (report as a plan gap, it touches the LSQ↔D$ interface + spec).
- CBO.ZERO is a store-port write of 64 zero bytes (`o3_core_bare_metal_tb_cl.py:339`);
  cbo.inval/clean/flush are writeback no-ops — the store stream must model these
  specially or they read as phantom/missing stores.

### 1.6 Termination & pass/fail (drives the driver's stop logic)
- CL halts on the magic store to `exit_addr` (`_dcache_process`, sets
  `s.halted`/`s.exit_code`); the store is *suppressed* (not written to `s.pages`).
- Spike `-p-`: HTIF polls `tohost` (`htif.cc:293`), exit code `>>1`; `-v-`:
  `RVTEST_PASS = li a0,1; scall` (`env/v/riscv_test.h:50`).
- **D-termination (grill):** CL drives the stop; after `s.halted` the driver steps
  Spike up to N more insns and asserts it reaches the same end (tohost store /
  scall exit) within the bound; else FAIL "CL terminated early / spurious exit".
- Address normalization: CL `_norm_addr` masks PA to `& 0xFFFFFFFF` (TB:576);
  Spike uses full 64-bit. The compare must apply the same width to both. The CL
  treats `tohost=1` as pass, TB treats `exit_code==0` as pass (trace guide §6).

### 1.7 pybind11 availability
`python3 -c "import pybind11"` fails at top level, but the **gem5 build vendors
pybind11 and compiles `pyo3_cpu.cc` with it** (`pyo3_cpu.hh:12`). Implementers
locate those headers (via `gem5`'s build or `python3 -m pybind11` inside the
gem5 venv) rather than assuming a pip install.

### 1.8 Sub-agent copy caveat
`tools/make_pymtl3_copy.sh` copies `pymtl3/` only. The Spike fork/.so is
**shared, not copied** — a Spike source edit by an implementer affects every
parallel agent. Only ONE agent may edit the fork/.so at a time (serialize the
binding task); CL-side readout work in copies is unaffected.

---

## 2. Work breakdown (one task per implementer; names stamp the copy dir)

### Task A — `sa-spike-cosim-api` (SERIALIZED, edits the Spike fork + .so)
Build the D18/D17/D12/D7 changes in the fork and a pybind11 module.
- New `riscv/cosim.{h,cc}` (or extend the fork): `StepRecord` struct =
  `{pc, insn_bits, insn_len, priv, list<regwrite{type,num,val}>, list<memwrite
  {va,pa,size,data}>, list<memread{va,pa,size}>, retired_bool, trapped,
  cause, tval, ...}`.
- `processor_t::cosim_step_one()`: loop `step(1)` internally, absorb
  `PC_SERIALIZE_BEFORE` no-ops (D12), and *only* return when one architectural
  instruction retired; capture the write sets from the per-step log buffers at
  the reset point (D18), including the fast-path logging fix (§1.2) and PA
  capture (D17).
- SC injection hook (D19): a `set_sc_verdict(bool)` the binding calls before the
  SC's step so Spike's `store_conditional` follows the TB-supplied verdict.
- pybind11 wrapper exposing `Cosim(isa, elf, start_pc, priv)`, `.step_one()`,
  `.read_mem(pa,size)`, `.halted/exit_code()`, `.mem_image_digest()`.
- Build integration: extend the existing spike build (`riscv/Makefile.am` /
  `libriscv`) so the fork's `libriscv` gains these symbols, and a `setup`-style
  build of the `.so` reusing gem5's vendored pybind11 headers (§1.7).
- Validate with a **Spike self-check** first: drive `cosim_step_one` and diff its
  own structured records against the existing `--log-commits` text stream on
  `rv64ui-p-add` — this proves the log capture is complete BEFORE any CL coupling
  (this is D22-milestone-1's plumbing proof, and closes §1.2's open question).
- Report: fork diff summary (files, not line-level), the `.so` import path, and
  whether fast-path stores were missing.

### Task B — `sa-cosim-driver` (the external driver, D13/D14/D21/D22)
`tools/cosim/cosim.py` (+ `run_cosim.py` CLI): constructs the TB exactly like
`commit_log.py`, constructs `Cosim` (Task A), owns the `sim_tick()` loop, applies
the D1/D11/D12/D16/D-termination rules, default-off via D21. This is the largest
single task and the one where the comparison semantics live. Depends on A's
`StepRecord` shape and on C's readout.

### Task C — `sa-cosim-cl-readout` (pure reads, no model change)
The functions that pull (registers / FP / CSR / trap-updates / store-writeback
stream) out of the CL after each commit, in the exact units/widths the compare
needs (§1.6 `_norm_addr`, reg-class numbering §1.4, CBO/SC stream rules §1.5).
Keeps all private-state knowledge in ONE module so it survives ROB-layout
changes. No CL source edits (D13/D14).

### Dependency / merge order
A blocks B (needs `StepRecord`); C is parallel with A (pure reads against
today's canonical). B integrates last, after A merges to the fork and C merges to
canonical. Only Task A touches the shared Spike tree → serialized per §1.8.

---

## 3. Spec-gap / risk flags carried into implementation (grill these if hit)

1. **§1.2 fast-path store logging** — unresolved by measurement; Task A closes it.
   If stock `--log-commits` (and the shared in-memory log) under-logs TLB-hit
   stores, that is a *Spike* correctness gap the fork must fix, not a CL bug.
2. **D16 store-stream alignment vs split/CBO/AMO** — a split store is 2
   writeback records for 1 instruction; Spike's `log_mem_write` also fragments to
   ≤8 bytes (`mmu.cc:413`). The window-diff must normalize fragment→store
   grouping on both sides or it false-mismatches on every unaligned store.
3. **D19 SC is a genuine input channel** — first time the TB injects state INTO
   Spike. If the multi-core snoop model ever needs more than a pass/fail bit
   (e.g. *which* event cleared the reservation), the binding API grows. v1: single
   bit, single-core always-pass.
4. **`--isa` parity is per-test-class** (D6/D20) — a Spike/CL machine-config
   mismatch (paging, PMP, extension) presents as a divergence and must be triaged
   as *config*, not *model*. Keep an explicit config table.
5. **Vector (out of v1)** — when added, `log_reg_write` type-2 stores VLEN-wide
   values; the CL's `state_vec`/`state_vecelem` split (128 vs 64-bit,
   `params.py:192`) needs its own reconciliation, and Spike's element/vl logging
   is not a scalar. Do not bolt it onto D10.
6. **Perf** — every commit does a pybind11 `step_one()` + set compare over
   (regs ∪ CSRs ∪ stores). The CL is already ~2.3x-slow post-ADR-0023; Task B
   must measure cosim overhead per 1K commits and keep D21 default-off so the
   regression never pays it.

# Generating Instruction Traces with Spike

This guide shows how to build the Spike RISC-V ISA simulator
(`riscv-isa-sim`) and use it to run a `riscv-tests` binary and produce an
instruction trace. It is meant for agents/automation that need a golden
reference trace to compare against the `O3CoreBareMetalTbCL` testbench.

All paths are relative to `src/cpu/pyo3/`.

---

## 1. Prerequisites

Spike needs a `dtc` (device-tree-compiler) binary **on PATH at configure
time** (configure hard-fails without it) and again at **runtime** to build the
device tree blob.

- `g++`, `make`, `git`, `flex`, `bison`, `pkg-config` — required to build
  Spike and `dtc`.
- `boost` dev headers/libs — required by Spike.
- `dtc` — **not** installed system-wide here (no sudo). Build it locally
  (Section 2).

The `riscv-tests` submodule and its built ELFs are assumed to already exist
(see `riscv-tests-build-and-run.md`). The test used below:

```
riscv-tests/isa/rv64ui-p-add
```

---

## 2. Build `dtc` locally

Spike execs `dtc` at runtime, and its `configure` script checks for `dtc` and
errors out if missing. Build a static-ish local copy:

```bash
cd src/cpu/pyo3
mkdir -p spike-deps && cd spike-deps
git clone --depth 1 https://github.com/dgibson/dtc dtc-src
cd dtc-src
make NO_YAML=1 NO_PYTHON=1 -j"$(nproc)"
# dtc binary is now at spike-deps/dtc-src/dtc
```

Keep the `spike-deps/dtc-src` directory: it must stay on `PATH` for both the
Spike build and every Spike invocation.

---

## 3. Add the Spike submodule and build

```bash
cd src/cpu/pyo3
# add submodule (only needed once)
git submodule add https://github.com/riscv-software-src/riscv-isa-sim riscv-isa-sim

# build out-of-tree, with dtc on PATH
export PATH="$PWD/spike-deps/dtc-src:$PATH"
rm -rf spike-build spike-install
mkdir -p spike-build spike-install
cd spike-build
../riscv-isa-sim/configure --prefix="$PWD/../spike-install"
make -j"$(nproc)"
make install
```

Resulting binaries:

```
spike-install/bin/spike        # the simulator
spike-install/bin/spike-dasm   # disassembler helper
```

---

## 4. Run a test and generate a trace

**Important:** do **NOT** pass `--disable-dtb`. Spike boots via a ROM at
`0x1000` that reads the ELF entry point from the device tree. Without a DTB the
boot ROM has no entry to jump to, PC falls to `0x0`, and Spike loops forever on
`trap_instruction_access_fault` (it appears "stuck"). Since `dtc` is on PATH,
let Spike generate the DTB normally — just omit `--disable-dtb`.

```bash
cd src/cpu/pyo3
export PATH="$PWD/spike-deps/dtc-src:$PATH"
mkdir -p spike-traces

spike-install/bin/spike \
  --isa=rv64gc \
  -l --log-commits \
  --log=spike-traces/rv64ui-p-add.trace \
  riscv-tests/isa/rv64ui-p-add
```

- `--isa=rv64gc` — RV64 with G/C extensions (what `rv64ui-p-*` targets).
  ISA-string selection per test family:
  - `rv64gc` — the `*-p-*` / `*-v-*` riscv-tests families (bare and Sv39).
  - `rv64gch` — the `hypervisor-p-*` two-stage tests (H extension).
  - `rv64gch_svadu` — the `hypervisor-svadu-*` tests. The `_svadu` suffix is
    REQUIRED: Spike gates the `menvcfg`/`henvcfg` ADUE bits on the Svadu
    extension (`riscv/csr_init.cc`, `EXT_SVADU`), and without it the A/D
    hardware-update path is dead — the gold then silently diverges from the
    test's expectation (early guest fault, `mtinst` 0x3000 instead of the
    store pseudoinstruction 0x3020). Generate the svadu gold with
    `--isa=rv64gch_svadu`.
- `-l --log-commits` — emit a commit log (one line per retired instruction).
- `--log=<file>` — write the trace to the file instead of stdout.
- `riscv-tests/isa/rv64ui-p-add` — the bare-metal ELF (note: no `.elf`
  extension on the built artifact).

A correct run exits `0` quickly (a few seconds) and the trace ends at the
magic-store `write_tohost`:

```
core   0: 0x0000000080000040 (0xfc3f2223) sw   gp, -60(t5)
core   0: 3 0x0000000080000040 (0xfc3f2223) mem 0x0000000080001000 0x00000001
```

---

## 5. Trace format notes

- Boot sequence: `0x1000` ROM → reads entry from DTB → `jr` to `0x80000000`
  (`.text.init`).
- Each traced instruction shows: `pc (encoding) mnemonic operands`, and for
  register/memory effects a `3` line with `xN value` / `mem addr value`.
- Tests signal end-of-test by writing to `0x80001000` (`tohost`). See
  `riscv-tests/env/p/link.ld` (`.tohost` lands at `0x80001000` after a 4 KiB
  `.text.init` alignment) and `riscv_test.h` (`write_tohost`).

## 6. Pass/fail encoding (compare against the testbench carefully)

`riscv-tests` use the Spike/HTIF convention:

- **pass** → `tohost == 1`
- **fail** → `tohost == (failnum << 1) | 1` (an odd value)

This is the **inverse** of the bare-metal testbench convention
(`O3CoreBareMetalTbCL` treats `exit_code == 0` as pass, non-zero as fail).
When comparing a Spike trace to a `run_elf()` run, translate:
`tohost == 1 ⇒ pass`, otherwise `fail`.

---

## Windows / WSL note

On a Windows host, Spike and its toolchain (`dtc`, `g++`, `make`) run in
**WSL**, not native Windows. The repo is shared between the two via the
filesystem: it is `z:\home\cp\gem5` from Windows and `/home/cp/gem5` from
WSL — same files, two views.

- Run all Spike build and trace commands in a **WSL shell** using the
  Linux path (`/home/cp/gem5/...`).
- The generated trace (`spike-traces/<name>.trace`) is then readable
  from both Windows and WSL without copying.
- The CL model itself runs in native Windows Python — no WSL needed for
  that side of the cross-reference.

---

## Quick reference (run in WSL on Windows)

```bash
cd /home/cp/gem5/src/cpu/pyo3
export PATH="$PWD/spike-deps/dtc-src:$PATH"

# build (one-time)
mkdir -p spike-build spike-install
cd spike-build
../riscv-isa-sim/configure --prefix="$PWD/../spike-install"
make -j"$(nproc)" && make install
cd ..

# trace any isa test
spike-install/bin/spike --isa=rv64gc -l --log-commits \
  --log=spike-traces/<name>.trace riscv-tests/isa/<name>
```

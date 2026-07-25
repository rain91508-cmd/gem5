# Building & Running riscv-tests on the O3CoreCL Bare-Metal Testbench

> **Date:** 2026-07-15
> **Scope:** `src/cpu/pyo3/build_riscv_tests.sh` + the `riscv-tests` git submodule, and how to feed the compiled ELF binaries into `O3CoreBareMetalTbCL` (ADR 0012).

This document explains how to (1) build the official RISC-V architectural test
suite (`riscv-tests`) with a bare-metal cross-toolchain, and (2) run the resulting
ELF binaries through the O3CoreCL bare-metal testbench using `run_elf()`.

## 1. Layout

| Path | What it is |
|------|------------|
| `src/cpu/pyo3/riscv-tests` | The `riscv-tests` git **submodule** (`riscv-software-src/riscv-tests`). Cloned at `heads/master`. |
| `src/cpu/pyo3/riscv-tests/env` | Nested submodule (`riscv-test-env`) — provides `riscv_test.h`, link scripts, etc. Auto-initialised by the script. |
| `src/cpu/pyo3/build_riscv_tests.sh` | Automation script: download toolchain + compile all tests. |
| `src/cpu/pyo3/toolchain/` | Extracted cross-toolchain (created at build time). **Large — not committed.** |
| `src/cpu/pyo3/toolchain_dist/` | Downloaded `.tar.xz` tarballs (created at build time). **Large — not committed.** |
| `src/cpu/pyo3/toolchain/riscv-tests-install` | `make install` output (isa/benchmarks/mt ELFs). |

The testbench consumers live under `pymtl3/`:

- `pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py` — `O3CoreBareMetalTbCL` + `run_elf()`.
- `pymtl3/o3-block-tests/Testbench/` — pytest suite (hand-crafted ELFs; no cross-compiler needed).

## 2. Prerequisites

- `curl`, `jq`, `tar`, `xz`, `git`, `make`, `gcc`, `python3` on `PATH`.
- Network access to `api.github.com` and `github.com` (for the toolchain release + submodule).
- `git submodule` already registered. If `riscv-tests` is empty, initialise it:

  ```bash
  cd src/cpu/pyo3
  git submodule update --init --recursive
  ```

## 3. Building the tests

The script downloads the **latest prebuilt** `riscv-collab/riscv-gnu-toolchain`
release for Linux and compiles every test in `riscv-tests`. It is **idempotent**:
a usable toolchain already under `toolchain/` is reused, so subsequent runs skip
the ~530 MB download.

### 3.1 Toolchain selection (bare-metal correctness)

`riscv-tests` is a **bare-metal** test suite. It must be compiled with the
**newlib ("elf")** toolchain, **not** the Linux `glibc` toolchain (which links
against an OS that the testbench does not provide).

The script enforces this:

- Default `TOOLCHAIN_LIBC=elf` (newlib).
- If you set `TOOLCHAIN_LIBC=glibc|musl|uclibc-ng`, the script **warns and
  overrides it to `elf`** rather than producing a binary that can't run on the
  bare-metal testbench.
- `TOOLCHAIN_ARCH` is restricted to `riscv64` / `riscv32`.

### 3.2 Basic usage

```bash
cd src/cpu/pyo3
bash build_riscv_tests.sh                 # download + build rv64 (isa + benchmarks + mt)
```

What happens:

1. Query GitHub API for the latest release, download `<arch>-<libc>-ubuntu-<ver>-<kind>.tar.xz`
   (e.g. `riscv64-elf-ubuntu-24.04-gcc.tar.xz`) into `toolchain_dist/`.
2. Extract into `toolchain/`, auto-detect the root, set `RISCV` + `PATH`.
   Create `riscv64-unknown-elf-*` canonical symlinks if the prebuilt uses a
   different prefix (the `isa`/`mt` Makefiles hard-code that prefix).
3. Initialise `riscv-tests/env` (the `riscv-test-env` submodule — required for
   `riscv_test.h`).
4. Configure riscv-tests (`--with-xlen`) and run `make` (builds `isa` +
   `benchmarks`) plus `make -C mt`.
5. Optionally `make install` into `toolchain/riscv-tests-install`.

### 3.3 Common variations

```bash
SKIP_DUMP=1 bash build_riscv_tests.sh     # skip .dump generation (faster)
ALL_XLEN=1  bash build_riscv_tests.sh     # build both rv32 and rv64
XLEN=32    bash build_riscv_tests.sh      # build only rv32
BUILD_MT=0 bash build_riscv_tests.sh      # skip multi-threaded tests
bash build_riscv_tests.sh --clean         # remove built artifacts (isa/benchmarks/mt) + install dir
bash build_riscv_tests.sh --no-toolchain  # assume RISCV is already set in env; only build tests
bash build_riscv_tests.sh --force-download # re-download + re-extract even if cached
bash build_riscv_tests.sh --no-download   # use an already-extracted toolchain under toolchain/
```

### 3.4 Environment overrides

| Variable | Default | Meaning |
|----------|---------|---------|
| `TOOLCHAIN_ARCH` | `riscv64` | `riscv64` \| `riscv32`. |
| `TOOLCHAIN_LIBC` | `elf` | Bare-metal (newlib). `glibc`/`musl`/`uclibc-ng` auto-overridden to `elf`. |
| `UBUNTU_VER` | `24.04` | `22.04` \| `24.04` (release asset distro tag). |
| `TOOLCHAIN_KIND` | `gcc` | `gcc` \| `llvm`. |
| `XLEN` | `64` | Primary XLEN to build. |
| `ALL_XLEN` | `0` | `1` ⇒ also build the other XLEN. |
| `BUILD_MT` | `1` | Build the `mt` (multi-threaded) tests. |
| `DO_INSTALL` | `1` | Run `make install` to collect artifacts. |
| `SKIP_DUMP` | `0` | `1` ⇒ skip `.dump` generation. |
| `JOBS` | `nproc` | Parallel build jobs. |
| `RISCV_TESTS_DIR` | `riscv-tests` | Override submodule location. |
| `TOOLCHAIN_DIR` | `toolchain` | Override toolchain extract dir. |
| `DIST_DIR` | `toolchain_dist` | Override download dir. |
| `INSTALL_DIR` | `toolchain/riscv-tests-install` | Override install dir. |
| `GITHUB_API_TOKEN` | (empty) | Set if GitHub API rate-limits anonymous requests. |

### 3.5 Output artifacts

After a successful run:

- **ISA tests**: `riscv-tests/isa/<test>` (e.g. `rv64ui-p-add`) — one ELF per case.
  No `.elf` extension; they are raw ELF executables.
- **Benchmarks**: `riscv-tests/benchmarks/<bench>`.
- **MT tests**: `riscv-tests/mt/<test>` (partial — see Known issues).
- **Installed**: `toolchain/riscv-tests-install/share/riscv-tests/{isa,benchmarks,mt}/`.

Verified counts (2026-07-15, GCC 16.1.0): ~755 ISA binaries + 37 benchmarks built.

### 3.6 Known issues

- **`mt` does not fully build with GCC ≥ 14.** `riscv-tests/mt` is a separately
  maintained Berkeley VLSI flow not built by the top-level `make`. Newer GCC
  turns a `barrier()` API mismatch / `-Wint-conversion` into a hard error, so only
  a subset of `mt` compiles. This is a **pre-existing source issue** in
  `riscv-tests`, unrelated to toolchain selection. The script warns and continues;
  `isa` + `benchmarks` are the canonical tests and build cleanly.
- **Workspace hygiene:** `toolchain/` and `toolchain_dist/` are large and not
  gitignored. Add a `.gitignore` (or `git update-index --assume-unchanged`) if you
  want to keep them out of the repo.

## 4. Running the ELFs on the bare-metal testbench

`O3CoreBareMetalTbCL` loads a RISC-V ELF into paged sparse memory, runs it through
O3CoreCL, and halts when the program stores its exit code to a magic address.

### 4.1 The `run_elf()` API

```python
def run_elf(elf_path,
            exit_addr=0x80001000,   # magic store exit address
            max_cycles=1_000_000,   # safety limit (raises TimeoutError)
            mem_latency=0,          # D-Cache / memory latency (cycles)
            tlb_latency=0,          # identity-TLB latency (cycles)
            max_threads=1,          # hart count
            **kwargs) -> int:       # returns exit code (0 = pass)
```

The harness mimics QEMU/Renode bare-metal convention: the test program writes
its result to `exit_addr` via a normal store; the testbench captures the value,
suppresses the store, and halts. Pass ⇒ exit code `0`; fail ⇒ non-zero.

### 4.2 Minimal example

```bash
# After a successful build, pick an ISA test ELF:
ELF=src/cpu/pyo3/riscv-tests/isa/rv64ui-p-add
```

```python
from o3_testbench.o3_core_bare_metal_tb_cl import run_elf

exit_code = run_elf(
    "src/cpu/pyo3/riscv-tests/isa/rv64ui-p-add",
    exit_addr=0x80001000,
    max_cycles=1_000_000,
)
print("exit code:", exit_code)   # 0 == pass
```

Lower-level control (used by the pytest suite) is available via the component
directly:

```python
from pymtl3 import DefaultPassGroup
from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL

dut = O3CoreBareMetalTbCL(exit_addr=0x80001000, max_cycles=1_000_000)
dut.apply(DefaultPassGroup())
dut.sim_reset()
dut.wire_handlers()      # wire testbench handlers to O3CoreCL ports
dut.load_elf(elf_path)   # load PT_LOAD segments into memory
dut.init_pc()            # white-box PC init (commit._state_pc, bac._next_bacPC)
# ... tick loop driving bac.tick_req_ifc + sim_tick() ...  (see run_elf)
```

### 4.3 Integration test status

The `o3-block-tests/Testbench/` pytest suite validates the testbench with
hand-crafted ELFs (no cross-compiler required) and covers memory, TLB, I/D-Cache
responders, VA probe, ELF loading, and `run_elf()`.

**Real riscv-tests integration** (`rv64ui-p-*`) is the next step: once the O3
pipeline can execute a hand-crafted multi-instruction program end-to-end (a
Decode→Rename deadlock is currently being debugged, see ADR 0012 §Implementation
Summary), run `run_elf()` over the compiled `isa/` ELFs to validate the full
pipeline against the official architectural test suite.

## 5. Quick reference

```bash
# One-time submodule init
cd src/cpu/pyo3 && git submodule update --init --recursive

# Build (downloads bare-metal toolchain + compiles all isa/benchmarks/mt)
SKIP_DUMP=1 bash build_riscv_tests.sh

# Run an ISA test through the testbench
python3 -c "from o3_testbench.o3_core_bare_metal_tb_cl import run_elf; \
             print(run_elf('riscv-tests/isa/rv64ui-p-add'))"
```

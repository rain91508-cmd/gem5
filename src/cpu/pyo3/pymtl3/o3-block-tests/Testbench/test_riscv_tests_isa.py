"""Integration tests: run real riscv-tests ISA ELFs through O3CoreCL.

Spec reference: ADR 0012 §Integration: run riscv-tests ELF binaries.

These tests load precompiled RISC-V ISA test ELFs (built by
``src/cpu/pyo3/build_riscv_tests.sh``) and run them end-to-end on the
O3CoreCL bare-metal testbench.

riscv-tests HTIF/tohost protocol (see ``riscv-tests/env/p/riscv_test.h``):
  - Pass: ``tohost == 1`` (gp was set to 1 by RV_TEST_PASS).
  - Fail: ``tohost == TESTNUM`` where TESTNUM is the failing case number
    (an integer > 1, written via ``sw TESTNUM, tohost``).

The ``tohost`` symbol is laid out at ``0x80001000`` by
``riscv-tests/env/p/link.ld`` (after ``.text.init`` at ``0x80000000``).
The O3 testbench's magic-store exit detector intercepts stores to
``exit_addr=0x80001000`` and returns the stored data as ``exit_code``.
So for riscv-tests, ``exit_code == 1`` means PASS, anything else means
FAIL with that value being the failing TESTNUM.

Skip behavior:
  - If the riscv-tests submodule or compiled ELFs are missing, the
    parametrized cases are skipped (not failed).
  - Tests that time out are reported as failures (not silently skipped)
    so the underlying O3 pipeline bug is visible.

These tests are SLOW (each ELF runs thousands of cycles). They are
opt-in via the ``riscv_tests`` marker:

    pytest -m riscv_tests

Or run individually:

    pytest test_riscv_tests_isa.py::test_rv64ui_p_add
"""

import os
import sys

import pytest

# Ensure conftest is loaded for real pymtl3 setup.
sys.path.insert(0, os.path.dirname(__file__))

# PYO3_TB=cachehier selects the cache-hierarchy testbench (plan-set
# 2026-10-31 section 5.3); unset/anything else keeps the bare-metal TB, whose
# rows are byte-identical (gate row).
_TB_CACHEHIER = os.environ.get("PYO3_TB", "") == "cachehier"
if _TB_CACHEHIER:
    from o3_testbench.o3_core_cachehier_tb_cl import run_elf
else:
    from o3_testbench.o3_core_bare_metal_tb_cl import run_elf


# ---------------------------------------------------------------------------
# riscv-tests layout
# ---------------------------------------------------------------------------

# Default location (matches build_riscv_tests.sh output):
#   src/cpu/pyo3/riscv-tests/isa/<test-name>
# Allow override via env var RISCV_TESTS_ISA_DIR for CI flexibility.
_PYO3_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
DEFAULT_ISA_DIR = os.path.join(_PYO3_DIR, "..", "riscv-tests", "isa")
ISA_DIR = os.environ.get("RISCV_TESTS_ISA_DIR", DEFAULT_ISA_DIR)

# riscv-tests HTIF: tohost == 1 means PASS (per riscv_test.h RV_TEST_PASS
# which does `li gp, 1` before write_tohost).
TOHOST_PASS = 1

EXIT_ADDR = 0x80001000

# Default cycle budget. riscv-tests isa/* programs are small (tens of
# instructions) but the O3 pipeline may stall on corner cases. Generous
# budget to surface real bugs rather than artificial timeouts.
DEFAULT_MAX_CYCLES = 200_000

# F-42 (see docs/status.md and the F-42 record in
# docs/reviews/review_2026-09-19-adr47-v2-bac-bpu-specs.md): with `O3CoreCL`
# composing `FrontendV2`, EVERY ELF on the v2 core STALLS — `BPredUnitV2CL`
# never sets `ftq_is_branch=1`, so the head hist row is never released and
# `predict_ft` holds its TRUE-backpressure `hist_full` flag forever.  A stall
# is not a "maybe it needs more time" case: the core's last commit lands at
# #386 / ~2 000 cycles and `bacPC` then never moves, so a 200 000-cycle budget
# buys ~3 hours of suite across the 24 `rv64ui-p` parametrisations and exactly
# zero extra information.  These tests are EXPECTED to fail until F-42 is
# fixed; this cap only decides how long each honest failure takes.  It stays
# well above every passing test's runtime (the whole v1 suite finishes in
# ~2450 cycles per ELF) so it cannot mask a real regression.
F42_STALL_PROBE_CYCLES = 12_000

# The cache-hierarchy TB serves fetches through the real cache (line-fill
# latency + ITLB walks), so the same programs spend more cycles on real work;
# give PYO3_TB=cachehier a larger cap.  The default TB's budget is untouched.
RUN_MAX_CYCLES = 60_000 if _TB_CACHEHIER else F42_STALL_PROBE_CYCLES


def _elf_path(name):
    """Return absolute path to a riscv-tests ISA ELF, or None if missing."""
    p = os.path.join(ISA_DIR, name)
    return p if os.path.isfile(p) else None


def _skip_if_no_elf(name):
    """Pytest skip helper when the ELF is not built/available."""
    p = _elf_path(name)
    if p is None:
        pytest.skip(
            f"riscv-tests ELF '{name}' not found under {ISA_DIR}. "
            f"Run build_riscv_tests.sh to build it."
        )
    return p


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------
# Curated subset of rv64ui-p-* tests covering common instruction classes.
# Each entry: (elf_name, short_description).
# - Disabled (xfail) ones are known to hit O3 pipeline limitations.
# - As the O3 pipeline matures, move tests from xfail to pass.

# Sanity subset: integer arithmetic, branches, loads/stores.
# These exercise the core IEW path without exotic extensions.
_RV64UI_P_TESTS = [
    # Integer arithmetic
    ("rv64ui-p-add", "R-type addition"),
    ("rv64ui-p-addi", "I-type add immediate"),
    ("rv64ui-p-addiw", "IW-type add immediate"),
    ("rv64ui-p-addw", "R-type add word"),
    ("rv64ui-p-sub", "R-type subtraction"),
    ("rv64ui-p-subw", "R-type sub word"),
    ("rv64ui-p-and", "R-type AND"),
    ("rv64ui-p-andi", "I-type AND immediate"),
    ("rv64ui-p-or", "R-type OR"),
    ("rv64ui-p-ori", "I-type OR immediate"),
    ("rv64ui-p-xor", "R-type XOR"),
    ("rv64ui-p-xori", "I-type XOR immediate"),
    ("rv64ui-p-slt", "set less than"),
    ("rv64ui-p-slti", "set less than immediate"),
    ("rv64ui-p-sltu", "set less than unsigned"),
    ("rv64ui-p-sltiu", "set less than immediate unsigned"),
    # Shifts
    ("rv64ui-p-sll", "shift left logical"),
    ("rv64ui-p-slli", "shift left logical immediate"),
    ("rv64ui-p-sllw", "shift left logical word"),
    ("rv64ui-p-srl", "shift right logical"),
    ("rv64ui-p-srli", "shift right logical immediate"),
    ("rv64ui-p-srlw", "shift right logical word"),
    ("rv64ui-p-sra", "shift right arithmetic"),
    ("rv64ui-p-srai", "shift right arithmetic immediate"),
    ("rv64ui-p-sraw", "shift right arithmetic word"),
    # Upper immediate
    ("rv64ui-p-lui", "load upper immediate"),
    ("rv64ui-p-auipc", "add upper immediate to PC"),
    # Control flow
    ("rv64ui-p-beq", "branch equal"),
    ("rv64ui-p-bge", "branch greater equal"),
    ("rv64ui-p-bgeu", "branch greater equal unsigned"),
    ("rv64ui-p-blt", "branch less than"),
    ("rv64ui-p-bltu", "branch less than unsigned"),
    ("rv64ui-p-bne", "branch not equal"),
    ("rv64ui-p-jal", "jump and link"),
    ("rv64ui-p-jalr", "jump and link register"),
    # Loads
    ("rv64ui-p-lb", "load byte"),
    ("rv64ui-p-lbu", "load byte unsigned"),
    ("rv64ui-p-lh", "load half"),
    ("rv64ui-p-lhu", "load half unsigned"),
    ("rv64ui-p-lw", "load word"),
    ("rv64ui-p-lwu", "load word unsigned"),
    ("rv64ui-p-ld", "load double"),
    # Stores
    ("rv64ui-p-sb", "store byte"),
    ("rv64ui-p-sh", "store half"),
    ("rv64ui-p-sw", "store word"),
    ("rv64ui-p-sd", "store double"),
    # Misc
    ("rv64ui-p-fence_i", "instruction fence"),
]


def _pytest_param(elf_name, desc):
    """Build a pytest.param with a human-readable id."""
    return pytest.param(elf_name, id=f"{elf_name}:{desc}")


# All parametrized cases flattened into a list.
_ALL_PARAMS = [_pytest_param(n, d) for n, d in _RV64UI_P_TESTS]


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def riscv_tests_elf_dir():
    """Yield the ISA dir if it exists, else skip the test."""
    if not os.path.isdir(ISA_DIR):
        pytest.skip(
            f"riscv-tests dir not found: {ISA_DIR}. "
            f"Run build_riscv_tests.sh first."
        )
    return ISA_DIR


# ---------------------------------------------------------------------------
# Smoke test: one ELF, no parametrization (fast feedback)
# ---------------------------------------------------------------------------


def test_riscv_tests_smoke_add(riscv_tests_elf_dir):
    """Smoke test: run rv64ui-p-add end-to-end.

    This is the simplest riscv-tests ISA test. If it fails or times out,
    the O3 pipeline cannot yet execute riscv-tests binaries.
    """
    elf = _skip_if_no_elf("rv64ui-p-add")
    try:
        exit_code = run_elf(
            elf, exit_addr=EXIT_ADDR, max_cycles=RUN_MAX_CYCLES
        )
    except TimeoutError as e:
        pytest.fail(
            f"Timeout after {F42_STALL_PROBE_CYCLES} cycles — pipeline stall "
            f"(F-42: the v2 core livelocks on a permanently-full hist_buf; see "
            f"docs/status.md). {e}"
        )
    # riscv-tests: exit_code (from tohost) == 1 means PASS.
    assert exit_code == TOHOST_PASS, (
        f"rv64ui-p-add FAILED: tohost={exit_code} "
        f"(expected {TOHOST_PASS} for pass; >1 = failing TESTNUM)"
    )


# ---------------------------------------------------------------------------
# Parametrized suite: rv64ui-p-* (integer base ISA)
# ---------------------------------------------------------------------------


@pytest.mark.riscv_tests
@pytest.mark.parametrize("elf_name", _ALL_PARAMS)
def test_rv64ui_p(riscv_tests_elf_dir, elf_name):
    """Run a rv64ui-p-* ISA test and check tohost == 1 (PASS)."""
    elf = _skip_if_no_elf(elf_name)
    try:
        exit_code = run_elf(
            elf, exit_addr=EXIT_ADDR, max_cycles=RUN_MAX_CYCLES
        )
    except TimeoutError as e:
        pytest.fail(
            f"{elf_name}: timeout after {F42_STALL_PROBE_CYCLES} cycles — "
            f"pipeline stall. {e}"
        )
    assert exit_code == TOHOST_PASS, (
        f"{elf_name}: FAILED tohost={exit_code} "
        f"(expected {TOHOST_PASS} for pass; >1 = failing TESTNUM)"
    )


# ---------------------------------------------------------------------------
# Cache-maintenance: rv64uziccid-p-ziccid
# ---------------------------------------------------------------------------
# Q15 ruling (2026-11-01): NO Ziccid claim. rv64uziccid-p-ziccid demands the
# "Ziccid eventuality property" (store -> fetch visibility without fence.i);
# base RISC-V permits staleness there, so stale fetch is the CORRECT behavior
# for the real-cache TB. xfailed under PYO3_TB=cachehier only; the default TB
# serves fetches from live memory and keeps passing it.
ZICCID_MAX_CYCLES = 30_000  # measured 13,284 on the default TB


@pytest.mark.riscv_tests
@pytest.mark.xfail(
    condition=_TB_CACHEHIER,
    run=False,
    reason="no Ziccid claim — fence-less store→fetch visibility not provided; "
    "stale fetch is correct",
)
def test_rv64uziccid_p_ziccid(riscv_tests_elf_dir):
    """Run rv64uziccid-p-ziccid (cache-maintenance set)."""
    elf = _skip_if_no_elf("rv64uziccid-p-ziccid")
    try:
        exit_code = run_elf(
            elf, exit_addr=EXIT_ADDR, max_cycles=ZICCID_MAX_CYCLES
        )
    except TimeoutError as e:
        pytest.fail(
            f"rv64uziccid-p-ziccid: timeout after {ZICCID_MAX_CYCLES} cycles. {e}"
        )
    assert exit_code == TOHOST_PASS, (
        f"rv64uziccid-p-ziccid: FAILED tohost={exit_code} "
        f"(expected {TOHOST_PASS} for pass; >1 = failing TESTNUM)"
    )


# ---------------------------------------------------------------------------
# pytest hooks
# ---------------------------------------------------------------------------


def pytest_configure(config):
    """Register the `riscv_tests` marker."""
    config.addinivalue_line(
        "markers",
        "riscv_tests: mark test as a slow riscv-tests integration run",
    )

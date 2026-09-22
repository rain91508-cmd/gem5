"""Layer 0 — the v1/v2 parity harness: THE STANDING ACCEPTANCE GATE (plan D3/L0.4).

WHAT THIS IS
------------
Run ONE ELF on the landed v1 `O3CoreCL` and on the v2 core, dump each run's
commit log, and diff the VALUE STREAM (ground rule 7 — never raw cycles:
unmodified code flips cycle counts run-to-run with identical schedule hashes,
so a cycle-number diff is signal-free).  This is the only link between the v2
frontend and known-good behavior.

...AND WHY IT IS xfail AT L0
----------------------------
The v2 core does not exist yet (L3–L9 build it).  A test that CANNOT pass is
not allowed to be green, and it must not be deleted either — so it is
`xfail(strict=False)` with the reason spelled out below, and flips to
REQUIRED at L9 (plan §8/L9.3).

DO NOT "FIX" THIS TEST BY REMOVING THE V2 CORE.  Its failure at L0 is the
feature being absent, which is the correct RED.  If you are reading this at
L9, delete the `pytest.mark.xfail` decorator and make it pass.

V1-SIDE RECIPE (for L9)
-----------------------
`tools/run_o3_trace.py <elf> --no-ifc-trace --no-line-trace --seed N` runs
`O3CoreBareMetalTbCL` (which wraps v1 `O3CoreCL`) and writes
`<out>/<name>.commit.trace`.  The commit log is the Spike-compatible format:

    core 0: 0x<pc> seq=<seq>
    core 0: 0 <pc> x<n> 0x<val>  (<abi>=P<phys>)

The parity comparison must use the PC + architectural destination-value
stream (the second line class), NOT `seq=` and NOT the physical register id
`P<phys>` — both are allocation artifacts that legitimately differ between
two frontends.
"""

import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

_PYO3_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..")
)
_RUN_O3_TRACE = os.path.join(_PYO3_DIR, "tools", "run_o3_trace.py")
_PYTHON = sys.executable

# The parity ELF (plan D3/L0.4): one small rv64ui-p program.
PARITY_ELF = "rv64ui-p-add"
PARITY_MAX_CYCLES = 200_000

# A commit-log value line: "core 0: 0 0x<pc> x<n> 0x<val>  (<abi>=P<phys>)"
_VALUE_LINE_RE = re.compile(
    r"^core \d+: 0 0x([0-9a-fA-F]+) x(\d+) 0x([0-9a-fA-F]+)"
)


def _value_stream(commit_trace_text):
    """Extract the (pc, arch reg, value) stream — the parity yardstick.

    Physical register ids and seqnums are deliberately dropped: they are
    allocation artifacts of a particular frontend, not architectural state.
    """
    stream = []
    for line in commit_trace_text.splitlines():
        m = _VALUE_LINE_RE.match(line)
        if m is not None:
            stream.append((int(m.group(1), 16), int(m.group(2)), int(m.group(3), 16)))
    return stream


def _run_core(elf, out_dir, seed=1, pymtl3_copy=None):
    """Run `elf` on a core and return its commit-log text.

    `pymtl3_copy` selects the PyMTL3 tree (the v2 core lives in a copy at L9;
    v1 runs from canonical).  Recipe documented in the module docstring.
    """
    env = dict(os.environ)
    if pymtl3_copy is not None:
        env["PYO3_PYMTL3_COPY"] = pymtl3_copy
    os.makedirs(out_dir, exist_ok=True)
    proc = subprocess.run(
        [
            _PYTHON,
            _RUN_O3_TRACE,
            elf,
            "-o",
            out_dir,
            "--no-ifc-trace",
            "--no-line-trace",
            "--max-cycles",
            str(PARITY_MAX_CYCLES),
            "--seed",
            str(seed),
        ],
        cwd=os.path.dirname(_RUN_O3_TRACE),
        env=env,
        capture_output=True,
        text=True,
    )
    name = os.path.splitext(os.path.basename(elf))[0]
    commit_path = os.path.join(out_dir, f"{name}.commit.trace")
    if not os.path.isfile(commit_path):
        raise AssertionError(
            f"no commit trace produced for {elf}:\n"
            f"stdout:\n{proc.stdout[-2000:]}\nstderr:\n{proc.stderr[-2000:]}"
        )
    with open(commit_path) as f:
        return f.read()


def _v2_core_pymtl3_dir():
    """The PyMTL3 tree containing the v2 core.

    Canonical today (the v2 files land there); a copy dir is equally
    acceptable via PYO3_PYMTL3_COPY at run time.  Absent at L0 — this is the
    function that makes the L0 xfail reason concrete.
    """
    return None  # no v2 core exists yet (L3-L9 build it)


@pytest.mark.xfail(
    strict=False,
    reason=(
        "STANDING ACCEPTANCE GATE (plan D3/L0.4), not a normal test: the v2 "
        "core does not exist until L9. Fails at L0 for the correct reason "
        "(no v2 O3CoreCL). Flipped to REQUIRED at L9 — do NOT delete this "
        "test to make the suite green; remove the xfail instead."
    ),
)
def test_v1_v2_commit_value_stream_parity(tmp_path):
    elf = os.path.join(
        _PYO3_DIR, "riscv-tests", "isa", PARITY_ELF
    )
    if not os.path.isfile(elf):
        pytest.skip(f"parity ELF not built: {elf}")

    v1_text = _run_core(
        elf, os.path.join(str(tmp_path), "v1"), seed=1, pymtl3_copy=None
    )
    v1_stream = _value_stream(v1_text)
    assert v1_stream, "v1 run produced an empty value stream"

    v2_dir = _v2_core_pymtl3_dir()
    if v2_dir is None:
        raise AssertionError(
            "the v2 core does not exist yet — this gate cannot pass before L9 "
            "(see this module's docstring). This is the EXPECTED L0 failure."
        )

    v2_text = _run_core(
        elf, os.path.join(str(tmp_path), "v2"), seed=1, pymtl3_copy=v2_dir
    )
    v2_stream = _value_stream(v2_text)

    assert v2_stream == v1_stream, (
        f"v1/v2 commit value streams diverge: v1={len(v1_stream)} entries, "
        f"v2={len(v2_stream)} entries; first difference at index "
        f"{next((i for i, (a, b) in enumerate(zip(v1_stream, v2_stream)) if a != b), 'length')}"
    )

#!/usr/bin/env python3
"""Smoke test for make_ci_report.py's --github-annotations failure path.

The fnmatch module-vs-callable bug (2026-11-11, CI run 42865169163) only
manifests when a non-PASS row needs glob matching against --warn-suites —
i.e. exactly the unhappy path that an all-green CI can never exercise.
This smoke builds one synthetic results file with a non-PASS row and checks
the annotation stream is produced without crashing.

Run (no pytest needed):
    python3 tools/test_make_ci_report_smoke.py
"""
import os
import subprocess
import sys
import tempfile

_HERE = os.path.abspath(os.path.dirname(__file__))
_TOOL = os.path.join(os.path.dirname(_HERE), "make_ci_report.py")

_RESULTS = """\
# suite=p-
# shard=none
rv64ui-p-add                   PASS (12s) cyc=1234 perm=1
rv64ui-p-sub                   FAIL (10s): RESULT rv64ui-p-sub seed=0 exit=1343 cycles=1319 perm=2
"""

# suite comes from the per-file header, so the cosim row needs its own file
# with a cosim-* suite name to exercise the warn-suite prefix path.
_COSIM_RESULTS = """\
# suite=cosim-p
# shard=none
cosim-case                     FAIL (9s): RESULT cosim-case seed=0 exit=3 cycles=100 perm=3
"""


def run_smoke():
    with tempfile.TemporaryDirectory() as td:
        res_dir = os.path.join(td, "results")
        os.makedirs(res_dir)
        with open(os.path.join(res_dir, "p-.txt"), "w") as f:
            f.write(_RESULTS)
        with open(os.path.join(res_dir, "cosim-p.txt"), "w") as f:
            f.write(_COSIM_RESULTS)

        cmd = [
            sys.executable,
            _TOOL,
            res_dir,
            "--out-md", os.path.join(td, "r.md"),
            "--out-md-brief", os.path.join(td, "brief.md"),
            "--out-tsv", os.path.join(td, "r.tsv"),
            "--github-annotations",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        assert proc.returncode == 0, (
            f"make_ci_report.py crashed on the failure path:\n{proc.stderr}"
        )

        ann = proc.stdout
        # The non-cosim FAIL must annotate as ::error (glob path exercised
        # without crashing); the cosim-* FAIL as ::warning.
        assert "::error" in ann, f"missing ::error annotation:\n{ann}"
        assert "rv64ui-p-sub" in ann, f"missing bad row in annotations:\n{ann}"
        assert "::warning" in ann and "cosim-case" in ann, (
            f"missing cosim ::warning annotation:\n{ann}"
        )
        print("make_ci_report smoke: OK (failure path annotated without crash)")


if __name__ == "__main__":
    run_smoke()

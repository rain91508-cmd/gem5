#!/usr/bin/env python3
"""Regeneration check for the checked-in pyisa artifacts.

The generated artifacts under pyisa/out/riscv/ (decoder.py,
isa_header.py, static_isa.codon, static_isa.codon.abi.json) are
checked in, and the runtime + the static-ISA seam consume them
as-is. This harness proves they are exactly what the generator
produces from the checked-in sources:

  1. Two independent regenerations (fresh copies of the pyisa
     tree) must be byte-identical to each other -- generation is
     deterministic.
  2. A regeneration must reproduce the checked-in artifacts
     byte-for-byte (abi.json compared modulo its "vlen" stamp,
     which must match riscv/isa_config.py's VLEN when present).

Canonical regeneration (what this harness runs, per copy):

    cd <tree>/pyisa
    PYTHONPATH=<tree> <venv-python> gen_riscv.py \
        --static-out <tree>/pyisa/out/riscv/static_isa.codon
    black -l 79 out/riscv/decoder.py out/riscv/isa_header.py

(line length 79 is the tree's own black config, pyproject.toml.)
Run this harness with the gem5 venv python. Exit status is
nonzero on any mismatch; diffs are summarized, never fixed up.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ARTIFACTS = (
    "decoder.py",
    "isa_header.py",
    "static_isa.codon",
    "static_isa.codon.abi.json",
)
# Regeneration runs in this environment; the black venv is not on
# PATH. Override with BLACK_BIN if it moves.
BLACK_CANDIDATES = (
    os.environ.get("BLACK_BIN"),
    "/Local/chenpeng/blackenv/bin/black",
    shutil.which("black"),
)


def _black() -> str:
    for cand in BLACK_CANDIDATES:
        if cand and pathlib.Path(cand).exists():
            return cand
    raise SystemExit("regen_check: no black binary found (set BLACK_BIN)")


def _stage_copy(src_pyisa: pathlib.Path, dst_root: pathlib.Path) -> pathlib.Path:
    dst = dst_root / "tree" / "pyisa"
    shutil.copytree(
        src_pyisa,
        dst,
        ignore=shutil.ignore_patterns(
            "__pycache__", "libstatic_isa.so", "*.pyc"
        ),
    )
    return dst


def _regen(pyisa_dir: pathlib.Path, log_path: pathlib.Path) -> None:
    tree = pyisa_dir.parent
    env = dict(os.environ)
    env["PYTHONPATH"] = str(tree)
    with open(log_path, "w") as log:
        rc = subprocess.call(
            [
                sys.executable,
                "gen_riscv.py",
                "--static-out",
                str(pyisa_dir / "out" / "riscv" / "static_isa.codon"),
            ],
            cwd=str(pyisa_dir),
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    if rc != 0:
        raise SystemExit(f"regen_check: generation failed (rc={rc}); see {log_path}")
    rc = subprocess.call(
        [
            _black(),
            "-q",
            "-l",
            "79",
            str(pyisa_dir / "out" / "riscv" / "decoder.py"),
            str(pyisa_dir / "out" / "riscv" / "isa_header.py"),
        ]
    )
    if rc != 0:
        raise SystemExit(f"regen_check: black failed (rc={rc})")


def _bytes(path: pathlib.Path) -> bytes:
    return path.read_bytes()


def _abi_modulo_stamp(path: pathlib.Path) -> dict:
    abi = json.loads(path.read_text())
    abi.pop("vlen", None)
    return abi


def main() -> int:
    src_pyisa = pathlib.Path(__file__).resolve().parent
    checked_in = src_pyisa / "out" / "riscv"
    failures = []

    with tempfile.TemporaryDirectory(prefix="regen_check_") as tmp:
        tmp = pathlib.Path(tmp)
        runs = []
        for i in (1, 2):
            pyisa_dir = _stage_copy(src_pyisa, tmp / f"run{i}")
            _regen(pyisa_dir, tmp / f"run{i}.log")
            runs.append(pyisa_dir / "out" / "riscv")

        # 1. Determinism: the two regenerations agree byte-for-byte.
        for name in ARTIFACTS:
            if _bytes(runs[0] / name) != _bytes(runs[1] / name):
                failures.append(f"nondeterministic output: {name}")
        print("regen_check: two regenerations compared")

        # 2. The checked-in artifacts are what generation produces.
        for name in ARTIFACTS:
            regen_path = runs[0] / name
            ci_path = checked_in / name
            if name.endswith(".abi.json"):
                if _abi_modulo_stamp(regen_path) != _abi_modulo_stamp(ci_path):
                    failures.append(f"checked-in {name} differs (modulo vlen stamp)")
            elif _bytes(regen_path) != _bytes(ci_path):
                failures.append(f"checked-in {name} differs from regeneration")

        # 3. Stamp check: a stamped abi must agree with the config
        # of record (riscv/isa_config.py) when both exist.
        ci_abi = json.loads((checked_in / "static_isa.codon.abi.json").read_text())
        cfg = src_pyisa / "riscv" / "isa_config.py"
        if "vlen" in ci_abi and cfg.exists():
            ns: dict = {}
            exec(cfg.read_text(), ns)
            if ci_abi["vlen"] != ns.get("VLEN"):
                failures.append(
                    f"abi vlen stamp {ci_abi['vlen']} != isa_config VLEN {ns.get('VLEN')}"
                )

    if failures:
        for f in failures:
            print(f"regen_check: FAIL: {f}")
        return 1
    print("regen_check: PASS (deterministic; checked-in artifacts reproduced)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

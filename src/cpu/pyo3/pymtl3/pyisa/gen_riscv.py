#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def _resolve_tree() -> pathlib.Path:
    """Return the model tree root containing the pyisa/ package.

    With PYO3_PYMTL3_COPY set, generate INTO the isolated copy tree
    (sa-<NAME>-pymtl3) — matching how every pyo3 tool (pyo3_run_one.py,
    run_o3_trace.py, commit_log.py, ...) loads pyisa at runtime via that
    env var (PYMTL3_DIR/pyisa + PYMTL3_DIR/pyisa/out prepended to sys.path).
    Otherwise, use the tree that physically contains this script
    (canonical: pymtl3/ — the git-tracked, runtime-loaded location).

    This script always lives at <tree>/pyisa/gen_riscv.py, so the tree is
    `Path(__file__).parent.parent` in both cases.
    """
    env = os.environ.get("PYO3_PYMTL3_COPY")
    if env:
        return pathlib.Path(env).resolve()
    return pathlib.Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser()
    tree = _resolve_tree()

    default_isa = tree / "pyisa/riscv/isa/main.isa"
    default_out = tree / "pyisa/out/riscv"

    ap.add_argument(
        "--isa",
        default=str(default_isa),
        help=(
            "Path to the ISA main.isa "
            "(default: <tree>/pyisa/riscv/isa/main.isa, where <tree> honors "
            "PYO3_PYMTL3_COPY when set)"
        ),
    )
    ap.add_argument(
        "--out",
        default=str(default_out),
        help=(
            "Output directory for generated Python modules "
            "(default: <tree>/pyisa/out/riscv, where <tree> honors "
            "PYO3_PYMTL3_COPY when set)"
        ),
    )
    ap.add_argument(
        "--static-out",
        default=None,
        help=(
            "Also emit the static-backend (Codon dialect) module to this "
            "path: decode_tag + extractors + constant tables, generated "
            "from the same parse state as the Python backend."
        ),
    )
    args = ap.parse_args()

    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Ensure repo root is on sys.path so util.pyisa.runtime is importable.
    # NOTE: this script runs as `<python> <tree>/pyisa/gen_riscv.py`, so the
    # script's own directory (<tree>/pyisa) is already sys.path[0] — that is
    # what makes the `pyisa_parser` package importable. The inserts below are
    # kept for backward compatibility with other invocation layouts.
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root))
    sys.path.insert(0, str((repo_root / "build_tools").resolve()))

    # Ensure our copied parser package is importable.
    sys.path.insert(0, str((repo_root / "util/pyisa").resolve()))

    from pyisa_parser.isa_parser import ISAParser  # noqa: E402
    from riscv.isa_config import VLEN  # noqa: E402

    parser = ISAParser(str(out_dir), vlen=VLEN)

    isa_desc = pathlib.Path(args.isa)
    if not isa_desc.is_absolute():
        isa_desc = tree / isa_desc
    parser.parse_isa_desc(str(isa_desc.resolve()))
    print(
        f"step1cfg: vlen={parser.vlen} "
        f"substitutions={parser.vlen_subst_count}"
    )

    if args.static_out:
        from pyisa_parser.static_backend import emit_static

        emit_static(parser, args.static_out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

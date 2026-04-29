#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import pathlib
import sys


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--isa",
        default="util/pyisa/riscv/isa/main.isa",
        help="Path to the (copied) ISA main.isa",
    )
    ap.add_argument(
        "--out",
        default="util/pyisa/out/riscv",
        help="Output directory for generated Python modules",
    )
    args = ap.parse_args()

    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Ensure repo root is on sys.path so util.pyisa.runtime is importable.
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root))
    sys.path.insert(0, str((repo_root / "build_tools").resolve()))

    # Ensure our copied parser package is importable.
    sys.path.insert(0, str((repo_root / "util/pyisa").resolve()))

    from pyisa_parser.isa_parser import ISAParser  # noqa: E402

    parser = ISAParser(str(out_dir))
    parser.parse_isa_desc(str((repo_root / args.isa).resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

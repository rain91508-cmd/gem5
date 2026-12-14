#!/usr/bin/env bash
#
# build_static_isa.sh
# -------------------
# Builds libstatic_isa.so, the Codon-compiled static-ISA library the
# Python O3 CL model loads through the ctypes seam
# (pymtl3/o3/interfaces/static_isa.py; the loader's default path is
# pymtl3/pyisa/out/riscv/libstatic_isa.so, next to the abi.json the
# loader also reads).
#
# The compile input is the checked-in generated module
# pymtl3/pyisa/out/riscv/static_isa.codon (produced by pyisa's
# gen_riscv.py --static-out from the same .isa sources as the Python
# backend; see pymtl3/pyisa/regen_check.py). The .so itself is a
# build product and is never checked in: CI builds it in the
# pyo3-static-isa-build job and hands it to the -p-/-v- jobs as an
# artifact, mirroring the riscv-tests ELF flow.
#
# The build is the exact command the (V)-era library was built with:
#
#   codon build -release -o libstatic_isa.so static_isa.codon
#
# run inside the out/riscv directory. Codon is pinned to 0.20.8, the
# version the standing library was built with; the CI job installs
# that release, and this script refuses any other version so a
# toolchain bump is a deliberate, visible change.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="$SCRIPT_DIR/pymtl3/pyisa/out/riscv"
CODON_BIN="${CODON_BIN:-codon}"
PINNED_CODON_VERSION="0.20.8"

command -v "$CODON_BIN" >/dev/null 2>&1 || {
    echo "error: '$CODON_BIN' not found on PATH -- install Codon" \
         "$PINNED_CODON_VERSION" \
         "(https://github.com/exaloop/codon/releases)" >&2
    exit 1
}

codon_version="$("$CODON_BIN" --version)"
if [ "$codon_version" != "$PINNED_CODON_VERSION" ]; then
    echo "error: codon version is '$codon_version'," \
         "pinned is '$PINNED_CODON_VERSION'" >&2
    exit 1
fi

echo "building libstatic_isa.so with codon $codon_version"
( cd "$OUT_DIR" && "$CODON_BIN" build -release -o libstatic_isa.so static_isa.codon )

test -s "$OUT_DIR/libstatic_isa.so"
sb_exports="$(nm -D --defined-only "$OUT_DIR/libstatic_isa.so" | grep -c ' sb_' || true)"
echo "libstatic_isa.so built: $sb_exports sb_* exports"
[ "$sb_exports" -gt 0 ]

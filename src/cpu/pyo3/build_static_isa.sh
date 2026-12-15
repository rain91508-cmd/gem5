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
# pyo3-static-isa-build job and hands it to the -p-/-v-/block-tests
# jobs as an artifact, mirroring the riscv-tests ELF flow.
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
# PORTABILITY (the run-49430436260 fix): a bare `codon build` product
# is NOT portable -- it links libcodonrt.so and bakes an absolute
# RUNPATH to the build machine's Codon installation, so the library
# loads only where that exact install sits, and every consumer job
# failed at the seam. This script therefore post-processes the
# product into a self-contained one:
#
#   1. the Codon runtime closure (every library the built .so
#      resolves from the Codon tree -- libcodonrt.so and its
#      non-system dependencies) is copied beside libstatic_isa.so;
#   2. patchelf rewrites the rpath of libstatic_isa.so (and of any
#      bundled library) to $ORIGIN, so the loader finds the runtime
#      in the product's own directory on any machine;
#   3. a load check then proves the product under consumer
#      conditions: with the Codon installation renamed away and a
#      scrubbed environment, a fresh Python process ctypes-loads the
#      library from the output directory and performs a real sb_*
#      call. A non-portable product fails HERE, in the build job,
#      not in three downstream test jobs.
#
# Usage:
#   ./build_static_isa.sh              build + bundle + verify
#   ./build_static_isa.sh --verify [D]  load-check the product in D
#                                       (default: the output dir)
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="$SCRIPT_DIR/pymtl3/pyisa/out/riscv"
CODON_BIN="${CODON_BIN:-codon}"
PINNED_CODON_VERSION="0.20.8"
PYTHON_BIN="${PYTHON:-python3}"

# ------------------------------------------------------------------
# Load check: prove a product directory loads with no Codon install
# reachable and no inherited environment, and that a real sb_* call
# works. Used at the end of every build and standalone via --verify.
# ------------------------------------------------------------------

HIDDEN_CODON_ROOT=""

restore_codon_tree() {
    if [ -n "$HIDDEN_CODON_ROOT" ] && [ -d "$HIDDEN_CODON_ROOT" ]; then
        local root="${HIDDEN_CODON_ROOT%.verify-hidden.*}"
        mv "$HIDDEN_CODON_ROOT" "$root"
        HIDDEN_CODON_ROOT=""
    fi
}
trap restore_codon_tree EXIT INT TERM

codon_root() {
    # Absolute root of the Codon installation CODON_BIN belongs to
    # (<root>/bin/codon), or empty if codon is not installed.
    local bin
    bin="$(command -v "$CODON_BIN" 2>/dev/null || true)"
    [ -n "$bin" ] || return 0
    bin="$(readlink -f "$bin")"
    dirname "$(dirname "$bin")"
}

verify_product() {
    local dir="$1"
    local lib="$dir/libstatic_isa.so"
    [ -s "$lib" ] || {
        echo "error: verify: no libstatic_isa.so in $dir" >&2
        return 1
    }

    # Hide the Codon installation for the duration of the check, so
    # the product cannot resolve its runtime from the build machine's
    # install (that is exactly how the non-portable product passed
    # every pre-flight check in run 49430436260).
    local root
    root="$(codon_root)"
    if [ -n "$root" ] && [ -f "$root/bin/codon" ]; then
        HIDDEN_CODON_ROOT="$root.verify-hidden.$$"
        mv "$root" "$HIDDEN_CODON_ROOT"
        echo "verify: Codon installation hidden ($root)"
    else
        echo "verify: no Codon installation found -- nothing to hide"
    fi

    local python_abs
    python_abs="$(command -v "$PYTHON_BIN")"
    echo "verify: loading $lib under consumer conditions"
    local rc=0
    env -i PATH=/usr/bin:/bin "$python_abs" - "$lib" <<'PYEOF' || rc=$?
import ctypes
import sys

lib = ctypes.CDLL(sys.argv[1])
lib.sb_decode_tag.argtypes = [ctypes.c_int64] * 3
lib.sb_decode_tag.restype = ctypes.c_int64
lib.sb_last_fault.argtypes = []
lib.sb_last_fault.restype = ctypes.c_int64
# 83886191 = 0x0500006F, the riscv-tests entry JAL -- the first
# instruction every -p- test died on in run 49430436260.
tag = lib.sb_decode_tag(83886191, 1, 1)
assert tag >= 0, f"sb_decode_tag returned {tag}"
print(f"verify: load OK, sb_decode_tag(0x0500006F) -> tag {tag}, "
      f"sb_last_fault() -> {lib.sb_last_fault()}")
PYEOF
    restore_codon_tree
    if [ $rc -ne 0 ]; then
        echo "error: verify: product in $dir does NOT load under" \
             "consumer conditions" >&2
        return 1
    fi
    echo "verify: product in $dir is portable"
}

if [ "${1:-}" = "--verify" ]; then
    verify_product "${2:-$OUT_DIR}"
    exit 0
fi

# ------------------------------------------------------------------
# Build
# ------------------------------------------------------------------

command -v "$CODON_BIN" >/dev/null 2>&1 || {
    echo "error: '$CODON_BIN' not found on PATH -- install Codon" \
         "$PINNED_CODON_VERSION" \
         "(https://github.com/exaloop/codon/releases)" >&2
    exit 1
}

command -v patchelf >/dev/null 2>&1 || {
    echo "error: 'patchelf' not found on PATH -- it is required to" \
         "make the product portable (rpath \$ORIGIN); refusing to" \
         "emit a non-portable library" >&2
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

# ------------------------------------------------------------------
# Bundle the Codon runtime closure and make rpaths $ORIGIN-relative
# ------------------------------------------------------------------

CODON_ROOT="$(codon_root)"
[ -n "$CODON_ROOT" ] || {
    echo "error: cannot locate the Codon installation tree" >&2
    exit 1
}

if ldd "$OUT_DIR/libstatic_isa.so" | grep -q 'not found'; then
    echo "error: freshly built library has unresolvable dependencies" \
         "even on the build machine:" >&2
    ldd "$OUT_DIR/libstatic_isa.so" | grep 'not found' >&2
    exit 1
fi

# Every library the built .so resolves from inside the Codon tree is
# part of the product: copy it beside libstatic_isa.so under its
# soname. Libraries resolved from system directories stay system.
bundled=""
while read -r soname _arrow path _rest; do
    case "$path" in
        "$CODON_ROOT"/*)
            if [ "$soname" != "libstatic_isa.so" ] && \
               [ ! -e "$OUT_DIR/$soname" ]; then
                cp -L "$path" "$OUT_DIR/$soname"
                bundled="$bundled $soname"
            fi
            ;;
    esac
done <<EOF
$(ldd "$OUT_DIR/libstatic_isa.so")
EOF
echo "bundled Codon runtime closure:${bundled:- (none)}"
[ -n "$bundled" ] || {
    echo "error: no Codon runtime libraries resolved from $CODON_ROOT" \
         "-- the product would not be self-contained" >&2
    exit 1
}

# $ORIGIN on the product and on every bundled library, so no absolute
# build-machine path survives in any rpath.
patchelf --set-rpath '$ORIGIN' "$OUT_DIR/libstatic_isa.so"
for soname in $bundled; do
    patchelf --set-rpath '$ORIGIN' "$OUT_DIR/$soname"
done
echo "rpath of libstatic_isa.so: $(patchelf --print-rpath "$OUT_DIR/libstatic_isa.so")"

# ------------------------------------------------------------------
# Prove it loads like a consumer would load it
# ------------------------------------------------------------------

verify_product "$OUT_DIR"

echo "libstatic_isa.so: portable product ready in $OUT_DIR"

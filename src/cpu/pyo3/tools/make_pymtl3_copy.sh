#!/usr/bin/env bash
# make_pymtl3_copy.sh
# ---------------------------------------------------------------------------
# Reliably copy the canonical pymtl3/ model tree into an isolated working
# directory for a sub-agent / experiment, WITHOUT ever deleting or modifying
# the original pymtl3/ source.
#
# The copy is used by the pyo3 tools via the PYO3_PYMTL3_COPY environment
# variable (see sched_bisect/pyo3_run_one.py, diag/commit_log.py,
# run_o3_trace.py, etc.). Each tool falls back to the original pymtl3/
# when the variable is unset, so normal usage is unaffected.
#
# Usage:
#   ./make_pymtl3_copy.sh [--force] [NAME]
#
#   NAME   name of the copy directory (created under <pyo3_root>/sa-<NAME>-pymtl3).
#          If omitted, a timestamp is used: sa-<YYYYMMDD-HHMMSS>-pymtl3.
#   --force  if the destination already exists, REMOVE it first, then recopy.
#          Without --force, the script stops and warns if the destination exists.
#
# Output: prints the absolute path of the copy to stdout on success.
#
# Safety:
#   * This script lives in tools/, so the source is ../pymtl3 and the copy is
#     created at ../sa-<NAME>-pymtl3 (a sibling of pymtl3/, one level up from
#     this script). It can never be the original pymtl3/ source. We additionally
#     assert SRC != DST.
#   * If the destination already exists, we stop (unless --force) and warn.
#   * The original pymtl3/ is only ever READ (never written or removed).
#   * Copies exclude *.pyc / __pycache__ / .pytest_cache (no stale bytecode;
#     the earlier cp failure was a transient unreadable .pyc, now avoided).
#   * ELF inputs (riscv-tests/isa) are intentionally NOT copied -- they are
#     shared read-only across all copies.
# ---------------------------------------------------------------------------
set -euo pipefail

FORCE=0
ARGS=()
for a in "$@"; do
  case "$a" in
    --force) FORCE=1 ;;
    *) ARGS+=("$a") ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# This script is tools/make_pymtl3_copy.sh -> pymtl3 is one level up.
PYO3_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SRC="$PYO3_ROOT/pymtl3"

[ -d "$SRC" ] || {
  echo "[make_pymtl3_copy] ERROR: source not found: $SRC" >&2
  echo "[make_pymtl3_copy]        (restore the pymtl3_submodule first, e.g." >&2
  echo "[make_pymtl3_copy]         git submodule update --init src/cpu/pyo3/pymtl3_submodule)" >&2
  exit 1
}

# --- choose destination name -------------------------------------------------
TS="$(date +%Y%m%d-%H%M%S)"
NAME="${ARGS[0]:-$TS}"
# sanitize: only allow [A-Za-z0-9._-]
NAME="$(printf '%s' "$NAME" | tr -c 'A-Za-z0-9._-' '_')"
DST="$PYO3_ROOT/sa-${NAME}-pymtl3"

# --- safety: never let DST be the original source ---------------------------
# DST is always sa-<NAME>-pymtl3, so it can never equal pymtl3/. Guard anyway by
# comparing the resolved absolute paths.
_DST_ABS="$(cd "$PYO3_ROOT" && pwd)/sa-${NAME}-pymtl3"
if [ "$(cd "$SRC" && pwd)" = "$_DST_ABS" ]; then
  echo "[make_pymtl3_copy] ERROR: destination resolves to the original source!" >&2
  echo "[make_pymtl3_copy]        refusing to (over)write $SRC" >&2
  exit 1
fi

# --- destination already exists? --------------------------------------------
if [ -e "$DST" ]; then
  if [ "$FORCE" -eq 1 ]; then
    echo "[make_pymtl3_copy] WARN: destination exists, --force removing: $DST" >&2
    rm -rf "$DST"
  else
    echo "[make_pymtl3_copy] ERROR: destination already exists: $DST" >&2
    echo "[make_pymtl3_copy]        Re-run with --force to overwrite, or pick another NAME." >&2
    exit 1
  fi
fi

echo "[make_pymtl3_copy] src : $SRC" >&2
echo "[make_pymtl3_copy] dst : $DST" >&2

# --- copy via cp (no reflink), excluding python caches ----------------------
# --reflink=never avoids the spurious "No space left on device" reflink/clone
# failures observed with plain cp -r. Caches are pruned afterwards (the earlier
# cp failure was a transient unreadable .pyc; we exclude caches up front).
mkdir -p "$DST"
cp -r --reflink=never "$SRC/." "$DST/"

# Drop python caches so the copy stays small and has no stale bytecode.
find "$DST" \
  \( -name '__pycache__' -type d -o -name '*.pyc' -o -name '*.pyo' \
     -o -name '.pytest_cache' -type d \) \
  -prune -exec rm -rf {} + 2>/dev/null || true

echo "[make_pymtl3_copy] done: $(du -sh "$DST" | cut -f1)" >&2
# Print the absolute path for callers to capture.
echo "$DST"

#!/usr/bin/env bash
#
# build_riscv_tests.sh
# ---------------------
# Automates building the RISC-V Architectural Tests (riscv-tests):
#
#   1. Downloads the latest *prebuilt* riscv-gnu-toolchain release for Linux
#      (default: riscv64 / elf / ubuntu / gcc) and unpacks it, configuring the
#      RISCV + PATH environment for the cross toolchain.
#   2. Compiles every test in riscv-tests (isa + benchmarks, and optionally mt).
#
# The riscv-tests directory is expected to be present as a git submodule at
# <script-dir>/riscv-tests. To add it:
#
#   git submodule add https://github.com/riscv-software-src/riscv-tests \
#       src/cpu/pyo3/riscv-tests
#
# Everything is overridable via environment variables (see usage / the block
# below). The script is idempotent: it skips downloading/extracting when a
# usable toolchain is already present under TOOLCHAIN_DIR.
#
set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration (all overridable via environment variables)
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

RISCV_TESTS_DIR="${RISCV_TESTS_DIR:-$SCRIPT_DIR/riscv-tests}"
TOOLCHAIN_DIR="${TOOLCHAIN_DIR:-$SCRIPT_DIR/toolchain}"
DIST_DIR="${DIST_DIR:-$SCRIPT_DIR/toolchain_dist}"
INSTALL_DIR="${INSTALL_DIR:-$TOOLCHAIN_DIR/riscv-tests-install}"

TOOLCHAIN_ARCH="${TOOLCHAIN_ARCH:-riscv64}"   # riscv64 | riscv32
TOOLCHAIN_LIBC="${TOOLCHAIN_LIBC:-elf}"       # elf | glibc | musl | uclibc-ng
UBUNTU_VER="${UBUNTU_VER:-24.04}"             # 22.04 | 24.04
TOOLCHAIN_KIND="${TOOLCHAIN_KIND:-gcc}"       # gcc | llvm

XLEN="${XLEN:-64}"                           # 32 | 64
ALL_XLEN="${ALL_XLEN:-0}"                     # 1 => also build the other XLEN
BUILD_MT="${BUILD_MT:-1}"                     # build multi-threaded (mt) tests
DO_INSTALL="${DO_INSTALL:-1}"                 # run 'make install' to collect artifacts
SKIP_DUMP="${SKIP_DUMP:-0}"                   # 1 => skip .dump generation (faster)

JOBS="${JOBS:-$(nproc 2>/dev/null || echo 4)}"
GITHUB_API_TOKEN="${GITHUB_API_TOKEN:-}"
REPO="riscv-collab/riscv-gnu-toolchain"

FORCE_DOWNLOAD=0
NO_DOWNLOAD=0
NO_TOOLCHAIN=0
CLEAN=0

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
log()  { printf '\033[1;34m[build]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[warn]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<EOF
Usage: $0 [options]

Downloads the latest riscv-gnu-toolchain prebuilt release for Linux and
compiles all riscv-tests (isa + benchmarks, optional mt).

Options:
  --force-download   re-download & re-extract the toolchain even if present
  --no-download      skip download/extract; use an already-extracted toolchain
  --no-toolchain     assume RISCV is already set in the env; only build tests
  --clean            remove built test artifacts and exit
  -h, --help         show this help

Environment overrides:
  TOOLCHAIN_ARCH (riscv64)  TOOLCHAIN_LIBC (elf)  UBUNTU_VER (24.04)
  TOOLCHAIN_KIND (gcc)      XLEN (64)  ALL_XLEN (0)  BUILD_MT (1)
  DO_INSTALL (1)  SKIP_DUMP (0)  JOBS ($JOBS)
  RISCV_TESTS_DIR  TOOLCHAIN_DIR  DIST_DIR  INSTALL_DIR  GITHUB_API_TOKEN
EOF
}

# Locate an already-extracted toolchain root (dir that contains bin/*-gcc).
detect_toolchain_root() {
  local gcc
  gcc=$(find "$TOOLCHAIN_DIR" -type f -name '*-gcc' -path '*/bin/*' 2>/dev/null | head -1)
  [ -z "$gcc" ] && return 1
  dirname "$(dirname "$gcc")"
}

# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------
for a in "$@"; do
  case "$a" in
    --force-download) FORCE_DOWNLOAD=1 ;;
    --no-download)    NO_DOWNLOAD=1 ;;
    --no-toolchain)   NO_TOOLCHAIN=1 ;;
    --clean)          CLEAN=1 ;;
    -h|--help)        usage; exit 0 ;;
    *) die "unknown argument: $a (try --help)" ;;
  esac
done

# ---------------------------------------------------------------------------
# Validate toolchain selection (riscv-tests is a bare-metal test suite and
# must be built with the newlib/"elf" toolchain, not the Linux "glibc" one).
# ---------------------------------------------------------------------------
case "$TOOLCHAIN_ARCH" in
  riscv64|riscv32) ;;
  *) die "TOOLCHAIN_ARCH must be 'riscv64' or 'riscv32' (got '$TOOLCHAIN_ARCH')" ;;
esac
case "$TOOLCHAIN_LIBC" in
  elf) ;;
  glibc|musl|uclibc-ng)
    warn "TOOLCHAIN_LIBC='$TOOLCHAIN_LIBC' is not the bare-metal (newlib) toolchain;"
    warn "riscv-tests must be built with 'elf'. Overriding TOOLCHAIN_LIBC=elf."
    TOOLCHAIN_LIBC=elf ;;
  *) die "TOOLCHAIN_LIBC must be elf|glibc|musl|uclibc-ng (got '$TOOLCHAIN_LIBC')" ;;
esac

# ---------------------------------------------------------------------------
# Clean
# ---------------------------------------------------------------------------
if [ "$CLEAN" = "1" ]; then
  log "Removing built artifacts in $RISCV_TESTS_DIR (isa/benchmarks/mt) ..."
  for d in isa benchmarks mt; do
    find "$RISCV_TESTS_DIR/$d" -maxdepth 2 \
      \( -name '*.elf' -o -name '*.dump' -o -name '*.o' -o -name '*.su' -o -name '*.bin' \) \
      -delete 2>/dev/null || true
  done
  rm -rf "$INSTALL_DIR"
  log "Clean complete."
  exit 0
fi

# ---------------------------------------------------------------------------
# Toolchain: download + unpack + environment
# ---------------------------------------------------------------------------
setup_toolchain() {
  # Asset naming on the release page is: <riscv64|riscv32>-<libc>-ubuntu-<ver>-<kind>.tar.xz
  # (the arch token already includes "riscv"). The "elf" (newlib) package is the
  # bare-metal toolchain required to build riscv-tests; "glibc" is for Linux userland.
  local asset="${TOOLCHAIN_ARCH}-${TOOLCHAIN_LIBC}-ubuntu-${UBUNTU_VER}-${TOOLCHAIN_KIND}.tar.xz"
  local tarball="$DIST_DIR/$asset"

  mkdir -p "$DIST_DIR" "$TOOLCHAIN_DIR"

  # Reuse an already-extracted toolchain.
  if [ "$FORCE_DOWNLOAD" != "1" ]; then
    if RISCV=$(detect_toolchain_root); then
      log "Reusing existing toolchain at: $RISCV"
      return 0
    fi
  fi

  [ "$NO_DOWNLOAD" = "1" ] && die "--no-download set but no extracted toolchain found under $TOOLCHAIN_DIR"

  # Query GitHub for the latest release + matching asset URL.
  local api_url="https://api.github.com/repos/$REPO/releases/latest"
  log "Querying latest release: $api_url"
  local hdr=()
  [ -n "$GITHUB_API_TOKEN" ] && hdr=(-H "Authorization: Bearer $GITHUB_API_TOKEN")
  local meta
  meta=$(curl -fsSL "${hdr[@]}" "$api_url") || \
    die "Failed to query GitHub API (rate-limited? set GITHUB_API_TOKEN)"
  local url
  url=$(printf '%s' "$meta" | jq -r --arg name "$asset" '.assets[]? | select(.name==$name) | .browser_download_url')
  if [ -z "$url" ]; then
    warn "Asset '$asset' not found in the latest release. Available assets:"
    printf '%s' "$meta" | jq -r '.assets[]? | "  - " + .name'
    die "No matching asset; adjust TOOLCHAIN_ARCH / TOOLCHAIN_LIBC / UBUNTU_VER / TOOLCHAIN_KIND"
  fi

  # Download (resume if a partial file exists).
  if [ ! -s "$tarball" ] || [ "$FORCE_DOWNLOAD" = "1" ]; then
    log "Downloading $asset -> $tarball"
    curl -fSL "${hdr[@]}" -C - -o "$tarball" "$url" || die "Download failed"
  else
    log "Tarball already present: $tarball"
  fi

  # Extract.
  log "Extracting into $TOOLCHAIN_DIR ..."
  tar -xJf "$tarball" -C "$TOOLCHAIN_DIR" || die "Extraction failed"

  RISCV=$(detect_toolchain_root) || die "Could not locate toolchain after extraction"
  log "Toolchain ready at: $RISCV"
}

# Ensure the canonical riscv<XLEN>-unknown-elf- prefix exists (isa/mt Makefiles
# expect it on PATH). If the prebuilt toolchain uses a different prefix we
# create compatibility symlinks so the tests still build.
ensure_canonical_prefix() {
  local gcc
  gcc=$(find "$RISCV/bin" -maxdepth 1 -name '*-gcc' 2>/dev/null | head -1)
  [ -z "$gcc" ] && die "No *-gcc found in $RISCV/bin"
  TOOL_PREFIX="$(basename "$gcc" -gcc)"

  export RISCV
  export PATH="$RISCV/bin:$PATH"

  for exp in riscv64-unknown-elf riscv32-unknown-elf; do
    [ "$TOOL_PREFIX" = "$exp" ] && continue
    for t in "$RISCV/bin/${TOOL_PREFIX}-"*; do
      [ -e "$t" ] || continue
      local bn; bn="$(basename "$t")"
      local dst="$RISCV/bin/${exp}-${bn#"$TOOL_PREFIX"-}"
      # Skip if dst already exists (e.g. riscv32- and riscv64- binaries
      # are hardlinked to the same inode — ln -sf would error with
      # "are the same file" and create circular symlinks if forced).
      [ -e "$dst" ] && continue
      ln -sf "$t" "$dst"
    done
  done
  log "Toolchain prefix in use: $TOOL_PREFIX  (canonical riscv*-unknown-elf symlinks created if needed)"
}

# ---------------------------------------------------------------------------
# Build riscv-tests
# ---------------------------------------------------------------------------
build_one_xlen() {
  local xlen="$1"
  local prefix="riscv${xlen}-unknown-elf"
  local dump_opt=""
  [ "$SKIP_DUMP" = "1" ] && dump_opt="RISCV_OBJDUMP=:"

  log "Configuring riscv-tests (--with-xlen=$xlen --prefix=$INSTALL_DIR)"
  ( cd "$RISCV_TESTS_DIR" && ./configure --with-xlen="$xlen" --prefix="$INSTALL_DIR" ) || \
    { warn "configure failed; regenerating with autoreconf -i"; \
      ( cd "$RISCV_TESTS_DIR" && autoreconf -i && ./configure --with-xlen="$xlen" --prefix="$INSTALL_DIR" ); } || \
    die "configure failed"

  log "Building isa + benchmarks for XLEN=$xlen (jobs=$JOBS) ..."
  ( cd "$RISCV_TESTS_DIR" && make -j"$JOBS" $dump_opt ) || die "build failed (XLEN=$xlen)"

  if [ "$BUILD_MT" = "1" ]; then
    log "Building mt (multi-threaded) tests for XLEN=$xlen ..."
    # NOTE: riscv-tests/mt is a separately-maintained Berkeley VLSI flow and is
    # NOT built by the top-level `make`. With recent GCC (>=14) it fails to
    # compile some files (e.g. the `barrier()` API mismatch / -Wint-conversion
    # now being a hard error) -- this is a pre-existing issue in the riscv-tests
    # sources, not a toolchain-selection problem. We attempt it but don't fail
    # the whole run if it errors.
    ( cd "$RISCV_TESTS_DIR" && make -C mt -j"$JOBS" XLEN="$xlen" $dump_opt ) || \
      warn "mt build did not fully succeed (known riscv-tests/mt incompatibility with newer GCC; isa+benchmarks are the canonical tests and built fine)"
  fi

  if [ "$DO_INSTALL" = "1" ]; then
    log "Installing built tests into $INSTALL_DIR ..."
    ( cd "$RISCV_TESTS_DIR" && make install ) || warn "make install failed"
  fi
}

build_tests() {
  [ -d "$RISCV_TESTS_DIR" ] || die "riscv-tests not found at $RISCV_TESTS_DIR (add it as a submodule)"
  # riscv-tests ships its bare-metal runtime headers (riscv_test.h, link scripts,
  # etc.) inside the 'env' git submodule; initialise it or the build fails with
  # "riscv_test.h: No such file or directory".
  if [ -e "$RISCV_TESTS_DIR/.git" ] && git -C "$RISCV_TESTS_DIR" rev-parse >/dev/null 2>&1; then
    log "Initialising riscv-tests submodules (env / riscv-test-env) ..."
    git -C "$RISCV_TESTS_DIR" submodule update --init --recursive || \
      warn "submodule init failed; build may error on missing riscv_test.h"
  else
    warn "riscv-tests is not a git checkout; skipping submodule init (ensure env/riscv_test.h exists)"
  fi
  chmod +x "$RISCV_TESTS_DIR/configure" 2>/dev/null || true

  build_one_xlen "$XLEN"
  if [ "$ALL_XLEN" = "1" ]; then
    local other=$(( XLEN == 64 ? 32 : 64 ))
    build_one_xlen "$other"
  fi

  log "Build complete."
  log "  ISA tests:    $RISCV_TESTS_DIR/isa/*.elf"
  log "  Benchmarks:   $RISCV_TESTS_DIR/benchmarks/*.elf"
  [ "$BUILD_MT" = "1" ] && log "  MT tests:     $RISCV_TESTS_DIR/mt/*.elf"
  [ "$DO_INSTALL" = "1" ] && log "  Installed at: $INSTALL_DIR/share/riscv-tests"
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
if [ "$NO_TOOLCHAIN" = "1" ]; then
  [ -n "${RISCV:-}" ] || die "--no-toolchain requires RISCV to be set in the environment"
  export PATH="$RISCV/bin:$PATH"
  TOOL_PREFIX="$(basename "$(find "$RISCV/bin" -maxdepth 1 -name '*-gcc' | head -1)" -gcc)"
  ensure_canonical_prefix
else
  setup_toolchain
  ensure_canonical_prefix
fi

build_tests

log "Done. Toolchain: $RISCV   Prefix: $TOOL_PREFIX"

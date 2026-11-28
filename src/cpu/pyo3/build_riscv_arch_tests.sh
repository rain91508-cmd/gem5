#!/usr/bin/env bash
# build_riscv_arch_tests.sh
# -------------------------
# Build the RISC-V Architectural Certification Tests (riscv-arch-test,
# ACT4 framework) into self-checking ELFs for the pyo3 O3CoreCL testbench.
#
# Layout mirrors build_riscv_tests.sh:
#   - the riscv-arch-test git submodule must be present at
#     <script-dir>/riscv-arch-test (ACT4 branch).
#   - the DUT configuration (UDB yaml / sail.json / rvmodel_macros.h /
#     link.ld / test_config.yaml) lives OUT of the submodule at
#     <script-dir>/arch-test-config/pyo3-o3cl-rv64/ so the submodule stays
#     pristine upstream.
#   - the cross toolchain is REUSED from the riscv-tests layout when
#     present (toolchain/ — the same prebuilt riscv64-elf tarball), so one
#     download serves both suites; otherwise it downloads the release.
#   - the Sail 0.16 reference model (computes the expected results baked
#     into the self-checking ELFs) is fetched from the riscv/sail-riscv
#     release into sail-dist/ unless already present.
#   - the ACT4 Python environment (venv via uv + the UDB ruby gem) is
#     provisioned through mise (installed to ~/.local/bin if missing).
#
# Everything is overridable via environment variables (see usage). The
# script is idempotent: already-extracted toolchain / sail / mise / venv
# and already-built ELFs are reused.
#
# WSL1 note: Python >=3.15 defaults multiprocessing to the forkserver start
# method, which the WSL1 kernel (4.4.0-19041-Microsoft) cannot support
# (AF_UNIX fd-passing EINVAL). When running under WSL1 the script drops a
# sitecustomize.py into the venv that forces the fork start method; on real
# Linux (CI) the file is inert unless ACT4_MP_FORCE_FORK=1.
set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration (all overridable via environment variables)
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

ACT_DIR="${ACT_DIR:-$SCRIPT_DIR/riscv-arch-test}"
ACT_CFG_DIR="${ACT_CFG_DIR:-$SCRIPT_DIR/arch-test-config/pyo3-o3cl-rv64}"
ACT_TEST_CONFIG="${ACT_TEST_CONFIG:-$ACT_CFG_DIR/test_config.yaml}"
WORKDIR="${WORKDIR:-work}"                 # relative to ACT_DIR (ACT4 default)
UDB_E_PATCH="${UDB_E_PATCH:-$SCRIPT_DIR/udb-e-view-adapter.patch}"  # UDB-E view adapter (riscv-unified-db#2643 bridge)
ACT_WORK="${ACT_WORK:-$ACT_DIR/$WORKDIR/pyo3-o3cl-rv64}"

BUILD_RV64E="${BUILD_RV64E:-0}"
RV64E_CFG_DIR="${RV64E_CFG_DIR:-$SCRIPT_DIR/arch-test-config/pyo3-o3cl-rv64e}"
RV64E_TEST_CONFIG="${RV64E_TEST_CONFIG:-$RV64E_CFG_DIR/test_config.yaml}"
RV64E_WORK="${RV64E_WORK:-$ACT_DIR/$WORKDIR/pyo3-o3cl-rv64e}"

TOOLCHAIN_DIR="${TOOLCHAIN_DIR:-$SCRIPT_DIR/toolchain}"
DIST_DIR="${DIST_DIR:-$SCRIPT_DIR/toolchain_dist}"
UBUNTU_VER="${UBUNTU_VER:-24.04}"
GITHUB_API_TOKEN="${GITHUB_API_TOKEN:-}"
REPO="riscv-collab/riscv-gnu-toolchain"

SAIL_DIR="${SAIL_DIR:-$SCRIPT_DIR/sail-dist}"
SAIL_VERSION="${SAIL_VERSION:-0.16}"
SAIL_ASSET="sail-riscv-Linux-x86_64.tar.gz"

EXTENSIONS="${EXTENSIONS:-I,M,A,F,D,C}"    # empty = all suites in the UDB config
JOBS="${JOBS:-$(nproc 2>/dev/null || echo 4)}"
CLEAN=0
NO_SAIL=0                                   # sail_riscv_sim already on PATH
NO_TOOLCHAIN=0                              # RISCV already set in the env

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
log()  { printf '\033[1;34m[act-build]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[act-build]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[act-build]\033[0m %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<EOF
Usage: $0 [options]

Build the ACT4 self-checking ELFs for the pyo3 O3CoreCL bare-metal TB.

Options:
  --clean            remove built artifacts (work/ elfs+build) and exit
  --no-sail          assume sail_riscv_sim is already on PATH
  --no-toolchain     assume RISCV is already set in the env
  -h, --help         show this help

Environment overrides:
  EXTENSIONS (I,M,A,F,D,C)  comma list of suites; empty = all in UDB config
  BUILD_RV64E (0)           also build the rv64e ELFs alongside rv64i (1 = yes)
  WORKDIR (work)            ACT4 workdir (relative to the submodule root)
  ACT_DIR / ACT_CFG_DIR / ACT_TEST_CONFIG / ACT_WORK
  TOOLCHAIN_DIR / DIST_DIR / UBUNTU_VER
  SAIL_DIR / SAIL_VERSION
  JOBS ($JOBS)
EOF
}

detect_toolchain_root() {
  local gcc
  gcc=$(find "$TOOLCHAIN_DIR" -type f -name '*-gcc' -path '*/bin/*' 2>/dev/null | head -1)
  [ -z "$gcc" ] && return 1
  dirname "$(dirname "$gcc")"
}

setup_toolchain() {
  # Identical asset naming to build_riscv_tests.sh; reuses the extracted
  # toolchain when present so both suites share one download.
  if RISCV=$(detect_toolchain_root); then
    log "Reusing existing toolchain at: $RISCV"
    return 0
  fi
  [ "$NO_TOOLCHAIN" = "1" ] && die "--no-toolchain set but no extracted toolchain under $TOOLCHAIN_DIR"

  local asset="riscv64-elf-ubuntu-${UBUNTU_VER}-gcc.tar.xz"
  local tarball="$DIST_DIR/$asset"
  mkdir -p "$DIST_DIR" "$TOOLCHAIN_DIR"

  local hdr=()
  [ -n "$GITHUB_API_TOKEN" ] && hdr=(-H "Authorization: Bearer $GITHUB_API_TOKEN")
  local meta url
  meta=$(curl -fsSL --retry 3 "${hdr[@]}" "https://api.github.com/repos/$REPO/releases/latest") \
    || die "Failed to query GitHub API (rate-limited? set GITHUB_API_TOKEN)"
  url=$(printf '%s' "$meta" | jq -r --arg name "$asset" '.assets[]? | select(.name==$name) | .browser_download_url')
  [ -n "$url" ] || die "Asset '$asset' not found in the latest release"

  if [ ! -s "$tarball" ]; then
    log "Downloading $asset -> $tarball"
    curl -fSL --retry 3 -C - -o "$tarball" "$url" || die "Download failed"
  fi
  log "Extracting into $TOOLCHAIN_DIR ..."
  tar -xJf "$tarball" -C "$TOOLCHAIN_DIR" || die "Extraction failed"
  RISCV=$(detect_toolchain_root) || die "Could not locate toolchain after extraction"
  log "Toolchain ready at: $RISCV"
}

ensure_canonical_prefix() {
  local gcc
  gcc=$(find "$RISCV/bin" -maxdepth 1 -name '*-gcc' 2>/dev/null | head -1)
  [ -z "$gcc" ] && die "No *-gcc found in $RISCV/bin"
  local prefix
  prefix="$(basename "$gcc" -gcc)"
  export PATH="$RISCV/bin:$PATH"
  if [ "$prefix" != "riscv64-unknown-elf" ]; then
    for t in "$RISCV/bin/${prefix}-"*; do
      [ -e "$t" ] || continue
      local bn dst
      bn="$(basename "$t")"
      dst="$RISCV/bin/riscv64-unknown-elf-${bn#"$prefix"-}"
      [ -e "$dst" ] || ln -sf "$t" "$dst"
    done
  fi
  command -v riscv64-unknown-elf-gcc >/dev/null || die "riscv64-unknown-elf-gcc not usable"
}

setup_sail() {
  if command -v sail_riscv_sim >/dev/null 2>&1 \
     && [ "$(sail_riscv_sim --version 2>/dev/null)" = "$SAIL_VERSION" ]; then
    log "Sail $SAIL_VERSION already on PATH"
    return 0
  fi
  [ "$NO_SAIL" = "1" ] && die "--no-sail set but sail_riscv_sim $SAIL_VERSION not usable"
  local bin="$SAIL_DIR/sail-riscv-Linux-x86_64/bin"
  if [ -x "$bin/sail_riscv_sim" ]; then
    export PATH="$bin:$PATH"
    log "Reusing Sail at $bin"
  else
    mkdir -p "$SAIL_DIR"
    local tarball="$SAIL_DIR/$SAIL_ASSET"
    if [ ! -s "$tarball" ]; then
      log "Downloading sail-riscv $SAIL_VERSION ..."
      curl -fSL --retry 3 -o "$tarball" \
        "https://github.com/riscv/sail-riscv/releases/download/$SAIL_VERSION/$SAIL_ASSET" \
        || die "Sail download failed"
    fi
    tar xzf "$tarball" -C "$SAIL_DIR"
    export PATH="$bin:$PATH"
    log "Sail installed at $bin"
  fi
  [ "$(sail_riscv_sim --version)" = "$SAIL_VERSION" ] || die "sail_riscv_sim version != $SAIL_VERSION"
}

setup_mise() {
  if ! command -v mise >/dev/null 2>&1; then
    if [ ! -x "$HOME/.local/bin/mise" ]; then
      log "Installing mise (user-local, no sudo) ..."
      curl -fsSL --retry 3 https://mise.jdx.dev/install.sh -o /tmp/mise-install.sh
      for i in 1 2 3; do
        sh /tmp/mise-install.sh >/dev/null 2>&1 && break
        warn "mise install attempt $i failed; retrying"
        sleep 5
      done
      [ -x "$HOME/.local/bin/mise" ] || die "mise installation failed"
    fi
    export PATH="$HOME/.local/bin:$PATH"
  fi
  export MISE_YES=1
  log "mise $(mise --version | head -1)"
}

setup_act_env() {
  cd "$ACT_DIR" || die "riscv-arch-test submodule missing at $ACT_DIR (git submodule update --init)"
  [ -f "$ACT_TEST_CONFIG" ] || die "DUT config missing: $ACT_TEST_CONFIG"

  log "Provisioning the ACT4 python/ruby environment (mise deps) ..."
  mise trust .mise.toml >/dev/null 2>&1 || true
  for i in 1 2 3; do
    mise deps --skip prek >/dev/null 2>&1 && break
    warn "mise deps attempt $i failed; retrying"
    sleep 5
  done
  mise deps --skip prek >/dev/null 2>&1 || die "mise deps failed (uv venv / UDB gem)"
  log "ACT4 env ready: act / testgen CLIs via uv, udb gem via bundler"
}

wsl1_fork_guard() {
  # WSL1 (kernel 4.4.0-19xx-Microsoft) cannot run Python's forkserver start
  # method (the >=3.15 multiprocessing default): AF_UNIX fd-passing EINVAL.
  # Drop an opt-in sitecustomize into the venv that forces fork when
  # ACT4_MP_FORCE_FORK=1 (exported below). Inert on real Linux CI.
  if uname -r | grep -qi 'Microsoft'; then
    local sp
    sp=$(find "$ACT_DIR/.venv/lib" -maxdepth 2 -type d -name 'site-packages' 2>/dev/null | head -1)
    [ -n "$sp" ] || return 0
    cat > "$sp/sitecustomize.py" <<'PYEOF'
"""Local WSL1 workaround: force the fork start method when opted in.

Python >=3.15 defaults multiprocessing to forkserver, whose AF_UNIX
listener fd-passing raises EINVAL on the WSL1 kernel. This hook forces
fork when ACT4_MP_FORCE_FORK=1; inert otherwise (CI)."""
import os

if os.environ.get("ACT4_MP_FORCE_FORK") == "1":
    try:
        import multiprocessing as _mp
        if _mp.get_start_method(allow_none=True) in (None, "forkserver"):
            _mp.set_start_method("fork", force=True)
    except Exception:
        pass
PYEOF
    export ACT4_MP_FORCE_FORK=1
    log "WSL1 detected: fork-forcing sitecustomize installed (ACT4_MP_FORCE_FORK=1)"
  fi
}

apply_udb_e_adapter() {
  # Temporary bridge for riscv-unified-db#2643: the UDB pinned by the
  # riscv-arch-test submodule (0.1.18) has no E extension in its catalog,
  # so the framework cannot process the RV64E DUT config. The versioned
  # patch in this tree (udb-e-view-adapter.patch) teaches
  # parse_udb_config.py to present E configs to UDB as I and translate
  # the generated artifacts back. Apply it to the submodule checkout
  # idempotently: apply if it applies cleanly, proceed if it is already
  # applied, fail loudly otherwise (upstream drift). The submodule pin
  # and .gitmodules stay untouched; only the checkout is patched.
  # RETIREMENT: when an E-carrying UDB ships via an upstream ACT bump,
  # delete the patch file, this step, and check_udb_e_adapter.sh; the
  # DUT config needs no change at retirement.
  [ -f "$UDB_E_PATCH" ] || die "UDB-E view adapter patch missing: $UDB_E_PATCH"
  if git -C "$ACT_DIR" apply --check "$UDB_E_PATCH" 2>/dev/null; then
    git -C "$ACT_DIR" apply "$UDB_E_PATCH" \
      || die "failed to apply UDB-E view adapter patch: $UDB_E_PATCH"
    log "UDB-E view adapter patch applied to the riscv-arch-test checkout"
  elif git -C "$ACT_DIR" apply --reverse --check "$UDB_E_PATCH" 2>/dev/null; then
    log "UDB-E view adapter patch already applied to the riscv-arch-test checkout"
  else
    die "UDB-E view adapter patch neither applies cleanly nor is already applied in $ACT_DIR -- the submodule has drifted from the patch base (upstream ACT/UDB change?); refresh udb-e-view-adapter.patch, or retire it if UDB now carries E (riscv-unified-db#2643)"
  fi
}

check_udb_e_adapter() {
  # For E DUT configs only: verify the adapter's back-translations took
  # in the generated artifacts (extensions.txt + DUT headers under
  # <work>/env). A silent anchor miss would otherwise ship an
  # I-flavored rv64e build. rv64i configs skip this entirely.
  # Args (all optional, defaulting to the main rv64i pass):
  #   $1 = test_config.yaml, $2 = its config dir, $3 = its ACT work dir.
  local test_config="${1:-$ACT_TEST_CONFIG}"
  local cfg_dir="${2:-$ACT_CFG_DIR}"
  local work="${3:-$ACT_WORK}"
  local udb_yaml
  udb_yaml=$(awk '/^udb_config:/ {print $2}' "$test_config")
  [ -n "$udb_yaml" ] || die "no udb_config entry in $test_config"
  if grep -Eq '^[[:space:]]*-[[:space:]]*\{[[:space:]]*name:[[:space:]]*E[[:space:]]*,' "$cfg_dir/$udb_yaml"; then
    log "E DUT config ($udb_yaml): running UDB-E view adapter assertions ..."
    "$SCRIPT_DIR/check_udb_e_adapter.sh" "$work" \
      || die "UDB-E view adapter assertions failed for $work (see above)"
  fi
}

run_make_e() {
  # Second ACT4 pass for the RV64E DUT config (BUILD_RV64E=1 only).
  # EXTENSIONS: the global default (I,M,A,F,D,C) is the rv64i suite list
  # and must NOT leak into this pass, and the ${EXTENSIONS:-...} default
  # above swallows an empty value, so "all suites" cannot be requested
  # by clearing it. Pass the E config's full suite list explicitly --
  # exactly the list the Phase A in-tree rv64e build was validated with.
  [ -f "$RV64E_TEST_CONFIG" ] || die "RV64E DUT config missing: $RV64E_TEST_CONFIG"
  local ext_e="E,M,Zmmul,Zba,Zbb,Zbs,Zca,Zcb"
  log "Building ACT4 rv64e ELFs (EXTENSIONS='$ext_e', jobs=$JOBS) ..."
  (
    cd "$ACT_DIR"
    make CONFIG_FILES="$RV64E_TEST_CONFIG" EXTENSIONS="$ext_e" -j"$JOBS"
  ) || die "ACT4 rv64e build failed (see output above)"
}

run_make() {
  log "Building ACT4 ELFs (EXTENSIONS='$EXTENSIONS', jobs=$JOBS) ..."
  (
    cd "$ACT_DIR"
    if [ -n "$EXTENSIONS" ]; then
      make CONFIG_FILES="$ACT_TEST_CONFIG" EXTENSIONS="$EXTENSIONS" -j"$JOBS"
    else
      make CONFIG_FILES="$ACT_TEST_CONFIG" -j"$JOBS"
    fi
  ) || die "ACT4 build failed (see output above)"
}

collect_summary() {
  local n
  n=$(find "$ACT_WORK/elfs" -name '*.elf' 2>/dev/null | wc -l)
  log "Build complete: $n ELFs in $ACT_WORK/elfs"
  [ "$n" -eq 0 ] && die "no ELFs produced"
  log "Suites: $(ls -1 "$ACT_WORK/elfs/rv64i" 2>/dev/null | tr '\n' ' ')"
  if [ "$BUILD_RV64E" = "1" ]; then
    local ne
    ne=$(find "$RV64E_WORK/elfs" -name '*.elf' 2>/dev/null | wc -l)
    log "Build complete (rv64e): $ne ELFs in $RV64E_WORK/elfs"
    [ "$ne" -eq 0 ] && die "no rv64e ELFs produced"
    log "Suites (rv64e): $(ls -1 "$RV64E_WORK/elfs/rv64e" 2>/dev/null | tr '\n' ' ')"
  fi
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
for a in "$@"; do
  case "$a" in
    --clean)       CLEAN=1 ;;
    --no-sail)     NO_SAIL=1 ;;
    --no-toolchain) NO_TOOLCHAIN=1 ;;
    -h|--help)     usage; exit 0 ;;
    *) die "unknown argument: $a (try --help)" ;;
  esac
done

if [ "$CLEAN" = "1" ]; then
  log "Removing $ACT_WORK ..."
  rm -rf "$ACT_WORK"
  log "Clean complete."
  exit 0
fi

[ -d "$ACT_DIR" ] || { git -C "$SCRIPT_DIR/.." submodule update --init --recursive -- src/cpu/pyo3/riscv-arch-test || die "riscv-arch-test submodule missing"; }

apply_udb_e_adapter
setup_toolchain
ensure_canonical_prefix
setup_sail
setup_mise
setup_act_env
wsl1_fork_guard
run_make
check_udb_e_adapter
if [ "$BUILD_RV64E" = "1" ]; then
  run_make_e
  check_udb_e_adapter "$RV64E_TEST_CONFIG" "$RV64E_CFG_DIR" "$RV64E_WORK"
fi
collect_summary

log "Done. ELFs: $ACT_WORK/elfs"

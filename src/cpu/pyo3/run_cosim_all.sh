#!/bin/bash
# Run the strict-lockstep Spike co-simulation (ADR 0013) over riscv-tests.
#
# This is the CI/local batch driver for tools/cosim/run_cosim.py: one
# subprocess per test (per-test isolation like the functional runners),
# deterministic scheduling (PYMTL3_SEED=0, PYTHONHASHSEED=0, per-test perm
# seed via perm_seed -- same convention as run_regression_status.sh, so the
# cosim exercises the SAME schedules the functional regression explores),
# PYO3_SHARD="k/n" splitting, and a PYO3_RESULTS_FILE persist block whose
# `# suite=cosim-*` header keeps the results out of the pass/fail gate
# (cosim is report-only per D22: a lens, not a gate).
#
# Verdict mapping onto the standard result-line grammar:
#   GREEN    -> PASS      (zero mismatches, both models reached the same end)
#   MISMATCH -> FAIL      (first divergence; detail carries commit/pc/field)
#   cycles cap hit w/o halt -> TIMEOUT;  crash/no-record -> ERROR
#
# ISA coverage (D20 + C1 cluster ruling 2026-11-20 + P14 2026-11-23): one
# all-in gold ISA string
# rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz for every
# family (see cosim_isa() below). KNOWN EXCLUSIONS (skipped
# with status=SKIPPED, reported, never run): uziccid (custom, Spike has no
# implementation), hypervisor/svadu (needs the H extension; D20 defers it).
# A test whose ISA string Spike rejects also lands as SKIPPED, not ERROR.
#
# Usage: ./run_cosim_all.sh [-p|-v|-a] [timeout_per_test] [max_cycles_default] [-j N]
#   -p  co-sim the *-p-* ELFs (default),  -v  co-sim the *-v-* ELFs,
#   -a  co-sim the ACT4 arch-test ELFs (see the -a note below)
# Env knobs: COSIM_TEST_TIMEOUT (per-test wall timeout, default 600 -- the
#   driver costs ~34s/1K commits so long tests TIMEOUT as findings),
#   COSIM_TESTS ("a b c" overrides ELF discovery), COSIM_SUITE (name header),
#   COSIM_ISA_MAP (set-empty to disable the --isa widening), COSIM_JOBS,
#   COSIM_DUT (python|compiled; compiled selects the Codon-compiled core
#   as the DUT via run_cosim.py --dut compiled, with the engine
#   directory from PYO3_COSIM_ENGINE_DIR).
#   -a  co-sim the ACT4 arch-test ELFs instead of riscv-tests:
#   discovery over ${PYO3_ARCH_ELF_DIR:-riscv-arch-test/work/
#   pyo3-o3cl-rv64/elfs/rv64i} (the arch runner's own default),
#   flattened to act4-<suite>-<stem> names; rows persist under suite
#   cosim-act4 / cosim-compiled-act4. ACT4 defaults: per-test wall
#   timeout 1500s; cycle caps mirror run_all_arch_tests.sh (caller
#   cap, 1.5M for the Zfh/Zfhmin/Zfa big suites, which also get a
#   longer wall timeout).
cd "$(dirname "$0")"
PYO3="$(pwd)"
ISA_DIR="$PYO3/riscv-tests/isa"
[ -n "${PYO3_PYMTL3_COPY:-}" ] && export PYO3_PYMTL3_COPY
RUNNER="$PYO3/tools/cosim/run_cosim.py"
[ -f "$RUNNER" ] || { echo "ERROR: $RUNNER missing" >&2; exit 2; }

SUITE_SUFFIX="p"
ACT4_MODE=0
POSITIONALS=()
while [ $# -gt 0 ]; do
  case "$1" in
    -p) SUITE_SUFFIX="p"; shift ;;
    -v) SUITE_SUFFIX="v"; shift ;;
    -a) ACT4_MODE=1; shift ;;
    -j)
      if [ -n "${2:-}" ] && [[ "$2" =~ ^[0-9]+$ ]]; then JOBS="$2"; shift 2; else shift; fi
      ;;
    -j*) JOBS="${1#-j}"; shift ;;
    *) POSITIONALS+=("$1"); shift ;;
  esac
done
TIMEOUT=${POSITIONALS[0]:-${COSIM_TEST_TIMEOUT:-600}}
MAX_CYCLES=${POSITIONALS[1]:-20000}
[ -z "${JOBS:-}" ] && JOBS="${COSIM_MAX_JOBS:-${REGRESSION_MAX_JOBS:-$(nproc 2>/dev/null || echo 1)}}"
[ "$JOBS" -lt 1 ] && JOBS=1

# ACT4 (-a) mode: ELF dir is the arch runner's own env/default; the big
# suites' caps mirror run_all_arch_tests.sh (CL-1: every completing
# Zfh/Zfhmin/Zfa test finishes within 727,274 cycles, hence 1.5M); the
# big-suite wall timeout is calibrated from the compiled-cosim FP rate
# (~14.5 s/1K commits) against that cycle max, with CI slowdown margin.
ACT4_ELF_DIR="${PYO3_ARCH_ELF_DIR:-$PYO3/riscv-arch-test/work/pyo3-o3cl-rv64/elfs/rv64i}"
ACT4_BIG_CYCLES="${PYO3_COSIM_ACT4_BIG_CYCLES:-1500000}"
ACT4_BIG_TIMEOUT="${PYO3_COSIM_ACT4_BIG_TIMEOUT:-5400}"
# The standing 600s default is sized for riscv-tests; the arch suite's
# FP tests run ~400s compiled on whss5 and CI runners are slower, so an
# ACT4 run that named no timeout (positional or COSIM_TEST_TIMEOUT)
# gets 1500s instead.
[ "$ACT4_MODE" = 1 ] && [ -z "${POSITIONALS[0]:-}" ] && [ -z "${COSIM_TEST_TIMEOUT:-}" ] && TIMEOUT=1500
# LR/SC reservation-granule parity with the arch runner (both ACT DUT
# configs declare reservation_set_size_exp=3); a caller value wins,
# exactly as in run_all_arch_tests.sh.
[ "$ACT4_MODE" = 1 ] && export PYO3_LRSC_RESERVATION_SET_SIZE_EXP="${PYO3_LRSC_RESERVATION_SET_SIZE_EXP:-3}"

# Per-test cycle caps: same overrides as run_regression_status.sh (cosim steps
# the CL to its natural halt; a cap below the halt point yields a TIMEOUT row
# that under-reports coverage, so never shrink these for the cosim).
FENCE_I_CYCLES=8000
MA_DATA_CYCLES=16000  # rv64ui-p-ma_data @10346 measured 2026-11-24, schedule-insensitive (prior calibrations 8203/9854)
LRSC_CYCLES=60000
VV_CYCLES=270000      # -v- long loops incl. the ziccid-v precedent cap

export PYMTL3_SEED=0
export PYTHONHASHSEED=0
BASE_SEED="${PYO3_BASE_SEED:-$(date +%s)}"

perm_seed() {
  # Identical formula to run_regression_status.sh so cosim explores the same
  # schedule permutations the functional regression sees.
  local n="$1" crc
  crc=$(printf '%s' "$n" | cksum | cut -d' ' -f1)
  printf '%s\n' $(( (BASE_SEED * 1000003 + crc + ${#n}) % 1000000007 ))
}

# ---- discovery + exclusions (D20) ----------------------------------------
if [ -n "${COSIM_TESTS:-}" ]; then
  read -r -a TESTS <<< "$COSIM_TESTS"
elif [ "$ACT4_MODE" = 1 ]; then
  # ACT4 discovery: every *.elf under the arch ELF dir's suite
  # subdirectories, flattened to act4-<stem> (the ELF file names
  # already carry a suite prefix: <dir>/<Prefix>-<test>.elf).
  # run_one locates the path from the name. COSIM_TESTS in this
  # mode takes the same act4-* names.
  mapfile -t TESTS < <(
    find "$ACT4_ELF_DIR" -name '*.elf' 2>/dev/null \
      | while read -r f; do printf 'act4-%s\n' "$(basename "$f" .elf)"; done | sort)
else
  mapfile -t TESTS < <(
    ls "$ISA_DIR" 2>/dev/null | grep -E "(^|-)${SUITE_SUFFIX}-" \
      | grep -vE '\.(dump|unstripped|hex)$' | sort)
fi
SKIP_REASON=""
KEEP=()
for t in "${TESTS[@]}"; do
  case "$t" in
    *${SUITE_SUFFIX}-ziccid*) continue ;;          # custom ext: Spike has no impl
    hypervisor-*|*svadu*)      continue ;;          # needs H; out of D20 v1 scope
  esac
  KEEP+=("$t")
done
TESTS=("${KEEP[@]}")
ALL_TESTS=("${TESTS[@]}")   # pre-shard count for the persist `# tests=` header
if [ "$ACT4_MODE" = 1 ] && [ "${#TESTS[@]}" -eq 0 ]; then
  echo "ERROR: ACT4 mode found no ELFs under $ACT4_ELF_DIR (PYO3_ARCH_ELF_DIR mis-pointed?)" >&2
  exit 2
fi

# ---- deterministic shard --------------------------------------------------
if [ -n "${PYO3_SHARD:-}" ]; then
  SH_K="${PYO3_SHARD%%/*}"; SH_N="${PYO3_SHARD##*/}"
  SH_OUT=()
  for (( i = 0; SH_N * i + SH_K - 1 < ${#TESTS[@]}; i++ )); do
    SH_OUT+=("${TESTS[$(( SH_N * i + SH_K - 1 ))]}")
  done
  TESTS=("${SH_OUT[@]}")
fi

cosim_cap() {
  local cap="$MAX_CYCLES"
  if [ "$ACT4_MODE" = 1 ]; then
    # Mirror the arch runner's per-population caps: the caller's cap
    # (300000 in CI) everywhere, 1.5M for the big FP16/Zfa suites.
    case "$1" in
      act4-Zfa*|act4-Zfh*) cap="$ACT4_BIG_CYCLES" ;;
    esac
    printf '%s\n' "$cap"
    return
  fi
  case "$1" in
    rv64ui-p-fence_i) cap="$FENCE_I_CYCLES" ;;
    rv64ui-p-ma_data) cap="$MA_DATA_CYCLES" ;;
    rv64ua-*-lrsc)    cap="$LRSC_CYCLES" ;;
  esac
  [ "$SUITE_SUFFIX" = v ] && cap="$VV_CYCLES"
  printf '%s\n' "$cap"
}

# Map the test family to a Spike --isa string (D20; C1 cluster ruling
# 2026-11-20; P14 2026-11-23).  C1+P14: the gold ISA is the SINGLE all-in
# superset rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz
# EVERYWHERE — every entry below emits it
# (the old per-family entries dropped _zicclsm and silently re-broke the
# misaligned profile; the superset is Spike-safe for every family).  The
# per-family case arms are kept only so the map stays greppable per family.
# Zicboz, NOT bare zicbo (the Spike fork rejects `zicbo` hard at startup);
# zicbom/zicbop stay OUT (no coverage).
# The COSIM_ISA_MAP empty-escape (documented "disable the widening") stays
# D20-gold rv64gc_zicclsm — it too must keep _zicclsm (C1: all entries).
cosim_isa() {
  local t="$1"
  if [ -z "${COSIM_ISA_MAP:-1}" ]; then echo rv64gc_zicclsm; return; fi
  case "$t" in
    act4-Zfa*)                       echo rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz_zfa ;;
    *uzba*|*uzbb*|*uzbc*)            echo rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz ;;
    *uzbkb*|*uzbkx*)                 echo rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz ;;
    *uzicond*)                       echo rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz ;;
    *mzicbo*|*zicbo*)                echo rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz ;;
    *uzfh*)                          echo rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz ;;
    *)                               echo rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz ;;
  esac
}

run_one() {
  local name="$1"
  local elf="$ISA_DIR/$name"
  local tmo="$TIMEOUT"
  if [ "$ACT4_MODE" = 1 ]; then
    # Locate the ELF from the flattened act4-<stem> name. Stems are
    # unique across the population (verified on the 601), but the
    # suite directory is NOT the stem's first field for the split
    # suites (Zfa holds ZfaD-*/ZfaF-*, Zfh holds ZfhD-*/ZfhF-*,
    # Zicclsm likewise), so glob the suite dirs rather than deriving
    # the directory from the name. The big suites also get their
    # longer wall timeout (their names all start Zfa/Zfh).
    local stem="${name#act4-}"
    elf="$(ls "$ACT4_ELF_DIR"/*/"$stem.elf" 2>/dev/null | head -1)"
    [ -n "$elf" ] || elf="$ACT4_ELF_DIR/$stem.elf"
    case "$name" in
      act4-Zfa*|act4-Zfh*) tmo="$ACT4_BIG_TIMEOUT" ;;
    esac
  fi
  local cap perm schedargs
  cap="$(cosim_cap "$name")"
  # Schedule mode. `pinned` (default) is the historical behavior: pymtl3's
  # deterministic base order plus a per-test permutation seed. `nondet` leaves
  # BOTH variables unset so the run takes pymtl3's default branch, whose block
  # order comes from set/dict iteration over block objects and therefore varies
  # across processes -- i.e. the ONE order family the permuted-pinned sweep
  # cannot reach. See #57/#67: 13 perm seeds produced a single cycle family on
  # rv64ui-p-add while the unpinned order produced a second family in ~1 of 10
  # processes, so without this mode the farm explores a subset and reports it
  # as schedule coverage.
  schedargs=()
  perm=""
  if [ "${PYO3_SCHED_MODE:-pinned}" = "pinned" ]; then
    perm="$(perm_seed "$name")"
    schedargs=(PYMTL3_DETERMINISTIC_SCHED=1 "PYMTL3_SCHED_PERM_SEED=$perm")
  else
    # Explicitly unset: the vars may be exported by the caller or by a parent
    # shard, and a leaked value here would silently make the "coverage" shard
    # run the same schedules as the pinned one.
    schedargs=(-u PYMTL3_DETERMINISTIC_SCHED -u PYMTL3_SCHED_PERM_SEED)
  fi
  # DUT selection (compiled-cosim landing): COSIM_DUT=compiled runs
  # the Codon-compiled core as the DUT; run_cosim.py names those
  # rows cosim-compiled-* (report-only per STOP-4). The engine
  # directory rides PYO3_COSIM_ENGINE_DIR, run_cosim.py's own env
  # name for --engine-dir. Default (unset/python) is the historical
  # Python-DUT behavior, byte-identical command line.
  dutargs=()
  if [ "${COSIM_DUT:-python}" = "compiled" ]; then
    dutargs=(--dut compiled)
    if [ -n "${PYO3_COSIM_ENGINE_DIR:-}" ]; then
      dutargs+=(--engine-dir "$PYO3_COSIM_ENGINE_DIR")
    fi
  fi
  local t0 t1 el out rc line
  t0=$(date +%s)
  out=$(env "${schedargs[@]}" PYTHONHASHSEED=0 PYMTL3_SEED=0 SCHED_ORDER_RECORD=1 COSIM_PERM="$perm" \
        timeout "$tmo" python3 "$RUNNER" --elf "$elf" --test "$name" \
          --isa "$(cosim_isa "$name")" --max-cycles "$cap" \
          --enable --quiet "${dutargs[@]}" 2>&1)
  rc=$?
  t1=$(date +%s); el=$((t1-t0))
  # Fold this run's schedule identity into the perm token so EVERY result row
  # (PASS or FAIL) carries the order it ran under -- one point of edit instead
  # of five printf branches, and it means a nondet shard row can be compared
  # against a pinned shard row for the same test (#57/#67).
  local ohash
  ohash=$(printf '%s\n' "$out" | grep -m1 -oE '^SCHED_ORDER hash=[0-9a-f]+')
  ohash=${ohash#SCHED_ORDER hash=}
  perm="${perm}${ohash:+ order=$ohash}"
  # The driver's final RESULT line is authoritative when present.
  local res
  res=$(printf '%s\n' "$out" | grep '^RESULT ' | tail -1)
  # A compact first-mismatch locator for FAIL rows: "RESULT <name>: MISMATCH
  # at commit N pc=0x... field=..." + the driver's "[1] ..." detail line.
  local detail
  detail=$(printf '%s\n' "$out" | grep -m1 -E '^ +\[1\] ' | sed 's/^ *//')
  if [ "$rc" -eq 124 ]; then
    printf "%-30s TIMEOUT-ERR (%ds) perm=%s (wall cap; ~34s/1K commits)\n" \
      "$name" "$el" "$perm"
  elif printf '%s\n' "$res" | grep -q ': GREEN'; then
    printf "%-30s PASS (%ds) perm=%s cosim-GREEN\n" "$name" "$el" "$perm"
  elif printf '%s\n' "$res" | grep -q ': MISMATCH'; then
    printf "%-30s FAIL (%ds): %s | %s perm=%s\n" "$name" "$el" \
      "${res#RESULT }" "$detail" "$perm"
  elif printf '%s\n' "$out" | grep -q 'COSIM INCOMPLETE'; then
    # The driver's "CL did not halt within max_cycles" ERROR exit is really a
    # cycle-cap TIMEOUT for reporting purposes (compare found nothing up to
    # the cut — same semantics as the functional suite's TIMEOUT row).
    printf "%-30s TIMEOUT (%ds) perm=%s (CL no-halt at cycle cap)\n" \
      "$name" "$el" "$perm"
  elif printf '%s\n' "$res" | grep -q ': ERROR'; then
    printf "%-30s ERROR (%ds): %s perm=%s\n" "$name" "$el" "$res" "$perm"
  elif [ -n "$res" ]; then
    printf "%-30s FAIL (%ds): %s perm=%s\n" "$name" "$el" "$res" "$perm"
  else
    # No RESULT (driver died / import error): keep the raw tail.
    printf "%-30s ERROR (%ds): %s perm=%s\n" "$name" "$el" \
      "$(printf '%s\n' "$out" | tail -3 | tr '\n' ' ')" "$perm"
  fi
}
export -f run_one perm_seed cosim_cap cosim_isa
export ISA_DIR RUNNER TIMEOUT MAX_CYCLES SUITE_SUFFIX BASE_SEED \
       FENCE_I_CYCLES MA_DATA_CYCLES LRSC_CYCLES VV_CYCLES \
       PYMTL3_SEED PYTHONHASHSEED PYO3_PYMTL3_COPY COSIM_ISA_MAP \
       PYO3_SCHED_MODE COSIM_DUT PYO3_COSIM_ENGINE_DIR \
       ACT4_MODE ACT4_ELF_DIR ACT4_BIG_CYCLES ACT4_BIG_TIMEOUT

MODE_LABEL="-${SUITE_SUFFIX}-"
[ "$ACT4_MODE" = 1 ] && MODE_LABEL="ACT4"
if [ "$ACT4_MODE" = 1 ]; then
  echo "=== pyo3 co-sim (ACT4): ${#TESTS[@]} tests from $ACT4_ELF_DIR ==="
else
  echo "=== pyo3 co-sim (-${SUITE_SUFFIX}-): ${#TESTS[@]} tests (D20 exclusions dropped the rest) ==="
fi
echo "per-test wall timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES} jobs=${JOBS} shard=${PYO3_SHARD:-<none>}"
echo "schedule mode=${PYO3_SCHED_MODE:-pinned} (pinned = det base order + per-test perm; nondet = pymtl3 default set-iteration order)"
echo "dut=${COSIM_DUT:-python}${PYO3_COSIM_ENGINE_DIR:+ (engine: $PYO3_COSIM_ENGINE_DIR)}"
echo ""

TMP_RESULTS="$(mktemp "$PYO3/.cosim_results.XXXXXX")"
trap 'rm -f "$TMP_RESULTS"' EXIT
printf '%s\n' "${TESTS[@]}" \
  | xargs -P "$JOBS" -n 1 bash -c 'run_one "$1"' _ 2>&1 | tee "$TMP_RESULTS"

NPASS=$(grep -c "PASS (" "$TMP_RESULTS")
NTIME=$(grep -cE "TIMEOUT(-ERR)? \(" "$TMP_RESULTS")
NERR=$(grep -c "ERROR (" "$TMP_RESULTS")
NFAIL=$(grep -c "FAIL (" "$TMP_RESULTS")
echo ""
echo "cosim summary (${MODE_LABEL}): GREEN=$NPASS MISMATCH(FAIL)=$NFAIL TIMEOUT=$NTIME ERROR=$NERR of ${#TESTS[@]} (report-only: NEVER gates)"

# ---- CI persist (make_ci_report.py grammar; suite=cosim-* => gate-excluded) --
# NOTE: the `# tests=` header uses the PRE-shard ELF count (${#ALL_TESTS[@]})
# to match run_regression_status.sh's persist block exactly -- the report's
# tests/shard columns are comparable across suites only if every runner counts
# tests the same way. (The -v- functional runner has no tests= header at all;
# run_cosim_all.sh emits one for both suites.)
persist_results() {
  [ -z "${PYO3_RESULTS_FILE:-}" ] && return 0
  mkdir -p "$(dirname "$PYO3_RESULTS_FILE")" || return 0
  local GEM5_SHA GEM5_REF
  GEM5_SHA="$(git rev-parse HEAD 2>/dev/null || true)"
  GEM5_REF="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  local SUITE_DEFAULT="cosim-${SUITE_SUFFIX}${PYO3_SCHED_MODE:+-}${PYO3_SCHED_MODE:-pinned}"
  if [ "$ACT4_MODE" = 1 ]; then
    SUITE_DEFAULT="cosim-act4${PYO3_SCHED_MODE:+-}${PYO3_SCHED_MODE:-pinned}"
    [ "${COSIM_DUT:-python}" = "compiled" ] && SUITE_DEFAULT="cosim-compiled-act4${PYO3_SCHED_MODE:+-}${PYO3_SCHED_MODE:-pinned}"
  fi
  {
    echo "# suite=${PYO3_SUITE_NAME:-$SUITE_DEFAULT}"
    echo "# sched_mode=${PYO3_SCHED_MODE:-pinned}"
    echo "# shard=${PYO3_SHARD:-none}"
    echo "# tests=${#ALL_TESTS[@]}"
    echo "# base_seed=${BASE_SEED}"
    if [ -n "$GEM5_SHA" ]; then
      echo "# gem5_sha=${GEM5_SHA}"
      echo "# gem5_ref=${GEM5_REF:-unknown}"
    fi
    cat "$TMP_RESULTS"
  } > "$PYO3_RESULTS_FILE"
  echo "cosim results written to $PYO3_RESULTS_FILE"
}
persist_results

# Batch runs never fail CI on cosim verdicts (D22): exit 0 even with findings.
# The individual FAIL/TIMEOUT lines ARE the deliverable.
exit 0

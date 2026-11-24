#!/bin/bash
# Run the full regression set described in status.md against canonical.
#
# Parallelism: tests run in separate processes (per-test isolation, so no
# pymtl3 state leaks between tests) fanned out with `xargs -P`. Default jobs =
# all available cores; override with -j N or REGRESSION_MAX_JOBS, or pass -j 1
# for a serial run. Each worker prints exactly ONE result line < PIPE_BUF, so
# concurrent writes to the pipe stay atomic and the log greps like the serial
# form.
#
# Sharding: set PYO3_SHARD="k/n" to run only every n-th test (1-based k), which
# lets several machines split one suite deterministically (the split depends on
# the test list only, never on timing).
#
# Testbench: -t/--tb <default|cachehier> (or PYO3_TB=<...>, the flag wins)
# selects the TB every worker runs on. `default` is the bare-metal gate TB and
# reproduces this runner's historical output byte-for-byte; `cachehier` is the
# MMU-integrated cache-hierarchy TB (plan-set 2026-10-31 section 5.3). The
# choice is exported to the workers as PYO3_TB and never touches the shard
# split (which is a function of the test list only). Cachehier runs are slower
# per test (real line fills + TLB walks), so an unqualified cachehier run gets
# bigger budget defaults (3600s / 60000 cycles -- the pytest ISA suite's
# cachehier cap); the positional args still override, and the default TB's
# 1800s / 20000 cycles are unchanged. Rows carry a `tb=` token only for the
# non-default TB, exactly like the worker's RESULT lines.
#
# Q15 xfail(NOTRUN) class (plan-set 2026-11-11 P6, ruling Q7): under the
# cachehier TB, rv64uziccid-p-ziccid is NOT spawned -- without fence.i the
# Ziccid eventuality spin can never see the patched instruction through a
# real I$ (stale fetch is CORRECT behavior, Q15 2026-11-01), so the test is
# ruled xfail(NOTRUN) there (status.md: "cachehier 202/204 (ziccid
# xfail(NOTRUN) per Q15)"). One result row is emitted instead (0 wall cost),
# the run_cosim_all.sh "SKIPPED, reported, never run" precedent. Under the
# default TB the test still runs normally (it PASSes there).
#
# TEST_DISCOVERY_ONLY=1 (validation aid, test-infra mechanics): dry-run of
# the dispatch path -- each test prints what WOULD run (or its xfail row)
# and no worker process is spawned.
#
# Usage: ./run_regression_status.sh [timeout_per_test] [max_cycles_default] [-j N] [-t <tb>]
cd "$(dirname "$0")"
PYO3="$(pwd)"
ISA_DIR="$PYO3/riscv-tests/isa"
[ -n "${PYO3_PYMTL3_COPY:-}" ] && export PYO3_PYMTL3_COPY
WORKER="$PYO3/_run_one_test_worker.py"

# Parse: -j N / -jN and -t <tb> / --tb <tb> flags; first two positionals =
# timeout, max_cycles (kept compatible with the serial runners' argument
# order). PYO3_TB is the env fallback for -t/--tb; the flag wins.
TIMEOUT=1800
MAX_CYCLES=20000
JOBS=""
TB_SEL="${PYO3_TB:-}"
POSITIONALS=()
while [ $# -gt 0 ]; do
  case "$1" in
    -j)
      if [ -n "${2:-}" ] && [[ "$2" =~ ^[0-9]+$ ]]; then JOBS="$2"; shift 2; else shift; fi
      ;;
    -j*) JOBS="${1#-j}"; shift ;;
    -t|--tb)
      if [ -n "${2:-}" ]; then TB_SEL="$2"; shift 2; else shift; fi
      ;;
    -t*) TB_SEL="${1#-t}"; shift ;;
    --tb=*) TB_SEL="${1#--tb=}"; shift ;;
    *) POSITIONALS+=("$1"); shift ;;
  esac
done

# The TB name is validated BEFORE anything consumes it, so a typo can never be
# silently exported to 200+ workers. Only these two names exist; `default` is
# what an unset PYO3_TB has always meant.
TB_SEL="${TB_SEL:-default}"
case "$TB_SEL" in
  default|cachehier) TB_NAME="$TB_SEL" ;;
  *)
    echo "Invalid tb='$TB_SEL' (expected default|cachehier)" >&2
    exit 2
    ;;
esac

# Budget defaults are TB-dependent: the cachehier TB serves fetches through the
# real cache and translates through the in-core TLB, so the same program burns
# more cycles (the pytest ISA suite gives it a 60000-cycle cap). Only the
# DEFAULTS change -- the positionals below still override, and the default TB
# keeps TIMEOUT=1800 / MAX_CYCLES=20000 exactly.
if [ "$TB_NAME" = "cachehier" ]; then
  TIMEOUT=3600
  MAX_CYCLES=60000
fi
[ ${#POSITIONALS[@]} -ge 1 ] && TIMEOUT="${POSITIONALS[0]}"
[ ${#POSITIONALS[@]} -ge 2 ] && MAX_CYCLES="${POSITIONALS[1]}"
[ -z "$JOBS" ] && JOBS="${REGRESSION_MAX_JOBS:-$(nproc 2>/dev/null || echo 1)}"
[ "$JOBS" -lt 1 ] && JOBS=1

# Per-test cycle-cap overrides (from the per-suite runners / known behavior).
FENCE_I_CYCLES=8000   # rv64ui-p-fence_i @6467
MA_DATA_CYCLES=16000  # rv64ui-p-ma_data @10346 measured 2026-11-24, schedule-insensitive (prior calibrations 8203/9854)
LRSC_CYCLES=60000     # rv64ua-p-lrsc @42K-54K
VV_CYCLES=60000       # rv64uzfp/-v- style long loops (used if any appear)

export PYMTL3_SEED=0
export PYTHONHASHSEED=0

# Export the TB selection to every worker. `default` is exported as an EMPTY
# PYO3_TB so the worker's rows stay byte-identical to a run without the option
# (an unlabelled row IS a default-TB row), and the same convention labels this
# runner's own rows: the `tb=` token appears only for the non-default TB.
if [ "$TB_NAME" = "cachehier" ]; then export PYO3_TB=cachehier; else export PYO3_TB=; fi
TBTOK=""
[ "$TB_NAME" != "default" ] && TBTOK=" tb=$TB_NAME"

# 2A.7: the L2 transport knob. UNSET means the one-cycle configuration, which is
# exactly what this runner has always produced, so CI's dark job is untouched. Set it
# to a predict latency and every worker builds `cfg_l2_enable` -- the only way the
# §3.9 retry leg, the L1<-L2 fills and the T7d write law are reachable by a real
# program at all. A row that cannot name its configuration is how 204 PASS came to be
# read as a gate on code that never ran; the `l2=` token on each RESULT line is the
# fix for that, and this header is the second half of it.
L2FLAG="${PYO3_L2:-}"
# TAGE-6c.4: the composed cPred-L2 engine.  UNSET means the shipped gshare;
# TAGE implies `--l2 4` (BPU 1.6.2a), so run it with PYO3_L2=4.
L2TYPEFLAG="${PYO3_L2_TYPE:-}"

# Per-run base seed for the schedule-permutation seed: CI injects
# PYO3_BASE_SEED=${{ github.run_id }}; local runs vary by wall-clock so
# consecutive local runs explore different schedules. PYO3_SCHED_PERM=0
# disables the per-test permutation (det-only, the kill switch).
BASE_SEED="${PYO3_BASE_SEED:-$(date +%s)}"
perm_seed() {
  # perm = pure function of (BASE_SEED, test name): parallel-safe (no shared
  # counter / $RANDOM), shard-invariant, and re-runnable via
  # PYMTL3_SCHED_PERM_SEED=<perm> to reproduce a given test's schedule.
  local n="$1" crc
  crc=$(printf '%s' "$n" | cksum | cut -d' ' -f1)
  printf '%s\n' $(( (BASE_SEED * 1000003 + crc + ${#n}) % 1000000007 ))
}


# Discover every *-p-* ELF in the isa dir (excludes dump/dis/unstripped).
mapfile -t TESTS < <(
  ls "$ISA_DIR" | grep -E '(^|-)p-' | \
  grep -vE '\.(dump|dis)$' | \
  grep -vE '\.unstripped$'
)

# Optional deterministic shard: PYO3_SHARD="k/n" keeps every n-th test (k is
# 1-based). Used by CI to split one suite across several runners.
if [ -n "${PYO3_SHARD:-}" ]; then
  SH_K="${PYO3_SHARD%%/*}"; SH_N="${PYO3_SHARD##*/}"
  if ! [[ "$SH_K" =~ ^[0-9]+$ ]] || ! [[ "$SH_N" =~ ^[0-9]+$ ]] \
     || [ "$SH_K" -lt 1 ] || [ "$SH_N" -lt 1 ] || [ "$SH_K" -gt "$SH_N" ]; then
    echo "Invalid PYO3_SHARD='$PYO3_SHARD' (expected k/n with 1 <= k <= n)" >&2
    exit 2
  fi
  SH_OUT=()
  for (( i = 0; SH_N * i + SH_K - 1 < ${#TESTS[@]}; i++ )); do
    SH_OUT+=("${TESTS[$(( SH_N * i + SH_K - 1 ))]}")
  done
  TESTS=("${SH_OUT[@]}")
fi

run_one() {
  local name="$1"
  # Q15 xfail(NOTRUN) class (plan-set 2026-11-11 P6 / ruling Q7): on the
  # cachehier TB this test is reported but NEVER run -- stale I$ fetch
  # without fence.i is CORRECT (Q15), so a run can only ever TIMEOUT and
  # burn the wall cap. Emit the result row here, at the dispatch point, so
  # no worker process is spawned (0 wall cost) and exactly one row per test
  # flows through the tee below (run_cosim_all.sh "reported, never run"
  # precedent). The default TB still runs it (it PASSes there).
  if [ "$TB_NAME" = "cachehier" ]; then
    case "$name" in
      rv64uziccid-p-ziccid)
        printf "%-30s XFAIL-NOTRUN (0s)%s\n" "$name" "$TBTOK"
        return 0
        ;;
    esac
  fi
  # TEST_DISCOVERY_ONLY=1: dispatch dry-run (validation aid -- test-infra
  # mechanics). Print what would be spawned; never start the worker.
  if [ -n "${TEST_DISCOVERY_ONLY:-}" ]; then
    printf "%-30s WOULD-RUN%s\n" "$name" "$TBTOK"
    return 0
  fi
  local elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then printf "%-30s MISSING%s\n" "$name" "$TBTOK"; return 0; fi
  local cap="$MAX_CYCLES"
  # The per-test caps below are DEFAULT-TB measurements. Under the cachehier TB
  # every test burns more cycles (real line fills + TLB walks), so applying them
  # would manufacture cycle TIMEOUTs -- cachehier runs use the flat cap (the
  # pytest ISA suite precedent).
  if [ "$TB_NAME" = "default" ]; then
    case "$name" in
      rv64ui-p-fence_i) cap="$FENCE_I_CYCLES" ;;
      rv64ui-p-ma_data) cap="$MA_DATA_CYCLES" ;;
      rv64ua-p-lrsc)    cap="$LRSC_CYCLES" ;;
      rv64uzfp-p-*)     cap="$VV_CYCLES" ;;
      rv64uz-p-f*)      cap="$VV_CYCLES" ;;
    esac
  fi
  local t0 t1 el out rc cyc res perf ext ptok perm permargs
  t0=$(date +%s)
  # Per-test schedule-permutation seed (det=1 always). PYO3_SCHED_PERM=0
  # disables the permutation (det-only). The recorded perm reproduces this
  # test's schedule via PYMTL3_SCHED_PERM_SEED=<perm>.
  perm=""
  # Schedule mode (see run_cosim_all.sh for the full rationale, #57/#67):
  # `pinned` keeps det base order (+ optional per-test perm); `nondet` unsets
  # both so pymtl3's set-iteration order -- the family a permuted-pinned sweep
  # provably cannot reach -- is what actually runs.
  permargs=()
  if [ "${PYO3_SCHED_MODE:-pinned}" = "pinned" ]; then
    permargs=(PYMTL3_DETERMINISTIC_SCHED=1)
    if [ "${PYO3_SCHED_PERM:-1}" != "0" ]; then
      perm="$(perm_seed "$name")"
      permargs+=("PYMTL3_SCHED_PERM_SEED=$perm")
    fi
  else
    permargs=(-u PYMTL3_DETERMINISTIC_SCHED -u PYMTL3_SCHED_PERM_SEED)
  fi
  # Capture the WHOLE worker stdout (not just the tail): the worker emits the
  # RESULT line last, preceded by a machine-readable `PERF <k=v,...>` group
  # line on a halted (PASS/FAIL) run. We reduce it to ONE atomic line per test
  # below, appending the perf keys as a `perf=` tail token.
  out=$(env "${permargs[@]}" SCHED_ORDER_RECORD=1 timeout "$TIMEOUT" python3 "$WORKER" "$name" --max-cycles "$cap" ${L2FLAG:+--l2 "$L2FLAG"} ${L2TYPEFLAG:+--cpred-l2-type "$L2TYPEFLAG"} 2>&1)
  rc=$?
  t1=$(date +%s); el=$((t1-t0))
  # Schedule identity folded into the same token (see run_cosim_all.sh): a PASS
  # row that names its order is what makes a pinned/nondet comparison possible.
  # Must be read AFTER the run -- this line sat above `out=` for a full CI cycle
  # and silently recorded no order on any -p- row (#67, run 37410127787).
  local ohash
  ohash=$(printf '%s\n' "$out" | grep -m1 -oE '^SCHED_ORDER hash=[0-9a-f]+')
  ohash=${ohash#SCHED_ORDER hash=}
  ptok=""
  [ -n "$perm" ] && ptok=" perm=$perm"
  [ -n "$ohash" ] && ptok="$ptok order=$ohash"
  # Last RESULT / PERF lines (a mid-stream ERROR traceback is on stderr, so the
  # final RESULT is authoritative when present).
  res=$(printf '%s\n' "$out" | grep '^RESULT ' | tail -1)
  perf=$(printf '%s\n' "$out" | grep '^PERF ' | tail -1)
  # 2A.7: the worker prints `EXC <type>: <msg>` to stderr before its ERROR
  # RESULT line. The row used to carry only the RESULT, so an ERROR named no
  # cause -- and an ERROR set that cannot be read is unattributable, which is
  # exactly the dead end the first armed -p- run hit (16 ERRORs, no text).
  exc=$(printf '%s\n' "$out" | grep '^EXC ' | tail -1)
  ext=""
  if [ -n "$perf" ]; then ext=" perf=${perf#PERF }"; fi
  cyc=$(printf '%s\n' "$res" | grep -oE "cycles=[0-9]+" | cut -d= -f2)
  # $TBTOK (empty for the default TB) tails every row, so a cachehier row can
  # never be read as a default-TB baseline row. It is a pure tail append: the
  # pre-existing fields keep their order and shape byte-for-byte.
  if [ "$rc" -eq 124 ]; then
    printf "%-30s TIMEOUT-ERR (%ds)%s%s\n" "$name" "$el" "$ptok" "$TBTOK"
  elif printf '%s\n' "$res" | grep -q "status=PASS"; then
    printf "%-30s PASS (%ds) cyc=%s%s%s%s\n" "$name" "$el" "$cyc" "$ptok" "$ext" "$TBTOK"
  elif printf '%s\n' "$res" | grep -q "status=TIMEOUT"; then
    printf "%-30s TIMEOUT (%ds)%s%s\n" "$name" "$el" "$ptok" "$TBTOK"
  elif printf '%s\n' "$res" | grep -q "status=ERROR"; then
    printf "%-30s ERROR (%ds): %s%s %s%s\n" "$name" "$el" "$res" "$ptok" "$exc" "$TBTOK"
  elif [ -n "$res" ]; then
    printf "%-30s FAIL (%ds): %s%s%s%s\n" "$name" "$el" "$res" "$ptok" "$ext" "$TBTOK"
  else
    # No RESULT (worker died / malformed): keep the raw output for the tail.
    printf "%-30s FAIL (%ds): %s%s%s\n" "$name" "$el" "$out" "$ptok" "$TBTOK"
  fi
}
export -f run_one
export -f perm_seed
export WORKER ISA_DIR MAX_CYCLES TIMEOUT FENCE_I_CYCLES MA_DATA_CYCLES \
       LRSC_CYCLES VV_CYCLES PYMTL3_SEED PYTHONHASHSEED PYO3_PYMTL3_COPY L2FLAG L2TYPEFLAG \
       BASE_SEED PYO3_SCHED_PERM PYO3_SCHED_MODE TB_NAME TBTOK

echo "=== FULL STATUS.MD REGRESSION (canonical, PYMTL3_SEED=0 PYTHONHASHSEED=0, PYO3_PYMTL3_COPY=${PYO3_PYMTL3_COPY:-<unset/canonical>}) ==="
echo "tests=$((${#TESTS[@]}+0)) timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES} jobs=${JOBS} shard=${PYO3_SHARD:-<none>} perm_base=${BASE_SEED} det=1 l2=${L2FLAG:-<off: one-cycle config>} l2type=${L2TYPEFLAG:-gshare} ic_rand=${PYO3_IC_RAND:-0} ic_rand_seed=${PYO3_IC_RAND_SEED:-1} ic_cap=${PYO3_IC_MAX_OUTSTANDING:-0} tb=${TB_NAME}"
echo ""

TMP_RESULTS="$(mktemp "$PYO3/.regression_results.XXXXXX")"
trap 'rm -f "$TMP_RESULTS"' EXIT

printf "%s\n" "${TESTS[@]}" \
  | xargs -P "$JOBS" -n 1 bash -c 'run_one "$1"' _ 2>&1 | tee "$TMP_RESULTS"

# Dry-run: the lines above are dispatch markers, not results -- skip the
# summary arithmetic and the results persist.
if [ -n "${TEST_DISCOVERY_ONLY:-}" ]; then
  echo ""
  echo "(TEST_DISCOVERY_ONLY=1: dispatch dry-run, no summary)"
  exit 0
fi

echo ""
echo "=== SUMMARY ==="

NPASS=$(grep -c "PASS (" "$TMP_RESULTS")
NTIME=$(grep -cE "TIMEOUT(-ERR)? \(" "$TMP_RESULTS")
NTE=$(grep -c "TIMEOUT-ERR (" "$TMP_RESULTS")
NERR=$(grep -c "ERROR (" "$TMP_RESULTS")
NMISS=$(grep -c "MISSING" "$TMP_RESULTS")
NXFAIL=$(grep -c "XFAIL-NOTRUN (" "$TMP_RESULTS")
# xfail(NOTRUN) rows count as NEITHER pass NOR failure (Q15): subtract them
# like MISSING so they never land in NFAIL, and keep them out of FAIL_LIST.
NFAIL=$(( $((${#TESTS[@]}+0)) - NPASS - NTIME - NERR - NMISS - NXFAIL ))
[ "$NFAIL" -lt 0 ] && NFAIL=0

FAIL_LIST=$(grep -vE " PASS \(|MISSING|XFAIL-NOTRUN \(" "$TMP_RESULTS" | awk '{printf "%s ", $1}')

echo "PASS: $NPASS  FAIL: $NFAIL  TIMEOUT: $((NTIME-NTE)) cycle + $NTE wall (TIMEOUT-ERR)  ERROR: $NERR  MISSING: $NMISS  XFAIL-NOTRUN: $NXFAIL  (total=$((${#TESTS[@]}+0)))"
echo ""
echo "FAIL/TIME/ERR: $FAIL_LIST"

# CI hands the per-test lines to make_ci_report.py, which merges every job into
# one report. Only written when PYO3_RESULTS_FILE is set, so a local run is
# unchanged (and the TMP_RESULTS trap above still cleans up after itself).
persist_results() {
  [ -z "${PYO3_RESULTS_FILE:-}" ] && return 0
  mkdir -p "$(dirname "$PYO3_RESULTS_FILE")" || return 0
  # The tested gem5 commit: this runner runs inside the gem5 checkout (CI sets
  # working-directory: src/cpu/pyo3 on the workspace-root gem5 clone), so git
  # HEAD here is the tree these results were produced against. make_ci_report.py
  # prefers this header for the report's Commit row (GITHUB_SHA is a reserved
  # env var that cannot be overridden on the report job -- it names the pyo3-ci
  # repo's own commit, not the tested gem5 commit).
  GEM5_SHA="$(git rev-parse HEAD 2>/dev/null || true)"
  GEM5_REF="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  {
    echo "# suite=${PYO3_SUITE_NAME:-p-}"
    # Only for the non-default TB: the default-TB results file must stay
    # byte-identical (an unlabelled file IS a default-TB file).
    [ "$TB_NAME" != "default" ] && echo "# tb=${TB_NAME}"
    echo "# sched_mode=${PYO3_SCHED_MODE:-pinned}"
    echo "# l2=${L2FLAG:-0}"
    echo "# ic_rand=${PYO3_IC_RAND:-0}"
    echo "# ic_rand_seed=${PYO3_IC_RAND_SEED:-1}"
    echo "# ic_cap=${PYO3_IC_MAX_OUTSTANDING:-0}"
    echo "# shard=${PYO3_SHARD:-none}"
    echo "# base_seed=${BASE_SEED}"
    if [ -n "$GEM5_SHA" ]; then
      echo "# gem5_sha=${GEM5_SHA}"
      echo "# gem5_ref=${GEM5_REF:-unknown}"
    fi
    cat "$TMP_RESULTS"
  } > "$PYO3_RESULTS_FILE"
  echo "results written to $PYO3_RESULTS_FILE"
}
persist_results

exit $(( NFAIL + NTIME + NERR + NMISS > 0 ? 1 : 0 ))

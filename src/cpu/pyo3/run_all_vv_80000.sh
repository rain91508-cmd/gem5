#!/bin/bash
# Run all rv64*-v-* (Sv39 virtual-memory variant) tests with per-test process
# isolation, deterministic scheduling, and PARALLEL execution.
#
# The -v- suite PASSES functionally but the demand-paging evict→memcmp loop
# mispredicts every iteration (mid-block-branch bpred gap, DEFERRED TODO), so
# each test needs ~35K-40K cycles. VV_CYCLES raises the cap (lrsc precedent);
# a future bpred fix will drop this to the standard cap.
#
# Parallelism: default jobs = all available cores. Override with -j N, or the
# VV_MAX_JOBS env var, or pass -j 1 for a serial run. Sharding: set
# PYO3_SHARD="k/n" to run only every n-th test (1-based k) so several machines
# can split one suite deterministically. Each test runs in its own
# process (the worker writes no shared files — parallel-safe). Result lines
# from concurrent workers are serialized to the log with flock so the per-test
# output stays intact; the tail is the usual per-test line, so grepping the log
# works the same as the serial runners.
#
# Usage: ./run_all_vv_80000.sh [timeout_per_test] [max_cycles_default] [-j N]
cd "$(dirname "$0")"
PYO3="$(pwd)"
ISA_DIR="$PYO3/riscv-tests/isa"
[ -n "${PYO3_PYMTL3_COPY:-}" ] && export PYO3_PYMTL3_COPY
WORKER="$PYO3/_run_one_test_worker.py"

# Parse flags and positionals cleanly: first pass flags, then first two numeric
# positionals are timeout and max_cycles (compat with serial runners).
TIMEOUT=1800
MAX_CYCLES=20000
JOBS=""
POSITIONALS=()
# We need to parse $@ manually since we want to consume -j N pairs.
set -- "$@"
while [ $# -gt 0 ]; do
  case "$1" in
    -j)
      if [ -n "${2:-}" ] && [[ "$2" =~ ^[0-9]+$ ]]; then JOBS="$2"; shift 2; else shift; fi
      ;;
    -j*) JOBS="${1#-j}"; shift ;;
    *) POSITIONALS+=("$1"); shift ;;
  esac
done
# Apply first two positionals only
if [ ${#POSITIONALS[@]} -ge 1 ]; then TIMEOUT="${POSITIONALS[0]}"; fi
if [ ${#POSITIONALS[@]} -ge 2 ]; then MAX_CYCLES="${POSITIONALS[1]}"; fi

# Default jobs = all available cores; env VV_MAX_JOBS or -j override.
if [ -z "$JOBS" ]; then
  JOBS="${VV_MAX_JOBS:-$(nproc 2>/dev/null || echo 1)}"
fi
if [ "$JOBS" -lt 1 ]; then JOBS=1; fi

# The -v- tests PASS at ~35K-40K cycles (evict/memcmp loop, mid-block bpred
# deferred). Under SV39 VM memory ops are ~3-5x slower; raise the cap to 200K
# to cover the slow tail (fcvt_w@85K, ma_data@98K, fadd@56K, rvc@68K).
# A future bpred mid-block fix will drop this to the standard cap.
# NOTE: rv64ui-v-ld_st is known to loop past 200K under -v- (separate bug —
# see status.md). rv64uziccid-v-ziccid needs 270K under the Site-B pyisa fix
# (see ZICCID_CYCLES below) but PASSes there — no longer a "known loop".
VV_CYCLES=200000

# rv64uziccid-v-ziccid under the Site-B pyisa hi-VA branch fix runs its memcmp
# correctly (full 512-word loop) and PASSes @~261,593 (was TO@220K before the
# fix's truncation bug was removed). Raise only this test's cap; the rest stay
# at VV_CYCLES. Plan-set 2026-09-08-plan-set-vv-timeout-family.md.
# Q15 xfail(NOTRUN) class (plan-set 2026-11-11 P6, ruling Q7): under the
# cachehier TB (PYO3_TB=cachehier) rv64uziccid-v-ziccid is NOT spawned --
# without fence.i the Ziccid eventuality spin can never see the patched
# instruction through a real I$ (stale fetch is CORRECT, Q15) -- one
# XFAIL-NOTRUN result row is emitted instead (0 wall cost), the
# run_cosim_all.sh "SKIPPED, reported, never run" precedent. Under the
# default TB it still runs (PASSes, cap below).
ZICCID_CYCLES=270000

TESTS=(
  rv64ui-v-add rv64ui-v-addi rv64ui-v-addiw rv64ui-v-addw
  rv64ui-v-sub rv64ui-v-subw
  rv64ui-v-and rv64ui-v-andi
  rv64ui-v-or rv64ui-v-ori
  rv64ui-v-xor rv64ui-v-xori
  rv64ui-v-slt rv64ui-v-slti rv64ui-v-sltu rv64ui-v-sltiu
  rv64ui-v-sll rv64ui-v-slli rv64ui-v-slliw rv64ui-v-sllw
  rv64ui-v-srl rv64ui-v-srli rv64ui-v-srliw rv64ui-v-srlw
  rv64ui-v-sra rv64ui-v-srai rv64ui-v-sraiw rv64ui-v-sraw
  rv64ui-v-lui rv64ui-v-auipc
  rv64ui-v-beq rv64ui-v-bge rv64ui-v-bgeu
  rv64ui-v-blt rv64ui-v-bltu rv64ui-v-bne
  rv64ui-v-jal rv64ui-v-jalr
  rv64ui-v-lb rv64ui-v-lbu rv64ui-v-lh rv64ui-v-lhu
  rv64ui-v-lw rv64ui-v-lwu rv64ui-v-ld
  rv64ui-v-sb rv64ui-v-sh rv64ui-v-sw rv64ui-v-sd
  rv64ui-v-ld_st rv64ui-v-st_ld
  rv64ui-v-simple rv64ui-v-fence_i rv64ui-v-ma_data
  rv64um-v-mul rv64um-v-mulh rv64um-v-mulhsu rv64um-v-mulhu
  rv64um-v-div rv64um-v-divu rv64um-v-rem rv64um-v-remu
  rv64um-v-mulw rv64um-v-divw rv64um-v-divuw rv64um-v-remw rv64um-v-remuw
  rv64uc-v-rvc
  rv64ua-v-amoadd_d rv64ua-v-amoadd_w
  rv64ua-v-amoand_d rv64ua-v-amoand_w
  rv64ua-v-amomax_d rv64ua-v-amomaxu_d rv64ua-v-amomaxu_w rv64ua-v-amomax_w
  rv64ua-v-amomin_d rv64ua-v-amominu_d rv64ua-v-amominu_w rv64ua-v-amomin_w
  rv64ua-v-amoor_d rv64ua-v-amoor_w
  rv64ua-v-amoswap_d rv64ua-v-amoswap_w
  rv64ua-v-amoxor_d rv64ua-v-amoxor_w
  rv64ua-v-lrsc
  rv64uf-v-fadd rv64uf-v-fclass rv64uf-v-fcmp rv64uf-v-fcvt rv64uf-v-fcvt_w
  rv64uf-v-fdiv rv64uf-v-fmadd rv64uf-v-fmin rv64uf-v-ldst rv64uf-v-move
  rv64uf-v-recoding
  rv64ud-v-fadd rv64ud-v-fclass rv64ud-v-fcmp rv64ud-v-fcvt rv64ud-v-fcvt_w
  rv64ud-v-fdiv rv64ud-v-fmadd rv64ud-v-fmin rv64ud-v-ldst rv64ud-v-move
  rv64ud-v-recoding rv64ud-v-structural
  rv64uzba-v-* rv64uzbb-v-* rv64uzbc-v-* rv64uzbkb-v-* rv64uzbkx-v-*
  rv64uzbs-v-* rv64uzfh-v-* rv64uzicond-v-* rv64uziccid-v-*
)

# Expand any wildcards in TESTS to the concrete ELF basenames.
CONCRETE=()
for pat in "${TESTS[@]}"; do
  if [[ "$pat" == *"*"* ]]; then
    for f in "$ISA_DIR"/$pat; do
      # Exclude disassembly dumps (match .dump/.dis) from the wildcard set.
      [[ "$(basename "$f")" == *.dump || "$(basename "$f")" == *.dis ]] && continue
      [ -f "$f" ] && CONCRETE+=("$(basename "$f")")
    done
  else
    CONCRETE+=("$pat")
  fi
done
# De-dup preserving order
declare -A SEEN
TESTS=()
for t in "${CONCRETE[@]}"; do
  [ -z "${SEEN[$t]:-}" ] && { TESTS+=("$t"); SEEN[$t]=1; }
done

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

export PYMTL3_SEED=0
export PYTHONHASHSEED=0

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

echo "=== rv64*-v-* regression (PYMTL3_SEED=0 PYTHONHASHSEED=0, sched_mode=${PYO3_SCHED_MODE:-pinned}, perm_base=${BASE_SEED}) ==="
echo "timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES} (vv=${VV_CYCLES}) jobs=${JOBS}"
echo "tests: ${#TESTS[@]} shard=${PYO3_SHARD:-<none>}"
echo ""

# Each worker prints exactly ONE result line to stdout; xargs -P collects them
# concurrently and streams them to stdout (progressive). Since each line is well
# under PIPE_BUF (4096B), writes are atomic — no interleaving or flock needed.
# A temp file captures the lines for the post-hoc summary tally.
TMP_RESULTS="$(mktemp "$PYO3/.vv_results.XXXXXX")"

run_one() {
  local name="$1"
  # Q15 xfail(NOTRUN) class (plan-set 2026-11-11 P6 / ruling Q7): on the
  # cachehier TB this test is reported but NEVER run (stale I$ fetch without
  # fence.i is CORRECT, Q15 -- a run can only TIMEOUT and burn the wall cap).
  # Emit the result row at the dispatch point: no worker spawned, 0 wall
  # cost, exactly one row per test through the tee below. Default TB runs it.
  if [ "${PYO3_TB:-}" = "cachehier" ]; then
    case "$name" in
      rv64uziccid-v-ziccid)
        printf "%-30s XFAIL-NOTRUN (0s)\n" "$name"
        return 0
        ;;
    esac
  fi
  # TEST_DISCOVERY_ONLY=1: dispatch dry-run (validation aid -- test-infra
  # mechanics). Print what would be spawned; never start the worker.
  if [ -n "${TEST_DISCOVERY_ONLY:-}" ]; then
    printf "%-30s WOULD-RUN\n" "$name"
    return 0
  fi
  local elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then
    printf "%-30s MISSING\n" "$name"
    return 0
  fi
  local cap="$VV_CYCLES"
  # Per-test cap override (lrsc precedent): ziccid-v needs 270K under the
  # Site-B pyisa fix (PASS@~261,593). All other tests stay at VV_CYCLES.
  [ "$name" = "rv64uziccid-v-ziccid" ] && cap="$ZICCID_CYCLES"
  local t0 t1 el out rc cyc res perf ext ptok perm permargs ohash
  t0=$(date +%s)
  # Schedule mode (same law as run_regression_status.sh / run_cosim_all.sh, see
  # #57/#67). `pinned` is the historical behavior: det base order, plus a
  # per-test permutation seed unless PYO3_SCHED_PERM=0. `nondet` UNSETS both so
  # pymtl3's set/dict-iteration order -- the one family a permuted-pinned sweep
  # provably cannot reach -- is what actually runs. Explicit -u because these
  # vars may be exported by the caller or a parent shard, and a leaked value
  # would silently make the coverage shard run the pinned schedules.
  perm=""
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
  out=$(env "${permargs[@]}" SCHED_ORDER_RECORD=1 timeout "$TIMEOUT" python3 "$WORKER" "$name" --max-cycles "$cap" 2>&1)
  rc=$?
  t1=$(date +%s)
  el=$((t1-t0))
  # Fold this run's schedule identity into the same token the perm already
  # occupies, so EVERY row (PASS or FAIL) names the order it ran under.
  ohash=$(printf '%s\n' "$out" | grep -m1 -oE '^SCHED_ORDER hash=[0-9a-f]+')
  ohash=${ohash#SCHED_ORDER hash=}
  ptok=""
  [ -n "$perm" ] && ptok=" perm=$perm"
  [ -n "$ohash" ] && ptok="$ptok order=$ohash"
  # Last RESULT / PERF lines (a mid-stream ERROR traceback is on stderr, so the
  # final RESULT is authoritative when present).
  res=$(printf '%s\n' "$out" | grep '^RESULT ' | tail -1)
  perf=$(printf '%s\n' "$out" | grep '^PERF ' | tail -1)
  ext=""
  if [ -n "$perf" ]; then ext=" perf=${perf#PERF }"; fi
  cyc=$(printf '%s\n' "$res" | grep -oE "cycles=[0-9]+" | cut -d= -f2)
  if [ "$rc" -eq 124 ]; then
    # Wall-clock kill by `timeout` (CI contention), NOT a cycle-cap deadlock.
    printf "%-30s TIMEOUT-ERR (%ds)%s\n" "$name" "$el" "$ptok"
  elif printf '%s\n' "$res" | grep -q "status=PASS"; then
    printf "%-30s PASS (%ds) cyc=%s%s%s\n" "$name" "$el" "$cyc" "$ptok" "$ext"
  elif printf '%s\n' "$res" | grep -q "status=TIMEOUT"; then
    printf "%-30s TIMEOUT (%ds)%s\n" "$name" "$el" "$ptok"
  elif printf '%s\n' "$res" | grep -q "status=ERROR"; then
    printf "%-30s ERROR (%ds): %s%s\n" "$name" "$el" "$res" "$ptok"
  elif [ -n "$res" ]; then
    printf "%-30s FAIL (%ds): %s%s%s\n" "$name" "$el" "$res" "$ptok" "$ext"
  else
    # No RESULT (worker died / malformed): keep the raw output for the tail.
    printf "%-30s FAIL (%ds): %s%s\n" "$name" "$el" "$out" "$ptok"
  fi
}
export -f run_one
export -f perm_seed
export WORKER ISA_DIR VV_CYCLES ZICCID_CYCLES TIMEOUT PYMTL3_SEED PYTHONHASHSEED BASE_SEED PYO3_SCHED_PERM PYO3_SCHED_MODE

# Fan out with xargs -P (one worker process per test; -n 1 per invocation so a
# crash in one test cannot take down the batch). No -I{} flag (conflicts with -n).
# xargs -n 1 invokes the command once per line, appending the line as an argument.
# tee streams results to stdout (progressive) AND captures them for the summary.
printf "%s\n" "${TESTS[@]}" | xargs -P "$JOBS" -n 1 bash -c 'run_one "$1"' _ 2>&1 | tee "$TMP_RESULTS"

# Dry-run: the lines above are dispatch markers, not results -- skip the
# summary arithmetic and the results persist.
if [ -n "${TEST_DISCOVERY_ONLY:-}" ]; then
  echo ""
  echo "(TEST_DISCOVERY_ONLY=1: dispatch dry-run, no summary)"
  rm -f "$TMP_RESULTS"
  exit 0
fi

echo ""
echo "=== SUMMARY ==="

NPASS=$(grep -c "PASS (" "$TMP_RESULTS")
NFAIL=$(grep -cE "FAIL \(|ERROR \(" "$TMP_RESULTS")
# Widen to TIMEOUT(-ERR)? so a relabeled WALL kill (TIMEOUT-ERR) is counted as a
# timeout and fails the gate — otherwise a CI wall-kill would match no counter
# and the suite would report green.
NTIME=$(grep -cE "TIMEOUT(-ERR)? \(" "$TMP_RESULTS")
NTE=$(grep -c "TIMEOUT-ERR (" "$TMP_RESULTS")
NMISS=$(grep -c "MISSING" "$TMP_RESULTS")
NERR=$(grep -c "ERROR (" "$TMP_RESULTS")
# xfail(NOTRUN) rows (Q15): reported but never run -- count neither pass nor
# failure; they match no fail pattern above and stay out of the lists below.
NXFAIL=$(grep -c "XFAIL-NOTRUN (" "$TMP_RESULTS")

FAIL_LIST=$(awk '/FAIL \(|ERROR \(/ {printf "%s ", $1}' "$TMP_RESULTS")
TIME_LIST=$(awk '/TIMEOUT(-ERR)? \(/ {printf "%s ", $1}' "$TMP_RESULTS")

echo "PASS: $NPASS  FAIL: $NFAIL  TIMEOUT: $((NTIME-NTE)) cycle + $NTE wall (TIMEOUT-ERR)  ERROR: $NERR  MISSING: $NMISS  XFAIL-NOTRUN: $NXFAIL"
echo ""
[ -n "$FAIL_LIST" ] && echo "FAIL: $FAIL_LIST"
[ -n "$TIME_LIST" ] && echo "TIME: $TIME_LIST"

# CI hands the per-test lines to make_ci_report.py (see the -p- runner). Only
# written when PYO3_RESULTS_FILE is set, so local runs are unchanged.
if [ -n "${PYO3_RESULTS_FILE:-}" ]; then
  # The tested gem5 commit: the runner runs inside the gem5 checkout (CI sets
  # working-directory: src/cpu/pyo3 on the workspace-root gem5 clone), so git
  # HEAD here is the tree these results were produced against. make_ci_report.py
  # prefers this header for the report's Commit row (GITHUB_SHA is a reserved
  # env var that cannot be overridden on the report job -- it names the pyo3-ci
  # repo's own commit, not the tested gem5 commit).
  GEM5_SHA="$(git rev-parse HEAD 2>/dev/null || true)"
  GEM5_REF="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
  mkdir -p "$(dirname "$PYO3_RESULTS_FILE")" && {
    echo "# suite=${PYO3_SUITE_NAME:-v-}"
    echo "# sched_mode=${PYO3_SCHED_MODE:-pinned}"
    echo "# shard=${PYO3_SHARD:-none}"
    echo "# base_seed=${BASE_SEED}"
    if [ -n "$GEM5_SHA" ]; then
      echo "# gem5_sha=${GEM5_SHA}"
      echo "# gem5_ref=${GEM5_REF:-unknown}"
    fi
    cat "$TMP_RESULTS"
  } > "$PYO3_RESULTS_FILE" && echo "results written to $PYO3_RESULTS_FILE"
fi

rm -f "$TMP_RESULTS"

# Non-zero exit when anything did not PASS, so CI can gate on this suite.
# (NFAIL already counts the ERROR lines; the script used to end on `rm`, which
# always returned 0 and made failures look green to a caller.)
if [ "$(( NFAIL + NTIME + NMISS ))" -gt 0 ]; then
  exit 1
fi
exit 0

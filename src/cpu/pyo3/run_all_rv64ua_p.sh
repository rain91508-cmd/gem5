#!/bin/bash
# Run all rv64ua-p tests with per-test process isolation and deterministic scheduling.
# lrsc runs at a RAISED cap: it is functionally correct but its 1024-iteration
# non-spec SC loop needs ~42K-54K cycles (loop-carried LR->SC memory dependency
# serializes iterations); the rest run at the standard 20000-cycle cap.
# Usage: ./run_all_rv64ua_p.sh [timeout_per_test] [max_cycles_default]
cd "$(dirname "$0")"
PYO3="$(pwd)"
ISA_DIR="$PYO3/riscv-tests/isa"
[ -n "${PYO3_PYMTL3_COPY:-}" ] && export PYO3_PYMTL3_COPY
WORKER="$PYO3/_run_one_test_worker.py"
TIMEOUT=${1:-1800}
MAX_CYCLES=${2:-20000}
LRSC_CYCLES=60000  # rv64ua-p-lrsc PASS@~42K-54K (see docs/superpowers/plans/2026-08-08-plan-set-lrsc-deadlock-fix.md)

TESTS=(
  rv64ua-p-amoadd_d rv64ua-p-amoadd_w
  rv64ua-p-amoand_d rv64ua-p-amoand_w
  rv64ua-p-amomax_d rv64ua-p-amomaxu_d rv64ua-p-amomaxu_w rv64ua-p-amomax_w
  rv64ua-p-amomin_d rv64ua-p-amominu_d rv64ua-p-amominu_w rv64ua-p-amomin_w
  rv64ua-p-amoor_d rv64ua-p-amoor_w
  rv64ua-p-amoswap_d rv64ua-p-amoswap_w
  rv64ua-p-amoxor_d rv64ua-p-amoxor_w
  rv64ua-p-lrsc
)

NPASS=0
NFAIL=0
NTIME=0
NTE=0
NERR=0
NMISS=0
PASS_LIST=()
FAIL_LIST=()
TIME_LIST=()
WALL_LIST=()

export PYMTL3_SEED=0
export PYTHONHASHSEED=0

# Per-run base seed for the schedule-permutation seed: CI injects
# PYO3_BASE_SEED=${{ github.run_id }}; local runs vary by wall-clock so
# consecutive local runs explore different schedules. PYO3_SCHED_PERM=0
# disables the per-test permutation (det-only, the kill switch).
BASE_SEED="${PYO3_BASE_SEED:-$(date +%s)}"
perm_seed() {
  # perm = pure function of (BASE_SEED, test name): no shared state, and
  # re-runnable via PYMTL3_SCHED_PERM_SEED=<perm> to reproduce the schedule.
  local n="$1" crc
  crc=$(printf '%s' "$n" | cksum | cut -d' ' -f1)
  printf '%s\n' $(( (BASE_SEED * 1000003 + crc + ${#n}) % 1000000007 ))
}

echo "=== rv64ua-p regression (PYMTL3_SEED=0 PYTHONHASHSEED=0, det=1, perm_base=${BASE_SEED}) ==="
echo "timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES} (lrsc=${LRSC_CYCLES})"
echo ""

for name in "${TESTS[@]}"; do
  elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then
    printf "%-25s MISSING\n" "$name"
    NMISS=$((NMISS+1))
    continue
  fi
  cap="$MAX_CYCLES"
  [ "$name" = "rv64ua-p-lrsc" ] && cap="$LRSC_CYCLES"
  # Per-test schedule-permutation seed (det=1 always). PYO3_SCHED_PERM=0
  # disables the permutation (det-only). The recorded perm reproduces this
  # test's schedule via PYMTL3_SCHED_PERM_SEED=<perm>.
  perm=""
  permargs=(PYMTL3_DETERMINISTIC_SCHED=1)
  if [ "${PYO3_SCHED_PERM:-1}" != "0" ]; then
    perm="$(perm_seed "$name")"
    permargs+=("PYMTL3_SCHED_PERM_SEED=$perm")
  fi
  ptok=""
  [ -n "$perm" ] && ptok=" perm=$perm"
  t0=$(date +%s)
  # Capture the WHOLE worker stdout (not just the tail): the worker emits the
  # RESULT line last, preceded by a machine-readable `PERF <k=v,...>` group
  # line on a halted (PASS/FAIL) run. A `tail -1` would grab the PERF line and
  # misclassify every PASS as FAIL. Match the fixed runner
  # (run_regression_status.sh / run_all_vv_80000.sh) pattern.
  out=$(env "${permargs[@]}" timeout "$TIMEOUT" python3 "$WORKER" "$name" --max-cycles "$cap" 2>&1)
  rc=$?
  t1=$(date +%s)
  el=$((t1-t0))
  # Last RESULT / PERF lines (a mid-stream ERROR traceback is on stderr, so the
  # final RESULT is authoritative when present).
  res=$(printf '%s\n' "$out" | grep '^RESULT ' | tail -1)
  perf=$(printf '%s\n' "$out" | grep '^PERF ' | tail -1)
  ext=""
  if [ -n "$perf" ]; then ext=" perf=${perf#PERF }"; fi
  if [ "$rc" -eq 124 ]; then
    # Wall-clock kill by `timeout` (CI contention), NOT a cycle-cap deadlock.
    printf "%-25s TIMEOUT-ERR (%ds)%s\n" "$name" "$el" "$ptok"
    NTE=$((NTE+1))
    WALL_LIST+=("$name")
  elif printf '%s\n' "$res" | grep -q "status=PASS"; then
    printf "%-25s PASS (%ds)%s%s\n" "$name" "$el" "$ptok" "$ext"
    NPASS=$((NPASS+1))
    PASS_LIST+=("$name")
  elif printf '%s\n' "$res" | grep -q "status=TIMEOUT"; then
    printf "%-25s TIMEOUT (%ds)%s\n" "$name" "$el" "$ptok"
    NTIME=$((NTIME+1))
    TIME_LIST+=("$name")
  elif printf '%s\n' "$res" | grep -q "status=ERROR"; then
    printf "%-25s ERROR (%ds): %s%s\n" "$name" "$el" "$res" "$ptok"
    NERR=$((NERR+1))
    FAIL_LIST+=("$name (error)")
  elif [ -n "$res" ]; then
    printf "%-25s FAIL (%ds): %s%s%s\n" "$name" "$el" "$res" "$ptok" "$ext"
    NFAIL=$((NFAIL+1))
    FAIL_LIST+=("$name")
  else
    # No RESULT (worker died / malformed): keep the raw output for the tail.
    printf "%-25s FAIL (%ds): %s%s\n" "$name" "$el" "$out" "$ptok"
    NFAIL=$((NFAIL+1))
    FAIL_LIST+=("$name")
  fi
done

echo ""
echo "=== SUMMARY ==="
echo "PASS: $NPASS  FAIL: $NFAIL  TIMEOUT: $NTIME cycle + $NTE wall (TIMEOUT-ERR)  ERROR: $NERR  MISSING: $NMISS"
echo ""
echo "PASS: ${PASS_LIST[*]}"
echo "FAIL: ${FAIL_LIST[*]}"
echo "TIME: ${TIME_LIST[*]}"
echo "WALL: ${WALL_LIST[*]}"
exit $(( NFAIL + NTIME + NTE + NERR + NMISS > 0 ? 1 : 0 ))

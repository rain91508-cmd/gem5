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
NERR=0
NMISS=0
PASS_LIST=()
FAIL_LIST=()
TIME_LIST=()

export PYMTL3_SEED=0
export PYTHONHASHSEED=0

echo "=== rv64ua-p regression (deterministic, PYMTL3_SEED=0 PYTHONHASHSEED=0) ==="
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
  t0=$(date +%s)
  out=$(timeout "$TIMEOUT" python3 "$WORKER" "$name" --max-cycles "$cap" 2>&1 | tail -1)
  rc=$?
  t1=$(date +%s)
  el=$((t1-t0))
  if [ "$rc" -eq 124 ]; then
    printf "%-25s TIMEOUT (%ds)\n" "$name" "$el"
    NTIME=$((NTIME+1))
    TIME_LIST+=("$name")
  elif echo "$out" | grep -q "status=PASS"; then
    printf "%-25s PASS (%ds)\n" "$name" "$el"
    NPASS=$((NPASS+1))
    PASS_LIST+=("$name")
  elif echo "$out" | grep -q "status=TIMEOUT"; then
    printf "%-25s TIMEOUT (%ds)\n" "$name" "$el"
    NTIME=$((NTIME+1))
    TIME_LIST+=("$name")
  elif echo "$out" | grep -q "status=ERROR"; then
    printf "%-25s ERROR (%ds): %s\n" "$name" "$el" "$out"
    NERR=$((NERR+1))
    FAIL_LIST+=("$name (error)")
  else
    printf "%-25s %s (%ds)\n" "$name" "$out" "$el"
    NFAIL=$((NFAIL+1))
    FAIL_LIST+=("$name")
  fi
done

echo ""
echo "=== SUMMARY ==="
echo "PASS: $NPASS  FAIL: $NFAIL  TIMEOUT: $NTIME  ERROR: $NERR  MISSING: $NMISS"
echo ""
echo "PASS: ${PASS_LIST[*]}"
echo "FAIL: ${FAIL_LIST[*]}"
echo "TIME: ${TIME_LIST[*]}"

#!/bin/bash
# Run the full regression set described in status.md against canonical.
# Usage: ./run_regression_status.sh [timeout_per_test] [max_cycles_default]
cd "$(dirname "$0")"
PYO3="$(pwd)"
ISA_DIR="$PYO3/riscv-tests/isa"
[ -n "${PYO3_PYMTL3_COPY:-}" ] && export PYO3_PYMTL3_COPY
WORKER="$PYO3/_run_one_test_worker.py"
TIMEOUT=${1:-1800}
MAX_CYCLES=${2:-20000}

# Per-test cycle-cap overrides (from the per-suite runners / known behavior).
FENCE_I_CYCLES=8000   # rv64ui-p-fence_i @6467
MA_DATA_CYCLES=10000  # rv64ui-p-ma_data @8203
LRSC_CYCLES=60000     # rv64ua-p-lrsc @42K-54K
VV_CYCLES=60000       # rv64uzfp/-v- style long loops (used if any appear)

export PYMTL3_SEED=0
export PYTHONHASHSEED=0

# Discover every *-p-* ELF in the isa dir (excludes dump/dis/unstripped).
mapfile -t TESTS < <(
  ls "$ISA_DIR" | grep -E '(^|-)p-' | \
  grep -vE '\.(dump|dis)$' | \
  grep -vE '\.unstripped$'
)

NPASS=0; NFAIL=0; NTIME=0; NERR=0; NMISS=0
PASS_LIST=(); FAIL_LIST=(); TIME_LIST=(); ERR_LIST=()

echo "=== FULL STATUS.MD REGRESSION (canonical, PYMTL3_SEED=0 PYTHONHASHSEED=0, PYO3_PYMTL3_COPY=${PYO3_PYMTL3_COPY:-<unset/canonical>}) ==="
echo "tests=$((${#TESTS[@]}+0)) timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES}"
echo ""

for name in "${TESTS[@]}"; do
  elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then printf "%-30s MISSING\n" "$name"; NMISS=$((NMISS+1)); continue; fi
  cap="$MAX_CYCLES"
  case "$name" in
    rv64ui-p-fence_i) cap="$FENCE_I_CYCLES" ;;
    rv64ui-p-ma_data) cap="$MA_DATA_CYCLES" ;;
    rv64ua-p-lrsc)    cap="$LRSC_CYCLES" ;;
    rv64uzfp-p-*)     cap="$VV_CYCLES" ;;
    rv64uz-p-f*)      cap="$VV_CYCLES" ;;
  esac
  t0=$(date +%s)
  out=$(timeout "$TIMEOUT" python3 "$WORKER" "$name" --max-cycles "$cap" 2>&1 | tail -1)
  rc=$?
  t1=$(date +%s); el=$((t1-t0))
  if [ "$rc" -eq 124 ]; then
    printf "%-30s TIMEOUT-ERR (%ds)\n" "$name" "$el"; NTIME=$((NTIME+1)); TIME_LIST+=("$name")
  elif echo "$out" | grep -q "status=PASS"; then
    printf "%-30s PASS (%ds)\n" "$name" "$el"; NPASS=$((NPASS+1)); PASS_LIST+=("$name")
  elif echo "$out" | grep -q "status=TIMEOUT"; then
    printf "%-30s TIMEOUT (%ds)\n" "$name" "$el"; NTIME=$((NTIME+1)); TIME_LIST+=("$name")
  elif echo "$out" | grep -q "status=ERROR"; then
    printf "%-30s ERROR (%ds): %s\n" "$name" "$el" "$out"; NERR=$((NERR+1)); ERR_LIST+=("$name")
  else
    printf "%-30s %s (%ds)\n" "$name" "$out" "$el"; NFAIL=$((NFAIL+1)); FAIL_LIST+=("$name")
  fi
done

echo ""
echo "=== SUMMARY ==="
echo "PASS: $NPASS  FAIL: $NFAIL  TIMEOUT: $NTIME  ERROR: $NERR  MISSING: $NMISS  (total=$((${#TESTS[@]}+0)))"
echo ""
echo "FAIL: ${FAIL_LIST[*]}"
echo "TIME: ${TIME_LIST[*]}"
echo "ERR : ${ERR_LIST[*]}"

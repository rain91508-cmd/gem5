#!/bin/bash
# Run all rv64ui-p tests with per-test process isolation and deterministic scheduling.
# Usage: ./run_all_rv64ui_p.sh [timeout_per_test] [max_cycles]
cd "$(dirname "$0")"
PYO3="$(pwd)"
ISA_DIR="$PYO3/riscv-tests/isa"
# Forward an isolated-model copy if the caller set one (see make_pymtl3_copy.sh).
# When unset, the worker/runner fall back to the canonical pymtl3/ source.
[ -n "${PYO3_PYMTL3_COPY:-}" ] && export PYO3_PYMTL3_COPY
WORKER="$PYO3/_run_one_test_worker.py"
TIMEOUT=${1:-1800}
MAX_CYCLES=${2:-5000}
# fence_i runs at a RAISED cap: it is functionally correct but needs ~6.5K
# cycles (its fence+store+load loop is inherently long), so the default 5K
# cap would false-TIMEOUT it. PASS@6467 (see run_all_rv64ui_p.sh).
FENCE_I_CYCLES=8000
# ma_data likewise needs ~10.3K cycles (load-to-use race stress loop);
# PASS@10346 measured 2026-11-24, schedule-insensitive (prior calibrations 8203/9854).
MA_DATA_CYCLES=16000

TESTS=(
  rv64ui-p-add rv64ui-p-addi rv64ui-p-addiw rv64ui-p-addw
  rv64ui-p-sub rv64ui-p-subw
  rv64ui-p-and rv64ui-p-andi
  rv64ui-p-or rv64ui-p-ori
  rv64ui-p-xor rv64ui-p-xori
  rv64ui-p-slt rv64ui-p-slti rv64ui-p-sltu rv64ui-p-sltiu
  rv64ui-p-sll rv64ui-p-slli rv64ui-p-slliw rv64ui-p-sllw
  rv64ui-p-srl rv64ui-p-srli rv64ui-p-srliw rv64ui-p-srlw
  rv64ui-p-sra rv64ui-p-srai rv64ui-p-sraiw rv64ui-p-sraw
  rv64ui-p-lui rv64ui-p-auipc
  rv64ui-p-beq rv64ui-p-bge rv64ui-p-bgeu
  rv64ui-p-blt rv64ui-p-bltu rv64ui-p-bne
  rv64ui-p-jal rv64ui-p-jalr
  rv64ui-p-lb rv64ui-p-lbu rv64ui-p-lh rv64ui-p-lhu
  rv64ui-p-lw rv64ui-p-lwu rv64ui-p-ld
  rv64ui-p-sb rv64ui-p-sh rv64ui-p-sw rv64ui-p-sd
  rv64ui-p-ld_st rv64ui-p-st_ld
  rv64ui-p-simple
  rv64ui-p-ma_data
  rv64ui-p-fence_i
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

echo "=== rv64ui-p regression (PYMTL3_SEED=0 PYTHONHASHSEED=0, det=1, perm_base=${BASE_SEED}) ==="
echo "timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES}"
echo ""

for name in "${TESTS[@]}"; do
  elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then
    printf "%-25s MISSING\n" "$name"
    NMISS=$((NMISS+1))
    continue
  fi
  # Per-test cycle cap override (like rv64ua-p-lrsc).
  cap="$MAX_CYCLES"
  [ "$name" = "rv64ui-p-fence_i" ] && cap="$FENCE_I_CYCLES"
  [ "$name" = "rv64ui-p-ma_data" ] && cap="$MA_DATA_CYCLES"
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

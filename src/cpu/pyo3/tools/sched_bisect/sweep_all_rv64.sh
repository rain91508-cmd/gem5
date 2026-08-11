#!/usr/bin/env bash
# Full rv64 schedule-permutation sweep across ALL suites (ui/um/uc/ua/uf/ud).
# Each test x PERM_SEED (0-9) runs in process isolation via
# tools/sched_bisect/pyo3_run_one.py. PYMTL3_SCHED_PERM_SEED shuffles the
# update-block order (random.Random(seed)) on top of the deterministic base
# schedule, so each seed is a different-but-reproducible random schedule.
#
# Usage: OUT=/tmp/rv64_sweep.out ./sweep_all_rv64.sh [seeds]
set -u
cd "$(dirname "$0")/../.."   # pyo3 root
SEEDS="${1:-0 1 2 3 4 5 6 7 8 9}"
OUT="${OUT:-/tmp/rv64_sweep.out}"
: > "$OUT"

# Deterministic base (matches the documented runs); the perm seed then varies
# the schedule order.
export PYTHONDONTWRITEBYTECODE=1
export PYMTL3_SEED=0
export PYTHONHASHSEED=0

# Build job list "test seed" from every rv64*-p-* ELF in riscv-tests/isa.
ISA="riscv-tests/isa"
TESTS=$(mktemp)
ls "$ISA"/rv64ui-p-* "$ISA"/rv64um-p-* "$ISA"/rv64uc-p-* \
      "$ISA"/rv64ua-p-* "$ISA"/rv64uf-p-* "$ISA"/rv64ud-p-* 2>/dev/null \
  | grep -v '\.dump$' | xargs -n1 basename | sort -u > "$TESTS"

JOBS=$(mktemp)
while read -r t; do
  for s in $SEEDS; do echo "$t $s"; done
done < "$TESTS" > "$JOBS"

echo "sweeping $(wc -l < "$TESTS") tests x $(echo $SEEDS | wc -w) seeds = $(wc -l < "$JOBS") runs"
echo "start: $(date '+%H:%M:%S')"

xargs -P 8 -I {} bash -c '
  set -- {}
  t=$1; s=$2
  PYMTL3_SCHED_PERM_SEED=$s timeout 200 python3 tools/sched_bisect/pyo3_run_one.py "$t" --max-cycles 20000 2>&1 \
    | grep -E "^RESULT" | sed "s/^RESULT/PERM=$s RESULT/"
' _ {} < "$JOBS" >> "$OUT"

rm -f "$JOBS" "$TESTS"
echo "done: $(date '+%H:%M:%S')"
echo "=== NON-PASS results (schedule-sensitive) ==="
grep -E "status=(FAIL|TIMEOUT|ERROR)" "$OUT" | sort
echo "=== total runs: $(grep -c 'RESULT' "$OUT") ==="
echo "=== per-test failures (test with ANY non-PASS seed) ==="
grep -E "status=(FAIL|TIMEOUT|ERROR)" "$OUT" | sed 's/^PERM=[0-9]* RESULT \([^ ]*\).*/\1/' | sort -u

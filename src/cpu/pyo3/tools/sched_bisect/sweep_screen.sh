#!/usr/bin/env bash
# Coarse schedule-permutation screen for rv64ui-p-* tests (MEDIUM scope).
# Each test x seed runs pyo3_run_one.py directly; results recorded as
# RESULT lines. Finds schedule-sensitive (non-PASS) pairs for deep-bisect.
set -u
cd "$(dirname "$0")/../.."   # pyo3 root
TESTS=/tmp/rv64ui_p_tests.txt
SEEDS="0 1 2 3 4 5 6 7 8 9"
OUT=/tmp/sweep_screen.out
: > "$OUT"
export PYTHONDONTWRITEBYTECODE=1
export PYMTL3_SEED=42   # label only; real perm via PYMTL3_SCHED_PERM_SEED

# Build job list "test seed"
JOBS=$(mktemp)
while read -r t; do
  for s in $SEEDS; do echo "$t $s"; done
done < "$TESTS" > "$JOBS"

# Each xargs job gets the full "test seed" line as one arg ({}), splits
# inside bash -c. Robust: no exported function, no -n token splitting.
xargs -P 8 -I {} bash -c '
  set -- {}
  t=$1; s=$2
  PYMTL3_SCHED_PERM_SEED=$s timeout 150 python3 tools/sched_bisect/pyo3_run_one.py "$t" --max-cycles 20000 2>&1 \
    | grep -E "^RESULT"
' _ {} < "$JOBS"
XARGS_PID=$!
echo "XARGS_PID=$XARGS_PID" > /tmp/sweep_screen.pid
wait "$XARGS_PID"

rm -f "$JOBS"
echo "DONE. Non-PASS results:"
grep -E "status=(FAIL|TIMEOUT|ERROR)" "$OUT" | sort
echo "--- total runs: $(grep -c '^RESULT' "$OUT") ---"

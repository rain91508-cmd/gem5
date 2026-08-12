#!/usr/bin/env bash
# Focused schedule-permutation bisect. Runs a given test list across a seed
# range, recording each job's PERM seed + RESULT line so hanging schedules
# can be identified. Writes to $OUT (a file, survives the run).
set -u
cd "$(dirname "$0")/../.."   # pyo3 root
TESTS=${TESTS:-/tmp/rv64ui_p_tests.txt}
SEEDS=${SEEDS:-"0 1 2 3 4 5 6 7 8 9"}
OUT=${OUT:-/tmp/sweep_focus.out}
: > "$OUT"
export PYTHONDONTWRITEBYTECODE=1
export PYMTL3_SEED=42   # label only; real perm via PYMTL3_SCHED_PERM_SEED

JOBS=$(mktemp)
while read -r t; do
  for s in $SEEDS; do echo "$t $s"; done
done < "$TESTS" > "$JOBS"

xargs -P 8 -I {} bash -c '
  set -- {}
  t=$1; s=$2
  echo "PERM=$s TEST=$t" >> "'"$OUT"'"
  PYMTL3_SCHED_PERM_SEED=$s timeout 150 python3 tools/sched_bisect/pyo3_run_one.py "$t" --max-cycles 20000 2>&1 \
    | grep -E "^RESULT" >> "'"$OUT"'"
' _ {} < "$JOBS"
XARGS_PID=$!
echo "XARGS_PID=$XARGS_PID" > /tmp/sweep_focus.pid
wait "$XARGS_PID"

rm -f "$JOBS"
echo "DONE. Non-PASS results:"
grep -E "status=(FAIL|TIMEOUT|ERROR)" "$OUT" | sort
echo "--- total runs: $(grep -c '^RESULT' "$OUT") ---"

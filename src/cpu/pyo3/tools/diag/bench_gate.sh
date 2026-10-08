#!/usr/bin/env bash
# 2A.7f — the window-dense ARMED acceptance leg (ruled 2026-10-08).
#
# WHY THIS EXISTS AND THE -p- GATE DOES NOT COVER IT. Across all 204 armed
# `run_regression_status.sh` rows the set produces 193,952 predicted FTs of which
# **520 (0.27%)** are multi-member, and only **3 of 204 programs** have any at all
# (measured 2026-10-08 from /tmp/pminus_armed_R11c.log's `multimember_ft=` tokens).
# So the gate that proves the L1/L2 transport green is exercising it almost
# exclusively on SINGLE-member windows — the case where the two arrays trivially
# agree, where §3.9's compare is a formality (on `rv64ui-p-add`, 1,005 of 1,041
# finalizes never even compare: L2 abstains), and where none of the laws this
# package ruled can be reached: R11's way-hit rule, the `ways(L2) >= ways(L1)`
# capacity law, and 2A.7e's abstention arm are all about states only a
# multi-member window can produce. The window-dense programs in this tree are the
# benchmarks, and none of them is in the `-p-` set.
#
# WHAT IT SCORES. It runs `tools/diag/transport_census.py` per program and requires
# three things, no more: the program HALTED with the riscv-tests success value, the
# census's own `VERDICT` line says PASS, and the census process exits 0 (every law
# is an assert inside it — the compare identity, `l1_subset_violation == 0`,
# `accept == finalize + voided + live`, the in-flight bound). The tool is the law
# checker and this script is the harness, because the laws live in one place
# already; a second copy in a second language is how the census's printed identity
# came to lie while its scored predicate was right (fixed in c588ffab82).
#
# `retry_total` is REPORTED, not asserted (ruled): a retry is legal, an unrepairable
# one is not, and the difference is visible in the halt. `multimember_ft` is
# reported because it is the whole reason for the leg — a run that halts with k>=2
# traffic at zero is not the coverage this file asks for.
#
# Usage:
#   tools/diag/bench_gate.sh                 # armed at the shipped latency, pinned seed
#   tools/diag/bench_gate.sh --l2 1          # latency 1 (bound 1): the transport is
#                                            #   live but no window overlaps another
#   tools/diag/bench_gate.sh --dark          # the one-cycle configuration, as the
#                                            #   control the armed numbers mean something
#   tools/diag/bench_gate.sh --only median   # one program, while iterating
# Exit code is non-zero if any leg fails, so CI can gate on it directly.

set -u -o pipefail

PYO3="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CENSUS="$PYO3/tools/diag/transport_census.py"
BENCH="$PYO3/riscv-tests/benchmarks"

# (program, cycle cap). Caps are 3x the measured halt cycle where one exists, and
# generous where none does — a cap that a program dies just inside is a flake
# generator. dhrystone's is the largest because NOTHING has ever measured its halt
# cycle on this model: the plan's 35,313 does not reproduce (it does not halt
# inside 60,000 in EITHER configuration, measured 2026-10-08), so it is given room
# to report a real number rather than to pass or fail on a guess.
PROGS=(median dhrystone memcpy mt-memcpy)
CAPS=(150000 400000 150000 400000)

L2=2
SEED=1
DARK=0
ONLY=""
PY="${PYTHON:-python3}"

while [ $# -gt 0 ]; do
  case "$1" in
    --l2) L2="$2"; shift 2 ;;
    --seed) SEED="$2"; shift 2 ;;
    --dark) DARK=1; shift ;;
    --only) ONLY="$2"; shift 2 ;;
    --python) PY="$2"; shift 2 ;;
    -h|--help) sed -n '1,45p' "$0"; exit 0 ;;
    *) echo "bench_gate: unknown argument: $1" >&2; exit 2 ;;
  esac
done

if [ "$DARK" = 1 ]; then
  L2ARG=()
  CFG="dark (one-cycle)"
else
  L2ARG=(--l2 "$L2")
  CFG="armed (predict_latency=$L2)"
fi

pass=0
fail=0
echo "=== BENCH GATE: $CFG seed=$SEED ==="
printf '%-12s %-8s %-9s %-7s %-9s %-9s %-9s %s\n' \
  program halted cyc exit multimem retry subset laws
for i in "${!PROGS[@]}"; do
  prog="${PROGS[$i]}"
  cap="${CAPS[$i]}"
  if [ -n "$ONLY" ] && [ "$prog" != "$ONLY" ]; then continue; fi
  elf="$BENCH/$prog.riscv"
  if [ ! -f "$elf" ]; then
    printf '%-12s %s\n' "$prog" "MISSING ELF $elf"
    fail=$((fail + 1))
    continue
  fi
  out="$("$PY" "$CENSUS" --elf "$elf" "${L2ARG[@]}" --max-cycles "$cap" --seed "$SEED" 2>&1)"
  rc=$?
  printf '%s\n' "$out" > "/tmp/bench_gate_$prog.log"

  hl=$(printf '%s\n' "$out" | grep -oE '^halted += (True|False)' | awk '{print $NF}')
  cyc=$(printf '%s\n' "$out" | grep -oE '^halted += (True|False) cyc=[0-9]+' | grep -oE '[0-9]+')
  ex=$(printf '%s\n' "$out" | grep -oE '^halted += (True|False) cyc=[0-9]+ exit=[0-9]+' | tail -1 | grep -oE '[0-9]+$')
  # The census's own CHECK line is the only place `multimember_ft` is echoed; the
  # k HISTOGRAM beside it is the reason this leg exists, so both are parsed from
  # there rather than from a `_state_` dump that does not carry the name.
  mm=$(printf '%s\n' "$out" | grep -oE 'multimember_ft\([0-9]+\)' | tail -1 | tr -dc '0-9')
  rt=$(printf '%s\n' "$out" | grep -oE '_state_retry_total = [0-9]+' | tail -1 | awk '{print $NF}')
  sub=$(printf '%s\n' "$out" | grep -oE '_state_l1_subset_violation = [0-9]+' | tail -1 | awk '{print $NF}')
  kh=$(printf '%s\n' "$out" | grep -oE 'k histogram \(members/window\) = \{[^}]*\}' | tail -1 | grep -oE '\{.*')
  vd=$(printf '%s\n' "$out" | grep -oE 'VERDICT\(l2-(on|off)\):.*' | tail -1)

  why=""
  [ "$hl" = "True" ] || why="$why not-halted(cap=$cap)"
  [ "${ex:-x}" = "1" ] || why="$why exit=${ex:-?}"
  [ "$rc" = "0" ] || why="$why census-rc=$rc(assert fired)"
  case "$vd" in *"-> PASS"*) ;; *) why="$why no-VERDICT-PASS" ;; esac
  [ "${sub:-0}" = "0" ] || why="$why subset=${sub}"

  printf '%-12s %-8s %-9s %-7s %-9s %-9s %-9s %s\n' \
    "$prog" "${hl:-?}" "${cyc:-?}" "${ex:-?}" "${mm:-?}" "${rt:-?}" "${sub:-?}" \
    "${why:-PASS}"
  [ -n "$kh" ] && printf '%-12s %s\n' "" "k histogram $kh"
  if [ -z "$why" ]; then pass=$((pass + 1)); else fail=$((fail + 1)); fi
done

echo "----"
echo "BENCH GATE $pass/$((pass + fail)) PASS  ($CFG, seed=$SEED; per-program logs /tmp/bench_gate_*.log)"
[ "$fail" = "0" ]

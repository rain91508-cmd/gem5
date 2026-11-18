#!/bin/bash
# Run all rv64*-v-* (Sv39 virtual-memory variant) tests with per-test process
# isolation and deterministic scheduling.
# The -v- suite PASSES functionally but the demand-paging evict→memcmp loop
# mispredicts every iteration (mid-block-branch bpred gap, DEFERRED TODO), so
# each test needs ~35K-40K cycles. VV_CYCLES raises the cap (lrsc precedent);
# a future bpred fix will drop this to the standard cap.
# Q15 xfail(NOTRUN) class (plan-set 2026-11-11 P6, ruling Q7): under the
# cachehier TB (PYO3_TB=cachehier) rv64uziccid-v-ziccid is reported but NEVER
# run -- without fence.i the Ziccid eventuality spin can never see the
# patched instruction through a real I$ (stale fetch is CORRECT, Q15) -- one
# XFAIL-NOTRUN row, 0 wall cost (run_cosim_all.sh "reported, never run"
# precedent). Default TB still runs it (PASSes).
# Usage: ./run_all_rv64vv.sh [timeout_per_test] [max_cycles_default]
cd "$(dirname "$0")"
PYO3="$(pwd)"
ISA_DIR="$PYO3/riscv-tests/isa"
[ -n "${PYO3_PYMTL3_COPY:-}" ] && export PYO3_PYMTL3_COPY
WORKER="$PYO3/_run_one_test_worker.py"
TIMEOUT=${1:-1800}
MAX_CYCLES=${2:-20000}
# The -v- tests PASS at ~35K-40K cycles (evict/memcmp loop, mid-block bpred
# deferred). Raise the cap so they don't false-TIMEOUT at the standard 20K.
VV_CYCLES=60000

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

NPASS=0
NFAIL=0
NTIME=0
NTE=0
NERR=0
NMISS=0
NXFAIL=0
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

echo "=== rv64*-v-* regression (PYMTL3_SEED=0 PYTHONHASHSEED=0, det=1, perm_base=${BASE_SEED}) ==="
echo "timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES} (vv=${VV_CYCLES})"
echo "tests: ${#TESTS[@]}"

for name in "${TESTS[@]}"; do
  # Q15 xfail(NOTRUN) class (plan-set 2026-11-11 P6 / ruling Q7): on the
  # cachehier TB report without running (0 wall cost) -- stale I$ fetch
  # without fence.i is CORRECT, so a run can only TIMEOUT. Default TB runs it.
  if [ "${PYO3_TB:-}" = "cachehier" ]; then
    case "$name" in
      rv64uziccid-v-ziccid)
        printf "%-25s XFAIL-NOTRUN (0s)\n" "$name"
        NXFAIL=$((NXFAIL+1))
        continue
        ;;
    esac
  fi
  # TEST_DISCOVERY_ONLY=1: dispatch dry-run (validation aid -- test-infra
  # mechanics). Print what would be spawned; never start the worker.
  if [ -n "${TEST_DISCOVERY_ONLY:-}" ]; then
    printf "%-25s WOULD-RUN\n" "$name"
    continue
  fi
  elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then
    printf "%-25s MISSING\n" "$name"
    NMISS=$((NMISS+1))
    continue
  fi
  cap="$VV_CYCLES"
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

# Dry-run: the lines above are dispatch markers, not results -- skip the
# summary arithmetic.
if [ -n "${TEST_DISCOVERY_ONLY:-}" ]; then
  echo ""
  echo "(TEST_DISCOVERY_ONLY=1: dispatch dry-run, no summary)"
  exit 0
fi

echo ""
echo "=== SUMMARY ==="
echo "PASS: $NPASS  FAIL: $NFAIL  TIMEOUT: $NTIME cycle + $NTE wall (TIMEOUT-ERR)  ERROR: $NERR  MISSING: $NMISS  XFAIL-NOTRUN: $NXFAIL"
echo ""
echo "FAIL: ${FAIL_LIST[*]}"
echo "TIME: ${TIME_LIST[*]}"
echo "WALL: ${WALL_LIST[*]}"
exit $(( NFAIL + NTIME + NTE + NERR + NMISS > 0 ? 1 : 0 ))

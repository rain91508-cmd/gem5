#!/bin/bash
# Run all rv64*-v-* (Sv39 virtual-memory variant) tests with per-test process
# isolation and deterministic scheduling.
# The -v- suite PASSES functionally but the demand-paging evict→memcmp loop
# mispredicts every iteration (mid-block-branch bpred gap, DEFERRED TODO), so
# each test needs ~35K-40K cycles. VV_CYCLES raises the cap (lrsc precedent);
# a future bpred fix will drop this to the standard cap.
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
NERR=0
NMISS=0
PASS_LIST=()
FAIL_LIST=()
TIME_LIST=()

export PYMTL3_SEED=0
export PYTHONHASHSEED=0

echo "=== rv64*-v-* regression (deterministic, PYMTL3_SEED=0 PYTHONHASHSEED=0) ==="
echo "timeout=${TIMEOUT}s max_cycles=${MAX_CYCLES} (vv=${VV_CYCLES})"
echo "tests: ${#TESTS[@]}"

for name in "${TESTS[@]}"; do
  elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then
    printf "%-25s MISSING\n" "$name"
    NMISS=$((NMISS+1))
    continue
  fi
  cap="$VV_CYCLES"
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
echo "FAIL: ${FAIL_LIST[*]}"
echo "TIME: ${TIME_LIST[*]}"

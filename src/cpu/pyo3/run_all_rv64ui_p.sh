#!/bin/bash
# Run all rv64ui-p tests, each in a separate Python process to avoid
# PyMTL3 state leakage. Each test gets a fresh interpreter.
set -u

_PYO3="/home/cp/gem5/src/cpu/pyo3"
ISA_DIR="$_PYO3/riscv-tests/isa"
TIMEOUT=180
WORKER="$_PYO3/_run_one_test_worker.py"

export PYMTL3_SEED=0
export PYTHONHASHSEED=0
export PYTHONUNBUFFERED=1

TESTS=(
  rv64ui-p-add rv64ui-p-addi rv64ui-p-addiw rv64ui-p-addw
  rv64ui-p-sub rv64ui-p-subw
  rv64ui-p-and rv64ui-p-andi
  rv64ui-p-or rv64ui-p-ori
  rv64ui-p-xor rv64ui-p-xori
  rv64ui-p-slt rv64ui-p-slti rv64ui-p-sltu rv64ui-p-sltiu
  rv64ui-p-sll rv64ui-p-slli rv64ui-p-sllw
  rv64ui-p-srl rv64ui-p-srli rv64ui-p-srlw
  rv64ui-p-sra rv64ui-p-srai rv64ui-p-sraw
  rv64ui-p-lui rv64ui-p-auipc
  rv64ui-p-beq rv64ui-p-bge rv64ui-p-bgeu
  rv64ui-p-blt rv64ui-p-bltu rv64ui-p-bne
  rv64ui-p-jal rv64ui-p-jalr
  rv64ui-p-lb rv64ui-p-lbu rv64ui-p-lh rv64ui-p-lhu
  rv64ui-p-lw rv64ui-p-lwu rv64ui-p-ld
  rv64ui-p-sb rv64ui-p-sh rv64ui-p-sw rv64ui-p-sd
  rv64ui-p-fence_i
)

NPASS=0
NFAIL=0
NTIME=0
NERR=0
NMISS=0
FAILS=""

for name in "${TESTS[@]}"; do
  elf="$ISA_DIR/$name"
  if [ ! -f "$elf" ]; then
    printf "%-25s MISSING\n" "$name"
    NMISS=$((NMISS+1))
    FAILS="$FAILS $name:MISSING"
    continue
  fi
  t0=$(date +%s)
  out=$(timeout "$TIMEOUT" python3 -u "$WORKER" "$name" 2>/tmp/_rv64ui_err.log)
  rc=$?
  t1=$(date +%s)
  el=$((t1-t0))
  if [ "$rc" -eq 124 ]; then
    printf "%-25s TIMEOUT (%ds)\n" "$name" "$el"
    NTIME=$((NTIME+1))
    FAILS="$FAILS $name:TIMEOUT"
  elif [ "$rc" -ne 0 ]; then
    err=$(tail -1 /tmp/_rv64ui_err.log 2>/dev/null)
    printf "%-25s ERROR rc=%d: %s (%ds)\n" "$name" "$rc" "$err" "$el"
    NERR=$((NERR+1))
    FAILS="$FAILS $name:ERROR"
  else
    # Worker prints: "<name> <status> <time>s"
    status=$(echo "$out" | tail -1 | sed 's/^[^ ]* //; s/ [0-9.]*s$//')
    printf "%-25s %s (%ds)\n" "$name" "$status" "$el"
    if [ "$status" = "PASS" ]; then
      NPASS=$((NPASS+1))
    else
      NFAIL=$((NFAIL+1))
      FAILS="$FAILS $name:$status"
    fi
  fi
done

echo ""
echo "=== SUMMARY ==="
echo "PASS: $NPASS  FAIL: $NFAIL  TIMEOUT: $NTIME  ERROR: $NERR  MISSING: $NMISS"
echo ""
echo "Failures:"
for f in $FAILS; do
  echo "  $f"
done

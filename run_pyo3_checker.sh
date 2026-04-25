#!/bin/bash
# Run script for PyO3CPU with Checker CPU running hello world

# Create logs directory if it doesn't exist
mkdir -p logs

# Timestamp for log file
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
LOG_FILE="logs/pyo3_checker.log"

echo "========================================"
echo "Running PyO3CPU with Checker CPU"
echo "Log file: ${LOG_FILE}"
echo "========================================"

# Run the simulation
cd ~/gem5
source .venv/bin/activate
./build/RISCV/gem5.debug \
    --debug-flags=PyMTL3 \
    configs/example/pyo3_with_checker.py \
    --no-checker \
    -c tests/test-progs/hello/bin/riscv/linux/hello \
    2>&1 | tee "${LOG_FILE}"

EXIT_CODE=${PIPESTATUS[0]}

echo ""
echo "========================================"
echo "Simulation completed with exit code: ${EXIT_CODE}"
echo "Log saved to: ${LOG_FILE}"
echo "========================================"

exit ${EXIT_CODE}

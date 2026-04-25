#!/bin/bash
# Build script for PyO3CPU with mold linker

cd ~/gem5
source .venv/bin/activate
scons build/RISCV/gem5.debug -j$(nproc) --linker=mold 2>&1 | tail -30

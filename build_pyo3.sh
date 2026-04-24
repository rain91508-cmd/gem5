#!/bin/bash
# Build script for PyO3CPU with mold linker

cd /home/cp/rgs/gem5
scons build/RISCV/gem5.opt -j 4 --linker=mold 2>&1 | tail -30

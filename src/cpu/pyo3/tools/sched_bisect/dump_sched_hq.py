#!/usr/bin/env python3
"""Dump a host-qualified update-block schedule for a given PYMTL3_SCHED_PERM_SEED.

Each line is  <host._dsl.full_name>::<blk.__name__>
so that duplicate method names on different instances are disambiguated
(e.g. up_fu_complete exists on all 5 IQs).

Usage:
  PYMTL3_SCHED_PERM_SEED=3 DUMP_HQ=/tmp/sched_hq/sched_3.txt \
      python3 dump_sched_hq.py rv64ui-p-add
"""
import hashlib
import os
import sys

from pymtl3.dsl.Component import Component

if hasattr(Component, "reset_test_state"):
    Component.reset_test_state()

# pyo3 root = tools/sched_bisect/../..
_HERE = os.path.abspath(
    os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
)
# PYO3_PYMTL3_COPY points tools at an isolated copy (see tools/make_pymtl3_copy.sh).
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.join(
    _HERE, "pymtl3"
)
if os.environ.get("PYO3_PYMTL3_COPY"):
    print(f"[pymtl3] using COPY : {PYMTL3_DIR}")
else:
    print(f"[pymtl3] using ORIGINAL: {PYMTL3_DIR}")
for p in [
    PYMTL3_DIR,
    os.path.join(PYMTL3_DIR, "pyisa"),
    os.path.join(PYMTL3_DIR, "pyisa", "out"),
]:
    sys.path.insert(0, p)

from o3_testbench.o3_core_bare_metal_tb_cl import (
    O3CoreBareMetalTbCL,
    read_elf_entry,
)
from pymtl3 import DefaultPassGroup


def main():
    test = sys.argv[1] if len(sys.argv) > 1 else "rv64ui-p-add"
    elf = (
        test
        if os.path.isfile(test)
        else os.path.join(_HERE, "riscv-tests", "isa", test)
    )
    entry = read_elf_entry(elf)

    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        max_cycles=200000,
        cfg_initial_pc=entry,
    )
    dut.apply(DefaultPassGroup())

    # Build a complete block->host map (covers both @update and @update_ff,
    # since get_update_block_host_component misses the generated clk/reset
    # blocks).
    hostmap = {}
    for c in dut._dsl.all_components:
        for blk in getattr(c._dsl, "upblks", set()):
            hostmap[blk] = c
        for blk in getattr(c._dsl, "update_ff", set()):
            hostmap[blk] = c

    names = []
    for blk in dut._sched.update_schedule:
        host = hostmap.get(blk, dut)
        path = host._dsl.full_name
        nm = getattr(blk, "__name__", None) or repr(blk)
        names.append(f"{path}::{nm}")

    h = hashlib.md5("|".join(names).encode()).hexdigest()[:12]
    seed = os.environ.get("PYMTL3_SCHED_PERM_SEED", "<unset>")
    print(f"HQHASH {h} nblk={len(names)} seed={seed}")

    out = os.environ.get("DUMP_HQ")
    if out:
        os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
        with open(out, "w") as f:
            f.write("\n".join(names) + "\n")


if __name__ == "__main__":
    main()

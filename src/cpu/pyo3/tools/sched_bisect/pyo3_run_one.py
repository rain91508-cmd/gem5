#!/usr/bin/env python3
"""Run one rv64ui-p-* ELF on the O3 CL model in a fresh process.

Used as step 1 of the schedule-bisection flow: sweep PYMTL3_SCHED_PERM_SEED
values to classify each seed's schedule as PASS / FAIL / TIMEOUT.

Prints a single result line:
    RESULT <test> seed=<s> hashseed=<h> det=<d> exit=<code> cycles=<n> status=<PASS|FAIL|TIMEOUT|ERROR>

Also prints SCHEDHASH (fingerprint of the update-block schedule order) and
optionally dumps the plain (NOT host-qualified) schedule via DUMP_SCHED=<file>.

Usage:
  PYMTL3_SCHED_PERM_SEED=3 python3 pyo3_run_one.py rv64ui-p-add --max-cycles 20000
"""
import argparse
import os
import random
import sys
import time

from pymtl3.dsl.Component import Component

if hasattr(Component, "reset_test_state"):
    Component.reset_test_state()

# pyo3 root = tools/sched_bisect/../..
_HERE = os.path.abspath(
    os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
)
# PYO3_PYMTL3_COPY lets a sub-agent/experiment point every tool at an isolated
# copy of the model (see tools/make_pymtl3_copy.sh). When unset, fall back to the
# canonical pymtl3/ source. The original is never modified.
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.join(
    _HERE, "pymtl3"
)
if os.environ.get("PYO3_PYMTL3_COPY"):
    print(f"[pymtl3] using COPY : {PYMTL3_DIR}")
else:
    print(f"[pymtl3] using ORIGINAL: {PYMTL3_DIR}")
sys.path.insert(0, PYMTL3_DIR)
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa"))
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa", "out"))
ISA_DIR = os.path.join(_HERE, "riscv-tests", "isa")

from o3_testbench.o3_core_bare_metal_tb_cl import (
    O3CoreBareMetalTbCL,
    read_elf_entry,
)
from pymtl3 import DefaultPassGroup


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("test", nargs="?", default="rv64ui-p-add")
    ap.add_argument("--max-cycles", type=int, default=200000)
    args = ap.parse_args()

    seed = os.environ.get("PYMTL3_SEED", "42")
    random.seed(int(seed))
    hashseed = os.environ.get("PYTHONHASHSEED", "<unset>")
    det = os.environ.get("PYMTL3_DETERMINISTIC_SCHED", "")

    elf = (
        args.test
        if os.path.isfile(args.test)
        else os.path.join(ISA_DIR, args.test)
    )

    exit_code = None
    cycles = -1
    status = "ERROR"
    t0 = time.time()
    try:
        entry = read_elf_entry(elf)
        dut = O3CoreBareMetalTbCL(
            exit_addr=0x80001000,
            max_threads=1,
            mem_latency=0,
            tlb_latency=0,
            max_cycles=args.max_cycles,
            cfg_initial_pc=entry,
        )
        dut.apply(DefaultPassGroup())

        # Fingerprint the resulting update-block schedule order.
        import hashlib

        names = []
        for blk in getattr(dut._sched, "update_schedule", []) or []:
            nm = getattr(blk, "__name__", None) or repr(blk)
            names.append(nm)
        sched_hash = hashlib.md5("|".join(names).encode()).hexdigest()[:12]
        print(f"SCHEDHASH {sched_hash} nblk={len(names)}")
        if os.environ.get("DUMP_SCHED"):
            with open(os.environ["DUMP_SCHED"], "w") as f:
                f.write("\n".join(names))

        dut.sim_reset()
        dut.wire_handlers()
        dut.load_elf(elf)
        stall_trace = os.environ.get("STALL_TRACE")
        stall_every = int(os.environ.get("STALL_EVERY", "1000"))
        for cycle in range(args.max_cycles):
            if dut.halted:
                exit_code = dut.exit_code
                cycles = cycle
                break
            dut.sim_tick()
            if (
                stall_trace
                and cycle > args.max_cycles - 2000
                and cycle % stall_every == 0
            ):
                try:
                    print(
                        f"[cyc {cycle}] {dut.core.line_trace()}",
                        file=sys.stderr,
                    )
                except Exception:
                    pass
        else:
            status = "TIMEOUT"
            cycles = args.max_cycles
            if stall_trace:
                # dump last few cycles of line_trace to see the stall point
                try:
                    for _ in range(5):
                        dut.sim_tick()
                        print(
                            f"[TIMEOUT cyc] {dut.core.line_trace()}",
                            file=sys.stderr,
                        )
                except Exception:
                    pass
        if status != "TIMEOUT":
            status = "PASS" if exit_code == 1 else "FAIL"
    except Exception as e:  # noqa: BLE001
        status = "ERROR"
        print(f"EXC {type(e).__name__}: {e}", file=sys.stderr)

    el = time.time() - t0
    print(
        f"RESULT {os.path.basename(elf)} seed={seed} hashseed={hashseed} "
        f"det={det or '0'} exit={exit_code} cycles={cycles} "
        f"status={status} wall={el:.1f}s"
    )


if __name__ == "__main__":
    main()

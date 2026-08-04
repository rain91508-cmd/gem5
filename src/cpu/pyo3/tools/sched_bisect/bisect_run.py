#!/usr/bin/env python3
"""Bisection runner: add a set of U<U constraints to a seed and run the model.

The constraints must be added during construct (before the schedule pass runs
inside apply), so we subclass the testbench and inject them at the end of
construct, after subcomponents exist.  Constraint pairs are given as
host-qualified names ("s.core.iew.iq.mem_iq::up_fu_complete") and resolved
against the constructed component tree.

NOTE: this file must NOT be named bisect.py — that shadows the stdlib
`bisect` module (random imports it) and breaks everything.

Usage:
  PYMTL3_SCHED_PERM_SEED=3 python3 bisect_run.py <candidate_file> [test] [max_cycles]

Result line:
  BISECT nconstraints=<n> added=<a> status=<PASS|FAIL|TIMEOUT|ERROR> cycles=<c> wall=<s>
"""
import os
import sys
import time

from pymtl3.dsl.Component import Component

if hasattr(Component, "reset_test_state"):
    Component.reset_test_state()

# pyo3 root = tools/sched_bisect/../..
_HERE = os.path.abspath(
    os.path.join(os.path.dirname(__file__), os.pardir, os.pardir)
)
# PYO3_PYMTL3_COPY points tools at an isolated copy (see tools/make_pymtl3_copy.sh).
# When unset, fall back to the canonical pymtl3/ source. The original is never modified.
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
from pymtl3 import (
    DefaultPassGroup,
    U,
)


def resolve(top, qual):
    path, name = qual.split("::")
    obj = top
    for part in path.split(".")[1:]:  # skip leading 's'
        if "[" in part:
            base = part[: part.index("[")]
            idx = int(part[part.index("[") + 1 : part.index("]")])
            obj = getattr(obj, base)[idx]
        else:
            obj = getattr(obj, part)
    return getattr(obj, name)


class BisectTb(O3CoreBareMetalTbCL):
    _BISECT_PAIRS = []

    def construct(self, *args, **kwargs):
        super().construct(*args, **kwargs)
        constrs = []
        for a_q, b_q in BisectTb._BISECT_PAIRS:
            try:
                fa = resolve(self, a_q)
                fb = resolve(self, b_q)
            except Exception as e:  # noqa: BLE001
                print(f"RESOLVE-FAIL {a_q} {b_q}: {e}", file=sys.stderr)
                continue
            constrs.append(U(fa) < U(fb))
        self.add_constraints(*constrs)
        BisectTb._ADDED = len(constrs)


def run_bisect(pairs, max_cycles=20000, test="rv64ui-p-add", added_out=None):
    """Run the model with the given list of (A,B) constraint pairs.
    Returns (status, cycles, added)."""
    BisectTb._BISECT_PAIRS = pairs
    BisectTb._ADDED = 0

    elf = (
        test
        if os.path.isfile(test)
        else os.path.join(_HERE, "riscv-tests", "isa", test)
    )
    entry = read_elf_entry(elf)

    dut = BisectTb(
        exit_addr=0x80001000,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        max_cycles=max_cycles,
        cfg_initial_pc=entry,
    )

    status = "ERROR"
    exit_code = None
    cycles = -1
    t0 = time.time()
    try:
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        dut.wire_handlers()
        dut.load_elf(elf)
        for cycle in range(max_cycles):
            if dut.halted:
                exit_code = dut.exit_code
                cycles = cycle
                break
            dut.sim_tick()
        else:
            status = "TIMEOUT"
            cycles = max_cycles
        if status != "TIMEOUT":
            status = "PASS" if exit_code == 1 else "FAIL"
    except Exception as e:  # noqa: BLE001
        status = "ERROR"
        print(f"EXC {type(e).__name__}: {e}", file=sys.stderr)

    el = time.time() - t0
    added = BisectTb._ADDED
    if added_out is not None:
        added_out.append(added)
    print(
        f"BISECT nconstraints={len(pairs)} added={added} "
        f"status={status} cycles={cycles} wall={el:.1f}s"
    )
    return status, cycles, added


def main():
    cand_file = sys.argv[1] if len(sys.argv) > 1 else "/tmp/candidates_3.txt"
    test = sys.argv[2] if len(sys.argv) > 2 else "rv64ui-p-add"
    max_cycles = int(sys.argv[3]) if len(sys.argv) > 3 else 20000

    pairs = []
    with open(cand_file) as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            a, b = line.split("\t")
            pairs.append((a, b))

    run_bisect(pairs, max_cycles, test)


if __name__ == "__main__":
    main()

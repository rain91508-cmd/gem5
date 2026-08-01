#!/usr/bin/env python3
"""Verify every host-qualified block name in a schedule file resolves to a
real update-block object on a freshly constructed component.

NOTE: the testbench builds its subcomponents inside construct(), which only
runs during apply(). Resolution against a *bare* instance therefore fails for
everything below the top level — this probe exists to show exactly which
qualified names resolve and which do not, so the bisect harness can inject
constraints at the right time (end of construct, via subclass).

Usage:
  python3 probe_resolve.py /tmp/sched_hq/sched_0.txt
"""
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


def resolve(top, qual):
    path, name = qual.split("::")
    obj = top
    for part in path.split(".")[1:]:
        if "[" in part:
            base = part[: part.index("[")]
            idx = int(part[part.index("[") + 1 : part.index("]")])
            obj = getattr(obj, base)[idx]
        else:
            obj = getattr(obj, part)
    return getattr(obj, name)


def main():
    sched_file = (
        sys.argv[1] if len(sys.argv) > 1 else "/tmp/sched_hq/sched_0.txt"
    )
    elf = os.path.join(_HERE, "riscv-tests", "isa", "rv64ui-p-add")
    entry = read_elf_entry(elf)
    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        max_cycles=200000,
        cfg_initial_pc=entry,
    )
    with open(sched_file) as f:
        quals = [l.strip() for l in f if l.strip()]

    ok = 0
    fail = []
    for q in quals:
        try:
            obj = resolve(dut, q)
            # sanity: it must be a callable update block
            if not callable(obj):
                fail.append((q, "not callable"))
                continue
            ok += 1
        except Exception as e:  # noqa: BLE001
            fail.append((q, str(e)))

    print(f"resolved OK={ok} fail={len(fail)} total={len(quals)}")
    for q, e in fail:
        print(f"  FAIL {q}: {e}")


if __name__ == "__main__":
    main()

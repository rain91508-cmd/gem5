#!/usr/bin/env python3
"""Measure pymtl3's deterministic schedule key for collisions and layout-dependence.

Why this exists. `DynamicSchedulePass`, under `PYMTL3_DETERMINISTIC_SCHED` /
`PYMTL3_SCHED_PERM_SEED`, sorts the intra-cycle block set by

    ( _stable_host_repr , _stable_func_name , _stable_src_loc )

and `_stable_src_loc` is `(co_filename, co_firstlineno)` — the line a block is
WRITTEN ON. `origin/pycpu` recorded that editing code moves `rv64ua-p-lrsc`
between 17416 and 18353 and attributed it to exactly this key (task #42).

WHAT THIS INSTRUMENT MEASURED, which is the reason it is checked in rather than
a scratch script: the attribution is **wrong for this model**. On the real 97-block
out-of-order core, `(host_repr, func_name)` is already collision-free — 97 distinct
keys, **0 ties** — so the source-location component of the key never breaks a tie
and never can: it is dead weight in the comparator. Dropping it is provably a
no-op, confirmed on the numbers (lrsc 17416 dark / 17420 armed, add 2453, identical
before and after the change), so no fork patch is warranted and none is applied.

Where the sensitivity actually lives, then: the deterministic branch keys only the
**intra-cycle `@update_once`** order. `@update_ff` and the posedge-flip order are
scheduled by `SimpleSchedulePass.schedule_ff` / `schedule_posedge_flip`, which do
not use this key, so they remain set-iteration-ordered — and an `@update_ff`
ordering effect is exactly what `origin/pycpu`'s `0b0f53d03a` ("fix
ff-order-dependent lrsc cycles") removed at the model level, and what the
user's standing position says is legitimate hardware behaviour, not something to
pin away. The residual question is therefore not "why does the sort key contain
line numbers" but **"is any `@update_ff`-order sensitivity left?"**, which is
answered by plain-vs-`det=1` repeats of the same tree, not by this probe.

Two things this probe still asserts, and they are what makes it reusable:

  1. collision count on the reduced key — the number that decides whether the key
     can be trusted to be a total order at all (a tie falls back to set iteration,
     which is the `id()` nondeterminism the deterministic branch exists to remove);
  2. non-vacuity: it reports the order the retired `src_loc` key WOULD have given
     and how many positions differ from the applied order, so a reading that says
     "no difference" is visibly a null result rather than a silent one.

Usage
    python tools/diag/key_probe.py                 # dark config
    python tools/diag/key_probe.py --l2 2          # armed
    PYO3_PYMTL3_COPY=<path>  -> probe a scratch copy (the layout-shift control)
"""

import argparse
import hashlib
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.abspath(
    os.path.join(_HERE, "..", "..", "pymtl3")
)
sys.path.insert(0, PYMTL3_DIR)
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa"))
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa", "out"))

from pymtl3 import DefaultPassGroup  # noqa: E402
from pymtl3.passes.sim.DynamicSchedulePass import (  # noqa: E402
    _stable_func_name,
    _stable_host_repr,
    _stable_src_loc,
)

from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL  # noqa: E402


def host_path(host):
    """The component's full hierarchical name, or '?' when it has none yet."""
    return getattr(getattr(host, "_dsl", None), "full_name", None) or "?"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--l2", type=int, default=None, help="arm the L2 transport")
    args = ap.parse_args()

    # The stable sort key is used ONLY by the deterministic branch, so probing
    # that key without this set measures set iteration and reports it as if it
    # were the schedule. That is not a harmless omission: the first run of this
    # instrument gave two different digests for the SAME tree, which is the
    # empty-MD5 failure all over again -- a reading that cannot fail cannot
    # confirm anything. Set it here rather than require the caller to remember.
    os.environ["PYMTL3_DETERMINISTIC_SCHED"] = "1"
    print("mode: PYMTL3_DETERMINISTIC_SCHED=1 (set by this probe)")

    over = {"cfg_l2_enable": True, "cfg_predict_latency": args.l2} if args.l2 else {}
    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        max_cycles=960,
        cfg_initial_pc=0x80000000,
        mem_latency=0,
        tlb_latency=0,
        **over,
    )
    dut.apply(DefaultPassGroup())

    order = list(getattr(dut._sched, "update_schedule", []) or [])
    if not order:
        print("ERROR: no update_schedule to inspect")
        return 1

    full, reduced = [], []
    addr_bearing = 0
    for blk in order:
        h = _stable_host_repr(blk, dut)
        f = _stable_func_name(blk)
        src = _stable_src_loc(blk)
        if "0x" in h:
            addr_bearing += 1
        full.append(f"{h}::{f}::{src[0]}:{src[1]}")
        reduced.append(f"{h}::{f}")

    print(f"blocks                = {len(order)}")
    print(f"host_repr with '0x'   = {addr_bearing}  (address-bearing keys; 0 expected post-apply)")

    # Collisions in the reduced key are the whole question: each one is a block
    # pair whose relative order would come straight back from set iteration.
    counts = {}
    for k in reduced:
        counts[k] = counts.get(k, 0) + 1
    dupes = {k: n for k, n in counts.items() if n > 1}
    print(f"distinct (host,func)  = {len(counts)}")
    print(f"COLLIDING keys        = {len(dupes)}")
    for k, n in sorted(dupes.items()):
        print(f"    x{n}  {k}")

    # Digests let a layout-shifted copy be compared to this one without diffing
    # 97 lines by eye: same reduced digest == the reduced order is layout-stable.
    print(
        "digest(full key)    = "
        + hashlib.md5("|".join(full).encode()).hexdigest()[:12]
    )
    print(
        "digest(reduced key) = "
        + hashlib.md5("|".join(reduced).encode()).hexdigest()[:12]
    )

    # Non-vacuity, in-run. The order the OLD key (host, func, src_loc) would
    # give is reconstructed here from the same block set, so a layout shift can
    # be shown to move THAT order while the applied one stands still. Without
    # this line a passing comparison proves nothing, because there is nothing in
    # the output that could have differed.
    V = set(dut._dag.final_upblks) - set(dut.get_all_update_ff())
    old_order = sorted(
        V, key=lambda v: (_stable_host_repr(v, dut), _stable_func_name(v),
                          _stable_src_loc(v))
    )
    old_names = [
        f"{_stable_host_repr(b, dut)}::{_stable_func_name(b)}" for b in old_order
    ]
    print(
        "digest(order UNDER THE RETIRED src_loc key) = "
        + hashlib.md5("|".join(old_names).encode()).hexdigest()[:12]
    )
    same = [
        a for a, b in zip(reduced, old_names) if a != b
    ]
    print(
        f"applied order vs retired-key order: {len(same)} position(s) differ"
        if same
        else "applied order vs retired-key order: 0 differ (identical order, so "
             "this comparison is vacuous and proves nothing about the key)"
    )

    # The residual claim, testable. `schedule_ff` and the flip order are NOT
    # keyed at all -- SimpleSchedulePass.schedule_ff is
    # `list(top.get_all_update_ff().copy())`, i.e. set iteration -- so they vary
    # across processes whatever the environment says. Whether that matters is a
    # different question from whether they vary, and only a model run can answer
    # it: print both orders here so a pair of runs can tell "the ff order moved"
    # apart from "the ff order moved AND the cycles moved with it".
    ff = list(getattr(dut._sched, "schedule_ff", []) or [])
    flip = list(getattr(dut._sched, "schedule_posedge_flip", []) or [])

    def label(v):
        return getattr(v, "__name__", None) or repr(v)

    ff_key = hashlib.md5(
        "|".join(f"{host_path(getattr(v, '_host', None))}::{label(v)}" for v in ff)
        .encode()
    ).hexdigest()[:12]
    print(f"update_ff blocks         = {len(ff)}  order digest = {ff_key}")
    print(f"posedge_flip entries     = {len(flip)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

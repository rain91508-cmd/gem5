#!/usr/bin/env python3
"""Task #42: localize the armed-lrsc bimodality to the FIRST TICK two legal
flip-flop commit orders diverge, instead of comparing end-to-end cycle counts.

Why this shape.  `PYMTL3_SCHED_PERM_SEED` pins the INTRA-CYCLE order, and both
harnesses produce the identical intra-cycle fingerprint -- yet armed
`rv64ua-p-lrsc` lands on 17420 (holds 1609 / stall 11607) or 19294 (holds 3868 /
stall 13439) depending on which driver runs it.  Ruling 2026-10-02: the random
`ff`/`posedge_flip` order is CORRECT -- concurrent flip-flop commits have no
order -- so this is not something to pin away.  If the outcome follows the draw,
the model is reading a value that another component's `@update_ff` publishes in
the same edge, which is a missing-ordering defect in the model.

End-to-end counts say "two modes exist".  This says WHERE they first separate:
two DUTs, two global seeds (two legal ff orders), one per-tick vector of the
front-end's own decisions, and the first index where the vectors differ.  The
state sampled per tick is deliberately narrow -- accept/finalize/ring
occupancy/ready level -- because the divergence I expect is "did BAC get to
issue this cycle", not "did a register hold a different number".

Usage:
  PYTHONHASHSEED=1 ./ff_divergence.py [test] [seedA seedB]
"""

import os
import sys

_HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
for p in (
    os.path.join(_HERE, "pymtl3"),
    os.path.join(_HERE, "pymtl3", "pyisa"),
    os.path.join(_HERE, "pymtl3", "pyisa", "out"),
):
    sys.path.insert(0, p)

_NAME = sys.argv[1] if len(sys.argv) > 1 else "rv64ua-p-lrsc"
_SEEDS = [int(x) for x in (sys.argv[2:4] or ["1", "2"])]
ISA = os.path.join(_HERE, "riscv-tests", "isa")
ELF = _NAME if os.path.isfile(_NAME) else os.path.join(ISA, _NAME)
MAX_CYCLES = int(os.environ.get("PYO3_MAX_CYCLES", "6000"))

from pymtl3 import DefaultPassGroup  # noqa: E402
from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
    O3CoreBareMetalTbCL,
    read_elf_entry,
)


def build(seed):
    """One armed machine, with the ff/flip order drawn from `seed`."""
    import random

    random.seed(seed)
    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        max_cycles=MAX_CYCLES,
        cfg_initial_pc=read_elf_entry(ELF),
        mem_latency=0,
        tlb_latency=0,
        cfg_l2_enable=True,
        cfg_predict_latency=2,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(ELF)
    return dut


def snap(dut):
    """The per-tick vector: what the front end DID, not what it stored.

    `_next_` is read as a fallback because a census written this pass only
    reaches `_state_` at the following edge.
    """
    bac = dut.core.frontend.bac
    bpu = bac.bpu

    def g(obj, name):
        for pre in ("_state_", "_next_"):
            if hasattr(obj, pre + name):
                return getattr(obj, pre + name)
        return None

    occ = g(bpu, "inflight_occupancy")
    return (
        g(bpu, "accept_count"),
        g(bpu, "finalize_count"),
        sum(occ) if isinstance(occ, list) else occ,
        g(bac, "ready_hold_cycles"),
        g(bpu, "finalize_stalled"),
        g(bpu, "voided_count"),
        g(bpu, "alloc_total"),
        g(bpu, "triple_compared"),
        g(bpu, "retry_total"),
    )


def main():
    print(f"=== ff-order divergence: {_NAME} seeds {_SEEDS} ===")
    a, b = build(_SEEDS[0]), build(_SEEDS[1])
    from pymtl3.passes.sim.DynamicSchedulePass import DynamicSchedulePass  # noqa

    ha = [getattr(x, "__name__", "?") for x in a._sched.update_ff_schedule]
    hb = [getattr(x, "__name__", "?") for x in b._sched.update_ff_schedule]
    print("ff orders identical:", ha == hb, f"(n={len(ha)})")
    print("intra identical:",
          [getattr(x, "__name__", "?") for x in a._sched.update_schedule]
          == [getattr(x, "__name__", "?") for x in b._sched.update_schedule])

    prev = None
    for cyc in range(MAX_CYCLES):
        a.sim_tick()
        b.sim_tick()
        sa, sb = snap(a), snap(b)
        if prev != sa:
            prev = sa
        if sa != sb:
            names = (
                "accept", "finalize", "ring_occ", "bac_holds",
                "fin_stalled", "voided", "alloc", "compared", "retry",
            )
            diffs = [f"{n}: {x} vs {y}" for n, x, y in zip(names, sa, sb) if x != y]
            print(f"FIRST DIVERGENCE at cycle {cyc}")
            print("  A:", sa)
            print("  B:", sb)
            print("  fields:", "; ".join(diffs))
            return
        if a.halted or b.halted:
            print(f"one side halted at {cyc} with no divergence (A halted={a.halted},"
                  f" B halted={b.halted}) -- increase PYO3_MAX_CYCLES")
            return
    print(f"no divergence within {MAX_CYCLES} cycles")


if __name__ == "__main__":
    main()

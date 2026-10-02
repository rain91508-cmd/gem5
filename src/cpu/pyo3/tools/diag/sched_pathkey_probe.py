#!/usr/bin/env python3
"""Task #42 instrument: sample (schedule fingerprint, cycle mode) across
PROCESSES for armed `rv64ua-p-lrsc`.

HYPOTHESIS TESTED HERE, AND REFUTED.  `DynamicSchedulePass._stable_host_repr`
returns `repr(host)`, and on a freshly-constructed component that is
`<...BPredUnitV2CL object at 0x7f...>` -- an address -- while the module's own
docstring promises keys "independent of id(), memory address, or set iteration
order".  Since that value is the FIRST component of the deterministic sort key,
a process-dependent base order would explain "bimodal even with
PYMTL3_SCHED_PERM_SEED pinned".  It does not hold: after `apply`, the component
repr carries NO address (`addr_in_key=False`), the schedule hash is identical
across processes AND identical between the address-key and path-key variants
(`b29c2fcd3bb0`, 99 blocks, 4+4 runs).  `PYO3_SCHED_PATHKEY=1` keeps the
in-process rebinding so that refutation is reproducible rather than trusted.

What survives: the schedule is NOT the source of the mode, so any remaining
process dependence is the model's own state, and this script exists to measure
the mode distribution cheaply.  `PYO3_SCHED_ONLY=1` prints the fingerprint and
exits in seconds; without it the script runs the composed model to `tohost`.

Usage:
  PYO3_SCHED_ONLY=1 PYTHONHASHSEED=1 PYMTL3_SCHED_PERM_SEED=42 ./sched_pathkey_probe.py
  PYTHONHASHSEED=1 PYMTL3_SCHED_PERM_SEED=42 ./sched_pathkey_probe.py
"""

import os
import sys

_HERE = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.join(_HERE, "pymtl3")
for p in (PYMTL3_DIR, os.path.join(PYMTL3_DIR, "pyisa"), os.path.join(PYMTL3_DIR, "pyisa", "out")):
    sys.path.insert(0, p)

_TEST = sys.argv[1] if len(sys.argv) > 1 else "rv64ua-p-lrsc"
ELF = (
    _TEST
    if os.path.isfile(_TEST)
    else os.path.join(_HERE, "riscv-tests", "isa", _TEST)
)
# Env-overridable so one harness can run both the ISA tests (which fit in
# 30000) and the benchmarks (median needs ~48000 to reach tohost), which is what
# makes a like-for-like comparison against transport_census.py possible.
MAX_CYCLES = int(os.environ.get("PYO3_MAX_CYCLES", "30000"))

from pymtl3 import DefaultPassGroup  # noqa: E402
from pymtl3.passes.sim import DynamicSchedulePass as _dsp  # noqa: E402

if os.environ.get("PYO3_SCHED_PATHKEY"):
    # The fix, in process: identify the host by its structural path, not by the
    # memory address Python puts in its repr.
    def _stable_host_repr(v, top):
        try:
            host = top.get_update_block_host_component(v)
            return host._dsl.full_name
        except Exception:
            return ""

    _dsp._stable_host_repr = _stable_host_repr

from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
    O3CoreBareMetalTbCL,
    read_elf_entry,
)


def main():
    # `PYO3_SEED_GLOBAL=<int>` seeds the GLOBAL RNG with that value before the
    # DUT is built, which is the only input SimpleSchedulePass's ff / posedge_flip
    # shuffles consult (they read PYMTL3_DETERMINISTIC_SCHED, never the perm
    # seed).  Different values therefore draw different -- equally legal --
    # concurrent-commit orders, and that is the point: per the 2026-10-02 ruling
    # the shuffle correctly models flip-flops having no order, so if `lrsc`'s mode
    # FOLLOWS THE DRAW, the model is reading a value across the edge it should
    # not, and the defect lives in the model, not in a harness.
    # (Unset = don't touch the global RNG at all.)
    _gs = os.environ.get("PYO3_SEED_GLOBAL")
    if _gs is not None:
        import random

        random.seed(int(_gs))

    entry = read_elf_entry(ELF)
    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        max_cycles=MAX_CYCLES,
        cfg_initial_pc=entry,
        cfg_l2_enable=True,
        cfg_predict_latency=2,
    )
    dut.apply(DefaultPassGroup())

    def _hash(lst):
        import hashlib

        return hashlib.md5(
            "|".join(f"{getattr(b, '__name__', '?')}" for b in (lst or []))
            .encode()
        ).hexdigest()[:12]

    # ff and posedge_flip schedules are POPULATED AT FLUSH, not at apply -- and
    # their attribute names are `schedule_ff` / `schedule_posedge_flip`, not
    # `update_ff_schedule`. The first two versions of this dumped the wrong names
    # and printed d41d8cd98f00 for both: the MD5 of the EMPTY STRING. "5 seeds, 5
    # identical ff orders" was really "5 times I hashed nothing", and I reported
    # it as a null result. Any hash equal to that prefix is a missing list, not
    # an agreement, so it is now called out explicitly.
    _EMPTY_MD5 = "d41d8cd98f00"

    def _sched_hash(attr):
        lst = getattr(dut._sched, attr, None)
        h = _hash(lst)
        return f"{attr}={h if lst else h + '(EMPTY/WRONG-ATTR?)'}"

    def dump_sched(tag):
        print(
            f"SCHEDH[{tag}]",
            _sched_hash("update_schedule"),
            _sched_hash("schedule_ff"),
            _sched_hash("schedule_posedge_flip"),
            "seed=",
            os.environ.get("PYO3_SEED_GLOBAL", "unset"),
        )

    # The resolved configuration.  Both harnesses pass the same two kwargs, but
    # "same kwargs" is not "same machine": the census prints these numbers and
    # this script never did, which is why a bound mismatch would have been
    # invisible -- and a different in-flight bound changes every number below.
    _bpu0 = dut.core.frontend.bac.bpu
    print(
        f"CFG l2={_bpu0._cfg_l2_enable} latency={_bpu0._cfg_predict_latency} "
        f"bound={_bpu0._cfg_inflight_bound} "
        f"L1={_bpu0.btb._cfg_num_sets}x{_bpu0.btb._cfg_ways} "
        f"L2={getattr(getattr(_bpu0, 'l2', None), '_cfg_num_sets', None)}x"
        f"{getattr(getattr(_bpu0, 'l2', None), '_cfg_ways', None)} "
        f"hist={_bpu0._cfg_hist_depth}"
    )

    # The ordering question needs no simulation: the schedule is fixed at apply,
    # so `PYO3_SCHED_ONLY=1` prints its fingerprint and stops. This turns a
    # 6-minute-per-process experiment into a 15-second one, which matters when
    # the whole point is to sample across PROCESSES.
    if os.environ.get("PYO3_SCHED_ONLY"):
        import hashlib

        hostmap = {}
        for c in dut._dsl.all_components:
            for b in getattr(c._dsl, "upblks", set()):
                hostmap[b] = c
        names = []
        for b in dut._sched.update_schedule:
            host = hostmap.get(b, dut)
            names.append(f"{host._dsl.full_name}::{getattr(b, '__name__', '?')}")
        print(
            "SCHEDHASH",
            hashlib.md5("|".join(names).encode()).hexdigest()[:12],
            f"nblk={len(names)}",
            f"pathkey={os.environ.get('PYO3_SCHED_PATHKEY', '0')}",
            f"addr_in_key={'0x' in repr(dut.core.frontend.bac.bpu)}",
        )
        return

    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(ELF)

    cyc = 0
    # `PYO3_TICK_PROBE=1` reproduces transport_census.py's between-tick reads
    # exactly.  The two harnesses share a schedule fingerprint (b29c2fcd3bb0,
    # 99 blocks) yet land on different modes -- census 19294, this script 17420,
    # each 6-8 runs running -- and after TB construction, kwargs and reset order
    # were checked identical, the between-tick reads are the only functional
    # difference left.  If adding them moves the mode, an instrument that only
    # ever READS the model changes the model's execution, and every
    # census-produced number has to be re-read as "under the instrument".
    tick_probe = bool(os.environ.get("PYO3_TICK_PROBE"))
    peak_live = 0
    ready_low = 0
    while not dut.halted and cyc < MAX_CYCLES:
        dut.sim_tick()
        cyc += 1
        if cyc == 1:
            # AFTER the first flush, which is when ff/flip are populated.
            dump_sched("t1")
        if tick_probe:
            _bac = dut.core.frontend.bac
            # `_state_windows_in_flight` is PER-TID (a list), which is why the
            # census tool guards it with isinstance before comparing. Reading it
            # as an int crashed this arm on the first tick.
            _live = _bac._state_windows_in_flight
            _live = sum(_live) if isinstance(_live, list) else _live
            peak_live = _live if _live > peak_live else peak_live
            if _bac.bpu._cfg_l2_enable and not _bac.bpu.predict_ft.rdy():
                ready_low += 1

    bac = dut.core.frontend.bac
    bpu = bac.bpu
    perf = bpu.get_perf()
    # BACV2 exports no get_perf, so the hold census is read as an attribute --
    # the same `_state_`/`_next_` fallback `transport_census.py` uses.
    holds = None
    for prefix in ("_state_", "_next_"):
        if hasattr(bac, prefix + "ready_hold_cycles"):
            holds = getattr(bac, prefix + "ready_hold_cycles")
            break
    print(
        f"mode={cyc} exit={dut.exit_code} halted={dut.halted} "
        f"accept={perf.get('accept_count')} finalize={perf.get('finalize_count')} "
        f"holds={holds} "
        f"stall={perf.get('finalize_stall_cycles')} "
        f"retry={perf.get('retry_total')} "
        f"peak_live={peak_live} ready_low={ready_low} "
        f"pathkey={os.environ.get('PYO3_SCHED_PATHKEY', '0')} "
        f"tickprobe={int(tick_probe)}"
    )


if __name__ == "__main__":
    main()

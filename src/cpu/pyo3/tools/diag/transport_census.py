#!/usr/bin/env python3
"""Run one ELF and dump the 2A.4' transport census — the acceptance instrument
for the L1/L2 transport (plan 2026-09-28-plan-2a-l1-l2-transport.md, stage T4).

Why this exists rather than a block test: every T1/T2a pin drives the BPU or BAC
directly, so none of them can show that the transport is EXERCISED by a real
program. An L2-on run that silently fell back to the one-cycle path would pass
every suite. This prints the counters that distinguish the two.

Usage:
  python3 tools/diag/transport_census.py rv64ui-p-add --l2 1
  python3 tools/diag/transport_census.py rv64ui-p-bge --l2 1 --max-cycles 20000
"""

import argparse
import os
import random
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
PYMTL3_DIR = os.environ.get("PYO3_PYMTL3_COPY") or os.path.abspath(
    os.path.join(_HERE, "..", "..", "pymtl3")
)
sys.path.insert(0, PYMTL3_DIR)
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa"))
sys.path.insert(0, os.path.join(PYMTL3_DIR, "pyisa", "out"))
RISCV_TESTS_DIR = os.path.abspath(
    os.path.join(_HERE, "..", "..", "riscv-tests", "isa")
)

from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
    O3CoreBareMetalTbCL,
    read_elf_entry,
)
from pymtl3 import DefaultPassGroup  # noqa: E402

# The census fields, by owning block.  Names are `_state_*` because these are
# the @update_ff-committed values: what a cycle actually did, not what a
# pending buffer intends.
_BPU_FIELDS = (
    "accept_count",
    "finalize_count",
    "voided_count",
    "provisional_alloc",
    "alloc_total",
    "predict_refused",
    # T5: the L2 access path. Reported here so the armed acceptance numbers come
    # from the shared instrument rather than a one-off script.
    "l2_reads",
    "l2_hits",
    "fill_count",
    "l1_update_dropped",
    "l1_subset_violation",
    # T6: cPred-L2. `member_disagreements > 0` is the non-vacuity condition for
    # per-member vetting — at zero the second counter stage is dead weight.
    "member_disagreements",
    "cpred_l2_reads",
    "cpred_train_l1",
    "cpred_train_l2",
    "cpred_train_pair_skew",
)
_BAC_FIELDS = (
    "windows_in_flight",
    "max_windows_in_flight",
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("test", help="riscv-tests name, e.g. rv64ui-p-add")
    ap.add_argument("--l2", type=int, default=None, help="predict latency")
    ap.add_argument("--max-cycles", type=int, default=20000)
    ap.add_argument("--seed", default=None, help="PYMTL3_SCHED_PERM_SEED")
    args = ap.parse_args()

    if args.seed:
        os.environ["PYMTL3_SCHED_PERM_SEED"] = str(args.seed)
    random.seed(42)

    elf = os.path.join(RISCV_TESTS_DIR, args.test)
    if not os.path.isfile(elf):
        print(f"ERROR: ELF not found: {elf}", file=sys.stderr)
        sys.exit(1)

    over = (
        {"cfg_l2_enable": True, "cfg_predict_latency": args.l2}
        if args.l2 is not None
        else {}
    )
    dut = O3CoreBareMetalTbCL(
        exit_addr=0x80001000,
        max_threads=1,
        max_cycles=args.max_cycles,
        cfg_initial_pc=read_elf_entry(elf),
        mem_latency=0,
        tlb_latency=0,
        **over,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(elf)

    def val(obj, name):
        """These censuses are per-tid lists in one block and scalars in
        another; return whichever it is without a try/except per site."""
        v = getattr(obj, name, None)
        if isinstance(v, list):
            return v[0] if v else None
        return v

    bpu = dut.core.frontend.bac.bpu
    bac = dut.core.frontend.bac
    # Peak in-flight is a driver-side observation, not model state: the bound
    # is enforced structurally by a one-deep skid, so the model has no overflow
    # counter to read, and the number that matters is whether a real program
    # ever asked for a second window.
    peak = 0
    cyc = 0
    while not dut.halted and cyc < args.max_cycles:
        dut.sim_tick()
        cyc += 1
        live = val(bac, "_state_windows_in_flight")
        if isinstance(live, int) and live > peak:
            peak = live

    print(f"=== transport census: {args.test} ===")
    print(f"cfg_l2_enable      = {bpu._cfg_l2_enable}")
    print(f"cfg_predict_latency= {bpu._cfg_predict_latency}")
    print(f"inflight_bound     = {bpu._cfg_inflight_bound}")
    print(f"halted             = {dut.halted} cyc={cyc} exit={dut.exit_code}")
    for name in _BPU_FIELDS:
        for prefix in ("_state_", "_next_"):
            if hasattr(bpu, prefix + name):
                print(f"  bpu.{prefix}{name} = {val(bpu, prefix + name)}")
                break
    for name in _BAC_FIELDS:
        for prefix in ("_state_", "_next_"):
            if hasattr(bac, prefix + name):
                print(f"  bac.{prefix}{name} = {val(bac, prefix + name)}")
                break
    print(f"  peak windows_in_flight = {peak}")
    fin = bpu.finalized_record(0) if hasattr(bpu, "finalized_record") else None
    print(f"  finalized_record(0) live now = {fin is not None}")

    acc = val(bpu, "_state_accept_count")
    fin_n = val(bpu, "_state_finalize_count")
    void_n = val(bpu, "_state_voided_count")
    live = val(bpu, "_state_inflight_occupancy")
    prov = val(bpu, "_state_provisional_alloc")
    alloc = val(bpu, "_state_alloc_total")
    if bpu._cfg_l2_enable:
        # RULING 2: §3.9's kill set voids in-flight windows on a squash, so
        # `accept == finalize` was never the law. It held at bound 1 only
        # because the ring is empty at every cycle boundary there.
        # `live` closes the third term: a window accepted before the halt that
        # neither finalized nor was voided is residue, not a leak — measured
        # across add/bge/sw the shortfall was exactly 1 every time, which is
        # one window in the ring when the machine stopped, not a lost window.
        conserved = acc == fin_n + void_n + live
        hard = prov == 0 and peak <= bpu._cfg_inflight_bound
        print(
            f"VERDICT(l2-on): exercised={acc > 0} accept==finalize+voided"
            f"+live={conserved} ({acc}={fin_n}+{void_n}+{live}) "
            f"provisional_alloc==0={prov == 0} peak({peak})<=bound("
            f"{bpu._cfg_inflight_bound})="
            f"{peak <= bpu._cfg_inflight_bound} alloc_total={alloc} -> "
            f"{'PASS' if conserved and hard else 'FAIL'}"
        )
        # Reported apart from the safety law on purpose: a ring that never
        # filled means the configured depth was never exercised, which is a
        # failed experiment, not a working predictor.
        print(
            f"DEPTH CHECK: peak==bound -> "
            f"{peak == bpu._cfg_inflight_bound}"
        )
    else:
        # In the one-cycle configuration accept and finalize are the SAME call,
        # so both move (add: 66 each) — task #33's census-meaning defect. What
        # makes a run "dark" is that nothing is ever outstanding or killed: the
        # ring never holds a window and the kill set never fires.
        dark = void_n == 0 and live == 0 and peak == 0 and acc == fin_n
        print(
            "VERDICT(l2-off): the transport must be dark — voided==0, live==0, "
            f"peak==0, accept==finalize (got {void_n}, {live}, {peak}, "
            f"{acc}=={fin_n}) -> {'PASS' if dark else 'FAIL'}. NOTE task #33: "
            "accept_count counts ROWS here and WINDOWS when armed, so this is "
            "not yet a like-for-like control for the armed run."
        )


if __name__ == "__main__":
    main()

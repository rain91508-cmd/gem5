#!/usr/bin/env python3
"""Per-test worker used by run_all_rv64ui_p.sh (process isolation).

Runs a single rv64ui-p-* test to completion in its own process and prints one
RESULT line, matching the format of tools/sched_bisect/pyo3_run_one.py:

    RESULT <test> seed=<s> hashseed=<h> det=<d> perm=<p> exit=<code> cycles=<n> status=<...>

It honours PYO3_PYMTL3_COPY so the whole regression suite can run against an
isolated copy of the model (see tools/make_pymtl3_copy.sh).

Usage:
  python3 _run_one_test_worker.py rv64ui-p-add [--max-cycles 20000]
"""
import argparse
import os
import random
import sys

sys.setrecursionlimit(20000)

# === path setup (mirror tools/sched_bisect/pyo3_run_one.py) =================
# _HERE = src/cpu/pyo3  (this file lives directly under pyo3 root)
_HERE = os.path.abspath(os.path.dirname(__file__))
# PYO3_PYMTL3_COPY points tools at an isolated copy (see tools/make_pymtl3_copy.sh).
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

# ISA test ELF directory (read-only shared inputs)
ISA_DIR = os.path.join(_HERE, "riscv-tests", "isa")

# PYO3_TB=cachehier selects the cache-hierarchy testbench (plan-set
# 2026-10-31 section 5.3); unset/anything else keeps the bare-metal TB.
_TB_ENV = os.environ.get("PYO3_TB", "")
if _TB_ENV == "cachehier":
    _TB_NAME = "cachehier"
    from o3_testbench.o3_core_cachehier_tb_cl import (  # noqa: E402
        O3CoreCachehierTbCL as _TbCL,
        read_elf_entry,
    )
else:
    # The RESULT line must name the TB actually used: an unrecognised PYO3_TB
    # silently runs the bare-metal TB, so it is labelled `tb=default` rather
    # than echoed back as if it had been honoured.
    _TB_NAME = "default" if _TB_ENV else ""
    from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
        O3CoreBareMetalTbCL as _TbCL,
        read_elf_entry,
    )
from pymtl3 import DefaultPassGroup  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("test")
    ap.add_argument("--max-cycles", type=int, default=20000)
    ap.add_argument(
        "--cpred-l2-type",
        default="gshare",
        choices=("gshare", "bimodal", "TAGE"),
        help="cPred-L2 engine for the composed run.  TAGE implies "
        "cfg_l2_enable + predict_latency 4 (BPU 1.6.2a), so --l2 is "
        "unnecessary and a non-4 --l2 is refused by the construct.",
    )
    ap.add_argument(
        "--l2",
        type=int,
        default=None,
        help="build the core with cfg_l2_enable and this predict_latency (>= 1); "
        "omit for the one-cycle configuration. 2A.7: without this the WHOLE -p- "
        "regression runs in the configuration where §3.9's retry leg, the L1<-L2 "
        "fills and the T7d write law cannot execute -- 204 PASS there says nothing "
        "about them.",
    )
    args = ap.parse_args()

    l2_over = {"cfg_cpred_l2_type": args.cpred_l2_type}
    if args.l2 is not None:
        if args.l2 < 1:
            print(f"RESULT {args.test} status=ERROR bad --l2={args.l2}")
            return
        l2_over["cfg_l2_enable"] = True
        l2_over["cfg_predict_latency"] = args.l2
    if args.cpred_l2_type == "TAGE":
        if args.l2 is None:
            l2_over["cfg_l2_enable"] = True
            l2_over["cfg_predict_latency"] = 4
        elif args.l2 != 4:
            print(
                f"RESULT {args.test} status=ERROR TAGE needs --l2 4 "
                f"(got {args.l2})"
            )
            return

    seed = os.environ.get("PYMTL3_SEED", "42")
    hashseed = os.environ.get("PYTHONHASHSEED", "<unset>")
    det = os.environ.get("PYMTL3_DETERMINISTIC_SCHED", "")
    perm = os.environ.get("PYMTL3_SCHED_PERM_SEED", "")

    elf = (
        args.test
        if os.path.isfile(args.test)
        else os.path.join(ISA_DIR, args.test)
    )
    if not os.path.isfile(elf):
        print(f"RESULT {os.path.basename(elf)} status=MISSING elf={elf}")
        return

    exit_code = None
    cycles = -1
    status = "ERROR"
    perf_vals = None
    try:
        entry = read_elf_entry(elf)
        dut = _TbCL(
            exit_addr=0x80001000,
            max_threads=1,
            mem_latency=0,
            tlb_latency=0,
            max_cycles=args.max_cycles,
            cfg_initial_pc=entry,
            **l2_over,
        )
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        # #57/#67: record WHICH intra-cycle schedule this run used, so a row from
        # the nondeterministic shard names its order instead of just failing.
        try:
            import os as _os
            import sys as _sys

            _sys.path.insert(
                0,
                _os.path.join(
                    _os.path.dirname(_os.path.abspath(__file__)), "tools"
                ),
            )
            from sched_order import maybe_record as _record

            _record(dut)
        except Exception:
            pass  # a diagnostic must never break the run it records
        dut.wire_handlers()
        dut.load_elf(elf)
        for cycle in range(args.max_cycles):
            if dut.halted:
                exit_code = dut.exit_code
                cycles = cycle
                # Perf counters are meaningful only when the run halted
                # (PASS/FAIL); a TIMEOUT/ERROR has no end-of-run state.
                getter = getattr(dut, "get_perf_counters", None)
                if getter is not None:
                    perf_vals = getter()
                break
            dut.sim_tick()
        else:
            status = "TIMEOUT"
            cycles = args.max_cycles
        if status != "TIMEOUT":
            status = "PASS" if exit_code == 1 else "FAIL"
    except Exception as e:  # noqa: BLE001
        import traceback

        status = "ERROR"
        traceback.print_exc()
        print(f"EXC {type(e).__name__}: {e}", file=sys.stderr)

    print(
        f"RESULT {os.path.basename(elf)} seed={seed} hashseed={hashseed} "
        f"det={det or '0'} perm={perm or '0'} exit={exit_code} "
        f"cycles={cycles} status={status} "
        # 2A.7: a row must name the configuration it passed in. Without this token a
        # PASS says nothing about §3.9's retry leg, the L1<-L2 fills or the T7d write
        # law, because the dark configuration cannot reach any of them -- and nothing
        # downstream could tell the two apart.
        f"l2={args.l2 if args.l2 is not None else 0} "
        f"l2type={args.cpred_l2_type}"
        # A row must name the TB it ran on.  Only emitted for the non-default
        # TB so the default rows stay byte-identical.
        + (f" tb={_TB_NAME}" if _TB_NAME else "")
    )

    # Machine-readable perf-counter group line, emitted only on a halted
    # (PASS/FAIL) run. The runners capture this and re-emit it as a single
    # `perf=` tail token per test so the block never crosses the results
    # pipe raw. Keys are the stable registry names (no spaces), so this is
    # one space-free line; values are ints.
    if perf_vals:
        print(
            "PERF " + ",".join(f"{k}={int(v)}" for k, v in perf_vals.items())
        )


if __name__ == "__main__":
    main()

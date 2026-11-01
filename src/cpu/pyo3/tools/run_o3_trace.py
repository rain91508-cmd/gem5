#!/usr/bin/env python3
"""Run any RISC-V ELF on O3CoreCL and produce interface/line/commit traces.

This wrapper constructs O3CoreBareMetalTbCL once and generates up to three
artifacts in a single simulation:

1. Interface trace — selective text log of CL method calls
   (via CLLineTracePass).
2. Line trace — per-cycle visual line trace emitted by PyMTL3.
3. Commit trace — Spike-compatible commit log of retired instructions.

The script accepts a built-in rv64ui-p-* test name or an arbitrary ELF path.

Examples:
    # All three traces for rv64ui-p-bge
    python3 src/cpu/pyo3/tools/run_o3_trace.py rv64ui-p-bge -o /tmp/traces --seed 1

    # Only interface trace, focused on IQ/branch traffic with full args
    python3 src/cpu/pyo3/tools/run_o3_trace.py rv64ui-p-bge \
        --no-line-trace --no-commit-trace \
        -o /tmp/traces \
        --include '*.branch_iq.*' '*.iew.iq_bc_in' \
        --max-len 0 --seed 1

    # Custom ELF
    python3 src/cpu/pyo3/tools/run_o3_trace.py /path/to/my.elf \
        -o /tmp/traces --max-cycles 500000
"""

import argparse
import contextlib
import os
import random
import sys

# ---------------------------------------------------------------------------
# Path / ELF resolution
# ---------------------------------------------------------------------------


def _resolve_elf(test_arg):
    if os.path.isfile(test_arg):
        return os.path.abspath(test_arg)

    pyo3_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    candidate = os.path.join(pyo3_dir, "riscv-tests", "isa", test_arg)
    if os.path.isfile(candidate):
        return candidate

    raise FileNotFoundError(
        f"Cannot find ELF for '{test_arg}'. Tried: {test_arg} and {candidate}"
    )


def _pymtl3_dir():
    # PYO3_PYMTL3_COPY points tools at an isolated copy (see tools/make_pymtl3_copy.sh).
    env = os.environ.get("PYO3_PYMTL3_COPY")
    if env:
        print(f"[pymtl3] using COPY : {os.path.abspath(env)}")
        return os.path.abspath(env)
    d = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "pymtl3")
    )
    print(f"[pymtl3] using ORIGINAL: {d}")
    return d


# ---------------------------------------------------------------------------
# Commit trace helpers
# ---------------------------------------------------------------------------

RV_NAMES = {
    0: "zero",
    1: "ra",
    2: "sp",
    3: "gp",
    4: "tp",
    5: "t0",
    6: "t1",
    7: "t2",
    8: "s0",
    9: "s1",
    10: "a0",
    11: "a1",
    12: "a2",
    13: "a3",
    14: "a4",
    15: "a5",
    16: "a6",
    17: "a7",
    18: "s2",
    19: "s3",
    20: "s4",
    21: "s5",
}


def _format_commit_line(pc, seq, dests):
    lines = [f"core 0: 0x{pc:08x} seq={seq}"]
    for cls, idx, pid, pval in dests:
        if cls == 0 and idx < 32:  # IntRegClass
            nm = RV_NAMES.get(idx, f"x{idx}")
            lines.append(
                f"core 0: 0 0x{pc:08x} x{idx} 0x{pval:016x}  ({nm}=P{pid})"
            )
    return lines


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Run a RISC-V ELF on O3CoreCL and produce trace files."
    )
    parser.add_argument(
        "test",
        help="ELF file path or rv64ui-p-* test name (looked up in riscv-tests/isa).",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        default=".",
        help="Directory for generated trace files (default: current directory).",
    )
    parser.add_argument(
        "--ifc-output",
        default=None,
        help="Override interface trace file path.",
    )
    parser.add_argument(
        "--line-output",
        default=None,
        help="Override line trace file path.",
    )
    parser.add_argument(
        "--commit-output",
        default=None,
        help="Override commit trace file path.",
    )
    parser.add_argument(
        "--no-ifc-trace",
        dest="ifc_trace",
        action="store_false",
        default=True,
        help="Disable interface trace generation.",
    )
    parser.add_argument(
        "--no-line-trace",
        dest="line_trace",
        action="store_false",
        default=True,
        help="Disable line trace generation.",
    )
    parser.add_argument(
        "--no-commit-trace",
        dest="commit_trace",
        action="store_false",
        default=True,
        help="Disable commit trace generation.",
    )
    parser.add_argument(
        "--include",
        nargs="+",
        default=["*"],
        help="Glob patterns for interface paths to include (default: '*').",
    )
    parser.add_argument(
        "--exclude",
        nargs="+",
        default=[],
        help="Glob patterns for interface paths to exclude.",
    )
    parser.add_argument(
        "--max-len",
        type=int,
        default=120,
        help="Max argument/return string length before truncation (default: 120). "
        "Set to 0 for full payloads.",
    )
    parser.add_argument(
        "--trace-rdy",
        action="store_true",
        help="Also log rdy() probes for non-blocking interfaces.",
    )
    parser.add_argument(
        "--max-cycles",
        type=int,
        default=200_000,
        help="Simulation cycle limit (default: 200000).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Intra-cycle schedule seed. Sets PYMTL3_SCHED_PERM_SEED (the only "
        "knob pymtl3 actually reads for schedule order) and PYMTL3_SEED, and "
        "derives random.seed from it. See --sched-random for why that matters.",
    )
    parser.add_argument(
        "--sched-random",
        action="store_true",
        help="Use pymtl3's DEFAULT intra-cycle order instead of the deterministic "
        "base order. Under this mode a cycle count is NOT reproducible across "
        "processes: measured on rv64ui-p-add, 5 consecutive solo runs of the "
        "identical command gave 1873, 1873, 2456, 1873, 2456 while the committed "
        "streams were byte-identical (md5 c5220eccc0c9) in all five — a 583-cycle, "
        "a quarter of the run, pure-timing divergence. Cause, stated by pymtl3 "
        "(DynamicSchedulePass.schedule_intra_cycle): the block set `V` is a Python "
        "set and its iteration order 'depends on id()/hash of function objects, "
        "which varies across processes'. PYTHONHASHSEED does not fix it (that "
        "governs str/bytes hashing, not default object hashing — verified: "
        "PYTHONHASHSEED 0/1/2/3 at launch all gave 2729), and setting it inside an "
        "already-running interpreter does not set it at all. The perm seed does not "
        "reach this either: 13 distinct PYMTL3_SCHED_PERM_SEED values all produced "
        "the SAME family, so the fast order is not a tie-break the seeded shuffle "
        "can choose. #57: the order dependence is a model defect (a missing "
        "constraint), and this flag exists to hunt it, not to publish through it.",
    )

    parser.add_argument(
        "--cpred-l2-type",
        default="gshare",
        choices=("gshare", "bimodal", "TAGE"),
        help="cPred-L2 engine for the composed core.  TAGE implies "
        "cfg_l2_enable + predict_latency 4 (BPU 1.6.2a).",
    )
    parser.add_argument(
        "--l2",
        type=int,
        default=None,
        help="Arm the L2 transport at this predict latency (omit for the "
        "one-cycle configuration, unless --cpred-l2-type TAGE).",
    )
    parser.add_argument(
        "--mem-latency",
        type=int,
        default=0,
        help="Memory response latency in cycles (default: 0).",
    )
    parser.add_argument(
        "--tlb-latency",
        type=int,
        default=0,
        help="TLB response latency in cycles (default: 0).",
    )

    args = parser.parse_args(argv)

    if args.seed is not None:
        os.environ["PYMTL3_SEED"] = str(args.seed)
        # PYMTL3_SCHED_PERM_SEED is the knob the scheduler actually reads, and
        # setting it implies pymtl3's deterministic base order as well (its own
        # code: a permutation seed only makes sense on a reproducible base).
        os.environ["PYMTL3_SCHED_PERM_SEED"] = str(args.seed)
        # Inert for THIS interpreter — PYTHONHASHSEED only takes effect at
        # interpreter startup. Kept for any child process, and no longer claimed
        # as the reason `--seed` is reproducible.
        os.environ["PYTHONHASHSEED"] = str(args.seed)
        random.seed(args.seed)
    if not args.sched_random:
        os.environ.setdefault("PYMTL3_DETERMINISTIC_SCHED", "1")
    # Every published cycle number has to name its schedule mode, so print it.
    print(
        "SCHEDULE: "
        + (
            "RANDOM (process-nondeterministic; cycle counts NOT reproducible)"
            if args.sched_random
            else "deterministic base order"
        )
        + "  perm_seed="
        + os.environ.get("PYMTL3_SCHED_PERM_SEED", "none")
    )

    elf_path = _resolve_elf(args.test)
    test_name = os.path.splitext(os.path.basename(elf_path))[0]
    os.makedirs(args.output_dir, exist_ok=True)

    ifc_path = args.ifc_output or os.path.join(
        args.output_dir, f"{test_name}.ifc.trace"
    )
    line_path = args.line_output or os.path.join(
        args.output_dir, f"{test_name}.line.trace"
    )
    commit_path = args.commit_output or os.path.join(
        args.output_dir, f"{test_name}.commit.trace"
    )

    # Import PyMTL3 and the testbench after seed env vars are set.
    sys.path.insert(0, _pymtl3_dir())
    os.chdir(_pymtl3_dir())

    import pymtl3  # noqa: F401

    # PYO3_TB=cachehier selects the cache-hierarchy testbench (plan-set
    # 2026-10-31 section 5.3); unset/anything else keeps the bare-metal TB.
    if os.environ.get("PYO3_TB", "") == "cachehier":
        from o3_testbench.o3_core_cachehier_tb_cl import (
            O3CoreCachehierTbCL as _TbCL,
            read_elf_entry,
        )
    else:
        from o3_testbench.o3_core_bare_metal_tb_cl import (
            O3CoreBareMetalTbCL as _TbCL,
            read_elf_entry,
        )
    from pymtl3 import DefaultPassGroup
    from pymtl3.passes.tracing.CLLineTracePass import CLLineTracePass

    elf_entry = read_elf_entry(elf_path)
    print(f"ELF: {elf_path}")
    print(f"entry: {elf_entry:#x}")
    print(
        f"ifc_trace={args.ifc_trace} include={args.include} exclude={args.exclude}"
    )
    print(f"line_trace={args.line_trace} commit_trace={args.commit_trace}")
    print(f"max_len={args.max_len} seed={args.seed}")

    l2_over = {"cfg_cpred_l2_type": args.cpred_l2_type}
    if args.l2 is not None:
        l2_over["cfg_l2_enable"] = True
        l2_over["cfg_predict_latency"] = args.l2
    if args.cpred_l2_type == "TAGE" and args.l2 is None:
        l2_over["cfg_l2_enable"] = True
        l2_over["cfg_predict_latency"] = 4
    dut = _TbCL(
        exit_addr=0x80001000,
        max_threads=1,
        mem_latency=args.mem_latency,
        tlb_latency=args.tlb_latency,
        max_cycles=args.max_cycles,
        cfg_initial_pc=elf_entry,
        **l2_over,
    )

    ifc_file = None
    if args.ifc_trace:
        ifc_file = open(ifc_path, "w")
        dut.set_metadata(CLLineTracePass.text_trace, True)
        dut.set_metadata(CLLineTracePass.text_trace_include, args.include)
        if args.exclude:
            dut.set_metadata(CLLineTracePass.text_trace_exclude, args.exclude)
        if args.max_len != 120:
            dut.set_metadata(CLLineTracePass.text_trace_max_len, args.max_len)
        if args.trace_rdy:
            dut.set_metadata(CLLineTracePass.text_trace_rdy, True)
        dut.set_metadata(CLLineTracePass.text_trace_output, ifc_file)

    dut.apply(
        DefaultPassGroup(
            linetrace=args.line_trace, cl_ifc_trace=args.ifc_trace
        )
    )

    commit = dut.core.control.commit
    rob = dut.core.control.rob
    prf = dut.core.iew.phys_reg_file

    # ADR-0050 #57 hunt, env-gated (SCHED_HUNT_DUMP=<index.tsv path>). Records the
    # intra-cycle order THIS process runs under, alongside the cycle count it
    # produces, in one process — which is the whole point: the fast family is
    # unreachable by perm seed (measured: 13 seeds, one family), so it has to be
    # found by sampling nondeterministic runs, and `dump_sched_hq.py` never ticks,
    # so it cannot pair an order with a result.
    #
    # Generated SCC wrappers are read via their own __name__, which pymtl3 sets to
    # "SCC<n>__member,member,..." — the unconstrained @update_once blocks whose
    # relative order is the thing under investigation are FUSED into those wrappers,
    # so a host-qualified top-level-only dump would hide exactly the difference.
    _hunt_path = os.environ.get("SCHED_HUNT_DUMP")
    _hunt_names: list = []
    _hunt_hash = ""
    if _hunt_path:
        import hashlib

        _hostmap = {}
        for _c in dut._dsl.all_components:
            for _b in getattr(_c._dsl, "upblks", set()):
                _hostmap[_b] = _c
            for _b in getattr(_c._dsl, "update_ff", set()):
                _hostmap[_b] = _c
        for _b in dut._sched.update_schedule:
            _h = _hostmap.get(_b, dut)
            _hunt_names.append(
                f"{_h._dsl.full_name}::{getattr(_b, '__name__', None) or repr(_b)}"
            )
        _hunt_hash = hashlib.sha1(
            "\n".join(_hunt_names).encode()
        ).hexdigest()[:12]

    line_file = None
    commit_file = None

    def _simulation_body(commit_fh):
        prev_cmt_sn = commit._state_last_committed_seqnum[0]

        if args.commit_trace:
            commit_fh.write(
                f"=== CL commit log ({os.path.basename(elf_path)}) ===\n"
            )

        for cycle in range(args.max_cycles):
            if dut.halted:
                if args.commit_trace:
                    commit_fh.write(
                        f"# HALTED cyc={cycle} exit={dut.exit_code}\n"
                    )
                break

            # Pre-tick snapshot of EVERY live ROB entry, keyed by seqnum.
            # Batch commit (N-wide) retires up to commitWidth entries in one
            # tick; emitting only the pre-tick head would drop the rest of
            # the batch from the trace.  All entries that retire this tick
            # have seqnum in (prev_cmt_sn, post-tick tail seqnum].
            snap = None
            if args.commit_trace and rob._state_count[0] > 0:
                snap = {}
                hp = rob._state_head_ptr[0]
                cnt = rob._state_count[0]
                for i in range(cnt):
                    entry = rob._state_rob_entries[
                        (hp + i) % rob._cfg_rob_size
                    ]
                    dests = []
                    for d in range(entry.num_dests):
                        fr = entry.flat_dest_reg[d]
                        pr = entry.phys_dest_reg[d]
                        try:
                            pval = (
                                prf.state_int[pr.flat_index]
                                & 0xFFFFFFFFFFFFFFFF
                            )
                        except IndexError:
                            pval = 0
                        dests.append(
                            (fr.reg_class, fr.index, pr.flat_index, pval)
                        )
                    snap[entry.seqnum] = (entry.pc, entry.seqnum, dests)

            dut.sim_tick()

            if args.commit_trace:
                cmt_sn = commit._state_last_committed_seqnum[0]
                if cmt_sn != prev_cmt_sn and snap is not None:
                    for sn in sorted(
                        s2 for s2 in snap if prev_cmt_sn < s2 <= cmt_sn
                    ):
                        pc, seq, dests = snap[sn]
                        for line in _format_commit_line(pc, seq, dests):
                            commit_fh.write(line + "\n")
                prev_cmt_sn = cmt_sn

    def _run_with_line_trace(commit_fh):
        # Capture both the reset line-trace lines and the per-tick line trace
        # by redirecting stdout to the line-trace file for the whole run.
        nonlocal line_file
        line_file = open(line_path, "w")
        with contextlib.redirect_stdout(line_file):
            dut.sim_reset()
            dut.wire_handlers()
            dut.load_elf(elf_path)
            _simulation_body(commit_fh)

    def _run_without_line_trace(commit_fh):
        dut.sim_reset()
        dut.wire_handlers()
        dut.load_elf(elf_path)
        _simulation_body(commit_fh)

    try:
        if args.line_trace:
            if args.commit_trace:
                with open(commit_path, "w") as commit_file:
                    _run_with_line_trace(commit_file)
            else:
                _run_with_line_trace(None)
        else:
            if args.commit_trace:
                with open(commit_path, "w") as commit_file:
                    _run_without_line_trace(commit_file)
            else:
                _run_without_line_trace(None)
    finally:
        if ifc_file is not None:
            ifc_file.close()
        if line_file is not None:
            line_file.close()

    halted = dut.halted
    exit_code = dut.exit_code if halted else None
    cycle = dut.sim_cycle_count()

    print(f"HALTED={halted} EXIT={exit_code} CYCLES={cycle}")
    if _hunt_path:
        _hunt_dir = os.path.dirname(_hunt_path) or "."
        os.makedirs(_hunt_dir, exist_ok=True)
        with open(_hunt_path, "a") as _f:
            _f.write(f"{cycle}\t{_hunt_hash}\t{test_name}\n")
        _order_file = os.path.join(_hunt_dir, f"sched_{_hunt_hash}.txt")
        if not os.path.exists(_order_file):
            with open(_order_file, "w") as _f:
                _f.write("\n".join(_hunt_names) + "\n")
        print(f"SCHED_HUNT cycles={cycle} order={_hunt_hash}")
    outputs = []
    if args.ifc_trace:
        size = os.path.getsize(ifc_path)
        outputs.append(("IFC", ifc_path, size))
    if args.line_trace:
        size = os.path.getsize(line_path)
        outputs.append(("LINE", line_path, size))
    if args.commit_trace:
        size = os.path.getsize(commit_path)
        outputs.append(("COMMIT", commit_path, size))
    for kind, path, size in outputs:
        print(f"{kind}_TRACE: {path} ({size} bytes)")

    if halted and exit_code == 1:
        print("RESULT: PASS")
        return 0
    else:
        print("RESULT: FAIL")
        return 1


if __name__ == "__main__":
    sys.exit(main())

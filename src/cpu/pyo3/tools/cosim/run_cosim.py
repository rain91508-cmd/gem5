#!/usr/bin/env python3
"""run_cosim — CLI for the strict-lockstep Spike co-simulation (Task B).

Replaces the offline ``tools/diag/commit_log.py`` + ``tools/diag/diff_spike.py``
pair with one online run::

    PYO3_PYMTL3_COPY=.../sa-cosim-driver-pymtl3 \
      python3 tools/cosim/run_cosim.py --test rv64ui-p-add

Exit status: 0 = GREEN (zero mismatch through to the same end), 1 = MISMATCH,
2 = ERROR/incomplete.  ``--seed-set`` runs the D22 v1 bar (rv64ui-p-add, -and,
-rvc, -fmadd, -lrsc); one TB build per process is the unit of reproducibility
(Task C finding 4), so each test runs in its own subprocess.

D21: co-simulation is opt-in.  This script is the explicit opt-in; the library
``cosim.run_cosim`` additionally refuses to run unless ``PYO3_COSIM=1`` is set
or ``--enable`` is passed, so a CL regression cannot trip over it.
"""
import argparse
import json
import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import cosim  # noqa: E402

# The D22 v1 bar: named -p- seed set with the cycle caps measured on this model
# (rv64ui-p-add halts ~cycle 2452, ua-p-lrsc needs ~5x more).
SEED_SET = [
    ("rv64ui-p-add", 3000),
    ("rv64ui-p-and", 3000),
    ("rv64uc-p-rvc", 6000),
    ("rv64uf-p-fmadd", 6000),
    ("rv64ua-p-lrsc", 80000),
]


def one(cfg, enabled: bool, dut: str = "python") -> int:
    if not (enabled or cosim.cosim_enabled()):  # D21
        print(
            "cosim is DISABLED (D21): set PYO3_COSIM=1 or pass --enable",
            file=sys.stderr,
        )
        return 2
    if dut == "compiled":
        import cosim_compiled

        res = cosim_compiled.run_cosim_compiled(cfg)
    else:
        res = cosim.run_cosim(cfg)
    print(res.report)
    if res.verdict == "GREEN":
        print(f"RESULT {cfg.name}: GREEN")
        return 0
    if res.verdict == "MISMATCH":
        print(
            f"RESULT {cfg.name}: MISMATCH at commit "
            f"{res.mismatch_commit} pc=0x{res.mismatch_pc:x} "
            f"field={res.mismatches[0].field if res.mismatches else '?'}"
        )
        return 1
    print(f"RESULT {cfg.name}: ERROR")
    return 2


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--test",
        default=None,
        help="riscv-tests ISA test name (default: basename of --elf)",
    )
    ap.add_argument("--elf", default=None, help="explicit ELF path")
    ap.add_argument(
        "--isa",
        default="rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz",
        help="Spike --isa string (D20 amendment 2026-11-18, F4 Q1=B; "
        "C1 cluster ruling 2026-11-20; P14 2026-11-23: gold is the "
        "single all-in superset "
        "rv64gc_zicclsm_zba_zbb_zbc_zbs_zfh_zbkb_zbkx_zicond_zicntr_zicboz "
        "— zicboz, NOT bare zicbo; zicbom/zicbop out)",
    )
    ap.add_argument("--start-pc", type=lambda x: int(x, 0), default=0x80000000)
    ap.add_argument("--priv", default="", help="'' => Spike default (MSU)")
    ap.add_argument(
        "--exit-addr", type=lambda x: int(x, 0), default=0x80001000
    )
    ap.add_argument("--max-cycles", type=int, default=3000)
    ap.add_argument(
        "--skew-window",
        type=int,
        default=64,
        help="D16 store-stream skew window, in commits",
    )
    ap.add_argument(
        "--term-bound",
        type=int,
        default=2000,
        help="extra Spike insns allowed to reach the same end",
    )
    ap.add_argument(
        "--max-report",
        type=int,
        default=1,
        help="D1 fail-fast is 1.  >1 prints that many mismatches "
        "and keeps comparing — a findings lens, never a "
        "pass: the verdict stays MISMATCH",
    )
    ap.add_argument(
        "--sc-verdict",
        type=int,
        default=1,
        choices=(-1, 0, 1),
        help="value armed with source=always: 1 pass, 0 fail, "
        "-1 = leave Spike's own reservation in charge "
        "(unused by the default source=spike)",
    )
    ap.add_argument(
        "--sc-verdict-source",
        choices=("spike", "cl", "always"),
        default="spike",
        help="D19 (revised 2026-09-12) source. 'spike' (DEFAULT) "
        "= arm nothing: Spike's own reservation decides and the "
        "SC's rd is CHECKED against the CL's by the normal int "
        "compare; 'cl' = back-annotate the CL monitor's verdict "
        "(diagnostic); 'always' = arm --sc-verdict literally "
        "(diagnostic; pass was measured HARMFUL on lrsc)",
    )
    ap.add_argument(
        "--enable",
        action="store_true",
        help="explicit opt-in (equivalent to PYO3_COSIM=1)",
    )
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument(
        "--dut",
        choices=("python", "compiled"),
        default="python",
        help="DUT variant: 'compiled' runs the Codon-compiled "
        "core as the DUT (compiled-cosim landing; rows are "
        "named cosim-compiled-* and are report-only until "
        "full-cosim-p equivalence is shown)",
    )
    ap.add_argument(
        "--engine-dir",
        default=None,
        help="compiled DUT: the baked engine directory "
        "(engine.so + fields.json; default: the "
        "PYO3_COSIM_ENGINE_DIR env var or the landing bake)",
    )
    ap.add_argument(
        "--seed-set",
        action="store_true",
        help=f"run the D22 v1 bar {dict(SEED_SET)} in one "
        "subprocess per test",
    )
    ap.add_argument(
        "--json",
        default=None,
        help="write a machine-readable summary here (seed-set)",
    )
    args = ap.parse_args()

    if args.seed_set:
        rows = []
        for name, cyc in SEED_SET:
            elf = os.path.join(cosim.RISCV_TESTS_DIR, name)
            cmd = [
                sys.executable,
                os.path.join(_HERE, "run_cosim.py"),
                "--elf",
                elf,
                "--test",
                name,
                "--isa",
                args.isa,
                "--max-cycles",
                str(max(args.max_cycles, cyc)),
                "--skew-window",
                str(args.skew_window),
                "--term-bound",
                str(args.term_bound),
                "--enable",
                "--quiet",
                "--max-report",
                str(args.max_report),
                "--sc-verdict-source",
                args.sc_verdict_source,
                "--sc-verdict",
                str(args.sc_verdict),
            ]
            if args.dut == "compiled":
                cmd += ["--dut", "compiled"]
                if args.engine_dir:
                    cmd += ["--engine-dir", args.engine_dir]
            env = dict(os.environ)
            r = subprocess.run(cmd, env=env, capture_output=True, text=True)
            out = r.stdout + r.stderr
            first_field = ""
            for line in out.splitlines():
                if line.startswith("  [1] "):
                    first_field = line.strip()
            rows.append(
                dict(
                    test=(
                        f"cosim-compiled-{name}"
                        if args.dut == "compiled"
                        else name
                    ),
                    rc=r.returncode,
                    verdict={0: "GREEN", 1: "MISMATCH", 2: "ERROR"}.get(
                        r.returncode, "?"
                    ),
                    first_field=first_field,
                    log=out,
                )
            )
            print(
                f"[seed-set] {name:16s} rc={r.returncode} "
                f"{rows[-1]['verdict']}{' ' + first_field if first_field else ''}",
                flush=True,
            )
            keep = os.environ.get("COSIM_KEEP_LOG")
            if keep:
                with open(os.path.join(keep, f"{name}.cosim.log"), "w") as f:
                    f.write(out)
        if args.json:
            with open(args.json, "w") as f:
                json.dump(rows, f, indent=1)
        bad = [r["test"] for r in rows if r["rc"] != 0]
        print(
            "=== D22 v1 bar:",
            "GREEN on all 5" if not bad else f"not green: {bad}",
        )
        return 0 if not bad else 1

    if not args.elf and not args.test:
        args.test = "rv64ui-p-add"  # legacy default kept
    elf = args.elf or os.path.join(cosim.RISCV_TESTS_DIR, args.test)
    if args.test is None:
        args.test = os.path.basename(args.elf)
    if not os.path.isfile(elf):
        print(f"ERROR: ELF not found: {elf}", file=sys.stderr)
        return 2
    if args.dut == "compiled" and args.engine_dir:
        os.environ["PYO3_COSIM_ENGINE_DIR"] = args.engine_dir
    cfg = cosim.CosimConfig(
        elf=elf,
        name=(
            f"cosim-compiled-{args.test}"
            if args.dut == "compiled"
            else args.test
        ),
        isa=args.isa,
        start_pc=args.start_pc,
        priv=args.priv,
        exit_addr=args.exit_addr,
        max_cycles=args.max_cycles,
        skew_window=args.skew_window,
        term_bound=args.term_bound,
        max_report=max(1, args.max_report),
        quiet=args.quiet,
        sc_verdict_source=args.sc_verdict_source,
        sc_verdict=args.sc_verdict,
    )
    return one(cfg, args.enable, dut=args.dut)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Is the model's committed behaviour invariant to @update_ff commit order?

Why this exists. ``SimpleSchedulePass.schedule_ff`` is::

    top._sched.schedule_ff = list( top.get_all_update_ff().copy() )

three lines under the code that DOES honour ``PYMTL3_DETERMINISTIC_SCHED`` for the
intra-cycle block set. ``get_all_update_ff()`` returns a Python **set** of function
objects, so the commit order is ``id()``-derived: reproducible for a fixed source
tree (addresses are a deterministic function of what allocates), and free to move
when the source, or even the amount of output the driver prints, changes. Nothing
pins it and ``tools/sched_order.py`` does not hash it -- ``order_signature`` reads
``_sched.update_schedule``, which by construction excludes ff blocks -- so a run
recorded as ``perm=<x> order=<y>`` does not name its commit order (ADR-0053).

WHAT THIS INSTRUMENT MEASURED, which is the reason it is checked in rather than a
scratch script (task #118, 2026-10-23; ADR-0053). Five ELFs, ~140 runs, perturbing
the order of the existing 46 ``@update_ff`` blocks -- each moved to the end of the
list in turn, and the whole list reversed:

    rv64ui-p-add        46/46 @ 2456, reversal 2456   stream identical (473 lines)
    rv64mi-p-illegal    46/46 @ 4544, reversal 4548   stream identical (350 lines)
    rv64ud-p-move       46/46 @ 2699, reversal 2699   stream identical (1037 lines)
    memcpy              reversal only 37793 -> 37795  stream identical (42858 lines)
    median              reversal only 47935 -> 47935  stream identical (18288 lines)

So: **architectural results are order-invariant, cycle counts are not**, and the
sensitivity needs a wholesale reorder -- no single-block placement moved anything.
The consequence for every gate in this project is the rule, not the table: a
committed stream is evidence about a change, a cycle delta is not, and
"reproducible per tree" is not evidence of causality either.

Usage::

    python3 tools/diag/ff_order_sweep.py --elf rv64mi-p-illegal --perm 941773581
    python3 tools/diag/ff_order_sweep.py --elf riscv-tests/benchmarks/memcpy.riscv --reversal-only

The patch orders blocks; it changes no block body and no model file, and it is
installed in the CHILD process only (``--child``), which is why the parent can
diff streams without touching the scheduler itself.

Known trap, recorded because it is the obvious way to get this wrong: the sort key
is the host component's ``_dsl.full_name`` path. ``repr(component)`` is Python's
default object repr and carries a memory address, so an address-keyed "pin" is
only stable while the allocation history is -- which is also a caveat on the
intra-cycle pin in the vendored fork, whose key starts with ``repr(host)``.
"""

import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYO3 = os.path.abspath(os.path.join(HERE, "..", ".."))
MODEL = os.path.join(PYO3, "pymtl3")
TRACE_TOOL = os.path.join(PYO3, "tools", "run_o3_trace.py")

STREAM_RE = re.compile(r"^core [0-9]+: 0x[0-9a-f]+(?= seq=)")


def _install_ff_patch():
    """Order the existing @update_ff blocks per FFSORT / FFMOVE. Child-side only."""
    from pymtl3.passes.sim.SimpleSchedulePass import SimpleSchedulePass

    orig = SimpleSchedulePass.schedule_ff

    def schedule_ff(self, top):
        orig(self, top)
        hostmap = {}
        for comp in top._dsl.all_components:
            for blk in getattr(comp._dsl, "update_ff", set()):
                hostmap[blk] = comp

        def name(b):
            host = hostmap.get(b, top)
            try:
                path = host._dsl.full_name
            except AttributeError:
                path = repr(host)
            return f"{path}::{getattr(b, '__name__', '')}"

        lst = top._sched.schedule_ff
        lst.sort(key=name)
        mode = os.environ.get("FFSORT", "1")
        if mode == "2":
            lst.reverse()
        move = os.environ.get("FFMOVE")
        if move:
            for i, b in enumerate(lst):
                if move in name(b):
                    lst.append(lst.pop(i))
                    break
        if os.environ.get("FFDUMP"):
            for i, b in enumerate(lst):
                print(f"FF {i:04d} {name(b)}")

    SimpleSchedulePass.schedule_ff = schedule_ff


def run_child(args):
    """One simulation with the FF patch installed, via tools/run_o3_trace.py."""
    sys.path.insert(0, MODEL)
    sys.path.insert(0, os.path.join(HERE, ".."))
    _install_ff_patch()
    import run_o3_trace

    sys.exit(run_o3_trace.main(args))


def _stream_of(path):
    """The committed PC stream, `seq=` dropped: the comparison object."""
    out = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = STREAM_RE.match(line)
            if m:
                out.append(m.group(0))
    return out


def _cycle_of(log):
    m = re.search(r"CYCLES[=: ]*(\d+)", log or "")
    return m.group(1) if m else "NOHALT"


def _run_one(elf, outdir, *, ffsort="1", ffmove=None, perm="1", max_cycles="120000"):
    env = dict(os.environ)
    env.update(
        PYO3_PYMTL3_COPY=MODEL,
        FFSORT=ffsort,
        PYMTL3_DETERMINISTIC_SCHED="1",
        PYMTL3_SCHED_PERM_SEED=perm,
        PYMTL3_SEED="0",
        PYTHONHASHSEED="0",
    )
    if ffmove:
        env["FFMOVE"] = ffmove
    os.makedirs(outdir, exist_ok=True)
    proc = subprocess.run(
        [
            sys.executable,
            os.path.abspath(__file__),
            "--child",
            elf,
            "--no-ifc-trace",
            "--no-line-trace",
            "--seed",
            "1",
            "--max-cycles",
            max_cycles,
            "-o",
            outdir,
        ],
        env=env,
        cwd=PYO3,
        capture_output=True,
        text=True,
        timeout=7200,
    )
    name = os.path.basename(elf).replace(".riscv", "")
    trace = os.path.join(outdir, f"{name}.commit.trace")
    if not os.path.exists(trace):
        return "NOTRACE", "-", [], proc.stdout[-400:]
    return "PASS?" if "RESULT: PASS" in proc.stdout else "SEE-LOG", _cycle_of(
        proc.stdout
    ), _stream_of(trace), ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--child", action="store_true")
    ap.add_argument("--elf", default="rv64mi-p-illegal")
    ap.add_argument("--perm", default="941773581")
    ap.add_argument("--reversal-only", action="store_true")
    ap.add_argument("--out", default="/tmp/ff_order_sweep")
    ap.add_argument("rest", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)

    if args.child:
        run_child(args.rest)

    base = os.path.join(args.out, os.path.basename(args.elf).replace(".riscv", ""))
    print(f"== FF-order invariance sweep: {args.elf} (perm {args.perm})")
    tag, cyc, stream, err = _run_one(args.elf, base + ".sorted", perm=args.perm)
    if not stream:
        print(f"baseline produced no trace: {err}")
        return 1
    ref = stream
    print(f"baseline (path-sorted): {tag} cycles={cyc} lines={len(ref)}")

    fails = 0
    modes = [("reversal", dict(ffsort="2"))]
    if not args.reversal_only:
        dump_env = dict(os.environ, FFDUMP="1", FFSORT="1",
                        PYO3_PYMTL3_COPY=MODEL, PYMTL3_DETERMINISTIC_SCHED="1",
                        PYMTL3_SCHED_PERM_SEED=args.perm, PYMTL3_SEED="0",
                        PYTHONHASHSEED="0")
        pr = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--child", args.elf,
             "--no-ifc-trace", "--no-line-trace", "--seed", "1", "--max-cycles",
             "2000", "-o", base + ".dump"],
            env=dump_env, cwd=PYO3, capture_output=True, text=True, timeout=900,
        )
        blocks = [l.split(" ", 2)[2] for l in pr.stdout.splitlines() if l.startswith("FF ")]
        print(f"{len(blocks)} @update_ff blocks; sweeping one-to-end moves")
        modes = [(f"move:{b}", dict(ffmove=b)) for b in blocks] + modes

    for label, kw in modes:
        tag, cyc, stream, err = _run_one(args.elf, base + ".one", perm=args.perm, **kw)
        same = stream == ref
        if not same:
            fails += 1
        flag = "stream-IDENTICAL" if same else "STREAM-CHANGED"
        print(f"  {label[:52]:52s} cycles={cyc:>7s} {flag}")
    print(
        f"== verdict: {fails} stream change(s) across {len(modes)} order perturbations"
        f"  (cycles moving is EXPECTED; a stream moving is the finding)"
    )
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

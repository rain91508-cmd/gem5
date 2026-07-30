#!/usr/bin/env python3
"""Compare schedule orders of failing vs passing seeds (coarse first look).

For every pair of schedule entries (A,B), record which comes first in each
schedule.  Report pairs where the failing seeds are CONSISTENTLY opposite to
the passing seeds -- a candidate missing M<U / U<U constraint.

NOTE: this operates on PLAIN (non-host-qualified) schedule dumps
(DUMP_SCHED from pyo3_run_one.py) and often finds NO consistently-inverted
pair — that alone does not rule out a schedule-order bug. Use the
host-qualified per-seed bisection flow (compute_candidates.py + greedy_min.py)
for the rigorous analysis.

Usage:
  python3 analyze_order.py --base /tmp/perm --fail 3,6,7 --passing 0,1,2,4,5,8,9
"""
import argparse
import itertools


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="/tmp/perm",
                    help="dir with sched_<seed>.txt plain dumps")
    ap.add_argument("--fail", default="3,6,7")
    ap.add_argument("--passing", default="0,1,2,4,5,8,9")
    args = ap.parse_args()

    FAIL = {int(s) for s in args.fail.split(",")}
    PASS = {int(s) for s in args.passing.split(",")}

    def load(s):
        with open(f"{args.base}/sched_{s}.txt") as f:
            return [l.rstrip("\n") for l in f if l.strip()]

    sched = {s: load(s) for s in FAIL | PASS}
    nblk = {len(v) for v in sched.values()}
    assert len(nblk) == 1, f"schedules differ in length: {nblk}"

    # pair order: for each schedule, (A,B) -> +1 if A before B, -1 otherwise
    def pair_orders(seq):
        pos = {name: i for i, name in enumerate(seq)}
        out = {}
        for a, b in itertools.combinations(seq, 2):
            out[(a, b)] = 1 if pos[a] < pos[b] else -1
        return out

    fail_orders = {s: pair_orders(sched[s]) for s in FAIL}
    pass_orders = {s: pair_orders(sched[s]) for s in PASS}

    # candidate: in every fail, A before B; in every pass, B before A (or vice versa)
    candidates = []
    anyfail = next(iter(FAIL))
    allpairs = set(fail_orders[anyfail])
    for p in allpairs:
        a, b = p
        try:
            fo = set(fail_orders[s][p] for s in FAIL)
            po = set(pass_orders[s][p] for s in PASS)
        except KeyError:
            continue
        if len(fo) == 1 and len(po) == 1 and fo != po:
            candidates.append((a, b, next(iter(fo)), next(iter(po))))

    print(f"FAIL seeds={sorted(FAIL)}  PASS seeds={sorted(PASS)}")
    print(f"pairs with consistent fail/pass inversion: {len(candidates)}\n")
    for a, b, fo, po in candidates:
        fstr = f"{a} before {b}" if fo == 1 else f"{b} before {a}"
        pstr = f"{a} before {b}" if po == 1 else f"{b} before {a}"
        print(f"  FAIL: {fstr:40s}  PASS: {pstr}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Compute candidate U<U constraints for a failing seed.

For failing seed F, a pair (A,B) is a candidate iff:
  - in seed F, B comes before A (failing order),
  - in ALL passing seeds, A comes before B (passing consensus),
  - A and B are different blocks.

Adding U(A) < U(B) forces the passing-consensus order.

Inputs are host-qualified schedule dumps produced by dump_sched_hq.py,
one per seed, at <hqdir>/sched_<seed>.txt.

Usage:
  python3 compute_candidates.py <failing-seed> \
      [--hqdir /tmp/sched_hq] [--seeds 0,1,2,3,4,5,6,7,8,9] [--fail 3,6,7] \
      [--out /tmp/candidates_<seed>.txt]

Writes tab-separated "A\tB" lines (meaning: constrain U(A) < U(B)).
"""
import argparse
import os


def load(hqdir, seed):
    with open(os.path.join(hqdir, f"sched_{seed}.txt")) as f:
        return [l.strip() for l in f if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", type=int, help="failing seed to analyze")
    ap.add_argument("--hqdir", default="/tmp/sched_hq")
    ap.add_argument("--seeds", default="0,1,2,3,4,5,6,7,8,9")
    ap.add_argument("--fail", default="3,6,7",
                    help="comma-separated seeds known to FAIL/TIMEOUT "
                         "(excluded from the passing consensus)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    SEEDS = [int(s) for s in args.seeds.split(",")]
    FAIL = {int(s) for s in args.fail.split(",")}
    target = args.target
    PASS = [s for s in SEEDS if s not in FAIL and s != target]

    sched = {s: load(args.hqdir, s) for s in SEEDS}
    pos = {s: {name: i for i, name in enumerate(sched[s])} for s in SEEDS}

    cand = []
    starget = sched[target]
    for A in starget:
        for B in starget:
            if A == B:
                continue
            # we want the failing order to be B before A
            if pos[target][A] < pos[target][B]:
                continue
            # passing consensus must be A before B
            if all(pos[p][A] < pos[p][B] for p in PASS):
                cand.append((A, B))

    out = args.out or f"/tmp/candidates_{target}.txt"
    with open(out, "w") as f:
        for A, B in cand:
            f.write(f"{A}\t{B}\n")
    print(f"target={target} passing={PASS}")
    print(f"Candidates (seed{target} reversed vs passing consensus): {len(cand)} -> {out}")


if __name__ == "__main__":
    main()

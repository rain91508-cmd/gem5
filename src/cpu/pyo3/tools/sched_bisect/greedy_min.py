#!/usr/bin/env python3
"""Bisection: find the minimal subset of candidate U<U constraints that makes
a failing seed pass.

Phase 1 (halving reduction): repeatedly drop half the constraints; if the
remaining half still passes, keep it. Stops when neither half passes alone
(the fix requires a combination).

Phase 2 (greedy removal): from the reduced set, repeatedly drop one constraint
at a time; keep only those whose removal makes the model hang again.

IMPORTANT: run with the failing seed pinned, e.g.
  PYMTL3_SCHED_PERM_SEED=3 python3 greedy_min.py /tmp/candidates_3.txt \
      [--out /tmp/minimal_3.txt]
Without the env var each sub-run uses a random schedule and the result is
meaningless.

Writes the minimal necessary set (tab-separated "A\tB" lines) and prints it.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bisect_run import run_bisect  # noqa: E402


def load_pairs(path):
    pairs = []
    with open(path) as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            a, b = line.split("\t")
            pairs.append((a, b))
    return pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", nargs="?", default="/tmp/candidates_3.txt")
    ap.add_argument("--out", default="/tmp/minimal.txt")
    ap.add_argument("--test", default="rv64ui-p-add")
    ap.add_argument("--max-cycles", type=int, default=20000)
    args = ap.parse_args()

    if "PYMTL3_SCHED_PERM_SEED" not in os.environ:
        print("WARNING: PYMTL3_SCHED_PERM_SEED is not set — every sub-run will "
              "use a random schedule and the bisection result is INVALID.",
              file=sys.stderr)

    pairs = load_pairs(args.candidates)
    print(f"loaded {len(pairs)} candidate pairs")

    def run(ps):
        return run_bisect(ps, max_cycles=args.max_cycles, test=args.test)

    # Sanity: full set must pass
    st, cyc, _ = run(pairs)
    print(f"[full] status={st} cycles={cyc}")
    if st != "PASS":
        print("ERROR: full candidate set did not pass; aborting bisection.")
        return

    # Phase 1: halving reduction
    cur = list(pairs)
    rounds = 0
    while len(cur) > 1:
        rounds += 1
        mid = len(cur) // 2
        A = cur[:mid]
        B = cur[mid:]
        if run(A)[0] == "PASS":
            cur = A
        elif run(B)[0] == "PASS":
            cur = B
        else:
            break
    print(f"[phase1] after {rounds} halving rounds: {len(cur)} constraints remain")

    # Phase 2: greedy removal (irredundant minimal set)
    changed = True
    while changed:
        changed = False
        for i in range(len(cur) - 1, -1, -1):
            trial = cur[:i] + cur[i + 1:]
            if run(trial)[0] == "PASS":
                cur = trial
                changed = True
                break
    print(f"[phase2] minimal necessary set: {len(cur)} constraints")
    for a, b in cur:
        print(f"  {a}  <  {b}")

    with open(args.out, "w") as f:
        for a, b in cur:
            f.write(f"{a}\t{b}\n")
    print(f"[done] wrote {args.out}")


if __name__ == "__main__":
    main()

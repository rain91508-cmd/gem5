#!/usr/bin/env python3
"""Parse VAND diagnostics from /tmp/vand_*.txt and emit the analysis tables.

Deliverable mapping:
  (1) decode composition  -> vand_decode_diag.txt
  (2) Story-2 verdict      -> vand_bpred_diag.txt
  (4) cycle budget         -> vand_decode_diag.txt + vand_commit_diag.txt
"""
import collections
import sys

DEC = "/tmp/vand_decode_diag.txt"
BP = "/tmp/vand_bpred_diag.txt"
CO = "/tmp/vand_commit_diag.txt"


def load(name):
    try:
        with open(name) as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


def kv(line):
    out = {}
    for tok in line.split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def main():
    dec = load(DEC)
    bp = load(BP)
    co = load(CO)

    # ---- (1) decode composition -------------------------------------------
    # decode-origin squashes = C1 + C2
    comp = collections.Counter()
    cls_by_case = collections.Counter()
    pred_by_case = collections.Counter()
    ftq_by_case = collections.Counter()
    cond_pred0_in_c2 = 0  # Story-1 discriminator: BTB-missed cond -> Case-2
    total_decode = 0
    for line in dec:
        d = kv(line)
        if d.get("case") not in ("C1", "C2"):
            continue
        total_decode += 1
        case = d["case"]
        bc = d.get("class", "?")
        pt = d.get("pred_taken", "?")
        fb = d.get("ftq_is_branch", "?")
        comp[(case, bc, "pt=%s" % pt, "ftq=%s" % fb)] += 1
        cls_by_case[(case, bc)] += 1
        pred_by_case[(case, "pt=%s" % pt)] += 1
        ftq_by_case[(case, "ftq=%s" % fb)] += 1
        if case == "C2" and bc == "cond" and pt == "0":
            cond_pred0_in_c2 += 1

    print("=== (1) DECODE-ORIGIN SQUASH COMPOSITION ===")
    print("total decode-origin squashes (C1+C2) = %d" % total_decode)
    print("-- by (case, class, pred_taken, ftq_is_branch) --")
    for k, v in sorted(comp.items()):
        print("  %-40s %d" % (" ".join(k), v))
    print("-- by (case, class) --")
    for k, v in sorted(cls_by_case.items()):
        print("  %-20s %d" % (" ".join(k), v))
    print("-- Story-1 discriminator: Case-2 events that are cond w/ pred_taken=0 --")
    print("  count = %d  (0 => Story 1 structurally impossible)" % cond_pred0_in_c2)

    # ---- (2) Story-2 verdict ----------------------------------------------
    print("\n=== (2) STORY-2 GHR-RESTORE PROBE ===")
    bp_total = len(bp)
    diff1 = 0          # live curr_ghr != anchor chkpt_ghr AND anchor present
    diff1_condlt0 = 0  # the promoted (condBbIdx<0) path specifically
    restore_valid_cnt = 0
    for line in bp:
        d = kv(line)
        try:
            diff = int(d.get("diff", "0"))
            rvalid = int(d.get("restore_valid", "0"))
            rcond = d.get("row_condBbIdx", "?")
        except ValueError:
            continue
        if rvalid:
            restore_valid_cnt += 1
        if diff == 1:
            diff1 += 1
            if rcond == "-1":
                diff1_condlt0 += 1
    print("bpred probe events (promotions) = %d" % bp_total)
    print("restore_valid=True events       = %d" % restore_valid_cnt)
    print("diff=1 (live_ghr != anchor_chkpt_ghr, anchor present) = %d" % diff1)
    print("  of those, condBbIdx=-1 (promoted path)              = %d" % diff1_condlt0)
    verdict = "FALSIFIED" if diff1 == 0 else "SUPPORTED (mismatch present)"
    print("VERDICT: Story-2 %s" % verdict)

    # ---- (4) cycle budget -------------------------------------------------
    print("\n=== (4) CYCLE BUDGET (recovery cost per decode squash) ===")
    squash_cycles = sorted(int(kv(l).get("cyc", "0")) for l in dec
                           if kv(l).get("case") in ("C1", "C2"))
    nocommit = set(int(x.split()[1]) for x in co if x.startswith("NOCOMMIT"))
    max_cycle = max(squash_cycles + list(nocommit) + [0])
    if squash_cycles:
        # recovery window per squash = # of NOCOMMIT cycles in (c, next_commit]
        wins = []
        for c in squash_cycles:
            w = 0
            nxt = c + 1
            while nxt <= max_cycle:
                if nxt not in nocommit:
                    break
                w += 1
                nxt += 1
            wins.append(w)
        avg = sum(wins) / len(wins)
        mx = max(wins)
        # total no-commit cycles during the run
        print("run max cycle (observed)      = %d" % max_cycle)
        print("decode squashes               = %d" % len(squash_cycles))
        print("total NOCOMMIT cycles         = %d" % len(nocommit))
        print("avg no-commit window/squash   = %.2f (MEASURED)" % avg)
        print("max  no-commit window/squash  = %d (MEASURED)" % mx)
        print("round-1 assumed               = 51.9 (INFERRED)")
    else:
        print("no decode squashes recorded")


if __name__ == "__main__":
    main()

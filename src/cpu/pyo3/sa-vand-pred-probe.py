#!/usr/bin/env python3
"""Env-gated probe (default OFF): log EVERY branch-prediction attempt.

Answers, for a given PC: was it ever a BTB hit? what direction was predicted?

  PYO3_VAND_PRED=1   enable
  output             /tmp/vand_pred.txt
  line               "P pc=0x%x bh=%d bd=%d pt=%d bt=%d"
                      bh = btb_hit, bd = branch_detected,
                      pt = pred_taken, bt = BranchType

Usage:  python3 sa-vand-pred-probe.py <copy_dir> [--strip]
"""
import os
import sys

MARK = "# __VAND_PRED_BEGIN__"
ENDM = "# __VAND_PRED_END__"
ANCHOR = "        # Step 7: Speculative history update\n"

BLOCK = """\
        {mark}
        import os as _vand_op

        if _vand_op.environ.get("PYO3_VAND_PRED") == "1":
            try:
                with open("/tmp/vand_pred.txt", "a") as _vp_f:
                    _vp_f.write(
                        "P pc=0x%x bh=%d bd=%d pt=%d bt=%d\\n"
                        % (
                            int(pc),
                            1 if btb_hit else 0,
                            1 if branch_detected else 0,
                            1 if pred_taken else 0,
                            int(branch_type),
                        )
                    )
            except Exception:
                pass
        {end}
""".format(mark=MARK, end=ENDM)


def strip(path):
    src = open(path).read()
    if MARK not in src:
        return False
    lines = src.splitlines(keepends=True)
    out, skipping = [], False
    for ln in lines:
        if not skipping and MARK in ln:
            skipping = True
            continue
        if skipping:
            if ENDM in ln:
                skipping = False
            continue
        out.append(ln)
    open(path, "w").write("".join(out))
    return True


def main():
    copy = sys.argv[1]
    p = os.path.join(copy, "o3", "bpred_unit_cl.py")

    if "--strip" in sys.argv:
        print("strip:", strip(p))
        return

    src = open(p).read()
    if MARK in src:
        print("inject: already present")
        return
    if src.count(ANCHOR) != 1:
        raise SystemExit("anchor count=%d" % src.count(ANCHOR))
    open(p, "w").write(src.replace(ANCHOR, BLOCK + ANCHOR, 1))
    print("inject: done")


if __name__ == "__main__":
    main()

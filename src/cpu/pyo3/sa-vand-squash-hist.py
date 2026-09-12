#!/usr/bin/env python3
"""Env-gated probe (default OFF): squash-type histogram.

Injects two logging sites into a copy:
  1. o3/rob_cl.py          -- counts EVERY ROB squash (the `all_squashes` source)
  2. o3/bpred_unit_cl.py   -- the BPU `_do_squash` handler: squash type, actual
                              direction, and the anchor row's class

  PYO3_VAND_SQH=1   enable
  output            /tmp/vand_sqhist.txt

Usage:  python3 sa-vand-squash-hist.py <copy_dir> [--strip]
"""
import os
import sys

MARK_A = "# __VAND_SQH_ROB_BEGIN__"
MARK_B = "# __VAND_SQH_BPU_BEGIN__"

ROB_BLOCK = """\
                {mark}
                import os as _vand_osh

                if _vand_osh.environ.get("PYO3_VAND_SQH") == "1":
                    try:
                        with open("/tmp/vand_sqhist.txt", "a") as _vh_f:
                            _vh_f.write(
                                "ROB tid=%d seq=%d\\n"
                                % (squash_req.tid, squash_req.seqnum)
                            )
                    except Exception:
                        pass
                {end}
""".format(mark=MARK_A, end="# __VAND_SQH_ROB_END__")

BPU_BLOCK = """\
        {mark}
        import os as _vand_osh2

        if _vand_osh2.environ.get("PYO3_VAND_SQH") == "1":
            try:
                _vh_ent = None
                if 0 <= bb_idx < s.cfg_max_hist_depth:
                    _vh_ent = s.hist_get_by_index(bb_idx)
                with open("/tmp/vand_sqhist.txt", "a") as _vh_f2:
                    _vh_f2.write(
                        "BPU type=%d taken=%d pc=0x%x bb=%d "
                        "ev=%d eu=%d et=%d ealloc=%d bt=%d bu=%d\\n"
                        % (
                            squash_type,
                            1 if req.bpu_squash_taken else 0,
                            int(req.bpu_squash_pc),
                            bb_idx,
                            1 if (_vh_ent is not None and _vh_ent.get("valid", False)) else 0,
                            int(_vh_ent.get("uncond", 0)) if _vh_ent else -1,
                            int(_vh_ent.get("type", -1)) if _vh_ent else -1,
                            int(_vh_ent.get("condOwnAlloc", 0)) if _vh_ent else -1,
                            int(req.bpu_squash_branch_type),
                            1 if req.bpu_squash_is_uncond else 0,
                        )
                    )
            except Exception:
                pass
        {end}
""".format(mark=MARK_B, end="# __VAND_SQH_BPU_END__")

ANCHOR_ROB = "                s._state_perf_squashes += 1\n"
ANCHOR_BPU = "        squash_type = req.bpu_squash_type\n"


def strip(path, begin, end):
    """Drop every line from the one containing `begin` through the one
    containing `end`, inclusive.

    NOTE: a naive `src.split(begin)` leaves the marker line's *leading
    indentation* behind, which shifts the following line's indent (this bit
    once — it produced a whitespace-only residue that a `diff -rq` caught).
    Always verify byte-identity against canonical after stripping.
    """
    src = open(path).read()
    if begin not in src:
        return False
    lines = src.splitlines(keepends=True)
    out = []
    skipping = False
    for ln in lines:
        if not skipping and begin in ln:
            skipping = True
            continue
        if skipping:
            if end in ln:
                skipping = False
            continue
        out.append(ln)
    open(path, "w").write("".join(out))
    return True


def main():
    copy = sys.argv[1]
    rob = os.path.join(copy, "o3", "rob_cl.py")
    bpu = os.path.join(copy, "o3", "bpred_unit_cl.py")

    if "--strip" in sys.argv:
        a = strip(rob, MARK_A, "# __VAND_SQH_ROB_END__\n")
        b = strip(bpu, MARK_B, "# __VAND_SQH_BPU_END__\n")
        print("strip: rob=%s bpu=%s" % (a, b))
        return

    src = open(rob).read()
    if MARK_A in src:
        print("inject: already present")
        return
    if src.count(ANCHOR_ROB) != 1:
        raise SystemExit("rob anchor count=%d" % src.count(ANCHOR_ROB))
    open(rob, "w").write(src.replace(ANCHOR_ROB, ANCHOR_ROB + ROB_BLOCK, 1))

    src = open(bpu).read()
    if src.count(ANCHOR_BPU) != 1:
        raise SystemExit("bpu anchor count=%d" % src.count(ANCHOR_BPU))
    open(bpu, "w").write(src.replace(ANCHOR_BPU, ANCHOR_BPU + BPU_BLOCK, 1))
    print("inject: done")


if __name__ == "__main__":
    main()

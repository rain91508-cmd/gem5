#!/usr/bin/env python3
"""EXPERIMENT ONLY (ADR-0042 round-3) — NOT a shippable fix.

Diagnosis under test
--------------------
For pc 0xffffffffffe02494 the corrective squash never reaches the branch's own
hist row (127/127 anchor-row pc mismatch; 126/127 anchor invalid), so it takes
the RESOLVE-TIME PROMOTION path (condBbIdx=-1) and restores the *live* running
GHR.  That value is one advance behind the GHR the branch read with, so the
counter it trains is not the counter it read  =>  the read entry never learns.

What this patch does
--------------------
Remember, at predict time, the GHR each branch read with (module-level dict
keyed by (tid, pc)); at the promotion restore, use that remembered value
instead of the live GHR.  This VALIDATES the diagnosis: if the branch then
learns, the diagnosis is right and the proper fix is to carry the predict-time
GHR with the instruction (FTQ/ROB -> squash request) instead of this map.

  PYO3_VAND_R3=0   legacy behaviour (live GHR)
  PYO3_VAND_R3=1   use the remembered predict-time GHR

Usage:  python3 sa-vand-r3-experiment.py <copy_dir> [--strip]
"""
import os
import sys

MARK_STATE = "# __VAND_R3_STATE__\n"
MARK_PR = "# __VAND_R3_PR_BEGIN__\n"
PR_END = "# __VAND_R3_PR_END__\n"
MARK_SQ = "# __VAND_R3_SQ_BEGIN__\n"
SQ_END = "# __VAND_R3_SQ_END__\n"

STATE = MARK_STATE + "_VAND_R3_LAST = {}\n"

PR_BLOCK = MARK_PR + '''\
            if True:
                _VAND_R3_LAST[(tid, pc)] = s.cpred_curr_ghr(tid)
''' + PR_END

SQ_BLOCK = MARK_SQ + '''\
            import os as _vr3

            if _vr3.environ.get("PYO3_VAND_R3") == "1":
                _vr3_g = _VAND_R3_LAST.get(
                    (tid, req.bpu_squash_pc), s.cpred_curr_ghr(tid)
                )
            else:
                _vr3_g = s.cpred_curr_ghr(tid)
''' + SQ_END

P_ANCHOR = "            bb_idx = _cur\n"
# the line that currently restores from the live GHR on the promotion path
S_ANCHOR = (
    "            if entry[\"condBbIdx\"] < 0:\n"
    "                _restore_ghr = s.cpred_curr_ghr(tid)\n"
    "                _restore_valid = True\n"
)
S_NEW = (
    MARK_SQ
    + "            import os as _vr3\n"
    + "\n"
    + "            if entry[\"condBbIdx\"] < 0:\n"
    + "                if _vr3.environ.get(\"PYO3_VAND_R3\") == \"1\":\n"
    + "                    _restore_ghr = _VAND_R3_LAST.get(\n"
    + "                        (tid, req.bpu_squash_pc), s.cpred_curr_ghr(tid)\n"
    + "                    )\n"
    + "                else:\n"
    + "                    _restore_ghr = s.cpred_curr_ghr(tid)\n"
    + "                _restore_valid = True\n"
)


def strip(path):
    src = open(path).read()
    changed = False
    if MARK_PR in src:
        lines = src.splitlines(keepends=True)
        out, skip = [], False
        for ln in lines:
            if not skip and MARK_PR in ln:
                skip = True
                continue
            if skip:
                if PR_END in ln:
                    skip = False
                continue
            out.append(ln)
        src = "".join(out)
        changed = True
    if S_NEW in src:
        src = src.replace(S_NEW, S_ANCHOR)
        changed = True
    if MARK_STATE in src:
        src = src.replace(STATE, "")
        changed = True
    if changed:
        open(path, "w").write(src)
    return changed


def main():
    copy = sys.argv[1]
    p = os.path.join(copy, "o3", "bpred_unit_cl.py")

    if "--strip" in sys.argv:
        print("strip:", strip(p))
        return

    src = open(p).read()
    if MARK_PR in src:
        print("inject: already present")
        return
    if src.count(P_ANCHOR) != 1:
        raise SystemExit("PR anchor count=%d" % src.count(P_ANCHOR))
    if src.count(S_ANCHOR) != 1:
        raise SystemExit("SQ anchor count=%d" % src.count(S_ANCHOR))

    src = src.replace(P_ANCHOR, P_ANCHOR + PR_BLOCK, 1)
    src = src.replace(S_ANCHOR, S_NEW, 1)
    # module-level state, right after the imports
    marker = "import os\n"
    if marker in src:
        src = src.replace(marker, marker + "\n" + STATE, 1)
    else:
        src = STATE + src
    open(p, "w").write(src)
    print("inject: done")


if __name__ == "__main__":
    main()

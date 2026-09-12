#!/usr/bin/env python3
"""Candidate fix (ADR-0042 round-3d) — the architect's proposal.

The resolve-time promotion creates the promoted branch's row with
`condBbIdx = -1` and allocates NO checkpoint at all.  But a promoted COND
branch is still a cond branch: it must create R_{n+1}, exactly like the
predict path does.  ADR-0023 section 4 says so, and the API for it already
exists and is wired -- `chkpt_alloc_ghr` -- and is never called from anywhere.

Fix: on the promotion path, allocate R_{n+1} with an explicit GHR
    (BB-start GHR << 1) | own_resolved
and store that slot in the promoted row's condBbIdx (instead of -1), so the
refetched target's row carries a real checkpoint and the train index is taken
from it rather than from the live register.

  PYO3_VAND_R3D=1   allocate R_{n+1} on promotion (candidate fix)
  PYO3_VAND_R3D=0   legacy (condBbIdx = -1)

Usage:  python3 sa-vand-r3d-fix.py <copy_dir> [--strip]
"""
import os
import sys

MARK = "# __VAND_R3D_BEGIN__\n"
END = "# __VAND_R3D_END__\n"

ANCHOR = "                bb_idx = s.hist_insert_after(tid, s._cfg_INVALID, _promo_data)\n"

BLOCK = MARK + '''\
                # ADR-0023 point 4: a promoted COND branch is still a cond
                # branch — create R_{n+1} = (BB-start GHR << 1) | own_resolved
                # so the refetched target's row carries a real checkpoint.
                import os as _vr3d

                if _vr3d.environ.get("PYO3_VAND_R3D") == "1":
                    try:
                        _vr3d_ghr = (
                            (s.cpred_curr_ghr(tid) << 1)
                            | (1 if req.bpu_squash_taken else 0)
                        )
                        _vr3d_slot = s.cpred_chkpt_alloc_ghr(tid, _vr3d_ghr)
                        if _vr3d_slot is not None and _vr3d_slot >= 0:
                            _promo_data["condBbIdx"] = _vr3d_slot
                            _promo_data["condOwnAlloc"] = True
                    except (RuntimeError, AssertionError):
                        pass
''' + END


def strip(path):
    src = open(path).read()
    if MARK not in src:
        return False
    open(path, "w").write(src.replace(BLOCK, ""))
    return True


def main():
    copy = sys.argv[1]
    p = os.path.join(copy, "o3", "bpred_unit_cl.py")
    src = open(p).read()

    if "--strip" in sys.argv:
        print("strip:", strip(p))
        return

    if MARK in src:
        print("inject: already present")
        return
    if src.count(ANCHOR) != 1:
        raise SystemExit("anchor count=%d" % src.count(ANCHOR))
    open(p, "w").write(src.replace(ANCHOR, BLOCK + ANCHOR, 1))
    print("inject: done")


if __name__ == "__main__":
    main()

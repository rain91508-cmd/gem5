#!/usr/bin/env python3
"""Candidate fix (ADR-0042 round-3, option 3): on the promotion path, restore
the GHR from the CURRENT BB ROW's checkpoint instead of the live register.

Rationale
---------
The checkpoint of the current BB row holds that BB's start GHR — which is
precisely the GHR any branch in this BB reads with.  ADR-0023's own
"Consumer audit" says the promotion restore must read the row's stored
checkpoint; the landed code instead reads `s.cpred_curr_ghr(tid)`, the live
running GHR, which on this path is one advance behind the value the branch was
read with.  No new state, no interface change, nothing carried across cycles.

  PYO3_VAND_R3B=1   restore from the current BB row's checkpoint
  PYO3_VAND_R3B=0   legacy (live GHR)

Usage:  python3 sa-vand-r3b-fix.py <copy_dir> [--strip]
"""
import os
import sys

MARK = "# __VAND_R3B_BEGIN__\n"
END = "# __VAND_R3B_END__\n"

OLD = (
    "            if entry[\"condBbIdx\"] < 0:\n"
    "                _restore_ghr = s.cpred_curr_ghr(tid)\n"
    "                _restore_valid = True\n"
)

NEW = MARK + '''\
            if entry["condBbIdx"] < 0:
                # ADR-0023 Consumer audit: a promoted row has no checkpoint of
                # its own, so the restore must come from the CURRENT BB row's
                # stored checkpoint — that row's GHR is this BB's start GHR,
                # i.e. the value every branch in this BB reads with.  The live
                # running GHR is NOT that value: on a corrective squash it has
                # already been truncated/advanced away, which trains a counter
                # one history context off the one that was read.
                import os as _vr3b

                _vr3b_g = None
                if _vr3b.environ.get("PYO3_VAND_R3B") == "1":
                    try:
                        _vr3b_bb = s.hist_tail(tid)
                        if 0 <= _vr3b_bb < s.cfg_max_hist_depth:
                            _vr3b_e = s.hist_get_by_index(_vr3b_bb)
                            if (
                                _vr3b_e is not None
                                and _vr3b_e["valid"]
                                and _vr3b_e["condBbIdx"] >= 0
                            ):
                                _vr3b_g = s.cpred_chkpt_ghr(
                                    tid, _vr3b_e["condBbIdx"]
                                )
                    except Exception:
                        _vr3b_g = None
                _restore_ghr = (
                    s.cpred_curr_ghr(tid) if _vr3b_g is None else _vr3b_g
                )
                _restore_valid = True
''' + END


def strip(path):
    src = open(path).read()
    if NEW not in src:
        return False
    open(path, "w").write(src.replace(NEW, OLD))
    return True


def main():
    copy = sys.argv[1]
    p = os.path.join(copy, "o3", "bpred_unit_cl.py")
    src = open(p).read()

    if "--strip" in sys.argv:
        print("strip:", strip(p))
        return

    if NEW in src:
        print("inject: already present")
        return
    if src.count(OLD) != 1:
        raise SystemExit("anchor count=%d" % src.count(OLD))
    open(p, "w").write(src.replace(OLD, NEW, 1))
    print("inject: done")


if __name__ == "__main__":
    main()

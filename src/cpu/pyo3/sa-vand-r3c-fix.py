#!/usr/bin/env python3
"""EXPERIMENT (ADR-0042 round-3c): at the promotion restore, if the branch's OWN
row is still alive in the hist buffer, take the GHR from ITS checkpoint instead
of the live register.

Measured motivation: at the corrective squash the row the squash ASKS for is
invalid in 126/127 cases — but the branch's own row is still valid, with a
usable condBbIdx (>=0), in 84/127 of them.  So the value is not lost; it is
simply not being read.

The scan is O(depth) and therefore NOT hardware-plausible either; it exists to
decide whether the carried-index fix is worth building.

  PYO3_VAND_R3C=1   use the own row's checkpoint when findable
  PYO3_VAND_R3C=0   legacy (live GHR)

Usage:  python3 sa-vand-r3c-fix.py <copy_dir> [--strip]
"""
import os
import sys

MARK = "# __VAND_R3C_BEGIN__\n"
END = "# __VAND_R3C_END__\n"

OLD = (
    "            if entry[\"condBbIdx\"] < 0:\n"
    "                _restore_ghr = s.cpred_curr_ghr(tid)\n"
    "                _restore_valid = True\n"
)

NEW = MARK + '''\
            if entry["condBbIdx"] < 0:
                import os as _vr3c

                _vr3c_g = None
                if _vr3c.environ.get("PYO3_VAND_R3C") == "1":
                    try:
                        for _vr3c_i in range(s.cfg_max_hist_depth):
                            _vr3c_e = s.hist_get_by_index(_vr3c_i)
                            if (
                                _vr3c_e is not None
                                and _vr3c_e["valid"]
                                and _vr3c_e["pc"] == req.bpu_squash_pc
                                and _vr3c_e["condBbIdx"] >= 0
                            ):
                                _vr3c_g = s.cpred_chkpt_ghr(
                                    tid, _vr3c_e["condBbIdx"]
                                )
                                break
                    except Exception:
                        _vr3c_g = None
                _restore_ghr = (
                    s.cpred_curr_ghr(tid) if _vr3c_g is None else _vr3c_g
                )
                _restore_valid = True
''' + END


def strip(path):
    src = open(path).read()
    if MARK not in src:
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

    if MARK in src:
        print("inject: already present")
        return
    if src.count(OLD) != 1:
        raise SystemExit("anchor count=%d" % src.count(OLD))
    open(p, "w").write(src.replace(OLD, NEW, 1))
    print("inject: done")


if __name__ == "__main__":
    main()

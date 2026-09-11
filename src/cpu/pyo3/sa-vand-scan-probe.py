#!/usr/bin/env python3
"""Env-gated probe (default OFF): at each corrective squash, is the branch's OWN
row still alive in the hist buffer (just not being looked up), or is it gone?

  SC pc=0x%x ask=%d askval=%d | own=<idx>:<ck>,<idx>:<ck>...

  PYO3_VAND_SCAN=1   enable
  output            /tmp/vand_scan.txt

Usage:  python3 sa-vand-scan-probe.py <copy_dir> [--strip]
"""
import os
import sys

MARK = "# __VAND_SCAN_BEGIN__\n"
END = "# __VAND_SCAN_END__\n"

BLOCK = MARK + '''\
        import os as _vsc

        if _vsc.environ.get("PYO3_VAND_SCAN") == "1":
            try:
                _vsc_ask = (
                    s.hist_get_by_index(bb_idx)
                    if 0 <= bb_idx < s.cfg_max_hist_depth
                    else None
                )
                _vsc_own = []
                for _i in range(s.cfg_max_hist_depth):
                    _e = s.hist_get_by_index(_i)
                    if (
                        _e is not None
                        and _e["valid"]
                        and _e["pc"] == req.bpu_squash_pc
                    ):
                        _vsc_own.append("%d:%d" % (_i, _e["condBbIdx"]))
                with open("/tmp/vand_scan.txt", "a") as _vsc_f:
                    _vsc_f.write(
                        "SC pc=0x%x ask=%d askval=%d own=%s\\n"
                        % (
                            int(req.bpu_squash_pc),
                            bb_idx,
                            1 if (_vsc_ask is not None and _vsc_ask["valid"]) else 0,
                            ",".join(_vsc_own) if _vsc_own else "-",
                        )
                    )
            except Exception:
                pass
''' + END

ANCHOR = "        entry = s.hist_get_by_index(bb_idx)\n        _promoted = False\n"


def strip(path):
    src = open(path).read()
    if MARK not in src:
        return False
    lines = src.splitlines(keepends=True)
    out, skip = [], False
    for ln in lines:
        if not skip and MARK in ln:
            skip = True
            continue
        if skip:
            if END in ln:
                skip = False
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

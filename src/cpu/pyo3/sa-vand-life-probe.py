#!/usr/bin/env python3
"""Env-gated probe (default OFF): build the row lifecycle timeline.

  PR  pc=0x%x bb=%d ck=%d          -- row given at predict
  BS  anchor=%d                    -- _bulk_squash_to (keeps anchor, frees younger)
  SQ  pc=0x%x bb=%d val=%d ck=%d   -- row the corrective squash looks up

  PYO3_VAND_LIFE=1   enable
  output            /tmp/vand_life.txt

Usage:  python3 sa-vand-life-probe.py <copy_dir> [--strip]
"""
import os
import sys

P_MARK = "# __VAND_LIFE_PR_BEGIN__\n"
P_END = "# __VAND_LIFE_PR_END__\n"
B_MARK = "# __VAND_LIFE_BS_BEGIN__\n"
B_END = "# __VAND_LIFE_BS_END__\n"
S_MARK = "# __VAND_LIFE_SQ_BEGIN__\n"
S_END = "# __VAND_LIFE_SQ_END__\n"

PR = P_MARK + '''\
            import os as _vlp

            if _vlp.environ.get("PYO3_VAND_LIFE") == "1":
                try:
                    with open("/tmp/vand_life.txt", "a") as _vlp_f:
                        _vlp_f.write(
                            "PR pc=0x%x bb=%d ck=%d\\n"
                            % (pc, bb_idx, _cur_entry.get("condBbIdx", -1))
                        )
                except Exception:
                    pass
''' + P_END

BS = B_MARK + '''\
        import os as _vlb

        if _vlb.environ.get("PYO3_VAND_LIFE") == "1":
            try:
                with open("/tmp/vand_life.txt", "a") as _vlb_f:
                    _vlb_f.write("BS anchor=%d\\n" % bb_idx)
            except Exception:
                pass
''' + B_END

SQ = S_MARK + '''\
        import os as _vls

        if _vls.environ.get("PYO3_VAND_LIFE") == "1":
            try:
                _vls_e = (
                    s.hist_get_by_index(bb_idx)
                    if 0 <= bb_idx < s.cfg_max_hist_depth
                    else None
                )
                with open("/tmp/vand_life.txt", "a") as _vls_f:
                    _vls_f.write(
                        "SQ pc=0x%x bb=%d val=%d ck=%d\\n"
                        % (
                            int(req.bpu_squash_pc),
                            bb_idx,
                            1 if (_vls_e is not None and _vls_e["valid"]) else 0,
                            int(_vls_e["condBbIdx"]) if _vls_e is not None else -99,
                        )
                    )
            except Exception:
                pass
''' + S_END

P_ANCHOR = "            bb_idx = _cur\n"
B_ANCHOR = (
    "        if bb_idx < 0 or bb_idx >= s.cfg_max_hist_depth:\n"
    "            return\n"
    "\n"
    "        entry = s.hist_get_by_index(bb_idx)\n"
    "        if entry is None or not entry[\"valid\"]:\n"
    "            return\n"
    "\n"
    "        # cPred squash_to (INVALID idx -> truncate whole checkpoint SM)\n"
)
S_ANCHOR = "        entry = s.hist_get_by_index(bb_idx)\n        _promoted = False\n"


def strip(path, begin, end):
    src = open(path).read()
    if begin not in src:
        return False
    lines = src.splitlines(keepends=True)
    out, skip = [], False
    for ln in lines:
        if not skip and begin in ln:
            skip = True
            continue
        if skip:
            if end in ln:
                skip = False
            continue
        out.append(ln)
    open(path, "w").write("".join(out))
    return True


def main():
    copy = sys.argv[1]
    p = os.path.join(copy, "o3", "bpred_unit_cl.py")

    if "--strip" in sys.argv:
        print("strip: pr=%s bs=%s sq=%s"
              % (strip(p, P_MARK, P_END), strip(p, B_MARK, B_END),
                 strip(p, S_MARK, S_END)))
        return

    src = open(p).read()
    if P_MARK in src:
        print("inject: already present")
        return
    for name, a in (("PR", P_ANCHOR), ("BS", B_ANCHOR), ("SQ", S_ANCHOR)):
        if src.count(a) != 1:
            raise SystemExit("%s anchor count=%d" % (name, src.count(a)))
    src = src.replace(P_ANCHOR, P_ANCHOR + PR, 1)
    src = src.replace(B_ANCHOR, BS + B_ANCHOR, 1)
    src = src.replace(S_ANCHOR, SQ + S_ANCHOR, 1)
    open(p, "w").write(src)
    print("inject: done")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Env-gated probe (default OFF): what does the corrective squash actually find?

Logs, for every branch prediction, the row it was given; and for every squash,
the row the squash looks up — so we can see whether the squash reaches the
branch's OWN predict-time row or is forced down the promotion path.

  PYO3_VAND_SQR=1   enable
  output            /tmp/vand_sqrow.txt

Usage:  python3 sa-vand-sqrow-probe.py <copy_dir> [--strip]
"""
import os
import sys

P_MARK = "# __VAND_SQR_PR_BEGIN__\n"
P_END = "# __VAND_SQR_PR_END__\n"
S_MARK = "# __VAND_SQR_SQ_BEGIN__\n"
S_END = "# __VAND_SQR_SQ_END__\n"

# --- predict side: inside _complete_prediction, right after bb_idx is settled
PR_BLOCK = P_MARK + '''\
            import os as _vsp_o

            if _vsp_o.environ.get("PYO3_VAND_SQR") == "1":
                try:
                    with open("/tmp/vand_sqrow.txt", "a") as _vsp_f:
                        _vsp_f.write(
                            "PR pc=0x%x bb=%d ck=%d ghr=0x%x\\n"
                            % (
                                pc,
                                bb_idx,
                                _cur_entry.get("condBbIdx", -1),
                                s.cpred_curr_ghr(tid),
                            )
                        )
                except Exception:
                    pass
''' + P_END

# --- squash side: right where the anchor row is first fetched
SQ_BLOCK = S_MARK + '''\
        import os as _vss_o

        if _vss_o.environ.get("PYO3_VAND_SQR") == "1":
            try:
                _vss_e = s.hist_get_by_index(bb_idx) if 0 <= bb_idx < s.cfg_max_hist_depth else None
                with open("/tmp/vand_sqrow.txt", "a") as _vss_f:
                    _vss_f.write(
                        "SQ pc=0x%x bb=%d val=%d ck=%d epc=0x%x ghr=0x%x ty=%d\\n"
                        % (
                            int(req.bpu_squash_pc),
                            bb_idx,
                            1 if (_vss_e is not None and _vss_e["valid"]) else 0,
                            int(_vss_e["condBbIdx"]) if _vss_e is not None else -99,
                            int(_vss_e["pc"]) if _vss_e is not None else 0,
                            s.cpred_curr_ghr(tid),
                            squash_type,
                        )
                    )
            except Exception:
                pass
''' + S_END

P_ANCHOR = "            bb_idx = _cur\n"
S_ANCHOR = "        entry = s.hist_get_by_index(bb_idx)\n        _promoted = False\n"


def strip(path, begin, end):
    src = open(path).read()
    if begin not in src:
        return False
    lines = src.splitlines(keepends=True)
    out, skipping = [], False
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
    p = os.path.join(copy, "o3", "bpred_unit_cl.py")

    if "--strip" in sys.argv:
        print("strip: pr=%s sq=%s" % (strip(p, P_MARK, P_END),
                                      strip(p, S_MARK, S_END)))
        return

    src = open(p).read()
    if P_MARK in src:
        print("inject: already present")
        return
    if src.count(P_ANCHOR) != 1:
        raise SystemExit("PR anchor count=%d" % src.count(P_ANCHOR))
    if src.count(S_ANCHOR) != 1:
        raise SystemExit("SQ anchor count=%d" % src.count(S_ANCHOR))
    src = src.replace(P_ANCHOR, P_ANCHOR + PR_BLOCK, 1)
    src = src.replace(S_ANCHOR, SQ_BLOCK + S_ANCHOR, 1)
    open(p, "w").write(src)
    print("inject: done")


if __name__ == "__main__":
    main()

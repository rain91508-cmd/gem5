#!/usr/bin/env python3
"""Round-2 OBSERVATION probe (env-gated, default OFF).

At each conditional prediction in bpred_unit_cl.py::_complete_prediction, log
whether the inherited hist row is a fresh prealloc_target or a reused/owned row,
and whether the inherited gshare checkpoint slot is the one the immediately
preceding conditional allocated for its successor (chain link).  This answers
plan-set S8.2 Step 1: route 1 (stale/broken row chain) vs route 2 (fresh row
but predicted-bit payload).

  PYO3_VAND_OBS=1   enable
  output            /tmp/vand_obs.txt

Usage:  python3 sa-vand-obs.py <copy_dir> [--strip]
"""
import os
import sys

PROLOGUE = (
    "# __VAND_OBS_PROLOG__\n_VAND_OBS_STATE = {}\n# __VAND_OBS_PROLOG_END__\n"
)
PROLOGUE_ANCHOR = "class BPredUnitCL(Component):"

BEGIN = "            # __VAND_OBS_BEGIN__\n"
END = "            # __VAND_OBS_END__\n"

BLOCK = (
    BEGIN
    + '''\
            import os as _vobs_os
            if _vobs_os.environ.get("PYO3_VAND_OBS") == "1":
                try:
                    _vo_ck = (
                        _cur_entry.get("condBbIdx", -1)
                        if _cur_entry is not None
                        else -1
                    )
                    _vo_ckghr = (
                        s.cpred_chkpt_ghr(tid, _vo_ck) if _vo_ck >= 0 else -1
                    )
                    if _vo_ckghr is None:
                        _vo_ckghr = -1
                    _vo_ghr = s.cpred_curr_ghr(tid)
                    _vo_eq = 1 if _vo_ckghr == _vo_ghr else 0
                    _vo_pre = (
                        _cur_entry.get("prealloc_target", None)
                        if _cur_entry is not None
                        else None
                    )
                    _vo_succ = (
                        _cur_entry.get("condSuccBbIdx", -1)
                        if _cur_entry is not None
                        else -1
                    )
                    _vo_last = _VAND_OBS_STATE.get(tid, -2)
                    _vo_chainok = 1 if _vo_ck == _vo_last else 0
                    _VAND_OBS_STATE[tid] = cond_bb_idx
                    with open("/tmp/vand_obs.txt", "a") as _vo_f:
                        _vo_f.write(
                            "OBS pc=0x%x u=%d bd=%d cur=%d ck=%d pre=%s "
                            "ckghr=0x%x ghr=0x%x eq=%d succ=%d last=%d "
                            "chainok=%d\\n"
                            % (
                                pc,
                                1 if is_uncond else 0,
                                1 if branch_detected else 0,
                                _cur,
                                _vo_ck,
                                str(_vo_pre),
                                _vo_ckghr,
                                _vo_ghr,
                                _vo_eq,
                                _vo_succ,
                                _vo_last,
                                _vo_chainok,
                            )
                        )
                except Exception:
                    pass
'''
    + END
)


def strip_section(text, begin, end):
    b = begin.rstrip("\n")
    e = end.rstrip("\n")
    out = []
    drop = False
    for ln in text.split("\n"):
        if not drop and b in ln:
            drop = True
            continue
        if drop:
            if e in ln:
                drop = False
            continue
        out.append(ln)
    return "\n".join(out)


def main():
    copy = sys.argv[1]
    path = os.path.join(copy, "o3", "bpred_unit_cl.py")
    if "--strip" in sys.argv:
        src = open(path).read()
        if "__VAND_OBS_PROLOG__" in src:
            head, rest = src.split("# __VAND_OBS_PROLOG__\n", 1)
            _, tail = rest.split("# __VAND_OBS_PROLOG_END__\n", 1)
            src = head + tail
        src = strip_section(src, BEGIN, END)
        open(path, "w").write(src)
        print("strip: done")
        return
    src = open(path).read()
    if "__VAND_OBS_BEGIN__" in src:
        print("inject: already present")
        return
    assert PROLOGUE_ANCHOR in src, "prologue anchor not found"
    src = src.replace(PROLOGUE_ANCHOR, PROLOGUE + PROLOGUE_ANCHOR, 1)
    anchor = "            bb_idx = _cur\n"
    assert src.count(anchor) == 1, (
        "per-predict anchor count=%d" % src.count(anchor)
    )
    src = src.replace(anchor, anchor + BLOCK, 1)
    open(path, "w").write(src)
    print("inject: done")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Phase-1 probe: is a no-lookup / mispredicting branch ever LOOKED UP (i.e. in
the BTB and predicted), and does the direction counter ever saturate?

Injects env-gated instrumentation (PYO3_VAND_LOOKUP=1) into

    <copy>/o3/gshare_cl.py

logging one line per cpred action:

    LK pc=<pc> ghr=<ghr> idx=<idx> cnt=<counter> taken=<0|1>
    TR pc=<pc> bb=<bb_idx> ghr=<ghr> idx=<idx> cnt=<counter> taken=<0|1> sq=<0|1>

LK = predict-time lookup (proves the BAC found the branch in the BTB and the
BPU predicted it -> the BTB install DID land).
TR = counter-train at squash (sq=1) or at commit (sq=0).

Usage:
    python3 sa-vand-lookup-probe.py <copy-abs-path> [--strip] [--restore]

    --strip    remove the probe from the copy (restore gshare_cl.py from
               canonical = HEAD content) and strip the commit_cl.py diagnostic
    --restore  copy canonical gshare_cl.py into the copy only
"""
import os
import re
import shutil
import sys

CANON = "/home/cp/gem5/src/cpu/pyo3/pymtl3"
REL = "o3/gshare_cl.py"
REL_COMMIT = "o3/commit_cl.py"

BEGIN = "# __VAND_LK_BEGIN__"
END = "# __VAND_LK_END__"

PROLOGUE = '''
# __VAND_LK_BEGIN__ (Phase-1 probe; env-gated, default OFF -- strip at merge)
import os as _vand_os
import atexit as _vand_atexit

_VAND_LK_ON = _vand_os.environ.get("PYO3_VAND_LOOKUP") == "1"
_VAND_LK_FILE = _vand_os.environ.get(
    "PYO3_VAND_LOOKUP_FILE", "/tmp/vand_lookup.txt"
)
_VAND_LK_BUF = []


def _vand_lk_flush():
    if _VAND_LK_BUF:
        with open(_VAND_LK_FILE, "a") as _f:
            _f.write("\\n".join(_VAND_LK_BUF) + "\\n")
        del _VAND_LK_BUF[:]


_vand_atexit.register(_vand_lk_flush)


def _vand_lk(line):
    if not _VAND_LK_ON:
        return
    _VAND_LK_BUF.append(line)
    if len(_VAND_LK_BUF) >= 5000:
        _vand_lk_flush()


# __VAND_LK_END__
'''


def strip_section(text, begin, end):
    out = []
    drop = False
    for ln in text.split("\n"):
        if begin in ln:
            drop = True
            continue
        if end in ln:
            drop = False
            continue
        if not drop:
            out.append(ln)
    return "\n".join(out)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    copy = sys.argv[1].rstrip("/")
    mode = sys.argv[2] if len(sys.argv) > 2 else "patch"

    dst = os.path.join(copy, REL)

    # Always start from clean canonical content.
    shutil.copy(os.path.join(CANON, REL), dst)

    # Strip the commit_cl.py diagnostic (so the run is a PURE HEAD baseline).
    cpath = os.path.join(copy, REL_COMMIT)
    if os.path.exists(cpath):
        src = open(cpath).read()
        stripped = strip_section(strip_section(src, "# __VAND_BEGIN__", "# __VAND_END__"), BEGIN, END)
        if stripped != src:
            open(cpath, "w").write(stripped)
            print("stripped commit_cl.py diagnostic")

    if mode in ("--strip", "--restore"):
        print("restored", REL, "| mode", mode)
        return 0

    src = open(dst).read()
    if BEGIN in src:
        print("already patched")
        return 0

    anchor = 'class GshareCL'
    idx = src.index(anchor)
    src = src[:idx] + PROLOGUE + "\n" + src[idx:]

    # ---- lookup logging -------------------------------------------------
    old_lk = """            tid = req.cPred_lookup_tid
            idx = s._compute_index(req.cPred_lookup_pc, s._state_ghr[tid])
            taken = s._state_counters[idx] >= 2
"""
    new_lk = """            tid = req.cPred_lookup_tid
            idx = s._compute_index(req.cPred_lookup_pc, s._state_ghr[tid])
            taken = s._state_counters[idx] >= 2
            _vand_lk(
                "LK pc=0x%x ghr=0x%x idx=%d cnt=%d taken=%d"
                % (
                    req.cPred_lookup_pc,
                    s._state_ghr[tid],
                    idx,
                    s._state_counters[idx],
                    1 if taken else 0,
                )
            )
"""
    assert old_lk in src, "lookup anchor not found"
    src = src.replace(old_lk, new_lk, 1)

    # ---- squashed train logging ----------------------------------------
    old_tr = """            if s._cfg_train_mode == "squash":
                idx = s._compute_index(req.cPred_train_pc, s._next_ghr[tid])
                counter = s._next_counters[idx]
                if req.cPred_train_taken:
                    s._next_counters[idx] = min(counter + 1, 3)
                else:
                    s._next_counters[idx] = max(counter - 1, 0)
"""
    new_tr = """            if s._cfg_train_mode == "squash":
                idx = s._compute_index(req.cPred_train_pc, s._next_ghr[tid])
                counter = s._next_counters[idx]
                if req.cPred_train_taken:
                    s._next_counters[idx] = min(counter + 1, 3)
                else:
                    s._next_counters[idx] = max(counter - 1, 0)
                _vand_lk(
                    "TR pc=0x%x bb=%d ghr=0x%x idx=%d cnt=%d taken=%d "
                    "sq=1 node_after=%d"
                    % (
                        req.cPred_train_pc,
                        bb_idx,
                        s._next_ghr[tid],
                        idx,
                        counter,
                        1 if req.cPred_train_taken else 0,
                        s._next_counters[idx],
                    )
                )
"""
    assert old_tr in src, "squashed-train anchor not found"
    src = src.replace(old_tr, new_tr, 1)

    # ---- commit-time train logging (only in commit mode) ----------------
    old_ct = """            if s._cfg_train_mode == "commit":
                idx = s._compute_index(req.cPred_train_pc, chkpt_ghr)
                counter = s._next_counters[idx]
                if req.cPred_train_taken:
                    s._next_counters[idx] = min(counter + 1, 3)
                else:
                    s._next_counters[idx] = max(counter - 1, 0)
"""
    new_ct = """            if s._cfg_train_mode == "commit":
                idx = s._compute_index(req.cPred_train_pc, chkpt_ghr)
                counter = s._next_counters[idx]
                if req.cPred_train_taken:
                    s._next_counters[idx] = min(counter + 1, 3)
                else:
                    s._next_counters[idx] = max(counter - 1, 0)
                _vand_lk(
                    "TR pc=0x%x bb=%d ghr=0x%x idx=%d cnt=%d taken=%d "
                    "sq=0 node_after=%d"
                    % (
                        req.cPred_train_pc,
                        bb_idx,
                        chkpt_ghr,
                        idx,
                        counter,
                        1 if req.cPred_train_taken else 0,
                        s._next_counters[idx],
                    )
                )
"""
    assert old_ct in src, "commit-train anchor not found"
    src = src.replace(old_ct, new_ct, 1)

    open(dst, "w").write(src)
    print("patched", dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())

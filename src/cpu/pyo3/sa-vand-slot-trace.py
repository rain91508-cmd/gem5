#!/usr/bin/env python3
"""Phase-1 probe #2: WHY does the train read a GHR one branch older than the
register the lookup indexed with?

Records, at checkpoint ALLOC time (inside `_lookup_req_method`), what value was
stored into each checkpoint slot.  Then, at squashed-TRAIN time (inside
`_do_train`), compares the value actually read out of the slot against the value
recorded at alloc.

    AL slot=<idx> seq=<n> ghr_used=<register GHR at lookup> adv=<value written>
    TR pc=<pc> bb=<idx> rv=<0|1> ghr=<value used for index> alloc_val=<recorded>
       nalloc=<allocations to this slot so far> live=<committed register>

Discrimination:
  * read == alloc_val and nalloc == 1  -> the writer stored the WRONG value
    (the value written at lookup was already one-branch-stale).
  * read != alloc_val or nalloc > 1    -> the slot was RECYCLED between the
    branch's lookup and its squash; the index is a dangling reference.

Usage:
    python3 sa-vand-slot-trace.py <copy-abs-path> [--strip]

    --strip  restore gshare_cl.py from canonical (HEAD) content.
"""
import os
import shutil
import sys

CANON = "/home/cp/gem5/src/cpu/pyo3/pymtl3"
REL = "o3/gshare_cl.py"

BEGIN = "# __VAND_SLOT_BEGIN__"
END = "# __VAND_SLOT_END__"

PROLOGUE = '''
# __VAND_SLOT_BEGIN__ (Phase-1 probe #2; env-gated, default OFF -- strip at merge)
import os as _vand2_os
import atexit as _vand2_atexit

_VAND2_ON = _vand2_os.environ.get("PYO3_VAND_SLOT") == "1"
_VAND2_FILE = _vand2_os.environ.get(
    "PYO3_VAND_SLOT_FILE", "/tmp/vand_slot.txt"
)
_VAND2_BUF = []
_VAND2_ALLOC_VAL = {}
_VAND2_ALLOC_GH = {}
_VAND2_ALLOC_PC = {}
_VAND2_ALLOC_N = {}
_VAND2_SEQ = [0]


def _vand2_flush():
    if _VAND2_BUF:
        with open(_VAND2_FILE, "a") as _f:
            _f.write("\\n".join(_VAND2_BUF) + "\\n")
        del _VAND2_BUF[:]


_vand2_atexit.register(_vand2_flush)


def _vand2_log(line):
    if not _VAND2_ON:
        return
    _VAND2_BUF.append(line)
    if len(_VAND2_BUF) >= 5000:
        _vand2_flush()


def _vand2_rec(slot, ghr_used, adv, pc):
    if not _VAND2_ON:
        return
    _VAND2_SEQ[0] += 1
    _VAND2_ALLOC_VAL[slot] = adv
    _VAND2_ALLOC_GH[slot] = ghr_used
    _VAND2_ALLOC_PC[slot] = pc
    _VAND2_ALLOC_N[slot] = _VAND2_ALLOC_N.get(slot, 0) + 1
    _vand2_log(
        "AL slot=%d seq=%d pc=0x%x ghr_used=0x%x adv=0x%x n=%d"
        % (slot, _VAND2_SEQ[0], pc, ghr_used, adv, _VAND2_ALLOC_N[slot])
    )


# __VAND_SLOT_END__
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

    shutil.copy(os.path.join(CANON, REL), dst)
    if mode == "--strip":
        print("restored", REL)
        return 0

    src = open(dst).read()
    if BEGIN in src:
        print("already patched")
        return 0

    anchor = "class GshareCL"
    src = src[: src.index(anchor)] + PROLOGUE + "\n" + src[src.index(anchor):]

    # ---- record the value written at alloc ------------------------------
    old_al = """            chkpt_idx = s.chkpt_alloc(
                tid,
                _local_chkpt_entry(valid=True, tid=tid, ghr=adv_ghr),
            )
"""
    new_al = """            chkpt_idx = s.chkpt_alloc(
                tid,
                _local_chkpt_entry(valid=True, tid=tid, ghr=adv_ghr),
            )
            _vand2_rec(chkpt_idx, s._state_ghr[tid], adv_ghr, req.cPred_lookup_pc)
"""
    assert old_al in src, "alloc anchor not found"
    src = src.replace(old_al, new_al, 1)

    # ---- compare the value read at train --------------------------------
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
                if _VAND2_ON:
                    _av = _VAND2_ALLOC_VAL.get(bb_idx, -1)
                    _ag = _VAND2_ALLOC_GH.get(bb_idx, -1)
                    _an = _VAND2_ALLOC_N.get(bb_idx, 0)
                    _apc = _VAND2_ALLOC_PC.get(bb_idx, 0)
                    _vand2_log(
                        "TR pc=0x%x bb=%d rv=%d ghr=0x%x idx=%d cnt=%d "
                        "alloc_val=0x%x alloc_ghr_used=0x%x alloc_pc=0x%x "
                        "nalloc=%d live=0x%x saved_eq_alloc=%d"
                        % (
                            req.cPred_train_pc,
                            bb_idx,
                            1 if req.cPred_train_restore_valid else 0,
                            s._next_ghr[tid],
                            idx,
                            counter,
                            _av,
                            _ag,
                            _apc,
                            _an,
                            s._state_ghr[tid],
                            1 if _av == s._next_ghr[tid] else 0,
                        )
                    )
"""
    assert old_tr in src, "train anchor not found"
    src = src.replace(old_tr, new_tr, 1)

    open(dst, "w").write(src)
    print("patched", dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())

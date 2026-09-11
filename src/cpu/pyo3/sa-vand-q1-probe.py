#!/usr/bin/env python3
"""ONE-SHOT diagnostic probe (env-gated PYO3_VAND_Q1=1, default OFF).

Question under test: is the R3D payload stored by the resolve-time promotion
((live_ghr << 1) | actual) equal to the CORRECT payload
((predict-time read GHR << 1) | actual)?

Injects two blocks into bpred_unit_cl.py (both idempotent; --strip restores):

1. At the predict site (after `bb_idx = _cur`): remember the GHR each branch
   read with, keyed by (tid, pc)  — same keying the R3 experiment validated.
2. Just before the promotion-path row insert (`bb_idx = s.hist_insert_after(
   tid, s._cfg_INVALID, _promo_data)`): log live GHR, the R3D payload, the
   correct payload, and whether they match.

Log line format:
  PR pc=0x... live=0x... read=0x...|none r3d=0x... ok=0x...|none eq=0|1

Usage:  python3 sa-vand-q1-probe.py <copy_dir> [--strip]
"""
import sys

BEGIN_PR = "# __VAND_Q1_PR_BEGIN__\n"
END_PR = "# __VAND_Q1_PR_END__\n"
BEGIN_SQ = "# __VAND_Q1_SQ_BEGIN__\n"
END_SQ = "# __VAND_Q1_SQ_END__\n"

PR_ANCHOR = "            bb_idx = _cur\n"
SQ_ANCHOR = (
    "                bb_idx = s.hist_insert_after(tid, s._cfg_INVALID, _promo_data)\n"
)

PR_BLOCK = (
    BEGIN_PR
    + """\
            import os as _vq1p

            if _vq1p.environ.get("PYO3_VAND_Q1") == "1":
                _st = getattr(_vq1p, "_VQ1", None)
                if _st is None:
                    _st = {"last": {}, "log": open("/tmp/vand_q1.txt", "a", buffering=1)}
                    _vq1p._VQ1 = _st
                _st["last"][(tid, pc)] = s.cpred_curr_ghr(tid)
"""
    + END_PR
)

SQ_BLOCK = (
    BEGIN_SQ
    + """\
                import os as _vq1s

                if _vq1s.environ.get("PYO3_VAND_Q1") == "1":
                    _st = getattr(_vq1s, "_VQ1", None)
                    if _st is not None:
                        _q1_read = _st["last"].get((tid, req.bpu_squash_pc))
                        _q1_live = s.cpred_curr_ghr(tid)
                        _q1_act = 1 if req.bpu_squash_taken else 0
                        _q1_r3d = (_q1_live << 1) | _q1_act
                        _q1_ok = (
                            None
                            if _q1_read is None
                            else ((_q1_read << 1) | _q1_act)
                        )
                        _st["log"].write(
                            "PR pc=0x%x live=0x%x read=%s r3d=0x%x ok=%s eq=%d\\n"
                            % (
                                req.bpu_squash_pc,
                                _q1_live,
                                "none" if _q1_read is None else hex(_q1_read),
                                _q1_r3d,
                                "none" if _q1_ok is None else hex(_q1_ok),
                                0
                                if (_q1_ok is None or _q1_r3d != _q1_ok)
                                else 1,
                            )
                        )
"""
    + END_SQ
)


def inject(path):
    src = open(path).read()
    if BEGIN_PR in src or BEGIN_SQ in src:
        print("already injected")
        return False
    assert PR_ANCHOR in src, "predict anchor not found"
    assert SQ_ANCHOR in src, "promotion anchor not found"
    src = src.replace(PR_ANCHOR, PR_ANCHOR + PR_BLOCK, 1)
    src = src.replace(SQ_ANCHOR, SQ_BLOCK + SQ_ANCHOR, 1)
    open(path, "w").write(src)
    return True


def strip(path):
    src = open(path).read()
    changed = False
    for b, e in ((BEGIN_PR, END_PR), (BEGIN_SQ, END_SQ)):
        if b in src:
            head, rest = src.split(b, 1)
            _, tail = rest.split(e, 1)
            src = head + tail
            changed = True
    if changed:
        open(path, "w").write(src)
    return changed


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    path = sys.argv[1] + "/o3/bpred_unit_cl.py"
    if "--strip" in sys.argv:
        print("stripped" if strip(path) else "nothing to strip")
    else:
        print("injected" if inject(path) else "already injected")


if __name__ == "__main__":
    main()

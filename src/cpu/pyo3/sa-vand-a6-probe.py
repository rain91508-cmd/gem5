#!/usr/bin/env python3
"""Env-gated A6 assertion (default OFF) for ADR-0042 / plan-set 2026-09-11 §7.3.

Under ADR-0042 + ADR-0014 only a *BTB-hit* branch allocates a cond checkpoint,
and a BTB hit predicted taken always sets targetProvider = BTB, so the
`NoTarget -> pred_taken = False` override is unreachable for a branch that
allocates a checkpoint. Hence a BTB-hit branch must always satisfy
`pred_taken == cond_taken`. This probe verifies that invariant and logs every
violation. Expected count over the validation set: **0** (acceptance A6).

Injects into <copy>/o3/bpred_unit_cl.py::_complete_prediction at the same
anchor as sa-vand-chkinv-probe.py (`bb_idx = _cur`), where `btb_hit`,
`pred_taken`, `cond_taken`, `pc`, `tid`, `is_uncond` are all in scope.

  PYO3_VAND_A6=1   enable
  output           /tmp/vand_a6.txt  (one line per violation)

Usage:  python3 sa-vand-a6-probe.py <copy_dir> [--strip]
"""
import os
import sys

BEGIN = "            # __VAND_A6_BEGIN__\n"
END = "            # __VAND_A6_END__\n"

BLOCK = BEGIN + '''\
            import os as _vand_a6_os

            if _vand_a6_os.environ.get("PYO3_VAND_A6") == "1":
                try:
                    if btb_hit and (pred_taken != cond_taken):
                        with open("/tmp/vand_a6.txt", "a") as _vand_a6_f:
                            _vand_a6_f.write(
                                "A6 pc=0x%x u=%d pt=%d ct=%d\\n"
                                % (
                                    pc,
                                    1 if is_uncond else 0,
                                    1 if pred_taken else 0,
                                    1 if cond_taken else 0,
                                )
                            )
                except Exception:
                    pass
''' + END


def main():
    copy = sys.argv[1]
    path = os.path.join(copy, "o3", "bpred_unit_cl.py")
    src = open(path).read()

    if "--strip" in sys.argv:
        if BEGIN not in src:
            print("strip: nothing to do")
            return
        head, rest = src.split(BEGIN, 1)
        _, tail = rest.split(END, 1)
        open(path, "w").write(head + tail)
        print("strip: done")
        return

    if BEGIN in src:
        print("inject: already present")
        return

    anchor = "            bb_idx = _cur\n"
    n = src.count(anchor)
    if n != 1:
        raise SystemExit("anchor not unique: %d occurrences" % n)
    open(path, "w").write(src.replace(anchor, anchor + BLOCK, 1))
    print("inject: done")


if __name__ == "__main__":
    main()

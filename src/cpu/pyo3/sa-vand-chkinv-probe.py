#!/usr/bin/env python3
"""Env-gated probe (default OFF): is the advance bit stored into the checkpoint
always the same bit that advances the GHR register?  And does the checkpoint a
branch will train with hold the same GHR it read with?

Injects into <copy>/o3/bpred_unit_cl.py::_complete_prediction, at the point where
the branch adopts the hist tail as its own BB row (so both the branch's own
checkpoint `condBbIdx` and the prediction result are in scope).

  PYO3_VAND_CHK=1   enable
  output            /tmp/vand_chkinv.txt

Usage:  python3 sa-vand-chkinv-probe.py <copy_dir> [--strip]
"""
import os
import sys

BEGIN = "            # __VAND_CHK_BEGIN__\n"
END = "            # __VAND_CHK_END__\n"

BLOCK = BEGIN + '''\
            import os as _vand_os

            if _vand_os.environ.get("PYO3_VAND_CHK") == "1":
                try:
                    _vk_ck = _cur_entry.get("condBbIdx", -1)
                    _vk_ckghr = (
                        s.cpred_chkpt_ghr(tid, _vk_ck) if _vk_ck >= 0 else -1
                    )
                    _vk_ghr = s.cpred_curr_ghr(tid)
                    if _vk_ckghr is None:
                        _vk_ckghr = -1
                    with open("/tmp/vand_chkinv.txt", "a") as _vk_f:
                        _vk_f.write(
                            "PB pc=0x%x u=%d ct=%d pt=%d tp=%d ghr=0x%x "
                            "ck=%d ckghr=0x%x eq=%d\\n"
                            % (
                                pc,
                                1 if is_uncond else 0,
                                1 if cond_taken else 0,
                                1 if pred_taken else 0,
                                int(target_provider),
                                _vk_ghr,
                                _vk_ck,
                                _vk_ckghr,
                                1 if _vk_ckghr == _vk_ghr else 0,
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

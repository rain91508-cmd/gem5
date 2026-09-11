#!/usr/bin/env python3
"""Env-gated probe (default OFF): row-inheritance observation for ADR-0042 round 2.

Injects into <copy>/o3/bpred_unit_cl.py::_complete_prediction, at the point where
the branch ADOPTS the hist tail as its own row — BEFORE the adopted row's
`prealloc_target` flag is cleared, so `pre` records whether the inherited row was
a freshly pre-allocated target row (chain intact) or a reused/owned row
(chain truncated by a squash).

  pre=1  chain intact   -> the row's checkpoint should be the predecessor's
                           post-event GHR  => eq should be 1
  pre=0  chain truncated-> the row's checkpoint is one branch too old
                           (hypothesis B)               => eq expected 0

  PYO3_VAND_CHK=1   enable
  output            /tmp/vand_chkinv.txt

Usage:  python3 sa-vand-prealloc-probe.py <copy_dir> [--strip]
"""
import os
import sys

BEGIN = "            # __VAND_PRE_BEGIN__\n"
END = "            # __VAND_PRE_END__\n"

BLOCK = BEGIN + '''\
            import os as _vand_os

            if _vand_os.environ.get("PYO3_VAND_CHK") == "1":
                try:
                    _vk_pre = 1 if _cur_entry.get("prealloc_target", False) else 0
                    _vk_ck = _cur_entry.get("condBbIdx", -1)
                    _vk_ckghr = (
                        s.cpred_chkpt_ghr(tid, _vk_ck) if _vk_ck >= 0 else -1
                    )
                    _vk_ghr = s.cpred_curr_ghr(tid)
                    if _vk_ckghr is None:
                        _vk_ckghr = -1
                    with open("/tmp/vand_chkinv.txt", "a") as _vk_f:
                        _vk_f.write(
                            "PB pc=0x%x u=%d ct=%d pt=%d tp=%d pre=%d "
                            "ghr=0x%x ck=%d ckghr=0x%x eq=%d\\n"
                            % (
                                pc,
                                1 if is_uncond else 0,
                                1 if cond_taken else 0,
                                1 if pred_taken else 0,
                                int(target_provider),
                                _vk_pre,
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
        lines = src.splitlines(keepends=True)
        out, skip = [], False
        for ln in lines:
            if not skip and BEGIN.strip() and BEGIN in ln:
                skip = True
                continue
            if skip:
                if END in ln:
                    skip = False
                continue
            out.append(ln)
        open(path, "w").write("".join(out))
        print("strip: done")
        return

    if BEGIN in src:
        print("inject: already present")
        return

    anchor = '            _cur_entry["prealloc_target"] = False\n'
    n = src.count(anchor)
    if n != 1:
        raise SystemExit("anchor count=%d" % n)
    open(path, "w").write(src.replace(anchor, BLOCK + anchor, 1))
    print("inject: done")


if __name__ == "__main__":
    main()

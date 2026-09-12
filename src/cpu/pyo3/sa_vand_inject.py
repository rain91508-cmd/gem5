#!/usr/bin/env python3
"""Inject env-gated VAND diagnostics into the perf copy (idempotent, sentinel-safe)."""
import os, re, sys, subprocess

REPO = "/home/cp/gem5"
PREFIX = "src/cpu/pyo3/pymtl3/"
COPY = os.environ["PYO3_PYMTL3_COPY"]
DECODE = os.path.join(COPY, "o3/decode_cl.py")
BPRED  = os.path.join(COPY, "o3/bpred_unit_cl.py")
COMMIT = os.path.join(COPY, "o3/commit_cl.py")
NL = chr(10)
SENT_RE = re.compile("# __VAND_BEGIN__.*?# __VAND_END__" + NL, re.DOTALL)

def restore(rel):
    data = subprocess.run(["git", "-C", REPO, "show", "HEAD:" + PREFIX + rel],
                          check=True, stdout=subprocess.PIPE).stdout
    with open(os.path.join(COPY, rel), "wb") as f:
        f.write(data)
    print("restored %s (%dB)" % (rel, len(data)))

def strip(txt):
    return SENT_RE.sub("", txt)

def wrap(block):
    return NL.join(["# __VAND_BEGIN__", block, "# __VAND_END__", ""])

def write(path, txt):
    with open(path, "w") as f:
        f.write(txt)
    assert os.path.getsize(path) > 0, "%s ended up empty!" % path
    print("wrote %s (%dB)" % (path, os.path.getsize(path)))

for rel in ["o3/decode_cl.py", "o3/bpred_unit_cl.py", "o3/commit_cl.py"]:
    restore(rel)

DECODE_HELPER = """        # [VAND-DIAG] cycle cell + decode classification dumper
        _vand_cy = [0]

        def _vand_dump(case, inst, bflags, actual_target, uncond_flush, ftq_is_branch):
            if not os.environ.get("PYO3_VAND_DIAG"):
                return
            try:
                if bflags.isCondControl:
                    bc = "cond"
                elif bflags.isUncondControl:
                    bc = "uncond_jal"
                elif bflags.isIndirectControl:
                    bc = "jalr_ret" if getattr(inst, "fd_inst_is_return", False) else "jalr"
                else:
                    bc = "other"
                mask = (1 << 64) - 1
                pc = inst.fd_inst_pc
                pt = bool(inst.fd_inst_pred_taken)
                ft = (pc + inst.fd_inst_size) & mask
                pp = (inst.fd_inst_pred_pc & mask) if inst.fd_inst_pred_pc is not None else 0
                at = actual_target if actual_target is not None else 0
                _line = ("DEC cyc=%d case=%s pc=0x%x class=%s pred_taken=%d "
                         "ftq_is_branch=%d uncond_flush=%d actual_t=0x%x "
                         "if_pred_pc=0x%x fallthru=0x%x") % (
                             _vand_cy[0], case, pc, bc, pt,
                             int(bool(ftq_is_branch)), int(bool(uncond_flush)),
                             at & mask, pp, ft)
                with open("/tmp/vand_decode_diag.txt", "a") as fh:
                    fh.write(_line)
                    fh.write(chr(10))
            except Exception:
                pass

"""
C1_BLOCK = """                # [VAND-DIAG] Case-1 firing
                if os.environ.get("PYO3_VAND_DIAG"):
                    _vand_dump("C1", inst, branch_flags, None, False, ftq_is_branch)
"""
C2_BLOCK = """                    # [VAND-DIAG] Case-2 firing
                    if os.environ.get("PYO3_VAND_DIAG"):
                        _vand_dump("C2", inst, branch_flags, actual_target, uncond_flush_ft, ftq_is_branch)
"""
BP_BLOCK = """            # [VAND-DIAG] Story-2 GHR restore probe
            if os.environ.get("PYO3_VAND_DIAG2"):
                try:
                    _live = s.cpred_curr_ghr(tid)
                    _anch = req.bpu_squash_bb_idx
                    _achk = s.cpred_chkpt_ghr(tid, _anch) if _anch >= 0 else None
                    _diff = (_anch >= 0) and (_live != _achk)
                    _rcond = entry["condBbIdx"]
                    _achks = ("0x%X" % _achk) if _achk is not None else "None"
                    _bl = ("row_condBbIdx=%s anchor_bb=%s live_ghr=0x%X "
                           "anchor_chkpt_ghr=%s restore_valid=%d diff=%d") % (
                               _rcond, _anch, _live, _achks,
                               int(bool(_restore_valid)), int(bool(_diff)))
                    with open("/tmp/vand_bpred_diag.txt", "a") as fh:
                        fh.write(_bl)
                        fh.write(chr(10))
                except Exception:
                    pass
"""
COMMIT_CELL = """        _vand_cy_c = [0]
"""
COMMIT_BUDGET = """            # [VAND-DIAG] budget: cycle counter + no-commit log
            if os.environ.get("PYO3_VAND_DIAG3"):
                try:
                    _vand_cy_c[0] += 1
                    if getattr(rob_req, "rob_retire_count", 0) == 0:
                        with open("/tmp/vand_commit_diag.txt", "a") as fh:
                            fh.write("NOCOMMIT ")
                            fh.write(str(_vand_cy_c[0]))
                            fh.write(chr(10))
                except Exception:
                    pass
"""

# ---- decode_cl.py ----
d = open(DECODE).read(); d = strip(d)
anchor = "        @update_once" + NL + "        def up_dispatch():"
assert anchor in d, "decode up_dispatch anchor missing"
d = d.replace(anchor, DECODE_HELPER + anchor, 1)
inc_anchor = "            s._next_wrote_to_time_buffer = False" + NL + "            s._next_rr_ptr = s._state_reg_rr_ptr" + NL
assert inc_anchor in d, "decode increment anchor missing"
d = d.replace(inc_anchor, inc_anchor +
              "            if os.environ.get(" + chr(34) + "PYO3_VAND_DIAG" + chr(34) + "):" + NL +
              "                _vand_cy[0] += 1" + NL, 1)
c1_call = "                    is_branch_mispredict=False," + NL + "                )" + NL
c1_ret = "                return True"
assert (c1_call + c1_ret) in d, "decode Case-1 anchor missing"
d = d.replace(c1_call + c1_ret, c1_call + wrap(C1_BLOCK) + c1_ret, 1)
c2_call = "                    is_branch_mispredict=True," + NL + "                    )" + NL
c2_ret = "                    return True"
assert (c2_call + c2_ret) in d, "decode Case-2 anchor missing"
d = d.replace(c2_call + c2_ret, c2_call + wrap(C2_BLOCK) + c2_ret, 1)
write(DECODE, d)

# ---- bpred_unit_cl.py ----
b = open(BPRED).read(); b = strip(b)
if not re.search(r"(?m)^import os$", b):
    b = "import os\n" + b
bp_anchor = "            s.cpred_train_req("
assert bp_anchor in b, "bpred train call anchor missing"
b = b.replace(bp_anchor, wrap(BP_BLOCK) + bp_anchor, 1)
write(BPRED, b)

# ---- commit_cl.py ----
c = open(COMMIT).read(); c = strip(c)
c_anchor = "        @update_once" + NL + "        def up_commit():"
assert c_anchor in c, "commit up_commit anchor missing"
c = c.replace(c_anchor, wrap(COMMIT_CELL) + c_anchor, 1)
reset_anchor = "            rob_req.rob_retire_count = 0" + NL
assert reset_anchor in c, "commit reset anchor missing"
c = c.replace(reset_anchor, wrap(COMMIT_BUDGET) + reset_anchor, 1)
write(COMMIT, c)
print("INJECT OK")

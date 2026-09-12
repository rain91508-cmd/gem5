#!/usr/bin/env python3
"""Idempotent env-gated squash-source diagnostic injector for commit_cl.py.

Restores commit_cl.py from HEAD (clean), then inserts a behavior-neutral,
PYO3_VAND_DIAG-gated diagnostic that records each ROB squash event's
backward-ctrl source to /tmp/vand_diag.txt. Designed to survive
sa-revert-group.py group swaps (commit_cl.py is NOT in any group).

Usage:
  python3 sa-patch-commit.py
"""
import os
import re
import subprocess
import sys

REPO = "/home/cp/gem5"
COPY = os.environ["PYO3_PYMTL3_COPY"]
REL = "o3/commit_cl.py"
TGT = os.path.join(COPY, REL)

# 1) Restore clean HEAD content (no diagnostic).
data = subprocess.run(
    ["git", "-C", REPO, "show", f"HEAD:{os.path.join('src/cpu/pyo3/pymtl3', REL)}"],
    check=True, stdout=subprocess.PIPE,
).stdout.decode("utf-8")

# 2) Strip any previously-injected (possibly corrupted) diagnostic block.
data = re.sub(
    r"# \[VAND-DIAG\].*?print\(_vs, file=_vfh\)\n",
    "",
    data,
    flags=re.DOTALL,
)

# 3) Insert a fresh, correct diagnostic after the anchor line.
ANCHOR = "                rob_req.rob_squash_seqnum = squash_rob_seqnum\n"
assert ANCHOR in data, "anchor line not found; model structure changed"
DIAG = (
    "                # [VAND-DIAG] env-gated squash-source breakdown (analyzer only;\n"
    "                # stripped at merge). One line per ROB squash event, tagged by\n"
    "                # which backward-ctrl source flagged it. Behavior-neutral.\n"
    '                if os.environ.get("PYO3_VAND_DIAG"):\n'
    "                    _vt = squash_rob_tid\n"
    "                    if s._next_bc_trap_squash[_vt]:\n"
    '                        _vs = "trap"\n'
    "                    elif s._next_bc_decode_squash[_vt]:\n"
    '                        _vs = "decode"\n'
    "                    elif s._next_bc_iew_squash[_vt]:\n"
    '                        _vs = "iew"\n'
    "                    elif s._next_bc_rename_squash[_vt]:\n"
    '                        _vs = "rename"\n'
    "                    else:\n"
    '                        _vs = "other"\n'
    '                    with open("/tmp/vand_diag.txt", "a") as _vfh:\n'
    "                        print(_vs, file=_vfh)\n"
)
assert data.count(ANCHOR) == 1, "anchor not unique"
data = data.replace(ANCHOR, ANCHOR + DIAG, 1)

with open(TGT, "w") as fh:
    fh.write(data)
print(f"patched {TGT} ({len(data)}B)")

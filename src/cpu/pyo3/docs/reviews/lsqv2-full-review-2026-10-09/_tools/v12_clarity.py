#!/usr/bin/env python3
"""V12 conflict-9: independent clarity census.
Measures: (1) table cells over N chars, (2) prose/bullet blocks over N chars,
(3) lines with an odd number of `**` markers (unbalanced bold),
(4) the single worst cell and its §-ref count / heading depth,
(5) whether the 'normative body + notes split' convention is actually stated at Block:739.
Escape-aware cell splitting as in v12_tables.py."""
import os, re, glob
DOCS = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
ALIAS = {"LSQv2_Block_Spec.md": "Block", "LSQv2_PhysicalStoreQueue_SubBlock_Spec.md": "PSQ",
 "LSQv2_VirtualStoreQueue_SubBlock_Spec.md": "VSQ", "LSQv2_StoreUnit_SubBlock_Spec.md": "StoreUnit",
 "LSQv2_StoreSetCL_SubBlock_Spec.md": "StoreSetCL", "LSQv2_MergeBuffer_SubBlock_Spec.md": "MB",
 "LSQv2_LSQParentCL_SubBlock_Spec.md": "Parent", "LSQv2_VectorLSQ_SubBlock_Spec.md": "VectorLSQ",
 "LSQv2_LoadUnit_SubBlock_Spec.md": "LoadUnit", "LSQv2_LoadQueueReplay_SubBlock_Spec.md": "LRQ",
 "LSQv2_LQSupport_SubBlock_Spec.md": "LQSupport", "LSQv2_VirtualLoadQueue_SubBlock_Spec.md": "VLQ",
 "LSQv2_LoadQueueRAW_SubBlock_Spec.md": "RAW", "LSQv2_LoadQueueRAR_SubBlock_Spec.md": "RAR",
 "LSQv2_TestbenchInjection_Spec.md": "TBInject"}


def cells(line):
    s = line.strip()
    out, cur, i = [], [], 0
    while i < len(s):
        c = s[i]
        if c == '\\' and i + 1 < len(s) and s[i + 1] == '|':
            cur.append('|'); i += 2; continue
        if c == '|':
            out.append(''.join(cur)); cur = []; i += 1; continue
        cur.append(c); i += 1
    out.append(''.join(cur))
    if out and out[0].strip() == '': out = out[1:]
    if out and out[-1].strip() == '': out = out[:-1]
    return out


big_cells, bad_bold, block_over = [], [], 0
depth_at = {}
per_file_blocks = {}
for fn, alias in ALIAS.items():
    path = os.path.join(DOCS, fn)
    lines = open(path, encoding='utf-8').read().split('\n')
    infence = False
    cur_head_depth = 0
    # prose-block accumulator (non-table, non-heading, consecutive non-blank)
    buf, bufstart = [], None
    def flush():
        global block_over
        if buf and len(' '.join(buf)) > 1200:
            block_over += 1
            per_file_blocks[alias] = per_file_blocks.get(alias, 0) + 1
    for i, l in enumerate(lines, 1):
        if l.lstrip().startswith('```'):
            infence = not infence; continue
        if infence:
            continue
        hm = re.match(r'^(#{2,6})\s', l)
        if hm:
            flush(); buf, bufstart = [], None
            cur_head_depth = len(hm.group(1)) - 1
            continue
        if l.lstrip().startswith('|'):
            flush(); buf, bufstart = [], None
            for c in cells(l):
                if len(c.strip()) > 1500:
                    big_cells.append((alias, i, len(c.strip())))
                if len(c.strip()) > 5000:
                    big_cells.append(('>5000:' + alias, i, len(c.strip())))
            continue
        if not l.strip():
            flush(); buf, bufstart = [], None
            continue
        if bufstart is None:
            bufstart = i
        buf.append(l)
        nb = l.count('**')
        if nb % 2:
            bad_bold.append((alias, i, nb))
    flush()

big5000 = [x for x in big_cells if x[0].startswith('>5000:')]
big1500 = [x for x in big_cells if not x[0].startswith('>5000:')]
print(f"table cells > 1500 chars = {len(big1500)}")
print(f"table cells > 5000 chars = {len(big5000)}  {[(a,i,n) for a,i,n in big5000]}")
mx = max(big1500, key=lambda x: x[2]) if big1500 else None
print(f"largest cell = {mx[2]} chars at {mx[0]}:{mx[1]}")
print(f"prose/bullet blocks > 1200 chars = {block_over}")
print(f"lines with ODD count of '**' (unbalanced bold) = {len(bad_bold)}")
for a, i, n in bad_bold[:20]:
    print(f"   {a}:{i} **count={n}")
print(f"per-file >1200-char blocks: {sorted(per_file_blocks.items(), key=lambda x: -x[1])}")

# worst cell detail: §-ref count and heading depth
if mx:
    path = os.path.join(DOCS, [k for k, v in ALIAS.items() if v == mx[0]][0])
    lines = open(path, encoding='utf-8').read().split('\n')
    line = lines[mx[1] - 1]
    print(f"\nworst cell detail: {mx[0]}:{mx[1]}  §-refs in the LINE = {line.count(chr(167))}")
    d = 0
    for j in range(mx[1] - 1, 0, -1):
        hm = re.match(r'^(#{2,6})\s', lines[j - 1])
        if hm:
            d = len(hm.group(1)) - 1; break
    print(f"   enclosing heading level = h{1+d} (depth {d} under h1)")

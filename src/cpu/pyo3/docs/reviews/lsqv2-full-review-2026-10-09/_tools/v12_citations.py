#!/usr/bin/env python3
"""V12: alias-qualified `Alias §N.M` citation census over the 15 LSQv2 specs,
plus the `LRQ §3.10` / `LoadUnit §3.10` adjudication."""
import os, re
DOCS = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
FILES = {"Block": "LSQv2_Block_Spec.md", "PSQ": "LSQv2_PhysicalStoreQueue_SubBlock_Spec.md",
 "VSQ": "LSQv2_VirtualStoreQueue_SubBlock_Spec.md", "StoreUnit": "LSQv2_StoreUnit_SubBlock_Spec.md",
 "StoreSetCL": "LSQv2_StoreSetCL_SubBlock_Spec.md", "MB": "LSQv2_MergeBuffer_SubBlock_Spec.md",
 "Parent": "LSQv2_LSQParentCL_SubBlock_Spec.md", "VectorLSQ": "LSQv2_VectorLSQ_SubBlock_Spec.md",
 "LoadUnit": "LSQv2_LoadUnit_SubBlock_Spec.md", "LRQ": "LSQv2_LoadQueueReplay_SubBlock_Spec.md",
 "LQSupport": "LSQv2_LQSupport_SubBlock_Spec.md", "VLQ": "LSQv2_VirtualLoadQueue_SubBlock_Spec.md",
 "RAW": "LSQv2_LoadQueueRAW_SubBlock_Spec.md", "RAR": "LSQv2_LoadQueueRAR_SubBlock_Spec.md",
 "TBInject": "LSQv2_TestbenchInjection_Spec.md", "TB": "LSQv2_TestbenchInjection_Spec.md",
 "StoreSet": "LSQv2_StoreSetCL_SubBlock_Spec.md", "MergeBuffer": "LSQv2_MergeBuffer_SubBlock_Spec.md",
 "TestbenchInjection": "LSQv2_TestbenchInjection_Spec.md", "VecLSQ": "LSQv2_VectorLSQ_SubBlock_Spec.md",
 "DTLBProbeCL": "DTLBProbeCL_SubBlock_Spec.md", "IQ": "IQ_Block_Spec.md",
 "ReadOperand": "ReadOperand_Block_Spec.md", "WriteBack": "WriteBack_Block_Spec.md"}
HEAD = re.compile(r'^(#{2,6})\s+([0-9]+(?:\.[0-9A-Za-z]+)*)\.?\s')
SPAN = {}
for a, fn in FILES.items():
    p = os.path.join(DOCS, fn)
    if not os.path.exists(p):
        continue
    lines = open(p, encoding='utf-8').read().split('\n')
    heads = []
    for i, l in enumerate(lines):
        m = HEAD.match(l)
        if m:
            heads.append((m.group(2).rstrip('.'), len(m.group(1)), i))
    SPAN[a] = {h[0] for h in heads}

CITE = re.compile(r'\b(' + '|'.join(sorted(FILES, key=len, reverse=True)) + r')\s*(§+[0-9][0-9A-Za-z().]*)')
total = 0
bad = []
for alias, fn in FILES.items():
    if alias in ("TB", "StoreSet", "MergeBuffer", "TestbenchInjection", "VecLSQ"):
        pass
for fn in sorted({f for f in FILES.values()}):
    p = os.path.join(DOCS, fn)
    if not os.path.exists(p):
        continue
    lines = open(p, encoding='utf-8').read().split('\n')
    infence = False
    for i, l in enumerate(lines, 1):
        if l.lstrip().startswith('```'):
            infence = not infence; continue
        if infence:
            continue
        for m in CITE.finditer(l):
            a = m.group(1)
            if a in ("TB", "StoreSet", "MergeBuffer", "VecLSQ"):
                continue          # only count the canonical alias spellings once
            total += 1
            secs = re.split(r'\s*/\s*', m.group(2))
            for s in secs:
                s = s.replace('§', '').strip()
                if '(' in s: s = s.split('(', 1)[0]
                s = re.sub(r'[).]+$', '', s)
                if not s:
                    continue
                if a in SPAN and s not in SPAN[a]:
                    bad.append((fn, i, a, s))
print(f"alias-qualified `Alias §N` citation occurrences counted = {total}")
print(f"unresolved (target section not a heading in that file) = {len(bad)}")
seen = set()
for fn, i, a, s in bad:
    k = (fn, i, a, s)
    if k in seen:
        continue
    seen.add(k)
    print(f"  {fn.replace('LSQv2_','').replace('_SubBlock_Spec.md','').replace('_Spec.md','')}:{i} -> {a} §{s}")

print()
print("=== LRQ vs LoadUnit §3.x heading sets ===")
for a in ("LRQ", "LoadUnit"):
    print(f"  {a}: {sorted(x for x in SPAN[a] if x.startswith('3'))}")
print()
print("=== every `LRQ §3.10` / bare `§3.10` citation in the set ===")
for fn in sorted({f for f in FILES.values()}):
    p = os.path.join(DOCS, fn)
    if not os.path.exists(p):
        continue
    for i, l in enumerate(open(p, encoding='utf-8').read().split('\n'), 1):
        if '3.10' in l:
            hits = re.findall(r'(\w+)\s*§+\s*3\.10', l)
            if hits:
                print(f"  {fn}:{i} qualified-with={sorted(set(hits))}")
        elif re.search(r'(?<![\d.])§3\.10', l):
            print(f"  {fn}:{i} BARE §3.10 (unqualified)")

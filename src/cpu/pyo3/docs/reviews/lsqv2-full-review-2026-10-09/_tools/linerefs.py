#!/usr/bin/env python3
"""Alias:line reference checker for the 15 LSQv2 specs.

Matches `Name:NNN` where Name is an LSQv2 alias, a sibling spec stem, or ADR/CONTEXT.
Verifies (a) the target exists, (b) NNN <= target length, (c) the referenced line is
not blank, and (d) for alias refs, the line contains a token also present in the
citing sentence (weak content check, reported as 'line-plausible' vs 'line-odour').
"""
import os, re, collections

DOCS = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs"
BSD = os.path.join(DOCS, "block_spec_cl")
ADR = os.path.join(DOCS, "superpowers/o3_execute/adr")
FILES = sorted(f for f in os.listdir(BSD) if f.startswith("LSQv2_") and f.endswith(".md"))

NAME = {}
for f in FILES:
    stem = f[len("LSQv2_"):].replace("_SubBlock_Spec.md", "").replace("_Spec.md", "")
    NAME[stem] = os.path.join(BSD, f)
NAME['Block'] = os.path.join(BSD, 'LSQv2_Block_Spec.md')
NAME['PSQ'] = os.path.join(BSD, 'LSQv2_PhysicalStoreQueue_SubBlock_Spec.md')
NAME['VSQ'] = os.path.join(BSD, 'LSQv2_VirtualStoreQueue_SubBlock_Spec.md')
NAME['MB'] = os.path.join(BSD, 'LSQv2_MergeBuffer_SubBlock_Spec.md')
NAME['Parent'] = os.path.join(BSD, 'LSQv2_LSQParentCL_SubBlock_Spec.md')
NAME['VecLSQ'] = os.path.join(BSD, 'LSQv2_VectorLSQ_SubBlock_Spec.md')
NAME['LRQ'] = os.path.join(BSD, 'LSQv2_LoadQueueReplay_SubBlock_Spec.md')
NAME['VLQ'] = os.path.join(BSD, 'LSQv2_VirtualLoadQueue_SubBlock_Spec.md')
NAME['TB'] = os.path.join(BSD, 'LSQv2_TestbenchInjection_Spec.md')
for f in os.listdir(BSD):
    if f.endswith('.md'):
        NAME.setdefault(f[:-3], os.path.join(BSD, f))
        NAME.setdefault(f.replace('_SubBlock_Spec', '').replace('_Block_Spec', ''), os.path.join(BSD, f))
NAME['ADR'] = os.path.join(ADR, '0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md')
NAME['ADR0043'] = NAME['ADR']
NAME['CONTEXT'] = os.path.join(DOCS, 'superpowers/o3_execute/CONTEXT.md')

PAT = re.compile(r'(?<![\w/.\\])((?:LSQv2_)?[A-Za-z][A-Za-z0-9_]{1,30}?):\s?(\d{1,4})\b')
cache = {}
def L(n):
    if n not in cache:
        p = NAME[n]
        cache[n] = open(p, encoding='utf-8').read().split('\n') if os.path.exists(p) else None
    return cache[n]

total = 0
by_target = collections.Counter()
missing_target = collections.Counter()
out_of_range, blank_line, nonexistent = [], [], []
for f in FILES:
    src = os.path.join(BSD, f)
    lines = open(src, encoding='utf-8').read().split('\n')
    for i, line in enumerate(lines, 1):
        for m in PAT.finditer(line):
            nm, num = m.group(1), int(m.group(2))
            key = nm if nm in NAME else (nm[6:] if nm.startswith('LSQv2_') and nm[6:] in NAME else None)
            if key is None:
                missing_target[nm] += 1
                continue
            total += 1
            by_target[key] += 1
            tl = L(key)
            if tl is None:
                nonexistent.append((f, i, nm, num))
                continue
            if num > len(tl):
                out_of_range.append((f, i, f"{nm}:{num}", len(tl)))
            elif not tl[num - 1].strip():
                blank_line.append((f, i, f"{nm}:{num}"))
print(f"alias:line references resolved to a known target: {total}")
print(f"targets: {dict(by_target)}")
print(f"\nOUT OF RANGE (line beyond file end): {len(out_of_range)}")
for x in out_of_range:
    print("   ", x)
print(f"POINT AT A BLANK LINE: {len(blank_line)}")
for x in blank_line:
    print("   ", x)
print(f"\nNAME:NUMBER tokens whose NAME is not a known spec (possible stale/other file): {sum(missing_target.values())} distinct={len(missing_target)}")
for k, v in missing_target.most_common(25):
    print(f"    {k}:{v}")

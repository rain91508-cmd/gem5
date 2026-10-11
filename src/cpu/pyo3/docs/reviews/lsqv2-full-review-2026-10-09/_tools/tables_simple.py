#!/usr/bin/env python3
"""Independent, deliberately SIMPLE table checker: raw unescaped-pipe census per row.
No code-span awareness at all -- if it disagrees with hygiene.py, the difference is
the interesting signal (either a corrupted backtick pair or a tokenizer artifact).
"""
import os, re, sys

ROOT = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
FILES = sorted(f for f in os.listdir(ROOT) if f.startswith("LSQv2_") and f.endswith(".md"))
FENCE = re.compile(r'^\s*(?:```|~~~)')

total_rows = 0
bad = []
per_file = {}
for f in FILES:
    lines = open(os.path.join(ROOT, f), encoding='utf-8').read().split('\n')
    infence = False
    scan = []
    for l in lines:
        if FENCE.match(l):
            infence = not infence
        scan.append((infence, l))
    i, ntab, nrow = 0, 0, 0
    while i < len(scan):
        inf, l = scan[i]
        if (not inf) and l.lstrip().startswith('|'):
            j = i
            while j < len(scan) and (not scan[j][0]) and scan[j][1].lstrip().startswith('|'):
                j += 1
            block = [scan[k][1] for k in range(i, j)]
            if len(block) >= 2:
                ntab += 1
                def npipes(s):
                    s2 = s.strip().lstrip('|').rstrip('|')
                    return len(re.findall(r'(?<!\\)\|', s2)) + 1
                hdr = npipes(block[0])
                for k, r in enumerate(block):
                    nrow += 1
                    c = npipes(r)
                    if c != hdr and not re.fullmatch(r'\s*\|[\s:|-]+\|\s*', r):
                        bad.append((f, i + k + 1, hdr, c, r[:70]))
            i = j
        else:
            i += 1
    per_file[f] = (ntab, nrow)
    total_rows += nrow

print(f"{'FILE':26s}{'tables':>7}{'rows':>7}")
for f in FILES:
    print(f"{f.replace('LSQv2_','').replace('_SubBlock_Spec.md',''):26s}{per_file[f][0]:>7}{per_file[f][1]:>7}")
print(f"\nTOTAL table rows scanned: {total_rows}")
print(f"Rows whose pipe-derived column count != header (sep rows excluded): {len(bad)}")
for f, ln, h, c, t in bad:
    print(f"  {f}:{ln}  header={h} got={c}  {t}")

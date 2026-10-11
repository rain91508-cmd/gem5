#!/usr/bin/env python3
"""Backtick-balance + doubled-backtick checker over non-fenced lines of the 15 specs."""
import os, re

ROOT = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
FILES = sorted(f for f in os.listdir(ROOT) if f.startswith("LSQv2_") and f.endswith(".md"))
FENCE = re.compile(r'^\s*(?:```|~~~)')

odd, dbl, escaped = 0, 0, 0
for f in FILES:
    lines = open(os.path.join(ROOT, f), encoding='utf-8').read().split('\n')
    infence = False
    for i, l in enumerate(lines, 1):
        if FENCE.match(l):
            infence = not infence
            continue
        if infence:
            continue
        n = l.count('`') - l.count('\\`')
        e = l.count('\\`')
        escaped += e
        if n % 2:
            odd += 1
            print(f"ODD({n}) {f}:{i}  {l[:100]}")
        # runs of exactly 2 backticks not part of a fence
        for m in re.finditer(r'(?<!`)``(?!`)', l):
            dbl += 1
            print(f"DBL   {f}:{i} col{m.start()}  ...{l[max(0,m.start()-40):m.start()+40]}...")
print(f"\nlines with ODD backtick count: {odd}")
print(f"runs of exactly two backticks: {dbl}")
print(f"escaped backticks (\\`): {escaped}")

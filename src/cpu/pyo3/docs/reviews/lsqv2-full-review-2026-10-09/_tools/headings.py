#!/usr/bin/env python3
"""Structural skeleton checker for the 15 LSQv2 specs (read-only).

Emits, per file: the list of top-level `## N.` headings (level-2) with line numbers,
plus every heading of any level, level jumps, duplicated headings, and empty sections.
"""
import re, sys, os, json, collections

ROOT = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
FILES = sorted(f for f in os.listdir(ROOT) if f.startswith("LSQv2_") and f.endswith(".md"))

HEAD = re.compile(r'^(#{1,6})\s+(.*?)\s*$')
FENCE = re.compile(r'^(```|~~~)')
SECNUM = re.compile(r'^(\d+)(?:\.([0-9]+))([a-z])?\s+(.*)$')
SECNUM_TOP = re.compile(r'^(\d+)\.\s+(.*)$')

def headings(path):
    out = []
    infence = False
    with open(path, encoding='utf-8') as fh:
        for i, line in enumerate(fh, 1):
            if FENCE.match(line.strip()):
                infence = not infence
                continue
            if infence:
                continue
            m = HEAD.match(line)
            if m:
                out.append((i, len(m.group(1)), m.group(2).strip()))
    return out

report = {}
for f in FILES:
    hs = headings(os.path.join(ROOT, f))
    # only level-2 "## N." headings define the skeleton
    top = [(ln, txt) for ln, lv, txt in hs if lv == 2]
    secnums = []
    for ln, txt in top:
        m = SECNUM_TOP.match(txt)
        if m:
            secnums.append((int(m.group(1)), ln, txt))
    present = sorted(set(n for n, _, _ in secnums))
    # level jumps: heading level increases by >1 between consecutive headings
    jumps = []
    for a, b in zip(hs, hs[1:]):
        if b[1] - a[1] > 1:
            jumps.append((a[0], a[1], b[0], b[1], b[2][:40]))
    # duplicated full heading text
    dup = [(t, [ln for ln, lv, tt in hs if tt == t])
           for t, c in collections.Counter(t for _, _, t in hs).items() if c > 1]
    # out-of-order level-2 section numbers
    order_bad = [(secnums[i][0], secnums[i+1][0])
                 for i in range(len(secnums)-1)
                 if secnums[i+1][0] < secnums[i][0]]
    dup_secnum = [(n, [ln for n2, ln, _ in secnums if n2 == n])
                  for n in set(n for n, _, _ in secnums)
                  if sum(1 for n2, _, _ in secnums if n2 == n) > 1]
    # order of the numeric sequence as it appears
    seq_as_written = [n for n, _, _ in secnums]
    # empty sections: no non-blank content between a heading and the next heading of
    # same-or-higher level
    lines = open(os.path.join(ROOT, f), encoding='utf-8').read().split('\n')
    empty = []
    for idx, (ln, lv, txt) in enumerate(hs):
        nxt = None
        for ln2, lv2, _ in hs[idx+1:]:
            if lv2 <= lv:
                nxt = ln2
                break
        end = (nxt - 1) if nxt else len(lines)
        body = '\n'.join(lines[ln:end])
        if not re.sub(r'[#>\-\s|`*:.]', '', body):
            empty.append((ln, lv, txt))
    report[f] = dict(h2=[(ln, t) for ln, lv, t in hs if lv == 2],
                     top_nums=seq_as_written, present=present,
                     n_h=len(hs), jumps=jumps, dups=dup,
                     order_bad=order_bad, dup_secnum=dup_secnum, empty=empty)

print(json.dumps(report, indent=1))
print("\n=== SUMMARY: level-2 numeric sections present per file ===", file=sys.stderr)
for f in FILES:
    print(f"{f:52s} {report[f]['present']}  max={max(report[f]['present']) if report[f]['present'] else 'NA'}", file=sys.stderr)

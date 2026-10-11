#!/usr/bin/env python3
"""Dangling-census checker.

Finds every self-declared count in the 15 LSQv2 specs of the shape
  "<N> occurrences" / "<N> tokens" / "<N> lines" / "<N> rows" / "<N> hits" /
  "<N> sites" / "<N> uses" / "N on M lines in K files" / "0 live <X>"
and, where the claim names a literal token (backquoted or quoted), re-greps the set
at HEAD and reports reproduces / stale.
"""
import os, re, collections, sys

BSD = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
FILES = sorted(f for f in os.listdir(BSD) if f.startswith("LSQv2_") and f.endswith(".md"))
TEXTS = {f: open(os.path.join(BSD, f), encoding='utf-8').read() for f in FILES}
ALL = "\n".join(TEXTS[f] for f in FILES)

CLAIM = re.compile(
    r'\*\*(\d+)\*\*|\b(\d+)\b(?=[^\n]{0,28}\b(occurrences|tokens|hits|sites|uses|rows|lines|files|matches|lines in)\b)',
    re.I)
# Claim sentences we actually try to recompute: a count attached to a named literal
PAT = re.compile(
    r'(?P<lead>[^\n]{0,90}?)\b(?P<n>\d+)\b(?P<mid>[^\n]{0,40}?)'
    r'\b(?P<unit>occurrences|tokens|hits|sites|uses|matches|rows|lines|files)\b'
    r'(?P<tail>[^\n]{0,120})', re.I)
LIT = re.compile(r'`([^`\n]{2,44})`|"([^"\n]{2,44})"')

rows = []
for f in FILES:
    for i, line in enumerate(TEXTS[f].split('\n'), 1):
        for m in PAT.finditer(line):
            n = int(m.group('n'))
            unit = m.group('unit').lower()
            window = (m.group('lead') + ' ' + m.group('mid') + ' ' + m.group('tail'))
            lits = [a or b for a, b in LIT.findall(window)]
            # keep only claims that name at least one literal token to recompute
            if not lits:
                continue
            cands = []
            for t in lits:
                if re.search(r'[\w.\-]{2,}', t) and not t.startswith('~'):
                    if unit in ('occurrences', 'tokens', 'hits', 'matches', 'uses', 'sites'):
                        c = len(re.findall(re.escape(t), ALL, re.I))
                        cl = sum(1 for ff in FILES
                                 for ln in TEXTS[ff].split('\n') if re.search(re.escape(t), ln, re.I))
                        cf = sum(1 for ff in FILES if re.search(re.escape(t), TEXTS[ff], re.I))
                        cands.append((t, c, cl, cf))
                    elif unit == 'rows':
                        c = None
                        cands.append((t, None, None, None))
            rows.append(dict(file=f, line=i, n=n, unit=unit, lits=cands,
                             text=line[max(0, m.start()-0):m.start()+150]))

print(f"count-claims with a recomputable literal: {len(rows)}\n")
repro, stale, nosig = 0, 0, 0
for r in rows:
    for t, c, cl, cf in r['lits']:
        if c is None:
            continue
        verdict = "REPRO" if c == r['n'] else "STALE?"
        if c == r['n']:
            repro += 1
        else:
            stale += 1
        print(f"[{verdict:6s}] {r['file'].replace('LSQv2_','').replace('_SubBlock_Spec.md',''):22s}:{r['line']:<4} "
              f"claims {r['n']} {r['unit']}  token=`{t[:34]}`  actual: occ={c} lines={cl} files={cf}")
print(f"\nreproducible={repro}  non-matching={stale}")

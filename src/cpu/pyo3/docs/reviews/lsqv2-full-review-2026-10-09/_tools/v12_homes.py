#!/usr/bin/env python3
"""V12 conflict-3: Homes: pointer resolution + section-content (keyword) test.

Two DIFFERENT defects are measured separately, because the reviewers conflated them:
  (a) DANGLING  = the `Alias §N[.M][x]` pointer names a section that does not exist
                  in that file's heading map.
  (b) EMPTY-HOME= the section exists, but none of the ruling's core identifiers
                  (backticked tokens in the ruling bullet, minus filenames/§-refs/
                  bracketed flags, minus STOP-list and sub-4-char tokens) occurs in
                  that section's text span.  A content test, not a pointer test.

Definition of a section span: from its heading line to the next heading of level
<= its own.  `§N.M(x)` (e.g. Block §3.5(a)) resolves when §N.M exists AND its span
carries an `(x)` marker.
"""
import os, re, sys, json
from collections import defaultdict

DOCS = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
ADR = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md"

FILES = {
 "Block": "LSQv2_Block_Spec.md", "PSQ": "LSQv2_PhysicalStoreQueue_SubBlock_Spec.md",
 "VSQ": "LSQv2_VirtualStoreQueue_SubBlock_Spec.md",
 "StoreUnit": "LSQv2_StoreUnit_SubBlock_Spec.md",
 "StoreSetCL": "LSQv2_StoreSetCL_SubBlock_Spec.md", "StoreSet": "LSQv2_StoreSetCL_SubBlock_Spec.md",
 "MB": "LSQv2_MergeBuffer_SubBlock_Spec.md", "MergeBuffer": "LSQv2_MergeBuffer_SubBlock_Spec.md",
 "Parent": "LSQv2_LSQParentCL_SubBlock_Spec.md",
 "VectorLSQ": "LSQv2_VectorLSQ_SubBlock_Spec.md", "VecLSQ": "LSQv2_VectorLSQ_SubBlock_Spec.md",
 "LoadUnit": "LSQv2_LoadUnit_SubBlock_Spec.md",
 "LRQ": "LSQv2_LoadQueueReplay_SubBlock_Spec.md",
 "LQSupport": "LSQv2_LQSupport_SubBlock_Spec.md",
 "VLQ": "LSQv2_VirtualLoadQueue_SubBlock_Spec.md",
 "RAW": "LSQv2_LoadQueueRAW_SubBlock_Spec.md", "RAR": "LSQv2_LoadQueueRAR_SubBlock_Spec.md",
 "TB": "LSQv2_TestbenchInjection_Spec.md", "TestbenchInjection": "LSQv2_TestbenchInjection_Spec.md",
 "DTLBProbeCL": "DTLBProbeCL_SubBlock_Spec.md", "IQ": "IQ_Block_Spec.md",
 "ReadOperand": "ReadOperand_Block_Spec.md", "WriteBack": "WriteBack_Block_Spec.md",
}

HEAD = re.compile(r'^(#{2,6})\s+([0-9]+(?:\.[0-9A-Za-z]+)*)\.?\s')


def build(path):
    """return (order list of (sec_id, start, end)) + raw lines"""
    lines = open(path, encoding='utf-8').read().split('\n')
    heads = []
    for i, l in enumerate(lines):
        m = HEAD.match(l)
        if m:
            lvl = len(m.group(1))
            sec = m.group(2).rstrip('.')
            heads.append([sec, lvl, i, None])
    for k, h in enumerate(heads):
        nxt = len(lines)
        for j in range(k + 1, len(heads)):
            if heads[j][1] <= h[1]:
                nxt = heads[j][2]
                break
        h[3] = nxt
    span = defaultdict(list)
    for sec, lvl, s, e in heads:
        span[sec].append('\n'.join(lines[s:e]))
    return span, heads, lines


MAPS = {}
for alias, fn in FILES.items():
    p = os.path.join(DOCS, fn)
    if os.path.exists(p):
        span, heads, lines = build(p)
        MAPS[alias] = (span, {h[0] for h in heads}, lines)
    else:
        MAPS[alias] = ({}, set(), [])
        print(f"WARN: file missing for alias {alias}: {fn}", file=sys.stderr)


# ---- token frequency across the 15+4 files (distinctiveness) ----
ALLTXT = {}
for alias, fn in FILES.items():
    fp = os.path.join(DOCS, fn)
    if os.path.exists(fp):
        ALLTXT[alias] = open(fp, encoding='utf-8').read()

adr_lines = open(ADR, encoding='utf-8').read().split('\n')
s20 = next(i for i, l in enumerate(adr_lines) if l.startswith("### 20."))

# ---- collect Homes clauses (one per ruling bullet, §12-§19 and §20) ----
ALIASES = sorted(MAPS, key=len, reverse=True)
POINTER = re.compile(r'§+')
clause_re = re.compile(r'(?:\*\*)?Homes[^:]*:(?:\*\*)?\s*(.*)$')

clauses = []   # (adr_line_no, section_family, ruling_head, clause_text)
for i, l in enumerate(adr_lines):
    if 'Homes' not in l or 'Homes:' not in l:
        continue
    m = clause_re.search(l)
    if not m:
        continue
    fam = "S20" if i >= s20 else "S12-19"
    # ruling id: leading bold of the bullet
    rid = re.match(r'^- \*\*§(\d+(?:[a-z])?)\s+([^*—]+)', l)
    rid2 = re.match(r'^- \*\*§20(?: ([^—\n]+?))?\s*—', l)
    label = (rid.group(1) + " " + rid.group(2).strip()) if rid else (
        ("20 " + (rid2.group(1) or "(idless)")).strip() if rid2 else l[:40])
    clauses.append((i + 1, fam, label, m.group(1)))

print(f"Homes clauses found = {len(clauses)}  "
      f"(§12–§19 = {sum(1 for c in clauses if c[1]=='S12-19')}, "
      f"§20 = {sum(1 for c in clauses if c[1]=='S20')})")

# ---- expand pointers ----
SEG = re.compile(r'(?<![A-Za-z0-9])([A-Za-z][A-Za-z0-9]*)(?:_SubBlock_Spec\.md|_Block_Spec\.md)?\s*'
                 r'((?:§+[0-9][0-9A-Za-z.()]*[ \t]*/[ \t]*)*§+[0-9][0-9A-Za-z().]*)')

pointers = []   # (adr_line, fam, label, alias, sec)
for ln, fam, label, clause in clauses:
    # cut the clause at the first sentence-like continuation that is not a pointer run
    txt = clause
    for m in SEG.finditer(txt):
        alias = m.group(1)
        if alias not in MAPS:
            continue
        secs = re.split(r'\s*/\s*', m.group(2))
        for s in secs:
            s = s.replace('§', '').strip().rstrip('.')
            s = re.sub(r'[)\]]+$', '', s)
            if not s:
                continue
            pointers.append((ln, fam, label, alias, s))

print(f"expanded (file,§) pointers = {len(pointers)}")

dangling, empty_home, ok = [], [], 0
strict_empty = []
seen_pairs = set()
for ln, fam, label, alias, sec in pointers:
    span, hset, _ = MAPS[alias]
    base = re.sub(r'\(.*\)$', '', sec)
    base = re.sub(r'\(.*$', '', base)
    sub = None
    mm = re.search(r'\(\s*(\w+)\s*\)$', sec)
    if mm:
        sub = mm.group(1)
    key = (alias, base)
    ruling_line = adr_lines[ln - 1]
    ctx = ruling_line[max(0, ruling_line.find('§' + sec) - 90):ruling_line.find('§' + sec) + 90] if ruling_line.find('§' + sec) >= 0 else ''
    exists = base in hset
    if not exists:
        tag = "HISTORICAL(struck)" if re.search(r'phantom|DROPPED|struck|retired|SUPERSEDED', ctx, re.I) else "no heading"
        dangling.append((ln, fam, label, alias, sec, tag))
        continue
    if sub is not None:
        body = "\n".join(span.get(base, []))
        if not re.search(r'\(\s*' + sub + r'\s*\)', body):
            dangling.append((ln, fam, label, alias, sec, f"§{base} exists but no ({sub}) marker"))
            continue

    # ---- keyword test ----
    # use the ruling bullet body: the same ADR line (single-line bullets) plus
    # the clause-stripped prefix, and the surrounding bullet for §20 multi-line
    body_ids = set()
    for tok in re.findall(r'`([^`\n]+)`', ruling_line.split('Homes')[0]):
        t = tok.strip()
        if len(t) < 4 or '§' in t or '/' in t or t.startswith('['):
            continue
        if '(' in t:
            t = t.split('(', 1)[0].strip()
            if len(t) < 4:
                continue
        body_ids.add(t)
    # also plain CamelCase / snake legal names in the ruling text before 'Homes:'
    pre = ruling_line.split('Homes')[0]
    for t in re.findall(r'\b([a-z][a-z0-9]*_[a-z0-9_]+)\b', pre):
        if len(t) >= 4:
            body_ids.add(t)
    sec_text = "\n".join(span.get(base, []))
    hits = sorted(i for i in body_ids if i in sec_text)
    # strict: only tokens that are distinctive (present in <=4 files) count
    dist = [i for i in body_ids if sum(1 for t in ALLTXT.values() if i in t) <= 4]
    dhits = sorted(i for i in dist if i in sec_text)
    if not dhits:
        strict_empty.append((ln, fam, label, alias, sec, sorted(dist)[:6]))
    if not hits:
        empty_home.append((ln, fam, label, alias, sec, sorted(body_ids)[:8]))
    else:
        ok += 1
    seen_pairs.add((ln, alias, sec))

print()
print("=== (a) DANGLING pointers (section does not exist) ===")
print(f"count = {len(dangling)}")
for d in dangling:
    print(f"  ADR:{d[0]} [{d[1]}] {d[2][:34]:34s} -> {d[3]} §{d[4]}  ({d[5]})")
print()
print("=== (b) EXISTENT but CONTENT-EMPTY homes (keyword test) ===")
print(f"count = {len(empty_home)}   resolving-with-content = {ok}   total resolved = {len(pointers)}")
by_ruling = defaultdict(list)
for e in empty_home:
    by_ruling[(e[0], e[2])].append(f"{e[3]} §{e[4]}")
for (ln, label), lst in sorted(by_ruling.items()):
    print(f"  ADR:{ln} [{label[:40]}] -> {', '.join(sorted(set(lst)))}")

# report the A8-named four/five explicitly
print()
print("=== (b-STRICT) DISTINCTIVE-TOKEN content-empty homes (token present in <=4 files) ===")
print(f"count = {len(strict_empty)} of {len(pointers)} pointers")
_se = defaultdict(list)
for e in strict_empty:
    _se[(e[0], e[2])].append(f"{e[3]} S{e[4]}")
for (ln, label), lst in sorted(_se.items()):
    print(f"  ADR:{ln} [{label[:40]}] -> {', '.join(sorted(set(lst)))}")

print()
print("=== A8's named cases, checked individually ===")
CHECK = [(128, "VLQ", "1.1"), (128, "VLQ", "1.2"), (166, "MergeBuffer", "1.1"),
         (158, "MergeBuffer", "1.1"), (164, "RAW", "0"), (164, "RAW", "1.4"),
         (164, "RAR", "0"), (173, "VectorLSQ", "0"), (127, "VSQ", "2")]
for ln, alias, sec in CHECK:
    hit = [e for e in strict_empty if e[0] == ln and e[3] == alias and e[4] == sec]
    dd = [d for d in dangling if d[0] == ln and d[3] == alias and d[4] == sec]
    span, hset, _ = MAPS[alias]
    print(f"  ADR:{ln} {alias} §{sec}: heading_exists={sec in hset} "
          f"content_empty={bool(hit)} dangling={bool(dd)}")

json.dump({"dangling": dangling, "empty": empty_home}, open(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "v12_homes_result.json"), "w"), indent=1)

#!/usr/bin/env python3
"""Reference resolver for the 15 LSQv2 specs (read-only).

Every `§n[.m][a][(#k)]` citation and every `Alias:line` / `file.md:line` reference in
the 15 files is classified by its qualifier and resolved against the real heading /
line inventory of the target file. Fenced code blocks are excluded.

Usage: python3 refs.py            -> summary + all failures
       python3 refs.py --json     -> machine-readable dump
"""
import os, re, sys, json, collections

DOCS = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs"
BSD = os.path.join(DOCS, "block_spec_cl")
ADR = os.path.join(DOCS, "superpowers/o3_execute/adr")
XS = os.path.join(DOCS, "xiangshan")

FILES = sorted(f for f in os.listdir(BSD) if f.startswith("LSQv2_") and f.endswith(".md"))

# alias -> filename (BRIEF section 1 alias table + the names the specs actually use)
ALIAS = {}
for f in FILES:
    stem = f[len("LSQv2_"):]
    stem = stem.replace("_SubBlock_Spec.md", "").replace("_Spec.md", "")
    ALIAS[stem.lower()] = f
    ALIAS[f.lower()] = f
EXTRA = {
    'block': 'LSQv2_Block_Spec.md', 'psq': 'LSQv2_PhysicalStoreQueue_SubBlock_Spec.md',
    'vsq': 'LSQv2_VirtualStoreQueue_SubBlock_Spec.md', 'mb': 'LSQv2_MergeBuffer_SubBlock_Spec.md',
    'mergebuffer': 'LSQv2_MergeBuffer_SubBlock_Spec.md',
    'parent': 'LSQv2_LSQParentCL_SubBlock_Spec.md', 'lsqparentcl': 'LSQv2_LSQParentCL_SubBlock_Spec.md',
    'veclsq': 'LSQv2_VectorLSQ_SubBlock_Spec.md', 'vectorlsq': 'LSQv2_VectorLSQ_SubBlock_Spec.md',
    'loadunit': 'LSQv2_LoadUnit_SubBlock_Spec.md', 'lrq': 'LSQv2_LoadQueueReplay_SubBlock_Spec.md',
    'loadqueuereplay': 'LSQv2_LoadQueueReplay_SubBlock_Spec.md',
    'lqsupport': 'LSQv2_LQSupport_SubBlock_Spec.md', 'vlq': 'LSQv2_VirtualLoadQueue_SubBlock_Spec.md',
    'virtualloadqueue': 'LSQv2_VirtualLoadQueue_SubBlock_Spec.md',
    'raw': 'LSQv2_LoadQueueRAW_SubBlock_Spec.md', 'loadqueueraw': 'LSQv2_LoadQueueRAW_SubBlock_Spec.md',
    'rar': 'LSQv2_LoadQueueRAR_SubBlock_Spec.md', 'loadqueuerar': 'LSQv2_LoadQueueRAR_SubBlock_Spec.md',
    'storeset': 'LSQv2_StoreSetCL_SubBlock_Spec.md', 'storesetcl': 'LSQv2_StoreSetCL_SubBlock_Spec.md',
    'storeunit': 'LSQv2_StoreUnit_SubBlock_Spec.md',
    'tb': 'LSQv2_TestbenchInjection_Spec.md', 'tbinject': 'LSQv2_TestbenchInjection_Spec.md',
    'testbenchinjection': 'LSQv2_TestbenchInjection_Spec.md',
    'storebody': 'LSQv2_PhysicalStoreQueue_SubBlock_Spec.md',
}
ALIAS.update({k: v for k, v in EXTRA.items()})

# non-LSQ specs reachable by name
OTHER = {
    'dtlbprobecl': 'DTLBProbeCL_SubBlock_Spec.md', 'iq': 'IQ_Block_Spec.md',
    'writeback': 'WriteBack_Block_Spec.md', 'readoperand': 'ReadOperand_Block_Spec.md',
    'rename': 'Rename_Block_Spec.md', 'renamemap': 'RenameMap_Block_Spec.md',
    'dispatch': 'Dispatch_Block_Spec.md', 'iew': 'IEW_Block_Spec.md',
    'iewcontrol': 'IEWControl_Block_Spec.md', 'fupool': 'FUPool_Block_Spec.md',
    'rob': 'ROB_Block_Spec.md', 'commit': 'Commit_Block_Spec.md',
    'memdepunit': 'MemDepUnit_Block_Spec.md', 'scoreboard': 'Scoreboard_Block_Spec.md',
    'physregfile': 'PhysRegFile_Block_Spec.md', 'freelist': 'FreeList_Block_Spec.md',
    'template': '_TEMPLATE_CL_Block_Spec.md',
    'lsq_block_spec.md': 'LSQ_Block_Spec.md',
    'lqcorecl': 'LQCoreCL_SubBlock_Spec.md', 'sqstorecl': 'SQStoreCL_SubBlock_Spec.md',
    'storesetcl_v1': 'StoreSetCL_SubBlock_Spec.md',
}

FENCE = re.compile(r'^\s*(?:```|~~~)')
HEADNUM = re.compile(r'^#{2,6}\s+(\d+(?:\.\d+)?[a-z]?)\.?\s')
CIT = re.compile(r'§\s*(\d+(?:\.\d+)?[a-z]?)(?:\((\w{1,3})\))?')
LINEREF = re.compile(r'\b([A-Za-z][A-Za-z0-9_]{1,40}(?:_[A-Za-z0-9]+)?)(?:\.md)?:(\d{1,4})\b')


def strip_fences(lines):
    out, infence = [], False
    for i, l in enumerate(lines, 1):
        if FENCE.match(l):
            infence = not infence
            out.append((i, ''))
            continue
        out.append((i, '' if infence else l))
    return out


# ---- inventories ----------------------------------------------------------
sec = {}     # file -> set of section numbers ("3", "3.1", "3.1a")
lines = {}   # file -> line count
for f in FILES + sorted(set(OTHER.values())):
    p = os.path.join(BSD, f)
    if not os.path.exists(p):
        continue
    L = open(p, encoding='utf-8').read().split('\n')
    lines[f] = len(L)
    s = set()
    for l in L:
        m = HEADNUM.match(l)
        if m:
            s.add(m.group(1))
            num = m.group(1)
            while '.' in num:
                num = num.rsplit('.', 1)[0]
                s.add(num)
    sec[f] = s

# ADR 0043 section inventory
adr0043 = '0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md'
ap = os.path.join(ADR, adr0043)
ALINES = open(ap, encoding='utf-8').read().split('\n')
lines[adr0043] = len(ALINES)
asec = set()
for l in ALINES:
    m = re.match(r'^#{2,4}\s+(?:§?\s*)?(\d+[a-z]?)\b', l)
    if m:
        asec.add(m.group(1))
sec[adr0043] = asec

# XS spec inventory
xsfile = None
for cand in os.listdir(XS) if os.path.isdir(XS) else []:
    if 'lsq-spec' in cand:
        xsfile = cand
XSEC = set()
if xsfile:
    xp = os.path.join(XS, xsfile)
    XL = open(xp, encoding='utf-8').read().split('\n')
    lines[xsfile] = len(XL)
    for l in XL:
        m = re.match(r'^#{2,4}\s+(?:§?\s*)?(\d+(?:\.\d+)?)[a-z]?\b', l)
        if m:
            XSEC.add(m.group(1))
    sec[xsfile] = XSEC

QUAL = sorted([k for k in ALIAS] + [k for k in OTHER], key=len, reverse=True)
QUALRE = re.compile(r'(?:(?:the|this|its|own|a)\s+)?(' + '|'.join(re.escape(q) for q in QUAL) + r')\s*$', re.I)
ADRRE = re.compile(r'(?:ADR\s*(00\d\d)?\s*(?:\([^)]*\)\s*)?|the ADR\s*|ADR0043\s*)$')
XSRE = re.compile(r'(?:XS\s*spec\s*|XS\s*$|xiangshan[-\s]*lsq[-\s]*spec\s*|spec\s*)$', re.I)

stats = collections.Counter()
fails = []
liner_fail = []
checked_liner = 0

for f in FILES:
    raw = open(os.path.join(BSD, f), encoding='utf-8').read()
    for ln, text in strip_fences(raw.split('\n')):
        if not text:
            continue
        # ---- § citations, carrying a qualifier across "§2/§3.5" chains
        pending_target = None
        for m in CIT.finditer(text):
            before = text[max(0, m.start() - 60):m.start()]
            num = m.group(1)
            sub = m.group(2)
            # chained form: "/§3.5", ", §3.6", "–§2", " and §3"
            chained = re.search(r'(?:/|,|–|-|→|§)\s*(?:\w+\s+)?$', before)
            target = kind = None
            am = ADRRE.search(before)
            xm = XSRE.search(before)
            qm = QUALRE.search(before)
            if am and not chained:
                kind = 'adr'
                target = adr0043 if (am.group(1) in (None, '0043')) else None
                if target is None:
                    stats['adr-other-skipped'] += 1
                    continue
            elif xm and not qm and not chained:
                kind, target = 'xs', xsfile
            elif qm:
                key = qm.group(1).lower()
                target = ALIAS.get(key) or OTHER.get(key)
                kind = 'alias' if key in ALIAS else 'other-spec'
            elif chained and pending_target:
                target, kind = pending_target, 'chained'
            else:
                target, kind = f, 'local'
            pending_target = target
            if target is None:
                stats['unresolvable-qualifier'] += 1
                fails.append(dict(file=f, line=ln, num=num, sub=sub, kind='unknown-target',
                                  ctx=before[-45:] + '§' + num, raw=text[:0]))
                continue
            stats[f'cit-{kind}'] += 1
            inv = sec.get(target)
            if inv is None:
                stats['missing-file'] += 1
                fails.append(dict(file=f, line=ln, num=num, kind='missing-file', target=target))
                continue
            base = num
            if sub:
                # "§3.5(a)" -> heading may be 3.5 or 3.5a
                okcands = {base, base + 'a', base + sub}
            else:
                okcands = {base}
            if not (okcands & inv):
                stats['FAIL'] += 1
                fails.append(dict(file=f, line=ln, num=num, sub=sub, kind='no-such-section',
                                  target=target, tk=target, ctx=(before[-50:] + '§' + num)))
            else:
                stats['ok'] += 1
        # ---- file:line references
        for m in LINEREF.finditer(text):
            nm, num = m.group(1), int(m.group(2))
            t = ALIAS.get(nm.lower()) or OTHER.get(nm.lower())
            if t is None:
                cand = nm + '.md'
                t = cand if cand in lines else None
            if t is None:
                continue
            checked_liner += 1
            if num > lines[t]:
                stats['LINEREF-FAIL'] += 1
                liner_fail.append(dict(file=f, line=ln, ref=f"{nm}:{num}", target=t,
                                       size=lines[t]))
            else:
                stats['LINEREF-OK'] += 1

print("=== INVENTORY ===")
print("ADR 0043 sections found:", sorted(asec, key=lambda x: (len(x), x)), "| file lines:", lines[adr0043])
print("XS spec file:", xsfile, "| sections:", len(XSEC))
print()
for k in sorted(stats):
    print(f"{k:24s} {stats[k]}")
print()
print("=== SECTION-CITATION FAILURES ===")
for x in fails:
    print(f"  {x['file']}:{x['line']}  cited §{x.get('num')}{('(' + x['sub']) if x.get('sub') else ''} "
          f"-> {x.get('target', x.get('kind'))}   ...{x.get('ctx','')[-90:]}")
print(f"\n=== file:line FAILURES (checked {checked_liner}) ===")
for x in liner_fail:
    print(f"  {x['file']}:{x['line']}  {x['ref']}  (target {x['target']} has {x['size']} lines)")
if '--json' in sys.argv:
    json.dump(dict(stats=dict(stats), fails=fails, liner=liner_fail),
              open('/tmp/refs.json', 'w'), indent=1)

#!/usr/bin/env python3
"""Reference resolver v2 — strict qualifier adjacency, per-confidence classes.

Classes:
  ALIAS  "<alias|file> §N[.m]"      -> resolved ONLY in the named file      (high conf)
  ADR    "ADR [0043] §N"            -> resolved in ADR 0043's section list   (high conf)
  XS     "XS [spec] §N[.m]"         -> resolved in xiangshan-lsq-spec.md     (high conf)
  BARE   no qualifier               -> resolved in local file, else Block    (lenient;
                                      a BARE hit that only lands in Block is an
                                      AMBIGUOUS cross-file citation, counted)
  CHAIN  immediately follows another § of the same target ("/§3.5", ", §3.6")
"""
import os, re, sys, json, collections

DOCS = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs"
BSD = os.path.join(DOCS, "block_spec_cl")
ADRDIR = os.path.join(DOCS, "superpowers/o3_execute/adr")
XSDIR = os.path.join(DOCS, "xiangshan")

FILES = sorted(f for f in os.listdir(BSD) if f.startswith("LSQv2_") and f.endswith(".md"))
FENCE = re.compile(r'^\s*(?:```|~~~)')
HEADNUM = re.compile(r'^#{2,6}\s+(\d+(?:\.\d+)?[a-z]?)\.?\s')
CIT = re.compile(r'§\s*(\d+(?:\.\d+)?[a-z]?)(?:\((\w{1,3})\))?')
LINEREF = re.compile(r'(?<![\w/])((?:LSQv2_)?[A-Za-z][A-Za-z0-9_]{1,40}?)(?:\.md)?:(\d{1,4})\b')

ALIAS = {}
for f in FILES:
    stem = f[len("LSQv2_"):].replace("_SubBlock_Spec.md", "").replace("_Spec.md", "")
    ALIAS[stem.lower()] = f
    ALIAS[f.lower()] = f
ALIAS.update({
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
})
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
    'lqcorecl': 'LQCoreCL_SubBlock_Spec.md', 'sqstorecl': 'SQStoreCL_SubBlock_Spec.md',
}


def inv_of(path):
    L = open(path, encoding='utf-8').read().split('\n')
    s = set()
    for l in L:
        m = HEADNUM.match(l)
        if m:
            n = m.group(1)
            s.add(n)
            while '.' in n:
                n = n.rsplit('.', 1)[0]
                s.add(n)
            # "### 1.1 CalleeIfcCL" also legitimises "§1"
    return s, len(L)


SEC, NL = {}, {}
for f in FILES + sorted(set(OTHER.values())):
    p = os.path.join(BSD, f)
    if os.path.exists(p):
        SEC[f], NL[f] = inv_of(p)
ADR43 = '0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md'
SEC[ADR43], NL[ADR43] = inv_of(os.path.join(ADRDIR, ADR43))
XSFILE = next((c for c in os.listdir(XSDIR) if 'lsq-spec' in c), None)
if XSFILE:
    SEC[XSFILE], NL[XSFILE] = inv_of(os.path.join(XSDIR, XSFILE))

QUAL = sorted(list(ALIAS) + list(OTHER), key=len, reverse=True)
# strict adjacency: only spaces / 's / "the " / "of " between qualifier and §
QRE = re.compile(r'(?:(?:the|this|its|own|a|of)\s+)?(' + '|'.join(re.escape(q) for q in QUAL) + r')(?:\([\w]+\))?\s*$', re.I)
ADRR = re.compile(r'(?:ADR\s*(00\d\d)?\s*|(?:^|[ >,(])ADR\s*)$')
ADRR2 = re.compile(r'ADR\s*(00\d\d)?\s*$')
XSR = re.compile(r'(?:XS\s*spec|XS)\s*$')
CHAINR = re.compile(r'[/,;→–\-]§?\s*$|§\s*$')


def resolves(num, sub, target):
    inv = SEC.get(target)
    if inv is None:
        return False
    cands = {num}
    if sub:
        cands |= {num, num + 'a', num + '(' + sub + ')', num + sub}
    for c in list(cands):
        if c in inv:
            return True
    # "§3.5(a)" may be written as heading "3.5" with (a) as a list item
    base = num.rstrip('abcdefghijklmnopqrstuvwxyz')
    if base != num and base in inv:
        return True
    return False


stats = collections.Counter()
fails = collections.defaultdict(list)
ambig = []
n_liner = 0
liner_bad = []

for f in FILES:
    text = open(os.path.join(BSD, f), encoding='utf-8').read()
    prev_target = None
    for ln, line in enumerate(text.split('\n'), 1):
        if FENCE.match(line):
            prev_target = None
            continue
        for m in CIT.finditer(line):
            num, sub = m.group(1), m.group(2)
            before = line[:m.start()]
            kind = target = None
            qm = QRE.search(before)
            xm = XSR.search(before.rstrip())
            am = ADRR2.search(before.rstrip())
            chained = bool(CHAINR.search(before))
            if am:
                kind, target = 'ADR', ADR43 if am.group(1) in (None, '0043') else 'ADR-other'
            elif xm and not qm:
                kind, target = 'XS', XSFILE
            elif qm:
                k = qm.group(1).lower()
                kind = 'ALIAS' if k in ALIAS else 'OTHERSPEC'
                target = ALIAS.get(k) or OTHER.get(k)
            elif chained and prev_target:
                kind, target = 'CHAIN', prev_target
            else:
                kind, target = 'BARE', f
            stats[kind] += 1
            if target == 'ADR-other':
                stats['ADR-non0043-skipped'] += 1
                prev_target = None
                continue
            if resolves(num, sub, target):
                stats[kind + '-ok'] += 1
                prev_target = target
                continue
            if kind in ('ALIAS', 'OTHERSPEC', 'ADR', 'XS'):
                stats['HARDFAIL'] += 1
                fails[kind].append((f, ln, num, sub, target, before[-70:]))
                prev_target = target
                continue
            if kind == 'BARE' and resolves(num, sub, 'LSQv2_Block_Spec.md') and f != 'LSQv2_Block_Spec.md':
                stats['AMBIG-bare-resolves-in-Block-only'] += 1
                ambig.append((f, ln, num, before[-60:]))
                prev_target = 'LSQv2_Block_Spec.md'
                continue
            if kind in ('BARE', 'CHAIN'):
                if resolves(num, sub, ADR43) and re.search(r'ADR|plan[- ]?set|plan|R\d|G-\d|g-\d|M\d', before[-60:]):
                    stats['bare-resolves-in-ADR-contextual'] += 1
                    prev_target = ADR43
                    continue
                if resolves(num, sub, 'LSQv2_Block_Spec.md'):
                    stats['bare-Block-only'] += 1
                    prev_target = 'LSQv2_Block_Spec.md'
                else:
                    stats['SOFTFAIL'] += 1
                    fails[kind].append((f, ln, num, sub, target, before[-70:]))
                    prev_target = target
        # ---- file:line refs
        for m in LINEREF.finditer(line):
            nm, num = m.group(1), int(m.group(2))
            t = ALIAS.get(nm.lower()) or OTHER.get(nm.lower())
            if t is None and (nm + '.md') in NL:
                t = nm + '.md'
            if t is None:
                continue
            n_liner += 1
            if num > NL[t]:
                liner_bad.append((f, ln, f"{nm}:{num}", t, NL[t]))

print("=== inventories ===")
print(f"ADR 0043 sections: {sorted(SEC[ADR43], key=lambda x:(len(x),x))}  lines={NL[ADR43]}")
print(f"XS spec {XSFILE}: {len(SEC.get(XSFILE,()))} sections lines={NL.get(XSFILE)}")
print(f"Block sections: {sorted(SEC['LSQv2_Block_Spec.md'], key=lambda x:(len(x),x))}")
print()
for k in sorted(stats):
    print(f"{k:36s} {stats[k]}")
print(f"\ntotal § citations scanned = {sum(stats[k] for k in ('ALIAS','OTHERSPEC','ADR','XS','BARE','CHAIN','ADR-non0043-skipped'))}")
print(f"file:line refs resolved = {n_liner}; out-of-range = {len(liner_bad)}")
print("\n######## HARD FAILURES (explicit qualifier, target lacks the section) ########")
for kind in ('ALIAS', 'OTHERSPEC', 'ADR', 'XS'):
    for f, ln, num, sub, t, ctx in fails[kind]:
        print(f"  [{kind}] {f}:{ln}  §{num}{'('+sub+')' if sub else ''} -> {t}  ctx: …{ctx}")
print("\n######## SOFT FAILURES (bare/chain, resolve in neither local nor Block) ########")
for kind in ('BARE', 'CHAIN'):
    for f, ln, num, sub, t, ctx in fails[kind][:80]:
        print(f"  [{kind}] {f}:{ln}  §{num}{'('+sub+')' if sub else ''}  ctx: …{ctx}")
    if len(fails[kind]) > 80:
        print(f"  … (+{len(fails[kind])-80} more {kind})")
print("\n######## file:line OUT OF RANGE ########")
for x in liner_bad:
    print(f"  {x[0]}:{x[1]}  ref {x[2]}  target {x[3]} has {x[4]} lines")
json.dump(dict(stats=dict(stats), hard={k: v for k, v in fails.items()},
               ambig=ambig, liner=liner_bad), open('/tmp/refs2.json', 'w'), indent=1)

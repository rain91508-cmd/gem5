#!/usr/bin/env python3
"""V12: targeted verification of A8 F-05 (content-empty homes) and A10 F-09 (Homes over-reach),
using each reviewer's OWN stated keyword, against the exact named section span."""
import os, re
DOCS = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
F = {"Block":"LSQv2_Block_Spec.md","PSQ":"LSQv2_PhysicalStoreQueue_SubBlock_Spec.md",
 "VSQ":"LSQv2_VirtualStoreQueue_SubBlock_Spec.md","StoreUnit":"LSQv2_StoreUnit_SubBlock_Spec.md",
 "StoreSetCL":"LSQv2_StoreSetCL_SubBlock_Spec.md","MergeBuffer":"LSQv2_MergeBuffer_SubBlock_Spec.md",
 "Parent":"LSQv2_LSQParentCL_SubBlock_Spec.md","VectorLSQ":"LSQv2_VectorLSQ_SubBlock_Spec.md",
 "LoadUnit":"LSQv2_LoadUnit_SubBlock_Spec.md","LRQ":"LSQv2_LoadQueueReplay_SubBlock_Spec.md",
 "LQSupport":"LSQv2_LQSupport_SubBlock_Spec.md","VLQ":"LSQv2_VirtualLoadQueue_SubBlock_Spec.md",
 "RAW":"LSQv2_LoadQueueRAW_SubBlock_Spec.md","RAR":"LSQv2_LoadQueueRAR_SubBlock_Spec.md",
 "TB":"LSQv2_TestbenchInjection_Spec.md","TestbenchInjection":"LSQv2_TestbenchInjection_Spec.md",
 "StoreSet":"LSQv2_StoreSetCL_SubBlock_Spec.md"}
HEAD = re.compile(r'^(#{2,6})\s+([0-9]+(?:\.[0-9A-Za-z]+)*)\.?\s')
_cache = {}


def parse(path):
    if path in _cache:
        return _cache[path]
    lines = open(path, encoding='utf-8').read().split('\n')
    heads = []
    for i, l in enumerate(lines):
        m = HEAD.match(l)
        if m:
            heads.append((m.group(2).rstrip('.'), len(m.group(1)), i))
    span = {}
    for k, (sec, lvl, st) in enumerate(heads):
        en = len(lines)
        for j in range(k + 1, len(heads)):
            if heads[j][1] <= lvl:
                en = heads[j][2]; break
        span.setdefault(sec, '')
        span[sec] += '\n'.join(lines[st:en]) + '\n'
    _cache[path] = (span, set(span), lines)
    return _cache[path]


def check(tag, alias, sec, terms, whole_file_too=True):
    span, hset, lines = parse(os.path.join(DOCS, F[alias]))
    text = span.get(sec, '')
    per = {t: (t in text) for t in terms}
    allfile = '\n'.join(lines)
    filehit = {t: allfile.count(t) for t in terms}
    empty = not any(per.values())
    print(f"[{tag}] {alias} §{sec}: heading={sec in hset} span_len={len(text)} "
          f"SECTION_EMPTY={empty}  in-section={per}  file-wide counts={filehit}")
    return empty, sec in hset


print("### A8 F-05 — her five named rulings, her own keywords ###")
A8 = [
 ("A8/§12R2", "VLQ", "1.1", ["credit", "free_credits", "PSQCredits"]),
 ("A8/§12R2", "VLQ", "1.2", ["credit", "free_credits", "PSQCredits"]),
 ("A8/§14R3A", "MergeBuffer", "1.1", ["generation_alloc", "lrq_entry_id"]),
 ("A8/§14G12", "MergeBuffer", "1.1", ["ss_dep", "pending table", "Q-5"]),
 ("A8/§14R4A", "RAW", "0", ["alias", "ring-distance", "VSQSize/2"]),
 ("A8/§14R4A", "RAW", "1.4", ["alias", "ring-distance", "VSQSize/2"]),
 ("A8/§14R4A", "RAR", "0", ["alias", "ring-distance", "VSQSize/2"]),
 ("A8/§15R4", "VectorLSQ", "0", ["R4", "cross-line"]),
 ("A8/F-08", "VSQ", "2", ["sq_snap"]),
]
a8_empty = 0
for t in A8:
    e, h = check(*t)
    a8_empty += 1 if e and h else 0
print(f"--> A8 content-empty (ruling,pointer) pairs confirmed = {a8_empty} of {len(A8)}")

print()
print("### A10 F-09 — its named over-reach sites, its own keywords ###")
A10 = [
 ("A10/ORBSize", "Block", "2.3", ["ORBSize"]),
 ("A10/set_executed", "Block", "3.6", ["set_executed"]),
 ("A10/fault-Block3", "Block", "3", ["entries[i].fault", "fault"]),
 ("A10/LRQsched-Block8", "Block", "8", ["scheduled"]),
 ("A10/LRQsched-RAR0", "RAR", "0", ["scheduled"]),
 ("A10/LRQsched-RAR6", "RAR", "6", ["scheduled"]),
 ("A10/xlate_epoch-Parent3", "Parent", "3", ["xlate_epoch"]),
 ("A10/mdp_wakeup-Block2", "Block", "2", ["mdp_wakeup"]),
 ("A10/mdp_wakeup-Block3", "Block", "3", ["mdp_wakeup"]),
 ("A10/sta_done-RAW1", "RAW", "1", ["sta_done"]),
 ("A10/sta_done-StoreSet8", "StoreSetCL", "8", ["sta_done"]),
 ("A10/uop_drained-LRQ0", "LRQ", "0", ["uop_drained"]),
 ("A10/uop_drained-LRQ6", "LRQ", "6", ["uop_drained"]),
]
a10_empty = 0
for t in A10:
    e, h = check(*t)
    a10_empty += 1 if e and h else 0
print(f"--> A10 over-reach sites confirmed = {a10_empty} of {len(A10)}")

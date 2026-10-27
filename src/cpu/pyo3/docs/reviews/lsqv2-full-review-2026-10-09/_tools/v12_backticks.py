#!/usr/bin/env python3
"""V12: backtick balance + inline-code-span pipe audit across the 15 LSQv2 specs.
Answers (a) does every line have an even number of backticks, (b) are there real
backtick defects at the two rows A12 called 'malformed'."""
import os, re
BASE = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
ALIAS = {"LSQv2_Block_Spec.md":"Block","LSQv2_PhysicalStoreQueue_SubBlock_Spec.md":"PSQ",
 "LSQv2_VirtualStoreQueue_SubBlock_Spec.md":"VSQ","LSQv2_StoreUnit_SubBlock_Spec.md":"StoreUnit",
 "LSQv2_StoreSetCL_SubBlock_Spec.md":"StoreSet","LSQv2_MergeBuffer_SubBlock_Spec.md":"MB",
 "LSQv2_LSQParentCL_SubBlock_Spec.md":"Parent","LSQv2_VectorLSQ_SubBlock_Spec.md":"VectorLSQ",
 "LSQv2_LoadUnit_SubBlock_Spec.md":"LoadUnit","LSQv2_LoadQueueReplay_SubBlock_Spec.md":"LRQ",
 "LSQv2_LQSupport_SubBlock_Spec.md":"LQSupport","LSQv2_VirtualLoadQueue_SubBlock_Spec.md":"VLQ",
 "LSQv2_LoadQueueRAW_SubBlock_Spec.md":"RAW","LSQv2_LoadQueueRAR_SubBlock_Spec.md":"RAR",
 "LSQv2_TestbenchInjection_Spec.md":"TBInject"}
odd = []
for fn, alias in ALIAS.items():
    infence = False
    for i, l in enumerate(open(os.path.join(BASE, fn), encoding='utf-8').read().split('\n'), 1):
        st = l.lstrip()
        if st.startswith('```'):
            infence = not infence; continue
        if infence:
            continue
        n = l.count('`')
        if n % 2:
            odd.append((alias, i, n))
print("lines with ODD backtick count (outside fenced blocks):", len(odd))
for a, i, n in odd:
    print(f"  {a}:{i}  backticks={n}")
# specifically the two disputed rows
print()
for a, i in (("Parent", 266), ("VSQ", 40)):
    pass

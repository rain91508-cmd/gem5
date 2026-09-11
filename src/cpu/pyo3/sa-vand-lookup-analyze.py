#!/usr/bin/env python3
"""Analyze the gshare LK/TR probe stream.

Question: does a BTB-miss / no-lookup branch ever get LOOKED UP (=> it is in
the BTB and was predicted), and does the direction counter saturate?

Usage: python3 sa-vand-lookup-analyze.py [/tmp/vand_lookup.txt]
"""
import re
import sys
from collections import Counter, defaultdict

PATH = sys.argv[1] if len(sys.argv) > 1 else "/tmp/vand_lookup.txt"

LK = re.compile(
    r"^LK pc=(0x[0-9a-f]+) ghr=(0x[0-9a-f]+) idx=(\d+) cnt=(\d+) taken=(\d)"
)
TR = re.compile(
    r"^TR pc=(0x[0-9a-f]+) bb=(-?\d+) ghr=(0x[0-9a-f]+) idx=(\d+) cnt=(\d+) "
    r"taken=(\d) sq=(\d) node_after=(\d)"
)

lk_by_pc = defaultdict(list)
tr_by_pc = defaultdict(list)
n_lk = n_tr = 0
tr_sq = Counter()

for ln in open(PATH):
    m = LK.match(ln)
    if m:
        pc, ghr, idx, cnt, taken = m.groups()
        lk_by_pc[pc].append((int(ghr, 16), int(idx), int(cnt), int(taken)))
        n_lk += 1
        continue
    m = TR.match(ln)
    if m:
        pc, bb, ghr, idx, cnt, taken, sq, after = m.groups()
        tr_by_pc[pc].append(
            (int(bb), int(ghr, 16), int(idx), int(cnt), int(taken), int(sq), int(after))
        )
        n_tr += 1
        tr_sq[int(sq)] += 1

print("=== totals ===")
print(f"LK (predict-time lookups) = {n_lk}")
print(f"TR (counter trains)       = {n_tr}   by sq: {dict(tr_sq)}")
print(f"distinct PCs: LK={len(lk_by_pc)}  TR={len(tr_by_pc)}")

tr_only = sorted(set(tr_by_pc) - set(lk_by_pc), key=lambda p: -len(tr_by_pc[p]))
lk_only = sorted(set(lk_by_pc) - set(tr_by_pc), key=lambda p: -len(lk_by_pc[p]))
print(f"PCs TRAINED but never LOOKED UP : {len(tr_only)}")
print(f"PCs LOOKED UP but never TRAINED : {len(lk_only)}")

print()
print("=== top 15 PCs by TR (train) count ===")
print(f"{'pc':>14} {'TR':>5} {'LK':>5} {'TRsq1':>6} {'LKghrs':>7} {'TRghrs':>7} "
      f"{'idxMatch%':>9} {'maxCntSeen':>10}")
top = sorted(tr_by_pc, key=lambda p: -len(tr_by_pc[p]))[:15]
for pc in top:
    trs = tr_by_pc[pc]
    lks = lk_by_pc.get(pc, [])
    sq1 = sum(1 for t in trs if t[5] == 1)
    tr_ghr = {t[1] for t in trs}
    lk_ghr = {l[0] for l in lks}
    tr_idx = {t[2] for t in trs}
    lk_idx = {l[1] for l in lks}
    inter = len(tr_idx & lk_idx)
    pct = (100.0 * inter / len(tr_idx)) if tr_idx else float("nan")
    maxcnt = max([t[6] for t in trs] + [l[2] for l in lks] + [0])
    print(f"{pc:>14} {len(trs):>5} {len(lks):>5} {sq1:>6} {len(tr_ghr):>7} "
          f"{len(tr_ghr):>7} {pct:>8.0f}% {maxcnt:>10}")

print()
print("=== saturation check on the top PC ===")
if top:
    pc = top[0]
    trs = tr_by_pc[pc]
    lks = lk_by_pc.get(pc, [])
    print(f"pc={pc}  TR={len(trs)}  LK={len(lks)}")
    print("  first 8 TR :", [(t[2], t[3], t[4], t[5], t[6]) for t in trs[:8]],
          "  (bb, ghr, idx, cnt_before, taken, sq, cnt_after)")
    print("  first 8 LK :", lks[:8], "  (ghr, idx, cnt, taken)")
    print("  distinct TR idx :", sorted({t[2] for t in trs})[:12])
    print("  distinct LK idx :", sorted({l[1] for l in lks})[:12])

print()
print("=== how often does a TRAIN index ever appear as a LOOKUP index (same PC) ===")
tot_tr_idx = tot_hit = 0
for pc, trs in tr_by_pc.items():
    lk_idx = {l[1] for l in lk_by_pc.get(pc, [])}
    for t in trs:
        tot_tr_idx += 1
        if t[2] in lk_idx:
            tot_hit += 1
print(f"train events whose (pc, idx) is ALSO a lookup (pc, idx): "
      f"{tot_hit}/{tot_tr_idx} = {100.0*tot_hit/max(tot_tr_idx,1):.1f}%")

print()
print("=== counter-value distribution seen at LOOKUP (0..3) ===")
print(Counter(l[2] for lks in lk_by_pc.values() for l in lks))

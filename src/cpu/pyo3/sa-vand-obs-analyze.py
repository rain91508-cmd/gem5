#!/usr/bin/env python3
"""Analyze /tmp/vand_obs.txt produced by sa-vand-obs.py.

Decides plan-set S8.2 route:
  route 1 (stale/broken row chain) if eq=0 conditional inherits a reused/owned
    row (prealloc_target != True) or its gshare slot is NOT the one the
    preceding conditional allocated (chainok == 0).
  route 2 (fresh row, predicted-bit payload) if eq=0 conditional inherits a
    fresh prealloc_target row with chainok == 1.
"""
import sys

path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/vand_obs.txt"

total = 0
eq1 = eq0 = 0
by_u = {"0": [0, 0], "1": [0, 0]}  # u -> [eq1, eq0]
# conditional eq=0 breakdown
cond_eq0 = {"pre_true_chainok1": 0, "pre_true_chainok0": 0,
            "pre_false_chainok1": 0, "pre_false_chainok0": 0,
            "pre_none": 0}
sig_onebit = 0  # ghr == (ckghr<<1)|1 with ckghr>=0
sig_other = 0
# for fresh rows that are eq=0, does the signature match (B)?
fresh_eq0_onebit = 0
fresh_eq0_other = 0
# generic: among all eq=0 (any), signature
all_eq0_onebit = 0
all_eq0_other = 0

with open(path) as f:
    for line in f:
        if not line.startswith("OBS "):
            continue
        try:
            d = {}
            for tok in line[4:].split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    d[k] = v
            u = d["u"]
            eq = int(d["eq"])
            ck = int(d["ck"])
            ckghr = int(d["ckghr"], 16)
            ghr = int(d["ghr"], 16)
            pre = d["pre"]
            chainok = int(d["chainok"])
        except Exception:
            continue
        total += 1
        if eq == 1:
            eq1 += 1
        else:
            eq0 += 1
        by_u[u][1 if eq == 1 else 0] += 1
        if u == "0" and eq == 0:
            if pre == "True" and chainok == 1:
                cond_eq0["pre_true_chainok1"] += 1
            elif pre == "True" and chainok == 0:
                cond_eq0["pre_true_chainok0"] += 1
            elif pre == "False" and chainok == 1:
                cond_eq0["pre_false_chainok1"] += 1
            elif pre == "False" and chainok == 0:
                cond_eq0["pre_false_chainok0"] += 1
            else:
                cond_eq0["pre_none"] += 1
        if eq == 0:
            if ckghr >= 0 and ghr == ((ckghr << 1) | 1) & 0xfffff:
                all_eq0_onebit += 1
                if u == "0" and pre == "True":
                    fresh_eq0_onebit += 1
                elif u == "0":
                    fresh_eq0_other += 1
            else:
                all_eq0_other += 1

print("total OBS records:", total)
print("eq=1: %d (%.1f%%)  eq=0: %d" % (eq1, 100.0 * eq1 / max(1, total), eq0))
for u, (e1, e0) in by_u.items():
    lab = "uncond" if u == "1" else "cond"
    t = e1 + e0
    print("  %s: eq=1 %d (%.1f%%)  eq=0 %d" % (lab, e1, 100.0 * e1 / max(1, t), e0))
print("conditional eq=0 breakdown (route decision):")
for k, v in cond_eq0.items():
    print("  %s: %d" % (k, v))
print("eq=0 signature ghr==(ckghr<<1)|1:")
print("  all eq=0: onebit=%d other=%d" % (all_eq0_onebit, all_eq0_other))
print("  fresh(pre=True) cond eq=0 onebit=%d" % fresh_eq0_onebit)

# Decision
pre_true = cond_eq0["pre_true_chainok1"] + cond_eq0["pre_true_chainok0"]
pre_false = cond_eq0["pre_false_chainok1"] + cond_eq0["pre_false_chainok0"]
print("\nDECISION INPUT: conditional eq=0 with fresh prealloc_target row =",
      pre_true, "; with reused/owned (pre=False/None) =", pre_false)

#!/usr/bin/env python3
"""V12 conflict-4: independent recomputation of homes_dependent_census internals.
Imports the shipped tool read-only (no edit) and re-derives the disputed numbers.
"""
import importlib.util, sys, re, os
from pathlib import Path

TOOL = Path("/home/chenpeng/gem5_workspace2/src/cpu/pyo3/tools/diag/homes_dependent_census.py")
spec = importlib.util.spec_from_file_location("hdc", TOOL)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

adr_text = m.read(m.ADR)
rulings = m.parse_rulings(adr_text)
files = m.spec_files()
contents = {p: m.read(p) for p in files}
print(f"rulings parsed = {len(rulings)}   spec files = {len(files)}")

# --- Homes: clause census over the whole ADR (conflict-4 item '45 of 98') ---
lines = adr_text.splitlines()
homes_lines = [(i + 1, l) for i, l in enumerate(lines) if 'Homes:' in l]
print(f"ADR lines containing 'Homes:' = {len(homes_lines)}")
# §20 starts at the '### 20.' heading
s20 = next(i + 1 for i, l in enumerate(lines) if l.startswith("### 20."))
cons = next(i + 1 for i, l in enumerate(lines) if l.startswith("## Consequences") or l.startswith("## consequences"))
before = sum(1 for i, _ in homes_lines if i < s20)
in20 = sum(1 for i, _ in homes_lines if s20 <= i < cons)
after = sum(1 for i, _ in homes_lines if i >= cons)
print(f"Homes: lines before §20 (i.e. §1-§19) = {before}; in §20 = {in20}; after §20 = {after}")
print(f"parsed §20 rulings that carry a non-empty homes string = "
      f"{sum(1 for r in rulings if r['homes'].strip())} of {len(rulings)}")

# --- identifier extraction: total vs ambient-dropped ---
tot = amb = 0
per = []
for r in rulings:
    ids = m.identifiers(r["body"])
    n_amb = 0
    core = []
    for ident in ids:
        n = sum(1 for t in contents.values() if ident in t)
        if n >= m.AMBIENT:
            n_amb += 1
        else:
            core.append(ident)
    tot += len(ids); amb += n_amb
    per.append((r["id"], len(ids), len(core)))
print(f"identifiers extracted (deduped per ruling) = {tot}; dropped as ambient = {amb} "
      f"({100*amb/tot:.0f}%); core remaining = {tot-amb}")

vac = [p for p in per if p[2] <= 1]
print(f"rulings with <=1 core identifier (vacuous) = {len(vac)}")
for p in vac:
    print(f"   {p[0]}  raw_ids={p[1]} core={p[2]}")

# --- M4 identifier set: is field_idx ever extracted? ---
for r in rulings:
    if r["id"] == "M4":
        ids = m.identifiers(r["body"])
        print(f"M4 ids = {ids}")
        print(f"M4 'field_idx' in ids? {'field_idx' in ids}   'chunk_idx' in ids? {'chunk_idx' in ids}")
        print("M4 body backticked tokens containing '(' :",
              [t for t in re.findall(r'`([^`\n]+)`', r["body"]) if '(' in t][:6])

# --- AMBIENT filter OFF: full unlisted-pair recompute using shipped logic ---
def run(ambient_off):
    pairs, ruul = 0, 0
    detail = {}
    for r in rulings:
        ids = m.identifiers(r["body"])
        listed = m.listed_files(r["homes"])
        if not r["homes"].strip():
            continue
        core = []
        for ident in ids:
            n = sum(1 for t in contents.values() if ident in t)
            if ambient_off or n < m.AMBIENT:
                core.append(ident)
        byfile = {}
        for ident in core:
            for path, text in contents.items():
                stem = path.name.rsplit(".md", 1)[0]
                if any(stem == s or stem.startswith(s + "_") or
                       (stem.startswith(s) and stem[len(s):len(s) + 1] in ("_", "")) for s in listed):
                    continue
                if ident in text and m.states_rule(text, ident):
                    byfile.setdefault(path.name, set()).add(ident)
        mech = {f: v for f, v in byfile.items() if not any(f.startswith(s) for s in m.TEST_SITES)}
        if mech:
            ruul += 1
            pairs += len(mech)
            detail[r["id"]] = mech
    return ruul, pairs, detail

for off in (False, True):
    ruul, pairs, detail = run(off)
    print(f"AMBIENT {'OFF' if off else 'ON (shipped)'}: rulings with unlisted dependents={ruul}  (ruling,file) pairs={pairs}")
    if off:
        m4 = detail.get("M4")
        print("   M4 detail:", {k: sorted(v) for k, v in m4.items()} if m4 else "none")

# --- disclaimer-counts-as-coverage (F-04) ---
DISC = re.compile(r"NOT\s+(?:be\s+)?dependents?|not[- ]a[- ]dependent", re.IGNORECASE)
n_disc = 0
rows = []
for r in rulings:
    if DISC.search(r["body"]) and "Homes" in r["body"]:
        n_disc += 1
        rows.append(r["id"])
print(f"rulings whose body contains a 'NOT a dependent' style disclaimer = {n_disc}: {rows}")
for r in rulings:
    if r["id"] == "G-22":
        print("G-22 homes string:\n  ", r["homes"][:700])
        print("G-22 listed files:", sorted(m.listed_files(r["homes"])))

#!/usr/bin/env python3
"""GATE 3 — the unlisted-dependent search (ADR 0043 §20 closing note, §4.5).

Why this exists
---------------
§20 rules that a ruling is delivered as a *per-ruling checklist* — "each ruling in
this ADR names the files it must appear in" — and verified by two gates:

  (i)  a live-open-flag census keyed on semantic status
  (ii) the W-row seam matrix (producer -> consumer: row exists, payload agrees)

Both validate the **specs**, never the **checklist**. So a ruling with no
`Homes:` clause, or one whose clause points at the wrong section, is invisible to
both — and a *dependent* the ruling never listed is invisible to both as well.
Three separate review generations found exactly that failure: the edit lands
where the ruling was *named*, not where it was *referenced*, and the referencing
site is frequently the **producer**.

This gate closes that blind spot by inverting the direction: instead of asking
"is each listed home correct?", it asks **"which files touch this ruling's
identifiers but are NOT listed?"**

  ruling -> identifiers -> every file that mentions them -> verdict per file

`Homes:` is a FLOOR, never a CEILING.

Usage
-----
    python3 tools/diag/homes_dependent_census.py            # report, exit 1 if any
    python3 tools/diag/homes_dependent_census.py --json     # machine-readable
    python3 tools/diag/homes_dependent_census.py --ruling G-18

Exit status: 0 = every dependent is listed (or the identifier is section-scoped),
             1 = at least one unlisted dependent, 2 = could not read the inputs.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# --- layout -----------------------------------------------------------------
REPO = Path(__file__).resolve().parents[5]                              # .../gem5_workspace2
DOCS = REPO / "src" / "cpu" / "pyo3" / "docs"
ADR = DOCS / "superpowers" / "o3_execute" / "adr" / "0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md"
SPECS = DOCS / "block_spec_cl"

# Files a §20 ruling can land in. The 15 LSQv2 specs plus the four external
# blocks the rulings route obligations to (ADR §10 C-10, §20 G-5/G-7/G-8/G-17).
TARGET_GLOBS = ("LSQv2_*.md", "DTLBProbeCL_SubBlock_Spec.md", "IQ_Block_Spec.md",
                "ReadOperand_Block_Spec.md", "WriteBack_Block_Spec.md")

# How a `Homes:` clause names a file. Longest-key-first so "LoadQueueRAW" wins
# over "RAW", "StoreSetCL" over "StoreSet", "VectorLSQ" over "VSQ".
ALIASES: list[tuple[str, str]] = [
    ("LSQParentCL", "LSQv2_LSQParentCL"), ("PhysicalStoreQueue", "LSQv2_PhysicalStoreQueue"),
    ("VirtualStoreQueue", "LSQv2_VirtualStoreQueue"), ("VirtualLoadQueue", "LSQv2_VirtualLoadQueue"),
    ("LoadQueueReplay", "LSQv2_LoadQueueReplay"), ("LoadQueueRAW", "LSQv2_LoadQueueRAW"),
    ("LoadQueueRAR", "LSQv2_LoadQueueRAR"), ("TestbenchInjection", "LSQv2_TestbenchInjection"),
    ("MergeBuffer", "LSQv2_MergeBuffer"), ("VectorLSQ", "LSQv2_VectorLSQ"),
    ("StoreSetCL", "LSQv2_StoreSetCL"), ("LQSupport", "LSQv2_LQSupport"),
    ("LoadUnit", "LSQv2_LoadUnit"), ("StoreUnit", "LSQv2_StoreUnit"),
    ("DTLBProbeCL", "DTLBProbeCL"), ("WriteBack", "WriteBack"),
    ("ReadOperand", "ReadOperand"), ("IQ_Block", "IQ_Block"), ("IQ ", "IQ_Block"),
    ("Block", "LSQv2_Block"), ("PSQ", "LSQv2_PhysicalStoreQueue"),
    ("VSQ", "LSQv2_VirtualStoreQueue"), ("VLQ", "LSQv2_VirtualLoadQueue"),
    ("LRQ", "LSQv2_LoadQueueReplay"), ("RAW", "LSQv2_LoadQueueRAW"),
    ("RAR", "LSQv2_LoadQueueRAR"), ("TB", "LSQv2_TestbenchInjection"),
    ("Parent", "LSQv2_LSQParentCL"), ("StoreSet", "LSQv2_StoreSetCL"),
]

# Identifiers that carry no cross-file consequence. Section refs, pure numbers,
# width/parameter *names* whose consumers are the §2 row itself, and prose.
STOP = re.compile(
    r"^(§|G-\d|M\d|R\d|C-\d|I\d|W\d|g-|BLK|F-\d|H\d|V\d|Q\d|\d|v\d|[-–—]|"
    r"ADR|XS|TLB|FIQ|PAR|MC-|Homes|Closed|RULED|AMENDED|Rejected)"
)

# A ruling COINS names — column heads, clause names, test-file spellings. Writing
# one inside a ruling must not make every file that carries that column a dependent;
# that is the filename-as-identifier cascade in a new costume. These are schema
# tokens, not identifiers of a mechanism.
SCHEMA_TOKENS = {
    "Written by", "Set / cleared by", "asserts:", "Homes:", "NOT dependents",
    "Reset", "Meaning", "Port", "Payload", "Semantics", "Field",
}
MIN_LEN = 4  # SCHEMA_CHECK_POST applies after the head-word split          # drop `vl`, `tid`, `n`, `e` — too generic to be a dependent
MAX_IDS = 60         # a ruling with more than this is over-specified; report, don't drown

# `Homes:` names MECHANISM homes. These files carry §7 TEST obligations instead — a ruling
# legitimately appears in them without being listed as a Homes target. They are reported in
# their own bucket so they never mask a real unlisted mechanism dependent.
TEST_SITES = {"LSQv2_TestbenchInjection"}
AMBIENT = 10         # of 19 files: an identifier this widespread is vocabulary, not a dependent.
                     # Without this the gate fires on every ruling (visibility/write_addr/nsLsElem
                     # appear everywhere) and reports nothing an architect could act on.


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:                                  # pragma: no cover
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


def spec_files() -> list[Path]:
    seen: list[Path] = []
    for pat in TARGET_GLOBS:
        seen.extend(sorted(SPECS.glob(pat)))
    # de-dup, preserve order
    out, keys = [], set()
    for p in seen:
        if p.name not in keys:
            keys.add(p.name)
            out.append(p)
    return out


def parse_rulings(text: str) -> list[dict]:
    """Every `- **§20 <id> ...**` bullet in §20, with its `Homes:` clause."""
    rulings, cur = [], None
    for raw in text.splitlines():
        # TWO shapes exist in §20: `- **§20 <id> — ...` and the id-less
        # `- **§20 — ...` (W4a/W4b, ORBSize, nuke_out, ...). The original
        # pattern REQUIRED an id, so 18 rulings were silently folded into the
        # previous bullet's body and never reached the `Homes:` check -- the
        # gate passed on a partial parse of 25 of 43 rulings.
        m = re.match(r"^- \*\*§20(?: ([^—\n]+?))? —\s*(.*)$", raw)
        if m:
            if cur:
                rulings.append(cur)
            # these bullets are SINGLE-LINE: extract Homes from the bullet itself,
            # not only from continuation lines (the original bug: every ruling
            # reported "NO Homes CLAUSE" because no continuation followed).
            h0 = re.search(r"(?:\*\*)?Homes[^:]*:(?:\*\*)?\s*(.+)$", raw)
            ident = (m.group(1) or "").strip()
            if not ident:
                # id-less bullet: slug from its opening words so it is a
                # reportable ruling, not an invisible continuation of the last
                head = (m.group(2) or "").strip()
                ident = "idless-" + re.sub(r"[^a-z0-9]+", "-", head.lower())[:34].strip("-")
            cur = {"id": ident, "body": raw,                   "homes": h0.group(1) if h0 else ""}
        elif cur is not None:
            if raw.startswith("**Closing note") or (raw.startswith("## ") and cur):
                rulings.append(cur)
                cur = None
            else:
                cur["body"] += "\n" + raw
                h = re.search(r"(?:\*\*)?Homes[^:]*:(?:\*\*)?\s*(.+?)(?:\n|$)", raw)
                if h and not cur["homes"]:
                    cur["homes"] = h.group(1)
    if cur:
        rulings.append(cur)
    # merge `G-7 / G-8` style shared bullets and amendment tails
    return rulings


# A ruling's delivery CHECKLIST (`Homes:`, `NOT dependents`, `asserts:`) is not
# mechanism. Reading identifiers out of it makes the checklist read itself:
# naming a file's reason for being *not* a dependent turns that reason's
# identifiers into ruling identifiers, which flags more files, whose reasons
# name more identifiers -- an unbounded self-referential cascade. Identifiers
# come from the ruling BODY only.
CHECKLIST_MARKERS = ("Homes:", "NOT dependents", "asserts:")


def ruling_body_only(body: str) -> str:
    cut = len(body)
    for m in CHECKLIST_MARKERS:
        i = body.find(m)
        if i != -1:
            cut = min(cut, i)
    return body[:cut]


def identifiers(body: str) -> list[str]:
    """Backticked tokens that could be a cross-file dependent."""
# A filename is a REFERENCE, never a rule identifier. Listing a spec in a
# `Homes:` clause as "NOT a dependent: X" must not turn X into an identifier
# and flag every file that mentions it — that cascade happened live.
    SPEC_STEMS = {p.stem for p in SPECS.glob("*.md")}
    ids: list[str] = []
    for tok in re.findall(r"`([^`\n]+)`", ruling_body_only(body)):
        tok = tok.strip()
        if len(tok) < MIN_LEN or STOP.match(tok) or tok in SCHEMA_TOKENS:
            continue
        if "§" in tok or "/" in tok or tok.startswith("["):
            continue                      # `PSQ §3.1a`, `load/store`, `[g-*]`
        if any(tok == s or tok in s or s in tok for s in SPEC_STEMS):
            continue          # a spec filename, not an identifier
        if tok in ids:
            continue
        # a payload signature is a shape, not an identifier — take its head word
        if "(" in tok:
            tok = tok.split("(", 1)[0].strip()
            # SCHEMA_CHECK_POST: a ruling may coin `Written by (single writer)` or
            # `asserts: (co-occurrence predicates)`; the head word alone is still a
            # schema token, and checking only the unsplit form let it through.
            if len(tok) < MIN_LEN or STOP.match(tok) or tok in SCHEMA_TOKENS or tok in ids:
                continue
        ids.append(tok)
    return ids[:MAX_IDS]


def states_rule(text: str, ident: str) -> bool:
    """A dependent must STATE something about `ident`, not merely mention it.

    This set writes normative content as markdown table rows (`| … |`) and
    normative bullets (`- **…`). A bare prose mention — usually a
    cross-reference inside an explanatory paragraph — is not a dependent and
    counting it made the gate fire on every ruling.
    """
    for line in text.splitlines():
        if ident not in line:
            continue
        if line.lstrip().startswith("|") or line.lstrip().startswith("- **"):
            return True
    return False


def listed_files(homes: str) -> set[str]:
    """Which target files does this `Homes:` clause actually name?"""
    hits: set[str] = set()
    for alias, stem in ALIASES:
        # word-ish match so `RAW` does not fire inside `LQSupport`
        if re.search(rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", homes, re.IGNORECASE):
            hits.add(stem)
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ruling", help="only check this ruling id (e.g. G-18, M1)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    adr_text = read(ADR)
    rulings = parse_rulings(adr_text)
    if not rulings:
        print("ERROR: no `§20` rulings parsed from the ADR", file=sys.stderr)
        return 2

    files = spec_files()
    if not files:
        print(f"ERROR: no spec files under {SPECS}", file=sys.stderr)
        return 2

    # Pre-read once: a ruling x identifier search is O(rulings * ids * files).
    contents = {p: read(p) for p in files}

    report, unlisted_total = [], 0
    for r in rulings:
        if args.ruling and args.ruling.lower() not in r["id"].lower():
            continue
        ids = identifiers(r["body"])
        listed = listed_files(r["homes"])
        # split off ambient identifiers (present in >= AMBIENT of the files)
        core, ambient = [], []
        for ident in ids:
            n = sum(1 for text in contents.values() if ident in text)
            (ambient if n >= AMBIENT else core).append(ident)
        ids = core
        if not r["homes"].strip():
            report.append({"ruling": r["id"], "homes": "", "flag": "NO HOMES CLAUSE",
                           "dependents": []})
            unlisted_total += 1
            continue
        dependents = []
        for ident in ids:
            for path, text in contents.items():
                stem = path.name.rsplit(".md", 1)[0]
                # Aliases yield a PREFIX (`LSQv2_Block`), stems carry the kind
                # suffix (`LSQv2_Block_Spec`, `LSQv2_PSQ_SubBlock_Spec`). The
                # original code used equality, so NOTHING ever matched a listed
                # home and every ruling flagged its own homes.
                if any(stem == s or stem.startswith(s + "_") or stem.startswith(s) and
                       stem[len(s):len(s) + 1] in ("_", "") for s in listed):
                    continue                      # listed -> not a finding
                if ident in text and states_rule(text, ident):
                    dependents.append({"identifier": ident, "file": path.name,
                                       "line": text[:text.index(ident)].count("\n") + 1})
        # de-dup on (file) so one file with three ids is one finding
        by_file: dict[str, list[str]] = {}
        for d in dependents:
            by_file.setdefault(d["file"], []).append(d["identifier"])
        # NOTE: TEST_SITES holds file PREFIXES, not stems — the same equality
        # mistake that once made every ruling flag its own homes.
        def _is_test(name: str) -> bool:
            return any(name.startswith(s) for s in TEST_SITES)
        mech = {f: v for f, v in by_file.items() if not _is_test(f)}
        test = {f: v for f, v in by_file.items() if _is_test(f)}
        unlisted_total += len(mech)
        report.append({
            "ruling": r["id"],
            "homes": r["homes"][:120],
            "listed_files": sorted(listed),
            "identifiers_checked": len(ids),
            "ambient_dropped": ambient,
            "dependents": [{"file": f, "identifiers": sorted(set(v))}
                           for f, v in sorted(mech.items())],
            "test_obligations": [{"file": f, "identifiers": sorted(set(v))}
                                 for f, v in sorted(test.items())],
        })

    if args.json:
        print(json.dumps({"adr": str(ADR), "rulings": report,
                          "unlisted_files": unlisted_total}, indent=2))
        return 1 if unlisted_total else 0

    print(f"GATE 3 — unlisted-dependent search   ({ADR.name})")
    print(f"  rulings parsed : {len(rulings)}")
    print(f"  spec files     : {len(files)}")
    print()
    clean = 0
    for r in report:
        if r.get("flag") == "NO HOMES CLAUSE":
            print(f"  {r['ruling']:<16} NO `Homes:` CLAUSE  <- a §20 ruling with no checklist")
            continue
        if not r["dependents"]:
            clean += 1
            print(f"  {r['ruling']:<16} ok   ({r['identifiers_checked']} ids, "
                  f"{len(r['listed_files'])} listed files)")
            continue
        print(f"  {r['ruling']:<16} {len(r['dependents'])} UNLISTED "
              f"({r['identifiers_checked']} ids, {len(r['listed_files'])} listed)")
        for d in r["dependents"]:
            print(f"      {d['file']:<46} {', '.join(d['identifiers'][:6])}"
                  f"{' …' if len(d['identifiers']) > 6 else ''}")
        tb = r.get("test_obligations") or []
        if tb:
            print(f"      (test obligations, not Homes targets: "
                  f"{', '.join(d['file'].replace('_SubBlock_Spec.md','').replace('_Spec.md','') for d in tb)})")
    print()
    print(f"  clean={clean}  with-unlisted={len(report) - clean}")
    amb = sorted({i for r in report for i in r.get("ambient_dropped", [])})
    if amb:
        print(f"\n  ambient identifiers (in >= {AMBIENT} files — vocabulary, not dependents):")
        print("    " + ", ".join(amb))
    if unlisted_total:
        print("\n  GATE 3 FAIL — a `Homes:` clause names a FLOOR, not a CEILING.")
        print("  For each file above: enumerate it as a consumer, or record why it is not one.")
        return 1
    print("\n  GATE 3 PASS — every identifier's files are named by their ruling.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

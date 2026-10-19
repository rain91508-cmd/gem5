#!/usr/bin/env python3
"""GATE 4 — the applied-form search (ADR 0043 §20 G-24).

Why this exists
---------------
Gates 1-3 validate the CHECKLIST. None of them can see the defect that three
review rounds actually found:

    a home correctly listed, an identifier correctly present in the file,
    and the WRONG ROW carrying it.

M4 is the proof. Its `Homes:` named `Block §3.5(a)`; `Block` did contain
`field_idx`; Gate 3 passed -- while the field sat on the STORE row and the
LOAD row lacked it. No file-level or section-level check can close that,
because the defect is row-level.

So G-24 requires any ruling that introduces a field, a payload or a formula
to carry an `asserts:` clause of co-occurrence predicates, and this tool
greps them across the ruling's named homes. The predicates are keyed on the
TARGET token, so a missing producer fails the same check as a missing
consumer -- which is the point, since the carrier class is usually a producer.

Predicates are read from the `asserts:` clause of each §20 ruling:

    a line naming `X` also names `Y`      ->  some line names both
    a line naming `X` also names `Y` or `Z`
    `X` appears in no LIVE line            ->  no unstruck line names X
    `X` appears in no LIVE line with `Y`   ->  co-absence (X survives
                                               elsewhere for another role)
    matching is case-INSENSITIVE throughout (the doc set's ALL-CAPS
    emphasis makes case-sensitive word-stem predicates typography tests)

Usage
-----
    python3 tools/diag/applied_form_census.py             # all §20 rulings
    python3 tools/diag/applied_form_census.py --ruling G-31
    python3 tools/diag/applied_form_census.py --json

Exit status: 0 = every predicate holds, 1 = a predicate fails or is
             unparseable, 2 = could not read the inputs.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
DOCS = REPO / "src" / "cpu" / "pyo3" / "docs"
ADR = DOCS / "superpowers" / "o3_execute" / "adr" / "0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md"
SPECS = DOCS / "block_spec_cl"

TARGET_GLOBS = ("LSQv2_*.md", "DTLBProbeCL_SubBlock_Spec.md", "IQ_Block_Spec.md",
                "ReadOperand_Block_Spec.md", "WriteBack_Block_Spec.md")

# Same alias map as Gate 3: a Homes clause says "PSQ §2", the stem is
# "LSQv2_PhysicalStoreQueue", and the two differ in kind.
ALIASES: list[tuple[str, str]] = [
    ("LSQParentCL", "LSQv2_LSQParentCL"), ("PhysicalStoreQueue", "LSQv2_PhysicalStoreQueue"),
    ("VirtualStoreQueue", "LSQv2_VirtualStoreQueue"), ("VirtualLoadQueue", "LSQv2_VirtualLoadQueue"),
    ("LoadQueueReplay", "LSQv2_LoadQueueReplay"), ("LoadQueueRAW", "LSQv2_LoadQueueRAW"),
    ("LoadQueueRAR", "LSQv2_LoadQueueRAR"), ("TestbenchInjection", "LSQv2_TestbenchInjection"),
    ("MergeBuffer", "LSQv2_MergeBuffer"), ("VectorLSQ", "LSQv2_VectorLSQ"),
    ("StoreSetCL", "LSQv2_StoreSetCL"), ("LQSupport", "LSQv2_LQSupport"),
    ("LoadUnit", "LSQv2_LoadUnit"), ("StoreUnit", "LSQv2_StoreUnit"),
    ("DTLBProbeCL", "DTLBProbeCL"), ("WriteBack", "WriteBack"),
    ("ReadOperand", "ReadOperand"), ("IQ ", "IQ_Block"), ("IQ_Block", "IQ_Block"),
    ("Block", "LSQv2_Block"), ("PSQ", "LSQv2_PhysicalStoreQueue"),
    ("VSQ", "LSQv2_VirtualStoreQueue"), ("VLQ", "LSQv2_VirtualLoadQueue"),
    ("LRQ", "LSQv2_LoadQueueReplay"), ("RAW", "LSQv2_LoadQueueRAW"),
    ("RAR", "LSQv2_LoadQueueRAR"), ("TB", "LSQv2_TestbenchInjection"),
    ("Parent", "LSQv2_LSQParentCL"), ("StoreSet", "LSQv2_StoreSetCL"),
]


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:                                  # pragma: no cover
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


def spec_files() -> list[Path]:
    out, seen = [], set()
    for pat in TARGET_GLOBS:
        for p in sorted(SPECS.glob(pat)):
            if p.name not in seen:
                seen.add(p.name)
                out.append(p)
    return out


def parse_rulings(text: str) -> list[dict]:
    """Same §20 bullet shapes as Gate 3: `- **§20 <id> — ...` and id-less."""
    rulings, cur = [], None
    for raw in text.splitlines():
        m = re.match(r"^- \*\*§20(?: ([^—\n]+?))? —\s*(.*)$", raw)
        if m:
            if cur:
                rulings.append(cur)
            ident = (m.group(1) or "").strip()
            if not ident:
                head = (m.group(2) or "").strip()
                ident = "idless-" + re.sub(r"[^a-z0-9]+", "-", head.lower())[:34].strip("-")
            cur = {"id": ident, "body": raw, "homes": "", "asserts": ""}
            # Split on the MARKER rather than regex-matching it. A ruling may
            # *mention* `asserts:` mid-sentence ("carries an `asserts:` clause")
            # while the canonical clause sits at the end; the canonical one is
            # always the LAST segment, so take that. Regex-matching `asserts:`
            # anywhere on the line captured the ruling's own body tail as its
            # predicates -- prose reported as UNPARSEABLE checks.
            for marker, key in (("asserts:", "asserts"), ("Homes:", "homes")):
                parts = raw.split("**" + marker + "**")
                if len(parts) == 1:
                    parts = raw.split(marker)
                if len(parts) > 1:
                    cur[key] = parts[-1].strip()
        elif cur is not None:
            if raw.startswith("**Closing note") or (raw.startswith("## ") and cur):
                rulings.append(cur)
                cur = None
            else:
                cur["body"] += "\n" + raw
                h = re.search(r"(?:\*\*)?Homes[^:]*:(?:\*\*)?\s*(.+?)(?:\n|$)", raw)
                if h and not cur["homes"]:
                    cur["homes"] = h.group(1)
                if "asserts:" in raw and not cur["asserts"]:
                    cur["asserts"] = raw.split("asserts:")[-1].strip()
    if cur:
        rulings.append(cur)
    return rulings


def listed_files(homes: str) -> set[str]:
    # The Homes: clause ends where the checklist tail begins (NOT
    # dependents / asserts) — mirror Gate 3's cut_checklist_tail. Counting
    # a NOT-dependent mention as a listed file is the same defect Gate 3
    # fixed: it pulled explicitly-not-implementer files (e.g. RAR, IQ_Block
    # in §20 G-23's NOT clause) into Gate 4's scan scope.
    cut = len(homes)
    for mk in ("NOT dependents", "NOT a dependent", "asserts:"):
        i = homes.find(mk)
        if i != -1:
            cut = min(cut, i)
    homes = homes[:cut]
    hits: set[str] = set()
    for alias, stem in ALIASES:
        if re.search(rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", homes, re.IGNORECASE):
            hits.add(stem)
    return hits


def in_listed(stem: str, listed: set[str]) -> bool:
    return any(stem == s or stem.startswith(s + "_") or
               (stem.startswith(s) and stem[len(s):len(s) + 1] in ("_", "")) for s in listed)


def parse_asserts(clause: str) -> list[dict]:
    """Canonical `asserts:` grammar -> structured predicates.

        `A` => `B`       some line in the listed homes names both
        `A`@File => `B`  some line IN File specifically names both (G-47)
        `A` => `B|C`     some line names A and (B or C)
        !`A`             no LIVE (unstruck) line in the listed homes names A
        !`A` => `B`      no LIVE line names both A and B (co-absence)

    Anything else is reported UNPARSEABLE rather than silently skipped -- a
    predicate this gate cannot read is a predicate nobody has checked, and
    skipping it would recreate the empty-PASS class this gate exists to stop.
    """
    preds: list[dict] = []
    for part in re.split(r";\s*", clause):
        part = part.strip().rstrip(".")
        if not part:
            continue
        m = re.fullmatch(r"!`([^`]+)`\s*=>\s*(.+)", part)
        if m:
            # Co-absence: no live line names BOTH A and B. This is the form a
            # ruling needs when A legitimately survives elsewhere in the same
            # file for an unrelated mechanism (G-38's `vsq_id_of` is the
            # dispatch-time identity bridge, not a squash resolver) -- a
            # whole-file `!A` would over-fire on those lives, and scoping the
            # grep to a section is not expressible in `Homes:`.
            alts = [c.strip().strip("`") for c in m.group(2).split("|")]
            alts = [a for a in alts if a]
            if alts:
                preds.append({"kind": "co-absent", "token": m.group(1),
                              "others": alts, "raw": part})
                continue
        m = re.fullmatch(r"!`([^`]+)`", part)
        if m:
            preds.append({"kind": "absent", "token": m.group(1), "raw": part})
            continue
        m = re.fullmatch(r"`([^`]+)`(?:@([A-Za-z0-9_]+))?\s*=>\s*(.+)", part)
        if m:
            ant, home, cons = m.group(1), m.group(2), m.group(3)
            alts = [c.strip().strip("`") for c in cons.split("|")]
            alts = [a for a in alts if a]
            if alts:
                preds.append({"kind": "any", "if": ant, "then": alts,
                              "home": home, "raw": part})
                continue
        preds.append({"kind": "UNPARSEABLE", "raw": part})
    return preds


def lines_of(files: list[Path], listed: set[str]) -> list[tuple[str, str]]:
    """(filename, line) for every line of every listed spec file."""
    out = []
    for p in files:
        if not in_listed(p.name.rsplit(".md", 1)[0], listed):
            continue
        for ln in p.read_text(encoding="utf-8").splitlines():
            out.append((p.name, ln))
    return out


def struck_spans(line: str) -> list[tuple[int, int]]:
    """Half-open [start, end) character spans covered by ~~...~~ pairs."""
    return [(m.start(), m.end()) for m in re.finditer(r"~~(.*?)~~", line)]


def has_live(line: str, token: str) -> bool:
    """True iff `token` occurs on the line OUTSIDE every ~~struck~~ span.

    The line-granularity rule this replaces ("any line containing ~~ anywhere
    is not-live") had a measured blind spot: one giant markdown row with a
    struck mention early on masked an unstruck sentence later in the SAME row
    asserting exactly the deleted form — Parent's `redirect_clean` payload
    line passed `!boundary_vsq_id` that way while live text on the line still
    declared the old payload.
    """
    tok = token.lower()
    low = line.lower()
    spans = struck_spans(line)
    start = 0
    while True:
        i = low.find(tok, start)
        if i < 0:
            return False
        if not any(s <= i < e for s, e in spans):
            return True
        start = i + 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ruling", help="only check this ruling id (e.g. G-31)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    adr = read(ADR)
    rulings = parse_rulings(adr)
    if not rulings:
        print("ERROR: no §20 rulings parsed from the ADR", file=sys.stderr)
        return 2
    files = spec_files()
    if not files:
        print(f"ERROR: no spec files under {SPECS}", file=sys.stderr)
        return 2

    report, failures, unparseable = [], 0, 0
    for r in rulings:
        if args.ruling and args.ruling.lower() not in r["id"].lower():
            continue
        preds = parse_asserts(r["asserts"])
        if not preds:
            report.append({"ruling": r["id"], "status": "NO ASSERTS",
                           "asserts": r["asserts"][:120], "checks": []})
            continue
        listed = listed_files(r["homes"])
        rows = lines_of(files, listed)
        checks = []
        for pr in preds:
            if pr["kind"] == "UNPARSEABLE":
                unparseable += 1
                checks.append({"status": "UNPARSEABLE", "raw": pr["raw"][:160]})
                continue
            # Matching is case-INSENSITIVE throughout. The document set uses
            # ALL-CAPS for emphasis constantly ("the exchange is STANDING",
            # "the STRADDLING-HEAD case"), so a case-sensitive `in` turned
            # predicates about English word-stems into predicates about
            # typography: G-25's `standing`/`straddl` both missed their
            # applied lines on case alone, with the substance present. The
            # co-occurrence property a human reader means is case-blind.
            if pr["kind"] == "struck-only":
                tok = pr["token"].lower()
                bad = [f for f, ln in rows if tok in ln.lower() and "~~" not in ln]
                ok = not bad
                if not ok:
                    failures += 1
                checks.append({"status": "ok" if ok else "FAIL",
                               "predicate": pr["raw"][:160],
                               "evidence": bad[:3]})
                continue
            if pr["kind"] == "absent":
                # `!A` means "no LIVE occurrence of A" -- not "A appears
                # nowhere". A field the ruling DELETED legitimately survives as
                # `~~A~~` in a supersession note. Liveness is per-OCCURRENCE
                # (inside ~~...~~ spans), not per line: a struck mention early
                # in a long table row must not mask an unstruck assertion of
                # the deleted form later in the same row.
                live = [f for f, ln in rows if has_live(ln, pr["token"])]
                ok = not live
                if not ok:
                    failures += 1
                checks.append({"status": "ok" if ok else "FAIL",
                               "predicate": pr["raw"][:160],
                               "evidence": live[:3]})
                continue
            if pr["kind"] == "co-absent":
                others = pr["others"]
                live = [f for f, ln in rows
                        if has_live(ln, pr["token"])
                        and any(has_live(ln, o) for o in others)]
                ok = not live
                if not ok:
                    failures += 1
                checks.append({"status": "ok" if ok else "FAIL",
                               "predicate": pr["raw"][:160],
                               "evidence": live[:3]})
                continue
            # EXISTENTIAL co-occurrence, not universal.
            #
            # The carrier defect is "the target row lacks the field". A universal
            # reading ("EVERY line naming X names Y") over-fires on legitimate
            # mentions of X in other contexts; an existential reading is what
            # actually catches M4 -- no line names both `execute_vec_load` and
            # `field_idx`, because the load row lacks it -- and it does not fire
            # on the store row that legitimately has the field.
            # EXISTENTIAL co-occurrence on LIVE (unstruck) text, not universal,
            # and not counting struck spans: a supersession note that quotes
            # the old antecedent-and-consequent pair is a record of the OLD
            # form, not evidence the NEW form is applied.
            #
            # `A@File => B` scopes the co-occurrence to File specifically
            # (G-47) -- the hole-(i) fix: existential-over-union let one good
            # line in Block satisfy a predicate while a sibling home kept stale
            # text (the measured G-30 failure mode). File matches on the spec
            # stem, case-insensitive substring, like listed_files().
            ant, need = pr["if"], pr["then"]
            home = pr.get("home")
            srows = rows
            if home:
                h = home.lower()
                srows = [(f, ln) for f, ln in rows
                         if h in f.lower().rsplit(".md", 1)[0].lower()]
                if not srows:
                    unparseable += 1
                    checks.append({"status": "UNPARSEABLE",
                                   "raw": pr.get("raw", "")[:160] +
                                          f" [home {home!r} matched no spec file]"})
                    continue
            hits = [f for f, ln in srows
                    if has_live(ln, ant)
                    and (all(has_live(ln, n) for n in need) if pr["kind"] == "all"
                         else any(has_live(ln, n) for n in need))]
            ok = bool(hits)
            if not ok:
                failures += 1
            checks.append({"status": "ok" if ok else "FAIL",
                           "predicate": pr.get("raw", "")[:160],
                           "co_occurs_in": sorted(set(hits))[:4] if ok else [],
                           "absent_from": sorted({f for f, ln in rows if ant in ln})[:4],
                           "needs": need})
        report.append({"ruling": r["id"], "homes_files": len(listed),
                       "status": "ok" if all(c["status"] == "ok" for c in checks) else "FAIL",
                       "checks": checks})

    if args.json:
        print(json.dumps({"adr": str(ADR), "rulings": report,
                          "failures": failures, "unparseable": unparseable},
                         indent=2))
        return 1 if (failures or unparseable) else 0

    print(f"GATE 4 — the applied-form search   ({ADR.name})")
    print(f"  rulings parsed : {len(rulings)}")
    print(f"  spec files     : {len(files)}")
    print()
    clean = 0
    for r in report:
        if r.get("status") == "NO ASSERTS":
            print(f"  {r['ruling']:<16} NO `asserts:` CLAUSE")
            continue
        if r["status"] == "ok":
            clean += 1
            print(f"  {r['ruling']:<16} ok   ({len(r['checks'])} predicates, "
                  f"{r['homes_files']} homes)")
            continue
        print(f"  {r['ruling']:<16} FAIL")
        for c in r["checks"]:
            if c["status"] == "ok":
                continue
            print(f"      [{c['status']}] {c.get('predicate', c.get('raw', '?'))}")
            for ev in c.get("evidence", [])[:3]:
                print(f"        -> {ev}")
    print()
    print(f"  clean={clean}  failures={failures}  unparseable={unparseable}")
    checked = sum(len(r.get("checks", [])) for r in report)
    if failures or unparseable:
        print("\n  GATE 4 FAIL — a `Homes:` clause says WHERE; `asserts:` says WHAT.")
        return 1
    if checked == 0:
        # A gate that checks nothing must never report PASS. That is the
        # false-PASS class this gate exists to stop, in the gate itself.
        print("\n  GATE 4 FAIL — zero predicates were checked. Either the "
              "`asserts:`\n  clauses are absent or this parser cannot read them; "
              "neither is a pass.")
        return 1
    if clean == 0:
        print("\n  GATE 4 FAIL — no ruling carried a passing `asserts:` clause.")
        return 1
    print("\n  GATE 4 PASS — every ruling's applied form is present at its homes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

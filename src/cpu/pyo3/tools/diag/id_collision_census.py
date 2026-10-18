#!/usr/bin/env python3
"""Identifier-collision census (ADR 0043 §20 G-10 ID NOTE + F3-22).

Why this exists
---------------
Bare ``G-n`` ids are double-booked across two families: §14's closure-review
batch (``G-1…G-13``) and §20's five/four-review family (``G-1…G-40``,
now ``G-1…G-57``). §20 restarted the letter, so every number ≤ 13 names two
mechanisms (e.g. ``G-10``: §14's cancel-path ``nsLsElem`` return carrier vs
§20's stale-re-arm-on-the-mark). A third, case-sensitive collision: the
bracketed grill flag ``[g-20]`` vs §20's ``G-20``. A grep in PSQ/StoreUnit
for ``G-10`` returns the §14 credit rule while the reader is looking for
the §20 one; the same trap holds for every number ≤ 13.

The standing rule (ADR §20 G-10 ID NOTE): every citation must carry its
section prefix — ``§14 G-n``, ``§20 G-n``, or ``[g-n]`` — never a bare
``G-n``. This census checks that rule where it bites:

  * SPEC FILES (``block_spec_cl``): a bare ``G-n`` with a double-booked
    number (n ≤ 13, or any number defined in both §14 and §20) is
    AMBIGUOUS and fails. A bare ``G-n`` with an unambiguous number is
    reported as UNPREFIXED (advisory — the standing rule wants a prefix,
    but the citation resolves to exactly one ruling).
  * A ``§14 G-n`` with n outside 1…13, or a ``§20 G-n`` / ``§20 M-n``
    with no such ruling defined in the ADR, is DANGLING and fails.
  * The ADR itself is reported ADVISORY-only: inside §14/§20 the section
    context disambiguates a bare id, and §12–§19 prose usually resolves
    by context (e.g. §15 R1's "G-10" is §14's). The ADR is the authority,
    not the consumer surface where the trap bites.
  * KNOWN LIMITATION: the 2026-10-15 five-review consolidation grill used
    ``G-1…G-11`` ids that collide with BOTH §14 and §20 (e.g. a spec's
    bare "(G-1: ...)" may be the consolidation grill's sequential-L2
    ruling, not §14's or §20's). Those live in the consolidation report,
    not the ADR, so this census reports §14-vs-§20 ambiguity as a LOWER
    BOUND on the true ambiguity. Resolving the third family needs an
    id-allocation ruling, not a census tweak.

Struck spans (``~~...~~``) are history, not live citations — removed first,
as Gates 1/2/4 do. ``[g-n]`` bracketed flags are their own family and
never ambiguous. Lowercase bare ``g-n`` is likewise one family (the grill's).

Usage
-----
    python3 tools/diag/id_collision_census.py            # human report
    python3 tools/diag/id_collision_census.py --json

Exit status: 0 = no ambiguous bare cites in specs, no dangling prefixed
             cites; 1 = an ambiguous or dangling cite was found;
             2 = could not read the inputs.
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
CONTEXT = DOCS / "superpowers" / "o3_execute" / "CONTEXT.md"
STATUS = DOCS / "status.md"

TARGET_GLOBS = ("LSQv2_*.md", "DTLBProbeCL_SubBlock_Spec.md", "IQ_Block_Spec.md",
                "ReadOperand_Block_Spec.md", "WriteBack_Block_Spec.md",
                "Commit_Block_Spec.md", "Dispatch_Block_Spec.md")

STRUCK_RE = re.compile(r"~~.*?~~", re.DOTALL)
# Ruling definitions are section-aware: §14 bullets read "- **G-1 — ..."
# with NO §14 marker in-text, while §20 bullets read "- **§20 G-1 — ...".
# So the parser tracks the current "### N." section heading.
SECTION_RE = re.compile(r"^###\s+(\d+)\.")
HEAD_ID_RE = re.compile(r"(G|M)-?(\d+)")
# Prefixed citations, list-aware: "§14 G-10", "§20 G-24", "ADR §20 G-30",
# "§20 M2", "§20/G-9", "§20's G-6", "§20 G-6/G-11", "§20, G-9".
# One match covers the whole "§20 G-6/G-11" list so the second id is not
# misread as bare.
PREFIXED_LIST_RE = re.compile(
    r"§(14|20)[\s/,]*'?s?[\s/,]*((?:[GM]-?\d+)(?:\s*/\s*[GM]-?\d+)*)")
# Bare citations: "G-10" / "M-2" not preceded by "§14 "/"§20 "/"["/"§" or a word char.
# (PREFIXED_RE matches are masked out first, so anything left is bare.)
BARE_RE = re.compile(r"(?<![§\w\[])((?:G|M)-\d+)\b")
BRACKET_FLAG_RE = re.compile(r"\[(g-\d+|g-[A-Za-z][A-Za-z0-9-]*)\]")


def strip_struck(text: str) -> str:
    return STRUCK_RE.sub("", text)


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"  ERROR: cannot read {path}: {exc}", file=sys.stderr)
        raise


def parse_definitions(adr_text: str) -> dict[str, set[int]]:
    """family -> defined numbers. Families: '§14 G', '§20 G', '§20 M'.

    Section-aware: a "- **G-n —" bullet inside "### 14." is §14's;
    a "- **§20 G-n —" bullet (or any G/M bullet inside "### 20.") is §20's.
    """
    defs: dict[str, set[int]] = {"§14 G": set(), "§20 G": set(), "§20 M": set()}
    section = None
    for line in adr_text.splitlines():
        m = SECTION_RE.match(line)
        if m:
            section = int(m.group(1))
            if line.startswith("## "):
                section = None
            continue
        if line.startswith("## "):
            section = None
            continue
        if not line.startswith("- **"):
            continue
        head = line.split("—", 1)[0]
        explicit = re.search(r"§(20)\s+", head)
        for kind, num in HEAD_ID_RE.findall(head):
            if explicit or section == 20:
                defs[f"§20 {kind}"].add(int(num))
            elif section == 14 and kind == "G":
                defs["§14 G"].add(int(num))
    return defs


def prefixed_spans(text: str) -> list[tuple[int, int, str, list[tuple[str, int]]]]:
    """All section-prefixed citation spans: (start, end, section, [(kind, num)])."""
    out = []
    for m in PREFIXED_LIST_RE.finditer(text):
        ids = [(k, int(n)) for k, n in HEAD_ID_RE.findall(m.group(2))]
        out.append((m.start(), m.end(), m.group(1), ids))
    return out


def mask_prefixed(text: str) -> str:
    """Blank out prefixed citations so BARE_RE only sees genuinely bare ids."""
    chars = list(text)
    for start, end, _sec, _ids in prefixed_spans(text):
        for i in range(start, end):
            chars[i] = " "
    return "".join(chars)


def scan_file(path: Path, text: str, defs: dict[str, set[int]],
              spec_surface: bool) -> list[dict]:
    findings: list[dict] = []
    live = strip_struck(text)
    masked = mask_prefixed(live)
    double_booked = defs["§14 G"] & defs["§20 G"]
    for start, _end, section, ids in prefixed_spans(live):
        for kind, num in ids:
            fam = f"§{section} {kind}"
            if num not in defs.get(fam, set()):
                findings.append({"file": str(path), "id": f"§{section} {kind}-{num}",
                                 "kind": "DANGLING",
                                 "note": f"no {fam} ruling {num} defined in ADR 0043"})
    for m in BARE_RE.finditer(masked):
        tok = m.group(1)
        kind, num = tok.split("-")
        num = int(num)
        if kind == "G" and num in double_booked:
            findings.append({"file": str(path), "id": tok, "kind": "AMBIGUOUS",
                             "note": "bare G-n defined in BOTH §14 and §20; "
                                     "cite as §14 G-n or §20 G-n"})
        elif kind == "G":
            findings.append({"file": str(path), "id": tok, "kind": "UNPREFIXED",
                             "note": "bare G-n resolves to one ruling (§20) "
                                     "but the standing rule wants a prefix"})
        # Bare M-n: only one M family exists (§20 M1…M6) — unambiguous.
    # Bracketed [g-n] flags are their own family: never ambiguous, no check.
    _ = BRACKET_FLAG_RE
    if not spec_surface:
        # ADR + CONTEXT + status: advisory only — downgrade failures.
        for f in findings:
            if f["kind"] in ("AMBIGUOUS", "DANGLING"):
                f["kind"] = "ADVISORY-" + f["kind"]
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description="Identifier-collision census.")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        adr_text = read(ADR)
        context_text = read(CONTEXT)
        status_text = read(STATUS)
        spec_files = sorted(p for g in TARGET_GLOBS for p in SPECS.glob(g))
        spec_texts = {p: read(p) for p in spec_files}
    except OSError:
        return 2

    defs = parse_definitions(adr_text)
    if not defs["§14 G"] or not defs["§20 G"]:
        print("  CENSUS FAIL — zero ruling definitions parsed from the ADR; "
              "a census that parses nothing must never report PASS.")
        return 1

    findings: list[dict] = []
    findings += scan_file(ADR, adr_text, defs, spec_surface=False)
    findings += scan_file(CONTEXT, context_text, defs, spec_surface=False)
    findings += scan_file(STATUS, status_text, defs, spec_surface=False)
    for p, text in spec_texts.items():
        findings += scan_file(p, text, defs, spec_surface=True)

    ambiguous = [f for f in findings if f["kind"] == "AMBIGUOUS"]
    dangling = [f for f in findings if f["kind"] == "DANGLING"]
    unprefixed = [f for f in findings if f["kind"] == "UNPREFIXED"]
    advisory = [f for f in findings if f["kind"].startswith("ADVISORY")]

    if args.json:
        print(json.dumps({
            "definitions": {k: sorted(v) for k, v in defs.items()},
            "double_booked": sorted(defs["§14 G"] & defs["§20 G"]),
            "ambiguous": ambiguous, "dangling": dangling,
            "unprefixed": unprefixed, "advisory": advisory,
            "verdict": "FAIL" if (ambiguous or dangling) else "PASS",
        }, indent=2))
        return 1 if (ambiguous or dangling) else 0

    print("  Identifier-collision census (ADR 0043 §20 G-10 ID NOTE)")
    print(f"  defined: §14 G-{min(defs['§14 G'])}…G-{max(defs['§14 G'])} "
          f"({len(defs['§14 G'])}); §20 G-{min(defs['§20 G'])}…G-{max(defs['§20 G'])} "
          f"({len(defs['§20 G'])}); §20 M ({len(defs['§20 M'])})")
    print(f"  double-booked G numbers (§14 ∩ §20): "
          f"{sorted(defs['§14 G'] & defs['§20 G'])}")
    for f in ambiguous + dangling:
        print(f"  [{f['kind']}] {f['file']}: {f['id']} — {f['note']}")
    print(f"  ambiguous={len(ambiguous)} dangling={len(dangling)} "
              f"unprefixed-advisory={len(unprefixed)} adr-advisory={len(advisory)}")

    if ambiguous or dangling:
        print("\n  CENSUS FAIL — a bare double-booked G-n or a dangling "
              "prefixed cite survives in a spec file.")
        return 1
    print("\n  CENSUS PASS — no ambiguous bare G-n and no dangling prefixed "
          "cite in the spec files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

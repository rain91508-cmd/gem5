#!/usr/bin/env python3
"""Identifier-collision census (ADR 0043 §20 G-10 ID NOTE + F3-22 + 2026-10-18
id-allocation ruling, as extended by the 2026-10-18 §10 fourth-family ruling:
prefix all four G-families).

Why this exists
---------------
Bare ``G-n`` ids are multi-booked across four families: §10's grill-session-2
family (``G-1…G-8`` — Analyzer C's §4.2 table, adopted by ADR §10: AMO-DRAIN,
the retention package, the AtomicsUnit boundary), §14's closure-review
batch (``G-1…G-13``), §20's five/four-review family (``G-1…G-63``), and the
2026-10-14 five-review consolidation grill (``CG-1…CG-11``, defined in the
consolidation report — its internal ``G-1…G-11`` numbering is NOT renumbered,
so in the report they are ``G-1…G-11`` and everywhere else they are
``CG-1…CG-11``). Each family restarted the letter, so every number ≤ 8 names
FOUR mechanisms (e.g. ``G-1``: §10's AMO-DRAIN gate rule vs §14's
third-``raw-check-complete``-fire-site rule vs §20's cancel-return
rule vs CG-1's probe-skip grill item). A fifth,
case-sensitive collision: the bracketed grill flag ``[g-20]`` vs §20's ``G-20``.
A grep in PSQ/StoreUnit for ``G-10`` returns the §14 credit rule while the
reader is looking for the §20 one; the same trap holds for every number ≤ 13.

The standing rule (ADR §20 G-10 ID NOTE, as extended by the 2026-10-18
id-allocation ruling and the §10 fourth-family ruling): every citation must
carry its family prefix — ``§10 G-n``, ``§14 G-n``, ``§20 G-n``, or ``CG-n``
— never a bare ``G-n``. This census checks that rule where it bites:

  * SPEC FILES (``block_spec_cl``): a bare ``G-n`` defined in more than one
    family (§10 / §14 / §20 / CG) is AMBIGUOUS and fails. A bare ``G-n``
    defined in exactly one family is reported as UNPREFIXED (advisory — the
    standing rule wants a prefix, but the citation resolves to exactly one
    ruling). A bare ``G-n`` defined in NO family is DANGLING and fails.
  * A ``§10 G-n`` / ``§14 G-n`` / ``§20 G-n`` / ``§20 M-n`` / ``CG-n`` with
    no such ruling defined in that family is DANGLING and fails.
  * The ADR itself is reported ADVISORY-only: inside §10/§14/§20 the section
    context disambiguates a bare id, and §12–§19 prose usually resolves
    by context (e.g. §15 R1's "G-10" is §14's). The ADR is the authority,
    not the consumer surface where the trap bites. The §20 G-10 ID NOTE's
    own bare ids are meta-text — examples OF the collision, not cites —
    and stay ADVISORY by design (annotated as such in the note).
  * The consolidation report is the CG authority, not a scanned surface: its
    internal ``G-1…G-11`` are CG by context, so scanning it as a surface
    would flag its own definitions as ambiguous. It is read for CG
    definitions only, never scanned for citations.
  * DEFINITION-HEAD EXCEPTION (2026-10-18 ruling): the §14 definition-head
    ids stay BARE by design — the 14 bare heads in §14 (``G-1…G-13`` plus
    the ``G-3`` AMENDMENT head) are definitions, not citations. A future
    cite-fix pass must NOT "fix" the heads: prefixing a head would yield
    ``§14 §14 G-n`` and break Gate 3's §14 id derivation, which reads the
    ids from that bare head shape. This census's ``parse_definitions``
    relies on the same shape; do not change it.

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
CONSOLIDATION = DOCS / "reviews" / "consolidation_2026-10-14-lsqv2-five-reviews.md"
ANALYZER_C = DOCS / "reviews" / "analysis_2026-10-03-lsq-v2-C-amo-ordering.md"

TARGET_GLOBS = ("LSQv2_*.md", "DTLBProbeCL_SubBlock_Spec.md", "IQ_Block_Spec.md",
                "ReadOperand_Block_Spec.md", "WriteBack_Block_Spec.md",
                "Commit_Block_Spec.md", "Dispatch_Block_Spec.md")

STRUCK_RE = re.compile(r"~~.*?~~", re.DOTALL)
# Ruling definitions are section-aware: §14 bullets read "- **G-1 — ..."
# with NO §14 marker in-text, while §20 bullets read "- **§20 G-1 — ...".
# So the parser tracks the current "### N." section heading.
SECTION_RE = re.compile(r"^###\s+(\d+)\.")
HEAD_ID_RE = re.compile(r"(G|M)-?(\d+)")
# Prefixed citations, list-aware: "§10 G-5/G-6", "§10 G-3(a)", "§14 G-10",
# "§20 G-24", "ADR §20 G-30", "§20 M2", "§20/G-9", "§20's G-6",
# "§20 G-6/G-11", "§20, G-9".
# One match covers the whole "§20 G-6/G-11" list so the second id is not
# misread as bare. The optional "(a)" suffix is Analyzer C's option letter
# (§10 G-3(a) = option (a), LSQ-internal).
PREFIXED_LIST_RE = re.compile(
    r"§(10|14|20)[\s/,]*'?s?[\s/,]*((?:[GM]-?\d+(?:\([a-z]\))?)"
    r"(?:\s*/\s*[GM]-?\d+(?:\([a-z]\))?)*)")
# Bare citations: "G-10" / "M-2" / "G-3(a)" not preceded by "§10 "/"§14 "/
# "§20 "/"["/"§" or a word char. (PREFIXED_RE matches are masked out first,
# so anything left is bare.) The trailing lookahead keeps "G-3x" from
# matching as "G-3" while still matching "G-3(a),".
BARE_RE = re.compile(r"(?<![§\w\[])((?:G|M)-\d+(?:\([a-z]\))?)(?![\w(])")
BRACKET_FLAG_RE = re.compile(r"\[(g-\d+|g-[A-Za-z][A-Za-z0-9-]*)\]")
# Qualified CG cites: `CG-1` / `CG1`. (BARE_RE cannot see them: the `G-n`
# inside is preceded by the word char `C`.)
CG_CITE_RE = re.compile(r"(?<![\w])CG-?(\d+)\b")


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


S10_TABLE_ROW_RE = re.compile(r"^\|\s*\*\*G-(\d+)\*\*", re.MULTILINE)


def parse_s10_definitions(analyzer_text: str) -> set[int]:
    """§10 family numbers from Analyzer C's §4.2 grill table (G-1…G-8).

    ADR §10 adopts that table: its AMO-DRAIN bullet cites §10 G-1(i) /
    §10 G-2(b), its retention bullet cites §10 G-5/G-6, and its AMO package
    implements §10 G-3(a) (RMW inside the LSQ). The table is the family's
    definition source; ADR §10's narrative cites a subset inline."""
    return {int(m.group(1)) for m in S10_TABLE_ROW_RE.finditer(analyzer_text)}


CG_HEADING_RE = re.compile(r"^###\s+G-(\d+)\.", re.MULTILINE)


def parse_cg_definitions(report_text: str) -> set[int]:
    """CG family numbers from the consolidation report's `### G-N.` grill
    headings. The report's internal `G-1…G-11` are CG-1…CG-11 everywhere
    else; its numbering is NOT renumbered."""
    return {int(m.group(1)) for m in CG_HEADING_RE.finditer(report_text)}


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
    g_families = (("§10 G", defs["§10 G"]), ("§14 G", defs["§14 G"]),
                  ("§20 G", defs["§20 G"]), ("CG G", defs["CG G"]))
    for start, _end, section, ids in prefixed_spans(live):
        for kind, num in ids:
            fam = f"§{section} {kind}"
            if num not in defs.get(fam, set()):
                findings.append({"file": str(path), "id": f"§{section} {kind}-{num}",
                                 "kind": "DANGLING",
                                 "note": f"no {fam} ruling {num} defined in ADR 0043"})
    # Qualified CG cites: `CG-1` / `CG1`. BARE_RE cannot see them (the `G-n`
    # is preceded by the word char `C`), so they need their own scan; a
    # qualified cite to a ruling that does not exist in that family dangles.
    for m in CG_CITE_RE.finditer(live):
        num = int(m.group(1))
        if num not in defs["CG G"]:
            findings.append({"file": str(path), "id": f"CG-{num}", "kind": "DANGLING",
                             "note": "no CG ruling "
                                     f"{num} defined in the consolidation report"})
    for m in BARE_RE.finditer(masked):
        tok = m.group(1)
        bm = re.fullmatch(r"([GM])-(\d+)(?:\([a-z]\))?", tok)
        kind, num = bm.group(1), int(bm.group(2))
        if kind == "G":
            fams = [name for name, s in g_families if num in s]
            if len(fams) >= 2:
                findings.append({"file": str(path), "id": tok, "kind": "AMBIGUOUS",
                                 "note": "bare G-n defined in MULTIPLE families "
                                         f"({', '.join(fams)}); cite as §10 G-n, "
                                         "§14 G-n, §20 G-n, or CG-n"})
            elif len(fams) == 1:
                findings.append({"file": str(path), "id": tok, "kind": "UNPREFIXED",
                                 "note": f"bare G-n resolves to one ruling ({fams[0]}) "
                                         "but the standing rule wants a prefix"})
            else:
                findings.append({"file": str(path), "id": tok, "kind": "DANGLING",
                                 "note": "bare G-n defined in NO family "
                                         "(§10 / §14 / §20 / CG)"})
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
        consolidation_text = read(CONSOLIDATION)
        analyzer_text = read(ANALYZER_C)
        spec_files = sorted(p for g in TARGET_GLOBS for p in SPECS.glob(g))
        spec_texts = {p: read(p) for p in spec_files}
    except OSError:
        return 2

    defs = parse_definitions(adr_text)
    defs["CG G"] = parse_cg_definitions(consolidation_text)
    defs["§10 G"] = parse_s10_definitions(analyzer_text)
    if not defs["§10 G"] or not defs["§14 G"] or not defs["§20 G"] \
            or not defs["CG G"]:
        print("  CENSUS FAIL — zero ruling definitions parsed from the ADR or "
              "the consolidation report; "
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
    # Multi-booked: G numbers defined in >= 2 of the four families.
    multi_booked = sorted(
        {n for n in set().union(*[defs[k] for k in
                                  ("§10 G", "§14 G", "§20 G", "CG G")])
         if sum(n in defs[k] for k in
                ("§10 G", "§14 G", "§20 G", "CG G")) >= 2})

    if args.json:
        print(json.dumps({
            "definitions": {k: sorted(v) for k, v in defs.items()},
            "double_booked": multi_booked,
            "ambiguous": ambiguous, "dangling": dangling,
            "unprefixed": unprefixed, "advisory": advisory,
            "verdict": "FAIL" if (ambiguous or dangling) else "PASS",
        }, indent=2))
        return 1 if (ambiguous or dangling) else 0

    print("  Identifier-collision census (ADR 0043 §20 G-10 ID NOTE)")
    print(f"  defined: §10 G-{min(defs['§10 G'])}…G-{max(defs['§10 G'])} "
          f"({len(defs['§10 G'])}); §14 G-{min(defs['§14 G'])}…G-{max(defs['§14 G'])} "
          f"({len(defs['§14 G'])}); §20 G-{min(defs['§20 G'])}…G-{max(defs['§20 G'])} "
          f"({len(defs['§20 G'])}); §20 M ({len(defs['§20 M'])}); "
          f"CG G-{min(defs['CG G'])}…G-{max(defs['CG G'])} ({len(defs['CG G'])})")
    print(f"  multi-booked G numbers (defined in ≥2 families): {multi_booked}")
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

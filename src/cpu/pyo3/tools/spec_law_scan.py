#!/usr/bin/env python3
"""Scan the live CL block specs for terms that name a DELETED mechanism and check
that each mention sits in a deletion notice.

The rule this enforces is the one ADR-0051's Context section blames for the #81
class of bug: a document that states a superseded law in the present tense is a
second model with the same name.  A bare grep cannot work here, because the specs
deliberately RECORD deletions -- so a mention is allowed when a marker word
appears in the same line, or within `--radius` lines above it (the notice it sits
in).  Anything else is reported.

Usage: python3 tools/spec_law_scan.py [--radius N] [--dir docs/block_spec_cl]
Exit 0 = clean, 1 = findings.
"""
import argparse
import os
import re
import sys

# term -> why it is dead.  Terms are matched case-sensitively as words/substrates.
TERMS = {
    "cache-line-aligned": "fetch unit is the FT_SIZE window (D14); request is window-aligned",
    "merge register": "line-straddle merge deleted (ADR-0052 C1/D9.4)",
    "FT carry": "two-byte carry deleted (D9.4)",
    "pc_below_stage": "deleted with the assembly PC (D16)",
    "bac_resteer": "Fetch->BAC resteer leg deleted end to end (#116)",
    "FtqWait": "deleted as a state (D9.4 ruling 1)",
    "assembly PC": "replaced by the assembly pointer (D16)",
    "fetchBufActive": "rotating active-stage index deleted (D14 rule 1)",
    "_state_ftq_head": "cached FTQ head deleted (D13 ruling 1)",
    "stop-and-jump": "deleted by D16 (terminal stops the target; no jump)",
    "invalidate_ftq": "flag never landed in v2",
    "ftq_read_head": "FTQ read port deleted (#109); the pop and the peek read the head",
    "get_ftq_head": "FrontEnd debug wrapper deleted (#109)",
    "ReadHeadResp": "deleted with the FTQ read_head port (#109)",
}

# Files kept for history and excluded BY NAME (never by a silent --dir flag). The
# exclusion is printed, and the file must carry the marker in its header so the
# exclusion cannot outlive the header by accident.
HISTORICAL_FILES = {
    "BAC_Block_Spec.md": "v1 BAC spec, superseded by BAC_CL_v2_Block_Spec.md",
}

# Two tiers: a deletion NOTICE anywhere in the radius excuses a mention, and an
# in-line NEGATION ("there is no X", "never", "not a") excuses it on its own. The
# second tier is line-local on purpose -- `no` is far too common a word to travel.
MARKERS = re.compile(
    r"\b(DELETED|deleted|superseded|retired|removed|no longer|used to|was\b|were\b"
    r"|gone|not present|does not exist|stale|historical|previously|once)\b",
    re.IGNORECASE,
)

NEGATION = re.compile(
    r"\b(there (is|are) no|no (longer|such)|not a |never|without|\bno\s+\S{0,24}$"
    r"|\bis no\b|are no\b|was removed|were removed|replaces|retired)\b",
    re.IGNORECASE,
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--radius", type=int, default=3)
    ap.add_argument("--dir", default="docs/block_spec_cl")
    args = ap.parse_args()
    findings = []
    for root, _dirs, files in os.walk(args.dir):
        for fn in sorted(files):
            if not fn.endswith(".md"):
                continue
            path = os.path.join(root, fn)
            lines = open(path, encoding="utf-8").read().split("\n")
            hist = HISTORICAL_FILES.get(fn)
            if hist and "HISTORICAL" in "\n".join(lines[:40]).upper():
                print(f"{path}: excluded (historical: {hist})")
                continue
            for i, line in enumerate(lines):
                for term, why in TERMS.items():
                    if term.lower() not in line.lower():
                        continue
                    window = lines[max(0, i - args.radius): i + 1]
                    if MARKERS.search(line) or NEGATION.search(line):
                        continue
                    if any(MARKERS.search(w) for w in window):
                        continue
                    findings.append((path, i + 1, term, why, line.strip()[:110]))
    if not findings:
        print(f"spec_law_scan: clean ({args.dir}, radius {args.radius})")
        return 0
    for path, ln, term, why, text in findings:
        print(f"{path}:{ln}: {term} -- {why}\n    {text}")
    print(f"spec_law_scan: {len(findings)} finding(s)")
    return 1


if __name__ == "__main__":
    sys.exit(main())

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

Scope (2026-10-18 instrument fix): every ruling bullet in ADR §12–§20 is
parsed, not only §20's. §12–§19 rulings (R1–R6, §14 G-1…G-13 + amendments,
§15 R1–R5, the §16–§19 `[g-*]` grill items) carry `Homes:` clauses too, and
the old §20-only matcher left all of them unchecked.

Hardening TODO (2026-10-18, status.md :2703 TODO (1)): add a parse-count
coverage assert — parse count must equal the number of ruling bullets in
ADR §12–§20, else exit 2 rather than 0. A bullet the parser misses must
never fold silently into the previous bullet's body (the original 25-of-43
defect class). Not a live defect: the parser currently yields 139 rulings
incl. id-less bullets.

What this gate checks per ruling
--------------------------------
  * NO HOMES CLAUSE — a ruling with no `Homes:` clause fails.
  * VACUOUS — a ruling with zero extractable identifiers is verified by
    CITE instead (ruled 2026-12-03): every `Homes:` section must cite the
    ruling id. A ruling with neither identifiers nor a cite token fails:
    a check that examines nothing must never exit 0 — it cannot distinguish
    "all dependents listed" from "nothing was checked".
  * UNLISTED DEPENDENT — a file that states a rule about one of the ruling's
    identifiers but is neither named in its `Homes:` clause nor recorded as
    not-a-dependent fails. `NOT dependents` / `NOT a dependent: X` text is
    NOT coverage: naming a file as not-a-dependent must not count it as a
    listed home — but a recorded not-a-dependent IS a resolution (the gate's
    contract: every dependent file is "either named in its `Homes:` clause
    or recorded as not-a-dependent"), so it is reported in its own bucket,
    not as a finding and not as a listed home.
  * HOMES SECTION DEFECT — a `Homes:` clause pointing at a section that does
    not exist in the named file (NO_SUCH_SECTION), or at a section carrying
    none of the ruling (PHANTOM_SECTION: neither the ruling's identifiers nor
    a cite of the ruling id), fails. Section-blindness — resolving `Homes:`
    to a file and never to the section — is what let phantom citations pass.
  * AMBIENT identifiers are CHECKED, not dropped. The old gate dropped any
    identifier present in >= AMBIENT files as "vocabulary". That suppressed
    exactly the cross-file identifiers the gate exists to check (`write_addr`,
    `nsLsElem`, `vsq_id` appear everywhere precisely because they are
    cross-file). They are still reported as ambient for diagnosability, but
    they are no longer removed from the checked set.
  * Parenthesised tuples are identifiers too: the members of a backticked
    `(vsq_id, uop_idx)` / `write_addr(tid, vsq_id)` tuple are extracted as
    identifiers instead of dropping the whole token.

Usage
-----
    python3 tools/diag/homes_dependent_census.py            # report, exit 1 if any
    python3 tools/diag/homes_dependent_census.py --json     # machine-readable
    python3 tools/diag/homes_dependent_census.py --ruling G-18

Exit status: 0 = every dependent is listed (or the identifier is section-scoped),
             1 = at least one unlisted dependent, vacuous check, or Homes:
                 section defect,
             2 = could not read the inputs, or --ruling names no ruling.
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
AMBIENT = 10         # of 19 files: an identifier this widespread is vocabulary.
                     # It used to be DROPPED from the checked set; that
                     # suppressed exactly the cross-file identifiers this gate
                     # exists to check (write_addr / nsLsElem / vsq_id appear
                     # everywhere because they are cross-file). Ambient
                     # identifiers are now reported AND checked.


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


# --- Homes: extraction ------------------------------------------------------
# A `Homes:` clause ends where the ruling's checklist tail begins. The tail
# (`NOT dependents ...`, `asserts: ...`) is NOT part of the Homes: clause:
# counting a `NOT a dependent: X` mention as coverage for X is the defect
# this cut fixes.
NOT_MARKERS = ("NOT dependents", "NOT a dependent", "asserts:")


def cut_checklist_tail(homes: str) -> str:
    cut = len(homes)
    for mk in NOT_MARKERS:
        i = homes.find(mk)
        if i != -1:
            cut = min(cut, i)
    return homes[:cut].strip()


def extract_homes(line: str) -> tuple[str, str]:
    """`(homes_cut, not_tail)` from one line carrying a `Homes:` clause.

    `homes_cut` ends where the checklist tail begins; `not_tail` is that tail
    from the first `NOT dependents` / `NOT a dependent` marker (cut at
    `asserts:`), i.e. the ruling's recorded not-a-dependent list. The tail is
    taken only from text AFTER the `Homes:` clause, so a prose mention of
    `NOT dependents` before it cannot swallow the clause itself.
    """
    h = re.search(r"(?:\*\*)?Homes[^:]*:(?:\*\*)?\s*(.+)$", line)
    if not h:
        return "", ""
    tail = h.group(1)
    not_tail = ""
    for mk in ("NOT dependents", "NOT a dependent"):
        i = tail.find(mk)
        if i != -1:
            not_tail = tail[i:]
            break
    ai = not_tail.find("asserts:")
    if ai != -1:
        not_tail = not_tail[:ai]
    return cut_checklist_tail(tail), not_tail.strip()


BULLET_RE = re.compile(r"^- \*\*(.+?)\*\*")


def parse_rulings(text: str) -> list[dict]:
    """Every ruling bullet in ADR §12–§20, with its `Homes:` clause.

    One bullet = one ruling, each with its own `Homes:` clause — including the
    §13 R5 cluster's sub-bullets (`R1 AMENDED`, `row-6b park`, `Accepted cost`,
    `Liveness invariant`), which each carry their own `Homes:`, and the §14
    amendment bullets. §20 ids keep their historical bare form (`G-1`,
    `G-7 / G-8`, `idless-...`); §12–§19 ids are section-qualified
    (`§12 R1`, `§14 G-1`, `§16 g-15`).
    """
    rulings, cur, section = [], None, None
    for raw in text.splitlines():
        m = re.match(r"^###\s+(\d+)\.", raw)
        if m:
            section = int(m.group(1))
            if cur:
                rulings.append(cur)
                cur = None
            continue
        if raw.startswith("## "):
            section = None
            if cur:
                rulings.append(cur)
                cur = None
            continue
        if raw.startswith("**Closing note"):
            if cur:
                rulings.append(cur)
                cur = None
            continue
        bm = BULLET_RE.match(raw)
        if bm and section is not None and 12 <= section <= 20:
            if cur:
                rulings.append(cur)
            head = bm.group(1)
            if section == 20:
                rest = head[3:].strip() if head.startswith("§20") else head
                if rest.startswith("—"):
                    ident = ""
                    title = rest[1:].strip()
                elif " — " in rest:
                    ident, title = rest.split(" — ", 1)
                    ident, title = ident.strip(), title.strip()
                elif rest:
                    ident, title = rest.strip(), ""
                else:
                    ident, title = "", ""
                if not ident:
                    # id-less bullet: slug from its opening words so it is a
                    # reportable ruling, not an invisible continuation of the last
                    ident = "idless-" + re.sub(r"[^a-z0-9]+", "-", title.lower())[:34].strip("-")
                rid = ident
            else:
                if " — " in head:
                    headpart = head.split(" — ", 1)[0].strip()
                else:
                    headpart = head.strip()
                rid = f"§{section} {headpart}"
            cur = {"id": rid, "body": raw, "homes": extract_homes(raw)[0],
                   "not_tail": extract_homes(raw)[1]}
        elif cur is not None:
            cur["body"] += "\n" + raw
            if not cur["homes"]:
                homes_cut, not_tail = extract_homes(raw)
                cur["homes"] = homes_cut
                if not_tail:
                    cur["not_tail"] = not_tail
    if cur:
        rulings.append(cur)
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


TUPLE_GROUP_RE = re.compile(r"\(([^()]*)\)")
IDENT_SHAPE = re.compile(r"^[A-Za-z_][\w.]*$")


def _tuple_members(tok: str, spec_stems: set[str]) -> list[str]:
    """Identifiers inside a backticked parenthesised tuple.

    `(vsq_id, uop_idx)` and `write_addr(tid, vsq_id)` name their members as
    identifiers in their own right; the old code dropped the whole token
    (its head-word split yielded the empty string for a leading-`(` token).
    Only comma-separated identifier-list groups count — prose in parens
    (`(link list empty ∧ ORB-empty)`) is not a tuple and stays head-word-only.
    """
    out: list[str] = []
    if "§" in tok or "/" in tok or tok.startswith("["):
        return out
    for grp in TUPLE_GROUP_RE.findall(tok):
        if "," not in grp:
            continue
        if not re.fullmatch(r"[\w\s,]+", grp):
            continue
        for piece in grp.split(","):
            piece = piece.strip()
            if len(piece) < MIN_LEN or STOP.match(piece) or piece in SCHEMA_TOKENS:
                continue
            if not IDENT_SHAPE.match(piece):
                continue
            if any(piece == s or piece in s or s in piece for s in spec_stems):
                continue
            if piece not in out:
                out.append(piece)
    return out


def identifiers(body: str) -> list[str]:
    """Backticked tokens that could be a cross-file dependent."""
# A filename is a REFERENCE, never a rule identifier. Listing a spec in a
# `Homes:` clause as "NOT a dependent: X" must not turn X into an identifier
# and flag every file that mentions it — that cascade happened live.
    SPEC_STEMS = {p.stem for p in SPECS.glob("*.md")}
    ids: list[str] = []
    for tok in re.findall(r"`([^`\n]+)`", ruling_body_only(body)):
        tok = tok.strip()
        for mem in _tuple_members(tok, SPEC_STEMS):
            if mem not in ids:
                ids.append(mem)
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
    return states_rule_line(text, ident) is not None


def states_rule_line(text: str, ident: str) -> int | None:
    """1-based line of the first normative line stating `ident`, or None."""
    lines = states_rule_lines(text, ident)
    return lines[0] if lines else None


def states_rule_lines(text: str, ident: str) -> list[int]:
    """1-based lines of every normative line stating `ident`."""
    out = []
    for ln, line in enumerate(text.splitlines(), 1):
        if ident not in line:
            continue
        if line.lstrip().startswith("|") or line.lstrip().startswith("- **"):
            out.append(ln)
    return out


def section_of_line(text: str, line_no: int) -> str | None:
    """Number of the innermost numbered heading at or before `line_no`."""
    current = None
    for ln, line in enumerate(text.splitlines(), 1):
        if ln > line_no:
            break
        m = HEADING_RE.match(line)
        if m:
            current = m.group(2)
    return current


def _in_recorded_section(hit_section: str | None, recorded: str) -> bool:
    """Does a hit in `hit_section` fall inside the recorded `section`?
    Exact match, or the hit section is a sub-section of the recorded one
    (`§5.1`, `§3.3b` inside `§3.3`) — a bare `§3.30` is NOT inside `§3.3`."""
    if hit_section is None:
        return False
    if hit_section == recorded:
        return True
    if not hit_section.startswith(recorded):
        return False
    rest = hit_section[len(recorded):]
    return rest.startswith(".") or rest.isalpha()


def listed_files(homes: str) -> set[str]:
    """Which target files does this `Homes:` clause actually name?

    `homes` must already be cut at the checklist tail (`NOT dependents` /
    `asserts:`) by `extract_homes` — a `NOT a dependent: X` mention must
    never count X as listed. Commit/Dispatch are recognised case-sensitively
    and only with a section (`Commit §3.7`): a bare prose `commit` /
    `dispatch` must not list them. They are not in ALIASES because they are
    outside this gate's scanned set — section validation reports them as
    unvalidated rather than defects.
    """
    hits: set[str] = set()
    for alias, stem in ALIASES:
        # word-ish match so `RAW` does not fire inside `LQSupport`
        if re.search(rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", homes, re.IGNORECASE):
            hits.add(stem)
    for name in ("Commit", "Dispatch"):
        if re.search(rf"\b{name}\s+§", homes):
            hits.add(name)
    return hits


# --- Homes: section validation ----------------------------------------------
# A `Homes:` clause names FILE §SECTION pairs, not bare files. Resolving only
# to the file is section-blind: a clause pointing at a section carrying none
# of the ruling passed silently. These helpers resolve each pair to the
# section's text in the named file.
SECTION_TOKEN_RE = re.compile(r"§\s*(\d+(?:\.\d+)*[a-z]?(?:\([ivx]+\))*(?:\([a-z]\))*)")
RULING_REF_AFTER_RE = re.compile(r"^\s*(R\d+|G-\d+|M\d+)\b")
ADR_MENTION_RE = re.compile(r"\bADR\b|this ADR|CONTEXT", re.IGNORECASE)
HEADING_RE = re.compile(r"^(#{1,4})\s+(\d+(?:\.\d+)*[a-z]?)\b")


def strip_parens(s: str) -> str:
    """Remove balanced `(...)` spans (nesting-aware). Parenthetical remarks in
    a `Homes:` clause are prose, not targets — e.g. `PSQ §1.1 (a callee is not
    declarable in §1.3)` must not yield §1.3 as a Homes target."""
    out, depth = [], 0
    for ch in s:
        if ch == "(":
            depth += 1
            continue
        if ch == ")":
            if depth > 0:
                depth -= 1
            continue
        if depth == 0:
            out.append(ch)
    return "".join(out)


def _alias_segments(text: str) -> list[tuple[str, str, str]]:
    """`[(stem, alias, segment)]`: split `text` at each file-alias occurrence;
    a segment runs from the end of its alias to the next alias (or end).
    Overlapping matches resolve longest-first (`IQ_Block` beats the `Block`
    inside it). Commit/Dispatch are recognised case-sensitively and only
    §-anchored, so bare prose `commit` / `dispatch` never lists them."""
    occs: list[tuple[int, int, int, str, str]] = []
    for alias, stem in ALIASES:
        for mm in re.finditer(
                rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", text, re.IGNORECASE):
            occs.append((mm.start(), -len(alias), mm.end(), stem, alias))
    for name in ("Commit", "Dispatch"):
        for mm in re.finditer(rf"\b{name}(?=\s+§)", text):
            occs.append((mm.start(), -len(name), mm.end(), name, name))
    occs.sort()
    kept, last_end = [], -1
    for start, _neglen, end, stem, alias in occs:
        if start < last_end:
            continue
        kept.append((start, end, stem, alias))
        last_end = end
    segs = []
    for i, (start, end, stem, alias) in enumerate(kept):
        seg_end = kept[i + 1][0] if i + 1 < len(kept) else len(text)
        segs.append((stem, alias, text[end:seg_end]))
    return segs


def _sections_in_segment(seg: str) -> list[str]:
    """Section targets in one alias segment. A `§N` token counts only if it
    is not a line reference (bare integer > 9, e.g. `§110`) and not a ruling
    reference (`§15 R1`, `§14 G-13`)."""
    out = []
    for sm in SECTION_TOKEN_RE.finditer(seg):
        sec_raw = sm.group(1)
        if re.fullmatch(r"\d+", sec_raw) and int(sec_raw) > 9:
            continue
        if RULING_REF_AFTER_RE.match(seg[sm.end():]):
            continue
        sec = re.sub(r"\(.*?\)", "", sec_raw)
        if sec not in out:
            out.append(sec)
    return out


def parse_homes_entries(homes: str) -> list[tuple[str, str]]:
    """`[(file_stem, section)]` pairs named by a cut `Homes:` clause.

    Fragments are split on `·`, `,` and `;`; a fragment with no file alias
    inherits the previous fragment's file (`PSQ §1.2 (...), §2 (...)`).
    A fragment mentioning the ADR/CONTEXT resets the inheritance (its `§N`
    refs are ADR sections, not spec sections).
    """
    entries: list[tuple[str, str]] = []
    current: str | None = None
    for frag in re.split(r"[·,;]", strip_parens(homes)):
        if ADR_MENTION_RE.search(frag):
            current = None
            continue
        segs = _alias_segments(frag)
        if not segs:
            if current is None:
                continue
            segs = [(current, "", frag)]
        else:
            current = segs[-1][0]
        for stem, _alias, seg in segs:
            for sec in _sections_in_segment(seg):
                pair = (stem, sec)
                if pair not in entries:
                    entries.append(pair)
    return entries


def parse_not_dependent_entries(tail: str) -> list[tuple[str, str | None]]:
    """`[(file_stem, section|None)]` recorded in a NOT-dependents tail.

    Recorded files appear in two shapes: backticked clause heads
    (`` `Parent` — <reason> ``, `` `Block §5` — <reason> ``, backticked comma
    lists) and unbackticked heads (`NOT a dependent: VLQ — ...`,
    `NOT dependents: StoreSetCL — ...; VectorLSQ — ...`). The reason prose
    after the first `—` (or inside parens) may mention other files — those
    are mentions, not recordings, so heads are cut at the first `—` and
    parens are stripped first. A recorded `Block §5` excludes only hits
    inside Block §5, not the whole Block file.
    """
    entries: list[tuple[str, str | None]] = []

    def _add(stem: str, sec: str | None) -> None:
        pair = (stem, sec)
        if pair not in entries:
            entries.append(pair)

    for clause in re.split(r"[;·]", strip_parens(tail)):
        # (a) backticked spans: `Parent`, `Block §5`, `LoadQueueRAW`, ...
        for span in re.findall(r"`([^`\n]+)`", clause):
            for stem, _alias, seg in _alias_segments(span):
                secs = _sections_in_segment(seg)
                if secs:
                    for sec in secs:
                        _add(stem, sec)
                else:
                    _add(stem, None)
        # (b) unbackticked recorded-file heads: after stripping a leading
        # `NOT a dependent(s):` marker, the clause must START with a file
        # alias (`NOT a dependent: VLQ — ...`, `NOT dependents: StoreSetCL —
        # ...; VectorLSQ — ...`, `StoreUnit , VirtualStoreQueue` after
        # paren-strip). A clause whose head is reason prose (`the standing
        # exchange is PSQ §3.6's ...`) records nothing, however many files
        # its reasons mention. All aliases in such a head are recorded
        # (the head is a file list, possibly comma-separated).
        stripped = re.sub(r"^\s*(?:NOT a dependent|NOT dependents)\s*:?\s*\*?\*?\s*",
                          "", clause, count=1).lstrip()
        head = stripped.split("—", 1)[0]
        segs = _alias_segments(head)
        if segs and head.startswith(segs[0][1]):
            for stem, _alias, seg in segs:
                secs = _sections_in_segment(seg)
                if secs:
                    for sec in secs:
                        _add(stem, sec)
                else:
                    _add(stem, None)
    return entries


def section_span(text: str, target: str) -> tuple[str | None, str | None]:
    """`(resolved_as, content)` for a section target, or `(None, None)`.

    Exact heading match first (`### 3.3b`); if the target is a lettered /
    dotted sub-target with no own heading (`§3.1a` inside `§3.1`), fall back
    to the nearest ancestor heading — the sub-target's content lives inside
    the ancestor's span. No heading at any ancestor level: unresolved.
    """
    lines = text.splitlines()
    heads: list[tuple[int, int, str]] = []
    for i, ln in enumerate(lines):
        m = HEADING_RE.match(ln)
        if m:
            heads.append((i, len(m.group(1)), m.group(2)))

    def span_for(num: str) -> tuple[str | None, str | None]:
        for idx, (li, lvl, n) in enumerate(heads):
            if n == num:
                end = len(lines)
                for li2, lvl2, _n2 in heads[idx + 1:]:
                    if lvl2 <= lvl:
                        end = li2
                        break
                return num, "\n".join(lines[li:end])
        return None, None

    got = span_for(target)
    if got[0] is not None:
        return got
    cand = target
    while True:
        if cand and cand[-1].isalpha():
            cand = cand[:-1]
        elif "." in cand:
            cand = cand.rsplit(".", 1)[0]
        else:
            return None, None
        got = span_for(cand)
        if got[0] is not None:
            return got


ID_TOKEN_RE = re.compile(r"G-\d+|M\d+|R\d+|F\d+-[A-Z]|g-[A-Za-z][A-Za-z0-9-]*|`([^`]+)`")


def ruling_id_tokens(rid: str) -> list[str]:
    """Cite tokens a section may carry the ruling by (`G-1`, `R1`, `g-15`,
    `F1-B` — the compound §14 form whose bracket alias `[g-22]` yields no
    token, so the primary id itself must be one — or a backticked name
    like `accept_vec_uop`)."""
    return [(m.group(1) or m.group(0)) for m in ID_TOKEN_RE.finditer(rid)]


def validate_homes_sections(entries: list[tuple[str, str]], ids: list[str],
                            id_tokens: list[str], files: list[Path],
                            contents: dict[Path, str]) -> tuple[list[dict], list[dict]]:
    """Check every `Homes:` (file, section) pair against the named file.

    Returns `(defects, unvalidated)`. A pair is a defect when the section
    does not exist at any heading level (NO_SUCH_SECTION) or when the section
    carries none of the ruling — neither an identifier nor a cite of the
    ruling id (PHANTOM_SECTION). A pair naming a file outside the scanned
    set (e.g. Commit, Dispatch) is unvalidated, not a defect: the gate
    cannot see that file.
    """
    defects, unvalidated = [], []
    by_stem: dict[str, Path] = {}
    for p in files:
        stem = p.name.rsplit(".md", 1)[0]
        by_stem.setdefault(stem, p)
    for stem, sec in entries:
        path = None
        for fname, p in by_stem.items():
            if fname == stem or fname.startswith(stem + "_"):
                path = p
                break
        if path is None:
            unvalidated.append({"file_stem": stem, "section": sec})
            continue
        resolved, span = section_span(contents[path], sec)
        if resolved is None:
            defects.append({"file": path.name, "section": sec, "kind": "NO_SUCH_SECTION",
                            "note": f"{stem} §{sec} has no such section heading"})
            continue
        carries = (any(i in span for i in ids) or
                   any(re.search(rf"(?<![\w]){re.escape(t)}\b", span)
                       for t in id_tokens))
        if not carries:
            defects.append({"file": path.name, "section": sec, "kind": "PHANTOM_SECTION",
                            "note": f"{stem} §{sec} carries none of the ruling: "
                                    "no identifier and no cite of the ruling id"})
    return defects, unvalidated


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ruling", help="only check this ruling id (e.g. G-18, M1)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    adr_text = read(ADR)
    rulings = parse_rulings(adr_text)
    if not rulings:
        print("ERROR: no `§12–§20` rulings parsed from the ADR", file=sys.stderr)
        return 2

    files = spec_files()
    if not files:
        print(f"ERROR: no spec files under {SPECS}", file=sys.stderr)
        return 2

    # Pre-read once: a ruling x identifier search is O(rulings * ids * files).
    contents = {p: read(p) for p in files}

    report, unlisted_total, section_defects_total = [], 0, 0
    matched = 0
    for r in rulings:
        if args.ruling and args.ruling.lower() not in r["id"].lower():
            continue
        matched += 1
        ids = identifiers(r["body"])
        listed = listed_files(r["homes"])
        # Recorded not-a-dependents: a resolution, not coverage and not a
        # finding. Whole-file recordings exclude the file; section-scoped
        # recordings (e.g. `Block §5`) exclude only hits inside that section.
        nd_entries = parse_not_dependent_entries(r.get("not_tail", ""))
        nd_whole = {stem for stem, sec in nd_entries if sec is None}
        nd_sect = {(stem, sec) for stem, sec in nd_entries if sec is not None}
        excluded = listed | nd_whole
        if not r["homes"].strip():
            report.append({"ruling": r["id"], "homes": "", "flag": "NO HOMES CLAUSE",
                           "dependents": []})
            unlisted_total += 1
            continue
        if not ids:
            # Zero identifiers: fall back to CITE verification (ruled
            # 2026-12-03) — a ruling written in plain prose (G-64) is still
            # checkable if every Homes section cites its id. Only a ruling
            # with neither identifiers nor a cite token is VACUOUS: a check
            # over nothing proves nothing and must fail, not pass silently.
            id_tokens = ruling_id_tokens(r["id"])
            entries = parse_homes_entries(r["homes"])
            if id_tokens and entries:
                defects, unvalidated = validate_homes_sections(
                    entries, [], id_tokens, files, contents)
                section_defects_total += len(defects)
                report.append({
                    "ruling": r["id"], "homes": r["homes"][:120],
                    "listed_files": sorted(listed),
                    "not_dependents": sorted(nd_whole),
                    "not_dependent_sections": [{"file_stem": s, "section": sec}
                                               for (s, sec) in sorted(nd_sect)],
                    "identifiers_checked": 0,
                    "ambient_dropped": [], "ambient_identifiers": [],
                    "dependents": [], "test_obligations": [],
                    "homes_section_defects": defects,
                    "homes_section_unvalidated": unvalidated,
                })
                continue
            report.append({"ruling": r["id"], "homes": r["homes"][:120],
                           "flag": "VACUOUS — no identifiers to check",
                           "identifiers_checked": 0, "dependents": []})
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
                       stem[len(s):len(s) + 1] in ("_", "") for s in excluded):
                    continue                      # listed or recorded not-a-dependent
                hit_lines = states_rule_lines(text, ident)
                if not hit_lines:
                    continue
                if all(any((stem == s or stem.startswith(s + "_") or stem.startswith(s) and
                            stem[len(s):len(s) + 1] in ("_", "")) and
                           _in_recorded_section(section_of_line(text, ln), sec)
                           for (s, sec) in nd_sect)
                       for ln in hit_lines):
                    continue                      # every normative hit sits inside a recorded not-a-dependent section
                dependents.append({"identifier": ident, "file": path.name,
                                   "line": hit_lines[0]})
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
        entries = parse_homes_entries(r["homes"])
        defects, unvalidated = validate_homes_sections(
            entries, ids, ruling_id_tokens(r["id"]), files, contents)
        section_defects_total += len(defects)
        # Ambient identifiers are reported AND checked (see module docstring).
        ambient = [i for i in ids
                   if sum(1 for text in contents.values() if i in text) >= AMBIENT]
        report.append({
            "ruling": r["id"],
            "homes": r["homes"][:120],
            "listed_files": sorted(listed),
            "not_dependents": sorted(nd_whole),
            "not_dependent_sections": [{"file_stem": s, "section": sec}
                                       for (s, sec) in sorted(nd_sect)],
            "identifiers_checked": len(ids),
            "ambient_dropped": [],
            "ambient_identifiers": sorted(ambient),
            "dependents": [{"file": f, "identifiers": sorted(set(v))}
                           for f, v in sorted(mech.items())],
            "test_obligations": [{"file": f, "identifiers": sorted(set(v))}
                                 for f, v in sorted(test.items())],
            "homes_section_defects": defects,
            "homes_section_unvalidated": unvalidated,
        })

    if args.ruling and matched == 0:
        print(f"ERROR: unknown ruling {args.ruling!r} — no §12–§20 ruling "
              f"matches it (use a ruling id such as G-18, §14 G-1, or M1)",
              file=sys.stderr)
        return 2

    failed = bool(unlisted_total or section_defects_total)
    if args.json:
        print(json.dumps({"adr": str(ADR), "rulings": report,
                          "unlisted_files": unlisted_total,
                          "section_defects": section_defects_total},
                         indent=2))
        return 1 if failed else 0

    print(f"GATE 3 — unlisted-dependent search   ({ADR.name})")
    print(f"  rulings parsed : {len(rulings)}")
    print(f"  spec files     : {len(files)}")
    print()
    clean = 0
    for r in report:
        if r.get("flag"):
            print(f"  {r['ruling']:<16} {r['flag']}  <- check the ruling, not the specs")
            continue
        if not r["dependents"] and not r["homes_section_defects"]:
            clean += 1
            print(f"  {r['ruling']:<16} ok   ({r['identifiers_checked']} ids, "
                  f"{len(r['listed_files'])} listed files)")
            continue
        print(f"  {r['ruling']:<16} {len(r['dependents'])} UNLISTED "
              f"{len(r['homes_section_defects'])} SECTION-DEFECTS "
              f"({r['identifiers_checked']} ids, {len(r['listed_files'])} listed)")
        for d in r["dependents"]:
            print(f"      {d['file']:<46} {', '.join(d['identifiers'][:6])}"
                  f"{' …' if len(d['identifiers']) > 6 else ''}")
        for d in r["homes_section_defects"]:
            print(f"      [{d['kind']}] {d['file']} §{d['section']} — {d['note']}")
        tb = r.get("test_obligations") or []
        if tb:
            print(f"      (test obligations, not Homes targets: "
                  f"{', '.join(d['file'].replace('_SubBlock_Spec.md','').replace('_Spec.md','') for d in tb)})")
    print()
    print(f"  clean={clean}  with-unlisted={len(report) - clean}")
    amb = sorted({i for r in report for i in r.get("ambient_identifiers", [])})
    if amb:
        print(f"\n  ambient identifiers (in >= {AMBIENT} files — CHECKED, not dropped):")
        print("    " + ", ".join(amb))
    if failed:
        print("\n  GATE 3 FAIL — a `Homes:` clause names a FLOOR, not a CEILING.")
        print("  For each file above: enumerate it as a consumer, or record why it is not one.")
        print("  For each section defect above: the `Homes:` clause points at a section")
        print("  that does not exist or carries none of the ruling.")
        return 1
    print("\n  GATE 3 PASS — every identifier's files are named by their ruling.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

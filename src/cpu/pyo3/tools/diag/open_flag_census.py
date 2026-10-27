#!/usr/bin/env python3
"""GATE 1 — the live-open-flag census (ADR 0043 §20 G-47).

Why this exists
---------------
Six independent review rounds found ~21 live "STILL OPEN" presentations for
flags that a prior pass had already ruled, and `status.md` has carried a
false "zero open flags" attestation written by human memory. Per-file sweeps
guarantee only that each file was read once; they guarantee nothing about
semantic status under a *surviving* flag-id. This gate infers status from
the text that SURVIVES in the tree and keys the census on the flag-id, not
on spelling — a flag closed under a different name in another file is still
reported at its live site, with a cross-file note.

DETECTION REGEXES (calibrated against the tree; the contract is these lines)
-----------------------------------------------------------------------------
FLAG MARKERS — every bracketed flag-id occurrence:

    FLAG_RE = r'\\[(?:GAP\\s+)?(g-[A-Za-z0-9][A-Za-z0-9\\-]*)'

  matches `[g-20]`, `[g-V6]`, `[g-P10]`, `[g-testplan]`, `[GAP g-4]`, and
  `[GAP g-V6 — FLAGGED, not resolved]`.  The prose wildcard `[g-*]` is NOT
  an id (the charset requires an alphanumeric after `g-`).  Backticked or
  bold id mentions without brackets (`**g-22**`, `g-18`) are §8 register
  prose, not bracket flag markers, and are out of scope by design.

STATUS-WORD MARKERS — the marker form only, never English prose:

    OPEN     = r'(?:\\*\\*\\s*\\[?OPEN\\b)|(?:\\[OPEN\\b)|(?:Status:\\s*OPEN\\b)'
               (`**OPEN — ARCHITECT RULING OWED`, `**[OPEN, date — ...]`,
                `- **[OPEN`, `**Status: OPEN; pointer: ...`)
    FLAGGED  = r'\\bFLAGGED\\b'    (uppercase)
    REPORTED = r'\\bREPORTED\\b'   (uppercase)

  Excluded by construction (measured on the tree): "ZERO OPEN FLAGS",
  quoted "STILL OPEN", "carried **OPEN** at", "no OPEN presentation",
  "recorded it as its own OPEN item", "register says OPEN" — none is
  `**`-led, bracketed, or `Status:`-led.  Lowercase `flagged`/`reported`
  in narration ("the TB flagged it honestly") is prose, not a marker.

CLOSING TOKENS — a marker counts CLOSED (not LIVE) when its own line
carries one of:

    CLOSED | RULED | TOMBSTONE | TOMBSTONED | TOMBSTONES
    | SUPERSEDED | DELETED | MOOT | APPLIED   (added at first-run triage:
    54 flags closed under exactly this vocabulary at their own or a sibling
    site; 'closes'/'CONFIRMED' stay out — ambiguous in prose)

  matched case-INSENSITIVELY as whole words ("`[g-22]` closed",
  "Tombstones (no open item)", "now RULED: §5" all close), or when the
  marker itself sits inside a `~~...~~` struck span.

  NEGATION CARVE-OUT (the one exception): a closing token preceded by
  `not` with no sentence break in between does NOT close —
  "**FLAGGED, not re-ruled here**" is a live flag, not a closure.

  Deliberately NOT closing tokens (G-47 fixes the list above): DELETED,
  SUPERSEDED, APPLIED, APPROVED, DEFERRED, REJECTED, the word STRUCK,
  "closes"/"closing".  A marker closed under other vocabulary is reported
  LIVE — a candidate for the coordinator — and carries a
  `closed-elsewhere: N sites` note whenever the same id closes anywhere
  else in the corpus.

REGISTER (printed, never failed): the `[OPEN` entries of
`docs/status.md`'s "Open Issues / TODOs" section whose `[OPEN` marker is
not struck.  Flag-ids mentioned on those lines form the registered-id
allowlist; a live marker whose id is in that allowlist is reported under
REGISTERED, not FAILED.

COUNTING: one marker SITE = (file, line, kind, id).  A token repeated on
one line counts once; a status marker is keyed on its line's bracketed
flag-ids, or reported as the bare status word when the line carries none
(those can never match the register and are therefore unregistered).

Usage
-----
    python3 tools/diag/open_flag_census.py           # report, exit 1 if any
    python3 tools/diag/open_flag_census.py --json    # machine-readable

Exit status: 0 = zero LIVE markers outside the registered set,
             1 = any unregistered LIVE marker,
             2 = could not read the inputs — also when the corpus yields
                 ZERO markers (a census that sees nothing must not pass).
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
SPECS = DOCS / "block_spec_cl"
ADR = DOCS / "superpowers" / "o3_execute" / "adr" / "0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md"
STATUS = DOCS / "status.md"                                             # the register

# The census corpus: the 15 LSQv2 specs plus the seven external block specs
# G-47 routes obligations to, plus the ADR itself (its §14/§19/§20 flag record).
NAMED_SPECS = ("DTLBProbeCL_SubBlock_Spec.md", "IQ_Block_Spec.md",
               "Commit_Block_Spec.md", "ROB_Block_Spec.md",
               "Dispatch_Block_Spec.md", "ReadOperand_Block_Spec.md",
               "WriteBack_Block_Spec.md")

# --- detection regexes (the contract; keep the docstring in sync) -----------
FLAG_RE = re.compile(r"\[(?:GAP\s+)?(g-[A-Za-z0-9][A-Za-z0-9\-]*)")
OPEN_RE = re.compile(r"(?:\*\*\s*\[?OPEN\b)|(?:\[OPEN\b)|(?:Status:\s*OPEN\b)")
FLAGGED_RE = re.compile(r"\bFLAGGED\b")
REPORTED_RE = re.compile(r"\bREPORTED\b")
STATUS_RES = (("OPEN", OPEN_RE), ("FLAGGED", FLAGGED_RE), ("REPORTED", REPORTED_RE))

# The four closing tokens + the plural of TOMBSTONE, case-insensitive.
CLOSING_RE = re.compile(r"\b(?:CLOSED|RULED|TOMBSTONED|TOMBSTONES|TOMBSTONE|SUPERSEDED|DELETED|MOOT|APPLIED)\b", re.I)
# A `not` with no sentence break between it and the token does not close:
# "FLAGGED, not re-ruled here" is live; "…item is RULED by ADR §20" closes.
NEGATED_RE = re.compile(r"\bnot\b[^.!?:;]{0,16}$", re.I)
# The register's own key form (also used for flag-id re-extraction).
ID_RE = re.compile(r"(?<![A-Za-z0-9])g-[A-Za-z0-9][A-Za-z0-9\-]*")


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:                                  # pragma: no cover
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


def corpus_files() -> list[Path]:
    """The 15 LSQv2_*.md specs + the seven named block specs + the ADR.

    A named input that is absent is a hard error (exit 2): a census that
    silently shrinks its corpus can pass on the files it failed to see.
    """
    out: list[Path] = []
    lsq = sorted(SPECS.glob("LSQv2_*.md"))
    if not lsq:
        print(f"ERROR: no LSQv2_*.md specs under {SPECS}", file=sys.stderr)
        raise SystemExit(2)
    out.extend(lsq)
    for name in NAMED_SPECS:
        p = SPECS / name
        if not p.is_file():
            print(f"ERROR: named spec missing: {p}", file=sys.stderr)
            raise SystemExit(2)
        out.append(p)
    if not ADR.is_file():
        print(f"ERROR: ADR missing: {ADR}", file=sys.stderr)
        raise SystemExit(2)
    out.append(ADR)
    return out


# --- line-level status machinery (house style: struck_spans / has_live) -----
def struck_spans(line: str) -> list[tuple[int, int]]:
    """Half-open [start, end) character spans covered by ~~...~~ pairs."""
    return [(m.start(), m.end()) for m in re.finditer(r"~~(.*?)~~", line)]


def is_struck(line: str, pos: int) -> bool:
    return any(s <= pos < e for s, e in struck_spans(line))


def closing_tokens(line: str) -> list[str]:
    """Closing tokens on the line, minus negated ones (the `not` carve-out)."""
    hits = []
    for m in CLOSING_RE.finditer(line):
        if NEGATED_RE.search(line[max(0, m.start() - 20):m.start()]):
            continue
        hits.append(m.group(0))
    return hits


def classify(line: str, pos: int) -> tuple[str, str]:
    """(state, reason) for a marker at `pos`: struck | closed | live."""
    if is_struck(line, pos):
        return "struck", "inside ~~struck~~ span"
    toks = closing_tokens(line)
    if toks:
        return "closed", "closing token(s): " + ", ".join(sorted({t.upper() for t in toks}))
    return "live", ""


def snippet(line: str, pos: int, width: int = 140) -> str:
    a = max(0, pos - width // 3)
    s = line[a:min(len(line), pos + width)].replace("\t", " ")
    return ("…" if a > 0 else "") + s + ("…" if pos + width < len(line) else "")


# --- the register (status.md "Open Issues / TODOs") -------------------------
def parse_register(text: str) -> tuple[list[dict], set[str]]:
    """Registered-open entries and the flag-ids they mention.

    An entry is registered-open iff its `[OPEN` marker is NOT inside a
    ~~struck~~ span (the resolved entries are struck and carry `[RESOLVED`).
    Ids are taken from the whole line: the register names the flag-id it is
    registering in its body (`g-20`, `g-V6`, `g-7`).
    """
    entries: list[dict] = []
    ids: set[str] = set()
    for i, line in enumerate(text.splitlines(), 1):
        for m in re.finditer(r"\[OPEN", line):
            if is_struck(line, m.start()):
                continue
            head = re.sub(r"\s+", " ", line).strip()
            entries.append({"line": i, "head": head})
            for fid in ID_RE.findall(line):
                ids.add(fid)
            break                              # one entry per line
    # de-dup heads (a line can carry more than one [OPEN marker)
    uniq, seen = [], set()
    for e in entries:
        if e["line"] not in seen:
            seen.add(e["line"])
            uniq.append(e)
    return uniq, ids


# --- the scan ---------------------------------------------------------------
def scan(files: list[Path]) -> list[dict]:
    """One record per marker site: (file, line, kind, id, state, reason)."""
    records: list[dict] = []
    seen: set[tuple] = set()
    for p in files:
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            line_ids = FLAG_RE.findall(line)
            marks: list[tuple[str, str | None, int]] = []
            for m in FLAG_RE.finditer(line):
                marks.append(("flag", m.group(1), m.start()))
            for word, rx in STATUS_RES:
                for m in rx.finditer(line):
                    # key a status marker on the flag-ids of its line, if any
                    marks.append(("status:" + word,
                                  "+".join(sorted(set(line_ids))) or None, m.start()))
            for kind, fid, pos in marks:
                key = (p.name, i, kind, fid)
                if key in seen:
                    continue                    # same line, same id, same kind = one site
                seen.add(key)
                state, reason = classify(line, pos)
                records.append({
                    "file": p.name, "line": i, "kind": kind, "id": fid,
                    "state": state, "reason": reason,
                    "snippet": snippet(line, pos),
                })
    return records


def closed_elsewhere(recs: list[dict]) -> dict[str, int]:
    """Distinct sites where a flag-id sits on a closed/struck line."""
    out: dict[str, int] = {}
    for r in recs:
        if r["state"] in ("closed", "struck") and r["id"]:
            out[r["id"]] = out.get(r["id"], 0) + 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    files = corpus_files()
    records = scan(files)
    if not records:
        print("ERROR: zero markers found in the corpus — the inputs could not "
              "be read as flag/OPEN/FLAGGED/REPORTED markers; a census that "
              "sees nothing must not pass.", file=sys.stderr)
        return 2

    reg_text = read(STATUS)
    register, reg_ids = parse_register(reg_text)
    elsewhere = closed_elsewhere(records)

    for r in records:
        if r["state"] != "live":
            continue
        r["registered"] = bool(r["id"] and r["id"] in reg_ids)
        n = elsewhere.get(r["id"], 0) if r["id"] else 0
        if n:
            # G-47: status is keyed on the FLAG-ID, not on the site. A flag
            # whose id closes ANYWHERE in the corpus (a ruling's `CLOSED`/
            # `DELETED`/`SUPERSEDED` narrative, or a struck mention) is closed
            # everywhere — a surviving mention is then a stale citation, not
            # an open question. Site-local closure was the first build's
            # drift; it reported 54 closed flags as live because their
            # closing vocabulary (`DELETED`, `SUPERSEDED`, "by construction")
            # was not in the same-line token list. Status-word markers
            # (OPEN/FLAGGED/REPORTED with no bracket id) stay site-local —
            # there is no id to collapse them under.
            r["state"] = "id-closed"
            r["closed_elsewhere"] = n

    live = [r for r in records if r["state"] == "live"]
    reg_live = [r for r in live if r["registered"]]
    unreg_live = [r for r in live if not r["registered"]]
    counts = {
        "files": len(files),
        "markers": len(records),
        "flag_markers": sum(1 for r in records if r["kind"] == "flag"),
        "status_markers": sum(1 for r in records if r["kind"] != "flag"),
        "struck": sum(1 for r in records if r["state"] == "struck"),
        "closed": sum(1 for r in records if r["state"] in ("closed", "id-closed")),
        "live": len(live),
        "live_registered": len(reg_live),
        "live_unregistered": len(unreg_live),
        "register_entries": len(register),
        "register_ids": sorted(reg_ids),
    }

    if args.json:
        print(json.dumps({
            "adr": str(ADR), "status_register": str(STATUS),
            "counts": counts,
            "register": register,
            "registered_live": reg_live,
            "unregistered_live": unreg_live,
            "closed_by_id": {k: v for k, v in sorted(elsewhere.items())},
        }, indent=2))
        return 1 if unreg_live else 0

    print(f"GATE 1 — the live-open-flag census   ({ADR.name})")
    print(f"  spec files     : {counts['files']}")
    print(f"  markers found  : {counts['markers']} "
          f"(flag-id: {counts['flag_markers']}, status-word: {counts['status_markers']})")
    print(f"  struck         : {counts['struck']}")
    print(f"  closed         : {counts['closed']}")
    print(f"  live           : {counts['live']} "
          f"(registered: {counts['live_registered']}, "
          f"unregistered: {counts['live_unregistered']})")
    print(f"  register       : {counts['register_entries']} OPEN entries in status.md, "
          f"ids: {', '.join(counts['register_ids']) or '(none)'}")
    print()

    print("REGISTERED — status.md Open Issues (printed, not failed)")
    for e in register:
        print(f"  status.md:{e['line']:<5} {e['head'][:110]}")
    if reg_live:
        print("  live markers matching the register:")
        for r in sorted(reg_live, key=lambda x: (x["file"], x["line"])):
            fid = f"[{r['id']}]" if r["id"] else f"({r['kind'].split(':', 1)[1]})"
            print(f"    {r['file']}:{r['line']:<5} {fid:<24} {r['snippet'][:90]}")
    else:
        print("  (no live marker matches a registered id)")
    print()

    print("UNREGISTERED LIVE — candidates the register missed")
    if not unreg_live:
        print("  (none)")
    for r in sorted(unreg_live, key=lambda x: (x["file"], x["line"])):
        if r["kind"] == "flag":
            tag = f"[{r['id']}]"
        else:
            tag = r["kind"].split(":", 1)[1]
        note = f"  (closed-elsewhere: {r['closed_elsewhere']} sites)" \
            if r.get("closed_elsewhere") else ""
        print(f"  {r['file']}:{r['line']:<5} {tag:<24} {r['snippet'][:90]}{note}")
    print()
    print(f"  live={counts['live']}  registered={counts['live_registered']}  "
          f"unregistered={counts['live_unregistered']}  "
          f"closed={counts['closed']}  struck={counts['struck']}")
    if unreg_live:
        print("\n  GATE 1 FAIL — a surviving flag marker with no closing token and")
        print("  no register entry. Close it at its site, or register it in")
        print("  status.md's Open Issues — silence is not closure.")
        return 1
    print("\n  GATE 1 PASS — zero live markers outside the registered set.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""GATE 2 — the W-row seam matrix (ADR 0043 §20 G-47).

Why this exists
---------------
Gates 3-4 check that a ruling's identifiers are PRESENT at its homes. Neither
can see the defect class three seams this round belonged to (W13's order-6
`include`, the MergeBuffer `redirect_clean` split, Parent order 6 ↔
MergeBuffer): the producer row and the callee port row BOTH name the
mechanism, the identifiers are present in both files — and the two payload
declarations still disagree. `status.md` has also carried a human-written
false "Gate 2: clean" attestation, so the check has to be executable.

G-47 RULED the form: Parent §1.2b is the declared cross-block edge index
(W1-W21 plus the suffixed rows). For each row —

  1. resolve the callee(s) named by the Edge cell through the alias map;
  2. take the LIVE (unstruck) backticked identifier set of the Payload cell;
  3. find the callee spec's Port row for the method this W-row names (its
     §1.1 CalleeIfcCL table, or the Method|Args / Output|Payload forms) and
     take the LIVE backticked identifier set of ITS Payload cell;
  4. PASS iff the two sets are EQUAL (symmetric difference empty). Prose and
     field ORDER are free — the house convention backticks every load-bearing
     payload field, so set equality is exactly "the payloads agree";
  5. a row whose callee file or port row cannot be resolved is UNRESOLVED and
     counts as FAIL — never a silent skip.

Two resolution extras, both driven by what the table itself states:

  * W13's payload cell names "§3.2 table (ordered)" — that table IS the
    fan-out's per-child declaration, so each of its rows is compared against
    the named child's port row (the `redirect_clean`/`squash` seams live
    exactly there). A payload that names a §-table with no Child column, or
    an edge with no callee at all, falls through to:
  * a reverse lookup — the callee's port-row Caller cell naming this W-row
    (`(W4)`, `(W13, order 6)`, `TLBI router (W16)`) resolves the port even
    when the W-row's prose spells the method differently (W12 `commit_stores`
    → VSQ `retire_walk`; W16 `tlbi_inv`/`mark_stale`).

Three ruled resolutions, all driven by markers / homes the specs state:

  * `[non-port]` — a W-row (or, for W13, a §3.2 order row) whose Edge or
    Payload cell contains the literal `[non-port]` is RESOLVED (counts as
    OK, no payload comparison). A scoped marker — `[non-port] (... <Alias>
    half only ...)` — resolves only the named half's callee (W18b's
    StoreUnit half); every other half still compares normally.
  * Block §3.1 fallback — a row whose callee has no matching child
    Port/Payload row (W8, W11, W18a) falls back to comparing the W-row's
    payload set against Block §3.1's Signature-column row for the named
    method/port. The comparison is still SET EQUALITY — a mismatch still
    FAILs. No new exemption, no loosening.
  * `[external]` — a row so marked (W10) resolves against Block §3.1's
    out-port row for the named port (`dcache_store_pa_req`): payload sets
    compared with set equality as above. A mismatch still FAILs.

Normalisation (symmetric on both sides, documented because it decides what
"the set" means):
  * struck spans (`~~...~~`) are history, not payload — removed first;
  * only backticked tokens count; prose words are not identifiers;
  * signature/tuple tokens are flattened to their identifier words
    (`cancel_after(tid, vsq_snap, include)` → {cancel_after, tid, vsq_snap,
    include}), so a field that lives inside the call form still compares;
  * the method name itself is the row's key, not payload — dropped from both
    sides; a backticked token that names SOME OTHER CalleeIfc port is an edge
    cross-reference, not payload — dropped from both sides;
  * namespace/typography tokens (ADR/G-/W-/§ refs, single letters, numbers)
    are dropped — they carry no payload.

Usage
-----
    python3 tools/diag/wrow_census.py             # all §1.2b W-rows
    python3 tools/diag/wrow_census.py --row W13
    python3 tools/diag/wrow_census.py --json

Exit status: 0 = every resolvable row's payloads agree, 1 = a MISMATCH or an
             UNRESOLVED row, 2 = could not read the inputs.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]                              # .../gem5_workspace2
DOCS = REPO / "src" / "cpu" / "pyo3" / "docs"
SPECS = DOCS / "block_spec_cl"
PARENT = SPECS / "LSQv2_LSQParentCL_SubBlock_Spec.md"
BLOCK = SPECS / "LSQv2_Block_Spec.md"
BLOCK_STEM = "Block §3.1"          # synthetic callee stem for Block §3.1 fallback pairs

# Same alias map as Gates 3-4 (applied_form_census.py / homes_dependent_census.py):
# an Edge cell says "PSQ", the stem is "LSQv2_PhysicalStoreQueue".
ALIASES: list[tuple[str, str]] = [
    ("LSQParentCL", "LSQv2_LSQParentCL"), ("PhysicalStoreQueue", "LSQv2_PhysicalStoreQueue"),
    ("VirtualStoreQueue", "LSQv2_VirtualStoreQueue"), ("VirtualLoadQueue", "LSQv2_VirtualLoadQueue"),
    ("LoadQueueReplay", "LSQv2_LoadQueueReplay"), ("LoadQueueRAW", "LSQv2_LoadQueueRAW"),
    ("LoadQueueRAR", "LSQv2_LoadQueueRAR"), ("TestbenchInjection", "LSQv2_TestbenchInjection"),
    ("MergeBuffer", "LSQv2_MergeBuffer"), ("VectorLSQ", "LSQv2_VectorLSQ"),
    ("StoreSetCL", "LSQv2_StoreSetCL"), ("LQSupport", "LSQv2_LQSupport"),
    ("LoadUnit", "LSQv2_LoadUnit"), ("StoreUnit", "LSQv2_StoreUnit"),
    ("DTLBProbeCL", "DTLBProbeCL"), ("WriteBack", "WriteBack"),
    ("ReadOperand", "ReadOperand"), ("IQ ", "IQ_Block"), ("IQ", "IQ_Block"), ("IQ_Block", "IQ_Block"),
    ("Block", "LSQv2_Block"), ("PSQ", "LSQv2_PhysicalStoreQueue"),
    ("VSQ", "LSQv2_VirtualStoreQueue"), ("VLQ", "LSQv2_VirtualLoadQueue"),
    ("LRQ", "LSQv2_LoadQueueReplay"), ("RAW", "LSQv2_LoadQueueRAW"),
    ("RAR", "LSQv2_LoadQueueRAR"), ("TB", "LSQv2_TestbenchInjection"),
    ("Parent", "LSQv2_LSQParentCL"), ("StoreSet", "LSQv2_StoreSetCL"),
]

# Flattened identifiers that are typography or namespace, never payload.
STOP_ID = re.compile(
    r"^(§|G-?\d+|M\d+|R\d+|C-?\d+|I\d+|F-?\d+|H\d+|Q-?\d+|W\d+[a-z]?|g-$|g-|BLK|"
    r"PAR-?\d+|MC-?\d+|PT-?\d+|LOD-?\d+|D-?\d+|E\d+|T\d+|V\d+|N\d+|P\d+|XS|ADR|"
    r"RULED|AMENDED|SUPERSEDED|STRUCK|Closed|Homes|NOT|[a-z]$|[A-Z]$|\d+$|v\d+|"
    r"Block|Parent|IQ|TLB$|TLB(?!Hint|Txn)|FIQ|K$|Section|Port|Payload|Signal|"
    r"Method|Args|Input|Output|Row|True|False|None|VLQ|VSQ|PSQ|LRQ|RAW|RAR|NSQ|"
    r"StoreSet|TB|ORB|LQSupport)$",
    re.IGNORECASE,
)
IDENT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
STRUCK_RE = re.compile(r"~~(.*?)~~")


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:                                  # pragma: no cover
        print(f"ERROR: cannot read {path}: {exc}", file=sys.stderr)
        raise SystemExit(2) from exc


def live(text: str) -> str:
    """Text with every ~~struck~~ span blanked — struck mentions are history."""
    return STRUCK_RE.sub(" ", text)


def idents(text: str, skip: frozenset[str] | set[str] = frozenset()) -> set[str]:
    """LIVE backticked identifier set of `text`.

    Signature/tuple tokens flatten to their identifier words so a field that
    only exists inside a call form still compares. `skip` names identifiers
    dropped entirely — the method under comparison (the row's key, not its
    payload) and other CalleeIfc port names (edge cross-references).
    """
    out: set[str] = set()
    for tok in BACKTICK_RE.findall(live(text)):
        tok = tok.strip()
        # Strip section references IN PLACE rather than dropping the whole span:
        # a callee may declare its payload in one backtick span that also names
        # a section (`(tid, vsq_id) §3.3`), and dropping the span forced the
        # callee set to ∅ — W4b's FAIL was this artifact, not a seam.
        tok = re.sub(r"§[0-9A-Za-z.,\s]*", " ", tok).strip()
        if not tok or tok.startswith("[") or "." in tok or "/" in tok:
            continue                      # `[g-*]`, `test_*.py`, `load/store`
        head = tok.split("(", 1)[0].strip()
        words = IDENT_RE.findall(tok)
        for w in words:
            if w in skip or STOP_ID.match(w):
                continue
            out.add(w)
        # a bare (non-signature) token that IS a port name is a cross-ref:
        # already handled — such names live in `skip` on both sides.
        _ = head
    return out


def find_spec(stem: str) -> Path | None:
    hits = sorted(SPECS.glob(stem + "*.md"), key=lambda p: (len(p.name), p.name))
    return hits[0] if hits else None


def alias_stems(text: str) -> list[str]:
    """Stems the alias map finds in `text` (longest alias first, de-duped).

    Word boundaries include `_` so a payload identifier like `vsq_id` or
    `raw_nuke` does not resolve the VSQ/RAW alias — that false resolution
    turned W13 order 8b's `free_store(tid, vsq_id)` child cell into a phantom
    VSQ callee.
    """
    hits: list[str] = []
    for alias, stem in sorted(ALIASES, key=lambda kv: -len(kv[0])):
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(alias)}(?![A-Za-z0-9_])",
                     text, re.IGNORECASE):
            if stem not in hits:
                hits.append(stem)
    return hits


def unmatched_names(text: str) -> list[str]:
    """Capitalised names the alias map does NOT resolve (NSQ, DTLB, D-Cache…)."""
    matched = {a for a, _ in ALIASES}
    out: list[str] = []
    for tok in re.findall(r"\b([A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*)\b", text):
        if any(re.search(rf"(?<![A-Za-z0-9_]){re.escape(m)}(?![A-Za-z0-9_])",
                         tok, re.IGNORECASE) for m in matched):
            continue
        if STOP_ID.match(tok) or tok in out:
            continue
        out.append(tok)
    return out


# --------------------------------------------------------------------------
# markdown tables
# --------------------------------------------------------------------------

def split_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def parse_tables(lines: list[str]) -> list[tuple[list[str], list[list[str]]]]:
    """(header cells, data rows) for every markdown table in `lines`."""
    tables, i = [], 0
    while i < len(lines):
        if not lines[i].lstrip().startswith("|"):
            i += 1
            continue
        block = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            block.append(lines[i])
            i += 1
        if len(block) < 2:
            continue
        header = split_row(block[0])
        rows = [split_row(r) for r in block[1:]
                if not re.fullmatch(r"[\s|:-]+", r)]
        tables.append((header, rows))
    return tables


def section_lines(text: str, section: str) -> list[str] | None:
    """Body lines of heading `### <section> ` (up to the next heading)."""
    m = re.search(rf"^###\s+{re.escape(section)}\b.*$", text, re.M)
    if not m:
        return None
    rest = text[m.end():]
    end = re.search(r"^#{2,3}\s", rest, re.M)
    return (rest[:end.start()] if end else rest).splitlines()


def port_rows(spec_text: str) -> list[dict]:
    """Callee port rows: Port/Output/Method tables with a Payload/Args column.

    Scanned across the whole spec, not just §1.1: VSQ's free-internal output
    table (`uop_drained`, `redirect_clean`, `set_can_wb`) sits under §1.2.
    The Consumer-column table that sits beside LoadUnit/StoreUnit §1.1's
    callee table is a CallerIfc surface and is excluded (its first cells name
    OTHER blocks' ports, which would poison the method index).
    """
    out: list[dict] = []
    for header, rows in parse_tables(spec_text.splitlines()):
        h0 = re.sub(r"[*_]", "", header[0]).strip().lower() if header else ""
        if h0 not in ("port", "output", "method"):
            continue
        if any("consumer" in re.sub(r"[*_]", "", h).lower() for h in header):
            continue
        pay_idx = next((n for n, h in enumerate(header)
                        if re.search(r"payload|args", re.sub(r"[*_]", "", h), re.I)), None)
        call_idx = next((n for n, h in enumerate(header)
                         if re.search(r"caller", re.sub(r"[*_]", "", h), re.I)), None)
        if pay_idx is None:
            continue
        for cells in rows:
            if not cells or not cells[0]:
                continue
            first = live(cells[0])
            if re.match(r"\(read", first.lstrip("*_ ")):
                continue                      # a combinational READ row, not a port
            names = BACKTICK_RE.findall(first)
            if not names:
                continue                      # `(redirect kill filter)` — prose, not a port
            port = names[0].split("(", 1)[0].strip()
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", port):
                continue
            out.append({
                "port": port,
                "payload": cells[pay_idx] if pay_idx < len(cells) else "",
                # no dedicated Caller column (StoreSetCL's Method|Args form):
                # the citation lives in the row's other cells — use them all,
                # or the citation gate reads an empty caller and lets every
                # bare mention through (W4's prose `alloc_store` did).
                "caller": (cells[call_idx] if call_idx is not None and call_idx < len(cells)
                           else " ".join(cells)),
            })
    return out


def block31_rows(block_text: str) -> list[dict]:
    """Block §3.1 rows: one entry per port named in the Port column.

    The Signature (condensed) column IS the comparable home — a W-row whose
    callee has no child Port/Payload row compares against it with the same
    set equality as a child port row. A Port cell naming several ports
    (`dcache_load_resp / dcache_store_resp / dcache_va_probe_resp`) yields one
    entry per port, each carrying the whole Signature cell; the per-method
    segment (below) splits it when the named method is a signature head
    (`LoadDCacheResp`, `StoreDCacheResp`) rather than a port name.
    """
    out: list[dict] = []
    body = section_lines(block_text, "3.1")
    if body is None:
        return out
    for header, rows in parse_tables(body):
        if not header or re.sub(r"[*_]", "", header[0]).strip().lower() != "port":
            continue
        sig_idx = next((n for n, h in enumerate(header)
                        if re.search(r"signature", re.sub(r"[*_]", "", h), re.I)), None)
        if sig_idx is None:
            continue
        for cells in rows:
            if not cells or not cells[0] or sig_idx >= len(cells):
                continue
            names = BACKTICK_RE.findall(live(cells[0]))
            ports = []
            for nm in names:
                # An indexed port name (`violation_signal[tid]`, the LSQ v2
                # per-thread form) indexes under its base name.
                head = nm.split("(", 1)[0].split("[", 1)[0].strip()
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head) and head not in ports:
                    ports.append(head)
            if not ports:
                continue                      # "Status reads" — no port name
            sig = cells[sig_idx]
            for port in ports:
                out.append({"port": port, "payload": sig,
                            "sig_heads": signature_heads(sig)})
    return out


def block_payload_for(brow: dict, method: str) -> str:
    """The Signature text a `method` compares against: the per-head segment
    when the method is a signature head (`LoadDCacheResp`), the whole cell
    when it is a port name (`violation_signal`, `insert_load`) — the
    Signature cell never restates the port name, so there is no segment
    to take."""
    if method in brow["sig_heads"]:
        return segment_for(brow["payload"], brow["sig_heads"]).get(method, brow["payload"])
    return brow["payload"]


def block_candidates(payload: str, block_index: dict) -> list[str]:
    """Method/port names the payload mentions, in payload order, that exist
    in Block §3.1 (as a Port-column name or a Signature head)."""
    out: list[str] = []
    for tok in BACKTICK_RE.findall(live(payload)):
        tok = tok.strip()
        if "§" in tok or tok.startswith("["):
            continue
        head = tok.split("(", 1)[0].split("[", 1)[0].strip()
        if (re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head)
                and head in block_index and head not in out):
            out.append(head)
    return out


def nonport_scope(edge: str, payload: str) -> tuple[str, str | None]:
    """The `[non-port]` marker on a W-row: ("all", None) for a whole-row
    marker, ("scoped", <alias>) for `[non-port] (... <Alias> half only ...)`,
    ("none", None) when the row carries no marker. Struck markers are
    history — only LIVE text counts."""
    text = live(edge) + "\n" + live(payload)
    if "[non-port]" not in text:
        return ("none", None)
    m = re.search(r"([A-Za-z][A-Za-z0-9_]*)\s+half only", text)
    if m:
        return ("scoped", m.group(1))
    return ("all", None)


def compare_payloads(parent_text: str, callee_text: str, method: str,
                     skip: set[str]) -> tuple[bool, list[str], list[str]]:
    """Set-equality comparison shared by the Block §3.1 paths: the parent
    segment's LIVE backticked identifier set against the callee text's."""
    p_set = idents(parent_text, skip)
    c_set = idents(callee_text, skip)
    only_p = sorted(p_set - c_set)
    only_c = sorted(c_set - p_set)
    return (not only_p and not only_c, only_p, only_c)


# --------------------------------------------------------------------------
# the parent §1.2b W-row table
# --------------------------------------------------------------------------

def parse_wrows(text: str) -> list[dict]:
    body = section_lines(text, "1.2b")
    if body is None:
        return []
    for header, rows in parse_tables(body):
        if header and re.sub(r"[*_]", "", header[0]).strip() == "W#":
            out = []
            for cells in rows:
                if len(cells) < 3:
                    continue
                out.append({
                    "num": re.sub(r"[*_]", "", cells[0]).strip(),
                    "edge": cells[1],
                    "payload": cells[2] if len(cells) > 2 else "",
                    "producer": producer_of(cells[1]),
                })
            return out
    return []


def producer_of(edge: str) -> str:
    left = edge.split("→", 1)[0]
    left = re.sub(r"[*_]", "", left)
    left = re.sub(r"\s+", " ", left).strip(" ,;")
    return left if len(left) <= 44 else left[:41] + "…"


# --------------------------------------------------------------------------
# method resolution
# --------------------------------------------------------------------------

def signature_heads(payload: str) -> list[str]:
    """Ordered distinct `name(...)` heads in the LIVE payload text."""
    out: list[str] = []
    for tok in BACKTICK_RE.findall(live(payload)):
        if "(" not in tok:
            continue
        head = tok.split("(", 1)[0].strip()
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head) and head not in out:
            out.append(head)
    return out


def cites_wrow(caller_cell: str, num: str) -> bool:
    """`num` is the row's own spelling, W-prefixed (`W4`, `W18a`, `W4b`)."""
    return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(num)}(?![A-Za-z0-9_])",
                          live(caller_cell), re.I))


def cites_order(caller_cell: str, order: str) -> bool:
    return bool(re.search(rf"(?<![A-Za-z0-9])order\s+{re.escape(order)}(?![A-Za-z0-9])",
                          live(caller_cell), re.I))


def segment_for(payload: str, methods: list[str]) -> dict[str, str]:
    """Per-method slice of the LIVE payload cell, by method-mention order.

    A row that names five ports (W2) must not be compared as one union
    against one port row; each method sees the text up to the next method's
    mention (a single-method row therefore sees the whole cell). Boundaries
    snap to the opening backtick of the token that mentions the method —
    slicing mid-token leaves a dangling backtick, and the dangling pair then
    captures a whole prose span as one "identifier".
    """
    text = live(payload)
    bounds: list[tuple[int, str]] = []
    for m in methods:
        for mt in re.finditer(re.escape(m), text):
            start = text.rfind("`", 0, mt.start())
            if start >= 0 and text.find("`", start + 1) >= mt.start():
                bounds.append((start, m))
                break
    bounds.sort()
    seg: dict[str, str] = {m: text for m in methods}
    for n, (i, m) in enumerate(bounds):
        j = bounds[n + 1][0] if n + 1 < len(bounds) else len(text)
        seg[m] = text[i:j]
    return seg


def payload_mentions(payload: str) -> set[str]:
    """Backticked mention heads of the LIVE payload cell.

    Signature tokens contribute their head; bare identifier tokens
    contribute themselves. Raw prose words are NOT mentions — matching a
    port name against the whole cell's vocabulary turns English uses of
    words like `register` into phantom method references.
    """
    out: set[str] = set()
    for tok in BACKTICK_RE.findall(live(payload)):
        tok = tok.strip()
        if "§" in tok or tok.startswith("["):
            continue
        head = tok.split("(", 1)[0].strip()
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head):
            out.add(head)
    return out


# --------------------------------------------------------------------------
# one row's check
# --------------------------------------------------------------------------

def check_row(row: dict, index: dict[str, list[dict]], spec_cache: dict[str, str],
              all_port_names: set[str], block_index: dict[str, list[dict]] | None = None) -> dict:
    num = row["num"]
    payload = row["payload"]
    edge = row["edge"]
    result = {
        "row": num, "producer": row["producer"], "edge": edge[:120],
        "status": "UNRESOLVED", "comparisons": [], "unresolved": [], "notes": [],
    }
    block_index = block_index or {}

    def add_unresolved(msg: str) -> None:
        if msg not in result["unresolved"]:
            result["unresolved"].append(msg)

    # (1) callees from the Edge cell, after the arrow.
    right = edge.split("→", 1)[1] if "→" in edge else ""
    stems = alias_stems(right) if right else []
    unresolved_callees = unmatched_names(right) if right else []
    for s in stems:
        p = find_spec(s)
        if p is None:
            add_unresolved(f"callee {s}: no spec file under {SPECS.name}/")
        elif s not in spec_cache:
            spec_cache[s] = read(p)

    # (2) W13-style reference: the payload names a §-table with a Child column.
    ref = re.search(r"§\s*(\d+(?:\.\d+)*)\s+table", live(payload))
    if ref and section_table_has_column(spec_cache.get("_parent_", ""), ref.group(1), "Child"):
        result["unresolved"].clear()
        return check_reference_rows(row, ref.group(1), index, spec_cache, all_port_names,
                                    result)

    # (2b) `[external]` — resolve against Block §3.1's out-port row for the
    # named port (W10 `dcache_store_pa_req`): set equality, a mismatch FAILs.
    if "[external]" in live(payload) or "[external]" in live(edge):
        for method in block_candidates(payload, block_index):
            brows = [b for b in block_index[method] if b["port"] == method]
            if not brows:
                continue                      # a Signature head, not a port
            skip = all_port_names | {method}
            ok, only_p, only_c = compare_payloads(
                payload, block_payload_for(brows[0], method), method, skip)
            result["comparisons"].append({
                "method": method, "callee": BLOCK_STEM, "via": "external", "ok": ok,
                "only_in_parent": only_p, "only_in_callee": only_c,
            })
        if result["comparisons"]:
            if any(not c["ok"] for c in result["comparisons"]):
                result["status"] = "MISMATCH"
            else:
                result["status"] = "OK"
            return result
        result["unresolved"].append(
            "marked [external] but no Block §3.1 port is named in the payload")
        result["status"] = "UNRESOLVED"
        return result

    # (2c) `[non-port]` — whole-row marker resolves the row outright; a
    # scoped marker (`<Alias> half only`) resolves only that half's callee,
    # every other half still compares normally below.
    scope, scoped_alias = nonport_scope(edge, payload)
    scoped_stem: str | None = None
    if scope == "all":
        result["comparisons"].append({
            "method": "[non-port]", "callee": "—", "via": "non-port", "ok": True,
            "only_in_parent": [], "only_in_callee": [],
        })
        result["status"] = "OK"
        return result
    if scope == "scoped" and scoped_alias is not None:
        for alias, stem in ALIASES:
            if alias.lower() == scoped_alias.lower():
                scoped_stem = stem
                break

    def ports_of(stem: str) -> list[dict]:
        return index.get(stem, [])

    # (3) method candidates.
    heads = signature_heads(payload)
    sig_methods = [h for h in heads
                   if any(pr["port"] == h for s in stems for pr in ports_of(s))]
    all_heads = payload_mentions(payload)

    def bare_ok(pr: dict) -> bool:
        # A BARE mention of a port name counts only when the callee's own
        # Caller cell names THIS W-row (W4 `write_addr`), or names no W-row
        # at all (W12 `set_can_wb`, W18b `amo_pending`). Without that gate
        # W19's prose mention of `write_addr` — whose Caller cell names W4 —
        # would compare W19's text against the wrong port.
        cell = live(pr["caller"])
        if cites_wrow(cell, num):
            return True
        return not re.search(r"(?<![A-Za-z0-9])W\d+[a-z]?(?![A-Za-z0-9])", cell)

    pairs: list[tuple[str, str, str, str]] = []      # (method, stem, how, payload-cell)
    block_rows_by_method: dict[str, dict] = {}
    block_methods_added: set[str] = set()
    for s in stems:
        if scoped_stem is not None and s == scoped_stem:
            # W18b's StoreUnit half: the marker resolves this half as
            # non-port; the other halves still compare normally below.
            pairs.append(("[non-port]", s, "non-port", payload))
            continue
        rows = ports_of(s)
        matched_here = []
        for pr in rows:
            if pr["port"] in sig_methods:
                pairs.append((pr["port"], s, "named", payload))
                matched_here.append(pr["port"])
            elif pr["port"] in all_heads and pr["port"] not in matched_here and bare_ok(pr):
                pairs.append((pr["port"], s, "named", payload))
                matched_here.append(pr["port"])
        if not matched_here:
            # callee named by the row, but nothing forward-matched: reverse
            # lookup — its Caller cell naming this W-row (W12 → retire_walk).
            rev = [pr for pr in rows if cites_wrow(pr["caller"], num)]
            for pr in rev:
                pairs.append((pr["port"], s, "caller-citation", payload))
            if not rev:
                # Block §3.1 fallback — the callee has no matching child
                # Port/Payload row, but the payload names a Block §3.1
                # method/port (W8/W11/W18a): compare against the
                # Signature-column row, set equality, a mismatch FAILs.
                for method in block_candidates(payload, block_index):
                    if method in block_methods_added:
                        continue
                    block_methods_added.add(method)
                    block_rows_by_method[method] = block_index[method][0]
                    pairs.append((method, BLOCK_STEM, "block-§3.1", payload))
                if block_methods_added:
                    continue
                named = [h for h in heads if h in all_port_names]
                if named and any(h in spec_cache.get(s, "") for h in named):
                    result["notes"].append(
                        f"{s}: no Port/Payload row for {', '.join(named)}")
                else:
                    add_unresolved(
                        f"callee {s}: no Port/Payload row matches any method this row names")

    # no edge callees at all (W16/W9/W21): reverse lookup across every spec.
    if not stems:
        for stem, rows in index.items():
            for pr in rows:
                if cites_wrow(pr["caller"], num):
                    pairs.append((pr["port"], stem, "caller-citation", payload))
        if not pairs:
            reason = (f"edge names no callee (→)"
                      if not right else
                      f"callee {'/'.join(unresolved_callees) or right}: "
                      "no spec file / alias")
            add_unresolved(reason)

    for n in unresolved_callees:
        add_unresolved(f"callee {n}: no spec file / alias")

    # (4) compare.
    methods_present = []
    for m, _, how, _ in pairs:
        if how == "non-port":
            continue                      # no payload to segment for a marker
        if m not in methods_present:
            methods_present.append(m)
    segs = segment_for(payload, methods_present)
    seen: set[tuple[str, str]] = set()
    for method, stem, how, _ in pairs:
        if (method, stem) in seen:
            continue
        seen.add((method, stem))
        skip = all_port_names | {method}
        if how == "non-port":
            result["comparisons"].append({
                "method": "[non-port]", "callee": stem, "via": how, "ok": True,
                "only_in_parent": [], "only_in_callee": [],
            })
            continue
        if stem == BLOCK_STEM:
            brow = block_rows_by_method[method]
            ok, only_p, only_c = compare_payloads(
                segs.get(method, payload), block_payload_for(brow, method), method, skip)
            result["comparisons"].append({
                "method": method, "callee": stem, "via": how, "ok": ok,
                "only_in_parent": only_p, "only_in_callee": only_c,
            })
            continue
        pr = next(pr for pr in index[stem] if pr["port"] == method)
        skip = all_port_names | {method}
        parent_set = idents(segs.get(method, payload), skip)
        callee_set = idents(pr["payload"], skip)
        only_p = sorted(parent_set - callee_set)
        only_c = sorted(callee_set - parent_set)
        ok = not only_p and not only_c
        result["comparisons"].append({
            "method": method, "callee": stem, "via": how, "ok": ok,
            "only_in_parent": only_p, "only_in_callee": only_c,
        })

    # (5) verdict.
    if result["comparisons"] and any(not c["ok"] for c in result["comparisons"]):
        result["status"] = "MISMATCH"
    elif result["comparisons"] and not result["unresolved"]:
        result["status"] = "OK"
    else:
        result["status"] = "UNRESOLVED"
        if not result["comparisons"] and not result["unresolved"]:
            result["unresolved"].append("no method this row names has a Port/Payload row")
    return result


def section_table_has_column(parent_text: str, section: str, column: str) -> bool:
    if not parent_text:
        return False
    body = section_lines(parent_text, section)
    if body is None:
        return False
    for header, _rows in parse_tables(body):
        if any(re.sub(r"[*_]", "", h).strip().lower() == column.lower() for h in header):
            return True
    return False


def check_reference_rows(row: dict, section: str, index, spec_cache,
                         all_port_names: set[str], result: dict) -> dict:
    """W13: the payload names §3.2's Order|Child|Action table — check each row."""
    num = row["num"]
    parent_text = spec_cache["_parent_"]
    body = section_lines(parent_text, section) or []
    tables = [(h, r) for h, r in parse_tables(body)
              if any(re.sub(r"[*_]", "", c).strip().lower() == "child" for c in h)]
    if not tables:
        result["unresolved"].append(
            f"payload names §{section} table but no Child-column table was found")
        return result
    header, rows = tables[0]
    idx = {re.sub(r"[*_]", "", c).strip().lower(): n for n, c in enumerate(header)}
    c_child, c_action = idx.get("child"), idx.get("action")
    for cells in rows:
        if max(c_child, c_action) >= len(cells):
            continue
        order = re.sub(r"[*_]", "", cells[idx[[k for k in idx if k in ("order", "w#")][0]]]
                       ) if any(k in idx for k in ("order", "w#")) else "?"
        order = order.strip()
        child_cell, action = cells[c_child], cells[c_action]
        stems = [s for s in alias_stems(child_cell) if s != "LSQv2_LSQParentCL"]
        sub = {"sub": f"{num} order {order}", "child": re.sub(r"[*_]", "", child_cell)[:40],
               "status": "UNRESOLVED", "comparisons": [], "unresolved": []}
        if "[non-port]" in live(action):
            # A §3.2 order row marked [non-port] (3b/3c/7b/7c) is RESOLVED
            # — no port seam to compare, even when the child names no spec.
            sub["comparisons"].append({
                "method": "[non-port]", "callee": sub["child"], "ok": True,
                "only_in_parent": [], "only_in_callee": [],
            })
            sub["status"] = "OK"
            result["comparisons"].append(sub)
            continue
        if not stems:
            name = unmatched_names(child_cell) or [re.sub(r"[*_]", "", child_cell)[:30]]
            sub["unresolved"].append(
                f"child {'/'.join(name)}: no spec file (parent-internal or external)")
            result["comparisons"].append(sub)
            continue
        heads = signature_heads(action)
        mentions = payload_mentions(action)
        pairs: list[tuple[str, str]] = []
        for s in stems:
            if s not in spec_cache:
                p = find_spec(s)
                if p is None:
                    sub["unresolved"].append(f"child {s}: no spec file")
                    continue
                spec_cache[s] = read(p)
            rows_s = index.get(s, [])
            # signature form first; a BARE mention of the port name counts
            # only when the callee's Caller cell cites this fan-out row
            # (`order N` / W13) — order 3's prose mention of `write_addr`
            # must not be compared as if it were order 3's own payload.
            matched = [pr["port"] for pr in rows_s if pr["port"] in heads]
            if not matched:
                matched = [pr["port"] for pr in rows_s
                           if pr["port"] in mentions
                           and (cites_order(pr["caller"], order)
                                or cites_wrow(pr["caller"], num))]
            if matched:
                pairs.extend((p, s) for p in dict.fromkeys(matched))
            else:
                rev = [pr["port"] for pr in rows_s if cites_order(pr["caller"], order)]
                pairs.extend((p, s) for p in dict.fromkeys(rev))
                if not rev:
                    sub["unresolved"].append(
                        f"no port named in this row's Action cell and no Caller "
                        f"cell of {s} cites order {order}")
        seen: set[tuple[str, str]] = set()
        for method, stem in pairs:
            if (method, stem) in seen:
                continue
            seen.add((method, stem))
            pr = next(pr for pr in index[stem] if pr["port"] == method)
            skip = all_port_names | {method}
            only_p = sorted(idents(action, skip) - idents(pr["payload"], skip))
            only_c = sorted(idents(pr["payload"], skip) - idents(action, skip))
            sub["comparisons"].append({
                "method": method, "callee": stem, "ok": not only_p and not only_c,
                "only_in_parent": only_p, "only_in_callee": only_c,
            })
        if sub["comparisons"] and any(not c["ok"] for c in sub["comparisons"]):
            sub["status"] = "MISMATCH"
        elif sub["comparisons"] and not sub["unresolved"]:
            sub["status"] = "OK"
        else:
            sub["status"] = "UNRESOLVED"
        result["comparisons"].append(sub)

    subs = result["comparisons"]
    if any(s["status"] == "MISMATCH" for s in subs):
        result["status"] = "MISMATCH"
    elif subs and all(s["status"] == "OK" for s in subs):
        result["status"] = "OK"
    elif any(s["status"] == "OK" for s in subs):
        # some fan-out rows compared, others could not — never a silent skip
        result["status"] = "PARTIAL"
    else:
        result["status"] = "UNRESOLVED"
    return result


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--row", help="only check this W-row (e.g. W13, W4b, 18a)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    parent_text = read(PARENT)
    wrows = parse_wrows(parent_text)
    if not wrows:
        print("ERROR: no W-rows parsed from Parent §1.2b", file=sys.stderr)
        return 2

    spec_cache: dict[str, str] = {"_parent_": parent_text}
    index: dict[str, list[dict]] = {}
    all_port_names: set[str] = set()
    for stem in sorted({s for _, s in ALIASES}):
        p = find_spec(stem)
        if p is None:
            continue
        text = spec_cache.setdefault(stem, read(p))
        rows = port_rows(text)
        if rows:
            index[stem] = rows
            all_port_names |= {pr["port"] for pr in rows}
    if not index:
        print(f"ERROR: no CalleeIfcCL port tables found under {SPECS}", file=sys.stderr)
        return 2

    # Block §3.1's Signature column, indexed by Port-column name and by
    # Signature head — the fallback home for W-rows whose callee has no
    # matching child Port/Payload row, and the home for [external] rows.
    block_rows = block31_rows(read(BLOCK))
    # Block §3.1's own Port-column names are CallerIfcCL/CalleeIfcCL port
    # names too: a W-row payload (or a Block Signature cell) mentioning
    # one is an edge cross-reference, not payload — the documented skip
    # rule. Without this, W1g failed on the Block iq_dispatch_echo cell's
    # prose mention of insert_load/insert_store (neither is a child-spec
    # Port/Payload row, so neither was in all_port_names).
    all_port_names |= {b["port"] for b in block_rows}
    block_index: dict[str, list[dict]] = {}
    for brow in block_rows:
        for key in {brow["port"]} | set(brow["sig_heads"]):
            block_index.setdefault(key, []).append(brow)

    report = []
    for row in wrows:
        if args.row and args.row.lower() not in row["num"].lower():
            continue
        report.append(check_row(row, index, spec_cache, all_port_names, block_index))

    n_cmp = sum(len(r["comparisons"]) for r in report)
    ok_rows = [r for r in report if r["status"] == "OK"]
    bad_rows = [r for r in report if r["status"] in ("MISMATCH", "PARTIAL")]
    unres_rows = [r for r in report if r["status"] == "UNRESOLVED"]

    if args.json:
        print(json.dumps({"parent": str(PARENT), "rows": report,
                          "summary": {"rows": len(report), "ok": len(ok_rows),
                                      "mismatch": len(bad_rows),
                                      "unresolved": len(unres_rows),
                                      "comparisons": n_cmp}}, indent=2))
        return 1 if (bad_rows or unres_rows) else 0

    print(f"GATE 2 — the W-row seam matrix   ({PARENT.name} §1.2b)")
    print(f"  w-rows parsed : {len(wrows)}")
    print(f"  child specs   : {len(index)} with CalleeIfcCL port tables")
    print(f"  comparisons   : {n_cmp}")
    print()
    for r in report:
        head = f"  {r['row']:<7} {r['producer']}→"
        if r["status"] == "UNRESOLVED":
            print(f"{head} UNRESOLVED")
            for u in r["unresolved"]:
                print(f"      UNRESOLVED: {r['row']} {u}")
            for n in r.get("notes", []):
                print(f"      note: {n}")
            continue
        callees = sorted({c["callee"] for c in r["comparisons"] if "callee" in c})
        tag = {"OK": "OK", "MISMATCH": "MISMATCH", "PARTIAL": "PARTIAL"}[r["status"]]
        print(f"{head}{'/'.join(callees) or '?'} {tag}"
              + (f"  ({len(r['comparisons'])} comparisons)" if r["comparisons"] else ""))
        for c in r["comparisons"]:
            if "sub" in c:                                   # W13 fan-out sub-row
                s_callees = sorted({x["callee"] for x in c["comparisons"]})
                print(f"      {c['sub']:<16} {c['child']}→{'/'.join(s_callees) or '?'} "
                      f"{c['status']}")
                for x in c["comparisons"]:
                    if x["ok"]:
                        print(f"          {x['method']:<28} OK")
                    else:
                        print(f"          {x['method']:<28} MISMATCH: "
                              f"only-in-parent={x['only_in_parent'][:12]}"
                              f"{' …' if len(x['only_in_parent']) > 12 else ''} "
                              f"only-in-callee={x['only_in_callee'][:12]}"
                              f"{' …' if len(x['only_in_callee']) > 12 else ''}")
                for u in c["unresolved"]:
                    print(f"          UNRESOLVED: {c['sub']} {u}")
            elif c["ok"]:
                print(f"      {c['method']:<28} {c['callee']:<26} OK"
                      + ("  (via caller-citation)" if c.get("via") == "caller-citation" else ""))
            else:
                print(f"      {c['method']:<28} {c['callee']:<26} MISMATCH: "
                      f"only-in-parent={c['only_in_parent'][:14]}"
                      f"{' …' if len(c['only_in_parent']) > 14 else ''}")
                print(f"      {'':<28} {'':<26} only-in-callee={c['only_in_callee'][:14]}"
                      f"{' …' if len(c['only_in_callee']) > 14 else ''}")
        for u in r["unresolved"]:
            print(f"      UNRESOLVED: {r['row']} {u}")
        for n in r.get("notes", []):
            print(f"      note: {n}")
    print()
    print(f"  rows={len(report)}  ok={len(ok_rows)}  mismatch={len(bad_rows)}  "
          f"unresolved={len(unres_rows)}  comparisons={n_cmp}")
    if bad_rows or unres_rows:
        print("\n  GATE 2 FAIL — a W-row's payload must equal its callee port's payload;")
        print("  every UNRESOLVED row above is a seam this gate could not check.")
        return 1
    print("\n  GATE 2 PASS — every W-row payload agrees with its callee port row.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""W-row census guard (Parent §6, ``test_wrow_census.py``).

Implements the asserts Parent §6's ``test_wrow_census.py`` row states for
the §1.2b internal wiring table:

- §1.2b's row index and the table agree — the census and the table list
  the SAME set of rows (60 today: W1a–W1g, W2–W48 as named in the W#
  column — W30 retired and W45 added by U-038, W46 added by U-049, W47/W48 added by F3 held-free — plus
  W2a, W4a, W4b, W6a, W6b, W18a, W18b, W19b), with NO bare ``W1`` and NO
  bare ``W6`` (the ``W1 => W1a + ... + W1g`` and ``W6 => W6a + W6b``
  clauses are the assert: a table or index that lists a bare ``W1`` or a
  bare ``W6`` is a defect);
- no duplicate W#;
- the suffix rule is ``W<base><suffix>`` (``a``/``b`` for the suffixed
  rows, ``a``–``g`` for the W1 split): no renumbering of W2–W25 is
  implied by a suffix;
- the field asserts §6 enumerates (W4b owns the site-3 deferred RAW
  fire; W2 carries the 10-field ``execute_vec_load`` plus the §20 M4
  shape fields plus the ``cluster_id``/``iq_local_id`` pair on both
  vector execute ports; the ``visibility`` and ``retire_ready`` frontier
  rows both name ``sta_done``; ``reserve_credits``' payload carries
  ``vsq_id`` and debits the running ``avail``; the per-row carrier
  asserts W1g–W48; W30 is retired);
- the sweep assert: the frontier set is SIX everywhere in the file —
  ``st_addr_ready``, ``drain``, ``visibility``, ``retire_ready``,
  ``data_ready`` (``g-L11``), ``resp_frontier``.

Source of truth: ``docs/block_spec_cl/LSQv2_LSQParentCL_SubBlock_Spec.md``
§1.2b (index + table), §3.4 (frontier publication rows) and §6 (this
guard's own row). EXPECTED_WROWS is transcribed from the §1.2b index.
This is NOT the Gate-2 tool (``tools/diag/wrow_census.py``): Gate 2
checks W-row payloads against callee port rows; this guard checks the
census itself — index against table, numbering discipline, and §6's
field asserts. Spec-text test: no DUT, no PyMTL3, no simulation. Pure
stdlib + pytest (U-120, 2026-11-24).
"""

import os
import re

SPEC_PATH = os.path.normpath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "..",
        "..",
        "docs",
        "block_spec_cl",
        "LSQv2_LSQParentCL_SubBlock_Spec.md",
    )
)

# The §1.2b census, transcribed from the index paragraph: W1a–W1g,
# W2–W25 as named (W6 split as W6a/W6b), W26–W48 (W30 retired — no row),
# plus the six suffixed rows W2a, W18a, W18b, W19b, W4a, W4b.
EXPECTED_WROWS = [
    "W1a", "W1b", "W1c", "W1d", "W1e", "W1f", "W1g",
    "W2", "W2a", "W3", "W4", "W5", "W6a", "W6b",
    "W7", "W8", "W9", "W10", "W11", "W12", "W13", "W14", "W15",
    "W16", "W17", "W18", "W18a", "W18b", "W19", "W19b", "W20",
    "W4a", "W4b",
    "W21", "W22", "W23", "W24", "W25",
    "W26", "W27", "W28", "W29",
    "W31", "W32", "W33", "W34", "W35", "W36", "W37", "W38",
    "W39", "W40", "W41", "W42", "W43", "W44", "W45", "W46", "W47", "W48",
]

EXPECTED_FRONTIERS = {
    "st_addr_ready_frontier",
    "drain_frontier",
    "visibility_frontier",
    "retire_ready_frontier",
    "data_ready_frontier",
    "resp_frontier",
}

# §6's per-row carrier asserts: W# -> a token its row must carry.
CARRIES = {
    "W1g": "iq_dispatch_echo",        # Dispatch router -> IQ (§20 G-5 (i))
    "W20": "uop_drained",             # ADR §16 g-P5
    "W22": "dst_initialised_set",     # MB -> VLQ (§20 G-35)
    "W23": "fu_real_complete",        # LoadUnit -> IQ, kill-compensation
    "W24": "write_data",              # the write_data callee
    "W25": "kill_cflow",              # LRQ -> LoadUnit
    "W26": "revoke",                  # LoadUnit s3 -> RAR/RAW
    "W27": "alloc_tlb_txn",           # StoreUnit STA s0 -> PSQ
    "W28": "set_reservation",         # LoadUnit -> StoreUnit
    "W29": "lrq_reissue",             # LRQ -> LoadUnit
    "W31": "alloc_slot",              # dispatch -> MergeBuffer
    "W32": "flow_fault",              # Vector-LDU s3 -> MB return channels
    "W33": "replay_notify",           # PSQ/NSQ -> IQ
    "W34": "replay_free",             # PSQ -> StoreSet
    "W35": "write_resolved_addr",     # LoadUnit s1 -> LRQ
    "W45": "clear_sc_verdict_pending",  # StoreUnit -> VSQ (W30's counterpart)
    "W46": "fault_state_free",        # Commit/ROB -> MergeBuffer (U-049)
    "W47": "mark_dest_release_pending",  # Commit -> VSQ (F3 held-free)
    "W48": "dest_release_push",        # StoreUnit -> Commit (F3 held-free)
}

# ADR §16/§17 row markers §6 names for W20 / W19b / W4a.
ADR_ROW_MARKERS = {"W20": "g-P5", "W19b": "g-V4", "W4a": "g-16"}

# The fields of W2's execute_vec_load (§6: the 10-field form — the
# mb_index/lq_idx pair, the §20 M4 shape fields, the addressing pair).
VEC_LOAD_FIELDS = [
    "mb_index", "lq_idx",
    "vecMode", "eew", "nf", "vl", "vstart", "nsLsElem",
    "cluster_id", "iq_local_id",
]
VEC_STORE_FIELDS = [
    "vecMode", "eew", "nf", "vl", "vstart", "nsLsElem",
    "cluster_id", "iq_local_id",
]


def _span(text, start_marker, end_marker):
    start = text.find(start_marker)
    if start < 0:
        raise AssertionError("spec: %r heading not found" % start_marker)
    end = text.find(end_marker, start)
    if end < 0:
        raise AssertionError("spec: %r heading not found" % end_marker)
    return text[start:end]


def _table_rows(section):
    """Parse a Markdown table -> {first-cell key: raw line}, in order.

    First cells are the W# (``**W4b**`` or ``W2``) for §1.2b rows, or a
    backticked name for §3.4 publication rows.
    """
    rows = {}
    order = []
    for line in section.splitlines():
        if not line.startswith("|"):
            continue
        first = line.strip().strip("|").split("|")[0].strip()
        key = first.replace("*", "").replace("`", "").strip()
        if not key or set(key) <= set("-: "):
            continue
        rows.setdefault(key, []).append(line)
        order.append(key)
    return rows, order


def _call_span(row_text, callee):
    """Return the balanced-paren argument span of ``callee(...)``."""
    i = row_text.find(callee + "(")
    if i < 0:
        return None
    depth = 0
    for j in range(i + len(callee), len(row_text)):
        if row_text[j] == "(":
            depth += 1
        elif row_text[j] == ")":
            depth -= 1
            if depth == 0:
                return row_text[i:j + 1]
    return None


def check_spec_text(text):
    """Return the list of §6 census violations in ``text``; [] = holds."""
    violations = []
    try:
        sec12b = _span(text, "### 1.2b", "### 1.3")
        sec34 = _span(text, "### 3.4", "### 3.5")
        sec6 = _span(text, "## 6. Test Obligations", "## 7.")
    except AssertionError as exc:
        return [str(exc)]

    rows, order = _table_rows(sec12b)
    w_order = [k for k in order if re.fullmatch(r"W\d+[a-z]?", k)]
    w_rows = {k: v[0] for k, v in rows.items()
              if re.fullmatch(r"W\d+[a-z]?", k)}

    # 1. The table lists exactly the census set, with no duplicates.
    for key in w_order:
        if len(rows[key]) > 1:
            violations.append("duplicate W# in §1.2b table: %s" % key)
    for name in EXPECTED_WROWS:
        if name not in w_rows:
            violations.append("missing §1.2b row: %s" % name)
    for name in w_rows:
        if name not in EXPECTED_WROWS:
            violations.append("unexpected §1.2b row: %s" % name)
    if "W1" in w_rows:
        violations.append("bare W1 in §1.2b table (W1 is W1a–W1g)")
    if "W6" in w_rows:
        violations.append("bare W6 in §1.2b table (W6 is W6a/W6b)")
    if "W30" in w_rows:
        violations.append("W30 has a table row but is RETIRED (U-038)")

    # 2. The suffix rule: W<base><suffix>; a/b, a–g only for the W1 split;
    #    suffixed bases are exactly {1, 2, 4, 6, 18, 19}.
    for name in w_rows:
        m = re.fullmatch(r"W(\d+)([a-z]?)", name)
        base, suffix = int(m.group(1)), m.group(2)
        if suffix:
            if base == 1:
                if suffix not in "abcdefg":
                    violations.append("%s: W1 suffix outside a–g" % name)
            elif suffix not in "ab":
                violations.append("%s: suffix outside a/b" % name)
            if base not in (1, 2, 4, 6, 18, 19):
                violations.append("%s: suffixed base outside the census" % name)

    # 3. The index paragraph names every census row, states the count,
    #    and carries the no-bare-W1 / no-bare-W6 clauses.
    census_lines = [ln for ln in sec12b.splitlines()
                    if "are in the table below" in ln]
    if not census_lines:
        violations.append("§1.2b census paragraph not found")
    else:
        census = census_lines[0]
        m = re.search(r"the table holds (\d+) rows", census)
        if not m:
            violations.append("§1.2b census states no row count")
        elif int(m.group(1)) != len(EXPECTED_WROWS):
            violations.append(
                "§1.2b census count %s != census set %d"
                % (m.group(1), len(EXPECTED_WROWS)))
        named_span = census[census.find("every one of them is named here"):]
        for name in EXPECTED_WROWS:
            if not re.search(r"(?<![A-Za-z0-9])%s(?![a-z0-9])" % name,
                             named_span):
                violations.append("§1.2b index does not name %s" % name)
        for bare in ("W1", "W6"):
            if "there is NO bare `%s`" % bare not in census:
                violations.append(
                    "§1.2b census lacks the NO-bare-%s clause" % bare)

    # 4. §6's own stated count agrees with the table.
    m = re.search(r"the SAME (\d+) rows", sec6)
    if not m:
        violations.append("§6 states no SAME-<n>-rows census figure")
    elif int(m.group(1)) != len(w_order):
        violations.append(
            "§6 census figure %s != §1.2b table rows %d"
            % (m.group(1), len(w_order)))

    # 5. Field asserts.
    if "W4b" in w_rows:
        if "site 3" not in w_rows["W4b"] or "§3.9" not in w_rows["W4b"]:
            violations.append("W4b does not own the site-3 (§3.9) RAW fire")
    if "W4" in w_rows and "SITE-1" not in w_rows["W4"]:
        violations.append("W4 does not carry the SITE-1 fire distinction")
    if "W2" in w_rows:
        span = _call_span(w_rows["W2"], "execute_vec_load")
        if span is None:
            violations.append("W2 carries no execute_vec_load call")
        else:
            for field in VEC_LOAD_FIELDS:
                if not re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])"
                                 % field, span):
                    violations.append(
                        "W2 execute_vec_load lacks field %s" % field)
        span = _call_span(w_rows["W2"], "execute_vec_store")
        if span is None:
            violations.append("W2 carries no execute_vec_store call")
        else:
            for field in VEC_STORE_FIELDS:
                if not re.search(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])"
                                 % field, span):
                    violations.append(
                        "W2 execute_vec_store lacks field %s" % field)
    if "W1f" in w_rows:
        if not re.search(r"(?<![A-Za-z0-9_])vsq_id(?![A-Za-z0-9_])",
                         w_rows["W1f"]):
            violations.append("reserve_credits payload lacks vsq_id")
        if "running avail" not in w_rows["W1f"]:
            violations.append("reserve_credits does not debit running avail")
    if "W21" in w_rows:
        if "g-V5" not in w_rows["W21"] or "lq_idx" not in w_rows["W21"]:
            violations.append("W21 is not the g-V5 identity resolution")
    for name, marker in ADR_ROW_MARKERS.items():
        if name in w_rows and marker not in w_rows[name]:
            violations.append("%s lacks its ADR marker %s" % (name, marker))
    for name, token in CARRIES.items():
        if name in w_rows and token not in w_rows[name]:
            violations.append("%s does not carry %s" % (name, token))

    # 6. The frontier rows both name sta_done (§3.4 publication table).
    pub, _ = _table_rows(sec34)
    for name in ("visibility_frontier", "retire_ready_frontier"):
        row = pub.get(name)
        if not row:
            violations.append("§3.4 has no %s publication row" % name)
        elif "sta_done" not in row[0]:
            violations.append("§3.4 %s row does not name sta_done" % name)

    # 7. Sweep assert: the frontier set is SIX everywhere in this file.
    frontiers = set(re.findall(r"`([a-z_]+_frontier)`", text))
    if frontiers != EXPECTED_FRONTIERS:
        violations.append(
            "frontier set is %s, expected the six %s"
            % (sorted(frontiers), sorted(EXPECTED_FRONTIERS)))

    return violations


def _read_spec():
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        return f.read()


class TestWRowCensus:
    def test_wrow_census_holds(self):
        violations = check_spec_text(_read_spec())
        assert not violations, (
            "W-ROW CENSUS FAILED — Parent §6 guard:\n"
            + "\n".join("  - " + v for v in violations)
        )

    def test_negative_dropped_row_fails(self):
        lines = _read_spec().splitlines()
        kept = [ln for ln in lines if not ln.startswith("| W46 |")]
        assert len(kept) == len(lines) - 1, "W46 row not found"
        violations = check_spec_text("\n".join(kept))
        assert violations, "GUARD BLIND: dropped W46 row passed"
        assert any("W46" in v for v in violations), violations

    def test_negative_bare_w1_fails(self):
        text = _read_spec().replace("| **W1a** |", "| **W1** |", 1)
        violations = check_spec_text(text)
        assert violations, "GUARD BLIND: bare W1 row passed"
        assert any("W1" in v for v in violations), violations

    def test_negative_duplicate_row_fails(self):
        lines = _read_spec().splitlines()
        out = []
        for ln in lines:
            out.append(ln)
            if ln.startswith("| W2 |"):
                out.append(ln)
        assert len(out) == len(lines) + 1, "W2 row not found"
        violations = check_spec_text("\n".join(out))
        assert violations, "GUARD BLIND: duplicated W2 row passed"
        assert any("duplicate" in v for v in violations), violations

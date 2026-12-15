"""W0: frozen-port interface contract (Block §7, ``test_w0_frozen_ports.py``).

Asserts every Block §3.1 frozen port carries its v1 signature (arity,
argument names, constructor/structural form). A spec edit that changes a
frozen port's signature — adding a field, renaming an argument, dropping a
port, adding a port, changing direction/transport — fails this test.

Source of truth: ``docs/block_spec_cl/LSQv2_Block_Spec.md`` §3.1 (the
frozen-port census) and the §7 W0 row. The test reads the spec file and
compares the §3.1 rows against the EXPECTED table below, which is
transcribed from §3.1 itself. Nothing in EXPECTED is invented: where a
§3.1 row states no explicit argument tuple, the row's literal text is
carried (see the AMBIGUITIES notes); where the spec marks a value TBD, the
test pins the literal ``TBD`` form, never a number.

AMBIGUITIES carried literally (per the W0 landing brief — do not fill in):
- ``lsq_execute_resp``: no explicit argument tuple; the bundle name
  ``LSQExecuteRespBundle`` + ``create_vec_load`` are carried.
- ``snoop_resp``: no argument tuple; "same-cycle ack of ``snoop_inv``".
- ``bc_contribution``: no argument tuple; the three filled fields carried.
- "Status reads": a group of six combinational reads, not a single port;
  all six carried.
- ``alloc_tlb_txn``: an INTERNAL edge (StoreUnit -> PSQ), NOT a
  block-boundary port; its census home is §3.1 per ADR §20 G-19. Carried
  with its stated ``(tid, vsq_id, is_frag1)`` form.
- ``write_data``: three forms (per-cflow, caller-only extras, early
  form); all three carried.
- ``fu_real_complete``: split per F06(a) (2026-11-02) into one §3.1 row
  per call. The row's payload was re-formed by U-043 (RULED 2026-11-23):
  it pins ``mask[IQSize]`` — one ``IQSize``-wide bitmask of global IQ
  entry IDs per call, tid-less; the former pair bundle and its
  value-TBD width parameter are struck (Block §2.3's form row).
- Per-argument scalar types: §3.1 states arity + argument names +
  constructor/structural forms; it does NOT state per-argument scalar
  types (e.g. ``tid: Bits(TidW)`` lives nowhere in §3.1 — the §2 width
  table defines widths but maps none to arguments). The test asserts
  what §3.1 states and invents no type mapping.

Spec-text test: needs no DUT, no PyMTL3, no simulation. Pure stdlib +
pytest, so it runs wherever the spec tree is checked out.

Row variants (C-E28, 2026-10-21): the C-E28 amendment split the
`execute_load` / `execute_store_addr` rows into "v1-frozen baseline" and
"v2 contract" rows. Rows are keyed by (port set, variant): W0 asserts the
frozen v1 signature against the baseline row only. The v2-contract rows
are permitted census rows — W0 asserts they exist and keep the frozen
Dir/Transport, but asserts nothing about their signatures (the v2 payload
is LoadUnit §1.1's / StoreUnit §1.1's authority, not the frozen contract).
A variant is the first-cell text after an em dash / spaced hyphen
following the backticked port names; parenthetical first-cell prose
(e.g. `` `iq_dispatch_echo` (W1's payload) ``) is not a variant.
"""

import os
import re

import pytest

SPEC_PATH = os.path.normpath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "..",
        "..",
        "docs",
        "block_spec_cl",
        "LSQv2_Block_Spec.md",
    )
)

SECTION_START = "### 3.1 Frozen v1 ports"
SECTION_END = "### 3.2"

# Each entry is one §3.1 table row: its ports (the row's first cell, in
# order), its Dir / Transport cells, and the signature fragments the row's
# Signature cell must contain (normalised; see _normalize). Fragments are
# verbatim §3.1 text — arity + argument names + constructor form.
EXPECTED_ROWS = [
    {
        "ports": ["insert_load"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(seqnum, tid, pc, strictly_ordered, is_atomic, mem_size, is_lr, "
            "is_data_prefetch, dest_phys_reg, is_signed, is_acquire, sq_idx, "
            "force_virt, rob_idx, alloc_no, dispatch_slot, sre_id)",
            "{cluster_id, iq_local_id}",
            "VecLSQUop",
            "→ lq_idx",
        ],
    },
    {
        "ports": ["insert_store"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(seqnum, tid, pc, is_atomic, mem_size, is_sc, is_fence_store, "
            "cache_maintenance, cbo_type, is_release, barrier, dest_phys_reg, "
            "amo_op, force_virt, rob_idx, alloc_no, dispatch_slot)",
            "{cluster_id, iq_local_id}",
            "VecLSQUop",
            "→ sq_idx",
        ],
    },
    {
        "ports": ["execute_load"],
        "variant": "v1-frozen baseline",  # C-E28 split: pin the baseline row
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            # v1-frozen baseline (the v2 scalar payload is LoadUnit §1.1's
            # authority, not the frozen contract — W0 pins the baseline).
            "(lq_idx, vaddr, tid, squashed, predicated, cluster_id, "
            "iq_local_id)",
        ],
    },
    {
        "ports": ["execute_store_addr"],
        "variant": "v1-frozen baseline",  # C-E28 split: pin the baseline row
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(sq_idx, vaddr, tid, squashed, cluster_id, iq_local_id)",
        ],
    },
    {
        "ports": ["execute_store_data"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(sq_idx, data, tid, squashed)",
        ],
    },
    {
        "ports": ["translate_result"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(tag, paddr, fault, l1_hit, l1_data, memory_type, "
            "tlb_hint)",
        ],
    },
    {
        "ports": ["alloc_tlb_txn"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(tid, vsq_id, is_frag1)",
            "tlb_hint",
        ],
    },
    {
        "ports": ["write_data"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(tid, entry_id, byte_lanes, data ≤ VLEN bits routed by the "
            "element→cflow map)",
            "sc_outcome",
            "cbo_zero",
            "(tid, vsq_id, vs_value[VLEN])",
        ],
    },
    {
        "ports": ["commit_loads", "commit_stores"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(tid, youngest_seqnum, retire_pos)",
        ],
    },
    {
        "ports": ["nonSpecInstReady"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(rob_idx)",
        ],
    },
    {
        "ports": ["ic_squash"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            # UNCHANGED, gains NO source field (ADR §20 G-40) — the
            # negative test adds `source` here and must fail.
            "(squashed_num, tid=0, boundary_pos=None)",
        ],
    },
    {
        "ports": ["violation_ack"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(tid)",
        ],
    },
    {
        "ports": ["tlbi_inv"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(tid)",
        ],
    },
    {
        "ports": ["dcache_load_resp", "dcache_store_resp", "dcache_va_probe_resp"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "LoadDCacheResp(idx, is_frag1, data, fault, cflow_hint, exok)",
            "StoreDCacheResp(idx, is_frag1, fault, exok)",
            "VAProbeResp(tag, hit, data)",
        ],
    },
    {
        "ports": ["lsq_execute_resp"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "LSQExecuteRespBundle",
            "create_vec_load",
        ],
    },
    {
        "ports": ["violation_signal[tid]"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind, include_anchor)",
        ],
    },
    {
        "ports": ["translate_req"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "(tag, vaddr, tid, cmd ∈ {ld, st, atom_w}, tlb_hint, "
            "force_virt)",
        ],
    },
    {
        "ports": ["dcache_load_pa_req"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "LoadToDCacheReq(paddr, size, data, bank_map, idx, is_frag1, "
            "memory_type, cflow_hint, excl)",
        ],
    },
    {
        "ports": ["dcache_store_pa_req"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "StoreToDCacheReq(phys_addr, size, data, bank_map, cbo_type, "
            "idx, is_frag1, memory_type, excl)",
        ],
    },
    {
        "ports": ["dcache_va_probe_req", "dcache_va_probe_pa"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "VAProbeReq(tag, vaddr, memory_type)",
            "VAProbePA(tag, paddr, memory_type)",
        ],
    },
    {
        # F06(a) (2026-11-02): the lumped row was split into one row per
        # call. U-043 (RULED 2026-11-23): the payload is the mask form —
        # mask[IQSize], tid-less; the pair bundle is struck.
        "ports": ["fu_real_complete"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "mask[IQSize]",
            "one call/cycle",
            "F6-4 CONSOLIDATE",
        ],
    },
    {
        "ports": ["fu_early_complete"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "(cluster_id, iq_local_id[, seqnum])",
            "seqnum diagnostic-only",
        ],
    },
    {
        "ports": ["fu_nack"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "(cluster_id, iq_local_id[, seqnum])",
            "seqnum diagnostic-only",
        ],
    },
    {
        "ports": ["sb_setReg"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "(dest_phys_reg)",
        ],
    },
    {
        "ports": ["iq_dispatch_echo"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "(cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg)",
        ],
    },
    {
        "ports": ["tlbi_sync_comp"],
        "dir": "out",
        "transport": "CallerIfcCL",
        "sig": [
            "(tid)",
        ],
    },
    {
        "ports": ["snoop_inv"],
        "dir": "in",
        "transport": "CalleeIfcCL",
        "sig": [
            "(addr, is_resp)",
        ],
    },
    {
        "ports": ["snoop_resp"],
        "dir": "out",
        "transport": "combinational",
        "sig": [
            "same-cycle ack of snoop_inv",
        ],
    },
    {
        "ports": ["bc_contribution"],
        "dir": "out",
        "transport": "CallerIfcCL (backward bus)",
        "sig": [
            "bc_free_lq_entries[tid]",
            "bc_free_sq_entries[tid]",
            "bc_iew_has_stores_to_wb",
        ],
    },
    {
        "ports": ["Status reads"],
        "dir": "out",
        "transport": "combinational",
        "sig": [
            "free_lq_entries[tid]",
            "free_sq_entries[tid]",
            "has_stores_to_wb[tid]",
            "update_next_cycle",
            "stale_count[tid]",
            "vsq_ids",
        ],
    },
]

EXPECTED_PORTS = [p for row in EXPECTED_ROWS for p in row["ports"]]

# Census rows outside the frozen contract (C-E28 split). These rows are
# part of §3.1's census, so they must not be flagged as "unexpected" —
# but W0 asserts nothing about their signatures, only that they exist and
# keep the frozen Dir/Transport of their port.
PERMITTED_NONFROZEN_ROWS = [
    ("execute_load", "v2 contract"),
    ("execute_store_addr", "v2 contract"),
]


def _normalize(text):
    """Strip Markdown emphasis/code ticks; collapse whitespace."""
    text = text.replace("*", "").replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def _section_31(text):
    """Return the §3.1 span (heading to the §3.2 heading)."""
    start = text.find(SECTION_START)
    if start < 0:
        raise AssertionError("Block spec: %r heading not found" % SECTION_START)
    end = text.find(SECTION_END, start)
    if end < 0:
        raise AssertionError("Block spec: %r heading not found" % SECTION_END)
    return text[start:end]


def _row_variant(first_cell, ports):
    """Return the row's variant label, or None.

    C-E28 split rows carry the label after an em dash / spaced hyphen
    following the backticked port names, e.g.
    `` `execute_load` — v1-frozen baseline `` -> ``v1-frozen baseline``.
    Parenthetical first-cell prose (`` `iq_dispatch_echo` (W1's payload) ``)
    is NOT a variant — only a leading dash starts one.
    """
    remainder = first_cell
    for p in ports:
        remainder = remainder.replace("`%s`" % p, "", 1)
    remainder = _normalize(remainder).replace("/", "").strip()
    m = re.match(r"[—–-]\s*(.+?)\s*$", remainder)
    return m.group(1) if m else None


def _expected_key(expected):
    ports = expected["ports"]
    if ports == ["Status reads"]:
        return ("Status reads", expected.get("variant"))
    return (
        _normalize(" / ".join("`%s`" % p for p in ports)),
        expected.get("variant"),
    )


def _parse_table(section):
    """Parse §3.1's Markdown table -> {(port_key, variant): row}.

    Row identity is (port set, variant), not the port set alone: the
    C-E28 split gives `execute_load` two rows ("v1-frozen baseline" and
    "v2 contract"). Keying by port set alone lets the later row shadow
    the earlier — the exact failure mode of the pre-variant parser.
    Raises on a row that does not split into the 5 table columns — a
    malformed census row must fail loudly, never parse silently wrong.
    """
    rows = {}
    for line in section.splitlines():
        line = line.rstrip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) != 5:
            raise AssertionError("§3.1 table row does not split into 5 cells: %r" % line)
        first = cells[0]
        if first == "Port" or set(first) <= set("-: "):
            continue  # header / separator row
        ports = re.findall(r"`([^`]+)`", first)
        variant = None
        if not ports:
            ports = [first]  # e.g. "Status reads" — no backticked name
        else:
            variant = _row_variant(first, ports)
        # Row identity is its PORT SET, not the raw first cell: the cell
        # may carry first-cell prose (e.g. `iq_dispatch_echo` (W1's
        # payload)) that is not part of any port name.
        key = _normalize(" / ".join("`%s`" % p for p in ports))
        rows[(key, variant)] = {
            "ports": ports,
            "variant": variant,
            "dir": _normalize(cells[1]),
            "transport": _normalize(cells[2]),
            "sig": _normalize(cells[3]),
        }
    return rows


def check_spec_text(text):
    """Return the list of W0 violations in ``text``; [] = contract holds."""
    violations = []
    try:
        section = _section_31(text)
    except AssertionError as exc:
        return [str(exc)]
    try:
        actual = _parse_table(section)
    except AssertionError as exc:
        return [str(exc)]

    # 1. Every expected row present, with its Dir / Transport / signature.
    #    A variant-bearing expected entry pins its variant row (the
    #    "v1-frozen baseline" rows for the C-E28-split ports).
    for expected in EXPECTED_ROWS:
        key = _expected_key(expected)
        row = actual.get(key)
        if row is None:
            violations.append("missing §3.1 row: %s" % (key,))
            continue
        if row["dir"] != expected["dir"]:
            violations.append(
                "%s: Dir changed %r -> %r (frozen)"
                % (key, row["dir"], expected["dir"])
            )
        if row["transport"] != expected["transport"]:
            violations.append(
                "%s: Transport changed %r -> %r (frozen)"
                % (key, row["transport"], expected["transport"])
            )
        for frag in expected["sig"]:
            if _normalize(frag) not in row["sig"]:
                violations.append(
                    "%s: signature fragment missing from §3.1 row: %r"
                    % (key, frag)
                )

    # 1b. The permitted non-frozen census rows (C-E28 v2-contract rows):
    #     they must exist and keep the frozen Dir/Transport of their port.
    #     Their signatures are out of W0's scope.
    for port, variant in PERMITTED_NONFROZEN_ROWS:
        pkey = (_normalize("`%s`" % port), variant)
        fkey = (_normalize("`%s`" % port), "v1-frozen baseline")
        if pkey not in actual:
            violations.append(
                "missing §3.1 census row: %s (update PERMITTED_NONFROZEN_ROWS "
                "or EXPECTED_ROWS if the census split changed)" % (pkey,)
            )
            continue
        if fkey in actual:
            if actual[pkey]["dir"] != actual[fkey]["dir"]:
                violations.append(
                    "%s: Dir %r differs from frozen baseline %r"
                    % (pkey, actual[pkey]["dir"], actual[fkey]["dir"])
                )
            if actual[pkey]["transport"] != actual[fkey]["transport"]:
                violations.append(
                    "%s: Transport %r differs from frozen baseline %r"
                    % (pkey, actual[pkey]["transport"], actual[fkey]["transport"])
                )

    # 2. No unexpected rows — the census may not grow silently. The
    #    permitted non-frozen rows (1b) are part of the census, not
    #    unexpected.
    expected_keys = set(_expected_key(e) for e in EXPECTED_ROWS)
    expected_keys |= set(
        (_normalize("`%s`" % port), variant)
        for port, variant in PERMITTED_NONFROZEN_ROWS
    )
    for key in actual:
        if key not in expected_keys:
            violations.append("unexpected §3.1 row: %s (frozen-port census grew)" % (key,))

    # 3. The port-name set itself — catches a grouped row dropping a port
    #    while keeping its label (e.g. `commit_loads / commit_stores` ->
    #    `commit_loads`).
    actual_ports = [p for row in actual.values() for p in row["ports"]]
    for port in EXPECTED_PORTS:
        if port not in actual_ports:
            violations.append("missing §3.1 frozen port: %s" % port)
    for port in actual_ports:
        if port not in EXPECTED_PORTS:
            violations.append("unexpected §3.1 frozen port: %s" % port)

    return violations


def _read_spec():
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        return f.read()


def _mutate_section_31(text, old, new, count=1):
    """Replace ``old`` -> ``new`` inside the §3.1 span only (count times)."""
    section = _section_31(text)
    if old not in section:
        raise AssertionError("mutation anchor not in §3.1: %r" % old)
    mutated = section.replace(old, new, count)
    return text.replace(section, mutated, 1)


class TestW0FrozenPorts:
    def test_all_frozen_ports_carry_v1_signature(self):
        violations = check_spec_text(_read_spec())
        assert not violations, (
            "W0 FAILED — Block §3.1 frozen-port contract broken:\n"
            + "\n".join("  - " + v for v in violations)
        )

    def test_negative_source_field_on_ic_squash_fails(self):
        # §20 G-40: the frozen `ic_squash` gains NO source field. A build
        # that adds one must fail W0.
        mutated = _mutate_section_31(
            _read_spec(),
            "(squashed_num, tid=0, boundary_pos=None)",
            "(squashed_num, tid=0, boundary_pos=None, source)",
        )
        violations = check_spec_text(mutated)
        assert violations, "W0 BLIND: ic_squash + source field passed"
        assert any("ic_squash" in v for v in violations), violations

    def test_negative_renamed_argument_fails(self):
        mutated = _mutate_section_31(
            _read_spec(), "squashed_num", "squashed_count"
        )
        violations = check_spec_text(mutated)
        assert violations, "W0 BLIND: renamed ic_squash argument passed"
        assert any("ic_squash" in v for v in violations), violations

    def test_negative_added_port_fails(self):
        mutated = _mutate_section_31(
            _read_spec(),
            "| `tlbi_inv` | in | CalleeIfcCL | `(tid)` | 1/cycle |",
            "| `tlbi_inv` | in | CalleeIfcCL | `(tid)` | 1/cycle |\n"
            "| `new_port` | in | CalleeIfcCL | `(tid)` | 1/cycle |",
        )
        violations = check_spec_text(mutated)
        assert violations, "W0 BLIND: added §3.1 port passed"
        assert any("new_port" in v for v in violations), violations

    def test_negative_dropped_port_fails(self):
        lines = _read_spec().splitlines()
        kept = [
            ln
            for ln in lines
            if not ln.startswith("| `violation_ack` |")
        ]
        assert len(kept) == len(lines) - 1, "violation_ack row not found"
        violations = check_spec_text("\n".join(kept))
        assert violations, "W0 BLIND: dropped violation_ack passed"
        assert any("violation_ack" in v for v in violations), violations

    def test_negative_changed_transport_fails(self):
        mutated = _mutate_section_31(
            _read_spec(),
            "| `tlbi_inv` | in | CalleeIfcCL |",
            "| `tlbi_inv` | in | CallerIfcCL |",
        )
        violations = check_spec_text(mutated)
        assert violations, "W0 BLIND: changed tlbi_inv transport passed"
        assert any("tlbi_inv" in v for v in violations), violations

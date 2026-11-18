"""W0-style frozen-port contract for the MMU (MMU_Test_Plan.md Increment 0).

Two halves:

  TestSpecText     -- pure stdlib parser of MMU_Block_Spec.md Section 1:
                      every frozen wire form must carry its spec signature
                      (args tuple, transport in the subsection heading, and
                      the load-bearing fragments the implementation leans
                      on).  Needs no pymtl3.
  TestCodeContract -- imports o3.interfaces.mmu_ifc (and itlb_ifc) and
                      asserts the dataclass field ORDER equals the spec
                      signatures, field order included.  RED until the
                      module lands (Increment 1) -- the expected no-MMU
                      failure of the plan.

A spec edit that changes a frozen wire form -- adding, dropping, renaming
or reordering a field; retiring or re-homing a port -- fails this test.
Negative mutations prove the test is not blind.
"""

import dataclasses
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
        "MMU_Block_Spec.md",
    )
)

SECTION_START = "## 1. Interfaces and Signals"
SECTION_END = "## 2. Internal Data Structures"

# (subsection, port, transport or None, args fragment, extra fragments).
# Fragments are verbatim Section 1 text (normalized: ticks and emphasis
# stripped, whitespace collapsed).
EXPECTED = [
    (
        "1.1",
        "translate_req",
        "CalleeIfcCL",
        "(tag, vaddr, tid, cmd, epoch, tlb_hint, force_virt)",
        [
            "DTLBPorts = 7",
            "(size, cur_priv, mprv, mpp, sum, mxr, v, satp, vsatp, hgatp, hade_m, hade_h)",
        ],
    ),
    (
        "1.2",
        "translate_result",
        "CallerIfcCL",
        "(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)",
        [
            "Eight fields",
            "one response per outstanding translate_req",
            "FaultInfo",
        ],
    ),
    (
        "1.3",
        "itlb_req",
        "CalleeIfcCL",
        "(txn_id, vaddr, tid, cur_priv, satp, mxr, sum, v, force_virt)",
        [
            "1 request/cycle",
        ],
    ),
    (
        "1.4",
        "itlb_resp",
        "CallerIfcCL",
        "(txn_id, paddr, perm, fault, fault_addr)",
        [
            "txn_id-keyed, late/out-of-order",
            # Q31(b) (ruled 2026-11-10, AUTHORIZED census change): the I-side
            # fault response carries the FULL FaultInfo descriptor
            # (fault_code/fault_addr/fault_addr2/fault_inst), not the bare
            # code+addr pair.  The args tuple above stays the spec's wire
            # signature; the census is EXTENDED by the two descriptor tails
            # (itlb_resp_fault_addr2 / itlb_resp_fault_inst), pinned in
            # test_itlb_resp_carries_spec_14_fields_in_order below.
            "census extended by ruling Q31(b)",
        ],
    ),
    (
        "1.5",
        "mmu_pl2_req",
        "CallerIfcCL",
        "(paddr, size = 8, id)",
        [
            "stalls at read issue when no MSHR is free",
        ],
    ),
    (
        "1.6",
        "mmu_pl2_resp",
        "CalleeIfcCL",
        "(id, data, fault)",
        [
            "Matched to the walker slot by id",
        ],
    ),
    (
        "1.7",
        "mmu_pl2_ad_write",
        "CallerIfcCL",
        "(paddr, expected_pte, new_pte, id)",
        [
            "mmu_pl2_ad_resp",
            "STORE-class",
        ],
    ),
    (
        "1.8",
        "mmu_fence",
        "CalleeIfcCL",
        "(form, scope)",
        [
            "sfence.vma, hfence.vvma, hfence.gvma",
            "retired",
            "itlb_invalidate",
        ],
    ),
    (
        "1.9",
        "dtlb_req",
        None,
        "dtlb_req(tag, vaddr, tid, cmd, tlb_hint, force_virt)",
        [],
    ),
    (
        "1.9",
        "dtlb_resp",
        None,
        "dtlb_resp(tag, paddr, fault, miss, epoch, tlb_hint)",
        [
            "at most one dtlb_resp per cycle",
        ],
    ),
]


def _normalize(text):
    text = text.replace("*", "").replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def _section_1(text):
    start = text.find(SECTION_START)
    if start < 0:
        raise AssertionError("spec: %r heading not found" % SECTION_START)
    end = text.find(SECTION_END, start)
    if end < 0:
        raise AssertionError("spec: %r heading not found" % SECTION_END)
    return text[start:end]


def _subsection(section, number):
    marker = "### " + number + " "
    start = section.find(marker)
    if start < 0:
        raise AssertionError("spec: subsection %s not found" % number)
    nxt = section.find("\n### ", start + 1)
    stop = nxt + 1 if nxt >= 0 else len(section)
    return section[start:stop]


def _row_first_cells(span):
    # Normalized first cells of the subsection markdown table rows.
    # Port names live in FIRST cells (prose mentions in description cells
    # do not count) -- this keeps the rename negative test honest.
    cells = []
    for line in span.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        first = line.strip("|").split("|")[0].strip()
        if first in ("Port", "Signal", "Method") or set(first) <= set("-: "):
            continue
        cells.append(_normalize(first))
    return cells


def check_spec_text(text):
    """Return the list of frozen-port violations; [] = the contract holds."""
    violations = []
    try:
        section = _section_1(text)
    except AssertionError as exc:
        return [str(exc)]
    for sub, port, transport, args, extras in EXPECTED:
        try:
            span = _subsection(section, sub)
        except AssertionError as exc:
            violations.append(str(exc))
            continue
        norm = _normalize(span)
        if not any(
            re.search(r"\b%s\b" % re.escape(port), cell)
            for cell in _row_first_cells(span)
        ):
            violations.append("%s: port missing from subsection %s rows" % (port, sub))
        if args not in norm:
            violations.append("%s: args signature missing or altered: %r" % (port, args))
        if transport is not None:
            head = span.splitlines()[0]
            if transport not in head:
                violations.append(
                    "%s: transport changed (expected %s in heading %r)"
                    % (port, transport, head)
                )
        for frag in extras:
            if frag not in norm:
                violations.append("%s: required fragment missing: %r" % (port, frag))
    return violations


def _mutate_subsection(text, number, old, new):
    section = _section_1(text)
    span = _subsection(section, number)
    if old not in span:
        raise AssertionError("mutation anchor not in subsection %s: %r" % (number, old))
    mutated = span.replace(old, new, 1)
    return text.replace(span, mutated, 1)


def _read_spec():
    with open(SPEC_PATH, "r", encoding="utf-8") as f:
        return f.read()


class TestSpecText:
    def test_all_frozen_wire_forms_carry_spec_signature(self):
        violations = check_spec_text(_read_spec())
        assert not violations, (
            "MMU frozen-port contract broken (MMU_Block_Spec.md Section 1):\n"
            + "\n".join("  - " + v for v in violations)
        )

    def test_negative_dropped_response_field_fails(self):
        mutated = _mutate_subsection(
            _read_spec(),
            "1.2",
            "(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)",
            "(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch)",
        )
        violations = check_spec_text(mutated)
        assert violations, "BLIND: dropping a translate_result field passed"
        assert any("translate_result" in v for v in violations), violations

    def test_negative_renamed_port_fails(self):
        mutated = _mutate_subsection(
            _read_spec(),
            "1.8",
            "| `mmu_fence` | `(form, scope)` |",
            "| `mmu_fence_x` | `(form, scope)` |",
        )
        violations = check_spec_text(mutated)
        assert violations, "BLIND: renamed mmu_fence passed"
        assert any("mmu_fence" in v for v in violations), violations

    def test_negative_flipped_transport_fails(self):
        mutated = _mutate_subsection(
            _read_spec(),
            "1.1",
            "`translate_req` (CalleeIfcCL)",
            "`translate_req` (CallerIfcCL)",
        )
        violations = check_spec_text(mutated)
        assert violations, "BLIND: flipped translate_req transport passed"
        assert any(
            "translate_req" in v and "transport" in v for v in violations
        ), violations


class TestCodeContract:
    """The dataclass wire forms must match the spec signatures, in ORDER."""

    def test_mmu_ifc_module_exists_with_wire_types(self):
        from o3.interfaces import mmu_ifc  # noqa: expected ImportError at Inc 0

        for name in (
            "TranslateReq",
            "TranslateResult",
            "MMUPL2Req",
            "MMUPL2Resp",
            "MMUADWrite",
            "MMUADResp",
            "MMUFence",
            "MMUFenceScope",
        ):
            assert hasattr(mmu_ifc, name), "mmu_ifc missing %s" % name

    def test_translate_req_field_order(self):
        from o3.interfaces.mmu_ifc import TranslateReq

        fields = [f.name for f in dataclasses.fields(TranslateReq)]
        assert fields == [
            "tag",
            "vaddr",
            "tid",
            "cmd",
            "epoch",
            "tlb_hint",
            "force_virt",
            # per-request VM context rides with the request (spec 1.1 / ADR 0039 F1)
            "size",
            "cur_priv",
            "mprv",
            "mpp",
            "sum",
            "mxr",
            "v",
            "satp",
            "vsatp",
            "hgatp",
            "hade_m",
            "hade_h",
        ]

    def test_translate_result_field_order(self):
        from o3.interfaces.mmu_ifc import TranslateResult

        fields = [f.name for f in dataclasses.fields(TranslateResult)]
        assert fields == [
            "tag",
            "paddr",
            "fault",
            "l1_hit",
            "l1_data",
            "memory_type",
            "epoch",
            "tlb_hint",
        ]

    def test_pl2_wire_field_order(self):
        from o3.interfaces.mmu_ifc import MMUADResp, MMUADWrite, MMUPL2Req, MMUPL2Resp

        assert [f.name for f in dataclasses.fields(MMUPL2Req)] == [
            "paddr",
            "size",
            "id",
        ]
        assert [f.name for f in dataclasses.fields(MMUPL2Resp)] == [
            "id",
            "data",
            "fault",
        ]
        assert [f.name for f in dataclasses.fields(MMUADWrite)] == [
            "paddr",
            "expected_pte",
            "new_pte",
            "id",
        ]
        assert [f.name for f in dataclasses.fields(MMUADResp)] == [
            "id",
            "success",
            "fault",
        ]

    def test_itlb_req_carries_spec_13_fields_in_order(self):
        from o3.interfaces.itlb_ifc import ITLBReq

        req_fields = [f.name for f in dataclasses.fields(ITLBReq)]
        expect = [
            "txn_id",
            "vaddr",
            "tid",
            "cur_priv",
            "satp",
            "mxr",
            "sum",
            "v",
            "force_virt",
        ]
        pos = []
        for name in expect:
            full = "itlb_req_" + name
            assert full in req_fields, "ITLBReq missing %s" % full
            pos.append(req_fields.index(full))
        assert pos == sorted(pos), "ITLBReq spec-1.3 fields out of order"

    def test_itlb_resp_carries_spec_14_fields_in_order(self):
        from o3.interfaces.itlb_ifc import ITLBResp

        resp_fields = [f.name for f in dataclasses.fields(ITLBResp)]
        # Q31(b) (ruled 2026-11-10, authorized census change): the bare
        # code+addr pair is extended to the FULL FaultInfo descriptor —
        # itlb_resp_fault_addr2 (mtval2) / itlb_resp_fault_inst (mtinst)
        # ride after the original pair, in descriptor order.
        expect = [
            "txn_id",
            "paddr",
            "perm",
            "fault",
            "fault_addr",
            "fault_addr2",
            "fault_inst",
        ]
        pos = []
        for name in expect:
            full = "itlb_resp_" + name
            assert full in resp_fields, "ITLBResp missing %s" % full
            pos.append(resp_fields.index(full))
        assert pos == sorted(pos), "ITLBResp spec-1.4 fields out of order"

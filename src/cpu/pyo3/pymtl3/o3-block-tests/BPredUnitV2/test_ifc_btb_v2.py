"""Layer 0 interface-freeze tests — bpu_btb_ifc_v2 (BPU v2 §1.2 / §1.6.1).

Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §3 (L0.3).

Field sets are frozen against the spec tables.  A test here failing because a
field is MISSING is a spec bug to report, not to paper over.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.types import _u1
from o3.interfaces.bpu_btb_ifc_v2 import (
    BTBFlushReq,
    BTBUpdateReqV2,
    BTBWindowRecord,
    BTBWindowReq,
    BTBWindowResp,
)

# ---------------------------------------------------------------------------
# BPU v2 §1.2 — BAC → BTB_v2: btb_window_req / resp
# ---------------------------------------------------------------------------

# Spec §1.2 request table: req.start_pc, req.tid
# Spec §1.6.1: window_req/resp (§1.2)
WINDOW_REQ_FIELDS = {"start_pc", "tid"}

# Spec §1.2 resp table: window_base, records[16], count
WINDOW_RESP_FIELDS = {"window_base", "records", "count"}

# Spec §1.2 resp.records[]: {valid, offset(4b), target, br_type(3b), is_call,
#                            is_return, is_indirect, is_uncond, inst_size(1b: 0=2B, 1=4B)}
WINDOW_RECORD_FIELDS = {
    "valid",
    "offset",
    "target",
    "br_type",
    "is_call",
    "is_return",
    "is_indirect",
    "is_uncond",
}

# Spec §1.6.1 btb_update_req: {pc, target, tid, br_type, is_call, is_return,
#                               is_indirect, is_uncond, inst_size} (+valid)
BTB_UPDATE_V2_FIELDS = {
    "valid",
    # ADR-0051 / BAC §0.2(1): the install request is addressed by the branch's
    # LAST-2-BYTE key.  The field was `pc`, which named the superseded start-slot
    # placement; a fixture that fed a start here would now install a record one
    # slot away from the branch it means to describe.
    "key",
    "target",
    "tid",
    "br_type",
    "is_call",
    "is_return",
    "is_indirect",
    "is_uncond",
}


def _field_names(dc_cls):
    import dataclasses

    return {f.name for f in dataclasses.fields(dc_cls)}


def test_window_req_field_set_matches_spec():
    assert _field_names(BTBWindowReq) == WINDOW_REQ_FIELDS


def test_window_resp_field_set_matches_spec():
    assert _field_names(BTBWindowResp) == WINDOW_RESP_FIELDS


def test_window_record_field_set_matches_spec():
    assert _field_names(BTBWindowRecord) == WINDOW_RECORD_FIELDS


def test_btb_update_v2_field_set_matches_spec():
    assert _field_names(BTBUpdateReqV2) == BTB_UPDATE_V2_FIELDS


def test_window_record_round_trips_through_to_from_dict():
    r = BTBWindowRecord(
        valid=True,
        offset=3,
        target=0x1234,
        br_type=2,
        is_call=True,
        is_return=False,
        is_indirect=False,
        is_uncond=True,
    )
    back = BTBWindowRecord.from_dict(r.to_dict())
    assert back == r


def test_window_resp_round_trips_records():
    resp = BTBWindowResp(
        window_base=0x1000,
        records=[BTBWindowRecord(valid=True, offset=1, target=0x2000)],
        count=1,
    )
    back = BTBWindowResp.from_dict(resp.to_dict())
    assert back.window_base == 0x1000
    assert back.count == 1
    assert len(back.records) == 1
    assert back.records[0].offset == 1
    assert back.records[0].target == 0x2000


def test_window_req_round_trips():
    req = BTBWindowReq(start_pc=0x1004, tid=0)
    assert BTBWindowReq.from_dict(req.to_dict()) == req


def test_btb_update_v2_round_trips():
    req = BTBUpdateReqV2(
        valid=True,
        # ADR-0051: `key`, not `pc` — the request carries no size either (WP1b), so
        # a producer that skipped its conversion has nowhere to put the start.
        key=0x1000,
        target=0x2000,
        tid=0,
        br_type=1,
        is_call=False,
        is_return=False,
        is_indirect=False,
        is_uncond=False,
    )
    assert BTBUpdateReqV2.from_dict(req.to_dict()) == req


def test_btb_flush_req_exists():
    """§1.6.1 btb_flush (invalidate-all; called from reset/SMC path as v1)."""
    assert BTBFlushReq.from_dict(BTBFlushReq().to_dict()) == BTBFlushReq()


def test_inst_size_encoding_boundary():
    """The inst_size field is 1 bit and encodes 0 = 2 bytes, 1 = 4 bytes.

    Spec: BPU v2 §1.2 — one convention everywhere; matches the landed BTB
    field (`btb_cl.py:58`). A 4-byte branch MUST encode as 1; the old
    `2b: bytes` form could not represent 4 at all.
    """
    assert _u1(1) == 1
    assert _u1(0) == 0
    # ADR-0051 WP1b: neither bundle carries a length any more, so the round-trip
    # that used to prove the 1-bit encoding now proves its ABSENCE.
    r = BTBWindowRecord(valid=True, offset=0, target=0x2000)
    assert not hasattr(BTBWindowRecord.from_dict(r.to_dict()), "inst_size")

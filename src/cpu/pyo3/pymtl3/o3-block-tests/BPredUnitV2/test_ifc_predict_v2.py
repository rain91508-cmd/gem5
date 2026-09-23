"""Layer 0 interface-freeze tests — bpu_predict_ifc_v2 (BPU v2 §1.1).

Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §3 (L0.3).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_predict_ifc_v2 import (
    BPUPredictFTReq,
    BPUPredictFTResp,
)

# Spec §1.1 request table:
#   valid, tid, start_pc, window_base, count(5), records[16]
PREDICT_FT_REQ_FIELDS = {
    "valid",
    "tid",
    "start_pc",
    "window_base",
    "count",
    "records",
}

# Spec §1.1 response table:
#   valid, hist_full, bb_idx, taken_mask(16), terminal_idx(5), pred_target
PREDICT_FT_RESP_FIELDS = {
    "valid",
    "hist_full",
    "bb_idx",
    "taken_mask",
    "terminal_idx",
    "pred_target",
}


def _field_names(dc_cls):
    import dataclasses

    return {f.name for f in dataclasses.fields(dc_cls)}


def test_predict_ft_req_field_set_matches_spec():
    assert _field_names(BPUPredictFTReq) == PREDICT_FT_REQ_FIELDS


def test_predict_ft_resp_field_set_matches_spec():
    assert _field_names(BPUPredictFTResp) == PREDICT_FT_RESP_FIELDS


def test_predict_ft_req_round_trips():
    req = BPUPredictFTReq(
        valid=True,
        tid=0,
        start_pc=0x1004,
        window_base=0x1000,
        count=0,
        records=[],
    )
    assert BPUPredictFTReq.from_dict(req.to_dict()) == req


def test_predict_ft_resp_round_trips_with_defaults():
    """A no-terminal response: terminal_idx = -1, pred_target = 0 (A-3)."""
    resp = BPUPredictFTResp(
        valid=True,
        hist_full=False,
        bb_idx=3,
        taken_mask=0,
        terminal_idx=-1,
        pred_target=0,
    )
    back = BPUPredictFTResp.from_dict(resp.to_dict())
    assert back.terminal_idx == -1
    assert back.pred_target == 0
    assert back.bb_idx == 3
    assert back.valid is True


def test_predict_ft_resp_carries_a_16_bit_taken_mask():
    resp = BPUPredictFTResp(
        taken_mask=0x1 | 0x4,
        terminal_idx=2,
        pred_target=0x2000,
    )
    back = BPUPredictFTResp.from_dict(resp.to_dict())
    assert back.taken_mask == 0x1 | 0x4
    assert back.terminal_idx == 2

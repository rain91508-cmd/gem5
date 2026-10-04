"""Layer 0 interface-freeze tests — bpu_cpred_ifc_v2 (BPU v2 §1.6.2).

Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §3 (L0.3).

The cPred_v2 PORT SURFACE is part of the freeze (plan D8): gshare_v2 and
bimodal_v2 are two implementations of ONE contract.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_cpred_ifc_v2 import (
    CPredBatchLookupReq,
    CPredBatchLookupResp,
    CPredChkptAllocReq,
    CPredSetGhrReq,
    CPredSquashToReqV2,
    CPredTrainReqV2,
    CPredUpdateHistReqV2,
)

# Spec §1.6.2 batch_lookup_req: {keys[16], count, window_keys[16], window_count}
#   → {taken_mask[16], sat_mask[16]}
# ADR-0050 D4: the saturation snapshot is wider decode of the same read.
# ADR-0050 R10: `window_keys` / `window_count` carry PORT OCCUPANCY for the
# parallel BTB+cPred read — the window's slots are read, the members are answered.
# They add no answer field, and `window_count = 0` is the pre-R10 member-counted
# access, which is why they are a superset rather than a substitution.
BATCH_LOOKUP_REQ_FIELDS = {"keys", "count", "window_keys", "window_count"}
BATCH_LOOKUP_RESP_FIELDS = {"taken_mask", "sat_mask"}

# Spec §1.6.2 update_hist_req: {taken_bit} x k ordered
UPDATE_HIST_FIELDS = {"taken_bit"}

# Spec §1.6.2 train_req: {key, taken, ckpt_idx}.  `squashed` was DELETED by
# ADR-0048: it routed between a corrective arm and a commit arm, and the model
# now has exactly one writer (the resolve event, §3.8).  Amending this set is
# the contract change itself, which is why the pin exists.
#
# `filter_skip` (ADR-0050 D4, 2A.8c) is DELETED by D6's activation (2A.8d), for
# the same reason twice: a field that says "you may omit this write" is dead the
# moment the omission happens upstream, because the point of omitting it is that
# the table is never addressed -- and the only thing inside the table that could
# check the bit is the RMW read the suppression exists to avoid.  The bit's
# decision site is `BPredUnitV2CL._train_both_tables`; a request that reaches this
# interface is always a write that must happen.
TRAIN_FIELDS = {"key", "taken", "ckpt_idx"}

# Spec §1.6.2 set_ghr_req: {g}
SET_GHR_FIELDS = {"g"}

# Spec §1.6.2 squash_to_req: {ckpt_idx} — truncate only, NO GHR field
SQUASH_TO_FIELDS = {"ckpt_idx"}

# Spec §1.6.2 chkpt_alloc: {ghr} → idx
CHKPT_ALLOC_REQ_FIELDS = {"ghr"}


def _field_names(dc_cls):
    import dataclasses

    return {f.name for f in dataclasses.fields(dc_cls)}


def test_batch_lookup_req_field_set_matches_spec():
    assert _field_names(CPredBatchLookupReq) == BATCH_LOOKUP_REQ_FIELDS


def test_batch_lookup_resp_field_set_matches_spec():
    assert _field_names(CPredBatchLookupResp) == BATCH_LOOKUP_RESP_FIELDS


def test_update_hist_req_field_set_matches_spec():
    assert _field_names(CPredUpdateHistReqV2) == UPDATE_HIST_FIELDS


def test_train_req_field_set_matches_spec():
    assert _field_names(CPredTrainReqV2) == TRAIN_FIELDS


def test_set_ghr_req_field_set_matches_spec():
    assert _field_names(CPredSetGhrReq) == SET_GHR_FIELDS


def test_squash_to_req_has_no_ghr_field():
    """F-6: squash_to truncates ONLY — no GHR write, so no GHR field."""
    assert _field_names(CPredSquashToReqV2) == SQUASH_TO_FIELDS
    assert "ghr" not in _field_names(CPredSquashToReqV2)


def test_chkpt_alloc_req_field_set_matches_spec():
    assert _field_names(CPredChkptAllocReq) == CHKPT_ALLOC_REQ_FIELDS


def test_batch_lookup_req_round_trips_keys_and_count():
    req = CPredBatchLookupReq(keys=[0x10, 0x20, 0x30], count=3)
    back = CPredBatchLookupReq.from_dict(req.to_dict())
    assert back.count == 3
    assert back.keys == [0x10, 0x20, 0x30]


def test_batch_lookup_resp_round_trips_taken_mask():
    resp = CPredBatchLookupResp(taken_mask=0b1011)
    assert CPredBatchLookupResp.from_dict(resp.to_dict()).taken_mask == 0b1011


def test_train_req_round_trips_all_three_fields():
    req = CPredTrainReqV2(key=0x40, taken=True, ckpt_idx=5)
    back = CPredTrainReqV2.from_dict(req.to_dict())
    assert back == req


def test_set_ghr_req_round_trips():
    req = CPredSetGhrReq(g=0xDEADBEEF)
    assert CPredSetGhrReq.from_dict(req.to_dict()) == req


def test_squash_to_req_round_trips():
    req = CPredSquashToReqV2(ckpt_idx=7)
    assert CPredSquashToReqV2.from_dict(req.to_dict()) == req


def test_chkpt_alloc_req_round_trips():
    req = CPredChkptAllocReq(ghr=0x1234)
    assert CPredChkptAllocReq.from_dict(req.to_dict()) == req


def test_update_hist_req_round_trips():
    req = CPredUpdateHistReqV2(taken_bit=True)
    assert CPredUpdateHistReqV2.from_dict(req.to_dict()) == req

"""Ruling I6 — `None` is the validity guard for `bb_idx`.

Plan: docs/superpowers/plans/2026-09-22-plan-set-req4-row-release.md, Fix 3.
Spec: BAC_CL_v2_Block_Spec.md §0.1 req 4; BPredUnit_CL_v2_Block_Spec.md §3.3.

`0` is a legal allocated BB row index, so it cannot mean "absent" on any hop
of the `bb_idx` chain.  The guard is a Python `None`, carried out of band —
the same convention `bc_commit_bb_idx = [None] * max_threads` already uses for
"no commit event" (`commit_cl.py:329`, `bac_ctrl_ifc.py:45`).

The hazard this file pins: every hop's `to_dict()` runs the `_u8` family
over the value, and `_u8(None)` raises `TypeError`; `from_dict()` then
coerces a missing key back to `0` — reintroducing exactly the bug I6 removes.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest

from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus
from o3.interfaces.bpu_update_ifc import BPUUpdateReq
from o3.interfaces.commit_rob_ifc import ROBHeadInst
from o3.interfaces.decode_rename_ifc import DynInstDecodeRename
from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode
from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickReq
from o3.interfaces.rename_types import DynInstRename
from o3.interfaces.types import _u8


# ---------------------------------------------------------------------------
# The hazard itself, pinned: `_u8(None)` raises.
# ---------------------------------------------------------------------------


def test_u8_raises_on_none():
    """`_u8` is `int(val) & 0xFF`; `int(None)` is a TypeError.

    This is why a `None`-carrying dataclass cannot blindly keep `_u8` in
    `to_dict()` — the wire would raise, and any "fix" that swallows it
    (e.g. `_u8(v or 0)`) silently reproduces the I6 bug.
    """
    with pytest.raises(TypeError):
        _u8(None)


# ---------------------------------------------------------------------------
# Per-hop round-trip: `None` must survive `to_dict()` -> `from_dict()`.
# ---------------------------------------------------------------------------


def test_bpu_update_req_round_trips_none_bb_idx():
    """The measured hazard: `bpu_update_ifc.py:41` `_u8(self.bpu_update_bb_idx)`.

    This is the wire between BAC and the BPU's release gate (§3.3).  A `None`
    coerced to `0` here names a *real* row 0, so the gate would fire on it.
    """
    req = BPUUpdateReq(
        bpu_update_valid=True,
        bpu_update_bb_idx=None,
        bpu_update_tid=0,
    )
    back = BPUUpdateReq.from_dict(req.to_dict())
    assert back.bpu_update_bb_idx is None
    # The whole point: not silently 0.
    assert back.bpu_update_bb_idx != 0


def test_bpu_update_req_still_round_trips_a_real_index():
    """Contrapositive: `None`-preservation must not break a legal index."""
    for idx in (0, 1, 31, 255):
        req = BPUUpdateReq(bpu_update_valid=True, bpu_update_bb_idx=idx)
        assert BPUUpdateReq.from_dict(req.to_dict()).bpu_update_bb_idx == idx


def test_fetch_decode_inst_round_trips_none_bb_idx():
    """Fetch -> Decode: `fd_inst_bb_idx` (fetch_cl.py:1221 `else 0`)."""
    inst = DynInstFetchDecode(fd_inst_pc=0x80000000, fd_inst_bb_idx=None)
    back = DynInstFetchDecode.from_dict(inst.to_dict())
    assert back.fd_inst_bb_idx is None


def test_decode_rename_inst_round_trips_none_bb_idx():
    """Decode -> Rename: `dr_inst_bb_idx` (decode_cl.py:1182 `getattr(..., 0)`)."""
    inst = DynInstDecodeRename(dr_inst_pc=0x80000000, dr_inst_bb_idx=None)
    back = DynInstDecodeRename.from_dict(inst.to_dict())
    assert back.dr_inst_bb_idx is None


def test_rename_inst_round_trips_none_bb_idx():
    """Rename -> ROB: `ri_inst_bb_idx` (rename_cl.py:792 `getattr(..., 0)`)."""
    inst = DynInstRename(ri_inst_pc=0x80000000, ri_inst_bb_idx=None)
    back = DynInstRename.from_dict(inst.to_dict())
    assert back.ri_inst_bb_idx is None


def test_per_thread_fetch_tick_req_round_trips_none_bb_idx():
    """The request cursor's hop: `pt_ftq_peek_bb_idx` (the surviving FTQ -> Fetch
    row field).

    Restated 2026-10-19 for ADR-0052 D13 ruling 1: `pt_ftq_bb_idx` is deleted with
    every other `pt_ftq_*` HEAD field (the whole head latch on the tick request —
    `per_thread_fetch_ifc.py` now lists only `pt_ftq_peek_*`).  The law this file
    pins is unchanged and the hazard is identical: the peek carries the row of the
    fetch target the requester asked for, `None` is its out-of-band "absent", and
    `to_dict()` must neither raise on it (that is the `_u8(None)` leg pinned above)
    nor coerce it to the legal row 0.
    """
    req = PerThreadFetchTickReq(pt_ftq_peek_bb_idx=None)
    back = PerThreadFetchTickReq.from_dict(req.to_dict())
    assert back.pt_ftq_peek_bb_idx is None
    # The whole point, unchanged from the head-field form: not silently 0.
    assert back.pt_ftq_peek_bb_idx != 0
    # A real row still round-trips on the same hop.
    assert (
        PerThreadFetchTickReq.from_dict(
            PerThreadFetchTickReq(pt_ftq_peek_bb_idx=7).to_dict()
        ).pt_ftq_peek_bb_idx
        == 7
    )


def test_rob_head_inst_round_trips_none_bb_idx():
    """ROB -> Commit: `robhi_bb_idx` (rob_cl.py:2735 `.get(..., 0)`)."""
    inst = ROBHeadInst(robhi_pc=0x80000000, robhi_bb_idx=None)
    back = ROBHeadInst.from_dict(inst.to_dict())
    assert back.robhi_bb_idx is None


def test_bac_backward_ctrl_bus_round_trips_none_commit_bb_idx():
    """Commit -> BAC: `bc_commit_bb_idx[tid]` — the existing `None` convention.

    This one already works (it is the precedent I6 generalises); pinning it
    keeps the convention from regressing while the other hops are changed.
    """
    # `P.MaxThreads` is a compile-time constant (1 in this tree), so index
    # only what exists; the convention is per-element, not per-list.
    bus = BACBackwardCtrlBus()
    bus.bc_commit_bb_idx[0] = None
    back = BACBackwardCtrlBus.from_dict(bus.to_dict())
    assert back.bc_commit_bb_idx[0] is None

    bus2 = BACBackwardCtrlBus()
    bus2.bc_commit_bb_idx[0] = 7
    back2 = BACBackwardCtrlBus.from_dict(bus2.to_dict())
    assert back2.bc_commit_bb_idx[0] == 7


def test_ftq_ctrl_insert_req_round_trips_none_bb_idx():
    """BPU -> BAC -> FTQ insert: `ftq_bb_idx` (ftq_ctrl_ifc.py:48)."""
    from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq

    req = FTQInsertReq(ftq_start_pc=0x80000000, ftq_bb_idx=None)
    back = FTQInsertReq.from_dict(req.to_dict())
    assert back.ftq_bb_idx is None

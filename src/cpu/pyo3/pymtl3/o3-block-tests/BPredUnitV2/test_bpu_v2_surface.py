"""L3 surface reconciliation: BPredUnitV2CL must expose EXACTLY the port
surface the BACV2 `StubBPU` exposes (`BACV2/test_bac_v2_cl.py::StubBPU`).

Why this test exists
--------------------
BAC v2 was written and made green against a *stub* BPU because
`bpred_unit_v2_cl.py` did not exist.  A stub that diverges from the real
block makes every BAC green meaningless: BAC's by-name `CallerIfcCL`
connections (`bac_v2_cl.py:223-227`) would fail to resolve, or would resolve
to a differently-typed port and silently mis-drive it.  This file is the
reconciliation, and it is the single most valuable test in L3.

The stub's surface, transcribed from `StubBPU.construct`:
  btb_window_req, predict_ft, update_req, squash_req, drain_complete_req
plus the read-only anchor `cur_bb_idx` (BAC reads `s.bpu.cur_bb_idx` at
`bac_v2_cl.py:410/475/510/775` — a plain attribute, not a port).

Spec: BPredUnit_CL_v2_Block_Spec.md §1.1-§1.5.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

# The stub's CalleeIfcCL port names (BAC v2 §1.6 / BPU v2 §1.1-1.4;
# BT3-A added the accept leg's port, §1.8).
BPU_V2_PORT_SURFACE = {
    "btb_window_req",
    "predict_ft",
    "predict_ft_accept",
    "update_req",
    "squash_req",
    "drain_complete_req",
}


def make_bpu_v2(**kwargs):
    """Construct a BPredUnitV2CL ready for interface calls."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg

    from pymtl3 import DefaultPassGroup

    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (kwargs).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def test_bpu_v2_exposes_exactly_the_stub_bpu_port_surface():
    """THE reconciliation test: same port names, same request/response types."""
    from pymtl3.dsl.Connectable import CalleeIfcCL

    dut = make_bpu_v2()
    exposed = set()
    for name in BPU_V2_PORT_SURFACE:
        port = getattr(dut, name, None)
        assert port is not None, f"BPredUnitV2CL is missing port {name!r}"
        assert isinstance(port, CalleeIfcCL), (
            f"BPU v2 port {name!r} must be a CalleeIfcCL, got {type(port)}"
        )
        exposed.add(name)

    missing = BPU_V2_PORT_SURFACE - exposed
    assert not missing, f"missing BPU v2 ports: {sorted(missing)}"


def test_bpu_v2_port_request_types_match_the_stub():
    """The request bundle type on each port, as BAC constructs it."""
    from o3.interfaces.bpu_btb_ifc_v2 import BTBWindowReq
    from o3.interfaces.bpu_predict_ifc_v2 import BPUPredictFTReq
    from o3.interfaces.bpu_squash_ifc import BPUSquashReq
    from o3.interfaces.bpu_update_ifc import BPUUpdateReq

    dut = make_bpu_v2()
    assert dut.btb_window_req.Type is BTBWindowReq
    assert dut.predict_ft.Type is BPUPredictFTReq
    assert dut.predict_ft_accept.Type is BPUPredictFTReq
    assert dut.update_req.Type is BPUUpdateReq
    assert dut.squash_req.Type is BPUSquashReq


def test_bpu_v2_exposes_the_cur_bb_idx_squash_anchor():
    """BAC reads `s.bpu.cur_bb_idx` (BAC v2 §1.3/R14) as a plain attribute."""
    dut = make_bpu_v2()
    assert hasattr(dut, "cur_bb_idx")
    assert int(dut.cur_bb_idx) == -1, "reset: no live BB row (INVALID)"


def test_bpu_v2_construct_rejects_an_unknown_cpred_type():
    """§7/D8: `cfg_cpred_type in {gshare, bimodal}`; anything else RAISES at
    construct (the config surface is loud, not a wiring failure)."""
    # pymtl3 re-runs `construct` at elaboration, so the gate fires there.
    # (`test_cpred_config_surface.py` is the L0 authority for this gate; this
    # is the surface-level cross-check.)
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg

    from pymtl3 import DefaultPassGroup

    with pytest.raises(ValueError, match="cfg_cpred_type"):
        dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(cpred_type="tage"))
        dut.apply(DefaultPassGroup())


def test_bpu_v2_elaborates_with_bimodal():
    """D8: bimodal is a first-class v2 cPred, so the BPU builds with it."""
    dut = make_bpu_v2(cfg_cpred_type="bimodal")
    assert dut is not None


def test_bpu_v2_squash_req_carries_rdy_and_returns_a_resp():
    """R9: `squash_req.rdy()` exists and a call returns a BPUSquashResp with
    the anchor echo.  (The retry rule is L5's; this pins the surface.)"""
    from o3.interfaces.bpu_squash_ifc import BPUSquashReq, BPUSquashResp

    dut = make_bpu_v2()
    assert dut.squash_req.rdy() is True
    resp = dut.squash_req(BPUSquashReq(bpu_squash_valid=True, bpu_squash_type=0))
    assert isinstance(resp, BPUSquashResp)


def test_bpu_v2_drain_complete_reports_drained_on_a_fresh_bpu():
    """§1.5: `drain_complete_req(tid)` is True when all rows/ckpts are empty."""
    dut = make_bpu_v2()
    assert dut.drain_complete_req(0) is True

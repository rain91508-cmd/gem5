"""Layer 0 — the v2 config surface for `cfg_cpred_type` (plan §3/L0.3, D8).

`gshare` and `bimodal` elaborate; ANY other value raises at construct with a
clear message.  This is the test that makes "unsupported config" loud rather
than a wiring failure three layers down (D8's rationale, and R7's lesson:
bimodal's unsupported state must fail at construct, not at elaboration).

Run against the v2 BPU (L3's file).  No v2 BPU exists at L0 -> correct RED.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))


def make_bpu_v2(**kwargs):
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg

    from pymtl3 import DefaultPassGroup

    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (kwargs).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


@pytest.mark.parametrize("cpred_type", ["gshare", "bimodal"])
def test_supported_cpred_types_elaborate(cpred_type):
    dut = make_bpu_v2(cfg_cpred_type=cpred_type)
    assert dut is not None
    assert hasattr(dut, "sim_tick")


def test_unsupported_cpred_type_raises_at_construct():
    """An unknown cpred type is a loud construct-time failure, not a wiring
    failure at elaboration."""
    with pytest.raises(Exception) as exc:
        make_bpu_v2(cfg_cpred_type="tage")
    assert "tage" in str(exc.value), (
        f"the error must name the offending value; got: {exc.value}"
    )

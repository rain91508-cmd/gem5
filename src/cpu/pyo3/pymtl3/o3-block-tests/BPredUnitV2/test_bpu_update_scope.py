"""C-04 — the commit-update port is single-thread scoped on the BPU side."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402

from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg
  # noqa: E402
from o3.interfaces.bpu_update_ifc import BPUUpdateReq  # noqa: E402


def test_the_commit_update_port_refuses_multiple_threads():
    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(num_threads=2))
    dut.apply(DefaultPassGroup())

    with pytest.raises(AssertionError, match="single-thread"):
        dut.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=5,
                bpu_update_tid=0,
            )
        )

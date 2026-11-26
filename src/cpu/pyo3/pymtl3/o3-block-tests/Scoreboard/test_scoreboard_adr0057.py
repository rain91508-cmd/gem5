"""ADR-0057 §7 directed test T-P5: scoreboard burst at production peak.

The per-class pending_wb_set partition must accept a full
production-peak burst of same-class set requests in one cycle (Int
peak = 12) with no loss, refuse the (peak+1)-th with the invariant
RAISE (the pre-ADR silent fall-through was a lost wakeup), and keep
the other classes' partitions unaffected by an Int burst.
"""

import pytest
from conftest import make_scoreboard
from o3.interfaces.types import PhysRegId


class TestTP5ScoreboardBurst:
    def test_int_burst_at_production_peak_accepted(self):
        dut = make_scoreboard()
        peak = dut.cfg_wb_peak_per_class[0]  # Int
        assert peak == 12
        # A full peak burst of distinct Int dests in one cycle.
        # (Placement is observed on the pending array directly: the
        # up_commit drain consumes the entries on the next tick, which
        # is the mechanism working, not a loss.)
        for i in range(peak):
            dut.wb_set_req(PhysRegId(flat_index=10 + i))
        base = dut.cfg_wb_seg_base[0]
        seg = dut.pending_wb_set[base : base + peak]
        assert all(slot.valid for slot in seg), (
            "every request in a production-peak burst must be placed"
        )

    def test_burst_beyond_peak_raises_not_silent(self):
        dut = make_scoreboard()
        peak = dut.cfg_wb_peak_per_class[0]
        for i in range(peak):
            dut.wb_set_req(PhysRegId(flat_index=10 + i))
        with pytest.raises(AssertionError, match="production peak"):
            dut.wb_set_req(PhysRegId(flat_index=10 + peak))

    def test_int_burst_does_not_touch_float_partition(self):
        dut = make_scoreboard()
        peak = dut.cfg_wb_peak_per_class[0]
        for i in range(peak):
            dut.wb_set_req(PhysRegId(flat_index=10 + i))
        # A Float request still places in its own partition.
        dut.wb_set_req(PhysRegId(flat_index=266))
        fbase = dut.cfg_wb_seg_base[1]
        assert dut.pending_wb_set[fbase].valid

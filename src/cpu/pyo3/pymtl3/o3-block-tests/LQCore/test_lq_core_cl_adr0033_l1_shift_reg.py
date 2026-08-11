"""ADR 0033 §12 Q15: L1 speculation shift register in LQCoreCL.

The L1 speculation shift register is a hardware-style latency pipeline that
fires `fu_early_complete` at the correct cycle (`issue + L1_HIT_LAT - ISS_LAT`).

Shift register semantics:
- Pushed at execute_load (T_issue) with (cluster_id, iq_local_id) of the LDA.
- Depth = L1_HIT_LAT - ISS_LAT (cycles).
- Pop at T_issue + L1_HIT_LAT - ISS_LAT → fires fu_early_complete.
- Entry payload is ONLY (cluster_id, iq_local_id) — NO mask (IQ owns
  consumer_mask exclusively; mask snapshot is captured at IQ on ack arrival).
- Fire-and-release: slot releases immediately when its entry pops.

RED phase: tests will fail because LQCoreCL has no L1 speculation shift register.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lq_core
from o3.params import O3Params as P


class TestL1SpeculationShiftRegisterADR0033:
    """ADR 0033 §12 Q15: L1 speculation shift register in LQCoreCL."""

    def test_lq_core_exposes_l1_shift_register_state(self):
        """LQCoreCL must expose state_l1_spec_shift_reg array.

        The shift register is a list of slots (one per LQ entry) where each
        slot can hold a pending (cluster_id, iq_local_id) entry. Empty slots
        are marked as invalid (e.g., None or valid=False).
        """
        dut = make_lq_core()
        assert hasattr(dut, "state_l1_spec_shift_reg"), (
            "LQCoreCL must expose state_l1_spec_shift_reg for L1 speculation "
            "(ADR 0033 §12 Q15: shift register as latency-info pipeline)"
        )

    def test_l1_shift_register_depth_is_l1_lat_minus_iss_lat(self):
        """L1 shift register depth must equal L1_HIT_LAT - ISS_LAT.

        With default ISS_LAT=1, L1_HIT_LAT=1, depth = 0 (degenerate — early-ack
        fires at issue cycle). User can set L1_HIT_LAT=2 to enable 1-cycle
        speculation benefit.
        """
        # Construct with L1_HIT_LAT=2, ISS_LAT=1 → depth = 1
        dut = make_lq_core(cfg_L1_HIT_LAT=2, cfg_ISS_LAT=1)
        expected_depth = 2 - 1
        assert len(dut.state_l1_spec_shift_reg) == expected_depth, (
            f"L1 shift register depth must be L1_HIT_LAT - ISS_LAT = "
            f"{expected_depth}, got {len(dut.state_l1_spec_shift_reg)}"
        )

    def test_l1_shift_register_default_depth_matches_params(self):
        """Default L1 shift register depth = P.L1_HIT_LAT - P.ISS_LAT."""
        dut = make_lq_core()
        expected_depth = P.L1_HIT_LAT - P.ISS_LAT
        assert len(dut.state_l1_spec_shift_reg) == expected_depth, (
            f"Default L1 shift register depth must be P.L1_HIT_LAT - "
            f"P.ISS_LAT = {expected_depth}"
        )

    def test_execute_load_pushes_to_l1_shift_register(self):
        """execute_load for an LDA pushes (cluster_id, iq_local_id) to L1 shift register.

        With L1_HIT_LAT=3, ISS_LAT=1, depth = 2. Push at T_issue goes to
        slot [1] (push-side = [-1]). After 1 tick, slot [0] (pop-side). After
        2 ticks, the entry pops and fires fu_early_complete.

        This test simulates the parent's up_process behavior: directly
        pushing to the L1 shift register's push-side slot (slot[-1]).
        The parent's actual execute_load integration is tested in
        LSQParent's speculation tests.
        """
        dut = make_lq_core(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)

        # Simulate parent's up_process pushing to L1 shift register at T_issue.
        # Push-side is the last slot (slot[-1] = slot[1] for depth=2).
        push_slot = dut.state_l1_spec_shift_reg[-1]
        push_slot["valid"] = True
        push_slot["cluster_id"] = 4  # Mem cluster
        push_slot["iq_local_id"] = 7

        # Verify push: L1 shift register push-side slot should have the entry.
        # Re-read to confirm the push persisted.
        push_slot_after = dut.state_l1_spec_shift_reg[-1]
        assert (
            push_slot_after["valid"] is True
        ), "L1 shift register push-side slot must be valid after push"
        assert (
            push_slot_after["cluster_id"] == 4
        ), f"Pushed cluster_id must be 4 (Mem cluster); got {push_slot_after['cluster_id']}"
        assert (
            push_slot_after["iq_local_id"] == 7
        ), f"Pushed iq_local_id must be 7; got {push_slot_after['iq_local_id']}"

    def test_l1_shift_register_pop_fires_fu_early_complete(self):
        """After L1_HIT_LAT - ISS_LAT cycles, shift register pop fires fu_early_complete.

        With L1_HIT_LAT=3, ISS_LAT=1: depth=2, pop fires at T_issue + 2.
        Test simulates parent's push by directly setting slot[-1] state.
        """
        dut = make_lq_core(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        # T_issue: push to slot[-1] (slot[1] for depth=2)
        push_slot = dut.state_l1_spec_shift_reg[-1]
        push_slot["valid"] = True
        push_slot["cluster_id"] = 4
        push_slot["iq_local_id"] = 7
        fired_acks.clear()  # ignore any spurious fires during push

        # Tick (L1_HIT_LAT - ISS_LAT) = 2 cycles. After 2 ticks, pop fires.
        dut.sim_tick()  # T_issue + 1: shift, entry now at slot[0]
        # Pop hasn't fired yet (only fires at T_issue+2).
        assert (
            4,
            7,
            0,
        ) not in fired_acks, (
            f"fu_early_complete must NOT fire at T_issue+1; got {fired_acks}"
        )
        dut.sim_tick()  # T_issue + 2 → pop fires fu_early_complete

        assert (4, 7, 0) in fired_acks, (
            f"L1 shift register pop at T_issue + 2 must fire "
            f"fu_early_complete(4, 7, 0); got {fired_acks}"
        )

    def test_l1_shift_register_release_after_pop(self):
        """After pop, the slot[0] is released (valid=False).

        Fire-and-release semantics: shift register slot releases immediately
        when its entry pops. Lifecycle tracking of the LQ entry is owned by
        LQ entry state, NOT by the shift register.
        """
        dut = make_lq_core(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        # Push to slot[-1]
        push_slot = dut.state_l1_spec_shift_reg[-1]
        push_slot["valid"] = True
        push_slot["cluster_id"] = 4
        push_slot["iq_local_id"] = 7

        # Tick twice to fire pop
        dut.sim_tick()
        dut.sim_tick()
        assert (4, 7, 0) in fired_acks, "Pop must fire after 2 ticks"

        # Verify all shift register slots are now empty (released)
        for i, slot in enumerate(dut.state_l1_spec_shift_reg):
            assert slot["valid"] is False, (
                f"Shift register slot[{i}] must be released (valid=False) "
                f"after pop; got valid={slot['valid']}"
            )

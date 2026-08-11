"""ADR 0033 §12 Q15: L2 speculation shift register in LQCoreCL.

L2 speculation shift register fires fu_early_complete at
`T_tlb + L2_HIT_LAT - ISS_LAT` (speculative, after TLB returns PA and
PA read is issued to L2). Reuses fu_early_complete CallerIfcCL — the
IQ's acked_mask is idempotent (Q6.2), so multiple acks for the same
bit are no-ops.

L2 speculation is only activated after L1 NACK (Q2 — L2 only after L1
miss; L1 hit cancels L2). The L2 entry is pushed at T_tlb (when
translate_result arrives with PA). Since L2_HIT_LAT >= L1_HIT_LAT
(invariant enforced at construct time), L2 ack arrives strictly after
L1 NACK — guaranteeing the IQ sees (ack, nack, ack) sequence.

Shift direction matches L1: [0] = pop-side (fires this cycle),
[-1] = push-side. Fire-and-release: slot releases immediately on pop.

These tests verify:
  1. state_l2_spec_shift_reg exists.
  2. depth = L2_HIT_LAT - ISS_LAT.
  3. Push to slot[-1] at T_tlb.
  4. Pop fires fu_early_complete at T_tlb + L2_HIT_LAT - ISS_LAT.
  5. Slot released after pop.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lq_core
from o3.params import O3Params as P


class TestL2SpeculationShiftRegisterADR0033:
    """ADR 0033 §12 Q15: L2 speculation shift register in LQCoreCL."""

    def test_lq_core_exposes_l2_shift_register_state(self):
        """LQCoreCL must expose state_l2_spec_shift_reg array."""
        dut = make_lq_core()
        assert hasattr(dut, "state_l2_spec_shift_reg"), (
            "LQCoreCL must expose state_l2_spec_shift_reg for L2 speculation "
            "(ADR 0033 §12 Q15: two-stage speculation)"
        )

    def test_l2_shift_register_depth_is_l2_lat_minus_iss_lat(self):
        """L2 shift register depth = L2_HIT_LAT - ISS_LAT."""
        # Construct with L2_HIT_LAT=5, ISS_LAT=1 → depth = 4
        dut = make_lq_core(cfg_L2_HIT_LAT=5, cfg_ISS_LAT=1)
        expected_depth = 5 - 1
        assert len(dut.state_l2_spec_shift_reg) == expected_depth, (
            f"L2 shift register depth must be L2_HIT_LAT - ISS_LAT = "
            f"{expected_depth}, got {len(dut.state_l2_spec_shift_reg)}"
        )

    def test_l2_shift_register_default_depth_matches_params(self):
        """Default L2 shift register depth = P.L2_HIT_LAT - P.ISS_LAT."""
        dut = make_lq_core()
        expected_depth = P.L2_HIT_LAT - P.ISS_LAT
        assert len(dut.state_l2_spec_shift_reg) == expected_depth, (
            f"Default L2 shift register depth must be P.L2_HIT_LAT - "
            f"P.ISS_LAT = {expected_depth}"
        )

    def test_l2_shift_register_push_persists_payload(self):
        """Push to L2 shift register slot[-1] persists (cluster_id, iq_local_id).

        Simulates parent's up_process pushing to L2 shift register at T_tlb
        (after translate_result arrives with PA).
        """
        dut = make_lq_core(cfg_L2_HIT_LAT=5, cfg_ISS_LAT=1)

        # Simulate parent's push to L2 shift register at T_tlb
        push_slot = dut.state_l2_spec_shift_reg[-1]
        push_slot["valid"] = True
        push_slot["cluster_id"] = 4
        push_slot["iq_local_id"] = 7

        # Verify push: re-read slot[-1] to confirm persistence
        push_slot_after = dut.state_l2_spec_shift_reg[-1]
        assert (
            push_slot_after["valid"] is True
        ), "L2 shift register push-side slot must be valid after push"
        assert (
            push_slot_after["cluster_id"] == 4
        ), f"Pushed cluster_id must be 4; got {push_slot_after['cluster_id']}"
        assert (
            push_slot_after["iq_local_id"] == 7
        ), f"Pushed iq_local_id must be 7; got {push_slot_after['iq_local_id']}"

    def test_l2_shift_register_pop_fires_fu_early_complete(self):
        """After L2_HIT_LAT - ISS_LAT cycles, L2 pop fires fu_early_complete.

        With L2_HIT_LAT=3, ISS_LAT=1: depth=2, pop fires at T_tlb + 2.
        """
        dut = make_lq_core(cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1)

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        # T_tlb: push to slot[-1]
        push_slot = dut.state_l2_spec_shift_reg[-1]
        push_slot["valid"] = True
        push_slot["cluster_id"] = 4
        push_slot["iq_local_id"] = 7
        fired_acks.clear()

        # Tick 1: shift, entry at slot[0]; no pop yet
        dut.sim_tick()
        assert (
            4,
            7,
            0,
        ) not in fired_acks, (
            f"fu_early_complete must NOT fire at T_tlb+1; got {fired_acks}"
        )

        # Tick 2: pop fires fu_early_complete(4, 7, 0)
        dut.sim_tick()
        assert (4, 7, 0) in fired_acks, (
            f"L2 shift register pop at T_tlb + 2 must fire "
            f"fu_early_complete(4, 7, 0); got {fired_acks}"
        )

    def test_l2_shift_register_release_after_pop(self):
        """After pop, all L2 shift register slots are released (valid=False)."""
        dut = make_lq_core(cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1)

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        # Push to slot[-1]
        push_slot = dut.state_l2_spec_shift_reg[-1]
        push_slot["valid"] = True
        push_slot["cluster_id"] = 4
        push_slot["iq_local_id"] = 7

        # Tick twice to pop
        dut.sim_tick()
        dut.sim_tick()
        assert (4, 7, 0) in fired_acks, "Pop must fire after 2 ticks"

        # Verify all slots released after pop
        for i, slot in enumerate(dut.state_l2_spec_shift_reg):
            assert slot["valid"] is False, (
                f"L2 shift register slot[{i}] must be released after pop; "
                f"got valid={slot['valid']}"
            )

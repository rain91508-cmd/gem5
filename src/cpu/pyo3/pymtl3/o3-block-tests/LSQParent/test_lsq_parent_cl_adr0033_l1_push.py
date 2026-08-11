"""ADR 0033 §12 Q15: LSQParent → L1 shift register push integration.

When LSQParentCL processes execute_load for a non-squashed, non-predicated
LDA, it must push (cluster_id, iq_local_id) to LQCoreCL's L1 speculation
shift register's push-side slot (slot[-1]). The shift register then advances
through L1_HIT_LAT - ISS_LAT cycles and fires fu_early_complete at the
correct speculative timing point.

Tests cover three integration behaviors:
  1. LSQParent forwards cfg_L1_HIT_LAT / cfg_ISS_LAT to LQCoreCL.
  2. execute_load (non-squashed) pushes to L1 shift register push-side.
  3. After L1_HIT_LAT - ISS_LAT cycles, fu_early_complete fires with the
     pushed (cluster_id, iq_local_id).

Squashed / predicated execute_load paths do NOT push (Q13 fast path
fires fu_real_complete immediately; no speculation needed).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent
from o3.params import O3Params as P


class TestLSQParentL1ShiftRegisterParamForwarding:
    """LSQParent must forward cfg_L1_HIT_LAT / cfg_ISS_LAT to LQCoreCL."""

    def test_lsq_parent_accepts_l1_hit_lat_kwarg(self):
        """LSQParentCL.construct must accept cfg_L1_HIT_LAT."""
        dut = make_lsq_parent(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)
        assert (
            dut.lq_core.cfg_L1_HIT_LAT == 3
        ), "LSQParent must forward cfg_L1_HIT_LAT to LQCoreCL"
        assert (
            dut.lq_core.cfg_ISS_LAT == 1
        ), "LSQParent must forward cfg_ISS_LAT to LQCoreCL"

    def test_lsq_parent_accepts_l2_hit_lat_kwarg(self):
        """LSQParentCL.construct must accept cfg_L2_HIT_LAT."""
        dut = make_lsq_parent(cfg_L2_HIT_LAT=10)
        assert (
            dut.lq_core.cfg_L2_HIT_LAT == 10
        ), "LSQParent must forward cfg_L2_HIT_LAT to LQCoreCL"

    def test_lsq_parent_default_l1_hit_lat_matches_params(self):
        """Default cfg_L1_HIT_LAT = P.L1_HIT_LAT."""
        dut = make_lsq_parent()
        assert dut.lq_core.cfg_L1_HIT_LAT == P.L1_HIT_LAT


class TestLSQParentExecuteLoadPushesToL1ShiftRegister:
    """execute_load for non-squashed LDA pushes to L1 shift register.

    The push happens in LSQParent's up_process (@update_once) at T_issue.
    LQCoreCL's up_once_l1_shift (@update_once, runs after up_process)
    shifts the entry one step toward pop-side. After L1_HIT_LAT - ISS_LAT
    ticks, the entry reaches pop-side and fires fu_early_complete.
    """

    def test_execute_load_pushes_cluster_id_and_iq_local_id(self):
        """execute_load(cluster_id=4, iq_local_id=7) pushes to L1 shift reg.

        After 1 tick (T_issue+1), the entry should be in the shift
        register (at slot[0] for depth=2, shifted from slot[-1] by
        up_once_l1_shift).
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        # P1 class L (2026-08-11 grill decision): the push is buffered by
        # push_l1_spec and applied in the child's up_clear @update_ff (+1
        # cycle), then up_once_l1_shift moves it to slot[0].  After 2 ticks
        # the entry is at slot[0] of LQCoreCL's L1 shift register (still
        # valid, not yet popped).
        dut.sim_tick()  # T_issue: push_l1_spec buffered (no push yet)
        dut.sim_tick()  # T_issue+1: @update_ff applies push; shift to slot[0]

        # Find the entry in the shift register
        found = False
        for i, slot in enumerate(dut.lq_core.state_l1_spec_shift_reg):
            if (
                slot["valid"]
                and slot["cluster_id"] == 4
                and slot["iq_local_id"] == 7
            ):
                found = True
                break
        assert found, (
            "After execute_load + 1 tick, L1 shift register must contain "
            "the pushed (cluster_id=4, iq_local_id=7) entry"
        )

    def test_squashed_execute_load_does_not_push(self):
        """Squashed execute_load skips L1 shift register push.

        Q13 fast path fires fu_real_complete immediately at execute_load
        cycle — no speculation needed (the load is being squashed).
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            squashed=True,
            cluster_id=4,
            iq_local_id=7,
        )
        dut.sim_tick()

        # Shift register should be empty (no push for squashed path)
        for i, slot in enumerate(dut.lq_core.state_l1_spec_shift_reg):
            assert not slot["valid"], (
                f"Squashed execute_load must NOT push to L1 shift register; "
                f"slot[{i}] is valid with cluster_id={slot['cluster_id']}"
            )

    def test_predicated_execute_load_does_not_push(self):
        """Predicated-false execute_load skips L1 shift register push."""
        dut = make_lsq_parent(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            predicated=True,
            cluster_id=4,
            iq_local_id=7,
        )
        dut.sim_tick()

        for i, slot in enumerate(dut.lq_core.state_l1_spec_shift_reg):
            assert not slot["valid"], (
                f"Predicated execute_load must NOT push to L1 shift register; "
                f"slot[{i}] is valid"
            )


class TestLSQParentL1ShiftRegisterPopFires:
    """After L1_HIT_LAT - ISS_LAT cycles, fu_early_complete fires.

    With L1_HIT_LAT=3, ISS_LAT=1: depth=2, pop fires at T_issue + 2.
    """

    def test_pop_fires_fu_early_complete_with_pushed_payload(self):
        """execute_load(cluster_id=4, iq_local_id=7) → 3 ticks later,
        fu_early_complete(4, 7) fires (P1 class L: +1 cycle for the
        @update_ff push application).
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1)

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        fired_acks.clear()  # ignore any spurious fires during execute_load

        # Tick 1 (T_issue): push_l1_spec buffered (no register write yet)
        dut.sim_tick()
        # Pop hasn't fired yet
        assert (
            4,
            7,
            1,
        ) not in fired_acks, (
            f"fu_early_complete must NOT fire at T_issue; got {fired_acks}"
        )

        # Tick 2 (T_issue+1): @update_ff applies the push; shift to slot[0].
        dut.sim_tick()
        # Pop hasn't fired yet (only fires at T_issue+2 with the +1 push).
        assert (
            4,
            7,
            1,
        ) not in fired_acks, (
            f"fu_early_complete must NOT fire at T_issue+1; got {fired_acks}"
        )

        # Tick 3 (T_issue+2): pop fires fu_early_complete(4, 7, 1)
        # (D4 3-tuple carries the producing load's seqnum).
        dut.sim_tick()
        assert (4, 7, 1) in fired_acks, (
            f"L1 shift register pop must fire fu_early_complete(4, 7, 1) "
            f"by T_issue + 2; got {fired_acks}"
        )

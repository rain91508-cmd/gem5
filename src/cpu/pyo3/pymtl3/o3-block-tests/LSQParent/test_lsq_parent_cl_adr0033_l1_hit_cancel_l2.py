"""ADR 0033 §12 Q2: L1 hit cancels L2 speculation.

When DTLBProbeCL's VA probe returns l1_hit=True for a non-faulted LDA,
LSQParentCL must NOT push to L2 speculation shift register (no L2
speculation needed — load data returns from L1).

Tests cover:
  1. L1 hit → L2 shift register stays empty (no push).
  2. L1 miss → L2 shift register receives push (L2 speculation active).

L1 hit/miss is known at T_tlb (same cycle as PA return), and L2 push
also happens at T_tlb — so the cancellation is just gating the push
on `not l1_hit`. L1 NACK still fires regardless of L2 push decision
(L1 NACK must always fire on L1 miss, even if L2 speculation is active).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent
from o3.interfaces.types import FaultInfo


class TestLSQParentL1HitCancelsL2:
    """L1 hit in VA probe cancels L2 speculation push."""

    def test_l1_hit_does_not_push_to_l2_shift_register(self):
        """translate_result(l1_hit=True) → L2 shift register empty.

        L1 hit means load data returns from L1 — no L2 access needed.
        L2 speculation push is gated on `not l1_hit`.
        """
        dut = make_lsq_parent(cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()  # T_issue
        # L1 hit — no L2 push needed
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=True, l1_data=0xDEAD
        )
        dut.sim_tick()  # T_tlb + 1

        # L2 shift register should be empty (no push on L1 hit)
        for i, slot in enumerate(dut.lq_core.state_l2_spec_shift_reg):
            assert not slot["valid"], (
                f"L1 hit must NOT push to L2 shift register; "
                f"slot[{i}] is valid with cluster_id={slot['cluster_id']}"
            )

    def test_l1_miss_pushes_to_l2_shift_register(self):
        """translate_result(l1_hit=False) → L2 shift register receives push.

        L1 miss means load needs L2 access — L2 speculation is active.
        L2 shift register fires fu_early_complete at T_tlb + L2_LAT - ISS_LAT.
        """
        dut = make_lsq_parent(cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        # L1 miss — L2 push needed.  P1 class L (+1 cycle): the push is
        # applied in the child's @update_ff, so the entry reaches the
        # register one cycle after the request.
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=False, l1_data=0
        )
        dut.sim_tick()  # T_tlb: push_l2_spec buffered
        dut.sim_tick()  # T_tlb+1: @update_ff applies push; shift to slot[0]

        # Find the entry in L2 shift register
        found = False
        for i, slot in enumerate(dut.lq_core.state_l2_spec_shift_reg):
            if (
                slot["valid"]
                and slot["cluster_id"] == 4
                and slot["iq_local_id"] == 7
            ):
                found = True
                break
        assert found, (
            "L1 miss must push to L2 shift register (L2 speculation active); "
            "no matching entry found"
        )

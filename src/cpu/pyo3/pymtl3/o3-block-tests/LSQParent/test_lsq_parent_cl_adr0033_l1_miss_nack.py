"""ADR 0033 §12 Q15: VA probe L1 miss → fire fu_nack.

When DTLBProbeCL's VA probe returns l1_hit=False (L1 miss) for a
non-faulted LDA, LSQParentCL must fire fu_nack(cluster_id,
iq_local_id) to undo the speculative fu_early_complete issued earlier
by the L1 shift register. The consumer (IQ) re-issues after the cache
line is refilled.

Tests cover:
  1. translate_result with l1_hit=False fires fu_nack.
  2. translate_result with l1_hit=True does NOT fire fu_nack.
  3. Translation fault path does NOT fire fu_nack (fault path fires
     fu_real_complete immediately; no speculation to undo).

Note: l1_hit is the 4th positional arg of translate_result(tag, paddr,
fault, l1_hit, l1_data). Currently LSQParentCL drops l1_hit silently.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent
from o3.interfaces.types import FaultInfo


class TestLSQParentL1MissFiresNack:
    """L1 miss in VA probe → LSQParent fires fu_nack."""

    def test_l1_miss_fires_fu_nack(self):
        """translate_result(l1_hit=False) → fu_nack(cluster_id, iq_local_id).

        Flow: insert_load → execute_load (cluster_id=4, iq_local_id=7)
        → translate_result(l1_hit=False, fault=0) → fu_nack(4, 7) fires.
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=1, cfg_ISS_LAT=1)

        fired_nacks = []
        dut.fu_nack.method = lambda *a, **k: fired_nacks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()  # T_issue: L1 shift + DTLB req
        # T_tlb: DTLB returns PA, L1 miss
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=False, l1_data=0
        )
        fired_nacks.clear()
        dut.sim_tick()  # T_tlb+1: up_process handles translate_result

        assert (
            4,
            7,
        ) in fired_nacks, f"L1 miss (l1_hit=False) must fire fu_nack(4, 7); got {fired_nacks}"

    def test_l1_hit_does_not_fire_fu_nack(self):
        """translate_result(l1_hit=True) does NOT fire fu_nack.

        L1 hit means the speculative fu_early_complete was correct —
        no NACK needed (the load data returns from L1).
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=1, cfg_ISS_LAT=1)

        fired_nacks = []
        dut.fu_nack.method = lambda *a, **k: fired_nacks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        # L1 hit — no NACK should fire
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=True, l1_data=0xDEAD
        )
        fired_nacks.clear()
        dut.sim_tick()

        assert (
            4,
            7,
        ) not in fired_nacks, (
            f"L1 hit (l1_hit=True) must NOT fire fu_nack; got {fired_nacks}"
        )
        assert (
            len(fired_nacks) == 0
        ), f"No fu_nack should fire on L1 hit; got {fired_nacks}"

    def test_translation_fault_does_not_fire_fu_nack(self):
        """Translation fault path does NOT fire fu_nack.

        Fault path fires fu_real_complete immediately (Q13 fault completion);
        no speculation was issued that needs undoing.
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=1, cfg_ISS_LAT=1)

        fired_nacks = []
        dut.fu_nack.method = lambda *a, **k: fired_nacks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        # Fault path — no NACK
        dut.translate_result(
            tag=lq_idx, paddr=0x0, fault=FaultInfo(fault_valid=True, fault_code=42), l1_hit=False, l1_data=0
        )
        fired_nacks.clear()
        dut.sim_tick()

        assert (
            len(fired_nacks) == 0
        ), f"Translation fault must NOT fire fu_nack; got {fired_nacks}"

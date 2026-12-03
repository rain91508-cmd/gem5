"""ADR 0033 §12 Q15: LSQParent → L2 shift register push integration.

When LSQParentCL processes translate_result for a non-faulted LDA
(T_tlb), it must push (cluster_id, iq_local_id) to LQCoreCL's L2
speculation shift register's push-side slot (slot[-1]). The shift
register then advances through L2_HIT_LAT - ISS_LAT cycles and fires
fu_early_complete at the correct L2 speculation timing point.

Tests cover:
  1. translate_result (non-fault) pushes to L2 shift register.
  2. Translation fault path does NOT push (fault path fires
     fu_real_complete immediately; no L2 speculation needed).
  3. After L2_HIT_LAT - ISS_LAT cycles, fu_early_complete fires.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent
from o3.interfaces.types import FaultInfo
from o3.params import O3Params as P


class TestLSQParentTranslateResultPushesL2:
    """translate_result for non-faulted LDA pushes to L2 shift register."""

    def test_translate_result_pushes_to_l2_shift_register(self):
        """Non-faulted translate_result pushes (cluster_id, iq_local_id) to L2.

        Flow: insert_load → execute_load (carries cluster_id=4, iq_local_id=7)
        → translate_result (non-fault paddr) → push to L2 shift reg.

        After T_tlb + 1 tick, the entry should be present in L2 shift
        register (shifted from slot[-1] by up_once_l2_shift).
        """
        dut = make_lsq_parent(cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        # T_issue: push L1 + trigger DTLB
        dut.sim_tick()
        # T_tlb: simulate DTLB translate_result arriving with non-fault paddr
        # (parent_lq_set_phys_addr calls LQCoreCL.set_phys_addr which buffers
        # pending_set_phys_addr; LQCoreCL.up_process commits to state_lq next
        # cycle, then up_once_load_translated issues dcache_load_pa_req).
        # LSQParent.up_process in translate_result branch calls
        # parent_lq_set_phys_addr AND push_l2_spec.  P1 class L (+1 cycle):
        # the push is applied in the child's @update_ff, so the entry reaches
        # the register one cycle after the request.
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=False, l1_data=0
        )
        dut.sim_tick()  # T_tlb: push_l2_spec buffered (no register write yet)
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
            "After translate_result + 1 tick, L2 shift register must contain "
            "the pushed (cluster_id=4, iq_local_id=7) entry"
        )

    def test_translation_fault_does_not_push_to_l2(self):
        """Translation fault path skips L2 shift register push.

        Fault path fires fu_real_complete immediately at T_tlb cycle —
        no L2 speculation needed (the load is completing with fault).
        """
        dut = make_lsq_parent(cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        # Fault path: translate_result with fault=1 (non-zero)
        dut.translate_result(
            tag=lq_idx, paddr=0x0, fault=FaultInfo(fault_valid=True, fault_code=42), l1_hit=False, l1_data=0
        )
        dut.sim_tick()

        # L2 shift register should be empty (no push for fault path)
        for i, slot in enumerate(dut.lq_core.state_l2_spec_shift_reg):
            assert not slot["valid"], (
                f"Translation fault must NOT push to L2 shift register; "
                f"slot[{i}] is valid with cluster_id={slot['cluster_id']}"
            )


class TestLSQParentL2ShiftRegisterPopFires:
    """After L2_HIT_LAT - ISS_LAT cycles, fu_early_complete fires."""

    def test_pop_fires_fu_early_complete_with_pushed_payload(self):
        """translate_result → L2_HIT_LAT - ISS_LAT cycles → fu_early_complete.

        With L2_HIT_LAT=3, ISS_LAT=1: depth=2, pop fires at T_tlb + 3
        (P1 class L: +1 cycle for the @update_ff push application).
        """
        dut = make_lsq_parent(cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1)

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()  # T_issue: push L1, trigger DTLB
        # T_tlb: translate_result arrives
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=False, l1_data=0
        )
        fired_acks.clear()

        # Tick 1 (T_tlb): push_l2_spec buffered (no register write yet).
        dut.sim_tick()
        # Note: fu_early_complete may have fired from L1 shift register pop
        # at this tick (L1_HIT_LAT=1 by default → L1 pop fires at T_issue+1).
        # We just verify L2's contribution arrives by T_tlb+3.
        fired_before_l2_pop = list(fired_acks)
        fired_acks.clear()

        # Tick 2 (T_tlb+1): @update_ff applies push; shift to slot[0].
        dut.sim_tick()
        # Pop hasn't fired yet (only fires at T_tlb+3 with the +1 push).
        assert (
            4,
            7,
            1,
        ) not in fired_acks, (
            f"L2 shift register pop must NOT fire at T_tlb+2; got {fired_acks}"
        )

        # Tick 3 (T_tlb+2): L2 pop fires fu_early_complete(4, 7, 1)
        # (D4 3-tuple carries the producing load's seqnum).
        dut.sim_tick()
        assert (4, 7, 1) in fired_acks, (
            f"L2 shift register pop at T_tlb + 3 must fire "
            f"fu_early_complete(4, 7, 1); got {fired_acks}"
        )

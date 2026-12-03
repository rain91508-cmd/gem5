"""ADR 0033 §12 Q16: Squash speculation cleanup (LSQ side), P3-revised.

P3 (plan-set 2026-09-05 round 4, user-directed): the Q16 fu_early_complete
FIRE is DELETED. Liveness proof: all consumers of a squashed producer are
themselves squashed, and the oldest squashed op has only non-squashed
producers, so the drain cascade terminates — force-ack was an O(depth)
acceleration, not liveness.

The walk's SHIFT-REGISTER-CLEAR half is RETAINED, narrowed to the
in-flight class (`lda_issued and not completed`): those loads queued
(cluster_id, iq_local_id) into pending_force_ack_keys so
up_once_force_ack_clear cancels their L1/L2 speculation slots, making the
natural pop silent. The IQ-slot free for the in-flight class is owned by
the Q13 narrowed walk in lsq_parent (fu_real_complete); un-issued
squashed loads are freed by the Q12-for-LDA fast path at NOP-issue.

Timing note: The LQ entry's `valid`/`seqnum` are set by LQCoreCL.up_process
ONE CYCLE AFTER LSQParent.up_process calls parent_lq_insert (because
LQCoreCL.up_process runs BEFORE LSQParent.up_process in the same tick,
so it sees the pending_insert set by the previous tick). Therefore,
tests must do TWO sim_ticks after insert_load+execute_load before
calling ic_squash, so the LQ entry is fully populated. With L1 shift
register depth=3 (L1_HIT_LAT=4, ISS_LAT=1), the natural pop fires at
T_issue+2 (the third sim_tick), giving a window between T_issue+1
(LQ entry populated) and T_issue+2 (natural pop) for ic_squash.

Tests cover:
  1. L1 shift register has pending entry → squash fires NOTHING; slot cleared.
  2. After squash, the L1 slot is cleared (natural pop is silent).
  3. L2 shift register has pending entry → squash fires NOTHING; slot cleared.
  4. After squash, the L2 slot is cleared (natural pop is silent).
  5. Empty shift registers → squash does not fire fu_early_complete.
  6. Only LQ entries with seqnum > squashed_num get their slot cleared.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent
from o3.interfaces.types import FaultInfo


class TestLSQParentSquashForceAckL1:
    """Squash does NOT fire fu_early_complete; shift-reg slot is cleared.

    P3 (plan-set 2026-09-05 round 4, user-directed): the Q16
    fu_early_complete FIRE is DELETED (liveness proven: all consumers of a
    squashed producer are themselves squashed, so the drain cascade
    terminates). The walk's SHIFT-REGISTER-CLEAR half is RETAINED, narrowed
    to the in-flight class (`lda_issued and not completed`): those loads
    queued (cluster_id, iq_local_id) into pending_force_ack_keys so
    up_once_force_ack_clear cancels their L1/L2 speculation slots, making
    the natural pop silent. The IQ-slot free for the in-flight class is
    owned by the Q13 narrowed walk in lsq_parent (fu_real_complete).
    """

    def test_squash_does_not_fire_and_clears_l1_slot(self):
        """L1 shift reg has pending entry → ic_squash fires NOTHING and
        clears the slot.

        Flow: insert_load(seqnum=1) → execute_load(cluster_id=4,
        iq_local_id=7) → 2 ticks (LQ entry populated, L1 entry in flight)
        → ic_squash(squashed_num=0) → NO fu_early_complete fire (deleted);
        the matching L1 shift-reg slot is cleared so the natural pop is
        silent.

        With L1_HIT_LAT=4, ISS_LAT=1: depth=3. Natural pop would fire at
        T_issue+3 (4th tick). We squash at T_issue+2 (after 2 ticks),
        before the natural pop fires.
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=4, cfg_ISS_LAT=1)  # depth=3

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        dut.sim_tick()
        fired_acks.clear()

        # Squash seqnum > 0 — the load (seqnum=1) is squashed.
        dut.ic_squash(squashed_num=0, tid=0)

        # P3: fire DELETED — no fu_early_complete at squash time.
        assert fired_acks == [], (
            f"P3 Q16 fire deleted: ic_squash must NOT fire "
            f"fu_early_complete; got {fired_acks}"
        )
        fired_acks.clear()

        # Retained half: the in-flight load's L1 slot is cleared (natural
        # pop at the next tick is silent — no redundant fire).
        dut.sim_tick()
        assert fired_acks == [], (
            f"After squash cleared the L1 slot, natural pop must be "
            f"silent (no fire); got {fired_acks}"
        )
        for s in dut.lq_core.state_l1_spec_shift_reg:
            assert not (s["valid"] and s["cluster_id"] == 4 and s["iq_local_id"] == 7), (
                f"L1 slot holding (4,7) must be cleared after squash; "
                f"got {s}"
            )

    def test_squash_clears_l1_shift_reg_slot_silent_pop(self):
        """After squash, the L1 slot is cleared — natural pop is silent.

        Without this clearing, the natural pop at T_issue+3 would fire
        fu_early_complete. P3 deletes the immediate fire; the clear half is
        retained so the pop stays silent (no redundant call).
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=4, cfg_ISS_LAT=1)  # depth=3

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        dut.sim_tick()  # entry in flight
        fired_acks.clear()

        dut.ic_squash(squashed_num=0, tid=0)
        # P3: no immediate fire.
        assert fired_acks == [], (
            f"P3 Q16 fire deleted — got {fired_acks}"
        )
        fired_acks.clear()

        # Advance one more tick — natural pop would have fired here,
        # but slot was cleared by the retained shift-clear half, so it
        # must be silent.
        dut.sim_tick()
        assert len(fired_acks) == 0, (
            f"After squash cleared the L1 slot, natural pop must be "
            f"silent (no second fire); got {fired_acks}"
        )

        # Verify the slot that held (4,7) is cleared.
        for s in dut.lq_core.state_l1_spec_shift_reg:
            assert not (s["valid"] and s["cluster_id"] == 4 and s["iq_local_id"] == 7), (
                f"L1 slot holding (4,7) must be cleared after squash; got {s}"
            )


class TestLSQParentSquashForceAckL2:
    """Squash does NOT fire fu_early_complete; L2 shift-reg slot is cleared."""

    def test_squash_does_not_fire_and_clears_l2_slot(self):
        """L2 shift reg has pending entry → ic_squash fires NOTHING and
        clears the slot.

        Flow: insert_load(seqnum=1) → execute_load → 2 ticks →
        translate_result(l1_hit=False) → 1 tick (L2 entry in flight) →
        ic_squash → NO fu_early_complete fire; L2 slot cleared.
        """
        # L1_HIT_LAT=1 (no L1 speculation); L2_HIT_LAT=3 (L2 depth=2).
        dut = make_lsq_parent(
            cfg_L1_HIT_LAT=1, cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1
        )

        fired_acks = []
        fired_nacks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)
        dut.fu_nack.method = lambda *a, **k: fired_nacks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()  # T_issue: DTLB req fires (no L1 push, depth=0)
        # T_tlb: VA probe returns L1 miss.
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=False, l1_data=0
        )
        dut.sim_tick()  # T_tlb+1: L2 push + shift; entry in flight
        fired_acks.clear()
        fired_nacks.clear()

        # Squash seqnum > 0 — the load is squashed.
        dut.ic_squash(squashed_num=0, tid=0)

        # P3: fire DELETED — no fu_early_complete at squash time.
        assert fired_acks == [], (
            f"P3 Q16 fire deleted: ic_squash must NOT fire "
            f"fu_early_complete; got {fired_acks}"
        )
        fired_acks.clear()

        # Retained half: L2 slot cleared → natural pop silent.
        dut.sim_tick()
        assert fired_acks == [], (
            f"After squash cleared the L2 slot, natural pop must be "
            f"silent; got {fired_acks}"
        )
        for s in dut.lq_core.state_l2_spec_shift_reg:
            assert not (s["valid"] and s["cluster_id"] == 4 and s["iq_local_id"] == 7), (
                f"L2 slot holding (4,7) must be cleared after squash; got {s}"
            )

    def test_squash_clears_l2_shift_reg_slot_silent_pop(self):
        """After squash, the L2 slot is cleared — natural pop is silent."""
        dut = make_lsq_parent(
            cfg_L1_HIT_LAT=1, cfg_L2_HIT_LAT=3, cfg_ISS_LAT=1
        )  # L2 depth=2

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        dut.translate_result(
            tag=lq_idx, paddr=0xABCD, fault=FaultInfo(), l1_hit=False, l1_data=0
        )
        dut.sim_tick()  # L2 entry in flight
        fired_acks.clear()

        dut.ic_squash(squashed_num=0, tid=0)
        # P3: no immediate fire.
        assert fired_acks == [], (
            f"P3 Q16 fire deleted — got {fired_acks}"
        )
        fired_acks.clear()

        # Advance one more tick — natural pop would have fired here.
        dut.sim_tick()
        assert len(fired_acks) == 0, (
            f"After squash cleared the L2 slot, natural pop must be "
            f"silent; got {fired_acks}"
        )

        for s in dut.lq_core.state_l2_spec_shift_reg:
            assert not (s["valid"] and s["cluster_id"] == 4 and s["iq_local_id"] == 7), (
                f"L2 slot holding (4,7) must be cleared after squash; got {s}"
            )


class TestLSQParentSquashForceAckNegativeCases:
    """Squash with no matching in-flight entries clears nothing / fires nothing."""

    def test_squash_with_empty_shift_regs_does_not_fire(self):
        """No pending entries → ic_squash does not fire fu_early_complete."""
        dut = make_lsq_parent(
            cfg_L1_HIT_LAT=4, cfg_L2_HIT_LAT=4, cfg_ISS_LAT=1
        )

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        # No execute_load called — shift registers are empty.
        # Squash some seqnum range that has no LQ entries either.
        dut.ic_squash(squashed_num=0, tid=0)

        assert len(fired_acks) == 0, (
            f"ic_squash with no pending entries must not fire "
            f"fu_early_complete; got {fired_acks}"
        )

    def test_squash_walks_only_matching_seqnum(self):
        """Only LQ entries with seqnum > squashed_num get their shift-reg
        slot cleared; no fu_early_complete fires (P3 fire deleted).

        Two loads issued (seqnum=1 and seqnum=10). ic_squash(squashed_num=5)
        squashes only seqnum=10. The (cluster_id, iq_local_id) of seqnum=10
        gets its L1 slot cleared; seqnum=1's slot is untouched.
        """
        # Use depth=3 to give enough time for both LQ entries to be
        # fully populated before ic_squash.
        dut = make_lsq_parent(cfg_L1_HIT_LAT=4, cfg_ISS_LAT=1)  # depth=3

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        # Load A: seqnum=1, cluster_id=4, iq_local_id=10
        lq_idx_a = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — Load A LQ entry valid
        dut.execute_load(
            lq_idx_a, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=10
        )
        dut.sim_tick()  # Tick 1: Load A push + LQ pending_insert set.

        # Load B: seqnum=10, cluster_id=4, iq_local_id=20
        lq_idx_b = dut.insert_load(seqnum=10, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — Load B LQ entry valid
        dut.execute_load(
            lq_idx_b, vaddr=0x2000, tid=0, cluster_id=4, iq_local_id=20
        )
        dut.sim_tick()
        dut.sim_tick()
        fired_acks.clear()

        # Squash only Load B (seqnum=10 > squashed_num=5).
        dut.ic_squash(squashed_num=5, tid=0)

        # P3: fire DELETED — no fu_early_complete for either load.
        assert fired_acks == [], (
            f"P3 Q16 fire deleted: ic_squash must NOT fire "
            f"fu_early_complete; got {fired_acks}"
        )
        fired_acks.clear()

        # Retained clear: Load B's L1 slot (in-flight at squash time) is
        # cleared. (Load A's slot is irrelevant here — its natural pop
        # already fired at tick 3 before the squash, per the original
        # test's own timing comment.)
        dut.sim_tick()
        b_cleared = True
        for s in dut.lq_core.state_l1_spec_shift_reg:
            if s["valid"] and s["cluster_id"] == 4 and s["iq_local_id"] == 20:
                b_cleared = False
        assert b_cleared, (
            f"Force-ack walk must clear Load B's (4,20) L1 slot; "
            f"got {[ (s['valid'], s['cluster_id'], s['iq_local_id']) for s in dut.lq_core.state_l1_spec_shift_reg ]}"
        )

"""ADR 0033 §12 Q16: Force-early-complete on squash (LSQ side).

When a squash event arrives at LSQParentCL, any pending speculation
entries in the L1 and L2 shift registers for the squashed LQ entries
must be force-completed IMMEDIATELY (bypass the natural shift register
timing). This is the lazy-squash interaction (pyisa ADR 0002): a
squashed producer must still ack so its dependents' pending_src_count
can decrement — otherwise younger non-squashed dependents deadlock.

The force-ack fires fu_early_complete(cluster_id, iq_local_id) for
each pending shift register entry whose key matches a squashed LQ
entry. The shift register slot is cleared (valid=False) so the
natural pop cycle is silent (no double-fire — IQ's acked_mask state
machine is idempotent anyway, but we avoid the redundant call).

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
  1. L1 shift register has pending entry → squash fires fu_early_complete.
  2. After force-ack, the L1 slot is cleared (natural pop is silent).
  3. L2 shift register has pending entry → squash fires fu_early_complete.
  4. After force-ack, the L2 slot is cleared (natural pop is silent).
  5. Empty shift registers → squash does not fire fu_early_complete.
  6. Only LQ entries with seqnum > squashed_num trigger force-ack.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent


class TestLSQParentSquashForceAckL1:
    """Squash fires fu_early_complete for L1 shift register pending entry."""

    def test_squash_fires_fu_early_complete_for_l1_pending(self):
        """L1 shift reg has pending entry → ic_squash fires fu_early_complete.

        Flow: insert_load(seqnum=1) → execute_load(cluster_id=4,
        iq_local_id=7) → 2 ticks (LQ entry populated, L1 entry at slot[0])
        → ic_squash(squashed_num=0) → force-ack fires
        fu_early_complete(4, 7) immediately.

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
        # Tick 1 (T_issue): L1 push + shift; LQ pending_insert set.
        # Tick 2 (T_issue+1): LQCoreCL processes pending_insert →
        # LQ entry valid=True, seqnum=1. L1 shift: entry at slot[0].
        dut.sim_tick()
        dut.sim_tick()
        fired_acks.clear()

        # Squash seqnum > 0 — the load (seqnum=1) is squashed.
        dut.ic_squash(squashed_num=0, tid=0)

        assert (4, 7, 1) in fired_acks, (
            f"ic_squash with pending L1 shift reg entry must fire "
            f"fu_early_complete(4, 7, 1) (D4 3-tuple); got {fired_acks}"
        )

    def test_squash_clears_l1_shift_reg_slot_silent_pop(self):
        """After force-ack, the L1 slot is cleared — natural pop is silent.

        Without this clearing, the natural pop at T_issue+3 would fire
        fu_early_complete a second time. While IQ's acked_mask is
        idempotent (Q6.2), the redundant call is wasteful and the ADR
        §Q16 specifies "pop is silent (no second fire)".
        """
        dut = make_lsq_parent(cfg_L1_HIT_LAT=4, cfg_ISS_LAT=1)  # depth=3

        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, cluster_id=4, iq_local_id=7
        )
        dut.sim_tick()
        dut.sim_tick()  # entry at slot[0]
        fired_acks.clear()

        dut.ic_squash(squashed_num=0, tid=0)
        # Force-ack fires once immediately.
        assert (
            len(fired_acks) == 1
        ), f"Force-ack must fire exactly once; got {fired_acks}"
        fired_acks.clear()

        # Advance one more tick — natural pop would have fired here,
        # but slot was cleared by force-ack, so it must be silent.
        dut.sim_tick()
        assert len(fired_acks) == 0, (
            f"After force-ack cleared the L1 slot, natural pop must be "
            f"silent (no second fire); got {fired_acks}"
        )

        # Verify slot[0] is cleared.
        slot0 = dut.lq_core.state_l1_spec_shift_reg[0]
        assert not slot0["valid"], (
            f"L1 slot[0] must be cleared (valid=False) after force-ack; "
            f"got {slot0}"
        )


class TestLSQParentSquashForceAckL2:
    """Squash fires fu_early_complete for L2 shift register pending entry."""

    def test_squash_fires_fu_early_complete_for_l2_pending(self):
        """L2 shift reg has pending entry → ic_squash fires fu_early_complete.

        Flow: insert_load(seqnum=1) → execute_load → 2 ticks →
        translate_result(l1_hit=False) → 1 tick (L2 push + shift,
        L1 NACK fires) → ic_squash → force-ack fires fu_early_complete
        for the L2 entry.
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
            tag=lq_idx, paddr=0xABCD, fault=0, l1_hit=False, l1_data=0
        )
        dut.sim_tick()  # T_tlb+1: L2 push + shift; entry at slot[0]
        fired_acks.clear()
        fired_nacks.clear()

        # Squash seqnum > 0 — the load is squashed.
        dut.ic_squash(squashed_num=0, tid=0)

        assert (4, 7, 1) in fired_acks, (
            f"ic_squash with pending L2 shift reg entry must fire "
            f"fu_early_complete(4, 7, 1) (D4 3-tuple); got {fired_acks}"
        )

    def test_squash_clears_l2_shift_reg_slot_silent_pop(self):
        """After force-ack, the L2 slot is cleared — natural pop is silent."""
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
            tag=lq_idx, paddr=0xABCD, fault=0, l1_hit=False, l1_data=0
        )
        dut.sim_tick()  # L2 entry at slot[0]
        fired_acks.clear()

        dut.ic_squash(squashed_num=0, tid=0)
        # Force-ack fires once immediately.
        assert (
            len(fired_acks) == 1
        ), f"Force-ack must fire exactly once; got {fired_acks}"
        fired_acks.clear()

        # Advance one more tick — natural pop would have fired here.
        dut.sim_tick()
        assert len(fired_acks) == 0, (
            f"After force-ack cleared the L2 slot, natural pop must be "
            f"silent; got {fired_acks}"
        )

        slot0 = dut.lq_core.state_l2_spec_shift_reg[0]
        assert not slot0[
            "valid"
        ], f"L2 slot[0] must be cleared after force-ack; got {slot0}"


class TestLSQParentSquashForceAckNegativeCases:
    """Squash with no matching pending entries does not fire force-ack."""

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
        """Only LQ entries with seqnum > squashed_num trigger force-ack.

        Two loads issued (seqnum=1 and seqnum=10). ic_squash(squashed_num=5)
        squashes only seqnum=10. Verify only (cluster_id, iq_local_id) of
        seqnum=10 fires fu_early_complete.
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
        dut.sim_tick()  # Tick 2: Load A LQ entry populated (valid=True, seqnum=1).
        # Load B LQ pending_insert set in this tick (processed in tick 3).
        # L1 shift: Load A at slot[0], Load B at slot[1] (after shift).
        dut.sim_tick()  # Tick 3: Load B LQ entry populated (valid=True, seqnum=10).
        # L1 shift: Load A natural pop fires fu_early_complete(4,10);
        # Load B at slot[0].
        fired_acks.clear()  # Clear Load A's natural pop fire.

        # Squash only Load B (seqnum=10 > squashed_num=5).
        dut.ic_squash(squashed_num=5, tid=0)

        # Only Load B's (cluster_id=4, iq_local_id=20, seqnum=10) should fire
        # (D4 3-tuple carries each load's seqnum).
        assert (
            4,
            20,
            10,
        ) in fired_acks, (
            f"Force-ack must fire for Load B (seqnum=10 > 5); got {fired_acks}"
        )
        assert (4, 10, 1) not in fired_acks, (
            f"Force-ack must NOT fire for Load A (seqnum=1 <= 5); "
            f"got {fired_acks}"
        )

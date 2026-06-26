"""FreeListCL unit tests.

Spec reference: FreeList_Block_Spec.md Sections 1-8.

Test classes:
  - TestConstructionAndReset: verify per-class FIFO initialization,
    tail=NumPhysRegs[c] reset value, save_done/ckpt_valid reset state
  - TestAllocation: single/multi-slot alloc, per-class isolation, empty handling
  - TestReclamation: single/multi-slot free, FIFO ordering
  - TestAllocFreeSameCycle: alloc sees pre-free state (no bypass)
  - TestCapacitySignals: fl_alloc_empty correctness
  - TestCheckpointSave: save captures head/tail/count per class,
    fl_ckpt_save_done 1-cycle pulse, ckpt_valid[slot] occupancy flag
  - TestCheckpointRestore: restore returns to saved state, 1-cycle latency
  - TestSameCycleMultiAlloc: multiple allocs in one cycle, in-order
    processing, oversized-depth circular buffer mechanics + wrap-around
"""

from .conftest import (
    make_free_list,
    make_alloc_req,
    make_free_req,
    make_ckpt_save_req,
    make_ckpt_restore_req,
    make_phys_reg,
)


class TestConstructionAndReset:
    """Spec Section 4.5: Reset and Initialization."""

    def test_reset_loads_all_phys_regs(self):
        """On reset, each per-class FIFO is loaded with all physical
        registers of that class in ascending index order (Spec 4.5)."""
        fl = make_free_list()
        # Class 0 (Int): 16 regs, indices 0..15
        assert fl.get_count(0) == 16
        for i in range(16):
            reg = fl.get_free_list_entry(0, i)
            assert reg.reg_class == 0
            assert reg.index == i
        # Class 5 (Mat): 2 regs
        assert fl.get_count(5) == 2
        # Class 6 (CC): 0 regs
        assert fl.get_count(6) == 0

    def test_reset_head_tail(self):
        """head=0 (consumed), tail=NumPhysRegs[c] on reset (Spec 4.5 item 2).

        tail[c] = NumPhysRegs[c] (Known Gap #20 resolution): the per-class
        FIFO is loaded with registers 0..NumPhysRegs[c]-1 using the
        write-then-advance convention, so after loading the tail points at
        the next free slot (index NumPhysRegs[c]). This is a valid index
        because the FIFO is oversized to NumPhysRegs[c] +
        MaxPushesBetweenCheckpoints (Spec 3.1).
        """
        fl = make_free_list()
        # NumPhysRegs[c] per class (matches make_free_list defaults)
        expected_tail = [16, 16, 8, 8, 4, 2, 0]
        for c in range(7):
            assert fl.get_head(c) == 0  # consumed[c] = 0 by default
            assert fl.get_tail(c) == expected_tail[c]  # Spec 4.5 item 2

    def test_reset_count_matches_phys_regs(self):
        """count[c] = NumPhysRegs[c] on reset (Spec 4.5)."""
        fl = make_free_list()
        expected = [16, 16, 8, 8, 4, 2, 0]
        for c in range(7):
            assert fl.get_count(c) == expected[c]

    def test_restore_done_false_after_reset(self):
        """restore_done should be False after reset."""
        fl = make_free_list()
        assert not fl.is_restore_done()

    def test_save_done_and_ckpt_valid_false_after_reset(self):
        """save_done and ckpt_valid[slot] are False after reset (Spec 4.5).

        Spec Section 4.5 item 3: all checkpoint storage is invalidated on
        reset (ckpt_valid[slot] = 0 for all slots). Spec Section 2.4 +
        5.3a: fl_ckpt_save_done is a 1-cycle pulse and is deasserted on
        reset.
        """
        fl = make_free_list()
        assert not fl.is_save_done()
        for slot in range(8):  # default cfg_num_checkpoints = 8
            assert not fl.is_ckpt_valid(slot)


class TestAllocation:
    """Spec Section 4.1: Allocation (getReg)."""

    def test_single_alloc(self):
        """Single allocation returns the first free register (Spec 4.1)."""
        fl = make_free_list()
        req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        resp = fl.alloc_req(req)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].reg_class == 0
        assert resp.fl_alloc_resp_phys_reg[0].index == 0
        fl.sim_tick()
        assert fl.get_count(0) == 15

    def test_multi_slot_alloc_same_class(self):
        """Multiple slots allocating from same class get consecutive regs."""
        fl = make_free_list()
        req = make_alloc_req(
            [True, True, True] + [False] * 13,
            [0, 0, 0] + [0] * 13,
        )
        resp = fl.alloc_req(req)
        for i in range(3):
            assert resp.fl_alloc_resp_valid[i]
            assert resp.fl_alloc_resp_phys_reg[i].index == i
        fl.sim_tick()
        assert fl.get_count(0) == 13

    def test_per_class_isolation(self):
        """Allocations from different classes are independent (Spec 8.1)."""
        fl = make_free_list()
        req = make_alloc_req(
            [True, True] + [False] * 14,
            [0, 1] + [0] * 14,  # class 0 and class 1
        )
        resp = fl.alloc_req(req)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].reg_class == 0
        assert resp.fl_alloc_resp_valid[1]
        assert resp.fl_alloc_resp_phys_reg[1].reg_class == 1
        fl.sim_tick()
        assert fl.get_count(0) == 15
        assert fl.get_count(1) == 15

    def test_alloc_from_empty_class(self):
        """Allocating from empty class (CC with 0 regs) fails gracefully."""
        fl = make_free_list()
        req = make_alloc_req([True] + [False] * 15, [6] + [0] * 15)
        resp = fl.alloc_req(req)
        assert not resp.fl_alloc_resp_valid[0]

    def test_alloc_advances_head(self):
        """After alloc, head pointer advances (Spec 4.1)."""
        fl = make_free_list()
        req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        fl.alloc_req(req)
        fl.sim_tick()
        assert fl.get_head(0) == 1
        # Second alloc
        req2 = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        resp = fl.alloc_req(req2)
        assert resp.fl_alloc_resp_phys_reg[0].index == 1
        fl.sim_tick()
        assert fl.get_head(0) == 2


class TestReclamation:
    """Spec Section 4.2: Reclamation (addReg)."""

    def test_single_free(self):
        """Freeing a register adds it to the class FIFO (Spec 4.2)."""
        fl = make_free_list()
        # First alloc to reduce count
        req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        fl.alloc_req(req)
        fl.sim_tick()
        assert fl.get_count(0) == 15
        # Free a register
        reg = make_phys_reg(0, 99)
        free_req = make_free_req([True] + [False] * 15, [reg] + [None] * 15)
        fl.free_req(free_req)
        fl.sim_tick()
        assert fl.get_count(0) == 16

    def test_free_then_alloc_fifo_order(self):
        """Freed registers are allocated in FIFO order (Spec 8.3)."""
        fl = make_free_list()
        # Alloc all Int regs
        for _ in range(16):
            req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
            fl.alloc_req(req)
            fl.sim_tick()
        assert fl.get_count(0) == 0
        # Free two regs
        reg1 = make_phys_reg(0, 100)
        reg2 = make_phys_reg(0, 101)
        free_req = make_free_req(
            [True, True] + [False] * 14, [reg1, reg2] + [None] * 14
        )
        fl.free_req(free_req)
        fl.sim_tick()
        # Alloc should get reg1 first (FIFO order)
        req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        resp = fl.alloc_req(req)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].index == 100
        fl.sim_tick()
        # Next alloc should get reg2
        req2 = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        resp2 = fl.alloc_req(req2)
        assert resp2.fl_alloc_resp_phys_reg[0].index == 101

    def test_free_cc_class_is_noop(self):
        """Freeing to CC class (0 regs) is a no-op (Spec 8.1)."""
        fl = make_free_list()
        reg = make_phys_reg(6, 0)
        free_req = make_free_req([True] + [False] * 15, [reg] + [None] * 15)
        fl.free_req(free_req)
        fl.sim_tick()
        assert fl.get_count(6) == 0


class TestAllocFreeSameCycle:
    """Spec Section 5.2: alloc sees pre-free state (no combinational bypass)."""

    def test_alloc_does_not_see_same_cycle_free(self):
        """If alloc and free occur in the same cycle, alloc response
        reflects state before free (Spec 5.2)."""
        fl = make_free_list()
        # Drain all Int regs
        for _ in range(16):
            req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
            fl.alloc_req(req)
            fl.sim_tick()
        assert fl.get_count(0) == 0
        # Same cycle: alloc (fails) + free
        alloc_req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        resp = fl.alloc_req(alloc_req)
        assert not resp.fl_alloc_resp_valid[0]  # alloc fails (empty before free)
        reg = make_phys_reg(0, 50)
        free_req = make_free_req([True] + [False] * 15, [reg] + [None] * 15)
        fl.free_req(free_req)
        fl.sim_tick()
        # Next cycle: alloc succeeds (free from previous cycle is now visible)
        req2 = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        resp2 = fl.alloc_req(req2)
        assert resp2.fl_alloc_resp_valid[0]


class TestCapacitySignals:
    """Spec Section 2.2: fl_alloc_empty correctness."""

    def test_empty_flag_when_class_empty(self):
        """fl_alloc_empty[c] is True when class c has no free regs."""
        fl = make_free_list()
        # CC class is always empty
        req = make_alloc_req([True] + [False] * 15, [6] + [0] * 15)
        resp = fl.alloc_req(req)
        assert resp.fl_alloc_empty[6]  # CC is empty

    def test_empty_flag_false_when_class_has_regs(self):
        """fl_alloc_empty[c] is False when class c has free regs."""
        fl = make_free_list()
        req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        resp = fl.alloc_req(req)
        assert not resp.fl_alloc_empty[0]  # Int has regs

    def test_empty_flag_after_draining_class(self):
        """fl_alloc_empty becomes True after draining all regs of a class."""
        fl = make_free_list()
        # Drain all Mat regs (only 2) — after alloc, class is empty
        req = make_alloc_req(
            [True, True] + [False] * 14, [5, 5] + [0] * 14
        )
        resp = fl.alloc_req(req)
        assert resp.fl_alloc_empty[5]  # Mat is empty after allocating all 2
        fl.sim_tick()
        assert fl.get_count(5) == 0
        # Subsequent alloc from empty class also shows empty
        req2 = make_alloc_req([True] + [False] * 15, [5] + [0] * 15)
        resp2 = fl.alloc_req(req2)
        assert resp2.fl_alloc_empty[5]  # Mat is still empty


class TestCheckpointSave:
    """Spec Section 4.3: Checkpoint Save."""

    def test_save_captures_state(self):
        """Checkpoint save captures head, tail, count per class (Spec 4.3)."""
        fl = make_free_list()
        # Alloc some regs to change state
        req = make_alloc_req(
            [True, True, True] + [False] * 13, [0, 0, 0] + [0] * 13
        )
        fl.alloc_req(req)
        fl.sim_tick()
        assert fl.get_count(0) == 13
        assert fl.get_head(0) == 3
        # Save checkpoint
        save_req = make_ckpt_save_req(0)
        fl.checkpoint_save(save_req)
        fl.sim_tick()
        # Alloc more to change state
        req2 = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        fl.alloc_req(req2)
        fl.sim_tick()
        assert fl.get_count(0) == 12
        assert fl.get_head(0) == 4
        # Restore should bring back the saved state
        restore_req = make_ckpt_restore_req(0)
        fl.checkpoint_restore(restore_req)
        fl.sim_tick()
        assert fl.is_restore_done()
        assert fl.get_count(0) == 13
        assert fl.get_head(0) == 3

    def test_save_done_one_cycle_pulse(self):
        """fl_ckpt_save_done is a one-cycle pulse (Spec 2.4, 5.3a, ADR 0003).

        Save is a registered 1-cycle operation; fl_ckpt_save_done is
        asserted one cycle after the save request and deasserted the
        cycle after that. Symmetric with test_restore_done_one_cycle_pulse.
        """
        fl = make_free_list()
        save_req = make_ckpt_save_req(0)
        assert not fl.is_save_done()  # not done before request
        fl.checkpoint_save(save_req)
        assert not fl.is_save_done()  # not done same cycle (registered)
        fl.sim_tick()
        assert fl.is_save_done()  # done one cycle after request
        fl.sim_tick()
        assert not fl.is_save_done()  # pulse cleared next cycle

    def test_ckpt_valid_set_after_save(self):
        """ckpt_valid[slot] is set after a save and unset for other slots
        (Spec 3.2, 4.3, 4.5 item 3).

        ckpt_valid[slot] is the per-slot occupancy flag: cleared on reset,
        set when a save captures state into the slot.
        """
        fl = make_free_list()
        # All slots invalid after reset
        assert not fl.is_ckpt_valid(0)
        assert not fl.is_ckpt_valid(1)
        assert not fl.is_ckpt_valid(2)
        # Save into slot 2
        save_req = make_ckpt_save_req(2)
        fl.checkpoint_save(save_req)
        fl.sim_tick()
        # Slot 2 now valid; others still invalid
        assert fl.is_ckpt_valid(2)
        assert not fl.is_ckpt_valid(0)
        assert not fl.is_ckpt_valid(1)
        # Save into a different slot (1) -- slot 2 stays valid
        save_req2 = make_ckpt_save_req(1)
        fl.checkpoint_save(save_req2)
        fl.sim_tick()
        assert fl.is_ckpt_valid(1)
        assert fl.is_ckpt_valid(2)  # still valid (saves don't invalidate)
        assert not fl.is_ckpt_valid(0)

    def test_save_done_deasserts_when_no_save(self):
        """fl_ckpt_save_done deasserts on cycles with no save request
        (Spec 5.3a) -- the 1-cycle pulse does not latch.
        """
        fl = make_free_list()
        # Issue a save
        fl.checkpoint_save(make_ckpt_save_req(0))
        fl.sim_tick()
        assert fl.is_save_done()
        # Idle cycle (no save request) -- pulse deasserts
        fl.sim_tick()
        assert not fl.is_save_done()
        # Another idle cycle -- still deasserted
        fl.sim_tick()
        assert not fl.is_save_done()


class TestCheckpointRestore:
    """Spec Section 4.4: Checkpoint Restore."""

    def test_restore_done_one_cycle_pulse(self):
        """fl_ckpt_restore_done is a one-cycle pulse (Spec 4.4)."""
        fl = make_free_list()
        save_req = make_ckpt_save_req(0)
        fl.checkpoint_save(save_req)
        fl.sim_tick()
        restore_req = make_ckpt_restore_req(0)
        fl.checkpoint_restore(restore_req)
        assert not fl.is_restore_done()  # Not done yet (same cycle)
        fl.sim_tick()
        assert fl.is_restore_done()  # Done one cycle after request
        fl.sim_tick()
        assert not fl.is_restore_done()  # Pulse cleared next cycle

    def test_restore_idempotent(self):
        """Restoring the same checkpoint multiple times gives same state."""
        fl = make_free_list()
        save_req = make_ckpt_save_req(1)
        fl.checkpoint_save(save_req)
        fl.sim_tick()
        # Change state
        req = make_alloc_req([True] + [False] * 15, [0] + [0] * 15)
        fl.alloc_req(req)
        fl.sim_tick()
        # First restore
        fl.checkpoint_restore(make_ckpt_restore_req(1))
        fl.sim_tick()
        count1 = fl.get_count(0)
        # Change state again
        fl.alloc_req(req)
        fl.sim_tick()
        # Second restore
        fl.checkpoint_restore(make_ckpt_restore_req(1))
        fl.sim_tick()
        count2 = fl.get_count(0)
        assert count1 == count2


class TestSameCycleMultiAlloc:
    """Spec Section 4.1: Slots processed in order."""

    def test_multiple_allocs_in_order(self):
        """Multiple allocs in one cycle are processed in slot order (Spec 4.1)."""
        fl = make_free_list()
        # Alloc 4 Int regs in one call
        req = make_alloc_req(
            [True, True, True, True] + [False] * 12,
            [0, 0, 0, 0] + [0] * 12,
        )
        resp = fl.alloc_req(req)
        for i in range(4):
            assert resp.fl_alloc_resp_valid[i]
            assert resp.fl_alloc_resp_phys_reg[i].index == i
        fl.sim_tick()
        assert fl.get_count(0) == 12
        assert fl.get_head(0) == 4

    def test_mixed_class_multi_alloc(self):
        """Mixed-class allocs in one cycle allocate from correct classes."""
        fl = make_free_list()
        req = make_alloc_req(
            [True, True, True] + [False] * 13,
            [0, 1, 5] + [0] * 13,  # Int, Float, Mat
        )
        resp = fl.alloc_req(req)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].reg_class == 0
        assert resp.fl_alloc_resp_valid[1]
        assert resp.fl_alloc_resp_phys_reg[1].reg_class == 1
        assert resp.fl_alloc_resp_valid[2]
        assert resp.fl_alloc_resp_phys_reg[2].reg_class == 5
        fl.sim_tick()
        assert fl.get_count(0) == 15
        assert fl.get_count(1) == 15
        assert fl.get_count(5) == 1

    def test_alloc_more_than_available(self):
        """Allocating more than available returns only available regs."""
        fl = make_free_list()
        # Mat class has only 2 regs
        req = make_alloc_req(
            [True, True, True] + [False] * 13,
            [5, 5, 5] + [0] * 13,
        )
        resp = fl.alloc_req(req)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_valid[1]
        assert not resp.fl_alloc_resp_valid[2]  # Only 2 available
        fl.sim_tick()
        assert fl.get_count(5) == 0

    def test_circular_buffer_wrapping(self):
        """Circular buffer mechanics with oversized depth (Spec 3.1, 4.1, 4.2).

        With depth = NumPhysRegs[c] + MaxPushesBetweenCheckpoints,
        allocating all NumPhysRegs[c] regs advances head to
        NumPhysRegs[c] (the initial tail) WITHOUT wrapping -- the
        oversized headroom keeps head and tail distinct. Frees then push
        to the tail, and subsequent allocs read them in FIFO order.
        Explicit tail/head wrap-around is covered by
        test_circular_buffer_wraparound.
        """
        fl = make_free_list(
            num_phys_regs_per_class=[4, 16, 8, 8, 4, 2, 0]
        )
        # depth[0] = 4 + 32 = 36; tail[0] starts at 4 (NumPhysRegs[0])
        # Alloc all 4 Int regs -- head advances to 4 (no wrap: 4 % 36 = 4)
        req = make_alloc_req(
            [True, True, True, True] + [False] * 12,
            [0, 0, 0, 0] + [0] * 12,
        )
        fl.alloc_req(req)
        fl.sim_tick()
        assert fl.get_count(0) == 0
        assert fl.get_head(0) == 4  # 4 % 36 = 4 (no wrap, oversized depth)
        # Free 2 regs at tail positions 4 and 5
        reg1 = make_phys_reg(0, 10)
        reg2 = make_phys_reg(0, 11)
        free_req = make_free_req(
            [True, True] + [False] * 14, [reg1, reg2] + [None] * 14
        )
        fl.free_req(free_req)
        fl.sim_tick()
        assert fl.get_count(0) == 2
        assert fl.get_tail(0) == 6  # tail advanced from 4 to 6
        # Alloc should get the freed regs (head starts at 4, reads slots 4,5)
        req2 = make_alloc_req(
            [True, True] + [False] * 14, [0, 0] + [0] * 14
        )
        resp = fl.alloc_req(req2)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].index == 10
        assert resp.fl_alloc_resp_valid[1]
        assert resp.fl_alloc_resp_phys_reg[1].index == 11

    def test_circular_buffer_wraparound(self):
        """Tail/head pointers wrap around the circular buffer modulo depth
        (Spec 3.1, 4.1, 4.2).

        Uses a small MaxPushesBetweenCheckpoints so the oversized depth is
        small enough to observe an explicit wrap: depth = 4 + 2 = 6, tail
        starts at 4. After draining all 4 initial regs (head -> 4) and
        freeing 2 regs, the tail wraps 4 -> 5 -> 0 (6 % 6 = 0). A
        subsequent alloc walks head 4 -> 5 -> 0, reading the freed regs in
        FIFO order. This exercises the `% depth` wrap-around arithmetic on
        both the push (tail) and pop (head) paths. The two frees stay
        within MaxPushesBetweenCheckpoints=2, so the protocol bound on
        pushes-between-checkpoints is respected.
        """
        fl = make_free_list(
            num_phys_regs_per_class=[4, 16, 8, 8, 4, 2, 0],
            cfg_max_pushes_between_checkpoints=2,
        )
        # depth[0] = 4 + 2 = 6; tail[0] starts at 4
        assert fl.get_tail(0) == 4
        # Alloc all 4 Int regs -- head advances to 4 (no wrap, 4 % 6 = 4)
        req = make_alloc_req(
            [True, True, True, True] + [False] * 12,
            [0, 0, 0, 0] + [0] * 12,
        )
        fl.alloc_req(req)
        fl.sim_tick()
        assert fl.get_count(0) == 0
        assert fl.get_head(0) == 4
        # Free 2 regs: tail wraps 4 -> 5 -> 0 (5 + 1 = 6, 6 % 6 = 0)
        reg1 = make_phys_reg(0, 10)
        reg2 = make_phys_reg(0, 11)
        free_req = make_free_req(
            [True, True] + [False] * 14, [reg1, reg2] + [None] * 14
        )
        fl.free_req(free_req)
        fl.sim_tick()
        assert fl.get_count(0) == 2
        assert fl.get_tail(0) == 0  # wrapped: 4 -> 5 -> 0
        # Alloc 2: head walks 4 -> 5 -> 0 (wrapped), reads the freed regs
        req2 = make_alloc_req(
            [True, True] + [False] * 14, [0, 0] + [0] * 14
        )
        resp = fl.alloc_req(req2)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].index == 10  # slot 4
        assert resp.fl_alloc_resp_valid[1]
        assert resp.fl_alloc_resp_phys_reg[1].index == 11  # slot 5

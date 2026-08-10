"""FreeListCL unit tests.

Spec reference: FreeList_Block_Spec.md Sections 1-8.
ADR references: 0002, 0006.

Test classes:
  - TestConstructionAndReset: verify per-class FIFO initialization,
    tail=NumPhysRegs[c] reset value
  - TestAllocation: single/multi-slot alloc, per-class isolation, empty handling
  - TestReclamation: single/multi-slot free, FIFO ordering
  - TestAllocFreeSameCycle: alloc sees pre-free state (no bypass)
  - TestCapacitySignals: fl_alloc_empty correctness
  - TestSameCycleMultiAlloc: multiple allocs in one cycle, in-order
    processing, circular buffer mechanics + wrap-around
  - TestBugFixes: Bug Fixes C1 (count double-write single unified commit)
    and C2 (FIP depth reconciliation). Covers: count single-write,
    empty-class alloc, per-class free isolation.
"""

from .conftest import (
    make_free_list,
    make_alloc_req,
    make_free_req,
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
        the next free slot (index NumPhysRegs[c], which wraps to 0 modulo
        depth per ADR 0006).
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
        """Circular buffer mechanics (Spec 3.1, 4.1, 4.2).

        With depth = NumPhysRegs[c] (per ADR 0006), allocating all
        NumPhysRegs[c] regs advances head to 0 (wrapping modulo depth).
        Frees then push to the tail, and subsequent allocs read them in
        FIFO order. Explicit tail/head wrap-around is covered by
        test_circular_buffer_wraparound.
        """
        fl = make_free_list(
            num_phys_regs_per_class=[4, 16, 8, 8, 4, 2, 0, 8]
        )
        # depth[0] = 4; tail[0] starts at 4 (wraps to 0 modulo depth)
        # Alloc all 4 Int regs -- head wraps to 0 (4 % 4 = 0)
        req = make_alloc_req(
            [True, True, True, True] + [False] * 12,
            [0, 0, 0, 0] + [0] * 12,
        )
        fl.alloc_req(req)
        fl.sim_tick()
        assert fl.get_count(0) == 0
        assert fl.get_head(0) == 0  # wrapped: 4 % 4 = 0
        # Free 2 regs at tail positions 0 and 1 (tail wraps modulo depth)
        reg1 = make_phys_reg(0, 10)
        reg2 = make_phys_reg(0, 11)
        free_req = make_free_req(
            [True, True] + [False] * 14, [reg1, reg2] + [None] * 14
        )
        fl.free_req(free_req)
        fl.sim_tick()
        assert fl.get_count(0) == 2
        assert fl.get_tail(0) == 2  # tail advanced: 4->1->2 (wraps modulo 4)
        # Alloc should get the freed regs (head starts at 0, reads slots 0,1)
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

        With depth = NumPhysRegs[c] = 4 (per ADR 0006), tail starts at 4
        (= NumPhysRegs[0]). After draining all 4 initial regs (head wraps
        to 0) and freeing 4 regs, the tail wraps 4 -> 1 -> 2 -> 3 -> 0
        (4 % 4 = 0 for indexing, then advances modulo depth). A subsequent
        alloc walks head 0 -> 1 -> 2, reading the freed regs in FIFO order.
        This exercises the `% depth` wrap-around arithmetic on both the
        push (tail) and pop (head) paths.
        """
        fl = make_free_list(
            num_phys_regs_per_class=[4, 16, 8, 8, 4, 2, 0, 8],
        )
        # depth[0] = 4; tail[0] starts at 4 (wraps to 0 modulo depth)
        assert fl.get_tail(0) == 4
        # Alloc all 4 Int regs -- head wraps to 0 (4 % 4 = 0)
        req = make_alloc_req(
            [True, True, True, True] + [False] * 12,
            [0, 0, 0, 0] + [0] * 12,
        )
        fl.alloc_req(req)
        fl.sim_tick()
        assert fl.get_count(0) == 0
        assert fl.get_head(0) == 0  # wrapped: 4 % 4 = 0
        # Free 4 regs: tail wraps 4 -> 1 -> 2 -> 3 -> 0
        reg1 = make_phys_reg(0, 10)
        reg2 = make_phys_reg(0, 11)
        reg3 = make_phys_reg(0, 12)
        reg4 = make_phys_reg(0, 13)
        free_req = make_free_req(
            [True, True, True, True] + [False] * 12,
            [reg1, reg2, reg3, reg4] + [None] * 12,
        )
        fl.free_req(free_req)
        fl.sim_tick()
        assert fl.get_count(0) == 4
        assert fl.get_tail(0) == 0  # wrapped: 4 -> 1 -> 2 -> 3 -> 0
        # Alloc 2: head walks 0 -> 1 -> 2, reads the freed regs in FIFO order
        req2 = make_alloc_req(
            [True, True] + [False] * 14, [0, 0] + [0] * 14
        )
        resp = fl.alloc_req(req2)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].index == 10  # slot 0
        assert resp.fl_alloc_resp_valid[1]
        assert resp.fl_alloc_resp_phys_reg[1].index == 11  # slot 1


class TestBugFixes:
    """Bug Fixes C1 (count double-write) and C2 (FIP depth reconciliation).

    Spec references:
      - Spec §4.1/§4.2: C1 fix (single unified commit, count written ONCE)
      - Spec §6.4: C2 fix (FIP depth reconciliation with ADR 0002)
    """

    def test_count_single_write_alloc_and_free_same_cycle(self):
        """C1 fix: count[c] written ONCE per cycle with net delta.

        Issue both alloc (pop) and free (push) for the same class in the
        same cycle. Verify count = prev_count + pushes - pops (not
        double-written by separate free/alloc loops). Spec §4.1/§4.2,
        R14 single-writer.
        """
        fl = make_free_list()
        prev_count = fl.get_count(0)  # 16
        # Issue 2 allocs (pops) and 1 free (push) for class 0
        alloc_req = make_alloc_req(
            [True, True] + [False] * 14,
            [0, 0] + [0] * 14,
        )
        resp = fl.alloc_req(alloc_req)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_valid[1]
        reg = make_phys_reg(0, 200)
        free_req = make_free_req(
            [True] + [False] * 15, [reg] + [None] * 15
        )
        fl.free_req(free_req)
        fl.sim_tick()
        # count = prev_count + 1 push - 2 pops = 16 + 1 - 2 = 15
        assert fl.get_count(0) == prev_count + 1 - 2
        assert fl.get_count(0) == 15

    def test_alloc_empty_class_returns_invalid(self):
        """Alloc from empty class returns fl_alloc_resp_valid=False (Spec
        §4.1, §8.2).
        """
        fl = make_free_list()
        # CC class (6) has 0 regs — always empty
        req = make_alloc_req([True] + [False] * 15, [6] + [0] * 15)
        resp = fl.alloc_req(req)
        assert not resp.fl_alloc_resp_valid[0]
        # Also test draining a non-empty class then allocating
        # Mat class (5) has 2 regs
        req2 = make_alloc_req(
            [True, True] + [False] * 14, [5, 5] + [0] * 14
        )
        resp2 = fl.alloc_req(req2)
        assert resp2.fl_alloc_resp_valid[0]
        assert resp2.fl_alloc_resp_valid[1]
        fl.sim_tick()
        assert fl.get_count(5) == 0
        # Now alloc from empty Mat
        req3 = make_alloc_req([True] + [False] * 15, [5] + [0] * 15)
        resp3 = fl.alloc_req(req3)
        assert not resp3.fl_alloc_resp_valid[0]

    def test_free_pushes_to_correct_class(self):
        """Free a phys reg with reg_class=3, verify it goes to class 3's
        FIFO (Spec §4.2, §8.1 per-class isolation).
        """
        fl = make_free_list()
        # Drain all VecElem (class 3) regs (8 regs)
        for _ in range(8):
            req = make_alloc_req([True] + [False] * 15, [3] + [0] * 15)
            fl.alloc_req(req)
            fl.sim_tick()
        assert fl.get_count(3) == 0
        assert fl.get_count(0) == 16  # class 0 unaffected
        # Free a reg with reg_class=3
        reg = make_phys_reg(3, 99)
        free_req = make_free_req(
            [True] + [False] * 15, [reg] + [None] * 15
        )
        fl.free_req(free_req)
        fl.sim_tick()
        # Class 3 should now have 1 reg; class 0 unaffected
        assert fl.get_count(3) == 1
        assert fl.get_count(0) == 16
        # Alloc from class 3 should get the freed reg
        req2 = make_alloc_req([True] + [False] * 15, [3] + [0] * 15)
        resp = fl.alloc_req(req2)
        assert resp.fl_alloc_resp_valid[0]
        assert resp.fl_alloc_resp_phys_reg[0].reg_class == 3
        assert resp.fl_alloc_resp_phys_reg[0].index == 99

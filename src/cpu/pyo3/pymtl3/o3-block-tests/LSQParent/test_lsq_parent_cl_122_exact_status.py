"""Pins for #122 revision 2 — combinational EXACT LSQ status.

The defect class this file exists for: a status quantity SAMPLED at the
clock edge lags the committed count by one cycle, while the insert guards
read their free count as exact.  ``insert_load`` hard-raises when
``free - outstanding < 1`` (lsq_parent_cl.py) and dispatch's insert ``rdy()``
only checks pending-slot availability, so a one-cycle-stale free count
over-admits a burst and the next insert crashes.

Revision 2 removes the status registers entirely:
``free_lq_entries(tid)`` / ``free_sq_entries(tid)`` are computed at
every use from committed state — the ``@update_ff`` commits at the clock
edge, so the value is committed state, stable for the whole cycle, and
already includes every allocation applied at that edge.  (As landed in
revision 2 both were ``cap - <child>.state_*_count[tid]``; the ACT4
Zicclsm fixes of 2026-12-19 redefined each as the allocatable distance
from the allocation pointer / tail to the first valid entry — equal to
``cap - count`` on any ring without squash holes, which is the regime
this file's capacity pins exercise.)  ``has_stores_to_wb()`` reads the level
sq_store publishes in ``up_once_publish_status`` (own state + own pendings)
in the same cycle.

Pins:
  * up_clear's raw source contains no ``lq_core`` / ``sq_store`` read (the
    regression tripwire on the exact defect);
  * the deleted register/aggregate surface is gone;
  * the has-stores publish is LIVE: the query and the backward bus move in
    the SAME cycle the SQ's recompute makes it true (a register lagged one
    more cycle), and the level goes back down;
  * non-vacuity for the over-admission class: fill the LQ to per-thread
    capacity with insert_load calls; the guard is exact at every step, the
    broadcast query reads 0 when full, the next call raises the capacity
    RuntimeError, and in that cycle a publish-fed register would have read
    1 — i.e. would have admitted an insert into a full LQ.
"""

import inspect
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent  # noqa: E402


class TestUpClearTripwire:
    def test_up_clear_reads_no_child_state(self):
        """The exact defect: up_clear must not name lq_core/sq_store.

        Raw source, no exemptions: revision 2 moved the analyzer's
        env-gated FFEDGE diagnostic out of up_clear (into up_bc_contribute)
        precisely so the tripwire can inspect the whole block.
        """
        dut = make_lsq_parent()
        src = inspect.getsource(dut.up_clear)
        assert "lq_core" not in src, (
            "up_clear (@update_ff) reads lq_core state again; #122's defect "
            "is back.  Free LQ room is computed at its uses instead."
        )
        assert "sq_store" not in src, (
            "up_clear (@update_ff) reads sq_store state again; #122's defect "
            "is back.  Free SQ room / has-stores are computed at their uses."
        )

    def test_status_register_surface_is_deleted(self):
        """The sampled status path is gone, not merely unused."""
        dut = make_lsq_parent()
        for name in (
            "state_free_lq_entries",
            "state_free_sq_entries",
            "state_has_stores_to_wb",
            "_next_free_lq_entries",
            "_next_free_sq_entries",
            "_next_has_stores_to_wb",
            "lq_status_in",
        ):
            assert not hasattr(dut, name), (
                f"{name} still exists; revision 2 deletes the status "
                "registers and the LQ publish (no consumer)"
            )
        assert not hasattr(dut.lq_core, "status_to_parent")
        assert hasattr(dut, "sq_status_in")
        assert hasattr(dut.sq_store, "status_to_parent")


class TestExactFreeCount:
    def test_free_counts_equal_cap_minus_child_committed_count(self):
        """The queries ARE the expression, at every use (no register)."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        for tid in (0, 1):
            # LQ (ACT4 Zicclsm LQ-twin fix, 2026-12-19): on a pristine
            # ring the allocatable pointer-distance equals cap - count;
            # the two expressions diverge only once squash holes exist.
            assert dut.free_lq_entries(tid) == (
                4 - dut.lq_core.state_lq_count[tid]
            )
            # SQ (ACT4 Zicclsm fix, 2026-12-19): on a pristine ring the
            # allocatable tail-distance equals cap - count; the two
            # expressions diverge only once squash holes exist.
            assert dut.free_sq_entries(tid) == (
                4 - dut.sq_store.state_store_count[tid]
            )
        # A between-tick poke to the committed state is seen immediately:
        # there is no sample between the child's register and the query.
        # LQ: the query reads the child's committed ENTRIES and the
        # parent's committed allocation pointer, not the count
        # register -- an entry poked valid at tid=0's allocation
        # position (partition base 0, alloc 0) is seen immediately,
        # even though the count register still reads 0.  (Pre-twin-fix
        # this half poked state_lq_count directly; the query no
        # longer reads that register.)
        dut.lq_core.state_lq[0].valid = True
        assert dut.lq_core.state_lq_count[0] == 0
        assert dut.free_lq_entries(0) == 0
        # SQ: the query reads the child's committed ENTRIES and tail,
        # not the count register -- an entry poked valid at tid=1's
        # tail position (partition base 4, tail 0) is seen immediately,
        # even though the count register still reads 0.
        dut.sq_store.state_sq[4].valid = True
        assert dut.sq_store.state_store_count[1] == 0
        assert dut.free_sq_entries(1) == 0

    def test_lq_guard_is_exact_at_capacity(self):
        """Non-vacuity: fill the LQ to capacity; the guard is exact.

        Mechanism the assertions pin: each insert_load is buffered, forwarded
        by up_process, and committed by lq_core's @update_ff at the NEXT
        edge.  The guard's base term is read from the child's committed
        state (revision 2: the count; since the 2026-12-19 LQ-twin fix:
        the entries, which commit at the forward edge, one edge before
        the count), so by the cycle the last insert's count commits the
        exact free count is 0 — while a register fed by the PREVIOUS
        cycle's publish (revision 1's design) would still read
        cap - (cap - 1) == 1 and would over-admit one more insert into a
        full LQ, which is exactly the crash class of #122.
        """
        dut = make_lsq_parent()
        cap = dut.cfg_lq_per_thread
        assert dut.free_lq_entries(0) == cap

        bus_seen = []
        dut.bc_contribution.method = lambda bus, *a, **k: bus_seen.append(bus)

        # Fill to cap - 1: every one of these inserts is admitted exactly.
        # Two ticks per insert: the first forwards the slot (up_process), the
        # second's edge commits the child's count (lq_core.up_clear).
        for i in range(cap - 1):
            assert dut.free_lq_entries(0) >= 1
            dut.insert_load(seqnum=i + 1, tid=0, pc=0, mem_size=4)
            dut.sim_tick()
            dut.sim_tick()
            assert dut.free_lq_entries(0) == cap - 1 - i
            assert bus_seen[-1].bc_free_lq_entries[0] == cap - 1 - i

        assert dut.lq_core.state_lq_count[0] == cap - 1
        assert dut.free_lq_entries(0) == 1

        # The last entry is admitted by the exact guard.  Two ticks again:
        # forward, then the edge that commits the count.
        pre_edge_count = dut.lq_core.state_lq_count[0]  # cap - 1
        dut.insert_load(seqnum=cap, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # forward: the insert is outstanding, not committed
        assert dut.lq_core.state_lq_count[0] == cap - 1
        # LQ-twin re-expression (2026-12-19): the distance form reads
        # the child's committed ENTRIES, which commit at this forward
        # edge -- one edge before the count and the allocation
        # pointers -- so the base already reads 0 in this window: the
        # in-flight insert's slot is occupied.  The count form read 1
        # here and reached the same admission decision only through
        # the callers' -outstanding term (the insert is still
        # buffered in this window, outstanding == 1).  The two forms
        # agree on every admission decision; they differ only in
        # which committed term carries the in-flight insert.
        assert dut.free_lq_entries(0) == 0
        dut.sim_tick()  # the allocating edge commits count = cap

        assert dut.lq_core.state_lq_count[0] == cap
        assert dut.free_lq_entries(0) == 0
        # The broadcast reads 0 at full (the value dispatch gates on).
        assert bus_seen[-1].bc_free_lq_entries[0] == 0
        # The old register path would have disagreed in THIS cycle: a sample
        # of the previous cycle's publish is cap - pre_edge_count == 1.
        assert cap - pre_edge_count == 1

        # The guard raises only because the queue IS full — no earlier call
        # raised, and this one raises the capacity error, not a slot error.
        with pytest.raises(
            RuntimeError, match="insert_load: LQ per-thread capacity exceeded"
        ):
            dut.insert_load(seqnum=cap + 1, tid=0, pc=0, mem_size=4)

        # ...and it is capacity, not a stuck counter: the exception message
        # carries free=0.  (A free > 0 here would mean the guard is stale.)
        with pytest.raises(RuntimeError, match=r"free=0 outstanding=0"):
            dut.insert_load(seqnum=cap + 2, tid=0, pc=0, mem_size=4)

    def test_sq_guard_reads_its_own_exact_expression(self):
        """Same guard shape on the SQ side (no register to lag).

        ACT4 Zicclsm fix (2026-12-19): the guard's expression is the
        allocatable distance from the tail to the first valid entry.
        On a ring filled by plain inserts (no squash holes) that is
        exactly cap - count, and the guard is exact at capacity.  (The
        pre-fix version of this test poked state_store_count directly;
        the query no longer reads that register, so the ring is now
        filled for real.)
        """
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        cap = dut.cfg_sq_per_thread
        assert dut.free_sq_entries(0) == cap
        for i in range(cap):
            dut.insert_store(seqnum=i + 1, tid=0, pc=0, mem_size=4)
            dut.sim_tick()
            dut.sim_tick()
        assert dut.sq_store.state_store_count[0] == cap
        assert dut.free_sq_entries(0) == 0
        with pytest.raises(
            RuntimeError, match="insert_store: SQ per-thread capacity exceeded"
        ):
            dut.insert_store(seqnum=cap + 1, tid=0, pc=0, mem_size=4)


class TestHasStoresPublishIsLive:
    def test_level_moves_query_and_bus_in_the_same_cycle(self):
        """The routed has-stores path is live and same-cycle (not a latch).

        SQStoreCL.up_clear recomputes state_storesToWB from the entries at
        the edge; up_once_publish_status runs after it in the same cycle and
        the parent's up_bc_contribute after that (M(sq_status_in) < U(...)).
        In revision 1 the parent registered this and the query moved one
        tick later; here it moves in the cycle the child reports it.
        """
        dut = make_lsq_parent()
        bus_seen = []
        dut.bc_contribution.method = lambda bus, *a, **k: bus_seen.append(bus)
        dut.sim_tick()
        assert dut.has_stores_to_wb() is False
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [
            False
        ] * dut.cfg_max_threads

        # Make one spare entry write-eligible: up_clear's authoritative
        # recompute then yields storesToWB[0] == 1 at the next edge.
        entry = dut.sq_store.state_sq[0]
        entry.valid = True
        entry.canWB = True
        entry.completed = False

        dut.sim_tick()
        assert dut.sq_store.state_storesToWB[0] == 1
        assert dut.has_stores_to_wb() is True
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [
            True
        ] * dut.cfg_max_threads
        # The reader did not consume the level (it is refreshed, not cleared).
        assert dut._pending_has_wb is True

        # Level down: the child stops reporting, the query follows in the
        # same cycle (a latch would stay True).
        entry.valid = False
        dut.sim_tick()
        assert dut.sq_store.state_storesToWB[0] == 0
        assert dut.has_stores_to_wb() is False
        assert dut._pending_has_wb is False
        assert bus_seen[-1].bc_iew_has_stores_to_wb == [
            False
        ] * dut.cfg_max_threads

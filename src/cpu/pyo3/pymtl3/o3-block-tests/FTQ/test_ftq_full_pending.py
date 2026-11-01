"""C-01 / C-05 / F-03 — the FTQ insert/full contract.

The review's blocker: BAC's post-insert fullness check read the committed
``_state_ftq_count``, which excludes the insert buffered in that same pass.  The
cycle that filled the queue therefore did not latch ``FTQFull``; the next cycle
consumed one more finalized record, called ``bac_to_ftq`` while the SM was full,
and the storage manager refused the entry with no counter and no error.

These pins define the replacement law before the model is changed:

* a buffered insert is part of the fullness answer, so the filling cycle sees
  the post-insert count;
* a buffered pop is subtracted, because the apply pass runs pop before insert;
* the ``rdy`` guard agrees with that answer (otherwise C-05's assert is false
  in exactly the cycle it is needed);
* a refusal that still happens is counted, and a normal fill never refuses.
"""

from .conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_pop_head_req,
    tick_commit,
)


def _fill(ftq, n):
    for i in range(n):
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000 + 0x20 * i,
                ftq_end_pc=0x1020 + 0x20 * i,
            ),
        )
        tick_commit(ftq)


class TestPendingInclusiveFullness:
    def test_a_pending_insert_counts_as_full_before_the_edge(self):
        ftq = make_ftq()
        _fill(ftq, 7)
        assert ftq.is_full(0) is False
        assert ftq.num_free_entries(0) == 1

        ftq.bac_to_ftq(
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x10E0, ftq_end_pc=0x1100
            )
        )

        assert ftq.is_full(0) is True, (
            "the insert buffered for this pass is not included in fullness, "
            "so the cycle that fills the queue will not latch FTQFull"
        )
        assert ftq.num_free_entries(0) == 0

    def test_a_pending_pop_makes_room_only_after_it_applies(self):
        """The SM applies push_back before pop_front.

        A pop buffered in this pass cannot free a slot for an insert in the
        same pass, so fullness must stay true while the pop is pending; the
        queue re-opens one cycle later.  This is the bubble the review accepts,
        and it is what makes C-05's assert safe.
        """
        ftq = make_ftq()
        _fill(ftq, 8)
        ftq.pop_head(make_pop_head_req(tid=0, ft_end_pc=0))

        assert ftq.is_full(0) is True, (
            "fullness reported room from a pop the SM cannot use until the "
            "next pass"
        )
        assert ftq.num_free_entries(0) == 0
        assert ftq.bac_to_ftq.rdy() is False, (
            "rdy admitted an insert the SM would refuse behind the pop"
        )

        tick_commit(ftq)
        assert ftq.size(0) == 7
        assert ftq.is_full(0) is False
        assert ftq.bac_to_ftq.rdy() is True

        ftq.bac_to_ftq(
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1100, ftq_end_pc=0x1120
            )
        )
        tick_commit(ftq)

        perf = ftq.get_perf()
        assert ftq.size(0) == 8, "the freed slot was not reused one cycle later"
        assert perf["ftq_inserts"] == 9
        assert perf["ftq_inserts_refused"] == 0


class TestRefusedInsertVisibility:
    def test_a_refused_insert_is_counted(self):
        ftq = make_ftq()
        _fill(ftq, 8)

        # A direct call is the only way to reach the apply phase while full;
        # a caller that respects rdy cannot.  F-03's counter makes a future
        # caller that ignores it visible instead of silently losing an FT.
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1100, ftq_end_pc=0x1120
            ),
        )
        tick_commit(ftq)

        perf = ftq.get_perf()
        assert perf["ftq_inserts"] == 8
        assert perf["ftq_inserts_refused"] == 1, (
            "the SM refused an insert and the queue reported no loss"
        )
        assert ftq.size(0) == 8

    def test_a_normal_fill_never_refuses(self):
        ftq = make_ftq()
        _fill(ftq, 8)
        perf = ftq.get_perf()
        assert perf["ftq_inserts"] == 8
        assert perf["ftq_inserts_refused"] == 0
        assert ftq.size(0) == 8

    def test_a_control_drop_is_not_counted_as_capacity_refusal(self):
        """F-07's squash/Invalid contract is visible, and is not F-03's loss."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1100, ftq_end_pc=0x1120
            ),
        )
        ftq.squash(0)
        tick_commit(ftq)

        perf = ftq.get_perf()
        assert perf["ftq_inserts_dropped_control"] == 1
        assert perf["ftq_inserts_refused"] == 0
        assert perf["ftq_inserts"] == 0
        assert ftq.size(0) == 0

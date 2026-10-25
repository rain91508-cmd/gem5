"""Block-level witness for `ftq_pops_suppressed` (task #125).

ADR-0052 D14 rule 3 makes the FILL the queue's only pop, and D15's pairing
law therefore reads

    inserts - pops - cleared - live == 0        (FTQ, `get_perf`)
    ab_fills == pops + pops_suppressed + dropped (FrontEnd)

`ftq_pops_suppressed` is the one term that licenses the two sides of the
fill/pop identity to differ: a fill whose pop reaches the FTQ in the same
cycle as a squash/reset for the same tid.  It read 0 on all six programs and
across the 204 `-p-` tests, so this file constructs the state DIRECTLY at the
FTQ's own interface and reads the counters back.

The two callee methods are independent one-slot pending buffers with their
own rdy(), so both are callable in one cycle in either order:

  * `pop_head_rdy()`  = no pending pop slot and no pending end_pc
  * `squash_rdy(tid)` = that tid's pending squash bit is clear

Neither method touches queue state; `up_ftq_sm` (@update_once) applies them
together, Phase 2 (squash) before the pop, and the pop is skipped exactly
when the same tid is in `_squash_or_reset_bits` -- which is the counted arm.
"""

from .conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_pop_head_req,
    tick_commit,
)


def _two_entries():
    """A non-empty queue with two committed entries; returns (ftq, end_pc)."""
    ftq = make_ftq()
    for i in range(2):
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000 + 4 * i,
                ftq_end_pc=0x1004 + 4 * i,
            ),
        )
        tick_commit(ftq)
    return ftq, 0x1008


def _assert_suppressed_witness(ftq, pre_count):
    perf = ftq.get_perf()
    assert perf["ftq_pops_suppressed"] == 1, (
        "the squash and the pop met in one up_ftq_sm pass but the arm did not "
        f"count it: {perf}"
    )
    # The pop was NOT applied: the squash is the only remover this cycle.
    assert perf["ftq_pops"] == 0, perf
    assert perf["ftq_pops_dropped"] == 0, perf
    # The clear is what removed the entries, and it saw the pre-squash count.
    assert perf["ftq_cleared"] == pre_count, perf
    # D15's queue-side identity survives the suppressed pop, because the
    # clear -- not the pop -- accounts for every entry that went away.
    assert perf["ftq_inserts"] == pre_count, perf
    assert perf["ftq_live"] == 0, perf
    assert perf["ftq_pairing_residual"] == 0, perf
    # ORDER-only reporter: a suppressed pop never reaches the head compare.
    assert perf["pop_name_mismatch"] == 0, perf


def test_pop_and_squash_in_one_cycle_suppresses_the_pop():
    """pop_head(tid) then squash(tid), same cycle: the pop is the legal loss."""
    ftq, end_pc = _two_entries()
    assert ftq.size(0) == 2

    assert ftq.pop_head.rdy() is True
    assert ftq.squash.rdy(0) is True
    assert ftq.pop_head(make_pop_head_req(tid=0, ft_end_pc=end_pc)) is None
    ftq.squash(0)

    tick_commit(ftq)
    _assert_suppressed_witness(ftq, 2)


def test_squash_then_pop_in_one_cycle_suppresses_the_pop():
    """The reverse call order is the same state: both methods only buffer.

    `squash_method` does not clear the SM, so `pop_head_method`'s
    `sm_peek_front` assert still sees the head; `up_ftq_sm` is where the
    ordering is decided (Phase 2 clear, then the pop's skip test).
    """
    ftq, end_pc = _two_entries()

    assert ftq.squash.rdy(0) is True
    assert ftq.pop_head.rdy() is True
    ftq.squash(0)
    assert ftq.pop_head(make_pop_head_req(tid=0, ft_end_pc=end_pc)) is None

    tick_commit(ftq)
    _assert_suppressed_witness(ftq, 2)


def test_pop_alone_is_applied_so_the_counter_read_is_not_vacuous():
    """Control: the same fixture without the squash must pop (and not count)."""
    ftq, end_pc = _two_entries()
    assert ftq.pop_head(make_pop_head_req(tid=0, ft_end_pc=end_pc)) is None
    tick_commit(ftq)

    perf = ftq.get_perf()
    assert perf["ftq_pops"] == 1, perf
    assert perf["ftq_pops_suppressed"] == 0, perf
    assert perf["ftq_cleared"] == 0, perf
    assert perf["ftq_live"] == 1, perf
    assert perf["ftq_pairing_residual"] == 0, perf

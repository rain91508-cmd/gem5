"""F-09/G6 — the squash-flush record has a getter, not a direct-state read."""

from .conftest import (
    make_ftq,
    make_ftq_insert_req,
    tick_commit,
)


def _insert(ftq, row, pc):
    ftq.insert(
        0,
        make_ftq_insert_req(
            ftq_tid=0,
            ftq_start_pc=pc,
            ftq_end_pc=pc + 0x20,
            ftq_bb_idx=row,
        ),
    )
    tick_commit(ftq)


def test_the_getter_returns_the_committed_squash_flush_record():
    ftq = make_ftq()
    _insert(ftq, 3, 0x1000)
    _insert(ftq, 5, 0x1040)

    ftq.squash(0)
    tick_commit(ftq)

    bits, seq = ftq.get_sq_flush(0)
    assert bits == (1 << 3) | (1 << 5)
    assert seq == 1
    assert (bits, seq) == (
        ftq._state_sq_flush_bits[0],
        ftq._state_sq_flush_seq[0],
    )


def test_reset_state_does_not_record_a_flush():
    ftq = make_ftq()
    _insert(ftq, 7, 0x2000)
    ftq.squash(0)
    tick_commit(ftq)
    bits_before, seq_before = ftq.get_sq_flush(0)

    ftq.reset_state(0)
    tick_commit(ftq)

    assert ftq.get_sq_flush(0) == (bits_before, seq_before)

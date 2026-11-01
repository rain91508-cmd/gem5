"""TDD: TAGE v2 table storage and bank write buffers — BPU §1.6.2a §§1/3/5.

The storage law is ADR-0050 D3/D5: one 1RW port per bank, a 4-entry
per-bank write buffer, reads see the merged buffered value, and an atomic
multi-array event is accepted only when every target bank has room.
"""

import pytest

from o3.tage_v2_cl import (
    TAGE_BANKS,
    TAGE_BASE_ARRAY,
    TAGE_ENTRY_BITS,
    TAGE_NUM_TABLES,
    TAGE_TAGGED_TABLES,
    TAGE_TRAIN_BUF_DEPTH,
    TageEntry,
    TageTables,
)


def _entry(tag=0xABC, counter=2, useful=1, valid=True):
    return TageEntry(valid=valid, tag=tag, counter=counter, useful=useful)


def _index(bank, within):
    return (within << 5) | bank


def _fill_bank(tables, array, bank, count):
    """Fill `count` distinct cells in one bank; returns the indices used."""
    used = []
    for k in range(count):
        idx = _index(bank, k)
        assert tables.enqueue_atomic([(array, idx, _entry(tag=k))])
        used.append(idx)
    return used


# ---------------------------------------------------------------------------
# Geometry and the entry
# ---------------------------------------------------------------------------


def test_the_default_geometry_is_the_specs():
    tables = TageTables()
    assert tables.num_tables == TAGE_NUM_TABLES == 8
    assert tables.table_size == TAGE_TAGGED_TABLES == 1024
    assert tables.banks == TAGE_BANKS == 32
    assert tables.depth == TAGE_TRAIN_BUF_DEPTH == 4
    assert TAGE_ENTRY_BITS == 17


def test_the_entry_widths_are_twelve_tag_two_counter_two_useful():
    assert _entry(tag=0xFFF, counter=3, useful=3).tag == 0xFFF
    with pytest.raises(ValueError):
        _entry(tag=0x1000)
    with pytest.raises(ValueError):
        _entry(counter=4)
    with pytest.raises(ValueError):
        _entry(useful=4)
    with pytest.raises(ValueError):
        _entry(counter=-1)


def test_an_invalid_entry_is_the_reset_value():
    tables = TageTables()
    assert tables.read_tagged(0, _index(5, 0)) == TageEntry.invalid()


# ---------------------------------------------------------------------------
# Bypass and merge
# ---------------------------------------------------------------------------


def test_a_buffered_write_bypasses_into_the_next_read():
    tables = TageTables()
    idx = _index(5, 0)
    e = _entry(tag=0x321, counter=1, useful=2)
    assert tables.enqueue_atomic([(0, idx, e)]) is True
    assert tables.read_tagged(0, idx) == e
    assert tables.buffered_count(0, 5) == 1


def test_a_buffered_write_does_not_touch_another_cell():
    tables = TageTables()
    a = _index(5, 0)
    b = _index(5, 1)
    ea = _entry(tag=0x111)
    assert tables.enqueue_atomic([(0, a, ea)]) is True
    assert tables.read_tagged(0, a) == ea
    assert tables.read_tagged(0, b) == TageEntry.invalid()


def test_two_writes_to_one_cell_merge_and_do_not_consume_depth():
    tables = TageTables()
    idx = _index(5, 0)
    for k in range(TAGE_TRAIN_BUF_DEPTH + 2):
        e = _entry(tag=0x100 + k)
        assert tables.enqueue_atomic([(0, idx, e)]) is True
    assert tables.buffered_count(0, 5) == 1
    assert tables.read_tagged(0, idx) == _entry(tag=0x100 + TAGE_TRAIN_BUF_DEPTH + 1)


# ---------------------------------------------------------------------------
# Capacity and atomicity
# ---------------------------------------------------------------------------


def test_a_bank_holds_four_distinct_cells_and_refuses_the_fifth():
    tables = TageTables()
    used = _fill_bank(tables, 0, 5, TAGE_TRAIN_BUF_DEPTH)
    assert [tables.read_tagged(0, i).tag for i in used] == list(
        range(TAGE_TRAIN_BUF_DEPTH)
    )
    assert tables.enqueue_atomic([(0, _index(5, TAGE_TRAIN_BUF_DEPTH), _entry())]) is False
    assert tables.buffered_count(0, 5) == TAGE_TRAIN_BUF_DEPTH


def test_a_full_bank_refuses_the_whole_event_and_leaves_other_targets_untouched():
    tables = TageTables()
    _fill_bank(tables, 0, 5, TAGE_TRAIN_BUF_DEPTH)
    other = _index(5, 0)
    e = _entry(tag=0x777)
    accepted = tables.enqueue_atomic(
        [
            (0, _index(5, 9), _entry(tag=0x123)),
            (1, other, e),
        ]
    )
    assert accepted is False
    assert tables.read_tagged(1, other) == TageEntry.invalid()
    assert tables.buffered_count(1, 5) == 0


def test_each_array_has_its_own_bank_buffers():
    tables = TageTables()
    _fill_bank(tables, 0, 5, TAGE_TRAIN_BUF_DEPTH)
    e = _entry(tag=0x222)
    assert tables.enqueue_atomic([(1, _index(5, 0), e)]) is True
    assert tables.read_tagged(1, _index(5, 0)) == e
    assert tables.buffered_count(1, 5) == 1


def test_the_base_array_has_its_own_buffers_and_bypass():
    tables = TageTables()
    idx = _index(5, 0)
    assert tables.enqueue_atomic([(TAGE_BASE_ARRAY, idx, 3)]) is True
    assert tables.read_base(idx) == 3
    assert tables.buffered_count(TAGE_BASE_ARRAY, 5) == 1
    # The tagged array at the same bank is independent.
    assert tables.read_tagged(0, idx) == TageEntry.invalid()


# ---------------------------------------------------------------------------
# Drain
# ---------------------------------------------------------------------------


def test_a_drain_moves_the_oldest_entry_and_keeps_the_rest():
    tables = TageTables()
    a = _index(5, 0)
    b = _index(5, 1)
    ea = _entry(tag=0x0A)
    eb = _entry(tag=0x0B)
    assert tables.enqueue_atomic([(0, a, ea), (0, b, eb)]) is True
    assert tables.buffered_count(0, 5) == 2
    assert tables.drain(0, 5) is True
    assert tables.buffered_count(0, 5) == 1
    assert tables.read_tagged(0, a) == ea  # committed now
    assert tables.read_tagged(0, b) == eb  # still buffered
    assert tables.drain(0, 5) is True
    assert tables.buffered_count(0, 5) == 0
    assert tables.read_tagged(0, b) == eb


def test_a_drain_of_an_empty_bank_is_a_no_op():
    tables = TageTables()
    assert tables.drain(0, 5) is False
    assert tables.buffered_count(0, 5) == 0


def test_a_drain_frees_a_cell_for_a_new_event():
    tables = TageTables()
    _fill_bank(tables, 0, 5, TAGE_TRAIN_BUF_DEPTH)
    assert tables.enqueue_atomic([(0, _index(5, 9), _entry())]) is False
    assert tables.drain(0, 5) is True
    assert tables.enqueue_atomic([(0, _index(5, 9), _entry())]) is True
    assert tables.buffered_count(0, 5) == TAGE_TRAIN_BUF_DEPTH

"""TDD: TAGE v2 stage-2 read and stage-3 select — BPU §1.6.2a §4.

The four-stage pipeline needs the read data registered between the table
access and the tag compare.  `read_slot`/`read_window` produce that snapshot;
`select_slot_reads`/`select_window_reads` consume it.  `select_slot` remains
the composition, so the earlier select tests pin the same law.
"""

from o3.tage_v2_cl import (
    TAGE_BANKS,
    TAGE_BASE_ARRAY,
    rotl10,
    tage_base_index,
    tage_index,
    tage_tag,
    TageEntry,
    TageTables,
    read_slot,
    read_window,
    select_slot,
    select_slot_reads,
    select_window_reads,
)

WINDOW_BASE = 0x80000000
KEYS = [WINDOW_BASE + 2 * s for s in range(16)]
H_I = tuple((0x100 + 0x11 * i) & 0x3FF for i in range(8))
KEY = KEYS[4]


def _install(tables, table, key, counter, useful=0):
    idx = tage_index(key, H_I[table])
    tag = tage_tag(key, rotl10(H_I[table], table))
    entry = TageEntry(valid=True, tag=tag, counter=counter, useful=useful)
    assert tables.enqueue_atomic([(table, idx, entry)])
    assert tables.drain(table, idx % TAGE_BANKS)
    return idx, entry


def _install_base(tables, key, value):
    idx = tage_base_index(key)
    assert tables.enqueue_atomic([(TAGE_BASE_ARRAY, idx, value)])
    assert tables.drain(TAGE_BASE_ARRAY, idx % TAGE_BANKS)
    return idx


# ---------------------------------------------------------------------------
# Stage 2: the read snapshot
# ---------------------------------------------------------------------------


def test_the_read_names_every_tables_index_and_expected_tag():
    tables = TageTables()
    reads = read_slot(tables, KEY, H_I)
    for table in range(8):
        assert reads.table_indices[table] == tage_index(KEY, H_I[table])
        assert reads.table_tags[table] == tage_tag(
            KEY, rotl10(H_I[table], table)
        )
        assert reads.table_entries[table] == TageEntry.invalid()


def test_the_read_carries_the_base_index_and_counter():
    tables = TageTables()
    base_idx = _install_base(tables, KEY, 2)
    reads = read_slot(tables, KEY, H_I)
    assert reads.base_index == base_idx == tage_base_index(KEY)
    assert reads.base_counter == 2


def test_the_read_merges_the_bank_buffer():
    tables = TageTables()
    idx = tage_index(KEY, H_I[3])
    tag = tage_tag(KEY, rotl10(H_I[3], 3))
    entry = TageEntry(valid=True, tag=tag, counter=1, useful=2)
    assert tables.enqueue_atomic([(3, idx, entry)])
    reads = read_slot(tables, KEY, H_I)
    assert reads.table_entries[3] == entry  # not drained: the read bypasses


def test_read_window_reads_all_sixteen_slots():
    tables = TageTables()
    reads = read_window(tables, KEYS, H_I)
    assert len(reads) == 16
    for slot, one in enumerate(reads):
        assert one.table_indices[0] == tage_index(KEYS[slot], H_I[0])


# ---------------------------------------------------------------------------
# Stage 3: the select from registered reads
# ---------------------------------------------------------------------------


def test_the_select_from_registered_reads_matches_select_slot():
    tables = TageTables()
    _install(tables, 5, KEY, counter=2, useful=1)
    _install(tables, 2, KEY, counter=0)
    _install_base(tables, KEY, 1)
    reads = read_slot(tables, KEY, H_I)
    assert select_slot_reads(reads) == select_slot(tables, KEY, H_I)


def test_the_select_uses_the_registered_entries_not_a_later_table_change():
    tables = TageTables()
    idx, old = _install(tables, 5, KEY, counter=2)
    reads = read_slot(tables, KEY, H_I)
    # Replace the table cell after the read snapshot.  The select from the
    # registered reads must still see the old entry; a fresh select must not.
    replacement = TageEntry(valid=True, tag=old.tag ^ 1, counter=3, useful=0)
    assert tables.enqueue_atomic([(5, idx, replacement)])
    assert tables.drain(5, idx % TAGE_BANKS)
    assert select_slot_reads(reads).provider.table == 5
    assert select_slot_reads(reads).value == 2
    assert select_slot(tables, KEY, H_I).provider.tagged is False


def test_select_window_reads_returns_the_slots_in_order():
    tables = TageTables()
    for s, key in enumerate(KEYS):
        _install_base(tables, key, s % 4)
    reads = read_window(tables, KEYS, H_I)
    window = select_window_reads(reads)
    assert len(window) == 16
    assert [slot.value for slot in window] == [s % 4 for s in range(16)]


def test_the_read_is_per_slot_not_per_btb_member():
    # No table holds anything: the read still returns sixteen slots.
    tables = TageTables()
    reads = read_window(tables, KEYS, H_I)
    assert len(reads) == 16
    assert all(not one.table_entries[7].valid for one in reads)

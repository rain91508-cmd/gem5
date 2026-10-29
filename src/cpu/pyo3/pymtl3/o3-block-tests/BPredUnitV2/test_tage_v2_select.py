"""TDD: TAGE v2 window read and select — BPU §1.6.2a §§2/4.

The window is 16 slots × 9 arrays.  For each slot the TAGE reads each table at
the slot key's index, compares the 12-bit tag, and selects the longest match
as provider, the next match as alternate (or the base), and the provider's
counter as the final value.
"""

from o3.tage_v2_cl import (    TAGE_BANKS,
    TAGE_BASE_ARRAY,
    tage_base_index,
    tage_index,
    tage_tag,
    rotl10,
    TageEntry,
    TageTables,
    select_slot,
    select_window,
)

WINDOW_BASE = 0x80000000
KEYS = [WINDOW_BASE + 2 * s for s in range(16)]
H_I = tuple((0x100 + 0x11 * i) & 0x3FF for i in range(8))


def _install(tables, table, key, h_i, counter=2, useful=0, tag_override=None):
    idx = tage_index(key, h_i[table])
    tag = (
        tage_tag(key, rotl10(h_i[table], table))
        if tag_override is None
        else tag_override
    )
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
# Base-only and the provider/alternate law
# ---------------------------------------------------------------------------


def test_an_all_base_window_uses_the_base_counters():
    tables = TageTables()
    for s, key in enumerate(KEYS):
        _install_base(tables, key, s % 4)
    window = select_window(tables, KEYS, H_I)
    assert len(window) == 16
    assert [slot.value for slot in window] == [s % 4 for s in range(16)]
    for slot in window:
        assert slot.provider.tagged is False
        assert slot.alternate.tagged is False


def test_a_single_tagged_match_is_the_provider():
    tables = TageTables()
    key = KEYS[3]
    idx, entry = _install(tables, 2, key, H_I, counter=1, useful=1)
    base_idx = _install_base(tables, key, 3)
    slot = select_slot(tables, key, H_I)
    assert slot.provider.tagged is True
    assert slot.provider.table == 2
    assert slot.provider.index == idx
    assert slot.provider.tag == entry.tag
    assert slot.provider.useful == 1
    assert slot.alternate.tagged is False
    assert slot.value == 1
    assert slot.base_pred == 1
    assert slot.base_index == base_idx


def test_the_longest_match_wins_and_the_next_is_the_alternate():
    tables = TageTables()
    key = KEYS[5]
    _install(tables, 2, key, H_I, counter=1, useful=0)
    _install(tables, 5, key, H_I, counter=3, useful=2)
    _install_base(tables, key, 0)
    slot = select_slot(tables, key, H_I)
    assert slot.provider.tagged is True
    assert slot.provider.table == 5
    assert slot.provider.useful == 2
    assert slot.alternate.tagged is True
    assert slot.alternate.table == 2
    assert slot.value == 3


def test_with_only_one_match_the_alternate_is_the_base():
    tables = TageTables()
    key = KEYS[7]
    _install(tables, 5, key, H_I, counter=0)
    base_idx = _install_base(tables, key, 2)
    slot = select_slot(tables, key, H_I)
    assert slot.provider.table == 5
    assert slot.alternate.tagged is False
    assert slot.base_index == base_idx
    assert slot.base_pred == 1
    assert slot.value == 0


def test_a_tag_mismatch_is_not_a_match():
    tables = TageTables()
    key = KEYS[9]
    idx = tage_index(key, H_I[3])
    wrong = tage_tag(key, rotl10(H_I[3], 3)) ^ 1
    entry = TageEntry(valid=True, tag=wrong, counter=3, useful=0)
    assert tables.enqueue_atomic([(3, idx, entry)])
    assert tables.drain(3, idx % TAGE_BANKS)
    slot = select_slot(tables, key, H_I)
    assert slot.provider.tagged is False
    assert slot.value == 0


def test_a_buffered_entry_is_visible_to_the_same_cycle_select():
    tables = TageTables()
    key = KEYS[2]
    idx = tage_index(key, H_I[4])
    tag = tage_tag(key, rotl10(H_I[4], 4))
    entry = TageEntry(valid=True, tag=tag, counter=2, useful=0)
    assert tables.enqueue_atomic([(4, idx, entry)])
    # Not drained: the read must merge the buffer (ADR-0050 R1).
    slot = select_slot(tables, key, H_I)
    assert slot.provider.tagged is True
    assert slot.provider.table == 4
    assert slot.value == 2


def test_the_final_value_is_the_provider_counter_not_the_base():
    tables = TageTables()
    key = KEYS[11]
    _install(tables, 6, key, H_I, counter=1)
    _install_base(tables, key, 3)
    slot = select_slot(tables, key, H_I)
    assert slot.value == 1
    assert slot.base_pred == 1


# ---------------------------------------------------------------------------
# Per-slot / per-table correctness
# ---------------------------------------------------------------------------


def test_the_sixteen_slots_are_selected_in_order():
    tables = TageTables()
    for s, key in enumerate(KEYS):
        _install_base(tables, key, s % 4)
    window = select_window(tables, KEYS, H_I)
    assert [slot.value for slot in window] == [s % 4 for s in range(16)]


def test_each_table_uses_its_own_h_i():
    tables = TageTables()
    key = KEYS[6]
    # A decoy at table 7's *table-0* index with the table-0 tag: if the
    # select used the wrong H_i it would match.
    decoy_idx = tage_index(key, H_I[0])
    decoy = TageEntry(
        valid=True,
        tag=tage_tag(key, rotl10(H_I[0], 7)),
        counter=3,
        useful=0,
    )
    assert tables.enqueue_atomic([(7, decoy_idx, decoy)])
    assert tables.drain(7, decoy_idx % TAGE_BANKS)
    slot = select_slot(tables, key, H_I)
    assert slot.provider.tagged is False
    # The real table-7 entry, at H_7's index, does match.
    real_idx, real = _install(tables, 7, key, H_I, counter=1, useful=0)
    slot = select_slot(tables, key, H_I)
    assert slot.provider.tagged is True
    assert slot.provider.table == 7
    assert slot.provider.index == real_idx
    assert slot.value == 1


def test_the_provider_index_is_the_index_the_select_used():
    tables = TageTables()
    key = KEYS[13]
    idx, _ = _install(tables, 5, key, H_I)
    slot = select_slot(tables, key, H_I)
    assert slot.provider.index == tage_index(key, H_I[5]) == idx


def test_the_base_prediction_bit_is_the_counter_msb():
    tables = TageTables()
    key = KEYS[4]
    _install_base(tables, key, 0)
    assert select_slot(tables, key, H_I).base_pred == 0
    _install_base(tables, key, 3)
    assert select_slot(tables, key, H_I).base_pred == 1


# ---------------------------------------------------------------------------
# D6 sat sample
# ---------------------------------------------------------------------------


def test_the_sat_bit_is_strict_saturation_in_the_final_direction():
    for counter, expected in ((3, True), (0, True), (2, False), (1, False)):
        tables = TageTables()
        key = KEYS[1]
        _install(tables, 4, key, H_I, counter=counter)
        assert select_slot(tables, key, H_I).sat is expected


def test_the_snapshot_carries_the_alternate_identity():
    tables = TageTables()
    key = KEYS[8]
    alt_idx, alt = _install(tables, 1, key, H_I, counter=1, useful=3)
    _install(tables, 4, key, H_I, counter=2, useful=0)
    slot = select_slot(tables, key, H_I)
    assert slot.alternate.tagged is True
    assert slot.alternate.table == 1
    assert slot.alternate.index == alt_idx
    assert slot.alternate.tag == alt.tag
    assert slot.alternate.useful == 3

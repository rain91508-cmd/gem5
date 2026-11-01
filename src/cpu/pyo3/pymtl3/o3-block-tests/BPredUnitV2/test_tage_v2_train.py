"""TDD: TAGE v2 training — BPU §1.6.2a §5.

One resolve event: provider and base counters step every time; useful moves
only on provider/alternate disagreement; allocation happens only on a
mispredict, in the two longest non-provider not-useful tables; D6 withholds
only the tagged provider's counter write; the base always steps.  The whole
event is one atomic enqueue.
"""

from o3.tage_v2_cl import (
    TAGE_BANKS,
    TAGE_BASE_ARRAY,
    rotl10,
    tage_base_index,
    tage_index,
    tage_tag,
    PredSide,
    TageEntry,
    TageTables,
    select_slot,
    train_resolve,
)

WINDOW_BASE = 0x80000000
KEYS = [WINDOW_BASE + 2 * s for s in range(16)]
H_I = tuple((0x100 + 0x11 * i) & 0x3FF for i in range(8))
KEY = KEYS[3]


def _install(tables, table, key, counter, useful=0, tag_override=None):
    idx = tage_index(key, H_I[table])
    tag = (
        tage_tag(key, rotl10(H_I[table], table))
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


def _provider_write(result, table, index):
    return any(w[0] == table and w[1] == index for w in result.writes)


# ---------------------------------------------------------------------------
# Counter steps and useful
# ---------------------------------------------------------------------------


def test_a_correct_agreement_steps_the_provider_and_the_base():
    tables = TageTables()
    idx, _ = _install(tables, 5, KEY, counter=2)
    base_idx = _install_base(tables, KEY, 2)
    slot = select_slot(tables, KEY, H_I)
    assert slot.provider.table == 5
    assert slot.alternate.tagged is False  # the base is the alternate
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.accepted is True
    assert result.uroom == 0
    assert tables.read_tagged(5, idx).counter == 3
    assert tables.read_tagged(5, idx).useful == 0
    assert tables.read_base(base_idx) == 3
    assert _provider_write(result, 5, idx)
    assert any(w[0] == TAGE_BASE_ARRAY and w[1] == base_idx for w in result.writes)


def test_a_wrong_alternate_sets_the_provider_useful():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2, useful=1)
    _install(tables, 2, KEY, counter=0)  # NT -> wrong when the branch is taken
    _install_base(tables, KEY, 0)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.accepted is True
    assert tables.read_tagged(5, p_idx).useful == 2
    assert tables.read_tagged(5, p_idx).counter == 3


def test_a_wrong_provider_with_a_right_alternate_clears_the_useful():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2, useful=2)
    _install(tables, 2, KEY, counter=0)  # NT -> right when the branch is NT
    _install_base(tables, KEY, 0)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.accepted is True
    assert tables.read_tagged(5, p_idx).counter == 1
    assert tables.read_tagged(5, p_idx).useful == 1
    assert result.uroom == 2  # the mispredict allocates


def test_agreement_leaves_useful_unchanged_and_skips_a_saturated_provider_write():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=3, useful=1)
    _install(tables, 2, KEY, counter=2, useful=2)  # both predict taken
    base_idx = _install_base(tables, KEY, 0)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.accepted is True
    assert tables.read_tagged(5, p_idx).counter == 3
    assert tables.read_tagged(5, p_idx).useful == 1
    assert tables.read_base(base_idx) == 1
    assert not _provider_write(result, 5, p_idx)  # the step and useful are no-ops


# ---------------------------------------------------------------------------
# Allocation and uroom
# ---------------------------------------------------------------------------


def test_a_mispredict_allocates_the_two_longest_non_provider_not_useful_tables():
    tables = TageTables()
    _install(tables, 5, KEY, counter=2)
    base_idx = _install_base(tables, KEY, 0)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.accepted is True
    assert result.uroom == 2
    for table in (7, 6):
        alloc = tables.read_tagged(table, tage_index(KEY, H_I[table]))
        assert alloc.valid is True
        assert alloc.tag == tage_tag(KEY, rotl10(H_I[table], table))
        assert alloc.counter == 1  # weak actual NT
        assert alloc.useful == 0
    # The provider table is not an allocation target.
    assert tables.read_tagged(5, tage_index(KEY, H_I[5])).tag == tage_tag(
        KEY, rotl10(H_I[5], 5)
    )
    assert tables.read_base(base_idx) == 0


def test_a_taken_mispredict_allocates_a_weak_taken_counter():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=0)  # predicts NT
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=0,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.uroom == 2
    assert tables.read_tagged(7, tage_index(KEY, H_I[7])).counter == 2
    assert tables.read_tagged(6, tage_index(KEY, H_I[6])).counter == 2
    assert tables.read_tagged(5, p_idx).counter == 1  # the provider steps, not allocates


def test_uroom_skips_useful_candidates():
    tables = TageTables()
    _install(tables, 5, KEY, counter=2)
    # Table 7's cell at this branch's index is useful, so it is not a candidate.
    idx7 = tage_index(KEY, H_I[7])
    useful_entry = TageEntry(
        valid=True,
        tag=tage_tag(KEY, rotl10(H_I[7], 7)) ^ 1,
        counter=0,
        useful=1,
    )
    assert tables.enqueue_atomic([(7, idx7, useful_entry)])
    assert tables.drain(7, idx7 % TAGE_BANKS)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.uroom == 2
    assert tables.read_tagged(7, idx7) == useful_entry
    assert tables.read_tagged(6, tage_index(KEY, H_I[6])).valid is True
    assert tables.read_tagged(4, tage_index(KEY, H_I[4])).valid is True


def test_a_correct_resolve_allocates_nothing():
    tables = TageTables()
    _install(tables, 5, KEY, counter=2)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.uroom == 0
    assert tables.read_tagged(7, tage_index(KEY, H_I[7])) == TageEntry.invalid()


def test_uroom_is_zero_when_every_candidate_is_useful():
    tables = TageTables()
    _install(tables, 5, KEY, counter=2)
    for table in range(8):
        if table == 5:
            continue
        idx = tage_index(KEY, H_I[table])
        entry = TageEntry(
            valid=True,
            tag=tage_tag(KEY, rotl10(H_I[table], table)) ^ 1,
            counter=0,
            useful=1,
        )
        assert tables.enqueue_atomic([(table, idx, entry)])
        assert tables.drain(table, idx % TAGE_BANKS)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.uroom == 0
    assert not any(w[0] not in (5, TAGE_BASE_ARRAY) for w in result.writes)


def test_the_base_provider_steps_the_base_and_allocates():
    tables = TageTables()
    base_idx = _install_base(tables, KEY, 1)  # predicts NT
    slot = select_slot(tables, KEY, H_I)
    assert slot.provider.tagged is False
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=0,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.accepted is True
    assert result.uroom == 2
    assert tables.read_base(base_idx) == 2
    assert any(w[0] == TAGE_BASE_ARRAY and w[1] == base_idx for w in result.writes)
    assert tables.read_tagged(7, tage_index(KEY, H_I[7])).counter == 2


# ---------------------------------------------------------------------------
# D6
# ---------------------------------------------------------------------------


def test_d6_withholds_only_the_provider_counter_write():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2, useful=0)
    base_idx = _install_base(tables, KEY, 2)  # the base agrees with taken
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
        d6_sat=True,
    )
    assert result.accepted is True
    assert tables.read_tagged(5, p_idx).counter == 2  # withheld
    assert tables.read_tagged(5, p_idx).useful == 0
    assert tables.read_base(base_idx) == 3  # the base always executes
    assert not _provider_write(result, 5, p_idx)


def test_d6_still_writes_the_useful_update():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2, useful=0)
    _install(tables, 2, KEY, counter=0)  # wrong alternate
    _install_base(tables, KEY, 0)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
        d6_sat=True,
    )
    assert tables.read_tagged(5, p_idx).counter == 2  # counter withheld
    assert tables.read_tagged(5, p_idx).useful == 1  # useful still moves
    assert _provider_write(result, 5, p_idx)


def test_d6_does_not_withhold_on_a_mispredict():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2, useful=0)
    _install_base(tables, KEY, 0)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
        d6_sat=True,
    )
    assert tables.read_tagged(5, p_idx).counter == 1  # the exemption applies
    assert _provider_write(result, 5, p_idx)


def test_d6_with_a_base_provider_still_steps_the_base():
    tables = TageTables()
    base_idx = _install_base(tables, KEY, 1)
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=0,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
        d6_sat=True,
    )
    assert tables.read_base(base_idx) == 2


# ---------------------------------------------------------------------------
# Interior recompute and the atomic hold
# ---------------------------------------------------------------------------


def test_an_interior_member_trains_the_current_longest_match():
    tables = TageTables()
    old_idx, _ = _install(tables, 5, KEY, counter=1)  # not the longest
    new_idx, _ = _install(tables, 7, KEY, counter=2)  # the current provider
    result = train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=None,
        alternate=None,
    )
    assert result.accepted is True
    assert tables.read_tagged(7, new_idx).counter == 3
    assert tables.read_tagged(7, new_idx).useful == 1  # alternate (table 5) wrong
    assert tables.read_tagged(5, old_idx).counter == 1


def test_a_refused_event_leaves_every_target_unchanged():
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2)
    # Fill table 7's target bank with four other cells so the allocation is a
    # fifth distinct cell.
    idx7 = tage_index(KEY, H_I[7])
    bank = idx7 % TAGE_BANKS
    within = idx7 >> 5
    for k in range(4):
        other = (((within + 1 + k) % 32) << 5) | bank
        assert tables.enqueue_atomic([(7, other, TageEntry(valid=True, tag=k))])
    slot = select_slot(tables, KEY, H_I)
    result = train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert result.accepted is False
    assert tables.read_tagged(5, p_idx).counter == 2  # provider untouched
    assert tables.read_tagged(6, tage_index(KEY, H_I[6])) == TageEntry.invalid()
    assert tables.drain(7, bank) is True
    retry = train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert retry.accepted is True
    assert tables.read_tagged(5, p_idx).counter == 1


def test_useful_saturates_at_both_ends():
    # Up at 3 stays 3.
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2, useful=3)
    _install(tables, 2, KEY, counter=0)
    slot = select_slot(tables, KEY, H_I)
    train_resolve(
        tables,
        KEY,
        taken=1,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert tables.read_tagged(5, p_idx).useful == 3
    # Down at 0 stays 0.
    tables = TageTables()
    p_idx, _ = _install(tables, 5, KEY, counter=2, useful=0)
    _install(tables, 2, KEY, counter=0)
    slot = select_slot(tables, KEY, H_I)
    train_resolve(
        tables,
        KEY,
        taken=0,
        predicted_taken=1,
        h_i=H_I,
        provider=slot.provider,
        alternate=slot.alternate,
        base_index=slot.base_index,
    )
    assert tables.read_tagged(5, p_idx).useful == 0

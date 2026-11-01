"""TDD: TAGE v2 core contract — BPU §1.6.2a §§1-2.

Every test in this file was watched RED before the function it names existed.
The expected values are recomputed from the spec's prose in this file, not from
the DUT: a test that calls the DUT's own formula cannot pin the formula.
"""

import pytest

from o3.interfaces.bpu_cpred_ifc_v2 import bank_field, slot_fold_for
from o3.tage_v2_cl import (
    TAGE_BANKS,
    TAGE_HIST_LENGTHS,
    TAGE_INST_BITS,
    TAGE_PATH_BITS,
    TAGE_PATH_MASK,
    TAGE_TAG_BITS,
    TAGE_TAGGED_TABLES,
    path_fold,
    path_folds,
    path_push,
    rotl10,
    tage_bank,
    tage_base_index,
    tage_index,
    tage_tag,
    tage_within,
)

WINDOW_BYTES = 32
WINDOW_SLOTS = WINDOW_BYTES // 2
BANK_BITS = 5  # 32 banks
WITHIN_SLOTS = 32  # the pre-bank index field is 5 bits


# ---------------------------------------------------------------------------
# Independent reference arithmetic (the spec's prose, not the DUT)
# ---------------------------------------------------------------------------


def _reference_push(keys):
    p = 0
    for k in keys:
        p = ((p << TAGE_INST_BITS) | (k & ((1 << TAGE_INST_BITS) - 1))) & (
            (1 << TAGE_PATH_BITS) - 1
        )
    return p


def _reference_fold(path, length):
    """XOR-fold the 10-bit slices of the most recent `length` bits.

    LSB = newest; the last partial slice is zero-extended.
    """
    h = 0
    for s in range((length + TAGE_INST_BITS - 1) // TAGE_INST_BITS):
        width = min(TAGE_INST_BITS, length - TAGE_INST_BITS * s)
        h ^= (path >> (TAGE_INST_BITS * s)) & ((1 << width) - 1)
    return h & ((1 << TAGE_INST_BITS) - 1)


def _reference_rotl10(value, amount):
    amount %= TAGE_INST_BITS
    if amount == 0:
        return value & 0x3FF
    return ((value << amount) | (value >> (TAGE_INST_BITS - amount))) & 0x3FF


def _reference_slot_fold(key):
    return slot_fold_for(32) if (key >> 1) & 1 else 0


def _reference_within(key, h_i):
    return ((key >> 2) ^ _reference_slot_fold(key) ^ h_i) % 32


def _reference_index(key, h_i):
    return (_reference_within(key, h_i) << BANK_BITS) | bank_field(key, 32, 2)


def _reference_base_index(key):
    return (((key >> 2) ^ _reference_slot_fold(key)) % 32 << BANK_BITS) | bank_field(
        key, 32, 2
    )


def _reference_tag(key, g_i):
    return ((key >> 2) ^ g_i) & 0xFFF


# ---------------------------------------------------------------------------
# Geometry constants (§1.6.2a §1 / §7.1)
# ---------------------------------------------------------------------------


def test_the_ladder_and_geometry_are_the_specs():
    assert TAGE_HIST_LENGTHS == [4, 8, 16, 32, 64, 128, 256, 400]
    assert TAGE_PATH_BITS == 400
    assert TAGE_INST_BITS == 10
    assert TAGE_BANKS == 32
    assert TAGE_TAGGED_TABLES == 1024
    assert TAGE_TAG_BITS == 12
    assert TAGE_PATH_MASK == (1 << 400) - 1


def test_the_ladder_has_one_length_per_tagged_table():
    assert len(TAGE_HIST_LENGTHS) == 8
    assert TAGE_HIST_LENGTHS == sorted(TAGE_HIST_LENGTHS)


# ---------------------------------------------------------------------------
# Path push (§1.6.2a §1)
# ---------------------------------------------------------------------------


def test_path_push_shifts_the_new_key_into_the_low_ten_bits():
    key = 0b10_1010_1010  # 10 bits
    assert path_push(0, key) == key


def test_path_push_keeps_only_the_low_ten_bits_of_the_key():
    # A last-2-byte key is at most 10 bits by construction; a wider value must
    # not leak into the path.
    assert path_push(0, 0x1_2345) == (0x2345 & 0x3FF)


def test_path_wraps_after_forty_branches():
    keys = [(0x100 + 2 * i) & 0x3FF for i in range(40)]
    p = 0
    for k in keys:
        p = path_push(p, k)
    assert p == _reference_push(keys)
    # The 41st push drops the oldest key and keeps the newest 40.
    p = path_push(p, 0x055)
    assert p == _reference_push(keys[1:] + [0x055])
    assert p & 0x3FF == 0x055
    # A one-bit-too-wide shift must not escape the 400-bit mask.
    assert path_push(TAGE_PATH_MASK, 0) == (
        (TAGE_PATH_MASK << TAGE_INST_BITS) & TAGE_PATH_MASK
    )


# ---------------------------------------------------------------------------
# Folds (§1.6.2a §1)
# ---------------------------------------------------------------------------


def test_four_and_eight_bit_folds_are_the_newest_key_bits():
    newest = 0b01_0101_0101
    p = path_push(path_push(0, 0x2AA), newest)
    assert path_fold(p, 4) == (newest & 0xF)
    assert path_fold(p, 8) == (newest & 0xFF)


def test_sixteen_bit_fold_xors_the_previous_keys_low_six_bits():
    prev = 0b10_1010_1010
    newest = 0b01_0101_0101
    p = path_push(path_push(0, prev), newest)
    expected = (newest & 0x3FF) ^ (prev & 0x3F)
    assert path_fold(p, 16) == expected


def test_every_ladder_length_matches_the_reference_fold():
    keys = [(0x2A0 + 7 * i) & 0x3FF for i in range(40)]
    p = _reference_push(keys)
    for length in TAGE_HIST_LENGTHS:
        assert path_fold(p, length) == _reference_fold(p, length)


def test_the_full_path_fold_is_the_xor_of_forty_slices():
    keys = [(0x321 + 29 * i) & 0x3FF for i in range(40)]
    p = _reference_push(keys)
    assert path_fold(p, 400) == _reference_fold(p, 400)


def test_path_folds_returns_the_eight_ladder_folds_in_order():
    keys = [(0x111 + 13 * i) & 0x3FF for i in range(40)]
    p = _reference_push(keys)
    folds = path_folds(p)
    assert len(folds) == 8
    for i, length in enumerate(TAGE_HIST_LENGTHS):
        assert folds[i] == _reference_fold(p, length)


# ---------------------------------------------------------------------------
# Rotation (§1.6.2a §1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("h", [0x000, 0x001, 0x155, 0x2AA, 0x3FF, 0x123])
def test_rotl10_rotates_inside_ten_bits(h):
    for i in range(8):
        assert rotl10(h, i) == _reference_rotl10(h, i)
        assert 0 <= rotl10(h, i) < (1 << 10)


# ---------------------------------------------------------------------------
# Bank, within, index, tag (§1.6.2a §2)
# ---------------------------------------------------------------------------


def test_the_bank_is_the_shared_contract_field():
    for key in [
        0x80000000 + 2 * i for i in range(16)
    ] + [
        0x80001002,
        0x80001006,
        0x8000200A,
        0x8020001E,
        0x80000000,
    ]:
        assert tage_bank(key) == bank_field(key, 32, 2)
        assert 0 <= tage_bank(key) < TAGE_BANKS


def test_sixteen_window_slots_use_sixteen_distinct_banks():
    for base in (0x80000000, 0x80000020, 0x80000040, 0x80001000):
        banks = {tage_bank(base + 2 * slot) for slot in range(WINDOW_SLOTS)}
        assert len(banks) == WINDOW_SLOTS


def test_the_bank_is_unchanged_by_history():
    key = 0x80000012
    h_a = 0x001
    h_b = 0x2AA
    assert tage_bank(key) == bank_field(key, 32, 2)
    assert (tage_index(key, h_a) & 0x1F) == (tage_index(key, h_b) & 0x1F)


def test_within_is_group_xor_slot_fold_xor_history():
    for key in [0x80000000, 0x80000002, 0x80000012, 0x80001006, 0x8000200A]:
        for h_i in (0x000, 0x001, 0x155, 0x2AA, 0x3FF):
            assert tage_within(key, h_i) == _reference_within(key, h_i)


def test_index_is_within_above_the_bank_field():
    for key in [0x80000000, 0x80000002, 0x80000012, 0x80001006]:
        for h_i in (0x000, 0x155, 0x3FF):
            idx = tage_index(key, h_i)
            assert idx == _reference_index(key, h_i)
            assert idx & 0x1F == tage_bank(key)


def test_base_index_uses_no_history():
    for key in [0x80000000, 0x80000002, 0x80000012, 0x80001006]:
        idx = tage_base_index(key)
        assert idx == _reference_base_index(key)
        assert idx & 0x1F == tage_bank(key)


def test_tag_is_twelve_bits_and_is_the_group_xor_rotated_fold():
    for key in [0x80000000, 0x80000002, 0x80000012, 0x80001006]:
        for i, length in enumerate(TAGE_HIST_LENGTHS):
            h = (key * 7 + length) & 0x3FF
            g = rotl10(h, i)
            tag = tage_tag(key, g)
            assert tag == _reference_tag(key, g)
            assert 0 <= tag < (1 << TAGE_TAG_BITS)


def test_the_slot_fold_separates_a_two_byte_pair_in_one_group():
    # §1.6.2a S21: the two slots of one 4-byte group differ in the fold term;
    # at 32 banks the bank field also distinguishes them, so the pair cannot
    # alias even before history is applied.
    a = 0x80001000  # 4-byte-aligned key: slot bit 0
    b = 0x80001002  # the 2-byte slot immediately after: slot bit 1
    assert (a >> 2) == (b >> 2)
    assert _reference_slot_fold(a) != _reference_slot_fold(b)
    assert tage_base_index(a) != tage_base_index(b)


def test_a_different_history_moves_the_within_field_not_the_bank():
    key = 0x80000012
    a = tage_index(key, 0x000)
    b = tage_index(key, 0x1FF)
    assert (a >> BANK_BITS) != (b >> BANK_BITS)
    assert (a & 0x1F) == (b & 0x1F)

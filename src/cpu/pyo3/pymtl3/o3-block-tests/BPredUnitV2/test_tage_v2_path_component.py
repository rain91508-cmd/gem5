"""TDD: TageV2CL path ownership and the stage-1/checkpoint image (TAGE-6c.2a).

The window read must use the lookahead P before the accepted FT's branch keys
are pushed; the stage-1 image carried by the result is that pre-advance fold
set.  The front advances only at finalize; a retry restores the lookahead from
the front; a squash restores both from the checkpoint and re-applies the
leading members + Z.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup  # noqa: E402

from o3.tage_v2_cl import (  # noqa: E402
    TAGE_BANKS,
    TAGE_BASE_ARRAY,
    PredSide,
    TageEntry,
    TageV2CL,
    checkpoint_alloc,
    corrective_path,
    path_folds,
    rotl10,
    tage_base_index,
    tage_index,
    tage_tag,
)

WINDOW_BASE = 0x80000000
KEYS = [WINDOW_BASE + 2 * s for s in range(16)]
KEY = KEYS[3]
P0 = 0x123456789ABCDEF
BRANCH_KEYS = [0x101, 0x202]


def make():
    dut = TageV2CL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def _set_path(dut, p):
    dut._state_path_front = p
    dut._state_path_lookahead = p
    dut._next_path_lookahead = p


def _install(dut, table, key, h_i, counter, useful=0):
    idx = tage_index(key, h_i[table])
    tag = tage_tag(key, rotl10(h_i[table], table))
    entry = TageEntry(valid=True, tag=tag, counter=counter, useful=useful)
    assert dut._tables.enqueue_atomic([(table, idx, entry)])
    assert dut._tables.drain(table, idx % TAGE_BANKS)
    return idx, entry


def _install_base(dut, key, value):
    idx = tage_base_index(key)
    assert dut._tables.enqueue_atomic([(TAGE_BASE_ARRAY, idx, value)])
    assert dut._tables.drain(TAGE_BASE_ARRAY, idx % TAGE_BANKS)
    return idx


def _push(p, keys):
    for key in keys:
        p = ((p << 10) | (key & 0x3FF)) & ((1 << 400) - 1)
    return p


# ---------------------------------------------------------------------------
# Stage-1 lookahead and the carried image
# ---------------------------------------------------------------------------


def test_window_at_path_uses_the_pre_advance_lookahead():
    dut = make()
    _set_path(dut, P0)
    h0 = path_folds(P0)
    _install(dut, 5, KEY, h0, counter=2, useful=2)
    _install_base(dut, KEY, 0)
    dut.window_at(KEYS, 16, BRANCH_KEYS, True)
    for _ in range(4):
        dut.sim_tick()
    result = dut.window_result()
    assert result is not None
    assert result.h_i == h0
    assert result.slots[3].provider.table == 5
    assert result.slots[3].provider.useful == 2
    assert dut._state_path_lookahead == _push(P0, BRANCH_KEYS)
    assert dut._state_path_front == P0


def test_two_windows_see_successive_lookahead_images():
    dut = make()
    _set_path(dut, P0)
    h0 = path_folds(P0)
    h1 = path_folds(_push(P0, BRANCH_KEYS))
    dut.window_at(KEYS, 16, BRANCH_KEYS, True)
    dut.sim_tick()
    dut.sim_tick()
    dut.window_at(KEYS, 16, BRANCH_KEYS, True)
    for _ in range(7):
        dut.sim_tick()
    first = dut.window_result()
    assert first is not None and first.h_i == h0
    second = None
    for _ in range(4):
        dut.sim_tick()
        second = dut.window_result()
        if second is not None:
            break
    assert second is not None and second.h_i == h1
    assert dut._state_path_front == P0


def test_finalize_path_advances_the_front_by_the_final_keys():
    dut = make()
    _set_path(dut, P0)
    dut.finalize_path(BRANCH_KEYS)
    dut.sim_tick()
    dut.sim_tick()
    assert dut._state_path_front == _push(P0, BRANCH_KEYS)
    assert dut._state_path_lookahead == P0


def test_retry_path_restores_the_lookahead_from_the_front():
    dut = make()
    _set_path(dut, P0)
    dut.window_at(KEYS, 16, BRANCH_KEYS, True)
    for _ in range(4):
        dut.sim_tick()
    assert dut._state_path_lookahead != dut._state_path_front
    dut.retry_path()
    dut.sim_tick()
    assert dut._state_path_lookahead == dut._state_path_front == P0


def test_checkpoint_image_is_the_pre_advance_front_and_its_folds():
    dut = make()
    _set_path(dut, P0)
    p, h = dut.checkpoint_image()
    assert p == P0
    assert h == path_folds(P0)
    dut.finalize_path(BRANCH_KEYS)
    dut.sim_tick()
    dut.sim_tick()
    p2, h2 = dut.checkpoint_image()
    assert p2 == _push(P0, BRANCH_KEYS)
    assert h2 == path_folds(p2)


def test_squash_path_restores_both_registers_to_the_corrective_path():
    dut = make()
    _set_path(dut, P0)
    ckpt = checkpoint_alloc(P0, 0)
    expected = corrective_path(ckpt, [0x101], 0x202)
    dut.squash_path(ckpt, [0x101], 0x202)
    dut.sim_tick()
    assert dut._state_path_front == expected
    assert dut._state_path_lookahead == expected
    p, h = dut.checkpoint_image()
    assert p == expected
    assert h == path_folds(expected)

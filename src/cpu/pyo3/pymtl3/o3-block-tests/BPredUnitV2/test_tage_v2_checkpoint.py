"""TDD: TAGE v2 checkpoint and path lifecycle — BPU §1.6.2a §§3/6/7.

The checkpoint carries raw P and H_i.  The H_i is the pre-window image the
resolve reads; raw P is the corrective's restore base.  The front path
advances only at finalize; the lookahead advances at stage 1; a retry restores
the lookahead from the front; a corrective restores the front from the
checkpoint and re-applies the row's leading members + Z.
"""

from o3.tage_v2_cl import (
    TAGE_CKPT_BITS,
    TAGE_CKPT_STORE_BITS,
    TAGE_NUM_TABLES,
    PredSide,
    SlotPrediction,
    TageCheckpoint,
    TageEntry,
    TageTables,
    PathHistory,
    checkpoint_alloc,
    checkpoint_terminal,
    corrective_path,
    path_folds,
    rotl10,
    select_slot,
    tage_index,
    tage_tag,
)

P0 = 0x123456789ABCDEF  # an arbitrary 400-bit path image
GHR = 0xABCDE
KEYS = [0x80000000 + 2 * s for s in range(16)]
H_I = tuple((0x100 + 0x11 * i) & 0x3FF for i in range(8))


def _ref_push(p, key):
    return ((p << 10) | (key & 0x3FF)) & ((1 << 400) - 1)


def _ref_push_many(p, keys):
    for key in keys:
        p = _ref_push(p, key)
    return p


# ---------------------------------------------------------------------------
# Payload
# ---------------------------------------------------------------------------


def test_the_payload_is_568_bits_rounded_to_576():
    assert TAGE_CKPT_BITS == 400 + 80 + 20 + 28 + 28 + 1 + 11 == 568
    assert TAGE_CKPT_STORE_BITS == 576


def test_allocation_carries_raw_p_h_i_and_ghr():
    ckpt = checkpoint_alloc(P0, GHR)
    assert ckpt.p == P0
    assert ckpt.h_i == path_folds(P0)
    assert ckpt.ghr == GHR
    assert ckpt.valid is True
    # The terminal fields are not written until stage 4.
    assert ckpt.provider.tagged is False
    assert ckpt.alternate.tagged is False
    assert ckpt.sat == 0


def test_allocation_rejects_an_overwide_path_h_i_or_ghr():
    try:
        checkpoint_alloc(1 << 400, GHR)
    except ValueError:
        pass
    else:
        raise AssertionError("over-wide P accepted")
    try:
        TageCheckpoint(p=P0, h_i=(1 << 10,) + tuple([0] * 7), ghr=GHR)
    except ValueError:
        pass
    else:
        raise AssertionError("over-wide H_i accepted")
    try:
        checkpoint_alloc(P0, 1 << 20)
    except ValueError:
        pass
    else:
        raise AssertionError("over-wide GHR accepted")


def test_stage_4_writes_terminal_fields_only():
    ckpt = checkpoint_alloc(P0, GHR)
    provider = PredSide(True, 5, 123, 0xABC, 2)
    alternate = PredSide.base()
    slot = SlotPrediction(
        value=2,
        provider=provider,
        alternate=alternate,
        sat=True,
        base_pred=1,
        base_index=77,
    )
    out = checkpoint_terminal(ckpt, slot)
    assert out.provider is provider
    assert out.alternate is alternate
    assert out.sat == 1
    assert out.base_pred == 1
    assert out.base_index == 77
    assert out.p == ckpt.p
    assert out.h_i == ckpt.h_i
    assert out.ghr == ckpt.ghr


# ---------------------------------------------------------------------------
# H0 reader: the resolve reads the checkpoint image, not the live path
# ---------------------------------------------------------------------------


def test_the_checkpoint_h_i_is_the_pre_window_image_and_the_live_folds_differ():
    history = PathHistory(P0)
    ckpt = history.checkpoint(GHR)
    history.stage1([0x123])
    history.finalize([0x123])
    live_folds = path_folds(history.front_p)
    assert ckpt.h_i == path_folds(P0)
    assert ckpt.h_i != live_folds
    key = KEYS[0]
    for table in range(8):
        if tage_index(key, ckpt.h_i[table]) != tage_index(key, live_folds[table]):
            break
    else:
        raise AssertionError("the path change moved no table's index")
    # The checkpoint image indexes the table the predict read used.
    tables = TageTables()
    idx = tage_index(key, ckpt.h_i[table])
    tag = tage_tag(key, rotl10(ckpt.h_i[table], table))
    entry = TageEntry(valid=True, tag=tag, counter=2, useful=0)
    assert tables.enqueue_atomic([(table, idx, entry)])
    assert tables.drain(table, idx % 32)
    assert select_slot(tables, key, ckpt.h_i).provider.table == table
    assert tage_index(key, live_folds[table]) != idx


# ---------------------------------------------------------------------------
# Corrective restore
# ---------------------------------------------------------------------------


def test_the_corrective_restores_raw_p_and_reapplies_the_leading_members_and_z():
    ckpt = checkpoint_alloc(P0, GHR)
    leading = [0x111, 0x222]
    z = 0x333
    expected = _ref_push_many(P0, leading + [z])
    assert corrective_path(ckpt, leading, z) == expected


def test_the_corrective_reproduces_the_path_the_predict_used():
    history = PathHistory(P0)
    leading = [0x0A1, 0x0B2]
    z = 0x0C3
    history.stage1(leading + [z])
    ckpt = checkpoint_alloc(P0, GHR)
    assert corrective_path(ckpt, leading, z) == history.lookahead_p


# ---------------------------------------------------------------------------
# Front / lookahead
# ---------------------------------------------------------------------------


def test_stage_one_advances_only_the_lookahead():
    history = PathHistory(P0)
    history.stage1([0x101, 0x202])
    assert history.front_p == P0
    assert history.lookahead_p == _ref_push_many(P0, [0x101, 0x202])


def test_finalize_advances_the_front_and_leaves_the_lookahead():
    history = PathHistory(P0)
    history.stage1([0x101, 0x202])
    look = history.lookahead_p
    history.finalize([0x101, 0x202])
    assert history.front_p == look
    assert history.lookahead_p == look


def test_a_retry_restores_the_lookahead_from_the_front():
    history = PathHistory(P0)
    history.stage1([0x101])
    history.finalize([0x101])
    history.stage1([0x202])  # a younger window
    assert history.lookahead_p != history.front_p
    history.retry_restore()
    assert history.lookahead_p == history.front_p == _ref_push(P0, 0x101)


def test_a_squash_restores_front_and_lookahead_to_the_corrective_path():
    history = PathHistory(P0)
    history.stage1([0x101, 0x202])
    history.finalize([0x101, 0x202])
    ckpt = checkpoint_alloc(P0, GHR)
    history.squash_restore(ckpt, [0x101], 0x202)
    expected = _ref_push_many(P0, [0x101, 0x202])
    assert history.front_p == expected
    assert history.lookahead_p == expected


def test_the_checkpoint_path_is_the_pre_advance_front():
    history = PathHistory(P0)
    history.stage1([0x101, 0x202])
    ckpt = history.checkpoint(GHR)  # before finalize
    history.finalize([0x101, 0x202])
    assert ckpt.p == P0
    assert history.front_p == _ref_push_many(P0, [0x101, 0x202])

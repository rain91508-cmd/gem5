"""TDD: TAGE-6c.3a — the L1-owned checkpoint payload for the TAGE engine.

The L1 store allocates the entry at the ANB entry-alloc path with the H0 GHR
(unchanged).  At the same finalize, the TAGE's stage 4 completes the entry:
the pre-window raw `P`, its `H_i` image, and the stage-3 terminal map.  The
resolve (6c.3b) and the commit-squash restore (6c.3c) read that entry; this
file pins only its shape and contents.

The entry keeps the gshare-compatible `(valid, ghr)` prefix and appends the
map, so `chkpt_ghr_at` and every gshare/bimodal path stay bit-identical.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from test_bpred_unit_v2_cl import mk_rec, predict, predict_armed  # noqa: E402
from test_bpu_v6_cpred_l2 import (  # noqa: E402
    KEY_TERMINAL,
    SLOT_TERMINAL,
    TGT_TERMINAL,
    WBASE,
    build,
    install_both,
    seed_l1,
    settle,
)

from o3.tage_v2_cl import (  # noqa: E402
    TAGE_BANKS,
    TageEntry,
    path_folds,
    path_push,
    rotl10,
    tage_index,
    tage_tag,
)


def _seed_provider(b, key, counter, image_p=0):
    """A tagged entry at the window image `folds(image_p)` in table 7."""
    h = path_folds(image_p)
    table = 7
    idx = tage_index(key, h[table])
    tag = tage_tag(key, rotl10(h[table], table))
    assert b.cpred_l2._tables.enqueue_atomic(
        [(table, idx, TageEntry(valid=True, tag=tag, counter=counter, useful=1))]
    )
    assert b.cpred_l2._tables.drain(table, idx % TAGE_BANKS)
    return table, idx, tag


def _payload_at(b, ckpt_idx):
    """The stored entry's (ghr, map); the map is the TAGE checkpoint."""
    entry = b.cpred.chkpt_get_by_index(ckpt_idx)
    assert entry is not None and entry.valid, (
        "the row's checkpoint is not live"
    )
    assert entry.ckpt is not None, (
        "the TAGE finalize must complete the (valid, ghr) entry with "
        f"its map; got {entry!r}"
    )
    return entry.ghr, entry.ckpt


def test_the_finalize_writes_the_pre_window_path_and_the_terminal_map():
    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    # The L1 provisional terminal is the resident taken member (slot 6); the
    # TAGE provider at the same key is saturated taken, so the stage-3 sample
    # and the terminal map are concrete.
    seed_l1(b, KEY_TERMINAL, 3)
    table, idx, tag = _seed_provider(b, KEY_TERMINAL, 3)
    settle(b, extra=0)
    assert predict_armed(
        b, WBASE, [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)]
    ).valid
    settle(b, extra=2)

    row = b.hist_get_by_index(b._state_cur_bb_idx[0])
    ghr, ckpt = _payload_at(b, row.ckpt_idx)
    assert ghr == 0
    assert ckpt.ghr == 0, "the payload carries the accept-time H0 (I1)"
    assert ckpt.p == 0, "the first window's pre-image is the initial front"
    assert tuple(ckpt.h_i) == path_folds(0), (
        "the stored H_i is not the pre-window image's folds"
    )
    assert ckpt.provider.tagged is True
    assert ckpt.provider.table == table
    assert ckpt.provider.index == idx
    assert ckpt.provider.tag == tag
    assert ckpt.sat == 1, (
        "the stage-3 saturation sample in the row's direction must ride the map"
    )
    # The map must survive the gshare-compatible reader.
    assert b.cpred_chkpt_ghr(0, row.ckpt_idx) == 0


def test_a_resolve_trains_the_tage_at_the_rows_checkpoint_image():
    """6c.3b: the resolve's event names the row's checkpoint (`ckpt_idx`), and
    the TAGE reads THAT map's `H_i`.  The first window's image is `folds(0)`;
    after its finalize the live front is `folds(push(0, key))`, so a train at
    the live image would miss the seeded provider and only step the base.
    """
    from test_bpu_v2_resolve_train import resolve_only
    from test_bpu_v6_cpred_l2 import PC_TERMINAL, l1_index

    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    seed_l1(b, KEY_TERMINAL, 3)
    table, idx, _tag = _seed_provider(b, KEY_TERMINAL, 3)
    settle(b, extra=0)
    assert predict_armed(
        b, WBASE, [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)]
    ).valid
    settle(b, extra=2)
    row = b.hist_get_by_index(b._state_cur_bb_idx[0])
    assert row is not None and row.ckpt_idx >= 0

    resolve_only(
        b,
        b._state_cur_bb_idx[0],
        PC_TERMINAL,
        target=TGT_TERMINAL,
        taken=False,
        inst_size=1,
        mispredict=True,
    )
    settle(b, extra=2)

    assert b.get_perf()["cpred_l2_train_writes"] == 1
    assert b.get_perf()["cpred_l2_train_skid_full"] == 0, (
        "the TAGE refused a train its 4-entry buffers should have taken"
    )
    assert b.cpred_l2.counter_at(KEY_TERMINAL, path_folds(0)) == 2, (
        "the provider was not stepped at the checkpoint's H_i image; a train "
        "at the live front image would leave it at 3 and move only the base"
    )
    assert b.cpred_l2._tables.read_tagged(table, idx).counter == 2
    assert b.cpred._state_counters[l1_index(KEY_TERMINAL, 0)] == 2, (
        "the L1 leg did not train at the row's checkpoint image"
    )


def test_a_refused_tage_train_is_held_and_reoffered():
    """D5: a counter occurrence refused by the bank buffers is held, never
    dropped.  The provider's bank is filled to its 4-entry depth; the adapter
    call then stores the event, and the next pass re-offers it and lands it.
    """
    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    seed_l1(b, KEY_TERMINAL, 3)
    table, idx, _tag = _seed_provider(b, KEY_TERMINAL, 3)
    settle(b, extra=0)
    assert predict_armed(
        b, WBASE, [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)]
    ).valid
    settle(b, extra=2)
    row = b.hist_get_by_index(b._state_cur_bb_idx[0])
    payload = _payload_at(b, row.ckpt_idx)[1]
    assert payload.provider.table == table

    bank = idx % TAGE_BANKS
    within = idx >> 5
    for k in range(4):
        other = (((within + 1 + k) % 32) << 5) | bank
        assert b.cpred_l2._tables.enqueue_atomic(
            [(table, other, TageEntry(valid=True, tag=k + 1))]
        )
    # Direct adapter call (between ticks): the bank is still full, so the TAGE
    # refuses and the event must be parked, not counted as a lost write.
    b.train_both_tables(KEY_TERMINAL, False, row.ckpt_idx, False)
    assert b._next_pending_tage_train[0] is not None, (
        "a refused TAGE train was dropped instead of held"
    )
    assert b._next_cpred_l2_train_writes == 0
    b.sim_tick()
    assert b._next_pending_tage_train[0] is None, (
        "the held event was not re-offered on the next pass"
    )
    settle(b, extra=6)
    assert b.get_perf()["cpred_l2_train_writes"] == 1
    assert b.cpred_l2.counter_at(KEY_TERMINAL, payload.h_i) == 2, (
        "the re-offered event did not step the provider at the checkpoint image"
    )


def test_a_corrective_restores_the_tage_path_from_the_anchor_map():
    """6c.3c: a type-1 squash restores raw P from the anchor's map and
    re-applies the row's leading resident keys + Z.  With a two-member window
    and Z = the interior member (slot 4), the restored path is
    `push(P=0, z_key)`, NOT the post-finalize `push(k_int, k_term)`.
    """
    from test_bpu_v2_btb_install import correct
    from test_bpu_v6_cpred_l2 import (
        KEY_INTERIOR,
        PC_INTERIOR,
        SLOT_INTERIOR,
        TGT_INTERIOR,
        l1_index,
    )

    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    install_both(b, KEY_INTERIOR, TGT_INTERIOR)
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    # The interior member is NOT taken (it is before the terminal and stays in
    # the path); the later record is the taken terminal, so the post-finalize
    # path contains BOTH keys and a squash at the interior differs from it.
    i_term = l1_index(KEY_TERMINAL, 0)
    b.cpred._state_counters[i_term] = 3
    b.cpred._next_counters[i_term] = 3
    _seed_provider(b, KEY_TERMINAL, 3, image_p=0)
    settle(b, extra=0)
    assert predict_armed(
        b,
        WBASE,
        [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ],
    ).valid
    settle(b, extra=2)
    post = path_push(path_push(0, KEY_INTERIOR), KEY_TERMINAL)
    assert b.cpred_l2._state_path_front == post, (
        "precondition: both resident members advanced the path at finalize"
    )

    correct(
        b,
        b._state_cur_bb_idx[0],
        PC_INTERIOR,
        TGT_INTERIOR,
        True,
    )
    settle(b, extra=2)
    want = path_push(0, KEY_INTERIOR)
    assert b.cpred_l2._state_path_front == want, (
        "the corrective did not restore the anchor map's raw P and re-apply "
        "the leading members + Z"
    )
    assert b.cpred_l2._state_path_lookahead == want


def test_the_tage_path_stops_at_the_terminal():
    """§3.1 step 5: the FT is truncated at its terminal, so records after it
    are dead.  A window whose interior member (slot 4) is the taken terminal
    and whose later record (slot 6) is not-taken must advance P by the interior
    key ONLY, at accept and at finalize alike.
    """
    from test_bpu_v6_cpred_l2 import (
        KEY_INTERIOR,
        SLOT_INTERIOR,
        TGT_INTERIOR,
        l1_index,
    )

    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    install_both(b, KEY_INTERIOR, TGT_INTERIOR)
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    i_int = l1_index(KEY_INTERIOR, 0)
    b.cpred._state_counters[i_int] = 3
    b.cpred._next_counters[i_int] = 3
    # The post-terminal record is not-taken in both tables (default), so L2's
    # terminal is the interior slot and the triple agrees.
    _seed_provider(b, KEY_INTERIOR, 3, image_p=0)
    settle(b, extra=0)
    assert predict_armed(
        b,
        WBASE,
        [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ],
    ).valid
    want = path_push(0, KEY_INTERIOR)
    dead = path_push(want, KEY_TERMINAL)
    # The accept leg advances the LOOKAHEAD two ticks before this window's
    # finalize; the post-terminal record must be absent there too.
    for _ in range(2):
        b.sim_tick()
    assert b.cpred_l2._state_path_lookahead == want, (
        "the accept leg advanced the lookahead with a post-terminal record: "
        f"got {b.cpred_l2._state_path_lookahead:#x}"
    )
    settle(b, extra=2)
    assert b.cpred_l2._state_path_front == want, (
        "the post-terminal record entered the TAGE path: the FT ends at its "
        f"terminal, so P must be {want:#x}, not {dead:#x}"
    )


def test_a_later_row_stores_the_front_advanced_by_the_earlier_row():
    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    seed_l1(b, KEY_TERMINAL, 3)
    _seed_provider(b, KEY_TERMINAL, 3)
    assert predict_armed(
        b, WBASE, [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)]
    ).valid
    settle(b, extra=2)

    # The first finalize pushed one taken bit, so the second window's L1 read
    # uses GHR=1; seed that image too or the provisional terminal is empty and
    # the TAGE's own terminal becomes a shape retry.
    from test_bpu_v6_cpred_l2 import l1_index

    i1 = l1_index(KEY_TERMINAL, 1)
    b.cpred._state_counters[i1] = 3
    b.cpred._next_counters[i1] = 3
    advanced = path_push(0, KEY_TERMINAL)
    _seed_provider(b, KEY_TERMINAL, 3, image_p=advanced)
    assert predict(b, WBASE, [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)]).valid
    settle(b, extra=2)

    row = b.hist_get_by_index(b._state_cur_bb_idx[0])
    _ghr, ckpt = _payload_at(b, row.ckpt_idx)
    assert ckpt.p == advanced, (
        "the second window's checkpoint P is not the front the first finalize "
        "advanced to"
    )
    assert tuple(ckpt.h_i) == path_folds(advanced)
    assert ckpt.provider.tagged is True, (
        "the second window's stage-3 map was not taken at its own path image"
    )

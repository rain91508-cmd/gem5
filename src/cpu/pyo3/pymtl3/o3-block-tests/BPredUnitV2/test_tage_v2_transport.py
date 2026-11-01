"""TDD: TAGE-6c.2b — the BPU accept/result transport.

A window is accepted at `predict_ft`, the TAGE read is issued after the same
cycle's finalize (so a held stage-3 result is released first), the finalize
consumes the result and advances the TAGE front with the FT's final member
keys.  The L1 checkpoint payload and the TAGE train are 6c.3.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from test_bpred_unit_v2_cl import mk_rec, predict, predict_armed  # noqa: E402
from test_bpu_v6_cpred_l2 import (  # noqa: E402
    SLOT_TERMINAL,
    TGT_TERMINAL,
    WBASE,
    KEY_TERMINAL,
    build,
    settle,
)


def _push(path, key):
    return ((path << 10) | (key & 0x3FF)) & ((1 << 400) - 1)


def test_a_tage_window_flows_accept_to_finalize():
    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    records = [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)]
    resp = predict_armed(b, WBASE, records)
    assert resp.valid
    settle(b, extra=2)
    tage = b.cpred_l2
    assert tage._state_accept_seq == 1
    assert tage._state_stage3_valid is False
    assert tage._state_path_front == _push(0, KEY_TERMINAL)
    assert tage._state_path_lookahead == _push(0, KEY_TERMINAL)


def test_a_branch_less_window_still_consumes_its_tage_result():
    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    resp = predict_armed(b, WBASE, [])
    assert resp.valid
    settle(b, extra=2)
    tage = b.cpred_l2
    assert tage._state_accept_seq == 1
    assert tage._state_stage3_valid is False
    assert tage._state_path_front == 0


def test_a_squash_flushes_the_tage_pipeline_before_the_next_accept():
    """BAC's squash voids the BPU's in-flight ring (`void_inflight`).  Every
    window the TAGE has accepted but not delivered belongs to that dead ring,
    so the TAGE pipeline must die with it.

    At `predict_latency = 4` the OLDEST result arrives exactly on its own
    finalize cycle, so a stale result can only be stranded by a YOUNGER
    window: A finalizes normally, B is still in the TAGE when the squash
    kills the ring, and the post-squash C must not be handed B's result.

    The witness is a tagged entry seeded at C's path image only: with its own
    result the slot disagrees with L1 (count 1); with B's stale result it
    reads the base (0) and agrees (count 0).
    """
    from o3.tage_v2_cl import (
        TAGE_BANKS,
        TageEntry,
        path_folds,
        rotl10,
        tage_index,
        tage_tag,
    )

    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    records = [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)]
    # A and B back to back.  A is accepted first and finalizes in the 4th
    # tick; B is one cycle behind, so after that tick B's result is HELD in
    # stage 3 with the squash landing on it.
    assert predict_armed(b, WBASE, records).valid
    b.sim_tick()
    assert predict(b, WBASE, records).valid
    for _ in range(3):
        b.sim_tick()
    tage = b.cpred_l2
    assert tage._state_stage3_valid is True, (
        "precondition: B's result must be held for the squash to strand"
    )
    assert tage._state_accept_seq == 2
    # C's path image is A's + B's accept keys on the lookahead; B's was A's
    # alone.  Seed the longest table at C's image: only C's own read matches.
    k = KEY_TERMINAL
    lookahead_b = _push(0, k)
    lookahead_c = _push(lookahead_b, k)
    h_c = path_folds(lookahead_c)
    table = 7
    idx = tage_index(k, h_c[table])
    tag = tage_tag(k, rotl10(h_c[table], table))
    assert tage._tables.enqueue_atomic(
        [(table, idx, TageEntry(valid=True, tag=tag, counter=2))]
    )
    assert tage._tables.drain(table, idx % TAGE_BANKS)
    # BAC's squash is one pass; the next window is predicted in a later one
    # (the void's ring clear drops anything buffered in its own pass).
    b.void_inflight(0)
    b.sim_tick()
    assert predict(b, WBASE, records).valid
    dis0 = b.get_perf()["member_disagreements"]
    settle(b, extra=3)
    assert tage._state_accept_seq == 3, (
        "the post-squash window was not accepted"
    )
    assert b.get_perf()["member_disagreements"] == dis0 + 1, (
        "the post-squash finalize read stale TAGE slots: C's own result says "
        "TAKEN (seeded at C's path image) while L1 says not-taken"
    )


def test_a_retry_drops_the_younger_window_it_kills():
    """A §3.9 retry kills w and every younger window.  BAC runs before the
    BPU's finalize, so the younger window's `predict_ft` has already buffered
    its TAGE accept in this pass; issuing it after the retry would leave a
    result for a window the ring no longer holds, and the next finalize would
    read it in place of its own.

    The retry is forced the canonical way: L2 flips the interior member to
    TAKEN while L1's provisional terminal is the later one (shape retry).
    """
    from o3.tage_v2_cl import (
        TAGE_BANKS,
        TageEntry,
        path_folds,
        rotl10,
        tage_index,
        tage_tag,
    )
    from test_bpu_v6_cpred_l2 import (
        KEY_INTERIOR,
        SLOT_INTERIOR,
        TGT_INTERIOR,
        install_both,
        seed_l1,
    )

    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    install_both(b, KEY_INTERIOR, TGT_INTERIOR)
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    # L1: interior not-taken, terminal taken -> provisional terminal = slot 6.
    seed_l1(b, KEY_INTERIOR, 0)
    seed_l1(b, KEY_TERMINAL, 3)
    settle(b, extra=0)
    # The TAGE's first window reads the zero path image; seed the interior
    # member TAKEN there so L2's terminal becomes slot 4 -> shape retry.
    tage = b.cpred_l2
    h0 = path_folds(0)
    table = 7
    idx = tage_index(KEY_INTERIOR, h0[table])
    tag = tage_tag(KEY_INTERIOR, rotl10(h0[table], table))
    assert tage._tables.enqueue_atomic(
        [(table, idx, TageEntry(valid=True, tag=tag, counter=2))]
    )
    assert tage._tables.drain(table, idx % TAGE_BANKS)
    records = [
        mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
        mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
    ]
    assert predict_armed(b, WBASE, records).valid
    for _ in range(3):
        b.sim_tick()
    # The younger window is buffered in the SAME pass as w's retry finalize:
    # its accept must die with the ring, not be issued after the flush.
    assert predict(b, WBASE, records).valid
    b.sim_tick()
    b.sim_tick()
    assert b.get_perf()["retry_shape"] == 1, (
        "precondition: the interior flip must be a shape retry"
    )
    assert tage._state_accept_seq == 1, (
        "the retry's younger window was still accepted by the TAGE; its "
        "result has no ring entry and would be handed to the next finalize"
    )
    assert b._pending_tage_req[0] is None


def test_the_accept_gate_refuses_when_a_full_pipe_cannot_be_drained():
    """The accept is issued after the finalize, so a full TAGE pipe is
    admissible only when this pass's finalize will consume its held result:
    the eldest window must be due AND the finalize must not stall on the terms
    it will test (FTQ full / no entry coverage).  The composed benchmarks found
    the missing stall term (memcpy/median asserted at `window_at.rdy`).
    """
    from o3.tage_v2_cl import path_folds

    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    tage = b.cpred_l2
    h0 = path_folds(0)
    for _ in range(3):
        assert tage.window_at.rdy()
        tage.window_at([0] * 16, 16, h0)
        b.sim_tick()
    b.sim_tick()
    assert tage.window_at.rdy() is False, (
        "precondition: the pipeline must be full for the gate to matter"
    )
    # The eldest window: age 2 now (next pass ages it to 3, still not due).
    b._state_inflight_occupancy[0] = 3
    b._state_inflight_head[0] = 0
    b._state_inflight_age[0][0] = 2
    b._pending_ftq_full[0] = False
    assert b.tage_accept_admissible(0) is False, (
        "a full pipe with no due finalize was admitted"
    )
    b._state_inflight_age[0][0] = 3
    assert b.tage_accept_admissible(0) is True, (
        "the due finalize would free the held result but the accept was refused"
    )
    b._pending_ftq_full[0] = True
    assert b.tage_accept_admissible(0) is False, (
        "a due finalize that will STALL does not free the pipe; the accept "
        "must be refused"
    )
    b._pending_ftq_full[0] = False
    assert b.tage_accept_admissible(0) is True


@pytest.mark.xfail(
    reason=(
        "The block test issues predict_ft after the BPU's up_process; the "
        "composed order is BAC.up_tick (predict) BEFORE bpu.up_process.  The "
        "due gate depends on that order, so this pin belongs to the composed "
        "TAGE test (6c.4), not the block harness."
    ),
    strict=True,
)
def test_the_tage_accept_is_due_gated():
    b = build(cfg_cpred_l2_type="TAGE", cfg_predict_latency=4)
    # One request per cycle fills the ring; no BTB arming is needed for the
    # branch-less window.  The last request is not ticked yet.
    for i in range(3):
        assert predict(b, WBASE, []).valid
        if i < 2:
            b.sim_tick()
    # Three windows in flight, the eldest two cycles from its finalize: the 4th
    # accept must be refused at the level.
    print("DBG1", b._state_inflight_occupancy[0], b._state_inflight_head[0],
          b._state_inflight_age[0][:4], b._pending_inflight_count[0],
          b.predict_ft.rdy(), b._state_inflight[0])
    assert b.predict_ft.rdy() is False
    # One tick puts the eldest one cycle from its finalize; the level opens and
    # the 4th is accepted; its TAGE read runs after that finalize.
    b.sim_tick()
    assert b.predict_ft.rdy() is True
    assert predict(b, WBASE, []).valid
    b.sim_tick()
    assert b.cpred_l2._state_accept_seq == 4

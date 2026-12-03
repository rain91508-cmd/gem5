"""TDD: TageV2CL — the CL wrapper and the four-stage result handshake.

Stage 1 (accept+index) and stage 2 (read) and stage 3 (select) are internal
pipeline stages; the BPU's finalize is stage 4.  A result is held until the
caller consumes it; a full pipeline lowers `window_at.rdy()`.  One training
event per cycle is planned against the current tables and enqueued atomically
at the next edge.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup  # noqa: E402

from o3.tage_v2_cl import (  # noqa: E402
    TAGE_BANKS,
    TAGE_BASE_ARRAY,
    PredSide,
    TageCheckpoint,
    TageEntry,
    TageV2CL,
    rotl10,
    tage_base_index,
    tage_index,
    tage_tag,
)

WINDOW_BASE = 0x80000000
KEYS = [WINDOW_BASE + 2 * s for s in range(16)]
H_I = tuple((0x100 + 0x11 * i) & 0x3FF for i in range(8))
KEY = KEYS[3]


def make(ckpt_reader=None):
    if ckpt_reader is None:
        ckpt_reader = lambda tid, idx: TageCheckpoint(0, H_I, 0)
    dut = TageV2CL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.chkpt_reader.method = ckpt_reader
    dut.chkpt_reader.rdy.method = lambda: True
    return dut


def _install(dut, table, key, counter, useful=0):
    idx = tage_index(key, H_I[table])
    tag = tage_tag(key, rotl10(H_I[table], table))
    entry = TageEntry(valid=True, tag=tag, counter=counter, useful=useful)
    assert dut._tables.enqueue_atomic([(table, idx, entry)])
    assert dut._tables.drain(table, idx % TAGE_BANKS)
    return idx, entry


def _install_base(dut, key, value):
    idx = tage_base_index(key)
    assert dut._tables.enqueue_atomic([(TAGE_BASE_ARRAY, idx, value)])
    assert dut._tables.drain(TAGE_BASE_ARRAY, idx % TAGE_BANKS)
    return idx


# ---------------------------------------------------------------------------
# Result latency and handshake
# ---------------------------------------------------------------------------


def test_a_window_result_arrives_after_the_pipeline():
    dut = make()
    for s, key in enumerate(KEYS):
        _install_base(dut, key, s % 4)
    dut.window_at(KEYS, 16, H_I)
    assert dut.window_result() is None
    for _ in range(3):
        dut.sim_tick()
    assert dut.window_result() is None
    dut.sim_tick()
    result = dut.window_result()
    assert result is not None
    assert result.in_flight_id == 0
    assert [slot.value for slot in result.slots] == [s % 4 for s in range(16)]


def test_consecutive_windows_arrive_in_order():
    dut = make()
    for s, key in enumerate(KEYS):
        _install_base(dut, key, s % 4)
    pending = 0
    results = []
    for _ in range(12):
        result = dut.window_result()
        if result is not None:
            results.append(result.in_flight_id)
        if pending < 4 and dut.window_at.rdy():
            dut.window_at(KEYS, 16, H_I)
            pending += 1
        dut.sim_tick()
    assert results == [0, 1, 2, 3]


def test_a_held_result_fills_the_pipeline_and_lowers_rdy():
    dut = make()
    for _ in range(3):
        assert dut.window_at.rdy()
        dut.window_at(KEYS, 16, H_I)
        dut.sim_tick()
    dut.sim_tick()
    assert dut.window_result.rdy() is True
    assert dut.window_at.rdy() is False
    result = dut.window_result()
    assert result is not None and result.in_flight_id == 0
    assert dut.window_at.rdy() is True


def test_the_result_carries_the_terminal_provider_snapshot():
    dut = make()
    _install(dut, 5, KEY, counter=2, useful=2)
    _install_base(dut, KEY, 0)
    dut.window_at(KEYS, 16, H_I)
    for _ in range(4):
        dut.sim_tick()
    result = dut.window_result()
    slot = result.slots[3]  # KEY is KEYS[3]
    assert slot.provider.tagged is True
    assert slot.provider.table == 5
    assert slot.provider.useful == 2
    assert slot.value == 2


# ---------------------------------------------------------------------------
# Combinational query and training
# ---------------------------------------------------------------------------


def test_counter_at_reads_the_selected_value():
    dut = make()
    _install(dut, 5, KEY, counter=2)
    _install_base(dut, KEYS[0], 3)
    assert dut.counter_at(KEY, H_I) == 2
    assert dut.counter_at(KEYS[0], H_I) == 3


def test_a_train_request_updates_the_provider_and_base():
    dut = make()
    idx, _ = _install(dut, 5, KEY, counter=2)
    base_idx = _install_base(dut, KEY, 0)
    assert dut.train_req(KEY, 1, 1, False) is True
    dut.sim_tick()
    assert dut.counter_at(KEY, H_I) == 3
    assert dut._tables.read_base(base_idx) == 1


def test_a_refused_train_changes_nothing_and_succeeds_after_a_drain():
    dut = make()
    idx, _ = _install(dut, 5, KEY, counter=2)
    _install_base(dut, KEY, 0)
    # Fill table 7's target bank with four other cells.
    idx7 = tage_index(KEY, H_I[7])
    bank = idx7 % TAGE_BANKS
    within = idx7 >> 5
    for k in range(4):
        other = (((within + 1 + k) % 32) << 5) | bank
        assert dut._tables.enqueue_atomic(
            [(7, other, TageEntry(valid=True, tag=k))]
        )
    assert dut.train_req(KEY, 0, 1, False) is False
    assert dut.counter_at(KEY, H_I) == 2
    dut.sim_tick()  # the component drains one cell per bank
    assert dut.train_req(KEY, 0, 1, False) is True
    dut.sim_tick()
    assert dut.counter_at(KEY, H_I) == 1


def test_a_train_indexes_at_the_checkpoints_h_i_image():
    """I1: the event's image is the map's `H_i`, not any live/stale one.  The
    provider is seeded at the checkpoint image only, so a train at a different
    image would leave it untouched and move only the base.
    """
    h_b = tuple((0x55 + 0x22 * i) & 0x3FF for i in range(8))
    ckpt = TageCheckpoint(0, h_b, 0)
    dut = make(lambda tid, idx: ckpt)
    table = 5
    idx = tage_index(KEY, h_b[table])
    tag = tage_tag(KEY, rotl10(h_b[table], table))
    assert dut._tables.enqueue_atomic(
        [(table, idx, TageEntry(valid=True, tag=tag, counter=2))]
    )
    assert dut._tables.drain(table, idx % TAGE_BANKS)
    assert dut.train_req(KEY, 1, 0, False) is True
    dut.sim_tick()
    assert dut.counter_at(KEY, h_b) == 3, (
        "the train did not step the provider at the checkpoint's H_i image"
    )
    assert dut.counter_at(KEY, H_I) == 1, (
        "the train also reached the live-image read; the checkpoint image is "
        "the only one a resolve may index"
    )


def test_a_train_write_is_visible_to_the_next_window():
    dut = make()
    _install(dut, 5, KEY, counter=2)
    _install_base(dut, KEY, 0)
    assert dut.train_req(KEY, 0, 1, False) is True
    dut.sim_tick()
    dut.window_at(KEYS, 16, H_I)
    for _ in range(4):
        dut.sim_tick()
    result = dut.window_result()
    slot = result.slots[3]
    # The mispredict allocated table 7 (the longest history table), so it is
    # the provider for the next window; its new counter is the weak actual NT.
    assert slot.provider.table == 7
    assert slot.value == 1


def test_reset_clears_the_tables_and_the_pipeline():
    dut = make()
    _install(dut, 5, KEY, counter=2)
    dut.window_at(KEYS, 16, H_I)
    dut.sim_tick()
    dut.sim_reset()
    assert dut.window_result() is None
    assert dut.window_at.rdy() is True
    assert dut.counter_at(KEY, H_I) == 0


# ---------------------------------------------------------------------------
# Pipeline kill: a squash / retry voids every accepted-but-unfinalized window
# ---------------------------------------------------------------------------


def _fill_pipeline(dut):
    """Three accepts with no consumer: stage 1/2/3 busy, the oldest result held."""
    for _ in range(3):
        dut.window_at(KEYS, 16, H_I)
        dut.sim_tick()
    dut.sim_tick()
    assert dut.window_result.rdy() is True
    assert dut.window_at.rdy() is False


def test_a_flush_discards_the_in_flight_result_and_frees_the_port():
    """A squash empties the BPU's in-flight ring, so every result the TAGE is
    about to emit belongs to a dead window.  The next finalize must NOT be
    handed one of them — it would vet a live FT against a dead FT's counters.
    """
    dut = make()
    _fill_pipeline(dut)
    dut.flush_pipeline()
    assert dut.window_at.rdy() is True, (
        "a flush must free the full pipeline in the SAME pass: the BPU's "
        "post-squash accept is issued in the flush cycle"
    )
    # The command is applied by the pass that observes it and committed at
    # that pass's edge, so the cleared state is visible one tick later than a
    # same-cycle callee call.
    dut.sim_tick()
    dut.sim_tick()
    assert dut.window_result() is None, (
        "the dead windows' held result survived the flush"
    )
    assert dut.window_result.rdy() is False
    # The first window accepted after the flush is the first result delivered.
    dut.window_at(KEYS, 16, H_I)
    for _ in range(4):
        dut.sim_tick()
    result = dut.window_result()
    assert result is not None
    assert result.in_flight_id == 3, (
        "the post-flush window must be its own result, not a resurrected one"
    )


def test_a_window_accepted_in_the_flush_cycle_survives_it():
    """The BPU buffers the accept at `predict_ft` and issues it after the
    finalize/void in the same pass, so a flush and a fresh accept share a
    cycle.  The flush discards what was in flight BEFORE the accept; it must
    not eat the accept itself.
    """
    dut = make()
    _fill_pipeline(dut)
    dut.flush_pipeline()
    assert dut.window_at.rdy() is True
    dut.window_at(KEYS, 16, H_I)
    for _ in range(4):
        dut.sim_tick()
    result = dut.window_result()
    assert result is not None, (
        "the accept issued in the flush cycle was lost; the flush and the "
        "window_at must be ordered flush-first, accept-second"
    )
    assert result.in_flight_id == 3

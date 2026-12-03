"""Reset coverage pin — the D response ring's STORAGE (MMU_Block_Spec.md
§2.7 ring convention; DESIGN Grill 14a': the reset arm is exhaustive).

Every ring storage in up_commit's reset arm is re-initialized — the I
response ring's storage one line after the D ring's counters, both miss
queue storages, the walker pool.  ``_state_d_resp``'s storage was the
one skip: its head/tail/count were reset but the array itself was not,
so a response enqueued before a mid-stream reset survived it in the
array (unreachable through the ports — the sole read is gated on
``count > 0`` and the ring invariant writes at tail before count grows
— but visible to any gray-box reader, and a defect against the model's
own exhaustive-reset convention).

The test holds the response sink so a completed D translation parks in
the ring, pulses reset mid-stream, and asserts the storage array is
all None (with head/tail/count zeroed).
"""

from .conftest import (
    CMD_LD,
    drive_d,
    make_mmu_harness,
    make_translate_req,
    map_page,
    mk_satp,
)


def test_d_resp_storage_reinitialized_by_mid_stream_reset():
    h, mem, pl2 = make_mmu_harness()
    root = mem.alloc_page()
    page = 0x10000
    map_page(mem, root, page, leaf_ppn=0x11, level=0, r=1, w=1, a=1, d=1)
    satp = mk_satp(mode=8, asid=1, ppn=root >> 12)

    # Hold the sink: the completed translation's response accumulates in
    # the D response ring instead of draining through translate_result.
    h.resp_sink.blocked = True
    drive_d(
        h,
        make_translate_req(tag=1, vaddr=page, cmd=CMD_LD, satp=satp, cur_priv=1),
    )
    for _ in range(80):
        h.sim_tick()
        if h.dut._state_d_resp_count > 0:
            break
    assert h.dut._state_d_resp_count > 0, "response never reached the ring"
    assert any(e is not None for e in h.dut._state_d_resp), (
        "ring storage holds no response to strand"
    )

    # Pulse reset mid-stream.
    h.sim_reset()

    assert h.dut._state_d_resp_count == 0
    assert h.dut._state_d_resp_head == 0
    assert h.dut._state_d_resp_tail == 0
    assert h.dut._state_d_resp == [None] * h.dut._cfg_resp_queue_size, (
        "stale pre-reset response survived in the D response ring storage"
    )

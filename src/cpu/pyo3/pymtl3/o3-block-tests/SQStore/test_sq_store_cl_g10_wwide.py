"""G10-3 (2026-09-30): W-wide store issue tests.

Architect verdict G10-3: with ``cfg_DcacheWritePorts = W > 1`` each thread
must be able to occupy ALL W write ports in one cycle (previously the
writeback engine broke out of the thread loop after the first issue,
serializing stores to ONE packet per cycle globally regardless of W).

Timing model (verified by diagnostic, 2026-09-30): a sim_tick is
[update_once, update_ff]; ``commit_stores`` is applied by up_process in the
once phase, and the writeback engine runs LATER IN THE SAME once phase --
so the commit tick itself fires the eligible stores (install the write spy
BEFORE commit_stores).  D-Cache rdy held False during setup prevents any
early fire on the first committed store.

Covered here:
  1. Single thread, two committed stores, W=2 -> BOTH issue in the commit
     tick in SQ program order (storeWBIt order), storesInFlight == 2.
  2. Two threads, one committed store each, W=2 -> both issue in the same
     tick (cross-thread port sharing; with the old `break` the second
     thread starved).  Needs cfg_max_threads=2 (+cfg_sq_size=64: the SQ is
     indexed globally, per_thread = sq_size // max_threads).
  3. Single thread, three committed stores, W=2 -> two issue in the commit
     tick; the per-thread in-flight cap (== W, no D-Cache ack yet) holds
     the third (no double-issue, no reorder).
W=1 default behavior is unchanged and covered by the main suite.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_sq_store


def _insert_translate(dut, tid, local_idx, seqnum, paddr):
    """insert + translate one store (2 ticks per step, established recipe
    from TestWritebackEngine).  Does NOT commit."""
    base = tid * dut.cfg_sq_per_thread
    dut.insert(base + local_idx, seqnum=seqnum, size=4, sq_head=0, tid=tid)
    dut.sim_tick()
    dut.sim_tick()
    dut.set_phys_addr(idx=base + local_idx, phys_addr=paddr)
    dut.sim_tick()
    dut.sim_tick()


def _spy_writes(dut):
    writes = []
    dut.dcache_store_pa_req.method = (
        lambda req: writes.append((req.idx, req.phys_addr))
    )
    return writes


class TestG10WWideStoreIssue:
    def test_single_thread_occupies_both_ports_same_cycle(self):
        """W=2: two committed stores of ONE thread issue in the commit
        tick, in program order (idx 0 then 1)."""
        dut = make_sq_store(cfg_DcacheWritePorts=2)
        _insert_translate(dut, tid=0, local_idx=0, seqnum=1, paddr=0x1000)
        _insert_translate(dut, tid=0, local_idx=1, seqnum=2, paddr=0x2000)
        writes = _spy_writes(dut)  # BEFORE commit: the commit tick fires
        dut.commit_stores(tid=0, youngest_seqnum=2, retire_pos=2)
        dut.sim_tick()  # commit applied + WB engine issues BOTH (W=2)
        assert [w[0] for w in writes] == [0, 1], (
            f"expected both stores in program order, got {writes}"
        )
        assert [w[1] for w in writes] == [0x1000, 0x2000], (
            f"unexpected paddr routing: {writes}"
        )
        dut.sim_tick()  # commit next_ -> state
        assert dut.state_storesInFlight[0] == 2
        assert dut.state_storeWBIt[0] == 2

    def test_two_threads_share_two_ports_same_cycle(self):
        """W=2: one committed store per thread -> both issue in the same
        tick (the old global `break` starved tid1 whenever tid0 issued)."""
        dut = make_sq_store(cfg_max_threads=2, cfg_sq_size=64,
                            cfg_DcacheWritePorts=2)
        # Hold the D-Cache port busy during setup: the engine must not
        # fire tid0's store (committed first) before tid1's is committed.
        dut.dcache_store_pa_req.rdy = lambda: False
        _insert_translate(dut, tid=0, local_idx=0, seqnum=1, paddr=0x1000)
        dut.commit_stores(tid=0, youngest_seqnum=1, retire_pos=1)
        dut.sim_tick()  # tid0 committed (engine blocked by rdy=False)
        _insert_translate(dut, tid=1, local_idx=0, seqnum=10, paddr=0x9000)
        dut.commit_stores(tid=1, youngest_seqnum=10, retire_pos=1)
        dut.sim_tick()  # tid1 committed (still blocked)
        # Release the port: now BOTH threads' stores issue in ONE tick.
        dut.dcache_store_pa_req.rdy = lambda: True
        writes = _spy_writes(dut)
        dut.sim_tick()
        got = sorted(w[0] for w in writes)
        assert got == [0, dut.cfg_sq_per_thread], (
            f"expected tid0@0 and tid1@{dut.cfg_sq_per_thread}, got {writes}"
        )
        assert {w[0]: w[1] for w in writes} == {
            0: 0x1000, dut.cfg_sq_per_thread: 0x9000,
        }, f"unexpected paddr routing: {writes}"
        dut.sim_tick()  # commit next_ -> state
        assert dut.state_storesInFlight[0] == 1
        assert dut.state_storesInFlight[1] == 1

    def test_in_flight_cap_bounds_single_thread(self):
        """W=2: three committed stores of one thread -> commit tick issues
        [0,1]; with no D-Cache ack yet the per-thread in-flight cap (== W)
        holds store 2 (no double-issue, no reorder)."""
        dut = make_sq_store(cfg_DcacheWritePorts=2)
        _insert_translate(dut, tid=0, local_idx=0, seqnum=1, paddr=0x1000)
        _insert_translate(dut, tid=0, local_idx=1, seqnum=2, paddr=0x2000)
        _insert_translate(dut, tid=0, local_idx=2, seqnum=3, paddr=0x3000)
        writes = _spy_writes(dut)
        dut.commit_stores(tid=0, youngest_seqnum=3, retire_pos=3)
        dut.sim_tick()  # commit tick: stores 0 and 1 issue (W cap)
        assert [w[0] for w in writes] == [0, 1]
        assert [w[1] for w in writes] == [0x1000, 0x2000], (
            f"unexpected paddr routing: {writes}"
        )
        dut.sim_tick()  # next tick: in-flight cap full -> nothing issues
        assert [w[0] for w in writes] == [0, 1], (
            f"in-flight cap leaked an extra issue: {writes}"
        )

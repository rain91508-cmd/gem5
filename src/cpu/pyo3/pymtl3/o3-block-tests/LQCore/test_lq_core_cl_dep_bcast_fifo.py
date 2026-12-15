"""Directed regression tests for the LDST-FIX dependents-broadcast FIFO.

Defect (diagnosis: ldst_diagnosis.md): LQCoreCL buffered the SQ's
dependents broadcasts in a SINGLE pending slot. When SQStoreCL fired
two broadcasts in one cycle (it may fire up to
DependentBroadcastWidth = 4), the second overwrote the first, and any
load stalled on the first broadcast was never woken — rv64ui-p-ld_st
test 50 hung exactly this way (SQ idx 9 and 10 broadcast in cycle
3220; the load stalled on idx 9 sat forever). The buffer is now a
bounded FIFO that up_once_dependents_unstall drains in full.

These tests reproduce the arrival pattern directly: two
dependents_update callee calls within one cycle (no tick between
them — exactly what SQStoreCL's same-cycle double broadcast does),
with the dependent load stalled on the FIRST broadcast. On the
pre-fix code both tests fail (the first broadcast is silently lost);
on the fixed code they pass.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lq_core


def _insert_load(dut, idx, seqnum):
    dut.insert(idx, seqnum=seqnum, size=8, sq_head=0)
    dut.sim_tick()
    dut.sim_tick()
    assert dut.state_lq[idx].valid is True


def _stall_on_producer(dut, idx, waiting_sq_idx, pending_producers):
    """Fabricate the stalled-on-producer state the forward_query path
    produces at execute time (white-box precondition, the idiom of
    _fabricate_unscanned_older_store in test_lq_core_cl.py)."""
    entry = dut.state_lq[idx]
    entry.stalled = True
    entry.waiting_sq_idx = waiting_sq_idx
    entry.pending_producers = pending_producers
    entry.fsm = "stalled"


class TestDependentsBroadcastFifo:
    def test_first_of_two_broadcasts_same_cycle_still_wakes(self):
        """Broadcasts for SQ idx 9 then idx 10 in one cycle: the load
        stalled on idx 9 via the dynamic arm (waiting_sq_idx) and the
        load dependent on idx 9 via the static bitvector must BOTH be
        woken by idx 9's broadcast. Pre-fix, idx 10's broadcast
        overwrote idx 9's in the single slot and neither load moved."""
        dut = make_lq_core()
        _insert_load(dut, 0, seqnum=10)
        _insert_load(dut, 1, seqnum=11)
        _stall_on_producer(dut, 0, waiting_sq_idx=9, pending_producers=1)
        _stall_on_producer(dut, 1, waiting_sq_idx=-1, pending_producers=1)
        bv9 = [False] * dut.cfg_lq_size
        bv9[1] = True  # static dependent: LQ idx 1 on SQ idx 9
        bv10 = [False] * dut.cfg_lq_size
        dut.dependents_update(9, bv9)
        dut.dependents_update(10, bv10)
        dut.sim_tick()
        for idx in (0, 1):
            entry = dut.state_lq[idx]
            assert entry.pending_producers == 0, (
                f"LQ idx {idx}: first broadcast's wakeup was lost "
                f"(pending_producers={entry.pending_producers})"
            )
            assert entry.stalled is False
            assert entry.waiting_sq_idx == -1
            assert entry.eff_addr_valid is True

    def test_two_producers_same_cycle_both_decrement(self):
        """A load with pending_producers=2 whose two producers
        broadcast in the same cycle must be decremented twice and
        un-stall: the first broadcast matches via waiting_sq_idx
        (dynamic arm), the second via the bitvector (static arm).
        Pre-fix only the second broadcast survived (2 -> 1, still
        stalled)."""
        dut = make_lq_core()
        _insert_load(dut, 0, seqnum=10)
        _stall_on_producer(dut, 0, waiting_sq_idx=9, pending_producers=2)
        bv9 = [False] * dut.cfg_lq_size
        bv10 = [False] * dut.cfg_lq_size
        bv10[0] = True  # static dependent: LQ idx 0 on SQ idx 10
        dut.dependents_update(9, bv9)
        dut.dependents_update(10, bv10)
        dut.sim_tick()
        entry = dut.state_lq[0]
        assert entry.pending_producers == 0, (
            f"one of the two same-cycle broadcasts was lost "
            f"(pending_producers={entry.pending_producers})"
        )
        assert entry.stalled is False
        assert entry.waiting_sq_idx == -1

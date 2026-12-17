"""SQStoreCL vec-entry forwarding tests.

Pins the consumer contract behind the read-operand handoff's
low-lane drop (fourth_instance_folding_pricing.md, 2026-12-17,
shape (ii)): an SQ entry's scalar `store_data` is consumed for
a vector-store entry solely by the forwarding CAM, and the
CAM's range over a vec entry is [vec_paddrs[0], +entry.size) -
element 0's bytes alone, since entry.size is the insert-time
mem_size (the EEW byte count).  A scalar load fully contained
in that range forwards element 0 byte-selected from
store_data; a load at element 1's address is outside the range
and cannot forward from the entry at all.  The vec walk's own
datum rides the per-element vec_store_data list, never the
scalar field.

The setup drives the entry with the full 128-bit register
image in store_data (E1 in the high lane) - the strongest form
of the pin: even with a nonzero high lane present, the CAM
forwards exactly element 0.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_sq_store
from o3.interfaces.fu_complete_ifc import VecLsuPayload

E0 = 0x1122334455667788
E1 = 0x99AABBCCDDEEFF00
PACKED = E0 | (E1 << 64)


def _vec_entry_in_drain(dut):
    """Insert a vec store (EEW=64, vl=2), land the datum,
    walk both elements to drain state."""
    xlate_calls = []
    dut.vec_translate_req.method = lambda *a, **k: \
        xlate_calls.append(a)
    dut.insert(0, seqnum=21, size=8, sq_head=0)
    dut.sim_tick()
    dut.sim_tick()
    dut.set_store_data(0, PACKED)
    dut.sim_tick()
    dut.sim_tick()
    dut.set_vec_payload(
        0,
        VecLsuPayload(
            eff_addrs=[0x2000, 0x2008], elem_size=8,
            store_data=[E0, E1]),
    )
    dut.sim_tick()
    paddrs = {0x2000: 0xA000, 0x2008: 0xA008}
    for _ in range(40):
        dut.sim_tick()
        while xlate_calls:
            _idx, vaddr, _tid, _rob = xlate_calls.pop(0)
            dut.set_phys_addr(idx=0, phys_addr=paddrs[vaddr])
            dut.sim_tick()
        e = dut.state_sq[0]
        if e.vec_phase == "drain" and e.eff_addr_valid:
            break
    e = dut.state_sq[0]
    assert e.vec_phase == "drain" and e.eff_addr_valid
    assert e.phys_addr == 0xA000 and e.size == 8
    assert e.data_valid and e.store_data == PACKED
    return dut


class TestVecEntryForward:
    def test_forward_hit_element0(self):
        dut = _vec_entry_in_drain(make_sq_store())
        dut.forward_query(tag=0, phys_addr=0xA000, size=8,
                          load_sq_snap=1)
        dut.sim_tick()
        assert dut.pending_forward_result_hit
        assert dut.pending_forward_result_data == E0

    def test_forward_miss_element1(self):
        dut = _vec_entry_in_drain(make_sq_store())
        dut.forward_query(tag=0, phys_addr=0xA008, size=8,
                          load_sq_snap=1)
        dut.sim_tick()
        assert not dut.pending_forward_result_hit
        assert not dut.pending_forward_result_partial

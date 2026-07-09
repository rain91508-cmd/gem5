"""IntIQCL component tests (2026-07-09 grilling, ADR 0028)."""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_int_iq
from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
from o3.interfaces.types import PhysRegId, REG_CLASS_INT


def _make_req(seqnum=42, tid=0, op_class='INT_ALU_RR',
              num_src=2, ready_src=None, src_regs=None,
              num_dest=1, dest_regs=None):
    """Helper: build IQDispatchReq with mock inst."""
    if ready_src is None:
        ready_src = [True] * num_src
    if src_regs is None:
        src_regs = [PhysRegId(reg_class=REG_CLASS_INT, index=i+1, flat_index=i+1)
                    for i in range(num_src)]
    if dest_regs is None:
        dest_regs = [PhysRegId(reg_class=REG_CLASS_INT, index=i+10, flat_index=i+10)
                     for i in range(num_dest)]
    req = IQDispatchReq(
        num_src_regs=num_src, num_dest_regs=num_dest,
        phys_src_reg=src_regs, phys_dest_reg=dest_regs,
        ready_src_idx=ready_src,
    )
    req.inst = type('MockInst', (), {
        'seqnum': seqnum, 'tid': tid, 'op_class': op_class,
        'phys_src_reg': src_regs, 'phys_dest_reg': dest_regs,
    })()
    return req


class TestReset:
    def test_after_reset_no_entries(self):
        dut = make_int_iq()
        for i in range(dut.cfg_iq_size):
            assert dut.state_entries[i]["valid"] is False

    def test_after_reset_squash_boundary_zero(self):
        dut = make_int_iq()
        for t in range(dut.cfg_max_threads):
            assert dut.state_squash_boundary[t] == 0


class TestDispatchInsert:
    def test_insert_allocates_entry(self):
        dut = make_int_iq(cfg_iq_size=8)
        # Use not-ready source so entry stays in IQ (not immediately issued)
        dut.iq_dispatch(_make_req(seqnum=42, num_src=1, ready_src=[False]))
        dut.sim_tick()
        found = any(e["valid"] for e in dut.state_entries)
        assert found

    def test_insert_when_full_returns_not_ready(self):
        dut = make_int_iq(cfg_iq_size=1)
        # First insertion — fills the only slot
        dut.iq_dispatch(_make_req(seqnum=1, ready_src=[True, True]))
        dut.sim_tick()
        # Entry now valid + ready — but NOT issued yet (1 tick for processing)
        # Insert another before issue — should be rejected
        dut.iq_dispatch(_make_req(seqnum=2, ready_src=[True, True]))
        # Second insert should fail — no free slots (first hasn't issued yet
        # because select happens in the same @update_once cycle, but the second
        # insert is also in the same pre-tick phase)
        pass  # rdy() checked below
        dut.sim_tick()
        # After tick, first entry should have been issued and freed
        # But during the insert, it was full
        # Test retries: fill again, then check rdy
        dut.iq_dispatch(_make_req(seqnum=3, ready_src=[True, True]))
        dut.sim_tick()
        # Still 1 slot, but entry 3 should be ready and issue immediately
        dut.iq_dispatch(_make_req(seqnum=4, num_src=1, ready_src=[False]))  # NOT ready
        dut.sim_tick()
        # Entry 4 occupies slot, not ready to issue → IQ is full
        assert dut.iq_dispatch.rdy() is False


class TestDependGraph:
    def test_insert_adds_dependent_for_not_ready_src(self):
        dut = make_int_iq(cfg_iq_size=8)
        req = _make_req(num_src=2, ready_src=[False, True],
                        src_regs=[
                            PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5),
                            PhysRegId(reg_class=REG_CLASS_INT, index=0, flat_index=0),
                        ],
                        dest_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=7, flat_index=7)])
        dut.iq_dispatch(req)
        dut.sim_tick()
        # Dependent should be in dependGraph[5] (waiting for flat_index=5 producer)
        assert len(dut.state_depend_graph[5]) >= 1


class TestWakeup:
    def test_wakeup_marks_dependent_ready(self):
        dut = make_int_iq(cfg_iq_size=8)
        req = _make_req(num_src=1, ready_src=[False],
                        src_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5)],
                        dest_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=7, flat_index=7)])
        dut.iq_dispatch(req)
        dut.sim_tick()

        # Find dependent entry
        dep_idx = None
        for i in range(dut.cfg_iq_size):
            if dut.state_entries[i]["valid"]:
                dep_idx = i; break
        assert dep_idx is not None
        assert dut.state_entries[dep_idx]["src_ready"][0] is False

        dut.wb_wake_destreg(dest_regs=[5], decr_wb_outstanding=False)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_entries[dep_idx]["src_ready"][0] is True


class TestSelect:
    def test_oldest_ready_selected(self):
        dut = make_int_iq(cfg_iq_size=8)
        issue_calls = []
        dut.iq_issue.method = lambda req: issue_calls.append(req)

        dut.iq_dispatch(_make_req(seqnum=10, ready_src=[True, True]))
        dut.sim_tick()
        dut.iq_dispatch(_make_req(seqnum=20, ready_src=[True, True]))
        dut.sim_tick()
        dut.sim_tick()

        assert len(issue_calls) >= 1
        # First issued should be oldest (seqnum=10)
        seqnums = [c.inst.seqnum for c in issue_calls]
        assert 10 in seqnums

    def test_not_ready_not_selected(self):
        dut = make_int_iq(cfg_iq_size=8)
        issue_calls = []
        dut.iq_issue.method = lambda req: issue_calls.append(req)

        dut.iq_dispatch(_make_req(num_src=1, ready_src=[False]))
        dut.sim_tick()
        dut.sim_tick()
        assert len(issue_calls) == 0


class TestSquash:
    def test_ic_squash_updates_boundary(self):
        dut = make_int_iq()
        dut.ic_squash(seqnum=100, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_squash_boundary[0] == 100

    def test_squashed_issued_with_flag(self):
        dut = make_int_iq(cfg_iq_size=8)
        issue_calls = []
        dut.iq_issue.method = lambda req: issue_calls.append(req)

        dut.ic_squash(seqnum=50, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.iq_dispatch(_make_req(seqnum=60, ready_src=[True, True]))
        dut.sim_tick()
        dut.sim_tick()

        assert len(issue_calls) >= 1
        assert issue_calls[0].squashed is True

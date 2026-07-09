"""DispatchCL tests (2026-07-09, Round 9)."""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_dispatch
from o3.interfaces.rename_iew_ifc import RenameToIEWReq


def _make_rename_req(insts, thread_id=0):
    """Build RenameToIEWReq with inst dicts."""
    req = RenameToIEWReq()
    req.ri_size = len(insts)
    for i, d in enumerate(insts):
        req.ri_valid[i] = True
        d2 = dict(d)
        d2.setdefault("tid", thread_id)
        req.ri_insts[i] = d2
    return req


def _make_inst_dict(seqnum=42, tid=0, op_class='INT_ALU_RR',
                    phys_src=None, phys_dest=None, ready_idx=None,
                    is_load=False, is_store=False):
    d = {"seqnum": seqnum, "tid": tid, "op_class": op_class}
    if phys_src:
        d["phys_src_reg"] = [r.to_dict() for r in phys_src]
    if phys_dest:
        d["phys_dest_reg"] = [r.to_dict() for r in phys_dest]
    d["readySrcIdx"] = ready_idx or [True, True]
    d["IsLoad"] = is_load
    d["IsStore"] = is_store
    d["pc"] = 0x1000
    return d


class TestReset:
    def test_after_reset_fifos_empty(self):
        dut = make_dispatch()
        for tid in range(dut.cfg_max_threads):
            assert len(dut.state_fifos[tid]) == 0

    def test_after_reset_fsm_running(self):
        dut = make_dispatch()
        for tid in range(dut.cfg_max_threads):
            assert dut.state_fsm[tid] == 1  # FSM_RUNNING=1


class TestRenameReceive:
    def test_rename_buffers_into_fifo(self):
        dut = make_dispatch()
        iq_calls = []
        dut.iq_dispatch.method = lambda req: iq_calls.append(req)
        req = _make_rename_req([_make_inst_dict(seqnum=42)])
        dut.rename_to_iew(req)
        dut.sim_tick()
        # Buffered + dispatched in same tick — check IQ dispatch
        assert len(iq_calls) == 1

    def test_rename_rdy_when_fifo_not_full(self):
        dut = make_dispatch()
        assert dut.rename_to_iew.rdy() is True


class TestDispatchToIQ:
    def test_dispatch_sends_iq_dispatch_req(self):
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda req: iq_calls.append(req)

        req = _make_rename_req([_make_inst_dict(seqnum=42, tid=0)])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(iq_calls) == 1
        assert iq_calls[0].ready_src_idx == [True, True]

    def test_dispatch_round_robin_across_threads(self):
        dut = make_dispatch(cfg_dispatch_width=4, cfg_max_threads=2)
        iq_calls = []
        dut.iq_dispatch.method = lambda req: iq_calls.append(req)

        # Thread 0
        req0 = _make_rename_req([_make_inst_dict(seqnum=10, tid=0)], thread_id=0)
        dut.rename_to_iew(req0)
        dut.sim_tick()
        # Thread 1
        req1 = _make_rename_req([_make_inst_dict(seqnum=20, tid=1)], thread_id=1)
        dut.rename_to_iew(req1)
        dut.sim_tick()

        assert len(iq_calls) >= 2


class TestDispatchToLSQ:
    def test_load_dispatched_to_lsq(self):
        dut = make_dispatch(cfg_dispatch_width=4)
        load_calls = []
        def mock_insert_load(*args, **kw):
            load_calls.append(args)
            return 0  # lq_idx
        dut.cfg_lsq_insert_load = mock_insert_load

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_load=True, op_class='LSU_INT_LOAD'
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(load_calls) == 1

    def test_store_dispatched_to_lsq(self):
        dut = make_dispatch(cfg_dispatch_width=4)
        store_calls = []
        def mock_insert_store(*args, **kw):
            store_calls.append(args)
            return 0  # sq_idx
        dut.cfg_lsq_insert_store = mock_insert_store

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_store=True, op_class='LSU_INT_STORE'
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(store_calls) == 1

    def test_lsq_indices_passed_to_iq_req(self):
        """G5: lq_idx/sq_idx from LSQ insert populated on IQDispatchReq."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda req: iq_calls.append(req)
        # Mock LSQ insert methods to return known indices
        dut.cfg_lsq_insert_load = lambda *a, **kw: 7
        dut.cfg_lsq_insert_store = lambda *a, **kw: 13

        # Load: should get lq_idx=7
        req_load = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_load=True, op_class='LSU_INT_LOAD'
        )])
        dut.rename_to_iew(req_load)
        dut.sim_tick()
        assert len(iq_calls) == 1
        assert iq_calls[0].lq_idx == 7
        assert iq_calls[0].sq_idx == -1  # not a store

        # Store: should get sq_idx=13
        iq_calls.clear()
        req_store = _make_rename_req([_make_inst_dict(
            seqnum=43, tid=0, is_store=True, op_class='LSU_INT_STORE'
        )])
        dut.rename_to_iew(req_store)
        dut.sim_tick()
        assert len(iq_calls) == 1
        assert iq_calls[0].sq_idx == 13
        assert iq_calls[0].lq_idx == -1  # not a load


class TestSquash:
    def test_squash_discards_younger_entries(self):
        # Block thread 0 to prevent dispatch from consuming FIFO entries
        dut = make_dispatch(cfg_dispatch_width=4)
        dut.state_fsm[0] = 2  # FSM_BLOCKED

        req = _make_rename_req([
            _make_inst_dict(seqnum=10, tid=0),
            _make_inst_dict(seqnum=60, tid=0),
        ])
        dut.rename_to_iew(req)
        dut.sim_tick()
        assert len(dut.state_fifos[0]) == 2

        # Squash: boundary=50 → discard seqnum 60
        dut.ic_squash(tid=0, seqnum=50)
        dut.sim_tick()
        dut.sim_tick()

        assert len(dut.state_fifos[0]) == 1
        assert dut.state_fifos[0][0]["seqnum"] == 10

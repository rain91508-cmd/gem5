"""DispatchCL tests (2026-07-09, Round 9)."""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_dispatch
from o3.interfaces.rename_iew_ifc import RenameToIEWReq
from o3.interfaces.rename_types import RenameInstRecord
from o3.dispatch_cl import FSM_BLOCKED, FSM_RUNNING


def _make_rename_req(insts, thread_id=0):
    """Build RenameToIEWReq with RenameInstRecords (R-4)."""
    req = RenameToIEWReq()
    req.ri_size = len(insts)
    for i, d in enumerate(insts):
        req.ri_valid[i] = True
        req.ri_insts[i] = d
    return req


def _make_inst_dict(seqnum=42, tid=0, op_class='INT_ALU_RR',
                    phys_src=None, phys_dest=None, ready_idx=None,
                    is_load=False, is_store=False, alloc_no=None,
                    static_opcode=0):
    # R-4: the record form of the old harness dict — the bare spellings
    # (seqnum/tid/op_class/IsLoad/phys_src_reg/readySrcIdx) fold onto the
    # ri_inst_* fields; the phys lists carry the RegId objects directly.
    d = RenameInstRecord(
        ri_inst_seqnum=seqnum,
        ri_inst_tid=tid,
        op_class_str=op_class,
        ri_inst_is_load=is_load,
        ri_inst_is_store=is_store,
        ri_inst_pc=0x1000,
        ri_inst_src_ready=ready_idx or [True, True],
    )
    # P7: rename stamps the instruction's allocation position (the squash
    # range key).  Fixture convention: identity mapping position ≡ seqnum.
    d.ri_inst_alloc_no = seqnum if alloc_no is None else alloc_no
    if phys_src:
        d.ri_inst_phys_src_reg = list(phys_src)
    if phys_dest:
        d.ri_inst_phys_dest_reg = list(phys_dest)
    # Real pipeline loads/stores always carry the machInst (ri_inst_static_
    # opcode); dispatch derives mem_size from it and gates malformed sizes
    # (value-range gate, plan-set 2026-11-11 P5).  Memory fixtures must
    # provide a legal-size encoding so the mock mirrors the real pipeline.
    if static_opcode:
        d.ri_inst_static_opcode = static_opcode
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
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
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
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        req = _make_rename_req([_make_inst_dict(seqnum=42, tid=0)])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(iq_calls) == 1
        assert iq_calls[0].ready_src_idx == [True, True]

    def test_dispatch_round_robin_across_threads(self):
        dut = make_dispatch(cfg_dispatch_width=4, cfg_max_threads=2)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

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
        dut.lsq_insert_load.method = mock_insert_load

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_load=True, op_class='LSU_INT_LOAD',
            static_opcode=0x00013083,  # ld x1, 0(x2) — legal mem_size 8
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
        dut.lsq_insert_store.method = mock_insert_store

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_store=True, op_class='LSU_INT_STORE',
            static_opcode=0x00313023,  # sd x3, 0(x2) — legal mem_size 8
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(store_calls) == 1

    def test_lsq_indices_passed_to_iq_req(self):
        """G5: lq_idx/sq_idx from LSQ insert populated on IQDispatchReq."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        # Mock LSQ insert CallerIfcCL methods to return known indices
        dut.lsq_insert_load.method = lambda *a, **kw: 7
        dut.lsq_insert_store.method = lambda *a, **kw: 13

        # Load: should get lq_idx=7
        req_load = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_load=True, op_class='LSU_INT_LOAD',
            static_opcode=0x00013083,  # ld x1, 0(x2) — legal mem_size 8
        )])
        dut.rename_to_iew(req_load)
        dut.sim_tick()
        assert len(iq_calls) == 1
        assert iq_calls[0].lq_idx == 7
        assert iq_calls[0].sq_idx == -1  # not a store

        # Store: should get sq_idx=13
        iq_calls.clear()
        req_store = _make_rename_req([_make_inst_dict(
            seqnum=43, tid=0, is_store=True, op_class='LSU_INT_STORE',
            static_opcode=0x00313023,  # sd x3, 0(x2) — legal mem_size 8
        )])
        dut.rename_to_iew(req_store)
        dut.sim_tick()
        assert len(iq_calls) == 1
        assert iq_calls[0].sq_idx == 13
        assert iq_calls[0].lq_idx == -1  # not a load


class TestBackpressure:
    """DISPATCH-5-6-7: Backpressure via CallerIfcCL .rdy() checks.

    When a downstream port (iq_dispatch, lsq_insert_load, lsq_insert_store)
    is not ready, dispatch must skip that instruction — it stays in the
    FIFO for the next cycle. This prevents inserting into a full IQ/LSQ.
    """

    def test_iq_not_ready_skips_dispatch(self):
        """RED: iq_dispatch.rdy()=False → instruction stays in FIFO,
        iq_dispatch.method is NOT called.

        Pending-ops: rename push deferred to @update_ff. Entry visible in
        state_fifos at tick N+1 (not N).
        """
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        dut.iq_dispatch.rdy = lambda: False

        req = _make_rename_req([_make_inst_dict(seqnum=42, tid=0)])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(iq_calls) == 0, "Dispatched despite iq_dispatch not ready"
        # Pending-ops: entry in pending_rename_entries, not yet in state_fifos
        assert len(dut.state_fifos[0]) == 0, "Push deferred to @update_ff"
        dut.sim_tick()
        assert len(dut.state_fifos[0]) == 1, "Instruction lost from FIFO"

    def test_iq_ready_dispatches_normally(self):
        """Sanity: iq_dispatch.rdy()=True → instruction dispatched.

        Pending-ops: both push and pop deferred to @update_ff. They cancel
        out in the same tick (push then pop), so the entry is never visible
        in state_fifos. Pop-deferral visibility is tested by
        test_backpressure_then_ready_dispatches (where push and pop happen
        in different ticks).
        """
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        dut.iq_dispatch.rdy = lambda: True

        req = _make_rename_req([_make_inst_dict(seqnum=42, tid=0)])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(iq_calls) == 1, "Instruction not dispatched"
        # Push+pop cancel in same @update_ff: entry never visible in state_fifos
        assert len(dut.state_fifos[0]) == 0, "Push+pop cancel in same @update_ff"
        dut.sim_tick()
        assert len(dut.state_fifos[0]) == 0, "Entry already consumed"

    def test_lsq_load_not_ready_skips_dispatch(self):
        """RED: lsq_insert_load.rdy()=False → load stays in FIFO,
        neither lsq_insert_load nor iq_dispatch is called.

        Pending-ops: rename push deferred to @update_ff. Entry visible in
        state_fifos at tick N+1 (not N).
        """
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        load_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        dut.lsq_insert_load.method = lambda *a, **k: load_calls.append(a) or 0
        dut.lsq_insert_load.rdy = lambda: False

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_load=True, op_class='LSU_INT_LOAD',
            static_opcode=0x00013083,  # ld x1, 0(x2) — legal mem_size 8
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(load_calls) == 0, "LSQ insert called despite not ready"
        assert len(iq_calls) == 0, "IQ dispatch called despite LSQ not ready"
        # Pending-ops: entry in pending_rename_entries, not yet in state_fifos
        assert len(dut.state_fifos[0]) == 0, "Push deferred to @update_ff"
        dut.sim_tick()
        assert len(dut.state_fifos[0]) == 1, "Load lost from FIFO"

    def test_lsq_store_not_ready_skips_dispatch(self):
        """RED: lsq_insert_store.rdy()=False → store stays in FIFO,
        neither lsq_insert_store nor iq_dispatch is called.

        Pending-ops: rename push deferred to @update_ff. Entry visible in
        state_fifos at tick N+1 (not N).
        """
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        store_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        dut.lsq_insert_store.method = lambda *a, **k: store_calls.append(a) or 0
        dut.lsq_insert_store.rdy = lambda: False

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_store=True, op_class='LSU_INT_STORE',
            static_opcode=0x00313023,  # sd x3, 0(x2) — legal mem_size 8
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(store_calls) == 0, "LSQ insert called despite not ready"
        assert len(iq_calls) == 0, "IQ dispatch called despite LSQ not ready"
        # Pending-ops: entry in pending_rename_entries, not yet in state_fifos
        assert len(dut.state_fifos[0]) == 0, "Push deferred to @update_ff"
        dut.sim_tick()
        assert len(dut.state_fifos[0]) == 1, "Store lost from FIFO"

    def test_lsq_load_uses_caller_ifc_port(self):
        """RED: lsq_insert_load CallerIfcCL port is called (not cfg_ method).

        DISPATCH-7: The declared CallerIfcCL ports must be used, not
        dead code. This also ensures DISPATCH-5: rdy() is checked.
        """
        dut = make_dispatch(cfg_dispatch_width=4)
        load_calls = []
        dut.lsq_insert_load.method = lambda *a, **k: load_calls.append(a) or 7

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_load=True, op_class='LSU_INT_LOAD',
            static_opcode=0x00013083,  # ld x1, 0(x2) — legal mem_size 8
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(load_calls) == 1, (
            "lsq_insert_load CallerIfcCL port was not called"
        )

    def test_lsq_store_uses_caller_ifc_port(self):
        """RED: lsq_insert_store CallerIfcCL port is called (not cfg_ method)."""
        dut = make_dispatch(cfg_dispatch_width=4)
        store_calls = []
        dut.lsq_insert_store.method = lambda *a, **k: store_calls.append(a) or 13

        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_store=True, op_class='LSU_INT_STORE',
            static_opcode=0x00313023,  # sd x3, 0(x2) — legal mem_size 8
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(store_calls) == 1, (
            "lsq_insert_store CallerIfcCL port was not called"
        )

    def test_backpressure_then_ready_dispatches(self):
        """Stall then release: instruction dispatched on the cycle after
        the downstream port becomes ready. DISPATCH-2: pop deferred."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        dut.iq_dispatch.rdy = lambda: False

        req = _make_rename_req([_make_inst_dict(seqnum=42, tid=0)])
        dut.rename_to_iew(req)
        dut.sim_tick()
        assert len(iq_calls) == 0  # stalled

        # Now ready → BLOCKED→RUNNING + immediate dispatch
        dut.iq_dispatch.rdy = lambda: True
        dut.sim_tick()
        assert len(iq_calls) == 1  # dispatched
        # Pop deferred: entry still in FIFO until next @update_ff
        assert len(dut.state_fifos[0]) == 1
        dut.sim_tick()
        assert len(dut.state_fifos[0]) == 0


class TestSquash:
    def test_squash_discards_younger_entries(self):
        # Block dispatch via IQ backpressure (not manual FSM) so the new
        # FSM logic correctly detects the block and skips dispatch.
        #
        # Pending-ops: rename push, squash filter, and pop all deferred to
        # @update_ff. The dispatch view (up_process) applies the squash
        # filter immediately, so seq60 is never dispatched. But state_fifos
        # filter+pop are applied in the next up_commit.
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        # Fill FIFO with block active.
        save_rdy = dut.iq_dispatch.rdy
        dut.iq_dispatch.rdy = lambda: False  # block dispatch
        req = _make_rename_req([
            _make_inst_dict(seqnum=10, tid=0),
            _make_inst_dict(seqnum=60, tid=0),
        ])
        dut.rename_to_iew(req)
        dut.sim_tick()
        # FSM transition is pending (committed next @update_ff).
        assert dut.pending_fsm_next[0] == FSM_BLOCKED, (
            "Pending FSM transition to Blocked expected"
        )
        # Pending-ops: entries in pending_rename_entries, not yet in state_fifos
        assert len(dut.state_fifos[0]) == 0, "Push deferred to @update_ff"
        dut.sim_tick()
        assert len(dut.state_fifos[0]) == 2, "Rename items not buffered"
        dut.iq_dispatch.rdy = save_rdy  # restore

        # Squash: boundary=50 → discard seqnum 60.
        # FSM is BLOCKED. Squash filter applied to dispatch view in
        # up_process → only seq10 is dispatched (BLOCKED→RUNNING).
        dut.ic_squash(tid=0, seqnum=50, boundary_pos=50)
        dut.sim_tick()
        # seq10 dispatched, seq60 squashed (not dispatched)
        assert len(iq_calls) == 1, "seq10 should be dispatched"
        assert iq_calls[0].inst.seqnum == 10, (
            "seq60 should be squashed, seq10 dispatched"
        )
        # Filter+pop deferred to next @update_ff — state_fifos unchanged
        assert len(dut.state_fifos[0]) == 2, "Filter+pop deferred"
        dut.sim_tick()
        # Filter removes seq60, pop removes seq10 — both applied in up_commit
        assert len(dut.state_fifos[0]) == 0, "Filter+pop applied"


class TestFSMSquashTransitions:
    """DISPATCH-3: FSM transitions for squash (Running → Squashing → Running).

    When a squash is received (pending_squashes[tid] > 0), dispatch must
    be skipped for that thread in the same cycle. After squash processing
    in @update_ff, the FSM returns to Running.
    """

    def test_squash_prevents_dispatch_in_same_cycle(self):
        """Instructions buffered in the same cycle as a squash must NOT
        be dispatched — the squash prevents dispatch via pending_squashes."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        # Buffer an instruction and squash in the same pre-tick window.
        # rename_to_iew sets pending_rename_req; ic_squash sets pending_squashes.
        req = _make_rename_req([_make_inst_dict(seqnum=60, tid=0)])
        dut.rename_to_iew(req)
        dut.ic_squash(tid=0, seqnum=50, boundary_pos=50)
        dut.sim_tick()

        # seqnum 60 > boundary 50 → squashed, should NOT be dispatched
        for call in iq_calls:
            assert call.inst.seqnum != 60, (
                "Squashed instruction was dispatched despite pending squash"
            )

    def test_squash_keeps_fsm_running(self):
        """After squash processing in up_process, FSM must remain RUNNING
        (not stuck in a SQUASHING state that blocks future dispatch)."""
        dut = make_dispatch(cfg_dispatch_width=4)

        # Buffer a squashed instruction and squash in same cycle
        req = _make_rename_req([_make_inst_dict(seqnum=60, tid=0)])
        dut.rename_to_iew(req)
        dut.ic_squash(tid=0, seqnum=50, boundary_pos=50)
        dut.sim_tick()

        # FSM should still be RUNNING after squash processing
        assert dut.state_fsm[0] == 1  # FSM_RUNNING

    def test_non_squashed_thread_dispatches_normally(self):
        """A squash on thread 0 must not prevent thread 1 from dispatching."""
        dut = make_dispatch(cfg_dispatch_width=4, cfg_max_threads=2)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        # Buffer thread 1 instruction
        req1 = _make_rename_req([_make_inst_dict(seqnum=20, tid=1)], thread_id=1)
        dut.rename_to_iew(req1)
        # Squash thread 0 only
        dut.ic_squash(tid=0, seqnum=100, boundary_pos=100)
        dut.sim_tick()

        # Thread 1 should have dispatched despite thread 0 being squashed
        seqnums = [c.inst.seqnum for c in iq_calls]
        assert 20 in seqnums, (
            "Thread 1 dispatch was blocked by thread 0's squash"
        )

    def test_fsm_running_after_squash_allows_dispatch(self):
        """After squash recovery, the thread resumes normal dispatch."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        # Buffer + squash in same cycle
        req1 = _make_rename_req([_make_inst_dict(seqnum=60, tid=0)])
        dut.rename_to_iew(req1)
        dut.ic_squash(tid=0, seqnum=50, boundary_pos=50)
        dut.sim_tick()
        # seqnum 60 squashed, not dispatched

        # Now dispatch a new instruction (no squash)
        req2 = _make_rename_req([_make_inst_dict(seqnum=70, tid=0)])
        dut.rename_to_iew(req2)
        dut.sim_tick()

        # seqnum 70 should be dispatched (FSM is Running, no pending squash)
        seqnums = [c.inst.seqnum for c in iq_calls]
        assert 70 in seqnums, (
            "Dispatch did not resume after squash recovery"
        )


class TestDispatchInstField:
    """DISPATCH-4: _build_iq_req must set the inst field.

    Without inst, the IQ parent can't route by op_class (always falls
    back to IntIQ), and the IQ entry can't do squash checks or wakeup
    matching (both read inst.seqnum / inst.phys_src_reg).
    """

    def test_iq_req_inst_is_not_none(self):
        """RED: iq_req.inst must be set, not None."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        req = _make_rename_req([_make_inst_dict(seqnum=42, tid=0)])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(iq_calls) == 1
        assert iq_calls[0].inst is not None, (
            "DISPATCH-4: iq_req.inst is None — _build_iq_req doesn't set inst"
        )

    def test_iq_req_inst_has_seqnum(self):
        """RED: iq_req.inst.seqnum must match the inst_dict's seqnum."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        req = _make_rename_req([_make_inst_dict(seqnum=99, tid=0)])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert iq_calls[0].inst.seqnum == 99

    def test_iq_req_inst_has_tid(self):
        """RED: iq_req.inst.tid must match."""
        dut = make_dispatch(cfg_dispatch_width=4, cfg_max_threads=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        req = _make_rename_req([_make_inst_dict(seqnum=1, tid=3)], thread_id=3)
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert iq_calls[0].inst.tid == 3

    def test_iq_req_inst_has_op_class(self):
        """RED: iq_req.inst.op_class must match for IQ cluster routing."""
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        req = _make_rename_req([_make_inst_dict(
            seqnum=1, tid=0, op_class='LSU_INT_STORE'
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert iq_calls[0].inst.op_class == 'LSU_INT_STORE'

    def test_iq_req_inst_has_phys_src_reg(self):
        """RED: iq_req.inst.phys_src_reg must be the PhysRegId list
        so the IQ can access .flat_index for wakeup matching."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT
        dut = make_dispatch(cfg_dispatch_width=4)
        iq_calls = []
        dut.iq_dispatch.method = lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)

        phys_src = [PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5)]
        req = _make_rename_req([_make_inst_dict(
            seqnum=1, tid=0, phys_src=phys_src
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        inst = iq_calls[0].inst
        assert hasattr(inst, 'phys_src_reg')
        assert len(inst.phys_src_reg) == 1
        assert inst.phys_src_reg[0].flat_index == 5


class TestMemSizeValueRangeGate:
    """Memory-op value-range gate (plan-set 2026-11-11 P5, ruling Q6).

    A memory-classified op (is_load/is_store) whose derived size is
    malformed (outside {1,2,4,8,64}) must NOT reach the LSQ — it takes
    the illegal-instruction path instead (fault stamped for ReadOperand's
    pre-exec fault short-circuit).  CBO ops (size 64) are legal and pass
    the gate.
    """

    def test_malformed_size_load_no_lsq_illegal_path(self):
        """Memory-classified op with derived size 0 → illegal-instruction
        path: no lsq_insert_load request, inst carries
        FAULT_TYPE_ILLEGAL_INSTRUCTION."""
        from pyisa.riscv.riscv_isa import RiscvISA

        dut = make_dispatch(cfg_dispatch_width=4)
        load_calls = []
        iq_calls = []
        dut.lsq_insert_load.method = (
            lambda *a, **k: load_calls.append((a, k)) or 0
        )
        dut.lsq_insert_store.method = (
            lambda *a, **k: load_calls.append((a, k)) or 0
        )
        dut.iq_dispatch.method = (
            lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        )

        # ADDI encoding (0x00000093) derives mem_size 0 — malformed for a
        # memory-classified op.  (Standard RVC encoding from a failing
        # ELF's speculative garbage would do the same before the cop=1
        # decode fix; any size-0 derivation trips the gate.)
        req = _make_rename_req([_make_inst_dict(
            seqnum=42, tid=0, is_load=True, op_class='LSU_INT_LOAD',
            static_opcode=0x00000093,
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(load_calls) == 0, (
            "malformed-size load must not emit an LSQ request"
        )
        # Still dispatched to the IQ — completing there as an illegal trap.
        assert len(iq_calls) == 1
        assert getattr(iq_calls[0].inst, "fault", None) == (
            RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
        )

    def test_malformed_size_store_no_lsq_illegal_path(self):
        from pyisa.riscv.riscv_isa import RiscvISA

        dut = make_dispatch(cfg_dispatch_width=4)
        store_calls = []
        iq_calls = []
        dut.lsq_insert_load.method = (
            lambda *a, **k: store_calls.append((a, k)) or 0
        )
        dut.lsq_insert_store.method = (
            lambda *a, **k: store_calls.append((a, k)) or 0
        )
        dut.iq_dispatch.method = (
            lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        )

        req = _make_rename_req([_make_inst_dict(
            seqnum=43, tid=0, is_store=True, op_class='LSU_INT_STORE',
            static_opcode=0x00000093,  # ADDI — derives mem_size 0
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(store_calls) == 0, (
            "malformed-size store must not emit an LSQ request"
        )
        assert len(iq_calls) == 1
        assert getattr(iq_calls[0].inst, "fault", None) == (
            RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
        )

    def test_cbo_size_64_passes_gate(self):
        """CBO (cbo.zero, mem_size 64) is legal — the gate must not fire
        and the store request reaches the LSQ with size 64."""
        dut = make_dispatch(cfg_dispatch_width=4)
        store_calls = []
        iq_calls = []
        dut.lsq_insert_store.method = (
            lambda *a, **k: store_calls.append(k) or 0
        )
        dut.iq_dispatch.method = (
            lambda reqs: iq_calls.extend(reqs) or [0] * len(reqs)
        )

        req = _make_rename_req([_make_inst_dict(
            seqnum=44, tid=0, is_store=True, op_class='LSU_INT_STORE',
            static_opcode=0x0040200F,  # cbo.zero x0, (x0) — mem_size 64
        )])
        dut.rename_to_iew(req)
        dut.sim_tick()

        assert len(store_calls) == 1, "CBO (size 64) must pass the gate"
        assert store_calls[0].get("mem_size") == 64
        assert len(iq_calls) == 1
        assert getattr(iq_calls[0].inst, "fault", None) in (None, 0), (
            "CBO must not be stamped illegal"
        )

"""V-2.6b Commit tests: the batch-walk vsetvl application.

A retiring candidate whose head-info carries the vsetvl pair
(robhi_trap_vl/vtype) makes Commit fire csr_file.trap_write
with the exact {0xC20, 0xC21} dict at batch end, in the
vsetvl's own retire tick. A trap_write slot that is not rdy
stops the batch BEFORE the vsetvl (the priced rdy-hold); the
vsetvl retires the next cycle once the slot drains.
"""

import os
import sys

from pymtl3 import CalleeIfcCL, Component

sys.path.insert(0, os.path.dirname(__file__))

import conftest as _cf
from conftest import make_commit, make_head_inst, make_rob_resp


def _retire_batch(h, c, rob, insts):
    from o3.interfaces.commit_rob_ifc import ROBHeadInst

    # The mock replaces the head-batch arrays verbatim; the walk
    # iterates range(cfg_commit_width), so pad to width 8.
    padded = list(insts) + [ROBHeadInst() for _ in range(8 - len(insts))]
    rob.next_batch_insts = padded
    rob.next_batch_valid = [True] * len(insts) + [False] * (8 - len(insts))
    resp = make_rob_resp(head_valid=True, head_ready=True, head_inst=insts[0])
    resp.rob_head_valid_per_thread[0] = True
    resp.rob_head_ready_per_thread[0] = True
    c.rob_resp(resp)
    h.sim_tick()
    rob.next_batch_insts = None
    rob.next_batch_valid = None


def _vsetvl_head(seqnum, vl=7, vtype=0xD1, **kw):
    head = make_head_inst(
        seqnum=seqnum, pc=0x100 + 4 * seqnum, can_commit=True,
        executed=True, num_dests=0, **kw,
    )
    head.robhi_trap_vl = vl
    head.robhi_trap_vtype = vtype
    return head


class TestV26VsetvlApplication:
    def test_retire_fires_trap_write_with_exact_dict(self):
        h, c, rob, _, _, _ = make_commit()
        plain1 = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                                executed=True, num_dests=0)
        vs = _vsetvl_head(2)
        plain2 = make_head_inst(seqnum=3, pc=0x108, can_commit=True,
                                executed=True, num_dests=0)
        _retire_batch(h, c, rob, [plain1, vs, plain2])
        req = rob.captured_reqs[-1]
        assert req.rob_retire_req is True
        assert req.rob_retire_count == 3
        assert h.trap_write_mock.captured_updates == [
            (0, {0xC20: 7, 0xC21: 0xD1})
        ]

    def test_vsetvl_serialize_after_retires_as_batch_tail(self):
        h, c, rob, _, _, _ = make_commit()
        plain1 = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                                executed=True, num_dests=0)
        vs = _vsetvl_head(2, serialize_after=True)
        plain2 = make_head_inst(seqnum=3, pc=0x108, can_commit=True,
                                executed=True, num_dests=0)
        _retire_batch(h, c, rob, [plain1, vs, plain2])
        req = rob.captured_reqs[-1]
        assert req.rob_retire_count == 2  # vsetvl is the tail
        # The pair fired in the vsetvl's own retire tick.
        assert h.trap_write_mock.captured_updates == [
            (0, {0xC20: 7, 0xC21: 0xD1})
        ]


class _HoldTrapWrite(Component):
    """MockTrapWrite with a controllable rdy (class-level hold)."""

    hold = False

    def construct(s):
        s.captured_updates = []

        def _method(tid=0, updates=None):
            s.captured_updates.append(
                (tid, _cf.project_trap_updates(updates))
            )

        def _rdy():
            return not _HoldTrapWrite.hold

        s.trap_write = CalleeIfcCL(method=_method, rdy=_rdy)

    def line_trace(s):
        return "HoldTrapWrite"


class TestV26RdyHold:
    def test_not_rdy_stops_batch_before_vsetvl(self):
        orig = _cf.MockTrapWrite
        _cf.MockTrapWrite = _HoldTrapWrite
        _HoldTrapWrite.hold = True
        try:
            h, c, rob, _, _, _ = make_commit()
            plain1 = make_head_inst(seqnum=1, pc=0x100, can_commit=True,
                                    executed=True, num_dests=0)
            vs = _vsetvl_head(2)
            _retire_batch(h, c, rob, [plain1, vs])
            req = rob.captured_reqs[-1]
            # Only the plain entry retired; nothing fired.
            assert req.rob_retire_count == 1
            assert h.trap_write_mock.captured_updates == []
            # Release the hold: the vsetvl now retires and fires.
            _HoldTrapWrite.hold = False
            _retire_batch(h, c, rob, [vs])
            req = rob.captured_reqs[-1]
            assert req.rob_retire_count == 1
            assert h.trap_write_mock.captured_updates == [
                (0, {0xC20: 7, 0xC21: 0xD1})
            ]
        finally:
            _HoldTrapWrite.hold = False
            _cf.MockTrapWrite = orig

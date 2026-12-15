"""V-2.6c Decode tests: the vsetvl serialize-after mark.

funct3=111 at OP-V (opcode 0x57) is architecturally the whole
vsetvl/vsetvli/vsetivli family; Decode marks it serialize-after
(riding the grill-approved EXTENSION 2 mechanism) so the
vsetvl retires as batch tail and Commit's squashAfter makes
younger instructions re-stamp/re-execute after its vl/vtype
write lands. OP-V neighbors (funct3=0) stay unmarked.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_decode
from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode, FetchToDecodeReq


def _mk(seqnum, opcode, pc=0x1000):
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum, fd_inst_tid=0, fd_inst_pc=pc,
        fd_inst_pred_pc=pc + 4, fd_inst_static_opcode=opcode,
        fd_inst_size=4, fd_inst_pred_taken=False,
    )


def _fetch_req(insts, tid=0):
    valid = [False] * 8
    for i in range(min(len(insts), 8)):
        valid[i] = True
    return FetchToDecodeReq(
        fd_valid=valid, fd_insts=list(insts), fd_size=len(insts),
        fd_tid=tid,
    )


def _dr_entries(dut):
    return [s for s in dut._state_dr_data if s is not None]


class TestV26VsetvlSerializeAfter:
    def test_family_marked(self):
        """vsetvli, vsetvl, vsetivli all carry the mark into the
        DR buffer (dr_inst_serialize_after)."""
        dut = make_decode()
        vsetvli = (0x10 << 20) | (6 << 15) | (0b111 << 12) | (5 << 7) | 0x57
        vsetvl = (0b1000000 << 25) | (7 << 20) | (6 << 15) | (0b111 << 12) | (5 << 7) | 0x57
        vsetivli = (0b11 << 30) | (0x10 << 20) | (5 << 15) | (0b111 << 12) | (5 << 7) | 0x57
        for i, enc in enumerate([vsetvli, vsetvl, vsetivli]):
            dut.fetch_from(_fetch_req([_mk(i + 1, enc, pc=0x1000 + 4 * i)]))
            dut.sim_tick()
        dut.sim_tick()
        entries = _dr_entries(dut)
        assert len(entries) == 3
        assert all(e.dr_inst_serialize_after for e in entries)

    def test_opv_neighbors_unmarked(self):
        """vadd.vv (funct3=0) and an OP-V FP word (funct3=1) at
        opcode 0x57 stay unmarked -- the mark is the funct3=7
        family only."""
        dut = make_decode()
        vadd_vv = (0b000000 << 26) | (1 << 25) | (4 << 20) | (5 << 15) | (0b000 << 12) | (3 << 7) | 0x57
        vfadd = (0b000000 << 26) | (1 << 25) | (4 << 20) | (5 << 15) | (0b001 << 12) | (3 << 7) | 0x57
        for i, enc in enumerate([vadd_vv, vfadd]):
            dut.fetch_from(_fetch_req([_mk(i + 1, enc, pc=0x1000 + 4 * i)]))
            dut.sim_tick()
        dut.sim_tick()
        entries = _dr_entries(dut)
        assert len(entries) == 2
        assert not any(e.dr_inst_serialize_after for e in entries)

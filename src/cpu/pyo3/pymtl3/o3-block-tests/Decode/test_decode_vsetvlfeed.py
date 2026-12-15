"""vsetvlfeed Decode tests: the vsetvl family's production
src/dest declarations.

Since the isa_parser scanner completion (vsetvlfeed), the
generated decode tables declare the family's register
operands -- Vsetvli ["RS1"]/["RD"], Vsetvl
["RS1","RS2"]/["RD"], Vsetivli []/["RD"] -- and Decode's
DR entries carry them like every other class's. Before the
fix all three forms decoded with 0 srcs / 0 dests, so the
AVL/vtype operands were never renamed or read and rd was
never written back in the production pipeline.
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


def _decode_one(word):
    dut = make_decode()
    dut.fetch_from(_fetch_req([_mk(1, word)]))
    dut.sim_tick()
    dut.sim_tick()
    entries = _dr_entries(dut)
    assert len(entries) == 1
    return entries[0]


def _srcs(entry):
    return [(r.reg_class, r.index)
            for r in entry.dr_inst_flat_src_reg[:entry.dr_inst_num_srcs]]


def _dests(entry):
    return [(r.reg_class, r.index)
            for r in entry.dr_inst_flat_dest_reg[:entry.dr_inst_num_dests]]


VSETVLI = (0x10 << 20) | (6 << 15) | (0b111 << 12) | (5 << 7) | 0x57
VSETVL = (0b1000000 << 25) | (7 << 20) | (6 << 15) | (0b111 << 12) | (5 << 7) | 0x57
VSETIVLI = (0b11 << 30) | (0x10 << 20) | (5 << 15) | (0b111 << 12) | (5 << 7) | 0x57


class TestVsetvlFeedDeclares:
    def test_three_forms_table_decls(self):
        """Each form's DR entry carries the table-declared
        src/dest lists: vsetvli [RS1]/[RD], vsetvl
        [RS1,RS2]/[RD], vsetivli []/[RD]."""
        e = _decode_one(VSETVLI)
        assert _srcs(e) == [(0, 6)]
        assert _dests(e) == [(0, 5)]
        e = _decode_one(VSETVL)
        assert _srcs(e) == [(0, 6), (0, 7)]
        assert _dests(e) == [(0, 5)]
        e = _decode_one(VSETIVLI)
        assert _srcs(e) == []
        assert _dests(e) == [(0, 5)]

    def test_rd_x0_discard(self):
        """An rd=x0 vsetvli's declared dest is dropped by
        Decode's x0-discard: no dest allocates a writeback
        (the keep-vl form still reads RS1's slot count)."""
        word = (0x10 << 20) | (6 << 15) | (0b111 << 12) | (0 << 7) | 0x57
        e = _decode_one(word)
        assert e.dr_inst_num_dests == 0
        assert _srcs(e) == [(0, 6)]

    def test_non_vsetvl_system_unchanged(self):
        """A csrrw word keeps its long-standing declaration
        ([RS1]/[RD]) -- the scanner completion moved only
        the vsetvl family."""
        csrrw = (0x300 << 20) | (6 << 15) | (0b001 << 12) | (5 << 7) | 0x73
        e = _decode_one(csrrw)
        assert _srcs(e) == [(0, 6)]
        assert _dests(e) == [(0, 5)]

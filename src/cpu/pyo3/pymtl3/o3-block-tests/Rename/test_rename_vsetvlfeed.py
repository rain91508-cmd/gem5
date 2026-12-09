"""vsetvlfeed Rename tests: vsetvl words rename through
the production declarations.

The DynInstDecodeRename inputs are built from the model's
production decode tables (the dialect's sb_decode_* over
static_isa_decode_tables.py) for real instruction words --
the same lists Decode now emits for the family -- and fed
to RenameCL: the dest allocates a fresh phys reg from the
free list, the sources resolve through the rename map, and
a second writer to the same arch reg allocates afresh
(the old dest is superseded, captured for the ROB walk).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_rename

from o3.interfaces.decode_rename_ifc import DynInstDecodeRename
from o3.interfaces.static_isa_dialect import (
    sb_decode_dest_regs,
    sb_decode_num_dest_regs,
    sb_decode_num_src_regs,
    sb_decode_src_regs,
)
from o3.interfaces.types import RegId


def _dyn_from_word(seqnum, word):
    """A Decode->Rename bundle whose operand lists are the
    production tables' output for `word`."""
    inst = DynInstDecodeRename()
    inst.dr_inst_seqnum = seqnum
    inst.dr_inst_tid = 0
    inst.dr_inst_num_srcs = sb_decode_num_src_regs(word)
    inst.dr_inst_num_dests = sb_decode_num_dest_regs(word)
    for i, (idx, cls) in enumerate(sb_decode_src_regs(word)):
        inst.dr_inst_flat_src_reg[i] = RegId(reg_class=cls, index=idx)
    for i, (idx, cls) in enumerate(sb_decode_dest_regs(word)):
        inst.dr_inst_flat_dest_reg[i] = RegId(reg_class=cls, index=idx)
    return inst


def _decode_req(insts):
    from o3.interfaces.decode_rename_ifc import DecodeToRenameReq
    from o3.params import O3Params as P

    valid = [False] * P.MaxWidth
    for i in range(min(len(insts), P.MaxWidth)):
        valid[i] = True
    return DecodeToRenameReq(dr_valid=valid, dr_insts=insts,
                             dr_size=len(insts))


def _backward_ctrl():
    from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus
    from o3.params import O3Params as P

    bc = BackwardCtrlBus()
    for t in range(P.MaxThreads):
        bc.bc_free_rob_entries[t] = 192
        bc.bc_free_iq_entries[t] = 64
        bc.bc_free_lq_entries[t] = 32
        bc.bc_free_sq_entries[t] = 32
        bc.bc_rob_empty[t] = True
        bc.bc_rob_alloc_ptr[t] = 1
    return bc


VSETVL = (0b1000000 << 25) | (7 << 20) | (6 << 15) | (0b111 << 12) | (5 << 7) | 0x57
VSETIVLI = (0b11 << 30) | (0x10 << 20) | (5 << 15) | (0b111 << 12) | (5 << 7) | 0x57
VSETVLI = (0x10 << 20) | (6 << 15) | (0b111 << 12) | (5 << 7) | 0x57


class TestVsetvlFeedRename:
    def test_vsetvl_two_srcs_one_dest(self):
        """vsetvl (RS1, RS2 -> RD): both sources resolve
        through the rename map and rd allocates a fresh
        phys reg (spec_map for x5 moves off its boot
        mapping)."""
        rename = make_rename()
        before = rename.get_rename_map().get_spec_map_entry(0, 0, 5)
        inst = _dyn_from_word(1, VSETVL)
        assert inst.dr_inst_num_srcs == 2
        assert inst.dr_inst_num_dests == 1
        rename.decode_from(_decode_req([inst]))
        rename.backward_ctrl(_backward_ctrl())
        rename.sim_tick()
        assert rename.get_insts_count(0) == 0
        rename.sim_tick()
        entry = rename.get_rename_map().get_spec_map_entry(0, 0, 5)
        assert entry.flat_index != before.flat_index
        # Sources are mapped (their entries exist and are
        # the boot mappings, nothing having written them).
        for arch in (6, 7):
            src_entry = rename.get_rename_map().get_spec_map_entry(
                0, 0, arch)
            assert src_entry.reg_class == 0
            assert src_entry.index == arch

    def test_vsetivli_zero_srcs_one_dest(self):
        """vsetivli (uimm AVL, no register sources) still
        allocates its rd dest."""
        rename = make_rename()
        before = rename.get_rename_map().get_spec_map_entry(0, 0, 5)
        inst = _dyn_from_word(1, VSETIVLI)
        assert inst.dr_inst_num_srcs == 0
        assert inst.dr_inst_num_dests == 1
        rename.decode_from(_decode_req([inst]))
        rename.backward_ctrl(_backward_ctrl())
        rename.sim_tick()
        assert rename.get_insts_count(0) == 0
        rename.sim_tick()
        entry = rename.get_rename_map().get_spec_map_entry(0, 0, 5)
        assert entry.flat_index != before.flat_index

    def test_second_writer_allocates_afresh(self):
        """Two vsetvli writers to x5 in sequence: each
        rename allocates a distinct phys dest (the first
        writer's mapping is superseded, not reused)."""
        rename = make_rename()
        rename.decode_from(_decode_req([_dyn_from_word(1, VSETVLI)]))
        rename.backward_ctrl(_backward_ctrl())
        rename.sim_tick()
        rename.sim_tick()
        first = rename.get_rename_map().get_spec_map_entry(0, 0, 5)
        rename.decode_from(_decode_req([_dyn_from_word(2, VSETVLI)]))
        rename.backward_ctrl(_backward_ctrl())
        rename.sim_tick()
        rename.sim_tick()
        second = rename.get_rename_map().get_spec_map_entry(0, 0, 5)
        assert second.flat_index != first.flat_index

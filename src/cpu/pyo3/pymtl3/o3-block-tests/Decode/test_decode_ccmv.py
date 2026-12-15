"""V-5d (item 9) Decode tests: the Cm_mv pair's
production src/dest declarations.

Before V-5d, Cm_mvsa01 / Cm_mva01s declared
numSrcRegs/numDestRegs = 0 with empty specs (their
hand-written templates address registers by number and
by bits() locals, which the operand scanner never
saw), so the production feed renamed nothing, read
nothing, and wrote nothing for them - the vsetvl
disease in a second family. The V-5d declaration
(description-side: operands.isa 'Rp1b' + the A0Reg /
A1Reg constant fields + the scan-lines rendering of
the pair's register shapes) declares:

  cm.mvsa01: srcs [A0Reg, A1Reg] -> [10, 11],
             dests [RP1, RP2 + 8] -> [rdrs1, rdrs2 + 8]
  cm.mva01s: srcs [RP1, RP2 + 8], dests [A0Reg, A1Reg]

The pair decodes under the ENABLE_ZCD == 0 branch, so
the words are decoded with Zcd disabled on the
MachInstWrapper.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pyisa.out.riscv.decoder import Decoder
from pyisa.riscv.runtime import MachInstWrapper

from o3.interfaces.inst_snapshot_ifc import snapshot_from_pyisa

_DEC = Decoder()


def _decode(w):
    mw = MachInstWrapper(w, 1)
    mw.disable_extension("zcd")
    return _DEC.decode_inst(mw)


def _word(name, r1, r2):
    for base in range(0x10000):
        w = base | (r1 << 7) | (r2 << 2)
        if (base >> 7) & 7 or (base >> 2) & 7:
            continue
        if _decode(w).__class__.__name__ == name:
            return w
    raise AssertionError(name)


def test_mvsa01_feed_declaration():
    inst = _decode(_word("Cm_mvsa01", 3, 4))
    assert inst.srcRegSpecs == ["A0Reg", "A1Reg"]
    assert inst.destRegSpecs == ["RP1", "RP2 + 8"]
    assert [inst.get_src_reg_idx(i) for i in range(2)] == [10, 11]
    assert [inst.get_dest_reg_idx(i) for i in range(2)] == [3, 12]
    snap = snapshot_from_pyisa(inst)
    assert snap.num_src_regs == 2
    assert snap.num_dest_regs == 2


def test_mva01s_feed_declaration():
    inst = _decode(_word("Cm_mva01s", 3, 4))
    assert inst.srcRegSpecs == ["RP1", "RP2 + 8"]
    assert inst.destRegSpecs == ["A0Reg", "A1Reg"]
    assert [inst.get_src_reg_idx(i) for i in range(2)] == [3, 12]
    assert [inst.get_dest_reg_idx(i) for i in range(2)] == [10, 11]
    snap = snapshot_from_pyisa(inst)
    assert snap.num_src_regs == 2
    assert snap.num_dest_regs == 2

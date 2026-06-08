# =========================================================================
# test_pymtl3_rtl_features.py
# =========================================================================
"""Comprehensive tests for PyMTL3 RTL Verilog generation features.

Tests each RTL feature covered in the pymtl3-modeling skill:
  1.  InPort/OutPort/Wire + @update (combinational)
  2.  @update_ff (sequential) with reset
  3.  Arithmetic: +, -, *
  4.  Bitwise: &, |, ^, ~
  5.  Shifts: <<, >>
  6.  Comparisons: ==, !=, <, >, <=, >=
  7.  concat, sext, zext
  8.  reduce_and, reduce_or, reduce_xor
  9.  BitStruct (basic and nested)
  10. RecvIfcRTL / SendIfcRTL interfaces
  11. PipeQueueRTL
  12. Interface arrays
  13. Parameterized components (mk_bits, construct(s, nbits=...))
  14. Component hierarchy (sub-components)
  15. if-else in @update blocks
"""

import pytest
from pymtl3 import *
from pymtl3.passes.backends.verilog import (
    VerilogPlaceholderPass,
    VerilogTranslationImportPass,
)
from pymtl3.stdlib.stream.ifcs import (
    RecvIfcRTL,
    SendIfcRTL,
)
from pymtl3.stdlib.stream.queues import PipeQueueRTL
from pymtl3.stdlib.test_utils import TestVectorSimulator

# =========================================================================
# Helper: run a component through Verilog translation + closed-loop test
# =========================================================================


def run_verilog_translation_test(dut, test_vectors, tv_in, tv_out):
    """Translate DUT to Verilog, import back, and run test vector simulation."""
    dut.elaborate()
    dut.set_metadata(VerilogTranslationImportPass.enable, True)
    dut.apply(VerilogPlaceholderPass())
    imported = VerilogTranslationImportPass()(dut)
    sim = TestVectorSimulator(imported, test_vectors, tv_in, tv_out)
    sim.run_test()


# =========================================================================
# 1. Basic InPort/OutPort + @update (combinational pass-through)
# =========================================================================


class PassThroughRTL(Component):
    def construct(s):
        s.in_ = InPort(Bits8)
        s.out = OutPort(Bits8)

        @update
        def up_comb():
            s.out @= s.in_


def test_passthrough_rtl():
    """Test basic InPort/OutPort with @update combinational."""
    # Pure Python simulation
    dut = PassThroughRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.in_ @= 0x00
    dut.sim_tick()
    assert dut.out == 0x00
    dut.in_ @= 0xAB
    dut.sim_tick()
    assert dut.out == 0xAB
    dut.in_ @= 0xFF
    dut.sim_tick()
    assert dut.out == 0xFF

    # Verilog translation test
    tv = [
        [0x00, 0x00],
        [0xAB, 0xAB],
        [0x55, 0x55],
        [0xFF, 0xFF],
    ]

    def tv_in(m, v):
        m.in_ @= v[0]

    def tv_out(m, v):
        assert m.out == v[1]

    run_verilog_translation_test(PassThroughRTL(), tv, tv_in, tv_out)


# =========================================================================
# 2. @update_ff (sequential) with reset
# =========================================================================


class RegRTL(Component):
    def construct(s):
        s.in_ = InPort(Bits8)
        s.out = OutPort(Bits8)

        @update_ff
        def up_seq():
            if s.reset:
                s.out <<= 0
            else:
                s.out <<= s.in_


def test_reg_rtl():
    """Test @update_ff sequential with reset."""
    dut = RegRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # After reset, out should be 0
    assert dut.out == 0
    dut.in_ @= 0x42
    dut.sim_tick()
    assert dut.out == 0x42
    dut.in_ @= 0x13
    dut.sim_tick()
    assert dut.out == 0x13

    # @update_ff has one-cycle delay: output from previous input
    tv = [
        [0x00, 0x00],  # reset value
        [0x42, 0x00],  # previous input was 0x00
        [0x13, 0x42],  # previous input was 0x42
        [0xFF, 0x13],  # previous input was 0x13
    ]

    def tv_in(m, v):
        m.in_ @= v[0]

    def tv_out(m, v):
        assert m.out == v[1]

    run_verilog_translation_test(RegRTL(), tv, tv_in, tv_out)


# =========================================================================
# 3. Arithmetic: +, -, *
# =========================================================================


class ArithRTL(Component):
    def construct(s):
        s.a = InPort(Bits8)
        s.b = InPort(Bits8)
        s.sum = OutPort(Bits8)
        s.diff = OutPort(Bits8)
        s.prod = OutPort(Bits16)

        @update
        def up_arith():
            s.sum @= s.a + s.b
            s.diff @= s.a - s.b
            s.prod @= zext(s.a, 16) * zext(s.b, 16)


def test_arith_rtl():
    """Test arithmetic operations: +, -, *."""
    dut = ArithRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.a @= 10
    dut.b @= 3
    dut.sim_tick()
    assert dut.sum == 13
    assert dut.diff == 7
    assert dut.prod == 30

    dut.a @= 100
    dut.b @= 200
    dut.sim_tick()
    assert dut.sum == (100 + 200) & 0xFF
    assert dut.diff == (100 - 200) & 0xFF
    assert dut.prod == 20000

    tv = [
        [10, 3, 13, 7, 30],
        [100, 200, (100 + 200) & 0xFF, (100 - 200) & 0xFF, 20000],
        [0, 0, 0, 0, 0],
    ]

    def tv_in(m, v):
        m.a @= v[0]
        m.b @= v[1]

    def tv_out(m, v):
        assert m.sum == v[2], f"sum: {m.sum} != {v[2]}"
        assert m.diff == v[3], f"diff: {m.diff} != {v[3]}"
        assert m.prod == v[4], f"prod: {m.prod} != {v[4]}"

    run_verilog_translation_test(ArithRTL(), tv, tv_in, tv_out)


# =========================================================================
# 4. Bitwise: &, |, ^, ~
# =========================================================================


class BitwiseRTL(Component):
    def construct(s):
        s.a = InPort(Bits8)
        s.b = InPort(Bits8)
        s.and_out = OutPort(Bits8)
        s.or_out = OutPort(Bits8)
        s.xor_out = OutPort(Bits8)
        s.not_out = OutPort(Bits8)

        @update
        def up_bitwise():
            s.and_out @= s.a & s.b
            s.or_out @= s.a | s.b
            s.xor_out @= s.a ^ s.b
            s.not_out @= ~s.a


def test_bitwise_rtl():
    """Test bitwise operations: &, |, ^, ~."""
    dut = BitwiseRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.a @= 0b11001100
    dut.b @= 0b10101010
    dut.sim_tick()
    assert dut.and_out == 0b10001000
    assert dut.or_out == 0b11101110
    assert dut.xor_out == 0b01100110
    assert dut.not_out == 0b00110011

    tv = [
        [
            0b11001100,
            0b10101010,
            0b10001000,
            0b11101110,
            0b01100110,
            0b00110011,
        ],
        [0xFF, 0x00, 0x00, 0xFF, 0xFF, 0x00],
        [0x0F, 0xF0, 0x00, 0xFF, 0xFF, 0xF0],
    ]

    def tv_in(m, v):
        m.a @= v[0]
        m.b @= v[1]

    def tv_out(m, v):
        assert m.and_out == v[2]
        assert m.or_out == v[3]
        assert m.xor_out == v[4]
        assert m.not_out == v[5]

    run_verilog_translation_test(BitwiseRTL(), tv, tv_in, tv_out)


# =========================================================================
# 5. Shifts: <<, >>
# =========================================================================


class ShiftRTL(Component):
    def construct(s):
        s.in_ = InPort(Bits8)
        s.shift_amt = InPort(Bits8)
        s.left = OutPort(Bits8)
        s.right = OutPort(Bits8)

        @update
        def up_shift():
            s.left @= s.in_ << s.shift_amt
            s.right @= s.in_ >> s.shift_amt


def test_shift_rtl():
    """Test shift operations: <<, >>."""
    dut = ShiftRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.in_ @= 0b00001111
    dut.shift_amt @= 2
    dut.sim_tick()
    assert dut.left == 0b00111100
    assert dut.right == 0b00000011

    dut.in_ @= 0b10000000
    dut.shift_amt @= 1
    dut.sim_tick()
    assert dut.left == 0  # shift left out
    assert dut.right == 0b01000000

    tv = [
        [0b00001111, 2, 0b00111100, 0b00000011],
        [0b10000000, 1, 0, 0b01000000],
        [0xFF, 4, 0xF0, 0x0F],
    ]

    def tv_in(m, v):
        m.in_ @= v[0]
        m.shift_amt @= v[1]

    def tv_out(m, v):
        assert m.left == v[2]
        assert m.right == v[3]

    run_verilog_translation_test(ShiftRTL(), tv, tv_in, tv_out)


# =========================================================================
# 6. Comparisons: ==, !=, <, >, <=, >=
# =========================================================================


class CmpRTL(Component):
    def construct(s):
        s.a = InPort(Bits8)
        s.b = InPort(Bits8)
        s.eq = OutPort(Bits1)
        s.neq = OutPort(Bits1)
        s.lt = OutPort(Bits1)
        s.gt = OutPort(Bits1)
        s.le = OutPort(Bits1)
        s.ge = OutPort(Bits1)

        @update
        def up_cmp():
            s.eq @= s.a == s.b
            s.neq @= s.a != s.b
            s.lt @= s.a < s.b
            s.gt @= s.a > s.b
            s.le @= s.a <= s.b
            s.ge @= s.a >= s.b


def test_cmp_rtl():
    """Test comparison operations: ==, !=, <, >, <=, >=."""
    dut = CmpRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.a @= 10
    dut.b @= 20
    dut.sim_tick()
    assert dut.eq == 0
    assert dut.neq == 1
    assert dut.lt == 1
    assert dut.gt == 0
    assert dut.le == 1
    assert dut.ge == 0

    dut.a @= 42
    dut.b @= 42
    dut.sim_tick()
    assert dut.eq == 1
    assert dut.neq == 0
    assert dut.lt == 0
    assert dut.gt == 0
    assert dut.le == 1
    assert dut.ge == 1

    tv = [
        [10, 20, 0, 1, 1, 0, 1, 0],
        [42, 42, 1, 0, 0, 0, 1, 1],
        [200, 100, 0, 1, 0, 1, 0, 1],
    ]

    def tv_in(m, v):
        m.a @= v[0]
        m.b @= v[1]

    def tv_out(m, v):
        assert m.eq == v[2]
        assert m.neq == v[3]
        assert m.lt == v[4]
        assert m.gt == v[5]
        assert m.le == v[6]
        assert m.ge == v[7]

    run_verilog_translation_test(CmpRTL(), tv, tv_in, tv_out)


# =========================================================================
# 7. concat, sext, zext
# =========================================================================


class ConcatExtRTL(Component):
    def construct(s):
        s.a = InPort(Bits8)
        s.b = InPort(Bits8)
        s.cat = OutPort(Bits16)
        s.se = OutPort(Bits16)
        s.ze = OutPort(Bits16)

        @update
        def up_cat():
            s.cat @= concat(s.a, s.b)
            s.se @= sext(s.a, 16)
            s.ze @= zext(s.a, 16)


def test_concat_ext_rtl():
    """Test concat, sext, zext."""
    dut = ConcatExtRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.a @= 0xAB
    dut.b @= 0xCD
    dut.sim_tick()
    assert dut.cat == 0xABCD
    # sext of 0xAB (171) = sign bit is 1, so negative
    assert dut.se == 0xFFAB
    assert dut.ze == 0x00AB

    dut.a @= 0x7F
    dut.b @= 0x00
    dut.sim_tick()
    assert dut.cat == 0x7F00
    assert dut.se == 0x007F  # sign bit is 0
    assert dut.ze == 0x007F

    tv = [
        [0xAB, 0xCD, 0xABCD, 0xFFAB, 0x00AB],
        [0x7F, 0x00, 0x7F00, 0x007F, 0x007F],
        [0x00, 0x00, 0x0000, 0x0000, 0x0000],
    ]

    def tv_in(m, v):
        m.a @= v[0]
        m.b @= v[1]

    def tv_out(m, v):
        assert m.cat == v[2]
        assert m.se == v[3]
        assert m.ze == v[4]

    run_verilog_translation_test(ConcatExtRTL(), tv, tv_in, tv_out)


# =========================================================================
# 8. reduce_and, reduce_or, reduce_xor
# =========================================================================


class ReduceRTL(Component):
    def construct(s):
        s.in_ = InPort(Bits8)
        s.and_r = OutPort(Bits1)
        s.or_r = OutPort(Bits1)
        s.xor_r = OutPort(Bits1)

        @update
        def up_reduce():
            s.and_r @= reduce_and(s.in_)
            s.or_r @= reduce_or(s.in_)
            s.xor_r @= reduce_xor(s.in_)


def test_reduce_rtl():
    """Test reduce_and, reduce_or, reduce_xor."""
    dut = ReduceRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    # 0xFF: all 1s
    dut.in_ @= 0xFF
    dut.sim_tick()
    assert dut.and_r == 1
    assert dut.or_r == 1
    assert dut.xor_r == 0  # 8 ones = even parity

    # 0x00: all 0s
    dut.in_ @= 0x00
    dut.sim_tick()
    assert dut.and_r == 0
    assert dut.or_r == 0
    assert dut.xor_r == 0

    # 0xAA: 10101010
    dut.in_ @= 0xAA
    dut.sim_tick()
    assert dut.and_r == 0
    assert dut.or_r == 1
    assert dut.xor_r == 0  # 4 ones = even

    # 0x01: 00000001
    dut.in_ @= 0x01
    dut.sim_tick()
    assert dut.and_r == 0
    assert dut.or_r == 1
    assert dut.xor_r == 1

    tv = [
        [0xFF, 1, 1, 0],
        [0x00, 0, 0, 0],
        [0xAA, 0, 1, 0],
        [0x01, 0, 1, 1],
    ]

    def tv_in(m, v):
        m.in_ @= v[0]

    def tv_out(m, v):
        assert m.and_r == v[1]
        assert m.or_r == v[2]
        assert m.xor_r == v[3]

    run_verilog_translation_test(ReduceRTL(), tv, tv_in, tv_out)


# =========================================================================
# 9. BitStruct (basic and nested)
# =========================================================================


@bitstruct
class Point:
    x: Bits8
    y: Bits8


@bitstruct
class Line:
    start: Point
    end_pt: Point


class BitStructBasicRTL(Component):
    def construct(s):
        s.in_ = InPort(Point)
        s.out = OutPort(Point)

        @update_ff
        def up_bs():
            if s.reset:
                s.out <<= Point(0, 0)
            else:
                s.out <<= Point(s.in_.x + 1, s.in_.y + 2)


def test_bitstruct_basic_rtl():
    """Test basic BitStruct with @update_ff."""
    dut = BitStructBasicRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    assert dut.out.x == 0 and dut.out.y == 0
    dut.in_ @= Point(5, 10)
    dut.sim_tick()
    assert dut.out.x == 6 and dut.out.y == 12

    # @update_ff has one-cycle delay
    tv = [
        [Point(0, 0), Point(0, 0)],  # reset value
        [Point(5, 10), Point(1, 2)],  # previous was (0,0)
        [Point(0, 0), Point(6, 12)],  # previous was (5,10)
        [Point(255, 254), Point(1, 2)],  # previous was (0,0)
    ]

    def tv_in(m, v):
        m.in_ @= v[0]

    def tv_out(m, v):
        assert m.out == v[1], f"out: {m.out} != {v[1]}"

    run_verilog_translation_test(BitStructBasicRTL(), tv, tv_in, tv_out)


class BitStructNestedRTL(Component):
    def construct(s):
        s.in_line = InPort(Line)
        s.out_mid = OutPort(Point)

        @update
        def up_nested():
            mid_x = (s.in_line.start.x + s.in_line.end_pt.x) >> 1
            mid_y = (s.in_line.start.y + s.in_line.end_pt.y) >> 1
            s.out_mid @= Point(mid_x, mid_y)


def test_bitstruct_nested_rtl():
    """Test nested BitStruct field access."""
    dut = BitStructNestedRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    start = Point(0, 0)
    end_pt = Point(10, 20)
    dut.in_line @= Line(start, end_pt)
    dut.sim_tick()
    assert dut.out_mid.x == 5
    assert dut.out_mid.y == 10

    tv = [
        [Line(Point(0, 0), Point(10, 20)), Point(5, 10)],
        [Line(Point(10, 10), Point(20, 20)), Point(15, 15)],
        # Bits8 wraps: 100+200=300%256=44, 44>>1=22=0x16; 200+100=300%256=44, 44>>1=22=0x16
        [Line(Point(100, 200), Point(200, 100)), Point(22, 22)],
    ]

    def tv_in(m, v):
        m.in_line @= v[0]

    def tv_out(m, v):
        assert m.out_mid == v[1], f"out_mid: {m.out_mid} != {v[1]}"

    run_verilog_translation_test(BitStructNestedRTL(), tv, tv_in, tv_out)


# =========================================================================
# 10. RecvIfcRTL / SendIfcRTL interfaces
# =========================================================================


class RecvSendRTL(Component):
    def construct(s):
        s.recv = RecvIfcRTL(Bits8)
        s.send = SendIfcRTL(Bits8)
        s.store = Wire(Bits8)
        s.enable = Wire(Bits1)

        @update
        def up_enable():
            s.enable @= s.recv.val & s.send.rdy

        @update_ff
        def up_recv_send():
            if s.reset:
                s.store <<= 0
            elif s.enable:
                s.store <<= s.recv.msg

        @update
        def up_send():
            s.send.msg @= s.store + 1
            s.send.val @= s.recv.val

        @update
        def up_recv_rdy():
            s.recv.rdy @= s.send.rdy


def test_recv_send_rtl():
    """Test RecvIfcRTL and SendIfcRTL interfaces."""
    dut = RecvSendRTL()
    dut.elaborate()
    dut.set_metadata(VerilogTranslationImportPass.enable, True)
    dut.apply(VerilogPlaceholderPass())
    imported = VerilogTranslationImportPass()(dut)
    imported.apply(DefaultPassGroup())
    imported.sim_reset()
    imported.recv.msg @= 0x05
    imported.recv.val @= 1
    imported.send.rdy @= 1
    imported.sim_tick()
    assert imported.send.msg == 0x06  # reg + 1
    assert imported.send.val == 1


# =========================================================================
# 11. PipeQueueRTL
# =========================================================================


class PipeQueueRTLComp(Component):
    def construct(s):
        s.recv = RecvIfcRTL(Bits8)
        s.send = SendIfcRTL(Bits8)
        s.q = PipeQueueRTL(Bits8, num_entries=2)
        s.q.recv //= s.recv
        s.send //= s.q.send


def test_pipe_queue_rtl():
    """Test PipeQueueRTL with enqueue/dequeue."""
    dut = PipeQueueRTLComp()
    dut.elaborate()
    dut.set_metadata(VerilogTranslationImportPass.enable, True)
    dut.apply(VerilogPlaceholderPass())
    imported = VerilogTranslationImportPass()(dut)
    imported.apply(DefaultPassGroup())
    imported.sim_reset()
    imported.recv.msg @= 0x42
    imported.recv.val @= 1
    imported.send.rdy @= 1
    imported.sim_tick()
    assert imported.send.msg == 0x42
    assert imported.send.val == 1


# =========================================================================
# 12. Interface arrays
# =========================================================================


class IfcArrayRTL(Component):
    def construct(s, n=4):
        s.in_ = [RecvIfcRTL(Bits8) for _ in range(n)]
        s.out = SendIfcRTL(Bits8)
        s.store = Wire(Bits8)
        s.sel = InPort(Bits2)
        s.gated_val = Wire(Bits1)

        @update
        def up_gate():
            s.gated_val @= s.in_[s.sel].val & s.out.rdy

        @update_ff
        def up_ifc_array():
            if s.reset:
                s.store <<= 0
            elif s.gated_val:
                s.store <<= s.in_[s.sel].msg

        @update
        def up_out():
            s.out.msg @= s.store
            s.out.val @= s.in_[s.sel].val

        @update
        def up_rdy():
            for i in range(n):
                s.in_[i].rdy @= s.out.rdy


def test_ifc_array_rtl():
    """Test interface arrays."""
    dut = IfcArrayRTL()
    dut.elaborate()
    dut.set_metadata(VerilogTranslationImportPass.enable, True)
    dut.apply(VerilogPlaceholderPass())
    imported = VerilogTranslationImportPass()(dut)
    imported.apply(DefaultPassGroup())
    imported.sim_reset()
    imported.sel @= 0
    imported.in_[0].msg @= 0xAA
    imported.in_[0].val @= 1
    imported.out.rdy @= 1
    imported.sim_tick()
    assert imported.out.msg == 0xAA
    assert imported.out.val == 1


# =========================================================================
# 13. Parameterized components (mk_bits, construct(s, nbits=...))
# =========================================================================


class ParamRegFileRTL(Component):
    def construct(s, nbits=32, num_entries=8):
        addr_bits = max(1, (num_entries - 1).bit_length())
        s.raddr = InPort(mk_bits(addr_bits))
        s.waddr = InPort(mk_bits(addr_bits))
        s.wdata = InPort(mk_bits(nbits))
        s.wen = InPort(Bits1)
        s.rdata = OutPort(mk_bits(nbits))
        s.regs = [Wire(mk_bits(nbits)) for _ in range(num_entries)]

        @update_ff
        def up_rf():
            if s.reset:
                for i in range(num_entries):
                    s.regs[i] <<= 0
            else:
                if s.wen:
                    s.regs[s.waddr] <<= s.wdata
                s.rdata <<= s.regs[s.raddr]


def test_param_regfile_rtl():
    """Test parameterized register file with mk_bits."""
    dut = ParamRegFileRTL(nbits=16, num_entries=4)
    dut.elaborate()
    dut.set_metadata(VerilogTranslationImportPass.enable, True)
    dut.apply(VerilogPlaceholderPass())
    imported = VerilogTranslationImportPass()(dut)
    imported.apply(DefaultPassGroup())
    imported.sim_reset()
    imported.waddr @= 1
    imported.wdata @= 0xBEEF
    imported.wen @= 1
    imported.raddr @= 0
    imported.sim_tick()
    imported.raddr @= 1
    imported.wen @= 0
    imported.sim_tick()
    assert imported.rdata == 0xBEEF

    # Also test with different parameterization
    dut2 = ParamRegFileRTL(nbits=8, num_entries=16)
    dut2.elaborate()
    dut2.set_metadata(VerilogTranslationImportPass.enable, True)
    dut2.apply(VerilogPlaceholderPass())
    imported2 = VerilogTranslationImportPass()(dut2)
    imported2.apply(DefaultPassGroup())
    imported2.sim_reset()
    imported2.waddr @= 5
    imported2.wdata @= 0xAB
    imported2.wen @= 1
    imported2.raddr @= 0
    imported2.sim_tick()
    imported2.raddr @= 5
    imported2.wen @= 0
    imported2.sim_tick()
    assert imported2.rdata == 0xAB


# =========================================================================
# 14. Component hierarchy (sub-components)
# =========================================================================


class SubAdderRTL(Component):
    def construct(s, nbits=8):
        s.a = InPort(mk_bits(nbits))
        s.b = InPort(mk_bits(nbits))
        s.out = OutPort(mk_bits(nbits))

        @update
        def up_add():
            s.out @= s.a + s.b


class TopHierarchyRTL(Component):
    def construct(s, nbits=8):
        s.in_a = InPort(mk_bits(nbits))
        s.in_b = InPort(mk_bits(nbits))
        s.in_c = InPort(mk_bits(nbits))
        s.out = OutPort(mk_bits(nbits))
        s.add1 = SubAdderRTL(nbits=nbits)
        s.add2 = SubAdderRTL(nbits=nbits)
        s.add1.a //= s.in_a
        s.add1.b //= s.in_b
        s.add2.a //= s.add1.out
        s.add2.b //= s.in_c
        s.out //= s.add2.out


def test_hierarchy_rtl():
    """Test component hierarchy with sub-components."""
    dut = TopHierarchyRTL(nbits=8)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.in_a @= 10
    dut.in_b @= 20
    dut.in_c @= 5
    dut.sim_tick()
    assert dut.out == 35

    tv = [
        [10, 20, 5, 35],
        [100, 100, 55, (100 + 100 + 55) & 0xFF],
        [0, 0, 0, 0],
    ]

    def tv_in(m, v):
        m.in_a @= v[0]
        m.in_b @= v[1]
        m.in_c @= v[2]

    def tv_out(m, v):
        assert m.out == v[3]

    run_verilog_translation_test(TopHierarchyRTL(nbits=8), tv, tv_in, tv_out)


# =========================================================================
# 15. if-else in @update blocks
# =========================================================================


class MuxRTL(Component):
    def construct(s):
        s.sel = InPort(Bits2)
        s.a = InPort(Bits8)
        s.b = InPort(Bits8)
        s.c = InPort(Bits8)
        s.d = InPort(Bits8)
        s.out = OutPort(Bits8)

        @update
        def up_mux():
            if s.sel == 0:
                s.out @= s.a
            elif s.sel == 1:
                s.out @= s.b
            elif s.sel == 2:
                s.out @= s.c
            else:
                s.out @= s.d


def test_mux_rtl():
    """Test if-elif-else in @update blocks."""
    dut = MuxRTL()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.a @= 0xAA
    dut.b @= 0xBB
    dut.c @= 0xCC
    dut.d @= 0xDD
    dut.sel @= 0
    dut.sim_tick()
    assert dut.out == 0xAA
    dut.sel @= 1
    dut.sim_tick()
    assert dut.out == 0xBB
    dut.sel @= 2
    dut.sim_tick()
    assert dut.out == 0xCC
    dut.sel @= 3
    dut.sim_tick()
    assert dut.out == 0xDD

    tv = [
        [0, 0xAA, 0xBB, 0xCC, 0xDD, 0xAA],
        [1, 0xAA, 0xBB, 0xCC, 0xDD, 0xBB],
        [2, 0xAA, 0xBB, 0xCC, 0xDD, 0xCC],
        [3, 0xAA, 0xBB, 0xCC, 0xDD, 0xDD],
    ]

    def tv_in(m, v):
        m.sel @= v[0]
        m.a @= v[1]
        m.b @= v[2]
        m.c @= v[3]
        m.d @= v[4]

    def tv_out(m, v):
        assert m.out == v[5]

    run_verilog_translation_test(MuxRTL(), tv, tv_in, tv_out)


# =========================================================================
# Bonus: Parameterized counter (int-to-Bits conversion)
# =========================================================================


class ParamCounterRTL(Component):
    def construct(s, max_val=16):
        counter_bits = (max_val - 1).bit_length()
        s.en = InPort(Bits1)
        s.count = OutPort(mk_bits(counter_bits))
        s.threshold = mk_bits(counter_bits)(max_val - 1)
        s.gated_en = Wire(Bits1)

        @update
        def up_gate():
            s.gated_en @= s.en & (s.count != s.threshold)

        @update_ff
        def up_counter():
            if s.reset:
                s.count <<= 0
            elif s.gated_en:
                s.count <<= s.count + 1


def test_param_counter_rtl():
    """Test parameterized counter with int-to-Bits conversion."""
    dut = ParamCounterRTL(max_val=8)
    dut.elaborate()
    dut.set_metadata(VerilogTranslationImportPass.enable, True)
    dut.apply(VerilogPlaceholderPass())
    imported = VerilogTranslationImportPass()(dut)
    imported.apply(DefaultPassGroup())
    imported.sim_reset()
    assert imported.count == 0
    imported.en @= 1
    for i in range(6):
        imported.sim_tick()
        assert imported.count == i + 1
    # After reaching threshold, should stay
    imported.sim_tick()
    assert imported.count == 7

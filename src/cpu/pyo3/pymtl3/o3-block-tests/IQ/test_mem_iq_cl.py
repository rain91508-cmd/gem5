"""MemIQCL tests — STA/STD/LDA splitting (2026-07-09, G6 fix)."""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_int_iq  # reuse IQ conftest setup

# Import MemIQCL directly
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

import types
if "o3" not in sys.modules:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
    sys.modules["o3"] = _o3_module
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup


def make_mem_iq(**kwargs):
    from o3.mem_iq_cl import MemIQCL
    dut = MemIQCL(**kwargs)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.iq_issue.method = lambda req: None
    return dut


class TestMemIQSTASTD:
    """STA/STD/LDA splitting (ADR 0027, G2 fix)."""

    def test_store_creates_sta_and_std_entries(self):
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=8)

        # Use NOT-ready source to prevent immediate issue
        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_store=True)
        req.inst = type('MockInst', (), {
            'seqnum': 42, 'tid': 0, 'op_class': 'LSU_INT_STORE',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)
        dut.sim_tick()

        # Count valid entries
        sta = std = 0
        for e in dut.state_entries:
            if e["valid"]:
                if e.get("uop_type") == "STA":
                    sta += 1
                elif e.get("uop_type") == "STD":
                    std += 1
        assert sta == 1
        assert std == 1

    def test_sta_issues_with_uop_type(self):
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=8)
        issues = []
        dut.iq_issue.method = lambda req: issues.append(req)

        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[True], is_store=True)
        req.inst = type('MockInst', (), {
            'seqnum': 42, 'tid': 0, 'op_class': 'LSU_INT_STORE',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)
        dut.sim_tick()
        dut.sim_tick()

        # STA should issue (all srcs ready), STD may not (has data dependency)
        uops = [r.uop_type for r in issues]
        from o3.interfaces.iq_issue_ifc import MemUopType
        assert MemUopType.STA in uops

    def test_load_creates_lda_entry(self):
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=8)

        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_load=True)
        req.inst = type('MockInst', (), {
            'seqnum': 42, 'tid': 0, 'op_class': 'LSU_INT_LOAD',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)
        dut.sim_tick()

        lda = sum(1 for e in dut.state_entries
                  if e["valid"] and e.get("uop_type") == "LDA")
        assert lda == 1

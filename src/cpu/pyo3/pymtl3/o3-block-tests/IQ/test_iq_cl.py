"""IQCL parent component tests (2026-07-09 grilling, ADR 0028).

Tests the IQ parent that composes 5 per-cluster IQ sub-components
(Int/Float/Branch/Vector/Mem) and routes Dispatch by op_class.
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_iq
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


class TestDispatchRdy:
    """IQ-1: _dispatch_rdy must be conservative (AND all clusters).

    The target cluster is determined by op_class at dispatch time, but rdy()
    has no access to the request. Using `or` is permissive/unsafe: dispatch
    could call into a full cluster. Using `and` is conservative/safe: stalls
    until ALL clusters have space (no risk of dispatching to a full cluster).
    """

    def test_rdy_true_when_all_clusters_have_space(self):
        """Baseline: empty IQs → rdy() True."""
        dut = make_iq(cfg_iq_size_int=4, cfg_iq_size_float=4,
                      cfg_iq_size_branch=4, cfg_iq_size_vector=4,
                      cfg_iq_size_mem=4)
        assert dut.iq_dispatch.rdy() is True

    def test_rdy_false_when_int_iq_full_but_others_have_space(self):
        """IQ-1 RED: int_iq full, float_iq has space → rdy() must be False.

        With current buggy `or` logic, rdy() returns True (because float_iq
        has space), allowing dispatch to attempt routing an INT instruction
        into a full int_iq — causing RuntimeError or silent drop.
        With the `and` fix, rdy() returns False (conservative stall).
        """
        dut = make_iq(cfg_iq_size_int=2, cfg_iq_size_float=4,
                      cfg_iq_size_branch=4, cfg_iq_size_vector=4,
                      cfg_iq_size_mem=4)
        # Fill int_iq to capacity with not-ready INT instructions
        # (not-ready srcs keep them in the IQ — they won't issue)
        dut.iq_dispatch(_make_req(seqnum=1, num_src=1, ready_src=[False]))
        dut.sim_tick()
        dut.iq_dispatch(_make_req(seqnum=2, num_src=1, ready_src=[False]))
        dut.sim_tick()
        # int_iq should now be full (2/2 entries)
        int_full = all(e["valid"] for e in dut.int_iq.pending_entries)
        assert int_full, "Test setup failed: int_iq not full"
        # float_iq should be empty (has space)
        assert any(not e["valid"] for e in dut.float_iq.pending_entries)
        # IQ-1: parent rdy() must be False because int_iq is full,
        # even though float_iq has space.
        assert dut.iq_dispatch.rdy() is False

    def test_rdy_false_when_any_single_cluster_full(self):
        """IQ-1: filling any one cluster must stall dispatch.

        Tests each cluster independently to ensure no `or` short-circuit
        can mask a full cluster.
        """
        # Test float_iq full
        dut = make_iq(cfg_iq_size_int=4, cfg_iq_size_float=2,
                      cfg_iq_size_branch=4, cfg_iq_size_vector=4,
                      cfg_iq_size_mem=4)
        dut.iq_dispatch(_make_req(seqnum=1, op_class='FPU_ADD_S',
                                  num_src=1, ready_src=[False]))
        dut.sim_tick()
        dut.iq_dispatch(_make_req(seqnum=2, op_class='FPU_ADD_S',
                                  num_src=1, ready_src=[False]))
        dut.sim_tick()
        float_full = all(e["valid"] for e in dut.float_iq.pending_entries)
        assert float_full, "Test setup failed: float_iq not full"
        assert dut.iq_dispatch.rdy() is False

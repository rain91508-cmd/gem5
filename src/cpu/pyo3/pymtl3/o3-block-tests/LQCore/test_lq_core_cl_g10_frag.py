"""G10-4 (2026-09-30): same-cycle double-fragment coverage.

The LSQ audit found two Batch-5/Batch-6 paths with ZERO test coverage:

  1. D-Cache side (Batch 6 batch drain, lq_core_cl.py): BOTH split-frag
     responses staged in the resp FIFO in the SAME cycle must merge
     correctly in EITHER drain order (frag1-processed-first merge at
     :1513-1591 vs frag0-processed-first merge at :1597-1673), firing the
     completion side-effect set exactly ONCE (lsq_execute_resp +
     fu_real_complete + sb_setReg).  Existing tests only covered the
     cross-cycle arrival order.

  2. DTLB side (Batch 5 peer-fragment correction, lq_core_cl.py:1005-1024):
     when BOTH fragment translations are delivered in the SAME cycle, the
     outcome computed from committed state is "pending" (the peer fragment
     is still only in the pending queue, not yet applied); the correction
     block must upgrade it by scanning the pending queue for the peer --
     to "ok" (both fragments clean) or "fault_complete" (either fragment
     faulted, fault merged with frag0 priority).  Also only cross-cycle
     arrivals were tested before.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lq_core
from o3.interfaces.types import FaultInfo
from o3.interfaces.lsq_types import SplitRecord
from o3.interfaces.lsq_dcache_ifc import LoadDCacheResp


def _make_split_entry(dut):
    """Insert a size-8 load and inject its split dict (established
    pattern from TestSplitUnalignedDCacheAccess).  Does NOT translate
    the fragments -- callers drive set_phys_addr themselves."""
    dut.dcache_load_pa_req.method = lambda *a, **k: None
    dut.insert(0, seqnum=1, size=8, sq_head=0)
    dut.sim_tick()
    dut.sim_tick()
    dut.state_lq[0].split = SplitRecord(
        frag0_paddr= 0x0FFC,
        frag0_size= 4,
        frag1_paddr= 0x1000,
        frag1_size= 4,
        )


def _make_split_entry_ready(dut):
    """_make_split_entry + cross-cycle translation of both fragments ->
    fsm == 'waiting_split_resp' (both D-Cache frag requests fired)."""
    _make_split_entry(dut)
    dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
    dut.sim_tick()  # frag0 translated
    dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
    dut.sim_tick()  # both translated -> split path fires
    assert dut.state_lq[0].fsm == "waiting_split_resp"


def _spy_completion(dut):
    resp_calls = []
    fu_calls = []
    sb_calls = []
    dut.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
    dut.fu_real_complete.method = lambda *a, **k: fu_calls.append(a)
    dut.sb_setReg.method = lambda *a, **k: sb_calls.append(a)
    return resp_calls, fu_calls, sb_calls


class TestG10SameCycleDCacheFragMerge:
    """Batch-6 batch drain: both frag responses staged back-to-back merge
    in either FIFO order, with exactly one completion side-effect set.
    Staging takes two ticks: tick 1's @update_ff commits the staged
    responses into the resp FIFO; tick 2's @update_once drains BOTH in a
    single pass -- that single-pass dual-frag drain is the scenario under
    test (a tick is [update_once, update_ff]).

    NOTE (G10-4 finding): the tests build the DUT with
    cfg_ResponseBufferDepth=3 -- the REAL core value (params.py:112).  The
    LQCoreCL standalone default of 1 makes a second same-cycle dcache_resp
    push ILLEGAL under the R20 rdy contract (state_count + occupied <=
    depth); at depth=1 the two pushes would coalesce into slot 0 and the
    older fragment would be silently lost."""

    def test_same_cycle_frag0_then_frag1_merges_once(self):
        """Both frags staged before ONE tick, frag0 first in the FIFO:
        the frag1-processed merge path fires the full side-effect set
        exactly once with the bit-merged data."""
        dut = make_lq_core(cfg_ResponseBufferDepth=3)
        _make_split_entry_ready(dut)
        resp_calls, fu_calls, sb_calls = _spy_completion(dut)
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=0)
        )
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=0)
        )
        dut.sim_tick()  # tick 1: ff commits both staged resps into the FIFO
        dut.sim_tick()  # tick 2: ONE batch-drain pass merges both frags
        assert dut.state_lq[0].completed is True
        assert dut.state_lq[0].data == 0xAABB | (0xCCDD << (4 * 8))
        assert dut.state_lq[0].fsm == "complete"
        assert len(resp_calls) == 1, (
            f"expected ONE lsq_execute_resp, got {len(resp_calls)}"
        )
        assert len(fu_calls) == 1
        assert len(sb_calls) == 1

    def test_same_cycle_frag1_then_frag0_merges_once(self):
        """Both frags staged before ONE tick, frag1 FIRST in the FIFO:
        the frag0-processed merge path (fsm=='waiting_split_resp' gate)
        must produce the identical outcome."""
        dut = make_lq_core(cfg_ResponseBufferDepth=3)
        _make_split_entry_ready(dut)
        resp_calls, fu_calls, sb_calls = _spy_completion(dut)
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=0)
        )
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=0)
        )
        dut.sim_tick()  # tick 1: ff commits both staged resps into the FIFO
        dut.sim_tick()  # tick 2: ONE batch-drain pass merges both frags
        assert dut.state_lq[0].completed is True
        assert dut.state_lq[0].data == 0xAABB | (0xCCDD << (4 * 8))
        assert dut.state_lq[0].fsm == "complete"
        assert len(resp_calls) == 1
        assert len(fu_calls) == 1
        assert len(sb_calls) == 1

    def test_same_cycle_merge_fault_prefers_frag0(self):
        """Both fragments fault in the same cycle: the merged fault is
        frag0's (lower address priority), delivered once."""
        dut = make_lq_core(cfg_ResponseBufferDepth=3)
        _make_split_entry_ready(dut)
        resp_calls, fu_calls, sb_calls = _spy_completion(dut)
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xAABB, fault=7)
        )
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=True, data=0xCCDD, fault=9)
        )
        dut.sim_tick()  # tick 1: ff commits both staged resps into the FIFO
        dut.sim_tick()  # tick 2: ONE batch-drain pass merges both frags
        assert dut.state_lq[0].completed is True
        assert len(resp_calls) == 1
        fi = resp_calls[0][0].fault_info
        assert fi.fault_valid is True
        assert fi.fault_code == 7, (
            f"expected frag0's fault code 7, got {fi.fault_code}"
        )


class TestG10SameCycleDTLBPeerFrag:
    def test_same_cycle_peer_frag_upgrades_pending_to_ok(self):
        """Both fragment translations delivered in the SAME cycle (no tick
        between the two set_phys_addr calls): the first outcome computed
        from committed state is "pending"; the second call's peer-frag
        scan finds the first in the pending queue and upgrades to "ok".
        After one tick both fragments are applied and the split path
        fires both D-Cache requests."""
        dut = make_lq_core(cfg_ResponseBufferDepth=3)
        _make_split_entry(dut)
        dcache_calls = []
        dut.dcache_load_pa_req.method = (
            lambda *a, **k: dcache_calls.append(a)
        )
        out0 = dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        out1 = dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        assert out0[0] == "pending", (
            f"frag0 outcome (committed state, no peer applied yet) "
            f"expected 'pending', got {out0[0]}"
        )
        assert out1[0] == "ok", (
            f"frag1 outcome expected peer-corrected 'ok', got {out1[0]}"
        )
        dut.sim_tick()
        assert dut.state_lq[0].split.frag0_valid is True
        assert dut.state_lq[0].split.frag1_valid is True
        assert dut.state_lq[0].fsm == "waiting_split_resp"
        assert len(dcache_calls) == 2  # frag0 + frag1 D-Cache requests

    def test_same_cycle_peer_frag_fault_on_frag1(self):
        """Same-cycle delivery, frag1 carries a fault: the peer-frag scan
        upgrades frag1's 'pending' to 'fault_complete' carrying frag1's
        fault code."""
        dut = make_lq_core(cfg_ResponseBufferDepth=3)
        _make_split_entry(dut)
        out0 = dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False)
        out1 = dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True,
                                 fault=FaultInfo(fault_valid=True, fault_code=5))
        assert out0[0] == "pending"
        assert out1[0] == "fault_complete", (
            f"expected peer-corrected 'fault_complete', got {out1[0]}"
        )
        assert out1[1].fault_valid is True
        assert out1[1].fault_code == 5

    def test_same_cycle_peer_frag_fault_on_frag0(self):
        """Same-cycle delivery, frag0 carries the fault (arrives first):
        frag0's own outcome has no peer yet ('pending'); frag1's clean
        translation scans the pending queue, finds frag0's fault and
        upgrades to 'fault_complete' with frag0's fault code (frag0
        priority)."""
        dut = make_lq_core(cfg_ResponseBufferDepth=3)
        _make_split_entry(dut)
        out0 = dut.set_phys_addr(idx=0, phys_addr=0x0FFC, is_frag1=False,
                                 fault=FaultInfo(fault_valid=True, fault_code=5))
        out1 = dut.set_phys_addr(idx=0, phys_addr=0x1000, is_frag1=True)
        assert out0[0] == "pending"
        assert out1[0] == "fault_complete", (
            f"expected peer-corrected 'fault_complete' from frag0's "
            f"fault, got {out1[0]}"
        )
        assert out1[1].fault_valid is True
        assert out1[1].fault_code == 5

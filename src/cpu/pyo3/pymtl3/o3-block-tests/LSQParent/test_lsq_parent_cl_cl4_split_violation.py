"""CL-4 regression: split-store frag0 violation scan must not be lost.

Defect (CL-4 Phase 1, defect B): a store crossing a 64B cache line is
split into frag0/frag1.  Split stores are non-forwardable by design
(ADR 0021 C10), so the translate-time violation scan is the only safety
net for a younger load that already read stale data.  When the second
fragment's translation landed, SQStoreCL staged BOTH fragments' scans
and fired both violation_check calls in the same cycle into
LQCoreCL's single pending slot -- the frag1 call overwrote frag0's
payload and the frag0 scan never ran.

Fix (option i): SQStoreCL serializes the scans through a producer-side
FIFO (one violation_check per cycle), and a store with a queued scan
still counts as un-scanned for the sq_oldest_unscanned watermark.

This test reproduces the ACT Zicclsm c.sdsp geometry at block level:
an 8B store at 0x2039 (frag0 = [0x2039,0x2040) size 7, frag1 =
[0x2040,0x2041) size 1) and a younger 8B load at 0x2038 covering
[0x2038,0x2040) -- it overlaps frag0 ONLY.  The load executes (PA
known) before the store's translations land.  The frag0 scan is the
only scan that can catch it: violation_signal must fire for the load.
On the pre-fix model no violation fires (frag0's scan is dropped and
frag1 does not overlap), so this test fails there.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent
from o3.interfaces.types import FaultInfo


class TestCL4SplitStoreFrag0Violation:
    def test_frag0_only_overlap_load_is_flagged(self):
        dut = make_lsq_parent()
        viol_calls = []
        dut.violation_signal.method = lambda *a, **k: viol_calls.append(a)
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: None

        STORE_PA = 0x2039  # 8B store: frag0 [0x2039,0x2040), frag1 [0x2040,0x2041)
        LOAD_PA = 0x2038  # 8B load: [0x2038,0x2040) -- frag0 overlap only

        # Older store (seqnum=1) dispatched first, so the load's
        # dispatch-time SQ snapshot is above the store's alloc index.
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x200, mem_size=8)
        dut.sim_tick()
        dut.sim_tick()  # insert commits

        # Younger load (seqnum=2): dispatch, execute, translate -- its PA
        # is known and it has read (stale) data before the store's PA
        # exists.  The store has not drained; it has not even translated.
        lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0x100, mem_size=8)
        dut.sim_tick()
        dut.sim_tick()  # insert commits
        dut.execute_load(lq_idx, vaddr=LOAD_PA, tid=0)
        dut.sim_tick()  # process execute -> DTLB req
        dut.translate_result(lq_idx, LOAD_PA, FaultInfo(), False, 0)
        dut.sim_tick()  # parent: translate -> pending set_phys_addr on LQ
        dut.sim_tick()  # LQ: set_phys_addr -> eff_addr_valid, translated

        # Older store executes: the 64B-line crossing makes it split.
        dut.execute_store_addr(sq_idx, vaddr=STORE_PA, tid=0)
        dut.execute_store_data(sq_idx, data=0x1F2D3C4B5A6879E5, tid=0)
        dut.sim_tick()  # process execute -> two DTLB reqs
        dut.sim_tick()
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry["split"] is not None, "store should be split"
        assert entry["split"]["frag0_size"] == 7
        assert entry["split"]["frag1_size"] == 1

        # frag0 translation lands first.
        sq_frag0_tag = 1 << (dut.cfg_tag_n + 1)
        dut.translate_result(sq_frag0_tag, STORE_PA, FaultInfo(), False, 0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["split"]["frag0_valid"] is True
        assert dut.sq_store.state_sq[sq_idx]["eff_addr_valid"] is False

        # frag1 translation lands: both fragment scans are staged.  With
        # serialized pushes the frag0 scan issues on the first cycle and
        # frag1's on the next; the LQ processes each in turn.
        sq_frag1_tag = (1 << (dut.cfg_tag_n + 1)) | (1 << dut.cfg_tag_n)
        dut.translate_result(sq_frag1_tag, STORE_PA + 7, FaultInfo(), False, 0)
        for _ in range(8):
            dut.sim_tick()

        assert dut.sq_store.state_sq[sq_idx]["eff_addr_valid"] is True
        assert len(viol_calls) > 0, (
            "violation_signal must fire: the frag0 scan is the only one "
            "covering the younger load, and it must not be lost "
            f"(viol_calls={viol_calls})"
        )
        # The violator named by the signal is the younger load (seqnum=2):
        # violation_signal(tid, load_seq, load_pc, violator_rob_idx, ...).
        assert any(
            len(a) >= 2 and a[1] == 2 for a in viol_calls
        ), f"violation should name load seqnum=2 (viol_calls={viol_calls})"

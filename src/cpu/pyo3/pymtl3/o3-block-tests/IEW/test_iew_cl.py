"""IEWCL parent-block tests.

Spec reference: IEW Block Spec, ADR 0025 (WriteBack pop-time squash).
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_iew


class TestIcSquashFanOut:
    """IEW-2: ic_squash from IEWControl must fan out to WriteBack.

    ADR 0025 requires WriteBack to receive squash boundaries for
    pop-time completion squash. Without it, state_squash_boundary
    is never updated and pop-time squash detection is dead.
    """

    def test_bc_iew_squash_propagates_to_writeback_pending(self):
        """RED: bc_iew_squash(tid, seqnum) must set
        write_back.pending_squash_boundary[tid] after one sim_tick.

        The IEWCL up_control @update_once block currently fans
        ic_squash to dispatch/iq/lsq but NOT to write_back.
        """
        dut = make_iew()
        # Drive squash signal: tid=0, seqnum=100
        dut.bc_iew_squash(0, 100)
        dut.sim_tick()
        # WriteBack.ic_squash CalleeIfcCL sets pending_squash_boundary[tid].
        assert dut.write_back.pending_squash_boundary[0] == 100, (
            "IEW-2: ic_squash not fanned out to WriteBack — "
            "pending_squash_boundary[0] is still 0"
        )

    def test_bc_iew_squash_per_thread_isolation(self):
        """RED: Squash for tid=1 must not affect tid=0's boundary.

        Uses cfg_max_threads=2 so tid=1 is a valid index.
        """
        dut = make_iew(cfg_max_threads=2)
        dut.bc_iew_squash(1, 300)
        dut.sim_tick()
        assert dut.write_back.pending_squash_boundary[1] == 300
        assert dut.write_back.pending_squash_boundary[0] == 0, (
            "IEW-2: tid=0 boundary should be unaffected by tid=1 squash"
        )

    def test_bc_iew_squash_clears_pending_in_parent(self):
        """The parent's pending_ic_squash_seqnum[tid] is cleared after
        fan-out (consumed by up_control).
        """
        dut = make_iew()
        dut.bc_iew_squash(0, 400)
        dut.sim_tick()
        assert dut.pending_ic_squash_seqnum[0] == 0, (
            "IEW-2: parent pending_ic_squash_seqnum[0] should be cleared "
            "after up_control fans out ic_squash"
        )

    def test_writeback_ic_squash_signature_is_tid_seqnum(self):
        """Verify WriteBack.ic_squash CalleeIfcCL method signature is
        (tid, seqnum) — tid first, seqnum second. This guards against
        argument-order bugs in the fan-out call.
        """
        dut = make_iew()
        # Spy on WriteBack's ic_squash method
        captured = []
        original = dut.write_back.ic_squash.method
        def _spy(tid, seqnum):
            captured.append((tid, seqnum))
            original(tid, seqnum)
        dut.write_back.ic_squash.method = _spy

        dut.bc_iew_squash(0, 555)
        dut.sim_tick()
        assert captured == [(0, 555)], (
            f"IEW-2: WriteBack.ic_squash not called or wrong args: {captured}"
        )

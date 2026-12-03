"""LSQParentCL ADR 0033 Layer 4d tests.

ADR 0033 §9 (Q13) + §10: LSQ owns fu_real_complete for LDA (load) completion.
The FUPool fires fu_real_complete for non-LDA uops (Layer 4c); LSQ fires it
for LDA uops at all completion sites:
  - Q13 squashed LDA fast path: IMMEDIATELY at execute_load cycle (no D-Cache)
  - Translation fault LDA: at translate_result cycle
  - Normal LDA completion: at D-Cache response cycle
  - Forward hit LDA: at forward_query cycle (LQCoreCL)
  - Split merge LDA: at D-Cache frag merge cycle (LQCoreCL)

LSQ parent must:
  1. Expose fu_real_complete CallerIfcCL port
  2. Accept cluster_id/iq_local_id on execute_load (forwarded by FUPool's
     fu_complete_lsq_load call)
  3. Store cluster_id/iq_local_id on the LQ entry so completion sites can fire
  4. Fire fu_real_complete at every LDA completion site
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import pytest
from o3.interfaces.types import FaultInfo
from conftest import make_lsq_parent
from o3.interfaces.lsq_dcache_ifc import LoadDCacheResp
from o3.params import O3Params as P


class TestFuRealCompletePort:
    """ADR 0033 §10: LSQ parent must expose fu_real_complete CallerIfcCL."""

    def test_fu_real_complete_caller_ifc_exists(self):
        """LSQParentCL exposes fu_real_complete CallerIfcCL."""
        dut = make_lsq_parent()
        assert hasattr(dut, "fu_real_complete"), (
            "LSQParentCL must expose fu_real_complete CallerIfcCL for LDA "
            "completion (ADR 0033 §9 Q13, §10)"
        )

    def test_fu_real_complete_is_callable(self):
        """fu_real_complete is callable (mocked to capture calls)."""
        dut = make_lsq_parent()
        # Mock the port to ensure it is callable (will be set by //= wiring
        # in production; tests set .method directly).
        assert hasattr(dut.fu_real_complete, "method") or hasattr(
            dut.fu_real_complete, "__call__"
        ), "fu_real_complete CallerIfcCL must be callable"


class TestExecuteLoadAcceptsClusterArgs:
    """ADR 0033 §10: execute_load must accept cluster_id and iq_local_id
    so LSQ can fire fu_real_complete at LDA completion sites."""

    def test_execute_load_accepts_cluster_id_kwarg(self):
        """execute_load accepts cluster_id keyword argument (default 0)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        # Should not raise — cluster_id and iq_local_id are new kwargs
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            cluster_id=P.Cluster_Mem,
            iq_local_id=5,
        )
        # Verify the slot captured cluster_id/iq_local_id
        non_none = [
            p
            for p in range(dut.cfg_load_ports)
            if dut.pending_exec_load_slots[p] is not None
        ]
        assert len(non_none) == 1
        slot = dut.pending_exec_load_slots[non_none[0]]
        assert slot["cluster_id"] == P.Cluster_Mem
        assert slot["iq_local_id"] == 5

    def test_execute_load_defaults_cluster_args_to_zero(self):
        """execute_load defaults cluster_id=0 and iq_local_id=0 for
        backward compatibility with callers that don't pass them."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        non_none = [
            p
            for p in range(dut.cfg_load_ports)
            if dut.pending_exec_load_slots[p] is not None
        ]
        slot = dut.pending_exec_load_slots[non_none[0]]
        assert slot["cluster_id"] == 0
        assert slot["iq_local_id"] == 0

    def test_execute_load_writes_cluster_id_to_lq_entry(self):
        """After up_process runs (one tick), cluster_id and iq_local_id
        must be written to the LQ entry so completion sites can read them."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick()
        dut.sim_tick()  # insert_load populates entry
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            cluster_id=P.Cluster_Mem,
            iq_local_id=7,
        )
        dut.sim_tick()
        dut.sim_tick()  # execute_load fills entry
        entry = dut.lq_core.state_lq[lq_idx]
        assert (
            entry["cluster_id"] == P.Cluster_Mem
        ), f"LQ entry must store cluster_id; got {entry.get('cluster_id')}"
        assert (
            entry["iq_local_id"] == 7
        ), f"LQ entry must store iq_local_id; got {entry.get('iq_local_id')}"


class TestSquashedLDAFastPathQ13:
    """ADR 0033 §9 Q13: Squashed LDA fires fu_real_complete IMMEDIATELY at
    execute_load cycle (same cycle as squashed-bypass lsq_execute_resp).
    No D-Cache access — the load is squashed, so its IQ entry must be
    deallocated + dependents woken in the same cycle as execute_load.
    """

    def test_squashed_lda_fires_fu_real_complete_immediately(self):
        """Squashed LDA execute_load fires fu_real_complete in the SAME
        tick (no D-Cache wait).  Verify the (cluster_id, iq_local_id)
        tuple arrives at the fu_real_complete port."""
        dut = make_lsq_parent()
        fired = []
        dut.fu_real_complete.method = lambda *a, **kw: fired.append(a)
        # Insert + execute_load squashed LDA
        lq_idx = dut.insert_load(seqnum=42, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            squashed=True,
            cluster_id=P.Cluster_Mem,
            iq_local_id=11,
        )
        dut.sim_tick()  # up_process runs squashed-bypass + fires fu_real_complete
        # Q13: must fire in THIS tick, not wait for D-Cache
        assert len(fired) == 1, (
            f"Squashed LDA must fire fu_real_complete immediately; "
            f"got {len(fired)} calls"
        )
        assert fired[0] == (
            P.Cluster_Mem,
            11,
        ), f"fu_real_complete args mismatch; got {fired[0]}"

    def test_squashed_lda_does_not_wait_for_dcache(self):
        """Squashed LDA fires fu_real_complete WITHOUT requiring a
        D-Cache response.  Verify by NOT calling dcache_resp and checking
        fu_real_complete still fired after one tick."""
        dut = make_lsq_parent()
        fired = []
        dut.fu_real_complete.method = lambda *a, **kw: fired.append(a)
        lq_idx = dut.insert_load(seqnum=42, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            squashed=True,
            cluster_id=P.Cluster_Mem,
            iq_local_id=3,
        )
        dut.sim_tick()
        # Even with no dcache_resp, fu_real_complete must have fired once
        assert len(fired) == 1
        # Verify dcache_load_pa_req was NOT called (no D-Cache access)
        # — squashed-bypass short-circuits before DTLB/D-Cache.
        # The translate_req mock (no-op) tracks DTLB; we can verify the
        # LQ entry did not enter waiting_resp fsm.
        entry = dut.lq_core.state_lq[lq_idx]
        assert (
            entry["completed"] is True
        ), "Squashed LDA must mark entry completed in bypass path"
        assert (
            entry["fsm"] != "waiting_resp"
        ), "Squashed LDA must NOT enter waiting_resp (no D-Cache access)"

    def test_squashed_lda_no_duplicate_fu_real_complete_at_completion(self):
        """Squashed LDA fires fu_real_complete ONLY at issue (Q13 fast path).
        It must NOT fire again at any later completion site because the
        entry is already completed=True."""
        dut = make_lsq_parent()
        fired = []
        dut.fu_real_complete.method = lambda *a, **kw: fired.append(a)
        lq_idx = dut.insert_load(seqnum=42, tid=0, pc=0, mem_size=4)
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            squashed=True,
            cluster_id=P.Cluster_Mem,
            iq_local_id=11,
        )
        dut.sim_tick()  # Q13 fast path fires once
        # Multiple additional ticks should NOT fire again
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        assert len(fired) == 1, (
            f"Squashed LDA must fire fu_real_complete exactly once; "
            f"got {len(fired)}"
        )


class TestNormalLDACompletionFiresFuRealComplete:
    """ADR 0033 §9: Normal LDA completion (D-Cache response) fires
    fu_real_complete at LQCoreCL when the load data arrives."""

    def test_normal_lda_fires_fu_real_complete_on_dcache_resp(self):
        """Normal LDA: execute_load -> DTLB -> D-Cache response ->
        fu_real_complete fires with (cluster_id, iq_local_id)."""
        dut = make_lsq_parent()
        fired = []
        dut.fu_real_complete.method = lambda *a, **kw: fired.append(a)
        # Insert + execute_load normal LDA
        lq_idx = dut.insert_load(seqnum=7, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            cluster_id=P.Cluster_Mem,
            iq_local_id=9,
        )
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        # No fu_real_complete yet — waiting for D-Cache
        assert len(fired) == 0, (
            "fu_real_complete must NOT fire before D-Cache response for "
            "normal LDA"
        )
        # DTLB hit
        dut.translate_result(0, 0x1000, FaultInfo(), False, 0)
        dut.sim_tick()  # parent sets phys_addr on LQ entry
        # Still no fu_real_complete — waiting for D-Cache response
        assert len(fired) == 0
        # D-Cache response arrives
        dut.lq_core.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xCAFE, fault=0)
        )
        dut.sim_tick()  # LQCoreCL processes dcache_resp
        # NOW fu_real_complete must fire
        assert len(fired) == 1, (
            f"Normal LDA must fire fu_real_complete on D-Cache response; "
            f"got {len(fired)} calls"
        )
        assert fired[0] == (
            P.Cluster_Mem,
            9,
        ), f"fu_real_complete args mismatch; got {fired[0]}"

    def test_normal_lda_no_fu_real_complete_before_dcache_resp(self):
        """Normal LDA must NOT fire fu_real_complete before D-Cache
        response (unlike squashed LDA fast path)."""
        dut = make_lsq_parent()
        fired = []
        dut.fu_real_complete.method = lambda *a, **kw: fired.append(a)
        lq_idx = dut.insert_load(seqnum=7, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            cluster_id=P.Cluster_Mem,
            iq_local_id=2,
        )
        dut.sim_tick()  # execute_load processed
        dut.translate_result(0, 0x1000, FaultInfo(), False, 0)
        dut.sim_tick()  # phys_addr set
        # Multiple ticks before D-Cache response — no fire
        dut.sim_tick()
        dut.sim_tick()
        assert (
            len(fired) == 0
        ), "Normal LDA must not fire fu_real_complete before D-Cache resp"


class TestTranslationFaultLDAFiresFuRealComplete:
    """ADR 0033 §9: LDA that hits a translation fault fires fu_real_complete
    at the translate_result cycle (combinational fault path in parent
    up_process)."""

    def test_translation_fault_lda_fires_fu_real_complete(self):
        """LDA with translation fault: execute_load -> DTLB fault ->
        fu_real_complete fires in the same tick as the fault completion."""
        dut = make_lsq_parent()
        fired = []
        dut.fu_real_complete.method = lambda *a, **kw: fired.append(a)
        lq_idx = dut.insert_load(seqnum=11, tid=0, pc=0, mem_size=4)
        dut.sim_tick()  # D1: dispatch tick — LQ entry valid before execute
        dut.execute_load(
            lq_idx,
            vaddr=0x1000,
            tid=0,
            cluster_id=P.Cluster_Mem,
            iq_local_id=15,
        )
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        assert len(fired) == 0
        # DTLB returns fault (non-zero fault code, 3rd positional arg).
        # Signature: translate_result(tag, paddr, fault, l1_hit, l1_data)
        dut.translate_result(0, 0x1000, FaultInfo(fault_valid=True, fault_code=0x42), False, 0)
        dut.sim_tick()  # parent up_process: fault path completes LQ entry
        # fu_real_complete must fire on the fault completion cycle
        assert len(fired) == 1, (
            f"Translation fault LDA must fire fu_real_complete; "
            f"got {len(fired)} calls"
        )
        assert fired[0] == (
            P.Cluster_Mem,
            15,
        ), f"fu_real_complete args mismatch; got {fired[0]}"

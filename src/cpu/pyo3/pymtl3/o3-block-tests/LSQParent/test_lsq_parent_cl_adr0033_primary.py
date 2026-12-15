"""LSQParentCL ADR 0033 §10 Primary path tests.

ADR 0033 §10 Primary path: FU/LSQ owns sb_setReg — fires at the same cycle
as fu_real_complete (cycle N) for each dest reg. WriteBack fires rf_write at
N+1 and uses bypass_query to resolve the 1-cycle value bypass hazard.

LSQ owns sb_setReg for LDA (load) completion at all completion sites:
  - Q13 squashed LDA fast path: SUPPRESSED (squashed completions don't write dest)
  - Translation fault LDA: fires sb_setReg(dest_phys_reg) — non-squashed completion
    (WriteBack still writes the fault result to the dest reg for dependent wakeup)
  - Normal LDA completion: fires sb_setReg(dest_phys_reg) at D-Cache response cycle
  - Forward hit LDA: fires sb_setReg(dest_phys_reg) at forward_query cycle (LQCoreCL)
  - Split merge LDA: fires sb_setReg(dest_phys_reg) at D-Cache frag merge cycle (LQCoreCL)

Tests verify (parent gray-box level):
1. sb_setReg CallerIfcCL port exists on LSQParentCL
2. Normal LDA completion (D-Cache resp) fires sb_setReg(dest_phys_reg) once
3. Q13 squashed LDA fast path SUPPRESSES sb_setReg
4. Translation fault LDA fires sb_setReg(dest_phys_reg) at fault completion cycle
5. Normal LDA does NOT fire sb_setReg before D-Cache response
"""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
from o3.interfaces.types import FaultInfo
from conftest import make_lsq_parent
from o3.params import O3Params as P
from o3.interfaces.lsq_dcache_ifc import LoadDCacheResp


class TestSbSetRegInterface:
    """ADR 0033 §10 Primary: LSQ exposes sb_setReg CallerIfcCL."""

    def test_sb_setreg_caller_ifc_exists(self):
        """LSQParentCL exposes sb_setReg CallerIfcCL for LDA dest reg writes."""
        dut = make_lsq_parent()
        assert hasattr(dut, "sb_setReg"), (
            "LSQParentCL must expose sb_setReg CallerIfcCL for LDA dest reg "
            "writes (ADR 0033 §10 Primary path)"
        )

    def test_sb_setreg_is_callable(self):
        """sb_setReg is callable (mocked to capture calls)."""
        dut = make_lsq_parent()
        # Mock the port to ensure it is callable (will be set by //= wiring
        # in production; tests set .method directly).
        captured = []
        dut.sb_setReg.method = lambda phys_reg: captured.append(phys_reg)
        dut.sb_setReg(42)
        assert captured == [42], (
            f"sb_setReg did not capture call; got {captured}"
        )


class TestNormalLDACompletionFiresSbSetReg:
    """ADR 0033 §10 Primary: normal LDA completion (D-Cache response) fires
    sb_setReg(dest_phys_reg) at the D-Cache response cycle, in lockstep with
    fu_real_complete."""

    def test_normal_lda_fires_sb_setreg_on_dcache_resp(self):
        """Normal LDA: execute_load -> DTLB -> D-Cache response ->
        sb_setReg(dest_phys_reg) fires in the same tick as fu_real_complete."""
        dut = make_lsq_parent()
        sb_calls = []
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)
        # Insert + execute_load normal LDA with a known dest_phys_reg.
        # insert_load takes dest_phys_reg (Bug 5 plumbing).
        lq_idx = dut.insert_load(
            seqnum=7, tid=0, pc=0, mem_size=4, dest_phys_reg=23,
        )
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0,
            cluster_id=P.Cluster_Mem, iq_local_id=9,
        )
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        # No sb_setReg yet — waiting for D-Cache
        assert sb_calls == [], (
            f"sb_setReg must NOT fire before D-Cache response; got {sb_calls}"
        )
        # DTLB hit
        dut.translate_result(0, 0x1000, FaultInfo(), False, 0)
        dut.sim_tick()  # parent sets phys_addr on LQ entry
        assert sb_calls == [], (
            f"sb_setReg must NOT fire before D-Cache response; got {sb_calls}"
        )
        # D-Cache response arrives
        dut.lq_core.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xCAFE, fault=0)
        )
        dut.sim_tick()  # LQCoreCL processes dcache_resp
        # NOW sb_setReg must fire with dest_phys_reg
        assert len(sb_calls) == 1, (
            f"Normal LDA must fire sb_setReg once on D-Cache response; "
            f"got {len(sb_calls)} calls: {sb_calls}"
        )
        assert sb_calls[0] == 23, (
            f"sb_setReg must fire with dest_phys_reg=23; got {sb_calls[0]}"
        )

    def test_normal_lda_no_sb_setreg_before_dcache_resp(self):
        """Normal LDA must NOT fire sb_setReg before D-Cache response
        (unlike squashed LDA fast path which fires — and suppresses sb_setReg —
        at execute_load cycle)."""
        dut = make_lsq_parent()
        sb_calls = []
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)
        lq_idx = dut.insert_load(
            seqnum=7, tid=0, pc=0, mem_size=4, dest_phys_reg=31,
        )
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0,
            cluster_id=P.Cluster_Mem, iq_local_id=2,
        )
        dut.sim_tick()  # execute_load processed
        dut.translate_result(0, 0x1000, FaultInfo(), False, 0)
        dut.sim_tick()  # phys_addr set
        # Multiple ticks before D-Cache response — no fire
        dut.sim_tick(); dut.sim_tick()
        assert sb_calls == [], (
            f"Normal LDA must not fire sb_setReg before D-Cache resp; "
            f"got {sb_calls}"
        )


class TestSquashedLDAFastPathSuppressesSbSetReg:
    """ADR 0033 §10 Primary + §9 Q13: squashed LDA fires fu_real_complete
    IMMEDIATELY at execute_load cycle (for IQ dealloc + dependent wakeup),
    but SUPPRESSES sb_setReg because the squashed load does not write its
    dest reg (no architectural state change).

    This matches the FUPool pattern: squashed non-LDA also suppresses
    sb_setReg in the FUPool (see test_fu_pool_cl_adr0033_primary.py)."""

    def test_squashed_lda_does_not_fire_sb_setreg(self):
        """Squashed LDA fires fu_real_complete (Q13 fast path) but must NOT
        fire sb_setReg — the squashed load writes no dest reg."""
        dut = make_lsq_parent()
        sb_calls = []
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)
        # Insert + execute_load squashed LDA. dest_phys_reg is still set
        # (WriteBack needs it for dependent wakeup), but sb_setReg suppresses.
        lq_idx = dut.insert_load(
            seqnum=42, tid=0, pc=0, mem_size=4, dest_phys_reg=77,
        )
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, squashed=True,
            cluster_id=P.Cluster_Mem, iq_local_id=11,
        )
        dut.sim_tick()  # Q13 fast path runs (fires fu_real_complete, NO sb_setReg)
        # Even after multiple ticks, sb_setReg must not fire for squashed LDA
        dut.sim_tick(); dut.sim_tick()
        assert sb_calls == [], (
            f"Squashed LDA must NOT fire sb_setReg; got {sb_calls}"
        )

    def test_squashed_lda_still_fires_fu_real_complete(self):
        """Sanity: squashed LDA STILL fires fu_real_complete (Q13 fast path
        for IQ dealloc) — the sb_setReg suppression is INDEPENDENT of
        fu_real_complete.  Verify both: fu_real_complete fires, sb_setReg does not."""
        dut = make_lsq_parent()
        fc_calls = []
        sb_calls = []
        dut.fu_real_complete.method = lambda *a, **kw: fc_calls.append(a)
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)
        lq_idx = dut.insert_load(
            seqnum=42, tid=0, pc=0, mem_size=4, dest_phys_reg=99,
        )
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0, squashed=True,
            cluster_id=P.Cluster_Mem, iq_local_id=11,
        )
        dut.sim_tick()  # Q13 fast path
        assert len(fc_calls) == 1, (
            f"Squashed LDA must still fire fu_real_complete; got {len(fc_calls)}"
        )
        assert sb_calls == [], (
            f"Squashed LDA must NOT fire sb_setReg; got {sb_calls}"
        )


class TestTranslationFaultLDAFiresSbSetReg:
    """ADR 0033 §10 Primary + §9: LDA that hits a translation fault fires
    sb_setReg(dest_phys_reg) at the translate_result cycle.  A fault
    completion is non-squashed — the dest reg still gets a value (the fault
    code/result) so dependents wake up to see the exception.  WriteBack
    handles fault routing to ROB; sb_setReg just marks the dest as ready."""

    def test_translation_fault_lda_fires_sb_setreg(self):
        """LDA with translation fault: execute_load -> DTLB fault ->
        sb_setReg(dest_phys_reg) fires in the same tick as fu_real_complete
        and lsq_execute_resp (the fault completion cycle)."""
        dut = make_lsq_parent()
        sb_calls = []
        dut.sb_setReg.method = lambda phys_reg: sb_calls.append(phys_reg)
        lq_idx = dut.insert_load(
            seqnum=11, tid=0, pc=0, mem_size=4, dest_phys_reg=55,
        )
        dut.execute_load(
            lq_idx, vaddr=0x1000, tid=0,
            cluster_id=P.Cluster_Mem, iq_local_id=15,
        )
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        assert sb_calls == [], (
            f"sb_setReg must not fire before translate_result; got {sb_calls}"
        )
        # DTLB returns fault (non-zero fault code, 3rd positional arg).
        # Signature: translate_result(tag, paddr, fault, l1_hit, l1_data)
        dut.translate_result(0, 0x1000, FaultInfo(fault_valid=True, fault_code=0x42), False, 0)
        dut.sim_tick()  # parent up_process: fault path completes LQ entry
        # sb_setReg must fire on the fault completion cycle
        assert len(sb_calls) == 1, (
            f"Translation fault LDA must fire sb_setReg once; got {sb_calls}"
        )
        assert sb_calls[0] == 55, (
            f"sb_setReg must fire with dest_phys_reg=55; got {sb_calls[0]}"
        )

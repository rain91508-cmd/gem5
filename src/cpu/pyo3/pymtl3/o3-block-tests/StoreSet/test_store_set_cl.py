"""StoreSetCL tests.

Spec reference: StoreSetCL_SubBlock_Spec.md (interfaces §1, state §2,
functionalities §3, timing §4).

StoreSetCL is the 4th LSQ sub-block (alongside DTLBProbeCL, SQStoreCL,
LQCoreCL). It owns the StoreSet predictor (SSIT/LFST/storeList/clear-counter).
It is LSQ-private — no CallerIfcCL outputs (purely reactive).

TDD: these tests were written FIRST (RED), before store_set_cl.py existed.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_store_set


def _storelist_seqnums(dut):
    """Return set of seqnums from valid storeList entries.

    Implementation uses separate arrays (state_storeList_valid,
    state_storeList_seqnum, state_storeList_ssid) per PyMTL3 CL
    conventions for registered state.
    """
    return {
        dut.state_storeList_seqnum[i]
        for i in range(len(dut.state_storeList_valid))
        if dut.state_storeList_valid[i]
    }


class TestReset:
    def test_ssit_all_invalid_after_reset(self):
        dut = make_store_set()
        assert all(not v for v in dut.state_SSIT_valid)

    def test_lfst_all_invalid_after_reset(self):
        dut = make_store_set()
        assert all(not v for v in dut.state_validLFST)

    def test_storelist_empty_after_reset(self):
        dut = make_store_set()
        assert len(_storelist_seqnums(dut)) == 0

    def test_clearcounter_zero_after_reset(self):
        dut = make_store_set()
        assert dut.state_clearCounter == 0


class TestCheckInst:
    def test_check_inst_no_prediction_after_reset(self):
        dut = make_store_set()
        # ADR 0024 D5 REVERSAL: check_inst returns 3-tuple (valid, ssid, producer_sq_idx)
        valid, ssid, sn = dut.check_inst(pc=0x1000)
        assert valid is False
        assert ssid == 0
        assert sn == 0

    def test_check_inst_no_prediction_after_training_only(self):
        """After violation training but before any store is populated, LFST is
        invalid so check_inst returns (False, ssid, 0) — ssid is returned
        so the parent can store it on the SQ entry for later use by
        populate_lfst/clear_lfst (ADR 0024 D5 REVERSAL)."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        valid, ssid, sn = dut.check_inst(pc=0x1000)
        assert valid is False
        assert ssid != 0, "ssid should be non-zero after violation training"
        assert sn == 0

    def test_check_inst_returns_producer_after_training(self):
        """Train a violation (store_pc=0x2000, load_pc=0x1000), then populate
        the LFST with sq_idx=2 — check_inst at load_pc returns (True, ssid, 2).
        ADR 0024 D5 REVERSAL: 3rd return is now sq_idx (was seqnum)."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssit_idx = dut._ssit_idx(0x2000)
        ssid = dut.state_SSIT_ssid[ssit_idx]
        dut.populate_lfst(seqnum=5, ssid=ssid, sq_idx=2)
        dut.sim_tick()
        valid, ret_ssid, sn = dut.check_inst(pc=0x1000)
        assert valid is True
        assert ret_ssid == ssid
        assert sn == 2  # ADR 0024 D5 REVERSAL: sq_idx, not seqnum


class TestViolation:
    def test_violation_callee_ifc_exists(self):
        dut = make_store_set()
        assert hasattr(dut, "violation")

    def test_violation_sets_ssit_entries(self):
        """violation(store_pc, load_pc) writes SSIT entries for both PCs."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        load_ssit_idx = dut._ssit_idx(0x1000)
        store_ssit_idx = dut._ssit_idx(0x2000)
        assert dut.state_SSIT_valid[load_ssit_idx] is True
        assert dut.state_SSIT_valid[store_ssit_idx] is True
        assert (
            dut.state_SSIT_ssid[load_ssit_idx]
            == dut.state_SSIT_ssid[store_ssit_idx]
        )

    def test_violation_increments_clear_counter(self):
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        assert dut.state_clearCounter == 1

    def test_violation_two_distinct_storesets(self):
        """Two violations on non-aliasing PCs produce two distinct SSIDs."""
        dut = make_store_set()
        # Use PCs that hash to different SSIT indices (0x1000->idx 0,
        # 0x1400->idx 0x100=256). 0x1000>>2=0x400=1024, %1024=0.
        # 0x1400>>2=0x500=1280, %1024=256.
        dut.violation(store_pc=0x2400, load_pc=0x1400)
        dut.sim_tick()
        dut.violation(store_pc=0x2800, load_pc=0x1800)
        dut.sim_tick()
        # SSIT entries for both pairs should be valid
        assert dut.state_SSIT_valid[dut._ssit_idx(0x1400)] is True
        assert dut.state_SSIT_valid[dut._ssit_idx(0x1800)] is True


class TestPopulateLfst:
    def test_populate_lfst_callee_ifc_exists(self):
        dut = make_store_set()
        assert hasattr(dut, "populate_lfst")

    def test_populate_lfst_updates_lfst(self):
        """populate_lfst(seqnum, ssid, sq_idx) sets LFST[ssid]=sq_idx (ADR 0024
        D5 REVERSAL: was seqnum) and adds (seqnum, ssid) to storeList[sq_idx].
        """
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(seqnum=5, ssid=ssid, sq_idx=2)
        dut.sim_tick()
        assert dut.state_validLFST[ssid] is True
        assert (
            dut.state_LFST[ssid] == 2
        )  # ADR 0024 D5 REVERSAL: sq_idx, not seqnum
        assert 5 in _storelist_seqnums(dut)

    def test_populate_lfst_accumulates_multiple(self):
        """Two populate_lfst calls (distinct sq_idx) accumulate two storeList
        entries.  LFST points to the most-recently-populated sq_idx."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(seqnum=5, ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.populate_lfst(seqnum=10, ssid=ssid, sq_idx=1)
        dut.sim_tick()
        assert 5 in _storelist_seqnums(dut)
        assert 10 in _storelist_seqnums(dut)
        # LFST points to the most-recently-populated store's sq_idx
        assert dut.state_LFST[ssid] == 1  # ADR 0024 D5 REVERSAL: sq_idx


class TestSquash:
    def test_squash_callee_ifc_exists(self):
        dut = make_store_set()
        assert hasattr(dut, "squash")

    def test_squash_invalidates_younger_stores(self):
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(seqnum=5, ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.populate_lfst(seqnum=10, ssid=ssid, sq_idx=1)
        dut.sim_tick()
        dut.squash(squashed_num=7, tid=0)
        dut.sim_tick()
        assert 5 in _storelist_seqnums(dut)
        assert 10 not in _storelist_seqnums(dut)
        # LFST should point to sq_idx 0 (the surviving store), not 1
        assert dut.state_LFST[ssid] == 0  # ADR 0024 D5 REVERSAL: sq_idx

    def test_squash_noop_when_no_younger_stores(self):
        """Squash with no younger entries is a no-op on storeList."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(seqnum=5, ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.squash(squashed_num=100, tid=0)
        dut.sim_tick()
        assert 5 in _storelist_seqnums(dut)
        assert dut.state_LFST[ssid] == 0  # ADR 0024 D5 REVERSAL: sq_idx

    def test_squash_invalidates_lfst_when_no_survivors(self):
        """Squash removes the only store → LFST invalidated."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(seqnum=5, ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.squash(squashed_num=4, tid=0)
        dut.sim_tick()
        assert 5 not in _storelist_seqnums(dut)
        assert dut.state_validLFST[ssid] is False


class TestClearCounter:
    def test_ssit_cleared_at_threshold(self):
        """When clearCounter reaches store_set_clear_period, SSIT is cleared."""
        dut = make_store_set(cfg_store_set_clear_period=2)
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        assert dut.state_clearCounter == 1
        dut.violation(store_pc=0x3000, load_pc=0x4000)
        dut.sim_tick()
        # After 2nd violation, clearCounter reaches threshold -> SSIT cleared
        assert dut.state_clearCounter == 0
        assert all(not v for v in dut.state_SSIT_valid)

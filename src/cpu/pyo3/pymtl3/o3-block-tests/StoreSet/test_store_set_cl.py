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


def _storelist(dut):
    """Return set of sq_idx of valid storeList entries.

    P5 (plan-set 2026-09-05): storeList carries (valid, ssid) keyed by
    sq_idx — the seqnum age tag is deleted, so tests assert on POSITION
    (sq_idx), not seqnum.
    """
    return {
        i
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
        assert len(_storelist(dut)) == 0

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
        dut.populate_lfst(ssid=ssid, sq_idx=2)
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
        """populate_lfst(ssid, sq_idx) sets LFST[ssid]=sq_idx (ADR 0024
        D5 REVERSAL: was seqnum) and adds the ssid to storeList[sq_idx]
        (P5: no seqnum tag).
        """
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(ssid=ssid, sq_idx=2)
        dut.sim_tick()
        assert dut.state_validLFST[ssid] is True
        assert (
            dut.state_LFST[ssid] == 2
        )  # ADR 0024 D5 REVERSAL: sq_idx, not seqnum
        assert 2 in _storelist(dut)

    def test_populate_lfst_accumulates_multiple(self):
        """Two populate_lfst calls (distinct sq_idx) accumulate two storeList
        entries.  LFST points to the most-recently-populated sq_idx."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.populate_lfst(ssid=ssid, sq_idx=1)
        dut.sim_tick()
        assert 0 in _storelist(dut)
        assert 1 in _storelist(dut)
        # LFST points to the most-recently-populated store's sq_idx
        assert dut.state_LFST[ssid] == 1  # ADR 0024 D5 REVERSAL: sq_idx


class TestSquash:
    def test_squash_callee_ifc_exists(self):
        dut = make_store_set()
        assert hasattr(dut, "squash")

    # P5 (plan-set 2026-09-05): squash is POSITIONAL.  The caller (the
    # parent's squash walk) reports the squashed SQ-slot run as its
    # youngest→oldest ring-descent offsets within the thread's partition:
    # squash(sq_base, tail_local, first_off, last_off, pt, tid) names the
    # global slots sq_base + ((tail_local - 1 - o) % pt) for o in the run.
    # These tests use the whole SQ as one partition (SQSize=32, base 0).

    def test_squash_invalidates_younger_stores(self):
        """Slots {1} squashed (tail=2, run offsets [0..0]) → storeList slot
        1 invalidated, slot 0 survives, LFST re-pointed to 0 positionally."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.populate_lfst(ssid=ssid, sq_idx=1)
        dut.sim_tick()
        dut.squash(sq_base=0, tail_local=2, first_off=0, last_off=0, tid=0)
        dut.sim_tick()
        assert 0 in _storelist(dut)
        assert 1 not in _storelist(dut)
        # LFST re-pointed to the youngest SURVIVING store's sq_idx
        assert dut.state_LFST[ssid] == 0

    def test_squash_noop_when_no_younger_stores(self):
        """Empty run (first_off=None) is a no-op on storeList."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.squash(sq_base=0, tail_local=1, first_off=None, last_off=None, tid=0)
        dut.sim_tick()
        assert 0 in _storelist(dut)
        assert dut.state_LFST[ssid] == 0

    def test_squash_invalidates_lfst_when_no_survivors(self):
        """Run covers the only store → LFST invalidated."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.populate_lfst(ssid=ssid, sq_idx=0)
        dut.sim_tick()
        dut.squash(sq_base=0, tail_local=1, first_off=0, last_off=0, tid=0)
        dut.sim_tick()
        assert 0 not in _storelist(dut)
        assert dut.state_validLFST[ssid] is False

    def test_squash_recompute_positional_youngest_survivor(self):
        """P5 core semantics: LFST[ssid] = the FIRST surviving entry found
        scanning the partition in ring order from the oldest squashed slot
        downward — the positionally-youngest survivor, NOT a seqnum max.
        Stores at sq_idx {0, 5, 9}; run covers {9, 8, 7} (tail=10, offsets
        0..2); 5 and 0 survive → LFST = 5."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        for sq_idx in (0, 5, 9):
            dut.populate_lfst(ssid=ssid, sq_idx=sq_idx)
            dut.sim_tick()
        dut.squash(sq_base=0, tail_local=10, first_off=0, last_off=2, tid=0)
        dut.sim_tick()
        assert 9 not in _storelist(dut)
        assert 5 in _storelist(dut)
        assert 0 in _storelist(dut)
        assert dut.state_LFST[ssid] == 5
        assert dut.state_validLFST[ssid] is True

    def test_squash_recompute_wraparound(self):
        """The squashed run and the survivor scan both cross the ring wrap:
        tail=1, run offsets {0,1} = slots {0, 31}; store at 20 survives and
        the descending scan from local 31 reaches it across the wrap."""
        dut = make_store_set()
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        for sq_idx in (20, 31):
            dut.populate_lfst(ssid=ssid, sq_idx=sq_idx)
            dut.sim_tick()
        dut.squash(sq_base=0, tail_local=1, first_off=0, last_off=1, tid=0)
        dut.sim_tick()
        assert 31 not in _storelist(dut)
        assert 20 in _storelist(dut)
        assert dut.state_LFST[ssid] == 20

    def test_squash_recompute_multi_ssid(self):
        """Two affected SSIDs are each re-pointed to their own youngest
        survivor in one positional pass."""
        dut = make_store_set()
        # Two distinct store-sets (PC pairs hashing to different SSIT sets).
        dut.violation(store_pc=0x2000, load_pc=0x1000)
        dut.sim_tick()
        ssid_x = dut.state_SSIT_ssid[dut._ssit_idx(0x2000)]
        dut.violation(store_pc=0x2800, load_pc=0x1800)
        dut.sim_tick()
        ssid_z = dut.state_SSIT_ssid[dut._ssit_idx(0x2800)]
        assert ssid_x != ssid_z
        # X: stores at 0, 9.  Z: stores at 3, 12.
        for sq, ss in ((0, ssid_x), (3, ssid_z), (9, ssid_x), (12, ssid_z)):
            dut.populate_lfst(ssid=ss, sq_idx=sq)
            dut.sim_tick()
        # Run covers slots {12, 11, 10, 9} (tail=13, offsets 0..3):
        # X loses 9 → youngest survivor 0; Z loses 12 → youngest survivor 3.
        dut.squash(sq_base=0, tail_local=13, first_off=0, last_off=3, tid=0)
        dut.sim_tick()
        assert 9 not in _storelist(dut)
        assert 12 not in _storelist(dut)
        assert dut.state_LFST[ssid_x] == 0
        assert dut.state_LFST[ssid_z] == 3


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

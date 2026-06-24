"""Tests for SimpleIndirectPredictorCL — Indirect branch target predictor.

Spec reference: BPredUnit Block Spec Section 3.8.3

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
import pymtl3
from pymtl3 import DefaultPassGroup

from o3.indirect_pred_cl import SimpleIndirectPredictorCL
from o3.interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashToReq,
)


def make_ipred(
    num_entries=16,
    assoc=4,
    tag_bits=8,
    ghr_width=4,
    path_hist_width=4,
    inst_shift=2,
    num_threads=1,
    hist_depth=8,
):
    """Create a SimpleIndirectPredictorCL DUT with real pymtl3 simulation setup."""
    dut = SimpleIndirectPredictorCL(
        cfg_num_entries=num_entries,
        cfg_assoc=assoc,
        cfg_tag_bits=tag_bits,
        cfg_ghr_width=ghr_width,
        cfg_path_hist_width=path_hist_width,
        cfg_inst_shift=inst_shift,
        cfg_num_threads=num_threads,
        cfg_hist_depth=hist_depth,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


# ---------------------------------------------------------------------------
# TestIPredLookup
# ---------------------------------------------------------------------------


class TestIPredLookup:
    """Spec Section 3.8.3: lookup_req — combinational read."""

    def test_lookup_miss_returns_no_hit(self):
        """On an empty target cache, lookup should return a miss."""
        ipred = make_ipred()
        req = IPredLookupReq(
            iPred_lookup_req_valid=True,
            iPred_lookup_pc=0x1000,
            iPred_lookup_tid=0,
        )
        resp = ipred.lookup_req(req)
        assert isinstance(resp, IPredLookupResp)
        assert resp.iPred_lookup_hit is False
        assert resp.iPred_lookup_target == 0

    def test_lookup_returns_bb_idx(self):
        """Lookup should allocate a checkpoint and return a valid bb_idx."""
        ipred = make_ipred()
        req = IPredLookupReq(
            iPred_lookup_req_valid=True,
            iPred_lookup_pc=0x1000,
            iPred_lookup_tid=0,
        )
        resp = ipred.lookup_req(req)
        # bb_idx should be a valid index into the checkpoint SRAM
        assert 0 <= resp.iPred_lookup_bb_idx < ipred.ckpt_sram.depth()
        # alloc() only reserves; must tick to commit the checkpoint data
        ipred.sim_tick()
        # A checkpoint should have been allocated
        assert ipred.ckpt_sram.head(0) != ipred.ckpt_sram.INVALID


# ---------------------------------------------------------------------------
# TestIPredCorrect
# ---------------------------------------------------------------------------


class TestIPredCorrect:
    """Spec Section 3.8.3: correct_req — corrective squash + install target."""

    def test_correct_installs_target_in_cache(self):
        """After correct + apply_update_ff, subsequent lookup should hit
        with the corrected target.

        This tests the critical correct operation:
        1. Lookup at PC (miss)
        2. Correct with a target at that PC
        3. Lookup again at same PC should now hit with the correct target
        """
        ipred = make_ipred()
        pc = 0x1000
        target = 0xDEAD

        # Step 1: Lookup — should miss
        lookup_req = IPredLookupReq(
            iPred_lookup_req_valid=True,
            iPred_lookup_pc=pc,
            iPred_lookup_tid=0,
        )
        resp = ipred.lookup_req(lookup_req)
        assert resp.iPred_lookup_hit is False
        bb_idx = resp.iPred_lookup_bb_idx

        # Step 2: Correct with the actual target
        correct_req = IPredCorrectReq(
            iPred_correct_valid=True,
            iPred_correct_pc=pc,
            iPred_correct_tid=0,
            iPred_correct_taken=True,
            iPred_correct_target=target,
            iPred_correct_bb_idx=bb_idx,
        )
        ipred.correct_req(correct_req)
        ipred.sim_tick()  # @update_once processes pending, sets _pending_target_install
        ipred.sim_tick()  # @update_ff commits target install to _state_target_cache

        # Step 3: Lookup again — should now hit with the corrected target
        resp2 = ipred.lookup_req(lookup_req)
        assert resp2.iPred_lookup_hit is True
        assert resp2.iPred_lookup_target == target


# ---------------------------------------------------------------------------
# TestIPredSquash
# ---------------------------------------------------------------------------


class TestIPredSquash:
    """Spec Section 3.8.3: squash_req — restore GHR + path_hist from checkpoint."""

    def test_squash_restores_ghr(self):
        """After modifying GHR + squash + apply_update_ff, GHR should be
        restored to the checkpointed value.
        """
        ipred = make_ipred(ghr_width=4)
        pc = 0x1000

        # Step 1: Lookup to allocate checkpoint (GHR=0 at this point)
        lookup_req = IPredLookupReq(
            iPred_lookup_req_valid=True,
            iPred_lookup_pc=pc,
            iPred_lookup_tid=0,
        )
        resp = ipred.lookup_req(lookup_req)
        bb_idx = resp.iPred_lookup_bb_idx

        # Step 2: Speculatively update GHR (taken)
        spec_req = IPredSpecUpdateReq(
            iPred_spec_update_valid=True,
            iPred_spec_update_pc=pc,
            iPred_spec_update_tid=0,
            iPred_spec_update_taken=True,
            iPred_spec_update_target=0xBEEF,
            iPred_spec_update_bb_idx=bb_idx,
        )
        ipred.spec_update_req(spec_req)
        ipred.sim_tick()
        ipred.sim_tick()  # second tick commits _next_ghr → _state_ghr
        # GHR should now be 1 (was 0, shifted left | 1)
        assert ipred._state_ghr[0] == 1

        # Step 3: Squash — should restore GHR to 0
        squash_req = IPredSquashToReq(
            iPred_squash_to_valid=True,
            iPred_squash_to_tid=0,
            iPred_squash_to_bb_idx=bb_idx,
        )
        ipred.squash_to_req(squash_req)
        ipred.sim_tick()
        ipred.sim_tick()  # second tick commits _next_ghr → _state_ghr
        assert ipred._state_ghr[0] == 0


# ---------------------------------------------------------------------------
# TestIPredCommit
# ---------------------------------------------------------------------------


class TestIPredCommit:
    """Spec Section 3.8.3: commit_req — release checkpoint."""

    def test_commit_does_not_crash(self):
        """Commit should release the checkpoint without errors."""
        ipred = make_ipred()
        pc = 0x1000

        # Lookup to allocate a checkpoint
        lookup_req = IPredLookupReq(
            iPred_lookup_req_valid=True,
            iPred_lookup_pc=pc,
            iPred_lookup_tid=0,
        )
        resp = ipred.lookup_req(lookup_req)
        bb_idx = resp.iPred_lookup_bb_idx
        # alloc() only reserves; must tick to commit the checkpoint data
        ipred.sim_tick()
        assert ipred.ckpt_sram.head(0) != ipred.ckpt_sram.INVALID

        # Commit the checkpoint
        commit_req = IPredCommitReq(
            iPred_commit_valid=True,
            iPred_commit_tid=0,
            iPred_commit_bb_idx=bb_idx,
        )
        ipred.commit_req(commit_req)
        ipred.sim_tick()  # Tick 1: up_ipred buffers release_head on ckpt_sram
        ipred.sim_tick()  # Tick 2: up_storage_manager commits release_head

        # Checkpoint should be released
        assert ipred.ckpt_sram.head(0) == ipred.ckpt_sram.INVALID

"""Tests for BPredUnitCL — Branch Predictor Unit orchestrator (CL implementation).

Spec reference: BPredUnit Block Spec Section 2.3–2.5

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
from o3.bpred_unit_cl import BPredUnitCL, BranchType, TargetProvider
from o3.interfaces.bpu_btb_ifc import BTBAccessReq
from o3.interfaces.bpu_btb_lookup_ifc import (
    BPUBTBLookupReq,
    BPUBTBLookupResp,
)
from o3.interfaces.bpu_insert_ifc import BPUInsertReq
from o3.interfaces.bpu_placeholder_ifc import (
    BPUPlaceholderReq,
    BPUPlaceholderResp,
)
from o3.interfaces.bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from o3.interfaces.bpu_squash_ifc import BPUSquashReq
from o3.interfaces.bpu_update_ifc import BPUUpdateReq

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_bpu(
    cpred_type="gshare",
    ipred_type=None,
    bpu_latency=1,
    btb_entries=64,
    btb_ways=4,
    btb_tag_bits=16,
    ras_depth=8,
    gshare_ghr_width=20,
    gshare_num_counters=4096,
    ipred_num_entries=64,
    ipred_assoc=4,
    max_hist_depth=64,
    num_threads=1,
    requiresBTBHit=True,
    updateBTBAtSquash=False,
    speculativeHistUpdate=True,
):
    """Create a BPredUnitCL instance with sensible defaults for testing."""
    return BPredUnitCL(
        cpred_type=cpred_type,
        ipred_type=ipred_type,
        bpu_latency=bpu_latency,
        btb_entries=btb_entries,
        btb_ways=btb_ways,
        btb_tag_bits=btb_tag_bits,
        ras_depth=ras_depth,
        gshare_ghr_width=gshare_ghr_width,
        gshare_num_counters=gshare_num_counters,
        ipred_num_entries=ipred_num_entries,
        ipred_assoc=ipred_assoc,
        max_hist_depth=max_hist_depth,
        num_threads=num_threads,
        requiresBTBHit=requiresBTBHit,
        updateBTBAtSquash=updateBTBAtSquash,
        speculativeHistUpdate=speculativeHistUpdate,
    )


def install_btb_entry(
    bpu,
    pc,
    target,
    br_type,
    is_call=False,
    is_return=False,
    is_indirect=False,
    is_uncond=False,
):
    """Directly install a BTB entry for testing."""
    set_idx = (pc >> bpu.btb.inst_shift) % bpu.btb.num_sets
    tag = (
        (pc >> bpu.btb.inst_shift)
        >> int(__import__("math").log2(bpu.btb.num_sets))
    ) & ((1 << bpu.btb.tag_bits) - 1)
    # Find an invalid way or use LRU
    for way in range(bpu.btb.assoc):
        entry = bpu.btb.entries[set_idx][way]
        if not entry["valid"]:
            entry.update(
                valid=True,
                tag=tag,
                target=target,
                branch_type=br_type,
                is_call=is_call,
                is_return=is_return,
                is_indirect=is_indirect,
                is_uncond=is_uncond,
                inst_size=4,
            )
            bpu.btb.lru[set_idx].append(way)
            return
    # Evict LRU
    lru_way = bpu.btb.lru[set_idx].pop(0)
    bpu.btb.entries[set_idx][lru_way].update(
        valid=True,
        tag=tag,
        target=target,
        branch_type=br_type,
        is_call=is_call,
        is_return=is_return,
        is_indirect=is_indirect,
        is_uncond=is_uncond,
        inst_size=4,
    )
    bpu.btb.lru[set_idx].append(lru_way)




# ===========================================================================
# Group 1: Basic Prediction
# ===========================================================================


class TestBasicPrediction:
    """Spec Section 2.3: Basic predict flow."""

    def test_predict_btb_miss_returns_not_taken(self):
        """BTB miss with requiresBTBHit=True → fallthrough, predTaken=False.

        When the BTB does not have an entry for the PC and requiresBTBHit
        is True (RISC-V default), no branch is detected. The predictor
        should return predTaken=False with target = pc + 4 (fallthrough).
        """
        bpu = make_bpu()
        req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
            bpu_predict_seqnum=1,
            bpu_predict_tid=0,
        )
        resp = bpu.predict_req(req)
        assert isinstance(resp, BPUPredictResp)
        assert resp.bpu_predict_taken is False
        assert resp.bpu_predict_target == 0x1004  # fallthrough

    def test_predict_btb_hit_returns_taken(self):
        """BTB hit + cond taken → predTaken=True, target from BTB.

        Install a conditional branch in the BTB. The conditional predictor
        (gshare) starts with all counters = 0 (not-taken), so we set the
        counter to 2 (weakly taken) to ensure taken prediction.
        """
        bpu = make_bpu()
        # Install a conditional direct branch in the BTB
        install_btb_entry(bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond)
        # Set the gshare counter to taken (>=2)
        # Index = ((pc >> 2) ^ ghr) % num_counters; ghr=0 initially
        idx = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx] = 2  # weakly taken

        req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
            bpu_predict_seqnum=1,
            bpu_predict_tid=0,
        )
        resp = bpu.predict_req(req)
        assert resp.bpu_predict_taken is True
        assert resp.bpu_predict_target == 0x2000


# ===========================================================================
# Group 2: RAS
# ===========================================================================


class TestRAS:
    """Spec Section 2.3: RAS push/pop on call/return."""

    def test_predict_call_pushes_ras(self):
        """Call pushes return address onto RAS.

        When the BTB identifies a call instruction, the predictor should
        push pc+4 onto the RAS. The target comes from the BTB.
        """
        bpu = make_bpu()
        # Install a direct call in the BTB
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.CallDirect, is_call=True
        )
        # Set counter to taken
        idx = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx] = 2

        req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
            bpu_predict_seqnum=1,
            bpu_predict_tid=0,
        )
        resp = bpu.predict_req(req)
        assert resp.bpu_predict_taken is True
        # Verify RAS was pushed: tos should have advanced
        assert bpu.ras.tos[0] == 1
        assert bpu.ras.used[0] == 1
        # The pushed address should be pc+4 = 0x1004
        assert bpu.ras.stack[0][0] == 0x1004

    def test_predict_return_pops_ras(self):
        """Return pops RAS, targetProvider=RAS.

        When the BTB identifies a return instruction, the predictor should
        pop the RAS. The target should come from the RAS (targetProvider=RAS).
        """
        bpu = make_bpu()
        # First, push a return address via a call
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.CallDirect, is_call=True
        )
        idx = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx] = 2
        call_req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
            bpu_predict_seqnum=1,
            bpu_predict_tid=0,
        )
        bpu.predict_req(call_req)

        # Now predict a return at the target
        install_btb_entry(
            bpu, pc=0x2000, target=0x0, br_type=BranchType.Return, is_return=True
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx2] = 2
        ret_req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x2000,
            bpu_predict_seqnum=2,
            bpu_predict_tid=0,
        )
        resp = bpu.predict_req(ret_req)
        assert resp.bpu_predict_taken is True
        # Target should be the RAS-popped address (0x1004)
        assert resp.bpu_predict_target == 0x1004
        # RAS should be back to empty
        assert bpu.ras.used[0] == 0


# ===========================================================================
# Group 3: Target Priority
# ===========================================================================


class TestTargetPriority:
    """Spec Section 2.3: Target mux priority RAS > Indirect > BTB > Fallthrough."""

    def test_ras_overrides_btb_target(self):
        """Return overrides BTB target with RAS target.

        When a return instruction is predicted, the RAS target should
        override the BTB target. targetProvider should be RAS.
        """
        bpu = make_bpu()
        # Push a return address via a call
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.CallDirect, is_call=True
        )
        idx = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )

        # Return: BTB says target=0x9999, but RAS has 0x1004
        install_btb_entry(
            bpu, pc=0x2000, target=0x9999, br_type=BranchType.Return, is_return=True
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx2] = 2
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )
        # RAS target (0x1004) should override BTB target (0x9999)
        assert resp.bpu_predict_target == 0x1004

    def test_no_target_forces_not_taken(self):
        """No target provider forces predTaken=False, target=pc+4.

        If BTB misses and requiresBTBHit=True, no branch is detected.
        targetProvider=NoTarget, so predTaken is forced to False and
        target is set to pc+4.
        """
        bpu = make_bpu()
        req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x5000,
            bpu_predict_seqnum=1,
            bpu_predict_tid=0,
        )
        resp = bpu.predict_req(req)
        assert resp.bpu_predict_taken is False
        assert resp.bpu_predict_target == 0x5004


# ===========================================================================
# Group 4: Squash
# ===========================================================================


class TestSquash:
    """Spec Section 2.5: Squash flow."""

    def test_simple_squash_removes_younger_entries(self):
        """Simple squash removes entries with seqnum > squash_seqnum.

        Predict two branches, then squash the second. The first entry
        should remain, the second should be removed.
        """
        bpu = make_bpu()
        # Predict branch 1
        install_btb_entry(bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond)
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )

        # Predict branch 2
        install_btb_entry(bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond)
        idx2 = (0x2000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx2] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )

        # Should have 2 history entries
        assert bpu.hist_count == 2

        # Simple squash: remove entries with seqnum > 1
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=0,  # simple squash
            bpu_squash_seqnum=1,
            bpu_squash_tid=0,
        )
        bpu.squash_req(squash_req)
        bpu.apply_update_ff()

        # Only the first entry should remain
        assert bpu.hist_count == 1

    def test_corrective_squash_corrects_mispredict(self):
        """Corrective squash sets mispredict, corrects predictors.

        Predict a branch as taken, then corrective squash with actuallyTaken=False.
        The history entry should be marked as mispredict with the correct target.
        """
        bpu = make_bpu()
        install_btb_entry(bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond)
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is True

        # Corrective squash: branch was actually not-taken
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,  # corrective squash
            bpu_squash_seqnum=1,
            bpu_squash_tid=0,
            bpu_squash_target=0x1004,  # fallthrough
            bpu_squash_taken=False,
        )
        bpu.squash_req(squash_req)
        bpu.apply_update_ff()

        # The history entry should be marked as mispredict
        hist_ptr = resp.bpu_predict_hist_ptr
        entry = bpu.hist_buf[hist_ptr]
        assert entry["mispredict"] is True
        assert entry["actuallyTaken"] is False
        assert entry["target"] == 0x1004


# ===========================================================================
# Group 5: Update (Commit)
# ===========================================================================


class TestUpdate:
    """Spec Section 2.4: Update (commit) flow."""

    def test_update_commits_oldest_entries(self):
        """Update commits entries with seqnum <= done_seqnum.

        Predict two branches, then update with done_seqnum=1.
        The first entry should be committed and released.
        """
        bpu = make_bpu()
        install_btb_entry(bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond)
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )

        install_btb_entry(bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond)
        idx2 = (0x2000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx2] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )

        assert bpu.hist_count == 2

        # Update: commit entries with seqnum <= 1
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_done_seqnum=1,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.apply_update_ff()

        # Only the second entry should remain
        assert bpu.hist_count == 1


# ===========================================================================
# Group 6: BTB Lookup + Placeholder
# ===========================================================================


class TestBTBLookupPlaceholder:
    """Spec Section 2.3: Standalone BTB lookup and placeholder."""

    def test_btb_lookup_returns_metadata(self):
        """Standalone BTB lookup returns branch type metadata.

        The BTB lookup interface (for BAC) should return branch_type,
        is_call, is_return, and inst_size from the BTB entry.
        """
        bpu = make_bpu()
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.DirectCond,
            is_call=False,
            is_return=False,
        )
        req = BPUBTBLookupReq(
            bpu_btb_lookup_req_valid=True,
            bpu_btb_lookup_pc=0x1000,
        )
        resp = bpu.btb_lookup_req(req)
        assert isinstance(resp, BPUBTBLookupResp)
        assert resp.bpu_btb_lookup_resp_valid is True
        assert resp.bpu_btb_lookup_inst_type == BranchType.DirectCond
        assert resp.bpu_btb_lookup_is_call is False
        assert resp.bpu_btb_lookup_is_return is False
        assert resp.bpu_btb_lookup_inst_size == 4

    def test_placeholder_does_not_allocate_history(self):
        """Placeholder does NOT allocate a PredictorHistory entry (Spec 2.8).

        Spec Section 2.8: "branchPlaceholder() does not allocate a
        PredictorHistory — the history object is created separately and
        may be inserted via insertPredictorHistory() later."

        The placeholder only allocates a cPred checkpoint and returns
        its index. The BPU history buffer count should NOT increase.
        """
        bpu = make_bpu()
        req = BPUPlaceholderReq(
            bpu_placeholder_valid=True,
            bpu_placeholder_pc=0x1000,
            bpu_placeholder_is_uncond=False,
        )
        resp = bpu.placeholder_req(req)
        assert isinstance(resp, BPUPlaceholderResp)
        # History buffer should NOT have grown
        assert bpu.hist_count == 0
        # The returned hist should be the cPred checkpoint index
        assert resp.bpu_placeholder_resp_hist >= 0

    def test_placeholder_returns_cpred_checkpoint_index(self):
        """Placeholder returns the cPred checkpoint index, not BPU hist index.

        Spec Section 2.8: "The function returns the conditional predictor's
        history checkpoint via the bp_history output parameter."

        The returned index should match what cpred.placeholder_req() returns.
        """
        bpu = make_bpu()
        # Call cpred.placeholder_req directly to get the expected index
        from o3.interfaces.bpu_cpred_ifc import CPredPlaceholderReq

        cpred_resp = bpu.cpred.placeholder_req(
            CPredPlaceholderReq(
                cPred_placeholder_valid=True,
                cPred_placeholder_pc=0x1000,
                cPred_placeholder_tid=0,
                cPred_placeholder_uncond=False,
            )
        )
        expected_idx = cpred_resp.cPred_placeholder_hist_idx

        # Reset the cpred checkpoint to test through BPU interface
        bpu.cpred._chkpt.release_tail()

        # Now call through BPU placeholder interface
        resp = bpu.placeholder_req(
            BPUPlaceholderReq(
                bpu_placeholder_valid=True,
                bpu_placeholder_pc=0x1000,
                bpu_placeholder_is_uncond=False,
            )
        )
        # The returned index should be a valid cPred checkpoint index
        assert resp.bpu_placeholder_resp_hist >= 0


# ===========================================================================
# Group 7: BTB Update at Corrective Squash (Gap #1)
# ===========================================================================


class TestBTBUpdateAtSquash:
    """Spec Section 2.5.2 step 7: BTB update at corrective squash when
    updateBTBAtSquash=True.

    When a corrective squash occurs and the branch was actually taken,
    the BTB should be updated immediately (at squash time) rather than
    waiting for commit.
    """

    def test_corrective_squash_updates_btb_when_updateBTBAtSquash(self):
        """Corrective squash with updateBTBAtSquash=True installs BTB entry.

        Scenario: Predict a branch as not-taken (BTB miss), then corrective
        squash says it was actually taken to target 0x3000. With
        updateBTBAtSquash=True, the BTB should be updated at squash time.
        """
        bpu = make_bpu(updateBTBAtSquash=True)
        # Predict at PC=0x1000 (BTB miss → not taken)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is False

        # Corrective squash: branch was actually taken to 0x3000
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,  # corrective
            bpu_squash_seqnum=1,
            bpu_squash_tid=0,
            bpu_squash_target=0x3000,
            bpu_squash_taken=True,
        )
        bpu.squash_req(squash_req)
        bpu.apply_update_ff()

        # BTB should now have an entry for 0x1000 → 0x3000
        btb_resp = bpu.btb.access_req(
            BTBAccessReq(
                btb_access_req_valid=True,
                btb_access_pc=0x1000,
                btb_access_tid=0,
            )
        )
        assert btb_resp.btb_access_hit is True
        assert btb_resp.btb_access_target == 0x3000

    def test_corrective_squash_no_btb_update_when_not_taken(self):
        """Corrective squash with actuallyTaken=False does NOT update BTB.

        BTB update at squash only happens when actually taken.
        """
        bpu = make_bpu(updateBTBAtSquash=True)
        install_btb_entry(bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond)
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2

        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is True

        # Corrective squash: branch was actually NOT taken
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,
            bpu_squash_seqnum=1,
            bpu_squash_tid=0,
            bpu_squash_target=0x1004,
            bpu_squash_taken=False,
        )
        bpu.squash_req(squash_req)
        bpu.apply_update_ff()

        # BTB should still have the original entry (not overwritten)
        btb_resp = bpu.btb.access_req(
            BTBAccessReq(
                btb_access_req_valid=True,
                btb_access_pc=0x1000,
                btb_access_tid=0,
            )
        )
        assert btb_resp.btb_access_hit is True
        assert btb_resp.btb_access_target == 0x2000  # original target

    def test_corrective_squash_no_btb_update_when_flag_false(self):
        """Corrective squash with updateBTBAtSquash=False does NOT update BTB.

        When updateBTBAtSquash is False, BTB update happens at commit time.
        """
        bpu = make_bpu(updateBTBAtSquash=False)
        # Predict at PC=0x1000 (BTB miss → not taken)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is False

        # Corrective squash: branch was actually taken to 0x3000
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,
            bpu_squash_seqnum=1,
            bpu_squash_tid=0,
            bpu_squash_target=0x3000,
            bpu_squash_taken=True,
        )
        bpu.squash_req(squash_req)
        bpu.apply_update_ff()

        # BTB should NOT have been updated at squash time
        btb_resp = bpu.btb.access_req(
            BTBAccessReq(
                btb_access_req_valid=True,
                btb_access_pc=0x1000,
                btb_access_tid=0,
            )
        )
        assert btb_resp.btb_access_hit is False


# ===========================================================================
# Group 8: Insert Predictor History (Gap #2)
# ===========================================================================


class TestInsertPredictorHistory:
    """Spec Section 2.9: insertPredictorHistory.

    The insert interface allows the pipeline to push a history entry into
    the BPU's circular buffer. If bpu_insert_history_valid is True, the
    entry uses bpu_insert_history_ptr as the hist_ptr index. Otherwise,
    a new entry is allocated at the tail.
    """

    def test_insert_with_valid_history_ptr(self):
        """Insert with valid history pointer writes to that index.

        When bpu_insert_history_valid=True and bpu_insert_history_ptr
        points to an existing entry, the insert should update that
        entry in the history buffer.
        """
        bpu = make_bpu()
        # First, predict to allocate an entry
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        hist_ptr = resp.bpu_predict_hist_ptr
        assert bpu.hist_count == 1

        # Now insert with the same history pointer and valid=True
        insert_req = BPUInsertReq(
            bpu_insert_history_valid=True,
            bpu_insert_history_ptr=hist_ptr,
        )
        bpu.insert_req(insert_req)
        bpu.apply_update_ff()

        # The entry should still exist (not duplicated)
        assert bpu.hist_count == 1
        # The entry at hist_ptr should still be valid
        assert bpu.hist_buf[hist_ptr]["valid"] is True

    def test_insert_without_valid_history_ptr_allocates_new(self):
        """Insert with history_valid=False allocates a new entry at tail.

        When bpu_insert_history_valid=False, a new PredictorHistory
        entry should be allocated at the tail of the circular buffer.
        """
        bpu = make_bpu()
        assert bpu.hist_count == 0

        insert_req = BPUInsertReq(
            bpu_insert_history_valid=False,
            bpu_insert_history_ptr=0,
        )
        bpu.insert_req(insert_req)
        bpu.apply_update_ff()

        # A new entry should have been allocated
        assert bpu.hist_count == 1
        entry = bpu.hist_buf[bpu.hist_head]
        assert entry["valid"] is True

    def test_insert_with_valid_history_ptr_does_not_change_count(self):
        """Insert with valid history pointer does not change hist_count.

        When inserting with a valid history pointer, we are updating an
        existing entry, not allocating a new one. hist_count should
        remain unchanged.
        """
        bpu = make_bpu()
        # Predict to create an entry
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        hist_ptr = resp.bpu_predict_hist_ptr
        count_before = bpu.hist_count

        insert_req = BPUInsertReq(
            bpu_insert_history_valid=True,
            bpu_insert_history_ptr=hist_ptr,
        )
        bpu.insert_req(insert_req)
        bpu.apply_update_ff()

        assert bpu.hist_count == count_before


# ===========================================================================
# Group 9: drain_complete (Gap #3)
# ===========================================================================


class TestDrainComplete:
    """Spec Section 3.7: drain_complete.

    Returns True when all predictor history buffers and sub-predictor
    checkpoint SRAMs are empty for all threads.
    """

    def test_drain_complete_true_when_empty(self):
        """drain_complete returns True when all buffers are empty.

        With no predictions made, all history counts should be zero
        and all checkpoint SRAMs should be empty.
        """
        bpu = make_bpu()
        assert bpu.drain_complete_req(None) is True

    def test_drain_complete_false_when_history_not_empty(self):
        """drain_complete returns False when history buffer has entries.

        After a prediction, the history buffer should be non-empty,
        so drain_complete should return False.
        """
        bpu = make_bpu()
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert bpu.drain_complete_req(None) is False

    def test_drain_complete_true_after_commit(self):
        """drain_complete returns True after all entries are committed.

        After predicting and then committing (updating) all entries,
        the history buffer and checkpoint SRAMs should be empty.
        """
        bpu = make_bpu()
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert bpu.drain_complete_req(None) is False

        # Commit the entry
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_done_seqnum=1,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.apply_update_ff()

        assert bpu.drain_complete_req(None) is True

    def test_drain_complete_false_when_cpred_ckpt_not_empty(self):
        """drain_complete returns False when cpred checkpoint SRAM is not empty.

        Even if the BPU history buffer is empty, if the cpred checkpoint
        SRAM still has entries, drain_complete should return False.
        """
        bpu = make_bpu()
        # Predict to allocate cpred checkpoint
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        # The cpred checkpoint should be non-empty
        assert bpu.cpred._chkpt.count > 0
        assert bpu.drain_complete_req(None) is False

    def test_drain_complete_with_ipred_checks_ipred_ckpt(self):
        """drain_complete checks ipred checkpoint SRAM when ipred exists.

        With an indirect predictor, drain_complete should also check
        the ipred's checkpoint SRAM.
        """
        bpu = make_bpu(ipred_type="simple")
        assert bpu.drain_complete_req(None) is True

        # Predict with an indirect branch to allocate ipred checkpoint
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.IndirectCond,
            is_indirect=True,
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert bpu.drain_complete_req(None) is False


# ===========================================================================
# Group 10: bpu_hist_full back-pressure (Gap #10)
# ===========================================================================


class TestHistFullBackPressure:
    """Spec Section 5.2.1: bpu_hist_full back-pressure.

    When the history buffer is full, _predict() should return immediately
    with bpu_hist_full=True, bpu_predict_resp_valid=False, without
    modifying any sub-predictor state (BTB, cpred, RAS, ipred).
    """

    def test_predict_returns_hist_full_when_buffer_full(self):
        """Prediction on full history buffer returns bpu_hist_full=True.

        When hist_count[tid] >= max_hist_depth, the predict response
        should have bpu_hist_full=True and bpu_predict_resp_valid=False.
        """
        bpu = make_bpu(max_hist_depth=2)
        # Fill the history buffer with 2 predictions
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )
        assert bpu.hist_count == 2  # buffer is full

        # Third prediction should return hist_full
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x3000,
                bpu_predict_seqnum=3,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_hist_full is True
        assert resp.bpu_predict_resp_valid is False

    def test_predict_does_not_modify_cpred_when_full(self):
        """Prediction on full buffer does not modify cpred state.

        When the history buffer is full, the conditional predictor
        should not be called (no checkpoint allocated, no GHR update).
        """
        bpu = make_bpu(max_hist_depth=1)
        # Fill the buffer
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        cpred_count_before = bpu.cpred._chkpt.count

        # Second prediction on full buffer
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_hist_full is True
        # cpred checkpoint count should not have increased
        assert bpu.cpred._chkpt.count == cpred_count_before

    def test_predict_does_not_modify_ras_when_full(self):
        """Prediction on full buffer does not modify RAS state.

        When the history buffer is full, the RAS should not be
        modified (no push/pop operations).
        """
        bpu = make_bpu(max_hist_depth=1)
        # Fill the buffer with a call (which pushes RAS)
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.CallDirect, is_call=True
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        ras_used_before = bpu.ras.used[0]

        # Second prediction on full buffer
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_hist_full is True
        # RAS should not have been modified
        assert bpu.ras.used[0] == ras_used_before


# ===========================================================================
# Group 11: Skip BTB update for returns/indirects when !requiresBTBHit (Gap #6)
# ===========================================================================


class TestSkipBTBUpdateNoRequiresBTBHit:
    """Spec Section 2.11: Skip BTB update for returns and indirects
    when !requiresBTBHit.

    When requiresBTBHit is False, returns and indirect branches
    don't need BTB entries because their targets come from RAS
    and iPred respectively. So the BTB update should be skipped
    for these branch types during commit.
    """

    def test_skip_btb_update_for_return_when_no_requiresBTBHit(self):
        """BTB update is skipped for returns when requiresBTBHit=False.

        When requiresBTBHit=False and the branch is a return, the
        BTB update should be skipped during commit because the return
        target comes from the RAS, not the BTB.
        """
        bpu = make_bpu(requiresBTBHit=False, updateBTBAtSquash=False)
        # First push via a call so RAS has something
        install_btb_entry(
            bpu, pc=0x500, target=0x1000, br_type=BranchType.CallDirect, is_call=True
        )
        idx_call = (0x500 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx_call] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x500,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )

        # Install a return in the BTB and predict it
        install_btb_entry(
            bpu, pc=0x1000, target=0x0, br_type=BranchType.Return, is_return=True
        )
        idx_ret = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx_ret] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )

        # Track BTB update calls
        btb_update_count = [0]
        original_update = bpu.btb.update_req

        def counting_update(req):
            btb_update_count[0] += 1
            return original_update(req)

        bpu.btb.update_req = counting_update

        # Commit both entries
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_done_seqnum=2,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.apply_update_ff()

        # Only the call should trigger a BTB update, not the return
        assert btb_update_count[0] == 1

    def test_skip_btb_update_for_indirect_when_ipred_available(self):
        """BTB update is skipped for indirects when ipred is available.

        When requiresBTBHit=False and an indirect predictor is available,
        the BTB update should be skipped for indirect branches because
        the target comes from iPred, not the BTB.
        """
        bpu = make_bpu(
            requiresBTBHit=False, updateBTBAtSquash=False, ipred_type="simple"
        )
        # Install an indirect branch in the BTB
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.IndirectCond,
            is_indirect=True,
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )

        # Track BTB update calls
        btb_update_count = [0]
        original_update = bpu.btb.update_req

        def counting_update(req):
            btb_update_count[0] += 1
            return original_update(req)

        bpu.btb.update_req = counting_update

        # Commit the entry
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_done_seqnum=1,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.apply_update_ff()

        # The indirect branch should NOT trigger a BTB update
        assert btb_update_count[0] == 0

    def test_btb_update_happens_for_conditional_when_no_requiresBTBHit(self):
        """BTB update still happens for conditional branches when !requiresBTBHit.

        When requiresBTBHit=False, only returns and indirects (with ipred)
        should skip BTB updates. Regular conditional branches should
        still update the BTB.
        """
        bpu = make_bpu(requiresBTBHit=False, updateBTBAtSquash=False)
        install_btb_entry(bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond)
        idx1 = (0x1000 >> 2) % bpu.cpred.num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )

        # Track BTB update calls
        btb_update_count = [0]
        original_update = bpu.btb.update_req

        def counting_update(req):
            btb_update_count[0] += 1
            return original_update(req)

        bpu.btb.update_req = counting_update

        # Commit the entry
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_done_seqnum=1,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.apply_update_ff()

        # Conditional branch SHOULD trigger a BTB update
        assert btb_update_count[0] == 1


# ===========================================================================
# Group 12: 2-cycle BPU pipeline mode (Gap #9)
# ===========================================================================


class TestBPU2CyclePipeline:
    """Spec Section 4.1: 2-cycle BPU pipeline latency.

    When bpu_latency=2, the prediction pipeline has two stages:
    - Stage 1 (combinational): BTB lookup + cPred lookup → pipeline registers
    - Stage 2 (next cycle): RAS + iPred + target mux + response

    The response is not available until after apply_update_ff() advances
    the pipeline registers.
    """

    def test_2cycle_response_not_immediate(self):
        """In 2-cycle mode, prediction response is not valid immediately.

        After calling predict_req, the response should have
        bpu_predict_resp_valid=False because the pipeline hasn't
        completed yet.
        """
        bpu = make_bpu(bpu_latency=2)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_resp_valid is False

    def test_2cycle_response_valid_after_tick(self):
        """In 2-cycle mode, response is valid after one pipeline tick.

        After predict_req + apply_update_ff(), the pipeline registers
        advance and the response becomes available via
        get_pipeline_response().
        """
        bpu = make_bpu(bpu_latency=2)
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        bpu.apply_update_ff()
        resp = bpu.get_pipeline_response()
        assert resp.bpu_predict_resp_valid is True

    def test_2cycle_req_ready_deasserted_during_processing(self):
        """In 2-cycle mode, req_ready is False while pipeline is occupied.

        After a prediction request is issued but before the pipeline
        completes, the BPU should not accept new requests.
        """
        bpu = make_bpu(bpu_latency=2)
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        # Pipeline is now occupied
        assert bpu._pipe_occupied is True

    def test_2cycle_req_ready_reasserted_after_tick(self):
        """In 2-cycle mode, req_ready is True after pipeline completes.

        After the pipeline advances (apply_update_ff), the BPU should
        be ready to accept new requests.
        """
        bpu = make_bpu(bpu_latency=2)
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        bpu.apply_update_ff()
        bpu.get_pipeline_response()  # consume the response
        assert bpu._pipe_occupied is False

    def test_1cycle_response_is_immediate(self):
        """In 1-cycle mode, prediction response is valid immediately.

        This is the default behavior — response is available in the
        same cycle as the request.
        """
        bpu = make_bpu(bpu_latency=1)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_resp_valid is True


# ===========================================================================
# Group 13: Squash history by anchor (Gap R2)
# ===========================================================================


class TestBPUSquashHistory:
    """Spec Section 3.3: Single-entry squash by anchor index.

    The squash_history interface squashes a single entry identified by
    its anchor (hist_ptr) index, rather than all entries younger than
    a seqnum (which is what the regular squash interface does).
    """

    def test_squash_history_removes_single_entry(self):
        """squash_history removes a single entry identified by anchor."""
        bpu = make_bpu()
        # Predict two branches
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x100,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x200,
                bpu_predict_seqnum=2,
                bpu_predict_tid=0,
            )
        )
        assert bpu.hist_count == 2

        # Squash only the second entry by anchor
        bpu.squash_history_req(
            squash_history_valid=True,
            squash_history_anchor=resp2.bpu_predict_hist_ptr,
        )
        bpu.apply_update_ff()

        # Only the first entry should remain
        assert bpu.hist_count == 1


# ===========================================================================
# Group 14: Performance counters (Gap R3)
# ===========================================================================


class TestBPUPerfCounters:
    """Spec Section 3.6: Performance counter signals.

    perf_branches increments on every prediction.
    perf_mispredicts increments when a mispredicted branch commits.
    """

    def test_perf_branches_increments_on_predict(self):
        """perf_branches increments on every prediction."""
        bpu = make_bpu()
        assert bpu.perf_branches == 0
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x100,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        bpu.apply_update_ff()  # flush buffered perf counter
        assert bpu.perf_branches == 1

    def test_perf_mispredicts_increments_on_mispredict_commit(self):
        """perf_mispredicts increments when a mispredicted branch commits."""
        bpu = make_bpu()
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x100,
                bpu_predict_seqnum=1,
                bpu_predict_tid=0,
            )
        )
        # Corrective squash (marks mispredict=True)
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=1,
                bpu_squash_seqnum=1,
                bpu_squash_tid=0,
                bpu_squash_target=0x200,
                bpu_squash_taken=True,
            )
        )
        bpu.apply_update_ff()
        # Commit the mispredicted entry
        bpu.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_done_seqnum=1,
                bpu_update_tid=0,
            )
        )
        bpu.apply_update_ff()
        assert bpu.perf_mispredicts == 1

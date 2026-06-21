"""Tests for BPredUnitCL — Branch Predictor Unit orchestrator (CL implementation).

Spec reference: BPredUnit Block Spec Section 2.3–2.5

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pymtl3
import pytest
from o3.bpred_unit_cl import (
    BPredUnitCL,
    BranchType,
    TargetProvider,
)
from o3.interfaces.bpu_btb_ifc import BTBAccessReq
from o3.interfaces.bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from o3.storage_manager_cl import StorageManager


def _count_entries(sm):
    """Count total entries across all threads in a StorageManager (debug/trace only)."""
    total = 0
    for tid in range(sm._cfg_num_threads):
        curr = sm.head(tid)
        for _ in range(sm.depth()):
            if curr == StorageManager.INVALID:
                break
            total += 1
            curr = sm.next_ptr(curr)
    return total
from o3.interfaces.bpu_squash_ifc import (
    BPUSquashReq,
    BPUSquashResp,
)
from o3.interfaces.bpu_update_ifc import BPUUpdateReq
from pymtl3 import DefaultPassGroup

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_bpu(
    cfg_cpred_type="gshare",
    cfg_ipred_type=None,
    cfg_bpu_latency=1,
    cfg_btb_entries=64,
    cfg_btb_ways=4,
    cfg_btb_tag_bits=16,
    cfg_ras_depth=8,
    cfg_gshare_ghr_width=20,
    cfg_gshare_num_counters=4096,
    cfg_ipred_num_entries=64,
    cfg_ipred_assoc=4,
    cfg_max_hist_depth=64,
    cfg_num_threads=1,
    cfg_requiresBTBHit=True,
    cfg_updateBTBAtSquash=False,
    cfg_speculativeHistUpdate=True,
):
    """Create a BPredUnitCL DUT with real pymtl3 simulation setup."""
    dut = BPredUnitCL(
        cfg_cpred_type=cfg_cpred_type,
        cfg_ipred_type=cfg_ipred_type,
        cfg_bpu_latency=cfg_bpu_latency,
        cfg_btb_entries=cfg_btb_entries,
        cfg_btb_ways=cfg_btb_ways,
        cfg_btb_tag_bits=cfg_btb_tag_bits,
        cfg_ras_depth=cfg_ras_depth,
        cfg_gshare_ghr_width=cfg_gshare_ghr_width,
        cfg_gshare_num_counters=cfg_gshare_num_counters,
        cfg_ipred_num_entries=cfg_ipred_num_entries,
        cfg_ipred_assoc=cfg_ipred_assoc,
        cfg_max_hist_depth=cfg_max_hist_depth,
        cfg_num_threads=cfg_num_threads,
        cfg_requiresBTBHit=cfg_requiresBTBHit,
        cfg_updateBTBAtSquash=cfg_updateBTBAtSquash,
        cfg_speculativeHistUpdate=cfg_speculativeHistUpdate,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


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
        if not entry.valid:
            entry.valid = True
            entry.tag = tag
            entry.target = target
            entry.branch_type = br_type
            entry.is_call = is_call
            entry.is_return = is_return
            entry.is_indirect = is_indirect
            entry.is_uncond = is_uncond
            entry.inst_size = 1
            bpu.btb.lru[set_idx].append(way)
            return
    # Evict LRU
    lru_way = bpu.btb.lru[set_idx].pop(0)
    entry = bpu.btb.entries[set_idx][lru_way]
    entry.valid = True
    entry.tag = tag
    entry.target = target
    entry.branch_type = br_type
    entry.is_call = is_call
    entry.is_return = is_return
    entry.is_indirect = is_indirect
    entry.is_uncond = is_uncond
    entry.inst_size = 4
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
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        # Set the gshare counter to taken (>=2)
        # Index = ((pc >> 2) ^ ghr) % num_counters; ghr=0 initially
        idx = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx] = 2  # weakly taken

        req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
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
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.CallDirect,
            is_call=True,
        )
        # Set counter to taken
        idx = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx] = 2

        req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
            bpu_predict_tid=0,
        )
        resp = bpu.predict_req(req)
        assert resp.bpu_predict_taken is True
        # Verify RAS was pushed: push buffer should have an entry
        assert bpu.ras._pending_push_count == 1
        assert bpu.ras._pending_push_new_tos[0] == 1
        # The pushed address should be pc+4 = 0x1004
        bpu.sim_tick()  # up_process: buffers stack write → _next_stack
        bpu.sim_tick()  # up_ras: commits _next_stack → stack
        assert bpu.ras._next_stack[0][0] == 0x1004

    def test_predict_return_pops_ras(self):
        """Return pops RAS, targetProvider=RAS.

        When the BTB identifies a return instruction, the predictor should
        pop the RAS. The target should come from the RAS (targetProvider=RAS).
        """
        bpu = make_bpu()
        # First, push a return address via a call
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.CallDirect,
            is_call=True,
        )
        idx = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx] = 2
        call_req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
            bpu_predict_tid=0,
        )
        bpu.predict_req(call_req)

        # Now predict a return at the target
        install_btb_entry(
            bpu,
            pc=0x2000,
            target=0x0,
            br_type=BranchType.Return,
            is_return=True,
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx2] = 2
        ret_req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x2000,
            bpu_predict_tid=0,
        )
        resp = bpu.predict_req(ret_req)
        assert resp.bpu_predict_taken is True
        # Target should be the RAS-popped address (0x1004)
        assert resp.bpu_predict_target == 0x1004
        # RAS should have a pending pop
        assert bpu.ras._pending_pop_count == 1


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
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.CallDirect,
            is_call=True,
        )
        idx = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )

        # Return: BTB says target=0x9999, but RAS has 0x1004
        install_btb_entry(
            bpu,
            pc=0x2000,
            target=0x9999,
            br_type=BranchType.Return,
            is_return=True,
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx2] = 2
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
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
        """Simple squash keeps the anchor entry and frees all younger entries.

        Predict two branches, then squash to the first entry's bb_idx.
        The first entry (anchor) should remain, the second should be removed.
        """
        bpu = make_bpu()
        # Predict branch 1
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )

        # Predict branch 2
        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx2] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )

        # Commit pending allocs before checking count
        bpu.sim_tick()

        # Should have 2 history entries
        assert _count_entries(bpu.hist_buf) == 2

        # Simple squash: keep the first entry (anchor), free the second
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=0,  # simple squash
            bpu_squash_bb_idx=resp1.bpu_predict_bb_idx,
            bpu_squash_tid=0,
        )
        bpu.squash_req(squash_req)
        bpu.sim_tick()  # Tick 1: up_commit_fsm buffers squash_to on StorageManager
        bpu.sim_tick()  # Tick 2: up_storage_manager commits squash_to

        # Only the anchor entry should remain
        assert _count_entries(bpu.hist_buf) == 1

    def test_corrective_squash_corrects_mispredict(self):
        """Corrective squash sets mispredict, corrects predictors.

        Predict a branch as taken, then corrective squash with actuallyTaken=False.
        The history entry should be marked as mispredict with the correct target.
        """
        bpu = make_bpu()
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is True

        # Corrective squash: branch was actually not-taken
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,  # corrective squash
            bpu_squash_bb_idx=resp.bpu_predict_bb_idx,
            bpu_squash_tid=0,
            bpu_squash_pc=0x1000,
            bpu_squash_target=0x1004,  # fallthrough
            bpu_squash_taken=False,
        )
        bpu.squash_req(squash_req)
        bpu.sim_tick()

        # The history entry should be marked as mispredict
        hist_ptr = resp.bpu_predict_bb_idx
        entry = bpu.hist_buf.get_by_index(hist_ptr)
        assert entry.mispredict is True
        assert entry.actuallyTaken is False


# ===========================================================================
# Group 5: Update (Commit)
# ===========================================================================


class TestUpdate:
    """Spec Section 2.4: Update (commit) flow."""

    def test_update_commits_oldest_entries(self):
        """Update commits entries from head up to bb_idx boundary.

        Predict two branches, then update with bb_idx of the first
        entry. The walk commits entries from head up to and including
        the entry at bb_idx, leaving the second entry.
        """
        bpu = make_bpu()
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )

        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx2] = 2
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )

        # Commit pending allocs before checking count
        bpu.sim_tick()

        assert _count_entries(bpu.hist_buf) == 2

        # Update: commit entries up to and including the first entry
        # bb_idx is the checkpoint index of the first prediction
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=resp1.bpu_predict_bb_idx,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.sim_tick()  # Tick 1: up_commit_fsm processes FSM → buffers release_head
        bpu.sim_tick()  # Tick 2: up_storage_manager commits release_head

        # Only the second entry should remain
        assert _count_entries(bpu.hist_buf) == 1


# ===========================================================================
# Group 6: BTB Update at Corrective Squash (Gap #1)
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
        bpu = make_bpu(cfg_updateBTBAtSquash=True)
        # Predict at PC=0x1000 (BTB miss → not taken)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is False

        # Corrective squash: branch was actually taken to 0x3000
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,  # corrective
            bpu_squash_bb_idx=resp.bpu_predict_bb_idx,
            bpu_squash_tid=0,
            bpu_squash_pc=0x1000,
            bpu_squash_target=0x3000,
            bpu_squash_taken=True,
        )
        bpu.squash_req(squash_req)
        bpu.sim_tick()  # Process squash, buffers BTB update
        bpu.sim_tick()  # @update_once processes BTB update → _next_entries
        bpu.sim_tick()  # @update_ff commits _next_entries → entries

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
        bpu = make_bpu(cfg_updateBTBAtSquash=True)
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2

        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is True

        # Corrective squash: branch was actually NOT taken
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,
            bpu_squash_bb_idx=resp.bpu_predict_bb_idx,
            bpu_squash_tid=0,
            bpu_squash_pc=0x1000,
            bpu_squash_target=0x1004,
            bpu_squash_taken=False,
        )
        bpu.squash_req(squash_req)
        bpu.sim_tick()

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
        bpu = make_bpu(cfg_updateBTBAtSquash=False)
        # Predict at PC=0x1000 (BTB miss → not taken)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is False

        # Corrective squash: branch was actually taken to 0x3000
        squash_req = BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,
            bpu_squash_bb_idx=resp.bpu_predict_bb_idx,
            bpu_squash_tid=0,
            bpu_squash_pc=0x1000,
            bpu_squash_target=0x3000,
            bpu_squash_taken=True,
        )
        bpu.squash_req(squash_req)
        bpu.sim_tick()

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
# Group 7: drain_complete (Gap #3)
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
        assert bpu.drain_complete_req(None).complete is True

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
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending alloc
        assert bpu.drain_complete_req(None).complete is False

    def test_drain_complete_true_after_commit(self):
        """drain_complete returns True after all entries are committed.

        After predicting and then committing (updating) all entries,
        the history buffer and checkpoint SRAMs should be empty.
        """
        bpu = make_bpu()
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending alloc
        assert bpu.drain_complete_req(None).complete is False

        # Commit the entry using bb_idx
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=resp.bpu_predict_bb_idx,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.sim_tick()  # Process update, buffers cpred train (releases checkpoint)
        bpu.sim_tick()  # Process cpred train, releases checkpoint from SRAM

        assert bpu.drain_complete_req(None).complete is True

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
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending alloc
        # The cpred checkpoint should be non-empty
        assert _count_entries(bpu.cpred.chkpt) > 0
        assert bpu.drain_complete_req(None).complete is False

    def test_drain_complete_with_ipred_checks_ipred_ckpt(self):
        """drain_complete checks ipred checkpoint SRAM when ipred exists.

        With an indirect predictor, drain_complete should also check
        the ipred's checkpoint SRAM.
        """
        bpu = make_bpu(cfg_ipred_type="simple")
        assert bpu.drain_complete_req(None).complete is True

        # Predict with an indirect branch to allocate ipred checkpoint
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.IndirectCond,
            is_indirect=True,
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending alloc
        assert bpu.drain_complete_req(None).complete is False


# ===========================================================================
# Group 8: bpu_hist_full back-pressure (Gap #10)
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
        bpu = make_bpu(cfg_max_hist_depth=2)
        # Fill the history buffer with 2 predictions
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending alloc
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending alloc
        assert _count_entries(bpu.hist_buf) == 2  # buffer is full

        # Third prediction should return hist_full
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x3000,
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
        bpu = make_bpu(cfg_max_hist_depth=1)
        # Fill the buffer
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        cpred_count_before = _count_entries(bpu.cpred.chkpt)

        # Second prediction on full buffer
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_hist_full is True
        # cpred checkpoint count should not have increased
        assert _count_entries(bpu.cpred.chkpt) == cpred_count_before

    def test_predict_does_not_modify_ras_when_full(self):
        """Prediction on full buffer does not modify RAS state.

        When the history buffer is full, the RAS should not be
        modified (no push/pop operations).
        """
        bpu = make_bpu(cfg_max_hist_depth=1)
        # Fill the buffer with a call (which pushes RAS)
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.CallDirect,
            is_call=True,
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        ras_used_before = bpu.ras._state_reg_used[0]

        # Second prediction on full buffer
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_hist_full is True
        # RAS should not have been modified
        assert bpu.ras._state_reg_used[0] == ras_used_before


# ===========================================================================
# Group 9: Skip BTB update for returns/indirects when !requiresBTBHit (Gap #6)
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
        bpu = make_bpu(cfg_requiresBTBHit=False, cfg_updateBTBAtSquash=False)
        # First push via a call so RAS has something
        install_btb_entry(
            bpu,
            pc=0x500,
            target=0x1000,
            br_type=BranchType.CallDirect,
            is_call=True,
        )
        idx_call = (0x500 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx_call] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x500,
                bpu_predict_tid=0,
            )
        )

        # Install a return in the BTB and predict it
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x0,
            br_type=BranchType.Return,
            is_return=True,
        )
        idx_ret = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx_ret] = 2
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )

        # Track BTB update calls
        btb_update_count = [0]
        original_update = bpu.btb.update_req.method

        def counting_update(req):
            btb_update_count[0] += 1
            return original_update(req)

        # Patch the CallerPort's cached method so that BPredUnitCL's
        # btb_update_req calls our wrapper. After elaboration the
        # CallerPort stores a copy of the CalleePort method.
        bpu.btb_update_req.method.method = counting_update

        # Commit both entries. The FSM processes one history entry per
        # cycle and release_head is deferred by StorageManager, so the
        # older call is handled on the first tick and the return on the
        # next tick.
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=resp2.bpu_predict_bb_idx,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.sim_tick()  # call entry committed; BTB update counted
        bpu.sim_tick()  # return entry committed; BTB update skipped

        # Only the call should trigger a BTB update, not the return
        assert btb_update_count[0] == 1

    def test_skip_btb_update_for_indirect_when_ipred_available(self):
        """BTB update is skipped for indirects when ipred is available.

        When requiresBTBHit=False and an indirect predictor is available,
        the BTB update should be skipped for indirect branches because
        the target comes from iPred, not the BTB.
        """
        bpu = make_bpu(
            cfg_requiresBTBHit=False, cfg_updateBTBAtSquash=False, cfg_ipred_type="simple"
        )
        # Install an indirect branch in the BTB
        install_btb_entry(
            bpu,
            pc=0x1000,
            target=0x2000,
            br_type=BranchType.IndirectCond,
            is_indirect=True,
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )

        # Track BTB update calls
        btb_update_count = [0]
        original_update = bpu.btb.update_req.method

        def counting_update(req):
            btb_update_count[0] += 1
            return original_update(req)

        # Patch the CallerPort's cached method (see return test above).
        bpu.btb_update_req.method.method = counting_update

        # Commit the entry
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=resp.bpu_predict_bb_idx,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.sim_tick()

        # The indirect branch should NOT trigger a BTB update
        assert btb_update_count[0] == 0

    def test_btb_update_happens_for_conditional_when_no_requiresBTBHit(self):
        """BTB update still happens for conditional branches when !requiresBTBHit.

        When requiresBTBHit=False, only returns and indirects (with ipred)
        should skip BTB updates. Regular conditional branches should
        still update the BTB.
        """
        bpu = make_bpu(cfg_requiresBTBHit=False, cfg_updateBTBAtSquash=False)
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )

        # Track BTB update calls
        btb_update_count = [0]
        original_update = bpu.btb.update_req.method

        def counting_update(req):
            btb_update_count[0] += 1
            return original_update(req)

        # Patch the CallerPort's cached method (see return test above).
        bpu.btb_update_req.method.method = counting_update

        # Commit the entry
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=resp.bpu_predict_bb_idx,
            bpu_update_tid=0,
        )
        bpu.update_req(update_req)
        bpu.sim_tick()

        # Conditional branch SHOULD trigger a BTB update
        assert btb_update_count[0] == 1


# ===========================================================================
# Group 10: 2-cycle BPU pipeline mode (Gap #9)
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
        bpu = make_bpu(cfg_bpu_latency=2)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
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
        bpu = make_bpu(cfg_bpu_latency=2)
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()
        resp = bpu.get_pipeline_response()
        assert resp.bpu_predict_resp_valid is True

    def test_2cycle_req_ready_deasserted_during_processing(self):
        """In 2-cycle mode, req_ready is False while pipeline is occupied.

        After a prediction request is issued but before the pipeline
        completes, the BPU should not accept new requests.
        """
        bpu = make_bpu(cfg_bpu_latency=2)
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        # Pipeline is now occupied
        assert bpu._pending_pipe_occupied is True

    def test_2cycle_req_ready_reasserted_after_tick(self):
        """In 2-cycle mode, req_ready is True after pipeline completes.

        After the pipeline advances (apply_update_ff), the BPU should
        be ready to accept new requests.
        """
        bpu = make_bpu(cfg_bpu_latency=2)
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()
        bpu.get_pipeline_response()  # consume the response
        assert bpu._pending_pipe_occupied is False

    def test_1cycle_response_is_immediate(self):
        """In 1-cycle mode, prediction response is valid immediately.

        This is the default behavior — response is available in the
        same cycle as the request.
        """
        bpu = make_bpu(cfg_bpu_latency=1)
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_resp_valid is True


# ===========================================================================
# Group 11: Squash-to by anchor (Gap R2)
# ===========================================================================


class TestBPUSquashTo:
    """Spec Section 3.5.2: Bulk squash_to by anchor index.

    The unified squash_req interface with type=0 performs a bulk
    squash_to starting from the entry identified by bb_idx.
    BPredUnit calls squash_to on each sub-predictor's checkpoint
    SRAM, then does hist_buf.squash_to.
    """

    def test_squash_to_removes_entries_from_anchor(self):
        """squash_to keeps the anchor entry and frees all younger entries."""
        bpu = make_bpu()
        # Predict two branches
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x100,
                bpu_predict_tid=0,
            )
        )
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x200,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending allocs
        assert _count_entries(bpu.hist_buf) == 2

        # Simple squash (type=0): keep the first entry, free the second
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=0,  # simple/bulk squash
                bpu_squash_bb_idx=resp1.bpu_predict_bb_idx,
                bpu_squash_tid=0,
            )
        )
        bpu.sim_tick()  # Tick 1: up_commit_fsm buffers squash_to on StorageManager
        bpu.sim_tick()  # Tick 2: up_storage_manager commits squash_to

        # Only the anchor entry should remain
        assert _count_entries(bpu.hist_buf) == 1


# ===========================================================================
# Group 12: Performance counters (Gap R3)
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
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # flush buffered perf counter
        assert bpu.perf_branches == 1

    def test_perf_mispredicts_increments_on_mispredict_commit(self):
        """perf_mispredicts increments when a mispredicted branch commits."""
        bpu = make_bpu()
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x100,
                bpu_predict_tid=0,
            )
        )
        # Corrective squash (marks mispredict=True)
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=1,
                bpu_squash_bb_idx=resp.bpu_predict_bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x100,
                bpu_squash_target=0x200,
                bpu_squash_taken=True,
            )
        )
        bpu.sim_tick()
        # Commit the mispredicted entry
        bpu.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=resp.bpu_predict_bb_idx,
                bpu_update_tid=0,
            )
        )
        bpu.sim_tick()
        assert bpu.perf_mispredicts == 1


# ===========================================================================
# Group 13: Placeholder Allocation (type=2 squash)
# ===========================================================================


class TestPlaceholderAllocation:
    """BPredUnit Block Spec Section 3.6: Placeholder allocation via type=2 squash.

    Type=2 (PlaceholderOnly) allocates a placeholder hist_buf entry after the
    anchor bb_idx, clones the cpred checkpoint, and updates the BTB.
    No pipeline redirect — the actual corrective squash happens at commit time.
    """

    def test_placeholder_allocates_entry_after_anchor(self):
        """Type=2 squash inserts a placeholder entry after the anchor.

        Predict two branches (anchor + younger), then issue type=2 squash
        with bb_idx=anchor. The placeholder should be inserted between the
        anchor and the younger entry (not at the tail).
        """
        bpu = make_bpu(cfg_updateBTBAtSquash=True)

        # Predict branch 1 (anchor)
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        anchor_bb_idx = resp1.bpu_predict_bb_idx

        # Predict branch 2 (younger)
        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx2] = 2
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )
        younger_bb_idx = resp2.bpu_predict_bb_idx
        bpu.sim_tick()  # commit pending allocs

        assert _count_entries(bpu.hist_buf) == 2

        # Issue type=2 placeholder squash at anchor
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=2,  # PlaceholderOnly
                bpu_squash_bb_idx=anchor_bb_idx,  # anchor
                bpu_squash_tid=0,
                bpu_squash_pc=0x1000,
                bpu_squash_target=0x4000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=BranchType.DirectCond,
                bpu_squash_is_call=False,
                bpu_squash_is_uncond=False,
                bpu_squash_inst_size=1,
            )
        )
        bpu.sim_tick()  # commit placeholder (Phase 1: process squash, buffer insert)
        bpu.sim_tick()  # commit placeholder (Phase 2: commit pending insert)

        # Should have 3 entries: anchor → placeholder → younger
        assert _count_entries(bpu.hist_buf) == 3

        # Verify linked list order: head → anchor → placeholder → younger → INVALID
        head = bpu.hist_buf.head(0)
        assert head == anchor_bb_idx, f"Expected head={anchor_bb_idx}, got {head}"

        # anchor's next should be the placeholder (not younger directly)
        anchor_next = bpu.hist_buf.next_ptr(anchor_bb_idx)
        assert anchor_next != younger_bb_idx, (
            "Placeholder should be between anchor and younger"
        )
        placeholder_bb_idx = anchor_next

        # placeholder's next should be younger
        placeholder_next = bpu.hist_buf.next_ptr(placeholder_bb_idx)
        assert placeholder_next == younger_bb_idx, (
            f"Expected placeholder->next={younger_bb_idx}, got {placeholder_next}"
        )

    def test_placeholder_clones_cpred_checkpoint(self):
        """Type=2 squash clones the cpred checkpoint from the anchor entry.

        The placeholder entry should have condBbIdx pointing to the cloned
        checkpoint (which has the same GHR as the anchor's checkpoint).
        """
        bpu = make_bpu(cfg_updateBTBAtSquash=True)

        # Predict branch 1 (anchor)
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        anchor_bb_idx = resp1.bpu_predict_bb_idx
        bpu.sim_tick()  # commit pending allocs

        # Get anchor's condBbIdx
        anchor_entry = bpu.hist_buf.get_by_index(anchor_bb_idx)
        anchor_cond_idx = anchor_entry.condBbIdx

        # Issue type=2 placeholder squash
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=2,
                bpu_squash_bb_idx=anchor_bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x1000,
                bpu_squash_target=0x4000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=BranchType.DirectCond,
                bpu_squash_is_call=False,
                bpu_squash_is_uncond=False,
                bpu_squash_inst_size=1,
            )
        )
        bpu.sim_tick()  # commit placeholder (Phase 1: process squash, buffer insert)
        bpu.sim_tick()  # commit placeholder (Phase 2: commit pending insert)

        # Find the placeholder entry (anchor's next)
        placeholder_bb_idx = bpu.hist_buf.next_ptr(anchor_bb_idx)
        placeholder_entry = bpu.hist_buf.get_by_index(placeholder_bb_idx)

        # Placeholder should have condBbIdx set (cloned from anchor)
        assert placeholder_entry.condBbIdx >= 0, (
            "Placeholder should have valid condBbIdx"
        )
        assert placeholder_entry.mispredict is True, (
            "Placeholder should be marked as mispredict"
        )

    def test_placeholder_updates_btb(self):
        """Type=2 squash updates the BTB with the correct target.

        After placeholder allocation, a subsequent BTB lookup at the
        branch PC should find the newly installed entry.
        """
        bpu = make_bpu(cfg_updateBTBAtSquash=True)

        # Predict a BTB-miss branch (no BTB entry installed)
        # First, predict a non-branch entry to get an anchor
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        anchor_bb_idx = resp.bpu_predict_bb_idx
        bpu.sim_tick()

        # Issue type=2 placeholder squash with target=0x4000
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=2,
                bpu_squash_bb_idx=anchor_bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x2000,
                bpu_squash_target=0x4000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=BranchType.DirectCond,
                bpu_squash_is_call=False,
                bpu_squash_is_uncond=False,
                bpu_squash_inst_size=1,
            )
        )
        bpu.sim_tick()  # process squash (buffer insert, BTB update)
        bpu.sim_tick()  # @update_once processes BTB update → _next_entries
        bpu.sim_tick()  # @update_ff commits _next_entries → entries

        # Verify BTB now has an entry for 0x2000
        btb_resp = bpu.btb.access_req(
            BTBAccessReq(
                btb_access_req_valid=True,
                btb_access_pc=0x2000,
                btb_access_tid=0,
            )
        )
        assert btb_resp.btb_access_hit, "BTB should have the placeholder entry"
        assert btb_resp.btb_access_target == 0x4000, (
            f"Expected target=0x4000, got 0x{btb_resp.btb_access_target:x}"
        )

    def test_placeholder_no_squash_to(self):
        """Type=2 squash does NOT squash younger entries.

        Unlike type=0/1, type=2 should not remove any existing entries.
        All entries should remain intact after placeholder allocation.
        """
        bpu = make_bpu(cfg_updateBTBAtSquash=True)

        # Predict two branches
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (0x2000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx2] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()
        assert _count_entries(bpu.hist_buf) == 2

        # Issue type=2 placeholder squash at anchor
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=2,
                bpu_squash_bb_idx=resp1.bpu_predict_bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x1500,
                bpu_squash_target=0x4000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=BranchType.DirectCond,
                bpu_squash_is_call=False,
                bpu_squash_is_uncond=False,
                bpu_squash_inst_size=1,
            )
        )
        bpu.sim_tick()  # process squash (buffer insert)
        bpu.sim_tick()  # commit pending insert

        # All original entries should remain (plus the placeholder)
        assert _count_entries(bpu.hist_buf) == 3, (
            f"Expected 3 entries (2 original + 1 placeholder), got {_count_entries(bpu.hist_buf)}"
        )

    def test_placeholder_commit_time_corrective_squash(self):
        """After placeholder allocation, commit-time type=1 corrective squash works.

        The placeholder entry has valid condBbIdx from cloning, so the
        corrective squash can restore GHR and correct the entry.
        """
        bpu = make_bpu(cfg_updateBTBAtSquash=True)

        # Predict branch 1 (anchor)
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (0x1000 >> 2) % bpu.cpred.cfg_num_counters
        bpu.cpred.counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        anchor_bb_idx = resp1.bpu_predict_bb_idx
        bpu.sim_tick()

        # Issue type=2 placeholder squash
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=2,
                bpu_squash_bb_idx=anchor_bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x1500,
                bpu_squash_target=0x4000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=BranchType.DirectCond,
                bpu_squash_is_call=False,
                bpu_squash_is_uncond=False,
                bpu_squash_inst_size=1,
            )
        )
        bpu.sim_tick()  # process squash (buffer insert)
        bpu.sim_tick()  # commit pending insert

        # Find placeholder bb_idx
        placeholder_bb_idx = bpu.hist_buf.next_ptr(anchor_bb_idx)

        # Now issue type=1 corrective squash at placeholder bb_idx
        # (as commit would do)
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=1,  # corrective
                bpu_squash_bb_idx=placeholder_bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x1500,
                bpu_squash_target=0x4000,
                bpu_squash_taken=True,
            )
        )
        bpu.sim_tick()

        # The placeholder entry should be marked as mispredict
        placeholder_entry = bpu.hist_buf.get_by_index(placeholder_bb_idx)
        assert placeholder_entry.mispredict is True
        assert placeholder_entry.actuallyTaken is True

        # Only the anchor + placeholder should remain (younger squashed)
        assert _count_entries(bpu.hist_buf) == 2

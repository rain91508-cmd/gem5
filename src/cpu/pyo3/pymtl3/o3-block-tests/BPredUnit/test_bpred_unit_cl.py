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
    set_idx = (pc >> bpu.btb._cfg_inst_shift) % bpu.btb._cfg_num_sets
    tag = (
        (pc >> bpu.btb._cfg_inst_shift)
        >> int(__import__("math").log2(bpu.btb._cfg_num_sets))
    ) & ((1 << bpu.btb._cfg_tag_bits) - 1)
    # Find an invalid way or use LRU
    for way in range(bpu.btb._cfg_assoc):
        entry = bpu.btb._state_entries[set_idx][way]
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
            # Move this way to MRU (index 0)
            lru_list = bpu.btb._state_lru[set_idx]
            lru_list.remove(way)
            lru_list.insert(0, way)
            return
    # Evict LRU (last element)
    lru_way = bpu.btb._state_lru[set_idx][-1]
    entry = bpu.btb._state_entries[set_idx][lru_way]
    entry.valid = True
    entry.tag = tag
    entry.target = target
    entry.branch_type = br_type
    entry.is_call = is_call
    entry.is_return = is_return
    entry.is_indirect = is_indirect
    entry.is_uncond = is_uncond
    entry.inst_size = 4
    # Move this way to MRU (index 0)
    lru_list = bpu.btb._state_lru[set_idx]
    lru_list.remove(lru_way)
    lru_list.insert(0, lru_way)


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
        # Index = ((pc >> inst_shift) ^ ghr) % num_counters; ghr=0 initially
        idx = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx] = 2  # weakly taken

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
        idx = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx] = 2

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
        idx = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx] = 2
        call_req = BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=0x1000,
            bpu_predict_tid=0,
        )
        bpu.predict_req(call_req)
        # Pace: each predict is a cold-start (own+target = 2 hist rows), and
        # the StorageManager admits only max_allocs=2 per cycle — drain before
        # the return predict so the 2 predicts each own a cycle.
        bpu.sim_tick()
        # The RAS pop reads the COMMITTED _state_stack; advance >=2 sim_ticks so
        # the push (pc+4 -> _next_stack) commits to _state_stack before the pop.
        bpu.sim_tick()

        # Now predict a return at the target
        install_btb_entry(
            bpu,
            pc=0x2000,
            target=0x0,
            br_type=BranchType.Return,
            is_return=True,
            # Direction-independent so the RAS pop fires without gshare-cond gating.
            is_uncond=True,
        )
        idx2 = (
            ((0x2000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx2] = 2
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
        idx = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        # Pace: drain the cold-start alloc (2 rows / max_allocs=2) so the
        # return predict owns its own cycle.
        bpu.sim_tick()
        # The RAS pop reads the COMMITTED _state_stack; advance >=2 sim_ticks so
        # the push (pc+4 -> _next_stack) commits to _state_stack before the pop.
        bpu.sim_tick()

        # Return: BTB says target=0x9999, but RAS has 0x1004
        install_btb_entry(
            bpu,
            pc=0x2000,
            target=0x9999,
            br_type=BranchType.Return,
            is_return=True,
            # Direction-independent so the RAS pop fires without gshare-cond gating.
            is_uncond=True,
        )
        idx2 = (
            ((0x2000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx2] = 2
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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        # Pace: drain the cold-start alloc (2 rows / max_allocs=2) so branch
        # 2's predict owns its own cycle.
        bpu.sim_tick()

        # Predict branch 2
        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (
            ((0x2000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx2] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )

        # Commit pending allocs before checking count
        bpu.sim_tick()

        # LAZY-SUCCESSOR: 2 predicts are 2 self-allocated rows.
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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        # Pace: drain the cold-start alloc (2 rows / max_allocs=2) so the
        # second predict owns its own cycle.
        bpu.sim_tick()

        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (
            ((0x2000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx2] = 2
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )

        # Commit pending allocs before checking count
        bpu.sim_tick()

        # LAZY-SUCCESSOR: 2 predicts → 2 rows.
        assert _count_entries(bpu.hist_buf) == 2

        # Update: commit entries up to and including the first entry
        # bb_idx is the checkpoint index of the first prediction
        update_req = BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=resp1.bpu_predict_bb_idx,
            bpu_update_tid=0,
            bpu_update_tgt_end=True,
        )
        bpu.update_req(update_req)
        bpu.sim_tick()  # Tick 1: up_commit_fsm processes FSM → buffers release_head
        bpu.sim_tick()  # Tick 2: up_storage_manager commits release_head

        # The update commits entries from head up to and including branch 1's
        # row (bb_idx). Under lazy (1 row/predict, no separate cold-start
        # target row), only branch 2's own row remains → 1 stays.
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

        # P1 mechanism #1: the BTB-install decision accounts for the OBSERVED
        # direction — a predominantly-NOT-taken branch is not installed.  The
        # observed direction is the gshare counter (>=2 = taken); pre-train it
        # so this taken branch is admitted (a fresh, never-trained branch with
        # counter 0 is NOT installed until its direction is learned).
        idx = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        # The gate reads the COMMITTED counter, which the next @update_ff
        # overwrites from _next_counters — set both so the direct write
        # survives to the gate read.
        bpu.cpred._state_counters[idx] = 2
        bpu.cpred._next_counters[idx] = 2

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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2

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
        """drain_complete returns True only after the full commit-walk drain
        AND the pending cpred ops flush (ADR-0016 release gate + ADR-0042
        finalization).

        After predicting a BTB-hit conditional (allocates hist + cpred
        checkpoint rows), commit it through the block-end update walk. The
        walk trains cPred, releases the checkpoint, and frees the hist row;
        drain_complete becomes True only once the walk exporter drain AND the
        checkpoint flush both complete. Asserts the transition on the released
        row rather than a fixed 2-tick True.
        """
        bpu = make_bpu()
        install_btb_entry(
            bpu, pc=0x1000, target=0x2000, br_type=BranchType.DirectCond
        )
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending predict allocs
        # A predicted branch owns live hist + checkpoint rows → not drained.
        assert bpu.drain_complete_req(None).complete is False

        # Commit the branch's own row via a block-end update walk.
        bpu.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=resp.bpu_predict_bb_idx,
                bpu_update_tid=0,
                bpu_update_tgt_end=True,
            )
        )
        for _ in range(3):
            bpu.sim_tick()

        # The per-BB cold-start TARGET row is still live; commit it next.
        tail = bpu.hist_buf.tail(0)
        bpu.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=tail,
                bpu_update_tid=0,
                bpu_update_tgt_end=True,
            )
        )
        # Tick until the full drain + cpred ops flush completes (bounded).
        drained = False
        for _ in range(30):
            bpu.sim_tick()
            if bpu.drain_complete_req(None).complete:
                drained = True
                break
        assert drained, "drain_complete should become True after the commit-walk drain"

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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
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

        When the history buffer (or its checkpoint pool) is full, the
        predict response should have bpu_hist_full=True and
        bpu_predict_resp_valid=False.
        """
        bpu = make_bpu(cfg_max_hist_depth=2)
        # LAZY (1 row/predict): every predict self-allocates exactly one hist
        # row + one cpred checkpoint (single lazy ck). pool is depth-2, so the
        # first two predicts fill it: hist count = 2.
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
        # Both predicts committed: hist count == 2 (pool full).
        assert _count_entries(bpu.hist_buf) == 2

        # The predict that would overflow the depth-2 pool is backpressured
        # (bpu_hist_full), no new entry is allocated.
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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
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

    def test_btb_update_skip_logic(self):
        """Test BTB update skip logic: call → updated, return → skipped,
        conditional → updated, indirect → skipped (with ipred).

        BTB install is keyed on the branch's LAST-2-BYTE address
        (ADR-0023 item 5 / ADR0018), so we assert the presence of each entry
        at its own last-2-byte set/way (tag match) — addressing-agnostic,
        NOT an exact global entry count (multiple branches at different keys
        alias into different sets/ways).

        Each predict is followed by a sim_tick to drain the hist_buf / cpred
        alloc buffers before the next predict (max_allocs_per_cycle=2).
        """
        bpu = make_bpu(
            cfg_requiresBTBHit=False,
            cfg_updateBTBAtSquash=False,
            cfg_ipred_type="simple",
        )
        import math

        # Does the BTB hold a valid entry installed at `pc`'s last-2-byte key
        # carrying `target`?
        def has_entry(pc, target, inst_size=1):
            key = (pc + (4 if inst_size == 1 else 2) - 1) & ~1
            set_idx = (key >> bpu.btb._cfg_inst_shift) % bpu.btb._cfg_num_sets
            lg = int(math.log2(bpu.btb._cfg_num_sets))
            tag = (key >> bpu.btb._cfg_inst_shift) >> lg
            for way in range(bpu.btb._cfg_assoc):
                e = bpu.btb._state_entries[set_idx][way]
                if e.valid and e.tag == tag and e.target == target:
                    return True
            return False

        # Helper: predict a branch, commit it via the update walk (this is the
        # BTB-install path when updateBTBAtSquash=False).
        def install_predict_commit(pc, target, br_type, **kw):
            install_btb_entry(
                bpu, pc=pc, target=target, br_type=br_type, **kw
            )
            # cPred indexes at (last2byte_key >> inst_shift) ^ ghr; the GHR
            # has advanced past earlier predictions, so key the counter on the
            # CURRENT register so this branch is predicted TAKEN.
            key = ((pc + 3) & ~1) >> bpu.cpred._cfg_inst_shift
            idx = (key ^ bpu.cpred._state_ghr[0]) % bpu.cpred._cfg_num_counters
            bpu.cpred._state_counters[idx] = 2
            bpu.cpred._next_counters[idx] = 2
            resp = bpu.predict_req(
                BPUPredictReq(
                    bpu_predict_req_valid=True,
                    bpu_predict_pc=pc,
                    bpu_predict_tid=0,
                )
            )
            bpu.update_req(
                BPUUpdateReq(
                    bpu_update_valid=True,
                    bpu_update_bb_idx=resp.bpu_predict_bb_idx,
                    bpu_update_tid=0,
                    bpu_update_tgt_end=True,
                )
            )
            bpu.sim_tick()  # FSM processes the entry (buffers BTB update if any)
            bpu.sim_tick()  # BTB up_process applies the update to _next_entries
            bpu.sim_tick()  # BTB @update_ff commits to state
            return resp

        # --- Case 1: Call branch → BTB updated at its last-2-byte key ---
        install_predict_commit(0x500, 0x1000, BranchType.CallDirect, is_call=True)
        assert has_entry(0x500, 0x1000), "call should install a BTB entry (last-2-byte)"

        # --- Case 2: Return branch → BTB update skipped ---
        install_predict_commit(0x1000, 0x0, BranchType.Return, is_return=True)
        assert not has_entry(0x1000, 0x0), "return should NOT install a BTB entry"

        # --- Case 3: Conditional branch → BTB updated ---
        install_predict_commit(
            0x2000, 0x3000, BranchType.DirectCond
        )
        assert has_entry(0x2000, 0x3000), "cond should install a BTB entry (last-2-byte)"

        # --- Case 4: Indirect branch (with ipred) → BTB update skipped ---
        install_predict_commit(
            0x3000, 0x4000, BranchType.IndirectCond, is_indirect=True
        )
        assert not has_entry(0x3000, 0x4000), "indirect should NOT install a BTB entry"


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
        # Pace: drain the cold-start alloc (2 rows / max_allocs=2) so the
        # second predict owns its own cycle.
        bpu.sim_tick()
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x200,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # commit pending allocs
        # LAZY-SUCCESSOR: 2 predicts → 2 rows.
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
        assert bpu._state_perf_branches == 0
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x100,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()  # flush buffered perf counter
        assert bpu._state_perf_branches == 1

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
                bpu_update_tgt_end=True,
            )
        )
        bpu.sim_tick()
        # One more tick for @update_ff to commit _next_perf_mispredicts → _state_perf_mispredicts
        bpu.sim_tick()
        assert bpu._state_perf_mispredicts == 1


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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        anchor_bb_idx = resp1.bpu_predict_bb_idx
        # Pace: drain the cold-start alloc (2 rows / max_allocs=2) so branch
        # 2's predict owns its own cycle.
        bpu.sim_tick()

        # Predict branch 2 (younger)
        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (
            ((0x2000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx2] = 2
        resp2 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )
        younger_bb_idx = resp2.bpu_predict_bb_idx
        bpu.sim_tick()  # commit pending allocs

        # LAZY-SUCCESSOR: 2 predicts → 2 rows.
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

        # Should have 3 entries: anchor → placeholder → younger (+ target rows)
        assert _count_entries(bpu.hist_buf) == 3

        # Verify linked list order: head → anchor → placeholder → younger → INVALID
        head = bpu.hist_buf.head(0)
        assert (
            head == anchor_bb_idx
        ), f"Expected head={anchor_bb_idx}, got {head}"

        # anchor's next should be the placeholder (not younger directly)
        anchor_next = bpu.hist_buf.next_ptr(anchor_bb_idx)
        assert (
            anchor_next != younger_bb_idx
        ), "Placeholder should be between anchor and younger"
        placeholder_bb_idx = anchor_next

        # placeholder's next should be younger
        placeholder_next = bpu.hist_buf.next_ptr(placeholder_bb_idx)
        assert (
            placeholder_next == younger_bb_idx
        ), f"Expected placeholder->next={younger_bb_idx}, got {placeholder_next}"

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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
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
        assert (
            placeholder_entry.condBbIdx >= 0
        ), "Placeholder should have valid condBbIdx"
        assert (
            placeholder_entry.mispredict is True
        ), "Placeholder should be marked as mispredict"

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

        # P1 mechanism #1: the BTB-install decision accounts for the OBSERVED
        # direction (gshare counter >= 2 = taken) — a predominantly-not-taken
        # branch is not installed.  Pre-train the direction counter for the
        # placeholder branch (0x2000) so this taken placeholder is admitted.
        idx = (
            ((0x2000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        # The gate reads the COMMITTED counter, which the next @update_ff
        # overwrites from _next_counters — set both so the direct write
        # survives to the gate read.
        bpu.cpred._state_counters[idx] = 2
        bpu.cpred._next_counters[idx] = 2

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
        assert (
            btb_resp.btb_access_target == 0x4000
        ), f"Expected target=0x4000, got 0x{btb_resp.btb_access_target:x}"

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
        idx1 = (
            ((0x1000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx1] = 2
        resp1 = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x1000,
                bpu_predict_tid=0,
            )
        )
        # Pace: drain the cold-start alloc (2 rows / max_allocs=2) so branch
        # 2's predict owns its own cycle.
        bpu.sim_tick()
        install_btb_entry(
            bpu, pc=0x2000, target=0x3000, br_type=BranchType.DirectCond
        )
        idx2 = (
            ((0x2000 + 3) & ~1) >> bpu.cpred._cfg_inst_shift
        ) % bpu.cpred._cfg_num_counters
        bpu.cpred._state_counters[idx2] = 2
        bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0x2000,
                bpu_predict_tid=0,
            )
        )
        bpu.sim_tick()
        # LAZY-SUCCESSOR: 2 predicts → 2 rows.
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
        assert (
            _count_entries(bpu.hist_buf) == 3
        ), f"Expected 3 entries (2 original + 1 placeholder), got {_count_entries(bpu.hist_buf)}"

    def test_placeholder_commit_time_corrective_squash(self):
        """Resolve-time type-1 corrective promotes an anchor-missing row.

        The decode-time type=2 placeholder was REMOVED (ADR-0023 item 2 /
        ADR-0015 §1 / ADR-0015 addendum): no caller emits squash_type==2 any
        more, and no type-2 squashes are produced.  A no-lookup conditional
        that resolves TAKEN (BTB miss → never predicted at fetch) flows
        through the resolve-time type=1 corrective squash on an INVALID /
        anchor-missing bb_idx; the squash promotes a fresh row and owns it:
        pc/target written, endBlocked=True, BTB installed, and the
        cpred_btb_miss_redirect pulse strobes.
        """
        bpu = make_bpu(cfg_updateBTBAtSquash=True)

        # Issue a type-1 corrective squash with an invalid (anchor-missing)
        # bb_idx — a fresh BPU has no hist rows, so idx 5 is invalid.
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=1,  # corrective → resolve-time promotion
                bpu_squash_bb_idx=5,  # invalid anchor → promote a new row
                bpu_squash_tid=0,
                bpu_squash_pc=0x1000,
                bpu_squash_target=0x2000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=BranchType.DirectCond,
                bpu_squash_is_call=False,
                bpu_squash_is_uncond=False,
                bpu_squash_inst_size=1,
            )
        )
        # Tick 1: @update_once _do_squash promotes a fresh tail row, trains
        #          the counter, stamps cpred_btb_miss_redirect, and buffers
        #          the BTB update.
        bpu.sim_tick()
        # Tick 2: BTB up_process applies the update; hist/cpred allocs commit.
        bpu.sim_tick()
        # Tick 3: BTB @update_ff commits the entry to state.
        bpu.sim_tick()

        # The promoted row is the newest (tail) hist entry and is OWNED by
        # the resolving branch.
        tail = bpu.hist_buf.tail(0)
        promoted = bpu.hist_buf.get_by_index(tail)
        assert promoted is not None and promoted["valid"]
        assert promoted["pc"] == 0x1000
        assert promoted["target"] == 0x2000
        assert promoted["endBlocked"] is True
        assert promoted["actuallyTaken"] is True
        assert promoted["mispredict"] is True

        # BTB was installed at the branch's last-2-byte key (access probes
        # addr and addr+2, so a branch-start access hits the key).
        btb_resp = bpu.btb.access_req(
            BTBAccessReq(
                btb_access_req_valid=True,
                btb_access_pc=0x1000,
                btb_access_tid=0,
            )
        )
        assert btb_resp.btb_access_hit is True
        assert btb_resp.btb_access_target == 0x2000

        # The no-lookup-then-taken resolve strobed cpred_btb_miss_redirect.
        assert (
            bpu._state_perf_cpred_btb_miss_redirect >= 1
        ), "cpred_btb_miss_redirect should pulse for a no-lookup taken resolve"

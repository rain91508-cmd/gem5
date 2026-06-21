"""Tests for BPredUnitCL update_req / train_req end-to-end flow.

Exercises the commit-time update path through the full predict → squash →
update cycle using only external interfaces. Verifies that the conditional
predictor counter table is correctly trained through the update_req →
cpred.train_req(squashed=False) path.

Spec reference: BPredUnit Block Spec Sections 2.3–2.5

Three phases:
  Phase 1: Bootstrap — train counter[4095] from 0 to 2 (taken threshold)
            using predict→squash(taken)→update cycles.
  Phase 2: Clean commit — predict taken, commit without squash, verify
            drain_complete and next prediction still taken.
  Phase 3: Reversal — squash(not-taken) + update, verify counter[4095]
            decremented from 3 to 2 via direct counter read.

Timing note (VERIFIED by trace):
  The @update_ff blocks fire in order: up_gshare → up_btb → up_bpu.
  This means cpred training operations buffered by up_bpu (via _do_squash
  and _do_update) are NOT visible to up_gshare until the NEXT sim_tick.
  Therefore each iteration requires TWO sim_ticks:
    Tick N:   up_bpu processes squash+update → buffers cpred ops
    Tick N+1: up_gshare processes cpred ops → counters updated
"""

from o3.bpred_unit_cl import BPredUnitCL, BranchType
from o3.interfaces.bpu_predict_ifc import BPUPredictReq, BPUPredictResp
from o3.interfaces.bpu_squash_ifc import BPUSquashReq
from o3.interfaces.bpu_update_ifc import BPUUpdateReq
from pymtl3 import DefaultPassGroup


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
    cfg_updateBTBAtSquash=True,
    cfg_speculativeHistUpdate=False,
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


def train_taken_cycle(bpu, pc, tid, target_pc):
    """Perform one predict→squash(taken=True)→update cycle with dual ticks.

    Returns the BPUPredictResp from the predict call.
    """
    print(f"TRACE train_taken_cycle pc={pc} tid={tid}")
    resp = bpu.predict_req(
        BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=pc,
            bpu_predict_tid=tid,
        )
    )
    bpu.squash_req(
        BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,
            bpu_squash_bb_idx=resp.bpu_predict_bb_idx,
            bpu_squash_tid=tid,
            bpu_squash_pc=pc,
            bpu_squash_target=target_pc,
            bpu_squash_taken=True,
        )
    )
    bpu.update_req(
        BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=resp.bpu_predict_bb_idx,
            bpu_update_tid=tid,
        )
    )
    # Tick 1: up_bpu processes squash+update → buffers cpred ops, up_btb commits BTB update
    print("TRACE tick1")
    bpu.sim_tick()
    # Tick 2: up_gshare processes cpred ops → counters updated
    print("TRACE tick2")
    bpu.sim_tick()
    return resp


# ===========================================================================
# Phase 1: Bootstrap — train predictor from not-taken → taken
# ===========================================================================


class TestBootstrap:
    """Phase 1: Train counter[4095] from 0 to 2 (taken threshold) using
    only external interfaces.

    With PC=0, the gshare counter index = GHR % num_counters.
    Each predict→squash(taken=True)→update cycle trains the counter at
    index = (predict-time GHR) % 4096.

    GHR progression per cycle: GHR_{N+1} = (GHR_N << 1) | 1 = 2^{N+1} - 1
    Counter index at cycle N: (2^N - 1) % 4096

    Counter[4095] is trained at cycles 12 and 13:
      2^12 - 1 = 4095 ≡ 4095 (mod 4096)
      2^13 - 1 = 8191 ≡ 4095 (mod 4096)

    After 14 cycles: counter[4095] = 2, predicting taken.
    """

    NUM_CYCLES = 14  # number of training cycles (each = 2 sim_ticks)

    def test_bootstrap_predicts_taken(self):
        """After 14 training cycles, predictor flips from not-taken to taken."""
        bpu = make_bpu()
        target_pc = 0x1000

        for i in range(self.NUM_CYCLES):
            resp = train_taken_cycle(bpu, pc=0, tid=0, target_pc=target_pc)
            assert resp.bpu_predict_resp_valid, f"predict failed at cycle {i}"

            # First cycle: BTB miss → NoBranch, pred_taken=False
            # Subsequent cycles: BTB hit → DirectCond, pred_taken from counter
            if i == 0:
                assert resp.bpu_predict_taken is False, (
                    "first predict (BTB miss) must return not-taken"
                )
            else:
                assert resp.bpu_predict_taken is False, (
                    f"cycle {i}: predictor should still be not-taken "
                    f"(counter[4095]={bpu.cpred.counters[4095]})"
                )

        # One extra tick to commit the last training update (counters[4095]
        # is written to _next_counters in up_process and committed in the
        # following up_gshare @update_ff).
        bpu.sim_tick()

        # --- Final assertion: predictor now predicts taken ---
        final = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0,
                bpu_predict_tid=0,
            )
        )
        assert final.bpu_predict_taken is True, (
            "predictor should predict taken after training"
        )
        assert final.bpu_predict_target == target_pc, (
            f"expected target 0x{target_pc:x}, got 0x{final.bpu_predict_target:x}"
        )
        # Direct counter verification
        print(f"DEBUG bootstrap final: counters[4095]={bpu.cpred.counters[4095]} counters[0]={bpu.cpred.counters[0]} ghr={bpu.cpred.ghr}")
        assert bpu.cpred.counters[4095] == 2, (
            f"expected counter[4095]=2, got {bpu.cpred.counters[4095]}"
        )


# ===========================================================================
# Phase 2: Clean commit of correctly-predicted branch
# ===========================================================================


class TestCleanCommit:
    """Phase 2: Correctly-predicted branch goes through commit without
    a prior squash. Verify drain_complete and predictor persistence."""

    def test_clean_commit_and_drain(self):
        """Commit a correctly-predicted taken branch without squash,
        then verify drain_complete and subsequent predictions."""
        bpu = make_bpu()
        target_pc = 0x1000

        # --- Bootstrap to taken (same as Phase 1) ---
        for _ in range(14):
            train_taken_cycle(bpu, pc=0, tid=0, target_pc=target_pc)

        # Direct counter verification (after one more tick to commit _next → state)
        print(f"DEBUG before extra tick: counters[4095]={bpu.cpred.counters[4095]} counters[0]={bpu.cpred.counters[0]} ghr={bpu.cpred.ghr}")
        bpu.sim_tick()
        print(f"DEBUG after extra tick:  counters[4095]={bpu.cpred.counters[4095]} counters[0]={bpu.cpred.counters[0]} ghr={bpu.cpred.ghr}")
        assert bpu.cpred.counters[4095] == 2, (
            f"expected counter[4095]=2 after bootstrap, got {bpu.cpred.counters[4095]}"
        )

        # --- Predict taken (correctly-predicted) ---
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is True
        taken_bb_idx = resp.bpu_predict_bb_idx

        # Commit without squash (correctly-predicted)
        bpu.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=taken_bb_idx,
                bpu_update_tid=0,
            )
        )
        # Tick 1: up_bpu processes update → buffers cpred train (squashed=False)
        bpu.sim_tick()
        # Tick 2: up_gshare processes cpred train → counter[4095] = min(2+1, 3) = 3
        bpu.sim_tick()

        # Verify drain_complete — all queues should be empty
        assert bpu.drain_complete_req(True).complete is True, (
            "BPU should be quiescent after clean commit"
        )
        # Counter should be 3 after commit
        assert bpu.cpred.counters[4095] == 3, (
            f"expected counter[4095]=3 after clean commit, got {bpu.cpred.counters[4095]}"
        )

        # Verify next prediction still taken (counter persisted through commit)
        next_resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0,
                bpu_predict_tid=0,
            )
        )
        assert next_resp.bpu_predict_resp_valid
        assert next_resp.bpu_predict_taken is True, (
            "predictor should still predict taken after clean commit"
        )


# ===========================================================================
# Phase 3: Reversal — squash not-taken, verify counter[4095] decremented
# ===========================================================================


class TestReversal:
    """Phase 3: Reverse a taken prediction by squash(not-taken) + update.
    With the _do_train fix (restore predict-time GHR), the counter at the
    prediction-time index (4095) is decremented.

    Verify directly via bpu.cpred.counters[4095] == 2 (was 3).
    """

    def test_reversal_decrements_counter(self):
        """Squash a taken prediction with actuallyTaken=False, then verify
        counter[4095] is decremented."""
        bpu = make_bpu()
        target_pc = 0x1000

        # --- Bootstrap to taken (14 cycles) + clean commit (2 ticks) ---
        for _ in range(14):
            train_taken_cycle(bpu, pc=0, tid=0, target_pc=target_pc)

        # Extra tick to commit the last training update before predicting.
        bpu.sim_tick()

        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is True

        # Commit correctly-predicted branch to advance counter to 3
        bpu.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=resp.bpu_predict_bb_idx,
                bpu_update_tid=0,
            )
        )
        bpu.sim_tick()
        bpu.sim_tick()

        counter_before = bpu.cpred.counters[4095]
        assert counter_before == 3, (
            f"expected counter[4095]=3 after 14 taken + 1 correct commit, "
            f"got {counter_before}"
        )

        # --- Predict taken (to get bb_idx for reversal) ---
        resp = bpu.predict_req(
            BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=0,
                bpu_predict_tid=0,
            )
        )
        assert resp.bpu_predict_taken is True
        taken_bb_idx = resp.bpu_predict_bb_idx

        # Squash with actuallyTaken=False + update
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=1,
                bpu_squash_bb_idx=taken_bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0,
                bpu_squash_target=target_pc,
                bpu_squash_taken=False,
            )
        )
        bpu.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=taken_bb_idx,
                bpu_update_tid=0,
            )
        )
        # Tick 1: up_bpu processes squash(not-taken) + update → buffers cpred ops
        bpu.sim_tick()
        # Tick 2: up_gshare processes cpred ops → counter[4095] decremented
        bpu.sim_tick()

        # Directly verify counter[4095] was decremented from 3 to 2
        counter_after = bpu.cpred.counters[4095]
        assert counter_after == 2, (
            f"expected counter[4095]=2 after not-taken squash+update, "
            f"got {counter_after}"
        )
"""FIXC hand-off block test (ADR-0042 "new BB -> new row").

WHAT THIS PINS (mechanism)
--------------------------
A corrective (type=1) squash resolves the post-squash GHR with the branch's
ACTUAL direction (`_do_squash`, `_vfx_res`).  That resolved value is carried
to the NEXT prediction through a single-slot hand-off so the new BB's own
hist row gets a checkpoint holding the RESOLVED GHR instead of the truncated
value inherited from the anchor row.

The hand-off is ff-REGISTERED (fv-strict, 2026-09-16): the arming
`@update_once` writes the working copy `s._next_vfx_pend`, the `up_bpu`
`@update_ff` commits it to `s._state_vfx_pend`, and the consuming
`CalleeIfcCL` (`_predict`) READS the registered copy and CLEARS the working
copy (R15: a callee must not write state_).  The clear lands at the next
commit, so the slot returns to empty and cannot leak into a later prediction.

WHAT IS ASSERTED HERE
---------------------
Two ADR-0042-derived, externally-observable invariants, both read through
public block interfaces and public `cpred_*` accessors; neither mirrors the
implementation's own output:

  1. NEW BB -> NEW ROW.  After a corrective squash, the very next prediction
     allocates its OWN row (`condOwnAlloc == True`) with its OWN conditional
     checkpoint (`condBbIdx >= 0`) -- it does not adopt the anchor's row.

  2. CHECKPOINT == THE REGISTER IT READS WITH (ADR-0042 rule 2 / the
     `train_index == lookup_index` invariant).  The new row's checkpoint
     payload is `(R << 1) | predTaken` for a BTB-hit conditional branch,
     where R is the GHR the prediction read with -- NOT a stale speculative
     value and NOT the anchor row's truncated value.

INVARIANT 2 IS ASSERTED ONCE PER ARM/CONSUME CYCLE, TWICE.  A hand-off that
leaked (was never cleared, or was consumed twice) would corrupt a LATER
prediction's row, so the second cycle is a leak guard, not a repeat.

MEASURED SCOPE LIMIT -- READ THIS BEFORE TRUSTING THE TEST'S TEETH.
The test PASSES ON THE PRE-REFACTOR CODE TOO, and it also passes with the
FIXC refinement neutered at EITHER end (the arming store replaced by `pass`,
or the consumer forced to read an empty slot).  The refinement is therefore
NOT observable from a block test at any reachable spacing, and these
assertions are a REGRESSION NET for ADR-0042 rule 2 (own row, payload == the
register the row reads with, no hand-off leak), NOT a proof that the FIXC
hand-off changes the payload.

DECISIVE MEASUREMENT (env-gated probe on rv64ui-p-add, 2026-09-16).
At every one of the 17 consume events in the run, the armed `_vfx_res`
equalled -- bit for bit -- the raw `cpred_curr_ghr(tid)` that the predict
site itself writes into the same slot moments later (`fixc ==
predictsite_writes` for 17/17, e.g. 898779 == 898779 on 9 of them).  The
refinement therefore has NO observable effect at all on this workload: it
re-writes a slot that the predict site has already written, with the value
the predict site used.  That is why no test can discriminate it, and why
this file is a regression net rather than a proof.

Why it is not observable here, measured:
  - The predict site writes the row's checkpoint payload itself
    (`cpred_chkpt_write_entry(tid, cond_bb_idx, cpred_curr_ghr(tid))`), and
    the FIXC refinement re-writes the SAME slot later in the same predict
    call.  Both writes are buffered into the StorageManager and commit
    together, so the last one wins.
  - At the pivot the two values coincide by construction: the resolved
    post-squash GHR is `(R << 1) | actual`, the predict-site default is
    `(R << 1) | predTaken`, and `predTaken == actual` because a corrective
    squash only fires on a MISPREDICTION.
  - They can only differ after a GHR-liveness edge (`actual == R` producing
    `2R + 1`, versus `2R` from the predict-site default), and on rv64ui-p-add
    a diagnostic probe showed the refinement's value differing from the
    predict-site default at 17/17 arm events but never surviving to a
    checkpoint the predict site did not also write.  The arm -> consume gap
    was measured at exactly 1 tick on every one of those events, never 0.

Spec/ADR: BPredUnit_Block_Spec.md §3.5.3; ADR-0042 (rule 2, landing
addendum); ADR-0023 (per-BB row / checkpoint ownership).
"""

from o3.bpred_unit_cl import BPredUnitCL, BranchType
from o3.interfaces.bpu_btb_ifc import BTBUpdateReq
from o3.interfaces.bpu_predict_ifc import BPUPredictReq
from o3.interfaces.bpu_squash_ifc import BPUSquashReq
from o3.interfaces.bpu_update_ifc import BPUUpdateReq
from pymtl3 import DefaultPassGroup

# Branch PCs used by the test.  Three DISTINCT PCs so each prediction's bb
# anchor is unambiguous (the diagnostic "promote-in-place" path in
# _do_squash keys on pc identity).
PC_A = 0x000  # bootstrap branch (target 0x100)
PC_B = 0x100  # pivot: squashed with a corrective, then re-fetched
PC_C = 0x400  # unrelated later prediction (hand-off leak guard)
TGT_A = 0x100
TGT_B = 0x400
TGT_C = 0x800


def make_bpu():
    """BPredUnitCL with gshare cPred, 1-cycle latency, 1 thread."""
    dut = BPredUnitCL(
        cfg_cpred_type="gshare",
        cfg_ipred_type=None,
        cfg_bpu_latency=1,
        cfg_btb_entries=64,
        cfg_btb_ways=4,
        cfg_btb_tag_bits=16,
        cfg_ras_depth=8,
        cfg_gshare_ghr_width=20,
        cfg_gshare_num_counters=4096,
        cfg_max_hist_depth=64,
        cfg_num_threads=1,
        cfg_requiresBTBHit=True,
        cfg_updateBTBAtSquash=True,
        cfg_speculativeHistUpdate=False,
        cfg_cpred_train_mode="squash",
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def install_btb(bpu, pc, target):
    """Install one 4-byte DirectCond BTB entry, then let it commit."""
    bpu.btb_update_req(
        BTBUpdateReq(
            btb_update_valid=True,
            btb_update_pc=pc,
            btb_update_target=target,
            btb_update_tid=0,
            btb_update_type=BranchType.DirectCond,
            btb_update_inst_size=1,
        )
    )
    bpu.sim_tick()


def predict(bpu, pc):
    """One prediction through the external CalleeIfcCL interface."""
    return bpu.predict_req(
        BPUPredictReq(
            bpu_predict_req_valid=True,
            bpu_predict_pc=pc,
            bpu_predict_tid=0,
        )
    )


def correct(bpu, bb_idx, pc, target, taken):
    """Corrective squash + commit-walk update for one branch."""
    bpu.squash_req(
        BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,
            bpu_squash_bb_idx=bb_idx,
            bpu_squash_tid=0,
            bpu_squash_pc=pc,
            bpu_squash_target=target,
            bpu_squash_taken=taken,
        )
    )
    bpu.update_req(
        BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=bb_idx,
            bpu_update_tid=0,
            bpu_update_tgt_end=True,
        )
    )


def drain(bpu, ticks=2):
    """Advance the model; @update_ff commits precede @update_once each tick,
    so 2 ticks both land the arming squash's commit and let the consuming
    prediction's buffered checkpoint write reach the StorageManager."""
    for _ in range(ticks):
        bpu.sim_tick()


def row_of(bpu, resp):
    return bpu.hist_get_by_index(resp.bpu_predict_bb_idx)


def adr0042_resolved(bpu, anchor_row, actual_taken):
    """ADR-0042 rule 2, applied to the corrective squash's anchor.

    The resolved post-squash GHR for the anchor is the value the register
    holds after the branch's event: for a BTB-hit CONDITIONAL branch that is
    the anchor's own checkpoint GHR advanced by its ACTUAL direction,
    `(R << 1) | actual`.  This is exactly what `_do_squash` computes as
    `_vfx_res` and what the FIXC hand-off carries to the next prediction.
    """
    R = int(bpu.cpred_chkpt_ghr(0, anchor_row["condBbIdx"]))
    return (R << 1) | (1 if actual_taken else 0)


def assert_own_row_carries(bpu, resp, expected_payload, tag, note=""):
    """Assert the response's row is its OWN row and its checkpoint carries
    `expected_payload` once the buffered checkpoint write has committed."""
    assert resp.bpu_predict_resp_valid, f"{tag}: prediction was rejected"
    row = row_of(bpu, resp)
    assert row is not None and row.get("valid", False), (
        f"{tag}: no valid hist row for bb_idx={resp.bpu_predict_bb_idx}"
    )
    # Invariant 1 -- new BB, new row, own checkpoint.
    assert row["condOwnAlloc"] is True, (
        f"{tag}: row {resp.bpu_predict_bb_idx} does not own its cond "
        f"checkpoint (condOwnAlloc={row['condOwnAlloc']})"
    )
    assert row["condBbIdx"] >= 0, (
        f"{tag}: own row has no cond checkpoint (condBbIdx="
        f"{row['condBbIdx']})"
    )
    # Invariant 2 -- the checkpoint carries the RESOLVED post-squash GHR the
    # hand-off was armed with, not the value the anchor row inherited.
    drain(bpu, 2)  # the payload write is buffered; let the SM commit it
    payload = bpu.cpred_chkpt_ghr(0, row["condBbIdx"])
    assert payload is not None, (
        f"{tag}: checkpoint slot {row['condBbIdx']} is invalid after commit"
    )
    # The predict-site default, for the failure message only: it is what the
    # row would carry WITHOUT the corrective-squash refinement.
    live = int(bpu.cpred_curr_ghr(0))
    default = (live << 1) | (1 if resp.bpu_predict_taken else 0)
    assert int(payload) == expected_payload, (
        f"{tag}: row checkpoint GHR {int(payload)} != the ADR-0042 RESOLVED "
        f"post-squash GHR {expected_payload}{note} "
        f"(predict-site default would be {default}; live_ghr={live}, "
        f"taken={resp.bpu_predict_taken})"
    )
    return row


def test_fixc_new_row_checkpoint_after_corrective_squash():
    """Corrective squash -> next prediction owns a new row whose checkpoint
    is the register's own advanced value (ADR-0042 rule 2), twice, with the
    second cycle acting as the hand-off leak guard."""
    bpu = make_bpu()
    install_btb(bpu, PC_A, TGT_A)
    install_btb(bpu, PC_B, TGT_B)
    install_btb(bpu, PC_C, TGT_C)

    # --- Bootstrap: drive the GHR non-zero through corrective (taken)
    #     squashes on the same branch, exactly like the trained path.
    for i in range(3):
        resp = predict(bpu, PC_A)
        assert resp.bpu_predict_resp_valid, f"bootstrap {i}: predict rejected"
        bpu.sim_tick()  # drain the predict-time alloc buffer before squashing
        correct(bpu, resp.bpu_predict_bb_idx, PC_A, TGT_A, taken=True)
        drain(bpu, 2)

    ghr_boot = int(bpu.cpred_curr_ghr(0))
    assert ghr_boot != 0, (
        "bootstrap did not advance the GHR; the fixture is not exercising "
        "a non-empty history"
    )

    # --- Cycle 1: the pivot branch is predicted, then corrected with the
    #     OPPOSITE (actual=taken) direction.  The corrective arms the FIXC
    #     hand-off with the resolved post-squash GHR.
    pivot = predict(bpu, PC_B)
    assert pivot.bpu_predict_resp_valid, "pivot predict rejected"
    assert pivot.bpu_predict_taken is False, (
        f"pivot expected not-taken from an untrained counter, got taken="
        f"{pivot.bpu_predict_taken}; the test's 'resolved differs from the "
        f"speculative value' premise no longer holds"
    )
    pivot_row = row_of(bpu, pivot)
    drain(bpu, 2)  # let the anchor's own checkpoint payload commit
    resolved_1 = adr0042_resolved(bpu, pivot_row, actual_taken=True)
    bpu.sim_tick()
    correct(bpu, pivot.bpu_predict_bb_idx, PC_B, TGT_B, taken=True)
    drain(bpu, 2)

    # The very next prediction is the one the hand-off was armed for.  Its
    # row must be its OWN row, carrying the RESOLVED post-squash GHR.
    assert_own_row_carries(
        bpu, predict(bpu, PC_C), resolved_1, "cycle1/next-pc"
    )

    # --- Cycle 2: arm and consume again, on a third branch.  If the
    #     hand-off were not consumed-and-cleared (a leak: never cleared, or
    #     consumed twice), THIS prediction's row would carry the previous
    #     cycle's resolved value and fail invariant 2.
    pivot2 = predict(bpu, PC_B)
    assert pivot2.bpu_predict_resp_valid, "cycle2 pivot predict rejected"
    pivot2_row = row_of(bpu, pivot2)
    drain(bpu, 2)
    resolved_2 = adr0042_resolved(bpu, pivot2_row, actual_taken=True)
    bpu.sim_tick()
    correct(bpu, pivot2.bpu_predict_bb_idx, PC_B, TGT_B, taken=True)
    drain(bpu, 2)

    assert_own_row_carries(
        bpu, predict(bpu, PC_A), resolved_2, "cycle2/next-pc"
    )

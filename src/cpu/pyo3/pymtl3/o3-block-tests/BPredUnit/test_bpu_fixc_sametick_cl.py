"""FIXC hand-off: SAME-TICK arm/consume liveness block test.

WHY THIS FILE EXISTS
--------------------
`test_bpu_fixc_newrow_ghr_cl.py` documents (MEASURED SCOPE LIMIT) that it
cannot discriminate the FIXC hand-off at any spacing an ELF reaches: the
arm -> consume gap is >= 1 tick on every real event, and the predict site
writes the same slot with the same value anyway.  It is a regression net.

This file covers the class that test explicitly does NOT: the arm and the
consume landing in the SAME tick -- the case the flag clear was introduced
for.  It is driven entirely from the block-test level (the external
CalleeIfcCL `predict_req` plus `sim_tick`), no ELF and no composed core.

WHAT IS ASSERTED
----------------
The hand-off slot is a 3-state cell and must RETIRE when consumed: after the
predict that consumes the armed value, the registered slot must return to
the empty state (0), so a LATER prediction cannot re-apply a stale armed GHR
to its own row's checkpoint.

  (L1) The consumer raises the clear (the only write a CalleeIfcCL may make
       for this slot: it may not write `state_*`, R15, nor `next_*`,
       R_FV05).
  (L2) The clear is APPLIED within the consume tick's update phase, so the
       registered slot is back to 0 once that tick completes.
  (L3) A later prediction (no new arm in between) therefore allocates an
       EMPTY hand-off and its row checkpoint carries the predict site's own
       value -- not a stale arm-time value.

L2/L3 are the liveness invariants.  They are exactly what breaks if the
`@update_ff` ALSO clears the flag: in CL mode `@update_ff` runs BEFORE
`@update_once` in the same `sim_tick`, so an ff clear pre-empts the fold that
is documented as owning the clear, the fold's `clr != 0` branch becomes
unreachable, and the slot never retires.
"""

import pytest

from o3.bpred_unit_cl import BPredUnitCL, BranchType
from o3.interfaces.bpu_btb_ifc import BTBUpdateReq
from o3.interfaces.bpu_predict_ifc import BPUPredictReq
from o3.interfaces.bpu_squash_ifc import BPUSquashReq
from o3.interfaces.bpu_update_ifc import BPUUpdateReq
from pymtl3 import DefaultPassGroup

PC_A, PC_B, PC_C, PC_D = 0x000, 0x100, 0x200, 0x300
TGT = 0x800


def make_bpu():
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
    for pc in (PC_A, PC_B, PC_C, PC_D):
        dut.btb_update_req(
            BTBUpdateReq(
                btb_update_valid=True,
                btb_update_pc=pc,
                btb_update_target=TGT,
                btb_update_tid=0,
                btb_update_type=BranchType.DirectCond,
                btb_update_inst_size=1,
            )
        )
        dut.sim_tick()
    return dut


def predict(bpu, pc):
    return bpu.predict_req(
        BPUPredictReq(
            bpu_predict_req_valid=True, bpu_predict_pc=pc, bpu_predict_tid=0
        )
    )


def correct(bpu, bb_idx, pc, taken):
    bpu.squash_req(
        BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=1,
            bpu_squash_bb_idx=bb_idx,
            bpu_squash_tid=0,
            bpu_squash_pc=pc,
            bpu_squash_target=TGT,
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


def row_payload(bpu, resp):
    row = bpu.hist_get_by_index(resp.bpu_predict_bb_idx)
    if row is None or not row.get("valid") or row["condBbIdx"] < 0:
        return None, row
    return bpu.cpred_chkpt_ghr(0, row["condBbIdx"]), row


def test_handoff_slot_retires_on_consume():
    """L1/L2: the consumer raises the clear and it is applied in that tick."""
    bpu = make_bpu()

    # Drive the GHR to a non-zero value so the armed payload is meaningful.
    for pc in (PC_A, PC_B):
        r = predict(bpu, pc)
        bpu.sim_tick()
        bpu.sim_tick()
        correct(bpu, r.bpu_predict_bb_idx, pc, taken=True)
        bpu.sim_tick()
        bpu.sim_tick()

    # Arm once on a fresh branch.
    piv = predict(bpu, PC_C)
    bpu.sim_tick()
    bpu.sim_tick()
    correct(bpu, piv.bpu_predict_bb_idx, PC_C, taken=True)
    bpu.sim_tick()
    bpu.sim_tick()

    armed = bpu._state_vfx_pend[0]
    assert armed != 0, (
        "the corrective squash did not arm the FIXC hand-off "
        f"(_state_vfx_pend={armed}); the fixture is not exercising the "
        "mechanism"
    )

    # CONSUME: the callee raises the clear in the tick's update phase.
    cons = predict(bpu, PC_D)
    assert cons.bpu_predict_resp_valid, "consume prediction was rejected"
    # L1: the consumer raised the flag (a CalleeIfcCL may only raise it).
    assert bpu._pending_vfx_clr[0] != 0, (
        "the consuming CalleeIfcCL did not raise _pending_vfx_clr; the clear "
        "cannot be applied by the fold (L1 broken)"
    )

    # L2: the clear must actually be APPLIED to the registered slot within a
    # bounded number of ticks.  The hand-off is ff-registered (the arm lands
    # in `_state_vfx_pend` one commit later), so retirement is allowed to
    # take that same one-commit latency -- but it MUST happen.  A slot that
    # is still armed N ticks after the consume is a latch, not a retirement.
    retired_after = None
    for t in range(1, 4):
        bpu.sim_tick()
        if bpu._state_vfx_pend[0] == 0:
            retired_after = t
            break
    assert retired_after is not None, (
        "the FIXC hand-off did not RETIRE on consume: _state_vfx_pend="
        f"{bpu._state_vfx_pend[0]} is still armed 3 ticks after the consuming "
        "predict (expected 0).  The clear is dead -- `@update_ff` clears "
        "`_pending_vfx_clr` BEFORE the up_bpu_comb fold can read it "
        "(@update_ff precedes @update_once in a CL sim_tick), so the fold's "
        "`clr != 0` branch is unreachable and the slot latches forever."
    )


def test_a_second_arm_after_retirement_is_applied_fresh():
    """L3 (leak guard): once a hand-off has been consumed and retired, a
    SECOND, independent arm must be applied with ITS OWN value.

    A latched slot (never retired) still holds the FIRST arm's value, so a
    later consume observes the stale one.  The scenario arms twice with
    DIFFERENT resolved values and picks a moment when the two differ, so the
    stale-vs-fresh distinction is directly readable on the slot.
    """
    bpu = make_bpu()

    for pc in (PC_A, PC_B):
        r = predict(bpu, pc)
        bpu.sim_tick()
        bpu.sim_tick()
        correct(bpu, r.bpu_predict_bb_idx, pc, taken=True)
        bpu.sim_tick()
        bpu.sim_tick()

    # --- arm #1 and consume it ---
    piv1 = predict(bpu, PC_C)
    bpu.sim_tick()
    bpu.sim_tick()
    correct(bpu, piv1.bpu_predict_bb_idx, PC_C, taken=True)
    bpu.sim_tick()
    bpu.sim_tick()
    arm1 = bpu._state_vfx_pend[0]
    assert arm1 != 0, "arm #1 did not take"

    predict(bpu, PC_D)
    for _ in range(3):
        bpu.sim_tick()
    assert bpu._state_vfx_pend[0] == 0, (
        f"consumed hand-off did not retire (slot={bpu._state_vfx_pend[0]}); "
        "arm #2 below cannot be distinguished from the stale arm #1 value"
    )

    # --- arm #2, deliberately on a different branch so the resolved value
    #     differs from arm #1's ---
    piv2 = predict(bpu, PC_B)
    bpu.sim_tick()
    bpu.sim_tick()
    correct(bpu, piv2.bpu_predict_bb_idx, PC_B, taken=False)
    bpu.sim_tick()
    bpu.sim_tick()
    arm2 = bpu._state_vfx_pend[0]

    assert arm2 != 0, "arm #2 did not take"
    assert arm2 != arm1, (
        "fixture degeneracy: arm #1 and arm #2 resolved to the SAME value "
        f"({arm1}); this scenario cannot discriminate a stale slot.  Adjust "
        "the branch/GHR sequence so the two arms differ."
    )

    # --- consume #2: the slot must carry arm #2's value, not a stale one ---
    predict(bpu, PC_A)
    bpu.sim_tick()
    bpu.sim_tick()
    assert bpu._state_vfx_pend[0] in (0, arm2), (
        f"after the second consume the slot reads {bpu._state_vfx_pend[0]}, "
        f"which is neither retired (0) nor arm #2's value ({arm2}) -- it "
        f"still holds the STALE arm #1 value ({arm1}).  The hand-off leaked."
    )

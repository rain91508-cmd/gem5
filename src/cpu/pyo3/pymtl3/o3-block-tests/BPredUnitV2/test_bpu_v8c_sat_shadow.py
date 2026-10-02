"""ADR-0050 D4 — the per-member saturation snapshot, sampled and censused, suppressing nothing.

Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` §1.6.2 (the
`batch_lookup_req` response row that gained `sat_mask`, and the `train_req` row
that gained `filter_skip`), §2.1 (the two row fields, same writer/slot key as
`ft_bitmap`), §3.8 (the resolve as the only training site).
ADR: 0050 D4 + R4 (strict saturation) + R2 (one bit per member PER TABLE).
Plan: `docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md` §2A.8c.

WHY THIS IS A SHADOW AND WHY THAT IS A TESTABLE THING.
The bit is sampled at predict and read at resolve, and the counter write happens
ANYWAY. Two consequences, both pinned below: the filter's arithmetic is exercised
on the same cell the write touches (so `sat_skip_wrong` can be forced rather than
hoped for), and the census's authority to *describe* a future suppression comes
from the RMW read shadow mode still performs — a suppression shipped before those
numbers existed is 2A.0's S6 mistake, and the plan says so.

The census lives on the TABLE, not on the BPU: only a table can see the cell the
bit was sampled against. The BPU's job is to say "this member was predicted
correctly and the row's bit was set"; the table says whether that was TRUE.

THE `wrong` ARM IS FORCED, NOT WAITED FOR. Measured on the local corpus,
`sat_skip_wrong == 0` everywhere (add 13/32, bge 7/47, lrsc 1007/1029 correct, all
with zero wrong). That is a fact about this traffic, not proof of safety — so the
aliasing case is manufactured here by making the resolve's verdict disagree with
the cell it lands on. A suppression enabled on a census whose negative arm only
ever read zero would be enabled on an instrument that cannot see the hazard.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.gshare_v2_cl import GshareV2CL  # noqa: E402
from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    SLOT_FOLD_MASK,
    CPredBatchLookupReq,
    CPredTrainReqV2,
    sat_in_dir,
)
from pymtl3 import DefaultPassGroup  # noqa: E402

KEY = 0x100
#: The tests use a 16-entry table, so the S21 fold term reduces mod 16 — and
#: the index below is the spec's rule restated, not the DUT's helper echoed,
#: which is the only way a mask-keying mistake can show up as a failure.
_SLOT_FOLD_MOD = SLOT_FOLD_MASK % 16


def v2_index(dut, key, ghr):
    """§1.6.2's index rule, restated here."""
    group = key >> dut._cfg_inst_shift
    if (key >> 1) & 1:
        group ^= _SLOT_FOLD_MOD
    return (group ^ ghr) % dut._cfg_num_counters


def make(ghr_width=8, num_counters=16, inst_shift=2, hist_depth=16):
    dut = GshareV2CL(
        cfg_ghr_width=ghr_width,
        cfg_num_counters=num_counters,
        cfg_inst_shift=inst_shift,
        cfg_num_threads=1,
        cfg_hist_depth=hist_depth,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def load(dut, idx, value):
    """Set one cell in BOTH images.

    `up_process` reloads `_next_*` from `_state_*` at the top of every pass, so a
    cell written only in `_state_*` is fine; writing both is what the existing
    gshare tests do, and it keeps the setup honest about which image the read
    would see mid-pass.
    """
    dut._state_counters[idx] = value
    dut._next_counters[idx] = value


def settle(dut, n=2):
    for _ in range(n):
        dut.sim_tick()


def train(dut, taken, filter_skip=False, key=KEY):
    dut.train_req(
        CPredTrainReqV2(
            key=key, taken=taken, ckpt_idx=0, filter_skip=filter_skip
        )
    )
    settle(dut)


# ---------------------------------------------------------------------------
# The sampling law, as a function and as a port field.
# ---------------------------------------------------------------------------


def test_strict_saturation_is_the_only_reading_that_counts():
    """R4, executable: 3 saturated-taken, 0 saturated-NT, and NOTHING else.

    `2` with a taken prediction is the case the review's first answer wanted to
    include, and it is excluded on purpose: the step 2→3 is what buys the
    hysteresis bit its function, so treating 2 as saturated would park every warm
    branch at 2/1 where one transient anomaly flips its direction — and would make
    the filter mean train-on-mispredict-only, the writer ADR-0048 deleted.
    """
    assert sat_in_dir(3, True) is True
    assert sat_in_dir(0, False) is True
    assert sat_in_dir(2, True) is False, "the MSB-will-not-change reading, refuted"
    assert sat_in_dir(1, False) is False, "the same reading, from the other side"
    assert sat_in_dir(3, False) is False
    assert sat_in_dir(0, True) is False


def test_batch_lookup_reports_saturation_from_the_read_it_already_takes():
    """D4 costs no access: one read, two answers about the same 2-bit word.

    Four cells in four states, and the two masks must disagree exactly where the
    rule says they may: taken-at-3 is in both, taken-at-2 is in `taken_mask` only,
    not-taken-at-0 is in `sat_mask` and not `taken_mask`, not-taken-at-1 is in
    neither. A `sat_mask` that merely mirrored the MSB would pass nothing here.
    """
    g = make()
    keys = []
    want_taken = []
    want_sat = []
    for value, taken_expect in ((3, True), (2, True), (0, False), (1, False)):
        # One key per state, at ghr = 0, so the batch reads four distinct cells.
        k = KEY + 4 * len(keys)
        idx = v2_index(g, k, 0)
        load(g, idx, value)
        keys.append(k)
        want_taken.append(1 if taken_expect else 0)
        want_sat.append(1 if sat_in_dir(value, taken_expect) else 0)
    resp = g.batch_lookup_req(CPredBatchLookupReq(keys=keys, count=4))
    for i in range(4):
        assert ((int(resp.taken_mask) >> i) & 1) == want_taken[i], (
            f"member {i}: taken_mask wrong for counter {i}"
        )
        assert ((int(resp.sat_mask) >> i) & 1) == want_sat[i], (
            f"member {i}: sat_mask must say strictly-saturated-in-that-direction"
        )


# ---------------------------------------------------------------------------
# The shadow census, including the arm no workload produces.
# ---------------------------------------------------------------------------


def test_a_skippable_train_on_a_still_saturated_cell_counts_as_correct():
    """The bit got it right: predicted correctly, cell still saturated.

    This is the traffic D6 exists to remove — and on `rv64ua-p-lrsc` it is 1007 of
    1029 trains, which is why the shadow measurement was worth doing before any
    suppression.
    """
    g = make()
    idx = v2_index(g, KEY, 0)
    load(g, idx, 3)
    train(g, taken=True, filter_skip=True)
    assert g._state_sat_skip_correct == 1
    assert g._state_sat_skip_wrong == 0


def test_the_shadow_still_WRITES_the_counter():
    """Suppression is 2A.8d. Here the bit is READ and the write happens.

    The mirror image of the bug this package would ship if it enabled D6 on the
    same commit: a filter that silently omits writes while nobody has measured the
    wrong-skip rate. If this pin ever passes by failing, the shadow is no longer a
    shadow.
    """
    g = make()
    idx = v2_index(g, KEY, 0)
    load(g, idx, 2)
    train(g, taken=True, filter_skip=True)
    assert g._state_counters[idx] == 3, (
        "a filtered train did not write the counter — shadow mode became a "
        "suppression without anyone deciding that"
    )


def test_a_stale_bit_counts_as_the_wrong_arm_not_as_silence():
    """NON-VACUITY of the safety census: the aliasing case, manufactured.

    The row said "saturated", the cell is not (an older resolve already moved it),
    so a suppression would have LOST a write. `taken=False` against a cell at 2
    makes the verdict disagree with the state directly. Measured on the local
    corpus this arm is 0 everywhere — which is exactly why it must be forced
    somewhere, or D6 would be enabled on an instrument that cannot see the only
    hazard that matters.
    """
    g = make()
    idx = v2_index(g, KEY, 0)
    load(g, idx, 2)
    train(g, taken=False, filter_skip=True)
    assert g._state_sat_skip_wrong == 1
    assert g._state_sat_skip_correct == 0
    assert g._state_counters[idx] == 1, "shadow still writes"


def test_an_unfiltered_train_moves_neither_census():
    """The censuses count FILTER VERDICTS, not trains.

    Without this, `sat_skip_correct` would be a synonym for "trained a warm
    branch" and the ratio that sizes D6 would be meaningless.
    """
    g = make()
    idx = v2_index(g, KEY, 0)
    load(g, idx, 3)
    train(g, taken=True, filter_skip=False)
    assert g._state_sat_skip_correct == 0
    assert g._state_sat_skip_wrong == 0
    assert g._state_counters[idx] == 3


def test_reset_clears_both_censuses_to_their_construct_values():
    """R17 in its runtime form: the reset values are the constructed values."""
    g = make()
    idx = v2_index(g, KEY, 0)
    load(g, idx, 3)
    train(g, taken=True, filter_skip=True)
    assert g._state_sat_skip_correct == 1
    g.sim_reset()
    settle(g)
    assert g._state_sat_skip_correct == 0
    assert g._state_sat_skip_wrong == 0


# ---------------------------------------------------------------------------
# The same law in the second engine: two tables implementing one spec row.
# ---------------------------------------------------------------------------


def test_bimodal_samples_saturation_by_the_same_rule():
    """The contract module owns the rule, so no engine can redefine "saturated".

    Bimodal is the second implementation of §1.6.2 and uses the same 2-bit
    counters; a private reading in either file would mean the filter's meaning
    depends on which predictor is configured, which is not a thing the spec says.
    """
    from o3.bimodal_v2_cl import BimodalV2CL

    b = BimodalV2CL(cfg_num_entries=16, cfg_hist_depth=16)
    b.apply(DefaultPassGroup())
    b.sim_reset()
    keys = [0x100, 0x104]
    load(b, 0, 3)
    load(b, 1, 2)
    resp = b.batch_lookup_req(CPredBatchLookupReq(keys=keys, count=2))
    assert (int(resp.taken_mask) & 0b11) == 0b11, "both predict taken"
    assert (int(resp.sat_mask) & 0b11) == 0b01, "only the 3 is saturated"


# ---------------------------------------------------------------------------
# The composed path: the row holds the snapshot, the exemption is the resolve's.
# ---------------------------------------------------------------------------

from test_bpred_unit_v2_cl import (  # noqa: E402
    ghr_of,
    last2byte_key,
    make_bpu_v2,
)
from test_bpu_v2_btb_install import one_member_bb  # noqa: E402
from test_bpu_v2_resolve_train import cidx, read, resolve_only, seed  # noqa: E402

WBASE = 0x1000
SLOT = 8
PC = WBASE + 2 * SLOT


@pytest.fixture(params=["gshare", "bimodal"])
def bpu(request):
    return make_bpu_v2(
        cpred_type=request.param, ghr_width=8, num_counters=256
    )


def saturate(bpu, pc=PC):
    """Put this branch's counter at 3 in the image the NEXT batch read will use.

    §1.6.2's lookup is a pure read at the LIVE register, so the seed must key on
    `ghr_of(bpu)` — the one value the accept stage will actually consult — and not
    on a row's checkpoint, which does not exist yet.
    """
    key = last2byte_key(pc, 1)
    g0 = ghr_of(bpu)
    seed(bpu, key, g0, 3)
    # Returned with the image it was seeded at: `one_member_bb`'s own predict
    # speculatively pushes the GHR (§3.1), so by the time a resolve runs the live
    # register has moved and re-deriving the index would read a different cell.
    # The resolve trains at the ROW's checkpoint — which is `g0`.
    return key, g0


class TestRowCarriesTheSnapshot:
    def test_the_sat_bit_is_keyed_by_window_slot_not_list_index(self, bpu):
        """The row's mask shares `ft_bitmap`'s key, or the resolve reads a
        different branch's saturation.

        One member, at slot 8. If the mask were keyed by batch POSITION it would
        land on bit 0 — and the resolve, which indexes by `(pc - ft_wbase) >> 1`,
        would then filter on slot 0's bit forever: always false for this branch, so
        the census would read 0 and look like a filter that never fires rather than
        a key that never matches.
        """
        saturate(bpu)
        resp = one_member_bb(bpu, WBASE, 0x9000, rec_offset=SLOT)
        row = bpu.hist_get_by_index(resp.bb_idx)
        assert (int(row["ft_bitmap"]) >> SLOT) & 1, "member not where it was put"
        assert (int(row["sat_l1_bitmap"]) >> SLOT) & 1 == 1, (
            "the saturation snapshot is not keyed by absolute window slot"
        )
        assert (int(row["sat_l1_bitmap"]) & 1) == 0, (
            "bit 0 set means the mask is keyed by batch position"
        )

    def test_a_correct_prediction_on_a_saturated_member_is_censused_skippable(
        self, bpu
    ):
        """End to end: predict saturated → resolve correctly → the table reports
        the write as omittable, and STILL PERFORMS IT.

        This is the composition that makes the ELF measurement (1007 of 1029 on
        `lrsc`) mean what it says: the bit travels from the batch read through the
        row into the train request, and both conjuncts of D4's filter hold.
        """
        key, h0 = saturate(bpu)
        resp = one_member_bb(bpu, WBASE, 0x9000, rec_offset=SLOT)
        before = bpu.cpred._state_sat_skip_correct
        resolve_only(bpu, resp.bb_idx, PC, 0x9000, taken=True)
        assert bpu.cpred._state_sat_skip_correct == before + 1, (
            "a warm, correctly-predicted member did not present as skippable: "
            "the shadow would be measuring nothing"
        )
        assert bpu.cpred._state_sat_skip_wrong == 0
        assert read(bpu, key, h0) == 3, "shadow must not suppress"

    def test_a_mispredict_is_exempt_even_when_the_bit_is_set(self, bpu):
        """D4's exemption is not decorative: a mispredict trains, full stop.

        The counter is at 3 and the row's bit is set, so the ONLY thing between
        this resolve and a skipped write is `not mispredict` — and that conjunct is
        also the source of the predicted direction (a mispredicted branch predicted
        the opposite of what resolved). It is why no `pred_dir` field exists on the
        train request or in the row: the direction is implied, and a second copy of
        it would be a second thing to get wrong.
        """
        key, h0 = saturate(bpu)
        resp = one_member_bb(bpu, WBASE, 0x9000, rec_offset=SLOT)
        row = bpu.hist_get_by_index(resp.bb_idx)
        assert (int(row["sat_l1_bitmap"]) >> SLOT) & 1, "precondition: bit set"
        before = bpu.cpred._state_sat_skip_correct
        # Resolved NOT taken against a strong-taken counter: that is a mispredict.
        resolve_only(
            bpu, resp.bb_idx, PC, 0x9000, taken=False, mispredict=True
        )
        assert bpu.cpred._state_sat_skip_correct == before, (
            "a mispredict was offered to the filter — D4's exemption is not the "
            "only thing deciding skip, and the deleted squash-mode writer is back"
        )
        assert bpu.cpred._state_sat_skip_wrong == 0
        assert read(bpu, key, h0) == 2, (
            "the exempt train must still weaken the counter"
        )

    def test_a_pc_outside_the_rows_window_does_not_borrow_slot_zeros_bit(self, bpu):
        """The residency conjunct has teeth, and this is the clamp it guards.

        `_member_ft_off` returns 0 for a PC whose window is not the row's
        `ft_wbase` — the same hazard that made the residency primitive necessary.
        Slot 0 is saturated here, so a filter that read the bit before checking
        residency would skip a train for a branch the row does not describe.
        """
        saturate(bpu)
        resp = one_member_bb(bpu, WBASE, 0x9000, rec_offset=SLOT)
        row = bpu.hist_get_by_index(resp.bb_idx)
        # Make slot 0 look saturated to any reader that indexes blindly.
        bpu.hist_get_by_index(resp.bb_idx)  # re-read: rows are dicts
        row["sat_l1_bitmap"] = int(row["sat_l1_bitmap"]) | 0b01
        before = bpu.cpred._state_sat_skip_correct
        outside = WBASE + 64  # a different window: align_down(pc,32) != ft_wbase
        key_out = last2byte_key(outside, 1)
        seed(bpu, key_out, ghr_of(bpu), 3)
        resolve_only(bpu, resp.bb_idx, outside, 0x9000, taken=True)
        assert bpu.cpred._state_sat_skip_correct == before, (
            "an out-of-window PC filtered on slot 0's bit — the clamping hazard "
            "the residency test exists to close, now inside the filter"
        )

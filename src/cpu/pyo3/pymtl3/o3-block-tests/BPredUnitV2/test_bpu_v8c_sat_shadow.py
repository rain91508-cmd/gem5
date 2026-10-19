"""ADR-0050 D4 — the per-member saturation snapshot: sampled, keyed, carried.

Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` §1.6.2 (the
`batch_lookup_req` response row that gained `sat_mask`), §2.1 (the row field
`sat_bitmap`, same writer and slot key as `ft_bitmap`), §3.8 (the resolve as the
only training site).
ADR: 0050 D4 + R4 (strict saturation) + the 2026-10-03 amendment that replaced R2's
per-table bit with ONE bit per member for the provider pair.
Plan: `docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md` §2A.8c;
the suppression that consumes all of this is §2A.8d.

WHAT THIS FILE PINS NOW, AND WHAT MOVED. The bit's PRODUCTION is untouched by D6:
which cell counts as saturated (R4, strict — 3 for taken, 0 for not-taken, never 2
or 1), that it costs no access because it is a wider decode of the word the
direction test already reads, that both engines take the rule from the contract
module instead of each keeping a private one, and that the row carries it keyed by
ABSOLUTE WINDOW SLOT with the same writer and lifetime as `ft_bitmap`. What moved
is everything that GRADED the bit against the cell a train was about to modify:
`sat_skip_correct` / `sat_skip_wrong` on the tables and the five tests that drove
them. Grading needed the read-modify-write; D6's entire saving is that the table is
never addressed; the two cannot coexist. The composition those five established is
re-pinned here at the decision site (a saturated member's write withheld, a
mispredict's not, an out-of-window PC not borrowing slot 0's bit), and the
suppression's own semantics — the withheld access, the recovery from a stale bit,
and the merge that makes one bit govern BOTH provider tables — are
`test_bpu_v8d_train_filter.py`.

WHY THE SAMPLING PINS MATTER MORE NOW, NOT LESS. Under D6 the bit is not a
diagnostic, it is the input to a write-suppression decision, so a wrong "saturated"
silently costs a counter step instead of merely printing a census line. That raises
the bar on exactly the three things this file keeps: the strict reading (R4's
refutation of the MSB-only answer), the slot keying, and the residency conjunct that
guards the `ft_off` clamp.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.gshare_v2_cl import GshareV2CL  # noqa: E402
from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    SLOT_FOLD_MASK,
    CPredBatchLookupReq,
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
# Where the shadow's own censuses went.
#
# Five tests lived here (`...counts_as_correct`, `the_shadow_still_WRITES...`,
# `...counts_as_the_wrong_arm...`, `an_unfiltered_train_moves_neither_census`,
# `reset_clears_both_censuses...`) and ADR-0050 D6 deleted their SUBJECT, not just
# their assertions. Each graded the predict-time bit against the cell the train was
# about to modify, and the only way to inspect that cell is the read-modify-write
# the suppression now avoids; a table that is never addressed cannot have an
# opinion about a bit it never saw. They are not deleted silently: the composition
# they established -- bit set + correct prediction => write withheld -- is re-pinned
# at the decision site in `test_bpu_v8d_train_filter.py`, together with the arms
# they had (mispredict exempt, stale bit recoverable).
# ---------------------------------------------------------------------------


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
#: BAC §0.2(1) (ADR-0051): the record's window slot IS its LAST-2-BYTE KEY's slot, so
#: `wbase + 2*slot` is the key the batch read hashes — and the branch's START, which is
#: what a resolve or corrective carries, sits one slot BELOW it for a 4-byte branch.
#: Naming the slot address as `PC` (and then adding a size to get a key) seeds the cell
#: of the slot above and leaves the resolve naming a slot the row never marked.
KEY = WBASE + 2 * SLOT
PC = KEY - 2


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
        land on bit 0 — and the resolve, which indexes by
        `(last2byte_key(pc, size) - ft_wbase) >> 1` (BAC §0.2(1)), would then filter
        on slot 0's bit forever: always false for this branch, so the census would
        read 0 and look like a filter that never fires rather than a key that never
        matches.
        """
        saturate(bpu)
        resp = one_member_bb(bpu, WBASE, 0x9000, rec_offset=SLOT)
        row = bpu.hist_get_by_index(resp.bb_idx)
        assert (int(row["ft_bitmap"]) >> SLOT) & 1, "member not where it was put"
        assert (int(row["sat_bitmap"]) >> SLOT) & 1 == 1, (
            "the saturation snapshot is not keyed by absolute window slot"
        )
        assert (int(row["sat_bitmap"]) & 1) == 0, (
            "bit 0 set means the mask is keyed by batch position"
        )

    def test_a_correct_prediction_on_a_saturated_member_is_suppressed(self, bpu):
        """End to end: predict saturated → resolve correctly → the leg is WITHHELD.

        This is the composition that makes the ELF measurement (1007 of 1030 on
        `rv64ua-p-lrsc`) mean what it says: the bit travels from the batch read
        into the row, the resolve reads it there, and `_train_both_tables` does not
        address the table at all. Before D6 this pin asserted the write happened
        anyway and the table reported the omission as available; now the omission
        IS the behavior, so the observables are the BPU's — the training EVENT is
        still counted, the WRITE is not, and the counter does not move.
        """
        key, h0 = saturate(bpu)
        resp = one_member_bb(bpu, WBASE, 0x9000, rec_offset=SLOT)
        perf0 = bpu.get_perf()
        before = perf0["cpred_train_filtered"]
        writes0 = perf0["cpred_l1_train_writes"]
        resolve_only(bpu, resp.bb_idx, PC, 0x9000, taken=True)
        perf = bpu.get_perf()
        assert perf["cpred_train_filtered"] == before + 1, (
            "a warm, correctly-predicted member did not present as skippable: "
            "the filter never engaged, so the ELF census is measuring nothing"
        )
        assert perf["cpred_l1_train_writes"] == writes0, (
            "the leg was still issued — D6 suppresses the write, not the event, "
            "but the event's write is the whole content of the saving"
        )
        assert read(bpu, key, h0) == 3, (
            "the withheld write changed the cell — it should have been a no-op"
        )

    def test_a_mispredict_is_exempt_even_when_the_bit_is_set(self, bpu):
        """D4's exemption has teeth now, and this is the only thing that gives it
        any: before D6 an exempt and a non-exempt resolve both wrote, so the
        conjunct could not be observed at all.

        The counter is at 3 and the row's bit is set, so the ONLY thing between
        this resolve and a withheld write is `not mispredict` — and that conjunct is
        also the source of the predicted direction (a mispredicted branch predicted
        the opposite of what resolved). It is why no `pred_dir` field exists on the
        train request or in the row: the direction is implied, and a second copy of
        it would be a second thing to get wrong.
        """
        key, h0 = saturate(bpu)
        resp = one_member_bb(bpu, WBASE, 0x9000, rec_offset=SLOT)
        row = bpu.hist_get_by_index(resp.bb_idx)
        assert (int(row["sat_bitmap"]) >> SLOT) & 1, "precondition: bit set"
        perf0 = bpu.get_perf()
        # Resolved NOT taken against a strong-taken counter: that is a mispredict.
        resolve_only(
            bpu, resp.bb_idx, PC, 0x9000, taken=False, mispredict=True
        )
        perf = bpu.get_perf()
        assert perf["cpred_train_filtered"] == perf0["cpred_train_filtered"], (
            "a mispredict was offered to the filter — D4's exemption is not the "
            "only thing deciding skip, and the deleted squash-mode writer is back"
        )
        assert perf["cpred_l1_train_writes"] == perf0["cpred_l1_train_writes"] + 1, (
            "the exempt leg was not issued: the exemption protects a write that "
            "then never happens, which is indistinguishable from suppressing it"
        )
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
        row["sat_bitmap"] = int(row["sat_bitmap"]) | 0b01
        before = bpu.get_perf()["cpred_train_filtered"]
        outside = WBASE + 64  # a different window: align_down(pc,32) != ft_wbase
        key_out = last2byte_key(outside, 1)
        seed(bpu, key_out, ghr_of(bpu), 3)
        resolve_only(bpu, resp.bb_idx, outside, 0x9000, taken=True)
        assert (
            bpu.get_perf()["cpred_train_filtered"] == before
        ), (
            "an out-of-window PC filtered on slot 0's bit — the clamping hazard "
            "the residency test exists to close, now inside the filter"
        )

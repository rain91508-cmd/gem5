"""ADR-0050 D6 — the no-op training write, suppressed at the source.

Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` §1.6.2 (`train_req`, and
the `filter_skip` field D6 deletes), §3.8 (the resolve as the only training site),
§7.1 (`cpred_table_ports`: one batch read + one train write per table per cycle),
§2.1 (`sat_bitmap`, the row's ONE saturation bit as the resolve reads it).
ADR: 0050 D4 (the bit) → D6 (its consequence) + R4 (strict saturation), and the
2026-10-03 amendment that replaced R2's per-table bit with one bit per member for
the provider PAIR.
Plan: `docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md` §2A.8d.

ONE BIT, AND THE DIRECTION IT IS SAMPLED AGAINST. The row's bit is the conjunction
of "L1's cell is already at the target" and "L2's cell is already at the target",
BOTH tested against the direction the row takes — not against each table's own.
That is not a detail: an AND of per-table-direction bits is 1 exactly when the two
tables are saturated in OPPOSITE directions, and a write withheld there is not the
one lost step D4 argues about but a permanent one, because the cell that keeps the
bit set is the cell only that write could move.
`test_opposite_saturation_in_the_two_tables_clears_the_bit` is that case.

WHAT THIS FILE IS FOR. 2A.8c shipped the bit as a shadow: sampled, carried,
censused, ignored. A shadow earns its keep by producing numbers, and it did — 1007
of 1030 training writes on `rv64ua-p-lrsc` omittable, stale-bit arm at zero. This
file is the step that ACTS on that, so its subject is a different claim: not "the
bit was right" but "the access did not happen".

THE DISTINCTION EVERY PIN HERE RETURNS TO. A training EVENT and a training WRITE are
two things, and D6 removes only the second. The resolve still happens, `resolve_train`
still counts it, and any BTB install it carries is unaffected; what disappears is the
request to the counter table. So each pin reads three censuses together — events,
writes, filtered — because a mechanism that suppressed the EVENT instead would look
identical in any one of them alone.

WHY "BEFORE THE BANK IS CLAIMED" IS THE WHOLE DESIGN, AND IS PINNED AS SUCH.
Deciding at the table needs the table's read: a 2-bit counter's RMW read is the only
thing inside the table that can see whether the cell is still saturated, and that
read is the port access §7.1 never counted. A suppression placed after the read saves
a write that was never contended (`IssueWidth_Branch = 1` bounds it at one per cycle)
and so saves nothing — which is why 2A.8c's own grading census cannot survive into
this file, and why the SITE of the decision is tested rather than assumed
(`test_the_table_is_never_addressed_for_a_filtered_leg`).

WHAT THE SUPPRESSION CAN NO LONGER SEE, AND WHERE THAT WENT. With the read gone, a
stale bit is unobservable at runtime: the model withheld a write without being able
to know it was needed. What remains is the argument — a withheld step of hysteresis
cannot change a direction, because direction is the MSB and 2/3 and 0/1 pair up — and
the recovery, which is pinned rather than argued
(`test_a_stale_bit_costs_one_step_and_the_next_train_pays_it_back`).
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from test_bpred_unit_v2_cl import (  # noqa: E402
    ghr_of,
    last2byte_key,
    make_bpu_v2,
    mk_rec,
    predict,
)
from test_bpu_v2_btb_install import one_member_bb  # noqa: E402
from test_bpu_v2_resolve_train import (  # noqa: E402
    STRONG_TAKEN,
    WEAK_TAKEN,
    read,
    resolve_only,
    seed,
)
from test_bpu_v6_cpred_l2 import (  # noqa: E402
    KEY_TERMINAL,
    PC_TERMINAL,
    SLOT_TERMINAL,
    STRONG_NT,
    TGT_TERMINAL,
    WBASE,
    build,
    install_both,
    l1_index,
    l2_index,
    settle,
)
from test_bpu_v8c_sat_shadow import (  # noqa: E402
    PC,
    SLOT,
    saturate,
)


def perf(b):
    """The three censuses a training leg can end in, plus the EVENT counter.

    `_state_resolve_train` is read off the BPU rather than out of `get_perf()`
    because it never joined that dictionary — and the identity this file's last pin
    checks needs it, since "every event lands in exactly one outcome" is only
    meaningful against the event count.
    """
    d = b.get_perf()
    d["resolve_train"] = b._state_resolve_train
    return d


@pytest.fixture(params=["gshare", "bimodal"])
def cold(request):
    """An L2-DARK BPU at the shadow file's geometry: one counter table.

    Parametrized over both engines for the same reason 2A.8c pins the sampling law
    in both: the filter lives in the BPU, so the two tables must reach the same
    verdict from their own bits.
    """
    return make_bpu_v2(cpred_type=request.param, ghr_width=8, num_counters=256)


@pytest.fixture
def armed():
    """A cPred-L2-armed BPU at the v6 geometry, so BOTH filter bits exist.

    Without L2 there is one saturation snapshot and the pair question cannot be
    asked at all — which is exactly why the two skew censuses are pinned here and
    not in the `cold` group.
    """
    return build()


# ---------------------------------------------------------------------------
# The withheld access.
# ---------------------------------------------------------------------------


def test_a_filtered_leg_writes_nothing_and_claims_no_port(cold):
    """The write is withheld, the event still happens, the port is untouched.

    Three censuses read together for the reason in the header: the event moved, the
    write did not, and the omission is accounted for. A filter that ate the EVENT
    would fail the first assertion; a filter that merely hid a census would fail
    the second and the cell would settle it either way.
    """
    b = cold
    key, h0 = saturate(b)
    resp = one_member_bb(b, WBASE, 0x9000, rec_offset=SLOT)
    p0 = perf(b)
    resolve_only(b, resp.bb_idx, PC, 0x9000, taken=True)
    p1 = perf(b)
    assert p1["resolve_train"] == p0["resolve_train"] + 1, (
        "the training EVENT disappeared with the write — D6 suppresses a counter "
        "update, not a resolve"
    )
    assert p1["cpred_train_filtered"] == p0["cpred_train_filtered"] + 1
    assert (
        p1["cpred_l1_train_writes"] == p0["cpred_l1_train_writes"]
    ), "the leg was issued anyway, so the filter is a census and not a saving"
    assert (
        read(b, key, h0) == STRONG_TAKEN
    ), "the withheld write would have changed the cell — it must be a no-op"


def test_the_table_is_never_addressed_for_a_filtered_leg(cold):
    """The decision site, proven by watching the table's own guard.

    `cpred_train_req.rdy()` is the first thing the issue path touches and the only
    thing in the leg that costs the table anything: a table-side filter would still
    make this call and still spend the §7.1 read port. No counter value can tell the
    two placements apart, which is why the pin is on the call.
    """
    b = cold
    saturate(b)
    resp = one_member_bb(b, WBASE, 0x9000, rec_offset=SLOT)
    seen = []
    real_rdy = b.cpred_train_req.rdy

    def spy():
        seen.append(1)
        return real_rdy()

    b.cpred_train_req.rdy = spy
    try:
        # Filtered: bit set, prediction correct.
        resolve_only(b, resp.bb_idx, PC, 0x9000, taken=True)
        assert seen == [], (
            "the table's port was consulted for a leg the filter rejects — the "
            "decision is not at the source, so nothing is saved"
        )
        # Exempt: a mispredict must reach the port, or the exemption is decorative.
        resolve_only(b, resp.bb_idx, PC, 0x9000, taken=False, mispredict=True)
    finally:
        b.cpred_train_req.rdy = real_rdy
    assert seen, "the exempt leg never reached the port either"


def test_an_unsaturated_cell_in_the_predicted_direction_still_trains(cold):
    """The filter's negative arm: WEAK_TAKEN is not saturated (R4), so nothing is
    withheld. Without this the suppression could be "never write" and still pass.
    """
    b = cold
    key = last2byte_key(PC, 1)
    g0 = ghr_of(b)
    from test_bpu_v2_resolve_train import seed

    seed(b, key, g0, 2)
    resp = one_member_bb(b, WBASE, 0x9000, rec_offset=SLOT)
    p0 = perf(b)
    resolve_only(b, resp.bb_idx, PC, 0x9000, taken=True)
    p1 = perf(b)
    assert (
        p1["cpred_train_filtered"] == p0["cpred_train_filtered"]
    ), "a 2 was read as saturated-in-direction: that is the MSB reading R4 refuted"
    assert p1["cpred_l1_train_writes"] == p0["cpred_l1_train_writes"] + 1
    assert read(b, key, g0) == STRONG_TAKEN


# ---------------------------------------------------------------------------
# The stale bit: what it costs now, and how it pays it back.
# ---------------------------------------------------------------------------


def _rewind_history(b, image):
    """Put the cPred-L1 live register back at `image`, in both views.

    `up_process` re-seeds `_next_ghr` from `_state_ghr` every cycle, so the
    `_state_ghr` write alone is enough; the `_next_ghr` write makes the helper's
    effect visible inside the same tick a caller is standing in.
    """
    b.cpred._state_ghr[0] = image
    b.cpred._next_ghr[0] = image


def test_a_stale_bit_costs_one_step_and_the_next_train_pays_it_back(cold):
    """The case 2A.8c's deleted `sat_skip_wrong` census used to report.

    Constructed deliberately, because no legal sequence stale-grades a cold cell:
    the row's bit is sampled at predict, and the only writer that can de-saturate
    the cell before this branch's own resolve is ANOTHER resolve's train — which is
    a mispredict train by definition, since 3→2 and 0→1 are the only de-saturating
    steps. So: saturate, predict (bit set), resolve a mispredict (exempt, writes,
    3→2), then resolve the same row correctly — filtered against a cell that is no
    longer saturated, and the cell stays 2.

    The consequence is bounded and that is D4's asymmetry: 2 and 3 share a
    direction, so no prediction changes and no cycle changes; the loss is one step
    of hysteresis. It is also self-recovering, which is asserted rather than
    argued: the next predict samples the CURRENT cell, so its bit is clear and its
    train goes through.

    "The next predict" has to mean the next predict of the SAME CELL, and for gshare
    that is not free: the two resolves above each pushed a bit into the live history,
    so a literal re-predict of the same PC folds a DIFFERENT history into the index
    and reads an untouched cell — which for a 2-bit table means 0, i.e. a branch that
    predicts not-taken and is saturated in that direction, so the bit comes back SET
    and the step is withheld again. Rewinding the register to `h0` is not a harness
    trick to dodge that: `h0` is the image the row's own checkpoint holds, so "this
    branch, again, under the history it was trained at" is the loop-carried case the
    recovery argument is actually about. A branch whose history never recurs has no
    such next train to make the claim about, and bimodal passes without the rewind
    precisely because its index is history-free.
    """
    b = cold
    key, h0 = saturate(b)
    resp = one_member_bb(b, WBASE, 0x9000, rec_offset=SLOT)

    # 1. an exempt resolve de-saturates the cell the row described.
    resolve_only(b, resp.bb_idx, PC, 0x9000, taken=False, mispredict=True)
    assert (
        read(b, key, h0) == 2
    ), "precondition: the intervening train moved 3->2"
    row = b.hist_get_by_index(resp.bb_idx)
    assert (
        int(row["sat_bitmap"]) >> SLOT
    ) & 1, (
        "the row's bit must still say saturated for this to be the stale case"
    )

    # 2. a correct resolve on the SAME row is filtered against that stale bit.
    p0 = perf(b)
    resolve_only(b, resp.bb_idx, PC, 0x9000, taken=True)
    assert perf(b)["cpred_train_filtered"] == (p0["cpred_train_filtered"] + 1)
    assert (
        read(b, key, h0) == 2
    ), "the stale bit was corrected anyway, so this is not the case under test"

    # 3. recovery, via a fresh predict that samples 2 and therefore does not skip.
    _rewind_history(b, h0)
    resp2 = one_member_bb(b, WBASE, 0x9000, rec_offset=SLOT)
    row2 = b.hist_get_by_index(resp2.bb_idx)
    assert (
        int(row2["sat_bitmap"]) >> SLOT
    ) & 1 == 0, (
        "a cell of 2 must not present as saturated in the taken direction (R4)"
    )
    p1 = perf(b)
    resolve_only(b, resp2.bb_idx, PC, 0x9000, taken=True)
    assert perf(b)["cpred_l1_train_writes"] == p1["cpred_l1_train_writes"] + 1
    assert (
        read(b, key, h0) == STRONG_TAKEN
    ), "the withheld step was not paid back by the next train"


# ---------------------------------------------------------------------------
# The pair: two tables, and now two different reasons to reach only one of them.
# ---------------------------------------------------------------------------


def _warm_row(b, l1_value=None, l2_value=None):
    """Resident member in both arrays, cells warmed BEFORE the predicting FT.

    The order is the point: both saturation bits are sampled from whatever the
    tables hold when the batch reads them, so a cell warmed after the predict would
    be described by a bit that never saw it — the same trap 2A.8c's shadow let the
    tests fall into and D6 turned into a behavior.
    """
    # Two ticks before anything reads the arrays: the L2 vetting loop iterates the
    # MEMBERS THE L2 BTB ARRAY RETURNS, so an install that has not committed leaves
    # the L2 term at 0 through `_vet_l2_members`'s `l2w.count == 0` early-out -- a
    # cold-array result that is indistinguishable, in the merged bit, from an
    # unwarmed cell.  `extra=1` is `settle`'s idiom for this (the v6 warm fixture
    # uses the same depth).
    # ADR-0051: the array is keyed by the record's slot address, so arming THIS
    # window's member takes `KEY_TERMINAL`; `PC_TERMINAL` is the branch's START and is
    # what the resolve below names. Passing the start to `install_both` would park the
    # record one slot below the `mk_rec(SLOT_TERMINAL)` payload and the §3.9 compare
    # would veto the row this fixture exists to build.
    install_both(b, KEY_TERMINAL, TGT_TERMINAL)
    settle(b, extra=1)
    key = last2byte_key(PC_TERMINAL, 1)
    g0 = ghr_of(b)
    if l1_value is not None:
        seed(b, key, g0, l1_value)
    if l2_value is not None:
        # `seed` above keys the L1 table's unbanked rule; L2's index is banked
        # (§1.6.2 + S21b), so its cell is written through the v6 helper that
        # recomputes THAT rule -- seeding by the wrong one would warm a cell the
        # L2 read never consults, and the pin would pass on a cold table.
        i = l2_index(key, g0)
        b.cpred_l2._state_counters[i] = l2_value
        b.cpred_l2._next_counters[i] = l2_value
    predict(
        b,
        WBASE + 2 * SLOT_TERMINAL,
        [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)],
    )
    settle(b)
    return b._state_cur_bb_idx[0], key, g0


def _bit_of(b, row_idx):
    row = b.hist_get_by_index(row_idx)
    return (int(row.get("sat_bitmap", 0)) >> SLOT_TERMINAL) & 1


def test_one_table_unsaturated_clears_the_shared_bit(armed):
    """The merged bit is a CONJUNCTION: a leg that could be skipped alone is not.

    R2 originally asked for one bit per table and the 2026-10-03 ruling replaced it
    with one bit for the pair, on the argument that D6 withholds BOTH tables' writes
    or neither, so the row's bit is a statement about the training EVENT.  The cost
    of that is exactly what this pin measures: L1 sits at 3 and could have been
    skipped, and because L2 sits at 2 the event is not skipped and L1 takes a write
    that is arithmetically a no-op.  A port claim spent on `min(3+1, 3)` is the price
    of one bit instead of two, and it is paid here rather than assumed away.

    Cells 3 and 2, both predicting TAKEN, so the two tables differ ONLY in
    saturation.  Any other pair of values would fold in the direction question that
    `test_opposite_saturation_...` below is the whole point of.
    """
    b = armed
    row_idx, key, g0 = _warm_row(b, l1_value=STRONG_TAKEN, l2_value=WEAK_TAKEN)
    assert _bit_of(b, row_idx) == 0, (
        "the row's bit is not the conjunction of the two tables — one unsaturated "
        "cell did not clear it, so the merge silently became L1's bit alone"
    )
    p0 = perf(b)
    resolve_only(b, row_idx, PC_TERMINAL, target=TGT_TERMINAL, taken=True)
    p1 = perf(b)
    assert p1["cpred_train_filtered"] == p0["cpred_train_filtered"], (
        "a saturated L1 filtered the shared event while L2 still needed its step — "
        "that is the per-table bit wearing the merged one's name"
    )
    assert p1["cpred_l1_train_writes"] == p0["cpred_l1_train_writes"] + 1
    assert p1["cpred_l2_train_writes"] == p0["cpred_l2_train_writes"] + 1
    assert read(b, key, g0) == STRONG_TAKEN, (
        "L1's no-op write was not a no-op — `min(3+1,3)` is the law this pin pays "
        "a port claim for"
    )
    assert b.cpred_l2._state_counters[l2_index(key, g0)] == WEAK_TAKEN + 1, (
        "the unsaturated table's step did not land, so the filter reached it after "
        "all and the merge bought nothing"
    )


def test_the_mirror_pair_is_also_vetoed_before_it_can_be_filtered(armed):
    """The other arm of the fork, and the reason one row is not enough.

    `test_opposite_saturations_do_not_stand_...` covers L1=3 / L2=0: L1 sees a
    terminal, L2 does not, the L2 triple's terminal is `-1`. This is the mirror —
    **L1=0 / L2=3** — where L1's FT is a fall-through and L2 nominates a terminal at
    a slot L1 graded not-taken. It travels a different arm of the same compare
    (`l2_slot != terminal_slot` in the opposite direction), and it is the arm that
    ADDS a terminal, which is the one §1.8's array rows make interesting: an L2
    terminal that is a return or an indirect has no L2 target to offer, so it is
    reported as a shape disagreement and never as a target one.

    Why this arm is what makes the D6 claim a law rather than an accident: the
    filter's bit is only ever consulted for a branch that resolves, and a branch
    that resolves was on the executed path, so it sits at or before its FT's
    terminal. For such a member, "saturated in opposite directions" and "the two
    tables disagree about the direction" are the same statement — `sat_in_dir` is
    `== 3` / `== 0` while the direction is `>= 2` — so in BOTH arms the pair is a
    veto before it is a bit. No opposite-saturation pair can therefore be standing
    in either table when the resolve reads the row.

    The repair runs upward here (L1 takes L2's 3), which is worth stating because
    the direction is not symmetric in effect: a cell installed at 3 makes the next
    prediction of that branch TAKEN, so the converged FT has a terminal the
    vetoed one did not.
    """
    b = armed
    row_idx, key, g0 = _warm_row(b, l1_value=STRONG_NT, l2_value=STRONG_TAKEN)
    p = perf(b)
    assert (
        p["member_disagreements"] >= 1
    ), "the two tables did not disagree, so this is not the mirror case at all"
    assert p["retry_shape"] == 1, p
    assert p["retry_target"] == 0, (
        f"{p} — an L2 terminal L1 did not have was reported as a TARGET "
        "disagreement; §1.8's array rows say this stage owns no target for a "
        "member L1 never nominated"
    )
    assert p["finalize_count"] == 0 and row_idx == -1, (
        f"a fall-through FT whose L2 triple has a terminal wrote a row "
        f"(row_idx={row_idx}); the compare must return above the allocation"
    )
    assert b.finalized_record(0) is None, (
        "the skid emitted the vetoed fall-through — BAC would insert an FT the "
        "L2 stage says has an unexecuted branch in it"
    )
    assert p["retry_fill_cpred"] >= 1, p
    assert read(b, key, g0) == STRONG_TAKEN, (
        f"L1's cell is {read(b, key, g0)} after the repair, not L2's "
        f"{STRONG_TAKEN}: the install went the wrong way, so the pair stands and "
        "the next resolve can filter on it"
    )
    # And the convergence claim, in this arm: the re-issued window now agrees.
    predict(
        b,
        WBASE + 2 * SLOT_TERMINAL,
        [mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL)],
    )
    settle(b)
    p2 = perf(b)
    assert (
        p2["retry_total"] == 1
    ), f"the disagreement returned after the repair: {p2}"
    assert p2["finalize_count"] == 1, p2


def test_both_filter_rows_are_reachable_and_neither_carries_an_opposite_pair(
    armed,
):
    """Non-vacuity for the whole fork, as one measurement.

    The two arms above are easy to write so they pass vacuously (no disagreement
    at all, or a veto that never reaches the row). This pins that the *reachable*
    saturation combinations still produce the filter behavior D6 exists for, and
    that none of them is an opposite pair: L1=3 / L2=3 filters, L1=3 / L2=2 does
    not, and both finalize normally with a row. If this ever fails, the fork pins
    are pinning an unreachable state and the pair claim is about a case the model
    cannot present.
    """
    for l1v, l2v, expect_bit in (
        (STRONG_TAKEN, STRONG_TAKEN, 1),
        (STRONG_TAKEN, WEAK_TAKEN, 0),
    ):
        b = armed
        row_idx, _key, _g0 = _warm_row(b, l1_value=l1v, l2_value=l2v)
        p = perf(b)
        assert p["retry_total"] == 0, (
            f"L1={l1v} L2={l2v} was vetoed ({p}) — both cells predict TAKEN, so "
            "the triples agree and this fixture is supposed to reach a row"
        )
        assert row_idx >= 0, f"L1={l1v} L2={l2v} wrote no row: {p}"
        assert _bit_of(b, row_idx) == expect_bit, (
            f"L1={l1v} L2={l2v} gave bit {_bit_of(b, row_idx)}, expected "
            f"{expect_bit} — the merged conjunction is not what R5 ruled"
        )


def test_opposite_saturations_do_not_stand_because_the_retry_repairs_them(
    armed,
):
    """RESTATED by 2A.6 T7b B2b — and the restatement is the finding, not a dodge.

    This pin used to read the merged `sat_bitmap` bit off a ROW, because T7a's
    compare consumed nothing and an L1-saturated-taken / L2-saturated-not-taken
    pair reached a finalize with the disagreement intact. The pin existed to close a
    latch: an AND of per-table directions makes bit 1 exactly when the two tables
    disagree in OPPOSITE saturation, the write is withheld, so the cell that cannot
    move keeps the bit true forever.

    With §3.9's RETRY live, that state no longer survives long enough to be written
    into a row. MEASURED on this fixture (`_warm_row(l1_value=3, l2_value=0)`):
    `retry_shape 1`, `finalize_count 0`, `alloc_total 0` (so there is no row and no
    bit to read), `member_disagreements 1`, and `retry_fill_cpred 1` — after which
    L1's cell reads 0, equal to L2's. The pair is REPAIRED, and the D6 filter never
    sees it. The latch this pin was written to detect is closed by the repair, which
    is a stronger outcome than clearing the bit: a withheld write used to be the only
    way the two could ever converge.

    What survives for D6 itself: the merged bit is still the conjunction of two terms
    tested against ONE direction, pinned above (both tables taken, only saturation
    differing → bit 0, both writes land) and below (both saturated → bit 1, the event
    filtered). A standing disagreement about a member's direction is still possible
    for a member that is NOT the first taken in either table, because then the shape
    does not change; that case is §3.9's compare's own, and `test_bpu_v6_cpred_l2.py`
    keeps it under `member_disagreements`.
    """
    b = armed
    row_idx, key, g0 = _warm_row(b, l1_value=STRONG_TAKEN, l2_value=STRONG_NT)
    p = perf(b)
    assert p["member_disagreements"] >= 1, (
        "the two tables did not actually disagree about this member, so the pin "
        "is measuring a case that cannot arise — and the retry below would then be "
        "fired by something else entirely"
    )
    assert p["retry_shape"] == 1, p
    assert p["finalize_count"] == 0 and row_idx == -1, (
        f"a row was written for a vetoed window: row_idx={row_idx}, "
        f"{p} — §3.9 puts the compare above the allocation, so this is the "
        "sat-bit question being asked of a row that should not exist"
    )
    assert p["retry_fill_cpred"] >= 1, (
        "the disagreeing pair survived the finalize stage with NOTHING installed: "
        "this is the latch coming back through the other door"
    )
    assert read(b, key, g0) == b.cpred_l2._state_counters[l2_index(key, g0)], (
        "L1's cell was not repaired toward L2's, so the next predict disagrees "
        "again and the retry is a loop rather than a repair"
    )


def test_both_tables_saturated_is_the_one_filtered_case(armed):
    """The saving, in its merged form: one event, one count, neither table
    addressed."""
    b = armed
    row_idx, key, g0 = _warm_row(
        b, l1_value=STRONG_TAKEN, l2_value=STRONG_TAKEN
    )
    assert (
        _bit_of(b, row_idx) == 1
    ), "precondition: both tables saturated in the direction the row takes"
    p0 = perf(b)
    resolve_only(b, row_idx, PC_TERMINAL, target=TGT_TERMINAL, taken=True)
    p1 = perf(b)
    assert (
        p1["cpred_train_filtered"] == p0["cpred_train_filtered"] + 1
    ), "a filter census is counted per leg, so one warm event reads as two saves"
    assert p1["cpred_l1_train_writes"] == p0["cpred_l1_train_writes"]
    assert p1["cpred_l2_train_writes"] == p0["cpred_l2_train_writes"]
    assert p1["cpred_train_pair_skew"] == p0["cpred_train_pair_skew"], (
        "nothing reached one table and not the other, so the only pair word — the "
        "port-reason one — must not move"
    )
    assert (
        read(b, key, g0) == STRONG_TAKEN
        and b.cpred_l2._state_counters[l2_index(key, g0)] == STRONG_TAKEN
    ), "both cells stayed put — that is the whole content of the suppression"


def test_the_one_cycle_configuration_has_no_pair_to_filter(cold):
    """L2 dark: one table, so the conjunction has one term and degenerates to it.

    The mirror of the ruling's `cpred_l2_*` discipline: with one counter array there
    is no second leg to compare, and a census that could move here would be counting
    something other than the pair.
    """
    b = cold
    assert not b._cfg_l2_enable
    key, h0 = saturate(b)
    resp = one_member_bb(b, WBASE, 0x9000, rec_offset=SLOT)
    p0 = perf(b)
    resolve_only(b, resp.bb_idx, PC, 0x9000, taken=True)
    p1 = perf(b)
    assert p1["cpred_train_filtered"] == p0["cpred_train_filtered"] + 1
    assert p1["cpred_train_pair_skew"] == p0["cpred_train_pair_skew"]
    assert read(b, key, h0) == STRONG_TAKEN


# ---------------------------------------------------------------------------
# Census exhaustiveness: the three outcomes have no fourth.
# ---------------------------------------------------------------------------


def test_every_training_event_ends_in_exactly_one_of_three_censuses(cold):
    """writes + filtered + dropped == events, over a run that mixes all three.

    The D5 vocabulary discipline applied to one array: an eligible leg lands or is
    refused and counted, and an ineligible leg is filtered and counted. If any leg
    vanished silently the sum falls short — which is how a suppression gets shipped
    as a hole instead of a saving.
    """
    b = cold
    for i in range(6):
        pc = WBASE + 4 * i
        resp = one_member_bb(b, pc, 0x9000, rec_offset=0)
        resolve_only(b, resp.bb_idx, pc, 0x9000, taken=True)
        resolve_only(b, resp.bb_idx, pc, 0x9000, taken=False, mispredict=True)
    p = perf(b)
    # ADR-0050 D5: the drop leg is now TWO legs, so an event has four outcomes.
    # The law is what makes the split checkable: writes + law_skipped + skid_full
    # + filtered == resolve_train, i.e. every training event ends in exactly one
    # census and none is silently lost.
    assert (
        p["cpred_l1_train_writes"]
        + p["cpred_train_filtered"]
        + p["cpred_l1_train_law_skipped"]
        + p["cpred_l1_train_skid_full"]
        == p["resolve_train"]
    ), (
        f"{p['cpred_l1_train_writes']}w+{p['cpred_train_filtered']}f+"
        f"{p['cpred_l1_train_law_skipped']}law+{p['cpred_l1_train_skid_full']}skid"
        f" != {p['resolve_train']} events: a "
        "training leg reached none of the four outcomes"
    )

"""BPredUnitV2CL — Layers 3-5 (predict_ft / update / squash).

Spec reference: BPredUnit_CL_v2_Block_Spec.md (the primary spec; §-cites below
are that document).
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §6 (L3/L4/L5), D4
(mode routing, NO `trained[]`), D11 (commit mode DEFERRED).

TDD: every test in this file was watched fail first (RED) for the reason quoted
in the L3/L4/L5 report, before the production code satisfying it was written.

Port-surface reconciliation with BAC's `StubBPU` lives in
`test_bpu_v2_surface.py` — that is the L3 headline test and it is separate so a
divergence is reported before any behaviour is believed.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup  # noqa: E402

from o3.bpred_unit_cl import BranchType  # noqa: E402
from o3.interfaces.bpu_btb_ifc_v2 import BTBWindowRecord  # noqa: E402
from o3.interfaces.bpu_predict_ifc_v2 import (  # noqa: E402
    BPUPredictFTReq,
)

FT_SIZE = 32
MIN_INST_SIZE = 2
#: BPU v2 §7 default: the cPred key path's instruction shift (`instShiftAmt`).
INST_SHIFT = 2
#: BPU v2 §7 default `cfg_num_threads`.
N_TID = 1
#: §1.4: squash type is 1 bit — 0 bulk, 1 corrective.
SQUASH_TYPE_BULK = 0
SQUASH_TYPE_CORRECTIVE = 1

#: Always-taken record classes (§2.4): `taken_mask` is forced 1 for these and
#: they push no GHR bit.
ALWAYS_TAKEN = (
    BranchType.DirectUncond,
    BranchType.CallDirect,
    BranchType.Return,
    BranchType.CallIndirect,
    BranchType.IndirectCond,
    BranchType.IndirectUncond,
)


def make_bpu_v2(
    cpred_type="gshare",
    hist_depth=16,
    ghr_width=8,
    num_counters=256,
    inst_shift=INST_SHIFT,
    ras_depth=8,
    ipred=False,
    train_mode="squash",
):
    """Build a BPredUnitV2CL DUT ready for interface calls."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL

    dut = BPredUnitV2CL(
        cfg_cpred_type=cpred_type,
        cfg_hist_depth=hist_depth,
        cfg_ghr_width=ghr_width,
        cfg_num_counters=num_counters,
        cfg_inst_shift=inst_shift,
        cfg_num_threads=N_TID,
        cfg_ras_depth=ras_depth,
        cfg_ipred_enabled=ipred,
        cfg_cpred_train_mode=train_mode,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def mk_rec(offset, target=0, br_type=BranchType.DirectCond, inst_size=1,
           is_call=False, is_return=False, is_indirect=False,
           is_uncond=False):
    """One BTB window record at an ABSOLUTE window slot (§1.2).

    `offset` is the absolute 2B slot, NOT the FT-relative index.
    """
    return BTBWindowRecord(
        valid=True,
        offset=offset,
        target=target,
        br_type=int(br_type),
        is_call=is_call,
        is_return=is_return,
        is_indirect=is_indirect,
        is_uncond=is_uncond,
        inst_size=inst_size,
    )


def ft_req(start_pc, records, tid=0):
    """Build the `predict_ft` request BAC would issue for this FT."""
    wbase = start_pc & ~(FT_SIZE - 1)
    return BPUPredictFTReq(
        valid=True,
        tid=tid,
        start_pc=start_pc,
        window_base=wbase,
        count=len(records),
        records=list(records),
    )


def predict(dut, start_pc, records, tid=0):
    """One `predict_ft` call, exactly as BAC issues it (§1.1)."""
    return dut.predict_ft(ft_req(start_pc, records, tid))


def row_of(dut, bb_idx):
    """The BB row entry at `bb_idx` (the SM's `get_by_index`)."""
    return dut.hist_get_by_index(bb_idx)


def bitmap_of(dut, bb_idx):
    row = row_of(dut, bb_idx)
    assert row is not None, f"no row at bb_idx={bb_idx}"
    return row["ft_bitmap"]


def wbase_of(dut, bb_idx):
    row = row_of(dut, bb_idx)
    assert row is not None, f"no row at bb_idx={bb_idx}"
    return row["ft_wbase"]


def ckpt_ghr_of(dut, bb_idx):
    row = row_of(dut, bb_idx)
    assert row is not None, f"no row at bb_idx={bb_idx}"
    return dut.cpred_chkpt_ghr(0, row["ckpt_idx"])


def ckpt_count(dut):
    return dut.cpred.checkpoint_count(0)


def ghr_of(dut):
    return dut.cpred_curr_ghr(0)


def counters_snapshot(dut):
    return list(dut.cpred._state_counters)


def index_of(dut, key, ghr):
    """The normative v2 counter index (§1.6.2 F-23), recomputed in the test.

    Deliberately NOT `dut._cpred._counter_index`: the test pins the rule the
    spec names — `((key >> cfg_inst_shift) ^ ghr) % cfg_num_entries` — not
    whatever the DUT happens to compute.
    """
    return ((key >> INST_SHIFT) ^ ghr) % dut._cfg_num_counters


def last2byte_key(pc, inst_size):
    """ADR-0018 key (§1.6.2), recomputed in the test."""
    sz = 4 if inst_size else 2
    return (pc + sz - 1) & ~1


def key_at(wbase, offset, inst_size=1):
    """The ADR-0018 key of the record at ABSOLUTE slot `offset` (§1.2: the
    branch pc is DERIVED as `window_base + 2*offset`)."""
    return last2byte_key(wbase + MIN_INST_SIZE * offset, inst_size)


def set_counter(dut, key, ghr, value):
    """Seed one direction counter in BOTH register images.

    Seeding `_state_counters` alone is not enough: the shadow is re-initialised
    from committed state on the next `up_process` and committed back on the
    next `up_gshare`, so a lone state write is overwritten by the value the
    shadow still holds (0) one tick later.  Both images is what "this is the
    counter's value" means for the model, and it is what makes the seed
    survive into the cycle under test.
    """
    idx = index_of(dut, key, ghr)
    dut.cpred._state_counters[idx] = value
    dut.cpred._next_counters[idx] = value


def counters_at(dut, key, ghr):
    """The committed direction counter at (key, ghr) — a READ of state."""
    return dut.cpred._state_counters[index_of(dut, key, ghr)]


# ---------------------------------------------------------------------------
# L3 — predict_ft
# ---------------------------------------------------------------------------


class TestL3EntryAllocation:
    """§3.1 entry (ANB): pool check -> alloc {row + ckpt}, ckpt.ghr = live GHR."""

    def test_anb_set_allocates_a_row_and_a_checkpoint_with_the_live_ghr(self):
        """§3.1 entry / §0 I1: on ANB the entry allocates one hist row AND one
        cPred checkpoint, whose stored image IS the live register read that
        same cycle; `cur_bb_idx` becomes the new row and ANB clears."""
        b = make_bpu_v2(ghr_width=8)
        assert b._state_ANB[0] == 1, "reset seeds ANB (§3.7)"

        # Move the register off zero first so a stale/zero read is visible.
        b.cpred._state_ghr[0] = 0b1011
        b.cpred._next_ghr[0] = 0b1011

        resp = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        assert resp.valid is True
        assert resp.hist_full is False

        # The checkpoint's stored image IS the live register read this cycle
        # (§3.1 entry / I1) -- not 0, not an advanced image.
        assert ckpt_ghr_of(b, resp.bb_idx) == 0b1011, (
            "the checkpoint's image must be the LIVE GHR (H0)"
        )

        # The register effect lands in `up_process`, which runs in this tick's
        # update phase (§4.1 "state applied at this pass's update") and is
        # committed by the NEXT tick's `@update_ff` (CL: ff -> flip -> update).
        b.sim_tick()
        assert b._next_cur_bb_idx[0] == resp.bb_idx, (
            "cur_bb_idx must be updated to the allocated row"
        )
        assert b._next_ANB[0] == 1, (
            "count>0 is an ending FT, so it re-arms ANB for BB_{n+1}"
        )
        b.sim_tick()
        assert b._state_cur_bb_idx[0] == resp.bb_idx, (
            "the allocation did not commit to the register"
        )
        assert b._state_ANB[0] == 1
        # ...and the ANB is CONSUMED by the next entry, i.e. a second BB
        # allocates its own row rather than reusing this one.
        resp2 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        assert resp2.bb_idx != resp.bb_idx, (
            "the second BB did not allocate a fresh row (ANB never took effect)"
        )

    def test_no_anb_means_no_allocation(self):
        """§3.1 entry is ANB-gated: with ANB clear a predict allocates nothing."""
        b = make_bpu_v2()
        # A branch-less FT CONSUMES ANB and re-arms nothing (§3.1 step 6), so
        # a SECOND branch-less FT is the ANB-clear case.
        predict(b, 0x1000, [])
        b.sim_tick()
        rows_after_first = b.hist_count_entries(0)
        ck_after_first = ckpt_count(b)
        predict(b, 0x1004, [])
        b.sim_tick()
        assert b.hist_count_entries(0) == rows_after_first, (
            "an ANB-clear predict allocated a row"
        )
        assert ckpt_count(b) == ck_after_first
        assert b._state_ANB[0] == 0


class TestL3BranchlessFT:
    """§3.1 `count == 0`: returns cur_bb_idx, no bitmap, no ANB arm."""

    def test_count_zero_returns_cur_bb_idx_and_arms_no_anb(self):
        """The note under §3.1: a branch-less FT still returns `cur_bb_idx`
        and sets no ANB (the BB continues); it is never an ending FT."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()

        # BB_{n+1}'s FIRST FT is branch-less: it consumes the ANB the ending FT
        # armed, so it allocates the new BB's row.
        r1 = predict(b, 0x1004, [])
        b.sim_tick()
        assert r1.bb_idx != r0.bb_idx, "the branch-less FT did not allocate"

        # The NEXT branch-less FT is ANB-clear: it duplicates its BB's row.
        resp = predict(b, 0x1008, [])
        assert resp.valid is True
        assert resp.bb_idx == r1.bb_idx, (
            "a branch-less FT duplicates its BB's row idx (BAC §1.1)"
        )
        assert resp.terminal_idx == -1
        assert resp.pred_target == 0
        b.sim_tick()
        assert b._state_ANB[0] == 0, "a branch-less FT must not arm ANB"

    def test_count_zero_leaves_the_previous_bitmap_untouched(self):
        """The branch-less FT writes no `ft_bitmap` (§3.1 step 6 is gated on
        `count > 0`), so the BB's earlier member set survives."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(2), mk_rec(6)])
        b.sim_tick()
        before = bitmap_of(b, r0.bb_idx)
        assert before == (1 << 2) | (1 << 6)
        predict(b, 0x1008, [])
        b.sim_tick()
        assert bitmap_of(b, r0.bb_idx) == before


class TestL3PoolsShortReject:
    """§1.1 `hist_full`: true backpressure, side-effect-free."""

    def test_pools_short_rejects_without_any_side_effect(self):
        """L3.3: `{valid=0, hist_full=1}` with NOTHING allocated, no lookup,
        no push, no RAS/BTB touch — every pool's occupancy AND `_ghr`
        unchanged."""
        b = make_bpu_v2(hist_depth=4, num_counters=256)
        # Fill the hist pool: each ending FT allocates exactly one row.
        for i in range(4):
            resp = predict(b, 0x2000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            assert resp.valid is True, f"FT {i} should still allocate"
            b.sim_tick()
        assert b.hist_count_entries(0) == 4, "the hist pool is now full"
        assert b._state_ANB[0] == 1, "ending FT armed ANB -> next entry allocs"

        ghr_before = ghr_of(b)
        hist_before = b.hist_count_entries(0)
        ck_before = ckpt_count(b)
        free_before = b.hist_free_head()
        counters_before = counters_snapshot(b)

        resp = predict(b, 0x3000, [mk_rec(0, target=0x9000)])
        assert resp.valid is False
        assert resp.hist_full is True

        assert b.hist_count_entries(0) == hist_before, "a row was allocated!"
        assert ckpt_count(b) == ck_before, "a checkpoint was allocated!"
        assert b.hist_free_head() == free_before
        assert ghr_of(b) == ghr_before, "the register moved on a reject!"
        assert counters_snapshot(b) == counters_before
        b.sim_tick()
        assert ghr_of(b) == ghr_before, "no push may land after a reject"


class TestL3TakenMaskAndTerminal:
    """§3.1 steps 2-4: batch lookup, forced-taken classes, terminal select."""

    def test_conditional_members_take_their_counter_opinion(self):
        """§3.1 step 2: `taken_mask[i]` is the counter read at
        `(key_i, H0)` for cond members."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4)]
        keys = [last2byte_key(0x1000 + 2 * r.offset, r.inst_size) for r in recs]
        set_counter(b, keys[1], 0, 3)  # second member: taken
        set_counter(b, keys[0], 0, 0)  # first member: not taken
        resp = predict(b, 0x1000, recs)
        assert resp.taken_mask & 0b01 == 0
        assert (resp.taken_mask >> 1) & 1 == 1

    def test_always_taken_classes_are_forced_taken(self):
        """§3.1 step 2 / §2.4: `taken_mask[i] = 1` for always-taken classes,
        whatever the counters say (they are never looked up)."""
        b = make_bpu_v2(num_counters=256)
        recs = [
            mk_rec(0, target=0x3000, br_type=BranchType.DirectUncond,
                   is_uncond=True),
            mk_rec(4, target=0x4000, br_type=BranchType.Return,
                   is_return=True),
        ]
        resp = predict(b, 0x1000, recs)
        assert resp.taken_mask & 0b01 == 1, "DirectUncond forced taken"
        assert (resp.taken_mask >> 1) & 1 == 1, "Return forced taken"

    def test_terminal_is_the_lowest_taken_record(self):
        """§3.1 step 3: `terminal_idx` = lowest i with `taken_mask[i]`."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4), mk_rec(8)]
        keys = [last2byte_key(0x1000 + 2 * r.offset, r.inst_size) for r in recs]
        set_counter(b, keys[0], 0, 0)
        set_counter(b, keys[1], 0, 3)  # lowest taken
        set_counter(b, keys[2], 0, 3)
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == 1

    def test_no_taken_record_yields_terminal_minus_one_and_zero_target(self):
        """§1.1 / A-3: `terminal_idx = -1` and `pred_target = 0`."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4)]
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == -1
        assert resp.pred_target == 0

    def test_terminal_target_comes_from_the_btb_record(self):
        """§3.1 step 4 target mux: for a plain cond the target is the BTB
        record's slot-resolved target."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4, target=0xABCD0)]
        keys = [last2byte_key(0x1000 + 2 * r.offset, r.inst_size) for r in recs]
        set_counter(b, keys[1], 0, 3)
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == 1
        assert resp.pred_target == 0xABCD0

    def test_only_records_up_to_the_terminal_push_history(self):
        """§3.1 step 5: pushes are issued for `records[0..terminal]` — a
        record after the terminal is dead (its FT is truncated)."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        recs = [mk_rec(0), mk_rec(4), mk_rec(8)]
        keys = [last2byte_key(0x1000 + 2 * r.offset, r.inst_size) for r in recs]
        set_counter(b, keys[1], 0, 3)  # terminal at index 1
        set_counter(b, keys[2], 0, 3)  # after the terminal: must NOT push
        predict(b, 0x1000, recs)
        b.sim_tick()   # up_process drains the pushes into _next_ghr
        b.sim_tick()   # up_gshare commits _next_ghr -> _state_ghr
        # pushes: member 0 (0) then terminal 1 (1) => ghr = 0b01
        assert b.cpred._state_ghr[0] == 0b01, (
            "pushes did not land, or a post-terminal record pushed"
        )


class TestL3Bitmap:
    """§3.1 step 6 / §2.1: the row-resident member bitmap (R7/R11)."""

    def test_bitmap_sets_exactly_the_member_offsets(self):
        """The bitmap is indexed ABSOLUTELY and FULL-VECTOR written: bit i is
        set iff some record has `offset == i`."""
        b = make_bpu_v2()
        # Deliberately non-contiguous, non-zero-based absolute slots.
        recs = [mk_rec(3), mk_rec(7), mk_rec(11)]
        resp = predict(b, 0x1000, recs)
        assert bitmap_of(b, resp.bb_idx) == (1 << 3) | (1 << 7) | (1 << 11)
        assert wbase_of(b, resp.bb_idx) == 0x1000

    def test_bitmap_is_not_the_ft_relative_index(self):
        """A transpose (using the FT-relative index `i` instead of the
        absolute `offset`) must be caught: records start at slot 5."""
        b = make_bpu_v2()
        recs = [mk_rec(5), mk_rec(9)]
        resp = predict(b, 0x1000, recs)
        got = bitmap_of(b, resp.bb_idx)
        assert got == (1 << 5) | (1 << 9)
        assert got != 0b11, "the bitmap used FT-relative indices (transposed)"

    def test_a_second_ending_ft_in_the_same_window_overwrites_not_merges(self):
        """§3.1 step 6: FULL-VECTOR OVERWRITE, never an OR-merge — a second
        ending FT must not OR-in a sibling's bits."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0), mk_rec(6)])
        b.sim_tick()
        assert bitmap_of(b, r0.bb_idx) == (1 << 0) | (1 << 6)

        # BB_{n+1} starts at its own first FT; predict the SAME window again.
        r1 = predict(b, 0x1000, [mk_rec(2)])
        b.sim_tick()
        assert bitmap_of(b, r1.bb_idx) == (1 << 2), (
            "an OR-merge would have left bits 0 and 6 set here"
        )

    def test_bb_n_plus_1_allocation_does_not_disturb_bb_n_row(self):
        """L3.7 / I-E: BB_{n+1}'s alloc writes a FRESH entry, so BB_n's
        `ft_wbase`/`ft_bitmap` are untouched (row reuse is safe because alloc
        writes the entry)."""
        b = make_bpu_v2()
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(6)])
        b.sim_tick()
        wbase_n = wbase_of(b, r_n.bb_idx)
        bitmap_n = bitmap_of(b, r_n.bb_idx)

        r_n1 = predict(b, 0x2000, [mk_rec(1), mk_rec(9)])
        b.sim_tick()
        assert r_n1.bb_idx != r_n.bb_idx, "a fresh row was not allocated"
        assert wbase_of(b, r_n.bb_idx) == wbase_n
        assert bitmap_of(b, r_n.bb_idx) == bitmap_n, (
            "BB_{n+1}'s bitmap write disturbed BB_n's row"
        )
        assert bitmap_of(b, r_n1.bb_idx) == (1 << 1) | (1 << 9)


class TestL3AnbPolicy:
    """§3.1-6 / §3.2: ANB is armed by an ending FT — including an all-NT set."""

    def test_an_all_not_taken_member_set_arms_anb(self):
        """R1/R8: an all-NT member set still ENDS the BB (at the window edge),
        so it writes the bitmap and arms ANB."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4)]
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == -1, "no member is taken"
        assert bitmap_of(b, resp.bb_idx) == (1 << 0) | (1 << 4)
        b.sim_tick()
        assert b._state_ANB[0] == 1

    def test_only_count_zero_leaves_anb_clear(self):
        """The ANB arm is exactly `count > 0` (§3.1 step 6)."""
        b = make_bpu_v2()
        predict(b, 0x1000, [mk_rec(0)])  # arming ending FT
        b.sim_tick()
        assert b._state_ANB[0] == 1
        predict(b, 0x1004, [])  # branch-less FT consumes ANB, arms nothing
        b.sim_tick()
        assert b._next_ANB[0] == 0, "the branch-less FT armed ANB"
        predict(b, 0x1008, [])
        b.sim_tick()
        assert b._state_ANB[0] == 0


class TestL3IBFormationAssert:
    """D7 / I-B: a member below a taken member's offset is a formation error."""

    def test_a_one_below_the_terminal_is_a_formation_error(self):
        """I-B (a): no member BELOW the terminal pushed 1 — `k_cnt` is the
        bitmap's prefix popcount, so a 1 below the terminal makes the popcount
        disagree with the pushed prefix.  Driven through the named formation
        check, which is the property §2.1 I-B states.

        (The check is UNREACHABLE through §3.1's own step 2/3 — an
        always-taken class is forced taken and so is the terminal itself —
        which is why §6 lists it as a should-never-fire assert rather than a
        tolerant path.)"""
        import pytest

        b = make_bpu_v2()
        cond = int(BranchType.DirectCond)
        classes = [cond, cond]
        with pytest.raises(AssertionError, match="I-B violation"):
            b.check_ib(classes, taken_mask=0b01, terminal_idx=1, count=2)

    def test_a_non_pushing_class_below_the_terminal_is_a_formation_error(self):
        """I-B (b): a member below the terminal must have PUSHED, i.e. be a
        cond.  An always-taken non-cond below the terminal is counted by the
        row bitmap while the GHR never advanced for it, so the prefix popcount
        (and therefore `g'`) is off by one."""
        import pytest

        b = make_bpu_v2()
        cond = int(BranchType.DirectCond)
        uncond = int(BranchType.DirectUncond)
        classes = [uncond, cond]
        with pytest.raises(AssertionError, match="I-B violation"):
            b.check_ib(classes, taken_mask=0b10, terminal_idx=1, count=2)

    def test_a_well_formed_member_set_passes_the_formation_check(self):
        """The check is not vacuous: a leading cond (pushed 0) followed by a
        taken-cond terminal passes."""
        b = make_bpu_v2()
        cond = int(BranchType.DirectCond)
        b.check_ib([cond, cond], taken_mask=0b10, terminal_idx=1, count=2)


class TestL3WriteEntryOrdering:
    """L3.11 / §2.1: same-cycle alloc + write_entry leaves the written value."""

    def test_same_cycle_alloc_and_write_entry_leaves_the_written_row(self):
        """The SM applies allocs before `write_entry`s, so a row allocated and
        given its bitmap in the SAME cycle carries the bitmap — the row's
        `ckpt_idx` from the alloc survives too."""
        b = make_bpu_v2()
        resp = predict(b, 0x1000, [mk_rec(2), mk_rec(8)])
        # Same cycle, before the tick: the row is readable and complete.
        row = row_of(b, resp.bb_idx)
        assert row is not None
        assert row["valid"] is True
        assert row["ft_bitmap"] == (1 << 2) | (1 << 8)
        assert row["ckpt_idx"] >= 0
        assert row["ft_wbase"] == 0x1000
        b.sim_tick()
        row2 = row_of(b, resp.bb_idx)
        assert row2["ft_bitmap"] == (1 << 2) | (1 << 8)
        assert row2["ckpt_idx"] == row["ckpt_idx"]

    def test_the_rows_checkpoint_is_the_one_the_entry_allocated(self):
        """§3.1 entry: the row's `ckpt_idx` names the checkpoint allocated at
        the entry, holding H0 — the row is self-describing for training."""
        b = make_bpu_v2(ghr_width=8)
        b.cpred._state_ghr[0] = 0b11001
        b.cpred._next_ghr[0] = 0b11001
        resp = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        row = row_of(b, resp.bb_idx)
        assert dut_ckpt_ghr(b, row["ckpt_idx"]) == 0b11001


def dut_ckpt_ghr(dut, ckpt_idx):
    return dut.cpred_chkpt_ghr(0, ckpt_idx)

# ---------------------------------------------------------------------------
# L4 — update() (§3.3): commit-time release, and the DEFERRED commit train
# ---------------------------------------------------------------------------


def commit(dut, bb_idx, end_of_bb=False, tid=0, pc=0, inst_size=1,
           train_taken=False):
    """One `update_req` exactly as BAC issues it (§1.3).

    `train_member` is the commit-mode-only field; the v2 landing does not carry
    it, so a plain retire event is `{valid, tid, bb_idx, end_of_bb}`.
    """
    from o3.interfaces.bpu_update_ifc import BPUUpdateReq

    assert dut.update_req.rdy(), "the update slot must be free before a call"
    return dut.update_req(
        BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=bb_idx,
            bpu_update_tid=tid,
            bpu_update_tgt_end=end_of_bb,
        )
    )


def rows(dut):
    return dut.hist_count_entries(0)


class TestL4Release:
    """§3.3 step (REVISED 2026-09-22, plan Fix 1): a commit whose `bb_idx`
    DISAGREES with the hist head releases the head row.  The superseded
    `end_of_bb` gate lives on in `test_a_commit_matching_the_head_does_not_release`
    as the statement of "this commit names the head, which is still live"."""

    def test_a_commit_naming_a_newer_row_releases_the_head_row_and_its_ckpt(self):
        """L4.1 / I4: the release is exactly one hist row plus its cPred
        checkpoint, and the ckpt count drops by exactly one.  The releasing
        event is the commit NAMING THE NEWER ROW (§3.3 REVISED)."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2
        assert ckpt_count(b) == 2
        assert b.hist_head(0) == r0.bb_idx, "r0 is the head"

        # The commit naming the NEWER row r1 proves r0 complete: it releases
        # exactly ONE row (the head r0) plus r0's checkpoint.
        commit(b, r1.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the newer-row commit did not release the head"
        assert ckpt_count(b) == 1, "the head's checkpoint was not released"
        assert b.hist_head(0) == r1.bb_idx, "the head did not advance to r1"
        perf = b.get_perf()
        assert perf["rel_commit"] == 1

    def test_a_commit_matching_the_head_does_not_release(self):
        """§3.3 basis: a commit naming the HEAD row names a row that is still
        live, so there is nothing proven complete and NOTHING is released.
        This is the surviving half of the superseded `ev.bb_idx ==
        hist.head(tid)` gate -- and it is what makes `!=` the rule: the
        equality case is exactly the non-releasing one."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2
        assert b.hist_head(0) == r0.bb_idx

        # r0 == head: names the live head, so no release -- and the `end_of_bb`
        # mark no longer participates either way (plan Fix 1/Fix 6).
        commit(b, r0.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 2, "a head-naming commit released the head"
        assert ckpt_count(b) == 2
        assert b.get_perf()["rel_commit"] == 0
        # ...and the NEWER row's commit still releases exactly the head.
        commit(b, r1.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert ckpt_count(b) == 1

    def test_two_releases_on_one_head_do_not_double_free(self):
        """L4.3 / I4: each row frees EXACTLY once.  After the head advances,
        a repeated commit for the ALREADY-RELEASED row names a row that is NO
        LONGER REACHABLE from the head -- it must not release the NEXT live row
        (which would corrupt the list: free a live row while leaking nothing).
        Assertion A counts the event (`assertion_a_violation`), and
        `row_valid` keeps it off the release path.

        **Row-identity, not slot index (F-57).** The named row is proved gone
        by the LIST-POSITION predicate `not is_reachable(tid, bb_idx)`, not by
        an index comparison -- the pool REUSES slots, so `bb_idx < head` is not
        an age test.  This test binds that distinction: the row named below is
        a REUSED slot (it is live again).
        """
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2

        commit(b, r1.bb_idx, end_of_bb=True)  # releases r0, head -> r1
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert b.hist_head(0) == r1.bb_idx, "the head did not advance to r1"
        # r0 is now unreachable -- the row-identity fact the assertion keys on.
        assert not b.hist_is_reachable(0, r0.bb_idx), (
            "the released row is still reachable from the head"
        )

        # A LATER allocation takes the FREED slot r0 back (the pool reuses
        # indices).  Two allocations carry bb_idx 1 and 2, so a commit naming
        # `r0.bb_idx` afterwards is a commit naming a row that is live AGAIN.
        # This is the F-57 discriminator: an INDEX form (`bb_idx < head`) would
        # read this as "older than the head" and fire; row identity says the
        # named row is the YOUNGEST one on the list, so it names a younger row
        # and must stay quiet.
        r2 = predict(b, 0x3000, [mk_rec(0, target=0x4000)])
        b.sim_tick()
        assert r2.bb_idx == r0.bb_idx, (
            "harness premise: the freed slot was not recycled"
        )
        assert b.hist_is_reachable(0, r0.bb_idx)

        a_before = b.get_perf()["assertion_a_violation"]
        commit(b, r0.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        # The commit names the YOUNGEST live row, so it proves the OLDER head
        # (r1) complete and releases exactly that one row -- the release rule
        # is sound; what must NOT happen is assertion A firing on the name.
        assert rows(b) == 1, (
            "a commit naming the reused (live) row did not release the head"
        )
        assert ckpt_count(b) == 1
        assert b.hist_head(0) == r2.bb_idx, "the head did not advance to r2"
        assert b.get_perf()["assertion_a_violation"] == a_before, (
            "assertion A fired on a row that is LIVE -- an index comparison is "
            "not an age test (F-57)"
        )

        # Now the true stale case: r1's slot is genuinely off the list, so a
        # commit naming it names a row that is GONE -- A's actual trigger.
        a_before2 = b.get_perf()["assertion_a_violation"]
        assert not b.hist_is_reachable(0, r1.bb_idx)
        commit(b, r1.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, (
            "a stale commit double-freed (released the next live row)"
        )
        assert b.get_perf()["assertion_a_violation"] == a_before2 + 1, (
            "the stale commit was not counted as an assertion A violation"
        )

    def test_releasing_a_row_whose_ckpt_was_never_allocated_is_safe(self):
        """§2.4: `rasCkIdx`/`indCkIdx` are `-1` when nothing was allocated, and
        the release must SKIP those (`-1` ckpts skipped) rather than call the
        SM with an invalid index."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        row = row_of(b, r0.bb_idx)
        assert row["rasCkIdx"] == -1, "no call/return terminal => no RAS ckpt"
        assert row["indCkIdx"] == -1, "no indirect terminal => no iPred ckpt"
        commit(b, r1.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert ckpt_count(b) == 1


class TestL4ModeRouting:
    """§3.3 / D4: `cfg_cpred_train_mode` is the SINGLE routing decision."""

    def test_squash_mode_does_not_train_at_commit(self):
        """L4.7: in the default squash mode NO member trains at commit — for
        any member (leading, terminal or mispredicted).  The counter table is
        byte-identical across the commit event."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4, target=0x9000)]
        keys = [last2byte_key(0x1000 + 2 * r.offset, r.inst_size) for r in recs]
        set_counter(b, keys[1], 0, 3)  # terminal taken
        resp = predict(b, 0x1000, recs)
        b.sim_tick()
        before = counters_snapshot(b)
        commit(b, resp.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert counters_snapshot(b) == before, (
            "squash mode trained a counter at commit"
        )

    def test_commit_mode_raises_at_construct(self):
        """L4.4 (D11): commit mode is DEFERRED, so the config raises at
        construct rather than shipping an untested routing arm."""
        import pytest

        from o3.bpred_unit_v2_cl import BPredUnitV2CL
        from pymtl3 import DefaultPassGroup

        # pymtl3 re-runs `construct` at elaboration, so the gate fires there.
        with pytest.raises(ValueError, match="cfg_cpred_train_mode"):
            dut = BPredUnitV2CL(cfg_cpred_train_mode="commit")
            dut.apply(DefaultPassGroup())


class TestL4BitmapResidency:
    """L4.8 — the F-16 regression: the bitmap must be ROW-RESIDENT."""

    def test_a_pre_terminal_member_reads_bb_n_image_after_bb_n1_predicts(self):
        """The reason the bitmap lives in the ROW and not in a BPU register:
        BB_n's pre-terminal members retire AFTER BB_{n+1} has begun predicting,
        and a register would have been overwritten by then.  The row still
        carries BB_n's `ft_wbase`/`ft_bitmap`/`ckpt_idx`, and its stored image
        is BB_n's H0."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        # BB_n: two leading conds, both NT, second one taken-terminal.
        b.cpred._state_ghr[0] = 0b101
        b.cpred._next_ghr[0] = 0b101
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4, target=0x9000)])
        b.sim_tick()
        n_wbase = wbase_of(b, r_n.bb_idx)
        n_bitmap = bitmap_of(b, r_n.bb_idx)
        n_ghr = ckpt_ghr_of(b, r_n.bb_idx)
        assert n_wbase == 0x1000
        assert n_bitmap == (1 << 0) | (1 << 4)
        assert n_ghr == 0b101

        # BB_{n+1} predicts (and advances the live register).
        r_n1 = predict(b, 0x2000, [mk_rec(2), mk_rec(8)])
        b.sim_tick()
        assert r_n1.bb_idx != r_n.bb_idx
        assert ghr_of(b) != n_ghr, "the live register must have moved on"

        # BB_n's pre-terminal member retires NOW, after BB_{n+1} began.
        assert wbase_of(b, r_n.bb_idx) == n_wbase, (
            "BB_n's ft_wbase was overwritten by BB_{n+1}"
        )
        assert bitmap_of(b, r_n.bb_idx) == n_bitmap, (
            "BB_n's ft_bitmap was overwritten by BB_{n+1} (F-16)"
        )
        assert ckpt_ghr_of(b, r_n.bb_idx) == n_ghr, (
            "BB_n's ckpt image must still be BB_n's H0, not the live register"
        )
        # The member IS identified from the row: ft_off = (pc - wbase) >> 1.
        ft_off = (0x1000 - wbase_of(b, r_n.bb_idx)) >> 1
        assert (n_bitmap >> ft_off) & 1 == 1, (
            "the pre-terminal member is not identified by the row bitmap"
        )



class TestAssertionA:
    """**Assertion A (BAC v2 §0.1 req 4; BPU v2 §3.3), ENFORCED** (plan Fix 4).

    ONE counter, read from `get_perf()` so a violation FAILS THE RUN rather
    than living only in a probe:

    * `assertion_a_violation` -- **the LIST-POSITION form, should-never-fire**
      (re-specified 2026-09-22, review §11 F-57; SUPERSEDES the index form):

          violation  <=>  not hist_is_reachable(tid, ev.bb_idx)

      no commit may name a row that is NOT reachable from the hist head, i.e.
      a row that is no longer live.  The `hist` list is in AGE ORDER (head =
      oldest) and `is_reachable` walks it on the same `_next_*` convention the
      release gate uses, so a commit naming a row on the list names a row
      whose age is well-defined.

    **Why NOT the index form.** `bb_idx` is a `StorageManager` free-list SLOT
    and the pool REUSES slots (measured on `rv64ui-p-add`: 82 allocations onto
    3 live indices -- 0 x17, 1 x25, 2 x17).  `ev.bb_idx < hist.head(tid)` is
    therefore a comparison of slot numbers, not of row age; all 27 hits it
    reported on that ELF were index artifacts (`TestL4Release::
    test_two_releases_on_one_head_do_not_double_free` binds the discriminator).

    **DELETED instruments** (review §11 F-58 / F-59; they must NOT come back):

    * `assertion_a_overrelease` -- measured `freed & NOT re-allocated =
      0/2605`: every hit was index-reuse recency.  It measured nothing.
    * `assertion_a_unmarked` -- its mark register `_state_a_mark_bb_idx` was
      never assigned (self-assign only), so its third conjunct was always true
      and it degenerated into an up-transition count on the same broken index
      proxy.

    The end-to-end form of the same claim is
    `Fetch/test_fetch_cl.py::TestAssertionANoBBLeftUnmarked`.
    """

    def test_assertion_a_never_fires_over_a_commit_stream(self):
        """A: 0 violations over a long synthetic stream, and the counter is
        reported by `get_perf()` (not merely kept privately)."""
        b = make_bpu_v2(hist_depth=16)
        for i in range(12):
            b.predict_ft(ft_req(0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)]))
            b.sim_tick()
        perf = b.get_perf()
        assert "assertion_a_violation" in perf, (
            "assertion A is not enforced: the run cannot see its verdict"
        )
        assert perf["assertion_a_violation"] == 0
        # The two deleted instruments must NOT be reported: their absence is
        # part of the fix (F-58/F-59 -- they were dead and pure noise).
        assert "assertion_a_unmarked" not in perf
        assert "assertion_a_overrelease" not in perf

    def test_assertion_a_fires_when_a_commit_names_an_older_row(self):
        """RED-first negative control (NON-VACUITY): a commit naming a row that
        is GONE is EXACTLY the condition the assertion exists to catch -- it
        means the release rule can free a row that is still live.  The
        assertion must be reachable, not vacuous."""
        b = make_bpu_v2(hist_depth=16)
        r0 = b.predict_ft(ft_req(0x4000, [mk_rec(0, target=0x9000)]))
        b.sim_tick()
        r1 = b.predict_ft(ft_req(0x4040, [mk_rec(0, target=0x9000)]))
        b.sim_tick()
        assert r0.bb_idx == 0 and r1.bb_idx == 1
        # r1's commit releases the head r0 and advances the head to 1.
        commit(b, r1.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert b.hist_head(0) == 1, "the head did not advance on the release"
        assert not b.hist_is_reachable(0, r0.bb_idx), (
            "the released row is still reachable -- the control is not a "
            "violation"
        )
        before = b.get_perf()["assertion_a_violation"]
        # A LATE commit for the already-superseded row 0.
        commit(b, r0.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert (
            b.get_perf()["assertion_a_violation"] == before + 1
        ), "assertion A did not fire on a commit naming a row that is gone"

    def test_assertion_a_is_not_an_index_comparison(self):
        """**The F-57 discriminator, as a test.**  A commit naming a RE-USED
        slot is a commit naming a LIVE row: it must stay quiet.  An index form
        (`bb_idx < hist.head(tid)`) fires here; the list-position form does
        not.  Without this test the two forms are indistinguishable on any
        workload whose allocation epoch agrees with its slot order."""
        b = make_bpu_v2(hist_depth=16)
        r0 = predict(b, 0x4000, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        r1 = predict(b, 0x4040, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        commit(b, r1.bb_idx, end_of_bb=True)  # releases r0, head -> r1
        b.sim_tick()
        b.sim_tick()
        assert b.hist_head(0) == r1.bb_idx

        # The pool hands r0's freed slot to the NEXT allocation.
        r2 = predict(b, 0x4080, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        assert r2.bb_idx == r0.bb_idx, (
            "harness premise: the freed slot was not recycled"
        )
        # `r0.bb_idx < hist.head(0)` holds (0 < 1) -- the index form's trigger
        # -- while the named row is on the list and YOUNGER than the head.
        assert r0.bb_idx < b.hist_head(0)
        assert b.hist_is_reachable(0, r0.bb_idx)
        before = b.get_perf()["assertion_a_violation"]
        commit(b, r0.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert b.get_perf()["assertion_a_violation"] == before, (
            "assertion A fired on a LIVE (re-used-slot) row -- it is still an "
            "index comparison, not a row-identity test (F-57)"
        )

class TestL4Accounting:
    """L4.9 / §6: `alloc_total == rel_commit + rel_squash` over a long run."""

    def test_allocation_accounting_balances_over_a_long_sequence(self):
        """The I4 leak assert's accounting: every allocation is released
        exactly once, by a commit or by a squash truncation."""
        b = make_bpu_v2(hist_depth=16)
        live = []
        for i in range(12):
            resp = predict(b, 0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            assert resp.valid is True
            assert b.hist_count_entries(0) <= 16, "the hist pool overflowed"
            live.append(resp.bb_idx)
            b.sim_tick()
            # §3.3 REVISED: the event that releases the head is the commit
            # naming a NEWER row, so the OLDEST live row is released by the
            # NEXT allocation's commit -- keep one row in flight behind.
            if i >= 3:
                commit(b, live[-1], end_of_bb=True)  # names the newer row
                live.pop(0)                          # ...releases live[0]
                b.sim_tick()
                b.sim_tick()
        # Drain: walk the remaining rows, each commit naming the newest.
        while live:
            commit(b, live[-1], end_of_bb=True)
            live.pop(0)
            b.sim_tick()
            b.sim_tick()
        perf = b.get_perf()
        assert perf["alloc_total"] == 12
        # §3.3 REVISED leaves exactly ONE row live: the newest row has no
        # newer row to name it, so nothing in the commit stream can release
        # it.  That is the design ("a commit naming a newer row proves every
        # OLDER row complete"), not a leak -- so the honest I4 invariant
        # carries the live count, and the live count must be exactly 1.
        assert rows(b) == 1, (
            f"the sequence leaked: {rows(b)} rows live, but the REVISED rule "
            f"can only ever leave the newest one outstanding"
        )
        assert ckpt_count(b) == 1, "the live row's checkpoint is not live"
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + rows(b)
        ), (
            f"I4 accounting off: alloc={perf['alloc_total']} "
            f"commit={perf['rel_commit']} squash={perf['rel_squash']} "
            f"live={rows(b)}"
        )
        assert perf["release_accounting_mismatch"] == 0

    def test_the_accounting_counter_notices_a_missing_release(self):
        """The §6 assert is a real gate: with rows still live the two sides do
        NOT balance, so a run that leaked cannot report balance."""
        b = make_bpu_v2()
        predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()   # up_process records this tick's alloc
        b.sim_tick()   # up_commit publishes it to the state counters
        perf = b.get_perf()
        assert perf["alloc_total"] == 1
        assert perf["rel_commit"] == 0
        assert perf["alloc_total"] != perf["rel_commit"] + perf["rel_squash"], (
            "the accounting reported balance while a row is still live"
        )
        # §3.3 REVISED: a commit naming the HEAD (the only live row) releases
        # nothing, so the check stays unbalanced...
        commit(b, b._state_cur_bb_idx[0], end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        perf2 = b.get_perf()
        assert perf2["rel_commit"] == 0, (
            "a head-naming commit released under the REVISED rule"
        )
        # ...and a commit naming a NEWER row does release it, restoring the
        # balance -- so the check is not vacuous.
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        commit(b, r1.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        perf3 = b.get_perf()
        assert perf3["rel_commit"] == 1
        assert perf3["alloc_total"] == (
            perf3["rel_commit"] + perf3["rel_squash"] + rows(b)
        )

# ---------------------------------------------------------------------------
# L5 — squash(type=1): the corrective (§3.4)
# ---------------------------------------------------------------------------


def squash(dut, bb_idx, pc, target, taken, br_type=BranchType.DirectCond,
           inst_size=1, tid=0, squash_type=SQUASH_TYPE_CORRECTIVE,
           is_call=False, is_uncond=False):
    """One `squash_req` exactly as BAC issues it (§1.4).

    NOTE the field names are the FROZEN v1 bundle's
    (`interfaces/bpu_squash_ifc.py`); §1.4 restates the same fields.  `bb_idx`
    is `BPU.cur_bb_idx` for BOTH types (R14).
    """
    from o3.interfaces.bpu_squash_ifc import BPUSquashReq

    assert dut.squash_req.rdy(), "a second squash while one is outstanding"
    return dut.squash_req(
        BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=squash_type,
            bpu_squash_bb_idx=bb_idx,
            bpu_squash_tid=tid,
            bpu_squash_pc=pc,
            bpu_squash_target=target,
            bpu_squash_taken=taken,
            bpu_squash_branch_type=int(br_type),
            bpu_squash_is_call=is_call,
            bpu_squash_is_uncond=is_uncond,
            bpu_squash_inst_size=inst_size,
        )
    )


class TestL5CorrectiveTrain:
    """§3.4-1: train Z at `R.ckpt.ghr` — NEVER the live register."""

    def test_the_corrective_trains_at_the_rows_ckpt_image_not_the_live_ghr(self):
        """L5.1 / the H0 reader rule (§0): by the time Z resolves, the live
        register has advanced past Z's BB, so the training image MUST come from
        the retained row's checkpoint.  The test makes the two images DIFFER so
        a live-register read is caught."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        # BB_n: one leading cond (NT) then a taken terminal -> pushes 0,1.
        set_counter(b, key_at(0x1000, 4), h0, 3)
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4, target=0x9000)])
        b.sim_tick()
        b.sim_tick()
        b.sim_tick()
        live = b.cpred._state_ghr[0]
        assert live == 0b10101, f"BB_n's pushes did not land: {live:#b}"
        assert ckpt_ghr_of(b, r_n.bb_idx) == h0, "the row's H0 must be h0"

        z_pc = 0x1000  # the leading member: ft_off 0, k_cnt = 0
        z_key = last2byte_key(z_pc, 1)
        # The two images must index differently, or the test proves nothing.
        idx_h0 = index_of(b, z_key, h0)
        idx_live = index_of(b, z_key, live)
        # Clear any prior counter opinion so the delta is unambiguous.
        b.cpred._state_counters[idx_h0] = 0
        b.cpred._state_counters[idx_live] = 0
        assert idx_h0 != idx_live, (
            "the test needs the two images to index differently"
        )
        before_h0 = b.cpred._state_counters[idx_h0]
        before_live = b.cpred._state_counters[idx_live]

        squash(b, r_n.bb_idx, z_pc, 0x9000, True)
        b.sim_tick()   # up_process: the train writes _next_counters
        b.sim_tick()   # up_gshare commits _next_counters -> _state_counters
        b.sim_tick()
        after_h0 = b.cpred._state_counters[idx_h0]
        after_live = b.cpred._state_counters[idx_live]
        assert after_h0 == min(before_h0 + 1, 3), (
            "the counter at the ROW's H0 image was not trained (the corrective "
            "read the live register instead)"
        )
        assert after_live == before_live, (
            "the counter at the LIVE image moved: the corrective read the "
            "live register, violating the H0 reader rule"
        )


class TestL5Kcnt:
    """§3.4-2: `k_cnt` DERIVED from the row bitmap (no field anywhere)."""

    def test_k_cnt_is_the_prefix_popcount_of_the_row_bitmap(self):
        """L5.2: Z behind k leading members => `k_cnt == k`, uniform for a
        leading member, an interior BTB-miss branch and the terminal."""
        # (bitmap, ft_off) -> expected k_cnt.  k = popcount(bitmap[0:ft_off]),
        # i.e. the number of MEMBERS whose slot is below Z's slot -- §3.4-2's
        # formula, applied uniformly whether Z is a leading member, an interior
        # BTB-miss branch (one that has no bit of its own) or the terminal.
        cases = [
            (0b0000, 0, 0),                       # Z is the only member
            (0b0001, 1, 1),                       # one leading member
            (0b0011, 2, 2),
            (0b0101, 3, 2),
            (0b0010, 1, 0),                       # the only member is ABOVE Z
            (0b0110, 2, 1),                       # interior BTB-miss: 1 below
            (0b0101, 4, 2),                       # terminal, 2 below
        ]
        b = make_bpu_v2()
        for bmap, ft_off, expect in cases:
            row = {"ft_wbase": 0x1000, "ft_bitmap": bmap}
            assert b.kcnt_of(row, 0x1000 + 2 * ft_off) == expect, (
                f"bitmap={bmap:#06b} ft_off={ft_off}: want k_cnt={expect}"
            )

    def test_g_prime_is_h0_shifted_by_k_plus_one_or_the_taken_bit(self):
        """L5.3 / §3.4-2: `g' = (R.ckpt.ghr << (k_cnt + 1)) | taken`, for
        k in {0, 1, 2, 16} — the literal spec formula, verified as arithmetic."""
        b = make_bpu_v2(ghr_width=20, num_counters=256)
        h0 = 0b1011
        for k in (0, 1, 2, 16):
            for taken in (0, 1):
                # A bitmap with k leading members below Z's slot.
                bmap = (1 << k) - 1
                row = {"ft_wbase": 0x1000, "ft_bitmap": bmap}
                got = b.gprime_of(row, h0, k, taken)
                want = ((h0 << (k + 1)) | taken) & ((1 << 20) - 1)
                assert got == want, (
                    f"k={k} taken={taken}: got {got:#b}, want {want:#b}"
                )

    def test_the_window_guard_forces_k_cnt_to_zero(self):
        """L5.4 / I-D: `align_down(Z.pc) != R.ft_wbase => k_cnt = 0` — the
        branch's BB has no members in its window, so its pushed bits live in
        another row."""
        b = make_bpu_v2()
        row = {"ft_wbase": 0x1000, "ft_bitmap": 0xFFFF}
        # Same window: the popcount applies.
        assert b.kcnt_of(row, 0x1000 + 2 * 3) == 3
        # A DIFFERENT window: the guard forces 0, not 0xFFFF's popcount.
        assert b.kcnt_of(row, 0x1020 + 2 * 3) == 0, (
            "the window guard did not fire (k_cnt = a foreign row's popcount)"
        )

    def test_a_corrective_uses_the_derived_k_cnt_for_g_prime(self):
        """L5.2/L5.3 end-to-end: with k leading members below Z's slot, the
        register AFTER the corrective is `(H0 << (k+1)) | taken` — asserted
        against the spec formula, not the DUT's own helper."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        # A three-member all-NT set: slots 0, 2, 4.  A branch at slot 2 has
        # exactly one member (slot 0) below it.
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(2), mk_rec(4)])
        b.sim_tick()
        b.sim_tick()
        row = row_of(b, r_n.bb_idx)
        assert row["ft_bitmap"] == 0b10101
        assert row["ckpt_idx"] >= 0

        # Z = the member at slot 2.  ONE member (slot 0) is below it, so
        # k_cnt = 1 and the spec formula gives g' = (H0 << 2) | taken.
        assert b.kcnt_of(row, 0x1004) == 1, (
            "the row bitmap did not give k_cnt = 1 for the slot-2 branch"
        )
        # `h0` is 0b101 = 5, so a k_cnt=1 shift with taken=1 is 5<<2|1 = 21.
        want = ((h0 << 2) | 1) & 0xFF
        squash(b, r_n.bb_idx, 0x1004, 0x9000, True)
        b.sim_tick()   # up_process: set_ghr -> _next_ghr; squash_to truncates
        b.sim_tick()   # up_gshare commits _next_ghr -> _state_ghr
        b.sim_tick()
        assert b.cpred._state_ghr[0] == want, (
            f"g' for k_cnt=1 must be (H0 << 2) | taken = {want:#b}; "
            f"got {b.cpred._state_ghr[0]:#b}"
        )
        assert b.get_perf()["k_cnt_nonzero"] == 1, (
            "the k_cnt_nonzero pulse must fire for a folding corrective"
        )


class TestL5TruncationAndAnb:
    """§3.4-3/4/5: `g'` survives the same-pass truncation; ANB re-armed."""

    def test_g_prime_survives_the_same_pass_squash_to(self):
        """L5.5 / F-6 integration: `squash_to` is TRUNCATION-ONLY, so the `g'`
        set by `set_ghr_req` in the same pass is not clobbered by it.  The
        counter-test is the ordering: the register after the cycle is `g'`,
        not the anchor's stored image."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        set_counter(b, key_at(0x1000, 4), h0, 3)
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(2)])
        b.sim_tick()
        b.sim_tick()
        assert ckpt_ghr_of(b, r_n.bb_idx) == h0, (
            "the anchor's stored image is h0, so a restore would give h0"
        )

        # Z = the terminal at slot 2 (k_cnt = 1, taken=0).
        squash(b, r_n.bb_idx, 0x1004, 0x0, False)
        b.sim_tick()
        b.sim_tick()
        want = (h0 << 2) | 0
        assert b.cpred._state_ghr[0] == want, (
            f"g' was clobbered by the same-pass squash_to: got "
            f"{b.cpred._state_ghr[0]:#b}, want {want:#b}"
        )

    def test_the_corrective_re_arms_anb(self):
        """§3.4-4: ANB ← 1 so the next `predict_ft` entry allocates the
        redirected BB's row."""
        b = make_bpu_v2()
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        # Drain the ANB the ending FT armed so "re-armed" is unambiguous.
        predict(b, 0x1004, [])
        b.sim_tick()
        b.sim_tick()
        assert b._state_ANB[0] == 0, "the branch-less FT did not consume ANB"

        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert b._state_ANB[0] == 1, "the corrective did not re-arm ANB"

    def test_younger_rows_and_checkpoints_are_truncated(self):
        """§3.4-5: rows/ckpts strictly younger than the anchor are truncated —
        including a poisoned successor row an ending FT already allocated."""
        b = make_bpu_v2(hist_depth=16)
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        r_n1 = predict(b, 0x2000, [mk_rec(0)])  # the poisoned successor
        b.sim_tick()
        r_n2 = predict(b, 0x3000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 3
        assert ckpt_count(b) == 3

        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, (
            f"the truncation kept {rows(b)} rows; the anchor alone must remain"
        )
        assert dut_head_row_is(b, r_n.bb_idx)
        for _ in range(4):
            b.sim_tick()
        # The truncation of the successor rows is a squash release (counted
        # per squash call, not per row: the SM frees the chain in O(1)).
        perf = b.get_perf()
        assert perf["rel_squash"] >= 1, (
            "the corrective's truncation of the successor rows was not "
            "counted as a release"
        )
        assert perf["alloc_total"] == 3
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + 1
        ), (
            f"only the retained anchor may remain outstanding after the "
            f"squash: alloc={perf['alloc_total']} commit={perf['rel_commit']} "
            f"squash={perf['rel_squash']}"
        )

    def test_the_retained_row_is_the_anchor_and_its_image_is_intact(self):
        """R (the retained row) is NOT released by the corrective: it frees at
        Z's marked retire commit (§3.3 ②).  Its bitmap and H0 therefore survive
        the truncation — that is what makes the pre-Z members trainable
        afterwards at BB_n's image (F-16)."""
        b = make_bpu_v2(ghr_width=8)
        b.cpred._state_ghr[0] = 0b101
        b.cpred._next_ghr[0] = 0b101
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4)])
        b.sim_tick()
        b.sim_tick()
        bitmap_before = bitmap_of(b, r_n.bb_idx)
        wbase_before = wbase_of(b, r_n.bb_idx)
        ghr_before = ckpt_ghr_of(b, r_n.bb_idx)

        squash(b, r_n.bb_idx, 0x1004, 0x0, True)
        for _ in range(4):
            b.sim_tick()
        assert rows(b) == 1, "the corrective released the anchor row"
        assert bitmap_of(b, r_n.bb_idx) == bitmap_before
        assert wbase_of(b, r_n.bb_idx) == wbase_before
        # F-2 FIXED: R's own checkpoint must SURVIVE the corrective.  The
        # anchor holds the H0 the train just read (I1 / the H0 reader rule),
        # and §3.3's marked commit owns R's release (R2's mark (2)).
        #
        # Two defects were fixed together, and both are needed:
        #   1. the BPU never issued `cpred.chkpt.squash_to(R.ckpt)` at §3.4-5,
        #      so strictly-younger checkpoints were NEVER released on the
        #      corrective path (a ckpt-pool leak); it does now.
        #   2. the corrective `train_req` issued `chkpt_release_head`, which
        #      frees the list HEAD -- after that truncation, R itself.  It is
        #      now gated on `not squashed`: the release belongs to the COMMIT
        #      arm, where the row is genuinely retiring.
        assert ckpt_ghr_of(b, r_n.bb_idx) is not None, (
            "R's H0 checkpoint was freed by the corrective: the anchor must "
            "survive until its own marked commit (F-2)"
        )


def dut_ckpt_alive(dut, ckpt_idx):
    return dut.cpred_chkpt_ghr(0, ckpt_idx) is not None


def dut_head_row_is(dut, bb_idx):
    return dut.hist_head(0) == bb_idx


class TestL5ReachabilityAssert:
    """R15 / §2.2: an in-range-but-unreleased anchor FAILS rather than no-ops."""

    def test_an_unreachable_in_range_anchor_asserts(self):
        """L5.8: the BPU asserts `hist.is_reachable` BEFORE `squash_to`, so an
        out-of-list-but-in-range anchor (an already-released row idx) is a
        LOUD failure, not the StorageManager's tolerant no-op.  There is no
        back-compat shim and no silent fallback anywhere in v2."""
        import pytest

        b = make_bpu_v2(hist_depth=16)
        r0 = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        # Release r0 so its slot is in range but no longer in the list.
        # §3.3 REVISED: the releasing event names a NEWER row than the head.
        r1 = predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        commit(b, r1.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the head row r0 was not released"
        assert b.hist_is_reachable(0, r0.bb_idx) is False
        assert b.hist_is_reachable(0, r0.bb_idx) is False, (
            "the fixture needs an in-range-but-unreleased anchor"
        )
        with pytest.raises(AssertionError, match="reachable"):
            squash(b, r0.bb_idx, 0x1000, 0x9000, True)
            b.sim_tick()



class TestL5CkptSquashOnTheCorrective:
    """**§3.4-5 / BAC v2 §0.1 req 1 (plan Fix 5, ruling I4): the corrective
    must CALL `cpred.squash_to_req` for the 1:1 checkpoint chain.**

    The ckpt chain has no squash path of its own -- `chkpt_release_head` is the
    COMMIT arm's op, and the corrective's `train_req` only ever reaches
    `chkpt.squash_to` through the FROZEN cPred implementation's own
    arm-selection (`gshare_v2_cl.py`: `squashed` selects `chkpt_squash_to`).
    §1.6.2 nonetheless defines the port, and v1 drives it explicitly
    (`bpred_unit_cl.py:2071`), so the BPU must issue it at the same point
    `hist_squash_to` frees the younger rows.
    """

    def test_the_corrective_truncates_the_ckpt_chain_to_the_anchor(self):
        """The corrective's effect on the ckpt pool must be a TRUNCATION to
        the anchor, observable as: anchor ckpt alive, younger ckpts gone.
        RED on today's model: the SM-level ckpt count keeps the younger
        checkpoints (the BPU never issues the op)."""
        b = make_bpu_v2(hist_depth=16)
        r_n = predict(b, 0x1000, [mk_rec(0)])
        row = row_of(b, r_n.bb_idx)
        anchor_ckpt = row["ckpt_idx"]
        b.sim_tick()
        predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        predict(b, 0x3000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert ckpt_count(b) == 3

        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert (
            dut_ckpt_alive(b, anchor_ckpt) is True
        ), "the corrective released the ANCHOR's checkpoint"
        assert ckpt_count(b) == 1, (
            f"the younger checkpoints were not truncated: "
            f"{ckpt_count(b)} ckpts live, the anchor alone must remain"
        )

    def test_the_bpu_never_issues_the_squash_port_on_the_corrective(self):
        """**PLAN GAP, recorded not papered over** (plan Fix 5 / I4).

        Measured: the corrective truncation of the 1:1 ckpt chain is performed
        by the FROZEN cPred's own arm selection inside `_train_req_method`
        (`gshare_v2_cl.py`: `if req.squashed: s.chkpt_squash_to(tid,
        req.ckpt_idx)`), reached from the BPU's step-1 `train_req` -- the same
        StorageManager op at the same index.  The §1.6.2 port
        (`s.cpred_squash_to_req`) has ZERO call sites.

        Issuing it as well is a DUPLICATE of that op in the same tick, and the
        chkpt StorageManager accepts one squash per cycle
        (`cfg_max_squashes_per_cycle=1`): the run dies with
        `StorageManager: squash buffer full`.  So applying Fix 5 as written
        requires FIRST removing the frozen cPred's arm-selected
        `chkpt_squash_to` -- a change inside `gshare_v2_cl.py`, outside this
        dispatch's scope.  This test pins the measured state so the gap is
        visible rather than assumed closed."""
        b = make_bpu_v2(hist_depth=16)
        seen = []
        orig = b.cpred_squash_to_req.method.method
        b.cpred_squash_to_req.method.method = lambda req: (
            seen.append(req.ckpt_idx),
            orig(req),
        )[1]
        r_n = predict(b, 0x1000, [mk_rec(0)])
        anchor_ckpt = row_of(b, r_n.bb_idx)["ckpt_idx"]
        b.sim_tick()
        predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert seen == [], (
            "the BPU issued cpred squash_to_req: either Fix 5 landed (then "
            "flip this test and DELETE the frozen cPred's arm-selected "
            "chkpt_squash_to, or the duplicate op overflows the chkpt SM), or "
            "a second issuer appeared"
        )
        # ...and the EFFECT is nonetheless correct (the previous test), so the
        # pool does not leak -- the gap is contractual, not functional.
        assert ckpt_count(b) == 1
        assert dut_ckpt_alive(b, anchor_ckpt) is True

class TestL5Promotion:
    """R2 / §3.4: Z is promoted to its BB's end, so its OWN commit frees R."""

    def test_zs_own_marked_commit_releases_the_row_it_inherited(self):
        """L5.9 / I4: the corrected branch is promoted to be its BB's end, so
        its own marked retire releases the row it inherited — no head-gate
        beyond `bb_idx == head` is needed, and the row is NOT leaked."""
        b = make_bpu_v2()
        set_counter(b, key_at(0x1000, 4), 0, 3)
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4, target=0x9000)])
        b.sim_tick()
        r_n1 = predict(b, 0x2000, [mk_rec(0)])  # a poisoned successor row
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 2

        squash(b, r_n.bb_idx, 0x1000, 0x9000, False)
        b.sim_tick()
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the corrective must NOT release R"
        perf_mid = b.get_perf()
        assert perf_mid["alloc_total"] == 2
        assert perf_mid["rel_squash"] == 1, (
            "the corrective's truncation of the successor row is a release "
            "(the retained anchor R is not)"
        )

        # Z's own retire commit.  Under §3.3 REVISED the release is driven by
        # a commit NAMING A NEWER ROW, and Z's row is the head, so this event
        # names the live head and releases nothing -- the retained anchor R
        # waits for the NEXT BB's commit (or a squash), which is exactly what
        # "R is not released on the corrective" means.  The promotion claim
        # (Z's row is the head after its own commit) still holds.
        head_before = b.hist_head(0)
        commit(b, r_n.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        assert b.hist_head(0) == head_before, (
            "Z's own commit (naming the live head) advanced the head"
        )
        assert b.get_perf()["rel_commit"] == 0
        # The successor commit releases R: the newer row names it.
        r_next = predict(b, 0x3000, [mk_rec(0)])
        b.sim_tick()
        commit(b, r_next.bb_idx, end_of_bb=True)
        b.sim_tick()
        b.sim_tick()
        # R is freed; the row the newer commit itself names stays live (it
        # is now the head and has no newer row yet) -- exactly one row live.
        assert rows(b) == 1, "the newer row's commit did not release R"
        assert b.hist_head(0) == r_next.bb_idx
        assert ckpt_count(b) == 1
        perf = b.get_perf()
        # 3 allocations: R (row n), the poisoned successor (truncated by the
        # corrective), and the successor row this final commit names.
        assert perf["alloc_total"] == 3
        assert perf["rel_commit"] == 1
        assert perf["rel_squash"] == 1
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + rows(b)
        ), (
            f"I4 accounting off: alloc={perf['alloc_total']} "
            f"commit={perf['rel_commit']} squash={perf['rel_squash']} "
            f"live={rows(b)} "
            "(the corrective's truncation of a successor row is itself a "
            "release; R waits for a commit naming a NEWER row)"
        )


class TestL5Backpressure:
    """R9 / §1.4: a squash under `rdy()=False` is RETRIED, never dropped."""

    def test_rdy_is_false_while_a_squash_is_outstanding(self):
        """The one-outstanding rule: the port is not ready again until the
        buffered squash has been processed."""
        b = make_bpu_v2()
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert b.squash_req.rdy() is True
        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        assert b.squash_req.rdy() is False, (
            "the port advertised ready while a squash is outstanding"
        )
        b.sim_tick()
        assert b.squash_req.rdy() is True

    def test_a_second_squash_does_not_displace_the_first(self):
        """L5.10: the oldest squash wins.  A second squash arriving while the
        first is outstanding must not override it — the corrective's register
        write uses its own H0 and cannot be reconstructed later, so dropping
        the older one is a bug, not a policy (§1.4)."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4)])
        b.sim_tick()
        b.sim_tick()

        # The first (older) corrective: Z at slot 0, k=0, taken -> g' = h0<<1|1
        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        # A younger bulk squash for the same tid, same cycle: it must MERGE.
        b.squash_req(
            __import__(
                "o3.interfaces.bpu_squash_ifc", fromlist=["BPUSquashReq"]
            ).BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=SQUASH_TYPE_BULK,
                bpu_squash_bb_idx=0,
                bpu_squash_tid=0,
            )
        )
        b.sim_tick()
        b.sim_tick()
        b.sim_tick()
        assert b.cpred._state_ghr[0] == (h0 << 1) | 1, (
            "the younger bulk squash displaced the older corrective's g'"
        )


class TestL5BulkSquash:
    """§1.4 type 0: truncate + redirect, no corrective train, no GHR write."""

    def test_a_type_zero_squash_truncates_without_training_or_writing_ghr(self):
        """L5.11: a bulk squash truncates strictly younger and writes no
        register and no counter."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        r_n1 = predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 2
        ghr_before = b.cpred._state_ghr[0]
        counters_before = counters_snapshot(b)

        squash(b, r_n.bb_idx, 0x1000, 0x9000, False,
               squash_type=SQUASH_TYPE_BULK)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the bulk squash did not truncate younger rows"
        assert b.cpred._state_ghr[0] == ghr_before, (
            "a type-0 squash wrote the GHR"
        )
        assert counters_snapshot(b) == counters_before, (
            "a type-0 squash trained a counter"
        )
        assert b._state_ANB[0] == 1, (
            "the bulk squash must still re-arm ANB (§3.4-4 applies to both)"
        )

    def test_a_type_zero_squash_never_trains_even_when_taken(self):
        """The corrective train is gated on the TYPE, not on the payload: a
        type-0 request carrying `taken=1` still trains nothing (§3.4-1 applies
        to the corrective only)."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        counters_before = counters_snapshot(b)
        squash(b, r_n.bb_idx, 0x1000, 0x9000, True,
               squash_type=SQUASH_TYPE_BULK)
        b.sim_tick()
        b.sim_tick()
        assert counters_snapshot(b) == counters_before, (
            "a type-0 squash trained a counter (type gate missing)"
        )


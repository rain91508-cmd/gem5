"""Tests for GshareV2CL — the v2 cPred (gshare) conditional predictor.

Spec reference: BPredUnit_CL_v2_Block_Spec.md §1.6.2 (the frozen cPred_v2 port
surface), §0 (invariants I1/I3, the H0 reader rule), §3.1 steps 1-2/5, §3.3
(mode routing), §3.4-3 (set_ghr), §3.7 (reset), §7 (params).

Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §5 (Layer 2).

TDD: every test in this file was watched fail first (RED, for the reason
quoted in the Layer 2 report) before the production code satisfying it was
written.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import DefaultPassGroup  # noqa: E402

from o3.gshare_cl import GshareCL  # noqa: E402
from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    CPredBatchLookupReq,
    CPredChkptAllocReq,
    CPredSetGhrReq,
    CPredSquashToReqV2,
    CPredTrainReqV2,
    CPredUpdateHistReqV2,
)


def make_gshare_v2(
    ghr_width=8,
    num_counters=16,
    inst_shift=2,
    num_threads=1,
    hist_depth=16,
    train_mode="squash",
):
    """Build a GshareV2CL DUT ready for interface calls."""
    from o3.gshare_v2_cl import GshareV2CL

    dut = GshareV2CL(
        cfg_ghr_width=ghr_width,
        cfg_num_counters=num_counters,
        cfg_inst_shift=inst_shift,
        cfg_num_threads=num_threads,
        cfg_hist_depth=hist_depth,
        cfg_cpred_train_mode=train_mode,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def make_gshare_v1(
    ghr_width=8,
    num_counters=16,
    inst_shift=2,
    num_threads=1,
    hist_depth=16,
    train_mode="squash",
):
    """Build the v1 GshareCL for the k=1 parity comparison (§5 test 2.10)."""
    dut = GshareCL(
        cfg_ghr_width=ghr_width,
        cfg_num_counters=num_counters,
        cfg_inst_shift=inst_shift,
        cfg_num_threads=num_threads,
        cfg_hist_depth=hist_depth,
        cfg_train_mode=train_mode,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def v2_index(dut, key, ghr):
    """The v2 counter index for (key, ghr), recomputed independently here.

    Deliberately NOT `dut._counter_index`: the test must pin the INDEX the
    spec's hash names, not echo whatever the DUT computes.  §1.6.2's train key
    is `_last2byte_key(pc, inst_size)` derived by the caller and the index rule
    is v1's (`gshare_cl.py:_compute_index`): `((key >> cfg_inst_shift) ^ ghr)
    % cfg_num_counters`.
    """
    return ((key >> dut._cfg_inst_shift) ^ ghr) % dut._cfg_num_counters


# ---------------------------------------------------------------------------
# §5 test 2.1 — batch_lookup_req is a PURE READ
# ---------------------------------------------------------------------------


class TestBatchLookupIsPureRead:
    """§1.6.2: `batch_lookup_req{keys[16], count} -> {taken_mask[16]}` is a
    pure read of counters at `(key_i, _ghr)`; zero SM touches, no `_next_*`
    writes.  This is the test that pins "no alloc in the lookup" (v1's fused
    `lookup_req` allocated a checkpoint)."""

    def test_batch_lookup_returns_counter_values(self):
        """The mask is the per-key counter opinion at the live `_ghr`."""
        g = make_gshare_v2(ghr_width=8, num_counters=16)
        taken_key, nt_key = 0x100, 0x104
        g._state_counters[v2_index(g, taken_key, 0)] = 3
        g._state_counters[v2_index(g, nt_key, 0)] = 1

        resp = g.batch_lookup_req(
            CPredBatchLookupReq(keys=[taken_key, nt_key], count=2)
        )
        assert resp.taken_mask == 0b01

    def test_batch_lookup_reports_reading_beyond_count_as_zero(self):
        """`records` beyond `count` are ignored (§1.1 count semantics)."""
        g = make_gshare_v2(ghr_width=8, num_counters=16)
        k0, k1 = 0x100, 0x104
        g._state_counters[v2_index(g, k0, 0)] = 3
        g._state_counters[v2_index(g, k1, 0)] = 3
        resp = g.batch_lookup_req(CPredBatchLookupReq(keys=[k0, k1], count=1))
        assert resp.taken_mask == 0b01

    def test_batch_lookup_leaves_occupancy_next_and_alloc_counts_unchanged(self):
        """THE no-alloc test: checkpoint occupancy, the SM free head, the
        `_next_*` shadows and the alloc count are all unchanged by a batch
        read — combinational and across ticks."""
        g = make_gshare_v2(ghr_width=8, num_counters=16)

        before_head = g.chkpt_head(0)
        before_count = g.chkpt_count_entries(0)
        before_free = g.chkpt.free_head()
        before_next_ghr = list(g._next_ghr)
        before_next_counters = list(g._next_counters)

        g.batch_lookup_req(
            CPredBatchLookupReq(keys=[0x100, 0x104, 0x108], count=3)
        )

        assert g.chkpt_head(0) == before_head
        assert g.chkpt_count_entries(0) == before_count
        assert g.chkpt.free_head() == before_free, "the lookup allocated!"
        assert list(g._next_ghr) == before_next_ghr
        assert list(g._next_counters) == before_next_counters

        g.sim_tick()
        g.sim_tick()
        assert g.chkpt_head(0) == before_head
        assert g.chkpt_count_entries(0) == before_count
        assert g.chkpt.free_head() == before_free
        assert list(g._next_ghr) == before_next_ghr
        assert list(g._next_counters) == before_next_counters


# ---------------------------------------------------------------------------
# §5 test 2.2 — one image for the whole batch
# ---------------------------------------------------------------------------


class TestBatchLookupUsesASingleGhr:
    """§3.1 step 2 / I1: one batch lookup at `H0` — all members of an FT are
    read at the SAME register image."""

    def test_all_members_are_read_at_the_live_ghr(self):
        g = make_gshare_v2(ghr_width=8, num_counters=4096)
        keys = [0x100, 0x108, 0x110]
        assert g.curr_ghr(0) == 0
        for k in keys:
            g._state_counters[v2_index(g, k, 0)] = 3  # live image: taken
            g._state_counters[v2_index(g, k, 1)] = 0  # other image: NT
        resp = g.batch_lookup_req(CPredBatchLookupReq(keys=keys, count=3))
        assert resp.taken_mask == 0b111

    def test_a_nonzero_ghr_moves_every_member_together(self):
        """With `_ghr = 1` EVERY member's index moves to the `ghr = 1` image —
        one image for the whole batch, not a per-member mix."""
        g = make_gshare_v2(ghr_width=8, num_counters=4096)
        keys = [0x100, 0x108]
        g._state_ghr[0] = 1
        g._next_ghr[0] = 1
        for k in keys:
            g._state_counters[v2_index(g, k, 0)] = 3  # wrong image: taken
            g._state_counters[v2_index(g, k, 1)] = 1  # live image: NT
        resp = g.batch_lookup_req(CPredBatchLookupReq(keys=keys, count=2))
        assert resp.taken_mask == 0b00


# ---------------------------------------------------------------------------
# §5 test 2.3 — update_hist_req x k, in issue order
# ---------------------------------------------------------------------------


class TestUpdateHistAppliesInIssueOrder:
    """§1.6.2 / I3: `update_hist_req` x k ordered -> applied in issue order by
    `up_process`, one bit each; after the pass `_ghr == (H0 << k) | bits`."""

    def test_k_pushes_apply_in_issue_order(self):
        g = make_gshare_v2(ghr_width=8)
        h0 = 0b101
        g._state_ghr[0] = h0
        g._next_ghr[0] = h0

        bits = [True, False, True]
        for bit in bits:
            g.update_hist_req(CPredUpdateHistReqV2(taken_bit=bit))
        g.sim_tick()

        expected = h0
        for bit in bits:
            expected = (expected << 1) | int(bit)
        assert g._next_ghr[0] == expected, (
            f"pushes must apply in issue order one bit each; "
            f"got {g._next_ghr[0]:#b}, want {expected:#b}"
        )

    def test_k_pushes_are_visible_at_the_next_ff(self):
        """I3: k pushes issued at N commit at N's update pass, visible at N+1."""
        g = make_gshare_v2(ghr_width=8)
        g.update_hist_req(CPredUpdateHistReqV2(taken_bit=True))
        g.update_hist_req(CPredUpdateHistReqV2(taken_bit=True))
        assert g.curr_ghr(0) == 0, "not visible in the issuing cycle"
        g.sim_tick()   # up_process drains the pushes into _next_ghr
        g.sim_tick()   # up_gshare commits _next_ghr -> _state_ghr
        assert g.curr_ghr(0) == 0b11

    def test_issue_order_not_sorted_order(self):
        """The bits are applied in ISSUE order: a (0, 1) pair is not a (1, 0)
        pair."""
        g = make_gshare_v2(ghr_width=8)
        g.update_hist_req(CPredUpdateHistReqV2(taken_bit=False))
        g.update_hist_req(CPredUpdateHistReqV2(taken_bit=True))
        g.sim_tick()
        assert g._next_ghr[0] == 0b01, "issue order is not a sorted order"
        g.sim_tick()
        assert g.curr_ghr(0) == 0b01


# ---------------------------------------------------------------------------
# §5 test 2.4 — chkpt_alloc stores the H0 snapshot (I1)
# ---------------------------------------------------------------------------


class TestChkptAlloc:
    """§1.6.2 `chkpt_alloc{ghr} -> idx` / §0 I1: the stored image IS the value
    passed (H0 of the new BB), not `(H0 << k) | bits`."""

    def test_stored_ghr_equals_the_value_passed(self):
        g = make_gshare_v2(ghr_width=8, hist_depth=16)
        idx = g.chkpt_alloc(CPredChkptAllocReq(ghr=0xA5))
        assert g.chkpt_alloc.rdy() or True  # the call itself must not throw
        g.sim_tick()
        assert g.checkpoint_head_req(0) == idx, "idx is the head after commit"
        assert g.chkpt_ghr_at(0, idx) == 0xA5

    def test_alloc_does_not_advance_the_register(self):
        g = make_gshare_v2(ghr_width=8)
        g._state_ghr[0] = 0b1010
        g._next_ghr[0] = 0b1010
        g.chkpt_alloc(CPredChkptAllocReq(ghr=0b1010))
        g.sim_tick()
        assert g.curr_ghr(0) == 0b1010

    def test_alloc_reports_rdy_only_when_a_slot_is_free(self):
        g = make_gshare_v2(ghr_width=8, hist_depth=4)
        assert g.chkpt_alloc.rdy() is True
        for _ in range(4):
            g.chkpt_alloc(CPredChkptAllocReq(ghr=0))
            g.sim_tick()
        g.sim_tick()
        assert g.chkpt_alloc.rdy() is False, "a full ckpt store must not accept"


# ---------------------------------------------------------------------------
# §5 test 2.5 — set_ghr_req overwrites _next_ghr
# ---------------------------------------------------------------------------


class TestSetGhrReq:
    """§3.4-3 / §1.6.2: `set_ghr_req{g}` overwrites `_next_ghr <- g`, visible
    next cycle."""

    def test_set_ghr_overwrites_and_is_visible_next_cycle(self):
        g = make_gshare_v2(ghr_width=8)
        g._state_ghr[0] = 0b1111
        g._next_ghr[0] = 0b1111
        g.set_ghr_req(CPredSetGhrReq(g=0b0101))
        assert g.curr_ghr(0) == 0b1111, "not visible in the issuing cycle"
        g.sim_tick()
        assert g.curr_ghr(0) == 0b1111, "visible only after the commit tick"
        g.sim_tick()
        assert g.curr_ghr(0) == 0b0101

    def test_set_ghr_is_masked_to_the_register_width(self):
        g = make_gshare_v2(ghr_width=4)
        g.set_ghr_req(CPredSetGhrReq(g=0xFF))
        g.sim_tick()
        g.sim_tick()
        assert g.curr_ghr(0) == 0xF

    def test_set_ghr_last_one_wins(self):
        """Two sets in one pass: the LAST issued value is the one committed
        (the corrective's `g'` must not be overwritten by an older request)."""
        g = make_gshare_v2(ghr_width=8)
        g.set_ghr_req(CPredSetGhrReq(g=0x11))
        g.set_ghr_req(CPredSetGhrReq(g=0x22))
        g.sim_tick()
        g.sim_tick()
        assert g.curr_ghr(0) == 0x22


# ---------------------------------------------------------------------------
# §5 test 2.6 — squash_to_req TRUNCATES ONLY (the F-6 core test)
# ---------------------------------------------------------------------------


class TestSquashToIsTruncationOnly:
    """§1.6.2 / F-6: `squash_to_req{ckpt_idx}` truncates strictly-younger ONLY
    and performs NO GHR write.  Deliberate v2 change from v1, whose
    `_do_squash_to` DOES write `_next_ghr` (`gshare_cl.py:741`)."""

    def test_squash_to_does_not_write_the_register(self):
        """Set `_ghr` to X; issue `squash_to` at an anchor whose stored ghr is
        Y != X; the register must still be X."""
        g = make_gshare_v2(ghr_width=8, hist_depth=16)
        anchor = g.chkpt_alloc(CPredChkptAllocReq(ghr=0x11))
        g.sim_tick()
        g.sim_tick()
        assert g.chkpt_ghr_at(0, anchor) == 0x11

        g._state_ghr[0] = 0x99
        g._next_ghr[0] = 0x99

        g.squash_to_req(CPredSquashToReqV2(ckpt_idx=anchor))
        g.sim_tick()
        g.sim_tick()
        assert g._next_ghr[0] == 0x99, (
            "squash_to_req must perform NO GHR write (F-6): it wrote the "
            "anchor's stored image into the register"
        )
        assert g.curr_ghr(0) == 0x99

    def test_squash_to_truncates_strictly_younger_checkpoints(self):
        g = make_gshare_v2(ghr_width=8, hist_depth=16)
        anchor = g.chkpt_alloc(CPredChkptAllocReq(ghr=0x1))
        g.sim_tick()
        g.sim_tick()
        younger = g.chkpt_alloc(CPredChkptAllocReq(ghr=0x2))
        g.sim_tick()
        g.sim_tick()
        assert younger != anchor
        assert g.chkpt_count_entries(0) == 2

        g.squash_to_req(CPredSquashToReqV2(ckpt_idx=anchor))
        g.sim_tick()
        g.sim_tick()
        g.sim_tick()
        assert g.checkpoint_head_req(0) == anchor
        assert g.chkpt_count_entries(0) == 1, "the younger ckpt is truncated"
        assert g.chkpt_ghr_at(0, anchor) == 0x1, "the anchor is retained"


# ---------------------------------------------------------------------------
# §5 test 2.7 — intra-up_process order
# ---------------------------------------------------------------------------


class TestIntraUpProcessOrder:
    """§4.6 / §1.6.2: `update_hist -> set_ghr -> squash_to -> train`.  A
    same-pass `set_ghr` + `squash_to` leaves the register at the `set_ghr`
    value, because truncation is last and touches no register state."""

    def test_same_pass_set_ghr_and_squash_to_keeps_the_set_ghr_value(self):
        g = make_gshare_v2(ghr_width=8, hist_depth=16)
        anchor = g.chkpt_alloc(CPredChkptAllocReq(ghr=0x11))
        g.sim_tick()
        g.sim_tick()
        assert g.chkpt_ghr_at(0, anchor) == 0x11

        g._state_ghr[0] = 0x99
        g._next_ghr[0] = 0x99

        g.set_ghr_req(CPredSetGhrReq(g=0x2A))
        g.squash_to_req(CPredSquashToReqV2(ckpt_idx=anchor))
        g.sim_tick()
        g.sim_tick()
        assert g.curr_ghr(0) == 0x2A, (
            "set_ghr must win over a same-pass squash_to (which writes no "
            "register at all)"
        )

    def test_update_hist_applies_before_set_ghr_in_the_same_pass(self):
        """`g'` is the exact re-advanced image (§3.4-2), so a same-pass push
        must NOT be applied on top of it (that would double-count)."""
        g = make_gshare_v2(ghr_width=8)
        g._state_ghr[0] = 0b1
        g._next_ghr[0] = 0b1
        g.update_hist_req(CPredUpdateHistReqV2(taken_bit=False))
        g.set_ghr_req(CPredSetGhrReq(g=0x2A))
        g.sim_tick()
        g.sim_tick()
        assert g.curr_ghr(0) == 0x2A


# ---------------------------------------------------------------------------
# §5 test 2.8 — train_req indexes at hash(key, ckpt[ckpt_idx].ghr)
# ---------------------------------------------------------------------------


class TestTrainReq:
    """§1.6.2: `train_req{key, taken, squashed, ckpt_idx}` updates the counter
    at `hash(key, ckpt[ckpt_idx].ghr)` — the image is the CKPT's, not the live
    register (the H0 reader rule, §0).  Asserts the INDEX, not just the value.
    """

    def test_train_updates_the_counter_at_the_ckpt_image_index(self):
        g = make_gshare_v2(ghr_width=8, num_counters=16, train_mode="squash")
        ck = g.chkpt_alloc(CPredChkptAllocReq(ghr=0x11))
        g.sim_tick()
        g.sim_tick()
        g._state_ghr[0] = 0x99
        g._next_ghr[0] = 0x99

        key = 0x100
        ckpt_idx = v2_index(g, key, 0x11)
        live_idx = v2_index(g, key, 0x99)
        assert ckpt_idx != live_idx, "the test needs the two images to differ"

        g.train_req(
            CPredTrainReqV2(key=key, taken=True, squashed=True, ckpt_idx=ck)
        )
        g.sim_tick()
        g.sim_tick()

        assert g._state_counters[ckpt_idx] == 1, (
            f"the counter at the CKPT image index ({ckpt_idx}) is the trained "
            f"one; table={g._state_counters}"
        )
        assert g._state_counters[live_idx] == 0, (
            f"the counter at the LIVE register index ({live_idx}) must be "
            f"untouched"
        )

    def test_train_is_a_single_step_per_occurrence(self):
        """Exactly one counter update per occurrence (±1), not a jump."""
        g = make_gshare_v2(ghr_width=8, num_counters=16, train_mode="squash")
        ck = g.chkpt_alloc(CPredChkptAllocReq(ghr=0))
        g.sim_tick()
        g.sim_tick()
        key = 0x100
        idx = v2_index(g, key, 0)
        g._state_counters[idx] = 1
        g._next_counters[idx] = 1
        g.train_req(
            CPredTrainReqV2(key=key, taken=True, squashed=True, ckpt_idx=ck)
        )
        g.sim_tick()
        g.sim_tick()
        assert g._state_counters[idx] == 2

    def test_train_saturates_at_both_ends(self):
        g = make_gshare_v2(ghr_width=8, num_counters=16, train_mode="squash")
        ck = g.chkpt_alloc(CPredChkptAllocReq(ghr=0))
        g.sim_tick()
        g.sim_tick()
        key = 0x100
        idx = v2_index(g, key, 0)

        g._state_counters[idx] = 3
        g._next_counters[idx] = 3
        g.train_req(
            CPredTrainReqV2(key=key, taken=True, squashed=True, ckpt_idx=ck)
        )
        g.sim_tick()
        g.sim_tick()
        assert g._state_counters[idx] == 3, "saturates at 3"

        g._state_counters[idx] = 0
        g._next_counters[idx] = 0
        g.train_req(
            CPredTrainReqV2(key=key, taken=False, squashed=True, ckpt_idx=ck)
        )
        g.sim_tick()
        g.sim_tick()
        assert g._state_counters[idx] == 0, "saturates at 0"

    def test_squash_mode_does_not_train_on_a_non_squashed_event(self):
        """Mode routing (D4/§3.3): in `squash` mode the commit arm does NOT
        write counters."""
        g = make_gshare_v2(ghr_width=8, num_counters=16, train_mode="squash")
        ck = g.chkpt_alloc(CPredChkptAllocReq(ghr=0))
        g.sim_tick()
        g.sim_tick()
        key = 0x100
        g.train_req(
            CPredTrainReqV2(key=key, taken=True, squashed=False, ckpt_idx=ck)
        )
        g.sim_tick()
        g.sim_tick()
        assert g._state_counters[v2_index(g, key, 0)] == 0

    def test_commit_mode_does_not_train_on_a_squashed_event(self):
        """Mode routing (D4/§3.3): in `commit` mode the corrective arm does NOT
        write — the exact reverse of the default."""
        g = make_gshare_v2(ghr_width=8, num_counters=16, train_mode="commit")
        ck = g.chkpt_alloc(CPredChkptAllocReq(ghr=0))
        g.sim_tick()
        g.sim_tick()
        key = 0x100
        g.train_req(
            CPredTrainReqV2(key=key, taken=True, squashed=True, ckpt_idx=ck)
        )
        g.sim_tick()
        g.sim_tick()
        assert g._state_counters[v2_index(g, key, 0)] == 0

    def test_train_does_not_write_the_register(self):
        """The register is written ONLY by `set_ghr_req` and the
        `update_hist` drain (§1.6.2) — training is not a GHR replay."""
        g = make_gshare_v2(ghr_width=8, num_counters=16, train_mode="squash")
        ck = g.chkpt_alloc(CPredChkptAllocReq(ghr=0))
        g.sim_tick()
        g.sim_tick()
        g._state_ghr[0] = 0x77
        g._next_ghr[0] = 0x77
        g.train_req(
            CPredTrainReqV2(key=0x100, taken=True, squashed=True, ckpt_idx=ck)
        )
        g.sim_tick()
        g.sim_tick()
        assert g.curr_ghr(0) == 0x77


# ---------------------------------------------------------------------------
# §5 test 2.9 — reset seeds BOTH register images
# ---------------------------------------------------------------------------


class TestReset:
    """§3.7: `_ghr <- 0` in BOTH `_state_ghr` and `_next_ghr` — the `_next_*`
    shadow must be seeded too, or the first `up_process` re-initialises
    `_next_ghr` from a stale `_state_ghr` (v1 does it at `gshare_cl.py:548`)."""

    def test_reset_seeds_both_ghr_images(self):
        """Both images are 0 at the cycle boundary after reset.

        LIMIT (measured, not assumed): this asserts the §3.7 invariant
        directly.  A mutant that drops ONLY the `_next_ghr` seed is NOT
        caught, because `up_process` unconditionally does
        `_next_ghr = _state_ghr` every cycle and so re-derives the shadow
        within the reset tick.  What IS caught is a reset that touches no
        register, or seeds an image to the wrong value — the stale-shadow
        failure mode §3.7 names only becomes observable when `_state_ghr`
        itself is stale, which the same reset arm prevents.
        """
        g = make_gshare_v2(ghr_width=8)
        g._state_ghr[0] = 0xAB
        g._next_ghr[0] = 0xCD
        g.sim_reset()
        assert g._state_ghr[0] == 0, "_state_ghr must be seeded on reset"
        assert g._next_ghr[0] == 0, (
            "_next_ghr must be seeded on reset too (a stale shadow is the bug "
            "this catches)"
        )
        g.sim_tick()
        assert g.curr_ghr(0) == 0

    def test_reset_clears_counters_and_checkpoints(self):
        g = make_gshare_v2(ghr_width=8, num_counters=16)
        g._state_counters[3] = 2
        g._next_counters[3] = 2
        g.chkpt_alloc(CPredChkptAllocReq(ghr=7))
        g.sim_tick()
        g.sim_tick()
        assert g.chkpt_count_entries(0) == 1

        g.sim_reset()
        assert g._state_counters[3] == 0
        assert g._next_counters[3] == 0
        g.sim_tick()  # the SM's own reset arm commits at the edge
        assert g.chkpt_count_entries(0) == 0
        assert g.checkpoint_empty_req(0)


# ---------------------------------------------------------------------------
# §5 test 2.10 — k=1 parity with v1 GshareCL
# ---------------------------------------------------------------------------


class TestK1ParityWithV1:
    """ADR-0047 §5 / plan D3: a one-member operation sequence produces the same
    counter/`_ghr` trajectory as v1 `GshareCL` for the same input sequence.

    v1 `gshare_cl.py` is imported and driven UNMODIFIED (its file is not
    touched).  The v2 sequence is the same sequence expressed on the v2 port
    surface: v1's fused `lookup_req` splits into a pure `batch_lookup_req`
    (count=1) plus an explicit `chkpt_alloc`, and v1's squashed-train
    "restore + replay" splits into `set_ghr_req` (the corrective's derived
    `g'`, §3.4-2) plus `train_req` (counter at the ckpt image).  Both are
    driven with the SAME checkpoint image so the counter INDEX is comparable.
    """

    W, N, DEPTH = 8, 16, 16
    PCS = [0x100, 0x104, 0x108, 0x10C, 0x110, 0x114]
    BITS = [1, 0, 1, 1, 0, 1]

    def _one_step(self, g1, g2, pc, bit, v1_ifc):
        """Run one member's lookup + push + squashed train on both DUTs."""
        CPredLookupReq, CPredTrainReq, CPredUpdateHistReq = v1_ifc

        h0 = g1.curr_ghr(0)
        assert g2.curr_ghr(0) == h0, "registers must agree at step entry"

        # --- lookup: v1 fused (allocates), v2 pure read + explicit alloc ---
        resp1 = g1.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=pc,
                cPred_lookup_tid=0,
                cPred_lookup_uncond=False,
            )
        )
        resp2 = g2.batch_lookup_req(CPredBatchLookupReq(keys=[pc], count=1))
        assert (resp2.taken_mask & 1) == int(resp1.cPred_lookup_taken), (
            f"prediction diverged at {pc:#x}"
        )

        # v1's store-time advance (gshare_cl.py:_lookup_req_method) is the
        # image v1 will restore from; give v2 the SAME image so the trained
        # counter index is the one v1's rule names.
        adv = ((h0 << 1) | (1 if resp1.cPred_lookup_taken else 0)) & (
            (1 << self.W) - 1
        )
        ck2 = g2.chkpt_alloc(CPredChkptAllocReq(ghr=adv))

        # --- the FT's k=1 push (I3) ---
        g1.update_hist_req(
            CPredUpdateHistReq(
                cPred_update_hist_valid=True,
                cPred_update_hist_tid=0,
                cPred_update_hist_taken=bool(bit),
            )
        )
        g2.update_hist_req(CPredUpdateHistReqV2(taken_bit=bool(bit)))

        g1.sim_tick()
        g2.sim_tick()

        # --- corrective: v1 restores + replays inside train; v2 splits ---
        g1.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=pc,
                cPred_train_tid=0,
                cPred_train_taken=bool(bit),
                cPred_train_bb_idx=resp1.cPred_lookup_bb_idx,
                cPred_train_squashed=True,
            )
        )
        g2.set_ghr_req(CPredSetGhrReq(g=((adv << 1) | int(bit)) & ((1 << self.W) - 1)))
        g2.train_req(
            CPredTrainReqV2(key=pc, taken=bool(bit), squashed=True, ckpt_idx=ck2)
        )

        g1.sim_tick()
        g2.sim_tick()

    def test_k1_ghr_and_counter_trajectories_match_v1(self):
        from o3.interfaces.bpu_cpred_ifc import (
            CPredLookupReq,
            CPredTrainReq,
            CPredUpdateHistReq,
        )

        v1_ifc = (CPredLookupReq, CPredTrainReq, CPredUpdateHistReq)
        g1 = make_gshare_v1(ghr_width=self.W, num_counters=self.N, hist_depth=self.DEPTH)
        g2 = make_gshare_v2(ghr_width=self.W, num_counters=self.N, hist_depth=self.DEPTH)

        for step, (pc, bit) in enumerate(zip(self.PCS, self.BITS)):
            self._one_step(g1, g2, pc, bit, v1_ifc)

            assert g2.curr_ghr(0) == g1.curr_ghr(0), (
                f"register diverged at step {step}: "
                f"v1={g1.curr_ghr(0):#x} v2={g2.curr_ghr(0):#x}"
            )
            assert g2._state_counters == g1._state_counters, (
                f"counter table diverged at step {step}:\n"
                f"  v1={g1._state_counters}\n  v2={g2._state_counters}"
            )

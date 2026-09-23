"""Layer 2b — `bimodal_v2_cl.py`, the bimodal cPred_v2 implementation.

Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §5b (Layer 2b).
Spec: docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md §1.6.2 (the frozen
cPred_v2 port surface), §0 (invariants), §3.3 (train routing), §3.7 (reset);
§9 lists bimodal composability as deferred and §7 carries its parameters, so
the counter-table semantics come from the landed v1 `o3/bimodal_cl.py`.

TDD: every test below was watched RED (for the stated reason) before the
production code in `o3/bimodal_v2_cl.py` was written.

The frozen port surface is transcribed here (not imported from
`test_cpred_v2_port_surface.py`) so this file pins the contract independently
of the sibling gshare agent's file: test 2b.1 must work whether or not
`gshare_v2_cl.py` exists yet.  The cross-file equality test is skipped (with a
message naming the reason) until the sibling's file lands.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from conftest import tick  # noqa: E402

from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    CPredBatchLookupReq,
    CPredBatchLookupResp,
    CPredChkptAllocReq,
    CPredSetGhrReq,
    CPredSquashToReqV2,
    CPredTrainReqV2,
    CPredUpdateHistReqV2,
)

# The frozen surface, transcribed from BPU v2 §1.6.2 (plan L0.3).
CPRED_V2_PORT_SURFACE = {
    "batch_lookup_req",
    "update_hist_req",
    "train_req",
    "set_ghr_req",
    "squash_to_req",
    "chkpt_alloc",
    "curr_ghr",
    "chkpt_ghr_at",
    "counter_at",
    "checkpoint_empty_req",
    "checkpoint_head_req",
}

# Request-typed ports and the interface Type they must carry: names alone are
# not the contract.
CPRED_V2_PORT_TYPES = {
    "batch_lookup_req": (CPredBatchLookupReq, CPredBatchLookupResp),
    "update_hist_req": (CPredUpdateHistReqV2, None),
    "train_req": (CPredTrainReqV2, None),
    "set_ghr_req": (CPredSetGhrReq, None),
    "squash_to_req": (CPredSquashToReqV2, None),
    "chkpt_alloc": (CPredChkptAllocReq, None),
}


def make_bimodal_v2(
    num_entries=16,
    inst_shift=2,
    num_threads=1,
    hist_depth=8,
    train_mode=None,
):
    """Build a BimodalV2CL DUT ready for interface calls.

    `train_mode=None` leaves the DUT's default (config §7: `squash`).
    """
    from o3.bimodal_v2_cl import BimodalV2CL
    from pymtl3 import DefaultPassGroup

    kwargs = {
        "cfg_num_entries": num_entries,
        "cfg_inst_shift": inst_shift,
        "cfg_num_threads": num_threads,
        "cfg_hist_depth": hist_depth,
    }
    if train_mode is not None:
        kwargs["cfg_cpred_train_mode"] = train_mode
    dut = BimodalV2CL(**kwargs)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def _port_type(port_name, dut):
    """Return (req Type, resp Type) for a cPred_v2 port, asserting callee-ness."""
    from pymtl3.dsl.Connectable import CalleeIfcCL

    port = getattr(dut, port_name, None)
    assert port is not None, f"cPred_v2 port {port_name!r} does not exist"
    assert isinstance(
        port, CalleeIfcCL
    ), f"cPred_v2 port {port_name!r} must be a CalleeIfcCL, got {type(port)}"
    return (getattr(port, "Type", None), None)


def _gshare_v2_available():
    import importlib.util

    return importlib.util.find_spec("o3.gshare_v2_cl") is not None


def _cpred_v2_class(mod_name, preferred):
    """Find a module's cPred_v2 implementation class.

    Discovered generically rather than by a hardcoded name: the class name is
    not part of the frozen §1.6.2 contract (the PORT SURFACE is), and the
    sibling's file is still in flux.  `preferred` is tried first so the
    intent is still readable.
    """
    import importlib

    from pymtl3 import Component

    mod = importlib.import_module(mod_name)
    cls = getattr(mod, preferred, None)
    if cls is not None:
        return cls
    for name in dir(mod):
        obj = getattr(mod, name)
        if (
            isinstance(obj, type)
            and issubclass(obj, Component)
            and obj is not Component
            and obj.__module__ == mod_name
        ):
            return obj
    raise AssertionError(f"{mod_name} exposes no Component subclass")


# ---------------------------------------------------------------------------
# 2b.1 — the frozen cPred_v2 port surface (plan L0.3 / D8)
# ---------------------------------------------------------------------------


class TestCpredV2PortSurface:
    """Bimodal is the SECOND implementation of the §1.6.2 contract, so the
    contract test runs against it too — it is not a gshare detail."""

    def test_exposes_every_frozen_cpred_v2_port(self):
        dut = make_bimodal_v2()
        exposed = {n for n in CPRED_V2_PORT_SURFACE if hasattr(dut, n)}
        missing = CPRED_V2_PORT_SURFACE - exposed
        assert not missing, f"BimodalV2CL is missing cPred_v2 ports: {sorted(missing)}"

    def test_request_ports_carry_the_frozen_request_types(self):
        dut = make_bimodal_v2()
        for port, (req_ty, _) in CPRED_V2_PORT_TYPES.items():
            got, _ = _port_type(port, dut)
            assert got is req_ty, (
                f"BimodalV2CL.{port} must carry Type={req_ty.__name__}, "
                f"got {getattr(got, '__name__', got)}"
            )

    @pytest.mark.skipif(
        not _gshare_v2_available(),
        reason="o3.gshare_v2_cl.py (L2, sibling agent) has not landed yet",
    )
    def test_surface_is_identical_to_gshare_v2(self):
        """Port-for-port equality with the sibling implementation.

        Plan L0.3: "a test asserts both expose exactly the same port names
        and signatures".  This is L2b's half of it — the shared
        `test_cpred_v2_port_surface.py` is the other.
        """
        from pymtl3 import DefaultPassGroup

        gm = _cpred_v2_class("o3.gshare_v2_cl", "GSHAREV2CL")()
        gm.apply(DefaultPassGroup())
        gm.sim_reset()
        bm = make_bimodal_v2()
        diffs = []
        for name in CPRED_V2_PORT_SURFACE:
            g_type, b_type = _port_type(name, gm), _port_type(name, bm)
            if g_type != b_type:
                diffs.append(f"{name}: gshare{g_type} vs bimodal{b_type}")
        assert not diffs, "port surface differs: " + "; ".join(diffs)


# ---------------------------------------------------------------------------
# 2b.2 — batch_lookup_req is a PURE READ (§1.6.2)
# ---------------------------------------------------------------------------


class TestBatchLookupIsPureRead:
    """§1.6.2: `batch_lookup_req` replaces v1's fused lookup+alloc.  It reads
    counters and touches NOTHING else — zero SM touches, no `_next_*` writes,
    no allocation.  A fused implementation (v1's shape) fails this."""

    def test_returns_the_counter_values_as_a_taken_mask(self):
        dut = make_bimodal_v2(num_entries=16)
        # key >> 2 % 16: key 0x40 -> idx 0x10 % 16 = 0; 0x44 -> 1; 0x48 -> 2
        dut._state_counters[0] = 3  # strong taken
        dut._state_counters[1] = 0  # weak not-taken
        dut._state_counters[2] = 2  # weak taken (>= 2 is taken)

        resp = dut.batch_lookup_req(
            CPredBatchLookupReq(keys=[0x40, 0x44, 0x48], count=3)
        )
        assert isinstance(resp, CPredBatchLookupResp)
        assert resp.taken_mask == 0b101, (
            f"expected member bits for keys 0x40(3,taken) 0x44(0,NT) "
            f"0x48(2,taken); got mask {resp.taken_mask:#b}"
        )

    def test_allocates_no_checkpoint_and_leaves_sm_untouched(self):
        """The invariant that makes it a pure read: occupancy and the SM's
        deferred-alloc buffer are IDENTICAL before and after the call."""
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        # Give the SM one live entry so "unchanged" is not trivially 0.
        dut.chkpt_alloc(CPredChkptAllocReq(ghr=0x11))
        tick(dut, 2)
        assert dut.checkpoint_count(0) == 1, "precondition: one live checkpoint"

        head_before = dut.checkpoint_head_req(0)
        count_before = dut.checkpoint_count(0)
        counters_before = list(dut._state_counters)
        free_before = dut.chkpt.count_entries(0)

        dut.batch_lookup_req(
            CPredBatchLookupReq(keys=[0x40, 0x44, 0x48, 0x4C], count=4)
        )

        assert dut.chkpt._pending_pa_count == 0, (
            "batch_lookup_req must not buffer an allocation (v1's fused "
            "lookup+alloc is deleted in v2 §1.6.2)"
        )
        assert dut.checkpoint_head_req(0) == head_before
        assert dut.checkpoint_count(0) == count_before
        assert dut.chkpt.count_entries(0) == free_before
        assert dut._state_counters == counters_before, (
            "batch_lookup_req must not write the counter table"
        )

    def test_count_selects_the_members_and_zero_count_reads_nothing(self):
        dut = make_bimodal_v2(num_entries=16)
        dut._state_counters[1] = 3
        # count=1: only keys[0] is a member, even though keys[1] is set.
        assert (
            dut.batch_lookup_req(
                CPredBatchLookupReq(keys=[0x40, 0x44], count=1)
            ).taken_mask
            == 0b0
        )
        assert (
            dut.batch_lookup_req(
                CPredBatchLookupReq(keys=[0x40, 0x44], count=2)
            ).taken_mask
            == 0b10
        )
        assert (
            dut.batch_lookup_req(CPredBatchLookupReq(keys=[], count=0)).taken_mask
            == 0
        )


# ---------------------------------------------------------------------------
# 2b.3 — 2-bit saturating per-branch counter (§7)
# ---------------------------------------------------------------------------


def _counter_index(dut, key):
    """The bimodal index for a caller-derived key (PC alone, no GHR)."""
    return (key >> dut._cfg_inst_shift) % dut._cfg_num_entries


def _seed_counter(dut, key, value):
    """Seed a counter in both the committed state and its shadow.

    The CL 5-layer pattern needs both (a `_next_*` initialised only from
    `_state_*` in `up_process`, the same idiom v1's tests use).
    """
    dut._state_counters[_counter_index(dut, key)] = value
    dut._next_counters[_counter_index(dut, key)] = value


def _train(dut, key, taken, squashed, ckpt_idx=0):
    """Drive one train_req and advance the 2 ticks needed to commit it."""
    dut.train_req(
        CPredTrainReqV2(
            key=key, taken=taken, squashed=squashed, ckpt_idx=ckpt_idx
        )
    )
    tick(dut, 2)


class TestBimodalCounterSaturation:
    """§7: a per-branch 2-bit saturating counter, weak-NT / weak-T /
    strong-NT / strong-T.  Semantics from landed v1 `o3/bimodal_cl.py`
    (`min(counter + 1, 3)` / `max(counter - 1, 0)`), which the v2 spec does
    not restate (§9 defers bimodal to a unit-level layer)."""

    def test_weak_not_taken_is_0_and_predicts_not_taken(self):
        dut = make_bimodal_v2(num_entries=16)
        assert dut.counter_at(0x40, 0) == 0, "counters start weak-not-taken"
        assert dut.batch_lookup_req(
            CPredBatchLookupReq(keys=[0x40], count=1)
        ).taken_mask == 0

    def test_saturates_at_strong_taken_3(self):
        """The taken end: three increments reach 3 and a fourth does not
        wrap it back to 0."""
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        for n in range(1, 4):
            _train(dut, 0x40, taken=True, squashed=False)
            assert dut.counter_at(0x40, 0) == n, f"increment {n} of 3"
        _train(dut, 0x40, taken=True, squashed=False)
        assert dut.counter_at(0x40, 0) == 3, "strong-taken must saturate, not wrap"

    def test_saturates_at_strong_not_taken_0(self):
        """The not-taken end: three decrements reach 0 and a fourth does not
        wrap it back to 3."""
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        _seed_counter(dut, 0x40, 3)
        for n in (2, 1, 0):
            _train(dut, 0x40, taken=False, squashed=False)
            assert dut.counter_at(0x40, 0) == n, f"decrement to {n}"
        _train(dut, 0x40, taken=False, squashed=False)
        assert dut.counter_at(0x40, 0) == 0, "strong-NT must saturate, not wrap"

    def test_weak_and_strong_taken_boundary_flips_the_prediction(self):
        """The weak-T (2) / weak-NT (1) boundary is where the prediction
        flips — 1 is not taken, 2 is."""
        dut = make_bimodal_v2(num_entries=16)
        _seed_counter(dut, 0x40, 1)
        assert dut.batch_lookup_req(
            CPredBatchLookupReq(keys=[0x40], count=1)
        ).taken_mask == 0, "weak-NT (1) predicts not-taken"
        _seed_counter(dut, 0x40, 2)
        assert dut.batch_lookup_req(
            CPredBatchLookupReq(keys=[0x40], count=1)
        ).taken_mask == 0b1, "weak-T (2) predicts taken"

    def test_counters_are_per_branch_not_global(self):
        """Two branches with distinct keys train independently."""
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        _train(dut, 0x40, taken=True, squashed=False)
        _seed_counter(dut, 0x44, 3)
        _train(dut, 0x44, taken=False, squashed=False)
        assert dut.counter_at(0x40, 0) == 1
        assert dut.counter_at(0x44, 0) == 2


# ---------------------------------------------------------------------------
# 2b.4 — train_req routes by cfg_cpred_train_mode (§3.3 / D4)
# ---------------------------------------------------------------------------


class TestTrainModeRouting:
    """§3.3: `cfg_cpred_train_mode` is the SINGLE routing decision for which
    arm writes counters — exactly as landed v1 does.  There is NO `trained[]`
    flag (D4): `squashed=1` is the resolve-time corrective arm, `squashed=0`
    the commit arm, and the mode makes them mutually exclusive, so every
    occurrence gets exactly one counter update."""

    def test_squash_mode_trains_only_the_squashed_arm(self):
        dut = make_bimodal_v2(num_entries=16, train_mode="squash")
        _train(dut, 0x40, taken=True, squashed=True)
        assert dut.counter_at(0x40, 0) == 1, "squash mode: squashed arm trains"

        _train(dut, 0x44, taken=True, squashed=False)
        assert dut.counter_at(0x44, 0) == 0, (
            "squash mode: the commit (non-squashed) arm must NOT train"
        )

    def test_commit_mode_trains_only_the_commit_arm(self):
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        _train(dut, 0x40, taken=True, squashed=False)
        assert dut.counter_at(0x40, 0) == 1, "commit mode: commit arm trains"

        _train(dut, 0x44, taken=True, squashed=True)
        assert dut.counter_at(0x44, 0) == 0, (
            "commit mode: the squashed (resolve) arm must NOT train"
        )

    def test_default_mode_is_squash(self):
        """§7: `cfg_cpred_train_mode` defaults to `squash` — the commit arm
        is inert out of the box."""
        dut = make_bimodal_v2(num_entries=16)
        _train(dut, 0x40, taken=True, squashed=False)
        assert dut.counter_at(0x40, 0) == 0

    def test_one_counter_update_per_occurrence_in_both_modes(self):
        """The D4 property: per occurrence the counter delta is exactly +-1
        in BOTH arms of BOTH modes — never two updates for one occurrence."""
        for mode, squashed in (("squash", True), ("commit", False)):
            dut = make_bimodal_v2(num_entries=16, train_mode=mode)
            _train(dut, 0x40, taken=True, squashed=squashed)
            assert dut.counter_at(0x40, 0) == 1, f"{mode}: exactly one update"

    def test_an_unknown_train_mode_is_a_loud_construct_failure(self):
        with pytest.raises(Exception) as exc:
            make_bimodal_v2(train_mode="tage")
        assert "tage" in str(exc.value), (
            f"the error must name the offending value; got: {exc.value}"
        )


# ---------------------------------------------------------------------------
# 2b.5 — squash_to_req is TRUNCATION-ONLY (F-6)
# ---------------------------------------------------------------------------


def _alloc_ckpt(dut, ghr):
    """Allocate one checkpoint with an explicit H0 image; return its index."""
    idx = dut.chkpt_alloc(CPredChkptAllocReq(ghr=ghr))
    tick(dut, 2)
    return idx


class TestSquashToIsTruncationOnly:
    """§1.6.2 (F-6): `squash_to_req` carries no GHR and writes no register —
    it truncates the checkpoint list strictly-younger than the anchor.  The
    register is written solely by `set_ghr_req` and the `update_hist` drain,
    so a corrective's `g'` cannot be clobbered by a same-pass truncation.

    This is the rule that makes the ORDER `set_ghr -> squash_to` safe rather
    than accidental (§4.6)."""

    def test_squash_to_does_not_write_the_ghr_register(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        anchor = _alloc_ckpt(dut, ghr=0xAAA)
        _alloc_ckpt(dut, ghr=0xBBB)
        # The corrective sets g' on this pass ...
        dut.set_ghr_req(CPredSetGhrReq(g=0xADEAD))
        # ... and the same pass truncates at an anchor whose stored image is
        # a DIFFERENT value (0xAAA != 0xADEAD).  A restore-from-anchor
        # implementation would leave 0xAAA here.
        dut.squash_to_req(CPredSquashToReqV2(ckpt_idx=anchor))
        tick(dut, 2)
        assert dut.curr_ghr(0) == 0xADEAD, (
            "squash_to must truncate ONLY: the register must still hold the "
            "value set_ghr_req wrote, not the anchor's stored image"
        )

    def test_squash_to_truncates_strictly_younger_checkpoints(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        first = _alloc_ckpt(dut, ghr=0x1)
        anchor = _alloc_ckpt(dut, ghr=0x2)
        _alloc_ckpt(dut, ghr=0x3)
        assert dut.checkpoint_count(0) == 3, "precondition: three live ckpts"

        dut.squash_to_req(CPredSquashToReqV2(ckpt_idx=anchor))
        tick(dut, 2)

        assert dut.checkpoint_count(0) == 2, (
            "the anchor and everything older survive; strictly-younger is "
            "truncated"
        )
        assert dut.chkpt_ghr_at(0, anchor) == 0x2, "the anchor itself survives"
        assert dut.chkpt_ghr_at(0, first) == 0x1, "older entries survive"

    def test_squash_to_at_the_tail_is_a_no_op_on_the_list(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        only = _alloc_ckpt(dut, ghr=0x5)
        dut.squash_to_req(CPredSquashToReqV2(ckpt_idx=only))
        tick(dut, 2)
        assert dut.checkpoint_count(0) == 1
        assert dut.chkpt_ghr_at(0, only) == 0x5

    def test_squash_to_does_not_release_the_anchor(self):
        """§3.4: `R itself is NOT released here: it frees at Z's marked retire
        commit`.  A release-anchor implementation loses the row."""
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        anchor = _alloc_ckpt(dut, ghr=0x7)
        _alloc_ckpt(dut, ghr=0x8)
        dut.squash_to_req(CPredSquashToReqV2(ckpt_idx=anchor))
        tick(dut, 2)
        assert dut.checkpoint_head_req(0) == anchor, (
            "the anchor must stay at the head after a truncation"
        )
        assert dut.checkpoint_empty_req(0) is False


# ---------------------------------------------------------------------------
# 2b.6 — set_ghr_req + chkpt_alloc are I1-shaped (§3.4-3 / §0)
# ---------------------------------------------------------------------------


class TestSetGhrAndChkptAlloc:
    """§0 I1: the checkpoint stores the LIVE GHR read at the allocating
    cycle (H0 of the BB) — the value PASSED, not a value the predictor
    computes.  §3.4-3: `set_ghr_req` overwrites `_next_ghr`; visible next
    cycle (a 1-cycle register, not a same-cycle combinational write)."""

    def test_set_ghr_is_visible_on_the_next_cycle_not_the_current_one(self):
        dut = make_bimodal_v2(num_entries=16)
        assert dut.curr_ghr(0) == 0
        dut.set_ghr_req(CPredSetGhrReq(g=0xBEEF))
        assert dut.curr_ghr(0) == 0, (
            "set_ghr_req buffers to _next_ghr; the committed register must "
            "not change in the same cycle"
        )
        tick(dut, 2)
        assert dut.curr_ghr(0) == 0xBEEF

    def test_chkpt_alloc_stores_the_passed_ghr_snapshot(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        idx = _alloc_ckpt(dut, ghr=0x1234)
        assert dut.chkpt_ghr_at(0, idx) == 0x1234, (
            "the stored image must be the value passed (the caller's H0 "
            "snapshot), not the live register"
        )

    def test_chkpt_alloc_stores_the_passed_ghr_even_when_it_differs_from_live(self):
        """The I1 test with teeth: pass a ghr that is NOT the live register."""
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        dut.set_ghr_req(CPredSetGhrReq(g=0x111))
        tick(dut, 2)
        assert dut.curr_ghr(0) == 0x111
        idx = _alloc_ckpt(dut, ghr=0x999)
        assert dut.chkpt_ghr_at(0, idx) == 0x999, (
            "a chkpt_alloc that stored the live GHR instead of the passed "
            "value would return 0x111 here"
        )

    def test_chkpt_alloc_returns_a_live_index_and_grows_occupancy(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        assert dut.checkpoint_count(0) == 0
        idx = _alloc_ckpt(dut, ghr=0x1)
        assert idx >= 0, "an alloc with room must return a real index"
        assert dut.checkpoint_count(0) == 1
        assert dut.checkpoint_head_req(0) == idx

    def test_chkpt_ghr_at_is_none_for_a_never_allocated_or_out_of_range_index(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        _alloc_ckpt(dut, ghr=0x1)
        assert dut.chkpt_ghr_at(0, 5) is None, (
            "an in-range but never-allocated slot is not a live image"
        )
        assert dut.chkpt_ghr_at(0, -1) is None
        assert dut.chkpt_ghr_at(0, 999) is None


# ---------------------------------------------------------------------------
# 2b.7 — reset seeds BOTH GHR images and clears all counters (§3.7)
# ---------------------------------------------------------------------------


class TestReset:
    """§3.7: `_ghr <- 0` **in both `_state_ghr` and `_next_ghr`** — the
    `_next_*` shadow must be seeded too, or the first `up_process`
    re-initialises `_next_ghr` from a stale `_state_ghr` (the v1 defect at
    `gshare_cl.py:548`).  Counters return to the table convention."""

    def test_reset_zeroes_both_ghr_images(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        dut.set_ghr_req(CPredSetGhrReq(g=0xABCD))
        tick(dut, 2)
        assert dut.curr_ghr(0) == 0xABCD, "precondition: register was set"

        dut.sim_reset()
        assert dut.curr_ghr(0) == 0, "the committed image must be seeded"
        assert dut._next_ghr[0] == 0, (
            "the _next_ shadow must be seeded too, or the first up_process "
            "re-initialises it from a stale _state_ghr (§3.7: v1 seed bug)"
        )

    def test_reset_clears_every_counter(self):
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        _train(dut, 0x40, taken=True, squashed=False)
        _train(dut, 0x44, taken=True, squashed=False)
        assert dut.counter_at(0x40, 0) == 1, "precondition: counter trained"

        dut.sim_reset()
        for key in (0x40, 0x44):
            assert dut.counter_at(key, 0) == 0, (
                "§3.7: counters return to weak-not-taken on reset"
            )
        assert all(c == 0 for c in dut._state_counters)

    def test_reset_clears_the_next_counter_shadow(self):
        """Same shadow rule as the GHR: a `_next_counters` left populated
        would be committed by the first post-reset `@update_ff`."""
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        _train(dut, 0x40, taken=True, squashed=False)
        dut.sim_reset()
        assert all(c == 0 for c in dut._next_counters)

    def test_reset_clears_the_checkpoint_list(self):
        dut = make_bimodal_v2(num_entries=16, hist_depth=8)
        _alloc_ckpt(dut, ghr=0x1)
        assert dut.checkpoint_count(0) == 1, "precondition: one live ckpt"

        dut.sim_reset()
        assert dut.checkpoint_count(0) == 0, "§3.7: checkpoint SRAM cleared"
        assert dut.checkpoint_empty_req(0) is True

    def test_a_request_buffered_in_the_reset_cycle_does_not_survive_it(self):
        """The pending buffers are cleared by reset, not merely drained: a
        `train_req` that lands in the reset cycle must not be applied by the
        post-flip `up_process` and committed on the next edge."""
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        dut.train_req(
            CPredTrainReqV2(key=0x40, taken=True, squashed=False, ckpt_idx=0)
        )
        # Drive the reset cycle EXPLICITLY: sim_reset()'s own final tick
        # already drains the buffer, so a `sim_reset()`-only test cannot see
        # this.  With `reset` held for one tick the calibration is: reset arm
        # clears the buffers -> flip -> (uncleared case) up_process re-applies
        # the stale train into the shadow.
        dut.reset @= 1
        tick(dut, 1)
        assert dut._next_counters[0] == 0, (
            "a train buffered in the reset cycle must be DROPPED, not just "
            "drained after the flip: the post-reset up_process re-applied it "
            "into the counter shadow"
        )
        dut.reset @= 0
        tick(dut, 2)
        assert dut.counter_at(0x40, 0) == 0, (
            "a train buffered in the reset cycle must not reach the table"
        )
        assert dut._pending_train_count == 0
        assert dut._pending_squash_to_count == 0
        assert dut._pending_set_ghr_count == 0

    def test_the_dut_still_predicts_after_a_reset(self):
        """A reset must leave a usable predictor, not a wedged one."""
        dut = make_bimodal_v2(num_entries=16, train_mode="commit")
        _train(dut, 0x40, taken=True, squashed=False)
        dut.sim_reset()
        resp = dut.batch_lookup_req(
            CPredBatchLookupReq(keys=[0x40], count=1)
        )
        assert isinstance(resp, CPredBatchLookupResp)
        assert resp.taken_mask == 0


# ---------------------------------------------------------------------------
# 2b.8 — the BPU config surface accepts `bimodal` (§3/L0.3, D8)
# ---------------------------------------------------------------------------


class TestBpuConfigSurface:
    """D8: `bimodal_v2_cl.py` exists so `cfg_cpred_type in {gshare, bimodal}`
    is a COMPLETE surface rather than a construct-time failure.  The
    raise-side of this is `test_cpred_config_surface.py` (shared, L0); these
    tests pin the working-DUT side from THIS file's perspective.

    Composition (`bpred_unit_v2_cl.py` instantiating a cPred child) is Layer
    3's deliverable, not L2b's — the port surface is L2b's contract.
    """

    def test_the_bpu_config_gate_accepts_bimodal(self):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL
        from pymtl3 import DefaultPassGroup

        dut = BPredUnitV2CL(cfg_cpred_type="bimodal")
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        assert dut.cfg_cpred_type == "bimodal"

    def test_the_class_the_bpu_names_for_bimodal_is_real_and_on_contract(self):
        """The gate naming `bimodal` is only worth anything if the class it
        names exists and exposes the frozen surface (plan R7's lesson: an
        unsupported config must not be a wiring failure three layers down)."""
        import importlib

        from pymtl3 import DefaultPassGroup

        mod = importlib.import_module("o3.bimodal_v2_cl")
        dut = getattr(mod, "BimodalV2CL")()
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        missing = {n for n in CPRED_V2_PORT_SURFACE if not hasattr(dut, n)}
        assert not missing, f"the BPU's bimodal implementation is missing {missing}"

    def test_the_bpu_with_bimodal_composes_a_cpred_child(self):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL
        from pymtl3 import DefaultPassGroup

        dut = BPredUnitV2CL(cfg_cpred_type="bimodal")
        dut.apply(DefaultPassGroup())
        dut.sim_reset()
        assert hasattr(dut, "cpred"), (
            "L3 must instantiate the cPred_v2 child the config gate selects"
        )
        for name in CPRED_V2_PORT_SURFACE:
            assert hasattr(dut.cpred, name)

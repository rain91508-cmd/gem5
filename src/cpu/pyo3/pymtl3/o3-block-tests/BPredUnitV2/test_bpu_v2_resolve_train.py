"""BPredUnitV2CL — §3.8 resolve-time training: the ADR-0048 acceptance pins.

Spec: BPredUnit_CL_v2_Block_Spec.md §3.8 (the resolve event), §3.3 (commit
releases only), §3.4-1 (its train step deleted), §3.5 (install, evaluated at the
resolve), §6 (failure law), §7 (`cpred_table_ports`).
Plan: 2026-09-26-plan-set-resolve-training.md §6 and §8 (B2/B3/B4). ADR: 0048.

WHY THIS FILE EXISTS. Training never redirects control flow, so every
correctness test passes identically whether the resolve arm exists -- the
`dec_bpu_btb_miss` shape (field with no producer, arm with no test, both green).
These pins cannot be satisfied by the pre-ADR-0048 model.

EVERY TEST RUNS ON BOTH cPreds (the `bpu` fixture). The resolve law lives in the
BPU, above the predictor, so it must be predictor-agnostic -- and bimodal, which
composes fine (`BPredUnitV2CL(cfg_cpred_type="bimodal")` elaborates, and three
existing tests already compose it) yet had never been exercised through a
resolve, is where the train-with-side-effect hazard hid: its train issued
`squash_to(anchor)`, truncating the checkpoint LIST from a training call, worse
than gshare's `release_head` of the list head.

Index rules differ per predictor and are recomputed here, not read from the DUT,
so a wrong-index bug fails a pin instead of becoming a tautology.  Both carry the
§1.6.2 S21 slot fold (`key[1]` XORs the reduced odd mask into the 4-byte group):
  gshare  `((key >> shift) ^ fold ^ ghr) % num_counters`   in `_counter_index`
  bimodal `((key >> shift) ^ fold) % num_entries`, no GHR  in `_counter_index`
Counters are 2-bit saturating (`min(c+1,3)` / `max(c-1,0)`), taken threshold
`>= 2`, so "saturated" means exactly 3.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402
from o3.interfaces.bpu_cpred_ifc_v2 import SLOT_FOLD_MASK  # noqa: E402
from o3.interfaces.types import BranchType  # noqa: E402
from test_bpu_v2_btb_install import correct, key_slot, one_member_bb  # noqa: E402
from test_bpred_unit_v2_cl import (  # noqa: E402
    INST_SHIFT,
    ckpt_ghr_of,
    last2byte_key,
    make_bpu_v2,
)

WBASE = 0x1000
STRONG_TAKEN = 3
WEAK_NT = 0
#: The two values whose MSB matches a direction but are NOT saturated in it, i.e.
#: the two cells D4's bit must call "not skippable".  `WEAK_NT` above is 0, which
#: is in fact the SATURATED not-taken value; the name predates ADR-0050 D4 and is
#: left alone because its other users only want a bottom-of-range cell.
WEAK_TAKEN = 2
WEAK_NOT_TAKEN = 1


@pytest.fixture(params=["gshare", "bimodal"])
def bpu(request):
    """A composed BPU over each supported cPred_v2 implementation."""
    return make_bpu_v2(
        cpred_type=request.param, ghr_width=8, num_counters=256
    )


def cidx(dut, key, ghr):
    """The counter index for THIS predictor, per its own normative rule."""
    n = dut._cfg_num_counters
    group = key >> INST_SHIFT
    if (key >> 1) & 1:
        group ^= SLOT_FOLD_MASK % n
    if dut.cfg_cpred_type == "bimodal":
        return group % n
    return (group ^ ghr) % n


def seed(dut, key, ghr, value):
    """Set one counter in BOTH register images.

    A lone `_state_counters` write is overwritten a tick later by the shadow
    (`_next_counters`), which still holds its own value; both images is what
    "this is the counter's value" means for the model.
    """
    i = cidx(dut, key, ghr)
    dut.cpred._state_counters[i] = value
    dut.cpred._next_counters[i] = value


def read(dut, key, ghr):
    return dut.cpred._state_counters[cidx(dut, key, ghr)]


def member_bb(dut, pc=WBASE, target=0x9000, inst_size=1):
    """A BB whose one member IS the branch these tests resolve.

    ADR-0051 pairs them and the pairing is the fixture's whole job here:
    `one_member_bb` places the record at an ABSOLUTE key slot, and under BAC
    §0.2(1) that slot is the branch's last-2-byte key's slot — so it has to be
    derived from the same `(pc, inst_size)` the resolve later names.  `rec_offset`
    left at 0 while the resolve carries a 4-byte branch at `pc` describes the
    SUPERSEDED start-keyed placement; the row then reports that branch as not a
    member, and the residency-gated leg (a resident conditional resolving
    NOT-taken) silently stops training. That is what this helper exists to prevent,
    not to paper over.
    """
    return one_member_bb(dut, pc, target, rec_offset=key_slot(pc, inst_size))


def resolve_only(
    dut,
    bb_idx,
    pc,
    target=0x9000,
    taken=True,
    br_type=BranchType.DirectCond,
    inst_size=1,
    is_call=False,
    is_uncond=False,
    mispredict=False,
    ticks=3,
):
    """Drive ONLY the resolve -- what a CORRECT prediction produces.

    Deliberately not `correct()`: a branch that resolved as predicted has no
    corrective, so a test reaching for the pair would measure the mispredict
    path and prove nothing about ADR-0048.
    """
    from o3.interfaces.backward_ctrl_ifc import BranchResolve

    assert dut.resolve_req.rdy(), "a second resolve while one is outstanding"
    dut.resolve_req(
        BranchResolve(
            bc_resolve_valid=True,
            bc_resolve_tid=0,
            bc_resolve_rob_idx=1,
            bc_resolve_bb_idx=bb_idx,
            bc_resolve_pc=pc,
            bc_resolve_inst_size=inst_size,
            bc_resolve_taken=taken,
            bc_resolve_target=target,
            bc_resolve_branch_type=int(br_type),
            bc_resolve_is_call=is_call,
            bc_resolve_is_uncond=is_uncond,
            bc_resolve_mispredict=mispredict,
        )
    )
    for _ in range(ticks):
        dut.sim_tick()


def census(dut):
    """(trains, installs) as COMMITTED state, not the `_next_` wire.

    No `resolve_stale` census exists: §6 makes a stale anchor a RAISE (ruling
    R10), so nothing downstream of it can ever be read.
    """
    return (dut._state_resolve_train, dut._state_resolve_install)


class TestCounterStrengthensOnCorrectResolutions:
    """A CORRECT resolution trains, and trains all the way to saturation.

    THE gate for ADR-0048: before that change every resolution here produced no
    event at all, so the counter stayed wherever its last mispredict left it.

    The seed moved BEFORE `one_member_bb`, and ADR-0050 D6 is why that matters.
    Seeding after the BB's predict writes a cell whose value the row has never
    seen: the row's saturation bit describes the pre-seed cell, so the resolve
    filters on a verdict about a counter somebody else moved — and no legal model
    event can do that, because training happens only at a resolve, so the only
    write that can land between a predict and its own resolve is an older
    branch's, and that one is a mispredict train by construction. Under shadow
    mode the stale bit changed nothing, so the ordering went unnoticed; with the
    suppression live it suppresses the very writes this class exists to prove, and
    both tests here read `[0, 0, 0, 0]` from a cell that never moved.
    """

    def test_a_stably_taken_conditional_saturates_its_counter(self, bpu):
        """A weakly-TAKEN cell reaches saturation on correct taken resolutions."""
        key = last2byte_key(WBASE, 1)
        # Fresh BPU: the live GHR is 0, and the H0 image the row will carry is the
        # register as the predict finds it, so 0 is the index the predict reads.
        seed(bpu, key, 0, WEAK_TAKEN)
        bb = member_bb(bpu).bb_idx
        h0 = ckpt_ghr_of(bpu, bb)
        assert read(bpu, key, h0) == WEAK_TAKEN, (
            "the row's own predict did not read the seeded cell — the test's "
            "index derivation and the model's have diverged"
        )

        seen = []
        for _ in range(4):
            resolve_only(bpu, bb, WBASE, 0x9000, taken=True)
            seen.append(read(bpu, key, h0))
        # 2->3 once, then the clamp: the row's bit was sampled from an
        # UNSATURATED cell, so D6 withholds nothing and all four legs are written.
        assert seen == [3, 3, 3, 3], (
            f"counter did not strengthen to saturation; observed {seen}"
        )
        assert bpu.get_perf()["cpred_l1_train_writes"] == 4, (
            "four correct resolutions on an unsaturated cell issued fewer than "
            "four writes — the filter engaged on a bit that said do not skip"
        )

    def test_a_stably_not_taken_member_pulls_its_counter_down(self, bpu):
        """The mirror case, equally new: a resident member resolving not-taken
        as predicted weakens its counter instead of being silent."""
        key = last2byte_key(WBASE, 1)
        seed(bpu, key, 0, WEAK_NOT_TAKEN)
        bb = member_bb(bpu).bb_idx
        h0 = ckpt_ghr_of(bpu, bb)
        assert read(bpu, key, h0) == WEAK_NOT_TAKEN

        resolve_only(bpu, bb, WBASE, 0x0, taken=False)
        assert read(bpu, key, h0) == WEAK_NT, "a correct NT did not weaken"
        for _ in range(3):
            resolve_only(bpu, bb, WBASE, 0x0, taken=False)
        assert read(bpu, key, h0) == WEAK_NT
        assert bpu.get_perf()["cpred_l1_train_writes"] == 4


class TestTrainHasNoCheckpointSideEffect:
    def test_repeated_resolves_leave_the_anchor_checkpoint_intact(self, bpu):
        """Regression pin for the hazard this change removed. gshare's train
        issued `release_head`, bimodal's `squash_to(anchor)` -- both selected by
        the old arm flag. Once training moved to the resolve, either would have
        destroyed checkpoint state hundreds of cycles before the row retires.
        The observable symptom is the anchor row losing its H0."""
        bb = member_bb(bpu).bb_idx
        h0 = ckpt_ghr_of(bpu, bb)
        assert h0 is not None

        for _ in range(6):
            resolve_only(bpu, bb, WBASE, 0x9000, taken=True)
            assert ckpt_ghr_of(bpu, bb) == h0, (
                "a training call altered the anchor row's checkpoint image"
            )
        resolve_only(bpu, bb, WBASE, 0x9000, taken=True)
        assert census(bpu)[0] == 7


class TestCensusIsNonVacuous:
    def test_the_census_counts_every_counter_write_the_arm_performs(self, bpu):
        bb = member_bb(bpu).bb_idx
        assert census(bpu)[0] == 0, "census must start clean"
        for _ in range(5):
            resolve_only(bpu, bb, WBASE, 0x9000, taken=True)
        # 5 trains, and 5 installs ISSUED: under S6 as implemented the resolve
        # emits on every taken resolution and `BTBv2CL._write_cell` decides
        # whether the cell changes, so the install census counts requests, not
        # writes (the write-level agreement test is pinned in test_btb_v2_cl.py).
        assert census(bpu) == (5, 5), f"expected 5 trains / 5 emits, got {census(bpu)}"

    def test_severing_the_arm_by_class_drives_the_census_to_zero(self, bpu):
        """Non-vacuity per §6's assertion-A discipline: a constructed case that
        CANNOT fire the instrument while everything else still runs. An
        unconditional branch still resolves and still installs, but §0 note 7
        forces an always-taken class to 1 "regardless of what its counter says",
        so its counter is unreadable and must not be written."""
        bb = member_bb(bpu).bb_idx
        resolve_only(
            bpu,
            bb,
            WBASE,
            0x9000,
            taken=True,
            br_type=BranchType.DirectUncond,
            is_uncond=True,
        )
        trains, installs = census(bpu)
        assert trains == 0, f"a non-conditional wrote a counter: {census(bpu)}"
        assert installs == 1, "conditions 3-4 must still install by class"

    def test_a_resolve_for_a_dead_row_raises(self, bpu):
        """§6 failure law -- and it pins the guard's POSITION: `_row_at` indexes
        the hist StorageManager's data array directly, so without the range test
        an out-of-range anchor dies as `IndexError: list index out of range`
        inside a child block, naming no stage."""
        member_bb(bpu)
        with pytest.raises(AssertionError, match="not live or not reachable"):
            resolve_only(bpu, 31, WBASE, 0x9000, taken=True)

    def test_a_none_anchor_raises_rather_than_naming_row_zero(self, bpu):
        """`robhi_bb_idx` is Optional[int] and 0 is a LEGAL row index, so a
        `None` coerced to 0 would silently train against the wrong row's image."""
        member_bb(bpu)
        with pytest.raises(AssertionError, match="not live or not reachable"):
            resolve_only(bpu, None, WBASE, 0x9000, taken=True)


class TestTrainingPredicate:
    def test_a_btb_miss_resolving_not_taken_trains_and_installs_nothing(
        self, bpu
    ):
        """Not in the BTB, resolves not-taken, allocates nothing -- nothing to
        train and nothing to repair."""
        bb = member_bb(bpu).bb_idx
        miss_pc = WBASE + 16  # same window, NOT a member of the row
        key = last2byte_key(miss_pc, 1)
        h0 = ckpt_ghr_of(bpu, bb)
        seed(bpu, key, h0, WEAK_NT)

        resolve_only(bpu, bb, miss_pc, 0x0, taken=False)
        assert census(bpu) == (0, 0), f"non-resident NT acted: {census(bpu)}"
        assert read(bpu, key, h0) == WEAK_NT

    def test_a_btb_miss_resolving_taken_installs_and_seeds_the_counter(
        self, bpu
    ):
        """The `arms` leg: the install asserts a taken direction, so an
        untrained counter would contradict the record being created."""
        bb = member_bb(bpu).bb_idx
        miss_pc = WBASE + 16
        key = last2byte_key(miss_pc, 1)
        h0 = ckpt_ghr_of(bpu, bb)
        seed(bpu, key, h0, WEAK_NT)

        resolve_only(bpu, bb, miss_pc, 0xB000, taken=True)
        assert census(bpu) == (1, 1), f"arms leg incomplete: {census(bpu)}"
        assert read(bpu, key, h0) == 1


class TestOneWriterPerOccurrence:
    def test_a_mispredict_produces_exactly_one_counter_write(self, bpu):
        """The resolve and its corrective share one message and the corrective
        no longer trains, so a doubled census means a second writer came back."""
        bb = member_bb(bpu).bb_idx
        seed(bpu, last2byte_key(WBASE, 1), ckpt_ghr_of(bpu, bb), WEAK_NT)

        correct(bpu, bb, WBASE, 0x9000, True)
        assert census(bpu)[0] == 1, (
            f"a mispredict must train exactly once; got {census(bpu)}"
        )

    def test_the_corrective_alone_writes_no_counter(self, bpu):
        """§3.4-1 is deleted. Driving ONLY the squash -- what a trap or a
        resteer produces, and the shape a mispredict no longer has -- must leave
        the census flat while still doing its repair work."""
        from o3.interfaces.bpu_squash_ifc import BPUSquashReq

        bb = member_bb(bpu).bb_idx
        bpu.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=1,
                bpu_squash_bb_idx=bb,
                bpu_squash_pc=WBASE,
                bpu_squash_target=0x9000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=int(BranchType.DirectCond),
                bpu_squash_inst_size=1,
            )
        )
        for _ in range(3):
            bpu.sim_tick()
        assert census(bpu)[0] == 0, f"the corrective still trains: {census(bpu)}"

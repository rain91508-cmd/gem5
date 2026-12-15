"""BPredUnitV2CL — 2A.6 T7a: §3.9's triple compare, censused BY REASON.

Spec: BPredUnit_CL_v2_Block_Spec.md §3.9 (the finalize order — the compare sits
ABOVE the allocation; "the triple subsumes every trigger"), §1.8 (the arrays row:
the L2 stage is BTB-L2 + cPred-L2, so RAS/iPred are single-stage; the
provisional/finalized/retry message rows), §2.4 (every non-cond class is forced
taken), §6.1 (the bound).
ADR: 0049 §5/§7.
Plan: 2026-09-28-plan-2a-l1-l2-transport.md §"T7 — decomposition", package T7a,
and 2A.7's instrument list ("`retry_count` **by reason** (shape / target)").

WHAT THIS PACKAGE DELIBERATELY DOES NOT PIN — and a test must not "find":
  * NO retry happens.  T7a compares and COUNTS; the RETRY that consumes the
    census is T7b, and it cannot exist yet because §3.9's
    `lookahead views <- front` has no `front` register to restore FROM (the GHR
    pushes still advance the single view that both stages share).  Every "the
    emitted record still carries the provisional triple" pin below is that law.
    A cycle moving at T7a means the compare is already wired to control flow.
  * the ownership rule is not a loophole.  A return terminal's target is
    information the L2 stage does not have (§1.8's array rows), so
    `retry_target` stays 0 for it and any difference surfaces as `retry_shape`.
    Pretending otherwise would be the second lookup §3.9 rules out.

WHAT MEASUREMENT CHANGED (armed runs at the pinned seed, 2026-09-30).  The first
version of the compare reported `retry_shape` 2 on `add`/`bge`/`sw` and 3 on
`jalr` — and in EVERY one of those events L1 and L2 held the identical record.
The census was measuring the compare's own reading rules, not a disagreement, and
§3.9's retry built on that signal would have thrashed on every mid-window entry.
Two laws came out of it, and section 2.5 below pins them as regressions: the L2
triple is read over the FT's FORWARD range (BAC filters L1's read by `start_pc`),
and step 4b's targetless demote applies to the L2 triple as much as to the
provisional one.  After both, `retry_total` is 0 on all nine locally-runnable
`-p-` ELFs measured — see the plan's T7a section for what that does and does not
establish.

Like its sibling `test_bpu_v6_cpred_l2.py`, the index rules are recomputed LOCALLY
and the arrays are driven through their own ports, so a drift in the model's hash
fails a pin instead of becoming a tautology.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2  # noqa: E402
from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    SLOT_FOLD_MASK,
    bank_field,
    slot_fold_for,
)
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpred_unit_v2_cl import (  # noqa: E402
    mk_rec,
    predict,
)

WBASE = 0x1000
#: The window T6 established and T7a consumes: an INTERIOR member at slot 4 that
#: L1 calls not-taken, and a nominated terminal at slot 6.  The interior one is
#: the whole point — an L2 flip there moves the TERMINAL, which is a shape
#: difference and not a target difference.
SLOT_INTERIOR = 4
SLOT_TERMINAL = 6
#: An L2-only member BETWEEN this FT's start PC and its nominated terminal, at
#: slot 5.  It changes the L2 member LIST's indexing without changing the
#: prediction, which is exactly the case that separates a slot-space compare
#: (correct) from an index-space one (false positive) — so §3.9's `terminal_idx`
#: cannot be compared raw.  (Slot 2 would be behind the FT's start PC and is
#: therefore not a member of this FT at all; that law is section 2.5's.)
SLOT_EXTRA = 5
#: ADR-0051 / BAC §0.2(1): the record's window slot IS its LAST-2-BYTE KEY's slot,
#: so a fixture that names a slot already names the key — `wbase + 2*slot` is the low
#: address of the record's last 2 bytes, and no instruction length participates.
#: The old `PC_*` reading of these three values (a branch START, converted to a key by
#: adding a size) put every armed record one slot above the `mk_rec` payload it was
#: meant to match, which is a §3.9 disagreement the fixture invented.
KEY_INTERIOR = WBASE + 2 * SLOT_INTERIOR
KEY_TERMINAL = WBASE + 2 * SLOT_TERMINAL
KEY_EXTRA = WBASE + 2 * SLOT_EXTRA
TGT_INTERIOR = 0x9000
TGT_TERMINAL = 0xB000
TGT_TERMINAL_L2 = 0xC000
TGT_EXTRA = 0xD000

STRONG_TAKEN = 3
STRONG_NT = 0
L1_COUNTERS = 256
L2_COUNTERS = 512
L2_BANKS = 2
INST_SHIFT = 2

REASONS = ("triple_compared", "retry_shape", "retry_target", "retry_total")


def build(**over):
    """A transport-armed BPU at the T6/T7 block-test geometry."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


    cfg = dict(
        cfg_cpred_type="gshare",
        cfg_hist_depth=32,
        cfg_ghr_width=8,
        cfg_num_counters=L1_COUNTERS,
        cfg_inst_shift=INST_SHIFT,
        cfg_num_threads=1,
        cfg_ras_depth=8,
        cfg_l2_enable=True,
        cfg_cpred_l2_type="gshare",
        cfg_cpred_l2_num_counters=L2_COUNTERS,
        cfg_cpred_l2_ghr_width=8,
        cfg_cpred_l2_num_banks=L2_BANKS,
    )
    cfg.update(over)
    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (cfg).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def settle(dut, extra=1):
    """Advance past this window's finalize and the edge that publishes it."""
    for _ in range(dut._cfg_inflight_bound + extra):
        dut.sim_tick()


def l1_index(key, ghr, num_counters=L1_COUNTERS):
    """§1.6.2's UNBANKED rule, recomputed for the L1 table."""
    group = key >> INST_SHIFT
    if (key >> 1) & 1:
        group ^= SLOT_FOLD_MASK % num_counters
    return (group ^ ghr) % num_counters


def l2_index(key, ghr, num_counters=L2_COUNTERS, num_banks=L2_BANKS):
    """§10/S21b's BANKED rule as ruled 2026-10-03 (ADR-0050 D2): the bank field is
    the PC's 4-byte GROUP index ALONE, with the fold and history strictly above
    it.  `slot_fold_for()` comes from the contract, not re-derived here."""
    bank_bits = num_banks.bit_length() - 1
    bank_mask = num_banks - 1
    group = key >> INST_SHIFT
    if (key >> 1) & 1:
        group ^= slot_fold_for(num_counters)
    h = group ^ ghr
    bank = bank_field(key, num_banks, INST_SHIFT)
    above = h % (num_counters >> bank_bits)
    return (above << bank_bits) | bank


def seed_l1(dut, key, value):
    i = l1_index(key, 0)
    dut.cpred._state_counters[i] = value
    dut.cpred._next_counters[i] = value


def seed_l2(dut, key, value):
    i = l2_index(key, 0)
    dut.cpred_l2._state_counters[i] = value
    dut.cpred_l2._next_counters[i] = value


def install(array, key, target, br_type=BranchType.DirectCond):
    """One record into ONE array, addressed by its LAST-2-BYTE KEY.

    The array keys by the §0.2(1) address and stores no length, so the fixture's
    `KEY_*` constants and its `mk_rec(SLOT_*)` payload are the same number; there is
    no conversion left to get wrong.

    #52: the install port belongs to the bank that owns the key's window; at the
    default one bank that is the port this seed was always using.
    """
    req = BTBUpdateReqV2(
        valid=True,
        key=key,
        target=target,
        tid=0,
        br_type=int(br_type),
        is_call=br_type in (BranchType.CallDirect, BranchType.CallIndirect),
        is_return=br_type == BranchType.Return,
        is_indirect=br_type
        in (BranchType.IndirectCond, BranchType.IndirectUncond),
        is_uncond=br_type
        not in (BranchType.DirectCond, BranchType.IndirectCond),
    )
    bank = array.banks[array.bank_of(key)]
    assert bank.update_req.rdy(), "the install buffer of the seeded array"
    bank.update_req(req)


def arm_both(dut, key, target, **over):
    """The same record in BOTH arrays — the state a resolved, dual-installed
    branch is actually in (T5 point 3)."""
    install(dut.btb, key, target, **over)
    install(dut.l2, key, target, **over)


def arm_window(dut):
    """Both members resident in BOTH arrays with the SAME targets, and BOTH
    counter tables seeded to agree: interior not-taken, terminal taken.  That is
    the baseline in which the two triples are EQUAL, so any reason that moves
    from here moved because of what the test below changed.

    Returns `(key_interior, key_terminal)`.
    """
    k_int = KEY_INTERIOR
    k_term = KEY_TERMINAL
    arm_both(dut, KEY_INTERIOR, TGT_INTERIOR)
    arm_both(dut, KEY_TERMINAL, TGT_TERMINAL)
    settle(dut, extra=1)
    seed_l1(dut, k_int, STRONG_NT)
    seed_l1(dut, k_term, STRONG_TAKEN)
    seed_l2(dut, k_int, STRONG_NT)
    seed_l2(dut, k_term, STRONG_TAKEN)
    settle(dut, extra=0)
    return k_int, k_term


def drive(dut, records=None, start_pc=None):
    """One FT exactly as BAC issues it: L1's own record list IS the request
    payload and the FT begins at `start_pc` (§1.1).  Both default to the two-
    member window from slot 4, which is the shape every pin in this file uses
    unless it says otherwise."""
    recs = (
        records
        if records is not None
        else [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ]
    )
    return predict(
        dut,
        KEY_INTERIOR if start_pc is None else start_pc,
        recs,
    )


def perf_of(dut):
    return dut.get_perf()


# ======================================================================
# 1. THE LAW THE CENSUS STATES
# ======================================================================


class TestCensusLaw:
    def test_an_agreeing_pair_retries_for_no_reason(self):
        """The zero case has to be earned: both arrays hold both members with the
        same targets and both tables agree, so §3.9's compare must find nothing.
        A non-zero here means the compare is looking at something other than the
        triple."""
        b = build()
        arm_window(b)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["retry_shape"] == 0, perf
        assert perf["retry_target"] == 0, perf
        assert perf["retry_total"] == 0, (
            "the two stages were seeded to agree and the compare still fired — "
            "it is not comparing the triple"
        )
        assert perf["triple_compared"] == 1, (
            "the compare did not run on the one window this drive finalized; a "
            "census that quietly stops running looks exactly like accuracy"
        )

    def test_the_two_reasons_are_exhaustive(self):
        """`retry_total == retry_shape + retry_target` — 2A.7 names the reasons,
        so a third unlabelled difference shows up here as an arithmetic failure
        rather than as an unexplained retry."""
        b = build()
        arm_window(b)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["retry_total"] == (
            perf["retry_shape"] + perf["retry_target"]
        )
        assert perf["retry_total"] <= perf["triple_compared"]

    def test_every_compared_window_either_finalizes_or_retries(self):
        """The denominator law over several windows, RESTATED by 2A.6 T7b B2b.

        T7a could pin `triple_compared == finalize_count` because its compare
        consumed nothing: every compared window went on to finalize. B2b gives the
        comparison its RETRY line, so the denominator is now
        `finalize_count + retry_total` — and a window counted in NEITHER term is a
        compare that lost its result, which is the only thing this law can catch.
        """
        b = build()
        arm_window(b)
        for _i in range(3):
            drive(b)
            settle(b)
        perf = perf_of(b)
        # MEASURED, three drives on this fixture: 2 finalize, 1 retries. The
        # retried one is the SECOND drive — the first window pushed bits into the
        # lookahead, so the batch read consults cells the arming never warmed, and
        # the two tables then disagree about a direction. B2b then installs L2's
        # cells into L1 (`retry_fill_cpred == 2`) and the third drive agrees. So
        # this pin's own fixture now demonstrates the repair leg, which is a better
        # claim than "three identical windows all finalize" — but it also means the
        # count is not the law, and the sum below is.
        assert perf["accept_count"] == 3, perf
        assert (
            perf["finalize_count"] >= 1
        ), "nothing finalized, so the sum below is being proved by a zero"
        assert perf["triple_compared"] == (
            perf["finalize_count"] + perf["retry_total"]
        ), (
            f"compared {perf['triple_compared']} against "
            f"{perf['finalize_count']} finalize + {perf['retry_total']} retry"
            " — a compare that neither emitted nor retried"
        )
        assert perf["voided_count"] == (
            perf["void_squash"] + perf["void_retry"]
        ), perf


# ======================================================================
# 2. THE SHAPE REASON
# ======================================================================


class TestShapeReason:
    def test_an_interior_l2_flip_is_a_shape_retry(self):
        """§3.9's "the triple subsumes every trigger", at its most concrete: the
        interior member flips to taken in L2 only, so L2's terminal is slot 4 and
        the provisional's is slot 6.  T6's `member_disagreements` moving at the
        same time is what proves the two censuses answer different questions —
        one asks "did a counter disagree", this one asks "would the FT
        change"."""
        b = build()
        k_int, _k_term = arm_window(b)
        seed_l2(b, k_int, STRONG_TAKEN)
        settle(b, extra=0)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["member_disagreements"] == 1, perf
        assert perf["retry_shape"] == 1, perf
        assert perf["retry_target"] == 0, (
            "an interior flip moves the TERMINAL; classifying it as a target "
            "difference would send T7b's re-form down the wrong leg"
        )
        assert perf["retry_total"] == 1, perf

    def test_end_pc_cannot_differ_where_the_terminal_slot_agrees(self):
        """RESTATED by ADR-0051 — and the restatement is the finding, not a repair.

        This pin used to build a `retry_shape` out of `end_pc` alone: L2's terminal
        installed as a 2-byte record while L1 kept a 4-byte one, same slot, same
        target, a different window end. That state no longer EXISTS. BAC §0.2(2) makes
        the FT end `key + 2` for BOTH sizes and WP1b's ruling deleted the record's
        length, so `end_pc` is a pure function of the terminal's slot (or of the window
        edge when there is no terminal). Two arrays that name the same terminal slot
        therefore cannot disagree about `end_pc`, and re-installing L2's terminal with
        the same key and target must find nothing.

        What this proves now is that the compare's `end_pc` term has no independent
        producer: the triple keeps `end_pc` because Fetch needs the FT's end, not
        because the §3.9 compare can ever learn anything from it that `terminal_idx`
        does not already say. If a future package gives the two stages a way to end the
        same FT differently, THIS is the pin that has to change — and with it the claim
        that the triple subsumes every trigger.
        """
        b = build()
        arm_window(b)
        install(dut_l2(b), KEY_TERMINAL, TGT_TERMINAL)
        settle(b, extra=1)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["retry_target"] == 0, perf
        assert perf["retry_shape"] == 0, (
            "the same terminal slot in both arrays produced a shape retry: `end_pc` "
            f"is being read from something other than the slot; {perf}"
        )

    def test_an_l2_only_not_taken_member_between_is_not_a_retry(self):
        """THE anti-tautology pin for the slot re-keying.  L2 alone holds slot 5
        and its counter says NOT-taken: L2's member list is longer, so its
        terminal's LIST INDEX differs from the provisional one, while the
        prediction is identical.  An index compare would raise a false shape
        retry here; §3.9's triple is about the FT, not about how many records
        each array happened to return."""
        b = build()
        arm_window(b)
        k_extra = KEY_EXTRA
        install(dut_l2(b), KEY_EXTRA, TGT_EXTRA)
        seed_l2(b, k_extra, STRONG_NT)
        settle(b, extra=1)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["l2_new_members"] >= 1, perf
        assert perf["retry_shape"] == 0, (
            "a not-taken member L2 alone holds moved no terminal — the compare "
            "keyed on the member-list index instead of the window slot"
        )
        assert perf["retry_total"] == 0, perf

    def test_an_l2_only_taken_member_between_is_a_shape_retry(self):
        """The same slot-5 member with a TAKEN counter: it now IS the terminal.
        Together with the pin above this separates "extra member" from "extra
        TERMINAL", which is the only distinction §3.9 cares about."""
        b = build()
        arm_window(b)
        k_extra = KEY_EXTRA
        install(dut_l2(b), KEY_EXTRA, TGT_EXTRA)
        seed_l2(b, k_extra, STRONG_TAKEN)
        settle(b, extra=1)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["retry_shape"] == 1, perf
        assert perf["retry_target"] == 0, perf


# ======================================================================
# 2.5 THE TWO LAWS MEASUREMENT FORCED (2026-09-30, armed runs at seed 1)
#
# Both pins below came from an ELIF, not from an argument: the first version of
# the compare reported `retry_shape` 2 on `add`/`bge`/`sw` and 3 on `jalr` — and
# every one of those events had L1 and L2 holding the IDENTICAL record, i.e. the
# census was measuring the compare's own reading rules rather than any
# disagreement between the stages.  A retry built on that signal would have
# thrashed.  See the plan's T7a section for the numbers.
# ======================================================================


class TestCompareReadsTheFtsRange:
    def test_a_member_behind_the_ft_start_pc_is_not_a_member_of_this_ft(self):
        """BAC's L1 read filters the window by `start_pc` (an FT begins at
        `bacPC`, which sits mid-window after any resteer), so the provisional
        triple describes the window's FORWARD part.  Measured on `add`: both
        events were `wbase=0x80000000` with `start_pc=0x80000004` / `…08`, and
        the "L2-only member" was the slot-0 `j _start` behind the FT.

        Built here as exactly that shape: slot 0 resident in BOTH arrays as a
        DirectUncond (so §2.4 forces it taken and it would BE the L2 terminal),
        the FT issued from slot 4.  Without the filter the L2 terminal is slot 0
        and the provisional is slot 6 — a false shape retry — and slot 0 also
        counts as a brand-new member.
        """
        b = build()
        arm_window(b)
        arm_both(b, WBASE, TGT_EXTRA, br_type=BranchType.DirectUncond)
        settle(b, extra=1)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["retry_shape"] == 0, (
            "a record BEHIND this FT's start PC moved the L2 terminal: the "
            "compare is reading the whole window where the FT is only its "
            f"forward part; {perf}"
        )
        assert (
            perf["l2_new_members"] == 0
        ), "the behind-start record was counted as a new member of this FT"
        assert perf["retry_total"] == 0, perf

    def test_the_l2_triple_applies_step_4bs_demote_too(self):
        """step 4b demotes a taken terminal with no target — `{terminal >= 0,
        pred_target = NO_PRED_TARGET}` is not a prediction.  It runs on the
        provisional leg, and `_end_pc_of` is then evaluated on the demoted value,
        so a targetless provisional triple is `(-1, window edge, 0)`.

        The same record read by the L2 leg must demote the same way, or the
        compare censuses the demote as a disagreement.  Measured on `jalr`: all
        three events were an `IndirectUncond` (br_type 7) whose target reads back
        0 — the null pool slot a metadata-only record holds — identical in L1 and
        L2 and demoted on one side only.

        Built here as a slot-0 IndirectUncond with target 0, in BOTH arrays, in
        the provisional record list, with the FT issued from the window START so
        it is unambiguously a member of this FT.  Both stages must land on the
        same not-taken triple.
        """
        b = build()
        arm_window(b)
        arm_both(b, WBASE, 0, br_type=BranchType.IndirectUncond)
        settle(b, extra=1)
        drive(
            b,
            start_pc=WBASE,
            records=[
                mk_rec(
                    0,
                    target=0,
                    br_type=BranchType.IndirectUncond,
                    is_indirect=True,
                    is_uncond=True,
                ),
                mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
                mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
            ],
        )
        settle(b)
        perf = perf_of(b)
        assert perf["retry_shape"] == 0, (
            "the L2 triple kept a target-less terminal the provisional leg "
            f"demoted: {perf}"
        )
        assert perf["retry_total"] == 0, perf


# ======================================================================
# 3. THE TARGET REASON
# ======================================================================


class TestTargetReason:
    def test_a_different_btb_target_for_the_same_terminal_is_the_target_reason(
        self,
    ):
        """§3.9: "the only non-shape difference is a target for the same
        terminal".  Both arrays terminal at slot 6; L2's record carries a
        different address."""
        b = build()
        arm_window(b)
        install(dut_l2(b), KEY_TERMINAL, TGT_TERMINAL_L2)
        settle(b, extra=1)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["retry_shape"] == 0, perf
        assert perf["retry_target"] == 1, perf
        assert perf["retry_total"] == 1, perf

    def test_a_returns_target_is_not_the_l2_stages_to_answer(self):
        """§1.8's array rows name BTB-L2 and cPred-L2; the RAS and iPred are
        single-stage.  A return terminal's target is therefore not information L2
        owns, and claiming a target difference from it would be the second lookup
        §3.9 rules out.  L2's record for the SAME return slot carries a different
        address, and `retry_target` must still read 0."""
        b = build()
        arm_window(b)
        install(
            dut_l2(b),
            KEY_TERMINAL,
            TGT_TERMINAL_L2,
            br_type=BranchType.Return,
        )
        settle(b, extra=1)
        drive(
            b,
            records=[
                mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
                mk_rec(
                    SLOT_TERMINAL,
                    target=TGT_TERMINAL,
                    br_type=BranchType.Return,
                    is_return=True,
                ),
            ],
        )
        settle(b)
        perf = perf_of(b)
        assert perf["retry_target"] == 0, (
            "a target the L2 stage cannot answer was counted as a target "
            f"difference: {perf}"
        )


# ======================================================================
# 4. THE COMPARE CONSUMES NOTHING — and is dark when the transport is off
# ======================================================================


class TestCompareConsumesNothing:
    """Renamed in intent by 2A.6 T7b B2b, kept as one class so T7a's coverage
    stays legible: the two pins that asserted "the compare consumes NOTHING"
    asserted a law B2b was written to RETIRE, and they now pin its replacement
    cause-for-cause rather than being deleted. `test_the_transport_dark_...`
    below is unchanged: with `L2Enable=false` there is still no finalize stage
    and so still no compare at all.
    """

    def test_an_agreeing_window_emits_the_provisional_triple_bit_for_bit(self):
        """T7a's stop line, restated to what survives B2b: the emit NEVER corrects
        a triple. A disagreeing window is no longer emitted with a stale triple —
        it is not emitted at all (the next pin) — so an emitted record is still
        exactly the one stage 1 carried."""
        b = build()
        arm_window(b)
        resp = drive(b)
        settle(b, extra=2)
        assert resp.terminal_idx == 1, resp
        rec = b.finalized_record(0)
        assert rec is not None and rec.valid
        assert rec.terminal_idx == resp.terminal_idx
        assert rec.end_pc == resp.end_pc
        assert rec.pred_target == resp.pred_target, (
            "the finalized record was corrected by the L2 answer — finalize "
            "re-derives nothing (§3.9); a disagreement must show up as NO "
            "record, not as a rewritten one"
        )
        assert perf_of(b)["retry_shape"] == 0

    def test_a_shape_retry_emits_nothing_and_kills_the_window(self):
        """§3.9's RETRY line in one pin: the disagreeing window allocates nothing,
        emits nothing, leaves no record in the skid, and pays a void — and the
        disagreement is REPAIRED rather than merely counted, which is the whole
        difference between this and T7a's census.

        The repair is what makes this a convergence claim and not a loop claim:
        `retry_fill_cpred >= 1` says L2's cell was installed into L1, so the
        re-entered stage 1 reads the vetoed direction and agrees. Measured on the
        unbanked-shipped `median` bed, that is what turned 495 repeated
        disagreements into 269 that each finished."""
        b = build()
        k_int, _k_term = arm_window(b)
        seed_l2(b, k_int, STRONG_TAKEN)
        settle(b, extra=0)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["retry_shape"] == 1, perf
        assert perf["finalize_count"] == 0, (
            "a vetoed window finalized — §3.9 puts the compare ABOVE the "
            "allocation and the emit, so this is the retry failing to return"
        )
        assert b.finalized_record(0) is None, (
            "the skid holds a record for a window §3.9 killed; BAC would insert "
            "a path the L2 stage vetoed"
        )
        assert (
            perf["voided_count"] >= 1 and perf["void_retry"] >= 1
        ), f"the kill set ran without paying its census: {perf}"
        assert perf["voided_count"] == (
            perf["void_squash"] + perf["void_retry"]
        ), (
            "`voided_count` is the sum of the two causes and nothing else: a "
            "kill that lands in only one of the three columns makes the "
            "transport law `accept == finalize + voided + live` unfalsifiable"
        )
        assert perf["provisional_alloc"] == 0, perf
        assert perf["retry_fill_cpred"] >= 1, (
            "the retry repaired NOTHING on the counter table, so the re-entered "
            "stage 1 reads the same cells and retries forever — measured, this "
            "is the leg that fires at shipped capacity"
        )
        assert perf["retry_fill_btb"] >= 1, (
            "§3.9's fill is independent of the retry decision, and a retry that "
            "skips it re-probes an array that still lacks the record"
        )
        pulse = b.retry_pending(0)
        assert pulse is not None and pulse.window_base == (
            WBASE
        ), f"§1.8's retry payload did not name this window: {pulse}"

    def test_the_transport_dark_increments_none_of_it(self):
        """With `L2Enable=false` there is no finalize stage, so no compare.  The
        keys still exist (the census surface is configuration-independent) and
        every one of them reads 0."""
        b = build(cfg_l2_enable=False)
        # One array only: with the transport dark there IS no `s.l2`, which is
        # itself part of the claim (the whole finalize stage is absent).
        install(b.btb, KEY_INTERIOR, TGT_INTERIOR)
        install(b.btb, KEY_TERMINAL, TGT_TERMINAL)
        settle(b, extra=1)
        seed_l1(b, KEY_INTERIOR, STRONG_NT)
        seed_l1(b, KEY_TERMINAL, STRONG_TAKEN)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert all(perf[k] == 0 for k in REASONS), perf
        assert (
            perf["predicted_ft"] > 0
        ), "the dark run predicted nothing, so the zeros above prove nothing"


# ======================================================================
# 5. TEETH
# ======================================================================


class TestCompareHasTeeth:
    def test_blinding_the_l2_probe_to_an_empty_window_abstains_and_emits(self):
        """2A.7e RESTATES this file's mutation pin. The mutation is the same — the
        L2 probe comes back with no records — the LAW is not.

        Before 2A.7e an empty L2 window was the no-terminal triple, so any
        provisional terminal was a shape disagreement and the window vetoed forever:
        measured at L1 8 / L2 4 ways, 6,551 shape retries that performed ZERO fills
        of either array, no halt. An L2 that carries nothing for a window now
        ABSTAINS: stage 1's own triple is adopted, no compare runs, and the window
        FINALIZES. That is the halting property, and it is pinned here by asserting
        the emit rather than the veto.

        The mutation still has teeth: `cpred_l2_reads` is 0 and the compare count is
        0, so a model that quietly consulted L1's counters for the L2 triple would
        report a comparison it never made.
        """
        b = build()
        arm_window(b)
        real = list(b.l2_window_req_caller)

        def make_empty(fn):
            def neutered(req):
                resp = fn(req)
                resp.count = 0
                return resp

            return neutered

        b.l2_window_req_caller = [make_empty(fn) for fn in real]
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["cpred_l2_reads"] == 0, perf
        assert perf["triple_compared"] == 0, (
            "an abstaining L2 still reached the compare — the arm that decides "
            "abstention is not the arm that compares"
        )
        assert (
            perf["l2_abstain_fallback"] == 1
        ), "the L2 miss was not counted as an abstention"
        assert perf["retry_total"] == 0, (
            "an empty L2 answer vetoed again: the pre-2A.7e law is back, and with "
            "it the unreparable-shape livelock"
        )
        assert (
            perf["finalize_count"] == 1
        ), "the window neither emitted nor retried — it vanished"
        assert (
            perf["triple_compared"] + perf["l2_abstain_fallback"]
            == perf["finalize_count"] + perf["retry_total"]
        ), perf

    def test_blinding_the_l2_probe_to_a_shorter_answer_still_vetoes(self):
        """Non-vacuity for the pin above, and the reason it is not a softening: the
        compare still consumes L2's window answer whenever L2 ANSWERS.

        Same mutation site, one notch different: L2 keeps its first member (the
        interior one, seeded not-taken) and drops the terminal. That is a member-set
        difference, not an abstention, so the shape veto must still fire and the
        window must still NOT finalize.
        """
        b = build()
        arm_window(b)
        real = list(b.l2_window_req_caller)

        def make_short(fn):
            def neutered(req):
                resp = fn(req)
                if resp.count > 1:
                    resp.count = 1
                return resp

            return neutered

        b.l2_window_req_caller = [make_short(fn) for fn in real]
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert (
            perf["l2_abstain_fallback"] == 0
        ), "a one-member L2 answer is an answer, not an abstention"
        assert perf["triple_compared"] == 1, perf
        assert perf["retry_shape"] == 1, (
            "L2 answered with a different member set and the compare found no "
            "difference — it is not reading the L2 window answer"
        )
        assert perf["finalize_count"] == 0, (
            "a veto must spend nothing (2A.6 T7b B2b's order: the compare sits "
            "above the entry verdict)"
        )

    def test_every_conditional_member_is_read_and_nothing_else_is(self):
        """The other direction of the tautology trap: with BOTH tables seeded
        identically the compare reads 0, so a model that silently consulted L1's
        counters for the L2 triple would pass every disagreement pin above.
        `cpred_l2_reads` is what separates them — one read per CONDITIONAL member
        and no read for a forced-taken class (§2.4), so 3 here, not 1 (a
        terminal-only stage) and not 4 (a class-blind stage)."""
        b = build()
        arm_window(b)
        install(dut_l2(b), KEY_EXTRA, TGT_EXTRA, br_type=BranchType.DirectCond)
        seed_l2(b, KEY_EXTRA, STRONG_NT)
        settle(b, extra=1)
        drive(b)
        settle(b)
        perf = perf_of(b)
        assert perf["cpred_l2_reads"] == 3, perf
        assert perf["retry_total"] == 0, perf


def dut_l2(dut):
    """The DUT's L2 array, spelled once, so each pin makes it obvious which
    array it is mutating."""
    return dut.l2

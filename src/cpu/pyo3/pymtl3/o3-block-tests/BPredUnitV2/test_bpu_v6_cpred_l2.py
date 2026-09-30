"""BPredUnitV2CL — 2A.4' T6: cPred-L2, the second direction stage.

Spec: BPredUnit_CL_v2_Block_Spec.md §1.6.2 (the counter-index rule and the slot
fold), §1.8 (the arrays row: "cPred-L2 = selectable {gshare, TAGE} and it vets
EVERY BTB-resident member of the window"; and the stage law — stage 1 answers
from L1, finalize is where the L2 result exists), §3.9 (finalize's order and the
write priority), §7 (`cpred_table_ports`: 1R1W, read-first, collisions counted
not asserted), §7.1 (`cPred_L2_type`).
ADR: 0049 §10 (S15 per-member vetting; conflict-freeness engineered away, not
arbitrated — the bank bit from the PC's 2-byte slot field, folded path history
XORed only into index bits ABOVE it; S16 provider/alternate) and §11 (TAGE is
phase 2B).
Plan: 2026-09-28-plan-2a-l1-l2-transport.md §T6 points 1-6, and the RULING
RECEIVED 2026-09-30 under point 5 (the resolve trains BOTH counter tables; a
collision follows §3.9's port priority with a COUNTED drop).

WHAT THIS PACKAGE DELIBERATELY DOES NOT PIN — and a test must not "find":
  * no retry, no `RETRY`, no `front` restore, no compare-driven control change.
    The L2 direction answer is READ, CENSUSED and STORED; §3.9's triple compare
    that consumes it is the next package (T7).  Every "nothing changed" pin below
    is that law, not a tautology: the emitted finalized record must still carry
    the PROVISIONAL triple even when `member_disagreements` just moved.
  * the H0-reader rule and I1 are NOT re-derived here; they are configuration-
    independent and pinned elsewhere.  What is pinned is that the L2 read uses
    the record's CARRIED image.

Index rules are recomputed LOCALLY (never read back from the DUT), so a drift in
the model's hash fails a pin instead of becoming a tautology — the rule this
file's own sibling `test_bpu_v2_resolve_train.py` states and follows.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2  # noqa: E402
from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    SLOT_FOLD_MASK,
    slot_fold_for,
)
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpred_unit_v2_cl import mk_rec, predict  # noqa: E402
from test_bpu_v2_resolve_train import resolve_only  # noqa: E402

WBASE = 0x1000
#: The two members of the vetting window: absolute 2-byte slots of ONE window
#: (§1.2: `pc = wbase + 2*offset`).  Slot 4 is the INTERIOR member and slot 6 the
#: nominated terminal — the shape ADR-0049 §10/S15 says must be expressible,
#: because only an interior member flipping to taken changes the terminal.
SLOT_INTERIOR = 4
SLOT_TERMINAL = 6
PC_INTERIOR = WBASE + 2 * SLOT_INTERIOR
PC_TERMINAL = WBASE + 2 * SLOT_TERMINAL
TGT_INTERIOR = 0x9000
TGT_TERMINAL = 0xB000

STRONG_TAKEN = 3
STRONG_NT = 0
#: The test geometry: a 256-entry cPred-L1 and a 512-entry, TWO-BANK cPred-L2.
#: Both powers of two, both larger than the bank count, so `slot_fold_for` is
#: non-zero for each (§1.6.2's oddness argument).
L1_COUNTERS = 256
L2_COUNTERS = 512
L2_BANKS = 2
INST_SHIFT = 2


def build(**over):
    """A cPred-L2-armed BPU at the block-test geometry."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL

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
    dut = BPredUnitV2CL(**cfg)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def settle(dut, extra=2):
    """Advance past the window's finalize (`bound` in the ring, +1 for the
    committed view, +`extra` for install/counter visibility)."""
    for _ in range(dut._cfg_inflight_bound + extra):
        dut.sim_tick()


def last2byte_key(pc, inst_size):
    """§1.6.2 / ADR-0018: `(pc + sz - 1) & ~1`, `inst_size` the 0/1 enum."""
    sz = 4 if inst_size else 2
    return (pc + sz - 1) & ~1


def l1_index(key, ghr, num_counters=L1_COUNTERS):
    """§1.6.2's UNBANKED rule, recomputed for the L1 table."""
    group = key >> INST_SHIFT
    if (key >> 1) & 1:
        group ^= SLOT_FOLD_MASK % num_counters
    return (group ^ ghr) % num_counters


def l2_index(key, ghr, num_counters=L2_COUNTERS, num_banks=L2_BANKS):
    """§10/S21b's BANKED rule, recomputed: the bank field is the PC's 2-byte
    slot field ALONE, and the group/fold/history are applied strictly ABOVE it.

    `slot_fold_for()` is IMPORTED from the contract, not re-derived — the same
    function both engines are required to use (§1.6.2: "the contract is the
    arbiter of the rule, not the two files").
    """
    bank_bits = num_banks.bit_length() - 1
    bank_mask = num_banks - 1
    group = key >> INST_SHIFT
    if (key >> 1) & 1:
        group ^= slot_fold_for(num_counters)
    h = group ^ ghr
    bank = (key >> 1) & bank_mask
    above = h % (num_counters >> bank_bits)
    return (above << bank_bits) | bank


def l2_index_fold_at_bank_bit(key, ghr, num_counters=L2_COUNTERS):
    """The COUNTEREXAMPLE: the same rule with the fold allowed to touch the bank
    bit.  Not a configuration — a number this file compares the real rule
    against, because "conflict-freeness is structural" only means something if
    the non-structural alternative is shown to collide.  The fold applies exactly
    when `key[1]` is set, so letting it reach bit 0 flips the bank of precisely
    the odd-slot member and puts the co-located pair back in ONE bank."""
    bank_mask = L2_BANKS - 1
    group = key >> INST_SHIFT
    fold = slot_fold_for(num_counters) if (key >> 1) & 1 else 0
    h = group ^ fold ^ ghr
    bank = ((key >> 1) & bank_mask) ^ (fold & bank_mask)
    above = h % (num_counters >> 1)
    return (above << 1) | bank


def seed_l1(dut, key, value, ghr=0):
    """One L1 counter, in BOTH register images (a lone `_state_*` write is
    overwritten next tick by the shadow)."""
    i = l1_index(key, ghr)
    dut.cpred._state_counters[i] = value
    dut.cpred._next_counters[i] = value


def seed_l2(dut, key, value, ghr=0):
    """One L2 counter, both images, at the LOCAL banked rule — so a model that
    hashed differently reads a cell this function never seeded."""
    i = l2_index(key, ghr)
    dut.cpred_l2._state_counters[i] = value
    dut.cpred_l2._next_counters[i] = value


def install(array, pc, target, inst_size=1, br_type=BranchType.DirectCond):
    """Put ONE record into ONE array through that array's own install port."""
    req = BTBUpdateReqV2(
        valid=True,
        pc=pc,
        target=target,
        tid=0,
        br_type=int(br_type),
        is_call=False,
        is_return=False,
        is_indirect=False,
        is_uncond=False,
        inst_size=inst_size,
    )
    assert array.update_req.rdy(), "the install buffer of the seeded array"
    array.update_req(req)


def install_both(dut, pc, target, **over):
    """The SAME record in L1 and L2 — the state a resolved, dual-installed
    branch is actually in (T5 point 3), and the only state in which a
    per-member DIRECTION disagreement is distinguishable from a BTB-shape
    difference."""
    install(dut.btb, pc, target, **over)
    install(dut.l2, pc, target, **over)


def vet_read_spy(dut):
    """Record every (key, image) the finalize stage sends to cPred-L2.

    The set of keys is the statement "EVERY member was vetted": the census
    counter alone cannot tell 2 reads of the terminal from 1 read of the terminal
    plus 1 read of the interior member if both happen to be 2.
    """
    seen = []
    real = dut.cpred_l2_counter_at

    def spy(key, ghr):
        seen.append((key, ghr))
        return real(key, ghr)

    dut.cpred_l2_counter_at = spy
    return seen


def arm_window(dut, interior_taken_l1=False, terminal_taken_l1=True):
    """The canonical two-member window: both members resident in BOTH arrays,
    L1 calling the interior one NOT-taken and the terminal one taken, and the
    counters seeded to say exactly that.

    Returns the two keys.
    """
    k_int = last2byte_key(PC_INTERIOR, 1)
    k_term = last2byte_key(PC_TERMINAL, 1)
    install_both(dut, PC_INTERIOR, TGT_INTERIOR)
    install_both(dut, PC_TERMINAL, TGT_TERMINAL)
    settle(dut, extra=1)
    seed_l1(dut, k_int, STRONG_TAKEN if interior_taken_l1 else STRONG_NT)
    seed_l1(dut, k_term, STRONG_TAKEN if terminal_taken_l1 else STRONG_NT)
    seed_l2(dut, k_int, STRONG_TAKEN if interior_taken_l1 else STRONG_NT)
    seed_l2(dut, k_term, STRONG_TAKEN if terminal_taken_l1 else STRONG_NT)
    settle(dut, extra=0)
    return k_int, k_term


def census(dut, *names):
    perf = dut.get_perf()
    return tuple(perf[n] for n in names)


# ======================================================================
# 1. `cfg_cpred_l2_type` — the selection surface, and TAGE refusing
# ======================================================================


class TestCpredL2TypeSelection:
    def test_default_is_gshare(self):
        b = build()
        assert b.cfg_cpred_l2_type == "gshare"

    def test_age_that_raises_and_never_falls_back(self):
        """T6 point 1: `TAGE` must RAISE "implemented in phase 2B".  A silent
        fallback to a larger gshare table would make a run read TAGE numbers off
        a table that is not TAGE, and no census could tell."""
        from o3.bpred_unit_v2_cl import BPredUnitV2CL

        with pytest.raises(ValueError, match="implemented in phase 2B"):
            dut = BPredUnitV2CL(cfg_cpred_l2_type="TAGE")
            dut.apply(DefaultPassGroup())

    def test_tage_raises_even_with_the_transport_dark(self):
        """The knob is validated unconditionally, like `cfg_cpred_type`: a guard
        that only fires when something else is enabled is a guard no composed
        run has ever exercised."""
        from o3.bpred_unit_v2_cl import BPredUnitV2CL

        with pytest.raises(ValueError, match="implemented in phase 2B"):
            dut = BPredUnitV2CL(cfg_l2_enable=False, cfg_cpred_l2_type="TAGE")
            dut.apply(DefaultPassGroup())

    def test_an_unknown_type_raises_naming_the_legal_set(self):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL

        with pytest.raises(ValueError, match="unsupported cfg_cpred_l2_type"):
            dut = BPredUnitV2CL(cfg_cpred_l2_type="perceptron")
            dut.apply(DefaultPassGroup())

    def test_bimodal_is_a_legal_l2_engine(self):
        """The knob is TOTAL over {gshare, bimodal}, not accidentally
        single-valued."""
        b = build(cfg_cpred_l2_type="bimodal")
        assert type(b.cpred_l2).__name__ == "BimodalV2CL"


# ======================================================================
# 2. ONE LIST OF IMAGES, TWO READERS
# ======================================================================


class TestCheckpointsAreShared:
    def test_cpred_l2_owns_no_checkpoint_list(self):
        b = build()
        assert b.cpred_l2.chkpt is None, (
            "T6 point 2: the L2 stage must not carry a second StorageManager. "
            "A duplicated list would be a second parallel checkpoint chain — "
            "allocations the BPU never makes, and images that can drift from "
            "the owner's with nothing to reconcile them."
        )
        assert not hasattr(b.cpred_l2, "chkpt_alloc"), (
            "a shared reader exposes NO alloc port: the one allocation site in "
            "this block is `_alloc_pair`, and it spends one pair per row"
        )
        assert b.cpred.chkpt is not None, "the L1 cPred keeps ownership"

    def test_both_readers_resolve_the_same_index_to_the_same_image(self):
        """The sharing is not cosmetic: the value the L2 table trains at IS the
        value the L1 table trained at (I1 / the H0-reader rule), by identity of
        the list rather than by a copy."""
        b = build()
        install_both(b, PC_TERMINAL, TGT_TERMINAL)
        predict(b, WBASE + 2 * SLOT_TERMINAL, [mk_rec(SLOT_TERMINAL)])
        settle(b)
        row_idx = b._state_cur_bb_idx[0]
        assert row_idx >= 0, "the window finalized and allocated a row"
        row = b.hist_get_by_index(row_idx)
        ck = row["ckpt_idx"]
        assert b.cpred.chkpt_ghr_at(0, ck) is not None
        assert b.cpred_l2.chkpt_ghr_at(0, ck) == b.cpred.chkpt_ghr_at(0, ck), (
            "the two readers must not disagree about the H0 of one row"
        )

    def test_one_row_spends_exactly_one_checkpoint(self):
        """`CkDepth = BBRowDepth`, 1:1 (§7).  A second list would show up here
        as a second allocation per row."""
        b = build()
        before = b.cpred.checkpoint_count(0)
        install_both(b, PC_TERMINAL, TGT_TERMINAL)
        predict(b, WBASE + 2 * SLOT_TERMINAL, [mk_rec(SLOT_TERMINAL)])
        settle(b)
        after = b.cpred.checkpoint_count(0)
        assert after - before == 1, (
            f"one member-bearing window must spend one checkpoint (got "
            f"{before} -> {after}); a second list would spend two"
        )


# ======================================================================
# 3. THE READ IS AT FINALIZE, NOT AT ACCEPT
# ======================================================================


class TestReadIsAtFinalize:
    def test_accept_issues_no_l2_direction_read(self):
        """§1.8: stage 1 answers the window it was asked about, from L1."""
        b = build()
        k_int, k_term = arm_window(b)
        seen = vet_read_spy(b)
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        assert seen == [], (
            "T6 point 3: cPred-L2 was read at ACCEPT. The accept leg answers "
            "from L1; an accept-time L2 read is a different (and wrong) stage."
        )
        assert b.get_perf()["cpred_l2_reads"] == 0
        assert k_int != k_term

    def test_the_read_appears_only_once_the_window_finalizes(self):
        b = build()
        arm_window(b)
        seen = vet_read_spy(b)
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        # Age the ring to the bound: NOT yet due, so still no read.
        for _ in range(b._cfg_inflight_bound - 1):
            b.sim_tick()
        assert seen == [], "the window is still in flight; finalize has not run"
        b.sim_tick()  # the due cycle: finalize reads and emits
        assert len(seen) > 0, (
            "the L2 direction read never happened at finalize — the stage would "
            "be a table nothing consults, the dead surface T5 was sequenced to "
            "avoid"
        )
        settle(b, extra=1)
        assert b.get_perf()["cpred_l2_reads"] == len(seen)

    def test_the_read_uses_the_records_carried_image_not_a_live_register(self):
        """T6 point 3: "using the in-flight record's carried `tag_image`" — the
        H0-reader rule and I1 unchanged.  A read at the LIVE register would
        measure the pipeline's depth instead of the window's own history, so this
        pins BOTH halves: every read used the image stage 1 snapshotted, AND that
        image is provably not the live register at finalize (this window pushes
        one 0 bit and one 1 bit, so the two differ)."""
        b = build()
        arm_window(b)
        seen = vet_read_spy(b)
        carried = b.cpred.curr_ghr(0)
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        assert len(seen) == 2
        live_at_finalize = b.cpred.curr_ghr(0)
        assert live_at_finalize != carried, (
            "precondition of the pin: the window must actually advance the live "
            "register, or 'not a live read' and 'a live read' are the same claim"
        )
        for _key, image in seen:
            assert image == carried, (
                f"a vetting read used image {image} instead of the carried H0 "
                f"{carried} (live register at finalize: {live_at_finalize})"
            )


# ======================================================================
# 4. EVERY BTB-RESIDENT MEMBER IS VETTED  (S15)
# ======================================================================


class TestPerMemberVetting:
    def _vet_two_members(self):
        b = build()
        arm_window(b)  # L1: interior NT, terminal taken -> L2 agrees
        seen = vet_read_spy(b)
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        keys_read = {k for k, _g in seen}
        return b, keys_read

    def test_both_members_are_read_not_just_the_nominated_terminal(self):
        b, keys_read = self._vet_two_members()
        k_int = last2byte_key(PC_INTERIOR, 1)
        k_term = last2byte_key(PC_TERMINAL, 1)
        assert keys_read == {k_int, k_term}, (
            "T6 point 3 / ADR-0049 §10 (S15): the L2 stage must predict EVERY "
            "BTB-resident member of the window. Reading only the terminal is "
            "not a subset of this mechanism, it is a weaker one — an interior "
            "member flipping to taken CHANGES the terminal, which is the whole "
            "point of vetting per member."
        )
        assert b.get_perf()["cpred_l2_reads"] == 2
        # Sanity: the terminal of this window is the LATER member, so the
        # interior one is not reachable by a terminal-only scheme.
        assert b.get_perf()["member_disagreements"] == 0, (
            "with the two tables seeded to AGREE there must be no disagreement; "
            "a non-zero here means the census is not comparing directions"
        )

    def test_interior_member_disagreement_is_counted(self):
        """THE non-vacuity case, at block level: an interior member whose L2
        direction differs from the provisional L1 answer."""
        b = build()
        k_int, _k_term = arm_window(b)  # L1 interior = NOT-taken
        seed_l2(b, k_int, STRONG_TAKEN)  # L2 alone says taken
        settle(b, extra=0)
        reads0, dis0 = census(b, "cpred_l2_reads", "member_disagreements")
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        reads1, dis1 = census(b, "cpred_l2_reads", "member_disagreements")
        assert reads1 > reads0
        assert dis1 == dis0 + 1, (
            f"the interior flip was not vetted (disagreements {dis0} -> {dis1})"
        )

    def test_the_disagreement_changes_no_control_flow(self):
        """T6 point 6 / the package's own stop line: the answer is read,
        censused and STORED, and NOTHING consumes it yet.  The emitted record
        must still carry the PROVISIONAL triple even though the L2 just said
        otherwise about the interior member."""
        b = build()
        k_int, k_term = arm_window(b)
        seed_l2(b, k_int, STRONG_TAKEN)
        seed_l2(b, k_term, STRONG_TAKEN)
        settle(b, extra=0)
        resp = predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=2)
        rec = b.finalized_record(0) if hasattr(b, "finalized_record") else None
        assert resp.terminal_idx == 1, (
            "the provisional terminal must be L1's answer (interior NT, "
            "terminal taken): the L2 vetting may not have moved it"
        )
        if rec is not None and getattr(rec, "valid", False):
            assert rec.terminal_idx == 1
            assert rec.pred_target == TGT_TERMINAL
            assert rec.branch_taken is True
        assert b.get_perf()["member_disagreements"] >= 1, (
            "the disagreement must still be COUNTED while nothing consumes it"
        )

    def test_l2_only_member_is_not_a_direction_disagreement(self):
        """`l2_new_members` is kept APART from `member_disagreements`: a member
        L1 does not hold is a BTB-shape difference (T5's fill), not a direction
        table disagreeing, and merging them would let a fill discrepancy
        masquerade as the accuracy signal T6 exists to read."""
        b = build()
        k_int, _k_term = arm_window(b)  # both arrays seeded to agree first
        # Now make the interior member L2-ONLY: install it into L2 and not L1,
        # and let its L2 counter say TAKEN.  If the vetting counted "L1 never
        # marked this slot" as a direction disagreement, this would raise
        # `member_disagreements` for a pure shape difference.
        install(b.l2, PC_INTERIOR, TGT_INTERIOR)
        seed_l2(b, k_int, STRONG_TAKEN)
        settle(b, extra=1)
        before = census(b, "member_disagreements", "l2_new_members")
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        dis, newm = census(b, "member_disagreements", "l2_new_members")
        assert dis == before[0], (
            f"a member L1 does not hold was counted as a DIRECTION disagreement "
            f"({before[0]} -> {dis}); it belongs in `l2_new_members`"
        )
        assert newm == before[1] + 1, (
            f"the L2-only member was not counted as a new member "
            f"({before[1]} -> {newm})"
        )


# ======================================================================
# 5. CONFLICT-FREENESS IS STRUCTURAL  (§10 / S21b)
# ======================================================================


class TestFoldIsAboveTheBankBit:
    def test_the_model_matches_the_local_banked_rule(self):
        """A drift between the model's hash and §10's rule fails here — every
        other pin in this file seeds by the LOCAL rule, so this is what stops
        the whole class from becoming a tautology."""
        b = build()
        for g in range(0, 4096, 4):
            for slot in (0, 2):
                key = (g + slot) & ~1
                for ghr in (0, 1, 7, 0xAA):
                    assert b.cpred_l2._counter_index(key, ghr) == l2_index(
                        key, ghr
                    ), f"index drift at key={key:#x} ghr={ghr:#x}"

    def test_a_colocated_pair_never_shares_a_bank(self):
        """The two branches of ONE 4-byte group: bank 0 and bank 1, by
        construction — §10: "conflicts are engineered away, not arbitrated"."""
        b = build()
        for g in range(0x1000, 0x1400, 4):
            for ghr in (0, 3, 0x55):
                i0 = b.cpred_l2._counter_index(g, ghr)
                i1 = b.cpred_l2._counter_index(g + 2, ghr)
                assert (i0 & 1) != (i1 & 1), (
                    f"co-located pair {g:#x}/{g + 2:#x} landed in bank "
                    f"{i0 & 1} — the batch read of one window would collide"
                )

    def test_the_bank_is_a_pure_function_of_the_pc(self):
        """No value of the path history or of the fold may move a member's bank,
        which is what "folded path history XORs only into index bits above it"
        means operationally."""
        b = build()
        for key in (0x1000, 0x1002, 0x1044, 0x1046):
            banks = {
                b.cpred_l2._counter_index(key, ghr) & 1 for ghr in range(256)
            }
            assert len(banks) == 1, (
                f"bank of key {key:#x} varies with the history: {banks}"
            )
            assert banks == {(key >> 1) & 1}, (
                f"bank of key {key:#x} is not its 2-byte slot field"
            )

    def test_the_same_pair_would_collide_if_the_fold_touched_the_bank_bits(
        self,
    ):
        """THE PIN the plan asks for: the counterexample must actually collide,
        or the property above is vacuous.  The fold is applied when `key[1]` is
        set, so letting it reach bit 0 flips the bank of exactly the odd-slot
        member and puts the pair back in one bank."""
        real_collisions = 0
        bad_collisions = 0
        for g in range(0x1000, 0x1400, 4):
            for ghr in (0, 3, 0x55):
                k0, k1 = g, g + 2
                if (k0 >> 1) & 1 == (k1 >> 1) & 1:
                    continue
                i0 = l2_index(k0, ghr)
                i1 = l2_index(k1, ghr)
                if (i0 & 1) == (i1 & 1):
                    real_collisions += 1
                j0 = l2_index_fold_at_bank_bit(k0, ghr)
                j1 = l2_index_fold_at_bank_bit(k1, ghr)
                if (j0 & 1) == (j1 & 1):
                    bad_collisions += 1
        assert real_collisions == 0, (
            f"{real_collisions}/N co-located pairs share a bank under the real "
            "rule — §10's structural conflict-freeness is not holding"
        )
        assert bad_collisions > 0, (
            "the fold-at-the-bank-bit counterexample did NOT collide, so this "
            "pin proves nothing: check that the fold is odd and that slot 1 is "
            "the member the fold applies to"
        )

    def test_cpred_l1_keeps_the_unbanked_rule(self):
        """§1.6.2's rule for L1 is untouched by T6 — the bank partition is the
        L2 stage's law, and `banks == 1` must reduce to the original expression
        bit-for-bit (that reduction is why the L2-off gate is byte-identical)."""
        b = build()
        assert b.cpred._cfg_bank_bits == 0
        for g in range(0x1000, 0x1100, 4):
            for slot in (0, 2):
                key = g + slot
                for ghr in (0, 5, 0x91):
                    group = key >> INST_SHIFT
                    if (key >> 1) & 1:
                        group ^= SLOT_FOLD_MASK % L1_COUNTERS
                    assert b.cpred._counter_index(key, ghr) == (
                        (group ^ ghr) % L1_COUNTERS
                    )


# ======================================================================
# 6. THE RULING: THE RESOLVE TRAINS BOTH TABLES, A DROP IS COUNTED
# ======================================================================


class TestResolveTrainsBothTables:
    def _one_resolve(self, b, taken=True):
        """Allocate a row for one window, then resolve its branch (§3.8)."""
        install_both(b, PC_TERMINAL, TGT_TERMINAL)
        predict(b, WBASE + 2 * SLOT_TERMINAL, [mk_rec(SLOT_TERMINAL)])
        settle(b)
        row_idx = b._state_cur_bb_idx[0]
        seed_l1(b, last2byte_key(PC_TERMINAL, 1), STRONG_NT)
        seed_l2(b, last2byte_key(PC_TERMINAL, 1), STRONG_NT)
        settle(b, extra=0)
        resolve_only(b, row_idx, PC_TERMINAL, target=TGT_TERMINAL, taken=taken)
        settle(b)
        return row_idx

    def test_both_tables_move_on_one_resolve(self):
        b = build()
        self._one_resolve(b, taken=True)
        key = last2byte_key(PC_TERMINAL, 1)
        assert b.get_perf()["cpred_l1_train_writes"] == 1
        assert b.get_perf()["cpred_l2_train_writes"] == 1, (
            "RULING 2026-09-30: the resolve trains BOTH counter tables at every "
            "resolve. An L2 table that stays stale against the committed path "
            "makes L1/L2 disagree for a reason the model introduced."
        )
        assert b.cpred._state_counters[l1_index(key, 0)] > STRONG_NT, (
            "the L1 counter did not move"
        )
        assert (
            b.cpred_l2._state_counters[l2_index(key, 0)] > STRONG_NT
        ), "the L2 counter did not move"
        assert b.get_perf()["cpred_train_pair_skew"] == 0

    def test_a_single_table_reach_counts_the_drop(self):
        """The ruling's consequence (a): a resolve that reaches only ONE table
        must COUNT the drop, never silently skew the pair."""
        b = build()
        # Force the L2 table's write port to be unavailable for this pass.  The
        # BPU polls the CALLER leg's `rdy()` — the same check T5's dual install
        # makes of `btb_update_req`/`l2_update_req`.
        b.cpred_l2_train_req.rdy = lambda: False
        self._one_resolve(b, taken=True)
        perf = b.get_perf()
        assert perf["cpred_l1_train_writes"] == 1, (
            "the L1 leg must still land — the pair is not atomic, the ruling "
            "says a collision is a counted drop, not a rollback"
        )
        assert perf["cpred_l2_train_writes"] == 0
        assert perf["cpred_l2_update_dropped"] == 1, (
            "the L2 drop went UNCOUNTED — the silent skew the ruling forbids"
        )
        assert perf["cpred_train_pair_skew"] == 1, (
            "a resolve that reached one table and not the other must be visible"
        )
        key = last2byte_key(PC_TERMINAL, 1)
        assert b.cpred_l2._state_counters[l2_index(key, 0)] == STRONG_NT, (
            "the dropped leg must not have written anyway"
        )

    def test_the_l1_leg_drop_is_also_counted(self):
        b = build()
        b.cpred_train_req.rdy = lambda: False
        self._one_resolve(b, taken=True)
        perf = b.get_perf()
        assert perf["cpred_l1_update_dropped"] == 1
        assert perf["cpred_l2_train_writes"] == 1
        assert perf["cpred_train_pair_skew"] == 1

    def test_one_train_write_per_table_per_cycle(self):
        """§7's `cpred_table_ports`: ONE batch read plus ONE train write per
        table per cycle, collisions counted not asserted.  With one resolve per
        cycle and one thread the claim never bites in a composed run, so the
        property is pinned by driving the exposed decision twice in one pass
        (the file's own convention for a rule the schedule cannot reach — cf.
        `s.alloc_entry_pair`, `s.check_ib`) and reading the TABLES, not the
        census: the second write to each table must simply not be there."""
        b = build()
        install_both(b, PC_TERMINAL, TGT_TERMINAL)
        predict(b, WBASE + 2 * SLOT_TERMINAL, [mk_rec(SLOT_TERMINAL)])
        settle(b)
        row = b.hist_get_by_index(b._state_cur_bb_idx[0])
        ck = row["ckpt_idx"]
        k1 = last2byte_key(PC_INTERIOR, 1)
        k2 = last2byte_key(PC_TERMINAL, 1)
        # Two trains, two DIFFERENT keys, one pass: only the first may reach
        # each table's single write port.
        b.train_both_tables(k1, True, ck)
        b.train_both_tables(k2, True, ck)
        settle(b)
        assert b.cpred._state_counters[l1_index(k1, 0)] == 1, (
            "the first train did not reach cPred-L1"
        )
        assert b.cpred._state_counters[l1_index(k2, 0)] == 0, (
            "cPred-L1 took a SECOND train write in one pass — §7's one-train "
            "write per table per cycle is not being enforced"
        )
        assert b.cpred_l2._state_counters[l2_index(k1, 0)] == 1, (
            "the first train did not reach cPred-L2"
        )
        assert b.cpred_l2._state_counters[l2_index(k2, 0)] == 0, (
            "cPred-L2 took a SECOND train write in one pass: the pair is written "
            "twice per table per cycle, which §7 does not have ports for"
        )

    def test_the_l2_table_trains_at_the_shared_image(self):
        """Both tables train at the RETAINED ROW's checkpoint (I1), and the
        shared list is what makes "both" mean the same history twice rather than
        two histories."""
        b = build()
        row_idx = self._one_resolve(b, taken=True)
        row = b.hist_get_by_index(row_idx)
        image = b.cpred.chkpt_ghr_at(0, row["ckpt_idx"])
        key = last2byte_key(PC_TERMINAL, 1)
        before = b.cpred_l2._state_counters[l2_index(key, image)]
        assert before > STRONG_NT, (
            "the L2 counter moved at the LOCAL image; if the model trained at a "
            "different history this cell would be untouched"
        )


# ======================================================================
# 7. THE ARMED CENSUS IS NON-VACUOUS, WITH ITS MUTATION
# ======================================================================


class TestMemberDisagreementsHasTeeth:
    """`member_disagreements > 0` is the acceptance number.  A census that is
    always 0 is dead code (plan T6), so each pin below names the thing that
    kills it."""

    def _run(self, flip_interior_in_l2):
        b = build()
        k_int, _k_term = arm_window(b)
        if flip_interior_in_l2:
            seed_l2(b, k_int, STRONG_TAKEN)
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        return b.get_perf()["member_disagreements"], b

    def test_agreeing_tables_yield_zero(self):
        assert self._run(False)[0] == 0, (
            "a non-zero disagreement count with the two tables seeded to agree "
            "means the census is comparing something other than directions"
        )

    def test_the_interior_flip_yields_exactly_one(self):
        assert self._run(True)[0] == 1, (
            "the interior member's L2 flip was not counted — per-member vetting "
            "is not firing"
        )

    def test_mutation_removing_the_l2_read_kills_the_census(self):
        """What kills it: no vetting reads, no disagreements.  Stated as a
        mutation so the number is known to depend on the mechanism, not on the
        geometry.  The neutered leg returns an EMPTY L2 window answer — which is
        exactly the state a run has when the probe is deleted, and the state the
        pre-T6 tree was in: `_vet_l2_members` sees no members, reads no counters
        and can disagree with nothing.  Note this is NOT the same as making the
        engine answer 0 for every cell: that would flip every L1-taken member and
        RAISE the count, which is why the mutation has to remove the member set
        rather than the values."""
        b = build()
        k_int, _k_term = arm_window(b)
        seed_l2(b, k_int, STRONG_TAKEN)
        settle(b, extra=0)

        real = b.l2_window_req_caller

        def neutered(req):
            resp = real(req)
            resp.count = 0
            return resp

        b.l2_window_req_caller = neutered
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        perf = b.get_perf()
        assert perf["cpred_l2_reads"] == 0, (
            "a vetting read happened against a neutered L2 window answer"
        )
        assert perf["member_disagreements"] == 0, (
            "the census moved without any L2 read behind it — it is not reading "
            "the second table"
        )

    def test_mutation_seeding_only_l1_leaves_a_terminal_only_scheme_indistinguishable(
        self,
    ):
        """The count that distinguishes per-member vetting from terminal-only
        vetting is `cpred_l2_reads`: 2 here, 1 for a terminal-only stage."""
        b = build()
        k_int, _k_term = arm_window(b)
        seed_l2(b, k_int, STRONG_TAKEN)
        settle(b, extra=0)
        predict(b, WBASE + 2 * SLOT_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        perf = b.get_perf()
        assert perf["cpred_l2_reads"] == 2, (
            "only the terminal was read; S15 requires every BTB-resident member"
        )
        assert perf["member_disagreements"] == 1

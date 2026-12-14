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

from o3.interfaces.bpu_btb_ifc_v2 import (  # noqa: E402
    BTBUpdateReqV2,
    last2byte_key,
)
from o3.interfaces.bpu_cpred_ifc_v2 import (  # noqa: E402
    SLOT_FOLD_MASK,
    bank_field,
    slot_fold_for,
)
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpred_unit_v2_cl import mk_rec, predict  # noqa: E402
from test_bpu_v2_resolve_train import resolve_only  # noqa: E402

WBASE = 0x1000
#: The two members of the vetting window: absolute 2-byte slots of ONE window.
#: Slot 4 is the INTERIOR member and slot 6 the nominated terminal — the shape
#: ADR-0049 §10/S15 says must be expressible, because only an interior member
#: flipping to taken changes the terminal.
SLOT_INTERIOR = 4
SLOT_TERMINAL = 6
#: BAC §0.2(1) (ADR-0051): a record's window slot IS its LAST-2-BYTE KEY's slot, so
#: `wbase + 2*slot` is the address the arrays index and the counters hash — and it is
#: NOT the branch's start. `PC_*` is the start: one slot below the key for a 4-byte
#: branch, which is what a resolve or corrective carries and what `last2byte_key`
#: converts back. A fixture that arms `PC_*` as if it were the key puts every record
#: one slot above the `mk_rec` payload beside it.
KEY_INTERIOR = WBASE + 2 * SLOT_INTERIOR
KEY_TERMINAL = WBASE + 2 * SLOT_TERMINAL
PC_INTERIOR = KEY_INTERIOR - 2
PC_TERMINAL = KEY_TERMINAL - 2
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
    """§10/S21b's BANKED rule as RULED 2026-10-03 (ADR-0050 D2): the bank field is
    the PC's 4-BYTE GROUP index ALONE, and the fold and history are applied
    strictly ABOVE it.

    It used to be `(key >> 1) & mask` — the 2-byte slot field. That bit is
    `key[1]`, the fold's own predicate, so the bank paid a hash bit to repeat a
    distinction the index already made; and for a 4-byte-aligned branch
    `key = (pc+3) & ~1 ≡ 2 (mod 4)`, so the slot index is always ODD and half the
    banks were unreachable on RVC-free code (`rv64ui-p-add` put all 25 vetting
    reads in bank 1 of 2). Measured, not argued — see ADR-0050's D2 section.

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
    bank = bank_field(key, num_banks, INST_SHIFT)
    above = h % (num_counters >> bank_bits)
    return (above << bank_bits) | bank


def l2_index_hash_in_bank_bit(key, ghr, num_counters=L2_COUNTERS):
    """The COUNTEREXAMPLE: the same rule with the HASH allowed to reach the bank
    field.  Not a configuration — a number this file compares the real rule
    against, because "the bank is a pure function of the PC" only means something
    if the non-PC alternative is shown to break it.

    Under the 2026-10-03 group rule the bank bits and the folded group field
    overlap at bit 0, so the fold term is no longer the safe way to demonstrate
    the hazard — taking the bank from the post-hash value is. Here `bank = h &
    mask` with `h = group ^ fold ^ ghr`, which is exactly what §10 forbids: two
    members of adjacent groups sharing a bank whenever the history says so, and a
    member CHANGING bank as the path history moves.
    """
    bank_mask = L2_BANKS - 1
    group = key >> INST_SHIFT
    fold = slot_fold_for(num_counters) if (key >> 1) & 1 else 0
    h = group ^ fold ^ ghr
    bank = h & bank_mask
    above = h >> 1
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


def install(array, key, target, br_type=BranchType.DirectCond):
    """Put ONE record into ONE array, addressed by its LAST-2-BYTE KEY.

    The key is `key_at(wbase, slot)` = `wbase + 2*slot` — the record stores no
    length (WP1b), so the slot address needs no conversion and there is no second
    convention to keep in step. #52: the port belongs to the bank that owns the key's
    window; at the default one bank that is the port this seed always used.
    """
    req = BTBUpdateReqV2(
        valid=True,
        key=key,
        target=target,
        tid=0,
        br_type=int(br_type),
        is_call=False,
        is_return=False,
        is_indirect=False,
        is_uncond=False,
    )
    bank = array.banks[array.bank_of(key)]
    assert bank.update_req.rdy(), "the install buffer of the seeded array"
    bank.update_req(req)


def install_both(dut, key, target, **over):
    """The SAME record in L1 and L2 — the state a resolved, dual-installed
    branch is actually in (T5 point 3), and the only state in which a
    per-member DIRECTION disagreement is distinguishable from a BTB-shape
    difference."""
    install(dut.btb, key, target, **over)
    install(dut.l2, key, target, **over)


def vet_read_spy(dut):
    """Record every (slot_key, image) the finalize stage FETCHES from cPred-L2.

    ADR-0050 R10 moved this seam from `counter_at` (one call per member) to
    `window_at` (one call per window), because the BTB and cPred are read in
    parallel and the stage cannot know which slots hold branches when it issues.
    The law the spy protects is unchanged — "EVERY member was vetted" — but it is
    now a CONSEQUENCE of the window being fetched rather than a count of calls: the
    recorded list is the window's 16 slot addresses, and a member is vetted because
    its slot is in that list, not because it was addressed one at a time.

    The census counter cannot say this either way, for the reason the docstring
    always gave: it cannot tell 2 fetches of the terminal from 1 of the terminal
    plus 1 of the interior member when both read 2.
    """
    seen = []

    def spy(keys, count, ghr):
        for i in range(count):
            seen.append((keys[i], ghr))
        return dut.cpred_l2.window_at(keys, count, ghr)

    dut.cpred_l2_window_at = spy
    return seen


def arm_window(dut, interior_taken_l1=False, terminal_taken_l1=True):
    """The canonical two-member window: both members resident in BOTH arrays,
    L1 calling the interior one NOT-taken and the terminal one taken, and the
    counters seeded to say exactly that.

    Returns the two keys.
    """
    k_int = KEY_INTERIOR
    k_term = KEY_TERMINAL
    install_both(dut, KEY_INTERIOR, TGT_INTERIOR)
    install_both(dut, KEY_TERMINAL, TGT_TERMINAL)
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

    def test_tage_is_selected_with_the_four_stage_transport(self):
        """TAGE is a real L2 selection now: it requires the armed transport and
        `predict_latency = 4`, and the BPU instantiates `TageV2CL`, not a
        larger gshare table."""
        from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg

        from o3.tage_v2_cl import TageV2CL

        dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(l2_enable=True, cpred_l2_type="TAGE", predict_latency=4))
        dut.apply(DefaultPassGroup())
        assert isinstance(dut.cpred_l2, TageV2CL)
        assert hasattr(dut, "cpred_l2_window_at")
        assert hasattr(dut, "cpred_l2_window_result")
        assert hasattr(dut, "cpred_l2_train_req")
        assert hasattr(dut, "cpred_l2_counter_at")
        assert hasattr(dut, "cpred_l2_window_accept")
        assert hasattr(dut, "cpred_l2_train_tage")

    def test_tage_requires_the_transport_armed(self):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


        with pytest.raises(ValueError, match="L2Enable"):
            dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(l2_enable=False, cpred_l2_type="TAGE", predict_latency=4))
            dut.apply(DefaultPassGroup())

    def test_tage_requires_latency_four(self):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


        with pytest.raises(ValueError, match="predict_latency = 4"):
            dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(l2_enable=True, cpred_l2_type="TAGE", predict_latency=2))
            dut.apply(DefaultPassGroup())

    def test_tage_refuses_multiple_threads_until_its_path_is_per_thread(self):
        """The TAGE's `front`/`lookahead` path registers and its retry/squash
        command slots are thread state (§7.1), but phase 2B builds one copy.
        A two-thread configuration would interleave two FT streams through one
        path with nothing to detect it, so it is refused rather than silently
        mispredicting; TAGE-6c.3 owns the per-thread split.
        """
        from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


        with pytest.raises(ValueError, match="single-thread"):
            dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(l2_enable=True, cpred_l2_type="TAGE", predict_latency=4, num_threads=2))
            dut.apply(DefaultPassGroup())

    def test_an_unknown_type_raises_naming_the_legal_set(self):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


        with pytest.raises(ValueError, match="unsupported cfg_cpred_l2_type"):
            dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(cpred_l2_type="perceptron"))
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
        install_both(b, KEY_TERMINAL, TGT_TERMINAL)
        predict(b, KEY_TERMINAL, [mk_rec(SLOT_TERMINAL)])
        settle(b)
        row_idx = b._state_cur_bb_idx[0]
        assert row_idx >= 0, "the window finalized and allocated a row"
        row = b.hist_get_by_index(row_idx)
        ck = row.ckpt_idx
        assert b.cpred.chkpt_ghr_at(0, ck) is not None
        assert b.cpred_l2.chkpt_ghr_at(0, ck) == b.cpred.chkpt_ghr_at(0, ck), (
            "the two readers must not disagree about the H0 of one row"
        )

    def test_one_row_spends_exactly_one_checkpoint(self):
        """`CkDepth = BBRowDepth`, 1:1 (§7).  A second list would show up here
        as a second allocation per row."""
        b = build()
        before = b.cpred.checkpoint_count(0)
        install_both(b, KEY_TERMINAL, TGT_TERMINAL)
        predict(b, KEY_TERMINAL, [mk_rec(SLOT_TERMINAL)])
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
        predict(b, KEY_INTERIOR, [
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
        predict(b, KEY_INTERIOR, [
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
        # ADR-0050 R10: `len(seen)` is the FETCHED window (16 slots), while
        # `cpred_l2_reads` counts the member directions the stage CONSUMED. The two
        # were equal when the access was per member and are deliberately different
        # now — one parallel fetch, k selections — so the reconciliation the old
        # assertion drew between them would be false rather than merely changed.
        assert b.get_perf()["cpred_l2_reads"] > 0, b.get_perf()
        assert len(seen) == b._cfg_slot_count, (
            f"the finalize stage fetched {len(seen)} slots, not the window's "
            f"{b._cfg_slot_count}: the window-wide read is not what runs"
        )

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
        predict(b, KEY_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        # R10: one window fetch, so 16 slot entries — and every one of them at the
        # SAME carried image. That is the half of this pin that matters more under a
        # window read than under k per-member reads: a single call that mixed images
        # would have no per-member evidence left to check.
        assert len(seen) == b._cfg_slot_count
        assert {g for _k, g in seen} == {carried}, (
            "the window fetch used more than one image"
        )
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
        predict(b, KEY_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        keys_read = {k for k, _g in seen}
        return b, keys_read

    def test_both_members_are_read_not_just_the_nominated_terminal(self):
        b, keys_read = self._vet_two_members()
        k_int = KEY_INTERIOR
        k_term = KEY_TERMINAL
        # S15's law survives R10 as a SUBSET claim, not an equality: the fetched set
        # is the whole window, so it must CONTAIN every BTB-resident member's slot —
        # and it cannot contain "only the terminal", because the stage no longer gets
        # to choose. The teeth are the consumption count: both members must actually
        # be vetted, which is what `cpred_l2_reads` still measures.
        assert {k_int, k_term} <= keys_read, (
            "T6 point 3 / ADR-0049 §10 (S15): the L2 stage must cover EVERY "
            "BTB-resident member of the window. A member whose slot is not in the "
            "fetched set could not disagree, which is the weaker mechanism S15 "
            "replaced — an interior member flipping to taken CHANGES the terminal."
        )
        assert b.get_perf()["cpred_l2_reads"] == 2, (
            f"the stage consumed {b.get_perf()['cpred_l2_reads']} member "
            "directions, not 2"
        )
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
        predict(b, KEY_INTERIOR, [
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
        resp = predict(b, KEY_INTERIOR, [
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
            # D16: `terminal_idx >= 0` is the record's only statement of taken-ness.
            assert rec.terminal_idx >= 0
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
        install(b.l2, KEY_INTERIOR, TGT_INTERIOR)
        seed_l2(b, k_int, STRONG_TAKEN)
        settle(b, extra=1)
        before = census(b, "member_disagreements", "l2_new_members")
        predict(b, KEY_INTERIOR, [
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
        """§10's "conflicts are engineered away, not arbitrated", for the pair.

        The two 2-byte slots of one 4-byte group share a GROUP index, so any field
        built from the group alone puts them in one bank: ruling the group field in
        (2026-10-03, reversed the same day) took `median`'s vetting collisions from
        8937 to 12977 at the shipped 2 banks. The ruled field XORs the slot index
        in, which separates them — and the slot field alone could not do the
        four-byte case, so it takes both bits to satisfy this pin and
        `test_four_byte_branches_do_not_pile_into_one_bank` together.
        """
        b = build()
        for g in range(0x1000, 0x1400, 4):
            for ghr in (0, 3, 0x55):
                i0 = b.cpred_l2._counter_index(g, ghr)
                i1 = b.cpred_l2._counter_index(g + 2, ghr)
                assert (i0 & 1) != (i1 & 1), (
                    f"co-located pair {g:#x}/{g + 2:#x} landed in bank "
                    f"{i0 & 1} — the batch read of one window would collide"
                )
                assert i0 != i1, (
                    f"the two slots of group {g:#x} share counter {i0}: S21's fold "
                    "is not separating them, which is an alias, not a collision"
                )

    def test_four_byte_branches_do_not_pile_into_one_bank(self):
        """The other half of the same trade: a four-byte member must also spread.

        A 4-byte branch's KEY is `(pc+3)&~1 ≡ 2 (mod 4)`, so its key slot's bit 0 is
        set by instruction SIZE rather than by position — `rv64ui-p-add` measured
        `bank_reads = [0, 25]` at 2 banks, half the ports permanently idle. XORing the
        group bit in is what makes consecutive groups alternate again.
        """
        b = build()
        groups = [0x1000 + 4 * i for i in range(8)]
        banks = [b.cpred_l2._counter_index(k, 0) & (L2_BANKS - 1) for k in groups]
        # These are key addresses stepping by 4 (one per group, the even slot of each),
        # so the PHASE of the alternation is not the interesting part — that it
        # alternates, and that both banks appear, is.
        assert all(banks[i] != banks[i + 1] for i in range(7)), banks
        assert set(banks) == set(range(L2_BANKS)), (
            "a bank is unreachable for four-byte code: " + str(banks)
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
            assert banks == {bank_field(key, L2_BANKS, INST_SHIFT)}, (
                f"bank of key {key:#x} is not the ruled slot^group field"
            )

    def test_the_pair_would_change_bank_if_the_hash_reached_the_bank_bits(
        self,
    ):
        """THE PIN the plan asks for: the counterexample must actually break the
        property, or the claim above is vacuous.

        Re-aimed by the group ruling. The hazard was never the fold — under the
        slot rule the fold term reached bit 0; under the group rule bit 0 of the
        bank IS bit 0 of the group field, so the fold can no longer demonstrate
        anything. What still matters, and what §10 actually forbids, is the HASH
        contributing a bank bit: then a member's bank moves with the path history,
        and the conflict-freeness a sweep attributes to geometry is really luck.
        """
        real_varies = 0
        bad_varies = 0
        for key in range(0x1000, 0x1100, 4):
            for ghr in (0, 1, 2, 3, 0x55, 0xAA):
                r = {l2_index(key, g) & 1 for g in (0, 1, 2, 3, 0x55, 0xAA)}
                b_ = {l2_index_hash_in_bank_bit(key, g) for g in (0, 1, 2, 3, 0x55, 0xAA)}
                if len(r) > 1:
                    real_varies += 1
                if len(b_) > 1:
                    bad_varies += 1
        assert real_varies == 0, (
            f"{real_varies} keys changed bank with the history under the real "
            "rule — the bank is not PC-only, so nothing here is structural"
        )
        assert bad_varies > 0, (
            "the hash-in-bank-bit counterexample did NOT move any bank, so this "
            "pin proves nothing"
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
        """Allocate a row for one window, then resolve its branch (§3.8).

        `mispredict=True` is not decoration and ADR-0050 D6 is why it appeared.
        The row's own predict reads a counter seeded to `STRONG_NT`, so the
        prediction is not-taken while this helper resolves taken — the resolution
        disagrees with it, and the resolve event has said so all along; the flag
        simply had no consequence while every resolve trained. It has one now: D4's
        filter exempts mispredicts precisely so a strengthening write is never
        withheld, and these pins are about the PAIR's port accounting, so they must
        exercise an ELIGIBLE leg. Filtering this resolve instead would have the
        collision pins quietly measuring the filter.
        """
        install_both(b, KEY_TERMINAL, TGT_TERMINAL)
        predict(b, KEY_TERMINAL, [mk_rec(SLOT_TERMINAL)])
        settle(b)
        row_idx = b._state_cur_bb_idx[0]
        seed_l1(b, KEY_TERMINAL, STRONG_NT)
        seed_l2(b, KEY_TERMINAL, STRONG_NT)
        settle(b, extra=0)
        resolve_only(
            b,
            row_idx,
            PC_TERMINAL,
            target=TGT_TERMINAL,
            taken=taken,
            mispredict=True,
        )
        settle(b)
        return row_idx

    def test_both_tables_move_on_one_resolve(self):
        b = build()
        self._one_resolve(b, taken=True)
        key = KEY_TERMINAL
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
        # ADR-0050 D5: the refusal is attributed to the resource that actually
        # said no. `rdy() == False` is the SKID (a counter has no re-attempt, so
        # this is the should-never-fire leg), not §3.8's one-write LAW — pinning
        # which leg fired is the entire content of the split.
        assert perf["cpred_l2_train_skid_full"] == 1, (
            "the L2 drop went UNCOUNTED — the silent skew the ruling forbids"
        )
        assert perf["cpred_l2_train_law_skipped"] == 0, (
            "a refused rdy() is the skid leg; charging it to the one-write-per-"
            "cycle law would make an under-sized buffer look like ordinary "
            "traffic"
        )
        assert perf["cpred_train_pair_skew"] == 1, (
            "a resolve that reached one table and not the other must be visible"
        )
        key = KEY_TERMINAL
        assert b.cpred_l2._state_counters[l2_index(key, 0)] == STRONG_NT, (
            "the dropped leg must not have written anyway"
        )

    def test_the_l1_leg_drop_is_also_counted(self):
        b = build()
        b.cpred_train_req.rdy = lambda: False
        self._one_resolve(b, taken=True)
        perf = b.get_perf()
        assert perf["cpred_l1_train_skid_full"] == 1, (
            "ADR-0050 D5: the L1 leg's skid refusal must be counted as the skid, "
            "not folded into a generic drop"
        )
        assert perf["cpred_l1_train_law_skipped"] == 0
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
        install_both(b, KEY_TERMINAL, TGT_TERMINAL)
        predict(b, KEY_TERMINAL, [mk_rec(SLOT_TERMINAL)])
        settle(b)
        row = b.hist_get_by_index(b._state_cur_bb_idx[0])
        ck = row.ckpt_idx
        k1 = KEY_INTERIOR
        k2 = KEY_TERMINAL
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
        # ADR-0050 D5: this pass is the ONLY place the LAW leg fires. A composed
        # run emits at most one resolve per cycle (measured: `median`, 1104 events
        # reaching a port, law_skipped = 0), so without pinning the census here
        # the counter would be permanently zero and indistinguishable from a dead
        # instrument — the same forced-non-vacuity discipline #45 established for
        # the collision count.
        p = b.get_perf()
        assert p["cpred_l1_train_law_skipped"] == 1, (
            "the second train was refused by §3.8's one-write-per-cycle claim and "
            "was not counted as a law skip"
        )
        assert p["cpred_l2_train_law_skipped"] == 1
        assert p["cpred_l1_train_skid_full"] == 0, (
            "the claim refused, not rdy(): charging the skid leg would call "
            "ordinary wide-commit traffic an under-sized buffer"
        )
        assert p["cpred_l2_train_skid_full"] == 0
        assert p["cpred_train_pair_skew"] == 0, (
            "both legs were refused together, so the pair did not skew — a skew "
            "here would mean the two tables' claims disagreed about one cycle"
        )

    def test_the_l2_table_trains_at_the_shared_image(self):
        """Both tables train at the RETAINED ROW's checkpoint (I1), and the
        shared list is what makes "both" mean the same history twice rather than
        two histories."""
        b = build()
        row_idx = self._one_resolve(b, taken=True)
        row = b.hist_get_by_index(row_idx)
        image = b.cpred.chkpt_ghr_at(0, row.ckpt_idx)
        key = KEY_TERMINAL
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
        predict(b, KEY_INTERIOR, [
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

        # #52: the probe leg is one port PER L2 bank, so the mutation blinds
        # every leg — whichever one the window routes through must read empty.
        real = list(b.l2_window_req_caller)

        def make_neutered(fn):
            def neutered(req):
                resp = fn(req)
                resp.count = 0
                return resp

            return neutered

        b.l2_window_req_caller = [make_neutered(fn) for fn in real]
        predict(b, KEY_INTERIOR, [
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
        predict(b, KEY_INTERIOR, [
            mk_rec(SLOT_INTERIOR, target=TGT_INTERIOR),
            mk_rec(SLOT_TERMINAL, target=TGT_TERMINAL),
        ])
        settle(b, extra=1)
        perf = b.get_perf()
        assert perf["cpred_l2_reads"] == 2, (
            "only the terminal was read; S15 requires every BTB-resident member"
        )
        assert perf["member_disagreements"] == 1

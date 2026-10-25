"""FTQ v2 delta tests — combined-FT window fields (Layer 7).

Spec: `docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` §1 (FTQ delta),
§5.5 (the TDD anchors this file implements).  Delta §5.3 (F-30, the
`clear_head_history`/`pop_head` same-cycle pairing) is DELETED by ADR-0052 D13
item 6 -- the pop is unconditional and needs no arming event.
Plan: `docs/superpowers/plans/2026-09-20-plan-v2-tdd.md` §8 (L7).

Every test here was watched fail (RED) for the expected reason before the
production code that makes it pass was written; the RED evidence is quoted in
the Layer 7 report.  Deliberately a NEW file so the three landed FTQ test files
(`test_ftq_cl.py`, `test_ftq_cl_spec_alignment.py`, `test_ftq_cl_spec_v2.py`)
are not destabilised.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest
from pymtl3 import DefaultPassGroup

from conftest import (
    make_ftq,
    make_ftq_insert_req,
    make_pop_head_req,
    read_head_view,
    tick_commit,
)

from o3.interfaces.types import BranchType, TermKind
from o3.btb_v2_cl import (
    BTBv2CL,
    BTB_V2_TYPE_CALL,
    BTB_V2_TYPE_COND,
    BTB_V2_TYPE_DIRECT,
    BTB_V2_TYPE_INDIRECT,
    BTB_V2_TYPE_RETURN,
)
from o3.interfaces.bpu_btb_ifc_v2 import (
    last2byte_key,
    BTBUpdateReqV2,
    BTBWindowReq,
)

FT_SIZE = 32
SLOTS = FT_SIZE // 2  # 16 slots of 2B


def align_down(pc, size=FT_SIZE):
    return pc - (pc % size)


def make_btb(cfg_num_sets=1, cfg_ways=1, cfg_tag_bits=16, cfg_num_threads=1):
    dut = BTBv2CL(
        cfg_num_sets=cfg_num_sets,
        cfg_ways=cfg_ways,
        cfg_tag_bits=cfg_tag_bits,
        cfg_num_threads=cfg_num_threads,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def install_type(
    dut,
    pc,
    br_type,
    target=0,
    tid=0,
    is_call=False,
    is_indirect=False,
    is_return=False,
    is_uncond=False,
    inst_size=1,
):
    # #52: the array has no install port — the bank that owns `pc` does.  With
    # one set there is one bank, so this is the same port it always was.
    dut.banks[dut.bank_of(pc)].update_req(
        BTBUpdateReqV2(
            valid=True,
            # ADR-0051: the array is addressed by the branch's LAST-2-BYTE key.
            key=last2byte_key(pc, inst_size),
            target=target,
            tid=tid,
            br_type=int(br_type),
            is_call=is_call,
            is_return=is_return,
            is_indirect=is_indirect,
            is_uncond=is_uncond,
        )
    )


def settle(dut):
    dut.sim_tick()
    dut.sim_tick()


# =====================================================================
# Task 0 — the `br_type` numeric encoding must be the landed BranchType
# (BPU v2 §1.6.2, "Branch-type encoding (F-26r, normative)").
# =====================================================================


class TestBrTypeEncodingIsTheLandedBranchType:
    """`btb_v2_cl.py`'s private type table must not collide with `BranchType`.

    The table's old comment claimed it was "shared with the landed v1 BTB and
    the rest of the O3 bpred family"; it was not — every value collided with
    the landed enum (its 0 meant "conditional" while the landed 0 is
    `NoBranch`, 1 meant "direct uncond" while the landed 1 is `Return`, ...).
    Only landed value 2 (`CallDirect`) happened to agree.
    """

    def test_btb_v2_type_constants_equal_the_landed_enum(self):
        """Each `BTB_V2_TYPE_*` names the same integer as its `BranchType`."""
        assert BTB_V2_TYPE_COND == BranchType.DirectCond
        assert BTB_V2_TYPE_DIRECT == BranchType.DirectUncond
        assert BTB_V2_TYPE_CALL == BranchType.CallDirect
        assert BTB_V2_TYPE_INDIRECT == BranchType.CallIndirect
        assert BTB_V2_TYPE_RETURN == BranchType.Return

    def test_a_return_record_consumes_no_target_slot_but_a_direct_cond_does(self):
        """§1.6.2 slot-consumer rule at the landed numbers, end to end.

        A `Return` record installs and reads back with no target slot
        (`target == 0`, `is_valid is False`); a `DirectCond` at the same
        offset occupies a slot and keeps its target — through the landed
        BTB's own slot-consumer driver (`btb_v2_cl.py::_wants_slot`).
        """
        base = 0x4000

        ret_btb = make_btb()
        install_type(
            ret_btb, base, BTB_V2_TYPE_RETURN, is_return=True, target=0xBEEF
        )
        settle(ret_btb)
        rr = ret_btb.banks[ret_btb.bank_of(base)].window_req(
            BTBWindowReq(start_pc=base, tid=0)
        )
        assert rr.count == 1
        assert rr.records[0].br_type == int(BranchType.Return)
        assert rr.records[0].target == 0, "a Return must consume no target slot"
        assert rr.records[0].is_valid is False
        assert rr.records[0].slot == 0

        cond_btb = make_btb()
        install_type(cond_btb, base, BTB_V2_TYPE_COND, target=0xC0DE)
        settle(cond_btb)
        cr = cond_btb.banks[cond_btb.bank_of(base)].window_req(
            BTBWindowReq(start_pc=base, tid=0)
        )
        assert cr.count == 1
        assert cr.records[0].br_type == int(BranchType.DirectCond)
        assert cr.records[0].target == 0xC0DE
        assert cr.records[0].is_valid is True
        assert cr.records[0].slot > 0


# =====================================================================
# 1 — window_base / slots_valid round-trip into the head view
# =====================================================================


class TestWindowFieldsRoundTrip:
    """Delta §1.1/§1.4: the three new entry fields ride the existing path.

    §1.4: "`bac_to_ftq` and the regular insert path copy `window_base`,
    `slots_valid` verbatim from `FTQInsertReq`; no derivation,
    no filtering."
    """

    def test_window_base_and_slots_valid_round_trip(self):
        """insert -> head view preserves all three new fields verbatim."""
        ftq = make_ftq()
        start_pc = 0x1008
        wbase = align_down(start_pc)
        # member at window slot 2 (byte offset 4) and slot 5 (byte offset 10)
        slots_valid = (1 << 2) | (1 << 5)

        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=start_pc,
                ftq_end_pc=wbase + FT_SIZE,
                ftq_window_base=wbase,
                ftq_slots_valid=slots_valid,
            ),
        )
        tick_commit(ftq)

        resp = read_head_view(ftq, 0)
        assert resp.head_valid is True
        e = resp.head_entry
        assert e.window_base == wbase
        assert e.slots_valid == slots_valid

    def test_window_fields_default_to_zero_when_a_stale_caller_omits_them(self):
        """The three fields are plain entry fields, zeroed when not supplied.

        A v1-shaped insert req (no window fields) must still insert; the
        fields read back as 0 and nothing else in the entry changes.
        """
        ftq = make_ftq()
        ftq.insert(0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x2000))
        tick_commit(ftq)
        e = read_head_view(ftq, 0).head_entry
        assert e.window_base == 0
        assert e.slots_valid == 0
        assert e.start_pc == 0x2000


# =====================================================================
# 2 — slots_valid is ABSOLUTE-indexed (the transpose catcher)
# =====================================================================


class TestSlotsValidIsAbsolutelyIndexed:
    """Delta §1.1: bit *i* = a member starts at byte offset `2i` from
    `window_base` — **not** the FT-relative index.

    Delta §2.1: "a transposed (FT-relative) index silently mis-attributes
    members."  A compaction to 0..n-1 turns this mask into 0x3.
    """

    def test_an_ft_starting_mid_window_keeps_its_members_at_window_offsets(self):
        """A mid-window FT's members are at their window offsets, not 0..n-1."""
        ftq = make_ftq()
        wbase = 0x3000
        start_pc = wbase + 0x14  # byte offset 20 -> window slot 10
        # members at window slots 10, 12 and 15
        slots_valid = (1 << 10) | (1 << 12) | (1 << 15)

        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=start_pc,
                ftq_end_pc=wbase + FT_SIZE,
                ftq_window_base=wbase,
                ftq_slots_valid=slots_valid,
            ),
        )
        tick_commit(ftq)

        e = read_head_view(ftq, 0).head_entry
        assert e.slots_valid == slots_valid, (
            "slots_valid must stay ABSOLUTE-indexed; a compaction to 0..n-1 "
            f"would give {bin(0b111)}"
        )
        # Explicitly: the FT-relative bit positions are NOT set.
        assert (e.slots_valid & 0b111) == 0
        # ... and the absolute positions are, one bit per member.
        for slot in (10, 12, 15):
            assert (e.slots_valid >> slot) & 1 == 1, slot
        assert bin(e.slots_valid).count("1") == 3

    def test_all_sixteen_slots_valid_round_trips(self):
        """mask 0xFFFF survives insert -> head read, with a full size array."""
        ftq = make_ftq()
        wbase = 0x6000
        slots_valid = 0xFFFF
        # every field = 1 -> 4-byte instructions, 2 bits x 16 = 32 bits

        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=wbase,
                ftq_end_pc=wbase + FT_SIZE,
                ftq_window_base=wbase,
                ftq_slots_valid=slots_valid,
            ),
        )
        tick_commit(ftq)

        e = read_head_view(ftq, 0).head_entry
        assert e.slots_valid == 0xFFFF
        # 16 members at 2B granularity exactly tile the window.
        assert bin(e.slots_valid).count("1") == SLOTS

    def test_all_sixteen_slots_valid_with_all_two_byte_members(self):
        """The all-RVC density case: mask 0xFFFF with every field 0."""
        ftq = make_ftq()
        wbase = 0x7000
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=wbase,
                ftq_end_pc=wbase + FT_SIZE,
                ftq_window_base=wbase,
                ftq_slots_valid=0xFFFF,
            ),
        )
        tick_commit(ftq)
        e = read_head_view(ftq, 0).head_entry
        assert e.slots_valid == 0xFFFF


# =====================================================================
# 4 — no bb_idx inheritance (the propagation machinery is DELETED)
# =====================================================================


class TestNoBbIdxInheritance:
    """Delta §1.2: every FT carries the index the BPU returned for it.

    "`_next_last_anchor_bb_idx` / `_state_last_anchor_bb_idx` and both
    propagation branches are removed."
    """

    def test_the_propagation_state_does_not_exist(self):
        """The two propagation registers and the per-thread anchor are gone."""
        ftq = make_ftq()
        for name in (
            "_state_last_anchor_bb_idx",
            "_next_last_anchor_bb_idx",
        ):
            assert not hasattr(ftq, name), (
                f"{name} must be gone; v2 has no bb_idx inheritance (delta §1.2)"
            )

    def test_a_branchless_ft_keeps_its_own_bb_idx(self):
        """A branch-less FT reads back the bb_idx the BPU returned for it.

        v1 inherited the previous *branch* FT's index; here FT1 (branch,
        bb_idx=11) is followed by FT2 (branch-less, bb_idx=22) and FT2 must
        read 22, not 11.
        """
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1008,
                ftq_is_branch=True,
                ftq_bb_idx=11,
            ),
        )
        tick_commit(ftq)
        assert read_head_view(ftq, 0).head_entry.ft_bb_idx == 11

        # Pop FT1 -- unconditional since ADR-0052 D13, no arming event needed.
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1008,
                ftq_end_pc=0x1010,
                ftq_is_branch=False,
                ftq_bb_idx=22,
            ),
        )
        tick_commit(ftq)

        e = read_head_view(ftq, 0).head_entry
        assert e.ft_bb_idx == 22, (
            "a branch-less FT must carry its own bb_idx (22), not the "
            "previous branch FT's (11)"
        )
        assert e.is_branch is False

    def test_a_branchless_ft_that_omits_bb_idx_reads_back_zero(self):
        """With no propagation there is nothing to inherit: 0 stays 0."""
        ftq = make_ftq()
        # branch FT with bb_idx=11 first, so an inheritance would be visible
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_is_branch=True, ftq_bb_idx=11
            ),
        )
        tick_commit(ftq)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1008, ftq_is_branch=False, ftq_bb_idx=0
            ),
        )
        tick_commit(ftq)
        assert read_head_view(ftq, 0).head_entry.ft_bb_idx == 0

    def test_a_bac_to_ftq_insert_also_does_not_inherit(self):
        """The `bac_to_ftq` twin path lost its propagation branch too."""
        ftq = make_ftq()
        ftq.bac_to_ftq(
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_is_branch=True, ftq_bb_idx=33
            )
        )
        tick_commit(ftq)
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)

        ftq.bac_to_ftq(
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1008, ftq_is_branch=False, ftq_bb_idx=44
            )
        )
        tick_commit(ftq)
        assert read_head_view(ftq, 0).head_entry.ft_bb_idx == 44


# =====================================================================
# 5 — duplicate bb_idx is legal
# =====================================================================


class TestDuplicateBbIdxIsLegal:
    """Delta §1.2: a BB's branch-less FTs and its ending FT share one bb_idx.

    `_entries_by_bb_idx` collides across those FTs (last insert wins) and must
    therefore not be consulted by any FTQ lookup.
    """

    def _insert_two_sharing_a_bb_idx(self, ftq, bb_idx=7):
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1008,
                ftq_is_branch=False,
                ftq_bb_idx=bb_idx,
            ),
        )
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1008,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
                ftq_bb_idx=bb_idx,
            ),
        )
        tick_commit(ftq)

    def test_two_fts_sharing_a_bb_idx_both_queue_and_read_back(self):
        """Both FTs of one BB are enqueued and readable in FIFO order."""
        ftq = make_ftq()
        self._insert_two_sharing_a_bb_idx(ftq)

        assert ftq.size(0) == 2, (
            "duplicate bb_idx must not dedupe: both of a BB's FTs are entries"
        )
        e = read_head_view(ftq, 0).head_entry
        assert e.ft_bb_idx == 7
        assert e.start_pc == 0x1000

        # Pop the first; the second becomes head and carries its OWN fields.
        # The landed 1-cycle SRAM read bubble sits between the pop and the new
        # head register value (FTQ §2.3.1) -- unchanged v1 behaviour, so the
        # read waits for it rather than assuming a head on the pop cycle.
        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq, 2)

        assert ftq.size(0) == 1
        e2 = read_head_view(ftq, 0).head_entry
        assert e2 is not None
        assert e2.ft_bb_idx == 7
        assert e2.start_pc == 0x1008
        assert e2.is_branch is True

    def test_no_bb_idx_keyed_lookup_dict_exists(self):
        """The `bb_idx`-keyed lookup dict is gone, and no lookup is served by it.

        Delta §1.2 deletes `_entries_by_bb_idx`: keyed on `bb_idx`, it collides
        across a BB's FTs (last insert wins), so nothing in v2 may key an FTQ
        lookup on `bb_idx`.  The head read is served by the head register --
        asserted by the two-FTs-sharing-a-`bb_idx` test above, which reads back
        per-FT facts (`start_pc`, `is_branch`) the collided dict could not
        distinguish.
        """
        ftq = make_ftq()
        for name in ("_state_entries_by_bb_idx", "_next_entries_by_bb_idx"):
            assert not hasattr(ftq, name), (
                f"{name} must be gone: a bb_idx-keyed lookup collides across "
                "a BB's FTs (delta §1.2)"
            )
        # The head view is a conversion of the SM chain, not any such dict.
        self._insert_two_sharing_a_bb_idx(ftq)
        e = read_head_view(ftq, 0).head_entry
        assert e.ft_bb_idx == 7
        assert e.start_pc == 0x1000
        assert e.is_branch is False


    def test_window_fields_survive_the_sram_read_bubble_after_a_pop(self):
        """The three fields are entry fields, so they ride the SRAM re-read too.

        After a pop the FTQ re-reads the new head from SRAM through the landed
        1-cycle read bubble (FTQ §2.3.1) and rebuilds the head view with
        `_entry_to_head_entry`; a field missing from that conversion would read
        back 0 for every head that ever followed a pop.
        """
        ftq = make_ftq()
        wbase = 0xA000
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=wbase + 4,
                ftq_end_pc=wbase + 16,
                ftq_window_base=wbase,
                ftq_slots_valid=0x8421,
            ),
        )
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=wbase + 16,
                ftq_end_pc=wbase + 24,
                ftq_is_branch=True,
                ftq_window_base=wbase,
                ftq_slots_valid=0xFFFF,
            ),
        )
        tick_commit(ftq)

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq, 2)

        e = read_head_view(ftq, 0).head_entry
        assert e is not None
        assert e.start_pc == wbase + 16
        assert e.window_base == wbase
        assert e.slots_valid == 0xFFFF


# =====================================================================
# 6 — the pop is unconditional and leaves no readable head
#     (was: F-30 clear/pop pairing, deleted by ADR-0052 D13 item 6)
# =====================================================================


class TestPopRemovesTheHead:
    """ADR-0052 D13 item 6: the `clear_head_history`/`bpu_history_valid` protocol
    is deleted, so a `pop_head` needs no same-cycle arming event at all.

    What survives of the old §5.3 (F-30) class is the consumer-side guarantee,
    now derived from a plain unconditional pop: a popped FT never stays
    readable, and no head read ever yields `head_valid ∧ bb_idx == 0`.
    """

    def test_a_popped_ft_is_not_readable(self):
        """After an unconditional pop the head is gone, not `bb_idx=0`."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1010,
                ftq_bb_idx=55,
            ),
        )
        tick_commit(ftq)
        assert read_head_view(ftq, 0).head_entry.ft_bb_idx == 55

        # The pop Fetch issues on every correctly-predicted target: nothing to
        # arm it with (D13), and no response to read.
        assert ftq.pop_head(make_pop_head_req(tid=0)) is None
        tick_commit(ftq)

        head = read_head_view(ftq, 0)
        assert head.head_valid is False, (
            "a popped FT must not remain readable"
        )
        assert not (head.head_valid and head.head_entry.ft_bb_idx == 0), (
            "the consumer must never see head_valid with bb_idx == 0"
        )
        assert ftq.size(0) == 0

    def test_a_pop_may_pair_with_an_insert_in_the_same_cycle(self):
        """A pop and an insert in the same cycle are both legal, on the two
        pending flags, not on a quiet cycle."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1000, ftq_end_pc=0x1008, ftq_bb_idx=55
            ),
        )
        tick_commit(ftq)

        ftq.pop_head(make_pop_head_req(tid=0))
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0, ftq_start_pc=0x1008, ftq_end_pc=0x1010, ftq_bb_idx=66
            ),
        )
        tick_commit(ftq)
        tick_commit(ftq)

        head = read_head_view(ftq, 0)
        assert head.head_valid is True
        assert head.head_entry.ft_bb_idx == 66, (
            "the next FT must carry its own bb_idx, not a cleared 0"
        )


# =====================================================================
# 7 — the all-NT edge FT: is_branch=1 with pred_target=0
# =====================================================================


class TestAllNotTakenEdgeFt:
    """Delta §1.1 / §2.2: `is_branch=1` with `pred_target=0` is legal.

    v1's grammar could not express it ("the exit is a branch" implied a
    target); v2's `is_branch` means "this FT ends the BB", so an all-NT member
    set ends the BB at the window edge with no taken branch at all.
    """

    def test_is_branch_with_a_zero_pred_target_is_storable_and_readable(self):
        ftq = make_ftq()
        wbase = 0x8000
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=wbase,
                ftq_end_pc=wbase + FT_SIZE,
                ftq_pred_target=0,  # A-3 sentinel: no terminal
                ftq_is_branch=True,  # ... but the BB ends here
                # ADR-0052 D16: terminal-ness is one stated field, and an all-NT
                # FT names NO_TERMINAL with its last granule at the window edge.
                ftq_term_kind=0,
                ftq_term_slot=SLOTS - 1,
                ftq_window_base=wbase,
                ftq_slots_valid=0x0005,
                ftq_bb_idx=77,
            ),
        )
        tick_commit(ftq)

        e = read_head_view(ftq, 0).head_entry
        assert e.is_branch is True
        assert e.pred_target == 0
        assert e.term_kind == int(TermKind.NO_TERMINAL)
        assert e.term_slot == SLOTS - 1
        assert e.ft_bb_idx == 77
        assert e.window_base == wbase
        assert e.slots_valid == 0x0005

    def test_fetchs_stop_and_jump_predicate_is_false_for_the_all_nt_ft(self):
        """Delta §2.2: stop-and-jump gates on `pred_target != 0`, so it does
        not fire — the all-NT FT falls through to the next FT's `start_pc`.
        """
        ftq = make_ftq()
        wbase = 0x9000
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=wbase,
                ftq_end_pc=wbase + FT_SIZE,
                ftq_pred_target=0,
                ftq_is_branch=True,
                ftq_term_kind=0,
                ftq_term_slot=SLOTS - 1,
            ),
        )
        tick_commit(ftq)
        e = read_head_view(ftq, 0).head_entry
        # ADR-0052 D16: the stop-and-jump predicate is the stated kind, not a
        # sentinel read off an address -- an all-NT FT says NO_TERMINAL, so the
        # target's granule is not an exit and Fetch falls through to the next
        # target's start_pc.
        assert e.term_kind != int(TermKind.TAKEN)


# =====================================================================
# 8 — get_oldest_bpu_anchor: mechanism intact, role retired
# =====================================================================


class TestTakenTerminalNeedsATarget:
    """ADR-0052 D16: `ftq_term_taken_no_target` is the licence that let the
    assembly-side re-check be deleted, so it is pinned BOTH ways — it fires on the
    forbidden pair and it does not fire on either legal one.

    The pair `{term_kind = TAKEN, pred_target = 0}` is what BPU v2 §1.8 step 4b
    demotes before the triple is published, and what
    `test_targetless_taken_terminal_is_demoted_at_the_producer` pins at the BPU.
    This counter is the same law read at the one place every fetch target passes
    through.  A run where it reads 0 while the ELF suite passes is evidence the
    guard in `build_inst` was a duplicate; a non-zero run says the guard was a
    safeguard and it must come back.
    """

    def _insert(self, ftq, wbase, kind, target):
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=wbase,
                ftq_end_pc=wbase + 2 * SLOTS,
                ftq_pred_target=target,
                ftq_is_branch=True,
                ftq_term_kind=int(kind),
                ftq_term_slot=SLOTS - 1,
                ftq_window_base=wbase,
            ),
        )
        tick_commit(ftq)
        return ftq._state_perf_ftq_term_no_target

    def test_a_taken_terminal_with_a_target_is_not_counted(self):
        ftq = make_ftq()
        assert self._insert(ftq, 0x8000, TermKind.TAKEN, 0x9000) == 0

    def test_an_all_not_taken_edge_with_no_target_is_not_counted(self):
        """The legal `pred_target = 0` (§7 A-3): the sentinel is forbidden only
        ALONGSIDE a taken kind, and that conjunction is the whole counter."""
        ftq = make_ftq()
        assert self._insert(ftq, 0x8100, TermKind.NO_TERMINAL, 0) == 0

    def test_a_taken_terminal_without_a_target_is_counted(self):
        ftq = make_ftq()
        assert self._insert(ftq, 0x8200, TermKind.TAKEN, 0) == 1, (
            "the counter is not wired to the pair it names, so every ELF run's "
            "zero is worth nothing"
        )
        assert self._insert(ftq, 0x8300, TermKind.TAKEN, 0) == 2


class TestGetOldestBpuAnchorMechanism:
    """Delta §1.2 / §1.5: the *mechanism* is unchanged (head entry's `bb_idx`),
    but it is **no longer a unique-row anchor** — a BB's FTs share one
    `bb_idx` — so it must not be used as a squash anchor.  BAC v2 §1.3
    sources type-0 squash from `BPU.cur_bb_idx` instead.

    I6 (plan-set 2026-09-22, Fix 3) does not change this getter; `None` is
    the guard for INTERFACE fields, where `-1` is not expressible.
    """

    def test_returns_the_head_entrys_bb_idx(self):
        ftq = make_ftq()
        ftq.insert(
            0, make_ftq_insert_req(ftq_tid=0, ftq_start_pc=0x1000, ftq_bb_idx=10)
        )
        tick_commit(ftq)
        assert ftq.get_oldest_bpu_anchor(0) == 10

    def test_returns_invalid_when_empty(self):
        """`get_oldest_bpu_anchor(0)` returns `-1` (INVALID) when empty.

        I6 (plan-set 2026-09-22, Fix 3) does NOT change this getter: `-1` is
        the frontend's only correct sentinel and the accessor has no v2
        caller.  What I6 changes is that a `-1` cannot be carried ACROSS an
        interface — `_u8(-1) & 0xFF == 255` is also a legal allocated index —
        so interfaces use the out-of-band `None` guard instead (matching
        `bc_commit_bb_idx`, `bac_ctrl_ifc.py:45`).
        """
        ftq = make_ftq()
        assert ftq.get_oldest_bpu_anchor(0) == -1

    def test_two_fts_of_one_bb_yield_the_same_anchor(self):
        """The anchor is per-BB, not per-FT: it cannot identify a unique row."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1008,
                ftq_is_branch=False,
                ftq_bb_idx=7,
            ),
        )
        tick_commit(ftq)
        first = ftq.get_oldest_bpu_anchor(0)

        ftq.pop_head(make_pop_head_req(tid=0))
        tick_commit(ftq)
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1008,
                ftq_end_pc=0x1010,
                ftq_is_branch=True,
                ftq_bb_idx=7,
            ),
        )
        tick_commit(ftq)

        assert first == ftq.get_oldest_bpu_anchor(0) == 7


# =====================================================================
# 9 — bb_idx_covering_pc: type-0 decode anchor, rung 2
# =====================================================================


class TestBbIdxCoveringPc:
    """User ruling 2026-09-23 (PART 2, ruling 3): the type-0 decode squash
    anchor is the `bb_idx` of the FT that CONTAINS the resteer branch.  When
    the decode bundle's stamped row (`dec_bpu_bb_idx`) is absent or stale, BAC
    resolves it here — the `bb_idx` of the queued entry covering the branch
    PC — falling back to `get_oldest_bpu_anchor` when no entry covers it.

    Absence convention (Fix 3): `None`, never `-1`/`0` — `_u8(-1)` is not
    expressible and `0` is a legal row.
    """

    def test_returns_the_covering_entrys_bb_idx(self):
        ftq = make_ftq()
        assert hasattr(
            ftq, "bb_idx_covering_pc"
        ), (
            "ftq_cl must expose bb_idx_covering_pc(tid, pc) — rung 2 of the "
            "type-0 decode squash anchor (user ruling 2026-09-23, PART 2)"
        )
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1020,
                ftq_bb_idx=7,
            ),
        )
        tick_commit(ftq)
        assert ftq.bb_idx_covering_pc(0, 0x1000) == 7
        assert ftq.bb_idx_covering_pc(0, 0x101E) == 7

    def test_end_pc_is_exclusive(self):
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1020,
                ftq_bb_idx=7,
            ),
        )
        tick_commit(ftq)
        assert ftq.bb_idx_covering_pc(0, 0x1020) is None, (
            "end_pc is exclusive: pc == end_pc belongs to the NEXT entry"
        )

    def test_returns_none_when_no_entry_covers_the_pc(self):
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1020,
                ftq_bb_idx=7,
            ),
        )
        tick_commit(ftq)
        assert ftq.bb_idx_covering_pc(0, 0x2000) is None

    def test_returns_none_when_empty(self):
        ftq = make_ftq()
        assert ftq.bb_idx_covering_pc(0, 0x1000) is None

    def test_returns_none_when_the_covering_entry_has_no_bb_idx(self):
        """I6 absence: an FT stamped with `bb_idx is None` yields None, so
        the caller falls through to the FTQ-oldest rung instead of taking a
        coerced row."""
        ftq = make_ftq()
        ftq.insert(
            0,
            make_ftq_insert_req(
                ftq_tid=0,
                ftq_start_pc=0x1000,
                ftq_end_pc=0x1020,
                ftq_bb_idx=None,
            ),
        )
        tick_commit(ftq)
        assert ftq.bb_idx_covering_pc(0, 0x1010) is None

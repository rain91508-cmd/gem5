"""L8 Fetch v2 delta tests — combined-FT attach (delta spec §2).

Spec reference:
  docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md
    §1.1  FTQ entry `window_base` / `slots_valid` / is_branch
          meaning change
    §2.1  attach: `slot = (key - window_base) >> 1` with
          `key = pc + inst_size - 2` (BAC §0.2(1)), `is_member`,
          `is_exit = (pc + inst_size >= ftq_end_pc)` (F-29), mark ①
    §2.2  stop-and-jump (unchanged predicate; the new legal state
          `is_branch=1 ∧ pred_target=0`)
    §2.3  control-miss re-expression
    §2.4  FT pop
    §2.1  "no `k_cnt` field is attached ... confirm by absence"

Nothing here passes against the pre-L8 model; each test was watched fail
first (TDD iron law).  The pre-L8 model has no `window_base` /
`slots_valid` plumbing at all, so the four tests that drive it fail at the
first attribute access — that is the RED for the interface half of the
delta.  The remaining tests are the re-expressions and the §5.4
downstream pins.
"""

import pytest

from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickReq
from o3.per_thread_fetch_cl import (
    _AB0,
    _AB1,
    FetchStatus,
    FetchTargetStamp,
    PerThreadFetchCL,
)

# conftest.py sets up real pymtl3 before any o3 imports
from .conftest import make_per_thread_fetch


# ======================================================================
# Instruction encodings (pyisa-verified)
# ======================================================================

ADDI = 0x00000093  # ADDI x1, x0, 0  — 4B, not a control instruction
C_ADDI = 0x0085  # C.ADDI x1, 0     — 2B RVC, not a control instruction
BEQ = 0x00000463  # BEQ x0, x0, +8  — 4B direct conditional (BTB member)
JAL = 0x0080006F  # JAL x0, +8      — 4B direct unconditional
C_BEQZ = 0xC001  # C.BEQZ x8, +0   — 2B direct conditional (BTB member)


def pack(words):
    """word list -> little-endian 8-byte-aligned fetch-buffer word.

    `words` is a list of (byte_offset, 32-bit encoding); the buffer holds
    the concatenation at the given offsets (offset 0 = buffer PC).
    """
    buf = 0
    for off, val in words:
        buf |= (val & 0xFFFFFFFF) << (off * 8)
    return buf


def window_words(*vals):
    """Pack 4-byte instructions contiguously from offset 0."""
    return pack([(4 * i, v) for i, v in enumerate(vals)])


def make_pt(pc, buf, cache_blk=64):
    """PerThreadFetchCL parked in Running with `buf` live at `pc` in `_AB0`.

    Restated for ADR-0052 D14 rule 1: the rotating "active" buffer index is deleted.
    The slots have FIXED roles — `_AB0` holds the older bytes, the fetch target being
    assembled, `_AB1` the look-ahead — so a fixture that wants "the walk has the
    window in hand" stages `_AB0` and nothing else.
    """
    pt = make_per_thread_fetch(cfg_cache_blk_size=cache_blk)
    pt._pending_status = FetchStatus.Running
    pt._pending_pc = pc
    pt._pending_fetch_buf_valid[_AB0] = True
    # FetchCL/Fetch block tests align the line PC with _align_to_buffer.
    pt._pending_fetch_buf_pc[_AB0] = pc & ~(cache_blk - 1)
    pt._pending_fetch_buf[_AB0] = buf
    return pt


def v2_ft(pt, **kwargs):
    """Tick `pt` against the delta's fetch-target facts, carried on `_AB0`'s STAMP.

    Restated for ADR-0052 D13 ruling 1: `PerThreadFetchTickReq` no longer carries any
    `pt_ftq_*` HEAD field — Fetch holds no copy of the queue's head, and the FT the
    cycle assembles is the stamp that filled `_AB0` (created when that target was
    REQUESTED, ADR-0052 D9.1; ruling 4 makes the row on the instructions the
    request-time row).  So the delta's §2.1 facts — `start_pc`, `end_pc`, `is_branch`,
    `predicted_taken`, `bb_idx`, `window_base`, `slots_valid` — are written into the
    stage here, under the names the stamp uses, and the request itself carries only the
    cursor, which these pins leave un-presented: no cursor, no request (D13 ruling 2,
    "no entry to pop, no fill").

    ADR-0052 D13-as-built 3 is the other half the pins below rely on: the stage settles
    on the target's RANGE covering the PC (`start_pc <= pc < end_pc`), not on a window
    match, because a fetch target's `start_pc` is window-aligned only by accident.
    """
    pt._pending_fetch_buf_ft[_AB0] = FetchTargetStamp(
        start_pc=kwargs.pop("pt_ftq_start_pc", 0),
        end_pc=kwargs.pop("pt_ftq_end_pc", 0),
        bb_idx=kwargs.pop("pt_ftq_bb_idx", None),
        window_base=kwargs.pop("pt_ftq_window_base", 0),
        slots_valid=kwargs.pop("pt_ftq_slots_valid", 0),
        pred_target=kwargs.pop("pt_ftq_pred_target", 0),
        is_branch=kwargs.pop("pt_ftq_is_branch", False),
        branch_taken=kwargs.pop("pt_ftq_predicted_taken", False),
    )
    assert not kwargs, f"unmapped tick-request fields: {sorted(kwargs)}"
    return PerThreadFetchTickReq()


def drain(pt):
    return pt.drain_fetch_queue(16)


# ======================================================================
# §2.1 — `slot` is the ABSOLUTE window slot
# ======================================================================


class TestAbsoluteSlotIndex:
    """Delta §2.1: `slot = (key - window_base) >> 1`, absolutely indexed.

    A transposed (FT-relative) index would mis-attribute members: for an
    FT starting mid-window, member 0 sits at window slot 5, not slot 0.

    ADR-0051 moves the numerator from the START to the LAST-2-BYTE KEY, and the
    reason is not tidiness: `slots_valid`'s bit position IS the key slot, because
    the BTB record's `offset` is it. An attach computed from the start reads the
    slot BELOW every 32-bit member — a non-member stamped as one, and the member
    stamped as nothing.
    """

    def test_member_at_absolute_slot_5_of_the_window(self):
        """FT start_pc 0x1008 in window 0x1000; the 4B member keys at slot 5."""
        # window 0x1000: 0x1000 addi, 0x1004 addi, 0x1008 beq (member),
        #                0x100c addi
        pt = make_pt(
            0x1008, window_words(ADDI, ADDI, BEQ, ADDI)
        )
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1008,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=True,
            pt_ftq_pred_target=0x2000,
            pt_ftq_bb_idx=9,
            pt_ftq_window_base=0x1000,
            # member beq@0x1008: key = 0x1008 + 4 - 2 = 0x100A = slot 5
            pt_ftq_slots_valid=0b0000000000100000,
        )
        pt.tick(req)
        insts = drain(pt)
        assert len(insts) > 0, "no instruction was fetched"
        members = [i.fd_inst_pc for i in insts if i.fd_inst_is_member]
        assert members == [0x1008], (
            "the member's KEY slot must select the member at 0x1008; got "
            f"members at {[hex(p) for p in members]}"
        )

    def test_member_absent_from_slots_valid_is_not_a_member(self):
        """The instruction at the same PC is not a member when its bit is 0."""
        pt = make_pt(0x1008, window_words(ADDI, ADDI, BEQ, ADDI))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1008,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_pred_target=0x1010,
            pt_ftq_bb_idx=9,
            pt_ftq_window_base=0x1000,
            pt_ftq_slots_valid=0,  # no members in this window
        )
        pt.tick(req)
        insts = drain(pt)
        assert len(insts) > 0
        assert not any(i.fd_inst_is_member for i in insts), (
            "slots_valid=0 must mark no instruction as a member"
        )


# ======================================================================
# §2.1 / §5.2 (F-29) — is_exit is `>=`, not `==`
# ======================================================================


# ======================================================================
# The crossing instruction: ADR-0052 D9.4 replaced the FT CARRY with the
# same-cycle STRADDLE, so `TestFTCarryLifetime` is deleted.
#
#   REMOVED: test_an_ft_that_claims_the_instruction_supersedes_the_carry
#   REMOVED: test_a_squash_drops_the_carry_with_the_path_that_owed_it
#   Their subject is the latched halfword (`_pending_carry_valid/_pc/_half/
#   `_pending_carry_next_ft`) and the two events that owned it — and that latch no
#   longer exists.  ADR-0052 D9.4 (`_complete_straddle`, per_thread_fetch_cl.py)
#   assembles the instruction whose KEY is the successor's slot 0 IN THE
#   PREDECESSOR'S CYCLE, reading the tail out of `_AB1`, so there is no carried
#   halfword to supersede and none to drop, and the SMC-vs-squash distinction the
#   class guarded has no state to be wrong about.  What replaced it — the tail is a
#   WAIT, never a guess, and the look-ahead's own stamp is the attribution — is
#   pinned in `TestIsExitGeTest` below; that a squash forces BOTH slots empty is
#   pinned by `TestOnlySquashForcesEmpty` in test_fetch_v2_d14_two_slot_fill.py.
#   The measured history stays where it belongs, in the plan: dropping a carried
#   tail on a store-to-fetch invalidation is what made `memcpy` emit
#   `pc=0x80002780 mach=0x4501fed7` and decode it as a `vsetvl`.
# ======================================================================


class TestIsExitGeTest:
    """Delta §5.2's `>=` stands; ADR-0051 §0.2(6) moved the CROSSING case out.

    The `>=` form exists because a terminal-less FT may end on an edge the
    instruction stream does not tile exactly, and the FT still needs one exit to
    carry its prediction. What it used to also select — the instruction that
    OVERRUNS the edge — is no longer this FT's: a 32-bit instruction at `end_pc - 2`
    has its LAST 2 bytes (its key, its record, its row) in the successor FT.

    Restated for ADR-0052 D9.4: those bytes are not latched in a carry any more —
    `_complete_straddle` assembles the instruction IN THE PREDECESSOR'S CYCLE out of
    `_AB0`'s low halfword and `_AB1`'s high one, and attributes it with `_AB1`'s
    stamp, because "a queued target cannot be re-formed before its predecessor is
    released".  The tail being absent is a WAIT, never a guess and never a
    mis-attribution, and the look-ahead slot is only usable when its own window
    starts at the key — which is why the fixture below ends `_AB0` on the 32-byte
    window edge (the terminal-less all-NT FT of delta §5.2, BAC's own law).
    """

    #: `addi`s tiling window 0x1000 up to 0x101C, then the 4-byte BEQ at 0x101E: its
    #: low halfword is the window's last granule, its key 0x1020 is the successor's
    #: first one, and its exclusive `end_pc` for the predecessor is 0x1020.
    STRADDLE_BUF = (ADDI << (0 * 8)) | (ADDI << (4 * 8)) | (BEQ << (0x1E * 8))

    def _at_the_edge(self):
        """`_AB0` = the terminal-less all-NT FT [0x1000,0x1020), PC on the crossing."""
        pt = make_pt(0x101E, self.STRADDLE_BUF)
        pt._pending_fetch_buf_ft[_AB0] = FetchTargetStamp(
            start_pc=0x1000,
            end_pc=0x1020,
            is_branch=True,  # terminal-less all-NT: is_branch=1
            branch_taken=False,
            pred_target=0,  # §2.2: no jump at an all-NT edge
            bb_idx=3,
            window_base=0x1000,
            slots_valid=0,
        )
        return pt

    def test_an_instruction_overrunning_the_ft_end_waits_for_the_look_ahead(self):
        """The crossing instruction is not emitted, and the wait costs nothing.

        Restated from `_is_carried_not_emitted`: the other half of the law used to be
        "the low halfword is latched"; ADR-0052 D9.4 deleted the latch, so the half
        that remains is that the predecessor must not guess.  `_AB1` holds nothing, so
        `_complete_straddle` refuses, the walk stops, and — because a wait is not an
        abandonment (D14 rule 2 lists what raises `C`, and this is not one of them) —
        `_AB0` keeps its target for the next cycle.  Nothing pops either: the fill is
        the only pop (D14 rule 3).
        """
        pt = self._at_the_edge()
        resp = pt.tick(PerThreadFetchTickReq())
        insts = drain(pt)
        assert insts == [], (
            "the instruction that overruns end_pc was emitted from half its bytes: "
            f"{[hex(i.fd_inst_pc) for i in insts]}"
        )
        assert pt._pending_perf_straddle_waited == 1, (
            "the refusal was not counted, so the ELF-level wait census is measuring "
            "nothing"
        )
        assert pt.get_stage_valid(_AB0) is True, (
            "a wait emptied the slot: the predecessor's target is gone and the "
            "crossing instruction can never be assembled"
        )
        assert pt._pending_ab_used[_AB0] is False, (
            "the walk treated a wait as an abandonment (D14 rule 2)"
        )
        assert pt._pending_pc == 0x101E
        assert resp.pt_ftq_pop_req is False

        # Forward progress: the look-ahead lands, and the SAME instruction appears.
        pt._pending_fetch_buf_valid[_AB1] = True
        pt._pending_fetch_buf_pc[_AB1] = 0x1020
        pt._pending_fetch_buf[_AB1] = (BEQ >> 16) & 0xFFFF  # the tail halfword
        pt._pending_fetch_buf_ft[_AB1] = FetchTargetStamp(
            start_pc=0x1020,
            end_pc=0x1022,
            bb_idx=7,
            window_base=0x1020,
            slots_valid=0b1,  # key 0x1020 is slot 0 of window 0x1020
            is_branch=True,
            branch_taken=True,
            pred_target=0x2000,
        )
        resp2 = pt.tick(PerThreadFetchTickReq())
        assert [i.fd_inst_pc for i in drain(pt)] == [0x101E], (
            "the tail arrived and the crossing instruction still was not assembled"
        )
        assert resp2.pt_ftq_pop_req is False, (
            "D13 as-built 2: `_complete_straddle` retires the predecessor without a "
            "same-cycle refill — two fills in one cycle would be two pops"
        )

    def test_the_look_ahead_completes_the_crossing_instruction_with_its_own_row(self):
        """ADR-0051 §0.2(6)/(7) — the ATTRIBUTION, plan §5 pin 5's fetch-level half.

        The successor starts exactly at the crossing instruction's KEY, and the
        completed instruction is emitted with the SUCCESSOR's `bb_idx`, member bit and
        prediction — which is the whole reason the straddle reads `_AB1`'s stamp: the
        resolve and the training both name the row that PREDICTED the branch, and a
        DynInst carrying the fetching FT's row is what livelocked `memcpy` at its first
        straddling branch (the plan's WP2 blocker).

        Restated from `_completes_the_carry_with_its_own_row`: the mechanism is now one
        cycle earlier (D9.4) and the two slots are fixed-role (D14 rule 1), so the
        successor's facts are `_AB1`'s stamp, not a second tick's head.
        """
        pt = self._at_the_edge()
        pt._pending_fetch_buf_valid[_AB1] = True
        pt._pending_fetch_buf_pc[_AB1] = 0x1020
        pt._pending_fetch_buf[_AB1] = (BEQ >> 16) & 0xFFFF
        pt._pending_fetch_buf_ft[_AB1] = FetchTargetStamp(
            start_pc=0x1020,
            end_pc=0x1022,
            bb_idx=7,
            window_base=0x1020,
            slots_valid=0b1,
            is_branch=True,
            branch_taken=True,
            pred_target=0x2000,
        )
        pt.tick(PerThreadFetchTickReq())
        insts = drain(pt)
        carried = [i for i in insts if i.fd_inst_pc == 0x101E]
        assert len(carried) == 1, (
            f"the straddle emitted {[hex(i.fd_inst_pc) for i in insts]} — the "
            "crossing instruction never appeared"
        )
        c = carried[0]
        assert c.fd_inst_bb_idx == 7, (
            "the crossing instruction was attributed to the FETCHING FT's row (3); "
            "the resolve would then train a row that never predicted it"
        )
        assert c.fd_inst_size == 4 and c.fd_inst_is_branch is True, (
            "the halves were not assembled into the real 4-byte branch"
        )
        assert c.fd_inst_is_member is True, (
            "the look-ahead's member bit at the KEY slot was not read for the "
            "instruction whose key opened it"
        )
        assert c.fd_inst_slot == 0, "(0x1020 - 0x1020) >> 1 = 0 of the successor window"
        assert c.fd_inst_pred_taken is True, (
            "the look-ahead's prediction must ride the instruction that IS its terminal"
        )
        assert c.fd_inst_pred_pc == 0x2000
        # D14 rule 4: the emission spent the look-ahead's one-granule target, so the
        # assembly PC takes THAT target's own terminal — the stop-and-jump whose
        # absence froze `memcpy`.
        assert pt._pending_pc == 0x2000
        assert pt._pending_ab_used[_AB0] is True
        assert pt._pending_ab_used[_AB1] is True, (
            "the straddle completed the look-ahead's target too, so both slots are "
            "finished with in this cycle (D14 rule 2)"
        )
        assert pt._pending_perf_straddle_emitted == 1

    def test_no_instruction_after_the_crossing_exit_is_fetched(self):
        """The FT stops at its exclusive end and nothing past it is fetched.

        Restated by ADR-0051: the reason nothing past `end_pc` is fetched is no longer
        that the crossing instruction was the exit.  Restated again by ADR-0052 D13:
        the walk's PC stops at the boundary of the target `_AB0` names and the crossing
        granule belongs to the successor, so this FT's last emitted instruction ends
        before the edge — and with no look-ahead staged the crossing instruction is
        waited for, not guessed (see the pin above).
        """
        buf = pack([(0, ADDI), (4, ADDI), (8, C_ADDI), (10, BEQ)])
        pt = make_pt(0x1000, buf)
        req = v2_ft(
            pt,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x100C,
            pt_ftq_is_branch=True,
            pt_ftq_pred_target=0,
            pt_ftq_bb_idx=3,
            pt_ftq_window_base=0x1000,
        )
        pt.tick(req)
        insts = drain(pt)
        assert max(i.fd_inst_pc for i in insts) == 0x1008
        # No instruction of this FT satisfies `pc + size >= end_pc`: the c.addi at
        # 0x1008 ends at 0x100A and the only thing that reached the edge was the
        # crossing beq. That is the shape §0.2(6) leaves behind — a FT whose last
        # granule begins a 32-bit instruction has no exit instruction of its own, and
        # that is correct, because no BB ends there (ADR-0051 C1).
        exits = [
            i for i in insts if i.fd_inst_pc + i.fd_inst_size >= 0x100C
        ]
        assert exits == [], (
            f"an exit was selected at {[hex(i.fd_inst_pc) for i in exits]} in a FT "
            "whose tail granule belongs to the successor (member-free FT ⇒ no "
            "BB ends here)"
        )


# ======================================================================
# §2.1 — the FT-exit facts that survive the (removed) mark ①
# ======================================================================


class TestFTExitFactsForBranchlessAndMemberFTs:
    """The two FT shapes the deleted mark ① distinguished, asserted on the
    facts that are still on the interface.

    Delta §2.1's mark was `end_of_bb = is_exit ∧ ftq_is_branch`; Fix 6
    (plan-set remove-v1 step 3) removed it, because its only consumer was the
    ROB's block-end bit and the §3.3 release rule keys on the `bb_idx`
    disagreement alone.  What remains, and what these tests pin, is the shape
    distinction itself:

    * a branch-LESS FT still fetches its whole window and its exit still
      carries the exit-scoped FT prediction (the BB simply does not end
      there);
    * an all-NT member FT (is_branch=1, pred_target=0) fetches to the window
      edge with its prediction NOT taken.
    """

    def test_branchless_ft_exit_is_not_a_branch(self):
        """is_branch=0: the whole window is fetched; the exit is a plain
        instruction, so no FT-level direction applies."""
        pt = make_pt(0x1000, window_words(ADDI, ADDI, ADDI, ADDI))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=False,  # branch-less FT: the BB continues
            pt_ftq_pred_target=0x1010,
            pt_ftq_bb_idx=11,
            pt_ftq_window_base=0x1000,
        )
        pt.tick(req)
        insts = drain(pt)
        assert [i.fd_inst_pc for i in insts] == [
            0x1000,
            0x1004,
            0x1008,
            0x100C,
        ]
        assert not any(i.fd_inst_is_branch for i in insts), (
            "a branch-less FT's exit is not a control transfer"
        )
        assert insts[-1].fd_inst_pred_taken is False

    def test_all_nt_member_ft_edge_is_fetched_and_not_taken(self):
        """is_branch=1 ∧ pred_target=0 (all-NT edge FT): the window is
        streamed to the edge instruction with the prediction not taken."""
        pt = make_pt(0x1000, window_words(ADDI, ADDI, BEQ, ADDI))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=False,
            pt_ftq_pred_target=0,
            pt_ftq_bb_idx=5,
            pt_ftq_window_base=0x1000,
            # the FTQ's member is the 4B instruction at 0x1004: key 0x1006 = slot 3
            pt_ftq_slots_valid=0b1000,
        )
        pt.tick(req)
        insts = drain(pt)
        assert insts[-1].fd_inst_pc == 0x100C
        assert insts[-1].fd_inst_pred_taken is False
        # The member bit rides on the window slot, not on pre-decode: the
        # instruction the FTQ marks as a member is the one at 0x1004.
        by_pc = {i.fd_inst_pc: i for i in insts}
        assert by_pc[0x1004].fd_inst_is_member is True
        assert by_pc[0x1004].fd_inst_slot == 3, (
            "slot is the ABSOLUTE window slot of the KEY: "
            "(0x1004 + 4 - 2 - 0x1000) >> 1 = 3"
        )


# ======================================================================
# §2.1 — the FT-level prediction stays exit-scoped
# ======================================================================


class TestPredictionStaysExitScoped:
    """Delta §2.1: interior members never inherit pred_taken / pred_target."""

    def test_interior_member_does_not_inherit_the_ft_prediction(self):
        pt = make_pt(0x1000, window_words(ADDI, BEQ, ADDI, BEQ))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=True,
            pt_ftq_pred_target=0x3000,
            pt_ftq_bb_idx=7,
            pt_ftq_window_base=0x1000,
            # members beq@0x1004 (key 0x1006 = slot 3) and beq@0x100c
            # (key 0x100E = slot 7)
            pt_ftq_slots_valid=0b10001000,
        )
        pt.tick(req)
        insts = drain(pt)
        by_pc = {i.fd_inst_pc: i for i in insts}
        # 0x1000 addi: not the exit -> no prediction
        assert by_pc[0x1000].fd_inst_pred_taken is False
        # 0x1004 beq: an interior member (a branch that is NOT the FT
        # exit) -> it carries is_branch=1 but must NOT carry pred_taken
        # nor the FT's pred_pc.
        interior = by_pc[0x1004]
        assert interior.fd_inst_is_branch is True
        assert interior.fd_inst_pred_taken is False, (
            "an interior member must not inherit the FT-level pred_taken"
        )
        assert interior.fd_inst_pred_pc == 0x1008, (
            "an interior member's pred_pc is its fallthrough, not the FT target"
        )
        # 0x100c beq: the FT exit (end_pc 0x1010) -> carries the prediction
        exit_inst = by_pc[0x100C]
        assert exit_inst.fd_inst_pred_taken is True
        assert exit_inst.fd_inst_pred_pc == 0x3000


# ======================================================================
# §2.1 — the derived facts are attached; `k_cnt` is NOT
# ======================================================================


class TestAttachedFactsAndKcntAbsence:
    """Delta §2.1: attach `{bb_idx, is_member, slot}`; no `k_cnt` anywhere."""

    def test_bb_idx_is_attached_to_every_instruction_including_members(self):
        pt = make_pt(0x1000, window_words(ADDI, BEQ, ADDI, BEQ))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_pred_target=0x1010,
            pt_ftq_bb_idx=42,
            pt_ftq_window_base=0x1000,
            # members beq@0x1004 (KEY slot 3) and beq@0x100C (KEY slot 7)
            pt_ftq_slots_valid=0b10001000,
        )
        pt.tick(req)
        insts = drain(pt)
        assert len(insts) == 4
        assert all(i.fd_inst_bb_idx == 42 for i in insts), (
            "every instruction of the FT carries the FT's bb_idx (delta §1.2: "
            "a BB's FTs share one bb_idx)"
        )

    def test_no_k_cnt_field_exists_anywhere(self):
        """Delta §2.1: k_cnt is derived at the BPU; assert its absence."""
        from dataclasses import fields

        from o3.interfaces.decode_rename_ifc import DynInstDecodeRename
        from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode
        from o3.interfaces.rename_types import DynInstRename
        from o3.rob_cl import ROBEntry

        for cls in (
            DynInstFetchDecode,
            DynInstDecodeRename,
            DynInstRename,
        ):
            names = {f.name for f in fields(cls)}
            assert not [n for n in names if "k_cnt" in n], (
                f"{cls.__name__} must not carry a k_cnt field (delta §2.1)"
            )
        rob_names = {n for n in dir(ROBEntry) if not n.startswith("__")}
        assert not [n for n in rob_names if "k_cnt" in n], (
            "no ROB field for k_cnt (delta §2.1)"
        )

    def test_no_k_cnt_on_the_fetch_tick_request_or_response(self):
        from dataclasses import fields

        from o3.interfaces.per_thread_fetch_ifc import (
            PerThreadFetchTickReq,
            PerThreadFetchTickResp,
        )

        for cls in (PerThreadFetchTickReq, PerThreadFetchTickResp):
            names = {f.name for f in fields(cls)}
            assert not [n for n in names if "k_cnt" in n]


# ======================================================================
# §2.3 — the control-miss re-expression
# ======================================================================


class TestControlMissReExpression:
    """Delta §2.3: "a predicted-taken FT whose exit instruction is not a
    control instruction".

    Under v2 `end_of_bb` implies `is_branch`, so the landed predicate
    `(not is_branch) ∧ end_of_bb ∧ predicted_taken` has an always-false
    first conjunct and never fires.  These tests pin the re-expression:
    the trigger must fire for a predicted-taken FT whose exit is a plain
    ALU instruction, and must NOT fire for a predicted-taken FT whose
    exit IS a control instruction.
    """

    def test_predicted_taken_ft_with_non_control_exit_is_a_control_miss(self):
        pt = make_pt(0x1000, window_words(ADDI, ADDI, ADDI, ADDI))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=True,
            pt_ftq_pred_target=0x9000,
            pt_ftq_bb_idx=9,
            pt_ftq_window_base=0x1000,
        )
        resp = pt.tick(req)
        assert resp.pt_bac_resteer_req_valid is True, (
            "a predicted-taken FT whose exit (0x100c) is not a control "
            "instruction must resteer BAC (delta §2.3)"
        )
        assert resp.pt_bac_resteer_req_pc == 0x1010, (
            "the resteer PC is the fallthrough past the mis-predicted exit"
        )
        # ADR-0052 D13 ruling 3 / D14 rule 3: THE FILL IS THE ONLY POP.  A control
        # miss retires the slot it was assembling (`_retire_stage` -> `C`) and
        # discards the ledger, and asks the queue for NOTHING; the pop belongs to
        # the cycle whose fill takes a claim.
        assert pt._pending_ab_used[_AB0] is True
        assert resp.pt_ftq_pop_req is False
        assert pt._pending_peek_rearm_raise is True, (
            "the resteer destroys the prefetch buffer and arms the cursor re-arm for "
            "the edge (D13 as-built, the `memcpy` freeze fix); the raise is the veto "
            "that holds the request port this cycle"
        )
        assert resp.pt_icache_req_valid is False, (
            "a cycle whose ledger is being destroyed asks for nothing"
        )

    def test_trigger_fires_without_the_ft_level_mark_one(self):
        """The re-expressed trigger is a fact about the EXIT instruction, so
        it must fire even when the FT-level mark ① is unavailable.

        A head with `branch_taken=1` but `is_branch=0` carries a prediction
        the FT does not back with a BB end: under the landed v1 predicate
        `(not is_branch) ∧ end_of_bb ∧ predicted_taken` the middle conjunct
        is False and the check silently does NOT fire, so Fetch would
        instead follow the bogus prediction.  The delta §2.3 form
        ("a predicted-taken FT whose exit instruction is not a control
        instruction") fires.
        """
        pt = make_pt(0x1000, window_words(ADDI, ADDI, ADDI, ADDI))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=False,  # no BB end -> mark ① is unavailable
            pt_ftq_predicted_taken=True,
            pt_ftq_pred_target=0x9000,
            pt_ftq_bb_idx=9,
            pt_ftq_window_base=0x1000,
        )
        resp = pt.tick(req)
        assert resp.pt_bac_resteer_req_valid is True, (
            "a predicted-taken FT whose exit (0x100c) is not a control "
            "instruction must resteer BAC (delta §2.3)"
        )
        assert resp.pt_bac_resteer_req_pc == 0x1010

    def test_predicted_taken_ft_with_a_control_exit_is_not_a_control_miss(self):
        pt = make_pt(0x1000, window_words(ADDI, ADDI, ADDI, BEQ))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=True,
            pt_ftq_pred_target=0x9000,
            pt_ftq_bb_idx=9,
            pt_ftq_window_base=0x1000,
        )
        resp = pt.tick(req)
        assert resp.pt_bac_resteer_req_valid is False, (
            "a correctly predicted control exit is not a control miss"
        )


# ======================================================================
# §2.2 — stop-and-jump and the branch-less / all-NT continuation
# ======================================================================


class TestStopAndJumpV2:
    """Delta §2.2: predicate unchanged (`pred_target != 0`); the new legal
    state `is_branch=1 ∧ pred_target=0` continues to the next FT."""

    def test_all_nt_edge_ft_does_not_jump_and_pops(self):
        pt = make_pt(0x1000, window_words(ADDI, ADDI, BEQ, ADDI))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=False,
            pt_ftq_pred_target=0,  # A-3 sentinel
            pt_ftq_bb_idx=5,
            pt_ftq_window_base=0x1000,
        )
        resp = pt.tick(req)
        # No jump: the next-cycle PC is the FT's exclusive end (the next
        # FT's start_pc), which the normal linear commit already records.
        assert pt._pending_pc == 0x1010, (
            "an all-NT ending FT must continue to the next FT's start_pc"
        )
        # ADR-0052 D13 ruling 3 / D14 rule 3: consuming the target marks `_AB0`
        # used and pops nothing; the queue is released at the NEXT cycle's fill.
        assert pt._pending_ab_used[_AB0] is True
        assert resp.pt_ftq_pop_req is False

    def test_taken_terminal_still_jumps_to_the_predicted_target(self):
        pt = make_pt(0x1000, window_words(ADDI, BEQ, ADDI, ADDI))
        req = v2_ft(pt, 
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1008,  # terminal beq at 0x1004, 4B: key+2 = 0x1008
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=True,
            pt_ftq_pred_target=0x8000,
            pt_ftq_bb_idx=2,
            pt_ftq_window_base=0x1000,
            pt_ftq_slots_valid=0b0100,  # terminal beq@0x1004 -> KEY slot 3
        )
        resp = pt.tick(req)
        assert pt._pending_pc == 0x8000, (
            "a terminal with pred_target != 0 still stop-and-jumps"
        )
        # ADR-0052 D13 ruling 3 / D14 rule 3: the stop-and-jump RETIRES the slot
        # (marks it `C`) and raises no pop; the pair left the queue and the ledger
        # together when this target was FILLED.
        assert pt._pending_ab_used[_AB0] is True
        assert resp.pt_ftq_pop_req is False


# ======================================================================
# §5.4 — the headline: downstream "FT terminal" inference
# ======================================================================


class TestDownstreamTerminalInference:
    """Delta §5.4: "Rename/ROB/Dispatch/FUPool need zero change" was never
    checked against the combined (multi-member) FT.

    **The risk this class was written for is GONE, and the class is kept to
    pin that it is.**  The failure it guarded was a downstream block inferring
    "is this the FT terminal" from `is_branch` alone.  There is no longer a
    terminal bit to infer: Fix 6 (2026-09-22, plan-set remove-v1 step 3)
    removed the whole block-end chain, and the §3.3 release rule keys on the
    commit's `bb_idx` disagreement alone.  `is_branch` therefore has NO
    downstream terminal meaning to get wrong.

    What still must hold -- and is what these tests now drive -- is that the
    `bb_idx` the FTQ attaches is carried intact through the real
    Rename → ROB path (it is the ONLY row attribution the release rule has,
    so losing it would strand a row), including for an interior member, whose
    branch-ness must not perturb it.
    """

    @staticmethod
    def _mk_dr(seqnum, pc, is_branch, pred_taken=False, bb_idx=7):
        from o3.interfaces.decode_rename_ifc import DynInstDecodeRename
        from o3.interfaces.types import RegId

        i = DynInstDecodeRename()
        i.dr_inst_seqnum = seqnum
        i.dr_inst_tid = 0
        i.dr_inst_pc = pc
        i.dr_inst_pred_pc = pc + 4
        i.dr_inst_size = 4
        i.dr_inst_op_class = 1  # IntAluOp
        i.dr_inst_num_dests = 1
        i.dr_inst_flat_dest_reg[0] = RegId(reg_class=0, index=0)
        i.dr_inst_is_branch = is_branch
        i.dr_inst_pred_taken = pred_taken
        i.dr_inst_bb_idx = bb_idx
        return i

    def _drive_to_rob(self, insts):
        from pymtl3 import Component, DefaultPassGroup

        from o3.interfaces.decode_rename_ifc import DecodeToRenameReq
        from o3.rename_cl import RenameCL
        from o3.rob_cl import ROBCL

        class Top(Component):
            def construct(s):
                s.rm = ROBCL(
                    cfg_rob_size=16,
                    cfg_max_threads=1,
                    cfg_insert_width=4,
                    cfg_commit_width=4,
                )
                s.ren = RenameCL(
                    cfg_rename_width=8,
                    cfg_max_threads=1,
                    cfg_num_phys_regs_per_class=[16, 16, 8, 8, 4, 2, 0, 8],
                    cfg_num_arch_regs_per_class=[8, 8, 4, 4, 2, 1, 0, 1],
                )
                s.ren.rob_insert //= s.rm.rob_insert

        top = Top()
        top.apply(DefaultPassGroup())
        top.sim_reset()

        req = DecodeToRenameReq()
        lst = list(req.dr_insts)
        while len(lst) < len(insts):
            lst.append(None)
        for i, x in enumerate(insts):
            lst[i] = x
            req.dr_valid[i] = True
        req.dr_insts = lst
        req.dr_size = len(insts)
        top.ren.decode_from(req)
        for _ in range(10):
            top.sim_tick()
        return top

    def test_an_interior_member_carries_its_bb_idx_to_the_rob(self):
        """A member branch that is not the FT exit: its `bb_idx` reaches the
        ROB unchanged.  That index is the ONLY row attribution the §3.3
        release rule has, so an interior member must not lose it."""
        inst = self._mk_dr(1, 0x1000, is_branch=True, pred_taken=False)
        top = self._drive_to_rob([inst])
        assert top.rm.get_count(0) == 1, "the member never reached the ROB"
        e = top.rm.get_entry(0)
        assert e.bb_idx == 7, (
            "the D→R `bb_idx` did not survive Rename → ROB: the commit would "
            "carry no row attribution and its row could never be released"
        )

    def test_a_non_branch_instruction_carries_its_bb_idx_to_the_rob(self):
        """The negative control: branch-ness must not gate the attribution.
        A plain instruction's `bb_idx` rides through exactly the same path."""
        inst = self._mk_dr(1, 0x1000, is_branch=False)
        top = self._drive_to_rob([inst])
        e = top.rm.get_entry(0)
        assert e.bb_idx == 7

    def test_the_rob_carries_no_terminal_bit_at_all(self):
        """The removal, pinned structurally: `ROBEntry` exposes NO block-end
        or terminal field, and the head view carries none either.

        This is the counterpart of the old "exactly one terminal carrier"
        assertion -- the count is now ZERO, on purpose (Fix 6).  A
        re-introduced terminal bit would fail here.
        """
        from o3.interfaces.commit_rob_ifc import ROBHeadInst
        from o3.rob_cl import ROBEntry

        for cls in (ROBEntry, ROBHeadInst):
            names = {n for n in dir(cls) if not n.startswith("__")}
            terminal_like = {
                n
                for n in names
                if "end_of_bb" in n
                or "terminal" in n
                or n in ("is_terminal", "ft_exit")
            }
            assert terminal_like == set(), (
                f"{cls.__name__} still carries a block-end/terminal field "
                f"({sorted(terminal_like)}): Fix 6 removed the whole chain "
                f"and the release rule needs only the `bb_idx` disagreement"
            )

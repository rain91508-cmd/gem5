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
from o3.interfaces.types import TermKind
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

    Restated for ADR-0052 D16: `pc` is no longer written to a stored assembly PC (that
    state is deleted). It is written as the POINTER, at the granule `pc` names inside
    the staged window — the same expression `_load_stage_at`/'`get_pc()`' use, so a
    fixture that parks the assembly mid-window says so positionally. When `pc` is the
    window base this is granule 0, which is what the seating law would produce anyway.
    """
    pt = make_per_thread_fetch(cfg_cache_blk_size=cache_blk)
    pt._pending_status = FetchStatus.Running
    pt._pending_fetch_buf_valid[_AB0] = True
    # FetchCL/Fetch block tests align the line PC with _align_to_buffer.
    base = pc & ~(cache_blk - 1)
    pt._pending_fetch_buf_pc[_AB0] = base
    pt._pending_fetch_buf[_AB0] = buf
    pt._pending_ptr = (pc - base) // 2  # D16: the position `pc` described
    return pt


def _term_slot(end_pc, window_base):
    """The producer's own position expression (ADR-0052 D16).

    A fixture that stages a fetch target is playing BAC's part, so it states the
    terminal's slot the way BAC does -- `(end_pc - window_base)/2 - 1` -- rather
    than inventing a position the producer would never derive.
    """
    return -1 if not end_pc else (end_pc - window_base) // 2 - 1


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
    _end = kwargs.pop("pt_ftq_end_pc", 0)
    _wbase = kwargs.pop("pt_ftq_window_base", 0)
    _taken = kwargs.pop("pt_ftq_predicted_taken", False)
    pt._pending_fetch_buf_ft[_AB0] = FetchTargetStamp(
        start_pc=kwargs.pop("pt_ftq_start_pc", 0),
        end_pc=_end,
        bb_idx=kwargs.pop("pt_ftq_bb_idx", None),
        window_base=_wbase,
        slots_valid=kwargs.pop("pt_ftq_slots_valid", 0),
        pred_target=kwargs.pop("pt_ftq_pred_target", 0),
        is_branch=kwargs.pop("pt_ftq_is_branch", False),
        term_kind=(
            int(TermKind.TAKEN) if _taken else int(TermKind.NO_TERMINAL)
        ),
        term_slot=_term_slot(_end, _wbase),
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
            term_kind=int(TermKind.NO_TERMINAL),
            term_slot=15,  # the window edge IS the last granule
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
        assert pt._pending_ptr == 15, (
            "a wait moved the assembly: the crossing granule is re-reached next cycle "
            "with the predecessor still in place"
        )
        # ADR-0052 D16: the address is a VIEW of the position, not the state.
        assert pt.get_pc() == 0x101E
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
            term_kind=int(TermKind.TAKEN),
            term_slot=0,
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
            term_kind=int(TermKind.TAKEN),
            term_slot=0,
            pred_target=0x2000,
        )
        resp = pt.tick(PerThreadFetchTickReq())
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
        # D14 rule 4 as restated by ADR-0052 D16: the emission spent the look-ahead's
        # whole one-granule target, and there is NO jump to its `pred_target` any more.
        # The straddle SEATS the pointer in `_AB1` at its second granule (its first was
        # this instruction's tail); the prediction rides the DynInst above, and the
        # successor's own path is what the next presented target — BAC's, not a choice
        # made here — will seat the next fill on.
        assert pt._pending_ptr == pt._cfg_window_granules + 1, (
            "the straddle did not seat the assembly on the look-ahead's second "
            f"granule: ptr={pt._pending_ptr}"
        )
        # The response's `pt_new_pc` is the pointer's description against the stage the
        # walk assembled (Phase 3, before the cycle's slot teardown); the spent
        # look-ahead's own granule 1 is 0x1022.
        assert resp.pt_new_pc == 0x1022, (
            "the assembled position is not the look-ahead's second granule: the "
            "assembly jumped instead of seating"
        )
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
# #128 — the straddle's granule-0 read is safe only while base == key
# ======================================================================


class TestStraddleGranuleZeroIsKeyedByTheBase:
    """#128: `_complete_straddle`'s granule-0 read is the KEY's bytes only at base == key.

    The straddle reads `_pending_fetch_buf[_AB1] & 0xFFFF` — offset 0 of the staged
    buffer — as the emitted instruction's high half, then seats the pointer at
    `SLOTS + 1` because that granule was the tail.  Both halves mean "the key's bytes
    are at offset 0", which is true only while the stage's byte base IS the key.

    D16 permits a target to start MID-WINDOW, and a fill of such a target stages it
    with `_pending_fetch_buf_pc == align(start_pc) < start_pc` (the fill takes the
    aligned window; the stamp keeps the target's own first granule).  On that shape
    the straddle's offset-0 read would take the window base's granule, not the key's.
    The guard's base check is what refuses it, and this pin is that refusal.

    No current law produces a mid-window straddle — the walk triggers on
    `granule == term_slot`, and a terminal-less FT's terminal IS the window's last
    granule — so the state is built directly, the way a fill builds it, rather than
    asking the walk for a shape it cannot produce.
    """

    def test_a_mid_window_successor_waits_and_the_same_call_emits_at_the_key(self):
        # ---- REFUSAL: the key is mid-window, so the stage base is BELOW it ----
        # The predecessor stands at 0x1012; its key (its last 2 bytes) is 0x1014,
        # granule 10 of window 0x1000.  The successor's TARGET starts exactly at that
        # key but mid-window, so its fill base is 0x1000 — below the key.
        pt = make_pt(
            0x1012, window_words(ADDI, ADDI, ADDI, ADDI, ADDI, ADDI, ADDI, ADDI)
        )
        ptr_before = pt._pending_ptr
        _stage_look_ahead(
            pt, 0x1014, 0x1020, _upper_window(ADDI, ADDI, ADDI, ADDI), row=9
        )
        assert pt._pending_fetch_buf_pc[_AB1] == 0x1000 < 0x1014, (
            "the fixture did not build the mid-window shape: the stage base must be "
            "align(key), not the key"
        )
        assert pt._complete_straddle(0x1012, 0x0463) is False, (
            "the straddle assembled the key's instruction out of `_AB1`'s granule 0, "
            "which on this shape is the window base's granule, not the key's"
        )
        assert pt._pending_perf_straddle_waited == 1
        assert pt._pending_perf_straddle_emitted == 0
        assert pt._pending_fetch_queue_count == 0 and drain(pt) == [], (
            "a refused straddle pushed an instruction into the fetch queue"
        )
        assert pt._pending_ptr == ptr_before, "a refused straddle moved the assembly"
        assert pt._pending_ab_used == [False, False], (
            "a refused straddle retired a stage: a wait is not an abandonment"
        )

        # ---- CONTROL: the same call with base == key still emits ----
        # The last-granule straddle every current law produces: the key 0x1020 is the
        # successor's window base, so offset 0 IS the key and the seat is granule 1.
        ctl = make_pt(0x101E, TestIsExitGeTest.STRADDLE_BUF)
        _stage_look_ahead(
            ctl,
            0x1020,
            0x1022,
            (BEQ >> 16) & 0xFFFF,
            taken=True,
            target=0x2000,
            row=7,
        )
        assert ctl._pending_fetch_buf_pc[_AB1] == 0x1020
        assert ctl._complete_straddle(0x101E, BEQ & 0xFFFF) is True, (
            "the control shape (base == key) did not emit, so the refusal above "
            "would not be evidence about the base check"
        )
        assert ctl._pending_perf_straddle_emitted == 1
        assert ctl._pending_perf_straddle_waited == 0
        assert [i.fd_inst_pc for i in drain(ctl)] == [0x101E]
        assert ctl._pending_ptr == ctl._cfg_window_granules + 1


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
# ADR-0052 D16 — the terminal is STATED by the producer, not derived here
# ======================================================================


class TestTerminalIsStatedByTheProducer:
    """`build_inst` reads `ftq_term_slot` / `ftq_term_kind`; it no longer owns an
    address comparison, and it no longer repairs a producer that forgot its law.

    These three pins are a pair of opposites with the BACV2 formation pins: BAC
    states the position (`test_terminal_ft_ends_exclusive_at_the_terminal`), and
    the assembly consumes the statement.  A fixture can therefore put a slot in
    the stamp that `end_pc` would never have produced — the machine cannot reach
    that state, and that is precisely what makes the pin say which field the code
    reads instead of which field the address implies.
    """

    def _stamp_ft(self, pt, **over):
        """Stage `_AB0` with an explicit terminal, bypassing `v2_ft`'s mapping.

        `v2_ft` derives `term_slot` from `end_pc` the way BAC does; these pins need
        a stamp whose slot is INDEPENDENT of its address, so the field is written
        here and nowhere else.

        The fixtures tile the window with BEQ: a non-control instruction carrying an
        FT-level direction IS the control miss, and since ADR-0052 D16 the assembly
        does not notice it — Decode's Case 1 squashes the front end one stage later,
        which would discard the very granules these pins are counting.  These pins are
        about which granule the STAMP selects, so pre-decode and prediction stay on the
        same side.
        """
        ft = FetchTargetStamp(
            start_pc=over.pop("start_pc", 0x1000),
            end_pc=over.pop("end_pc", 0x1010),
            bb_idx=over.pop("bb_idx", 7),
            window_base=over.pop("window_base", 0x1000),
            slots_valid=over.pop("slots_valid", 0b10001000),
            pred_target=over.pop("pred_target", 0x3000),
            is_branch=over.pop("is_branch", True),
            term_kind=over.pop("term_kind", int(TermKind.TAKEN)),
            term_slot=over.pop("term_slot", 7),
        )
        assert not over, f"unmapped stamp fields: {sorted(over)}"
        pt._pending_fetch_buf_ft[_AB0] = ft
        return PerThreadFetchTickReq()

    def test_the_exit_is_the_stated_slot_and_not_the_end_address(self):
        """Same bytes, same `end_pc`, an EARLIER stated slot: the whole emitted SET moves.

        Under the law D16 replaces, exit-ness was `pc + size >= end_pc` and only the
        instruction ending on `end_pc` could carry the FT's direction.  Here `end_pc`
        says 0x1010 (key slot 7) while the stamp states slot 3.

        Restated for ADR-0052 D16 step 2: the stated slot is not only the EXIT test, it
        is the WALK'S BOUND (`granule > term_slot` stops the assembly), so a producer
        that states an early terminal decides which instructions exist at all: the walk
        emits the granules up to slot 3 and no further, and the last of them is the one
        that carries the direction.  A pass that still read the address would emit four
        instructions with `[False, False, False, True]`; a pass that read the slot for
        the flag only would emit four as well.  Both are excluded by the SET, not by the
        flag alone.
        """
        pt = make_pt(0x1000, window_words(BEQ, BEQ, BEQ, BEQ))
        pt.tick(
            self._stamp_ft(pt, term_slot=3, term_kind=int(TermKind.TAKEN))
        )
        insts = drain(pt)
        assert [i.fd_inst_pc for i in insts] == [0x1000, 0x1004], (
            "the assembly ran to the address, not to the slot the producer stated: "
            f"{[hex(i.fd_inst_pc) for i in insts]}"
        )
        assert [i.fd_inst_pred_taken for i in insts] == [False, True], (
            "the exit set came from `end_pc`, not from the slot the producer "
            f"stated: {[hex(i.fd_inst_pc) for i in insts if i.fd_inst_pred_taken]}"
        )
        assert insts[-1].fd_inst_pred_pc == 0x3000
        # Nothing past the stated terminal was assembled out of the bytes the slot
        # still holds: the terminal, not the window, bounds the walk.
        assert pt._pending_ptr > 3, (
            f"the walk did not stop on the stated slot: ptr={pt._pending_ptr}"
        )
        assert pt._pending_ab_used[_AB0] is True, (
            "reaching the stated terminal finishes the target (D14 rule 2 restated "
            "positionally); a slot left V can never be replaced by a fill"
        )

    def test_the_same_stamp_with_the_producers_own_slot_marks_one_exit(self):
        """The negative control for the pin above, at the slot BAC would state."""
        pt = make_pt(0x1000, window_words(BEQ, BEQ, BEQ, BEQ))
        pt.tick(
            self._stamp_ft(pt, term_slot=_term_slot(0x1010, 0x1000))
        )
        insts = drain(pt)
        assert [i.fd_inst_pred_taken for i in insts] == [
            False,
            False,
            False,
            True,
        ]

    def test_the_kind_carries_the_direction_and_the_slot_only_the_position(
        self,
    ):
        """The fold, in one fixture: identical position, different kind.

        `term_slot` says where the target ends.  `term_kind` says whether
        execution leaves there.  An all-not-taken FT whose last granule is slot 7
        selects an exit and predicts NOTHING taken; the same slot with `TAKEN`
        predicts the exit.  So `branch_taken` (which used to be the direction and
        nothing else) is not recoverable from the position, and the position is
        not recoverable from the direction — which is why they are two fields and
        why the third field they used to share a name with (`is_branch`, "a BTB
        record was hit") is a third fact and stays out of both.
        """
        for kind, expected in (
            (int(TermKind.NO_TERMINAL), [False, False, False, False]),
            (int(TermKind.TAKEN), [False, False, False, True]),
        ):
            pt = make_pt(0x1000, window_words(BEQ, BEQ, BEQ, BEQ))
            pt.tick(self._stamp_ft(pt, term_kind=kind, term_slot=7))
            assert [
                i.fd_inst_pred_taken for i in drain(pt)
            ] == expected, f"kind={kind}"

    def test_a_no_terminal_view_selects_no_exit_at_all(self):
        """`term_slot = -1` is the "no boundary in view" case, and it is what the
        deferred-fault DynInst is given.  With no position the prediction has no
        carrier, whatever the kind says — the pair is inert, not taken-with-a-target."""
        pt = make_pt(0x1000, window_words(BEQ, BEQ, BEQ, BEQ))
        pt.tick(
            self._stamp_ft(pt, term_kind=int(TermKind.TAKEN), term_slot=-1)
        )
        insts = drain(pt)
        assert not any(i.fd_inst_pred_taken for i in insts)
        assert all(i.fd_inst_pred_pc == i.fd_inst_pc + 4 for i in insts)

    def test_the_deleted_assembly_side_demotion_is_now_the_producers_law(self):
        """A `TAKEN` with no target emits the ghost — ON PURPOSE, and that is the
        sentence that makes `ftq_term_taken_no_target` load-bearing.

        `build_inst` used to repair this pair before building the DynInst.  ADR-0052
        D16 deleted that copy because the producer already refuses to publish the
        pair (BPU v2 §1.8 step 4b, pinned by
        `test_targetless_taken_terminal_is_demoted_at_the_producer` and
        `test_the_l2_triple_applies_step_4bs_demote_too`), and `ftq_cl` counts any
        entry that arrives with it anyway.  This pin is the FALSIFICATION of "the
        deleted guard was dead": the state is still expressible in a stamp, and in
        this model it still produces the `{pred_taken=True, pred_pc=0}` contradiction
        that made the `-v-` ghost destructive.  What changed is who prevents it.
        """
        pt = make_pt(0x1000, window_words(BEQ, BEQ, BEQ, BEQ))
        pt.tick(
            self._stamp_ft(
                pt, term_kind=int(TermKind.TAKEN), term_slot=7, pred_target=0
            )
        )
        exit_inst = drain(pt)[-1]
        assert exit_inst.fd_inst_pred_taken is True
        assert exit_inst.fd_inst_pred_pc == 0, (
            "assembly repaired the pair, so the producer's law is not the only "
            "thing preventing the ghost and this pin's premise is wrong"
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
# §2.3 — the control-miss re-expression: the coverage MOVED, it is not dropped
# ======================================================================

# `TestControlMissReExpression` (delta §2.3, three pins on
# `resp.pt_bac_resteer_req_valid` / `_pc`) is retired with ADR-0052 D16 step 2: the
# leg it pinned is deleted end to end (`pt_bac_resteer_req_*` on the per-thread
# response, `FetchCL.bac_resteer_to_bac`, BAC's `bac_resteer_from_fetch`, the
# `fetch_resteer_to_bac` counter), so there is nothing left to exercise here. The
# coverage lives in Decode now, which already makes exactly this comparison and
# resolves it as `_initiate_decode_squash(..., is_branch_mispredict=False)`:
# `o3-block-tests/Decode/test_decode_cl.py` (Case 1) and
# `o3-block-tests/Decode/test_decode_continuity.py` (the general catcher, counted by
# `decode_continuity_squashes`, want 0).


# ======================================================================
# §2.2 — the deleted stop-and-jump, restated as the seating law
# ======================================================================

W = 32  # the fetch window (P.FtSize at MaxWidth 8): the frame a stamp numbers in


def _stage_look_ahead(pt, start, end, data, taken=False, target=0, row=4):
    """Stage `_AB1` the way a look-ahead fill does: bytes, frame, stated terminal.

    A fill of `_AB1` never touches the pointer (the assembly has not entered it), so
    this only makes the queue's NEXT presentation exist. `window_base` is the aligned
    frame, exactly as BAC stamps it, so a target that starts mid-window has a
    `_start_slot` other than 0 — which is the whole point of the two pins below.
    """
    base = start & ~(W - 1)
    pt._pending_fetch_buf_valid[_AB1] = True
    pt._pending_fetch_buf_pc[_AB1] = base
    pt._pending_fetch_buf[_AB1] = data
    pt._pending_fetch_buf_ft[_AB1] = FetchTargetStamp(
        start_pc=start,
        end_pc=end,
        bb_idx=row,
        window_base=base,
        slots_valid=0,
        pred_target=target,
        is_branch=taken,
        term_kind=int(TermKind.TAKEN) if taken else int(TermKind.NO_TERMINAL),
        term_slot=_term_slot(end, base),
    )


def _start_slot(pt, stage=_AB0):
    """The seating law read off a staged target (ADR-0052 D16)."""
    ft = pt._pending_fetch_buf_ft[stage]
    return (ft.start_pc - ft.window_base) // 2


def _upper_window(*vals):
    """Four-byte instructions packed into the SECOND half of a 32-byte window."""
    return pack([(16 + 4 * i, v) for i, v in enumerate(vals)])


class TestStopAndJumpV2:
    """Delta §2.2's stop-and-jump is DELETED by ADR-0052 D16; these two pins keep its
    coverage by stating the law that replaces it.

    The pair used to assert that the walk WROTE the assembly address: to the FT's
    exclusive end for an all-not-taken edge, to `pred_target` for a taken terminal.
    Both writes are gone. What happens now is that the target's STATED terminal bounds
    the assembly, the walk leaves a position that is nothing but the pointer having
    advanced, and no position is chosen for what follows: the successor reaches `_AB0`
    by the cycle's fill or shift, and THAT motion seats the pointer on the successor's
    own first granule. The direction the jump used to carry stays where it always was —
    on the DynInst (`fd_inst_pred_taken`/`fd_inst_pred_pc`), for Decode to act on.

    Both pins therefore assert on emitted `fd_inst_pc`s and on the pointer, never on a
    stored PC.
    """

    def test_all_nt_edge_ft_finishes_the_target_and_chooses_no_position(self):
        pt = make_pt(0x1000, window_words(ADDI, ADDI, BEQ, ADDI))
        req = v2_ft(
            pt,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1010,
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=False,
            pt_ftq_pred_target=0,  # A-3 sentinel
            pt_ftq_bb_idx=5,
            pt_ftq_window_base=0x1000,
        )
        # The queue's next presentation, staged the way a look-ahead fill stages it.
        _stage_look_ahead(
            pt, 0x1010, 0x1020, _upper_window(ADDI, ADDI, ADDI, ADDI)
        )
        resp = pt.tick(req)
        insts = drain(pt)
        # The target is assembled to its stated slot and no further.
        assert [i.fd_inst_pc for i in insts] == [
            0x1000,
            0x1004,
            0x1008,
            0x100C,
        ], f"assembled {[hex(i.fd_inst_pc) for i in insts]}"
        assert insts[-1].fd_inst_pred_taken is False
        # D16: the walk ADVANCES THE POINTER and owns no address. The position it
        # leaves is the granule the exclusive end names, DESCRIBED by the staged
        # target — the same answer the deleted jump produced, arrived at by motion.
        assert pt._pending_ptr == 8, f"ptr={pt._pending_ptr}"
        assert pt.get_pc() == 0x1010
        # ADR-0052 D13 ruling 3 / D14 rule 3: consuming the target marks `_AB0` used
        # and pops nothing; the queue is released at the NEXT cycle's fill.
        assert pt._pending_ab_used[_AB0] is True
        assert resp.pt_ftq_pop_req is False
        # The successor reached `_AB0` by the SHIFT (no request, no pop), and the
        # seating law put the assembly on ITS first granule.
        assert pt.get_stage_ft(_AB0).start_pc == 0x1010, (
            "the look-ahead did not move into the assembly: the successor arrived by "
            "something other than the slot protocol"
        )
        assert resp.pt_icache_req_valid is False, (
            "the handover asked for bytes already in hand"
        )
        assert pt._pending_ptr == _start_slot(pt) == 8, (
            "the shift did not seat the successor on its own first granule"
        )
        pt.tick(PerThreadFetchTickReq())
        assert [i.fd_inst_pc for i in drain(pt)][:1] == [0x1010], (
            "the successor's first granule is not what got assembled"
        )

    def test_taken_terminal_seats_the_successor_instead_of_jumping_to_the_target(
        self,
    ):
        pt = make_pt(0x1000, window_words(ADDI, BEQ, ADDI, ADDI))
        req = v2_ft(
            pt,
            pt_ftq_start_pc=0x1000,
            pt_ftq_end_pc=0x1008,  # terminal beq at 0x1004, 4B: key 0x1006 = slot 3
            pt_ftq_is_branch=True,
            pt_ftq_predicted_taken=True,
            pt_ftq_pred_target=0x8000,
            pt_ftq_bb_idx=2,
            pt_ftq_window_base=0x1000,
            pt_ftq_slots_valid=0b0100,
        )
        # The queue's next presentation is deliberately NOT 0x8000 and it starts
        # mid-window: only the seating law can put the assembly on its first granule.
        _stage_look_ahead(
            pt,
            0x1010,
            0x1020,
            _upper_window(ADDI, ADDI, ADDI, ADDI),
            taken=False,
        )
        resp = pt.tick(req)
        insts = drain(pt)
        assert [i.fd_inst_pc for i in insts] == [0x1000, 0x1004], (
            f"the stated slot did not bound the assembly: "
            f"{[hex(i.fd_inst_pc) for i in insts]}"
        )
        # The prediction rides the instruction; it is not a place the assembly goes.
        assert insts[-1].fd_inst_pred_taken is True
        assert insts[-1].fd_inst_pred_pc == 0x8000
        # The stop-and-jump is gone: the walk only advanced the pointer past the stated
        # slot, and the position it left DESCRIBES the target's exclusive end (0x1008).
        # `pt_new_pc` is that description as the cycle recorded it, before the slot
        # motion below re-seated the pointer on the successor.
        assert resp.pt_new_pc == 0x1008, (
            "the assembly jumped to the prediction instead of finishing the target"
        )
        assert resp.pt_new_fetch_offset == 8, (
            f"the walk left the pointer at offset {resp.pt_new_fetch_offset}"
        )
        assert pt._pending_ab_used[_AB0] is True
        assert resp.pt_ftq_pop_req is False
        # Next cycle: the successor was shifted in and seats the pointer at ITS granule
        # 8 — not at the prediction (0x8000) and not at the stale position 4.
        assert pt.get_stage_ft(_AB0).start_pc == 0x1010
        assert pt._pending_ptr == _start_slot(pt) == 8, (
            f"the shift did not re-seat the un-entered successor: ptr={pt._pending_ptr}"
        )
        pt.tick(PerThreadFetchTickReq())
        after = [i.fd_inst_pc for i in drain(pt)]
        assert after[:1] == [0x1010], f"assembled {[hex(p) for p in after]}"
        assert 0x8000 not in after, (
            "a fetch target's prediction was used as a position — that is the jump"
        )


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

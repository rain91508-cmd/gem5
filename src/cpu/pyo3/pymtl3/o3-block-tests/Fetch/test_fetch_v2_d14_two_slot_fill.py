"""ADR-0052 D14 — the two-slot assembly protocol, and the fill is the ONLY pop.

Five laws, all of them `PerThreadFetchCL`'s, restated for what D15/D16/D17 turned
them into (the wording in brackets is what this file said when D14 was new):

1. **A slot's stored state is only `E` or `V`.** `C` is not a state: it is the
   combinational flag `_pending_ab_used`, "this valid slot's target was finished with
   by the assembly in THIS cycle", cleared every tick and consumed by `_service_stages`
   in the same cycle.  The edge turns `V and C` with nothing landing into `E`, and an
   `E` slot holds no valid information: its bytes, window, stamp and fault are cleared.
2. **`C` includes abandonment, not only emission** — the pointer walking off the
   assembled stage, a target whose stated terminal the walk reached, a retired fault,
   and the straddle that completes the look-ahead's target.  Only `do_squash` forces
   `E`.  [This list used to name the stop-and-jump and the control-miss resteer; D16
   deleted both, because assembly neither jumps to a target nor corrects a prediction.]
3. **At most one fill per cycle, and the fill is the only pop**, computed on the
   cycle-entry slot states and this cycle's `C` flags in `_service_stages`, which runs
   once per tick, unconditionally, after the walk.  The walk fills nothing and pops
   nothing.  [It said "at the END of `tick()`"; D15 made the order against the
   requester not a law, because coverage is no longer a ledger lookup.]
4. **The per-thread assembly POINTER is the arbiter** [D14 said PC], so the straddle
   that spends a look-ahead's whole target applies *that target's own terminal* — the
   stop-and-jump `memcpy`'s one-granule successor never got, and whose immortal claim
   froze it.  A terminal is now stated data (`term_kind`/`term_slot`, D16 step 1), not
   something the walk re-derives from `end_pc`.
5. **Isolation**: the ledger answers no coverage question at all [D14: "coverage is a
   ledger-name test with no stage clause"].  D15 deleted the lookup: a seated cursor IS
   an unconsumed presentation, and the fill removes the claim, so a staged target
   cannot be re-asked and cannot be double-popped.

The parametrised case table below is the ruling's own table.  Its rows 4 and 6 name
the SAME entry state (`AB0` used, `AB1` valid-and-used) and prescribe opposite acts;
these pins follow the ruling's *conditions* (and therefore its row 6), which are also
what keeps `AB0` the older slot: see the plan-gap note in the implementer's report.
"""

import pytest

from conftest import (  # noqa: F401
    make_per_thread_fetch,
    make_per_thread_tick_req,
)

from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp
from o3.interfaces.types import TermKind
from o3.per_thread_fetch_cl import (
    FetchStatus,
    FetchTargetStamp,
    _AB0,
    _AB1,
)
from pyisa.riscv.riscv_isa import RiscvISA

# Every halfword of these windows is `0x???3`, i.e. bits[1:0] == 0b11, so the walk
# computes a 4-byte instruction at EVERY 2-byte offset (a halfword-uniform payload:
# the straddle reads the tail at the successor's offset 0, which is NOT word-aligned).
# `_WIN_A` = `0x00130013` (`addi`), `_WIN_B`/`_WIN_C` distinguishable payloads.
_WIN_A = int("0013" * 32, 16)
_WIN_B = int("0093" * 32, 16)
_WIN_C = int("0193" * 32, 16)

W = 32  # the fetch window (P.FtSize at MaxWidth 8)


def _align(pc):
    return pc & ~(W - 1)


def _term_slot(end_pc, window_base):
    """The producer's own position expression (ADR-0052 D16).

    A fixture that stages a fetch target is playing BAC's part, so it states the
    terminal's slot the way BAC does -- `(end_pc - window_base)/2 - 1` -- rather
    than inventing a position the producer would never derive.
    """
    return -1 if not end_pc else (end_pc - window_base) // 2 - 1


def _stamp(start, end, taken=False, target=0, row=1):
    return FetchTargetStamp(
        start_pc=start,
        end_pc=end,
        bb_idx=row,
        window_base=_align(start),
        slots_valid=0,
        pred_target=target,
        is_branch=taken,
        term_kind=(
            int(TermKind.TAKEN) if taken else int(TermKind.NO_TERMINAL)
        ),
        term_slot=_term_slot(end, _align(start)),
    )


def _pt():
    """Narrow enough that one cycle cannot finish a window: the walk keeps its FT."""
    return make_per_thread_fetch(cfg_fetch_width=2)


def _stage(pt, stage, start, end, data=_WIN_A, taken=False, target=0, row=1):
    """Put a fetch target into a slot the way a fill would (no ledger side effect).

    ADR-0052 D16: staging `_AB0` the way a FILL does also SEATS the pointer on the
    target's own first granule (`start_slot`), because a fill of `_AB0` is what seats it.
    Staging `_AB1` does not touch the pointer: `_AB1` is the look-ahead and the assembly
    has not entered it.  `_seat()` overrides for a fixture that wants the walk to stand
    mid-target.
    """
    pt._pending_fetch_buf_valid[stage] = True
    pt._pending_fetch_buf_pc[stage] = _align(start)
    pt._pending_fetch_buf[stage] = data
    pt._pending_fetch_buf_fault[stage] = 0
    pt._pending_fetch_buf_fault_addr[stage] = 0
    pt._pending_fetch_buf_ft[stage] = _stamp(start, end, taken, target, row)
    if stage == _AB0:
        pt._pending_ptr = _start_slot(pt._pending_fetch_buf_ft[_AB0])


def _start_slot(ft):
    """ADR-0052 D16: the granule a target begins on, inside its own window."""
    return (ft.start_pc - ft.window_base) // 2


def _seat(pt, pc):
    """Stand the assembly on the granule `pc` names of the stage it already holds."""
    base = pt._pending_fetch_buf_pc[_AB0]
    assert base and pc >= base
    pt._pending_ptr = (pc - base) // pt._cfg_granule_bytes
    assert pt._pending_ptr < pt._cfg_window_granules, "outside the staged window"
    return pc


def _empty(pt, stage):
    pt._invalidate_stage(stage)


def _entry(pt, start, end, data=_WIN_B, row=7):
    """A live, responded ledger entry naming [start, end) -- the FIFO tail's newest."""
    idx = pt._icache_buf_allocate(_align(start), _stamp(start, end, row=row))
    assert idx != 0
    assert pt._icache_buf_write_response(idx, data, 0) is True
    return idx


def _names(pt):
    return [
        None
        if f is None
        else (f.start_pc, f.end_pc)
        for f in pt._pending_fetch_buf_ft
    ]


def _serve(pt):
    """Run the end-of-cycle protocol exactly as `tick()` does.

    Returns ``(pops, acted)``: `pops` is the pair pop the cycle raised (the FTQ pop
    request and the ledger entry it freed are the same act), `acted` names which of
    the three conditions fired.
    """
    before = pt._pending_next_icache_buf_count
    pt._pending_resp = PerThreadFetchTickResp()
    # Record what the slots held so the act can be read off the effect, not a flag.
    old_ab1 = _names(pt)[_AB1]
    pt._service_stages()
    resp = pt._pending_resp
    pt._pending_resp = None
    pops = int(bool(resp.pt_ftq_pop_req))
    assert pt._pending_next_icache_buf_count == before - pops, (
        "the ledger must lose exactly one entry per pop and no more"
    )
    return pops, old_ab1, resp


# ---------------------------------------------------------------------------
# The case table
# ---------------------------------------------------------------------------

# (ab0, ab1, fill_ab0, fill_ab1, shift, pops) — the ruling's table, rows 4/6 merged
# onto the ruling's conditions (see the module docstring).
CASE_TABLE = [
    ("V", "V", False, False, False, 0),
    ("V", "E", False, True, False, 1),
    ("C", "V", False, True, True, 1),
    ("C", "C", True, False, False, 1),
    ("C", "E", True, False, False, 1),
    ("E", "V", True, False, False, 1),
    ("E", "E", True, False, False, 1),
]

_AB0_T = (0x1000, 0x1020)
_AB1_T = (0x1020, 0x1030)
_HEAD_T = (0x1030, 0x1040)


class TestCaseTable:
    """D14 rule 3: the three conditions, and one pop at most per cycle."""

    @pytest.mark.parametrize("ab0,ab1,f0,f1,shift,pops", CASE_TABLE)
    def test_the_case_table_selects_exactly_one_act(
        self, ab0, ab1, f0, f1, shift, pops
    ):
        pt = _pt()
        if ab0 == "E":
            _empty(pt, _AB0)
        else:
            _stage(pt, _AB0, *_AB0_T)
        if ab1 == "E":
            _empty(pt, _AB1)
        else:
            _stage(pt, _AB1, *_AB1_T, data=_WIN_B)
        pt._pending_ab_used[_AB0] = ab0 == "C"
        pt._pending_ab_used[_AB1] = ab1 == "C"
        idx = _entry(pt, *_HEAD_T, data=_WIN_C)

        seen_pops, old_ab1, resp = _serve(pt)
        assert seen_pops == pops, (
            f"row {ab0}|{ab1}: expected {pops} pop(s), got {seen_pops}"
        )
        names = _names(pt)
        valid = list(pt._pending_fetch_buf_valid)
        if shift:
            assert valid[_AB0] and names[_AB0] == _AB1_T, (
                "the shift must move the look-ahead's target into `_AB0`"
            )
            assert pt._pending_fetch_buf[_AB0] == _WIN_B
        if f0:
            assert valid[_AB0] and names[_AB0] == _HEAD_T, (
                "`fill AB0` must stage the ledger head"
            )
            assert pt._pending_fetch_buf[_AB0] == _WIN_C
        if f1:
            assert valid[_AB1] and names[_AB1] == _HEAD_T, (
                "`fill AB1` must stage the ledger head"
            )
            assert pt._pending_fetch_buf[_AB1] == _WIN_C
        if not (shift or f0) and ab0 == "C":
            assert valid[_AB0] is False, (
                "a used slot with nothing landing in it must become E at the edge"
            )
        if not f1 and ab1 == "C":
            assert valid[_AB1] is False
        if not (f0 or f1 or shift):
            # The 0-pop row: nothing moved and nothing was asked of the queue.
            assert names == [_AB0_T, _AB1_T]
            assert pt._pending_next_icache_buf_ft[idx] is not None
            assert resp.pt_ftq_pop_req is False

    @pytest.mark.parametrize("ab0,ab1,f0,f1,shift,pops", CASE_TABLE)
    def test_no_cycle_ever_performs_two_fills(
        self, ab0, ab1, f0, f1, shift, pops
    ):
        """`_service_stages` asserts it; the table must also show it row by row."""
        assert not (f0 and f1), f"row {ab0}|{ab1} fills both slots"
        pt = _pt()
        _stage(pt, _AB0, *_AB0_T)
        _stage(pt, _AB1, *_AB1_T, data=_WIN_B)
        if ab0 == "E":
            _empty(pt, _AB0)
        if ab1 == "E":
            _empty(pt, _AB1)
        pt._pending_ab_used = [ab0 == "C", ab1 == "C"]
        _entry(pt, *_HEAD_T)
        # The single pop is the whole of the cycle's claim on the queue.
        seen_pops, _, _ = _serve(pt)
        assert seen_pops in (0, 1)

    def test_an_empty_slot_holds_no_valid_information(self):
        """D14 rule 1: `E` clears the payload, so no reader can name an old target."""
        pt = _pt()
        _stage(pt, _AB1, *_AB1_T, data=_WIN_B)
        pt._pending_fetch_buf_fault[_AB1] = 4
        pt._pending_fetch_buf_fault_addr[_AB1] = 0x9000
        _empty(pt, _AB1)
        assert pt._pending_fetch_buf[_AB1] == 0
        assert pt._pending_fetch_buf_pc[_AB1] == 0
        assert pt._pending_fetch_buf_ft[_AB1] is None
        assert pt._pending_fetch_buf_fault[_AB1] == 0
        assert pt._pending_fetch_buf_fault_addr[_AB1] == 0
        assert pt._pending_fetch_buf_valid[_AB1] is False

    def test_c_is_per_cycle_and_is_cleared_by_the_tick_not_by_the_edge(self):
        """The flag is combinational: a tick that runs no assembly leaves it low."""
        pt = _pt()
        _stage(pt, _AB0, *_AB0_T)
        pt._pending_ab_used = [True, True]
        pt._pending_status = FetchStatus.Idle
        pt.tick(make_per_thread_tick_req())
        assert pt._pending_ab_used == [False, False], (
            "`C` survived a tick: it would be a stored consumed state, which D14 "
            "rule 1 forbids"
        )


# ---------------------------------------------------------------------------
# Rule 3's placement: the protocol runs at the END of the cycle, for a stalled
# walk too, and the walk itself neither fills nor pops.
# ---------------------------------------------------------------------------


class TestTheFillIsTheOnlyPop:
    def test_a_stalled_walk_still_fills_and_pops_at_the_end_of_the_cycle(self):
        """`_service_stages` runs unconditionally: an empty `_AB0` is filled by the
        cycle's own protocol, and the walk reads it NEXT cycle."""
        pt = _pt()
        _empty(pt, _AB0)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        # D16: nothing is seated yet — `_AB0` is empty, and only a fill seats it.
        assert pt._pending_ptr == -1
        _entry(pt, 0x1000, 0x1020)
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_new_num_inst == 0, (
            "the walk assembled bytes it had not been given this cycle"
        )
        assert resp.pt_ftq_pop_req is True, (
            "a cycle that could not walk must still fill: `_service_stages` sits "
            "after the walk, not inside it"
        )
        assert pt._pending_fetch_buf_valid[_AB0] is True
        assert _names(pt)[_AB0] == (0x1000, 0x1020)

    def test_the_walk_consumes_a_stage_and_touches_the_queue_never_again(self):
        """Consumption pops nothing: the only pop of the cycle names the NEXT target."""
        pt = _pt()
        pc = 0x1010
        # `_AB0` holds [0x1000,0x1014): four bytes from 0x1010 exhausts it, so the
        # walk ends the target in this cycle and `_AB0` is `C`.
        _stage(pt, _AB0, 0x1000, pc + 4, data=_WIN_A)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        _seat(pt, pc)
        nxt = _entry(pt, pc + 4, pc + 0x14, data=_WIN_B)
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_new_num_inst > 0
        assert pt._pending_ab_used[_AB0] is True, (
            "finishing a target by `pc >= end_pc` must mark the slot used"
        )
        assert resp.pt_ftq_pop_req is True
        assert resp.pt_ftq_pop_end_pc == pc + 0x14, (
            "the cycle's pop is the FILL of the successor, never the consumed target"
        )
        assert pt._pending_next_icache_buf_ft[nxt] is None

    def test_consumption_leaves_the_slot_valid_until_the_edge_decides(self):
        """Rule 1: `C` is not `E`; with no fill available the slot empties only when
        `_service_stages` runs, and it empties with its payload cleared."""
        pt = _pt()
        pc = 0x1010
        _stage(pt, _AB0, 0x1000, pc + 4, data=_WIN_A)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        _seat(pt, pc)
        # No ledger entry at all: the fill cannot land, so `C` must free the slot.
        pt._pending_resp = PerThreadFetchTickResp()
        pt._fetch(make_per_thread_tick_req())
        assert pt._pending_fetch_buf_valid[_AB0] is True, (
            "the walk must not invalidate: only the edge's protocol changes a slot"
        )
        pt._service_stages()
        assert pt._pending_fetch_buf_valid[_AB0] is False
        assert pt._pending_fetch_buf[_AB0] == 0
        assert pt._pending_fetch_buf_ft[_AB0] is None
        pt._pending_resp = None


# ---------------------------------------------------------------------------
# Rule 2: abandonment is a use.
# ---------------------------------------------------------------------------


class TestCAbstraction:
    def test_the_forward_pass_over_of_a_range_marks_the_slot_used(self):
        """D14 rule 2 restated for ADR-0052 D16: the pass-over is POSITIONAL.

        What used to be "the assembly address is at or past `end_pc`, so the staged
        range has been left behind" is now "the pointer names a granule past the terminal
        the producer stated": the target is finished with, the slot is USED, and nothing
        is assembled out of it.  `end_pc` is not a comparison any more.
        """
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        pt._pending_ptr = 16  # past `term_slot` == 15: the target is LEFT
        assert pt._ensure_ab0() is True  # D16: no range judge here any more
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_new_num_inst == 0
        assert pt.drain_fetch_queue(16) == [], "a passed target was still assembled"
        assert pt._pending_ab_used[_AB0] is True

    def test_a_sealed_assembly_stalls_without_abandoning(self):
        """ADR-0052 D17 replaces the act-less row, and its counter with it.

        The old pin was "an address BELOW `start_pc` has not left the range, so the
        cycle stalls (rule 1: end the cycle, write no status), the slot keeps its target
        and pops nothing" — a range accident, counted because a stall with no filling act
        behind it is a permanent park.  D16 deletes the address the judgement was made
        against; the same act-less row is now a LAW about a fault: a sealed thread has a
        valid, stamped `_AB0` and assembles nothing.  The slot keeps `V`, pops nothing and
        writes no status, and the stall is COUNTED (`fetch_fault_seal_cycles`) for exactly
        the reason the old one was: this fixture is the proof the instrument fires when
        the row is reached, which is what lets the composed-model pin tell a fault
        consequence from a deadlock.
        """
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        pt._pending_assembly_sealed = True
        assert pt._ensure_ab0() is False
        assert pt._pending_ab_used[_AB0] is False
        assert pt._pending_fetch_buf_valid[_AB0] is True
        assert pt._pending_perf_fetch_fault_seal == 1, (
            "the act-less row was reached and not counted, so the ELF-level "
            "requirement on the seal is measuring nothing"
        )

    def test_the_straddle_completing_the_look_ahead_marks_BOTH_slots_used(self):
        """The `memcpy` case: a 4-byte branch whose key is the successor's only
        granule finishes `_AB0` AND spends `_AB1`."""
        pt = self._straddle_pt(0x1020, 0x1022, taken=False)
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_new_num_inst == 1
        assert pt._pending_ab_used[_AB0] is True
        assert pt._pending_ab_used[_AB1] is True

    def _straddle_pt(self, succ_start, succ_end, taken, target=0):
        pc = succ_start - 2  # the 4-byte instruction whose KEY is `succ_start`
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        _stage(pt, _AB0, _align(pc), succ_start, data=_WIN_A)
        _stage(pt, _AB1, succ_start, succ_end, data=_WIN_A)
        _entry(pt, succ_end, succ_end + 0x10, data=_WIN_B)
        pt._pending_status = FetchStatus.Running
        _seat(pt, pc)
        pt._pending_ab_used = [False, False]
        return pt


class TestRule4ThePointerIsThePosition:
    """ADR-0052 D16: the straddle SEATS THE POINTER in the look-ahead; it jumps nowhere.

    D14 rule 4 read "the per-thread assembly PC is the arbiter" and made the straddle
    that spends a look-ahead's whole target apply THAT target's own terminal (a taken
    exit jumped to `pred_target`, anything else to `end_pc`).  D16 deletes the jump: a
    fetch target's terminal says the target is finished, and the next target in the queue
    IS the predicted path, because BAC moved its own front when it predicted taken.  Both
    halves of the old pair therefore have one answer now, and it is a position: the
    emission seats the assembly in `_AB1` at its second granule, a spent look-ahead is
    marked USED so the same cycle cannot shift it, and the fill that follows re-seats the
    pointer on the next presented target's own first granule.
    """

    def test_a_spent_look_ahead_seats_the_fill_not_a_jump(self):
        pt = self._pt_straddle(0x1020, 0x1022, taken=False)
        pt.tick(make_per_thread_tick_req())
        # The successor [0x1020,0x1022) is one granule, spent by the straddle, so the
        # cycle's act is a FILL of `_AB0` with the next target — and the fill seats.
        assert pt._pending_ab_used[_AB1] is True
        assert pt._pending_fetch_buf_ft[_AB0].start_pc == 0x1022, (
            "the spent look-ahead must not survive the cycle as the assembled target"
        )
        assert pt._pending_ptr == _start_slot(pt._pending_fetch_buf_ft[_AB0]), (
            "the position came from the fill's seating law, not from a jump"
        )
        assert pt.get_pc() == 0x1022

    def test_a_taken_spent_look_ahead_seats_the_same_way(self):
        """The taken case: no `pred_target` write, and the same answer.

        The old pin asserted the assembly address equalled `pred_target` (0x9000) — a
        position chosen by branching on a prediction.  Under D16 the taken target is the
        queue's next presented target, so the fill seats it and the pointer is that
        target's own first granule.  The fixture's ledger names 0x1022 (not 0x9000) on
        purpose: the assembly follows the QUEUE, never the prediction.
        """
        pt = self._pt_straddle(0x1020, 0x1022, taken=True, target=0x9000)
        pt.tick(make_per_thread_tick_req())
        assert pt._pending_ab_used[_AB1] is True
        assert pt._pending_ptr == _start_slot(pt._pending_fetch_buf_ft[_AB0])
        assert pt.get_pc() == 0x1022, (
            "the assembly jumped to a prediction instead of seating on the staged "
            "target — there is no jump anywhere in D16"
        )

    def test_a_look_ahead_with_granules_left_continues_at_its_second_granule(self):
        pt = self._pt_straddle(0x1020, 0x1040, taken=False)
        resp = pt.tick(make_per_thread_tick_req())
        # D16: the straddle seats in `_AB1` at granule 1 (its first was this
        # instruction's tail); the cycle's SHIFT translates a pointer that had already
        # entered `_AB1` by exactly one stage, and that is the whole handover.
        assert pt._pending_ptr == 1, (
            f"the shift did not translate the straddled position: ptr={pt._pending_ptr}"
        )
        assert pt.get_pc() == 0x1022
        assert pt._pending_ab_used[_AB1] is False, (
            "the look-ahead is not finished with: its slot stays V so the shift "
            "can make it `_AB0`"
        )
        # `tick()` ended with the cycle's protocol: the shift moved the successor into
        # `_AB0` -- no pop, its claim went when it was filled into `_AB1` -- and the
        # single pop of the cycle is the pre-fill of the NEXT look-ahead.
        assert bool(resp.pt_ftq_pop_req) is True
        assert _names(pt)[_AB0] == (0x1020, 0x1040)
        assert pt._pending_fetch_buf[_AB0] == _WIN_A
        assert _names(pt)[_AB1] == (0x1040, 0x1050)

    def _pt_straddle(self, succ_start, succ_end, taken, target=0):
        pc = succ_start - 2
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        _stage(pt, _AB0, _align(pc), succ_start, data=_WIN_A)
        _stage(
            pt,
            _AB1,
            succ_start,
            succ_end,
            data=_WIN_A,
            taken=taken,
            target=target,
        )
        _entry(pt, succ_end, succ_end + 0x10, data=_WIN_B)
        pt._pending_status = FetchStatus.Running
        _seat(pt, pc)
        pt._pending_ab_used = [False, False]
        return pt


def _serve_after(pt):
    pt._pending_resp = PerThreadFetchTickResp()
    pt._service_stages()
    resp = pt._pending_resp
    pt._pending_resp = None
    return int(bool(resp.pt_ftq_pop_req)), None, resp


class TestRule5Isolation:
    def test_a_staged_target_is_not_coverage(self):
        """The ledger's whole content is the set of UN-staged claims: a fill frees the
        entry it staged, so a staged target is not in the ledger at all and no stage
        clause is needed anywhere in the request law.

        Restated for ADR-0052 D15, which deleted `_icache_buf_names_ft`: the check was
        "the ledger no longer NAMES it", and a name test is exactly what D15 replaced
        with the handshake.  What the test actually needs is the state of the slot the
        fill released, and that is unchanged: the entry is off the chain and back on
        the free list.
        """
        pt = _pt()
        idx = _entry(pt, 0x1000, 0x1020)
        assert pt._pending_next_icache_buf_count == 1
        assert pt._pending_next_icache_buf_head == idx
        pt._pending_resp = PerThreadFetchTickResp()
        _empty(pt, _AB0)
        _empty(pt, _AB1)
        assert pt._load_stage_at(_AB0) is True
        resp = pt._pending_resp
        pt._pending_resp = None
        assert resp.pt_ftq_pop_req is True
        assert pt._pending_fetch_buf_valid[_AB0] is True, (
            "the stage holds the target's bytes"
        )
        assert (
            pt._pending_next_icache_buf_count == 0
            and pt._pending_next_icache_free_list_head == idx
        ), (
            "and the ledger no longer holds it: the claim went with the fill, so the "
            "same window is a fresh claim if the queue ever presents it again"
        )


class TestOnlySquashForcesEmpty:
    def test_do_squash_forces_both_slots_empty_with_their_payload(self):
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020)
        _stage(pt, _AB1, 0x1020, 0x1030, data=_WIN_B)
        pt.do_squash(0x2000)
        assert pt._pending_fetch_buf_valid == [False, False]
        assert pt._pending_fetch_buf == [0, 0]
        assert pt._pending_fetch_buf_pc == [0, 0]
        assert pt._pending_fetch_buf_ft == [None, None]


class TestTheSeatingLaw:
    """ADR-0052 D16: the assembly's position is a POINTER, and the stage motion that
    changes `_AB0`'s identity is the only thing that seats or translates it.

    The law has two halves and each needs its own witness, because each is the only
    thing that keeps one specific error out of the machine:

    * a FILL of `_AB0` seats at the staged target's own first granule
      (`_start_slot`). Without it a target that begins mid-window — which is the
      ordinary shape after a taken exit, since `start_pc` is window-aligned only by
      accident — would be assembled from its window base, i.e. from bytes of a target
      nobody claimed;
    * a SHIFT `AB1 -> AB0` translates the pointer by one stage ONLY when the assembly
      has already entered `_AB1` (the straddle handover), and otherwise re-seats it on
      the moved target's first granule. Translating always would take a pointer that
      never left `_AB0` and put it at a negative; re-seating always would walk back
      over the look-ahead's first granule, which the straddle already spent as the
      crossing instruction's tail — i.e. it would emit half an instruction twice.
    """

    def test_the_fill_seats_the_pointer_at_the_targets_own_first_granule(self):
        pt = _pt()
        _empty(pt, _AB0)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        assert pt._pending_ptr == -1, "an assembly with no stage seats on nothing"
        # The queue's next presentation STARTS MID-WINDOW: [0x1008, 0x1020) inside the
        # window whose base is 0x1000. This is a taken exit's ordinary shape.
        _entry(pt, 0x1008, 0x1020, data=_WIN_A)
        # Cycle 1: the walk stalls on the empty slot (D14 rule 1) and the cycle's FILL
        # takes the ledger head — the fill, not the walk, is the pop and the seating.
        resp1 = pt.tick(make_per_thread_tick_req())
        assert resp1.pt_new_num_inst == 0
        assert resp1.pt_ftq_pop_req is True
        ft = pt._pending_fetch_buf_ft[_AB0]
        assert (ft.start_pc, ft.window_base) == (0x1008, 0x1000), (
            "the staged target is not the mid-window one the fixture claimed"
        )
        assert pt._pending_ptr == _start_slot(pt._pending_fetch_buf_ft[_AB0]) == 4, (
            f"the fill did not seat on the target's own first granule: "
            f"ptr={pt._pending_ptr}"
        )
        # Cycle 2: the bytes that get assembled are the TARGET's, not the window's.
        resp2 = pt.tick(make_per_thread_tick_req())
        emitted = [int(i.fd_inst_pc) for i in pt.drain_fetch_queue(16)]
        assert resp2.pt_new_num_inst == 2
        assert emitted[0] == 0x1008, (
            f"the assembly started at the window base: {[hex(p) for p in emitted]}; "
            "the bytes below 0x1008 belong to no claimed target"
        )
        assert 0x1000 not in emitted and 0x1004 not in emitted, (
            f"granules before the target's first were assembled: "
            f"{[hex(p) for p in emitted]}"
        )

    def test_a_shift_translates_only_a_target_the_assembly_has_entered(self):
        """The straddle handover, pinned by the emitted SET rather than by a flag.

        `_complete_straddle` seats the pointer in `_AB1` at granule 1 (its granule 0
        was this instruction's tail), so when the cycle's shift moves that look-ahead
        into `_AB0` the position must be TRANSLATED by one stage, not re-seated:
        re-seating would stand the assembly back on the granule it already spent, and
        the crossing instruction's own tail halfword would be decoded as a new
        instruction — the straddled instruction emitted twice over two cycles.
        """
        # `_AB0` = [0x1000, 0x1020), `_AB1` = a look-ahead with granules LEFT, the
        # assembly standing on the window's last granule (the crossing instruction).
        pc = 0x101E
        pt = make_per_thread_fetch(cfg_fetch_width=8)
        _stage(pt, _AB0, _align(pc), 0x1020, data=_WIN_A)
        _stage(pt, _AB1, 0x1020, 0x1040, data=_WIN_A)
        _entry(pt, 0x1040, 0x1050, data=_WIN_B)
        pt._pending_status = FetchStatus.Running
        _seat(pt, pc)
        pt._pending_ab_used = [False, False]

        resp1 = pt.tick(make_per_thread_tick_req())
        first = [int(i.fd_inst_pc) for i in pt.drain_fetch_queue(16)]
        assert resp1.pt_new_num_inst == 1, (
            f"the straddle cycle emitted {[hex(p) for p in first]}"
        )
        assert first == [0x101E], f"{[hex(p) for p in first]}"
        # The shift moved the look-ahead into `_AB0` and TRANSLATED the pointer.
        assert _names(pt)[_AB0] == (0x1020, 0x1040), "the shift did not hand over"
        assert pt._pending_ptr == 1, (
            f"the shift re-seated a target the assembly had entered: "
            f"ptr={pt._pending_ptr}"
        )
        assert pt.get_pc() == 0x1022, (
            "the translated position does not describe the look-ahead's second granule"
        )
        resp2 = pt.tick(make_per_thread_tick_req())
        second = [int(i.fd_inst_pc) for i in pt.drain_fetch_queue(16)]
        assert second[:1] == [0x1022], f"{[hex(p) for p in second]}"
        # NON-VACUITY: the straddled instruction appears exactly once across the two
        # cycles, and its spent tail granule is never assembled as an instruction.
        across = first + second
        assert across.count(0x101E) == 1, (
            f"the crossing instruction was emitted {across.count(0x101E)} times"
        )
        assert 0x1020 not in across, (
            f"the look-ahead's first granule — the crossing instruction's tail — was "
            f"decoded again: {[hex(p) for p in across]}"
        )

    def test_a_shift_re_seats_a_target_the_assembly_never_entered(self):
        """The other half: an ordinary handover of a look-ahead the walk has not touched.

        `_AB0`'s target is finished at its stated slot, which is NOT the window edge,
        so the pointer is still in `_AB0`'s frame when the shift fires. Translating it
        would give a negative; the law re-seats on the moved target's own first
        granule — and here the successor deliberately starts mid-window, so a seat at
        0 would be wrong in a way the emitted set can see.
        """
        pt = _pt()  # fetch_width 2: one cycle cannot finish `_AB0`'s window
        _stage(pt, _AB0, 0x1000, 0x1008, data=_WIN_A)  # stated slot 3
        _stage(pt, _AB1, 0x1008, 0x1020, data=_WIN_A)  # mid-window successor
        pt._pending_status = FetchStatus.Running
        pt._pending_ab_used = [False, False]
        assert pt._pending_ptr == 0
        resp = pt.tick(make_per_thread_tick_req())
        emitted = [int(i.fd_inst_pc) for i in pt.drain_fetch_queue(16)]
        assert emitted == [0x1000, 0x1004], f"{[hex(p) for p in emitted]}"
        assert _names(pt)[_AB0] == (0x1008, 0x1020), "the shift did not hand over"
        assert pt._pending_ptr == _start_slot(pt._pending_fetch_buf_ft[_AB0]) == 4, (
            f"the shift did not re-seat the un-entered successor: "
            f"ptr={pt._pending_ptr}"
        )
        pt.tick(make_per_thread_tick_req())
        assert [int(i.fd_inst_pc) for i in pt.drain_fetch_queue(16)][0] == 0x1008, (
            "the assembly resumed below the successor's first granule"
        )


class TestTheFetchFaultSeal:
    """ADR-0052 D17: a synchronous fetch fault in the stream SEALS the assembly, and
    only a squash un-seals it.

    The seal replaced the address judgement that used to stop this: after a faulted
    window is surfaced, the successor window is stale and faulted too, and the old law
    kept the assembly from seating on it because the staged target's range did not
    cover the PC. D16 deletes the PC, so the seal is a law of its own: while raised,
    no act of the assembly may seat or move the pointer, and the stall is COUNTED
    (`fetch_fault_seal_cycles`) for the reason the old one was — a stall with no
    filling act behind it is a permanent park, and the number is what lets a gate tell
    a fault consequence from a deadlock. The seal is cleared by the squash the trap
    provokes (and by the reset), never by the assembly itself.
    """

    #: mcause 12, instruction page fault: what the I-cache/ITLB path attributes to a
    #: faulted window (`_pending_fetch_buf_fault`). The value is DynInst data here.
    IPF = 12

    def _faulted(self):
        """A faulted `_AB0` AND the stale successor staged as the look-ahead.

        The successor matters: the faulted line's slot is finished with (D14 rule 2),
        so the cycle's act is the shift that hands the LOOK-AHEAD over — and it is that
        second, also-faulted window the seal exists to keep the assembly off. With no
        look-ahead the slot would simply go empty and the seal arm would never be
        reached, which is exactly the confusion the counter exists to resolve.
        """
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020, data=_WIN_A)
        _stage(pt, _AB1, 0x1020, 0x1040, data=_WIN_A)
        pt._pending_status = FetchStatus.Running
        pt._pending_ab_used = [False, False]
        pt._pending_fetch_buf_fault[_AB0] = self.IPF
        pt._pending_fetch_buf_fault_addr[_AB0] = 0x1000
        return pt

    def test_a_fetch_fault_seals_and_a_squash_unseals(self):
        pt = self._faulted()
        assert pt._pending_assembly_sealed is False
        resp = pt.tick(make_per_thread_tick_req())
        insts = [i for i in pt.drain_fetch_queue(16)]
        # The fault DID reach the stream: one fault DynInst, and it names the window.
        assert len(insts) == 1, f"{[hex(int(i.fd_inst_pc)) for i in insts]}"
        assert int(insts[0].fd_inst_fault) == self.IPF
        assert int(insts[0].fd_inst_fault_addr) == 0x1000
        assert resp.pt_new_num_inst == 1
        # Sealed, by the arm that put the fault in the stream.
        assert pt._pending_assembly_sealed is True
        # Every later cycle assembles nothing and is counted, and nothing about the
        # stage is destroyed: the slot keeps its target for the squash to clear.
        for _ in range(3):
            # Priority 3a releases TrapPending -> Running the next cycle; `tick()` alone
            # does not run the clock edge, so the fixture applies that release itself.
            pt._pending_status = FetchStatus.Running
            r = pt.tick(make_per_thread_tick_req())
            assert r.pt_new_num_inst == 0, "a sealed assembly emitted an instruction"
            assert pt.drain_fetch_queue(16) == []
        assert pt._pending_perf_fetch_fault_seal == 3, (
            "the sealed cycles were not counted, so the ELF-level census that tells a "
            "fault consequence from a deadlock measures nothing"
        )
        assert pt._pending_fetch_buf_valid[_AB0] is True
        assert pt._pending_ab_used[_AB0] is False
        # The squash the trap provokes un-seals...
        pt.do_squash(0x2000)
        assert pt._pending_assembly_sealed is False, (
            "only a squash (or the reset) clears the seal; without it the thread can "
            "never fetch again"
        )
        assert pt._pending_ptr == -1
        # ...and the re-anchored target's own FILL emits again (seating law, D16).
        _entry(pt, 0x2000, 0x2010, data=_WIN_B)
        pt._pending_status = FetchStatus.Running
        filled = pt.tick(make_per_thread_tick_req())
        assert filled.pt_ftq_pop_req is True, "the un-sealed assembly did not re-fill"
        assert pt._pending_ptr == _start_slot(pt._pending_fetch_buf_ft[_AB0])
        assert pt._pending_perf_fetch_fault_seal == 3, (
            "an un-sealed thread kept incrementing the fault-seal counter"
        )
        again = pt.tick(make_per_thread_tick_req())
        assert again.pt_new_num_inst == 2, (
            "the assembly stayed sealed: nothing emits after the squash"
        )
        assert [int(i.fd_inst_pc) for i in pt.drain_fetch_queue(16)][0] == 0x2000

    def test_no_fault_never_seals(self):
        """The negative control: the same staged window without a fault keeps the
        assembly open, so the seal above is a fault consequence and not a fixture
        artefact of the two-slot protocol."""
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020, data=_WIN_A)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        pt._pending_ab_used = [False, False]
        assert pt._pending_fetch_buf_fault[_AB0] == 0
        for _ in range(3):
            resp = pt.tick(make_per_thread_tick_req())
            assert resp.pt_new_num_inst == 2
            assert len(pt.drain_fetch_queue(16)) == 2
        assert pt._pending_assembly_sealed is False
        assert pt._pending_perf_fetch_fault_seal == 0, (
            "a fault-free stream still lands in the seal stall"
        )
        # The pointer moved every cycle: the assembly is open.
        assert pt._pending_ptr > 0

    def test_an_ialign_fault_seals_at_the_first_misaligned_position(self):
        """F-01 / ADR-0052 D17: the IALIGN arm is a surfaced fault too.

        A 2-mod-4 PC with `misa.C=0` is a fetch fault.  The arm used to build the
        fault DynInst and break without setting `TrapPending` or the assembly seal,
        so the next cycle advanced 4 bytes to ANOTHER 2-mod-4 PC and emitted a
        second fault.  The seal is what makes the first fault an exit: the staged
        target stays put (and stays faulted) until the trap's squash un-seats it.
        """
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020, data=_WIN_A)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        pt._pending_ab_used = [False, False]
        _seat(pt, 0x1002)

        resp = pt.tick(make_per_thread_tick_req(pt_misa_c=0))
        insts = [i for i in pt.drain_fetch_queue(16)]
        assert len(insts) == 1, (
            f"expected exactly one IALIGN fault, got "
            f"{[hex(int(i.fd_inst_pc)) for i in insts]}"
        )
        assert int(insts[0].fd_inst_pc) == 0x1002
        assert int(insts[0].fd_inst_fault) == (
            RiscvISA.FAULT_TYPE_MISALIGNED_FETCH
        )
        assert resp.pt_new_num_inst == 1
        assert pt._pending_status == FetchStatus.TrapPending
        assert pt._pending_assembly_sealed is True

        # Priority 3a releases TrapPending -> Running the next cycle; the seal
        # must still hold, or the walk would emit one fault per misaligned PC.
        for _ in range(3):
            pt._pending_status = FetchStatus.Running
            r = pt.tick(make_per_thread_tick_req(pt_misa_c=0))
            assert r.pt_new_num_inst == 0, (
                "the unsealed IALIGN arm emitted another fault"
            )
            assert pt.drain_fetch_queue(16) == []
        assert pt._pending_perf_fetch_fault_seal == 3

        pt.do_squash(0x2000)
        assert pt._pending_assembly_sealed is False
        assert pt._pending_ptr == -1

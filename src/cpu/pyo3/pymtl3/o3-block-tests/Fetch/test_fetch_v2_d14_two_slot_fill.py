"""ADR-0052 D14 — the two-slot assembly protocol, and the fill is the ONLY pop.

Five laws, all of them `PerThreadFetchCL`'s:

1. **A slot's stored state is only `E` or `V`.** `C` is not a state: it is the
   combinational flag `_pending_ab_used`, "this valid slot's target was finished with
   by the assembly in THIS cycle", cleared every tick and consumed by `_service_stages`
   in the same cycle.  The edge turns `V and C` with nothing landing into `E`, and an
   `E` slot holds no valid information: its bytes, window, stamp and fault are cleared.
2. **`C` includes abandonment, not only emission** — the forward pass-over of a range
   the PC has left, the stop-and-jump, the control-miss resteer, a retired fault, and
   the straddle that completes the look-ahead's target.  Only `do_squash` forces `E`.
3. **At most one fill per cycle, and the fill is the only pop**, computed on the
   cycle-entry slot states and this cycle's `C` flags in `_service_stages`, which runs
   at the END of `tick()` unconditionally.  The walk fills nothing and pops nothing.
4. **The per-thread assembly PC is the arbiter**, so the straddle that spends a
   look-ahead's whole target applies *that target's own terminal* — the stop-and-jump
   `memcpy`'s one-granule successor never got, and whose immortal claim froze it.
5. **Isolation**: the ledger answers only "has the queue's target been claimed", and
   the coverage test has no stage clause; a staged target's claim is gone by
   construction.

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
from o3.per_thread_fetch_cl import (
    FetchStatus,
    FetchTargetStamp,
    _AB0,
    _AB1,
)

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


def _stamp(start, end, taken=False, target=0, row=1):
    return FetchTargetStamp(
        start_pc=start,
        end_pc=end,
        bb_idx=row,
        window_base=_align(start),
        slots_valid=0,
        pred_target=target,
        is_branch=taken,
        branch_taken=taken,
    )


def _pt():
    """Narrow enough that one cycle cannot finish a window: the walk keeps its FT."""
    return make_per_thread_fetch(cfg_fetch_width=2)


def _stage(pt, stage, start, end, data=_WIN_A, taken=False, target=0, row=1):
    """Put a fetch target into a slot the way a fill would (no ledger side effect)."""
    pt._pending_fetch_buf_valid[stage] = True
    pt._pending_fetch_buf_pc[stage] = _align(start)
    pt._pending_fetch_buf[stage] = data
    pt._pending_fetch_buf_fault[stage] = 0
    pt._pending_fetch_buf_fault_addr[stage] = 0
    pt._pending_fetch_buf_ft[stage] = _stamp(start, end, taken, target, row)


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
        pt._pending_pc = 0x1000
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
        pt._pending_pc = pc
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
        pt._pending_pc = pc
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
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x1020  # `end_pc` is exclusive: the PC has LEFT the range
        assert pt._ensure_ab0() is False
        assert pt._pending_ab_used[_AB0] is True

    def test_a_pc_that_has_not_reached_the_range_stalls_without_abandoning(self):
        """A PC below `start_pc` has not left the range; it stalls (rule 1: "end the
        cycle, write no status") and the slot keeps its target and pops nothing.

        The stall is also COUNTED (`pc_below_stage`), which is what lets the
        composed-model pin `test_d14s_act_less_row_is_never_reached` require 0
        instead of trusting that the arm is dead: this fixture is the proof the
        instrument fires when the row is reached.
        """
        pt = _pt()
        _stage(pt, _AB0, 0x1000, 0x1020)
        _empty(pt, _AB1)
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = 0x0FF0
        assert pt._ensure_ab0() is False
        assert pt._pending_ab_used[_AB0] is False
        assert pt._pending_fetch_buf_valid[_AB0] is True
        assert pt._pending_perf_pc_below_stage == 1, (
            "the act-less row was reached and not counted, so the ELF-level "
            "requirement that it never happens is measuring nothing"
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
        pt._pending_pc = pc
        pt._pending_ab_used = [False, False]
        return pt


class TestRule4ThePcIsTheArbiter:
    """The straddle applies the look-ahead target's OWN terminal."""

    def test_a_spent_look_ahead_jumps_to_its_end_pc(self):
        pt = self._pt_straddle(0x1020, 0x1022, taken=False)
        pt.tick(make_per_thread_tick_req())
        assert pt._pending_pc == 0x1022, (
            "the look-ahead's target was completed, so the PC must take that "
            "target's own terminal, not `start + 2`"
        )

    def test_a_spent_look_ahead_jumps_to_its_predicted_target_when_taken(self):
        pt = self._pt_straddle(0x1020, 0x1022, taken=True, target=0x9000)
        pt.tick(make_per_thread_tick_req())
        assert pt._pending_pc == 0x9000

    def test_a_look_ahead_with_granules_left_continues_at_its_second_granule(self):
        pt = self._pt_straddle(0x1020, 0x1040, taken=False)
        resp = pt.tick(make_per_thread_tick_req())
        assert pt._pending_pc == 0x1022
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
        pt._pending_pc = pc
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

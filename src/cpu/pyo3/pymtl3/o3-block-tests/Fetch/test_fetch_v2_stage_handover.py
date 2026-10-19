"""ADR-0052 I4 restated under D13/D14: a look-ahead's bytes are not a lost cycle.

The I0 census (2026-10-11) measured the walk never starting because the ACTIVE buffer
did not hold the PC — 16.7-39.9% of cycles across four programs — and split it into
real byte waits and *free* swaps where the other stage already had the bytes and no
request was issued (4.9% of memcpy, 21.3% of median).  I4's answer was a same-cycle
buffer swap: make the other slot ACTIVE and continue the walk in the cycle.

ADR-0052 D14 rule 1/3 deleted that mechanism.  The slots are FIXED-ROLE (`_AB0` the
older bytes, the target being assembled; `_AB1` the look-ahead), the walk fills and
swaps nothing, and the only slot motion in the machine is `_service_stages` at the END
of the cycle: the shift `AB1 -> AB0` is FREE (it pops nothing, because the successor's
pair went at its own fill) and the assembly reads the shifted target NEXT cycle.  So
the forfeited-cycle class I4 closed is closed by the shift instead of by a swap, at the
cost of the one cycle the edge already implies.

What these pins hold:

* the free handover is the SHIFT, it pops nothing, and it makes the look-ahead's
  target assemblable (D14 rule 3, first bullet);
* a cycle with nothing staged emits nothing and writes no status (D14 rule 1, "no
  third state and no bypass"; D9.4 ruling (1), no `FtqWait`);
* a request is still exactly one per cycle, and it is the CURSOR's (D13 ruling 2,
  which deleted the requester's head branch, and D6/D9.2's single requester);
* the fetch target's `end_pc` outranks the bytes in hand (delta §2.1/F-29 `is_exit`,
  unchanged by D13/D14).
"""

from conftest import (  # noqa: F401
    make_per_thread_fetch,
    make_per_thread_tick_req,
)

from o3.params import O3Params as P
from o3.per_thread_fetch_cl import (
    _AB0,
    _AB1,
    FetchStatus,
    FetchTargetStamp,
)

# 32 words of `addi x0, x0, x0`; more than one window, so any window offset reads
# a valid instruction.
_NOP = 0x00000013
_NOP_WIN = int(("%08x" % _NOP) * 16, 16)

W = P.FtSize  # the fetch window: 32 bytes at MaxWidth 8


def _cursor_at(pc, nbytes):
    """A cursor presenting [pc, pc+nbytes) — inside one window by construction.

    ADR-0052 D13 ruling 1 deleted the `pt_ftq_head_*` fields: the only queue view a
    per-thread tick receives is the PEEK, the request cursor.
    """
    return make_per_thread_tick_req(
        pt_ftq_peek_valid=True,
        pt_ftq_peek_start_pc=pc,
        pt_ftq_peek_end_pc=pc + nbytes,
    )


def _stage(pt, stage, start, end, data=_NOP_WIN):
    """Fill a slot the way `_load_stage_at` would, minus the ledger side effect."""
    pt._pending_fetch_buf_valid[stage] = True
    pt._pending_fetch_buf_pc[stage] = start & ~(W - 1)
    pt._pending_fetch_buf[stage] = data
    pt._pending_fetch_buf_ft[stage] = FetchTargetStamp(
        start_pc=start,
        end_pc=end,
        bb_idx=1,
        window_base=start & ~(W - 1),
    )


class TestStageHandover:
    def test_the_look_aheads_target_shifts_into_the_assembly_without_a_pop(self):
        """D14 rule 3: `shift AB1 -> AB0` is free — the pair went at its fill.

        Restated from I4's "the swap continues the walk in this cycle".  A slot whose
        range does not serve the PC cannot be assembled (D13-as-built 3: the settle
        tests the target's RANGE), and the walk may not read `_AB1`; what the cycle
        does is end, and what `_service_stages` does at the end is MOVE the
        look-ahead into `_AB0`.  So the bytes already in hand cost no request and no
        pop, which is the half of I4 the census measured, and the next cycle assembles
        them.
        """
        pt = make_per_thread_fetch()
        pc = 0x1000 + W  # the SECOND window
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = pc
        # `_AB0` holds the previous window (the PC has left it); `_AB1` holds exactly
        # the target the PC is on.
        _stage(pt, _AB0, 0x1000, 0x1020)
        _stage(pt, _AB1, pc, pc + 0x10)

        # No cursor presented: the request port is silent, so what the cycle does is
        # the slot protocol and nothing else (D13 ruling 2, "no entry to pop, no
        # fill" — the requester reads only the cursor, never the staged target).
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_ftq_pop_req is False, (
            "the shift paid a pop: the look-ahead's claim already went when it was "
            "filled into `_AB1` (D14 rule 3)"
        )
        assert pt.get_stage_valid(_AB0) is True
        assert pt.get_stage_pc(_AB0) == pc & ~(W - 1)
        assert pt.get_stage_ft(_AB0).start_pc == pc, (
            "the handover did not move the look-ahead's TARGET into `_AB0`"
        )
        assert pt.get_stage_valid(_AB1) is False, (
            "`_copy_stage` is a MOVE (ADR-0052 D15): one target in two slots would "
            "let the next overwrite discard a live claim"
        )
        assert resp.pt_icache_req_valid is False, (
            "the handover issued a request for bytes already in hand"
        )
        # The next cycle assembles what the shift moved: the forfeited-cycle class.
        resp2 = pt.tick(make_per_thread_tick_req())
        assert resp2.pt_new_num_inst > 0, (
            "a look-ahead that already had the bytes emitted no instruction on the "
            "cycle after the shift — the class the I0 census measured at 4.9-21.3%"
        )

    def test_a_real_miss_still_ends_the_cycle_with_one_request(self):
        """Neither slot serves the PC: the cycle emits nothing and asks exactly once.

        Restated for ADR-0052 D13 ruling 2 and D14 rule 1: with both slots `E` the
        walk stalls and writes NO status (there is no `FtqWait` to park in and the
        refusal no longer lives in the thread), while the single requester still asks
        for the target the CURSOR names — one request slot, one grant.
        """
        pt = make_per_thread_fetch()
        pc = 0x1000 + 2 * W
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = pc

        resp = pt.tick(_cursor_at(pc, 0x10))
        assert resp.pt_new_num_inst == 0
        assert resp.pt_new_fetch_status == FetchStatus.Running, (
            "a stalled assembly wrote a status; D9.4/D13 deleted the wait state"
        )
        assert resp.pt_icache_req_valid is True
        assert resp.pt_icache_req_vaddr == pc
        assert resp.pt_icache_req_txn_id != 0
        assert pt._pending_next_icache_buf_count == 1, (
            "the handover law must not turn into a re-request loop: one grant"
        )

    def test_the_target_end_outranks_the_bytes_in_hand(self):
        """Continuing the walk consumes at most the staged target's range.

        Restated from "the handover does not double-step past the fetch target end":
        under D14 there is no handover inside the cycle, but the boundary law is
        unchanged and now reads off the stage's own stamp — `is_exit`/`end_pc` stop
        the walk even though the slot holds a whole window of further instructions, so
        no instruction of the SUCCESSOR is emitted while this target is being
        assembled.
        """
        pt = make_per_thread_fetch()
        pc = 0x1000 + W
        ft_end = pc + 8  # two 4-byte instructions
        pt._pending_status = FetchStatus.Running
        pt._pending_pc = pc
        _stage(pt, _AB0, pc, ft_end)
        pt._pending_fetch_buf[_AB0] = _NOP_WIN

        resp = pt.tick(_cursor_at(ft_end, 0x10))
        assert resp.pt_new_num_inst == 2, (
            f"expected the FT's two instructions, got {resp.pt_new_num_inst}"
        )
        assert pt._pending_pc == ft_end
        assert pt._pending_ab_used[_AB0] is True, (
            "finishing the target by `pc >= end_pc` must mark the slot used, or the "
            "fill cannot replace it (D14 rule 2)"
        )

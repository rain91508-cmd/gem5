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
    """Fill a slot the way `_load_stage_at` would, minus the ledger side effect.

    ADR-0052 D16 adds two halves to that, and a fixture playing the producer owes both:
    the stamp STATES its terminal (`(end - window_base)/2 - 1`, BAC's own expression —
    the walk's bound reads it, so a stage without a stated terminal is a state the
    machine cannot produce), and a fill of `_AB0` SEATS the pointer on the target's own
    first granule. A fill of `_AB1` touches the pointer never: the assembly has not
    entered the look-ahead.
    """
    base = start & ~(W - 1)
    pt._pending_fetch_buf_valid[stage] = True
    pt._pending_fetch_buf_pc[stage] = base
    pt._pending_fetch_buf[stage] = data
    pt._pending_fetch_buf_ft[stage] = FetchTargetStamp(
        start_pc=start,
        end_pc=end,
        bb_idx=1,
        window_base=base,
        term_slot=(end - base) // 2 - 1,
    )
    if stage == _AB0:
        pt._pending_ptr = (start - base) // 2


class TestStageHandover:
    def test_the_look_aheads_target_shifts_into_the_assembly_without_a_pop(self):
        """D14 rule 3: `shift AB1 -> AB0` is free — the pair went at its fill.

        Restated from I4's "the swap continues the walk in this cycle", and restated
        again for ADR-0052 D16: what makes `_AB0` stop being the assembled target is no
        longer an address outside its range but the assembly REACHING the terminal that
        target states. So the fixture lets the walk finish `_AB0`'s own window (its
        stated slot is the window edge) and the cycle's act is the handover: the
        look-ahead MOVES into `_AB0`, the pointer — which had stepped off the finished
        target into the look-ahead's frame — is translated by exactly one stage, and the
        bytes already in hand cost no request and no pop. The next cycle assembles them.
        """
        pt = make_per_thread_fetch()
        pc = 0x1000 + W  # the SECOND window
        pt._pending_status = FetchStatus.Running
        # `_AB0` holds the target the assembly is finishing; `_AB1` holds exactly the
        # successor, whose claim already went when it was filled into `_AB1`.
        _stage(pt, _AB0, 0x1000, 0x1020)
        _stage(pt, _AB1, pc, pc + 0x10)

        # No cursor presented: the request port is silent, so what the cycle does is
        # the slot protocol and nothing else (D13 ruling 2, "no entry to pop, no
        # fill" — the requester reads only the cursor, never the staged target).
        resp = pt.tick(make_per_thread_tick_req())
        assert resp.pt_new_num_inst == 8, (
            "the walk did not finish the target `_AB0` states: the handover below is "
            "then not a handover of a finished slot"
        )
        assert pt._pending_ab_used[_AB0] is True, (
            "reaching the stated terminal must leave the slot finished-with, or the "
            "shift cannot fire (D14 rule 2 restated positionally)"
        )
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
        assert len(pt.drain_fetch_queue(16)) == 8, (
            "the finished target did not hand over exactly its own 8 granule-pairs"
        )
        # D16: the pointer had stepped to the look-ahead's frame, so the shift
        # TRANSLATES it by one stage instead of re-seating it.
        assert pt._pending_ptr == 0, (
            f"the shift did not translate the entered look-ahead: ptr={pt._pending_ptr}"
        )
        # The next cycle assembles what the shift moved: the forfeited-cycle class.
        resp2 = pt.tick(make_per_thread_tick_req())
        assert resp2.pt_new_num_inst > 0, (
            "a look-ahead that already had the bytes emitted no instruction on the "
            "cycle after the shift — the class the I0 census measured at 4.9-21.3%"
        )
        assert [i.fd_inst_pc for i in pt.drain_fetch_queue(16)][0] == pc, (
            "the assembly continued somewhere other than the successor's first granule"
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
        # Both stages are `E` and the assembly stands on nothing: D14 rule 1's stall,
        # and there is no stored address that could be "served" by a stage (D16).
        assert pt._pending_ptr == -1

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
        """Continuing the walk consumes at most the target's STATED terminal.

        Restated from "the handover does not double-step past the fetch target end",
        and restated again for ADR-0052 D16: under D14 there is no handover inside the
        cycle, and the boundary is no longer an address comparison against `end_pc` but
        the slot the producer stated. The slot still holds a whole window of further
        bytes, so what stops the walk can only be the terminal: two instructions out of
        a window that could yield eight, and the target finished with at the position
        its exclusive end names.
        """
        pt = make_per_thread_fetch()
        pc = 0x1000 + W
        ft_end = pc + 8  # two 4-byte instructions
        pt._pending_status = FetchStatus.Running
        _stage(pt, _AB0, pc, ft_end)
        pt._pending_fetch_buf[_AB0] = _NOP_WIN

        resp = pt.tick(_cursor_at(ft_end, 0x10))
        assert resp.pt_new_num_inst == 2, (
            f"expected the FT's two instructions, got {resp.pt_new_num_inst}"
        )
        # D16: nothing stores an address, so "the target ended" is a POSITION — the
        # pointer past the stated slot. `pt_new_pc` is the response's DESCRIPTION of it
        # against the stage that was assembled (Phase 3, before the cycle's slot
        # motion), and it IS the target's exclusive end.
        assert pt._pending_ptr == 4, f"ptr={pt._pending_ptr}"
        assert resp.pt_new_pc == ft_end
        assert resp.pt_new_fetch_offset == 8
        assert [i.fd_inst_pc for i in pt.drain_fetch_queue(16)] == [pc, pc + 4], (
            "an instruction of the successor was assembled out of this target's window"
        )
        assert pt._pending_ab_used[_AB0] is True, (
            "finishing the target at its stated terminal must mark the slot used, or "
            "the fill cannot replace it (D14 rule 2 restated positionally)"
        )

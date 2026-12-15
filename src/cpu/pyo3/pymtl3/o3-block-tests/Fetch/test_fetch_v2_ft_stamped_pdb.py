"""ADR-0052 D9 step 1: a prefetch-buffer entry names its fetch target, and a
response reaches a stage only when it is the head's.

Two laws, both load-bearing for the pair pop that comes later:

1. **Stamped at issue.** A prefetch-buffer entry carries the fetch target it was
   REQUESTED FOR, created in the same cycle as the allocation, from the FTQ entry
   the request names.  It cannot be re-pointed later, because the FTQ entry it was
   copied from is already gone by the time the bytes are needed.
2. **Delivery records; it does not deliver.** A response marks the entry its
   ``txn_id`` names and NOTHING ELSE — no stage is written, and the entry is not
   freed.  The stage is written by ``_load_stage_from_head``, which the walk calls when
   no stage serves its PC, and the entry is freed by ``_release_head``, which the
   release of its fetch target calls (ADR-0052 D9.3).  Freeing at delivery — the law
   this replaces — is what let a younger delivery destroy bytes the walk had not
   reached: the entry was gone, so the ledger no longer named the target and nothing
   fetched it again.  That is the hole the traced livelock fell into, and the pairing
   that the release now asserts.

   The order-blind write D9.1 removed is still removed: a response for a later target
   could clobber the shadow while an earlier one was outstanding, which is why a
   stage's bytes and an entry's identity could disagree — I5's content, closed there
   rather than by repairing a dedup hole.

Non-vacuity: run this file against the pre-D9 tree.  It fails
``test_a_later_fts_response_fills_no_stage`` (the clobber) and every
``_state_icache_buf_ft`` assertion (no stamp exists there).
"""

import dataclasses

import pytest

from conftest import (  # noqa: F401
    make_per_thread_fetch,
    make_per_thread_tick_req,
)

from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp
from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickResp
from o3.per_thread_fetch_cl import (
    _AB0,
    _AB1,
    FetchStatus,
    FetchTargetStamp,
    _ICacheBufState,
)

# A 32-byte window of `addi x0,x0,x0` (0x00000013) — the fetch unit since D1.
_NOP_WINDOW = int("00000013" * 16, 16)
_OTHER_WINDOW = int("00000093" * 16, 16)

_FREE = 0  # _ICacheBufState.Free
_DATA_VALID = 2  # _ICacheBufState.DataValid

W = 32  # the fetch window (P.FtSize at MaxWidth 8): the frame a stamp numbers in


def _term_slot(end_pc, window_base):
    """The producer's own position expression (ADR-0052 D16).

    A fixture that stages a fetch target plays BAC's part, so it states the terminal's
    slot the way BAC does -- `(end_pc - window_base)/2 - 1` -- rather than inventing a
    target with no stated end, which is a state the machine cannot produce: BAC derives
    the slot for every FT it pushes (`bac_v2_cl` terminal formation), and the walk's
    bound reads that slot.
    """
    return -1 if not end_pc else (end_pc - window_base) // 2 - 1


def _pt():
    """A thread narrow enough that one cycle cannot finish a window of instructions.

    `cfg_fetch_width=2` against a 32 B window of 4-byte instructions: the walk stops
    on its budget with 6 granules left, so the FT is not exhausted, the head is not
    popped and the status stays `Running` — which is what leaves the single request
    port to the peek.
    """
    return make_per_thread_fetch(cfg_fetch_width=2)


def _peek_req(pt, pc=0x1000, ft_end=0x1020, bb_idx=3):
    """Tick req for a thread parked Running on a window it already holds.

    Restated for ADR-0052 D13 ruling 1: the `pt_ftq_head_valid`/`pt_ftq_start_pc`/
    `pt_ftq_end_pc`/`pt_ftq_bb_idx` HEAD fields are deleted — Fetch carries no copy
    of the queue — so the target the walk assembles is `_AB0`'s own stamp (created
    when that target was requested, ADR-0052 D9.1).  What still rides the request is
    the CURSOR (the peek): here it names a DIFFERENT fetch target, 0x2000.., whose
    stamp the allocated entry must carry.

    Restated for ADR-0052 D16: "parked on a window it holds" is a POSITION, not an
    address, so the helper seats the pointer the way the fill that staged this window
    would (on the target's own first granule) and states the target's terminal the way
    its producer does.  Tests that want a different position or terminal overwrite the
    stamp, as they already do.
    """
    pt._pending_status = FetchStatus.Running
    pt._pending_fetch_buf_valid[_AB0] = True
    pt._pending_fetch_buf_pc[_AB0] = pc
    pt._pending_fetch_buf[_AB0] = _NOP_WINDOW
    # ADR-0052 D16: the stage IS the head view, and the assembly stands on it at the
    # granule the target begins on.
    pt._pending_fetch_buf_ft[_AB0] = FetchTargetStamp(
        start_pc=pc,
        end_pc=ft_end,
        bb_idx=bb_idx,
        window_base=pc,
        term_slot=_term_slot(ft_end, pc),
    )
    pt._pending_ptr = 0  # _start_slot: this target begins on its window's granule 0
    return make_per_thread_tick_req(
        pt_ftq_peek_valid=True,
        pt_ftq_peek_start_pc=0x2000,
        pt_ftq_peek_end_pc=0x2030,
        pt_ftq_peek_bb_idx=7,
        pt_ftq_peek_window_base=0x2000,
        pt_ftq_peek_slots_valid=0b11,
    )


def _claimed(pt, end_pc):
    """The chain index that already names `end_pc`, or 0.

    Fixture-side bookkeeping, not model law: ADR-0052 D15 deleted the requester's
    by-name coverage test (`_icache_buf_names_ft` with it), replacing it with the
    peek handshake — a seated cursor IS an unconsumed presentation.  A test that
    wants "the head's target is already claimed" therefore has to say so itself.
    """
    idx = pt._pending_next_icache_buf_head
    while idx != 0:
        ft = pt._pending_next_icache_buf_ft[idx]
        if ft is not None and ft.end_pc == end_pc:
            return idx
        idx = pt._pending_next_icache_buf_next[idx]
    return 0


def _seat_head(pt, req):
    """Put an entry in the ledger that names the head's target. Idempotent.

    A running machine is always in this state: an entry lives from the request made
    for its target until that target's FILL frees it (ADR-0052 D13 ruling 3), so
    while a target is un-filled something names it.  Without that entry this
    cycle's request would be the head's rather than the cursor's — a different law,
    pinned where it belongs.

    ADR-0052 D12 (the registered ledger and its `_pending_lg_*` operation buffers)
    was BUILT AND THEN REVERTED; the prefetch buffer today is the
    `_pending_next_icache_buf_*` combinational working copy, so an allocation is
    visible the moment the call returns and `sim_tick()` below is only the model's
    own edge, not an operation-apply step.
    """
    ft = pt._pending_fetch_buf_ft[_AB0]
    idx = _claimed(pt, ft.end_pc)
    if idx:
        return idx
    idx = pt._icache_buf_allocate(
        ft.start_pc,
        FetchTargetStamp(
            start_pc=ft.start_pc, end_pc=ft.end_pc, bb_idx=ft.bb_idx
        ),
    )
    assert idx != 0
    return idx


def _peek_request(pt, req):
    """Run one cycle in which the requester asks for the CURSOR's target; return its txn_id."""
    _seat_head(pt, req)
    resp = pt.tick(req)
    assert resp.pt_icache_req_valid is True
    assert resp.pt_icache_req_txn_id != 0
    return resp.pt_icache_req_txn_id


def _respond(pt, txn_id, data=_OTHER_WINDOW):
    pt._process_cache_completion(
        ICacheToFetchResp(
            icache_resp_valid=True,
            icache_resp_txn_id=txn_id,
            icache_resp_data=data,
        )
    )


def _stage_snapshot(pt):
    return (
        list(pt._pending_fetch_buf),
        list(pt._pending_fetch_buf_pc),
        list(pt._pending_fetch_buf_valid),
        list(pt._pending_fetch_buf_fault),
        pt._pending_status,
    )


class TestEntryNamesItsFetchTarget:
    """D9: the stamp is created at request time, from the FT the request names."""

    def test_a_prefetch_entry_names_the_ft_the_cursor_named(self):
        """The entry the grant creates names the cursor's target, in the SAME cycle.

        Restated for the reverted ADR-0052 D12: the ledger is the
        `_pending_next_icache_buf_*` working copy, so the stamp an allocation wrote
        is read there, not from the `_state_*` copy the clock edge commits.
        """
        pt = _pt()
        idx = _peek_request(pt, _peek_req(pt))
        stamp = pt._pending_next_icache_buf_ft[idx]
        assert isinstance(stamp, FetchTargetStamp)
        assert (stamp.start_pc, stamp.end_pc, stamp.ft_len()) == (
            0x2000,
            0x2030,
            0x30,
        )
        assert (stamp.bb_idx, stamp.window_base, stamp.slots_valid) == (
            7,
            0x2000,
            0b11,
        )

    def test_the_stamp_is_bound_in_the_cycle_the_request_was_made(self):
        """Two FTs, two entries, each naming its OWN target.

        The cursor moves on, so an entry stamped lazily — at delivery, from wherever
        the cursor has since drifted to — would name the wrong FT. That is the exact
        assumption that livelocked `rv64uc-p-rvc` in the superseded step: the cursor
        is a free-running prefetch position, and only the entry created in the same
        cycle as the request can be trusted to name the FT that was asked for.

        Restated for the reverted ADR-0052 D12 (read the working copy) and for
        ADR-0052 D15, which deleted the requester's by-name coverage test: two
        DIFFERENT presentations on the cursor are two grants, and no ledger scan
        stands between them.
        """
        pt = _pt()
        idx_a = _peek_request(pt, _peek_req(pt))
        second = _peek_req(pt)
        second.pt_ftq_peek_start_pc = 0x3000
        second.pt_ftq_peek_end_pc = 0x3010
        second.pt_ftq_peek_bb_idx = 9
        idx_b = _peek_request(pt, second)

        assert pt._pending_next_icache_buf_ft[idx_a].bb_idx == 7
        assert pt._pending_next_icache_buf_ft[idx_b].bb_idx == 9
        assert (
            pt._pending_next_icache_buf_ft[idx_b].end_pc,
            pt._pending_next_icache_buf_ft[idx_b].ft_len(),
        ) == (0x3010, 0x10)

    # REMOVED: test_a_demand_entry_names_the_ft_the_walk_stands_on.  Its subject
    # is the demand requester (the second allocation site the walk ran when no
    # stage served its PC), deleted by ADR-0052 D9.2 — `_request_next_ft` is the
    # only caller of `_icache_buf_allocate` — and its D12 half, the `_pending_lg_*`
    # operation buffer, was reverted with ADR-0052 D12.  Both laws it needed
    # (`pt_ftq_head_valid` on the request, an allocation with no cursor) are gone.

    def test_a_delivered_entry_names_its_target_until_its_target_is_released(self):
        """D9.3: delivery does not consume an entry; the release does.

        The prefetch buffer — not the two stage slots — is where a target's bytes live
        while the queue still holds the target. `ft is None` then means "this slot is
        free", exactly as before, but it is reached one event later: at the release of
        the target, not at the arrival of its data.  Under ADR-0052 D13 ruling 3 that
        release IS the FILL (`_release_head` has exactly one caller, `_load_stage_at`),
        which is why the two releases below are driven directly.

        Restated for the reverted ADR-0052 D12: the chain, the states and the stamps
        are read from the `_pending_next_*` working copy the mutators write.
        """
        pt = _pt()
        head_idx = _seat_head(pt, _peek_req(pt))
        idx = _peek_request(pt, _peek_req(pt))
        assert pt._pending_next_icache_buf_ft[idx] is not None
        _respond(pt, head_idx)
        _respond(pt, idx)
        assert pt._pending_next_icache_buf_state[idx] == _DATA_VALID
        assert pt._pending_next_icache_buf_ft[idx].end_pc == 0x2030
        # Releases are positional and in order: the queue head's target goes first, and
        # THAT -- not the arriving bytes -- is what frees a slot.
        assert pt._release_head() is True
        assert pt._pending_next_icache_buf_ft[idx] is not None
        assert pt._pending_next_icache_buf_state[idx] == _DATA_VALID
        assert pt._release_head() is True
        assert pt._pending_next_icache_buf_ft[idx] is None
        assert pt._pending_next_icache_buf_state[idx] == _FREE

    def test_no_entry_is_allocated_without_a_target_presented(self):
        """Every entry names a fetch target because nothing is asked for un-presented.

        Restated for ADR-0052 D13 ruling 2, which recast "no head, no prefetch" as
        "NO ENTRY TO POP, NO FILL", and for D9.4/D13's deletion of `FtqWait`: the
        gate is no longer a head-valid flag on the request and no wait state is
        entered.  With no cursor presented the requester returns having allocated
        nothing, the walk has no staged target to assemble, and the cycle writes no
        status at all — the thread is still `Running`, it simply assembled nothing.
        """
        pt = _pt()
        pt._pending_status = FetchStatus.Running
        for buf in (_AB0, _AB1):
            pt._pending_fetch_buf_valid[buf] = False
        # ADR-0052 D16: with nothing staged the assembly seats on nothing; there is no
        # stored address the fixture could park at 0x2000 (and none needed).
        assert pt._pending_ptr == -1
        assert pt._pending_next_icache_buf_count == 0, (
            "the fixture starts with an empty ledger"
        )
        req = make_per_thread_tick_req(pt_ftq_peek_valid=False)
        resp = pt.tick(req)
        assert resp.pt_icache_req_valid is False
        assert resp.pt_ftq_peek_advance is False
        assert pt._pending_next_icache_buf_count == 0
        assert resp.pt_new_num_inst == 0
        assert resp.pt_new_fetch_status == FetchStatus.Running, (
            "a cycle that cannot proceed wrote a status: D9.4/D13 deleted the "
            "wait state it would have parked in"
        )

    def test_a_fetch_target_stamp_cannot_be_repointed(self):
        pt = _pt()
        stamp = FetchTargetStamp(start_pc=0x100, end_pc=0x120, bb_idx=1)
        with pytest.raises(dataclasses.FrozenInstanceError):
            stamp.bb_idx = 2


class TestStageIdentity:
    """ADR-0052 D13/D14/D16: a stage is the head view, and the assembly's place in it
    is a POSITION."""

    def test_a_stage_the_assembly_has_walked_off_is_abandoned_not_assembled(self):
        """The bytes are not the identity; the pointer's stage is.

        Restated for ADR-0052 D13 ruling 1, which deleted the gate this pin used to
        assert (`_stage_names_head`: "refuse a stage whose stamp does not equal
        Fetch's copy of the queue's head" — there is no copy to disagree with), for the
        law that replaced it (plan D13-as-built 3, the settle on the target's RANGE) and
        for ADR-0052 D16 step 2, which deleted THAT: there is no address left to compare
        against a range. The pass-over is positional — the pointer names the OTHER
        assemble stage, so the assembly has walked off what `_AB0` holds — and it is
        D14 rule 2's abandonment: the slot is marked used so this cycle's fill may
        replace it, and nothing is assembled out of it.  The request port is unaffected
        either way (D9.4 ruling (1): a thread that cannot proceed does not close the
        port): the requester asks for what the CURSOR names, because D13 ruling 2
        deleted its head branch too.
        """
        pt = _pt()
        req = _peek_req(pt)
        pt._pending_fetch_buf_valid[_AB0] = True
        pt._pending_fetch_buf_pc[_AB0] = 0x1000
        pt._pending_fetch_buf[_AB0] = _NOP_WINDOW
        pt._pending_fetch_buf_ft[_AB0] = FetchTargetStamp(
            start_pc=0x1000,
            end_pc=0x1020,
            bb_idx=3,
            window_base=0x1000,
            term_slot=_term_slot(0x1020, 0x1000),
        )
        # D16: the position that replaced "the PC is at the exclusive end" — one whole
        # stage beyond the window `_AB0` holds, i.e. the pointer naming `_AB1`.
        pt._pending_ptr = pt._cfg_window_granules
        resp = pt.tick(req)
        emitted = pt.drain_fetch_queue(16)
        assert emitted == [], (
            "a stage the assembly has walked off was still assembled: "
            f"{[hex(i.fd_inst_pc) for i in emitted]}"
        )
        assert pt._pending_ab_used[_AB0] is True, (
            "D14 rule 2: the pass-over must mark the slot used, or no fill can "
            "replace it and recovery waits for a squash"
        )
        # The abandoned target's own claim is not what is asked for: the only
        # requester is the cursor, and the cursor names 0x2000.
        assert resp.pt_icache_req_valid is True
        assert resp.pt_icache_req_vaddr == 0x2000

    def test_a_re_formed_target_over_the_same_range_keeps_the_stage_usable(self):
        """`bb_idx` is a per-generation label, NOT part of what a stage is keyed on.

        This is the falsification of the (range, row) form of the rule above, which was
        built and measured on 2026-10-14. BAC re-forms a loop body as a fresh BB row over
        the SAME range on every iteration (`memcpy`: 907 pushes over 89 distinct ranges,
        one range pushed 49 times; the two-FT body 0x80002724->0x80002740->0x80002742
        re-pushed six times across cycles 998-1011 carrying rows 6,1,5,3,4,7 with no
        squash between). The bytes of a range do not change when its row does, so a row in
        the gate makes a perfectly good stage unusable — and the walk and the request port
        then wait on each other: measured, `memcpy` froze from cycle 1012 with the FIFO
        head holding row 1 against a queue head on row 0, ledger count=8, free=0.

        So the stage serves on its own stamp alone (ADR-0052 D13-as-built 3, restated by
        D16 step 2: the stamp is the view and the pointer is the place in it), and the
        pairing is kept honest not by refusing the bytes but by every presented target
        getting its own entry — which ADR-0052 D15 guarantees by the handshake rather
        than by the by-name coverage test this file used to cite (D10): allocate, request
        and consume the cursor in ONE cycle, so a presentation is claimed exactly once.
        """
        pt = _pt()
        req = _peek_req(pt)
        pt._pending_fetch_buf_valid[_AB0] = True
        pt._pending_fetch_buf_pc[_AB0] = 0x1000
        pt._pending_fetch_buf[_AB0] = _NOP_WINDOW
        pt._pending_fetch_buf_ft[_AB0] = FetchTargetStamp(
            start_pc=0x1000,
            end_pc=0x1020,
            bb_idx=99,
            window_base=0x1000,
            term_slot=_term_slot(0x1020, 0x1000),
        )
        resp = pt.tick(req)
        emitted = pt.drain_fetch_queue(16)
        assert emitted != [], (
            "a stage holding this range's bytes was refused because its ROW is an older "
            "generation; that is the row-keyed law, and it deadlocks"
        )
        assert [i.fd_inst_pc for i in emitted][0] == 0x1000
        assert resp.pt_icache_req_valid is True, (
            "the presented cursor has no entry of its own yet, and that is the half of "
            "the pairing law this cycle must still satisfy"
        )
        assert resp.pt_ftq_peek_advance is True, (
            "D15: the consume is atomic with the grant"
        )
        assert pt._pending_next_icache_buf_count == 1


class TestDeliveryIsOrdered:
    """A response marks its entry; only the FIFO head's fill reaches a stage."""

    def test_a_later_fts_response_fills_no_stage(self):
        """Out of order: FT-B's bytes land while FT-A is still outstanding.

        The entry is recorded DataValid and NO stage is touched — the look-ahead keeps
        the bytes, the tag and the valid bit it already had. On the pre-D9 tree this
        fails: the response wrote the shadow directly, so a later FT's bytes sat in
        the stage that was owed the earlier one, and the cycle was reported as a
        completed I-cache access.

        Restated for the reverted ADR-0052 D12: the entry states and stamps are the
        `_pending_next_*` working copy, read where they were written.
        """
        pt = _pt()
        idx_a = _peek_request(pt, _peek_req(pt))
        # The second target is a DIFFERENT fetch target: a new `start_pc` with the
        # same `end_pc` would be the same name, and the handshake asks per
        # presentation, not per address.
        second = _peek_req(pt)
        second.pt_ftq_peek_start_pc = 0x3000
        second.pt_ftq_peek_end_pc = 0x3010
        idx_b = _peek_request(pt, second)

        before = _stage_snapshot(pt)
        _respond(pt, idx_b)

        assert _stage_snapshot(pt) == before
        assert pt._pending_fetch_buf_valid[_AB1] is False
        assert pt._pending_next_icache_buf_state[idx_b] == _DATA_VALID
        assert pt._pending_next_icache_buf_ft[idx_b].start_pc == 0x3000
        # Bytes landing does not reorder anything: the FIFO head still names the oldest
        # un-filled target, and FT-B sits behind it.
        head_idx = pt._pending_next_icache_buf_head
        assert pt._pending_next_icache_buf_ft[head_idx].end_pc == 0x1020
        assert head_idx != idx_b
        assert idx_a != idx_b

    def test_a_response_fills_no_stage_and_the_fill_loads_positionally_and_pops(self):
        """D13 ruling 3 + D14 rule 3: the FILL is a stage's only writer, and the only pop.

        Restated from this pin's D9.3 form ("the walk calls `_load_stage_from_head` when
        no stage serves its PC, positionally in both directions, and the copy is not the
        pairing — the release is").  ADR-0052 D14 rule 3 moved every slot transition into
        `_service_stages` — the walk fills nothing — and deleted the window precondition
        with it ("There is deliberately NO precondition on the target here: not the PC's
        range and not a stage-adjacency test").  What is left, and what this pins:

        * a response marks its entry and touches no stage;
        * the FIFO head is what a fill takes, so an entry whose BYTES landed but which
          sits BEHIND an unanswered head cannot be consumed — the state is the handshake
          and data content is never a gate;
        * the fill stages bytes AND stamp, and frees the entry it staged in the same act,
          which is the one pop of the cycle.
        """
        pt = _pt()
        head_idx = _seat_head(pt, _peek_req(pt))
        idx_a = _peek_request(pt, _peek_req(pt))

        _respond(pt, idx_a)
        # A response lands and writes no stage.
        assert pt._pending_fetch_buf_valid[_AB1] is False
        pt._pending_resp = PerThreadFetchTickResp()
        # The entry behind the head cannot be consumed out of order: the FIFO head is
        # still `Allocated`, so the fill refuses and pops nothing.
        assert pt._load_stage_at(_AB1) is False
        assert pt._pending_resp.pt_ftq_pop_req is False
        _respond(pt, head_idx)
        assert pt._pending_next_icache_buf_state[head_idx] == _DATA_VALID
        # The head, positionally: staged, and the SAME act frees it.
        assert pt._load_stage_at(_AB1) is True
        resp = pt._pending_resp
        pt._pending_resp = None
        assert pt._pending_fetch_buf_valid[_AB1] is True
        assert pt._pending_fetch_buf[_AB1] == _OTHER_WINDOW
        assert pt._pending_fetch_buf_ft[_AB1].end_pc == 0x1020
        assert resp.pt_ftq_pop_req is True, (
            "the fill is the only pop: taking the head must raise the queue's pop"
        )
        assert resp.pt_ftq_pop_end_pc == 0x1020
        assert pt._pending_next_icache_buf_count == 1
        assert pt._pending_next_icache_buf_head == idx_a
        assert pt._pending_next_icache_buf_ft[head_idx] is None, (
            "the staged entry left the ledger with the fill"
        )

    def test_a_discarded_entry_never_delivers_although_it_still_names_an_ft(self):
        """A squash marks the draining entries Discarded and keeps them off the free
        list; their response frees them without touching a stage.  The stamp travels
        with the entry (it is what the entry IS), so the guard has to be the state,
        not the absence of a stamp.

        The squash is the ONLY path that destroys the prefetch buffer: ADR 0011's
        per-store flush was removed as over-specification (ruling 2026-10-14) —
        without fence.i the ISA does not promise a store reaches the instruction
        stream, and fence.i's serialize-after squash is what does.

        Restated for the reverted ADR-0052 D12 (read the `_pending_next_*` working
        copy the squash and the response both write) and for D14 rule 1, under which
        `do_squash` also forces BOTH slots to `E` directly.
        """
        pt = _pt()
        idx = _peek_request(pt, _peek_req(pt))
        pt.do_squash(0x3000)
        assert pt._pending_next_icache_buf_ft[idx] is not None

        pt._pending_fetch_buf_valid[_AB1] = False
        _respond(pt, idx)

        assert pt._pending_fetch_buf_valid[_AB1] is False
        assert pt._pending_next_icache_buf_ft[idx] is None
        assert pt._pending_next_icache_buf_state[idx] == _FREE
        assert pt._pending_status != FetchStatus.IcacheAccessComplete


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))


class TestLedgerIsAWorkingCopy:
    """The ADR-0052 D12 registered ledger was BUILT AND THEN REVERTED.

    D12 (plan "ADR-0052 D12 — the ledger gets its register back", 2026-10-17) put a
    clock edge under the prefetch buffer: every mutator raised one buffered operation
    (`_pending_lg_alloc_*`, `_pending_lg_pop_head`, …) and `_apply_ledger_ops()` applied
    them at the edge, re-deriving `count` from the chain and the free list from the
    entries.  That machinery is GONE from the current model — `o3/per_thread_fetch_cl.py`
    contains zero occurrences of `_pending_lg_` or `_apply_ledger_ops` — and the ledger
    is again the `_pending_next_icache_buf_*` combinational working copy, mutated by the
    call that allocates and committed to `_state_*` by `@update_ff` as a copy.

    So the two pins that asserted the operation buffer
    (`test_a_release_deallocates_at_the_next_edge_and_not_before`,
    `test_coverage_reads_the_buffered_allocation_so_one_target_gets_one_entry`) are
    deleted, and the orphan-prevention they belonged to is now carried by a different
    act: ADR-0052 D15 makes the request, the allocation and the cursor consume ONE
    atomic cycle, and D13 ruling 3 makes the fill the only act that frees an entry, so
    "a release and a re-request of the same target in one cycle" has no route to happen.

    What this class still pins is the accounting D15 measures: an index claimed by one
    entry is never claimed twice in a cycle (the index IS the txn_id), and a release
    moves the occupancy and the free list together.
    """

    def test_a_second_allocation_in_one_cycle_gets_its_own_index(self):
        """ANTI-ALIASING, restated for the reverted D12.

        This pin used to assert that a second allocation in one cycle is REFUSED
        (returning 0), because under D12 the first allocation was still an un-applied
        operation and the index it would take was not yet marked busy.  With the
        operation buffer gone the premise is false, and the current model satisfies
        the property the other way: `_icache_buf_allocate` pops the free list in the
        call, so two allocations in one cycle must receive two DISTINCT non-zero
        indices.  That is the property that matters — the index IS the txn_id, so a
        repeated index would hand one response's bytes to two fetch targets.
        """
        pt = _pt()
        first = pt._icache_buf_allocate(
            0x2000, FetchTargetStamp(start_pc=0x2000, end_pc=0x2030, bb_idx=7)
        )
        assert first != 0
        second = pt._icache_buf_allocate(
            0x2040,
            FetchTargetStamp(start_pc=0x2040, end_pc=0x2060, bb_idx=8),
        )
        assert second != 0, (
            "the free-list mutation did not advance: the second claim aliased the "
            "first, so one response would name two fetch targets"
        )
        assert second != first
        assert pt._pending_next_icache_buf_count == 2
        assert pt._pending_next_icache_buf_ft[first].end_pc == 0x2030
        assert pt._pending_next_icache_buf_ft[second].end_pc == 0x2060

    def test_occupancy_and_the_free_list_move_together_at_the_release(self):
        """`count` is the chain and a freed slot is back on the free list — both in the
        working copy, committed together by the edge.

        Restated for the reverted ADR-0052 D12 (neither is *recomputed* by the edge;
        the edge copies the working copy).  The hazard this pin keeps alive is older
        and survives the restatement: ADR-0052 D9.4 recorded a `count` that ratcheted
        upward because discarded entries kept their increment while the response that
        freed them never touched it, and that starved the requester while free slots
        existed.  So the two facts are asserted as one: the occupancy drops by exactly
        the release, and the released slot is reclaimable.
        """
        pt = _pt()
        req = _peek_req(pt)
        head_idx = _seat_head(pt, req)
        tail_idx = _peek_request(pt, req)
        assert pt._pending_next_icache_buf_count == 2
        _respond(pt, head_idx)
        _respond(pt, tail_idx)
        # The release is positional: the head of the chain goes, not the caller's
        # favourite.  (D13 ruling 3 makes `_load_stage_at` its only in-model caller;
        # driving it here is the fixture, not the machine.)
        assert pt._release_head() is True
        pt.sim_tick()
        assert pt._state_icache_buf_count == 1
        assert pt._state_icache_free_list_head != 0, (
            "the released slot never reached the free list: the requester would be "
            "refused a grant it had room for"
        )
        assert (
            pt._state_icache_buf_state[head_idx] == _FREE
        ), "the released entry's slot is back on the free list"
        assert pt._state_icache_buf_head == tail_idx


class TestAbandonUnsentTopSlot:
    """F-02: the abandon hook's bound is inclusive of the top ledger slot.

    Valid ledger indices are `1.._cfg_num_icache_entries`; the free list is
    ``1 -> 2 -> ... -> entries -> 0``.  The old guard used ``>=`` and therefore
    treated the TOP slot as out of range: a request held at slot 8 and squashed
    before it was sent never returned to the free list, quietly shrinking the
    ledger to seven entries until a full reset.
    """

    def test_abandoning_the_top_slot_returns_it_to_the_free_list(self):
        pt = _pt()
        n = pt._cfg_num_icache_entries
        last = 0
        for i in range(n):
            last = pt._icache_buf_allocate(
                0x2000 + 0x40 * i,
                FetchTargetStamp(
                    start_pc=0x2000 + 0x40 * i,
                    end_pc=0x2020 + 0x40 * i,
                    bb_idx=i,
                ),
            )
            assert last != 0
        assert last == n, "the free list did not hand out the top slot last"
        assert (
            pt._pending_next_icache_buf_state[last]
            == _ICacheBufState.Allocated
        )
        assert pt._pending_next_icache_free_list_head == 0

        pt.abandon_unsent_icache_entry(last)

        assert pt._pending_next_icache_free_list_head == last, (
            "the top slot was not returned: the abandon guard excluded a valid "
            "ledger index"
        )
        again = pt._icache_buf_allocate(
            0x3000,
            FetchTargetStamp(start_pc=0x3000, end_pc=0x3020, bb_idx=99),
        )
        assert again == last, "the freed top slot was not reclaimable"

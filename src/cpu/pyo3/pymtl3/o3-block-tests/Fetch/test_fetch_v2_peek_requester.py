"""ADR-0052 D9.2 + D13 ruling 2 + D15: the single fetch-target requester.

Four laws, restated against the current front end (the file used to pin D9.2/D10,
two of whose mechanisms have since been deleted — see each pin's docstring):

1. **One requester.** The walk asks for nothing: it only answers whether the bytes
   are in hand.  `_icache_buf_allocate` has exactly one caller, `_request_next_ft`.
2. **The cursor is the position asking proceeds from, not the ledger of what was
   asked.**  ADR-0052 D13 ruling 2 deleted the requester's HEAD branch entirely
   ("the requester no longer looks at the FTQ head at all, only at the cursor the
   storage manager owns"), so a presentation on the peek port is the only thing
   that can be asked for; an un-presented peek is "no entry to pop, no fill".
3. **The peek port IS the handshake, and the handshake IS the coverage test**
   (ADR-0052 D15, replacing D10's by-name test).  A seated cursor is an
   unconsumed presentation, so the request, the allocation and the consume happen
   in ONE cycle and a presentation is claimed exactly once; a cycle that cannot
   grant leaves the cursor on the node, so the same presentation is asked for next
   cycle rather than skipped.  The by-name step-over this file used to pin is gone,
   measured wrong every time it fired (3/3 on `add`, 12/12 on `memcpy`, 53/53 on
   `median`).
4. **No address dedup** (D8, kept from I3).  Two fetch targets naming one window
   each get their own request and their own entry, and the request names the
   window the target STARTS in.

The pins that used to live here for the *decoupled* advance are restated below:
the law they asserted is inverted by D9.2, and a stale pin would hide that.
"""

from conftest import (  # noqa: F401
    make_per_thread_fetch,
    make_per_thread_tick_req,
)

from o3.per_thread_fetch_cl import (
    _AB0,
    FetchStatus,
    FetchTargetStamp,
)

# A 64-byte line of canonical `addi x0,x0,x0` (0x00000013) words.
_NOP_LINE = int(("00000013" * 8 + "10000013" * 8), 16)


def _seat_head(pt, pc, ft_end):
    """Put an entry in the ledger that NAMES the head's target, and return its index.

    This is the state a running machine is always in: an entry lives from the request
    made for its target until its FILL frees it (ADR-0052 D13 ruling 3), so while a
    target is queued an entry names it.  Under ADR-0052 D15 the ledger is no longer the
    requester's coverage TEST — the cursor's presentation is — so this helper exists to
    give a pin a live older claim, not to gate the request.
    """
    idx = pt._icache_buf_allocate(
        pc,
        FetchTargetStamp(
            start_pc=pc, end_pc=ft_end, bb_idx=3, window_base=pc & ~31
        ),
    )
    assert idx != 0
    return idx


def _running_at(pt, pc, line, ft_end, peek_start=None, peek_end=None):
    """Park the thread Running, assembled on the target `_AB0` holds.

    Restated for ADR-0052 D13 ruling 1: what the thread assembles is the STAMP of
    `_AB0`, not a head handed over on the request, so the helper stamps the slot with
    the target's own range and sends only the CURSOR on the request.  There is no
    `FtqWait` to be kept out of (D9.4 ruling (1) deleted it): a thread with nothing
    staged simply assembles nothing and writes no status, and the request port stays
    open.  The cursor's target is a distinct fetch target: a start without an end
    would name nothing.
    """
    pt._pending_status = FetchStatus.Running
    pt._pending_fetch_buf_valid[_AB0] = True
    pt._pending_fetch_buf_pc[_AB0] = line
    pt._pending_fetch_buf[_AB0] = _NOP_LINE
    pt._pending_fetch_buf_ft[_AB0] = FetchTargetStamp(
        start_pc=pc,
        end_pc=ft_end,
        bb_idx=3,
        window_base=line,
    )
    # ADR-0052 D16: `_pending_pc` is deleted; "parked on this target" is the POINTER at
    # the granule the target begins on, which is exactly what the fill that staged it
    # would have seated.  The stamp states no terminal, so the walk reaches the bound
    # and stops -- this file pins the REQUEST port, not the assembly.
    pt._pending_ptr = (pc - line) // pt._cfg_granule_bytes
    return make_per_thread_tick_req(
        pt_ftq_peek_valid=True,
        pt_ftq_peek_start_pc=0x2000 if peek_start is None else peek_start,
        pt_ftq_peek_end_pc=0x2030 if peek_end is None else peek_end,
    )


class TestOneRequester:
    """One path asks; the cursor moves only when asking succeeds."""

    def test_a_vetoed_request_leaves_the_cursor_in_place(self):
        """A cycle that cannot grant asks nothing and consumes nothing.

        Restated twice over: this pin's veto used to be `FtqWait` (deleted by
        ADR-0052 D9.4 ruling (1), because a thread-wide veto was closing the request
        port on the one cycle the prefetch had) and its `pt_ftq_head_valid=False`
        premise (deleted by D13 ruling 1).  The law is the same one D15 states: the
        vetoes stop the REQUEST and leave the cursor where it is, "which is the whole
        point: a vetoed target is asked for next cycle, not skipped".  The live veto
        used here is TrapPending, and the second leg is the forward progress the
        plan requires — the same presentation, asked for in the next cycle.
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.TrapPending
        req = make_per_thread_tick_req(
            pt_ftq_peek_valid=True,
            pt_ftq_peek_start_pc=0x1020,
            pt_ftq_peek_end_pc=0x1040,
        )
        resp = pt.tick(req)
        assert resp.pt_icache_req_valid is False
        assert resp.pt_ftq_peek_advance is False
        assert pt._pending_next_icache_buf_count == 0

        # The veto lifts; the SAME presentation is still there to be asked for.
        pt._pending_status = FetchStatus.Running
        again = pt.tick(req)
        assert again.pt_icache_req_valid is True, (
            "a veto consumed the presentation: the refused target was skipped, not "
            "held"
        )
        assert again.pt_icache_req_vaddr == 0x1020
        assert again.pt_ftq_peek_advance is True

    def test_a_request_allocates_and_consumes_the_cursor_in_one_cycle(self):
        """ADR-0052 D15: allocation, port and consume are ONE act, or none.

        Replaces `test_the_cursor_steps_over_a_target_the_ledger_already_covers`,
        whose mechanism (a by-name step-over that left the cursor to move without a
        grant) D15 deleted after measuring it wrong in every firing.  What replaces
        it is the atomicity the plan names as "the whole safety of dropping the
        test": a grant raises the advance in the same cycle, and the entry it
        allocated carries the cursor's own name.
        """
        pt = make_per_thread_fetch()
        # An older claim is live: the head's target [0x1000,0x1040) is in the ledger.
        head_idx = _seat_head(pt, 0x1000, 0x1020)
        req = _running_at(pt, 0x1000, 0x1000, 0x1020)
        r1 = pt.tick(req)
        assert r1.pt_icache_req_valid is True
        assert r1.pt_ftq_peek_advance is True, (
            "the grant did not consume the presentation it was granted for"
        )
        assert (
            pt._pending_next_icache_buf_ft[r1.pt_icache_req_txn_id].end_pc == 0x2030
        )
        assert r1.pt_icache_req_txn_id != head_idx
        assert pt._pending_next_icache_buf_count == 2
        assert pt._pending_next_icache_buf_head == head_idx, (
            "the new claim went behind the older one: the chain must stay in "
            "fetch-target order for the positional fill to pair with the queue"
        )

    # REMOVED: test_the_cursor_steps_over_a_target_the_ledger_already_covers and
    # test_the_head_is_not_asked_for_twice_while_an_entry_names_it — their subject
    # is the by-name coverage test (`_icache_buf_names_ft`), deleted by ADR-0052
    # D15 and replaced by the presentation handshake pinned above.

    def test_an_unpresented_cursor_asks_for_nothing(self):
        """ADR-0052 D13 ruling 2: "no entry to pop, no fill".

        Restated from `test_an_unseated_cursor_asks_for_the_head_and_seats_itself`,
        whose mechanism was the requester's HEAD branch: cold start used to be
        "nothing has been asked for, so ask for the head's range".  D13 ruling 2
        deleted that branch — the requester reads only the cursor — and moved the
        cold-start rule into the storage manager, where an unseated cursor PEEKS the
        head.  What this per-thread pin can therefore assert is the refusal: with no
        presentation there is nothing to ask for and the head branch must not come
        back to chase a recovery.  (The `pt._pending_lg_alloc_ft` assertion in the
        old body was ADR-0052 D12's operation buffer, which was reverted.)
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        # ADR-0052 D16: no staged stage, no position (the deleted `_pending_pc`).
        assert pt._pending_ptr == -1
        req = make_per_thread_tick_req(pt_ftq_peek_valid=False)
        resp = pt.tick(req)
        assert resp.pt_icache_req_valid is False
        assert resp.pt_ftq_peek_advance is False
        assert resp.pt_ftq_peek_reset is False
        assert pt._pending_next_icache_buf_count == 0

    def test_a_presented_cursor_is_asked_for_and_the_ledger_names_its_target(self):
        """The grant's other half: the entry is stamped in the cycle it is made.

        The ledger is the `_pending_next_icache_buf_*` working copy (ADR-0052 D12's
        registered ledger was built and then reverted), so the name the request was
        made under is readable the same cycle; `sim_tick()` below is the model's own
        edge and shows the same entry committed to `_state_*`.
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        # ADR-0052 D16: no staged stage, no position (the deleted `_pending_pc`).
        assert pt._pending_ptr == -1
        req = make_per_thread_tick_req(
            pt_ftq_peek_valid=True,
            pt_ftq_peek_start_pc=0x1000,
            pt_ftq_peek_end_pc=0x1020,
        )
        resp = pt.tick(req)
        assert resp.pt_icache_req_valid is True
        assert resp.pt_icache_req_vaddr == 0x1000
        assert resp.pt_ftq_peek_advance is True
        assert (
            pt._pending_next_icache_buf_ft[resp.pt_icache_req_txn_id].end_pc
            == 0x1020
        )
        pt.sim_tick()
        assert (
            pt._state_icache_buf_ft[resp.pt_icache_req_txn_id].end_pc == 0x1020
        )

    def test_the_walk_never_asks_for_bytes_itself(self):
        """A thread with no head and no cursor cannot get a request out of the walk.

        This is the deletion of the demand site, pinned as the negative: before D9.2
        this cycle issued a request for the window under the PC.  The front end is
        allowed to stall here — D14 rule 1: no bypass, no third state, no status
        written — but it is not allowed to ask by address, because an ask by address
        is how a second entry for one fetch target appears.
        """
        pt = make_per_thread_fetch()
        pt._pending_status = FetchStatus.Running
        # ADR-0052 D16: no staged stage, no position (the deleted `_pending_pc`).
        assert pt._pending_ptr == -1
        req = make_per_thread_tick_req(
            pt_ftq_peek_valid=False,
        )
        resp = pt.tick(req)
        assert resp.pt_icache_req_valid is False
        assert pt._pending_next_icache_buf_count == 0
        assert resp.pt_new_num_inst == 0, (
            "the walk assembled bytes it was never given"
        )

    def test_a_stage_holding_the_windows_bytes_does_not_stop_the_ask(self):
        """Bytes in hand are not a claim on the queue (ADR-0052 D15's form).

        Restated from D10's "the ledger is the ONLY coverage test".  D15 deleted the
        requester's coverage test at all — the presented cursor is what it asks for —
        so what this pin keeps is the half that still bites: a stage holding a
        window's bytes never answers "was this target asked for", because a squash or
        a re-formed target can put the walk back on bytes with no live claim, and
        the new queued target still needs its OWN entry.  That is what keeps the
        buffer 1:1 with the queue (`pdb_pairing_residual`, D15).
        """
        pt = make_per_thread_fetch()
        req = _running_at(pt, 0x1000, 0x1000, 0x1020)
        # `_AB0` holds the head's window and the ledger names NOTHING.
        assert pt._pending_next_icache_buf_count == 0
        resp = pt.tick(req)
        assert resp.pt_icache_req_valid is True
        assert resp.pt_icache_req_vaddr == 0x2000
        assert pt._pending_next_icache_buf_count == 1

    # REMOVED: test_a_cursor_pointing_back_never_appends_behind_a_younger_target —
    # its mechanism was the by-name step-over ("now the cursor names the head: pass
    # over it"), deleted by ADR-0052 D15.  The order it protected is still a law and
    # is pinned above (`the chain must stay in fetch-target order`) and by the D15
    # residuals in the composed-model suite.


class TestOneClaimPerFetchTarget:
    """ADR-0052 D15's residual, seen from the per-thread side."""

    def test_two_presentations_of_one_target_are_two_grants_only_if_both_are_seated(
        self,
    ):
        """The cursor, not the ledger, is the memory that asking happened.

        A presentation the requester consumed must not be asked for twice; the model
        guarantees that by moving the cursor on the grant, which is a storage-manager
        act Fetch only sees as `pt_ftq_peek_advance`.  What this per-thread pin
        checks is the arithmetic D15 registers: two grants, two allocations, two
        requests, two consumes — `peek_consumes == pdb_allocs == icache_requests`.
        """
        pt = make_per_thread_fetch()
        for k in range(2):
            req = _running_at(
                pt,
                0x1000,
                0x1000,
                0x1020,
                peek_start=0x2000 + 0x40 * k,
                peek_end=0x2030 + 0x40 * k,
            )
            resp = pt.tick(req)
            assert resp.pt_icache_req_valid is True
            assert resp.pt_ftq_peek_advance is True
        assert pt.get_pdb_allocs() == 0  # per-CYCLE pending, committed at the edge
        assert pt._pending_perf_pdb_allocs == 2
        assert pt._pending_perf_peek_consumes == 2
        assert pt._pending_perf_icache_requests == 2
        assert pt._pending_next_icache_buf_count == 2
        pt.sim_tick()
        assert pt.get_pdb_allocs() == 2
        assert pt.get_peek_consumes() == 2
        assert pt.get_icache_requests() == 2
        assert pt.get_ledger_live() == 2, (
            "allocs - fills - discarded - live is the pairing residual; with no fill "
            "it must equal the number of grants"
        )
        assert pt.get_ab_fills() == 0


class TestNoFetchSideCoalescing:
    """ADR-0052 D8: one request per fetch target, line collisions notwithstanding."""

    def test_two_fetch_targets_naming_one_line_yield_two_requests(self):
        """Two FTs inside the same 64B line are two fetches. This is the case the
        deleted dedup used to fold into one, and the folding is what made the
        prefetch buffer's occupancy unnameable against the FTQ."""
        pt = make_per_thread_fetch()
        # Two DIFFERENT fetch targets inside one window: [0x1000,0x1010) and
        # [0x1010,0x1020).  The ledger keys a target by its range, so distinct
        # ranges are what makes this two requests rather than one -- and the pin
        # is about the window, which both of them name.
        first = _running_at(pt, 0x1000, 0x1000, 0x1020)
        first.pt_ftq_peek_start_pc = 0x1000
        first.pt_ftq_peek_end_pc = 0x1010
        r1 = pt.tick(first)
        assert r1.pt_icache_req_valid is True
        assert r1.pt_icache_req_vaddr == 0x1000

        second = _running_at(pt, 0x1000, 0x1000, 0x1020)
        second.pt_ftq_peek_start_pc = 0x1010  # same line, next FT
        second.pt_ftq_peek_end_pc = 0x1020
        r2 = pt.tick(second)
        assert r2.pt_icache_req_valid is True
        assert r2.pt_icache_req_vaddr == 0x1000
        assert r2.pt_icache_req_txn_id != r1.pt_icache_req_txn_id
        assert pt._pending_next_icache_buf_count == 2

    def test_the_request_names_the_window_the_fetch_target_starts_in(self):
        """Start-covering, not end-covering, and WINDOW-covering, not line.

        A 32-bit instruction at 0x103E is 0x1038-FT's last granule and its key is
        0x1040 -- a byte the fetch would never claim if the request were driven from
        the FT's END. ADR-0018 §2 asked for the end-covering line because an FT could
        once reach past its window; ADR-0051 made that unreachable and ADR-0052 D1
        made the window the fetch unit, so the request is the aligned window holding
        the START (`0x1038 -> 0x1020`), which is also the buffer's tagged PC."""
        pt = make_per_thread_fetch()
        # The head is already asked for, so this cycle's request IS the cursor's.
        _seat_head(pt, 0x1000, 0x1020)
        req = _running_at(pt, 0x1000, 0x1000, 0x1020)
        req.pt_ftq_peek_start_pc = 0x1038
        req.pt_ftq_peek_end_pc = 0x1048
        resp = pt.tick(req)
        assert resp.pt_icache_req_vaddr == 0x1020


class TestPrefetchBufferBound:
    """The bound is stated, not inherited from a half-open off-by-one."""

    def test_the_buffer_holds_its_full_entry_count(self):
        """`cfg_max_outstanding` entries are fillable. The superseded bound was
        `count >= entries - 1`, which refused the LAST entry -- a silent capacity
        loss now that the entry count is a derived parameter (`FetchPdbEntries`)
        rather than a literal 4."""
        n = 3
        pt = make_per_thread_fetch(cfg_max_outstanding=n)
        issued = 0
        for k in range(n + 2):
            req = _running_at(pt, 0x1000, 0x1000, 0x1020)
            req.pt_ftq_peek_start_pc = 0x2000 + 0x40 * k
            req.pt_ftq_peek_end_pc = 0x2030 + 0x40 * k
            resp = pt.tick(req)
            if resp.pt_icache_req_valid:
                assert resp.pt_icache_req_txn_id != 0
                issued += 1
        assert issued == n
        assert pt._pending_next_icache_buf_count == n

    def test_txn_id_zero_is_never_issued(self):
        """`txn_id == 0` is the sentinel: the testbench echoes it, `find_by_txn_id(0)`
        returns 0, the response is dropped and the entry never frees. Checked on
        every request the requester made above."""
        pt = make_per_thread_fetch(cfg_max_outstanding=1)
        req = _running_at(pt, 0x1000, 0x1000, 0x1020)
        req.pt_ftq_peek_start_pc = 0x2000
        resp = pt.tick(req)
        assert resp.pt_icache_req_valid is True
        assert resp.pt_icache_req_txn_id != 0


class TestBlockedPortRefusal:
    """Plan-set 2026-10-25 #129: `pt_icache_req_blocked` is the FIRST veto.

    FetchCL owns ONE persistent pending caller-request slot.  While it is
    occupied, a request raised here could not be buffered, so it must not be
    raised either -- and it must not allocate (the allocation would be an orphan
    entry) nor advance the cursor (the advance would skip the target).  Both
    properties are atomic with "raise no request", which is why the check sits
    before every other arm, including the squash/rearm logic.
    """

    def test_blocked_tick_allocates_nothing_and_advances_nothing(self):
        pt = make_per_thread_fetch()
        req = _running_at(pt, 0x1000, _NOP_LINE, 0x1004)
        req.pt_icache_req_blocked = True
        free_before = pt._pending_next_icache_free_list_head
        allocs_before = pt._pending_perf_pdb_allocs
        consumes_before = pt._pending_perf_peek_consumes
        entries_before = pt._pending_next_icache_buf_count

        resp = pt.tick(req)

        assert resp.pt_icache_req_valid is False, "a blocked tick raised a request"
        assert resp.pt_ftq_peek_advance is False, "a blocked tick advanced the cursor"
        assert pt._pending_next_icache_free_list_head == free_before, (
            "a blocked tick consumed a ledger entry"
        )
        assert pt._pending_perf_pdb_allocs == allocs_before, (
            "a blocked tick allocated"
        )
        assert pt._pending_perf_peek_consumes == consumes_before
        assert pt._pending_next_icache_buf_count == entries_before
        # The veto is part of the message, so it must ride the round-trip.
        from o3.interfaces.per_thread_fetch_ifc import PerThreadFetchTickReq

        assert PerThreadFetchTickReq.from_dict(req.to_dict()).pt_icache_req_blocked

    def test_unblocked_tick_still_grants(self):
        """Non-vacuity for the pin above: the same fixture, flag cleared, asks.

        Without this leg a requester that never asked for anything would pass
        the blocked pin.
        """
        pt = make_per_thread_fetch()
        req = _running_at(pt, 0x1000, _NOP_LINE, 0x1004)
        assert req.pt_icache_req_blocked is False
        allocs_before = pt._pending_perf_pdb_allocs

        resp = pt.tick(req)

        assert resp.pt_icache_req_valid is True, "an unblocked tick did not ask"
        assert resp.pt_ftq_peek_advance is True
        assert pt._pending_perf_pdb_allocs == allocs_before + 1

    def test_blocked_precedes_the_squash_rearm_logic(self):
        """The check is FIRST: a blocked cycle does not consume or raise the rearm.

        If the veto sat below the rearm arm, a blocked cycle would set
        `pt_ftq_peek_reset`/`_pending_peek_rearm_clear` and the rearm would be
        spent without the requester ever seeing a settled cursor.
        """
        pt = make_per_thread_fetch()
        pt._pending_peek_rearm_raise = True
        req = make_per_thread_tick_req(
            pt_ftq_peek_valid=True,
            pt_ftq_peek_start_pc=0x1020,
            pt_ftq_peek_end_pc=0x1040,
        )
        req.pt_icache_req_blocked = True

        resp = pt.tick(req)

        assert resp.pt_ftq_peek_reset is False, (
            "the rearm arm ran in a blocked cycle"
        )
        assert pt._pending_peek_rearm_clear is False
        assert resp.pt_icache_req_valid is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

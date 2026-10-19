"""ADR-0052 D9.2: the request cursor is a prefetch position, not an authority.

Three laws, all of them about the relationship between the 1st read port (the pop
that consumes a fetch target) and the 2nd (the cursor that asks for one):

1. **A pop is never refused.** The old SM coupled the two: when the head was the
   cursor's entry, the pop asserted an internal read-stall, was dropped, AND the
   buffered pop was cleared anyway -- a refused pop is a lost pop.  That loss is
   what made ADR-0052 D6a's "advance only on a granted issue" deadlock, so the
   coupling is deleted rather than repaired.
2. **The cursor follows a pop that takes it.** It may never name an entry that has
   already been consumed: its node's forward link belongs to the free list the
   moment the pop lands, so a cursor left on it would advance into the free list.
3. **A re-seat is idempotent per thread.** Two callers want the cursor on the head
   in the same cycle -- the FTQ on squash, and Fetch after a path destroyed the
   prefetch buffer (D9 rule (i)) -- and they ask for the same value.  The buffer is
   one deep, so the second request is dropped, not an error.

There was no coverage of the peek/cursor port in this suite before this file.
"""

from conftest import make_storage_manager  # noqa: F401


def _make_entry():
    return {"valid": False, "tid": 0, "ghr": 0}


def _sm(**kwargs):
    kwargs.setdefault("depth", 8)
    kwargs.setdefault("num_threads", 1)
    kwargs["entry_factory"] = _make_entry
    kwargs["cfg_enable_peek_port"] = True
    return make_storage_manager(**kwargs)


def _chain(sm, n):
    """Append n entries, one per cycle, each tagged with its position.

    The entries have to be distinguishable: the cursor pins compare WHAT the cursor
    names, and identical payloads would make a stale pointer look correct.
    """
    idxs = []
    for k in range(n):
        idx = sm.push_back(0)
        sm.write_entry(idx, {"valid": True, "tid": 0, "ghr": k + 1})
        sm.sim_tick()
        assert idx != sm.INVALID
        idxs.append(idx)
    return idxs


def _tag(idx):
    return {"valid": True, "tid": 0, "ghr": idx}


class TestPopIsNeverRefused:
    """The 1st port does not consult the cursor."""

    def test_a_pop_whose_entry_is_the_cursor_fires(self):
        """The exact case the read-stall used to drop.

        Before D9.2 this cycle left the head where it was and deasserted rdy, and
        the buffered pop was cleared on the way -- so a consumer that retried could
        either lose the pop or, with a one-cycle retry, pop the same target twice.
        """
        sm = _sm()
        a, b = _chain(sm, 2)
        # Seat the cursor on A: advance from unset lands on next[head] = B, so step
        # the cursor back to the head with a reset, which is what a re-arm does.
        sm.peek_reset(0)
        sm.sim_tick()
        assert sm.peek_peek(0) is not None
        assert sm.head(0) == a

        assert sm.pop_front.rdy() is True
        sm.pop_front(0)
        sm.sim_tick()
        assert sm.head(0) == b, "the pop was dropped -- that is the D6a lost-pop"

    def test_the_cursor_follows_a_pop_that_takes_it(self):
        """A cursor left on a freed node would advance into the free list, whose
        forward link is not the entry's successor.  Following the pop is what keeps
        "the cursor names the next target that has never been asked for" true.
        """
        sm = _sm()
        _a, b, c = _chain(sm, 3)
        sm.peek_reset(0)  # cursor -> head (A)
        sm.sim_tick()
        assert sm.peek_peek(0)["ghr"] == 1
        sm.pop_front(0)
        sm.sim_tick()
        # The cursor was on the popped head; it must now name the new head.
        assert sm.head(0) == b
        assert sm.peek_peek(0)["ghr"] == 2
        # Advancing from there must land on C -- the live successor -- and not on a
        # recycled node, whose forward link belongs to the free list.
        sm.peek_advance(0)
        sm.sim_tick()
        assert sm.peek_peek(0) == sm.get_by_index(c)

    def test_a_pop_ahead_of_the_cursor_leaves_the_cursor_alone(self):
        """The cursor is a prefetch position: a consumption it has not reached yet
        must not move it, or the ledger forgets what has already been asked for.
        """
        sm = _sm()
        _a, _b, c = _chain(sm, 3)
        sm.peek_reset(0)
        sm.sim_tick()
        sm.peek_advance(0)  # head -> B
        sm.sim_tick()
        sm.peek_advance(0)  # B -> C
        sm.sim_tick()
        assert sm.peek_peek(0) == sm.get_by_index(c)

        sm.pop_front(0)  # consumes A; the cursor sits two ahead
        sm.sim_tick()
        assert sm.peek_peek(0) == sm.get_by_index(c)


class TestReSeatIsIdempotent:
    """Two re-seats in one cycle are one seat."""

    def test_a_second_peek_reset_for_a_thread_is_dropped_not_stacked(self):
        """The buffer is one deep and the FTQ's squash reset legitimately lands in
        the same cycle as Fetch's re-arm after a store-to-fetch flush.  Stacking
        asserted; ignoring the duplicate is exact, because both ask for the same
        value: the cursor on the live head.
        """
        sm = _sm()
        _chain(sm, 2)
        sm.peek_reset(0)
        sm.peek_reset(0)  # must not raise
        sm.sim_tick()
        assert sm.peek_peek(0) == sm.peek_front(0)
        assert sm.peek_peek(0)["ghr"] == 1

    def test_a_peek_reset_seats_the_cursor_on_the_head(self):
        """The re-arm is what a flush needs: the bytes it destroyed include targets
        the cursor has already walked past, and the only way back in front of the
        walk is to name the head again.
        """
        sm = _sm()
        a = _chain(sm, 3)[0]
        # An UNSEATED cursor steps onto next[head], so two advances reach C:
        # unset -> B, B -> C.  (A third would walk off the tail and name nothing.)
        sm.peek_advance(0)
        sm.sim_tick()
        sm.peek_advance(0)
        sm.sim_tick()
        assert sm.peek_peek(0) != sm.peek_front(0)
        assert sm.peek_peek(0)["ghr"] == 3
        sm.peek_reset(0)
        sm.sim_tick()
        assert sm.head(0) == a
        assert sm.peek_peek(0) == sm.peek_front(0)
        assert sm.peek_peek(0)["ghr"] == 1

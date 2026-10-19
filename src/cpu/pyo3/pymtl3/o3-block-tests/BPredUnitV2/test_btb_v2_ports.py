"""BTBv2CL — the per-bank port bound: 2A.8b's laws, and #52's ports.

Spec: `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` §1.6.1 (the install
port and its ≤8-pending depth), §1.2 (the window read and its buffered MRU
promotion), §3.6 (the window organization, the `(set, tag)` merge, admission
1-4), §7.1 (**1R1W per bank** — the row this file is the executable form of).
ADR: 0050 D1 (bank = whole sets; per-bank port, per-bank buffer, per-bank MRU
slot), R3 (`btb_install_buf_depth` and `btb_fill_buf_depth` are different classes
because their entries hold different widths).
Plan: `docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md` §2A.8b, and
#52 for the shape every test here now talks to.

WHAT #52 CHANGED ABOUT THIS FILE, AND WHY THE PINS DID NOT MOVE.  2A.8b bounded
the ports but left them ARRAY-WIDE inside one component, so `window_req.rdy()`
could only answer "some bank has room".  #52 makes each bank a `BTBBankV2CL` with
its own literal `window_req`/`update_req`/`fill_req`, and `BTBv2CL` keeps only the
traffic that has no address to route on.  Every bound below is therefore now a
statement about ONE bank's port, which is what §7.1 always said and what the
shared guard could only approximate.  The one test that pinned the approximation
— that the guard was an any-reduction — is gone, and `test_a_busy_bank_refuses_
its_own_read_and_its_sibling_still_accepts` pins the exactness that replaced it.

Clock convention, measured rather than assumed (see `tools/diag` probes at the
head of 2A.8b): a request issued between `sim_tick()`s is drained by the pass of
the NEXT tick and readable after the one after that — so `tick(2)` from the call
site for the group the port granted, `tick(3)` for the group it deferred.

WHAT THIS FILE PINS AND WHAT IT DELIBERATELY DOES NOT.

It pins the port BOUND: a bank places one merged window write per cycle, a second
group in that bank waits, and waiting is not dropping.  It pins that the MRU slot
is per-bank, because D1's fourth finding was that an array-wide slot serialized
every read no matter how many banks the write path had.  It pins that a fill is
one call for one window into a buffer with its own writer and its own `rdy()`,
which is what R14a forced and §3.9 requires.

It does NOT pin R1's read bypass.  A deferred group is invisible to a read for
exactly the cycles it waits — one tick longer than an admitted group, which is
what `test_a_deferred_group_is_visible_one_cycle_after_the_group_it_waited_for`
measures — and that is a real consequence of the bound, not an oversight: the
install-visibility gate (ADR-0049 §9 / ADR-0021 §7) held for free while admission
was unbounded, and a deferral is precisely a cycle in which it does not.  D3's
bypass is what restores it and is 2A.8c.  Pinning "a deferred record is
unreadable" here would lock in a law the ADR has already ruled the other way, so
the extra cycle is stated as a measured fact and the ruling stays with 2A.8d.

Geometry: `cfg_ft_size = 32`, so `align_down(pc, 32)` is the window and
`index = (wbase >> 5) % num_sets`.  Consecutive 32-byte windows land in
consecutive sets, so `W0`/`W2` are two groups in ONE bank under
`num_banks = 2` while `W0`/`W1` are two groups in TWO banks — the pair that makes
the bound track the bank rather than the arrival rate.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from conftest import tick  # noqa: E402
from o3.btb_v2_cl import BTBv2CL  # noqa: E402
from o3.interfaces.bpu_btb_ifc_v2 import (  # noqa: E402
    last2byte_key,
    BTBWindowRecord,
    BTBWindowReq,
    BTBWindowResp,
    BTBUpdateReqV2,
)
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402

FT_SIZE = 32
SLOTS = FT_SIZE // 2
BASE = 0x1000
#: Three consecutive windows. `W0` and `W2` share a bank at two banks; `W0` and
#: `W1` do not. Both pairs share the single bank at `num_banks = 1`.
W0 = BASE
W1 = BASE + FT_SIZE
W2 = BASE + 2 * FT_SIZE


def make_btb(cfg_num_sets=16, cfg_ways=4, cfg_num_banks=1, cfg_tag_bits=16):
    dut = BTBv2CL(
        cfg_num_sets=cfg_num_sets,
        cfg_ways=cfg_ways,
        cfg_tag_bits=cfg_tag_bits,
        cfg_ft_size=FT_SIZE,
        cfg_num_threads=1,
        cfg_num_banks=cfg_num_banks,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def bank_of(dut, wbase):
    """The bank a window belongs to — the array's own routing accessor."""
    return dut.bank_of(wbase)


def port(dut, pc):
    """The child component that owns `pc`, i.e. the thing holding the ports.

    #52: there is no array-wide `window_req`/`update_req`/`fill_req` to call, and
    a test that reached for one would be pinning the shape the split removed.
    """
    return dut.banks[dut.bank_of(pc)]


def install(dut, pc, target=0x9000):
    """One `btb_update_req` into the owning bank (§1.6.1)."""
    bank = port(dut, pc)
    assert bank.update_req.rdy(), "install port not ready (<=8/cycle, §1.6.1)"
    bank.update_req(
        BTBUpdateReqV2(
            valid=True,
            # ADR-0051: install by the branch's LAST-2-BYTE key (inst_size=1).
            key=last2byte_key(pc, 1),
            target=target,
            tid=0,
            br_type=int(BranchType.DirectUncond),
            is_call=False,
            is_return=False,
            is_indirect=False,
            is_uncond=False,
        )
    )


def read(dut, pc):
    return port(dut, pc).window_req(BTBWindowReq(start_pc=pc, tid=0))


def fill_window(dut, wbase, count, target0=0x9000):
    """One whole-window `fill_req` into the owning bank — R3's entry shape."""
    recs = [
        BTBWindowRecord(
            valid=True,
            offset=off,
            target=target0 + 0x10 * off,
            br_type=int(BranchType.DirectUncond),
        )
        for off in range(count)
    ]
    port(dut, wbase).fill_req(
        BTBWindowResp(window_base=wbase, records=recs, count=count)
    )
    return recs


def pending_installs(dut):
    """Pending install records summed over the banks — each has its own queue."""
    return sum(
        sum(1 for r in bank._pending_installs if r.valid) for bank in dut.banks
    )


def pending_fills(dut):
    return sum(
        sum(1 for r in bank._pending_fills if r.valid) for bank in dut.banks
    )


# ---------------------------------------------------------------------------
# The port bound, and the census that makes it observable.
# ---------------------------------------------------------------------------


def test_a_second_group_in_the_same_bank_is_not_placed_in_the_same_cycle():
    """§7.1 1R1W per bank: two groups in one bank, one merged write per cycle.

    Before 2A.8b admission had no width at all — the walk placed every pending
    group in one cycle — so this is the law the model did NOT have, and the
    census assertion is what distinguishes "the bound exists" from "the bound
    exists and anyone can see it".
    """
    dut = make_btb(cfg_num_banks=1)
    assert bank_of(dut, W0) == bank_of(dut, W2), "geometry changed: same bank"
    install(dut, W0)
    install(dut, W2)
    assert pending_installs(dut) == 2
    tick(dut, 2)
    assert read(dut, W0).count == 1, "the admitted group did not land"
    assert read(dut, W2).count == 0, (
        "a second group in the same bank was placed in one cycle: the port is "
        "not bounded, so §7.1's 1R1W per bank is not implemented"
    )
    assert dut.total_port_defer_cycles() == 1, (
        "the bound fired but the census did not count it — the instrument is "
        "decorative and no bank sweep can be read from it"
    )


def test_a_deferred_group_waits_and_lands_it_is_not_dropped():
    """D5: the drop vocabulary has three words and this is the third one.

    Waiting is not a queue refusal (the caller was already accepted) and not a
    drop (nothing is lost).  The deferred window must still arrive: an
    implementation that ate the second write would pass the test above and fail
    here, and would be strictly worse than the unbounded port it replaced.
    """
    dut = make_btb(cfg_num_banks=1)
    install(dut, W0)
    install(dut, W2)
    tick(dut, 2)
    assert read(dut, W2).count == 0
    assert pending_installs(dut) == 0, (
        "the deferred group is still sitting in the buffer two cycles on: the "
        "port never came back for it, which is a starvation the census cannot see"
    )
    tick(dut, 1)
    assert read(dut, W2).count == 1, (
        "the deferred group left the buffer and never landed: that is a drop "
        "wearing the name of a wait"
    )
    assert dut.total_port_defer_cycles() == 1, (
        "the census moved again on the way to landing: a defer counted twice is "
        "a census that cannot be summed"
    )


def test_a_deferred_group_is_visible_one_cycle_after_the_group_it_waited_for():
    """The cost of the bound, stated as a number rather than a worry.

    Two groups, one bank: the granted one is readable at `tick(2)` from the call
    site and the deferred one at `tick(3)`.  That extra cycle is the
    install-visibility gate slipping, and it is exactly what D3's read bypass
    (2A.8c) exists to close — which is why it is pinned as a measurement here and
    NOT as a law.
    """
    dut = make_btb(cfg_num_banks=1)
    install(dut, W0)
    install(dut, W2)
    tick(dut, 2)
    assert read(dut, W0).count == 1
    assert read(dut, W2).count == 0
    tick(dut, 1)
    assert read(dut, W0).count == 1
    assert read(dut, W2).count == 1


def test_two_groups_in_two_banks_are_both_placed_in_one_cycle():
    """D1: banking is the throughput term, and this is the only claim it makes.

    The SAME two-issue pattern at `num_banks = 2` with the windows chosen to fall
    in different banks: both land, and the census stays empty.  Read against the
    two tests above, the trio is the proof that the defer count tracks the BANK
    and not the arrival rate — an implementation that deferred every second
    install regardless of bank would pass those and fail this one.
    """
    dut = make_btb(cfg_num_banks=2)
    assert bank_of(dut, W0) != bank_of(dut, W1), (
        "geometry changed: these two windows must fall in different banks"
    )
    install(dut, W0)
    install(dut, W1)
    tick(dut, 2)
    assert read(dut, W0).count == 1
    assert read(dut, W1).count == 1, (
        "two groups in two DIFFERENT banks did not both land: the bound is "
        "array-wide, not per-bank, and banking buys nothing"
    )
    assert dut.total_port_defer_cycles() == 0


def test_a_single_issue_never_defers():
    """Non-vacuity control in the other direction.

    One group per cycle is the rate §3.5 actually produces at one thread (one
    resolve, one install), so the census must be zero on the ordinary path.  A
    counter that tickled here is counting something that is not port pressure —
    and this is also the pin that says ADR-0050 D1's "the merge never fires for
    resolve installs" argument is about the MODEL, not only about the buffer.
    """
    dut = make_btb(cfg_num_banks=1)
    install(dut, W0)
    tick(dut, 2)
    assert read(dut, W0).count == 1
    assert dut.total_port_defer_cycles() == 0


# ---------------------------------------------------------------------------
# The MRU slot is per-bank (D1's fourth finding).
# ---------------------------------------------------------------------------


def test_two_reads_of_two_banks_buffer_two_promotions():
    """The read path was serialized array-wide, and that is what this kills.

    A hit buffers one promotion (§1.2).  With one slot for the whole array, a
    second read in the same cycle could not buffer its own even though it landed
    in a different bank, so banking the writes would have bought no read
    throughput at all — D1's "the one way this ordering could make the design
    worse than the status quo", in its read-side form.
    """
    dut = make_btb(cfg_num_banks=2)
    install(dut, W0)
    install(dut, W1)
    tick(dut, 2)
    b0 = bank_of(dut, W0)
    b1 = bank_of(dut, W1)
    assert b0 != b1
    assert read(dut, W0).count == 1
    assert dut.banks[b0]._pending_mru is True, (
        "the read buffered no promotion in its bank"
    )
    assert dut.banks[b1]._pending_mru is False
    assert read(dut, W1).count == 1
    assert dut.banks[b0]._pending_mru is True, (
        "the second read overwrote the FIRST bank's promotion: the slot is still "
        "one for the whole array"
    )
    assert dut.banks[b1]._pending_mru is True


def test_a_busy_bank_refuses_its_own_read_and_its_sibling_still_accepts():
    """#52: the read guard belongs to a bank, so it can say exactly what it means.

    This replaces 2A.8b's pin that the guard was an ANY-REDUCTION — which was a
    truthful test of a broken shape.  A CL `rdy()` takes no argument, so the one
    port over all banks could answer only "some bank has a free MRU slot", and a
    read accepted on that promise was routed to whichever bank its address named.
    When that bank was the busy one, its promotion was overwritten and lost with
    no signal anywhere: §1(a)'s silent drop, wearing a guard.

    Banking the PORTS is the fix, and it is the only shape that can be exact: the
    caller holds the address, `bank_of` names the bank, and the guard that answers
    is the one for that bank.  The AND over banks — the other array-wide answer,
    and the one the BPU's own forwarding port falls back to — would be safe but
    buys nothing, because an idle bank would refuse a read for a sibling's busy-
    ness.  Both halves are pinned here.
    """
    dut = make_btb(cfg_num_banks=2)
    install(dut, W0)
    install(dut, W1)
    tick(dut, 2)
    b0 = bank_of(dut, W0)
    b1 = bank_of(dut, W1)
    assert b0 != b1
    assert dut.banks[b0].window_req.rdy() is True
    assert dut.banks[b1].window_req.rdy() is True
    read(dut, W0)  # a hit: this is the call that takes b0's slot
    assert dut.banks[b0].window_req.rdy() is False, (
        "the bank that just buffered a promotion still offers its read port, so "
        "a second read of it would drop the first"
    )
    assert dut.banks[b1].window_req.rdy() is True, (
        "an IDLE bank refused a read because a sibling is busy — the AND-over-"
        "banks failure, and the reason the guard had to move to the bank"
    )
    read(dut, W1)
    assert dut.banks[b1].window_req.rdy() is False
    tick(dut, 1)
    assert dut.banks[b0].window_req.rdy() is True
    assert dut.banks[b1].window_req.rdy() is True, (
        "the drain did not release the slots"
    )


def test_the_array_exposes_no_read_or_write_port_at_all():
    """#52, stated as an absence: `BTBv2CL` keeps no addressed port to misuse.

    The port surface is the law here.  A shared `window_req`/`update_req`/`fill_req`
    left on the array would keep every test above passable while the model quietly
    serialized reads and writes array-wide again, because the guard it answers is
    the one the caller cannot see through.  `flush_req` is the exception and must
    stay: it carries no address, so the array is its unit.
    """
    dut = make_btb(cfg_num_banks=2)
    for name in ("window_req", "update_req", "fill_req"):
        assert not hasattr(dut, name), (
            f"BTBv2CL.{name} is back — an array-wide port can only guard on "
            "another bank's availability, which is the defect #52 removed"
        )
    assert hasattr(dut, "flush_req"), (
        "flush has no address to route on; dropping it from the array would "
        "force the requester to hold a per-bank flush owed-set for no reason"
    )
    for bank in dut.banks:
        for name in ("window_req", "update_req", "fill_req", "flush_req"):
            assert hasattr(bank, name), f"a bank lost its {name}"


# ---------------------------------------------------------------------------
# The fill buffer: its own array, its own writer, its own rdy(), one window.
# ---------------------------------------------------------------------------


def test_a_fill_is_one_call_carrying_one_whole_window():
    """R3: `btb_fill_buf_depth` counts entries as WHOLE WINDOWS.

    Nine members is more than §1.6.1's eight-deep install queue, which is exactly
    the case the old fill leg could not place — it issued nine `update_req`s
    against a queue sized for a class §3.9 says may be dropped, and asserted.
    Here ONE `fill_req` carries all nine and all nine are readable, because the
    reservation the port answers is the width of a window.
    """
    dut = make_btb(cfg_num_banks=1)
    bank = port(dut, W0)
    assert bank._cfg_fill_buf_depth == 1
    assert bank._cfg_fill_pending == bank._cfg_slots, (
        "a depth-1 fill buffer must be exactly one window wide, or the "
        "whole-window reservation is not the whole window"
    )
    assert bank.fill_req.rdy() is True
    fill_window(dut, W0, 9)
    tick(dut, 2)
    assert read(dut, W0).count == 9, (
        "a window wider than the install queue did not land as one fill"
    )
    assert dut.total_fill_port_defer_cycles() == 0, (
        "the only fill in a depth-1 buffer cannot meet port pressure; a non-zero "
        "count means the walk deferred something it should have placed"
    )


def test_a_full_install_queue_cannot_refuse_a_fill():
    """§3.9: a never-droppable write must not depend on droppable traffic.

    Saturate the install queue (8 records, §1.6.1) and the fill port must still
    answer ready.  Before 2A.8b the two classes were one array, so a full update
    queue refused fills — and R14a (one writer per pending variable) is what
    rules out the obvious fix of letting `_buffer_fill` share it.
    """
    dut = make_btb(cfg_num_banks=1)
    for off in range(8):
        install(dut, W0 + 2 * off, target=0x9000 + 0x10 * off)
    assert pending_installs(dut) == 8
    bank = port(dut, W0)
    assert bank.update_req.rdy() is False, (
        "the install queue did not saturate"
    )
    assert bank.fill_req.rdy() is True, (
        "install traffic made a fill wait: the two classes are sharing one array"
    )


def test_a_second_fill_waits_for_the_first_to_drain():
    """The whole-window reservation is real: one fill in flight at depth 1.

    `_fills_free()` counts free entries against a window's worth, not "any slot
    is free".  A per-slot test would let a second window interleave into the
    first's group, and `_apply_fills` claims a group as a unit — so the refusal
    has to happen at admission, where the caller can see it, rather than as a
    partial placement it cannot.
    """
    dut = make_btb(cfg_num_banks=1)
    bank = port(dut, W0)
    fill_window(dut, W0, 4)
    assert bank.fill_req.rdy() is False, (
        "the fill buffer reserved a window and still advertised room for another"
    )
    tick(dut, 2)
    assert read(dut, W0).count == 4
    assert bank.fill_req.rdy() is True, (
        "the drain did not release the reservation"
    )


def test_fill_records_do_not_merge_with_an_install_group():
    """A group forms within a class and never across the two.

    §3.6's merge is what would let an install inherit a fill's placement if the
    two shared one pending array — the inversion of §3.9's `fill -> update`
    priority.  Two arrays plus one walk per array make it structurally
    impossible; the observable is that a fill and a same-window install issued in
    one cycle produce ONE window record, not two, and not a window of nine.
    """
    dut = make_btb(cfg_num_banks=1)
    fill_window(dut, W0, 1)
    install(dut, W0 + 2, target=0xB000)
    tick(dut, 3)
    resp = read(dut, W0)
    assert resp.count == 2, (
        "a fill and a second member of the same window became one record: the "
        "install merged into the fill's group"
    )
    offs = sorted(r.offset for r in resp.records)
    # Slots [0, 2], not [0, 1].  The fill's record is keyed at W0 (slot 0); the
    # install is a 4-byte branch at W0+2, and BAC §0.2(1) places a record at its
    # LAST-2-BYTE granule, key = pc + sz - 2 = W0+4, which is slot 2.  The subject
    # here is that a fill and a same-window install coalesce into ONE merged window
    # write holding BOTH members; the slots are whatever the law assigns them.
    assert offs == [0, 2]


# ---------------------------------------------------------------------------
# The bank knows which addresses are its own.
# ---------------------------------------------------------------------------


def test_a_bank_raises_on_a_set_it_does_not_own():
    """#52's ownership boundary: a misrouted request is a NAME, not a wrong answer.

    Routing is now the caller's job, and a caller that routes wrong would otherwise
    read another bank's rows and get a plausible miss or a plausible stale window —
    the worst failure shape, because it is silent and it is addressable.  The bank
    therefore asserts that the global set index it was handed actually falls to it.

    The two classes assert at DIFFERENT times, and the test states that instead of
    hiding it: a read is a pure read of committed state, so the raise is in the call
    the caller made.  An install is buffered on the spot (its `pc` is data, and
    §1.6.1's port accepts up to 8 pending without inspecting them) and the raise
    comes from the bank's own write pass, one cycle later.  Both are named failures;
    only the read is synchronous.
    """
    dut = make_btb(cfg_num_sets=16, cfg_num_banks=4)
    owner = bank_of(dut, W0)
    # The owning bank answers a read normally (no raise).
    assert read(dut, W0).count == 0
    for b in range(4):
        if b == owner:
            continue
        with pytest.raises(AssertionError, match="misrouted") as exc:
            dut.banks[b].window_req(BTBWindowReq(start_pc=W0, tid=0))
        # The message names the bank that does own it, which is the whole point of
        # the assert: a misroute tells the caller where the request belonged.
        assert f"belongs to bank {owner}" in str(exc.value)

    # The install leg, on a fresh DUT: the raise is one tick late, and a broken
    # bank must not be reused for the next case.
    for b in range(4):
        if b == owner:
            continue
        dut2 = make_btb(cfg_num_sets=16, cfg_num_banks=4)
        dut2.banks[b].update_req(
            BTBUpdateReqV2(
                valid=True,
                # ADR-0051: key-addressed install (inst_size=1).
                key=last2byte_key(W0, 1),
                target=0x9000,
                tid=0,
                br_type=int(BranchType.DirectUncond),
            )
        )
        with pytest.raises(AssertionError, match="misrouted"):
            tick(dut2, 1)


def test_the_bank_split_keeps_every_set_owned_exactly_once():
    """The partition is a partition: whole sets, none shared, none dropped.

    `cfg_num_banks` is only a knob if the sets land one-to-one, so every set index
    the §3.6 law produces must be named by exactly one bank as its own and rejected
    by the rest — and the bank's LOCAL row count must be `num_sets / banks`.
    """
    dut = make_btb(cfg_num_sets=16, cfg_num_banks=4)
    assert dut.banks[0]._cfg_bank_sets == 4
    seen = {}
    for w in range(16):
        gset = dut._win_index(BASE + FT_SIZE * w)
        seen.setdefault(gset, []).append(bank_of(dut, BASE + FT_SIZE * w))
    assert sorted(seen) == list(range(16)), "16 windows must cover 16 sets"
    for gset, banks in seen.items():
        assert set(banks) == {gset % 4}, (
            f"set {gset} was routed to {banks}; a set must belong to exactly one "
            "bank, and to the one its index names"
        )
    for b in range(4):
        owned = [g for g in seen if seen[g] and seen[g][0] == b]
        assert len(owned) == 4, f"bank {b} owns {len(owned)} sets, expected 4"


# ---------------------------------------------------------------------------
# The bank knob is a configuration law, not a hint.
# ---------------------------------------------------------------------------


def test_the_bank_count_must_be_a_power_of_two_and_no_larger_than_the_sets():
    """D1: `btb_num_banks = 2^n <= num_sets`, because a bank owns whole sets.

    A non-power-of-two makes `set & mask` wrong, and a bank count above the set
    count leaves a bank owning no set at all.  Both are geometry errors, not
    preferences, so they must raise at construction rather than mis-index later.
    """
    with pytest.raises(AssertionError, match="power of 2"):
        make_btb(cfg_num_banks=3)
    with pytest.raises(AssertionError, match="exceeds cfg_num_sets"):
        make_btb(cfg_num_sets=4, cfg_num_banks=8)
    assert make_btb(cfg_num_sets=4, cfg_num_banks=4)._cfg_num_banks == 4


def test_a_reset_leaves_no_pending_write_in_either_array():
    """R17: the reset expression is the construct expression, element for element.

    Two arrays means two things to clear, and a buffered fill that survived a
    reset would repopulate an array the flush had just invalidated.
    """
    dut = make_btb(cfg_num_banks=2)
    fill_window(dut, W0, 3)
    install(dut, W1)
    dut.sim_reset()
    tick(dut, 2)
    assert pending_installs(dut) == 0
    assert pending_fills(dut) == 0
    assert not any(bank._pending_mru for bank in dut.banks)
    assert dut.total_port_defer_cycles() == 0
    assert dut.total_fill_port_defer_cycles() == 0

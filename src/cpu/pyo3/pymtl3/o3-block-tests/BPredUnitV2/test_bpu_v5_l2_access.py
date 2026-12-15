"""BPredUnitV2CL — 2A.4' T5: the L2 ACCESS PATH (probe, dual install, fill).

Spec: BPredUnit_CL_v2_Block_Spec.md §1.8 (the message row that binds L1's read
and the L2 probe to "same window key, same cycle", and the row that says an L1
hit does NOT cancel the L2 probe), §3.6 (the window organization both arrays
share), §3.9 (finalize's `if L2_hit and L1_miss: L1 <- L2 fill`, the write
priority older squash -> younger resteer -> fill -> update, and `L1 subset of L2`
as the reason L2 is the authority), §7.1 (1R1W per array, read-first).
ADR: 0049 §2/§5/§9/§12; the training event that "always allocates in L2" hangs
off ADR-0021 as amended by ADR-0048.
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md §T5 1-6.

What this file deliberately does NOT pin: a compare of the L2 triple against the
provisional one, and any retry.  T5 point 2 stores the L2 answer in the in-flight
record and consumes it ONLY for the fill; the compare/retry leg is T6 and needs
the `front` registers T1 named as debt.  A test here that "found" a retry would
be pinning a mechanism the package says does not exist.

Geometry used throughout: L1 = 16 sets x 4 ways, L2 = 256 sets x 8 ways,
FT_SIZE = 32, so one L1 set spans windows 512 bytes apart while L2 keeps them
apart — which is why a window can be live in L2 and gone from L1, the exact
state §3.9's fill exists to repair.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from conftest import btb_bank  # noqa: E402
from o3.interfaces.bpu_btb_ifc_v2 import (  # noqa: E402
    BTBUpdateReqV2,
    BTBWindowReq,
    last2byte_key,
)
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpred_unit_v2_cl import ft_req, mk_rec, predict  # noqa: E402
from test_bpu_v2_resolve_train import resolve_only  # noqa: E402

WBASE = 0x1000
#: One L1 set is `num_sets x FT_SIZE = 16 x 32` bytes wide, so a PC this far from
#: WBASE keys to the SAME L1 set (a different tag, hence a different way) and to
#: a DIFFERENT L2 set.  That asymmetry is the whole mechanism of the eviction
#: pins below.
L1_SET_STRIDE = 16 * 32


def build(**over):
    """The block-test geometry, armed unless overridden.

    Default is `cfg_l2_enable=True` at the §7.1 architectural latency of 2,
    because every pin here is about the access path; the dark configuration is
    pinned by `test_bpu_v2_l2_config.py` and by the composed gate.
    """
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


    cfg = dict(
        cfg_cpred_type="gshare",
        cfg_hist_depth=32,
        cfg_ghr_width=8,
        cfg_num_counters=256,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_ras_depth=8,
        cfg_l2_enable=True,
    )
    cfg.update(over)
    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (cfg).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def settle(dut, extra=2):
    """Run the window all the way out: `bound` cycles in the ring, one more for
    the record to be in the COMMITTED view a reader sees, plus `extra` for the
    install visibility §3.6 promises (a write lands the cycle after it issues).
    """
    for _ in range(dut._cfg_inflight_bound + extra):
        dut.sim_tick()


def seed(array, pc, target, **over):
    """Put one record into ONE array through that array's own install port.

    Deliberately the array's callee and not the BPU's install path: the tests
    that need "L2 holds it and L1 does not" (the fill) and "L1 holds it and L2
    does not" (the invariant's negative control) must be able to write ONE array
    only.  The BPU's own dual-install path cannot express either state — that is
    the point of T5 point 3, and the reason the invariant needs a negative
    control at all.
    """
    req = BTBUpdateReqV2(
        valid=True,
        # ADR-0051: install by the branch's LAST-2-BYTE key.
        key=last2byte_key(pc, over.get("inst_size", 1)),
        target=target,
        tid=0,
        br_type=int(over.get("br_type", BranchType.DirectCond)),
        is_call=over.get("is_call", False),
        is_return=over.get("is_return", False),
        is_indirect=over.get("is_indirect", False),
        is_uncond=over.get("is_uncond", False),
    )
    # ADR-0050 D1 / #52: the install port belongs to the bank that owns `pc`,
    # so a seed that reaches the ARRAY would be calling a port the array does not
    # have.  At the default one bank this is the same port it always was.
    bank = array.banks[array.bank_of(pc)]
    assert bank.update_req.rdy(), "the install buffer of the seeded array's bank"
    bank.update_req(req)


def l2_probe_spy(dut):
    """Capture the requests the BPU sends to L2's read port.

    The key has to be observed on the WIRE, not inferred from a response: both
    arrays align a PC down before keying, so `resp.window_base` cannot
    distinguish "probed with the window base" from "probed with the FT's start
    PC".  §1.8's "same window key" is a statement about the request, so this
    wraps the BPU's own caller leg and records what it was handed.

    The BPU calls `s.l2_window_req_caller[bank]` — one `CallerIfcCL` per L2
    bank, each wired to that bank's `window_req` (#52) — so every leg gets its own
    pass-through spy and the capture sees the probe wherever the window routes.
    The spy returns the real port's response, so nothing else changes.
    """
    seen = []

    def make_spy(real):
        def spy(req):
            seen.append(req)
            return real(req)

        return spy

    dut.l2_window_req_caller = [
        make_spy(real) for real in dut.l2_window_req_caller
    ]
    return seen


class TestL2ProbeAtAccept:
    """T5 point 1: the probe is issued at accept, with L1's key, in L1's cycle."""

    def test_the_probe_carries_the_same_window_key_as_the_l1_read(self):
        b = build()
        seen = l2_probe_spy(b)
        # BAC's own order in one tick: the L1 window read first, then predict_ft
        # with what it returned (BAC v2 §4.5).  An UNALIGNED start PC on both,
        # so a probe that keyed off the raw PC instead of the window would be a
        # different request and this pin would see it.
        l1_req = BTBWindowReq(start_pc=WBASE + 0x08, tid=0)
        win = b.btb_window_req(l1_req)
        predict(b, WBASE + 0x08, [mk_rec(4, target=0x9000)])
        assert win.window_base == WBASE
        assert len(seen) == 1, (
            "T5 point 1: no L2 probe was issued at accept — the L2 array is "
            "being read by nothing again, which is the surface 2A.1 pinned and "
            "this package replaces"
        )
        assert seen[0].start_pc == win.window_base == WBASE, (
            "§1.8: `btb_window_req` (L1) and the L2 probe carry the SAME window "
            f"key (L1 aligned to 0x{win.window_base:x}, L2 asked for "
            f"0x{seen[0].start_pc:x})"
        )
        assert seen[0].tid == l1_req.tid

    def test_the_probe_happens_in_the_accept_cycle_not_later(self):
        """`_pending_l2_reads` is already 1 BEFORE any tick: the probe is part of
        the accept, not of the finalize that consumes its answer.  A probe moved
        into `_do_finalize` would still `fill`, so this is the only pin that keeps
        point 1's "same cycle" from silently becoming "same window, two cycles
        later" — which is exactly the latency §7.1's `predict_latency` prices."""
        b = build()
        seen = l2_probe_spy(b)
        b.btb_window_req(BTBWindowReq(start_pc=WBASE, tid=0))
        predict(b, WBASE, [mk_rec(0, target=0x9000)])
        assert b._pending_l2_reads == 1, (
            "the probe's verdict was not buffered in the accept cycle — either "
            "no probe ran yet, or it ran somewhere other than `predict_ft`"
        )
        assert len(seen) == 1
        assert b._state_l2_reads == 0, (
            "`_state_l2_reads` moved without an edge: a CalleeIfcCL wrote "
            "`_next_*`/`_state_*` (R19/R_FV05); the count is paid by up_process"
        )

    def test_an_l1_hit_does_not_suppress_the_l2_probe(self):
        """§1.8 says this twice — once as the law and once with its reason — so
        it gets its own pin rather than being an emergent property of another.

        Exactly the case the spec forbids a shortcut on: L1 HOLDS the window (the
        read hits), and the L2 probe still runs.  Discarding the L2 response is
        what breaks `L1 subset of L2` bookkeeping, so `l2_reads` must track the
        accepts and not the L1 misses.
        """
        b = build()
        # Make L1 hold WBASE, so the window read for it is a genuine HIT.
        seed(b.btb, WBASE, 0x9000)
        seed(b.l2, WBASE, 0x9000)
        settle(b)
        assert b.btb.committed_window(WBASE).count == 1
        before = b._state_l2_reads
        win = b.btb_window_req(BTBWindowReq(start_pc=WBASE, tid=0))
        assert win.count == 1, "the L1 read did not hit, so this is not the case"
        predict(b, WBASE, list(win.records))
        assert b._pending_l2_reads == 1, (
            "an `if l1_hit: skip_l2` shortcut — §1.8: \"an L1 hit does NOT "
            "cancel the L2 probe: discarding the L2 response would break "
            "`L1 ⊆ L2`\""
        )
        settle(b)
        assert b._state_l2_reads == before + 1
        assert b._state_l2_hits == before + 1, (
            "L2 held the window and the probe reported no hit — the answer is "
            "not being read from the L2 array"
        )

    def test_a_probe_that_hits_promotes_l2_replacement_state(self):
        """The counterpart of the amended 2A.1 pin: a MISS promotes nothing
        (§1.2's pure read), a HIT buffers exactly one MRU promotion."""
        b = build()
        seed(b.l2, WBASE, 0x9000)
        settle(b)
        l2_bank = b.l2.banks[b.l2.bank_of(WBASE)]
        way = l2_bank._find_way_state(
            l2_bank._state_ways,
            l2_bank._win_index(WBASE),
            l2_bank._win_tag(WBASE),
        )
        assert way >= 0
        predict(b, WBASE, [mk_rec(0, target=0x9000)])
        # §1.2: the hit BUFFERS one MRU promotion in the read's own cycle.  This
        # is the observable that the probe really reached L2's read port; a
        # `_state_lru` diff would not prove it, because the install that seeded
        # the window already promoted that way to MRU and re-promoting MRU is a
        # no-op.
        # 2A.8b / ADR-0050 D1's fourth finding, and #52's reason for existing: the
        # slot belongs to the BANK — not to the array as a shared scalar, and not
        # as an array-wide LIST that a shared port had to index.  `l2_bank` above is
        # the child that owns this window, so its slot is one plain latch and no
        # index can name the wrong bank.
        assert l2_bank._pending_mru is True, (
            "the L2 read of a hit window buffered no MRU promotion: the probe is "
            "not reaching the array's read port"
        )
        assert l2_bank._pending_mru_way == way


class TestAllocateAlwaysInL2:
    """T5 point 3: one install, two arrays, the same rule applied to each."""

    def test_a_taken_resolve_installs_into_both_arrays(self):
        b = build()
        predict(b, WBASE, [mk_rec(0, target=0x9000)])
        settle(b)
        fin = b.finalized_record(0)
        assert fin is not None
        # A PC the row's bitmap does not mark, so the install is not a re-stamp of
        # a resident record (see `one_member_bb` in the install suite).
        resolve_only(b, fin.bb_idx, WBASE + 0x10, target=0x9100, taken=True)
        settle(b)
        l1w = b.btb.committed_window(WBASE)
        l2w = b.l2.committed_window(WBASE)
        assert l1w.count == 1 and l2w.count == 1, (
            "T5 point 3: the install reached "
            f"L1={l1w.count} L2={l2w.count} — every path that writes L1 must "
            "allocate in L2 too"
        )
        # Same payload in both: the ONE request went to two arrays, so there is
        # no second derivation that could drift.
        assert l1w.records[0].target == l2w.records[0].target == 0x9100
        assert l1w.records[0].offset == l2w.records[0].offset
        assert b._state_l1_subset_violation == 0

    def test_the_arrays_update_if_disagreeing_rule_is_one_rule_not_two(self):
        """2A.0's admission no-op is reused, not re-derived.

        Re-installing the identical record must leave BOTH arrays' replacement
        state untouched (`_group_agrees` pre-admission drop, the S6 ruling).  The
        pin is that L2 behaves exactly like L1 on the same request — if the BPU
        had grown its own copy of the comparison, the two would be free to
        disagree, and this is where that would show.
        """
        b = build()
        predict(b, WBASE, [mk_rec(0, target=0x9000)])
        settle(b)
        fin = b.finalized_record(0)
        pc = WBASE + 0x10
        resolve_only(b, fin.bb_idx, pc, target=0x9100, taken=True)
        settle(b)
        lru1 = list(btb_bank(b.btb, WBASE)._state_lru)
        lru2 = list(btb_bank(b.l2, WBASE)._state_lru)
        rec1 = b.btb.committed_window(WBASE).records[0].target
        rec2 = b.l2.committed_window(WBASE).records[0].target
        assert rec1 == rec2 == 0x9100
        # A third resolve with the SAME pc and the SAME target: a no-op write in
        # each array, and each array decides that with its own copy of the same
        # code.
        resolve_only(b, fin.bb_idx, pc, target=0x9100, taken=True)
        settle(b)
        # The LRU rows are the OWNING bank's (#52): an array-wide row list no
        # longer exists, and the rows of a bank this window does not live in could
        # not have been touched by it anyway.
        assert (
            list(btb_bank(b.btb, WBASE)._state_lru) == lru1
        ), "L1's no-op perturbed replacement"
        assert list(btb_bank(b.l2, WBASE)._state_lru) == lru2, (
            "L2 treated the identical re-install differently from L1 — the "
            "admission rule is no longer shared"
        )


class TestFillAtFinalize:
    """T5 point 4: `L2_hit and L1_miss -> L1 <- L2 fill`, capacity-driven."""

    def test_a_window_l1_lost_and_l2_keeps_is_filled_back(self):
        b = build()
        # Three records in ONE window, so "the fill was placed" is a count and
        # not a coincidence about a single record.
        for off, tgt in ((0, 0x9000), (4, 0x9100), (8, 0x9200)):
            seed(b.l2, WBASE + 2 * off, tgt)
        settle(b)
        assert b.l2.committed_window(WBASE).count == 3
        assert b.btb.committed_window(WBASE).count == 0, (
            "L1 was supposed to miss this window — the fill's trigger is "
            "`L2_hit AND L1_miss`, and a pin on a window L1 already holds "
            "measures an update"
        )
        # BAC reads L1, gets nothing, and asks for a branch-less FT: `count == 0`
        # IS the L1 miss the law names.
        win = b.btb_window_req(BTBWindowReq(start_pc=WBASE, tid=0))
        assert win.count == 0
        predict(b, WBASE, list(win.records))
        settle(b)
        assert b._state_fill_count == 1, (
            "T5 point 4: L2 hit and L1 missed and no fill ran — a record L1 "
            "lacks is invisible to L1 forever, which is why §3.9 puts this on "
            "its own line and says it does not depend on the retry decision"
        )
        filled = b.btb.committed_window(WBASE)
        assert filled.count == 3, (
            f"a fill is NEVER droppable, but only {filled.count}/3 of L2's "
            "records landed in L1"
        )
        assert [r.target for r in filled.records] == [
            r.target for r in b.l2.committed_window(WBASE).records
        ], "the fill copied something other than what L2 held"
        assert b._state_l1_subset_violation == 0
        b.assert_should_never_fire()

    def test_a_window_sized_fill_needs_no_more_than_its_own_buffer_entry(self):
        """"A fill is never droppable" is a LAW, and 2A.8b made it a SIZING rule.

        The hazard this file used to pin was real: the fill leg went out as up to
        16 `btb_update_req`s into a buffer §1.6.1 sizes at 8 pending, so a 9-member
        window could not be placed in one pass and the only honest response was a
        raise that named itself.  ADR-0050 R3 closes it at the port rather than at
        the assert: `btb_fill_buf_depth` counts entries in WHOLE WINDOWS, so the
        largest fill there is — `cfg_slots` records — is exactly one entry, and no
        window can outgrow it.

        What this pins is therefore the opposite of the old shape: the same
        9-member fill lands in ONE pass with no raise and one `fill_count`, because
        the buffer it goes into was sized for it.  The install buffer's 8-entry
        depth is untouched (it is a different class of traffic, and §3.9 lets an
        install wait where a fill may not).
        """
        b = build()
        fbase = WBASE + 3 * L1_SET_STRIDE
        # The install buffer is 8 deep (§1.6.1), so a 9-member seed needs one
        # drain cycle between the batches — the same seeding limit as before, and
        # the reason the fill below is the interesting part, not the setup.
        for i in range(9):
            if i == 8:
                b.sim_tick()
                b.sim_tick()
            seed(b.l2, fbase + 2 * i, 0x9000 + 0x10 * i)
        settle(b)
        assert b.l2.committed_window(fbase).count == 9, (
            "the seed did not land 9 members in one L2 window; the pin below "
            "would be vacuous"
        )
        assert b.btb.committed_window(fbase).count == 0
        predict(b, fbase, [])
        b.sim_tick()
        b.sim_tick()
        # `settle`, not a fixed tick count: the fill is BUFFERED by the finalize
        # pass and drained by the array's own pass, and 2A.8b gave the fill its
        # own pending array, so the depth that makes it visible is the array's,
        # not the install queue's.
        settle(b)
        assert b._state_fill_count == 1, (
            "the 9-member window was not treated as one fill"
        )
        assert b.btb.committed_window(fbase).count == 9, (
            "a fill wider than the OLD install buffer did not land in one pass: "
            "R3 sizes the fill buffer by whole windows precisely so that this "
            "cannot happen"
        )
        assert b.btb.total_fill_port_defer_cycles() == 0, (
            "one fill in a depth-1 window buffer cannot meet port pressure; a "
            "non-zero count here means the fill deferred something else"
        )
        b.assert_l1_subset_of_l2([fbase])
        b.assert_should_never_fire()

    def test_the_fill_is_not_gated_on_an_l1_hit_of_a_different_window(self):
        """`L2_hit and L1_miss` is a statement about THIS window.  Filling must
        not be conditional on any other window's residency, and a window L1
        already holds must not be filled a second time (that would be an update,
        which §3.9 allows to be dropped — and counted)."""
        b = build()
        seed(b.l2, WBASE, 0x9000)
        seed(b.l2, WBASE + L1_SET_STRIDE, 0x9300)
        seed(b.btb, WBASE + L1_SET_STRIDE, 0x9300)
        settle(b)
        predict(b, WBASE, [])
        settle(b)
        assert b._state_fill_count == 1
        # Same window again, now resident in L1: the L1 read hits, so the fill's
        # condition is false and the count must not move.
        win = b.btb_window_req(BTBWindowReq(start_pc=WBASE, tid=0))
        assert win.count == 1
        predict(b, WBASE, list(win.records))
        settle(b)
        assert b._state_fill_count == 1, (
            "a fill fired on a window L1 already holds — that is the update "
            "trigger (§1.6.1's two triggers, one priority), not §3.9's refill"
        )


class TestPortPriority:
    """T5 point 5: 1R1W per array, so §3.9's `fill -> update` decides out loud."""

    def test_a_fill_and_an_update_in_one_cycle_drop_the_update_and_count_it(
        self,
    ):
        b = build()
        predict(b, WBASE, [mk_rec(0, target=0x9000)])
        settle(b)
        anchor = b.finalized_record(0).bb_idx
        # L2-only window for the fill, in a DIFFERENT window from the install so
        # §3.6's same-group merge cannot be what saved it.
        fbase = WBASE + 4 * L1_SET_STRIDE
        seed(b.l2, fbase, 0x9400)
        settle(b)
        predict(b, fbase, [])
        b.sim_tick()  # the accept is now aged 1; its finalize is the NEXT pass
        assert b._state_btb_l1_fill_port_lost == 0
        assert b._state_btb_dual_install_queue_full == 0
        # The resolve is issued BEFORE the tick whose pass finalizes, so the
        # update and the fill are in ONE `up_process`: finalize runs first
        # (§3.9's order), claims L1's write port, and the update loses.
        resolve_only(b, anchor, WBASE + 0x10, target=0x9500, taken=True, ticks=0)
        b.sim_tick()
        # One more edge: `_update_ff` runs FIRST, so what this pass wrote into
        # `_next_fill_count`/`_next_btb_l1_fill_port_lost` is only in `_state_*`
        # from the next tick — the counters and the shared pass are the point, and
        # the pass they come from is the one above.
        b.sim_tick()
        assert b._state_fill_count == 1, (
            "the fill lost the cycle — §3.9 orders fill BEFORE update, and a "
            "dropped fill is not a thing the spec allows"
        )
        # ADR-0050 D5: this is the PORT leg by name. §3.9's priority arbitrates
        # ports, so the column T7d/#56 sweeps must be exactly this one — and the
        # queue leg stays zero here, proving the two are not the same event.
        assert b._state_btb_l1_fill_port_lost == 1, (
            "T5 point 5: the update that shared the cycle with a fill was "
            "neither applied nor counted. It must be COUNTED, not asserted: "
            "§3.9 says a dropped update is recovered by the refill path."
        )
        assert b._state_btb_dual_install_queue_full == 0, (
            "no bank port was refused here; charging the queue leg would let a "
            "priority collision and an under-sized buffer blur into one number"
        )
        b.sim_tick()
        settle(b)
        assert b.btb.committed_window(fbase).count == 1, (
            "the fill's write did not survive the cycle it won"
        )
        # The dual install is ATOMIC: L1 refused, so L2 refused too. A record in
        # L2 that L1 lacks is legal; the reverse is the invariant's death, and an
        # install that reached only one of the two arrays is exactly that shape.
        assert b.btb.committed_window(WBASE).count == 0
        assert b.l2.committed_window(WBASE).count == 0, (
            "the dropped update still wrote L2: `L1 ⊆ L2` is only preserved by a "
            "dual install that refuses BOTH legs when either one loses"
        )

    def test_an_update_of_the_same_window_as_the_fill_shares_the_port_cycle(self):
        """§3.6 admission rule 1: a window's installs coalesce into ONE merged
        write, so an update of the very window the fill is writing is not a
        second port cycle and must not be dropped."""
        b = build()
        predict(b, WBASE, [mk_rec(0, target=0x9000)])
        settle(b)
        anchor = b.finalized_record(0).bb_idx
        fbase = WBASE + 2 * L1_SET_STRIDE
        seed(b.l2, fbase, 0x9400)
        settle(b)
        predict(b, fbase, [])
        b.sim_tick()
        resolve_only(
            b, anchor, fbase + 0x10, target=0x9600, taken=True, ticks=0
        )
        b.sim_tick()
        assert b._state_btb_l1_fill_port_lost == 0, (
            "the same window's update was charged a second port cycle; §3.6 "
            "merges a window into one write"
        )
        # The fill fired in THIS pass (`_next_fill_count` is set), so its write is
        # committed at the next edge; `settle` is the visibility §3.6 promises for
        # a buffered install, not a slack value.
        assert b._next_fill_count == 1
        settle(b)
        assert b.btb.committed_window(fbase).count == 2, (
            "the fill's record and the same-window update did not coalesce into "
            "one merged window write carrying both members"
        )
        b.assert_should_never_fire()


class TestL1SubsetOfL2:
    """T5 point 6: the invariant, as a number and as a raise — with teeth."""

    def test_the_invariant_holds_after_a_mixed_run(self):
        b = build()
        bases = []
        for i in range(6):
            wbase = WBASE + i * 0x20
            bases.append(wbase)
            predict(b, wbase, [mk_rec(0, target=0x9000 + i)])
            settle(b)
            fin = b.finalized_record(0)
            resolve_only(
                b, fin.bb_idx, wbase + 0x10, target=0xA000 + i, taken=True
            )
            settle(b)
        assert b._state_fill_count >= 0
        assert b._state_l2_reads == 6, (
            "every accept probes L2; a run of 6 accepts with fewer reads means a "
            "suppression path exists"
        )
        assert b._state_l1_subset_violation == 0
        b.assert_l1_subset_of_l2(bases)
        b.assert_should_never_fire()

    def test_the_check_fails_loudly_when_l1_holds_what_l2_never_saw(self):
        """NON-VACUITY of point 6: an invariant check that cannot fail is a
        paragraph.  Write one record into L1 behind the BPU's back — the state
        §3.9 says is unrecoverable, because L2 is the authority and can never
        learn what L1 made up — and the raising form must refuse the run while
        the census form must count it."""
        b = build()
        seed(b.btb, WBASE, 0x9000)
        settle(b)
        assert b.btb.committed_window(WBASE).count == 1
        assert b.l1_subset_violations(WBASE) == 1
        with pytest.raises(AssertionError, match="L1 ⊆ L2"):
            b.assert_l1_subset_of_l2([WBASE])
        # A control: the same window seeded into BOTH arrays passes.
        seed(b.l2, WBASE, 0x9000)
        settle(b)
        assert b.l1_subset_violations(WBASE) == 0
        b.assert_l1_subset_of_l2([WBASE])

    def test_the_census_fires_inside_a_run_not_only_in_the_end_of_run_check(self):
        """Point 6 asks for a census OR a raise; both are pinned, because the
        per-finalize census is what fails a composed run that never calls the
        end-of-run check (and `assert_should_never_fire` reads it)."""
        b = build()
        seed(b.btb, WBASE, 0x9000)
        settle(b)
        # A finalize samples the window it is retiring; make that window the
        # poisoned one and the accumulator must move.
        predict(b, WBASE, [mk_rec(0, target=0x9000)])
        settle(b)
        assert b._state_l1_subset_violation >= 1
        with pytest.raises(AssertionError, match="L1 ⊆ L2"):
            b.assert_should_never_fire()

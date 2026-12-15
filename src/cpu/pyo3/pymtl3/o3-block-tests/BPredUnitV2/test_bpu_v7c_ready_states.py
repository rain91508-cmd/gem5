"""BPredUnitV2CL / BACV2CL — 2A.6 T7c: `ready` as a port, §6.1's named states,
and the armed `hist_full` reject retired.

Spec: BPredUnit_CL_v2_Block_Spec.md §1.8 (the `ready` row: "Deasserted at the
in-flight bound, and TRANSITIVELY when finalize stalls"; and `predict_req` —
"Valid only while `ready` is asserted"), §3.9 ("`hist_full` is NOT a reject here:
pools-short stalls finalize and transitively deasserts `ready`; §3.1 step 0's
side-effect-free reject is a ONE-CYCLE mechanism and does not apply"), §6.1 (the
three added states), §5.5 (the one-cycle backpressure that stays).
ADR: 0049 §8.
Plan: 2026-09-28-plan-2a-l1-l2-transport.md §"T7 — decomposition", package T7c.

WHAT THIS PACKAGE DELIBERATELY DOES NOT PIN:
  * `Retrying` (§6.1's third state) does not exist yet — the retry leg is T7b.
    A state no code can reach is the `dec_bpu_btb_miss` mistake, so it is absent
    from `bpu_status` rather than stubbed.
  * the write-law / port-priority sweep (T7d) and its three open law questions.

MEASURED CONTEXT for the pins below (armed, pinned seed, bound 2):
  * `rv64ua-p-lrsc` pre-T7c refused 1609 accepts; post-T7c it refuses 0 and
    spends 11607 cycles in the finalize stall, at an UNCHANGED cycle count.
  * The same ELF with the transport DARK refuses 3646 accepts, and must keep
    doing so: §3.9's retirement is scoped to the armed configuration.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from o3.interfaces.bpu_btb_ifc_v2 import (  # noqa: E402
    BTBUpdateReqV2,
    last2byte_key,
)
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402
from test_bpred_unit_v2_cl import (  # noqa: E402
    mk_rec,
    predict,
)

WBASE = 0x1000
SLOT = 6
PC = WBASE + 2 * SLOT
TGT = 0xB000
STRONG_TAKEN = 3
STRONG_NT = 0
L1_COUNTERS = 256
L2_COUNTERS = 512
L2_BANKS = 2
INST_SHIFT = 2


def build(**over):
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


    cfg = dict(
        cfg_cpred_type="gshare",
        cfg_hist_depth=8,
        cfg_ghr_width=8,
        cfg_num_counters=L1_COUNTERS,
        cfg_inst_shift=INST_SHIFT,
        cfg_num_threads=1,
        cfg_ras_depth=8,
        cfg_l2_enable=True,
        cfg_predict_latency=2,
        cfg_cpred_l2_type="gshare",
        cfg_cpred_l2_num_counters=L2_COUNTERS,
        cfg_cpred_l2_ghr_width=8,
        cfg_cpred_l2_num_banks=L2_BANKS,
    )
    cfg.update(over)
    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(**{k[4:] if k.startswith("cfg_") else k: v for k, v in (cfg).items()}))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def settle(dut, extra=1):
    for _ in range(dut._cfg_inflight_bound + extra):
        dut.sim_tick()


def last2byte_key(pc, inst_size):
    sz = 4 if inst_size else 2
    return (pc + sz - 1) & ~1


def l1_index(key, ghr=0, num_counters=L1_COUNTERS):
    from o3.interfaces.bpu_cpred_ifc_v2 import SLOT_FOLD_MASK

    group = key >> INST_SHIFT
    if (key >> 1) & 1:
        group ^= SLOT_FOLD_MASK % num_counters
    return (group ^ ghr) % num_counters


def seed_l1(dut, key, value):
    i = l1_index(key)
    dut.cpred._state_counters[i] = value
    dut.cpred._next_counters[i] = value


def install(array, pc, target, br_type=BranchType.DirectCond):
    req = BTBUpdateReqV2(
        valid=True,
        # ADR-0051: install by the branch's LAST-2-BYTE key (inst_size=1 below).
        key=last2byte_key(pc, 1),
        target=target,
        tid=0,
        br_type=int(br_type),
        is_call=br_type in (BranchType.CallDirect, BranchType.CallIndirect),
        is_return=br_type == BranchType.Return,
        is_indirect=br_type
        in (BranchType.IndirectCond, BranchType.IndirectUncond),
        is_uncond=br_type
        not in (BranchType.DirectCond, BranchType.IndirectCond),
    )
    # #52: the install port belongs to the bank that owns `pc`.
    bank = array.banks[array.bank_of(pc)]
    assert bank.update_req.rdy()
    bank.update_req(req)


def arm(dut, taken=True):
    """One resident branch in both arrays, counters set, tables agree.

    Dark, there IS no second array (`s.l2` is constructed only under
    `cfg_l2_enable`), so the arms the one-cycle pins need are L1-only."""
    install(dut.btb, PC, TGT)
    if hasattr(dut, "l2"):
        install(dut.l2, PC, TGT)
    settle(dut, extra=1)
    k = last2byte_key(PC, 1)
    v = STRONG_TAKEN if taken else STRONG_NT
    seed_l1(dut, k, v)
    if not hasattr(dut, "cpred_l2"):
        return
    i = k >> INST_SHIFT
    if (k >> 1) & 1:
        from o3.interfaces.bpu_cpred_ifc_v2 import slot_fold_for

        i ^= slot_fold_for(L2_COUNTERS)
    bank = (k >> 1) & (L2_BANKS - 1)
    idx = ((i % (L2_COUNTERS // L2_BANKS)) << 1) | bank
    dut.cpred_l2._state_counters[idx] = v
    dut.cpred_l2._next_counters[idx] = v
    settle(dut, extra=0)


def drive(dut, wbase=WBASE):
    return predict(dut, wbase + 2 * SLOT, [mk_rec(SLOT, target=TGT)])


# ======================================================================
# 1. `ready` as a port (§1.8)
# ======================================================================


class TestReadyPort:
    def test_the_transport_dark_always_answers_ready(self):
        """§5.5's one-cycle backpressure is a REFUSE on the response, not a
        deasserted level; with the transport dark `ready` is not a thing the
        front end is allowed to stall on, so it answers True unconditionally.
        """
        b = build(cfg_l2_enable=False)
        for _i in range(4):
            assert b.predict_ft.rdy() is True
            drive(b)
            settle(b)

    def test_ready_deasserts_exactly_at_the_inflight_bound(self):
        """ADR-0049 §8's bound is what `ready` means.  One accept in flight still
        leaves headroom at bound 2; two do not."""
        b = build()
        assert b._cfg_inflight_bound == 2
        arm(b)
        assert b.predict_ft_accept.rdy() is True
        drive(b)
        # Accepted, one window outstanding, still below the bound.
        assert (
            b._next_inflight_occupancy[0] + b._pending_inflight_count[0] == 1
        )
        assert b.predict_ft_accept.rdy() is True
        drive(b)
        assert b.predict_ft_accept.rdy() is False, (
            "the ring is at the bound and `ready` still says yes — the port is "
            "not the bound's face"
        )

    def test_ready_returns_when_the_head_finalizes(self):
        """A level that goes low and never comes back is a deadlock, not
        backpressure: draining the ring must re-assert it."""
        b = build()
        arm(b)
        drive(b)
        drive(b)
        assert b.predict_ft_accept.rdy() is False
        settle(b, extra=2)
        assert b.predict_ft_accept.rdy() is True
        perf = b.get_perf()
        # RESTATED by 2A.6 T7b B2b: this used to require `finalize_count >= 2`, i.e.
        # that a full ring always DRAINS into the emit path. The pin's subject is
        # `ready` returning, and what B2b added is a second way for the ring to
        # drain — a retried window is killed, so the bound closes again without an
        # emit. Requiring two finalizes would have made `ready` look dependent on the
        # emit path, which is exactly the transitive claim §1.8's `ready` row makes.
        # What has to hold instead is the transport's own accounting: every accepted
        # window ended as a finalize, a void, or residue in the ring.
        assert perf["accept_count"] == (
            perf["finalize_count"]
            + perf["voided_count"]
            + b._state_inflight_occupancy[0]
        ), perf
        assert perf["finalize_count"] + perf["voided_count"] == 2, perf

    def test_a_caller_that_ignores_ready_raises_instead_of_being_declined(
        self,
    ):
        """2A.6 consolidation: the bound has ONE predicate and three readers.

        Over-accepting used to return `accepted=False` — a tolerant path that let a
        caller which never consulted `ready` keep running with the violation buried
        in a census.  §3.9 retired the predict reject in this configuration, so a
        refusal at the bound has nothing left to mean: the callee raises, and R15
        makes a protocol violation fail the run instead of describing it.  The
        assertions AFTER the raise are the point — the raise is the first thing the
        callee does, so the ring and the allocation budget are exactly as the caller
        left them.
        """
        b = build()
        arm(b)
        bound = b._cfg_inflight_bound
        for _i in range(bound):
            assert b.predict_ft_accept.rdy() is True
            assert drive(b).accepted is True
        assert b.predict_ft_accept.rdy() is False
        allocs0 = b._next_alloc_total
        with pytest.raises(
            RuntimeError, match="while `predict_ft_accept.rdy\\(\\)` is False"
        ):
            drive(b)
        assert (
            b._pending_inflight_count[0] == bound
        ), "the violating call left the ring exactly as it found it"
        assert b._next_alloc_total == allocs0, "and spent no allocation"

    def test_ready_is_not_a_second_bound(self):
        """§1.8 says `ready` deasserts at the bound and TRANSITIVELY when
        finalize stalls.  The transitive half is the ring staying full — there is
        deliberately no second condition inside `ready`, because a level that
        also consulted the pools would deassert for windows that need no row and
        would stall fetch that is otherwise productive."""
        b = build()
        arm(b)
        # FTQ-full is the stall's OTHER term; it must NOT reach `ready` directly.
        b.notify_ftq_full(0, True)
        settle(b, extra=0)
        assert b.predict_ft_accept.rdy() is True, (
            "`ready` went low on a finalize-stall term instead of on the bound — "
            "the transitiveness in §1.8 is the ring filling, not a second test"
        )
        b.notify_ftq_full(0, False)
        settle(b, extra=1)


# ======================================================================
# 2. The armed `hist_full` reject is retired (§3.9), the dark one is not (§5.5)
# ======================================================================


class TestArmedHistFullRejectRetired:
    def _fill_pools(self, b):
        """Drive entry windows until the hist pool cannot cover another row."""
        for _i in range(b._cfg_hist_depth + 4):
            if not b.hist_is_full():
                drive(b)
                settle(b, extra=1)
                continue
            return True
        return False

    def test_a_window_is_accepted_even_when_the_pools_cannot_cover_it(self):
        """§3.9's replacement law in one sentence: a window that cannot finalize
        never touches committed state, so there is nothing to refuse at accept.
        Pools short => the window enters the ring and finalize holds."""
        b = build()
        arm(b)
        assert self._fill_pools(
            b
        ), "the hist pool never filled, so this pin measured nothing"
        assert b.hist_is_full()
        perf0 = b.get_perf()
        resp = drive(b)
        assert resp.accepted is True, (
            "the armed accept still refused on pools-short: §3.9's retire did "
            "not land at the site that matters"
        )
        assert resp.valid is True
        settle(b, extra=3)
        perf1 = b.get_perf()
        assert (
            perf1["predict_refused_cycles"] == perf0["predict_refused_cycles"]
        ), (
            "an armed accept refused on pools-short, which is exactly the leg "
            f"§3.9 retires ({perf0['predict_refused_cycles']} -> "
            f"{perf1['predict_refused_cycles']})"
        )

    def test_the_stall_instead_of_the_reject_is_what_holds_the_window(self):
        """The same run, read from the other side: the window is not finalized
        while the pools are short, and the reason is the NAMED stall —
        `finalize_stalled` is 1 and `bpu_status` says `FinalizeStall`."""
        b = build()
        arm(b)
        assert self._fill_pools(b)
        fin0 = b.get_perf()["finalize_count"]
        drive(b)
        settle(b, extra=3)
        perf = b.get_perf()
        assert perf["finalize_count"] == fin0, (
            "the head window finalized despite pools-short — the stall that is "
            "supposed to replace the reject is not holding"
        )
        assert perf["finalize_stalled"] == 1, perf
        assert perf["bpu_status"] == "FinalizeStall", perf

    def test_the_one_cycle_configuration_keeps_its_reject(self):
        """§5.5 and §3.9 together scope the retirement to the transport.  With
        the flag dark, `hist_full` is STILL the backpressure, still
        side-effect-free, and `predict_refused_cycles` is where a run shows it.
        Measured: `rv64ua-p-lrsc` dark refuses 3646 accepts — a leg this package
        must not touch."""
        b = build(cfg_l2_enable=False)
        arm(b)
        for _i in range(b._cfg_hist_depth + 6):
            drive(b)
            settle(b, extra=1)
        perf = b.get_perf()
        assert perf["predict_refused_cycles"] > 0, (
            "the one-cycle reject went silent — the retire leaked into the "
            "configuration §3.9 scopes it out of"
        )
        assert perf["finalize_stalled"] == 0, perf
        assert perf["bpu_status"] == "Ready", perf


# ======================================================================
# 3. §6.1's state names
# ======================================================================


class TestStatusNames:
    def test_idle_is_ready_then_busy_then_ready_again(self):
        """`Busy` is §6.1's "an accepted window is still in flight" — read off
        the COMMITTED occupancy, so it becomes visible one edge after the accept
        and disappears once the ring drains.  Nothing here is a new register: the
        name is derived, which is why it cannot drift from the state it names.
        """
        b = build()
        arm(b)
        seen = set()
        for _i in range(12):
            # A CORRECT caller: `ready` first, issue only if it holds.  (The
            # callee now raises instead of declining, so a probe loop that
            # ignored the level would end the run rather than sample it.)
            if b.predict_ft_accept.rdy():
                drive(b)
            b.sim_tick()
            perf = b.get_perf()
            busy = perf["in_flight_occupancy"] > 0
            stalled = perf["finalize_stalled"] == 1
            expect = (
                "FinalizeStall" if stalled else ("Busy" if busy else "Ready")
            )
            assert perf["bpu_status"] == expect, perf
            seen.add(perf["bpu_status"])
            settle(b, extra=0)
        assert "Ready" in seen, seen
        # `Busy` on its own terms: the state is a reading of the committed ring,
        # so name the condition instead of racing the pipeline that produces it.
        b._state_inflight_occupancy[0] = 1
        b._state_finalize_stalled[0] = 0
        assert b.get_perf()["bpu_status"] == "Busy", b.get_perf()
        b._state_finalize_stalled[0] = 1
        assert b.get_perf()["bpu_status"] == "FinalizeStall", (
            "the stall does not outrank `Busy` — §6.1's FinalizeStall is the "
            "narrower statement and must win"
        )

    def test_retrying_is_absent_until_t7b(self):
        """A state no code can reach is the `dec_bpu_btb_miss` mistake: a field
        with no producer and an arm with no test, both green.  Pinning its
        ABSENCE is what makes adding it in T7b a deliberate change rather than a
        name that was always there."""
        b = build()
        assert b.bpu_status(0) in ("Ready", "Busy", "FinalizeStall")
        assert b.get_perf()["bpu_status"] != "Retrying"


# ======================================================================
# 4. BAC holds on the port instead of discovering a refusal
# ======================================================================


class TestBacHoldsOnReady:
    def test_a_held_cycle_issues_no_window_read_and_no_predict(self):
        """§1.8's `predict_req` row: "Valid only while `ready` is asserted".
        The hold sits BEFORE the window read on purpose — `BTBv2CL._window_req`
        buffers an MRU promotion on a hit, so a held cycle that still reads the
        array is not held.  The harness's `predict_calls` / `window_calls` logs
        are the whole pin: a refusal-shaped hold (issue, then discard) would
        leave entries behind and fail it."""
        bac_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "BACV2")
        )
        sys.path.insert(0, bac_dir)
        from test_bac_v2_cl import make_bac_v2

        dut = make_bac_v2(
            cfg_l2_enable=True, cfg_predict_latency=2, real_predict=True
        )
        bound = dut.bpu._cfg_inflight_bound
        n_p0 = len(dut._harness_bpu.predict_calls)
        n_w0 = len(dut._harness_bpu.window_calls)
        # Name the condition rather than manufacturing it through the pipeline:
        # measured, a productive front end at bound 2 never reaches this state at
        # BAC's issue point (`ready_hold_cycles == 0` on every local ELF), which
        # is exactly why the gate needs a block pin and not only a census.
        dut.bpu._state_inflight_occupancy[0] = bound
        # BOTH images: a lone `_state_*` write is overwritten at the next edge by
        # the shadow, which is why every harness in this tree seeds pairs.
        dut.bpu._next_inflight_occupancy[0] = bound
        assert dut.bpu.predict_ft_accept.rdy() is False
        dut.sim_tick()
        assert len(dut._harness_bpu.predict_calls) == n_p0, (
            "BAC issued a predict while `ready` was low — the port is advisory "
            "decoration, not a gate"
        )
        assert (
            len(dut._harness_bpu.window_calls) == n_w0
        ), "the held cycle still read the BTB (and buffered its MRU promotion)"
        assert dut._state_ready_hold_cycles >= 1, (
            "the hold was taken but not counted, so no composed run can be read "
            "against the port"
        )

    def test_a_held_cycle_issues_no_window_read_and_no_predict(self):
        """§1.8's `predict_req` row: "Valid only while `ready` is asserted".
        The hold sits BEFORE the window read on purpose — `BTBv2CL._window_req`
        buffers an MRU promotion on a hit, so a held cycle that still reads the
        array is not held.  The harness's `predict_calls` / `window_calls` logs
        are the whole pin: a refusal-shaped hold (issue, then discard) would
        leave entries behind and fail it.

        The condition is NAMED rather than manufactured through the pipeline,
        and that is a measured fact, not a shortcut: every local ELF reports
        `ready_hold_cycles == 0`, because a productive front end at bound 2 never
        finds the ring full at its own issue point.  A gate no composed run
        reaches has to be pinned at block level or it is decoration."""
        bac_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "BACV2")
        )
        sys.path.insert(0, bac_dir)
        from o3.bac_v2_cl import BACStatusV2
        from test_bac_v2_cl import (
            cycle,
            make_bac_v2,
            make_stubs,
            make_tick_req,
        )

        bpu_h, ftq_h = make_stubs()
        dut = make_bac_v2(
            bpu=bpu_h,
            ftq=ftq_h,
            cfg_l2_enable=True,
            cfg_predict_latency=2,
            # Armed, BAC's generation leg reads the PROVISIONAL response shape,
            # which only the real callee produces; the scripted one answers with
            # the one-cycle message.
            real_predict=True,
        )
        dut.set_status(0, BACStatusV2.Running)
        dut.set_pc(0, 0x4000)
        # The level is FORCED at its source rather than manufactured through the
        # pipeline.  Seeding the ring registers does not work: a lone write is
        # overwritten at the edge by the shadow, and measured here the ring was
        # back at 0 before BAC's tick even looked at it -- so the pin states the
        # premise (`ready` low) and lets the model draw the conclusion.
        # §1.8's `ready` IS this port's guard (2A.6 fold, R20 waived), so the
        # premise is forced on the guard itself.
        dut.bpu.predict_ft_accept.rdy.method = lambda: False
        assert dut.bpu.predict_ft_accept.rdy() is False
        hold0 = dut._state_ready_hold_cycles
        hold_next = dut._next_ready_hold_cycles
        cycle(dut, make_tick_req())
        assert (
            bpu_h.window_calls == []
        ), "the held cycle still read the BTB (and buffered its MRU promotion)"
        assert bpu_h.predict_calls == [], (
            "BAC issued a predict while `ready` was low — the port is advisory "
            "decoration, not a gate"
        )
        assert dut.get_pc(0) == 0x4000, "a held cycle moved the committed PC"
        # `_next`, not `_state`: `up_commit` runs at the EDGE, which in CL mode
        # precedes every `@update_once` of the tick -- so what one tick counts is
        # only published at the next one.  Same +1 the transport's own censuses
        # carry.
        assert dut._next_ready_hold_cycles == hold_next + 1, (
            "the hold was taken but not counted, so no composed run can be read "
            "against the port"
        )

    def test_the_gate_is_inert_with_the_transport_dark(self):
        """Dark, `ready` answers True, so generation runs exactly as §3.3 always
        said — and the hold census stays 0 forever.  This is the byte-identity
        claim for the new rung: measured, dark `refused_cycles` on
        `rv64ua-p-lrsc` is 3646 before and after T7c."""
        bac_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "BACV2")
        )
        sys.path.insert(0, bac_dir)
        from o3.bac_v2_cl import BACStatusV2
        from test_bac_v2_cl import (
            cycle,
            make_bac_v2,
            make_stubs,
            make_tick_req,
        )

        bpu_h, ftq_h = make_stubs()
        dut = make_bac_v2(bpu=bpu_h, ftq=ftq_h)
        dut.set_status(0, BACStatusV2.Running)
        dut.set_pc(0, 0x4000)
        dut.bpu._state_inflight_occupancy[0] = 4
        cycle(dut, make_tick_req())
        assert bpu_h.predict_calls != [], (
            "the dark configuration stopped issuing — `ready` is not a signal "
            "the one-cycle path has"
        )
        assert dut._state_ready_hold_cycles == 0

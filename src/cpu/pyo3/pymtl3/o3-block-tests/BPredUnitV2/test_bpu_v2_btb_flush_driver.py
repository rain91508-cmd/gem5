"""BPredUnitV2CL — the BTB flush surface, block fixture (#55).

The mechanism under test (implemented):
  * Commit's SquashAfterPending FSM (the `fence.i` / serialize-after squash)
    exposes a LEVEL on the backward bus for as long as the FSM is pending;
  * BAC forms ONE pulse at the `_squash(tid, pc)` site where it actually
    applies the redirect, and calls `s.btb_flush_req`;
  * the BPU's `btb_flush_req` is a CALLEE port whose method fans the request
    out to L1 and — when the transport is armed — L2 (ADR-0049), and whose
    `rdy()` is the AND over both arrays (each of which is the AND over its
    banks).
The flush must be issued in the redirect cycle R, because the first
post-redirect BTB read is BAC's next `generateFetchTarget` at R+1.  A flush
call in cycle R is applied by the bank's `up_process` in R and committed at
the R -> R+1 edge, so the R+1 read sees an empty array.  A same-cycle read
(R) is NOT protected — the bank answers from committed state.

The harness below plays BAC's role: an @update_once calls the child BPU's
callee port INSIDE a tick, which is exactly where BAC's `up_tick` calls it.
That distinction is load-bearing: a call made from the test *between* ticks is
one cycle earlier relative to the bank's commit edge, and would make the
"next-cycle read sees the flush" assertion off by one.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import btb_bank, btb_read  # noqa: E402
from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2  # noqa: E402
from o3.interfaces.backward_ctrl_ifc import BranchResolve  # noqa: E402
from o3.interfaces.bpu_btb_ifc_v2 import (  # noqa: E402
    BTBFlushReq,
    BTBWindowRecord,
)
from o3.interfaces.bpu_predict_ifc_v2 import BPUPredictFTReq  # noqa: E402
from o3.interfaces.bpu_squash_ifc import BPUSquashReq  # noqa: E402
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import (  # noqa: E402
    Component,
    DefaultPassGroup,
    M,
    U,
    update_once,
)

SQUASH_TYPE_CORRECTIVE = 1
WBASE = 0x1000


def _mk_rec(offset, target=0):
    return BTBWindowRecord(
        valid=True,
        offset=offset,
        target=target,
        br_type=int(BranchType.DirectCond),
        is_call=False,
        is_return=False,
        is_indirect=False,
        is_uncond=False,
    )


def _ft_req(start_pc, records, tid=0):
    wbase = start_pc & ~31
    return BPUPredictFTReq(
        valid=True,
        tid=tid,
        start_pc=start_pc,
        window_base=wbase,
        count=len(records),
        records=list(records),
    )


class FlushHarness(Component):
    """A BPU plus the one act BAC's redirect site will perform.

    `fire` is a test-driven plain attribute (never a signal): set it for ONE
    tick to model "this is the cycle the serialize-after squash redirects".
    The @update_once is the driver — it calls the BPU's callee port from
    inside the tick, the same phase BAC's `up_tick` runs in.
    """

    def construct(s, **bpu_kwargs):
        from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


        s.bpu = BPredUnitV2CL(cfg=BPredUnitV2Cfg(num_threads=1, **{k[4:] if k.startswith("cfg_") else k: v for k, v in (bpu_kwargs).items()}))
        s.fire = False
        s.drove = 0

        @update_once
        def up_drive():
            if s.fire:
                assert s.bpu.btb_flush_req.rdy(), (
                    "the bank's flush latch refused a lone pulse — the AND "
                    "over banks is only False while a flush is already "
                    "buffered this cycle, so two pulses in one cycle is the "
                    "caller bug this asserts against"
                )
                s.bpu.btb_flush_req(BTBFlushReq(valid=True))
                s.drove = s.drove + 1
            s.fire = False

        s.up_drive = up_drive

        # 1. `M(flush_req) < U(bank.up_process)` exists INSIDE each bank, but
        #    the array's broadcast method calls the bank methods from Python:
        #    the scheduler sees the array's `flush_req` node, not the calls in
        #    its body.  `BTBv2CL` now states `M(s.flush_req) < U(bank.up_process)`
        #    for every bank, and the BPU states `M(btb_flush_req) < M(btb.flush_req)`,
        #    so the caller's block is ordered against the bank by the MODEL.
        #    Only the top-level driver edge (a block calls this top-level callee)
        #    is the harness's to declare; the former explicit
        #    `U(up_drive) < U(bank.up_process)` is deleted so this fixture pins
        #    the model's own chain.
        s.add_constraints(U(up_drive) < M(s.bpu.btb_flush_req))


def make_harness(**bpu_kwargs):
    h = FlushHarness(**bpu_kwargs)
    h.apply(DefaultPassGroup())
    h.sim_reset()
    return h


def _predict(h, start_pc, records):
    return h.bpu.predict_ft(_ft_req(start_pc, records))


def _one_member_bb(h, pc=0x1000, target=0x9000, rec_offset=8):
    """Allocate a BB row through a real predict (as the install tests do)."""
    resp = _predict(h, pc, [_mk_rec(rec_offset, target=target)])
    h.sim_tick()
    h.sim_tick()
    return resp


def _correct(h, bb_idx, pc, target, taken, br_type=BranchType.DirectCond):
    """The resolve + corrective pair a mispredict produces (ADR-0048)."""
    assert h.bpu.resolve_req.rdy()
    h.bpu.resolve_req(
        BranchResolve(
            bc_resolve_valid=True,
            bc_resolve_tid=0,
            bc_resolve_rob_idx=1,
            bc_resolve_bb_idx=bb_idx,
            bc_resolve_pc=pc,
            bc_resolve_inst_size=1,
            bc_resolve_taken=taken,
            bc_resolve_target=target,
            bc_resolve_branch_type=int(br_type),
            bc_resolve_is_call=False,
            bc_resolve_is_uncond=False,
            bc_resolve_mispredict=True,
        )
    )
    assert h.bpu.squash_req.rdy()
    h.bpu.squash_req(
        BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=SQUASH_TYPE_CORRECTIVE,
            bpu_squash_bb_idx=bb_idx,
            bpu_squash_tid=0,
            bpu_squash_pc=pc,
            bpu_squash_target=target,
            bpu_squash_taken=taken,
            bpu_squash_branch_type=int(br_type),
            bpu_squash_is_call=False,
            bpu_squash_is_uncond=False,
            bpu_squash_inst_size=1,
        )
    )
    h.sim_tick()
    h.sim_tick()
    h.sim_tick()


def _probe(h):
    resp = btb_read(h.bpu.btb, WBASE)
    return list(resp.records[: resp.count])


def _installed_harness():
    h = make_harness()
    row = _one_member_bb(h)
    _correct(h, row.bb_idx, 0x1000, 0x9000, True)
    recs = _probe(h)
    assert len(recs) == 1, f"fixture precondition: {len(recs)} records, want 1"
    assert int(recs[0].target) == 0x9000
    return h


def test_no_flush_control_keeps_the_installed_record():
    """CONTROL: without the driver the record survives the same cycle budget.

    Non-vacuity for the flush test: if the record disappeared on its own (a
    fixture that never installed one, or an array that lost it), this fails.
    """
    h = _installed_harness()
    h.sim_tick()
    h.sim_tick()
    recs = _probe(h)
    assert len(recs) == 1 and int(recs[0].target) == 0x9000, (
        "the no-flush control lost the record; the flush test would be vacuous"
    )


def test_flush_pulse_clears_the_installed_record():
    """The proposed driver endpoint: one pulse in the redirect cycle clears L1.

    fire -> tick R (BAC's update phase calls the port; the bank applies the
    invalidate to `_next_*`) -> tick R+1 (@update_ff commits it).  The read
    after the R+1 tick is the first post-redirect read, and it is empty.
    """
    h = _installed_harness()
    h.fire = True
    h.sim_tick()   # R: driver fires; bank up_process applies to _next_*
    h.sim_tick()   # R+1: state cleared at the edge
    assert h.drove == 1, "the driver did not run exactly once"
    recs = _probe(h)
    assert recs == [], (
        f"the flush left {len(recs)} records — a stale target survives the "
        "redirect and the first post-redirect read sees it"
    )


def test_a_same_cycle_read_is_not_protected_but_the_next_cycle_is():
    """Cycle-ordering pin: the flush is a bank latch, not a combinational wipe.

    In the redirect cycle R the bank's `window_req` is a PURE READ of committed
    state, so a read in R still answers from the pre-flush array (this is why
    the pulse must land in R, not R+1).  The first read after the R -> R+1
    edge must be empty.
    """
    h = _installed_harness()
    h.fire = True
    h.sim_tick()   # R: driver fires; a read in this cycle still sees committed state
    assert len(_probe(h)) == 1, (
        "a same-cycle read saw the flush — the bank's read is defined as a "
        "pure read of committed state, so this fixture would be modelling a "
        "combinational wipe the hardware does not have"
    )
    h.sim_tick()   # R+1: the edge commits the flush
    assert _probe(h) == [], "the first next-cycle read still saw the record"


def test_flush_rdy_is_false_only_while_a_pulse_is_buffered():
    """Pulse shape: the bank latch is depth-1 per bank, so a second pulse in
    the same cycle is refused; the next cycle accepts again (idempotent).

    The call is made from the test (between ticks) so the latch is still
    pending when `rdy()` is read — a driver call inside the tick is consumed
    by that same tick's `up_process`, after which the latch is free again.
    """
    h = _installed_harness()
    h.bpu.btb_flush_req(BTBFlushReq(valid=True))
    assert h.bpu.btb_flush_req.rdy() is False, (
        "the flush latch reported free in the cycle its pulse was buffered — "
        "the array-level AND would then admit a partial second broadcast"
    )
    h.sim_tick()
    assert h.bpu.btb_flush_req.rdy() is True


def test_one_pulse_clears_every_bank():
    """Broadcast scope: a flush carries no address, so it is the ARRAY's unit.

    Two windows in two different banks; one pulse through the BPU port clears
    both.  (Per-bank callers were ruled out by #54 — a subset invalidation is
    the one state §1.6.1's no-address carve-out exists to make unrepresentable.)
    """
    h = make_harness(cfg_btb_l1_num_banks=2)
    # 0x1000>>5 = 128 and 0x1020>>5 = 129, so the two windows land in set 0
    # and set 1 and the 2-bank split puts them in DIFFERENT banks.
    r0 = _one_member_bb(h, pc=0x1000, target=0x9000, rec_offset=8)
    _correct(h, r0.bb_idx, 0x1000, 0x9000, True)
    r1 = _one_member_bb(h, pc=0x1020, target=0xA000, rec_offset=8)
    _correct(h, r1.bb_idx, 0x1020, 0xA000, True)
    assert h.bpu.btb.bank_of(0x1000) != h.bpu.btb.bank_of(0x1020)
    assert btb_read(h.bpu.btb, 0x1000).count == 1
    assert btb_read(h.bpu.btb, 0x1020).count == 1

    h.fire = True
    h.sim_tick()
    h.sim_tick()
    assert btb_read(h.bpu.btb, 0x1000).count == 0
    assert btb_read(h.bpu.btb, 0x1020).count == 0


def test_the_l1_and_l2_fan_out_and_the_and_guard():
    """FAN-OUT PIN (#55, armed configuration): ADR-0049 line 56 says the flush
    clears BOTH arrays, because a stale L2 entry re-installs on the next
    probe.  The BPU's single `btb_flush_req` port is therefore the L1+L2
    fan-out, and its `rdy()` is the AND over both arrays.

    The L2 half is proven non-vacuously: buffering a flush directly on the L2
    array (between ticks, so the latch is still pending) must turn the
    exported guard FALSE even though L1 is free.  A port that ignored L2
    would answer True and accept a pulse that invalidated L1 only.
    """
    h = make_harness(cfg_l2_enable=True)
    assert hasattr(h.bpu.l2, "flush_req")
    assert h.bpu.btb_flush_req.rdy() is True
    h.bpu.l2.flush_req(BTBFlushReq(valid=True))
    assert h.bpu.btb_flush_req.rdy() is False, (
        "the exported rdy ignored L2's latch — a pulse accepted here would "
        "flush L1 only, and the stale L2 window would re-install"
    )
    h.sim_tick()
    assert h.bpu.btb_flush_req.rdy() is True


def _seed_array(arr, wbase, offset=8, target=0x9000):
    """One window record into ONE array, through its own bank write port.

    No tick here: `install_window` ticks the array itself, which is a child
    and has no `sim_tick`; the caller ticks the harness.
    """
    btb_bank(arr, wbase).update_req(
        BTBUpdateReqV2(
            valid=True,
            key=wbase + 2 * offset,
            target=target,
            tid=0,
            br_type=int(BranchType.DirectCond),
            is_call=False,
            is_return=False,
            is_indirect=False,
            is_uncond=False,
        )
    )


def test_one_pulse_clears_both_arrays():
    """SCOPE DONE (#55, armed configuration): one pulse through the BPU's
    single port clears L1 AND L2.

    Before the fan-out this test measured the opposite — L1 empty, L2 still
    holding the record — which is the state ADR-0049 line 56 warns re-fills
    L1 on the next probe.  Seeding BOTH arrays through their own write ports
    makes the assertion non-vacuous in each direction.
    """
    h = make_harness(cfg_l2_enable=True)
    # Seed BOTH arrays through their own write ports.  (The resolve path is
    # not used here: with the transport armed a predict response is
    # PROVISIONAL and its bb_idx is not the commit anchor; the scope claim is
    # about what a flush clears, not about how a record got there.)
    _seed_array(h.bpu.btb, WBASE)
    _seed_array(h.bpu.l2, WBASE)
    h.sim_tick()
    h.sim_tick()
    assert btb_read(h.bpu.btb, WBASE).count == 1
    assert h.bpu.l2.committed_window(WBASE).count == 1

    h.fire = True
    h.sim_tick()
    h.sim_tick()
    assert btb_read(h.bpu.btb, WBASE).count == 0, "L1 was not flushed"
    assert h.bpu.l2.committed_window(WBASE).count == 0, (
        "L2 kept the record — the fan-out is still L1-only, and a stale L2 "
        "window re-installs on the next probe (ADR-0049)"
    )

    # The L2 array's own port still works (the capability the fan-out uses).
    _seed_array(h.bpu.l2, WBASE)
    h.sim_tick()
    h.sim_tick()
    assert h.bpu.l2.committed_window(WBASE).count == 1
    h.bpu.l2.flush_req(BTBFlushReq(valid=True))
    h.sim_tick()
    h.sim_tick()
    assert h.bpu.l2.committed_window(WBASE).count == 0, (
        "the L2 array cannot be flushed by its own port"
    )


if __name__ == "__main__":
    import pytest

    raise SystemExit(pytest.main([__file__, "-v"]))

"""BAC v2 — the serialize-after BTB invalidation pulse (#55).

Spec/design: a committed serialize-after (fence.i / CSR / sfence) reaches BAC
as `bc_commit_squash` (Commit's Phase 2).  The SAME bus beat carries
`bc_serialize_after_squash`, a LEVEL that is high for as long as Commit's FSM
sits in `SquashAfterPending`.  BAC pulses the BTB flush from `_squash` — the
site that applies the redirect — and only when that level is set, so

  * a level that spans several cycles still yields exactly ONE pulse per
    redirect (the pulse belongs to the redirect event, not to the level's
    edges), and
  * a trap / mispredict squash never touches the BTB.

The BPU is the real child here, so the pulse traverses the whole fan-out
(BAC caller -> BPU callee -> L1/L2 array -> every bank).  The pulse COUNT is
taken by wrapping BAC's own caller-side copy of the port, the same
"save-orig / record-and-forward" convention this directory's harness uses.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from test_bac_v2_cl import (  # noqa: E402
    cycle,
    make_bac_v2,
    make_stubs,
    make_tick_req,
)

from o3.bac_v2_cl import BACStatusV2  # noqa: E402
from o3.interfaces.backward_ctrl_ifc import CommitInfo  # noqa: E402


def _count_pulses(dut):
    """Record every BTB-flush pulse BAC issues (forwarding to the real BPU)."""
    orig = dut.btb_flush_req.method.method
    pulses = []

    def _record(req):
        pulses.append(req)
        return orig(req)

    dut.btb_flush_req.method.method = _record
    return pulses


def _serialize_after_beat(pc=0x2000, level=True, commit_squash=True):
    """One tick req: the commit squash beat and its serialize-after level."""
    return make_tick_req(
        bc_commit_squash=[commit_squash],
        commit_info=[CommitInfo(pc=pc, mispredictInst=None)],
        bc_bb_idx=[5],
        bc_serialize_after_squash=[level],
    )


def test_one_flush_pulse_across_a_multi_cycle_level():
    """ONE pulse for ONE serialize-after redirect, level held high around it.

    Non-vacuity: the redirect really moves bacPC, so the squash the pulse
    belongs to fired; and the level is deliberately still high in the two
    cycles AFTER the redirect — a pulse gated on the level's edges rather than
    on `_squash` would emit three.
    """
    bpu, ftq = make_stubs()
    dut = make_bac_v2(bpu=bpu, ftq=ftq)
    pulses = _count_pulses(dut)
    dut.set_status(0, BACStatusV2.Running)
    dut.set_pc(0, 0x1000)

    # R — the redirect cycle: the level and the commit squash ride the beat.
    cycle(dut, _serialize_after_beat())
    assert dut.get_pc(0) == 0x2000, "fixture precondition: no redirect happened"
    assert len(pulses) == 1, "the redirect cycle must issue exactly one pulse"

    # The level persists for two more cycles with no redirect to attach to.
    cycle(dut, make_tick_req(bc_serialize_after_squash=[True]))
    cycle(dut, make_tick_req(bc_serialize_after_squash=[True]))
    assert len(pulses) == 1, (
        f"{len(pulses)} pulses for one redirect — the flush is being re-issued "
        "per level cycle instead of once per redirect"
    )


def test_a_non_serialize_squash_does_not_flush():
    """CONTROL: a type-0 commit squash (trap/trap-return style) flushes nothing.

    It is the same BAC path, the same redirect and the same commit-squash bit
    — only the serialize-after level is absent, so any pulse here would mean
    every trap threw the BTB away.
    """
    bpu, ftq = make_stubs()
    dut = make_bac_v2(bpu=bpu, ftq=ftq)
    pulses = _count_pulses(dut)
    dut.set_status(0, BACStatusV2.Running)
    dut.set_pc(0, 0x1000)

    cycle(dut, _serialize_after_beat(level=False))
    assert dut.get_pc(0) == 0x2000, "fixture precondition: no redirect happened"
    assert dut.get_status(0) == BACStatusV2.Squashing
    assert pulses == [], (
        "a non-serialize squash flushed the BTB — the level is not gating the "
        "pulse"
    )

"""Frontend v2 composition — the FTQ-full LEVEL's scheduling edge, pinned where
it is observable (2A.4' T3b, "pin gap filed, not waved").

Spec: BPredUnit_CL_v2_Block_Spec.md §3.9 (`finalize(w): if pools_short or
ftq_full: STALL finalize`), §1.8's `ready` row ("deasserted at the in-flight
bound, and transitively when finalize stalls"); BAC_CL_v2 §4.6 ("FTQ full |
checked at **finalize**; a full FTQ stalls finalize and transitively `ready`").
Plan: docs/superpowers/plans/2026-09-28-plan-2a-l1-l2-transport.md, "T3b",
the paragraph "Pin gap filed, not waved".
ADR / Traps: #14 (a CalleeIfcCL write read by an `@update_once` without an
`M(callee) < U(block)` edge is a coin flip).

WHAT THE EDGE IS
----------------
`bpred_unit_v2_cl.py` declares

    M(s.notify_ftq_full)     < U(up_process)
    M(s.notify_ftq_full.rdy) < U(up_process)

BAC drives the FTQ-full level from INSIDE its own `up_tick` (P0 of §4.6), and
`up_process` is that write's only consumer: it publishes `_next_ftq_full[tid]`
and `_do_finalize` stalls on it in the SAME pass.  That same-cycle reading is
what makes the stall conservative by one cycle instead of being one cycle late;
one cycle late is exactly T3a's loss (a record emitted into a skid BAC cannot
drain, then overwritten).

WHY THE PIN IS NOT IN `FrontendV2` OR `BACV2`
--------------------------------------------
Measured, not assumed (mutation probe on this tree, `FrontendV2` at
`cfg_l2_enable=True`): with both edges deleted the elaborated DAG is
**byte-identical** — same 19 constraint pairs, same 17 schedule vertices — and
`_notify_ftq_full` is not a schedule vertex at all, because a `CalleeIfcCL`
called inline from an update block is not one (only FL/blocking interfaces get
greenlet-wrapped; `GenDAGPass.py:586-592`).  What the edge does is feed
GenDAGPass's total-constraint rule, which derives `U(caller_block) <
U(up_process)` from `M(callee) < U(up_process)`; in `FrontendV2` and in `BACV2`
that derived pair is ALREADY explicit (`frontend_cl.py:389` and
`bac_v2_cl.py:1516` both state `U(bac.up_tick) < U(bpu.up_process)`), so it is
masked there and no permutation of any existing composition can see its
absence — which is why the deletion "was caught by NOTHING: 8 tests passed at 9
permutation seeds".

So the level where the edge has unique force is a composition whose caller block
is ordered against the BPU's `up_process` by NOTHING BUT THIS EDGE.  That is the
fixture below: a real `BPredUnitV2CL` child plus one driver `@update_once` that
re-drives the level every cycle exactly as BAC's P0 does, and no constraint at
the parent level.  With the edge, `U(up_driver) < U(bpu.up_process)` is derived
and every schedule permutation stalls the finalize on the cycle the level says
full.  Without it the order is a coin flip, and on the seeds that draw
up_process-first the due window EMITS anyway — the overwrite T3b exists to
prevent.

Proof of teeth is in the report: deleting the two edges makes
`test_the_level_stalls_the_finalize_of_its_own_cycle_at_every_seed` fail on the
permutation seeds, and the control in
`test_the_scenario_is_not_vacuous_without_the_level` shows the same scenario
does emit when the level is never raised.
"""

import os
import subprocess  # nosec: this file runs its own scenario in a fresh interpreter
import sys

sys.path.insert(0, os.path.dirname(__file__))

WBASE = 0x1000
SECOND = 0x1020


def make_level_top(bound=2):
    """A composed top: the REAL BPU plus a caller that re-drives the level.

    Deliberately NO `add_constraints` here — the only thing that may order the
    driver ahead of the BPU's `up_process` is the BPU's own
    `M(s.notify_ftq_full) < U(up_process)`.  BAC's P0 is the model for the call
    shape: one call per tid per cycle, re-driven in both directions, carrying the
    level the caller observed (`ftq_is_full` there, `s.level` here).
    """
    from o3.bpred_unit_v2_cl import BPredUnitV2CL
    from pymtl3 import Component, DefaultPassGroup, update_once

    class FtqLevelTop(Component):
        def construct(s):
            s.bpu = BPredUnitV2CL(
                cfg_cpred_type="gshare",
                cfg_hist_depth=16,
                cfg_ghr_width=8,
                cfg_num_counters=256,
                cfg_inst_shift=2,
                cfg_num_threads=1,
                cfg_ras_depth=8,
                cfg_l2_enable=True,
                cfg_predict_latency=bound,
            )
            # The caller's own view of its FTQ, re-driven every cycle below.  A
            # plain attribute: it is written between ticks by the test, which is
            # what `s.ftq_is_full(tid)` is for BAC — a read, not model state.
            s.level = False

            @update_once
            def up_driver():
                s.bpu.notify_ftq_full(0, s.level)

    dut = FtqLevelTop()
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def accept_window(dut, window_base):
    """One `predict_ft` accept, as BAC's generation leg issues it (§1.1).

    A single not-taken conditional at slot 0: `count == 1` makes it a
    member-bearing window (§3.1 step 6 arms ANB), so it is a normal finalize and
    a normal emit candidate — the shape the level is supposed to hold back.
    """
    from o3.interfaces.bpu_btb_ifc_v2 import BTBWindowRecord
    from o3.interfaces.bpu_predict_ifc_v2 import BPUPredictFTReq
    from o3.interfaces.types import BranchType

    rec = BTBWindowRecord(
        valid=True,
        offset=0,
        target=0x9000,
        br_type=int(BranchType.DirectCond),
        inst_size=1,
    )
    return dut.bpu.predict_ft(
        BPUPredictFTReq(
            valid=True,
            tid=0,
            start_pc=window_base,
            window_base=window_base,
            count=1,
            records=[rec],
        )
    )


def run_level_scenario(bound=2, raise_level=True):
    """Accept one window, raise the level on the cycle it becomes DUE.

    Returns `"EMITTED"` if a record came out of `_do_finalize` while the caller
    was saying FTQ-full, `"STALLED"` if none did — the §3.9 same-cycle stall.

    The timing is the ring's own: the accept lands in the callee's pending
    buffer, the next pass promotes it at age 1, and it is due when its age
    reaches `bound`.  The level goes high before that second pass, so a
    same-cycle consumer MUST see it; the only way it can miss is by running
    `up_process` before the driver, which is what the deleted edge allows.
    """
    dut = make_level_top(bound=bound)
    dut.level = False
    resp = accept_window(dut, WBASE)
    assert resp.accepted is True, f"the accept was refused: {resp}"
    dut.sim_tick()  # promoted into the ring, age 1: not due at bound >= 2
    dut.level = raise_level
    for _ in range(bound + 1):
        dut.sim_tick()
        if dut.bpu._next_finalized[0] is not None:
            return "EMITTED"
    return "STALLED"


_LEVEL_SCENARIO = r'''
import sys
sys.path.insert(0, {fe_dir!r})
import conftest  # noqa: F401  installs the o3 shadow-package bootstrap
from test_frontend_v2_finalize_level_edge import run_level_scenario

print("OUTCOME", run_level_scenario())
'''

_CONTROL_SCENARIO = r'''
import sys
sys.path.insert(0, {fe_dir!r})
import conftest  # noqa: F401  installs the o3 shadow-package bootstrap
from test_frontend_v2_finalize_level_edge import run_level_scenario  # noqa: F401

print("OUTCOME", run_level_scenario(raise_level=False))
'''

# `PYMTL3_SCHED_PERM_SEED` is read at `apply()` time, so every seed needs a
# fresh interpreter (the same reason `TestScheduleSeedSweep` subprocesses).
SEEDS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12)


def _run(code, seed):
    fe_dir = os.path.dirname(os.path.abspath(__file__))
    env = dict(os.environ, PYMTL3_SCHED_PERM_SEED=str(seed))
    out = subprocess.run(  # nosec: fixed interpreter, fixed scenario
        [sys.executable, "-c", code.format(fe_dir=fe_dir)],
        capture_output=True,
        text=True,
        env=env,
        cwd=fe_dir,
    )
    assert out.returncode == 0, (
        f"seed {seed}: scenario crashed\n{out.stdout}\n{out.stderr}"
    )
    line = next(
        ln for ln in out.stdout.splitlines() if ln.startswith("OUTCOME ")
    )
    return line.split()[1]


class TestFinalizeLevelEdge:
    """`M(s.notify_ftq_full) < U(up_process)`, pinned at its one observable level."""

    def test_the_level_stalls_the_finalize_of_its_own_cycle_at_every_seed(self):
        """No permutation may let the due window out on a cycle the caller said
        FTQ-full.  With the edge this is a derived
        `U(up_driver) < U(bpu.up_process)` and every seed stalls; without it the
        pair is unconstrained and the up_process-first draws emit the record —
        over a skid BAC never drained, which is T3a's silent drop."""
        outcomes = {seed: _run(_LEVEL_SCENARIO, seed) for seed in SEEDS}
        bad = {s: o for s, o in outcomes.items() if o != "STALLED"}
        assert not bad, (
            "the FTQ-full level reached the finalize stage one cycle late on "
            f"seeds {sorted(bad)} — the schedule is deciding whether a record "
            "is held or overwritten, i.e. "
            "M(s.notify_ftq_full) < U(up_process) is gone (Trap #14). "
            f"Outcomes: {outcomes}"
        )

    def test_the_scenario_is_not_vacuous_without_the_level(self):
        """Same fixture, same window, level never raised: the record MUST come
        out.  Without this control the sweep above could pass on a scenario that
        never reaches a due finalize at all (an empty ring "stalls" for every
        seed and proves nothing), so the non-vacuity of `STALLED` is exactly the
        fact that the SAME run emits the moment the caller stops saying full."""
        outcomes = {seed: _run(_CONTROL_SCENARIO, seed) for seed in SEEDS[:4]}
        assert set(outcomes.values()) == {"EMITTED"}, (
            f"with the level held low the window never came out: {outcomes} — "
            "the scenario does not reach a due finalize, so it cannot pin the "
            "stall either"
        )

    def test_the_edge_alone_orders_the_driver_ahead_of_the_finalize(self):
        """The fixture states no parent constraint, so this read is the edge's
        own contribution: the derived pair exists in the elaborated DAG."""
        dut = make_level_top()
        pairs = {
            (getattr(u, "__name__", "?"), getattr(v, "__name__", "?"))
            for (u, v) in dut._dag.all_constraints
        }
        assert ("up_driver", "up_process") in pairs, (
            "`M(s.notify_ftq_full) < U(up_process)` did not reach the DAG: "
            f"nothing orders the level's driver ahead of the finalize pass. "
            f"Constraint pairs seen: {sorted(pairs)}"
        )

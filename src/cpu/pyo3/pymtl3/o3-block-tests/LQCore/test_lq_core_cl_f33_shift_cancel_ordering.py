"""F3.3 regression: L1/L2 shift-register cancel-before-pop ordering.

The LQCore L1/L2 speculation shift registers fire `fu_early_complete` at
`T_issue + L1_HIT_LAT - ISS_LAT` (speculative early-ack). When the load
completes via a D-Cache response in the SAME cycle the shift entry reaches
the pop slot, `up_process` calls `_cancel_shift_speculation` to clear the
slot so the pop is SILENT (ADR 0033 §12 Q16 "pop is silent"; D4-race fix).

Without a `U(up_process) < U(up_once_l1_shift)` / `U(up_once_l2_shift)`
ordering, the pop can run BEFORE the cancel in the same cycle and fire a
STALE `fu_early_complete` (wakes the dependent consumer to data that is
about to be overwritten / recycled). This test ACTIVATES the shift
machinery (non-default L1_HIT_LAT=3 gives shift depth 2) and forces the
same-cycle collision:

  1. LQ entry[0] parked at fsm='waiting_resp' with mem-IQ identity (4,7).
  2. `push_l1_spec`/`push_l2_spec` buffers the shift entry (+1 cycle).
  3. tick 0: up_clear applies the push; the shift moves it to slot[0].
  4. `dcache_resp` fired between tick 0 and tick 1.
  5. tick 1: up_process drains the response -> completes the load ->
     `_cancel_shift_speculation(4,7)` clears slot[0]; the shift pop check
     reads slot[0] in the SAME cycle.

With the F3.3 constraints the cancel always wins -> no `fu_early_complete`.
Without them (canonical), the schedule places the short force-ack/shift
chain before `up_process`, so the pop fires a stale ack.

This test FAILS on canonical (no constraints) and PASSES with the
constraints — the coverage-gap regression test for the latent race.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lq_core
from o3.interfaces.lsq_dcache_ifc import LoadDCacheResp


class TestF33ShiftCancelOrdering:
    """F3.3: L1/L2 shift-register cancel-before-pop ordering (U<U)."""

    @staticmethod
    def _setup_waiting_resp_load(dut):
        """Park LQ entry[0] at fsm='waiting_resp' with mem-IQ identity (4,7)."""
        e = dut.state_lq[0]
        e["valid"] = True
        e["fsm"] = "waiting_resp"
        e["cluster_id"] = 4
        e["iq_local_id"] = 7
        e["seqnum"] = 100
        e["tid"] = 0
        e["size"] = 4
        e["is_signed"] = False
        e["dest_phys_reg"] = 5
        e["is_lr"] = False
        e["is_atomic"] = False
        e["sq_idx"] = -1
        e["split"] = None
        e["completed"] = False
        e["has_stale_translation"] = False
        e["phys_addr"] = 0x1000
        e["eff_addr_valid"] = True
        e["sq_head"] = 0
        e["strictly_ordered"] = False
        e["vaddr"] = 0x1000
        e["pending_producers"] = 0

    def _run_collision(self, dut, which):
        """Drive the same-cycle cancel-vs-pop collision; return fired acks."""
        self._setup_waiting_resp_load(dut)

        fired = []
        dut.fu_early_complete.method = lambda *a, **k: fired.append(a)

        # Push the speculation shift entry via the real CalleeIfcCL
        # (buffered into pending, applied by up_clear @update_ff next tick).
        if which == "l1":
            dut.push_l1_spec(4, 7, 100)
        else:
            dut.push_l2_spec(4, 7, 100)

        # tick 0: up_clear applies the push -> slot[-1]; the shift moves it
        # to slot[0] (pop position).
        dut.sim_tick()
        shift_reg = (
            dut.state_l1_spec_shift_reg
            if which == "l1"
            else dut.state_l2_spec_shift_reg
        )
        # Positive control: the machinery must be ACTIVE — the entry reached
        # the pop slot (slot[0]) exactly as designed.
        assert len(shift_reg) == 2, (
            f"shift depth must be 2 with L1_HIT_LAT=3, ISS_LAT=1; "
            f"got {len(shift_reg)}"
        )
        assert shift_reg[0]["valid"] is True, (
            "push_l1_spec/push_l2_spec must land the entry at slot[0] after "
            "one tick (shift machinery active); got "
            f"slot[0]={shift_reg[0]}"
        )

        # Fire the D-Cache response: its completion-cancel lands in the NEXT
        # cycle's up_process — the SAME cycle the shift entry pops.
        dut.dcache_resp(
            LoadDCacheResp(idx=0, is_frag1=False, data=0xDEAD, fault=0)
        )

        # tick 1: pop cycle collides with the completion cancel.
        dut.sim_tick()
        # tick 2: drain the FIFO commit; absorb any late stray fire.
        dut.sim_tick()

        # The load must have completed via the response (completion path
        # activated) — otherwise the cancel never ran and the assertion
        # below would be vacuous.
        assert dut.state_lq[0]["fsm"] == "complete", (
            f"D-Cache response must complete the load (fsm='complete'); "
            f"got fsm={dut.state_lq[0]['fsm']}"
        )
        return fired

    def test_l1_shift_pop_silent_on_completion_cancel(self):
        """L1 shift pop must be silent when completion cancels the entry.

        With L1_HIT_LAT=3 (depth 2) the shift machinery is active; the D-Cache
        response completes the load on the pop cycle. Without the
        `U(up_process) < U(up_once_l1_shift)` ordering, canonical fires a
        stale (4, 7, 100) `fu_early_complete`; with the constraint the cancel
        wins and the pop is silent.
        """
        dut = make_lq_core(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1, cfg_L2_HIT_LAT=3)
        fired = self._run_collision(dut, "l1")
        assert (4, 7, 100) not in fired, (
            "stale fu_early_complete fired for a canceled L1 shift entry: "
            f"{fired}. The completion cancel must run before the shift pop "
            "(U(up_process) < U(up_once_l1_shift))."
        )

    def test_l2_shift_pop_silent_on_completion_cancel(self):
        """L2 shift pop must be silent when completion cancels the entry.

        Same scenario as the L1 test, driving the L2 speculation shift
        register (`U(up_process) < U(up_once_l2_shift)`).
        """
        dut = make_lq_core(cfg_L1_HIT_LAT=3, cfg_ISS_LAT=1, cfg_L2_HIT_LAT=3)
        fired = self._run_collision(dut, "l2")
        assert (4, 7, 100) not in fired, (
            "stale fu_early_complete fired for a canceled L2 shift entry: "
            f"{fired}. The completion cancel must run before the shift pop "
            "(U(up_process) < U(up_once_l2_shift))."
        )

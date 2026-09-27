"""ADR 0033 §12 Q16: FUPool force-early-complete on squash.

When a squash event arrives for an in-flight FU instruction, FUPool fires
fu_early_complete IMMEDIATELY (bypasses normal issue + op_lat - ISS_LAT
timing). This unblocks dependents sooner, speeding up squashed-region IQ
drain under lazy squash.

Per ADR 0033 §12 Q16 (FUPool side):
- Squash event triggers immediate fu_early_complete
- FU computation is NOT cancelled (CL model simplification)
- fu_real_complete still fires at natural completion (for IQ dealloc)

RED phase: tests will fail because FUPool has no ic_squash port.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import (
    make_add_instruction,
    make_fupool,
)
from o3.interfaces.fu_complete_ifc import WBInfo
from o3.interfaces.fu_operand_ifc import FUOperandReq
from o3.interfaces.iq_issue_ifc import MemUopType
from o3.params import O3Params as P


class TestSquashForceEarlyCompleteADR0033:
    """ADR 0033 §12 Q16: FUPool fires force-early-complete on squash."""

    def test_fu_pool_exposes_ic_squash_port(self):
        """FUPool must expose ic_squash CalleeIfcCL for force-early-complete.

        Without this port, FUPool cannot receive squash events from IEW
        and cannot fire force-early-complete for squashed in-flight FUs.
        """
        dut = make_fupool()
        assert hasattr(dut, "ic_squash"), (
            "FUPool must expose ic_squash CalleeIfcCL to receive squash "
            "events from IEW for force-early-complete on squash "
            "(ADR 0033 §12 Q16)"
        )

    def test_ic_squash_is_callable(self):
        """ic_squash must be callable with the (tid, seqnum, boundary_pos)
        signature of IEW's ic_squash convention (P7 adds the boundary's
        allocation position; the seqnum remains the diagnostic payload).
        """
        dut = make_fupool()
        dut.ic_squash(0, 42, boundary_pos=42)  # Should not raise

    def test_squash_mid_flight_fires_force_early_complete(self):
        """Squash event for in-flight FU fires fu_early_complete immediately.

        Issues a non-squashed IntAlu instruction at T=0, ticks once, then
        drives a squash event matching the instruction's (tid, seqnum).
        Expected: fu_early_complete fires in the same cycle as ic_squash
        (force-ack bypasses normal speculation timing).

        Note: IntAlu has op_lat=1, so the normal early-ack would fire at
        T=0+1-1=T=0 (same cycle as issue). To test force-ack meaningfully,
        we squash at T=1 AFTER the normal early-ack would have fired at T=0.
        The force-ack semantics: if the entry is still in-flight (not yet
        fu_real_completed), squash triggers an additional fu_early_complete.
        """
        dut = make_fupool()

        # Spy on fu_early_complete
        fired_acks = []
        dut.fu_early_complete.method = lambda *a, **k: fired_acks.append(a)

        # Issue a non-squashed IntAlu instruction with seqnum=42
        # P7: the in-flight squash check compares allocation positions; the
        # fixture convention is the identity mapping (alloc_no ≡ seqnum).
        resp = dut.getUnit_int(P.OpClass_IntAlu)
        req = FUOperandReq(
            valid=True,
            inst=make_add_instruction(),
            operands_data=[100, 200, 0, 0],
            op_class=P.OpClass_IntAlu,
            seqnum=42,
            alloc_no=42,
            dest_count=1,
            fu_idx=resp.fu_idx,
            squashed=False,
            inst_list_idx=5,
            uop_type=MemUopType.NONE,
            wbinfo=WBInfo(
                dest_phys_reg=[10],
                cluster_id=0,
                iq_local_id=7,
            ),
        )
        dut.fu_operand_int(req)

        # Tick once (T=0 → T=1). Normal early-ack fires at T=0 for IntAlu.
        dut.sim_tick()

        # Clear any acks that fired during normal speculation at T=0.
        fired_acks.clear()

        # Drive squash event for (tid=0, seqnum=42).
        # P7: the boundary's allocation position selects the squashed
        # in-flight bundle (force-match is alloc_no == boundary_pos).
        dut.ic_squash(0, 42, boundary_pos=42)

        # Tick to process squash (T=1 → T=2).
        dut.sim_tick()

        # Verify fu_early_complete fired for the squashed instruction.
        # Force-ack fires (cluster_id=0, iq_local_id=7).
        assert (
            len(fired_acks) > 0
        ), "Force-early-complete must fire on squash event for in-flight FU"
        assert (0, 7, 42) in fired_acks, (
            f"Force-early-complete must fire with (cluster_id=0, "
            f"iq_local_id=7, seqnum=42); got {fired_acks}"
        )

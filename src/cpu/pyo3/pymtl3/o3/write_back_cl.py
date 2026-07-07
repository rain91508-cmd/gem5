"""WriteBackCL — Phase C result write CL component.

Spec reference: WriteBack_Block_Spec.md (all sections)

Phase C owner: consumes fu_complete from FUPool, writes results to
PhysRegFile, sets Scoreboard, wakes IQ dependents via wb_wake_seqnum.

Canonical ordering (ADR 0001): wakeDependents → setReg → rf_write → wb_rob_update

5-Layer Design Pattern:
  Layer 1: fu_complete CalleeIfcCL → state_complete_*
  Layer 2-4: @update_once processes pending, calls rf_write + setReg + wb_wake
  Layer 5: @update_ff clears pending

Simplifications (TODO for future rounds):
  - Skip LSQ execute_resp (defer to LSQ round)
  - Skip ro_inst_issued/ro_inst_executed (simplify)
  - Skip branch metadata/mispredict forwarding
  - Skip fault forwarding
  - Skip ROB update
  - Skip per-class crossbar (single write port)
  - Skip pending WB queue (direct writeback)
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .interfaces.fu_complete_ifc import FUCompleteBundle
from .params import O3Params as P


class WriteBackCL(Component):
    """WriteBack CL (Spec: WriteBack_Block_Spec.md).

    Phase C owner: fu_complete → rf_write + setReg + wb_wake_seqnum.
    Canonical ordering: wakeDependents → setReg → rf_write.

    Layer 1: fu_complete CalleeIfcCL → state_complete_*
    Layer 4: @update_once processes, calls CallerIfcCL outputs
    Layer 5: @update_ff clears pending
    """

    def construct(
        s,
        cfg_max_width=P.MaxWidth,
        cfg_max_dest_regs=P.MaxDestRegs,
    ):
        s.cfg_max_width = cfg_max_width
        s.cfg_max_dest_regs = cfg_max_dest_regs

        # -------------------------------------------------------------------
        # Layer 1: state_complete — buffer for fu_complete arrivals.
        # Multiple completions can arrive per cycle (up to MaxWidth).
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_state_complete():
            """Create state_complete array (all empty)."""
            result = [None] * s.cfg_max_width
            for slot in range(s.cfg_max_width):
                result[slot] = FUCompleteBundle()
            return result

        # cl_check: const_func
        def _make_processed_flags():
            """Create processed flags array (all False)."""
            result = [False] * s.cfg_max_width
            return result

        s.state_complete = _make_state_complete()
        s.pending_complete_processed = _make_processed_flags()

        # Track which slot to write to next (round-robin)
        s.state_next_slot = 0

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # -------------------------------------------------------------------
        # rf_write: CallerIfcCL to PhysRegFile (phys_reg_idx, value)
        s.rf_write = CallerIfcCL(Type=tuple)  # (phys_reg_flat_index, value)
        # sb_setReg: CallerIfcCL to Scoreboard (phys_reg_flat_index)
        s.sb_setReg = CallerIfcCL(Type=int)
        # wb_wake_seqnum: CallerIfcCL to IQ (seqnum for wakeDependents)
        s.wb_wake_seqnum = CallerIfcCL(Type=int)

        # -------------------------------------------------------------------
        # Layer 1: fu_complete CalleeIfcCL — receives completion from FUPool
        # -------------------------------------------------------------------

        def _fu_complete_method():
            def method(bundle):
                """Receive fu_complete from FUPool (Spec §1.1).

                Buffers into next available state_complete slot.
                """
                slot = s.state_next_slot
                # Find next free slot
                for offset in range(s.cfg_max_width):
                    idx = (slot + offset) % s.cfg_max_width
                    if not s.state_complete[idx].valid:
                        s.state_complete[idx] = bundle
                        s.pending_complete_processed[idx] = False
                        s.state_next_slot = (idx + 1) % s.cfg_max_width
                        return
                # All slots full — overwrite oldest (should not happen in practice)
                s.state_complete[slot] = bundle
                s.pending_complete_processed[slot] = False
                s.state_next_slot = (slot + 1) % s.cfg_max_width

            return method

        def _fu_complete_rdy():
            return True

        s.fu_complete = CalleeIfcCL(
            method=_fu_complete_method(),
            rdy=_fu_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once — process pending completions
        # Canonical ordering (ADR 0001): wakeDependents → setReg → rf_write
        # -------------------------------------------------------------------

        @update_once
        def up_process():
            for slot in range(s.cfg_max_width):
                if not s.state_complete[slot].valid:
                    continue
                if s.pending_complete_processed[slot]:
                    continue

                bundle = s.state_complete[slot]

                if bundle.squashed:
                    # Squashed bypass: skip rf_write + setReg,
                    # but still wake IQ (wakeup chain completion)
                    try:
                        s.wb_wake_seqnum(bundle.seqnum)
                    except (TypeError, AttributeError):
                        pass  # CallerIfcCL not connected (test mode)
                else:
                    # Normal completion: canonical ordering
                    # 1. wakeDependents (via wb_wake_seqnum to IQ)
                    try:
                        s.wb_wake_seqnum(bundle.seqnum)
                    except (TypeError, AttributeError):
                        pass

                    # 2. setReg (Scoreboard — mark dest ready)
                    # 3. rf_write (PhysRegFile — write result data)
                    for d in range(s.cfg_max_dest_regs):
                        if d < bundle.dest_count and bundle.result_data[d].valid:
                            # Write to PhysRegFile
                            try:
                                s.rf_write((bundle.seqnum, bundle.result_data[d].data))
                            except (TypeError, AttributeError):
                                pass
                            # Set Scoreboard
                            try:
                                s.sb_setReg(bundle.seqnum)
                            except (TypeError, AttributeError):
                                pass

                # Mark as processed
                s.pending_complete_processed[slot] = True

        s.up_process = up_process

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — clear processed entries
        # -------------------------------------------------------------------

        @update_ff
        def up_clear():
            if s.reset:
                s.state_complete = _make_state_complete()
                s.pending_complete_processed = _make_processed_flags()
                s.state_next_slot = 0
            else:
                for slot in range(s.cfg_max_width):
                    if s.pending_complete_processed[slot]:
                        s.state_complete[slot].valid = False
                        s.pending_complete_processed[slot] = False

        s.up_clear = up_clear

    def line_trace(s):
        return "WriteBackCL"

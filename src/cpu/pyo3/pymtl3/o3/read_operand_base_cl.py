"""ReadOperandBaseCL — Base ReadOperand logic (2026-07-09, Round 8b).

Handles: receive fromIQ → read PhysRegFile → build operands + WBInfo →
handoff to FUPool via fu_operand CallerIfcCL.

Subclasses (ReadOperandIntCL, etc.) instantiate with cluster-specific params.
ReadOperandMemCL overrides handoff routing for STA/STD/LDA.
"""

import os, sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .interfaces.fu_operand_ifc import FUOperandReq
from .interfaces.fu_complete_ifc import WBInfo, FUCompleteBundle
from .params import O3Params as P


class ReadOperandBaseCL(Component):
    """Base ReadOperand: Phase A operand read + handoff.

    Subclasses should call construct() and then wire cluster-specific
    interfaces. The base class provides:
      - fromIQ CalleeIfcCL (receive IQIssueReq)
      - rf_read CallerIfcCL (read PhysRegFile)
      - fu_operand CallerIfcCL (handoff to FUPool)
      - ro_inst_issued CallerIfcCL (notify WriteBack)
      - direct_complete CallerIfcCL (short-circuit)
      - @update_once: process state_fromiq → rf_read → handoff
        (1-tick buffered: fromIQ → @update_ff → state_fromiq → @update_once)
    """

    def construct(
        s,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_max_threads=P.MaxThreads,
    ):
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_max_threads = cfg_max_threads

        # --- State ---
        # 1-tick buffered path: fromIQ() stores into _next_fromiq,
        # @update_ff commits to state_fromiq, @update_once reads state_fromiq.
        # This avoids the combinational IQ→ReadOperand timing path:
        # IQ fires iq_issue() in its @update_once, ReadOperand's fromIQ()
        # buffers it, and ReadOperand processes it in the NEXT tick.
        s.state_fromiq = None        # committed IQIssueReq (read by @update_once)
        s._next_fromiq = None        # pending from this tick's fromIQ() calls

        # --- CallerIfcCL outputs (wired by parent) ---
        s.rf_read = CallerIfcCL(Type=object)      # returns int value
        s.fu_operand = CallerIfcCL(Type=object)    # FUOperandReq
        s.ro_inst_issued = CallerIfcCL(Type=tuple) # (seqnum, tid) → WriteBack
        s.direct_complete = CallerIfcCL(Type=object)  # FUCompleteBundle → WriteBack
        # ADR 0011 (2026-07-15): csr_read — CSR value combinational read at
        # Execute time for CSRRW/CSRRS/CSRRC and other CSR instructions.
        # //= wired to CSRFileCL.read inside IEWCL.
        s.csr_read = CallerIfcCL(Type=int)

        # --- Layer 1: fromIQ CalleeIfcCL ---
        # Buffers the IQ issue request. Committed to state_fromiq by
        # @update_ff, processed by @update_once in the next tick.
        def _fromiq_method(req):
            s._next_fromiq = req

        def _fromiq_rdy():
            return s._next_fromiq is None and s.state_fromiq is None

        s.fromIQ = CalleeIfcCL(method=_fromiq_method, rdy=_fromiq_rdy)

        # --- Layer 1: ic_drain CalleeIfcCL (Spec §1.6, §3.1) ---
        # IEW Control broadcasts per-thread drain request. Drain is
        # persistent (set until released) - modeled via state_ic_drain
        # committed in @update_ff (1-cycle latency from call to effect).
        s.pending_ic_drain_valid = [False] * s.cfg_max_threads
        s.pending_ic_drain_flag = [False] * s.cfg_max_threads
        s.state_ic_drain = [False] * s.cfg_max_threads

        def _ic_drain_method():
            def method(tid, drain_flag):
                if 0 <= tid < s.cfg_max_threads:
                    s.pending_ic_drain_valid[tid] = True
                    s.pending_ic_drain_flag[tid] = bool(drain_flag)
            return method

        s.ic_drain = CalleeIfcCL(
            method=_ic_drain_method(), rdy=lambda: True,
        )

        # --- Routing hook (overridden by ReadOperandMemCL for STA/STD/LDA) ---
        def _route_handoff(req, wbinfo, operands):
            """Default: always route to fu_operand. Returns True.

            ReadOperandMemCL overrides this to route STD micro-ops to the
            LSQ via a G5 plain callable, returning False to suppress
            fu_operand.
            """
            return True

        s._route_handoff = _route_handoff

        # --- Layer 2-4: @update_once ---
        # Reads committed state_fromiq (set by @update_ff from previous
        # tick's fromIQ() calls). This is a 1-tick buffered path.
        @update_once
        def up_process():
            if s.state_fromiq is None:
                return
            req = s.state_fromiq
            inst = req.inst

            # Read source operands from PhysRegFile
            operands = []
            for s_idx in range(inst.numSrcRegs if inst else 0):
                val = s.rf_read(inst.phys_src_reg[s_idx])
                operands.append(val)

            # Build WBInfo from Instruction object (D1)
            wbinfo = WBInfo(
                dest_phys_reg=[
                    inst.phys_dest_reg[d].flat_index
                    for d in range(inst.numDestRegs if inst else 0)
                ],
            )
            # Populate CSR/flags fields from instruction object
            if inst:
                wbinfo.csr_num = getattr(inst, 'csr_num', 0)
                wbinfo.csr_write_valid = getattr(inst, 'csr_write_valid', False)
                wbinfo.flags = getattr(inst, 'flags', 0)
                # CSR instructions: decode csr_num and write_valid from
                # machInst if not already set on the instruction object.
                # CSRRW/CSRRS/CSRRC/CSRRWI/CSRRSI/CSRRCI have category='CSR'.
                if getattr(inst, 'category', '') == 'CSR' and not wbinfo.csr_num:
                    raw_mach = int(inst.machInst._value) if hasattr(inst.machInst, '_value') else int(inst.machInst)
                    wbinfo.csr_num = (raw_mach >> 20) & 0xFFF
                    wbinfo.csr_write_valid = True

            # Notify WriteBack
            s.ro_inst_issued(inst.seqnum, inst.tid)

            # direct_complete: short-circuit for NoNeedFU / pre-exec fault /
            # predicate-false (bypasses FUPool compute).
            # NOT for squashed instructions (those go through FUPool with
            # squashed=True per the lazy squash design).
            fu_idx = req.fu_idx
            fault = getattr(inst, 'fault', None) if inst else None
            predicate = (
                inst.readPredicate()
                if inst and hasattr(inst, 'readPredicate')
                else True
            )

            if fu_idx == P.NoNeedFU or (fault is not None) or (not predicate):
                # Short-circuit: fire direct_complete instead of fu_operand
                bundle = FUCompleteBundle(
                    valid=True,
                    seqnum=inst.seqnum if inst else 0,
                    tid=inst.tid if inst else 0,
                    dest_count=inst.numDestRegs if inst else 0,
                    wbinfo=wbinfo,
                    fault_detect=(fault is not None),
                    fault_type=fault if fault is not None else 0,
                )
                s.direct_complete(bundle)
                s.state_fromiq = None
                return

            # Handoff: ask routing hook whether to send to fu_operand.
            # ReadOperandMemCL overrides _route_handoff to intercept STD
            # and route to LSQ execute_store_data instead.
            if s._route_handoff(req, wbinfo, operands):
                fu_req = FUOperandReq(
                    valid=True,
                    inst=inst,
                    operands_data=operands,
                    op_class=inst.op_class if inst else "No_OpClass",
                    seqnum=inst.seqnum if inst else 0,
                    dest_count=inst.numDestRegs if inst else 0,
                    fu_idx=req.fu_idx,
                    squashed=req.squashed,
                    inst_list_idx=0,  # ADR 0028: eliminated, placeholder
                    uop_type=req.uop_type,      # ADR 0030
                    lq_idx=req.lq_idx,           # ADR 0030
                    sq_idx=req.sq_idx,           # ADR 0030
                    wbinfo=wbinfo,
                )
                s.fu_operand(fu_req)

            s.state_fromiq = None

        s.up_process = up_process

        # --- Constraints ---
        # fromIQ stores _next_fromiq (pending buffer). up_process reads
        # state_fromiq (committed by @update_ff). No constraint needed
        # between them — they operate on different variables in different
        # phases (@update_ff commits _next_fromiq → state_fromiq before
        # @update_once runs).
        # No constraint needed: fromIQ and up_process operate on different
        # variables in different phases.

        # --- Layer 5: @update_ff - commit pending fromIQ -> state ---
        @update_ff
        def up_commit():
            if s.reset:
                s.state_fromiq = None
                s._next_fromiq = None
                s.pending_ic_drain_valid = [False] * s.cfg_max_threads
                s.pending_ic_drain_flag = [False] * s.cfg_max_threads
                s.state_ic_drain = [False] * s.cfg_max_threads
            else:
                s.state_fromiq = s._next_fromiq
                s._next_fromiq = None
                # Commit ic_drain -> state_ic_drain
                for tid in range(s.cfg_max_threads):
                    if s.pending_ic_drain_valid[tid]:
                        s.state_ic_drain[tid] = s.pending_ic_drain_flag[tid]
                        s.pending_ic_drain_valid[tid] = False

        s.up_commit = up_commit

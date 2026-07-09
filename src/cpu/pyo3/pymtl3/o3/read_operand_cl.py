"""ReadOperandCL — Phase A operand read CL component.

Spec reference: ReadOperand_Block_Spec.md (all sections)

Phase A owner: reads source operands from PhysRegFile and hands off to
FUPool (Phase B) / LSQ (Phase B2). Branches on cfg_rf_read_latency:
  0 = combinational (handoff same tick as fromIQ)
  1 = registered read via operand_buf staging latch (handoff +1 tick)

5-Layer Design Pattern:
  Layer 1: fromIQ CalleeIfcCL method → pending_fromIQ_*
  Layer 2-4: @update_once reads pending_*, calls phys_reg_file.read_reg(),
             packages FUOperandReq, calls fu_operand_<cluster> + ro_inst_issued
  Layer 5: @update_ff clears pending_* after processing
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

from .interfaces.fu_operand_ifc import FUOperandReq
from .interfaces.fu_complete_ifc import WBInfo, FUCompleteBundle
from .params import O3Params as P


class ReadOperandCL(Component):
    """ReadOperand CL (Spec: ReadOperand_Block_Spec.md).

    Phase A owner: fromIQ → PhysRegFile read → fu_operand/ro_inst_issued.
    Branches on cfg_rf_read_latency: 0 = combinational (default), 1 = 2-stage
    pipeline with operand_buf latch (handoff delayed +1 tick).

    Layer 1: fromIQ CalleeIfcCL → pending_fromIQ_*
    Layer 4: @update_once processes pending, calls phys_reg_file + fu_operand
    Layer 5: @update_ff clears pending (lat=0) or commits operand_buf (lat=1)
    """

    def construct(
        s,
        cfg_max_width=P.MaxWidth,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_max_threads=P.MaxThreads,
        cfg_rf_read_latency=P.RF_READ_LATENCY,
    ):
        # -------------------------------------------------------------------
        # Configuration
        # -------------------------------------------------------------------
        s.cfg_max_width = cfg_max_width
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_max_threads = cfg_max_threads
        s.cfg_rf_read_latency = cfg_rf_read_latency

        # -------------------------------------------------------------------
        # Layer 1: pending_fromIQ — per-slot buffer for issued instructions.
        # Set by fromIQ CalleeIfcCL, consumed by @update_once.
        # Each slot holds: valid, inst, fu_idx, squashed, inst_list_idx.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_pending_fromiq():
            """Create pending_fromIQ array (all empty).

            R_FV12: const_func — pure (no comprehension).
            """
            result = [None] * s.cfg_max_width
            for slot in range(s.cfg_max_width):
                result[slot] = {
                    "valid": False,
                    "inst": None,
                    "fu_idx": 0,
                    "squashed": False,
                    "inst_list_idx": 0,
                    "processed": False,
                }
            return result

        s.pending_fromIQ = _make_pending_fromiq()

        # -------------------------------------------------------------------
        # CallerIfcCL outputs: fu_operand per cluster, ro_inst_issued
        # -------------------------------------------------------------------
        s.fu_operand_int = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_float = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_branch = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_vector = CallerIfcCL(Type=FUOperandReq)
        s.fu_operand_mem = CallerIfcCL(Type=FUOperandReq)
        # ADR 0025: ro_inst_issued carries (seqnum, tid) for in-flight counter
        # increment on WriteBack side. Two positional args.
        s.ro_inst_issued = CallerIfcCL(Type=None)
        # ADR 0025: direct_complete — short-circuit path for pre-exec fault or
        # predicate-false instructions that skip FUPool and go straight to
        # WriteBack. Carries a FUCompleteBundle.
        s.direct_complete = CallerIfcCL(Type=FUCompleteBundle)
        # Spec §1.4: lsq_execute_req — Phase B2 entry point for memory ops
        # (IsLoad/IsStore/IsAtomic/IsStoreConditional). ReadOperand drives
        # this instead of fu_operand_mem for memory instructions.
        s.lsq_execute_req = CallerIfcCL(Type=FUOperandReq)
        # Spec §1.7: csr_read — CSR value read for CSR/VSETVL/SYSTEM_PRIV
        # categories. Returns CSR value (combinational, Execute cycle).
        s.csr_read = CallerIfcCL(Type=int)

        # PhysRegFile read interface (CalleeIfcCL on PhysRegFile side)
        # ReadOperand calls phys_reg_file.read_reg(phys_reg_id) via this
        s.rf_read = CallerIfcCL(Type=int)

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (Spec §1.6, ADR 0007)
        # IEW Control broadcasts squash boundary per thread. ReadOperand
        # invalidates in-flight pending_fromIQ entries younger than boundary.
        # Buffers to pending_ic_squash_* (consumed by up_process).
        # -------------------------------------------------------------------
        s.pending_ic_squash_valid = [False] * s.cfg_max_threads
        s.pending_ic_squash_boundary = [0] * s.cfg_max_threads

        def _ic_squash_method():
            def method(tid, boundary_seqnum):
                """Receive ic_squash from IEW Control (Spec §1.6).

                Buffers the squash boundary for thread tid. up_process
                will skip pending_fromIQ entries with seqnum > boundary.
                """
                if 0 <= tid < s.cfg_max_threads:
                    s.pending_ic_squash_valid[tid] = True
                    s.pending_ic_squash_boundary[tid] = boundary_seqnum

            return method

        def _ic_squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_ic_squash_method(),
            rdy=_ic_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_drain CalleeIfcCL (Spec §1.6, §3.1)
        # IEW Control broadcasts per-thread drain request. When asserted,
        # ReadOperand stops driving Phase A from fromIQ[] for that thread
        # (held entries stay in pending_fromIQ, not marked processed).
        # Drain is persistent (set until released) — modeled via state_ic_drain
        # committed in @update_ff (1-cycle latency from call to effect).
        # -------------------------------------------------------------------
        s.pending_ic_drain_valid = [False] * s.cfg_max_threads
        s.pending_ic_drain_flag = [False] * s.cfg_max_threads
        s.state_ic_drain = [False] * s.cfg_max_threads

        def _ic_drain_method():
            def method(tid, drain_flag):
                """Receive ic_drain from IEW Control (Spec §1.6).

                Buffers the drain request for thread tid. up_clear @update_ff
                commits it to state_ic_drain[tid] (persistent until released).
                up_process reads state_ic_drain[tid] and skips the slot if True.
                """
                if 0 <= tid < s.cfg_max_threads:
                    s.pending_ic_drain_valid[tid] = True
                    s.pending_ic_drain_flag[tid] = bool(drain_flag)

            return method

        def _ic_drain_rdy():
            return True

        s.ic_drain = CalleeIfcCL(
            method=_ic_drain_method(),
            rdy=_ic_drain_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fromIQ CalleeIfcCL — receives issued instruction bundle
        # -------------------------------------------------------------------

        def _fromIQ_method(slot_idx):
            def method(inst, fu_idx, squashed, inst_list_idx):
                """Receive issued instruction from IQ (Spec §1.1).

                Buffers into pending_fromIQ[slot]. Does not touch state_*.
                """
                entry = s.pending_fromIQ[slot_idx]
                entry["valid"] = True
                entry["inst"] = inst
                entry["fu_idx"] = fu_idx
                entry["squashed"] = squashed
                entry["inst_list_idx"] = inst_list_idx
                entry["processed"] = False

            return method

        def _fromIQ_rdy():
            return True

        # Create per-slot fromIQ CalleeIfcCL methods
        for slot in range(cfg_max_width):
            setattr(
                s,
                f"fromIQ_{slot}",
                CalleeIfcCL(
                    method=_fromIQ_method(slot),
                    rdy=_fromIQ_rdy,
                ),
            )

        # -------------------------------------------------------------------
        # Shared handoff helper — performs NoNeedFU/fault/predicate/routing
        # handoff for one entry. Used by both RF_READ_LATENCY=0 (up_process
        # reads pending_fromIQ) and RF_READ_LATENCY=1 (up_process reads
        # state_operand_buf). Does NOT check ic_squash or ic_drain (caller's
        # responsibility). Marks entry["processed"] = True on completion.
        # -------------------------------------------------------------------
        def _do_handoff(entry):
            inst = entry["inst"]
            if inst is None:
                entry["processed"] = True
                return

            seqnum = (
                getattr(inst, "seqNum", 0)
                if hasattr(inst, "seqNum")
                else getattr(inst, "seqnum", 0)
            )
            tid = getattr(inst, "tid", 0)
            dest_count = getattr(inst, "numDestRegs", 0)

            # Spec §3.7: NoNeedFU short-circuit — checked BEFORE fault
            # (§3.2) and predicate (§3.3) per §3.4 ordering.
            if entry["fu_idx"] == P.NoNeedFU:
                wbinfo = WBInfo()
                for d in range(dest_count):
                    if hasattr(inst, "phys_dest_reg"):
                        lst = inst.phys_dest_reg
                        if d < len(lst):
                            wbinfo.dest_phys_reg[d] = lst[d].flat_index if hasattr(lst[d], "flat_index") else lst[d]
                    elif hasattr(inst, "get_dest_phys_reg"):
                        wbinfo.dest_phys_reg[d] = inst.get_dest_phys_reg(d)
                    elif hasattr(inst, "dest_phys_reg"):
                        lst = inst.dest_phys_reg
                        if d < len(lst):
                            wbinfo.dest_phys_reg[d] = lst[d]
                wbinfo.flags = getattr(inst, "flags", 0)
                wbinfo.csr_num = getattr(inst, "csr_num", 0)
                wbinfo.csr_write_valid = getattr(inst, "csr_write_valid", False)
                bundle = FUCompleteBundle(
                    valid=True, seqnum=seqnum, tid=tid,
                    dest_count=dest_count, wbinfo=wbinfo,
                )
                s.direct_complete(bundle)
                s.ro_inst_issued(seqnum, tid)
                entry["processed"] = True
                return

            # D1: Read source operands via PhysRegFile
            # phys_src_reg[] is on the Instruction object (set by Rename at dispatch)
            operands_data = [0] * s.cfg_max_src_regs
            num_src_regs = getattr(inst, "numSrcRegs", 0)
            for src_idx in range(s.cfg_max_src_regs):
                if src_idx >= num_src_regs:
                    break
                phys_reg = inst.phys_src_reg[src_idx]
                operands_data[src_idx] = s.rf_read(phys_reg)

            op_class = getattr(inst, "opClass", "No_OpClass")

            # ADR 0025: extract WBInfo at dispatch time
            # D1: read phys_dest_reg[] from Instruction object (set by Rename)
            wbinfo = WBInfo()
            for d in range(dest_count):
                if hasattr(inst, "phys_dest_reg"):
                    lst = inst.phys_dest_reg
                    if d < len(lst):
                        wbinfo.dest_phys_reg[d] = lst[d].flat_index if hasattr(lst[d], "flat_index") else lst[d]
                elif hasattr(inst, "get_dest_phys_reg"):
                    wbinfo.dest_phys_reg[d] = inst.get_dest_phys_reg(d)
                elif hasattr(inst, "dest_phys_reg"):
                    lst = inst.dest_phys_reg
                    if d < len(lst):
                        wbinfo.dest_phys_reg[d] = lst[d]
            wbinfo.flags = getattr(inst, "flags", 0)
            wbinfo.csr_num = getattr(inst, "csr_num", 0)
            wbinfo.csr_write_valid = getattr(inst, "csr_write_valid", False)

            fault = getattr(inst, "fault", None)
            is_memref = (
                inst.isMemRef() if hasattr(inst, "isMemRef") else False
            )
            predicate = (
                inst.readPredicate()
                if hasattr(inst, "readPredicate")
                else True
            )

            # Spec §3.2: pre-exec fault short-circuit (non-memory only)
            if fault is not None and not is_memref:
                bundle = FUCompleteBundle(
                    valid=True, seqnum=seqnum, tid=tid,
                    dest_count=dest_count, wbinfo=wbinfo,
                    fault_detect=True, fault_type=fault,
                )
                s.direct_complete(bundle)
                s.ro_inst_issued(seqnum, tid)
                entry["processed"] = True
                return

            # Spec §3.3: predicate-false short-circuit
            if not predicate:
                bundle = FUCompleteBundle(
                    valid=True, seqnum=seqnum, tid=tid,
                    dest_count=dest_count, wbinfo=wbinfo,
                )
                s.direct_complete(bundle)
                s.ro_inst_issued(seqnum, tid)
                entry["processed"] = True
                return

            # Cluster routing + handoff
            cluster = P.get_cluster_for_opclass(op_class)
            req = FUOperandReq(
                valid=True, inst=inst, operands_data=operands_data,
                op_class=op_class, seqnum=seqnum, dest_count=dest_count,
                fu_idx=entry["fu_idx"], squashed=entry["squashed"],
                inst_list_idx=entry["inst_list_idx"], wbinfo=wbinfo,
            )
            if cluster == P.Cluster_Mem:
                s.lsq_execute_req(req)
            elif cluster == P.Cluster_Int:
                s.fu_operand_int(req)
            elif cluster == P.Cluster_Float:
                s.fu_operand_float(req)
            elif cluster == P.Cluster_Branch:
                s.fu_operand_branch(req)
            elif cluster == P.Cluster_Vector:
                s.fu_operand_vector(req)

            s.ro_inst_issued(seqnum, tid)
            entry["processed"] = True

        # -------------------------------------------------------------------
        # Branch on RF_READ_LATENCY: 0 = combinational; 1 = registered read
        # with operand_buf staging latch (Spec §2.2, §4.2).
        # -------------------------------------------------------------------
        if s.cfg_rf_read_latency == 0:
            # RF_READ_LATENCY=0: combinational path (handoff same tick as fromIQ)
            @update_once
            def up_process():
                for slot in range(s.cfg_max_width):
                    entry = s.pending_fromIQ[slot]
                    if not entry["valid"] or entry["processed"]:
                        continue

                    inst = entry["inst"]
                    if inst is None:
                        entry["processed"] = True
                        continue

                    seqnum = (
                        getattr(inst, "seqNum", 0)
                        if hasattr(inst, "seqNum")
                        else getattr(inst, "seqnum", 0)
                    )
                    tid = getattr(inst, "tid", 0)

                    # Spec §1.6/§3.6: ic_squash check
                    if (
                        0 <= tid < s.cfg_max_threads
                        and s.pending_ic_squash_valid[tid]
                        and seqnum > s.pending_ic_squash_boundary[tid]
                    ):
                        entry["processed"] = True
                        continue

                    # Spec §1.6/§3.1: ic_drain check (hold in pending_fromIQ)
                    if (
                        0 <= tid < s.cfg_max_threads
                        and s.state_ic_drain[tid]
                    ):
                        continue

                    _do_handoff(entry)

                # Layer 4 clears pending_ic_squash_* (last consumer)
                for tid in range(s.cfg_max_threads):
                    s.pending_ic_squash_valid[tid] = False

            s.up_process = up_process

            _constraints = []
            for slot in range(cfg_max_width):
                ifc = getattr(s, f"fromIQ_{slot}")
                _constraints.append(M(ifc) < U(up_process))
                _constraints.append(M(ifc.rdy) < U(up_process))
            _constraints.append(M(s.ic_squash) < U(up_process))
            _constraints.append(M(s.ic_squash.rdy) < U(up_process))
            s.add_constraints(*_constraints)

            @update_ff
            def up_clear():
                if s.reset:
                    s.pending_fromIQ = _make_pending_fromiq()
                    for tid in range(s.cfg_max_threads):
                        s.pending_ic_squash_valid[tid] = False
                        s.pending_ic_squash_boundary[tid] = 0
                        s.pending_ic_drain_valid[tid] = False
                        s.pending_ic_drain_flag[tid] = False
                        s.state_ic_drain[tid] = False
                else:
                    for slot in range(s.cfg_max_width):
                        if s.pending_fromIQ[slot]["processed"]:
                            s.pending_fromIQ[slot]["valid"] = False
                            s.pending_fromIQ[slot]["processed"] = False
                            s.pending_fromIQ[slot]["inst"] = None
                    for tid in range(s.cfg_max_threads):
                        if s.pending_ic_drain_valid[tid]:
                            s.state_ic_drain[tid] = s.pending_ic_drain_flag[tid]
                            s.pending_ic_drain_valid[tid] = False

            s.up_clear = up_clear

        else:
            # RF_READ_LATENCY=1: 2-stage pipeline with operand_buf latch
            # (Spec §2.2, §4.2). Handoff delayed 1 cycle vs RF_READ_LATENCY=0.
            #
            # Stage 1 (up_latch @update_once): pending_fromIQ → next_operand_buf
            # Stage 2 (up_commit @update_ff): next_operand_buf → state_operand_buf
            # Stage 3 (up_process @update_once): state_operand_buf → handoff

            def _make_operand_buf():
                result = [None] * s.cfg_max_width
                for slot in range(s.cfg_max_width):
                    result[slot] = {
                        "valid": False,
                        "inst": None,
                        "fu_idx": 0,
                        "squashed": False,
                        "inst_list_idx": 0,
                        "processed": False,
                    }
                return result

            s.next_operand_buf = _make_operand_buf()
            s.state_operand_buf = _make_operand_buf()
            s.state_operand_buf_valid = [False] * s.cfg_max_width

            @update_once
            def up_latch():
                """Stage 1: Latch pending_fromIQ → next_operand_buf.
                Checks ic_drain (hold in pending_fromIQ if drained).
                Does NOT check ic_squash (up_process does that at handoff).
                """
                for slot in range(s.cfg_max_width):
                    entry = s.pending_fromIQ[slot]
                    if not entry["valid"] or entry["processed"]:
                        continue

                    inst = entry["inst"]
                    if inst is None:
                        entry["processed"] = True
                        continue

                    tid = getattr(inst, "tid", 0)

                    # Spec §1.6/§3.1: ic_drain check (hold in pending_fromIQ)
                    if (
                        0 <= tid < s.cfg_max_threads
                        and s.state_ic_drain[tid]
                    ):
                        continue

                    # Latch into next_operand_buf
                    nb = s.next_operand_buf[slot]
                    nb["valid"] = True
                    nb["inst"] = inst
                    nb["fu_idx"] = entry["fu_idx"]
                    nb["squashed"] = entry["squashed"]
                    nb["inst_list_idx"] = entry["inst_list_idx"]
                    nb["processed"] = False
                    entry["processed"] = True

            s.up_latch = up_latch

            @update_once
            def up_process():
                """Stage 3: Handoff from state_operand_buf.
                Checks ic_squash (gate handoff for squashed seqnums).
                Calls _do_handoff for NoNeedFU/fault/predicate/routing.
                """
                for slot in range(s.cfg_max_width):
                    if not s.state_operand_buf_valid[slot]:
                        continue
                    buf = s.state_operand_buf[slot]
                    if buf["processed"]:
                        continue

                    inst = buf["inst"]
                    if inst is None:
                        buf["processed"] = True
                        continue

                    seqnum = (
                        getattr(inst, "seqNum", 0)
                        if hasattr(inst, "seqNum")
                        else getattr(inst, "seqnum", 0)
                    )
                    tid = getattr(inst, "tid", 0)

                    # Spec §1.6/§3.6: ic_squash check at handoff stage
                    if (
                        0 <= tid < s.cfg_max_threads
                        and s.pending_ic_squash_valid[tid]
                        and seqnum > s.pending_ic_squash_boundary[tid]
                    ):
                        buf["processed"] = True
                        continue

                    _do_handoff(buf)

                # Layer 4 clears pending_ic_squash_* (last consumer)
                for tid in range(s.cfg_max_threads):
                    s.pending_ic_squash_valid[tid] = False

            s.up_process = up_process

            _constraints = []
            for slot in range(cfg_max_width):
                ifc = getattr(s, f"fromIQ_{slot}")
                _constraints.append(M(ifc) < U(up_latch))
                _constraints.append(M(ifc.rdy) < U(up_latch))
            _constraints.append(M(s.ic_squash) < U(up_process))
            _constraints.append(M(s.ic_squash.rdy) < U(up_process))
            s.add_constraints(*_constraints)

            @update_ff
            def up_commit():
                """Stage 2 (@update_ff): commit next_operand_buf →
                state_operand_buf; clear processed pending_fromIQ and
                state_operand_buf entries; commit ic_drain state.
                """
                if s.reset:
                    s.pending_fromIQ = _make_pending_fromiq()
                    s.next_operand_buf = _make_operand_buf()
                    s.state_operand_buf = _make_operand_buf()
                    s.state_operand_buf_valid = [False] * s.cfg_max_width
                    for tid in range(s.cfg_max_threads):
                        s.pending_ic_squash_valid[tid] = False
                        s.pending_ic_squash_boundary[tid] = 0
                        s.pending_ic_drain_valid[tid] = False
                        s.pending_ic_drain_flag[tid] = False
                        s.state_ic_drain[tid] = False
                else:
                    # Commit next_operand_buf → state_operand_buf
                    for slot in range(s.cfg_max_width):
                        nb = s.next_operand_buf[slot]
                        if nb["valid"]:
                            sb = s.state_operand_buf[slot]
                            sb["valid"] = True
                            sb["inst"] = nb["inst"]
                            sb["fu_idx"] = nb["fu_idx"]
                            sb["squashed"] = nb["squashed"]
                            sb["inst_list_idx"] = nb["inst_list_idx"]
                            sb["processed"] = False
                            s.state_operand_buf_valid[slot] = True
                            # Clear next_operand_buf slot
                            nb["valid"] = False
                            nb["inst"] = None

                    # Clear processed pending_fromIQ entries
                    for slot in range(s.cfg_max_width):
                        if s.pending_fromIQ[slot]["processed"]:
                            s.pending_fromIQ[slot]["valid"] = False
                            s.pending_fromIQ[slot]["processed"] = False
                            s.pending_fromIQ[slot]["inst"] = None

                    # Clear processed state_operand_buf entries
                    for slot in range(s.cfg_max_width):
                        if s.state_operand_buf[slot]["processed"]:
                            s.state_operand_buf[slot]["valid"] = False
                            s.state_operand_buf[slot]["processed"] = False
                            s.state_operand_buf[slot]["inst"] = None
                            s.state_operand_buf_valid[slot] = False

                    # Commit ic_drain → state_ic_drain
                    for tid in range(s.cfg_max_threads):
                        if s.pending_ic_drain_valid[tid]:
                            s.state_ic_drain[tid] = s.pending_ic_drain_flag[tid]
                            s.pending_ic_drain_valid[tid] = False

            s.up_commit = up_commit

    # ------------------------------------------------------------------
    # line_trace
    # ------------------------------------------------------------------
    def line_trace(s):
        return "ReadOperandCL"

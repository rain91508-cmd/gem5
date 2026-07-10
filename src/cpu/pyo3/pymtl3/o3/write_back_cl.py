"""WriteBackCL — Phase C result write CL component.

Spec reference: WriteBack_Block_Spec.md (all sections)
ADR 0025: No-CAM in-flight tracking (counter + squash boundary).

Phase C owner: consumes fu_complete from FUPool, writes results to
PhysRegFile, sets Scoreboard, wakes IQ dependents via wb_wake_seqnum.

Canonical ordering (ADR 0001): wakeDependents → setReg → rf_write → wb_rob_update

5-Layer Design Pattern:
  Layer 1: CalleeIfcCL methods (fu_complete, ro_inst_issued, ic_squash) → pending_*
  Layer 2-4: @update_once processes pending, calls rf_write + setReg + wb_wake
  Layer 5: @update_ff commits state_* (counter, boundary), clears processed slots

ADR 0025 — No-CAM in-flight tracking:
  - state_in_flight_count[tid]: per-thread counter (increment on ro_inst_issued,
    decrement on every completion). Drain = counter==0 && queue empty.
  - state_squash_boundary[tid]: per-thread register, updated on ic_squash.
    At completion, seqnum > boundary → squashed (skip rf_write, still wake IQ).
  - ro_inst_issued carries {seqnum, tid} only — for counter increment.
  - No CAM, no per-instruction state. WBInfo bundle carries dest_phys_reg etc.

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

from .interfaces.fu_complete_ifc import FUCompleteBundle, LSQExecuteRespBundle
from .params import O3Params as P


class WriteBackCL(Component):
    """WriteBack CL (Spec: WriteBack_Block_Spec.md, ADR 0025: No-CAM).

    Phase C owner: fu_complete → rf_write + setReg + wb_wake_seqnum.
    Canonical ordering: wakeDependents → setReg → rf_write.

    Layer 1: CalleeIfcCL methods → pending_*
    Layer 4: @update_once processes, calls CallerIfcCL outputs
    Layer 5: @update_ff commits state_*, clears processed slots
    """

    # ADR 0010: per-class WritePorts derivation (indexed by class enum).
    # Class enum: 0=Int, 1=Float, 2=Vec, 3=VecElem, 4=VecPred, 5=Mat, 6=CC.
    _WRITE_PORTS_PER_CLASS = [
        P.WritePorts_Int,
        P.WritePorts_Float,
        P.WritePorts_Vec,
        P.WritePorts_VecElem,
        P.WritePorts_VecPred,
        P.WritePorts_Mat,
        P.WritePorts_CC,
    ]
    _FLAT_INDEX_BASES = [
        P.FlatIndexBase_Int,       # 0
        P.FlatIndexBase_Float,     # 256
        P.FlatIndexBase_Vec,       # 512
        P.FlatIndexBase_VecElem,   # 768
        P.FlatIndexBase_VecPred,   # 800
        P.FlatIndexBase_Mat,       # 832
        P.FlatIndexBase_CC,        # 834
    ]
    _NUM_REG_CLASSES = 7  # Int..CC (Misc excluded — never written via rf_write)

    def construct(
        s,
        cfg_max_width=P.MaxWidth,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_max_threads=P.MaxThreads,
        cfg_writeback_width=P.WritebackWidth,
        cfg_write_ports_per_class=None,
    ):
        s.cfg_max_width = cfg_max_width
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_max_threads = cfg_max_threads
        s.cfg_writeback_width = cfg_writeback_width
        if cfg_write_ports_per_class is None:
            cfg_write_ports_per_class = list(WriteBackCL._WRITE_PORTS_PER_CLASS)
        s.cfg_write_ports_per_class = list(cfg_write_ports_per_class)
        s.cfg_flat_index_bases = list(WriteBackCL._FLAT_INDEX_BASES)
        s.cfg_num_reg_classes = WriteBackCL._NUM_REG_CLASSES

        # -------------------------------------------------------------------
        # Layer 1: completion buffer — WB-NEW-1 fix.
        # Renamed from state_completion_buf/state_next_slot to
        # pending_completion_buf/pending_next_slot: these are pending
        # buffers written by Layer 1 CalleeIfcCL methods (fu_complete,
        # lsq_execute_resp, direct_complete), read by @update_once
        # (up_process), and cleared by @update_ff (up_clear).
        # Per 5-layer pattern, state_* must only be written by @update_ff;
        # pending_* is written by Layer 1 and consumed/cleared by Layer 4/5.
        # -------------------------------------------------------------------

        def _make_completion_buf():
            result = [None] * s.cfg_max_width
            for slot in range(s.cfg_max_width):
                result[slot] = FUCompleteBundle()
            return result

        def _make_processed_flags():
            return [False] * s.cfg_max_width

        s.pending_completion_buf = _make_completion_buf()
        s.pending_complete_processed = _make_processed_flags()
        s.pending_next_slot = 0

        # -------------------------------------------------------------------
        # ADR 0025: In-flight counter + squash boundary (state_*).
        # -------------------------------------------------------------------
        s.state_in_flight_count = [0] * s.cfg_max_threads
        s.state_squash_boundary = [0] * s.cfg_max_threads

        # Pending deltas (written by Layer 1, consumed by Layer 5).
        s.pending_issued = [0] * s.cfg_max_threads
        s.pending_complete = [0] * s.cfg_max_threads
        s.pending_squash_boundary = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # ADR 0010: rf_write is per-class, per-port. rf_write[cls][w] is a
        # CallerIfcCL taking (phys_reg, value) as individual params.
        # Classes with WritePorts=0 (CC for RISC-V) have an empty list.
        #
        # WB-NEW-2-13: all CallerIfcCL outputs pass individual parameters,
        # NOT wrapped tuples/dicts (hard constraint: "Method arguments must
        # be passed as individual parameters, not wrapped in tuples").
        # -------------------------------------------------------------------
        s.rf_write = [
            [CallerIfcCL() for _ in range(s.cfg_write_ports_per_class[cls])]
            for cls in range(s.cfg_num_reg_classes)
        ]
        s.sb_setReg = CallerIfcCL()              # phys_reg
        s.wb_wake_destreg = CallerIfcCL()        # ADR 0028: (dest_regs, decr_wb_outstanding)
        s.wb_csr_write = CallerIfcCL()           # WB-G4: (csr_num, data)
        s.wb_mispredict = CallerIfcCL()          # (seqnum, tid, actual_target, branch_taken)
        s.wb_fault = CallerIfcCL()               # (seqnum, tid, fault_type)
        s.wb_rob_update = CallerIfcCL()          # (seqnum, tid, dest_phys_reg, fault, set_completed, branch_taken, branch_mispredict, actual_target, eff_addr)

        # -------------------------------------------------------------------
        # Layer 1: fu_complete CalleeIfcCL — receives completion from FUPool
        # -------------------------------------------------------------------
        def _fu_complete_method():
            def method(bundle):
                slot = s.pending_next_slot
                for offset in range(s.cfg_max_width):
                    idx = (slot + offset) % s.cfg_max_width
                    if not s.pending_completion_buf[idx].valid:
                        s.pending_completion_buf[idx] = bundle
                        s.pending_complete_processed[idx] = False
                        s.pending_next_slot = (idx + 1) % s.cfg_max_width
                        # ADR 0025: track completion for counter decrement
                        s.pending_complete[bundle.tid] += 1
                        return
                # All slots full — overwrite oldest
                s.pending_completion_buf[slot] = bundle
                s.pending_complete_processed[slot] = False
                s.pending_next_slot = (slot + 1) % s.cfg_max_width
                s.pending_complete[bundle.tid] += 1
            return method

        def _fu_complete_rdy():
            return True

        s.fu_complete = CalleeIfcCL(
            method=_fu_complete_method(),
            rdy=_fu_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ro_inst_issued per-cluster CalleeIfcCLs (G3 fix: 5 ports)
        # Each does the same counter increment. Named <cluster> to match
        # ReadOperand per-cluster wiring in IEWCL.
        # -------------------------------------------------------------------
        def _make_ro_issued_method():
            def method(seqnum, tid):
                s.pending_issued[tid] += 1
            return method

        for cluster in ["int", "float", "branch", "vector", "mem"]:
            setattr(s, f"ro_inst_issued_{cluster}",
                    CalleeIfcCL(method=_make_ro_issued_method(), rdy=lambda: True))

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (ADR 0025)
        # Updates state_squash_boundary[tid] for pop-time squash detection.
        # -------------------------------------------------------------------
        def _ic_squash_method():
            def method(tid, seqnum):
                s.pending_squash_boundary[tid] = seqnum
            return method

        def _ic_squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_ic_squash_method(),
            rdy=_ic_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: lsq_execute_resp CalleeIfcCL (Spec §1.2, ADR 0007/0025)
        # Receives LSQ completions (loads/stores/AMOs/SCs), converts to
        # FUCompleteBundle format, stores in pending_completion_buf buffer.
        # -------------------------------------------------------------------
        def _lsq_execute_resp_method():
            def method(bundle):
                fu_bundle = bundle.to_fu_complete_bundle()
                slot = s.pending_next_slot
                for offset in range(s.cfg_max_width):
                    idx = (slot + offset) % s.cfg_max_width
                    if not s.pending_completion_buf[idx].valid:
                        s.pending_completion_buf[idx] = fu_bundle
                        s.pending_complete_processed[idx] = False
                        s.pending_next_slot = (idx + 1) % s.cfg_max_width
                        s.pending_complete[fu_bundle.tid] += 1
                        return
                # All slots full — overwrite oldest
                s.pending_completion_buf[slot] = fu_bundle
                s.pending_complete_processed[slot] = False
                s.pending_next_slot = (slot + 1) % s.cfg_max_width
                s.pending_complete[fu_bundle.tid] += 1
            return method

        def _lsq_execute_resp_rdy():
            # WB-G2: backpressure LSQ when completion buffer is full.
            # IQ wbOutstanding counter gates FUPool, but IQ can't predict
            # LSQ completion bursts. Count valid slots to determine rdy.
            used = sum(1 for i in range(s.cfg_max_width)
                       if s.pending_completion_buf[i].valid)
            return used < s.cfg_max_width

        s.lsq_execute_resp = CalleeIfcCL(
            method=_lsq_execute_resp_method(),
            rdy=_lsq_execute_resp_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: direct_complete CalleeIfcCL (ADR 0025, WB-G1)
        # Receives short-circuit completions (pre-exec faults, predicate-false)
        # directly from ReadOperand. Bundle is already FUCompleteBundle format.
        # -------------------------------------------------------------------
        def _direct_complete_method():
            def method(bundle):
                slot = s.pending_next_slot
                for offset in range(s.cfg_max_width):
                    idx = (slot + offset) % s.cfg_max_width
                    if not s.pending_completion_buf[idx].valid:
                        s.pending_completion_buf[idx] = bundle
                        s.pending_complete_processed[idx] = False
                        s.pending_next_slot = (idx + 1) % s.cfg_max_width
                        s.pending_complete[bundle.tid] += 1
                        return
                # All slots full — overwrite oldest
                s.pending_completion_buf[slot] = bundle
                s.pending_complete_processed[slot] = False
                s.pending_next_slot = (slot + 1) % s.cfg_max_width
                s.pending_complete[bundle.tid] += 1
            return method

        def _direct_complete_rdy():
            return True

        s.direct_complete = CalleeIfcCL(
            method=_direct_complete_method(),
            rdy=_direct_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once — process pending completions
        # Canonical ordering (ADR 0001): wakeDependents → setReg → rf_write
        # ADR 0025: squash check at completion time (seqnum > boundary)
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # ADR 0014: drain at WritebackWidth per cycle. Completions
            # beyond this budget wait in pending_completion_buf for the next cycle.
            processed_count = 0
            # ADR 0010: per-class write-port allocation counters (round-robin
            # within each class, reset each cycle).
            port_alloc = [0] * s.cfg_num_reg_classes
            for slot in range(s.cfg_max_width):
                if processed_count >= s.cfg_writeback_width:
                    break
                if not s.pending_completion_buf[slot].valid:
                    continue
                if s.pending_complete_processed[slot]:
                    continue

                bundle = s.pending_completion_buf[slot]

                # ADR 0025: squash check at completion time (pop-time check)
                # boundary==0 means no squash; boundary>0 means check seqnum
                is_squashed = bundle.squashed
                if not is_squashed and s.state_squash_boundary[bundle.tid] > 0:
                    if bundle.seqnum > s.state_squash_boundary[bundle.tid]:
                        is_squashed = True

                if is_squashed:
                    # Squashed bypass: skip rf_write + setReg, still wake IQ
                    s.wb_wake_destreg(
                        list(bundle.wbinfo.dest_phys_reg[:bundle.dest_count]),
                        bundle.decr_wb_outstanding,
                    )
                else:
                    # Normal completion: canonical ordering (ADR 0001)
                    # 1. wakeDependents (ADR 0028: dest_reg flat indices)
                    s.wb_wake_destreg(
                        list(bundle.wbinfo.dest_phys_reg[:bundle.dest_count]),
                        bundle.decr_wb_outstanding,
                    )
                    # 2. setReg → rf_write (per destination, ADR 0010 crossbar)
                    for d in range(bundle.dest_count):
                        phys_reg = bundle.wbinfo.dest_phys_reg[d]
                        s.sb_setReg(phys_reg)
                        # ADR 0010: route to per-class write port
                        cls = s._class_of_phys_reg(phys_reg)
                        if cls >= 0 and s.cfg_write_ports_per_class[cls] > 0:
                            # WB-NEW-3: Bounds check before indexing
                            # rf_write[cls][w]. If completions exceed
                            # available ports, drop the excess rf_write
                            # (sb_setReg still fires so the scoreboard
                            # is updated). This is a configuration error
                            # — write_ports should be >= writeback_width.
                            if port_alloc[cls] < s.cfg_write_ports_per_class[cls]:
                                w = port_alloc[cls]
                                # WB-NEW-2: individual params, not tuple
                                s.rf_write[cls][w](
                                    phys_reg, bundle.result_data[d].data
                                )
                                port_alloc[cls] += 1
                    # 3. CSR write (WB-G4: Spec §1.10/§3.2 step 7)
                    if bundle.wbinfo.csr_write_valid:
                        # WB-NEW-2: individual params, not tuple
                        s.wb_csr_write(
                            bundle.wbinfo.csr_num,
                            bundle.result_data[0].data,
                        )
                    # 4. Branch metadata forwarding (Spec §1.9, item 6)
                    if bundle.branch_mispredict:
                        # WB-NEW-2: individual params, not tuple
                        s.wb_mispredict(
                            bundle.seqnum, bundle.tid,
                            bundle.actual_target, bundle.branch_taken,
                        )
                    # 5. Fault forwarding (Spec §1.9, item 7)
                    if bundle.fault_detect:
                        # WB-NEW-2: individual params, not tuple
                        s.wb_fault(
                            bundle.seqnum, bundle.tid, bundle.fault_type,
                        )
                    # 6. ROB update (Spec §1.8, S2: result_data dropped —
                    #    ADR 0001 writes PhysRegFile at Phase C, ROB doesn't
                    #    store results)
                    # WB-NEW-13: individual params, not dict
                    s.wb_rob_update(
                        bundle.seqnum,
                        bundle.tid,
                        list(bundle.wbinfo.dest_phys_reg),
                        bundle.fault_type if bundle.fault_detect else 0,
                        True,  # set_completed
                        bundle.branch_taken,
                        bundle.branch_mispredict,
                        bundle.actual_target,
                        bundle.eff_addr,
                    )

                s.pending_complete_processed[slot] = True
                processed_count += 1

        s.up_process = up_process

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — commit state, clear processed slots
        # -------------------------------------------------------------------
        @update_ff
        def up_clear():
            if s.reset:
                s.pending_completion_buf = _make_completion_buf()
                s.pending_complete_processed = _make_processed_flags()
                s.pending_next_slot = 0
                s.state_in_flight_count = [0] * s.cfg_max_threads
                s.state_squash_boundary = [0] * s.cfg_max_threads
                s.pending_issued = [0] * s.cfg_max_threads
                s.pending_complete = [0] * s.cfg_max_threads
                s.pending_squash_boundary = [0] * s.cfg_max_threads
            else:
                # Clear processed completion slots
                for slot in range(s.cfg_max_width):
                    if s.pending_complete_processed[slot]:
                        s.pending_completion_buf[slot] = FUCompleteBundle()
                        s.pending_complete_processed[slot] = False
                # ADR 0025: apply counter deltas
                for tid in range(s.cfg_max_threads):
                    s.state_in_flight_count[tid] += (
                        s.pending_issued[tid] - s.pending_complete[tid]
                    )
                    s.pending_issued[tid] = 0
                    s.pending_complete[tid] = 0
                # ADR 0025: apply squash boundary
                for tid in range(s.cfg_max_threads):
                    if s.pending_squash_boundary[tid] > 0:
                        s.state_squash_boundary[tid] = (
                            s.pending_squash_boundary[tid]
                        )
                        s.pending_squash_boundary[tid] = 0
                # WB-NEW-4: auto-clear squash boundary when thread fully drained.
                # Condition: state_in_flight_count[tid]==0 AND no valid
                # (unprocessed) completions for tid remain in the buffer.
                # Rationale: the boundary is only needed for pop-time squash
                # checks on in-flight completions. Once all in-flight
                # instructions have completed and been processed, the boundary
                # is stale — future completions come from post-squash
                # instructions that should NOT be treated as squashed.
                # Note: processed slots were cleared above, so any remaining
                # valid slot is unprocessed and may still need the boundary.
                for tid in range(s.cfg_max_threads):
                    if s.state_in_flight_count[tid] == 0:
                        has_pending = False
                        for slot in range(s.cfg_max_width):
                            buf = s.pending_completion_buf[slot]
                            if buf.valid and buf.tid == tid:
                                has_pending = True
                                break
                        if not has_pending:
                            s.state_squash_boundary[tid] = 0

        s.up_clear = up_clear

        # -------------------------------------------------------------------
        # Constraints (Pitfall 1: CalleeIfcCL must store before @update_once
        # reads).
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.fu_complete) < U(up_process),
            M(s.fu_complete.rdy) < U(up_process),
            M(s.ro_inst_issued_int) < U(up_process),
            M(s.ro_inst_issued_int.rdy) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
            M(s.lsq_execute_resp) < U(up_process),
            M(s.lsq_execute_resp.rdy) < U(up_process),
            M(s.direct_complete) < U(up_process),
            M(s.direct_complete.rdy) < U(up_process),
        )

    def _class_of_phys_reg(s, flat_index):
        """ADR 0010: map flat phys_reg index → register class enum.

        Returns -1 if flat_index is out of range (e.g., Misc regs, or
        a class with NumPhysRegs=0 like CC for RISC-V).
        """
        for cls in range(s.cfg_num_reg_classes):
            base = s.cfg_flat_index_bases[cls]
            if cls + 1 < s.cfg_num_reg_classes:
                upper = s.cfg_flat_index_bases[cls + 1]
            else:
                # S3: use NumPhysCCRegs from params (not hardcoded 0)
                upper = base + P.NumPhysCCRegs
            if base <= flat_index < upper:
                return cls
        return -1

    def line_trace(s):
        return "WriteBackCL"

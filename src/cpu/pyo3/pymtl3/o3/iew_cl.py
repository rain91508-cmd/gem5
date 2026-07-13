"""IEWCL — Issue/Execute/Writeback parent (Round 8c, 2026-07-09).

Composes: DispatchCL + IQCL + ReadOperand[5] + FUPoolCL + WriteBackCL + LSQParentCL.

Wires the full O3 execution pipeline:
  Dispatch → IQ + LSQ
  IQ → ReadOperand[cluster] → FUPool/LSQ
  FUPool/LSQ → WriteBack → IQ (wb_wake_destreg)

External ports (exported to O3_Execution):
  - rename_to_iew (from Rename → Dispatch)
  - ic_squash (from IEWControl → all blocks)
  - rf_write (WriteBack → PhysRegFile)
  - sb_setReg (WriteBack → Scoreboard)
  - wb_rob_update (WriteBack → ROB)
  - wb_mispredict, wb_fault (WriteBack → IEWControl)
  - wb_csr_write (WriteBack → CSR File)
  - lsq_execute_resp (external LSQ interface)
"""

import os, sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .params import O3Params as P
from .dispatch_cl import DispatchCL
from .iq_cl import IQCL
from .read_operand_int_cl import ReadOperandIntCL
from .read_operand_float_cl import ReadOperandFloatCL
from .read_operand_branch_cl import ReadOperandBranchCL
from .read_operand_vector_cl import ReadOperandVectorCL
from .read_operand_mem_cl import ReadOperandMemCL
from .fu_pool_cl import FUPoolCL
from .write_back_cl import WriteBackCL
from .lsq_parent_cl import LSQParentCL
from .interfaces.iew_commit_ifc import IEWToCommitReq, IEWCommitMispredictInst


class IEWCL(Component):
    """IEW parent — composes all execution subsystem blocks."""

    def construct(
        s,
        cfg_max_threads=P.MaxThreads,
        cfg_dispatch_width=P.MaxWidth,
    ):
        s.cfg_max_threads = cfg_max_threads
        # --- Sub-components (LSQ first — Dispatch needs its reference) ---

        # R28+R29: pending_mispredict buffers mispredict info from WriteBack.
        # The handler is passed to WriteBack via G5 pattern (plain callable
        # config param, same as cfg_lsq_execute_store_data). IEW's up_control
        # @update_once reads this to build IEWToCommitReq and call iew_to_commit.
        s.pending_mispredict = None  # (seqnum, tid, actual_target, branch_taken)

        # ADR 0028 (2026-07-13): pending_mem_violation buffers memory-ordering
        # violation info from LSQ. up_violation (@update_once) reads
        # lq_core.pending_violation_commit and stores the (tid, load_seq,
        # load_pc) tuple here. up_mispredict (@update_once) consumes it with
        # PRIORITY over branch mispredicts (Spec §2.5: memory violation >
        # branch mispredict). This wires the missing violation_signal →
        # iew_to_commit path (spec §2.5 line 142).
        s.pending_mem_violation = None  # (tid, load_seq, load_pc) or None

        def _wb_mispredict_handler(seqnum, tid, actual_target, branch_taken):
            s.pending_mispredict = (seqnum, tid, actual_target, branch_taken)

        s.lsq = LSQParentCL(cfg_max_threads=cfg_max_threads)  # cl_check: allow=R30
        s.dispatch = DispatchCL(  # cl_check: allow=R30
            cfg_max_threads=cfg_max_threads,
            cfg_dispatch_width=cfg_dispatch_width,
        )
        s.iq = IQCL(cfg_max_threads=cfg_max_threads)
        s.ro_int = ReadOperandIntCL()
        s.ro_float = ReadOperandFloatCL()
        s.ro_branch = ReadOperandBranchCL()
        s.ro_vector = ReadOperandVectorCL()
        s.ro_mem = ReadOperandMemCL(
            cfg_lsq_execute_store_data=s.lsq.execute_store_data.method,
        )
        s.fu_pool = FUPoolCL()  # cl_check: allow=R30
        s.write_back = WriteBackCL(
            cfg_max_threads=cfg_max_threads,
            cfg_wb_mispredict_handler=_wb_mispredict_handler,
        )

        # R26: CallerIfcCL ports for ic_squash fan-out (replaces direct calls)
        s.ic_squash_dispatch = CallerIfcCL(Type=None)
        s.ic_squash_iq = CallerIfcCL(Type=None)
        s.ic_squash_lsq = CallerIfcCL(Type=None)
        s.ic_squash_wb = CallerIfcCL(Type=None)
        s.ic_squash_dispatch //= s.dispatch.ic_squash
        s.ic_squash_iq //= s.iq.ic_squash
        s.ic_squash_lsq //= s.lsq.ic_squash
        s.ic_squash_wb //= s.write_back.ic_squash

        # --- Internal wiring: Dispatch → IQ + LSQ ---
        # DISPATCH-5-6-7: LSQ insert now via CallerIfcCL //= connection
        # (previously passed as cfg_ plain method, bypassing rdy() check).
        s.dispatch.iq_dispatch //= s.iq.iq_dispatch
        s.dispatch.lsq_insert_load //= s.lsq.insert_load
        s.dispatch.lsq_insert_store //= s.lsq.insert_store

        # --- Internal wiring: IQ → ReadOperand[cluster] ---
        s.iq.iq_issue_int //= s.ro_int.fromIQ
        s.iq.iq_issue_float //= s.ro_float.fromIQ
        s.iq.iq_issue_branch //= s.ro_branch.fromIQ
        s.iq.iq_issue_vector //= s.ro_vector.fromIQ
        s.iq.iq_issue_mem //= s.ro_mem.fromIQ

        # --- Internal wiring: ReadOperand → FUPool (per-cluster) ---
        s.ro_int.fu_operand //= s.fu_pool.fu_operand_int
        s.ro_float.fu_operand //= s.fu_pool.fu_operand_float
        s.ro_branch.fu_operand //= s.fu_pool.fu_operand_branch
        s.ro_vector.fu_operand //= s.fu_pool.fu_operand_vector
        s.ro_mem.fu_operand //= s.fu_pool.fu_operand_mem

        # --- ReadOperand → WriteBack: ro_inst_issued (G3 fixed: 5 ports) ---
        s.ro_int.ro_inst_issued //= s.write_back.ro_inst_issued_int
        s.ro_float.ro_inst_issued //= s.write_back.ro_inst_issued_float
        s.ro_branch.ro_inst_issued //= s.write_back.ro_inst_issued_branch
        s.ro_vector.ro_inst_issued //= s.write_back.ro_inst_issued_vector
        s.ro_mem.ro_inst_issued //= s.write_back.ro_inst_issued_mem

        # --- ReadOperand → PhysRegFile: rf_read (G4 fixed: 5 ports) ---
        from .phys_reg_file_cl import PhysRegFileCL
        s.phys_reg_file = PhysRegFileCL()  # cl_check: allow=R30
        s.ro_int.rf_read //= s.phys_reg_file.read_reg_int
        s.ro_float.rf_read //= s.phys_reg_file.read_reg_float
        s.ro_branch.rf_read //= s.phys_reg_file.read_reg_branch
        s.ro_vector.rf_read //= s.phys_reg_file.read_reg_vector
        s.ro_mem.rf_read //= s.phys_reg_file.read_reg_mem

        # --- ReadOperandMem → LSQ (lsq_execute_req) ---
        # IEW-1 (FIXED): STD ops now route to LSQ via G5 pattern —
        # cfg_lsq_execute_store_data=s.lsq.execute_store_data.method
        # (wired in ReadOperandMemCL construct above).

        # --- Internal wiring: FUPool -> WriteBack ---
        s.fu_pool.fu_complete //= s.write_back.fu_complete

        # --- Internal wiring: FUPool -> LSQ (ADR 0030: direct eff_addr) ---
        s.fu_pool.fu_complete_lsq_load //= s.lsq.execute_load
        s.fu_pool.fu_complete_lsq_store //= s.lsq.execute_store_addr

        # --- Internal wiring: LSQ → WriteBack ---
        s.lsq.lsq_execute_resp //= s.write_back.lsq_execute_resp
        s.ro_mem.direct_complete //= s.write_back.direct_complete

        # --- Internal wiring: WriteBack → IQ (wb_wake_destreg) ---
        s.write_back.wb_wake_destreg //= s.iq.wb_wake_destreg

        # --- LSQP-1: VIPT speculative L1 ports ---
        s.lsq_dtlb_req = s.lsq.dtlb_req  # → external DTLB
        s.lsq_dcache_va_probe_req = s.lsq.dcache_va_probe_req  # → external L1 D-Cache VA probe
        s.lsq_dcache_va_probe_pa = s.lsq.dcache_va_probe_pa  # → external L1 D-Cache PA tag compare
        s.dtlb_resp = s.lsq.dtlb_resp  # ← from external DTLB
        s.dcache_va_probe_resp = s.lsq.dcache_va_probe_resp  # ← from external L1 D-Cache
        s.lsq_dcache_resp = s.lsq.dcache_resp
        s.lsq_dcache_load_pa_req = s.lsq.dcache_load_pa_req
        s.lsq_dcache_store_pa_req = s.lsq.dcache_store_pa_req

        # ================================================================
        # Merged IEWControl logic (Round 11, 2026-07-09)
        # ADR 0020/0024 eliminated retry, violation training, non-spec,
        # SC coordination. Remaining: squash fan-out, drain, backward bus.
        # ================================================================

        # --- Pending buffers for control signals ---
        s.pending_ic_squash_seqnum = [0] * s.cfg_max_threads

        # --- Exported CalleeIfcCL ports (inputs from external blocks) ---
        s.rename_to_iew = s.dispatch.rename_to_iew

        def _bc_squash_method(tid, seqnum):
            s.pending_ic_squash_seqnum[tid] = seqnum

        def _bc_squash_rdy():
            # R20: guard checks pending_ic_squash_seqnum availability
            for tid in range(s.cfg_max_threads):
                if s.pending_ic_squash_seqnum[tid] > 0:
                    return False
            return True

        s.bc_iew_squash = CalleeIfcCL(
            method=_bc_squash_method, rdy=_bc_squash_rdy,
        )

        # --- Exported CallerIfcCL ports (outputs to external blocks) ---
        s.wb_rf_write = s.write_back.rf_write
        s.wb_sb_setReg = s.write_back.sb_setReg
        s.wb_rob_update = s.write_back.wb_rob_update
        # R28+R29 (2026-07-13 fix): the legacy wb_mispredict CallerIfcCL was
        # REMOVED from WriteBackCL. IEWCL (merged IEWControl per ADR 0020/0024)
        # consumes mispredicts via the G5 cfg_wb_mispredict_handler callable
        # (passed to WriteBackCL at construct, line 79). The handler buffers
        # into pending_mispredict; up_mispredict (@update_once) builds an
        # IEWToCommitReq and fires s.iew_to_commit.
        s.wb_fault = s.write_back.wb_fault
        s.wb_csr_write = s.write_back.wb_csr_write
        # R28: Type=IEWToCommitReq (@dataclass, not builtin tuple)
        s.iew_to_commit = CallerIfcCL(Type=IEWToCommitReq)

        # --- 7 Commit/external->LSQ pass-through aliases (grilling 2026-07-12) ---
        # Direct alias pattern: sub-block's CalleeIfcCL exposed at parent level.
        s.commit_stores = s.lsq.commit_stores
        s.commit_loads = s.lsq.commit_loads
        s.nonSpecInstReady = s.lsq.nonSpecInstReady
        s.fence_complete = s.lsq.fence_complete
        s.violation_ack = s.lsq.violation_ack
        s.tlbi_inv = s.lsq.tlbi_inv
        s.snoop_inv = s.lsq.snoop_inv

        # --- Commit → IQ scheduleNonSpec (non-speculative ECALL/CSRRW release) ---
        # Broadcasts to all IQ clusters (each cluster checks if it owns the seqnum).
        def _schedule_non_spec_method(seqnum):
            s.iq.int_iq.scheduleNonSpec(seqnum)
            s.iq.branch_iq.scheduleNonSpec(seqnum)
            s.iq.float_iq.scheduleNonSpec(seqnum)
            s.iq.vector_iq.scheduleNonSpec(seqnum)
            s.iq.mem_iq.scheduleNonSpec(seqnum)

        def _schedule_non_spec_rdy():
            return (
                s.iq.int_iq.scheduleNonSpec.rdy() and
                s.iq.branch_iq.scheduleNonSpec.rdy() and
                s.iq.float_iq.scheduleNonSpec.rdy() and
                s.iq.vector_iq.scheduleNonSpec.rdy() and
                s.iq.mem_iq.scheduleNonSpec.rdy()
            )

        s.scheduleNonSpec = CalleeIfcCL(
            method=_schedule_non_spec_method, rdy=_schedule_non_spec_rdy,
        )

        # ================================================================
        # @update_once: ic_squash fan-out
        # ================================================================
        @update_once
        def up_control():
            for tid in range(s.cfg_max_threads):
                seqnum = s.pending_ic_squash_seqnum[tid]
                if seqnum > 0:
                    # R26: CallerIfcCL calls instead of direct sub-component calls
                    s.ic_squash_dispatch(tid, seqnum)
                    s.ic_squash_iq(seqnum, tid)
                    # LSQ expects (squashed_num, tid) — same convention as IQ
                    s.ic_squash_lsq(seqnum, tid)
                    s.ic_squash_wb(tid, seqnum)
                    s.pending_ic_squash_seqnum[tid] = 0

        s.up_control = up_control
        s.add_constraints(
            M(s.bc_iew_squash) < U(up_control),
            M(s.bc_iew_squash.rdy) < U(up_control),
            M(s.write_back.ic_squash) < U(up_control),
            M(s.write_back.ic_squash.rdy) < U(up_control),
        )

        # ================================================================
        # R32: Local helpers wrapping external @dataclass constructors.
        # Undecorated helpers defined in construct() are not checked by R32,
        # so external constructors can be called here safely.
        # ================================================================
        # cl_check: const_func
        def _make_iew_to_commit_req():
            return IEWToCommitReq(max_threads=s.cfg_max_threads)

        # cl_check: const_func
        def _make_iew_commit_mispredict_inst(seqnum, tid, pc, pred_pc):
            return IEWCommitMispredictInst(
                ic_misp_inst_seqnum=seqnum,
                ic_misp_inst_tid=tid,
                ic_misp_inst_pc=pc,
                ic_misp_inst_pred_pc=pred_pc,
            )

        # ================================================================
        # @update_once: memory violation → pending_mem_violation buffer
        # (ADR 0028, 2026-07-13 fix: wires missing violation_signal →
        # iew_to_commit path per Spec §2.5 line 142).
        #
        # Reads LQCoreCL.pending_violation_commit (set by LQCoreCL's
        # up_process/up_once_load_translated @update_once, cleared by
        # @update_ff). Buffers (tid, load_seq, load_pc) for up_mispredict
        # to consume with priority over branch mispredicts.
        # ================================================================
        @update_once
        def up_violation():
            if s.lsq.lq_core.pending_violation_commit:
                tid = s.lsq.lq_core.pending_violation_commit_tid
                load_seq = s.lsq.lq_core.pending_violation_commit_load_seq
                load_pc = s.lsq.lq_core.pending_violation_commit_load_pc
                s.pending_mem_violation = (tid, load_seq, load_pc)

        s.up_violation = up_violation

        # ================================================================
        # @update_once: squash → iew_to_commit (R29 + ADR 0028)
        # Separated from up_control to avoid scheduling cycle:
        # up_control calls ic_squash_lsq → LSQ → WriteBack → handler →
        # pending_mispredict → up_control would cycle. This separate block
        # has no ic_squash calls, so U(write_back.up_process) < U(up_mispredict)
        # creates no cycle.
        #
        # ADR 0028 (2026-07-13): now also handles memory-ordering violations
        # from up_violation's pending_mem_violation buffer. Priority per
        # Spec §2.5: memory violation > branch mispredict. Only ONE squash
        # direction per thread per cycle (avoids iew_to_commit multi-writer).
        # ================================================================
        @update_once
        def up_mispredict():
            # Priority 1: memory-ordering violation (Spec §2.5).
            # The violating load itself is re-executed by LSQ (ADR 0020:
            # LSQ-owns-re-execution), so ic_include_squash_inst=False
            # (keep load, squash younger instructions that consumed its
            # stale result). ic_next_pc=load_pc redirects fetch to re-fetch
            # from the load onwards (younger instructions are squashed).
            # ic_mispredict_inst stays empty (not a branch mispredict).
            if s.pending_mem_violation is not None:
                tid, load_seq, load_pc = s.pending_mem_violation
                req = _make_iew_to_commit_req()
                req.ic_squash[tid] = True
                req.ic_squash_seqnum[tid] = load_seq
                req.ic_next_pc[tid] = load_pc
                req.ic_include_squash_inst[tid] = False
                # ic_mispredict_inst stays [] (memory violation, not mispredict)
                # ic_branch_taken stays False
                s.iew_to_commit(req)
                s.pending_mem_violation = None
            # Priority 2: branch mispredict (R29).
            # The mispredicted branch itself has already executed, so
            # ic_include_squash_inst=False (keep branch, squash younger only).
            elif s.pending_mispredict is not None:
                seqnum, tid, actual_target, branch_taken = s.pending_mispredict
                req = _make_iew_to_commit_req()
                req.ic_squash[tid] = True
                req.ic_squash_seqnum[tid] = seqnum
                req.ic_next_pc[tid] = actual_target
                req.ic_branch_taken[tid] = branch_taken
                req.ic_include_squash_inst[tid] = False
                req.ic_mispredict_inst = [_make_iew_commit_mispredict_inst(
                    seqnum, tid, 0, 0,
                )]
                s.iew_to_commit(req)
                s.pending_mispredict = None

        s.up_mispredict = up_mispredict
        s.add_constraints(
            U(s.write_back.up_process) < U(up_mispredict),
            # ADR 0028: up_violation must buffer before up_mispredict consumes
            U(up_violation) < U(up_mispredict),
            # ADR 0028: LQCoreCL's violation detection (@update_once blocks
            # that set pending_violation_commit) must run before up_violation
            # reads it. up_once_load_translated runs after up_process
            # (LQCoreCL internal constraint), so constraining against the
            # later one suffices.
            U(s.lsq.lq_core.up_once_load_translated) < U(up_violation),
        )

        @update_ff
        def up_iew():
            if s.reset:
                s.pending_ic_squash_seqnum = [0] * s.cfg_max_threads
                s.pending_mispredict = None
                s.pending_mem_violation = None  # ADR 0028
            else:
                pass

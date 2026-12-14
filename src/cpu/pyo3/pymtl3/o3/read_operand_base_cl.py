"""ReadOperandBaseCL — Base ReadOperand logic (2026-07-09, Round 8b).

Handles: receive fromIQ → read PhysRegFile → build operands + WBInfo →
handoff to FUPool via fu_operand CallerIfcCL.

Subclasses (ReadOperandIntCL, etc.) instantiate with cluster-specific params.
ReadOperandMemCL overrides handoff routing for STA/STD/LDA.
"""

import os
import sys
from dataclasses import dataclass
from typing import List, Optional, Tuple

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

from .csr_file_cl import MISCREG_PRV_KEY
from .interfaces.fu_complete_ifc import (
    FUCompleteBundle,
    WBInfo,
)
from .interfaces.fu_operand_ifc import FUOperandReq
from .interfaces.iq_issue_ifc import IQIssueReq
from .interfaces.inst_snapshot_ifc import InstSnapshot
from .interfaces.types import (
    REG_CLASS_FFLAGS,
    FaultInfo,
)
from .params import O3Params as P


def _make_direct_fault_info(
    fault_code: int, fault_addr: int, fault_addr2: int = 0,
    fault_inst: int = 0
):
    return FaultInfo(
        fault_valid=True,
        fault_code=fault_code,
        fault_addr=fault_addr,
        fault_addr2=fault_addr2,
        fault_inst=fault_inst,
    )


@dataclass(frozen=True)
class ReadOperandCfg:
    max_src_regs: int = P.MaxSrcRegs
    max_dest_regs: int = P.MaxDestRegs
    max_threads: int = P.MaxThreads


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
        (1-tick buffered: fromIQ → pending_fromiq → @update_ff → state_fromiq → @update_once)
    """

    def _make_direct_complete_bundle(s,
        inst, rob_idx, wbinfo, fault, sre_id=-1
    ):
        return FUCompleteBundle(
            valid=True,
            seqnum=inst.seqnum if inst else 0,
            tid=inst.tid if inst else 0,
            rob_idx=rob_idx,
            # P7: alloc position (dispatch-stamped inst attribute).
            alloc_no=inst.alloc_no,
            sre_id=sre_id,
            dest_count=inst.num_dest_regs if inst else 0,
            wbinfo=wbinfo,
            fault_detect=(fault is not None),
            fault_type=fault if fault is not None else 0,
            fault_info=(
                _make_direct_fault_info(
                    fault,
                    inst.fault_addr
                    or inst.pc,
                    inst.fault_addr2,
                    inst.fault_inst,
                )
                if fault is not None
                else None
            ),
        )

    # --- Layer 1: fromIQ CalleeIfcCL ---
    # Buffers the IQ issue request. Committed to state_fromiq by
    # @update_ff, processed by @update_once in the next tick.

    def _stamp_trigger_metadata(s,inst):
        if inst is None:
            return
        _tid = inst.tid
        inst.priv_mode = s.csr_read(_tid, MISCREG_PRV_KEY)
        # ADR 0040 Mechanism 2: stamp the mstatus/medeleg/mtvec snapshot
        # on EVERY instruction (not just SYSTEM_PRIV) so the FUPool's
        # fault-update dict (computed for ANY faulted instruction — e.g.
        # a store page fault) can apply the correct medeleg delegation
        # (S-mode stvec vs M-mode mtvec) and mstatus MPP/MPIE/MIE update.
        # rv64si-p-dirty: a delegated S-mode store-page-fault needs
        # medeleg_pre; without it the fault wrongly takes the M-mode
        # path (redirect to mtvec instead of stvec). The SYSTEM_PRIV
        # block below re-reads mstatus into inst.mstatus_pre for the
        # SFU's return instructions — harmless duplication; the
        # non-SYSTEM_PRIV stamp here covers faulted loads/stores/ALU.
        try:
            _mst_all = s.csr_read(_tid, 0x300)
            inst.mstatus_pre = _mst_all
            inst.medeleg_pre = s.csr_read(_tid, 0x302)
            inst.mtvec_pre = s.csr_read(_tid, 0x305)
            inst.stvec_pre = s.csr_read(_tid, 0x105)
        except Exception:
            pass
        inst.trigger_snapshot = s.read_triggers(_tid)

    # --- Layer 2-4: @update_once ---
    # Reads committed state_fromiq (set by @update_ff from previous
    # tick's fromIQ() calls). This is a 1-tick buffered path.
    # CL 5-layer pattern: after processing, sets _pending_fromiq_clear.
    # The flag is a SAME-PHASE signal, not a next_ variable: RO's
    # @update_once sets it and the IQ's _fromiq_rdy reads it in the
    # same update phase (the RAW-mandated constraint in IEWCL orders
    # ro_<X>.up_process before iq_<X>.up_process), which is what
    # preserves 1-tick back-to-back latency; @update_ff then consumes
    # the flag at the flip to clear state_fromiq.

    def construct(s, cfg: ReadOperandCfg = ReadOperandCfg()):
        s.cfg_max_src_regs = cfg.max_src_regs
        s.cfg_max_dest_regs = cfg.max_dest_regs
        s.cfg_max_threads = cfg.max_threads

        # --- State ---
        # 1-tick buffered path: fromIQ() stores into pending_fromiq,
        # @update_ff commits to state_fromiq, @update_once reads state_fromiq.
        # This avoids the combinational IQ→ReadOperand timing path:
        # IQ fires iq_issue() in its @update_once, ReadOperand's fromIQ()
        # buffers it, and ReadOperand processes it in the NEXT tick.
        # CL 5-layer pattern: @update_once sets _pending_fromiq_clear after
        # processing; @update_ff clears state_fromiq and commits any new
        # pending_fromiq. The rdy check includes _pending_fromiq_clear so IQ
        # can issue a new request in the same cycle (preserving 1-tick
        # back-to-back latency).
        # S-B2 (2026-12-06): the slots' type comes from a typed-slot
        # seed (the SIP/S-B const_func idiom). The slots hold None or
        # an IQIssueReq; the seed's declared return is the typing
        # source the harvest reads. The bare None seeds left the
        # fields to the no-evidence int default while _fromiq_method
        # stores IQIssueReq bundles whole into them.
        # cl_check: const_func
        def _make_fromiq_slot() -> Optional[IQIssueReq]:
            """Initial fromIQ slot value (None = no request)."""
            return None

        s.state_fromiq = _make_fromiq_slot()  # committed IQIssueReq (read by @update_once)
        s.pending_fromiq = _make_fromiq_slot()  # pending from this tick's fromIQ() calls
        s._pending_fromiq_clear = False  # set by @update_once after processing

        # --- CallerIfcCL outputs (wired by parent) ---
        s.rf_read = CallerIfcCL(Type=object)  # returns int value
        s.fu_operand = CallerIfcCL(Type=object)  # FUOperandReq
        # cl_check: allow=R28
        s.ro_inst_issued = CallerIfcCL(Type=tuple)  # (tid) → WriteBack
        s.direct_complete = CallerIfcCL(
            Type=object
        )  # FUCompleteBundle → WriteBack
        # plan-set 2026-08-23 Problem 2, Route A (completion-guarantee):
        # caller port fired at the direct_complete site for every issued
        # in-transit entry that completes here (bypassing FUPool). Wired in
        # IEWCL into s.iq.fu_real_complete, so a slot that would otherwise
        # never get a FUPool/LSQ-owned fu_real_complete (whose READ is the
        # sole IQ dealloc, ADR 0033 §9) is released exactly once. Signature:
        # completion_done(cluster_id, iq_local_id).
        # cl_check: allow=R28 -- tuple (cluster_id, iq_local_id), cross-component
        s.completion_done = CallerIfcCL(Type=tuple)
        # ADR 0033 §10 Primary path: bypass_query — queries WriteBack's
        # state_completion_buf (pending-write buffer) for a phys_reg that
        # has completed at cycle N but whose rf_write won't be visible in
        # PhysRegFile until cycle N+2.  Returns (hit, data) tuple.
        # Called BEFORE rf_read for each source reg so a hit suppresses
        # the PhysRegFile port access entirely.
        s.bypass_query = CallerIfcCL(
            Type=tuple
        )  # cl_check: allow=R28 -- Type=tuple (hit, data) return; cross-component bypass, dataclass conversion invasive/low-value
        # ADR 0011 (2026-07-15): csr_read — CSR value combinational read at
        # Execute time for CSRRW/CSRRS/CSRRC and other CSR instructions.
        # //= wired to CSRFileCL.read inside IEWCL.
        # cl_check: allow=R29
        s.csr_read = CallerIfcCL(Type=int)
        # plan-set Problem 1 (GRILL DECISION 1): read_triggers — full
        # MCONTROL trigger snapshot (list of {tdata1,tdata2,tdata3} per
        # slot). //= wired to CSRFileCL.read_triggers inside IEWCL. The
        # FUPool matches the trigger against the instruction PC / LSU
        # effective address at execute time. Type=object: the snapshot is
        # a Python list-of-dicts (like FUOperandReq, no BitStruct).
        # cl_check: allow=R29
        s.read_triggers = CallerIfcCL(Type=object)
        # D9: fflags_read — combinational read of the physical fflags SRAM
        # (lives in CSRFileCL, 2R+2W). Used for REG_CLASS_FFLAGS sources
        # (the appended implicit fflags source of FPU/fcsr-family ops).
        # //= wired to CSRFileCL.fflags_read_0 inside IEWCL.
        # cl_check: allow=R29
        s.fflags_read = CallerIfcCL(Type=int)

        # R32: construct-local helpers for the direct_complete message
        # objects (NoNeedFU / pre-exec fault / predicate-false short
        # circuit).  External @dataclass constructors must not be called
        # from @update_once (R32); wrapping them in undecorated
        # construct-local helpers is the established idiom (decode_cl
        # _make_bpu_req/_make_dr_pop_resp).  Fresh object per call — WB
        # stores the bundle reference in state_completion_buf, so a
        # shared pre-allocated bundle would alias across cycles.
        def _fromiq_method(req):
            s.pending_fromiq = req

        def _fromiq_rdy():
            # rdy=True if no pending request AND no committed request that
            # hasn't been processed yet. The _pending_fromiq_clear flag is set
            # by @update_once after it has processed state_fromiq; in that
            # case state_fromiq will be cleared at the next @update_ff, so
            # we can accept a new request in the same cycle (preserving
            # 1-tick back-to-back latency).
            return s.pending_fromiq is None and (
                s.state_fromiq is None or s._pending_fromiq_clear
            )

        s.fromIQ = CalleeIfcCL(method=_fromiq_method, rdy=_fromiq_rdy)

        # ic_drain CalleeIfcCL REMOVED 2026-10-01 (dead-interface sweep):
        # the IEW drain broadcast FSM had no live trigger and no receiver
        # ever read its flag. See LSQ_Block_Spec.md §1.3 removal note.

        # --- Layer 1: ic_squash CalleeIfcCL (rv64ui-p-bge fix) ---
        # When IEW broadcasts ic_squash, instructions in ReadOperand's
        # buffer (state_fromiq / pending_fromiq) that are younger than
        # the squash boundary must be marked squashed=True. Without this,
        # an instruction issued from the IQ BEFORE the squash (with
        # squashed=False) passes through ReadOperand to FUPool without
        # being caught, causing a wrong-path branch to fire and redirect.
        # At ic_squash time, ALL in-flight instructions with seqnum >
        # boundary are pre-squash (post-squash entries haven't been
        # fetched/dispatched yet), so no max_seqnum upper bound is needed.
        def _ic_squash_method(tid, seqnum, boundary_pos=None):
            # P7: the seqnum mark was REMOVED by directive — a squash
            # without the boundary position is a hard error.
            if boundary_pos is None:
                raise RuntimeError(
                    "P7: ReadOperand ic_squash without a boundary position "
                    "— the seqnum fallback was removed by directive"
                )
            # R23: scan the two fixed fromiq buffers (committed + pending) via
            # range(2) + index instead of `for buf in (tuple,)`.
            for i in range(2):
                buf = s.state_fromiq if i == 0 else s.pending_fromiq
                if buf is not None and buf.inst is not None:
                    inst = buf.inst
                    if inst.tid == tid:
                        # P7: position-domain mark.
                        if inst.alloc_no > boundary_pos:
                            buf.squashed = True

        s.ic_squash = CalleeIfcCL(
            method=_ic_squash_method,
            rdy=lambda: True,
        )

        # --- Routing hook (overridden by ReadOperandMemCL for STA/STD/LDA) ---
        def _route_handoff(req, wbinfo, operands, num_src):
            """Default: always route to fu_operand. Returns True.

            ReadOperandMemCL overrides this to route STD micro-ops to the
            LSQ via a G5 plain callable, returning False to suppress
            fu_operand.
            """
            return True

        s._route_handoff = _route_handoff

        # --- Pack hook (overridden by ReadOperandVectorCL
        # --- and ReadOperandMemCL) ---
        def _pack_operands(inst: Optional[InstSnapshot], operands: List[int], num_src: int) -> Tuple[List[int], int]:
            """Default: identity — the req carries the source
            values exactly as read. ReadOperandVectorCL overrides
            this to pack a VEC_ALU_VV instruction's sources into
            the dialect's lane layout (see that class);
            ReadOperandMemCL overrides it for the vec-LSU
            categories (V-3b, see that class). Called
            between the source-read loop and the handoff; its
            (operands, num_src) result feeds FUOperandReq
            construction. ReadOperandMemCL's _route_handoff
            sees the PACKED operands for vec-LSU instructions
            (its STD intercept keys on uop_type, not values,
            so the order is inert there).
            """
            return operands, num_src

        s._pack_operands = _pack_operands

        # R32: construct-local helper — stamp priv_mode + MCONTROL trigger
        # snapshot on a dispatched instruction (plan-set Problem 1, GRILL
        # DECISION 1). The csr_read / read_triggers ports are always
        # connected (IEW wires both to CSRFile for every cluster;
        # block tests attach mocks to the port itself), so the
        # calls go directly through the interface - interface
        # calls are R32-exempt.
        @update_once
        def up_process():
            if s.state_fromiq is None:
                return
            req = s.state_fromiq
            inst = req.inst

            # Read source operands from PhysRegFile.
            # ADR 0033 §10 Primary path: query bypass_query BEFORE rf_read.
            # bypass_query CAM-scans WriteBack's state_completion_buf for a
            # pending write to this phys_reg (visible at N+2).  If hit, use
            # the bypass value (avoids the 1-cycle stale PhysRegFile read).
            # If miss, fall through to rf_read.
            # R_FV02: range bound must be a cfg_ constant; break early when
            # all actual source registers are processed.
            # R24: pre-allocate to max size (no dynamic append).
            operands = [0] * s.cfg_max_src_regs
            num_src = inst.num_src_regs if inst else 0
            for s_idx in range(s.cfg_max_src_regs):
                if s_idx >= num_src:
                    break
                src_phys_reg = inst.phys_src_reg[s_idx]
                src_flat = src_phys_reg.flat_index
                bq_hit, bq_data = s.bypass_query(src_flat)
                if bq_hit:
                    operands[s_idx] = int(bq_data)
                elif src_phys_reg.reg_class == REG_CLASS_FFLAGS:
                    # D9: the fflags class's physical SRAM lives in
                    # CSRFileCL (2R+2W), not PhysRegFileCL. Read the
                    # 8-bit composite from the fflags read port.
                    operands[s_idx] = s.fflags_read(src_flat)
                else:
                    operands[s_idx] = s.rf_read(src_phys_reg)

            # plan-set Problem 1 (GRILL DECISION 1): stamp the current
            # privilege and the full MCONTROL trigger snapshot on EVERY
            # instruction at Execute time. The FUPool needs priv_mode for
            # the trigger's m/s/u mode-enable check and the snapshot for
            # address matching — for all op classes, not just CSR/system
            # (the gated priv_mode reads below are a subset of this).
            s._stamp_trigger_metadata(inst)

            # MRET/SRET/MNRET return-from-trap handling: read mepc/sepc
            # and priv_mode from CSRFile at Execute time so the FU pool
            # can compute the return target and trap cause.
            # Uses standard RISC-V CSR numbers (0x341=mepc, 0x141=sepc)
            # which match what CSR instructions write via wb_csr_write.
            # NOTE: 0x141 is sepc; 0x140 is sscratch. The pre-read previously
            # used 0x140 (sscratch) here, so SRET returned sscratch instead of
            # the architectural sepc (plan-set Problem 5 facet A).
            # MISCREG_PRV is a gem5-internal misc reg with no standard CSR
            # number — stored at MISCREG_PRV_KEY in CSRFileCL (NOT key 1:
            # key 1 is the FP CSR fflags 0x001).
            if (
                inst is not None
                and inst.category == "SYSTEM_PRIV"
            ):
                if s.csr_read.method is not None:
                    _tid = inst.tid
                    # Standard CSR numbers for mepc/sepc
                    inst.mepc = s.csr_read(_tid, 0x341)
                    inst.sepc = s.csr_read(_tid, 0x141)
                    # Read privilege mode (MISCREG_PRV)
                    inst.priv_mode = s.csr_read(_tid, MISCREG_PRV_KEY)
                    # Plan-set 2026-08-21 bad5: capture mstatus.TVM (bit 20)
                    # and mstatus.TSR (bit 22) at Execute time so FUPool's
                    # post-compute block can raise the S-mode TVM/TSR
                    # conditional illegal-instruction trap (RISC-V priv
                    # §3.1.6.1, §3.1.6.4, §4.2.1). Single csr_read(0x300) —
                    # extract both bits, no extra CSR read port. Sret.compute
                    # also reads inst.mstatus_tsr via the operands dataclass.
                    _mstatus_sp = s.csr_read(_tid, 0x300)
                    inst.mstatus_tvm = (_mstatus_sp >> 20) & 0x1
                    inst.mstatus_tsr = (_mstatus_sp >> 22) & 0x1
                    # ADR 0040: CSR SFU pre-reads — the mstatus/mtvec/medeleg
                    # snapshot the dedicated CSR SFU consumes for the
                    # trap/return state update (SRET/MRET/MNRET mstatus RMW,
                    # exception mstatus MPP/MPIE/MIE + mepc). inst.priv_mode
                    # (read above) is the same-cycle priv snapshot. Read at
                    # Execute time so the SFU's RMW never races the
                    # (commit-later) CSRFile updates.
                    inst.mstatus_pre = _mstatus_sp
                    inst.mtvec_pre = s.csr_read(_tid, 0x305)
                    inst.medeleg_pre = s.csr_read(_tid, 0x302)
                    # Plan-set 2026-08-13 mi-mafetch SECONDARY: read misa.C
                    # at Execute time so FUPool can apply the IALIGN=32
                    # mepc[1] mask on MRET (priv §3.1.6.4). Mirror the
                    # mstatus_fs pattern — MRET only; SRET does NOT mask
                    # sepc. FUPool reads inst.misa_c via getattr default 1.
                    if inst.mnemonic == "mret":
                        inst.misa_c = (s.csr_read(_tid, 0x301) >> 2) & 0x1

            # CSR instructions (CSRRW/CSRRS/CSRRC + imm variants): read the
            # OLD CSR value from CSRFile at Execute time so the FU pool's
            # compute() can both write the new value (per rs1/zimm) and
            # return the old value to rd (ReadOperand_Block_Spec §1.7, §3.1;
            # ADR 0011; pyisa ADR 0002). Without this, inst.compute() receives
            # csr_val=0 from the operands dataclass, so e.g. `csrr t5, mcause`
            # returns 0 instead of the actual mcause — breaking the riscv-tests
            # trap_vector mcause check (mcause != 8 falls through to the
            # other_exception path which ORs TESTNUM with 1337).
            # The CSR number is encoded in machInst bits[31:20].
            if inst is not None and inst.category == "CSR":
                if s.csr_read.method is not None:
                    _tid = inst.tid
                    raw_mach = inst.mach_inst
                    _csr_num = (raw_mach >> 20) & 0xFFF
                    # D9: fcsr-family CSR ops (0x001/0x002/0x003) read the
                    # renamed fflags phys value (operands[fflags_src] — the
                    # appended implicit source) instead of the architectural
                    # CSRFile read. This makes the older non-spec fsflags see
                    # the latest spec value, eliminating the WAR-ordering
                    # hazard that the non-renamed CSRFile location caused.
                    if _csr_num in (0x001, 0x002, 0x003):
                        _fflags_src_idx = inst.num_src_regs - 1
                        inst.csr_val = (
                            operands[_fflags_src_idx]
                            if (
                                0 <= _fflags_src_idx
                                and _fflags_src_idx < len(operands)
                            )
                            else 0
                        )
                    else:
                        inst.csr_val = s.csr_read(_tid, _csr_num)
                    # Read privilege mode (MISCREG_PRV) for FUPool CSR
                    # legality check (RiscvISA.validate_csr_access_for_prv).
                    # MISCREG_PRV is stored at MISCREG_PRV_KEY, not key 1
                    # (key 1 = fflags 0x001, FP CSR).
                    inst.priv_mode = s.csr_read(_tid, MISCREG_PRV_KEY)
                    # Plan-set 2026-08-21 bad5: capture mstatus.TVM (bit 20)
                    # and mstatus.TSR (bit 22) at Execute time so FUPool's
                    # post-compute block can raise the S-mode TVM conditional
                    # illegal-instruction trap for satp (CSR 0x180) reads/
                    # writes (RISC-V priv §3.1.6.1). Single csr_read(0x300) —
                    # extract both bits, no extra CSR read port.
                    _mstatus_csr = s.csr_read(_tid, 0x300)
                    inst.mstatus_tvm = (_mstatus_csr >> 20) & 0x1
                    inst.mstatus_tsr = (_mstatus_csr >> 22) & 0x1
                    # F3 (plan-set 2026-11-18 P4, grill Q4): also stamp
                    # mstatus.FS for CSR ops — FUPool's FS=Off check now
                    # covers fcsr/fflags/frm accesses (0x001/0x002/0x003,
                    # Spike verify_permissions/require_fp parity), reusing
                    # the SAME mstatus_fs stamp the IsFloating block below
                    # uses.  Single _mstatus_csr read, no extra CSR read.
                    inst.mstatus_fs = (_mstatus_csr >> 13) & 0x3

            # cm.jt / cm.jalt (Zcmt table jumps): read the JVT
            # CSR (0x017) at Execute time so FUPool's compute
            # forms the table-entry address from the real base
            # - the csr_val rail above, class-gated on the two
            # cm classes (their categories JUMP_CJ / JUMP_JALR
            # are shared with C_j / C_jalr / Jalr, whose
            # computes ignore this operand). Unstamped, jvt
            # defaults 0 in every land and the jump silently
            # targets the table at base 0.
            if inst is not None and inst.pyisa_class in ("Cm_jt", "Cm_jalt"):
                if s.csr_read.method is not None:
                    _tid = inst.tid
                    inst.jvt = s.csr_read(_tid, 0x017)

            # V-2.6: vl/vtype stamps -- the two categories whose
            # dialect arms read snap.old_vl/old_vtype (the
            # vec-LSU arms since V-3a). vsetvl
            # routes to the Int cluster and never passes
            # ReadOperandVectorCL, so the stamp lives here in
            # the base: one site serving both consumers (vsetvl
            # via Int RO, VV via Vector RO, both inherit this
            # up_process). Committed state only -- program order
            # against younger readers is guaranteed by vsetvl's
            # serialize-after squash (Decode's mark), not by
            # this timing. Extension rule: any category whose
            # dialect arm starts reading these fields joins
            # this gate in the same landing that admits it
            # (the V-3/V-4 families) -- not stamped
            # speculatively before then.
            if inst is not None and inst.category in (
                "VEC_ALU_VV",
                "SYSTEM_VSETVL",
                "VEC_LSU_UNIT_STRIDE_LOAD",
                "VEC_LSU_UNIT_STRIDE_STORE",
            ):
                if s.csr_read.method is not None:
                    _tid = inst.tid
                    inst.old_vl = s.csr_read(_tid, 0xC20)
                    inst.old_vtype = s.csr_read(_tid, 0xC21)

            # mstatus.FS for floating-point ops (plan-set 2026-08-12 FS-trap
            # gap): read mstatus.FS bits [14:13] at Execute time so FUPool's
            # up_execute can raise an illegal-instruction trap when FS=OFF
            # (RISC-V unpriv §8.1). Mirror the inst.priv_mode pattern above.
            # Gate to IsFloating (covers LSU_FLOAT_STORE/LSU_FLOAT_LOAD and
            # all FPU_* categories) so non-FP instructions never get the
            # attribute — FUPool's check relies on the getattr default.
            if inst is not None and inst.is_floating:
                if s.csr_read.method is not None:
                    _tid = inst.tid
                    inst.mstatus_fs = (s.csr_read(_tid, 0x300) >> 13) & 0x3

            # R6: stamp the raw-read marker for the FMV.X family. These
            # are raw bit transfers (not FP reads), so FUPool must not
            # apply D8 NaN-box unboxing to their source. Class identity
            # via the snapshot's pyisa_class name -- no mnemonic
            # matching -- and the marker defaults OFF (InstSnapshot
            # declares fp_raw_read = False).
            # S-B (seam program) NAMED BEHAVIOR FIX: the previous
            # form tested the snapshot with isinstance() against
            # the pyisa classes, which is always False for a
            # snapshot — the marker was dead, and FUPool applied
            # the D8 NaN-box unboxing to FMV.X sources. The name
            # check ACTIVATES the marker, per the R6 intent above.
            if inst is not None and inst.category == "FPU_FLOAT_TO_INT":
                inst.fp_raw_read = inst.pyisa_class in (
                    "Fmv_x_h",
                    "Fmv_x_w",
                    "Fmv_x_d",
                )

            # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: pre-read
            # misa.C for control-flow instructions (branches/jumps/calls/
            # returns) so FUPool can raise the instruction-address-misaligned
            # fault when a branch/jump resolves to a 2-mod-4 target while
            # IALIGN=32 (misa.C == 0). Mirror the mstatus_fs / priv_mode
            # patterns. FUPool reads inst.misa_c via getattr default 1.
            # (MRET's own pre-read lives in the SYSTEM_PRIV block above.)
            if inst is not None and inst.is_control:
                if s.csr_read.method is not None:
                    _tid = inst.tid
                    inst.misa_c = (s.csr_read(_tid, 0x301) >> 2) & 0x1

            # Build WBInfo from Instruction object (D1)
            # R_FV04: no ListComp — use explicit loop with pre-allocated array.
            num_dest = inst.num_dest_regs if inst else 0
            _dest_phys_reg = [0] * s.cfg_max_dest_regs
            for d in range(s.cfg_max_dest_regs):
                if d >= num_dest:
                    break
                _dest_phys_reg[d] = inst.phys_dest_reg[d].flat_index
            # cl_check: allow=R32
            wbinfo = WBInfo(dest_phys_reg=_dest_phys_reg)
            # Populate CSR/flags fields from instruction object
            if inst:
                wbinfo.csr_num = inst.csr_num
                wbinfo.csr_write_valid = inst.csr_write_valid
                wbinfo.flags = inst.flags
                # CSR instructions: decode csr_num from machInst if not
                # already set, and always set csr_write_valid=True.
                # CSRRW/CSRRS/CSRRC/CSRRWI/CSRRSI/CSRRCI have category='CSR'.
                # BUGFIX: previously csr_write_valid was only set when
                # csr_num was 0 (not yet decoded). If the decoder already
                # set csr_num but not csr_write_valid, the CSR write was
                # silently skipped.
                if inst.category == "CSR":
                    raw_mach = inst.mach_inst
                    if not wbinfo.csr_num and raw_mach is not None:
                        wbinfo.csr_num = (raw_mach >> 20) & 0xFFF
                    # Spec (unpriv): CSRRS/CSRRC with rs1=x0 and
                    # CSRRSI/CSRRCI with uimm=0 do NOT write the CSR;
                    # they are read-only forms. pyisa's execute()
                    # derives the same predicate (csr_write_valid =
                    # RS1(machInst) != 0) but execute() runs after
                    # this stage, so decode it from the encoding
                    # here: funct3 010/011/110/111 write iff
                    # bits[19:15] != 0; CSRRW/CSRRWI (001/101) always
                    # write. Previously every CSR instruction issued
                    # a commit-time write carrying the computed RMW
                    # value (old|0 resp. old&~0) -- value-invisible
                    # for storage CSRs, but it rebased the CL-5
                    # counters (mcycle/minstret) on every read.
                    if raw_mach is None:
                        wbinfo.csr_write_valid = True
                    elif ((raw_mach >> 12) & 0x7) in (0b010, 0b011, 0b110, 0b111):
                        wbinfo.csr_write_valid = ((raw_mach >> 15) & 0x1F) != 0
                    else:
                        wbinfo.csr_write_valid = True
                # ADR 0033 §10: stamp cluster_id + iq_local_id from inst
                # (set at Dispatch per ADR 0033 §1; both are declared
                # InstSnapshot fields, so direct access is exact).
                wbinfo.cluster_id = inst.cluster_id
                wbinfo.iq_local_id = inst.iq_local_id

            # Notify WriteBack
            s.ro_inst_issued(inst.tid)

            # P1 (plan-set 2026-09-05): ROB slot index carried from the IQ
            # issue bundle (rob_idx/alloc_no/sre_id are declared fields
            # of both the issue req and the FU operand req). Copied onto
            # the FU operand / direct complete bundles so the ROB update
            # matches on rob_idx.
            _rob_idx = req.rob_idx
            # P7: alloc position (mirrors _rob_idx's fallback chain).
            _alloc_no = req.alloc_no
            # SRE-cancel: SRE id (mirrors the _alloc_no fallback chain).
            _sre_id = req.sre_id

            # direct_complete: short-circuit for NoNeedFU / pre-exec fault /
            # predicate-false (bypasses FUPool compute).
            # NOT for squashed instructions (those go through FUPool with
            # squashed=True per the lazy squash design).
            fu_idx = req.fu_idx
            fault = inst.fault if inst and inst.fault else None
            predicate = inst.predicate if inst else True

            if fu_idx == P.NoNeedFU or (fault is not None) or (not predicate):
                # Short-circuit: fire direct_complete instead of fu_operand
                # R3a (2026-08-14, plan-set rv64vv): a pre-exec fetch fault
                # carries mtval = the faulting PC (Spike mmu.cc:64 → mtval=virt;
                # Rob_insert DECISION 1 already falls back to entry.pc).  Fill
                # fault_info so WriteBack's F3 path (write_back_cl.py:787-805)
                # forwards the fault_addr instead of the legacy
                # actual_target=0 zeroing mtval.
                # Step-4 (mtval): the forwarded addr is the DETECTOR-STAMPED
                # tval whenever one was stamped (Dispatch threads
                # ri_inst_fault_addr -> inst.fault_addr for every fd/ri-routed
                # pre-exec fault): the faulting VA for fetch faults, and the
                # zero-extended insn encoding for the decode-legality cause-2
                # fault, whose PC-valued tval was the step-4 defect.  The
                # dispatch malformed-mem-size illegal stamps its encoding
                # the same way (step-4b).  inst.pc remains only as the
                # fallback for pre-exec faults stamped without a tval,
                # preserving their delivered tval exactly.
                # R32: construction moved to _make_direct_complete_bundle
                # (construct-local helper).
                bundle = s._make_direct_complete_bundle(
                    inst, _rob_idx, wbinfo, fault, _sre_id
                )
                s.direct_complete(bundle)
                # plan-set 2026-08-23 Problem 2, Route A (completion-guarantee):
                # this issued in-transit entry completes via direct_complete
                # (NoNeedFU / pre-exec fault / predicate-false) and hence bypasses
                # FUPool, so FUPool's fu_real_complete — the SOLE IQ dealloc
                # (ADR 0033 §9) — will never fire for it; its IQ slot would leak
                # (e.g. a wrong-path entry dropped in ReadOperand's in-transit
                # buffer by ic_squash before FUPool computed a bundle). Fire
                # fu_real_complete here (via completion_done wired to
                # s.iq.fu_real_complete in IEWCL) to release the slot exactly
                # once. Idempotent: the IQ cluster's _fu_real_complete_method
                # deallocs only if the slot is still valid, so a redundant fire
                # on a reused/already-leaked slot is a no-op.
                # completion_done is always connected (IEW wires
                # it to s.iq.fu_real_complete for every cluster),
                # so fire it directly.
                s.completion_done(
                    wbinfo.cluster_id, wbinfo.iq_local_id
                )
                # CL 5-layer: signal clear to @update_ff (preserves 1-tick latency)
                s._pending_fromiq_clear = True
                return

            # Pack hook: the Vector cluster repacks a VV
            # instruction's sources into the dialect's lane
            # layout here; every other cluster's hook is the
            # identity (see construct).
            operands, num_src = s._pack_operands(inst, operands, num_src)

            # Handoff: ask routing hook whether to send to fu_operand.
            # ReadOperandMemCL overrides _route_handoff to intercept STD
            # and route to LSQ execute_store_data instead.
            if s._route_handoff(req, wbinfo, operands, num_src):
                # cl_check: allow=R32
                fu_req = FUOperandReq(
                    valid=True,
                    inst=inst,
                    operands_data=operands[:num_src],
                    op_class=inst.op_class if inst else "No_OpClass",
                    seqnum=inst.seqnum if inst else 0,
                    dest_count=inst.num_dest_regs if inst else 0,
                    fu_idx=req.fu_idx,
                    squashed=req.squashed,
                    uop_type=req.uop_type,  # ADR 0030
                    lq_idx=req.lq_idx,  # ADR 0030
                    sq_idx=req.sq_idx,  # ADR 0030
                    rob_idx=_rob_idx,  # P1: ROB slot identity
                    alloc_no=_alloc_no,  # P7: alloc position
                    sre_id=_sre_id,  # SRE-cancel: epoch id
                    wbinfo=wbinfo,
                )
                s.fu_operand(fu_req)

            # CL 5-layer: signal clear to @update_ff (preserves 1-tick latency)
            s._pending_fromiq_clear = True

        s.up_process = up_process

        # --- Constraints ---
        # fromIQ stores pending_fromiq (pending buffer). up_process reads
        # state_fromiq (committed by @update_ff). No constraint needed
        # between them — they operate on different variables in different
        # phases (@update_ff commits pending_fromiq → state_fromiq before
        # @update_once runs).
        # No constraint needed: fromIQ and up_process operate on different
        # variables in different phases.

        # --- Layer 5: @update_ff - commit pending fromIQ -> state ---
        @update_ff
        def up_commit():
            if s.reset:
                s.state_fromiq = _make_fromiq_slot()
                s.pending_fromiq = _make_fromiq_slot()
                s._pending_fromiq_clear = False
            else:
                # CL 5-layer pattern: if @update_once signaled clear
                # (processed the previous state_fromiq), clear state first.
                if s._pending_fromiq_clear:
                    s.state_fromiq = None
                    s._pending_fromiq_clear = False
                # Commit new pending request to state (overwrites None
                # if a new req arrived; preserves None if no new req).
                if s.pending_fromiq is not None:
                    s.state_fromiq = s.pending_fromiq
                    s.pending_fromiq = None

        s.up_commit = up_commit

        # --- Constraints ---
        # ic_squash (Layer 1) modifies state_fromiq.squashed / pending_fromiq.squashed.
        # up_process (Layer 2-4) reads state_fromiq (including .squashed field).
        # Constraint ensures ic_squash runs before up_process so that
        # squashed=True marking is visible when up_process reads state_fromiq.
        s.add_constraints(
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
        )

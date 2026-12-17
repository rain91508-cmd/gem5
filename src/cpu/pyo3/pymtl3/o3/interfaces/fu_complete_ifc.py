"""FUPool → WriteBack completion bundle interface.

Spec reference: FUPool_Block_Spec.md §1.2 (fu_complete), §1.3 (ro_inst_executed).
ADR 0014: Completion overflow FIFO lives in WriteBack (not FUPool) — FUPool
fires all completions per cycle without internal buffering.

The fu_complete CallerIfcCL takes a FUCompleteBundle dataclass. Each field
corresponds to a signal in the spec §1.2 table. The bundle is the single
completion output port from FUPool to WriteBack (ADR 0009).

pyisa ADR 0002 refinement (2026-07-05):
  - trap_detect/trap_type/trap_cause REMOVED (unconditional trap TYPE comes
    from op_class read by Commit from the Instruction object).
  - fault_detect/fault_type ADDED (operand-dependent faults from compute()).
  - branch_mispredict ADDED (FUPool Branch cluster compares actual vs. predicted).
"""

from dataclasses import (
    dataclass,
    field,
)
from typing import (
    TYPE_CHECKING,
    Any,
    Dict,
    List,
    Optional,
)

from .compute_result_ifc import VecValue
from .iq_issue_ifc import MemUopType
from .types import FaultInfo, TrapUpdateSet


@dataclass
class FUDestResult:
    """Per-destination result entry (Spec §1.2 fu_complete_result_data).

    Each destination register of a completing instruction carries its own
    {valid, data} pair. For single-dest instructions, only result_data[0]
    is valid. For multi-dest (AMO, branch-with-link), multiple entries valid.

    Fields:
        valid:  asserted when this dest slot carries a valid result.
        data:   the result value to write to PhysRegFile[dest_phys_reg].
    """

    valid: bool = False
    data: VecValue = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"valid": bool(self.valid), "data": int(self.data)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FUDestResult":
        return cls(valid=d.get("valid", False), data=d.get("data", 0))


@dataclass
class WBInfo:
    """WriteBack info bundle (ADR 0025 — minimal; ADR 0033 §10 extension).

    Carries fields needed by WriteBack that are NOT on FUCompleteBundle.
    Populated by ReadOperand at dispatch time and forwarded through FUPool.

    ADR 0025 rationale: instead of holding an instruction object reference
    (which may be removed), ReadOperand reads necessary info and passes it
    to FU/LSQ. WBInfo travels with the completion bundle.

    ADR 0033 §10 extension: cluster_id + iq_local_id added so FU/LSQ can
    fire fu_real_complete(cluster_id, iq_local_id) to the IQ parent for
    deallocate + wakeup broadcast (replaces legacy wb_complete / wb_wake_destreg).
    Populated by ReadOperand from inst.cluster_id / inst.iq_local_id (set at
    Dispatch per ADR 0033 §1).

    Fields:
        dest_phys_reg:   array of physical register flat indices
                         (MaxDestRegs entries). Valid entries determined by
                         FUCompleteBundle.dest_count.
        flags:           instruction flags (is_atomic, is_store, etc.)
        csr_num:         CSR address (valid when csr_write_valid=True)
        csr_write_valid: True if this instruction writes a CSR
        new_csr_val:     new value to write to the CSR (populated by FUPool
                         after compute from ExtractedResult.new_csr_val).
                         WriteBack fires wb_csr_write(csr_num, new_csr_val).
                         NOTE: this is distinct from result_data[0].data,
                         which holds the OLD CSR value for the rd register
                         write (CSR semantics: rd = old CSR value,
                         CSR[csr_num] = rs1/computed new value).
        cluster_id:      ADR 0033 §10 — producing instruction's cluster
                         (0=Int, 1=Float, 2=Branch, 3=Vector, 4=Mem).
                         Used by FU/LSQ to fire fu_real_complete(cluster_id,
                         iq_local_id) → IQ parent → producing cluster.
        iq_local_id:     ADR 0033 §10 — producing instruction's local index
                         within its cluster's IQ. Paired with cluster_id
                         for fu_real_complete routing.
    """

    dest_phys_reg: List[int] = field(
        default_factory=lambda: [0, 0]  # MaxDestRegs
    )
    flags: int = 0
    csr_num: int = 0
    csr_write_valid: bool = False
    new_csr_val: int = 0
    # ADR 0033 §10: cluster routing for fu_real_complete
    cluster_id: int = 0
    iq_local_id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dest_phys_reg": list(self.dest_phys_reg),
            "flags": int(self.flags),
            "csr_num": int(self.csr_num),
            "csr_write_valid": bool(self.csr_write_valid),
            "new_csr_val": int(self.new_csr_val),
            "cluster_id": int(self.cluster_id),
            "iq_local_id": int(self.iq_local_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "WBInfo":
        return cls(
            dest_phys_reg=list(d.get("dest_phys_reg", [0, 0])),
            flags=d.get("flags", 0),
            csr_num=d.get("csr_num", 0),
            csr_write_valid=d.get("csr_write_valid", False),
            new_csr_val=d.get("new_csr_val", 0),
            cluster_id=d.get("cluster_id", 0),
            iq_local_id=d.get("iq_local_id", 0),
        )


@dataclass
class FUCompleteBundle:
    """FUPool → WriteBack completion bundle (Spec §1.2, ADR 0009/0014/0025).

    FUPool fires this bundle via the fu_complete CallerIfcCL when an FU's
    shift-register reaches completion (tail stage shifts out). WriteBack
    processes the bundle directly (ADR 0025: no-CAM — WBInfo carries
    dest_phys_reg), writes result_data to PhysRegFile, and signals IQ
    via wb_wake_seqnum.

    Fields:
        valid:            completion valid (FU finished compute).
        seqnum:           SeqNum of completing instruction.
        tid:              Thread ID (ADR 0025 — for per-thread counter decrement).
        squashed:         squashed-bypass flag (pyisa ADR 0002). When True,
                          WriteBack skips PhysRegFile write but still calls
                          wakeDependents.
        result_data:      arrayed per-dest results (MaxDestRegs entries).
        dest_count:       number of valid result_data entries.
        eff_addr:         effective address (Mem cluster only; zero otherwise).
        fault_detect:     operand-dependent fault detected by compute().
        fault_type:       fault category enum (valid when fault_detect=True).
        branch_taken:     actual branch direction (Branch cluster only).
        branch_mispredict: FUPool computed mispredict (actual vs. predicted).
        actual_target:    resolved branch/jump target PC (= Result.new_npc).
        decr_wb_outstanding: ADR 0025 — bit to decrement IQ wbOutstanding counter.
                          Set by FUPool at completion (op_latency > 1); LSQ and
                          direct_complete always set 0.
        wbinfo:           ADR 0025 — WBInfo sub-bundle carrying dest_phys_reg,
                          flags, csr_num, csr_write_valid. Populated by
                          ReadOperand at dispatch, forwarded through FUPool.

    Don't-care when squashed=True: result_data, eff_addr, fault_*, branch_*,
    actual_target (WriteBack skips these for squashed completions).
    """

    valid: bool = False
    seqnum: int = 0
    tid: int = 0
    # P1 (plan-set 2026-09-05): ROB slot index of the completing instruction.
    # Identity key for the ROB wb_rob_update match (replaces seqnum equality);
    # seqnum stays populated as a diagnostic/trace payload.
    rob_idx: int = 0
    # P7: the instruction's alloc position (mirrors rob_idx threading) —
    # FU/WB squash-window range checks compare positions, not seqnums.
    alloc_no: int = 0
    # SRE-cancel: the instruction's SRE id, carried to the commit guard.
    sre_id: int = -1
    squashed: bool = False
    result_data: List[FUDestResult] = field(
        default_factory=lambda: [
            FUDestResult() for _ in range(2)
        ]  # MaxDestRegs
    )
    dest_count: int = 0
    eff_addr: int = 0
    fault_detect: bool = False
    fault_type: int = 0
    branch_taken: bool = False
    branch_mispredict: bool = False
    actual_target: int = 0
    # ADR-0048 P2.2: "this completion is a branch", stamped from the OP CLASS at
    # the FUPool.  `branch_taken`/`actual_target` cannot answer it: a conditional
    # that resolves not-taken with a zero target is indistinguishable from a
    # non-branch on those two fields, and it is precisely the case the predictor
    # must now train on.
    is_branch: bool = False
    decr_wb_outstanding: bool = False
    # DECISION 1 (2026-08-13): full fault descriptor for memory faults
    # (mcause/mtval/mtval2/mtinst).  The LSQ path populates it from the
    # translate_result fault descriptor; FUPool leaves it empty and WriteBack
    # falls back to fault_type/actual_target for non-memory faults.
    fault_info: "FaultInfo" = field(default_factory=FaultInfo)
    # Revision 6a-2 (2026-08-29): store-conditional marker carried from
    # LSQExecuteRespBundle (set by to_fu_complete_bundle and the SQ bypass
    # fire site) so WriteBack can key its can_commit skip on it — an SC's
    # FU-result path (the executed-time store bypass, dest_count=0) sets NO
    # can_commit; the SC's ROB completion comes from its SQ writeback ack
    # (the dest-writing load vehicle, dest_count=1).
    is_sc: bool = False
    # CL-3 fix (2026-11-28): True ONLY for an SC's executed-time store
    # bypass (an LSQExecuteRespBundle from create_store_bypass, stamped
    # by to_fu_complete_bundle from the resp's own dest_count==0).
    # WriteBack's can_commit skip keys on this bit, not on dest_count:
    # an SC completion vehicle (SQ writeback ack or SC-failure
    # fast-complete) whose dest was discarded at Decode converts with
    # dest_count=0 yet MUST mark its ROB entry — keying the skip on
    # dest_count==0 suppressed exactly those completions and wedged a
    # dest-less SC at the ROB head.
    sc_bypass: bool = False
    # ADR 0040: the CSR SFU's trap/return redirect PC. For exceptions
    # (ECALL/EBREAK/illegal) this is the mode-aware trap vector target
    # (mtvec/stvec base + 4*cause for vectored mode); for return-from-trap
    # (MRET/SRET/MNRET) it is 0 — Commit redirects to the ROB FaultInfo's
    # fault_addr (mepc/sepc) instead. WriteBack forwards it into the ROB
    # FaultInfo.fault_addr for the exception case so Commit's existing
    # trap redirect (mtvec) works without a CSR read at Commit.
    trap_redirect: int = 0
    # ADR 0030: Mem micro-op routing info for FUPool->LSQ direct eff_addr.
    # Copied from FUOperandReq by FUPool at compute-latch time. Used by
    # up_fire_completions to fire fu_complete_lsq_load/store.
    uop_type: Optional["MemUopType"] = None
    lq_idx: int = -1
    sq_idx: int = -1
    wbinfo: "WBInfo" = field(default_factory=WBInfo)
    # D3: IEEE-754 FPU exception flags (NV/DZ/OF/UF/NX) raised by the FPU
    # compute (ExtractedResult.flags, copied by FUPool). WriteBack OR-accrues
    # them into CSRFile fcsr.fflags (CSR 0x001). Top-level (not on WBInfo)
    # because it is a COMPUTE result, unlike WBInfo's dispatch-time metadata.
    fp_flags: int = 0
    # ADR 0040 §4 (FINAL DESIGN, user-grilled 2026-08-21): the per-CSR
    # trap/return update set computed by the FUPool
    # at EXECUTE time (mirroring pyisa do_mret/do_sret/do_ecall) but NEVER
    # applied there. Carried FUPool → WB → ROB, and applied by Commit at
    # the ROB head via csr_file.trap_write(tid, updates) — Mechanism 1 (SFU
    # commit update: priv/mstatus for mret/sret/mnret; mcause/mepc for
    # ecall/wfi) and Mechanism 2 (fault-taken update: mcause/mepc/mtval/
    # priv for ANY faulted instruction, incl. a wrong-path c.unimp whose
    # fault is only taken if it survives to the head). None = no update.
    # F2: the fixed-shape TrapUpdateSet record (values/present indexed
    # by TRAP_WRITE_KEYS position) replaces the dict form.
    trap_updates: Optional[TrapUpdateSet] = None
    # V-3b: the vec-LSU list payload (categories
    # VEC_LSU_UNIT_STRIDE_LOAD / _STORE), stashed by FUPool
    # from the raw ComputeResult at compute-latch time - the
    # lists route from ComputeResult (ExtractedResult is NOT
    # widened; the seam-era extractors' eff_addr[0] shape
    # stays for every other consumer).  up_fire_completions'
    # vec branch fires fu_complete_lsq_vec_load / _store
    # from these fields.  vec_elem_size is the uniform
    # element size (the ComputeResult's elem_sizes[0]).
    # Defaulted empty/0 for all other categories.
    vec_eff_addrs: List[int] = field(default_factory=list)
    vec_store_data: List[int] = field(default_factory=list)
    vec_elem_size: int = 0
    # The category bit itself: a vl=0 vec bundle carries
    # empty lists and vec_elem_size 0, so the fire branch
    # keys on this, not on a value-derived shape.
    vec_is_lsu: bool = False
    # V-5b: the old vd value for a vec-LSU load, latched by
    # FUPool from the RO-Mem pack's lanes 6..7; the fire
    # branch moves it onto VecLsuPayload.old_vd and the LSQ
    # walker seeds its assembly from it (the uncovered
    # elements of a partially-covering load survive).
    # Typed VecValue (Int[128] in the compiled mirror): the
    # value IS a full vector register.  An earlier design note
    # typed it int on the ground that the lane assembly could
    # not feed Int[128]; that objection is answered by the
    # cast-led assembly (lanes masked BEFORE widening -
    # vector_walker_pricing.md S2.4, probe-verified), and the
    # int form silently corrupted the seed's high half in the
    # compiled core (lane7 << 64 collapses in int64).
    vec_old_vd: VecValue = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "seqnum": int(self.seqnum),
            "tid": int(self.tid),
            "rob_idx": int(self.rob_idx),
            "alloc_no": int(self.alloc_no),
            "sre_id": int(self.sre_id),
            "squashed": bool(self.squashed),
            "result_data": [r.to_dict() for r in self.result_data],
            "dest_count": int(self.dest_count),
            "eff_addr": int(self.eff_addr),
            "fault_detect": bool(self.fault_detect),
            "fault_type": int(self.fault_type),
            "branch_taken": bool(self.branch_taken),
            "branch_mispredict": bool(self.branch_mispredict),
            "actual_target": int(self.actual_target),
            "decr_wb_outstanding": bool(self.decr_wb_outstanding),
            "uop_type": (
                self.uop_type.name if self.uop_type is not None else None
            ),
            "lq_idx": int(self.lq_idx),
            "sq_idx": int(self.sq_idx),
            "wbinfo": self.wbinfo.to_dict(),
            "fp_flags": int(self.fp_flags),
            "is_sc": bool(self.is_sc),
            "sc_bypass": bool(self.sc_bypass),
            "fault_info": self.fault_info.to_dict(),
            "trap_updates": (
                self.trap_updates.to_dict()
                if self.trap_updates is not None
                else None
            ),
            "vec_eff_addrs": list(self.vec_eff_addrs),
            "vec_store_data": list(self.vec_store_data),
            "vec_elem_size": int(self.vec_elem_size),
            "vec_is_lsu": bool(self.vec_is_lsu),
            "vec_old_vd": int(self.vec_old_vd),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FUCompleteBundle":
        # D1 audit: uop_type was serialized by NAME in to_dict but dropped
        # here (set to None), so a round-trip lost the ADR 0030 memory-uop
        # routing.  Restore it by name so the round-trip is lossless.
        _uop = d.get("uop_type", None)
        if isinstance(_uop, str):
            from .iq_issue_ifc import MemUopType

            if _uop.startswith("MemUopType."):
                _uop = _uop.split(".", 1)[1]
            try:
                _uop = MemUopType[_uop]
            except KeyError:
                _uop = None
        return cls(
            valid=d.get("valid", False),
            seqnum=d.get("seqnum", 0),
            tid=d.get("tid", 0),
            rob_idx=d.get("rob_idx", 0),
            alloc_no=d.get("alloc_no", 0),
            sre_id=d.get("sre_id", -1),
            squashed=d.get("squashed", False),
            result_data=[
                FUDestResult.from_dict(r)
                for r in d.get("result_data", [FUDestResult().to_dict()] * 2)
            ],
            dest_count=d.get("dest_count", 0),
            eff_addr=d.get("eff_addr", 0),
            fault_detect=d.get("fault_detect", False),
            fault_type=d.get("fault_type", 0),
            branch_taken=d.get("branch_taken", False),
            branch_mispredict=d.get("branch_mispredict", False),
            is_branch=d.get("is_branch", False),
            actual_target=d.get("actual_target", 0),
            decr_wb_outstanding=d.get("decr_wb_outstanding", False),
            uop_type=_uop,
            lq_idx=d.get("lq_idx", -1),
            sq_idx=d.get("sq_idx", -1),
            wbinfo=WBInfo.from_dict(d.get("wbinfo", {})),
            fp_flags=d.get("fp_flags", 0),
            is_sc=bool(d.get("is_sc", False)),
            sc_bypass=bool(d.get("sc_bypass", False)),
            fault_info=FaultInfo.from_dict(d.get("fault_info", {})),
            trap_updates=(
                TrapUpdateSet.from_dict(d["trap_updates"])
                if d.get("trap_updates")
                else None
            ),
            vec_eff_addrs=list(d.get("vec_eff_addrs", [])),
            vec_store_data=list(d.get("vec_store_data", [])),
            vec_elem_size=d.get("vec_elem_size", 0),
            vec_is_lsu=d.get("vec_is_lsu", False),
            vec_old_vd=d.get("vec_old_vd", 0),
        )


@dataclass
class VecLsuPayload:
    """V-3b: the vec-LSU list payload for the
    fu_complete_lsq_vec_load / _store fire chain
    (FUPool -> LSQParent.execute_vec_load / _store ->
    SQStore.set_vec_payload).  A dataclass, not bare
    List[int] callee arguments: the translator's export
    ABI represents it as a struct (the FUCompleteBundle
    precedent - lists ride inside bundles), and buffered
    slot fields holding its fields type determinably.
    store_data is empty for loads."""

    # The list defaults carry the compiled mirror's
    # capacity (the FUOperandReq.operands_data precedent):
    # VLMAX = VLEN / 8 = 16 elements at the widest count
    # (sew=8); a bare default_factory=list has capacity 0
    # and the export ABI cannot represent the field.
    eff_addrs: List[int] = field(
        default_factory=lambda: [0] * 16)
    elem_size: int = 0
    store_data: List[int] = field(
        default_factory=lambda: [0] * 16)
    # V-5b: the old vd value (loads only): the walker's
    # assembly seed. 0 for stores. Typed VecValue (see
    # FUCompleteBundle.vec_old_vd).
    old_vd: VecValue = 0


@dataclass
class LSQExecuteRespBundle:
    """LSQ → WriteBack execution response (Spec §1.2, ADR 0007/0025/0033).

    Carries load/store/AMO/SC execution results from the LSQ. Loads are
    async (D-Cache response latency); stores/AMO are combinational at
    execute; SC failure schedules a deferred WritebackEvent.

    WriteBack converts this to FUCompleteBundle format and processes it
    through the same up_process path. The result field maps to
    result_data[0] for loads/AMOs/SCs (dest_count=1); stores have
    dest_count=0 (no register write).

    ADR 0033 §10: cluster_id + iq_local_id added at the bundle top level
    (NOT just on wbinfo) so the LSQ can fire fu_real_complete(cluster_id,
    iq_local_id) directly to the IQ parent for LDA deallocate + wakeup
    broadcast (per §9 Memory-Op Entry Lifecycle — LDA's IQ entry survives
    until LSQ fires fu_real_complete). The LSQ stamps these from the LQ
    entry, which carries them from Dispatch → ReadOperand → FUPool
    fu_complete_lsq_load → LSQ execute_load.

    Fields:
        valid:      execute response valid
        seqnum:     SeqNum of completing memory instruction
        tid:        Thread ID (ADR 0025 — for per-thread counter decrement)
        result:     Load data / AMO old value / SC result bit (1=success)
        is_sc:      1 = store-conditional result (routes to SC datapath)
        is_async:   1 = async (load D-Cache resp / SC failure)
        squashed:   squashed-bypass flag
        dest_count: 1 for load/AMO/SC, 0 for store (the load-class marker;
                    the EFFECTIVE count WriteBack applies is derived from
                    dest_valid in to_fu_complete_bundle)
        dest_valid: ACT4 x0-poison fix (plan-set 2026-11-24, ruled (a)
                    2026-11-25) — True iff the completing instruction has a
                    real destination register (its dest was NOT discarded
                    at Decode, e.g. `ld x0`).  A dest-less load/AMO/SC still
                    fires this resp (ROB completion / fault / retire are
                    unchanged) but WriteBack derives dest_count=0 from
                    dest_valid=False, so no rf_write targets the phys field
                    (which is don't-care then — never a defaulted 0, which
                    is x0's fixed phys reg).
        wbinfo:     ADR 0025 — WBInfo sub-bundle (dest_phys_reg, flags, etc.)
        cluster_id:     ADR 0033 §10 — producing LDA's cluster (=4 Mem)
        iq_local_id:    ADR 0033 §10 — producing LDA's local index in Mem IQ
    """

    valid: bool = False
    seqnum: int = 0
    tid: int = 0
    # P1 (plan-set 2026-09-05): ROB slot index of the completing memory
    # instruction (carried from the LQ/SQ entry) so WriteBack's ROB update
    # can key the match on rob_idx.
    rob_idx: int = 0
    # P7: the instruction's alloc position (mirrors rob_idx threading).
    alloc_no: int = 0
    result: int = 0
    # Split vector-completion channel (a2; the ComputeResult
    # precedent - the wide value stays OUT of the scalar dest
    # channel above, which is i64): a vector load's assembled
    # register rides vec_result, stamped by
    # LSQParentCL._vec_load_complete with vec_result_valid;
    # to_fu_complete_bundle prefers it over result when set.
    # Scalar loads/AMO/SC never set it.
    vec_result: VecValue = 0
    vec_result_valid: bool = False
    # DECISION 1 (2026-08-13): full fault descriptor (mcause/mtval/...)
    # for translation faults.  Carries fault_addr so mtval is no longer 0
    # (F3) and fault_code for the trap mcause.  WriteBack uses this when
    # fault_valid.  Batch 11 (2026-09-30, G11): the legacy bare-int `fault`
    # field is DELETED (no fallback) -- fault_info is the sole payload.
    fault_info: "FaultInfo" = field(default_factory=FaultInfo)
    is_sc: bool = False
    is_async: bool = False
    squashed: bool = False
    dest_count: int = 0
    # ACT4 x0-poison fix: dest-existence bit (see class docstring).  True
    # for every legacy/store bundle; create_load stamps it from the LQ/SQ
    # entry's dest_valid for load/AMO/SC completions.
    dest_valid: bool = True
    wbinfo: "WBInfo" = field(default_factory=WBInfo)
    # ADR 0033 §10: top-level cluster routing for LSQ-fired fu_real_complete.
    # Mirrored on wbinfo.cluster_id / wbinfo.iq_local_id for WriteBack's
    # narrowed role; the top-level fields are what the LSQ uses to call
    # iq.fu_real_complete(cluster_id, iq_local_id) directly.
    cluster_id: int = 0
    iq_local_id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "seqnum": int(self.seqnum),
            "tid": int(self.tid),
            "rob_idx": int(self.rob_idx),
            "alloc_no": int(self.alloc_no),
            "result": int(self.result),
            "vec_result": int(self.vec_result),
            "vec_result_valid": bool(self.vec_result_valid),
            "fault_info": self.fault_info.to_dict(),
            "is_sc": bool(self.is_sc),
            "is_async": bool(self.is_async),
            "squashed": bool(self.squashed),
            "dest_count": int(self.dest_count),
            "dest_valid": bool(self.dest_valid),
            "wbinfo": self.wbinfo.to_dict(),
            "cluster_id": int(self.cluster_id),
            "iq_local_id": int(self.iq_local_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LSQExecuteRespBundle":
        return cls(
            valid=d.get("valid", False),
            seqnum=d.get("seqnum", 0),
            tid=d.get("tid", 0),
            rob_idx=d.get("rob_idx", 0),
            alloc_no=d.get("alloc_no", 0),
            result=d.get("result", 0),
            vec_result=d.get("vec_result", 0),
            vec_result_valid=d.get("vec_result_valid", False),
            fault_info=FaultInfo.from_dict(d.get("fault_info", {})),
            is_sc=d.get("is_sc", False),
            is_async=d.get("is_async", False),
            squashed=d.get("squashed", False),
            dest_count=d.get("dest_count", 0),
            dest_valid=d.get("dest_valid", True),
            wbinfo=WBInfo.from_dict(d.get("wbinfo", {})),
            cluster_id=d.get("cluster_id", 0),
            iq_local_id=d.get("iq_local_id", 0),
        )

    def to_fu_complete_bundle(self) -> "FUCompleteBundle":
        """Convert to FUCompleteBundle for unified processing in up_process.

        ACT4 x0-poison fix (ruled (a)): the converted bundle's dest_count
        is DERIVED from dest_valid — a dest-less load/AMO/SC completion
        (dest_valid=False) converts with dest_count=0, so WriteBack's
        Phase C performs no rf_write from this resp (the phys field is
        don't-care).  dest_valid=True preserves the class dest_count
        (1 for load/AMO/SC, 0 for store) exactly as before.

        CL-3 fix (2026-11-28): the converted bundle's sc_bypass marks
        ONLY the executed-time store bypass (this resp's own dest_count
        is 0 — the create_store_bypass shape).  Completion vehicles
        (dest_count=1 at this level, whatever dest_valid makes of the
        converted count) carry sc_bypass=False so WriteBack marks
        their ROB entry.
        """
        _eff_dest_count = self.dest_count if self.dest_valid else 0
        bundle = FUCompleteBundle(
            valid=self.valid,
            seqnum=self.seqnum,
            tid=self.tid,
            rob_idx=self.rob_idx,
            squashed=self.squashed,
            dest_count=_eff_dest_count,
            fault_detect=self.fault_info.fault_valid,
            fault_type=self.fault_info.fault_code,
            fault_info=self.fault_info,
            wbinfo=self.wbinfo,
            decr_wb_outstanding=False,  # LSQ always sets 0 per spec
            # Revision 6a-2 (2026-08-29): carry the SC marker through the
            # conversion so WriteBack can key its can_commit skip on it
            # (an SC's FU-result path sets NO can_commit — the SC completes
            # at its SQ writeback ack).
            is_sc=self.is_sc,
            sc_bypass=bool(self.is_sc and self.dest_count == 0),
        )
        # ADR 0033 §10: forward cluster_id + iq_local_id to wbinfo so
        # WriteBack (narrowed role) can route fu_real_complete if needed.
        # The top-level LSQExecuteRespBundle fields remain the LSQ's
        # direct path for fu_real_complete.
        bundle.wbinfo.cluster_id = self.cluster_id
        bundle.wbinfo.iq_local_id = self.iq_local_id
        if _eff_dest_count > 0:
            bundle.result_data[0] = FUDestResult(
                valid=True,
                data=(VecValue(self.vec_result)
                      if self.vec_result_valid
                      else VecValue(self.result)))
        return bundle

    # ------------------------------------------------------------------
    # Factory methods — used by LSQ call sites to construct bundles with
    # correct dest_count / wbinfo.dest_phys_reg for WriteBack.
    # Bug 5 fix: LSQ previously fired lsq_execute_resp(seqnum, data, fault)
    # with 3 positional args, but WriteBack expects an LSQExecuteRespBundle.
    # ------------------------------------------------------------------

    @classmethod
    def create_load(
        cls,
        seqnum,
        tid,
        result,
        dest_phys_reg,
        squashed=False,
        is_async=True,
        is_sc=False,
        cluster_id=0,
        iq_local_id=0,
        fault_info: Optional[FaultInfo] = None,
        rob_idx=0,
        alloc_no=0,
        dest_valid=True,
    ):
        """Factory for load/AMO execute responses (dest_count=1).

        Loads/AMOs write one physical register (dest_count=1) WHEN they
        have a destination.  Even for squashed/predicated bypass, a valid
        dest_phys_reg lets WriteBack call sb_setReg + rf_write for the
        load's destination (ADR 0033 §10 narrowed role: WriteBack no
        longer fires wakeup — that is owned by fu_real_complete → IQ
        internal broadcast_wakeup fanout).

        ACT4 x0-poison fix (ruled (a)): dest_valid=False marks a dest-less
        completion (dest discarded at Decode, e.g. `ld x0`).  The resp
        still fires (completion/fault/retire unchanged) and dest_count
        stays 1 as the load-class marker, but to_fu_complete_bundle
        derives the effective count as 0 from dest_valid, and the LSQ
        completion sites suppress sb_setReg — so the don't-care
        dest_phys_reg is never used as a write target.

        ADR 0033 §10: cluster_id + iq_local_id stamped by the LSQ from the
        LQ entry (which carries them from Dispatch → ReadOperand → FUPool
        fu_complete_lsq_load → LSQ execute_load). The LSQ uses these to
        fire fu_real_complete(cluster_id, iq_local_id) → IQ parent for LDA
        deallocate + wakeup broadcast (per §9 Memory-Op Entry Lifecycle).

        Args:
            seqnum:         SeqNum of completing load
            tid:            Thread ID
            result:         Load data (0 for squashed/predicated bypass)
            fault_info:     DECISION 1 — full FaultInfo descriptor for a
                            translation fault (fault_addr = faulting VA so
                            mtval is no longer 0, F3)
            dest_phys_reg:  Physical register flat index for the destination
            squashed:       True for squashed-bypass / predicated-false path
            is_async:       True for D-Cache response (latency);
                            False for forward hit / translation fault
            is_sc:          True for SC result bit (load returns SC success)
            cluster_id:     ADR 0033 §10 — producing LDA's cluster (default 0)
            iq_local_id:    ADR 0033 §10 — producing LDA's local index (default 0)
        """
        return cls(
            valid=True,
            seqnum=seqnum,
            tid=tid,
            rob_idx=rob_idx,
            alloc_no=alloc_no,
            result=result,
            fault_info=fault_info if fault_info is not None else FaultInfo(),
            is_sc=is_sc,
            is_async=is_async,
            squashed=squashed,
            dest_count=1,
            dest_valid=dest_valid,
            wbinfo=WBInfo(dest_phys_reg=[dest_phys_reg, 0]),
            cluster_id=cluster_id,
            iq_local_id=iq_local_id,
        )

    @classmethod
    def create_store_bypass(
        cls, seqnum, tid, squashed=True, rob_idx=0, alloc_no=0
    ):
        """Factory for store execute responses (dest_count=0).

        Stores do not write a physical register (dest_count=0).  Used for
        the squashed-store bypass path — WriteBack marks the slot processed
        (ADR 0033 §10 narrowed role: no wakeup firing — STA/STD IQ entries
        are deallocated at issue by FUPool's STA/STD fast path).
        """
        return cls(
            valid=True,
            seqnum=seqnum,
            tid=tid,
            rob_idx=rob_idx,
            alloc_no=alloc_no,
            squashed=squashed,
            dest_count=0,
            wbinfo=WBInfo(),
        )

    @classmethod
    def create_store_fault(
        cls, seqnum, tid, fault_info, rob_idx=0, alloc_no=0
    ):
        """Factory for store translation-fault responses (dest_count=0).

        DECISION 1 F2 (2026-08-13): store translation faults were silently
        dropped — the SQ marked the faulted store completed/committed with
        no fault bundle, so the ROB never trapped.  This mirrors the LQ
        `fault_complete` path: the store completes (SQ skips writeback) AND
        the ROB gets the fault via WriteBack → wb_rob_update_fault so
        Commit traps on the store page fault.
        """
        return cls(
            valid=True,
            seqnum=seqnum,
            tid=tid,
            rob_idx=rob_idx,
            alloc_no=alloc_no,
            fault_info=fault_info,
            is_sc=False,
            is_async=False,
            squashed=False,
            dest_count=0,
            wbinfo=WBInfo(),
        )


@dataclass
class ROInstExecutedReq:
    """FUPool → WriteBack ro_inst_executed signal (Spec §1.3).

    Asserted at fu_complete time (Phase B done = executed). Used by
    WriteBack's writeback filter. For non-memory instructions, FUPool
    asserts this; for memory instructions, the LSQ asserts it.

    Fields:
        valid:   executed flag set valid (coincides with fu_complete_valid).
        seqnum:  SeqNum of the executed (Phase-B-complete) instruction.
    """

    valid: bool = False
    seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"valid": bool(self.valid), "seqnum": int(self.seqnum)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROInstExecutedReq":
        return cls(valid=d.get("valid", False), seqnum=d.get("seqnum", 0))

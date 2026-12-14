from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
    Optional,
)

from ..params import O3Params as P
from .types import (
    PhysRegId,
    RegId,
    _u8,
    _u32,
    _u48,
    _u64,
)


@dataclass
class DynInstRename:
    """Dynamic instruction fields for the Rename stage (Section 3.4.2).

    Extends DynInstDecodeRename with source/dest physical mappings,
    scoreboard readiness, serialization, and classification flags needed
    by the Rename block spec.
    """

    # --- Carried from Decode (Section 3.4.2) ---
    ri_inst_seqnum: int = 0  # Global sequence number (from decode)
    ri_inst_tid: int = 0  # Thread ID
    ri_inst_pc: int = 0  # PC
    # --- I6 (plan-set 2026-09-22, Fix 3): `None` = absent ------------------
    # `0` is a LEGAL allocated row index (BasicBlockIdxWidth=8), so it cannot
    # stand for "absent".  `None` is the out-of-band guard (same convention as
    # `bc_commit_bb_idx` in bac_ctrl_ifc.py); it must survive to_dict/from_dict.
    ri_inst_bb_idx: Optional[int] = (
        None  # Basic block index (ROB training anchor) — added 2026-08-16
    )
    ri_inst_num_srcs: int = 0  # Number of source registers
    ri_inst_num_dests: int = 0  # Number of destination registers
    # Machine instruction word (32-bit RISC-V encoding, or 16-bit compressed
    # in the low bits). Carried from Decode's dr_inst_static_opcode so that
    # IEW (Dispatch) can re-decode the real pyisa Instruction object with
    # category/compute() — required to populate the InstSnapshot at the
    # Dispatch funnel (FUPool._build_operands was deleted in V-2.5b).
    # Without this,
    # the only inst reference available to Dispatch is a SimpleNamespace
    # lacking `category`, which breaks FU execution.
    ri_inst_static_opcode: int = 0

    # --- Architectural register IDs ---
    ri_inst_flat_src_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxSrcRegs
    )  # Flattened architectural source register IDs
    ri_inst_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )  # Flattened architectural dest register IDs

    # --- Physical mappings filled by Rename ---
    ri_inst_phys_src_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxSrcRegs
    )  # Physical source register IDs (filled by Rename)
    ri_inst_src_ready: List[bool] = field(
        default_factory=lambda: [False] * P.MaxSrcRegs
    )  # Per-source ready flag from Scoreboard
    ri_inst_phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )  # New physical dest register IDs
    ri_inst_phys_old_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )  # Previous physical dest register IDs (the pre-rename
    # mapping each dest replaced; filled by Rename from the
    # rename response's prev phys regs, V-5b)

    # --- Op class / classification ---
    ri_inst_op_class: int = 0  # Operation class
    ri_inst_is_nop: bool = False  # NOP (bypasses IQ)
    ri_inst_is_load: bool = False  # Load instruction
    ri_inst_is_store: bool = False  # Store instruction
    ri_inst_is_atomic: bool = False  # Atomic instruction
    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for hlv/hsv.
    ri_inst_force_virt: bool = False

    # --- Serialization flags ---
    ri_inst_serialize_before: bool = False  # Serialization before flag
    ri_inst_serialize_after: bool = False  # Serialization after flag
    ri_inst_serialize_before_temporary: bool = (
        False  # Temporary SerializeBefore (from WAW)
    )
    ri_inst_serialize_handled: bool = False  # Serialize flag already handled

    # --- Speculation / barrier flags ---
    ri_inst_is_non_speculative: bool = False  # Non-speculative instruction
    ri_inst_is_barrier: bool = False  # Barrier instruction
    ri_inst_is_store_conditional: bool = False  # Store conditional instruction
    ri_inst_branch_confidence_high: bool = (
        False  # Per-instruction branch confidence (review Q10)
    )
    ri_inst_is_squashed: bool = False  # Squashed instruction flag

    # --- Misc / issue / control ---
    ri_inst_has_misc_dest: bool = False  # Has misc register destination
    ri_inst_can_issue: bool = False  # Can issue flag
    ri_inst_pred_pc: int = 0  # Predicted PC
    ri_inst_size: int = 0  # Instruction size
    ri_inst_fault: int = 0  # Fault code
    # DECISION 1 (F3): faulting VA for a fetch fault (mtval no longer 0).
    ri_inst_fault_addr: int = 0
    # Q31(b) (ruled 2026-11-10): full FaultInfo descriptor tails (mtval2 /
    # mtinst) forwarded to the redirect/trap chain (0/0 on single-stage).
    ri_inst_fault_addr2: int = 0
    ri_inst_fault_inst: int = 0
    # ADR 0034 §4: SRE ID assigned by the ROB at insert time. Threaded
    # through Rename → Dispatch → IQ for the issue-time squash check.
    ri_inst_sre_id: int = 0
    # P1 (plan-set 2026-09-05): ROB slot index assigned by the ROB at insert
    # time, returned in RenameROBInsertResp.rob_idx and threaded through
    # Dispatch → IQ → Execute/FU → WB so completion/recovery messages carry
    # rob_idx as the ROB identity key.
    ri_inst_rob_idx: int = 0
    # P7: the entry's alloc position (running alloc counter from the ROB
    # insert resp) — threaded like rob_idx so downstream range checks
    # (FU/WB/LSQ squash windows) compare positions, not seqnums.
    ri_inst_alloc_no: int = 0
    ri_inst_branch_type: int = 0
    ri_inst_is_uncond: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ri_inst_seqnum": _u48(self.ri_inst_seqnum),
            "ri_inst_tid": self.ri_inst_tid,
            "ri_inst_pc": _u64(self.ri_inst_pc),
            # `_u8(None)` raises; guard before masking (types.py:35).
            "ri_inst_bb_idx": (
                None if self.ri_inst_bb_idx is None else _u8(self.ri_inst_bb_idx)
            ),
            "ri_inst_num_srcs": self.ri_inst_num_srcs,
            "ri_inst_num_dests": self.ri_inst_num_dests,
            "ri_inst_static_opcode": _u32(self.ri_inst_static_opcode),
            "ri_inst_flat_src_reg": [
                r.to_dict() for r in self.ri_inst_flat_src_reg
            ],
            "ri_inst_flat_dest_reg": [
                r.to_dict() for r in self.ri_inst_flat_dest_reg
            ],
            "ri_inst_phys_src_reg": [
                r.to_dict() for r in self.ri_inst_phys_src_reg
            ],
            "ri_inst_src_ready": [bool(v) for v in self.ri_inst_src_ready],
            "ri_inst_phys_dest_reg": [
                r.to_dict() for r in self.ri_inst_phys_dest_reg
            ],
            "ri_inst_phys_old_dest_reg": [
                r.to_dict() for r in self.ri_inst_phys_old_dest_reg
            ],
            # BUGFIX: mask must match OpClassWidth=5 (IprAccessOp=16 is 5 bits).
            # & 0xF truncated IprAccessOp (16) → 0 (No_OpClass), causing
            # CSR/ECALL/EBREAK/CSRRW/WFI to route to cluster_id=-1 (no FU),
            # which leaves the ROB head stuck exec=False forever.
            "ri_inst_op_class": self.ri_inst_op_class & 0x1F,
            "ri_inst_is_nop": bool(self.ri_inst_is_nop),
            "ri_inst_is_load": bool(self.ri_inst_is_load),
            "ri_inst_is_store": bool(self.ri_inst_is_store),
            "ri_inst_is_atomic": bool(self.ri_inst_is_atomic),
            "ri_inst_force_virt": bool(self.ri_inst_force_virt),
            "ri_inst_serialize_before": bool(self.ri_inst_serialize_before),
            "ri_inst_serialize_after": bool(self.ri_inst_serialize_after),
            "ri_inst_serialize_before_temporary": bool(
                self.ri_inst_serialize_before_temporary
            ),
            "ri_inst_serialize_handled": bool(self.ri_inst_serialize_handled),
            "ri_inst_is_non_speculative": bool(
                self.ri_inst_is_non_speculative
            ),
            "ri_inst_is_barrier": bool(self.ri_inst_is_barrier),
            "ri_inst_is_store_conditional": bool(
                self.ri_inst_is_store_conditional
            ),
            "ri_inst_branch_confidence_high": bool(
                self.ri_inst_branch_confidence_high
            ),
            "ri_inst_is_squashed": bool(self.ri_inst_is_squashed),
            "ri_inst_has_misc_dest": bool(self.ri_inst_has_misc_dest),
            "ri_inst_can_issue": bool(self.ri_inst_can_issue),
            "ri_inst_pred_pc": _u64(self.ri_inst_pred_pc),
            "ri_inst_size": self.ri_inst_size & 0xFF,
            "ri_inst_fault": self.ri_inst_fault,
            "ri_inst_fault_addr": _u64(self.ri_inst_fault_addr),
            "ri_inst_fault_addr2": _u64(self.ri_inst_fault_addr2),
            "ri_inst_fault_inst": _u64(self.ri_inst_fault_inst),
            "ri_inst_sre_id": self.ri_inst_sre_id,
            "ri_inst_rob_idx": self.ri_inst_rob_idx,
            "ri_inst_alloc_no": self.ri_inst_alloc_no,
            "ri_inst_branch_type": self.ri_inst_branch_type & 0x7,
            "ri_inst_is_uncond": bool(self.ri_inst_is_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstRename":
        return cls(
            ri_inst_seqnum=d.get("ri_inst_seqnum", 0),
            ri_inst_tid=d.get("ri_inst_tid", 0),
            ri_inst_pc=d.get("ri_inst_pc", 0),
            # I6: an absent index stays `None`; never silently 0.
            ri_inst_bb_idx=d.get("ri_inst_bb_idx", None),
            ri_inst_num_srcs=d.get("ri_inst_num_srcs", 0),
            ri_inst_num_dests=d.get("ri_inst_num_dests", 0),
            ri_inst_static_opcode=d.get("ri_inst_static_opcode", 0),
            ri_inst_flat_src_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "ri_inst_flat_src_reg",
                    [RegId().to_dict()] * P.MaxSrcRegs,
                )
            ],
            ri_inst_flat_dest_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "ri_inst_flat_dest_reg",
                    [RegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            ri_inst_phys_src_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "ri_inst_phys_src_reg",
                    [PhysRegId().to_dict()] * P.MaxSrcRegs,
                )
            ],
            ri_inst_src_ready=d.get(
                "ri_inst_src_ready", [False] * P.MaxSrcRegs
            ),
            ri_inst_phys_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "ri_inst_phys_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            ri_inst_phys_old_dest_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "ri_inst_phys_old_dest_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            ri_inst_op_class=d.get("ri_inst_op_class", 0),
            ri_inst_is_nop=d.get("ri_inst_is_nop", False),
            ri_inst_is_load=d.get("ri_inst_is_load", False),
            ri_inst_is_store=d.get("ri_inst_is_store", False),
            ri_inst_is_atomic=d.get("ri_inst_is_atomic", False),
            ri_inst_force_virt=d.get("ri_inst_force_virt", False),
            ri_inst_serialize_before=d.get("ri_inst_serialize_before", False),
            ri_inst_serialize_after=d.get("ri_inst_serialize_after", False),
            ri_inst_serialize_before_temporary=d.get(
                "ri_inst_serialize_before_temporary", False
            ),
            ri_inst_serialize_handled=d.get(
                "ri_inst_serialize_handled", False
            ),
            ri_inst_is_non_speculative=d.get(
                "ri_inst_is_non_speculative", False
            ),
            ri_inst_is_barrier=d.get("ri_inst_is_barrier", False),
            ri_inst_is_store_conditional=d.get(
                "ri_inst_is_store_conditional", False
            ),
            ri_inst_branch_confidence_high=d.get(
                "ri_inst_branch_confidence_high", False
            ),
            ri_inst_is_squashed=d.get("ri_inst_is_squashed", False),
            ri_inst_has_misc_dest=d.get("ri_inst_has_misc_dest", False),
            ri_inst_can_issue=d.get("ri_inst_can_issue", False),
            ri_inst_pred_pc=d.get("ri_inst_pred_pc", 0),
            ri_inst_size=d.get("ri_inst_size", 0),
            ri_inst_fault=d.get("ri_inst_fault", 0),
            ri_inst_fault_addr=d.get("ri_inst_fault_addr", 0),
            ri_inst_fault_addr2=d.get("ri_inst_fault_addr2", 0),
            ri_inst_fault_inst=d.get("ri_inst_fault_inst", 0),
            ri_inst_sre_id=d.get("ri_inst_sre_id", 0),
            ri_inst_rob_idx=d.get("ri_inst_rob_idx", 0),
            ri_inst_alloc_no=d.get("ri_inst_alloc_no", 0),
            ri_inst_branch_type=d.get("ri_inst_branch_type", 0),
            ri_inst_is_uncond=d.get("ri_inst_is_uncond", False),
        )


def rename_inst_record_from_dyninst(d):
        """Boundary copy from Rename's working DynInstRename (the producer
        conversion: the two payload stores in rename_cl)."""
        return RenameInstRecord(
            ri_inst_seqnum=d.ri_inst_seqnum,
            ri_inst_tid=d.ri_inst_tid,
            ri_inst_pc=d.ri_inst_pc,
            ri_inst_bb_idx=d.ri_inst_bb_idx,
            ri_inst_num_srcs=d.ri_inst_num_srcs,
            ri_inst_num_dests=d.ri_inst_num_dests,
            ri_inst_static_opcode=d.ri_inst_static_opcode,
            ri_inst_flat_src_reg=list(d.ri_inst_flat_src_reg),
            ri_inst_flat_dest_reg=list(d.ri_inst_flat_dest_reg),
            ri_inst_phys_src_reg=list(d.ri_inst_phys_src_reg),
            ri_inst_src_ready=list(d.ri_inst_src_ready),
            ri_inst_phys_dest_reg=list(d.ri_inst_phys_dest_reg),
            ri_inst_phys_old_dest_reg=list(d.ri_inst_phys_old_dest_reg),
            ri_inst_op_class=d.ri_inst_op_class,
            ri_inst_is_nop=d.ri_inst_is_nop,
            ri_inst_is_load=d.ri_inst_is_load,
            ri_inst_is_store=d.ri_inst_is_store,
            ri_inst_is_atomic=d.ri_inst_is_atomic,
            ri_inst_force_virt=d.ri_inst_force_virt,
            ri_inst_serialize_before=d.ri_inst_serialize_before,
            ri_inst_serialize_after=d.ri_inst_serialize_after,
            ri_inst_serialize_before_temporary=(
                d.ri_inst_serialize_before_temporary
            ),
            ri_inst_serialize_handled=d.ri_inst_serialize_handled,
            ri_inst_is_non_speculative=d.ri_inst_is_non_speculative,
            ri_inst_is_barrier=d.ri_inst_is_barrier,
            ri_inst_is_store_conditional=d.ri_inst_is_store_conditional,
            ri_inst_branch_confidence_high=d.ri_inst_branch_confidence_high,
            ri_inst_is_squashed=d.ri_inst_is_squashed,
            ri_inst_has_misc_dest=d.ri_inst_has_misc_dest,
            ri_inst_can_issue=d.ri_inst_can_issue,
            ri_inst_pred_pc=d.ri_inst_pred_pc,
            ri_inst_size=d.ri_inst_size,
            ri_inst_fault=d.ri_inst_fault,
            ri_inst_fault_addr=d.ri_inst_fault_addr,
            ri_inst_fault_addr2=d.ri_inst_fault_addr2,
            ri_inst_fault_inst=d.ri_inst_fault_inst,
            ri_inst_sre_id=d.ri_inst_sre_id,
            ri_inst_rob_idx=d.ri_inst_rob_idx,
            ri_inst_alloc_no=d.ri_inst_alloc_no,
            ri_inst_branch_type=d.ri_inst_branch_type,
            ri_inst_is_uncond=d.ri_inst_is_uncond,
        )




@dataclass
class RenameInstRecord:
    """Run-able layer R-4 (pricing B.2): the typed form of the rename ->
    dispatch/ROB instruction payload.

    Replaces the free-form dict Rename used to serialize DynInstRename into
    (``ri_inst.to_dict()``) for the RenameToIEWReq.ri_insts and
    RenameROBInsertReq.rob_insert_inst channels.  The key census (dispatch_cl
    + rob_cl + the injecting block tests) is closed — every key a consumer
    reads is a field here:

    * The DynInstRename fields keep their names/types, EXCEPT the
      presence-sensitive ones, typed Optional with None = absent (the dict
      form's ``in`` / ``.get``-default discrimination): num_srcs, num_dests,
      op_class, the three phys-reg lists, size, pred_pc (None = the
      npc default at Dispatch), and is_lr (ROB derives LR
      from the instruction word when it is None).
    * ``ri_inst_src_ready`` defaults to the harness missing-key default
      ([True] * MaxSrcRegs); Rename always assigns the real value.
    * The harness spellings (bare seqnum/tid/pc, IsLoad/IsStore, readySrcIdx,
      dr_inst_static_opcode, ...) are folded onto the ri_inst_* fields by the
      test builders; the record carries the two harness-only values that are
      not DynInstRename fields as ``op_class_str`` (the category string) and
      ``mem_size`` (0 = derive from the instruction word).
    * ``inst`` is the live pyisa object a gray-box test may inject.  It is
      python-only: the compiled mirror drops the field, and the only readers
      (Dispatch's population helpers) are @codon_cl_python_only, so compiled
      flows — which never carry a live object — read None from the stub.
    * dest_misc_reg_idx / num_misc_dests / strictly_ordered / allocated_new
      are read by ROB's insert path (allocated_new rides the req's own
      slots in the real flow; the field exists for the ROB test fixtures'
      symmetry, mirroring the old dict key).
    """

    ri_inst_seqnum: int = 0
    ri_inst_tid: int = 0
    ri_inst_pc: int = 0
    ri_inst_bb_idx: Optional[int] = None
    ri_inst_num_srcs: Optional[int] = None
    ri_inst_num_dests: Optional[int] = None
    ri_inst_static_opcode: int = 0
    ri_inst_flat_src_reg: List[RegId] = field(
        default_factory=lambda: [RegId() for _ in range(P.MaxSrcRegs)]
    )
    ri_inst_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId() for _ in range(P.MaxDestRegs)]
    )
    ri_inst_phys_src_reg: Optional[List[PhysRegId]] = None
    ri_inst_src_ready: List[bool] = field(
        default_factory=lambda: [True] * P.MaxSrcRegs
    )
    ri_inst_phys_dest_reg: Optional[List[PhysRegId]] = None
    ri_inst_phys_old_dest_reg: Optional[List[PhysRegId]] = None
    ri_inst_op_class: Optional[int] = None
    ri_inst_is_nop: bool = False
    ri_inst_is_load: bool = False
    ri_inst_is_store: bool = False
    ri_inst_is_atomic: bool = False
    ri_inst_force_virt: bool = False
    ri_inst_serialize_before: bool = False
    ri_inst_serialize_after: bool = False
    ri_inst_serialize_before_temporary: bool = False
    ri_inst_serialize_handled: bool = False
    ri_inst_is_non_speculative: bool = False
    ri_inst_is_barrier: bool = False
    ri_inst_is_store_conditional: bool = False
    ri_inst_branch_confidence_high: bool = False
    ri_inst_is_squashed: bool = False
    ri_inst_has_misc_dest: bool = False
    ri_inst_can_issue: bool = False
    ri_inst_pred_pc: Optional[int] = None
    ri_inst_size: Optional[int] = None
    ri_inst_fault: int = 0
    ri_inst_fault_addr: int = 0
    ri_inst_fault_addr2: int = 0
    ri_inst_fault_inst: int = 0
    ri_inst_sre_id: int = 0
    ri_inst_rob_idx: int = 0
    ri_inst_alloc_no: int = 0
    ri_inst_branch_type: int = 0
    ri_inst_is_uncond: bool = False
    # Harness / ROB-only carriers (see the class docstring).
    inst: Any = field(default=None, metadata={"codon_cl_python_only": True})
    op_class_str: Optional[str] = None
    mem_size: int = 0
    ri_inst_is_lr: Optional[bool] = None
    dest_misc_reg_idx: Optional[List[int]] = None
    num_misc_dests: int = 0
    strictly_ordered: bool = False
    allocated_new: List[bool] = field(
        default_factory=lambda: [False] * P.MaxDestRegs
    )

    def to_dict(self):
        d = rename_record_to_dyninst(self).to_dict()
        if self.op_class_str is not None:
            d["op_class"] = self.op_class_str
        if self.mem_size:
            d["mem_size"] = self.mem_size
        if self.ri_inst_is_lr is not None:
            d["ri_inst_is_lr"] = self.ri_inst_is_lr
        if self.dest_misc_reg_idx is not None:
            d["dest_misc_reg_idx"] = list(self.dest_misc_reg_idx)
        d["num_misc_dests"] = self.num_misc_dests
        d["strictly_ordered"] = self.strictly_ordered
        d["allocated_new"] = list(self.allocated_new)
        return d

    @classmethod
    def from_dict(cls, d):
        rec = rename_inst_record_from_dyninst(DynInstRename.from_dict(d))
        # Presence: a key absent from the dict form stays absent.
        if "ri_inst_num_srcs" not in d:
            rec.ri_inst_num_srcs = None
        if "ri_inst_num_dests" not in d:
            rec.ri_inst_num_dests = None
        if "ri_inst_op_class" not in d:
            rec.ri_inst_op_class = None
        if "ri_inst_phys_src_reg" not in d:
            rec.ri_inst_phys_src_reg = None
        if "ri_inst_phys_dest_reg" not in d:
            rec.ri_inst_phys_dest_reg = None
        if "ri_inst_phys_old_dest_reg" not in d:
            rec.ri_inst_phys_old_dest_reg = None
        if "ri_inst_size" not in d:
            rec.ri_inst_size = None
        if "ri_inst_pred_pc" not in d:
            rec.ri_inst_pred_pc = None
        if "ri_inst_is_lr" in d:
            rec.ri_inst_is_lr = d["ri_inst_is_lr"]
        elif "is_lr" in d:
            rec.ri_inst_is_lr = d["is_lr"]
        rec.op_class_str = d.get("op_class")
        rec.mem_size = d.get("mem_size", 0)
        if "dest_misc_reg_idx" in d:
            rec.dest_misc_reg_idx = list(d["dest_misc_reg_idx"])
        rec.num_misc_dests = d.get("num_misc_dests", 0)
        rec.strictly_ordered = d.get("strictly_ordered", False)
        if "allocated_new" in d:
            rec.allocated_new = list(d["allocated_new"])
        return rec


def rename_record_to_dyninst(rec):
        """The DynInstRename view (presence fields collapse to their
        DynInstRename defaults when absent)."""
        return DynInstRename(
            ri_inst_seqnum=rec.ri_inst_seqnum,
            ri_inst_tid=rec.ri_inst_tid,
            ri_inst_pc=rec.ri_inst_pc,
            ri_inst_bb_idx=rec.ri_inst_bb_idx,
            ri_inst_num_srcs=(
                rec.ri_inst_num_srcs
                if rec.ri_inst_num_srcs is not None
                else 0
            ),
            ri_inst_num_dests=(
                rec.ri_inst_num_dests
                if rec.ri_inst_num_dests is not None
                else 0
            ),
            ri_inst_static_opcode=rec.ri_inst_static_opcode,
            ri_inst_flat_src_reg=list(rec.ri_inst_flat_src_reg),
            ri_inst_flat_dest_reg=list(rec.ri_inst_flat_dest_reg),
            ri_inst_phys_src_reg=(
                list(rec.ri_inst_phys_src_reg)
                if rec.ri_inst_phys_src_reg is not None
                else [PhysRegId() for _ in range(P.MaxSrcRegs)]
            ),
            ri_inst_src_ready=list(rec.ri_inst_src_ready),
            ri_inst_phys_dest_reg=(
                list(rec.ri_inst_phys_dest_reg)
                if rec.ri_inst_phys_dest_reg is not None
                else [PhysRegId() for _ in range(P.MaxDestRegs)]
            ),
            ri_inst_phys_old_dest_reg=(
                list(rec.ri_inst_phys_old_dest_reg)
                if rec.ri_inst_phys_old_dest_reg is not None
                else [PhysRegId() for _ in range(P.MaxDestRegs)]
            ),
            ri_inst_op_class=(
                rec.ri_inst_op_class
                if rec.ri_inst_op_class is not None
                else 0
            ),
            ri_inst_is_nop=rec.ri_inst_is_nop,
            ri_inst_is_load=rec.ri_inst_is_load,
            ri_inst_is_store=rec.ri_inst_is_store,
            ri_inst_is_atomic=rec.ri_inst_is_atomic,
            ri_inst_force_virt=rec.ri_inst_force_virt,
            ri_inst_serialize_before=rec.ri_inst_serialize_before,
            ri_inst_serialize_after=rec.ri_inst_serialize_after,
            ri_inst_serialize_before_temporary=(
                rec.ri_inst_serialize_before_temporary
            ),
            ri_inst_serialize_handled=rec.ri_inst_serialize_handled,
            ri_inst_is_non_speculative=rec.ri_inst_is_non_speculative,
            ri_inst_is_barrier=rec.ri_inst_is_barrier,
            ri_inst_is_store_conditional=rec.ri_inst_is_store_conditional,
            ri_inst_branch_confidence_high=rec.ri_inst_branch_confidence_high,
            ri_inst_is_squashed=rec.ri_inst_is_squashed,
            ri_inst_has_misc_dest=rec.ri_inst_has_misc_dest,
            ri_inst_can_issue=rec.ri_inst_can_issue,
            ri_inst_pred_pc=(
                rec.ri_inst_pred_pc
                if rec.ri_inst_pred_pc is not None
                else 0
            ),
            ri_inst_size=(
                rec.ri_inst_size if rec.ri_inst_size is not None else 0
            ),
            ri_inst_fault=rec.ri_inst_fault,
            ri_inst_fault_addr=rec.ri_inst_fault_addr,
            ri_inst_fault_addr2=rec.ri_inst_fault_addr2,
            ri_inst_fault_inst=rec.ri_inst_fault_inst,
            ri_inst_sre_id=rec.ri_inst_sre_id,
            ri_inst_rob_idx=rec.ri_inst_rob_idx,
            ri_inst_alloc_no=rec.ri_inst_alloc_no,
            ri_inst_branch_type=rec.ri_inst_branch_type,
            ri_inst_is_uncond=rec.ri_inst_is_uncond,
        )



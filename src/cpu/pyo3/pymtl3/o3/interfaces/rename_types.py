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

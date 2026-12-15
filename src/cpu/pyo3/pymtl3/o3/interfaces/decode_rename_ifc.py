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
    FaultInfo,
    PhysRegId,
    RegId,
    _u32,
    _u48,
    _u64,
)


@dataclass
class DynInstDecodeRename:
    """Dynamic instruction fields for Decode → Rename (Section 3.4.2)"""

    dr_inst_seqnum: int = 0
    dr_inst_tid: int = 0
    dr_inst_pc: int = 0
    dr_inst_pred_pc: int = 0
    dr_inst_is_macroop: bool = False
    # --- I6 (plan-set 2026-09-22, Fix 3): `None` = absent ------------------
    # `0` is a LEGAL allocated row index (BasicBlockIdxWidth=8), so it cannot
    # stand for "absent".  `None` is the out-of-band guard (same convention as
    # `bc_commit_bb_idx` in bac_ctrl_ifc.py); it must survive to_dict/from_dict.
    dr_inst_bb_idx: Optional[int] = (
        None  # Basic block index (ROB training anchor) — added 2026-08-16
    )
    dr_inst_static_opcode: int = 0
    dr_inst_op_class: int = 0
    dr_inst_num_srcs: int = 0
    dr_inst_num_dests: int = 0
    dr_inst_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )
    dr_inst_flat_src_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxSrcRegs
    )  # Flattened architectural source register IDs (Spec Section 1.1)
    dr_inst_is_load: bool = False  # Load instruction
    dr_inst_is_store: bool = False  # Store instruction
    dr_inst_is_atomic: bool = False  # Atomic instruction
    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for hlv/hsv.
    dr_inst_force_virt: bool = False
    dr_inst_serialize_before: bool = False  # Serialization before flag
    dr_inst_serialize_after: bool = False  # Serialization after flag
    dr_inst_is_non_speculative: bool = False  # Non-speculative instruction
    dr_inst_is_barrier: bool = False  # Barrier instruction
    dr_inst_is_store_conditional: bool = False  # Store conditional instruction
    dr_inst_is_nop: bool = False
    dr_inst_can_issue: bool = False
    dr_inst_pred_taken: bool = False
    dr_inst_is_branch: bool = False
    dr_inst_is_call: bool = False
    dr_inst_is_return: bool = False
    dr_inst_is_uncond: bool = False
    dr_inst_branch_type: int = 0
    # Branch confidence for Rename's checkpoint-save trigger
    # (Spec Section 3.9, ADR 0005): a conditional branch with
    # high confidence skips its checkpoint save. Carried under
    # the consumer's name (DynInstRename.ri_inst_branch_
    # confidence_high). TODO: the producer should be BAC; no
    # upstream stage drives it today, so it rides defaulted
    # False until BAC is plumbed through.
    ri_inst_branch_confidence_high: bool = False
    # P7: the ROB-assigned alloc position, stamped by Rename on
    # the DR twin at ROB insert (rename_cl.py) because the
    # serialize-hold path stores the queue object and its
    # squash-survival test reads the position later. Declared
    # here (it was a dynamic attribute in Python).
    ri_inst_alloc_no: int = 0
    dr_inst_fault: int = 0
    # DECISION 1 (F3): faulting VA for a fetch fault (mtval no longer 0).
    dr_inst_fault_addr: int = 0
    # Q31(b): full FaultInfo descriptor tails (mtval2/mtinst) forwarded to
    # the redirect/trap chain (0/0 on single-stage faults).
    dr_inst_fault_addr2: int = 0
    dr_inst_fault_inst: int = 0
    dr_inst_fetch_tick: int = 0
    dr_inst_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dr_inst_seqnum": _u48(self.dr_inst_seqnum),
            "dr_inst_tid": self.dr_inst_tid,
            "dr_inst_pc": _u64(self.dr_inst_pc),
            "dr_inst_pred_pc": _u64(self.dr_inst_pred_pc),
            "dr_inst_is_macroop": bool(self.dr_inst_is_macroop),
            # `_u8(None)` raises; guard before masking (types.py:35).
            "dr_inst_bb_idx": (
                None if self.dr_inst_bb_idx is None else _u8(self.dr_inst_bb_idx)
            ),
            "dr_inst_static_opcode": _u32(self.dr_inst_static_opcode),
            # BUGFIX: mask must match OpClassWidth=5 (IprAccessOp=16 is 5 bits).
            "dr_inst_op_class": self.dr_inst_op_class & 0x1F,
            "dr_inst_num_srcs": self.dr_inst_num_srcs,
            "dr_inst_num_dests": self.dr_inst_num_dests,
            "dr_inst_flat_dest_reg": [
                r.to_dict() for r in self.dr_inst_flat_dest_reg
            ],
            "dr_inst_flat_src_reg": [
                r.to_dict() for r in self.dr_inst_flat_src_reg
            ],
            "dr_inst_is_load": bool(self.dr_inst_is_load),
            "dr_inst_is_store": bool(self.dr_inst_is_store),
            "dr_inst_is_atomic": bool(self.dr_inst_is_atomic),
            "dr_inst_force_virt": bool(self.dr_inst_force_virt),
            "dr_inst_serialize_before": bool(self.dr_inst_serialize_before),
            "dr_inst_serialize_after": bool(self.dr_inst_serialize_after),
            "dr_inst_is_non_speculative": bool(
                self.dr_inst_is_non_speculative
            ),
            "dr_inst_is_barrier": bool(self.dr_inst_is_barrier),
            "dr_inst_is_store_conditional": bool(
                self.dr_inst_is_store_conditional
            ),
            "dr_inst_is_nop": bool(self.dr_inst_is_nop),
            "dr_inst_can_issue": bool(self.dr_inst_can_issue),
            "dr_inst_pred_taken": bool(self.dr_inst_pred_taken),
            "dr_inst_is_branch": bool(self.dr_inst_is_branch),
            "dr_inst_is_call": bool(self.dr_inst_is_call),
            "dr_inst_is_return": bool(self.dr_inst_is_return),
            "dr_inst_is_uncond": bool(self.dr_inst_is_uncond),
            "dr_inst_branch_type": self.dr_inst_branch_type & 0x7,
            "ri_inst_branch_confidence_high": bool(
                self.ri_inst_branch_confidence_high
            ),
            "dr_inst_fault": self.dr_inst_fault,
            "dr_inst_fault_addr": _u64(self.dr_inst_fault_addr),
            "dr_inst_fault_addr2": _u64(self.dr_inst_fault_addr2),
            "dr_inst_fault_inst": _u64(self.dr_inst_fault_inst),
            "dr_inst_fetch_tick": _u48(self.dr_inst_fetch_tick),
            "dr_inst_size": self.dr_inst_size & 0xFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstDecodeRename":
        return cls(
            dr_inst_seqnum=d.get("dr_inst_seqnum", 0),
            dr_inst_tid=d.get("dr_inst_tid", 0),
            dr_inst_pc=d.get("dr_inst_pc", 0),
            dr_inst_pred_pc=d.get("dr_inst_pred_pc", 0),
            dr_inst_is_macroop=d.get("dr_inst_is_macroop", False),
            # I6: an absent index stays `None`; never silently 0.
            dr_inst_bb_idx=d.get("dr_inst_bb_idx", None),
            dr_inst_static_opcode=d.get("dr_inst_static_opcode", 0),
            dr_inst_op_class=d.get("dr_inst_op_class", 0),
            dr_inst_num_srcs=d.get("dr_inst_num_srcs", 0),
            dr_inst_num_dests=d.get("dr_inst_num_dests", 0),
            dr_inst_flat_dest_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "dr_inst_flat_dest_reg",
                    [RegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            dr_inst_flat_src_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "dr_inst_flat_src_reg",
                    [RegId().to_dict()] * P.MaxSrcRegs,
                )
            ],
            dr_inst_is_load=d.get("dr_inst_is_load", False),
            dr_inst_is_store=d.get("dr_inst_is_store", False),
            dr_inst_is_atomic=d.get("dr_inst_is_atomic", False),
            dr_inst_force_virt=d.get("dr_inst_force_virt", False),
            dr_inst_serialize_before=d.get("dr_inst_serialize_before", False),
            dr_inst_serialize_after=d.get("dr_inst_serialize_after", False),
            dr_inst_is_non_speculative=d.get(
                "dr_inst_is_non_speculative", False
            ),
            dr_inst_is_barrier=d.get("dr_inst_is_barrier", False),
            dr_inst_is_store_conditional=d.get(
                "dr_inst_is_store_conditional", False
            ),
            dr_inst_is_nop=d.get("dr_inst_is_nop", False),
            dr_inst_can_issue=d.get("dr_inst_can_issue", False),
            dr_inst_pred_taken=d.get("dr_inst_pred_taken", False),
            dr_inst_is_branch=d.get("dr_inst_is_branch", False),
            dr_inst_is_call=d.get("dr_inst_is_call", False),
            dr_inst_is_return=d.get("dr_inst_is_return", False),
            dr_inst_is_uncond=d.get("dr_inst_is_uncond", False),
            dr_inst_branch_type=d.get("dr_inst_branch_type", 0),
            ri_inst_branch_confidence_high=d.get(
                "ri_inst_branch_confidence_high", False
            ),
            dr_inst_fault=d.get("dr_inst_fault", 0),
            dr_inst_fault_addr=d.get("dr_inst_fault_addr", 0),
            dr_inst_fault_addr2=d.get("dr_inst_fault_addr2", 0),
            dr_inst_fault_inst=d.get("dr_inst_fault_inst", 0),
            dr_inst_fetch_tick=d.get("dr_inst_fetch_tick", 0),
            dr_inst_size=d.get("dr_inst_size", 0),
        )


@dataclass
class DecodeToRenameReq:
    """Decode → Rename request (Section 3.1.4)"""

    dr_valid: List[bool] = field(default_factory=lambda: [False] * P.MaxWidth)
    dr_insts: List[Optional[DynInstDecodeRename]] = field(
        default_factory=lambda: [
            DynInstDecodeRename() for _ in range(P.MaxWidth)
        ]
    )
    dr_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dr_valid": [bool(v) for v in self.dr_valid],
            "dr_insts": [inst.to_dict() for inst in self.dr_insts],
            "dr_size": self.dr_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DecodeToRenameReq":
        return cls(
            dr_valid=d.get("dr_valid", [False] * P.MaxWidth),
            dr_insts=[
                DynInstDecodeRename.from_dict(i) for i in d.get("dr_insts", [])
            ],
            dr_size=d.get("dr_size", 0),
        )

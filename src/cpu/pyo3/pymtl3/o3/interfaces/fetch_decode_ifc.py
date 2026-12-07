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
    _u32,
    _u48,
    _u64,
)


@dataclass
class DynInstFetchDecode:
    """Dynamic instruction fields for Fetch → Decode (Section 3.4.1)"""

    fd_inst_seqnum: int = 0
    fd_inst_tid: int = 0
    fd_inst_pc: int = 0
    fd_inst_pred_pc: int = 0
    fd_inst_is_macroop: bool = False
    # --- I6 (plan-set 2026-09-22, Fix 3): `None` = absent ------------------
    # `0` is a LEGAL allocated row index (BasicBlockIdxWidth=8), so it cannot
    # stand for "absent".  `None` is the out-of-band guard (same convention as
    # `bc_commit_bb_idx` in bac_ctrl_ifc.py); it must survive to_dict/from_dict.
    fd_inst_bb_idx: Optional[int] = (
        None  # Basic block index for BPU correction (Spec Section 1.5)
    )
    # --- v2 delta (FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §2.1) ---
    # The two per-instruction facts Fetch derives from the FTQ entry's
    # window fields.  `slot` is the ABSOLUTE window slot
    # `(pc - window_base) >> 1`, NOT the FT-relative index; `is_member` is
    # "this instruction starts a BTB-resident member of the combined FT".
    # No `k_cnt` field rides with them: it is derived at the BPU from the
    # retained BB row (delta §2.1, "confirm by absence").
    fd_inst_slot: int = 0
    fd_inst_is_member: bool = False
    fd_inst_static_opcode: int = 0
    fd_inst_op_class: int = 0
    fd_inst_num_srcs: int = 0
    fd_inst_num_dests: int = 0
    fd_inst_flat_dest_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )
    fd_inst_flat_src_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxSrcRegs
    )  # Flattened architectural source register IDs (Spec Section 1.1)
    fd_inst_is_nop: bool = False
    fd_inst_serialize_after: bool = False  # Serialize-after flag (fence.i)
    # --- Memory classification (rv64ua, derived from machInst in Decode) ---
    fd_inst_is_load: bool = False
    fd_inst_is_store: bool = False
    fd_inst_is_atomic: bool = False
    fd_inst_is_store_conditional: bool = False
    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for hlv/hsv — the
    # access translates through the TB two-stage walker (vsatp+hgatp).
    fd_inst_force_virt: bool = False
    fd_inst_can_issue: bool = False
    fd_inst_pred_taken: bool = False
    fd_inst_is_branch: bool = False
    fd_inst_ftq_is_branch: bool = (
        False  # FTQ's is_branch (for BTB miss detection)
    )
    fd_inst_is_call: bool = False
    fd_inst_is_return: bool = False
    fd_inst_is_uncond: bool = False
    fd_inst_branch_type: int = 0
    fd_inst_fault: int = 0
    # DECISION 1 (2026-08-13): faulting VA for a fetch translation fault
    # (mcause 12) so mtval is no longer 0 (F3).  Carried with fd_inst_fault
    # through Decode → Rename → ROB insert (entry.fault at insert).
    fd_inst_fault_addr: int = 0
    # Q31(b) (ruled 2026-11-10): the full FaultInfo descriptor rides the
    # fetch fault path to the redirect/trap chain — mtval2/mtinst tails of
    # an I-side two-stage fault (0/0 on single-stage/synthesized faults).
    fd_inst_fault_addr2: int = 0
    fd_inst_fault_inst: int = 0
    fd_inst_fetch_tick: int = 0
    fd_inst_size: int = 0
    fd_inst_squashed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fd_inst_seqnum": _u48(self.fd_inst_seqnum),
            "fd_inst_tid": self.fd_inst_tid,
            "fd_inst_pc": _u64(self.fd_inst_pc),
            "fd_inst_pred_pc": _u64(self.fd_inst_pred_pc),
            "fd_inst_is_macroop": bool(self.fd_inst_is_macroop),
            "fd_inst_bb_idx": self.fd_inst_bb_idx,
            "fd_inst_slot": self.fd_inst_slot & 0x1F,
            "fd_inst_is_member": bool(self.fd_inst_is_member),
            "fd_inst_static_opcode": _u32(self.fd_inst_static_opcode),
            # BUGFIX: mask must match OpClassWidth=5 (IprAccessOp=16 is 5 bits).
            "fd_inst_op_class": self.fd_inst_op_class & 0x1F,
            "fd_inst_num_srcs": self.fd_inst_num_srcs,
            "fd_inst_num_dests": self.fd_inst_num_dests,
            "fd_inst_flat_dest_reg": [
                r.to_dict() for r in self.fd_inst_flat_dest_reg
            ],
            "fd_inst_flat_src_reg": [
                r.to_dict() for r in self.fd_inst_flat_src_reg
            ],
            "fd_inst_is_nop": bool(self.fd_inst_is_nop),
            "fd_inst_serialize_after": bool(self.fd_inst_serialize_after),
            "fd_inst_is_load": bool(self.fd_inst_is_load),
            "fd_inst_is_store": bool(self.fd_inst_is_store),
            "fd_inst_is_atomic": bool(self.fd_inst_is_atomic),
            "fd_inst_is_store_conditional": bool(
                self.fd_inst_is_store_conditional
            ),
            "fd_inst_force_virt": bool(self.fd_inst_force_virt),
            "fd_inst_can_issue": bool(self.fd_inst_can_issue),
            "fd_inst_pred_taken": bool(self.fd_inst_pred_taken),
            "fd_inst_is_branch": bool(self.fd_inst_is_branch),
            "fd_inst_ftq_is_branch": bool(self.fd_inst_ftq_is_branch),
            "fd_inst_is_call": bool(self.fd_inst_is_call),
            "fd_inst_is_return": bool(self.fd_inst_is_return),
            "fd_inst_is_uncond": bool(self.fd_inst_is_uncond),
            "fd_inst_branch_type": self.fd_inst_branch_type & 0x7,
            "fd_inst_fault": self.fd_inst_fault,
            "fd_inst_fault_addr": _u64(self.fd_inst_fault_addr),
            "fd_inst_fault_addr2": _u64(self.fd_inst_fault_addr2),
            "fd_inst_fault_inst": _u64(self.fd_inst_fault_inst),
            "fd_inst_fetch_tick": _u48(self.fd_inst_fetch_tick),
            "fd_inst_size": self.fd_inst_size & 0xFF,
            "fd_inst_squashed": bool(self.fd_inst_squashed),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstFetchDecode":
        return cls(
            fd_inst_seqnum=d.get("fd_inst_seqnum", 0),
            fd_inst_tid=d.get("fd_inst_tid", 0),
            fd_inst_pc=d.get("fd_inst_pc", 0),
            fd_inst_pred_pc=d.get("fd_inst_pred_pc", 0),
            fd_inst_is_macroop=d.get("fd_inst_is_macroop", False),
            # I6: an absent index stays `None`; never silently 0.
            fd_inst_bb_idx=d.get("fd_inst_bb_idx", None),
            fd_inst_slot=d.get("fd_inst_slot", 0),
            fd_inst_is_member=d.get("fd_inst_is_member", False),
            fd_inst_static_opcode=d.get("fd_inst_static_opcode", 0),
            fd_inst_op_class=d.get("fd_inst_op_class", 0),
            fd_inst_num_srcs=d.get("fd_inst_num_srcs", 0),
            fd_inst_num_dests=d.get("fd_inst_num_dests", 0),
            fd_inst_flat_dest_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "fd_inst_flat_dest_reg",
                    [RegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            fd_inst_flat_src_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "fd_inst_flat_src_reg",
                    [RegId().to_dict()] * P.MaxSrcRegs,
                )
            ],
            fd_inst_is_nop=d.get("fd_inst_is_nop", False),
            fd_inst_serialize_after=d.get("fd_inst_serialize_after", False),
            fd_inst_is_load=d.get("fd_inst_is_load", False),
            fd_inst_is_store=d.get("fd_inst_is_store", False),
            fd_inst_is_atomic=d.get("fd_inst_is_atomic", False),
            fd_inst_is_store_conditional=d.get(
                "fd_inst_is_store_conditional", False
            ),
            fd_inst_force_virt=d.get("fd_inst_force_virt", False),
            fd_inst_can_issue=d.get("fd_inst_can_issue", False),
            fd_inst_pred_taken=d.get("fd_inst_pred_taken", False),
            fd_inst_is_branch=d.get("fd_inst_is_branch", False),
            fd_inst_ftq_is_branch=d.get("fd_inst_ftq_is_branch", False),
            fd_inst_is_call=d.get("fd_inst_is_call", False),
            fd_inst_is_return=d.get("fd_inst_is_return", False),
            fd_inst_is_uncond=d.get("fd_inst_is_uncond", False),
            fd_inst_branch_type=d.get("fd_inst_branch_type", 0),
            fd_inst_fault=d.get("fd_inst_fault", 0),
            fd_inst_fault_addr=d.get("fd_inst_fault_addr", 0),
            fd_inst_fault_addr2=d.get("fd_inst_fault_addr2", 0),
            fd_inst_fault_inst=d.get("fd_inst_fault_inst", 0),
            fd_inst_fetch_tick=d.get("fd_inst_fetch_tick", 0),
            fd_inst_size=d.get("fd_inst_size", 0),
            fd_inst_squashed=d.get("fd_inst_squashed", False),
        )


@dataclass
class FetchToDecodeReq:
    """Fetch → Decode request (Section 3.1.3).

    Pull model (Spec Change 7): Decode selects thread via fd_tid_sel +
    fd_tid_sel_valid. Fetch drains that thread's queue in response.
    All instructions in one beat are from the same thread.
    """

    fd_valid: List[bool] = field(default_factory=lambda: [False] * P.MaxWidth)
    fd_insts: List[Optional[DynInstFetchDecode]] = field(
        default_factory=lambda: [
            DynInstFetchDecode() for _ in range(P.MaxWidth)
        ]
    )
    fd_size: int = 0
    fd_tid: int = 0
    # Pull model signals (Spec Change 7): Decode→Fetch
    fd_tid_sel: int = 0  # Selected thread for draining (from Decode)
    fd_tid_sel_valid: bool = False  # Decode has selected a thread
    # Per-thread status (always populated for Decode's thread selection)
    fd_tid_not_empty: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    fd_tid_count: List[int] = field(default_factory=lambda: [0] * P.MaxThreads)
    fd_tid_not_full: List[bool] = field(
        default_factory=lambda: [True] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fd_valid": [bool(v) for v in self.fd_valid],
            "fd_insts": [inst.to_dict() for inst in self.fd_insts],
            "fd_size": self.fd_size,
            "fd_tid": self.fd_tid,
            "fd_tid_sel": self.fd_tid_sel,
            "fd_tid_sel_valid": bool(self.fd_tid_sel_valid),
            "fd_tid_not_empty": [bool(v) for v in self.fd_tid_not_empty],
            "fd_tid_count": list(self.fd_tid_count),
            "fd_tid_not_full": [bool(v) for v in self.fd_tid_not_full],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FetchToDecodeReq":
        return cls(
            fd_valid=d.get("fd_valid", [False] * P.MaxWidth),
            fd_insts=[
                DynInstFetchDecode.from_dict(i) for i in d.get("fd_insts", [])
            ],
            fd_size=d.get("fd_size", 0),
            fd_tid=d.get("fd_tid", 0),
            fd_tid_sel=d.get("fd_tid_sel", 0),
            fd_tid_sel_valid=d.get("fd_tid_sel_valid", False),
            fd_tid_not_empty=d.get("fd_tid_not_empty", [False] * P.MaxThreads),
            fd_tid_count=d.get("fd_tid_count", [0] * P.MaxThreads),
            fd_tid_not_full=d.get("fd_tid_not_full", [True] * P.MaxThreads),
        )

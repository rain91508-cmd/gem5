"""updatePreDecode interface (Section 2.5, 3.7).

Decoupled frontend mode: Fetch calls updatePreDecode when a branch
instruction is pre-decoded, to reconcile the pre-decoded branch with
the BPU prediction stored in the FTQ.

Spec reference: Section 2.5 updatePreDecode().
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)

from ..params import O3Params as P
from .types import (
    _u8,
    _u64,
)


@dataclass
class UpdatePreDecodeReq:
    """updatePreDecode request — pre-decoded branch info for reconciliation.

    Spec reference: Fetch Block Spec Section 1.9 updatePreDecode.
    Only includes signals Fetch can produce (no pre-decode classification
    fields for RISC-V simplified mode).
    """

    updatepd_req_valid: bool = False  # Request valid
    updatepd_tid: int = 0  # Thread ID
    updatepd_bb_idx: int = (
        0  # Basic block index from FTQ head, BasicBlockIdxWidth=8
    )
    updatepd_inst_pc: int = 0  # Branch instruction PC, AddrWidth=64
    updatepd_is_branch: bool = False  # Pre-decoded instruction is a branch
    updatepd_branch_type: int = 0  # Pre-decoded branch type, BranchTypeWidth=3
    updatepd_inst_size: int = 4  # Instruction size in bytes (RISC-V: 4)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "updatepd_req_valid": bool(self.updatepd_req_valid),
            "updatepd_tid": self.updatepd_tid,
            "updatepd_bb_idx": _u8(self.updatepd_bb_idx),
            "updatepd_inst_pc": _u64(self.updatepd_inst_pc),
            "updatepd_is_branch": bool(self.updatepd_is_branch),
            "updatepd_branch_type": self.updatepd_branch_type & 0x7,
            "updatepd_inst_size": self.updatepd_inst_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePreDecodeReq":
        return cls(
            updatepd_req_valid=d.get("updatepd_req_valid", False),
            updatepd_tid=d.get("updatepd_tid", 0),
            updatepd_bb_idx=d.get("updatepd_bb_idx", 0),
            updatepd_inst_pc=d.get("updatepd_inst_pc", 0),
            updatepd_is_branch=d.get("updatepd_is_branch", False),
            updatepd_branch_type=d.get("updatepd_branch_type", 0),
            updatepd_inst_size=d.get("updatepd_inst_size", 4),
        )


@dataclass
class UpdatePreDecodeResp:
    """updatePreDecode response — reconciliation result.

    Spec reference: Fetch Block Spec Section 1.9 updatePreDecode response.
    """

    upd_predec_ftq_cleared: bool = (
        False  # FTQ entry's bb_idx cleared (Cases 1, 4)
    )
    upd_predec_squash_required: bool = (
        False  # squashBpuHistories() + FTQ lock required (Cases 2, 3)
    )
    upd_predec_new_bb_idx: int = (
        0  # New bb_idx allocated by predict() (Cases 2-4)
    )
    upd_predec_pred_taken: bool = False  # New prediction result (Cases 2-4)
    upd_predec_pred_target: int = 0  # New predicted target PC (Cases 2-4)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "upd_predec_ftq_cleared": bool(self.upd_predec_ftq_cleared),
            "upd_predec_squash_required": bool(
                self.upd_predec_squash_required
            ),
            "upd_predec_new_bb_idx": _u8(self.upd_predec_new_bb_idx),
            "upd_predec_pred_taken": bool(self.upd_predec_pred_taken),
            "upd_predec_pred_target": _u64(self.upd_predec_pred_target),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePreDecodeResp":
        return cls(
            upd_predec_ftq_cleared=d.get("upd_predec_ftq_cleared", False),
            upd_predec_squash_required=d.get(
                "upd_predec_squash_required", False
            ),
            upd_predec_new_bb_idx=d.get("upd_predec_new_bb_idx", 0),
            upd_predec_pred_taken=d.get("upd_predec_pred_taken", False),
            upd_predec_pred_target=d.get("upd_predec_pred_target", 0),
        )

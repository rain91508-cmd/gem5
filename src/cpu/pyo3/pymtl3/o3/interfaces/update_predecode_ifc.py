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
    _u48,
    _u64,
)


@dataclass
class UpdatePreDecodeReq:
    """updatePreDecode request — pre-decoded branch info for reconciliation.

    Spec reference: Section 2.5 cases handled.
    """

    updatepd_req_valid: bool = False  # Request valid
    updatepd_tid: int = 0  # Thread ID
    updatepd_seqnum: int = 0  # Instruction sequence number, SeqNumWidth=48
    updatepd_inst_pc: int = 0  # Branch instruction PC, AddrWidth=64
    updatepd_branch_type: int = 0  # Pre-decoded branch type, BranchTypeWidth=3
    updatepd_is_call: bool = False  # Branch is a call
    updatepd_is_return: bool = False  # Branch is a return
    updatepd_is_uncond: bool = False  # Branch is unconditional
    updatepd_is_microop: bool = False  # Branch is a microop
    updatepd_is_last_microop: bool = (
        False  # Microop is the last in its macroop
    )
    updatepd_inst_size: int = 4  # Instruction size in bytes (RISC-V: 4)
    updatepd_ft_idx: int = 0  # FTQPtrWidth=log2(FTQEntries)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "updatepd_req_valid": bool(self.updatepd_req_valid),
            "updatepd_tid": self.updatepd_tid,
            "updatepd_seqnum": _u48(self.updatepd_seqnum),
            "updatepd_inst_pc": _u64(self.updatepd_inst_pc),
            "updatepd_branch_type": self.updatepd_branch_type & 0x7,
            "updatepd_is_call": bool(self.updatepd_is_call),
            "updatepd_is_return": bool(self.updatepd_is_return),
            "updatepd_is_uncond": bool(self.updatepd_is_uncond),
            "updatepd_is_microop": bool(self.updatepd_is_microop),
            "updatepd_is_last_microop": bool(self.updatepd_is_last_microop),
            "updatepd_inst_size": self.updatepd_inst_size,
            "updatepd_ft_idx": self.updatepd_ft_idx,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePreDecodeReq":
        return cls(
            updatepd_req_valid=d.get("updatepd_req_valid", False),
            updatepd_tid=d.get("updatepd_tid", 0),
            updatepd_seqnum=d.get("updatepd_seqnum", 0),
            updatepd_inst_pc=d.get("updatepd_inst_pc", 0),
            updatepd_branch_type=d.get("updatepd_branch_type", 0),
            updatepd_is_call=d.get("updatepd_is_call", False),
            updatepd_is_return=d.get("updatepd_is_return", False),
            updatepd_is_uncond=d.get("updatepd_is_uncond", False),
            updatepd_is_microop=d.get("updatepd_is_microop", False),
            updatepd_is_last_microop=d.get("updatepd_is_last_microop", False),
            updatepd_inst_size=d.get("updatepd_inst_size", 4),
            updatepd_ft_idx=d.get("updatepd_ft_idx", 0),
        )


@dataclass
class UpdatePreDecodeResp:
    """updatePreDecode response — reconciliation result.

    Spec reference: Section 2.5 cases handled.
    """

    updatepd_taken: bool = False  # Branch predicted taken after reconciliation
    updatepd_target: int = 0  # Predicted target PC, AddrWidth=64
    updatepd_ft_locked: bool = (
        False  # FTQ was locked (type mismatch or multi-branch uOp)
    )
    updatepd_hist_assigned: bool = False  # History was assigned to FTQ entry

    def to_dict(self) -> Dict[str, Any]:
        return {
            "updatepd_taken": bool(self.updatepd_taken),
            "updatepd_target": _u64(self.updatepd_target),
            "updatepd_ft_locked": bool(self.updatepd_ft_locked),
            "updatepd_hist_assigned": bool(self.updatepd_hist_assigned),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePreDecodeResp":
        return cls(
            updatepd_taken=d.get("updatepd_taken", False),
            updatepd_target=d.get("updatepd_target", 0),
            updatepd_ft_locked=d.get("updatepd_ft_locked", False),
            updatepd_hist_assigned=d.get("updatepd_hist_assigned", False),
        )

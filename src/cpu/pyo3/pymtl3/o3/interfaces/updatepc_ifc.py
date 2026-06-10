"""updatePC combinational interface (Section 2.6, 3.7).

Decoupled frontend mode: Fetch calls updatePC for each pre-decoded
instruction to advance the PC and obtain branch predictions.

Spec reference: Section 2.6 updatePC(), Section 3.7 interface signals.
Omitted per spec Section 9.5: updatepc_inst_static_inst (monolithic
StaticInstPtr not representable in HW; replaced by decomposed flags).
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
class UpdatePCReq:
    """updatePC request — Fetch asks BAC to update PC for current instruction.

    Spec reference: Section 3.7 request signals.
    """

    updatepc_req_valid: bool = False  # Request valid
    updatepc_inst_pc: int = 0  # Current instruction PC, AddrWidth=64
    updatepc_inst_is_control: bool = (
        False  # Instruction is a control flow instruction
    )
    updatepc_inst_is_microop: bool = False  # Instruction is a microop
    updatepc_inst_is_last_microop: bool = (
        False  # Microop is the last in its macroop
    )
    updatepc_inst_seqnum: int = (
        0  # Instruction sequence number, SeqNumWidth=48
    )
    updatepc_inst_branch_type: int = (
        0  # Branch type from pre-decode, BranchTypeWidth=3
    )
    updatepc_inst_size: int = 4  # InstSizeWidth (2 or 4 bytes)
    updatepc_fetch_pc: int = 0  # Current fetch PC (in/out), PCStateWidth=64
    updatepc_ft_ptr: int = 0  # Current FTQ entry pointer (0 = no active FT)
    updatepc_tid: int = 0  # ThreadIdWidth=log2(MaxThreads)
    updatepc_is_call: bool = False  # Branch is a call
    updatepc_is_return: bool = False  # Branch is a return
    updatepc_is_uncond: bool = False  # Branch is unconditional

    def to_dict(self) -> Dict[str, Any]:
        return {
            "updatepc_req_valid": bool(self.updatepc_req_valid),
            "updatepc_inst_pc": _u64(self.updatepc_inst_pc),
            "updatepc_inst_is_control": bool(self.updatepc_inst_is_control),
            "updatepc_inst_is_microop": bool(self.updatepc_inst_is_microop),
            "updatepc_inst_is_last_microop": bool(
                self.updatepc_inst_is_last_microop
            ),
            "updatepc_inst_seqnum": _u48(self.updatepc_inst_seqnum),
            "updatepc_inst_branch_type": self.updatepc_inst_branch_type & 0x7,
            "updatepc_inst_size": self.updatepc_inst_size,
            "updatepc_fetch_pc": _u64(self.updatepc_fetch_pc),
            "updatepc_ft_ptr": self.updatepc_ft_ptr,
            "updatepc_tid": self.updatepc_tid,
            "updatepc_is_call": bool(self.updatepc_is_call),
            "updatepc_is_return": bool(self.updatepc_is_return),
            "updatepc_is_uncond": bool(self.updatepc_is_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePCReq":
        return cls(
            updatepc_req_valid=d.get("updatepc_req_valid", False),
            updatepc_inst_pc=d.get("updatepc_inst_pc", 0),
            updatepc_inst_is_control=d.get("updatepc_inst_is_control", False),
            updatepc_inst_is_microop=d.get("updatepc_inst_is_microop", False),
            updatepc_inst_is_last_microop=d.get(
                "updatepc_inst_is_last_microop", False
            ),
            updatepc_inst_seqnum=d.get("updatepc_inst_seqnum", 0),
            updatepc_inst_branch_type=d.get("updatepc_inst_branch_type", 0),
            updatepc_inst_size=d.get("updatepc_inst_size", 4),
            updatepc_fetch_pc=d.get("updatepc_fetch_pc", 0),
            updatepc_ft_ptr=d.get("updatepc_ft_ptr", 0),
            updatepc_tid=d.get("updatepc_tid", 0),
            updatepc_is_call=d.get("updatepc_is_call", False),
            updatepc_is_return=d.get("updatepc_is_return", False),
            updatepc_is_uncond=d.get("updatepc_is_uncond", False),
        )


@dataclass
class UpdatePCResp:
    """updatePC response — BAC returns updated PC and prediction info.

    Spec reference: Section 3.7 response signals.
    """

    updatepc_pred_taken: bool = False  # Branch predicted taken
    updatepc_next_pc: int = 0  # Updated fetch PC, PCStateWidth=64
    updatepc_pred_target: int = (
        0  # Predicted branch target (valid when pred_taken=1)
    )
    updatepc_ft_consumed: bool = (
        False  # Current FT consumed (exit inst reached or FTQ invalid)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "updatepc_pred_taken": bool(self.updatepc_pred_taken),
            "updatepc_next_pc": _u64(self.updatepc_next_pc),
            "updatepc_pred_target": _u64(self.updatepc_pred_target),
            "updatepc_ft_consumed": bool(self.updatepc_ft_consumed),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePCResp":
        return cls(
            updatepc_pred_taken=d.get("updatepc_pred_taken", False),
            updatepc_next_pc=d.get("updatepc_next_pc", 0),
            updatepc_pred_target=d.get("updatepc_pred_target", 0),
            updatepc_ft_consumed=d.get("updatepc_ft_consumed", False),
        )

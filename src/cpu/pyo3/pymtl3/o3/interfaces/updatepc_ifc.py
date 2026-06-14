"""updatePC combinational interface (Fetch Block Spec Section 1.8).

Decoupled frontend mode: Fetch calls updatePC for each extracted
instruction to obtain branch predictions from BAC.

Spec reference: Fetch Block Spec Section 1.8 updatePC.
Only includes signals that Fetch can produce (no pre-decode fields).
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)

from .types import (
    _u8,
    _u64,
)


@dataclass
class UpdatePCReq:
    """updatePC request — Fetch asks BAC for predicted next PC.

    Spec reference: Fetch Block Spec Section 1.8 request signals.
    Only includes signals Fetch can produce.
    """

    updatepc_req_valid: bool = False  # Request valid
    updatepc_inst_pc: int = 0  # Current instruction PC, AddrWidth=64
    updatepc_fetch_pc: int = 0  # Current fetch PC, PCStateWidth=64
    updatepc_tid: int = 0  # ThreadIdWidth
    updatepc_inst_bb_idx: int = (
        0  # Basic block index from FTQ head, BasicBlockIdxWidth=8
    )
    updatepc_ft_ptr: int = 0  # FTQ pointer (0 = no active FT)
    updatepc_inst_size: int = 4  # Instruction byte size, InstSizeWidth

    def to_dict(self) -> Dict[str, Any]:
        return {
            "updatepc_req_valid": bool(self.updatepc_req_valid),
            "updatepc_inst_pc": _u64(self.updatepc_inst_pc),
            "updatepc_fetch_pc": _u64(self.updatepc_fetch_pc),
            "updatepc_tid": self.updatepc_tid,
            "updatepc_inst_bb_idx": _u8(self.updatepc_inst_bb_idx),
            "updatepc_ft_ptr": self.updatepc_ft_ptr,
            "updatepc_inst_size": self.updatepc_inst_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePCReq":
        return cls(
            updatepc_req_valid=d.get("updatepc_req_valid", False),
            updatepc_inst_pc=d.get("updatepc_inst_pc", 0),
            updatepc_fetch_pc=d.get("updatepc_fetch_pc", 0),
            updatepc_tid=d.get("updatepc_tid", 0),
            updatepc_inst_bb_idx=d.get("updatepc_inst_bb_idx", 0),
            updatepc_ft_ptr=d.get("updatepc_ft_ptr", 0),
            updatepc_inst_size=d.get("updatepc_inst_size", 4),
        )


@dataclass
class UpdatePCResp:
    """updatePC response — BAC returns predicted next PC.

    Spec reference: Fetch Block Spec Section 1.8 response signals.
    """

    updatepc_pred_taken: bool = False  # Branch predicted taken
    updatepc_next_pc: int = 0  # Predicted next PC, PCStateWidth=64

    def to_dict(self) -> Dict[str, Any]:
        return {
            "updatepc_pred_taken": bool(self.updatepc_pred_taken),
            "updatepc_next_pc": _u64(self.updatepc_next_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "UpdatePCResp":
        return cls(
            updatepc_pred_taken=d.get("updatepc_pred_taken", False),
            updatepc_next_pc=d.get("updatepc_next_pc", 0),
        )

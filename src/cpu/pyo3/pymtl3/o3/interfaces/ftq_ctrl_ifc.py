"""FTQ control interface (Section 3.5).

BAC communicates with the FTQ via direct control method calls.
In hardware, these translate to point-to-point control signals.

Spec reference: Section 3.5 BAC <-> FTQ Control.
"""

from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
)

from ..params import O3Params as P
from .types import (
    _u8,
    _u64,
)


@dataclass
class FTQInsertReq:
    """FTQ insert request — BAC inserts a completed fetch target.

    Spec reference: Section 3.1 bac_to_ftq signals, Section 3.5 ftq_insert_valid.
    """

    ftq_entry_valid: bool = False  # Fetch target entry is valid this cycle
    ftq_bb_idx: int = 0  # Basic block index, BasicBlockIdxWidth=8
    ftq_tid: int = 0  # Thread ID, ThreadIdWidth=log2(MaxThreads)
    ftq_start_pc: int = 0  # Start PC of the basic block, AddrWidth=64
    ftq_end_pc: int = 0  # End PC of the basic block, AddrWidth=64
    ftq_pred_target: int = (
        0  # Predicted target PC (valid only when is_branch=1)
    )
    ftq_is_branch: bool = False  # Basic block ends with a branch (BTB hit)
    ftq_branch_taken: bool = False  # Branch predicted taken
    ftq_branch_type: int = 0  # Branch type from BTB, BranchTypeWidth=3
    ftq_bpu_history_valid: bool = False  # BPU history anchor is valid

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_entry_valid": bool(self.ftq_entry_valid),
            "ftq_bb_idx": _u8(self.ftq_bb_idx),
            "ftq_tid": self.ftq_tid,
            "ftq_start_pc": _u64(self.ftq_start_pc),
            "ftq_end_pc": _u64(self.ftq_end_pc),
            "ftq_pred_target": _u64(self.ftq_pred_target),
            "ftq_is_branch": bool(self.ftq_is_branch),
            "ftq_branch_taken": bool(self.ftq_branch_taken),
            "ftq_branch_type": _u8(self.ftq_branch_type),
            "ftq_bpu_history_valid": bool(self.ftq_bpu_history_valid),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FTQInsertReq":
        return cls(
            ftq_entry_valid=d.get("ftq_entry_valid", False),
            ftq_bb_idx=d.get("ftq_bb_idx", 0),
            ftq_tid=d.get("ftq_tid", 0),
            ftq_start_pc=d.get("ftq_start_pc", 0),
            ftq_end_pc=d.get("ftq_end_pc", 0),
            ftq_pred_target=d.get("ftq_pred_target", 0),
            ftq_is_branch=d.get("ftq_is_branch", False),
            ftq_branch_taken=d.get("ftq_branch_taken", False),
            ftq_branch_type=d.get("ftq_branch_type", 0),
            ftq_bpu_history_valid=d.get("ftq_bpu_history_valid", False),
        )


@dataclass
class FTQStatusResp:
    """FTQ status response — BAC reads FTQ status flags.

    Spec reference: Section 3.5 ftq_is_full/locked/ready/empty signals.
    All status flags are combinational (same-cycle reads).
    """

    ftq_is_full: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # FTQ is full (back-pressure)
    ftq_is_locked: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # FTQ is locked (complex instruction)
    ftq_is_ready: List[bool] = field(
        default_factory=lambda: [True] * P.MaxThreads
    )  # FTQ is valid/ready (not Invalid)
    ftq_is_empty: List[bool] = field(
        default_factory=lambda: [True] * P.MaxThreads
    )  # FTQ is empty
    ftq_entry_count: int = 0  # max FTQEntries

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_is_full": list(self.ftq_is_full),
            "ftq_is_locked": list(self.ftq_is_locked),
            "ftq_is_ready": list(self.ftq_is_ready),
            "ftq_is_empty": list(self.ftq_is_empty),
            "ftq_entry_count": self.ftq_entry_count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FTQStatusResp":
        return cls(
            ftq_is_full=d.get("ftq_is_full", [False] * P.MaxThreads),
            ftq_is_locked=d.get("ftq_is_locked", [False] * P.MaxThreads),
            ftq_is_ready=d.get("ftq_is_ready", [True] * P.MaxThreads),
            ftq_is_empty=d.get("ftq_is_empty", [True] * P.MaxThreads),
            ftq_entry_count=d.get("ftq_entry_count", 0),
        )

"""FTQ backward iteration interface (Spec Section 3.5.1).

BAC's squashBpuHistories() iterates backward over FTQ entries.
Synchronous iteration method with register-stored state.

Spec reference: Section 3.5.1 BPU-Squash Iteration Interface.
Design decision: Synchronous iter_backward() returns list of entries; caller drives iteration.
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)


@dataclass
class IterEntryResp:
    """Current iteration entry data.

    Spec reference: Section 3.5.1 ftq_iter_entry.
    Note: ft_seqnum is bypassed per Section 9.2 design choice.
    """

    start_pc: int = 0  # Start PC of the basic block, PCStateWidth=64
    end_pc: int = 0  # End PC of the basic block, PCStateWidth=64
    pred_target: int = 0  # Predicted target PC, PCStateWidth=64
    is_branch: bool = False  # Basic block ends with a branch
    branch_taken: bool = False  # Branch predicted taken
    bb_idx: int = (
        0  # Basic block index (StorageManager index), BasicBlockIdxWidth=8
    )
    bpu_history_valid: bool = False  # BPU history anchor is valid

    def to_dict(self) -> Dict[str, Any]:
        return {
            "start_pc": self.start_pc,
            "end_pc": self.end_pc,
            "pred_target": self.pred_target,
            "is_branch": bool(self.is_branch),
            "branch_taken": bool(self.branch_taken),
            "bb_idx": self.bb_idx & 0xFF,
            "bpu_history_valid": bool(self.bpu_history_valid),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IterEntryResp":
        return cls(
            start_pc=d.get("start_pc", 0),
            end_pc=d.get("end_pc", 0),
            pred_target=d.get("pred_target", 0),
            is_branch=d.get("is_branch", False),
            branch_taken=d.get("branch_taken", False),
            bb_idx=d.get("bb_idx", 0),
            bpu_history_valid=d.get("bpu_history_valid", False),
        )

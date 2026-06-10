from dataclasses import dataclass
from typing import (
    Any,
    Dict,
    Optional,
)

from .types import (
    _u8,
    _u16,
    _u64,
)


@dataclass
class FtqHeadEntry:
    """FTQ head entry data for Fetch consumption.

    Spec reference: Section 2.1 FTQ Entry Structure, Section 3.2 ftq_head_entry.
    Note: ft_seqnum is bypassed (not stored in SRAM), forwarded from bac_to_ftq.
    Note: actually_taken is stored in BPU metadata, not in FTQ entry.
    """

    ft_seqnum: int = (
        0  # Fetch target sequence number (bypassed from bac_to_ftq), FTSeqNumWidth=16
    )
    start_pc: int = 0  # Start PC of the basic block, PCStateWidth=64
    end_pc: int = 0  # End PC of the basic block, PCStateWidth=64
    pred_target: int = (
        0  # Predicted target PC (valid when is_branch=1), PCStateWidth=64
    )
    is_branch: bool = False  # Basic block ends with a branch (BTB hit)
    branch_taken: bool = False  # Branch predicted taken
    bpred_hist: int = 0  # BPU history anchor/index, HistPtrWidth=8
    bpu_history_valid: bool = False  # BPU history anchor is valid

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ft_seqnum": _u16(self.ft_seqnum),
            "start_pc": _u64(self.start_pc),
            "end_pc": _u64(self.end_pc),
            "pred_target": _u64(self.pred_target),
            "is_branch": bool(self.is_branch),
            "branch_taken": bool(self.branch_taken),
            "bpred_hist": _u8(self.bpred_hist),
            "bpu_history_valid": bool(self.bpu_history_valid),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FtqHeadEntry":
        return cls(
            ft_seqnum=d.get("ft_seqnum", 0),
            start_pc=d.get("start_pc", 0),
            end_pc=d.get("end_pc", 0),
            pred_target=d.get("pred_target", 0),
            is_branch=d.get("is_branch", False),
            branch_taken=d.get("branch_taken", False),
            bpred_hist=d.get("bpred_hist", 0),
            bpu_history_valid=d.get("bpu_history_valid", False),
        )


@dataclass
class FtqToFetchReq:
    """FTQ → Fetch request (Section 3.2, Section 7.7).

    Single-entry consumption model: Fetch reads one head entry at a time.
    ftq_empty omitted per spec Section 9.5 (redundant with entry_count).
    """

    ftq_head_valid: bool = (
        False  # Head entry is valid and ready for consumption
    )
    ftq_head_entry: Optional[FtqHeadEntry] = (
        None  # Head entry data (valid when ftq_head_valid=1)
    )
    ftq_head_ready: bool = False  # isHeadReady: status != Invalid && count > 0
    ftq_entry_count: int = (
        0  # Number of valid entries for the thread, log2(FTQSize+1) bits
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_head_valid": bool(self.ftq_head_valid),
            "ftq_head_entry": (
                self.ftq_head_entry.to_dict() if self.ftq_head_entry else None
            ),
            "ftq_head_ready": bool(self.ftq_head_ready),
            "ftq_entry_count": self.ftq_entry_count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FtqToFetchReq":
        entry_d = d.get("ftq_head_entry")
        return cls(
            ftq_head_valid=d.get("ftq_head_valid", False),
            ftq_head_entry=(
                FtqHeadEntry.from_dict(entry_d) if entry_d else None
            ),
            ftq_head_ready=d.get("ftq_head_ready", False),
            ftq_entry_count=d.get("ftq_entry_count", 0),
        )

"""FTQ read_head interface (Spec Section 3.2).

Fetch reads the head entry for I-cache access.
Combinational (same-cycle) read.

Spec reference: Section 3.2 ftq_to_fetch.
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
    Optional,
)


@dataclass
class ReadHeadReq:
    """Read head request from Fetch.

    Spec reference: Section 3.2 ftq_head_entry access.
    """

    tid: int = 0  # Thread ID, MaxThreadBits (4 bits max)

    def to_dict(self) -> Dict[str, Any]:
        return {"tid": self.tid}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ReadHeadReq":
        return cls(tid=d.get("tid", 0))


@dataclass
class FTQHeadEntry:
    """FTQ head entry data (combinational output to Fetch).

    Spec reference: Section 2.1 FTQ Entry Structure, Section 3.2 ftq_head_entry.
    Note: ft_seqnum is bypassed (not stored in SRAM), forwarded from bac_to_ftq.
    Note: actually_taken is stored in BPU metadata, not in FTQ entry.
    """

    ft_seqnum: int = (
        0  # Fetch target sequence number (bypassed from bac_to_ftq), FTSeqNumWidth=16
    )
    start_pc: int = 0  # Start PC of the basic block, PCStateWidth=64
    end_pc: int = 0  # End PC of the basic block, PCStateWidth=64
    pred_target: int = 0  # Predicted target PC, PCStateWidth=64 (valid when is_branch=1)
    is_branch: bool = False  # Basic block ends with a branch (BTB hit)
    branch_taken: bool = False  # Branch predicted taken
    bpred_hist: int = 0  # BPU history anchor/index, HistPtrWidth=8
    bpu_history_valid: bool = False  # BPU history anchor is valid

    # Computed properties (Spec Section 2.1)
    def start_address(self) -> int:
        """Start PC as raw address. Spec: ftq.hh:117-121."""
        return self.start_pc

    def end_address(self) -> int:
        """End PC as raw address. MaxAddr if invalid. Spec: ftq.hh:123-128."""
        return self.end_pc

    def size(self) -> int:
        """Byte span from start to end. Spec: ftq.hh:130-135."""
        return self.end_address() - self.start_address()

    def in_range(self, addr: int) -> bool:
        """Whether addr falls within the FT's PC range (both bounds inclusive).
        Spec: ftq.hh:137-141.
        """
        return self.start_address() <= addr <= self.end_address()

    def is_exit_inst(self, addr: int) -> bool:
        """Whether addr is the exit instruction PC. Spec: ftq.hh:143-147."""
        return addr == self.end_address()

    def is_exit_branch(self, addr: int) -> bool:
        """Whether addr is exit instruction AND it is a branch.
        Spec: ftq.hh:149-153.
        """
        return self.is_exit_inst(addr) and self.is_branch

    def has_exceeded(self, addr: int) -> bool:
        """Whether addr has gone past the FT's range (exclusive upper bound).
        Spec: ftq.hh:155-159.
        """
        return addr > self.end_address()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ft_seqnum": self.ft_seqnum & 0xFFFF,
            "start_pc": self.start_pc,
            "end_pc": self.end_pc,
            "pred_target": self.pred_target,
            "is_branch": bool(self.is_branch),
            "branch_taken": bool(self.branch_taken),
            "bpred_hist": self.bpred_hist & 0xFF,
            "bpu_history_valid": bool(self.bpu_history_valid),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FTQHeadEntry":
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
class ReadHeadResp:
    """Read head response from FTQ.

    Spec reference: Section 3.2 ftq_to_fetch signals.
    """

    head_valid: bool = False  # Head entry is valid and ready for consumption
    head_entry: Optional[FTQHeadEntry] = (
        None  # Head entry data (valid when head_valid=1)
    )
    head_ready: bool = False  # isHeadReady: status != Invalid && count > 0
    entry_count: int = (
        0  # Number of valid entries for the thread, log2(FTQSize+1) bits
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "head_valid": bool(self.head_valid),
            "head_entry": (
                self.head_entry.to_dict() if self.head_entry else None
            ),
            "head_ready": bool(self.head_ready),
            "entry_count": self.entry_count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ReadHeadResp":
        entry_d = d.get("head_entry")
        return cls(
            head_valid=d.get("head_valid", False),
            head_entry=FTQHeadEntry.from_dict(entry_d) if entry_d else None,
            head_ready=d.get("head_ready", False),
            entry_count=d.get("entry_count", 0),
        )

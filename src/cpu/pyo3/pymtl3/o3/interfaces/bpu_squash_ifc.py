"""BPU squash request interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Omitted per spec: bpu_squash_from_commit (statistics-only, no functional effect).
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
    _u48,
    _u64,
)


@dataclass
class BPUSquashReq:
    """BPU squash request (Section 8.4)"""

    bpu_squash_valid: bool = False  # squash valid
    bpu_squash_type: int = 0  # 0=simple, 1=corrective (1 bit)
    bpu_squash_seqnum: int = 0  # sequence number to squash, SeqNumWidth=48
    bpu_squash_tid: int = 0  # thread ID
    bpu_squash_target: int = (
        0  # target address, AddrWidth=64 (valid only when type=1)
    )
    bpu_squash_taken: bool = False  # taken direction (valid only when type=1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_squash_valid": bool(self.bpu_squash_valid),
            "bpu_squash_type": self.bpu_squash_type & 0x1,
            "bpu_squash_seqnum": _u48(self.bpu_squash_seqnum),
            "bpu_squash_tid": self.bpu_squash_tid,
            "bpu_squash_target": _u64(self.bpu_squash_target),
            "bpu_squash_taken": bool(self.bpu_squash_taken),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUSquashReq":
        return cls(
            bpu_squash_valid=d.get("bpu_squash_valid", False),
            bpu_squash_type=d.get("bpu_squash_type", 0),
            bpu_squash_seqnum=d.get("bpu_squash_seqnum", 0),
            bpu_squash_tid=d.get("bpu_squash_tid", 0),
            bpu_squash_target=d.get("bpu_squash_target", 0),
            bpu_squash_taken=d.get("bpu_squash_taken", False),
        )


@dataclass
class BPUSquashHistoryReq:
    """BPU squash_history request (Section 3.4.5).

    Reverts a single BPU history entry identified by anchor index.
    Used by BAC's squashBpuHistories() to rollback speculative history.
    """

    squash_history_valid: bool = False  # squash history valid
    squash_history_anchor: int = 0  # history anchor index, HistPtrWidth=8
    squash_history_tid: int = 0  # thread ID, ThreadIdWidth

    def to_dict(self) -> Dict[str, Any]:
        return {
            "squash_history_valid": bool(self.squash_history_valid),
            "squash_history_anchor": self.squash_history_anchor & 0xFF,
            "squash_history_tid": self.squash_history_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUSquashHistoryReq":
        return cls(
            squash_history_valid=d.get("squash_history_valid", False),
            squash_history_anchor=d.get("squash_history_anchor", 0),
            squash_history_tid=d.get("squash_history_tid", 0),
        )

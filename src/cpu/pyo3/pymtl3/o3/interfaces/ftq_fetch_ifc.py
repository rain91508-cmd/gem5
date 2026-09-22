from dataclasses import dataclass
from typing import (
    Any,
    Dict,
    Optional,
)

from .ftq_read_head_ifc import FTQHeadEntry
from .types import (
    _u8,
    _u64,
)


@dataclass
class FtqToFetchReq:
    """FTQ → Fetch request (Section 3.2, Section 7.7).

    Single-entry consumption model: Fetch reads one head entry at a time.
    ftq_empty omitted per spec Section 9.5 (redundant with entry_count).
    ftq_tid: thread ID (-1 = apply to all threads, per-thread otherwise).
    """

    ftq_head_valid: bool = (
        False  # Head entry is valid and ready for consumption
    )
    ftq_head_entry: Optional[FTQHeadEntry] = (
        None  # Head entry data (valid when ftq_head_valid=1)
    )
    ftq_head_ready: bool = False  # isHeadReady: status != Invalid && count > 0
    ftq_entry_count: int = (
        0  # Number of valid entries for the thread, log2(FTQSize+1) bits
    )
    ftq_tid: int = -1  # Thread ID (-1 = apply to all threads)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_head_valid": bool(self.ftq_head_valid),
            "ftq_head_entry": (
                self.ftq_head_entry.to_dict() if self.ftq_head_entry else None
            ),
            "ftq_head_ready": bool(self.ftq_head_ready),
            "ftq_entry_count": self.ftq_entry_count,
            "ftq_tid": self.ftq_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FtqToFetchReq":
        entry_d = d.get("ftq_head_entry")
        return cls(
            ftq_head_valid=d.get("ftq_head_valid", False),
            ftq_head_entry=(
                FTQHeadEntry.from_dict(entry_d) if entry_d else None
            ),
            ftq_head_ready=d.get("ftq_head_ready", False),
            ftq_entry_count=d.get("ftq_entry_count", 0),
            ftq_tid=d.get("ftq_tid", -1),
        )

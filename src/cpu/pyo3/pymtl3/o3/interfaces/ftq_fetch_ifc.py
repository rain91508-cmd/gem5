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
    FaultInfo,
    PhysRegId,
    RegId,
    _u32,
    _u48,
    _u64,
)


@dataclass
class FtqToFetchReq:
    """FTQ → Fetch request (Section 3.1.2)"""

    ftq_entries: List[dict] = field(default_factory=list)
    ftq_entry_count: int = 0
    ftq_empty: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    ftq_full: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    ftq_head_ready: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    ftq_squash_valid: bool = False
    ftq_squash_tid: int = 0
    ftq_lock_valid: bool = False
    ftq_lock_tid: int = 0
    ftq_invalidate_valid: bool = False
    ftq_invalidate_tid: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_entries": list(self.ftq_entries),
            "ftq_entry_count": self.ftq_entry_count,
            "ftq_empty": [bool(v) for v in self.ftq_empty],
            "ftq_full": [bool(v) for v in self.ftq_full],
            "ftq_head_ready": [bool(v) for v in self.ftq_head_ready],
            "ftq_squash_valid": bool(self.ftq_squash_valid),
            "ftq_squash_tid": self.ftq_squash_tid,
            "ftq_lock_valid": bool(self.ftq_lock_valid),
            "ftq_lock_tid": self.ftq_lock_tid,
            "ftq_invalidate_valid": bool(self.ftq_invalidate_valid),
            "ftq_invalidate_tid": self.ftq_invalidate_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FtqToFetchReq":
        return cls(
            ftq_entries=d.get("ftq_entries", []),
            ftq_entry_count=d.get("ftq_entry_count", 0),
            ftq_empty=d.get("ftq_empty", [False] * P.MaxThreads),
            ftq_full=d.get("ftq_full", [False] * P.MaxThreads),
            ftq_head_ready=d.get("ftq_head_ready", [False] * P.MaxThreads),
            ftq_squash_valid=d.get("ftq_squash_valid", False),
            ftq_squash_tid=d.get("ftq_squash_tid", 0),
            ftq_lock_valid=d.get("ftq_lock_valid", False),
            ftq_lock_tid=d.get("ftq_lock_tid", 0),
            ftq_invalidate_valid=d.get("ftq_invalidate_valid", False),
            ftq_invalidate_tid=d.get("ftq_invalidate_tid", 0),
        )

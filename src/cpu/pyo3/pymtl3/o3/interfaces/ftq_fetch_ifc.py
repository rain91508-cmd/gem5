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
    ftq_empty: bool = True
    ftq_full: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_entries": list(self.ftq_entries),
            "ftq_entry_count": self.ftq_entry_count,
            "ftq_empty": bool(self.ftq_empty),
            "ftq_full": [bool(v) for v in self.ftq_full],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FtqToFetchReq":
        return cls(
            ftq_entries=d.get("ftq_entries", []),
            ftq_entry_count=d.get("ftq_entry_count", 0),
            ftq_empty=d.get("ftq_empty", True),
            ftq_full=d.get("ftq_full", [False] * P.MaxThreads),
        )

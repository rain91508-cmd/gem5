"""BPU insert request interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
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
class BPUInsertReq:
    """BPU insert request (Section 8.4)"""

    bpu_insert_history_valid: bool = False  # history entry is valid
    bpu_insert_history_ptr: int = 0  # history pointer, HistPtrWidth=8
    bpu_insert_history_tid: int = (
        0  # thread ID for per-thread history tracking
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_insert_history_valid": bool(self.bpu_insert_history_valid),
            "bpu_insert_history_ptr": _u8(self.bpu_insert_history_ptr),
            "bpu_insert_history_tid": _u8(self.bpu_insert_history_tid),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUInsertReq":
        return cls(
            bpu_insert_history_valid=d.get("bpu_insert_history_valid", False),
            bpu_insert_history_ptr=d.get("bpu_insert_history_ptr", 0),
            bpu_insert_history_tid=d.get("bpu_insert_history_tid", 0),
        )

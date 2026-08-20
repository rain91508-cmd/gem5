"""BPU update request interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Omitted per spec: bpu_squash_from_commit (statistics-only, no functional effect).
Batch commit model: BPU walks hist_buf from head[tid] forward, committing entries up to bb_idx.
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
class BPUUpdateReq:
    """BPU update request (Section 8.4)"""

    bpu_update_valid: bool = False  # update valid
    bpu_update_bb_idx: int = (
        0  # BasicBlockIdxWidth=8, walk boundary for batch commit
    )
    bpu_update_tid: int = 0  # ThreadIdWidth=log2(MaxThreads)
    bpu_update_tgt_end: bool = (
        False  # ADR 0016: committed head is block terminal (gates hist release)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_update_valid": bool(self.bpu_update_valid),
            "bpu_update_bb_idx": _u8(self.bpu_update_bb_idx),
            "bpu_update_tid": self.bpu_update_tid,
            "bpu_update_tgt_end": bool(self.bpu_update_tgt_end),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUUpdateReq":
        return cls(
            bpu_update_valid=d.get("bpu_update_valid", False),
            bpu_update_bb_idx=d.get("bpu_update_bb_idx", 0),
            bpu_update_tid=d.get("bpu_update_tid", 0),
            bpu_update_tgt_end=d.get("bpu_update_tgt_end", False),
        )

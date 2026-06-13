"""BPU update request interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Omitted per spec: bpu_squash_from_commit (statistics-only, no functional effect).
Batch commit model: BPU walks hist_buf from head[tid] forward, committing entries with seqnum <= done_seqnum.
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
    _u48,
    _u64,
)


@dataclass
class BPUUpdateReq:
    """BPU update request (Section 8.4)"""

    bpu_update_valid: bool = False  # update valid
    bpu_update_done_seqnum: int = 0  # SeqNumWidth=48, walk boundary for batch commit
    bpu_update_tid: int = 0  # ThreadIdWidth=log2(MaxThreads)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_update_valid": bool(self.bpu_update_valid),
            "bpu_update_done_seqnum": _u48(self.bpu_update_done_seqnum),
            "bpu_update_tid": self.bpu_update_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUUpdateReq":
        return cls(
            bpu_update_valid=d.get("bpu_update_valid", False),
            bpu_update_done_seqnum=d.get("bpu_update_done_seqnum", 0),
            bpu_update_tid=d.get("bpu_update_tid", 0),
        )

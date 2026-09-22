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
    Optional,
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
    # --- I6 (plan-set 2026-09-22, Fix 3): `None` is the validity guard ------
    # `0` is a LEGAL allocated row index, so it cannot mean "absent".  A
    # commit whose `bb_idx` is unknown carries `None`, and the BPU's commit
    # release (BPredUnit_CL_v2 §3.3) must skip rather than free row 0.
    # Out of band, so no sentinel collides with a legal index.
    bpu_update_bb_idx: Optional[int] = (
        None  # BasicBlockIdxWidth=8, walk boundary for batch commit
    )
    bpu_update_tid: int = 0  # ThreadIdWidth=log2(MaxThreads)
    bpu_update_tgt_end: bool = (
        False  # ADR 0016: committed head is block terminal (gates hist release)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_update_valid": bool(self.bpu_update_valid),
            # `_u8(None)` raises TypeError (`types.py:35`), so the guard is
            # masked only when a value is present.  Masking `None` to 0 here
            # is exactly the bug I6 removes — do not "fix" it that way.
            "bpu_update_bb_idx": (
                None
                if self.bpu_update_bb_idx is None
                else _u8(self.bpu_update_bb_idx)
            ),
            "bpu_update_tid": self.bpu_update_tid,
            "bpu_update_tgt_end": bool(self.bpu_update_tgt_end),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUUpdateReq":
        return cls(
            bpu_update_valid=d.get("bpu_update_valid", False),
            # `None` (absent bb_idx) round-trips; a missing key is now
            # "unknown", never a silent 0 that names a real row.
            bpu_update_bb_idx=d.get("bpu_update_bb_idx", None),
            bpu_update_tid=d.get("bpu_update_tid", 0),
            bpu_update_tgt_end=d.get("bpu_update_tgt_end", False),
        )

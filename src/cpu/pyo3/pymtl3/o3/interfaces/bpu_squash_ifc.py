"""BPU squash request interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Merged interface: squash_req combines corrective/simple squash with
bulk history squash_to. The `oldest_anchor` field triggers BPU's
internal squash_to() on all sub-predictor checkpoint SRAMs before
processing the corrective/simple squash.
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
    _u64,
)


@dataclass
class BPUSquashReq:
    """BPU squash request (merged corrective/simple + history squash).

    Combines the former squash_req and squash_history_req into one
    interface. BAC queries FTQ for the oldest anchor bb_idx, then
    issues a single bpu_squash() call with both the anchor (for
    squash_to on all sub-predictor SRAMs) and the corrective/simple
    squash parameters.

    Fields:
      - oldest_anchor: Oldest bb_idx with bpu_history_valid == 1 in FTQ.
        BPU performs squash_to(oldest_anchor) on all sub-predictor
        checkpoint SRAMs before processing the corrective/simple squash.
        Set to -1 if no anchor exists (no BPU history to restore).
      - type: 0 = Simple (trap), 1 = Corrective (mispredict, RAS fix).
      - bb_idx: Checkpoint index for the squash boundary.
      - target/taken: Valid only when type=1 (corrective).
    """

    bpu_squash_valid: bool = False  # squash valid
    bpu_squash_type: int = 0  # 0=simple, 1=corrective (1 bit)
    bpu_squash_bb_idx: int = 0  # basic block index, BasicBlockIdxWidth=8
    bpu_squash_tid: int = 0  # thread ID
    bpu_squash_target: int = (
        0  # target address, AddrWidth=64 (valid only when type=1)
    )
    bpu_squash_taken: bool = False  # taken direction (valid only when type=1)
    bpu_squash_oldest_anchor: int = (
        -1
    )  # oldest bb_idx with bpu_history_valid, -1 if none

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_squash_valid": bool(self.bpu_squash_valid),
            "bpu_squash_type": self.bpu_squash_type & 0x1,
            "bpu_squash_bb_idx": _u8(self.bpu_squash_bb_idx),
            "bpu_squash_tid": self.bpu_squash_tid,
            "bpu_squash_target": _u64(self.bpu_squash_target),
            "bpu_squash_taken": bool(self.bpu_squash_taken),
            "bpu_squash_oldest_anchor": self.bpu_squash_oldest_anchor & 0xFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUSquashReq":
        return cls(
            bpu_squash_valid=d.get("bpu_squash_valid", False),
            bpu_squash_type=d.get("bpu_squash_type", 0),
            bpu_squash_bb_idx=d.get("bpu_squash_bb_idx", 0),
            bpu_squash_tid=d.get("bpu_squash_tid", 0),
            bpu_squash_target=d.get("bpu_squash_target", 0),
            bpu_squash_taken=d.get("bpu_squash_taken", False),
            bpu_squash_oldest_anchor=d.get("bpu_squash_oldest_anchor", -1),
        )

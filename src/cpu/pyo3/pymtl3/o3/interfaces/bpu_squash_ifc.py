"""BPU squash request interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Merged interface: squash_req combines corrective/simple squash with
bulk history squash_to via the bb_idx field.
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

    bb_idx semantics:
      - type=1 (corrective): bb_idx = mispredicted branch's bb_idx.
        BPU does squash_to(bb_idx) on all sub-predictor SRAMs, which
        restores state to the mispredicted branch's checkpoint (subsuming
        the bulk history squash), then corrects the entry at bb_idx.
      - type=0 (simple): bb_idx = ftq_anchor_idx (oldest FTQ anchor).
        BPU does squash_to(bb_idx) to restore to pre-FTQ state.
    """

    bpu_squash_valid: bool = False  # squash valid
    bpu_squash_type: int = 0  # 0=simple, 1=corrective (1 bit)
    bpu_squash_bb_idx: int = 0  # For type=0: oldest FTQ anchor. For type=1: mispredicted branch bb_idx
    bpu_squash_tid: int = 0  # thread ID
    bpu_squash_pc: int = (
        0  # Mispredicted branch PC (corrective) or squash redirect PC (simple)
    )
    bpu_squash_target: int = (
        0  # Corrected target, AddrWidth=64 (valid only when type=1)
    )
    bpu_squash_taken: bool = False  # Actual direction (valid only when type=1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_squash_valid": bool(self.bpu_squash_valid),
            "bpu_squash_type": self.bpu_squash_type & 0x1,
            "bpu_squash_bb_idx": _u8(self.bpu_squash_bb_idx),
            "bpu_squash_tid": self.bpu_squash_tid,
            "bpu_squash_pc": _u64(self.bpu_squash_pc),
            "bpu_squash_target": _u64(self.bpu_squash_target),
            "bpu_squash_taken": bool(self.bpu_squash_taken),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUSquashReq":
        return cls(
            bpu_squash_valid=d.get("bpu_squash_valid", False),
            bpu_squash_type=d.get("bpu_squash_type", 0),
            bpu_squash_bb_idx=d.get("bpu_squash_bb_idx", 0),
            bpu_squash_tid=d.get("bpu_squash_tid", 0),
            bpu_squash_pc=d.get("bpu_squash_pc", 0),
            bpu_squash_target=d.get("bpu_squash_target", 0),
            bpu_squash_taken=d.get("bpu_squash_taken", False),
        )

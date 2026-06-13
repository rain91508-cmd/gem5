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
    _u64,
)


@dataclass
class BPUSquashReq:
    """BPU squash request (Section 8.4)"""

    bpu_squash_valid: bool = False  # squash valid
    bpu_squash_type: int = 0  # 0=simple, 1=corrective (1 bit)
    bpu_squash_bb_idx: int = 0  # basic block index, BasicBlockIdxWidth=8
    bpu_squash_tid: int = 0  # thread ID
    bpu_squash_target: int = (
        0  # target address, AddrWidth=64 (valid only when type=1)
    )
    bpu_squash_taken: bool = False  # taken direction (valid only when type=1)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_squash_valid": bool(self.bpu_squash_valid),
            "bpu_squash_type": self.bpu_squash_type & 0x1,
            "bpu_squash_bb_idx": _u8(self.bpu_squash_bb_idx),
            "bpu_squash_tid": self.bpu_squash_tid,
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
            bpu_squash_target=d.get("bpu_squash_target", 0),
            bpu_squash_taken=d.get("bpu_squash_taken", False),
        )


@dataclass
class BPUSquashToReq:
    """BPU bulk squash_to request (Frontend Spec Section 3.5.2).

    Replaces per-entry squashHistory() with O(1) bulk squash.
    The anchor is a hist_ptr (index into BPredUnit's history buffer).
    BPredUnit looks up the history entry at anchor to find the
    sub-predictor checkpoint indices, then calls squash_to on
    each sub-predictor's checkpoint SRAM.

    Spec reference: Frontend_Block_Spec.md Section 3.5.2, BPredUnit
    Block Spec Section 2.6 (squashHistory eliminated), Section 2.7
    (squashBpuHistories eliminated).
    """

    bpu_squash_to_valid: bool = False  # squash_to valid
    bpu_squash_to_tid: int = 0  # thread ID, ThreadIdWidth
    bpu_squash_to_bb_idx: int = -1  # bb_idx anchor index, HistPtrWidth=8

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_squash_to_valid": bool(self.bpu_squash_to_valid),
            "bpu_squash_to_tid": self.bpu_squash_to_tid,
            "bpu_squash_to_bb_idx": self.bpu_squash_to_bb_idx & 0xFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUSquashToReq":
        return cls(
            bpu_squash_to_valid=d.get("bpu_squash_to_valid", False),
            bpu_squash_to_tid=d.get("bpu_squash_to_tid", 0),
            bpu_squash_to_bb_idx=d.get("bpu_squash_to_bb_idx", -1),
        )

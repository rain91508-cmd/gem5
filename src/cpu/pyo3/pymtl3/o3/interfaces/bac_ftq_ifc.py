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
    _u8,
    _u32,
    _u48,
    _u64,
)


def _u16(val: int) -> int:
    return int(val) & 0xFFFF


@dataclass
class BacToFtqReq:
    """BAC → FTQ request (Section 3.1.1)"""

    ftq_entry_valid: bool = False
    ftq_seqnum: int = 0  # FTSeqNumWidth=16
    ftq_tid: int = 0  # MaxThreadBits (4 bits max)
    ftq_start_pc: int = 0  # AddrWidth=64
    ftq_end_pc: int = 0  # AddrWidth=64
    ftq_pred_target: int = 0  # AddrWidth=64
    ftq_is_branch: bool = False
    ftq_branch_taken: bool = False
    ftq_bpred_hist: int = 0  # HistPtrWidth=8

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_entry_valid": bool(self.ftq_entry_valid),
            "ftq_seqnum": _u16(self.ftq_seqnum),
            "ftq_tid": int(self.ftq_tid) & 0xF,
            "ftq_start_pc": _u64(self.ftq_start_pc),
            "ftq_end_pc": _u64(self.ftq_end_pc),
            "ftq_pred_target": _u64(self.ftq_pred_target),
            "ftq_is_branch": bool(self.ftq_is_branch),
            "ftq_branch_taken": bool(self.ftq_branch_taken),
            "ftq_bpred_hist": _u8(self.ftq_bpred_hist),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BacToFtqReq":
        return cls(
            ftq_entry_valid=d.get("ftq_entry_valid", False),
            ftq_seqnum=d.get("ftq_seqnum", 0),
            ftq_tid=d.get("ftq_tid", 0),
            ftq_start_pc=d.get("ftq_start_pc", 0),
            ftq_end_pc=d.get("ftq_end_pc", 0),
            ftq_pred_target=d.get("ftq_pred_target", 0),
            ftq_is_branch=d.get("ftq_is_branch", False),
            ftq_branch_taken=d.get("ftq_branch_taken", False),
            ftq_bpred_hist=_u8(d.get("ftq_bpred_hist", 0)),
        )


@dataclass
class BacToFtqResp:
    """BAC → FTQ response (Section 3.1.1)"""

    ftq_full: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    ftq_entry_count: int = 0  # log2(FTQSize+1) bits

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_full": [bool(v) for v in self.ftq_full],
            "ftq_entry_count": self.ftq_entry_count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BacToFtqResp":
        return cls(
            ftq_full=d.get("ftq_full", [False] * P.MaxThreads),
            ftq_entry_count=d.get("ftq_entry_count", 0),
        )

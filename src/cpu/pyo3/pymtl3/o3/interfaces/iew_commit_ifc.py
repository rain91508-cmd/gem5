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
class IEWCommitMispredictInst:
    """Mispredicted instruction fields for IEW → Commit (Section 3.4.5)"""

    ic_misp_inst_seqnum: int = 0
    ic_misp_inst_tid: int = 0
    ic_misp_inst_pc: int = 0
    ic_misp_inst_pred_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ic_misp_inst_seqnum": _u48(self.ic_misp_inst_seqnum),
            "ic_misp_inst_tid": self.ic_misp_inst_tid,
            "ic_misp_inst_pc": _u64(self.ic_misp_inst_pc),
            "ic_misp_inst_pred_pc": _u64(self.ic_misp_inst_pred_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEWCommitMispredictInst":
        return cls(
            ic_misp_inst_seqnum=d.get("ic_misp_inst_seqnum", 0),
            ic_misp_inst_tid=d.get("ic_misp_inst_tid", 0),
            ic_misp_inst_pc=d.get("ic_misp_inst_pc", 0),
            ic_misp_inst_pred_pc=d.get("ic_misp_inst_pred_pc", 0),
        )


@dataclass
class IEWToCommitReq:
    """IEW → Commit request (Section 3.1.7)"""

    ic_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    ic_mispredict_inst: List[IEWCommitMispredictInst] = field(
        default_factory=list
    )
    ic_next_pc: List[int] = field(default_factory=lambda: [0] * P.MaxThreads)
    ic_squash_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    ic_include_squash_inst: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    ic_branch_taken: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ic_squash": [bool(v) for v in self.ic_squash],
            "ic_mispredict_inst": [
                inst.to_dict() for inst in self.ic_mispredict_inst
            ],
            "ic_next_pc": [_u64(v) for v in self.ic_next_pc],
            "ic_squash_seqnum": [_u48(v) for v in self.ic_squash_seqnum],
            "ic_include_squash_inst": [
                bool(v) for v in self.ic_include_squash_inst
            ],
            "ic_branch_taken": [bool(v) for v in self.ic_branch_taken],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEWToCommitReq":
        return cls(
            ic_squash=d.get("ic_squash", [False] * P.MaxThreads),
            ic_mispredict_inst=[
                IEWCommitMispredictInst.from_dict(i)
                for i in d.get("ic_mispredict_inst", [])
            ],
            ic_next_pc=d.get("ic_next_pc", [0] * P.MaxThreads),
            ic_squash_seqnum=d.get("ic_squash_seqnum", [0] * P.MaxThreads),
            ic_include_squash_inst=d.get(
                "ic_include_squash_inst", [False] * P.MaxThreads
            ),
            ic_branch_taken=d.get("ic_branch_taken", [False] * P.MaxThreads),
        )

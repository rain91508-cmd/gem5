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
from .backward_ctrl_ifc import BranchResolve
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
    # P1 (plan-set 2026-09-05): ROB slot index of the mispredicted branch.
    # Commit keys its rob_find recovery on rob_idx; seqnum stays as a
    # diagnostic payload.
    ic_misp_rob_idx: int = 0
    # SRE-cancel: the mispredicted branch's SRE id, so Commit's cancel test
    # indexes that SRE directly (a 4:1 lookup, not a 4-way scan).
    ic_misp_sre_id: int = -1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ic_misp_inst_seqnum": _u48(self.ic_misp_inst_seqnum),
            "ic_misp_inst_tid": self.ic_misp_inst_tid,
            "ic_misp_inst_pc": _u64(self.ic_misp_inst_pc),
            "ic_misp_inst_pred_pc": _u64(self.ic_misp_inst_pred_pc),
            "ic_misp_rob_idx": int(self.ic_misp_rob_idx),
            "ic_misp_sre_id": int(self.ic_misp_sre_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEWCommitMispredictInst":
        return cls(
            ic_misp_inst_seqnum=d.get("ic_misp_inst_seqnum", 0),
            ic_misp_inst_tid=d.get("ic_misp_inst_tid", 0),
            ic_misp_inst_pc=d.get("ic_misp_inst_pc", 0),
            ic_misp_inst_pred_pc=d.get("ic_misp_inst_pred_pc", 0),
            ic_misp_rob_idx=d.get("ic_misp_rob_idx", 0),
            ic_misp_sre_id=d.get("ic_misp_sre_id", -1),
        )


@dataclass
class IEWToCommitReq:
    """IEW → Commit request (Section 3.1.7)

    The per-thread lists (ic_squash, ic_next_pc, ic_squash_seqnum,
    ic_include_squash_inst, ic_branch_taken) are sized to max_threads
    via __post_init__. Callers should pass max_threads=cfg_max_threads
    to match the IEW instance's thread count (default P.MaxThreads=1
    preserves backward compatibility).
    """

    # Controls per-thread list sizing (not serialized by to_dict).
    max_threads: int = P.MaxThreads

    ic_squash: List[bool] = field(default_factory=list)
    ic_mispredict_inst: List[IEWCommitMispredictInst] = field(
        default_factory=list
    )
    ic_next_pc: List[int] = field(default_factory=list)
    ic_squash_seqnum: List[int] = field(default_factory=list)
    # 2026-09-25 anchor law: the ROB slot index of the instruction the squash
    # is anchored at.  A memory-ordering violation names its load by seqnum
    # only, and `rob_find` matches identity on `rob_idx`, so Commit could not
    # resolve the load's BB row -> bc_bb_idx stayed -1 -> BAC anchored at the
    # arena's newest row -> `hist_squash_to` freed nothing -> one row stranded
    # per replay (`rv64ua-p-lrsc` arena pin).  Mirrors `ic_misp_rob_idx` on the
    # mispredict path, which already resolves its anchor this way.
    ic_squash_rob_idx: List[int] = field(default_factory=list)
    # SRE-cancel: the requesting instruction's SRE id, per thread.  On the
    # branch-mispredict path the id rides `ic_mispredict_inst[0].ic_misp_sre_id`;
    # on the memory-violation path (empty ic_mispredict_inst) it is plumbed
    # LSQ -> IEW here.  Sentinel -1 = "not supplied" and is a HARD ERROR at
    # Commit's guard (sre_id 0 is a legal epoch, so 0 must not be a sentinel).
    ic_squash_sre_id: List[int] = field(default_factory=list)
    ic_include_squash_inst: List[bool] = field(default_factory=list)
    ic_branch_taken: List[bool] = field(default_factory=list)
    # ADR-0048 P2.3: the RESOLVE event. A SCALAR + embedded tid, not a per-tid
    # list: `IssueWidth_Branch = 1` (params.py:220) bounds branch resolution to
    # one per cycle, and the Decode squash signals already use this shape
    # ("Decode squash can only occur for one thread per cycle (scalar + tid)").
    # IEW fills the OUTCOME half (tid, rob_idx, taken, target, mispredict);
    # Commit fills the STATIC half (pc, size, branch_type, is_uncond, bb_idx)
    # from its O(1) ROB peek -- which is why the join exists at all: the
    # completion bundle carries no pc and the ROB carries no outcome.
    ic_resolve: Optional["BranchResolve"] = None

    def __post_init__(self):
        # Size per-thread lists to max_threads, preserving explicitly-passed
        # values (e.g., from from_dict). Only extends if shorter.
        if len(self.ic_squash) < self.max_threads:
            self.ic_squash.extend(
                [False] * (self.max_threads - len(self.ic_squash))
            )
        if len(self.ic_next_pc) < self.max_threads:
            self.ic_next_pc.extend(
                [0] * (self.max_threads - len(self.ic_next_pc))
            )
        if len(self.ic_squash_seqnum) < self.max_threads:
            self.ic_squash_seqnum.extend(
                [0] * (self.max_threads - len(self.ic_squash_seqnum))
            )
        if len(self.ic_squash_rob_idx) < self.max_threads:
            self.ic_squash_rob_idx.extend(
                [0] * (self.max_threads - len(self.ic_squash_rob_idx))
            )
        # Sentinel -1: a request that never sets its SRE id must NOT silently
        # key on epoch 0 (a legal id), so the default list is -1-filled.
        if len(self.ic_squash_sre_id) < self.max_threads:
            self.ic_squash_sre_id.extend(
                [-1] * (self.max_threads - len(self.ic_squash_sre_id))
            )
        if len(self.ic_include_squash_inst) < self.max_threads:
            self.ic_include_squash_inst.extend(
                [False] * (self.max_threads - len(self.ic_include_squash_inst))
            )
        if len(self.ic_branch_taken) < self.max_threads:
            self.ic_branch_taken.extend(
                [False] * (self.max_threads - len(self.ic_branch_taken))
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ic_squash": [bool(v) for v in self.ic_squash],
            "ic_mispredict_inst": [
                inst.to_dict() for inst in self.ic_mispredict_inst
            ],
            "ic_next_pc": [_u64(v) for v in self.ic_next_pc],
            "ic_squash_seqnum": [_u48(v) for v in self.ic_squash_seqnum],
            "ic_squash_rob_idx": [int(v) for v in self.ic_squash_rob_idx],
            "ic_squash_sre_id": [int(v) for v in self.ic_squash_sre_id],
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
            # D1 audit: ic_squash_rob_idx was present in to_dict but MISSING
            # here, so a serialize round-trip silently dropped the squash
            # anchor.  Restored alongside ic_squash_sre_id (same class of
            # defect that dropped ic_misp_sre_id in the earlier merge).
            ic_squash_rob_idx=d.get("ic_squash_rob_idx", [0] * P.MaxThreads),
            ic_squash_sre_id=d.get(
                "ic_squash_sre_id", [-1] * P.MaxThreads
            ),
            ic_include_squash_inst=d.get(
                "ic_include_squash_inst", [False] * P.MaxThreads
            ),
            ic_branch_taken=d.get("ic_branch_taken", [False] * P.MaxThreads),
        )

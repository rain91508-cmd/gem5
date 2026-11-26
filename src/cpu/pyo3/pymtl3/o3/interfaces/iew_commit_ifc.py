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
class IEWCommitBranchSquash:
    """ADR-0057 §4: the branch-corrective slot payload (one per thread).

    The slot's identity carries the `include = False` semantics (keep the
    branch, squash younger) — no include flag rides the message anymore.
    IEW fills every field from the WriteBack completion report; Commit's
    guard (SRE cancel test + seqnum checker) reads seqnum / rob_idx /
    sre_id, and the accepted arm redirects to next_pc.
    """

    seqnum: int = 0
    tid: int = 0
    next_pc: int = 0  # actual target — the redirect PC
    branch_taken: bool = False
    # P1: ROB slot index of the mispredicted branch (identity key for
    # Commit's rob_find recovery and the §5 boundary derivation).
    rob_idx: int = 0
    # SRE-cancel: the branch's SRE id.  Sentinel -1 = "not supplied" and
    # is a HARD ERROR at Commit's guard (sre_id 0 is a legal epoch).
    sre_id: int = -1
    # ADR-0057 train-path completion (ride-along): the mispredicted
    # branch's own training resolve, joined by IEW at emission from the
    # resolve lane with the same rob_idx (a COPY — the lane still
    # carries it).  None when no lane matches (a faulting mispredict
    # emits a corrective with no resolve — never synthesized).  Commit
    # extracts the WINNING slot's companion through the same assembly
    # as a lane and diverts it onto the squash path to BAC; it is never
    # presented as an ordinary training arrival.
    companion: Optional["BranchResolve"] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seqnum": _u48(self.seqnum),
            "tid": self.tid,
            "next_pc": _u64(self.next_pc),
            "branch_taken": bool(self.branch_taken),
            "rob_idx": int(self.rob_idx),
            "sre_id": int(self.sre_id),
            "companion": (
                self.companion.to_dict()
                if self.companion is not None
                else None
            ),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEWCommitBranchSquash":
        comp = d.get("companion")
        return cls(
            seqnum=d.get("seqnum", 0),
            tid=d.get("tid", 0),
            next_pc=d.get("next_pc", 0),
            branch_taken=d.get("branch_taken", False),
            rob_idx=d.get("rob_idx", 0),
            sre_id=d.get("sre_id", -1),
            companion=(
                BranchResolve.from_dict(comp) if comp is not None else None
            ),
        )


@dataclass
class IEWCommitLsqSquash:
    """ADR-0057 §4: the LSQ-squash slot payload (one per thread).

    The slot's identity carries the `include = True` semantics (the
    named load is itself squashed).  `kind` distinguishes the two
    presentations that land on this slot: the memory-ordering
    `violation` (live today) and the LSQv2 squash `breaker`
    (ADR-0043 §20, when implemented).
    """

    seqnum: int = 0  # the violating load's seqnum
    tid: int = 0
    next_pc: int = 0  # the load's PC — the refetch PC
    # 2026-09-25 anchor law: the violating load's ROB slot, so Commit can
    # resolve its BB row via rob_find (a seqnum-only carrier stranded one
    # hist row per replay — see the deleted ic_squash_rob_idx note).
    rob_idx: int = 0
    # SRE-cancel: the violating load's SRE id (sentinel -1 = hard error
    # at Commit's guard, as on the branch slot).
    sre_id: int = -1
    kind: str = "violation"  # violation | breaker

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seqnum": _u48(self.seqnum),
            "tid": self.tid,
            "next_pc": _u64(self.next_pc),
            "rob_idx": int(self.rob_idx),
            "sre_id": int(self.sre_id),
            "kind": str(self.kind),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEWCommitLsqSquash":
        return cls(
            seqnum=d.get("seqnum", 0),
            tid=d.get("tid", 0),
            next_pc=d.get("next_pc", 0),
            rob_idx=d.get("rob_idx", 0),
            sre_id=d.get("sre_id", -1),
            kind=d.get("kind", "violation"),
        )


@dataclass
class IEWToCommitReq:
    """IEW → Commit request (Section 3.1.7), ADR-0057 §4 slot form.

    The single registered message keeps its shape; its fields are now
    PER-SOURCE SLOTS, valid-until-consumed, so producers hold rather
    than being arbitrated:

    - ``ic_resolve[tid]`` — ``IssueWidth_Branch`` resolve lanes per
      thread (None = lane empty).  IEW fills the OUTCOME half (tid,
      rob_idx, taken, target, mispredict); Commit fills the STATIC half
      (pc, size, branch_type, is_uncond, bb_idx) from its O(1) ROB
      peek — the completion bundle carries no pc and the ROB carries
      no outcome, which is why the join exists at all.
    - ``ic_squash_branch[tid]`` — the branch corrective slot.
    - ``ic_squash_lsq[tid]`` — the LSQ violation/breaker slot.

    The pre-ADR fields (the generic ic_squash bool, the shared
    ic_mispredict_inst list, ic_next_pc / ic_squash_seqnum /
    ic_squash_rob_idx / ic_squash_sre_id / ic_include_squash_inst /
    ic_branch_taken columns, and the scalar ic_resolve) are DELETED:
    with per-source slots there is no foreign carrier, so Commit's
    foreign-squash suppression disappears structurally and its §5
    selection runs over the two slot arms directly.

    The per-thread lists are sized to max_threads via __post_init__.
    Callers should pass max_threads=cfg_max_threads to match the IEW
    instance's thread count (default P.MaxThreads=1 preserves backward
    compatibility).
    """

    # Controls per-thread list sizing (not serialized by to_dict).
    max_threads: int = P.MaxThreads
    # Resolve lanes per thread (not serialized).
    resolve_lanes: int = P.IssueWidth_Branch

    ic_resolve: List[List[Optional["BranchResolve"]]] = field(
        default_factory=list
    )
    ic_squash_branch: List[Optional[IEWCommitBranchSquash]] = field(
        default_factory=list
    )
    ic_squash_lsq: List[Optional[IEWCommitLsqSquash]] = field(
        default_factory=list
    )

    def __post_init__(self):
        # Size the per-thread slot lists, preserving explicitly-passed
        # values (e.g., from from_dict). Only extends if shorter.
        while len(self.ic_resolve) < self.max_threads:
            self.ic_resolve.append([None] * self.resolve_lanes)
        for tid in range(self.max_threads):
            lanes = self.ic_resolve[tid]
            while len(lanes) < self.resolve_lanes:
                lanes.append(None)
        while len(self.ic_squash_branch) < self.max_threads:
            self.ic_squash_branch.append(None)
        while len(self.ic_squash_lsq) < self.max_threads:
            self.ic_squash_lsq.append(None)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ic_resolve": [
                [
                    lane.to_dict() if lane is not None else None
                    for lane in lanes
                ]
                for lanes in self.ic_resolve
            ],
            "ic_squash_branch": [
                slot.to_dict() if slot is not None else None
                for slot in self.ic_squash_branch
            ],
            "ic_squash_lsq": [
                slot.to_dict() if slot is not None else None
                for slot in self.ic_squash_lsq
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IEWToCommitReq":
        return cls(
            ic_resolve=[
                [
                    BranchResolve.from_dict(lane)
                    if lane is not None
                    else None
                    for lane in lanes
                ]
                for lanes in d.get("ic_resolve", [])
            ],
            ic_squash_branch=[
                IEWCommitBranchSquash.from_dict(slot)
                if slot is not None
                else None
                for slot in d.get("ic_squash_branch", [])
            ],
            ic_squash_lsq=[
                IEWCommitLsqSquash.from_dict(slot)
                if slot is not None
                else None
                for slot in d.get("ic_squash_lsq", [])
            ],
        )

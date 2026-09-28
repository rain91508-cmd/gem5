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
    _u48,
    _u64,
)


@dataclass
class CommitRenameMapReq:
    """Commit <-> RenameMap request (Section 3.3.13).

    Bulk one-call-per-cycle protocol (user ruling 2026-09-28; supersedes
    the M6 Option B per-dest call pattern): Commit issues at most ONE
    ``commit_set_req`` call per cycle and carries the WHOLE commit
    batch's setEntry operations in fixed vectors sized
    N_commit = commitWidth x MaxDestRegs = 16.

    ``cmt_map_count`` is the number of valid entries: entries
    ``0 .. cmt_map_count-1`` of the vectors carry the batch (entry i is
    the i-th committed mapping in program order).  ``cmt_map_set_req_valid``
    is the cycle-level request flag (True iff count > 0).
    """

    cmt_map_set_req_valid: bool = False
    cmt_map_count: int = 0
    cmt_map_arch_reg: List[RegId] = field(
        default_factory=lambda: [
            RegId() for _ in range(P.commitWidth * P.MaxDestRegs)
        ]
    )
    cmt_map_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.commitWidth * P.MaxDestRegs)
        ]
    )
    cmt_map_is_commit: List[bool] = field(
        default_factory=lambda: [
            False for _ in range(P.commitWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_map_set_req_valid": bool(self.cmt_map_set_req_valid),
            "cmt_map_count": int(self.cmt_map_count),
            "cmt_map_arch_reg": [ar.to_dict() for ar in self.cmt_map_arch_reg],
            "cmt_map_phys_reg": [pr.to_dict() for pr in self.cmt_map_phys_reg],
            "cmt_map_is_commit": [bool(ic) for ic in self.cmt_map_is_commit],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitRenameMapReq":
        _n_commit = P.commitWidth * P.MaxDestRegs
        arch_list = [RegId.from_dict(ar) for ar in d.get("cmt_map_arch_reg", [])]
        while len(arch_list) < _n_commit:
            arch_list.append(RegId())
        phys_list = [
            PhysRegId.from_dict(pr) for pr in d.get("cmt_map_phys_reg", [])
        ]
        while len(phys_list) < _n_commit:
            phys_list.append(PhysRegId())
        is_commit_list = [
            bool(ic) for ic in d.get("cmt_map_is_commit", [])
        ]
        while len(is_commit_list) < _n_commit:
            is_commit_list.append(False)
        return cls(
            cmt_map_set_req_valid=d.get("cmt_map_set_req_valid", False),
            cmt_map_count=d.get("cmt_map_count", 0),
            cmt_map_arch_reg=arch_list,
            cmt_map_phys_reg=phys_list,
            cmt_map_is_commit=is_commit_list,
        )


@dataclass
class CommitRenameMapResp:
    """Commit <-> RenameMap response (Section 3.3.13).

    Bulk one-call-per-cycle protocol (user ruling 2026-09-28):
    supersedes the M6 Option B per-dest write-with-acknowledgment call
    pattern (ADR 0005 provides the architectural-map read-port
    rationale).  When Commit issues the ONE ``cmt_map_set_req`` call of
    a cycle with ``cmt_map_count`` entries, RenameMap returns the OLD
    phys reg for entry i in ``cmt_map_old_phys_reg[i]`` — the old
    mapping at ``cmt_map_arch_reg[i]`` INCLUDING the mapping effects of
    entries ``0..i-1`` of the same batch (intra-call forwarding) — so
    Commit can free each without a dedicated read port.
    """

    cmt_map_set_ack: bool = False
    cmt_map_old_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [
            PhysRegId() for _ in range(P.commitWidth * P.MaxDestRegs)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cmt_map_set_ack": bool(self.cmt_map_set_ack),
            "cmt_map_old_phys_reg": [pr.to_dict() for pr in self.cmt_map_old_phys_reg],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CommitRenameMapResp":
        old_pr_list = d.get("cmt_map_old_phys_reg", [])
        old_phys_reg = [
            PhysRegId.from_dict(pr) for pr in old_pr_list
        ]
        # Pad to N_commit if needed (HD-5: commitWidth x MaxDestRegs)
        while len(old_phys_reg) < P.commitWidth * P.MaxDestRegs:
            old_phys_reg.append(PhysRegId())
        return cls(
            cmt_map_set_ack=d.get("cmt_map_set_ack", False),
            cmt_map_old_phys_reg=old_phys_reg,
        )

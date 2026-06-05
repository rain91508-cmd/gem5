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
class DynInstMemDepInsert:
    """Dynamic instruction fields for MemDep insert (Section 3.3.15)"""

    mduii_seqnum: int = 0
    mduii_tid: int = 0
    mduii_is_load: bool = False
    mduii_pc: int = 0
    mduii_is_atomic: bool = False
    mduii_is_read_barrier: bool = False
    mduii_is_write_barrier: bool = False
    mduii_is_htm_cmd: bool = False
    mduii_ready_to_issue: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mduii_seqnum": _u48(self.mduii_seqnum),
            "mduii_tid": self.mduii_tid,
            "mduii_is_load": bool(self.mduii_is_load),
            "mduii_pc": _u64(self.mduii_pc),
            "mduii_is_atomic": bool(self.mduii_is_atomic),
            "mduii_is_read_barrier": bool(self.mduii_is_read_barrier),
            "mduii_is_write_barrier": bool(self.mduii_is_write_barrier),
            "mduii_is_htm_cmd": bool(self.mduii_is_htm_cmd),
            "mduii_ready_to_issue": bool(self.mduii_ready_to_issue),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstMemDepInsert":
        return cls(
            mduii_seqnum=d.get("mduii_seqnum", 0),
            mduii_tid=d.get("mduii_tid", 0),
            mduii_is_load=d.get("mduii_is_load", False),
            mduii_pc=d.get("mduii_pc", 0),
            mduii_is_atomic=d.get("mduii_is_atomic", False),
            mduii_is_read_barrier=d.get("mduii_is_read_barrier", False),
            mduii_is_write_barrier=d.get("mduii_is_write_barrier", False),
            mduii_is_htm_cmd=d.get("mduii_is_htm_cmd", False),
            mduii_ready_to_issue=d.get("mduii_ready_to_issue", False),
        )


@dataclass
class DynInstMemDepQuery:
    """Dynamic instruction fields for MemDep query (Section 3.4.14).

    Used by mdu_regs_ready_inst, mdu_non_spec_inst, mdu_reschedule_inst.
    Spec defines only mduri_seqnum for this compound type.
    """

    mduri_seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mduri_seqnum": _u48(self.mduri_seqnum),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstMemDepQuery":
        return cls(
            mduri_seqnum=d.get("mduri_seqnum", 0),
        )


@dataclass
class IQMemDepReq:
    """IQ → MemDepUnit request (Section 3.3.15)"""

    mdu_insert_load_req: bool = False
    mdu_insert_load_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_insert_store_req: bool = False
    mdu_insert_store_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_insert_non_spec_req: bool = False
    mdu_insert_non_spec_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_insert_barrier_req: bool = False
    mdu_insert_barrier_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_regs_ready_notify: bool = False
    mdu_regs_ready_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_squash_valid: bool = False
    mdu_squash_seqnum: int = 0
    mdu_squash_tid: int = 0
    mdu_violation_valid: bool = False
    mdu_violation_store_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_violation_load_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_issue_notify: bool = False
    mdu_issue_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_complete_notify: bool = False
    mdu_complete_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_non_spec_ready_notify: bool = False
    mdu_non_spec_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_reschedule_req: bool = False
    mdu_reschedule_inst: DynInstMemDepInsert = field(
        default_factory=DynInstMemDepInsert
    )
    mdu_replay_req: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mdu_insert_load_req": bool(self.mdu_insert_load_req),
            "mdu_insert_load_inst": self.mdu_insert_load_inst.to_dict(),
            "mdu_insert_store_req": bool(self.mdu_insert_store_req),
            "mdu_insert_store_inst": self.mdu_insert_store_inst.to_dict(),
            "mdu_insert_non_spec_req": bool(self.mdu_insert_non_spec_req),
            "mdu_insert_non_spec_inst": self.mdu_insert_non_spec_inst.to_dict(),
            "mdu_insert_barrier_req": bool(self.mdu_insert_barrier_req),
            "mdu_insert_barrier_inst": self.mdu_insert_barrier_inst.to_dict(),
            "mdu_regs_ready_notify": bool(self.mdu_regs_ready_notify),
            "mdu_regs_ready_inst": self.mdu_regs_ready_inst.to_dict(),
            "mdu_squash_valid": bool(self.mdu_squash_valid),
            "mdu_squash_seqnum": _u48(self.mdu_squash_seqnum),
            "mdu_squash_tid": self.mdu_squash_tid,
            "mdu_violation_valid": bool(self.mdu_violation_valid),
            "mdu_violation_store_inst": self.mdu_violation_store_inst.to_dict(),
            "mdu_violation_load_inst": self.mdu_violation_load_inst.to_dict(),
            "mdu_issue_notify": bool(self.mdu_issue_notify),
            "mdu_issue_inst": self.mdu_issue_inst.to_dict(),
            "mdu_complete_notify": bool(self.mdu_complete_notify),
            "mdu_complete_inst": self.mdu_complete_inst.to_dict(),
            "mdu_non_spec_ready_notify": bool(self.mdu_non_spec_ready_notify),
            "mdu_non_spec_inst": self.mdu_non_spec_inst.to_dict(),
            "mdu_reschedule_req": bool(self.mdu_reschedule_req),
            "mdu_reschedule_inst": self.mdu_reschedule_inst.to_dict(),
            "mdu_replay_req": bool(self.mdu_replay_req),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IQMemDepReq":
        return cls(
            mdu_insert_load_req=d.get("mdu_insert_load_req", False),
            mdu_insert_load_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_insert_load_inst", {})
            ),
            mdu_insert_store_req=d.get("mdu_insert_store_req", False),
            mdu_insert_store_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_insert_store_inst", {})
            ),
            mdu_insert_non_spec_req=d.get("mdu_insert_non_spec_req", False),
            mdu_insert_non_spec_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_insert_non_spec_inst", {})
            ),
            mdu_insert_barrier_req=d.get("mdu_insert_barrier_req", False),
            mdu_insert_barrier_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_insert_barrier_inst", {})
            ),
            mdu_regs_ready_notify=d.get("mdu_regs_ready_notify", False),
            mdu_regs_ready_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_regs_ready_inst", {})
            ),
            mdu_squash_valid=d.get("mdu_squash_valid", False),
            mdu_squash_seqnum=d.get("mdu_squash_seqnum", 0),
            mdu_squash_tid=d.get("mdu_squash_tid", 0),
            mdu_violation_valid=d.get("mdu_violation_valid", False),
            mdu_violation_store_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_violation_store_inst", {})
            ),
            mdu_violation_load_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_violation_load_inst", {})
            ),
            mdu_issue_notify=d.get("mdu_issue_notify", False),
            mdu_issue_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_issue_inst", {})
            ),
            mdu_complete_notify=d.get("mdu_complete_notify", False),
            mdu_complete_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_complete_inst", {})
            ),
            mdu_non_spec_ready_notify=d.get(
                "mdu_non_spec_ready_notify", False
            ),
            mdu_non_spec_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_non_spec_inst", {})
            ),
            mdu_reschedule_req=d.get("mdu_reschedule_req", False),
            mdu_reschedule_inst=DynInstMemDepInsert.from_dict(
                d.get("mdu_reschedule_inst", {})
            ),
            mdu_replay_req=d.get("mdu_replay_req", False),
        )


@dataclass
class MemDepToIQResp:
    """MemDepUnit → IQ response (Section 3.3.15)"""

    mdu_wakeup_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MDU_WakeupWidth
    )
    mdu_wakeup_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MDU_WakeupWidth
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mdu_wakeup_valid": [bool(v) for v in self.mdu_wakeup_valid],
            "mdu_wakeup_seqnum": [_u48(v) for v in self.mdu_wakeup_seqnum],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MemDepToIQResp":
        return cls(
            mdu_wakeup_valid=d.get(
                "mdu_wakeup_valid", [False] * P.MDU_WakeupWidth
            ),
            mdu_wakeup_seqnum=d.get(
                "mdu_wakeup_seqnum", [0] * P.MDU_WakeupWidth
            ),
        )

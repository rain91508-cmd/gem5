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
    mduii_eff_addr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mduii_seqnum": _u48(self.mduii_seqnum),
            "mduii_tid": self.mduii_tid,
            "mduii_is_load": bool(self.mduii_is_load),
            "mduii_pc": _u64(self.mduii_pc),
            "mduii_eff_addr": _u64(self.mduii_eff_addr),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstMemDepInsert":
        return cls(
            mduii_seqnum=d.get("mduii_seqnum", 0),
            mduii_tid=d.get("mduii_tid", 0),
            mduii_is_load=d.get("mduii_is_load", False),
            mduii_pc=d.get("mduii_pc", 0),
            mduii_eff_addr=d.get("mduii_eff_addr", 0),
        )


@dataclass
class DynInstMemDepQuery:
    """Dynamic instruction fields for MemDep query (Section 3.3.15)"""

    mduqi_seqnum: int = 0
    mduqi_tid: int = 0
    mduqi_is_load: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mduqi_seqnum": _u48(self.mduqi_seqnum),
            "mduqi_tid": self.mduqi_tid,
            "mduqi_is_load": bool(self.mduqi_is_load),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DynInstMemDepQuery":
        return cls(
            mduqi_seqnum=d.get("mduqi_seqnum", 0),
            mduqi_tid=d.get("mduqi_tid", 0),
            mduqi_is_load=d.get("mduqi_is_load", False),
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
    mdu_ready_query_req: bool = False
    mdu_ready_query_inst: DynInstMemDepQuery = field(
        default_factory=DynInstMemDepQuery
    )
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
            "mdu_ready_query_req": bool(self.mdu_ready_query_req),
            "mdu_ready_query_inst": self.mdu_ready_query_inst.to_dict(),
            "mdu_violation_valid": bool(self.mdu_violation_valid),
            "mdu_violation_store_inst": self.mdu_violation_store_inst.to_dict(),
            "mdu_violation_load_inst": self.mdu_violation_load_inst.to_dict(),
            "mdu_issue_notify": bool(self.mdu_issue_notify),
            "mdu_issue_inst": self.mdu_issue_inst.to_dict(),
            "mdu_complete_notify": bool(self.mdu_complete_notify),
            "mdu_complete_inst": self.mdu_complete_inst.to_dict(),
            "mdu_non_spec_ready_notify": bool(self.mdu_non_spec_ready_notify),
            "mdu_non_spec_inst": self.mdu_non_spec_inst.to_dict(),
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
            mdu_ready_query_req=d.get("mdu_ready_query_req", False),
            mdu_ready_query_inst=DynInstMemDepQuery.from_dict(
                d.get("mdu_ready_query_inst", {})
            ),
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
        )


@dataclass
class MemDepToIQResp:
    """MemDepUnit → IQ response (Section 3.3.15)"""

    mdu_ready_resp: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mdu_ready_resp": bool(self.mdu_ready_resp),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MemDepToIQResp":
        return cls(
            mdu_ready_resp=d.get("mdu_ready_resp", False),
        )

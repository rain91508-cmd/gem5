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
class ROBInsertReq:
    """Rename <-> ROB insert request (Section 3.3.4)"""

    rob_insert_req_valid: List[bool] = field(
        default_factory=lambda: [False] * P.InsertWidth
    )
    rob_insert_thread: int = 0
    rob_insert_inst: List[dict] = field(
        default_factory=lambda: [dict() for _ in range(P.InsertWidth)]
    )
    rob_insert_set_can_commit: List[bool] = field(
        default_factory=lambda: [False] * P.InsertWidth
    )
    rob_insert_set_executed: List[bool] = field(
        default_factory=lambda: [False] * P.InsertWidth
    )
    rob_free_entries_req: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_insert_req_valid": [
                bool(v) for v in self.rob_insert_req_valid
            ],
            "rob_insert_thread": self.rob_insert_thread,
            "rob_insert_inst": [dict(d) for d in self.rob_insert_inst],
            "rob_insert_set_can_commit": [
                bool(v) for v in self.rob_insert_set_can_commit
            ],
            "rob_insert_set_executed": [
                bool(v) for v in self.rob_insert_set_executed
            ],
            "rob_free_entries_req": bool(self.rob_free_entries_req),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBInsertReq":
        return cls(
            rob_insert_req_valid=d.get(
                "rob_insert_req_valid", [False] * P.InsertWidth
            ),
            rob_insert_thread=d.get("rob_insert_thread", 0),
            rob_insert_inst=d.get(
                "rob_insert_inst", [dict() for _ in range(P.InsertWidth)]
            ),
            rob_insert_set_can_commit=d.get(
                "rob_insert_set_can_commit", [False] * P.InsertWidth
            ),
            rob_insert_set_executed=d.get(
                "rob_insert_set_executed", [False] * P.InsertWidth
            ),
            rob_free_entries_req=d.get("rob_free_entries_req", False),
        )


@dataclass
class ROBInsertResp:
    """Rename <-> ROB insert response (Section 3.3.4)"""

    rob_insert_ack: List[bool] = field(
        default_factory=lambda: [False] * P.InsertWidth
    )
    rob_free_entries: int = 0
    rob_is_full: bool = False
    rob_is_empty: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_insert_ack": [bool(v) for v in self.rob_insert_ack],
            "rob_free_entries": self.rob_free_entries,
            "rob_is_full": bool(self.rob_is_full),
            "rob_is_empty": bool(self.rob_is_empty),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBInsertResp":
        return cls(
            rob_insert_ack=d.get("rob_insert_ack", [False] * P.InsertWidth),
            rob_free_entries=d.get("rob_free_entries", 0),
            rob_is_full=d.get("rob_is_full", False),
            rob_is_empty=d.get("rob_is_empty", False),
        )


@dataclass
class ROBSquashWalkReq:
    """ROB squash walk request (Section 3.3.4)"""

    rob_squash_walk_req: bool = False
    rob_squash_walk_thread: int = 0
    rob_squash_walk_start_seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_squash_walk_req": bool(self.rob_squash_walk_req),
            "rob_squash_walk_thread": self.rob_squash_walk_thread,
            "rob_squash_walk_start_seqnum": _u48(
                self.rob_squash_walk_start_seqnum
            ),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBSquashWalkReq":
        return cls(
            rob_squash_walk_req=d.get("rob_squash_walk_req", False),
            rob_squash_walk_thread=d.get("rob_squash_walk_thread", 0),
            rob_squash_walk_start_seqnum=d.get(
                "rob_squash_walk_start_seqnum", 0
            ),
        )


@dataclass
class ROBSquashWalkEntry:
    """Single ROB squash walk entry (Section 3.3.4)"""

    rob_squash_walk_valid: bool = False
    rob_squash_walk_seqnum: int = 0
    rob_squash_walk_num_dests: int = 0
    rob_squash_walk_arch_reg: List[RegId] = field(
        default_factory=lambda: [RegId()] * P.MaxDestRegs
    )
    rob_squash_walk_prev_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )
    rob_squash_walk_new_phys_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId()] * P.MaxDestRegs
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_squash_walk_valid": bool(self.rob_squash_walk_valid),
            "rob_squash_walk_seqnum": _u48(self.rob_squash_walk_seqnum),
            "rob_squash_walk_num_dests": self.rob_squash_walk_num_dests,
            "rob_squash_walk_arch_reg": [
                r.to_dict() for r in self.rob_squash_walk_arch_reg
            ],
            "rob_squash_walk_prev_phys_reg": [
                r.to_dict() for r in self.rob_squash_walk_prev_phys_reg
            ],
            "rob_squash_walk_new_phys_reg": [
                r.to_dict() for r in self.rob_squash_walk_new_phys_reg
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBSquashWalkEntry":
        return cls(
            rob_squash_walk_valid=d.get("rob_squash_walk_valid", False),
            rob_squash_walk_seqnum=d.get("rob_squash_walk_seqnum", 0),
            rob_squash_walk_num_dests=d.get("rob_squash_walk_num_dests", 0),
            rob_squash_walk_arch_reg=[
                RegId.from_dict(r)
                for r in d.get(
                    "rob_squash_walk_arch_reg",
                    [RegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            rob_squash_walk_prev_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "rob_squash_walk_prev_phys_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
            rob_squash_walk_new_phys_reg=[
                PhysRegId.from_dict(r)
                for r in d.get(
                    "rob_squash_walk_new_phys_reg",
                    [PhysRegId().to_dict()] * P.MaxDestRegs,
                )
            ],
        )


@dataclass
class ROBSquashWalkResp:
    """ROB squash walk response (Section 3.3.4)"""

    entries: List[ROBSquashWalkEntry] = field(default_factory=list)
    rob_squash_walk_done: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entries": [e.to_dict() for e in self.entries],
            "rob_squash_walk_done": bool(self.rob_squash_walk_done),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROBSquashWalkResp":
        return cls(
            entries=[
                ROBSquashWalkEntry.from_dict(e) for e in d.get("entries", [])
            ],
            rob_squash_walk_done=d.get("rob_squash_walk_done", False),
        )

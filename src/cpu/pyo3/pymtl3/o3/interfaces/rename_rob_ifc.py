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
    PhysRegId,
    RegId,
    _u48,
)


@dataclass
class RenameROBInsertReq:
    """Rename -> ROB insert request (spec Rename_Block_Spec.md Section 1.6).

    Per-instruction insert request across the rename bundle. Rename writes
    in the first half-cycle while Commit reads the ROB head in the second
    half-cycle (half-cycle boundary for RAW hazard resolution).
    """

    rob_insert_req_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    rob_insert_thread: int = 0
    rob_insert_inst: List[dict] = field(
        default_factory=lambda: [None] * P.MaxWidth
    )
    rob_insert_set_can_commit: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    rob_insert_set_executed: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_insert_req_valid": [
                bool(v) for v in self.rob_insert_req_valid
            ],
            "rob_insert_thread": self.rob_insert_thread,
            "rob_insert_inst": [
                dict(d) if d is not None else None
                for d in self.rob_insert_inst
            ],
            "rob_insert_set_can_commit": [
                bool(v) for v in self.rob_insert_set_can_commit
            ],
            "rob_insert_set_executed": [
                bool(v) for v in self.rob_insert_set_executed
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameROBInsertReq":
        return cls(
            rob_insert_req_valid=d.get(
                "rob_insert_req_valid", [False] * P.MaxWidth
            ),
            rob_insert_thread=d.get("rob_insert_thread", 0),
            rob_insert_inst=d.get(
                "rob_insert_inst", [None] * P.MaxWidth
            ),
            rob_insert_set_can_commit=d.get(
                "rob_insert_set_can_commit", [False] * P.MaxWidth
            ),
            rob_insert_set_executed=d.get(
                "rob_insert_set_executed", [False] * P.MaxWidth
            ),
        )


@dataclass
class RenameROBInsertResp:
    """Rename -> ROB insert response (spec ROB_Block_Spec.md Section 1.2).

    Combinational response, valid in the same cycle as the request.
    Per-thread arrays provided for SMT; scalar fields select the
    ``rob_insert_thread`` bit for convenience.
    """

    rob_insert_ack: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    rob_free_entries: int = 0
    rob_is_full: bool = False
    rob_is_empty: bool = False
    # Per-thread arrays (ROB_Block_Spec Section 1.2)
    rob_is_full_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    rob_is_empty_per_thread: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_insert_ack": [bool(v) for v in self.rob_insert_ack],
            "rob_free_entries": self.rob_free_entries,
            "rob_is_full": bool(self.rob_is_full),
            "rob_is_empty": bool(self.rob_is_empty),
            "rob_is_full_per_thread": list(self.rob_is_full_per_thread),
            "rob_is_empty_per_thread": list(self.rob_is_empty_per_thread),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameROBInsertResp":
        return cls(
            rob_insert_ack=d.get("rob_insert_ack", [False] * P.MaxWidth),
            rob_free_entries=d.get("rob_free_entries", 0),
            rob_is_full=d.get("rob_is_full", False),
            rob_is_empty=d.get("rob_is_empty", False),
            rob_is_full_per_thread=d.get(
                "rob_is_full_per_thread", [False] * P.MaxThreads
            ),
            rob_is_empty_per_thread=d.get(
                "rob_is_empty_per_thread", [False] * P.MaxThreads
            ),
        )


@dataclass
class RenameROBSquashWalkReq:
    """Rename -> ROB squash recovery walk request (spec Rename_Block_Spec.md
    Section 1.7).

    Requests the ROB walk from the tail to the squash point (youngest to
    oldest). The walk supplies the architectural/prev/new physical
    mappings needed to restore the RenameMap and Scoreboard.
    """

    rob_squash_walk_req: bool = False
    rob_squash_walk_thread: int = 0
    rob_squash_walk_start_seqnum: int = 0
    # Commit FIP FIFO full back-pressure (ADR 0002, Spec Section 1.4/3.6).
    # When asserted, the ROB walk FSM holds walk_ptr and walk_valid[] stable.
    cmt_fip_full: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_squash_walk_req": bool(self.rob_squash_walk_req),
            "rob_squash_walk_thread": self.rob_squash_walk_thread,
            "rob_squash_walk_start_seqnum": _u48(
                self.rob_squash_walk_start_seqnum
            ),
            "cmt_fip_full": bool(self.cmt_fip_full),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameROBSquashWalkReq":
        return cls(
            rob_squash_walk_req=d.get("rob_squash_walk_req", False),
            rob_squash_walk_thread=d.get("rob_squash_walk_thread", 0),
            rob_squash_walk_start_seqnum=d.get(
                "rob_squash_walk_start_seqnum", 0
            ),
            cmt_fip_full=d.get("cmt_fip_full", False),
        )


@dataclass
class RenameROBSquashWalkResp:
    """ROB -> Rename squash recovery walk response (spec Rename_Block_Spec.md
    Section 1.7).

    Vectorized over the squash width; each slot carries up to MaxDestRegs
    architectural/prev/new physical register mappings. ``rob_squash_walk_done``
    indicates all squashed entries have been walked; ``rob_squash_walk_abort``
    is a one-cycle pulse when a new squash supersedes the active walk.
    """

    rob_squash_walk_valid: List[bool] = field(
        default_factory=lambda: [False] * P.SquashWidth
    )
    rob_squash_walk_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.SquashWidth
    )
    rob_squash_walk_num_dests: List[int] = field(
        default_factory=lambda: [0] * P.SquashWidth
    )
    rob_squash_walk_arch_reg: List[List[RegId]] = field(
        default_factory=lambda: [
            [RegId()] * P.MaxDestRegs for _ in range(P.SquashWidth)
        ]
    )
    rob_squash_walk_prev_phys_reg: List[List[PhysRegId]] = field(
        default_factory=lambda: [
            [PhysRegId()] * P.MaxDestRegs for _ in range(P.SquashWidth)
        ]
    )
    rob_squash_walk_new_phys_reg: List[List[PhysRegId]] = field(
        default_factory=lambda: [
            [PhysRegId()] * P.MaxDestRegs for _ in range(P.SquashWidth)
        ]
    )
    rob_squash_walk_done: bool = False
    rob_squash_walk_abort: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_squash_walk_valid": [
                bool(v) for v in self.rob_squash_walk_valid
            ],
            "rob_squash_walk_seqnum": [
                _u48(v) for v in self.rob_squash_walk_seqnum
            ],
            "rob_squash_walk_num_dests": [
                v for v in self.rob_squash_walk_num_dests
            ],
            "rob_squash_walk_arch_reg": [
                [r.to_dict() for r in row]
                for row in self.rob_squash_walk_arch_reg
            ],
            "rob_squash_walk_prev_phys_reg": [
                [r.to_dict() for r in row]
                for row in self.rob_squash_walk_prev_phys_reg
            ],
            "rob_squash_walk_new_phys_reg": [
                [r.to_dict() for r in row]
                for row in self.rob_squash_walk_new_phys_reg
            ],
            "rob_squash_walk_done": bool(self.rob_squash_walk_done),
            "rob_squash_walk_abort": bool(self.rob_squash_walk_abort),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameROBSquashWalkResp":
        return cls(
            rob_squash_walk_valid=d.get(
                "rob_squash_walk_valid", [False] * P.SquashWidth
            ),
            rob_squash_walk_seqnum=d.get(
                "rob_squash_walk_seqnum", [0] * P.SquashWidth
            ),
            rob_squash_walk_num_dests=d.get(
                "rob_squash_walk_num_dests", [0] * P.SquashWidth
            ),
            rob_squash_walk_arch_reg=[
                [RegId.from_dict(r) for r in row]
                for row in d.get(
                    "rob_squash_walk_arch_reg",
                    [[RegId().to_dict()] * P.MaxDestRegs for _ in range(P.SquashWidth)],
                )
            ],
            rob_squash_walk_prev_phys_reg=[
                [PhysRegId.from_dict(r) for r in row]
                for row in d.get(
                    "rob_squash_walk_prev_phys_reg",
                    [[PhysRegId().to_dict()] * P.MaxDestRegs for _ in range(P.SquashWidth)],
                )
            ],
            rob_squash_walk_new_phys_reg=[
                [PhysRegId.from_dict(r) for r in row]
                for row in d.get(
                    "rob_squash_walk_new_phys_reg",
                    [[PhysRegId().to_dict()] * P.MaxDestRegs for _ in range(P.SquashWidth)],
                )
            ],
            rob_squash_walk_done=d.get("rob_squash_walk_done", False),
            rob_squash_walk_abort=d.get("rob_squash_walk_abort", False),
        )

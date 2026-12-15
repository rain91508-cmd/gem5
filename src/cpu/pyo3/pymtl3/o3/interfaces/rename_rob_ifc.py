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
from .rename_types import RenameInstRecord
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

    ADR 0005: ``rob_insert_allocated_new`` replaces ``prev_phys_reg``. Rename
    computes ``allocated_new[d] = (phys_dest_reg[d] != prev_phys_reg[d])``
    and discards ``prev_phys_reg``. Commit derives ``prevPhysReg`` from
    ``arch_map[arch]`` at commit time (M6 Option B).
    """

    rob_insert_req_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    rob_insert_thread: int = 0
    rob_insert_inst: List[Optional[RenameInstRecord]] = field(
        default_factory=lambda: [None] * P.MaxWidth
    )
    rob_insert_set_can_commit: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    rob_insert_set_executed: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    rob_insert_allocated_new: List[List[bool]] = field(
        default_factory=lambda: [
            [False] * P.MaxDestRegs for _ in range(P.MaxWidth)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_insert_req_valid": [
                bool(v) for v in self.rob_insert_req_valid
            ],
            "rob_insert_thread": self.rob_insert_thread,
            "rob_insert_inst": [
                d.to_dict() if d is not None else None
                for d in self.rob_insert_inst
            ],
            "rob_insert_set_can_commit": [
                bool(v) for v in self.rob_insert_set_can_commit
            ],
            "rob_insert_set_executed": [
                bool(v) for v in self.rob_insert_set_executed
            ],
            "rob_insert_allocated_new": [
                [bool(v) for v in row] for row in self.rob_insert_allocated_new
            ],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RenameROBInsertReq":
        return cls(
            rob_insert_req_valid=d.get(
                "rob_insert_req_valid", [False] * P.MaxWidth
            ),
            rob_insert_thread=d.get("rob_insert_thread", 0),
            rob_insert_inst=[
                RenameInstRecord.from_dict(x) if x is not None else None
                for x in d.get("rob_insert_inst", [None] * P.MaxWidth)
            ],
            rob_insert_set_can_commit=d.get(
                "rob_insert_set_can_commit", [False] * P.MaxWidth
            ),
            rob_insert_set_executed=d.get(
                "rob_insert_set_executed", [False] * P.MaxWidth
            ),
            rob_insert_allocated_new=d.get(
                "rob_insert_allocated_new",
                [[False] * P.MaxDestRegs for _ in range(P.MaxWidth)],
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
    # ADR 0034 §2/§4: SRE ID assigned by the ROB at insert time, identifying
    # which speculation epoch (SRE) this instruction belongs to. Threaded
    # through Rename → Dispatch → IQ for the issue-time squash check.
    sre_id: List[int] = field(default_factory=lambda: [0] * P.MaxWidth)
    # P1 (plan-set 2026-09-05): per-slot ROB slot index assigned by the ROB at
    # insert time (slot = tail_ptr % max_entries at allocation). Threaded
    # through Rename → Dispatch → IQ → Execute/FU → WB so every completion /
    # recovery message carries rob_idx as the identity key for ROB matching.
    rob_idx: List[int] = field(default_factory=lambda: [0] * P.MaxWidth)
    # P7: per-slot allocation position assigned by the ROB at insert time
    # (running alloc counter — the HW-translatable gen+idx position key).
    # Rename captures it for the checkpoint save req (Phase-2 walk START
    # bound).
    rob_alloc_no: List[int] = field(default_factory=lambda: [0] * P.MaxWidth)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_insert_ack": [bool(v) for v in self.rob_insert_ack],
            "rob_free_entries": self.rob_free_entries,
            "rob_is_full": bool(self.rob_is_full),
            "rob_is_empty": bool(self.rob_is_empty),
            "rob_is_full_per_thread": list(self.rob_is_full_per_thread),
            "rob_is_empty_per_thread": list(self.rob_is_empty_per_thread),
            "sre_id": list(self.sre_id),
            "rob_idx": list(self.rob_idx),
            "rob_alloc_no": list(self.rob_alloc_no),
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
            sre_id=d.get("sre_id", [0] * P.MaxWidth),
            rob_idx=d.get("rob_idx", [0] * P.MaxWidth),
            rob_alloc_no=d.get("rob_alloc_no", [0] * P.MaxWidth),
        )


@dataclass
class RenameROBSquashWalkReq:
    """Rename -> ROB squash recovery walk request (spec Rename_Block_Spec.md
    Section 1.7, ADR 0005).

    Requests the ROB recovery walk. Per ADR 0005, the walk is split into
    two simultaneous phases: Phase 2 (forward replay) walks
    ``ckpt_seqNum < seqNum <= SQ`` oldest→youngest; Phase 3 (free
    collection) walks ``seqNum > SQ`` any direction. Both proceed
    simultaneously at CL (Pure Pending-Process Pattern).
    """

    rob_squash_walk_req: bool = False
    rob_squash_walk_thread: int = 0
    rob_squash_walk_start_seqnum: int = 0
    # P7: the boundary instruction's UNOFFSET ROB slot + the "boundary =
    # instr − 1" flag (the ROB derives the wrap-proof alloc position).
    # -1 = the empty-ROB fallback (boundary = lastCommitted).
    rob_squash_walk_start_rob_idx: int = -1
    rob_squash_walk_boundary_prev: bool = False
    # Checkpoint seqNum bounding Phase 2's lower end (ADR 0005, Spec §1.3).
    # Driven by Rename; bounds the forward replay range.
    rob_squash_walk_ckpt_seqnum: int = 0
    # Commit FIP FIFO full back-pressure (ADR 0002, Spec Section 1.4/3.6).
    # When asserted, the ROB holds free_walk_ptr and Phase 3 beats stable.
    # Phase 2 (forward replay) is NOT FIP-limited and continues unaffected.
    cmt_fip_full: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rob_squash_walk_req": bool(self.rob_squash_walk_req),
            "rob_squash_walk_thread": self.rob_squash_walk_thread,
            "rob_squash_walk_start_seqnum": _u48(
                self.rob_squash_walk_start_seqnum
            ),
            "rob_squash_walk_start_rob_idx": int(
                self.rob_squash_walk_start_rob_idx
            ),
            "rob_squash_walk_boundary_prev": bool(
                self.rob_squash_walk_boundary_prev
            ),
            "rob_squash_walk_ckpt_seqnum": _u48(
                self.rob_squash_walk_ckpt_seqnum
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
            rob_squash_walk_start_rob_idx=d.get(
                "rob_squash_walk_start_rob_idx", -1
            ),
            rob_squash_walk_boundary_prev=d.get(
                "rob_squash_walk_boundary_prev", False
            ),
            rob_squash_walk_ckpt_seqnum=d.get(
                "rob_squash_walk_ckpt_seqnum", 0
            ),
            cmt_fip_full=d.get("cmt_fip_full", False),
        )


@dataclass
class RenameROBSquashWalkResp:
    """ROB -> Rename squash recovery walk response (spec Rename_Block_Spec.md
    Section 1.7, ADR 0005).

    Vectorized over the squash width; each slot carries up to MaxDestRegs
    architectural/allocated_new/new physical register mappings. Per ADR 0005,
    ``rob_squash_walk_done`` is split into ``rob_replay_walk_done`` (Phase 2
    forward replay complete) and ``rob_free_walk_done`` (Phase 3 free
    collection complete). ``rob_squash_walk_abort`` is a one-cycle pulse when
    a new squash supersedes the active walk; both walks must be aborted.

    ``rob_squash_walk_prev_phys_reg`` is REMOVED per ADR 0005; consumers
    derive ``prev_phys_reg`` from ``arch_map`` via M6 Option B.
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
    # P7: per-beat phase bit from the walk itself — 0 = Phase-2 (replay/
    # survivor), 1 = Phase-3 (free/squashed), -1 = no beat.  Rename
    # classifies on this instead of a seqnum range read.
    rob_squash_walk_phase: List[int] = field(
        default_factory=lambda: [-1] * P.SquashWidth
    )
    rob_squash_walk_arch_reg: List[List[RegId]] = field(
        default_factory=lambda: [
            [RegId()] * P.MaxDestRegs for _ in range(P.SquashWidth)
        ]
    )
    rob_squash_walk_allocated_new: List[List[bool]] = field(
        default_factory=lambda: [
            [False] * P.MaxDestRegs for _ in range(P.SquashWidth)
        ]
    )
    rob_squash_walk_new_phys_reg: List[List[PhysRegId]] = field(
        default_factory=lambda: [
            [PhysRegId()] * P.MaxDestRegs for _ in range(P.SquashWidth)
        ]
    )
    rob_replay_walk_done: bool = False
    rob_free_walk_done: bool = False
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
            "rob_squash_walk_phase": [
                v for v in self.rob_squash_walk_phase
            ],
            "rob_squash_walk_arch_reg": [
                [r.to_dict() for r in row]
                for row in self.rob_squash_walk_arch_reg
            ],
            "rob_squash_walk_allocated_new": [
                [bool(v) for v in row]
                for row in self.rob_squash_walk_allocated_new
            ],
            "rob_squash_walk_new_phys_reg": [
                [r.to_dict() for r in row]
                for row in self.rob_squash_walk_new_phys_reg
            ],
            "rob_replay_walk_done": bool(self.rob_replay_walk_done),
            "rob_free_walk_done": bool(self.rob_free_walk_done),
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
            rob_squash_walk_phase=d.get(
                "rob_squash_walk_phase", [-1] * P.SquashWidth
            ),
            rob_squash_walk_arch_reg=[
                [RegId.from_dict(r) for r in row]
                for row in d.get(
                    "rob_squash_walk_arch_reg",
                    [
                        [RegId().to_dict()] * P.MaxDestRegs
                        for _ in range(P.SquashWidth)
                    ],
                )
            ],
            rob_squash_walk_allocated_new=[
                [bool(v) for v in row]
                for row in d.get(
                    "rob_squash_walk_allocated_new",
                    [[False] * P.MaxDestRegs for _ in range(P.SquashWidth)],
                )
            ],
            rob_squash_walk_new_phys_reg=[
                [PhysRegId.from_dict(r) for r in row]
                for row in d.get(
                    "rob_squash_walk_new_phys_reg",
                    [
                        [PhysRegId().to_dict()] * P.MaxDestRegs
                        for _ in range(P.SquashWidth)
                    ],
                )
            ],
            rob_replay_walk_done=d.get("rob_replay_walk_done", False),
            rob_free_walk_done=d.get("rob_free_walk_done", False),
            rob_squash_walk_abort=d.get("rob_squash_walk_abort", False),
        )

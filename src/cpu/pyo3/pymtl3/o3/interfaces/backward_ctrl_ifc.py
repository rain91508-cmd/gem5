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
class BcMispredictInst:
    """Mispredicted instruction metadata (Section 3.4.6)."""

    bc_misp_inst_seqnum: int = 0
    bc_misp_inst_tid: int = 0
    bc_misp_inst_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_misp_inst_seqnum": _u48(self.bc_misp_inst_seqnum),
            "bc_misp_inst_tid": self.bc_misp_inst_tid,
            "bc_misp_inst_pc": _u64(self.bc_misp_inst_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BcMispredictInst":
        return cls(
            bc_misp_inst_seqnum=d.get("bc_misp_inst_seqnum", 0),
            bc_misp_inst_tid=d.get("bc_misp_inst_tid", 0),
            bc_misp_inst_pc=d.get("bc_misp_inst_pc", 0),
        )


@dataclass
class BcSquashInst:
    """Squashed instruction metadata (Section 3.4.6)."""

    bc_sq_inst_seqnum: int = 0
    bc_sq_inst_tid: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_sq_inst_seqnum": _u48(self.bc_sq_inst_seqnum),
            "bc_sq_inst_tid": self.bc_sq_inst_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BcSquashInst":
        return cls(
            bc_sq_inst_seqnum=d.get("bc_sq_inst_seqnum", 0),
            bc_sq_inst_tid=d.get("bc_sq_inst_tid", 0),
        )


@dataclass
class BcStrictlyOrderedLoad:
    """Strictly ordered load metadata (Section 3.4.6)."""

    bc_sol_inst_seqnum: int = 0
    bc_sol_inst_tid: int = 0
    bc_sol_inst_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_sol_inst_seqnum": _u48(self.bc_sol_inst_seqnum),
            "bc_sol_inst_tid": self.bc_sol_inst_tid,
            "bc_sol_inst_pc": _u64(self.bc_sol_inst_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BcStrictlyOrderedLoad":
        return cls(
            bc_sol_inst_seqnum=d.get("bc_sol_inst_seqnum", 0),
            bc_sol_inst_tid=d.get("bc_sol_inst_tid", 0),
            bc_sol_inst_pc=d.get("bc_sol_inst_pc", 0),
        )


@dataclass
class BcDecodeSquashInst:
    """Decode squash instruction metadata sent to fetch."""

    bc_dsi_seqnum: int = 0
    bc_dsi_tid: int = 0
    bc_dsi_pc: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_dsi_seqnum": _u48(self.bc_dsi_seqnum),
            "bc_dsi_tid": self.bc_dsi_tid,
            "bc_dsi_pc": _u64(self.bc_dsi_pc),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BcDecodeSquashInst":
        return cls(
            bc_dsi_seqnum=d.get("bc_dsi_seqnum", 0),
            bc_dsi_tid=d.get("bc_dsi_tid", 0),
            bc_dsi_pc=d.get("bc_dsi_pc", 0),
        )


@dataclass
class BackwardCtrlBus:
    """All backward control bus signals from Section 3.2.1."""

    bc_fetch_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_fetch_next_pc: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_commit_pc: List[int] = field(default_factory=lambda: [0] * P.MaxThreads)
    bc_mispredict_inst: List[BcMispredictInst] = field(
        default_factory=lambda: [
            BcMispredictInst() for _ in range(P.MaxThreads)
        ]
    )
    bc_squash_inst: List[BcSquashInst] = field(
        default_factory=lambda: [BcSquashInst() for _ in range(P.MaxThreads)]
    )
    bc_done_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_branch_taken: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_interrupt_pending: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_clear_interrupt: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_trap_pending: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_decode_squash_to_fetch: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_decode_squash_inst_to_fetch: List[BcDecodeSquashInst] = field(
        default_factory=lambda: [
            BcDecodeSquashInst() for _ in range(P.MaxThreads)
        ]
    )
    bc_decode_branch_mispredict_to_fetch: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_decode_branch_taken_to_fetch: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_decode_done_seqnum_to_fetch: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_decode_next_pc: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_decode_block_to_fetch: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_decode_unblock_to_fetch: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_decode_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_rename_block: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_rename_unblock: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_rename_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_rename_commit_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_rename_squash_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_rename_rob_squashing: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_free_iq_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_iq_dispatched: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_used_iq: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_free_lq_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_free_sq_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_used_lsq: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_dispatched_to_lq: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_dispatched_to_sq: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_free_rob_entries: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_rob_empty: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_used_rob: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_serialize_after_active: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_block: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_unblock: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_rob_squashing: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iew_has_stores_to_wb: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_non_spec_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    bc_strictly_ordered_load: List[BcStrictlyOrderedLoad] = field(
        default_factory=lambda: [
            BcStrictlyOrderedLoad() for _ in range(P.MaxThreads)
        ]
    )
    bc_strictly_ordered: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )
    bc_iq_count: List[int] = field(default_factory=lambda: [0] * P.MaxThreads)
    bc_ldstq_count: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )
    dr_stall_cause: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_fetch_squash": list(self.bc_fetch_squash),
            "bc_fetch_next_pc": [_u64(v) for v in self.bc_fetch_next_pc],
            "bc_commit_pc": [_u64(v) for v in self.bc_commit_pc],
            "bc_mispredict_inst": [
                inst.to_dict() for inst in self.bc_mispredict_inst
            ],
            "bc_squash_inst": [inst.to_dict() for inst in self.bc_squash_inst],
            "bc_done_seqnum": [_u48(v) for v in self.bc_done_seqnum],
            "bc_branch_taken": list(self.bc_branch_taken),
            "bc_interrupt_pending": list(self.bc_interrupt_pending),
            "bc_clear_interrupt": list(self.bc_clear_interrupt),
            "bc_trap_pending": list(self.bc_trap_pending),
            "bc_decode_squash_to_fetch": list(self.bc_decode_squash_to_fetch),
            "bc_decode_squash_inst_to_fetch": [
                inst.to_dict() for inst in self.bc_decode_squash_inst_to_fetch
            ],
            "bc_decode_branch_mispredict_to_fetch": list(
                self.bc_decode_branch_mispredict_to_fetch
            ),
            "bc_decode_branch_taken_to_fetch": list(
                self.bc_decode_branch_taken_to_fetch
            ),
            "bc_decode_done_seqnum_to_fetch": [
                _u48(v) for v in self.bc_decode_done_seqnum_to_fetch
            ],
            "bc_decode_next_pc": [_u64(v) for v in self.bc_decode_next_pc],
            "bc_decode_block_to_fetch": list(self.bc_decode_block_to_fetch),
            "bc_decode_unblock_to_fetch": list(
                self.bc_decode_unblock_to_fetch
            ),
            "bc_decode_squash": list(self.bc_decode_squash),
            "bc_rename_block": list(self.bc_rename_block),
            "bc_rename_unblock": list(self.bc_rename_unblock),
            "bc_rename_squash": list(self.bc_rename_squash),
            "bc_rename_commit_seqnum": [
                _u48(v) for v in self.bc_rename_commit_seqnum
            ],
            "bc_rename_squash_seqnum": [
                _u48(v) for v in self.bc_rename_squash_seqnum
            ],
            "bc_rename_rob_squashing": list(self.bc_rename_rob_squashing),
            "bc_free_iq_entries": list(self.bc_free_iq_entries),
            "bc_iq_dispatched": list(self.bc_iq_dispatched),
            "bc_used_iq": list(self.bc_used_iq),
            "bc_free_lq_entries": list(self.bc_free_lq_entries),
            "bc_free_sq_entries": list(self.bc_free_sq_entries),
            "bc_used_lsq": list(self.bc_used_lsq),
            "bc_dispatched_to_lq": list(self.bc_dispatched_to_lq),
            "bc_dispatched_to_sq": list(self.bc_dispatched_to_sq),
            "bc_free_rob_entries": list(self.bc_free_rob_entries),
            "bc_rob_empty": list(self.bc_rob_empty),
            "bc_used_rob": list(self.bc_used_rob),
            "bc_serialize_after_active": list(self.bc_serialize_after_active),
            "bc_iew_block": list(self.bc_iew_block),
            "bc_iew_unblock": list(self.bc_iew_unblock),
            "bc_iew_squash": list(self.bc_iew_squash),
            "bc_iew_rob_squashing": list(self.bc_iew_rob_squashing),
            "bc_iew_has_stores_to_wb": list(self.bc_iew_has_stores_to_wb),
            "bc_non_spec_seqnum": [_u48(v) for v in self.bc_non_spec_seqnum],
            "bc_strictly_ordered_load": [
                inst.to_dict() for inst in self.bc_strictly_ordered_load
            ],
            "bc_strictly_ordered": list(self.bc_strictly_ordered),
            "bc_iq_count": list(self.bc_iq_count),
            "bc_ldstq_count": list(self.bc_ldstq_count),
            "dr_stall_cause": list(self.dr_stall_cause),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BackwardCtrlBus":
        return cls(
            bc_fetch_squash=d.get("bc_fetch_squash", [False] * P.MaxThreads),
            bc_fetch_next_pc=d.get("bc_fetch_next_pc", [0] * P.MaxThreads),
            bc_commit_pc=d.get("bc_commit_pc", [0] * P.MaxThreads),
            bc_mispredict_inst=[
                BcMispredictInst.from_dict(x)
                for x in d.get(
                    "bc_mispredict_inst",
                    [
                        BcMispredictInst().to_dict()
                        for _ in range(P.MaxThreads)
                    ],
                )
            ],
            bc_squash_inst=[
                BcSquashInst.from_dict(x)
                for x in d.get(
                    "bc_squash_inst",
                    [BcSquashInst().to_dict() for _ in range(P.MaxThreads)],
                )
            ],
            bc_done_seqnum=d.get("bc_done_seqnum", [0] * P.MaxThreads),
            bc_branch_taken=d.get("bc_branch_taken", [False] * P.MaxThreads),
            bc_interrupt_pending=d.get(
                "bc_interrupt_pending", [False] * P.MaxThreads
            ),
            bc_clear_interrupt=d.get(
                "bc_clear_interrupt", [False] * P.MaxThreads
            ),
            bc_trap_pending=d.get("bc_trap_pending", [False] * P.MaxThreads),
            bc_decode_squash_to_fetch=d.get(
                "bc_decode_squash_to_fetch", [False] * P.MaxThreads
            ),
            bc_decode_squash_inst_to_fetch=[
                BcDecodeSquashInst.from_dict(x)
                for x in d.get(
                    "bc_decode_squash_inst_to_fetch",
                    [
                        BcDecodeSquashInst().to_dict()
                        for _ in range(P.MaxThreads)
                    ],
                )
            ],
            bc_decode_branch_mispredict_to_fetch=d.get(
                "bc_decode_branch_mispredict_to_fetch", [False] * P.MaxThreads
            ),
            bc_decode_branch_taken_to_fetch=d.get(
                "bc_decode_branch_taken_to_fetch", [False] * P.MaxThreads
            ),
            bc_decode_done_seqnum_to_fetch=d.get(
                "bc_decode_done_seqnum_to_fetch", [0] * P.MaxThreads
            ),
            bc_decode_next_pc=d.get("bc_decode_next_pc", [0] * P.MaxThreads),
            bc_decode_block_to_fetch=d.get(
                "bc_decode_block_to_fetch", [False] * P.MaxThreads
            ),
            bc_decode_unblock_to_fetch=d.get(
                "bc_decode_unblock_to_fetch", [False] * P.MaxThreads
            ),
            bc_decode_squash=d.get("bc_decode_squash", [False] * P.MaxThreads),
            bc_rename_block=d.get("bc_rename_block", [False] * P.MaxThreads),
            bc_rename_unblock=d.get(
                "bc_rename_unblock", [False] * P.MaxThreads
            ),
            bc_rename_squash=d.get("bc_rename_squash", [False] * P.MaxThreads),
            bc_rename_commit_seqnum=d.get(
                "bc_rename_commit_seqnum", [0] * P.MaxThreads
            ),
            bc_rename_squash_seqnum=d.get(
                "bc_rename_squash_seqnum", [0] * P.MaxThreads
            ),
            bc_rename_rob_squashing=d.get(
                "bc_rename_rob_squashing", [False] * P.MaxThreads
            ),
            bc_free_iq_entries=d.get("bc_free_iq_entries", [0] * P.MaxThreads),
            bc_iq_dispatched=d.get("bc_iq_dispatched", [0] * P.MaxThreads),
            bc_used_iq=d.get("bc_used_iq", [False] * P.MaxThreads),
            bc_free_lq_entries=d.get("bc_free_lq_entries", [0] * P.MaxThreads),
            bc_free_sq_entries=d.get("bc_free_sq_entries", [0] * P.MaxThreads),
            bc_used_lsq=d.get("bc_used_lsq", [False] * P.MaxThreads),
            bc_dispatched_to_lq=d.get(
                "bc_dispatched_to_lq", [0] * P.MaxThreads
            ),
            bc_dispatched_to_sq=d.get(
                "bc_dispatched_to_sq", [0] * P.MaxThreads
            ),
            bc_free_rob_entries=d.get(
                "bc_free_rob_entries", [0] * P.MaxThreads
            ),
            bc_rob_empty=d.get("bc_rob_empty", [False] * P.MaxThreads),
            bc_used_rob=d.get("bc_used_rob", [False] * P.MaxThreads),
            bc_serialize_after_active=d.get(
                "bc_serialize_after_active", [False] * P.MaxThreads
            ),
            bc_iew_block=d.get("bc_iew_block", [False] * P.MaxThreads),
            bc_iew_unblock=d.get("bc_iew_unblock", [False] * P.MaxThreads),
            bc_iew_squash=d.get("bc_iew_squash", [False] * P.MaxThreads),
            bc_iew_rob_squashing=d.get(
                "bc_iew_rob_squashing", [False] * P.MaxThreads
            ),
            bc_iew_has_stores_to_wb=d.get(
                "bc_iew_has_stores_to_wb", [False] * P.MaxThreads
            ),
            bc_non_spec_seqnum=d.get("bc_non_spec_seqnum", [0] * P.MaxThreads),
            bc_strictly_ordered_load=[
                BcStrictlyOrderedLoad.from_dict(x)
                for x in d.get(
                    "bc_strictly_ordered_load",
                    [
                        BcStrictlyOrderedLoad().to_dict()
                        for _ in range(P.MaxThreads)
                    ],
                )
            ],
            bc_strictly_ordered=d.get(
                "bc_strictly_ordered", [False] * P.MaxThreads
            ),
            bc_iq_count=d.get("bc_iq_count", [0] * P.MaxThreads),
            bc_ldstq_count=d.get("bc_ldstq_count", [0] * P.MaxThreads),
            dr_stall_cause=d.get("dr_stall_cause", [0] * P.MaxThreads),
        )

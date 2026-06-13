"""BAC tick/control interface (Section 2.1, 9.6).

Decoupled frontend mode: BAC tick() processes backward bus signals,
generates fetch targets, and updates thread status.
"""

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
    _u48,
    _u8,
    _u64,
)


@dataclass
class BACTickReq:
    """BAC tick request — carries backward bus signals for one cycle.

    Spec reference: Section 2.1 tick(), Section 3.3 backward control bus.
    All signals are combinational (delay=0 in decoupled mode per Section 9.2).
    """

    # --- Commit signals (Section 3.3.1) ---
    bc_commit_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Commit squash signal per thread
    bc_commit_pc: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # Corrected PC after mispredict/trap
    bc_mispredict_inst_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Mispredict instruction valid (non-null)
    bc_mispredict_inst_is_control: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Mispredict instruction is a control instruction
    bc_bb_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # BasicBlockIdxWidth per thread
    bc_branch_taken: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Actual branch direction (valid with mispredict)
    bc_done_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # SeqNumWidth=48, done seqnum for BPU batch commit walk boundary

    # --- Decode signals (Section 3.3.2) ---
    bc_decode_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Decode squash signal per thread
    bc_decode_next_pc: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # Corrected PC from decode-detected mispredict
    bc_decode_branch_mispredict: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Decode detected branch mispredict
    bc_decode_branch_taken: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Actual branch direction from decode
    bc_decode_bb_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # BasicBlockIdxWidth per thread from decode

    # --- Stall signals (Section 2.9) ---
    bc_drain_stall: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # CPU drain stall per thread

    # --- PC state for clearStates (Section 2.10) ---
    bc_committed_pc: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # CPU committed PC state per thread

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bc_commit_squash": list(self.bc_commit_squash),
            "bc_commit_pc": [_u64(v) for v in self.bc_commit_pc],
            "bc_mispredict_inst_valid": list(self.bc_mispredict_inst_valid),
            "bc_mispredict_inst_is_control": list(
                self.bc_mispredict_inst_is_control
            ),
            "bc_bb_idx": [_u8(v) for v in self.bc_bb_idx],
            "bc_branch_taken": list(self.bc_branch_taken),
            "bc_done_seqnum": [_u48(v) for v in self.bc_done_seqnum],
            "bc_decode_squash": list(self.bc_decode_squash),
            "bc_decode_next_pc": [_u64(v) for v in self.bc_decode_next_pc],
            "bc_decode_branch_mispredict": list(
                self.bc_decode_branch_mispredict
            ),
            "bc_decode_branch_taken": list(self.bc_decode_branch_taken),
            "bc_decode_bb_idx": [_u8(v) for v in self.bc_decode_bb_idx],
            "bc_drain_stall": list(self.bc_drain_stall),
            "bc_committed_pc": [_u64(v) for v in self.bc_committed_pc],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BACTickReq":
        return cls(
            bc_commit_squash=d.get("bc_commit_squash", [False] * P.MaxThreads),
            bc_commit_pc=d.get("bc_commit_pc", [0] * P.MaxThreads),
            bc_mispredict_inst_valid=d.get(
                "bc_mispredict_inst_valid", [False] * P.MaxThreads
            ),
            bc_mispredict_inst_is_control=d.get(
                "bc_mispredict_inst_is_control", [False] * P.MaxThreads
            ),
            bc_bb_idx=d.get("bc_bb_idx", [0] * P.MaxThreads),
            bc_branch_taken=d.get("bc_branch_taken", [False] * P.MaxThreads),
            bc_done_seqnum=d.get("bc_done_seqnum", [0] * P.MaxThreads),
            bc_decode_squash=d.get("bc_decode_squash", [False] * P.MaxThreads),
            bc_decode_next_pc=d.get("bc_decode_next_pc", [0] * P.MaxThreads),
            bc_decode_branch_mispredict=d.get(
                "bc_decode_branch_mispredict", [False] * P.MaxThreads
            ),
            bc_decode_branch_taken=d.get(
                "bc_decode_branch_taken", [False] * P.MaxThreads
            ),
            bc_decode_bb_idx=d.get("bc_decode_bb_idx", [0] * P.MaxThreads),
            bc_drain_stall=d.get("bc_drain_stall", [False] * P.MaxThreads),
            bc_committed_pc=d.get("bc_committed_pc", [0] * P.MaxThreads),
        )


@dataclass
class BACTickResp:
    """BAC tick response — status change and activity flags.

    Spec reference: Section 2.1 tick().
    """

    status_change: bool = False  # Any BAC thread status transition occurred
    activity: bool = False  # BAC was active this cycle (Running state)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status_change": bool(self.status_change),
            "activity": bool(self.activity),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BACTickResp":
        return cls(
            status_change=d.get("status_change", False),
            activity=d.get("activity", False),
        )

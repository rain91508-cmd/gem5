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
    bc_mispredict_inst: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Non-null = branch mispredict (corrective squash); null = trap (simple squash)
    bc_bb_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # BasicBlockIdxWidth per thread (for squash)
    bc_branch_taken: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Actual branch direction (valid with mispredict)
    bc_commit_bb_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # BasicBlockIdxWidth per thread (for training walk boundary)

    # --- Decode signals (Section 3.3.2) ---
    # Decode squash can only occur for one thread per cycle (scalar + tid)
    bc_decode_squash: bool = False  # Decode squash signal
    bc_decode_tid: int = 0  # Thread being squashed by decode
    bc_decode_next_pc: int = 0  # Corrected PC from decode-detected mispredict
    bc_decode_branch_mispredict: bool = False  # Decode detected branch mispredict
    bc_decode_branch_taken: bool = False  # Actual branch direction from decode
    bc_decode_bb_idx: int = 0  # BasicBlockIdxWidth from decode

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
            "bc_mispredict_inst": list(self.bc_mispredict_inst),
            "bc_bb_idx": [_u8(v) for v in self.bc_bb_idx],
            "bc_branch_taken": list(self.bc_branch_taken),
            "bc_commit_bb_idx": [_u8(v) for v in self.bc_commit_bb_idx],
            "bc_decode_squash": bool(self.bc_decode_squash),
            "bc_decode_tid": self.bc_decode_tid,
            "bc_decode_next_pc": _u64(self.bc_decode_next_pc),
            "bc_decode_branch_mispredict": bool(self.bc_decode_branch_mispredict),
            "bc_decode_branch_taken": bool(self.bc_decode_branch_taken),
            "bc_decode_bb_idx": _u8(self.bc_decode_bb_idx),
            "bc_drain_stall": list(self.bc_drain_stall),
            "bc_committed_pc": [_u64(v) for v in self.bc_committed_pc],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BACTickReq":
        return cls(
            bc_commit_squash=d.get("bc_commit_squash", [False] * P.MaxThreads),
            bc_commit_pc=d.get("bc_commit_pc", [0] * P.MaxThreads),
            bc_mispredict_inst=d.get(
                "bc_mispredict_inst", [False] * P.MaxThreads
            ),
            bc_bb_idx=d.get("bc_bb_idx", [0] * P.MaxThreads),
            bc_branch_taken=d.get("bc_branch_taken", [False] * P.MaxThreads),
            bc_commit_bb_idx=d.get("bc_commit_bb_idx", [0] * P.MaxThreads),
            bc_decode_squash=d.get("bc_decode_squash", False),
            bc_decode_tid=d.get("bc_decode_tid", 0),
            bc_decode_next_pc=d.get("bc_decode_next_pc", 0),
            bc_decode_branch_mispredict=d.get("bc_decode_branch_mispredict", False),
            bc_decode_branch_taken=d.get("bc_decode_branch_taken", False),
            bc_decode_bb_idx=d.get("bc_decode_bb_idx", 0),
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

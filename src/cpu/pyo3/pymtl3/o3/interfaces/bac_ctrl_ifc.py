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
    Optional,
)

from ..params import O3Params as P
from .backward_ctrl_ifc import CommitInfo
from .types import (
    _u8,
    _u64,
)


@dataclass
class BACBackwardCtrlBus:
    """BAC tick request — carries backward bus signals for one cycle.

    Spec reference: Section 2.1 tick(), Section 3.3 backward control bus.
    All signals are combinational (delay=0 in decoupled mode per Section 9.2).
    """

    # --- Commit signals (Section 3.3.1) ---
    bc_commit_squash: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # Commit squash signal per thread
    commit_info: List[CommitInfo] = field(
        default_factory=lambda: [CommitInfo() for _ in range(P.MaxThreads)]
    )  # Per-thread commit info (pc, mispredict, branchTaken, etc.)
    bc_bb_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxThreads
    )  # BasicBlockIdxWidth per thread (for squash)
    bc_commit_bb_idx: List[int] = field(
        default_factory=lambda: [None] * P.MaxThreads
    )  # BasicBlockIdxWidth per thread (for training walk boundary); None means not provided
    bc_commit_end_of_bb: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # ADR 0016: committed head is this block's terminal (gates the hist release)

    # --- Decode signals (Section 3.3.2) ---
    # Decode squash can only occur for one thread per cycle (scalar + tid)
    dec_bpu_squash: bool = False  # Decode squash signal
    dec_bpu_tid: int = 0  # Thread being squashed by decode
    dec_bpu_next_pc: int = 0  # Corrected PC from decode-detected mispredict
    dec_bpu_branch_mispredict: bool = (
        False  # Decode detected branch mispredict
    )
    dec_bpu_branch_taken: bool = False  # Actual branch direction from decode
    dec_bpu_bb_idx: int = 0  # BasicBlockIdxWidth from decode
    dec_bpu_btb_miss: bool = (
        False  # BTB missed this branch (decode discovered it)
    )
    # BTB instruction-size encoding (1=32-bit, 0=16-bit RVC) for the branch
    # discovered at decode — used to train the BTB entry with the correct size.
    dec_bpu_inst_size: int = 1
    # BTB-miss branch metadata for the type=2 placeholder squash (spec
    # BPredUnit §3.6): the branch PC (pc=), the actual target (target=), and
    # branch type/call/uncond flags. Fixes the compound bug where BAC sent
    # pc=target (bac_cl P3b swap). Added 2026-08-16 bpred recreation.
    dec_bpu_pc: int = 0  # Branch PC
    dec_bpu_branch_type: int = 0  # BranchType enum (3 bits)
    dec_bpu_is_call: bool = False  # Is call instruction
    dec_bpu_is_uncond: bool = False  # Is unconditional branch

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
            "commit_info": [ci.to_dict() for ci in self.commit_info],
            "bc_bb_idx": [_u8(v) for v in self.bc_bb_idx],
            "bc_commit_bb_idx": [
                _u8(v) if v is not None else None
                for v in self.bc_commit_bb_idx
            ],
            "bc_commit_end_of_bb": [bool(v) for v in self.bc_commit_end_of_bb],
            "dec_bpu_squash": bool(self.dec_bpu_squash),
            "dec_bpu_tid": self.dec_bpu_tid,
            "dec_bpu_next_pc": _u64(self.dec_bpu_next_pc),
            "dec_bpu_branch_mispredict": bool(self.dec_bpu_branch_mispredict),
            "dec_bpu_branch_taken": bool(self.dec_bpu_branch_taken),
            "dec_bpu_bb_idx": _u8(self.dec_bpu_bb_idx),
            "dec_bpu_btb_miss": bool(self.dec_bpu_btb_miss),
            "dec_bpu_inst_size": self.dec_bpu_inst_size & 0x1,
            "dec_bpu_pc": _u64(self.dec_bpu_pc),
            "dec_bpu_branch_type": self.dec_bpu_branch_type & 0x7,
            "dec_bpu_is_call": bool(self.dec_bpu_is_call),
            "dec_bpu_is_uncond": bool(self.dec_bpu_is_uncond),
            "bc_drain_stall": list(self.bc_drain_stall),
            "bc_committed_pc": [_u64(v) for v in self.bc_committed_pc],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BACBackwardCtrlBus":
        return cls(
            bc_commit_squash=d.get("bc_commit_squash", [False] * P.MaxThreads),
            commit_info=[
                CommitInfo.from_dict(x)
                for x in d.get(
                    "commit_info",
                    [CommitInfo().to_dict() for _ in range(P.MaxThreads)],
                )
            ],
            bc_bb_idx=d.get("bc_bb_idx", [0] * P.MaxThreads),
            bc_commit_bb_idx=d.get("bc_commit_bb_idx", [None] * P.MaxThreads),
            bc_commit_end_of_bb=d.get(
                "bc_commit_end_of_bb", [False] * P.MaxThreads
            ),
            dec_bpu_squash=d.get("dec_bpu_squash", False),
            dec_bpu_tid=d.get("dec_bpu_tid", 0),
            dec_bpu_next_pc=d.get("dec_bpu_next_pc", 0),
            dec_bpu_branch_mispredict=d.get(
                "dec_bpu_branch_mispredict", False
            ),
            dec_bpu_branch_taken=d.get("dec_bpu_branch_taken", False),
            dec_bpu_bb_idx=d.get("dec_bpu_bb_idx", 0),
            dec_bpu_inst_size=d.get("dec_bpu_inst_size", 1),
            dec_bpu_pc=d.get("dec_bpu_pc", 0),
            dec_bpu_branch_type=d.get("dec_bpu_branch_type", 0),
            dec_bpu_is_call=d.get("dec_bpu_is_call", False),
            dec_bpu_is_uncond=d.get("dec_bpu_is_uncond", False),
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

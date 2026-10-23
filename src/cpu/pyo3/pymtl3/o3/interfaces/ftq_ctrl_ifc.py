"""FTQ control interface (Section 3.5).

BAC communicates with the FTQ via direct control method calls.
In hardware, these translate to point-to-point control signals.

Spec reference: Section 3.5 BAC <-> FTQ Control.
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
from .types import (
    _u8,
    _u64,
    TermKind,
)


@dataclass
class FTQInsertReq:
    """FTQ insert request — BAC inserts a completed fetch target.

    Spec reference: Section 3.1 bac_to_ftq signals, Section 3.5 ftq_insert_valid.
    Note: ftq_entry_valid is a separate valid signal, not part of the request data.
    Note: actually_taken is stored in BPU metadata, not in FTQ entry (Section 7.1).
    Note: branch_type is omitted per spec Section 9.3 (not in spec's FTQ entry structure).
    Note: ft_seqnum removed per spec — not stored in FTQ entry (bypass path eliminated).
    """

    ftq_tid: int = 0  # Thread ID, MaxThreadBits (4 bits max)
    ftq_start_pc: int = 0  # Start PC of the basic block, AddrWidth=64
    ftq_end_pc: int = 0  # End PC of the basic block, AddrWidth=64
    ftq_pred_target: int = (
        0  # Predicted target PC (valid only when is_branch=1)
    )
    ftq_is_branch: bool = False  # v2 delta §1.1: this FT ENDS THE BB (>=1
    # member; an all-not-taken member set still ends it at the window edge).
    # `is_branch=1` with `branch_taken=0` is legal and common.
    ftq_term_kind: int = int(
        TermKind.NO_TERMINAL
    )  # ADR-0052 D16: how this FT ends (TAKEN at `ftq_term_slot`, or the
    # window edge).  Replaces `ftq_branch_taken`, which was the same fact in a
    # field named for a branch property and left "which granule is the last" to
    # be re-derived from `ftq_end_pc` by every consumer.
    ftq_term_slot: int = (
        -1  # ABSOLUTE window slot of the terminal granule, same keying as
        # `ftq_slots_valid`: `(ftq_end_pc - ftq_window_base) // 2 - 1`.
        # `-1` = no FT view (never emitted by BAC).
    )
    # --- I6 (plan-set 2026-09-22, Fix 3): `None` = absent ------------------
    # `0` is a LEGAL allocated row index (BasicBlockIdxWidth=8), so it cannot
    # stand for "absent".  `None` is the out-of-band guard (same convention as
    # `bc_commit_bb_idx` in bac_ctrl_ifc.py); it must survive to_dict/from_dict.
    ftq_bb_idx: Optional[int] = (
        None  # The BB row idx from predict_ft; shared across the BB's FTs
    )
    # --- v2 delta (FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1.1/§1.4) ---
    # Copied verbatim from BAC (no derivation, no filtering; BAC A-1).
    ftq_window_base: int = (
        0  # align_down(start_pc, FT_SIZE), AddrWidth=64
    )
    ftq_slots_valid: int = (
        0  # 16-bit member bitmap, ABSOLUTE 2B-slot indexing; the BPU row's
        # `ft_bitmap` verbatim (one member-set representation, no conversion)
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_tid": self.ftq_tid,
            "ftq_start_pc": _u64(self.ftq_start_pc),
            "ftq_end_pc": _u64(self.ftq_end_pc),
            "ftq_pred_target": _u64(self.ftq_pred_target),
            "ftq_is_branch": bool(self.ftq_is_branch),
            "ftq_term_kind": int(self.ftq_term_kind),
            "ftq_term_slot": self.ftq_term_slot,
            # `_u8(None)` raises; guard before masking (types.py:35).
            "ftq_bb_idx": (
                None if self.ftq_bb_idx is None else _u8(self.ftq_bb_idx)
            ),
            "ftq_window_base": _u64(self.ftq_window_base),
            "ftq_slots_valid": self.ftq_slots_valid & 0xFFFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FTQInsertReq":
        return cls(
            ftq_tid=d.get("ftq_tid", 0),
            ftq_start_pc=d.get("ftq_start_pc", 0),
            ftq_end_pc=d.get("ftq_end_pc", 0),
            ftq_pred_target=d.get("ftq_pred_target", 0),
            ftq_is_branch=d.get("ftq_is_branch", False),
            ftq_term_kind=d.get("ftq_term_kind", int(TermKind.NO_TERMINAL)),
            ftq_term_slot=d.get("ftq_term_slot", -1),
            # I6: an absent index stays `None`; never silently 0.
            ftq_bb_idx=d.get("ftq_bb_idx", None),
            ftq_window_base=d.get("ftq_window_base", 0),
            ftq_slots_valid=d.get("ftq_slots_valid", 0),
        )


@dataclass
class FTQStatusResp:
    """FTQ status response — BAC reads FTQ status flags.

    Spec reference: Section 3.5 ftq_is_full/ready signals.
    All status flags are combinational (same-cycle reads).
    Note: ftq_is_empty omitted per spec Section 9.3 (redundant with entry_count).
    """

    ftq_is_full: List[bool] = field(
        default_factory=lambda: [False] * P.MaxThreads
    )  # FTQ is full (back-pressure)
    ftq_is_ready: List[bool] = field(
        default_factory=lambda: [True] * P.MaxThreads
    )  # FTQ is valid/ready (not Invalid)
    ftq_entry_count: int = (
        0  # Number of entries currently in FTQ, log2(FTQSize+1) bits
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ftq_is_full": list(self.ftq_is_full),
            "ftq_is_ready": list(self.ftq_is_ready),
            "ftq_entry_count": self.ftq_entry_count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FTQStatusResp":
        return cls(
            ftq_is_full=d.get("ftq_is_full", [False] * P.MaxThreads),
            ftq_is_ready=d.get("ftq_is_ready", [True] * P.MaxThreads),
            ftq_entry_count=d.get("ftq_entry_count", 0),
        )

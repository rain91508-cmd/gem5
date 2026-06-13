"""Section 3.8.4 — RAS internal interface. Per-entry squash eliminated; replaced by bulk squash_to."""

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
    _u48,
    _u64,
)


@dataclass
class RASPushReq:
    """RAS push request."""

    ras_push_valid: bool = False  # push valid
    ras_push_tid: int = 0  # thread ID
    ras_push_return_addr: int = 0  # return address (AddrWidth)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ras_push_valid": bool(self.ras_push_valid),
            "ras_push_tid": self.ras_push_tid,
            "ras_push_return_addr": _u64(self.ras_push_return_addr),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RASPushReq":
        return cls(
            ras_push_valid=d.get("ras_push_valid", False),
            ras_push_tid=d.get("ras_push_tid", 0),
            ras_push_return_addr=d.get("ras_push_return_addr", 0),
        )


@dataclass
class RASPushResp:
    """RAS push response."""

    ras_push_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ras_push_bb_idx": _u8(self.ras_push_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RASPushResp":
        return cls(
            ras_push_bb_idx=d.get("ras_push_bb_idx", 0),
        )


@dataclass
class RASPopReq:
    """RAS pop request."""

    ras_pop_valid: bool = False  # pop valid
    ras_pop_tid: int = 0  # thread ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ras_pop_valid": bool(self.ras_pop_valid),
            "ras_pop_tid": self.ras_pop_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RASPopReq":
        return cls(
            ras_pop_valid=d.get("ras_pop_valid", False),
            ras_pop_tid=d.get("ras_pop_tid", 0),
        )


@dataclass
class RASPopResp:
    """RAS pop response."""

    ras_pop_target: int = 0  # return target (AddrWidth)
    ras_pop_empty: bool = False  # RAS empty
    ras_pop_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ras_pop_target": _u64(self.ras_pop_target),
            "ras_pop_empty": bool(self.ras_pop_empty),
            "ras_pop_bb_idx": _u8(self.ras_pop_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RASPopResp":
        return cls(
            ras_pop_target=d.get("ras_pop_target", 0),
            ras_pop_empty=d.get("ras_pop_empty", False),
            ras_pop_bb_idx=d.get("ras_pop_bb_idx", 0),
        )


@dataclass
class RASSquashToReq:
    """RAS bulk squash_to request."""

    ras_squash_to_valid: bool = False  # squash_to valid
    ras_squash_to_tid: int = 0  # thread ID
    ras_squash_to_bb_idx: int = -1  # basic block index anchor

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ras_squash_to_valid": bool(self.ras_squash_to_valid),
            "ras_squash_to_tid": self.ras_squash_to_tid,
            "ras_squash_to_bb_idx": self.ras_squash_to_bb_idx & 0xFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RASSquashToReq":
        return cls(
            ras_squash_to_valid=d.get("ras_squash_to_valid", False),
            ras_squash_to_tid=d.get("ras_squash_to_tid", 0),
            ras_squash_to_bb_idx=d.get("ras_squash_to_bb_idx", -1),
        )


@dataclass
class RASCommitReq:
    """RAS commit request."""

    ras_commit_valid: bool = False  # commit valid
    ras_commit_tid: int = 0  # thread ID
    ras_commit_mispredict: bool = False  # mispredict flag
    ras_commit_br_type: int = 0  # branch type (BranchTypeWidth=3)
    ras_commit_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "ras_commit_valid": bool(self.ras_commit_valid),
            "ras_commit_tid": self.ras_commit_tid,
            "ras_commit_mispredict": bool(self.ras_commit_mispredict),
            "ras_commit_br_type": self.ras_commit_br_type & 0x7,
            "ras_commit_bb_idx": _u8(self.ras_commit_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "RASCommitReq":
        return cls(
            ras_commit_valid=d.get("ras_commit_valid", False),
            ras_commit_tid=d.get("ras_commit_tid", 0),
            ras_commit_mispredict=d.get("ras_commit_mispredict", False),
            ras_commit_br_type=d.get("ras_commit_br_type", 0),
            ras_commit_bb_idx=d.get("ras_commit_bb_idx", 0),
        )

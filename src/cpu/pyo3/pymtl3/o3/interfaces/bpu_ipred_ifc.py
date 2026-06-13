"""Section 3.8.3 — Indirect Predictor internal interface. Per-entry squash eliminated; replaced by bulk squash_to."""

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
class IPredLookupReq:
    """Indirect predictor lookup request."""

    iPred_lookup_req_valid: bool = False  # request valid
    iPred_lookup_pc: int = 0  # program counter (AddrWidth)
    iPred_lookup_tid: int = 0  # thread ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iPred_lookup_req_valid": bool(self.iPred_lookup_req_valid),
            "iPred_lookup_pc": _u64(self.iPred_lookup_pc),
            "iPred_lookup_tid": self.iPred_lookup_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IPredLookupReq":
        return cls(
            iPred_lookup_req_valid=d.get("iPred_lookup_req_valid", False),
            iPred_lookup_pc=d.get("iPred_lookup_pc", 0),
            iPred_lookup_tid=d.get("iPred_lookup_tid", 0),
        )


@dataclass
class IPredLookupResp:
    """Indirect predictor lookup response."""

    iPred_lookup_hit: bool = False  # lookup hit
    iPred_lookup_target: int = 0  # predicted target (AddrWidth)
    iPred_lookup_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iPred_lookup_hit": bool(self.iPred_lookup_hit),
            "iPred_lookup_target": _u64(self.iPred_lookup_target),
            "iPred_lookup_bb_idx": _u8(self.iPred_lookup_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IPredLookupResp":
        return cls(
            iPred_lookup_hit=d.get("iPred_lookup_hit", False),
            iPred_lookup_target=d.get("iPred_lookup_target", 0),
            iPred_lookup_bb_idx=d.get("iPred_lookup_bb_idx", 0),
        )


@dataclass
class IPredSpecUpdateReq:
    """Indirect predictor speculative update request."""

    iPred_spec_update_valid: bool = False  # update valid
    iPred_spec_update_pc: int = 0  # program counter (AddrWidth)
    iPred_spec_update_tid: int = 0  # thread ID
    iPred_spec_update_taken: bool = False  # branch taken
    iPred_spec_update_target: int = 0  # branch target (AddrWidth)
    iPred_spec_update_br_type: int = 0  # branch type (BranchTypeWidth=3)
    iPred_spec_update_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iPred_spec_update_valid": bool(self.iPred_spec_update_valid),
            "iPred_spec_update_pc": _u64(self.iPred_spec_update_pc),
            "iPred_spec_update_tid": self.iPred_spec_update_tid,
            "iPred_spec_update_taken": bool(self.iPred_spec_update_taken),
            "iPred_spec_update_target": _u64(self.iPred_spec_update_target),
            "iPred_spec_update_br_type": self.iPred_spec_update_br_type & 0x7,
            "iPred_spec_update_bb_idx": _u8(self.iPred_spec_update_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IPredSpecUpdateReq":
        return cls(
            iPred_spec_update_valid=d.get("iPred_spec_update_valid", False),
            iPred_spec_update_pc=d.get("iPred_spec_update_pc", 0),
            iPred_spec_update_tid=d.get("iPred_spec_update_tid", 0),
            iPred_spec_update_taken=d.get("iPred_spec_update_taken", False),
            iPred_spec_update_target=d.get("iPred_spec_update_target", 0),
            iPred_spec_update_br_type=d.get("iPred_spec_update_br_type", 0),
            iPred_spec_update_bb_idx=d.get("iPred_spec_update_bb_idx", 0),
        )


@dataclass
class IPredCorrectReq:
    """Indirect predictor correction request."""

    iPred_correct_valid: bool = False  # correction valid
    iPred_correct_pc: int = 0  # program counter (AddrWidth)
    iPred_correct_tid: int = 0  # thread ID
    iPred_correct_taken: bool = False  # branch taken
    iPred_correct_target: int = 0  # branch target (AddrWidth)
    iPred_correct_br_type: int = 0  # branch type (BranchTypeWidth=3)
    iPred_correct_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iPred_correct_valid": bool(self.iPred_correct_valid),
            "iPred_correct_pc": _u64(self.iPred_correct_pc),
            "iPred_correct_tid": self.iPred_correct_tid,
            "iPred_correct_taken": bool(self.iPred_correct_taken),
            "iPred_correct_target": _u64(self.iPred_correct_target),
            "iPred_correct_br_type": self.iPred_correct_br_type & 0x7,
            "iPred_correct_bb_idx": _u8(self.iPred_correct_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IPredCorrectReq":
        return cls(
            iPred_correct_valid=d.get("iPred_correct_valid", False),
            iPred_correct_pc=d.get("iPred_correct_pc", 0),
            iPred_correct_tid=d.get("iPred_correct_tid", 0),
            iPred_correct_taken=d.get("iPred_correct_taken", False),
            iPred_correct_target=d.get("iPred_correct_target", 0),
            iPred_correct_br_type=d.get("iPred_correct_br_type", 0),
            iPred_correct_bb_idx=d.get("iPred_correct_bb_idx", 0),
        )


@dataclass
class IPredSquashToReq:
    """Indirect predictor bulk squash_to request."""

    iPred_squash_to_valid: bool = False  # squash_to valid
    iPred_squash_to_tid: int = 0  # thread ID
    iPred_squash_to_bb_idx: int = -1  # basic block index anchor

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iPred_squash_to_valid": bool(self.iPred_squash_to_valid),
            "iPred_squash_to_tid": self.iPred_squash_to_tid,
            "iPred_squash_to_bb_idx": self.iPred_squash_to_bb_idx & 0xFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IPredSquashToReq":
        return cls(
            iPred_squash_to_valid=d.get("iPred_squash_to_valid", False),
            iPred_squash_to_tid=d.get("iPred_squash_to_tid", 0),
            iPred_squash_to_bb_idx=d.get("iPred_squash_to_bb_idx", -1),
        )


@dataclass
class IPredCommitReq:
    """Indirect predictor commit request."""

    iPred_commit_valid: bool = False  # commit valid
    iPred_commit_tid: int = 0  # thread ID
    iPred_commit_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "iPred_commit_valid": bool(self.iPred_commit_valid),
            "iPred_commit_tid": self.iPred_commit_tid,
            "iPred_commit_bb_idx": _u8(self.iPred_commit_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IPredCommitReq":
        return cls(
            iPred_commit_valid=d.get("iPred_commit_valid", False),
            iPred_commit_tid=d.get("iPred_commit_tid", 0),
            iPred_commit_bb_idx=d.get("iPred_commit_bb_idx", 0),
        )

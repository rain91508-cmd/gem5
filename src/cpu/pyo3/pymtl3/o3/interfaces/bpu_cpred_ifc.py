"""BPredUnit Block Spec Section 3.8.2 — Conditional Predictor internal interface."""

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
class CPredLookupReq:
    """Conditional predictor lookup request."""

    cPred_lookup_req_valid: bool = False  # request valid
    cPred_lookup_pc: int = 0  # program counter (AddrWidth)
    cPred_lookup_tid: int = 0  # thread ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_lookup_req_valid": bool(self.cPred_lookup_req_valid),
            "cPred_lookup_pc": _u64(self.cPred_lookup_pc),
            "cPred_lookup_tid": self.cPred_lookup_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredLookupReq":
        return cls(
            cPred_lookup_req_valid=d.get("cPred_lookup_req_valid", False),
            cPred_lookup_pc=d.get("cPred_lookup_pc", 0),
            cPred_lookup_tid=d.get("cPred_lookup_tid", 0),
        )


@dataclass
class CPredLookupResp:
    """Conditional predictor lookup response."""

    cPred_lookup_taken: bool = False  # predicted taken
    cPred_lookup_hist_idx: int = 0  # history index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_lookup_taken": bool(self.cPred_lookup_taken),
            "cPred_lookup_hist_idx": _u8(self.cPred_lookup_hist_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredLookupResp":
        return cls(
            cPred_lookup_taken=d.get("cPred_lookup_taken", False),
            cPred_lookup_hist_idx=d.get("cPred_lookup_hist_idx", 0),
        )


@dataclass
class CPredUpdateHistReq:
    """Conditional predictor update history request."""

    cPred_update_hist_valid: bool = False  # update valid
    cPred_update_hist_pc: int = 0  # program counter (AddrWidth)
    cPred_update_hist_tid: int = 0  # thread ID
    cPred_update_hist_uncond: bool = False  # unconditional branch
    cPred_update_hist_taken: bool = False  # branch taken
    cPred_update_hist_target: int = 0  # branch target (AddrWidth)
    cPred_update_hist_idx: int = 0  # history index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_update_hist_valid": bool(self.cPred_update_hist_valid),
            "cPred_update_hist_pc": _u64(self.cPred_update_hist_pc),
            "cPred_update_hist_tid": self.cPred_update_hist_tid,
            "cPred_update_hist_uncond": bool(self.cPred_update_hist_uncond),
            "cPred_update_hist_taken": bool(self.cPred_update_hist_taken),
            "cPred_update_hist_target": _u64(self.cPred_update_hist_target),
            "cPred_update_hist_idx": _u8(self.cPred_update_hist_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredUpdateHistReq":
        return cls(
            cPred_update_hist_valid=d.get("cPred_update_hist_valid", False),
            cPred_update_hist_pc=d.get("cPred_update_hist_pc", 0),
            cPred_update_hist_tid=d.get("cPred_update_hist_tid", 0),
            cPred_update_hist_uncond=d.get("cPred_update_hist_uncond", False),
            cPred_update_hist_taken=d.get("cPred_update_hist_taken", False),
            cPred_update_hist_target=d.get("cPred_update_hist_target", 0),
            cPred_update_hist_idx=d.get("cPred_update_hist_idx", 0),
        )


@dataclass
class CPredTrainReq:
    """Conditional predictor training request."""

    cPred_train_valid: bool = False  # train valid
    cPred_train_pc: int = 0  # program counter (AddrWidth)
    cPred_train_tid: int = 0  # thread ID
    cPred_train_taken: bool = False  # actual taken outcome
    cPred_train_hist_idx: int = 0  # history index
    cPred_train_squashed: bool = False  # squashed flag
    cPred_train_target: int = 0  # branch target (AddrWidth)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_train_valid": bool(self.cPred_train_valid),
            "cPred_train_pc": _u64(self.cPred_train_pc),
            "cPred_train_tid": self.cPred_train_tid,
            "cPred_train_taken": bool(self.cPred_train_taken),
            "cPred_train_hist_idx": _u8(self.cPred_train_hist_idx),
            "cPred_train_squashed": bool(self.cPred_train_squashed),
            "cPred_train_target": _u64(self.cPred_train_target),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredTrainReq":
        return cls(
            cPred_train_valid=d.get("cPred_train_valid", False),
            cPred_train_pc=d.get("cPred_train_pc", 0),
            cPred_train_tid=d.get("cPred_train_tid", 0),
            cPred_train_taken=d.get("cPred_train_taken", False),
            cPred_train_hist_idx=d.get("cPred_train_hist_idx", 0),
            cPred_train_squashed=d.get("cPred_train_squashed", False),
            cPred_train_target=d.get("cPred_train_target", 0),
        )


@dataclass
class CPredSquashReq:
    """Conditional predictor squash request."""

    cPred_squash_valid: bool = False  # squash valid
    cPred_squash_tid: int = 0  # thread ID
    cPred_squash_hist_idx: int = 0  # history index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_squash_valid": bool(self.cPred_squash_valid),
            "cPred_squash_tid": self.cPred_squash_tid,
            "cPred_squash_hist_idx": _u8(self.cPred_squash_hist_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredSquashReq":
        return cls(
            cPred_squash_valid=d.get("cPred_squash_valid", False),
            cPred_squash_tid=d.get("cPred_squash_tid", 0),
            cPred_squash_hist_idx=d.get("cPred_squash_hist_idx", 0),
        )


@dataclass
class CPredPlaceholderReq:
    """Conditional predictor placeholder request."""

    cPred_placeholder_valid: bool = False  # placeholder valid
    cPred_placeholder_pc: int = 0  # program counter (AddrWidth)
    cPred_placeholder_tid: int = 0  # thread ID
    cPred_placeholder_uncond: bool = False  # unconditional branch

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_placeholder_valid": bool(self.cPred_placeholder_valid),
            "cPred_placeholder_pc": _u64(self.cPred_placeholder_pc),
            "cPred_placeholder_tid": self.cPred_placeholder_tid,
            "cPred_placeholder_uncond": bool(self.cPred_placeholder_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredPlaceholderReq":
        return cls(
            cPred_placeholder_valid=d.get("cPred_placeholder_valid", False),
            cPred_placeholder_pc=d.get("cPred_placeholder_pc", 0),
            cPred_placeholder_tid=d.get("cPred_placeholder_tid", 0),
            cPred_placeholder_uncond=d.get("cPred_placeholder_uncond", False),
        )


@dataclass
class CPredPlaceholderResp:
    """Conditional predictor placeholder response."""

    cPred_placeholder_hist_idx: int = 0  # history index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_placeholder_hist_idx": _u8(self.cPred_placeholder_hist_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredPlaceholderResp":
        return cls(
            cPred_placeholder_hist_idx=d.get("cPred_placeholder_hist_idx", 0),
        )

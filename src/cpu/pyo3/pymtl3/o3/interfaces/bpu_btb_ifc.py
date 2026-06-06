"""BPredUnit Block Spec Section 3.8.1 — BTB internal interface."""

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
class BTBLookupReq:
    """BTB lookup request."""

    btb_lookup_req_valid: bool = False  # request valid
    btb_lookup_pc: int = 0  # program counter (AddrWidth)
    btb_lookup_tid: int = 0  # thread ID

    def to_dict(self) -> Dict[str, Any]:
        return {
            "btb_lookup_req_valid": bool(self.btb_lookup_req_valid),
            "btb_lookup_pc": _u64(self.btb_lookup_pc),
            "btb_lookup_tid": self.btb_lookup_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBLookupReq":
        return cls(
            btb_lookup_req_valid=d.get("btb_lookup_req_valid", False),
            btb_lookup_pc=d.get("btb_lookup_pc", 0),
            btb_lookup_tid=d.get("btb_lookup_tid", 0),
        )


@dataclass
class BTBLookupResp:
    """BTB lookup response."""

    btb_lookup_hit: bool = False  # lookup hit

    def to_dict(self) -> Dict[str, Any]:
        return {
            "btb_lookup_hit": bool(self.btb_lookup_hit),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBLookupResp":
        return cls(
            btb_lookup_hit=d.get("btb_lookup_hit", False),
        )


@dataclass
class BTBAccessReq:
    """BTB access request (lookup with branch type)."""

    btb_access_req_valid: bool = False  # request valid
    btb_access_pc: int = 0  # program counter (AddrWidth)
    btb_access_tid: int = 0  # thread ID
    btb_access_type: int = 0  # branch type (BranchTypeWidth=3)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "btb_access_req_valid": bool(self.btb_access_req_valid),
            "btb_access_pc": _u64(self.btb_access_pc),
            "btb_access_tid": self.btb_access_tid,
            "btb_access_type": self.btb_access_type & 0x7,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBAccessReq":
        return cls(
            btb_access_req_valid=d.get("btb_access_req_valid", False),
            btb_access_pc=d.get("btb_access_pc", 0),
            btb_access_tid=d.get("btb_access_tid", 0),
            btb_access_type=d.get("btb_access_type", 0),
        )


@dataclass
class BTBAccessResp:
    """BTB access response."""

    btb_access_hit: bool = False  # access hit
    btb_access_target: int = 0  # branch target (AddrWidth)
    btb_access_type: int = 0  # branch type (BranchTypeWidth=3)
    btb_access_is_call: bool = False  # is call instruction
    btb_access_is_return: bool = False  # is return instruction
    btb_access_is_indirect: bool = False  # is indirect branch
    btb_access_is_uncond: bool = False  # is unconditional branch
    btb_access_inst_size: int = 4  # instruction size in bytes

    def to_dict(self) -> Dict[str, Any]:
        return {
            "btb_access_hit": bool(self.btb_access_hit),
            "btb_access_target": _u64(self.btb_access_target),
            "btb_access_type": self.btb_access_type & 0x7,
            "btb_access_is_call": bool(self.btb_access_is_call),
            "btb_access_is_return": bool(self.btb_access_is_return),
            "btb_access_is_indirect": bool(self.btb_access_is_indirect),
            "btb_access_is_uncond": bool(self.btb_access_is_uncond),
            "btb_access_inst_size": _u8(self.btb_access_inst_size),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBAccessResp":
        return cls(
            btb_access_hit=d.get("btb_access_hit", False),
            btb_access_target=d.get("btb_access_target", 0),
            btb_access_type=d.get("btb_access_type", 0),
            btb_access_is_call=d.get("btb_access_is_call", False),
            btb_access_is_return=d.get("btb_access_is_return", False),
            btb_access_is_indirect=d.get("btb_access_is_indirect", False),
            btb_access_is_uncond=d.get("btb_access_is_uncond", False),
            btb_access_inst_size=d.get("btb_access_inst_size", 4),
        )


@dataclass
class BTBUpdateReq:
    """BTB update request."""

    btb_update_valid: bool = False  # update valid
    btb_update_pc: int = 0  # program counter (AddrWidth)
    btb_update_tid: int = 0  # thread ID
    btb_update_target: int = 0  # branch target (AddrWidth)
    btb_update_type: int = 0  # branch type (BranchTypeWidth=3)
    btb_update_is_call: bool = False  # is call instruction
    btb_update_is_return: bool = False  # is return instruction
    btb_update_is_indirect: bool = False  # is indirect branch
    btb_update_is_uncond: bool = False  # is unconditional branch
    btb_update_inst_size: int = 4  # instruction size in bytes

    def to_dict(self) -> Dict[str, Any]:
        return {
            "btb_update_valid": bool(self.btb_update_valid),
            "btb_update_pc": _u64(self.btb_update_pc),
            "btb_update_tid": self.btb_update_tid,
            "btb_update_target": _u64(self.btb_update_target),
            "btb_update_type": self.btb_update_type & 0x7,
            "btb_update_is_call": bool(self.btb_update_is_call),
            "btb_update_is_return": bool(self.btb_update_is_return),
            "btb_update_is_indirect": bool(self.btb_update_is_indirect),
            "btb_update_is_uncond": bool(self.btb_update_is_uncond),
            "btb_update_inst_size": _u8(self.btb_update_inst_size),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBUpdateReq":
        return cls(
            btb_update_valid=d.get("btb_update_valid", False),
            btb_update_pc=d.get("btb_update_pc", 0),
            btb_update_tid=d.get("btb_update_tid", 0),
            btb_update_target=d.get("btb_update_target", 0),
            btb_update_type=d.get("btb_update_type", 0),
            btb_update_is_call=d.get("btb_update_is_call", False),
            btb_update_is_return=d.get("btb_update_is_return", False),
            btb_update_is_indirect=d.get("btb_update_is_indirect", False),
            btb_update_is_uncond=d.get("btb_update_is_uncond", False),
            btb_update_inst_size=d.get("btb_update_inst_size", 4),
        )

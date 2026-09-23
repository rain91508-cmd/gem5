"""BTB_v2 interfaces — BPredUnit_CL_v2_Block_Spec.md §1.2 + §1.6.1.

FROZEN at Layer 0 (plan §3/L0.3).  Field sets are exactly the spec's §1.2 and
§1.6.1 tables.  Do not add, rename or widen a field here; a field the spec
elsewhere requires but its table omits is a SPEC BUG to report.

Division of labour with `bpu_btb_ifc.py` (v1): that module keeps the v1
`access_req`/`update_req`/`flush_req` triple for BTBCL.  This module is the v2
window-organized surface: a per-FT WINDOW read (§1.2) plus per-branch install
and invalidate-all (§1.6.1).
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

from .types import (
    _u1,
    _u8,
    _u64,
)


@dataclass
class BTBWindowRecord:
    """One 2B-slot record of a BTB window.

    Spec §1.2 resp.records[]: `{valid, offset(4b), target(AddrWidth,
    slot-resolved), br_type(3b), is_call, is_return, is_indirect, is_uncond,
    inst_size(1b)}` — branch pc = `window_base + 2*offset`; DERIVED,
    inst_size encoding: 0 = 2 bytes (16-bit), 1 = 4 bytes (32-bit).
    never stored.
    """

    valid: bool = False
    offset: int = 0  # absolute window slot, 0..(FT_SIZE/2 - 1)
    target: int = 0  # slot-resolved branch target
    br_type: int = 0  # BranchTypeWidth = 3
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False
    inst_size: int = 1  # 0 = 2 bytes (16-bit), 1 = 4 bytes (32-bit)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "offset": self.offset & 0xF,
            "target": _u64(self.target),
            "br_type": self.br_type & 0x7,
            "is_call": bool(self.is_call),
            "is_return": bool(self.is_return),
            "is_indirect": bool(self.is_indirect),
            "is_uncond": bool(self.is_uncond),
            "inst_size": _u1(self.inst_size),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBWindowRecord":
        return cls(
            valid=d.get("valid", False),
            offset=d.get("offset", 0),
            target=d.get("target", 0),
            br_type=d.get("br_type", 0),
            is_call=d.get("is_call", False),
            is_return=d.get("is_return", False),
            is_indirect=d.get("is_indirect", False),
            is_uncond=d.get("is_uncond", False),
            inst_size=d.get("inst_size", 1),
        )


@dataclass
class BTBWindowReq:
    """Spec §1.2: `req.start_pc`, `req.tid` — the aligned window of start_pc."""

    start_pc: int = 0
    tid: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"start_pc": _u64(self.start_pc), "tid": self.tid}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBWindowReq":
        return cls(start_pc=d.get("start_pc", 0), tid=d.get("tid", 0))


@dataclass
class BTBWindowResp:
    """Spec §1.2: `{window_base, records[16], count}` — raw, unfiltered."""

    window_base: int = 0
    records: List[BTBWindowRecord] = field(default_factory=list)
    count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "window_base": _u64(self.window_base),
            "records": [r.to_dict() for r in self.records],
            "count": self.count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBWindowResp":
        return cls(
            window_base=d.get("window_base", 0),
            records=[
                BTBWindowRecord.from_dict(r) for r in d.get("records", [])
            ],
            count=d.get("count", 0),
        )


@dataclass
class BTBUpdateReqV2:
    """Spec §1.6.1 `btb_update_req` per-branch install.

    `{pc, target, tid, br_type, is_call, is_return, is_indirect, is_uncond,
    inst_size}` — ≤8/cycle pending, coalesced per window.  `valid` is the
    request-valid flag, as on every other req bundle in this model.
    """

    valid: bool = False
    pc: int = 0
    target: int = 0
    tid: int = 0
    br_type: int = 0  # BranchTypeWidth = 3
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False
    inst_size: int = 1  # 0 = 2B, 1 = 4B

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "pc": _u64(self.pc),
            "target": _u64(self.target),
            "tid": self.tid,
            "br_type": self.br_type & 0x7,
            "is_call": bool(self.is_call),
            "is_return": bool(self.is_return),
            "is_indirect": bool(self.is_indirect),
            "is_uncond": bool(self.is_uncond),
            "inst_size": _u1(self.inst_size),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBUpdateReqV2":
        return cls(
            valid=d.get("valid", False),
            pc=d.get("pc", 0),
            target=d.get("target", 0),
            tid=d.get("tid", 0),
            br_type=d.get("br_type", 0),
            is_call=d.get("is_call", False),
            is_return=d.get("is_return", False),
            is_indirect=d.get("is_indirect", False),
            is_uncond=d.get("is_uncond", False),
            inst_size=d.get("inst_size", 1),
        )


@dataclass
class BTBFlushReq:
    """Spec §1.6.1 `btb_flush` — invalidate-all (reset/SMC path, as v1)."""

    valid: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"valid": bool(self.valid)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBFlushReq":
        return cls(valid=d.get("valid", False))

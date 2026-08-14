"""LSQ ↔ D-Cache interface dataclasses.

ADR 0022: Tag encoding [is_sq:1][is_frag1:1][idx:N] is an internal wire-level
concern of the parent router.  Dataclasses carry decomposed fields (idx,
is_frag1) — callers do not construct bit-field tags directly.

Load and store requests use separate CallerIfcCL ports.
Load and store responses use separate CalleeIfcCL ports on the parent,
eliminating the is_sq discriminator from the dataclass fields.
"""

from dataclasses import (
    dataclass,
    field,
)
from enum import Enum
from typing import (
    Any,
    Dict,
)

from .types import _u64


class CboType(Enum):
    """Cache maintenance operation type carried on a store request (ADR 0018).

    Plan-set DECISION 2 (2026-08-13) renumbered ADR 0018's CLEAN/FLUSH/ZERO
    numbering and added INVAL.  Only ZERO causes a memory write in the TB
    cache emulation; INVAL/CLEAN/FLUSH are cache-hint no-ops.  0 = NONE for
    regular stores.
    """

    NONE = 0  # regular store (not a cache maintenance op)
    INVAL = 1  # cbo.inval  (funct12 0x0)
    CLEAN = 2  # cbo.clean  (funct12 0x1)
    FLUSH = 3  # cbo.flush  (funct12 0x2)
    ZERO = 4  # cbo.zero   (funct12 0x4)


# ── Load request: LQCoreCL → D-Cache ──────────────────────────────────────


@dataclass
class LoadToDCacheReq:
    """LQ → D-Cache PA load request (dcache_load_pa_req).

    seqnum is NOT carried — the D-Cache does not echo it in the response;
    response matching uses idx/is_frag1 only.
    """

    phys_addr: int = 0
    size: int = 4
    idx: int = 0  # LQ entry index
    is_frag1: bool = False  # True for second fragment of a split load

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phys_addr": _u64(self.phys_addr),
            "size": self.size,
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LoadToDCacheReq":
        return cls(
            phys_addr=d.get("phys_addr", 0),
            size=d.get("size", 4),
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
        )


# ── Store request: SQStoreCL → D-Cache ────────────────────────────────────


@dataclass
class StoreToDCacheReq:
    """SQ → D-Cache PA store request (dcache_store_pa_req)."""

    phys_addr: int = 0
    size: int = 4
    data: int = 0
    cbo_type: int = (
        0  # CboType enum value (0=NONE, 1=INVAL, 2=CLEAN, 3=FLUSH, 4=ZERO)
    )
    idx: int = 0  # SQ entry index
    is_frag1: bool = False  # True for second fragment of a split store

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phys_addr": _u64(self.phys_addr),
            "size": self.size,
            "data": _u64(self.data),
            "cbo_type": self.cbo_type,
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "StoreToDCacheReq":
        return cls(
            phys_addr=d.get("phys_addr", 0),
            size=d.get("size", 4),
            data=d.get("data", 0),
            cbo_type=d.get("cbo_type", 0),
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
        )


# ── D-Cache → LSQ responses (separate load / store ports) ─────────────────


@dataclass
class LoadDCacheResp:
    """D-Cache → LQ load-data response (dcache_load_resp on LSQParentCL)."""

    idx: int = 0
    is_frag1: bool = False
    data: int = 0
    fault: int = 0  # 0 = no fault; non-zero = fault code

    def to_dict(self) -> Dict[str, Any]:
        return {
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "data": _u64(self.data),
            "fault": self.fault,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LoadDCacheResp":
        return cls(
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            data=d.get("data", 0),
            fault=d.get("fault", 0),
        )


@dataclass
class StoreDCacheResp:
    """D-Cache → SQ store-completion response (dcache_store_resp on LSQParentCL).

    fault is carried for forward-compatibility — stores can fault at the
    cache level (e.g. access fault after DTLB passed).  The SQ currently
    ignores it (ADR 0023) but the interface reserves the field.
    """

    idx: int = 0
    is_frag1: bool = False
    fault: int = 0  # 0 = no fault; non-zero = fault code

    def to_dict(self) -> Dict[str, Any]:
        return {
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "fault": self.fault,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "StoreDCacheResp":
        return cls(
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            fault=d.get("fault", 0),
        )


# ── VIPT speculative L1 D-Cache probe interfaces ──────────────────────────


@dataclass
class VAProbeReq:
    """LSQ → L1 D-Cache VA-indexed probe request (dcache_va_probe_req)."""

    tag: int = 0
    vaddr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"tag": self.tag, "vaddr": _u64(self.vaddr)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "VAProbeReq":
        return cls(
            tag=d.get("tag", 0),
            vaddr=d.get("vaddr", 0),
        )


@dataclass
class VAProbePA:
    """LSQ → L1 D-Cache PA for tag comparison (dcache_va_probe_pa)."""

    tag: int = 0
    paddr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"tag": self.tag, "paddr": _u64(self.paddr)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "VAProbePA":
        return cls(
            tag=d.get("tag", 0),
            paddr=d.get("paddr", 0),
        )


@dataclass
class VAProbeResp:
    """L1 D-Cache → LSQ VA probe response (dcache_va_probe_resp)."""

    tag: int = 0
    hit: bool = False
    data: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "hit": bool(self.hit),
            "data": _u64(self.data),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "VAProbeResp":
        return cls(
            tag=d.get("tag", 0),
            hit=d.get("hit", False),
            data=d.get("data", 0),
        )

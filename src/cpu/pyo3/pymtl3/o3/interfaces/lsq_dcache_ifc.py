"""LSQ ↔ D-Cache interface dataclasses.

Shape authority: LSQv2_Block_Spec.md §3.1 (the W0-pinned frozen census),
adopted into code by ADR 0044.  Field lists and names follow §3.1 exactly
(including the `paddr` (load req) vs `phys_addr` (store req) asymmetry).

ADR 0022: Tag encoding [is_sq:1][is_frag1:1][idx:N] is an internal wire-level
concern of the parent router.  Dataclasses carry decomposed fields (idx,
is_frag1) — callers do not construct bit-field tags directly.

Load and store requests use separate CallerIfcCL ports.
Load and store responses use separate CalleeIfcCL ports on the parent,
eliminating the is_sq discriminator from the dataclass fields.

ADR 0044 field notes:
  - `memory_type` (MemoryType): NC/IO are never cached (one access-sized
    memory request at PL2; never in L1D).  On probes the PA leg's value is
    the meaningful one (VA leg don't-care — §3.1 B5).
  - `cflow_hint` (load req/resp): per-cflow attribution id, `:= lrq_idx`
    (ADR §20 G-41); echoed on LoadDCacheResp.  v1 tie-off: = idx.
  - `data` on load REQUESTS is unpopulated (F4-20: a read carries no write
    data); the D-Cache populates `data` on LoadDCacheResp.
  - `bank_map` (List[int]): per-beat-byte bank-address key set —
    `bank_map[i]` is the byte offset within the 64 B line of beat byte i.
    Empty list = scalar degenerate (contiguous) case: byte i sits at
    phys_addr + i.  v1 tie-off: always empty (scalar traffic).
"""

from dataclasses import (
    dataclass,
    field,
)
from enum import Enum
from typing import (
    Any,
    Dict,
    List,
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


class MemoryType(Enum):
    """Access cacheability carried on load/store requests and probes (ADR 0044).

    CACHEABLE: normal caching path (L1D allocate-on-refill, PL2 caches).
    NC: non-cacheable memory — one access-sized memory-port request at PL2,
        no allocate/merge/refill; never enters L1D.
    IO: device/IO — same uncached treatment as NC at the cache level; the
        one-shot ROB-head hold is enforced LSQ-side (LSQv2 §20 G-44).
    """

    CACHEABLE = 0
    NC = 1
    IO = 2


# ── Load request: LQCoreCL → D-Cache ──────────────────────────────────────


@dataclass
class LoadToDCacheReq:
    """LQ → D-Cache PA load request (dcache_load_pa_req), §3.1 census.

    seqnum is NOT carried — the D-Cache does not echo it in the response;
    response matching uses idx/is_frag1 (ADR 0022 routing) and cflow_hint
    (per-cflow attribution, ADR §20 G-41).
    """

    paddr: int = 0
    size: int = 4
    data: int = 0  # UNPOPULATED on requests (F4-20); D-Cache fills resp data
    bank_map: List[int] = field(default_factory=list)  # [] = scalar contiguous
    idx: int = 0  # LQ entry index
    is_frag1: bool = False  # True for second fragment of a split load
    memory_type: int = 0  # MemoryType enum value (0=CACHEABLE, 1=NC, 2=IO)
    cflow_hint: int = 0  # := lrq_idx (G-41); v1 tie-off: = idx

    def to_dict(self) -> Dict[str, Any]:
        return {
            "paddr": _u64(self.paddr),
            "size": self.size,
            "data": _u64(self.data),
            "bank_map": list(self.bank_map),
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "memory_type": self.memory_type,
            "cflow_hint": self.cflow_hint,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LoadToDCacheReq":
        return cls(
            paddr=d.get("paddr", 0),
            size=d.get("size", 4),
            data=d.get("data", 0),
            bank_map=list(d.get("bank_map", [])),
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            memory_type=d.get("memory_type", 0),
            cflow_hint=d.get("cflow_hint", 0),
        )


# ── Store request: SQStoreCL → D-Cache ────────────────────────────────────


@dataclass
class StoreToDCacheReq:
    """SQ → D-Cache PA store request (dcache_store_pa_req), §3.1 census."""

    phys_addr: int = 0
    size: int = 4
    data: int = 0
    bank_map: List[int] = field(default_factory=list)  # [] = scalar contiguous
    cbo_type: int = (
        0  # CboType enum value (0=NONE, 1=INVAL, 2=CLEAN, 3=FLUSH, 4=ZERO)
    )
    idx: int = 0  # SQ entry index
    is_frag1: bool = False  # True for second fragment of a split store
    memory_type: int = 0  # MemoryType enum value (0=CACHEABLE, 1=NC, 2=IO)
    barrier: int = 0  # ORDERED marking (ADR 0045 D6); Sbuffer-owned

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phys_addr": _u64(self.phys_addr),
            "size": self.size,
            "data": _u64(self.data),
            "bank_map": list(self.bank_map),
            "cbo_type": self.cbo_type,
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "memory_type": self.memory_type,
            "barrier": self.barrier,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "StoreToDCacheReq":
        return cls(
            phys_addr=d.get("phys_addr", 0),
            size=d.get("size", 4),
            data=d.get("data", 0),
            bank_map=list(d.get("bank_map", [])),
            cbo_type=d.get("cbo_type", 0),
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            memory_type=d.get("memory_type", 0),
            barrier=d.get("barrier", 0),
        )


# ── D-Cache → LSQ responses (separate load / store ports) ─────────────────


@dataclass
class LoadDCacheResp:
    """D-Cache → LQ load-data response (dcache_load_resp on LSQParentCL), §3.1."""

    idx: int = 0
    is_frag1: bool = False
    data: int = 0
    fault: int = 0  # 0 = no fault; non-zero = fault code
    cflow_hint: int = 0  # echo of the request's cflow_hint (G-41)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "data": _u64(self.data),
            "fault": self.fault,
            "cflow_hint": self.cflow_hint,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LoadDCacheResp":
        return cls(
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            data=d.get("data", 0),
            fault=d.get("fault", 0),
            cflow_hint=d.get("cflow_hint", 0),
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
    """LSQ → L1 D-Cache VA-indexed probe request (dcache_va_probe_req), §3.1.

    memory_type on the VA leg is don't-care (B5): the type reaches the probe
    on the PA leg only.  Carried for census-shape parity.
    """

    tag: int = 0
    vaddr: int = 0
    memory_type: int = 0  # don't-care on the VA leg (B5)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "vaddr": _u64(self.vaddr),
            "memory_type": self.memory_type,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "VAProbeReq":
        return cls(
            tag=d.get("tag", 0),
            vaddr=d.get("vaddr", 0),
            memory_type=d.get("memory_type", 0),
        )


@dataclass
class VAProbePA:
    """LSQ → L1 D-Cache PA for tag comparison (dcache_va_probe_pa), §3.1.

    memory_type on the PA leg is the meaningful one (B5).
    """

    tag: int = 0
    paddr: int = 0
    memory_type: int = 0  # MemoryType enum value; meaningful on the PA leg

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "paddr": _u64(self.paddr),
            "memory_type": self.memory_type,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "VAProbePA":
        return cls(
            tag=d.get("tag", 0),
            paddr=d.get("paddr", 0),
            memory_type=d.get("memory_type", 0),
        )


@dataclass
class VAProbeCancel:
    """LSQ → L1 D-Cache probe cancellation (dcache_va_probe_cancel).

    ADR 0059 cancel leg: the producer (DTLBProbe) cancels a parked probe
    whose translation will never land as a live PA (translation fault
    result, or DTLB-miss recovery).  The L1D frees the probe-track entry
    for `tag` and synthesizes the §3.3 abort response (`VAProbeResp(tag,
    hit=False, data=0)`) — exactly one response per accepted probe is
    preserved.  Exactly one completion per accepted `VAProbeReq`: either
    `VAProbePA` (live) or `VAProbeCancel` (cancelled), never both.
    """

    tag: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "VAProbeCancel":
        return cls(
            tag=d.get("tag", 0),
        )


@dataclass
class VAProbeResp:
    """L1 D-Cache → LSQ VA probe response (dcache_va_probe_resp), §3.1."""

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

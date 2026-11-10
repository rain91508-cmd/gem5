"""L1D ↔ PL2 interface dataclasses.

Shape authority: L1DCache_Block_Spec.md §1.8–1.12 and PL2_Block_Spec.md
§1.1–1.5 — the shared contract, normative for both blocks.  ADR 0044
(0044-adopt-lsqv2-31-dcache-request-census.md): `cflow_hint := lrq_idx`
(per-cflow attribution id, LSQv2 ADR §20 G-41), echoed by PL2's MSHR
waiter records so L1D keeps no per-request tracking; `bank_map` does NOT
ride this channel (consumed at L1D; vector bank-conflict-split beats are
the L1D follow-up).  `memory_type` / `cbo_type` carry the frozen
MemoryType / CboType enum values of lsq_dcache_ifc.py (int fields, no
new enum numbering).
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)

from .types import _u64, _uLine


# ── Load access: L1D → PL2 (misses + NC/IO; L1 hits are never forwarded) ──


@dataclass
class L1DPL2LoadReq:
    """L1D → PL2 forwarded load access (P2/P5)."""

    phys_addr: int = 0  # AddrWidth; line-contained access address
    size: int = 4  # 1/2/4/8 bytes
    idx: int = 0  # LQ entry index (response matching, ADR 0022)
    is_frag1: bool = False  # second fragment of a split load
    memory_type: int = 0  # MemoryType (0=CACHEABLE, 1=NC, 2=IO)
    want_refill: bool = False  # True iff CACHEABLE and missed (P2/P5)
    cflow_hint: int = 0  # := lrq_idx (G-41); PL2 echoes via MSHR waiter

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phys_addr": _u64(self.phys_addr),
            "size": self.size,
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "memory_type": self.memory_type,
            "want_refill": bool(self.want_refill),
            "cflow_hint": self.cflow_hint,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "L1DPL2LoadReq":
        return cls(
            phys_addr=d.get("phys_addr", 0),
            size=d.get("size", 4),
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            memory_type=d.get("memory_type", 0),
            want_refill=d.get("want_refill", False),
            cflow_hint=d.get("cflow_hint", 0),
        )


@dataclass
class L1DPL2LoadResp:
    """PL2 → L1D load access response (spec §1.9 / §1.2)."""

    idx: int = 0
    is_frag1: bool = False
    data: int = 0  # size bytes at phys_addr mod 64, right-justified; 0 on fault
    fault: int = 0  # 0 = none; 1 = memory access fault (PL2 spec §3.9)
    cflow_hint: int = 0  # echo of the request's cflow_hint (G-41)
    # ADR 0045 span echo (gap ruling 2026-11-08, G-span; PL2 §1.2 / L1D
    # §1.9): echo of the request's phys_addr/size from the same record the
    # response is built from (MSHR waiter / hit token / NC slot — the
    # cflow_hint echo pattern).  The L1D uses the span to map the payload
    # bytes onto line bytes for its freshest-view relay overlay (L1D §3.5);
    # it keeps no per-request tracking (I3).
    phys_addr: int = 0
    size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "data": _u64(self.data),
            "fault": self.fault,
            "cflow_hint": self.cflow_hint,
            "phys_addr": _u64(self.phys_addr),
            "size": self.size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "L1DPL2LoadResp":
        return cls(
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            data=d.get("data", 0),
            fault=d.get("fault", 0),
            cflow_hint=d.get("cflow_hint", 0),
            phys_addr=d.get("phys_addr", 0),
            size=d.get("size", 0),
        )


# ── Store access: L1D → PL2 (write-through, unconditional, P1) ────────────


@dataclass
class L1DPL2StoreReq:
    """L1D → PL2 forwarded store — unconditional, hit or miss (P1); also
    store-channel cbo maintenance (ADR 0018, dual trigger of the PL2 §3.7
    reaction table).  Since ADR 0045 (PL2 §1.3) the channel carries three
    beat kinds; `line_mask != 0` marks the Sbuffer drain write (kind 1):
    `{phys_addr = line_addr, size = CacheBlkSize, line_data, line_mask}` —
    fire-and-forget (no response, no push)."""

    phys_addr: int = 0
    size: int = 4
    data: int = 0  # consumed only on scalar beats (kind 2/3)
    cbo_type: int = 0  # CboType (0=NONE, 1=INVAL, 2=CLEAN, 3=FLUSH, 4=ZERO)
    idx: int = 0  # SQ entry index
    is_frag1: bool = False
    memory_type: int = 0  # MemoryType
    # `want_refill` REMOVED (PL2 §3.5 step 4 / L1D §1.10, dead-path
    # deletion ruling 2026-11-08): store-driven pushes are gone with P3;
    # the field has no producer and no consumer on this channel.
    line_data: int = 0  # ADR 0045 (§1.3): drain-write 512-bit payload
    # (masked by line_mask); 0 on scalar beats
    line_mask: int = 0  # ADR 0045 (§1.3): byte-valid mask of line_data;
    # 0 = scalar beat, ~0 = full-line overwrite

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phys_addr": _u64(self.phys_addr),
            "size": self.size,
            "data": _u64(self.data),
            "cbo_type": self.cbo_type,
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "memory_type": self.memory_type,
            "line_data": _uLine(self.line_data),
            "line_mask": _u64(self.line_mask),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "L1DPL2StoreReq":
        return cls(
            phys_addr=d.get("phys_addr", 0),
            size=d.get("size", 4),
            data=d.get("data", 0),
            cbo_type=d.get("cbo_type", 0),
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            memory_type=d.get("memory_type", 0),
            line_data=d.get("line_data", 0),
            line_mask=d.get("line_mask", 0),
        )


@dataclass
class L1DPL2StoreResp:
    """PL2 → L1D store completion (spec §1.11 / §1.4)."""

    idx: int = 0
    is_frag1: bool = False
    fault: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "fault": self.fault,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "L1DPL2StoreResp":
        return cls(
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            fault=d.get("fault", 0),
        )


# ── Refill push: PL2 → L1D (the ONLY fill source, P2/I3) ──────────────────


@dataclass
class PL2RefillPush:
    """PL2 → L1D refill push — carries the complete post-fill/post-merge
    line (I3/P3)."""

    line_addr: int = 0  # 64B-aligned byte address: phys_addr & ~(CacheBlkSize-1)
    line_data: int = 0  # 512-bit line as Python int; byte i = bits [8i+7:8i]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "line_addr": _u64(self.line_addr),
            "line_data": _uLine(self.line_data),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PL2RefillPush":
        return cls(
            line_addr=d.get("line_addr", 0),
            line_data=d.get("line_data", 0),
        )

"""
Dataclass definitions for SimplePipelineCL PyMTL3 interfaces.

These types replace the ad-hoc dict-based message passing used between:
- SimplePipelineCL ↔ PyO3PL2CacheCL (memory requests/responses)
- SimplePipelineCL ↔ PyO3MMUCL (address translation requests/responses)
- PyO3PL2CacheCL ↔ Gem5PyO3CPUBridge (gem5 memory requests/responses)
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)


def _u64(val: int) -> int:
    return int(val) & ((1 << 64) - 1)


@dataclass
class MemRequest:
    addr: int = 0
    size: int = 4
    is_write: bool = False
    is_fetch: bool = False
    data: int = 0
    flags: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "addr": _u64(self.addr),
            "size": self.size,
            "is_write": self.is_write,
            "is_fetch": self.is_fetch,
            "data": _u64(self.data),
            "flags": self.flags,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MemRequest":
        return cls(
            addr=d.get("addr", 0),
            size=d.get("size", 4),
            is_write=d.get("is_write", False),
            is_fetch=d.get("is_fetch", False),
            data=d.get("data", 0),
            flags=d.get("flags", 0),
        )


@dataclass
class MemResponse:
    data: int = 0
    addr: int = 0
    latency: int = 0
    error: bool = False
    fault: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "data": _u64(self.data),
            "addr": _u64(self.addr),
            "latency": self.latency,
            "error": self.error,
            "fault": self.fault,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MemResponse":
        return cls(
            data=d.get("data", 0),
            addr=d.get("addr", 0),
            latency=d.get("latency", 0),
            error=d.get("error", False),
            fault=d.get("fault", ""),
        )


@dataclass
class TranslateRequest:
    addr: int = 0
    size: int = 4
    is_write: bool = False
    is_fetch: bool = False
    seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "addr": _u64(self.addr),
            "size": self.size,
            "is_write": self.is_write,
            "is_fetch": self.is_fetch,
            "seqnum": self.seqnum,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TranslateRequest":
        return cls(
            addr=d.get("addr", 0),
            size=d.get("size", 4),
            is_write=d.get("is_write", False),
            is_fetch=d.get("is_fetch", False),
            seqnum=d.get("seqnum", 0),
        )


@dataclass
class TranslateResponse:
    paddr: int = 0
    fault: bool = False
    fault_name: str = ""
    seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "paddr": _u64(self.paddr),
            "fault": self.fault,
            "fault_name": self.fault_name,
            "seqnum": self.seqnum,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TranslateResponse":
        return cls(
            paddr=d.get("paddr", 0),
            fault=d.get("fault", False),
            fault_name=d.get("fault_name", ""),
            seqnum=d.get("seqnum", 0),
        )

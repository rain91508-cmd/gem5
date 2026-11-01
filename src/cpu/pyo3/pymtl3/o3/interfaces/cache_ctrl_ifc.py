"""CacheCtrl ↔ cache-block control dataclasses.

Shape authority: L1DCache_Block_Spec.md §1.13–1.15 and
PL2_Block_Spec.md §1.8–1.9.  CacheCtrlCmd.op accepts INVAL/CLEAN/FLUSH
only (CboType numbering of lsq_dcache_ifc.py; NONE/ZERO invalid — asserted
by the blocks).  CacheCtrlAck.tag echoes CacheCtrlCmd.tag verbatim.
EvictNotify is L1D-only (fires on every line departure, I8 — PLRU
eviction and cbo-driven invalidation alike).

The CacheCtrl block itself is future work (both specs §10); these
dataclasses define the interface the cache blocks implement now, with
local reactions to each command.
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
)

from .types import _u16, _u64


@dataclass
class CacheCtrlCmd:
    """CacheCtrl → cache block maintenance command (one per cycle, buffered)."""

    op: int = 1  # 1=INVAL, 2=CLEAN, 3=FLUSH (NONE/ZERO invalid, asserted)
    line_addr: int = 0  # 64B-aligned byte address of the target line
    tag: int = 0  # opaque ack key, echoed on CacheCtrlAck (16-bit)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "op": self.op,
            "line_addr": _u64(self.line_addr),
            "tag": _u16(self.tag),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CacheCtrlCmd":
        return cls(
            op=d.get("op", 1),
            line_addr=d.get("line_addr", 0),
            tag=d.get("tag", 0),
        )


@dataclass
class CacheCtrlAck:
    """Cache block → CacheCtrl command completion (tag echo)."""

    tag: int = 0  # echo of CacheCtrlCmd.tag

    def to_dict(self) -> Dict[str, Any]:
        return {"tag": _u16(self.tag)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CacheCtrlAck":
        return cls(tag=d.get("tag", 0))


@dataclass
class EvictNotify:
    """L1D → CacheCtrl line-departure notification (I8): fires on PLRU
    eviction AND cbo INVAL/FLUSH invalidations — voluntary and involuntary
    departures are indistinguishable by design (LSQv2 RAR `release`
    semantics, LoadQueueRAR §0 E1)."""

    line_addr: int = 0  # 64B-aligned byte address of the departed line

    def to_dict(self) -> Dict[str, Any]:
        return {"line_addr": _u64(self.line_addr)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "EvictNotify":
        return cls(line_addr=d.get("line_addr", 0))

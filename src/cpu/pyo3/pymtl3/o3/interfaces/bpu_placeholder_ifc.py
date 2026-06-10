"""BPU placeholder request/response interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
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

from ..params import O3Params as P
from .types import (
    _u8,
    _u48,
    _u64,
)


@dataclass
class BPUPlaceholderReq:
    """BPU placeholder request (Section 8.4)"""

    bpu_placeholder_valid: bool = False  # placeholder request valid
    bpu_placeholder_pc: int = 0  # PC, AddrWidth=64
    bpu_placeholder_is_uncond: bool = False  # unconditional branch
    bpu_placeholder_tid: int = 0  # ThreadIdWidth=log2(MaxThreads)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_placeholder_valid": bool(self.bpu_placeholder_valid),
            "bpu_placeholder_pc": _u64(self.bpu_placeholder_pc),
            "bpu_placeholder_is_uncond": bool(self.bpu_placeholder_is_uncond),
            "bpu_placeholder_tid": self.bpu_placeholder_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPlaceholderReq":
        return cls(
            bpu_placeholder_valid=d.get("bpu_placeholder_valid", False),
            bpu_placeholder_pc=d.get("bpu_placeholder_pc", 0),
            bpu_placeholder_is_uncond=d.get(
                "bpu_placeholder_is_uncond", False
            ),
            bpu_placeholder_tid=d.get("bpu_placeholder_tid", 0),
        )


@dataclass
class BPUPlaceholderResp:
    """BPU placeholder response (Section 8.4)"""

    bpu_placeholder_resp_hist: int = 0  # history pointer, HistPtrWidth=8

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_placeholder_resp_hist": _u8(self.bpu_placeholder_resp_hist),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPlaceholderResp":
        return cls(
            bpu_placeholder_resp_hist=d.get("bpu_placeholder_resp_hist", 0),
        )

"""BPU BTB lookup request/response interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Omitted per spec: instSize field (compile-time constant 4 for RISC-V).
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
class BPUBTBLookupReq:
    """BPU BTB lookup request (Section 8.4)"""

    bpu_btb_lookup_req_valid: bool = False  # lookup request valid
    bpu_btb_lookup_pc: int = 0  # PC to look up, AddrWidth=64
    bpu_btb_lookup_tid: int = 0  # ThreadIdWidth=log2(MaxThreads)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_btb_lookup_req_valid": bool(self.bpu_btb_lookup_req_valid),
            "bpu_btb_lookup_pc": _u64(self.bpu_btb_lookup_pc),
            "bpu_btb_lookup_tid": self.bpu_btb_lookup_tid,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUBTBLookupReq":
        return cls(
            bpu_btb_lookup_req_valid=d.get("bpu_btb_lookup_req_valid", False),
            bpu_btb_lookup_pc=d.get("bpu_btb_lookup_pc", 0),
            bpu_btb_lookup_tid=d.get("bpu_btb_lookup_tid", 0),
        )


@dataclass
class BPUBTBLookupResp:
    """BPU BTB lookup response (Section 8.4)"""

    bpu_btb_lookup_resp_valid: bool = False  # lookup response valid
    bpu_btb_lookup_inst_type: int = 0  # branch type, BranchTypeWidth=3
    bpu_btb_lookup_is_call: bool = False  # instruction is a call
    bpu_btb_lookup_is_return: bool = False  # instruction is a return
    bpu_btb_lookup_inst_size: int = 4  # instruction size, default 4 for RISC-V
    bpu_btb_lookup_is_uncond: bool = False  # instruction is unconditional

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_btb_lookup_resp_valid": bool(self.bpu_btb_lookup_resp_valid),
            "bpu_btb_lookup_inst_type": self.bpu_btb_lookup_inst_type & 0x7,
            "bpu_btb_lookup_is_call": bool(self.bpu_btb_lookup_is_call),
            "bpu_btb_lookup_is_return": bool(self.bpu_btb_lookup_is_return),
            "bpu_btb_lookup_inst_size": self.bpu_btb_lookup_inst_size,
            "bpu_btb_lookup_is_uncond": bool(self.bpu_btb_lookup_is_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUBTBLookupResp":
        return cls(
            bpu_btb_lookup_resp_valid=d.get(
                "bpu_btb_lookup_resp_valid", False
            ),
            bpu_btb_lookup_inst_type=d.get("bpu_btb_lookup_inst_type", 0),
            bpu_btb_lookup_is_call=d.get("bpu_btb_lookup_is_call", False),
            bpu_btb_lookup_is_return=d.get("bpu_btb_lookup_is_return", False),
            bpu_btb_lookup_inst_size=d.get("bpu_btb_lookup_inst_size", 4),
            bpu_btb_lookup_is_uncond=d.get("bpu_btb_lookup_is_uncond", False),
        )

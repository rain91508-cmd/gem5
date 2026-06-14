"""BPU predict request/response interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Omitted per spec: bpu_predict_is_branch, bpu_predict_resp_branch_type,
bpu_predict_seqnum (bb_idx is the universal index for BPU-internal
tracking; bb_idx in BPUUpdateReq is the commit walk boundary).
bb_idx is allocated internally by BPU during predict() and returned in the response.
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
    _u64,
)


@dataclass
class BPUPredictReq:
    """BPU predict request (Section 8.4)"""

    bpu_predict_req_valid: bool = False  # request valid
    bpu_predict_pc: int = 0  # PC to predict, AddrWidth=64
    bpu_predict_tid: int = 0  # ThreadIdWidth=log2(MaxThreads)
    bpu_predict_req_branch_type: int = 0  # Branch type hint from BTB hit, BranchTypeWidth=3

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_predict_req_valid": bool(self.bpu_predict_req_valid),
            "bpu_predict_pc": _u64(self.bpu_predict_pc),
            "bpu_predict_tid": self.bpu_predict_tid,
            "bpu_predict_req_branch_type": self.bpu_predict_req_branch_type & 0x7,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPredictReq":
        return cls(
            bpu_predict_req_valid=d.get("bpu_predict_req_valid", False),
            bpu_predict_pc=d.get("bpu_predict_pc", 0),
            bpu_predict_tid=d.get("bpu_predict_tid", 0),
            bpu_predict_req_branch_type=d.get("bpu_predict_req_branch_type", 0),
        )


@dataclass
class BPUPredictResp:
    """BPU predict response (Section 8.4)"""

    bpu_predict_resp_valid: bool = False  # response valid
    bpu_predict_taken: bool = False  # predicted direction
    bpu_predict_target: int = 0  # predicted target, AddrWidth=64
    bpu_predict_bb_idx: int = 0  # basic block index, BasicBlockIdxWidth=8
    bpu_hist_full: bool = False  # history buffer is full
    bpu_predict_req_ready: bool = True  # BPU ready for next request

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_predict_resp_valid": bool(self.bpu_predict_resp_valid),
            "bpu_predict_taken": bool(self.bpu_predict_taken),
            "bpu_predict_target": _u64(self.bpu_predict_target),
            "bpu_predict_bb_idx": _u8(self.bpu_predict_bb_idx),
            "bpu_hist_full": bool(self.bpu_hist_full),
            "bpu_predict_req_ready": bool(self.bpu_predict_req_ready),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPredictResp":
        return cls(
            bpu_predict_resp_valid=d.get("bpu_predict_resp_valid", False),
            bpu_predict_taken=d.get("bpu_predict_taken", False),
            bpu_predict_target=d.get("bpu_predict_target", 0),
            bpu_predict_bb_idx=d.get("bpu_predict_bb_idx", 0),
            bpu_hist_full=d.get("bpu_hist_full", False),
            bpu_predict_req_ready=d.get("bpu_predict_req_ready", True),
        )

"""BPU_v2 predict_ft interface — BPredUnit_CL_v2_Block_Spec.md §1.1.

FROZEN at Layer 0 (plan §3/L0.3).  Field sets are exactly the spec's §1.1
request/response tables.  Do not add, rename or widen a field here.

`predict_ft` is called by BAC once per FT (including `count=0`); `rdy()` is
always True and backpressure is carried by `hist_full` on the response.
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

from .bpu_btb_ifc_v2 import BTBWindowRecord
from .types import (
    _u8,
    _u64,
)


@dataclass
class BPUPredictFTReq:
    """Spec §1.1 `BPUPredictFTReq`.

    `records[]` is the BAC-filtered (>= start_pc), capped slice in FT-relative
    order 0..count-1; each record's `offset` is the ABSOLUTE window slot.
    """

    valid: bool = False
    tid: int = 0
    start_pc: int = 0  # FT start (may be unaligned)
    window_base: int = 0  # align_down(start_pc, FT_SIZE)
    count: int = 0  # members 0..cap; count=0 = branch-less FT
    records: List[BTBWindowRecord] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "tid": self.tid,
            "start_pc": _u64(self.start_pc),
            "window_base": _u64(self.window_base),
            "count": self.count,
            "records": [r.to_dict() for r in self.records],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPredictFTReq":
        return cls(
            valid=d.get("valid", False),
            tid=d.get("tid", 0),
            start_pc=d.get("start_pc", 0),
            window_base=d.get("window_base", 0),
            count=d.get("count", 0),
            records=[
                BTBWindowRecord.from_dict(r) for r in d.get("records", [])
            ],
        )


@dataclass
class BPUPredictFTResp:
    """Spec §1.1 `BPUPredictFTResp`.

    `hist_full=1` with `valid=0` is a side-effect-free reject (true
    backpressure): nothing allocated, no lookup, no push, no BTB/RAS touch.
    `terminal_idx = -1` means no taken record; `pred_target = 0` then (A-3).
    """

    valid: bool = False
    hist_full: bool = False
    bb_idx: int = 0  # current BB row idx (post entry-allocation)
    taken_mask: int = 0  # per-record direction, 16 bits
    terminal_idx: int = -1  # first taken record index; -1 = none
    pred_target: int = 0  # terminal target; 0 when terminal_idx = -1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "hist_full": bool(self.hist_full),
            "bb_idx": _u8(self.bb_idx),
            "taken_mask": self.taken_mask & 0xFFFF,
            "terminal_idx": self.terminal_idx,
            "pred_target": _u64(self.pred_target),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPredictFTResp":
        return cls(
            valid=d.get("valid", False),
            hist_full=d.get("hist_full", False),
            bb_idx=d.get("bb_idx", 0),
            taken_mask=d.get("taken_mask", 0),
            terminal_idx=d.get("terminal_idx", -1),
            pred_target=d.get("pred_target", 0),
        )

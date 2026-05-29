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
    FaultInfo,
    PhysRegId,
    RegId,
    _u48,
    _u64,
)


@dataclass
class BACToBPUReq:
    """BAC → BPredUnit request (Section 3.3.21)"""

    bpu_predict_req_valid: bool = False
    bpu_predict_pc: int = 0
    bpu_predict_tid: int = 0
    bpu_squash_valid: bool = False
    bpu_squash_tid: int = 0
    bpu_squash_seqnum: int = 0
    bpu_squash_pc: int = 0
    bpu_update_valid: bool = False
    bpu_update_tid: int = 0
    bpu_update_pc: int = 0
    bpu_update_taken: bool = False
    bpu_update_target: int = 0
    bpu_update_is_uncond: bool = False
    bpu_btb_lookup_req_valid: bool = False
    bpu_btb_lookup_pc: int = 0
    bpu_squash_history_valid: bool = False
    bpu_squash_history_anchor: int = 0
    bpu_placeholder_valid: bool = False
    bpu_placeholder_pc: int = 0
    bpu_placeholder_is_uncond: bool = False
    bpu_insert_history_valid: bool = False
    bpu_insert_history_ptr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_predict_req_valid": bool(self.bpu_predict_req_valid),
            "bpu_predict_pc": _u64(self.bpu_predict_pc),
            "bpu_predict_tid": self.bpu_predict_tid,
            "bpu_squash_valid": bool(self.bpu_squash_valid),
            "bpu_squash_tid": self.bpu_squash_tid,
            "bpu_squash_seqnum": _u48(self.bpu_squash_seqnum),
            "bpu_squash_pc": _u64(self.bpu_squash_pc),
            "bpu_update_valid": bool(self.bpu_update_valid),
            "bpu_update_tid": self.bpu_update_tid,
            "bpu_update_pc": _u64(self.bpu_update_pc),
            "bpu_update_taken": bool(self.bpu_update_taken),
            "bpu_update_target": _u64(self.bpu_update_target),
            "bpu_update_is_uncond": bool(self.bpu_update_is_uncond),
            "bpu_btb_lookup_req_valid": bool(self.bpu_btb_lookup_req_valid),
            "bpu_btb_lookup_pc": _u64(self.bpu_btb_lookup_pc),
            "bpu_squash_history_valid": bool(self.bpu_squash_history_valid),
            "bpu_squash_history_anchor": _u48(self.bpu_squash_history_anchor),
            "bpu_placeholder_valid": bool(self.bpu_placeholder_valid),
            "bpu_placeholder_pc": _u64(self.bpu_placeholder_pc),
            "bpu_placeholder_is_uncond": bool(self.bpu_placeholder_is_uncond),
            "bpu_insert_history_valid": bool(self.bpu_insert_history_valid),
            "bpu_insert_history_ptr": self.bpu_insert_history_ptr,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BACToBPUReq":
        return cls(
            bpu_predict_req_valid=d.get("bpu_predict_req_valid", False),
            bpu_predict_pc=d.get("bpu_predict_pc", 0),
            bpu_predict_tid=d.get("bpu_predict_tid", 0),
            bpu_squash_valid=d.get("bpu_squash_valid", False),
            bpu_squash_tid=d.get("bpu_squash_tid", 0),
            bpu_squash_seqnum=d.get("bpu_squash_seqnum", 0),
            bpu_squash_pc=d.get("bpu_squash_pc", 0),
            bpu_update_valid=d.get("bpu_update_valid", False),
            bpu_update_tid=d.get("bpu_update_tid", 0),
            bpu_update_pc=d.get("bpu_update_pc", 0),
            bpu_update_taken=d.get("bpu_update_taken", False),
            bpu_update_target=d.get("bpu_update_target", 0),
            bpu_update_is_uncond=d.get("bpu_update_is_uncond", False),
            bpu_btb_lookup_req_valid=d.get("bpu_btb_lookup_req_valid", False),
            bpu_btb_lookup_pc=d.get("bpu_btb_lookup_pc", 0),
            bpu_squash_history_valid=d.get("bpu_squash_history_valid", False),
            bpu_squash_history_anchor=d.get("bpu_squash_history_anchor", 0),
            bpu_placeholder_valid=d.get("bpu_placeholder_valid", False),
            bpu_placeholder_pc=d.get("bpu_placeholder_pc", 0),
            bpu_placeholder_is_uncond=d.get(
                "bpu_placeholder_is_uncond", False
            ),
            bpu_insert_history_valid=d.get("bpu_insert_history_valid", False),
            bpu_insert_history_ptr=d.get("bpu_insert_history_ptr", 0),
        )


@dataclass
class BPUToBACResp:
    """BPredUnit → BAC response (Section 3.3.21)"""

    bpu_predict_resp_valid: bool = False
    bpu_predict_taken: bool = False
    bpu_predict_target: int = 0
    bpu_predict_is_branch: bool = False
    bpu_predict_branch_type: int = 0
    bpu_predict_hist: int = 0
    bpu_btb_lookup_resp_valid: bool = False
    bpu_btb_lookup_inst_type: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_predict_resp_valid": bool(self.bpu_predict_resp_valid),
            "bpu_predict_taken": bool(self.bpu_predict_taken),
            "bpu_predict_target": _u64(self.bpu_predict_target),
            "bpu_predict_is_branch": bool(self.bpu_predict_is_branch),
            "bpu_predict_branch_type": self.bpu_predict_branch_type,
            "bpu_predict_hist": _u64(self.bpu_predict_hist),
            "bpu_btb_lookup_resp_valid": bool(self.bpu_btb_lookup_resp_valid),
            "bpu_btb_lookup_inst_type": self.bpu_btb_lookup_inst_type,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUToBACResp":
        return cls(
            bpu_predict_resp_valid=d.get("bpu_predict_resp_valid", False),
            bpu_predict_taken=d.get("bpu_predict_taken", False),
            bpu_predict_target=d.get("bpu_predict_target", 0),
            bpu_predict_is_branch=d.get("bpu_predict_is_branch", False),
            bpu_predict_branch_type=d.get("bpu_predict_branch_type", 0),
            bpu_predict_hist=d.get("bpu_predict_hist", 0),
            bpu_btb_lookup_resp_valid=d.get(
                "bpu_btb_lookup_resp_valid", False
            ),
            bpu_btb_lookup_inst_type=d.get("bpu_btb_lookup_inst_type", 0),
        )

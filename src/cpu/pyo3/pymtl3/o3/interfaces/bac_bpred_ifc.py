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
    _u8,
    _u48,
    _u64,
)


@dataclass
class BACToBPUReq:
    """BAC → BPredUnit request (Section 3.3.21, Section 8.4 simplifications).

    Per Section 8.4 (RISC-V decoupled mode), the following signals are OMITTED:
      - bpu_predict_req_branch_type (not needed when requiresBTBHit=true)
      - bpu_squash_from_commit (statistics-only, no functional effect)

    The remaining fields are grouped by operation:
      Predict: bpu_predict_req_valid, bpu_predict_pc, bpu_predict_tid, bpu_predict_seqnum
      Squash:  bpu_squash_valid, bpu_squash_tid, bpu_squash_seqnum, bpu_squash_type,
               bpu_squash_target, bpu_squash_taken
      Update:  bpu_update_valid, bpu_update_tid, bpu_update_done_seqnum
      BTB:     bpu_btb_lookup_req_valid, bpu_btb_lookup_pc
      Placeholder: bpu_placeholder_valid, bpu_placeholder_pc, bpu_placeholder_is_uncond
      Insert:  bpu_insert_history_valid, bpu_insert_history_ptr
    """

    # --- Predict (Spec Section 3.1.1) ---
    bpu_predict_req_valid: bool = False  # predict request valid
    bpu_predict_pc: int = 0  # PC to predict, AddrWidth=64
    bpu_predict_tid: int = 0  # thread ID
    bpu_predict_seqnum: int = 0  # sequence number, SeqNumWidth=48

    # --- Squash (Spec Section 2.5) ---
    bpu_squash_valid: bool = False  # squash valid
    bpu_squash_tid: int = 0  # thread ID
    bpu_squash_seqnum: int = 0  # squashed sequence number, SeqNumWidth=48
    bpu_squash_type: int = 0  # 0=simple, 1=corrective
    bpu_squash_target: int = (
        0  # corrective target (valid when type=1), AddrWidth=64
    )
    bpu_squash_taken: bool = False  # corrective taken (valid when type=1)

    # --- Update / Commit (Spec Section 2.4) ---
    bpu_update_valid: bool = False  # update (commit) valid
    bpu_update_tid: int = 0  # thread ID
    bpu_update_done_seqnum: int = 0  # commit up to this seqnum, SeqNumWidth=48

    # --- BTB Lookup (Spec Section 3.2) ---
    bpu_btb_lookup_req_valid: bool = False  # BTB lookup request valid
    bpu_btb_lookup_pc: int = 0  # PC to look up, AddrWidth=64

    # --- Placeholder (Spec Section 2.8) ---
    bpu_placeholder_valid: bool = False  # placeholder request valid
    bpu_placeholder_pc: int = 0  # PC, AddrWidth=64
    bpu_placeholder_is_uncond: bool = False  # is unconditional branch

    # --- Insert History (Spec Section 2.9) ---
    bpu_insert_history_valid: bool = False  # insert history valid
    bpu_insert_history_ptr: int = 0  # history pointer, HistPtrWidth=8

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_predict_req_valid": bool(self.bpu_predict_req_valid),
            "bpu_predict_pc": _u64(self.bpu_predict_pc),
            "bpu_predict_tid": self.bpu_predict_tid,
            "bpu_predict_seqnum": _u48(self.bpu_predict_seqnum),
            "bpu_squash_valid": bool(self.bpu_squash_valid),
            "bpu_squash_tid": self.bpu_squash_tid,
            "bpu_squash_seqnum": _u48(self.bpu_squash_seqnum),
            "bpu_squash_type": self.bpu_squash_type & 0x1,
            "bpu_squash_target": _u64(self.bpu_squash_target),
            "bpu_squash_taken": bool(self.bpu_squash_taken),
            "bpu_update_valid": bool(self.bpu_update_valid),
            "bpu_update_tid": self.bpu_update_tid,
            "bpu_update_done_seqnum": _u48(self.bpu_update_done_seqnum),
            "bpu_btb_lookup_req_valid": bool(self.bpu_btb_lookup_req_valid),
            "bpu_btb_lookup_pc": _u64(self.bpu_btb_lookup_pc),
            "bpu_placeholder_valid": bool(self.bpu_placeholder_valid),
            "bpu_placeholder_pc": _u64(self.bpu_placeholder_pc),
            "bpu_placeholder_is_uncond": bool(self.bpu_placeholder_is_uncond),
            "bpu_insert_history_valid": bool(self.bpu_insert_history_valid),
            "bpu_insert_history_ptr": _u8(self.bpu_insert_history_ptr),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BACToBPUReq":
        return cls(
            bpu_predict_req_valid=d.get("bpu_predict_req_valid", False),
            bpu_predict_pc=d.get("bpu_predict_pc", 0),
            bpu_predict_tid=d.get("bpu_predict_tid", 0),
            bpu_predict_seqnum=d.get("bpu_predict_seqnum", 0),
            bpu_squash_valid=d.get("bpu_squash_valid", False),
            bpu_squash_tid=d.get("bpu_squash_tid", 0),
            bpu_squash_seqnum=d.get("bpu_squash_seqnum", 0),
            bpu_squash_type=d.get("bpu_squash_type", 0),
            bpu_squash_target=d.get("bpu_squash_target", 0),
            bpu_squash_taken=d.get("bpu_squash_taken", False),
            bpu_update_valid=d.get("bpu_update_valid", False),
            bpu_update_tid=d.get("bpu_update_tid", 0),
            bpu_update_done_seqnum=d.get("bpu_update_done_seqnum", 0),
            bpu_btb_lookup_req_valid=d.get("bpu_btb_lookup_req_valid", False),
            bpu_btb_lookup_pc=d.get("bpu_btb_lookup_pc", 0),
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
    """BPredUnit → BAC response (Section 3.3.21, Section 8.4 simplifications).

    Per Section 8.4 (RISC-V decoupled mode), the following signals are OMITTED:
      - bpu_predict_is_branch (redundant in decoupled mode)
      - bpu_predict_resp_branch_type (redundant in decoupled mode)
    """

    # --- Predict response (Spec Section 3.1.2) ---
    bpu_predict_resp_valid: bool = False  # predict response valid
    bpu_predict_taken: bool = False  # predicted direction
    bpu_predict_target: int = 0  # predicted target, AddrWidth=64
    bpu_predict_hist_ptr: int = 0  # history pointer, HistPtrWidth=8
    bpu_hist_full: bool = False  # history buffer is full
    bpu_predict_req_ready: bool = True  # BPU ready for next request

    # --- BTB lookup response (Spec Section 3.2) ---
    bpu_btb_lookup_resp_valid: bool = False  # BTB lookup hit
    bpu_btb_lookup_inst_type: int = 0  # branch type, BranchTypeWidth=3
    bpu_btb_lookup_is_call: bool = False  # is call instruction
    bpu_btb_lookup_is_return: bool = False  # is return instruction

    # --- Placeholder response (Spec Section 2.8) ---
    bpu_placeholder_resp_hist: int = 0  # placeholder history index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_predict_resp_valid": bool(self.bpu_predict_resp_valid),
            "bpu_predict_taken": bool(self.bpu_predict_taken),
            "bpu_predict_target": _u64(self.bpu_predict_target),
            "bpu_predict_hist_ptr": _u8(self.bpu_predict_hist_ptr),
            "bpu_hist_full": bool(self.bpu_hist_full),
            "bpu_predict_req_ready": bool(self.bpu_predict_req_ready),
            "bpu_btb_lookup_resp_valid": bool(self.bpu_btb_lookup_resp_valid),
            "bpu_btb_lookup_inst_type": self.bpu_btb_lookup_inst_type & 0x7,
            "bpu_btb_lookup_is_call": bool(self.bpu_btb_lookup_is_call),
            "bpu_btb_lookup_is_return": bool(self.bpu_btb_lookup_is_return),
            "bpu_placeholder_resp_hist": _u8(self.bpu_placeholder_resp_hist),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUToBACResp":
        return cls(
            bpu_predict_resp_valid=d.get("bpu_predict_resp_valid", False),
            bpu_predict_taken=d.get("bpu_predict_taken", False),
            bpu_predict_target=d.get("bpu_predict_target", 0),
            bpu_predict_hist_ptr=d.get("bpu_predict_hist_ptr", 0),
            bpu_hist_full=d.get("bpu_hist_full", False),
            bpu_predict_req_ready=d.get("bpu_predict_req_ready", True),
            bpu_btb_lookup_resp_valid=d.get(
                "bpu_btb_lookup_resp_valid", False
            ),
            bpu_btb_lookup_inst_type=d.get("bpu_btb_lookup_inst_type", 0),
            bpu_btb_lookup_is_call=d.get("bpu_btb_lookup_is_call", False),
            bpu_btb_lookup_is_return=d.get("bpu_btb_lookup_is_return", False),
            bpu_placeholder_resp_hist=d.get("bpu_placeholder_resp_hist", 0),
        )

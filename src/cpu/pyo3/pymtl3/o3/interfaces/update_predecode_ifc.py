"""updatePreDecode interface (BAC Block Spec Section 2.5).

Defines the request/response messages for the BAC updatePreDecode method.
"""

from dataclasses import dataclass


@dataclass
class UpdatePreDecodeReq:
    """Request to reconcile a pre-decoded branch with BPU prediction in FTQ."""

    updatepd_req_valid: bool = False
    updatepd_tid: int = 0
    updatepd_bb_idx: int = 0
    updatepd_inst_pc: int = 0
    updatepd_branch_type: int = 0
    updatepd_is_call: bool = False
    updatepd_is_return: bool = False
    updatepd_is_uncond: bool = False
    updatepd_is_microop: bool = False
    updatepd_is_last_microop: bool = False
    updatepd_inst_size: int = 4


@dataclass
class UpdatePreDecodeResp:
    """Response from updatePreDecode with prediction reconciliation result."""

    updatepd_taken: bool = False
    updatepd_target: int = 0
    updatepd_ft_locked: bool = False
    updatepd_hist_assigned: bool = False

"""updatePC interface (BAC Block Spec Section 3.7).

Defines the request/response messages for the BAC updatePC method.
"""

from dataclasses import dataclass


@dataclass
class UpdatePCReq:
    """Request to update the BAC program counter for an instruction."""

    updatepc_req_valid: bool = False
    updatepc_tid: int = 0
    updatepc_fetch_pc: int = 0
    updatepc_inst_is_control: bool = False
    updatepc_inst_bb_idx: int = 0
    updatepc_inst_pc: int = 0
    updatepc_inst_branch_type: int = 0
    updatepc_is_call: bool = False
    updatepc_is_return: bool = False
    updatepc_is_uncond: bool = False
    updatepc_inst_is_microop: bool = False
    updatepc_inst_is_last_microop: bool = False
    updatepc_inst_size: int = 4
    updatepc_ft_ptr: int = 0


@dataclass
class UpdatePCResp:
    """Response from updatePC with next PC and prediction information."""

    updatepc_pred_taken: bool = False
    updatepc_next_pc: int = 0
    updatepc_pred_target: int = 0
    updatepc_ft_consumed: bool = False

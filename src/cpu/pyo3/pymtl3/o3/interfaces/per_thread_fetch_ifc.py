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
from .fetch_decode_ifc import DynInstFetchDecode
from .types import (
    _u8,
    _u16,
    _u48,
    _u64,
)


@dataclass
class PerThreadFetchTickReq:
    """Request from FetchCL to PerThreadFetchCL for a per-thread tick.

    Fetch Block Spec Section 8.8.
    """

    pt_fetch_status: int = 0
    pt_pc: int = 0
    pt_fetch_offset: int = 0
    pt_fetch_buffer_valid: bool = False
    pt_fetch_buffer_pc: int = 0
    pt_cache_blocked: bool = False
    pt_mem_req_id: int = 0
    pt_delayed_commit: bool = False
    pt_interrupt_pending: bool = False
    pt_stalls_decode: bool = False
    pt_stalls_drain: bool = False
    pt_fault_pending_valid: bool = False
    pt_fault_pending_data: int = 0
    pt_resteering: bool = False
    pt_cache_line_valid: bool = False
    pt_cache_line_pc: int = 0
    pt_predicted_branch: bool = False
    pt_num_inst: int = 0
    pt_fetch_queue_size: int = 0
    pt_issue_pipelined_ifetch: bool = False
    # FTQ head entry fields for decoupled mode (Section 2.1)
    pt_ftq_head_valid: bool = False
    pt_ftq_start_pc: int = 0
    pt_ftq_end_pc: int = 0
    pt_ftq_predicted_taken: bool = False
    # I-cache retry signal (Section 2.2 step 5)
    pt_icache_retry: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pt_fetch_status": _u8(self.pt_fetch_status),
            "pt_pc": _u64(self.pt_pc),
            "pt_fetch_offset": _u8(self.pt_fetch_offset),
            "pt_fetch_buffer_valid": bool(self.pt_fetch_buffer_valid),
            "pt_fetch_buffer_pc": _u64(self.pt_fetch_buffer_pc),
            "pt_cache_blocked": bool(self.pt_cache_blocked),
            "pt_mem_req_id": _u8(self.pt_mem_req_id),
            "pt_delayed_commit": bool(self.pt_delayed_commit),
            "pt_interrupt_pending": bool(self.pt_interrupt_pending),
            "pt_stalls_decode": bool(self.pt_stalls_decode),
            "pt_stalls_drain": bool(self.pt_stalls_drain),
            "pt_fault_pending_valid": bool(self.pt_fault_pending_valid),
            "pt_fault_pending_data": _u64(self.pt_fault_pending_data),
            "pt_resteering": bool(self.pt_resteering),
            "pt_cache_line_valid": bool(self.pt_cache_line_valid),
            "pt_cache_line_pc": _u64(self.pt_cache_line_pc),
            "pt_predicted_branch": bool(self.pt_predicted_branch),
            "pt_num_inst": _u8(self.pt_num_inst),
            "pt_fetch_queue_size": _u8(self.pt_fetch_queue_size),
            "pt_issue_pipelined_ifetch": bool(self.pt_issue_pipelined_ifetch),
            "pt_ftq_head_valid": bool(self.pt_ftq_head_valid),
            "pt_ftq_start_pc": _u64(self.pt_ftq_start_pc),
            "pt_ftq_end_pc": _u64(self.pt_ftq_end_pc),
            "pt_ftq_predicted_taken": bool(self.pt_ftq_predicted_taken),
            "pt_icache_retry": bool(self.pt_icache_retry),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PerThreadFetchTickReq":
        return cls(
            pt_fetch_status=d.get("pt_fetch_status", 0),
            pt_pc=d.get("pt_pc", 0),
            pt_fetch_offset=d.get("pt_fetch_offset", 0),
            pt_fetch_buffer_valid=d.get("pt_fetch_buffer_valid", False),
            pt_fetch_buffer_pc=d.get("pt_fetch_buffer_pc", 0),
            pt_cache_blocked=d.get("pt_cache_blocked", False),
            pt_mem_req_id=d.get("pt_mem_req_id", 0),
            pt_delayed_commit=d.get("pt_delayed_commit", False),
            pt_interrupt_pending=d.get("pt_interrupt_pending", False),
            pt_stalls_decode=d.get("pt_stalls_decode", False),
            pt_stalls_drain=d.get("pt_stalls_drain", False),
            pt_fault_pending_valid=d.get("pt_fault_pending_valid", False),
            pt_fault_pending_data=d.get("pt_fault_pending_data", 0),
            pt_resteering=d.get("pt_resteering", False),
            pt_cache_line_valid=d.get("pt_cache_line_valid", False),
            pt_cache_line_pc=d.get("pt_cache_line_pc", 0),
            pt_predicted_branch=d.get("pt_predicted_branch", False),
            pt_num_inst=d.get("pt_num_inst", 0),
            pt_fetch_queue_size=d.get("pt_fetch_queue_size", 0),
            pt_issue_pipelined_ifetch=d.get(
                "pt_issue_pipelined_ifetch", False
            ),
            pt_ftq_head_valid=d.get("pt_ftq_head_valid", False),
            pt_ftq_start_pc=d.get("pt_ftq_start_pc", 0),
            pt_ftq_end_pc=d.get("pt_ftq_end_pc", 0),
            pt_ftq_predicted_taken=d.get("pt_ftq_predicted_taken", False),
            pt_icache_retry=d.get("pt_icache_retry", False),
        )


@dataclass
class PerThreadFetchTickResp:
    """Response from PerThreadFetchCL back to FetchCL.

    Fetch Block Spec Section 8.8.
    """

    pt_new_fetch_status: int = 0
    pt_new_pc: int = 0
    pt_new_fetch_offset: int = 0
    pt_new_fetch_buffer_valid: bool = False
    pt_new_fetch_buffer_pc: int = 0
    pt_new_cache_blocked: bool = False
    pt_new_mem_req_id: int = 0
    pt_new_delayed_commit: bool = False
    pt_new_interrupt_pending: bool = False
    pt_new_stalls_decode: bool = False
    pt_new_stalls_drain: bool = False
    pt_new_fault_pending_valid: bool = False
    pt_new_fault_pending_data: int = 0
    pt_new_resteering: bool = False
    pt_new_cache_line_valid: bool = False
    pt_new_cache_line_pc: int = 0
    pt_new_predicted_branch: bool = False
    pt_new_num_inst: int = 0
    pt_new_fetch_queue_size: int = 0
    pt_new_issue_pipelined_ifetch: bool = False
    pt_icache_req_valid: bool = False
    pt_icache_req_paddr: int = 0
    pt_itlb_req_valid: bool = False
    pt_itlb_req_vaddr: int = 0
    pt_bac_resteer_req_valid: bool = False
    pt_bac_resteer_req_pc: int = 0
    pt_bac_resteer_req_invalidate_ftq: bool = False
    pt_ftq_pop_req: bool = False
    pt_ftq_invalidate: bool = False
    pt_dyninsts: List[DynInstFetchDecode] = field(default_factory=list)
    pt_status_change: bool = False
    pt_activity: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pt_new_fetch_status": _u8(self.pt_new_fetch_status),
            "pt_new_pc": _u64(self.pt_new_pc),
            "pt_new_fetch_offset": _u8(self.pt_new_fetch_offset),
            "pt_new_fetch_buffer_valid": bool(self.pt_new_fetch_buffer_valid),
            "pt_new_fetch_buffer_pc": _u64(self.pt_new_fetch_buffer_pc),
            "pt_new_cache_blocked": bool(self.pt_new_cache_blocked),
            "pt_new_mem_req_id": _u8(self.pt_new_mem_req_id),
            "pt_new_delayed_commit": bool(self.pt_new_delayed_commit),
            "pt_new_interrupt_pending": bool(self.pt_new_interrupt_pending),
            "pt_new_stalls_decode": bool(self.pt_new_stalls_decode),
            "pt_new_stalls_drain": bool(self.pt_new_stalls_drain),
            "pt_new_fault_pending_valid": bool(
                self.pt_new_fault_pending_valid
            ),
            "pt_new_fault_pending_data": _u64(self.pt_new_fault_pending_data),
            "pt_new_resteering": bool(self.pt_new_resteering),
            "pt_new_cache_line_valid": bool(self.pt_new_cache_line_valid),
            "pt_new_cache_line_pc": _u64(self.pt_new_cache_line_pc),
            "pt_new_predicted_branch": bool(self.pt_new_predicted_branch),
            "pt_new_num_inst": _u8(self.pt_new_num_inst),
            "pt_new_fetch_queue_size": _u8(self.pt_new_fetch_queue_size),
            "pt_new_issue_pipelined_ifetch": bool(
                self.pt_new_issue_pipelined_ifetch
            ),
            "pt_icache_req_valid": bool(self.pt_icache_req_valid),
            "pt_icache_req_paddr": _u48(self.pt_icache_req_paddr),
            "pt_itlb_req_valid": bool(self.pt_itlb_req_valid),
            "pt_itlb_req_vaddr": _u64(self.pt_itlb_req_vaddr),
            "pt_bac_resteer_req_valid": bool(self.pt_bac_resteer_req_valid),
            "pt_bac_resteer_req_pc": _u64(self.pt_bac_resteer_req_pc),
            "pt_bac_resteer_req_invalidate_ftq": bool(
                self.pt_bac_resteer_req_invalidate_ftq
            ),
            "pt_ftq_pop_req": bool(self.pt_ftq_pop_req),
            "pt_ftq_invalidate": bool(self.pt_ftq_invalidate),
            "pt_dyninsts": [inst.to_dict() for inst in self.pt_dyninsts],
            "pt_status_change": bool(self.pt_status_change),
            "pt_activity": bool(self.pt_activity),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PerThreadFetchTickResp":
        return cls(
            pt_new_fetch_status=d.get("pt_new_fetch_status", 0),
            pt_new_pc=d.get("pt_new_pc", 0),
            pt_new_fetch_offset=d.get("pt_new_fetch_offset", 0),
            pt_new_fetch_buffer_valid=d.get(
                "pt_new_fetch_buffer_valid", False
            ),
            pt_new_fetch_buffer_pc=d.get("pt_new_fetch_buffer_pc", 0),
            pt_new_cache_blocked=d.get("pt_new_cache_blocked", False),
            pt_new_mem_req_id=d.get("pt_new_mem_req_id", 0),
            pt_new_delayed_commit=d.get("pt_new_delayed_commit", False),
            pt_new_interrupt_pending=d.get("pt_new_interrupt_pending", False),
            pt_new_stalls_decode=d.get("pt_new_stalls_decode", False),
            pt_new_stalls_drain=d.get("pt_new_stalls_drain", False),
            pt_new_fault_pending_valid=d.get(
                "pt_new_fault_pending_valid", False
            ),
            pt_new_fault_pending_data=d.get("pt_new_fault_pending_data", 0),
            pt_new_resteering=d.get("pt_new_resteering", False),
            pt_new_cache_line_valid=d.get("pt_new_cache_line_valid", False),
            pt_new_cache_line_pc=d.get("pt_new_cache_line_pc", 0),
            pt_new_predicted_branch=d.get("pt_new_predicted_branch", False),
            pt_new_num_inst=d.get("pt_new_num_inst", 0),
            pt_new_fetch_queue_size=d.get("pt_new_fetch_queue_size", 0),
            pt_new_issue_pipelined_ifetch=d.get(
                "pt_new_issue_pipelined_ifetch", False
            ),
            pt_icache_req_valid=d.get("pt_icache_req_valid", False),
            pt_icache_req_paddr=d.get("pt_icache_req_paddr", 0),
            pt_itlb_req_valid=d.get("pt_itlb_req_valid", False),
            pt_itlb_req_vaddr=d.get("pt_itlb_req_vaddr", 0),
            pt_bac_resteer_req_valid=d.get("pt_bac_resteer_req_valid", False),
            pt_bac_resteer_req_pc=d.get("pt_bac_resteer_req_pc", 0),
            pt_bac_resteer_req_invalidate_ftq=d.get(
                "pt_bac_resteer_req_invalidate_ftq", False
            ),
            pt_ftq_pop_req=d.get("pt_ftq_pop_req", False),
            pt_ftq_invalidate=d.get("pt_ftq_invalidate", False),
            pt_dyninsts=[
                DynInstFetchDecode.from_dict(inst)
                for inst in d.get("pt_dyninsts", [])
            ],
            pt_status_change=d.get("pt_status_change", False),
            pt_activity=d.get("pt_activity", False),
        )

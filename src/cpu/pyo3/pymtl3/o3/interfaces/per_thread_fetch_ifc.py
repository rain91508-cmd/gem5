from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
    Optional,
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
    Only carries external signals; internal state is read from _next_*
    variables directly within PerThreadFetchCL.
    """

    # External signal fields
    pt_stalls_decode: bool = False
    pt_stalls_drain: bool = False
    pt_interrupt_pending: bool = False
    pt_num_inst: int = 0
    pt_ftq_head_valid: bool = False
    pt_ftq_start_pc: int = 0
    pt_ftq_end_pc: int = 0
    pt_ftq_predicted_taken: bool = False
    pt_ftq_is_branch: bool = False
    # --- I6 (plan-set 2026-09-22, Fix 3): `None` = absent ------------------
    # `0` is a LEGAL allocated row index (BasicBlockIdxWidth=8), so it cannot
    # stand for "absent".  `None` is the out-of-band guard (same convention as
    # `bc_commit_bb_idx` in bac_ctrl_ifc.py); it must survive to_dict/from_dict.
    pt_ftq_bb_idx: Optional[int] = None
    pt_ftq_pred_target: int = 0
    # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: misa.C (bit 2 of
    # misa 0x301), read from the CSRFile by FetchCL each cycle. 1 = RVC
    # enabled (IALIGN=16, 2-byte fetch legal at any even PC); 0 = IALIGN=32
    # (a fetch to a 2-mod-4 PC is the instruction-address-misaligned fault).
    # Default 1 (C set) so unwired/block-test contexts keep RVC-always-on.
    pt_misa_c: int = 1
    # Plan-set 2026-08-28 round 4 (FTQ-peek-driven I-cache request): the
    # FTQ peek port (the next-FT entry at the SM peek cursor's position).
    # FetchCL reads the FTQ peek each cycle and carries it in the tick req
    # so PerThreadFetchCL can issue the I-cache prefetch for the next FT's
    # line (replacing the blind linear prefetch).
    pt_ftq_peek_valid: bool = False
    pt_ftq_peek_start_pc: int = 0
    # ADR 0018 (FT true-end driven peek): the peek FT's end_pc.  The peek
    # I-cache request is driven from the peek FT's END so the straddle-trail
    # line (the line covering the last byte of the peek FT) is prefetched,
    # which the start-line probe (addr 0017) skips as a same-line duplicate.
    pt_ftq_peek_end_pc: int = 0
    pt_ftq_peek_read_stall: bool = False
    # --- v2 delta (FTQ_Fetch_Decode_CL_v2_Delta_Spec.md §1.1 / §2.1) ---
    # The FTQ head entry's window facts, carried so Fetch can derive, per
    # instruction: `slot = (pc - window_base) >> 1` (the ABSOLUTE window
    # slot), `is_member = (slots_valid >> slot) & 1`, and mark ①.  Fetch
    # needs no FT_SIZE because the base is carried.
    pt_ftq_window_base: int = 0  # align_down(start_pc, FT_SIZE)
    pt_ftq_slots_valid: int = 0  # 16-bit absolute member bitmap (== BPU
    # ft_bitmap); bit i = a BTB-resident member starts at byte offset 2i
    # from window_base
    pt_ftq_slot_size: int = 0  # 2 bits x 16, field i = 0 (2B) / 1 (4B)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pt_stalls_decode": bool(self.pt_stalls_decode),
            "pt_stalls_drain": bool(self.pt_stalls_drain),
            "pt_interrupt_pending": bool(self.pt_interrupt_pending),
            "pt_num_inst": _u8(self.pt_num_inst),
            "pt_ftq_head_valid": bool(self.pt_ftq_head_valid),
            "pt_ftq_start_pc": _u64(self.pt_ftq_start_pc),
            "pt_ftq_end_pc": _u64(self.pt_ftq_end_pc),
            "pt_ftq_predicted_taken": bool(self.pt_ftq_predicted_taken),
            "pt_ftq_is_branch": bool(self.pt_ftq_is_branch),
            # `_u8(None)` raises; guard before masking (types.py:35).
            "pt_ftq_bb_idx": (
                None if self.pt_ftq_bb_idx is None else _u8(self.pt_ftq_bb_idx)
            ),
            "pt_ftq_pred_target": _u64(self.pt_ftq_pred_target),
            "pt_misa_c": bool(self.pt_misa_c),
            "pt_ftq_peek_valid": bool(self.pt_ftq_peek_valid),
            "pt_ftq_peek_start_pc": _u64(self.pt_ftq_peek_start_pc),
            "pt_ftq_peek_end_pc": _u64(self.pt_ftq_peek_end_pc),
            "pt_ftq_peek_read_stall": bool(self.pt_ftq_peek_read_stall),
            "pt_ftq_window_base": _u64(self.pt_ftq_window_base),
            "pt_ftq_slots_valid": self.pt_ftq_slots_valid & 0xFFFF,
            "pt_ftq_slot_size": self.pt_ftq_slot_size & 0xFFFFFFFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PerThreadFetchTickReq":
        return cls(
            pt_stalls_decode=d.get("pt_stalls_decode", False),
            pt_stalls_drain=d.get("pt_stalls_drain", False),
            pt_interrupt_pending=d.get("pt_interrupt_pending", False),
            pt_num_inst=d.get("pt_num_inst", 0),
            pt_ftq_head_valid=d.get("pt_ftq_head_valid", False),
            pt_ftq_start_pc=d.get("pt_ftq_start_pc", 0),
            pt_ftq_end_pc=d.get("pt_ftq_end_pc", 0),
            pt_ftq_predicted_taken=d.get("pt_ftq_predicted_taken", False),
            pt_ftq_is_branch=d.get("pt_ftq_is_branch", False),
            # I6: an absent index stays `None`; never silently 0.
            pt_ftq_bb_idx=d.get("pt_ftq_bb_idx", None),
            pt_ftq_pred_target=d.get("pt_ftq_pred_target", 0),
            pt_misa_c=d.get("pt_misa_c", 1),
            pt_ftq_peek_valid=d.get("pt_ftq_peek_valid", False),
            pt_ftq_peek_start_pc=d.get("pt_ftq_peek_start_pc", 0),
            pt_ftq_peek_end_pc=d.get("pt_ftq_peek_end_pc", 0),
            pt_ftq_peek_read_stall=d.get("pt_ftq_peek_read_stall", False),
            pt_ftq_window_base=d.get("pt_ftq_window_base", 0),
            pt_ftq_slots_valid=d.get("pt_ftq_slots_valid", 0),
            pt_ftq_slot_size=d.get("pt_ftq_slot_size", 0),
        )


@dataclass
class PerThreadFetchSquashReq:
    """Squash request for PerThreadFetchCL.

    Carries the new PC and thread ID for a squash operation.
    """

    new_pc: int = 0
    tid: int = 0


@dataclass
class PerThreadFetchCtrlReq:
    """Control request for PerThreadFetchCL.

    Tagged command for control operations (interrupt, trap, quiesce, etc.).
    """

    cmd: str = (
        ""  # "set_interrupt", "set_trap", "wake_quiesce", "clear_states", "reset_stage"
    )
    val: bool = False  # for set_interrupt/set_trap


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
    pt_icache_req_valid: bool = False
    pt_icache_req_vaddr: int = 0
    pt_icache_req_txn_id: int = 0
    pt_itlb_req_valid: bool = False
    pt_itlb_req_vaddr: int = 0
    pt_bac_resteer_req_valid: bool = False
    pt_bac_resteer_req_pc: int = 0
    # 2026-09-25 anchor law: MANDATORY — the BB row of the instruction that
    # caused the resteer (see `FetchToBACResteerReq.bac_resteer_req_bb_idx`,
    # which this field feeds).  BAC validates it and fails the run otherwise;
    # there is no anchor-less repair mode.
    # `bb_idx` names an FT's row, not a branch's, so any trigger with an
    # instruction in hand can supply it (`fd_inst_bb_idx`).
    pt_bac_resteer_req_bb_idx: Optional[int] = None
    pt_ftq_pop_req: bool = False
    pt_ftq_clear_head_history: bool = False
    # Plan-set 2026-08-28 round 4: advance the FTQ peek this cycle (set by
    # _issue_peek_icache_request on issue, and at every FTQ-pop site so the
    # SM can perform the same-cycle 3-action pop+peek-advance).
    pt_ftq_peek_advance: bool = False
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
            "pt_icache_req_valid": bool(self.pt_icache_req_valid),
            "pt_icache_req_vaddr": _u48(self.pt_icache_req_vaddr),
            "pt_icache_req_txn_id": _u16(self.pt_icache_req_txn_id),
            "pt_itlb_req_valid": bool(self.pt_itlb_req_valid),
            "pt_itlb_req_vaddr": _u64(self.pt_itlb_req_vaddr),
            "pt_bac_resteer_req_valid": bool(self.pt_bac_resteer_req_valid),
            "pt_bac_resteer_req_pc": _u64(self.pt_bac_resteer_req_pc),
            # `_u8(None)` raises; guard before masking (types.py:35).
            "pt_bac_resteer_req_bb_idx": (
                None
                if self.pt_bac_resteer_req_bb_idx is None
                else _u8(self.pt_bac_resteer_req_bb_idx)
            ),
            "pt_ftq_pop_req": bool(self.pt_ftq_pop_req),
            "pt_ftq_clear_head_history": bool(self.pt_ftq_clear_head_history),
            "pt_ftq_peek_advance": bool(self.pt_ftq_peek_advance),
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
            pt_icache_req_valid=d.get("pt_icache_req_valid", False),
            pt_icache_req_vaddr=d.get("pt_icache_req_vaddr", 0),
            pt_icache_req_txn_id=d.get("pt_icache_req_txn_id", 0),
            pt_bac_resteer_req_valid=d.get("pt_bac_resteer_req_valid", False),
            pt_bac_resteer_req_pc=d.get("pt_bac_resteer_req_pc", 0),
            pt_bac_resteer_req_bb_idx=d.get("pt_bac_resteer_req_bb_idx", None),
            pt_ftq_pop_req=d.get("pt_ftq_pop_req", False),
            pt_ftq_clear_head_history=d.get(
                "pt_ftq_clear_head_history", False
            ),
            pt_ftq_peek_advance=d.get("pt_ftq_peek_advance", False),
            pt_dyninsts=[
                DynInstFetchDecode.from_dict(inst)
                for inst in d.get("pt_dyninsts", [])
            ],
            pt_status_change=d.get("pt_status_change", False),
            pt_activity=d.get("pt_activity", False),
        )

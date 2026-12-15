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
    # ADR-0052 D13: the `pt_ftq_*` HEAD fields are gone (`head_valid`, `start_pc`,
    # `end_pc`, `predicted_taken`, `is_branch`, `bb_idx`, `pred_target`,
    # `window_base`, `slots_valid`).  Fetch used to be handed a copy of the queue's
    # head each cycle and assemble against it; the assemble stage now carries the
    # stamp of the target it holds, created when that target was requested.  What
    # still crosses this boundary is the REQUEST CURSOR -- the peek -- because the
    # requester asks for the target behind the one being assembled.
    pt_stalls_decode: bool = False
    pt_interrupt_pending: bool = False
    pt_num_inst: int = 0
    # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: misa.C (bit 2 of
    # misa 0x301), read from the CSRFile by FetchCL each cycle. 1 = RVC
    # enabled (IALIGN=16, 2-byte fetch legal at any even PC); 0 = IALIGN=32
    # (a fetch to a 2-mod-4 PC is the instruction-address-misaligned fault).
    # Default 1 (C set) so unwired/block-test contexts keep RVC-always-on.
    pt_misa_c: int = 1
    # Plan-set 2026-10-25 #129: the I-cache port can now REFUSE (the TB's
    # outstanding cap).  FetchCL owns the one persistent pending caller-request
    # slot, so while that slot is occupied no per-thread requester may allocate
    # or raise: a request raised but not buffered would be dropped while its
    # ledger entry and cursor advance stay behind.  The flag is a VETO, read
    # FIRST by `_request_next_ft` -- before the squash/rearm logic, before any
    # allocation and before the cursor advance -- so a vetoed target is asked
    # for later, never skipped.  Default False keeps every un-refused context
    # exactly as it was.
    pt_icache_req_blocked: bool = False
    # Plan-set 2026-08-28 round 4 (FTQ-peek-driven I-cache request): the
    # FTQ peek port (the next-FT entry at the SM peek cursor's position).
    # FetchCL reads the FTQ peek each cycle and carries it in the tick req
    # so PerThreadFetchCL can issue the I-cache prefetch for the next FT's
    # line (replacing the blind linear prefetch).
    pt_ftq_peek_valid: bool = False
    pt_ftq_peek_start_pc: int = 0
    # The peeked FT's end_pc.  ADR-0018 asked for it to drive an END-covering
    # line request; ADR-0052 voided that (an FT lies inside one window, so start
    # and end select the same request).  It is carried for a different reason now:
    # the request cursor's FT stamp (ADR-0052 D9) needs the range it requested.
    pt_ftq_peek_end_pc: int = 0
    # --- ADR-0052 D9: the peeked FT's full stamp ------------------------------
    # A prefetch-buffer entry carries the fetch target it was REQUESTED FOR, and
    # the request is made for the FT the cursor names.  The cursor is a
    # free-running prefetch position, NOT necessarily head+1, so this is the FT
    # whose range was asked for and nothing more — which is exactly what the stamp
    # has to be.  `None` is the out-of-band "absent" for `bb_idx`.
    pt_ftq_peek_bb_idx: Optional[int] = None
    pt_ftq_peek_pred_target: int = 0
    pt_ftq_peek_is_branch: bool = False
    # ADR-0052 D16: terminal-ness as the producer stated it (TermKind) plus the
    # absolute window slot of the target's last granule.  These replace
    # `pt_ftq_peek_predicted_taken`, which said only that a branch was predicted
    # taken and left the position to be re-derived from `end_pc`.
    pt_ftq_peek_term_kind: int = 0
    pt_ftq_peek_term_slot: int = -1
    pt_ftq_peek_window_base: int = 0
    pt_ftq_peek_slots_valid: int = 0
    # --- v2 delta §1.1 / §2.1: the window facts ride the STAMP now ---
    # `slot = (key - window_base) >> 1` and `is_member = (slots_valid >> slot) & 1`
    # come from the stamp of the stage being assembled (ADR-0052 D13), which carries
    # the same two fields the head used to be handed over with.

    def to_dict(self) -> Dict[str, Any]:
        return {
            "pt_stalls_decode": bool(self.pt_stalls_decode),
            "pt_interrupt_pending": bool(self.pt_interrupt_pending),
            "pt_num_inst": _u8(self.pt_num_inst),
            "pt_misa_c": bool(self.pt_misa_c),
            "pt_icache_req_blocked": bool(self.pt_icache_req_blocked),
            "pt_ftq_peek_valid": bool(self.pt_ftq_peek_valid),
            "pt_ftq_peek_start_pc": _u64(self.pt_ftq_peek_start_pc),
            "pt_ftq_peek_end_pc": _u64(self.pt_ftq_peek_end_pc),
            "pt_ftq_peek_bb_idx": (
                None
                if self.pt_ftq_peek_bb_idx is None
                else _u8(self.pt_ftq_peek_bb_idx)
            ),
            "pt_ftq_peek_pred_target": _u64(self.pt_ftq_peek_pred_target),
            "pt_ftq_peek_is_branch": bool(self.pt_ftq_peek_is_branch),
            "pt_ftq_peek_term_kind": int(self.pt_ftq_peek_term_kind),
            "pt_ftq_peek_term_slot": self.pt_ftq_peek_term_slot,
            "pt_ftq_peek_window_base": _u64(self.pt_ftq_peek_window_base),
            "pt_ftq_peek_slots_valid": _u16(self.pt_ftq_peek_slots_valid),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PerThreadFetchTickReq":
        return cls(
            pt_stalls_decode=d.get("pt_stalls_decode", False),
            pt_interrupt_pending=d.get("pt_interrupt_pending", False),
            pt_num_inst=d.get("pt_num_inst", 0),
            pt_misa_c=d.get("pt_misa_c", 1),
            pt_icache_req_blocked=d.get("pt_icache_req_blocked", False),
            pt_ftq_peek_valid=d.get("pt_ftq_peek_valid", False),
            pt_ftq_peek_start_pc=d.get("pt_ftq_peek_start_pc", 0),
            pt_ftq_peek_end_pc=d.get("pt_ftq_peek_end_pc", 0),
            pt_ftq_peek_bb_idx=d.get("pt_ftq_peek_bb_idx", None),
            pt_ftq_peek_pred_target=d.get("pt_ftq_peek_pred_target", 0),
            pt_ftq_peek_is_branch=d.get("pt_ftq_peek_is_branch", False),
            pt_ftq_peek_term_kind=d.get("pt_ftq_peek_term_kind", 0),
            pt_ftq_peek_term_slot=d.get("pt_ftq_peek_term_slot", -1),
            pt_ftq_peek_window_base=d.get("pt_ftq_peek_window_base", 0),
            pt_ftq_peek_slots_valid=d.get("pt_ftq_peek_slots_valid", 0),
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
    pt_new_fault_pending_valid: bool = False
    pt_new_fault_pending_data: int = 0
    # RETIRED (F-12, 2026-10-31): constant False, and no model consumer reads
    # it. Kept so the response dataclass's serialized shape does not change.
    pt_new_predicted_branch: bool = False
    pt_new_num_inst: int = 0
    pt_new_fetch_queue_size: int = 0
    pt_icache_req_valid: bool = False
    pt_icache_req_vaddr: int = 0
    pt_icache_req_txn_id: int = 0
    pt_itlb_req_valid: bool = False
    pt_itlb_req_vaddr: int = 0
    # ADR-0052 D16 ownership transfer: the Fetch -> BAC resteer fields are DELETED.
    # A control miss (a predicted-taken FT whose exit is not a control instruction) has
    # ONE owner now — Decode's Case 1, which makes the same comparison and issues its own
    # squash.  Fetch's half asked BAC for a re-anchoring with no causing instruction
    # beyond one it had already emitted, and discarded the younger targets BAC was
    # building on.
    pt_ftq_pop_req: bool = False
    # The target the pop was raised for. ASSERTION/DIAGNOSTIC ONLY -- the FTQ's
    # pop is positional and never selects on this (ADR-0052 D13, D9.3).
    pt_ftq_pop_end_pc: int = 0
    # ADR-0052 D9.2: the request cursor moves when a request is GRANTED, and only
    # then -- it is the ledger of what has been asked for, so an advance that is not
    # a grant would skip a fetch target whose bytes nobody requested.
    pt_ftq_peek_advance: bool = False
    # ADR-0052 D9 rule (i): re-seat the cursor on the current FTQ head.  Raised by
    # the one path that destroys the prefetch buffer -- a squash (ADR-0052 D10) --
    # and issued by the requester once a head exists to seat on.
    pt_ftq_peek_reset: bool = False
    pt_dyninsts: List[Optional[DynInstFetchDecode]] = field(
        default_factory=lambda: [
            DynInstFetchDecode() for _ in range(P.MaxWidth)
        ]
    )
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
            "pt_new_fault_pending_valid": bool(
                self.pt_new_fault_pending_valid
            ),
            "pt_new_fault_pending_data": _u64(self.pt_new_fault_pending_data),
            "pt_new_predicted_branch": bool(self.pt_new_predicted_branch),
            "pt_new_num_inst": _u8(self.pt_new_num_inst),
            "pt_new_fetch_queue_size": _u8(self.pt_new_fetch_queue_size),
            "pt_icache_req_valid": bool(self.pt_icache_req_valid),
            "pt_icache_req_vaddr": _u48(self.pt_icache_req_vaddr),
            "pt_icache_req_txn_id": _u16(self.pt_icache_req_txn_id),
            "pt_itlb_req_valid": bool(self.pt_itlb_req_valid),
            "pt_itlb_req_vaddr": _u64(self.pt_itlb_req_vaddr),
            "pt_ftq_pop_req": bool(self.pt_ftq_pop_req),
            "pt_ftq_pop_end_pc": _u64(self.pt_ftq_pop_end_pc),
            "pt_ftq_peek_advance": bool(self.pt_ftq_peek_advance),
            "pt_ftq_peek_reset": bool(self.pt_ftq_peek_reset),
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
            pt_new_fault_pending_valid=d.get(
                "pt_new_fault_pending_valid", False
            ),
            pt_new_fault_pending_data=d.get("pt_new_fault_pending_data", 0),
            pt_new_predicted_branch=d.get("pt_new_predicted_branch", False),
            pt_new_num_inst=d.get("pt_new_num_inst", 0),
            pt_new_fetch_queue_size=d.get("pt_new_fetch_queue_size", 0),
            pt_icache_req_valid=d.get("pt_icache_req_valid", False),
            pt_icache_req_vaddr=d.get("pt_icache_req_vaddr", 0),
            pt_icache_req_txn_id=d.get("pt_icache_req_txn_id", 0),
            pt_ftq_pop_req=d.get("pt_ftq_pop_req", False),
            pt_ftq_pop_end_pc=d.get("pt_ftq_pop_end_pc", 0),
            pt_ftq_peek_advance=d.get("pt_ftq_peek_advance", False),
            pt_ftq_peek_reset=d.get("pt_ftq_peek_reset", False),
            pt_dyninsts=[
                DynInstFetchDecode.from_dict(inst)
                for inst in d.get("pt_dyninsts", [])
            ],
            pt_status_change=d.get("pt_status_change", False),
            pt_activity=d.get("pt_activity", False),
        )

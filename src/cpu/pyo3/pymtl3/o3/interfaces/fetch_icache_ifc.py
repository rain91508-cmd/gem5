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
    Int,
    _u16,
    _u64,
    _uLine,
)


@dataclass
class FetchToICacheReq:
    """Fetch → I-Cache request (Section 3.3.17).

    Plan-set DECISION 1 (2026-08-13): extended with the per-request VM
    context so the TB I-Cache responder can run the Sv39 walker for
    instruction fetches.  MPRV/MPP do NOT apply to fetch (F5) — the fetch
    walker uses cur_priv (the actual privilege) only.
    """

    icache_req_valid: bool = False
    icache_req_vaddr: int = 0
    icache_req_tid: int = 0
    icache_req_txn_id: int = 0
    icache_req_ready: bool = True
    # DECISION 1 I-side context (mirrors VMContext minus MPRV/MPP)
    icache_req_cur_priv: int = 3
    icache_req_satp: int = 0
    icache_req_mxr: bool = False
    icache_req_sum: bool = False
    icache_req_v: bool = False
    icache_req_force_virt: bool = False
    icache_req_vsatp: int = 0
    icache_req_hgatp: int = 0
    icache_req_hade_m: bool = False
    icache_req_hade_h: bool = False
    # ADR-0052 D2: the number of bytes the requester wants, taken at an
    # `icache_req_vaddr` that is aligned to it. Default is the whole line, so
    # every existing caller is unchanged; the front end moves to `FT_SIZE` when
    # the assemble stages land. It is a *width*, not a fetch-target fact: the
    # cache is never told about fetch targets, basic blocks or predictions.
    icache_req_size: int = P.CacheBlkSize

    def to_dict(self) -> Dict[str, Any]:
        return {
            "icache_req_valid": bool(self.icache_req_valid),
            "icache_req_vaddr": _u64(self.icache_req_vaddr),
            "icache_req_tid": self.icache_req_tid,
            "icache_req_txn_id": _u16(self.icache_req_txn_id),
            "icache_req_ready": bool(self.icache_req_ready),
            "icache_req_cur_priv": int(self.icache_req_cur_priv),
            "icache_req_satp": _u64(self.icache_req_satp),
            "icache_req_mxr": bool(self.icache_req_mxr),
            "icache_req_sum": bool(self.icache_req_sum),
            "icache_req_v": bool(self.icache_req_v),
            "icache_req_force_virt": bool(self.icache_req_force_virt),
            "icache_req_vsatp": _u64(self.icache_req_vsatp),
            "icache_req_hgatp": _u64(self.icache_req_hgatp),
            "icache_req_hade_m": bool(self.icache_req_hade_m),
            "icache_req_hade_h": bool(self.icache_req_hade_h),
            "icache_req_size": int(self.icache_req_size),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FetchToICacheReq":
        return cls(
            icache_req_valid=d.get("icache_req_valid", False),
            icache_req_vaddr=d.get("icache_req_vaddr", 0),
            icache_req_tid=d.get("icache_req_tid", 0),
            icache_req_txn_id=d.get("icache_req_txn_id", 0),
            icache_req_ready=d.get("icache_req_ready", True),
            icache_req_cur_priv=d.get("icache_req_cur_priv", 3),
            icache_req_satp=d.get("icache_req_satp", 0),
            icache_req_mxr=d.get("icache_req_mxr", False),
            icache_req_sum=d.get("icache_req_sum", False),
            icache_req_v=d.get("icache_req_v", False),
            icache_req_force_virt=d.get("icache_req_force_virt", False),
            icache_req_vsatp=d.get("icache_req_vsatp", 0),
            icache_req_hgatp=d.get("icache_req_hgatp", 0),
            icache_req_hade_m=d.get("icache_req_hade_m", False),
            icache_req_hade_h=d.get("icache_req_hade_h", False),
            icache_req_size=d.get("icache_req_size", P.CacheBlkSize),
        )


@dataclass
class ICacheToFetchResp:
    """I-Cache → Fetch response (Section 3.3.17).

    Plan-set DECISION 1 (2026-08-13): `icache_resp_fault_addr` added so a
    fetch translation fault (mcause 12) carries mtval = the faulting VA.
    Q31(b) (ruled 2026-11-10): the fetch fault path forwards the FULL
    FaultInfo descriptor to the redirect/trap chain — `icache_resp_fault_
    addr2` (mtval2) and `icache_resp_fault_inst` (mtinst) ride alongside
    the existing code+addr pair (0/0 tails on synthesized faults).
    """

    icache_resp_valid: bool = False
    icache_resp_data: Int[P.CacheBlkSize * 8] = 0
    icache_resp_txn_id: int = 0
    icache_resp_fault: int = 0
    icache_resp_fault_addr: int = 0
    icache_resp_fault_addr2: int = 0
    icache_resp_fault_inst: int = 0
    icache_resp_ready: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "icache_resp_valid": bool(self.icache_resp_valid),
            "icache_resp_data": _uLine(self.icache_resp_data),
            "icache_resp_txn_id": _u16(self.icache_resp_txn_id),
            "icache_resp_fault": _u16(self.icache_resp_fault),
            "icache_resp_fault_addr": _u64(self.icache_resp_fault_addr),
            "icache_resp_fault_addr2": _u64(self.icache_resp_fault_addr2),
            "icache_resp_fault_inst": _u64(self.icache_resp_fault_inst),
            "icache_resp_ready": bool(self.icache_resp_ready),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheToFetchResp":
        return cls(
            icache_resp_valid=d.get("icache_resp_valid", False),
            icache_resp_data=d.get("icache_resp_data", 0),
            icache_resp_txn_id=d.get("icache_resp_txn_id", 0),
            icache_resp_fault=d.get("icache_resp_fault", 0),
            icache_resp_fault_addr=d.get("icache_resp_fault_addr", 0),
            icache_resp_fault_addr2=d.get("icache_resp_fault_addr2", 0),
            icache_resp_fault_inst=d.get("icache_resp_fault_inst", 0),
            icache_resp_ready=d.get("icache_resp_ready", True),
        )

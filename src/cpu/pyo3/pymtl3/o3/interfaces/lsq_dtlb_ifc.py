from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
)

from .types import (
    FaultInfo,
    _u64,
)


@dataclass
class LSQToDTLBReq:
    """LSQ → DTLB request (Section 3.3.18).

    Plan-set DECISION 1 (2026-08-13): the request is extended from
    (tag, vaddr, tid, is_load) with the per-request self-contained VM
    context (size, cur_priv, mprv, mpp, sum, mxr, v, force_virt, satp,
    vsatp, hgatp, hade_m, hade_h) so the stateless TB MMU can derive the
    translation regime without any reprogramming handshake.  The actual
    core->TB call is positional; this dataclass documents/structures the
    payload and is the shape the TB walker consumes.
    """

    dtlb_req_valid: bool = False
    dtlb_req_tag: int = 0
    dtlb_req_vaddr: int = 0
    dtlb_req_tid: int = 0
    dtlb_req_is_load: bool = False
    # DECISION 1 per-request context (fields mirror VMContext)
    dtlb_req_size: int = 0
    dtlb_req_cur_priv: int = 3
    dtlb_req_mprv: bool = False
    dtlb_req_mpp: int = 0
    dtlb_req_sum: bool = False
    dtlb_req_mxr: bool = False
    dtlb_req_v: bool = False
    dtlb_req_force_virt: bool = False
    dtlb_req_satp: int = 0
    dtlb_req_vsatp: int = 0
    dtlb_req_hgatp: int = 0
    dtlb_req_hade_m: bool = False
    dtlb_req_hade_h: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dtlb_req_valid": bool(self.dtlb_req_valid),
            "dtlb_req_tag": int(self.dtlb_req_tag),
            "dtlb_req_vaddr": _u64(self.dtlb_req_vaddr),
            "dtlb_req_tid": self.dtlb_req_tid,
            "dtlb_req_is_load": bool(self.dtlb_req_is_load),
            "dtlb_req_size": int(self.dtlb_req_size),
            "dtlb_req_cur_priv": int(self.dtlb_req_cur_priv),
            "dtlb_req_mprv": bool(self.dtlb_req_mprv),
            "dtlb_req_mpp": int(self.dtlb_req_mpp),
            "dtlb_req_sum": bool(self.dtlb_req_sum),
            "dtlb_req_mxr": bool(self.dtlb_req_mxr),
            "dtlb_req_v": bool(self.dtlb_req_v),
            "dtlb_req_force_virt": bool(self.dtlb_req_force_virt),
            "dtlb_req_satp": _u64(self.dtlb_req_satp),
            "dtlb_req_vsatp": _u64(self.dtlb_req_vsatp),
            "dtlb_req_hgatp": _u64(self.dtlb_req_hgatp),
            "dtlb_req_hade_m": bool(self.dtlb_req_hade_m),
            "dtlb_req_hade_h": bool(self.dtlb_req_hade_h),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LSQToDTLBReq":
        return cls(
            dtlb_req_valid=d.get("dtlb_req_valid", False),
            dtlb_req_tag=d.get("dtlb_req_tag", 0),
            dtlb_req_vaddr=d.get("dtlb_req_vaddr", 0),
            dtlb_req_tid=d.get("dtlb_req_tid", 0),
            dtlb_req_is_load=d.get("dtlb_req_is_load", False),
            dtlb_req_size=d.get("dtlb_req_size", 0),
            dtlb_req_cur_priv=d.get("dtlb_req_cur_priv", 3),
            dtlb_req_mprv=d.get("dtlb_req_mprv", False),
            dtlb_req_mpp=d.get("dtlb_req_mpp", 0),
            dtlb_req_sum=d.get("dtlb_req_sum", False),
            dtlb_req_mxr=d.get("dtlb_req_mxr", False),
            dtlb_req_v=d.get("dtlb_req_v", False),
            dtlb_req_force_virt=d.get("dtlb_req_force_virt", False),
            dtlb_req_satp=d.get("dtlb_req_satp", 0),
            dtlb_req_vsatp=d.get("dtlb_req_vsatp", 0),
            dtlb_req_hgatp=d.get("dtlb_req_hgatp", 0),
            dtlb_req_hade_m=d.get("dtlb_req_hade_m", False),
            dtlb_req_hade_h=d.get("dtlb_req_hade_h", False),
        )


@dataclass
class DTLBToLSQResp:
    """DTLB → LSQ response (Section 3.3.18).

    G10-5 wave-2 (2026-10-01): this dataclass is the payload-shape
    carrier for the TB walker's translation responses, mirroring
    LSQToDTLBReq on the request side.  The actual LSQ-side call
    stays positional (tag, paddr, fault_info, miss); the TB
    constructs this dataclass and unpacks the fields at the call
    site.  dtlb_resp_tag mirrors dtlb_req_tag so the carrier can
    fully express one response.
    """

    dtlb_resp_valid: bool = False
    dtlb_resp_tag: int = 0
    dtlb_resp_paddr: int = 0
    dtlb_resp_fault: FaultInfo = field(default_factory=FaultInfo)
    dtlb_resp_miss: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dtlb_resp_valid": bool(self.dtlb_resp_valid),
            "dtlb_resp_tag": int(self.dtlb_resp_tag),
            "dtlb_resp_paddr": _u64(self.dtlb_resp_paddr),
            "dtlb_resp_fault": self.dtlb_resp_fault.to_dict(),
            "dtlb_resp_miss": bool(self.dtlb_resp_miss),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DTLBToLSQResp":
        return cls(
            dtlb_resp_valid=d.get("dtlb_resp_valid", False),
            dtlb_resp_tag=d.get("dtlb_resp_tag", 0),
            dtlb_resp_paddr=d.get("dtlb_resp_paddr", 0),
            dtlb_resp_fault=FaultInfo.from_dict(
                d.get("dtlb_resp_fault", FaultInfo().to_dict())
            ),
            dtlb_resp_miss=d.get("dtlb_resp_miss", False),
        )

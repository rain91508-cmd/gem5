"""ICache flush/invalidate interface dataclasses (Spec Section 1.7)."""

from dataclasses import dataclass
from typing import Any, Dict

from .types import _u64


FLUSH_INVALIDATE_ALL = 0
FLUSH_INVALIDATE_BY_VA = 1
FLUSH_INVALIDATE_BY_RANGE = 2


@dataclass
class ICacheFlushReq:
    """Flush/Invalidate request (Spec Section 1.7).

    Signals:
      - flush_req_valid: Flush request valid
      - flush_req_type: 0=all, 1=by VA, 2=by VA range
      - flush_req_vaddr: Virtual address (for type 1, 2)
      - flush_req_vaddr_end: End address (for type 2)
      - flush_req_tid: Thread ID
      - flush_req_cur_priv .. flush_req_hade_h: I-side VM context for the
        VA->PA translation of type 1/2 flushes (type 0 ignores it).  Same
        fields and defaults as FetchToICacheReq (Spec Section 1.1/1.7).
    """

    flush_req_valid: bool = False
    flush_req_type: int = FLUSH_INVALIDATE_ALL
    flush_req_vaddr: int = 0
    flush_req_vaddr_end: int = 0
    flush_req_tid: int = 0
    # I-side VM context (mirrors FetchToICacheReq minus MPRV/MPP)
    flush_req_cur_priv: int = 3
    flush_req_satp: int = 0
    flush_req_mxr: bool = False
    flush_req_sum: bool = False
    flush_req_v: bool = False
    flush_req_force_virt: bool = False
    flush_req_vsatp: int = 0
    flush_req_hgatp: int = 0
    flush_req_hade_m: bool = False
    flush_req_hade_h: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "flush_req_valid": bool(self.flush_req_valid),
            "flush_req_type": self.flush_req_type,
            "flush_req_vaddr": _u64(self.flush_req_vaddr),
            "flush_req_vaddr_end": _u64(self.flush_req_vaddr_end),
            "flush_req_tid": self.flush_req_tid,
            "flush_req_cur_priv": int(self.flush_req_cur_priv),
            "flush_req_satp": _u64(self.flush_req_satp),
            "flush_req_mxr": bool(self.flush_req_mxr),
            "flush_req_sum": bool(self.flush_req_sum),
            "flush_req_v": bool(self.flush_req_v),
            "flush_req_force_virt": bool(self.flush_req_force_virt),
            "flush_req_vsatp": _u64(self.flush_req_vsatp),
            "flush_req_hgatp": _u64(self.flush_req_hgatp),
            "flush_req_hade_m": bool(self.flush_req_hade_m),
            "flush_req_hade_h": bool(self.flush_req_hade_h),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheFlushReq":
        return cls(
            flush_req_valid=d.get("flush_req_valid", False),
            flush_req_type=d.get("flush_req_type", FLUSH_INVALIDATE_ALL),
            flush_req_vaddr=d.get("flush_req_vaddr", 0),
            flush_req_vaddr_end=d.get("flush_req_vaddr_end", 0),
            flush_req_tid=d.get("flush_req_tid", 0),
            flush_req_cur_priv=d.get("flush_req_cur_priv", 3),
            flush_req_satp=d.get("flush_req_satp", 0),
            flush_req_mxr=d.get("flush_req_mxr", False),
            flush_req_sum=d.get("flush_req_sum", False),
            flush_req_v=d.get("flush_req_v", False),
            flush_req_force_virt=d.get("flush_req_force_virt", False),
            flush_req_vsatp=d.get("flush_req_vsatp", 0),
            flush_req_hgatp=d.get("flush_req_hgatp", 0),
            flush_req_hade_m=d.get("flush_req_hade_m", False),
            flush_req_hade_h=d.get("flush_req_hade_h", False),
        )


@dataclass
class ICacheFlushAck:
    """Flush complete acknowledge (Spec Section 1.7).

    Signals:
      - flush_ack: Flush complete
    """

    flush_ack: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"flush_ack": bool(self.flush_ack)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ICacheFlushAck":
        return cls(flush_ack=d.get("flush_ack", False))

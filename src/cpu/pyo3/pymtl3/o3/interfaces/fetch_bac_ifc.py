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
    _u48,
    _u64,
)


@dataclass
class FetchToBACResteerReq:
    """Fetch -> BAC resteering request (spec 3.3.22a).

    Fetch asserts bac_resteer_req_valid with the new PC. BAC processes it
    immediately by calling squashBpuHistories(tid) + squash(new_pc, tid).
    If bac_resteer_req_invalidate_ftq is set, BAC also calls ftq->invalidate(tid).
    The bac_resteer_ack is deferred to the next cycle (Section 3.6).
    """

    bac_resteer_req_valid: bool = False
    bac_resteer_req_pc: int = 0  # PCStateWidth - New PC to redirect to
    bac_resteer_req_tid: int = 0  # ThreadIdWidth - Thread being resteered
    bac_resteer_req_invalidate_ftq: bool = False  # Also invalidate the FTQ

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bac_resteer_req_valid": bool(self.bac_resteer_req_valid),
            "bac_resteer_req_pc": _u64(self.bac_resteer_req_pc),
            "bac_resteer_req_tid": int(self.bac_resteer_req_tid) & 0xF,
            "bac_resteer_req_invalidate_ftq": bool(
                self.bac_resteer_req_invalidate_ftq
            ),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FetchToBACResteerReq":
        return cls(
            bac_resteer_req_valid=d.get("bac_resteer_req_valid", False),
            bac_resteer_req_pc=d.get("bac_resteer_req_pc", 0),
            bac_resteer_req_tid=d.get("bac_resteer_req_tid", 0),
            bac_resteer_req_invalidate_ftq=d.get(
                "bac_resteer_req_invalidate_ftq", False
            ),
        )


@dataclass
class BACToFetchResteerResp:
    """BAC -> Fetch resteering acknowledgment (spec 3.3.22a).

    BAC asserts bac_resteer_ack when the squash is complete.
    Fetch must not issue a new bac_resteer_req_valid until the previous
    request's bac_resteer_ack has been received.
    """

    bac_resteer_ack: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bac_resteer_ack": bool(self.bac_resteer_ack),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BACToFetchResteerResp":
        return cls(
            bac_resteer_ack=d.get("bac_resteer_ack", False),
        )

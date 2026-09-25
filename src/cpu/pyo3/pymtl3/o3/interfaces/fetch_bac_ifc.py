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
from .types import (
    _u8,
    _u48,
    _u64,
)


@dataclass
class FetchToBACResteerReq:
    """Fetch -> BAC resteering request (spec 3.3.22a).

    Fetch asserts bac_resteer_req_valid with the new PC. BAC processes it
    immediately by calling squashBpuHistories(tid) + squash(new_pc, tid).
    The bac_resteer_ack is deferred to the next cycle (Section 3.6).
    """

    bac_resteer_req_valid: bool = False
    bac_resteer_req_pc: int = 0  # PCStateWidth - New PC to redirect to
    bac_resteer_req_tid: int = 0  # ThreadIdWidth - Thread being resteered
    # 2026-09-25 anchor law: MANDATORY.  The BB row of the instruction that
    # caused the resteer; BAC validates it and FAILS the run on `None`, a
    # negative value, or a row that is no longer reachable (BAC v2 §1.4).
    # There is no anchor-less "repair-only" resteer: the one producer that
    # could not name a row (fetch's PC-below-range case) turned out to be a
    # duplicate of a squash BAC had already taken and now just waits.
    # `bb_idx` names an FT's row, not a branch's, so any trigger with an
    # instruction in hand can supply it.  The type stays Optional so a
    # producer that forgets fails loudly instead of raising a TypeError.
    bac_resteer_req_bb_idx: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bac_resteer_req_valid": bool(self.bac_resteer_req_valid),
            "bac_resteer_req_pc": _u64(self.bac_resteer_req_pc),
            "bac_resteer_req_tid": int(self.bac_resteer_req_tid) & 0xF,
            # `_u8(None)` raises; guard before masking (types.py:34).
            "bac_resteer_req_bb_idx": (
                None
                if self.bac_resteer_req_bb_idx is None
                else _u8(self.bac_resteer_req_bb_idx)
            ),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FetchToBACResteerReq":
        return cls(
            bac_resteer_req_valid=d.get("bac_resteer_req_valid", False),
            bac_resteer_req_pc=d.get("bac_resteer_req_pc", 0),
            bac_resteer_req_tid=d.get("bac_resteer_req_tid", 0),
            bac_resteer_req_bb_idx=d.get("bac_resteer_req_bb_idx", None),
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

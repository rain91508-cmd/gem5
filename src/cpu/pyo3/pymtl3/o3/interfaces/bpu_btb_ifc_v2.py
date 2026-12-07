"""BTB_v2 interfaces — BPredUnit_CL_v2_Block_Spec.md §1.2 + §1.6.1.

FROZEN at Layer 0 (plan §3/L0.3).  Field sets are exactly the spec's §1.2 and
§1.6.1 tables.  Do not add, rename or widen a field here; a field the spec
elsewhere requires but its table omits is a SPEC BUG to report.

Division of labour with `bpu_btb_ifc.py` (v1): that module keeps the v1
`access_req`/`update_req`/`flush_req` triple for BTBCL.  This module is the v2
window-organized surface: a per-FT WINDOW read (§1.2) plus per-branch install
and invalidate-all (§1.6.1).
"""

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
    _u1,
    _u8,
    _u64,
)


@dataclass
class BTBWindowRecord:
    """One 2B-slot record of a BTB window.

    Spec §1.2 resp.records[]: `{valid, offset(4b), target(AddrWidth,
    slot-resolved), br_type(3b), is_call, is_return, is_indirect, is_uncond}`.

    The record's KEY is `window_base + 2*offset` (BAC §0.2(1)) and is not stored;
    neither is the branch's START (it is `key - (sz - 2)`, and BAC never forms it).
    ADR-0051's WP1b ruling deleted the record's `inst_size` too: after §0.2(2) no
    range endpoint, key or index reads a size, so the field had no consumer — and a
    record that stores no length cannot later disagree with the length arithmetic it
    used to feed. `inst_size` survives only on messages that name an instruction by
    its START from outside BAC (`BranchResolve`, the squash/corrective), where the
    one `last2byte_key` conversion happens.
    """

    valid: bool = False
    offset: int = 0  # absolute window slot == the branch's KEY slot, 0..15
    target: int = 0  # slot-resolved branch target
    br_type: int = 0  # BranchTypeWidth = 3
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "offset": self.offset & 0xF,
            "target": _u64(self.target),
            "br_type": self.br_type & 0x7,
            "is_call": bool(self.is_call),
            "is_return": bool(self.is_return),
            "is_indirect": bool(self.is_indirect),
            "is_uncond": bool(self.is_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBWindowRecord":
        return cls(
            valid=d.get("valid", False),
            offset=d.get("offset", 0),
            target=d.get("target", 0),
            br_type=d.get("br_type", 0),
            is_call=d.get("is_call", False),
            is_return=d.get("is_return", False),
            is_indirect=d.get("is_indirect", False),
            is_uncond=d.get("is_uncond", False),
        )


@dataclass
class BTBWindowReq:
    """Spec §1.2: `req.start_pc`, `req.tid` — the aligned window of start_pc."""

    start_pc: int = 0
    tid: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"start_pc": _u64(self.start_pc), "tid": self.tid}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBWindowReq":
        return cls(start_pc=d.get("start_pc", 0), tid=d.get("tid", 0))


@dataclass
class BTBWindowResp:
    """Spec §1.2: `{window_base, records[16], count}` — raw, unfiltered."""

    window_base: int = 0
    records: List[BTBWindowRecord] = field(
        default_factory=lambda: [
            BTBWindowRecord() for _ in range(P.FtSizeSlots)
        ]
    )
    count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "window_base": _u64(self.window_base),
            "records": [r.to_dict() for r in self.records],
            "count": self.count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBWindowResp":
        return cls(
            window_base=d.get("window_base", 0),
            records=[
                BTBWindowRecord.from_dict(r) for r in d.get("records", [])
            ],
            count=d.get("count", 0),
        )


@dataclass
class BTBUpdateReqV2:
    """Spec §1.6.1 `btb_update_req` per-branch install.

    `{key, target, tid, br_type, is_call, is_return, is_indirect, is_uncond}` —
    ≤8/cycle pending, coalesced per window.  `valid` is the
    request-valid flag, as on every other req bundle in this model.

    **`key` is the branch's last-2-byte address (BAC §0.2(1), ADR-0051), not its
    start** — the field was named `pc` while the placement rule it serves was still
    pending, and after ADR-0051 a field called `pc` holding a key is the
    two-conventions-with-one-name condition that produced #81.  Producers are the
    two listed in `last2byte_key`: an install from the resolve converts
    (`last2byte_key(pc, inst_size)`), a fill from an L2 window record is already the
    slot address and converts **not at all**.  **The message carries no size at all
    (WP1b)**: the producer converts and the array receives a key, so no field is
    left through which a start could arrive and be re-keyed twice.  The "two
    producers, never chained" rule is a discipline while the message carries a size
    and a structural fact once it does not — which is why the field was deleted
    rather than documented away.
    """

    valid: bool = False
    key: int = 0  # the branch's LAST-2-BYTE address (§0.2(1)), never its start
    target: int = 0
    tid: int = 0
    br_type: int = 0  # BranchTypeWidth = 3
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "key": _u64(self.key),
            "target": _u64(self.target),
            "tid": self.tid,
            "br_type": self.br_type & 0x7,
            "is_call": bool(self.is_call),
            "is_return": bool(self.is_return),
            "is_indirect": bool(self.is_indirect),
            "is_uncond": bool(self.is_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBUpdateReqV2":
        return cls(
            valid=d.get("valid", False),
            key=d.get("key", 0),
            target=d.get("target", 0),
            tid=d.get("tid", 0),
            br_type=d.get("br_type", 0),
            is_call=d.get("is_call", False),
            is_return=d.get("is_return", False),
            is_indirect=d.get("is_indirect", False),
            is_uncond=d.get("is_uncond", False),
        )


@dataclass
class BTBFlushReq:
    """Spec §1.6.1 `btb_flush` — invalidate-all (reset/SMC path, as v1)."""

    valid: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"valid": bool(self.valid)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BTBFlushReq":
        return cls(valid=d.get("valid", False))


def last2byte_key(pc: int, inst_size: int) -> int:
    """BAC v2 §0.2(1) / ADR-0018 / ADR-0051: the ONE address a branch is known by.

        key = (pc + sz - 1) & ~1 = pc + sz - 2      # sz = 4 if inst_size else 2

    `inst_size` is the 0/1 enum only (§1.2): `0` = 2 bytes, `1` = 4 bytes.  The key
    is the low address of the instruction's LAST 2 bytes; it is injective over any
    real instruction stream, because `pc + 2` for a 32-bit branch lies *inside* that
    branch and so can never be another instruction's start.

    **Two producers, never chained (ADR-0051).**  Inside a window, the key IS the
    slot address — `window_base + 2*offset` — and nothing re-keys it.  This function
    runs only where an event arrives naming an instruction by its START: the BTB
    install (`BTBUpdateReqV2.key`), the resolve, the corrective, and Fetch's attach
    index (which holds a raw byte length and calls `key_from_bytes` instead).  Feeding
    its output back through itself double-rounds and is wrong for every 32-bit branch,
    which is the failure mode this single definition exists to make visible.

    Lives in the contract rather than in a component because the BTB, the BPU and
    both cPred engines all need it and must not be able to disagree about it — the
    same reason `slot_fold_for`, `bank_field` and `counter_step` live here.
    """
    sz = 4 if inst_size else 2
    return (pc + sz - 1) & ~1


def key_from_bytes(pc: int, nbytes: int) -> int:
    """BAC §0.2(1)'s key from a RAW byte length — the pipeline's convention.

        key = pc + nbytes - 2

    Fetch and Decode carry an instruction's length in BYTES (2 or 4), not the 0/1 enum
    `last2byte_key` takes, so this is the second legal producer of the same address —
    and it lives beside that one so the pair, and the rule against chaining them, are
    read together rather than re-implemented inline at each site.
    """
    return pc + int(nbytes) - 2


def start_from_key(key: int, inst_size: int) -> int:
    """The inverse of `last2byte_key`, for the one consumer allowed to want a START.

        pc = key - (sz - 2)          # key for 2 bytes, key - 2 for 4 bytes

    BAC never calls this (§0.2(2) makes every FT endpoint `key + 2`), and neither
    does the BTB or a counter; Decode recovers a start from the instruction bytes.
    It exists because the resolve and the corrective report an instruction outward,
    and a model with no name for the inverse quietly invents one.
    """
    return key - (2 if inst_size else 0)

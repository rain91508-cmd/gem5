"""cPred_v2 interfaces — BPredUnit_CL_v2_Block_Spec.md §1.6.2.

FROZEN at Layer 0 (plan §3/L0.3).  This module IS the cPred_v2 PORT CONTRACT
(plan D8): `gshare_v2_cl.py` (L2) and `bimodal_v2_cl.py` (L2b) are two
implementations of it, and must expose the same port names and signatures.

Field sets are exactly the spec's §1.6.2 table.  Deliberate absences, each
normative:

  * `batch_lookup_req` carries NO alloc — it is a pure read (v1's fused
    `lookup_req` with its checkpoint alloc is deleted).
  * `train_req` carries no `pc`/`uncond`/`bb_idx`/`restore_ghr`/`update_ghr`/
    `no_lookup` payload: the KEY is derived by the caller (v1 payload deleted
    per mode routing, §3.3).
  * `squash_to_req` carries NO GHR field (F-6): truncation-only.  The register
    is written solely by `set_ghr_req` and the `update_hist` drain.
  * No `k_cnt` field exists on any cPred_v2 port (§0: derived at use).
"""

from dataclasses import dataclass
from typing import (
    Any,
    Dict,
    List,
)

from .types import _u64


@dataclass
class CPredBatchLookupReq:
    """Spec §1.6.2 `batch_lookup_req`: `{keys[16], count}` — pure read."""

    keys: List[int] = None
    count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "keys": [_u64(k) for k in (self.keys or [])],
            "count": self.count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredBatchLookupReq":
        return cls(keys=list(d.get("keys", [])), count=d.get("count", 0))


@dataclass
class CPredBatchLookupResp:
    """Spec §1.6.2 `batch_lookup_resp`: `{taken_mask[16]}`."""

    taken_mask: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"taken_mask": self.taken_mask & 0xFFFF}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredBatchLookupResp":
        return cls(taken_mask=d.get("taken_mask", 0))


@dataclass
class CPredUpdateHistReqV2:
    """Spec §1.6.2 `update_hist_req`: `{taken_bit}` x k ordered.

    Buffered into the pending array; applied in issue order by `up_process`
    (1 bit each, program order = records order).
    """

    taken_bit: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"taken_bit": bool(self.taken_bit)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredUpdateHistReqV2":
        return cls(taken_bit=d.get("taken_bit", False))


@dataclass
class CPredTrainReqV2:
    """Spec §1.6.2 `train_req`: `{key, taken, ckpt_idx}` (ADR-0048).

    Image = the ckpt at `ckpt_idx` (I1 / the H0 reader rule).  The old
    `squashed` flag is DELETED: it existed to route between a corrective arm
    and a commit arm, and ADR-0048 leaves exactly one writer -- the resolve
    event (§3.8) -- so a train is a counter write and nothing else.  The flag's
    two consumers were live hazards: gshare's released the checkpoint HEAD and
    bimodal's TRUNCATED the checkpoint list from a training call.
    """

    key: int = 0
    taken: bool = False
    ckpt_idx: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": _u64(self.key),
            "taken": bool(self.taken),
            "ckpt_idx": self.ckpt_idx,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredTrainReqV2":
        return cls(
            key=d.get("key", 0),
            taken=d.get("taken", False),
            ckpt_idx=d.get("ckpt_idx", 0),
        )


@dataclass
class CPredSetGhrReq:
    """Spec §1.6.2 `set_ghr_req`: `{g}` — v2 new.

    Overwrites `_next_ghr <- g` (corrective §3.4-3; the single writer besides
    the `update_hist` drain).  Intra-`up_process` order is normative:
    `update_hist` -> `set_ghr` -> `squash_to` -> `train`.
    """

    g: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"g": _u64(self.g)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredSetGhrReq":
        return cls(g=d.get("g", 0))


@dataclass
class CPredSquashToReqV2:
    """Spec §1.6.2 `squash_to_req`: `{ckpt_idx}` — truncate strictly-younger
    ONLY, no GHR write (F-6)."""

    ckpt_idx: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"ckpt_idx": self.ckpt_idx}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredSquashToReqV2":
        return cls(ckpt_idx=d.get("ckpt_idx", 0))


@dataclass
class CPredChkptAllocReq:
    """Spec §1.6.2 `chkpt_alloc`: `{ghr}` -> idx — ANB entry-alloc path only.

    The stored `ghr` is the LIVE GHR read at the allocating cycle (H0 of the
    new BB), not `(H0 << k) | bits`.
    """

    ghr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"ghr": _u64(self.ghr)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredChkptAllocReq":
        return cls(ghr=d.get("ghr", 0))

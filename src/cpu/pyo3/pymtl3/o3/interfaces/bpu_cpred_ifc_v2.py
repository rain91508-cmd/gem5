"""cPred_v2 interfaces — BPredUnit_CL_v2_Block_Spec.md §1.6.2.

FROZEN at Layer 0 (plan §3/L0.3).  This module IS the cPred_v2 PORT CONTRACT
(plan D8): `gshare_v2_cl.py` (L2) and `bimodal_v2_cl.py` (L2b) are two
implementations of it, and must expose the same port names and signatures.

The module also carries the pieces of the §1.6.2 rules both implementations must
share (`SLOT_FOLD_MASK`, and `sat_in_dir` for D4's sampling): the contract is the
arbiter of the rule, not the two files.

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

#: §1.6.2 / S21: the constant XORed into the counter-index group when the key's
#: 2-byte slot bit (`key[1]`) is set.  It must be ODD: reduced into a power-of-2
#: table an odd mask is then never 0, which is exactly the property that keeps
#: the two branches of one 4-byte group in different counters.  Bit-spread
#: rather than 1 so a pair does not land in adjacent entries and alias once the
#: table is banked.
SLOT_FOLD_MASK = 0x01000193  # FNV-1a 32-bit prime


def sat_in_dir(counter: int, taken: bool) -> bool:
    """ADR-0050 D4/R4: is this 2-bit counter STRICTLY saturated in `taken`'s direction?

    `3` for a taken prediction, `0` for a not-taken one, and nothing else.  Both
    engines implement one sampling rule, so it lives with the response field it
    fills rather than twice in two files — the same reason `SLOT_FOLD_MASK` is
    here.

    **`2` and `1` are not saturated, and that is the ruling, not an oversight**
    (R4 refuted the wider reading): the step 2->3 is exactly what buys the
    hysteresis bit its function, so treating 2 as saturated would park every warm
    branch at 2/1 where one transient anomaly flips its direction, and would make
    the filter equal to train-on-mispredict-only — the writer ADR-0048 deleted.
    """
    return counter == (3 if taken else 0)


def slot_fold_for(num_entries: int) -> int:
    """The fold term for a table of `num_entries`, reduced into its address bits."""
    fold = SLOT_FOLD_MASK % num_entries
    if fold == 0:
        raise ValueError(
            f"counter table size {num_entries} divides SLOT_FOLD_MASK: the "
            "2-byte slot could not be folded into the index (§1.6.2 / S21)"
        )
    return fold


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
    """Spec §1.6.2 `batch_lookup_resp`: `{taken_mask[16], sat_mask[16]}`.

    `sat_mask` is ADR-0050 D4's sample: bit i says "member i's counter was
    STRICTLY saturated in the direction bit i of `taken_mask` predicts" — `3` for
    a taken prediction, `0` for a not-taken one — read from the same 2-bit word
    the direction test already reads.  It is wider DECODE of a value already in
    hand, not a second access, which is the whole reason D4 costs no port.

    Strict saturation is the ruled reading (R4), and the ruling matters: `2` and
    `1` are NOT saturated, because the one step from them is the step that buys
    the hysteresis bit its entire function.  Keyed by batch position exactly as
    `taken_mask` is; the BPU re-keys it onto `rec.offset` before storing it.
    """

    taken_mask: int = 0
    sat_mask: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "taken_mask": self.taken_mask & 0xFFFF,
            "sat_mask": self.sat_mask & 0xFFFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredBatchLookupResp":
        return cls(
            taken_mask=d.get("taken_mask", 0),
            sat_mask=d.get("sat_mask", 0),
        )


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
    """Spec §1.6.2 `train_req`: `{key, taken, ckpt_idx, filter_skip}`.

    Image = the ckpt at `ckpt_idx` (I1 / the H0 reader rule).  The old
    `squashed` flag is DELETED: it existed to route between a corrective arm
    and a commit arm, and ADR-0048 leaves exactly one writer -- the resolve
    event (§3.8) -- so a train is a counter write and nothing else.  The flag's
    two consumers were live hazards: gshare's released the checkpoint HEAD and
    bimodal's TRUNCATED the checkpoint list from a training call.

    `filter_skip` is ADR-0050 D4's bit as the resolve saw it: the caller says
    "this train was predicted correctly, and this member's counter was already
    saturated in the predicted direction at predict time".  It is carried INSTEAD
    of `pred_taken`, because the two facts the filter needs are not independent --
    on a correct prediction the predicted direction IS the resolved one, so
    `not mispredict` supplies the direction and the row's bit supplies the
    saturation.  A target-only mispredict therefore trains (the exemption reads
    narrowly), which is the conservative side: D4's bit can only ever OMIT a write,
    so every doubt must fall toward writing.

    **In SHADOW MODE (2A.8c) this field changes nothing about the counter.** The
    table still performs its read-modify-write and merely censuses whether the bit
    would have been right (`sat_skip_correct`) or stale (`sat_skip_wrong`); the
    suppression is 2A.8d, and it waits for those numbers.
    """

    key: int = 0
    taken: bool = False
    ckpt_idx: int = 0
    filter_skip: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": _u64(self.key),
            "taken": bool(self.taken),
            "ckpt_idx": self.ckpt_idx,
            "filter_skip": bool(self.filter_skip),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredTrainReqV2":
        return cls(
            key=d.get("key", 0),
            taken=d.get("taken", False),
            ckpt_idx=d.get("ckpt_idx", 0),
            filter_skip=d.get("filter_skip", False),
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

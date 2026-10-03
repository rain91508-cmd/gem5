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


def bank_field(key: int, num_banks: int, inst_shift: int = 2) -> int:
    """ADR-0050 D2 / §10-S21b as RULED TWICE on 2026-10-03: the counter's bank.

    One definition, because the rule is what the conflict-freeness argument rests
    on and three files used to restate it.  The field is the **2-byte slot index
    XOR the 4-byte group index**, both taken RAW from the PC — before the S21 slot
    fold and before the path history, which are applied strictly ABOVE the bank
    bits.  So the bank stays a pure function of the PC: no `ghr` value moves a
    member between banks, and no hash can be tuned into or out of a collision.

    `slot ^ group` is `slot ^ (slot >> 1)` truncated — Grey code. That is the
    whole point: one bank bit now answers to BOTH parities instead of betting on
    which kind of branch a window holds.

    The two candidates it replaces, and what each measured like on the only local
    corpus with multi-member windows (`median`, L2 vetting collisions, 25,504 reads):

    | field | 2 banks | 4 banks | dead banks on pure-4B `add` @2 |
    |---|---|---|---|
    | `(key >> 1) & m` — §10/S21b as first written | 8937 | 5767 | `[0, 25]` — half unreachable |
    | `(key >> 2) & m` — ruled, then reversed | 12977 | 3678 | `[11, 14]` |
    | `(key >> 1) ^ (key >> 2)` — **ruled** | 8942 | **3180** | `[14, 11]` |

    The slot field wastes bit 0 on 4-byte-aligned code: a 4B branch's
    `_last2byte_key` is `(pc+3)&~1 ≡ 2 (mod 4)`, so `key[1]` is constant 1 and
    half the banks are unreachable (`rv64ui-p-add`: `[0, 25]` at 2 banks,
    `[0, 2, 0, 13, 0, 9, 0, 1]` at 8). The group field fixes that and loses the
    other case — `median` is compressed-code-dense, and two 2-byte branches of one
    group share a bank, which at the shipped 2-bank default cost MORE than the
    dead banks did. XOR is strictly better than either at 4 banks and ties the
    slot field at 2, so the bet is not needed.

    Residual, accepted rather than hidden: Grey-code truncation is a bijection over
    2^b CONSECUTIVE slots but not over arbitrary sets, so a window whose members
    straddle a group boundary can still double-book a bank. Those collisions are
    counted (`port_read_collisions`), never assumed away.
    """
    if num_banks & (num_banks - 1) or num_banks < 1:
        raise ValueError(f"num_banks must be a power of two >= 1, got {num_banks}")
    if inst_shift < 2:
        raise ValueError(
            f"inst_shift={inst_shift}: the group index must be the slot index "
            "shifted by at least 1, or the bank field XORs a value with itself "
            "and becomes constant 0 (§1.6.2: cfg_inst_shift is 4-byte granularity)"
        )
    return ((key >> 1) ^ (key >> inst_shift)) & (num_banks - 1)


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
    """Spec §1.6.2 `train_req`: `{key, taken, ckpt_idx}`.

    Image = the ckpt at `ckpt_idx` (I1 / the H0 reader rule).  The old
    `squashed` flag is DELETED: it existed to route between a corrective arm
    and a commit arm, and ADR-0048 leaves exactly one writer -- the resolve
    event (§3.8) -- so a train is a counter write and nothing else.  The flag's
    two consumers were live hazards: gshare's released the checkpoint HEAD and
    bimodal's TRUNCATED the checkpoint list from a training call.

    **ADR-0050 D4's saturation bit is NOT a field here, and D6 (2A.8d) is why.**
    2A.8c carried `filter_skip` on this request so the TABLE could census the bit
    against the cell it was about to modify. Enabling the suppression makes that
    field dead in one step: the saving D6 exists to buy is the table's RMW READ,
    and a read is only avoided if the request is never addressed at all. So the
    verdict is consumed at the decision site -- `BPredUnitV2CL._train_both_tables`,
    which reads the bit out of the BB row and withholds the whole event -- and what
    arrives here is always a write that must happen. A field this dataclass could
    carry without ever being true is a surface that invites a reader to filter at the
    far end of the wire, which is the version that saves nothing.

    Note that the verdict is ONE bit for BOTH tables (ADR-0050 R5, 2026-10-03), so a
    train request here is not independently skippable: either both provider tables
    get theirs or neither does.  That is also why the bit cannot mean "saturated in
    the direction *this table* predicted" -- see R5 for the latch that reading sets.

    The same argument retires the table's `sat_skip_correct` / `sat_skip_wrong`
    censuses: reading the cell to grade the bit is precisely the access that is now
    gone, so the stale-bit case is no longer observable at runtime. It is instead
    bounded by argument and by test -- a wrong skip leaves the cell one step below
    saturation without moving its MSB, so no prediction changes and the next train
    of that cell restores it (`test_bpu_v8d_train_filter.py`).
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

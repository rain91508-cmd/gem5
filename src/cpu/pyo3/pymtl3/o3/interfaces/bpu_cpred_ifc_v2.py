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

from dataclasses import dataclass, field
from typing import (
    Any,
    Dict,
    List,
)

from ..params import O3Params as P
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


def bank_field(
    key: int, num_banks: int, inst_shift: int = 2, field: str = "fold"
) -> int:
    """ADR-0050 R10: the counter's bank, for a WINDOW-WIDE read.

    One definition, because the rule is what the conflict-freeness argument rests
    on. The field is taken RAW from the PC — before the S21 slot fold and before
    the path history, which are applied strictly ABOVE the bank bits — so the bank
    stays a pure function of the PC: no `ghr` value moves a member between banks,
    and no hash can be tuned into or out of a collision.

    **`fold` (the ruled form): the 4-byte group index, with the 2-byte slot
    parity folded into the field's TOP bit.**

        slot = key >> 1;  group = key >> inst_shift;  b = log2(num_banks)
        bank = (group ^ ((slot & 1) << (b - 1))) & (num_banks - 1)

    The access this is sized for is the whole FT window — 16 consecutive 2-byte
    slots — because the BTB and cPred are read in parallel and the slots that hold
    branches are not known when the counter read is issued. A field that is not
    injective over 16 CONSECUTIVE slots therefore makes the predictor collide with
    itself. Parity is the bit that buys that injectivity, and WHERE it is spent is
    the whole design:

      * spent in a LOW bit (the plain slot field) it is wasted, because a 4-byte
        branch's `_last2byte_key` is `(pc+3)&~1 ≡ 2 (mod 4)`, i.e. `slot & 1` is
        constant 1 — half the banks become unreachable for ordinary code
        (measured: 8/16 at 16 banks, 16/32 at 32);
      * spent in the field's TOP bit, as here, it separates the two slots of one
        group AND keeps every bank reachable, because group owns the low `b-1`
        bits and a 16-slot window spans 8 groups — so no two slots of a window can
        alias at `num_banks = 32` at ANY window alignment.

    That is why the L2 count is `2 x window slots` rather than `window slots`: the
    window occupies exactly 16 of the 32 banks and leaves exactly 16 idle for the
    training RMW (R10). At `num_banks = 16` the same field peaks at 2 slots per
    bank, which is what a 2R1W register bank serves without refusal.

    `grey` is kept as an explicit alternative because that is what R6 ruled for a
    MEMBER-COUNTED access, and the numbers behind it are the reason the form was
    not simply discarded: on `median`'s L2 vetting path (25,504 reads),

    | field | 2 banks | 4 banks | dead banks on pure-4B `add` @2 |
    |---|---|---|---|
    | `(key >> 1) & m` — §10/S21b as first written | 8937 | 5767 | `[0, 25]` — half unreachable |
    | `(key >> 2) & m` — ruled, then reversed | 12977 | 3678 | `[11, 14]` |
    | `(key >> 1) ^ (key >> 2)` — R6, superseded by R10 | 8942 | **3180** | `[14, 11]` |

    R10 supersedes it on a changed premise, not a measured defeat: Grey's residual
    (a bijection over 2^b consecutive slots, not over a run straddling that
    boundary — 46.9% of 16-slot windows double-book a bank at 32 banks) is harmless
    when a window reads `k` members and fatal when it reads all 16.
    """
    if num_banks & (num_banks - 1) or num_banks < 1:
        raise ValueError(
            f"num_banks must be a power of two >= 1, got {num_banks}"
        )
    if inst_shift < 2:
        raise ValueError(
            f"inst_shift={inst_shift}: the group index must be the slot index "
            "shifted by at least 1, or the bank field XORs a value with itself "
            "and becomes constant 0 (§1.6.2: cfg_inst_shift is 4-byte granularity)"
        )
    if num_banks == 1:
        # One bank: the field has no bits to spend, and R10's shift by b-1 would
        # be a shift by -1. Kept explicit so a `num_banks=1` engine (bimodal, and
        # every unbanked sweep baseline) does not silently take the 32-bank path.
        return 0
    slot = key >> 1
    group = key >> inst_shift
    top = num_banks >> 1
    if field == "fold":
        return (group ^ ((slot & 1) * top)) & (num_banks - 1)
    if field == "grey":
        return (slot ^ group) & (num_banks - 1)
    raise ValueError(
        f"unknown bank field {field!r}: expected 'fold' or 'grey'"
    )


def counter_step(value: int, taken: bool) -> int:
    """The 2-bit saturating-counter step — ONE definition, both engines, both paths.

    ADR-0050 D3 clause 2 makes composition of buffered trains a LEFT FOLD of this
    function over the queue in enqueue order, which means the fold and the write
    must be the same function or the value a read merged and the value that landed
    can disagree. Putting it in the contract rather than in each engine is also what
    stops the second engine from growing its own saturation silently — the same
    reason `sat_in_dir` and `slot_fold_for` live here.
    """
    if taken:
        return min(value + 1, 3)
    return max(value - 1, 0)


@dataclass
class CPredBatchLookupReq:
    """Spec §1.6.2 `batch_lookup_req`: `{keys[16], count}` — pure read.

    ADR-0050 R10 adds `window_base` / `window_slots`, and they carry PORT
    OCCUPANCY, not answers. The BTB and cPred are read in parallel, so at counter-
    read time it is not known which slots hold branches: the hardware reads the
    window's `window_slots` consecutive 2-byte slots and selects afterwards. The
    model still decodes only `count` member keys (their `taken_mask`/`sat_mask` bits
    are the only ones any consumer reads), so these fields change no answer — they
    are what lets the array report the reads a window actually asks for instead of
    the reads the BTB happened to have named. `window_slots = 0` means "charge the
    keys only", which is the member-counted access R6/R8/R9 measured.

    The window's slots arrive as KEYS, not as a base to be re-derived: the
    last-2-byte rule that turns a PC into a counter key belongs to the requester
    (§1.6.2), and an array that re-implemented it would be a second copy of the rule
    this contract exists to keep single.
    """

    keys: List[int] = field(
        default_factory=lambda: [0] * P.FtSizeSlots
    )
    count: int = 0
    window_keys: List[int] = field(
        default_factory=lambda: [0] * P.FtSizeSlots
    )
    window_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "keys": [_u64(k) for k in (self.keys or [])],
            "count": self.count,
            "window_keys": [_u64(k) for k in (self.window_keys or [])],
            "window_count": self.window_count,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredBatchLookupReq":
        return cls(
            keys=list(d.get("keys", [])),
            count=d.get("count", 0),
            window_keys=list(d.get("window_keys", [])),
            window_count=d.get("window_count", 0),
        )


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
class CPredFillReqV2:
    """BPredUnit v2 §3.9 `L1 <- L2 fill`, cPred leg (2A.6 T7b B2b, ruled 2026-10-07).

    ONE cell, installed with a value the L2 stage already read.  This is the request
    that makes a §3.9 RETRY productive, and it is why the retry arm could not be built
    on the BTB fill alone: MEASURED, every composed retry at shipped L1/L2 capacity is a
    DIRECTION disagreement — the two arrays hold the identical record set and only the
    counters differ (`median --l2 2 --cpred-banks 1 --cpred-l2-banks 1`: 495 retries,
    0 of them a whole-window BTB miss, `member_disagreements = 693`).  A retry that only
    rewound BAC and re-read L1 would form the same provisional triple forever.

    `key`   — the same `_last2byte_key` the accept leg indexes with, so the cell this
              installs IS the cell the re-issued predict reads.
    `value` — cPred-L2's counter value, from the window read `_vet_l2_members` already
              performed.  Carried, never re-read: §3.9's "no 2nd lookup".
    `ghr`   — the window's OWN carried `tag_image`, not the live register.  The index
              rule is `(key >> shift) ^ fold ^ ghr`, so installing at the wrong image
              would repair a cell no prediction ever reads.  This is the H0 reader rule
              (§0) applied to a fill rather than to a train, and it is what makes the
              repair converge: after §3.9's `lookahead <- front` the register holds
              exactly this image again, because the retried window is the OLDEST one in
              flight and killing it plus every younger window leaves nothing to advance
              either view before the re-issue.

    A fill is a WRITE, not a read-modify-write (ruled 2026-10-07): it charges the bank's
    write port and NO read port, which is what distinguishes it from a train (§3.8) and
    is why §3.9's `fill -> update` priority is expressible at all — a fill that had to
    read would be an RMW competing on the read side too.  It is also why the install
    needs no place in D3's train buffer: on L1's 2R1W class nothing defers, and on the
    class that does defer a deferrable install would be a §3.9 fill that may not land,
    which is the one thing the fill line says may never happen.
    """

    key: int = 0
    value: int = 0
    ghr: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "key": _u64(self.key),
            "value": int(self.value),
            "ghr": _u64(self.ghr),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredFillReqV2":
        return cls(
            key=d.get("key", 0),
            value=d.get("value", 0),
            ghr=d.get("ghr", 0),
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

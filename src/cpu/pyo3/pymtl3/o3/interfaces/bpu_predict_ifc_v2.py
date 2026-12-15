"""BPU_v2 predict_ft interface — BPredUnit_CL_v2_Block_Spec.md §1.1/§1.8.

FROZEN at Layer 0 (plan §3/L0.3) FOR THE TWO SHAPES BELOW
(`BPUPredictFTReq`, `BPUPredictFTResp`): their field sets are exactly the
spec's §1.1 request/response tables and are pinned as such by
`o3-block-tests/BPredUnitV2/test_ifc_predict_v2.py`.  Do not add, rename or
widen a field of EITHER of them.

SUPERSESSION of the freeze (2A.4' T1, 2026-09-29, ruling A).  The freeze was
written before any multi-cycle configuration existed.  Plan-set
`2026-09-26-plan-set-l1-l2-tage.md` §4, recorded in BPU spec §1.8 and
ADR-0049 §6, supersedes it for the transport shapes ONLY, and the supersession
is a SPLIT, not a widening of §1.1:

  * a PROVISIONAL response (`BPUProvisionalResp`, stage 1 / accept) carries NO
    `bb_idx` and no slot fields — those require allocation, which stage 1 does
    not perform; it carries the accept bit (`accepted`) instead;
  * the FINALIZED record (`BPUFinalizedRecord`, finalize) is the one that
    carries `bb_idx`, in the `FTQInsertReq` shape.

§1.1's two shapes stay EXACTLY as frozen and remain the response of the
one-cycle (`cfg_l2_enable=False`) configuration, which is unchanged; the two
new shapes exist only behind `cfg_l2_enable`.  A field that used to be single
is now two, because the plan says the provisional leg cannot answer with a row
index at all.

`predict_ft` is called by BAC once per FT (including `count=0`); in the
one-cycle configuration `rdy()` is always True and backpressure is carried by
`hist_full` on the response.  In the multi-cycle configuration a window is
ACCEPTED, not answered: the accept leg answers with `BPUProvisionalResp`
(`accepted=1`, no `bb_idx`, `hist_full` never set — §3.9) and the answer
arrives later as a `BPUFinalizedRecord`.
"""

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
from .bpu_btb_ifc_v2 import BTBWindowRecord
from .types import (
    _u8,
    _u64,
)

#: §1.8/A-3 (2A.4' T1): the PROVISIONAL response's `bb_idx` sentinel — "no row
#: index exists yet".  Same convention as `NO_CKPT`/`NO_PRED_TARGET` in
#: `bpred_unit_v2_cl.py`: `-1` is not a row, it is the ABSENCE of one.  The
#: finalized record's `bb_idx` is the first place a real row index appears.
#: `in_flight_id`'s own `-1` means "no window in flight"; it is a BPU-local
#: skid-slot index and never a seqnum (§1.8's identity law, ADR-0049 §4 D1).
NO_BB_IDX = -1


@dataclass
class BPUPredictFTReq:
    """Spec §1.1 `BPUPredictFTReq`.

    `records[]` is the BAC-filtered (>= start_pc), capped slice in FT-relative
    order 0..count-1; each record's `offset` is the ABSOLUTE window slot.
    """

    valid: bool = False
    tid: int = 0
    start_pc: int = 0  # FT start (may be unaligned)
    window_base: int = 0  # align_down(start_pc, FT_SIZE)
    count: int = 0  # members 0..cap; count=0 = branch-less FT
    records: List[Optional[BTBWindowRecord]] = field(
        default_factory=lambda: [
            BTBWindowRecord() for _ in range(P.FtSizeSlots)
        ]
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "tid": self.tid,
            "start_pc": _u64(self.start_pc),
            "window_base": _u64(self.window_base),
            "count": self.count,
            "records": [r.to_dict() for r in self.records],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPredictFTReq":
        return cls(
            valid=d.get("valid", False),
            tid=d.get("tid", 0),
            start_pc=d.get("start_pc", 0),
            window_base=d.get("window_base", 0),
            count=d.get("count", 0),
            records=[
                BTBWindowRecord.from_dict(r) for r in d.get("records", [])
            ],
        )


@dataclass
class BPUPredictFTResp:
    """Spec §1.1 `BPUPredictFTResp`.

    `hist_full=1` with `valid=0` is a side-effect-free reject (true
    backpressure): nothing allocated, no lookup, no push, no BTB/RAS touch.
    `terminal_idx = -1` means no taken record; `pred_target = 0` then (A-3).

    This is the response of the ONE-CYCLE configuration
    (`cfg_l2_enable=False`) and of nothing else: under `cfg_l2_enable` the
    accept leg answers with `BPUProvisionalResp` (§1.8), because a row index
    cannot exist before the allocation that the finalize stage performs.
    """

    valid: bool = False
    hist_full: bool = False
    bb_idx: int = 0  # current BB row idx (post entry-allocation)
    taken_mask: int = 0  # per-record direction, 16 bits
    terminal_idx: int = -1  # first taken record index; -1 = none
    pred_target: int = 0  # terminal target; 0 when terminal_idx = -1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "hist_full": bool(self.hist_full),
            "bb_idx": _u8(self.bb_idx),
            "taken_mask": self.taken_mask & 0xFFFF,
            "terminal_idx": self.terminal_idx,
            "pred_target": _u64(self.pred_target),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUPredictFTResp":
        return cls(
            valid=d.get("valid", False),
            hist_full=d.get("hist_full", False),
            bb_idx=d.get("bb_idx", 0),
            taken_mask=d.get("taken_mask", 0),
            terminal_idx=d.get("terminal_idx", -1),
            pred_target=d.get("pred_target", 0),
        )


#: §1.8 (2A.4' T1): the PROVISIONAL response's "no row index" value.  Named
#: after the model's existing sentinels (`NO_CKPT`, `NO_PRED_TARGET` in
#: `bpred_unit_v2_cl.py`): `-1` is the ABSENCE of a row, never a row number.
NO_BB_IDX = -1


@dataclass
class BPUProvisionalResp:
    """Spec §1.8 / ADR-0049 §6: the provisional response, stage 1 (accept).

    ACCEPTS a window; does not answer it.  Carries the provisional triple
    `(terminal_idx, end_pc, pred_target)` and the window identity only:

      * `bb_idx` is `NO_BB_IDX` — the row is created by the FINALIZE stage, so
        no row index can travel here (plan-set 2026-09-26 §4, ruling S1/S7);
      * no slot fields (`slots_valid`/`slot_size`) for the same reason;
      * `hist_full` is NEVER set on this leg: §3.9 makes pools-short a finalize
        stall, not a predict reject.  `accepted=0` is the bound/ready refusal.

    `in_flight_id` is the BPU-local skid-slot index (§1.8's identity law), not
    a seqnum; nothing may compare or select on it.
    """

    valid: bool = False
    accepted: bool = False
    hist_full: bool = False
    in_flight_id: int = -1
    window_base: int = 0
    bb_idx: int = NO_BB_IDX  # always NO_BB_IDX here: see the docstring
    terminal_idx: int = -1
    end_pc: int = 0
    pred_target: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "accepted": bool(self.accepted),
            "hist_full": bool(self.hist_full),
            "in_flight_id": self.in_flight_id,
            "window_base": _u64(self.window_base),
            "bb_idx": self.bb_idx,  # the sentinel travels UNMASKED
            "terminal_idx": self.terminal_idx,
            "end_pc": _u64(self.end_pc),
            "pred_target": _u64(self.pred_target),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUProvisionalResp":
        return cls(
            valid=d.get("valid", False),
            accepted=d.get("accepted", False),
            hist_full=d.get("hist_full", False),
            in_flight_id=d.get("in_flight_id", -1),
            window_base=d.get("window_base", 0),
            bb_idx=d.get("bb_idx", NO_BB_IDX),
            terminal_idx=d.get("terminal_idx", -1),
            end_pc=d.get("end_pc", 0),
            pred_target=d.get("pred_target", 0),
        )


@dataclass
class BPUFinalizedRecord:
    """Spec §1.8 / ADR-0049 §6: the finalized record, the finalize stage's emit.

    The `FTQInsertReq` shape (`ftq_ctrl_ifc.FTQInsertReq`) minus the `ftq_`
    prefix: BAC inserts it verbatim, and it is the ONLY message allowed to move
    `bacPC`/`bacStatus`/the FTQ.  `bb_idx` is real here, because this message
    is emitted AFTER the allocation — that difference is the design (§1.8).

    Carried, never re-derived: `terminal_idx`/`end_pc`/`pred_target` are the
    window's own provisional triple, stamped verbatim (§3.9 "the triple
    compare", whose RETRY arm is T3).  `seqnum` appears nowhere: §1.8's
    identity law forbids it as an identity or comparison key.
    """

    valid: bool = False
    tid: int = 0
    in_flight_id: int = -1
    bb_idx: int = NO_BB_IDX  # stamped by finalize; NO_BB_IDX = never emitted
    start_pc: int = 0
    end_pc: int = 0
    pred_target: int = 0
    terminal_idx: int = -1  # the provisional triple, carried verbatim
    is_branch: bool = False  # this FT ENDS the BB (>=1 member)
    # ADR-0052 D16 deleted `branch_taken` from this record.  It was exactly
    # `terminal_idx >= 0` -- a third statement of a fact the record already
    # carried -- and the fold moved terminal-ness to BAC's `TermKind`, which BAC
    # forms from `terminal_idx` at the insert.  A record field nobody reads is a
    # licence for a producer and a consumer to disagree.
    window_base: int = 0
    slots_valid: int = 0  # 16-bit member bitmap, ABSOLUTE 2B slots

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "tid": self.tid,
            "in_flight_id": self.in_flight_id,
            # `_u8(None)` raises and `-1` must stay the sentinel (I6 rule).
            "bb_idx": (
                NO_BB_IDX
                if self.bb_idx is None or self.bb_idx < 0
                else _u8(self.bb_idx)
            ),
            "start_pc": _u64(self.start_pc),
            "end_pc": _u64(self.end_pc),
            "pred_target": _u64(self.pred_target),
            "terminal_idx": self.terminal_idx,
            "is_branch": bool(self.is_branch),
            "window_base": _u64(self.window_base),
            "slots_valid": self.slots_valid & 0xFFFF,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUFinalizedRecord":
        return cls(
            valid=d.get("valid", False),
            tid=d.get("tid", 0),
            in_flight_id=d.get("in_flight_id", -1),
            bb_idx=d.get("bb_idx", NO_BB_IDX),
            start_pc=d.get("start_pc", 0),
            end_pc=d.get("end_pc", 0),
            pred_target=d.get("pred_target", 0),
            terminal_idx=d.get("terminal_idx", -1),
            is_branch=d.get("is_branch", False),
            window_base=d.get("window_base", 0),
            slots_valid=d.get("slots_valid", 0),
        )


@dataclass
class BPURetryReqV2:
    """BPU v2 §1.8 / ADR-0049 §6: the RETRY signal, `BPU -> BAC`.

    `{in_flight_id, window_base}` — the payload is exactly §1.8's row and no wider.
    It is the LAST edge of 2A.6 T7b to get a port: §3.9's `RETRY` line names BAC's half
    ("and BAC's younger in-flight window records, §1.8") and BAC §4.6 states what it
    does with it ("BAC restores `lookaheadPC` and discards its younger in-flight window
    records. `bacPC`, the FTQ and committed history are untouched"), but until now the
    message existed only in those two tables.

    Why `window_base` travels even though it is derivable: BAC restores its lookahead PC
    to its OWN committed front (`bacPC`), and §3.9's "retries target the oldest in-flight
    window only" is exactly what makes `start_pc` of that window equal to `bacPC` — a pin
    asserts it, because `_consume_finalized` already requires every finalized record's
    `start_pc` to equal `bacPC`. So `window_base` is not an argument, it is the identity
    the restore is checked against: a retry whose window base does not match the
    committed front means the ordering law broke, and the receiver can say so.
    """

    tid: int = 0
    in_flight_id: int = -1
    window_base: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tid": _u8(self.tid),
            "in_flight_id": self.in_flight_id,
            "window_base": _u64(self.window_base),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPURetryReqV2":
        return cls(
            tid=d.get("tid", 0),
            in_flight_id=d.get("in_flight_id", -1),
            window_base=d.get("window_base", 0),
        )

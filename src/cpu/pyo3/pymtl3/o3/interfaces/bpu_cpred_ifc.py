"""Section 3.8.2 — Conditional Predictor internal interface. Per-entry squash eliminated; replaced by bulk squash_to."""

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
    _u8,
    _u48,
    _u64,
)


@dataclass
class CPredLookupReq:
    """Conditional predictor lookup request."""

    cPred_lookup_req_valid: bool = False  # request valid
    cPred_lookup_pc: int = 0  # program counter (AddrWidth)
    cPred_lookup_tid: int = 0  # thread ID
    # ADR-0042 (2026-09-11): uncond/return/indirect/BTB-miss branches leave the GHR unchanged; carries uncond-ness for gshare.
    cPred_lookup_uncond: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_lookup_req_valid": bool(self.cPred_lookup_req_valid),
            "cPred_lookup_pc": _u64(self.cPred_lookup_pc),
            "cPred_lookup_tid": self.cPred_lookup_tid,
            "cPred_lookup_uncond": bool(self.cPred_lookup_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredLookupReq":
        return cls(
            cPred_lookup_req_valid=d.get("cPred_lookup_req_valid", False),
            cPred_lookup_pc=d.get("cPred_lookup_pc", 0),
            cPred_lookup_tid=d.get("cPred_lookup_tid", 0),
            cPred_lookup_uncond=d.get("cPred_lookup_uncond", False),
        )


@dataclass
class CPredLookupResp:
    """Conditional predictor lookup response."""

    cPred_lookup_taken: bool = False  # predicted taken
    cPred_lookup_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_lookup_taken": bool(self.cPred_lookup_taken),
            "cPred_lookup_bb_idx": _u8(self.cPred_lookup_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredLookupResp":
        return cls(
            cPred_lookup_taken=d.get("cPred_lookup_taken", False),
            cPred_lookup_bb_idx=d.get("cPred_lookup_bb_idx", 0),
        )


@dataclass
class CPredUpdateHistReq:
    """Conditional predictor update history request."""

    cPred_update_hist_valid: bool = False  # update valid
    cPred_update_hist_pc: int = 0  # program counter (AddrWidth)
    cPred_update_hist_tid: int = 0  # thread ID
    cPred_update_hist_uncond: bool = False  # unconditional branch
    cPred_update_hist_taken: bool = False  # branch taken
    cPred_update_hist_target: int = 0  # branch target (AddrWidth)
    cPred_update_hist_bb_idx: int = 0  # basic block index

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_update_hist_valid": bool(self.cPred_update_hist_valid),
            "cPred_update_hist_pc": _u64(self.cPred_update_hist_pc),
            "cPred_update_hist_tid": self.cPred_update_hist_tid,
            "cPred_update_hist_uncond": bool(self.cPred_update_hist_uncond),
            "cPred_update_hist_taken": bool(self.cPred_update_hist_taken),
            "cPred_update_hist_target": _u64(self.cPred_update_hist_target),
            "cPred_update_hist_bb_idx": _u8(self.cPred_update_hist_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredUpdateHistReq":
        return cls(
            cPred_update_hist_valid=d.get("cPred_update_hist_valid", False),
            cPred_update_hist_pc=d.get("cPred_update_hist_pc", 0),
            cPred_update_hist_tid=d.get("cPred_update_hist_tid", 0),
            cPred_update_hist_uncond=d.get("cPred_update_hist_uncond", False),
            cPred_update_hist_taken=d.get("cPred_update_hist_taken", False),
            cPred_update_hist_target=d.get("cPred_update_hist_target", 0),
            cPred_update_hist_bb_idx=d.get("cPred_update_hist_bb_idx", 0),
        )


@dataclass
class CPredTrainReq:
    """Conditional predictor training request."""

    cPred_train_valid: bool = False  # train valid
    cPred_train_pc: int = 0  # program counter (AddrWidth)
    cPred_train_tid: int = 0  # thread ID
    cPred_train_taken: bool = False  # actual taken outcome
    cPred_train_bb_idx: int = 0  # basic block index
    cPred_train_squashed: bool = False  # squashed flag
    cPred_train_target: int = 0  # branch target (AddrWidth)
    # When False, only the counter table is trained; GHR/path history are NOT
    # replayed.  Used by BPredUnitCL for commit-time update of an entry that
    # was already corrected by a squash in a previous cycle.
    cPred_train_update_ghr: bool = True
    # M1 (plan-set 2026-09-03 residual #2): the corrected conditional branch had
    # NO predict-time cpred lookup (a BTB-miss conditional; the decode-time
    # type-2 placeholder is DELETED, the resolve-time type=1 corrective owns
    # the promotion).  This flag makes the no-lookup
    # identity cross the BPU->gshare boundary EXPLICITLY, replacing gshare's
    # "checkpoint row invalid" proxy (dead since P3 record-all-idxs / ADR-0015
    # promote-in-place, which leave a live inherited row -> chkpt_valid=True).
    # It carries one consistent meaning — "the corrective-squash half owns this
    # branch's direction-counter update" — giving <=1 counter update per
    # occurrence across the squash and commit halves:
    #   * on a squashed train (squashed=True): the counter is updated iff True
    #     (the no-lookup counter-train, now reachable);
    #   * on a commit train (squashed=False): the counter is skipped iff True
    #     (the squash already trained it), released/GHR replay still happen.
    # A real BTB-hit conditional always has this False (its commit half owns the
    # counter), so the P1 lrsc-vv amendment path is unchanged.  Set by BPredUnit
    # from hist-row provenance (condOwnAlloc==False, or promoted-pc != owner-pc).
    # NOTE (2026-09-05 grill decision): gshare's counter training is now routed
    # UNIFORMLY by GshareCL cfg_train_mode ("squash" default = the squash arm
    # always trains, the commit arm never; "commit" = mirrored).  The
    # iff/skipped routing described above is superseded; this flag is retained
    # as hist-row bookkeeping only and no longer steers the counter update.
    cPred_train_no_lookup: bool = False
    # ADR-0023 resolve-time promotion (2026-09-10): an EXPLICIT restore GHR for
    # the squashed train.  Set ONLY on the promotion path (a no-lookup
    # branch found TAKEN that allocates its own new row with condBbIdx=-1 —
    # no checkpoint of its own).  The value is the DIRECT BB-start GHR read
    # from the current BB row's checkpoint (the store-time advanced value, so
    # NO reconstruction/shift is needed — ADR-0023 point 4).  When
    # restore_valid is False (the owner path and all other trains), gshare's
    # checkpoint-restore arm behaves exactly as before.
    cPred_train_restore_ghr: int = 0
    cPred_train_restore_valid: bool = False
    # ADR-0042 (2026-09-11): uncond/return/indirect/BTB-miss branches leave the GHR unchanged, so the train GHR replay in _do_train must be skipped for them.
    cPred_train_uncond: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_train_valid": bool(self.cPred_train_valid),
            "cPred_train_pc": _u64(self.cPred_train_pc),
            "cPred_train_tid": self.cPred_train_tid,
            "cPred_train_taken": bool(self.cPred_train_taken),
            "cPred_train_bb_idx": _u8(self.cPred_train_bb_idx),
            "cPred_train_squashed": bool(self.cPred_train_squashed),
            "cPred_train_target": _u64(self.cPred_train_target),
            "cPred_train_update_ghr": bool(self.cPred_train_update_ghr),
            "cPred_train_no_lookup": bool(self.cPred_train_no_lookup),
            "cPred_train_restore_ghr": _u64(self.cPred_train_restore_ghr),
            "cPred_train_restore_valid": bool(self.cPred_train_restore_valid),
            "cPred_train_uncond": bool(self.cPred_train_uncond),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredTrainReq":
        return cls(
            cPred_train_valid=d.get("cPred_train_valid", False),
            cPred_train_pc=d.get("cPred_train_pc", 0),
            cPred_train_tid=d.get("cPred_train_tid", 0),
            cPred_train_taken=d.get("cPred_train_taken", False),
            cPred_train_bb_idx=d.get("cPred_train_bb_idx", 0),
            cPred_train_squashed=d.get("cPred_train_squashed", False),
            cPred_train_target=d.get("cPred_train_target", 0),
            cPred_train_update_ghr=d.get("cPred_train_update_ghr", True),
            cPred_train_no_lookup=d.get("cPred_train_no_lookup", False),
            cPred_train_restore_ghr=d.get("cPred_train_restore_ghr", 0),
            cPred_train_restore_valid=d.get(
                "cPred_train_restore_valid", False
            ),
            cPred_train_uncond=d.get("cPred_train_uncond", False),
        )


@dataclass
class CPredSquashToReq:
    """Conditional predictor bulk squash_to request."""

    cPred_squash_to_valid: bool = False  # squash_to valid
    cPred_squash_to_tid: int = 0  # thread ID
    cPred_squash_to_bb_idx: int = -1  # basic block index anchor
    cPred_squash_to_clone: bool = (
        False  # Clone mode: read checkpoint at bb_idx, insert copy after it
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cPred_squash_to_valid": bool(self.cPred_squash_to_valid),
            "cPred_squash_to_tid": self.cPred_squash_to_tid,
            "cPred_squash_to_bb_idx": self.cPred_squash_to_bb_idx & 0xFF,
            "cPred_squash_to_clone": bool(self.cPred_squash_to_clone),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CPredSquashToReq":
        return cls(
            cPred_squash_to_valid=d.get("cPred_squash_to_valid", False),
            cPred_squash_to_tid=d.get("cPred_squash_to_tid", 0),
            cPred_squash_to_bb_idx=d.get("cPred_squash_to_bb_idx", -1),
            cPred_squash_to_clone=d.get("cPred_squash_to_clone", False),
        )

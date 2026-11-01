"""BPU squash request interface (Section 8.4).

Decoupled frontend with requiresBTBHit=true (RISC-V).
Merged interface: squash_req combines corrective/simple squash with
bulk history squash_to via the bb_idx field.
Omitted per spec: bpu_squash_from_commit (statistics-only, no functional effect).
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
    _u8,
    _u64,
)


@dataclass
class BPUSquashReq:
    """BPU squash request (merged corrective/simple + history squash).

    bb_idx semantics (the squash's FLUSH POINT — never the live
    in-flight row; BAC validates it in `_anchor_or_fail` before the
    request reaches this port, and an absent, negative, or unreachable
    value FAILS the run):
      - type=1 (corrective): bb_idx = mispredicted branch's bb_idx.
        BPU does squash_to(bb_idx) on all sub-predictor SRAMs, which
        restores state to the mispredicted branch's checkpoint (subsuming
        the bulk history squash), then corrects the entry at bb_idx.
      - type=0 (simple/bulk): bb_idx = the row of the FT that contains
        the correcting branch / resume PC. Commit origin: the `bc_bb_idx`
        latch, latch-only. Decode origin: the stamped `dec_bpu_bb_idx`
        when it names a live row, else the FTQ entry covering the branch
        PC via `ftq_bb_idx_covering`, else FAIL. BPU does
        squash_to(bb_idx), freeing rows strictly younger than the anchor
        (the anchor's own row survives).
        NEVER `BPU.cur_bb_idx` (the list tail), NEVER an FTQ head/oldest
        row (`ftq_anchor_idx` / `get_oldest_bpu_anchor` — that anchor role
        is retired and has no BAC caller), and NEVER `bc_commit_bb_idx`
        (the commit walk signal, not a squash anchor).
    NOTE: the former `type=2` (placeholder) squash is DELETED — only
    `type=0` (simple/bulk) and `type=1` (corrective) exist
    (`bpred_unit_v2_cl.py` SQUASH_TYPE_BULK/SQUASH_TYPE_CORRECTIVE).  A
    BTB-missed conditional allocates NO decode-time row; it shares the lead
    row and the resolve-time type=1 corrective owns the promotion.
    """

    bpu_squash_valid: bool = False  # squash valid
    bpu_squash_type: int = 0  # 0=simple/bulk, 1=corrective (type=2 deleted)
    bpu_squash_bb_idx: int = (
        0  # For type=0: flush-point row (commit latch, or decode stamp else
        # covering row). For type=1: mispredicted branch bb_idx
    )
    bpu_squash_tid: int = 0  # thread ID
    bpu_squash_pc: int = (
        0  # Mispredicted branch PC (corrective) or squash redirect PC (simple)
    )
    bpu_squash_target: int = (
        0  # Corrected target, AddrWidth=64 (valid only when type=1)
    )
    bpu_squash_taken: bool = False  # Actual direction (valid only when type=1)

    # --- Corrective-squash branch class metadata (LIVE) ---
    # (Header corrected 2026-09-22: it read "Type=2 (PlaceholderOnly) fields",
    # but type=2 is deleted.  These four ARE live -- the corrective path feeds
    # them to the BTB install, `bpred_unit_v2_cl.py` `_do_btb_install`.)
    bpu_squash_branch_type: int = 0  # BranchType enum (3 bits)
    bpu_squash_is_call: bool = False  # Is call instruction
    bpu_squash_is_uncond: bool = False  # Is unconditional branch
    bpu_squash_inst_size: int = 1  # 1=32-bit (4 bytes), 0=16-bit (2 bytes)
    # NOTE (plan-set 2026-09-24 §"RESOLVED (2026-09-25 grill)" ruling 4): the
    # former `bpu_squash_btb_miss` field is DELETED.  It was plumbed for the
    # withdrawn "corrective BTB update policy" promote gate (GRILL CONSENSUS
    # item 2), which the 2026-09-25 grill superseded; the field had no producer
    # (no predict-time BTB-residency source reaches either squash origin) and
    # no consumer, so it was a dead bit on the squash contract.

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_squash_valid": bool(self.bpu_squash_valid),
            "bpu_squash_type": self.bpu_squash_type & 0x3,
            "bpu_squash_bb_idx": _u8(self.bpu_squash_bb_idx),
            "bpu_squash_tid": self.bpu_squash_tid,
            "bpu_squash_pc": _u64(self.bpu_squash_pc),
            "bpu_squash_target": _u64(self.bpu_squash_target),
            "bpu_squash_taken": bool(self.bpu_squash_taken),
            "bpu_squash_branch_type": self.bpu_squash_branch_type & 0x7,
            "bpu_squash_is_call": bool(self.bpu_squash_is_call),
            "bpu_squash_is_uncond": bool(self.bpu_squash_is_uncond),
            "bpu_squash_inst_size": bool(self.bpu_squash_inst_size),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUSquashReq":
        return cls(
            bpu_squash_valid=d.get("bpu_squash_valid", False),
            bpu_squash_type=d.get("bpu_squash_type", 0),
            bpu_squash_bb_idx=d.get("bpu_squash_bb_idx", 0),
            bpu_squash_tid=d.get("bpu_squash_tid", 0),
            bpu_squash_pc=d.get("bpu_squash_pc", 0),
            bpu_squash_target=d.get("bpu_squash_target", 0),
            bpu_squash_taken=d.get("bpu_squash_taken", False),
            bpu_squash_branch_type=d.get("bpu_squash_branch_type", 0),
            bpu_squash_is_call=d.get("bpu_squash_is_call", False),
            bpu_squash_is_uncond=d.get("bpu_squash_is_uncond", False),
            bpu_squash_inst_size=d.get("bpu_squash_inst_size", 1),
        )


@dataclass
class BPUSquashResp:
    """BPU squash response — echoes the anchor bb_idx for a corrective squash."""

    bpu_squash_resp_valid: bool = False  # Response valid
    bpu_squash_resp_bb_idx: int = -1  # corrective anchor bb_idx (-1 = none)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bpu_squash_resp_valid": bool(self.bpu_squash_resp_valid),
            "bpu_squash_resp_bb_idx": _u8(self.bpu_squash_resp_bb_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "BPUSquashResp":
        return cls(
            bpu_squash_resp_valid=d.get("bpu_squash_resp_valid", False),
            bpu_squash_resp_bb_idx=d.get("bpu_squash_resp_bb_idx", -1),
        )


# Alias kept for models that still import the historical squash_to request
# type.  (The former note here claimed `BPUSquashReq` carries an
# `oldest_anchor` field that subsumes this interface -- that field does not
# exist anywhere in the model, and the note was removed 2026-09-22.)
BPUSquashToReq = BPUSquashReq

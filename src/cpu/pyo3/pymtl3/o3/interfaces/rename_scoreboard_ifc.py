"""Rename ↔ Scoreboard per-slot interfaces.

Spec reference: Scoreboard_Block_Spec.md §1.1 (unsetReg, setRegSquash),
§1.2 (getReg), §2.2 (pending_unset, pending_sq_set).

Per spec §2.2, pending slots are positional:
  - pending_unset:  slot = i * MaxDestRegs + d,  i ∈ [0, MaxRenameWidth), d ∈ [0, MaxDestRegs)
  - pending_sq_set: slot = s * MaxDestRegs + d,  s ∈ [0, SquashWidth),    d ∈ [0, MaxDestRegs)
  - getReg:         slot = i * MaxSrcRegs + s,   i ∈ [0, MaxRenameWidth), s ∈ [0, MaxSrcRegs)

One CalleeIfcCL method per (caller, slot) pair — matching the PhysRegFile
per-port pattern. The vectorized dataclasses in rename_scoreboard_vec_ifc.py
remain as the caller-side bundle (consumed by Rename); the Scoreboard itself
consumes per-slot CalleeIfcCL calls.
"""

from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
)

from .types import PhysRegId


@dataclass
class SBUnsetReq:
    """Per-slot Rename → Scoreboard unset request (Spec §1.1, §2.2).

    Marks a freshly allocated destination physical register busy.
    Slot = i * MaxDestRegs + d (i = Rename inst index, d = dest index).

    Fields:
        valid:     asserted when this slot carries a valid unset request.
        phys_reg:  newly allocated destination physical register. The
                   Scoreboard uses phys_reg.flat_index to address the bit.
    """

    valid: bool = False
    phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "phys_reg": self.phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SBUnsetReq":
        return cls(
            valid=d.get("valid", False),
            phys_reg=PhysRegId.from_dict(d.get("phys_reg", PhysRegId().to_dict())),
        )


@dataclass
class SBQueryReq:
    """Per-slot Rename → Scoreboard readiness query request (Spec §1.2, §2.2).

    Slot = i * MaxSrcRegs + s (i = Rename inst index, s = source index).

    Fields:
        valid:     asserted when this slot carries a valid query.
        phys_reg:  source physical register whose readiness is queried.
    """

    valid: bool = False
    phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "phys_reg": self.phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SBQueryReq":
        return cls(
            valid=d.get("valid", False),
            phys_reg=PhysRegId.from_dict(d.get("phys_reg", PhysRegId().to_dict())),
        )


@dataclass
class SBQueryResp:
    """Per-slot Scoreboard → Rename readiness response (Spec §1.2).

    Returns 1 if the register is ready, 0 if busy (Spec §3.4):
        ready = (state[idx] | sq_bypass) & ~unset_bypass

    Fields:
        ready:  readiness bit. True = ready, False = busy.
    """

    ready: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {"ready": bool(self.ready)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SBQueryResp":
        return cls(ready=d.get("ready", False))


@dataclass
class SBSetSquashReq:
    """Per-slot Rename → Scoreboard squash-recovery set request (Spec §1.1, §2.2).

    Restores readiness for a rolled-back speculative mapping.
    Slot = s * MaxDestRegs + d (s = Squash slot, d = dest index).

    Caller MUST filter out renameable registers and assert setRegSquash only
    for non-serializing fixed-mapping registers (Spec §1.1).

    Fields:
        valid:     asserted when this slot carries a valid squash-set request.
        phys_reg:  squashed instruction's newPhysReg (mapping being undone).
    """

    valid: bool = False
    phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "phys_reg": self.phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SBSetSquashReq":
        return cls(
            valid=d.get("valid", False),
            phys_reg=PhysRegId.from_dict(d.get("phys_reg", PhysRegId().to_dict())),
        )


@dataclass
class SBSetProducerReq:
    """Per-slot Dispatch → Scoreboard setProducer request (ADR 0033 §2, §11).

    After IQ allocation returns the local index, Dispatch computes the
    producer's global IQ ID (cluster_base + local_index) and writes it to
    the Scoreboard via the pending_set_producer buffer. Slot indexing
    mirrors pending_unset (slot = i * MaxDestRegs + d).

    Fields:
        valid:              asserted when this slot carries a valid setProducer.
        flat_index:         destination physical register's flat index.
        producer_global_id: global IQ entry ID of the producing instruction
                            (cluster_base + local_index; see ADR 0033 §1).
    """

    valid: bool = False
    flat_index: int = 0
    producer_global_id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "flat_index": int(self.flat_index),
            "producer_global_id": int(self.producer_global_id),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SBSetProducerReq":
        return cls(
            valid=d.get("valid", False),
            flat_index=d.get("flat_index", 0),
            producer_global_id=d.get("producer_global_id", 0),
        )


# ---------------------------------------------------------------------------
# Backwards-compatibility aliases for the legacy scalar names. New code should
# use the per-slot dataclasses (SBUnsetReq, SBQueryReq, SBQueryResp,
# SBSetSquashReq) directly. The legacy RenameScoreboardUnsetReq etc. were
# scalar (single-slot) variants used before the per-slot refactor.
# ---------------------------------------------------------------------------
RenameScoreboardUnsetReq = SBUnsetReq
RenameScoreboardQueryReq = SBQueryReq
RenameScoreboardQueryResp = SBQueryResp
# Note: legacy RenameScoreboardSetReq bundled sb_set + sq_sb_set in one record.
# The per-slot refactor splits them: SBSetReq (WB-side, in wb_scoreboard_ifc.py)
# and SBSetSquashReq (Rename-side squash). The alias maps to the squash variant.
RenameScoreboardSetReq = SBSetSquashReq

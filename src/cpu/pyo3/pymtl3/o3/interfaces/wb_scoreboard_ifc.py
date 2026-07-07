"""WB → Scoreboard per-slot set request interface.

Spec reference: Scoreboard_Block_Spec.md §1.1 (setReg), §2.2 (pending_wb_set).

Per spec §2.2, pending slots are positional: slot = wb_slot * MaxDestRegs + d.
One SBSetReq record per slot; the CL Scoreboard consumes one CalleeIfcCL
`setReg_<w>_<d>` method per (wb_slot, d) pair.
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
class SBSetReq:
    """Per-slot Writeback → Scoreboard set request (Spec §1.1, §2.2).

    Fields:
        valid:     asserted when this slot carries a valid set request.
        phys_reg:  destination physical register being marked ready. The
                   Scoreboard uses phys_reg.flat_index to address the
                   state_regScoreBoard bit (Spec §2.1, §3.2).

    Slot indexing (Spec §2.2): slot = wb_slot * MaxDestRegs + d, where
    wb_slot ∈ [0, WritebackWidth) and d ∈ [0, MaxDestRegs).
    """

    valid: bool = False
    phys_reg: PhysRegId = field(default_factory=PhysRegId)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "phys_reg": self.phys_reg.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "SBSetReq":
        return cls(
            valid=d.get("valid", False),
            phys_reg=PhysRegId.from_dict(d.get("phys_reg", PhysRegId().to_dict())),
        )


# Backwards-compatibility alias for the legacy scalar name used by callers
# that have not yet migrated to the per-slot pattern. New code should use
# SBSetReq directly.
WBToScoreboardReq = SBSetReq

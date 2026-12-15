"""WB → Scoreboard per-slot set request interface.

Spec reference: Scoreboard_Block_Spec.md §1.1 (setReg), §2.2 (pending_wb_set).

ADR-0057 §7: pending_wb_set is partitioned PER REGISTER CLASS, each
partition sized at the class's production peak (SbWbSetPeak_<class>).
A set request is routed to its class's partition by the flat-index
range of its phys_reg; the legacy positional slot formula
(wb_slot * MaxDestRegs + d) survives only as the (wb_slot, d) element
indexing of the setReg interface array. One SBSetReq record per slot;
the CL Scoreboard consumes one CalleeIfcCL `setReg[w][d]` element per
(wb_slot, d) pair, plus the two bundle ports (wb_set_req /
wb_set_req_from_lsq) the producers actually fire.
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

    Slot indexing (Spec §2.2, ADR-0057 §7): a request occupies the
    first free slot of its register class's partition within
    pending_wb_set; the partition base/size are the Scoreboard's
    cfg_wb_seg_base / cfg_wb_seg_size tables.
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

"""Dispatch → IQ insert request dataclass (IQ grilling 2026-07-09).

The IQ receives dispatched instructions from IEW Dispatch via this bundle.
The IQ parent routes to the correct cluster IQ by op_class.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..params import O3Params as P
from .inst_snapshot_ifc import InstSnapshot
from .types import PhysRegId


@dataclass
class IQDispatchReq:
    """Dispatch → IQ insert request (metadata for one instruction).

    Fields:
        inst:             InstSnapshot of the instruction (carries seqnum,
                          tid, op_class, src/dest reg specs, and the pyisa
                          back-reference FUPool's compute() delegates to).
                          Stored in the IQ entry, passed to ReadOperand at issue.
        phys_src_reg:     Physical source register IDs (MaxSrcRegs entries).
                          Used to build dependGraph entries for not-ready sources.
        phys_dest_reg:    Physical destination register IDs (MaxDestRegs entries).
                          Used to register this instruction as a producer.
        ready_src_idx:    From Rename: True if source register s is already ready.
                          Populates the IQ's regScoreboard shadow at dispatch.
        is_load:          True for LSU_* load-type ops → MemIQ with LDA.
        is_store:         True for LSU_* store-type ops → MemIQ with STA+STD.
    """
    inst: Optional[InstSnapshot] = None
    num_src_regs: int = 0              # actual number of source regs
    num_dest_regs: int = 0             # actual number of dest regs
    phys_src_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId() for _ in range(P.MaxSrcRegs)]
    )
    phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId() for _ in range(P.MaxDestRegs)]
    )
    ready_src_idx: List[bool] = field(
        default_factory=lambda: [False for _ in range(P.MaxSrcRegs)]
    )
    is_load: bool = False
    is_store: bool = False
    # rv64ua: memory classification for the MemIQ entry-type split (ADR 0024 D3).
    is_atomic: bool = False  # AMO -> primary AMO uop (LDA-lifecycle) + STD
    is_sc: bool = False  # SC  -> primary SC uop (LDA-lifecycle) + STD
    is_non_speculative: bool = False  # Non-speculative: wait for commit head
    lq_idx: int = -1   # allocated LQ entry index (for LDA/STA load ops)
    sq_idx: int = -1   # allocated SQ entry index (for STA/STD store ops)
    # ADR 0033 §4: counter of distinct not-ready producers for this entry.
    # Initialized to 0 by Dispatch before iq_dispatch, incremented by each
    # iq_set_dependency call (via IQ parent's increment_src_count on the
    # consumer's entry). Entry becomes ready-eligible when count reaches 0.
    pending_src_count: int = 0
    # ADR 0034: SRE (Squash Range Entry) ID assigned by the IQ parent at
    # dispatch time. Identifies which speculation epoch this instruction
    # belongs to. Stored in the IQ entry and used for the dynamic issue-time
    # squash check against the SRE shadow.
    sre_id: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "inst": None,
            "num_src_regs": self.num_src_regs,
            "num_dest_regs": self.num_dest_regs,
            "phys_src_reg": [r.to_dict() for r in self.phys_src_reg],
            "phys_dest_reg": [r.to_dict() for r in self.phys_dest_reg],
            "ready_src_idx": [bool(v) for v in self.ready_src_idx],
            "is_load": bool(self.is_load),
            "is_store": bool(self.is_store),
            "is_atomic": bool(self.is_atomic),
            "is_sc": bool(self.is_sc),
            "is_non_speculative": bool(self.is_non_speculative),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "IQDispatchReq":
        return cls(
            inst=d.get("inst", None),
            num_src_regs=d.get("num_src_regs", 0),
            num_dest_regs=d.get("num_dest_regs", 0),
            phys_src_reg=[PhysRegId.from_dict(r) for r in d.get("phys_src_reg", [])],
            phys_dest_reg=[PhysRegId.from_dict(r) for r in d.get("phys_dest_reg", [])],
            ready_src_idx=d.get("ready_src_idx", []),
            is_load=d.get("is_load", False),
            is_store=d.get("is_store", False),
            is_atomic=d.get("is_atomic", False),
            is_sc=d.get("is_sc", False),
            is_non_speculative=d.get("is_non_speculative", False),
        )


@dataclass
class PendingIssueOp:
    """One buffered IQ issue op (@update_once -> @update_ff).

    Run-able R-3 (B.3): replaces the per-cluster pending_issues
    dict rows - {"idx", "inst"} in the Int family, {"idx",
    "uop_type"} in MemIQ - with one typed record. Each cluster
    fills only its own arm (inst for the Int family, uop_type
    for MemIQ) and reads only that arm.
    """

    idx: int = 0
    inst: Optional[InstSnapshot] = None
    uop_type: Optional[str] = None

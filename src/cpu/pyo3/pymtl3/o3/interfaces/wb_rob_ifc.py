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
from .types import (
    FaultInfo,
    PhysRegId,
    RegId,
    TrapUpdateSet,
    _u48,
    _u64,
)


@dataclass
class WBToROBUpdate:
    """WB → ROB update (Section 3.3.22)"""

    wb_rob_update_valid: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    wb_rob_update_seqnum: List[int] = field(
        default_factory=lambda: [0] * P.MaxWidth
    )
    # P1 (plan-set 2026-09-05): ROB slot index + thread id per slot. The ROB
    # matches WB updates on (tid, rob_idx) equality; seqnum stays populated
    # as a diagnostic/trace payload.
    wb_rob_update_rob_idx: List[int] = field(
        default_factory=lambda: [0] * P.MaxWidth
    )
    wb_rob_update_tid: List[int] = field(
        default_factory=lambda: [0] * P.MaxWidth
    )
    wb_rob_update_dest_reg: List[List[PhysRegId]] = field(
        default_factory=lambda: [
            [PhysRegId()] * P.MaxDestRegs for _ in range(P.MaxWidth)
        ]
    )
    wb_rob_update_result: List[List[int]] = field(
        default_factory=lambda: [
            [0] * P.MaxDestRegs for _ in range(P.MaxWidth)
        ]
    )
    wb_rob_update_fault: List[FaultInfo] = field(
        default_factory=lambda: [FaultInfo() for _ in range(P.MaxWidth)]
    )
    wb_rob_update_set_completed: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    wb_rob_update_set_can_commit: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    wb_rob_update_branch_taken: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    wb_rob_update_branch_mispredict: List[bool] = field(
        default_factory=lambda: [False] * P.MaxWidth
    )
    wb_rob_update_effective_addr: List[int] = field(
        default_factory=lambda: [0] * P.MaxWidth
    )
    wb_rob_update_misc_reg_val: List[List[int]] = field(
        default_factory=lambda: [
            [0] * P.MaxMiscRegs for _ in range(P.MaxWidth)
        ]
    )
    # D9: per-slot fflags dest value — the renamed fflags composite
    # (fcsr = frm[7:5]|fflags[4:0], 8-bit) written by a completing
    # instruction's fflags dest. Mirrors dest_misc_reg_val; stored in
    # ROBEntry.dest_fflags_val (ADR 0050: retire-time record; the
    # committed value is read via the arch-map mapped read, no CSRFile
    # commit write).
    wb_rob_update_fflags_val: List[int] = field(
        default_factory=lambda: [0] * P.MaxWidth
    )
    # ADR 0040 §4 (FINAL DESIGN 2026-08-21): per-slot per-CSR trap/return
    # update set carried from the FUCompleteBundle (F2: the fixed-shape
    # TrapUpdateSet record replaces the dict form).
    # WriteBack copies bundle.trap_updates here; the ROB stores it on the
    # entry (Mechanism 1) / the shared per-thread fault slot (Mechanism 2);
    # Commit applies it at the head via csr_file.trap_write. None = none.
    wb_rob_update_trap_updates: List[Optional[TrapUpdateSet]] = field(
        default_factory=lambda: [None] * P.MaxWidth
    )
    wb_rob_update_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "wb_rob_update_valid": [bool(v) for v in self.wb_rob_update_valid],
            "wb_rob_update_seqnum": [
                _u48(v) for v in self.wb_rob_update_seqnum
            ],
            "wb_rob_update_rob_idx": [
                int(v) for v in self.wb_rob_update_rob_idx
            ],
            "wb_rob_update_tid": [int(v) for v in self.wb_rob_update_tid],
            "wb_rob_update_dest_reg": [
                [r.to_dict() for r in regs]
                for regs in self.wb_rob_update_dest_reg
            ],
            "wb_rob_update_result": [
                [_u64(v) for v in row] for row in self.wb_rob_update_result
            ],
            "wb_rob_update_fault": [
                f.to_dict() for f in self.wb_rob_update_fault
            ],
            "wb_rob_update_set_completed": [
                bool(v) for v in self.wb_rob_update_set_completed
            ],
            "wb_rob_update_set_can_commit": [
                bool(v) for v in self.wb_rob_update_set_can_commit
            ],
            "wb_rob_update_branch_taken": [
                bool(v) for v in self.wb_rob_update_branch_taken
            ],
            "wb_rob_update_branch_mispredict": [
                bool(v) for v in self.wb_rob_update_branch_mispredict
            ],
            "wb_rob_update_effective_addr": [
                _u64(v) for v in self.wb_rob_update_effective_addr
            ],
            "wb_rob_update_misc_reg_val": [
                [_u64(v) for v in row]
                for row in self.wb_rob_update_misc_reg_val
            ],
            "wb_rob_update_fflags_val": [
                _u64(v) for v in self.wb_rob_update_fflags_val
            ],
            "wb_rob_update_trap_updates": [
                (v.to_dict() if v is not None else None)
                for v in self.wb_rob_update_trap_updates
            ],
            "wb_rob_update_size": self.wb_rob_update_size,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "WBToROBUpdate":
        return cls(
            wb_rob_update_valid=d.get(
                "wb_rob_update_valid", [False] * P.MaxWidth
            ),
            wb_rob_update_seqnum=d.get(
                "wb_rob_update_seqnum", [0] * P.MaxWidth
            ),
            wb_rob_update_rob_idx=d.get(
                "wb_rob_update_rob_idx", [0] * P.MaxWidth
            ),
            wb_rob_update_tid=d.get("wb_rob_update_tid", [0] * P.MaxWidth),
            wb_rob_update_dest_reg=[
                [PhysRegId.from_dict(r) for r in regs]
                for regs in d.get(
                    "wb_rob_update_dest_reg",
                    [
                        [PhysRegId().to_dict()] * P.MaxDestRegs
                        for _ in range(P.MaxWidth)
                    ],
                )
            ],
            wb_rob_update_result=d.get(
                "wb_rob_update_result",
                [[0] * P.MaxDestRegs for _ in range(P.MaxWidth)],
            ),
            wb_rob_update_fault=[
                FaultInfo.from_dict(f)
                for f in d.get(
                    "wb_rob_update_fault",
                    [FaultInfo().to_dict() for _ in range(P.MaxWidth)],
                )
            ],
            wb_rob_update_set_completed=d.get(
                "wb_rob_update_set_completed", [False] * P.MaxWidth
            ),
            wb_rob_update_set_can_commit=d.get(
                "wb_rob_update_set_can_commit", [False] * P.MaxWidth
            ),
            wb_rob_update_branch_taken=d.get(
                "wb_rob_update_branch_taken", [False] * P.MaxWidth
            ),
            wb_rob_update_branch_mispredict=d.get(
                "wb_rob_update_branch_mispredict", [False] * P.MaxWidth
            ),
            wb_rob_update_effective_addr=d.get(
                "wb_rob_update_effective_addr", [0] * P.MaxWidth
            ),
            wb_rob_update_misc_reg_val=d.get(
                "wb_rob_update_misc_reg_val",
                [[0] * P.MaxMiscRegs for _ in range(P.MaxWidth)],
            ),
            wb_rob_update_fflags_val=d.get(
                "wb_rob_update_fflags_val", [0] * P.MaxWidth
            ),
            wb_rob_update_trap_updates=[
                (
                    TrapUpdateSet.from_dict(v)
                    if v is not None
                    else None
                )
                for v in d.get(
                    "wb_rob_update_trap_updates", [None] * P.MaxWidth
                )
            ],
            wb_rob_update_size=d.get("wb_rob_update_size", 0),
        )

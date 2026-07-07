"""FUPool → WriteBack completion bundle interface.

Spec reference: FUPool_Block_Spec.md §1.2 (fu_complete), §1.3 (ro_inst_executed).
ADR 0014: Completion overflow FIFO lives in WriteBack (not FUPool) — FUPool
fires all completions per cycle without internal buffering.

The fu_complete CallerIfcCL takes a FUCompleteBundle dataclass. Each field
corresponds to a signal in the spec §1.2 table. The bundle is the single
completion output port from FUPool to WriteBack (ADR 0009).

pyisa ADR 0002 refinement (2026-07-05):
  - trap_detect/trap_type/trap_cause REMOVED (unconditional trap TYPE comes
    from op_class read by Commit from the Instruction object).
  - fault_detect/fault_type ADDED (operand-dependent faults from compute()).
  - branch_mispredict ADDED (FUPool Branch cluster compares actual vs. predicted).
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


@dataclass
class FUDestResult:
    """Per-destination result entry (Spec §1.2 fu_complete_result_data).

    Each destination register of a completing instruction carries its own
    {valid, data} pair. For single-dest instructions, only result_data[0]
    is valid. For multi-dest (AMO, branch-with-link), multiple entries valid.

    Fields:
        valid:  asserted when this dest slot carries a valid result.
        data:   the result value to write to PhysRegFile[dest_phys_reg].
    """
    valid: bool = False
    data: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"valid": bool(self.valid), "data": int(self.data)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FUDestResult":
        return cls(valid=d.get("valid", False), data=d.get("data", 0))


@dataclass
class FUCompleteBundle:
    """FUPool → WriteBack completion bundle (Spec §1.2, ADR 0009/0014).

    FUPool fires this bundle via the fu_complete CallerIfcCL when an FU's
    shift-register reaches completion (tail stage shifts out). WriteBack
    CAMs its in-flight table for the matching seqnum, writes result_data
    to PhysRegFile, and signals IQ via wb_wake_seqnum.

    Fields:
        valid:            completion valid (FU finished compute).
        seqnum:           SeqNum of completing instruction (CAM key).
        squashed:         squashed-bypass flag (pyisa ADR 0002). When True,
                          WriteBack skips PhysRegFile write but still calls
                          wakeDependents.
        result_data:      arrayed per-dest results (MaxDestRegs entries).
        dest_count:       number of valid result_data entries.
        eff_addr:         effective address (Mem cluster only; zero otherwise).
        fault_detect:     operand-dependent fault detected by compute().
        fault_type:       fault category enum (valid when fault_detect=True).
        branch_taken:     actual branch direction (Branch cluster only).
        branch_mispredict: FUPool computed mispredict (actual vs. predicted).
        actual_target:    resolved branch/jump target PC (= Result.new_npc).
        inst_list_idx:    instList entry index (for fu_or_lsq_done_idx to IQ).

    Don't-care when squashed=True: result_data, eff_addr, fault_*, branch_*,
    actual_target (WriteBack skips these for squashed completions).
    """
    valid: bool = False
    seqnum: int = 0
    squashed: bool = False
    result_data: List[FUDestResult] = field(
        default_factory=lambda: [FUDestResult() for _ in range(2)]  # MaxDestRegs
    )
    dest_count: int = 0
    eff_addr: int = 0
    fault_detect: bool = False
    fault_type: int = 0
    branch_taken: bool = False
    branch_mispredict: bool = False
    actual_target: int = 0
    inst_list_idx: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "seqnum": int(self.seqnum),
            "squashed": bool(self.squashed),
            "result_data": [r.to_dict() for r in self.result_data],
            "dest_count": int(self.dest_count),
            "eff_addr": int(self.eff_addr),
            "fault_detect": bool(self.fault_detect),
            "fault_type": int(self.fault_type),
            "branch_taken": bool(self.branch_taken),
            "branch_mispredict": bool(self.branch_mispredict),
            "actual_target": int(self.actual_target),
            "inst_list_idx": int(self.inst_list_idx),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FUCompleteBundle":
        return cls(
            valid=d.get("valid", False),
            seqnum=d.get("seqnum", 0),
            squashed=d.get("squashed", False),
            result_data=[
                FUDestResult.from_dict(r)
                for r in d.get("result_data", [FUDestResult().to_dict()] * 2)
            ],
            dest_count=d.get("dest_count", 0),
            eff_addr=d.get("eff_addr", 0),
            fault_detect=d.get("fault_detect", False),
            fault_type=d.get("fault_type", 0),
            branch_taken=d.get("branch_taken", False),
            branch_mispredict=d.get("branch_mispredict", False),
            actual_target=d.get("actual_target", 0),
            inst_list_idx=d.get("inst_list_idx", 0),
        )


@dataclass
class ROInstExecutedReq:
    """FUPool → WriteBack ro_inst_executed signal (Spec §1.3).

    Asserted at fu_complete time (Phase B done = executed). Used by
    WriteBack's writeback filter. For non-memory instructions, FUPool
    asserts this; for memory instructions, the LSQ asserts it.

    Fields:
        valid:   executed flag set valid (coincides with fu_complete_valid).
        seqnum:  SeqNum of the executed (Phase-B-complete) instruction.
    """
    valid: bool = False
    seqnum: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {"valid": bool(self.valid), "seqnum": int(self.seqnum)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ROInstExecutedReq":
        return cls(valid=d.get("valid", False), seqnum=d.get("seqnum", 0))

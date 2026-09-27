"""ReadOperand → FUPool fu_operand interface.

Spec reference: FUPool_Block_Spec.md §1.1 (fu_operand).
ADR 0006: FUPool owns Phase B compute.
ADR 0012: Pure compute() — no DynInst/ExecContext on the interface.
pyisa ADR 0002: Instruction object reference carried on fu_operand.

The fu_operand CalleeIfcCL method takes a FUOperandReq dataclass. FUPool
latches the request, calls inst.compute(operands), calls extract_results(),
and tracks the op through the shift-register pipeline to completion.

Grilling session decision (2026-07-05): ReadOperand dereferences the
instList_idx (via IQ.get_inst() or shared list) and passes the Instruction
object itself to FUPool. FUPool stores the reference and calls
inst.compute(operands) directly. This keeps FUPool decoupled from the IQ.
"""

from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
    TYPE_CHECKING,
)

if TYPE_CHECKING:
    from .fu_complete_ifc import WBInfo
    from .iq_issue_ifc import MemUopType


@dataclass
class FUOperandReq:
    """ReadOperand → FUPool Phase B compute request (Spec §1.1).

    One request per Execute-slot. FUPool latches the request into the
    allocated FU's shift-register, calls inst.compute(operands_data),
    then calls extract_results(result) to populate the completion bundle.

    Fields:
        valid:        request valid (non-squashed, non-faulted, predicate-true).
        inst:         pyisa Instruction object reference (Python object, NOT
                      a Bits wire). Carries decode-scope metadata + compute()
                      method. ReadOperand dereferences instList_idx to obtain
                      this reference (grilling session decision).
        operands_data: packaged source operand values (MaxSrcRegs entries).
                      FUPool indexes by the op's actual source count.
        op_class:     instruction opClass (convenience mirror of inst.op_class;
                      used for cluster tagging, NOT for dispatch table indexing).
        seqnum:       instruction SeqNum (stored in completionSeqNum for
                      completion routing and squash matching).
        dest_count:   number of valid destination registers.
        fu_idx:       allocated FU index (from IQ's getUnit allocation).
        squashed:     squashed-bypass flag (pyisa ADR 0002). When True,
                      FUPool SKIPS inst.compute() but still sends fu_complete
                      with squashed=True.
        inst_list_idx: instList entry index (carried to fu_or_lsq_done_idx
                      for IQ instList release).
    """
    valid: bool = False
    inst: object = None  # pyisa Instruction object (Python reference)
    operands_data: List[int] = field(
        default_factory=lambda: [0] * 4  # MaxSrcRegs
    )
    op_class: str = "No_OpClass"
    seqnum: int = 0
    dest_count: int = 0
    fu_idx: int = 0
    squashed: bool = False
    inst_list_idx: int = 0
    # ADR 0030: Mem micro-op routing info for FUPool->LSQ direct eff_addr.
    # Set by ReadOperandMem from IQIssueReq. FUPool copies to FUCompleteBundle
    # and uses uop_type to fire fu_complete_lsq_load/store at completion.
    uop_type: "MemUopType" = None  # MemUopType.NONE/STA/STD/LDA
    lq_idx: int = -1               # for LDA: load queue index
    sq_idx: int = -1               # for STA: store queue index
    # P1 (plan-set 2026-09-05): ROB slot index of the instruction, carried
    # from the IQ issue bundle so the completion bundle can key the ROB
    # update on rob_idx (identity match replaces seqnum equality).
    rob_idx: int = 0
    # P7: the instruction's alloc position (mirrors rob_idx threading) —
    # ReadOperand buffers and FU in-flight squash checks compare positions.
    alloc_no: int = 0
    # ADR 0025 - WBInfo sub-bundle populated by ReadOperand at dispatch time.
    # Forwarded through FUPool to WriteBack on the completion bundle.
    wbinfo: "WBInfo" = None  # set by ReadOperand at dispatch (lazy import below)

    def __post_init__(self):
        # Lazy import to avoid circular dependency (fu_complete_ifc imports
        # nothing from this module; this module references WBInfo).
        if self.wbinfo is None:
            from .fu_complete_ifc import WBInfo
            self.wbinfo = WBInfo()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": bool(self.valid),
            "inst": "<Instruction object>",  # not serializable
            "operands_data": [int(x) for x in self.operands_data],
            "op_class": str(self.op_class),
            "seqnum": int(self.seqnum),
            "dest_count": int(self.dest_count),
            "fu_idx": int(self.fu_idx),
            "squashed": bool(self.squashed),
            "inst_list_idx": int(self.inst_list_idx),
            "uop_type": str(self.uop_type) if self.uop_type is not None else None,
            "lq_idx": int(self.lq_idx),
            "sq_idx": int(self.sq_idx),
            "rob_idx": int(self.rob_idx),
            "alloc_no": int(self.alloc_no),
            "wbinfo": self.wbinfo.to_dict() if self.wbinfo is not None else {},
        }

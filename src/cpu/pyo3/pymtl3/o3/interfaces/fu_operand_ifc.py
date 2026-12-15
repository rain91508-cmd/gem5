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
    Optional,
    TYPE_CHECKING,
)

from .fu_complete_ifc import WBInfo
from .inst_snapshot_ifc import InstSnapshot
from .iq_issue_ifc import MemUopType


@dataclass
class FUOperandReq:
    """ReadOperand → FUPool Phase B compute request (Spec §1.1).

    One request per Execute-slot. FUPool latches the request into the
    allocated FU's shift-register, computes the snapshot through the
    static backend (sb_compute_or_fault), then calls
    extract_results(result) to populate the completion bundle.

    Fields:
        valid:        request valid (non-squashed, non-faulted, predicate-true).
        inst:         InstSnapshot reference (Python object, NOT a Bits
                      wire). Carries the decode-scope metadata as flat
                      fields (no pyisa back-reference — no-handle
                      contract, 2026-12-06); FUPool computes it through
                      the static backend. ReadOperand dereferences
                      instList_idx to obtain this reference (grilling
                      session decision).
        operands_data: packaged source operand values in the
                      dialect lane layout (the static-ISA
                      compute's operand vector): scalar sources
                      occupy one lane each; a vector source
                      occupies VLEN//64 lanes, so the full
                      layout is MaxSrcRegs x (VLEN//64) lanes
                      (8 at VLEN=128). FUPool's compute reads
                      the lanes its category's layout assigns.
        op_class:     instruction opClass (convenience mirror of inst.op_class;
                      used for cluster tagging, NOT for dispatch table indexing).
        seqnum:       instruction SeqNum (stored in completionSeqNum for
                      completion routing and squash matching).
        dest_count:   number of valid destination registers.
        fu_idx:       allocated FU index (from IQ's getUnit allocation).
        squashed:     squashed-bypass flag (pyisa ADR 0002). When True,
                      FUPool SKIPS inst.compute() but still sends fu_complete
                      with squashed=True.
    """
    valid: bool = False
    inst: Optional[InstSnapshot] = None  # the instruction's snapshot
    operands_data: List[int] = field(
        # Dialect lanes: MaxSrcRegs x (VLEN//64) = 4 x 2 at
        # VLEN=128 (the V-2.5 pack writes all 8 lanes for
        # vector categories; the compiled mirror's capacity
        # is this default's length, so a shorter default
        # silently drops the v0 / vec_src_2 lanes at the
        # export surface). V-5 truth-up: the contract's
        # true capacity is 11 -- the 8 dialect lanes
        # [0..7], the scalar lane [8] (V-4c: the .vf FMA
        # scalar, diverted past the vector lanes), and
        # the vd pair [9..10] (V-5 item 3: the old-dest
        # seed for the tail-undisturbed result). Capacity
        # is a generation-time declaration in this
        # toolchain (the compiled feed is sized from this
        # default), so it is declared once, here.
        default_factory=lambda: [0] * 11
    )
    op_class: str = "No_OpClass"
    seqnum: int = 0
    dest_count: int = 0
    fu_idx: int = 0
    squashed: bool = False
    # ADR 0030: Mem micro-op routing info for FUPool->LSQ direct eff_addr.
    # Set by ReadOperandMem from IQIssueReq. FUPool copies to FUCompleteBundle
    # and uses uop_type to fire fu_complete_lsq_load/store at completion.
    uop_type: MemUopType = None  # MemUopType.NONE/STA/STD/LDA
    lq_idx: int = -1               # for LDA: load queue index
    sq_idx: int = -1               # for STA: store queue index
    # P1 (plan-set 2026-09-05): ROB slot index of the instruction, carried
    # from the IQ issue bundle so the completion bundle can key the ROB
    # update on rob_idx (identity match replaces seqnum equality).
    rob_idx: int = 0
    # P7: the instruction's alloc position (mirrors rob_idx threading) —
    # ReadOperand buffers and FU in-flight squash checks compare positions.
    alloc_no: int = 0
    # SRE-cancel: the instruction's SRE id (mirrors alloc_no threading).
    sre_id: int = -1
    # ADR 0025 - WBInfo sub-bundle populated by ReadOperand at dispatch time.
    # Forwarded through FUPool to WriteBack on the completion bundle.
    wbinfo: "WBInfo" = None  # set by ReadOperand at dispatch (lazy import below)

    def __post_init__(self):
        # WBInfo is a plain module-level import: fu_complete_ifc imports
        # nothing from this module (verified), so no cycle exists.
        if self.wbinfo is None:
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
            "uop_type": str(self.uop_type) if self.uop_type is not None else None,
            "lq_idx": int(self.lq_idx),
            "sq_idx": int(self.sq_idx),
            "rob_idx": int(self.rob_idx),
            "alloc_no": int(self.alloc_no),
            "sre_id": int(self.sre_id),
            "wbinfo": self.wbinfo.to_dict() if self.wbinfo is not None else {},
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "FUOperandReq":
        # D1 audit: to_dict had no inverse at all, so this request could not
        # be round-tripped (unlike every sibling interface).  ``inst`` is a
        # Python object reference and is intentionally not serialized;
        # round-trip it as None.  uop_type is restored by name (ADR 0030).
        from .fu_complete_ifc import WBInfo
        from .iq_issue_ifc import MemUopType

        _uop = d.get("uop_type", None)
        if isinstance(_uop, str):
            if _uop.startswith("MemUopType."):
                _uop = _uop.split(".", 1)[1]
            try:
                _uop = MemUopType[_uop]
            except KeyError:
                _uop = None
        return cls(
            valid=d.get("valid", False),
            inst=None,
            operands_data=[
                int(x) for x in d.get("operands_data", [0] * 11)
            ],
            op_class=d.get("op_class", "No_OpClass"),
            seqnum=d.get("seqnum", 0),
            dest_count=d.get("dest_count", 0),
            fu_idx=d.get("fu_idx", 0),
            squashed=d.get("squashed", False),
            uop_type=_uop,
            lq_idx=d.get("lq_idx", -1),
            sq_idx=d.get("sq_idx", -1),
            rob_idx=d.get("rob_idx", 0),
            alloc_no=d.get("alloc_no", 0),
            sre_id=d.get("sre_id", -1),
            wbinfo=WBInfo.from_dict(d.get("wbinfo", {})),
        )

"""Static snapshot of the pyisa Instruction surface (Codon F1).

The execute region (Dispatch -> IQ -> ReadOperand -> FUPool) used to
carry the live pyisa Instruction object on IQDispatchReq.inst /
IQIssueReq.inst / FUOperandReq.inst and read it through getattr,
because pyisa populates its attributes per instruction category at
decode time.  The set of attributes the CL model actually reads or
stamps is bounded (~45 names, censused 2026-11-30), so it is
materialized here as a plain dataclass:

- pyisa-derived fields are populated ONCE by snapshot_from_pyisa()
  at the Dispatch funnel, where the Instruction is either carried
  in the rename dict or re-decoded from the machInst word.
- Dispatch / IQ / ReadOperand stamp their metadata onto the
  snapshot exactly where they used to stamp the Instruction.
- The one remaining dynamic seam is compute(): the snapshot keeps
  a pyisa_inst back-reference (excluded from the static contract)
  so FUPool can still delegate execution semantics to pyisa.
  Replacing that seam is the F2 program (static decode + compute).

The snapshot rides the same object-only channel the Instruction
did: the interface dict forms drop it (``"inst": None``), so no
to_dict/from_dict is provided.
"""

from dataclasses import dataclass, field
from typing import Any, List

from .types import RegId


@dataclass
class InstSnapshot:
    """Everything the execute region reads or stamps on an inst."""

    # --- pyisa-derived (populated by snapshot_from_pyisa) -----------
    category: str = ""  # pyisa category (e.g. "INT_ALU_RR", "CSR")
    pyisa_class: str = ""  # pyisa class name (Fmv_x_h) — width keys
    mnemonic: str = ""
    imm: int = 0
    csr_num: int = 0
    mach_inst: int = 0  # raw encoding word the Instruction decoded
    is_acquire: bool = False
    is_atomic: bool = False
    is_control: bool = False
    is_floating: bool = False
    is_lr: bool = False
    is_non_speculative: bool = False
    is_release: bool = False
    is_sc: bool = False
    fence_pred: int = 0
    fence_succ: int = 0
    old_vl: int = 0
    old_vtype: int = 0
    flags: int = 0
    # Set by pyisa compute() as a side effect; FUPool refreshes it
    # from pyisa_inst after the compute call (the F2 seam).
    csr_write_valid: bool = False

    # --- Dispatch stamps (at the re-decode funnel) ------------------
    seqnum: int = 0
    tid: int = 0
    rob_idx: int = 0
    alloc_no: int = -1  # -1 = unstamped (RO's squash-scan default)
    op_class: str = ""
    phys_src_reg: List[RegId] = field(default_factory=list)
    phys_dest_reg: List[RegId] = field(default_factory=list)
    num_src_regs: int = 0
    num_dest_regs: int = 0
    pc: int = 0
    npc: int = 0
    pred_target: int = 0
    fault: int = 0  # ri_inst_fault code, 0 = none (stamped if != 0)
    fault_addr: int = 0
    fault_addr2: int = 0
    fault_inst: int = 0
    cluster_id: int = 0
    iq_local_id: int = 0

    # --- ReadOperand stamps -----------------------------------------
    predicate: bool = True  # pyisa readPredicate(); True for real insts
    # Every FUPool read site defaults priv_mode to PRV_M (3) when
    # ReadOperand has not stamped it, so the field default is 3.
    priv_mode: int = 3
    mstatus_pre: int = 0
    medeleg_pre: int = 0
    mtvec_pre: int = 0
    stvec_pre: int = 0
    mstatus_tvm: int = 0
    mstatus_tsr: int = 0
    mstatus_fs: int = 0
    fp_raw_read: int = 0
    misa_c: int = 1  # FUPool's unstamped getattr default is 1
    csr_val: int = 0
    trigger_snapshot: list = field(default_factory=list)
    mepc: int = 0
    sepc: int = 0

    # --- F2 seam ------------------------------------------------------
    # Back-reference to the live pyisa Instruction, used ONLY for
    # compute() delegation in FUPool.  Not part of the static
    # contract: a compiled engine has no pyisa object.
    pyisa_inst: Any = None


def snapshot_from_pyisa(inst, mach_inst=0):
    """Populate an InstSnapshot from a decoded pyisa Instruction.

    This is the one sanctioned place that reads the pyisa object
    through getattr: pyisa sets attributes per category, so each
    read carries the same default the model's read sites used.
    """
    if inst is None:
        return None
    if not mach_inst:
        _mv = getattr(inst, "machInst", 0)
        try:
            mach_inst = int(getattr(_mv, "_value", _mv))
        except (TypeError, ValueError):
            mach_inst = 0
    return InstSnapshot(
        category=getattr(inst, "category", "") or "",
        pyisa_class=type(inst).__name__,
        mnemonic=getattr(inst, "mnemonic", "") or "",
        imm=getattr(inst, "imm", 0),
        csr_num=getattr(inst, "csr_num", 0),
        mach_inst=mach_inst,
        is_acquire=bool(getattr(inst, "IsAcquire", False)),
        is_atomic=bool(getattr(inst, "IsAtomic", False)),
        is_control=bool(getattr(inst, "IsControl", False)),
        is_floating=bool(getattr(inst, "IsFloating", False)),
        is_lr=bool(getattr(inst, "IsLR", False)),
        is_non_speculative=bool(getattr(inst, "IsNonSpeculative", False)),
        is_release=bool(getattr(inst, "IsRelease", False)),
        is_sc=bool(getattr(inst, "IsSC", False)),
        fence_pred=getattr(inst, "fence_pred", 0),
        fence_succ=getattr(inst, "fence_succ", 0),
        old_vl=getattr(inst, "old_vl", 0),
        old_vtype=getattr(inst, "old_vtype", 0),
        flags=getattr(inst, "flags", 0),
        num_src_regs=getattr(inst, "numSrcRegs", 0),
        num_dest_regs=getattr(inst, "numDestRegs", 0),
        csr_write_valid=bool(getattr(inst, "csr_write_valid", False)),
        # A fault stamped on the object before Dispatch (decoder-
        # detected) survives the funnel; Dispatch's dict-routed
        # stamp, applied after population, wins when present.
        fault=(
            getattr(inst, "fault", 0)
            if isinstance(getattr(inst, "fault", 0), int)
            else 0
        ),
        fault_addr=getattr(inst, "fault_addr", 0),
        fault_addr2=getattr(inst, "fault_addr2", 0),
        fault_inst=getattr(inst, "fault_inst", 0),
        pyisa_inst=inst,
    )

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
- Compute has NO dynamic seam (no-handle contract, user ruling
  2026-12-06): the snapshot is pure flat data and carries no
  back-reference to the pyisa object.  The static backend is the
  only compute path; an instruction class it does not cover
  raises AssertionError at execute time (see
  interfaces/static_isa.py compute_or_fault and the dialect
  wrapper's sb_compute_or_fault).  The assertion is the
  discovery mechanism for what the tests depend on.

- Decode failure is a class in the taxonomy, not an absence:
  when the decoder produces no instruction (pyisa's base
  Instruction, the only category-less decode product), the
  factory stamps the UNKNOWN class (UNKNOWN_CLASS /
  UNKNOWN_CATEGORY below; reserved tag SB_UNKNOWN_TAG in the
  generated abi tables).  compute_or_fault serves that class
  by contract - the illegal-instruction fault result - ahead
  of the coverage question, so the assertion above names
  exactly a KNOWN class the backend does not serve.  A
  snapshot whose class is still empty was never stamped by
  any factory: a construction error, and it asserts as one.

The snapshot rides the same object-only channel the Instruction
did: the interface dict forms drop it (``"inst": None``), so no
to_dict/from_dict is provided.
"""

from dataclasses import dataclass, field
from typing import List, Optional

from ..params import O3Params as P
from .types import PhysRegId


@dataclass
class TriggerData:
    """Committed MCONTROL trigger slot payload (plan-set Problem 1).

    Carried as CSRFile's _state_triggers storage and as the
    read_triggers snapshot element (InstSnapshot.trigger_snapshot; a
    fresh copy per snapshot, as the former dict copy was).  Defined
    here, with the snapshot it rides on (S-A, 2026-12-05); CSRFile
    imports it from this module.
    """

    tdata1: int = 0
    tdata2: int = 0
    tdata3: int = 0


# The decoder-unknown class (decode failure, stamped by
# snapshot_from_pyisa and the seam's population paths - see
# the module docstring).  The class/category values follow
# the model's conventions (pyisa class-name style / the
# UPPER_SNAKE category style; the mnemonic is pyisa's own
# "unknown"); the generated abi tables carry the same class
# under the reserved tag SB_UNKNOWN_TAG.
UNKNOWN_CLASS = "Unknown"
UNKNOWN_CATEGORY = "UNKNOWN"


@dataclass
class InstSnapshot:
    """Everything the execute region reads or stamps on an inst."""

    # --- pyisa-derived (populated by snapshot_from_pyisa) -----------
    # (UNKNOWN_CATEGORY / UNKNOWN_CLASS for a decoder-produced
    # no-instruction; empty only on a hand-built snapshot that
    # no factory stamped.)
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
    # Set by compute as a side effect; the bridge / dialect
    # wrapper mirrors it onto the snapshot after the compute
    # call (the seam mirror, S-B/S-C).
    csr_write_valid: bool = False

    # --- Dispatch stamps (at the re-decode funnel) ------------------
    seqnum: int = 0
    tid: int = 0
    rob_idx: int = 0
    alloc_no: int = -1  # -1 = unstamped (RO's squash-scan default)
    op_class: str = ""
    phys_src_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId() for _ in range(P.MaxSrcRegs)]
    )
    phys_dest_reg: List[PhysRegId] = field(
        default_factory=lambda: [PhysRegId() for _ in range(P.MaxDestRegs)]
    )
    # The mask register's (v0's) phys reg, for vector categories:
    # v0 is never a declared source, so phys_src_reg has no slot
    # for it, but the operand channel needs its value (masked
    # carry/merge forms, slide1). Stamped by Rename in the real
    # flow exactly like phys_src_reg (the harness stamps it in
    # fixtures); the default PhysRegId (REG_CLASS_INT) marks it
    # unstamped, which ReadOperandVectorCL's pack guards on.
    phys_mask_reg: PhysRegId = field(default_factory=PhysRegId)
    # The OLD dest phys reg (the mapping dest 0 replaced at
    # Rename), for vector categories: the operand packs read
    # the old vd value through it (bypass first, then rf_read,
    # the v0 pattern) so the dialect's compute seeds its
    # result with the undisturbed elements (V-5b, V5-R2 (a)).
    # Stamped through the phys_dest_reg chain (Rename fills
    # ri_inst_phys_old_dest_reg from the rename response's
    # prev phys regs; Dispatch's funnel copies dest 0 here);
    # the default PhysRegId marks it unstamped, which the
    # packs guard on exactly like phys_mask_reg.
    phys_old_dest_reg: PhysRegId = field(
        default_factory=PhysRegId)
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
    fp_raw_read: bool = False
    misa_c: int = 1  # FUPool's unstamped getattr default is 1
    csr_val: int = 0
    # JVT CSR value (0x017) for the Zcmt table jumps
    # (Cm_jt / Cm_jalt), stamped by ReadOperand at Execute
    # time on the same rail as csr_val; their computes form
    # the table-entry address from this base.
    jvt: int = 0
    # 4 = csr_file_cl.TRIGGER_COUNT (this interface module cannot
    # import the component module that owns the constant; CSRFile.
    # read_triggers always returns exactly this many slots, unarmed
    # slots carrying the disabled encoding tdata1 = 0xF << 60).
    trigger_snapshot: List[TriggerData] = field(
        default_factory=lambda: [
            TriggerData(tdata1=0xF << 60) for _ in range(4)
        ]
    )
    mepc: int = 0
    sepc: int = 0


def codon_cl_python_only(arg=None):
    """Marker for the codon_cl translator (see gen_engine):
    a def carrying this decorator exists only in Python
    land - the translator never walks its body and emits a
    stub in its place. The bare form's stub returns the
    return type's zero value; the string form
    (@codon_cl_python_only("message")) makes the stub
    raise AssertionError with that message instead - a
    loud, named boundary rather than a silent zero."""
    if callable(arg):
        return arg

    def wrap(fn):
        return fn

    return wrap


@codon_cl_python_only
def snapshot_from_pyisa(inst, mach_inst=0) -> Optional[InstSnapshot]:
    """Populate an InstSnapshot from a decoded pyisa Instruction.

    This is the one sanctioned place that reads the pyisa object
    through getattr: pyisa sets attributes per category, so each
    read carries the same default the model's read sites used.
    The snapshot does NOT retain the object (no-handle contract,
    2026-12-06): population is the object's last touch.
    """
    if inst is None:
        return None
    if not mach_inst:
        _mv = getattr(inst, "machInst", 0)
        try:
            mach_inst = int(getattr(_mv, "_value", _mv))
        except (TypeError, ValueError):
            mach_inst = 0
    snap = InstSnapshot(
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
    )
    if not snap.category:
        # The decoder produced no instruction: pyisa's base
        # Instruction (mnemonic "unknown") is the only
        # category-less decode product.  Stamp the UNKNOWN
        # class - decode failure is a class in the taxonomy,
        # not an absence (see the module docstring).
        snap.category = UNKNOWN_CATEGORY
        snap.pyisa_class = UNKNOWN_CLASS
    return snap

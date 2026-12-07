"""Static-ISA dialect wrapper (seam stage S-C).

The model's bridge surface in declared dialect form. The
Python bridge (static_isa.py) is the spec; this module is its
port into code the translator can generate into an engine:

- sb_snapshot(mach_inst): the bridge's static_snapshot -
  decode + population over the sb_* externs and the generated
  abi tables (static_isa_tables).  An undecodable word yields
  the UNKNOWN-class snapshot (the reserved tag's record);
  None is reserved for the seam-absent case, told apart from
  undecodable by a probe on a known-decodable word (the
  unbound stub declines every word alike).
- sb_covers(snap): the bridge's covers - the snapshot's class
  is in the abi, in its own category, and its category is not
  list_results.
- sb_compute_or_fault(snap, operands_data): the bridge's
  compute_or_fault (S-D: fault as result; no-handle
  contract, 2026-12-06). The static arm is
  _sb_static_compute over the generated per-category arms
  (static_isa_compute); a class it declines RAISES
  AssertionError naming the instruction - there is no
  pyisa arm in either land (the snapshot carries no pyisa
  back-reference), and the compiled form aborts on the
  same raise, never a silent zero result.
- sb_decode_*(mach_inst) and sb_branch_target(pc, mach_inst)
  (S-E): Decode's per-field decode surface - the six pyisa
  decode_* free functions and the branch_target arm of its
  _compute_branch_target - over sb_decode_tag and the
  generated decode tables (static_isa_decode_tables).
  DecodeBranchFlags is the dialect form of pyisa's
  BranchFlags namedtuple.

Everything in this module is plain dialect and runs
identically as Python in the testbench (the externs there
forward to the ctypes lib the bridge shim bound - see
static_isa_tables).  (The module's two @codon_cl_python_only
defs - the pyisa fallback arm and the has-pyisa gate - were
deleted with the no-handle contract, 2026-12-06; the marker
mechanism remains in the translator, with no in-tree def
users left.)

Availability: with no .so bound, sb_decode_tag is a stub
returning -1, so sb_snapshot returns None and the static
compute arm declines - the bridge's population degradation,
reproduced through the decode probe rather than a load
check (a covered class's word always decodes when the lib
is present).  Compute does not degrade: the decline raises
AssertionError in sb_compute_or_fault.

Boundary note: the asserting set is exactly the 526
vector classes (the (V) program).  Cm_jt / Cm_jalt are
served to pyisa parity - their jvt operand rides the
csr_val rail (ReadOperand stamps snap.jvt at Execute
time; the generated arms source it).  The table-entry
load is unmodeled in pyisa itself (its compute returns
the entry's address as the new npc and never reads the
table, where Spike loads the entry through the MMU);
architectural completion awaits a Zcmt-enablement
ruling.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from .inst_snapshot_ifc import InstSnapshot
from .static_isa_compute import (
    SB_FAULT_ILLEGAL,
    _sb_fault_result,
    sb_compute_by_category,
)
from .static_isa_decode_tables import (
    SB_DECODE_BRANCH,
    SB_DECODE_DEST_FLAT,
    SB_DECODE_DEST_SPAN,
    SB_DECODE_FIELD_HI,
    SB_DECODE_FIELD_LO,
    SB_DECODE_NUMS,
    SB_DECODE_OPCLASS,
    SB_DECODE_SRC_FLAT,
    SB_DECODE_SRC_SPAN,
)
from .static_isa_tables import (
    SB_CAT_LIST_RESULTS,
    SB_MNEMONICS,
    SB_NAME_TO_TAG,
    SB_TAG_TO_CATEGORY,
    SB_TAG_TO_NAME,
    SB_UNKNOWN_CATEGORY,
    SB_UNKNOWN_CLASS,
    SB_UNKNOWN_TAG,
    sb_decode_tag,
    sb_tag_consts,
    sb_tag_imm,
    sb_tag_word_fields,
)

_MASK64 = 0xFFFFFFFFFFFFFFFF


def sb_covers(snap):
    """The bridge's covers(): the static backend can compute
    snap's class.  The UNKNOWN class is excluded: it is
    served by the seam contract in sb_compute_or_fault, not
    by the backend, so it is not coverage."""
    if snap.pyisa_class == SB_UNKNOWN_CLASS:
        return False
    if snap.pyisa_class not in SB_NAME_TO_TAG:
        return False
    tag = SB_NAME_TO_TAG[snap.pyisa_class]
    if SB_TAG_TO_CATEGORY[tag] != snap.category:
        return False
    return not SB_CAT_LIST_RESULTS[snap.category]


def sb_snapshot(mach_inst):
    """The bridge's static_snapshot(): an InstSnapshot from
    the static decode + per-tag tables, or None (undecodable,
    uncovered, or the seam absent). Population mirrors
    snapshot_from_pyisa field-for-field, as the bridge's
    does; the snapshot is pure flat data - no snapshot
    carries a pyisa back-reference (no-handle contract)."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    if tag < 0:
        # The word does not decode - or the seam is absent
        # (the unbound stub declines every word alike).
        # Probe a known-decodable word (addi x0, x0, 0) to
        # tell them apart: absent keeps the bridge's
        # population degradation (None); undecodable yields
        # the UNKNOWN-class snapshot - decode failure is a
        # class in the taxonomy (the reserved tag's record),
        # not an absence.  Every other field is the base
        # Instruction's default, which is the InstSnapshot
        # default as well.
        if sb_decode_tag(0x13, 1, 1) < 0:
            return None
        return InstSnapshot(
            category=SB_TAG_TO_CATEGORY[SB_UNKNOWN_TAG],
            pyisa_class=SB_TAG_TO_NAME[SB_UNKNOWN_TAG],
            mnemonic=SB_MNEMONICS[SB_UNKNOWN_CLASS],
            mach_inst=mach_inst,
        )
    if tag not in SB_TAG_TO_CATEGORY:
        return None
    cat = SB_TAG_TO_CATEGORY[tag]
    name = SB_TAG_TO_NAME[tag]
    if SB_CAT_LIST_RESULTS[cat]:
        return None
    packed = sb_tag_word_fields(tag, mach_inst & _MASK64) & _MASK64
    imm_raw = sb_tag_imm(tag, mach_inst & _MASK64)
    if (packed >> 25) & 1:
        # Sltiu shape: __init__ masks the sign-extended imm
        # to unsigned 64-bit; the stored value is the
        # unsigned one.
        imm = imm_raw & _MASK64
    else:
        imm = imm_raw
    consts = sb_tag_consts(tag)
    if (packed >> 24) & 1:
        # The class's __init__ assigns word-dependent
        # fields; the arm's mask is authoritative.
        is_mask = (packed >> 16) & 0xFF
    else:
        is_mask = (consts >> 24) & 0xFF
    mnemonic = SB_MNEMONICS[name] if name in SB_MNEMONICS else ""
    return InstSnapshot(
        category=cat,
        pyisa_class=name,
        mnemonic=mnemonic,
        imm=imm,
        csr_num=0,
        mach_inst=mach_inst,
        is_acquire=(is_mask & 1) != 0,
        is_atomic=(is_mask & 2) != 0,
        is_control=(is_mask & 4) != 0,
        is_floating=(is_mask & 8) != 0,
        is_lr=(is_mask & 16) != 0,
        is_non_speculative=(is_mask & 32) != 0,
        is_release=(is_mask & 64) != 0,
        is_sc=(is_mask & 128) != 0,
        fence_pred=packed & 0xFF,
        fence_succ=(packed >> 8) & 0xFF,
        old_vl=0,
        old_vtype=0,
        flags=0,
        num_src_regs=consts & 0xFF,
        num_dest_regs=(consts >> 8) & 0xFF,
        csr_write_valid=False,
    )


def _sb_static_compute(snap, operands_data):
    """The bridge's static_compute(): the class's
    ComputeResult via the generated per-category arms, or
    None when uncovered / the seam is absent."""
    if snap.category not in SB_CAT_LIST_RESULTS:
        return None
    if snap.pyisa_class not in SB_NAME_TO_TAG:
        return None
    tag = SB_NAME_TO_TAG[snap.pyisa_class]
    if SB_TAG_TO_CATEGORY[tag] != snap.category:
        return None
    if SB_CAT_LIST_RESULTS[snap.category]:
        return None
    if sb_decode_tag(0x13, 1, 1) < 0:
        # The seam is absent (the unbound stub declines
        # every word alike): decline, as the bridge does
        # when its lib is not loaded. The probe word is a
        # known-decodable one (addi x0, x0, 0 - the same
        # probe sb_snapshot uses): the snapshot's own word
        # is not probed, because a hand-built snapshot's
        # word need not decode under the model's
        # configuration (a cm.* word decodes as C_fsdsp or
        # not at all) while the bridge serves the snapshot
        # on class coverage alone.
        return None
    return sb_compute_by_category(
        snap.category, snap, operands_data, tag)


def sb_compute_or_fault(snap, operands_data):
    """The bridge's compute_or_fault() (S-D: fault as
    result; no-handle contract, 2026-12-06): the static arm
    is the only path, and a fault on it returns as the fault
    ComputeResult. A class the static arm declines - a
    vector class such as Vadd_vv, an unservable request,
    or any class while the seam is absent - raises
    AssertionError naming the
    instruction (class, category, mach_inst - the identical
    message the bridge raises). There is no pyisa fallback
    in either land: in compiled land the raise aborts the
    engine, never a silent zero result. The static arm
    sources its operand values from operands_data and the
    snapshot (the _build_operands port in
    static_isa_compute).  Ahead of the coverage question,
    the UNKNOWN class (the decoder produced no instruction)
    returns the illegal fault result, as the bridge's
    compute_or_fault serves it: for that class the fault IS
    the execution semantics - a contract serve, not
    coverage."""
    if (
        snap.pyisa_class == SB_UNKNOWN_CLASS
        and snap.category == SB_UNKNOWN_CATEGORY
    ):
        return _sb_fault_result(SB_FAULT_ILLEGAL)
    result = _sb_static_compute(snap, operands_data)
    if result is not None:
        return result
    raise AssertionError(
        f"uncovered instruction {snap.pyisa_class} "
        f"(category {snap.category}) mach_inst={snap.mach_inst}: "
        "no static-ISA coverage (no-handle contract)"
    )


# ------------------------------------------------------------------
# Decode field functions (seam stage S-E): the dialect form of
# Decode's six pyisa per-field decode functions plus the
# branch_target arm of its _compute_branch_target. The
# per-class records ride the generated decode tables
# (static_isa_decode_tables); the only extern is sb_decode_tag,
# called with the model's decoder configuration (rv_type 1,
# enable_zcd 1 - the bridge's static_snapshot arguments, and
# the configuration the pyisa functions' defaults produce).
# An undecodable word (tag < 0, or a tag absent from a table)
# yields each function's unknown-instruction default, exactly
# as the pyisa functions yield theirs.
# ------------------------------------------------------------------


@dataclass
class DecodeBranchFlags:
    """The branch classification of one instruction word -
    the dialect form of pyisa's BranchFlags namedtuple (same
    fields, same order, same all-False default)."""

    isBranch: bool = False
    isCall: bool = False
    isReturn: bool = False
    isCondControl: bool = False
    isUncondControl: bool = False
    isDirectControl: bool = False
    isIndirectControl: bool = False


def sb_decode_opclass(mach_inst) -> str:
    """decode_opClass: the class's opClass string, or
    'No_OpClass' for an undecodable word."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    if tag in SB_DECODE_OPCLASS:
        return SB_DECODE_OPCLASS[tag]
    return "No_OpClass"


def sb_decode_num_src_regs(mach_inst) -> int:
    """decode_numSrcRegs (0 for an undecodable word)."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    if tag in SB_DECODE_NUMS:
        return SB_DECODE_NUMS[tag] & 0xFFFF
    return 0


def sb_decode_num_dest_regs(mach_inst) -> int:
    """decode_numDestRegs (0 for an undecodable word)."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    if tag in SB_DECODE_NUMS:
        return (SB_DECODE_NUMS[tag] >> 16) & 0xFFFF
    return 0


def _sb_decode_reg_span(mach_inst, flat, off, cnt) -> List[Tuple[int, int]]:
    # One tag's packed reg specs, flat[offset:offset + count]
    # (see static_isa_decode_tables for the packing). The span
    # is resolved by the callers, which read the SPAN dicts
    # directly - a dict passed as a helper parameter is
    # mistyped by signature inference, the flat list and the
    # scalar span parts are not.
    out = []
    for k in range(cnt):
        p = flat[off + k]
        code = p & 0x1F
        delta = (p >> 5) & 0x3F
        if delta >= 32:
            delta -= 64
        reg_class = (p >> 11) & 0x3
        lo = SB_DECODE_FIELD_LO[code]
        if lo < 0:
            # A constant field (StackPointerReg / ReturnAddrReg):
            # HI carries the value.
            val = SB_DECODE_FIELD_HI[code]
        else:
            hi = SB_DECODE_FIELD_HI[code]
            val = (mach_inst >> lo) & ((1 << (hi - lo + 1)) - 1)
        out.append((val + delta, reg_class))
    return out


def sb_decode_src_regs(mach_inst) -> List[Tuple[int, int]]:
    """decode_srcRegIdx: [(reg index, reg class), ...] in
    operand order ([] for an undecodable word)."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    if tag not in SB_DECODE_SRC_SPAN:
        return []
    sp = SB_DECODE_SRC_SPAN[tag]
    return _sb_decode_reg_span(mach_inst, SB_DECODE_SRC_FLAT,
                               sp & 0xFFFFFFFFFF, (sp >> 40) & 0xFF)


def sb_decode_dest_regs(mach_inst) -> List[Tuple[int, int]]:
    """decode_destRegIdx: [(reg index, reg class), ...] in
    operand order ([] for an undecodable word)."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    if tag not in SB_DECODE_DEST_SPAN:
        return []
    sp = SB_DECODE_DEST_SPAN[tag]
    return _sb_decode_reg_span(mach_inst, SB_DECODE_DEST_FLAT,
                               sp & 0xFFFFFFFFFF, (sp >> 40) & 0xFF)


def sb_decode_branch_flags(mach_inst) -> DecodeBranchFlags:
    """decode_branch_flag: the class's branch classification
    (all-False for an undecodable word)."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    mask = 0
    if tag in SB_DECODE_BRANCH:
        mask = SB_DECODE_BRANCH[tag]
    return DecodeBranchFlags(
        isBranch=(mask & 1) != 0,
        isCall=(mask & 2) != 0,
        isReturn=(mask & 4) != 0,
        isCondControl=(mask & 8) != 0,
        isUncondControl=(mask & 16) != 0,
        isDirectControl=(mask & 32) != 0,
        isIndirectControl=(mask & 64) != 0,
    )


def sb_branch_target(pc, mach_inst) -> Optional[int]:
    """The branch_target(pc) arm of Decode's
    _compute_branch_target: pc + the class's imm for a
    direct-control class that defines branch_target (its
    body is pc + int(self.imm) for every such class), else
    None - the caller then falls back to its manual
    immediate extraction, as it does today when the decoded
    object has no branch_target."""
    tag = sb_decode_tag(mach_inst & _MASK64, 1, 1)
    if tag not in SB_DECODE_BRANCH:
        return None
    mask = SB_DECODE_BRANCH[tag]
    if (mask & 128) == 0 or (mask & 32) == 0:
        return None
    return (pc + sb_tag_imm(tag, mach_inst & _MASK64)) & _MASK64

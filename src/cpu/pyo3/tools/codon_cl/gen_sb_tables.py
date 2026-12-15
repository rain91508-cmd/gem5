#!/usr/bin/env python3
"""gen_sb_tables.py - generate the static-ISA dialect's abi
modules (seam stage S-C).

Reads the static backend's abi.json (the same file the ctypes
bridge loads) and emits two checked-in modules into the o3
interfaces tree:

- static_isa_tables.py: the tag/category/name/mnemonic tables
  as module dict constants (materialized into generated engines
  by the translator's module-const mechanism), plus the sb_*
  extern declarations. Each extern is a plain def tagged with
  @codon_cl_extern("<symbol>"): in Python-land its body forwards
  to the ctypes function the bridge's shim binds into _SB_LIB;
  in a generated engine the translator drops the body and emits
  a Codon @C declaration for the symbol, linked against
  libstatic_isa.so. All signatures are i64-flat by abi design.
  The tables also carry SB_CSR_INFO (V-1 link 7): the flat
  4096-entry CSR-legality table packed from pyisa's
  materialized RiscvISA._CSR_INFO dict, which this generator
  imports (the pymtl3 tree is placed on sys.path in main) -
  the one table whose source is the pyisa runtime rather
  than the abi.

- static_isa_compute.py: the per-category compute arms over
  the externs - the dialect port of the bridge's static_compute
  loop. Operand sourcing per field is the port of FUPool's
  _build_operands (the values the per-category Operands
  dataclasses carry into the bridge's getattr reads), resolved
  in the SOURCING table below; result assembly mirrors the
  bridge (fault check via sb_last_fault after every result
  call, bool_results as != 0, the self_csr_* mirrors stamped
  on the snapshot, everything else onto the ComputeResult).
  List-valued results are built element-wise through the
  backend's list-export pair (_len / _at).

  Vector values (V-0): a VecBits operand or result crosses
  the seam as VLEN // 64 consecutive i64 lanes, VLEN read
  from the abi's "vlen" stamp (pyisa's isa_config value,
  written by the static backend).  The tables module
  carries SB_VLEN / SB_VEC_LANES; a vec operand field
  expands to SB_VEC_LANES extern params, a vec result to
  SB_VEC_LANES consecutive sb_compute slots, and the
  generated compute arm sources a VecBits operand's lanes
  from od in dataclass field order (the k-th VecBits field
  occupies od[SB_VEC_LANES * k .. +SB_VEC_LANES)) and
  assembles a vec result from its lane slots.  An abi
  carrying vec fields without a usable vlen stamp is a
  configuration error: generation refuses (vec_lanes).

- static_isa_decode_tables.py (seam stage S-E): the per-class
  decode records Decode's six pyisa per-field functions serve
  (opClass, numSrcRegs/numDestRegs, src/dest reg specs,
  branch flags, branch_target presence), as tables over the
  FULL class-tag space - the tag sb_decode_tag returns is the
  index in the sorted class-name map (all 919 classes; the
  abi tables above are sparse over the 393 compute-served
  tags because snapshot/compute only serve those, but the
  decode functions serve every class, vector included).
  Sources are two more generated files of the same ISA
  description: isa_header.py (the per-class literals, the
  Is<flag> assignments the parser's branchFlags derive from,
  branch_target presence) and static_isa.codon (the bitfield
  extractors' (hi, lo) for every spec field name).

Usage: gen_sb_tables.py [--abi PATH] [--out-dir DIR]
Defaults: the in-tree abi.json and interfaces directory.
"""
import argparse
import ast
import json
import os
import re
import sys

MASK = "0xFFFFFFFFFFFFFFFF"

# Operand-field sourcing: field name -> expression over
# (snap, od). Mirrors fu_pool_cl._build_operands arm by arm,
# including the dataclass defaults for fields the arms never
# set (csr_num, fm, mstatus all default 0 in the pyisa
# phase dataclasses, and the bridge's getattr reads those 0s).
DEFAULT_SRC = {
    # V-3a: the vec-LSU dataclasses' base field is the RS1
    # source value (the RO-Mem pack places it at od[0]).
    "base": "_od(od, 0)",
    "src_val_0": "_od(od, 0)",
    "src_val_1": "_od(od, 1)",
    "src_val_2": "_od(od, 2)",
    "imm": "snap.imm",
    "pc_val": "snap.pc",
    "npc_val": "snap.npc",
    "csr_val": "snap.csr_val",
    "csr_num": "0",
    "frm": "_sb_frm(snap, od)",
    "jvt": "snap.jvt",
    "fm": "0",
    "pred": "snap.fence_pred",
    "succ": "snap.fence_succ",
    "priv_mode": "snap.priv_mode",
    "mepc": "snap.mepc",
    "sepc": "snap.sepc",
    "mstatus": "0",
    "mstatus_tsr": "snap.mstatus_tsr",
    # SYSTEM_VSETVL: the model's _build_operands arm is broken
    # (it passes old_vl/old_vtype/imm kwargs the SystemVsetvl-
    # Operands dataclass does not carry - a TypeError if ever
    # executed), so there is no live behavior to mirror; the
    # arm's intent is old_vtype -> vtype_val, old_vl -> csr_vl.
    "vtype_val": "snap.old_vtype",
    "csr_vl": "snap.old_vl",
    # ZCMP_STACK: sp is the class's sole source register
    # (StackPointerReg spec -> od[0], the same value src_val_0
    # carries - pyisa's phased reader _read_zcmp_stack sources
    # it identically); num_regs / stack_op are getattr-
    # default-0 attributes the classes never set, and the
    # compute bodies recompute both from the word in any case.
    "sp": "_od(od, 0)",
    "num_regs": "0",
    "stack_op": "0",
    # VEC_ALU_VV: vl / vtype source from the snapshot's
    # old_vl / old_vtype - the vsetvl-stamped values the
    # SYSTEM_VSETVL arm already trusts (V-2a; at V-0 they
    # had no dialect source and defaulted to 0).  vm is
    # the encoding word's bit 25.  scalar_val joins
    # src_val_0 at od[0]: in the model's operands_data
    # the scalar source rides the first source slot, and
    # the .vx bodies read both names for the same value.
    "vl": "snap.old_vl",
    "vtype": "snap.old_vtype",
    "vm": "(snap.mach_inst >> 25) & 1",
    "scalar_val": "_od(od, 0)",
}

# Categories whose float sources _build_operands NaN-boxes
# (D8) before the dataclass is built.
NANBOX_CATS = {"FPU_RR", "FPU_RI", "FPU_FMA", "FPU_COMPARE"}

FIXED_EXTERNS = [
    ("sb_decode_tag", ["mach_inst", "rv_type", "enable_zcd"]),
    ("sb_tag_word_fields", ["tag", "mach_inst"]),
    ("sb_tag_imm", ["tag", "mach_inst"]),
    ("sb_tag_consts", ["tag"]),
    ("sb_last_fault", []),
]


def vec_lanes(abi):
    """i64 lanes per VecBits value at the seam: VLEN // 64
    from the abi's "vlen" stamp (pyisa's isa_config, via
    the static backend).  Returns None when no category
    carries vec fields and the stamp is absent/unusable;
    a category carrying vec fields without a usable stamp
    is a configuration error - generation refuses rather
    than emitting a wrong-arity seam."""
    vlen = abi.get("vlen")
    lanes = None
    if isinstance(vlen, int) and not isinstance(vlen, bool) \
            and vlen >= 64 and vlen % 64 == 0:
        lanes = vlen // 64
    has_vec = any(
        info.get("vec_operands") or info.get("vec_results")
        for info in abi["categories"].values())
    if has_vec and lanes is None:
        raise SystemExit(
            "gen_sb_tables: the abi carries vec fields but "
            f"its vlen stamp is unusable ({vlen!r}); refusing "
            "to generate a wrong-arity seam")
    return lanes


def _result_slots(info, lanes):
    """(slot, field) per result field, in field order: a
    vec field occupies `lanes` consecutive sb_compute
    slots, every other field one (a list field included -
    its _len / _at exports are named by field index, but
    the slot still advances by one)."""
    vec = set(info.get("vec_results") or ())
    out = []
    slot = 0
    for rf in info["results"]:
        out.append((slot, rf))
        slot += lanes if rf in vec else 1
    return out


def compute_slots(info, lanes=1):
    """Result slots that have a scalar sb_compute_<CAT>_<j>
    export: every result except the list-valued ones (the
    abi's list_results names them - ZCMP_STACK's reg_list /
    reg_values), which the .so serves through the
    _len / _at export pair instead (see list_slots).  A
    vec result contributes one slot per lane."""
    listed = set(info.get("list_results") or [])
    vec = set(info.get("vec_results") or ())
    out = []
    for slot, rf in _result_slots(info, lanes):
        if rf in listed:
            continue
        if rf in vec:
            out.extend(range(slot, slot + lanes))
        else:
            out.append(slot)
    return out


def list_slots(info):
    """(index, field) pairs for the list-valued results: the
    abi's list_results names them, and the static backend
    serves each through the sb_compute_<CAT>_<j>_len (the
    length) and sb_compute_<CAT>_<j>_at (element k) exports
    - its list-export form, re-evaluating the compute body
    statelessly per call."""
    listed = info.get("list_results") or []
    return [(j, rf) for j, rf in enumerate(info["results"])
            if rf in listed]


def extern_def(name, params):
    args = ", ".join(f"{p}: int" for p in params)
    ret = " -> int"
    call_args = ", ".join(f"{p} & {MASK}" for p in params)
    if call_args:
        body = f'    return _SB_LIB["{name}"]({call_args})'
    else:
        body = f'    return _SB_LIB["{name}"]()'
    return (f'@codon_cl_extern("{name}")\n'
            f"def {name}({args}){ret}:\n{body}\n")


def csr_info_packed(pymtl3_dir):
    """The flat SB_CSR_INFO table from pyisa's materialized
    RiscvISA._CSR_INFO dict (V-1 link 7): a List[int] of
    4096 entries, index = CSR address, -1 = absent (pyisa
    rejects the access), else the packed fields
    min_priv | read_only<<2 | rv32_only<<3 | rv64_only<<4.
    The dict's fifth field (virtual) is unpacked by pyisa
    but used by no check in validate_csr_access_for_prv,
    so it is not carried. The dialect entry
    sb_validate_csr_access serves pyisa's five rules over
    this table verbatim."""
    if pymtl3_dir not in sys.path:
        sys.path.insert(0, pymtl3_dir)
    from pyisa.riscv.riscv_isa import RiscvISA
    out = [-1] * 4096
    for csr, info in RiscvISA._CSR_INFO.items():
        min_priv, read_only, rv32_only, rv64_only, _virt = info
        out[csr] = (min_priv | (int(read_only) << 2)
                    | (int(rv32_only) << 3) | (int(rv64_only) << 4))
    return out


def gen_tables(abi, csr_packed=None):
    lanes = vec_lanes(abi)
    cats = abi["categories"]
    tag_to_cat = {}
    tag_to_name = {}
    name_to_tag = {}
    for cat, info in cats.items():
        for name, tag in info["tags"].items():
            assert tag not in tag_to_cat, f"tag {tag} in two categories"
            assert name not in name_to_tag, f"class {name} in two categories"
            tag_to_cat[tag] = cat
            tag_to_name[tag] = name
            name_to_tag[name] = tag
    mnemonics = abi["mnemonics"]
    # Tag numbering integrity: the abi tags are indices into
    # the sorted full class map (the numbering sb_decode_tag
    # returns, over every class in the mnemonics map) - the
    # fact the reserved UNKNOWN tag below extends.
    all_names = sorted(mnemonics)
    for name, tag in name_to_tag.items():
        assert all_names[tag] == name, \
            f"tag {tag} for {name} is not its sorted-map index"
    # The reserved UNKNOWN class (the decoder produced no
    # instruction): one past the decode-tag space, so
    # sb_decode_tag can never return it. The values are the
    # model's decided taxonomy entries (inst_snapshot_ifc's
    # UNKNOWN_CLASS / UNKNOWN_CATEGORY, mnemonic pyisa's own
    # "unknown"); it has no compute arm and no decode record
    # - compute_or_fault serves it by contract, and the
    # decode functions' unknown default is its record.
    unk_tag = len(all_names)
    assert unk_tag not in tag_to_name
    tag_to_name[unk_tag] = "Unknown"
    tag_to_cat[unk_tag] = "UNKNOWN"
    name_to_tag["Unknown"] = unk_tag
    mnemonics = dict(mnemonics)
    mnemonics["Unknown"] = "unknown"
    for name in name_to_tag:
        assert name in mnemonics, f"no mnemonic for {name}"
    # SB_CAT_LIST_RESULTS means: the category carries
    # list-valued results the generated externs do NOT
    # serve. Every list result gets its _len / _at extern
    # pair below, so a category is flagged only if it names
    # a list result outside its results list (an abi
    # inconsistency the flag then reports honestly).
    list_results = {}
    for c, i in cats.items():
        served = {rf for _j, rf in list_slots(i)}
        listed = i.get("list_results") or []
        list_results[c] = any(rf not in served for rf in listed)
    list_results["UNKNOWN"] = False

    L = []
    L.append('"""Static-ISA abi tables + extern declarations '
             '(GENERATED).')
    L.append("")
    L.append("Generated by tools/codon_cl/gen_sb_tables.py from")
    L.append("the static backend's abi.json - do not edit by hand;")
    L.append("regenerate when the abi changes.")
    L.append("")
    L.append("The dicts are the bridge's (static_isa.py) lookup")
    L.append("tables in dialect form: the translator materializes")
    L.append("them into generated engines as module constants.")
    L.append("")
    L.append("SB_UNKNOWN_* is the reserved decoder-unknown class,")
    L.append("one past the decode-tag space: decode failure is a")
    L.append("class in the taxonomy, served by compute_or_fault's")
    L.append("contract arm - it has no sb_compute arm and no")
    L.append("decode-table record.")
    L.append("")
    L.append("SB_CSR_INFO is the flat CSR-legality table (V-1")
    L.append("link 7): 4096 entries, index = CSR address, -1 =")
    L.append("absent, else min_priv | read_only<<2 |")
    L.append("rv32_only<<3 | rv64_only<<4, packed from pyisa's")
    L.append("materialized RiscvISA._CSR_INFO. The dialect's")
    L.append("sb_validate_csr_access serves pyisa's")
    L.append("validate_csr_access_for_prv rules over it. The")
    L.append("flat list form is deliberate (a dict module")
    L.append("constant is not materialized into engines - the")
    L.append("S-E lesson).")
    L.append("")
    L.append("The sb_* defs are the seam's extern declarations")
    L.append("(S-C): @codon_cl_extern names the C symbol in")
    L.append("libstatic_isa.so. In Python-land the def body runs:")
    L.append("it forwards to the ctypes function the bridge shim")
    L.append("(static_isa.bind_dialect_externs) bound into _SB_LIB")
    L.append("at import (a stub returning -1/0 when the .so is")
    L.append("absent, so sb_decode_tag doubles as the availability")
    L.append("probe). In a generated engine the translator emits")
    L.append("each def as a Codon @C declaration and drops the")
    L.append("body. Every signature is i64-flat by abi design; the")
    L.append("forwarder masks its arguments to 64 bits, matching")
    L.append("the bridge's ctypes conversion exactly.")
    L.append('"""')
    L.append("")
    L.append("")
    L.append("def codon_cl_extern(symbol):")
    L.append('    """Marker: this def is an extern declaration')
    L.append("    (see module docstring). The translator keys on")
    L.append('    the decorator name + symbol argument."""')
    L.append("    def wrap(fn):")
    L.append("        fn._codon_cl_extern_symbol = symbol")
    L.append("        return fn")
    L.append("    return wrap")
    L.append("")
    L.append("")
    L.append("# name -> ctypes callable, filled by the bridge shim")
    L.append("# at import (see the footer). Python-land only: no")
    L.append("# translated body references it (extern bodies are")
    L.append("# dropped at generation).")
    L.append("_SB_LIB = {}")
    L.append("")
    L.append("SB_EXTERN_NAMES = [")
    names = [n for n, _ in FIXED_EXTERNS]
    for cat, info in cats.items():
        for j in compute_slots(info, lanes):
            names.append(f"sb_compute_{cat}_{j}")
        for j, _rf in list_slots(info):
            names.append(f"sb_compute_{cat}_{j}_len")
            names.append(f"sb_compute_{cat}_{j}_at")
    for n in names:
        L.append(f'    "{n}",')
    L.append("]")
    L.append("")
    L.append(f"SB_UNKNOWN_TAG = {unk_tag}")
    L.append('SB_UNKNOWN_CLASS = "Unknown"')
    L.append('SB_UNKNOWN_CATEGORY = "UNKNOWN"')
    L.append("")
    if lanes is not None:
        L.append("# The abi's vlen stamp (pyisa's isa_config,")
        L.append("# via the static backend): a VecBits operand")
        L.append("# or result crosses the seam as SB_VEC_LANES")
        L.append("# consecutive i64 lanes - operand lanes are")
        L.append("# the extern's op<i>_<k> params, a vec result")
        L.append("# occupies SB_VEC_LANES consecutive")
        L.append("# sb_compute slots (see gen_sb_tables.py).")
        L.append(f"SB_VLEN = {abi['vlen']}")
        L.append(f"SB_VEC_LANES = {lanes}")
        L.append("")
    for dname, d in (("SB_TAG_TO_CATEGORY", tag_to_cat),
                     ("SB_TAG_TO_NAME", tag_to_name),
                     ("SB_NAME_TO_TAG", name_to_tag),
                     ("SB_MNEMONICS", mnemonics),
                     ("SB_CAT_LIST_RESULTS", list_results)):
        L.append(f"{dname} = {{")
        for k in sorted(d, key=lambda x: str(x)):
            L.append(f"    {k!r}: {d[k]!r},")
        L.append("}")
        L.append("")
    if csr_packed is not None:
        L.append("SB_CSR_INFO = [")
        for i in range(0, len(csr_packed), 16):
            L.append("    " + ", ".join(
                str(v) for v in csr_packed[i:i + 16]) + ",")
        L.append("]")
        L.append("")
    for name, params in FIXED_EXTERNS:
        L.append(extern_def(name, params))
    for cat, info in cats.items():
        vec_ops = set(info.get("vec_operands") or ())
        params = ["tag", "mach_inst", "rv_type"]
        for i, f in enumerate(info["operands"]):
            if f in vec_ops:
                params += [f"op{i}_{k}" for k in range(lanes)]
            else:
                params.append(f"op{i}")
        for j in compute_slots(info, lanes):
            L.append(extern_def(f"sb_compute_{cat}_{j}", params))
        for j, _rf in list_slots(info):
            L.append(extern_def(f"sb_compute_{cat}_{j}_len", params))
            L.append(extern_def(f"sb_compute_{cat}_{j}_at",
                                params + ["k"]))
    L.append("")
    L.append("# Python-land binding: fill _SB_LIB from the")
    L.append("# bridge's ctypes lib (or stubs when the .so is")
    L.append("# absent). Import must never fail the model, so a")
    L.append("# binding failure leaves _SB_LIB partially filled")
    L.append("# and the seam degrades through the decode probe.")
    L.append("try:")
    L.append("    from . import static_isa as _sb_bridge")
    L.append("    _sb_bridge.bind_dialect_externs(globals())")
    L.append("except Exception:")
    L.append("    pass")
    L.append("")
    return "\n".join(L)


# V-4c disposition (a): the .vf FMA classes' scalar does
# not ride the od[0] overlay (vs1 owns lanes 0..1 in
# their pack), so the RO pack diverts it to od[8] and the
# generated VV arm sources scalar_val per-tag through
# _sb_vv_scalar. Exactly these eight tags.
_FMA_VF_CLASSES = (
    "Vfmacc_vf", "Vfmsac_vf", "Vfnmacc_vf", "Vfnmsac_vf",
    "Vfmadd_vf", "Vfmsub_vf", "Vfnmadd_vf", "Vfnmsub_vf",
)


def src_expr(cat, field):
    if cat in NANBOX_CATS and field.startswith("src_val_"):
        k = field[-1]
        return f"_sb_nan_box(_od(od, {k}), _sb_read_width(snap))"
    if cat == "FPU_FLOAT_TO_INT" and field == "src_val_0":
        return "_sb_f2i_src(snap, od)"
    if cat == "VEC_ALU_VV" and field == "scalar_val":
        return "_sb_vv_scalar(tag, od)"
    return DEFAULT_SRC[field]


def gen_compute(abi):
    lanes = vec_lanes(abi)
    cats = abi["categories"]
    L = []
    L.append('"""Static compute arms (GENERATED).')
    L.append("")
    L.append("Generated by tools/codon_cl/gen_sb_tables.py from")
    L.append("the static backend's abi.json - do not edit by hand.")
    L.append("")
    L.append("The dialect port of the bridge's static_compute")
    L.append("(static_isa.py): one arm per abi category, each")
    L.append("calling the category's sb_compute_<CAT>_<j> externs")
    L.append("in result order, checking sb_last_fault after every")
    L.append("call (a fault code returns the fault ComputeResult")
    L.append("immediately, as the bridge does), converting")
    L.append("bool_results with != 0, stamping the self_csr_*")
    L.append("mirrors on the snapshot, and setting the remaining")
    L.append("result fields on the ComputeResult. A list-valued")
    L.append("result (the abi's list_results - ZCMP_STACK's")
    L.append("reg_list / reg_values) is built through the")
    L.append("backend's list-export pair: sb_compute_<CAT>_<j>_len")
    L.append("gives the length, sb_compute_<CAT>_<j>_at(k) the")
    L.append("k-th element, each call fault-checked the same way.")
    L.append("A vec result (the abi's vec_results -")
    L.append("VEC_ALU_VV's vec_result) is assembled from its")
    L.append("SB_VEC_LANES consecutive lane slots, each")
    L.append("fault-checked like a scalar slot; a VecBits")
    L.append("operand's lanes are sourced from od in")
    L.append("dataclass field order (the k-th VecBits field")
    L.append("occupies od[SB_VEC_LANES * k .. +SB_VEC_LANES)).")
    L.append("Operand sourcing is the port of FUPool's")
    L.append("_build_operands (see gen_sb_tables.py's SOURCING")
    L.append("notes, incl. the SYSTEM_VSETVL judgment). rv_type is")
    L.append("1: the model's Decoder is constructed with defaults")
    L.append("(machInst.rv_type == 1 for every snapshot it can")
    L.append("produce), which is also the bridge's fallback value.")
    L.append('"""')
    L.append("")
    L.append("from .compute_result_ifc import ComputeResult")
    L.append("from pyisa.riscv.phase_dataclasses import VecBits")
    L.append("from .static_isa_tables import (")
    for n, _ in FIXED_EXTERNS:
        L.append(f"    {n},")
    for cat, info in cats.items():
        listed = {rf for _j, rf in list_slots(info)}
        vec_res = set(info.get("vec_results") or ())
        for j, (slot, rf) in enumerate(_result_slots(info, lanes)):
            if rf in listed:
                L.append(f"    sb_compute_{cat}_{j}_len,")
                L.append(f"    sb_compute_{cat}_{j}_at,")
            elif rf in vec_res:
                for k in range(lanes):
                    L.append(f"    sb_compute_{cat}_{slot + k},")
            else:
                L.append(f"    sb_compute_{cat}_{slot},")
    L.append(")")
    L.append("")
    L.append("")
    L.append("# Fault types are mcause values (RiscvISA.")
    L.append("# FAULT_TYPE_ILLEGAL_INSTRUCTION / _BREAKPOINT) -")
    L.append("# the values the bridge's fault results carry (S-D).")
    L.append("SB_FAULT_ILLEGAL = 2")
    L.append("SB_FAULT_BREAKPOINT = 3")
    L.append("")
    L.append("")
    L.append("def _od(od, k):")
    L.append("    return od[k] if len(od) > k else 0")
    L.append("")
    L.append("")
    L.append("def _sb_read_width(snap):")
    L.append('    """Port of fu_pool_cl._fp_inst_read_width."""')
    L.append("    name = snap.pyisa_class")
    L.append('    if name.endswith("_s"):')
    L.append("        return 32")
    L.append('    if name.endswith("_h"):')
    L.append("        return 16")
    L.append("    return 64")
    L.append("")
    L.append("")
    L.append("def _sb_nan_box(val, width):")
    L.append('    """Port of fu_pool_cl._nan_box_fp_operand')
    L.append('    (its seq argument is a no-op hook there)."""')
    L.append("    if width == 32:")
    L.append("        if ((val & 0xFFFFFFFFFFFFFFFF) >> 32) != 0xFFFFFFFF:")
    L.append("            return 0x7FC00000")
    L.append("        return val & 0xFFFFFFFF")
    L.append("    if width == 16:")
    L.append("        if ((val & 0xFFFFFFFFFFFFFFFF) >> 16) != 0xFFFFFFFFFFFF:")
    L.append("            return 0x7E00")
    L.append("        return val & 0xFFFF")
    L.append("    return val")
    L.append("")
    L.append("")
    L.append("def _sb_frm(snap, od):")
    L.append('    """The _frm computation of _build_operands."""')
    L.append("    idx = snap.num_src_regs - 1")
    L.append("    if idx < 0:")
    L.append("        idx = 0")
    L.append("    if 0 <= idx < len(od):")
    L.append("        return (od[idx] >> 5) & 7")
    L.append("    return 0")
    L.append("")
    L.append("")
    L.append("def _sb_f2i_src(snap, od):")
    L.append("    # FPU_FLOAT_TO_INT src_val_0: the fp_raw_read")
    L.append("    # arm of _build_operands.")
    L.append("    if snap.fp_raw_read:")
    L.append("        return _od(od, 0)")
    L.append("    return _sb_nan_box(_od(od, 0), _sb_read_width(snap))")
    L.append("")
    L.append("")
    fma_vf_tags = sorted(
        cats["VEC_ALU_VV"]["tags"][n] for n in _FMA_VF_CLASSES
        if n in cats["VEC_ALU_VV"]["tags"])
    L.append("def _sb_vv_scalar(tag, od):")
    L.append("    # V-4c disposition (a): the .vf FMA classes'")
    L.append("    # scalar rides od[8] (the RO pack's 9-lane")
    L.append("    # arm); every other VV class sources it")
    L.append("    # from od[0], the scalar overlay.")
    L.append("    if " + " or ".join(
        f"tag == {t}" for t in fma_vf_tags) + ":")
    L.append("        return _od(od, 8)")
    L.append("    return _od(od, 0)")
    L.append("")
    L.append("")
    L.append("def _sb_fault_result(fault_type):")
    L.append("    # The fault ComputeResult - the bridge's")
    L.append("    # _fault_result field-for-field (S-D).")
    L.append("    return ComputeResult(")
    L.append("        fault_detect=True,")
    L.append("        fault_type=fault_type,")
    L.append("        result_0=0,")
    L.append("        result_1=0,")
    L.append("        eff_addr=0,")
    L.append("        new_npc=0,")
    L.append("        branch_taken=False,")
    L.append("        new_csr_val=0,")
    L.append("        trap_detect=False,")
    L.append("        trap_type=0,")
    L.append("        trap_cause=0,")
    L.append("        flags=0,")
    L.append("    )")
    L.append("")
    def fault_check(indent):
        pad = " " * indent
        return [
            f"{pad}code = sb_last_fault()",
            f"{pad}if code == 1:",
            f"{pad}    return _sb_fault_result(SB_FAULT_ILLEGAL)",
            f"{pad}if code == 2:",
            f"{pad}    return _sb_fault_result(SB_FAULT_BREAKPOINT)",
        ]

    served = []
    for cat, info in cats.items():
        served.append(cat)
        fn = f"_sb_cat_{cat.lower()}"
        # V-5b: vd is a vec operand by type but NOT by lane
        # position - the RO-Vector pack places the old dest at
        # operands_data[9..10] (after the FMA .vf scalar's
        # lane 8), so it is excluded from the positional
        # vec_ops sequence and sourced explicitly below.
        vec_ops = [f for f in info["operands"]
                   if f in set(info.get("vec_operands") or ())
                   and f != "vd"]
        ops_parts = []
        for f in info["operands"]:
            if f == "vd":
                ops_parts.append("_od(od, 9)")
                ops_parts.append("_od(od, 10)")
            elif f in vec_ops:
                k = vec_ops.index(f)
                for lane in range(lanes):
                    ops_parts.append(
                        f"_od(od, {k * lanes + lane})")
            else:
                ops_parts.append(src_expr(cat, f))
        ops = ", ".join(ops_parts)
        head = "tag, snap.mach_inst & " + MASK + ", 1"
        if ops:
            head += ", " + ops
        listed = {rf for _j, rf in list_slots(info)}
        vec_res = set(info.get("vec_results") or ())
        L.append("")
        L.append(f"def {fn}(snap, od, tag):")
        for j, (slot, rf) in enumerate(_result_slots(info, lanes)):
            if rf in listed:
                L.append(f"    n_{rf} = sb_compute_{cat}_{j}_len({head})")
                L.extend(fault_check(4))
                L.append(f"    v_{rf} = []")
                L.append(f"    for _k in range(n_{rf}):")
                L.append(f"        v_{rf}.append("
                         f"sb_compute_{cat}_{j}_at({head}, _k))")
                L.extend(fault_check(8))
            elif rf in vec_res:
                for k in range(lanes):
                    L.append(f"    v_{rf}_{k} = "
                             f"sb_compute_{cat}_{slot + k}({head})")
                    L.extend(fault_check(4))
                L.append(f"    v_{rf}_vb = VecBits()")
                L.append("    for _vb_b in range(8):")
                for k in range(lanes):
                    L.append(
                        f"        v_{rf}_vb.set_element("
                        f"_vb_b + {8 * k}, "
                        f"(v_{rf}_{k} >> (8 * _vb_b)) & 0xFF, 8)")
                L.append(f"    v_{rf} = v_{rf}_vb.value")
            else:
                L.append(f"    v_{rf} = sb_compute_{cat}_{slot}({head})")
                L.extend(fault_check(4))
        L.append("    out = ComputeResult()")
        bools = set(info.get("bool_results", ()))
        for rf in info["results"]:
            # List-valued result-field rename: pyisa's vec
            # store Result names its data list store_data,
            # but the model's ComputeResult.store_data is
            # the scalar store datum - the list rides
            # vec_store_data (the field the in-tree
            # extractor reads).  Only list-valued results
            # rename; scalar store_data keeps its field.
            tgt = rf
            if rf in listed and rf == "store_data":
                tgt = "vec_store_data"
            if rf == "self_csr_num":
                L.append(f"    snap.csr_num = v_{rf}")
            elif rf == "self_csr_write_valid":
                L.append(f"    snap.csr_write_valid = v_{rf} != 0")
            elif rf in bools:
                L.append(f"    out.{tgt} = v_{rf} != 0")
            else:
                L.append(f"    out.{tgt} = v_{rf}")
        L.append("    return out")
    L.append("")
    L.append("")
    L.append("def sb_compute_by_category(cat, snap, od, tag):")
    for i, cat in enumerate(served):
        kw = "if" if i == 0 else "elif"
        L.append(f'    {kw} cat == "{cat}":')
        L.append(f"        return _sb_cat_{cat.lower()}(snap, od, tag)")
    L.append("    return None")
    L.append("")
    return "\n".join(L)


# ------------------------------------------------------------------
# Decode tables (S-E). See the module docstring for sources.
# ------------------------------------------------------------------

# BranchFlags field order (pyisa.riscv.runtime.BranchFlags) -
# the bit positions of SB_DECODE_BRANCH; bit 7 is the
# branch_target-presence flag.
_DECODE_BRANCH_FLAGS = [
    "IsBranch", "IsCall", "IsReturn", "IsCondControl",
    "IsUncondControl", "IsDirectControl", "IsIndirectControl",
]

# The runtime's constant register accessors (pyisa/riscv/
# runtime.py): StackPointerReg -> x2, ReturnAddrReg -> x1.
# Encoded as fields with lo = -1 and hi = the constant.
_DECODE_CONST_FIELDS = {"StackPointerReg": 2, "ReturnAddrReg": 1,
                        "A0Reg": 10, "A1Reg": 11}

_SPEC_RE = re.compile(
    r"^([A-Za-z][A-Za-z0-9_]*)(?:\s*([+-])\s*(\d+))?$")
_FIELD_DEF_RE = re.compile(
    r"def (\w+)\(machInst: int\) -> int:\n"
    r"    return sb_bits\(machInst, (\d+), (\d+)\)")


def _spec_class(spec):
    """The parser's per-operand reg-class rule (isa_parser
    ._reg_spec_class): first field name F* -> FLOAT(1),
    V* -> VEC(2), else INT(0)."""
    name = _SPEC_RE.match(spec).group(1)
    if name.startswith("F"):
        return 1
    if name.startswith("V"):
        return 2
    return 0


def gen_decode_tables(abi, header_src, codon_src):
    tree = ast.parse(header_src)
    cls_nodes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    names = sorted(n.name for n in cls_nodes)
    assert names == sorted(abi["mnemonics"].keys()), \
        "isa_header class set != abi mnemonics key set"
    by_name = {n.name: n for n in cls_nodes}

    # Bitfield (hi, lo) per field name, from the static
    # backend's emitted extractors in static_isa.codon.
    field_bits = {m.group(1): (int(m.group(2)), int(m.group(3)))
                  for m in _FIELD_DEF_RE.finditer(codon_src)}

    records = {}
    for name in names:
        node = by_name[name]
        vals = {}
        flags = set()
        for sub in ast.walk(node):
            if not (isinstance(sub, ast.Assign) and len(sub.targets) == 1):
                continue
            t = sub.targets[0]
            if not (isinstance(t, ast.Attribute)
                    and isinstance(t.value, ast.Name)
                    and t.value.id == "self"):
                continue
            attr = t.attr
            if attr in ("opClass", "numSrcRegs", "numDestRegs",
                        "srcRegSpecs", "destRegSpecs"):
                v = ast.literal_eval(sub.value)
                if attr in vals:
                    assert vals[attr] == v, \
                        f"{name}.{attr}: conflicting literals"
                vals[attr] = v
            elif attr in _DECODE_BRANCH_FLAGS:
                v = ast.literal_eval(sub.value)
                assert v is True, \
                    f"{name}.{attr}: non-True assignment {v!r}"
                flags.add(attr)
        for attr in ("opClass", "numSrcRegs", "numDestRegs",
                     "srcRegSpecs", "destRegSpecs"):
            assert attr in vals, f"{name}: missing {attr}"
        assert isinstance(vals["opClass"], str)
        assert isinstance(vals["numSrcRegs"], int)
        assert isinstance(vals["numDestRegs"], int)
        assert vals["numSrcRegs"] < 65536
        assert vals["numDestRegs"] < 65536
        has_bt = any(isinstance(n2, ast.FunctionDef)
                     and n2.name == "branch_target" for n2 in node.body)
        mask = 0
        for i, f in enumerate(_DECODE_BRANCH_FLAGS):
            if f in flags:
                mask |= 1 << i
        if has_bt:
            mask |= 1 << 7
        records[name] = (vals, mask)

    # Field universe over every spec string, in first-ident
    # order of appearance; codes assigned sorted by name.
    field_names = set()
    for name in names:
        vals, _ = records[name]
        for spec in vals["srcRegSpecs"] + vals["destRegSpecs"]:
            m = _SPEC_RE.match(spec)
            assert m, f"{name}: unparseable reg spec {spec!r}"
            field_names.add(m.group(1))
    field_code = {f: i for i, f in enumerate(sorted(field_names))}
    field_hi = []
    field_lo = []
    for f in sorted(field_names):
        if f in _DECODE_CONST_FIELDS:
            field_hi.append(_DECODE_CONST_FIELDS[f])
            field_lo.append(-1)
        else:
            assert f in field_bits, f"no extractor for field {f}"
            hi, lo = field_bits[f]
            field_hi.append(hi)
            field_lo.append(lo)

    def pack(spec):
        m = _SPEC_RE.match(spec)
        delta = 0
        if m.group(2):
            delta = int(m.group(3)) * (1 if m.group(2) == "+" else -1)
        assert -32 <= delta <= 31, f"spec delta out of range: {spec!r}"
        return (field_code[m.group(1)] | ((delta & 0x3F) << 5)
                | (_spec_class(spec) << 11))

    L = []
    L.append('"""Static decode tables (GENERATED, seam S-E).')
    L.append("")
    L.append("Generated by tools/codon_cl/gen_sb_tables.py from")
    L.append("isa_header.py + static_isa.codon - do not edit by")
    L.append("hand; regenerate when the ISA description changes.")
    L.append("")
    L.append("The per-class records Decode's six pyisa per-field")
    L.append("decode functions serve, keyed by class tag (the")
    L.append("index in the sorted class-name map - the numbering")
    L.append("sb_decode_tag returns, over ALL classes; the abi")
    L.append("tables in static_isa_tables are sparse over the")
    L.append("compute-served subset because snapshot/compute")
    L.append("serve only those). An absent key is the function's")
    L.append("unknown-instruction default.")
    L.append("")
    L.append("SB_DECODE_OPCLASS: tag -> opClass string.")
    L.append("SB_DECODE_NUMS: tag -> numSrcRegs | numDestRegs << 16.")
    L.append("SB_DECODE_SRC_FLAT / SB_DECODE_DEST_FLAT with")
    L.append("SB_DECODE_SRC_SPAN / SB_DECODE_DEST_SPAN: the")
    L.append("per-operand reg specs in flat form - SPAN maps a")
    L.append("tag to offset | count << 40 into the FLAT list")
    L.append("(the flat form because a dict-of-lists module")
    L.append("constant is not materialized into generated")
    L.append("engines; scalar dicts and flat lists are). Each")
    L.append("FLAT entry packs one operand: field_code (bits")
    L.append("0-4) | delta (bits 5-10, signed) | reg_class")
    L.append("(bits 11-12; 0=INT, 1=FLOAT, 2=VEC - the parser's")
    L.append("_reg_spec_class rule). The field value is bits")
    L.append("[SB_DECODE_FIELD_HI[code]:SB_DECODE_FIELD_LO[code]]")
    L.append("of the instruction word, plus delta; a field with")
    L.append("LO = -1 is a constant (HI is the value: the runtime's")
    L.append("StackPointerReg = 2, ReturnAddrReg = 1).")
    L.append("SB_DECODE_BRANCH: tag -> branch-flag mask in")
    L.append("BranchFlags field order (isBranch, isCall, isReturn,")
    L.append("isCondControl, isUncondControl, isDirectControl,")
    L.append("isIndirectControl) | (1 << 7) when the class defines")
    L.append("a branch_target method.")
    L.append('"""')
    L.append("")
    L.append(f"SB_DECODE_FIELD_HI = {field_hi!r}")
    L.append(f"SB_DECODE_FIELD_LO = {field_lo!r}")
    L.append("")
    for dname, keyfn in (
            ("SB_DECODE_OPCLASS", lambda v, m: v["opClass"]),
            ("SB_DECODE_NUMS",
             lambda v, m: v["numSrcRegs"] | (v["numDestRegs"] << 16)),
            ("SB_DECODE_BRANCH", lambda v, m: m)):
        L.append(f"{dname} = {{")
        for tag, name in enumerate(names):
            vals, mask = records[name]
            v = keyfn(vals, mask)
            if v in (0, [], "No_OpClass"):
                continue
            L.append(f"    {tag}: {v!r},")
        L.append("}")
        L.append("")
    for specs_key, base in (("srcRegSpecs", "SB_DECODE_SRC"),
                            ("destRegSpecs", "SB_DECODE_DEST")):
        flat = []
        span = {}
        for tag, name in enumerate(names):
            vals, _mask = records[name]
            specs = vals[specs_key]
            if not specs:
                continue
            span[tag] = len(flat) | (len(specs) << 40)
            flat.extend(pack(s) for s in specs)
        L.append(f"{base}_FLAT = {flat!r}")
        L.append("")
        L.append(f"{base}_SPAN = {{")
        for tag in sorted(span):
            L.append(f"    {tag}: {span[tag]},")
        L.append("}")
        L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "..", "..", "pymtl3")
    ap.add_argument("--abi", default=os.path.join(
        base, "pyisa", "out", "riscv", "static_isa.codon.abi.json"))
    ap.add_argument("--header", default=os.path.join(
        base, "pyisa", "out", "riscv", "isa_header.py"))
    ap.add_argument("--codon", default=os.path.join(
        base, "pyisa", "out", "riscv", "static_isa.codon"))
    ap.add_argument("--out-dir", default=os.path.join(
        base, "o3", "interfaces"))
    a = ap.parse_args()
    with open(a.abi) as f:
        abi = json.load(f)
    csr_packed = csr_info_packed(os.path.abspath(base))
    with open(os.path.join(a.out_dir, "static_isa_tables.py"), "w") as f:
        f.write(gen_tables(abi, csr_packed))
    with open(os.path.join(a.out_dir, "static_isa_compute.py"), "w") as f:
        f.write(gen_compute(abi))
    with open(a.header) as f:
        header_src = f.read()
    with open(a.codon) as f:
        codon_src = f.read()
    with open(os.path.join(a.out_dir, "static_isa_decode_tables.py"),
              "w") as f:
        f.write(gen_decode_tables(abi, header_src, codon_src))
    print(f"wrote static_isa_tables.py + static_isa_compute.py "
          f"+ static_isa_decode_tables.py to {a.out_dir}")


if __name__ == "__main__":
    main()

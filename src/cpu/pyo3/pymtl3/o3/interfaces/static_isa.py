"""Static-ISA bridge: the F2 seam wiring (Codon static backend).

Loads the Codon-compiled static ISA module (libstatic_isa.so,
emitted by pyisa's generator with --static-out from the same
.isa source as the Python backend) and serves the two seam
operations the execute region needs:

- static_snapshot(mach_inst): materialize an InstSnapshot from
  the static decode + per-tag tables, replacing the Dispatch
  re-decode through pyisa.  Only offered for classes that also
  have a static compute (the snapshot then carries no pyisa
  back-reference, so FUPool must be able to finish the job).
- static_compute(snap, operands): run the class's static
  compute and return a result namespace shaped exactly like
  the pyisa phase Result (plus the csr_num / csr_write_valid
  seam mirrors applied to the snapshot).  Raises
  IllegalInstFault / BreakpointFault exactly as pyisa
  compute() does; returns None when the class is not covered,
  in which case the caller uses the pyisa path unchanged.

Everything degrades to None when the .so or its abi.json is
absent, so the model runs purely on pyisa until the static
module is built into pyisa/out/riscv/ (or PYO3_STATIC_ISA_SO /
PYO3_STATIC_ISA_ABI point elsewhere).  Export values cross as
signed i64, matching the sign-extended convention of the
pyisa results; list-valued results are not served (no emitted
category carries one today) and fall back to pyisa.
"""

import ctypes
import json
import os
from types import SimpleNamespace

from .inst_snapshot_ifc import InstSnapshot

_MASK64 = (1 << 64) - 1
_lib = None
_abi = None
_tried = False
_tag_to_cat = {}
_tag_to_name = {}
_covered = set()


def _load():
    global _lib, _abi, _tried
    if _tried:
        return _lib is not None
    _tried = True
    so = os.environ.get("PYO3_STATIC_ISA_SO")
    abi_path = os.environ.get("PYO3_STATIC_ISA_ABI")
    if so is None:
        base = os.path.join(
            os.path.dirname(__file__), "..", "..", "pyisa", "out", "riscv"
        )
        so = os.path.join(base, "libstatic_isa.so")
        abi_path = os.path.join(base, "static_isa.codon.abi.json")
    if not (os.path.exists(so) and abi_path and os.path.exists(abi_path)):
        return False
    try:
        _lib = ctypes.CDLL(so)
        with open(abi_path) as f:
            _abi = json.load(f)
    except Exception:
        _lib = None
        _abi = None
        return False
    _lib.sb_last_fault.argtypes = []
    _lib.sb_last_fault.restype = ctypes.c_int64
    _lib.sb_decode_tag.argtypes = [ctypes.c_int64] * 3
    _lib.sb_decode_tag.restype = ctypes.c_int64
    _lib.sb_tag_word_fields.argtypes = [ctypes.c_int64] * 2
    _lib.sb_tag_word_fields.restype = ctypes.c_int64
    _lib.sb_tag_imm.argtypes = [ctypes.c_int64] * 2
    _lib.sb_tag_imm.restype = ctypes.c_int64
    _lib.sb_tag_consts.argtypes = [ctypes.c_int64]
    _lib.sb_tag_consts.restype = ctypes.c_int64
    for cat, info in _abi["categories"].items():
        for name, tag in info["tags"].items():
            _tag_to_cat[tag] = cat
            _tag_to_name[tag] = name
            if not info.get("list_results"):
                _covered.add(name)
    return True


def available():
    return _load()


def covers(snap):
    """True when the static module can compute snap's class
    (used to widen FUPool's compute gate for snapshots that
    carry no pyisa back-reference)."""
    if not _load():
        return False
    info = _abi["categories"].get(snap.category)
    return (
        info is not None
        and snap.pyisa_class in info["tags"]
        and not info.get("list_results")
    )


def static_snapshot(mach_inst, rv_type=1, enable_zcd=1):
    """InstSnapshot from the static tables, or None.

    Population mirrors snapshot_from_pyisa field-for-field:
    word-dependent fields (imm, fence_pred, fence_succ) come
    from the per-tag __init__-binding dispatch; the rest from
    the per-tag constant tables and the abi.  csr_num is 0 at
    population (pyisa sets it in compute, not __init__), and
    .flags is 0 for every class at construction (censused).
    Offered only when the decoded class has a static compute.
    """
    if not _load():
        return None
    tag = _lib.sb_decode_tag(mach_inst & _MASK64, rv_type, enable_zcd)
    if tag < 0:
        return None
    cat = _tag_to_cat.get(tag)
    if cat is None:
        return None
    name = _tag_to_name[tag]
    if name not in _covered:
        return None
    info = _abi["categories"][cat]
    packed = _lib.sb_tag_word_fields(tag, mach_inst & _MASK64) & _MASK64
    imm_raw = _lib.sb_tag_imm(tag, mach_inst & _MASK64)
    if (packed >> 25) & 1:
        # Sltiu shape: __init__ masks the sign-extended imm to
        # unsigned 64-bit; the stored value is the unsigned one.
        imm = imm_raw & _MASK64
    else:
        imm = imm_raw
    consts = _lib.sb_tag_consts(tag)
    if (packed >> 24) & 1:
        # The class's __init__ assigns word-dependent fields;
        # the arm's mask is authoritative.
        is_mask = (packed >> 16) & 0xFF
    else:
        is_mask = (consts >> 24) & 0xFF
    is_order = _abi["is_order"]
    flags = {
        fname: bool(is_mask & (1 << i)) for i, fname in enumerate(is_order)
    }
    return InstSnapshot(
        category=cat,
        pyisa_class=name,
        mnemonic=_abi["mnemonics"].get(name, ""),
        imm=imm,
        csr_num=0,
        mach_inst=mach_inst,
        is_acquire=flags["IsAcquire"],
        is_atomic=flags["IsAtomic"],
        is_control=flags["IsControl"],
        is_floating=flags["IsFloating"],
        is_lr=flags["IsLR"],
        is_non_speculative=flags["IsNonSpeculative"],
        is_release=flags["IsRelease"],
        is_sc=flags["IsSC"],
        fence_pred=packed & 0xFF,
        fence_succ=(packed >> 8) & 0xFF,
        old_vl=0,
        old_vtype=0,
        flags=0,
        num_src_regs=consts & 0xFF,
        num_dest_regs=(consts >> 8) & 0xFF,
        csr_write_valid=False,
        pyisa_inst=None,
    )


def static_compute(snap, operands):
    """Static compute for snap's class: a result namespace, or
    None when uncovered.  Faults raise the pyisa fault classes,
    exactly as compute() does."""
    if not _load():
        return None
    info = _abi["categories"].get(snap.category)
    if info is None:
        return None
    tag = info["tags"].get(snap.pyisa_class)
    if tag is None:
        return None
    if info.get("list_results"):
        return None
    rv_type = 1
    if snap.pyisa_inst is not None:
        try:
            rv_type = int(snap.pyisa_inst.machInst.rv_type)
        except Exception:
            pass
    args = [tag, snap.mach_inst & _MASK64, rv_type]
    for f in info["operands"]:
        args.append(ctypes.c_int64(int(getattr(operands, f)) & _MASK64).value)
    values = {}
    for j, rf in enumerate(info["results"]):
        fn = getattr(_lib, f"sb_compute_{snap.category}_{j}")
        fn.argtypes = [ctypes.c_int64] * len(args)
        fn.restype = ctypes.c_int64
        val = fn(*args)
        code = _lib.sb_last_fault()
        if code == 1:
            from pyisa.riscv.runtime import IllegalInstFault

            raise IllegalInstFault("static compute", snap.mach_inst)
        if code == 2:
            from pyisa.riscv.runtime import BreakpointFault

            raise BreakpointFault("static compute", snap.mach_inst)
        if rf in info.get("bool_results", ()):
            val = bool(val)
        values[rf] = val
    # Seam mirrors: the values compute() would have stamped on
    # the pyisa object, applied to the snapshot here instead.
    if "self_csr_num" in values:
        snap.csr_num = values.pop("self_csr_num")
    if "self_csr_write_valid" in values:
        snap.csr_write_valid = bool(values.pop("self_csr_write_valid"))
    return SimpleNamespace(**values)

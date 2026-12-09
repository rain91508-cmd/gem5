"""Static-ISA bridge: the F2 seam wiring (Codon static backend).

Loads the Codon-compiled static ISA module (libstatic_isa.so,
emitted by pyisa's generator with --static-out from the same
.isa source as the Python backend) and serves the two seam
operations the execute region needs:

- static_snapshot(mach_inst): materialize an InstSnapshot from
  the static decode + per-tag tables, replacing the Dispatch
  re-decode through pyisa.  Only offered for classes that also
  have a static compute (population and compute coverage are
  the same set).
- static_compute(snap, operands): run the class's static
  compute and return a ComputeResult (the flat seam contract,
  compute_result_ifc) built from the abi result fields, with
  the csr_num / csr_write_valid seam mirrors applied to the
  snapshot.  A compute fault (sb fault code 1/2) becomes the
  fault ComputeResult (S-D: the fault is a result, not
  raised); returns None when the class is not covered.
- pyisa_compute(inst, snap, operands): the pyisa compute in
  the same contract — runs inst.compute() on the live pyisa
  Instruction the CALLER holds, applies the csr seam mirrors
  to the snapshot, and adapts the per-category Result to a
  ComputeResult (compute_result_from_pyisa).  Raises exactly
  as compute() does.  DIFFERENTIAL-GATE entry only (the
  no-handle contract, 2026-12-06): no model execution path
  calls it — the snapshot carries no pyisa back-reference
  for it to read.
- compute_or_fault(snap, operands): the one compute entry
  the model calls (S-D) — the static backend serves the
  class, a fault on that path is returned as the fault
  ComputeResult (the 2026-12-01 ruling: the fault returns
  as a result, not raised), and a class the backend does
  NOT cover raises AssertionError naming the instruction
  (no-handle contract, user ruling 2026-12-06: there is no
  pyisa fallback; the assertion is the discovery mechanism
  for what the tests depend on).  One class is served ahead
  of the coverage question: UNKNOWN (the decoder produced
  no instruction - a class in the taxonomy, stamped by the
  snapshot factory) returns the illegal-instruction fault
  result, because for that class the fault IS the execution
  semantics.  The assertion therefore names exactly a KNOWN
  class the backend does not serve; a still-empty class is
  a construction error and asserts as one.

Population degrades to None when the .so or its abi.json is
absent (Dispatch then re-decodes through pyisa for the flat
fields), but compute does NOT degrade: with no static
coverage — including an absent .so — compute_or_fault
raises AssertionError.  Export values cross as signed i64,
matching the sign-extended convention of the pyisa results;
list-valued results (ZCMP_STACK's reg_list / reg_values)
are served through the backend's list-export pair —
sb_compute_<CAT>_<j>_len for the length, _at(k) per
element, each call fault-checked like a scalar slot.
Cm_jt / Cm_jalt are covered (categories JUMP_CJ /
JUMP_JALR; jvt is forwarded from the operands dataclass
like every other field), and Vmv1r_v is covered since
V-0 (category VEC_ALU_VV, admitted one class at a time
by the backend's allowlist) and the 219 integer
classes since V-2, the vec-LSU classes since V-3
(32 at V-3a, the 32 strided classes re-admitted at
V-5a, the 15 authored single-dest classes at V-5e),
the 100 vector FP classes since V-4 (49 at V-4a, 51
at V-4b, all in VEC_ALU_VV; V-4c carries them
end-to-end through the model's operand channel),
the four extract classes and Vcompress_vm since
V-5c - 797 of the 919 classes in all, 404 of the
526 vector classes. The coverage boundary is
exactly the 122 named exceptions of the (V)
close-out, every one owned by the register-group /
LMUL program; the registry lives in
static_isa_dialect's boundary note and is enforced
against the abi by the close-out audit.  A VecBits operand
or result crosses the seam as VLEN // 64 consecutive
i64 lanes (the abi's "vlen" stamp - pyisa's isa_config
value, via the static backend); a vec-carrying abi
without a usable stamp leaves those categories
uncovered here.
"""

import ctypes
import json
import os

from .compute_result_ifc import ComputeResult
from .inst_snapshot_ifc import (
    UNKNOWN_CATEGORY,
    UNKNOWN_CLASS,
    InstSnapshot,
)

_MASK64 = (1 << 64) - 1
_lib = None
_abi = None
_tried = False
_tag_to_cat = {}
_tag_to_name = {}
_covered = set()
_vec_lanes = 0
_vec_ok = True


def _load():
    global _lib, _abi, _tried, _vec_lanes, _vec_ok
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
    vlen = _abi.get("vlen")
    if any(
        info.get("vec_operands") or info.get("vec_results")
        for info in _abi["categories"].values()
    ):
        if (
            isinstance(vlen, int)
            and not isinstance(vlen, bool)
            and vlen >= 64
            and vlen % 64 == 0
        ):
            _vec_lanes = vlen // 64
        else:
            _vec_ok = False
    for cat, info in _abi["categories"].items():
        vec_cat = bool(
            info.get("vec_operands") or info.get("vec_results"))
        for name, tag in info["tags"].items():
            _tag_to_cat[tag] = cat
            _tag_to_name[tag] = name
            if vec_cat and not _vec_ok:
                continue
            _covered.add(name)
    return True


def available():
    return _load()


def covers(snap):
    """True when the static module can compute snap's class
    (the coverage predicate; compute_or_fault itself asserts
    on an uncovered class — no-handle contract, 2026-12-06)."""
    if not _load():
        return False
    info = _abi["categories"].get(snap.category)
    if info is None:
        return False
    if (info.get("vec_operands") or info.get("vec_results")) \
            and not _vec_ok:
        return False
    return snap.pyisa_class in info["tags"]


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
        # The word does not decode (the lib IS loaded - the
        # _load() gate above is what reports absence):
        # population mirrors snapshot_from_pyisa of the
        # decoder's base Instruction - the UNKNOWN-stamped
        # snapshot (decode failure is a class, not an
        # absence).  Every other field is the base
        # Instruction's default, which is the InstSnapshot
        # default as well.
        return InstSnapshot(
            category=UNKNOWN_CATEGORY,
            pyisa_class=UNKNOWN_CLASS,
            mnemonic="unknown",
            mach_inst=mach_inst,
        )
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
    )


def _pending_fault():
    """The fault ComputeResult for the sb fault code the
    last export call left pending (1 = illegal instruction,
    2 = breakpoint), or None when the call did not fault
    (S-D: the fault is a result, not raised)."""
    code = _lib.sb_last_fault()
    if code == 1:
        from pyisa.riscv.riscv_isa import RiscvISA

        return _fault_result(
            RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
        )
    if code == 2:
        from pyisa.riscv.riscv_isa import RiscvISA

        return _fault_result(RiscvISA.FAULT_TYPE_BREAKPOINT)
    return None


def _list_compute(cat, j, args):
    """One list-valued result through the backend's
    list-export pair: sb_compute_<CAT>_<j>_len returns the
    length, sb_compute_<CAT>_<j>_at(k) the k-th element,
    each call fault-checked exactly like a scalar slot.
    Returns the list, or the fault ComputeResult."""
    fn = getattr(_lib, f"sb_compute_{cat}_{j}_len")
    fn.argtypes = [ctypes.c_int64] * len(args)
    fn.restype = ctypes.c_int64
    n = fn(*args)
    fault = _pending_fault()
    if fault is not None:
        return fault
    fn = getattr(_lib, f"sb_compute_{cat}_{j}_at")
    fn.argtypes = [ctypes.c_int64] * (len(args) + 1)
    fn.restype = ctypes.c_int64
    out = []
    for k in range(n):
        out.append(fn(*(args + [k])))
        fault = _pending_fault()
        if fault is not None:
            return fault
    return out


def static_compute(snap, operands):
    """Static compute for snap's class: a ComputeResult, or
    None when uncovered.  A compute fault (sb fault code 1/2)
    becomes the fault ComputeResult — S-D: the fault is a
    result, not raised."""
    if not _load():
        return None
    info = _abi["categories"].get(snap.category)
    if info is None:
        return None
    tag = info["tags"].get(snap.pyisa_class)
    if tag is None:
        return None
    # rv_type is the model's decoder configuration constant:
    # Dispatch's decoder singleton yields rv_type 1 for every
    # class (probe-verified, S-C), and the dialect wrapper
    # passes the same constant.  (Before the no-handle
    # contract this was read off the snapshot's pyisa
    # back-reference when one was present.)
    rv_type = 1
    vec_ops = set(info.get("vec_operands") or ())
    vec_res = set(info.get("vec_results") or ())
    if (vec_ops or vec_res) and not _vec_ok:
        # A vec-carrying category without a usable vlen
        # stamp: the lane arity is unknowable, so the class
        # is uncovered (compute_or_fault asserts, per the
        # no-handle contract).
        return None
    args = [tag, snap.mach_inst & _MASK64, rv_type]
    for f in info["operands"]:
        v = int(getattr(operands, f))
        if f in vec_ops:
            for k in range(_vec_lanes):
                args.append(
                    ctypes.c_int64((v >> (64 * k)) & _MASK64).value)
        else:
            args.append(ctypes.c_int64(v & _MASK64).value)
    listed = set(info.get("list_results") or ())
    values = {}
    slot = 0
    for j, rf in enumerate(info["results"]):
        if rf in listed:
            val = _list_compute(snap.category, j, args)
            if isinstance(val, ComputeResult):
                return val
            values[rf] = val
            slot += 1
            continue
        if rf in vec_res:
            combined = 0
            for k in range(_vec_lanes):
                fn = getattr(
                    _lib, f"sb_compute_{snap.category}_{slot + k}")
                fn.argtypes = [ctypes.c_int64] * len(args)
                fn.restype = ctypes.c_int64
                lane = fn(*args)
                fault = _pending_fault()
                if fault is not None:
                    return fault
                combined |= (lane & _MASK64) << (64 * k)
            values[rf] = combined
            slot += _vec_lanes
            continue
        fn = getattr(_lib, f"sb_compute_{snap.category}_{slot}")
        fn.argtypes = [ctypes.c_int64] * len(args)
        fn.restype = ctypes.c_int64
        val = fn(*args)
        code = _lib.sb_last_fault()
        if code == 1:
            from pyisa.riscv.riscv_isa import RiscvISA

            return _fault_result(
                RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
            )
        if code == 2:
            from pyisa.riscv.riscv_isa import RiscvISA

            return _fault_result(RiscvISA.FAULT_TYPE_BREAKPOINT)
        if rf in info.get("bool_results", ()):
            val = bool(val)
        values[rf] = val
        slot += 1
    # Seam mirrors: the values compute() would have stamped on
    # the pyisa object, applied to the snapshot here instead.
    if "self_csr_num" in values:
        snap.csr_num = values.pop("self_csr_num")
    if "self_csr_write_valid" in values:
        snap.csr_write_valid = bool(values.pop("self_csr_write_valid"))
    # The remaining values are abi result fields, whose names
    # are the ComputeResult contract's field names by design.
    # One rename: a LIST-valued store_data (the vec-store
    # categories) rides vec_store_data - store_data is the
    # scalar store datum (gen_sb_tables applies the same
    # rename in the generated dialect arms).
    out = ComputeResult()
    for fname, val in values.items():
        if fname == "store_data" and isinstance(val, list):
            fname = "vec_store_data"
        setattr(out, fname, val)
    return out


# ----------------------------------------------------------------
# S-B: the pyisa compute in the same flat contract (retained
# as a differential-gate entry; see pyisa_compute).
# ----------------------------------------------------------------

# Scalar ComputeResult fields copied generically off a pyisa
# per-category Result (absent fields keep the contract default).
_PYISA_SCALAR_FIELDS = (
    "result_0",
    "result_1",
    "eff_addr",
    "new_npc",
    "branch_taken",
    "new_csr_val",
    "csr_num",
    "flags",
    "trap_detect",
    "trap_type",
    "trap_cause",
    "fault_detect",
    "fault_type",
    "new_vl",
    "new_vtype",
    "stack_op",
    "num_regs",
    "mem_base",
)


def compute_result_from_pyisa(raw):
    """Adapt a pyisa per-category Result to a ComputeResult.

    Python-land adapter (the bridge is outside the generated
    path by design): the union field list is copied with
    getattr defaults, so a category Result contributes exactly
    its own fields.  The vector shapes are routed to their
    contract fields: vec_result's VecBits value, the eff_addrs
    list, and a list-valued store_data (the scalar store_data
    name is an int on the scalar LSU Results).
    """
    out = ComputeResult()
    for fname in _PYISA_SCALAR_FIELDS:
        val = getattr(raw, fname, None)
        if val is not None:
            setattr(out, fname, val)
    out.reg_list = list(getattr(raw, "reg_list", None) or [])
    out.reg_values = list(getattr(raw, "reg_values", None) or [])
    out.eff_addrs = list(getattr(raw, "eff_addrs", None) or [])
    store_data = getattr(raw, "store_data", None)
    if isinstance(store_data, list):
        out.vec_store_data = list(store_data)
    elif store_data is not None:
        out.store_data = store_data
    vec_result = getattr(raw, "vec_result", None)
    if vec_result is not None:
        out.vec_result = int(vec_result.value)
    return out


def pyisa_compute(inst, snap, operands):
    """pyisa compute as a ComputeResult.

    DIFFERENTIAL-GATE entry only (no-handle contract,
    2026-12-06): the caller holds the live pyisa Instruction
    itself and passes it explicitly — the snapshot no longer
    carries it, and no model execution path calls this.
    Runs inst.compute(operands), mirrors the fields compute()
    stamps on the pyisa object (csr_num / csr_write_valid)
    onto the snapshot — the same getattr mirrors FUPool used
    to apply inline — and adapts the per-category Result to
    the flat contract.  Raises IllegalInstFault exactly as
    compute() does.
    """
    raw = inst.compute(operands)
    snap.csr_num = getattr(inst, "csr_num", snap.csr_num)
    snap.csr_write_valid = bool(
        getattr(inst, "csr_write_valid", snap.csr_write_valid)
    )
    return compute_result_from_pyisa(raw)


# ----------------------------------------------------------------
# S-D: fault as result — the one compute entry the model calls.
# ----------------------------------------------------------------


def _fault_result(fault_type):
    """The fault ComputeResult (S-D): fault_detect set, the
    fault_type carried as data, and every other field the
    per-category extractors read at the defaults FUPool's
    deleted except arm used (result_0/result_1 for ALU/CSR/
    ZCMP, new_npc/branch_taken for BRANCH/JUMP/SYSTEM_PRIV,
    new_csr_val for CSR, trap_detect/trap_cause for
    SYSTEM_PRIV, eff_addr/flags)."""
    return ComputeResult(
        fault_detect=True,
        fault_type=fault_type,
        result_0=0,
        result_1=0,
        eff_addr=0,
        new_npc=0,
        branch_taken=False,
        new_csr_val=0,
        trap_detect=False,
        trap_type=0,
        trap_cause=0,
        flags=0,
    )


def pyisa_compute_or_fault(inst, snap, operands):
    """pyisa_compute with IllegalInstFault / BreakpointFault
    converted to the fault ComputeResult.  DIFFERENTIAL-GATE
    entry (no-handle contract, 2026-12-06): retained beside
    pyisa_compute for the backend's own gates; no model path
    calls it — compute_or_fault has no pyisa arm anymore."""
    from pyisa.riscv.riscv_isa import RiscvISA
    from pyisa.riscv.runtime import BreakpointFault, IllegalInstFault

    try:
        return pyisa_compute(inst, snap, operands)
    except IllegalInstFault:
        return _fault_result(
            RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
        )
    except BreakpointFault:
        return _fault_result(RiscvISA.FAULT_TYPE_BREAKPOINT)


def _uncovered_assertion(snap):
    """The no-handle contract's failure (user ruling
    2026-12-06): an instruction the static backend does not
    cover raises AssertionError naming the instruction —
    class, category, and the raw encoding word.  The dialect
    wrapper's sb_compute_or_fault raises the identical
    message (the bridge is the spec; the wrapper is its
    port)."""
    return AssertionError(
        f"uncovered instruction {snap.pyisa_class} "
        f"(category {snap.category}) mach_inst={snap.mach_inst}: "
        "no static-ISA coverage (no-handle contract)"
    )


def compute_or_fault(snap, operands):
    """Compute snap's instruction, fault-as-result (S-D).

    The static backend is the ONLY compute path (no-handle
    contract, user ruling 2026-12-06): it serves the class
    when it covers it, and its sb fault codes become the
    fault ComputeResult inside static_compute — the
    2026-12-01 ruling: the fault returns as a result, not
    raised.  A class the backend does not cover — an
    uncovered vector class, an unservable request, or any
    class while the
    .so is absent — raises AssertionError naming the
    instruction.  There
    is no pyisa fallback: the assertion is the discovery
    mechanism for what the tests depend on; the classes it
    names are the ones later support must add.

    Ahead of the coverage question, the UNKNOWN class (the
    decoder produced no instruction) returns the illegal
    fault result: for that class the fault IS the execution
    semantics, so it is served by contract, not by coverage.
    """
    if (
        snap.pyisa_class == UNKNOWN_CLASS
        and snap.category == UNKNOWN_CATEGORY
    ):
        from pyisa.riscv.riscv_isa import RiscvISA

        return _fault_result(
            RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION
        )
    result = static_compute(snap, operands)
    if result is not None:
        return result
    raise _uncovered_assertion(snap)


# ----------------------------------------------------------------
# S-C: Python-land binding for the dialect wrapper's externs.
# ----------------------------------------------------------------


def _extern_stub(name):
    """The unbound extern's Python-land behavior: the seam is
    absent (no .so), which sb_decode_tag reports as -1 - the
    wrapper's availability probe - and every other extern is
    unreachable behind that probe (a 0 keeps the shape)."""
    if name == "sb_decode_tag":
        return lambda *a: -1
    return lambda *a: 0


def bind_dialect_externs(ns):
    """Fill the dialect tables module's _SB_LIB (S-C).

    ns is static_isa_tables' globals: SB_EXTERN_NAMES lists
    the extern defs there, and each def's arity is read off
    the def itself. With the .so loaded, each name binds to
    the ctypes function with the bridge's i64-flat signature;
    without it, each binds to a stub (see _extern_stub), so
    the wrapper degrades exactly as this bridge does: no
    snapshot, no static compute — and an execute through the
    wrapper raises AssertionError (no-handle contract).
    """
    lib = ns.get("_SB_LIB")
    if lib is None:
        return
    if not _load():
        for name in ns.get("SB_EXTERN_NAMES", ()):
            lib[name] = _extern_stub(name)
        return
    for name in ns.get("SB_EXTERN_NAMES", ()):
        try:
            fn = getattr(_lib, name)
        except AttributeError:
            lib[name] = _extern_stub(name)
            continue
        arity = ns[name].__code__.co_argcount
        fn.argtypes = [ctypes.c_int64] * arity
        fn.restype = ctypes.c_int64
        lib[name] = fn

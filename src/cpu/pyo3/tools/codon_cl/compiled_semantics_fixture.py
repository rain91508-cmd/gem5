#!/usr/bin/env python3
"""compiled_semantics_fixture.py - Codon-probe fixture for the
compiled-seam helpers (compiled-core FP/AMO seam fix, 2026-12-16).

The December NaN-box fix was verified in Python only, and the
compiled (Codon int64) forms of the seam helpers silently
diverged for months: `_sb_nan_box`'s mask-then-shift check
canonicalized every properly NaN-boxed operand, and
`_amo_compute_new`'s `(1 << (size*8)) - 1` mask collapsed to 0
at size 8. The Python parity tests cannot see either - they
paraphrase the Python semantics, which were never broken.

This fixture gates the COMPILED semantics directly. It
extracts the helper bodies from the live sources

  * `_sb_nan_box`        (o3/interfaces/static_isa_compute.py)
  * `_nan_box_fp_operand` (o3/fu_pool_cl.py - the parity copy;
    its unused `seq` hook parameter is dropped mechanically
    for the probe: the translator never emits this function,
    and the check below fails if the body ever references it)
  * `_amo_unsigned_lt` + `_amo_compute_new` (o3/sq_store_cl.py)

compiles them standalone with the pinned Codon (0.20.8), and
asserts the int64 results on the diagnosis's probe vectors
(the boxed operand 0xFFFFFFFF40600000, the size-8 mask, the
amoadd_d trace pair), the boundary set, and a seeded random
set. Expectations are computed by executing the identical
extracted source in Python and normalizing to signed int64,
so the fixture pins Python == Codon-int64, value by value.

Codon is located via $CODON_BIN, then PATH, then the whss5
toolchain path; a missing or non-0.20.8 Codon is a failure,
not a skip - this is a gate, run where the toolchain lives.
$COMPILED_SEMANTICS_MODEL_DIR overrides the model tree
(discrimination runs against pre-fix snapshots).

The vector-walker extension (2026-12-17) additionally
gates, through segment extraction (AST blocks / expressions
/ backward slices synthesized into harnesses around the real
code): the LSQ vector-load assembly block and the FUPool
seed pack (Int[128] on the fixed tree - gated through a
ctypes-read @export checker library), and the two SQ forward
byte-selects (print mechanism, int64 in/out).

The fourth-instance / folding extension (2026-12-17)
additionally gates: the vec-store STD handoff's datum
expression (segment extraction - the 128-bit pack is
dropped to the operative low lane; a form assertion plus
the print mechanism), and the translator's wide-constant
fold itself: a synthesized snippet class carrying the
natural wide-constant forms is generated with the real
gen_engine and its compiled probes are read back limb by
limb.  The fold once emitted limbs >= 2^63 as bare
decimals, which Codon types as int64 first
(Int[128](18446744073709551615) == -1), and the VecValue
call arm swapped out-of-range constants verbatim.

Exit 0 and prints COMPILED SEMANTICS FIXTURE GREEN on
success; violations print FIXTURE FAIL lines and exit 1.
"""

import ast
import os
import random
import shutil
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
PYO3_DIR = os.path.normpath(os.path.join(_HERE, "..", ".."))
MODEL_DIR = os.environ.get(
    "COMPILED_SEMANTICS_MODEL_DIR",
    os.path.join(PYO3_DIR, "pymtl3"))
PINNED_CODON = "0.20.8"

FAILS = []


def fail(msg):
    FAILS.append(msg)
    print(f"FIXTURE FAIL: {msg}")


def find_codon():
    cands = [os.environ.get("CODON_BIN"), shutil.which("codon"),
             "/Local/chenpeng/codon-test/codon/bin/codon"]
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def extract(path, names, drop_arg=None):
    """Pull the named module-level defs out of a source file as
    source text. With drop_arg, remove that parameter (and fail
    if the body references it)."""
    src = open(path).read()
    tree = ast.parse(src)
    out = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            if drop_arg is not None:
                used = {n.id for n in ast.walk(node)
                        if isinstance(n, ast.Name)}
                if drop_arg in used:
                    fail(f"{path}:{node.name} references dropped "
                         f"arg {drop_arg} - probe extraction stale")
                    continue
                args = node.args
                n_def = len(args.defaults)
                paired = [(a, d) for a, d in zip(
                    args.args[len(args.args) - n_def:], args.defaults)]
                plain = args.args[:len(args.args) - n_def]
                plain = [a for a in plain if a.arg != drop_arg]
                paired = [(a, d) for a, d in paired
                          if a.arg != drop_arg]
                args.args = plain + [a for a, _ in paired]
                args.defaults = [d for _, d in paired]
            out.append(ast.unparse(node))
    missing = [n for n in names
               if not any(o.startswith(f"def {n}(") for o in out)]
    if missing:
        fail(f"{path}: defs not found: {missing}")
    return "\n\n".join(out)


def s64(pattern):
    return pattern - (1 << 64) if pattern >= (1 << 63) else pattern


def main():
    codon = find_codon()
    if codon is None:
        fail("no Codon binary found (CODON_BIN / PATH / "
             "/Local/chenpeng/codon-test/codon/bin/codon)")
        print(f"COMPILED SEMANTICS FIXTURE: {len(FAILS)} violation(s)")
        return 1
    ver = subprocess.run([codon, "--version"], capture_output=True,
                         text=True).stdout.strip()
    if ver != PINNED_CODON:
        fail(f"Codon version {ver!r} != pinned {PINNED_CODON}")
        print(f"COMPILED SEMANTICS FIXTURE: {len(FAILS)} violation(s)")
        return 1

    o3 = os.path.join(MODEL_DIR, "o3")
    nan_src = extract(os.path.join(o3, "interfaces",
                                   "static_isa_compute.py"),
                      ["_sb_nan_box"])
    fp_src = extract(os.path.join(o3, "fu_pool_cl.py"),
                     ["_nan_box_fp_operand"], drop_arg="seq")
    # _amo_unsigned_lt rides along when present (it is part of
    # the fixed form); the pre-fix _amo_compute_new stands alone,
    # which is exactly what the discrimination runs exercise.
    amo_path = os.path.join(o3, "sq_store_cl.py")
    amo_names = ["_amo_compute_new"]
    if "_amo_unsigned_lt" in open(amo_path).read():
        amo_names.append("_amo_unsigned_lt")
    amo_src = extract(amo_path, amo_names)
    if FAILS:
        print(f"COMPILED SEMANTICS FIXTURE: {len(FAILS)} violation(s)")
        return 1
    probe_src = nan_src + "\n\n" + fp_src + "\n\n" + amo_src

    g = {}
    exec(probe_src, g)
    nan_box = g["_sb_nan_box"]
    fp_box = g["_nan_box_fp_operand"]
    amo = g["_amo_compute_new"]

    lines, expected = [], []

    def emit_nan(fn_name, fn, pattern, width):
        v = s64(pattern)
        lines.append(f'    print("nan {fn_name} {pattern:#x} {width}", '
                     f'{fn_name}({v}, {width}))')
        expected.append((f"nan {fn_name} {pattern:#x} {width}",
                         str(s64(fn(v, width)))))

    def emit_amo(oldp, rs2p, op, size):
        o, r2 = s64(oldp), s64(rs2p)
        lines.append(f'    print("amo {op} {size} {oldp:#x} {rs2p:#x}", '
                     f'_amo_compute_new({o}, {r2}, "{op}", {size}))')
        expected.append((f"amo {op} {size} {oldp:#x} {rs2p:#x}",
                         str(s64(amo(o, r2, op, size)))))

    # The diagnosis's decisive vectors first.
    emit_nan("_sb_nan_box", nan_box, 0xFFFFFFFF40600000, 32)
    emit_nan("_nan_box_fp_operand", fp_box, 0xFFFFFFFF40600000, 32)
    emit_amo(0xFFFFFFFF80000000, 0xFFFFFFFFFFFFF800, "add", 8)
    for p in (0xFFFFFFFF40600000, 0xFFFFFFFF7FC00000,
              0xFFFFFFFF12345678, 0x0000000040600000,
              0x1234567812345678, 0xFFFFFFFFFFFFFFFF,
              0x7FFFFFFFFFFFFFFF, 0x8000000000000000):
        emit_nan("_sb_nan_box", nan_box, p, 32)
        emit_nan("_nan_box_fp_operand", fp_box, p, 32)
    for p in (0xFFFFFFFFFFFF1234, 0xFFFFFFFFFFFF7E00,
              0x0000000000001234, 0xFFFFFFFFFFFFFFFF,
              0x1234FFFFFFFFFFFF):
        emit_nan("_sb_nan_box", nan_box, p, 16)
        emit_nan("_nan_box_fp_operand", fp_box, p, 16)
    emit_nan("_sb_nan_box", nan_box, 0xFFF0000000000000, 64)

    pairs = [
        (0xFFFFFFFF80000000, 0xFFFFFFFFFFFFF800),
        (0x8000000000000000, 0x0000000000000001),
        (0x0000000000000001, 0x8000000000000000),
        (0xFFFFFFFFFFFFFFFF, 0x8000000000000000),
        (0x7FFFFFFFFFFFFFFF, 0xFFFFFFFFFFFFFFFF),
        (0x0000000000000000, 0x0000000000000000),
        (0xFFFFFFFF7FFFF800, 0x00000000000007FF),
        (0x00000000FFFFFFF8, 0x0000000000000009),
        (0xFFFFFFFFFFFFFFF8, 0x0000000000000009),
    ]
    rng = random.Random(20261216)
    for _ in range(300):
        pairs.append((rng.getrandbits(64), rng.getrandbits(64)))
    for op in ("add", "swap", "xor", "or", "and",
               "min", "max", "minu", "maxu"):
        for (o, r2) in pairs:
            emit_amo(o, r2, op, 8)
            emit_amo(o, r2, op, 4)

    tmp = tempfile.mkdtemp(prefix="compiled_semantics_")
    probe_path = os.path.join(tmp, "probe.codon")
    with open(probe_path, "w") as f:
        f.write(probe_src + "\n\ndef main():\n")
        f.write("\n".join(lines))
        f.write("\n\nmain()\n")
    exe = os.path.join(tmp, "probe")
    b = subprocess.run([codon, "build", "-release", "-o", exe,
                        probe_path],
                       capture_output=True, text=True)
    if b.returncode != 0:
        fail(f"codon build of the extracted helpers failed: "
             f"{b.stderr[-1500:]}")
        print(f"COMPILED SEMANTICS FIXTURE: {len(FAILS)} violation(s)")
        return 1
    r = subprocess.run([exe], capture_output=True, text=True)
    got = {}
    for ln in r.stdout.splitlines():
        parts = ln.split()
        got[" ".join(parts[:-1])] = parts[-1]
    n_bad = 0
    for label, want in expected:
        if got.get(label) != want:
            n_bad += 1
            if n_bad <= 10:
                fail(f"{label}: codon={got.get(label)} "
                     f"python={want}")
    if n_bad > 10:
        fail(f"... and {n_bad - 10} more vector mismatches")
    run_extended(codon, ver)
    run_fold(codon, ver)
    if FAILS:
        print(f"COMPILED SEMANTICS FIXTURE: {len(FAILS)} violation(s) "
              f"over {len(expected)} vectors")
        return 1
    print(f"COMPILED SEMANTICS FIXTURE GREEN "
          f"({len(expected)} vectors, Codon {ver})")
    return 0



# ----------------------------------------------------------------
# Vector-walker / seed-pack / SQ-forward extension
# (vector-walker fix, 2026-12-17). The helpers above are whole
# functions; these sites are statement blocks and expressions
# inside large methods, so this section adds SEGMENT
# extraction: AST block extraction (the walker's dcache_done
# assembly block), expression extraction (the FUPool seed
# pack), and backward slices (the SQ forward byte-selects) -
# synthesized into harness functions around the REAL code.
#
# The walker step and the seed pack are Int[128]-typed on the
# fixed tree, so they are gated through a ctypes-read library
# of @export checkers (print readback of Int[128] is
# unreliable - the pricing probes' mechanism): each checker
# builds its expected value inside Codon from (hi, lo) int64
# patterns and returns 1/0. On a pre-fix (int-typed) tree the
# step harness is fed the seed's low half - the most the
# int64 channel could carry - and the checkers compare
# against the TRUE 128-bit expectations, so the collapse and
# aliasing region fails there, as it must.
# ----------------------------------------------------------------

import copy as _copy


def _find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    return None


def _stmt_lists(func):
    for node in ast.walk(func):
        for attr in ("body", "orelse", "finalbody"):
            lst = getattr(node, attr, None)
            if isinstance(lst, list) and lst \
                    and isinstance(lst[0], ast.stmt):
                yield lst


def _mk_func(name, argnames, body, retname):
    fn = ast.FunctionDef(
        name=name,
        args=ast.arguments(
            posonlyargs=[],
            args=[ast.arg(arg=a) for a in argnames],
            vararg=None, kwonlyargs=[], kw_defaults=[],
            kwarg=None, defaults=[]),
        body=body + [ast.Return(
            value=ast.Name(id=retname, ctx=ast.Load()))],
        decorator_list=[])
    return ast.unparse(ast.fix_missing_locations(fn))


def extract_walker_block(path):
    """The dcache_done assembly block of LSQParentCL's
    up_process: the statement run from `_sz = walker.elem_size`
    through the `walker.assembled = ...` assignment, with
    walker.<field> rewritten to bare names. Also returns
    VecWalker.assembled's declared annotation, which types
    the harness."""
    tree = ast.parse(open(path).read())
    func = _find_func(tree, "up_process")
    if func is None:
        fail(f"{path}: up_process not found")
        return None, None
    block = None
    for lst in _stmt_lists(func):
        for i, st in enumerate(lst):
            if isinstance(st, ast.Assign) \
                    and isinstance(st.targets[0], ast.Name) \
                    and st.targets[0].id == "_sz" \
                    and isinstance(st.value, ast.Attribute) \
                    and st.value.attr == "elem_size":
                for j in range(i, len(lst)):
                    st2 = lst[j]
                    if isinstance(st2, ast.Assign) \
                            and isinstance(st2.targets[0],
                                           ast.Attribute) \
                            and st2.targets[0].attr == "assembled":
                        block = lst[i:j + 1]
                        break
                if block is not None:
                    break
        if block is not None:
            break
    if block is None:
        fail(f"{path}: walker assembly block not found")
        return None, None

    class RW(ast.NodeTransformer):
        def visit_Attribute(self, node):
            if isinstance(node.value, ast.Name) \
                    and node.value.id == "walker" \
                    and node.attr in ("elem_size", "dc_data",
                                      "cursor", "assembled"):
                return ast.copy_location(
                    ast.Name(id=node.attr, ctx=node.ctx), node)
            return self.generic_visit(node)

    block = [RW().visit(_copy.deepcopy(st)) for st in block]
    ann = None
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) \
                and node.name == "VecWalker":
            for st in node.body:
                if isinstance(st, ast.AnnAssign) \
                        and isinstance(st.target, ast.Name) \
                        and st.target.id == "assembled":
                    ann = ast.unparse(st.annotation)
    if ann is None:
        fail(f"{path}: VecWalker.assembled annotation not found")
        return None, None
    src = _mk_func("wstep",
                   ["assembled", "dc_data", "elem_size", "cursor"],
                   block, "assembled")
    return src, ann


def extract_seed_pack(path):
    """The vec_old_vd pack expression in fu_pool_cl.py (the
    body of the IfExp assigned to bundle.vec_old_vd), with
    req.operands_data[i] rewritten to lane{i}. Returns the
    harness source and its return kind (VecValue/int)."""
    tree = ast.parse(open(path).read())
    expr = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Attribute)
                and t.attr == "vec_old_vd" for t in node.targets):
            v = node.value
            expr = v.body if isinstance(v, ast.IfExp) else v
            break
    if expr is None:
        fail(f"{path}: vec_old_vd pack assignment not found")
        return None, None

    class RW(ast.NodeTransformer):
        def visit_Subscript(self, node):
            if isinstance(node.value, ast.Attribute) \
                    and node.value.attr == "operands_data" \
                    and isinstance(node.slice, ast.Constant):
                return ast.copy_location(
                    ast.Name(id=f"lane{node.slice.value}",
                             ctx=node.ctx), node)
            return self.generic_visit(node)

        def visit_Constant(self, node):
            # The engine folds the 2^64-1 mask literal
            # through _int_wrap's limb path, whose limbs
            # are built from two 32-bit halves (a bare
            # Int[128](18446744073709551615) would be
            # typed int64 first and evaluate to -1).
            # Mirror the engine's emitted form.
            if node.value == (1 << 64) - 1:
                def _vv(c):
                    return ast.Call(
                        func=ast.Name(id="VecValue",
                                      ctx=ast.Load()),
                        args=[ast.Constant(value=c)],
                        keywords=[])
                return ast.copy_location(
                    ast.BinOp(
                        left=_vv(0xFFFFFFFF), op=ast.BitOr(),
                        right=ast.BinOp(
                            left=_vv(0xFFFFFFFF),
                            op=ast.LShift(),
                            right=ast.Constant(value=32))),
                    node)
            return node

    expr = RW().visit(_copy.deepcopy(expr))
    ret = "VecValue" if "VecValue" in ast.unparse(expr) else "int"
    fn = ast.FunctionDef(
        name="seedpack",
        args=ast.arguments(
            posonlyargs=[],
            args=[ast.arg(arg="lane6"), ast.arg(arg="lane7")],
            vararg=None, kwonlyargs=[], kw_defaults=[],
            kwarg=None, defaults=[]),
        body=[ast.Return(value=expr)],
        decorator_list=[])
    return ast.unparse(ast.fix_missing_locations(fn)), ret


def extract_forward(path, func_name, harness_name):
    """Backward slice ending at the `found_data = ...`
    assignment inside func_name in sq_store_cl.py, with
    entry.store_data -> st_data and s.pending_forward_size ->
    size normalized. Harness: (st_data, req_s, st_s, size)."""
    tree = ast.parse(open(path).read())
    func = _find_func(tree, func_name)
    if func is None:
        fail(f"{path}: {func_name} not found")
        return None
    sl = None

    def _is_select(st):
        # The byte-select assignment: a found_data write
        # whose value reads the store datum (entry.store_data
        # at site 2, the st_data local at site 1) - not the
        # `found_data = 0` initializer.
        if not isinstance(st, ast.Assign) or not any(
                isinstance(t, ast.Name) and t.id == "found_data"
                for t in st.targets):
            return False
        return any(
            (isinstance(n, ast.Attribute)
             and n.attr == "store_data")
            or (isinstance(n, ast.Name) and n.id == "st_data")
            for n in ast.walk(st.value))

    for lst in _stmt_lists(func):
        for i, st in enumerate(lst):
            if _is_select(st):
                need = {n.id for n in ast.walk(st.value)
                        if isinstance(n, ast.Name)}
                picked = [st]
                for j in range(i - 1, -1, -1):
                    s2 = lst[j]
                    if isinstance(s2, ast.Assign) and any(
                            isinstance(t, ast.Name)
                            and t.id in need for t in s2.targets):
                        picked.append(s2)
                        need |= {n.id for n in ast.walk(s2.value)
                                 if isinstance(n, ast.Name)}
                sl = list(reversed(picked))
                break
        if sl is not None:
            break
    if sl is None:
        fail(f"{path}: found_data slice not found in {func_name}")
        return None

    class RW(ast.NodeTransformer):
        def visit_Attribute(self, node):
            if node.attr == "store_data" \
                    and isinstance(node.value, ast.Name) \
                    and node.value.id == "entry":
                return ast.copy_location(
                    ast.Name(id="st_data", ctx=node.ctx), node)
            if node.attr == "pending_forward_size" \
                    and isinstance(node.value, ast.Name) \
                    and node.value.id == "s":
                return ast.copy_location(
                    ast.Name(id="size", ctx=node.ctx), node)
            return self.generic_visit(node)

    sl = [RW().visit(_copy.deepcopy(st)) for st in sl]
    return _mk_func(harness_name,
                    ["st_data", "req_s", "st_s", "size"],
                    sl, "found_data")


def extract_handoff(path):
    """The vec arm's `data = ...` assignment in
    read_operand_mem_cl.py's _route_handoff, with
    operands[i] rewritten to op{i}.  Harness: (op4, op5),
    returning data."""
    tree = ast.parse(open(path).read())
    func = _find_func(tree, "_route_handoff")
    if func is None:
        fail(f"{path}: _route_handoff not found")
        return None
    stmt = None
    for node in ast.walk(func):
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "data"
                for t in node.targets) and any(
                isinstance(n, ast.Subscript)
                and isinstance(n.value, ast.Name)
                and n.value.id == "operands"
                for n in ast.walk(node.value)):
            stmt = node
            break
    if stmt is None:
        fail(f"{path}: handoff data assignment not found")
        return None

    class RW(ast.NodeTransformer):
        def visit_Subscript(self, node):
            if isinstance(node.value, ast.Name) \
                    and node.value.id == "operands" \
                    and isinstance(node.slice, ast.Constant):
                return ast.copy_location(
                    ast.Name(id=f"op{node.slice.value}",
                             ctx=node.ctx), node)
            return self.generic_visit(node)

    stmt = RW().visit(_copy.deepcopy(stmt))
    return _mk_func("handoff", ["op4", "op5"], [stmt], "data")


def run_extended(codon, ver):
    import ctypes
    o3 = os.path.join(MODEL_DIR, "o3")
    wstep_src, ann = extract_walker_block(
        os.path.join(o3, "lsq_parent_cl.py"))
    pack_src, pack_ret = extract_seed_pack(
        os.path.join(o3, "fu_pool_cl.py"))
    fwd1_src = extract_forward(
        os.path.join(o3, "sq_store_cl.py"), "_forward", "fwd1")
    fwd2_src = extract_forward(
        os.path.join(o3, "sq_store_cl.py"),
        "up_process_forward", "fwd2")
    hoff_src = extract_handoff(
        os.path.join(o3, "read_operand_mem_cl.py"))
    if FAILS:
        return

    # The pre-fix forward mask is the poison form: compiled
    # behavior is optimizer-dependent, not a stable oracle,
    # so discrimination for this class is a FORM assertion -
    # each slice must carry the size-8-safe ternary (the
    # compiled corpus below gates its semantics).
    for _nm, _fs in (("fwd1", fwd1_src), ("fwd2", fwd2_src)):
        if "18446744073709551615 if size == 8" not in _fs:
            fail(f"{_nm}: forward mask is not the size-8-safe "
                 f"ternary form (bare (1 << (size * 8)) - 1 "
                 f"is the poison form)")

    # The handoff's vec arm must be the dropped pack: the
    # operative low lane only (fourth-instance fix, shape
    # (ii)).  The pre-fix pack's compiled form is the
    # int64 shift collapse - not a stable oracle - so
    # discrimination is this FORM assertion; the corpus
    # below gates the fixed form's semantics.
    if hoff_src is not None and "<<" in hoff_src:
        fail("handoff: the vec-store datum still carries "
             "a shift (the 128-bit pack); the operative "
             "form is data = operands[4]")

    # Type the Codon harnesses from the extracted
    # declarations: an untyped Codon function's parameters
    # default to int and an Int[128] argument narrows
    # silently at the boundary (observed: the seed's high
    # half replaced by the low half's sign extension). The
    # engine's emission is fully typed; the harness mirrors
    # it. (The Python exec below uses the unannotated
    # sources.)
    _ann = "Int[128]" if ann == "VecValue" else "int"
    wstep_codon = wstep_src.replace(
        "def wstep(assembled, dc_data, elem_size, cursor):",
        f"def wstep(assembled: {_ann}, dc_data: int, "
        f"elem_size: int, cursor: int) -> {_ann}:")
    _ret = "Int[128]" if pack_ret == "VecValue" else "int"
    pack_codon = pack_src.replace(
        "def seedpack(lane6, lane7):",
        f"def seedpack(lane6: int, lane7: int) -> {_ret}:")

    g = {"VecValue": int}
    exec(wstep_src + "\n\n" + pack_src + "\n\n"
         + fwd1_src + "\n\n" + fwd2_src + "\n\n"
         + hoff_src, g)
    wstep, seedpack = g["wstep"], g["seedpack"]
    fwd1, fwd2 = g["fwd1"], g["fwd2"]
    handoff = g["handoff"]

    ones64 = (1 << 64) - 1
    n_vec = 0

    # --- forward byte-selects: the existing print mechanism ---
    lines, expected = [], []

    def emit_fwd(fn_name, fn, pat, off, size):
        st = s64(pat)
        req_s, st_s = 5 + off, 5
        lines.append(
            f'    print("fwd {fn_name} {pat:#x} {off} {size}", '
            f'{fn_name}({st}, {req_s}, {st_s}, {size}))')
        expected.append(
            (f"fwd {fn_name} {pat:#x} {off} {size}",
             str(s64(fn(st, req_s, st_s, size)))))

    pats = [0, 1, 0x1122334455667788, 0xFFFFFFFFFFFFFFFF,
            0x8000000000000000, 0x9B9A776655443322,
            0x00000000000000FF, 0xFF00000000000000]
    rng = random.Random(20261217)
    pats += [rng.getrandbits(64) for _ in range(60)]
    for size in (1, 2, 4, 8):
        for off in range(0, 8 - size + 1):
            for p in pats:
                emit_fwd("fwd1", fwd1, p, off, size)
                emit_fwd("fwd2", fwd2, p, off, size)

    def emit_hoff(op4p, op5p):
        a, b = s64(op4p), s64(op5p)
        lines.append(
            f'    print("hoff {op4p:#x} {op5p:#x}", '
            f'handoff({a}, {b}))')
        expected.append(
            (f"hoff {op4p:#x} {op5p:#x}",
             str(s64(handoff(a, b)))))

    # The dropped pack: compiled data == operands[4] over
    # lane patterns including nonzero high lanes.
    for a in pats[:8]:
        for b in pats[:8]:
            emit_hoff(a, b)

    tmp = tempfile.mkdtemp(prefix="compiled_semantics_x_")
    exe_src = fwd1_src + "\n\n" + fwd2_src + "\n\n" \
        + hoff_src + "\n\ndef main():\n" \
        + "\n".join(lines) + "\n\nmain()\n"
    exe_path = os.path.join(tmp, "fwdprobe.codon")
    with open(exe_path, "w") as f:
        f.write(exe_src)
    exe = os.path.join(tmp, "fwdprobe")
    b = subprocess.run([codon, "build", "-release", "-o", exe,
                        exe_path],
                       capture_output=True, text=True)
    if b.returncode != 0:
        fail(f"codon build of the forward slices failed: "
             f"{b.stderr[-1500:]}")
        return
    r = subprocess.run([exe], capture_output=True, text=True)
    got = {}
    for ln in r.stdout.splitlines():
        parts = ln.split()
        got[" ".join(parts[:-1])] = parts[-1]
    n_bad = 0
    for label, want in expected:
        n_vec += 1
        if got.get(label) != want:
            n_bad += 1
            if n_bad <= 10:
                fail(f"{label}: codon={got.get(label)} "
                     f"python={want}")
    if n_bad > 10:
        fail(f"... and {n_bad - 10} more forward mismatches")

    # --- walker step + seed pack: ctypes-read checkers --------
    recomb = (
        "def _recomb(hi: int, lo: int) -> Int[128]:\n"
        "    return (Int[128](hi) << 64) | (Int[128](lo) & "
        "((Int[128](1) << 64) - 1))\n")
    if ann == "VecValue":
        step_checker = (
            "@export\n"
            "def check_step(sh: int, sl: int, dc: int, sz: int, "
            "cur: int, eh: int, el: int) -> int:\n"
            "    r = wstep(_recomb(sh, sl), dc, sz, cur)\n"
            "    return 1 if VecValue(r) == _recomb(eh, el) "
            "else 0\n")
    else:
        # Pre-fix typing: the step's seed is an int64 - feed
        # the seed's low half (the most the channel carried).
        step_checker = (
            "@export\n"
            "def check_step(seed64: int, dc: int, sz: int, "
            "cur: int, eh: int, el: int) -> int:\n"
            "    r = wstep(seed64, dc, sz, cur)\n"
            "    return 1 if VecValue(r) == _recomb(eh, el) "
            "else 0\n")
    seed_checker = (
        "@export\n"
        "def check_seed(l6: int, l7: int, eh: int, "
        "el: int) -> int:\n"
        "    r = seedpack(l6, l7)\n"
        "    return 1 if VecValue(r) == _recomb(eh, el) "
        "else 0\n")
    lib_src = ("VecValue = Int[128]\n\n" + recomb + "\n"
               + wstep_codon + "\n\n" + pack_codon + "\n\n"
               + step_checker + "\n" + seed_checker)
    lib_path = os.path.join(tmp, "wprobe.codon")
    with open(lib_path, "w") as f:
        f.write(lib_src)
    lib_so = os.path.join(tmp, "wprobe.so")
    b = subprocess.run([codon, "build", "-release", "-o", lib_so,
                        lib_path],
                       capture_output=True, text=True)
    if b.returncode != 0:
        fail(f"codon build of the walker/seed library failed: "
             f"{b.stderr[-1500:]}")
        return
    lib = ctypes.CDLL(lib_so)
    check_step = lib.check_step
    check_step.restype = ctypes.c_int64
    check_step.argtypes = [ctypes.c_int64] * (
        7 if ann == "VecValue" else 6)
    check_seed = lib.check_seed
    check_seed.restype = ctypes.c_int64
    check_seed.argtypes = [ctypes.c_int64] * 4

    n_bad = 0

    def expect_step(sh, sl, dc, sz, cur):
        nonlocal n_bad, n_vec
        seed = (sh << 64) | sl
        want = wstep(seed, s64(dc), sz, cur) & ((1 << 128) - 1)
        eh, el = (want >> 64) & ones64, want & ones64
        if ann == "VecValue":
            ok = check_step(s64(sh), s64(sl), s64(dc), sz, cur,
                            s64(eh), s64(el))
        else:
            ok = check_step(s64(sl), s64(dc), sz, cur,
                            s64(eh), s64(el))
        n_vec += 1
        if ok != 1:
            n_bad += 1
            if n_bad <= 10:
                fail(f"wstep sz={sz} cur={cur} dc={dc:#x} "
                     f"seed={seed:#x}: compiled != python "
                     f"(want {want:#x})")

    dc_pats = [0, 1, 0xFF, 0x8000000000000000,
               0xFFFFFFFFFFFFFFFF, 0x0123456789ABCDEF,
               0xDEADBEEF0BADF00D, 0x00000000FFFFFFFF,
               0xFFFFFFFF00000000]
    dc_pats += [rng.getrandbits(64) for _ in range(8)]
    seed_pats = [(0, 0), (ones64, ones64),
                 (0x0123456789ABCDEF, 0xFEDCBA9876543210),
                 (0x8000000000000000, 1),
                 (0, 0x8000000000000000),
                 (0xAAAAAAAAAAAAAAAA, 0x5555555555555555)]
    seed_pats += [(rng.getrandbits(64), rng.getrandbits(64))
                  for _ in range(8)]
    for sz in (1, 2, 4, 8):
        for cur in range(16 // sz):
            for dc in dc_pats:
                for (sh, sl) in seed_pats:
                    expect_step(sh, sl, dc, sz, cur)
    if n_bad > 10:
        fail(f"... and {n_bad - 10} more walker-step mismatches")

    n_bad = 0
    lane_pats = [(0, 0), (1, 0), (0, 1), (ones64, 0),
                 (0, ones64), (0x8000000000000000,
                                0x8000000000000000),
                 (0x0123456789ABCDEF, 0xFEDCBA9876543210)]
    lane_pats += [(rng.getrandbits(64), rng.getrandbits(64))
                  for _ in range(300)]
    for (p6, p7) in lane_pats:
        # Python semantics of the extracted body, normalized
        # to the 128-bit pattern (lanes are bit patterns).
        py = seedpack(s64(p6), s64(p7)) & ((1 << 128) - 1)
        if py != ((p7 << 64) | p6):
            fail(f"seedpack python semantics drift: lanes "
                 f"({p6:#x}, {p7:#x}) -> {py:#x}")
        ok = check_seed(s64(p6), s64(p7), s64(p7), s64(p6))
        n_vec += 1
        if ok != 1:
            n_bad += 1
            if n_bad <= 10:
                fail(f"seedpack lanes ({p6:#x}, {p7:#x}): "
                     f"compiled != python")
    if n_bad > 10:
        fail(f"... and {n_bad - 10} more seed-pack mismatches")
    print(f"EXTENDED FIXTURE: {n_vec} walker/seed/forward "
          f"vectors checked")



# ----------------------------------------------------------------
# Translator wide-constant fold section (fourth-instance /
# folding landing, 2026-12-17).  The snippet class below
# carries the natural wide-constant forms - hex literal,
# (1 << 64) - 1 as a BinOp mask and as a module constant,
# a negative wide constant, VecValue(...) arguments at
# 2^64-1 and 2^65-1, the 2^63 boundary limb, a width-512
# literal - in _int_wrap's positions (dataclass field
# store and construction, BinOp coercion) and in the
# VecValue call arm.  It is generated with the REAL
# gen_engine and the compiled probes are read back limb
# by limb through the eng_ ABI.  Pre-fix, 9 of the 10
# cases were wrong (every broken limb sign-extended to
# all-ones in the high limb; the 2^65-1 VecValue argument
# did not even build - its decimal does not fit an int64
# literal).  $COMPILED_SEMANTICS_GEN_ENGINE overrides the
# gen_engine path (discrimination runs against a pre-fix
# engine snapshot).
# ----------------------------------------------------------------

FOLD_SNIPPET = '"""Fold probe snippet (scratch, fifix landing): natural source\nshapes routing wide constants through _int_wrap\'s positions\n(dataclass field store / construction, BinOp coercion) and the\nVecValue call arm - pre-fix emission inspection."""\nfrom dataclasses import dataclass\n\nfrom pymtl3 import CalleeIfcCL, Component\n\nVecValue = int\n\n_ONES64 = (1 << 64) - 1\n\n\nclass DeclaredInt:\n    """Runtime value of an Int[N] annotation (dw_model marker,\n    reproduced self-contained)."""\n\n    __slots__ = ("n",)\n\n    def __init__(self, n):\n        self.n = n\n\n    def __repr__(self):\n        return f"Int[{self.n}]"\n\n\nclass Int:\n    """Subscript-only declared-width marker (see DeclaredInt)."""\n\n    def __class_getitem__(cls, n):\n        return DeclaredInt(n)\n\n\n@dataclass\nclass WideBox:\n    a: Int[128] = 0\n    b: Int[512] = 0\n\n\nclass FoldCL(Component):\n    def construct(s):\n\n        def _probe(sel, x, limb):\n            box = WideBox()\n            if sel == 0:\n                box.a = 0xFFFFFFFFFFFFFFFF\n            elif sel == 1:\n                box.a = VecValue(x) & ((1 << 64) - 1)\n            elif sel == 2:\n                box.a = VecValue(x) & _ONES64\n            elif sel == 3:\n                box.a = -(1 << 64)\n            elif sel == 4:\n                box.a = VecValue(0xFFFFFFFFFFFFFFFF)\n            elif sel == 5:\n                box.a = VecValue(0x1FFFFFFFFFFFFFFFF)\n            elif sel == 6:\n                box.a = (1 << 63)\n            elif sel == 7:\n                box.a = (1 << 64) + (1 << 63)\n            return int((box.a >> (64 * limb)) & 0xFFFFFFFFFFFFFFFF)\n\n        s.probe = CalleeIfcCL(method=_probe, rdy=lambda: True)\n\n        def _probe512(limb):\n            box = WideBox(\n                b=0x10000000000000000000000000000000000ffffffffffffffff)\n            return int((box.b >> (64 * limb)) & 0xFFFFFFFFFFFFFFFF)\n\n        s.probe512 = CalleeIfcCL(method=_probe512, rdy=lambda: True)\n\n        def _probe_box(limb):\n            box = WideBox(a=0xFFFFFFFFFFFFFFFF)\n            return int((box.a >> (64 * limb)) & 0xFFFFFFFFFFFFFFFF)\n\n        s.probe_box = CalleeIfcCL(method=_probe_box, rdy=lambda: True)\n'


def run_fold(codon, ver):
    import ctypes
    gem5_dir = os.path.normpath(
        os.path.join(PYO3_DIR, "..", "..", ".."))
    gen_engine = os.environ.get(
        "COMPILED_SEMANTICS_GEN_ENGINE",
        os.path.join(gem5_dir, "pymtl3_submodule", "tools",
                     "codon_cl", "gen_engine.py"))
    pymtl3_dir = os.path.join(gem5_dir, "pymtl3_submodule")
    tmp = tempfile.mkdtemp(prefix="compiled_semantics_fold_")
    with open(os.path.join(tmp, "fold_snippet.py"), "w") as f:
        f.write(FOLD_SNIPPET)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [tmp, pymtl3_dir, MODEL_DIR])
    g = subprocess.run(
        [sys.executable, gen_engine,
         "--module", "fold_snippet", "--class", "FoldCL",
         "--out", os.path.join(tmp, "engine.codon"),
         "--fields", os.path.join(tmp, "fields.json"),
         "--report", os.path.join(tmp, "report.txt"),
         "--map", os.path.join(tmp, "map.json")],
        capture_output=True, text=True, env=env, cwd=tmp)
    rp = os.path.join(tmp, "report.txt")
    report = open(rp).read() if os.path.isfile(rp) else ""
    if g.returncode != 0 or "0 problem(s)" not in report:
        fail(f"fold snippet generation not clean: "
             f"{report[-800:]} {g.stderr[-400:]}")
        return
    so = os.path.join(tmp, "engine.so")
    b = subprocess.run(
        [codon, "build", "-release", "-o", so,
         os.path.join(tmp, "engine.codon")],
        capture_output=True, text=True)
    if b.returncode != 0:
        fail(f"codon build of the fold snippet engine "
             f"failed: {b.stderr[-1200:]}")
        return
    lib = ctypes.CDLL(so)
    I = ctypes.c_int64

    def sym(name, restype, argtypes):
        fn = getattr(lib, name)
        fn.restype = restype
        fn.argtypes = argtypes
        return fn

    create = sym("eng_create", I, [])
    reset = sym("eng_reset", None, [I])
    probe = sym("eng_probe", I, [I, I, I, I])
    probe512 = sym("eng_probe512", I, [I, I])
    probe_box = sym("eng_probe_box", I, [I, I])
    h = create()
    reset(h)
    M = (1 << 64) - 1
    n_cases = 0

    def case(label, got, want, n):
        nonlocal n_cases
        want_limbs = [(want >> (64 * i)) & M
                      for i in range(n)]
        if got != want_limbs:
            fail(f"fold {label}: compiled limbs "
                 f"{[hex(x) for x in got]} != "
                 f"{[hex(x) for x in want_limbs]}")
        n_cases += 1

    def limbs(fn, n):
        return [fn(l) & M for l in range(n)]

    case("hex->store", limbs(
        lambda l: probe(h, 0, 0, l), 2), (1 << 64) - 1, 2)
    case("binop-mask", limbs(
        lambda l: probe(h, 1, -1, l), 2), (1 << 64) - 1, 2)
    case("module-const", limbs(
        lambda l: probe(h, 2, -1, l), 2), (1 << 64) - 1, 2)
    case("negative", limbs(
        lambda l: probe(h, 3, 0, l), 2),
        (1 << 128) - (1 << 64), 2)
    case("vecvalue-hex", limbs(
        lambda l: probe(h, 4, 0, l), 2), (1 << 64) - 1, 2)
    case("vecvalue-2^65-1", limbs(
        lambda l: probe(h, 5, 0, l), 2), (1 << 65) - 1, 2)
    case("boundary-2^63", limbs(
        lambda l: probe(h, 6, 0, l), 2), 1 << 63, 2)
    case("2^64+2^63", limbs(
        lambda l: probe(h, 7, 0, l), 2),
        (1 << 64) + (1 << 63), 2)
    case("width-512", limbs(
        lambda l: probe512(h, l), 4),
        (1 << 200) + ((1 << 64) - 1), 4)
    case("hex-ctor", limbs(
        lambda l: probe_box(h, l), 2), (1 << 64) - 1, 2)
    print(f"FOLD FIXTURE: {n_cases} cases checked")


if __name__ == "__main__":
    sys.exit(main())

"""Static backend for the pyisa generator (F2, stage 1).

Emits a Codon-dialect module from the same parse state the Python
backend uses: a decode_tag() function (the top-level decode tree
with its leaves transformed to class tags, via the parser's
existing _transform_decode_body machinery), the bitfield
extractors, and per-tag constant tables (category, opClass,
register counts, mem_size).

The constants are read from ground truth: instances of the
just-generated Python classes, constructed with a zero machInst.
They are cross-checked against the parser's own metadata
(inst_meta_map + the static_insts records); any disagreement is
reported, since it would signal a join bug in this backend.

Stage 1 scope: decode + constants only. Compute emission and
the dialect runtime library land in later stages.
"""

import ast
import copy
import importlib.util
import json
import pathlib
import sys
import textwrap

_BITS_SEXT = '''
def sb_bits(x: int, hi: int, lo: int) -> int:
    mask = (1 << (hi - lo + 1)) - 1
    return (x >> lo) & mask


def sb_sext(x: int, width: int) -> int:
    sign_bit = 1 << (width - 1)
    return (x & (sign_bit - 1)) - (x & sign_bit)

'''


def _ensure_tree_on_path(parser):
    out_dir = pathlib.Path(parser.output_dir)
    tree_root = out_dir.parents[2]  # <pymtl3>/pyisa/out/riscv -> <pymtl3>
    if str(tree_root) not in sys.path:
        sys.path.insert(0, str(tree_root))


def _load_generated_header(parser):
    """Import the just-generated isa_header.py by file path."""
    out_dir = pathlib.Path(parser.output_dir)
    _ensure_tree_on_path(parser)
    spec = importlib.util.spec_from_file_location(
        "isa_header_static", out_dir / "isa_header.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ground_truth(parser, tag_map):
    """Construct every tagged class with a zero machInst and read
    its constants. Returns (rows, failures) where rows maps class
    name -> dict of constant values."""
    _ensure_tree_on_path(parser)
    from pyisa.riscv.runtime import MachInstWrapper

    hdr = _load_generated_header(parser)
    rows = {}
    failures = []
    for name in tag_map:
        cls = getattr(hdr, name, None)
        if cls is None:
            failures.append((name, "class not in generated header"))
            continue
        try:
            inst = cls(MachInstWrapper(0, 1))
        except Exception as exc:  # noqa: BLE001 - reported, not hidden
            failures.append((name, f"construct: {exc!r}"))
            continue
        flags = tuple(
            sorted(
                a
                for a in dir(inst)
                if a.startswith("Is") and getattr(inst, a, None) is True
            )
        )
        rows[name] = {
            "category": inst.category,
            "opClass": inst.opClass,
            "numSrcRegs": inst.numSrcRegs,
            "numDestRegs": inst.numDestRegs,
            "srcRegSpecs": list(inst.srcRegSpecs),
            "destRegSpecs": list(inst.destRegSpecs),
            "mem_size": inst.mem_size,
            "flags": flags,
            "mnemonic": inst.mnemonic,
        }
    return rows, failures


# The Is* flags the model's snapshot carries, in bit order for
# TAG_IS_MASK.
_SNAPSHOT_IS_ORDER = (
    "IsAcquire", "IsAtomic", "IsControl", "IsFloating",
    "IsLR", "IsNonSpeculative", "IsRelease", "IsSC",
)


_WORD_FIELD_ATTRS = ("imm", "fence_pred", "fence_succ")
_TRACKED_ATTRS = _WORD_FIELD_ATTRS + _SNAPSHOT_IS_ORDER


class _ArmExpr(ast.NodeTransformer):
    """Rewrite an __init__ expression for a word-field arm:
    self.<attr> -> the _f_<attr> local, self.machInst -> the
    machInst parameter, bits/sext -> the sb_ primitives."""

    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            if node.attr == "machInst":
                return ast.Name(id="machInst", ctx=node.ctx)
            return ast.Name(id=f"_f_{node.attr}", ctx=node.ctx)
        return self.generic_visit(node)

    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id in ("bits", "sext"):
            node.func = ast.Name(id=f"sb_{node.func.id}", ctx=ast.Load())
        return node


def _word_field_arms(parser, header_classes):
    """Per-tag word-field arms: the __init__ statements that
    assign the snapshot's word-dependent fields (imm,
    fence_pred/succ, and the Is* flags -- AMO aq/rl make two of
    them word expressions, and compressed-immediates use a
    conditional sign-extension), translated statement by
    statement. Returns (arms, skipped): arms maps tag -> arm
    body source lines (the _f_ locals are pre-initialized to
    the base defaults and composed into the return tuple by
    the emitter)."""
    extractors = set(parser.bitfield_defs)
    arms = {}
    skipped = []
    tag_map = parser.class_tag_map()
    for name, tag in tag_map.items():
        cls_node = header_classes.get(name)
        if cls_node is None:
            continue
        init = next(
            (
                s
                for s in cls_node.body
                if isinstance(s, ast.FunctionDef) and s.name == "__init__"
            ),
            None,
        )
        if init is None:
            continue
        kept = []
        dropped_assigns = set()
        tracked_hit = []

        def translate(stmt):
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                t = stmt.targets[0]
                if isinstance(t, ast.Name):
                    local = t.id
                elif (
                    isinstance(t, ast.Attribute)
                    and isinstance(t.value, ast.Name)
                    and t.value.id == "self"
                ):
                    local = f"_f_{t.attr}"
                    if t.attr in _TRACKED_ATTRS:
                        tracked_hit.append(t.attr)
                else:
                    return None
                if isinstance(stmt.value, (ast.List, ast.Dict, ast.Set)):
                    dropped_assigns.add(local)
                    return None
                return _ArmExpr().visit(copy.deepcopy(stmt))
            if isinstance(stmt, ast.AugAssign) and (
                isinstance(stmt.target, ast.Name)
                or (
                    isinstance(stmt.target, ast.Attribute)
                    and isinstance(stmt.target.value, ast.Name)
                    and stmt.target.value.id == "self"
                )
            ):
                if isinstance(stmt.target, ast.Attribute):
                    if stmt.target.attr in _TRACKED_ATTRS:
                        tracked_hit.append(stmt.target.attr)
                return _ArmExpr().visit(copy.deepcopy(stmt))
            if isinstance(stmt, ast.If):
                node = copy.deepcopy(stmt)
                node.test = _ArmExpr().visit(node.test)
                node.body = [
                    x for x in (translate(s) for s in stmt.body) if x
                ]
                node.orelse = [
                    x for x in (translate(s) for s in stmt.orelse) if x
                ]
                if not node.body and not node.orelse:
                    return None
                if not node.body:
                    node.body = [ast.Pass()]
                return node
            return None

        for stmt in init.body:
            node = translate(stmt)
            if node is not None:
                kept.append(node)
        if not tracked_hit:
            continue
        # Sltiu shape: the imm statement masks the sign-extended
        # value to unsigned 64-bit, so the stored imm is the
        # unsigned interpretation. (In Codon's plain-int domain
        # the mask literal wraps to -1 and the AND is an identity;
        # the bridge re-interprets via this flag.)
        imm_unsigned = any(
            isinstance(sub, ast.Constant) and sub.value == (1 << 64) - 1
            for node in kept
            for sub in ast.walk(node)
        )
        # Validate: every name a kept statement loads is a
        # pre-initialized _f_ local, a local a kept statement
        # assigns, machInst, or an allowed call target.
        assigned = {f"_f_{a}" for a in _TRACKED_ATTRS}
        for node in kept:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and isinstance(
                    sub.ctx, ast.Store
                ):
                    assigned.add(sub.id)
        ok = True
        for node in kept:
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Name)
                    and isinstance(sub.ctx, ast.Load)
                    and sub.id not in assigned
                    and sub.id
                    not in extractors | {"machInst", "int", "bool",
                                         "sb_bits", "sb_sext"}
                ):
                    ok = False
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id
                    not in extractors | {"sb_bits", "sb_sext", "int", "bool"}
                ):
                    ok = False
                if (
                    isinstance(sub, ast.Name)
                    and isinstance(sub.ctx, ast.Load)
                    and sub.id in dropped_assigns
                ):
                    ok = False
        if not ok:
            skipped.append(name)
            continue
        lines = []
        for node in kept:
            ast.fix_missing_locations(node)
            lines.extend(ast.unparse(node).splitlines())
        arms[tag] = (lines, 1 if imm_unsigned else 0)
    return arms, skipped


def emit_static(parser, out_path):
    tag_map = parser.class_tag_map()
    names_by_tag = [None] * len(tag_map)
    for name, tag in tag_map.items():
        names_by_tag[tag] = name

    records = {r["class_name"]: r for r in parser.static_insts}
    rows, failures = _ground_truth(parser, tag_map)

    # Cross-check ground truth against the parser's metadata.
    warnings = []
    for name, meta in parser.inst_meta_map.items():
        row = rows.get(name)
        if row is None:
            continue
        for key in ("opClass", "numSrcRegs", "numDestRegs"):
            if row[key] != meta[key]:
                warnings.append(f"{name}.{key}: instance {row[key]!r} != meta {meta[key]!r}")
        if row["srcRegSpecs"] != meta["srcRegSpecs"]:
            warnings.append(f"{name}.srcRegSpecs mismatch")
        if row["destRegSpecs"] != meta["destRegSpecs"]:
            warnings.append(f"{name}.destRegSpecs mismatch")
        rec = records.get(name)
        if rec is not None and rec["category"] != row["category"]:
            warnings.append(f"{name}.category: instance {row['category']!r} != record {rec['category']!r}")

    def col(key, default):
        return [rows[n][key] if n in rows else default for n in names_by_tag]

    parts = []
    parts.append(
        "# Auto-generated by pyisa's static backend (gen_riscv.py --static-out)\n"
        "# from the same ISA description as the Python backend.\n"
        "# Stage 1: decode_tag + extractors + constant tables.\n"
    )
    parts.append(_BITS_SEXT)

    # Bitfield extractors (structure-member bitfields are decode
    # parameters, not functions: the decode tree's calls to them
    # are rewritten to the parameter names below).
    for name in sorted(parser.bitfield_defs):
        hi, lo, signed = parser.bitfield_defs[name]
        if signed:
            body = f"return sb_sext(sb_bits(machInst, {hi}, {lo}), {hi - lo + 1})"
        else:
            body = f"return sb_bits(machInst, {hi}, {lo})"
        parts.append(f"def {name}(machInst: int) -> int:\n    {body}\n\n")

    # Constant tables, indexed by class tag.
    parts.append(f"TAG_NAMES: List[str] = {names_by_tag!r}\n")
    parts.append(f"TAG_CATEGORY: List[str] = {col('category', '')!r}\n")
    parts.append(f"TAG_OPCLASS: List[str] = {col('opClass', '')!r}\n")
    parts.append(f"TAG_NUM_SRC: List[int] = {col('numSrcRegs', 0)!r}\n")
    parts.append(f"TAG_NUM_DEST: List[int] = {col('numDestRegs', 0)!r}\n")
    parts.append(f"TAG_MEM_SIZE: List[int] = {col('mem_size', 0)!r}\n")
    is_masks = []
    for n in names_by_tag:
        mask = 0
        if n in rows:
            for i, flag in enumerate(_SNAPSHOT_IS_ORDER):
                if flag in rows[n]["flags"]:
                    mask |= 1 << i
        is_masks.append(mask)
    parts.append(f"TAG_IS_MASK: List[int] = {is_masks!r}\n\n")

    # Word-dependent population fields (imm, fence_pred,
    # fence_succ) as a per-tag dispatch over the classes'
    # __init__ binding expressions, plus the packed exports the
    # seam wiring reads them through.
    _tree = ast.parse(
        (pathlib.Path(parser.output_dir) / "isa_header.py").read_text()
    )
    header_classes = {
        n.name: n for n in _tree.body if isinstance(n, ast.ClassDef)
    }
    wf_arms, wf_skipped = _word_field_arms(parser, header_classes)
    wf_lines = [
        "def tag_word_fields(tag: int, machInst: int) "
        "-> Tuple[int, int, int, int, int, int]:"
    ]
    for tag in sorted(wf_arms):
        arm_lines, imm_unsigned = wf_arms[tag]
        wf_lines.append(f"    if tag == {tag}:")
        for a in _TRACKED_ATTRS:
            wf_lines.append(f"        _f_{a} = 0")
        for line in arm_lines:
            wf_lines.append(textwrap.indent(line, "        "))
        mask_expr = " | ".join(
            f"(int(_f_{flag}) << {i})"
            for i, flag in enumerate(_SNAPSHOT_IS_ORDER)
        )
        wf_lines.append(
            "        return (_f_imm, _f_fence_pred, _f_fence_succ, "
            f"{mask_expr}, 1, {imm_unsigned})"
        )
    wf_lines.append("    return (0, 0, 0, 0, 0, 0)\n")
    parts.append("\n".join(wf_lines))
    parts.append(
        "@export\n"
        "def sb_tag_word_fields(tag: int, mach: int) -> int:\n"
        "    a, b, c, m, armed, iu = tag_word_fields(tag, mach)\n"
        "    return b | (c << 8) | (m << 16) | (armed << 24) | (iu << 25)\n\n"
        "@export\n"
        "def sb_tag_imm(tag: int, mach: int) -> int:\n"
        "    a, b, c, m, armed, iu = tag_word_fields(tag, mach)\n"
        "    return a\n\n"
        "@export\n"
        "def sb_tag_consts(tag: int) -> int:\n"
        "    return TAG_NUM_SRC[tag] | (TAG_NUM_DEST[tag] << 8) "
        "| (TAG_MEM_SIZE[tag] << 16) | (TAG_IS_MASK[tag] << 24)\n\n"
    )
    if wf_skipped:
        print(
            "  word-field arms skipped for "
            f"{len(wf_skipped)} classes: {wf_skipped[:8]}"
        )

    # decode_tag: the raw decode tree with class-tag leaves.
    body = parser._transform_decode_body(parser.raw_decode_body, "class_tag")
    for name, attr in parser.bitfield_members.items():
        body = body.replace(f"{name}(machInst)", attr)
    parts.append(
        "def decode_tag(machInst: int, rv_type: int, enable_zcd: int) -> int:\n"
    )
    parts.append(textwrap.indent(body.rstrip(), "    "))
    parts.append("\n    return -1\n\n")

    parts.append(
        "@export\n"
        "def sb_decode_tag(mach: int, rv_type: int, enable_zcd: int) -> int:\n"
        "    return decode_tag(mach, rv_type, enable_zcd)\n"
    )

    # Tags whose stored imm is the unsigned 64-bit interpretation
    # (see _word_field_arms); their compute exports zero-extend
    # the imm operand instead of sign-extending it.
    imm_unsigned_tags = {t for t, (_, iu) in wf_arms.items() if iu}

    compute_text, abi, compute_report, compute_failures = _emit_compute(
        parser, records, imm_unsigned_tags
    )
    parts.append(compute_text)

    fp_text, fp_report, fp_failures = _emit_fp(
        parser, records, abi, imm_unsigned_tags
    )
    parts.append(fp_text)

    abi["mnemonics"] = {
        name: rows[name]["mnemonic"] for name in tag_map if name in rows
    }
    abi["is_order"] = list(_SNAPSHOT_IS_ORDER)
    out = pathlib.Path(out_path)
    out.write_text("".join(parts))
    pathlib.Path(str(out) + ".abi.json").write_text(json.dumps(abi, indent=1))
    print(compute_report)
    for name, why in compute_failures[:60]:
        print(f"  compute deferred {name}: {why}")
    print(fp_report)
    for name, why in fp_failures[:12]:
        print(f"  FP deferred {name}: {why}")
    print(
        f"static backend: {len(tag_map)} tags, "
        f"{len(parser.bitfield_defs)} extractors, "
        f"{len(failures)} construction failures, "
        f"{len(warnings)} cross-check warnings -> {out}"
    )
    for name, why in failures[:10]:
        print(f"  construct FAIL {name}: {why}")
    for w in warnings[:10]:
        print(f"  cross-check: {w}")
    return out


# ---------------- stage 1c: compute emission ----------------
#
# The static compute functions are translated from the generated
# Python compute() bodies (the ground truth the Python backend
# produced from the .isa snippets, with all of the generator's
# munging already applied) by an AST transform:
#   operands.<field>      -> the <field> parameter
#   self.machInst         -> the machInst parameter
#   self.machInst.rv_type -> the rv_type parameter
#   self.<attr>           -> the __init__ binding (constant, or the
#                            extractor expression that produced it)
#   ResultClass(kw=...)   -> a tuple over the Result fields in
#                            dataclass order (defaults filled)
# A body that uses anything outside this surface is reported and
# its instruction is left out of the dispatch for this stage.

_STAGE1C_CATEGORIES = {
    "INT_ALU_RR",
    "INT_ALU_RI",
    "LUI_AUIPC",
    "BRANCH",
    "JUMP_JAL",
    "JUMP_JALR",
    "JUMP_CJ",
    "JUMP_CJR",
    "INT_ALU_CM_MV",
    # Stage 3: the fault channel (SBFault) plus the remaining
    # non-vector categories. Vector categories stay deferred
    # (ruled (a) 2026-11-30: pyisa's phased vector compute is
    # broken at the source and has no Python oracle).
    "LSU_INT_LOAD",
    "LSU_INT_STORE",
    "LSU_FLOAT_LOAD",
    "LSU_FLOAT_STORE",
    "LSU_ATOMIC",
    "LSU_LR_SC",
    "CSR",
    "SYSTEM_PRIV",
    "SYSTEM_VSETVL",
    "SYSTEM_FENCE",
    "SYSTEM_FENCE_I",
    "ZCMP_STACK",
    "ZCMP_MV",
    "PSEUDO_OP",
}

# The fault channel: compute bodies raise IllegalInstFault /
# BreakpointFault; the static form raises SBFault with a code
# (1 = illegal instruction, 2 = breakpoint), the @export
# wrappers catch it and park the code in sb_fault_slot, and
# the caller reads-and-clears it through sb_last_fault().
# Neither fault class's payload (reason / machInst) is read by
# any consumer -- FUPool converts on the exception type alone.
_FAULT_CODES = {"IllegalInstFault": 1, "BreakpointFault": 2}

_FAULT_PREAMBLE = '''
class SBFault(Exception):
    code: int

    def __init__(self, code: int):
        super().__init__("sb fault")
        self.code = code


sb_fault_slot: int = 0


@export
def sb_last_fault() -> int:
    global sb_fault_slot
    c = sb_fault_slot
    sb_fault_slot = 0
    return c

'''


def _riscvisa_constants(path):
    """Int constants declared on the RiscvISA class (RV32/RV64,
    FAULT_TYPE_*, MISCREG_*), inlined at translation time."""
    tree = ast.parse(pathlib.Path(path).read_text())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "RiscvISA":
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Name)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, int)
                ):
                    out[stmt.targets[0].id] = stmt.value.value
    return out


def _compute_export_lines(
    cat, j, done, params, kind="scalar", imm_unsigned_tags=frozenset()
):
    """One fault-wrapped @export dispatch function.

    kind 'scalar': sb_compute_<CAT>_<j> returns result field j.
    kind 'list_len' / 'list_at': for a list-typed result field,
    the element count / the k-th element (extra trailing arg).

    Operand args cross the ABI as i64 bit patterns and are
    zero-extended into the Int[128] domain, EXCEPT imm, which is
    sign-extended -- the stored imm of most classes is the signed
    value. Classes whose __init__ masks the sign-extended imm to
    unsigned 64-bit (the Sltiu shape, flagged imm_unsigned by
    _word_field_arms) carry the UNSIGNED interpretation in
    operands.imm, so their imm arg is zero-extended like every
    other operand; sign-extending it would hand the body
    Int[128](-1) and silently break its unsigned comparisons.
    """
    extra = ", k: int" if kind == "list_at" else ""
    suffix = {"scalar": "", "list_len": "_len", "list_at": "_at"}[kind]
    sig = ", ".join(
        ["tag: int", "machInst: int", "rv_type: int"]
        + [f"{p}: int" for p in params]
    )
    lines = [
        f"@export\ndef sb_compute_{cat}_{j}{suffix}({sig}{extra}) -> int:",
        "    global sb_fault_slot",
        "    try:",
    ]
    for tag, cls_name in done:
        conv = ", ".join(
            ["machInst", "Int[128](rv_type)"]
            + [
                f"Int[128]({p})"
                if p == "imm" and tag not in imm_unsigned_tags
                else f"Int[128](UInt[64]({p}))"
                for p in params
            ]
        )
        lines.append(f"        if tag == {tag}:")
        if kind == "scalar":
            lines.append(
                f"            return int(UInt[64](compute_{cls_name}({conv})[{j}]))"
            )
        elif kind == "list_len":
            lines.append(
                f"            return len(compute_{cls_name}({conv})[{j}])"
            )
        else:
            lines.append(
                f"            lst = compute_{cls_name}({conv})[{j}]"
            )
            lines.append("            if k < len(lst):")
            lines.append("                return int(UInt[64](lst[k]))")
            lines.append("            return 0")
    lines.append("        return 0")
    lines.append("    except SBFault as e:")
    lines.append("        sb_fault_slot = e.code")
    lines.append("        return 0")
    return lines

_BUILTINS_OK = {"int", "bool", "abs", "min", "max", "range", "len"}


class _Untranslatable(Exception):
    pass


def _unwrap_field_default(node):
    """Unwrap a dataclasses.field(...) default to the value node.

    Result dataclasses declare list fields as
    field(default_factory=list) (e.g. LsuCmPushPopRetResult's
    reg_list/reg_values); the raw Call node is not a value the
    translator can copy into a body. field(default=X) unwraps
    to X; a list/dict factory unwraps to the empty literal.
    Anything else (lambdas, other factories) is left as-is and
    will refuse downstream exactly as before."""
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "field"
    ):
        for kw in node.keywords:
            if kw.arg == "default":
                return kw.value
            if kw.arg == "default_factory" and isinstance(
                kw.value, ast.Name
            ):
                if kw.value.id == "list":
                    return ast.List(elts=[], ctx=ast.Load())
                if kw.value.id == "dict":
                    return ast.Dict(keys=[], values=[])
        if not node.args and not node.keywords:
            return None
    return node


def _dataclass_fields(path):
    """dataclass name -> [(field, type_name, default_node)].

    Zero-field dataclasses (e.g. SystemFenceIOperands) are
    included: an empty field list is a real shape."""
    tree = ast.parse(pathlib.Path(path).read_text())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            fields = []
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(
                    stmt.target, ast.Name
                ):
                    tname = (
                        stmt.annotation.id
                        if isinstance(stmt.annotation, ast.Name)
                        else None
                    )
                    fields.append(
                        (
                            stmt.target.id,
                            tname,
                            _unwrap_field_default(stmt.value),
                        )
                    )
            is_dataclass = any(
                (isinstance(d, ast.Name) and d.id == "dataclass")
                or (isinstance(d, ast.Call) and isinstance(d.func, ast.Name)
                    and d.func.id == "dataclass")
                for d in node.decorator_list
            )
            if fields or is_dataclass:
                out[node.name] = fields
    return out


def _body_result_class(cls_node, dataclasses, fallback):
    """The result class a compute() body actually constructs.

    The parser's category->result map is stale for LSU_ATOMIC /
    LSU_LR_SC (it names LsuAtomicResult / LsuLrScResult, Phase-B2
    shapes the bodies never build); the bodies construct and
    return LsuEaResult, and phase_executor's extractors read
    that shape (their own comments say so). The body is the
    ground truth: when exactly one result class is constructed
    in the body and it is a known dataclass, it wins."""
    compute = next(
        (
            s
            for s in cls_node.body
            if isinstance(s, ast.FunctionDef) and s.name == "compute"
        ),
        None,
    )
    if compute is None:
        return fallback
    found = set()
    for sub in ast.walk(compute):
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Name)
            and sub.func.id.endswith("Result")
            and sub.func.id in dataclasses
        ):
            found.add(sub.func.id)
    if len(found) == 1:
        return next(iter(found))
    return fallback


def _category_operands_map(executor_path):
    """category -> Operands class name, from phase_executor's
    category dispatch dict + the reader functions' constructions."""
    tree = ast.parse(pathlib.Path(executor_path).read_text())
    reader_operands = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("_read_"):
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id.endswith("Operands")
                ):
                    reader_operands[node.name] = sub.func.id
                    break
    cat_map = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if (
                    isinstance(k, ast.Constant)
                    and isinstance(k.value, str)
                    and isinstance(v, ast.Name)
                    and v.id in reader_operands
                ):
                    cat_map[k.value] = reader_operands[v.id]
    return cat_map


def _substitute_locals(node, locals_env):
    class Sub(ast.NodeTransformer):
        def visit_Name(self, n):
            if isinstance(n.ctx, ast.Load) and n.id in locals_env:
                return copy.deepcopy(locals_env[n.id])
            return n

    return Sub().visit(copy.deepcopy(node))


def _init_bindings(cls_node):
    """self.<attr> bindings from __init__: constants and expressions
    (with __init__ locals substituted, e.g. the imm pattern)."""
    consts, exprs, locals_env = {}, {}, {}
    init = next(
        (
            s
            for s in cls_node.body
            if isinstance(s, ast.FunctionDef) and s.name == "__init__"
        ),
        None,
    )
    if init is None:
        return consts, exprs
    for stmt in init.body:
        # The mnemonic reaches the base __init__ as a literal
        # first argument: super().__init__('amoadd_w', machInst).
        for sub in ast.walk(stmt):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and sub.func.attr == "__init__"
                and isinstance(sub.func.value, ast.Call)
                and isinstance(sub.func.value.func, ast.Name)
                and sub.func.value.func.id == "super"
                and sub.args
                and isinstance(sub.args[0], ast.Constant)
                and isinstance(sub.args[0].value, str)
            ):
                consts.setdefault("mnemonic", sub.args[0])
    for stmt in init.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            t = stmt.targets[0]
            if isinstance(t, ast.Name):
                locals_env[t.id] = stmt.value
            elif (
                isinstance(t, ast.Attribute)
                and isinstance(t.value, ast.Name)
                and t.value.id == "self"
            ):
                if isinstance(stmt.value, ast.Constant):
                    consts[t.attr] = stmt.value
                else:
                    exprs[t.attr] = _substitute_locals(stmt.value, locals_env)
    return consts, exprs


_FPRESULT_FUNCS = {
    "f16_add", "f16_sub", "f16_mul", "f16_div", "f16_sqrt", "f16_min",
    "f16_max", "f16_minm", "f16_maxm", "f16_mulAdd", "f16_mulSub",
    "f16_nmAdd", "f16_nmSub", "f16_roundToInt",
    "f32_add", "f32_sub", "f32_mul", "f32_div", "f32_sqrt", "f32_min",
    "f32_max", "f32_minm", "f32_maxm", "f32_mulAdd", "f32_mulSub",
    "f32_nmAdd", "f32_nmSub", "f32_roundToInt",
    "f64_add", "f64_sub", "f64_mul", "f64_div", "f64_sqrt", "f64_min",
    "f64_max", "f64_minm", "f64_maxm", "f64_mulAdd", "f64_mulSub",
    "f64_nmAdd", "f64_nmSub", "f64_roundToInt",
    "_arith2_bits", "_div_bits", "_sqrt_bits", "_fma_bits",
    "_minmax_bits", "_minmaxm_bits",
}

_FP_WRAPPERS = {"f32": "SBf32", "f64": "SBf64", "f16": "SBf16", "freg": "SBfreg"}


class _ComputeTranslator(ast.NodeTransformer):
    def __init__(self, *, params, self_consts, self_exprs, members, allowed_calls,
                 fp=False, riscvisa_consts=None, self_locals=None,
                 result_locals=None, local_renames=None):
        self.params = params
        # Body locals renamed because they share a name with an
        # operands field (see _translate_compute): bare Name uses
        # of the local take the fresh name, while operands.<field>
        # reads (visit_Attribute) still produce the parameter.
        self.local_renames = local_renames or {}
        self.self_consts = self_consts
        self.self_exprs = self_exprs
        self.members = members  # extractor name -> parameter name
        self.allowed_calls = allowed_calls
        self.called = set()
        self.fp = fp
        self.fpresult_vars = set()
        self.float_vars = set()
        self.riscvisa_consts = riscvisa_consts or {}
        # self.<attr> written and read in the body: modeled as a
        # local initialized from the __init__ binding.
        self.self_locals = self_locals or {}
        # The result object is modeled as one local per field,
        # initialized at the construction point; post-assignments
        # at any depth (e.g. inside the atomics' misalignment If)
        # become assignments to those locals, preserving their
        # conditionality.
        self.result_locals = result_locals if result_locals is not None else {}

    def visit_Attribute(self, node):
        if (
            isinstance(node.value, ast.Name)
            and node.value.id == "RiscvISA"
            and node.attr in self.riscvisa_consts
        ):
            return ast.Constant(value=self.riscvisa_consts[node.attr])
        if isinstance(node.value, ast.Name) and node.value.id == "operands":
            if node.attr not in self.params:
                raise _Untranslatable(f"operands.{node.attr} not a parameter")
            return ast.Name(id=node.attr, ctx=node.ctx)
        if (
            isinstance(node.value, ast.Attribute)
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == "self"
            and node.value.attr == "machInst"
        ):
            if node.attr == "rv_type":
                return ast.Name(id="rv_type", ctx=node.ctx)
            raise _Untranslatable(f"self.machInst.{node.attr}")
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            if node.attr == "machInst":
                return ast.Name(id="machInst", ctx=node.ctx)
            if node.attr in self.self_locals:
                return ast.Name(id=self.self_locals[node.attr], ctx=node.ctx)
            if node.attr in self.self_consts:
                return copy.deepcopy(self.self_consts[node.attr])
            if node.attr in self.self_exprs:
                return self.visit(copy.deepcopy(self.self_exprs[node.attr]))
            raise _Untranslatable(f"self.{node.attr} has no __init__ binding")
        if (
            isinstance(node.value, ast.Name)
            and node.value.id in self.result_locals
            and node.attr in self.result_locals[node.value.id]
        ):
            return ast.Name(
                id=self.result_locals[node.value.id][node.attr], ctx=node.ctx
            )
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            raise _Untranslatable("self reference")
        return self.generic_visit(node)

    def _result_target(self, target):
        """The result local name if target is `<result>.<field>`."""
        if (
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id in self.result_locals
            and target.attr in self.result_locals[target.value.id]
        ):
            return self.result_locals[target.value.id][target.attr]
        return None

    def visit_Assign(self, node):
        if len(node.targets) == 1:
            local = self._result_target(node.targets[0])
            if local is not None:
                return ast.Assign(
                    targets=[ast.Name(id=local, ctx=ast.Store())],
                    value=self.visit(node.value),
                )
        self.generic_visit(node)
        if self.fp and len(node.targets) == 1 and isinstance(
            node.targets[0], ast.Name
        ):
            v = node.value
            if (
                isinstance(v, ast.Call)
                and isinstance(v.func, ast.Name)
                and v.func.id in _FPRESULT_FUNCS
            ):
                self.fpresult_vars.add(node.targets[0].id)
            if (
                isinstance(v, ast.Call)
                and isinstance(v.func, ast.Name)
                and v.func.id in ("bits_to_float16", "bits_to_float32",
                                  "bits_to_float64")
            ):
                self.float_vars.add(node.targets[0].id)
        return node

    def visit_AugAssign(self, node):
        local = self._result_target(node.target)
        if local is not None:
            return ast.AugAssign(
                target=ast.Name(id=local, ctx=ast.Store()),
                op=node.op,
                value=self.visit(node.value),
            )
        return self.generic_visit(node)

    def visit_Compare(self, node):
        self.generic_visit(node)
        if self.fp and len(node.ops) == 1 and isinstance(node.ops[0], ast.In):
            right = node.comparators[0]
            if isinstance(right, ast.Tuple) and right.elts:
                cmps = [
                    ast.Compare(
                        left=copy.deepcopy(node.left),
                        ops=[ast.Eq()],
                        comparators=[e],
                    )
                    for e in right.elts
                ]
                out = cmps[0]
                for c in cmps[1:]:
                    out = ast.BoolOp(op=ast.Or(), values=[out, c])
                return out
        return node

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            name = node.func.id
            if name == "getattr":
                return self._visit_getattr(node)
            if name == "bits" and node.args:
                # runtime.bits takes the raw machine word; the
                # helper's static form takes Int[128] (the int()
                # marker is widened by the _ToI128 pass).
                node.args[0] = ast.Call(
                    func=ast.Name(id="int", ctx=ast.Load()),
                    args=[node.args[0]],
                    keywords=[],
                )
            if name in self.members:
                # structure-member extractor call -> the parameter
                return ast.Name(id=self.members[name], ctx=ast.Load())
            if self.fp and name in _FP_WRAPPERS:
                self.generic_visit(node)
                node.func = ast.Name(id=_FP_WRAPPERS[name], ctx=ast.Load())
                if (
                    len(node.args) == 1
                    and isinstance(node.args[0], ast.Name)
                    and node.args[0].id in self.fpresult_vars
                ):
                    node.args[0] = ast.Attribute(
                        value=node.args[0], attr="v", ctx=ast.Load()
                    )
                return node
            if self.fp and name == "int" and len(node.args) == 1:
                self.generic_visit(node)
                a = node.args[0]
                if isinstance(a, ast.Name) and a.id in self.fpresult_vars:
                    return ast.Attribute(value=a, attr="v", ctx=ast.Load())
                return node
            if self.fp and name == "float" and len(node.args) == 1:
                a = node.args[0]
                if isinstance(a, ast.Constant) and a.value in ("inf", "-inf"):
                    return ast.Call(
                        func=ast.Name(id="sb_float_inf", ctx=ast.Load()),
                        args=[ast.Constant(value=0 if a.value == "inf" else 1)],
                        keywords=[],
                    )
                raise _Untranslatable("float() call in FP body")
            if name not in self.allowed_calls and name not in _BUILTINS_OK:
                raise _Untranslatable(f"call to {name}")
            self.called.add(name)
            return self.generic_visit(node)
        if isinstance(node.func, ast.Attribute):
            # A method call on a constant string (in practice
            # self.mnemonic, whose __init__ binding is a constant)
            # folds at translation time.
            recv = self.visit(node.func.value)
            if (
                isinstance(recv, ast.Constant)
                and isinstance(recv.value, str)
                and node.func.attr in ("endswith", "startswith")
                and len(node.args) == 1
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                return ast.Constant(
                    value=getattr(recv.value, node.func.attr)(node.args[0].value)
                )
            if (
                self.fp
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "math"
                and node.func.attr == "trunc"
                and len(node.args) == 1
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id in self.float_vars
            ):
                return ast.Call(
                    func=ast.Name(id="sb_trunc", ctx=ast.Load()),
                    args=[node.args[0]],
                    keywords=[],
                )
            raise _Untranslatable("method call")
        return self.generic_visit(node)

    def _visit_getattr(self, node):
        """getattr on self / self.machInst resolves statically:
        the attribute either has an __init__ binding (its value)
        or it does not exist (the getattr default)."""
        if len(node.args) not in (2, 3) or not isinstance(
            node.args[1], ast.Constant
        ):
            raise _Untranslatable("getattr with a computed name")
        target, attr = node.args[0], node.args[1].value
        default = node.args[2] if len(node.args) == 3 else None
        if (
            isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name)
            and target.value.id == "self"
            and target.attr == "machInst"
        ):
            if attr == "rv_type":
                return ast.Name(id="rv_type", ctx=ast.Load())
            raise _Untranslatable(f"getattr(self.machInst, {attr!r})")
        if isinstance(target, ast.Name) and target.id == "self":
            if attr in self.self_locals:
                return ast.Name(id=self.self_locals[attr], ctx=ast.Load())
            if attr in self.self_consts:
                return copy.deepcopy(self.self_consts[attr])
            if attr in self.self_exprs:
                return self.visit(copy.deepcopy(self.self_exprs[attr]))
            if default is not None:
                return self.visit(default)
            raise _Untranslatable(f"getattr(self, {attr!r}) with no binding")
        raise _Untranslatable("getattr on an unmirrored target")

    def visit_Raise(self, node):
        exc = node.exc
        name = None
        if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name):
            name = exc.func.id
        elif isinstance(exc, ast.Name):
            name = exc.id
        if name in _FAULT_CODES:
            return ast.Raise(
                exc=ast.Call(
                    func=ast.Name(id="SBFault", ctx=ast.Load()),
                    args=[ast.Constant(value=_FAULT_CODES[name])],
                    keywords=[],
                ),
                cause=None,
            )
        raise _Untranslatable(f"raise of {name or 'unknown exception'}")

    def visit_Name(self, node):
        if node.id == "self":
            raise _Untranslatable("bare self")
        if node.id in self.local_renames:
            node.id = self.local_renames[node.id]
        return node


def _result_tuple(kwargs, result_fields, translator):
    values = []
    for fname, tname, default in result_fields:
        if tname == "list":
            # List-typed result field (ZCMP_STACK): carried as a
            # List[Int[128]] tuple element; the ABI exposes it
            # through _len / _at exports.
            if fname in kwargs:
                expr = translator.visit(copy.deepcopy(kwargs[fname]))
            else:
                expr = ast.Call(func=_i128_list_type(), args=[], keywords=[])
            values.append(expr)
            continue
        if fname in kwargs:
            expr = translator.visit(copy.deepcopy(kwargs[fname]))
        elif default is not None:
            expr = copy.deepcopy(default)
        else:
            expr = ast.Constant(value=0)
        if tname == "bool":
            expr = ast.Call(
                func=ast.Name(id="int", ctx=ast.Load()), args=[expr], keywords=[]
            )
        # Coerce every element to the Int[128] domain: a helper
        # whose return type Codon infers as plain int (e.g. one
        # returning bin(x).count('1')) must not poison the tuple.
        expr = ast.Call(
            func=ast.Name(id="int", ctx=ast.Load()), args=[expr], keywords=[]
        )
        values.append(expr)
    return ast.Tuple(elts=values, ctx=ast.Load())


def _i128_list_type():
    return ast.Subscript(
        value=ast.Name(id="List", ctx=ast.Load()),
        slice=_i128_type(),
        ctx=ast.Load(),
    )


def _fold_dir_ifs(stmts, params):
    """Fold the phased bodies' dual-mode idiom
    `if 'operands' in dir(): <phased> else: <xc>` -- inside
    compute(), 'operands' is a parameter and is always in
    dir(), so the phased arm is the only live one. Recurses
    into nested Ifs; other statements pass through."""

    def is_dir_test(test):
        return (
            isinstance(test, ast.Compare)
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.In)
            and isinstance(test.left, ast.Constant)
            and test.left.value in params | {"operands"}
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Call)
            and isinstance(test.comparators[0].func, ast.Name)
            and test.comparators[0].func.id == "dir"
            and not test.comparators[0].args
        )

    out = []
    for stmt in stmts:
        if isinstance(stmt, ast.If):
            stmt.body = _fold_dir_ifs(stmt.body, params)
            stmt.orelse = _fold_dir_ifs(stmt.orelse, params)
            if is_dir_test(stmt.test):
                out.extend(stmt.body)
                continue
        out.append(stmt)
    return out


# Self attributes the model reads off the instance AFTER a
# compute call (FUPool mirrors csr_num / csr_write_valid onto
# the snapshot). A body-written seam attr is modeled as a
# local like any read+written attr, and its final value is
# appended to the compute function's result tuple (abi field
# name self_<attr>) so the seam wiring can mirror it exactly.
_SEAM_SELF_ATTRS = ("csr_num", "csr_write_valid")


def _seam_values(extras):
    vals = []
    for a in extras:
        e = ast.Name(id=f"_self_{a}", ctx=ast.Load())
        e = ast.Call(
            func=ast.Name(id="int", ctx=ast.Load()), args=[e], keywords=[]
        )
        e = ast.Call(
            func=ast.Name(id="int", ctx=ast.Load()), args=[e], keywords=[]
        )
        vals.append(e)
    return vals


def _nameerror_tail(stmt, assigned_names, result_kwargs):
    """The vsetvl-family tail `try: return _result except
    NameError: return <Result>(...)` with _result never
    constructed: returns the handler's returned node, or None
    if the statement is not that idiom."""
    if (
        isinstance(stmt, ast.Try)
        and len(stmt.body) == 1
        and isinstance(stmt.body[0], ast.Return)
        and isinstance(stmt.body[0].value, ast.Name)
        and stmt.body[0].value.id not in assigned_names
        and stmt.body[0].value.id not in result_kwargs
        and len(stmt.handlers) == 1
        and isinstance(stmt.handlers[0].type, ast.Name)
        and stmt.handlers[0].type.id == "NameError"
        and len(stmt.handlers[0].body) == 1
        and isinstance(stmt.handlers[0].body[0], ast.Return)
    ):
        return stmt.handlers[0].body[0].value
    return None


def _translate_compute(cls_node, *, params, result_class, result_fields,
                       members, allowed_calls, fp=False,
                       riscvisa_consts=None):
    """Returns (body_statements, called_names)."""
    compute = next(
        (
            s
            for s in cls_node.body
            if isinstance(s, ast.FunctionDef) and s.name == "compute"
        ),
        None,
    )
    if compute is None:
        raise _Untranslatable("no compute() method")
    compute = copy.deepcopy(compute)
    compute.body = _fold_dir_ifs(compute.body, set(params))
    # Dead-code truncation: generated bodies can carry statements
    # after the top-level return (e.g. a try/except fallback tail
    # in the vector templates) that Python never executes.
    body_stmts = []
    for s in compute.body:
        body_stmts.append(s)
        if isinstance(s, ast.Return):
            break
    compute.body = body_stmts
    self_consts, self_exprs = _init_bindings(cls_node)
    # self.<attr> writes: an attr that is also read in the body is
    # modeled as a local initialized from its __init__ binding;
    # a write-only attr (e.g. csr_write_valid, a model-visible
    # side channel with no in-body reader) is dropped.
    self_reads, self_writes = set(), set()
    for sub in ast.walk(compute):
        if (
            isinstance(sub, ast.Attribute)
            and isinstance(sub.value, ast.Name)
            and sub.value.id == "self"
            and sub.attr != "machInst"
        ):
            if isinstance(sub.ctx, ast.Load):
                self_reads.add(sub.attr)
            elif isinstance(sub.ctx, ast.Store):
                self_writes.add(sub.attr)
    self_locals = {
        attr: f"_self_{attr}"
        for attr in (self_writes & self_reads)
        | (self_writes & set(_SEAM_SELF_ATTRS))
    }
    seam_extras = [
        a for a in _SEAM_SELF_ATTRS if a in self_locals and a in self_writes
    ]
    # Names assigned anywhere in the body (for the NameError-idiom
    # check below).
    assigned_names = set()
    for sub in ast.walk(compute):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
            assigned_names.add(sub.id)
    # Body locals that share a name with an operands field: in
    # Python the local and operands.<field> are distinct storage,
    # but the emitted function has one namespace (the field is a
    # parameter), so a local whose value has diverged from the
    # field would corrupt later operands.<field> reads. The Cm
    # bodies are the first case (`new_npc = operands.sp +
    # stack_adj` read the already-adjusted local sp). A local
    # only needs renaming when the field is actually read
    # through operands.<name> AND some assignment can diverge
    # from the field's value: the common `imm = self.imm`
    # prologue (dropped below; the operands carry the same
    # value) must NOT rename, or every bare `imm` load becomes
    # an unassigned _loc_imm. operands.<field> reads bypass
    # Name renaming (visit_Attribute produces the parameter).
    operands_loads = {
        sub.attr
        for sub in ast.walk(compute)
        if isinstance(sub, ast.Attribute)
        and isinstance(sub.value, ast.Name)
        and sub.value.id == "operands"
        and isinstance(sub.ctx, ast.Load)
    }

    def _field_copy(value, name):
        return (
            isinstance(value, ast.Attribute)
            and value.attr == name
            and isinstance(value.value, ast.Name)
            and value.value.id in ("operands", "self")
        )

    diverging = set()
    for sub in ast.walk(compute):
        if isinstance(sub, ast.Assign):
            for t in sub.targets:
                for tn in ast.walk(t):
                    if isinstance(tn, ast.Name) and not _field_copy(
                        sub.value, tn.id
                    ):
                        diverging.add(tn.id)
        elif isinstance(sub, (ast.AugAssign, ast.For)):
            for tn in ast.walk(sub.target):
                if isinstance(tn, ast.Name):
                    diverging.add(tn.id)
    used_names = {
        sub.id for sub in ast.walk(compute) if isinstance(sub, ast.Name)
    }
    used_names |= set(params) | set(self_locals.values())
    local_renames = {}
    for nm in sorted(
        assigned_names & set(params) & operands_loads & diverging
    ):
        fresh = f"_loc_{nm}"
        while fresh in used_names:
            fresh = "_" + fresh
        used_names.add(fresh)
        local_renames[nm] = fresh
    # First pass: a Result construction bound to a local becomes
    # one initialization assignment per result field, in place;
    # the result object is modeled as those locals.
    result_kwargs = {}
    result_locals = {}
    stmts = []
    for stmt in compute.body:
        if fp and isinstance(stmt, (ast.Import, ast.ImportFrom)):
            continue
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.Call)
            and isinstance(stmt.value.func, ast.Name)
            and stmt.value.func.id == result_class
        ):
            var = stmt.targets[0].id
            kwargs = {kw.arg: kw.value for kw in stmt.value.keywords}
            result_kwargs[var] = kwargs
            locals_map = {}
            for fname, tname, default in result_fields:
                local = f"_res_{var}_{fname}"
                locals_map[fname] = local
                if fname in kwargs:
                    init = copy.deepcopy(kwargs[fname])
                elif default is not None:
                    init = copy.deepcopy(default)
                elif tname == "list":
                    init = ast.Call(func=_i128_list_type(), args=[], keywords=[])
                else:
                    init = ast.Constant(value=0)
                stmts.append(
                    ast.Assign(
                        targets=[ast.Name(id=local, ctx=ast.Store())],
                        value=init,
                    )
                )
            result_locals[var] = locals_map
            continue
        stmts.append(stmt)
    tr = _ComputeTranslator(
        params=params,
        self_consts=self_consts,
        self_exprs=self_exprs,
        members=members,
        allowed_calls=allowed_calls,
        fp=fp,
        riscvisa_consts=riscvisa_consts,
        self_locals=self_locals,
        result_locals=result_locals,
        local_renames=local_renames,
    )
    # Dead-computation shortcut: a body whose only return is the
    # NameError-idiom default (the vsetvl family) computes values
    # that cannot reach the result -- no result is constructed,
    # no other return exists, and nothing raises -- so the whole
    # body is the default result. (Python semantics verified
    # empirically: all-default fields.)
    if (
        not result_kwargs
        and not seam_extras
        and stmts
        and not any(isinstance(s, ast.Return) for s in stmts[:-1])
        and not any(
            isinstance(sub, ast.Raise) for s in stmts for sub in ast.walk(s)
        )
    ):
        hv = _nameerror_tail(stmts[-1], assigned_names, result_kwargs)
        if (
            hv is not None
            and isinstance(hv, ast.Call)
            and isinstance(hv.func, ast.Name)
            and hv.func.id == result_class
        ):
            kwargs = {kw.arg: kw.value for kw in hv.keywords}
            ret = ast.Return(value=_result_tuple(kwargs, result_fields, tr))
            ast.fix_missing_locations(ret)
            return [ret], tr.called, seam_extras
    out = []
    for attr, local in sorted(self_locals.items()):
        if attr in self_consts:
            init_expr = tr.visit(copy.deepcopy(self_consts[attr]))
        elif attr in self_exprs:
            init_expr = tr.visit(copy.deepcopy(self_exprs[attr]))
        else:
            init_expr = ast.Constant(value=0)
        out.append(
            ast.Assign(
                targets=[ast.Name(id=local, ctx=ast.Store())],
                value=init_expr,
            )
        )
    for stmt in stmts:
        # The vsetvl-family tail: `try: return _result except
        # NameError: return <Result>()` where _result is never
        # constructed -- Python semantics is the default result
        # (verified empirically: all-default fields).
        if (
            isinstance(stmt, ast.Try)
            and len(stmt.body) == 1
            and isinstance(stmt.body[0], ast.Return)
            and isinstance(stmt.body[0].value, ast.Name)
            and stmt.body[0].value.id not in assigned_names
            and stmt.body[0].value.id not in result_kwargs
            and len(stmt.handlers) == 1
            and isinstance(stmt.handlers[0].type, ast.Name)
            and stmt.handlers[0].type.id == "NameError"
            and len(stmt.handlers[0].body) == 1
            and isinstance(stmt.handlers[0].body[0], ast.Return)
        ):
            hv = stmt.handlers[0].body[0].value
            if (
                isinstance(hv, ast.Call)
                and isinstance(hv.func, ast.Name)
                and hv.func.id == result_class
            ):
                kwargs = {kw.arg: kw.value for kw in hv.keywords}
                tup = _result_tuple(kwargs, result_fields, tr)
                tup.elts.extend(_seam_values(seam_extras))
                out.append(ast.Return(value=tup))
                continue
            raise _Untranslatable("unrecognized NameError-idiom tail")
        # self.<attr> writes: modeled as the local (read attrs) or
        # dropped after visiting the value (write-only attrs).
        if (
            isinstance(stmt, (ast.Assign, ast.AugAssign))
            and (
                (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Attribute)
                    and isinstance(stmt.targets[0].value, ast.Name)
                    and stmt.targets[0].value.id == "self"
                )
                or (
                    isinstance(stmt, ast.AugAssign)
                    and isinstance(stmt.target, ast.Attribute)
                    and isinstance(stmt.target.value, ast.Name)
                    and stmt.target.value.id == "self"
                )
            )
        ):
            target = stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target
            if target.attr in self_locals:
                local = ast.Name(id=self_locals[target.attr], ctx=ast.Store())
                if isinstance(stmt, ast.Assign):
                    out.append(
                        ast.Assign(
                            targets=[local], value=tr.visit(stmt.value)
                        )
                    )
                else:
                    out.append(
                        ast.AugAssign(
                            target=local,
                            op=stmt.op,
                            value=tr.visit(stmt.value),
                        )
                    )
            else:
                tr.visit(stmt.value)
            continue
        # Drop the `x = self.x` prologue when x is a parameter
        # (the operands carry the same value; see phase_executor).
        # A renamed local keeps its prologue: it is the local's
        # initialization, distinct from the parameter.
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.Attribute)
            and isinstance(stmt.value.value, ast.Name)
            and stmt.value.value.id == "self"
            and stmt.targets[0].id == stmt.value.attr
            and stmt.targets[0].id in params
            and stmt.targets[0].id not in local_renames
        ):
            continue
        if isinstance(stmt, ast.Return):
            v = stmt.value
            if isinstance(v, ast.Name) and v.id in result_locals:
                values = []
                for fname, tname, _ in result_fields:
                    local = ast.Name(
                        id=result_locals[v.id][fname], ctx=ast.Load()
                    )
                    if tname == "list":
                        values.append(local)
                        continue
                    expr = ast.Call(
                        func=ast.Name(id="int", ctx=ast.Load()),
                        args=[local],
                        keywords=[],
                    )
                    expr = ast.Call(
                        func=ast.Name(id="int", ctx=ast.Load()),
                        args=[expr],
                        keywords=[],
                    )
                    values.append(expr)
                values.extend(_seam_values(seam_extras))
                out.append(
                    ast.Return(value=ast.Tuple(elts=values, ctx=ast.Load()))
                )
                continue
            if (
                isinstance(v, ast.Call)
                and isinstance(v.func, ast.Name)
                and v.func.id == result_class
            ):
                kwargs = {kw.arg: kw.value for kw in v.keywords}
                tup = _result_tuple(kwargs, result_fields, tr)
                tup.elts.extend(_seam_values(seam_extras))
                out.append(ast.Return(value=tup))
                continue
            raise _Untranslatable("unrecognized return form")
        visited = tr.visit(copy.deepcopy(stmt))
        if visited is not None:
            out.append(visited)
    # Validate: every loaded name is a parameter, a local assigned
    # in the body, an allowed call target, or a parameter global.
    assigned = set(params) | {"machInst", "rv_type", "enable_zcd"}
    for stmt in out:
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store):
                assigned.add(sub.id)
            if isinstance(sub, ast.For):
                for t in ast.walk(sub.target):
                    if isinstance(t, ast.Name):
                        assigned.add(t.id)
    known = assigned | allowed_calls | _BUILTINS_OK | set(members.values())
    known |= {"SBFault"}
    if fp:
        known |= set(_FP_WRAPPERS.values()) | {"sb_float_inf", "sb_trunc"}
    for stmt in out:
        for sub in ast.walk(stmt):
            if (
                isinstance(sub, ast.Name)
                and isinstance(sub.ctx, ast.Load)
                and sub.id not in known
            ):
                raise _Untranslatable(f"unknown name {sub.id}")
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Name)
                and sub.func.id == result_class
            ):
                raise _Untranslatable("unharvested result construction")
    # A statement whose body consisted solely of folded result
    # post-assignments (the atomics' misalignment If) is left
    # with an empty body; Python AST requires a pass there.
    for stmt in out:
        for sub in ast.walk(stmt):
            if isinstance(sub, (ast.If, ast.For, ast.While)) and not sub.body:
                sub.body = [ast.Pass()]
    for stmt in out:
        ast.fix_missing_locations(stmt)
    return out, tr.called, seam_extras


def _fix_big_constants(node):
    """Codon rejects integer literals that fit neither i64 nor u64
    (e.g. 2**64 in signed_dword's `x - 18446744073709551616`).
    Rewrite any constant >= 2**64 as a shift expression."""

    def expr_for(v):
        if v < (1 << 64):
            return ast.Constant(value=v)
        hi, lo = divmod(v, 1 << 64)
        expr = ast.BinOp(
            left=expr_for(hi), op=ast.LShift(), right=ast.Constant(value=64)
        )
        if lo:
            expr = ast.BinOp(left=expr, op=ast.Add(), right=expr_for(lo))
        return expr

    class Fix(ast.NodeTransformer):
        def visit_Constant(self, n):
            if isinstance(n.value, int) and not isinstance(n.value, bool):
                if n.value >= 1 << 64:
                    return expr_for(n.value)
                if n.value < -(1 << 63):
                    return ast.UnaryOp(
                        op=ast.USub(), operand=expr_for(-n.value)
                    )
            return n

    return Fix().visit(node)


def _is_literal(node):
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(_is_literal(e) for e in node.elts)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return _is_literal(node.operand)
    return False


def _module_constants(path):
    """Module-level name -> Assign node, for plain literal values
    (e.g. the rvk S-box tables)."""
    tree = ast.parse(pathlib.Path(path).read_text())
    out = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and _is_literal(node.value)
        ):
            out[node.targets[0].id] = node
    return out


def _i128_type():
    return ast.Subscript(
        value=ast.Name(id="Int", ctx=ast.Load()),
        slice=ast.Constant(value=128),
        ctx=ast.Load(),
    )


def _wide_type(width):
    return ast.Subscript(
        value=ast.Name(id="Int", ctx=ast.Load()),
        slice=ast.Constant(value=width),
        ctx=ast.Load(),
    )


def _wide_const(v, width):
    """Like _i128_const but constructing Int[width] values."""
    if -(1 << 63) <= v < (1 << 63):
        return ast.Call(
            func=_wide_type(width), args=[ast.Constant(value=v)], keywords=[]
        )
    neg = v < 0
    u = -v if neg else v
    pieces = []
    shift = 0
    while u:
        p = u & 0xFFFFFFFF
        if p:
            term = ast.Call(
                func=_wide_type(width),
                args=[ast.Constant(value=p)],
                keywords=[],
            )
            if shift:
                term = ast.BinOp(
                    left=term,
                    op=ast.LShift(),
                    right=ast.Constant(value=shift),
                )
            pieces.append(term)
        u >>= 32
        shift += 32
    expr = pieces[0]
    for t in pieces[1:]:
        expr = ast.BinOp(left=expr, op=ast.Add(), right=t)
    if neg:
        expr = ast.UnaryOp(op=ast.USub(), operand=expr)
    return expr


def _i128_const(v):
    """AST expression constructing the exact Int[128] value v.

    Codon's plain int is 64-bit: oversized literals wrap and
    mixed-width arithmetic is rejected, so every integer in the
    compute section is carried as Int[128] and every constant is
    built from i64-safe pieces."""
    if -(1 << 63) <= v < (1 << 63):
        return ast.Call(
            func=_i128_type(), args=[ast.Constant(value=v)], keywords=[]
        )
    neg = v < 0
    u = -v if neg else v
    pieces = []
    shift = 0
    while u:
        p = u & 0xFFFFFFFF
        if p:
            term = ast.Call(
                func=_i128_type(), args=[ast.Constant(value=p)], keywords=[]
            )
            if shift:
                term = ast.BinOp(
                    left=term,
                    op=ast.LShift(),
                    right=ast.Constant(value=shift),
                )
            pieces.append(term)
        u >>= 32
        shift += 32
    expr = pieces[0]
    for t in pieces[1:]:
        expr = ast.BinOp(left=expr, op=ast.Add(), right=t)
    if neg:
        expr = ast.UnaryOp(op=ast.USub(), operand=expr)
    return expr


class _ToI128(ast.NodeTransformer):
    """Rewrite a compute-section subtree to the Int[128] domain:
    constants become Int[128] constructions, int() calls become
    Int[128]() conversions, extractor calls (plain-int results)
    are widened, and subscript indices are narrowed back to int."""

    def __init__(self, extractor_names, width=128):
        self.extractor_names = extractor_names
        self.width = width

    def visit_Constant(self, node):
        if isinstance(node.value, int) and not isinstance(node.value, bool):
            return _wide_const(node.value, self.width)
        return node

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id == "SBFault":
            # The fault code stays a plain int (SBFault.__init__
            # takes int); never widen it into the section domain.
            node.args = [
                a if isinstance(a, ast.Constant) else self.visit(a)
                for a in node.args
            ]
            return node
        if (
            isinstance(node.func, ast.Subscript)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "Int"
        ):
            # A wide-int construction inserted by an earlier pass
            # (Int[128](...) / Int[4096](...)): visit the arguments
            # but never the type expression itself.
            node.args = [self.visit(a) for a in node.args]
            node.keywords = [self.visit(k) for k in node.keywords]
            return node
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id == "range":
            # range() takes plain int only; narrow its arguments
            # (inserted after the child pass, so these int() calls
            # stay plain-int conversions).
            node.args = [
                ast.Call(
                    func=ast.Name(id="int", ctx=ast.Load()),
                    args=[a],
                    keywords=[],
                )
                for a in node.args
            ]
            return node
        if isinstance(node.func, ast.Name) and node.func.id == "int":
            node.func = _wide_type(self.width)
            return node
        if (
            isinstance(node.func, ast.Name)
            and node.func.id in self.extractor_names
        ):
            return ast.Call(func=_wide_type(self.width), args=[node], keywords=[])
        return node

    def visit_For(self, node):
        self.generic_visit(node)
        if (
            isinstance(node.iter, ast.Call)
            and isinstance(node.iter.func, ast.Name)
            and node.iter.func.id == "range"
            and isinstance(node.target, ast.Name)
        ):
            # The loop variable starts as a plain int (range);
            # widen it at the top of the body so arithmetic
            # against wide-domain values type-checks (subscript
            # indices and range args narrow back elsewhere).
            name = node.target.id
            widen = ast.Assign(
                targets=[ast.Name(id=name, ctx=ast.Store())],
                value=ast.Call(
                    func=_wide_type(self.width),
                    args=[ast.Name(id=name, ctx=ast.Load())],
                    keywords=[],
                ),
            )
            ast.copy_location(widen, node)
            ast.fix_missing_locations(widen)
            node.body.insert(0, widen)
        return node

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Mult) and isinstance(
            node.left, ast.List
        ):
            # List repeat ([0] * num_regs in the Cm bodies):
            # Codon realizes List[Int[128]] * int, not * Int[128],
            # so the count narrows back to plain int like a
            # subscript index.
            node.right = ast.Call(
                func=ast.Name(id="int", ctx=ast.Load()),
                args=[node.right],
                keywords=[],
            )
        return node

    def visit_Subscript(self, node):
        if (
            isinstance(node.value, ast.Name)
            and node.value.id == "Int"
            and isinstance(node.slice, ast.Constant)
        ):
            # A type expression (Int[128] / Int[4096]), not a
            # data subscript: leave it alone.
            return node
        self.generic_visit(node)
        if isinstance(node.slice, ast.Slice):
            # Codon list slicing requires plain-int bounds; the
            # compute domain has widened them to Int[128] (the
            # Cm_push/pop reg_list slice is the first such body).
            for attr in ("lower", "upper", "step"):
                bound = getattr(node.slice, attr)
                if bound is not None:
                    setattr(
                        node.slice,
                        attr,
                        ast.Call(
                            func=ast.Name(id="int", ctx=ast.Load()),
                            args=[bound],
                            keywords=[],
                        ),
                    )
        else:
            node.slice = ast.Call(
                func=ast.Name(id="int", ctx=ast.Load()),
                args=[node.slice],
                keywords=[],
            )
        return node

    def visit_FunctionDef(self, node):
        # Annotations are rewritten separately (_rewrite_annotations);
        # do not let the constant pass touch the Int[128] subscripts.
        node.args.defaults = [self.visit(d) for d in node.args.defaults]
        node.args.kw_defaults = [
            self.visit(d) if d is not None else d for d in node.args.kw_defaults
        ]
        node.body = [self.visit(s) for s in node.body]
        return node


def _rewrite_annotations(fn):
    class Ann(ast.NodeTransformer):
        def visit_Name(self, n):
            if n.id == "int":
                return _i128_type()
            return n

    args = (
        list(fn.args.posonlyargs) + list(fn.args.args) + list(fn.args.kwonlyargs)
    )
    for arg in args:
        if arg.annotation is not None:
            arg.annotation = Ann().visit(arg.annotation)
    if fn.returns is not None:
        fn.returns = Ann().visit(fn.returns)
    return fn


def _module_functions(path):
    tree = ast.parse(pathlib.Path(path).read_text())
    return {
        n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)
    }, tree


def _emit_compute(parser, records, imm_unsigned_tags=frozenset()):
    """Stage 1c emission. Returns (codon_text, abi_dict, report)."""
    out_dir = pathlib.Path(parser.output_dir)
    tree_root = out_dir.parents[2]
    riscv_dir = tree_root / "pyisa" / "riscv"
    dataclasses = _dataclass_fields(riscv_dir / "phase_dataclasses.py")
    cat_operands = _category_operands_map(riscv_dir / "phase_executor.py")
    header_funcs, header_tree = _module_functions(out_dir / "isa_header.py")
    runtime_funcs, _ = _module_functions(riscv_dir / "runtime.py")
    rvk_funcs, _ = _module_functions(riscv_dir / "rvk.py")
    helper_funcs = {**rvk_funcs, **runtime_funcs}
    riscvisa_consts = _riscvisa_constants(riscv_dir / "riscv_isa.py")
    header_classes = {
        n.name: n for n in header_tree.body if isinstance(n, ast.ClassDef)
    }
    members = dict(parser.bitfield_members)  # extractor name -> param name
    extractor_names = set(parser.bitfield_defs)
    # A compute body can only call names that exist in the
    # generated header's own namespace: its module functions and
    # what it imports from the runtime. A body calling a runtime
    # helper the header never imported (warn, in the hinval
    # family) crashes in Python -- no phased oracle -- so such
    # classes defer here rather than emit a divergent form.
    imported_helpers = set()
    for node in header_tree.body:
        if isinstance(node, ast.ImportFrom) and node.module and (
            node.module.endswith("runtime") or node.module.endswith("rvk")
        ):
            for alias in node.names:
                if alias.name in helper_funcs:
                    imported_helpers.add(alias.name)
    allowed_calls = extractor_names | imported_helpers | set(header_funcs)

    by_cat = {}
    for rec in records.values():
        if rec["category"] in _STAGE1C_CATEGORIES:
            by_cat.setdefault(rec["category"], []).append(rec)

    tag_map = parser.class_tag_map()
    needed_helpers = set()
    failures = []
    emitted = {}  # category -> (params, result_fields, [(tag, cls_name)])
    cat_fields = {}
    cat_extras = {}
    cat_result_fields = {}
    func_texts = []
    for cat in sorted(by_cat):
        operands_cls = cat_operands.get(cat)
        if operands_cls is None or operands_cls not in dataclasses:
            failures.append((cat, "no operands dataclass mapping"))
            continue
        params = [f for f, _, _ in dataclasses[operands_cls]]
        done = []
        for rec in sorted(by_cat[cat], key=lambda r: r["class_name"]):
            cls_name = rec["class_name"]
            cls_node = header_classes.get(cls_name)
            if cls_node is None:
                failures.append((cls_name, "class not in generated header"))
                continue
            result_cls = _body_result_class(
                cls_node, dataclasses, rec["result_class"]
            )
            if result_cls not in dataclasses:
                failures.append((cls_name, f"unknown result class {result_cls}"))
                continue
            result_fields = dataclasses[result_cls]
            try:
                body, called, extras = _translate_compute(
                    cls_node,
                    params=set(params),
                    result_class=result_cls,
                    result_fields=result_fields,
                    members=members,
                    allowed_calls=allowed_calls,
                    riscvisa_consts=riscvisa_consts,
                )
            except _Untranslatable as exc:
                failures.append((cls_name, str(exc)))
                continue
            if cat in cat_fields:
                if cat_fields[cat] != [f for f, _, _ in result_fields]:
                    failures.append(
                        (cls_name, "mixed result fields in category")
                    )
                    continue
                if cat_extras[cat] != extras:
                    failures.append(
                        (cls_name, "mixed seam self-writes in category")
                    )
                    continue
            else:
                cat_fields[cat] = [f for f, _, _ in result_fields]
                cat_result_fields[cat] = result_fields
                cat_extras[cat] = extras
            # Header module functions are plain-domain (bitfield
            # extractors, already emitted; the two member bitfields
            # are parameters) — never Int[128] helpers.
            needed_helpers |= {c for c in called if c in helper_funcs}
            body = [_ToI128(extractor_names).visit(s) for s in body]
            sig = ", ".join(
                ["machInst: int", "rv_type: Int[128]"]
                + [f"{p}: Int[128]" for p in params]
            )
            ret = ", ".join(
                ["List[Int[128]]" if t == "list" else "Int[128]"
                 for _, t, _ in result_fields]
                + ["Int[128]"] * len(extras)
            )
            lines = [f"def compute_{cls_name}({sig}) -> Tuple[{ret}]:"]
            for stmt in body:
                lines.append(textwrap.indent(ast.unparse(stmt), "    "))
            func_texts.append("\n".join(lines) + "\n")
            done.append((tag_map[cls_name], cls_name))
        if done:
            emitted[cat] = (params, cat_result_fields[cat], done)

    # Runtime helpers (transitive closure over runtime.py, then any
    # header-local helpers), emitted verbatim — they are already
    # annotated, dialect-shaped Python.
    module_consts = {}
    for src in (riscv_dir / "runtime.py", riscv_dir / "rvk.py"):
        module_consts.update(_module_constants(src))
    helper_texts = []
    queue = list(needed_helpers)
    seen = set()
    seen_fns = []
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        fn = helper_funcs.get(name)
        if fn is None:
            continue
        seen_fns.append(fn)
        fn2 = _ToI128(extractor_names).visit(
            _rewrite_annotations(copy.deepcopy(fn))
        )
        helper_texts.append(ast.unparse(fn2) + "\n")
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                if sub.func.id in helper_funcs:
                    queue.append(sub.func.id)
    # Module-level literal constants the helpers read (S-boxes etc.).
    const_texts = []
    emitted_consts = set()
    for fn in seen_fns:
        for sub in ast.walk(fn):
            if (
                isinstance(sub, ast.Name)
                and isinstance(sub.ctx, ast.Load)
                and sub.id in module_consts
                and sub.id not in emitted_consts
            ):
                emitted_consts.add(sub.id)
                cnode = _ToI128(extractor_names).visit(
                    copy.deepcopy(module_consts[sub.id])
                )
                if isinstance(cnode.value, ast.List):
                    cnode = ast.AnnAssign(
                        target=cnode.targets[0],
                        annotation=ast.Subscript(
                            value=ast.Name(id="List", ctx=ast.Load()),
                            slice=_i128_type(),
                            ctx=ast.Load(),
                        ),
                        value=cnode.value,
                        simple=1,
                    )
                const_texts.append(ast.unparse(cnode) + "\n")
    helper_texts = const_texts + helper_texts

    parts = ["\n# ---- stage 1c/3: compute (integer categories) ----\n"]
    parts.append(_FAULT_PREAMBLE)
    parts.extend(helper_texts)
    parts.extend(func_texts)

    abi = {"categories": {}}
    for cat, (params, result_fields, done) in sorted(emitted.items()):
        rfields = [f for f, _, _ in result_fields] + [
            f"self_{a}" for a in cat_extras.get(cat, [])
        ]
        list_fields = [
            f for f, t, _ in result_fields if t == "list"
        ]
        abi["categories"][cat] = {
            "operands": params,
            "results": rfields,
            "tags": {name: tag for tag, name in done},
        }
        bool_fields = [f for f, t, _ in result_fields if t == "bool"]
        if bool_fields:
            abi["categories"][cat]["bool_results"] = bool_fields
        if list_fields:
            abi["categories"][cat]["list_results"] = list_fields
        for j, rf in enumerate(rfields):
            if rf in list_fields:
                parts.append(
                    "\n".join(
                        _compute_export_lines(
                            cat, j, done, params, "list_len", imm_unsigned_tags
                        )
                    )
                    + "\n"
                )
                parts.append(
                    "\n".join(
                        _compute_export_lines(
                            cat, j, done, params, "list_at", imm_unsigned_tags
                        )
                    )
                    + "\n"
                )
            else:
                parts.append(
                    "\n".join(
                        _compute_export_lines(
                            cat, j, done, params, "scalar", imm_unsigned_tags
                        )
                    )
                    + "\n"
                )

    n_ok = sum(len(v[2]) for v in emitted.values())
    report = (
        f"stage 1c+3: {n_ok} compute functions over "
        f"{len(emitted)} categories, {len(seen)} runtime helpers, "
        f"{len(failures)} deferred"
    )
    return "".join(parts), abi, report, failures


# ---------------- stage 2: FP library + FP compute ----------------
#
# fp.py's arithmetic core is exact: values are decoded to exact
# rationals (Fraction) or to (sign, M, E) integer triples and
# rounded once by an integer core (_round_ratio). The static
# domain mirrors that: SBFrac over Int[4096] (the exact f64
# alignment worst case stays under ~3400 bits), the whole library
# translated in a uniform Int[4096] integer domain, and SBFloat
# for the Python-float values produced by bits_to_float* (exact
# for every f16/f32/f64 pattern, since each is representable
# exactly as a rational and the bodies only compare them).
# struct-based bits<->float conversions and the isinstance-
# dispatch operand normalizers are hand-written in the prologue;
# _fdiv_diag (a BGE_DEBUG-gated print) is dropped; effective_rm's
# IllegalInstFault raises go through the stage-3 fault channel
# (SBFault code 1, caught by the @export wrappers).

_FP_CATEGORIES = {
    "FPU_RR",
    "FPU_RI",
    "FPU_FMA",
    "FPU_COMPARE",
    "FPU_FLOAT_TO_INT",
    "FPU_INT_TO_FLOAT",
    "FPU_FLI",
}

_FP_PROLOGUE_FUNCS = {
    "bits_to_float16", "bits_to_float32", "bits_to_float64",
    "float16_to_bits", "float32_to_bits", "float64_to_bits",
    "_f32_float_to_bits", "_f64_float_to_bits",
    "_f16_bits_to_fraction", "_f32_bits_to_fraction",
    "_f64_bits_to_fraction",
    "_f16_operand_bits", "_f32_operand_bits", "_f64_operand_bits",
}

_FP_TUPLE_FUNCS = {"float_to_bits_cvt", "int_to_float_cvt", "_ieee_round"}

_FP_PARAM_OVERRIDES = {
    "f_to_int_rm": {"is_signed": "bool", "sext_result": "bool"},
    "_round_to_int_bits": {"exact": "bool"},
    "f16_roundToInt": {"exact": "bool"},
    "f32_roundToInt": {"exact": "bool"},
    "f64_roundToInt": {"exact": "bool"},
}

_FP_PROLOGUE_PATH = pathlib.Path(__file__).with_name("fp_prologue.txt")


def _fp_type_expr(type_str):
    return ast.parse(type_str, mode="eval").body


def _fp_track_types(fn, param_types, rettypes):
    """Statement-order type tracker for one fp.py function.

    Returns dict name -> one of 'frac', 'float', 'fmt', 'result',
    'wrap', 'int'. Only the distinctions the rewrites need."""
    types = {}
    for name, t in param_types.items():
        types[name] = {
            "SBFrac": "frac",
            "SBFloat": "float",
            "SBFormat": "fmt",
            "SBFpResult": "result",
            "SBf16": "wrap",
            "SBf32": "wrap",
            "SBf64": "wrap",
            "SBfreg": "wrap",
        }.get(t, "int")

    def type_of(node):
        if isinstance(node, (ast.Compare, ast.BoolOp)):
            return "bool"
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            return "bool"
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                if f.id == "Fraction":
                    return "frac"
                if f.id in ("_f16_bits_to_fraction", "_f32_bits_to_fraction",
                            "_f64_bits_to_fraction"):
                    return "frac"
                if f.id in ("bits_to_float16", "bits_to_float32",
                            "bits_to_float64", "sb_bits_to_float_tag"):
                    return "float"
                if f.id == "_FpResult":
                    return "result"
                if f.id in _FP_WRAPPERS:
                    return "wrap"
                r = rettypes.get(f.id)
                return {"SBFrac": "frac", "SBFloat": "float",
                        "SBFpResult": "result"}.get(r, "int")
            if isinstance(f, ast.Subscript):
                return "float"  # fmt["bits_to_float"](...)
        if isinstance(node, ast.BinOp):
            if type_of(node.left) == "frac" or type_of(node.right) == "frac":
                return "frac"
            if type_of(node.left) == "float" or type_of(node.right) == "float":
                return "float"
            return "int"
        if isinstance(node, ast.UnaryOp):
            return type_of(node.operand)
        if isinstance(node, ast.Name):
            return types.get(node.id, "int")
        if isinstance(node, ast.Attribute):
            if node.attr == "frac" and type_of(node.value) == "float":
                return "frac"
            if node.attr == "min_normal":
                return "frac"
            return "int"
        return "int"

    for stmt in fn.body:
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Assign) and len(sub.targets) == 1:
                t = sub.targets[0]
                if isinstance(t, ast.Name):
                    if t.id == "fmt" or t.id.endswith("_fmt"):
                        # Every fp.py local named fmt / *_fmt holds a
                        # format descriptor (a dict in Python,
                        # SBFormat here), however it was selected.
                        types[t.id] = "fmt"
                    else:
                        types[t.id] = type_of(sub.value)
    return types


class _FPLibRewrite(ast.NodeTransformer):
    """Structural rewrites for one fp.py library function."""

    def __init__(self, types, externals, pub_wrap_args=None,
                 rettype="Int[4096]", rettypes=None):
        self.types = types
        self.externals = externals  # runtime helpers -> fp_<name>
        # public op name -> set of arg indices that take wrappers
        self.pub_wrap_args = pub_wrap_args or {}
        self.rettype = rettype
        self.rettypes = rettypes or {}

    def _boolish(self, node):
        if isinstance(node, (ast.Compare, ast.BoolOp)):
            return True
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return self.rettypes.get(node.func.id) == "bool"
        return False

    def _int_wrap(self, node):
        return ast.Call(
            func=ast.Name(id="int", ctx=ast.Load()), args=[node], keywords=[]
        )

    def visit_Return(self, node):
        self.generic_visit(node)
        if node.value is None:
            return node
        if self.rettype == "Int[4096]" and self._boolish(node.value):
            node.value = self._int_wrap(node.value)
        elif self.rettype.startswith("Tuple["):
            inner = self.rettype[len("Tuple["):-1]
            elem_types = [t.strip() for t in inner.split(",")]
            if isinstance(node.value, ast.Tuple):
                node.value.elts = [
                    self._int_wrap(e)
                    if t == "Int[4096]" and self._boolish(e)
                    else e
                    for e, t in zip(node.value.elts, elem_types)
                ]
        return node

    def _is_frac(self, node):
        if isinstance(node, ast.Name):
            return self.types.get(node.id) == "frac"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return node.func.id in (
                "Fraction", "_f16_bits_to_fraction", "_f32_bits_to_fraction",
                "_f64_bits_to_fraction", "SBFrac", "sb_pow2",
            )
        if isinstance(node, ast.BinOp):
            return self._is_frac(node.left) or self._is_frac(node.right)
        if isinstance(node, ast.UnaryOp):
            return self._is_frac(node.operand)
        if isinstance(node, ast.Attribute):
            return node.attr in ("frac", "min_normal")
        return False

    def _wrap_frac(self, node):
        return ast.Call(
            func=ast.Name(id="SBFrac", ctx=ast.Load()),
            args=[node, ast.Constant(value=1)],
            keywords=[],
        )

    def visit_Expr(self, node):
        if (
            isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "_fdiv_diag"
        ):
            return None
        return self.generic_visit(node)

    def visit_ImportFrom(self, node):
        return None

    def visit_Import(self, node):
        return None

    def visit_Raise(self, node):
        # The library's only raises are effective_rm's reserved-
        # rounding-mode IllegalInstFaults: the stage-3 fault
        # channel (code 1), caught by the @export wrappers.
        return ast.Raise(
            exc=ast.Call(
                func=ast.Name(id="SBFault", ctx=ast.Load()),
                args=[ast.Constant(value=1)],
                keywords=[],
            ),
            cause=None,
        )

    def visit_Name(self, node):
        fmt_names = {"_F16_FMT": "SB_FMT16", "_F32_FMT": "SB_FMT32",
                     "_F64_FMT": "SB_FMT64"}
        if node.id in fmt_names:
            return ast.Name(id=fmt_names[node.id], ctx=node.ctx)
        return node

    def visit_Attribute(self, node):
        self.generic_visit(node)
        if node.attr == "numerator":
            node.attr = "num"
        elif node.attr == "denominator":
            node.attr = "den"
        return node

    def visit_Subscript(self, node):
        # {16: _F16_FMT, 32: _F32_FMT, 64: _F64_FMT}[sew] -> an
        # IfExp chain over the SBFormat constants (a Codon dict
        # keyed by Int[4096] would need wide key conversions at
        # every lookup).
        if isinstance(node.value, ast.Dict) and node.value.keys and all(
            isinstance(k, ast.Constant) and isinstance(k.value, int)
            for k in node.value.keys
        ) and all(
            isinstance(v, ast.Name)
            and v.id in ("_F16_FMT", "_F32_FMT", "_F64_FMT")
            for v in node.value.values
        ):
            fmt_names = {"_F16_FMT": "SB_FMT16", "_F32_FMT": "SB_FMT32",
                         "_F64_FMT": "SB_FMT64"}
            key = self.visit(node.slice)
            result = ast.Name(
                id=fmt_names[node.value.values[-1].id], ctx=ast.Load()
            )
            for k, v in reversed(
                list(zip(node.value.keys, node.value.values))[:-1]
            ):
                result = ast.IfExp(
                    test=ast.Compare(
                        left=copy.deepcopy(key),
                        ops=[ast.Eq()],
                        comparators=[ast.Constant(value=k.value)],
                    ),
                    body=ast.Name(id=fmt_names[v.id], ctx=ast.Load()),
                    orelse=result,
                )
            return result
        # fmt["key"] -> fmt.key (bits_to_float is handled at the
        # call site before descending).
        if (
            isinstance(node.value, ast.Name)
            and self.types.get(node.value.id) == "fmt"
            and isinstance(node.slice, ast.Constant)
            and isinstance(node.slice.value, str)
        ):
            return ast.Attribute(
                value=node.value, attr=node.slice.value, ctx=node.ctx
            )
        return self.generic_visit(node)

    def visit_BinOp(self, node):
        if isinstance(node.op, ast.Pow):
            left = node.left
            if (
                isinstance(left, ast.Call)
                and isinstance(left.func, ast.Name)
                and left.func.id == "Fraction"
                and len(left.args) == 1
                and isinstance(left.args[0], ast.Constant)
                and left.args[0].value == 2
            ):
                return ast.Call(
                    func=ast.Name(id="sb_pow2", ctx=ast.Load()),
                    args=[self.visit(node.right)],
                    keywords=[],
                )
        self.generic_visit(node)
        if self._is_frac(node.left) and not self._is_frac(node.right):
            if isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
                node.right = self._wrap_frac(node.right)
        elif self._is_frac(node.right) and not self._is_frac(node.left):
            if isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
                node.left = self._wrap_frac(node.left)
        # Python bool is an int; Codon keeps them distinct. A bool
        # operand in arithmetic (e.g. (a > b) - (c < d), the sign-of-
        # comparison idiom in the rounding cores) becomes an int.
        if self._boolish(node.left):
            node.left = self._int_wrap(node.left)
        if self._boolish(node.right):
            node.right = self._int_wrap(node.right)
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, (ast.USub, ast.UAdd)) and self._boolish(
            node.operand
        ):
            node.operand = self._int_wrap(node.operand)
        return node

    def visit_Compare(self, node):
        self.generic_visit(node)
        # SBFloat == 0.0 (the only float constant compared in the
        # library): an exact-zero SBFloat compares equal by value,
        # including -0.0, exactly as Python floats do.
        operands = [node.left] + list(node.comparators)
        for i, o in enumerate(operands):
            if (
                isinstance(o, ast.Constant)
                and isinstance(o.value, float)
                and o.value == 0.0
            ):
                operands[i] = ast.Call(
                    func=ast.Name(id="sb_float_zero", ctx=ast.Load()),
                    args=[],
                    keywords=[],
                )
        node.left = operands[0]
        node.comparators = operands[1:]
        # `x is None` / `x is not None`: no caller passes None
        # (bodies always pass the ROUND_MODE extractor value);
        # the None arm of effective_rm is dead in this domain.
        for i, op in enumerate(node.ops):
            comp = node.comparators[i]
            if isinstance(comp, ast.Constant) and comp.value is None:
                if isinstance(op, ast.Is):
                    return ast.Constant(value=False)
                if isinstance(op, ast.IsNot):
                    return ast.Constant(value=True)
        operands = [node.left] + list(node.comparators)
        for i in range(len(operands) - 1):
            a, b = operands[i], operands[i + 1]
            if self._is_frac(a) and not self._is_frac(b):
                operands[i + 1] = self._wrap_frac(b)
            elif self._is_frac(b) and not self._is_frac(a):
                operands[i] = self._wrap_frac(a)
        node.left = operands[0]
        node.comparators = operands[1:]
        return node

    def visit_Call(self, node):
        # fmt["bits_to_float"](x) -> sb_bits_to_float_tag(fmt.tag, x)
        if (
            isinstance(node.func, ast.Subscript)
            and isinstance(node.func.value, ast.Name)
            and self.types.get(node.func.value.id) == "fmt"
            and isinstance(node.func.slice, ast.Constant)
        ):
            fmt_name = node.func.value.id
            key = node.func.slice.value
            fmt_ref = ast.Name(id=fmt_name, ctx=ast.Load())
            if key == "bits_to_fraction":
                return ast.Call(
                    func=ast.Name(id="sb_frac_from_bits", ctx=ast.Load()),
                    args=[self.visit(a) for a in node.args] + [fmt_ref],
                    keywords=[],
                )
            tag_fn = {
                "bits_to_float": "sb_bits_to_float_tag",
                "float_to_bits": "sb_float_to_bits_tag",
            }.get(key)
            if tag_fn is not None:
                return ast.Call(
                    func=ast.Name(id=tag_fn, ctx=ast.Load()),
                    args=[
                        ast.Attribute(
                            value=fmt_ref, attr="tag", ctx=ast.Load()
                        )
                    ]
                    + [self.visit(a) for a in node.args],
                    keywords=[],
                )
        if isinstance(node.func, ast.Attribute) and isinstance(
            node.func.value, ast.Name
        ) and node.func.value.id == "math":
            meth = node.func.attr
            if meth in ("isnan", "isinf") and len(node.args) == 1:
                arg = node.args[0]
                if isinstance(arg, ast.Name) and self.types.get(arg.id) == "float":
                    return ast.Compare(
                        left=ast.Attribute(
                            value=self.visit(arg), attr="kind", ctx=ast.Load()
                        ),
                        ops=[ast.Eq()],
                        comparators=[
                            ast.Call(
                                func=_i128_type(),
                                args=[ast.Constant(value=2 if meth == "isnan" else 1)],
                                keywords=[],
                            )
                        ],
                    )
            if meth == "isqrt":
                node.func = ast.Name(id="sb_isqrt", ctx=ast.Load())
                return self.generic_visit(node)
            return self.generic_visit(node)
        if isinstance(node.func, ast.Name):
            name = node.func.id
            if name in ("_f16_operand_bits", "_f32_operand_bits",
                        "_f64_operand_bits") and len(node.args) == 1:
                # Codon overloads become generics and cannot be
                # resolved reliably here; the prologue carries one
                # distinctly-named variant per argument kind.
                a = node.args[0]
                kind = "i"
                if isinstance(a, ast.Name):
                    kind = {"wrap": "w", "result": "r",
                            "float": "f"}.get(self.types.get(a.id), "i")
                elif isinstance(a, ast.Call) and isinstance(a.func, ast.Name):
                    if a.func.id in _FP_WRAPPERS:
                        kind = "w"
                    elif a.func.id in _FPRESULT_FUNCS:
                        kind = "r"
                    elif a.func.id in ("bits_to_float16", "bits_to_float32",
                                       "bits_to_float64"):
                        kind = "f"
                node.func = ast.Name(id=name + "_" + kind, ctx=ast.Load())
                return self.generic_visit(node)
            if name == "Fraction":
                self.generic_visit(node)
                if len(node.args) == 1:
                    a = node.args[0]
                    if isinstance(a, ast.Name) and self.types.get(a.id) == "float":
                        return ast.Attribute(value=a, attr="frac", ctx=ast.Load())
                    return ast.Call(
                        func=ast.Name(id="SBFrac", ctx=ast.Load()),
                        args=[a, ast.Constant(value=1)],
                        keywords=[],
                    )
                return ast.Call(
                    func=ast.Name(id="SBFrac", ctx=ast.Load()),
                    args=node.args,
                    keywords=[],
                )
            if name == "_FpResult":
                node.func = ast.Name(id="SBFpResult", ctx=ast.Load())
                return self.generic_visit(node)
            if name in _FP_WRAPPERS:
                node.func = ast.Name(id=_FP_WRAPPERS[name], ctx=ast.Load())
                return self.generic_visit(node)
            if name in self.externals:
                node.func = ast.Name(id=self.externals[name], ctx=ast.Load())
                return self.generic_visit(node)
            if name in _FPRESULT_FUNCS and name.startswith(("f16_", "f32_", "f64_")):
                # Public op: wrap int/result args at the wrapper
                # parameter positions into the wrapper class of the
                # function's format (the rm argument stays scalar).
                wrap = {"f16_": "SBf16", "f32_": "SBf32", "f64_": "SBf64"}[
                    name[:4]
                ]
                self.generic_visit(node)
                wrap_idx = self.pub_wrap_args.get(name, set())
                new_args = []
                for i, a in enumerate(node.args):
                    if i in wrap_idx and isinstance(a, ast.Name) and (
                        self.types.get(a.id) == "result"
                    ):
                        a = ast.Call(
                            func=ast.Name(id=wrap, ctx=ast.Load()),
                            args=[ast.Attribute(value=a, attr="v", ctx=ast.Load())],
                            keywords=[],
                        )
                    elif i in wrap_idx and isinstance(a, ast.Name) and (
                        self.types.get(a.id) == "int"
                    ):
                        a = ast.Call(
                            func=ast.Name(id=wrap, ctx=ast.Load()),
                            args=[a],
                            keywords=[],
                        )
                    new_args.append(a)
                node.args = new_args
                return node
        return self.generic_visit(node)


class _FPArgCoerce(ast.NodeTransformer):
    """Bool/int argument coercion at library call sites: Python
    passes bools and 0/1 ints interchangeably (e.g. _inc_decision's
    inexact takes both True and bool vars; kept_odd takes x & 1);
    Codon keeps the types distinct, so wrap each argument to the
    callee's annotated parameter type."""

    def __init__(self, all_ptypes, rettypes, local_types):
        self.all_ptypes = all_ptypes  # name -> [param types in order]
        self.rettypes = rettypes
        self.local_types = local_types

    def _boolish(self, node):
        if isinstance(node, (ast.Compare, ast.BoolOp)):
            return True
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return self.rettypes.get(node.func.id) == "bool"
        if isinstance(node, ast.Name):
            return self.local_types.get(node.id) == "bool"
        return False

    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id in self.all_ptypes:
            ptypes = self.all_ptypes[node.func.id]
            for i, a in enumerate(node.args):
                if i >= len(ptypes):
                    break
                t = ptypes[i]
                if t == "Int[4096]" and self._boolish(a):
                    node.args[i] = ast.Call(
                        func=ast.Name(id="int", ctx=ast.Load()),
                        args=[a],
                        keywords=[],
                    )
                elif t == "bool" and isinstance(a, ast.BinOp):
                    node.args[i] = ast.Call(
                        func=ast.Name(id="bool", ctx=ast.Load()),
                        args=[a],
                        keywords=[],
                    )
        return node


class _FPNarrow(ast.NodeTransformer):
    """Post-domain pass: SBFpResult fields are Int[128]; narrow its
    constructor arguments out of the Int[4096] library domain."""

    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id == "SBFpResult":
            node.args = [
                ast.Call(func=_i128_type(), args=[a], keywords=[])
                for a in node.args
            ]
        return node


def _fp_param_types(fn_name, fn):
    types = {}
    args = list(fn.args.posonlyargs) + list(fn.args.args) + list(fn.args.kwonlyargs)
    for idx, arg in enumerate(args):
        n = arg.arg
        if n == "fmt":
            types[n] = "SBFormat"
        elif n == "op":
            types[n] = "str"
        elif n == "q" and fn_name == "_ieee_round":
            types[n] = "SBFrac"
        elif (
            fn_name in _FPRESULT_FUNCS
            and fn_name.startswith(("f16_", "f32_", "f64_"))
            and (n in ("a", "b", "c") or idx == 0)
        ):
            # Public op operand params: named a/b/c, except
            # roundToInt whose operand is named f.
            types[n] = {"f16_": "SBf16", "f32_": "SBf32", "f64_": "SBf64"}[
                fn_name[:4]
            ]
        elif n in _FP_PARAM_OVERRIDES.get(fn_name, {}):
            types[n] = _FP_PARAM_OVERRIDES[fn_name][n]
        else:
            types[n] = "Int[4096]"
    return types


def _fp_classify_return(node, types, rettypes):
    if node is None:
        return "Int[4096]"
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return "bool"
        return "Int[4096]"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        f = node.func.id
        if f == "_FpResult":
            return "SBFpResult"
        if f == "Fraction":
            return "SBFrac"
        if f in ("bits_to_float16", "bits_to_float32", "bits_to_float64"):
            return "SBFloat"
        if f in rettypes:
            return rettypes[f]
        return "Int[4096]"
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Subscript):
        return "SBFloat"
    if isinstance(node, ast.Tuple):
        parts = [_fp_classify_return(e, types, rettypes) for e in node.elts]
        return "Tuple[" + ", ".join(parts) + "]"
    if isinstance(node, (ast.Compare, ast.BoolOp)):
        return "bool"
    if isinstance(node, ast.Name):
        t = types.get(node.id)
        return {"frac": "SBFrac", "float": "SBFloat",
                "result": "SBFpResult"}.get(t, "Int[4096]")
    if isinstance(node, ast.BinOp):
        lt = _fp_classify_return(node.left, types, rettypes)
        rt = _fp_classify_return(node.right, types, rettypes)
        if "SBFrac" in (lt, rt):
            return "SBFrac"
        return "Int[4096]"
    if isinstance(node, ast.UnaryOp):
        return _fp_classify_return(node.operand, types, rettypes)
    if isinstance(node, ast.Attribute):
        if node.attr == "frac":
            return "SBFrac"
        return "Int[4096]"
    if isinstance(node, ast.IfExp):
        t = _fp_classify_return(node.body, types, rettypes)
        if t != "Int[4096]":
            return t
        return _fp_classify_return(node.orelse, types, rettypes)
    return "Int[4096]"


def _fp_annotate(fn, param_types, return_type, fp_globals):
    args = list(fn.args.posonlyargs) + list(fn.args.args) + list(fn.args.kwonlyargs)
    for arg in args:
        arg.annotation = _fp_type_expr(param_types[arg.arg])
    # Defaults: replace global-name defaults with literal values.
    def fix_default(d):
        if d is None:
            return None
        if isinstance(d, ast.Name) and d.id in fp_globals:
            return _wide_const(fp_globals[d.id], 4096)
        if isinstance(d, ast.Constant) and isinstance(d.value, int):
            return _wide_const(d.value, 4096)
        return d

    fn.args.defaults = [fix_default(d) for d in fn.args.defaults]
    fn.args.kw_defaults = [fix_default(d) for d in fn.args.kw_defaults]
    fn.returns = _fp_type_expr(return_type)
    # Drop the docstring.
    if (
        fn.body
        and isinstance(fn.body[0], ast.Expr)
        and isinstance(fn.body[0].value, ast.Constant)
        and isinstance(fn.body[0].value.value, str)
    ):
        fn.body = fn.body[1:]
    return fn


class _ToFPCompute(ast.NodeTransformer):
    """Structural pass for FP compute bodies (runs before _ToI128):
    calls into the FP library wrap scalar int arguments to
    Int[4096]; subscripts of library tuple results narrow to
    Int[128]; external helper names get the fp_ prefix; variables
    holding Int[4096] values (scalar library returns, sb_trunc)
    are tracked as big vars, and arithmetic/comparisons involving
    them widen the other operands; SBFloat-vs-int comparisons go
    through the exact rational."""

    def __init__(self, extractor_names, lib_funcs, externals, scalar_funcs):
        self.extractor_names = extractor_names
        self.lib_funcs = lib_funcs
        self.externals = externals
        self.scalar_funcs = scalar_funcs
        self.tuple_vars = set()
        self.big_vars = set()
        self.float_vars = set()

    def _is_big(self, node):
        if isinstance(node, ast.Name):
            return node.id in self.big_vars
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            # The fixpoint scan runs over the unrenamed body, so a
            # call to an external counts under its raw name too.
            return node.func.id in self.scalar_funcs or (
                self.externals.get(node.func.id) in self.scalar_funcs
            )
        if isinstance(node, ast.BinOp):
            return self._is_big(node.left) or self._is_big(node.right)
        if isinstance(node, ast.UnaryOp):
            return self._is_big(node.operand)
        if isinstance(node, ast.IfExp):
            return self._is_big(node.body) or self._is_big(node.orelse)
        if isinstance(node, ast.BoolOp):
            return any(self._is_big(v) for v in node.values)
        return False

    def _widen(self, node):
        if self._is_big(node):
            return node
        if isinstance(node, ast.Constant) and isinstance(node.value, int) \
                and not isinstance(node.value, bool):
            return _wide_const(node.value, 4096)
        return ast.Call(func=_wide_type(4096), args=[node], keywords=[])

    def transform_body(self, body):
        """Precompute the variable sets with a fixpoint scan over
        the whole body (a variable's domain is a whole-body fact:
        Codon fixes a local's type at its first assignment, so a
        var assigned an Int[4096] value anywhere must be Int[4096]
        at every assignment), then transform each statement."""
        assigns = []
        for stmt in body:
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Assign) and len(sub.targets) == 1 \
                        and isinstance(sub.targets[0], ast.Name):
                    assigns.append((sub.targets[0].id, sub.value))
        changed = True
        while changed:
            changed = False
            for t, v in assigns:
                if t in self.big_vars or t in self.float_vars \
                        or t in self.tuple_vars:
                    continue
                if (
                    isinstance(v, ast.Call)
                    and isinstance(v.func, ast.Name)
                    and v.func.id in _FP_TUPLE_FUNCS
                ):
                    self.tuple_vars.add(t)
                    changed = True
                elif (
                    isinstance(v, ast.Call)
                    and isinstance(v.func, ast.Name)
                    and v.func.id in ("bits_to_float16", "bits_to_float32",
                                      "bits_to_float64", "sb_float_inf")
                ):
                    self.float_vars.add(t)
                    changed = True
                elif self._is_big(v):
                    self.big_vars.add(t)
                    changed = True
        return [self.visit(s) for s in body]

    def visit_Assign(self, node):
        self.generic_visit(node)
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            t = node.targets[0].id
            if t in self.big_vars and not self._is_big(node.value):
                node.value = self._widen(node.value)
        return node

    def visit_Subscript(self, node):
        self.generic_visit(node)
        if (
            isinstance(node.value, ast.Name)
            and node.value.id in self.tuple_vars
        ):
            return ast.Call(func=_i128_type(), args=[node], keywords=[])
        return node

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if self._is_big(node.left) and not self._is_big(node.right):
            node.right = self._widen(node.right)
        elif self._is_big(node.right) and not self._is_big(node.left):
            node.left = self._widen(node.left)
        return node

    def _is_float(self, node):
        if isinstance(node, ast.Name):
            return node.id in self.float_vars
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return node.func.id in (
                "bits_to_float16", "bits_to_float32", "bits_to_float64",
                "sb_float_inf",
            )
        return False

    def visit_Compare(self, node):
        self.generic_visit(node)
        operands = [node.left] + list(node.comparators)
        for i in range(len(operands) - 1):
            a, b = operands[i], operands[i + 1]
            a_float = self._is_float(a)
            b_float = self._is_float(b)
            if a_float and not b_float:
                operands[i] = ast.Attribute(value=a, attr="frac", ctx=ast.Load())
                operands[i + 1] = ast.Call(
                    func=ast.Name(id="SBFrac", ctx=ast.Load()),
                    args=[self._widen(b), _wide_const(1, 4096)],
                    keywords=[],
                )
            elif b_float and not a_float:
                operands[i + 1] = ast.Attribute(
                    value=b, attr="frac", ctx=ast.Load()
                )
                operands[i] = ast.Call(
                    func=ast.Name(id="SBFrac", ctx=ast.Load()),
                    args=[self._widen(a), _wide_const(1, 4096)],
                    keywords=[],
                )
            elif self._is_big(a) and not self._is_big(b):
                operands[i + 1] = self._widen(b)
            elif self._is_big(b) and not self._is_big(a):
                operands[i] = self._widen(a)
        node.left = operands[0]
        node.comparators = operands[1:]
        return node

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in (
            "SBf16", "SBf32", "SBf64", "SBfreg"
        ):
            # Wrapper constructors take Int[4096] (they narrow and
            # mask internally); widen the compute-domain argument.
            self.generic_visit(node)
            if node.args:
                node.args[0] = ast.Call(
                    func=_wide_type(4096), args=[node.args[0]], keywords=[]
                )
            return node
        if isinstance(node.func, ast.Name) and node.func.id in self.externals:
            # Rename to the Int[4096]-domain copy, then fall
            # through to the library arg-widening below.
            node.func = ast.Name(id=self.externals[node.func.id], ctx=ast.Load())
        if isinstance(node.func, ast.Name) and node.func.id in self.lib_funcs:
            new_args = []
            for a in node.args:
                a2 = self.visit(a)
                if isinstance(a2, ast.Constant) and isinstance(
                    a2.value, (bool, str)
                ):
                    new_args.append(a2)
                elif isinstance(a2, ast.Call) and isinstance(a2.func, ast.Name) and (
                    a2.func.id in ("SBf16", "SBf32", "SBf64", "SBfreg")
                    or a2.func.id in _FPRESULT_FUNCS
                    or a2.func.id in self.scalar_funcs
                    or a2.func.id in ("bits_to_float16", "bits_to_float32",
                                      "bits_to_float64")
                ):
                    new_args.append(a2)
                else:
                    new_args.append(
                        ast.Call(func=_wide_type(4096), args=[a2], keywords=[])
                    )
            node.args = new_args
            node.keywords = [self.visit(k) for k in node.keywords]
            return node
        return self.generic_visit(node)


def _emit_fp(parser, records, abi, imm_unsigned_tags=frozenset()):
    """Stage 2 emission. Returns (codon_text, report, failures)."""
    out_dir = pathlib.Path(parser.output_dir)
    tree_root = out_dir.parents[2]
    riscv_dir = tree_root / "pyisa" / "riscv"
    dataclasses = _dataclass_fields(riscv_dir / "phase_dataclasses.py")
    cat_operands = _category_operands_map(riscv_dir / "phase_executor.py")
    header_funcs, header_tree = _module_functions(out_dir / "isa_header.py")
    fp_funcs, fp_tree = _module_functions(riscv_dir / "fp.py")
    runtime_funcs, _ = _module_functions(riscv_dir / "runtime.py")
    rvk_funcs, _ = _module_functions(riscv_dir / "rvk.py")
    header_classes = {
        n.name: n for n in header_tree.body if isinstance(n, ast.ClassDef)
    }
    members = dict(parser.bitfield_members)
    extractor_names = set(parser.bitfield_defs)

    # fp.py module globals (ints and Fractions) read by value.
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "sb_fp_mod", riscv_dir / "fp.py"
    )
    fp_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fp_mod)
    fp_globals = {}
    for name in dir(fp_mod):
        v = getattr(fp_mod, name)
        if isinstance(v, int) and not isinstance(v, bool):
            fp_globals[name] = v

    # Closure: direct calls from FP compute bodies, transitively
    # through fp.py. Names defined only in runtime.py/rvk.py are
    # externals (emitted as Int[4096] fp_<name> copies).
    by_cat = {}
    for rec in records.values():
        if rec["category"] in _FP_CATEGORIES:
            by_cat.setdefault(rec["category"], []).append(rec)
    lib_needed = set()
    body_called = set()
    for cat, recs in by_cat.items():
        for rec in recs:
            cls_node = header_classes.get(rec["class_name"])
            if cls_node is None:
                continue
            for s in cls_node.body:
                if isinstance(s, ast.FunctionDef) and s.name == "compute":
                    for sub in ast.walk(s):
                        if isinstance(sub, ast.Call) and isinstance(
                            sub.func, ast.Name
                        ):
                            body_called.add(sub.func.id)
    queue = [n for n in body_called if n in fp_funcs or n in runtime_funcs
             or n in rvk_funcs]
    # The hand-written prologue's sb_float_to_bits calls _ieee_round
    # (its only Python caller, _f32_float_to_bits, is itself
    # prologued, so the body-driven closure would miss it).
    queue.append("_ieee_round")
    externals = {}
    while queue:
        name = queue.pop()
        if name in lib_needed or name in _FP_PROLOGUE_FUNCS:
            continue
        if name in fp_funcs:
            lib_needed.add(name)
            fn = fp_funcs[name]
        elif name in runtime_funcs or name in rvk_funcs:
            externals[name] = "fp_" + name
            fn = runtime_funcs.get(name) or rvk_funcs.get(name)
        else:
            continue
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                if sub.func.id in fp_funcs or sub.func.id in runtime_funcs \
                        or sub.func.id in rvk_funcs:
                    queue.append(sub.func.id)
    lib_funcs = lib_needed | set(externals.values()) | _FP_PROLOGUE_FUNCS

    # Return-type fixpoint over the library.
    rettypes = {}
    for _ in range(6):
        changed = False
        for name in lib_needed:
            fn = fp_funcs[name]
            ptypes = _fp_param_types(name, fn)
            types = _fp_track_types(fn, ptypes, rettypes)
            rets = [
                _fp_classify_return(s.value, types, rettypes)
                for s in ast.walk(fn)
                if isinstance(s, ast.Return)
            ]
            rt = "Int[4096]"
            non_int = [r for r in rets if r not in ("Int[4096]", "bool")]
            if non_int:
                rt = non_int[0]
            elif rets and all(r == "bool" for r in rets):
                rt = "bool"
            if rettypes.get(name) != rt:
                rettypes[name] = rt
                changed = True
        if not changed:
            break

    parts = ["\n# ---- stage 2: FP library (fp.py, exact core) ----\n"]
    prologue = pathlib.Path(_FP_PROLOGUE_PATH).read_text()
    parts.append(prologue + "\n")
    # fp.py int globals the library reads.
    referenced_globals = set()
    for name in lib_needed:
        for sub in ast.walk(fp_funcs[name]):
            if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                if sub.id in fp_globals:
                    referenced_globals.add(sub.id)
    for cat, recs in by_cat.items():
        for rec in recs:
            cls_node = header_classes.get(rec["class_name"])
            if cls_node is None:
                continue
            for s in cls_node.body:
                if isinstance(s, ast.FunctionDef) and s.name == "compute":
                    for sub in ast.walk(s):
                        if isinstance(sub, ast.Name) and sub.id in fp_globals:
                            referenced_globals.add(sub.id)
    for name in sorted(referenced_globals):
        parts.append(
            f"{name} = {ast.unparse(_wide_const(fp_globals[name], 4096))}\n"
        )
    # Format constants.
    for tag, fmt_name in ((16, "_F16_FMT"), (32, "_F32_FMT"), (64, "_F64_FMT")):
        fmt = getattr(fp_mod, fmt_name)
        mn = fmt["min_normal"]
        fields = [
            _wide_const(fmt[k], 4096)
            for k in ("nbits", "frac_bits", "exp_bits", "bias", "emin",
                      "emax", "inf_exp", "frac_mask", "exp_mask",
                      "default_nan", "max_finite_bits")
        ]
        mn_expr = ast.Call(
            func=ast.Name(id="SBFrac", ctx=ast.Load()),
            args=[_wide_const(mn.numerator, 4096),
                  _wide_const(mn.denominator, 4096)],
            keywords=[],
        )
        call = ast.Call(
            func=ast.Name(id="SBFormat", ctx=ast.Load()),
            args=fields + [mn_expr, _wide_const(tag, 128)],
            keywords=[],
        )
        parts.append(
            "SB_FMT" + str(tag) + " = " + ast.unparse(call) + "\n"
        )

    # Externals: runtime/rvk helpers in the Int[4096] domain.
    for name, prefixed in sorted(externals.items()):
        fn = copy.deepcopy(runtime_funcs.get(name) or rvk_funcs.get(name))
        fn.name = prefixed
        fn2 = _ToI128(set(), width=4096).visit(_rewrite_annotations(fn))
        # _rewrite_annotations produced Int[128]; widen to Int[4096].
        class Widen(ast.NodeTransformer):
            def visit_Subscript(self, n):
                self.generic_visit(n)
                if (
                    isinstance(n.value, ast.Name)
                    and n.value.id == "Int"
                    and isinstance(n.slice, ast.Constant)
                    and n.slice.value == 128
                ):
                    n.slice = ast.Constant(value=4096)
                return n

        parts.append(ast.unparse(Widen().visit(fn2)) + "\n")

    # The translated library.
    all_ptypes = {}
    for name in lib_needed:
        fn0 = fp_funcs[name]
        ptypes0 = _fp_param_types(name, fn0)
        order = [
            a.arg
            for a in list(fn0.args.posonlyargs) + list(fn0.args.args)
            + list(fn0.args.kwonlyargs)
        ]
        all_ptypes[name] = [ptypes0[p] for p in order]
    pub_wrap_args = {}
    for name in lib_needed | body_called:
        if name in fp_funcs and name.startswith(("f16_", "f32_", "f64_")):
            fn0 = fp_funcs[name]
            pnames = [
                a.arg
                for a in list(fn0.args.posonlyargs) + list(fn0.args.args)
            ]
            pub_wrap_args[name] = {
                i
                for i, p in enumerate(pnames)
                if p in ("a", "b", "c") or i == 0
            }
    for name in sorted(lib_needed):
        fn = copy.deepcopy(fp_funcs[name])
        ptypes = _fp_param_types(name, fn)
        types = _fp_track_types(fn, ptypes, rettypes)
        fn = _FPLibRewrite(
            types, externals, pub_wrap_args,
            rettype=rettypes.get(name, "Int[4096]"), rettypes=rettypes,
        ).visit(fn)
        fn = _FPArgCoerce(all_ptypes, rettypes, types).visit(fn)
        fn = _ToI128(set(), width=4096).visit(fn)
        fn = _FPNarrow().visit(fn)
        fn = _fp_annotate(fn, ptypes, rettypes.get(name, "Int[4096]"),
                          fp_globals)
        parts.append(ast.unparse(fn) + "\n")

    # FP category computes.
    allowed_calls = (
        extractor_names | lib_funcs | set(header_funcs) | set(fp_funcs)
        | set(fp_globals) | set(externals)
    )
    tag_map = parser.class_tag_map()
    emitted = {}
    func_texts = []
    failures = []
    for cat in sorted(by_cat):
        operands_cls = cat_operands.get(cat)
        if operands_cls is None or operands_cls not in dataclasses:
            failures.append((cat, "no operands dataclass mapping"))
            continue
        params = [f for f, _, _ in dataclasses[operands_cls]]
        done = []
        for rec in sorted(by_cat[cat], key=lambda r: r["class_name"]):
            cls_name = rec["class_name"]
            cls_node = header_classes.get(cls_name)
            if cls_node is None:
                failures.append((cls_name, "class not in generated header"))
                continue
            result_cls = _body_result_class(
                cls_node, dataclasses, rec["result_class"]
            )
            if result_cls not in dataclasses:
                failures.append((cls_name, f"unknown result class {result_cls}"))
                continue
            result_fields = dataclasses[result_cls]
            try:
                body, called, extras = _translate_compute(
                    cls_node,
                    params=set(params),
                    result_class=result_cls,
                    result_fields=result_fields,
                    members=members,
                    allowed_calls=allowed_calls,
                    fp=True,
                )
                if extras:
                    raise _Untranslatable(
                        f"seam self-writes in FP category: {extras}"
                    )
            except _Untranslatable as exc:
                failures.append((cls_name, str(exc)))
                continue
            scalar_funcs = (
                {n for n, r in rettypes.items() if r == "Int[4096]"}
                | {"sb_trunc"}
                | set(externals.values())
            )
            # One _ToFPCompute for the whole body: its variable
            # tracking (big vars, float vars, tuple vars) is a
            # whole-body fixpoint.
            tofpc = _ToFPCompute(
                extractor_names, lib_funcs, externals, scalar_funcs
            )
            body = [
                _ToI128(extractor_names).visit(s)
                for s in tofpc.transform_body(body)
            ]
            sig = ", ".join(
                ["machInst: int", "rv_type: Int[128]"]
                + [f"{p}: Int[128]" for p in params]
            )
            ret = ", ".join(["Int[128]"] * len(result_fields))
            lines = [f"def compute_{cls_name}({sig}) -> Tuple[{ret}]:"]
            for stmt in body:
                lines.append(textwrap.indent(ast.unparse(stmt), "    "))
            func_texts.append("\n".join(lines) + "\n")
            done.append((tag_map[cls_name], cls_name))
        if done:
            emitted[cat] = (params, dataclasses[result_cls], done)

    parts.extend(func_texts)
    for cat, (params, result_fields, done) in sorted(emitted.items()):
        rfields = [f for f, _, _ in result_fields]
        abi["categories"][cat] = {
            "operands": params,
            "results": rfields,
            "tags": {name: tag for tag, name in done},
        }
        bool_fields = [f for f, t, _ in result_fields if t == "bool"]
        if bool_fields:
            abi["categories"][cat]["bool_results"] = bool_fields
        for j, rf in enumerate(rfields):
            parts.append(
                "\n".join(
                    _compute_export_lines(
                        cat, j, done, params, "scalar", imm_unsigned_tags
                    )
                )
                + "\n"
            )

    n_ok = sum(len(v[2]) for v in emitted.values())
    report = (
        f"stage 2: {n_ok} FP compute functions over {len(emitted)} "
        f"categories, {len(lib_needed)} library functions, "
        f"{len(externals)} externals, {len(failures)} deferred"
    )
    return "".join(parts), report, failures
